"""Human-readable reporting for stages, outcomes and agent invocations (docs/specs/05-run-state.md §9, docs/specs/06-configuration.md §14, docs/specs/run-observability.md §3.3).

Workflows print one *stage block* per agent invocation: which stage ran, which model
answered, how much it cost, and where its output landed. The block is derived from the
stage record (and therefore from ``stages/<name>.meta.json``), so the live output and the
recorded evidence cannot drift apart.

The two run-outcome renderers (:func:`outcome_line`, :func:`final_status_line`) live here for
the same reason: docs/specs/run-observability.md §3.3 requires **one** formatter for every
surface that prints a classified run, so ``aidw runs list``/``show``, each workflow's final
status line and the later OB3 views cannot word the same outcome differently (Z88(a)).

So do the three run-observability text views, :func:`summary_lines`, :func:`stats_lines` and
:func:`failures_lines` (10-OB3.1/10-OB3.2, docs/specs/run-observability.md §6.2, §7, §7.1):
they render the query functions' frozen containers and own the whole text form — column
selection, labels and number formatting — so a CLI, a TUI and an HTTP view print the same
thing from the same structure (Z105(b), Z107(c), Z108(g), Z109(2)). Rounding here is
*presentation only*: the stored aggregates are never re-rounded into each other (Z105(iii)).

``aidw runs show``'s rendering is here for one further reason (10-OB4.1,
docs/specs/run-observability.md §6.3, Z112(e)): the dashboard's detail panel is that same
rendering, from the run's own ``state.json``, so the two surfaces cannot disagree about a
run — including the Pi-log recovery (:func:`recovered_stage`) a record written before
``tool_seconds`` existed needs. :func:`show_lines` and :func:`show_dict` are the two forms
of it, and both render the *recovered* stages, which is what keeps the text and ``--json``
agreeing on such a record (AC-10).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

from aidw import lock as lock_mod
from aidw import pi as pi_mod
from aidw.cost import is_unpriced, total_tokens
from aidw.observability import FailuresView, StatGroup, StatsView, SummaryView
from aidw.outcome import Outcome, classify_run
from aidw.state import (
    PLANNED,
    RUNNING,
    SKIP_REASON_KEY,
    SKIPPED,
    SUCCEEDED,
    GateOutcome,
    RunState,
    StageRecord,
)

#: §7's three aggregations, keyed by the `aidw runs stats --by` value (§6.2). The value is
#: the ``StatsView`` field it renders, so the selection is a *lookup* and never a branch on
#: the CLI's spelling. One vocabulary for the CLI's validation and this renderer.
STATS_GROUPINGS: dict[str, str] = {
    "model": "by_model",
    "day": "by_day",
    "workflow": "by_workflow",
}

#: §7's metrics in the order `--metric all` prints them; `--metric` selects columns only.
STATS_METRICS: tuple[str, ...] = ("cost", "tokens", "duration")

#: The value of `--metric` that means "every column" (§6.2's default).
STATS_METRIC_ALL = "all"

# §9's notes are constants here, not inline strings at their two call sites, because the CLI
# view prints them on stderr and the dashboard shows them in its in-app status area (§6.3,
# Z107(f), Z112(f)): one condition must not be worded two ways.
def index_unreadable_note(count: int) -> str:
    """``note: N run(s) could not be read …`` — §9's skipped-damaged-run note."""
    return f"note: {count} run(s) could not be read and are left out of the index"


#: §9's note for a sync lock a peer held past the timeout: the view reads the existing DB
#: and says so. Same one-wording rule as :func:`index_unreadable_note` (Z107(e), Z112(f)).
INDEX_LAGGING_NOTE = (
    "note: another sync holds the index lock; showing the last synced numbers, "
    "which may lag it"
)

#: Field order for the one-line usage summary.
_USAGE_FIELDS = (
    ("total_tokens", "total"),
    ("input_tokens", "in"),
    ("output_tokens", "out"),
    ("cache_read", "cache_read"),
    ("cache_write", "cache_write"),
    ("reasoning", "reasoning"),
)


