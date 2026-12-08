"""Implement workflow: the preflight, the locate and the dry-run plan.

Task-id and branch derivation, the plan and its agents, the dry-run output, the
located task worktree, the config/prompt/`--from` refusals, and the prompt's
branch-setup rule.

Split out of ``tests/test_implement_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from aidw import git
from aidw.config import ERROR, Issue
from aidw.gates import GateOutcome
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.state import (
    create_run,
)
from aidw.workflows import implement as implement_workflow

from implement_workflow_harness import (
    DEFAULT_ORDER,
    ROADMAP_REL,
    _AGENTS,
    _Recorder,
    _declare_i4_unconditional,
    _git_run,
    _layout,
    _located_layout,
    _make_bare_with_control,
    _make_task_worktree,
    _patch,
    _patch_load_all,
    _roots,
    _runs_root,
    _write_config,
)


# --------------------------------------------------------------------------- #
# Pure helpers
# --------------------------------------------------------------------------- #


def test_parse_task_id_variants() -> None:
    assert implement_workflow.parse_task_id(Path("03-E4.1-prompt.md")) == (
        "03",
        "E4.1",
        "03-E4.1",
    )
    assert implement_workflow.parse_task_id(Path("03-E4.1.md")) == ("03", "E4.1", "03-E4.1")
    assert implement_workflow.parse_task_id(Path("02.5-B-prompt.md")) == (
        "02.5",
        "B",
        "02.5-B",
    )
    assert implement_workflow.parse_task_id(Path("nonsense.md")) is None


def test_derive_branch_name_default_reproduces_the_task_id() -> None:
    pattern = "{phase}-{task}"
    assert implement_workflow.derive_branch_name(pattern, phase="00", task="E2.4") == "00-E2.4"
    # The dotted-phase form must survive byte-for-byte.
    assert implement_workflow.derive_branch_name(pattern, phase="02.5", task="B") == "02.5-B"


def test_derive_branch_name_rejects_malformed_patterns() -> None:
    # References only one of phase/task: a constant/partial name collides across tasks.
    assert implement_workflow.derive_branch_name("{phase}", phase="00", task="E2.4") is None
    assert implement_workflow.derive_branch_name("static", phase="00", task="E2.4") is None
    # Unknown placeholder: str.format raises KeyError.
    assert (
        implement_workflow.derive_branch_name(
            "{phase}-{task}-{extra}", phase="00", task="E2.4"
        )
        is None
    )
    # Unbalanced braces raise ValueError.
    assert implement_workflow.derive_branch_name("{phase}-{task", phase="00", task="E2.4") is None


def test_build_plan_order_and_agents() -> None:
    plan = implement_workflow.build_plan(
        aidt=Path("/aidt"), prompt_rel="docs/implementation-results/03-E4.1/03-E4.1-prompt.md",
        branch="03-E4.1", task_id="03-E4.1",
        roadmap_file="/repo/docs/tasks/03 - Extraction.md", checkbox_id="E4.1",
    )
    assert [(p.id, p.name) for p in plan] == [
        ("I1", "impliment-task"),
        ("I2", "test"),
        ("I3", "update-traceability"),
        ("I4", "update-architecture"),
        ("I5", "record-implementation-results"),
        ("I8", "summarize-implementation-results"),
        ("I9", "write-integration-test-guide"),
        ("I7", "update-roadmap"),
        ("I6", "pr"),
    ]
    assert [p.agent for p in plan] == [
        "implementer",
        "tester",
        "implementer",
        "implementer",
        "recorder",
        "recorder",
        "recorder",
        "recorder",
        "pr-publisher",
    ]
    # Since E4.3 `build_plan` is the registry's expansion, so `variables` is the registry's
    # frozen tuple (`aidw.stage_registry.PlannedStage`), not a mutable list.
    assert plan[0].variables == ("docs/implementation-results/03-E4.1/03-E4.1-prompt.md",)
    assert plan[1].variables == () and plan[1].extra
    assert plan[2].variables == ("03-E4.1",)
    assert plan[3].variables == ("03-E4.1", "main")
    assert plan[5].variables == ("03-E4.1",)
    assert plan[6].variables == ("03-E4.1",)
    assert plan[7].variables == ("/repo/docs/tasks/03 - Extraction.md", "E4.1")
    assert plan[8].variables == ("03-E4.1",)


def test_build_plan_uses_the_configured_base_branch() -> None:
    plan = implement_workflow.build_plan(
        aidt=Path("/aidt"), prompt_rel="docs/implementation-results/03-E4.1/03-E4.1-prompt.md",
        branch="03-E4.1", task_id="03-E4.1", base_branch="develop",
        roadmap_file="/repo/docs/tasks/03 - Extraction.md", checkbox_id="E4.1",
    )
    assert plan[3].variables == ("03-E4.1", "develop")


# --------------------------------------------------------------------------- #
# Branch-name derivation at the run seam
# --------------------------------------------------------------------------- #


def test_non_default_branch_pattern_names_branch_worktree_and_state(
    tmp_path: Path, monkeypatch
) -> None:
    control, worktree, prompt = _located_layout(
        tmp_path, branch="E4.1-03", name="03-E4.1-prompt.md"
    )
    roots = _roots(control)
    roots["repo"] = dataclasses.replace(
        roots["repo"], branch_pattern="{task}-{phase}"
    )
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(task_prompt_path=prompt, **roots, approve_all=True)

    assert code == 0
    assert worktree == (tmp_path / "E4.1-03").resolve()
    assert recorder.repo_roots[0] == worktree
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert state.git.get("branch") == "E4.1-03"


@pytest.mark.parametrize("pattern", ["static", "{phase}", "{phase}-{task}-{extra}"])
def test_malformed_branch_pattern_is_usage_error_before_worktree(
    tmp_path: Path, monkeypatch, pattern: str
) -> None:
    control, prompt = _layout(tmp_path)
    roots = _roots(control)
    roots["repo"] = dataclasses.replace(roots["repo"], branch_pattern=pattern)
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(task_prompt_path=prompt, **roots)

    # A pattern missing a placeholder, or naming an unknown one, is refused before
    # branch-setup: no worktree, no stage, no run state.
    assert code == 2
    assert recorder.names == []
    assert not (tmp_path / "03-E4.1").exists()
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []


# --------------------------------------------------------------------------- #
# Dry run
# --------------------------------------------------------------------------- #


def test_dry_run_plans_locate_and_all_eight_stages(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    control, prompt = _layout(tmp_path)
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), dry_run=True
    )

    assert code == 0
    assert recorder.names == DEFAULT_ORDER
    # H3.1 req 8: the tick stage is planned in its run position with both variables
    # rendered from the configured roadmap — the entry's own file and its task id, not
    # the branch form (``03-E4.1``).
    tick = next(spec for spec in recorder.specs if spec.name == "update-roadmap")
    assert tick.variables == [
        str((control / ROADMAP_REL).resolve()),
        "E4.1",
    ]
    # H3.2: the condition is carried onto the planned spec — `StageSpec.when` is what a
    # workflow reads to decide at run time — and the dry run neither fails nor skips on
    # the evidence, because it returns before the condition is ever evaluated.
    assert tick.when == "evidence-green"
    # S1.1: I3's carried token rides the same field, and the dry run evaluates no change
    # set — the stage is planned, with its empty default path set, and never withheld.
    traceability = next(
        spec for spec in recorder.specs if spec.name == "update-traceability"
    )
    assert traceability.when == "paths-changed"
    assert traceability.when_paths == ()
    # S1.2: I4 is carried in the dry-run plan too; no path evaluation may withhold it.
    architecture = next(
        spec for spec in recorder.specs if spec.name == "update-architecture"
    )
    assert architecture.when == "paths-changed"
    assert architecture.when_paths == ("docs/architecture",)
    assert all(
        spec.when == ""
        for spec in recorder.specs
        if spec.name not in (
            "update-roadmap", "update-traceability", "update-architecture"
        )
    )
    out = capsys.readouterr().out
    command = (
        f"git -C {tmp_path / 'main'} worktree add -b 03-E4.1 "
        f"{tmp_path / '03-E4.1'} main"
    )
    # The dry run plans the locate, not a ``worktree add`` it no longer performs, and
    # prints the corrective command copy-pasteable (E2.6 req 4/req 6).
    assert f"worktree (planned): {tmp_path / '03-E4.1'}" in out
    assert f"branch-setup (planned): {command}" in out
    # A dry run performs no worktree writes.
    assert not (tmp_path / "03-E4.1").exists()
    # The prompt argument is re-based onto the planned worktree (req 2/req 6).
    assert recorder.specs[0].variables == [
        "docs/implementation-results/03-E4.1/03-E4.1-prompt.md"
    ]
    # The plan lines print the retained stage id, which since E4.3 rides on
    # ``StageSpec.id`` (``id`` and ``name`` are different fields): a lost carrier would
    # silently drop the ``I1 …`` prefix and change this output.
    for line in (
        "I1 impliment-task [succeeded] (planned)",
        "I2 test [succeeded] (planned)",
        "I3 update-traceability [succeeded] (planned)",
        "I4 update-architecture [succeeded] (planned)",
        "I5 record-implementation-results [succeeded] (planned)",
        "I8 summarize-implementation-results [succeeded] (planned)",
        "I9 write-integration-test-guide [succeeded] (planned)",
        "I7 update-roadmap [succeeded] (planned)",
        "I6 pr [succeeded] (planned)",
    ):
        assert line in out


def test_dry_run_renders_a_repo_declared_prompt_override(
    tmp_path: Path, monkeypatch
) -> None:
    """E4.3: a config's D14 ``prompt:`` changes the prompt the planned stage renders."""
    control, prompt = _layout(tmp_path)
    override = control / "aidw" / "prompts" / "update-traceability.md"
    override.parent.mkdir(parents=True)
    override.write_text("# repo traceability rules\n", encoding="utf-8")
    # A declared list replaces the registry's wholesale (§3.4), so it must carry every
    # core stage (E4.5a's removal rule) — the prompt: override rides on I3's entry.
    (control / "aidw" / "config.yaml").write_text(
        "schema_version: 1\n"
        "workflows:\n"
        "  implement:\n"
        "    stages:\n"
        "      - id: I1\n"
        "      - id: I2\n"
        "      - id: I3\n"
        "        prompt: aidw/prompts/update-traceability.md\n"
        "      - id: I4\n"
        "      - id: I5\n"
        "      - id: I8\n"
        "      - id: I9\n"
        "      - id: I7\n"
        "      - id: I6\n",
        encoding="utf-8",
    )
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), dry_run=True
    )

    assert code == 0
    # I3 resolves to the repo's declared file; every other stage keeps the toolkit default.
    assert recorder.specs[2].prompt == override.resolve()
    assert recorder.specs[2].explicit_prompt == "aidw/prompts/update-traceability.md"
    assert recorder.specs[1].prompt == (
        ToolkitPaths.resolve().prompts_dir / "test.md"
    )
    assert recorder.specs[1].explicit_prompt is None


