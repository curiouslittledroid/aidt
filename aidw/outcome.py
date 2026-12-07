"""The derived run outcome and failure reason (docs/specs/run-observability.md §3; 10-OB1.1).

``classify_run(state, *, lock_held)`` answers the operator's question about a finished run —
"how did it end, and why" — from a :class:`~aidw.state.RunState` plus the one fact a record
cannot hold, whether the run's worktree lock is still held. It is a **pure** function: it
reads ``RunState`` fields and its argument, performs no I/O, mutates nothing, and returns an
equal value on every call (§3, §12). ``lock_held`` is deliberately an argument rather than
something re-derived from the lock file or a DB (Z84(d)): only the caller that holds the
lock knows whether the process is alive, and reading it here would break the no-I/O
contract the determinism property sweep asserts.

The taxonomy is **derived, never stored** (docs/specs/08-decisions.md §17 Z84(a)): nothing is
written back into ``state.json``, ``SCHEMA_VERSION`` stays 1 and the stored ``status`` words
are untouched, so a classification is reproducible from the record and the index OB2 adds
stays a rebuildable cache. Both vocabularies are closed — the six outcomes of §3.1 and the
twelve reasons of §3.2 — and the precedence between reasons is a data table
(:data:`REASON_PRECEDENCE`) rather than an inline sequence of branches, so the order §3.2
fixes is readable, testable on its own, and impossible to reorder by accident (Z85(a)).

Three mappings are not the obvious reading of their names, which is why §3.2 carries a
predicate column (Z85(c)) and each is read off the field the writer actually publishes:

* ``no-output`` leaves *its own stage* ``succeeded`` (exit 0, no final message) while the run
  is ``failed`` — the U1 case — so the stage must never be required to be ``failed``;
* ``provider-error`` has no ``errorMessage`` field to read: the runner folds the provider's
  message into ``StageRecord.error`` as ``provider error: …`` (``aidw/runner.py``);
* ``author-blocked`` records no gate and leaves the author stage ``succeeded``
  (``aidw/workflows/prompt.py:_mark_blocked``), so it is detected only from the workflow,
  the run status and the *absence* of a denied gate and of a ``test_verdict``.

``preflight-refused`` is **reserved, not reachable** (Z85(b)): every preflight refusal exits
before ``create_run``, so no ``RunState`` exists to classify. The word stays in the closed
vocabulary because the refusal is real to the operator; until refusals are recorded,
:func:`classify_run` never returns it and the reachability test asserts exactly that rather
than inventing a marker no writer produces.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from aidw.state import (
    ABORTED,
    BLOCKED,
    FAILED,
    PASSED,
    RUNNING,
    SUCCEEDED,
    RunState,
)

# --------------------------------------------------------------------------- #
# The container (§3, Z85(d))
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Outcome:
    """One classified run: the outcome word and its failure reason (§3).

    Frozen rather than a ``NamedTuple`` or a ``TypedDict`` (Z85(d)): a returned value must
    not be editable in place, which is what lets the determinism/no-mutation property sweep
    assert exactly that. ``reason`` is ``None`` — never a ``""`` sentinel — exactly for
    ``succeeded`` and ``running``, so "there is no failure reason" needs no special case in
    any reader.
    """

    outcome: str
    reason: str | None


# --------------------------------------------------------------------------- #
# The closed vocabularies (§3.1, §3.2)
# --------------------------------------------------------------------------- #

#: The one outcome word that is not also a stored ``status``: a ``running`` record whose
#: worktree lock is gone (§3.1). Its reason is the same word (§3.2).
INTERRUPTED = "interrupted"

#: The six outcomes (§3.1).
OUTCOMES: frozenset[str] = frozenset(
    {SUCCEEDED, FAILED, BLOCKED, ABORTED, RUNNING, INTERRUPTED}
)

# Reasons (§3.2). The words are the contract, so they are named constants here rather than
# inline literals a reader of a later surface could typo or synonym.
GATE_RED = "gate-red"
PROVIDER_ERROR = "provider-error"
NO_OUTPUT = "no-output"
STAGE_ERROR = "stage-error"
TEST_FAILED = "test-failed"
HUMAN_DENIED = "human-denied"
REVIEW_BLOCKED = "review-blocked"
AUTHOR_BLOCKED = "author-blocked"
PREFLIGHT_REFUSED = "preflight-refused"
UNKNOWN = "unknown"

#: The twelve reasons (§3.2). Closed: a new reason amends the design, never this tuple.
REASONS: frozenset[str] = frozenset(
    {
        GATE_RED,
        PROVIDER_ERROR,
        NO_OUTPUT,
        STAGE_ERROR,
        TEST_FAILED,
        HUMAN_DENIED,
        REVIEW_BLOCKED,
        AUTHOR_BLOCKED,
        PREFLIGHT_REFUSED,
        INTERRUPTED,
        ABORTED,
        UNKNOWN,
    }
)

#: Every reason a ``RunState`` can carry: all of :data:`REASONS` except the reserved
#: ``preflight-refused``, which no writer records (Z85(b)).
REACHABLE_REASONS: frozenset[str] = REASONS - {PREFLIGHT_REFUSED}

# --------------------------------------------------------------------------- #
# The field values the predicates read (05-run-state.md §9.2)
# --------------------------------------------------------------------------- #

#: A denied human/loop gate decision (``GateRecord.decision``).
DENIED = "denied"

#: The ``prompt`` workflow's own gate denial mechanism (``aidw/workflows/prompt.py``).
REVIEW_LOOP_MECHANISM = "review-loop"
#: Z18's two fail-closed classification-stop mechanisms (``aidw/workflows/prompt.py``).
SPEC_GAP_MECHANISM = "spec-gap"
UNCLASSIFIED_MECHANISM = "unclassified"

#: The mechanisms the ``prompt`` loop writes for its **own** refusals — a terminal review
#: verdict, or a Z18 classification stop. A denied gate carrying one of these is not a
#: person's decision, so it never classifies ``human-denied`` (Z86); ``blocked_resume_reason``
#: already splits the same three sets ("denied by the review loop", "… by the task review's
#: finding classification", "… by a human decision").
PROMPT_LOOP_DENIAL_MECHANISMS: frozenset[str] = frozenset(
    {REVIEW_LOOP_MECHANISM, SPEC_GAP_MECHANISM, UNCLASSIFIED_MECHANISM}
)

#: The only workflow whose author stage can report ``blocked:`` (L1.3, §3.2).
PROMPT_WORKFLOW = "prompt"

#: ``state.pr``'s recorded tester verdict key and its in-scope failing token (§9.2, Z10).
#: Pinned against ``aidw/workflows/implement.py`` by ``tests/test_outcome.py`` so the two
#: spellings cannot drift.
TEST_VERDICT_KEY = "test_verdict"
TEST_FAIL = "Fail"

#: The prefix the runner puts on a folded provider message (``aidw/runner.py``).
PROVIDER_ERROR_PREFIX = "provider error:"


def _mapping(value: Any) -> Mapping[str, Any]:
    """A JSON object field as a mapping; anything else reads as absent.

    ``RunState.pr`` and ``StageRecord.artifacts`` are dicts on every record a writer
    publishes, but a truncated or hand-edited ``state.json`` can carry ``null``. The
    classifier fails closed to ``unknown`` instead of raising from a lookup (§3.2).
    """
    return value if isinstance(value, Mapping) else {}


# --------------------------------------------------------------------------- #
# The per-reason predicates (§3.2's "Predicate over RunState" column)
# --------------------------------------------------------------------------- #


def _gate_red(state: RunState) -> bool:
    """A recorded verification gate did not pass (``gate_outcomes``, not ``gates``).

    ``gate_outcomes`` is the verification list (:class:`aidw.state.GateOutcome`); ``gates``
    holds human decisions and its records have no ``status`` at all, so reading one for the
    other is the mistake this note exists to prevent.
    """
    return any(not record.passed for record in state.gate_outcomes)


def _provider_error(state: RunState) -> bool:
    """The provider failed a call: Pi's ``stop_reason`` is ``error`` or the folded message.

    There is no ``errorMessage`` on :class:`aidw.state.StageRecord`; the runner writes the
    provider's own message into ``error`` as ``provider error: …`` (§3.2, Z85(c)).
    """
    return any(
        stage.stop_reason == "error"
        or (stage.error or "").startswith(PROVIDER_ERROR_PREFIX)
        for stage in state.stages
    )


def _no_output(state: RunState) -> bool:
    """A stage exited 0, was recorded ``succeeded``, and wrote no final text (U1).

    The run around it is ``failed`` while the stage itself is ``succeeded`` — requiring the
    stage to be failed would miss the one case this reason exists for (§3.2).
    """
    return any(
        stage.exit_code == 0
        and stage.status == SUCCEEDED
        and _mapping(stage.artifacts).get("out") is None
        for stage in state.stages
    )


def _stage_error(state: RunState) -> bool:
    """A failed run with a failed stage: the failed branch's fallback (§3.2)."""
    return state.status == FAILED and any(
        stage.status == FAILED for stage in state.stages
    )


