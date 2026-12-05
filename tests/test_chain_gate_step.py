"""Contract tests for the chain engine's ``gate`` step (07-C5.1; docs/specs/03-gates-and-prompts.md §6, docs/specs/08-decisions.md §17 Z55).

These tests are the executable specification of the ``gate`` branch of
:mod:`aidw.workflows.chain` (:func:`~aidw.workflows.chain._run_gate_step`), one section per
requirement the task states:

- **approved** — the row is ``running`` **on disk** before ``decide`` is called (the one moment
  that save is observable), the chain continues to the next step, the row ends ``succeeded``
  with exit 0 and the Z50 four-key ``gate`` mapping, and the ``gate:`` outcome line is printed
  (contract §3.2, §8; Req 5/Req 8);
- **denied** — exit 3, the row ``failed`` with exit code 3 and the mapping recorded, a denial
  line on stderr and no later step dispatched. No sixth status: denial is
  :data:`aidw.state.FAILED` (Req 5, §10);
- **non-interactive** — a session with no TTY fails closed **inside** :func:`aidw.gates.decide`
  and reaches the same exit-3 path (docs/specs/03-gates-and-prompts.md §6, Z55 (a));
- **interactive** — a real prompt whose Enter accepts the approve default records
  ``human-default``; interactivity is arranged explicitly, because a bare ``StringIO`` stdin
  is a non-TTY and takes the fail-closed path (Req (d), docs/specs/03-gates-and-prompts.md §6);
- **mechanism** — every mechanism value ``decide`` returns lands in ``row.gate["mechanism"]``;
- **--dry-run** — the plan prints the checkpoint **with its gate name**, prompts nothing
  (``decide`` is never called) and writes nothing (§3.2, §11);
- **``requires:`` before the checkpoint** — a step stopped there never prompts (Req 8, §6).

Every real-run case asserts the four authority arguments are exactly ``False``/``None``/
``None``/``None``, that the ``gate_name`` positional is the step's ``gate:`` value and that the
``summary`` positional is the derived ``chain <chain> step <id> — checkpoint <gate>`` string
(docs/specs/08-decisions.md §17 Z55 (a)/(b)). That is why the engine takes a ``decide`` seam: the "authority is the
workflow defaults" claim is otherwise unprovable.
"""

from __future__ import annotations

import io
import random
import subprocess
import sys
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any, Callable, Mapping

import pytest
from typer.testing import CliRunner

from aidw import gates, state
from aidw.chain_registry import ChainDefinition, ChainFieldError, StepDefinition
from aidw.cli import app
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.workflows import chain

runner = CliRunner()

#: What the engine must pass ``gates.decide`` for a configured chain (Z55 (a)): the workflow
#: defaults, because a chain declares no gate-authority channel (contract §11, Z52). Pinned by
#: equality so a threaded ``--yes``/``--skip-gates``/``--deny-gates``/``--gate-default`` — or a
#: forced ``noninteractive`` — fails every real-run test here.
WORKFLOW_GATE_DEFAULTS: dict[str, Any] = {
    "approve_all": False,
    "skip": None,
    "deny": None,
    "gate_default": None,
}

#: A decision call: the two positionals and every keyword the engine supplied.
Decision = tuple[str, str, dict[str, Any]]


# --------------------------------------------------------------------------- #
# Fixtures and helpers — one fake decide per run, and no git spawn
# --------------------------------------------------------------------------- #


def _paths(tmp_path: Path) -> tuple[TargetRepo, ToolkitPaths, WorkspacePaths]:
    """The three roots the engine passes through, built without a repository.

    The gate step reads no repo state — it calls ``decide`` and writes the chain record under
    the state root — so no ``git`` spawn is needed here (``--dry-run``'s CLI case below is the
    one that resolves a real target).
    """
    target = tmp_path / "target"
    workspace = WorkspacePaths(
        workspace_root=tmp_path,
        state_root=tmp_path / "state" / "owner-repo",
        repo_slug="owner-repo",
    )
    repo = TargetRepo(root=target, git_dir=target / ".git", common_dir=target / ".git")
    return repo, ToolkitPaths.resolve(), workspace


