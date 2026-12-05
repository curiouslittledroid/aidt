"""Contract and property tests for ``chains.example.yaml`` (07-C7.1a; docs/specs/01-overview.md §3, docs/specs/04-workflows.md §8.6).

The shipped file is **copy-paste reference, not behaviour**: nothing in ``aidw/`` reads it,
so no other suite would notice it drifting from the chain contract. This module is that
notice. It loads the file through the **real** loader pair —
:func:`aidw.target_config.load_target_config` (so ``docs/specs/chain-contract.md`` §2.2's
``chains:``-requires-``schema_version: 2`` gate actually runs) and
:func:`aidw.chain_registry.load_chains` with the real :data:`aidw.chain_wiring.WORKFLOWS`
mapping — and asserts the whole composition against **one enumerated table**
(:data:`EXPECTED_CHAINS`): the ordered ``[(step id, type, workflow)]`` list, every step's
``args`` mapping, the declared ``inputs`` names/types/required-ness, every step's
``requires`` with its ``on_unmet``, and every step's ``gates`` policy.

Why a table and not prose: ``load_chains`` green is **not** runnable green. It validates
``args:`` **key membership** against the workflow signature (§4.2) and never
required-ness, so an example whose ``prompt`` step declared ``args: {}`` loads with zero
issues and raises ``TypeError`` at dispatch (the 07-C7.1a preflight's F2). Asserting the
bindings is what makes "runnable config" checkable.

The table is asserted to be a **total** description of the file, not a sample:
:func:`test_a_reordered_chain_fails_the_enumerated_table` and
:func:`test_a_re_gated_chain_fails_the_enumerated_table` break one composition each and
must fail it, and the seeded property run mutates the document randomly and requires every
sampled mutation either to be refused at load or to change the table.

Dispatchability is pinned separately (:func:`test_the_shipped_ids_are_dispatchable_by_name`):
the table asserts what the file *means*, and that test asserts an operator can reach it —
copy the file to a target's ``aidw/config.yaml``, name a chain, get the plan. It exists because
the 07-C7.1a integration run found the three ids shadowed by the legacy positional dispatch
even though ``--list`` showed them (docs/specs/08-decisions.md §17 Z69).

Two gate policies and only two, and they are the point (§7.2, §7.3, decision I1):
``review-and-fix`` keeps the human path (``approve-fix-pr: ask`` and no
``approve-followups`` policy), while ``prompt-to-fix`` is the one chain that approves a
gate (``approve-followups: approve``, legal without ``allow_unattended_gates``). The file
never approves a protected gate and never declares the lever.
"""

from __future__ import annotations

import copy
import random
import shutil
import subprocess
from pathlib import Path
from typing import Any, Mapping

import pytest
import yaml

from typer.testing import CliRunner

from aidw import chain_wiring
from aidw.chain_registry import (
    PROTECTED_GATE_NAMES,
    ChainDefinition,
    load_chains,
)
from aidw.cli import app
from aidw.config import ERROR
from aidw.paths import toolkit_root
from aidw.target_config import TargetConfig, load_target_config

#: The shipped file, resolved the way the toolkit resolves every repo-root asset.
EXAMPLE = toolkit_root() / "chains.example.yaml"

#: §11's ``aidw run --list`` order is **declaration order**, never alphabetical, so the
#: shipped file declares the three histories in the order operators know them.
EXPECTED_ORDER = ("task-to-pr", "review-and-fix", "prompt-to-fix")

#: One hand-calculated table, transcribed from the task's Requirements 2–4 and from
#: ``docs/specs/chain-contract.md`` §3/§4.1/§5.4 — never derived from the file under test.
#: Each step is ``(id, type, workflow, args, gates, requires)`` with ``requires`` a tuple
#: of ``(token, on_unmet)``; each chain is ``(name, inputs, steps)`` with ``inputs`` a
#: tuple of ``(name, type, required)``.
PROMPT_ARGS = {
    "phase": "$input.phase",
    "epic": "$input.epic",
    "task": "$input.task",
}
IMPLEMENT_ARGS = {"task_prompt_path": "task_prompt"}
PR_ARGS = {"pr": "pr_number"}
I2_REQUIRES = (("review_followups", "end"),)