def test_dry_run_leaves_the_runs_tree_unchanged(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """W1.2: planning does not mint a run or any stage artifacts."""
    control, prompt = _layout(tmp_path)
    _patch(monkeypatch)
    monkeypatch.setattr(implement_workflow, "run_stage", _Recorder())

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), dry_run=True
    )

    assert code == 0
    # 10-OB1.2: no run record exists, so the plan keeps its own line and gains no
    # `status:` line (W1.2/Z14).
    assert "status:" not in capsys.readouterr().out
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []
    assert not (control / "aidt" / "runs").exists()


# --------------------------------------------------------------------------- #
# Branch setup creates the worktree before I1
# --------------------------------------------------------------------------- #


def test_locates_existing_worktree_and_runs_every_stage_in_it(
    tmp_path: Path, monkeypatch
) -> None:
    control, worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert recorder.names[0] == "impliment-task"
    # Every stage ran in the located worktree, not the control root.
    assert recorder.repo_roots == [worktree] * len(recorder.repo_roots)
    # No second worktree was created: one branch maps to exactly one worktree.
    branches = [entry.branch for entry in git.worktrees(control) if entry.branch]
    assert branches.count("03-E4.1") == 1


def test_repo_override_from_unrelated_cwd_locates_the_worktree(
    tmp_path: Path, monkeypatch
) -> None:
    """``--repo``/``explicit=`` selects the control root; the lookup follows it."""
    control, worktree, prompt = _located_layout(tmp_path)
    unrelated = tmp_path / "elsewhere"
    unrelated.mkdir()
    monkeypatch.chdir(unrelated)
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    target = TargetRepo.resolve(explicit=control)
    workspace = WorkspacePaths.resolve(
        target, state_dir_override=control.parent / "aidt-state"
    )
    code = implement_workflow.run(
        task_prompt_path=prompt,
        repo=target,
        aidt=ToolkitPaths.resolve(),
        workspace=workspace,
        approve_all=True,
    )

    assert code == 0
    assert recorder.repo_roots[0] == worktree