def _test_failed(state: RunState) -> bool:
    """``implement``'s in-scope tester recorded a ``Fail`` verdict (Z10, §3.2)."""
    return (
        state.status == BLOCKED
        and _mapping(state.pr).get(TEST_VERDICT_KEY) == TEST_FAIL
    )


def _human_denied(state: RunState) -> bool:
    """A person's denied gate decision: the *residual* denial (§3.2, Z86).

    Excludes every mechanism the ``prompt`` loop writes for its own refusals, so a Z18
    classification stop — a denied ``approve-task-prompt`` gate with ``spec-gap`` or
    ``unclassified`` — falls through to ``unknown`` exactly as its §3.2 row states.
    """
    return any(
        gate.decision == DENIED
        and gate.mechanism not in PROMPT_LOOP_DENIAL_MECHANISMS
        for gate in state.gates
    )


def _review_blocked(state: RunState) -> bool:
    """The review loop refused the work: a ``review-loop`` denied gate (§3.2)."""
    return any(
        gate.decision == DENIED and gate.mechanism == REVIEW_LOOP_MECHANISM
        for gate in state.gates
    )


def _author_blocked(state: RunState) -> bool:
    """The task-prompt author reported ``blocked:`` (L1.3, §3.2).

    ``_mark_blocked`` records no gate for this shape and leaves the author stage
    ``succeeded``, so the only signals are the workflow, the blocked status, and the
    *absence* of a denied gate and of a ``test_verdict`` key.
    """
    return (
        state.workflow == PROMPT_WORKFLOW
        and state.status == BLOCKED
        and not any(gate.decision == DENIED for gate in state.gates)
        and TEST_VERDICT_KEY not in _mapping(state.pr)
    )


