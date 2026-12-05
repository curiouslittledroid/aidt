"""Fix workflow: the post-loop roadmap tick (I7).

The tick's once-per-run position, its skip reasons, its task-id resolution and
branch reversal, and the dry-run's planned tick.

Split out of ``tests/test_fix_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from aidw.state import (
    FAILED,
    SKIP_REASON_KEY,
    SKIPPED,
    SUCCEEDED,
    create_run,
    run_dir,
)
from aidw.workflows import fix as fix_workflow

from fix_workflow_harness import (
    _FakeStages,
    _converging_select,
    _fix_layout,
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


def test_a_converged_run_ticks_the_box_once_and_records_true(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H3.3 req 5/req 6/req 7: green evidence → one flip, ``roadmap_ticked: true``.

    The run is the canonical shape: one iteration whose re-review approves, then a
    ``select`` that finds nothing available. The stage must appear **once** per run — in
    ``state.stages``, in ``run.log``, in the fake stages' call list — and after the last
    iteration, never inside the loop.
    """
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    roadmap_file = _write_roadmap(worktree)
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 0
    assert roadmap_file.read_text(encoding="utf-8") == _roadmap_text(done=True)
    state = _state_of(control)
    assert state.pr["roadmap_ticked"] is True
    assert fix_workflow.PR_ROADMAP_TICK_SKIP_REASON not in state.pr
    records = _tick_records(state)
    assert len(records) == 1
    assert records[0].status == SUCCEEDED
    assert records[0].artifacts["tick"] == "flipped"
    # Once per run, and after the last iteration's stages (req 7). Since 05-P1.1 the tick is
    # followed by the commit stage, which is the run's last stage.
    assert stages.names.count("update-roadmap") == 1
    assert stages.names[-2:] == ["update-roadmap", "commit-and-push"]
    assert stages.names.index("update-roadmap") > stages.names.index("iter1-code-review")
    log = (run_dir(_runs_root(control), state.run_id) / "run.log").read_text(encoding="utf-8")
    assert log.count("roadmap H3.3") == 1
    assert "flipped `[ ]` -> `[x]`" in log


def test_a_tick_stage_that_does_not_flip_fails_closed(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 5/req 6: a successful agent exit is not enough without the shared postcondition."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    roadmap_file = _write_roadmap(worktree)
    before = roadmap_file.read_bytes()
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages()
    # Model a recorder that exits successfully but leaves the roadmap untouched.
    stages._apply_tick = lambda _spec: None
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 1

    state = _state_of(control)
    assert roadmap_file.read_bytes() == before
    assert state.pr["roadmap_ticked"] is False
    assert "postcondition not met" in state.pr[
        fix_workflow.PR_ROADMAP_TICK_SKIP_REASON
    ]
    record = _tick_records(state)[0]
    assert record.status == FAILED
    assert "postcondition not met" in (record.error or "")
    assert stages.names.count("update-roadmap") == 1


def test_an_already_ticked_box_stays_a_successful_no_op(
    tmp_path: Path, monkeypatch
) -> None:
    """H3.3 req 5: ``tick: already`` is ``succeeded`` and ``roadmap_ticked: true``."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    roadmap_file = _write_roadmap(worktree, _roadmap_text(done=True))
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    monkeypatch.setattr(fix_workflow, "run_stage", _FakeStages())

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 0
    assert roadmap_file.read_text(encoding="utf-8") == _roadmap_text(done=True)
    state = _state_of(control)
    assert state.pr["roadmap_ticked"] is True
    records = _tick_records(state)
    assert len(records) == 1
    assert records[0].status == SUCCEEDED
    assert records[0].artifacts["tick"] == "already"


def test_max_iterations_ticks_nothing_and_records_why(
    tmp_path: Path, monkeypatch
) -> None:
    """H3.3 req 1/req 4(a): a ``--max-iterations`` stop never converges, so no tick."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    roadmap_file = _write_roadmap(worktree)
    before = roadmap_file.read_bytes()
    # One payload for the entry approval round, one for the iteration that then runs out
    # of budget: the loop never reaches `EXIT_NONE_AVAILABLE`.
    _patch(
        monkeypatch, branch="03-H3.3", select_impl=_select_seq([_select_ok(), _select_ok()])
    )
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True, max_iterations=1)

    assert code == 3
    assert roadmap_file.read_bytes() == before
    state = _state_of(control)
    assert state.pr["roadmap_ticked"] is False
    assert "--max-iterations" in state.pr[fix_workflow.PR_ROADMAP_TICK_SKIP_REASON]
    records = _tick_records(state)
    assert len(records) == 1
    assert records[0].status == SKIPPED
    assert "--max-iterations" in records[0].artifacts[SKIP_REASON_KEY]
    assert "update-roadmap" not in stages.names


