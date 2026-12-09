"""Unit tests for the pure selection logic in ``logic.py``.

Run with: uv run pytest prompts/scripts/review-followup/tests
"""

from __future__ import annotations

import json
import random

import pytest

import gh
import logic
import review_followup
from logic import (
    CLOSE_ACTION_CLOSE,
    CLOSE_ACTION_NOOP,
    CLOSE_REFUSAL_MISSING_LABELS,
    CLOSE_REFUSAL_NOT_OPEN,
    UNSTART_ACTION_DELETE,
    UNSTART_ACTION_NOOP,
    ApprovalPlan,
    BatchSelection,
    ChildIssue,
    ClosePlan,
    IssueComment,
    ParsedArgs,
    Selection,
    UnstartPlan,
    approval_plan,
    availability,
    can_override_selection,
    close_plan,
    closing_body_repeats_status,
    has_exact_comment,
    is_approved,
    is_in_flight,
    parse_args,
    parse_comments,
    priority_label,
    select_available,
    select_first_available,
    status_flags,
    unstart_plan,
)
from proc import UsageError

#: Pinned seed and run count for the property sweep below (AGENTS.md "Tests": pytest only, no
#: ``hypothesis``, so a reproducible sample is the generator and there is no shrinking).
PROPERTY_SEED = 20261120
PROPERTY_RUNS = 64


def child(**overrides: object) -> ChildIssue:
    values: dict[str, object] = {
        "number": 100,
        "title": "Fix a thing",
        "url": "https://github.com/o/r/issues/100",
        "state": "OPEN",
        "labels": ["review-follow-up", "must-fix", "approve-fix"],
        "comment_bodies": [],
    }
    values.update(overrides)
    return ChildIssue(**values)  # type: ignore[arg-type]


def selection_of(selected: ChildIssue | None) -> Selection:
    return Selection(selected=selected, skipped=[])


# ── hasExactComment ───────────────────────────────────────────────────────


def test_has_exact_comment_matches_only_the_exact_body() -> None:
    assert has_exact_comment(["Status: fixed"], "Status: fixed") is True
    assert has_exact_comment(["Status: fixed pending"], "Status: fixed") is False
    assert has_exact_comment(["status: fixed"], "Status: fixed") is False
    assert has_exact_comment(["Status: fixed "], "Status: fixed") is False
    assert has_exact_comment([], "Status: fixed") is False


def test_status_flags_never_treat_a_mention_as_a_status() -> None:
    bodies = ["Decision: approve-fix", "Preamble\nStatus: in progress was recorded"]
    flags = status_flags(bodies)
    assert (flags.in_progress, flags.fixed) == (False, False)


# ── availability ──────────────────────────────────────────────────────────


def test_availability_accepts_an_open_approved_child() -> None:
    verdict = availability(child())
    assert verdict.available is True
    assert verdict.reason is None


def test_availability_rejects_a_closed_child() -> None:
    verdict = availability(child(state="CLOSED"))
    assert (verdict.available, verdict.reason) == (False, "CLOSED")


def test_availability_rejects_a_child_without_approve_fix() -> None:
    verdict = availability(child(labels=["review-follow-up", "must-fix"]))
    assert (verdict.available, verdict.reason) == (False, "MISSING_APPROVE_FIX")


def test_availability_rejects_a_child_with_decision_pending() -> None:
    verdict = availability(
        child(labels=["review-follow-up", "must-fix", "approve-fix", "decision-pending"])
    )
    assert (verdict.available, verdict.reason) == (False, "DECISION_PENDING")


def test_availability_rejects_a_child_already_in_progress() -> None:
    verdict = availability(child(comment_bodies=["Status: in progress"]))
    assert (verdict.available, verdict.reason) == (False, "STATUS_IN_PROGRESS")


def test_availability_rejects_a_child_already_fixed() -> None:
    verdict = availability(child(comment_bodies=["Status: fixed"]))
    assert (verdict.available, verdict.reason) == (False, "STATUS_FIXED")


# ── selectFirstAvailable ──────────────────────────────────────────────────


def test_selects_the_first_available_child_in_native_order() -> None:
    selection = select_first_available([child(number=1, state="CLOSED"), child(number=2)])
    assert selection.selected is not None
    assert selection.selected.number == 2
    assert len(selection.skipped) == 1
    skipped = selection.skipped[0]
    assert (skipped.number, skipped.reason) == (1, "CLOSED")
    assert skipped.url == "https://github.com/o/r/issues/100"


