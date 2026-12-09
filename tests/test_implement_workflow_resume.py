"""Implement workflow: resume and `--from`.

Skipping succeeded stages, forcing a rerun, a declined resume, the recorded-fail
re-read and the dry-run's untouched run tree.

Split out of ``tests/test_implement_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

from pathlib import Path

from aidw.state import (
    BLOCKED,
    FAILED,
    SUCCEEDED,
    StageRecord,
    create_run,
    run_dir,
    save,
)
from aidw.workflows import implement as implement_workflow

from implement_workflow_harness import (
    DEFAULT_ORDER,
    _FAIL_REPORT,
    _GateEvidenceStages,
    _PASS_REPORT,
    _Recorder,
    _VerdictStages,
    _declare_i4_unconditional,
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


def test_dry_run_with_or_without_resume_preserves_existing_runs(
    tmp_path: Path, monkeypatch
) -> None:
    """W1.2: dry runs do not become a resume target or mutate a real run."""
    control, prompt = _layout(tmp_path)
    _patch(monkeypatch)
    monkeypatch.setattr(implement_workflow, "run_stage", _Recorder())
    roots = _roots(control)

    assert implement_workflow.run(task_prompt_path=prompt, **roots, dry_run=True) == 0
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []

    existing = create_run(runs_root, control, "implement", label="real", branch="03-E4.1")
    existing.status = SUCCEEDED
    save(run_dir(runs_root, existing.run_id), existing)
    before = {
        path.relative_to(runs_root): path.read_bytes()
        for path in runs_root.rglob("*")
        if path.is_file()
    }

    assert (
        implement_workflow.run(
            task_prompt_path=prompt, **roots, dry_run=True, resume=True
        )
        == 0
    )
    after = {
        path.relative_to(runs_root): path.read_bytes()
        for path in runs_root.rglob("*")
        if path.is_file()
    }
    assert after == before


def test_from_test_reruns_i2_and_can_clear_a_recorded_fail(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 5: ``--from test`` is the explicit re-test route, unlike plain resume."""
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    recorder = _VerdictStages(_FAIL_REPORT)
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    first = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )
    assert first == 3
    recorder.test_out = _PASS_REPORT

    second = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        resume=True,
        from_stage="test",
        approve_all=True,
    )

    assert second == 0
    assert recorder.names.count("test") == 2
    # The second invocation starts at I2: I1 was already succeeded, while every later
    # stage (including I6) is eligible to run after the new verdict is read.
    second_test = recorder.names.index("test", recorder.names.index("test") + 1)
    assert "impliment-task" not in recorder.names[second_test:]
    assert recorder.names[-1] == "pr"
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert state.status == SUCCEEDED
    assert state.pr["test_verdict"] == "Pass"


