"""Structural contract for the 06-M1.9 phase decomposition of ``prompt`` (docs/specs/08-decisions.md §17 Z23(a)).

``aidw/workflows/prompt.py:run`` is a short driver that sequences named module-level phases,
each carrying its own docstring and a line budget, and the ``while True`` revision loop's
body lives in a module-level ``_revise_once(...) -> Continue|Stop`` that is a mini-driver
over named round phases. Nothing about the workflow's observable behaviour changes — every
exit code, printed byte, gated stage, dry-run plan line and recorded ``state.json``/
``run.log`` shape is pinned by the M1.2 split modules (``tests/test_prompt_workflow_*.py``)
and they stay green unrebaselined.

This module owns the **structural** half of the contract, which those behaviour modules
cannot see:

* ``run``'s public keyword-only signature and ``-> int``;
* the module-level ``_phase_*`` set, each with a docstring and its line budget — the driver
  phases ``run`` sequences and the round sub-phases ``_revise_once`` sequences, pinned as two
  tuples whose union is the whole enumeration;
* the driver's own budget, and that it contains no nested function (the hoisted closures);
* the loop protocol Z23 fixes — ``Continue`` (whose ``converged`` flag is the loop's
  successful end) and ``Stop`` (carrying the exit code) — plus the frozen phase-result
  records, the mutable ``_Loop`` carrier that replaces the old loop locals and the mutable
  ``_Selection`` record that replaces the ``nonlocal`` ``forced_position``;
* the module-global monkeypatch seams the existing tests patch (``run_stage``,
  ``create_run``, ``load_tasks``, ``derive_branch_name``);
* the module-level names and values the existing tests read (Requirement 2).

Fail-closed behaviour is deliberately proved where it already lived before this task and is
not duplicated here: the ``blocked:`` report, the terminal review, the spec-gap and M2 stops,
the gate denial and the resume-drift guard are pinned by
``tests/test_prompt_workflow_revision_loop.py``/``_resume.py``/``_preflight.py``, and the
revision budget and recorded outcomes by ``tests/test_prompt_workflow_budget.py`` and
``tests/test_prompt_workflow_identity.py``.
"""

from __future__ import annotations

import ast
import inspect
import random
from dataclasses import FrozenInstanceError, dataclass, fields, is_dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aidw.state import SUCCEEDED, RunState, StageRecord
from aidw.verdict import APPROVE
from aidw.workflows import prompt as prompt_workflow
from aidw.workflows import citations

# --------------------------------------------------------------------------- #
# The pinned phase pipeline (docs/specs/08-decisions.md §17 Z23(a); prompt-fixed names)
# --------------------------------------------------------------------------- #

#: The phases ``run`` itself sequences, in order. Guard (b) of the task prompt fixes the
#: region→phase mapping: the shared ladder + path check + roadmap resolution; the
#: continuation/takeover settlement with its usage errors and budget; the base-branch
#: refusals; the ladder's remainder and the resume confirmation; the worktree locate; the
#: lock; the run record + stage selection; the author round; the dry-run terminal; the prompt
#: verification; the revision loop; the post-loop half. The preflight and base-branch
#: regions each exceeded the ~100-line budget as one function, so they are split where their
#: own concern ends — the roadmap resolution, the resume confirmation and the author round
#: are separate phases — rather than compressed.
DRIVER_PHASES = (
    "_phase_preflight",
    "_phase_continuation",
    "_phase_base",
    "_phase_confirm",
    # 07-C8.3: the committed preflight report is read *inside* `_phase_base`'s ladder, so
    # there is no pre-worktree stage left; branch setup follows the confirmation.
    "_phase_worktree",
    # 04-X4.1: the task's own implementation-results directory is created between the
    # worktree locate and the lock, so the author has somewhere AIDT owns to write.
    "_phase_prompt_dir",
    "_phase_lock",
    "_phase_open",
    "_phase_author",
    "_phase_dry_run",
    "_phase_prompt",
    "_phase_revise",
    "_phase_post_loop",
)