def outcome_line(outcome: Outcome) -> str:
    """``outcome`` or ``outcome (reason)`` — §3.3's one rendering of a classified run.

    The parenthetical is printed **exactly** when ``Outcome.reason`` is not ``None`` and
    never otherwise (Z88(a)): ``succeeded`` and ``running`` carry no reason and print bare,
    while ``aborted`` and ``interrupted`` carry their own word as the reason and therefore
    print ``aborted (aborted)`` / ``interrupted (interrupted)``. No surface may special-case
    that redundancy away and no surface may format its own string — this is the one
    formatter (docs/specs/run-observability.md §3.3).
    """
    if outcome.reason is None:
        return outcome.outcome
    return f"{outcome.outcome} ({outcome.reason})"


def final_status_line(state: RunState) -> str:
    """``status: <outcome> (<reason>)`` — a workflow's terminal status line (Z88(c)).

    Classified with ``lock_held=False`` because the line is printed on the way out of a
    workflow that has already written its terminal state: the process is this run's own and
    is no longer live, so a ``running`` record here is an interruption, not an active run.
    The form is :func:`outcome_line`'s, so the line is bare for ``succeeded`` — the workflow
    suites pin both halves of that rule.
    """
    return f"status: {outcome_line(classify_run(state, lock_held=False))}"


def short_count(value: int) -> str:
    """Compact token counts: ``50641`` -> ``50.6k``."""
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"{value / 1_000:.1f}k"
    return str(value)


def usage_line(usage: dict[str, Any] | None) -> str:
    """One line of usage counters, or ``""`` when nothing was measured."""
    if not usage:
        return ""
    parts = [
        f"{label}={short_count(int(usage.get(key, 0) or 0))}"
        for key, label in _USAGE_FIELDS
    ]
    cost = float(usage.get("cost_usd", 0.0) or 0.0)
    parts.append(f"cost=${cost:.4f}")
    return " ".join(parts)


def throughput(record: StageRecord) -> str | None:
    """``"47.1 out-tok/s"`` for a stage, or ``None`` when it was not measured."""
    value = record.output_tokens_per_second
    if value is None:
        return None
    return f"{value:.1f} out-tok/s"


def timing_line(record: StageRecord) -> str:
    """``"ai=176.5s tools=183.2s"`` — stage wall time split by activity (docs/specs/05-run-state.md §9.2).

    ``tools`` is ``tool_seconds`` (time Pi spent executing tool calls). ``ai`` is the
    complement of the stage's ``duration_seconds``: model prefill, generation and
    provider wait, plus subprocess startup. The two terms therefore account for the whole
    stage, which is more useful than the narrower ``generation_seconds`` (streaming only,
    prefill excluded). When ``tool_seconds`` was not measured the tools term is omitted
    and ``ai`` falls back to ``generation_seconds``, so a record without either field
    yields an empty line rather than a fabricated split.
    """
    tools = record.tool_seconds
    parts = []
    if tools is not None and record.duration_seconds is not None:
        parts.append(f"ai={max(0.0, record.duration_seconds - tools):g}s")
    elif record.generation_seconds is not None:
        parts.append(f"ai={record.generation_seconds:g}s")
    if tools is not None:
        parts.append(f"tools={tools:g}s")
    return " ".join(parts)


def tool_breakdown_line(breakdown: dict[str, float] | None) -> str:
    """``"bash=95.2s read=60.1s edit=20s"`` — per-tool shares of stage tool time.

    Names arrive longest-first from :func:`aidw.pi.tool_breakdown`; the empty string is
    returned for a stage that made no tool calls, so a caller can skip the line.
    """
    if not breakdown:
        return ""
    return " ".join(f"{name}={seconds:g}s" for name, seconds in breakdown.items())


def cost_note(model: str, usage: dict[str, Any] | None) -> str | None:
    """Warn about token spend with no recorded cost (docs/specs/05-run-state.md §9.2).

    ``None`` when the stage was priced, measured nothing, or runs on a local provider,
    so the note appears only where a zero cost is suspicious rather than true.
    """
    if not is_unpriced(model, usage):
        return None
    return (
        f"{short_count(total_tokens(usage))} tokens with $0.0000 cost — {model} has no "
        'pricing; check models.json (a "models" entry replaces catalog pricing, a '
        '"modelOverrides" entry merges)'
    )