def _fake(calls: list[dict[str, Any]]) -> SimpleNamespace:
    """A workflow module whose ``run()`` records its keywords and succeeds.

    Explicit parameters, never ``**kwargs``: an engine that started passing a workflow the
    gate authority keywords would raise ``TypeError`` mid-chain.
    """

    def run(
        *,
        repo: Any,
        aidt: Any,
        workspace: Any,
        pr: int | None = None,
        task_prompt_path: Any = None,
        approve_all: bool = False,
        skip_gates: Any = None,
        deny_gates: Any = None,
        gate_default: Any = None,
        dry_run: bool = False,
        stream: bool = False,
    ) -> int:
        calls.append({"pr": pr, "task_prompt_path": task_prompt_path})
        return 0

    return SimpleNamespace(run=run)


def _workflows(calls: list[dict[str, Any]]) -> dict[str, SimpleNamespace]:
    """All five workflow names as the same fake, so a chain may name any of them."""
    return {name: _fake(calls) for name in ("prompt", "implement", "review", "fix", "approve")}


def _step(step_id: str, workflow: str = "implement", **args: Any) -> StepDefinition:
    """One ``workflow`` step, exactly the model :func:`load_chains` returns."""
    return StepDefinition(
        id=step_id,
        type="workflow",
        workflow=workflow,
        args=MappingProxyType(dict(args)),
    )


def _gate(step_id: str, gate: str, **kwargs: Any) -> StepDefinition:
    """One ``gate`` step: its closed ``id``/``gate``/``requires`` shape (contract §3.2)."""
    return StepDefinition(id=step_id, type="gate", gate=gate, **kwargs)


def _definition(*steps: StepDefinition, name: str = "deliver") -> ChainDefinition:
    return ChainDefinition(name=name, steps=tuple(steps))


def _run(
    definition: ChainDefinition,
    inputs: Mapping[str, Any],
    paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths],
    workflows: Mapping[str, Any],
    **kwargs: Any,
) -> int:
    repo, aidt, workspace = paths
    return chain.run_chain(
        definition,
        inputs,
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        workflows=workflows,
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


def _only_record_dir(paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths]) -> Path:
    directories = sorted(_chains_root(paths).iterdir())
    assert len(directories) == 1, directories
    return directories[0]


def _tree(root: Path) -> dict[str, bytes]:
    """Every file under ``root`` with its bytes — the byte-identity a dry run must keep."""
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _recorder(
    outcomes: Mapping[str, gates.GateOutcome],
    *,
    during: Callable[[str], None] | None = None,
) -> tuple[Callable[..., gates.GateOutcome], list[Decision]]:
    """A ``decide`` fake returning the outcome declared for the gate name it is given.

    Records the exact call ``(gate_name, summary, keywords)`` so a test can assert the
    authority arguments (Z55 (a)) and the derived summary (Z55 (b)) — and ``during`` lets a
    test observe the record on disk at the one moment the pre-``decide`` save is visible
    (Req 8). An unknown gate name fails the calling test rather than inventing an outcome.
    """
    calls: list[Decision] = []

    def decide(gate_name: str, summary: str, **authority: Any) -> gates.GateOutcome:
        calls.append((gate_name, summary, authority))
        if during is not None:
            during(gate_name)
        return outcomes[gate_name]

    return decide, calls


def _expect_authority(call: Decision, gate_name: str, step_id: str, chain_name: str = "deliver") -> None:
    """Assert one ``decide`` call was made with §3.2's exact authority and derived summary."""
    name, summary, authority = call
    assert name == gate_name
    assert summary == f"chain {chain_name} step {step_id} — checkpoint {gate_name}"
    assert authority == WORKFLOW_GATE_DEFAULTS
    # `noninteractive` must stay absent so `decide` applies the real TTY detection (Req (d)).
    assert "noninteractive" not in authority


# --------------------------------------------------------------------------- #
# Approved: running on disk before the prompt, then succeeded and continues
# --------------------------------------------------------------------------- #


