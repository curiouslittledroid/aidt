"""Contract tests for the derived run taxonomy (10-OB1.1, docs/specs/run-observability.md §3, §12).

``classify_run`` is a pure function over ``RunState`` plus ``lock_held``, so every cell of
the taxonomy, every precedence tie and the reserved-reason rule is provable from a
synthesized record — no Pi model, no temp repo and no state tree (docs/specs/07-quality.md
§15). The case tables below are the executable form of §3.1 (outcomes), §3.2 (reasons,
predicates and precedence) and §17 Z85/Z86, and they carry the coverage assertions, so a
reason that loses its fixture fails the suite instead of silently disappearing.
"""

from __future__ import annotations

import builtins
import copy
import dataclasses
import inspect
import random
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from aidw import outcome as outcome_module
from aidw.outcome import (
    ABORTED,
    AUTHOR_BLOCKED,
    GATE_RED,
    HUMAN_DENIED,
    INTERRUPTED,
    NO_OUTPUT,
    OUTCOMES,
    Outcome,
    PREFLIGHT_REFUSED,
    PROVIDER_ERROR,
    REACHABLE_REASONS,
    REASON_PRECEDENCE,
    REASONS,
    REVIEW_BLOCKED,
    STAGE_ERROR,
    SUCCEEDED,
    TEST_FAILED,
    UNKNOWN,
    classify_run,
)
from aidw.outcome import BLOCKED as BLOCKED_OUTCOME
from aidw.outcome import FAILED as FAILED_OUTCOME
from aidw.outcome import RUNNING as RUNNING_OUTCOME
from aidw.state import (
    BLOCKED,
    FAILED,
    GATE_FAILED,
    PASSED,
    RUNNING,
    SUCCEEDED as SUCCEEDED_STATUS,
    GateOutcome,
    GateRecord,
    RunState,
    StageRecord,
)

_RUN_ID = "20261207T090000Z-10-OB1.1-implement"
_CREATED_AT = "2026-12-07T09:00:00Z"


# --------------------------------------------------------------------------- #
# Fixture builders — one record shape per §3.2 predicate, built the way the writers do
# --------------------------------------------------------------------------- #


def _stage(
    name: str = "impliment-task",
    *,
    status: str = SUCCEEDED_STATUS,
    exit_code: int | None = 0,
    stop_reason: str | None = "stop",
    artifacts: dict[str, Any] | None = None,
    error: str | None = None,
) -> StageRecord:
    """One stage record.

    ``artifacts=None`` means the ordinary succeeded stage whose final text was written
    (``stages/<name>.out.txt``, ``aidw/runner.py``); pass ``{}`` or ``{"out": None}`` for
    the U1 stage that exited 0 and produced nothing.
    """
    return StageRecord(
        name=name,
        agent="implementer",
        model="provider/model",
        status=status,
        exit_code=exit_code,
        stop_reason=stop_reason,
        artifacts=(
            {"out": f"stages/{name}.out.txt"} if artifacts is None else artifacts
        ),
        error=error,
    )


def _gate(
    mechanism: str = "human",
    decision: str = "denied",
    name: str = "approve-task-prompt",
) -> GateRecord:
    return GateRecord(
        name=name, decision=decision, mechanism=mechanism, at=_CREATED_AT
    )


def _gate_outcome(status: str = GATE_FAILED, key: str = "suite") -> GateOutcome:
    return GateOutcome(
        key=key,
        command=["uv", "run", "--frozen", "pytest"],
        tree="tree-7f3a",
        status=status,
        stage="record",
        at=_CREATED_AT,
        exit_code=0 if status == PASSED else 1,
    )


def _state(
    *,
    status: str = FAILED,
    workflow: str = "implement",
    stages: list[StageRecord] | None = None,
    gates: list[GateRecord] | None = None,
    gate_outcomes: list[GateOutcome] | None = None,
    pr: dict[str, Any] | None = None,
) -> RunState:
    return RunState(
        run_id=_RUN_ID,
        workflow=workflow,
        created_at=_CREATED_AT,
        repo_root="/workspace/10-OB1.1",
        status=status,
        stages=list(stages or []),
        gates=list(gates or []),
        gate_outcomes=list(gate_outcomes or []),
        pr=dict(pr or {}),
    )


