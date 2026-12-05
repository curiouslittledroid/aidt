"""Prompt workflow: run identity, branch/worktree setup, and the worktree lock.

Split out of ``tests/test_prompt_workflow.py`` by area in 06-M1.2 (docs/specs/07-quality.md §15,
Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from aidw import __version__, git, lock, state
from aidw.config import ERROR, Issue
from aidw.paths import repo_root, toolkit_root
from aidw.target_config import config_identity, resolve_workflow_config
from aidw.workflows import preflight as preflight_workflow
from aidw.workflows import prompt as prompt_workflow

from prompt_workflow_harness import (
    RUN_LABEL,
    TASK_REVIEW_CHANGES,
    _explode_stage,
    _fake_stages,
    _patch_prompt_repo,
    _roots,
    _runs_root,
    _task_worktree,
)


def test_git_helpers_types() -> None:
    repo = repo_root()
    assert isinstance(git.is_clean(repo), bool)
    assert git.current_branch(repo) in (None, "ai-dev-workflows", "main") or isinstance(
        git.current_branch(repo), str
    )
    assert isinstance(git.status_short(repo), str)


def test_prompt_workflow_dry_run(tmp_path: Path, monkeypatch, capsys) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    monkeypatch.setattr(git, "current_branch", lambda repo: "feature-branch")
    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        dry_run=True,
    )
    assert code == 0
    assert not _runs_root(tmp_path).exists()
    # L5.3 is post-author only; a dry-run never produces a prompt to measure.
    out = capsys.readouterr().out
    assert "budget:" not in out
    # EXTRACTION.md §3.2: the dry run names the planned worktree and the base-branch
    # requirement, but creates no worktree and invokes no stage.
    assert "branch-setup (planned): worktree add -b 03-E4.1" in out
    assert "a real run requires the base branch `main`" in out
    assert not _task_worktree(tmp_path).exists()


def test_prompt_workflow_real_run_records_run_identity(
    tmp_path: Path, monkeypatch
) -> None:
    """E8.2/EXTRACTION.md §3.11: every run's ``state.json`` explains what produced it.

    Asserted on a real fake-stage run: dry-run planning creates no state, while a
    recorded run carries ``toolkit_version == aidw.__version__`` plus the identity of the
    **resolved** target config this run used — the same two values
    :func:`aidw.target_config.config_identity` computes for the same fixture here, so a
    workflow that recorded a different config (or only the declared one) fails.
    """
    _patch_prompt_repo(
        tmp_path,
        monkeypatch,
        config_text="schema_version: 1\nmax_revisions: 2\n",
    )
    monkeypatch.setattr(git, "current_branch", lambda repo: "main")
    repo = _roots(tmp_path)["repo"]

    _seen, fake = _fake_stages("## Verdict\n\n**Approve**\n", approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
    )

    assert code == 0
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    expected_config_schema_version, expected_config_hash = config_identity(
        resolve_workflow_config(repo.root, toolkit_version=__version__)[0]
    )
    assert latest.toolkit_version == __version__
    assert latest.config_schema_version == expected_config_schema_version == 1
    assert latest.config_hash == expected_config_hash
    assert latest.config_hash.startswith("sha256:")
    # Additive at the same state schema (docs/specs/05-run-state.md §9.2's precedent).
    assert latest.schema_version == state.SCHEMA_VERSION
# ---------------------------------------------------------------------------
# Branch setup: EXTRACTION.md §3.2/§3.4 — the worktree is Python-created before P1
# ---------------------------------------------------------------------------


def test_full_run_creates_one_worktree_keeps_control_clean_and_commits_only_prompt(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The full run creates the task worktree, runs every stage in it, and commits once."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    base_sha = git.rev_parse(tmp_path, "main")
    before = {worktree.path for worktree in git.worktrees(tmp_path)}

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    worktree = _task_worktree(tmp_path)
    after = {entry.path for entry in git.worktrees(tmp_path)}
    assert after - before == {worktree}
    assert [entry.path for entry in git.worktrees(tmp_path) if entry.branch == "03-E4.1"] == [
        worktree
    ]
    # §3.2 trap: every stage of the run must run with cwd = the new worktree, never the
    # control tree. The 07-C8.2 `P0` preflight is the by-design exception — it runs in the
    # control worktree, before the branch exists, which is exactly what lets a refusal leave
    # no worktree, branch or run record behind.
    assert fake.repo_roots[0] == tmp_path
    assert fake.repo_roots[1:] and all(root == worktree for root in fake.repo_roots[1:])
    # The control worktree stays on the base branch and clean — the `READY` preflight report
    # is moved out of it into the task worktree (07-C8.2 req 1) — and the one commit is on
    # the task branch only, touching exactly the two paths this run owns (docs/specs/06-configuration.md §13): the
    # reviewed prompt and its preflight report.
    assert git.current_branch(tmp_path) == "main"
    assert git.status_short(tmp_path) == ""
    assert git.rev_parse(tmp_path, "main") == base_sha
    assert git.changed_files(worktree, "main") == [
        "docs/implementation-results/03-E4.1/preflight-report.md",
        "docs/task-prompts/03-E4.1-prompt.md",
    ]
    assert git.changed_files(tmp_path, "main") == []
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.git["branch"] == "03-E4.1"
    assert "branch: 03-E4.1" in capsys.readouterr().out


def test_non_default_base_branch_flows_through_and_worktree_branches_from_it(
    tmp_path: Path, monkeypatch
) -> None:
    """R4: a non-``main`` base branch is preflighted and is the worktree's branch point."""
    _patch_prompt_repo(tmp_path, monkeypatch, base_branch="trunk")
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    base_sha = git.rev_parse(tmp_path, "trunk")

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path, base_branch="trunk"),
        label=RUN_LABEL,
        approve_all=True,
    )

    assert code == 0
    worktree = _task_worktree(tmp_path)
    assert git.current_branch(worktree) == "03-E4.1"
    assert base_sha is not None
    head = git.rev_parse(worktree, "HEAD")
    assert head is not None and git.is_ancestor(worktree, base_sha, head) is True
    assert git.changed_files(worktree, "trunk") == [
        "docs/implementation-results/03-E4.1/preflight-report.md",
        "docs/task-prompts/03-E4.1-prompt.md",
    ]
    assert state.list_runs(_runs_root(tmp_path))[-1].git["branch"] == "03-E4.1"


