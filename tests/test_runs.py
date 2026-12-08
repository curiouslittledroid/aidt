"""`aidw runs` reporting and the `--resume` adoption line (X3.2 req 5, docs/specs/01-overview.md §2, docs/specs/05-run-state.md §9.4, docs/specs/06-configuration.md §14).

Two claims live here, both about *transparency* rather than about changing the selection:

* a `--resume` prints the run it adopted **and** the rule that picked it — the most recent
  run of the workflow's own name for the branch — so an operator can tell an
  `implement` adoption from an `exec` (`stage`) run for the same branch;
* `aidw runs --help` documents the run-id grammar `<utc-stamp>-<label>-<workflow>`.

The selection itself is the workflow-filtered lookup each workflow already had
(`implement._latest_implement_run`, `prompt._latest_prompt_run`); the unfiltered
`state.latest_for_branch` is deliberately not used, and the fixture below proves the
filter by putting a newer `stage` run for the same branch in front of the `implement` run.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from aidw import lock
from aidw import state as state_mod
from aidw.cli import app
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.workflows import implement as implement_workflow
from typer.testing import CliRunner

runner = CliRunner()

#: Typer's highlighter renders the run-id grammar as separate styled spans (`<utc-stamp>` /
#: `-` / `<label>` / `-` / `<workflow>`), so on a colour terminal the raw help text never
#: contains the contiguous token — an ANSI escape sits at every `-`. That is a property of
#: the renderer, not of the CLI, so the assertion below compares plain text at a pinned
#: width, exactly as `tests/test_cli.py:_plain_help` does for the same reason (PR #152:
#: that assertion only ever failed in CI, where the identical output is coloured).
_ANSI = re.compile(r"\x1b\[[0-9;]*m")

ROADMAP = """# Phase 3: Test Phase

## Epic E4: Defensive Combat

- [ ] **E4.1. Implement Total Defense** per Design 09..
  - Done when: applyTotalDefense returns the fixed effect.
