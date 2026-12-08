"""Implement workflow: PR creation and the recorded roadmap tick.

The I6 PR stage's dispatch and withholding, I7's tick and its pinned no-op, and
the evidence-green rule that withholds it.

Split out of ``tests/test_implement_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

from pathlib import Path

import pytest

from aidw import discovery
from aidw.state import (
    BLOCKED,
    FAILED,
    SKIP_REASON_KEY,
    SKIPPED,
    SUCCEEDED,
    StageRecord,
    create_run,
    run_dir,
    save,
)
from aidw.workflows import implement as implement_workflow

from implement_workflow_harness import (
    DEFAULT_ORDER,
    ROADMAP_REL,
    _AGENTS,
    _FAIL_REPORT,
    _GateEvidenceStages,
    _NeighbourEditStages,
    _NoTickStages,
    _PASS_REPORT,
    _Recorder,
    _VerdictStages,
    _declared_implement_stages,
    _evidence_tree,
    _layout,
    _located_layout,
    _patch,
    _record_evidence,
    _roadmap_text,
    _roots,
    _runs_root,
    _stage_record,
    _tick_log,
    _write_config,
    _write_roadmap,
)


# --------------------------------------------------------------------------- #
# Execution, gates, resume
# --------------------------------------------------------------------------- #


def test_full_run_succeeds_and_records_pr(tmp_path: Path, monkeypatch, capsys) -> None:
    control, worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    monkeypatch.setattr(implement_workflow, "run_stage", _Recorder())

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        approve_all=True,
    )

    assert code == 0
    # 10-OB1.2 (docs/specs/run-observability.md §3.3, Z88(c)): the additive final status
    # line, bare for `succeeded` — the existing `implement workflow complete` line is
    # unchanged and precedes it.
    captured = capsys.readouterr()
    assert captured.out.splitlines()[-1] == "status: succeeded"
    assert sum(line.startswith("status: ") for line in captured.out.splitlines()) == 1
    runs = list(_runs_root(control).iterdir())
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert state.status == SUCCEEDED
    assert state.repo_root == str(worktree)
    assert state.gates and state.gates[-1].name == implement_workflow.GATE
    assert state.pr.get("number") == 42
    assert len(runs) == 1
    assert not (control / "aidt" / "runs").exists()


class _BlockedPrStages(_Recorder):
    """A fake I6 that succeeds but reports it stopped before opening the PR.

    The observed shape (``20261207T204536Z-10-OB1.2-implement``): a red gate makes the
    publisher obey ``prompts/pr.md``'s "if anything fails, stop and fix it before
    committing", and a stop is still a successful Pi turn — so the stage is `SUCCEEDED`
    with no PR URL anywhere in its transcript.
    """

    def __call__(self, spec, **kwargs):
        record = super().__call__(spec, **kwargs)
        if spec.name == "pr" and record.status == SUCCEEDED:
            Path(record.artifacts["out"]).write_text(
                "Blocked before commit/push/PR creation.\n", encoding="utf-8"
            )
        return record


def test_a_succeeded_pr_stage_that_records_no_pr_fails_the_run(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Z90: I6's postcondition is the recorded `pr.number`, not the stage's exit 0.

    Why: the live run the row records left `state.pr` with a verdict and no number, printed
    `implement workflow complete`, and the chain's `pr_number` token then had nothing to
    resolve — so a refusal this workflow observed was reported by the *next* step.
    """
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    monkeypatch.setattr(implement_workflow, "run_stage", _BlockedPrStages())

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 1
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    # The stage itself stays `SUCCEEDED` — that is exactly why the check exists.
    assert state.stage("pr").status == SUCCEEDED
    assert state.status == FAILED
    assert state.resume == {"next_stage": "pr"}
    assert state.pr.get(implement_workflow.PR_NUMBER_KEY) is None
    assert "url" not in state.pr
    err = capsys.readouterr().err
    assert "opened no pull request" in err
    assert "--from pr" in err


def test_pr_number_key_is_the_one_a_chain_reads() -> None:
    """Z90: the key the workflow writes and the key `pr_number` reads cannot drift."""
    assert implement_workflow.PR_NUMBER_KEY == discovery.PR_NUMBER_KEY