# --------------------------------------------------------------------------- #
# The case table: one fixture per outcome, one per reachable reason, the reserved reason,
# both Z18 classification stops and the fail-closed fallbacks
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Case:
    """One synthesized record and the pair §3.1/§3.2 says it classifies to."""

    case_id: str
    build: Callable[[], RunState]
    lock_held: bool
    outcome: str
    reason: str | None


CASES: tuple[_Case, ...] = (
    # --- the six outcomes (§3.1) -------------------------------------------------
    _Case(
        "succeeded-run",
        lambda: _state(status=SUCCEEDED_STATUS, stages=[_stage()]),
        False,
        SUCCEEDED,
        None,
    ),
    _Case(
        "failed-run-stage-error",
        lambda: _state(
            status=FAILED,
            stages=[
                _stage(status=FAILED, exit_code=1, stop_reason="stop", error="exit code 1")
            ],
        ),
        False,
        FAILED_OUTCOME,
        STAGE_ERROR,
    ),
    _Case(
        "blocked-run-test-failed",
        lambda: _state(
            status=BLOCKED,
            stages=[_stage("test")],
            pr={"test_verdict": "Fail", "test_failing_criteria": ["AC-1"]},
        ),
        False,
        BLOCKED_OUTCOME,
        TEST_FAILED,
    ),
    _Case(
        "aborted-run",
        lambda: _state(status=ABORTED, stages=[_stage()]),
        False,
        ABORTED,
        ABORTED,
    ),
    _Case(
        "running-run-lock-held",
        lambda: _state(status=RUNNING, stages=[_stage(status=RUNNING, exit_code=None)]),
        True,
        RUNNING_OUTCOME,
        None,
    ),
    _Case(
        "running-run-lock-gone",
        lambda: _state(status=RUNNING, stages=[_stage(status=RUNNING, exit_code=None)]),
        False,
        INTERRUPTED,
        INTERRUPTED,
    ),
    # --- the eleven reachable reasons (§3.2) -------------------------------------
    _Case(
        "reason-gate-red",
        lambda: _state(
            status=FAILED,
            stages=[_stage()],
            gate_outcomes=[_gate_outcome()],
        ),
        False,
        FAILED_OUTCOME,
        GATE_RED,
    ),
    _Case(
        "reason-provider-error-stop-reason",
        lambda: _state(
            status=FAILED,
            stages=[_stage(status=FAILED, exit_code=1, stop_reason="error")],
        ),
        False,
        FAILED_OUTCOME,
        PROVIDER_ERROR,
    ),
    _Case(
        "reason-provider-error-folded-message",
        # No ``errorMessage`` field exists on StageRecord: the runner folds the provider's
        # message into ``error`` as ``provider error: …`` (Z85(c)).
        lambda: _state(
            status=FAILED,
            stages=[
                _stage(
                    status=FAILED,
                    exit_code=0,
                    stop_reason="stop",
                    error="provider error: 402 Payment Required",
                )
            ],
        ),
        False,
        FAILED_OUTCOME,
        PROVIDER_ERROR,
    ),
    _Case(
        "reason-no-output",
        # U1: the stage exited 0 and succeeded, the run around it failed.
        lambda: _state(
            status=FAILED,
            stages=[_stage(artifacts={"out": None})],
        ),
        False,
        FAILED_OUTCOME,
        NO_OUTPUT,
    ),
    _Case(
        "reason-stage-error",
        lambda: _state(
            status=FAILED,
            stages=[_stage(status=FAILED, exit_code=2, error="exit code 2")],
        ),
        False,
        FAILED_OUTCOME,
        STAGE_ERROR,
    ),
    _Case(
        "reason-test-failed",
        lambda: _state(status=BLOCKED, stages=[_stage("test")], pr={"test_verdict": "Fail"}),
        False,
        BLOCKED_OUTCOME,
        TEST_FAILED,
    ),
    _Case(
        "reason-human-denied",
        lambda: _state(
            status=BLOCKED,
            workflow="prompt",
            stages=[_stage("task-prompt")],
            gates=[_gate(mechanism="human")],
        ),
        False,
        BLOCKED_OUTCOME,
        HUMAN_DENIED,
    ),
    _Case(
        "reason-review-blocked",
        lambda: _state(
            status=BLOCKED,
            workflow="prompt",
            stages=[_stage("task-prompt")],
            gates=[_gate(mechanism="review-loop")],
        ),
        False,
        BLOCKED_OUTCOME,
        REVIEW_BLOCKED,
    ),
    _Case(
        "reason-author-blocked",
        # `_mark_blocked` records no gate and leaves the author stage succeeded.
        lambda: _state(
            status=BLOCKED,
            workflow="prompt",
            stages=[_stage("task-prompt")],
        ),
        False,
        BLOCKED_OUTCOME,
        AUTHOR_BLOCKED,
    ),
    _Case(
        "reason-unknown-blocked",
        lambda: _state(status=BLOCKED, stages=[_stage()]),
        False,
        BLOCKED_OUTCOME,
        UNKNOWN,
    ),
    _Case(
        "reason-unknown-failed",
        # A failed run whose stages all succeeded and recorded no gate: nothing matched.
        lambda: _state(status=FAILED, stages=[_stage()]),
        False,
        FAILED_OUTCOME,
        UNKNOWN,
    ),
    # --- Z18's two classification stops land on `unknown` (Z86) -------------------
    _Case(
        "z18-spec-gap-stop",
        lambda: _state(
            status=BLOCKED,
            workflow="prompt",
            stages=[_stage("task-prompt")],
            gates=[_gate(mechanism=outcome_module.SPEC_GAP_MECHANISM)],
        ),
        False,
        BLOCKED_OUTCOME,
        UNKNOWN,
    ),
    _Case(
        "z18-unclassified-stop",
        lambda: _state(
            status=BLOCKED,
            workflow="prompt",
            stages=[_stage("task-prompt")],
            gates=[_gate(mechanism=outcome_module.UNCLASSIFIED_MECHANISM)],
        ),
        False,
        BLOCKED_OUTCOME,
        UNKNOWN,
    ),
)


