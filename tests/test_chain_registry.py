"""Contract tests for the chain vocabulary and its fail-closed validator (07-C3.1/C3.2).

These tests are the executable specification of :mod:`aidw.chain_registry`, one test per
rule the task prompt's requirements 2–9 state, against ``docs/specs/chain-contract.md``
§§3–7.2 and docs/specs/08-decisions.md §17 Z38/Z40/Z41:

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
- ``gates`` names only the four workflow gates and values them with the three policies,
  with an ``approve`` on a protected gate refused unless the repo-wide
  ``allow_unattended_gates: true`` lever licenses it (§7.3, 07-C5.3), while a ``gate``
  **step**'s name is the chain's own free-form checkpoint;
- every token is one whole §5.1 form, atomic, earlier-steps-only, never an expression,
  ``$input``-declaring, and never a ``workflow`` step's undefined output key;
- every violation is **one** ``Issue(ERROR, …)`` on the value's dotted path, the chain
  set is ``None`` when anything is wrong, and the validator is pure.

C3.2's rule (§4.2, docs/specs/08-decisions.md §17 Z42) is pinned by the ``§4.2`` section below: every ``args:``
key must be a keyword parameter of that workflow's real ``run()` minus ``ENGINE_SUPPLIED``;
the accepted sets are **hand-calculated literals** (:data:`ACCEPTED_BY_WORKFLOW`) so a
signature that grows a caller-supplied parameter fails loudly instead of being exposed to
config; and a ``DEFAULTS`` workflow missing from the injected ``workflows`` mapping raises
``ChainFieldError`` rather than producing an ``Issue``.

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
from types import SimpleNamespace
from typing import Any, Callable, Mapping

import pytest
import yaml

from aidw.chain_registry import (
    BOOL_INPUT_VALUES,
    BUILTIN_TOKENS,
    CHAIN_KEYS,
    ENGINE_SUPPLIED,
    GATE_NAMES,
    GATE_PARAMETERS,
    GATE_POLICIES,
    PROTECTED_GATE_NAMES,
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
    approved_protected_gates,
    _HasChains,
    _accepted_args,
    coerce_input,
    load_chains,
)
from aidw import chain_wiring
from aidw.config import ERROR, Issue
from aidw.paths import (
    REPO_ROOT_ENV_VAR,
    RUN_ID_ENV_VAR,
    SCRIPTS_DIR_ENV_VAR,
    STATE_DIR_ENV_VAR,
    toolkit_root,
)
from aidw.stage_registry import DEFAULTS
from aidw.target_config import TargetConfig
from aidw.workflows import approve as approve_workflow
from aidw.workflows import fix as fix_workflow
from aidw.workflows import implement as implement_workflow
from aidw.workflows import prompt as prompt_workflow
from aidw.workflows import review as review_workflow

#: The chain name every case below uses, so an expected dotted path reads as the declared
#: one (``chains.deliver.steps[1].args``).
CHAIN = "deliver"

#: The five workflow modules, keyed by the registry name a chain declares. The real mapping
#: the loader is injected with (``aidw/chain_registry.py`` may not import a workflow module —
#: the workflows import the config/runner layer, so that direction cycles). Importing them
#: *here* is the precedent the four-gate-names pin already set.
WORKFLOWS: dict[str, Any] = {
    "prompt": prompt_workflow,
    "implement": implement_workflow,
    "review": review_workflow,
    "fix": fix_workflow,
    "approve": approve_workflow,
}

#: One hand-calculated accepted set per workflow: its ``run()`` keyword parameters minus
#: :data:`ENGINE_SUPPLIED`. These are **literals, never derived live from
#: ``inspect.signature``** in the pin test below — both sides of such a comparison move
#: together when a workflow's signature grows, which would let §4.2's growth rule pass
#: silently. A workflow that adds a parameter therefore fails the pin test until its line
#: here is updated deliberately.
ACCEPTED_BY_WORKFLOW: dict[str, frozenset[str]] = {
    # prompt.run: phase, epic, task, repo, aidt, workspace, label, approve_all, skip_gates,
    # deny_gates, gate_default, require_approval, strict, dry_run, no_fetch,
    # allow_incomplete_prereqs, max_revisions, resume, from_stage, from_prompt, stream.
    "prompt": frozenset(
        {
            "allow_incomplete_prereqs",
            "epic",
            "from_prompt",
            "from_stage",
            "label",
            "max_revisions",
            "no_fetch",
            "phase",
            "require_approval",
            "resume",
            "strict",
            "task",
        }
    ),
    # implement.run: task_prompt_path, repo, aidt, workspace, pr, resume, from_stage,
    # parallel, approve_all, skip_gates, deny_gates, gate_default, strict, dry_run, stream.
    "implement": frozenset(
        {
            "from_stage",
            "parallel",
            "pr",
            "resume",
            "strict",
            "task_prompt_path",
        }
    ),
    # review.run: pr, repo, aidt, workspace, approve_all, strict, dry_run, force_model,
    # stream — no skip_gates/deny_gates/gate_default, which is the intersection case.
    "review": frozenset({"force_model", "pr", "strict"}),
    # fix.run: pr, repo, aidt, workspace, max_iterations, fix_batch, approve_all, skip_gates,
    # deny_gates, gate_default, strict, dry_run, force_model, stream.
    "fix": frozenset(
        {"fix_batch", "force_model", "max_iterations", "pr", "strict"}
    ),
    # approve.run: pr, repo, aidt, workspace, approve_all, skip_gates, deny_gates,
    # gate_default, strict, dry_run, stream.
    "approve": frozenset({"pr", "strict"}),
}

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
                # Every key here is one `implement.run()` accepts (C3.2, §4.2): a declared
                # `$input` token, a built-in token, and two literals. `repo`/`dry_run`
                # would be engine-supplied keys and are refused.
                "args": {
                    "task_prompt_path": "$input.task",
                    "pr": "pr_number",
                    "resume": False,
                    "strict": False,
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


#: The config the shared fixture is loaded with. ``VALID_CHAINS``' first step approves
#: ``approve-implementation-pr`` — one of the three **protected** gates — so 07-C5.3's
#: load-time rule (§7.3) refuses that block unless the repo-wide lever is declared. The
#: fixture is re-baselined here rather than narrowed: a decorated example that a real config
#: can only load with the lever is exactly what this suite should keep exercising, and the
#: unlicensed refusal has its own hand-calculated cases below (:func:`_unlicensed`).
VALID_SCHEMA_VERSION = 2
VALID_LICENSED = True


def _load(
    chains: Any, workflows: Mapping[str, Any] | None = None
) -> tuple[dict[str, ChainDefinition] | None, list[Issue]]:
    """Load with the real five-module mapping and the lever declared (C3.2, C5.3)."""
    return load_chains(
        TargetConfig(
            schema_version=VALID_SCHEMA_VERSION,
            chains=chains,
            allow_unattended_gates=VALID_LICENSED,
        ),
        workflows=WORKFLOWS if workflows is None else workflows,
    )


def _unlicensed(
    chains: Any, workflows: Mapping[str, Any] | None = None
) -> tuple[dict[str, ChainDefinition] | None, list[Issue]]:
    """The same load with **no** ``allow_unattended_gates`` at all (declared-only, Z48)."""
    return load_chains(
        TargetConfig(schema_version=VALID_SCHEMA_VERSION, chains=chains),
        workflows=WORKFLOWS if workflows is None else workflows,
    )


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
        # An *accepted* key, so only the malformed-token rule can report (an unknown key
        # would be a second, different issue — §4.2's).
        "step-arg-token",
        _update(_step_path(0, "args"), task_prompt_path="docs/$input.task/x.md"),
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

    ``aidw/target_config.py:_check_schema_version_gated_keys`` already refused a v1 file
    that declares ``chains:`` (or, since 07-C3.4, ``allow_unattended_gates``), and it is
    the *only* refusal for either (Z38/Z47: one error per declared key, never doubled). ``load_chains`` therefore reads no version at all: handed the same valid
    block under ``schema_version: 1``, it must not invent a second complaint.
    """
    declared = _declared()
    chains, issues = load_chains(
        TargetConfig(schema_version=1, chains=declared, allow_unattended_gates=True),
        workflows=WORKFLOWS,
    )
    assert issues == []
    assert chains is not None and list(chains) == [CHAIN]