# --------------------------------------------------------------------------- #
# Q1.1: an in-scope tester `Fail` withholds I6 and opens no PR (docs/specs/04-workflows.md §8.2, docs/specs/08-decisions.md §17 Z10)
# --------------------------------------------------------------------------- #


def test_an_in_scope_fail_withholds_the_pr_and_records_the_criteria(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Done-when: I2 reports `Fail` in its message, so `pr` never runs and the run is BLOCKED.

    The stage itself stays `SUCCEEDED` (that is the whole point), the approve gate is never
    recorded, the criteria are recorded on `state.pr`, and the stop names both the criteria
    and the `--from test` re-test path — the forward path the resume rule requires.
    """
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    recorder = _VerdictStages(_FAIL_REPORT)
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 3
    captured = capsys.readouterr()
    # docs/specs/run-observability.md §3.3 (Z88(c)): a blocked run whose recorded tester
    # verdict is `Fail` is §3.2's `test-failed`, not the generic fallback.
    assert captured.out.splitlines()[-1] == "status: blocked (test-failed)"
    assert sum(line.startswith("status: ") for line in captured.out.splitlines()) == 1
    # I6 never runs, so no PR is opened — and the approve gate was never even offered.
    assert "pr" not in recorder.names
    # The roadmap scopes the stop to I6: the tick still ran (and stays uncommitted).
    assert "update-roadmap" in recorder.names
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert state.status == BLOCKED
    assert state.stage("test").status == SUCCEEDED
    assert state.pr["test_verdict"] == "Fail"
    assert state.pr["test_failing_criteria"] == ["AC-1", "AC-3"]
    assert [gate.name for gate in state.gates] == []

    err = captured.err
    assert "AC-1, AC-3" in err
    assert "--from test" in err
    assert "--resume" in err


def test_an_in_scope_fail_withholds_the_pr_on_the_parallel_dispatch_path(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 3: the post-pre-PR verdict gate also runs after ``--parallel`` dispatch."""
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    recorder = _VerdictStages(_FAIL_REPORT)
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        approve_all=True,
        parallel=True,
    )

    assert code == 3
    assert recorder.names.count("test") == 1
    assert "pr" not in recorder.names
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert state.status == BLOCKED
    assert state.stage("test").status == SUCCEEDED
    assert state.pr["test_verdict"] == "Fail"
    assert state.pr["test_failing_criteria"] == ["AC-1", "AC-3"]
    assert state.gates == []
    assert "--from test" in capsys.readouterr().err


