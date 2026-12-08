"""Fix workflow: the post-loop commit, push and issue close.

The commit decision's dry/clean/noop cases, the push verification, a failed or
skipped close, and the close's ordering and messages.

Split out of ``tests/test_fix_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aidw.state import (
    FAILED,
    SKIP_REASON_KEY,
    SKIPPED,
    SUCCEEDED,
)
from aidw.workflows import fix as fix_workflow

from fix_workflow_harness import (
    PR_HEAD_SHA,
    _FakeStages,
    _closing_bodies,
    _commit_records,
    _committed_paths,
    _converging_select,
    _fix_layout,
    _git_run,
    _head,
    _patch,
    _roadmap_text,
    _roots,
    _runs_root,
    _select_none,
    _select_ok,
    _select_seq,
    _state_of,
    _tick_records,
    _write_roadmap,
)


def test_a_converged_run_with_an_unresolvable_roadmap_target_still_publishes_fixes(
    tmp_path: Path, monkeypatch
) -> None:
    """D2: convergence, not a green roadmap tick, triggers F5.

    An ambiguous branch-to-task mapping with a real closed issue leaves I7 skipped, but the
    fixer still produced owned work. F5 must commit and verify that work rather than being
    withheld with the tick.
    """
    control, worktree = _fix_layout(tmp_path, branch="03-H3-3")
    _write_roadmap(worktree)
    _patch(monkeypatch, branch="03-H3-3", select_impl=_converging_select())
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 0

    state = _state_of(control)
    tick = _tick_records(state)[0]
    commit = _commit_records(state)[0]
    assert tick.status == SKIPPED
    assert "exactly one" in tick.artifacts[SKIP_REASON_KEY]
    assert commit.status == SUCCEEDED
    assert [record.name for record in state.stages][-2:] == [
        "update-roadmap",
        "commit-and-push",
    ]
    assert stages.names[-1] == "commit-and-push"
    assert "update-roadmap" not in stages.names
    assert state.pr[PR_HEAD_SHA] == _head(worktree)
    assert "fix-edits/iter1-fix-next-review-followup.txt" in _committed_paths(worktree)
    assert _git_run(worktree, "status", "--porcelain").stdout.strip() == ""


def test_a_converged_run_with_an_unmet_recorded_done_when_still_publishes_fixes(
    tmp_path: Path, monkeypatch
) -> None:
    """D2/Z7: a withheld completion claim does not withhold the converged fix commit."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    roadmap_file = _write_roadmap(worktree)
    results = worktree / "docs/implementation-results/03-H3.3/build-results.md"
    results.parent.mkdir(parents=True, exist_ok=True)
    results.write_text(
        "## Summary\\n\\nDone when: the task is not yet met.\\n", encoding="utf-8"
    )
    _git_run(
        worktree,
        "add",
        str(roadmap_file.relative_to(worktree)),
        str(results.relative_to(worktree)),
    )
    _git_run(worktree, "commit", "-qm", "record an unmet done-when")
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 0

    state = _state_of(control)
    tick = _tick_records(state)[0]
    commit = _commit_records(state)[0]
    assert tick.status == SKIPPED
    assert "recorded build results" in tick.artifacts[SKIP_REASON_KEY]
    assert commit.status == SUCCEEDED
    assert state.pr[PR_HEAD_SHA] == _head(worktree)
    assert "fix-edits/iter1-fix-next-review-followup.txt" in _committed_paths(worktree)
    assert _git_run(worktree, "status", "--porcelain").stdout.strip() == ""