"""

BRANCH = "03-E4.1"


def _init_repo(path: Path) -> Path:
    """A tmp git repo carrying the roadmap and the four §3.4 read-paths."""
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    tasks = path / "docs" / "tasks"
    tasks.mkdir(parents=True)
    (tasks / "03 - Test Phase.md").write_text(ROADMAP, encoding="utf-8")
    (path / "docs" / "task-prompts").mkdir(parents=True)
    results = path / "docs" / "implementation-results"
    results.mkdir(parents=True)
    (results / "TEMPLATE.md").write_text("# Build results template\n", encoding="utf-8")
    return path


def _workspace(repo: Path, target: TargetRepo) -> WorkspacePaths:
    """Isolated run state, a per-test sibling so it lives outside every worktree."""
    return WorkspacePaths.resolve(
        target, state_dir_override=repo.parent / f"{repo.name}-state"
    )


def _runs_root(repo: Path) -> Path:
    target = TargetRepo.resolve(repo)
    return _workspace(repo, target).state_root / "runs"


def _create(repo: Path, workflow: str, *, label: str) -> state_mod.RunState:
    return state_mod.create_run(
        _runs_root(repo), repo, workflow, label=label, branch=BRANCH
    )


def test_resume_adopts_the_implement_run_not_a_newer_exec_run_for_the_branch(
    tmp_path: Path, capsys
) -> None:
    """X3.2 req 5: the adopted run and its selection rule are both printed.

    The `stage` (an `aidw exec` run's workflow label) record is the **newest** run for the
    branch, so this fails if the resume lookup ever loosens to `latest_for_branch`: the
    hand-checked adopted id is the `implement` run's.
    """
    repo = _init_repo(tmp_path / "target")
    adopted = _create(repo, "implement", label=BRANCH)
    newer = _create(repo, "stage", label="manual")
    assert state_mod.latest_for_branch(_runs_root(repo), BRANCH) == newer

    prompt = repo / "docs" / "task-prompts" / f"{BRANCH}-prompt.md"
    prompt.write_text("# Implement E4.1\n", encoding="utf-8")
    target = TargetRepo.resolve(repo)

    # `_confirm_resume` answers yes off a TTY; the run then stops at the missing worktree
    # (exit 4), *after* the adoption line — which is the only output under test.
    code = implement_workflow.run(
        task_prompt_path=Path(f"docs/task-prompts/{BRANCH}-prompt.md"),
        repo=target,
        aidt=ToolkitPaths.resolve(),
        workspace=_workspace(repo, target),
        resume=True,
    )

    assert code == 4
    out = capsys.readouterr().out
    assert f"resume: {adopted.run_id} " in out
    assert "the most recent `implement` run for branch " in out
    assert f"`{BRANCH}`" in out
    # The newer sibling run is never adopted, and never named.
    assert newer.run_id not in out
    # The rule is the workflow's own, not the unfiltered selection.
    assert implement_workflow._latest_implement_run(_runs_root(repo), BRANCH) == adopted


def test_the_adoption_line_is_one_rule_for_every_workflow() -> None:
    """The line is `state.resume_line`'s, so both workflows cannot word it differently."""
    implement = state_mod.resume_line("20260101T000000Z-03-E4.1-implement", "implement", BRANCH)
    prompt = state_mod.resume_line("20260101T000000Z-03-E4.1-prompt", "prompt", BRANCH)

    assert implement == (
        "resume: 20260101T000000Z-03-E4.1-implement "
        "(the most recent `implement` run for branch `03-E4.1`)"
    )
    assert prompt == (
        "resume: 20260101T000000Z-03-E4.1-prompt "
        "(the most recent `prompt` run for branch `03-E4.1`)"
    )


def test_runs_help_documents_the_run_id_grammar() -> None:
    """docs/specs/01-overview.md §2, docs/specs/06-configuration.md §14: `<utc-stamp>-<label>-<workflow>` is the documented run id shape."""
    result = runner.invoke(app, ["runs", "--help"], env={"COLUMNS": "120"})

    assert result.exit_code == 0, result.output
    help_text = _ANSI.sub("", result.stdout)
    assert "<utc-stamp>-<label>-<workflow>" in help_text
    # The two reading rules the grammar exists for.
    assert "chronologic" in help_text
    assert "sibling runs of one" in help_text
    assert "Global options" in help_text


def test_runs_list_names_the_workflow_of_each_run(tmp_path: Path, monkeypatch) -> None:
    """The grammar's last segment is observable: list shows the workflow per run.

    `AIDW_STATE_DIR` is the one state root both the fixture and the CLI resolve, so the
    runs written here are the runs `aidw runs list` reads (nothing escapes to `~`).
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    repo = _init_repo(tmp_path / "target")
    runs_root = WorkspacePaths.resolve(TargetRepo.resolve(repo)).state_root / "runs"
    implement = state_mod.create_run(runs_root, repo, "implement", label=BRANCH, branch=BRANCH)
    stage = state_mod.create_run(runs_root, repo, "stage", label="manual", branch=BRANCH)
    monkeypatch.setenv("AIDW_REPO", str(repo))

    result = runner.invoke(app, ["runs", "list"])

    assert result.exit_code == 0, result.output
    listed = {
        line.split()[0]: line.split()[1]
        for line in result.stdout.splitlines()
        if line.strip() and line.split() and line.split()[0].startswith("20")
    }
    assert listed == {implement.run_id: "implement", stage.run_id: "stage"}


# --------------------------------------------------------------------------- #
# The §3 taxonomy in the list column (10-OB1.2, run-observability §3.3, §11 AC-6, Z88)
# --------------------------------------------------------------------------- #


def test_runs_list_names_the_outcome_taxonomy_and_the_live_lock(
    tmp_path: Path, monkeypatch
) -> None:
    """AC-6: the column is ``outcome (reason)``, and a ``running`` record is probed.

    The record's stored word is only half the answer: §3.1 splits ``running`` into a live run
    and an interruption by the worktree lock, which the read path never touches — so the
    column must read ``running`` while this test holds the lock and
    ``interrupted (interrupted)`` once it is released (Z88(b)). The other three outcomes are
    the §3.3 renderings, including the two that print their reason redundantly.
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    repo = _init_repo(tmp_path / "target")
    runs_root = WorkspacePaths.resolve(TargetRepo.resolve(repo)).state_root / "runs"
    live = state_mod.create_run(runs_root, repo, "implement", label=BRANCH, branch=BRANCH)
    aborted = state_mod.create_run(runs_root, repo, "fix", label="pr-7", branch=BRANCH)
    aborted.status = state_mod.ABORTED
    state_mod.save(runs_root / aborted.run_id, aborted)
    monkeypatch.setenv("AIDW_REPO", str(repo))
    state_root = runs_root.parent

    with lock.acquire(state_root, repo):
        running = runner.invoke(app, ["runs", "list"])
        assert running.exit_code == 0, running.output
        assert f"{live.run_id}  implement  running  {BRANCH}" in running.stdout

        show = runner.invoke(app, ["runs", "show", live.run_id])
        assert show.exit_code == 0, show.output
        assert "status:   running" in show.stdout

    released = runner.invoke(app, ["runs", "list"])
    assert released.exit_code == 0, released.output
    assert (
        f"{live.run_id}  implement  interrupted (interrupted)  {BRANCH}"
        in released.stdout
    )
    assert f"{aborted.run_id}  fix  aborted (aborted)  {BRANCH}" in released.stdout
    assert f"  {state_mod.ABORTED}  " not in released.stdout
