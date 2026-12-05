"""The chain layer's observable contract: messages, exit codes and the dry-run plan (07-C6.2).

These tests are the executable specification of ``docs/chain-contract.md`` **§13 Output**,
**§10 Exit codes** and **§11 CLI surface** for the chain engine
(:mod:`aidw.workflows.chain`) — implementing design §17 **Z66** and recorded by **Z67**.

One section per §10 row, in the table's order, each asserting the returned code **and** the
exact line(s) on the exact stream:

1. ``0`` — every step ``succeeded``: one outcome row per step, no ``chain complete.``;
2. ``0`` — an unmet precondition whose ``on_unmet`` is ``end``: §6's ``unmet_end`` line on
   stderr, then ``chain complete.`` on stdout, and the row stays ``planned``;
3. ``n ≠ 0`` — a ``workflow``/``script`` step's own code returned unchanged, with the stop
   line naming the chain, the step, the workflow (``script`` for a script) and the code;
4. ``3`` — a denied ``gate`` step: its own line on stderr, no later step dispatched;
5. ``4`` — an unmet ``on_unmet: fail`` precondition and an unresolvable ``args:`` token;
6. ``2`` — the chain layer itself: an unknown ``--from`` id, ``--resume`` with no record and
   the two legacy refusals.

The rest of the module is the contract those tests share: the byte-for-byte ``--dry-run``
plan golden (§11), the purity/fail-closed properties (nothing dispatched is mutated, an
exit-2 refusal writes no record, a ``chain complete.`` that appears only after the graceful
end), the §13→:data:`MESSAGES` drift check (the fourteen enumerated rows plus the "rest of
the table", and no engine code formatting a line outside :func:`_say`), and one seeded
property run over stopping chains.

Every workflow is a fake that records its keywords: no real Pi model is invoked
(``AGENTS.md``). Each chain declares §4.1's reserved ``phase``/``task`` inputs, so the run
branch is derived rather than costing a ``git`` process.
"""

from __future__ import annotations

import ast
import inspect
import random
import re
import subprocess
import sys
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any, Mapping

import pytest

from aidw import gates, state
from aidw.chain_registry import ChainDefinition, ChainInput, StepDefinition
from aidw.chain_wiring import WORKFLOWS
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths, toolkit_root
from aidw.workflows import chain

CHAIN = "deliver"

#: §4.1's two reserved inputs. Declaring both makes the run branch
#: ``derive_branch_name(repo.branch_pattern, phase, task)`` — no ``git`` spawn — so the
#: engine's own provenance lookup never disturbs a test's process discipline.
RESERVED_INPUTS: dict[str, ChainInput] = {
    "phase": ChainInput(name="phase", type="string"),
    "task": ChainInput(name="task", type="string"),
}

#: The branch every reserved-input invocation in this module derives (``{phase}-{task}``).
BRANCH = "07-C6.2"

#: The two §6 reasons a precondition is unmet, hand-copied so a code change to the wording
#: fails a test instead of being absorbed by it.
FALSE_TOKEN_REASON = (
    "it resolves to `false` (§6: a `bool` token is unmet on `false` as well as absence)"
)
NO_ARTIFACTS_REASON = "step `producer` has recorded no artifacts in this run"

#: §13's line for ``on_unmet: end`` — decision I2's graceful end, printed on **stderr**.
UNMET_END_LINE = (
    f"chain `{CHAIN}` step `loop`: precondition `$input.use_fix` is unmet — "
    f"{FALSE_TOKEN_REASON}; there is nothing to do, so the chain ends here "
    "(`on_unmet: end`)"
)

#: §13's line for ``on_unmet: fail`` (the default) — the same text without the graceful end.
UNMET_LINE = (
    f"chain `{CHAIN}` step `loop`: precondition `$input.use_fix` is unmet — "
    f"{FALSE_TOKEN_REASON}; nothing was run"
)


# --------------------------------------------------------------------------- #
# Fixtures and helpers — no git, no Pi, no network
# --------------------------------------------------------------------------- #