def empty_final_message_error(record: StageRecord) -> str:
    """Why a stage that exited cleanly with no final text fails the run (H1.1, §10).

    One rule for the three workflows that check it. A retried stage names its final
    attempt's ``stop_reason`` and states that **both** attempts were truncated, rather
    than the bare ``produced no final message`` that used to hide the retry; a single
    attempt says so, which is what ``--no-retry-transient`` produces. ``unknown`` stands
    in for a record (or a fake in a test) that predates the additive fields.
    """
    reason = record.stop_reason or "unknown"
    if record.attempts is not None and record.attempts > 1:
        return (
            f"{record.name}: both attempts produced no final message "
            f"(final stop_reason: {reason}); both attempts were truncated"
        )
    return (
        f"{record.name}: produced no final message "
        f"(stop_reason: {reason}, attempts: "
        f"{record.attempts if record.attempts is not None else 'unknown'})"
    )


def rel_to(base: Path | None, path: str | Path | None) -> str:
    """Render ``path`` relative to ``base`` when possible, else as-is."""
    if path is None:
        return ""
    if base is None:
        return str(path)
    try:
        return Path(path).resolve().relative_to(Path(base).resolve()).as_posix()
    except (OSError, ValueError):
        return str(path)


def stage_lines(
    record: StageRecord,
    *,
    repo_root: Path | None = None,
    prefix: str = "",
) -> list[str]:
    """The report block for one finished stage.

    ``prefix`` carries the workflow's stage id (for example ``I2``) so the block keeps
    the existing ``stage:  <id> <name>`` shape.
    """
    name = f"{prefix} {record.name}".strip()
    head = f"stage:  {name} [{record.status}]"
    if record.model:
        head += f" model={record.model}"
    if record.duration_seconds is not None:
        head += f" {record.duration_seconds:g}s"
    if record.cost_usd:
        head += f" cost=${record.cost_usd:.4f}"
    speed = throughput(record)
    if speed:
        head += f" {speed}"

    lines = [head]

    if record.status == SKIPPED:
        # H3.2: a withheld stage carries its reason in ``artifacts``, never in ``error``
        # (which would render as a failure). The head already says ``[skipped]``, so the
        # operator sees the decision *and* what decided it without a transcript.
        reason = str(record.artifacts.get(SKIP_REASON_KEY) or "no reason recorded")
        lines.append(f"        skipped: {reason}")
    elif record.error:
        lines.append(f"        error: {record.error}")
    elif record.status in (SUCCEEDED, RUNNING) and usage_line(record.usage):
        lines.append(f"        usage: {usage_line(record.usage)}")

    note = cost_note(record.model, record.usage)
    if note and record.status != PLANNED:
        lines.append(f"        note:  {note}")

    out = record.artifacts.get("out")
    if out and record.status != PLANNED:
        lines.append(f"        out:   {rel_to(repo_root, out)}")

    return lines


def print_stage(
    record: StageRecord,
    *,
    repo_root: Path | None = None,
    prefix: str = "",
) -> None:
    for line in stage_lines(record, repo_root=repo_root, prefix=prefix):
        print(line)


# --------------------------------------------------------------------------- #
# The run-observability text views (10-OB3.1, run-observability §6.2/§7/§7.1)
# --------------------------------------------------------------------------- #


def _selected_metrics(metric: str) -> tuple[str, ...]:
    """The columns one `--metric` selection prints.

    ``all`` is every column in :data:`STATS_METRICS`' order; anything else is that one
    column. An unknown value is a programming error here because the CLI validates it
    before rendering (Z107(a)) — failing closed beats silently printing nothing.
    """
    if metric == STATS_METRIC_ALL:
        return STATS_METRICS
    if metric not in STATS_METRICS:
        expected = " | ".join((*STATS_METRICS, STATS_METRIC_ALL))
        raise ValueError(f"unknown metric: {metric} (expected {expected})")
    return (metric,)


