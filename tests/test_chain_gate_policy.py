"""Contract tests for the per-step gate policy and its compilation (07-C5.3).

These tests are the executable specification of a ``workflow`` step's ``gates:`` policy: the
three values ``docs/specs/chain-contract.md`` §7.2 fixes, and the compilation
:func:`aidw.workflows.chain.compile_gate_policy` performs at the dispatch call site —
``approve`` → ``skip_gates``, ``deny`` → ``deny_gates``, ``ask`` → neither, and **never**
``approve_all`` (it would approve gates the step did not name: the decision-I1 widening
docs/specs/04-workflows.md §8.6 forbids). §7.3's protected-gate rule is enforced **at load**
(``aidw/chain_registry.py:_parse_gates``), so its refusals are exit 2 before any chain record
exists; the engine only compiles an already-validated definition.

What each section pins:

* **the 4×3 matrix** — every gate with every policy, asserted against the exact keywords a
  captured fake ``run()`` receives (not against a private helper's return value alone);
* **deny beats approve** — a ``deny`` policy reaches the real :func:`aidw.gates.decide` and
  is refused at exit 3 with the ``--deny-gates`` mechanism, proving this module hands the
  sets through rather than reimplementing ``deny`` > ``approve_all`` > ``skip``;
* **the transcript** — ``approve: approve-followups`` prints decision I1's
  ``chain:  auto-approving …`` line exactly once, through :data:`MESSAGES`' ``auto_approving``
  row, while a licensed protected-gate ``approve`` prints **no** chain-layer line at all;
* **per-step scope and purity** — compilation reads one step's mapping, returns fresh
  collections in ``GATE_NAMES`` order and never mutates the loaded ``StepDefinition``;
* **fail-closed at the CLI** — an invalid value and an unlicensed protected approval each
  exit 2 with the dotted seat named and **no** chain record directory created (§10).

No test invokes a real Pi model (``AGENTS.md``): the dispatch seam is a fake module whose
parameters mirror a workflow's real ``run()``, so an unexpected keyword raises ``TypeError``.
"""

from __future__ import annotations

import random
import subprocess
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any, Callable, Mapping

import pytest
from typer.testing import CliRunner

from aidw import gates
from aidw.chain_registry import (
    GATE_NAMES,
    GATE_POLICIES,
    PROTECTED_GATE_NAMES,
    ChainDefinition,
    StepDefinition,
    load_chains,
)
from aidw.chain_wiring import WORKFLOWS
from aidw.cli import app
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.target_config import TargetConfig
from aidw.workflows import chain as chain_workflow
from aidw.workflows.chain import compile_gate_policy

#: The chain name every case below declares, so a dotted seat reads as the declared one.
CHAIN = "deliver"

runner = CliRunner()


# --------------------------------------------------------------------------- #
# Fixtures and helpers — the engine seam, with a fake per dispatch
# --------------------------------------------------------------------------- #


def _paths(tmp_path: Path) -> tuple[TargetRepo, ToolkitPaths, WorkspacePaths]:
    """The three roots the engine forwards, built without a repository (no git spawn)."""
    target = tmp_path / "target"
    workspace = WorkspacePaths(
        workspace_root=tmp_path,
        state_root=tmp_path / "state" / "owner-repo",
        repo_slug="owner-repo",
    )
    repo = TargetRepo(root=target, git_dir=target / ".git", common_dir=target / ".git")
    return repo, ToolkitPaths.resolve(), workspace


def _step(
    step_id: str,
    workflow: str = "approve",
    *,
    gates: Mapping[str, Any] | None = None,
) -> StepDefinition:
    """One ``workflow`` step, exactly the model :func:`load_chains` returns."""
    return StepDefinition(
        id=step_id,
        type="workflow",
        workflow=workflow,
        gates=MappingProxyType(dict(gates or {})),
    )


def _definition(*steps: StepDefinition) -> ChainDefinition:
    return ChainDefinition(name=CHAIN, steps=tuple(steps))


