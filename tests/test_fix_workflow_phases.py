"""Structural contract for the 06-M1.8 phase decomposition of ``fix`` (docs/specs/08-decisions.md §17 Z23(a)).

``aidw/workflows/fix.py:run`` is a short driver that sequences named module-level phases,
each carrying its own docstring and a line budget, and the ``while True`` revision loop's
body lives in a module-level ``_revise_once(...) -> Continue|Stop`` that is a mini-driver
over named round phases. Nothing about the workflow's observable behaviour changes — every
exit code, printed byte, gated stage, dry-run plan line and recorded ``state.json``/
``run.log`` shape is pinned by the M1.3 split modules (``tests/test_fix_workflow_*.py``) and
they stay green unrebaselined.

This module owns the **structural** half of the contract, which those behaviour modules
cannot see:

* ``run``'s public keyword-only signature and ``-> int``;
* the module-level ``_phase_*`` set, each with a docstring and its line budget — the driver
  phases ``run`` sequences and the round sub-phases ``_revise_once`` sequences, pinned as two
  tuples whose union is the whole enumeration;
* the driver's own budget, and that it contains no nested function (the hoisted closures);
* the loop protocol Z23 fixes — ``Continue`` (whose ``converged`` flag is the loop's
  successful end) and ``Stop`` (carrying the exit code) — plus the frozen phase-result
  records and the mutable ``_Loop`` carrier that replaces the old closures;
* the module-global monkeypatch seams the existing tests patch (``run_stage``,
  ``load_all``);
* the module-level names and values the existing tests read (Requirement 2).

Fail-closed behaviour is deliberately proved where it already lived before this task and is
not duplicated here: a withheld tick leaves the roadmap byte-identical
(``tests/test_fix_workflow_roadmap_tick.py``), entries recorded with no verified push exit 1
and close nothing (``tests/test_fix_workflow_commit_push_close.py``), an empty run records
``iterations == 0`` and no tick (``tests/test_fix_workflow_selection.py``), and the loop's
own fail-closed order is pinned by ``tests/test_fix_workflow_revision_loop.py``.
"""

from __future__ import annotations

import ast
import inspect
import random
from dataclasses import FrozenInstanceError, fields, is_dataclass
from pathlib import Path
from typing import Any

import pytest

from aidw import findings as findings_mod
from aidw.state import SUCCEEDED, StageRecord
from aidw.verdict import APPROVE
from aidw.workflows import fix as fix_workflow

# --------------------------------------------------------------------------- #
# The pinned phase pipeline (docs/specs/08-decisions.md §17 Z23(a); prompt-fixed names)
# --------------------------------------------------------------------------- #

#: The phases ``run`` itself sequences, in order. Guard (b) of the task prompt fixes the
#: region→phase mapping: shared ladder + §8.4 refusals, worktree locate, lock, open, dry-run
#: terminal, the entry approval round, the revision loop and the post-loop half.
DRIVER_PHASES = (
    "_phase_preflight",
    "_phase_worktree",
    "_phase_lock",
    "_phase_open",
    "_phase_dry_run",
    "_phase_initial_approval",
    "_phase_revise",
    "_phase_post_loop",
)

#: The round sub-phases ``_revise_once`` sequences, in fail-closed order. The revision
#: loop's ~293-line body could not be extracted whole within the ~100-line phase budget, so
#: the interior is sub-split the way the roadmap's M1.9 note sanctions.
ROUND_PHASES = (
    "_phase_round_budget",
    "_phase_round_select",
    "_phase_round_stages",
    "_phase_round_verdict",
    "_phase_round_publish",
    "_phase_round_clean",
)

#: The hoisted in-function helpers from before this task (06-M1.8 req 4). Each must be a
#: module-level function now, never a closure inside ``run``.
HOISTED_HELPERS = (
    "_warnings",
    "withhold_tick",
    "withhold_commit",
    "stop",
    "run_commit",
    "run_closes",
    "run_post_loop",
    "_tick",
)

#: The two variants Z23 fixes for the loop protocol (06-M1.8 req 3).
LOOP_PROTOCOL = ("Continue", "Stop")

#: The frozen records handed phase→phase, plus the round phases' early-exit marker.
RESULT_DATACLASSES = (
    "_Stop",
    "_Request",
    "_Preflight",
    "_Located",
    "_Locked",
    "_Opened",
    "_Batch",
    "_Reviewed",
)

#: The one **mutable** carrier: the loop's position, threaded through every round phase so
#: nothing is captured in a closure (06-M1.8 req 3). Its fields are pinned because dropping
#: one silently breaks the tick's green rule, D3's commit table or the deferred close.
LOOP_CARRIER_FIELDS = (
    "opened",
    "iterations",
    "round_index",
    "closed_issues",
    "latest_verdict",
)