def test_a_converged_run_commits_and_pushes_the_change_set(
    tmp_path: Path, monkeypatch
) -> None:
    """D3 case 1: dirty tree + one closed issue → one commit, one push, ``head_sha``.

    The commit must carry the **accumulated** change set — the fixer's edit *and* the
    roadmap tick ``I7`` flipped — and the recorded ``head_sha`` must be the *remote* head the
    push produced (D6), not merely ``HEAD``. The run then ends clean, at exit 0.
    """
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    roadmap_file = _write_roadmap(worktree)
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)
    before_head = _head(worktree)

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 0

    assert stages.names.count("commit-and-push") == 1
    assert stages.names[-2:] == ["update-roadmap", "commit-and-push"]
    # The agent's part: one real commit on the PR-head branch, carrying both edits.
    new_head = _head(worktree)
    assert new_head != before_head
    committed = _committed_paths(worktree)
    assert roadmap_file.relative_to(worktree).as_posix() in committed
    assert "fix-edits/iter1-fix-next-review-followup.txt" in committed
    # The pushed proof: HEAD equals the remote-tracking ref, and that is what is recorded.
    assert _git_run(worktree, "rev-parse", "origin/03-H3.3").stdout.strip() == new_head
    state = _state_of(control)
    assert state.pr[PR_HEAD_SHA] == new_head
    assert fix_workflow.PR_COMMIT_SKIP_REASON not in state.pr
    assert _git_run(worktree, "status", "--porcelain").stdout.strip() == ""
    records = _commit_records(state)
    assert len(records) == 1
    assert records[0].status == SUCCEEDED


def test_a_dirty_tree_with_nothing_closed_is_a_recorded_skip(
    tmp_path: Path, monkeypatch
) -> None:
    """D3 case 2: unowned dirt is not this run's to publish — skip, exit 0, no commit.

    The operator's own file stays uncommitted and ``HEAD`` does not move: the run records
    *why* it published nothing instead of sweeping somebody else's work into a commit.
    """
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    operator_file = worktree / "operator-notes.txt"
    operator_file.write_text("mine\n", encoding="utf-8")
    _patch(monkeypatch, branch="03-H3.3", select_impl=_select_seq([_select_none()]))
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)
    before_head = _head(worktree)

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 0

    assert "commit-and-push" not in stages.names
    assert _head(worktree) == before_head
    assert operator_file.read_text(encoding="utf-8") == "mine\n"
    assert "?? operator-notes.txt" in _git_run(
        worktree, "status", "--porcelain"
    ).stdout
    state = _state_of(control)
    reason = state.pr[fix_workflow.PR_COMMIT_SKIP_REASON]
    assert "this run closed no issue" in reason
    assert "not this run's" in reason
    assert PR_HEAD_SHA not in state.pr
    record = _commit_records(state)[0]
    assert record.status == SKIPPED
    assert record.error is None
    assert record.artifacts[SKIP_REASON_KEY] == reason


