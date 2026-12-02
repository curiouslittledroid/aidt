"""Contract tests for the chain vocabulary and its fail-closed validator (07-C3.1).

These tests are the executable specification of :mod:`aidw.chain_registry`, one test per
rule the task prompt's requirements 2–9 state, against ``docs/chain-contract.md``
§§3–7.2 and design §17 Z38/Z40/Z41:

- unknown keys are refused at **every** level — chain, ``inputs.<name>``, step (with a
  per-step-type allowlist), a ``requires[j]`` entry and a ``script`` step's inner mapping
  — and a key belonging to another step type is refused rather than silently dropped;
- each step declares exactly one of ``workflow``/``gate``/``script``, an ``id`` unique in
  its chain, and a ``workflow`` that names a ``stage_registry.DEFAULTS`` key (``approve``,
  never ``approve-followups``);
- ``inputs`` types are the closed four, a ``default`` is type-checked against its declared
  type, and an input without one is required;
- ``requires`` entries are ``{token, on_unmet}`` mappings with a closed outcome set;
- a ``script`` step's ``cwd``/``run``/``env`` are checked and its ``artifacts`` are
  carried verbatim (C5.2's shape);
- ``gates`` names only the four workflow gates, while a ``gate`` **step**'s name is the
  chain's own free-form checkpoint;
- every token is one whole §5.1 form, atomic, earlier-steps-only, never an expression,
  ``$input``-declaring, and never a ``workflow`` step's undefined output key;
- every violation is **one** ``Issue(ERROR, …)`` on the value's dotted path, the chain
  set is ``None`` when anything is wrong, and the validator is pure.

The hand-mutated cases all start from :data:`VALID_CHAINS` and break exactly one rule, so
a validator that ignored its input would fail the "no issues" half rather than pass
vacuously. ``tests/test_target_config.py`` owns the JSON-Schema half of the block shape.
"""

from __future__ import annotations

import ast
import copy
import inspect
import random
from pathlib import Path
from typing import Any, Callable, Mapping

import pytest
import yaml

from aidw.chain_registry import (
    BUILTIN_TOKENS,
    CHAIN_KEYS,
    GATE_NAMES,
    INPUT_TYPES,
    ON_UNMET,
    REQUIRES_KEYS,
    SCRIPT_CWDS,
    SCRIPT_ENV_RESERVED,
    SCRIPT_KEYS,
    STEP_KEYS,
    STEP_TYPES,
    ChainDefinition,
    ChainError,
    ChainFieldError,
    ChainInput,
    StepDefinition,
    UnknownChainError,
    load_chains,
)
from aidw.config import ERROR, Issue
from aidw.paths import toolkit_root
from aidw.stage_registry import DEFAULTS
from aidw.target_config import TargetConfig
from aidw.workflows import approve as approve_workflow
from aidw.workflows import fix as fix_workflow
from aidw.workflows import implement as implement_workflow
from aidw.workflows import prompt as prompt_workflow

#: The chain name every case below uses, so an expected dotted path reads as the declared
#: one (``chains.deliver.steps[1].args``).
CHAIN = "deliver"

#: A **valid** chain block covering all three step types, a token in ``args``, a built-in
#: precondition, a script step with ``cwd``/``env``/``artifacts`` and all four input types.
#: Every mutation below is this dict with exactly one rule broken.
VALID_CHAINS: dict[str, Any] = {
    CHAIN: {
        "inputs": {
            "task": {"type": "string"},
            "dry_run": {"type": "bool", "default": False},
            "revisions": {"type": "int", "default": 3},
            "spec": {"type": "path", "default": "docs/specs/07.md"},
        },
        "steps": [
            {
                "id": "implement",
                "workflow": "implement",
                "args": {
                    "phase": "$input.task",
                    "pr": "pr_number",
                    "dry_run": "$input.dry_run",
                    "iterations": 3,
                },
                "gates": {"approve-implementation-pr": "approve"},
                "requires": [{"token": "$input.spec"}],
            },
            {
                "id": "check",
                "gate": "merge-check",
                "requires": [{"token": "task_worktree", "on_unmet": "end"}],
            },
            {
                "id": "merge",
                "script": {
                    "run": ["scripts/merge-pr.sh", "--squash"],
                    "cwd": "pr_worktree",
                    "env": {"MERGE_MODE": "squash"},
                    "artifacts": {"log": "merge.log"},
                },
                "requires": [{"token": "$input.dry_run"}],
            },
        ],
    }
}


# --------------------------------------------------------------------------- #
# Helpers — every case starts from the same valid declaration
# --------------------------------------------------------------------------- #


def _declared() -> dict[str, Any]:
    """A fresh deep copy of :data:`VALID_CHAINS` (no test can leak into another)."""
    return copy.deepcopy(VALID_CHAINS)


def _load(chains: Any) -> tuple[dict[str, ChainDefinition] | None, list[Issue]]:
    return load_chains(TargetConfig(schema_version=2, chains=chains), workflows={})


def _chain(chains: dict[str, Any]) -> dict[str, Any]:
    return chains[CHAIN]


def _step(chains: dict[str, Any], index: int) -> dict[str, Any]:
    return _chain(chains)["steps"][index]


def _only(issues: list[Issue]) -> Issue:
    """The single issue a one-rule break must produce (never two, never zero)."""
    assert len(issues) == 1, [str(issue) for issue in issues]
    return issues[0]


def _assert_one(
    chains: Any, source: str, *, needle: str | None = None
) -> Issue:
    """Load one broken declaration and pin its single issue's level, source and message."""
    loaded, issues = _load(chains)
    issue = _only(issues)
    assert loaded is None
    assert issue.level == ERROR
    assert issue.source == source, str(issue)
    if needle is not None:
        assert needle in issue.message, str(issue)
    return issue


#: One mutation per rule: an id, the mutation applied to a valid declaration, and the
#: dotted path the refusal must name. ``mutation`` mutates the fresh copy in place.
_MUTATION = Callable[[dict[str, Any]], None]


def _set(path: tuple[Any, ...], value: Any) -> _MUTATION:
    def mutate(chains: dict[str, Any]) -> None:
        target: Any = chains
        for part in path[:-1]:
            target = target[part]
        target[path[-1]] = value

    return mutate


def _drop(path: tuple[Any, ...]) -> _MUTATION:
    def mutate(chains: dict[str, Any]) -> None:
        target: Any = chains
        for part in path[:-1]:
            target = target[part]
        del target[path[-1]]

    return mutate


def _update(path: tuple[Any, ...], **values: Any) -> _MUTATION:
    def mutate(chains: dict[str, Any]) -> None:
        target: Any = chains
        for part in path:
            target = target[part]
        target.update(values)

    return mutate