def test_records_the_skip_reason_for_each_child_before_the_selection() -> None:
    selection = select_first_available(
        [
            child(number=1, labels=["review-follow-up"]),
            child(number=2, comment_bodies=["Status: fixed"]),
            child(number=3),
        ]
    )
    assert selection.selected is not None
    assert selection.selected.number == 3
    assert [skipped.reason for skipped in selection.skipped] == [
        "MISSING_APPROVE_FIX",
        "STATUS_FIXED",
    ]


def test_does_not_inspect_children_after_the_selected_one() -> None:
    selection = select_first_available([child(number=1), child(number=2, state="CLOSED")])
    assert selection.selected is not None
    assert selection.selected.number == 1
    assert selection.skipped == []


def test_returns_no_selection_when_every_child_is_unavailable() -> None:
    selection = select_first_available([child(number=1, state="CLOSED"), child(number=2, state="CLOSED")])
    assert selection.selected is None
    assert len(selection.skipped) == 2


def test_handles_an_empty_child_list() -> None:
    selection = select_first_available([])
    assert selection.selected is None
    assert selection.skipped == []


# ── selectAvailable (05-B1.1, docs/specs/04-workflows.md §8.4) ─────────────────────────────────


def test_select_available_returns_the_first_n_available_in_native_order() -> None:
    """Hand-calculated: #1 closed, #2/#3/#4 available, limit 2 → #2 and #3."""
    batch = select_available(
        [
            child(number=1, state="CLOSED"),
            child(number=2),
            child(number=3),
            child(number=4),
        ],
        2,
    )
    assert [selected.number for selected in batch.selected] == [2, 3]
    assert [(skipped.number, skipped.reason) for skipped in batch.skipped] == [
        (1, "CLOSED")
    ]
    # The scan contract: inspected up to and including the last selected child.
    assert len(batch.skipped) + len(batch.selected) == 3


def test_select_available_with_limit_one_is_the_single_select_as_a_list() -> None:
    """The batch path never returns a bare object, even for one child."""
    children = [child(number=1, state="CLOSED"), child(number=2), child(number=3)]
    single = select_first_available(children)
    batch = select_available(children, 1)

    assert isinstance(batch.selected, list)
    assert [selected.number for selected in batch.selected] == [single.selected.number]
    assert [skipped.number for skipped in batch.skipped] == [
        skipped.number for skipped in single.skipped
    ]


def test_select_available_limit_beyond_availability_returns_all_available() -> None:
    batch = select_available(
        [child(number=1), child(number=2, state="CLOSED"), child(number=3)], 10
    )
    assert [selected.number for selected in batch.selected] == [1, 3]
    assert [skipped.number for skipped in batch.skipped] == [2]


def test_select_available_with_no_available_child_is_an_empty_batch() -> None:
    """The empty batch is the caller's `EXIT_NONE_AVAILABLE` case, not a usage error."""
    batch = select_available([child(number=1, state="CLOSED"), child(number=2, state="CLOSED")], 3)
    assert batch.selected == []
    assert [skipped.number for skipped in batch.skipped] == [1, 2]


def test_select_available_does_not_inspect_children_after_the_batch() -> None:
    batch = select_available([child(number=1), child(number=2), child(number=3, state="CLOSED")], 2)
    assert [selected.number for selected in batch.selected] == [1, 2]
    assert batch.skipped == []


def test_select_available_skips_only_up_to_the_last_selected_child() -> None:
    """#1/#3 unavailable, #2/#4/#5 available, limit 2 → #2 and #4; #3 skipped, #5 not."""
    batch = select_available(
        [
            child(number=1, state="CLOSED"),
            child(number=2),
            child(number=3, labels=["review-follow-up"]),
            child(number=4),
            child(number=5),
        ],
        2,
    )
    assert [selected.number for selected in batch.selected] == [2, 4]
    assert [(skipped.number, skipped.reason) for skipped in batch.skipped] == [
        (1, "CLOSED"),
        (3, "MISSING_APPROVE_FIX"),
    ]


@pytest.mark.parametrize("limit", [0, -1])
def test_select_available_refuses_a_non_positive_limit(limit: int) -> None:
    """Fail closed, naming `--limit`: an empty result would read as "none available"."""
    with pytest.raises(UsageError, match="--limit must be a positive integer"):
        select_available([child(number=1)], limit)