def test_a_clean_tree_with_nothing_closed_is_a_successful_noop(
    tmp_path: Path, monkeypatch
) -> None:
    """D3 case 3: the roadmap's successful no-op — no commit object, no push, exit 0."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _patch(monkeypatch, branch="03-H3.3", select_impl=_select_seq([_select_none()]))
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)
    before_head = _head(worktree)
    before_count = _git_run(worktree, "rev-list", "--count", "HEAD").stdout.strip()

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 0

    assert "commit-and-push" not in stages.names
    assert _head(worktree) == before_head
    assert (
        _git_run(worktree, "rev-list", "--count", "HEAD").stdout.strip() == before_count
    )
    state = _state_of(control)
    assert "nothing to commit" in state.pr[fix_workflow.PR_COMMIT_SKIP_REASON]
    assert PR_HEAD_SHA not in state.pr
    assert _commit_records(state)[0].status == SKIPPED


def test_closed_issues_with_a_clean_tree_fail_closed(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """D3 case 4: issues closed and nothing to push is the untruthful state — exit 1.

    An already-ticked (and committed) roadmap plus a fake whose ``F1`` writes nothing models
    it exactly: the run closed a follow-up issue, so recording "fixed" with no commit to push
    must be loud, and the message names the PR and the branch (req 5(d)).
    """
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    roadmap_file = _write_roadmap(worktree, _roadmap_text(done=True))
    _git_run(worktree, "add", str(roadmap_file.relative_to(worktree)))
    _git_run(worktree, "commit", "-qm", "roadmap baseline")
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages()
    stages._apply_fix_edit = lambda _spec, _root: None
    monkeypatch.setattr(fix_workflow, "run_stage", stages)
    before_head = _head(worktree)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 1
    assert "commit-and-push" not in stages.names
    assert _head(worktree) == before_head
    err = capsys.readouterr().err
    assert "#7" in err and "03-H3.3" in err
    assert "nothing to push" in err
    state = _state_of(control)
    assert PR_HEAD_SHA not in state.pr
    assert state.status == FAILED


def test_a_push_that_did_not_land_fails_the_run(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """D6: the agent reports success but ``origin/<branch>`` never moved — exit 1.

    Trusting the stage's exit code is the exact O1 failure this comparison exists to close.
    The remote-tracking ref starts at the pre-run commit, so the pair is unequal.
    """
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _write_roadmap(worktree)
    _git_run(worktree, "update-ref", "refs/remotes/origin/03-H3.3", "HEAD")
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages(push=False)
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 1
    assert "commit-and-push" in stages.names
    err = capsys.readouterr().err
    assert "#7" in err and "03-H3.3" in err
    assert "the push did not land" in err
    state = _state_of(control)
    assert PR_HEAD_SHA not in state.pr
    assert state.status == FAILED


def test_a_stage_that_discards_the_change_set_fails_the_run(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """PR #158 review finding: a clean tree at the *old* HEAD is not proof of a push.

    A stage that discards the change set instead of committing it (a stash/clean failure
    mode) satisfies the recorded success, ``HEAD == origin/<branch>`` **and** the clean-tree
    check — all on the pre-existing SHAs. Only the HEAD-movement proof separates "the change
    set landed" from "the change set was thrown away", so the run must fail naming the PR
    and branch with ``head_sha`` absent, instead of reporting a push that carried nothing.
    """
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _write_roadmap(worktree)
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages(discard=True)
    monkeypatch.setattr(fix_workflow, "run_stage", stages)
    before_head = _head(worktree)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 1
    assert stages.names.count("commit-and-push") == 1
    # The three weaker proofs hold, which is exactly why this one is needed.
    assert _head(worktree) == before_head
    assert _git_run(worktree, "rev-parse", "origin/03-H3.3").stdout.strip() == before_head
    assert _git_run(worktree, "status", "--porcelain").stdout.strip() == ""
    err = capsys.readouterr().err
    assert "#7" in err and "03-H3.3" in err
    assert "HEAD did not move" in err
    state = _state_of(control)
    assert PR_HEAD_SHA not in state.pr
    assert state.status == FAILED
    assert _commit_records(state)[0].status == SUCCEEDED


def test_an_unresolvable_pushed_ref_fails_closed(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """D6: an unresolvable remote ref is not evidence of a push."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _write_roadmap(worktree)
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)
    real_rev_parse = fix_workflow.git.rev_parse

    def hide_remote_ref(repo: Path, revision: str) -> str | None:
        if revision == "origin/03-H3.3":
            return None
        return real_rev_parse(repo, revision)

    monkeypatch.setattr(fix_workflow.git, "rev_parse", hide_remote_ref)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 1
    err = capsys.readouterr().err
    assert "#7" in err and "03-H3.3" in err
    assert "the push did not land" in err
    assert "unresolvable" in err
    assert PR_HEAD_SHA not in _state_of(control).pr