def test_an_approved_checkpoint_continues_and_records_the_mapping(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Req 5/Req 8/§3.2: ``running`` is already on disk when ``decide`` is called.

    The hand-calculated chain is ``[workflow, gate(merge-check), workflow]``: approving the
    checkpoint continues to the third step, so the record reads
    ``[succeeded, succeeded, succeeded]`` and both workflows ran in declared order. A gate step
    runs no workflow, so its row keeps ``run_id``/``args`` at ``None``.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []

    def observe(_gate_name: str) -> None:
        row = state.load_chain(_only_record_dir(paths)).step("checkpoint")
        assert row is not None
        assert row.status == state.RUNNING, "the pre-decide save must be on disk"
        assert row.started_at is not None

    decide, decisions = _recorder(
        {"merge-check": gates.GateOutcome("merge-check", True, gates.HUMAN, "typed y")},
        during=observe,
    )
    definition = _definition(
        _step("author", "prompt"),
        _gate("checkpoint", "merge-check"),
        _step("build", "implement", pr=4),
    )

    assert _run(definition, {}, paths, _workflows(calls), decide=decide) == chain.EXIT_OK

    assert [call["pr"] for call in calls] == [None, 4]
    assert len(decisions) == 1
    _expect_authority(decisions[0], "merge-check", "checkpoint")

    record = _records(paths)[0]
    assert [row.status for row in record.steps] == [
        state.SUCCEEDED,
        state.SUCCEEDED,
        state.SUCCEEDED,
    ]
    gate_row = record.steps[1]
    assert gate_row.exit_code == chain.EXIT_OK
    assert gate_row.started_at is not None and gate_row.ended_at is not None
    assert gate_row.run_id is None and gate_row.args is None
    assert gate_row.gate == {
        "name": "merge-check",
        "approved": True,
        "mechanism": gates.HUMAN,
        "detail": "typed y",
    }
    assert set(gate_row.gate) == set(chain.GATE_MAPPING_KEYS)
    out = capsys.readouterr().out
    assert "gate:   merge-check [human]" in out


# --------------------------------------------------------------------------- #
# Denied: exit 3, `failed` row, mapping recorded, no later dispatch
# --------------------------------------------------------------------------- #


def test_a_denied_checkpoint_stops_the_chain_at_exit_3(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Req 5/§10: denial is ``failed`` + exit 3 + the mapping — never a sixth status.

    The hand-calculated chain is again ``[workflow, gate(merge-check), workflow]``: denying
    the checkpoint returns 3, the record reads ``[succeeded, failed(3), planned]`` and the third
    step's workflow is never dispatched.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    decide, decisions = _recorder(
        {"merge-check": gates.GateOutcome("merge-check", False, gates.HUMAN_DENIED, "typed n")}
    )
    definition = _definition(
        _step("author", "prompt"),
        _gate("checkpoint", "merge-check"),
        _step("build", "implement"),
    )

    code = _run(definition, {}, paths, _workflows(calls), decide=decide)

    assert code == chain.EXIT_DENIED == 3
    assert [call["pr"] for call in calls] == [None]  # the third step was never dispatched
    _expect_authority(decisions[0], "merge-check", "checkpoint")
    record = _records(paths)[0]
    assert [row.status for row in record.steps] == [
        state.SUCCEEDED,
        state.FAILED,
        state.PLANNED,
    ]
    assert record.steps[1].exit_code == chain.EXIT_DENIED
    assert record.steps[1].gate == {
        "name": "merge-check",
        "approved": False,
        "mechanism": gates.HUMAN_DENIED,
        "detail": "typed n",
    }
    assert record.steps[2].exit_code is None
    captured = capsys.readouterr()
    assert "`merge-check`" in captured.err and "denied" in captured.err
    assert "exit 3" in captured.err
    assert "gate:   merge-check" not in captured.out  # a denial prints no success line


# --------------------------------------------------------------------------- #
# Non-interactive: fail closed inside `gates.decide`
# --------------------------------------------------------------------------- #


def test_a_noninteractive_session_fails_closed_at_exit_3(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Design §6/Z55 (a): no TTY, no approval — the real ``decide`` denies, the chain stops.

    The engine leaves ``noninteractive`` at its default, so the real TTY detection decides.
    ``AIDW_NONINTERACTIVE`` is unset and stdin is a non-TTY ``StringIO``, which is exactly the
    fail-closed path §6 defines; ``--yes``/``--skip-gates`` cannot rescue it because a
    configured chain never supplies them (Z55 (a)).
    """
    paths = _paths(tmp_path)
    monkeypatch.delenv("AIDW_NONINTERACTIVE", raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    calls: list[dict[str, Any]] = []
    seen: list[Decision] = []
    real_decide = gates.decide

    def spy(gate_name: str, summary: str, **authority: Any) -> gates.GateOutcome:
        seen.append((gate_name, summary, authority))
        return real_decide(gate_name, summary, **authority)

    definition = _definition(_step("author", "prompt"), _gate("checkpoint", "merge-check"))

    code = _run(definition, {}, paths, _workflows(calls), decide=spy)

    assert code == chain.EXIT_DENIED
    assert len(seen) == 1
    _expect_authority(seen[0], "merge-check", "checkpoint")
    row = _records(paths)[0].steps[1]
    assert row.status == state.FAILED
    assert row.exit_code == chain.EXIT_DENIED
    assert row.gate is not None
    assert row.gate["approved"] is False
    assert row.gate["mechanism"] == gates.NONINTERACTIVE


# --------------------------------------------------------------------------- #
# Interactive: Enter approves (the only approval path under the Z55 defaults)
# --------------------------------------------------------------------------- #


def test_pressing_enter_at_an_interactive_prompt_approves(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Design §6: Enter approves and the mechanism distinguishes consent from convenience.

    Interactivity is arranged explicitly — the TTY test is patched and stdin is answered with
    the empty line — because a bare ``StringIO`` stdin (or a patched ``input`` alone) still
    reads as a non-TTY and takes ``decide``'s fail-closed path, never ``human-default``. The
    ``decide`` seam spies on the real function's arguments and delegates to it, so both the
    authority claim and the real prompt are proven in one test.
    """
    paths = _paths(tmp_path)
    monkeypatch.delenv("AIDW_NONINTERACTIVE", raising=False)
    monkeypatch.setattr(gates, "_is_noninteractive", lambda: False)
    monkeypatch.setattr("builtins.input", lambda _prompt: "")

    seen: list[Decision] = []
    real_decide = gates.decide

    def spy(gate_name: str, summary: str, **authority: Any) -> gates.GateOutcome:
        seen.append((gate_name, summary, authority))
        return real_decide(gate_name, summary, **authority)

    calls: list[dict[str, Any]] = []
    definition = _definition(
        _step("author", "prompt"),
        _gate("checkpoint", "merge-check"),
        _step("build", "implement"),
    )

    assert _run(definition, {}, paths, _workflows(calls), decide=spy) == chain.EXIT_OK

    assert len(seen) == 1
    _expect_authority(seen[0], "merge-check", "checkpoint")
    assert [call["pr"] for call in calls] == [None, None]  # the chain continued
    row = _records(paths)[0].steps[1]
    assert row.status == state.SUCCEEDED
    assert row.gate is not None and row.gate["approved"] is True
    assert row.gate["mechanism"] == gates.HUMAN_DEFAULT
    out = capsys.readouterr().out
    # `decide` prints the header + the derived summary; the engine prints the outcome line.
    assert "=== Gate: merge-check ===" in out
    assert "chain deliver step checkpoint — checkpoint merge-check" in out
    assert "gate:   merge-check [human-default]" in out


# --------------------------------------------------------------------------- #
# The mechanism is recorded verbatim (the mapping is a faithful copy)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("approved", "mechanism"),
    [
        (True, gates.HUMAN),
        (True, gates.HUMAN_DEFAULT),
        (True, gates.APPROVE_ALL),
        (True, f"{gates.SKIP} ship"),
        (False, gates.HUMAN_DENIED),
        (False, gates.NONINTERACTIVE),
        (False, f"{gates.DENY} ship"),
    ],
)
def test_every_mechanism_lands_in_the_recorded_mapping(
    approved: bool, mechanism: str, tmp_path: Path
) -> None:
    """Req 4/§3.2: ``row.gate["mechanism"]`` is what ``decide`` returned, never rewritten.

    The engine supplies none of the flag mechanisms itself (Z55 (a)), but a mapping that
    rewrote or dropped an unexpected value would misreport a decision, so the four keys are a
    verbatim copy and this sweep pins that.
    """
    paths = _paths(tmp_path)
    decide, decisions = _recorder(
        {"ship": gates.GateOutcome("ship", approved, mechanism, "detail")}
    )
    definition = _definition(_gate("checkpoint", "ship"))

    code = _run(definition, {}, paths, _workflows([]), decide=decide)

    assert code == (chain.EXIT_OK if approved else chain.EXIT_DENIED)
    _expect_authority(decisions[0], "ship", "checkpoint")
    row = _records(paths)[0].steps[0]
    assert row.gate == {
        "name": "ship",
        "approved": approved,
        "mechanism": mechanism,
        "detail": "detail",
    }


# --------------------------------------------------------------------------- #
# `requires:` is evaluated before the checkpoint (Req 8, §6)
# --------------------------------------------------------------------------- #


def test_a_gate_whose_requires_is_unmet_never_prompts(tmp_path: Path) -> None:
    """Req 8/§6: the precondition runs first, the row stays ``planned`` and ``decide`` is
    never called — for the ``fail`` and the ``end`` outcome alike."""
    paths = _paths(tmp_path)
    sentinel = lambda *_args, **_name: pytest.fail("an unmet gate must not prompt")  # noqa: E731
    definition = _definition(
        _gate(
            "checkpoint",
            "merge-check",
            requires=(MappingProxyType({"token": "$input.missing"}),),
        )
    )

    assert _run(definition, {}, paths, _workflows([]), decide=sentinel) == chain.EXIT_REFUSED
    record = _records(paths)[0]
    assert record.steps[0].status == state.PLANNED
    assert record.steps[0].gate is None

    paths = _paths(tmp_path / "end")
    definition = _definition(
        _gate(
            "checkpoint",
            "merge-check",
            requires=(MappingProxyType({"token": "$input.missing", "on_unmet": "end"}),),
        )
    )

    assert _run(definition, {}, paths, _workflows([]), decide=sentinel) == chain.EXIT_OK
    assert _records(paths)[0].steps[0].status == state.PLANNED


# --------------------------------------------------------------------------- #
# --dry-run: print the checkpoint, prompt nothing, write nothing (§3.2, §11)
# --------------------------------------------------------------------------- #


def test_a_dry_run_prints_the_checkpoint_and_never_decides(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """§3.2/§11: the plan names the checkpoint (with its gate name), exits 0, writes nothing.

    ``decide`` is replaced by a sentinel that fails the test if it is ever called: a plan must
    never prompt. 07-C5.1 had to move ``gate`` out of ``STEP_TYPE_OWNER`` for this branch to be
    reachable at all — that refusal ran before the dry-run loop (Z55 (d)) — and 07-C5.2 has
    since deleted the table itself, so every step type now reaches this loop.
    """
    paths = _paths(tmp_path)
    sentinel = lambda *_args, **_name: pytest.fail("a dry run must not prompt")  # noqa: E731
    before = _tree(tmp_path)
    definition = _definition(
        _step("author", "prompt"),
        _gate("checkpoint", "merge-check"),
        _step("build", "implement", pr=9),
    )

    assert _run(definition, {}, paths, _workflows([]), dry_run=True, decide=sentinel) == 0

    assert not _chains_root(paths).exists()
    assert not paths[2].state_root.exists()
    assert _tree(tmp_path) == before
    lines = [
        line for line in capsys.readouterr().out.splitlines() if line.startswith("chain:")
    ]
    assert len(lines) == 3
    assert "checkpoint" in lines[1] and "gate" in lines[1] and "merge-check" in lines[1]
    # The plan is ordered, and the gate line replaces the `args:` plan row rather than
    # duplicating it (`args: none` would be a workflow-shaped line).
    assert "author" in lines[0] and "build" in lines[2]
    assert "args:" not in lines[1]


# --------------------------------------------------------------------------- #
# The mapping and the summary are the spec's, hand-calculated
# --------------------------------------------------------------------------- #


def test_the_gate_mapping_is_the_z50_four_keys() -> None:
    """Req 4/§3.2: the Z50 four keys from ``gates.GateOutcome`` — never ``GateRecord``.

    ``state.GateRecord``'s names are ``decision``/``at`` (the workflow run record's) and it
    has no ``approved``; copying it would write the wrong vocabulary onto a chain row.
    """
    assert chain.GATE_MAPPING_KEYS == ("name", "approved", "mechanism", "detail")
    outcome = gates.GateOutcome("merge-check", True, gates.HUMAN_DEFAULT, "pressed Enter")

    assert chain.gate_mapping(outcome) == {
        "name": "merge-check",
        "approved": True,
        "mechanism": "human-default",
        "detail": "pressed Enter",
    }
    assert "decision" not in chain.gate_mapping(outcome)
    assert "at" not in chain.gate_mapping(outcome)


def test_the_summary_is_derived_from_the_chain_and_step() -> None:
    """Req 3/Z55 (b): the summary is derived, never a config key — one hand-calculated form."""
    assert (
        chain.gate_summary("deliver", "checkpoint", "merge-check")
        == "chain deliver step checkpoint — checkpoint merge-check"
    )


def test_a_gate_step_without_a_gate_name_fails_closed(tmp_path: Path) -> None:
    """A hand-built ``gate`` descriptor with no name raises rather than prompting for null.

    A loaded chain cannot reach this (the loader makes ``gate`` mandatory for the type, §3),
    so the guard exists for the one seam the engine cannot type-check.
    """
    paths = _paths(tmp_path)
    definition = _definition(StepDefinition(id="checkpoint", type="gate"))

    with pytest.raises(ChainFieldError):
        _run(definition, {}, paths, _workflows([]), decide=lambda *_a, **_k: None)


# --------------------------------------------------------------------------- #
# A real `aidw run <chain> --dry-run`: the checkpoint line, no prompt, no record
# --------------------------------------------------------------------------- #


GATE_CHAINS_CONFIG = """\
schema_version: 2
chains:
  gated:
    steps:
      - id: author
        workflow: prompt
      - id: checkpoint
        gate: merge-check
      - id: build
        workflow: implement
"""


def _init_repo(path: Path) -> Path:
    """A tmp git repo whose ``aidw/config.yaml`` declares a chain with a ``gate`` step."""
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    aidw_dir = path / "aidw"
    aidw_dir.mkdir()
    (aidw_dir / "config.yaml").write_text(GATE_CHAINS_CONFIG, encoding="utf-8")
    return path


def test_the_real_cli_dry_run_prints_the_checkpoint_without_prompting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§11: ``aidw run <chain> --dry-run`` names the checkpoint, exits 0, no chains directory.

    This is the end-to-end half of Req 7: the plan line is reachable only because ``gate``
    left the undispatchable table, and no prompt appears because the dry-run branch runs before
    any ``gates.decide`` call. ``AIDW_STATE_DIR`` moves the state root out of the tree so the
    assertion is about the chain layer, not about where a checkout's state lives.
    """
    target = _init_repo(tmp_path / "target")
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))

    result = runner.invoke(app, ["--repo", str(target), "run", "gated", "--dry-run"])

    assert result.exit_code == 0, result.output
    lines = [line for line in result.stdout.splitlines() if line.startswith("chain:")]
    assert len(lines) == 3
    assert "checkpoint" in lines[1] and "merge-check" in lines[1]
    assert "Approve gate" not in result.output
    state_root = WorkspacePaths.resolve(TargetRepo.resolve(target)).state_root
    assert not (state_root / "chains").exists()


# --------------------------------------------------------------------------- #
# Seeded property run
# --------------------------------------------------------------------------- #

#: Pinned ``seed`` + ``numRuns`` (no ``hypothesis`` in this repo: pytest only, AGENTS.md
#: "Tests"). The sample *is* the seed, so a failure reproduces exactly.
CHAIN_GATE_PROPERTY_SEED = 20261217
CHAIN_GATE_PROPERTY_RUNS = 16

#: The generated step vocabulary: workflow names (each succeeds) and gate names (approved or
#: denied per sample). Gates outnumber workflows so a sample usually contains a checkpoint.
_PROPERTY_WORKFLOWS = ("prompt", "implement", "review")
_PROPERTY_GATES = ("merge-check", "publish-check", "human-signoff")
_PROPERTY_MECHANISMS = {
    True: (gates.HUMAN, gates.HUMAN_DEFAULT),
    False: (gates.HUMAN_DENIED, gates.NONINTERACTIVE),
}


def test_chain_gate_property(tmp_path: Path) -> None:
    """Seeded property run (``seed``/``numRuns`` pinned above) over generated gate chains.

    Invariants for every sample: the chain returns 3 exactly when its first non-approving
    checkpoint is denied and 0 otherwise; every workflow before that checkpoint ran, in
    declared order, and none after it did; every gate before it is ``succeeded`` with its own
    mapping and every later row is ``planned``; the denied row is ``failed`` with exit 3 and
    the mapping; every ``decide`` call carried exactly the workflow-default authority and the
    derived summary; and the caller's inputs are unmutated.
    """
    rng = random.Random(CHAIN_GATE_PROPERTY_SEED)

    for case in range(CHAIN_GATE_PROPERTY_RUNS):
        paths = _paths(tmp_path / f"case-{case}")
        kinds: list[tuple[str, str]] = []
        for _ in range(rng.randint(1, 5)):
            if rng.random() < 0.5:
                kinds.append(("workflow", rng.choice(_PROPERTY_WORKFLOWS)))
            else:
                kinds.append(("gate", rng.choice(_PROPERTY_GATES)))

        outcomes: dict[str, gates.GateOutcome] = {}
        steps: list[StepDefinition] = []
        denied_at: int | None = None
        for index, (kind, name) in enumerate(kinds):
            if kind == "workflow":
                steps.append(_step(f"s{index}", name, pr=index))
                continue
            approved = rng.random() < 0.6
            mechanism = rng.choice(_PROPERTY_MECHANISMS[approved])
            # A gate name is scoped to its chain, but the recorder is keyed by name and the
            # sample may declare the same checkpoint twice with different decisions, so each
            # generated gate gets its own name.
            gate_name = f"{name}-{index}"
            outcomes[gate_name] = gates.GateOutcome(
                gate_name, approved, mechanism, f"sample {case}"
            )
            steps.append(_gate(f"s{index}", gate_name))
            if not approved and denied_at is None:
                denied_at = index

        definition = _definition(*steps)
        calls: list[dict[str, Any]] = []
        decide, decisions = _recorder(outcomes)
        inputs = {"label": "07-C5.1", "count": rng.randint(1, 3)}
        supplied = dict(inputs)
        stop = len(kinds) if denied_at is None else denied_at

        result = _run(definition, inputs, paths, _workflows(calls), decide=decide)

        assert result == (chain.EXIT_OK if denied_at is None else chain.EXIT_DENIED), case
        expected_workflows = [step.args["pr"] for step in steps[:stop] if step.type == "workflow"]
        assert [call["pr"] for call in calls] == expected_workflows, case

        # A denied checkpoint *was* decided, so the decided prefix is one longer than the
        # succeeded one (the denied gate itself is the last call).
        decided = stop + (1 if denied_at is not None else 0)
        expected_gate_calls = [
            f"{name}-{index}"
            for index, (kind, name) in enumerate(kinds[:decided])
            if kind == "gate"
        ]
        assert [call[0] for call in decisions] == expected_gate_calls, case
        for (gate_name, _summary, authority), index in zip(
            decisions, [i for i, (kind, _) in enumerate(kinds[:decided]) if kind == "gate"]
        ):
            assert authority == WORKFLOW_GATE_DEFAULTS, case
            assert _summary == (
                f"chain deliver step s{index} — checkpoint {gate_name}"
            ), case

        rows = _records(paths)[0].steps
        assert [row.id for row in rows] == [f"s{i}" for i in range(len(kinds))], case
        for index, row in enumerate(rows):
            if index > stop or (index == stop and denied_at is None):
                assert row.status == state.PLANNED, case
                assert row.exit_code is None, case
                continue
            if index == denied_at:
                assert row.status == state.FAILED, case
                assert row.exit_code == chain.EXIT_DENIED, case
                continue
            assert row.status == state.SUCCEEDED, case
            assert row.exit_code == 0, case
            if row.type == "gate":
                assert row.gate is not None and row.gate["approved"] is True, case
                assert row.gate["mechanism"] in _PROPERTY_MECHANISMS[True], case
            else:
                assert row.gate is None, case

        assert inputs == supplied, case