#: The round sub-phases ``_revise_once`` sequences, in fail-closed order. The revision
#: loop's ~500-line body could not be extracted whole within the ~100-line phase budget, so
#: the interior is sub-split the way the roadmap's M1.9 note sanctions.
ROUND_PHASES = (
    "_phase_round_review",
    "_phase_round_guard",
    "_phase_round_classify",
    "_phase_round_contradiction",
    "_phase_round_verdict",
    "_phase_round_batch",
    "_phase_round_fix",
    "_phase_round_reconcile",
)

#: The hoisted in-function helpers from before this task (06-M1.9 req 4). Each must be a
#: module-level function now, never a closure inside ``run``.
HOISTED_HELPERS = ("note_from", "should_run", "execute_fix")

#: The two variants Z23 fixes for the loop protocol (06-M1.9 req 3).
LOOP_PROTOCOL = ("Continue", "Stop")

#: The frozen records handed phase→phase, plus the round phases' early-exit marker.
RESULT_DATACLASSES = (
    "_Stop",
    "_Preflight",
    "_Continuation",
    "_Base",
    "_Located",
    "_Locked",
    "_Opened",
    "_Authored",
    "_Prompted",
    "_Reviewed",
    "_Converged",
    "_Fix",
)

#: The one **mutable** loop carrier (06-M1.9 req 4). Its fields are pinned because dropping
#: one silently breaks the recorded per-round summary (``rounds``/``revisions``), the
#: terminal-review rule (``revisions``) or the post-loop verdict line.
LOOP_CARRIER_FIELDS = (
    "review_index",
    "revisions",
    "rounds",
    "fix_batches",
    "baseline_prompt",
    "previous_review_text",
    "verdict",
    "review_text",
)

#: The other mutable record: the two forcing stage positions the ``nonlocal`` closures used
#: to hold. Dropping one silently forces the wrong stage on a ``--from``/resume re-run.
SELECTION_FIELDS = ("resume_position", "forced_position")

#: ``run``'s line budget and each phase's (06-M1.9's Done-when: ~80 / ~100).
#: Re-baselined 80 -> 85 by 10-OB1.2: docs/specs/run-observability.md §3.3 (Z88(c))
#: puts the run's final `status:` line at the driver's one exit edge, so the `finally`
#: reports it for the success return and every phase `_Stop` alike. The driver still only
#: sequences phases plus that one reporting call; the budget was not narrowed.
DRIVER_LINE_BUDGET = 85
PHASE_LINE_BUDGET = 100

#: Every module-global name the existing prompt tests patch or read (06-M1.9 req 7).
MONKEYPATCH_SEAMS = ("run_stage", "create_run", "load_tasks", "derive_branch_name")


def _functions(source: ast.Module) -> dict[str, ast.FunctionDef]:
    return {
        node.name: node for node in source.body if isinstance(node, ast.FunctionDef)
    }


def _classes(source: ast.Module) -> dict[str, ast.ClassDef]:
    return {node.name: node for node in source.body if isinstance(node, ast.ClassDef)}


def _line_count(node: ast.FunctionDef) -> int:
    return node.end_lineno - node.lineno + 1


def _source() -> ast.Module:
    return ast.parse(Path(prompt_workflow.__file__).read_text(encoding="utf-8"))


def _called_globals(node: ast.AST, names: tuple[str, ...]) -> list[str]:
    """The module-global ``names`` a function calls, in first-call order (AST order)."""
    calls = [
        (child.lineno, child.col_offset, child.id)
        for child in ast.walk(node)
        if isinstance(child, ast.Name) and child.id in names
    ]
    order: list[str] = []
    for _line, _column, name in sorted(calls):
        if name not in order:
            order.append(name)
    return order


# --------------------------------------------------------------------------- #
# The public seam and the phase shape
# --------------------------------------------------------------------------- #