def _metric_cell(group: StatGroup, name: str) -> str:
    """One metric column of one stat group: ``cost=$0.1500``, ``tokens=18``.

    Formatting is presentation and stays here: cost to four decimals (the `usage_line`
    convention) and duration as ``%g`` seconds. The stored aggregate is passed through
    untouched — re-rounding it in order to sum it again is what corrupted five
    ``0.0000003`` stage costs into ``0.000002`` (Z105(iii)).
    """
    if name == "cost":
        return f"cost=${group.cost_usd:.4f}"
    if name == "tokens":
        return f"tokens={group.total_tokens}"
    return f"duration={group.duration_seconds:g}s"


def stats_lines(view: StatsView, *, by: str, metric: str = STATS_METRIC_ALL) -> list[str]:
    """The ``aidw runs stats`` text for one `--by` grouping and `--metric` selection (§7).

    ``by``/``metric`` select the **rendering only**: ``view`` already carries all three
    groupings and every metric (§7.1, Z107(c)), so nothing here queries or re-derives. The
    header names the grouping, then one line per group in the structure's own order
    (ascending by key, Z105(g)) with only the selected columns. An empty grouping prints
    ``none`` rather than an empty table, so a filtered-to-nothing window is legible.

    Pure: the frozen view in, lines out — no I/O, no mutation, deterministic.
    """
    if by not in STATS_GROUPINGS:
        expected = " | ".join(STATS_GROUPINGS)
        raise ValueError(f"unknown grouping: {by} (expected {expected})")
    columns = _selected_metrics(metric)
    groups = getattr(view, STATS_GROUPINGS[by])
    lines = [f"by {by}"]
    if not groups:
        lines.append("  none")
        return lines
    for group in groups:
        cells = "  ".join(_metric_cell(group, name) for name in columns)
        lines.append(f"  {group.key}  {cells}")
    return lines


def failures_lines(view: FailuresView) -> list[str]:
    """The ``aidw runs failures`` text: one header per reason group, then its rows (§6.2).

    Every line is derived from the frozen :class:`FailuresView` alone, so the renderer cannot
    disagree with the query (§7.1) and no consumer re-derives a group, a count or a detail
    (Z109(2)). Groups print in the view's own order — ascending by reason (Z105(g)) — each
    headed ``<reason>: <count>``; the rows underneath are the group's own newest-first order,
    printed through :func:`outcome_line`, the one §3.3 formatter, and naming the
    ``FailureDetail`` the row carries (the gate key or the stage name). A run whose reason
    lives in ``gates``/``pr`` rather than in ``stages``/``gate_outcomes`` legitimately has no
    detail and prints no trailing segment (§3.2).

    An empty view is the literal ``no failures`` — the distinction §6.2 draws between a root
    with nothing recorded (``no runs``, printed by the command from ``run_count``) and a
    root whose runs carry no matching failure (Z108(d), Z109(2)).

    Pure: the view in, lines out — no I/O, no mutation, deterministic.
    """
    if not view.groups:
        return ["no failures"]
    lines: list[str] = []
    for group in view.groups:
        lines.append(f"{group.reason}: {len(group.runs)}")
        for run in group.runs:
            line = (
                f"  {run.repo_slug}  {run.run_id}  {run.workflow}  "
                f"{outcome_line(Outcome(run.outcome, run.reason))}"
            )
            if run.detail is not None:
                line += f"  {run.detail.source} {run.detail.name}"
            lines.append(line)
    return lines