def test_base_branch_flows_through_the_whole_run(tmp_path: Path, monkeypatch) -> None:
    bare, control = _make_bare_with_control(tmp_path)
    # develop exists and is one commit ahead of main.
    _git_run(bare, "branch", "develop", "main")
    develop_wt = tmp_path / "develop"
    _git_run(bare, "worktree", "add", "-q", str(develop_wt), "develop")
    (develop_wt / "g.txt").write_text("g\n", encoding="utf-8")
    _git_run(develop_wt, "add", ".")
    _git_run(develop_wt, "commit", "-qm", "develop work")
    _git_run(bare, "worktree", "remove", str(develop_wt))
    worktree, prompt = _make_task_worktree(control, base_branch="develop")

    roots = _roots(control)
    roots["repo"] = dataclasses.replace(roots["repo"], base_branch="develop")
    _declare_i4_unconditional(control)
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)
    summaries: list[str] = []

    def capture_gate(_name: str, summary: str, **_kwargs) -> GateOutcome:
        summaries.append(summary)
        return GateOutcome(implement_workflow.GATE, True, "test")

    monkeypatch.setattr(implement_workflow, "decide", capture_gate)

    code = implement_workflow.run(task_prompt_path=prompt, **roots, approve_all=True)

    assert code == 0
    assert len(summaries) == 1
    prompt_rel = "docs/implementation-results/03-E4.1/03-E4.1-prompt.md"
    # develop contains g.txt while main does not; the gate summary must use the
    # configured base just as the PR record does, so it must not report g.txt.
    assert "g.txt" not in summaries[0]
    assert worktree == (tmp_path / "03-E4.1").resolve()
    # The worktree branches from develop: the committed prompt and I7's uncommitted tick
    # are the only differences (the tick stays uncommitted; I6 commits it in a real run).
    assert git.changed_files(worktree, "develop") == [prompt_rel, ROADMAP_REL]
    # state.pr.changed_files and I4's base_ref both measure against develop.
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert state.pr.get("changed_files") == [prompt_rel, ROADMAP_REL]
    arch = next(s for s in recorder.specs if s.name == "update-architecture")
    assert arch.variables == ["03-E4.1", "develop"]