def _case_id(case: _Case) -> str:
    return case.case_id


# --------------------------------------------------------------------------- #
# The precedence ties: each fixture satisfies two or more predicates (§3.2, Z85(a))
# --------------------------------------------------------------------------- #

TIES: tuple[_Case, ...] = (
    # gate-red outranks every failed-branch signal below it.
    _Case(
        "tie-gate-red-beats-provider-error",
        lambda: _state(
            status=FAILED,
            stages=[_stage(status=FAILED, exit_code=1, stop_reason="error")],
            gate_outcomes=[_gate_outcome()],
        ),
        False,
        FAILED_OUTCOME,
        GATE_RED,
    ),
    _Case(
        # §3.2's only worked example, verbatim.
        "tie-gate-red-beats-no-output",
        lambda: _state(
            status=FAILED,
            stages=[_stage(artifacts={"out": None})],
            gate_outcomes=[_gate_outcome()],
        ),
        False,
        FAILED_OUTCOME,
        GATE_RED,
    ),
    _Case(
        "tie-gate-red-beats-stage-error",
        lambda: _state(
            status=FAILED,
            stages=[_stage(status=FAILED, exit_code=1, error="exit code 1")],
            gate_outcomes=[_gate_outcome(status=GATE_FAILED, key="suite")],
        ),
        False,
        FAILED_OUTCOME,
        GATE_RED,
    ),
    _Case(
        "tie-provider-error-beats-no-output",
        lambda: _state(
            status=FAILED,
            stages=[
                _stage(name="impliment-task", artifacts={"out": None}),
                _stage(name="fix", status=FAILED, exit_code=1, stop_reason="error"),
            ],
        ),
        False,
        FAILED_OUTCOME,
        PROVIDER_ERROR,
    ),
    _Case(
        "tie-provider-error-beats-stage-error",
        lambda: _state(
            status=FAILED,
            stages=[
                _stage(
                    status=FAILED,
                    exit_code=1,
                    stop_reason="error",
                    error="provider error: network unreachable",
                )
            ],
        ),
        False,
        FAILED_OUTCOME,
        PROVIDER_ERROR,
    ),
    _Case(
        "tie-no-output-beats-stage-error",
        lambda: _state(
            status=FAILED,
            stages=[
                _stage(name="impliment-task", artifacts={}),
                _stage(name="fix", status=FAILED, exit_code=1, error="exit code 1"),
            ],
        ),
        False,
        FAILED_OUTCOME,
        NO_OUTPUT,
    ),
    _Case(
        "tie-test-failed-beats-human-denied",
        lambda: _state(
            status=BLOCKED,
            stages=[_stage("test")],
            gates=[_gate(mechanism="human")],
            pr={"test_verdict": "Fail"},
        ),
        False,
        BLOCKED_OUTCOME,
        TEST_FAILED,
    ),
    _Case(
        "tie-human-denied-beats-review-blocked",
        lambda: _state(
            status=BLOCKED,
            workflow="prompt",
            gates=[_gate(mechanism="review-loop"), _gate(mechanism="human")],
        ),
        False,
        BLOCKED_OUTCOME,
        HUMAN_DENIED,
    ),
    _Case(
        "tie-review-blocked-beats-author-blocked",
        lambda: _state(
            status=BLOCKED,
            workflow="prompt",
            stages=[_stage("task-prompt")],
            gates=[_gate(mechanism="review-loop")],
        ),
        False,
        BLOCKED_OUTCOME,
        REVIEW_BLOCKED,
    ),
    # Status-keyed outcomes short-circuit before any predicate (Z85(a)).
    _Case(
        "tie-succeeded-beats-every-predicate",
        lambda: _state(
            status=SUCCEEDED_STATUS,
            stages=[_stage(artifacts={"out": None})],
            gates=[_gate(mechanism="human")],
            gate_outcomes=[_gate_outcome()],
        ),
        False,
        SUCCEEDED,
        None,
    ),
    _Case(
        "tie-aborted-beats-every-predicate",
        lambda: _state(
            status=ABORTED,
            stages=[_stage(status=FAILED, exit_code=1, stop_reason="error")],
            gates=[_gate(mechanism="human")],
            gate_outcomes=[_gate_outcome()],
        ),
        False,
        ABORTED,
        ABORTED,
    ),
    _Case(
        "tie-interrupted-beats-every-predicate",
        lambda: _state(
            status=RUNNING,
            gates=[_gate(mechanism="human")],
            gate_outcomes=[_gate_outcome()],
        ),
        False,
        INTERRUPTED,
        INTERRUPTED,
    ),
    _Case(
        "tie-running-beats-every-predicate",
        lambda: _state(
            status=RUNNING,
            gates=[_gate(mechanism="human")],
            gate_outcomes=[_gate_outcome()],
        ),
        True,
        RUNNING_OUTCOME,
        None,
    ),
)


