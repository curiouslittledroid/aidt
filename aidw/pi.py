"""Pi subprocess invocation and JSON event parsing (docs/specs/02-architecture.md §4, docs/specs/05-run-state.md §9).

Runs ``pi`` non-interactively (``-p``), pipes the rendered prompt on stdin, captures
stdout (JSONL in ``--mode json``) to a stage log, and parses the final assistant message
and usage. Retries once on a clearly transient invocation error (design E6, §10) and once
in a **fresh session** when a clean attempt produced no final text (H1.1, §10); never
retries a gate failure.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

from aidw.log import RunLogger
from aidw.progress import ProgressIndicator

TRANSIENT_PATTERNS = (
    "econnreset",
    "etimedout",
    "econnrefused",
    "socket hang up",
    "fetch failed",
    "rate limit",
    "too many requests",
    " 429",
    " 502",
    " 503",
    " 504",
    "temporarily unavailable",
)


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0
    reasoning: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0


@dataclass
class ParsedRun:
    session_id: str | None = None
    final_message: str = ""
    stop_reason: str | None = None
    tool_calls: int = 0
    tool_errors: int = 0
    event_count: int = 0
    error_message: str | None = None
    usage: Usage = field(default_factory=Usage)

    @property
    def provider_error(self) -> bool:
        """True when the provider reported a failure inside this attempt's stream.

        The same predicate :attr:`PiResult.provider_error` exposes, kept on the parsed
        stream so the retry decision is made from one value rather than re-tested
        inline (H1.1's provider-error precedence: a 402 is exit 0 + empty final text
        and must never be retried as a truncation).
        """
        return self.stop_reason == "error" or bool(self.error_message)


@dataclass
class AttemptDetail:
    """One Pi invocation's record, kept per attempt in the stage ``.meta.json`` (H1.1).

    A retried stage overwrites the stage JSONL with the last attempt's transcript and
    keeps only the final attempt's scalar fields on :class:`PiResult`, so the first
    attempt's cost would otherwise vanish. This is the additive ``attempts_detail``
    entry that keeps it visible: the attempt's own session id (the retry's is the base
    ``-retry`` id), exit code, stop reason, usage counters and timing windows.
    """

    attempt: int
    session_id: str | None
    exit_code: int
    stop_reason: str | None
    usage: Usage
    generation_seconds: float
    tool_seconds: float


@dataclass
class PiResult:
    exit_code: int
    session_id: str | None
    final_message: str
    usage: Usage
    duration_seconds: float
    event_count: int
    tool_calls: int
    tool_errors: int
    stop_reason: str | None
    stderr: str
    timed_out: bool
    attempts: int
    jsonl_path: str
    out_path: str | None
    error_message: str | None = None
    #: Seconds Pi spent generating assistant messages (tool execution excluded).
    generation_seconds: float | None = None
    #: Seconds Pi spent executing tool calls (assistant generation excluded).
    tool_seconds: float | None = None
    #: Seconds per tool name, longest first (``{"bash": 12.3, "read": 4.5}``).
    tool_breakdown: dict[str, float] = field(default_factory=dict)
    #: One entry per attempt that actually ran (H1.1); ``attempts`` is its length.
    attempts_detail: list[AttemptDetail] = field(default_factory=list)

    @property
    def output_tokens_per_second(self) -> float | None:
        """Generated output tokens per second of generation time (docs/specs/05-run-state.md §9.2).

        ``None`` when Pi generated no output or the stream carried no measurable
        generation window, so a caller never divides by a missing or zero denominator.
        """
        if not self.generation_seconds or not self.usage.output_tokens:
            return None
        return round(self.usage.output_tokens / self.generation_seconds, 1)

    @property
    def provider_error(self) -> bool:
        """True when the provider/agent reported an error inside the event stream.

        Pi can exit 0 while the run failed (for example an OpenRouter 402 emitted
        with ``stopReason: "error"``). Such a stage must not be reported as succeeded,
        and (H1.1) must never be retried by the empty-final-message branch.
        """
        return self.stop_reason == "error" or bool(self.error_message)

    @property
    def failed(self) -> bool:
        return self.exit_code != 0 or self.timed_out or self.provider_error


def _assistant_text(message: dict[str, Any]) -> str:
    content = message.get("content") or []
    parts = []
    for item in content:
        if isinstance(item, dict) and item.get("type") == "text":
            parts.append(str(item.get("text", "")))
    return "".join(parts).strip()


def _usage_from(message: dict[str, Any]) -> Usage:
    raw = message.get("usage") or {}
    cost = raw.get("cost") or {}
    return Usage(
        input_tokens=int(raw.get("input", 0) or 0),
        output_tokens=int(raw.get("output", 0) or 0),
        cache_read=int(raw.get("cacheRead", 0) or 0),
        cache_write=int(raw.get("cacheWrite", 0) or 0),
        reasoning=int(raw.get("reasoning", 0) or 0),
        total_tokens=int(raw.get("totalTokens", 0) or 0),
        cost_usd=float(cost.get("total", 0) or 0),
    )


def _has_usage(message: dict[str, Any]) -> bool:
    """True when Pi attached token counters to a message."""
    usage = message.get("usage")
    return isinstance(usage, dict) and any(
        key in usage for key in ("input", "output", "cacheRead", "totalTokens")
    )


def _add_usage(total: Usage, message: dict[str, Any]) -> None:
    usage = _usage_from(message)
    total.input_tokens += usage.input_tokens
    total.output_tokens += usage.output_tokens
    total.cache_read += usage.cache_read
    total.cache_write += usage.cache_write
    total.reasoning += usage.reasoning
    total.total_tokens += usage.total_tokens
    total.cost_usd += usage.cost_usd


def parse_events(events: Iterable[dict[str, Any]]) -> ParsedRun:
    """Parse a sequence of Pi JSON events into a :class:`ParsedRun`.

    Pi reports usage per assistant message, not per session, and repeats each
    message in both ``message_end`` and ``turn_end``. Usage is therefore summed
    from the ``message_end`` events only; the later events are used solely to
    identify the final message. Streams without per-message usage fall back to
    the final assistant message's counters.
    """
    parsed = ParsedRun()
    last_assistant: dict[str, Any] | None = None
    saw_message_usage = False

    for event in events:
        parsed.event_count += 1
        event_type = event.get("type")

        if event_type == "session" and parsed.session_id is None:
            parsed.session_id = event.get("id")

        if event_type == "tool_execution_end":
            parsed.tool_calls += 1
            if event.get("isError"):
                parsed.tool_errors += 1

        if event_type == "error":
            parsed.error_message = str(
                event.get("message") or event.get("error") or "provider error"
            )

        if event_type == "message_end":
            message = event.get("message") or {}
            if message.get("role") == "assistant":
                last_assistant = message
                if _has_usage(message):
                    _add_usage(parsed.usage, message)
                    saw_message_usage = True
        elif event_type == "turn_end":
            message = event.get("message") or {}
            if message.get("role") == "assistant":
                last_assistant = message
        elif event_type == "agent_end":
            for message in event.get("messages") or []:
                if message.get("role") == "assistant":
                    last_assistant = message

    if last_assistant is not None:
        parsed.final_message = _assistant_text(last_assistant)
        if not saw_message_usage:
            parsed.usage = _usage_from(last_assistant)
        parsed.stop_reason = last_assistant.get("stopReason")
        message_error = last_assistant.get("errorMessage")
        if message_error and not parsed.error_message:
            parsed.error_message = str(message_error)

    return parsed


def parse_json_lines(lines: Iterable[str]) -> ParsedRun:
    events: list[dict[str, Any]] = []
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            event = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return parse_events(events)


def generation_seconds(timed_lines: Iterable[tuple[float, str]]) -> float:
    """Seconds Pi spent generating assistant messages, excluding tool execution.

    Pi timestamps nothing in its JSONL, so ``timed_lines`` pairs each raw line with the
    monotonic time AIDW read it (the same read that feeds the progress indicator). A
    message's window opens at its first streamed update — the first token — and closes at
    ``message_end``; the prefill gap before it and every tool call after it fall outside.
    Only messages that reported output tokens contribute, so the total covers exactly the
    tokens the numerator counts.
    """
    total = 0.0
    opened: float | None = None
    for at, raw in timed_lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            event = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "message_update":
            if opened is None:
                opened = at
        elif kind == "message_end":
            message = event.get("message") or {}
            if message.get("role") == "assistant":
                usage = message.get("usage") or {}
                if opened is not None and int(usage.get("output", 0) or 0) > 0:
                    total += max(0.0, at - opened)
            opened = None
    return round(total, 3)


def tool_breakdown(
    timed_lines: Iterable[tuple[float, str]],
    *,
    arrival_fallback: bool = True,
) -> dict[str, float]:
    """Seconds spent in each tool, keyed by tool name, longest first.

    Pi records each call's elapsed time as ``durationMs`` on ``tool_execution_end``, so
    that is preferred: the persisted JSONL alone recovers the breakdown later, which is
    what lets ``runs show`` attribute tool time for a run recorded before the fields
    existed. When a ``tool_execution_end`` carries no ``durationMs``, the call's window is
    measured instead from ``timed_lines`` — each raw line paired with the monotonic time
    AIDW read it (the same read that feeds the progress indicator) — opening at
    ``tool_execution_start`` and closing at the matching end. Set ``arrival_fallback`` to
    ``False`` when reading a persisted log, which carries no read times and would report a
    bogus zero for every call. An unterminated call contributes nothing, and prompt
    prefill and the gap before the next model response are excluded.
    """
    totals: dict[str, float] = {}
    opened: dict[object, tuple[str, float]] = {}
    for at, raw in timed_lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            event = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        key = event.get("toolCallId")
        name = str(event.get("toolName") or "unknown")
        if kind == "tool_execution_start":
            opened.setdefault(key, (name, at))
        elif kind == "tool_execution_end":
            duration_ms = event.get("durationMs")
            if isinstance(duration_ms, (int, float)) and not isinstance(duration_ms, bool):
                seconds = max(0.0, float(duration_ms)) / 1000.0
                opened.pop(key, None)
            elif arrival_fallback and key in opened:
                seconds = max(0.0, at - opened.pop(key)[1])
            else:
                continue
            totals[name] = totals.get(name, 0.0) + seconds
    return {
        name: round(value, 3)
        for name, value in sorted(totals.items(), key=lambda item: item[1], reverse=True)
    }


def tool_execution_seconds(timed_lines: Iterable[tuple[float, str]]) -> float:
    """Seconds Pi spent executing tool calls, excluding assistant generation."""
    return round(sum(tool_breakdown(timed_lines).values()), 3)


def tool_breakdown_from_log(path: Path) -> dict[str, float]:
    """Per-tool seconds recoverable from a persisted stage JSONL, else ``{}``.

    A run recorded before these fields existed still carries Pi's per-call ``durationMs``,
    so a read-only command can attribute its tool time without re-running anything.
    """
    if not path.is_file():
        return {}
    try:
        with path.open(encoding="utf-8") as handle:
            return tool_breakdown(
                ((0.0, line) for line in handle), arrival_fallback=False
            )
    except OSError:
        return {}


def tool_seconds_from_log(path: Path) -> float | None:
    """Total tool seconds recoverable from a persisted stage JSONL, or ``None``."""
    breakdown = tool_breakdown_from_log(path)
    if not breakdown:
        return None
    return round(sum(breakdown.values()), 3)


def is_transient(stderr: str, exit_code: int) -> bool:
    if exit_code == 0:
        return False
    lowered = stderr.lower()
    return any(pattern in lowered for pattern in TRANSIENT_PATTERNS)


#: Pi's session-id flag, as ``aidw.agents.build_argv`` emits it.
SESSION_ID_FLAG = "--session-id"
#: Suffix that makes the retry's session distinct from the truncated one (H1.1, §17 U1).
RETRY_SESSION_SUFFIX = "-retry"


def retry_session_id(base: str) -> str:
    """The fresh session id a truncation retry uses (H1.1).

    Deterministic from ``aidw.state.session_id``'s base id: resuming the truncated
    session would truncate again, so the retry must not share it.
    """
    return f"{base}{RETRY_SESSION_SUFFIX}"


def retry_argv(argv: list[str]) -> list[str]:
    """Copy ``argv`` whose ``--session-id`` value is the ``-retry`` session (H1.1).

    ``build_argv`` bakes the base session id into the argv before :func:`execute` runs, so
    re-running the identical argv resumes the truncated session. Returning a copy keeps
    the caller's argv (recorded in the stage meta) unchanged.

    An invocation that carries no ``--session-id`` (only a direct :func:`execute` caller;
    ``run_stage`` always emits one) has no context to resume: Pi starts a fresh session
    per invocation, so that argv is returned unchanged rather than given an invented id.
    """
    updated = list(argv)
    for index, item in enumerate(updated[:-1]):
        if item == SESSION_ID_FLAG:
            updated[index + 1] = retry_session_id(updated[index + 1])
            break
    return updated


def retry_on_empty_final_message(
    parsed: ParsedRun, exit_code: int, timed_out: bool
) -> bool:
    """True when a clean attempt produced no final text and may be retried once (H1.1).

    One predicate, deliberately gated on ``provider_error``: a 402 is exit 0 with empty
    final text, and docs/specs/05-run-state.md §10 says a provider error fails rather than retries. Empty
    means what ``parse_events`` reports (it strips assistant text), so this shares the
    out-file gate and the workflows' ``not text.strip()`` notion of empty.
    """
    return (
        exit_code == 0
        and not timed_out
        and not parsed.provider_error
        and parsed.final_message == ""
    )


def _add_usage_total(total: Usage, usage: Usage) -> None:
    """Accumulate one attempt's counters into a stage total (H1.1)."""
    total.input_tokens += usage.input_tokens
    total.output_tokens += usage.output_tokens
    total.cache_read += usage.cache_read
    total.cache_write += usage.cache_write
    total.reasoning += usage.reasoning
    total.total_tokens += usage.total_tokens
    total.cost_usd += usage.cost_usd