def test_select_available_does_not_mutate_its_input() -> None:
    children = [child(number=1, state="CLOSED"), child(number=2), child(number=3)]
    before = [(item.number, item.state, list(item.labels), list(item.comment_bodies)) for item in children]

    select_available(children, 2)

    assert [
        (item.number, item.state, list(item.labels), list(item.comment_bodies))
        for item in children
    ] == before


def test_select_available_property_native_order_prefix_and_bounded_width() -> None:
    """Property sweep over random availability: the batch is always a native-order prefix.

    ``selected`` must be available children only, in native order, at most ``limit`` of them;
    ``skipped`` must be unavailable children only; and the two together must be exactly the
    children up to and including the last selected one (the inspected prefix).
    """
    rng = random.Random(PROPERTY_SEED)
    for _ in range(PROPERTY_RUNS):
        size = rng.randint(0, 8)
        available = {number: rng.random() < 0.5 for number in range(1, size + 1)}
        children = [
            child(number=number)
            if available[number]
            else child(number=number, state="CLOSED")
            for number in range(1, size + 1)
        ]
        limit = rng.randint(1, 6)

        batch = select_available(children, limit)

        numbers = [selected.number for selected in batch.selected]
        assert numbers == sorted(numbers)
        assert all(available[number] for number in numbers)
        assert all(not available[skipped.number] for skipped in batch.skipped)
        assert len(batch.selected) <= limit
        assert len(batch.selected) == min(limit, sum(available.values()))
        inspected = batch.skipped + [
            logic.SkippedChild(selected.number, selected.title, selected.url, "")
            for selected in batch.selected
        ]
        by_number = sorted(item.number for item in inspected)
        # The inspected set is always a native-order prefix, with no holes.
        assert by_number == list(range(1, len(by_number) + 1))
        if len(numbers) == limit:
            # The batch filled up: the scan stopped at the last selected child.
            assert max(by_number) == max(numbers)
        else:
            # Fewer than `limit` were available, so every child was inspected.
            assert by_number == list(range(1, size + 1))


# ── isInFlight ────────────────────────────────────────────────────────────


def test_in_flight_accepts_an_open_child_with_the_exact_in_progress_comment() -> None:
    assert is_in_flight(child(comment_bodies=["Status: in progress"])) is True


def test_in_flight_rejects_an_open_child_with_no_status_comment() -> None:
    assert is_in_flight(child()) is False


def test_in_flight_rejects_a_closed_child_even_with_the_comment() -> None:
    assert is_in_flight(child(state="CLOSED", comment_bodies=["Status: in progress"])) is False


def test_in_flight_rejects_a_prose_mention_of_the_status() -> None:
    assert is_in_flight(child(comment_bodies=["Status: in progress was recorded"])) is False


# ── canOverrideSelection ──────────────────────────────────────────────────


def test_override_allows_the_child_native_order_selection_chose() -> None:
    selected = child(number=2)
    assert can_override_selection(selected, selection_of(selected)) is True


def test_override_allows_any_explicit_child_when_selection_found_none() -> None:
    explicit = child(number=2, comment_bodies=["Status: in progress"])
    assert can_override_selection(explicit, selection_of(None)) is True


def test_override_allows_the_in_flight_child_after_start_removed_it() -> None:
    in_flight = child(number=2, comment_bodies=["Status: in progress"])
    assert can_override_selection(in_flight, selection_of(child(number=3))) is True


def test_override_rejects_a_later_untouched_child_when_an_earlier_one_is_available() -> None:
    assert can_override_selection(child(number=3), selection_of(child(number=2))) is False


def test_override_rejects_a_closed_child_that_is_not_in_flight() -> None:
    closed = child(number=2, state="CLOSED", comment_bodies=["Status: fixed"])
    assert can_override_selection(closed, selection_of(child(number=3))) is False


# ── priorityLabel ─────────────────────────────────────────────────────────


def test_priority_label_returns_the_single_priority_label() -> None:
    assert priority_label(["review-follow-up", "should-fix", "approve-fix"]) == "should-fix"


def test_priority_label_returns_none_without_a_priority_label() -> None:
    assert priority_label(["review-follow-up", "approve-fix"]) is None