EXPECTED_CHAINS: tuple[
    tuple[
        str,
        tuple[tuple[str, str, bool], ...],
        tuple[
            tuple[str, str, str | None, dict[str, str], dict[str, str], tuple],
            ...,
        ],
    ],
    ...,
] = (
    (
        "task-to-pr",
        (("phase", "string", True), ("epic", "string", True), ("task", "string", True)),
        (
            ("prompt", "workflow", "prompt", PROMPT_ARGS, {}, ()),
            ("implement", "workflow", "implement", IMPLEMENT_ARGS, {}, ()),
        ),
    ),
    (
        "review-and-fix",
        # `epic` is absent: review and fix take none. `phase`/`task` are declared even
        # though no step passes them as args — they are what the `pr_number` and
        # `review_followups` built-ins format the task branch from (§4.1, §5.4).
        (("phase", "string", True), ("task", "string", True)),
        (
            ("review", "workflow", "review", PR_ARGS, {}, ()),
            (
                "fix",
                "workflow",
                "fix",
                PR_ARGS,
                {"approve-fix-pr": "ask"},
                I2_REQUIRES,
            ),
        ),
    ),
    (
        "prompt-to-fix",
        (("phase", "string", True), ("epic", "string", True), ("task", "string", True)),
        (
            ("prompt", "workflow", "prompt", PROMPT_ARGS, {}, ()),
            ("implement", "workflow", "implement", IMPLEMENT_ARGS, {}, ()),
            ("review", "workflow", "review", PR_ARGS, {}, ()),
            (
                "fix",
                "workflow",
                "fix",
                PR_ARGS,
                {"approve-followups": "approve"},
                I2_REQUIRES,
            ),
        ),
    ),
)


# --------------------------------------------------------------------------- #
# Harness
# --------------------------------------------------------------------------- #


def _observed(
    chains: Mapping[str, ChainDefinition],
) -> tuple[tuple[str, tuple, tuple], ...]:
    """The loaded definition in :data:`EXPECTED_CHAINS`' shape (nothing derived from it)."""
    return tuple(
        (
            chain.name,
            tuple(
                (entry.name, entry.type, entry.required)
                for entry in chain.inputs.values()
            ),
            tuple(
                (
                    step.id,
                    step.type,
                    step.workflow,
                    dict(step.args),
                    dict(step.gates),
                    tuple(
                        (entry["token"], entry.get("on_unmet", "fail"))
                        for entry in step.requires
                    ),
                )
                for step in chain.steps
            ),
        )
        for chain in chains.values()
    )


def _load_example() -> tuple[TargetConfig, dict[str, ChainDefinition]]:
    """Load the shipped file exactly as an operator's repo config would be loaded."""
    config = load_target_config(EXAMPLE)
    assert config.issues == [], f"{EXAMPLE.name} is not a valid target config"
    chains, issues = load_chains(config, workflows=chain_wiring.WORKFLOWS)
    assert issues == [], f"{EXAMPLE.name} declares invalid chains: {issues}"
    assert chains is not None
    return config, chains


def _document() -> dict[str, Any]:
    """The shipped file as plain data, for the mutation cases below."""
    return yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))


def _load_document(
    tmp_path: Path, document: Mapping[str, Any]
) -> tuple[TargetConfig, dict[str, ChainDefinition] | None, list]:
    """Write a mutated document to a temp config file and load it through the real pair.

    ``(config, None, [])`` means §2.2's config-level gate refused it (``config.issues``),
    ``(config, chains, issues)`` means the config loaded and the chain layer judged it.
    """
    path = tmp_path / "aidw-config.yaml"
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    config = load_target_config(path)
    if config.issues:
        return config, None, []
    chains, issues = load_chains(config, workflows=chain_wiring.WORKFLOWS)
    return config, chains, issues


def _steps(document: Mapping[str, Any], chain: str) -> list[dict[str, Any]]:
    return document["chains"][chain]["steps"]


# --------------------------------------------------------------------------- #
# Requirement 1: a complete, valid `schema_version: 2` target config
# --------------------------------------------------------------------------- #