def _kill_group(proc: subprocess.Popen[str]) -> None:
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            proc.kill()


def _invoke(
    argv: list[str],
    prompt: str,
    *,
    env: dict[str, str],
    cwd: Path,
    timeout: float,
    progress: ProgressIndicator | None = None,
    arrivals: list[float] | None = None,
) -> tuple[int, str, str, bool]:
    """Run Pi, streaming stdout through ``progress`` and capturing everything else.

    Pi writes one JSON event per line as it works, so reading stdout incrementally is
    what makes the progress indicator live. The prompt is written and stderr drained on
    worker threads so a chatty process cannot deadlock a pipe, and a watchdog timer
    enforces the wall-clock timeout.

    When ``arrivals`` is given, each stdout line's monotonic read time is appended to it,
    in line order. Pi timestamps nothing itself, so these are the only clock the caller
    has for measuring generation speed (see :func:`generation_seconds`).
    """
    proc = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=str(cwd),
        env=env,
        start_new_session=True,
    )
    stdout_lines: list[str] = []
    stderr_chunks: list[str] = []
    timed_out = False

    def write_prompt() -> None:
        if proc.stdin is None:
            return
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
        except (BrokenPipeError, OSError, ValueError):
            pass

    def read_stderr() -> None:
        if proc.stderr is None:
            return
        try:
            stderr_chunks.append(proc.stderr.read())
        except (OSError, ValueError):
            pass

    def on_timeout() -> None:
        nonlocal timed_out
        timed_out = True
        _kill_group(proc)

    writer = threading.Thread(target=write_prompt, daemon=True)
    err_reader = threading.Thread(target=read_stderr, daemon=True)
    watchdog = threading.Timer(timeout, on_timeout)
    writer.start()
    err_reader.start()
    watchdog.start()
    try:
        if proc.stdout is not None:
            for line in proc.stdout:
                stdout_lines.append(line)
                if arrivals is not None:
                    arrivals.append(time.monotonic())
                if progress is not None:
                    progress.feed(line)
    finally:
        watchdog.cancel()
    proc.wait()
    writer.join(timeout=5.0)
    err_reader.join(timeout=5.0)
    return (
        proc.returncode or 0,
        "".join(stdout_lines),
        "".join(stderr_chunks),
        timed_out,
    )