def test_the_workflows_seam_is_keyword_only_required_and_consumed() -> None:
    """Requirements 1/5: the seam C3.1 left inert is now the source of truth.

    It stays keyword-only and required (C3.2's callers were written against that shape), and
    consuming it means the mapping decides what loads: the real five modules load the valid
    fixture, while a mapping that omits a name the registry declares is a caller bug and
    raises rather than loading something it cannot run.
    """
    parameters = inspect.signature(load_chains).parameters
    assert list(parameters) == ["config", "workflows"]
    assert parameters["workflows"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["workflows"].default is inspect.Parameter.empty

    loaded, issues = _load(_declared())
    assert issues == [] and loaded is not None

    missing = {
        name: module for name, module in WORKFLOWS.items() if name != "implement"
    }
    with pytest.raises(ChainFieldError):
        load_chains(
            TargetConfig(
                schema_version=2,
                chains=_declared(),
                allow_unattended_gates=True,
            ),
            workflows=missing,
        )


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
        {
            "id": "pub",
            "gate": "manual",
            "script": {"run": ["scripts/x.sh"], "cwd": "control_worktree"},
        }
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
    # `approve.run()` accepts {pr, strict}, so the implement-shaped args are replaced
    # (C3.2, §4.2): only the workflow-name rule is under test here.
    _set(_step_path(0, "args"), {"pr": 7})(correct)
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


def test_script_cwd_is_required_and_one_of_three_and_only_a_script_declares_it() -> None:
    """§3/§3.3, docs/specs/08-decisions.md §17 Z58: ``cwd`` is required and drawn from the three worktrees."""
    assert list(SCRIPT_CWDS) == ["control_worktree", "task_worktree", "pr_worktree"]
    for cwd in SCRIPT_CWDS:
        chains = _declared()
        _set(_step_path(2, "script", "cwd"), cwd)(chains)
        assert _load(chains)[1] == [], cwd

    # Z58: an undeclared `cwd` is exit 2, never defaulted — the artifact base and the
    # recorded path's provenance are always the author's choice.
    absent = _declared()
    _drop(_step_path(2, "script", "cwd"))(absent)
    issue = _assert_one(absent, f"chains.{CHAIN}.steps[2].cwd")
    assert "required" in issue.message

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
    """§3.3, Z40/Z58: strings only, no reserved ``AIDW_*`` name, and never a token value."""
    # The four **names** are a literal tuple in this module (no `paths` import: the AST
    # import set is pinned, Z51 (b)/Z52). The four constants live in `aidw.paths`, so the
    # equality is pinned test-side and the two spellings cannot drift (docs/specs/08-decisions.md §17 Z58 (3)).
    assert list(SCRIPT_ENV_RESERVED) == [
        "AIDW_REPO_ROOT",
        "AIDW_STATE_DIR",
        "AIDW_SCRIPTS_DIR",
        "AIDW_RUN_ID",
    ]
    assert list(SCRIPT_ENV_RESERVED) == [
        REPO_ROOT_ENV_VAR,
        STATE_DIR_ENV_VAR,
        SCRIPTS_DIR_ENV_VAR,
        RUN_ID_ENV_VAR,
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


def test_script_artifacts_are_relative_non_empty_paths_and_are_carried() -> None:
    """07-C5.2/Z57 (b): artifacts are validated at load and preserved in the model."""
    assert "artifacts" in SCRIPT_KEYS

    artifacts = {"log": "nested/merge.log", "id": "pr.txt"}
    chains = _declared()
    _set(_step_path(2, "script", "artifacts"), artifacts)(chains)
    loaded, issues = _load(chains)
    assert issues == []
    assert loaded is not None
    assert loaded[CHAIN].steps[2].script["artifacts"] == artifacts

    # The Z57 (b) pattern's edges: `.hidden.log` and `./x` stay inside `cwd`, while an
    # absolute value and any `..` component do not.
    for good in (".hidden.log", "./merge.log", "a/b/merge.log"):
        accepted = _declared()
        _set(_step_path(2, "script", "artifacts"), {"log": good})(accepted)
        assert _load(accepted)[1] == [], good

    for bad in ("/tmp/merge.log", "../merge.log", "nested/../merge.log", "", "a/.."):
        invalid = _declared()
        _set(_step_path(2, "script", "artifacts"), {"log": bad})(invalid)
        issue = _assert_one(invalid, f"chains.{CHAIN}.steps[2].script.artifacts.log")
        assert "relative" in issue.message or "artifact" in issue.message

    odd = _declared()
    _set(_step_path(2, "script", "artifacts"), "not-a-mapping")(odd)
    issue = _assert_one(odd, f"chains.{CHAIN}.steps[2].script.artifacts")
    assert "mapping" in issue.message

    non_string_name = _declared()
    _set(_step_path(2, "script", "artifacts"), {3: "merge.log"})(non_string_name)
    issue = _assert_one(
        non_string_name, f"chains.{CHAIN}.steps[2].script.artifacts"
    )
    assert "non-string artifact name" in issue.message


def test_the_documented_merge_readiness_example_loads() -> None:
    """The contract's worked shape (``docs/specs/merge-readiness.md`` §10) is expressible.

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
    """§7.2: any other name is refused (07-C5.3 owns the values and the protected gate)."""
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


# --------------------------------------------------------------------------- #
# 07-C5.3 — the `gates:` values and the protected-gate rule at load
# (contract §7.2 per-step policy, §7.3 the protected-gate rule; docs/specs/08-decisions.md §17 Z34/Z48)
# --------------------------------------------------------------------------- #
#
# Two new refusal kinds, both one `Issue(ERROR, …)` per offending gate on the **bare**
# `chains.<chain>.steps[i].gates` seat — the seat `_parse_gates` already issues its name
# refusals on — with messages told apart by a fragment `docs/specs/chain-contract.md` §3.1's rows
# quote. `load_chains` is the one pre-engine validation point, so a refused chain never
# reaches `run_chain` and never writes a chain record (contract §10).

#: The three protected gates, hand-calculated (never derived in the test) so a change to
#: `PROTECTED_GATE_NAMES` has to be an explicit edit here too. Defined here because both the
#: C5.3 refusal cases below and the C3.4 predicate section at the end of this module use it.
PROTECTED = (
    "approve-task-prompt",
    "approve-implementation-pr",
    "approve-fix-pr",
)


@pytest.mark.parametrize("gate", GATE_NAMES)
def test_a_gates_value_outside_the_three_policies_is_refused(gate: str) -> None:
    """Req 1/§7.2: a value that is not exactly `approve`/`deny`/`ask` is one exit-2 issue.

    Every value in :data:`GATE_POLICIES` loads clean for every gate (`approve` is checked),
    and each rejected shape names the **step** and the **value** on the bare seat. The match
    is literal: `Approve` is not `approve` and a YAML `true` is not a policy.
    """
    assert list(GATE_POLICIES) == ["approve", "deny", "ask"]

    for value in ("Approve", "skip", "", True, False, None, 1, ["approve"], {}):
        chains = _declared()
        _set(_step_path(0, "gates"), {gate: value})(chains)
        issue = _assert_one(chains, f"chains.{CHAIN}.steps[0].gates")
        # The step and the value are both named, so an operator can find the declaration.
        assert "`implement`" in issue.message, (value, issue.message)
        assert repr(value) in issue.message, (value, issue.message)
        assert f"`{gate}`" in issue.message, (value, issue.message)
        assert "must be one of" in issue.message, issue.message

    for value in GATE_POLICIES:
        chains = _declared()
        _set(_step_path(0, "gates"), {gate: value})(chains)
        loaded, issues = _load(chains)
        assert issues == [], (value, [str(item) for item in issues])
        assert loaded is not None
        assert loaded[CHAIN].steps[0].gates == {gate: value}


def test_the_two_gates_refusal_kinds_share_the_seat_but_never_the_message() -> None:
    """Req 1/2: both new rows sit on the `gates` seat, so their fragments must differ.

    ``docs/specs/chain-contract.md`` §3.1 keys a row by seat **plus** a verbatim fragment, so two
    refusals on one seat with one message would be indistinguishable. This pins the two
    fragments the table quotes and proves a config that trips both yields two issues, one
    per offending gate, never one message naming two.
    """
    both = _declared()
    _set(
        _step_path(0, "gates"),
        {"approve-fix-pr": "later", "approve-implementation-pr": "approve"},
    )(both)

    loaded, issues = _unlicensed(both)

    assert loaded is None
    assert len(issues) == 2, [str(issue) for issue in issues]
    assert {issue.source for issue in issues} == {f"chains.{CHAIN}.steps[0].gates"}
    invalid_value, protected = issues
    assert "must be one of" in invalid_value.message
    assert "is a protected gate" in protected.message
    # Distinct fragments, so the contract's two rows can tell them apart.
    assert "is a protected gate" not in invalid_value.message
    assert "must be one of" not in protected.message


@pytest.mark.parametrize("gate", PROTECTED)
def test_approving_each_protected_gate_without_the_lever_is_refused(gate: str) -> None:
    """Req 2/§7.3: `approve` on a protected gate needs `allow_unattended_gates: true`.

    One issue per offending gate naming the gate, the step and the lever; the same block
    loads with no issues once the lever is declared, which is what makes the lever the
    licence rather than a decoration.
    """
    chains = _declared()
    _set(_step_path(0, "gates"), {gate: "approve"})(chains)

    loaded, issues = _unlicensed(chains)
    issue = _only(issues)

    assert loaded is None
    assert issue.level == ERROR
    assert issue.source == f"chains.{CHAIN}.steps[0].gates"
    for fragment in (f"`{gate}`", "`implement`", "protected gate", "`allow_unattended_gates: true`"):
        assert fragment in issue.message, (fragment, issue.message)

    licensed, licensed_issues = _load(copy.deepcopy(chains))
    assert licensed_issues == []
    assert licensed is not None
    assert licensed[CHAIN].steps[0].gates == {gate: "approve"}


def test_approve_followups_is_never_refused_by_the_protected_gate_rule() -> None:
    """§7.3/decision I1: `approve-followups` is approvable by config unconditionally."""
    chains = _declared()
    _set(_step_path(0, "gates"), {"approve-followups": "approve"})(chains)

    loaded, issues = _unlicensed(chains)

    assert issues == [], [str(issue) for issue in issues]
    assert loaded is not None
    assert approved_protected_gates(loaded[CHAIN].steps[0].gates) == ()


def test_deny_and_ask_are_accepted_on_every_gate_including_the_protected_three() -> None:
    """§7.2: only `approve` is protected; `deny`/`ask` are legal on all four gates."""
    for value in ("deny", "ask"):
        chains = _declared()
        _set(_step_path(0, "gates"), {name: value for name in GATE_NAMES})(chains)

        loaded, issues = _unlicensed(chains)

        assert issues == [], (value, [str(issue) for issue in issues])
        assert loaded is not None
        assert dict(loaded[CHAIN].steps[0].gates) == {
            name: value for name in GATE_NAMES
        }


@pytest.mark.parametrize(
    ("declared", "licensed"),
    [
        pytest.param(True, True, id="true-licenses"),
        pytest.param(False, False, id="false-refuses"),
        pytest.param(None, False, id="null-refuses"),
    ],
)
def test_only_the_literal_true_licenses_a_protected_approval(
    declared: bool | None, licensed: bool
) -> None:
    """Req 3/Z48: declared-only — `False`, `None` and absent all refuse; only `True` licenses."""
    chains = _declared()
    _set(_step_path(0, "gates"), {"approve-task-prompt": "approve"})(chains)

    loaded, issues = load_chains(
        TargetConfig(
            schema_version=2, chains=chains, allow_unattended_gates=declared
        ),
        workflows=WORKFLOWS,
    )

    assert (issues == []) is licensed
    assert (loaded is not None) is licensed


def test_a_config_without_the_lever_attribute_is_unset_not_an_attribute_error() -> None:
    """Req 3: the lever is read with `getattr`, so a stand-in config counts as unset.

    `tests/test_chain_script_step.py` hands `load_chains` `SimpleNamespace(chains=…)` stubs
    at ~10 sites; a bare `config.allow_unattended_gates` would turn that green suite into
    `AttributeError`, and a stub must refuse (declared-only), never license by accident.
    """
    chains = _declared()
    _set(_step_path(0, "gates"), {"approve-fix-pr": "approve"})(chains)
    stub = SimpleNamespace(chains=chains)
    assert not hasattr(stub, "allow_unattended_gates")

    loaded, issues = load_chains(stub, workflows=WORKFLOWS)

    assert loaded is None
    assert [issue.source for issue in issues] == [f"chains.{CHAIN}.steps[0].gates"]
    # The protocol exposes the lever the loader reads (C5.3 requirement 3).
    assert "allow_unattended_gates" in _HasChains.__annotations__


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
# 07-C3.2 — `args:` keys against the real workflow signatures
# (§4.2, docs/specs/08-decisions.md §17 Z42)
# --------------------------------------------------------------------------- #


def test_the_injected_mapping_covers_every_chain_dispatchable_workflow() -> None:
    """The fixture is the registry minus `preflight`: five modules, keyed as a chain does.

    07-C8.4 added a sixth ``stage_registry.DEFAULTS`` name and deliberately kept the chain
    layer five-wide (docs/specs/04-workflows.md §8.8, ``chain-contract.md`` §3.1): a chain
    holds no step that waits for a merge, so ``preflight`` is refused at load rather than
    dispatched. The mapping is therefore the registry **minus** that one name.
    """
    assert set(WORKFLOWS) == set(DEFAULTS) - {"preflight"}
    assert all(callable(module.run) for module in WORKFLOWS.values())


def test_the_accepted_key_table_is_hand_calculated_for_all_five_workflows() -> None:
    """§4.2/Z42: pin every accepted set against a hand-written literal, and nothing else.

    The expectation on the right is typed (:data:`ACCEPTED_BY_WORKFLOW`), never derived
    live from ``inspect.signature``: a derived comparison would move both sides together the
    moment a workflow grows a parameter, so a grown *caller-supplied* parameter would become
    settable by config silently. One table, so the update is one deliberate line.
    """
    derived = {name: _accepted_args(module.run) for name, module in WORKFLOWS.items()}
    assert derived == ACCEPTED_BY_WORKFLOW

    # `prompt` keeps 12 accepted names after the engine-supplied exclusion; a refusal
    # message names all of them (never truncated).
    assert len(ACCEPTED_BY_WORKFLOW["prompt"]) == 12
    # The hand calculation the intersection case rests on:
    # review.run = pr, repo, aidt, workspace, approve_all, strict, dry_run, force_model,
    # stream → accepted {pr, strict, force_model}.
    assert ACCEPTED_BY_WORKFLOW["review"] == frozenset({"pr", "strict", "force_model"})
    # No accepted set shares a name with the engine-supplied set — the subtraction is total.
    for accepted in ACCEPTED_BY_WORKFLOW.values():
        assert accepted.isdisjoint(ENGINE_SUPPLIED)


def test_signature_inspection_is_confined_to_accepted_args() -> None:
    """Requirement 1: signature extraction has exactly one implementation site."""
    tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
    parents: dict[ast.AST, ast.AST] = {
        child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)
    }
    callers: list[str] = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "inspect"
            and node.func.attr == "signature"
        ):
            continue
        owner: ast.AST = node
        while not isinstance(owner, (ast.FunctionDef, ast.AsyncFunctionDef)):
            owner = parents[owner]
        callers.append(owner.name)
    assert callers == ["_accepted_args"]


def test_the_engine_supplied_set_is_the_nine_names() -> None:
    """Z42: the nine caller-owned names, with the four gate parameters a subset."""
    assert ENGINE_SUPPLIED == frozenset(
        {
            "repo",
            "aidt",
            "workspace",
            "approve_all",
            "skip_gates",
            "deny_gates",
            "gate_default",
            "dry_run",
            "stream",
        }
    )
    assert len(ENGINE_SUPPLIED) == 9
    assert GATE_PARAMETERS == frozenset(
        {"approve_all", "skip_gates", "deny_gates", "gate_default"}
    )
    assert GATE_PARAMETERS < ENGINE_SUPPLIED
    # The five non-gate names: the three roots plus the two mode/display flags.
    assert ENGINE_SUPPLIED - GATE_PARAMETERS == frozenset(
        {"repo", "aidt", "workspace", "dry_run", "stream"}
    )


def test_an_args_key_the_workflow_does_not_accept_is_refused() -> None:
    """Requirement 3: an unknown key is one issue naming the step, the key and the set."""
    chains = _declared()
    _set(_step_path(0, "id"), "author")(chains)  # distinct from the workflow name
    _update(_step_path(0, "args"), phase="07")(chains)  # implement.run has no `phase`

    issue = _assert_one(chains, f"chains.{CHAIN}.steps[0].args.phase")
    assert "`author`" in issue.message  # the step id
    assert "`phase`" in issue.message  # the key
    assert "`implement.run()`" in issue.message
    assert "no such keyword parameter" in issue.message
    for accepted in ACCEPTED_BY_WORKFLOW["implement"]:
        assert f"`{accepted}`" in issue.message, accepted
    # Never the aggregated `…args` path the value-token errors use.
    assert not issue.source.endswith(".args")


#: One case per engine-supplied name: the name, a workflow that actually declares it (so the
#: refusal is §4.2's engine-supplied rule, not an unknown key) and whether the message must
#: name the owning `gates:` key. `review` has no `skip_gates`/`deny_gates`/`gate_default`, so
#: those cases use a workflow that has them.
ENGINE_SUPPLIED_CASES: tuple[tuple[str, str, bool], ...] = (
    ("repo", "implement", False),
    ("aidt", "prompt", False),
    ("workspace", "review", False),
    ("dry_run", "fix", False),
    ("stream", "approve", False),
    ("approve_all", "review", True),
    ("skip_gates", "implement", True),
    ("deny_gates", "fix", True),
    ("gate_default", "approve", True),
)


def test_every_engine_supplied_name_has_a_declaring_workflow_case() -> None:
    """Non-vacuity: the table covers the nine names, each on a workflow that declares it."""
    assert {key for key, _, _ in ENGINE_SUPPLIED_CASES} == ENGINE_SUPPLIED
    for key, workflow, names_gates in ENGINE_SUPPLIED_CASES:
        parameters = inspect.signature(WORKFLOWS[workflow].run).parameters
        assert key in parameters, (key, workflow)
        # A gate parameter is refused with its owner named; the five others without.
        assert names_gates is (key in GATE_PARAMETERS), key


@pytest.mark.parametrize(
    ("key", "workflow", "names_gates"),
    ENGINE_SUPPLIED_CASES,
    ids=[key for key, _, _ in ENGINE_SUPPLIED_CASES],
)
def test_each_engine_supplied_arg_is_refused_in_its_own_issue(
    key: str, workflow: str, names_gates: bool
) -> None:
    """Requirement 3: nine refusals, one per key, and `gates:` named for the four."""
    chains = _declared()
    _set(_step_path(0, "workflow"), workflow)(chains)
    _set(_step_path(0, "id"), "author")(chains)
    _set(_step_path(0, "args"), {key: "x"})(chains)

    issue = _assert_one(chains, f"chains.{CHAIN}.steps[0].args.{key}")
    assert "`author`" in issue.message
    assert f"`{key}`" in issue.message
    for accepted in ACCEPTED_BY_WORKFLOW[workflow]:
        assert f"`{accepted}`" in issue.message, accepted
    assert "supplied" in issue.message
    # The gate parameters point at the only channel that owns them.
    assert ("`gates:`" in issue.message) is names_gates, issue.message


def test_a_gate_parameter_review_does_not_declare_is_still_refused() -> None:
    """Requirement 3 (intersection): `review` has no `skip_gates`, so the one check refuses.

    Hand-calculated: ``review.run`` declares ``pr, repo, aidt, workspace, approve_all,
    strict, dry_run, force_model, stream``, so its accepted set is ``{pr, strict,
    force_model}``. ``skip_gates``/``deny_gates``/``gate_default`` are *not* engine-supplied
    for it (the intersection is empty), and no `review` special case exists: the derived-set
    subtraction is the whole rule.
    """
    for key in ("skip_gates", "deny_gates", "gate_default"):
        assert key not in ACCEPTED_BY_WORKFLOW["review"], key

        chains = _declared()
        _set(_step_path(0, "workflow"), "review")(chains)
        _set(_step_path(0, "id"), "rev")(chains)
        _set(_step_path(0, "args"), {"pr": 7, key: "x"})(chains)

        issue = _assert_one(chains, f"chains.{CHAIN}.steps[0].args.{key}")
        assert "`rev`" in issue.message
        assert "`force_model`" in issue.message
        assert "`pr`" in issue.message and "`strict`" in issue.message


def test_a_chain_may_supply_a_subset_of_the_accepted_keywords() -> None:
    """Requirement 4: one-directional — the workflow's own defaults fill the rest."""
    subsets: tuple[frozenset[str], ...] = (
        frozenset(),
        frozenset({"pr"}),
        frozenset({"pr", "strict"}),
        ACCEPTED_BY_WORKFLOW["prompt"],
    )
    for keys in subsets:
        for workflow in ("prompt", "implement"):
            chains = _declared()
            _set(_step_path(0, "workflow"), workflow)(chains)
            _set(_step_path(0, "id"), "first")(chains)
            usable = ACCEPTED_BY_WORKFLOW[workflow]
            _set(_step_path(0, "args"), {key: "x" for key in keys if key in usable})(
                chains
            )
            loaded, issues = _load(chains)
            assert issues == [], (workflow, keys, [str(i) for i in issues])
            assert loaded is not None


#: A stand-in workflow ``run()``: two keys a chain may set, two the engine owns.
def _stub_run(
    *, pr: int, repo: Any, dry_run: bool = False, strict: bool = False
) -> None:
    """A synthetic ``run()`` with ``{pr, strict}`` accepted."""


#: The same callable after its signature grew a **caller-supplied** parameter.
def _grown_run(
    *,
    pr: int,
    repo: Any,
    dry_run: bool = False,
    strict: bool = False,
    worker_tag: str = "",
) -> None:
    """The grown signature: ``{pr, strict, worker_tag}`` accepted."""


def test_a_synthetic_growth_moves_the_derived_set_and_the_loader_follows() -> None:
    """Requirement 4: the derivation is live — growth is caught, never silently exposed.

    The real-workflow half of the growth rule is the hand-calculated table above (a grown
    caller-supplied parameter fails it loudly). This half proves refusal and admission both
    read the **injected** module's signature: a stub injected under a registry name can
    accept a brand-new keyword, and a keyword it lacks is refused with *its* accepted set.
    """
    assert _accepted_args(_stub_run) == frozenset({"pr", "strict"})
    assert _accepted_args(_grown_run) == frozenset({"pr", "strict", "worker_tag"})
    # The engine-supplied subtraction still applies to the grown signature.
    assert "repo" not in _accepted_args(_grown_run)
    assert "dry_run" not in _accepted_args(_grown_run)

    grown = dict(WORKFLOWS) | {"implement": SimpleNamespace(run=_grown_run)}
    chains = _declared()
    _set(_step_path(0, "args"), {"pr": 7, "worker_tag": "w-1"})(chains)
    loaded, issues = _load(chains, grown)
    assert issues == [] and loaded is not None

    stub_only = dict(WORKFLOWS) | {"implement": SimpleNamespace(run=_stub_run)}
    chains = _declared()
    _set(_step_path(0, "id"), "author")(chains)
    _set(_step_path(0, "args"), {"worker_tag": "w-1"})(chains)
    loaded, issues = _load(chains, stub_only)
    assert loaded is None
    issue = _only(issues)
    assert issue.source == f"chains.{CHAIN}.steps[0].args.worker_tag"
    assert "`worker_tag`" in issue.message
    # The **stub's** accepted set, not the real `implement` workflow's.
    assert "`pr`, `strict`" in issue.message, issue.message
    assert "`task_prompt_path`" not in issue.message


def test_a_declared_workflow_absent_from_the_injected_mapping_raises() -> None:
    """Requirement 5: a caller contract violation is `ChainFieldError`, never an `Issue`."""
    chains = _declared()
    _set(_step_path(0, "workflow"), "review")(chains)
    _set(_step_path(0, "args"), {"pr": 7})(chains)
    missing = {
        name: module for name, module in WORKFLOWS.items() if name != "review"
    }

    with pytest.raises(ChainFieldError) as raised:
        load_chains(
            TargetConfig(
                schema_version=2, chains=chains, allow_unattended_gates=True
            ),
            workflows=missing,
        )
    message = str(raised.value)
    assert "review" in message
    assert "does not provide" in message
    assert isinstance(raised.value, ChainError)


def test_the_missing_mapping_raise_is_eager_but_a_renamed_workflow_is_an_issue() -> None:
    """Requirement 5 precedence: the non-`DEFAULTS` name `Issue` fires first and wins.

    A renamed workflow must still refuse at exit 2 as a formatted issue; only a name that
    passed that check reaches the mapping lookup, and there the raise is immediate (a later
    step's issue cannot delay it).
    """
    renamed = _declared()
    _set(_step_path(0, "workflow"), "assess")(renamed)
    _update(_step_path(2, "script"), shell=True)(renamed)
    loaded, issues = load_chains(
        TargetConfig(schema_version=2, chains=renamed, allow_unattended_gates=True),
        workflows={},
    )
    assert loaded is None
    assert [issue.source for issue in issues] == [
        f"chains.{CHAIN}.steps[0].workflow",
        f"chains.{CHAIN}.steps[2].script",
    ]

    eager = _declared()
    _update(_step_path(2, "script"), shell=True)(eager)
    with pytest.raises(ChainFieldError):
        load_chains(
            TargetConfig(schema_version=2, chains=eager, allow_unattended_gates=True),
            workflows={},
        )


def test_an_args_key_issue_is_one_per_key_never_aggregated() -> None:
    """Requirement 3: three bad keys are three issues on three own paths."""
    chains = _declared()
    _set(_step_path(0, "workflow"), "review")(chains)
    _set(
        _step_path(0, "args"),
        {"pr": 7, "phase": "07", "repo": "owner/name", "skip_gates": "x"},
    )(chains)

    loaded, issues = _load(chains)
    assert loaded is None
    assert [issue.source for issue in issues] == [
        f"chains.{CHAIN}.steps[0].args.phase",
        f"chains.{CHAIN}.steps[0].args.repo",
        f"chains.{CHAIN}.steps[0].args.skip_gates",
    ]
    assert all(issue.level == ERROR for issue in issues)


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
    _update(_step_path(0, "args"), task_prompt_path=value)(chains)

    issue = _assert_one(chains, f"chains.{CHAIN}.steps[0].args")
    assert value in issue.message


def test_an_args_literal_is_not_treated_as_a_token() -> None:
    """§4.2: a workflow argument may be a plain literal; only token attempts are inspected.

    Every key here is one ``implement.run()`` accepts (C3.2's §4.2 rule), so this test
    isolates the token rule from the signature rule.
    """
    chains = _declared()
    _update(
        _step_path(0, "args"),
        task_prompt_path="docs/task-prompts/07-x.md",
        pr=7,
        resume=False,
        strict=True,
        from_stage="test",
        parallel=False,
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
        ("args", _update(_step_path(0, "args"), task_prompt_path="$input.unknown")),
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
            "script": {"run": ["scripts/publish.sh"], "cwd": "control_worktree"},
            "requires": [{"token": "merge.output.log"}],
        }
    )
    loaded, earlier_issues = _load(earlier)
    assert earlier_issues == []
    assert loaded is not None and loaded[CHAIN].steps[-1].id == "publish"


def test_a_step_output_token_must_name_a_declared_script_artifact() -> None:
    """§5.3/07-C5.2: an undeclared artifact key is an unknown key (exit 2), never a guess."""
    undeclared = _declared()
    _chain(undeclared)["steps"].append(
        {
            "id": "publish",
            "workflow": "approve",
            "args": {"pr": "merge.output.missing"},
        }
    )
    issue = _assert_one(
        undeclared, f"chains.{CHAIN}.steps[{len(VALID_CHAINS[CHAIN]['steps'])}].args"
    )
    assert "unknown artifact" in issue.message
    assert "merge.output.missing" in issue.message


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


def test_the_reserved_exception_types_exist_and_only_the_caller_bug_raises() -> None:
    """Requirement 1/5: the hierarchy mirrors ``stage_registry``; only §4.2's raise fires."""
    # C3.2's one raise site is the missing-`workflows`-entry caller bug (§4.2 test below);
    # every *config* violation in this table is still a returned `Issue`.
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
    """Done-when: no workflow module, no target-config module, no I/O module.

    C3.2 admits ``inspect`` (the signature seam) and nothing else: the comparison is by
    equality, so a second standard-library import is a failure, not a note.
    """
    assert _imported_modules(MODULE_PATH) == {
        "__future__",
        "dataclasses",
        "inspect",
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

        # An unknown `args:` key — C3.2's rule, on the key's own path.
        mutations.append(
            (
                lambda c: c[chain_name]["steps"][0]
                .setdefault("args", {})
                .update(not_a_keyword=1),
                f"chains.{chain_name}.steps[0].args.not_a_keyword",
            )
        )

        # A malformed token in an *accepted* args value, so only §5.2's rule reports.
        def _malformed_token(c: dict[str, Any], name: str = chain_name) -> None:
            workflow = c[name]["steps"][0]["workflow"]
            key = sorted(ACCEPTED_BY_WORKFLOW[workflow])[0]
            c[name]["steps"][0].setdefault("args", {}).update({key: "$input.n + 1"})

        mutations.append((_malformed_token, f"chains.{chain_name}.steps[0].args"))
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
            # Only a chain-dispatchable name: `preflight` is a registry name a chain
            # refuses at load (07-C8.4), so generating it would break the "valid block
            # loads with zero issues" invariant for the wrong reason.
            workflow = rng.choice(sorted(WORKFLOWS))
            step["workflow"] = workflow
            if rng.random() < 0.6:
                # Only keys `workflow.run()` accepts (C3.2, §4.2) — a token value or a
                # plain literal, from the hand-calculated accepted set above.
                accepted = sorted(ACCEPTED_BY_WORKFLOW[workflow])
                keys = rng.sample(accepted, rng.randint(1, min(2, len(accepted))))
                step["args"] = {
                    key: rng.choice(available) if rng.random() < 0.5 else "main"
                    for key in keys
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


# --------------------------------------------------------------------------- #
# C3.3: `--set` input coercion (docs/specs/chain-contract.md §4.1, requirement 5)
# --------------------------------------------------------------------------- #
#
# The hand-calculated vectors below are the executable form of §4.1's four types, and the
# seeded sweep after them pins the same rules over generated strings. Coercion is the
# **pure** half of typed inputs: resolving a `path` value against the control worktree and
# requiring it to exist are `aidw.cli`'s (its `_roots()` is the one target resolver), so
# every `path` vector here expects the string back, untouched.

#: `string` is identity — no trimming, no parsing, nothing rewritten.
STRING_VECTORS: tuple[tuple[str, str], ...] = (
    ("", ""),
    ("main", "main"),
    (" 07 ", " 07 "),
    ("docs/../x=1", "docs/../x=1"),
)

#: `path` passes its string through: an absolute value, a relative one and one with `=`.
PATH_VECTORS: tuple[tuple[str, str], ...] = (
    ("", ""),
    ("docs/tasks", "docs/tasks"),
    ("/abs/elsewhere.md", "/abs/elsewhere.md"),
    ("a=b", "a=b"),
)

#: `int` is `int()`: signs, leading zeros and surrounding whitespace are Python's rules.
INT_VECTORS: tuple[tuple[str, int], ...] = (
    ("0", 0),
    ("3", 3),
    ("-12", -12),
    ("+7", 7),
    ("007", 7),
    (" 4 ", 4),
)

#: The six and only six `bool` words, with the value each one means.
BOOL_VECTORS: tuple[tuple[str, bool], ...] = (
    ("true", True),
    ("yes", True),
    ("1", True),
    ("false", False),
    ("no", False),
    ("0", False),
)


def test_the_shared_mapping_is_the_five_registry_modules() -> None:
    """Z44 (d): one `workflows=` mapping, in its own module, and it is this file's set.

    `chain_registry` may import no workflow module (the import-set test above) and
    `doctor` may import no `cli` module, so the production mapping lives in
    `aidw/chain_wiring.py` and `cli`/`doctor`/the C4.2 engine import it rather than rebuild
    it. Equality with this file's own mapping pins that it is the real five modules and
    nothing else; read-only, so no consumer can swap one out from under another.
    """
    assert dict(chain_wiring.WORKFLOWS) == WORKFLOWS
    # Six registry names, five chain-dispatchable (07-C8.4): `preflight` is the sixth
    # `DEFAULTS` key and is never a chain step (docs/specs/04-workflows.md §8.8).
    assert set(chain_wiring.WORKFLOWS) == set(DEFAULTS) - {"preflight"}
    assert len(chain_wiring.WORKFLOWS) == 5
    for name, module in chain_wiring.WORKFLOWS.items():
        assert callable(module.run), name

    with pytest.raises(TypeError):
        chain_wiring.WORKFLOWS["prompt"] = None  # type: ignore[index]


def test_the_bool_word_set_is_exactly_the_six_declared_words() -> None:
    """§4.1: a closed set, so the coercion and its message cannot invent a seventh."""
    assert dict(BOOL_INPUT_VALUES) == {
        "true": True,
        "false": False,
        "yes": True,
        "no": False,
        "1": True,
        "0": False,
    }
    assert len(BOOL_INPUT_VALUES) == 6
    assert INPUT_TYPES == ("string", "int", "bool", "path")


def test_string_and_path_inputs_pass_their_value_through() -> None:
    """Requirement 5: `string` is identity; `path` is handed on unresolved."""
    for raw, expected in STRING_VECTORS:
        assert coerce_input(raw, "string") == expected
        # Identity, not a copy: nothing about a string input is rewritten or re-encoded.
        assert coerce_input(raw, "string") is raw
    for raw, expected in PATH_VECTORS:
        assert coerce_input(raw, "path") == expected
        # The path is *not* joined to a worktree and *not* normalised here — cli owns it.
        assert coerce_input(raw, "path") is raw


def test_int_input_coercion_table() -> None:
    """Requirement 5: `int` via `int()`, and a non-integer spelling is refused."""
    for raw, expected in INT_VECTORS:
        coerced = coerce_input(raw, "int")
        assert coerced == expected, raw
        assert type(coerced) is int, raw  # never a bool/str sneaking through

    for raw in ("", "x", "3.5", "0x10", "1e3", "three", "1 2", "-"):
        with pytest.raises(ChainFieldError) as raised:
            coerce_input(raw, "int")
        message = str(raised.value)
        assert "`int`" in message, raw
        assert repr(raw) in message, raw  # the refusal names the value it refused


def test_bool_input_accepts_exactly_the_six_words() -> None:
    """Requirement 5: `true/false/yes/no/1/0` and nothing else — no case folding."""
    for raw, expected in BOOL_VECTORS:
        assert coerce_input(raw, "bool") is expected, raw

    for raw in (
        "True",
        "FALSE",
        "Yes",
        "y",
        "n",
        "on",
        "off",
        "",
        "2",
        " yes",
        "yes ",
        "truthy",
    ):
        with pytest.raises(ChainFieldError) as raised:
            coerce_input(raw, "bool")
        message = str(raised.value)
        assert "`bool`" in message, raw
        assert repr(raw) in message, raw
        assert "`true`" in message  # the accepted set is named, never truncated


def test_an_undeclared_input_type_is_a_caller_bug_not_an_unknown_chain() -> None:
    """§4.1's type set is closed; a caller outside it raises, it never coerces."""
    with pytest.raises(ChainFieldError) as raised:
        coerce_input("1", "float")

    message = str(raised.value)
    assert "float" in message
    assert "`string`" in message and "`path`" in message  # the closed set is named
    assert isinstance(raised.value, ChainError)
    assert not isinstance(raised.value, UnknownChainError)


def test_coercion_is_pure_and_deterministic() -> None:
    """Requirement 5: no input mutation, no shared state, repeatable results."""
    raw = " 3 "
    before = dict(BOOL_INPUT_VALUES)

    first = coerce_input(raw, "int")
    second = coerce_input(raw, "int")

    assert first == second == 3
    assert raw == " 3 "  # the caller's string is untouched
    assert dict(BOOL_INPUT_VALUES) == before  # the declared table is read-only
    # Every vector twice agrees: the function has no state to be in.
    for declared_type, vectors in (
        ("string", STRING_VECTORS),
        ("path", PATH_VECTORS),
        ("int", INT_VECTORS),
        ("bool", BOOL_VECTORS),
    ):
        for raw_value, expected in vectors:
            once = coerce_input(raw_value, declared_type)
            assert once == expected
            assert coerce_input(raw_value, declared_type) == once  # a second call agrees


#: Pinned `seed` + `numRuns` for the sweep below (no `hypothesis` in this repo: pytest only,
#: so the sample *is* the seed and a failure reproduces exactly, with no shrinking).
COERCION_PROPERTY_SEED = 6331
COERCION_PROPERTY_RUNS = 96

#: The alphabet the sweep draws from: digits and signs (near-integers), the dot, spaces and
#: `=` that make a near-integer a refusal, and letters so the empty and non-numeric cases
#: both occur. The six `bool` words are reachable only by chance, so the table test above
#: owns them; the sweep asserts the *boundary* around them.
COERCION_ALPHABET = "abZ019_-./= :+x"


def _random_set_value(rng: random.Random) -> str:
    """One drawn `--set` value: 0–6 characters from :data:`COERCION_ALPHABET`."""
    return "".join(rng.choice(COERCION_ALPHABET) for _ in range(rng.randint(0, 6)))


def test_coerce_input_property() -> None:
    """Seeded property run (`seed`/`numRuns` pinned above) over generated `--set` values.

    Invariants for every sample: `string` and `path` return the very object they were given
    (identity — no rewriting, no resolution); `bool` succeeds **exactly** on the declared
    word table and yields its value; `int` succeeds exactly when `int()` does and then
    returns that integer, because §4.1 defines the rule *as* `int()` — the property pins the
    rule instead of re-implementing it. Repeat calls agree (determinism) and no call
    mutates the declared table.
    """
    rng = random.Random(COERCION_PROPERTY_SEED)
    table = dict(BOOL_INPUT_VALUES)

    for case in range(COERCION_PROPERTY_RUNS):
        raw = _random_set_value(rng)

        assert coerce_input(raw, "string") is raw, (case, raw)
        assert coerce_input(raw, "path") is raw, (case, raw)

        if raw in table:
            assert coerce_input(raw, "bool") is table[raw], (case, raw)
        else:
            with pytest.raises(ChainFieldError):
                coerce_input(raw, "bool")

        try:
            expected = int(raw)
        except ValueError:
            with pytest.raises(ChainFieldError):
                coerce_input(raw, "int")
        else:
            coerced = coerce_input(raw, "int")
            assert coerced == expected, (case, raw)
            assert type(coerced) is int, (case, raw)
            assert coerce_input(raw, "int") == coerced, (case, raw)

    assert dict(BOOL_INPUT_VALUES) == table


#: Pinned `seed` + `numRuns` for the metamorphic int sweep below (same discipline as above).
COERCION_METAMORPHIC_RUNS = 32


def test_int_coercion_is_metamorphic_under_int_spelling_changes() -> None:
    """Requirement 5: `int()`'s own tolerance is the rule, so spelling cannot change a value.

    Padding with spaces, adding leading zeros and adding a `+` are all spelling changes a
    caller could make; every one of them must coerce to the same integer (and, for a
    negative value, so must moving the sign in front of the zeros).
    """
    rng = random.Random(COERCION_PROPERTY_SEED)

    for case in range(COERCION_METAMORPHIC_RUNS):
        value = rng.randint(-(10**6), 10**6)
        sign = "-" if value < 0 else ""
        padded = f"{' ' * rng.randint(0, 2)}{value}{' ' * rng.randint(0, 2)}"
        zeroed = f"{sign}{'0' * rng.randint(1, 3)}{abs(value)}"

        assert coerce_input(padded, "int") == value, (case, padded)
        assert coerce_input(zeroed, "int") == value, (case, zeroed)


# --------------------------------------------------------------------------- #
# 07-C3.4: the protected-gate predicate (docs/specs/chain-contract.md §7.3,
# docs/specs/08-decisions.md §17 Z34/Z47)
# --------------------------------------------------------------------------- #
#
# One function, two consumers: `aidw doctor` warns with it and C5.3's load-time refusal
# calls it (`_parse_gates`), so the warning and the refusal cannot drift. The hand-calculated
# vectors pin *which* gates are protected (GATE_NAMES minus `approve-followups`, in
# GATE_NAMES order), that only the literal `approve` counts (`deny`/`ask`/a bogus value
# never widen the boundary — the loader refuses the bogus value and an unlicensed protected
# approval, C5.3's cases above), and that the result is gate-level so a WARN or a refusal
# can name the gate. The seeded sweep after them pins the same rule over generated policies.


def test_the_protected_gate_set_is_the_four_minus_approve_followups() -> None:
    """§7.3: `approve-followups` is approvable by config unconditionally (decision I1)."""
    assert set(PROTECTED) < set(GATE_NAMES)
    assert "approve-followups" not in PROTECTED
    # `GATE_NAMES` order, not alphabetical and not declaration order of some other set.
    assert PROTECTED_GATE_NAMES == PROTECTED
    assert PROTECTED_GATE_NAMES == tuple(n for n in GATE_NAMES if n != "approve-followups")


@pytest.mark.parametrize("gate", PROTECTED)
def test_each_protected_gate_alone_is_returned(gate: str) -> None:
    """One `approve` on any single protected gate yields exactly that gate."""
    assert approved_protected_gates({gate: "approve"}) == (gate,)


@pytest.mark.parametrize(
    "policy",
    [
        pytest.param({}, id="empty"),
        pytest.param({"approve-followups": "approve"}, id="approve-followups"),
        pytest.param({"approve-implementation-pr": "deny"}, id="deny"),
        pytest.param({"approve-implementation-pr": "ask"}, id="ask"),
        # A bogus value is not this predicate's to refuse (the loader refuses it, C5.3),
        # and it must not be mistaken for an approval.
        pytest.param({"approve-implementation-pr": "bogus"}, id="bogus-value"),
        pytest.param({"approve-implementation-pr": True}, id="bool-value"),
        pytest.param({"approve-followups": "approve", "approve-fix-pr": "ask"}, id="mixed"),
    ],
)
def test_nothing_but_the_literal_approve_counts(policy: Mapping[str, Any]) -> None:
    """§7.3: only `approve` widens the boundary; `approve-followups` is never protected."""
    assert approved_protected_gates(policy) == ()


def test_a_step_approving_two_protected_gates_returns_both_in_gate_order() -> None:
    """One step, two protected gates: both names, in `GATE_NAMES` order."""
    policy = {"approve-fix-pr": "approve", "approve-task-prompt": "approve"}

    assert approved_protected_gates(policy) == (
        "approve-task-prompt",
        "approve-fix-pr",
    )


def test_all_three_protected_gates_are_returned_together() -> None:
    """The full protected set, plus the unprotected gate the predicate ignores."""
    policy = {name: "approve" for name in GATE_NAMES}

    assert approved_protected_gates(policy) == PROTECTED


def test_the_predicate_reads_a_loaded_steps_gates_without_mutation() -> None:
    """Purity: the loaded `StepDefinition.gates` is read, never mutated, and is deterministic.

    `VALID_CHAINS`' first step declares `approve-implementation-pr: approve` (and the
    fixture's config declares the lever, so 07-C5.3 loads it), so this runs the predicate
    on the mapping the real validator carries — the same object the load-time refusal
    reads.
    """
    chains = _declared()
    loaded, issues = _load(chains)
    assert issues == []
    assert loaded is not None

    step = loaded[CHAIN].steps[0]
    before = dict(step.gates)
    assert approved_protected_gates(step.gates) == ("approve-implementation-pr",)
    assert approved_protected_gates(step.gates) == (
        "approve-implementation-pr",
    )  # deterministic
    assert dict(step.gates) == before
    # A `gate`/`script` step carries no `gates:` policy at all: the empty mapping.
    assert approved_protected_gates(loaded[CHAIN].steps[1].gates) == ()


#: Pinned `seed` + `numRuns` for the seeded sweep below (same discipline as the rest of
#: this module: pytest only, a fixed reproducible sample, no shrinking).
PROTECTED_PROPERTY_SEED = 3417
PROTECTED_PROPERTY_RUNS = 64

#: The values a generated policy may carry: the literal `approve`, the two other values
#: C5.3 accepts, and one the loader refuses and this predicate must not mistake for an
#: approval.
_POLICY_VALUES: tuple[Any, ...] = ("approve", "deny", "ask", "bogus")


def test_approved_protected_gates_property() -> None:
    """Seeded property run (seed/numRuns pinned above) over generated gate policies.

    Invariants for every sample: the result equals exactly the `GATE_NAMES` entries
    excluding `approve-followups` whose policy is the literal `approve`, in `GATE_NAMES`
    order; every returned name is protected; the result is a tuple with no duplicates; the
    input mapping is unmutated and a second call agrees (purity/determinism).
    """
    rng = random.Random(PROTECTED_PROPERTY_SEED)

    for case in range(PROTECTED_PROPERTY_RUNS):
        policy: dict[str, Any] = {
            name: rng.choice(_POLICY_VALUES)
            for name in GATE_NAMES
            if rng.random() < 0.5
        }
        before = dict(policy)

        result = approved_protected_gates(policy)

        expected = tuple(
            name
            for name in GATE_NAMES
            if name != "approve-followups" and policy.get(name) == "approve"
        )
        assert result == expected, (case, policy)
        assert all(name in PROTECTED for name in result), (case, policy)
        assert len(set(result)) == len(result), (case, policy)
        assert isinstance(result, tuple), (case, policy)
        assert policy == before, (case, policy)
        assert approved_protected_gates(policy) == result, (case, policy)