def test_derive_branch_name_default_reproduces_task_id_and_subphase() -> None:
    assert (
        prompt_workflow.derive_branch_name("{phase}-{task}", phase="00", task="E2.5")
        == "00-E2.5"
    )
    assert (
        prompt_workflow.derive_branch_name("{phase}-{task}", phase="03.1", task="A2")
        == "03.1-A2"
    )


def test_non_default_branch_pattern_names_branch_worktree_and_state_consistently(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    pattern = "ai-{phase}-{task}"

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path, branch_pattern=pattern),
        label=RUN_LABEL,
        approve_all=True,
    )

    assert code == 0
    branch = "ai-03-E4.1"
    worktree = _task_worktree(tmp_path, branch)
    assert git.current_branch(worktree) == branch
    # `P0` runs in the control worktree; every run stage runs in the task worktree.
    assert fake.repo_roots[0] == tmp_path
    assert all(root == worktree for root in fake.repo_roots[1:])
    assert state.list_runs(_runs_root(tmp_path))[-1].git["branch"] == branch
    assert f"branch: {branch}" in capsys.readouterr().out


@pytest.mark.parametrize(
    "pattern",
    ["{phase}", "static", "{phase}-{task}-{extra}", "{phase}-{task"],
)
def test_malformed_branch_pattern_is_a_usage_error_before_any_worktree(
    tmp_path: Path, monkeypatch, capsys, pattern: str
) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path, branch_pattern=pattern),
        label=RUN_LABEL,
        approve_all=True,
    )

    assert code == 2
    assert "malformed repo.branch_pattern" in capsys.readouterr().err
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert len(git.worktrees(tmp_path)) == 1  # the control worktree only


