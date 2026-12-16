"""Tests for stage and run-outcome reporting (§9, docs/specs/06-configuration.md §14, docs/specs/run-observability.md §3.3).

``outcome_line``/``final_status_line`` are the one rendering docs/specs/run-observability.md
§3.3 fixes (Z88(a)/(c)): ``outcome (reason)`` with the parenthetical printed exactly when
``Outcome.reason`` is not ``None``, and ``status: <that>`` for a workflow's terminal line.
Both are pure functions over a value the caller already holds, so every cell of §3.3's
table, the bare forms and the no-mutation/determinism property are provable here without a
state tree, a lock or a Pi model (docs/specs/07-quality.md §15).
"""

from __future__ import annotations

import copy
import dataclasses
import random
from pathlib import Path
from typing import Any

import pytest

from aidw.outcome import OUTCOMES, Outcome, classify_run
from aidw.report import (
    cost_note,
    empty_final_message_error,
    final_status_line,
    outcome_line,
    rel_to,
    short_count,
    stage_lines,
    throughput,
    timing_line,
    tool_breakdown_line,
    usage_line,
)
from aidw.state import (
    ABORTED,
    BLOCKED,
    FAILED,
    GATE_FAILED,
    PLANNED,
    RUNNING,
    SKIP_REASON_KEY,
    SKIPPED,
    SUCCEEDED,
    GateOutcome,
    GateRecord,
    RunState,
    StageRecord,
)

USAGE = {
    "input_tokens": 193,
    "output_tokens": 16,
    "cache_read": 50432,
    "cache_write": 0,
    "reasoning": 0,
    "total_tokens": 50641,
    "cost_usd": 0.0286,
}


def _record(**overrides: object) -> StageRecord:
    values: dict[str, object] = {
        "name": "task-review",
        "agent": "task-reviewer",
        "model": "openrouter/z-ai/glm-5.3",
        "status": SUCCEEDED,
        "duration_seconds": 69.1,
        "cost_usd": 0.0286,
        "usage": dict(USAGE),
        "artifacts": {"out": "/repo/aidt/runs/x/stages/task-review.out.txt"},
    }
    values.update(overrides)
    return StageRecord(**values)  # type: ignore[arg-type]


def _run_state(
    *,
    status: str = FAILED,
    workflow: str = "implement",
    stages: list[StageRecord] | None = None,
    gates: list[GateRecord] | None = None,
    gate_outcomes: list[GateOutcome] | None = None,
    pr: dict[str, Any] | None = None,
) -> RunState:
    """One synthesized run record, in the shape the writers publish (05-run-state.md §9.2)."""
    return RunState(
        run_id="20270106T090000Z-10-OB1.2-implement",
        workflow=workflow,
        created_at="2027-01-06T09:00:00Z",
        repo_root="/workspace/10-OB1.2",
        status=status,
        stages=list(stages or []),
        gates=list(gates or []),
        gate_outcomes=list(gate_outcomes or []),
        pr=dict(pr or {}),
    )


def _failed_stage(name: str = "impliment-task") -> StageRecord:
    return StageRecord(
        name=name,
        agent="implementer",
        model="provider/model",
        status=FAILED,
        exit_code=1,
        stop_reason="stop",
    )


# --------------------------------------------------------------------------- #
# The rendering table (docs/specs/run-observability.md §3.3, Z88(a))
# --------------------------------------------------------------------------- #

#: §3.3's table, cell for cell: the two reason-less outcomes print bare and the two that
#: carry their own word as the reason print the parenthetical redundantly — which is the
#: contract, not a case to suppress.
RENDERING_TABLE = (
    (Outcome(SUCCEEDED, None), "succeeded"),
    (Outcome(RUNNING, None), "running"),
    (Outcome(FAILED, "gate-red"), "failed (gate-red)"),
    (Outcome(BLOCKED, "review-blocked"), "blocked (review-blocked)"),
    (Outcome(ABORTED, ABORTED), "aborted (aborted)"),
    (Outcome("interrupted", "interrupted"), "interrupted (interrupted)"),
)


@pytest.mark.parametrize(("outcome", "expected"), RENDERING_TABLE)
def test_outcome_line_renders_every_cell_of_the_table(
    outcome: Outcome, expected: str
) -> None:
    """§3.3/Z88(a): ``outcome (reason)``, the parenthetical exactly when ``reason`` is set."""
    assert outcome_line(outcome) == expected
    # The rule is one predicate, never a special case per outcome word.
    assert outcome_line(outcome) == (
        outcome.outcome if outcome.reason is None else f"{outcome.outcome} ({outcome.reason})"
    )
    # Pure: the frozen value is unchanged by rendering it.
    assert outcome_line(outcome) == outcome_line(outcome)