def test_prompt_driver_contract_and_phase_shape() -> None:
    """Z23(a): the public seam, the module-global seams and the phase budgets."""
    signature = inspect.signature(prompt_workflow.run)
    assert str(signature) == (
        "(*, phase: 'str', epic: 'str', task: 'str', repo: 'TargetRepo', aidt: "
        "'ToolkitPaths', workspace: 'WorkspacePaths', label: 'str | None' = None, "
        "approve_all: 'bool' = False, skip_gates: 'list[str] | None' = None, "
        "deny_gates: 'list[str] | None' = None, gate_default: 'str | None' = None, "
        "require_approval: 'bool' = False, strict: 'bool' = False, dry_run: 'bool' = "
        "False, no_fetch: 'bool' = False, allow_incomplete_prereqs: 'bool' = False, "
        "max_revisions: 'int | None' = None, resume: 'bool' = False, from_stage: "
        "'str | None' = None, from_prompt: 'Path | None' = None, stream: 'bool' = False) "
        "-> 'int'"
    )
    assert list(signature.parameters) == [
        "phase",
        "epic",
        "task",
        "repo",
        "aidt",
        "workspace",
        "label",
        "approve_all",
        "skip_gates",
        "deny_gates",
        "gate_default",
        "require_approval",
        "strict",
        "dry_run",
        "no_fetch",
        "allow_incomplete_prereqs",
        "max_revisions",
        "resume",
        "from_stage",
        "from_prompt",
        "stream",
    ]
    assert [
        parameter.kind for parameter in signature.parameters.values()
    ] == [inspect.Parameter.KEYWORD_ONLY] * 21
    assert signature.return_annotation == "int"

    functions = _functions(_source())
    phases = tuple(
        name
        for name in functions
        if name.startswith("_phase_") or name == "_revise_once"
    )
    # A rename, a dropped phase, a re-scoped one or a buried helper fails here instead of
    # silently changing the shape: the enumeration is exactly the union of the two pinned
    # tuples (the precedent's `ALL_PHASES` shape).
    assert set(phases) == set(DRIVER_PHASES) | set(ROUND_PHASES) | {"_revise_once"}
    assert all(ast.get_docstring(functions[name]) for name in phases)
    assert _line_count(functions["run"]) <= DRIVER_LINE_BUDGET
    assert all(
        _line_count(functions[name]) <= PHASE_LINE_BUDGET
        for name in (*DRIVER_PHASES, *ROUND_PHASES, "_revise_once")
    )

    # Requirement 4: the closures are gone — the driver owns no nested function or lambda,
    # and each hoisted helper is a module-level function.
    assert not [
        node
        for node in ast.walk(functions["run"])
        if isinstance(node, (ast.FunctionDef, ast.Lambda))
        and node is not functions["run"]
    ]
    assert all(name in functions for name in HOISTED_HELPERS)

    # Requirement 2/7: the names the existing tests read and patch stay module-global.
    assert all(name in prompt_workflow.__dict__ for name in MONKEYPATCH_SEAMS)
    assert prompt_workflow.GATE == "approve-task-prompt"
    assert prompt_workflow.SPEC_GAP_MECHANISM == "spec-gap"
    assert prompt_workflow.UNCLASSIFIED_MECHANISM == "unclassified"
    assert prompt_workflow.REMOTE == "origin"
    assert prompt_workflow.EXIT_REFUSED == 4
    assert prompt_workflow._DIFF_EMPTY
    assert prompt_workflow._EVIDENCE_UNAVAILABLE
    assert prompt_workflow._SECTION_RE.search("§8.1")
    for name in (
        "canonical_prompt_rel",
        "prompt_stage_position",
        "is_from_stage",
        "effective_max_revisions",
        "review_loop_block",
        "_loop_summary",
        "_check_conciseness",
        "_commit_reviewed_prompt",
        "_recorded_fix_rounds",
        "_reconcile_recorded_fixes",
        "blocked_resume_reason",
        "worktree_clear_commands",
        "_render_cited_specs",
        "_canonical_number",
        "_gate_block",
        "spec_document_number",
        "run_stage",
        "create_run",
        "load_tasks",
        "derive_branch_name",
    ):
        assert callable(getattr(prompt_workflow, name))
    # Z81(b): this reader moved to ``citations``; the reference must not depend on the
    # prompt module's re-import style, so it is asserted on its own home.
    assert callable(citations._spec_feasibility_gaps)