def _paths(base: Path) -> tuple[TargetRepo, ToolkitPaths, WorkspacePaths]:
    """The three roots the engine forwards, built without a repository.

    ``state_root`` is ``<state base>/<repo slug>`` exactly as :meth:`WorkspacePaths.resolve`
    builds it, so ``<state root>/<repo-slug>/chains`` is contract §8's path.
    """
    target = base / "target"
    target.mkdir(parents=True, exist_ok=True)
    workspace = WorkspacePaths(
        workspace_root=base,
        state_root=base / "state" / "owner-repo",
        repo_slug="owner-repo",
    )
    repo = TargetRepo(root=target, git_dir=target / ".git", common_dir=target / ".git")
    return repo, ToolkitPaths.resolve(), workspace


def _step(step_id: str, workflow: str = "implement", **args: Any) -> StepDefinition:
    """One ``workflow`` step, exactly the model :func:`aidw.chain_registry.load_chains` builds."""
    return StepDefinition(
        id=step_id,
        type="workflow",
        workflow=workflow,
        args=MappingProxyType(dict(args)),
    )


def _gate_step(step_id: str, gate: str = "merge-check") -> StepDefinition:
    return StepDefinition(id=step_id, type="gate", gate=gate)


def _script_step(
    step_id: str = "setup",
    *,
    run: list[str] | None = None,
    env: dict[str, str] | None = None,
    artifacts: dict[str, str] | None = None,
) -> StepDefinition:
    return StepDefinition(
        id=step_id,
        type="script",
        script=MappingProxyType(
            {
                "run": run or ["codegraph", "init"],
                "cwd": "control_worktree",
                "env": env or {},
                "artifacts": artifacts or {},
            }
        ),
    )


def _require(token: str, on_unmet: str | None = None) -> Mapping[str, Any]:
    entry: dict[str, Any] = {"token": token}
    if on_unmet is not None:
        entry["on_unmet"] = on_unmet
    return MappingProxyType(entry)


def _definition(
    *steps: StepDefinition,
    name: str = CHAIN,
    inputs: Mapping[str, ChainInput] | None = None,
) -> ChainDefinition:
    return ChainDefinition(
        name=name,
        inputs=MappingProxyType(dict(RESERVED_INPUTS if inputs is None else inputs)),
        steps=steps,
    )


def _fakes(
    calls: list[dict[str, Any]], *, codes: Mapping[str, int] | None = None
) -> dict[str, SimpleNamespace]:
    """One fake workflow module per name; each ``run()`` records its call and returns its code.

    The parameter list is the real ``run()`` shape (the engine supplies only the names a
    signature accepts, §4.2), so a fake never silently absorbs a keyword the real workflow
    would reject.
    """
    codes = codes or {}

    def make(name: str) -> SimpleNamespace:
        def run(
            *,
            repo: Any,
            aidt: Any,
            workspace: Any,
            pr: int | None = None,
            strict: bool = False,
            approve_all: bool = False,
            skip_gates: Any = None,
            deny_gates: Any = None,
            gate_default: Any = None,
            dry_run: bool = False,
            stream: bool = False,
        ) -> int:
            calls.append({"workflow": name, "pr": pr, "dry_run": dry_run})
            return codes.get(name, 0)

        return SimpleNamespace(run=run)

    return {name: make(name) for name in WORKFLOWS}


def _run(
    definition: ChainDefinition,
    inputs: Mapping[str, Any],
    paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths],
    *,
    workflows: Mapping[str, Any] | None = None,
    **kwargs: Any,
) -> int:
    repo, aidt, workspace = paths
    return chain.run_chain(
        definition,
        inputs,
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        workflows=_fakes([]) if workflows is None else workflows,
        **kwargs,
    )


def _chains_root(paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths]) -> Path:
    return paths[2].state_root / "chains"


def _records(
    paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths],
) -> list[state.ChainRecord]:
    """Every published chain record under the chains root, oldest first."""
    root = _chains_root(paths)
    if not root.is_dir():
        return []
    return [
        state.load_chain(directory)
        for directory in sorted(root.iterdir())
        if (directory / "chain.json").is_file()
    ]


def _reserved(**extra: Any) -> dict[str, Any]:
    """The invocation's inputs: the reserved pair (branch derivation) plus ``extra``."""
    return {"phase": "07", "task": "C6.2", **extra}


def _tree(root: Path) -> dict[str, bytes]:
    """Every file under ``root`` with its bytes — what a dry run must leave untouched."""
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


# --------------------------------------------------------------------------- #
# §10 row 1 — exit 0, every step succeeded
# --------------------------------------------------------------------------- #