def test_a_denied_approve_fix_pr_gate_ticks_nothing(tmp_path: Path, monkeypatch) -> None:
    """H3.3 req 1/req 4(a): a denied gate stops the loop before it converges."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    roadmap_file = _write_roadmap(worktree)
    before = roadmap_file.read_bytes()
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(
        pr=7,
        **_roots(control),
        approve_all=True,
        deny_gates=[fix_workflow.GATE_FIX_PR],
    )

    assert code == 3
    assert roadmap_file.read_bytes() == before
    state = _state_of(control)
    assert state.pr["roadmap_ticked"] is False
    assert fix_workflow.GATE_FIX_PR in state.pr[fix_workflow.PR_ROADMAP_TICK_SKIP_REASON]
    assert _tick_records(state)[0].status == SKIPPED
    assert "update-roadmap" not in stages.names


def test_a_denied_entry_approval_gate_ticks_nothing(tmp_path: Path, monkeypatch) -> None:
    """H3.3 req 1: the entry approval round is a stop too, and records its own reason."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    roadmap_file = _write_roadmap(worktree)
    before = roadmap_file.read_bytes()
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(
        pr=7, **_roots(control), deny_gates=[fix_workflow.GATE_FOLLOWUPS]
    )

    assert code == 3
    assert roadmap_file.read_bytes() == before
    state = _state_of(control)
    assert state.pr["roadmap_ticked"] is False
    assert "approve-followups" in state.pr[fix_workflow.PR_ROADMAP_TICK_SKIP_REASON]
    assert _tick_records(state)[0].status == SKIPPED
    assert stages.names == []


def test_a_failed_retest_ticks_nothing_and_records_why(
    tmp_path: Path, monkeypatch
) -> None:
    """H3.3 req 4(b): a red ``iter{N}-test`` is no green evidence for a completion claim."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    roadmap_file = _write_roadmap(worktree)
    before = roadmap_file.read_bytes()
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages(failing=("iter1-test",))
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 1
    assert roadmap_file.read_bytes() == before
    state = _state_of(control)
    assert state.pr["roadmap_ticked"] is False
    assert "iter1-test" in state.pr[fix_workflow.PR_ROADMAP_TICK_SKIP_REASON]
    records = _tick_records(state)
    assert len(records) == 1
    assert records[0].status == SKIPPED
    assert "iter1-test" in records[0].artifacts[SKIP_REASON_KEY]
    assert "update-roadmap" not in stages.names


def test_an_empty_run_ticks_nothing(tmp_path: Path, monkeypatch) -> None:
    """H3.3 trap: the first ``select`` finding nothing closed nothing — no tick."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    roadmap_file = _write_roadmap(worktree)
    before = roadmap_file.read_bytes()
    _patch(monkeypatch, branch="03-H3.3", select_impl=_select_seq([_select_none()]))
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 0
    assert roadmap_file.read_bytes() == before
    state = _state_of(control)
    assert state.pr["roadmap_ticked"] is False
    assert "no re-review verdict" in state.pr[fix_workflow.PR_ROADMAP_TICK_SKIP_REASON]
    assert _tick_records(state)[0].status == SKIPPED
    assert stages.names == ["round1-approve-review-followups"]