# --------------------------------------------------------------------------- #
# Hand-calculated spec examples (the prompt's pinned pairs)
# --------------------------------------------------------------------------- #


def test_succeeded_is_status_keyed_with_no_reason() -> None:
    assert classify_run(_state(status=SUCCEEDED_STATUS), lock_held=False) == Outcome(
        "succeeded", None
    )


def test_running_splits_on_the_lock_argument_only() -> None:
    running = _state(status=RUNNING)
    assert classify_run(running, lock_held=True) == Outcome("running", None)
    assert classify_run(running, lock_held=False) == Outcome("interrupted", "interrupted")
    # The argument is the only source of activeness: nothing was read from disk.
    assert classify_run(running, lock_held=False) == Outcome("interrupted", "interrupted")


def test_aborted_is_status_keyed_with_the_same_reason() -> None:
    assert classify_run(_state(status=ABORTED), lock_held=False) == Outcome(
        "aborted", "aborted"
    )


def test_status_keyed_outcomes_do_not_consult_reason_predicates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Z85(a): terminal/status-keyed outcomes bypass the reason ladder entirely."""

    def _unexpected_reason(_state: RunState) -> str:
        raise AssertionError("status-keyed classification consulted a reason predicate")

    monkeypatch.setattr(outcome_module, "_reason", _unexpected_reason)

    assert classify_run(_state(status=SUCCEEDED_STATUS), lock_held=False) == Outcome(
        "succeeded", None
    )
    assert classify_run(_state(status=ABORTED), lock_held=False) == Outcome(
        "aborted", "aborted"
    )
    assert classify_run(_state(status=RUNNING), lock_held=True) == Outcome(
        "running", None
    )
    assert classify_run(_state(status=RUNNING), lock_held=False) == Outcome(
        "interrupted", "interrupted"
    )


def test_documented_worked_tie_gate_red_beats_no_output() -> None:
    """§3.2: a failed run with a clean no-output stage *and* a red gate is `gate-red`."""
    state = _state(
        status=FAILED,
        stages=[_stage(artifacts={"out": None})],
        gate_outcomes=[_gate_outcome()],
    )
    assert classify_run(state, lock_held=False) == Outcome("failed", "gate-red")


def test_test_verdict_fail_is_test_failed() -> None:
    state = _state(status=BLOCKED, stages=[_stage("test")], pr={"test_verdict": "Fail"})
    assert classify_run(state, lock_held=False) == Outcome("blocked", "test-failed")


def test_review_loop_denial_is_review_blocked() -> None:
    state = _state(status=BLOCKED, gates=[_gate(mechanism="review-loop")])
    assert classify_run(state, lock_held=False) == Outcome("blocked", "review-blocked")


# --------------------------------------------------------------------------- #
# The case tables, the closed vocabularies and the reserved reason
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("case", CASES, ids=_case_id)
def test_case_classifies_as_declared(case: _Case) -> None:
    assert classify_run(case.build(), lock_held=case.lock_held) == Outcome(
        case.outcome, case.reason
    )


@pytest.mark.parametrize("case", TIES, ids=_case_id)
def test_precedence_tie_resolves_to_the_first_rank(case: _Case) -> None:
    assert classify_run(case.build(), lock_held=case.lock_held) == Outcome(
        case.outcome, case.reason
    )


def test_vocabularies_are_the_closed_sets_of_the_design() -> None:
    assert OUTCOMES == {
        "succeeded",
        "failed",
        "blocked",
        "aborted",
        "running",
        "interrupted",
    }
    assert REASONS == {
        "gate-red",
        "provider-error",
        "no-output",
        "stage-error",
        "test-failed",
        "human-denied",
        "review-blocked",
        "author-blocked",
        "preflight-refused",
        "interrupted",
        "aborted",
        "unknown",
    }
    assert REACHABLE_REASONS == REASONS - {PREFLIGHT_REFUSED}


def test_reason_precedence_is_the_documented_order() -> None:
    """Z85(a)'s nine ranks, in order — a reorder is a contract change, not a refactor."""
    assert tuple(reason for reason, _ in REASON_PRECEDENCE) == (
        "gate-red",
        "provider-error",
        "no-output",
        "stage-error",
        "test-failed",
        "human-denied",
        "review-blocked",
        "author-blocked",
    )
    # `unknown` is the fallback, never a ranked predicate.
    assert "unknown" not in {reason for reason, _ in REASON_PRECEDENCE}