def test_priority_label_returns_none_when_ambiguous() -> None:
    assert priority_label(["must-fix", "should-fix"]) is None


# ── closingBodyRepeatsStatus ──────────────────────────────────────────────


def test_detects_a_leading_status_line() -> None:
    assert closing_body_repeats_status("Status: fixed\n\nImplemented.") is True


def test_detects_a_leading_status_line_after_blank_lines() -> None:
    assert closing_body_repeats_status("\n\nStatus: fixed\n\nImplemented.") is True


def test_allows_a_body_that_does_not_begin_with_the_status_line() -> None:
    assert closing_body_repeats_status("\nImplemented on the PR branch.\n\nStatus: fixed") is False


# ── parseArgs ─────────────────────────────────────────────────────────────


def test_parses_a_full_fixed_invocation() -> None:
    assert parse_args(["fixed", "--pr", "174", "--body-file", "/tmp/body.md", "--dry-run"]) == ParsedArgs(
        command="fixed", pr="174", body_file="/tmp/body.md", dry_run=True
    )


def test_parses_issue_as_a_positive_integer() -> None:
    assert parse_args(["verify", "--pr", "174", "--issue", "176"]).issue == 176


def test_rejects_a_non_numeric_issue() -> None:
    with pytest.raises(UsageError, match="positive integer"):
        parse_args(["verify", "--pr", "174", "--issue", "abc"])


def test_parses_limit_as_a_positive_integer_and_distinguishes_it_from_absent() -> None:
    """The flag, not the value: `--limit 1` is set, and parsed as the batch width."""
    assert parse_args(["select", "--pr", "174"]).limit is None
    assert parse_args(["select", "--pr", "174", "--limit", "1"]).limit == 1
    assert parse_args(["select", "--pr", "174", "--limit", "3"]).limit == 3


@pytest.mark.parametrize("value", ["0", "-2", "abc"])
def test_a_bad_limit_names_the_limit_flag(value: str) -> None:
    with pytest.raises(UsageError, match="--limit must be a positive integer"):
        parse_args(["select", "--pr", "174", "--limit", value])


def test_rejects_a_flag_missing_its_value() -> None:
    with pytest.raises(UsageError, match="requires a value"):
        parse_args(["select", "--pr"])


def test_rejects_an_unknown_command() -> None:
    with pytest.raises(UsageError, match="Unknown command"):
        parse_args(["frobnicate"])


def test_rejects_an_unknown_flag() -> None:
    with pytest.raises(UsageError, match="Unknown flag"):
        parse_args(["select", "--pr", "174", "--yes"])


def test_treats_a_bare_invocation_as_help() -> None:
    assert parse_args([]).command == "help"
    assert parse_args(["--help"]).command == "help"


def test_parses_an_approve_invocation() -> None:
    assert parse_args(["approve", "--pr", "174", "--dry-run"]) == ParsedArgs(
        command="approve", pr="174", dry_run=True
    )


def test_parses_a_close_invocation() -> None:
    """P1.2's `close` round-trips through the same parser as `fixed` (signature pinned)."""
    expected = ParsedArgs(
        command="close", issue=176, pr="174", body_file="/run/artifacts/body.md"
    )
    assert parse_args(
        ["close", "--pr", "174", "--issue", "176", "--body-file", "/run/artifacts/body.md"]
    ) == expected
    assert parse_args(["close", "--pr", "174", "--issue", "176", "--dry-run"]).dry_run
    # `close` is a real command, so an unknown-command error names it.
    with pytest.raises(UsageError, match="close"):
        parse_args(["closes"])


def test_parses_an_unstart_invocation() -> None:
    """04-X5.2 (Z102): `unstart` parses like `close`, and `--all` is not a flag at all."""
    assert parse_args(["unstart", "--pr", "174", "--issue", "176"]) == ParsedArgs(
        command="unstart", pr="174", issue=176
    )
    assert parse_args(["unstart", "--pr", "174", "--issue", "176", "--dry-run"]).dry_run
    assert "unstart" in logic.COMMANDS
    # There is deliberately no `--all` form (Z102(3)): one invocation, one named child.
    with pytest.raises(UsageError, match='Unknown flag "--all"'):
        parse_args(["unstart", "--pr", "174", "--issue", "176", "--all"])


# ── closePlan ────────────────────────────────────────────────────────────