def test_a_failed_commit_stage_fails_the_run(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 5(a): a non-``SUCCEEDED`` record on the commit case fails, naming PR + branch."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _write_roadmap(worktree)
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages(failing=("commit-and-push",))
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 1
    captured = capsys.readouterr()
    err = captured.err
    assert "#7" in err and "03-H3.3" in err
    assert "`failed`" in err
    # 10-OB1.2 (docs/specs/run-observability.md §3.3, Z88(c)): a failed stage, so §3.2's
    # `stage-error` rank names the terminal state.
    assert captured.out.splitlines()[-1] == "status: failed (stage-error)"
    assert sum(line.startswith("status: ") for line in captured.out.splitlines()) == 1
    state = _state_of(control)
    assert PR_HEAD_SHA not in state.pr
    assert _commit_records(state)[0].status == FAILED


def test_a_tree_left_dirty_after_the_stage_fails_the_run(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 5(c): a push that landed but left part of the change set behind is a failure."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _write_roadmap(worktree)
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages(leave_dirty=True)
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 1
    err = capsys.readouterr().err
    assert "#7" in err and "03-H3.3" in err
    assert "still dirty" in err
    assert PR_HEAD_SHA not in _state_of(control).pr


def test_a_pr_head_that_is_the_base_branch_is_refused_before_any_push(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """D5: a misresolved ref must never commit or push the base branch.

    The preflight resolves the head through ``gh`` (decision K1); when that value *is* the
    base branch the run refuses before the stage, so no commit is created and no push is
    attempted — pushing ``main`` is not recoverable in a shared repository.
    """
    control, _worktree = _fix_layout(tmp_path)
    _patch(monkeypatch, branch="main", select_impl=_converging_select())
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)
    before_head = _head(control)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 1
    assert "commit-and-push" not in stages.names
    assert _head(control) == before_head
    assert _git_run(control, "status", "--porcelain").stdout.strip() != ""
    err = capsys.readouterr().err
    assert "#7" in err and "`main`" in err
    assert "refusing to commit or push" in err
    assert PR_HEAD_SHA not in _state_of(control).pr


def test_a_stopped_loop_records_the_commit_skip_with_the_same_reason(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """D4: one ``stop()`` call site records both post-loop skips, with the same reason."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _write_roadmap(worktree)
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)
    before_head = _head(worktree)

    code = fix_workflow.run(
        pr=7,
        **_roots(control),
        approve_all=True,
        deny_gates=[fix_workflow.GATE_FIX_PR],
    )

    assert code == 3
    # docs/specs/run-observability.md §3.3 (Z88(c)): the denied `--deny-gates` decision is
    # a person's refusal (§3.2's residual `human-denied`), not the review loop's own.
    captured = capsys.readouterr()
    assert captured.out.splitlines()[-1] == "status: blocked (human-denied)"
    assert sum(line.startswith("status: ") for line in captured.out.splitlines()) == 1
    assert "commit-and-push" not in stages.names
    assert _head(worktree) == before_head
    state = _state_of(control)
    tick_reason = state.pr[fix_workflow.PR_ROADMAP_TICK_SKIP_REASON]
    commit_reason = state.pr[fix_workflow.PR_COMMIT_SKIP_REASON]
    assert commit_reason == tick_reason
    assert fix_workflow.GATE_FIX_PR in commit_reason
    record = _commit_records(state)[0]
    assert record.status == SKIPPED
    assert record.artifacts[SKIP_REASON_KEY] == tick_reason
    # Nothing was published, so the boolean that is `head_sha`'s presence stays absent.
    assert PR_HEAD_SHA not in state.pr


def test_a_failed_tick_leaves_no_commit_record(tmp_path: Path, monkeypatch) -> None:
    """D4's other half: a failed ``I7`` keeps exit 1 and records no ``F5`` at all.

    Committing a half-applied tick is worse than leaving the tree for a human, so the failed
    postcondition short-circuits before the commit stage — neither run nor recorded — rather
    than pretending the run may publish.
    """
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _write_roadmap(worktree)
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages()
    # A recorder that exits 0 but leaves the roadmap untouched fails the tick postcondition.
    stages._apply_tick = lambda _spec: None
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 1
    assert "commit-and-push" not in stages.names
    state = _state_of(control)
    assert _commit_records(state) == []
    assert PR_HEAD_SHA not in state.pr
    assert fix_workflow.PR_COMMIT_SKIP_REASON not in state.pr
    assert _tick_records(state)[0].status == FAILED


def test_a_converged_run_closes_the_recorded_issue_after_the_push(
    tmp_path: Path, monkeypatch
) -> None:
    """The happy path: fix, push, **then** the exact marker and the close (P1.2 req 1-4).

    Three facts are asserted together, because any one alone would pass a broken ordering:
    the issue was still ``OPEN`` at the moment ``F5`` pushed; the close call came after that
    push; and the path it passed back is the absolute body path ``F1`` was given. The run
    ends at exit 0 with ``head_sha`` recorded and the issue closed.
    """
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _write_roadmap(worktree)
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages(issues={101: "OPEN"})
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 0

    # The issue was open when the push landed, and closed only after it.
    assert ("push", {101: "OPEN"}) in stages.events
    push_at = stages.events.index(("push", {101: "OPEN"}))
    close_at = stages.events.index(("close", 101))
    assert close_at > push_at
    assert stages.issues == {101: "CLOSED"}

    # One close, one issue, one script call — never a batch, never an agent stage.
    assert [call["command"] for call in stages.closes] == ["close"]
    assert [call["issue"] for call in stages.closes] == [101]
    assert "close" not in stages.names
    assert [call["repo_root"] for call in stages.closes] == [worktree]

    # The body path is absolute, lives in the run directory, and is exactly the value F1
    # rendered and the run recorded.
    recorded = stages.closes[0]["body_file"]
    body = Path(recorded)
    assert body.is_absolute()
    assert body == _closing_bodies(control)[0]
    # 05-B1.1: F1 renders the iteration's **directory**, and the entry points at this issue's
    # file inside it — one body per child, so the close names the issue it closes.
    f1 = next(spec for spec in stages.specs if spec.name.startswith("iter1-fix"))
    # The batch width is the third positional variable (05-B1.1): the run's resolved
    # `--fix-batch` (the default here), so the agent's own `select --limit` cannot widen it.
    assert f1.variables == ["7", str(body.parent), str(fix_workflow.DEFAULT_FIX_BATCH)]
    assert body.name == "closing-body-101.md"
    state = _state_of(control)
    assert state.pr["closed_issues"][0]["number"] == 101
    assert state.pr["closed_issues"][0]["closing_body"] == recorded
    payload = json.loads(
        (
            _runs_root(control) / state.run_id / "artifacts" / "fix.json"
        ).read_text(encoding="utf-8")
    )
    assert payload["closed_issues"][0]["closing_body"] == recorded
    assert state.pr[PR_HEAD_SHA] == _head(worktree)
    assert state.status == SUCCEEDED


@pytest.mark.parametrize(
    "failure",
    [
        {"commit": False},
        {"push": False},
        {"leave_dirty": True},
        {"discard": True},
    ],
    ids=["no-commit", "no-push", "dirty-after", "discarded-change-set"],
)
def test_a_pending_close_with_no_verified_push_fails_closed(
    tmp_path: Path, monkeypatch, capsys, failure: dict
) -> None:
    """Req 5: a recorded fix with a failed push closes nothing, exits 1, stays open.

    Each mode is one of ``F5``'s own failure proofs; the deferred close must not run for
    any of them, because closing here is exactly the "reported fixed" state P1.2 removes.
    """
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _write_roadmap(worktree)
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages(issues={101: "OPEN"}, **failure)
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 1
    assert stages.closes == []
    assert stages.issues == {101: "OPEN"}
    assert PR_HEAD_SHA not in _state_of(control).pr
    assert _state_of(control).status == FAILED
    err = capsys.readouterr().err
    assert "#7" in err and "03-H3.3" in err


def test_a_close_stage_that_is_skipped_never_closes_a_pending_issue(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 5: "the commit stage is absent/skipped" — a skipped commit also closes nothing.

    D3's table cannot produce this combination today (clean + ≥ 1 closed fails instead), so
    the guard is forced here: the point is that the close is gated on a *verified* push, not
    on the table being well formed.
    """
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _write_roadmap(worktree)
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages(issues={101: "OPEN"})
    monkeypatch.setattr(fix_workflow, "run_stage", stages)
    monkeypatch.setattr(
        fix_workflow,
        "commit_decision",
        lambda **_kwargs: fix_workflow.CommitDecision(
            fix_workflow.COMMIT_ACTION_SKIP, "forced skip for this test"
        ),
    )

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 1
    assert stages.closes == []
    assert stages.issues == {101: "OPEN"}
    err = capsys.readouterr().err
    assert "#7" in err and "03-H3.3" in err and "#101" in err
    assert "no commit-and-push verified a push" in err
    state = _state_of(control)
    assert PR_HEAD_SHA not in state.pr
    assert state.status == FAILED


def test_a_non_zero_close_exit_fails_the_run_naming_the_issue(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 3: the close's own failure fails the run, after the push has already landed."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _write_roadmap(worktree)
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages(issues={101: "OPEN"}, close_exit_code=1)
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 1
    assert len(stages.closes) == 1
    # The push did land, so its proof stays recorded — only the close failed.
    assert _state_of(control).pr[PR_HEAD_SHA] == _head(worktree)
    assert stages.issues == {101: "OPEN"}
    err = capsys.readouterr().err
    assert "#7" in err and "03-H3.3" in err and "#101" in err
    assert "close" in err and "exited 1" in err
    assert _state_of(control).status == FAILED


def test_a_missing_closing_body_fails_the_close_and_so_the_run(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 4: the body is the fixer's, so an unwritten one fails before any close action."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _write_roadmap(worktree)
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages(issues={101: "OPEN"}, write_closing_body=False)
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 1
    assert _closing_bodies(control) == []
    assert stages.issues == {101: "OPEN"}
    err = capsys.readouterr().err
    assert "#101" in err and "--body-file not usable" in err


def test_an_empty_run_attempts_no_close(tmp_path: Path, monkeypatch) -> None:
    """Req 5: `select` found nothing, so there is no close to run — exit 0, no call."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _patch(monkeypatch, branch="03-H3.3", select_impl=_select_seq([_select_none()]))
    stages = _FakeStages(issues={101: "OPEN"})
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 0

    assert stages.closes == []
    assert stages.issues == {101: "OPEN"}
    assert PR_HEAD_SHA not in _state_of(control).pr
    assert _state_of(control).status == SUCCEEDED


def test_two_iterations_close_one_issue_each_in_order(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 6: one close per recorded entry, each with its own iteration's body file."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    _write_roadmap(worktree)
    _patch(
        monkeypatch,
        branch="03-H3.3",
        select_impl=_select_seq(
            [
                _select_ok(),
                _select_ok(number=101),
                _select_ok(number=102, title="Fix the second loop"),
                _select_none(),
            ]
        ),
    )
    stages = _FakeStages(issues={101: "OPEN", 102: "OPEN"}, batch=(101, 102))
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 0

    assert [call["issue"] for call in stages.closes] == [101, 102]
    bodies = [Path(call["body_file"]) for call in stages.closes]
    # 05-B1.1: each iteration's directory, one file named for its issue.
    assert [(body.parent.name, body.name) for body in bodies] == [
        ("iter1", "closing-body-101.md"),
        ("iter2", "closing-body-102.md"),
    ]
    # Both closes still come after the single post-loop push.
    push_at = stages.events.index(("push", {101: "OPEN", 102: "OPEN"}))
    assert stages.events.index(("close", 101)) > push_at
    assert stages.events.index(("close", 102)) > push_at
    assert stages.issues == {101: "CLOSED", 102: "CLOSED"}
    assert [entry["number"] for entry in _state_of(control).pr["closed_issues"]] == [
        101,
        102,
    ]


def test_closing_body_path_is_absolute_and_per_issue(tmp_path: Path) -> None:
    """Purity (05-B1.1): the path is derived, absolute, and names the issue it closes.

    The directory is the value F1 renders as ``{closing_bodies}``; the file inside it is the
    per-issue body the deferred close passes back as ``--body-file``, and it is never created
    by this helper — only the workflow's real-run loop creates the directory.
    """
    directory = fix_workflow.closing_bodies_dir(tmp_path / "run", 1)
    first = fix_workflow.closing_body_path(tmp_path / "run", 1, 42)
    other_issue = fix_workflow.closing_body_path(tmp_path / "run", 1, 43)
    second_iteration = fix_workflow.closing_body_path(tmp_path / "run", 2, 42)

    assert directory.is_absolute(), directory
    assert directory == tmp_path / "run" / "artifacts" / "iter1"
    assert first.is_absolute(), first
    assert first == tmp_path / "run" / "artifacts" / "iter1" / "closing-body-42.md"
    assert first != other_issue
    assert first != second_iteration
    assert fix_workflow.closing_body_path(tmp_path / "run", 1, 42) == first
    # The helper derives paths and creates nothing; the worktree is untouched.
    assert not directory.exists()


def test_close_failure_message_names_the_pr_the_branch_and_the_issue() -> None:
    """Req 3: one message shape, and it names the issue as well as the PR and branch."""
    message = fix_workflow.close_failure_message(42, "03-H3.3", 101, "`close` exited 1")

    assert message.startswith("close failed for PR #42 on branch `03-H3.3`")
    assert "issue #101" in message
    assert "`close` exited 1" in message
    assert "(unresolved)" in fix_workflow.close_failure_message(42, None, 7, "why")