def test_every_outcome_and_reachable_reason_has_a_case() -> None:
    covered_outcomes = {case.outcome for case in CASES}
    covered_reasons = {case.reason for case in CASES} - {None}
    assert covered_outcomes == OUTCOMES
    assert covered_reasons == REACHABLE_REASONS


def test_preflight_refused_is_reserved_and_never_returned() -> None:
    """Z85(b): every preflight refusal exits before `create_run`, so no RunState carries one.

    The word stays in the closed vocabulary, but no fixture — and no synthesized record a
    writer could publish — may produce it: the reachability test asserts the absence rather
    than inventing a marker the writers never agreed to.
    """
    assert PREFLIGHT_REFUSED in REASONS
    assert PREFLIGHT_REFUSED not in REACHABLE_REASONS
    for case in CASES + TIES:
        assert classify_run(case.build(), lock_held=case.lock_held).reason != (
            PREFLIGHT_REFUSED
        )


def test_z18_classification_stops_are_unknown_not_human_denied() -> None:
    """Z86: the stop's denied gate carries a loop mechanism, so `human-denied` must not match."""
    for mechanism in (
        outcome_module.SPEC_GAP_MECHANISM,
        outcome_module.UNCLASSIFIED_MECHANISM,
    ):
        stop = _state(
            status=BLOCKED,
            workflow="prompt",
            stages=[_stage("task-prompt")],
            gates=[_gate(name="approve-task-prompt", mechanism=mechanism)],
        )
        assert classify_run(stop, lock_held=False) == Outcome("blocked", "unknown"), mechanism
        # The same shape with a person's mechanism *is* a human denial: the exclusion is
        # the discriminator, not the gate's presence.
        human = _state(
            status=BLOCKED,
            workflow="prompt",
            stages=[_stage("task-prompt")],
            gates=[_gate(name="approve-task-prompt", mechanism="human")],
        )
        assert classify_run(human, lock_held=False) == Outcome("blocked", "human-denied")


# --------------------------------------------------------------------------- #
# The container and the signature (Z85(d), §3)
# --------------------------------------------------------------------------- #