def test_driver_sequences_every_driver_phase_in_pipeline_order() -> None:
    """The driver is sequencing only: each driver phase is called once, in §8.1's order."""
    functions = _functions(_source())
    assert _called_globals(functions["run"], DRIVER_PHASES) == list(DRIVER_PHASES)


def test_revise_once_sequences_the_round_phases_in_fail_closed_order() -> None:
    """Z23(a): the extracted loop body is a mini-driver over the round phases, in order.

    ``_revise_once`` calls each round phase's name as a module global (the same seam the
    shape test's fakes and ``run_stage``'s patch rely on), and ``_phase_revise`` is the only
    caller of ``_revise_once`` — the loop cannot regain an inline body. No phase calls
    another phase by name: only the two drivers sequence.
    """
    functions = _functions(_source())
    assert _called_globals(functions["_revise_once"], ROUND_PHASES) == list(ROUND_PHASES)
    assert _called_globals(functions["_phase_revise"], ("_revise_once",)) == [
        "_revise_once"
    ]
    for name in (*DRIVER_PHASES, *ROUND_PHASES):
        assert name not in _called_globals(functions[name], (name,))


def test_the_seams_are_called_as_module_globals() -> None:
    """Requirement 7: a qualified or aliased call would silently defeat the monkeypatches.

    ``run_stage`` is patched on ``aidw.workflows.prompt`` in every prompt test module,
    ``create_run``/``load_tasks``/``derive_branch_name`` in the refusal tests. An attribute
    call (``runner.run_stage``) or a renamed import alias runs a real stage — a real Pi
    model, which no test may do — or reads real roadmap/git state in the suite.
    """
    source = _source()
    for node in ast.walk(source):
        if isinstance(node, ast.ImportFrom):
            assert all(
                alias.asname is None
                for alias in node.names
                if alias.name in MONKEYPATCH_SEAMS
            )
        if isinstance(node, ast.Attribute):
            assert node.attr not in MONKEYPATCH_SEAMS

    # Each seam resolves as a bare module global: a call (`run_stage(...)`) or a value
    # (`(planned_run if dry_run else create_run)(...)`), never an attribute.
    bare_names = {
        node.id for node in ast.walk(source) if isinstance(node, ast.Name)
    }
    assert set(MONKEYPATCH_SEAMS) <= bare_names


def test_every_phase_result_is_a_frozen_dataclass_and_stop_carries_the_code() -> None:
    """Phase results are immutable values; the loop protocol is ``Continue``/``Stop`` (req 3)."""
    for name in RESULT_DATACLASSES:
        cls = getattr(prompt_workflow, name)
        assert is_dataclass(cls), name
        assert cls.__dataclass_params__.frozen, name

    stop = prompt_workflow._Stop(3)
    with pytest.raises(FrozenInstanceError):
        stop.code = 0  # type: ignore[misc]

    classes = _classes(_source())
    assert [name for name in LOOP_PROTOCOL if name in classes] == list(LOOP_PROTOCOL)
    for name in LOOP_PROTOCOL:
        cls = getattr(prompt_workflow, name)
        assert is_dataclass(cls), name
        assert cls.__dataclass_params__.frozen, name

    # `Stop` carries the exit code; the converged outcome is a flag on `Continue`, never a
    # third variant and never a `Stop` (a stopped converged run would record a spurious
    # `_mark_blocked`, deny the gate and return 3 instead of committing and returning 0).
    assert [field.name for field in fields(prompt_workflow.Stop)] == ["code"]
    assert [field.name for field in fields(prompt_workflow.Continue)] == ["converged"]
    assert prompt_workflow.Stop(3) == prompt_workflow.Stop(3)
    assert prompt_workflow.Stop(3) != prompt_workflow.Stop(1)
    assert prompt_workflow.Continue(converged=True) != prompt_workflow.Continue()
    assert prompt_workflow.Continue().converged is False

    # The prompted run threads its records rather than copying them, so a phase reads one
    # resolution; `opened` is the property every round phase dereferences.
    assert isinstance(
        inspect.getattr_static(prompt_workflow._Prompted, "opened"), property
    )


