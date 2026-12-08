"""Run state, artifacts, and resumability (docs/specs/05-run-state.md §9).

A run is one execution of a workflow. State lives under the per-repo state root
(``<state root>/runs/<run_id>/state.json``) and records every stage and gate so a
workflow can be inspected, logged, and resumed.

**One state file, two writers** (H0.1, docs/specs/05-run-state.md §9.2). The workflow process writes the
whole state through :func:`save`; the separate ``aidw gate run`` processes an agent
spawns write gate outcomes through :func:`append_gate_outcomes`. Neither may drop the
other's rows, so:

* every write happens under a per-run cross-process lock beside the file it protects
  (``<run_dir>/state.json.lock``, :func:`state_write_lock`) held around the whole
  read-modify-write, and
* every write is published with :func:`_write_atomic` — a temp file in the *same*
  directory, fsynced, then ``os.replace``d — so an unlocked reader (``load``,
  ``aidw runs show``, a concurrent citation) only ever sees a whole file.

:func:`save` merges the ``gate_outcomes`` already on disk into what it publishes, which
is what lets an outcome a stage's subprocess recorded survive the workflow's next
``save()`` of a ``RunState`` it loaded before that subprocess ran. The gate-write path
does not publish full state at all: it reloads under the lock and appends only, so a
stage record the workflow wrote in between survives it. The dedup rule is "two distinct
outcomes are two pieces of evidence": only byte-identical rows collapse (H0.1 Req 3).

This lock is **not** :data:`aidw.runner._STATE_LOCK` (in-process, concurrent stages of
one run) and **not** :func:`aidw.lock.acquire` (one run per worktree, held for the whole
workflow). Design §9.1: the three must not be conflated — a worktree-keyed lock here
would refuse every ``aidw gate run`` subprocess, because the workflow already holds it.

The **chain record** (07-C4.1, ``docs/specs/chain-contract.md`` §8) lives beside the run records
at ``<state root>/<repo-slug>/chains/<chain-run-id>/chain.json`` and reuses both mechanics
above — a writer mutex colocated with the file (:func:`chain_write_lock`) and the same
fsync + ``os.replace`` publish (:func:`_publish_json`) — so ``load_chain`` is lock-free
like :func:`load`. It is a *separate* record with its own schema-version constant
(:data:`CHAIN_SCHEMA_VERSION`, docs/specs/08-decisions.md §17 Z49 (a)): ``load`` refuses a mismatch with
``!=``, so the two records must be free to move independently. Nothing reads it to derive
run state that ``runs/`` already owns — ``state.json`` stays the authority inside a step.
"""

from __future__ import annotations

import fcntl
import json
import math
import os
import re
import tempfile
import time
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1

#: The state file, relative to the run directory (docs/specs/05-run-state.md §9.1).
STATE_FILENAME = "state.json"

#: Cross-process lock guarding the read-modify-write of ``state.json`` (H0.1 Req 4).
#: Colocated with the file it protects — never under ``locks/``, never worktree-keyed.
STATE_LOCK_FILENAME = "state.json.lock"

#: How long a writer waits for a peer before failing closed, and how often it retries.
#: The critical sections are a read plus an atomic rename, so contention is measured in
#: milliseconds; the ceiling only exists so a wedged peer cannot hang a workflow for ever.
STATE_LOCK_TIMEOUT_SECONDS = 60.0
STATE_LOCK_POLL_SECONDS = 0.01

RUNNING = "running"
SUCCEEDED = "succeeded"
FAILED = "failed"
BLOCKED = "blocked"
ABORTED = "aborted"
PLANNED = "planned"

#: A stage the **workflow withheld before invoking Pi**, with a recorded reason (H3.2,
#: docs/specs/05-run-state.md §9.3). Distinct from :data:`FAILED` (nothing went wrong — the run's own evidence
#: decided the stage had nothing honest to do) and from a successful no-op (H3.1's
#: already-``[x]`` tick, which *did* run and recording nothing was its own success): it says
#: "this stage did not run, and here is why", which the resume skip's bare ``[skipped]``
#: print (it leaves no record at all) cannot. Additive to the vocabulary above at the same
#: ``SCHEMA_VERSION``: an older ``state.json`` never contains it and still loads.
SKIPPED = "skipped"

#: Key into ``StageRecord.artifacts`` carrying a skipped stage's human-readable reason
#: (H3.2). ``error`` stays unset on a skip — it renders as a failure (docs/specs/05-run-state.md §9.3) — so the
#: reason travels here, where the stage block and ``runs show`` can read it without a
#: transcript.
SKIP_REASON_KEY = "skip_reason"

#: Verification gate outcome statuses (``GateOutcome``, E4.8). A gate is never
#: "succeeded" — that word describes a *stage*; a gate passed or failed.
PASSED = "passed"
GATE_FAILED = "failed"

_LABEL_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def sanitize_label(label: str) -> str:
    cleaned = _LABEL_SAFE.sub("-", label).strip("-")
    return cleaned or "run"


def new_run_id(label: str, workflow: str) -> str:
    """Build ``<stamp>-<label>-<workflow>``.

    The workflow trails the label so ``ls aidt/runs`` distinguishes several runs of the
    same task (for example ``...-03.1-A2-prompt`` from ``...-03.1-A2-implement``)
    without opening each ``state.json``. The timestamp stays first so directory sort
    order is still chronological.

    The workflow appears exactly once, at the end: a label that already ends with the
    workflow segment (``pr-42-fix`` for ``fix``) is not suffixed again, so a call site
    cannot produce ``...-pr-42-fix-fix``.
    """
    label_part = sanitize_label(label)
    workflow_part = sanitize_label(workflow)
    if label_part == workflow_part or label_part.endswith(f"-{workflow_part}"):
        return f"{_stamp()}-{label_part}"
    return f"{_stamp()}-{label_part}-{workflow_part}"


@dataclass
class StageRecord:
    name: str
    agent: str
    model: str
    status: str = PLANNED
    session_id: str | None = None
    started_at: str | None = None
    ended_at: str | None = None
    exit_code: int | None = None
    #: The **final** Pi attempt's ``stopReason`` (H1.1). Additive at the same
    #: ``SCHEMA_VERSION`` with a ``None`` default, so a record written before the field
    #: still loads. Per-attempt reasons live in ``stages/<name>.meta.json``'s
    #: ``attempts_detail``; this one exists so the workflow's failure path can name it.
    stop_reason: str | None = None
    #: Pi attempts this stage made: 1 normally, 2 when a retry ran. ``None`` for a
    #: record written before the field existed.
    attempts: int | None = None
    duration_seconds: float | None = None
    cost_usd: float | None = None
    #: Token/cost counters from the stage's ``.meta.json`` (``aidw.pi.Usage`` as a dict).
    usage: dict[str, Any] | None = None
    #: Seconds Pi spent generating assistant text (tool execution excluded).
    generation_seconds: float | None = None
    #: Seconds Pi spent executing tool calls (assistant generation excluded).
    tool_seconds: float | None = None
    #: Seconds per tool name, longest first; sums to ``tool_seconds`` (docs/specs/05-run-state.md §9.2).
    tool_breakdown: dict[str, float] | None = None
    #: Output tokens per second of generation time (docs/specs/05-run-state.md §9.2).
    output_tokens_per_second: float | None = None
    log: str | None = None
    rendered_prompt: str | None = None
    #: Size of this stage's rendered prompt in **characters**, ``len(rendered)`` — the same
    #: string written to ``prompts/<stage>.rendered.md`` (H2.1). Recorded for the ``prompt``
    #: review loop's head stages only, on the real-run path; author/fix stages and the
    #: ``--dry-run`` path leave it at its ``None`` default. Additive at the same
    #: ``SCHEMA_VERSION`` (the ``stop_reason``/``attempts`` precedent above), so a
    #: ``state.json`` written before the field still loads and a record that never set it
    #: serialises ``rendered_chars: null``. It sits beside ``usage``'s ``input_tokens`` so
    #: "how big was the prompt, and what did it cost in context?" is answerable from one
    #: record.
    rendered_chars: int | None = None
    artifacts: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


@dataclass
class GateRecord:
    name: str
    decision: str
    mechanism: str
    at: str
    detail: str = ""