def test_outcome_is_a_frozen_two_field_dataclass() -> None:
    assert dataclasses.is_dataclass(Outcome)
    assert [f.name for f in dataclasses.fields(Outcome)] == ["outcome", "reason"]
    result = classify_run(_state(status=FAILED, stages=[_stage()]), lock_held=False)
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.reason = "gate-red"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.outcome = "succeeded"  # type: ignore[misc]


def test_signature_is_state_plus_keyword_only_lock_held() -> None:
    parameters = inspect.signature(classify_run).parameters
    assert list(parameters) == ["state", "lock_held"]
    assert parameters["lock_held"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["state"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD


# --------------------------------------------------------------------------- #
# Purity, fail-closed reading and the writer's vocabulary
# --------------------------------------------------------------------------- #


def test_classify_run_performs_no_io(monkeypatch: pytest.MonkeyPatch) -> None:
    """No lock file, no DB, no ``state.json``: ``lock_held`` is the only outside fact."""

    def _forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("classify_run performed I/O")

    for target in (builtins, sqlite3):
        for name in ("open", "connect"):
            if hasattr(target, name):
                monkeypatch.setattr(target, name, _forbidden, raising=True)
    for name in ("open", "read_text", "write_text", "read_bytes", "write_bytes"):
        monkeypatch.setattr(Path, name, _forbidden, raising=True)

    state = _state(status=RUNNING, stages=[_stage(status=RUNNING, exit_code=None)])
    assert classify_run(state, lock_held=True) == Outcome("running", None)
    assert classify_run(state, lock_held=False) == Outcome("interrupted", "interrupted")


def test_absent_mapping_fields_read_as_absent_not_an_error() -> None:
    """``pr``/``artifacts`` are read with ``.get``; a null field is absent, never a crash."""
    stage = _stage(status=FAILED, exit_code=1, error="exit code 1")
    stage.artifacts = None  # type: ignore[assignment]
    state = _state(status=BLOCKED, stages=[stage])
    state.pr = None  # type: ignore[assignment]
    assert classify_run(state, lock_held=False) == Outcome("blocked", "unknown")

    # A null ``artifacts`` on a *succeeded* stage reads as absent output — the U1 shape —
    # exactly like a missing ``out`` key (``.get``, never a subscript).
    u1 = _stage()
    u1.artifacts = None  # type: ignore[assignment]
    failed = _state(status=FAILED, stages=[u1])
    assert classify_run(failed, lock_held=False) == Outcome("failed", "no-output")


def test_unpublished_status_fails_closed_without_raising() -> None:
    """A `planned` record is never published (`--dry-run`, §9.4); it must still classify."""
    planned = _state(status="planned", stages=[_stage(status="planned", exit_code=None)])
    assert classify_run(planned, lock_held=False) == Outcome("planned", "unknown")
    assert classify_run(planned, lock_held=False).reason in REACHABLE_REASONS


def test_predicate_constants_match_the_writers_they_read() -> None:
    """The classifier's literals are pinned to the modules that publish them."""
    from aidw.findings import SPEC_GAP
    from aidw.stage_registry import DEFAULTS
    from aidw.workflows import implement as implement_workflow
    from aidw.workflows import prompt as prompt_workflow

    assert outcome_module.SPEC_GAP_MECHANISM == SPEC_GAP
    assert outcome_module.SPEC_GAP_MECHANISM == prompt_workflow.SPEC_GAP_MECHANISM
    assert outcome_module.UNCLASSIFIED_MECHANISM == prompt_workflow.UNCLASSIFIED_MECHANISM
    # `review-loop` is a literal at the prompt loop's recording sites; `blocked_resume_reason`
    # keys the same three mechanisms.
    assert outcome_module.PROMPT_LOOP_DENIAL_MECHANISMS == frozenset(
        {SPEC_GAP, prompt_workflow.UNCLASSIFIED_MECHANISM, "review-loop"}
    )
    assert outcome_module.TEST_VERDICT_KEY == implement_workflow.TEST_VERDICT_KEY
    assert outcome_module.TEST_FAIL == implement_workflow.FAIL
    assert outcome_module.PROMPT_WORKFLOW in DEFAULTS


# --------------------------------------------------------------------------- #
# Seeded property run
# --------------------------------------------------------------------------- #

#: Pinned ``seed`` + ``numRuns`` (no ``hypothesis`` in this repo: pytest only, AGENTS.md
#: "Tests"). The sample *is* the seed, so a failure reproduces exactly.
OUTCOME_PROPERTY_SEED = 20261207
OUTCOME_PROPERTY_RUNS = 48

_PROPERTY_STATUSES = (SUCCEEDED_STATUS, FAILED, BLOCKED, ABORTED, RUNNING)
_PROPERTY_WORKFLOWS = ("prompt", "implement", "review", "fix")
_PROPERTY_STAGE_STATUSES = ("planned", RUNNING, SUCCEEDED_STATUS, FAILED, "skipped")
_PROPERTY_EXIT_CODES: tuple[int | None, ...] = (None, 0, 1, 2)
_PROPERTY_STOP_REASONS: tuple[str | None, ...] = (None, "stop", "error", "length")
_PROPERTY_ARTIFACTS: tuple[dict[str, Any], ...] = (
    {},
    {"out": None},
    {"out": "stages/impliment-task.out.txt"},
    {"skip_reason": "already ticked"},
)
_PROPERTY_ERRORS: tuple[str | None, ...] = (
    None,
    "provider error: 402 Payment Required",
    "provider error: connection reset",
    "exit code 1",
    "timeout",
)
_PROPERTY_DECISIONS = ("approved", "denied")
_PROPERTY_MECHANISMS = (
    "human",
    "human-default",
    "noninteractive",
    "review-loop",
    "spec-gap",
    "unclassified",
)
_PROPERTY_GATE_STATUSES = (PASSED, GATE_FAILED)
_PROPERTY_PR: tuple[dict[str, Any], ...] = (
    {},
    {"number": 42},
    {"test_verdict": "Fail"},
    {"test_verdict": None},
    {"test_verdict": "Pass"},
)


def _random_state(rng: random.Random) -> RunState:
    """One generated record: every field the predicates read is drawn, not hand-picked."""
    stages = [
        StageRecord(
            name=f"stage-{index}",
            agent="implementer",
            model="provider/model",
            status=rng.choice(_PROPERTY_STAGE_STATUSES),
            exit_code=rng.choice(_PROPERTY_EXIT_CODES),
            stop_reason=rng.choice(_PROPERTY_STOP_REASONS),
            artifacts=dict(rng.choice(_PROPERTY_ARTIFACTS)),
            error=rng.choice(_PROPERTY_ERRORS),
        )
        for index in range(rng.randint(0, 3))
    ]
    gates = [
        GateRecord(
            name=f"gate-{index}",
            decision=rng.choice(_PROPERTY_DECISIONS),
            mechanism=rng.choice(_PROPERTY_MECHANISMS),
            at=_CREATED_AT,
        )
        for index in range(rng.randint(0, 2))
    ]
    gate_outcomes = [
        _gate_outcome(status=rng.choice(_PROPERTY_GATE_STATUSES), key=f"gate-{index}")
        for index in range(rng.randint(0, 2))
    ]
    return _state(
        status=rng.choice(_PROPERTY_STATUSES),
        workflow=rng.choice(_PROPERTY_WORKFLOWS),
        stages=stages,
        gates=gates,
        gate_outcomes=gate_outcomes,
        pr=dict(rng.choice(_PROPERTY_PR)),
    )


def test_classify_run_property() -> None:
    """Seeded property run (``seed``/``numRuns`` pinned above) over generated records.

    Invariants for every sample: the call is deterministic (two calls are equal); the
    record and every field it holds are unchanged (``deepcopy`` equality *and* an
    ``asdict`` snapshot); the outcome is the status-keyed one §3.1 requires; both words are
    in their closed vocabularies (so the reserved reason is unreachable); and ``reason`` is
    ``None`` exactly for ``succeeded``/``running``.
    """
    rng = random.Random(OUTCOME_PROPERTY_SEED)

    for case in range(OUTCOME_PROPERTY_RUNS):
        state = _random_state(rng)
        snapshot = copy.deepcopy(state)
        before = dataclasses.asdict(state)
        lock_held = rng.random() < 0.5

        first = classify_run(state, lock_held=lock_held)
        second = classify_run(state, lock_held=lock_held)

        assert first == second, case
        assert state == snapshot, case
        assert dataclasses.asdict(state) == before, case

        assert first.outcome in OUTCOMES, case
        assert first.reason is None or first.reason in REACHABLE_REASONS, case
        assert (first.reason is None) == (first.outcome in {"succeeded", "running"}), case

        if state.status == RUNNING:
            expected = RUNNING_OUTCOME if lock_held else INTERRUPTED
        else:
            expected = state.status
        assert first.outcome == expected, case