def test_close_plan_marks_an_open_approved_child_for_the_status_then_the_close() -> None:
    plan = close_plan(child())
    assert plan == ClosePlan(action=CLOSE_ACTION_CLOSE, status_comment=True)
    assert plan.refusal == ""
    assert plan.missing_labels == []


def test_close_plan_does_not_re_post_an_existing_exact_marker() -> None:
    plan = close_plan(child(comment_bodies=["Status: in progress", "Status: fixed"]))
    assert (plan.action, plan.status_comment, plan.refusal) == (CLOSE_ACTION_CLOSE, False, "")


def test_close_plan_treats_a_prose_mention_as_a_missing_marker() -> None:
    """Strict equality (docs/specs/03-gates-and-prompts.md §7.2): only the exact body counts."""
    plan = close_plan(child(comment_bodies=["Status: fixed was recorded"]))
    assert plan.status_comment is True


def test_close_plan_reports_a_completed_close_as_a_no_op() -> None:
    plan = close_plan(child(state="CLOSED", comment_bodies=["Status: fixed"]))
    assert plan == ClosePlan(action=CLOSE_ACTION_NOOP, status_comment=False)


def test_close_plan_refuses_a_child_missing_a_required_label() -> None:
    plan = close_plan(child(labels=["review-follow-up", "must-fix"]))
    assert plan.refusal == CLOSE_REFUSAL_MISSING_LABELS
    assert plan.missing_labels == ["approve-fix"]


def test_close_plan_refuses_to_reopen_a_closed_issue() -> None:
    plan = close_plan(child(state="CLOSED", comment_bodies=["Status: in progress"]))
    assert plan.refusal == CLOSE_REFUSAL_NOT_OPEN


def test_close_plan_checks_the_labels_before_the_state() -> None:
    """`fixed`'s long-standing order: a label problem is reported first."""
    plan = close_plan(child(state="CLOSED", labels=["must-fix"], comment_bodies=[]))
    assert plan.refusal == CLOSE_REFUSAL_MISSING_LABELS
    assert plan.missing_labels == ["review-follow-up", "approve-fix"]


#: Pinned seed and run count (AGENTS.md "Tests": pytest only, no ``hypothesis``).
CLOSE_PROPERTY_SEED = 2591
CLOSE_PROPERTY_RUNS = 64


def test_close_plan_is_a_total_pure_rule_property() -> None:
    """Seeded property run (seed/runs pinned above): the rule is total, pure, deterministic.

    Every combination of state, labels and marker must land in exactly one of the four
    outcomes; a close may only follow when the child is `OPEN` and carries both labels; the
    status comment is planned exactly when the exact marker is absent and only on the close
    path; and no input is mutated.
    """
    rng = random.Random(CLOSE_PROPERTY_SEED)
    labels = ["review-follow-up", "must-fix", "approve-fix", "decision-pending"]
    markers = ["Status: in progress", "Status: fixed", "Status: fixed (prose)"]

    for case in range(CLOSE_PROPERTY_RUNS):
        state = rng.choice(["OPEN", "CLOSED", "open"])
        chosen = rng.sample(labels, rng.randint(0, len(labels)))
        bodies = [marker for marker in markers if rng.random() < 0.5]
        target = child(state=state, labels=list(chosen), comment_bodies=list(bodies))
        before = (target.state, list(target.labels), list(target.comment_bodies))

        first = close_plan(target)
        second = close_plan(target)

        assert first == second, case
        assert (target.state, target.labels, target.comment_bodies) == before, case
        assert isinstance(first, ClosePlan), case
        outcomes = [
            first.action == CLOSE_ACTION_NOOP,
            first.refusal == CLOSE_REFUSAL_MISSING_LABELS,
            first.refusal == CLOSE_REFUSAL_NOT_OPEN,
            first.action == CLOSE_ACTION_CLOSE
            and first.refusal == ""
            and first.missing_labels == [],
        ]
        assert sum(outcomes) == 1, (case, first)
        marked_fixed = "Status: fixed" in bodies
        if first.action == CLOSE_ACTION_CLOSE and first.refusal == "":
            assert state.upper() == "OPEN", case
            assert "review-follow-up" in chosen and "approve-fix" in chosen, case
            assert first.status_comment is (not marked_fixed), case
        else:
            assert first.status_comment is False, case
        if first.refusal == CLOSE_REFUSAL_MISSING_LABELS:
            assert first.missing_labels, case
            # The no-op is checked first, so a label refusal never masks a completed close.
            assert not (state.upper() != "OPEN" and marked_fixed), case
        if first.action == CLOSE_ACTION_NOOP:
            assert state.upper() != "OPEN" and marked_fixed, case


