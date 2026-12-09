"""``review_followup.py unstart``: the operator's recovery for a stranded child (04-X5.2).

A failed ``F2``/``F3`` fails the whole fix batch, so no ``closed_issues`` entry is recorded
and its children stay ``OPEN`` carrying the exact ``Status: in progress`` comment ``start``
posted — which is what keeps every later ``select`` from offering them, so a fresh
``aidw fix --pr <n>`` converges with nothing to fix (docs/specs/04-workflows.md §8.4). Z102
settles the recovery as an operator-run subcommand: one named child per invocation, resolved
by ``--issue`` alone, deleting only the exact-marker comment(s), keyed on the comment ``id``
``list_comments`` returned, with an idempotent no-op for a marker-less child and a
post-delete re-read that fails with exit 1 when the marker survives.

``test_logic.py`` owns the pure ``unstart_plan`` table and its property sweep; this module
owns the command. Everything here is in-memory: ``resolve_context``/``find_single_parent``/
``load_children`` and every ``gh`` read/write are replaced with fakes, so no test shells out
to ``gh`` or touches a repository.

Run with: uv run pytest prompts/scripts/review-followup/tests
"""

from __future__ import annotations

import json

import pytest

import gh
import logic
import review_followup
from logic import ChildIssue
from proc import UsageError

MARKER = "Status: in progress"


def issue(**overrides: object) -> ChildIssue:
    """A child issue, by default the in-flight child ``start`` left behind."""
    values: dict[str, object] = {
        "number": 101,
        "title": "Fix the loop",
        "url": "https://github.com/o/r/issues/101",
        "state": "OPEN",
        "labels": ["review-follow-up", "must-fix", "approve-fix"],
        "comment_bodies": [MARKER],
    }
    values.update(overrides)
    return ChildIssue(**values)  # type: ignore[arg-type]


class FakeGithub:
    """In-memory GitHub state: one PR, one parent, one child, its comments, recorded writes.

    The comment records are the ``list_comments`` shape and are the single source of the
    child's bodies on every re-read, so a delete that did not survive (``survive=False``, the
    failure a real ``gh`` exit 0 cannot rule out) is visible to the command's verification.
    """

    def __init__(
        self,
        child: ChildIssue,
        comments: list[dict] | None = None,
        *,
        survive: bool = True,
    ) -> None:
        self.child = child
        # Ids start above any issue number so a delete keyed on the issue number instead of
        # the comment id would be plainly wrong, never accidentally right.
        self.comments = (
            list(comments)
            if comments is not None
            else [
                {"id": 501 + index, "body": body}
                for index, body in enumerate(child.comment_bodies)
            ]
        )
        self.survive = survive
        self.deleted: list[int] = []

    def get_issue(self, _repo: str, number: int) -> ChildIssue:
        assert number == self.child.number
        return ChildIssue(
            number=self.child.number,
            title=self.child.title,
            url=self.child.url,
            state=self.child.state,
            labels=self.child.labels,
            comment_bodies=[str(record["body"]) for record in self.comments],
        )

    def list_comments(self, _repo: str, number: int) -> list[dict]:
        assert number == self.child.number
        return [dict(record) for record in self.comments]

    def delete_comment(self, _repo: str, comment_id: int) -> None:
        self.deleted.append(comment_id)
        if not self.survive:
            return
        self.comments = [
            record for record in self.comments if int(record["id"]) != comment_id
        ]


def patch_github(monkeypatch, fake: FakeGithub) -> None:
    """Point the command at the fake repository; nothing else may reach ``gh``."""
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
        review_followup, "load_children", lambda _repo, _parent: [fake.child]
    )
    monkeypatch.setattr(review_followup, "get_issue", fake.get_issue)
    monkeypatch.setattr(review_followup, "list_comments", fake.list_comments)
    monkeypatch.setattr(review_followup, "delete_comment", fake.delete_comment)


def run(argv: list[str], capsys) -> tuple[int, dict]:
    code = review_followup.main(argv)
    payload = json.loads(capsys.readouterr().out)
    return code, payload


# ── the happy path ────────────────────────────────────────────────────────