# --------------------------------------------------------------------------- #
# Preflight (retained still-running guard; fail-closed branch setup)
# --------------------------------------------------------------------------- #


def test_agents_are_reloaded_against_the_located_worktree(
    tmp_path: Path, monkeypatch
) -> None:
    control, worktree, prompt = _located_layout(tmp_path)
    load_roots: list[Path] = []

    def record_load(_aidt: Path, repo_root: Path, **_kwargs):
        load_roots.append(repo_root)
        return dict(_AGENTS), []

    _patch_load_all(monkeypatch, record_load)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    # Config validates against the control root first, then agents reload for the worktree.
    assert load_roots == [control.resolve(), worktree]
    assert recorder.repo_roots[0] == worktree


def test_missing_prompt_is_usage_error(tmp_path: Path, monkeypatch) -> None:
    control, _prompt = _layout(tmp_path)
    _patch(monkeypatch)
    code = implement_workflow.run(
        task_prompt_path=control / "docs" / "implementation-results" / "03-E4.1" / "nope.md",
        **_roots(control),
    )
    assert code == 2


def test_relative_prompt_resolves_inside_the_worktree(
    tmp_path: Path, monkeypatch
) -> None:
    """A relative argument is a repo-relative subpath of the worktree, not the control root."""
    control, worktree, _prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=Path("docs/implementation-results/03-E4.1/03-E4.1-prompt.md"),
        **_roots(control),
        approve_all=True,
    )

    assert code == 0
    assert recorder.specs[0].variables == ["docs/implementation-results/03-E4.1/03-E4.1-prompt.md"]
    assert recorder.repo_roots[0] == worktree


def test_config_error_wins_over_missing_worktree(tmp_path: Path, monkeypatch) -> None:
    """Config validation stays pre-locate, so bad config is exit 2, not exit 4."""
    control, _prompt = _layout(tmp_path)  # no task worktree
    issue = Issue(ERROR, "config", "bad config")
    _patch_load_all(monkeypatch, lambda aidt, repo, **_kwargs: ({}, [issue]))
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=(
            control / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md"
        ),
        **_roots(control),
    )

    assert code == 2
    assert recorder.names == []