#: ``run``'s line budget and each phase's (06-M1.8's Done-when: ~80 / ~100).
DRIVER_LINE_BUDGET = 80
PHASE_LINE_BUDGET = 100


def _functions(source: ast.Module) -> dict[str, ast.FunctionDef]:
    return {
        node.name: node
        for node in source.body
        if isinstance(node, ast.FunctionDef)
    }


def _classes(source: ast.Module) -> dict[str, ast.ClassDef]:
    return {
        node.name: node
        for node in source.body
        if isinstance(node, ast.ClassDef)
    }


def _line_count(node: ast.FunctionDef) -> int:
    return node.end_lineno - node.lineno + 1


def _source() -> ast.Module:
    return ast.parse(Path(fix_workflow.__file__).read_text(encoding="utf-8"))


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


def test_fix_driver_contract_and_phase_shape() -> None:
    """Z23(a): the public seam, the module-global seams and the phase budgets."""
    signature = inspect.signature(fix_workflow.run)
    assert str(signature) == (
        "(*, pr: 'int', repo: 'TargetRepo', aidt: 'ToolkitPaths', workspace: "
        "'WorkspacePaths', max_iterations: 'int' = 10, fix_batch: 'int' = 3, "
        "approve_all: 'bool' = False, skip_gates: 'list[str] | None' = None, "
        "deny_gates: 'list[str] | None' = None, gate_default: 'str | None' = None, "
        "strict: 'bool' = False, dry_run: 'bool' = False, force_model: 'bool' = False, "
        "stream: 'bool' = False) -> 'int'"
    )
    assert list(signature.parameters) == [
        "pr",
        "repo",
        "aidt",
        "workspace",
        "max_iterations",
        "fix_batch",
        "approve_all",
        "skip_gates",
        "deny_gates",
        "gate_default",
        "strict",
        "dry_run",
        "force_model",
        "stream",
    ]
    assert [
        parameter.kind for parameter in signature.parameters.values()
    ] == [inspect.Parameter.KEYWORD_ONLY] * 14
    assert signature.return_annotation == "int"

    functions = _functions(_source())
    phases = tuple(
        name for name in functions if name.startswith("_phase_") or name == "_revise_once"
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

    # Requirement 2/7/8: the names the existing tests read and patch stay module-global.
    assert "run_stage" in fix_workflow.__dict__
    assert "load_all" in fix_workflow.__dict__
    assert fix_workflow.GATE_FOLLOWUPS == "approve-followups"
    assert fix_workflow.GATE_FIX_PR == "approve-fix-pr"
    assert fix_workflow.DEFAULT_FIX_BATCH == 3
    assert fix_workflow.COMMIT_STAGE_NAME == "commit-and-push"
    assert fix_workflow.PR_ROADMAP_TICKED == "roadmap_ticked"
    assert fix_workflow.PR_ROADMAP_TICK_SKIP_REASON == "roadmap_tick_skip_reason"
    assert fix_workflow.PR_HEAD_SHA == "head_sha"
    assert fix_workflow.PR_COMMIT_SKIP_REASON == "commit_skip_reason"
    assert (
        fix_workflow.COMMIT_ACTION_COMMIT,
        fix_workflow.COMMIT_ACTION_SKIP,
        fix_workflow.COMMIT_ACTION_FAIL,
    ) == ("commit", "skip", "fail")
    assert "{stop}" in fix_workflow.STOP_REASON
    assert fix_workflow.SELECT_NOT_A_BATCH
    for name in (
        "CommitDecision",
        "commit_decision",
        "commit_failure_message",
        "close_failure_message",
        "closing_bodies_dir",
        "closing_body_path",
        "is_test_stage",
        "tick_evidence",
        "resolve_roadmap_target",
        "reverse_branch_pattern",
        "list_runs",
        "run_stage",
    ):
        assert callable(getattr(fix_workflow, name))


def test_driver_sequences_every_driver_phase_in_pipeline_order() -> None:
    """The driver is sequencing only: each driver phase is called once, in §8.4's order."""
    functions = _functions(_source())
    assert _called_globals(functions["run"], DRIVER_PHASES) == list(DRIVER_PHASES)


def test_revise_once_sequences_the_round_phases_in_fail_closed_order() -> None:
    """Z23(a): the extracted loop body is a mini-driver over the round phases, in order.

    ``_revise_once`` calls each round phase's name as a module global (the same seam the
    shape test's fakes and ``run_stage``'s patch rely on), and ``_phase_revise`` is the only
    caller of ``_revise_once`` — the loop cannot regain an inline body.
    """
    functions = _functions(_source())
    assert _called_globals(functions["_revise_once"], ROUND_PHASES) == list(ROUND_PHASES)
    assert _called_globals(functions["_phase_revise"], ("_revise_once",)) == [
        "_revise_once"
    ]
    for name in (*DRIVER_PHASES, *ROUND_PHASES):
        # Nothing but the two drivers sequences a phase: no phase calls another by name.
        assert name not in _called_globals(functions[name], (name,))


def test_run_stage_and_load_all_are_called_as_module_globals() -> None:
    """Requirement 7: a qualified or aliased call would silently defeat the monkeypatches.

    ``run_stage`` is patched on ``aidw.workflows.fix`` in every fix test module and
    ``load_all`` on both ``preflight_workflow`` and ``fix_workflow``. An attribute call
    (``runner.run_stage``) or a renamed import alias runs a real stage — or reads real
    GitHub state — in the suite.
    """
    source = _source()
    for node in ast.walk(source):
        # No `as` alias for either seam, and no attribute call of the same name.
        if isinstance(node, ast.ImportFrom):
            assert all(
                alias.asname is None
                for alias in node.names
                if alias.name in {"run_stage", "load_all"}
            )
        if isinstance(node, ast.Attribute):
            assert node.attr not in {"run_stage", "load_all"}

    called_names = {
        node.func.id
        for node in ast.walk(source)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert {"run_stage", "load_all"} <= called_names


def test_every_phase_result_is_a_frozen_dataclass_and_stop_carries_the_code() -> None:
    """Phase results are immutable values; the loop protocol is ``Continue``/``Stop`` (req 3)."""
    for name in RESULT_DATACLASSES:
        cls = getattr(fix_workflow, name)
        assert is_dataclass(cls), name
        assert cls.__dataclass_params__.frozen, name

    stop = fix_workflow._Stop(3)
    with pytest.raises(FrozenInstanceError):
        stop.code = 0  # type: ignore[misc]

    classes = _classes(_source())
    assert [name for name in LOOP_PROTOCOL if name in classes] == list(LOOP_PROTOCOL)
    for name in LOOP_PROTOCOL:
        cls = getattr(fix_workflow, name)
        assert is_dataclass(cls), name
        assert cls.__dataclass_params__.frozen, name

    # `Stop` carries the exit code; the converged outcome is a flag on `Continue`, never a
    # third variant and never a `Stop` (a stopped converged run would record spurious
    # `I7`/`F5` skips and return 3 instead of 0).
    assert [field.name for field in fields(fix_workflow.Stop)] == ["code"]
    assert [field.name for field in fields(fix_workflow.Continue)] == ["converged"]
    assert fix_workflow.Stop(3) == fix_workflow.Stop(3)
    assert fix_workflow.Stop(3) != fix_workflow.Stop(1)
    assert fix_workflow.Continue(converged=True) != fix_workflow.Continue()
    assert fix_workflow.Continue().converged is False


def test_the_loop_carrier_is_the_one_mutable_record_and_carries_the_whole_position() -> None:
    """Req 3's trap: the cross-iteration state is threaded, not captured in a closure."""
    carrier = fix_workflow._Loop
    assert is_dataclass(carrier)
    assert not carrier.__dataclass_params__.frozen
    assert [field.name for field in fields(carrier)] == list(LOOP_CARRIER_FIELDS)
    loop = carrier(opened=None)  # type: ignore[arg-type]
    # A fresh loop is the empty run: no iteration, round 1, nothing closed, no verdict —
    # which is what keeps the tick's green rule from claiming an empty run done.
    assert (loop.iterations, loop.round_index, loop.closed_issues, loop.latest_verdict) == (
        0,
        1,
        [],
        None,
    )


# --------------------------------------------------------------------------- #
# The loop protocol, exercised through `_revise_once`'s return edge
# --------------------------------------------------------------------------- #


def _install_round(monkeypatch, results: dict[str, Any]) -> list[str]:
    """Install one fake per round phase; each records its call and returns its result.

    The fakes are installed on the module, so this also proves ``_revise_once`` resolves
    the round phases as module globals rather than through a local binding.
    """
    calls: list[str] = []

    def _fake(name: str):
        def _call(*_args: Any, **_kwargs: Any) -> Any:
            calls.append(name)
            return results[name]

        return _call

    for name in ROUND_PHASES:
        monkeypatch.setattr(fix_workflow, name, _fake(name))
    return calls


def _successful_round(**overrides: Any) -> tuple[dict[str, Any], list[str]]:
    """The happy-path round: budget clear, one batch, approve, findings per ``overrides``."""
    findings = overrides.pop("findings", ())
    results: dict[str, Any] = {
        "_phase_round_budget": None,
        "_phase_round_select": fix_workflow._Batch(
            children=(), prefix="iter1", planned={}
        ),
        "_phase_round_stages": StageRecord(
            name="iter1-code-review",
            agent="code-reviewer",
            model="test/model",
            status=SUCCEEDED,
        ),
        "_phase_round_verdict": fix_workflow._Reviewed(
            verdict=APPROVE, findings=findings
        ),
        "_phase_round_publish": None,
        "_phase_round_clean": None,
    }
    results.update(overrides)
    return results


def _finding() -> findings_mod.ParsedFinding:
    return findings_mod.ParsedFinding(
        priority="Must fix",
        confidence=5,
        what_found="The empty case is unguarded.",
        why_it_matters="Callers still crash.",
        trigger_and_effect="Empty input raises.",
        where="src/list.ts:1",
        suggested_fix="Guard the empty case.",
    )


def test_revise_once_translates_round_outcomes_to_the_loop_protocol(monkeypatch) -> None:
    """Hand-calculated spec example: the three outcomes Z23's ``Continue|Stop`` covers.

    (a) ``select`` returned ``EXIT_NONE_AVAILABLE`` → the **converged** flagged
    ``Continue`` (the driver then runs the post-loop and returns 0, never a stop);
    (b) a round phase stopped the run → the loop ``Stop`` carrying the round's own code;
    (c) a published-findings round → a plain ``Continue`` (round again).
    """
    loop = fix_workflow._Loop(opened=None)  # type: ignore[arg-type]

    # (a) converged: nothing left to fix.
    calls = _install_round(monkeypatch, _successful_round(_phase_round_select=None))
    converged = fix_workflow._revise_once(loop)
    assert converged == fix_workflow.Continue(converged=True)
    assert not isinstance(converged, fix_workflow.Stop)
    assert calls == ["_phase_round_budget", "_phase_round_select"]

    # (b) a round phase stopped the run: its code is carried out unchanged.
    results = _successful_round()
    results["_phase_round_verdict"] = fix_workflow._Stop(3)
    calls = _install_round(monkeypatch, results)
    stopped = fix_workflow._revise_once(loop)
    assert stopped == fix_workflow.Stop(3)
    assert calls == [
        "_phase_round_budget",
        "_phase_round_select",
        "_phase_round_stages",
        "_phase_round_verdict",
    ]

    # (c) findings published and the next approval round passed: round again.
    calls = _install_round(monkeypatch, _successful_round(findings=(_finding(),)))
    again = fix_workflow._revise_once(loop)
    assert again == fix_workflow.Continue()
    assert again.converged is False
    assert "_phase_round_publish" in calls
    assert "_phase_round_clean" not in calls

    # (d) a clean re-review: the approve-fix-pr round records the batch as close-pending.
    calls = _install_round(monkeypatch, _successful_round())
    clean = fix_workflow._revise_once(loop)
    assert clean == fix_workflow.Continue()
    assert "_phase_round_clean" in calls
    assert "_phase_round_publish" not in calls


#: Pinned property-sweep parameters (``hypothesis`` is not a dependency — docs/specs/07-quality.md §15,
#: AGENTS.md — so the sweep is a fixed seed and an explicit run count).
REVISE_PROPERTY_SEED = 60_818
REVISE_PROPERTY_NUM_RUNS = 80
REVISE_STOP_CODES = (1, 3)


def test_property_a_round_stop_is_carried_out_unchanged_and_nothing_after_it_runs(
    monkeypatch,
) -> None:
    """Metamorphic sweep: for every stop position and code, ``Stop`` carries it and the
    later round phases never run.

    Purity: every phase is a fake that only appends to ``calls``, so the ``_Loop`` the sweep
    hands in must come back untouched — the protocol's return edge carries the outcome, not
    the loop's position (which only the real round phases mutate).
    """
    rng = random.Random(REVISE_PROPERTY_SEED)
    for _ in range(REVISE_PROPERTY_NUM_RUNS):
        position = rng.randrange(len(ROUND_PHASES))
        code = rng.choice(REVISE_STOP_CODES)
        # `_phase_round_publish` is only reachable with findings, `_phase_round_clean` only
        # without; every earlier position sees either, so pick the reachable one.
        findings = () if ROUND_PHASES[position] == "_phase_round_clean" else (_finding(),)

        results = _successful_round(findings=findings)
        results[ROUND_PHASES[position]] = fix_workflow._Stop(code)
        calls = _install_round(monkeypatch, results)

        loop = fix_workflow._Loop(opened=None)  # type: ignore[arg-type]
        outcome = fix_workflow._revise_once(loop)

        # The round's reachable order: the four shared phases, then the findings branch
        # (publish) or the clean one — so a stopped round runs its phase and nothing after.
        chain = [
            *ROUND_PHASES[:4],
            "_phase_round_publish" if findings else "_phase_round_clean",
        ]
        assert isinstance(outcome, fix_workflow.Stop)
        assert outcome.code == code
        assert calls == chain[: position + 1]
        assert calls[-1] == ROUND_PHASES[position]
        assert (
            loop.iterations,
            loop.round_index,
            loop.closed_issues,
            loop.latest_verdict,
        ) == (0, 1, [], None)