def test_the_loop_carrier_is_the_one_mutable_record_and_carries_the_whole_position() -> None:
    """Req 4's trap: the cross-iteration state is threaded, not captured in a closure."""
    carrier = prompt_workflow._Loop
    assert is_dataclass(carrier)
    assert not carrier.__dataclass_params__.frozen
    assert [field.name for field in fields(carrier)] == list(LOOP_CARRIER_FIELDS)
    loop = carrier()
    # A fresh loop is the empty run: round 1 (the review phase increments first), no
    # revision, no rounds, no batches, no baseline, no previous review and no verdict.
    assert (
        loop.review_index,
        loop.revisions,
        loop.rounds,
        loop.fix_batches,
        loop.baseline_prompt,
        loop.previous_review_text,
        loop.verdict,
        loop.review_text,
    ) == (0, 0, [], [], None, None, None, "")
    # The two lists are per-instance, so one run's rounds never leak into another's.
    assert loop.rounds is not carrier().rounds

    selection = prompt_workflow._Selection
    assert is_dataclass(selection)
    assert not selection.__dataclass_params__.frozen
    assert [field.name for field in fields(selection)] == list(SELECTION_FIELDS)
    fresh = selection()
    assert (fresh.resume_position, fresh.forced_position) == (None, None)


# --------------------------------------------------------------------------- #
# The hoisted helpers: the closures' state is threaded, and only it is mutated
# --------------------------------------------------------------------------- #


def _request(**overrides: Any) -> Any:
    """A CLI invocation record carrying only the flags the hoisted helpers read."""
    fields_: dict[str, Any] = {
        "phase": "03",
        "epic": "E4",
        "task": "E4.1",
        "repo": None,
        "aidt": None,
        "workspace": None,
        "label": None,
        "approve_all": False,
        "skip_gates": frozenset(),
        "deny_gates": frozenset(),
        "gate_default": None,
        "require_approval": False,
        "strict": False,
        "dry_run": False,
        "no_fetch": False,
        "allow_incomplete_prereqs": False,
        "max_revisions": None,
        "resume": False,
        "from_stage": None,
        "from_prompt": None,
        "stream": False,
    }
    fields_.update(overrides)
    return prompt_workflow._Request(**fields_)