def test_a_branch_with_no_roadmap_entry_skips_and_exits_zero(
    tmp_path: Path, monkeypatch
) -> None:
    """H3.3 req 3: a PR that is not an AIDT task still finishes successfully."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    # A roadmap that knows a different task only: the `(phase, task)` split resolves, the
    # entry does not.
    _write_roadmap(worktree, _roadmap_text(task="H3.1"))
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 0
    state = _state_of(control)
    assert state.pr["roadmap_ticked"] is False
    assert "no single roadmap entry" in state.pr[fix_workflow.PR_ROADMAP_TICK_SKIP_REASON]
    record = _tick_records(state)[0]
    assert record.status == SKIPPED
    assert record.agent == "recorder"
    assert record.error is None
    assert "update-roadmap" not in stages.names
    # The run itself still succeeded and still closed its follow-up.
    assert state.status == SUCCEEDED
    assert state.pr["closed_issues"]


def test_duplicate_roadmap_entries_skip_without_ticking(tmp_path: Path, monkeypatch) -> None:
    """Req 3: several roadmap matches are ambiguous and must succeed without a tick."""
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    duplicate = _roadmap_text() + "\n" + _roadmap_text()
    roadmap_file = _write_roadmap(worktree, duplicate)
    before = roadmap_file.read_bytes()
    _patch(monkeypatch, branch="03-H3.3", select_impl=_converging_select())
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 0

    state = _state_of(control)
    assert roadmap_file.read_bytes() == before
    assert state.pr["roadmap_ticked"] is False
    assert "2 roadmap entries match 03-H3.3" in state.pr[
        fix_workflow.PR_ROADMAP_TICK_SKIP_REASON
    ]
    assert _tick_records(state)[0].status == SKIPPED
    assert "update-roadmap" not in stages.names


def test_the_task_id_comes_from_the_newest_implement_run(
    tmp_path: Path, monkeypatch
) -> None:
    """H3.3 req 3: a recorded ``state.task`` wins over the branch name.

    The PR head here is ``feature/x``, which no ``{phase}-{task}`` split can reverse; only
    the newest ``implement`` run's recorded ``state.task`` can name the roadmap entry.
    """
    control, worktree = _fix_layout(tmp_path, branch="feature/x")
    roadmap_file = _write_roadmap(worktree)
    runs_root = _runs_root(control)
    older = create_run(
        runs_root,
        worktree,
        "implement",
        label="03-H3.1-older",
        task={"phase": "03", "task": "H3.1", "prompt_path": "docs/x.md"},
        branch="feature/x",
    )
    assert older is not None
    newest = create_run(
        runs_root,
        worktree,
        "implement",
        label="03-H3.3-newer",
        task={"phase": "03", "task": "H3.3", "prompt_path": "docs/y.md"},
        branch="feature/x",
    )
    assert newest is not None
    _patch(monkeypatch, branch="feature/x", select_impl=_converging_select())
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 0
    assert roadmap_file.read_text(encoding="utf-8") == _roadmap_text(done=True)
    state = _state_of(control)
    assert state.pr["roadmap_ticked"] is True
    tick_spec = next(spec for spec in stages.specs if spec.name == "update-roadmap")
    assert tick_spec.variables == [str(roadmap_file.resolve()), "H3.3"]


def test_a_newest_implement_run_without_task_falls_back_to_the_branch_pattern(
    tmp_path: Path,
) -> None:
    """Req 3: only the newest implement run is authoritative before branch fallback.

    A stale older run must not supply a task when the newest run has no usable
    ``state.task``. The specified fallback is reversing the PR-head branch, which resolves
    this ``03-H3.3`` branch to the roadmap entry rather than guessing from stale state.
    """
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    roadmap_file = _write_roadmap(worktree)
    runs_root = _runs_root(control)
    create_run(
        runs_root,
        worktree,
        "implement",
        label="03-H3.1-older",
        task={"phase": "03", "task": "H3.1", "prompt_path": "docs/x.md"},
        branch="03-H3.3",
    )
    create_run(
        runs_root,
        worktree,
        "implement",
        label="03-H3.3-newest",
        task={},
        branch="03-H3.3",
    )

    # Import the resolver here rather than reaching through the workflow's implementation
    # details: this is the same resolved default config a real fix preflight supplies.
    from aidw.target_config import TargetConfig, resolve_config

    target = fix_workflow.resolve_roadmap_target(
        runs_root=runs_root,
        branch="03-H3.3",
        branch_pattern="{phase}-{task}",
        repo_root=worktree,
        config=resolve_config(TargetConfig()),
    )

    assert target.roadmap_file == roadmap_file.resolve()
    assert (target.phase, target.task) == ("03", "H3.3")


def test_the_branch_pattern_is_reversed_when_no_implement_run_records_the_task(
    tmp_path: Path, monkeypatch
) -> None:
    """H3.3 req 3: a non-default pattern (other literals, other field order) reverses."""
    branch = "H3.3-on-03"
    pattern = "{task}-on-{phase}"
    control, worktree = _fix_layout(tmp_path, branch=branch)
    roadmap_file = _write_roadmap(worktree)
    _patch(monkeypatch, branch=branch, select_impl=_converging_select())
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)
    roots = _roots(control)
    roots["repo"] = replace(roots["repo"], branch_pattern=pattern)

    code = fix_workflow.run(pr=7, **roots, approve_all=True)

    assert code == 0
    assert roadmap_file.read_text(encoding="utf-8") == _roadmap_text(done=True)
    assert _state_of(control).pr["roadmap_ticked"] is True


def test_an_ambiguous_branch_skips_with_a_reason_instead_of_guessing(
    tmp_path: Path, monkeypatch
) -> None:
    """H3.3 trap: ``03-H3-3`` splits several ways, so the tick is withheld (exit 0).

    Under ``{phase}-{task}`` the branch admits ``03``/``H3-3`` and ``03-H3``/``3``. Picking
    either would be a guess, and ``roadmap.tick_entry``'s count check cannot catch a
    wrong-but-valid pair that matches a different real entry, so the resolution requires
    exactly one viable split.
    """
    control, worktree = _fix_layout(tmp_path, branch="03-H3-3")
    roadmap_file = _write_roadmap(worktree)
    before = roadmap_file.read_bytes()
    _patch(monkeypatch, branch="03-H3-3", select_impl=_converging_select())
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 0
    assert roadmap_file.read_bytes() == before
    state = _state_of(control)
    assert state.pr["roadmap_ticked"] is False
    reason = state.pr[fix_workflow.PR_ROADMAP_TICK_SKIP_REASON]
    assert "2 viable" in reason
    assert "exactly one is required" in reason


def test_the_dry_run_plans_the_tick_once_in_the_final_position(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H3.3 req 7: planned once, last, and no evidence is evaluated.

    The loop's real evidence would be red for this dry run's shape (a single approved child
    and no convergence), but a dry run evaluates none of it: the stage is planned.
    """
    control, worktree = _fix_layout(tmp_path, branch="03-H3.3")
    roadmap_file = _write_roadmap(worktree)
    before = roadmap_file.read_bytes()
    _patch(monkeypatch, branch="03-H3.3", select_impl=_select_seq([_select_ok()]))
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), dry_run=True)

    assert code == 0
    out = capsys.readouterr().out
    planned = [
        line
        for line in out.splitlines()
        if line.startswith("update-roadmap ")
    ]
    assert len(planned) == 1, out
    assert "(planned)" in planned[0]
    # 05-P1.1 req 2/D10: the commit stage is planned once, after the tick, and evaluates no
    # evidence — the dry run never inspects the tree and never withholds it.
    assert stages.names[-2:] == ["update-roadmap", "commit-and-push"]
    commit_lines = [
        line for line in out.splitlines() if line.startswith("commit-and-push ")
    ]
    assert len(commit_lines) == 1, out
    assert "(planned)" in commit_lines[0]
    assert out.index("update-roadmap [") < out.index("commit-and-push [")
    # Nothing ran and nothing was evaluated: the roadmap is untouched.
    assert roadmap_file.read_bytes() == before
    # W1.2: a dry run records no run at all, so the plan is the only place the tick
    # appears — there is no `state.pr` to read back.
    assert not _runs_root(control).exists() or list(_runs_root(control).iterdir()) == []


def test_the_dry_run_reports_an_unresolvable_target_as_the_skip_it_would_record(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H3.3 req 7 + req 3: the dry run still shows the stage once, as the skip."""
    control, _worktree = _fix_layout(tmp_path, branch="03-H3.3")
    # No roadmap under the worktree at all.
    _patch(monkeypatch, branch="03-H3.3", select_impl=_select_seq([_select_ok()]))
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), dry_run=True)

    assert code == 0
    out = capsys.readouterr().out
    assert out.count("update-roadmap") == 1
    assert "update-roadmap" not in stages.names
    # D10: an unresolvable target withholds no commit stage in a dry run.
    assert "commit-and-push" in stages.names
    # H3.3 req 7: the plan shows the tick once, as the skip a real run would record.
    assert "stage:  update-roadmap [skipped]" in out
    assert "skipped:" in out
    # W1.2: the skip exists only in the printed plan — a dry run writes no run state.
    assert not _runs_root(control).exists() or list(_runs_root(control).iterdir()) == []