def _recording_fake(calls: list[dict[str, Any]]) -> SimpleNamespace:
    """A workflow module whose ``run()`` records its keywords and exits 0.

    The parameters are explicit and mirror the four workflows that accept the gate
    parameters, so a dispatch passing a name the engine should not supply raises
    ``TypeError`` instead of passing silently.
    """

    def run(
        *,
        repo: Any,
        aidt: Any,
        workspace: Any,
        approve_all: bool = False,
        skip_gates: Any = None,
        deny_gates: Any = None,
        gate_default: Any = None,
        dry_run: bool = False,
        stream: bool = False,
    ) -> int:
        calls.append(
            {
                "repo": repo,
                "aidt": aidt,
                "workspace": workspace,
                "approve_all": approve_all,
                "skip_gates": skip_gates,
                "deny_gates": deny_gates,
                "gate_default": gate_default,
                "dry_run": dry_run,
                "stream": stream,
            }
        )
        return 0

    return SimpleNamespace(run=run)


def _deciding_fake(
    calls: list[dict[str, Any]], gate: str = "approve-followups"
) -> SimpleNamespace:
    """A workflow module that resolves ``gate`` through the **real** :func:`gates.decide`.

    It receives exactly the keywords the engine supplies and passes them through as the
    ``approve_all``/``skip``/``deny``/``gate_default`` authority — what every real workflow
    does inside its own ``run()``. A denial is exit 3 (a blocked run, docs/specs/06-configuration.md §14), so the
    chain's return value proves the priority order was handed through, not reimplemented.
    ``noninteractive=False`` keeps a hypothetical prompt out of the test: the policy under
    test always short-circuits (``deny`` or ``skip``) before a human would be asked.
    """

    def run(
        *,
        repo: Any,
        aidt: Any,
        workspace: Any,
        approve_all: bool = False,
        skip_gates: Any = None,
        deny_gates: Any = None,
        gate_default: Any = None,
        dry_run: bool = False,
        stream: bool = False,
    ) -> int:
        calls.append(
            {
                "repo": repo,
                "aidt": aidt,
                "workspace": workspace,
                "approve_all": approve_all,
                "skip_gates": skip_gates,
                "deny_gates": deny_gates,
                "gate_default": gate_default,
                "dry_run": dry_run,
                "stream": stream,
            }
        )
        outcome = gates.decide(
            gate,
            f"chain {CHAIN} step under test — checkpoint {gate}",
            approve_all=approve_all,
            skip=set(skip_gates or []),
            deny=set(deny_gates or []),
            gate_default=gate_default,
            noninteractive=False,
        )
        calls[-1]["outcome"] = outcome
        return 0 if outcome.approved else 3

    return SimpleNamespace(run=run)


def _modules(fake: SimpleNamespace) -> dict[str, SimpleNamespace]:
    """The injected ``workflows`` seam: one fake under each registry name."""

    return {name: fake for name in WORKFLOWS}


def _run(
    definition: ChainDefinition,
    paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths],
    workflows: Mapping[str, Any],
    **kwargs: Any,
) -> int:
    repo, aidt, workspace = paths
    return chain_workflow.run_chain(
        definition,
        {},
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        workflows=workflows,
        **kwargs,
    )


def _chains_root(paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths]) -> Path:
    return paths[2].state_root / "chains"


def _rows(paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths]) -> list[Any]:
    """Every recorded step row of the one published chain record, oldest first."""
    root = _chains_root(paths)
    assert root.is_dir(), sorted(paths[2].state_root.rglob("*"))
    records = [path for path in sorted(root.iterdir()) if (path / "chain.json").is_file()]
    assert len(records) == 1, [str(path) for path in records]
    return list(chain_workflow.state.load_chain(records[0]).steps)


# --------------------------------------------------------------------------- #
# Requirement 4 — the four gates × the three policies
# --------------------------------------------------------------------------- #

POLICY_CASES: tuple[tuple[str, str], ...] = tuple(
    (gate, policy) for gate in GATE_NAMES for policy in GATE_POLICIES
)