def test_exit_code_row_1_every_step_succeeded_prints_only_its_outcome_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """§10 row 1/§13 rule 1: two dispatches, exactly two outcome rows, no success banner.

    Hand-calculated: both ``run()`` calls return ``0``, so the chain returns ``0``, stdout
    carries one ``chain:  <id>  (<workflow>)  succeeded`` line per step in declared order and
    stderr is empty. In particular no ``chain complete.`` appears — §13's third rule makes
    that line the graceful end's alone, never a general success banner — and no separate
    start line is printed either (one line per step, Z66 (1)).
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    definition = _definition(_step("author", "prompt"), _step("build", "implement"))

    code = _run(definition, _reserved(), paths, workflows=_fakes(calls))

    assert code == chain.EXIT_OK == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        "chain:  author  (prompt)  succeeded",
        "chain:  build  (implement)  succeeded",
    ]
    assert captured.err == ""
    assert "chain complete." not in captured.out
    rows = _records(paths)[0].steps
    assert [row.status for row in rows] == [state.SUCCEEDED, state.SUCCEEDED]
    assert [row.exit_code for row in rows] == [0, 0]


# --------------------------------------------------------------------------- #
# §10 row 2 — exit 0, an unmet precondition whose `on_unmet` is `end`
# --------------------------------------------------------------------------- #


def test_exit_code_row_2_on_unmet_end_prints_unmet_end_then_chain_complete(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """§10 row 2/§6/§13: §6's ``unmet_end`` on stderr, then ``chain complete.`` on stdout.

    Hand-calculated: ``author`` succeeds, ``loop``'s ``$input.use_fix`` is a declared ``bool``
    that resolves ``false`` — §6's one place a token's *value* makes a precondition unmet — so
    the chain ends by design at exit ``0``, the ended step is never dispatched and its row
    stays ``planned``. The graceful end prints its line on **stderr** (where every refusal
    goes) and ``chain complete.`` on stdout, and nothing else.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    definition = _definition(
        _step("author", "prompt"),
        StepDefinition(
            id="loop",
            type="workflow",
            workflow="fix",
            requires=(_require("$input.use_fix", "end"),),
        ),
        inputs={**RESERVED_INPUTS, "use_fix": ChainInput(name="use_fix", type="bool")},
    )

    code = _run(definition, _reserved(use_fix=False), paths, workflows=_fakes(calls))

    assert code == chain.EXIT_OK == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        "chain:  author  (prompt)  succeeded",
        "chain complete.",
    ]
    assert captured.err.splitlines() == [UNMET_END_LINE]
    assert [call["workflow"] for call in calls] == ["prompt"]
    rows = _records(paths)[0].steps
    assert [row.status for row in rows] == [state.SUCCEEDED, state.PLANNED]
    assert rows[1].exit_code is None
    assert rows[1].started_at is None and rows[1].ended_at is None


# --------------------------------------------------------------------------- #
# §10 row 3 — n != 0, a step's own exit passed through unchanged
# --------------------------------------------------------------------------- #