def summary_lines(view: SummaryView) -> list[str]:
    """The ``aidw runs summary`` text: today's picture and the week's failures (§6.2, AC-1).

    Every line is derived from the frozen :class:`SummaryView` alone, so the renderer
    cannot disagree with the query (§7.1) and ``--json``/the TUI/HTTP consumers see the
    same numbers (Z107(h)). The failure rows are printed through :func:`outcome_line`, the
    one §3.3 formatter, so ``summary`` words an outcome exactly as ``runs list`` does.

    Pure: the view in, lines out — no I/O, no mutation, deterministic.
    """
    counts = " ".join(
        f"{count.outcome}={count.count}" for count in view.outcome_counts
    )
    lines = [
        f"today {view.today}",
        f"outcomes: {counts or 'none'}",
        f"cost: ${view.cost_usd_today:.4f}",
        f"active runs: {len(view.active_runs)}",
    ]
    lines.extend(
        f"  {run.repo_slug}  {run.run_id}  {run.workflow}" for run in view.active_runs
    )
    lines.append(f"recent failures: {len(view.recent_failures)}")
    lines.extend(
        f"  {failure.repo_slug}  {failure.run_id}  "
        f"{outcome_line(Outcome(failure.outcome, failure.reason))}"
        for failure in view.recent_failures
    )
    return lines


# --------------------------------------------------------------------------- #
# The `aidw runs show` rendering, shared with the dashboard's detail panel
# (10-OB4.1, docs/specs/run-observability.md §6.3, §11 AC-10/AC-11, Z112(e))
# --------------------------------------------------------------------------- #


def run_outcome(record: RunState, state_root: Path) -> Outcome:
    """The record's §3.3 outcome, with ``lock_held`` read from the read-only probe.

    Only a ``running`` record needs the lock fact — it is what separates §3.1's `running`
    from `interrupted` — so only a ``running`` record is probed; every other record
    classifies with ``lock_held=False``, which no reason predicate reads (Z88(b)). The probe
    itself never takes the lock (``aidw.lock.is_held``), so ``runs list``/``show`` and the
    dashboard's detail panel stay read-only surfaces (§2, §6.5).

    Extracted from ``aidw/cli.py``'s old ``_run_outcome`` (Z112(e)) so the dashboard's
    detail panel classifies the run its row names exactly as ``aidw runs show`` does.
    """
    lock_held = record.status == RUNNING and lock_mod.is_held(
        state_root, Path(record.repo_root)
    )
    return classify_run(record, lock_held=lock_held)


def recovered_stage(run_directory: Path, stage: StageRecord) -> StageRecord:
    """``stage`` with ``tool_seconds``/``tool_breakdown`` recovered from its Pi log (AC-5).

    A record written before these fields existed still has Pi's per-call ``durationMs`` in
    its stage log, so the split is recovered rather than hidden. Display-only: the returned
    record lives in memory and ``state.json`` is left untouched by a read command (AC-5).
    ``show``'s text loop and its ``--json`` stages both render *this* result, which is what
    makes the two forms agree on a pre-recovery record (Z109(8)) — and the log is parsed
    once per stage, for the total and the per-tool split together.

    Extracted from ``aidw/cli.py``'s old ``_recovered_stage`` (Z112(e)); it stays *before*
    the rendering, because a renderer fed unrecovered stages silently diverges text from
    JSON.
    """
    if (stage.tool_seconds is None or not stage.tool_breakdown) and stage.log:
        recovered = pi_mod.tool_breakdown_from_log(run_directory / stage.log)
        if recovered:
            if stage.tool_seconds is None:
                stage = dataclasses.replace(
                    stage, tool_seconds=round(sum(recovered.values()), 3)
                )
            if not stage.tool_breakdown:
                stage = dataclasses.replace(stage, tool_breakdown=recovered)
    return stage


def run_row(record: RunState, state_root: Path) -> dict[str, Any]:
    """One ``--json`` run row — ``runs list``'s objects and ``show``'s top level (Z109(7)).

    Exactly §6.2's five fields. The two null rules are the text form's own, so a script and
    a reader see one answer: ``reason`` is ``null`` exactly when the text row is a bare
    outcome (§3.3 — ``succeeded``/``running`` carry no reason), and ``branch`` is ``null``
    where the text prints ``-``, because an absent branch must stay distinguishable from one
    literally named ``-`` (Z109's sub-seam (i)).
    """
    outcome = run_outcome(record, state_root)
    return {
        "run_id": record.run_id,
        "workflow": record.workflow,
        "outcome": outcome.outcome,
        "reason": outcome.reason,
        "branch": record.git.get("branch") or None,
    }


