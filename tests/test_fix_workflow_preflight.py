"""Fix workflow: the preflight and its refusals.

The reloaded worktree and independence checks, the base/PR/worktree refusals, the
per-worktree lock and concurrency, and the stage-list and repo-added-stage
preflights.

Split out of ``tests/test_fix_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import threading
from pathlib import Path

from aidw import github, lock
from aidw.config import ERROR, Issue
from aidw.workflows import fix as fix_workflow

from fix_workflow_harness import (
    APPROVE_REVIEW,
    _AGENTS,
    _CONFIG_WITH_REPO_ADDED,
    _FakeStages,
    _control_only,
    _fix_layout,
    _independence_warning,
    _init_repo,
    _patch,
    _patch_load_all,
    _roots,
    _runs_root,
    _select_none,
    _select_ok,
    _select_seq,
    _two_pr_head_worktrees,
    _write_repo_added_prompt,
    _write_stages_config,
)


def test_run_state_records_the_pr_head_worktree(tmp_path: Path, monkeypatch) -> None:
    control, worktree = _fix_layout(tmp_path)
    _patch(monkeypatch, select_impl=_select_seq([_select_none()]))
    monkeypatch.setattr(fix_workflow, "run_stage", _FakeStages())

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 0

    state = fix_workflow.list_runs(_runs_root(control))[-1]
    assert state.repo_root == str(worktree)


def test_reloaded_worktree_config_error_is_usage_error(
    tmp_path: Path, monkeypatch
) -> None:
    control, worktree = _fix_layout(tmp_path)
    _patch(monkeypatch, select_impl=_select_seq([_select_none()]))
    calls: list[Path] = []

    def load_for_root(_aidt: Path, repo_root: Path, **_kwargs):
        calls.append(repo_root)
        if repo_root == worktree:
            return {}, [Issue(ERROR, "config", "bad config in PR worktree")]
        return {}, []

    _patch_load_all(monkeypatch, load_for_root)
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 2
    assert calls == [control.resolve(), worktree]
    assert stages.names == []
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []


def test_strict_independence_warning_refuses_without_force_model(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    control, _worktree = _fix_layout(tmp_path)
    _patch(monkeypatch, select_impl=_select_seq([_select_none()]))
    _patch_load_all(
        monkeypatch, lambda _aidt, _repo, **_kwargs: ({}, [_independence_warning()])
    )
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True, strict=True)

    # The warning itself stays fatal under --strict without the explicit override.
    assert code == 2
    assert stages.names == []
    assert "reviewer != author" in capsys.readouterr().err


def test_force_model_overrides_reloaded_worktree_independence_warning(
    tmp_path: Path, monkeypatch
) -> None:
    control, worktree = _fix_layout(tmp_path)
    _patch(monkeypatch, select_impl=_select_seq([_select_none()]))
    calls: list[Path] = []

    def load_for_root(_aidt: Path, repo_root: Path, **_kwargs):
        calls.append(repo_root)
        return _AGENTS, [_independence_warning()]

    _patch_load_all(monkeypatch, load_for_root)
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(
        pr=7, **_roots(control), approve_all=True, strict=True, force_model=True
    )

    # Both loads warn identically; --force-model must override the reloaded
    # worktree check exactly as it overrides the control-root preflight (issue #58).
    assert calls == [control.resolve(), worktree]
    assert code == 0
    assert stages.names == ["round1-approve-review-followups"]
    assert stages.repo_roots == [worktree]
    state = fix_workflow.list_runs(_runs_root(control))[-1]
    assert state.pr["force_model"] is True


def test_preflight_rejects_non_main_base(tmp_path: Path, monkeypatch) -> None:
    _init_repo(tmp_path)
    _patch(
        monkeypatch,
        view={"number": 7, "url": "u", "baseRefName": "develop", "headRefName": "03-E4.1"},
    )
    monkeypatch.setattr(fix_workflow, "run_stage", _FakeStages())
    assert fix_workflow.run(pr=7, **_roots(tmp_path)) == 4


def test_missing_pr_head_worktree_is_refused_with_the_command(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    control = _control_only(tmp_path)  # PR head known, no local worktree
    _patch(monkeypatch)
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control))

    assert code == 4
    assert stages.names == []
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []
    command = (
        f"git -C {tmp_path / 'main'} worktree add -b 03-E4.1 "
        f"{tmp_path / '03-E4.1'} main"
    )
    assert command in capsys.readouterr().err


def test_missing_pr_head_worktree_dry_run_plans_the_command(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    control = _control_only(tmp_path)
    _patch(monkeypatch, select_impl=_select_seq([_select_ok()]))
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), dry_run=True)

    assert code == 0
    out = capsys.readouterr().out
    command = (
        f"git -C {tmp_path / 'main'} worktree add -b 03-E4.1 "
        f"{tmp_path / '03-E4.1'} main"
    )
    assert f"branch-setup (planned): {command}" in out
    assert "branch: 03-E4.1" in out
    # 10-OB1.2: a plan creates no run record, so it gains no `status:` line (W1.2/Z14).
    assert "status:" not in out
    # No worktree to plan in: the F-rounds fall back to the control root, still exit 0.
    assert stages.repo_roots and all(root == control for root in stages.repo_roots)


def test_dry_run_unanswerable_pr_read_is_branch_unknown(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    control = _control_only(tmp_path)
    _patch(monkeypatch, gh=False, select_impl=_select_seq([_select_ok()]))
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=0, **_roots(control), dry_run=True)

    assert code == 0
    out = capsys.readouterr().out
    assert "branch: unknown (`gh` not found)" in out
    assert stages.repo_roots and all(root == control for root in stages.repo_roots)


def test_preflight_missing_pr(tmp_path: Path, monkeypatch) -> None:
    _init_repo(tmp_path)
    _patch(monkeypatch)
    monkeypatch.setattr(github, "pr_view", lambda repo, pr: None)
    monkeypatch.setattr(fix_workflow, "run_stage", _FakeStages())
    assert fix_workflow.run(pr=7, **_roots(tmp_path)) == 2


def test_zero_max_iterations_is_usage_error(tmp_path: Path, monkeypatch) -> None:
    _init_repo(tmp_path)
    _patch(monkeypatch)
    monkeypatch.setattr(fix_workflow, "run_stage", _FakeStages())
    assert (
        fix_workflow.run(
            pr=7, **_roots(tmp_path), max_iterations=0
        )
        == 2
    )


def test_a_held_pr_head_worktree_lock_is_refused_before_any_run_state(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The key is the re-resolved PR-head worktree, not the control root.

    A lock keyed on the pre-re-resolve control root would not be held here, so this run
    would proceed and the test would fail.
    """
    control, worktree = _fix_layout(tmp_path)
    _patch(monkeypatch, select_impl=_select_seq([_select_none()]))
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)
    roots = _roots(control)

    with lock.acquire(roots["workspace"].state_root, worktree):
        code = fix_workflow.run(pr=7, **roots, approve_all=True)

    assert code == 4
    assert stages.names == []
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []
    err = capsys.readouterr().err
    assert "another aidw run is already active" in err
    assert str(worktree) in err