class _RecordingLogger:
    """The ``info`` half of a run logger, keeping the lines instead of writing them."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def info(self, message: str) -> None:
        self.lines.append(message)


def test_note_from_forces_the_position_only_on_encounter_and_in_a_real_run() -> None:
    """Hand-calculated example: ``--from``'s position is forced once, on *encounter*.

    The closure this replaced held ``forced_position`` in a ``nonlocal``; a hoisted helper
    that read the wrong record would silently force the wrong stage (H1.2 req 5). Nothing
    but ``forced_position`` may change, and a ``--dry-run`` never forces one — a dry run
    plans the fresh baseline.
    """
    logger = _RecordingLogger()
    request = _request(from_stage="task-review-2")
    selection = prompt_workflow._Selection()

    # An unrelated stage is not the `--from` target: no position, no log line.
    prompt_workflow.note_from(selection, "task-prompt", request=request, logger=logger)
    assert selection.forced_position is None
    assert logger.lines == []

    # The named stage is the target: its position is forced and the override is logged.
    prompt_workflow.note_from(selection, "task-review-2", request=request, logger=logger)
    assert selection.forced_position == prompt_workflow.prompt_stage_position(
        "task-review-2"
    )
    assert logger.lines == ["--from task-review-2: re-running from task-review-2"]
    assert selection.resume_position is None

    # A dry run validates the flag but never applies it to the plan.
    dry = prompt_workflow._Selection()
    prompt_workflow.note_from(
        dry,
        "task-review-2",
        request=_request(from_stage="task-review-2", dry_run=True),
        logger=logger,
    )
    assert (dry.resume_position, dry.forced_position) == (None, None)
    assert len(logger.lines) == 1


def test_should_run_reads_the_selection_and_the_record_without_mutating_either() -> None:
    """Purity: the skip decision is a function of the position bounds and the record.

    A stage at or after a forcing position runs even when its record says ``succeeded``;
    every other stage keeps ``record is not succeeded``. Repeating the call returns the same
    answer and touches neither the selection nor the run state (H1.2 req 4/5).
    """
    state = RunState(
        run_id="test-run", workflow="prompt", created_at="2026-01-01T00:00:00Z",
        repo_root="/repo",
    )
    state.record_stage(
        StageRecord(
            name="task-review-2", agent="task-reviewer", model="test/model",
            status=SUCCEEDED,
        )
    )
    before = list(state.stages)
    selection = prompt_workflow._Selection()

    # Nothing forces the stage and its record succeeded: it is reused, not re-run.
    assert prompt_workflow.should_run(selection, state, "task-review-2") is False
    # An unrecorded stage always runs.
    assert prompt_workflow.should_run(selection, state, "task-review-3") is True

    selection.forced_position = prompt_workflow.prompt_stage_position("task-review-1")
    # Position 2 is at or after the forced position 1: the record no longer decides.
    assert prompt_workflow.should_run(selection, state, "task-review-2") is True
    assert prompt_workflow.should_run(selection, state, "task-review-2") is True
    assert selection == prompt_workflow._Selection(
        resume_position=None,
        forced_position=prompt_workflow.prompt_stage_position("task-review-1"),
    )
    assert state.stages == before


# --------------------------------------------------------------------------- #
# The loop protocol, exercised through `_revise_once`'s return edge
# --------------------------------------------------------------------------- #


def _reviewed(*, findings_count: int = 0) -> Any:
    """A review result for a round that ran here: no findings, no problems."""
    return prompt_workflow._Reviewed(
        name="task-review-1",
        verdict=APPROVE,
        findings=[],
        problems=[],
        findings_count=findings_count,
        blocking=[],
        could_fix=[],
        review_ran=True,
        replay_only=False,
    )


def _batch(fix_count: int = 0) -> Any:
    """A fix batch result: the reconcile spec is opaque to the protocol's return edge."""
    return prompt_workflow._Fix(
        fix_specs=(),
        reconcile_spec=None,  # type: ignore[arg-type]
        fix_stage_count=fix_count,
        briefs={},
        unparseable=False,
        problems=[],
        blocking=[],
        could_fix=[],
    )


def _install_rounds(monkeypatch, results: dict[str, Any]) -> list[str]:
    """Install one fake per round phase; each records its call and returns its result.

    The fakes are installed on the module, so this also proves ``_revise_once`` resolves the
    round phases as module globals rather than through a local binding.
    """
    calls: list[str] = []

    def _fake(name: str):
        def _call(*_args: Any, **_kwargs: Any) -> Any:
            calls.append(name)
            return results[name]

        return _call

    for name in ROUND_PHASES:
        monkeypatch.setattr(prompt_workflow, name, _fake(name))
    return calls


def _fixing_round(**overrides: Any) -> dict[str, Any]:
    """The happy-path round: a review with findings, no stop, one fix stage and a reconcile."""
    results: dict[str, Any] = {
        "_phase_round_review": _reviewed(findings_count=2),
        "_phase_round_guard": None,
        "_phase_round_classify": None,
        "_phase_round_contradiction": None,
        "_phase_round_verdict": None,
        "_phase_round_batch": _batch(1),
        "_phase_round_fix": None,
        "_phase_round_reconcile": None,
    }
    results.update(overrides)
    return results