@pytest.mark.parametrize(
    ("gate", "policy"),
    POLICY_CASES,
    ids=[f"{gate}-{policy}" for gate, policy in POLICY_CASES],
)
def test_each_gate_and_policy_compiles_into_the_expected_sets(
    gate: str, policy: str, tmp_path: Path
) -> None:
    """Requirement 4/§7.2: ``approve`` → ``skip_gates``, ``deny`` → ``deny_gates``, ``ask`` →
    neither.

    Asserted against the keywords a captured fake ``run()`` actually receives, so the check
    covers the whole path (compile → ``engine_supplied`` override → ``dispatch_keywords``),
    not just the helper's return value. ``approve_all`` is ``False`` in every case: a policy
    never widens the boundary beyond the gate it names.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    definition = _definition(_step("act", gates={gate: policy}))

    code = _run(definition, paths, _modules(_recording_fake(calls)))

    assert code == 0
    keywords = calls[0]
    assert keywords["skip_gates"] == ([gate] if policy == "approve" else None)
    assert keywords["deny_gates"] == ([gate] if policy == "deny" else None)
    assert keywords["approve_all"] is False
    # The contract's priority is `gates.decide`'s, so the engine hands over nothing else.
    assert keywords["gate_default"] is None


def test_approve_is_never_compiled_to_approve_all() -> None:
    """Requirement 4/§8.6 I1: approving one gate must not approve the other three.

    ``approve_all=True`` approves every gate the workflow owns, so a step that named only
    ``approve-followups`` would also approve ``approve-implementation-pr``/``approve-fix-pr``
    — exactly the widening decision I1 forbids. ``approve`` therefore compiles to
    ``skip_gates``, uniformly, for all four gates.
    """
    skip, deny = compile_gate_policy({"approve-followups": "approve"})

    assert skip == ["approve-followups"]
    assert deny == []
    assert set(skip).isdisjoint(PROTECTED_GATE_NAMES)

    for gate in PROTECTED_GATE_NAMES:
        skip, _ = compile_gate_policy({gate: "approve"})
        assert skip == [gate], gate


def test_the_compiled_order_is_gate_names_order_not_declaration_order() -> None:
    """Requirement 6: a deterministic order, independent of the declared mapping's order."""
    skip, deny = compile_gate_policy(
        {
            "approve-fix-pr": "approve",
            "approve-task-prompt": "approve",
            "approve-followups": "deny",
            "approve-implementation-pr": "deny",
        }
    )

    assert skip == ["approve-task-prompt", "approve-fix-pr"]
    assert deny == ["approve-implementation-pr", "approve-followups"]


# --------------------------------------------------------------------------- #
# Requirement 4 — deny beats approve, through the real `gates.decide`
# --------------------------------------------------------------------------- #