def test_outcome_line_never_prints_an_empty_parenthetical() -> None:
    """A ``None`` reason is absent, never ``()`` — §3.2 uses ``None``, not ``""`` (Z85)."""
    assert "(" not in outcome_line(Outcome(SUCCEEDED, None))
    assert "(" not in outcome_line(Outcome(RUNNING, None))


# --------------------------------------------------------------------------- #
# The workflow final status line (Z88(c))
# --------------------------------------------------------------------------- #

#: One fixture per terminal outcome §3.1 can reach, with the line §3.3 requires for it.
FINAL_STATUS_CASES = (
    ("succeeded", _run_state(status=SUCCEEDED), "status: succeeded"),
    (
        "failed",
        _run_state(status=FAILED, stages=[_failed_stage()]),
        "status: failed (stage-error)",
    ),
    (
        "failed-gate-red",
        _run_state(
            status=FAILED,
            stages=[_failed_stage()],
            gate_outcomes=[
                GateOutcome(
                    key="suite",
                    command=["pytest"],
                    tree="t",
                    status=GATE_FAILED,
                    stage="record",
                    at="2027-01-06T09:10:00Z",
                )
            ],
        ),
        "status: failed (gate-red)",
    ),
    (
        "blocked-review-loop",
        _run_state(
            status=BLOCKED,
            workflow="prompt",
            gates=[
                GateRecord(
                    name="approve-task-prompt",
                    decision="denied",
                    mechanism="review-loop",
                    at="2027-01-06T09:20:00Z",
                )
            ],
        ),
        "status: blocked (review-blocked)",
    ),
    ("aborted", _run_state(status=ABORTED), "status: aborted (aborted)"),
    (
        "interrupted",
        _run_state(status=RUNNING),
        "status: interrupted (interrupted)",
    ),
)


@pytest.mark.parametrize(("case_id", "state", "expected"), FINAL_STATUS_CASES)
def test_final_status_line_for_each_terminal_outcome(
    case_id: str, state: RunState, expected: str
) -> None:
    """Z88(c): ``status: `` + §3.3's rendering, classified with ``lock_held=False``.

    ``succeeded`` is bare (the one form AC-6 calls out), a ``running`` record with no lock is
    the interruption a workflow's own terminal write always implies, and every reason is the
    one §3.2's precedence assigns.
    """
    assert final_status_line(state) == expected, case_id
    assert final_status_line(state).startswith("status: ")
    # One formatter: the line is exactly the prefix plus the same rendering every other
    # surface prints, so `runs list`/`show` and this line cannot drift.
    assert final_status_line(state) == (
        "status: " + outcome_line(classify_run(state, lock_held=False))
    )


def test_final_status_line_reports_a_running_record_as_interrupted() -> None:
    """A workflow's exit means its run is no longer live: ``running`` + no lock = interrupted."""
    live = _run_state(status=RUNNING)
    assert classify_run(live, lock_held=True) == Outcome(RUNNING, None)
    assert final_status_line(live) == "status: interrupted (interrupted)"


def test_final_status_line_does_not_mutate_or_persist_the_state() -> None:
    """Purity: no field of the record moves and nothing is written next to it."""
    state = _run_state(status=FAILED, stages=[_failed_stage()])
    snapshot = copy.deepcopy(state)
    before = dataclasses.asdict(state)

    first = final_status_line(state)
    second = final_status_line(state)

    assert first == second
    assert state == snapshot
    assert dataclasses.asdict(state) == before
    # The renderer reads the record it is handed and nothing else: no state tree exists in
    # this test, so a write path would have to invent one (and would fail here).
    assert not Path(state.repo_root).exists()


# --------------------------------------------------------------------------- #
# The seeded property run (AGENTS.md: pinned seed and run count, stdlib `random`)
# --------------------------------------------------------------------------- #

OUTCOME_RENDER_PROPERTY_SEED = 20270106
OUTCOME_RENDER_PROPERTY_RUNS = 48

_PROPERTY_REASONS: tuple[str | None, ...] = (
    None,
    "gate-red",
    "stage-error",
    "review-blocked",
    "aborted",
    "interrupted",
    "unknown",
)
_PROPERTY_STATUSES = (SUCCEEDED, FAILED, BLOCKED, ABORTED, RUNNING)
_PROPERTY_WORKFLOWS = ("prompt", "implement", "review", "fix", "approve", "preflight")