def _step_path(index: int, *rest: Any) -> tuple[Any, ...]:
    return (CHAIN, "steps", index, *rest)


#: The dotted-path table test (requirement 9): one break per violation kind, in order,
#: each naming exactly the path the contract's ``Issue.source`` convention requires.
PATH_CASES: tuple[tuple[str, _MUTATION, str], ...] = (
    ("chain-unknown-key", _update((CHAIN,), extra=1), f"chains.{CHAIN}"),
    (
        "inputs-unknown-key",
        _update((CHAIN, "inputs", "task"), label="x"),
        f"chains.{CHAIN}.inputs.task",
    ),
    (
        # The mutations touch inputs no token references (`spare`), so the type rule is
        # isolated: removing a *referenced* input would also (correctly) refuse every
        # `$input` naming it, which is a different rule's test.
        "input-bad-type",
        _set((CHAIN, "inputs", "spare"), {"type": "float"}),
        f"chains.{CHAIN}.inputs.spare",
    ),
    (
        "input-bad-default",
        _set((CHAIN, "inputs", "spare"), {"type": "int", "default": "three"}),
        f"chains.{CHAIN}.inputs.spare",
    ),
    (
        "step-unknown-key",
        _update(_step_path(1), args={"pr": "pr_number"}),
        f"chains.{CHAIN}.steps[1].args",
    ),
    (
        "step-missing-id",
        _drop(_step_path(1, "id")),
        f"chains.{CHAIN}.steps[1].id",
    ),
    (
        # A second discriminator is refused once, on its own field (requirement 3's trap):
        # step 1 declared `gate:` first, so the added `workflow:` is the extra key.
        "step-two-types",
        _update(_step_path(1), workflow="implement"),
        f"chains.{CHAIN}.steps[1].workflow",
    ),
    (
        "step-unknown-workflow",
        _set(_step_path(0, "workflow"), "assess"),
        f"chains.{CHAIN}.steps[0].workflow",
    ),
    (
        "step-unknown-gate-name",
        _set(_step_path(0, "gates"), {"merge-check": "approve"}),
        f"chains.{CHAIN}.steps[0].gates",
    ),
    (
        "step-bad-args-shape",
        _set(_step_path(0, "args"), ["$input.task"]),
        f"chains.{CHAIN}.steps[0].args",
    ),
    (
        "step-arg-token",
        _update(_step_path(0, "args"), phase="docs/$input.task/x.md"),
        f"chains.{CHAIN}.steps[0].args",
    ),
    (
        "step-bad-cwd",
        _set(_step_path(2, "script", "cwd"), "somewhere"),
        f"chains.{CHAIN}.steps[2].cwd",
    ),
    (
        "step-bad-run",
        _set(_step_path(2, "script", "run"), []),
        f"chains.{CHAIN}.steps[2].run",
    ),
    (
        "step-bad-env",
        _update(_step_path(2, "script", "env"), MERGE_MODE="$input.task"),
        f"chains.{CHAIN}.steps[2].env",
    ),
    (
        "script-unknown-key",
        _update(_step_path(2, "script"), shell=True),
        f"chains.{CHAIN}.steps[2].script",
    ),
    (
        "requires-unknown-key",
        _update(_step_path(1, "requires", 0), when="now"),
        f"chains.{CHAIN}.steps[1].requires[0]",
    ),
    (
        "requires-no-token",
        _drop(_step_path(1, "requires", 0, "token")),
        f"chains.{CHAIN}.steps[1].requires[0]",
    ),
    (
        "requires-bad-on-unmet",
        _set(_step_path(1, "requires", 0, "on_unmet"), "skip"),
        f"chains.{CHAIN}.steps[1].requires[0]",
    ),
    (
        "requires-bad-token",
        _set(_step_path(1, "requires", 0, "token"), "env.HOME"),
        f"chains.{CHAIN}.steps[1].requires[0]",
    ),
)


# --------------------------------------------------------------------------- #
# The models and the happy path
# --------------------------------------------------------------------------- #


def test_a_valid_block_loads_into_the_frozen_models() -> None:
    """Requirements 1/3/4/6: the declared shapes become frozen, read-only models."""
    chains, issues = _load(_declared())

    assert issues == []
    assert chains is not None and list(chains) == [CHAIN]
    chain = chains[CHAIN]
    assert isinstance(chain, ChainDefinition)
    assert chain.name == CHAIN

    assert list(chain.inputs) == ["task", "dry_run", "revisions", "spec"]
    assert chain.inputs["task"] == ChainInput(name="task", type="string", required=True)
    assert chain.inputs["revisions"].default == 3
    assert chain.inputs["revisions"].required is False
    assert chain.inputs["dry_run"].default is False
    # A declared default and `required` can never disagree.
    for item in chain.inputs.values():
        assert item.required is (item.default is None)

    implement, check, merge = chain.steps
    assert isinstance(implement, StepDefinition)
    assert (implement.id, implement.type, implement.workflow) == (
        "implement",
        "workflow",
        "implement",
    )
    assert implement.args["pr"] == "pr_number"
    assert implement.gates == {"approve-implementation-pr": "approve"}
    assert (check.type, check.gate) == ("gate", "merge-check")
    assert (merge.type, merge.script["cwd"]) == ("script", "pr_worktree")
    assert merge.script["run"] == ["scripts/merge-pr.sh", "--squash"]
    assert merge.requires == ({"token": "$input.dry_run"},)

    # Frozen and read-only: a consumer cannot mutate what was loaded.
    with pytest.raises(Exception):
        chain.steps = ()  # type: ignore[misc]
    with pytest.raises(TypeError):
        implement.args["pr"] = "x"  # type: ignore[index]
    with pytest.raises(TypeError):
        merge.script["cwd"] = "control_worktree"  # type: ignore[index]


def test_an_absent_or_bare_chains_block_is_the_normal_no_chains_state() -> None:
    """A config that declares no chains, and a bare ``chains:`` (YAML null)."""
    for declared in (None, {}):
        chains, issues = _load(declared)
        assert (chains, issues) == ({}, [])


def test_a_non_mapping_chains_block_is_one_issue_on_chains() -> None:
    """Requirement 2: the block itself must be a mapping before anything inside it is read."""
    for declared in (["deliver"], "deliver", 2):
        _assert_one(declared, "chains", needle="must be a mapping of chain name")


def test_a_chain_that_is_not_a_mapping_is_refused_on_its_own_path() -> None:
    """Requirement 2: a chain name maps to a definition, not to a step list or a string."""
    for declared in (["steps"], "steps", 2):
        _assert_one({CHAIN: declared}, f"chains.{CHAIN}", needle="must be a mapping")