def test_deny_beats_approve_and_the_gate_is_refused_at_exit_3(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Requirement 4/§6: a `deny` policy refuses the gate (exit 3), never auto-approves it.

    The real :func:`aidw.gates.decide` is called with the keywords the engine supplied, so
    the observed mechanism is ``--deny-gates approve-followups`` even though the same step
    could otherwise have been a ``skip``. That is how ``deny`` > ``approve_all`` > ``skip``
    is *handed through* rather than reimplemented here.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []

    code = _run(
        _definition(_step("approve", gates={"approve-followups": "deny"})),
        paths,
        _modules(_deciding_fake(calls)),
    )

    out = capsys.readouterr().out
    assert code == 3
    assert calls[0]["deny_gates"] == ["approve-followups"]
    assert calls[0]["skip_gates"] is None
    assert calls[0]["approve_all"] is False
    outcome = calls[0]["outcome"]
    assert outcome.approved is False
    assert outcome.mechanism == "--deny-gates approve-followups"
    # A denied gate is never announced as an auto-approval.
    assert "auto-approving" not in out
    rows = _rows(paths)
    assert (rows[0].status, rows[0].exit_code) == (chain_workflow.state.FAILED, 3)


def test_ask_leaves_the_workflows_own_gate_behaviour_intact(tmp_path: Path) -> None:
    """§7.2: ``ask`` adds the gate to neither set, so the workflow decides as it always did."""
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []

    code = _run(
        _definition(_step("approve", gates={name: "ask" for name in GATE_NAMES})),
        paths,
        _modules(_recording_fake(calls)),
    )

    assert code == 0
    assert calls[0]["skip_gates"] is None
    assert calls[0]["deny_gates"] is None
    assert calls[0]["approve_all"] is False


# --------------------------------------------------------------------------- #
# Requirement 5 — I1's line: followups only, through `MESSAGES`
# --------------------------------------------------------------------------- #


def test_approve_followups_prints_the_auto_approving_line_exactly_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Requirement 5/§7.3 I1: one announcement, formatted by the engine's one `MESSAGES` row.

    The prefix is the one the retired hardcoded chain printed for this approval
    (``chain:  auto-approving `approve-followups``), so the configured chain reproduces
    decision I1's observable behaviour; the tail is C6.2's to pin.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []

    code = _run(
        _definition(_step("approve", gates={"approve-followups": "approve"})),
        paths,
        _modules(_recording_fake(calls)),
    )

    out = capsys.readouterr().out
    expected = chain_workflow.MESSAGES["auto_approving"].format(
        gate="approve-followups", step="approve"
    )
    assert code == 0
    assert [line for line in out.splitlines() if "auto-approving" in line] == [expected]
    assert expected.startswith("chain:  auto-approving `approve-followups`")
    assert calls[0]["skip_gates"] == ["approve-followups"]


def test_a_licensed_protected_approval_prints_no_chain_layer_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Requirement 5/§7.3: a licensed protected ``approve`` is silent on the chain layer.

    The lever's operator-facing signal is ``aidw doctor``'s WARN (already shipped), and the
    workflow's own gate record (``--skip-gates <gate>``) is the audit trail — so this line is
    **not** the ``auto-approving`` line with another gate substituted, and not a new one.
    The skip itself is applied; only the announcement is followups-only.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    chains, issues = load_chains(
        TargetConfig(
            schema_version=2,
            chains={
                CHAIN: {
                    "steps": [
                        {
                            "id": "implement",
                            "workflow": "approve",
                            "gates": {"approve-implementation-pr": "approve"},
                        }
                    ]
                }
            },
            allow_unattended_gates=True,
        ),
        workflows=WORKFLOWS,
    )
    assert issues == []
    assert chains is not None

    code = _run(chains[CHAIN], paths, _modules(_recording_fake(calls)))

    out = capsys.readouterr().out
    assert code == 0
    assert "auto-approving" not in out
    assert "approve-implementation-pr" not in out
    # The approval is still applied — silence is about the transcript, not the authority.
    assert calls[0]["skip_gates"] == ["approve-implementation-pr"]


# --------------------------------------------------------------------------- #
# Requirement 6 — per-step scope, freshness and purity
# --------------------------------------------------------------------------- #


def test_a_steps_policy_never_widens_what_another_step_may_approve(tmp_path: Path) -> None:
    """Requirement 6/§7.2: each dispatch compiles **its own** step, never an accumulation.

    The second step declares the opposite kind of policy, so a compiler that carried state
    across steps would show up as a wrong second dispatch (and vice versa).
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []

    code = _run(
        _definition(
            _step("first", "approve", gates={"approve-followups": "approve"}),
            _step("second", "fix", gates={"approve-implementation-pr": "deny"}),
            _step("third", "implement"),
        ),
        paths,
        _modules(_recording_fake(calls)),
    )

    assert code == 0
    assert (calls[0]["skip_gates"], calls[0]["deny_gates"]) == (
        ["approve-followups"],
        None,
    )
    assert (calls[1]["skip_gates"], calls[1]["deny_gates"]) == (
        None,
        ["approve-implementation-pr"],
    )
    # A step with no policy at all gets the workflows' own defaults.
    assert (calls[2]["skip_gates"], calls[2]["deny_gates"]) == (None, None)


def test_compilation_returns_fresh_collections_and_never_mutates_the_step() -> None:
    """Requirement 6: fresh lists every call, a read-only model, a deterministic result."""
    gates_map = MappingProxyType(
        {"approve-fix-pr": "deny", "approve-followups": "approve"}
    )
    step = StepDefinition(id="act", type="workflow", workflow="fix", gates=gates_map)
    before = dict(step.gates)

    first_skip, first_deny = compile_gate_policy(step.gates)
    second_skip, second_deny = compile_gate_policy(step.gates)

    assert (first_skip, first_deny) == (["approve-followups"], ["approve-fix-pr"])
    assert (second_skip, second_deny) == (first_skip, first_deny)
    # Fresh containers: a consumer mutating one result cannot change the next call's.
    assert first_skip is not second_skip
    assert first_deny is not second_deny
    first_skip.append("approve-implementation-pr")
    first_deny.clear()
    assert compile_gate_policy(step.gates) == (["approve-followups"], ["approve-fix-pr"])

    # The loaded mapping is untouched, and the frozen model still refuses writes.
    assert dict(step.gates) == before
    with pytest.raises(TypeError):
        step.gates["approve-fix-pr"] = "approve"  # type: ignore[index]


def test_a_dry_run_prints_the_plan_and_compiles_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Requirement 7/§11: a plan prompts nothing, announces nothing and writes no record.

    The compile step lives on the dispatch path only, so a ``--dry-run`` keeps printing the
    existing ``resolve_args`` plan line: no gate line, no ``auto-approving`` line, and no
    chain record directory (§8: a plan is never a ``--resume`` target).
    """
    paths = _paths(tmp_path)

    code = _run(
        _definition(_step("approve", gates={"approve-followups": "approve"})),
        paths,
        _modules(_recording_fake([])),
        dry_run=True,
    )

    out = capsys.readouterr().out
    assert code == 0
    # The plan line is the existing one: step, type, workflow, resolved arguments.
    assert [line for line in out.splitlines() if line.startswith("chain:  plan")] == [
        "chain:  plan  approve  workflow  approve  args: none"
    ]
    assert "auto-approving" not in out
    assert "skip_gates" not in out
    assert not _chains_root(paths).exists()


def test_compilation_reads_one_mapping_and_touches_nothing_else() -> None:
    """Requirement 6/purity: an empty policy is ``([], [])`` and a bogus value is ignored.

    A value the loader would have refused cannot reach a compiled definition, so the
    compiler's contract is narrow on purpose: only the two literal policies move a gate.
    """
    assert compile_gate_policy({}) == ([], [])
    assert compile_gate_policy(
        {"approve-followups": "later", "approve-fix-pr": True}
    ) == ([], [])
    # Look-alike values are not policies.
    assert compile_gate_policy({"approve-followups": "Approve"}) == ([], [])


# --------------------------------------------------------------------------- #
# Requirement 2/3 — fail-closed at load, before any chain record (§10)
# --------------------------------------------------------------------------- #


def _init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)


def _init_chain_repo(path: Path, config: str) -> Path:
    """A tmp target repo whose ``<target>/aidw/config.yaml`` declares ``config``."""
    _init_repo(path)
    aidw_dir = path / "aidw"
    aidw_dir.mkdir()
    (aidw_dir / "config.yaml").write_text(config, encoding="utf-8")
    return path


@pytest.fixture
def scratch_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path]:
    """A tmp target repo plus the state root it resolves to, isolated under ``tmp_path``.

    ``AIDW_STATE_DIR`` overrides the state base so a run's chain record lands in the test's
    own tree rather than the developer's ``~/.aidw``; ``_no_chain_record`` then reads exactly
    the path the CLI would have written.
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    target = tmp_path / "target"
    return target, tmp_path / "state"


def _state_root(target: Path) -> Path:
    return WorkspacePaths.resolve(TargetRepo.resolve(target)).state_root


def _config(*, gate: str, policy: Any, lever: bool = False) -> str:
    return (
        "schema_version: 2\n"
        "chains:\n"
        "  deliver:\n"
        "    steps:\n"
        "      - id: implement\n"
        "        workflow: approve\n"
        f"        gates: {{{gate}: {policy}}}\n"
        + ("allow_unattended_gates: true\n" if lever else "")
    )


@pytest.mark.parametrize("policy", ["later", "Approve", "true", "''"])
def test_an_invalid_gates_value_is_exit_2_with_no_chain_record(
    policy: str, scratch_target: tuple[Path, Path]
) -> None:
    """Requirement 1/§10: a value outside the three policies is refused before any record."""
    target, _state = scratch_target
    _init_chain_repo(target, _config(gate="approve-followups", policy=policy))

    result = runner.invoke(app, ["--repo", str(target), "run", "deliver"])

    assert result.exit_code == 2, result.output
    assert "error: chains.deliver.steps[0].gates" in result.stderr
    assert "must be one of" in result.stderr
    assert not (_state_root(target) / "chains").exists()


def test_an_unlicensed_protected_approval_is_exit_2_with_no_chain_record(
    scratch_target: tuple[Path, Path],
) -> None:
    """Requirement 2/§7.3: the protected-gate rule refuses at load, naming gate and lever."""
    target, _state = scratch_target
    _init_chain_repo(
        target, _config(gate="approve-implementation-pr", policy="approve")
    )

    result = runner.invoke(app, ["--repo", str(target), "run", "deliver"])

    assert result.exit_code == 2, result.output
    assert "error: chains.deliver.steps[0].gates" in result.stderr
    assert "`approve-implementation-pr`" in result.stderr
    assert "`allow_unattended_gates: true`" in result.stderr
    assert not (_state_root(target) / "chains").exists()


def test_a_followups_approval_runs_end_to_end_and_auto_approves_the_gate(
    scratch_target: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Requirement 5, end to end through `aidw run`: the line prints and the gate is skipped.

    A real configured chain — loaded from a scratch ``aidw/config.yaml`` through the CLI's
    own discovery — is dispatched with a fake workflow module, because the real one would
    invoke a Pi model (``AGENTS.md``). The fake resolves the gate with the **real**
    :func:`aidw.gates.decide`, so the observed mechanism is ``--skip-gates approve-followups``:
    the printed line and the applied approval are the same decision.
    """
    target, _state = scratch_target
    _init_chain_repo(
        target, _config(gate="approve-followups", policy="approve")
    )
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        chain_workflow, "WORKFLOWS", _modules(_deciding_fake(calls))
    )

    result = runner.invoke(app, ["--repo", str(target), "run", "deliver"])

    assert result.exit_code == 0, result.output
    assert "chain:  auto-approving `approve-followups`" in result.stdout
    assert calls[0]["skip_gates"] == ["approve-followups"]
    assert calls[0]["outcome"].approved is True
    assert calls[0]["outcome"].mechanism == "--skip-gates approve-followups"
    # §8: the record exists and the step succeeded.
    assert list((_state_root(target) / "chains").glob("*/chain.json"))


def test_a_licensed_protected_approval_runs_from_the_cli_and_stays_silent(
    scratch_target: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Requirement 2/5: the lever licenses the approval and the transcript stays quiet."""
    target, _state = scratch_target
    _init_chain_repo(
        target,
        _config(
            gate="approve-implementation-pr", policy="approve", lever=True
        ),
    )
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        chain_workflow, "WORKFLOWS", _modules(_recording_fake(calls))
    )

    result = runner.invoke(app, ["--repo", str(target), "run", "deliver"])

    assert result.exit_code == 0, result.output
    assert "auto-approving" not in result.stdout
    assert calls[0]["skip_gates"] == ["approve-implementation-pr"]


# --------------------------------------------------------------------------- #
# The seeded property runs (pytest only, pinned seed + numRuns, no shrinking)
# --------------------------------------------------------------------------- #

#: Pinned seeds and sample counts for the two sweeps below — the repo's property-test
#: convention (``AGENTS.md`` "Tests"): a fixed, reproducible sample, no ``hypothesis``.
GATE_POLICY_COMPILE_PROPERTY_SEED = 5317
GATE_POLICY_COMPILE_PROPERTY_RUNS = 48
GATE_POLICY_LOAD_PROPERTY_SEED = 6203
GATE_POLICY_LOAD_PROPERTY_RUNS = 48

#: The values a generated policy may carry: the three policies, two values the loader
#: refuses, and a non-string a YAML reader could produce.
_POLICY_SAMPLES: tuple[Any, ...] = ("approve", "deny", "ask", "later", True, None)


def _random_policy(rng: random.Random) -> dict[str, Any]:
    """One generated policy: a random subset of the four gates with a random value each."""
    return {
        name: rng.choice(_POLICY_SAMPLES)
        for name in GATE_NAMES
        if rng.random() < 0.6
    }


def test_gate_policy_compilation_property() -> None:
    """Seeded sweep (pinned above) over generated policies: the compiler's invariants.

    For every sample: ``skip`` is exactly the ``GATE_NAMES`` entries whose policy is
    ``approve``, ``deny`` exactly those carrying ``deny`` (so the two sets are disjoint and
    in gate order), everything else moves nothing, the input mapping is unmutated, and a
    second call returns equal — but fresh — collections.
    """
    rng = random.Random(GATE_POLICY_COMPILE_PROPERTY_SEED)

    for case in range(GATE_POLICY_COMPILE_PROPERTY_RUNS):
        policy = _random_policy(rng)
        before = dict(policy)

        skip, deny = compile_gate_policy(policy)

        assert skip == [name for name in GATE_NAMES if policy.get(name) == "approve"], (
            case,
            policy,
        )
        assert deny == [name for name in GATE_NAMES if policy.get(name) == "deny"], (
            case,
            policy,
        )
        assert not set(skip) & set(deny), (case, policy)
        # Only the literal policies count: an invalid value or a look-alike is ignored.
        assert not [name for name in skip + deny if policy.get(name) not in GATE_POLICIES]
        assert policy == before, (case, policy)

        again_skip, again_deny = compile_gate_policy(policy)
        assert (again_skip, again_deny) == (skip, deny), (case, policy)
        assert again_skip is not skip and again_deny is not deny, (case, policy)


def test_gate_policy_load_property() -> None:
    """Seeded sweep (pinned above) over generated policies: the loader's two refusals.

    For every sample and both lever states, ``load_chains`` emits exactly one ``Issue`` per
    offending gate — one per invalid value, plus one per protected ``approve`` when the lever
    is not the literal ``True`` — always on the bare ``…steps[0].gates`` seat; the block
    loads exactly when that count is zero; and the declared mapping is never mutated.
    """
    rng = random.Random(GATE_POLICY_LOAD_PROPERTY_SEED)

    for case in range(GATE_POLICY_LOAD_PROPERTY_RUNS):
        policy = _random_policy(rng)
        declared = {
            CHAIN: {
                "steps": [
                    {
                        "id": "implement",
                        "workflow": "approve",
                        "gates": dict(policy),
                    }
                ]
            }
        }
        snapshot = {CHAIN: {"steps": [dict(declared[CHAIN]["steps"][0])]}}
        snapshot[CHAIN]["steps"][0]["gates"] = dict(policy)

        invalid = [
            name
            for name in GATE_NAMES
            if name in policy and policy[name] not in GATE_POLICIES
        ]
        protected = [
            name for name in PROTECTED_GATE_NAMES if policy.get(name) == "approve"
        ]

        for licensed in (False, True):
            loaded, issues = load_chains(
                TargetConfig(
                    schema_version=2,
                    chains=declared,
                    allow_unattended_gates=licensed,
                ),
                workflows=WORKFLOWS,
            )
            expected = len(invalid) + (0 if licensed else len(protected))

            assert len(issues) == expected, (case, policy, licensed, issues)
            assert all(
                issue.source == f"chains.{CHAIN}.steps[0].gates" for issue in issues
            ), (case, policy, issues)
            assert (loaded is not None) is (expected == 0), (case, policy, licensed)
            # Declared-only is about reading, never writing: the block is unmutated.
            assert declared == snapshot, (case, policy)