def test_a_resumed_run_re_reads_the_recorded_fail_and_stops_again(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 5: the recorded verdict decides, so a plain `--resume` repeats the stop.

    Every pre-PR stage is already `SUCCEEDED`, I2 included, so nothing re-runs: the gate
    re-reads the recorded `out.txt` and stops identically. That repeat-stop is the intended
    resume semantics — the message must say so and name the re-test path.
    """
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    runs_dir = _runs_root(control)
    state = create_run(
        runs_dir, control, "implement", label="03-E4.1", branch="03-E4.1"
    )
    directory = run_dir(runs_dir, state.run_id)
    stages = directory / "stages"
    stages.mkdir(parents=True, exist_ok=True)
    out = stages / "test.out.txt"
    out.write_text(_FAIL_REPORT, encoding="utf-8")
    for name in DEFAULT_ORDER[:-1]:
        state.record_stage(
            StageRecord(
                name=name,
                agent="tester",
                model="m",
                status=SUCCEEDED,
                artifacts={"out": str(out)} if name == "test" else {},
            )
        )
    state.status = BLOCKED
    save(directory, state)

    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        resume=True,
        approve_all=True,
    )

    assert code == 3
    assert recorder.names == []  # nothing re-ran: I2 is skipped and its verdict re-read
    state = implement_workflow.list_runs(runs_dir)[-1]
    assert state.status == BLOCKED
    assert state.pr["test_failing_criteria"] == ["AC-1", "AC-3"]
    err = capsys.readouterr().err
    assert "AC-1, AC-3" in err
    assert "--from test" in err


def test_a_resumed_run_with_a_lost_out_txt_fails_closed(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 5: a resumed run can carry a `SUCCEEDED` test record whose out.txt is absent."""
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    runs_dir = _runs_root(control)
    state = create_run(
        runs_dir, control, "implement", label="03-E4.1", branch="03-E4.1"
    )
    directory = run_dir(runs_dir, state.run_id)
    # The artifact path is recorded but the file was never written / has been removed.
    lost = directory / "stages" / "test.out.txt"
    for name in DEFAULT_ORDER[:-1]:
        state.record_stage(
            StageRecord(
                name=name,
                agent="tester",
                model="m",
                status=SUCCEEDED,
                artifacts={"out": str(lost)} if name == "test" else {},
            )
        )
    state.status = BLOCKED
    save(directory, state)

    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        resume=True,
        approve_all=True,
    )

    assert code == 3
    assert recorder.names == []
    assert "pr" not in recorder.names
    state = implement_workflow.list_runs(runs_dir)[-1]
    assert state.status == BLOCKED
    assert state.pr["test_verdict"] is None
    err = capsys.readouterr().err
    assert "no readable out.txt" in err
    assert "--from test" in err


def test_resume_skips_succeeded_stages(tmp_path: Path, monkeypatch) -> None:
    control, _worktree, prompt = _located_layout(tmp_path)
    _declare_i4_unconditional(control)
    _patch(monkeypatch)
    runs_dir = _runs_root(control)

    state = create_run(
        runs_dir,
        control,
        "implement",
        label="03-E4.1",
        task={"phase": "03", "task": "E4.1"},
        branch="03-E4.1",
    )
    directory = run_dir(runs_dir, state.run_id)
    state.record_stage(
        StageRecord(name="impliment-task", agent="implementer", model="m", status=SUCCEEDED)
    )
    state.record_stage(
        StageRecord(
            name="test", agent="tester", model="m", status=FAILED, error="boom"
        )
    )
    state.status = FAILED
    save(directory, state)

    recorder = _GateEvidenceStages()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        resume=True,
        approve_all=True,
    )

    assert code == 0
    assert "impliment-task" not in recorder.names
    assert recorder.names == [
        "test",
        "update-traceability",
        "update-architecture",
        "record-implementation-results",
        "summarize-implementation-results",
        "write-integration-test-guide",
        "update-roadmap",
        "pr",
    ]


def test_from_forces_rerun(tmp_path: Path, monkeypatch) -> None:
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    runs_dir = _runs_root(control)

    state = create_run(
        runs_dir, control, "implement", label="03-E4.1", branch="03-E4.1"
    )
    directory = run_dir(runs_dir, state.run_id)
    for name in ("impliment-task", "test", "update-traceability"):
        state.record_stage(
            StageRecord(name=name, agent="implementer", model="m", status=SUCCEEDED)
        )
    save(directory, state)

    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        resume=True,
        from_stage="test",
        approve_all=True,
    )

    assert code == 0
    assert recorder.names[0] == "test"
    assert "impliment-task" not in recorder.names


def _seed_a_failed_i1_run(control: Path) -> Path:
    """A run whose I1 is ``failed`` and whose work is already in the tree (X6.1)."""
    runs_dir = _runs_root(control)
    state = create_run(
        runs_dir, control, "implement", label="03-E4.1", branch="03-E4.1"
    )
    directory = run_dir(runs_dir, state.run_id)
    state.record_stage(
        StageRecord(
            name="impliment-task",
            agent="implementer",
            model="m",
            status=FAILED,
            error="the implementation stage reported success but changed nothing",
        )
    )
    state.status = FAILED
    state.resume = {"next_stage": "impliment-task"}
    save(directory, state)
    return directory