def test_revise_once_translates_round_outcomes_to_the_loop_protocol(monkeypatch) -> None:
    """Hand-calculated spec example: the three outcomes Z23's ``Continue|Stop`` covers.

    (a) an ``Approve`` review → ``_Converged`` → the **converged** flagged ``Continue`` (the
    driver then runs the post-loop and returns 0, never a stop); (b) a round phase stopped
    the run → the loop ``Stop`` carrying the round's own code; (c) a fixing round → a plain
    ``Continue`` (round again) with the round recorded in the carrier.
    """
    loop = prompt_workflow._Loop()

    # (a) converged: the review approved, so nothing is fixed.
    results = _fixing_round(_phase_round_verdict=prompt_workflow._Converged())
    calls = _install_rounds(monkeypatch, results)
    converged = prompt_workflow._revise_once(None, loop)  # type: ignore[arg-type]
    assert converged == prompt_workflow.Continue(converged=True)
    assert not isinstance(converged, prompt_workflow.Stop)
    assert calls == [
        "_phase_round_review",
        "_phase_round_guard",
        "_phase_round_classify",
        "_phase_round_contradiction",
        "_phase_round_verdict",
    ]
    # A converged round records no fix work and mutates nothing else.
    assert (loop.revisions, loop.rounds) == (0, [])

    # (b) a round phase stopped the run: its code is carried out unchanged.
    results = _fixing_round(_phase_round_contradiction=prompt_workflow._Stop(3))
    calls = _install_rounds(monkeypatch, results)
    stopped = prompt_workflow._revise_once(None, loop)  # type: ignore[arg-type]
    assert stopped == prompt_workflow.Stop(3)
    assert calls == [
        "_phase_round_review",
        "_phase_round_guard",
        "_phase_round_classify",
        "_phase_round_contradiction",
    ]

    # (c) a fixing round: fix batch, fix stages, reconcile, then the round is recorded.
    calls = _install_rounds(monkeypatch, _fixing_round())
    again = prompt_workflow._revise_once(None, loop)  # type: ignore[arg-type]
    assert again == prompt_workflow.Continue()
    assert again.converged is False
    assert calls == list(ROUND_PHASES)
    assert loop.rounds == [(loop.review_index, 2, 1)]


#: Pinned property-sweep parameters (``hypothesis`` is not a dependency — docs/specs/07-quality.md §15,
#: AGENTS.md — so the sweep is a fixed seed and an explicit run count).
REVISE_PROPERTY_SEED = 60_919
REVISE_PROPERTY_NUM_RUNS = 80
REVISE_STOP_CODES = (1, 3, 4)


def test_property_a_round_stop_is_carried_out_unchanged_and_nothing_after_it_runs(
    monkeypatch,
) -> None:
    """Metamorphic sweep: for every stop position and code, ``Stop`` carries it and the
    later round phases never run.

    Purity: every phase is a fake that only appends to ``calls``, so the ``_Loop`` and
    ``_Selection`` the sweep hands in must come back untouched — the protocol's return edge
    carries the outcome, not the loop's position (which only the real round phases mutate).
    """
    rng = random.Random(REVISE_PROPERTY_SEED)
    for _ in range(REVISE_PROPERTY_NUM_RUNS):
        position = rng.randrange(len(ROUND_PHASES))
        code = rng.choice(REVISE_STOP_CODES)

        results = _fixing_round()
        results[ROUND_PHASES[position]] = prompt_workflow._Stop(code)
        calls = _install_rounds(monkeypatch, results)

        loop = prompt_workflow._Loop()
        outcome = prompt_workflow._revise_once(None, loop)  # type: ignore[arg-type]

        assert isinstance(outcome, prompt_workflow.Stop)
        assert outcome.code == code
        # The stopped round ran its own phase and nothing after it.
        assert calls == list(ROUND_PHASES[: position + 1])
        assert calls[-1] == ROUND_PHASES[position]
        assert (
            loop.review_index,
            loop.revisions,
            loop.rounds,
            loop.fix_batches,
            loop.baseline_prompt,
            loop.previous_review_text,
            loop.verdict,
            loop.review_text,
        ) == (0, 0, [], [], None, None, None, "")


# --------------------------------------------------------------------------- #
# The round-batch phase's stored value object (review follow-up PR #198, finding F1)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _HashableFinding:
    """A stand-in for ``ParsedFinding`` at an untyped seam: hashable, so the batch's own
    value semantics (hash/equality) can be asserted through the real phase. ``ParsedFinding``
    is itself unhashable (plain ``@dataclass``), which is exactly why the batch's *fields*
    must not add a second, fixable hashability break on top."""