def test_the_shipped_example_is_a_complete_v2_target_config() -> None:
    """The file is a whole config (not a `chains:` fragment) and passes §2.2's gate."""
    config, chains = _load_example()

    assert config.schema_version == 2
    assert config.issues == []
    # Copy-paste reference, never a licensing lever: §7.3's `allow_unattended_gates` is
    # not declared, so approving a protected gate in this file would be refused at load.
    assert config.allow_unattended_gates is None
    # Declaration order, not alphabetical — §11's `--list` order.
    assert tuple(chains) == EXPECTED_ORDER


def test_the_shipped_ids_are_dispatchable_by_name(tmp_path: Path) -> None:
    """Requirement 1 as an operator exercises it: copy the file, name a chain, get a plan.

    `load_chains` green is not runnable green (module docstring), and `--list` green is not
    dispatchable either: before docs/specs/08-decisions.md §17 Z69 the three ids were shadowed by the legacy
    positional chains, so `aidw run task-to-pr --set …` was refused while `--list` showed
    it. This is the whole copy-paste story the file ships for, asserted through the real
    CLI with the real engine — `--dry-run` spawns nothing and writes no record.
    """
    target = tmp_path / "target"
    target.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=target, check=True)
    (target / "aidw").mkdir()
    shutil.copyfile(EXAMPLE, target / "aidw" / "config.yaml")

    result = CliRunner().invoke(
        app,
        [
            "--repo",
            str(target),
            "run",
            "prompt-to-fix",
            "--set",
            "phase=07",
            "--set",
            "epic=C7",
            "--set",
            "task=C7.1a",
            "--dry-run",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "takes no `--set`" not in result.stderr
    rows = [line for line in result.stdout.splitlines() if line.startswith("chain:")]
    # The full cycle, in declaration order — §11's plan rows, built-ins unresolved.
    assert [row.split()[2] for row in rows] == ["prompt", "implement", "review", "fix"]
    assert "pr='unknown (dry-run)'" in rows[2]
    assert list(target.rglob("chain.json")) == []


def test_the_file_is_reference_and_nothing_in_aidw_reads_it() -> None:
    """Requirement 1: no module reads it, so it can be a frozen example."""
    package = toolkit_root() / "aidw"
    readers = sorted(
        path.relative_to(toolkit_root()).as_posix()
        for path in package.rglob("*.py")
        if "chains.example" in path.read_text(encoding="utf-8")
    )

    assert readers == []


# --------------------------------------------------------------------------- #
# Requirements 2–4: the three compositions, as one enumerated table
# --------------------------------------------------------------------------- #


def test_the_three_historical_compositions_are_the_enumerated_table() -> None:
    """The whole file, hand-calculated: order, args, inputs, requires and gates."""
    _, chains = _load_example()

    assert _observed(chains) == EXPECTED_CHAINS


def test_exactly_two_gate_policies_and_never_a_protected_approval() -> None:
    """Requirement 3/4's gate policy, stated once more as the closed set it is.

    `review-and-fix` declares `approve-fix-pr: ask` and no `approve-followups` policy,
    `prompt-to-fix` declares `approve-followups: approve` and no `approve-fix-pr` policy,
    and `task-to-pr` declares none. Swapping the two would reproduce decision I1 in the
    wrong chain (docs/specs/04-workflows.md §8.6).
    """
    _, chains = _load_example()

    declared = {
        (name, step.id, gate, policy)
        for name, chain in chains.items()
        for step in chain.steps
        for gate, policy in step.gates.items()
    }

    assert declared == {
        ("review-and-fix", "fix", "approve-fix-pr", "ask"),
        ("prompt-to-fix", "fix", "approve-followups", "approve"),
    }
    # Never `deny` (config would refuse a gate the workflows own), and `approve` only on
    # the one gate §7.3 makes approvable without the lever.
    assert {policy for *_, policy in declared} <= {"ask", "approve"}
    assert not {
        gate for *_, gate, policy in declared if policy == "approve"
    } & set(PROTECTED_GATE_NAMES)


# --------------------------------------------------------------------------- #
# Non-vacuity: the table fails on a reordered or a re-gated chain
# --------------------------------------------------------------------------- #


def test_a_reordered_chain_fails_the_enumerated_table(tmp_path: Path) -> None:
    """`implement` before `prompt`, and `fix` before `review`, each change the table.

    Both load with **zero** issues — order is the chain's own composition, which no
    load-time rule refuses — so a green loader is no evidence the order is right.
    """
    _, shipped = _load_example()

    document = _document()
    _steps(document, "task-to-pr").reverse()
    _steps(document, "review-and-fix").reverse()

    config, chains, issues = _load_document(tmp_path, document)

    assert config is not None and config.issues == []
    assert issues == []
    assert chains is not None
    assert _observed(chains) != _observed(shipped)


def test_a_re_gated_chain_fails_the_enumerated_table(tmp_path: Path) -> None:
    """Each re-gating below loads clean and must still fail the table.

    The first gives `review-and-fix`'s fix step decision I1's approval (the chain that
    must keep the human path); the second adds *a* policy where `prompt-to-fix` must
    declare none for `approve-fix-pr`; the third removes the one approval
    `prompt-to-fix` exists to make.
    """
    _, shipped = _load_example()
    baseline = _observed(shipped)

    re_gatings = (
        ("review-and-fix", {"approve-fix-pr": "ask", "approve-followups": "approve"}),
        ("prompt-to-fix", {"approve-fix-pr": "ask", "approve-followups": "approve"}),
        ("prompt-to-fix", {}),
    )

    for chain_name, gates in re_gatings:
        document = _document()
        fix_step = _steps(document, chain_name)[-1]
        assert fix_step["id"] == "fix"
        fix_step["gates"] = copy.deepcopy(gates)

        config, chains, issues = _load_document(tmp_path, document)

        assert config is not None and config.issues == [], chain_name
        assert issues == [], chain_name
        assert chains is not None
        assert _observed(chains) != baseline, (chain_name, gates)


def test_a_chain_that_drops_the_i2_precondition_fails_the_enumerated_table(
    tmp_path: Path,
) -> None:
    """Decision I2 is the `requires`/`on_unmet: end` pair, so dropping it is a change.

    `on_unmet: fail` is the default, so the same token with no `on_unmet` is a *different*
    composition: it would stop the chain at exit 4 where I2 ends it at exit 0.
    """
    _, shipped = _load_example()

    document = _document()
    del _steps(document, "review-and-fix")[-1]["requires"]

    config, chains, issues = _load_document(tmp_path, document)

    assert config is not None and config.issues == []
    assert issues == []
    assert chains is not None
    assert _observed(chains) != _observed(shipped)


# --------------------------------------------------------------------------- #
# Fail-closed: the schema gate this file is loaded through
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("schema_version", [None, 1])
def test_a_chains_block_without_schema_version_2_is_refused(
    tmp_path: Path, schema_version: int | None
) -> None:
    """§2.2: a file declaring `chains:` must declare `schema_version: 2` — one error.

    This is why the test loads the file through :func:`load_target_config` and not
    through ``yaml.safe_load``: ``load_chains`` deliberately does not re-check the gate.
    """
    document = _document()
    if schema_version is None:
        del document["schema_version"]
    else:
        document["schema_version"] = schema_version

    config, chains, issues = _load_document(tmp_path, document)

    assert chains is None and issues == []
    assert len(config.issues) == 1
    assert config.issues[0].level == ERROR
    assert "schema_version" in config.issues[0].message


# --------------------------------------------------------------------------- #
# Purity: the loader reads the declared block, mutates nothing, writes nothing
# --------------------------------------------------------------------------- #


def test_loading_is_pure_and_the_loaded_definition_is_read_only() -> None:
    """No input mutation, no undeclared I/O, and a consumer cannot corrupt the models."""
    text = EXAMPLE.read_text(encoding="utf-8")
    document = yaml.safe_load(text)
    snapshot = copy.deepcopy(document)

    config = TargetConfig(
        schema_version=document["schema_version"], chains=document["chains"]
    )
    before = EXAMPLE.read_bytes()

    chains, issues = load_chains(config, workflows=chain_wiring.WORKFLOWS)
    assert issues == [] and chains is not None
    # The declared mapping is read, never rewritten (§4.2, load_chains is pure).
    assert document == snapshot
    # Two loads agree, and neither touched the file it was loaded from.
    assert _observed(_load_example()[1]) == _observed(_load_example()[1])
    assert EXAMPLE.read_bytes() == before

    with pytest.raises(TypeError):
        chains["task-to-pr"].steps[0].args["phase"] = "rewritten"  # type: ignore[index]
    with pytest.raises(TypeError):
        chains["review-and-fix"].steps[-1].gates["approve-fix-pr"] = "approve"  # type: ignore[index]


# --------------------------------------------------------------------------- #
# Seeded property run: the enumerated table is a total description of the file
# --------------------------------------------------------------------------- #

#: Pinned seed and run count (AGENTS.md "Tests": pytest only, no ``hypothesis``, so a
#: reproducible sample is the generator and there is no shrinking).
CHAINS_EXAMPLE_PROPERTY_SEED = 6825
CHAINS_EXAMPLE_PROPERTY_RUNS = 32

#: Every `prompt` step's three `$input` tokens, and the built-ins an `implement`/`review`/
#: `fix` step may bind. Used by the `args` mutation to pick a *different* value.
INPUT_TOKENS = ("$input.phase", "$input.epic", "$input.task")
BUILTIN_TOKENS = ("task_prompt", "task_worktree", "pr_number")


def _mutate(document: dict[str, Any], rng: random.Random) -> None:
    """Apply exactly one random composition mutation to ``document`` in place."""
    chains = document["chains"]
    chain_name = rng.choice(list(chains))
    steps = _steps(document, chain_name)
    kind = rng.choice(("swap", "regates", "arg", "requires", "input"))

    if kind == "swap" and len(steps) >= 2:
        first, second = rng.sample(range(len(steps)), 2)
        steps[first], steps[second] = steps[second], steps[first]
        return
    if kind == "regates":
        step = rng.choice(steps)
        options = ({"approve-fix-pr": "ask"}, {"approve-followups": "approve"}, {})
        options = tuple(option for option in options if option != dict(step.get("gates") or {}))
        step["gates"] = copy.deepcopy(rng.choice(options))
        return
    if kind == "arg":
        candidates = [step for step in steps if step.get("args")]
        step = rng.choice(candidates)
        key = rng.choice(list(step["args"]))
        values = INPUT_TOKENS if key.startswith("phase") or key.startswith("$input") else (
            INPUT_TOKENS + BUILTIN_TOKENS
        )
        values = tuple(value for value in values if value != step["args"][key])
        step["args"][key] = rng.choice(values)
        return
    if kind == "requires":
        step = rng.choice(steps)
        options = (
            ({"token": "review_followups", "on_unmet": "end"},),
            ({"token": "review_followups"},),
            ({"token": "task_worktree", "on_unmet": "end"},),
            (),
        )
        current = tuple(dict(entry) for entry in step.get("requires") or ())
        options = tuple(option for option in options if option != current)
        step["requires"] = [copy.deepcopy(entry) for entry in rng.choice(options)]
        return
    # kind == "input" (and the `swap` fallback for a one-step chain): required-ness.
    name = rng.choice(list(chains[chain_name]["inputs"]))
    entry = chains[chain_name]["inputs"][name]
    if "default" in entry:
        del entry["default"]
    else:
        entry["default"] = ""


def test_chains_example_property(tmp_path: Path) -> None:
    """Seeded property run (seed/runs pinned above): every mutation reloads differently.

    For every sampled single mutation of the shipped document, the loaded composition is
    **not** the shipped one: either the loader refuses it (a non-empty ``issues`` list, or
    a config-level refusal from §2.2's gate) or the enumerated table no longer equals
    :data:`EXPECTED_CHAINS`. That is what makes the table total rather than a sample — an
    example that could change without failing this module's assertions would be prose.
    """
    _, shipped = _load_example()
    baseline = _observed(shipped)
    original = _document()
    rng = random.Random(CHAINS_EXAMPLE_PROPERTY_SEED)

    for case in range(CHAINS_EXAMPLE_PROPERTY_RUNS):
        document = copy.deepcopy(original)
        _mutate(document, rng)
        assert document != original, f"case {case}: the generator changed nothing"

        config, chains, issues = _load_document(tmp_path, document)

        if config.issues or issues or chains is None:
            continue
        assert _observed(chains) != baseline, f"case {case}: {document}"