# ── unstartPlan (04-X5.2, docs/specs/04-workflows.md §8.4, docs/specs/08-decisions.md §17 Z102) ──


def test_unstart_plan_deletes_only_the_exact_marker_comment_by_id() -> None:
    """Hand-calculated: one prose comment, one exact marker → exactly the marker's id."""
    plan = unstart_plan(
        [
            IssueComment(id=41, body="Looking at this now."),
            IssueComment(id=42, body="Status: in progress"),
            IssueComment(id=43, body="Status: fixed"),
        ]
    )

    assert plan.action == UNSTART_ACTION_DELETE
    assert plan.comment_ids == [42]
    assert plan.comments == [IssueComment(id=42, body="Status: in progress")]


def test_unstart_plan_clears_a_duplicated_marker_in_list_order() -> None:
    plan = unstart_plan(
        [
            IssueComment(id=7, body="Status: in progress"),
            IssueComment(id=8, body="Status: in progress"),
        ]
    )
    assert plan.action == UNSTART_ACTION_DELETE
    assert plan.comment_ids == [7, 8]


@pytest.mark.parametrize(
    "bodies",
    [
        [],
        ["still looking at it"],
        ["Status: in progress was recorded"],
        ["Status: in progress "],
        ["status: in progress"],
        ["Status: fixed"],
    ],
)
def test_unstart_plan_is_the_no_op_without_an_exact_marker(bodies: list[str]) -> None:
    """A marker-less child is the idempotent no-op, never an error (Z102(3), §7.2)."""
    plan = unstart_plan(
        [IssueComment(id=index + 1, body=body) for index, body in enumerate(bodies)]
    )
    assert plan == UnstartPlan()
    assert plan.action == UNSTART_ACTION_NOOP
    assert plan.comment_ids == []


def test_unstart_plan_agrees_with_the_availability_marker_rule() -> None:
    """The plan deletes exactly when an exact marker is what blocks availability.

    The spec examples are the child shapes: ``comment_bodies=["Status: in progress"]``
    clears one comment, ``[]`` and ``["still looking at it"]`` clear none. Both rules read
    the same frozen body through strict ``==``, so they cannot disagree.
    """
    for bodies in (
        ["Status: in progress"],
        [],
        ["still looking at it"],
        ["Status: in progress", "Status: in progress"],
    ):
        target = child(comment_bodies=list(bodies))
        plan = unstart_plan(
            [
                IssueComment(id=index + 1, body=body)
                for index, body in enumerate(bodies)
            ]
        )
        assert (plan.action == UNSTART_ACTION_DELETE) is status_flags(
            target.comment_bodies
        ).in_progress
        assert len(plan.comment_ids) == bodies.count("Status: in progress")


def test_unstart_plan_is_pure_and_deterministic() -> None:
    comments = [IssueComment(id=1, body="ok"), IssueComment(id=2, body="Status: in progress")]
    before = [(comment.id, comment.body) for comment in comments]

    first = unstart_plan(comments)
    second = unstart_plan(comments)

    assert first == second
    # The returned list is the plan's own: a caller cannot mutate the input through it.
    assert first.comments is not comments
    first.comments.clear()
    assert [(comment.id, comment.body) for comment in comments] == before


#: Pinned seed and run count (AGENTS.md "Tests": pytest only, no ``hypothesis``).
UNSTART_PROPERTY_SEED = 2604
UNSTART_PROPERTY_RUNS = 64