@dataclass
class GateOutcome:
    """One whole-repo verification gate outcome, tied to the tree it gated (E4.8).

    Distinct from :class:`GateRecord`, which records a *human* approval gate (docs/specs/03-gates-and-prompts.md §6).
    This is a verification result: ``command`` was run, ``exit_code`` came back, and
    ``tree`` is the identity of the content it ran against (see ``aidw.verification``).
    Recording the origin — ``stage``, ``at`` and the command — is what lets a later
    stage of the same run cite the outcome as evidence rather than copy a bare number.
    """

    key: str
    command: list[str]
    tree: str
    status: str
    stage: str
    at: str
    exit_code: int | None = None
    duration_seconds: float | None = None
    summary: str = ""
    #: Repo-relative prefixes this gate declares its command cannot read; part of what
    #: must match before the outcome may be cited (see ``aidw.verification``).
    ignored: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.status == PASSED


@dataclass
class RunState:
    run_id: str
    workflow: str
    created_at: str
    repo_root: str
    schema_version: int = SCHEMA_VERSION
    #: Identity of what produced the run (E8.2, EXTRACTION.md §3.11, D9/D10): the toolkit
    #: version from :data:`aidw.__version__`, the *target config* schema version (never the
    #: state schema above — that key is taken and ``load`` refuses a mismatch), and a
    #: ``sha256:<hex>`` fingerprint of the resolved config.
    #:
    #: Additive at the same ``SCHEMA_VERSION``, following the throughput-fields precedent
    #: (docs/specs/05-run-state.md §9.2): each defaults to ``None`` so a ``state.json`` written before these
    #: fields existed still loads, and a caller that does not hold a resolved config (for
    #: example ``aidw exec``) records ``None`` rather than inventing one.
    toolkit_version: str | None = None
    config_schema_version: int | None = None
    config_hash: str | None = None
    git: dict[str, Any] = field(default_factory=dict)
    task: dict[str, Any] = field(default_factory=dict)
    pr: dict[str, Any] = field(default_factory=dict)
    strict: bool = False
    status: str = RUNNING
    stages: list[StageRecord] = field(default_factory=list)
    gates: list[GateRecord] = field(default_factory=list)
    #: Whole-repo verification gate outcomes (E4.8), newest last.
    gate_outcomes: list[GateOutcome] = field(default_factory=list)
    resume: dict[str, Any] = field(default_factory=dict)

    def totals(self) -> dict[str, Any]:
        """Combined usage across every recorded stage.

        Values come from each stage's ``usage`` counters; a stage that has a
        ``cost_usd`` but no ``usage`` (for example an older record) still contributes
        its cost. Planned stages contribute nothing. A scalar no ``float()`` takes, or
        a non-finite one, is refused as ``ValueError`` (Z96) — the one class
        ``list_runs``/``sync`` skip, never the ``OverflowError``/``TypeError`` the bare
        conversions raise for it.
        """
        input_tokens = 0
        output_tokens = 0
        cost_usd = 0.0
        for record in self.stages:
            usage = record.usage or {}
            input_tokens += int(
                _finite(
                    usage.get("input_tokens", 0) or 0,
                    f"stage {record.name!r} usage 'input_tokens' is not a number",
                )
            )
            output_tokens += int(
                _finite(
                    usage.get("output_tokens", 0) or 0,
                    f"stage {record.name!r} usage 'output_tokens' is not a number",
                )
            )
            if usage:
                cost_usd += _finite(
                    usage.get("cost_usd", 0.0) or 0.0,
                    f"stage {record.name!r} usage 'cost_usd' is not a number",
                )
            elif record.cost_usd:
                cost_usd += _finite(
                    record.cost_usd,
                    f"stage {record.name!r} cost_usd is not a number",
                )
        return {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_usd": round(cost_usd, 6),
        }

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        ordered: dict[str, Any] = {}
        for key, value in data.items():
            ordered[key] = value
            if key == "schema_version":
                ordered["totals"] = self.totals()
        # Defensive: keep the section even if a future schema drops schema_version.
        ordered.setdefault("totals", self.totals())
        return ordered

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RunState":
        missing = [
            key
            for key in ("run_id", "workflow", "created_at", "repo_root")
            if not isinstance(data.get(key), str)
        ]
        if missing:
            # Fail closed, like ``ChainRecord.from_dict``'s identity rule: a run with no id,
            # workflow, timestamp or repo root cannot be listed, classified or resumed, and
            # inventing any of them would make the record name a run that never existed.
            # ``ValueError`` rather than the ``TypeError`` ``cls(**scalar)`` would raise,
            # because ``ValueError`` is the class ``list_runs``/``sync`` skip (Z94).
            raise ValueError(
                f"incomplete run record: missing or non-string {', '.join(missing)}"
            )
        known = {f.name for f in fields(cls)}
        # Z94 validated the containers one level up (a list of objects); Z95 validates the
        # entries themselves, still as ``ValueError`` so the unchanged skip sets in
        # ``list_runs``/``sync`` keep working (docs/specs/run-observability.md §9).
        stages = []
        for index, entry in enumerate(_object_list(data, "stages", record="run")):
            _check_entry(
                entry,
                f"stages[{index}]",
                record="run",
                strings=("name", "agent", "model"),
                # ``error``/``stop_reason`` are read by ``aidw.outcome._provider_error``
                # (``(stage.error or "").startswith(...)``) **before** any bind, so a
                # non-string there aborted ``classify_run`` — and with it ``runs list`` and
                # ``sync`` — with ``AttributeError`` (Z97's re-review, finding F1).
                optional_strings=("started_at", "ended_at", "stop_reason", "error"),
                objects=("usage",),
            )
            stages.append(StageRecord(**_filter(StageRecord, entry)))
        gates = []
        for index, entry in enumerate(_object_list(data, "gates", record="run")):
            _check_entry(
                entry,
                f"gates[{index}]",
                record="run",
                strings=("name", "decision", "mechanism", "at"),
            )
            gates.append(GateRecord(**_filter(GateRecord, entry)))
        outcomes = []
        for index, entry in enumerate(_object_list(data, "gate_outcomes", record="run")):
            _check_entry(
                entry,
                f"gate_outcomes[{index}]",
                record="run",
                strings=("key", "tree", "status", "stage", "at"),
                lists=("command",),
            )
            outcomes.append(GateOutcome(**_filter(GateOutcome, entry)))
        scalar = {k: v for k, v in data.items() if k in known}
        scalar.update(
            {
                key: _object_field(data, key, record="run")
                for key in ("git", "task", "pr", "resume")
            }
        )
        scalar["stages"] = stages
        scalar["gates"] = gates
        scalar["gate_outcomes"] = outcomes
        return cls(**scalar)

    def stage(self, name: str) -> StageRecord | None:
        for record in self.stages:
            if record.name == name:
                return record
        return None

    def record_stage(self, record: StageRecord) -> StageRecord:
        existing = self.stage(record.name)
        if existing is not None:
            self.stages[self.stages.index(existing)] = record
        else:
            self.stages.append(record)
        return record

    def record_gate(self, record: GateRecord) -> None:
        self.gates.append(record)

    def gate_outcome(self, key: str, tree: str) -> GateOutcome | None:
        """The newest outcome for exactly this gate key and tree, if any.

        Both ``key`` and ``tree`` must match: two different gates never cite each other,
        and a different tree is a different question that must be answered by running.
        """
        for outcome in reversed(self.gate_outcomes):
            if outcome.key == key and outcome.tree == tree:
                return outcome
        return None

    def record_gate_outcome(self, outcome: GateOutcome) -> GateOutcome:
        self.gate_outcomes.append(outcome)
        return outcome


def _finite(value: Any, where: str) -> float:
    """One usage or cost scalar as a finite ``float``, refused as ``ValueError`` (Z96).

    Z94/Z95 refused the containers and the entries' required keys; the *scalars* inside
    a ``usage`` mapping still passed: ``json`` parses ``1e999`` as ``inf``, ``float()``
    takes it, and the bare ``int(...)`` in :meth:`RunState.totals` raised the
    ``OverflowError`` no caller's skip set contains — one damaged scalar aborting
    ``list_runs`` and ``sync`` for every run (PR #276 issue #279). Anything
    ``float()`` refuses, and any non-finite result, is the one ``ValueError`` the
    unchanged skip sets catch. ``OverflowError`` is caught explicitly rather than implied:
    ``float(10**1000)`` — a *valid* JSON integer — raises it, and the earlier
    ``except (TypeError, ValueError)`` let exactly that case through (PR #276 re-review).
    """
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"malformed run record: {where}") from error
    if not math.isfinite(number):
        raise ValueError(f"malformed run record: {where} is not a finite number")
    return number