def test_resume_from_test_skips_a_failed_i1(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """X6.1 / Z103 decision 1: the hinted route reaches I2 from a failed I1.

    The state both stop messages describe: I1 is `failed` and the work is already in the
    tree, so a plain `--resume` re-runs it and re-fails the Z59 postcondition. On a resume
    `--from test` starts at I2, so I1 is `[skipped]` and the run reaches I2 — and the skip
    records nothing, leaving I1's one historical `failed` record in place.
    """
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    directory = _seed_a_failed_i1_run(control)
    runs_dir = _runs_root(control)

    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        resume=True,
        from_stage="test",
        approve_all=True,
    )

    assert code == 0
    assert recorder.names[0] == "test"
    assert "impliment-task" not in recorder.names
    assert "stage:  I1 impliment-task [skipped]" in capsys.readouterr().out
    resumed = implement_workflow.list_runs(runs_dir)[-1]
    assert resumed.run_id == directory.name
    i1_records = [
        record for record in resumed.stages if record.name == "impliment-task"
    ]
    assert len(i1_records) == 1
    assert i1_records[0].status == FAILED


def test_a_fresh_from_test_still_runs_a_failed_i1(
    tmp_path: Path, monkeypatch
) -> None:
    """X6.1 / Z103 decision 2: the skip-before rule is resume-only.

    Without `--resume` a `--from test` forces only the named stage onward, so an earlier
    stage whose record is not `SUCCEEDED` still runs — naming a later stage never silently
    drops the implementation stage without a recorded failure.
    """
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    _seed_a_failed_i1_run(control)

    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        from_stage="test",
        approve_all=True,
    )

    assert code == 0
    assert recorder.names[0] == "impliment-task"
    assert "test" in recorder.names[recorder.names.index("impliment-task") + 1 :]


def test_resume_declined_leaves_no_worktree(tmp_path: Path, monkeypatch, capsys) -> None:
    """F2 (PR #49 review follow-up): declining the ``--resume`` confirmation
    must leave no worktree behind — the confirm happens before branch setup,
    so a refusal creates neither worktree nor run state (same fail-closed
    contract as the still-running guard)."""
    control, prompt = _layout(tmp_path)
    _patch(monkeypatch)
    runs_dir = _runs_root(control)
    state = create_run(
        runs_dir, control, "implement", label="03-E4.1", branch="03-E4.1"
    )
    directory = run_dir(runs_dir, state.run_id)
    state.record_stage(
        StageRecord(name="impliment-task", agent="implementer", model="m", status=SUCCEEDED)
    )
    state.status = FAILED
    save(directory, state)

    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)
    # Non-interactive stdin would auto-confirm, so fake the explicit "no".
    monkeypatch.setattr(implement_workflow, "_confirm_resume", lambda assume_yes: False)

    code = implement_workflow.run(task_prompt_path=prompt, **_roots(control), resume=True)

    assert code == 4
    assert recorder.names == []
    # Decline creates nothing: no sibling worktree in the workspace root.
    assert not (tmp_path / "03-E4.1").exists()
    # Exactly the pre-existing run state; no new run was written.
    assert len(list(_runs_root(control).iterdir())) == 1
    err = capsys.readouterr().err
    assert "resume declined." in err


def test_a_repo_added_stage_before_i6_skips_on_resume(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 8: resume skips it exactly as a core stage that already succeeded."""
    control, worktree, prompt = _located_layout(tmp_path)
    _write_config(control, _declared_stages(_stages_with_repo_added(2)))
    _write_repo_added_prompt(control, worktree)
    _patch_with_agents(monkeypatch)
    runs_dir = _runs_root(control)
    state = create_run(
        runs_dir, control, "implement", label="03-E4.1", branch="03-E4.1"
    )
    directory = run_dir(runs_dir, state.run_id)
    for name in ("impliment-task", "X9"):
        state.record_stage(
            StageRecord(name=name, agent="implementer", model="m", status=SUCCEEDED)
        )
    save(directory, state)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), resume=True, approve_all=True
    )

    assert code == 0
    assert recorder.names[0] == "test"
    assert "X9" not in recorder.names
    assert "impliment-task" not in recorder.names
