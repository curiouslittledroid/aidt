"""Implement workflow: the post-PR stages and the generic stage outcomes.

The summary and integration-test-guide stages dispatched on the recorder agent,
the changed-files listing, and the failure/gate-denied exit codes.

Split out of ``tests/test_implement_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import subprocess
from pathlib import Path

from aidw import git
from aidw.paths import ToolkitPaths
from aidw.state import (
    FAILED,
)
from aidw.workflows import implement as implement_workflow

from implement_workflow_harness import (
    _Recorder,
    _init_repo,
    _located_layout,
    _patch,
    _roots,
    _runs_root,
)


def test_full_run_dispatches_the_summary_stage_on_the_recorder_agent(
    tmp_path: Path, monkeypatch
) -> None:
    """X1.1: I8 is planned and dispatched between I5 and I7 on the ``recorder`` agent.

    A fake-stage run with no Pi: the plan comes from the registry, so this is the
    workflow's own dispatch. It pins the position (immediately after I5's record stage,
    before the tick), the agent, the single ``{branch}`` variable, the resolved prompt and
    the absence of a run-time condition — I8 runs unconditionally, unlike I7.
    """
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    # Immediately after I5's record stage and before the tick / the PR stage. (The tick
    # itself is withheld here because this fake records no gate evidence — H3.2.)
    assert (
        recorder.names.index("summarize-implementation-results")
        == recorder.names.index("record-implementation-results") + 1
    )
    assert recorder.names.index("summarize-implementation-results") < recorder.names.index(
        "pr"
    )
    spec = next(
        item
        for item in recorder.specs
        if item.name == "summarize-implementation-results"
    )
    assert (spec.id, spec.agent_id, spec.variables, spec.when) == (
        "I8",
        "recorder",
        ["03-E4.1"],
        "",
    )
    assert spec.prompt.name == "summarize-implementation-results.md"
    assert spec.prompt.parent == ToolkitPaths.resolve().prompts_dir


def test_full_run_dispatches_the_integration_test_guide_on_the_recorder_agent(
    tmp_path: Path, monkeypatch
) -> None:
    """X1.2: I9 is planned and dispatched between I8 and the tick, on ``recorder``.

    A fake-stage run with no Pi, exactly the X1.1 I8 test's shape: the plan comes from the
    registry, so this pins the real dispatch — its position immediately after the summary,
    before the tick / PR stage, its agent, its single ``{branch}`` variable, its resolved
    prompt and the absence of a run-time condition (I9 is unconditional, unlike I7).
    """
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert (
        recorder.names.index("write-integration-test-guide")
        == recorder.names.index("summarize-implementation-results") + 1
    )
    assert recorder.names.index("write-integration-test-guide") < recorder.names.index(
        "pr"
    )
    spec = next(
        item
        for item in recorder.specs
        if item.name == "write-integration-test-guide"
    )
    assert (spec.id, spec.agent_id, spec.variables, spec.when) == (
        "I9",
        "recorder",
        ["03-E4.1"],
        "",
    )
    assert spec.prompt.name == "write-integration-test-guide.md"
    assert spec.prompt.parent == ToolkitPaths.resolve().prompts_dir


def test_stage_failure_returns_one(tmp_path: Path, monkeypatch) -> None:
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    monkeypatch.setattr(implement_workflow, "run_stage", _Recorder(fail={"test"}))

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        approve_all=True,
    )

    assert code == 1
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert state.status == FAILED


def test_gate_denied_returns_blocked(tmp_path: Path, monkeypatch) -> None:
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    # No --yes and a non-interactive session: the gate fails closed.
    code = implement_workflow.run(task_prompt_path=prompt, **_roots(control))

    assert code == 3
    # The PR stage must not have run after a denied gate.
    assert "pr" not in recorder.names


# --------------------------------------------------------------------------- #
# git.changed_files
# --------------------------------------------------------------------------- #


def test_changed_files_lists_branch_diff(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / "a.txt").write_text("a\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=tmp_path, check=True)
    subprocess.run(["git", "branch", "-M", "main"], cwd=tmp_path, check=True)
    subprocess.run(["git", "checkout", "-qb", "feature"], cwd=tmp_path, check=True)
    (tmp_path / "b.txt").write_text("b\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "b"], cwd=tmp_path, check=True)

    assert git.changed_files(tmp_path, "main") == ["b.txt"]
