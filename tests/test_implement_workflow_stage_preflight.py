"""Implement workflow: the stage-list and agent preflights, and repo-added stages.

Disabled core and repo-optional stages, the scheduling of a repo-added stage
(before and after I6, serial and parallel), and the missing-prompt/unknown-agent
refusals.

Split out of ``tests/test_implement_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

from pathlib import Path

import pytest

from aidw.state import (
    SUCCEEDED,
)
from aidw.workflows import implement as implement_workflow

from implement_workflow_harness import (
    DEFAULT_ORDER,
    IMPLEMENT_STAGE_IDS,
    REPO_ADDED_PROMPT,
    _GateEvidenceStages,
    _Recorder,
    _TrackingStages,
    _declared_implement_stages,
    _declared_stages,
    _layout,
    _located_layout,
    _patch,
    _patch_with_agents,
    _roots,
    _runs_root,
    _stages_with_repo_added,
    _write_config,
    _write_repo_added_prompt,
)


@pytest.mark.parametrize("dry_run", [False, True])
def test_a_disabled_core_stage_is_refused_before_any_side_effect(
    tmp_path: Path, monkeypatch, capsys, dry_run: bool
) -> None:
    """D12/D13: I5 (record-results) is core, so ``enabled: false`` is a config refusal."""
    control, prompt = _layout(tmp_path)
    _write_config(control, _declared_implement_stages({"I5"}))
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)
    roots = _roots(control)

    code = implement_workflow.run(
        task_prompt_path=prompt, **roots, dry_run=dry_run
    )

    assert code == 2
    err = capsys.readouterr().err
    assert "workflows.implement.stages" in err
    assert "I5" in err
    assert "core stage cannot be disabled" in err
    # Before any stage, run record or worktree — `--dry-run` included.
    assert recorder.names == []
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []
    assert not (roots["workspace"].workspace_root / "03-E4.1").exists()


def test_a_disabled_repo_optional_stage_passes_the_preflight(
    tmp_path: Path, monkeypatch
) -> None:
    """D13/E4.5b: I3 (traceability) is repo-optional, and disabling it means omitting it."""
    control, prompt = _layout(tmp_path)
    _write_config(control, _declared_implement_stages({"I3"}))
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), dry_run=True
    )

    assert code == 0
    # E4.5b req 2: `enabled: false` is honoured by omission, never warned about.
    assert recorder.names == [
        name for name in DEFAULT_ORDER if name != "update-traceability"
    ]


def test_a_trailing_repo_added_stage_is_planned_after_i6(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 8: the pr split still targets I6; a trailing stage is not mistaken for it."""
    control, prompt = _layout(tmp_path)
    _write_config(control, _declared_stages(_stages_with_repo_added(len(IMPLEMENT_STAGE_IDS))))
    _write_repo_added_prompt(control)
    _patch_with_agents(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), dry_run=True
    )

    assert code == 0
    assert recorder.names == [*DEFAULT_ORDER, "X9"]
    out = capsys.readouterr().out
    # Both id and name are the declared id (§3.5: a repo-added stage declares no name).
    assert "X9 X9 [succeeded] (planned)" in out