def execute(
    argv: list[str],
    prompt: str,
    *,
    env: dict[str, str],
    cwd: Path,
    timeout: float,
    stage_dir: Path,
    stage_name: str,
    logger: RunLogger,
    retry_transient: bool = True,
    progress: ProgressIndicator | None = None,
) -> PiResult:
    """Run Pi, capture its JSONL transcript, and parse the final message.

    H1.1: the attempt loop gains one second attempt when a clean invocation produced no
    final text (``retry_on_empty_final_message``), in a **fresh session** whose id is the
    base ``-retry`` id. Both retry branches share today's cap —
    ``max_attempts = 2 if retry_transient else 1`` — so neither can add a third attempt
    and ``--no-retry-transient`` disables both. Usage and timing counters are summed over
    the attempts that ran, so the stage record's cost and ``out-tok/s`` stay truthful
    (docs/specs/05-run-state.md §§9.2, 9.3); the last attempt's transcript overwrites the stage JSONL and each
    attempt's own numbers survive in ``attempts_detail``.
    """
    stage_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = stage_dir / f"{stage_name}.jsonl"
    out_path = stage_dir / f"{stage_name}.out.txt"

    attempts = 0
    max_attempts = 2 if retry_transient else 1
    start = time.monotonic()
    attempts_detail: list[AttemptDetail] = []
    usage_total = Usage()
    generation_total = 0.0
    tool_total = 0.0
    breakdown_total: dict[str, float] = {}
    event_total = 0
    tool_calls_total = 0
    tool_errors_total = 0

    while True:
        attempts += 1
        arrivals: list[float] = []
        exit_code, stdout, stderr, timed_out = _invoke(
            argv,
            prompt,
            env=env,
            cwd=cwd,
            timeout=timeout,
            progress=progress,
            arrivals=arrivals,
        )
        jsonl_path.write_text(stdout, encoding="utf-8")
        lines = stdout.splitlines()
        parsed = parse_json_lines(lines)
        # Generation time comes from when AIDW read each event, not from Pi (it
        # timestamps nothing), so prefill and tool execution are excluded. One parse
        # feeds both the total and the per-tool split; the total is the sum of the
        # (already rounded) parts so ``runs show`` can never print parts that disagree.
        generation = generation_seconds(zip(arrivals, lines))
        breakdown = tool_breakdown(zip(arrivals, lines))
        attempt_tool_seconds = round(sum(breakdown.values()), 3)
        attempts_detail.append(
            AttemptDetail(
                attempt=attempts,
                session_id=parsed.session_id,
                exit_code=exit_code,
                stop_reason=parsed.stop_reason,
                usage=parsed.usage,
                generation_seconds=generation,
                tool_seconds=attempt_tool_seconds,
            )
        )
        # Capture each attempt before a retry overwrites the transcript, so the stage
        # record's usage/cost and timing are the sum of the attempts that ran.
        _add_usage_total(usage_total, parsed.usage)
        generation_total += generation
        tool_total += attempt_tool_seconds
        for name, seconds in breakdown.items():
            breakdown_total[name] = round(breakdown_total.get(name, 0.0) + seconds, 3)
        event_total += parsed.event_count
        tool_calls_total += parsed.tool_calls
        tool_errors_total += parsed.tool_errors

        if (
            retry_transient
            and attempts < max_attempts
            and retry_on_empty_final_message(parsed, exit_code, timed_out)
        ):
            # Visible in run.log as well as the meta: the roadmap asks for both attempts
            # to be observable without reading a transcript.
            logger.warn(
                f"stage {stage_name}: no final message on attempt {attempts} "
                f"(stop_reason {parsed.stop_reason or 'unknown'}); "
                "retrying once in a fresh session"
            )
            argv = retry_argv(argv)
            continue

        if (
            retry_transient
            and attempts < max_attempts
            and not timed_out
            and is_transient(stderr, exit_code)
        ):
            logger.warn(
                f"transient Pi failure (exit {exit_code}); retrying once"
            )
            time.sleep(2)
            continue
        break

    duration = round(time.monotonic() - start, 3)
    # A measurable window of 0.0 stays ``None`` on the stage record (existing contract);
    # the per-attempt values stay in ``attempts_detail`` either way.
    generation = round(generation_total, 3) or None
    tool_time = round(tool_total, 3) or None
    breakdown = {
        name: seconds
        for name, seconds in sorted(
            breakdown_total.items(), key=lambda item: item[1], reverse=True
        )
    }
    if parsed.final_message:
        out_path.write_text(parsed.final_message + "\n", encoding="utf-8")
        final_out: str | None = str(out_path)
    else:
        final_out = None

    if timed_out:
        logger.error(f"Pi timed out after {timeout}s")
    elif parsed.error_message:
        logger.error(f"Pi provider error: {parsed.error_message[:300]}")
    elif exit_code != 0:
        logger.error(f"Pi exited {exit_code}: {stderr.strip()[:300]}")
    else:
        logger.info(
            f"Pi finished in {duration}s "
            f"({event_total} events, {tool_calls_total} tool calls, "
            f"cost ${usage_total.cost_usd:.4f})"
        )

    return PiResult(
        exit_code=exit_code,
        session_id=parsed.session_id,
        final_message=parsed.final_message,
        usage=usage_total,
        duration_seconds=duration,
        event_count=event_total,
        tool_calls=tool_calls_total,
        tool_errors=tool_errors_total,
        stop_reason=parsed.stop_reason,
        stderr=stderr,
        timed_out=timed_out,
        attempts=attempts,
        jsonl_path=str(jsonl_path),
        out_path=final_out,
        error_message=parsed.error_message,
        generation_seconds=generation,
        tool_seconds=tool_time,
        tool_breakdown=breakdown,
        attempts_detail=attempts_detail,
    )