def test_unstart_deletes_the_exact_comment_and_names_the_child_and_the_comment(
    monkeypatch, capsys
) -> None:
    """One call: delete exactly the marker's id, print the child and the comment cleared."""
    fake = FakeGithub(
        issue(),
        comments=[
            {"id": 501, "body": "Looking at this now."},
            {"id": 502, "body": MARKER},
            {"id": 503, "body": "Status: fixed"},
        ],
    )
    patch_github(monkeypatch, fake)

    code, payload = run(["unstart", "--pr", "7", "--issue", "101"], capsys)

    assert code == 0
    assert fake.deleted == [502]
    assert payload["action"] == "unstarted"
    assert payload["clearedComments"] == [{"id": 502, "body": MARKER}]
    # The child is named by number, title and url; the untouched comments survive.
    assert payload["issue"]["number"] == 101
    assert payload["issue"]["title"] == "Fix the loop"
    assert payload["issue"]["url"] == "https://github.com/o/r/issues/101"
    assert payload["issue"]["status"]["inProgress"] is False
    assert [record["id"] for record in fake.comments] == [501, 503]


def test_unstart_clears_every_duplicated_marker_on_that_one_child(
    monkeypatch, capsys
) -> None:
    fake = FakeGithub(
        issue(),
        comments=[{"id": 510, "body": MARKER}, {"id": 511, "body": MARKER}],
    )
    patch_github(monkeypatch, fake)

    code, payload = run(["unstart", "--pr", "7", "--issue", "101"], capsys)

    assert code == 0
    assert fake.deleted == [510, 511]
    assert payload["clearedComments"] == [
        {"id": 510, "body": MARKER},
        {"id": 511, "body": MARKER},
    ]


def test_the_run_after_unstart_makes_the_child_available_again(
    monkeypatch, capsys
) -> None:
    """The whole point: ``select`` offers the child again once the exact marker is gone.

    Before the delete the child is in flight, so native-order selection reports
    ``STATUS_IN_PROGRESS`` and returns nothing; after it, the same rule selects the child.
    """
    fake = FakeGithub(issue())
    patch_github(monkeypatch, fake)

    before = logic.select_first_available([fake.get_issue("o/r", 101)])
    assert before.selected is None
    assert [skipped.reason for skipped in before.skipped] == ["STATUS_IN_PROGRESS"]

    assert run(["unstart", "--pr", "7", "--issue", "101"], capsys)[0] == 0

    after = logic.select_first_available([fake.get_issue("o/r", 101)])
    assert after.selected is not None
    assert after.selected.number == 101


# ── idempotency: a no-op that says so ─────────────────────────────────────


def test_a_re_run_is_the_idempotent_no_op(monkeypatch, capsys) -> None:
    """A blind re-run must report the no-op and exit 0 — an error would be a refusal."""
    fake = FakeGithub(issue())
    patch_github(monkeypatch, fake)

    assert run(["unstart", "--pr", "7", "--issue", "101"], capsys)[0] == 0
    assert fake.deleted == [501]

    code, payload = run(["unstart", "--pr", "7", "--issue", "101"], capsys)

    assert code == 0
    assert payload["action"] == "none"
    assert payload["reason"] == "NO_STATUS_IN_PROGRESS"
    assert payload["clearedComments"] == []
    assert payload["issue"]["number"] == 101
    assert fake.deleted == [501]


def test_a_marker_less_child_is_a_no_op_that_says_so(monkeypatch, capsys) -> None:
    fake = FakeGithub(
        issue(comment_bodies=["still looking at it"]),
        comments=[{"id": 601, "body": "still looking at it"}],
    )
    patch_github(monkeypatch, fake)

    code, payload = run(["unstart", "--pr", "7", "--issue", "101"], capsys)

    assert code == 0
    assert payload["action"] == "none"
    assert payload["reason"] == "NO_STATUS_IN_PROGRESS"
    assert fake.deleted == []


@pytest.mark.parametrize(
    "body",
    ["Status: in progress was recorded", "Status: in progress ", "status: in progress"],
)
def test_a_prose_mention_is_never_deleted(monkeypatch, capsys, body: str) -> None:
    """Strict equality (docs/specs/03-gates-and-prompts.md §7.2): a mention is not the marker."""
    fake = FakeGithub(issue(), comments=[{"id": 701, "body": body}])
    patch_github(monkeypatch, fake)

    code, payload = run(["unstart", "--pr", "7", "--issue", "101"], capsys)

    assert code == 0
    assert payload["action"] == "none"
    assert fake.deleted == []


# ── the guards ────────────────────────────────────────────────────────────


def test_a_missing_issue_is_a_usage_error(monkeypatch, capsys) -> None:
    """`unstart` never re-derives a selection: one invocation, one named child."""
    fake = FakeGithub(issue())
    patch_github(monkeypatch, fake)

    code = review_followup.cli(["unstart", "--pr", "7"])

    assert code == 2
    assert "Missing --issue" in capsys.readouterr().err
    assert fake.deleted == []


def test_a_missing_pr_is_a_usage_error(monkeypatch, capsys) -> None:
    fake = FakeGithub(issue())
    patch_github(monkeypatch, fake)

    code = review_followup.cli(["unstart", "--issue", "101"])

    assert code == 2
    assert "Missing --pr" in capsys.readouterr().err
    assert fake.deleted == []


