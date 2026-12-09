"""Structural contract for the 06-M1.7 phase decomposition of ``implement`` (docs/specs/08-decisions.md §17 Z23(a)).

``aidw/workflows/implement.py:run`` is a short driver that sequences named module-level
phases, each carrying its own docstring and a line budget. Nothing about the workflow's
observable behaviour changes — every exit code, printed byte, gated stage, dry-run plan line
and recorded ``state.json``/``run.log`` shape is pinned by the M1.3 split modules
(``tests/test_implement_workflow_*.py``) and they stay green unrebaselined.

This module owns the **structural** half of the contract, which those behaviour modules cannot
see:

* ``run``'s public keyword-only signature and ``-> int``;
* the module-level ``_phase_*`` set, each with a docstring and its line budget;
* the driver's own budget, and that it contains no nested function (the hoisted closures);
* the frozen result dataclasses handed phase→phase and the ``_Stop`` early-exit marker;
* the module-global monkeypatch seams the existing tests patch
  (``run_stage``/``load_all``/``decide``/``change_set_paths``/``_confirm_resume``);
* the module-level names the existing tests read (``GATE``, ``TEST_STAGE_NAME``,
  ``TickEvidence``, the pure rules).

Fail-closed behaviour is deliberately proved where it already lived before this task and is
not duplicated here: a withheld tick leaves the roadmap byte-identical
(``tests/test_implement_workflow_withholding.py``), a failed parallel member records the
earliest member by plan order in ``state.resume``
(``tests/test_implement_workflow_parallel.py``), a ``--dry-run`` leaves ``runs/``
byte-identical (``tests/test_implement_workflow_preflight.py``), and the worktree lock is
released on every exit path (``tests/test_implement_workflow_worktree_lock.py``).
"""

from __future__ import annotations

import ast
import inspect
import random
from dataclasses import FrozenInstanceError, is_dataclass, replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from aidw.log import NullLogger
from aidw.runner import StageSpec
from aidw.state import FAILED, SUCCEEDED, RunState, StageRecord
from aidw.workflows import implement as implement_workflow

from implement_workflow_harness import _make_bare_with_control, _make_task_worktree

# --------------------------------------------------------------------------- #
# The pinned phase pipeline (docs/specs/08-decisions.md §17 Z23(a); prompt-fixed names)
# --------------------------------------------------------------------------- #

#: The phases ``run`` itself sequences, in order. The five sections the roadmap names are
#: ``_phase_parallel_dispatch``, ``_phase_serial_dispatch``, ``_phase_pr``,
#: ``_phase_tick_withhold``/``_phase_tick_settle`` and ``_phase_post_pr``; each is reached
#: from ``_phase_execute``/``_phase_pr`` rather than from the driver, so they are pinned
#: in :data:`ALL_PHASES` but not in :data:`DRIVER_PHASES`.
DRIVER_PHASES = (
    "_phase_preflight",
    "_phase_worktree",
    "_phase_tick_target",
    "_phase_lock",
    "_phase_plan",
    "_phase_execute",
    "_phase_pr",
    "_phase_post_pr",
    "_phase_record",
)

ALL_PHASES = DRIVER_PHASES + (
    "_phase_parallel_dispatch",
    "_phase_serial_dispatch",
    "_phase_tick_withhold",
    "_phase_tick_settle",
)

#: The hoisted in-function helpers from before this task (06-M1.7 req 4). Each must be a
#: module-level function now, never a closure inside ``run``.
HOISTED_HELPERS = (
    "_should_run",
    "_record_skip",
    "_forced_by_from",
    "_withhold_paths_stage",
    "_withhold_stage",
    "_execute_stage",
)

#: The frozen result dataclasses handed phase→phase, plus ``_Stop`` (06-M1.7 req 3).
RESULT_DATACLASSES = (
    "_Stop",
    "_Request",
    "_Preflight",
    "_Worktree",
    "_Located",
    "_Locked",
    "_Planned",
)