def test_outcome_rendering_property() -> None:
    """Seeded (``seed``/``numRuns`` pinned above) over generated outcomes and records.

    Invariants for every sample: the rendering is the §3.3 formula (never a per-word
    special case, never an empty parenthetical), both renderers are deterministic, neither
    mutates the value it is handed, and ``final_status_line`` is exactly ``status: `` plus
    the classification's rendering for every status the writers publish.
    """
    rng = random.Random(OUTCOME_RENDER_PROPERTY_SEED)

    for case in range(OUTCOME_RENDER_PROPERTY_RUNS):
        word = rng.choice(sorted(OUTCOMES))
        reason = rng.choice(_PROPERTY_REASONS)
        outcome = Outcome(word, reason)

        rendered = outcome_line(outcome)
        assert rendered == (word if reason is None else f"{word} ({reason})"), case
        assert outcome_line(outcome) == rendered, case
        assert "()" not in rendered, case
        assert outcome == Outcome(word, reason), case

        state = _run_state(
            status=rng.choice(_PROPERTY_STATUSES),
            workflow=rng.choice(_PROPERTY_WORKFLOWS),
            stages=[_failed_stage()] if rng.random() < 0.5 else [],
        )
        snapshot = dataclasses.asdict(state)
        line = final_status_line(state)

        assert line == final_status_line(state), case
        assert dataclasses.asdict(state) == snapshot, case
        assert line == (
            "status: " + outcome_line(classify_run(state, lock_held=False))
        ), case
        assert line.startswith("status: "), case
        assert line.split()[1] in OUTCOMES, case


def test_short_count() -> None:
    assert short_count(0) == "0"
    assert short_count(999) == "999"
    assert short_count(1000) == "1.0k"
    assert short_count(50641) == "50.6k"
    assert short_count(2_000_000) == "2.0M"


def test_empty_final_message_error_names_double_truncation() -> None:
    """H1.1's workflow failure identifies the final reason and both attempts."""
    message = empty_final_message_error(
        _record(name="code-review", stop_reason="length", attempts=2)
    )

    assert message == (
        "code-review: both attempts produced no final message "
        "(final stop_reason: length); both attempts were truncated"
    )
    assert "produced no final message" in message
    assert "length" in message
    assert "both attempts were truncated" in message


def test_empty_final_message_error_preserves_single_attempt_context() -> None:
    """The no-retry path still reports its reason and attempt count."""
    message = empty_final_message_error(
        _record(name="task-review-1", stop_reason="stop", attempts=1)
    )

    assert message == (
        "task-review-1: produced no final message "
        "(stop_reason: stop, attempts: 1)"
    )


def test_usage_line_reports_every_counter() -> None:
    line = usage_line(USAGE)
    assert line == (
        "total=50.6k in=193 out=16 cache_read=50.4k cache_write=0 "
        "reasoning=0 cost=$0.0286"
    )


def test_usage_line_is_empty_without_measurements() -> None:
    assert usage_line(None) == ""
    assert usage_line({}) == ""


def test_stage_lines_show_model_usage_and_output_path() -> None:
    lines = stage_lines(_record(), repo_root=Path("/repo"))
    assert lines[0] == (
        "stage:  task-review [succeeded] model=openrouter/z-ai/glm-5.3 "
        "69.1s cost=$0.0286"
    )
    assert lines[1].startswith("        usage: total=50.6k")
    assert lines[2] == "        out:   aidt/runs/x/stages/task-review.out.txt"


def test_stage_lines_carry_the_workflow_stage_id() -> None:
    lines = stage_lines(_record(), prefix="I2")
    assert lines[0].startswith("stage:  I2 task-review [succeeded]")


def test_stage_lines_omit_usage_for_a_planned_stage() -> None:
    lines = stage_lines(_record(status=PLANNED, usage=None, cost_usd=None, duration_seconds=None))
    assert lines == ["stage:  task-review [planned] model=openrouter/z-ai/glm-5.3"]


def test_stage_lines_report_a_failure_instead_of_usage() -> None:
    lines = stage_lines(_record(status=FAILED, error="cost_ceiling: $0.5 > $0.1"))
    assert lines[0] == (
        "stage:  task-review [failed] model=openrouter/z-ai/glm-5.3 "
        "69.1s cost=$0.0286"
    )
    assert lines[1] == "        error: cost_ceiling: $0.5 > $0.1"
    assert not any(line.strip().startswith("usage:") for line in lines)