def test_a_pass_verdict_proceeds_to_the_gate_and_dispatches_pr(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 6: `Pass` leaves the gate and I6 exactly as they were, and is recorded."""
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    recorder = _VerdictStages(_PASS_REPORT)
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert recorder.names[-1] == "pr"
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert state.status == SUCCEEDED
    assert state.pr["test_verdict"] == "Pass"
    assert implement_workflow.TEST_FAILING_CRITERIA_KEY not in state.pr
    assert state.gates[-1].name == implement_workflow.GATE
    assert state.pr.get("number") == 42


def test_a_pass_verdict_survives_an_out_of_scope_failure_in_the_report(
    tmp_path: Path, monkeypatch
) -> None:
    """Done-when: a pre-existing/out-of-scope `Result: Fail` never withholds a legitimate PR."""
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    report = (
        "Criterion: AC-1\n"
        "Result: Pass\n"
        "Scope: in-scope\n"
        "Evidence: uv run --frozen pytest tests/test_x.py\n"
        "Gap: None\n"
        "\n"
        "Criterion: pre-existing suite failure in an untouched package\n"
        "Result: Fail\n"
        "Scope: pre-existing\n"
        "Evidence: uv run --frozen pytest tests/test_untouched.py\n"
        "Gap: None\n"
        "\n"
        "Criterion: AC-2\n"
        "Result: Unverified\n"
        "Scope: out-of-scope\n"
        "Evidence: none\n"
        "Gap: no browser tooling\n"
        "\n"
        "Test verdict: Pass\n"
    )
    recorder = _VerdictStages(report)
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert "pr" in recorder.names
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert state.status == SUCCEEDED
    assert state.pr["test_verdict"] == "Pass"


@pytest.mark.parametrize(
    ("test_out", "reason"),
    [
        (None, "no readable out.txt"),
        ("", "final message is empty"),
        ("Criterion: AC-1\nResult: Pass\n", "no bare `Test verdict: Pass|Fail`"),
    ],
    ids=["missing-out", "empty-message", "no-declaration"],
)
def test_an_unreadable_test_verdict_fails_closed_without_a_pr(
    tmp_path: Path, monkeypatch, capsys, test_out: str | None, reason: str
) -> None:
    """Req 5: an unparseable verdict — including a missing/empty out.txt — is BLOCKED/3.

    A fresh run whose I2 exhausted the U1 retry records a `SUCCEEDED` stage with an empty
    final message (`runner.py` leaves that case to the workflow, H1.1), and ``None`` here is
    the same record with its ``out.txt`` lost; both fail closed naming the ambiguity rather
    than proceeding to a PR nobody can justify.
    """
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    recorder = _VerdictStages(test_out)
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 3
    assert "pr" not in recorder.names
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert state.status == BLOCKED
    assert state.pr["test_verdict"] is None
    assert [gate.name for gate in state.gates] == []
    err = capsys.readouterr().err
    assert "cannot read I2's verdict" in err
    assert reason in err
    assert "--from test" in err


def test_a_repo_with_no_traceability_catalog_still_ticks(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Done-when: ``enabled: false`` on I3 no longer drops the tick (H3.1).

    The fixture has no ``docs/rules-coverage/`` at all — the repo-optional traceability
    stage is disabled — and the tick still plans, runs and lands in the roadmap.
    """
    control, worktree, prompt = _located_layout(tmp_path)
    _write_config(control, _declared_implement_stages({"I3"}))
    assert not (worktree / "docs" / "rules-coverage").exists()
    _patch(monkeypatch)
    # H3.2: the tick only runs behind green evidence, so the run has to have recorded some.
    recorder = _GateEvidenceStages()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert "update-traceability" not in recorder.names
    assert "update-roadmap" in recorder.names
    text = (worktree / ROADMAP_REL).read_text(encoding="utf-8")
    assert "- [x] **E4.1. A fixture task**" in text
    # The tick's own record: succeeded (never skipped), the flipped marker, no error.
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    record = _stage_record(state, "update-roadmap")
    assert record.status == SUCCEEDED
    assert record.artifacts.get("tick") == "flipped"
    assert record.error is None
    assert capsys.readouterr().err == ""


def test_an_already_ticked_entry_is_a_successful_pinned_no_op(
    tmp_path: Path, monkeypatch
) -> None:
    """H3.1 req 7: an already-``[x]`` entry is ``succeeded`` + ``tick: already``, not skipped.

    Observable without a transcript: the stage record's status and its ``artifacts``
    marker, plus one ``run.log`` line naming the checkbox and the outcome. ``skipped`` is
    H3.2's word for a tick withheld behind red gates, so it must not appear here.
    """
    control, worktree, prompt = _located_layout(tmp_path)
    _write_roadmap(worktree, "E4.1", checked=True)
    original = (worktree / ROADMAP_REL).read_text(encoding="utf-8")
    _patch(monkeypatch)
    monkeypatch.setattr(implement_workflow, "run_stage", _NoTickStages())

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert (worktree / ROADMAP_REL).read_text(encoding="utf-8") == original
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    record = _stage_record(state, "update-roadmap")
    assert record.status == SUCCEEDED
    assert record.status != "skipped"
    assert record.artifacts.get("tick") == "already"
    assert record.error is None
    log = (run_dir(_runs_root(control), state.run_id) / "run.log").read_text(
        encoding="utf-8"
    )
    assert "roadmap E4.1: already `[x]`, file unchanged" in log


def test_a_tick_that_edits_any_other_line_fails_the_stage(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The byte-exact postcondition is fail-closed: exit 0 from the agent is not evidence."""
    control, worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    monkeypatch.setattr(implement_workflow, "run_stage", _NeighbourEditStages())

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 1
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    record = _stage_record(state, "update-roadmap")
    assert record.status == FAILED
    assert "postcondition not met" in (record.error or "")
    assert "tick" not in record.artifacts
    assert "pr" not in [
        stage.name for stage in state.stages
    ], "I6 must not run after a failed tick"
    failed = capsys.readouterr()
    assert "stage update-roadmap failed" in failed.err
    # docs/specs/run-observability.md §3.3 (Z88(c)): a failed stage on exit 1.
    assert failed.out.splitlines()[-1] == "status: failed (stage-error)"
    assert sum(line.startswith("status: ") for line in failed.out.splitlines()) == 1


def test_zero_matching_roadmap_entries_refuses_before_the_stage(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H3.1 req 5: an unresolvable entry is stderr + exit 2 before any stage runs."""
    control, worktree, prompt = _located_layout(tmp_path)
    _write_roadmap(worktree, "E4.9")  # no E4.1 entry in the located tree
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(task_prompt_path=prompt, **_roots(control), approve_all=True)

    assert code == 2
    assert recorder.names == []
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []
    err = capsys.readouterr().err
    assert "roadmap tick refused" in err
    assert "no roadmap entry matches 03-E4.1" in err


def test_a_duplicate_roadmap_entry_refuses_before_the_stage(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A duplicate must refuse, not tick the first match ``find_task`` would return."""
    control, worktree, prompt = _located_layout(tmp_path)
    path = worktree / ROADMAP_REL
    duplicate = _roadmap_text() + "- [ ] **E4.1. A duplicate** <details>\n"
    path.write_text(duplicate, encoding="utf-8")
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(task_prompt_path=prompt, **_roots(control), approve_all=True)

    assert code == 2
    assert recorder.names == []
    err = capsys.readouterr().err
    assert "roadmap tick refused" in err
    assert "2 roadmap entries match 03-E4.1" in err
    # Nothing was ticked.
    assert path.read_text(encoding="utf-8") == duplicate


def test_the_tick_resolves_the_located_worktree_not_the_control_root(
    tmp_path: Path, monkeypatch
) -> None:
    """Design K1/H3.1: the entry comes from the tree the stages run in.

    The control root carries a *different* roadmap (its E4.1 already checked), so a stage
    that read the control root would record ``already`` and leave the worktree untouched.
    """
    control, worktree, prompt = _located_layout(tmp_path)
    _write_roadmap(control, "E4.1", checked=True)
    _patch(monkeypatch)
    monkeypatch.setattr(implement_workflow, "run_stage", _GateEvidenceStages())

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    record = _stage_record(state, "update-roadmap")
    assert record.artifacts.get("tick") == "flipped"
    # The located worktree's file (the one the stage edited) was ticked.
    assert "- [x] **E4.1. A fixture task**" in (
        worktree / ROADMAP_REL
    ).read_text(encoding="utf-8")


def test_the_tick_uses_the_configured_roadmap_directory_and_glob(
    tmp_path: Path, monkeypatch
) -> None:
    """D15: custom roadmap paths are resolved in the located worktree, not hardcoded."""
    control, worktree, prompt = _located_layout(tmp_path)
    custom = worktree / "planning" / "roadmaps" / "03 - Custom.md"
    custom.parent.mkdir(parents=True)
    custom.write_text(_roadmap_text(), encoding="utf-8")
    _write_config(
        control,
        "schema_version: 1\n"
        "paths:\n"
        "  roadmap_dir: planning/roadmaps\n"
        '  roadmap_glob: "[0-9]* - *.md"\n',
    )
    _patch(monkeypatch)
    # A relocated roadmap dir is a relocated *ignore* prefix: the evidence the prompts'
    # gate runs recorded names the resolved directory, not ``docs/tasks``.
    recorder = _GateEvidenceStages(
        tree=_evidence_tree(
            worktree,
            exclude=(_runs_root(control).parent,),
            ignore=(
                "docs/implementation-results",
                "docs/architecture",
                "planning/roadmaps",
            ),
        )
    )
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    tick = next(spec for spec in recorder.specs if spec.name == "update-roadmap")
    assert tick.variables == [str(custom.resolve()), "E4.1"]
    assert "- [x] **E4.1. A fixture task**" in custom.read_text(encoding="utf-8")
    # The default path remains untouched, proving the configured directory selected the file.
    assert "- [ ] **E4.1. A fixture task**" in (
        worktree / ROADMAP_REL
    ).read_text(encoding="utf-8")


def test_from_update_roadmap_validates_against_the_plan(
    tmp_path: Path, monkeypatch
) -> None:
    """H3.1 req 8/F1: ``--from update-roadmap`` is a known name, so it re-runs from it.

    H3.2: the resumed run's evidence is what lets the forced tick run — the recorded
    outcomes are read from the run state, which is the only place they come from.
    """
    control, worktree, prompt = _located_layout(tmp_path)
    exclude = (_runs_root(control).parent,)
    _patch(monkeypatch)
    runs_dir = _runs_root(control)
    state = create_run(
        runs_dir, control, "implement", label="03-E4.1", branch="03-E4.1"
    )
    directory = run_dir(runs_dir, state.run_id)
    stages_dir = directory / "stages"
    stages_dir.mkdir(parents=True, exist_ok=True)
    test_out = stages_dir / "test.out.txt"
    test_out.write_text("Test verdict: Pass\n", encoding="utf-8")
    for name in DEFAULT_ORDER[: DEFAULT_ORDER.index("update-roadmap")]:
        state.record_stage(
            StageRecord(
                name=name,
                agent="implementer",
                model="m",
                status=SUCCEEDED,
                # Q1.1: the verdict gate re-reads I2's recorded final message, so a resumed
                # run carries the passing declaration a real tester leaves behind.
                artifacts={"out": str(test_out)} if name == "test" else {},
            )
        )
    save(directory, state)
    _record_evidence(
        state, directory, tree=_evidence_tree(worktree, exclude=exclude), stage="record"
    )

    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        resume=True,
        from_stage="update-roadmap",
        approve_all=True,
    )

    assert code == 0
    assert recorder.names[0] == "update-roadmap"
    assert "impliment-task" not in recorder.names
    assert "test" not in recorder.names  # I2 is skipped; its recorded verdict still decides


def test_a_typoed_from_name_still_refuses_with_the_known_names(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The placeholder rendering keeps the F1 refusal intact (`build_plan` threading)."""
    control, prompt = _layout(tmp_path)
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), from_stage="update-roadmpa"
    )

    assert code == 2
    assert recorder.names == []
    err = capsys.readouterr().err
    assert "unknown stage `update-roadmpa`" in err
    assert "update-roadmap" in err  # the known-names list


def test_the_e6_1_replay_withholds_the_tick_behind_a_red_suite(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Done-when: green build/doctor/agents/prompts + a red ``suite`` leaves the box alone.

    The run that this epic exists for flipped E6.1's box and then reverted it, because the
    decision was the agent's. Here the workflow decides before the agent is ever invoked:
    the stage is recorded ``skipped`` naming ``suite``, the roadmap file is byte-identical,
    and the run still exits 0 — the red gate already decided the run, not the tick.
    """
    control, worktree, prompt = _located_layout(tmp_path)
    tree = _evidence_tree(worktree, exclude=(_runs_root(control).parent,))
    before = (worktree / ROADMAP_REL).read_text(encoding="utf-8")
    _patch(monkeypatch)
    recorder = _GateEvidenceStages(failing={"suite"}, tree=tree)
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    # No agent was given the chance to claim the tick, and the file never moved.
    assert "update-roadmap" not in recorder.names
    assert (worktree / ROADMAP_REL).read_text(encoding="utf-8") == before
    assert "- [x] **E4.1. A fixture task**" not in before

    state = implement_workflow.list_runs(_runs_root(control))[-1]
    record = _stage_record(state, "update-roadmap")
    assert record.status == SKIPPED
    assert record.agent == "recorder"
    # The same agent resolution `run_stage` applies, recorded on the skip (req 4).
    assert record.model == _AGENTS["recorder"].qualified_model
    assert record.error is None
    # Settle never ran either: no tick marker was stamped onto a stage that never ran.
    assert "tick" not in record.artifacts
    reason = record.artifacts[SKIP_REASON_KEY]
    assert "suite" in reason
    assert tree in reason
    # The rest of the run is untouched: it succeeded, committed nothing, needs no resume.
    assert state.status == SUCCEEDED
    assert state.resume == {"next_stage": None}
    assert "pr" in recorder.names
    assert state.pr.get("number") == 42
    assert "roadmap E4.1: already" not in _tick_log(control, state)
    out = capsys.readouterr()
    assert "I7 update-roadmap [skipped]" in out.out
    assert "skipped: " in out.out
    assert "stage update-roadmap failed" not in out.err


def test_green_evidence_still_withholds_the_tick_against_a_recorded_unmet_verdict(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """PR #282: every gate green, and the task's own build results conclude unmet.

    H3.2 asks whether the run's gates passed, which is not the same question as "does the
    recorded proof agree the task is done". PR #282 had green gates *and* a build-results
    document concluding the fixture's contract suite failed, so the tick was a completion
    claim the run's own recording contradicted — and the stage has no legal repair (its
    postcondition allows one checkbox and nothing else). The tick is withheld before any
    agent is invoked, the document and line are named, and the run still exits 0.
    """
    control, worktree, prompt = _located_layout(tmp_path)
    tree = _evidence_tree(worktree, exclude=(_runs_root(control).parent,))
    # The prompt already created this directory (04-X4.1: the prompt lives in it), so the
    # fixture writes into it rather than claiming it.
    results = worktree / "docs" / "implementation-results" / "03-E4.1"
    results.mkdir(parents=True, exist_ok=True)
    (results / "build-results.md").write_text(
        '# Build Results\n\nConsequently the task\'s "Done when" is **not** met on this '
        "tree: the fixture's contract suite does not pass.\n",
        encoding="utf-8",
    )
    before = (worktree / ROADMAP_REL).read_text(encoding="utf-8")
    _patch(monkeypatch)
    # Green evidence: no gate key fails, so H3.2 alone would let the tick run.
    recorder = _GateEvidenceStages(tree=tree)
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert "update-roadmap" not in recorder.names
    assert (worktree / ROADMAP_REL).read_text(encoding="utf-8") == before
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    record = _stage_record(state, "update-roadmap")
    assert record.status == SKIPPED
    assert record.error is None
    assert "tick" not in record.artifacts
    reason = record.artifacts[SKIP_REASON_KEY]
    assert "docs/implementation-results/03-E4.1/build-results.md:3" in reason
    assert "Done-when is unmet" in reason
    assert state.status == SUCCEEDED
    assert "I7 update-roadmap [skipped]" in capsys.readouterr().out


def test_green_evidence_ticks_the_box_exactly_once(
    tmp_path: Path, monkeypatch
) -> None:
    """The same replay with ``suite`` green flips the one checkbox, once."""
    control, worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    recorder = _GateEvidenceStages(failing=set())
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert recorder.names.count("update-roadmap") == 1
    text = (worktree / ROADMAP_REL).read_text(encoding="utf-8")
    assert text.count("- [x] **E4.1. A fixture task**") == 1
    # Nothing else moved: the neighbour stays unticked.
    assert "- [ ] **E9.9. A neighbour task**" in text
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    record = _stage_record(state, "update-roadmap")
    assert record.status == SUCCEEDED
    assert record.artifacts.get("tick") == "flipped"
    assert state.status == SUCCEEDED


def test_a_run_with_no_recorded_gate_outcomes_skips_with_the_absence(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A run whose gates recorded nothing has nothing to cite — never "assume green"."""
    control, worktree, prompt = _located_layout(tmp_path)
    before = (worktree / ROADMAP_REL).read_text(encoding="utf-8")
    tree = _evidence_tree(worktree, exclude=(_runs_root(control).parent,))
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True
    )

    assert code == 0
    assert (worktree / ROADMAP_REL).read_text(encoding="utf-8") == before
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    record = _stage_record(state, "update-roadmap")
    assert record.status == SKIPPED
    reason = record.artifacts[SKIP_REASON_KEY]
    assert "no evidence" in reason
    assert "no gate outcome is recorded" in reason
    assert tree in reason
    assert state.gate_outcomes == []
    assert "I7 update-roadmap [skipped]" in capsys.readouterr().out