def test_unstart_plan_is_a_total_pure_rule_property() -> None:
    """Seeded property run (seed/runs pinned above): the rule is total, pure, exact.

    For any comment set the plan is exactly one of delete/no-op; it plans exactly the
    comments whose body is the frozen marker, in input order, keyed by their own id; it
    agrees with the availability marker rule; and neither the input nor the objects in it
    are mutated.
    """
    rng = random.Random(UNSTART_PROPERTY_SEED)
    bodies = [
        "Status: in progress",
        "Status: in progress ",
        "Status: in progress was recorded",
        "Status: fixed",
        "Decision: approve-fix",
        "still looking at it",
        "",
    ]

    for case in range(UNSTART_PROPERTY_RUNS):
        comments = [
            IssueComment(id=index + 1, body=rng.choice(bodies))
            for index in range(rng.randint(0, 6))
        ]
        before = [(comment.id, comment.body) for comment in comments]

        first = unstart_plan(comments)
        second = unstart_plan(comments)

        assert first == second, case
        assert [(comment.id, comment.body) for comment in comments] == before, case
        assert first.action in (UNSTART_ACTION_DELETE, UNSTART_ACTION_NOOP), case
        assert (first.action == UNSTART_ACTION_DELETE) is has_exact_comment(
            [comment.body for comment in comments], "Status: in progress"
        ), case
        assert first.comment_ids == [
            comment.id for comment in comments if comment.body == "Status: in progress"
        ], case
        assert all(
            comment.body == "Status: in progress" for comment in first.comments
        ), case
        if first.action == UNSTART_ACTION_NOOP:
            assert first.comments == [], case


# ── parse_comments ────────────────────────────────────────────────────────


def test_parse_comments_keeps_the_numeric_id_and_the_verbatim_body() -> None:
    assert parse_comments(
        [{"id": 17, "body": "Status: in progress"}, {"id": 18}]
    ) == [
        IssueComment(id=17, body="Status: in progress"),
        IssueComment(id=18, body=""),
    ]
    assert parse_comments([]) == []


@pytest.mark.parametrize("value", ["17", 17.0, None, True, [17]])
def test_parse_comments_refuses_a_record_without_a_numeric_id(value: object) -> None:
    """A comment the delete cannot key on fails closed instead of being skipped silently."""
    with pytest.raises(UsageError, match="no numeric `id`"):
        parse_comments([{"id": value, "body": "Status: in progress"}])


def test_parse_comments_refuses_a_non_object_record() -> None:
    with pytest.raises(UsageError, match="not a JSON object"):
        parse_comments(["Status: in progress"])


# ── approvalPlan ──────────────────────────────────────────────────────────


def test_approval_plan_adds_removes_and_comments() -> None:
    plan = approval_plan(
        child(labels=["review-follow-up", "must-fix", "decision-pending"], comment_bodies=[])
    )
    assert plan == ApprovalPlan(
        add_labels=["approve-fix"], remove_labels=["decision-pending"], add_decision_comment=True
    )


def test_approval_plan_is_inert_once_fully_approved() -> None:
    plan = approval_plan(
        child(
            labels=["review-follow-up", "must-fix", "approve-fix"],
            comment_bodies=["Decision: approve-fix"],
        )
    )
    assert plan == ApprovalPlan()


def test_approval_plan_does_not_re_add_an_existing_exact_decision_comment() -> None:
    plan = approval_plan(child(labels=["approve-fix"], comment_bodies=["Decision: approve-fix"]))
    assert plan.add_decision_comment is False


def test_approval_plan_treats_a_prose_mention_as_missing() -> None:
    plan = approval_plan(
        child(labels=["approve-fix"], comment_bodies=["Decision: approve-fix pending review"])
    )
    assert plan.add_decision_comment is True


# ── isApproved ────────────────────────────────────────────────────────────


def test_is_approved_requires_open_approve_fix_no_pending_and_the_exact_comment() -> None:
    assert (
        is_approved(child(labels=["approve-fix"], comment_bodies=["Decision: approve-fix"])) is True
    )
    assert is_approved(child(labels=["approve-fix", "decision-pending"])) is False
    assert is_approved(child(labels=["approve-fix"])) is False
    assert (
        is_approved(
            child(
                state="CLOSED",
                labels=["approve-fix"],
                comment_bodies=["Decision: approve-fix"],
            )
        )
        is False
    )


# ── cmd_select: the flag-keyed JSON shape (05-B1.1, docs/specs/04-workflows.md §8.4) ──────────
#
# The load-bearing contract is the *shape*: an explicit `--limit` (even `--limit 1`) makes
# `selected` an array, while an absent flag keeps today's single object. `start`, `fixed`
# and `fix`'s approval round read the object, so only the flag may switch the shape.