#: §3.2's precedence, first match wins (Z85(a)). Data, not a branch chain: the status-keyed
#: outcomes short-circuit in :func:`classify_run` before this table is consulted, and
#: ``unknown`` is the fallback rather than a row, so neither can be reordered by accident.
#: Rejected and pinned against by tests: ranking a specific stage signal (``provider-error``,
#: ``no-output``) above ``gate-red``, which contradicts the spec's only worked example.
REASON_PRECEDENCE: tuple[tuple[str, Callable[[RunState], bool]], ...] = (
    (GATE_RED, _gate_red),
    (PROVIDER_ERROR, _provider_error),
    (NO_OUTPUT, _no_output),
    (STAGE_ERROR, _stage_error),
    (TEST_FAILED, _test_failed),
    (HUMAN_DENIED, _human_denied),
    (REVIEW_BLOCKED, _review_blocked),
    (AUTHOR_BLOCKED, _author_blocked),
)


def _reason(state: RunState) -> str:
    """The first matching reason in §3.2's precedence, else ``unknown``."""
    for reason, predicate in REASON_PRECEDENCE:
        if predicate(state):
            return reason
    return UNKNOWN


def classify_run(state: RunState, *, lock_held: bool) -> Outcome:
    """Classify one recorded run (§3.1 outcomes, §3.2 reasons, §3.2 precedence).

    Pure: no I/O, no mutation, deterministic. ``succeeded``, ``running``/``interrupted`` and
    ``aborted`` are **status-keyed** and short-circuit before any predicate is consulted
    (Z85(a)) — a run that was aborted or lost its process was not failed by a gate. Every
    other record resolves its reason through :data:`REASON_PRECEDENCE`; ``reason`` is
    ``None`` exactly for ``succeeded`` and ``running``.

    A ``status`` outside §3.1's vocabulary is unreachable from a published ``state.json``:
    a ``--dry-run`` plan is never published (05-run-state.md §9.4) and the workflows write
    only ``running``/``succeeded``/``failed``/``blocked``/``aborted``. Should one arrive
    anyway — a foreign or hand-edited record — the classifier still fails closed to
    ``reason="unknown"`` and reports the record's own status word as its outcome rather than
    raising or inventing a failure the record never recorded.
    """
    status = state.status
    if status == SUCCEEDED:
        return Outcome(SUCCEEDED, None)
    if status == RUNNING:
        if lock_held:
            return Outcome(RUNNING, None)
        # No live lock: the process died without a terminal write (§3.1's V1(e) case).
        return Outcome(INTERRUPTED, INTERRUPTED)
    if status == ABORTED:
        return Outcome(ABORTED, ABORTED)
    return Outcome(status, _reason(state))
