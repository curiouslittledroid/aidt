"""The declared chain vocabulary and its fail-closed validator (07-C3.1).

This module is the *shape* half of the chain layer: it turns the declared ``chains:``
block of a target config into frozen :class:`ChainDefinition` models, or into the one
``Issue`` per violation that makes a caller print :func:`aidw.config.format_issues` and
stop at exit 2. It implements design §§8.6, 12.1 and §17 Z38/Z40 (the rules Z41 records the
implementation of) against
``docs/chain-contract.md`` §§3–7.2 — the step types and their per-type key allowlists
(§3), typed inputs (§4.1), the three token forms and their shape rules (§5.1–§5.4),
preconditions (§6) and the closed set of four workflow gate names (§7.2).

**Why the shape is here and not in the loader.** ``aidw/target_config.py`` carries the
declared ``chains:`` value **verbatim** (Z38: it is a declared-only field, absent from
``resolve_config``/``ResolvedConfig``, so ``aidw config show`` and ``config_hash`` do not
move) and refuses a file that declares ``chains:`` below ``schema_version: 2`` in
``_check_chains_schema_version``. That version gate is **not** re-checked here: re-raising
it would double one refusal, and the block arrives already gated. Only the block *shape*
is this module's.

Dependency direction (design §17 Z40, EXTRACTION.md §3.5): the imports are exactly
:mod:`aidw.config` (``Issue``/``ERROR``, so a chain refusal renders through the same
formatter as every other config refusal) and :mod:`aidw.stage_registry` (``DEFAULTS``, so
``workflow:`` names a registry key). A **workflow module may not be imported** — the
workflows import the config/runner layer, so importing one would cycle — which is why the
four gate names are a deliberate second copy of the workflows' ``GATE``/``GATE_FIX_PR``
constants, pinned in ``tests/test_chain_registry.py`` against the real constants.

**Pure.** No I/O, no subprocess, no mutation of the declared config, no resolver: exit 4
(the engine's well-formed-token-with-an-absent-value case) is C4's, and ``--set``
coercion is C3.3's. Every violation is **one** ``Issue(ERROR, …)`` whose ``source`` is the
dotted path of the offending value, mirroring :func:`aidw.stage_registry.validate_stage_list`;
a chain with any issue is never returned shortened — :func:`load_chains` returns ``None``
for the whole mapping (the shape :func:`aidw.target_config.load_and_resolve` uses).

Three rules worth stating because a lenient validator is the tempting mistake:

* **A key belonging to another step type is refused, never ignored** (§3, requirement 3).
  ``args:``/``gates:`` on a ``gate`` or ``script`` step, ``gate:`` on a ``workflow`` step,
  and ``run:``/``cwd:``/``env:`` outside the ``script`` mapping are dead config a lenient
  loader would silently drop, so each is one issue on ``chains.<name>.steps[i].<field>``.
* **``gates`` and ``gate`` are different things** (§7.1/§7.2). A ``gate`` step's value is
  the chain's own free-form checkpoint name — ``gate: merge-check`` is valid — so no
  vocabulary or emptiness check is applied to it; only a ``workflow`` step's ``gates`` keys
  are checked, against :data:`GATE_NAMES`.
* **Token *shape* is a load-time rule** (§5.2, Z40): a malformed token, a token embedded in
  a larger literal, an undeclared ``$input``, a forward/self step reference and a
  ``workflow`` step's output key are all refused here, before a chain record or a worktree
  exists.

Boundaries deliberately left to later tasks: C3.2 validates ``args:`` **keys** against each
workflow's ``run()`` signature (this module takes the ``workflows`` seam and does not use
it); C3.3 parses/coerces ``--set`` values; C5.2 owns a ``script`` step's ``artifacts:`` map,
whose shape is accepted verbatim here; C5.3 owns ``gates`` **values** and the
protected-gate rule. The model and errors are reserved beyond that: ``ChainError`` /
``UnknownChainError`` / ``ChainFieldError`` are declared (the UI a downstream consumer
expects, mirroring ``stage_registry``'s hierarchy) and **none is raised in C3.1** — every
load-time violation is a returned ``Issue``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping, Protocol, Sequence

from aidw.config import ERROR, Issue
from aidw.stage_registry import DEFAULTS

# --------------------------------------------------------------------------- #
# Vocabulary — the closed sets of `docs/chain-contract.md` §§3–7
# --------------------------------------------------------------------------- #

#: A chain declares inputs and steps; every other key is refused (§3, §4.1).
CHAIN_KEYS: tuple[str, ...] = ("inputs", "steps")

#: The three hardcoded step types (§1, §3). A repo cannot declare a fourth.
STEP_TYPES: tuple[str, ...] = ("workflow", "gate", "script")

#: The per-type step allowlist (§§3.1–3.3). ``requires`` is common to all three (§6);
#: ``cwd`` belongs to the ``script`` step's inner mapping, never to the step itself.
STEP_KEYS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "workflow": ("id", "workflow", "args", "gates", "requires"),
        "gate": ("id", "gate", "requires"),
        "script": ("id", "script", "requires"),
    }
)

#: A ``script`` step's inner mapping (§3.3). ``artifacts`` is carried verbatim — its shape
#: is C5.2's — but it is a **known** key, so it is never refused as unknown.
SCRIPT_KEYS: tuple[str, ...] = ("run", "cwd", "env", "artifacts")

#: The three declared working directories (§3, §3.3), ``script`` steps only.
SCRIPT_CWDS: tuple[str, ...] = (
    "control_worktree",
    "task_worktree",
    "pr_worktree",
)

#: The environment names the toolkit owns (§3.3): a step that re-declares one would fight
#: the allowlist it runs inside, so the redeclaration is refused.
SCRIPT_ENV_RESERVED: tuple[str, ...] = (
    "AIDW_REPO_ROOT",
    "AIDW_STATE_DIR",
    "AIDW_SCRIPTS_DIR",
    "AIDW_RUN_ID",
)

#: A declared input's type set (§4.1). ``--set`` coercion is C3.3's.
INPUT_TYPES: tuple[str, ...] = ("string", "int", "bool", "path")

#: The four workflow gates a ``workflow`` step's ``gates`` policy may name (§7.2). The
#: deliberate second copy of the workflows' ``GATE``/``GATE_FIX_PR`` constants (they are
#: pinned against those constants in the module's tests); C5.3 owns the values and the
#: protected-gate rule.
GATE_NAMES: tuple[str, ...] = (
    "approve-task-prompt",
    "approve-implementation-pr",
    "approve-fix-pr",
    "approve-followups",
)

#: §6's two precondition outcomes; ``fail`` is the default.
ON_UNMET: tuple[str, ...] = ("fail", "end")

#: A ``requires:`` entry's only keys (§6, Z40): exactly one ``token:`` plus an optional
#: ``on_unmet:``. Any other key inside the entry is refused.
REQUIRES_KEYS: tuple[str, ...] = ("token", "on_unmet")

#: §5.4's built-in token table, as the closed set of bare names. A bare name outside it is
#: refused wherever a token is expected; resolution (and exit 4 for an absent value) is
#: C4.3's.
BUILTIN_TOKENS: tuple[str, ...] = (
    "task_worktree",
    "pr_worktree",
    "pr_number",
    "task_prompt",
    "review_followups",
)

#: One input's declared keys (§4.1). An input with no ``default`` is required.
INPUT_KEYS: tuple[str, ...] = ("type", "default")

_INPUT_PREFIX = "$input."
_STEP_MARKER = ".output."

#: Characters that make a purported token name an expression, a literal fragment or a
#: shell expansion rather than a name (§5.2 "never an expression").
_NOT_IN_A_NAME = frozenset("$<>|(){}+*,\"'` \t")

# --------------------------------------------------------------------------- #
# Errors — reserved: declared for downstream consumers, raised by none of C3.1
# --------------------------------------------------------------------------- #


class ChainError(ValueError):
    """A chain contract violation (the vocabulary's base refusal)."""


class UnknownChainError(ChainError):
    """No configured chain has that name."""


class ChainFieldError(ChainError):
    """A chain field is missing or unusable for an operation on it."""


# --------------------------------------------------------------------------- #
# The frozen models
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class ChainInput:
    """One declared chain input (§4.1): its type and — optionally — its default.

    ``required`` is ``True`` when the declaration carried no ``default`` key. Every
    declared default is type-checked against ``type`` before the model exists, so
    ``default is None`` and ``required`` never disagree.
    """

    name: str
    type: str
    default: Any = None
    required: bool = True


@dataclass(frozen=True)
class StepDefinition:
    """One ordered chain step, of exactly one of :data:`STEP_TYPES` (§3).

    Only the field(s) its type owns are populated — ``workflow`` names a
    ``stage_registry.DEFAULTS`` key, ``gate`` carries the chain's own free-form checkpoint
    name (§7.1), ``script`` carries the declared mapping (§3.3) — because a key belonging
    to another type was refused at load rather than stored. ``args``, ``gates``,
    ``script`` and the ``requires`` entries are read-only views of the declared values, so
    a consumer cannot mutate what was loaded.
    """

    id: str
    type: str
    workflow: str | None = None
    gate: str | None = None
    args: Mapping[str, Any] = field(
        default_factory=lambda: MappingProxyType({})
    )
    gates: Mapping[str, Any] = field(
        default_factory=lambda: MappingProxyType({})
    )
    script: Mapping[str, Any] | None = None
    requires: tuple[Mapping[str, Any], ...] = ()


@dataclass(frozen=True)
class ChainDefinition:
    """One declared chain: its name, its typed inputs and its ordered steps (§3, §4.1)."""

    name: str
    inputs: Mapping[str, ChainInput] = field(
        default_factory=lambda: MappingProxyType({})
    )
    steps: tuple[StepDefinition, ...] = ()


class _HasChains(Protocol):
    """The one attribute :func:`load_chains` reads from the target config.

    A structural protocol rather than ``aidw.target_config.TargetConfig`` so this module
    imports no target-config module (the direction ``target_config``'s own docstring
    fixes) and so a code-built stand-in is accepted.
    """

    chains: Any


# --------------------------------------------------------------------------- #
# Helpers — wording and small shape predicates
# --------------------------------------------------------------------------- #


def _kind(value: Any) -> str:
    """The value's kind for a message (``null``, ``str``, ``dict``, …)."""
    if value is None:
        return "null"
    return type(value).__name__


def _format(names: Sequence[str]) -> str:
    """A closed set for a message: ``"`a`, `b`"``."""
    return ", ".join(f"`{name}`" for name in names)


def _is_name(text: str) -> bool:
    """Whether ``text`` can be one half of a token — never an expression (§5.2)."""
    return bool(text) and not (set(text) & _NOT_IN_A_NAME)


def _looks_like_token(value: str) -> bool:
    """Whether an ``args:`` value is *trying* to be a token rather than a literal (§5.2).

    A workflow argument may be a plain literal (``main``, ``5``, ``true``), so a string
    with no token marker is a literal and is not inspected. A string carrying ``$`` or
    ``.output.`` — or matching a built-in name — is a token attempt, and then it must be
    one whole, well-formed token: an embedded or expression-shaped one is refused.
    """
    return "$" in value or _STEP_MARKER in value or value in BUILTIN_TOKENS


def _token_form(value: str) -> tuple[str, ...] | None:
    """Classify a value as one of §5.1's three forms, or ``None`` when it is not a token.

    * ``("builtin", name)`` — a bare name in :data:`BUILTIN_TOKENS` (§5.4);
    * ``("input", name)`` — ``$input.<name>``, atomic and name-shaped;
    * ``("step", step_id, key)`` — ``<step>.output.<key>``, atomic and name-shaped.

    Anything else (an embedded token, ``${…}``, a call, an operator, a bare word outside
    the built-in set) is not a token: §5.2's atomic and never-an-expression rules.
    """
    if value in BUILTIN_TOKENS:
        return ("builtin", value)
    if value.startswith(_INPUT_PREFIX):
        name = value[len(_INPUT_PREFIX) :]
        return ("input", name) if _is_name(name) else None
    if _STEP_MARKER in value:
        step_id, _, key = value.partition(_STEP_MARKER)
        if _STEP_MARKER in key or not _is_name(step_id) or not _is_name(key):
            return None
        return ("step", step_id, key)
    return None


def _matches_input_type(declared: str, value: Any) -> bool:
    """Whether ``value`` is a legal ``default`` for an input of type ``declared`` (§4.1).

    ``bool`` is excluded from ``int`` explicitly: ``isinstance(True, int)`` is ``True`` in
    Python, and a chain that typed an input ``int`` must not silently accept a boolean.
    """
    if declared == "string":
        return isinstance(value, str)
    if declared == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if declared == "bool":
        return isinstance(value, bool)
    if declared == "path":
        return isinstance(value, str)
    return False


def _view(raw: Mapping[Any, Any]) -> Mapping[str, Any]:
    """A read-only copy of a declared mapping (fresh container, keys stringified)."""
    return MappingProxyType({str(key): value for key, value in raw.items()})


# --------------------------------------------------------------------------- #
# The loader
# --------------------------------------------------------------------------- #


def load_chains(
    config: _HasChains, *, workflows: Mapping[str, Any]
) -> tuple[dict[str, ChainDefinition] | None, list[Issue]]:
    """Validate the declared ``chains:`` block; fail closed on any violation (07-C3.1).

    ``config`` is the :class:`aidw.target_config.TargetConfig`; the block is read from
    ``config.chains`` **as the loader carried it** (Z38: verbatim, no shape validation, no
    defaults, no resolution) and the ``chains:``-requires-``schema_version: 2`` gate is
    *not* re-checked — that refusal is the loader's and re-raising it here would double it.

    ``workflows`` is the caller-injected seam C3.2 consumes for ``inspect.signature``:
    C3.1 accepts it and does not use it, so C3.2 adds signature validation without moving
    this signature's callers.

    Returns ``(chains, [])`` — a name → :class:`ChainDefinition` mapping, ``{}`` when the
    config declares no chains (``None``/absent is the ordinary "no chains" state) — or
    ``(None, issues)`` when any :class:`Issue` was found, mirroring
    :func:`aidw.target_config.load_and_resolve`'s ``(None, issues)`` fail-closed pair. One
    violation is one issue, and a chain with an issue is never returned shortened.

    Pure: the declared mapping is only read (never mutated), nothing is imported from a
    workflow or target-config module, and no filesystem or process is touched.
    """
    declared = config.chains
    issues: list[Issue] = []
    if declared is None:
        # Absent or bare `chains:`: a normal "no chains declared" state, not a warning
        # (C3.4's contract). There is nothing to validate.
        return {}, issues
    if not isinstance(declared, Mapping):
        issues.append(
            Issue(
                ERROR,
                "chains",
                f"`chains` must be a mapping of chain name to definition, "
                f"got {_kind(declared)}",
            )
        )
        return None, issues

    chains: dict[str, ChainDefinition] = {}
    for key, raw_chain in declared.items():
        if not isinstance(key, str):
            # The mapping is `dict[str, ChainDefinition]`: a non-string name would make
            # the declared contract's own key type untruthful, so it is refused once.
            issues.append(
                Issue(
                    ERROR,
                    "chains",
                    f"a chain name must be a string, got {_kind(key)}",
                )
            )
            continue
        chain, chain_issues = _parse_chain(key, raw_chain)
        issues.extend(chain_issues)
        if chain is not None:
            chains[key] = chain

    if issues:
        return None, issues
    return chains, issues


def _parse_chain(name: str, raw: Any) -> tuple[ChainDefinition | None, list[Issue]]:
    """One chain: its key set, its inputs and its steps (§3, §4.1)."""
    source = f"chains.{name}"
    issues: list[Issue] = []
    if not isinstance(raw, Mapping):
        issues.append(
            Issue(
                ERROR,
                source,
                f"`{source}` must be a mapping with `inputs`/`steps`, got {_kind(raw)}",
            )
        )
        return None, issues

    for key in raw:
        if str(key) not in CHAIN_KEYS:
            issues.append(Issue(ERROR, source, f"unknown key `{source}.{key}`"))

    inputs = _parse_inputs(name, raw.get("inputs"), issues)
    steps = _parse_steps(name, raw.get("steps"), inputs, issues)
    if issues:
        return None, issues
    return ChainDefinition(name=name, inputs=inputs, steps=steps), issues


def _parse_inputs(
    chain: str, raw: Any, issues: list[Issue]
) -> Mapping[str, ChainInput]:
    """``inputs:`` — a map of name to ``{type, default}`` with the default type-checked."""
    source = f"chains.{chain}.inputs"
    if raw is None:
        return MappingProxyType({})
    if not isinstance(raw, Mapping):
        issues.append(
            Issue(
                ERROR,
                source,
                f"`{source}` must be a mapping of input name to "
                f"`{{type, default}}`, got {_kind(raw)}",
            )
        )
        return MappingProxyType({})

    declared: dict[str, ChainInput] = {}
    for key, entry in raw.items():
        name = str(key)
        path = f"{source}.{name}"
        if not isinstance(entry, Mapping):
            issues.append(
                Issue(
                    ERROR,
                    path,
                    f"`{path}` must be a mapping with `type` and an optional "
                    f"`default`, got {_kind(entry)}",
                )
            )
            continue
        for entry_key in entry:
            if str(entry_key) not in INPUT_KEYS:
                issues.append(
                    Issue(ERROR, path, f"unknown key `{path}.{entry_key}`")
                )
        declared_type = entry.get("type")
        if not isinstance(declared_type, str) or declared_type not in INPUT_TYPES:
            issues.append(
                Issue(
                    ERROR,
                    path,
                    f"`{path}.type` must be one of {_format(INPUT_TYPES)}, "
                    f"got {declared_type!r}",
                )
            )
            continue
        has_default = "default" in entry
        default = entry.get("default")
        if has_default and not _matches_input_type(declared_type, default):
            issues.append(
                Issue(
                    ERROR,
                    path,
                    f"`{path}.default` must be a `{declared_type}`, got {default!r}",
                )
            )
            continue
        declared[name] = ChainInput(
            name=name,
            type=declared_type,
            default=default if has_default else None,
            required=not has_default,
        )
    return MappingProxyType(declared)


def _parse_steps(
    chain: str,
    raw: Any,
    inputs: Mapping[str, ChainInput],
    issues: list[Issue],
) -> tuple[StepDefinition, ...]:
    """``steps:`` — an ordered list of exactly-one-type steps, then their tokens (§3, §5)."""
    source = f"chains.{chain}.steps"
    if raw is None:
        return ()
    if not isinstance(raw, list):
        issues.append(
            Issue(
                ERROR,
                source,
                f"`{source}` must be a list of steps, got {_kind(raw)}",
            )
        )
        return ()

    records: list[StepDefinition | None] = []
    first_seen: dict[str, int] = {}
    for index, entry in enumerate(raw):
        step = _parse_step(chain, index, entry, first_seen, issues)
        records.append(step)

    _check_step_tokens(chain, records, inputs, issues)
    return tuple(step for step in records if step is not None)


def _parse_step(
    chain: str,
    index: int,
    entry: Any,
    first_seen: dict[str, int],
    issues: list[Issue],
) -> StepDefinition | None:
    """One step's type, id, per-type key set and per-type values (§§3.1–3.3, §6)."""
    source = f"chains.{chain}.steps[{index}]"
    if not isinstance(entry, Mapping):
        issues.append(
            Issue(ERROR, source, f"`{source}` must be a mapping, got {_kind(entry)}")
        )
        return None

    step_id = entry.get("id")
    if not isinstance(step_id, str) or not step_id:
        issues.append(
            Issue(
                ERROR,
                f"{source}.id",
                f"`{source}.id` must be a non-empty string, got {step_id!r}",
            )
        )
    elif step_id in first_seen:
        issues.append(
            Issue(
                ERROR,
                f"{source}.id",
                f"step id `{step_id}` is declared more than once in "
                f"`chains.{chain}` (first at steps[{first_seen[step_id]}])",
            )
        )
    else:
        first_seen[step_id] = index

    step_type = _step_type(entry, source, issues)
    if step_type is None:
        return None

    allowed = STEP_KEYS[step_type]
    for key in entry:
        if str(key) not in allowed:
            issues.append(
                Issue(
                    ERROR,
                    f"{source}.{key}",
                    f"unknown key `{source}.{key}` for a `{step_type}` step; a "
                    f"`{step_type}` step declares only {_format(allowed)}",
                )
            )

    workflow = gate = None
    args: Mapping[str, Any] = MappingProxyType({})
    gates: Mapping[str, Any] = MappingProxyType({})
    script: Mapping[str, Any] | None = None
    if step_type == "workflow":
        workflow = _parse_workflow(entry, source, issues)
        args = _parse_args(entry, source, issues)
        gates = _parse_gates(entry, source, issues)
    elif step_type == "gate":
        gate = _parse_gate(entry, source, issues)
    else:
        script = _parse_script(entry, source, issues)
    requires = _parse_requires(entry, source, issues)

    if not isinstance(step_id, str) or not step_id:
        return None
    return StepDefinition(
        id=step_id,
        type=step_type,
        workflow=workflow,
        gate=gate,
        args=args,
        gates=gates,
        script=script,
        requires=requires,
    )


def _step_type(entry: Mapping[Any, Any], source: str, issues: list[Issue]) -> str | None:
    """Exactly one of ``workflow``/``gate``/``script`` (§3), by key presence.

    A step declaring **none** is one issue on the step's own path. A step declaring more
    than one is refused on the field of every discriminator after the first (§3's trap: a
    key belonging to another step type is *never* silently ignored) and nothing else
    about that step is then checked — its type is ambiguous, so no per-type allowlist or
    value rule has a meaning to apply. The **first declarator wins** because the declared
    order is the author's: ``script:`` plus a later ``gate:`` is a script step with an
    extra key, reported on ``…steps[i].gate``.
    """
    discriminators = [str(key) for key in entry if str(key) in STEP_TYPES]
    if not discriminators:
        issues.append(
            Issue(
                ERROR,
                source,
                f"`{source}` declares none of {_format(STEP_TYPES)}; exactly one is "
                f"required",
            )
        )
        return None
    for extra in discriminators[1:]:
        issues.append(
            Issue(
                ERROR,
                f"{source}.{extra}",
                f"`{source}` declares more than one step type; `{extra}` belongs to "
                f"another step type than `{discriminators[0]}`, and exactly one of "
                f"{_format(STEP_TYPES)} is required",
            )
        )
    return None if len(discriminators) > 1 else discriminators[0]


def _parse_workflow(
    entry: Mapping[Any, Any], source: str, issues: list[Issue]
) -> str | None:
    """``workflow:`` names a key of ``stage_registry.DEFAULTS`` (§3.1)."""
    name = entry.get("workflow")
    if isinstance(name, str) and name in DEFAULTS:
        return name
    hint = (
        " — the registry key is `approve`, not the command spelling "
        "`approve-followups`"
        if name == "approve-followups"
        else ""
    )
    issues.append(
        Issue(
            ERROR,
            f"{source}.workflow",
            f"`{source}.workflow` must name a registered workflow "
            f"({_format(sorted(DEFAULTS))}), got {name!r}{hint}",
        )
    )
    return None


def _parse_args(
    entry: Mapping[Any, Any], source: str, issues: list[Issue]
) -> Mapping[str, Any]:
    """``args:`` is a mapping of a workflow's keyword arguments (§3.1, §4.2).

    Only the *values* are this task's business (as tokens, §5); the **keys** are validated
    against the workflow's ``run()`` signature by C3.2, so an unknown keyword is not a
    C3.1 issue.
    """
    if "args" not in entry:
        return MappingProxyType({})
    raw = entry.get("args")
    if not isinstance(raw, Mapping):
        issues.append(
            Issue(
                ERROR,
                f"{source}.args",
                f"`{source}.args` must be a mapping of workflow keyword arguments, "
                f"got {_kind(raw)}",
            )
        )
        return MappingProxyType({})
    return _view(raw)


def _parse_gates(
    entry: Mapping[Any, Any], source: str, issues: list[Issue]
) -> Mapping[str, Any]:
    """``gates:`` names only the four workflow gates (§7.2); values are C5.3's."""
    if "gates" not in entry:
        return MappingProxyType({})
    raw = entry.get("gates")
    if not isinstance(raw, Mapping):
        issues.append(
            Issue(
                ERROR,
                f"{source}.gates",
                f"`{source}.gates` must be a mapping of gate name to policy, "
                f"got {_kind(raw)}",
            )
        )
        return MappingProxyType({})
    for key in raw:
        if str(key) not in GATE_NAMES:
            issues.append(
                Issue(
                    ERROR,
                    f"{source}.gates",
                    f"unknown gate `{key}` in `{source}.gates`; the four workflow "
                    f"gates are {_format(GATE_NAMES)}",
                )
            )
    return _view(raw)


def _parse_gate(
    entry: Mapping[Any, Any], source: str, issues: list[Issue]
) -> str | None:
    """``gate:`` is the chain's own free-form checkpoint name (§7.1).

    No vocabulary and no emptiness check: the four workflow gates are **not** addressable
    here (``gate: merge-check`` is the valid shape), and the only check applied is that a
    declared checkpoint name is a string — a value no printer could render as a name is a
    shape error, not a policy one.
    """
    gate = entry.get("gate")
    if isinstance(gate, str):
        return gate
    issues.append(
        Issue(
            ERROR,
            f"{source}.gate",
            f"`{source}.gate` must be a string checkpoint name, got {_kind(gate)}",
        )
    )
    return None


def _parse_script(
    entry: Mapping[Any, Any], source: str, issues: list[Issue]
) -> Mapping[str, Any] | None:
    """A ``script`` step's inner mapping: ``run``/``cwd``/``env``/``artifacts`` (§3.3).

    ``artifacts`` is deliberately accepted verbatim and never validated: C5.2 owns the
    script artifact contract. Issue sources keep the ``steps[i].<field>`` shape the
    contract prints for a script step's env (``§3.3``'s
    ``chains.<chain>.steps[i].env``).
    """
    raw = entry.get("script")
    if not isinstance(raw, Mapping):
        issues.append(
            Issue(
                ERROR,
                f"{source}.script",
                f"`{source}.script` must be a mapping with "
                f"{_format(SCRIPT_KEYS)}, got {_kind(raw)}",
            )
        )
        return None
    for key in raw:
        if str(key) not in SCRIPT_KEYS:
            issues.append(
                Issue(
                    ERROR,
                    f"{source}.script",
                    f"unknown key `{source}.script.{key}`; a `script` step declares "
                    f"only {_format(SCRIPT_KEYS)}",
                )
            )

    run = raw.get("run")
    if not (
        isinstance(run, list)
        and run
        and all(isinstance(item, str) for item in run)
    ):
        issues.append(
            Issue(
                ERROR,
                f"{source}.run",
                f"`{source}.run` must be a non-empty list of strings (an argv, never "
                f"a shell string), got {run!r}",
            )
        )

    if "cwd" in raw:
        cwd = raw.get("cwd")
        if not isinstance(cwd, str) or cwd not in SCRIPT_CWDS:
            issues.append(
                Issue(
                    ERROR,
                    f"{source}.cwd",
                    f"`{source}.cwd` must be one of {_format(SCRIPT_CWDS)}, "
                    f"got {cwd!r}",
                )
            )

    if "env" in raw:
        _check_script_env(raw.get("env"), f"{source}.env", issues)

    return _view(raw)


def _check_script_env(raw: Any, source: str, issues: list[Issue]) -> None:
    """``env:`` is an allowlisted map of literal strings (§3.3, Z40).

    One issue each for a non-mapping, a non-string name or value, a redeclared reserved
    ``AIDW_*`` name, and a value written like a token: the environment is a closed
    allowlist, so a token there would read repo state into it.
    """
    if not isinstance(raw, Mapping):
        issues.append(
            Issue(
                ERROR,
                source,
                f"`{source}` must be a mapping of environment name to literal "
                f"string, got {_kind(raw)}",
            )
        )
        return
    for key, value in raw.items():
        name = str(key)
        if not isinstance(key, str) or not key:
            issues.append(
                Issue(
                    ERROR,
                    source,
                    f"`{source}` has a non-string environment name ({key!r})",
                )
            )
            continue
        if key in SCRIPT_ENV_RESERVED:
            issues.append(
                Issue(
                    ERROR,
                    source,
                    f"`{source}.{name}` re-declares the reserved environment name "
                    f"`{key}`; the toolkit owns {_format(SCRIPT_ENV_RESERVED)}",
                )
            )
        if not isinstance(value, str):
            issues.append(
                Issue(
                    ERROR,
                    source,
                    f"`{source}.{name}` must be a literal string, "
                    f"got {_kind(value)}",
                )
            )
        elif _looks_like_token(value):
            issues.append(
                Issue(
                    ERROR,
                    source,
                    f"`{source}.{name}` declares a token (`{value}`); a `script` "
                    f"step's environment value is a literal string, never a token",
                )
            )


def _parse_requires(
    entry: Mapping[Any, Any], source: str, issues: list[Issue]
) -> tuple[Mapping[str, Any], ...]:
    """``requires:`` is a list of ``{token, on_unmet}`` mappings (§6, Z40)."""
    if "requires" not in entry:
        return ()
    raw = entry.get("requires")
    if not isinstance(raw, list):
        issues.append(
            Issue(
                ERROR,
                f"{source}.requires",
                f"`{source}.requires` must be a list of mappings, got {_kind(raw)}",
            )
        )
        return ()

    entries: list[Mapping[str, Any]] = []
    for index, item in enumerate(raw):
        path = f"{source}.requires[{index}]"
        if not isinstance(item, Mapping):
            issues.append(
                Issue(
                    ERROR,
                    path,
                    f"`{path}` must be a mapping with `token` and an optional "
                    f"`on_unmet`, got {_kind(item)}",
                )
            )
            continue
        for key in item:
            if str(key) not in REQUIRES_KEYS:
                issues.append(
                    Issue(
                        ERROR,
                        path,
                        f"unknown key `{path}.{key}`; a precondition entry "
                        f"declares only {_format(REQUIRES_KEYS)}",
                    )
                )
        if "token" not in item:
            issues.append(
                Issue(
                    ERROR,
                    path,
                    f"`{path}` declares no `token`; a precondition entry carries "
                    f"exactly one",
                )
            )
        if "on_unmet" in item and item.get("on_unmet") not in ON_UNMET:
            issues.append(
                Issue(
                    ERROR,
                    path,
                    f"`{path}.on_unmet` must be one of {_format(ON_UNMET)}, "
                    f"got {item.get('on_unmet')!r}",
                )
            )
        entries.append(_view(item))
    return tuple(entries)


# --------------------------------------------------------------------------- #
# Token shape (§5.1–§5.3) — a load-time rule, never a resolver
# --------------------------------------------------------------------------- #


def _check_step_tokens(
    chain: str,
    records: Sequence[StepDefinition | None],
    inputs: Mapping[str, ChainInput],
    issues: list[Issue],
) -> None:
    """Validate every token in each step's ``args`` values and ``requires`` entries (§5).

    The rule that needs the whole chain is **earlier steps only** (§5.2): a step's tokens
    may name a step declared at a lower index in the same chain, so the producers are
    accumulated as the list is walked. A producer's *type* then decides the key rule of
    §5.3 — only a ``script`` step declares output keys today.

    The declared step list is complete (and its ids unique, where they are valid) before
    this runs, so an unknown id and a forward/self reference are told apart by name.
    """
    all_ids = {step.id for step in records if step is not None}
    producers: dict[str, str] = {}
    for index, step in enumerate(records):
        if step is None:
            continue
        source = f"chains.{chain}.steps[{index}]"
        for key, value in step.args.items():
            if isinstance(value, str) and _looks_like_token(value):
                _check_token(
                    f"`{source}.args.{key}`",
                    value=value,
                    inputs=inputs,
                    producers=producers,
                    all_ids=all_ids,
                    source=f"{source}.args",
                    issues=issues,
                )
        for position, item in enumerate(step.requires):
            if "token" not in item:
                continue
            _check_token(
                f"`{source}.requires[{position}].token`",
                value=item.get("token"),
                inputs=inputs,
                producers=producers,
                all_ids=all_ids,
                source=f"{source}.requires[{position}]",
                issues=issues,
            )
        producers[step.id] = step.type


def _check_token(
    where: str,
    *,
    value: Any,
    inputs: Mapping[str, ChainInput],
    producers: Mapping[str, str],
    all_ids: set[str],
    source: str,
    issues: list[Issue],
) -> None:
    """One token value: its form (§5.1), its resolvability and its producer (§§5.2–5.3).

    ``where`` names the declaring field for the message, ``source`` is the dotted issue
    path (the step's ``args``/``requires[j]`` path, never a position inside a literal), and
    ``producers`` maps the **earlier** steps' ids to their types. Exit 4 (a well-formed
    token whose value is absent) is deliberately not this function's: shape is load-time,
    resolution is the engine's.
    """
    if not isinstance(value, str):
        issues.append(
            Issue(
                ERROR,
                source,
                f"{where} must be a token string, got {_kind(value)}",
            )
        )
        return
    form = _token_form(value)
    if form is None:
        issues.append(
            Issue(
                ERROR,
                source,
                f"{where} (`{value}`) is not a token: the whole value must be one "
                f"`$input.<name>`, `<step>.output.<key>` or a built-in "
                f"({_format(BUILTIN_TOKENS)}) — never an expression and never a token "
                f"inside a larger literal",
            )
        )
        return
    if form[0] == "builtin":
        return
    if form[0] == "input":
        name = form[1]
        if name not in inputs:
            issues.append(
                Issue(
                    ERROR,
                    source,
                    f"{where} (`{value}`) names input `{name}`, which the chain's "
                    f"`inputs` block does not declare",
                )
            )
        return
    step_id, key = form[1], form[2]
    if step_id not in all_ids:
        issues.append(
            Issue(
                ERROR,
                source,
                f"{where} (`{value}`) names unknown step `{step_id}`",
            )
        )
        return
    if step_id not in producers:
        issues.append(
            Issue(
                ERROR,
                source,
                f"{where} (`{value}`) names step `{step_id}`, which is not declared "
                f"before this step (a forward reference or a self reference is "
                f"refused: a chain is ordered and acyclic)",
            )
        )
        return
    produced_by = producers[step_id]
    if produced_by == "workflow":
        issues.append(
            Issue(
                ERROR,
                source,
                f"{where} (`{value}`) names the output of `workflow` step "
                f"`{step_id}`; a `workflow` step's output keys are not defined yet "
                f"(docs/chain-contract.md §5.3)",
            )
        )
        return
    if produced_by == "gate":
        issues.append(
            Issue(
                ERROR,
                source,
                f"{where} (`{value}`) names the output of `gate` step `{step_id}`; "
                f"only a `script` step declares output keys "
                f"(docs/chain-contract.md §5.3)",
            )
        )
    # A `script` step's declared `artifacts` are the only fixed output keys (§5.3). Key
    # membership against that map is the script contract's (C5.2), so it is not checked
    # here: `artifacts` is carried verbatim and its shape is C5.2's.