def test_reloaded_worktree_config_error_is_usage_error(
    tmp_path: Path, monkeypatch
) -> None:
    control, worktree, prompt = _located_layout(tmp_path)
    calls: list[Path] = []

    def load_for_root(_aidt: Path, repo_root: Path, **_kwargs):
        calls.append(repo_root)
        if repo_root == worktree:
            return {}, [Issue(ERROR, "config", "bad config in task worktree")]
        return {}, []

    _patch_load_all(monkeypatch, load_for_root)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 2
    assert calls == [control.resolve(), worktree]
    assert recorder.names == []
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []


def test_relative_prompt_cannot_escape_the_task_worktree(
    tmp_path: Path, monkeypatch
) -> None:
    control, _worktree, _prompt = _located_layout(tmp_path)
    escaped = tmp_path / "escaped" / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md"
    escaped.parent.mkdir(parents=True)
    escaped.write_text("outside the worktree\n", encoding="utf-8")
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=Path("../escaped/docs/implementation-results/03-E4.1/03-E4.1-prompt.md"),
        **_roots(control),
        approve_all=True,
    )

    assert code == 2
    assert recorder.names == []
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []


def test_located_worktree_missing_prompt_is_usage_error(
    tmp_path: Path, monkeypatch
) -> None:
    _bare, control = _make_bare_with_control(tmp_path)
    worktree = git.add_worktree(control, "03-E4.1")
    assert worktree is not None  # located, but the prompt was never committed there
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=Path("docs/implementation-results/03-E4.1/03-E4.1-prompt.md"),
        **_roots(control),
    )

    assert code == 2
    assert recorder.names == []


def test_located_worktree_missing_prompt_is_usage_error_in_dry_run(
    tmp_path: Path, monkeypatch
) -> None:
    _bare, control = _make_bare_with_control(tmp_path)
    assert git.add_worktree(control, "03-E4.1") is not None
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=Path("docs/implementation-results/03-E4.1/03-E4.1-prompt.md"),
        **_roots(control),
        dry_run=True,
    )

    # A located worktree still refuses in dry-run; only the absent-worktree case suspends
    # the existence check.
    assert code == 2
    assert recorder.names == []


def test_running_run_is_refused_without_resume(tmp_path: Path, monkeypatch) -> None:
    control, prompt = _layout(tmp_path)
    _patch(monkeypatch)
    runs_root = _runs_root(control)
    create_run(runs_root, control, "implement", label="03-E4.1", branch="03-E4.1")
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(task_prompt_path=prompt, **_roots(control))

    assert code == 4
    assert recorder.names == []
    assert not (tmp_path / "03-E4.1").exists()
    # No second run state was written.
    assert len(list(_runs_root(control).iterdir())) == 1


def test_missing_worktree_is_refused_with_the_command(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    control, prompt = _layout(tmp_path)  # no task worktree
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 4
    assert recorder.names == []
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []
    command = (
        f"git -C {tmp_path / 'main'} worktree add -b 03-E4.1 "
        f"{tmp_path / '03-E4.1'} main"
    )
    assert command in capsys.readouterr().err


def test_unknown_from_stage_is_usage_error_before_worktree(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """F1 (PR #49 review follow-up): a typo'd ``--from`` refuses with exit 2 and
    leaves behind neither a worktree nor a run directory — the same fail-closed
    contract as the malformed-pattern refusal."""
    control, prompt = _layout(tmp_path)
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), from_stage="bogus"
    )

    assert code == 2
    assert recorder.names == []
    assert not (tmp_path / "03-E4.1").exists()
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []
    err = capsys.readouterr().err
    assert "unknown stage `bogus`" in err
    assert "impliment-task" in err  # the message lists the expected stage names


# --------------------------------------------------------------------------- #
# 06-M1.4: the shared ladder's rungs keep implement's interleave order
# --------------------------------------------------------------------------- #