def _show_stages(record: RunState, run_directory: Path) -> list[StageRecord]:
    """``record``'s stages with the Pi-log recovery applied — once, for both forms."""
    return [recovered_stage(run_directory, stage) for stage in record.stages]


def show_lines(
    record: RunState, *, run_directory: Path, state_root: Path
) -> list[str]:
    """``aidw runs show``'s text: the §3.3 status word and every recorded stage/gate.

    ``run_directory`` is the run's own directory (its Pi logs live beside ``state.json``) and
    ``state_root`` is the *slugged* state root the read-only lock probe takes. Both are
    explicit because the dashboard's selected row may belong to a **different repo** than
    the one ``aidw runs show`` would resolve from the cwd (§6.3's
    ``<state-root-base>/<repo_slug>/runs/<run-id>/state.json`` rule).

    Pure in the sense that matters to AC-5: it prints nothing, writes nothing and returns
    the lines ``aidw runs show`` echoes in order, so a caller renders the run without owning
    the format.
    """
    stages = _show_stages(record, run_directory)
    lines = [
        f"run:      {record.run_id}",
        f"workflow: {record.workflow}",
        f"status:   {outcome_line(run_outcome(record, state_root))}",
        f"branch:   {record.git.get('branch') or '-'}",
    ]
    for stage in stages:
        detail = f"{stage.status} ({stage.agent}, {stage.model})"
        if stage.duration_seconds is not None:
            detail += f", {stage.duration_seconds:g}s"
        if stage.cost_usd:
            detail += f", ${stage.cost_usd:.4f}"
        speed = throughput(stage)
        if speed:
            detail += f", {speed}"
        lines.append(f"  stage {stage.name}: {detail}")
        measured = usage_line(stage.usage)
        if measured:
            lines.append(f"          usage: {measured}")
        timing = timing_line(stage)
        if timing:
            lines.append(f"          timing: {timing}")
        breakdown = tool_breakdown_line(stage.tool_breakdown)
        if breakdown:
            lines.append(f"          tools:  {breakdown}")
        out = stage.artifacts.get("out")
        if out:
            lines.append(f"          out:   {rel_to(Path(record.repo_root), out)}")
        if stage.error:
            lines.append(f"          error: {stage.error}")
    for gate in record.gates:
        lines.append(f"  gate {gate.name}: {gate.decision} ({gate.mechanism})")
    for outcome in record.gate_outcomes:
        lines.extend(_gate_outcome_lines(outcome))
    return lines


def _gate_outcome_lines(outcome: GateOutcome) -> list[str]:
    """``verification.describe``'s rendered lines for one recorded gate outcome.

    Imported here rather than at module scope: ``aidw/verification.py`` is the gate module
    and a presentation module importing it at import time would drag the whole gate path into
    every `report` reader for one rendering function.
    """
    from aidw import verification

    return verification.describe(outcome)


def show_dict(
    record: RunState, *, run_directory: Path, state_root: Path
) -> dict[str, Any]:
    """``aidw runs show --json``: the structured mirror of :func:`show_lines` (AC-10).

    Same five top-level fields as :func:`run_row`, then ``stages`` (the **post-recovery**
    :class:`aidw.state.StageRecord` fields, so JSON and text agree on a record written
    before ``tool_seconds`` existed), ``gates`` as the ``name``/``decision``/``mechanism``
    trio, and ``gate_outcomes`` as :class:`aidw.state.GateOutcome`'s own structured fields —
    never ``verification.describe``'s rendered lines, which are presentation (Z109(8)).
    """
    stages = _show_stages(record, run_directory)
    return {
        **run_row(record, state_root),
        "stages": [dataclasses.asdict(stage) for stage in stages],
        "gates": [
            {
                "name": gate.name,
                "decision": gate.decision,
                "mechanism": gate.mechanism,
            }
            for gate in record.gates
        ],
        # `gate list --json`'s own `dataclasses.asdict` (Z109 sub-seam (ii)): one recorded
        # outcome cannot be described two ways, and `exit_code` is carried even though the
        # text omits it.
        "gate_outcomes": [dataclasses.asdict(outcome) for outcome in record.gate_outcomes],
    }
