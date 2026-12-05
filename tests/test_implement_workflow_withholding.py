"""Implement workflow: I4's withholding and the `--from` forcing block (Z26/X3.1).

I4's default and declared `when_paths`, the recorded cost-control skip, the B41
replay, and the rule that a forced stage never computes the change set.

Split out of ``tests/test_implement_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

from pathlib import Path

from aidw.state import (
    BLOCKED,
    SKIP_REASON_KEY,
    SKIPPED,
    SUCCEEDED,
)
from aidw.workflows import implement as implement_workflow

from implement_workflow_harness import (
    IMPLEMENT_STAGE_IDS,
    REPO_ADDED_PROMPT,
    ROADMAP_REL,
    _B41_FAIL_REPORT,
    _GateEvidenceStages,
    _Recorder,
    _VerdictStages,
    _assert_path_stage_withheld,
    _declared_implement_stages_with_i4_when_paths,
    _evidence_tree,
    _located_layout,
    _patch,
    _patch_with_agents,
    _roots,
    _runs_root,
    _stage_record,
    _write_config,
    _write_repo_added_prompt,
)


def test_i4_default_skips_an_unrelated_change_and_records_a_cost_control_skip(
    tmp_path: Path, monkeypatch
) -> None:
    """S1.2: the registry default skips I4 when architecture is untouched."""
    control, worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    recorder = _GateEvidenceStages()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert "update-architecture" not in recorder.names
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    record = _stage_record(state, "update-architecture")
    assert record.status == SKIPPED
    assert record.error is None
    assert "docs/architecture" in record.artifacts[SKIP_REASON_KEY]
    assert state.status == SUCCEEDED
    assert state.resume == {"next_stage": None}


def test_i4_default_runs_when_architecture_is_touched(
    tmp_path: Path, monkeypatch
) -> None:
    """S1.2: the literal D17 architecture prefix includes files below the directory."""
    control, worktree, prompt = _located_layout(tmp_path)
    architecture_file = worktree / "docs" / "architecture" / "ARCHITECTURE.md"
    architecture_file.parent.mkdir(parents=True)
    architecture_file.write_text("# architecture\n", encoding="utf-8")
    _patch(monkeypatch)
    recorder = _GateEvidenceStages()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert "update-architecture" in recorder.names
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert _stage_record(state, "update-architecture").status == SUCCEEDED


def test_i4_declared_diagram_input_replaces_default_and_runs_on_that_input(
    tmp_path: Path, monkeypatch
) -> None:
    """S1.2 proposed (b): a declared input prefix is sufficient to run I4."""
    control, worktree, prompt = _located_layout(tmp_path)
    _write_config(
        control,
        _declared_implement_stages_with_i4_when_paths(["docs/diagrams"]),
    )
    diagram = worktree / "docs" / "diagrams" / "system.mmd"
    diagram.parent.mkdir(parents=True)
    diagram.write_text("flowchart LR\n", encoding="utf-8")
    _patch(monkeypatch)
    recorder = _GateEvidenceStages()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert "update-architecture" in recorder.names
    spec = next(spec for spec in recorder.specs if spec.name == "update-architecture")
    assert spec.when_paths == ("docs/diagrams",)


def test_i4_explicit_empty_paths_runs_unconditionally(
    tmp_path: Path, monkeypatch
) -> None:
    """S1.2: explicit ``when_paths: []`` overrides the registry default."""
    control, _worktree, prompt = _located_layout(tmp_path)
    _write_config(control, _declared_implement_stages_with_i4_when_paths([]))
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert "update-architecture" in recorder.names
    spec = next(spec for spec in recorder.specs if spec.name == "update-architecture")
    assert spec.when_paths == ()


def test_i4_runs_when_the_change_set_cannot_be_resolved(
    tmp_path: Path, monkeypatch
) -> None:
    """S1.2 fail-closed rule: ``changed_paths() is None`` never withholds I4."""
    control, _worktree, prompt = _located_layout(tmp_path)
    _write_config(
        control,
        _declared_implement_stages_with_i4_when_paths(["docs/diagrams"]),
    )
    _patch(monkeypatch)
    monkeypatch.setattr(implement_workflow.git, "changed_paths", lambda repo, base: None)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert "update-architecture" in recorder.names


def test_i4_is_withheld_on_the_parallel_member_dispatch_path(
    tmp_path: Path, monkeypatch
) -> None:
    """S1.2: ``--parallel`` must apply the path condition before dispatching I4."""
    control, _worktree, prompt = _located_layout(tmp_path)
    _write_config(
        control,
        _declared_implement_stages_with_i4_when_paths(
            ["docs/diagrams"], parallel_group=["test", "update-architecture"]
        ),
    )
    _patch(monkeypatch)
    recorder = _GateEvidenceStages()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        approve_all=True,
        parallel=True,
    )

    assert code == 0
    assert "update-architecture" not in recorder.names
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert _stage_record(state, "update-architecture").status == SKIPPED


def test_the_b41_replay_withholds_i4_then_from_update_architecture_reaches_it(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Done-when: the blocked run's shape, then ``--resume --from update-architecture``.

    First run: the change set is the committed prompt and roadmap, so nothing touches
    ``docs/architecture``, I4 is recorded ``skipped`` and no agent is invoked for it; I2's
    in-scope ``docs:verify`` failure then withholds I6 (Q1.1's stop, exit 3), which is what
    left 04-B4.1 blocked twice. Second run: an explicit ``--from update-architecture`` wins
    over I4's own path token, so the stage runs and is recorded ``succeeded`` even though
    the change set still matches nothing. The recorded tester verdict is unchanged, so the
    PR stop repeats — I6 still never runs, and that is the Q1.1 rule, not this one.
    """
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    first = _VerdictStages(_B41_FAIL_REPORT)
    monkeypatch.setattr(implement_workflow, "run_stage", first)

    blocked = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert blocked == 3
    assert "update-architecture" not in first.names
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    _assert_path_stage_withheld(state, "update-architecture", "docs/architecture")
    assert state.stage("test").status == SUCCEEDED
    assert state.pr["test_verdict"] == "Fail"
    assert state.pr["test_failing_criteria"] == ["docs:verify"]
    assert state.status == BLOCKED

    # The operator's forward path: name the stage the path heuristic skipped.
    second = _VerdictStages(_B41_FAIL_REPORT)
    monkeypatch.setattr(implement_workflow, "run_stage", second)
    resumed = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        resume=True,
        from_stage="update-architecture",
        approve_all=True,
    )

    # I4 ran although the change set still touches nothing it watches.
    assert "update-architecture" in second.names
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    record = _stage_record(state, "update-architecture")
    assert record.status == SUCCEEDED
    assert SKIP_REASON_KEY not in record.artifacts
    # Earlier stages keep their own succeeded-skip decisions; I4 is the one forced.
    assert "impliment-task" not in second.names
    assert "test" not in second.names
    # Q1.1's verdict gate still decides: the recorded Fail withholds I6, and the stop names
    # the re-test path rather than pretending the forced stage cleared the criterion.
    assert resumed == 3
    assert "pr" not in second.names
    assert "--from test" in capsys.readouterr().err