def test_all_is_refused_as_an_unknown_flag(monkeypatch, capsys) -> None:
    """There is no ``--all`` form (Z102(3)): the blast radius is one named child."""
    fake = FakeGithub(issue())
    patch_github(monkeypatch, fake)

    code = review_followup.cli(["unstart", "--pr", "7", "--issue", "101", "--all"])

    assert code == 2
    assert 'Unknown flag "--all"' in capsys.readouterr().err
    assert fake.deleted == []


def test_an_issue_that_is_not_a_child_is_refused(monkeypatch, capsys) -> None:
    fake = FakeGithub(issue())
    patch_github(monkeypatch, fake)

    code = review_followup.cli(["unstart", "--pr", "7", "--issue", "999"])

    assert code == 2
    assert "not a native child" in capsys.readouterr().err
    assert fake.deleted == []


def test_unstart_resolves_by_issue_alone_not_by_first_available(
    monkeypatch, capsys
) -> None:
    """The stranded child is in flight, not first-available: selection would skip it.

    Selecting would pick #102 here, so any reuse of ``start``'s selection step would clear
    the wrong child — or demand an override. Resolving by ``--issue`` alone is what makes
    the recovery possible at all (Z102(3)); ``close`` establishes the same shape.
    """
    stranded = issue()
    fake = FakeGithub(stranded)
    patch_github(monkeypatch, fake)
    monkeypatch.setattr(
        review_followup,
        "load_children",
        lambda _repo, _parent: [
            stranded,
            issue(number=102, title="The next one", comment_bodies=[]),
        ],
    )

    code, payload = run(["unstart", "--pr", "7", "--issue", "101"], capsys)

    assert code == 0
    assert payload["issue"]["number"] == 101
    assert fake.deleted == [501]


# ── the plan, reported without writing ────────────────────────────────────


def test_dry_run_reports_the_plan_without_any_delete(monkeypatch, capsys) -> None:
    """``parse_args`` accepts ``--dry-run`` for every command; it must not delete."""
    fake = FakeGithub(issue())
    patch_github(monkeypatch, fake)

    code, payload = run(["unstart", "--pr", "7", "--issue", "101", "--dry-run"], capsys)

    assert code == 0
    assert payload["action"] == "dry-run"
    assert payload["wouldDelete"] == [{"id": 501, "body": MARKER}]
    assert payload["issue"]["number"] == 101
    assert fake.deleted == []
    assert [record["id"] for record in fake.comments] == [501]


# ── the delete helper's own contract ─────────────────────────────────────


def test_delete_comment_calls_the_rest_endpoint_shell_free(monkeypatch) -> None:
    """Requirement 2: the one comment delete is the REST endpoint, keyed on the comment id.

    ``gh issue comment`` has no ``--delete`` and ``gh pr comment`` has none either, so the
    endpoint the README's manual fallback names is the only route. It goes through
    ``proc.run`` as an argument array, never a shell.
    """
    calls: list[tuple[str, list[str]]] = []

    def fake_run(file: str, args: list[str], input: str | None = None) -> str:
        calls.append((file, args))
        return ""

    monkeypatch.setattr(gh, "run", fake_run)

    gh.delete_comment("o/r", 42)

    assert calls == [
        ("gh", ["api", "--method", "DELETE", "repos/o/r/issues/comments/42"])
    ]
    # The id, not the issue number: the endpoint's last path segment is the comment id.
    assert calls[0][1][-1] != "repos/o/r/issues/101"


# ── the post-delete verification ──────────────────────────────────────────


def test_a_delete_that_did_not_survive_the_re_read_exits_one(
    monkeypatch, capsys
) -> None:
    """An exit-0 ``gh`` call is not evidence: the re-read decides (docs/specs/05-run-state.md §10)."""
    fake = FakeGithub(issue(), survive=False)
    patch_github(monkeypatch, fake)

    code = review_followup.cli(["unstart", "--pr", "7", "--issue", "101"])

    assert code == 1
    err = capsys.readouterr().err
    assert "survived the delete" in err
    assert "#101" in err
    assert fake.deleted == [501]


# ── the help contract ─────────────────────────────────────────────────────


def test_help_lists_the_unstart_command(capsys) -> None:
    assert review_followup.main(["help"]) == 0
    out = capsys.readouterr().out
    assert "review_followup.py unstart" in out
    assert "--all" in out
    # And an unknown command's error names it, because it is a real command.
    with pytest.raises(UsageError, match="unstart"):
        logic.parse_args(["unstartt"])