def write_meta(
    path: Path,
    result: PiResult,
    argv: list[str],
    *,
    model: str,
    stage: str | None = None,
    agent: str | None = None,
    prompt_source: str | None = None,
    rendered_prompt: str | None = None,
) -> None:
    """Write stage metadata (argv, model, usage, prompt provenance) next to the JSONL.

    ``prompt_source`` is the prompt file the stage was rendered from, so the metadata
    answers "which prompt did this stage actually use?" without consulting
    ``state.json`` or the run's rendered copy.
    """
    meta = {
        "stage": stage,
        "agent": agent,
        "argv": argv,
        "model": model,
        "prompt_source": prompt_source,
        "rendered_prompt": rendered_prompt,
        "exit_code": result.exit_code,
        "session_id": result.session_id,
        "duration_seconds": result.duration_seconds,
        "attempts": result.attempts,
        "attempts_detail": [asdict(attempt) for attempt in result.attempts_detail],
        "timed_out": result.timed_out,
        "stop_reason": result.stop_reason,
        "error_message": result.error_message,
        "provider_error": result.provider_error,
        "tool_calls": result.tool_calls,
        "tool_errors": result.tool_errors,
        "event_count": result.event_count,
        "generation_seconds": result.generation_seconds,
        "tool_seconds": result.tool_seconds,
        "tool_breakdown": result.tool_breakdown,
        "output_tokens_per_second": result.output_tokens_per_second,
        "usage": asdict(result.usage),
    }
    path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