#: ``run``'s line budget and each phase's (06-M1.7's Done-when: ~80 / ~100).
DRIVER_LINE_BUDGET = 80
PHASE_LINE_BUDGET = 100


def _functions(source: ast.Module) -> dict[str, ast.FunctionDef]:
    return {
        node.name: node
        for node in source.body
        if isinstance(node, ast.FunctionDef)
    }


def _line_count(node: ast.FunctionDef) -> int:
    return node.end_lineno - node.lineno + 1


def _source() -> ast.Module:
    return ast.parse(Path(implement_workflow.__file__).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# The public seam and the phase shape
# --------------------------------------------------------------------------- #


def test_implement_driver_contract_and_phase_shape() -> None:
    """Z23(a): the public seam, the module-global monkeypatch seams and the phase budgets."""
    signature = inspect.signature(implement_workflow.run)
    assert str(signature) == (
        "(*, task_prompt_path: 'Path', repo: 'TargetRepo', aidt: 'ToolkitPaths', "
        "workspace: 'WorkspacePaths', pr: 'int | None' = None, resume: 'bool' = False, "
        "from_stage: 'str | None' = None, parallel: 'bool' = False, "
        "approve_all: 'bool' = False, skip_gates: 'list[str] | None' = None, "
        "deny_gates: 'list[str] | None' = None, gate_default: 'str | None' = None, "
        "strict: 'bool' = False, dry_run: 'bool' = False, stream: 'bool' = False) "
        "-> 'int'"
    )
    assert list(signature.parameters) == [
        "task_prompt_path",
        "repo",
        "aidt",
        "workspace",
        "pr",
        "resume",
        "from_stage",
        "parallel",
        "approve_all",
        "skip_gates",
        "deny_gates",
        "gate_default",
        "strict",
        "dry_run",
        "stream",
    ]
    assert [
        parameter.kind for parameter in signature.parameters.values()
    ] == [inspect.Parameter.KEYWORD_ONLY] * 15
    assert signature.return_annotation == "int"

    functions = _functions(_source())
    phases = tuple(name for name in functions if name.startswith("_phase_"))
    # A rename or a dropped/buried phase fails here instead of silently changing the shape.
    assert set(phases) == set(ALL_PHASES)
    assert all(ast.get_docstring(functions[name]) for name in ALL_PHASES)
    assert _line_count(functions["run"]) <= DRIVER_LINE_BUDGET
    assert all(
        _line_count(functions[name]) <= PHASE_LINE_BUDGET for name in ALL_PHASES
    )

    # Requirement 4: the closures are gone — the driver owns no nested function, and each
    # hoisted helper is a module-level function.
    assert not [
        node
        for node in ast.walk(functions["run"])
        if isinstance(node, (ast.FunctionDef, ast.Lambda))
        and node is not functions["run"]
    ]
    assert all(name in functions for name in HOISTED_HELPERS)

    # Requirement 2/6: the names the existing tests read and patch stay module-global.
    for seam in ("run_stage", "load_all", "decide", "change_set_paths", "_confirm_resume"):
        assert seam in implement_workflow.__dict__
    assert implement_workflow.GATE == "approve-implementation-pr"
    assert implement_workflow.TEST_STAGE_NAME == "test"
    assert implement_workflow.TEST_FAILING_CRITERIA_KEY == "test_failing_criteria"
    for name in (
        "build_plan",
        "effective_parallel_groups",
        "derive_branch_name",
        "parse_task_id",
        "paths_changed_reason",
        "_parse_test_verdict",
        "list_runs",
        "run_stage",
    ):
        assert callable(getattr(implement_workflow, name))


def test_driver_sequences_every_driver_phase_in_pipeline_order() -> None:
    """The driver is sequencing only: each driver phase is called once, in §8.2's order."""
    functions = _functions(_source())
    calls = [
        (node.lineno, node.col_offset, node.id)
        for node in ast.walk(functions["run"])
        if isinstance(node, ast.Name) and node.id in DRIVER_PHASES
    ]
    order: list[str] = []
    for _line, _column, name in sorted(calls):
        if name not in order:
            order.append(name)
    assert order == list(DRIVER_PHASES)


def test_every_phase_result_is_a_frozen_dataclass_and_stop_carries_the_code() -> None:
    """Phase results are immutable values; ``_Stop`` is the one early-exit marker (req 3)."""
    for name in RESULT_DATACLASSES:
        cls = getattr(implement_workflow, name)
        assert is_dataclass(cls), name
        assert cls.__dataclass_params__.frozen, name

    stop = implement_workflow._Stop(3)
    with pytest.raises(FrozenInstanceError):
        stop.code = 0  # type: ignore[misc]


# --------------------------------------------------------------------------- #
# `--from`'s plan position, re-derived from the run-path plan (E4.5b, Z26)
# --------------------------------------------------------------------------- #

REGISTRY_PLAN = (
    "impliment-task",
    "test",
    "update-traceability",
    "update-architecture",
    "record-implementation-results",
    "summarize-implementation-results",
    "write-integration-test-guide",
    "update-roadmap",
    "pr",
)


def _plan(*names: str) -> list[SimpleNamespace]:
    return [SimpleNamespace(name=name) for name in names]


def test_from_index_is_rederived_from_the_run_path_plan() -> None:
    """Hand-calculated spec example: the named stage's position in *this run's* plan.

    ``--from test`` is position 1 of the registry order; after a repo-added stage is declared
    before it, it is position 2 — the registry-name index (1) would force the wrong stage,
    which is the E4.5b/Z26 trap.
    """
    logger = NullLogger()
    assert implement_workflow._from_index(_plan(*REGISTRY_PLAN), "test", logger) == 1
    assert (
        implement_workflow._from_index(_plan(*REGISTRY_PLAN), "update-roadmap", logger)
        == 7
    )
    assert implement_workflow._from_index(_plan(), None, logger) is None

    shifted = _plan("x9", *REGISTRY_PLAN)
    assert implement_workflow._from_index(shifted, "test", logger) == 2
    assert implement_workflow._from_index(shifted, "update-roadmap", logger) == 8
    assert [spec.name for spec in shifted] == ["x9", *REGISTRY_PLAN]


def test_from_index_fails_closed_for_a_stage_the_declared_list_dropped() -> None:
    """No position means ``None``: every stage keeps its own succeeded-skip decision.

    A repo-optional stage the declared list disabled is still a known registry name (so the
    pre-locate refusal accepts it), but it is not in this run's plan — crashing on a missing
    position, or forcing an unrelated one, would both break the coherent no-op run.
    """
    plan = _plan(*[name for name in REGISTRY_PLAN if name != "update-architecture"])
    assert implement_workflow._from_index(plan, "update-architecture", NullLogger()) is None


#: Pinned property-sweep parameters (``hypothesis`` is not a dependency — docs/specs/07-quality.md §15,
#: AGENTS.md — so the sweep is a fixed seed and an explicit run count).
FROM_INDEX_PROPERTY_SEED = 6_707
FROM_INDEX_PROPERTY_NUM_RUNS = 80


def test_property_from_index_names_the_stage_and_shifts_with_repo_added_stages() -> None:
    """Metamorphic sweep over plan shapes: ``--from`` always resolves to the named stage.

    For every generated plan the result is the named stage's index, and prepending *k*
    repo-added stages shifts that index by exactly *k* while still naming the same stage —
    the property a registry-name index silently violates. Purity: neither call mutates its
    plan.
    """
    rng = random.Random(FROM_INDEX_PROPERTY_SEED)
    for _ in range(FROM_INDEX_PROPERTY_NUM_RUNS):
        names = rng.sample(REGISTRY_PLAN, rng.randint(1, len(REGISTRY_PLAN)))
        target = rng.choice(names)
        plan = _plan(*names)

        index = implement_workflow._from_index(plan, target, NullLogger())

        assert index == names.index(target)
        assert [spec.name for spec in plan] == list(names)

        inserted = [f"repo-added-{position}" for position in range(rng.randint(1, 3))]
        shifted_plan = _plan(*inserted, *names)
        shifted = implement_workflow._from_index(
            shifted_plan, target, NullLogger()
        )
        assert shifted == index + len(inserted)
        assert [spec.name for spec in shifted_plan] == [*inserted, *names]


# --------------------------------------------------------------------------- #
# `--from` forcing and the resume/`--from` skip rule
# --------------------------------------------------------------------------- #


def _run_state(statuses: dict[str, str]) -> RunState:
    state = RunState(
        run_id="20260101T000000Z-03-E4.1-implement",
        workflow="implement",
        created_at="2026-01-01T00:00:00Z",
        repo_root="/repo",
    )
    for name, status in statuses.items():
        state.record_stage(
            StageRecord(name=name, agent="implementer", model="test/model", status=status)
        )
    return state


def test_should_run_honours_from_and_completed_stages() -> None:
    """Hand-calculated spec example of the succeeded-skip / ``--from`` rule (E4.5b, §9.4)."""
    state = _run_state({"impliment-task": SUCCEEDED, "test": FAILED})
    stages_before = list(state.stages)

    # No --from: an already-succeeded stage is skipped, a failed or absent one runs. The
    # resume flag cannot change that: without a named stage there is no earlier position.
    for resume in (False, True):
        assert not implement_workflow._should_run(
            state, None, 0, "impliment-task", resume=resume
        )
        assert implement_workflow._should_run(state, None, 1, "test", resume=resume)
        assert implement_workflow._should_run(
            state, None, 2, "update-traceability", resume=resume
        )

    # --from test force-runs its own position and everything after it, succeeded or not;
    # an earlier succeeded stage keeps its skip, so `--from test` does not re-run I1.
    for resume in (False, True):
        assert not implement_workflow._should_run(
            state, 1, 0, "impliment-task", resume=resume
        )
        assert implement_workflow._should_run(state, 1, 1, "test", resume=resume)
        assert implement_workflow._should_run(state, 1, 8, "pr", resume=resume)

    # Purity: the rule reads the run state and never rewrites it.
    assert state.stages == stages_before


def test_should_run_skip_before_from_is_resume_only() -> None:
    """Hand-calculated Z103 matrix: resume × ``--from`` × recorded status (§9.4).

    The state is the one both stop messages describe: I1 ``failed`` and the work already in
    the tree. On a resume, ``--from test`` starts at I2, so the earlier failed I1 is skipped
    whatever its record says; a **fresh** ``--from test`` keeps the fail-closed reading and
    re-runs it, so naming a later stage never silently drops the implementation stage.
    """
    state = _run_state(
        {
            "impliment-task": FAILED,
            "test": SUCCEEDED,
            "update-traceability": FAILED,
        }
    )
    state.resume = {"next_stage": "impliment-task"}
    stages_before = list(state.stages)
    resume_before = dict(state.resume)

    # --resume --from test: every earlier position is skipped despite `failed`; the named
    # position and everything after it are forced, even a recorded success.
    assert not implement_workflow._should_run(
        state, 1, 0, "impliment-task", resume=True
    )
    assert implement_workflow._should_run(state, 1, 1, "test", resume=True)
    assert implement_workflow._should_run(
        state, 1, 2, "update-traceability", resume=True
    )
    assert implement_workflow._should_run(state, 1, 8, "pr", resume=True)

    # The universal rule: a resume naming `pr` (or any later stage) skips the same earlier
    # failed I1 the main-loop route skips (§9.4 "every earlier stage").
    assert not implement_workflow._should_run(
        state, 8, 0, "impliment-task", resume=True
    )

    # Fresh --from test (no --resume): the earlier failed I1 still runs.
    assert implement_workflow._should_run(
        state, 1, 0, "impliment-task", resume=False
    )
    # …while an earlier *succeeded* stage keeps its skip either way.
    assert not implement_workflow._should_run(state, 2, 1, "test", resume=False)
    assert not implement_workflow._should_run(state, 2, 1, "test", resume=True)

    # A plain resume (`from_index=None`) is untouched by the flag.
    for resume in (False, True):
        assert implement_workflow._should_run(
            state, None, 0, "impliment-task", resume=resume
        )
        assert not implement_workflow._should_run(
            state, None, 1, "test", resume=resume
        )
        assert implement_workflow._should_run(
            state, None, 2, "update-traceability", resume=resume
        )

    # Purity: the skip writes nothing — no new record, no `state.resume` change.
    assert state.stages == stages_before
    assert state.resume == resume_before


#: Pinned property-sweep parameters (``hypothesis`` is not a dependency — docs/specs/07-quality.md §15,
#: AGENTS.md — so the sweep is a fixed seed and an explicit run count).
SHOULD_RUN_PROPERTY_SEED = 7_103
SHOULD_RUN_PROPERTY_NUM_RUNS = 96


def test_property_should_run_is_the_spec_rule_on_every_resume_from_combination() -> None:
    """Seeded sweep (``seed``/``numRuns`` pinned above) over the whole decision matrix.

    The sampled decision is compared against the rule written out independently of the
    function: a named stage forces its own position onward; on a resume an earlier position
    is skipped whatever its status, while a fresh run falls through to the succeeded-skip.
    Two calls agree and neither mutates the state — the purity half.
    """
    rng = random.Random(SHOULD_RUN_PROPERTY_SEED)
    names = list(REGISTRY_PLAN)
    for _ in range(SHOULD_RUN_PROPERTY_NUM_RUNS):
        statuses = {
            name: rng.choice([SUCCEEDED, FAILED])
            for name in rng.sample(names, rng.randint(0, len(names)))
        }
        state = _run_state(statuses)
        stages_before = list(state.stages)
        resume = rng.choice([True, False])
        from_index = rng.choice([None, *range(len(names))])
        index = rng.randrange(len(names))
        status = statuses.get(names[index])

        if from_index is not None and index >= from_index:
            expected = True
        elif from_index is not None and resume:
            expected = False
        else:
            expected = status != SUCCEEDED

        first = implement_workflow._should_run(
            state, from_index, index, names[index], resume=resume
        )
        second = implement_workflow._should_run(
            state, from_index, index, names[index], resume=resume
        )
        assert first is expected
        assert second is first
        assert state.stages == stages_before


def test_every_should_run_call_site_threads_the_resume_flag() -> None:
    """X6.1 req 3: all four dispatch sites pass ``planned.request.resume``.

    The `pr`/post-PR sites cannot be told apart by a behaviour test here (no *registry*
    stage is declared after I6, so ``--from`` cannot name one), but they are inside §9.4's
    universal rule: forgetting the flag there would re-run a failed earlier `pr`/post-PR
    stage while every main-loop stage skips. The structural check is their contract.
    """
    parameter = inspect.signature(implement_workflow._should_run).parameters["resume"]
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY

    calls = [
        node
        for node in ast.walk(_source())
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_should_run"
    ]
    assert len(calls) == 4
    for call in calls:
        assert [keyword.arg for keyword in call.keywords] == ["resume"]
        assert ast.unparse(call.keywords[0].value) == "planned.request.resume"


def test_forced_by_from_matches_the_plan_index_not_a_registry_position() -> None:
    """Hand-calculated spec example of Z26's forced-stage identity (both dispatch paths)."""
    entry = SimpleNamespace(name="update-architecture")

    # The plan index forces the stage at that position.
    assert implement_workflow._forced_by_from(
        entry, 3, from_index=3, from_stage="update-architecture"
    )
    # The registry-name fallback forces the named stage even where its index was looked up
    # elsewhere — the parallel member lookup — but never a *different* stage.
    assert implement_workflow._forced_by_from(
        entry, 4, from_index=3, from_stage="update-architecture"
    )
    assert not implement_workflow._forced_by_from(
        SimpleNamespace(name="test"), 4, from_index=3, from_stage="update-architecture"
    )


def test_forced_by_from_is_false_without_a_named_stage() -> None:
    """Fail-closed: an unresolvable ``--from`` forces nothing and no stage bypasses its own
    ``when_paths`` check.

    A forced stage short-circuits before the change set is read; defaulting the decision to
    ``True`` anywhere would silently make every path-scoped stage unconditional.
    """
    for index in range(len(REGISTRY_PLAN)):
        entry = SimpleNamespace(name=REGISTRY_PLAN[index])
        assert not implement_workflow._forced_by_from(
            entry, index, from_index=None, from_stage=None
        )
    # `from_index is None` also covers `--from` naming a stage this run's plan dropped: an
    # unresolvable name forces nothing (it keeps every stage's own skip decision).
    assert not implement_workflow._forced_by_from(
        SimpleNamespace(name="update-architecture"),
        3,
        from_index=None,
        from_stage="update-architecture",
    )


# --------------------------------------------------------------------------- #
# 07-C8 / §17 Z59: I1's postcondition — a success that changed nothing is a failure
# --------------------------------------------------------------------------- #


def test_the_implementation_postcondition_fails_a_worktree_that_did_not_change(
    tmp_path: Path,
) -> None:
    """Z59: 07-C5.2's first stop, caught in one check instead of 15 minutes of agent time.

    The implementer exited 0 and reported that it had stopped to ask two owner questions;
    the workflow recorded `succeeded` because a zero exit was the only signal it had. The
    closure is `StageSpec.verify`, which `run_stage` evaluates after Pi reports success, and
    both `HEAD` and the porcelain status are compared so a self-commit counts as work.
    """
    _bare, control = _make_bare_with_control(tmp_path)
    worktree, _prompt = _make_task_worktree(control)
    before = implement_workflow._worktree_state(worktree)
    check = implement_workflow._changed_since(worktree, before)

    assert "changed nothing" in (check() or "")

    (worktree / "f.txt").write_text("implemented\n", encoding="utf-8")
    assert check() is None

    # A stage that commits its own work changes HEAD, and that is a change too.
    before_commit = implement_workflow._worktree_state(worktree)
    commit_check = implement_workflow._changed_since(worktree, before_commit)
    from aidw import git as git_module

    assert git_module.commit_paths(worktree, ["f.txt"], "work")
    assert commit_check() is None


def test_the_implementation_postcondition_is_attached_once_and_only_to_i1(
    tmp_path: Path,
) -> None:
    """Z59: one attachment, on I1, and a repo-declared `verify` is never replaced."""
    _bare, control = _make_bare_with_control(tmp_path)
    worktree, _prompt = _make_task_worktree(control)
    plan = [
        StageSpec(
            name=implement_workflow.IMPLEMENT_STAGE_NAME,
            agent_id="implementer",
            prompt=Path("p.md"),
            variables=[],
            id="I1",
        ),
        StageSpec(
            name=implement_workflow.TEST_STAGE_NAME,
            agent_id="tester",
            prompt=Path("p.md"),
            variables=[],
            id="I2",
        ),
    ]

    attached = implement_workflow._require_a_changed_tree(plan, worktree)

    assert attached[0].verify is not None
    assert attached[1].verify is None
    assert plan[0].verify is None  # pure: the input plan is never mutated

    declared = lambda: "a repo's own postcondition"  # noqa: E731 - identity, not style
    kept = implement_workflow._require_a_changed_tree(
        [replace(plan[0], verify=declared)], worktree
    )
    assert kept[0].verify is declared