def _check_entry(
    entry: dict[str, Any],
    where: str,
    *,
    record: str,
    strings: tuple[str, ...] = (),
    optional_strings: tuple[str, ...] = (),
    objects: tuple[str, ...] = (),
    lists: tuple[str, ...] = (),
) -> None:
    """One list entry's required keys and container shapes, refused as ``ValueError``.

    Z94 refused the *containers* (``stages`` must be a list of objects) but not the
    entries, so ``"stages": [{}]`` raised ``TypeError`` out of ``StageRecord(**...)``
    and a stage with ``"usage": "oops"`` loaded and raised ``AttributeError`` out of
    :meth:`RunState.totals` long after the damaged file was accepted. Neither class is
    in any caller's skip set, so one hand-edited entry aborted ``list_runs`` and
    ``sync`` for every run — Z94's failure class one level deeper. Same cure at that
    level (Z95, docs/specs/run-observability.md §9, docs/specs/05-run-state.md §9.2):
    refuse at the load boundary as the ``ValueError`` the unchanged skip sets catch.
    An absent key still reads as its default (the additive-field rule), and every key
    checked here is one the dataclass itself requires, so no record a writer publishes
    is newly refused.
    """
    for key in strings:
        if not isinstance(entry.get(key), str):
            raise ValueError(
                f"malformed {record} record: {where} must carry a string {key!r}"
            )
    for key in optional_strings:
        # A *missing* key (or an explicit null) keeps the field's ``None`` default — the
        # additive-field rule. Any other non-string is damage: ``started_at: 123`` beside a
        # real stamp made the index's ``min``/``max`` raise the ``TypeError`` no skip set
        # contains, and ``error: {"x": 1}`` made the classifier dereference a dict
        # (``AttributeError: 'dict' object has no attribute 'startswith'``) — each aborting
        # the whole walk for one hand-edited run (PR #276 re-reviews, Z97).
        value = entry.get(key)
        if value is not None and not isinstance(value, str):
            raise ValueError(
                f"malformed {record} record: {where} {key!r} must be a string or absent"
            )
    for key in objects:
        value = entry.get(key)
        if value is not None and not isinstance(value, dict):
            raise ValueError(
                f"malformed {record} record: {where} {key!r} must be an object or absent"
            )
    for key in lists:
        # A `command` string is the silent-corruption case `list()` would char-split
        # (``"abc"`` -> ``['a', 'b', 'c']``), and a missing one is the ``TypeError``
        # ``list(None)`` raises; both are refused here instead (Z95).
        if not isinstance(entry.get(key), list):
            raise ValueError(
                f"malformed {record} record: {where} {key!r} must be a list"
            )


def _filter(cls: type, data: dict[str, Any]) -> dict[str, Any]:
    known = {f.name for f in fields(cls)}
    return {k: v for k, v in data.items() if k in known}


def _object_list(
    data: dict[str, Any], key: str, *, record: str
) -> list[dict[str, Any]]:
    """``data[key]`` as a list of objects, ``[]`` when absent, **refused** in any other shape.

    A missing key is the additive-field case (docs/specs/05-run-state.md §9.2: absent reads as
    the field's default); a key of the wrong shape is not. Silently reading ``steps: {...}``
    as an empty chain would hand a resume a record with no steps and no error, and reading
    ``stages: {...}`` as an empty run would hide a corrupt ``state.json`` from ``list_runs``
    and ``observability.sync``, which skip a record only when :func:`load` **refuses** it
    (10-OB2.1, docs/specs/run-observability.md §9, Z94). So the shape is refused exactly as a
    bad version is — and as a ``ValueError``: an ``AttributeError`` out of the comprehension
    is in no caller's skip set, so one damaged record would abort a whole walk instead of
    being skipped.
    """
    value = data.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(entry, dict) for entry in value):
        raise ValueError(f"malformed {record} record: {key!r} must be a list of objects")
    return value


def _object_field(
    data: dict[str, Any], key: str, *, record: str
) -> dict[str, Any]:
    """:func:`_object_list` one level up: one object, ``{}`` when absent, refused otherwise.

    ``git: "main"`` is corruption, not an omission: reading it as ``{}`` would let the record
    load and then make ``latest_for_branch`` raise ``AttributeError`` long after the damaged
    file was accepted (Z94).
    """
    value = data.get(key)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"malformed {record} record: {key!r} must be an object")
    return value


def run_dir(runs_root: Path, run_id: str) -> Path:
    return runs_root / run_id


# --------------------------------------------------------------------------- #
# Publication: one lock, atomic rename, merged gate outcomes (H0.1, docs/specs/05-run-state.md §9.2)
# --------------------------------------------------------------------------- #


def state_path(directory: Path) -> Path:
    """``<run_dir>/state.json`` — the single state file for a run."""
    return Path(directory) / STATE_FILENAME


def state_lock_path(directory: Path) -> Path:
    """``<run_dir>/state.json.lock`` — the state writer's cross-process mutex.

    Deliberately colocated with ``state.json`` instead of ``<state root>/locks`` (H0.1
    Req 4): the workflow holds the *worktree* run lock (``aidw.lock``) for its whole
    lifetime, so a worktree-keyed state lock would refuse every ``aidw gate run``
    subprocess the workflow itself spawned (docs/specs/05-run-state.md §9.1's non-conflation).
    """
    return Path(directory) / STATE_LOCK_FILENAME


class StateLockTimeout(RuntimeError):
    """A peer held the state write lock past :data:`STATE_LOCK_TIMEOUT_SECONDS`.

    Fail closed rather than write unguarded: publishing without the lock is exactly the
    lost-update this lock exists to prevent.
    """