def test_a_parallel_group_member_naming_the_tick_is_withheld_without_evidence(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 4's trap: a repo-declared group may contain ``update-roadmap``.

    Group members bypass ``execute()`` (they are submitted to the pool directly), so the
    evidence check has to sit on the member path too — otherwise a group would tick with no
    evidence at all.
    """
    control, worktree, prompt = _located_layout(tmp_path)
    _write_config(
        control,
        "schema_version: 1\n"
        "workflows:\n"
        "  implement:\n"
        "    parallel_groups:\n"
        "      - [test, update-roadmap]\n",
    )
    before = (worktree / ROADMAP_REL).read_text(encoding="utf-8")
    _patch(monkeypatch)
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), approve_all=True, parallel=True
    )

    assert code == 0
    assert "update-roadmap" not in recorder.names
    assert "test" in recorder.names
    assert (worktree / ROADMAP_REL).read_text(encoding="utf-8") == before
    state = implement_workflow.list_runs(_runs_root(control))[-1]
    assert _stage_record(state, "update-roadmap").status == SKIPPED


def test_a_parallel_group_member_naming_the_tick_ticks_behind_green_evidence(
    tmp_path: Path, monkeypatch
) -> None:
    """The member path's green branch: recorded evidence lets the grouped tick run."""
    control, worktree, prompt = _located_layout(tmp_path)
    _write_config(
        control,
        "schema_version: 1\n"
        "workflows:\n"
        "  implement:\n"
        "    parallel_groups:\n"
        "      - [update-roadmap, update-traceability]\n",
    )
    exclude = (_runs_root(control).parent,)
    _patch(monkeypatch)
    runs_dir = _runs_root(control)
    state = create_run(
        runs_dir, control, "implement", label="03-E4.1", branch="03-E4.1"
    )
    directory = run_dir(runs_dir, state.run_id)
    save(directory, state)
    _record_evidence(
        state, directory, tree=_evidence_tree(worktree, exclude=exclude), stage="record"
    )
    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)

    code = implement_workflow.run(
        task_prompt_path=prompt,
        **_roots(control),
        resume=True,
        approve_all=True,
        parallel=True,
    )

    assert code == 0
    assert "update-roadmap" in recorder.names
    state = implement_workflow.list_runs(runs_dir)[-1]
    assert _stage_record(state, "update-roadmap").artifacts.get("tick") == "flipped"
    assert "- [x] **E4.1. A fixture task**" in (
        worktree / ROADMAP_REL
    ).read_text(encoding="utf-8")