def test_load_chains_does_not_re_check_the_schema_version_gate() -> None:
    """Requirement 2: the ``chains:``-requires-``schema_version: 2`` gate stays the loader's.

    ``aidw/target_config.py:_check_chains_schema_version`` already refused a v1 file that
    declares ``chains:``, and it is the *only* refusal for it (Z38: one error, never
    doubled). ``load_chains`` therefore reads no version at all: handed the same valid
    block under ``schema_version: 1``, it must not invent a second complaint.
    """
    declared = _declared()
    chains, issues = load_chains(
        TargetConfig(schema_version=1, chains=declared), workflows={}
    )
    assert issues == []
    assert chains is not None and list(chains) == [CHAIN]


def test_the_workflows_seam_is_accepted_and_deliberately_unused() -> None:
    """Requirement 1: ``workflows`` exists for C3.2's ``inspect.signature`` and is inert here.

    Dropping the parameter would move C3.2's callers; *using* it here would start C3.2.
    Passing an arbitrary mapping therefore cannot change a load's outcome.
    """
    from aidw.chain_registry import load_chains as _load_chains

    parameters = inspect.signature(_load_chains).parameters
    assert list(parameters) == ["config", "workflows"]
    assert parameters["workflows"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["workflows"].default is inspect.Parameter.empty

    declared = _declared()
    without, without_issues = load_chains(
        TargetConfig(schema_version=2, chains=declared), workflows={}
    )
    with_seam, with_issues = load_chains(
        TargetConfig(schema_version=2, chains=declared),
        workflows={"implement": object(), "no-such-workflow": object()},
    )
    assert without_issues == with_issues == []
    assert without == with_seam


def test_a_non_string_chain_name_is_refused_once() -> None:
    """The mapping's own key type is part of the contract (``dict[str, …]``)."""
    _assert_one({1: {"steps": []}}, "chains", needle="chain name must be a string")


# --------------------------------------------------------------------------- #
# Requirement 2 — unknown keys at every level
# --------------------------------------------------------------------------- #


def test_unknown_keys_are_refused_at_every_level() -> None:
    """Requirement 2: chain, input, step, precondition and script mapping, one issue each."""
    for name, mutation, source in PATH_CASES:
        chains = _declared()
        mutation(chains)
        issue = _assert_one(chains, source)
        if "unknown-key" in name or name == "script-unknown-key":
            assert "unknown key" in issue.message, (name, str(issue))


def test_the_chain_key_set_is_inputs_and_steps() -> None:
    """Requirement 2: no other chain-level key exists, so nothing else can be carried."""
    assert set(CHAIN_KEYS) == {"inputs", "steps"}
    chains = _declared()
    _chain(chains)["inputs_extra"] = {}
    _assert_one(chains, f"chains.{CHAIN}", needle="unknown key")


# --------------------------------------------------------------------------- #
# Requirement 3 — step types, ids, workflow names, per-type allowlists
# --------------------------------------------------------------------------- #


def test_a_step_must_declare_exactly_one_step_type() -> None:
    """Requirement 3: none is one issue; a second type is one issue on its own field."""
    assert list(STEP_TYPES) == ["workflow", "gate", "script"]

    none = _declared()
    _drop(_step_path(0, "workflow"))(none)
    issue = _assert_one(none, f"chains.{CHAIN}.steps[0]", needle="declares none of")
    assert "exactly one is required" in issue.message

    # Two minimal steps, so only the discriminator rule can report: the first declarator
    # is the step's type and the later one is refused on its own field.
    workflow_then_gate = _declared()
    _chain(workflow_then_gate)["steps"].append(
        {"id": "pub", "workflow": "approve", "gate": "manual"}
    )
    issue = _assert_one(
        workflow_then_gate, f"chains.{CHAIN}.steps[3].gate", needle="more than one step type"
    )
    assert "`gate` belongs to another step type than `workflow`" in issue.message

    gate_then_script = _declared()
    _chain(gate_then_script)["steps"].append(
        {"id": "pub", "gate": "manual", "script": {"run": ["scripts/x.sh"]}}
    )
    issue = _assert_one(
        gate_then_script, f"chains.{CHAIN}.steps[3].script", needle="more than one step type"
    )
    assert "`script` belongs to another step type than `gate`" in issue.message


def test_step_ids_are_required_and_unique_within_their_chain() -> None:
    """Requirement 3: an ``id`` present, non-empty, and unique within its chain."""
    for index in (0, 1, 2):
        missing = _declared()
        _drop(_step_path(index, "id"))(missing)
        issue = _assert_one(missing, f"chains.{CHAIN}.steps[{index}].id")
        assert "non-empty string" in issue.message

    duplicate = _declared()
    _set(_step_path(2, "id"), "check")(duplicate)
    issue = _assert_one(duplicate, f"chains.{CHAIN}.steps[2].id")
    assert "declared more than once" in issue.message
    assert "first at steps[1]" in issue.message


def test_a_workflow_names_a_stage_registry_key_not_the_command_spelling() -> None:
    """Requirement 3: ``approve`` resolves; ``approve-followups`` is the command, not a key."""
    assert "approve" in DEFAULTS and "approve-followups" not in DEFAULTS

    correct = _declared()
    _set(_step_path(0, "workflow"), "approve")(correct)
    assert _load(correct)[1] == []

    command = _declared()
    _set(_step_path(0, "workflow"), "approve-followups")(command)
    issue = _assert_one(command, f"chains.{CHAIN}.steps[0].workflow")
    assert "the registry key is `approve`" in issue.message

    for name in ("assess", "implement-task", 3):
        broken = _declared()
        _set(_step_path(0, "workflow"), name)(broken)
        issue = _assert_one(broken, f"chains.{CHAIN}.steps[0].workflow")
        assert "must name a registered workflow" in issue.message


def _as_workflow_step(chains: dict[str, Any]) -> None:
    _update(_step_path(1), workflow="implement")(chains)
    _drop(_step_path(1, "gate"))(chains)


def _as_script_step(chains: dict[str, Any]) -> None:
    _update(
        _step_path(1),
        script={"run": ["scripts/x.sh"], "cwd": "control_worktree"},
    )(chains)
    _drop(_step_path(1, "gate"))(chains)


#: The per-type allowlists are exactly the contract's (§§3.1–3.3, §6).
CROSS_TYPE_CASES: tuple[tuple[str, Any, tuple[str, ...], str], ...] = (
    # (id, step factory, misplaced value, field reported)
    (
        "gate-step-args",
        lambda chains: None,
        {"args": {"pr": "pr_number"}},
        "args",
    ),
    (
        "gate-step-gates",
        lambda chains: None,
        {"gates": {"approve-followups": "approve"}},
        "gates",
    ),
    (
        "gate-step-script-cwd",
        lambda chains: None,
        {"cwd": "pr_worktree"},
        "cwd",
    ),
    (
        "script-step-gate",
        _as_script_step,
        {"gate": "merge-check"},
        "gate",
    ),
    (
        "script-step-args",
        _as_script_step,
        {"args": {"pr": "pr_number"}},
        "args",
    ),
    (
        "script-step-gates",
        _as_script_step,
        {"gates": {"approve-followups": "deny"}},
        "gates",
    ),
    (
        "workflow-step-gate",
        _as_workflow_step,
        {"gate": "merge-check"},
        "gate",
    ),
    (
        "workflow-step-env",
        _as_workflow_step,
        {"env": {"MERGE_MODE": "squash"}},
        "env",
    ),
    (
        "workflow-step-run",
        _as_workflow_step,
        {"run": ["scripts/x.sh"]},
        "run",
    ),
)


@pytest.mark.parametrize(
    ("make_step", "misplaced", "field"),
    [case[1:] for case in CROSS_TYPE_CASES],
    ids=[case[0] for case in CROSS_TYPE_CASES],
)
def test_a_key_belonging_to_another_step_type_is_refused_not_ignored(
    make_step: Callable[[dict[str, Any]], None],
    misplaced: Mapping[str, Any],
    field: str,
) -> None:
    """Requirement 3: dead config a lenient validator would drop is one issue on its path."""
    chains = _declared()
    make_step(chains)
    _step(chains, 1).update(dict(misplaced))

    issue = _assert_one(chains, f"chains.{CHAIN}.steps[1].{field}")
    # A key that is another step type's discriminator is reported as the second step
    # type; any other foreign key is reported as an unknown key. Both name the field.
    assert (
        "unknown key" in issue.message or "belongs to another step type" in issue.message
    ), issue.message


@pytest.mark.parametrize(
    ("step_type", "allowed"),
    list(STEP_KEYS.items()),
    ids=list(STEP_KEYS),
)
def test_the_per_type_step_allowlist_is_the_contracts(
    step_type: str, allowed: tuple[str, ...]
) -> None:
    """§§3.1–3.3, §6: the three allowlists are exactly these, with ``requires`` shared."""
    assert set(allowed) == {
        "workflow": {"id", "workflow", "args", "gates", "requires"},
        "gate": {"id", "gate", "requires"},
        "script": {"id", "script", "requires"},
    }[step_type]
    assert "requires" in allowed
    assert "id" in allowed


def test_a_gate_steps_name_is_the_chains_own_free_form_checkpoint() -> None:
    """§7.1, requirement 3: a gate step's name is not checked against the four gates."""
    chains = _declared()
    _set(_step_path(1, "gate"), "merge-check")(chains)
    assert _load(chains)[1] == []

    for name in ("ship-it", "approve-followups", "whatever the repo calls it"):
        renamed = _declared()
        _set(_step_path(1, "gate"), name)(renamed)
        assert _load(renamed)[1] == [], name

    # Only a name that no printer could render as a checkpoint name is a shape error.
    not_a_name = _declared()
    _set(_step_path(1, "gate"), 5)(not_a_name)
    issue = _assert_one(not_a_name, f"chains.{CHAIN}.steps[1].gate")
    assert "string checkpoint name" in issue.message


# --------------------------------------------------------------------------- #
# Requirement 4 — typed inputs
# --------------------------------------------------------------------------- #


def test_input_types_are_the_closed_four() -> None:
    """Requirement 4: ``string``/``int``/``bool``/``path`` and nothing else.

    The mutation adds an input no token references (``spare``), so the case isolates the
    type rule: dropping a *referenced* input would correctly also report each ``$input``
    naming it, which is a different rule's test.
    """
    assert list(INPUT_TYPES) == ["string", "int", "bool", "path"]
    for declared_type in INPUT_TYPES:
        chains = _declared()
        _set((CHAIN, "inputs", "spare"), {"type": declared_type})(chains)
        assert _load(chains)[1] == [], declared_type

    for bad in ("float", "number", "list", "String", None):
        chains = _declared()
        _set((CHAIN, "inputs", "spare"), {"type": bad})(chains)
        issue = _assert_one(chains, f"chains.{CHAIN}.inputs.spare")
        assert "must be one of" in issue.message

    missing = _declared()
    _set((CHAIN, "inputs", "spare"), {"default": "x"})(missing)
    _assert_one(missing, f"chains.{CHAIN}.inputs.spare", needle=".type` must be one of")


BAD_DEFAULTS: tuple[tuple[str, Any], ...] = (
    ("string", 5),
    ("string", False),
    ("int", "3"),
    ("int", True),
    ("bool", 1),
    ("bool", "true"),
    ("path", 5),
)


@pytest.mark.parametrize(("declared_type", "default"), BAD_DEFAULTS)
def test_an_input_default_is_type_checked_against_its_declared_type(
    declared_type: str, default: Any
) -> None:
    """Requirement 4: no implicit coercion, and ``bool`` is never an ``int`` default."""
    chains = _declared()
    _set((CHAIN, "inputs", "spare"), {"type": declared_type, "default": default})(
        chains
    )

    issue = _assert_one(chains, f"chains.{CHAIN}.inputs.spare")
    assert f"must be a `{declared_type}`" in issue.message


def test_an_input_without_a_default_is_required() -> None:
    """Requirement 4: absence of ``default`` is the required flag, never a ``None`` value."""
    chains, issues = _load(_declared())
    assert issues == [] and chains is not None
    assert chains[CHAIN].inputs["task"].required is True
    assert chains[CHAIN].inputs["task"].default is None
    assert chains[CHAIN].inputs["dry_run"].required is False


# --------------------------------------------------------------------------- #
# Requirement 5 — preconditions
# --------------------------------------------------------------------------- #


def test_requires_entries_are_token_plus_optional_on_unmet() -> None:
    """§6, Z40: one required ``token``, an optional ``fail``/``end``, nothing else."""
    assert list(REQUIRES_KEYS) == ["token", "on_unmet"]
    assert set(ON_UNMET) == {"fail", "end"}

    chains = _declared()
    _set(_step_path(1, "requires"), [{"token": "$input.task"}, {"token": "pr_number"}])(chains)
    assert _load(chains)[1] == []

    not_a_list = _declared()
    _set(_step_path(1, "requires"), {"token": "$input.task"})(not_a_list)
    issue = _assert_one(not_a_list, f"chains.{CHAIN}.steps[1].requires")
    assert "must be a list of mappings" in issue.message

    not_a_mapping = _declared()
    _set(_step_path(1, "requires"), ["$input.task"])(not_a_mapping)
    issue = _assert_one(not_a_mapping, f"chains.{CHAIN}.steps[1].requires[0]")
    assert "must be a mapping" in issue.message

    no_token = _declared()
    _set(_step_path(1, "requires"), [{"on_unmet": "end"}])(no_token)
    issue = _assert_one(no_token, f"chains.{CHAIN}.steps[1].requires[0]")
    assert "declares no `token`" in issue.message

    bad_outcome = _declared()
    _set(_step_path(1, "requires"), [{"token": "pr_number", "on_unmet": "stop"}])(bad_outcome)
    issue = _assert_one(bad_outcome, f"chains.{CHAIN}.steps[1].requires[0]")
    assert "`fail`, `end`" in issue.message

    extra_key = _declared()
    _set(_step_path(1, "requires"), [{"token": "pr_number", "then": "x"}])(extra_key)
    issue = _assert_one(extra_key, f"chains.{CHAIN}.steps[1].requires[0]")
    assert "unknown key" in issue.message


# --------------------------------------------------------------------------- #
# Requirement 6 — the script step
# --------------------------------------------------------------------------- #


def test_script_cwd_is_one_of_three_and_only_a_script_declares_it() -> None:
    """§3/§3.3: three worktrees, declared inside the ``script`` mapping."""
    assert list(SCRIPT_CWDS) == ["control_worktree", "task_worktree", "pr_worktree"]
    for cwd in SCRIPT_CWDS:
        chains = _declared()
        _set(_step_path(2, "script", "cwd"), cwd)(chains)
        assert _load(chains)[1] == [], cwd

    absent = _declared()
    _drop(_step_path(2, "script", "cwd"))(absent)
    assert _load(absent)[1] == []

    for bad in ("task_worktrees", "", 3):
        chains = _declared()
        _set(_step_path(2, "script", "cwd"), bad)(chains)
        issue = _assert_one(chains, f"chains.{CHAIN}.steps[2].cwd")
        assert "must be one of" in issue.message


def test_script_run_is_a_non_empty_list_of_strings() -> None:
    """§3.3: an argv list, never a shell string."""
    for bad in (None, [], "scripts/merge-pr.sh", ["ok", 3], {"cmd": "x"}):
        chains = _declared()
        if bad is None:
            _drop(_step_path(2, "script", "run"))(chains)
        else:
            _set(_step_path(2, "script", "run"), bad)(chains)
        issue = _assert_one(chains, f"chains.{CHAIN}.steps[2].run")
        assert "non-empty list of strings" in issue.message


def test_script_env_is_an_allowlisted_map_of_literal_strings() -> None:
    """§3.3, Z40: strings only, no reserved ``AIDW_*`` name, and never a token value."""
    assert list(SCRIPT_ENV_RESERVED) == [
        "AIDW_REPO_ROOT",
        "AIDW_STATE_DIR",
        "AIDW_SCRIPTS_DIR",
        "AIDW_RUN_ID",
    ]

    not_a_mapping = _declared()
    _set(_step_path(2, "script", "env"), ["MERGE_MODE=squash"])(not_a_mapping)
    assert "must be a mapping" in _assert_one(
        not_a_mapping, f"chains.{CHAIN}.steps[2].env"
    ).message

    non_string_value = _declared()
    _set(_step_path(2, "script", "env"), {"MERGE_MODE": 3})(non_string_value)
    issue = _assert_one(non_string_value, f"chains.{CHAIN}.steps[2].env")
    assert "must be a literal string" in issue.message

    token_value = _declared()
    _set(_step_path(2, "script", "env"), {"MERGE_MODE": "<merge.output.mode>"})(
        token_value
    )
    issue = _assert_one(token_value, f"chains.{CHAIN}.steps[2].env")
    assert "never a token" in issue.message

    builtin_value = _declared()
    _set(_step_path(2, "script", "env"), {"MERGE_MODE": "task_worktree"})(builtin_value)
    assert "never a token" in _assert_one(
        builtin_value, f"chains.{CHAIN}.steps[2].env"
    ).message

    reserved = _declared()
    _set(_step_path(2, "script", "env"), {"AIDW_RUN_ID": "mine"})(reserved)
    issue = _assert_one(reserved, f"chains.{CHAIN}.steps[2].env")
    assert "reserved environment name" in issue.message

    non_string_name = _declared()
    _set(_step_path(2, "script", "env"), {3: "squash"})(non_string_name)
    issue = _assert_one(non_string_name, f"chains.{CHAIN}.steps[2].env")
    assert "non-string environment name" in issue.message


def test_script_artifacts_are_a_known_key_carried_verbatim() -> None:
    """Requirement 6 boundary: ``artifacts`` is accepted and never validated (C5.2's)."""
    assert "artifacts" in SCRIPT_KEYS

    for artifacts in ({"log": "merge.log"}, {"log": "merge.log", "id": "pr.txt"}):
        chains = _declared()
        _set(_step_path(2, "script", "artifacts"), artifacts)(chains)
        loaded, issues = _load(chains)
        assert issues == []
        assert loaded is not None
        assert loaded[CHAIN].steps[2].script["artifacts"] == artifacts

    # Deliberately shape-blind: the shape is C5.2's, so an odd value is not C3.1's refusal.
    odd = _declared()
    _set(_step_path(2, "script", "artifacts"), "not-a-mapping")(odd)
    assert _load(odd)[1] == []


def test_the_documented_merge_readiness_example_loads() -> None:
    """The contract's worked shape (``docs/merge-readiness.md`` §10) is expressible.

    Hand-copied from the document, with the two *planned* pieces replaced by their
    today-spellings: ``workflow: assess`` has no entry point yet, and §5.3 refuses a
    ``workflow`` step's output key, so the precondition is a built-in. Everything the
    example exercises in C3.1 — a free-form ``gate: merge-check`` name, a ``script`` step's
    ``run``/``cwd``/``env`` mapping, and a built-in token inside ``args`` — must load.
    """
    chains = {
        "task-queue": {
            "steps": [
                {
                    "id": "implement",
                    "workflow": "implement",
                    "gates": {"approve-implementation-pr": "approve"},
                },
                {
                    "id": "review",
                    "workflow": "review",
                    "args": {"pr": "pr_number"},
                },
                {
                    "id": "merge-check",
                    "gate": "merge-check",
                    "requires": [{"token": "pr_worktree", "on_unmet": "fail"}],
                },
                {
                    "id": "merge",
                    "script": {
                        "run": ["scripts/merge-pr.sh"],
                        "cwd": "pr_worktree",
                        "env": {"MERGE_MODE": "squash"},
                    },
                },
            ]
        }
    }
    loaded, issues = _load(chains)
    assert issues == []
    assert loaded is not None
    assert [step.id for step in loaded["task-queue"].steps] == [
        "implement",
        "review",
        "merge-check",
        "merge",
    ]


# --------------------------------------------------------------------------- #
# Requirement 7 — the per-step gate policy's closed name set
# --------------------------------------------------------------------------- #


def test_gates_names_only_the_four_workflow_gates() -> None:
    """§7.2: any other name is refused; the values and the protected gate are C5.3's."""
    assert list(GATE_NAMES) == [
        "approve-task-prompt",
        "approve-implementation-pr",
        "approve-fix-pr",
        "approve-followups",
    ]

    every = _declared()
    _set(_step_path(0, "gates"), {name: "ask" for name in GATE_NAMES})(every)
    assert _load(every)[1] == []

    unknown = _declared()
    _set(_step_path(0, "gates"), {"merge-check": "approve"})(unknown)
    issue = _assert_one(unknown, f"chains.{CHAIN}.steps[0].gates")
    assert "unknown gate `merge-check`" in issue.message

    not_a_mapping = _declared()
    _set(_step_path(0, "gates"), ["approve-followups"])(not_a_mapping)
    issue = _assert_one(not_a_mapping, f"chains.{CHAIN}.steps[0].gates")
    assert "must be a mapping" in issue.message


def test_the_four_gate_names_are_pinned_against_the_workflows_own_constants() -> None:
    """Z40: the second copy of the four names must equal the workflows' constants.

    ``chain_registry`` may not import a workflow module (the workflows import the config
    and runner layer, so that direction cycles), so the names are hardcoded there. This
    test — which *may* import the workflows — is what keeps the copy honest.
    """
    from_workflows = {
        prompt_workflow.GATE,
        implement_workflow.GATE,
        fix_workflow.GATE_FIX_PR,
        approve_workflow.GATE,
    }

    assert from_workflows == {
        "approve-task-prompt",
        "approve-implementation-pr",
        "approve-fix-pr",
        "approve-followups",
    }
    assert set(GATE_NAMES) == from_workflows
    assert len(GATE_NAMES) == 4


# --------------------------------------------------------------------------- #
# Requirement 8 — token shape is a load-time rule
# --------------------------------------------------------------------------- #

#: Values that are not one whole §5.1 token. Every one of them is refused in a token
#: *position* (a ``requires`` entry), where the value can only be a token.
MALFORMED_TOKENS: tuple[str, ...] = (
    "$input.n + 1",
    "${step}.output.key",
    "<step>.output.key|default('x')",
    "$(date)",
    "env.HOME",
    "*",
    "docs/$input.task/output.md",
    "<upload.output.dir>/x",
    "$input.",
    "$input.task ",
    "input.task",
    "some_other_name",
    "task_worktree.output",
    ".output.key",
)


@pytest.mark.parametrize("value", MALFORMED_TOKENS)
def test_a_requires_token_must_be_one_whole_well_formed_token(value: str) -> None:
    """§5.1/§5.2: three forms only, atomic, and never an expression."""
    chains = _declared()
    _set(_step_path(1, "requires"), [{"token": value}])(chains)

    issue = _assert_one(chains, f"chains.{CHAIN}.steps[1].requires[0]")
    assert value in issue.message
    assert "is not a token" in issue.message


#: The subset that also *looks like* a token attempt in an ``args`` value: it carries a
#: token marker (``$`` or ``.output.``). A bare word without one is a legal literal there
#: (§4.2) and is pinned by ``test_an_args_literal_is_not_treated_as_a_token``.
MALFORMED_ARG_TOKENS: tuple[str, ...] = tuple(
    value for value in MALFORMED_TOKENS if "$" in value or ".output." in value
)


@pytest.mark.parametrize("value", MALFORMED_ARG_TOKENS)
def test_an_args_value_that_tries_to_be_a_token_is_refused(value: str) -> None:
    """§5.2: a token inside a larger literal (or an expression) is never a token."""
    chains = _declared()
    _update(_step_path(0, "args"), phase=value)(chains)

    issue = _assert_one(chains, f"chains.{CHAIN}.steps[0].args")
    assert value in issue.message


def test_an_args_literal_is_not_treated_as_a_token() -> None:
    """§4.2: a workflow argument may be a plain literal; only token attempts are inspected."""
    chains = _declared()
    _update(
        _step_path(0, "args"),
        base_branch="main",
        max_revisions=3,
        force=False,
        label="7 - Configurable chains",
    )(chains)

    assert _load(chains)[1] == []


def test_a_token_must_be_a_string() -> None:
    """§5.1: every token is a typed reference written as a string."""
    chains = _declared()
    _set(_step_path(1, "requires"), [{"token": 3}])(chains)
    issue = _assert_one(chains, f"chains.{CHAIN}.steps[1].requires[0]")
    assert "must be a token string" in issue.message


def test_an_input_token_must_name_a_declared_input() -> None:
    """§5.2: ``$input`` naming an undeclared input is refused at load."""
    for field, setter in (
        ("requires", _set(_step_path(1, "requires"), [{"token": "$input.unknown"}])),
        ("args", _update(_step_path(0, "args"), phase="$input.unknown")),
    ):
        chains = _declared()
        setter(chains)
        issue = _only(_load(chains)[1])
        expected = (
            f"chains.{CHAIN}.steps[1].requires[0]"
            if field == "requires"
            else f"chains.{CHAIN}.steps[0].args"
        )
        assert issue.source == expected
        assert "does not declare" in issue.message


def test_a_token_may_name_only_earlier_steps() -> None:
    """§5.2: a forward or self step reference keeps the chain acyclic."""
    forward = _declared()
    _set(_step_path(2, "requires"), [{"token": "implement.output.log"}])(forward)
    # `implement` is earlier but a `workflow` step: refused on the §5.3 rule, not ordering.
    issue = _assert_one(forward, f"chains.{CHAIN}.steps[2].requires[0]")
    assert "output keys are not defined yet" in issue.message

    forward_script = _declared()
    _set(
        _step_path(1, "requires"), [{"token": "merge.output.log"}]
    )(forward_script)
    issue = _assert_one(forward_script, f"chains.{CHAIN}.steps[1].requires[0]")
    assert "not declared before this step" in issue.message

    self_reference = _declared()
    _set(
        _step_path(2, "requires"), [{"token": "merge.output.log"}]
    )(self_reference)
    issue = _assert_one(self_reference, f"chains.{CHAIN}.steps[2].requires[0]")
    assert "not declared before this step" in issue.message

    unknown = _declared()
    _set(_step_path(1, "requires"), [{"token": "nowhere.output.log"}])(unknown)
    issue = _assert_one(unknown, f"chains.{CHAIN}.steps[1].requires[0]")
    assert "names unknown step `nowhere`" in issue.message

    # The legal case: an earlier `script` step's declared artifact.
    earlier = _declared()
    _chain(earlier)["steps"].append(
        {
            "id": "publish",
            "script": {"run": ["scripts/publish.sh"]},
            "requires": [{"token": "merge.output.log"}],
        }
    )
    loaded, earlier_issues = _load(earlier)
    assert earlier_issues == []
    assert loaded is not None and loaded[CHAIN].steps[-1].id == "publish"


def test_an_args_token_may_name_an_earlier_scripts_output() -> None:
    """§5.3: a ``script`` step's artifacts are the one fixed output family."""
    chains = _declared()
    _chain(chains)["steps"].append(
        {
            "id": "publish",
            "workflow": "approve",
            "args": {"pr": "merge.output.log"},
        }
    )
    assert _load(chains)[1] == []


def test_a_workflow_steps_output_key_is_refused_until_the_engine_defines_them() -> None:
    """§5.3: a ``workflow`` step's output keys are not guessed."""
    chains = _declared()
    _chain(chains)["steps"].append(
        {
            "id": "publish",
            "workflow": "approve",
            "args": {"pr": "implement.output.pr"},
        }
    )
    issue = _assert_one(chains, f"chains.{CHAIN}.steps[3].args")
    assert "`workflow` step `implement`" in issue.message
    assert "not defined yet" in issue.message


def test_a_gate_step_declares_no_output_keys() -> None:
    """§5.3: only a ``script`` step declares outputs."""
    chains = _declared()
    _set(_step_path(2, "requires"), [{"token": "check.output.approved"}])(chains)
    issue = _assert_one(chains, f"chains.{CHAIN}.steps[2].requires[0]")
    assert "`gate` step `check`" in issue.message
    assert "only a `script` step declares output keys" in issue.message


def test_the_builtin_token_set_is_closed() -> None:
    """§5.4: exactly these five bare names; any other bare name is refused."""
    assert list(BUILTIN_TOKENS) == [
        "task_worktree",
        "pr_worktree",
        "pr_number",
        "task_prompt",
        "review_followups",
    ]
    for token in BUILTIN_TOKENS:
        chains = _declared()
        _set(_step_path(1, "requires"), [{"token": token}])(chains)
        assert _load(chains)[1] == [], token

    chains = _declared()
    _set(_step_path(1, "requires"), [{"token": "merge_ready"}])(chains)
    issue = _assert_one(chains, f"chains.{CHAIN}.steps[1].requires[0]")
    assert "is not a token" in issue.message
    for builtin in BUILTIN_TOKENS:
        assert builtin in issue.message


# --------------------------------------------------------------------------- #
# Requirement 9 and the "one issue, never shortened" discipline
# --------------------------------------------------------------------------- #


def test_every_rule_reports_its_exact_dotted_path() -> None:
    """Requirement 9: the four ``Issue.source`` shapes, one break per rule, in a table."""
    sources: set[str] = set()
    for name, mutation, source in PATH_CASES:
        chains = _declared()
        mutation(chains)
        issue = _assert_one(chains, source)
        assert not issue.message.startswith("chains."), name  # the path lives in `source`
        sources.add(source)

    # The four path shapes the contract fixes all appear in the table.
    assert f"chains.{CHAIN}" in sources
    assert any(source.startswith(f"chains.{CHAIN}.inputs.") for source in sources)
    assert any(source.startswith(f"chains.{CHAIN}.steps[") for source in sources)
    assert any(source.endswith(".requires[0]") for source in sources)


def test_one_violation_is_one_issue_and_a_chain_is_never_shortened() -> None:
    """Requirement 1/9: two bad steps are two issues and no partial chain is returned."""
    two = _declared()
    _update(_step_path(1), args={"pr": "pr_number"})(two)
    _update(_step_path(2, "script"), shell=True)(two)

    loaded, issues = _load(two)
    assert loaded is None
    assert [issue.source for issue in issues] == [
        f"chains.{CHAIN}.steps[1].args",
        f"chains.{CHAIN}.steps[2].script",
    ]

    # A bad seed value and a bad token in different chains are also two issues.
    cross = _declared()
    cross["other"] = {"steps": [{"id": "x", "gate": "check", "requires": [{"token": "*"}]}]}
    _set((CHAIN, "inputs", "revisions", "default"), "three")(cross)
    loaded, issues = _load(cross)
    assert loaded is None
    assert sorted(issue.source for issue in issues) == [
        f"chains.{CHAIN}.inputs.revisions",
        "chains.other.steps[0].requires[0]",
    ]


def test_every_hand_mutated_break_is_non_vacuous() -> None:
    """The guard the whole table rests on: the valid declaration has *no* issue.

    Each case starts from :data:`VALID_CHAINS`, proves it loads with zero issues, then
    breaks exactly one rule and gets exactly one issue. A validator that ignored its input
    would fail the first half rather than pass this test vacuously.
    """
    baseline, baseline_issues = _load(_declared())
    assert baseline_issues == []
    assert baseline is not None and len(baseline[CHAIN].steps) == 3

    for name, mutation, source in PATH_CASES:
        chains = _declared()
        mutation(chains)
        assert chains != VALID_CHAINS, name
        issue = _assert_one(chains, source)
        assert issue.message, name


def test_the_reserved_exception_types_exist_and_none_is_raised() -> None:
    """Requirement 1: the hierarchy mirrors ``stage_registry`` and is reserved in C3.1."""
    assert issubclass(ChainError, ValueError)
    assert issubclass(UnknownChainError, ChainError)
    assert issubclass(ChainFieldError, ChainError)
    assert UnknownChainError is not ChainFieldError

    # No load-time violation raises: every rule above returned its `Issue` instead.
    for _, mutation, _ in PATH_CASES:
        chains = _declared()
        mutation(chains)
        loaded, issues = _load(chains)  # must not raise ChainError
        assert loaded is None and issues


# --------------------------------------------------------------------------- #
# Purity
# --------------------------------------------------------------------------- #


MODULE_PATH = toolkit_root() / "aidw" / "chain_registry.py"


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    return imported


def test_the_module_imports_only_config_and_stage_registry() -> None:
    """Done-when: no workflow module, no target-config module, no I/O module."""
    assert _imported_modules(MODULE_PATH) == {
        "__future__",
        "dataclasses",
        "types",
        "typing",
        "aidw.config",
        "aidw.stage_registry",
    }
    source = MODULE_PATH.read_text(encoding="utf-8")
    # The import set above is the proof (read from the AST, so a *docstring* naming
    # `aidw.target_config.load_and_resolve` is not mistaken for an import); these are the
    # spellings an accidental import would take.
    for forbidden in (
        "import aidw.workflows",
        "from aidw.workflows",
        "import aidw.target_config",
        "from aidw.target_config",
        "import os",
        "from pathlib",
        "importlib",
    ):
        assert forbidden not in source, forbidden


def test_load_chains_is_pure_and_does_not_mutate_the_declared_block() -> None:
    """Requirement 1: pure — no input mutation, no shared containers, deterministic."""
    chains = _declared()
    before = yaml.safe_dump(chains, sort_keys=False)

    loaded, issues = _load(chains)

    assert issues == []
    assert yaml.safe_dump(chains, sort_keys=False) == before
    assert chains == VALID_CHAINS
    assert loaded is not None
    # Fresh containers: the model never aliases a declared dict, so a consumer mutating
    # one cannot corrupt the config the rest of the run reads.
    assert loaded[CHAIN].steps[0].args is not chains[CHAIN]["steps"][0]["args"]
    assert loaded[CHAIN].steps[2].script is not chains[CHAIN]["steps"][2]["script"]
    assert loaded[CHAIN].inputs is not chains[CHAIN]["inputs"]

    again, again_issues = _load(chains)
    assert again_issues == []
    assert again == loaded


# --------------------------------------------------------------------------- #
# Seeded property run
# --------------------------------------------------------------------------- #

#: Pinned ``seed`` + ``numRuns`` (no ``hypothesis`` in this repo: pytest only). The sample
#: *is* the seed, so a failure reproduces exactly and there is no shrinking to hide behind.
CHAIN_PROPERTY_SEED = 20261213
CHAIN_PROPERTY_RUNS = 48

_INPUT_DEFAULTS: dict[str, list[Any]] = {
    "string": ["main", "07-C3.1"],
    "int": [1, 3],
    "bool": [True, False],
    "path": ["docs/specs/07.md", "aidw"],
}

#: Single-rule mutations of a generated *valid* chain: (mutate, expected source suffix).
def _property_mutations(
    chain_name: str, chains: dict[str, Any]
) -> list[tuple[Callable[[dict[str, Any]], None], str]]:
    """Single-rule mutations that apply to *any* generated valid chain."""
    first = chains[chain_name]["steps"][0]
    mutations: list[tuple[Callable[[dict[str, Any]], None], str]] = [
        (lambda c: c[chain_name].update(extra=1), f"chains.{chain_name}"),
    ]
    if "workflow" in first:
        # A second discriminator, declared after `workflow:` — refused on its own field.
        mutations.append(
            (
                lambda c: c[chain_name]["steps"][0].update(gate="manual"),
                f"chains.{chain_name}.steps[0].gate",
            )
        )
        # A malformed token in an args value.
        mutations.append(
            (
                lambda c: c[chain_name]["steps"][0]
                .setdefault("args", {})
                .update(phase="$input.n + 1"),
                f"chains.{chain_name}.steps[0].args",
            )
        )
    else:
        # `args:` on a non-workflow step is dead config, refused on its own field.
        mutations.append(
            (
                lambda c: c[chain_name]["steps"][0].update(args={}),
                f"chains.{chain_name}.steps[0].args",
            )
        )
    return mutations


def _random_input(rng: random.Random) -> dict[str, Any]:
    declared_type = rng.choice(INPUT_TYPES)
    entry: dict[str, Any] = {"type": declared_type}
    if rng.random() < 0.5:
        entry["default"] = rng.choice(_INPUT_DEFAULTS[declared_type])
    return entry


def _random_chain(rng: random.Random) -> dict[str, Any]:
    """A random **valid** chain block (its tokens are all built-ins or declared inputs)."""
    inputs = {
        f"in_{index}": _random_input(rng) for index in range(rng.randint(1, 4))
    }
    token_inputs = [f"$input.{name}" for name in inputs]
    available = token_inputs + list(BUILTIN_TOKENS)

    steps: list[dict[str, Any]] = []
    for index in range(rng.randint(1, 4)):
        step_type = rng.choice(STEP_TYPES)
        step: dict[str, Any] = {"id": f"s{index}"}
        if rng.random() < 0.6:
            step["requires"] = [
                {"token": rng.choice(available)}
                | ({"on_unmet": rng.choice(ON_UNMET)} if rng.random() < 0.5 else {})
            ]
        if step_type == "workflow":
            step["workflow"] = rng.choice(sorted(DEFAULTS))
            if rng.random() < 0.6:
                step["args"] = {
                    "phase": rng.choice(available),
                    "iterations": rng.randint(1, 5),
                }
            if rng.random() < 0.5:
                step["gates"] = {rng.choice(GATE_NAMES): rng.choice(["approve", "ask"])}
        elif step_type == "gate":
            step["gate"] = rng.choice(["merge-check", "human-approval"])
        else:
            step["script"] = {
                "run": [f"scripts/{index}.sh"],
                "cwd": rng.choice(SCRIPT_CWDS),
                "env": {"MODE": rng.choice(["squash", "merge", "main"])},
            }
            if rng.random() < 0.5:
                step["script"]["artifacts"] = {"log": f"{index}.log"}
        steps.append(step)
    return {rng.choice(["deliver", "queue", "nightly"]): {"inputs": inputs, "steps": steps}}


def test_load_chains_property() -> None:
    """Seeded property run (``seed``/``numRuns`` pinned above) over generated declarations.

    Invariants for every sample: a generated *valid* block loads with zero issues, keeps
    its chain name and step count, and reports ``required`` exactly where no ``default``
    was generated; one single-rule mutation of it yields exactly one issue on the expected
    dotted path (the non-vacuity direction); the declared block is unmutated; and a second
    load agrees with the first.
    """
    rng = random.Random(CHAIN_PROPERTY_SEED)

    for index in range(CHAIN_PROPERTY_RUNS):
        chains = _random_chain(rng)
        chain_name = next(iter(chains))
        before = yaml.safe_dump(chains, sort_keys=False)

        loaded, issues = _load(chains)
        assert issues == [], (index, [str(issue) for issue in issues])
        assert loaded is not None
        assert list(loaded) == [chain_name]
        assert len(loaded[chain_name].steps) == len(chains[chain_name]["steps"])
        for name, declared in chains[chain_name]["inputs"].items():
            assert loaded[chain_name].inputs[name].required is (
                "default" not in declared
            ), (index, name)

        # One break, exactly one issue, on the expected path.
        mutations = _property_mutations(chain_name, chains)
        mutate, expected_source = mutations[index % len(mutations)]
        broken = copy.deepcopy(chains)
        mutate(broken)
        broken_loaded, broken_issues = _load(broken)
        assert broken_loaded is None
        issue = _only(broken_issues)
        assert issue.source == expected_source, (index, str(issue))
        assert issue.level == ERROR

        assert yaml.safe_dump(chains, sort_keys=False) == before
        again, again_issues = _load(chains)
        assert again_issues == []
        assert again == loaded