@contextmanager
def _write_lock(
    directory: Path, filename: str, *, timeout: float = STATE_LOCK_TIMEOUT_SECONDS
) -> Iterator[None]:
    """Hold ``<directory>/<filename>`` for a full read-modify-write (H0.1 Req 4).

    The one flock loop both records share: the run record passes
    :data:`STATE_LOCK_FILENAME` through :func:`state_write_lock`, the chain record passes
    :data:`CHAIN_LOCK_FILENAME` through :func:`chain_write_lock`. One implementation so the
    two cannot drift into two locking regimes.

    ``fcntl.flock(LOCK_EX | LOCK_NB)``, following :mod:`aidw.lock`'s pattern: the descriptor
    is opened **fresh per acquire** (``flock`` is per open file description, so a cached fd
    would let two threads of one process both "acquire") and the lock file is **never
    unlinked** (unlinking would race a second acquirer onto a new inode while this one still
    holds the old one).

    ``LOCK_NB`` plus a bounded retry loop, rather than a blocking ``LOCK_EX``: a peer
    holding the lock must be *waited for* (two overlapping ``aidw gate run`` processes
    both have evidence to record — H0.1 Req 3 forbids dropping either), but a wedged
    holder must not hang the run for ever. Raises :class:`StateLockTimeout` when the
    ceiling is reached.

    Never nest calls: ``flock`` on a second descriptor of the same file does not
    re-enter, so a nested acquire would wait for a lock the caller already holds.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = Path(directory) / filename
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o644)
    try:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise StateLockTimeout(
                        f"another writer held {path} for more than {timeout:g}s"
                    ) from None
                time.sleep(STATE_LOCK_POLL_SECONDS)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


@contextmanager
def state_write_lock(
    directory: Path, *, timeout: float = STATE_LOCK_TIMEOUT_SECONDS
) -> Iterator[None]:
    """Hold the run's state write lock across a full read-modify-write.

    The run record's half of :func:`_write_lock`: ``<run_dir>/state.json.lock``, deliberately
    colocated with ``state.json`` instead of ``<state root>/locks`` (H0.1 Req 4). The workflow
    holds the *worktree* run lock (``aidw.lock``) for its whole lifetime, so a worktree-keyed
    state lock would refuse every ``aidw gate run`` subprocess the workflow itself spawned
    (docs/specs/05-run-state.md §9.1's non-conflation). :func:`save`, :func:`append_gate_outcomes` and the mutex
    tests name this wrapper so the run record's lock file cannot drift.
    """
    with _write_lock(directory, STATE_LOCK_FILENAME, timeout=timeout):
        yield


def _publish_json(directory: Path, filename: str, data: dict[str, Any]) -> None:
    """Publish ``data`` as ``<directory>/<filename>``: fsync + ``os.replace`` (H0.1 Req 2).

    The one atomic publish both records use: :func:`_write_atomic` for ``state.json`` and
    :func:`_write_chain_atomic` for ``chain.json``. The temp file is created **in the target
    directory**, not ``/tmp``: ``os.replace`` is only atomic within one filesystem, and a
    cross-device move reopens the torn-read window this exists to close. Readers never take
    the lock, so this rename is the only thing standing between them and a partially written
    file.
    """
    directory = Path(directory)
    payload = json.dumps(data, indent=2) + "\n"
    fd, temp_name = tempfile.mkstemp(
        dir=directory, prefix=f".{filename}.", suffix=".tmp"
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, directory / filename)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise
    _fsync_directory(directory)


def _write_atomic(
    directory: Path, state: "RunState", outcomes: Sequence["GateOutcome"]
) -> None:
    """Publish ``state`` with ``outcomes`` through fsync + ``os.replace`` (H0.1 Req 2)."""
    data = state.to_dict()
    data["gate_outcomes"] = [asdict(outcome) for outcome in outcomes]
    _publish_json(directory, STATE_FILENAME, data)


def _fsync_directory(directory: Path) -> None:
    """Best-effort fsync of the directory entry the rename created.

    Durability, not atomicity: the rename is already atomic for readers. A platform that
    cannot fsync a directory handle (or refuses the open) must not fail the write, which
    has completed.
    """
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def outcome_identity(outcome: "GateOutcome") -> tuple[Any, ...]:
    """A hashable identity for one outcome row — every recorded field, in order.

    Used only to recognise the *same* row seen twice (the in-memory copy a ``save``
    started from and the copy already on disk); it never merges two rows that differ in
    any field, because two gate runs that both executed a command are two pieces of
    evidence (H0.1 Req 3's dedup hazard).
    """
    return (
        outcome.key,
        tuple(outcome.command),
        outcome.tree,
        outcome.status,
        outcome.stage,
        outcome.at,
        outcome.exit_code,
        outcome.duration_seconds,
        outcome.summary,
        tuple(outcome.ignored),
    )


def merge_gate_outcomes(
    base: Iterable["GateOutcome"], extra: Iterable["GateOutcome"]
) -> list["GateOutcome"]:
    """``base`` in order, then every ``extra`` row not already among them, in order.

    Pure: neither argument is mutated and no I/O happens, so the merge is citable as a
    rule rather than a side effect. ``extra`` is the *newer* side (in-memory on a
    ``save``), but nothing is reordered or replaced: an outcome is evidence with the
    origin it recorded, so "newest wins per key" would silently delete a run (H0.1
    Req 3's trap).
    """
    merged = list(base)
    seen = {outcome_identity(outcome) for outcome in merged}
    for outcome in extra:
        identity = outcome_identity(outcome)
        if identity in seen:
            continue
        seen.add(identity)
        merged.append(outcome)
    return merged


def _load_if_present(directory: Path) -> "RunState | None":
    """The run on disk, or ``None`` when this is a run's first write."""
    if not state_path(directory).is_file():
        return None
    return load(directory)


#: The run id a ``--dry-run`` plans under (W1.2, docs/specs/05-run-state.md §9.4). A dry run creates no run, so it
#: mints no id either: the literal makes a plan's ``StageRecord.session_id`` deterministic
#: (``aidw-<planned>-<agent>-<stage>``), so two dry runs print identical output and a test can
#: pin it without stubbing the clock. Nothing is ever persisted under it — ``run_dir(runs_root,
#: PLANNED_RUN_ID)`` is a path no code creates.
PLANNED_RUN_ID = "<planned>"

#: The run-directory text a ``--dry-run`` plan renders where a real run's directory would go
#: (W1.2, docs/specs/05-run-state.md §9.4): ``review``'s manifest pointer, its publisher argv and ``fix``'s
#: per-iteration manifest / ``{closing_bodies}`` paths. A planned path is *named*, never
#: fabricated — a real-looking run id would name a run that does not exist. Real runs keep the
#: absolute ``run_dir(...)`` path (E7.3's PR 110), and because this text is relative, a stray
#: write would land in the working tree, which is why the tests assert none appears.
PLANNED_RUN_DIR_TEXT = "<run dir>"


def _new_run_state(
    run_id: str,
    repo_root: Path,
    workflow: str,
    *,
    task: dict[str, Any] | None,
    pr: dict[str, Any] | None,
    strict: bool,
    branch: str | None,
    toolkit_version: str | None,
    config_schema_version: int | None,
    config_hash: str | None,
) -> RunState:
    """The one run-record construction ``create_run`` and :func:`planned_run` share.

    Private and keyword-only so a new ``RunState`` field reaches a real run and a dry-run
    plan in the same edit; the two callers differ only in the run id they pass and whether
    they publish.
    """
    return RunState(
        run_id=run_id,
        workflow=workflow,
        created_at=utcnow_iso(),
        repo_root=str(repo_root),
        toolkit_version=toolkit_version,
        config_schema_version=config_schema_version,
        config_hash=config_hash,
        strict=strict,
        task=task or {},
        pr=pr or {},
        git={"branch": branch} if branch else {},
    )


def create_run(
    runs_root: Path,
    repo_root: Path,
    workflow: str,
    *,
    label: str,
    task: dict[str, Any] | None = None,
    pr: dict[str, Any] | None = None,
    strict: bool = False,
    branch: str | None = None,
    toolkit_version: str | None = None,
    config_schema_version: int | None = None,
    config_hash: str | None = None,
) -> RunState:
    state = _new_run_state(
        new_run_id(label, workflow),
        repo_root,
        workflow,
        task=task,
        pr=pr,
        strict=strict,
        branch=branch,
        toolkit_version=toolkit_version,
        config_schema_version=config_schema_version,
        config_hash=config_hash,
    )
    save(run_dir(runs_root, state.run_id), state)
    return state


def planned_run(
    runs_root: Path,
    repo_root: Path,
    workflow: str,
    *,
    label: str,
    task: dict[str, Any] | None = None,
    pr: dict[str, Any] | None = None,
    strict: bool = False,
    branch: str | None = None,
    toolkit_version: str | None = None,
    config_schema_version: int | None = None,
    config_hash: str | None = None,
) -> RunState:
    """A ``--dry-run``'s run record: ``create_run``'s exact arguments, with **no run** (W1.2).

    It returns the same :class:`RunState` under :data:`PLANNED_RUN_ID` and writes nothing —
    no run directory, no ``state.json`` — so a plan can never become a ``--resume`` target
    (docs/specs/05-run-state.md §9.4). The signature is deliberately identical to :func:`create_run`, argument
    for argument, so a caller picks one with ``planned_run if dry_run else create_run`` and
    the two cannot disagree about what a run records. ``runs_root`` and ``label`` are
    accepted and unused: they are the two inputs only a real run needs (its published path
    and its id), and dropping them would make the two calls differ at every call site.
    """
    return _new_run_state(
        PLANNED_RUN_ID,
        repo_root,
        workflow,
        task=task,
        pr=pr,
        strict=strict,
        branch=branch,
        toolkit_version=toolkit_version,
        config_schema_version=config_schema_version,
        config_hash=config_hash,
    )


def save(directory: Path, state: RunState) -> None:
    """Publish the whole run state, keeping every gate outcome already recorded.

    The workflow's writer. It reloads the file **inside** the lock and merges its
    ``gate_outcomes`` with the in-memory ones before publishing (H0.1 Req 3(i)): a
    ``RunState`` loaded at ``create_run`` is stale by the time a stage finishes, and a
    plain rewrite from it is what dropped every outcome an agent's ``aidw gate run``
    subprocess had appended. Everything else in ``state`` (stages, status, totals, the
    run's own fields) is the workflow's to write, so it is published as given.

    The merged list is also folded back into ``state`` so a long-lived workflow handle
    cites what its own agents recorded. A state file that cannot be read fails closed:
    overwriting it would delete evidence nobody could parse.
    """
    directory = Path(directory)
    with state_write_lock(directory):
        disk = _load_if_present(directory)
        merged = merge_gate_outcomes(
            disk.gate_outcomes if disk is not None else [], state.gate_outcomes
        )
        _write_atomic(directory, state, merged)
        state.gate_outcomes = merged


def append_gate_outcomes(
    directory: Path, outcomes: Sequence[GateOutcome]
) -> RunState:
    """Append gate outcomes to the run on disk without touching anything else.

    The CLI's writer (``aidw gate run``, H0.1 Req 3(ii)). It reloads the run *inside* the
    lock and changes only ``gate_outcomes``, so a stage record the workflow wrote between
    this process's initial load and this write survives — a full-state save of a stale
    ``RunState`` is exactly the other half of the symmetric loss. Rows are appended
    unconditionally: this process ran the command, so its outcome is new evidence even if
    an identical-looking row already exists.

    Returns the state as published, so the caller can report without a second read.
    """
    directory = Path(directory)
    with state_write_lock(directory):
        state = load(directory)
        for outcome in outcomes:
            state.record_gate_outcome(outcome)
        _write_atomic(directory, state, state.gate_outcomes)
    return state


def load(directory: Path) -> RunState:
    """Read a run's state. Lock-free by design: writers publish atomically.

    Refuses — with :class:`ValueError`, the one class :func:`list_runs` and
    ``aidw.observability.sync`` skip — a document that is not a JSON object, a record that is
    missing its identity, and a record whose list or mapping fields are the wrong shape —
    down to each stage/gate/outcome entry's own required keys and container values (Z95,
    one level deeper than Z94) — not only a ``schema_version`` mismatch
    (10-OB2.1, docs/specs/run-observability.md §9). A
    shape defect that escaped as ``AttributeError``/``TypeError`` would abort a caller's whole
    walk instead of skipping one damaged run.
    """
    data = json.loads(state_path(directory).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(
            f"malformed run record in {directory}: the document must be a JSON object"
        )
    version = data.get("schema_version")
    if version != SCHEMA_VERSION:
        raise ValueError(
            f"unsupported state schema_version {version!r} in {directory} "
            f"(expected {SCHEMA_VERSION})"
        )
    return RunState.from_dict(data)


def list_runs(runs_root: Path) -> list[RunState]:
    if not runs_root.is_dir():
        return []
    states: list[RunState] = []
    for directory in sorted(runs_root.iterdir()):
        if not state_path(directory).is_file():
            continue
        try:
            states.append(load(directory))
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return states


def find_run(runs_root: Path, run_id: str) -> RunState | None:
    directory = run_dir(runs_root, run_id)
    if state_path(directory).is_file():
        return load(directory)
    return None


def latest_for_branch(runs_root: Path, branch: str) -> RunState | None:
    matches = [s for s in list_runs(runs_root) if s.git.get("branch") == branch]
    return matches[-1] if matches else None


def list_chains(chains_root: Path) -> list[ChainRecord]:
    """Every readable chain record under ``chains_root``, in directory sort order.

    :func:`list_runs`' chain-record twin (contract §8): a chain-run id begins with its UTC
    stamp (docs/specs/08-decisions.md §17 Z49 (b)), so the sorted order is chronological and the **last** match is
    the newest. An unreadable record is skipped rather than raised on — one torn or
    hand-damaged directory must not make every other run unresumable — and a missing chains
    tree is the empty list, exactly as an absent ``runs/`` is.
    """
    if not chains_root.is_dir():
        return []
    records: list[ChainRecord] = []
    for directory in sorted(chains_root.iterdir()):
        if not chain_path(directory).is_file():
            continue
        try:
            records.append(load_chain(directory))
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return records


def latest_chain_for_branch(
    chains_root: Path, chain: str, branch: str | None
) -> ChainRecord | None:
    """The newest chain record for ``chain`` **and** ``branch``, or ``None`` (§9).

    :func:`latest_for_branch`'s chain-record twin, with two rules that make it a resume
    selection rather than a lookup. Every worktree of a repository shares one
    ``<state root>/<repo-slug>/chains/``, so a chain-name-only match could adopt a sibling
    worktree's run and skip steps that never ran there; the branch is therefore part of the
    equality (docs/specs/08-decisions.md §17 Z63 (a)). And because records written before the key existed carry
    ``null``, a record with **no** recorded branch never matches — even when the
    invocation's branch is also ``null``: plain ``==`` would let ``None == None`` adopt a
    detached sibling's run, which is precisely the fail-closed case §9 names. ``--resume``
    with no match is exit 2, never a fresh run.
    """
    if branch is None:
        return None
    matches = [
        record
        for record in list_chains(chains_root)
        if record.chain == chain and record.branch == branch
    ]
    return matches[-1] if matches else None


def resume_line(run_id: str, workflow: str, branch: str) -> str:
    """The line a workflow prints when it adopts an existing run (X3.2 req 5).

    Names both halves of the adoption: the run that was taken over, and the rule that
    selected it — the most recent run of **that workflow** for **that branch**. The
    selection itself stays each workflow's own workflow-filtered lookup
    (``implement._latest_implement_run``, ``prompt._latest_prompt_run``); the unfiltered
    :func:`latest_for_branch` would adopt a sibling ``exec``/``review`` run for the same
    branch, which is why the rule is printed rather than implied. Pure: strings in, one
    line out; neither workflow owns the wording.
    """
    return f"resume: {run_id} (the most recent `{workflow}` run for branch `{branch}`)"


def session_id(run_id: str, agent_id: str, stage_name: str, *, shared: bool) -> str:
    base = f"aidw-{run_id}-{agent_id}"
    return base if shared else f"{base}-{stage_name}"


# --------------------------------------------------------------------------- #
# The chain record (07-C4.1, docs/specs/chain-contract.md §8, docs/specs/05-run-state.md §§9.1, 9.2, docs/specs/08-decisions.md §17)
# --------------------------------------------------------------------------- #

#: The chain record's **own** schema version (docs/specs/08-decisions.md §17 Z49 (a), contract §8). Never
#: :data:`SCHEMA_VERSION`: :func:`load` refuses a mismatch with ``!=``, so borrowing the run
#: record's constant would let a later chain-record bump invalidate every ``state.json`` on
#: disk. The two records move independently, and each refuses only its own version.
CHAIN_SCHEMA_VERSION = 1

#: The chain record, relative to the chain run directory (contract §8).
CHAIN_FILENAME = "chain.json"

#: The chain record's writer mutex, colocated with the record it protects (docs/specs/08-decisions.md §17
#: Z49 (c), docs/specs/05-run-state.md §9.1's non-conflation): never under ``locks/`` — that tree holds one
#: worktree lock per resolved worktree path — and never the worktree lock itself, which the
#: chain does not hold at all (§8.6).
CHAIN_LOCK_FILENAME = "chain.json.lock"

#: The id a ``--dry-run`` plans a chain record under (07-C4.1 Req 5). The same literal
#: :data:`PLANNED_RUN_ID` uses, for the same reason: a plan mints no id, so two dry runs
#: print identical output and no directory is ever created under it.
PLANNED_CHAIN_RUN_ID = PLANNED_RUN_ID

#: The row fields one **attempt** snapshots, in persisted order. ``id``/``type``/``workflow``
#: are the step's identity and are never re-observed; everything here is what one dispatch
#: observed and what a resumed chain must keep visible (contract §8's attempt history).
_ATTEMPT_FIELDS = (
    "status",
    "started_at",
    "ended_at",
    "exit_code",
    "run_id",
    "args",
    "gate",
    "skip_reason",
)


# ``_object_list``/``_object_field`` — the shape refusals both records share — sit beside
# ``_filter`` above, in the run-state half of this module: one implementation so the two
# records cannot drift into two strictness regimes (Z94).


def published_inputs(inputs: Mapping[str, Any]) -> dict[str, Any]:
    """A chain's resolved inputs in the record's **published** form (docs/specs/08-decisions.md §17 Z50).

    A ``path`` input is a :class:`pathlib.Path` at the CLI and a string in ``chain.json``, so
    comparing an invocation's inputs against a record's must compare the form the record
    actually stored or a valid ``--resume`` would mismatch on every ``path`` input. One
    function, used by the writer (:func:`_new_chain_record`) and by C6.1's resume match, so
    the two can never disagree about what an input's published form is.
    """
    return {str(name): _json_value(value) for name, value in dict(inputs).items()}


def _json_value(value: Any) -> Any:
    """``value`` as JSON can carry it: a :class:`pathlib.Path` becomes the string it named.

    A ``path`` chain input is resolved by ``aidw.cli._resolve_chain_inputs`` to a
    :class:`pathlib.Path` (docs/specs/08-decisions.md §17 Z46 (a)), and the dispatch-side ``args`` carry the same
    resolved values, while the record is JSON. Publishing the string keeps the file writable
    and ``load_chain`` returns exactly what was published, so a resumed chain and its record
    never disagree about the path they ran with. Mappings and sequences are rebuilt (never
    aliased) for the same reason; every other JSON scalar passes through untouched.
    """
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


@dataclass
class ChainStepPlan:
    """One step of a chain, as :func:`create_chain_run` receives it (07-C4.1 Req 3).

    A **plain descriptor** — the step ``id``, the step ``type`` and, for a ``workflow`` step,
    the declared workflow name (contract §3.1). Deliberately *not*
    :class:`aidw.chain_registry.StepDefinition`: this module imports nothing from ``aidw``, and
    taking that type would add its first ``aidw`` edge. The engine (C4.2) adapts its loaded
    definitions into these at its call site, which is where that coupling belongs.
    """

    id: str
    type: str
    workflow: str | None = None


@dataclass
class ChainStepAttempt:
    """One dispatch of a chain step, kept after the fact (contract §8's attempt history).

    Field-for-field the observable half of :class:`ChainStepRow`, minus the step's identity:
    a re-run appends a new attempt rather than overwriting the previous one, so the record
    still shows what the failed attempt actually ran with.
    """

    status: str = PLANNED
    started_at: str | None = None
    ended_at: str | None = None
    exit_code: int | None = None
    run_id: str | None = None
    args: dict[str, Any] | None = None
    gate: dict[str, Any] | None = None
    skip_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "exit_code": self.exit_code,
            "run_id": self.run_id,
            "args": _json_value(self.args),
            "gate": _json_value(self.gate),
            "skip_reason": self.skip_reason,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChainStepAttempt":
        return cls(**_filter(cls, data))


@dataclass
class ChainStepRow:
    """One step of a chain run: its identity, its current attempt, and its history.

    ``id``/``type``/``workflow`` are the step the chain declared; everything from ``status``
    down is what the *latest* attempt observed, ``None`` until the engine dispatches it
    (contract §8). ``args`` is the **resolved** form and is ``None`` on a ``planned`` row:
    contract §5.2 resolves a step's args only at dispatch — a token may name an earlier
    step's output or a repo-state built-in that does not exist before the first step — so the
    declared form here would mislabel it as resolved (docs/specs/08-decisions.md §17 Z50). ``gate``,
    ``skip_reason`` and ``artifacts`` are additive seats for the step types that record them
    (C5.1/C5.2) and are ``null`` until then. ``artifacts`` is a ``script`` step's map of
    ``{<name>: <resolved path>}`` — written when the step runs, ``null`` before it, at the
    record's existing ``schema_version`` because §8 allows an additive key (docs/specs/08-decisions.md §17
    Z57 (a)). The attempt history does not repeat it: :data:`_ATTEMPT_FIELDS` is what one
    dispatch observed, and C6.1's resume reads the row's recorded paths.
    """

    id: str
    type: str
    workflow: str | None = None
    status: str = PLANNED
    started_at: str | None = None
    ended_at: str | None = None
    exit_code: int | None = None
    run_id: str | None = None
    args: dict[str, Any] | None = None
    gate: dict[str, Any] | None = None
    skip_reason: str | None = None
    artifacts: dict[str, Any] | None = None
    attempts: list[ChainStepAttempt] = field(default_factory=list)

    @property
    def succeeded(self) -> bool:
        """Whether this step is *done* — the one question a resume asks (contract §8/§9).

        A row a killed process left ``running`` is not success, and neither is ``planned``,
        ``failed`` or ``skipped``: only the recorded :data:`SUCCEEDED` is, so a resume re-runs
        the step that never finished rather than trusting the absence of a failure.
        """
        return self.status == SUCCEEDED

    def archive_attempt(self) -> ChainStepAttempt | None:
        """Snapshot this row's current observation into :attr:`attempts` (contract §8).

        A resumed chain **appends** to the record rather than replacing it, so C6.1 calls this
        before it restarts a step and the failed attempt stays visible beside the re-run.
        Returns the archived attempt, or ``None`` for a row that has not observed anything yet
        — a ``planned`` row with no timing, exit code, ``run_id``, ``args``, gate decision or
        skip reason is not an attempt, and fabricating one would put a dispatch in the history
        that never happened. The row's identity and its current observation are left in place:
        the caller decides the next attempt's status, so this is a snapshot, not a transition.
        """
        observed = any(getattr(self, name) for name in _ATTEMPT_FIELDS[1:])
        if self.status == PLANNED and not observed:
            return None
        snapshot: dict[str, Any] = {}
        for name in _ATTEMPT_FIELDS:
            value = getattr(self, name)
            snapshot[name] = dict(value) if isinstance(value, dict) else value
        attempt = ChainStepAttempt(**snapshot)
        self.attempts.append(attempt)
        return attempt

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "workflow": self.workflow,
            "status": self.status,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "exit_code": self.exit_code,
            "run_id": self.run_id,
            "args": _json_value(self.args),
            "gate": _json_value(self.gate),
            "skip_reason": self.skip_reason,
            "artifacts": _json_value(self.artifacts),
            "attempts": [attempt.to_dict() for attempt in self.attempts],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChainStepRow":
        scalar = _filter(cls, data)
        # Missing optional fields keep their ``None`` defaults, so a partial record written
        # before a field existed still loads at the same schema version (contract §8).
        scalar["attempts"] = [
            ChainStepAttempt.from_dict(attempt)
            for attempt in _object_list(data, "attempts", record="chain")
        ]
        return cls(**scalar)


@dataclass
class ChainRecord:
    """A chain run's record: what ran, how far it got, and what each attempt ran with.

    One chain run is ``<state root>/<repo-slug>/chains/<chain-run-id>/chain.json`` (contract
    §8): machine-local and never committed, written before the first step. The key spellings
    are this record's own — §8 fixes *what* it carries, docs/specs/08-decisions.md §17 Z50 fixes *how* — and a
    §8 does not name may be added additively (``null`` when absent) at the same
    ``schema_version``. Nothing derives run state from here: ``state.json`` stays the authority
    inside a step.
    """

    chain: str
    chain_run_id: str
    inputs: dict[str, Any] = field(default_factory=dict)
    schema_version: int = CHAIN_SCHEMA_VERSION
    steps: list[ChainStepRow] = field(default_factory=list)
    #: The chain run's **run branch** (``derive_branch_name`` when the chain declares
    #: ``phase``/``task``, else the invoking worktree's branch, else ``null``), recorded so a
    #: ``--resume`` can adopt the newest record for *this* worktree rather than a sibling's
    #: (docs/specs/08-decisions.md §17 Z63 (a), contract §9). Additive at the same ``schema_version`` (§8): a
    #: record written before it carries ``null``, and ``null`` never adopts — the fail-closed
    #: direction, because a detached sibling's run must not be taken over.
    branch: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "chain": self.chain,
            "chain_run_id": self.chain_run_id,
            "branch": self.branch,
            "inputs": _json_value(self.inputs),
            "steps": [row.to_dict() for row in self.steps],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChainRecord":
        missing = [
            key for key in ("chain", "chain_run_id") if not isinstance(data.get(key), str)
        ]
        if missing:
            # Fail closed: an unidentified record is not a record, and inventing a name or an
            # id would make the file resumable under a run that never existed.
            raise ValueError(
                f"incomplete chain record: missing or non-string {', '.join(missing)}"
            )
        inputs = data.get("inputs")
        if not isinstance(inputs, Mapping):
            # Only a missing key or an explicit null keeps the {} default; any other value —
            # including falsy ones like [], 0, "" or false — is a wrong shape, not an
            # omission. A resume acting on silently empty inputs is the half-parse hazard
            # the fail-closed rule exists to prevent (docs/specs/08-decisions.md §17 Z50).
            if inputs is not None:
                raise ValueError("malformed chain record: 'inputs' must be an object")
            inputs = {}
        branch = data.get("branch")
        if branch is not None and not isinstance(branch, str):
            # Like ``inputs``: an absent key (or an explicit null) keeps the ``None`` default,
            # any other shape is a wrong shape rather than an omission. A resume selecting on
            # a silently mangled branch would adopt a record it cannot place (§9).
            raise ValueError("malformed chain record: 'branch' must be a string or null")
        return cls(
            chain=data["chain"],
            chain_run_id=data["chain_run_id"],
            inputs=dict(inputs),
            schema_version=data.get("schema_version", CHAIN_SCHEMA_VERSION),
            steps=[
                ChainStepRow.from_dict(row)
                for row in _object_list(data, "steps", record="chain")
            ],
            branch=branch,
        )

    def step(self, step_id: str) -> ChainStepRow | None:
        for row in self.steps:
            if row.id == step_id:
                return row
        return None

    def record_step(self, row: ChainStepRow) -> ChainStepRow:
        """Upsert one row by step id, mirroring :meth:`RunState.record_stage`."""
        existing = self.step(row.id)
        if existing is not None:
            self.steps[self.steps.index(existing)] = row
        else:
            self.steps.append(row)
        return row

    def with_steps(self, steps: Iterable[ChainStepRow]) -> "ChainRecord":
        """A copy of this record carrying ``steps``, so a save never mutates its input."""
        return ChainRecord(
            chain=self.chain,
            chain_run_id=self.chain_run_id,
            inputs=dict(self.inputs),
            schema_version=self.schema_version,
            steps=list(steps),
            # Field-by-field, so every field must be named here: a rebuilt record that forgot
            # ``branch`` would drop the key on the very next ``save_chain`` (Z63 (a)'s
            # half-idiom, pinned by ``tests/test_chain_state.py``).
            branch=self.branch,
        )


def chain_dir(chains_root: Path, chain_run_id: str) -> Path:
    return Path(chains_root) / chain_run_id


def chain_path(directory: Path) -> Path:
    """``<chain run dir>/chain.json`` — the one record of one chain run (contract §8)."""
    return Path(directory) / CHAIN_FILENAME


def chain_lock_path(directory: Path) -> Path:
    """``<chain run dir>/chain.json.lock``: colocated with the record, never in ``locks/``."""
    return Path(directory) / CHAIN_LOCK_FILENAME


@contextmanager
def chain_write_lock(
    directory: Path, *, timeout: float = STATE_LOCK_TIMEOUT_SECONDS
) -> Iterator[None]:
    """Hold the chain record's writer mutex across a full read-modify-write.

    ``<chain dir>/chain.json.lock`` by the ``state.json.lock`` convention (docs/specs/08-decisions.md §17
    Z49 (c), docs/specs/05-run-state.md §9.2): colocated with the file it protects, never under ``locks/`` (one
    worktree lock per resolved worktree path) and never the worktree lock, which a chain does
    not hold (docs/specs/04-workflows.md §8.6). Same flock loop, same bounded wait, same "never nest"
    restriction as :func:`state_write_lock` — a chain run has one writer, so a nested acquire
    would only wait for itself.
    """
    with _write_lock(directory, CHAIN_LOCK_FILENAME, timeout=timeout):
        yield


def _write_chain_atomic(directory: Path, record: ChainRecord) -> None:
    """Publish a chain record through the same fsync + ``os.replace`` as ``state.json``.

    A direct ``write_text`` would reopen the torn-read window the lock convention exists to
    close, and ``load_chain`` takes no lock.
    """
    _publish_json(Path(directory), CHAIN_FILENAME, record.to_dict())


def merge_chain_attempts(
    base: Iterable[ChainStepAttempt], extra: Iterable[ChainStepAttempt]
) -> list[ChainStepAttempt]:
    """``base`` in order, then every ``extra`` attempt not already among them, in order.

    Pure: neither argument is mutated and no I/O happens. Only *identical* attempts collapse;
    two attempts that differ in any field both survive, because two dispatches are two pieces
    of evidence and the record's job is to show what each one actually ran with (contract §8).
    ``base`` is the older side (already on disk), so the history keeps its chronological order.
    """
    merged = list(base)
    for attempt in extra:
        if not any(attempt == seen for seen in merged):
            merged.append(attempt)
    return merged


def _copy_row(
    row: ChainStepRow, attempts: list[ChainStepAttempt] | None = None
) -> ChainStepRow:
    """A copy of ``row`` (optionally with other ``attempts``) — never the argument itself."""
    return ChainStepRow(
        id=row.id,
        type=row.type,
        workflow=row.workflow,
        status=row.status,
        started_at=row.started_at,
        ended_at=row.ended_at,
        exit_code=row.exit_code,
        run_id=row.run_id,
        args=row.args,
        gate=row.gate,
        skip_reason=row.skip_reason,
        artifacts=row.artifacts,
        attempts=list(row.attempts if attempts is None else attempts),
    )


def merge_chain_steps(
    base: Iterable[ChainStepRow], extra: Iterable[ChainStepRow]
) -> list[ChainStepRow]:
    """Merge the rows already on disk (``base``) into the rows being published (``extra``).

    ``extra`` wins a shared row's identity and current observation — the engine is the
    authority for what its step is doing now — while that row's ``attempts`` are the lossless
    union of both sides (``base`` first), so an attempt already recorded survives a writer
    that loaded the record before it existed (contract §8: a resumed chain appends, never
    replaces). A ``base`` row whose id ``extra`` does not carry is kept **in place** and a row
    ``base`` never saw is appended in ``extra``'s order: earlier rows are evidence and are not
    discarded. Pure: neither argument is mutated.
    """
    incoming = {row.id: row for row in extra}
    merged: list[ChainStepRow] = []
    for row in base:
        replacement = incoming.pop(row.id, None)
        if replacement is None:
            merged.append(row)
        else:
            merged.append(
                _copy_row(
                    replacement,
                    merge_chain_attempts(row.attempts, replacement.attempts),
                )
            )
    merged.extend(incoming.values())
    return merged


def _new_chain_record(
    chain_run_id: str,
    chain: str,
    inputs: Mapping[str, Any],
    steps: Sequence[ChainStepPlan],
    *,
    branch: str | None = None,
) -> ChainRecord:
    """The one chain-record construction :func:`create_chain_run` and
    :func:`planned_chain_run` share.

    Private so a new ``ChainRecord`` field reaches a real run and a dry-run plan in the same
    edit; the two callers differ only in the id they pass and whether they publish. Every step
    starts as a ``planned`` row carrying the declared workflow name (contract §3.1) with
    everything dispatch produces still ``None``; ``inputs`` is copied and normalised so neither
    the caller's mapping nor a ``path`` input's :class:`pathlib.Path` leaks into the record.

    The workflow name is **normalised by step type**, not passed through: it is recorded only
    when ``plan.type == "workflow"`` and forced to ``None`` otherwise (docs/specs/08-decisions.md §17 Z50, §3.1's
    row field). A *declared* chain can never carry a stale name on a ``gate``/``script`` step —
    :data:`aidw.chain_registry.STEP_KEYS` gives those types no ``workflow`` key, so the loader
    refuses it and the descriptor's value is already ``None``. The normalisation is therefore
    free, and it is kept because this module accepts plain :class:`ChainStepPlan` descriptors
    from any caller (docs/specs/08-decisions.md §17 Z50: ``state.py`` imports nothing from ``aidw``, so it cannot
    lean on the loader's refusal) and because the persisted invariant — the field is meaningful
    only on a ``workflow`` row — must hold for a hand-built plan too, rather than depending on
    every future call site having built it correctly.
    """
    return ChainRecord(
        chain=chain,
        chain_run_id=chain_run_id,
        inputs=published_inputs(inputs),
        branch=branch,
        steps=[
            ChainStepRow(
                id=plan.id,
                type=plan.type,
                workflow=plan.workflow if plan.type == "workflow" else None,
            )
            for plan in steps
        ],
    )


#: Same-second collisions one chain name tolerates before its id space is exhausted:
#: ``<utc-stamp>-<chain>-chain`` plus ``-002`` … ``-999`` (docs/specs/08-decisions.md §17 Z65).
CHAIN_RUN_ID_COLLISION_LIMIT = 999


def _claim_chain_directory(chains_root: Path, chain: str) -> Path:
    """Create a chain run directory whose id no other record already holds (docs/specs/08-decisions.md §17 Z65).

    The chain run id is ``new_run_id(chain, "chain")`` — a UTC-**second** stamp — so two
    invocations inside one second mint the same id. Sharing one directory is not a harmless
    merge: ``save_chain`` accepts a record whose ``chain_run_id`` matches the one on disk, so
    the second run would publish over the first, and contract §9's "``--from`` alone starts a
    new chain record — the previous record stays on disk, uncontinued" would be false. The id
    is therefore disambiguated by digits on the **end** (``…-chain-002``): the stamp stays
    first, so directory sort order stays chronological, which is what C6.1's
    :func:`latest_chain_for_branch` reads the newest record from — a suffix that sorted
    before the id it extends would adopt an older run. Hence the zero padding: unpadded
    ``-10`` sorts before ``-2``.

    ``mkdir(exist_ok=False)`` is the claim rather than a ``Path.exists`` test, so it is atomic:
    two processes racing inside the same second cannot pick one id, and the loser never writes
    a partial record. The directory is allocated **before** the record is published, so the
    winner's ``save_chain`` write lands in a directory it owns.
    """
    base = new_run_id(chain, "chain")
    for suffix in range(1, CHAIN_RUN_ID_COLLISION_LIMIT + 1):
        candidate = base if suffix == 1 else f"{base}-{suffix:03d}"
        directory = chain_dir(chains_root, candidate)
        try:
            directory.mkdir(parents=True, exist_ok=False)
        except FileExistsError:
            continue
        return directory
    raise RuntimeError(
        f"cannot mint a chain run id for `{chain}`: {CHAIN_RUN_ID_COLLISION_LIMIT} "
        f"ids are taken for `{base}` (the same UTC second, plus every suffix), so this "
        f"run cannot be recorded under {chains_root}"
    )


def create_chain_run(
    chains_root: Path,
    chain: str,
    inputs: Mapping[str, Any],
    steps: Sequence[ChainStepPlan],
    *,
    branch: str | None = None,
) -> ChainRecord:
    """Create a chain run's record **before its first step** (contract §8).

    Writes ``<chains root>/<chain-run-id>/chain.json`` — the chains root being
    ``<state root>/<repo-slug>/chains``, accepted exactly as :func:`create_run` accepts
    ``runs_root``, so the record never lands in a working tree. The id is minted with
    ``new_run_id(chain, "chain")`` (docs/specs/08-decisions.md §17 Z49 (b)), whose leading ``<utc-stamp>`` keeps
    the directory order chronological for C6.1's newest-record selection, and it is carried
    **inside** the payload as well as in the directory name so a record is never identified by
    its path alone. A second invocation inside the same UTC second mints the same stamp, so
    :func:`_claim_chain_directory` adds a numeric suffix instead of sharing the directory —
    otherwise this create would silently continue the previous record (docs/specs/08-decisions.md §17 Z65).

    ``branch`` is the run branch the resume selection matches on (contract §9, docs/specs/08-decisions.md §17
    Z63 (a)); it is a keyword with a ``None`` default, so every pre-C6.1 caller keeps working
    and a caller that cannot name a branch records the fail-closed ``null``.

    One ``planned`` row per step: the declared workflow name is recorded from the start on a
    ``workflow`` row and is ``None`` on a ``gate``/``script`` row, which has no workflow to
    declare (contract §3.1 — the name is known from the chain definition, so it is recorded
    here rather than deferred to dispatch; ``_new_chain_record`` normalises the field by step
    type, docs/specs/08-decisions.md §17 Z50), while timing, exit code,
    ``run_id``, resolved ``args``, the gate decision and the skip reason stay at their
    pre-dispatch values. ``args`` is deliberately **not** the declared form: contract §5.2
    resolves a step's args only at dispatch, and the declared form may name an earlier step's
    output that does not exist yet, so the dispatch-side :func:`save_chain` update records the
    resolved value and C6.1's provenance read depends on that distinction.
    """
    directory = _claim_chain_directory(chains_root, chain)
    record = _new_chain_record(directory.name, chain, inputs, steps, branch=branch)
    save_chain(directory, record)
    return record


def planned_chain_run(
    chains_root: Path,
    chain: str,
    inputs: Mapping[str, Any],
    steps: Sequence[ChainStepPlan],
    *,
    branch: str | None = None,
) -> ChainRecord:
    """A ``--dry-run``'s chain record: :func:`create_chain_run`'s arguments, no record.

    It returns the same :class:`ChainRecord` under :data:`PLANNED_CHAIN_RUN_ID` and writes
    nothing — no chain directory, no ``chain.json`` — so a plan can never become a resume
    target (docs/specs/05-run-state.md §9.4). The signature is deliberately identical to
    :func:`create_chain_run`, argument for argument, so a caller picks one with ``planned_
    chain_run if dry_run else create_chain_run`` and the two cannot disagree about what a chain
    run records. ``chains_root`` is accepted and unused: it is the one input only a real run
    needs (its published path), and dropping it would make the two calls differ at every call
    site.
    """
    return _new_chain_record(PLANNED_CHAIN_RUN_ID, chain, inputs, steps, branch=branch)


def _load_chain_if_present(directory: Path) -> ChainRecord | None:
    """The chain record on disk, or ``None`` when this run's directory is new."""
    if not chain_path(directory).is_file():
        return None
    return load_chain(directory)


def save_chain(directory: Path, record: ChainRecord) -> None:
    """Publish a chain record, keeping every row and attempt already on disk.

    The chain record's writer (the engine, C4.2), so it publishes the whole record rather
    than appending one field the way :func:`append_gate_outcomes` does — but it is **not**
    :func:`save`: ``gate_outcomes`` is a ``RunState``-specific list (H0.1 Req 3) and a chain
    record has no such rows to merge.

    What it does merge is the row set and each row's attempt history
    (:func:`merge_chain_steps`), because a resumed chain **appends** to the record rather than
    replacing it (contract §8): an in-memory record loaded before the failed attempt was
    written must not publish over it. Unlike :func:`save`, that merge is not folded back into
    the caller's record — ``record`` is never mutated, so a caller that keeps writing keeps
    its own copy. Two fail-closed refusals: a ``chain.json`` that cannot be read (or carries
    another schema version) aborts the write rather than overwriting evidence nobody could
    parse, and a record for one chain run never overwrites another's directory.
    """
    directory = Path(directory)
    with chain_write_lock(directory):
        disk = _load_chain_if_present(directory)
        if disk is None:
            _write_chain_atomic(directory, record)
            return
        if disk.chain_run_id != record.chain_run_id:
            raise ValueError(
                f"refusing to publish chain run {record.chain_run_id!r} over "
                f"{disk.chain_run_id!r} in {directory}"
            )
        merged = record.with_steps(merge_chain_steps(disk.steps, record.steps))
        _write_chain_atomic(directory, merged)


def load_chain(directory: Path) -> ChainRecord:
    """Read a chain run's record. Lock-free by design: the writer publishes atomically.

    The schema-version refusal is :func:`load`'s, ``!=`` and on the record's **own** constant
    (docs/specs/08-decisions.md §17 Z49 (a)): an unsupported version raises :class:`ValueError` rather than
    loading a record whose keys may mean something else. An unreadable file raises too
    (``OSError``, ``json.JSONDecodeError``) — a half-parsed record is worse than a refusal,
    because a resume would act on it.
    """
    data = json.loads(chain_path(directory).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        # The same top-level refusal :func:`load` makes, so both records answer a non-object
        # document with ``ValueError`` and ``list_chains``/``list_runs`` skip it alike (Z94).
        raise ValueError(
            f"malformed chain record in {directory}: the document must be a JSON object"
        )
    version = data.get("schema_version")
    if version != CHAIN_SCHEMA_VERSION:
        raise ValueError(
            f"unsupported chain schema_version {version!r} in {directory} "
            f"(expected {CHAIN_SCHEMA_VERSION})"
        )
    return ChainRecord.from_dict(data)