def test_a_from_naming_another_stage_leaves_i4_withheld(
    tmp_path: Path, monkeypatch
) -> None:
    """Z26 is per-stage: forcing I3 must not force I4 as well."""
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    first = _VerdictStages(_B41_FAIL_REPORT)
    monkeypatch.setattr(implement_workflow, "run_stage", first)
    assert (
        implement_workflow.run(
            task_prompt_path=prompt, **_roots(control), approve_all=True
        )
        == 3
    )

    second = _VerdictStages(_B41_FAIL_REPORT)
    monkeypatch.setattr(implement_workflow, "run_stage", second)
    implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        resume=True,
        from_stage="update-traceability",
        approve_all=True,
    )

    assert "update-architecture" not in second.names
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    _assert_path_stage_withheld(state, "update-architecture", "docs/architecture")


def test_the_forced_stage_is_reached_on_the_parallel_dispatch_path(
    tmp_path: Path, monkeypatch
) -> None:
    """Requirement 3: the ``--parallel`` member filter identifies the named stage too.

    ``[test, update-architecture]`` is the default group, so this is the common path — a
    fix only in the serial ``execute()`` would leave the operator's instruction discarded
    exactly where 04-B4.1 hit it.
    """
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    first = _VerdictStages(_B41_FAIL_REPORT)
    monkeypatch.setattr(implement_workflow, "run_stage", first)
    assert (
        implement_workflow.run(
            task_prompt_path=prompt, **_roots(control), approve_all=True, parallel=True
        )
        == 3
    )
    assert "update-architecture" not in first.names

    second = _VerdictStages(_B41_FAIL_REPORT)
    monkeypatch.setattr(implement_workflow, "run_stage", second)
    resumed = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        resume=True,
        from_stage="update-architecture",
        approve_all=True,
        parallel=True,
    )

    assert resumed == 3
    assert second.names.count("update-architecture") == 1
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert _stage_record(state, "update-architecture").status == SUCCEEDED