def test_a_trailing_repo_added_stage_runs_after_i6(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 8: declared order — I6, then the trailing stage; the PR record stays on I6."""
    control, worktree, prompt = _located_layout(tmp_path)
    _write_config(
        control, _declared_stages(_stages_with_repo_added(len(IMPLEMENT_STAGE_IDS)))
    )
    _write_repo_added_prompt(control, worktree)
    _patch_with_agents(monkeypatch)
    recorder = _GateEvidenceStages()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert recorder.names == [*DEFAULT_ORDER, "X9"]
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert state.status == SUCCEEDED
    # `_record_pr` read I6's output, not the trailing stage's.
    assert state.pr.get("number") == 42


def test_a_denied_gate_stops_before_a_trailing_repo_added_stage(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 8: a denied gate (exit 3) stops before anything declared after I6 runs."""
    control, worktree, prompt = _located_layout(tmp_path)
    _write_config(
        control, _declared_stages(_stages_with_repo_added(len(IMPLEMENT_STAGE_IDS)))
    )
    _write_repo_added_prompt(control, worktree)
    _patch_with_agents(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    # No --yes and a non-interactive session: the gate fails closed.
    code = implement_workflow.run(task_prompt_path=prompt, **_roots(control))

    assert code == 3
    assert "pr" not in recorder.names
    assert "X9" not in recorder.names


def test_a_failed_i6_stops_before_a_trailing_repo_added_stage(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 8: a failed I6 (exit 1) stops too, exactly as without a trailing stage."""
    control, worktree, prompt = _located_layout(tmp_path)
    _write_config(
        control, _declared_stages(_stages_with_repo_added(len(IMPLEMENT_STAGE_IDS)))
    )
    _write_repo_added_prompt(control, worktree)
    _patch_with_agents(monkeypatch)
    monkeypatch.setattr(
        implement_workflow, "run_stage", _Recorder(fail={"pr"})
    )

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 1


def test_a_repo_added_stage_before_i6_is_scheduled_in_declared_order(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 8: a pre-I6 repo-added stage runs at its full-plan position, serially."""
    control, worktree, prompt = _located_layout(tmp_path)
    _write_config(control, _declared_stages(_stages_with_repo_added(2)))
    _write_repo_added_prompt(control, worktree)
    _patch_with_agents(monkeypatch)
    recorder = _GateEvidenceStages()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert recorder.names == [
        "impliment-task",
        "test",
        "X9",
        "update-traceability",
        "update-architecture",
        "record-implementation-results",
        "summarize-implementation-results",
        "write-integration-test-guide",
        "update-roadmap",
        "pr",
    ]


def test_a_repo_added_stage_before_i6_is_scheduled_in_parallel_mode(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 8: ``--parallel`` covers the repo-added stage at its full-plan position."""
    control, worktree, prompt = _located_layout(tmp_path)
    _write_config(control, _declared_stages(_stages_with_repo_added(2)))
    _write_repo_added_prompt(control, worktree)
    _patch_with_agents(monkeypatch)
    recorder = _TrackingStages()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        approve_all=True,
        parallel=True,
    )

    assert code == 0
    assert recorder.max_active >= 2
    # The default pair overlaps at I2's position; X9 keeps its declared slot after them.
    assert set(recorder.names[:3]) == {"impliment-task", "test", "update-architecture"}
    assert recorder.names[3:] == [
        "X9",
        "update-traceability",
        "record-implementation-results",
        "summarize-implementation-results",
        "write-integration-test-guide",
        "update-roadmap",
        "pr",
    ]


def test_from_a_disabled_repo_optional_stage_keeps_the_run_coherent(
    tmp_path: Path, monkeypatch
) -> None:
    """A ``--from`` naming a stage the declared list dropped must not crash the run.

    ``--from`` is validated against the registry names before the locate (it is a *name*
    check), so a repo-optional stage the repo disabled passes validation but is absent from
    the run-path plan. There is no position to re-run from, so every stage keeps its own
    succeeded-skip decision — never a ``StopIteration`` traceback out of ``run()``.
    """
    control, _worktree, prompt = _located_layout(tmp_path)
    _write_config(control, _declared_implement_stages({"I3"}))
    _patch(monkeypatch)
    recorder = _GateEvidenceStages()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        from_stage="update-traceability",
        approve_all=True,
    )

    assert code == 0
    assert recorder.names == [
        name for name in DEFAULT_ORDER if name != "update-traceability"
    ]


def test_a_repo_added_stage_with_a_missing_prompt_is_refused(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 5: an unresolvable declared prompt is a config refusal, never a traceback."""
    control, prompt = _layout(tmp_path)
    _write_config(control, _declared_stages(_stages_with_repo_added(2)))
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), dry_run=True
    )

    assert code == 2
    err = capsys.readouterr().err
    assert "workflows.implement.stages" in err
    assert "`X9`" in err
    assert "prompt does not resolve" in err
    assert recorder.names == []


def test_named_missing_agent_config_dir_refuses_before_worktree_lookup(
    tmp_path: Path, capsys
) -> None:
    """E4.6: a named global override is an exit-2 preflight error, not a fallback."""
    control, prompt = _layout(tmp_path)
    _write_config(
        control,
        "schema_version: 1\n"
        "paths:\n"
        "  agent_configs_dir: aidw/missing-agent-configs\n",
    )

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), dry_run=True
    )

    assert code == 2
    err = capsys.readouterr().err
    assert "agent-configs directory not found" in err
    assert str(control / "aidw" / "missing-agent-configs") in err
    # The refusal happens before the locate/run-state side effects.
    assert not (control.parent / "aidt-state" / "runs").exists()


def test_a_known_stage_with_an_unknown_agent_is_refused(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """E4.6 req 3: a known id's declared `agent` is existence-checked too.

    It becomes the plan's `agent_id`, so an unknown id must refuse exit 2 here rather than
    surface as `run_stage`'s `ValueError: unknown agent` traceback.
    """
    control, prompt = _layout(tmp_path)
    entries: list[dict[str, object]] = [
        {"id": stage_id} for stage_id in IMPLEMENT_STAGE_IDS
    ]
    entries[0]["agent"] = "no-such-agent"
    _write_config(control, _declared_stages(entries))
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), dry_run=True
    )

    assert code == 2
    err = capsys.readouterr().err
    assert "workflows.implement.stages" in err
    assert "`I1`" in err
    assert "unknown agent `no-such-agent`" in err
    assert recorder.names == []


def test_a_repo_added_stage_with_an_unknown_agent_is_refused(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 4/req 5: an unknown declared ``agent`` refuses here, not in ``run_stage``."""
    control, prompt = _layout(tmp_path)
    entries = _stages_with_repo_added(2)
    entries[2] = {"id": "X9", "agent": "no-such-agent", "prompt": REPO_ADDED_PROMPT}
    _write_config(control, _declared_stages(entries))
    _write_repo_added_prompt(control)
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), dry_run=True
    )

    assert code == 2
    err = capsys.readouterr().err
    assert "workflows.implement.stages" in err
    assert "`X9`" in err
    assert "unknown agent `no-such-agent`" in err
    assert recorder.names == []