def test_exit_code_row_3_a_step_exit_is_passed_through_with_a_stop_line_on_stderr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """§10 row 3/§13 rule 2: the code is unchanged and the stop names chain, step and code.

    Two hand-calculated cases. A ``workflow`` step returning ``7``: the chain returns ``7``,
    stdout keeps only the earlier ``succeeded`` row and stderr carries exactly one stop line.
    A real ``script`` step exiting ``9``: the same row with ``script`` in the workflow slot —
    one ``stopped`` row describes every dispatched non-zero step, never a script-specific one.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    definition = _definition(
        _step("author", "prompt"),
        _step("build", "implement"),
        _step("last", "fix"),
    )

    code = _run(
        definition, _reserved(), paths, workflows=_fakes(calls, codes={"implement": 7})
    )

    assert code == 7
    captured = capsys.readouterr()
    assert captured.out.splitlines() == ["chain:  author  (prompt)  succeeded"]
    assert captured.err.splitlines() == [
        "chain `deliver` stopped: step `build` (`implement`) exited 7."
    ]
    assert [call["workflow"] for call in calls] == ["prompt", "implement"]
    rows = _records(paths)[0].steps
    assert [row.status for row in rows] == [
        state.SUCCEEDED,
        state.FAILED,
        state.PLANNED,
    ]
    assert [row.exit_code for row in rows] == [0, 7, None]

    # The `script` half: a real out-of-process exit, same row, `script` in the workflow slot.
    script_paths = _paths(tmp_path / "script-case")
    script_definition = _definition(
        _script_step(run=[sys.executable, "-c", "raise SystemExit(9)"])
    )

    assert _run(script_definition, _reserved(), script_paths) == 9
    script_captured = capsys.readouterr()
    assert script_captured.out == ""
    assert script_captured.err.splitlines() == [
        "chain `deliver` stopped: step `setup` (`script`) exited 9."
    ]
    script_rows = _records(script_paths)[0].steps
    assert [row.status for row in script_rows] == [state.FAILED]
    assert [row.exit_code for row in script_rows] == [9]
    # The captured streams are recorded beside `chain.json` and are never operator lines
    # (§13: a filename is not a line anyone reads to follow a chain).
    directory = _chains_root(script_paths) / _records(script_paths)[0].chain_run_id
    assert (directory / "setup.stdout.txt").is_file()
    assert (directory / "setup.stderr.txt").is_file()


# --------------------------------------------------------------------------- #
# §10 row 4 — exit 3, a denied gate step
# --------------------------------------------------------------------------- #


def test_exit_code_row_4_a_denied_gate_is_exit_3_with_no_later_step(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """§10/§7.1/§13: a denial is exit 3, one stderr line, and the chain stops there.

    Hand-calculated: ``decide`` denies ``merge-check`` with the ``human-denied`` mechanism, so
    the chain returns ``3`` (not the gate's own code — a gate has no subprocess), prints the
    gate step's own refusal line on stderr and nothing on stdout, records the row ``failed``
    at ``3`` and never dispatches ``after``.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []

    def deny(name: str, summary: str, **_authority: Any) -> gates.GateOutcome:
        return gates.GateOutcome(name, False, gates.HUMAN_DENIED, "typed n")

    definition = _definition(_gate_step("checkpoint"), _step("after", "implement"))

    code = _run(definition, _reserved(), paths, workflows=_fakes(calls), decide=deny)

    assert code == chain.EXIT_DENIED == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.splitlines() == [
        "chain `deliver` step `checkpoint`: gate `merge-check` was denied "
        "(human-denied) — the chain is blocked and needs a human (exit 3); no later step "
        "was run"
    ]
    assert calls == []
    rows = _records(paths)[0].steps
    assert [row.status for row in rows] == [state.FAILED, state.PLANNED]
    assert [row.exit_code for row in rows] == [3, None]


# --------------------------------------------------------------------------- #
# §10 row 5 — exit 4, a preflight/safety refusal
# --------------------------------------------------------------------------- #


def test_exit_code_row_5_an_unmet_precondition_and_a_token_are_exit_4(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """§10 rows 5/§6/§5.2: two exit-4 paths, each one stderr line and a ``planned`` row.

    Hand-calculated: the same ``false`` ``bool`` token with the default ``on_unmet: fail``
    stops the chain at ``4`` (the ``unmet`` row, never the graceful ``unmet_end``); an
    ``args:`` token whose producer recorded no artifacts in this run is ``4`` too (the
    ``token`` row). Both leave the refused row ``planned`` — the step was never dispatched, so
    a ``failed`` row would fabricate an attempt — and neither prints anything to stdout.
    """
    paths = _paths(tmp_path / "unmet")
    definition = _definition(
        StepDefinition(
            id="loop",
            type="workflow",
            workflow="fix",
            requires=(_require("$input.use_fix"),),
        ),
        inputs={**RESERVED_INPUTS, "use_fix": ChainInput(name="use_fix", type="bool")},
    )
    calls: list[dict[str, Any]] = []

    assert _run(definition, _reserved(use_fix=False), paths, workflows=_fakes(calls)) == 4
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.splitlines() == [UNMET_LINE]
    assert calls == []
    assert [row.status for row in _records(paths)[0].steps] == [state.PLANNED]

    token_paths = _paths(tmp_path / "token")
    token_definition = _definition(
        StepDefinition(
            id="consumer",
            type="workflow",
            workflow="fix",
            args=MappingProxyType({"pr": "producer.output.summary"}),
        )
    )

    assert _run(token_definition, _reserved(), token_paths) == chain.EXIT_REFUSED == 4
    token_captured = capsys.readouterr()
    assert token_captured.out == ""
    assert token_captured.err.splitlines() == [
        "chain `deliver` step `consumer`: cannot resolve `producer.output.summary` — "
        f"{NO_ARTIFACTS_REASON}; nothing was run"
    ]
    assert [row.status for row in _records(token_paths)[0].steps] == [state.PLANNED]


# --------------------------------------------------------------------------- #
# §10 row 6 — exit 2, the chain layer itself
# --------------------------------------------------------------------------- #


def test_exit_code_row_6_the_chain_layer_refuses_at_exit_2_before_any_record(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """§10 row 6: every representative case is exit 2, one ``MESSAGES`` line on stderr.

    Four hand-calculated cases and no traceback: an unknown ``--from`` step id, ``--resume``
    with no record, a legacy-only flag on a configured chain (``--yes``) and ``--resume``/
    ``--from`` on one of the three legacy chains. §10 places all of them **before** any chain
    record exists, so nothing is written and nothing reaches stdout.
    """
    definition = _definition(_step("author", "prompt"), _step("build", "implement"))

    from_paths = _paths(tmp_path / "from")
    assert _run(definition, _reserved(), from_paths, from_step="nope") == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.splitlines() == [
        "chain `deliver`: `--from nope` names no step of this chain "
        "(steps: [author:workflow/prompt, build:workflow/implement]); nothing was run"
    ]
    assert not _chains_root(from_paths).exists()

    resume_paths = _paths(tmp_path / "resume")
    assert _run(definition, _reserved(), resume_paths, resume=True) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.splitlines() == [
        f"chain `deliver`: no chain record to resume on branch `{BRANCH}` — `--resume` "
        "adopts the newest record for its chain and branch (§9); nothing was run"
    ]
    assert not _chains_root(resume_paths).exists()

    # A legacy-only flag on a **configured** chain, and the two record-flag refusals on a
    # legacy chain: same exit code, same single-line-on-stderr shape, nothing dispatched.
    assert chain.legacy_flag_refusal(CHAIN, {"--yes": True}) == chain.EXIT_USAGE == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.splitlines() == [
        "chain `deliver` is a configured chain and takes no `--yes`: it takes gate "
        "authority from its declared `gates:` policy (§7.2; 07-C5.3) and inputs from "
        "`--set` only (§4.1, §11); nothing was run"
    ]

    refusal = chain.legacy_resume_refusal("task-to-pr", resume=True, from_step="ship")
    assert refusal == chain.EXIT_USAGE == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.splitlines() == [
        "chain `task-to-pr` is one of the legacy chains and has no chain record, so it "
        "takes no `--resume`, `--from`: a chain `--resume` adopts a chain record and a "
        "chain `--from` names a step id (§9); nothing was run"
    ]

    # The refusals are a positive answer only for a value that differs from the default.
    assert chain.legacy_flag_refusal(CHAIN, {}) is None
    assert chain.legacy_resume_refusal("task-to-pr", resume=False, from_step=None) is None


# --------------------------------------------------------------------------- #
# §11 — the dry-run plan, byte for byte
# --------------------------------------------------------------------------- #


def test_the_dry_run_plan_is_byte_for_byte_stable_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """§11/§13: one plan line per step — workflow, gate and script — and no side effect.

    Hand-calculated from the chain below. The workflow row prints its resolved ``args:``; the
    gate row names the checkpoint and says nothing is prompted; the script row prints the
    argv, the resolved ``cwd`` and **every** environment name the child would receive (the
    four reserved ones, with the plan's ``<planned>`` run id, plus the declared pair). The
    plan spawns nothing, writes no record and exits 0, and the state tree is byte-identical
    afterwards.
    """
    base = tmp_path
    paths = _paths(base)
    repo, aidt, workspace = paths
    before = _tree(base)
    monkeypatch.setattr(
        subprocess, "run", lambda *_args, **_kwargs: pytest.fail("the plan spawned a process")
    )
    calls: list[dict[str, Any]] = []
    definition = _definition(
        _step("author", "prompt", pr=3),
        _gate_step("checkpoint", "merge-check"),
        _script_step(env={"MODE": "plan"}),
    )

    assert _run(definition, _reserved(), paths, workflows=_fakes(calls), dry_run=True) == 0

    assert calls == []
    assert not _chains_root(paths).exists()
    assert _tree(base) == before
    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out.splitlines() == [
        "chain:  plan  author  workflow  prompt  args: pr=3",
        "chain:  plan  checkpoint  gate  merge-check  (checkpoint; nothing is prompted)",
        "chain:  plan  setup  script  run: codegraph init  "
        f"cwd: {repo.root}  "
        f"env: AIDW_REPO_ROOT={repo.root}, "
        f"AIDW_STATE_DIR={workspace.state_root.parent}, "
        f"AIDW_SCRIPTS_DIR={aidt.scripts_dir}, "
        "AIDW_RUN_ID=<planned>, MODE=plan",
    ]


# --------------------------------------------------------------------------- #
# Purity and fail-closed
# --------------------------------------------------------------------------- #


def test_dispatching_never_mutates_the_definition_or_the_inputs(tmp_path: Path) -> None:
    """Purity: ``run_chain`` reads the definition and the invocation's inputs, never writes.

    The chain carries all three step types, so the token binder, the gate's ``requires:`` and
    the script's declared mapping are each read on a path that could write back; the loaded
    ``args``/``requires``/``script`` views and the caller's mapping are unchanged afterwards.
    """
    paths = _paths(tmp_path)
    inputs = _reserved(count=2)
    supplied = dict(inputs)
    calls: list[dict[str, Any]] = []
    gate_step = _gate_step("checkpoint")
    script_step = _script_step(run=[sys.executable, "-c", "pass"])
    definition = _definition(
        _step("one", "implement", pr="$input.count"),
        gate_step,
        script_step,
    )
    declared_args = dict(definition.steps[0].args)
    declared_script = dict(script_step.script or {})

    def approve(name: str, summary: str, **_authority: Any) -> gates.GateOutcome:
        return gates.GateOutcome(name, True, gates.HUMAN)

    assert _run(definition, inputs, paths, workflows=_fakes(calls), decide=approve) == 0

    assert inputs == supplied
    assert dict(definition.steps[0].args) == declared_args
    assert tuple(gate_step.requires) == ()
    assert dict(script_step.script or {}) == declared_script


def test_every_refusal_leaves_the_records_it_contracts_for(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Fail-closed: exit 2 writes no record, exit 4/3 leave exactly one with the right row.

    §10 places every chain-layer refusal (exit 2) **before** any chain record exists, so the
    chains root must not appear; §8 creates the record before the first step, so a precondition
    or gate refusal cannot avoid one — what it must never do is fabricate an attempt, so the
    refused row is ``planned`` for exit 4 and ``failed`` at ``3`` for a denial. No refusal line
    is ever printed to stdout.
    """
    definition = _definition(
        StepDefinition(
            id="loop",
            type="workflow",
            workflow="fix",
            requires=(_require("$input.later"),),
        ),
        inputs={**RESERVED_INPUTS, "later": ChainInput(name="later", type="bool")},
    )

    unknown_from = _paths(tmp_path / "unknown-from")
    assert _run(definition, _reserved(), unknown_from, from_step="nope") == 2
    assert not _chains_root(unknown_from).exists()
    assert capsys.readouterr().out == ""

    unmet = _paths(tmp_path / "unmet")
    assert _run(definition, _reserved(later=False), unmet) == 4
    refused = _records(unmet)
    assert len(refused) == 1
    assert [row.status for row in refused[0].steps] == [state.PLANNED]
    assert capsys.readouterr().out == ""

    denied = _paths(tmp_path / "denied")

    def deny(name: str, summary: str, **_authority: Any) -> gates.GateOutcome:
        return gates.GateOutcome(name, False, gates.HUMAN_DENIED, "typed n")

    assert (
        _run(
            _definition(_gate_step("checkpoint")),
            _reserved(),
            denied,
            decide=deny,
        )
        == 3
    )
    blocked = _records(denied)
    assert len(blocked) == 1
    assert [row.status for row in blocked[0].steps] == [state.FAILED]
    assert capsys.readouterr().out == ""


def test_chain_complete_is_printed_only_after_the_graceful_end(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """§13 rule 3: ``chain complete.`` follows ``on_unmet: end`` and nothing else.

    Four outcomes that must **not** print it — every step succeeded, a step stopped with its
    own code, a denied gate, an unmet ``fail`` precondition — beside the one that must. The
    line is therefore the graceful end's, never a general success banner.
    """
    cases: list[tuple[ChainDefinition, dict[str, Any], int, Mapping[str, int] | None]] = [
        (_definition(_step("a", "prompt")), _reserved(), 0, None),
        (_definition(_step("a", "prompt")), _reserved(), 7, {"prompt": 7}),
        (
            _definition(
                StepDefinition(
                    id="a",
                    type="workflow",
                    workflow="fix",
                    requires=(_require("$input.gate_ok"),),
                ),
                inputs={**RESERVED_INPUTS, "gate_ok": ChainInput(name="gate_ok", type="bool")},
            ),
            _reserved(gate_ok=False),
            4,
            None,
        ),
    ]
    for index, (definition, inputs, expected, codes) in enumerate(cases):
        paths = _paths(tmp_path / f"case-{index}")
        assert _run(definition, inputs, paths, workflows=_fakes([], codes=codes)) == expected
        captured = capsys.readouterr()
        assert "chain complete." not in captured.out, index
        assert "chain complete." not in captured.err, index

    end_paths = _paths(tmp_path / "end")
    end_definition = _definition(
        StepDefinition(
            id="loop",
            type="workflow",
            workflow="fix",
            requires=(_require("$input.use_fix", "end"),),
        ),
        inputs={**RESERVED_INPUTS, "use_fix": ChainInput(name="use_fix", type="bool")},
    )
    assert _run(end_definition, _reserved(use_fix=False), end_paths) == 0
    graceful = capsys.readouterr()
    assert graceful.out.splitlines() == ["chain complete."]
    assert graceful.err.splitlines() == [UNMET_END_LINE]


# --------------------------------------------------------------------------- #
# §13 drift: one table, one function, fourteen enumerated rows plus the rest
# --------------------------------------------------------------------------- #

#: The ``MESSAGES`` rows §13's "rest of the table" paragraph covers without enumerating them:
#: the ``--resume``/``--from`` refusals, the legacy-chain refusals and the two ``script``
#: launch failures. A closed set: a new row that is neither a §13 table row nor listed here
#: fails the drift test below, so no operator line can be added without deciding its home.
REST_OF_THE_TABLE: frozenset[str] = frozenset(
    {
        "legacy_flag",
        "legacy_resume",
        "resume_mismatch",
        "resume_no_record",
        "script_cwd",
        "script_launch",
        "unknown_from_step",
    }
)


def _section_13_cells() -> list[str]:
    """§13's table's line cells, in table order — the contract's placeholder notation."""
    text = (toolkit_root() / "docs/chain-contract.md").read_text(encoding="utf-8")
    start = text.index("## 13. Output")
    end = text.index("## Related documents", start)
    cells: list[str] = []
    for line in text[start:end].splitlines():
        if not line.startswith("|"):
            continue
        first = line.strip().strip("|").split("|")[0].strip()
        if first == "Line" or set(first) <= set("- "):
            continue  # the header and the separator row
        assert first.startswith("`") and first.endswith("`"), first
        cells.append(first.strip("`"))
    return cells


_PLACEHOLDER = "\x00"
_ELISION = "\x01"


def _cell_pattern(cell: str) -> re.Pattern[str]:
    """A §13 cell as a regex: ``<...>`` matches one value, ``…`` matches the elided tail.

    The table is written in placeholder notation — a markdown single-backtick span cannot
    carry backticks — so backticks are stripped from both sides before matching and the
    literal bytes are :data:`MESSAGES`' own (design §17 Z66).
    """
    text = re.sub(r"<[^<>]+>", _PLACEHOLDER, cell.replace("`", ""))
    text = text.replace("…", _ELISION)
    pattern = re.escape(text)
    pattern = pattern.replace(re.escape(_PLACEHOLDER), ".+?")
    pattern = pattern.replace(re.escape(_ELISION), ".*")
    return re.compile(pattern)


def test_every_section_13_output_row_is_a_messages_row() -> None:
    """§13 and :data:`MESSAGES` agree row for row: fourteen cells, fourteen events.

    Each of the table's line cells matches exactly one ``MESSAGES`` value once the cell's
    placeholders and the message's fields are read as the notation they are, and no two cells
    name the same row. A line whose bytes drifted from the contract — a moved stream is the
    other half, pinned by the per-row tests above — fails here.
    """
    cells = _section_13_cells()
    assert len(cells) == 14, cells

    # The enumerated side of the one table: everything §13's table names. The prose-only
    # rows are matched against it too, so a §13 cell can never describe one of them by
    # accident — several of them are deliberately the same *shape* as an enumerated line
    # (`script_cwd` reads ``cannot resolve `cwd: …` — …`` like §13's `token` row).
    enumerated = set(chain.MESSAGES) - REST_OF_THE_TABLE
    matched: list[str] = []
    for cell in cells:
        pattern = _cell_pattern(cell)
        events = [
            event
            for event in enumerated
            if pattern.fullmatch(chain.MESSAGES[event].replace("`", ""))
        ]
        assert len(events) == 1, (cell, events)
        matched.append(events[0])

    assert len(set(matched)) == len(matched)
    # The whole table, both halves: the fourteen enumerated rows plus the closed rest.
    assert set(matched) == enumerated
    assert set(matched) | REST_OF_THE_TABLE == set(chain.MESSAGES)


def test_the_one_message_point_is_the_only_print_in_the_engine() -> None:
    """§13: one table, one function — no other engine code formats an operator-visible line.

    Every ``print`` call in :mod:`aidw.workflows.chain` lives in :func:`_say`, and the module
    writes to neither stream directly. Three step types printing their own stop lines is the
    drift §13 exists to prevent, so a second message point fails here rather than at review.
    """
    tree = ast.parse(inspect.getsource(chain))
    printed = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "print"
    ]
    owners: dict[int, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            for child in ast.walk(node):
                owners[id(child)] = node.name
    assert [owners[id(call)] for call in printed] == ["_say"]

    source = inspect.getsource(chain)
    assert "sys.stdout.write" not in source
    assert "sys.stderr.write" not in source
    assert "logging." not in source


# --------------------------------------------------------------------------- #
# Seeded property run
# --------------------------------------------------------------------------- #

#: Pinned ``seed`` + ``numRuns`` (no ``hypothesis`` in this repo: pytest only, ``AGENTS.md``
#: "Tests"). The sample *is* the seed, so a failure reproduces exactly.
CHAIN_CONTRACT_PROPERTY_SEED = 20261220
CHAIN_CONTRACT_PROPERTY_RUNS = 24

_PROPERTY_WORKFLOWS = ("prompt", "implement", "review", "fix", "approve")
_PROPERTY_CODES = (1, 2, 3, 4, 7)


def test_chain_contract_property(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Seeded property run (``seed``/``numRuns`` pinned above) over stopping chains.

    Invariants for every sample, with one randomly placed non-zero step: the chain returns
    that step's own code unchanged; stdout carries exactly one outcome row per step **before**
    it and nothing else (one line per step, no start line, §13 rule 1); stderr carries exactly
    one stop line naming the chain, the step, the workflow and the code (§13 rule 2); no
    ``chain complete.`` appears on either stream (§13 rule 3); and every later row stays
    ``planned`` with no exit code, so nothing was fabricated.
    """
    rng = random.Random(CHAIN_CONTRACT_PROPERTY_SEED)

    for case in range(CHAIN_CONTRACT_PROPERTY_RUNS):
        names = rng.sample(_PROPERTY_WORKFLOWS, rng.randint(1, len(_PROPERTY_WORKFLOWS)))
        failing = rng.randrange(len(names))
        code = rng.choice(_PROPERTY_CODES)
        steps = tuple(
            _step(f"s{index}", name, pr=index + 1) for index, name in enumerate(names)
        )
        paths = _paths(tmp_path / f"case-{case}")

        result = _run(
            _definition(*steps),
            _reserved(),
            paths,
            workflows=_fakes([], codes={names[failing]: code}),
        )

        assert result == code, case
        captured = capsys.readouterr()
        assert captured.out.splitlines() == [
            f"chain:  s{index}  ({names[index]})  succeeded"
            for index in range(failing)
        ], case
        assert captured.err.splitlines() == [
            f"chain `deliver` stopped: step `s{failing}` "
            f"(`{names[failing]}`) exited {code}."
        ], case
        assert "chain complete." not in captured.out, case
        assert "chain complete." not in captured.err, case
        rows = _records(paths)[0].steps
        for index, row in enumerate(rows):
            if index < failing:
                assert row.status == state.SUCCEEDED, case
                assert row.exit_code == 0, case
            elif index == failing:
                assert row.status == state.FAILED, case
                assert row.exit_code == code, case
            else:
                assert row.status == state.PLANNED, case
                assert row.exit_code is None, case