def test_invalid_agent_config_refuses_before_worktree_or_run_state(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Initial agent validation must fail before Python creates the task worktree."""
    _patch_prompt_repo(tmp_path, monkeypatch)

    def _invalid(_aidt_root, _repo_root, **_kwargs):
        return {}, [Issue(ERROR, "task-author.yaml", "invalid test configuration")]

    # 06-M1.4: the control-root rung lives in the shared preflight helper; the worktree
    # reload stays in the workflow, so both carry the same fake.
    for module in (preflight_workflow, prompt_workflow):
        monkeypatch.setattr(module, "load_all", _invalid)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL
    )

    assert code == 2
    assert "invalid test configuration" in capsys.readouterr().err
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert len(git.worktrees(tmp_path)) == 1  # the control worktree only


def test_a_located_clean_worktree_is_reused_instead_of_added(
    tmp_path: Path, monkeypatch
) -> None:
    """H1.2 req 2: a re-run locates the worktree an earlier run left and never re-adds it.

    ``git.add_worktree`` returns ``None`` for an already-checked-out branch, so calling it
    unconditionally is what refused every re-run before H1.2. A clean located worktree is
    reused: the stages run in it and the branch/worktree pair is untouched.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    existing = git.add_worktree(tmp_path, "03-E4.1")
    assert existing is not None and git.is_clean(existing)
    added: list[str] = []
    real_add = git.add_worktree

    def tracking_add(repo, branch, **kwargs):
        added.append(branch)
        return real_add(repo, branch, **kwargs)

    monkeypatch.setattr(git, "add_worktree", tracking_add)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL,
        approve_all=True,
    )

    assert code == 0
    assert added == []
    # `P0` runs in the control worktree before the locate; the reused worktree hosts the run.
    assert fake.repo_roots[0] == tmp_path
    assert all(root == existing for root in fake.repo_roots[1:])
    assert [
        entry.path for entry in git.worktrees(tmp_path) if entry.branch == "03-E4.1"
    ] == [existing]
    assert len(state.list_runs(_runs_root(tmp_path))) == 1


def test_task_prompt_contains_no_branch_creation_or_commit_instructions() -> None:
    """The author is already on AIDT's branch; it neither branches nor commits."""
    text = (toolkit_root() / "prompts" / "task-prompt.md").read_text(encoding="utf-8")
    for token in (
        "git checkout -b",
        "git switch -c",
        "git branch --show-current",
        "Commit the new prompt",
        "before branching",
        "creating or switching",
        "must be created on",
        "current branch is not",
        "create or switch",
        "verify and retain",
    ):
        assert token not in text, token
    assert "AIDT owns branch setup" in text
    assert "creates the task branch and its worktree" in text
    assert "AIDT commits the reviewed prompt" in text
# --------------------------------------------------------------------------- #
# One run per worktree (E2.7, EXTRACTION.md §3.2/§3.10)
# --------------------------------------------------------------------------- #


def test_the_task_worktree_key_is_held_for_the_whole_run_and_free_after(
    tmp_path: Path, monkeypatch
) -> None:
    """The key is the task worktree the run creates, held until ``run()`` returns.

    Prompt-vs-prompt contention cannot exercise the lock — git's one-branch-one-worktree
    rule refuses a second ``prompt.run`` for the same branch before the lock is reached —
    so this proves the *wiring*: while the author stage runs, a concurrent
    implement/fix/review/approve started in the just-created task worktree would be
    refused by the same key; after ``run()`` exits the key is free.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    entered, release = threading.Event(), threading.Event()

    def blocking_stage(spec, **kwargs):
        if spec.name == "task-prompt":
            entered.set()
            assert release.wait(timeout=60), "the holding run was never released"
        return fake(spec, **kwargs)

    monkeypatch.setattr(prompt_workflow, "run_stage", blocking_stage)
    roots = _roots(tmp_path)
    state_root = roots["workspace"].state_root
    outcome: dict = {}

    def hold() -> None:
        try:
            outcome["code"] = prompt_workflow.run(
                phase="03",
                epic="E4",
                task="E4.1",
                **roots,
                label=RUN_LABEL,
                approve_all=True,
            )
        except BaseException as exc:  # pragma: no cover - asserted via ``outcome``
            outcome["error"] = exc

    holder = threading.Thread(target=hold, name="aidw-prompt-run")
    holder.start()
    assert entered.wait(timeout=60), "the author stage never ran"

    task_worktree = _task_worktree(tmp_path)
    # Branch setup precedes the acquire, so the worktree exists and is the key.
    assert git.current_branch(task_worktree) == "03-E4.1"
    with pytest.raises(lock.LockHeldError) as held:
        lock.acquire(state_root, task_worktree)
    assert held.value.worktree == task_worktree
    assert str(task_worktree) in str(held.value)

    release.set()
    holder.join(timeout=60)
    assert not holder.is_alive()
    assert "error" not in outcome, outcome.get("error")
    assert outcome["code"] == 0
    assert seen and seen[0][0] == "task-prompt"

    # Released on exit: the same worktree can start its next run.
    with lock.acquire(state_root, task_worktree) as guard:
        assert guard.held