def test_a_second_green_run_on_an_already_ticked_box_is_a_no_op(
    tmp_path: Path, monkeypatch
) -> None:
    """Green evidence twice: the first run flips, the second records ``tick: already``.

    It also proves req 3's ``roadmap_dir`` scope: the first run's flip is *uncommitted*, so
    the second run's tree contains it — and the evidence still matches, because the tick's
    own edit is inside the ignored document write-target.
    """
    control, worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    monkeypatch.setattr(implement_workflow, "run_stage", _GateEvidenceStages())

    assert (
        implement_workflow.run(
            task_prompt_path=prompt, **_roots(control), approve_all=True
        )
        == 0
    )
    after_first = (worktree / ROADMAP_REL).read_text(encoding="utf-8")
    first = implement_workflow.list_runs(_runs_root(control))[-1]
    assert _stage_record(first, "update-roadmap").artifacts.get("tick") == "flipped"

    monkeypatch.setattr(implement_workflow, "run_stage", _GateEvidenceStages())
    assert (
        implement_workflow.run(
            task_prompt_path=prompt, **_roots(control), approve_all=True
        )
        == 0
    )

    # The run id is second-granular, so two runs this close share a run directory; the
    # observable is the second run's record, which supersedes the first by stage name.
    second = implement_workflow.list_runs(_runs_root(control))[-1]
    assert second.stage("update-roadmap") is not None
    record = _stage_record(second, "update-roadmap")
    assert record.status == SUCCEEDED
    assert record.status != SKIPPED
    assert record.artifacts.get("tick") == "already"
    assert record.error is None
    # Byte-identical: a no-op is a no-op, and the box was never ticked twice.
    assert (worktree / ROADMAP_REL).read_text(encoding="utf-8") == after_first
    assert after_first.count("- [x] **E4.1. A fixture task**") == 1