def test_a_forced_stage_never_computes_the_change_set(
    tmp_path: Path, monkeypatch
) -> None:
    """Requirement 2: the forced decision short-circuits before the git spawns.

    An exploding ``change_set_paths`` proves the workflow returns "run" for the forced
    stage without reading the change set at all — the same "pure decision comes first"
    contract the undeclared-``when_paths`` path already has (#165). I3 is unconditional in
    this fixture, so I4 is the only stage that would have computed one.
    """
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    first = _VerdictStages(_B41_FAIL_REPORT)
    monkeypatch.setattr(implement_workflow, "run_stage", first)
    assert (
        implement_workflow.run(
            task_prompt_path=prompt, **_roots(control), approve_all=True
        )
        == 3
    )

    def _explode(*args, **kwargs):
        raise AssertionError("a forced stage must not compute the change set")

    monkeypatch.setattr(implement_workflow, "change_set_paths", _explode)
    second = _VerdictStages(_B41_FAIL_REPORT)
    monkeypatch.setattr(implement_workflow, "run_stage", second)
    implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        resume=True,
        from_stage="update-architecture",
        approve_all=True,
    )

    assert "update-architecture" in second.names


def test_from_update_roadmap_does_not_override_the_evidence_green_tick(
    tmp_path: Path, monkeypatch
) -> None:
    """The override is scoped to ``WHEN_PATHS_CHANGED``: H3.2's tick stays fail-closed.

    ``--from update-roadmap`` must not become a way to tick a box behind a red gate. The
    red ``suite`` evidence still withholds I7, exactly as a plain run does.
    """
    control, worktree, prompt = _located_layout(tmp_path)
    tree = _evidence_tree(worktree, exclude=(_runs_root(control).parent,))
    before = (worktree / ROADMAP_REL).read_text(encoding="utf-8")
    _patch(monkeypatch)
    recorder = _GateEvidenceStages(failing={"suite"}, tree=tree)
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        from_stage="update-roadmap",
        approve_all=True,
    )

    assert code == 0
    assert "update-roadmap" not in recorder.names
    assert (worktree / ROADMAP_REL).read_text(encoding="utf-8") == before
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    record = _stage_record(state, "update-roadmap")
    assert record.status == SKIPPED
    assert "suite" in record.artifacts[SKIP_REASON_KEY]


def test_a_repo_added_stage_shifting_the_plan_does_not_shift_which_stage_is_forced(
    tmp_path: Path, monkeypatch
) -> None:
    """Trap: forcing by the *registry* position would force the stage before I4.

    ``--from`` names a registry stage, but the plan may carry a repo-added stage before it
    (E4.5b), so the named stage's position moves. This fixture inserts ``X9`` between I2
    and I3, which makes the plan index of ``update-architecture`` one higher than its
    registry index — exactly the off-by-one that would force I3 instead. I3 declares a
    path set the change set does not touch, so a wrongly forced I3 runs while the correctly
    forced I4 also runs; only the correct identification withholds I3.
    """
    control, worktree, prompt = _located_layout(tmp_path)
    lines = ["schema_version: 1", "workflows:", "  implement:", "    stages:"]
    for stage_id in IMPLEMENT_STAGE_IDS:
        lines.append(f"      - id: {stage_id}")
        if stage_id == "I2":
            lines.append("      - id: X9")
            lines.append("        agent: implementer")
            lines.append(f"        prompt: {REPO_ADDED_PROMPT}")
        if stage_id == "I3":
            lines.append("        when_paths:")
            lines.append('          - "docs/traceability"')
    _write_config(control, "\n".join(lines) + "\n")
    _write_repo_added_prompt(control, worktree)
    _patch_with_agents(monkeypatch)
    recorder = _GateEvidenceStages()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        from_stage="update-architecture",
        approve_all=True,
    )

    assert code == 0
    # The named stage ran although the change set touches nothing it watches.
    assert "update-architecture" in recorder.names
    assert "X9" in recorder.names
    # ... and the stage occupying the registry's I4 position was not forced instead.
    assert "update-traceability" not in recorder.names
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert _stage_record(state, "update-architecture").status == SUCCEEDED
    _assert_path_stage_withheld(state, "update-traceability", "docs/traceability")