def test_stage_lines_render_a_skipped_stage_with_its_reason() -> None:
    """H3.2 req 4: ``[skipped]`` plus the reason, and never as a failure or a usage line."""
    reason = "red gate for tree " + "a" * 64 + ": suite"
    lines = stage_lines(
        _record(
            name="update-roadmap",
            status=SKIPPED,
            usage=None,
            cost_usd=None,
            duration_seconds=None,
            artifacts={SKIP_REASON_KEY: reason},
        ),
        repo_root=Path("/repo"),
        prefix="I7",
    )

    assert lines[0] == (
        "stage:  I7 update-roadmap [skipped] model=openrouter/z-ai/glm-5.3"
    )
    assert lines[1] == f"        skipped: {reason}"
    assert not any(line.strip().startswith("error:") for line in lines)
    assert not any(line.strip().startswith("usage:") for line in lines)


def test_stage_lines_report_a_missing_skip_reason_rather_than_nothing() -> None:
    """A skip with no recorded reason is still observable — never a silent blank."""
    lines = stage_lines(
        _record(status=SKIPPED, usage=None, cost_usd=None, duration_seconds=None),
        prefix="I7",
    )

    assert lines[1] == "        skipped: no reason recorded"


def test_stage_lines_do_not_use_the_skip_line_for_a_failed_stage() -> None:
    """The skip rendering is keyed on the status, so ``error:`` still carries a failure."""
    lines = stage_lines(_record(status=FAILED, error="boom"))

    assert not any("skipped:" in line for line in lines)
    assert lines[1] == "        error: boom"


UNPRICED_USAGE = {
    "input_tokens": 42726,
    "output_tokens": 19242,
    "cache_read": 873984,
    "cache_write": 0,
    "reasoning": 0,
    "total_tokens": 935952,
    "cost_usd": 0.0,
}


def test_cost_note_flags_tokens_with_no_cost() -> None:
    note = cost_note("openrouter/deepseek/deepseek-flash-latest", UNPRICED_USAGE)
    assert note is not None
    assert note.startswith("936.0k tokens with $0.0000 cost")
    assert "deepseek/deepseek-flash-latest has no pricing" in note
    assert "modelOverrides" in note


def test_cost_note_is_silent_for_priced_and_local_stages() -> None:
    assert cost_note("openrouter/z-ai/glm-5.3", dict(UNPRICED_USAGE, cost_usd=0.0286)) is None
    assert cost_note("ollama/qwen3.8:27b-mlx", UNPRICED_USAGE) is None
    assert cost_note("openrouter/z-ai/glm-5.3", None) is None


def test_stage_lines_add_a_note_for_an_unpriced_stage() -> None:
    lines = stage_lines(
        _record(usage=dict(UNPRICED_USAGE), cost_usd=0.0), repo_root=Path("/repo")
    )
    assert lines[2].startswith("        note:  936.0k tokens with $0.0000 cost")
    assert lines[3] == "        out:   aidt/runs/x/stages/task-review.out.txt"


def test_stage_lines_omit_the_note_for_a_planned_stage() -> None:
    lines = stage_lines(_record(status=PLANNED, usage=dict(UNPRICED_USAGE), cost_usd=None))
    assert not any("note:" in line for line in lines)


def test_stage_lines_show_output_tokens_per_second() -> None:
    lines = stage_lines(
        _record(output_tokens_per_second=47.06), repo_root=Path("/repo")
    )
    assert lines[0].endswith("47.1 out-tok/s")


def test_stage_lines_omit_throughput_when_unmeasured() -> None:
    lines = stage_lines(_record(), repo_root=Path("/repo"))
    assert "out-tok/s" not in lines[0]
    assert throughput(_record()) is None


def test_timing_line_partitions_duration_into_ai_and_tools() -> None:
    """``ai`` is the duration complement of tool time, so both terms add up."""
    assert timing_line(_record(generation_seconds=2.5, tool_seconds=9.0)) == (
        "ai=60.1s tools=9s"
    )
    assert timing_line(_record(tool_seconds=9.0)) == "ai=60.1s tools=9s"


def test_timing_line_falls_back_to_generation_without_tool_time() -> None:
    assert timing_line(_record(generation_seconds=2.5)) == "ai=2.5s"
    assert timing_line(_record(generation_seconds=2.5, duration_seconds=None)) == "ai=2.5s"
    assert timing_line(_record()) == ""


def test_tool_breakdown_line_lists_tools_in_order() -> None:
    assert tool_breakdown_line({"bash": 95.2, "read": 60.1, "edit": 20.0}) == (
        "bash=95.2s read=60.1s edit=20s"
    )
    assert tool_breakdown_line({}) == ""
    assert tool_breakdown_line(None) == ""


def test_rel_to_falls_back_outside_the_base() -> None:
    assert rel_to(Path("/repo"), "/repo/docs/x.md") == "docs/x.md"
    assert rel_to(None, "/x/y.md") == "/x/y.md"
    assert rel_to(Path("/repo"), "/elsewhere/y.md") == "/elsewhere/y.md"