def _patch_select(monkeypatch, children: list[ChildIssue]) -> None:
    """Point ``select`` at an in-memory repository; nothing here reaches ``gh``."""
    context = review_followup.Context(
        repo="o/r",
        pr=gh.PrInfo(
            number=7,
            title="A PR",
            url="https://github.com/o/r/pull/7",
            state="OPEN",
            headRefName="03-E4.1",
            baseRefName="main",
        ),
        branch="03-E4.1",
        branch_matches=True,
    )
    monkeypatch.setattr(review_followup, "resolve_context", lambda _pr: context)
    monkeypatch.setattr(review_followup, "assert_processable", lambda *_a, **_k: None)
    monkeypatch.setattr(
        review_followup,
        "find_single_parent",
        lambda _repo, _url: gh.ParentIssue(
            number=100,
            title="Review follow-ups",
            url="https://github.com/o/r/issues/100",
            state="OPEN",
        ),
    )
    monkeypatch.setattr(
        review_followup, "load_children", lambda _repo, _parent: list(children)
    )


def _run_select(argv: list[str], capsys) -> tuple[int, dict]:
    code = review_followup.main(argv)
    return code, json.loads(capsys.readouterr().out)


def test_select_without_limit_keeps_the_single_object(monkeypatch, capsys) -> None:
    """Today's contract, unchanged: `start`, `fixed` and the approval round read it."""
    _patch_select(
        monkeypatch,
        [child(number=1, state="CLOSED"), child(number=2), child(number=3)],
    )

    code, payload = _run_select(["select", "--pr", "7"], capsys)

    assert code == 0
    assert isinstance(payload["selected"], dict)
    assert payload["selected"]["number"] == 2
    assert [skipped["number"] for skipped in payload["skipped"]] == [1]
    assert payload["childrenInspected"] == 2
    assert payload["totalChildren"] == 3


def test_select_with_limit_returns_an_array_and_scan_metadata(monkeypatch, capsys) -> None:
    """Hand-calculated: #1 closed, #2/#3 available, #4 closed, limit 2.

    The batch is #2/#3; `skipped` is only what was encountered up to #3, so #4 is neither
    selected nor reported, and `childrenInspected` is `len(skipped) + len(selected)` = 3.
    """
    _patch_select(
        monkeypatch,
        [
            child(number=1, state="CLOSED"),
            child(number=2),
            child(number=3),
            child(number=4, state="CLOSED"),
        ],
    )

    code, payload = _run_select(["select", "--pr", "7", "--limit", "2"], capsys)

    assert code == 0
    assert isinstance(payload["selected"], list)
    assert [selected["number"] for selected in payload["selected"]] == [2, 3]
    assert [skipped["number"] for skipped in payload["skipped"]] == [1]
    assert payload["childrenInspected"] == 3
    assert payload["totalChildren"] == 4


def test_select_with_limit_one_is_a_one_element_array(monkeypatch, capsys) -> None:
    """The shape keys on the flag, never on the value."""
    _patch_select(monkeypatch, [child(number=1), child(number=2)])

    code, payload = _run_select(["select", "--pr", "7", "--limit", "1"], capsys)

    assert code == 0
    assert isinstance(payload["selected"], list)
    assert [selected["number"] for selected in payload["selected"]] == [1]


def test_select_with_a_limit_beyond_availability_returns_all(monkeypatch, capsys) -> None:
    _patch_select(
        monkeypatch, [child(number=1), child(number=2, state="CLOSED"), child(number=3)]
    )

    code, payload = _run_select(["select", "--pr", "7", "--limit", "9"], capsys)

    assert code == 0
    assert [selected["number"] for selected in payload["selected"]] == [1, 3]
    assert payload["childrenInspected"] == 3


def test_select_with_limit_and_nothing_available_exits_three(monkeypatch, capsys) -> None:
    """An empty array, not `null`: the batch path always returns the array shape."""
    _patch_select(monkeypatch, [child(number=1, state="CLOSED")])

    code, payload = _run_select(["select", "--pr", "7", "--limit", "3"], capsys)

    assert code == 3
    assert payload["selected"] == []
    assert [skipped["reason"] for skipped in payload["skipped"]] == ["CLOSED"]


def test_select_without_limit_and_nothing_available_keeps_null(monkeypatch, capsys) -> None:
    _patch_select(monkeypatch, [child(number=1, state="CLOSED")])

    code, payload = _run_select(["select", "--pr", "7"], capsys)

    assert code == 3
    assert payload["selected"] is None