def test_two_concurrent_fix_runs_on_the_pr_head_are_refused(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A live peer is refused *by the lock* and leaves no second run directory.

    ``_latest_fix_run`` stays branch-keyed (E2.7 req 5) and would refuse the second run
    first, before it could reach the lock — the second run's check reads ``state.json``
    before the first has written it, which is exactly the race the lock closes. The test
    therefore neutralises that guard (and only that guard) to exercise the lock itself.
    """
    control, worktree = _fix_layout(tmp_path)
    _patch(monkeypatch, select_impl=_select_seq([_select_none()]))
    monkeypatch.setattr(fix_workflow, "_latest_fix_run", lambda runs_root, branch: None)
    entered, release = threading.Event(), threading.Event()

    class _BlockingStages(_FakeStages):
        def __call__(self, spec, **kwargs):
            entered.set()
            assert release.wait(timeout=60), "the holder was never released"
            return super().__call__(spec, **kwargs)

    holder_stages = _BlockingStages()
    monkeypatch.setattr(fix_workflow, "run_stage", holder_stages)
    roots = _roots(control)
    outcome: dict = {}

    def hold() -> None:
        try:
            outcome["code"] = fix_workflow.run(pr=7, **roots, approve_all=True)
        except BaseException as exc:  # pragma: no cover - asserted via ``outcome``
            outcome["error"] = exc

    holder = threading.Thread(target=hold, name="aidw-fix-run")
    holder.start()
    assert entered.wait(timeout=60), "the holding run never reached a stage"

    refused = fix_workflow.run(pr=7, **roots, approve_all=True)

    release.set()
    holder.join(timeout=60)
    assert not holder.is_alive()
    assert "error" not in outcome, outcome.get("error")

    assert refused == 4
    assert outcome["code"] == 0
    assert len(list(_runs_root(control).iterdir())) == 1
    err = capsys.readouterr().err
    assert "another aidw run is already active" in err
    assert str(worktree) in err


def test_fix_runs_in_different_worktrees_proceed(tmp_path: Path, monkeypatch) -> None:
    """Two PR heads are two keys, so both runs proceed (a repo-root key would refuse)."""
    control, first, second, heads = _two_pr_head_worktrees(tmp_path)
    _patch(monkeypatch, select_impl=_select_seq([]))
    monkeypatch.setattr(
        github,
        "pr_view",
        lambda repo, pr: {
            "number": pr,
            "url": f"https://github.com/o/r/pull/{pr}",
            "baseRefName": "main",
            "headRefName": heads[pr],
        },
    )
    entered = {first: threading.Event(), second: threading.Event()}
    release = threading.Event()

    class _PerWorktreeStages(_FakeStages):
        def __call__(self, spec, **kwargs):
            entered.setdefault(kwargs["repo_root"], threading.Event()).set()
            assert release.wait(timeout=60), "the runs were never released"
            return super().__call__(spec, **kwargs)

    monkeypatch.setattr(fix_workflow, "run_stage", _PerWorktreeStages())
    roots = _roots(control)
    outcomes: dict[int, dict] = {7: {}, 8: {}}

    def run_pr(pr: int) -> None:
        try:
            outcomes[pr]["code"] = fix_workflow.run(pr=pr, **roots, approve_all=True)
        except BaseException as exc:  # pragma: no cover - asserted via ``outcomes``
            outcomes[pr]["error"] = exc

    threads = [
        threading.Thread(target=run_pr, args=(pr,), name=f"aidw-fix-{pr}")
        for pr in (7, 8)
    ]
    for thread in threads:
        thread.start()
    assert entered[first].wait(timeout=60) and entered[second].wait(timeout=60)
    release.set()
    for thread in threads:
        thread.join(timeout=60)
        assert not thread.is_alive()

    assert outcomes[7].get("code") == 0, outcomes[7].get("error")
    assert outcomes[8].get("code") == 0, outcomes[8].get("error")
    states = fix_workflow.list_runs(_runs_root(control))
    assert {state.repo_root for state in states} == {str(first), str(second)}


def test_the_worktree_lock_is_released_after_the_run(
    tmp_path: Path, monkeypatch
) -> None:
    """Even a run that walks the whole fix loop frees its key before returning."""
    control, worktree = _fix_layout(tmp_path)
    _patch(
        monkeypatch,
        select_impl=_select_seq([_select_ok(), _select_ok(), _select_none()]),
    )
    monkeypatch.setattr(fix_workflow, "run_stage", _FakeStages(APPROVE_REVIEW))
    roots = _roots(control)

    assert fix_workflow.run(pr=7, **roots, approve_all=True) == 0

    with lock.acquire(roots["workspace"].state_root, worktree):
        pass


# --------------------------------------------------------------------------- #
# core vs repo-optional preflight (E4.5a, D12/D13, EXTRACTION.md §3.5)
# --------------------------------------------------------------------------- #


def test_a_disabled_core_approver_is_refused_before_any_side_effect(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Prompt-fixed: A1 (approve) is core — only I3/I4 are repo-optional."""
    control, _worktree = _fix_layout(tmp_path)
    config = control / "aidw" / "config.yaml"
    config.parent.mkdir(parents=True, exist_ok=True)
    # A1 disabled and I7 declared: the refusal must be about the disabled core approver
    # alone (since H3.3 a declared `fix` list must also carry I7, req 2).
    config.write_text(
        "schema_version: 1\n"
        "workflows:\n"
        "  fix:\n"
        "    stages:\n"
        "      - id: A1\n"
        "        enabled: false\n"
        "      - id: I7\n"
        "      - id: F5\n",
        encoding="utf-8",
    )
    _patch(monkeypatch, select_impl=_select_seq([_select_ok()]))
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), dry_run=True)

    assert code == 2
    err = capsys.readouterr().err
    assert "workflows.fix.stages" in err
    assert "A1" in err
    assert "core stage cannot be disabled" in err
    assert stages.names == []
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []


def test_a_repo_added_stage_is_accepted_and_warned_about(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 2/req 5: accepted, warned about by id, never a silent drop."""
    control, worktree = _fix_layout(tmp_path)
    _write_stages_config(control, _CONFIG_WITH_REPO_ADDED)
    _write_repo_added_prompt(control, worktree)
    _patch(monkeypatch, select_impl=_select_seq([_select_ok()]))
    monkeypatch.setattr(
        fix_workflow, "load_all", lambda aidt, repo, **_kwargs: (_AGENTS, [])
    )
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), dry_run=True)

    assert code == 0
    assert "stage `repo-added-review`" in capsys.readouterr().err
    # The dry run shows the declared plan (a repo-added entry is planned, E4.5b req 1) ...
    assert "repo-added-review" in stages.names
    assert "round1-approve-review-followups" in stages.names


def test_a_repo_added_stage_never_runs_in_a_real_fix_run(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 2: the name-keyed real path runs A1 and the iteration only — never X9."""
    control, worktree = _fix_layout(tmp_path)
    _write_stages_config(control, _CONFIG_WITH_REPO_ADDED)
    _write_repo_added_prompt(control, worktree)
    _patch(monkeypatch, select_impl=_select_seq([_select_none()]))
    monkeypatch.setattr(
        fix_workflow, "load_all", lambda aidt, repo, **_kwargs: (_AGENTS, [])
    )
    stages = _FakeStages(APPROVE_REVIEW)
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 0
    assert stages.names == ["round1-approve-review-followups"]


def test_a_repo_added_stage_with_a_missing_prompt_is_refused(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 5: exit 2 via ``format_issues``, before any run record or worktree."""
    control, _worktree = _fix_layout(tmp_path)
    _write_stages_config(control, _CONFIG_WITH_REPO_ADDED)
    _patch(monkeypatch, select_impl=_select_seq([_select_ok()]))
    monkeypatch.setattr(
        fix_workflow, "load_all", lambda aidt, repo, **_kwargs: (_AGENTS, [])
    )
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), dry_run=True)

    assert code == 2
    err = capsys.readouterr().err
    assert "error: workflows.fix.stages: " in err
    assert "`repo-added-review`" in err
    assert "prompt does not resolve" in err
    assert stages.names == []
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []


def test_a_repo_added_stage_with_an_unknown_agent_is_refused(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 4/req 5: an unknown declared ``agent`` refuses here, not in ``run_stage``."""
    control, worktree = _fix_layout(tmp_path)
    _write_stages_config(
        control, _CONFIG_WITH_REPO_ADDED.replace("agent: code-reviewer", "agent: nobody")
    )
    _write_repo_added_prompt(control, worktree)
    _patch(monkeypatch, select_impl=_select_seq([_select_ok()]))
    monkeypatch.setattr(
        fix_workflow, "load_all", lambda aidt, repo, **_kwargs: (_AGENTS, [])
    )
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), dry_run=True)

    assert code == 2
    err = capsys.readouterr().err
    assert "`repo-added-review`" in err
    assert "unknown agent `nobody`" in err
    assert stages.names == []