def test_a_config_error_refuses_before_a_bad_parallel_group(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Config rung -> E4.4 groups -> stage list: the config ERROR still wins.

    ``run_preflight`` stops after the config refusal, so implement's own
    ``validate_parallel_groups`` call is never reached with a config that did not resolve.
    """
    control, prompt = _layout(tmp_path)
    _write_config(
        control,
        "schema_version: 1\n"
        "unexpected_key: true\n"
        "workflows:\n"
        "  implement:\n"
        "    parallel_groups:\n"
        "      - [test, nonesuch]\n",
    )
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), dry_run=True
    )

    assert code == 2
    err = capsys.readouterr().err
    assert "unknown key" in err
    assert "parallel_groups" not in err
    assert recorder.names == []


def test_a_bad_parallel_group_refuses_before_a_bad_stage_list(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """E4.4's groups check sits between the config and stage-list rungs, unchanged."""
    control, prompt = _layout(tmp_path)
    _write_config(
        control,
        "schema_version: 1\n"
        "workflows:\n"
        "  implement:\n"
        "    parallel_groups:\n"
        "      - [test, nonesuch]\n"
        "    stages: []\n",
    )
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), dry_run=True
    )

    assert code == 2
    err = capsys.readouterr().err
    assert "workflows.implement.parallel_groups" in err
    assert "nonesuch" in err
    assert "core stage" not in err
    assert recorder.names == []


# --------------------------------------------------------------------------- #
# Prompt cleanliness
# --------------------------------------------------------------------------- #


def test_impliment_prompt_has_no_agent_branch_setup() -> None:
    text = (ToolkitPaths.resolve().prompts_dir / "impliment-task.md").read_text(
        encoding="utf-8"
    )
    assert "git checkout -b" not in text
    assert "git switch -c" not in text
    assert "git branch --list" not in text
    assert "git ls-remote" not in text
    assert "### Branch setup (do this first" not in text
    # The one-line pointer that AIDT owns it stays.
    assert "AIDT owns branch setup" in text


# --------------------------------------------------------------------------- #
# 07-C8 / §17 Z59: an unanswered owner decision is a preflight refusal
# --------------------------------------------------------------------------- #


def test_an_open_decisions_section_is_refused_before_any_stage(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Z59: the section's presence is exit 2, before a run record or any stage.

    The C5.2 stop this prevents: the implementer read the prompt, found two decisions its
    author had routed to "ask, never guess", and correctly produced nothing — 15 minutes of
    agent time and a duplicated tester run to learn what the preflight can refuse in
    milliseconds. The owner answers by moving the decision into `Requirements` and deleting
    the section, so no "answered" vocabulary exists for this check to misread.
    """
    control, _worktree, prompt = _located_layout(tmp_path)
    prompt.write_text(
        "# Implement E4.1\n\n"
        "## Open decisions (blocking)\n"
        "1. Does a `script` step's undeclared `cwd` default, or is it required?\n",
        encoding="utf-8",
    )
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(task_prompt_path=prompt, **_roots(control))

    assert code == 2
    assert recorder.names == []
    assert implement_workflow.list_runs(_runs_root(control)) == []
    err = capsys.readouterr().err
    assert "unanswered owner decisions" in err
    assert "Open decisions (blocking)" in err
    assert "--from test" not in err  # a prompt defect, not a resume hint


def test_the_open_decisions_heading_is_matched_at_any_level_and_case(
    tmp_path: Path,
) -> None:
    """Z59: the heading, not its text, is the refusal — so level and case must not matter."""
    path = tmp_path / "03-E4.1-prompt.md"
    for heading in (
        "# Open decisions (blocking)",
        "### open decisions (BLOCKING)",
        "###### Open decisions (blocking)",
    ):
        path.write_text(f"# Task\n\n{heading}\n\n1. Which?\n", encoding="utf-8")
        assert implement_workflow._has_open_decisions(path), heading


def test_an_answered_decisions_section_is_not_the_refusal(tmp_path: Path) -> None:
    """Z59: the answered form and a prose mention both load — the check is not a keyword ban.

    The answered heading 07-C5.2 actually carries is `Owner decisions (settled …)`, and a
    prompt may legitimately *discuss* the section it removed; both must pass, or the refusal
    would punish the fix.
    """
    path = tmp_path / "03-E4.1-prompt.md"
    path.write_text(
        "# Task\n\n"
        "## Owner decisions (settled by the task owner on 2026-12-04)\n\n"
        "1. `cwd:` is required at load (exit 2).\n\n"
        "The prompt used to carry an `Open decisions (blocking)` section; it is answered.\n",
        encoding="utf-8",
    )
    assert not implement_workflow._has_open_decisions(path)