def test_the_round_batch_phase_stores_a_tuple_held_hashable_fixbatch(
    monkeypatch, tmp_path
) -> None:
    """Regression (PR #198, F1): the round-batch phase coerces the review's lists to tuples.

    ``stage_registry.FixBatch`` is a frozen value object declaring
    ``tuple[ParsedFinding, ...]`` fields; the refactor passed ``_Reviewed``'s lists straight
    through, so a loop-produced batch was unhashable and compared unequal to the identical
    tuple-held batch. The phase must store the coerced form, and the expansion must see
    exactly the batch the loop recorded.
    """
    finding = _HashableFinding()
    reviewed = prompt_workflow._Reviewed(
        name="task-review-1",
        verdict="Rework",
        findings=[finding],  # type: ignore[list-item]
        problems=[],
        findings_count=1,
        blocking=[finding],  # type: ignore[list-item]
        could_fix=[finding],  # type: ignore[list-item]
        review_ran=True,
        replay_only=False,
    )
    loop = prompt_workflow._Loop()
    # The review phase increments the index first (a fresh loop is round 1), so a round in
    # flight carries review_index=1 and its review stage is ``task-review-1``.
    loop.review_index = 1
    loop.review_text = "review body"
    prompt_path = tmp_path / "prompt.md"
    prompt_path.write_text("the prompt", encoding="utf-8")

    fix_spec = SimpleNamespace(id="P2-fix", name="task-review-fixes-1-1")
    reconcile_spec = SimpleNamespace(
        id=prompt_workflow.stage_registry.PROMPT_RECONCILE,
        name="task-review-reconcile-1",
    )
    specs = {
        "task-prompt": SimpleNamespace(id="P1", name="task-prompt"),
        reviewed.name: SimpleNamespace(id="P2", name="task-review-1"),
        fix_spec.name: fix_spec,
        reconcile_spec.name: reconcile_spec,
        "task-review-2": SimpleNamespace(id="P2", name="task-review-2"),
    }
    seen_rounds: list[list[Any]] = []

    def _fake_prompt_plan(**kwargs: Any) -> tuple[dict[str, Any], dict[str, str]]:
        seen_rounds.append(kwargs["rounds"])
        return specs, {}

    monkeypatch.setattr(prompt_workflow, "_prompt_plan", _fake_prompt_plan)
    opened = SimpleNamespace(
        preflight=SimpleNamespace(resolved_config=None),
        request=SimpleNamespace(
            aidt=SimpleNamespace(root="/toolkit"),
            phase="03",
            epic="E4",
            task="E4.1",
        ),
        continuation=SimpleNamespace(loop_max_revisions=3),
        located=SimpleNamespace(target=SimpleNamespace(root="/target")),
    )
    prompted = SimpleNamespace(
        prompt_path=prompt_path,
        rel="03-E4/E4.1/prompt.md",
        opened=opened,
    )

    result = prompt_workflow._phase_round_batch(
        prompted, loop, reviewed  # type: ignore[arg-type]
    )

    assert isinstance(result, prompt_workflow._Fix)
    assert (result.fix_specs, result.reconcile_spec) == ((fix_spec,), reconcile_spec)
    assert loop.revisions == 1
    (batch,) = loop.fix_batches
    # The stored batch holds tuples, not the review's lists…
    assert isinstance(batch.blocking, tuple)
    assert isinstance(batch.could_fix, tuple)
    # …so it hashes (a list-held batch raises TypeError) and equals — rather than merely
    # resembling — the identical tuple-held batch.
    expected = prompt_workflow.stage_registry.FixBatch(
        review_text="review body",
        blocking=(finding,),
        could_fix=(finding,),
        unparseable=False,
    )
    assert batch == expected
    assert hash(batch) == hash(expected)
    # The expansion saw exactly the batch the loop stored, not a second copy.
    assert seen_rounds == [[batch]]
