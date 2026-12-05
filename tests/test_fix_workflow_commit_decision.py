"""Fix workflow: the commit-decision, green-rule and `is_test_stage` helpers.

The four-case commit table and its seeded property, the failure message, the
retest-only stage name, and the green rule and its purity.

Split out of ``tests/test_fix_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import random

from aidw.state import (
    FAILED,
)
from aidw.workflows import fix as fix_workflow

from fix_workflow_harness import (
    COMMIT_PROPERTY_RUNS,
    COMMIT_PROPERTY_SEED,
    _record,
)


def test_commit_decision_is_the_four_case_table() -> None:
    """One hand-calculated example per row of D3's table."""
    closed = [{"number": 101}]

    commit = fix_workflow.commit_decision(tree_dirty=True, closed_issues=closed)
    assert commit.action == fix_workflow.COMMIT_ACTION_COMMIT
    # A decision that runs the stage never carries a reason to print as one.
    assert commit.reason == ""

    dirty_skip = fix_workflow.commit_decision(tree_dirty=True, closed_issues=[])
    assert dirty_skip.action == fix_workflow.COMMIT_ACTION_SKIP
    assert dirty_skip.reason == fix_workflow.COMMIT_SKIP_DIRTY_UNOWNED
    assert "not this run's" in dirty_skip.reason

    clean_skip = fix_workflow.commit_decision(tree_dirty=False, closed_issues=[])
    assert clean_skip.action == fix_workflow.COMMIT_ACTION_SKIP
    assert clean_skip.reason == fix_workflow.COMMIT_SKIP_CLEAN_NOOP
    assert "nothing to commit" in clean_skip.reason

    clean_fail = fix_workflow.commit_decision(
        tree_dirty=False, closed_issues=[{"number": 1}, {"number": 2}]
    )
    assert clean_fail.action == fix_workflow.COMMIT_ACTION_FAIL
    assert "2 issue(s)" in clean_fail.reason
    assert "nothing to push" in clean_fail.reason


def test_commit_decision_is_deterministic_and_pure_property() -> None:
    """Seeded property run (seed/runs pinned above): the table, purity and determinism.

    For every sampled ``(tree_dirty, closed count)`` the decision is the table's action, a
    second call returns an equal immutable value, a ``commit`` decision carries no reason and
    every other one always does, and the caller's ``closed_issues`` list — the run's own
    accumulated list — is never mutated.
    """
    rng = random.Random(COMMIT_PROPERTY_SEED)
    expected = {
        (True, True): fix_workflow.COMMIT_ACTION_COMMIT,
        (True, False): fix_workflow.COMMIT_ACTION_SKIP,
        (False, False): fix_workflow.COMMIT_ACTION_SKIP,
        (False, True): fix_workflow.COMMIT_ACTION_FAIL,
    }

    for case in range(COMMIT_PROPERTY_RUNS):
        dirty = rng.choice([True, False])
        count = rng.choice([0, 1, 2, 7])
        closed = [{"number": number, "title": f"child {number}"} for number in range(count)]
        before = [dict(item) for item in closed]

        first = fix_workflow.commit_decision(tree_dirty=dirty, closed_issues=closed)
        second = fix_workflow.commit_decision(tree_dirty=dirty, closed_issues=closed)

        assert first == second, case
        assert closed == before, case
        assert first.action == expected[(dirty, bool(count))], (case, dirty, count)
        assert (first.reason == "") == (
            first.action == fix_workflow.COMMIT_ACTION_COMMIT
        ), (case, first)


def test_commit_failure_message_names_the_pr_and_the_branch() -> None:
    """Req 5/req 6: every failure is one shape, and it names the PR and the branch."""
    message = fix_workflow.commit_failure_message(42, "03-H3.3", "the push did not land")
    assert "#42" in message
    assert "03-H3.3" in message
    assert "the push did not land" in message
    assert message.startswith("commit-and-push failed for PR #42")
    # An unresolved branch is named as such rather than omitted.
    assert "(unresolved)" in fix_workflow.commit_failure_message(42, None, "why")


def test_is_test_stage_names_only_the_loops_retest() -> None:
    """Req 4(b)'s vocabulary: exactly ``iter{N}-test``, anchored on both ends."""
    for name in ("iter1-test", "iter12-test"):
        assert fix_workflow.is_test_stage(name)
    for name in (
        "test",
        "iter-test",
        "iter1-test-extra",
        "xiter1-test",
        "iter1-code-review",
        "round1-approve-review-followups",
        "iter1-test ",
        # Non-ASCII digits are not the registry's `{iteration}` rendering.
        "iter\u0661-test",
    ):
        assert not fix_workflow.is_test_stage(name), name


def test_the_green_rule_holds_for_a_converged_approved_run() -> None:
    """Req 4: green iff converged, every re-test succeeded, and the verdict is ``Approve``."""
    evidence = fix_workflow.tick_evidence(
        loop_closed=True,
        test_records=[_record("iter1-test"), _record("iter2-test")],
        latest_verdict="Approve",
    )
    assert evidence.green is True
    assert evidence.reason == ""


def test_the_green_rule_withholds_every_other_outcome() -> None:
    """One hand-calculated example per failing path, each with its own reason."""
    not_closed = fix_workflow.tick_evidence(
        loop_closed=False,
        test_records=[_record("iter1-test")],
        latest_verdict="Approve",
    )
    assert not_closed.green is False
    assert "converged" in not_closed.reason

    red_test = fix_workflow.tick_evidence(
        loop_closed=True,
        test_records=[_record("iter1-test"), _record("iter2-test", FAILED)],
        latest_verdict="Approve",
    )
    assert red_test.green is False
    assert "iter2-test" in red_test.reason
    assert "iter1-test" not in red_test.reason

    empty_run = fix_workflow.tick_evidence(
        loop_closed=True, test_records=[], latest_verdict=None
    )
    assert empty_run.green is False
    assert "no re-review verdict" in empty_run.reason

    requested = fix_workflow.tick_evidence(
        loop_closed=True,
        test_records=[_record("iter1-test")],
        latest_verdict="Request changes",
    )
    assert requested.green is False
    assert "`Request changes`" in requested.reason

    # A green verdict never carries a reason, and a withheld one always does.
    for evidence in (not_closed, red_test, empty_run, requested):
        assert evidence.reason != ""


def test_the_green_rule_is_pure() -> None:
    """Purity: no input mutation, no I/O, deterministic."""
    records = [_record("iter1-test"), _record("iter2-test", FAILED)]
    before = [(record.name, record.status) for record in records]

    first = fix_workflow.tick_evidence(
        loop_closed=True, test_records=records, latest_verdict="Approve"
    )
    second = fix_workflow.tick_evidence(
        loop_closed=True, test_records=records, latest_verdict="Approve"
    )

    assert first == second
    assert [(record.name, record.status) for record in records] == before
    assert fix_workflow.STOP_REASON.format(stop="a failed stage").startswith(
        "fix stopped before the loop converged"
    )
