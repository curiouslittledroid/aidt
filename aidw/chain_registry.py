"""The declared chain vocabulary, its fail-closed validator and --set coercion.

The three tasks share one file because all three are statements about the same ``chains:``
vocabulary: 07-C3.1 built the validator, 07-C3.2 the ``args:``/signature rule, and 07-C3.3
the typed ``--set`` coercion at the end of this docstring.

This module is the *shape* half of the chain layer: it turns the declared ``chains:``
block of a target config into frozen :class:`ChainDefinition` models, or into the one
``Issue`` per violation that makes a caller print :func:`aidw.config.format_issues` and
stop at exit 2. It implements docs/specs/04-workflows.md §8.6, docs/specs/06-configuration.md §12.1 and §17 Z38/Z40 (the rules Z41 records the
implementation of) against
``docs/specs/chain-contract.md`` §§3–7.3 — the step types and their per-type key allowlists
(§3), typed inputs (§4.1), the three token forms and their shape rules (§5.1–§5.4),
preconditions (§6), the closed set of four workflow gate names with their three policy
values (§7.2) and the protected-gate rule enforced at load (§7.3) — and, since 07-C3.2,
§4.2's rule that every ``args:`` key is validated against the workflow's real ``run()``
signature (docs/specs/08-decisions.md §17 Z42).

**The ``args:`` key set is derived, never curated** (§4.2, docs/specs/08-decisions.md §17 Z42): a ``workflow``
step's every ``args:`` key must be a keyword parameter of that workflow's ``run()`` minus
:data:`ENGINE_SUPPLIED` — the nine names the engine assigns (the three roots, the four gate
parameters, ``dry_run`` and ``stream``). :func:`_accepted_args` is the one function that
calls ``inspect.signature``, so no call site re-derives the subtraction: a workflow whose
signature grows a parameter is settable by a chain the same day, and one that grows a
*caller-supplied* parameter fails this module's hand-calculated pin test rather than
silently exposing it to config. The five workflow modules arrive through the injected
``workflows`` mapping (importing one would cycle: the workflows import the config/runner
layer), and a name the registry declares but the mapping omits is a caller bug —
:class:`ChainFieldError`, raised eagerly, never an ``Issue``.

**Why the shape is here and not in the loader.** ``aidw/target_config.py`` carries the
declared ``chains:`` value **verbatim** (Z38: it is a declared-only field, absent from
``resolve_config``/``ResolvedConfig``, so ``aidw config show`` and ``config_hash`` do not
move) and refuses a file that declares ``chains:`` — or, since 07-C3.4, the v2-only
``allow_unattended_gates`` lever — below ``schema_version: 2`` in
``_check_schema_version_gated_keys``. That version gate is **not** re-checked here:
re-raising it would double one refusal, and the block arrives already gated. Only the block
*shape* is this module's.

Dependency direction (docs/specs/08-decisions.md §17 Z40, EXTRACTION.md §3.5): the non-stdlib imports are
exactly :mod:`aidw.config` (``Issue``/``ERROR``, so a chain refusal renders through the
same formatter as every other config refusal) and :mod:`aidw.stage_registry` (``DEFAULTS``,
so ``workflow:`` names a registry key); the only standard-library addition C3.2 makes is
``inspect`` (the signature seam requirement 1 names), pinned by test. A **workflow module
may not be imported** — the workflows import the config/runner layer, so importing one
would cycle — which is why the four gate names are a deliberate second copy of the
workflows' ``GATE``/``GATE_FIX_PR`` constants, pinned in ``tests/test_chain_registry.py``
against the real constants.

**Pure.** No I/O, no subprocess, no mutation of the declared config, no resolver: exit 4
(the engine's well-formed-token-with-an-absent-value case) is C4's. :func:`coerce_input`
is 07-C3.3's half of ``--set`` — it turns one command-line string into the declared type and
does nothing else: resolving a ``path`` value against the control worktree and checking
that it exists need ``aidw.cli``'s ``_roots()``, so they are the CLI's (the split
requirement 5 of 07-C3.3 fixes). Every violation is **one** ``Issue(ERROR, …)`` whose
``source`` is the dotted path of the offending value, mirroring
:func:`aidw.stage_registry.validate_stage_list`;
a chain with any issue is never returned shortened — :func:`load_chains` returns ``None``
for the whole mapping (the shape :func:`aidw.target_config.load_and_resolve` uses).

Three rules worth stating because a lenient validator is the tempting mistake:

* **A key belonging to another step type is refused, never ignored** (§3, requirement 3).
  ``args:``/``gates:`` on a ``gate`` or ``script`` step, ``gate:`` on a ``workflow`` step,
  and ``run:``/``cwd:``/``env:`` outside the ``script`` mapping are dead config a lenient
  loader would silently drop, so each is one issue on ``chains.<name>.steps[i].<field>``.
* **``gates`` and ``gate`` are different things** (§7.1/§7.2). A ``gate`` step's value is
  the chain's own free-form checkpoint name — ``gate: merge-check`` is valid — so no
  vocabulary or emptiness check is applied to it; only a ``workflow`` step's ``gates``
  **keys and values** are checked, against :data:`GATE_NAMES` and :data:`GATE_POLICIES`.
  An ``approve`` on one of the three protected gates is then refused **here, at load**
  (§7.3, docs/specs/08-decisions.md §17 Z34/Z48) unless the config declares the repo-wide
  ``allow_unattended_gates: true`` lever: the engine receives an already-validated
  definition, so an engine-side check would run after the chain record existed.
* **Token *shape* is a load-time rule** (§5.2, Z40): a malformed token, a token embedded in
  a larger literal, an undeclared ``$input``, a forward/self step reference and a
  ``workflow`` step's output key are all refused here, before a chain record or a worktree
  exists.

Boundaries deliberately left to later tasks: C3.2 validates ``args:`` **keys** only (never
resolves their values — exit 4 is the engine's, C4.2/C4.3); C3.3 owns the ``--set`` string
only, never its ``path`` resolution; C5.2 owns a ``script`` step's ``artifacts:`` map, whose
shape is accepted verbatim here. 07-C5.3 is no longer a boundary: this module validates
``gates`` **values** and enforces the protected-gate rule, through the one predicate
07-C3.4 provided here (:func:`approved_protected_gates`), so the loader's refusal and
``aidw doctor``'s WARN cannot drift.
The error hierarchy is mirrored from ``stage_registry``'s: every *config* violation is a
returned ``Issue``, and the raise sites are :func:`_workflow_run`'s missing-mapping entry —
a caller contract violation, not config a repo could fix — and :func:`coerce_input`'s
unparseable value, which ``aidw.cli`` renders as the exit-2 ``--set`` refusal. Z41 reserves
:class:`UnknownChainError` and names 07-C3.3 as its first raise site: the CLI raises it for
a ``<chain>`` that is neither legacy nor declared.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping, Protocol, Sequence

from aidw.config import ERROR, Issue
from aidw.stage_registry import DEFAULTS

# --------------------------------------------------------------------------- #
# Vocabulary — the closed sets of `docs/specs/chain-contract.md` §§3–7
# --------------------------------------------------------------------------- #

#: A chain declares inputs and steps; every other key is refused (§3, §4.1).
CHAIN_KEYS: tuple[str, ...] = ("inputs", "steps")

#: The three hardcoded step types (§1, §3). A repo cannot declare a fourth.
STEP_TYPES: tuple[str, ...] = ("workflow", "gate", "script")

#: Registry names that are deliberately **not** chain-dispatchable, with the reason the
#: load-time refusal prints (07-C8.4, docs/specs/04-workflows.md §8.8, docs/specs/chain-contract.md
#: §3.1). ``stage_registry.DEFAULTS`` names six workflows and a chain may dispatch five: the
#: planning preflight opens a PR a human reviews and merges **before** the task runs, and a
#: chain holds no step that waits for a merge, so a ``preflight`` step could only produce a
#: guaranteed exit 2 at the next step. Refusing it here — an ``Issue`` on the step's
#: ``workflow`` key, exit 2 at load — is what keeps ``aidw.chain_wiring.WORKFLOWS`` a
#: five-key map without the name becoming an unattributable caller bug.
NON_CHAIN_WORKFLOWS: Mapping[str, str] = MappingProxyType(
    {
        "preflight": (
            "the planning preflight opens a PR a human reviews and merges before the task "
            "runs, and a chain holds no step that waits for a merge, so a `preflight` step "
            "could only produce a guaranteed exit 2 at the next step "
            "(docs/specs/04-workflows.md §8.8)"
        )
    }
)

#: The per-type step allowlist (§§3.1–3.3). ``requires`` is common to all three (§6);
#: ``cwd`` belongs to the ``script`` step's inner mapping, never to the step itself.
STEP_KEYS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "workflow": ("id", "workflow", "args", "gates", "requires"),
        "gate": ("id", "gate", "requires"),
        "script": ("id", "script", "requires"),
    }
)

#: A ``script`` step's inner mapping (§3.3). ``run`` and ``cwd`` are required; ``env`` is an
#: allowlisted map of literal strings and ``artifacts`` a map of name to a relative path
#: inside ``cwd`` (07-C5.2, docs/specs/08-decisions.md §17 Z57/Z58).
SCRIPT_KEYS: tuple[str, ...] = ("run", "cwd", "env", "artifacts")

#: §3.3's artifact **value** rule (docs/specs/08-decisions.md §17 Z57 (b)): a non-empty path that is not absolute
#: and carries no ``..`` component. This is the exact regex the JSON schema's ``artifacts``
#: node carries (``docs/specs/aidw-config.schema.json``), and both sides pin it against this
#: one string so the loader and the machine-readable contract cannot drift. The validator
#: itself cannot use :mod:`re` — this module's AST import set is pinned by Z51 (b)/Z52 — so
#: :func:`_is_artifact_path` implements the same predicate structurally; a test proves the two
#: agree on generated values.
ARTIFACT_PATH_PATTERN = r"^(?!/)(?!.*(^|/)\.\.(/|$)).+$"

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

#: A declared input's type set (§4.1). ``--set`` coercion is :func:`coerce_input`'s.
INPUT_TYPES: tuple[str, ...] = ("string", "int", "bool", "path")

#: The six strings a ``bool`` input accepts (§4.1: "``bool`` accepts
#: ``true``/``false``/``yes``/``no``/``1``/``0`` and refuses anything else"). The match is
#: **exact**, never case-folded: the rule says *exactly* these spellings, so ``TRUE`` and
#: ``Yes`` are refusals rather than a superset this module would have to keep in step with
#: the contract later. One table, so the accepted set and the coercion cannot drift.
BOOL_INPUT_VALUES: Mapping[str, bool] = MappingProxyType(
    {
        "true": True,
        "false": False,
        "yes": True,
        "no": False,
        "1": True,
        "0": False,
    }
)

#: The four workflow gates a ``workflow`` step's ``gates`` policy may name (§7.2). The
#: deliberate second copy of the workflows' ``GATE``/``GATE_FIX_PR`` constants (they are
#: pinned against those constants in the module's tests); 07-C5.3 checks the values
#: (:data:`GATE_POLICIES`) and enforces the protected-gate rule here, while
#: :data:`PROTECTED_GATE_NAMES` and :func:`approved_protected_gates` below stay 07-C3.4's
#: one shared predicate.
GATE_NAMES: tuple[str, ...] = (
    "approve-task-prompt",
    "approve-implementation-pr",
    "approve-fix-pr",
    "approve-followups",
)

#: The gates a chain may **not** auto-approve without the repo-wide
#: ``allow_unattended_gates: true`` lever (07-C3.4, ``docs/specs/chain-contract.md`` §7.3, design
#: §17 Z34/Z47): :data:`GATE_NAMES` minus ``approve-followups``, in the same order. Derived
#: once, so the predicate below, doctor's warning and C5.3's load-time refusal all agree
#: about which three gates are protected.
PROTECTED_GATE_NAMES: tuple[str, ...] = tuple(
    name for name in GATE_NAMES if name != "approve-followups"
)

#: The three values a ``gates:`` entry may carry (``docs/specs/chain-contract.md`` §7.2, 07-C5.3):
#: ``approve`` compiles into the workflow's ``skip_gates``, ``deny`` into ``deny_gates`` and
#: ``ask`` into neither (the workflow keeps its own `--yes`/interactive semantics). The match
#: is the **literal string**, never case-folded and never coerced, so ``true``, ``Approve``
#: or a nested mapping is one exit-2 issue rather than a policy.
GATE_POLICIES: tuple[str, ...] = ("approve", "deny", "ask")

#: The nine ``run()`` keyword parameters the **engine** assigns, never config (§4.2, Z42):
#: the three roots (resolved by the engine, and no §5.1 token form can produce a
#: ``TargetRepo``/``ToolkitPaths``/``WorkspacePaths``), the four gate parameters (compiled
#: from a step's ``gates:`` policy, §7.2) and the two mode/display flags (``--dry-run`` on
#: the chain, the global ``--verbose``). Excluded from every accepted set, so a chain that
#: names one is refused exactly like an unknown key — the exclusion is a subtraction, never
#: a per-workflow whitelist.
ENGINE_SUPPLIED: frozenset[str] = frozenset(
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

#: The engine-supplied subset that a step's ``gates:`` policy owns (§7.2, Z42): a refusal
#: naming one of these must point at the ``gates:`` key as the channel that may set it.
#: Refusal of a gate parameter a workflow does not declare stays the same one check — the
#: intersection ``ENGINE_SUPPLIED ∩ run()`` is realized by :func:`_accepted_args`'s
#: subtraction, so ``review`` (no ``skip_gates``/``deny_gates``/``gate_default``) needs no
#: special case.
GATE_PARAMETERS: frozenset[str] = frozenset(
    {"approve_all", "skip_gates", "deny_gates", "gate_default"}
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
    """No configured chain has that name.

    Z41 reserves the hierarchy and names 07-C3.3 as the first raise site: ``aidw run``
    raises it for a ``<chain>`` that is neither one of the legacy names nor a declared
    chain, and renders it as the exit-2 usage refusal (``docs/specs/chain-contract.md`` §10).
    """


class ChainFieldError(ChainError):
    """A chain field is missing or unusable for an operation on it.

    Raised for a caller contract violation (``load_chains``'s injected ``workflows``
    mapping omits a name the registry declares) and, since 07-C3.3, by
    :func:`coerce_input` for a ``--set`` value that does not parse as its declared type —
    an operator refusal the CLI renders at exit 2, never a config-block shape error.
    """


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
    """What :func:`load_chains` reads from the target config: the block and the lever.

    A structural protocol rather than ``aidw.target_config.TargetConfig`` so this module
    imports no target-config module (the direction ``target_config``'s own docstring
    fixes) and so a code-built stand-in is accepted. ``allow_unattended_gates`` is the
    repo-wide protected-gate lever (07-C3.4/07-C5.3, contract §7.3) and is read with
    :func:`getattr`, so a stand-in that carries no such attribute at all means *unset* —
    refuse — rather than raising ``AttributeError``.
    """

    chains: Any
    allow_unattended_gates: bool | None


# --------------------------------------------------------------------------- #
# Helpers — wording and small shape predicates
# --------------------------------------------------------------------------- #


def _accepted_args(run: Any) -> frozenset[str]:
    """The ``args:`` keys a workflow accepts: its ``run()`` keywords minus the engine's.

    Implements ``docs/specs/chain-contract.md`` §4.2 and docs/specs/08-decisions.md §17 Z42. The set is **derived, not
    curated**: every keyword the workflow declares is settable by a chain unless the caller
    owns it (:data:`ENGINE_SUPPLIED`), so a signature that grows a caller-supplied parameter
    is caught by the module's hand-calculated pin test rather than silently exposed. This is
    the **only** function that calls :func:`inspect.signature`, so no call site re-derives
    the subtraction.
    """
    return frozenset(inspect.signature(run).parameters) - ENGINE_SUPPLIED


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


def _is_artifact_path(value: Any) -> bool:
    r"""Whether ``value`` is §3.3's artifact value: non-empty, relative, no ``..`` component.

    The structural equivalent of :data:`ARTIFACT_PATH_PATTERN`
    (``^(?!/)(?!.*(^|/)\.\.(/|$)).+$``), written out because this module may not import
    :mod:`re` (its AST import set is pinned, Z51 (b)/Z52). The pattern's ``.`` matches every
    character except a newline, so the predicate refuses a value containing ``\n`` too —
    the one gap review follow-up #230 found, where ``a\nb`` passed here but failed the
    pattern both sides are pinned to. ``Path.joinpath`` semantics are deliberately **not**
    used anywhere for an artifact: an absolute value would silently replace ``cwd`` and a
    ``..`` component would escape it, so both are config defects rather than paths to
    resolve (Z57 (b)).
    """
    if not isinstance(value, str) or not value:
        return False
    if value.startswith("/"):
        return False
    if "\n" in value:
        return False
    return ".." not in value.split("/")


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
# The protected-gate predicate (07-C3.4, docs/specs/chain-contract.md §7.3)
# --------------------------------------------------------------------------- #


def approved_protected_gates(gates: Mapping[str, Any]) -> tuple[str, ...]:
    """Which **protected** gates a step's ``gates:`` policy declares ``approve`` on (07-C3.4).

    ``docs/specs/chain-contract.md`` §7.3 splits the four workflow gates: ``approve-followups``
    is approvable by config unconditionally (decision I1), while the other three are
    refused at load unless the repo sets ``allow_unattended_gates: true`` — and then draw
    one ``aidw doctor`` WARN each. This is the **one shared predicate** Z34/Z47 require: the
    doctor's warning and :func:`_parse_gates`' load-time refusal both call it, so they
    cannot drift.

    ``gates`` is a loaded :attr:`StepDefinition.gates` (or the declared mapping the loader
    will store there); only the literal string ``"approve"`` counts, so ``ask``/``deny`` —
    and any other value :func:`_parse_gates` refuses as a policy — never widens the
    boundary. The result is gate-level, not a boolean, so a WARN or a refusal can name the
    gate; it is in :data:`GATE_NAMES` order (``PROTECTED_GATE_NAMES``' order) and empty
    when the step approves none — a step approving two protected gates yields both.

    Pure: reads ``gates`` only, with no config/flag access (the lever's value is the
    caller's question, never this predicate's), no I/O, no new import.
    """
    return tuple(
        name
        for name in PROTECTED_GATE_NAMES
        if gates.get(name) == "approve"
    )


# --------------------------------------------------------------------------- #
# `--set` input coercion (07-C3.3, docs/specs/chain-contract.md §4.1)
# --------------------------------------------------------------------------- #


def coerce_input(raw: str, declared_type: str) -> Any:
    """Coerce one ``--set k=v`` value to its declared input type (07-C3.3, §4.1).

    The **pure** half of typed inputs: the four types' rules are exactly §4.1's, and the
    two things that are not pure — resolving a ``path`` value against the control
    worktree and checking that it exists — are ``aidw.cli``'s, because only its
    ``_roots()`` resolves the target (requirement 5 of 07-C3.3). Inputs are command-line
    strings, so the declared type is the only thing that decides the result:

    * ``string`` — identity: the value is the value, never parsed or trimmed.
    * ``int`` — :func:`int`, so a non-integer spelling (``3.5``, ``x``, ``0x10``, the
      empty string) is a refusal; ``int``'s own whitespace/sign/leading-zero tolerance is
      the contract's ``int()``, not something re-implemented here.
    * ``bool`` — exactly :data:`BOOL_INPUT_VALUES` and nothing else (no case folding).
    * ``path`` — the declared *string* passes through: resolving it (absolute wins, else
      relative to the control worktree) and requiring it to exist are the caller's.

    Returns the coerced value, or raises :class:`ChainFieldError` naming the value and the
    expected type; the CLI adds the chain and input names and exits 2 (§10's ``--set``
    refusal row). A ``declared_type`` outside :data:`INPUT_TYPES` is a caller bug — the
    loader already refused such a declaration — so it raises rather than coercing.
    """
    if declared_type in ("string", "path"):
        return raw
    if declared_type == "int":
        try:
            return int(raw)
        except ValueError:
            raise ChainFieldError(f"value {raw!r} does not parse as `int`") from None
    if declared_type == "bool":
        try:
            return BOOL_INPUT_VALUES[raw]
        except KeyError:
            accepted = _format(list(BOOL_INPUT_VALUES))
            raise ChainFieldError(
                f"value {raw!r} does not parse as `bool` (it accepts exactly {accepted})"
            ) from None
    raise ChainFieldError(
        f"declared type {declared_type!r} is not one of {_format(INPUT_TYPES)}"
    )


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

    ``workflows`` is the caller-injected mapping C3.2 consumes for
    ``inspect.signature(workflows[name].run)``: every ``workflow`` step's ``args:`` keys are
    validated against its accepted set (§4.2), and a name the registry declares that the
    mapping omits raises :class:`ChainFieldError` on the first lookup — a caller bug is not
    config, so it is never collected as an ``Issue``.

    Returns ``(chains, [])`` — a name → :class:`ChainDefinition` mapping, ``{}`` when the
    config declares no chains (``None``/absent is the ordinary "no chains" state) — or
    ``(None, issues)`` when any :class:`Issue` was found, mirroring
    :func:`aidw.target_config.load_and_resolve`'s ``(None, issues)`` fail-closed pair. One
    violation is one issue, and a chain with an issue is never returned shortened.

    ``config.allow_unattended_gates`` is the repo-wide lever ``docs/specs/chain-contract.md``
    §7.3 makes the **only** thing that licenses ``approve`` on the three protected gates
    (07-C5.3, docs/specs/08-decisions.md §17 Z34/Z48). It is read tolerantly — ``getattr`` with a ``None``
    default — because a stand-in config may simply not carry the attribute, and absent must
    mean *unset* (refuse), never ``AttributeError``. Only the literal ``True`` licenses:
    ``False``, ``None`` and a wrong-typed value all refuse, which is what "declared-only"
    means for this key.

    Pure: the declared mapping is only read (never mutated), nothing is imported from a
    workflow or target-config module, and no filesystem or process is touched.
    """
    declared = config.chains
    # The one licence read in the module (contract §7.3, Z48): the literal `True` and
    # nothing else. `getattr` is deliberate — `tests/test_chain_script_step.py` hands this
    # loader `SimpleNamespace(chains=…)` stubs, and a bare attribute read would turn that
    # whole green suite into `AttributeError`.
    licensed = getattr(config, "allow_unattended_gates", None) is True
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
        chain, chain_issues = _parse_chain(key, raw_chain, workflows, licensed)
        issues.extend(chain_issues)
        if chain is not None:
            chains[key] = chain

    if issues:
        return None, issues
    return chains, issues


def _parse_chain(
    name: str, raw: Any, workflows: Mapping[str, Any], licensed: bool
) -> tuple[ChainDefinition | None, list[Issue]]:
    """One chain: its key set, its inputs and its steps (§3, §4.1, §4.2).

    ``licensed`` is ``load_chains``' read of the repo-wide ``allow_unattended_gates`` lever
    and is passed through untouched: whether a protected-gate ``approve`` is allowed is
    :func:`_parse_gates`' decision (§7.3), never this level's.
    """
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
    steps = _parse_steps(name, raw.get("steps"), inputs, workflows, licensed, issues)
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
    workflows: Mapping[str, Any],
    licensed: bool,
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
        step = _parse_step(chain, index, entry, first_seen, workflows, licensed, issues)
        records.append(step)

    _check_step_tokens(chain, records, inputs, issues)
    return tuple(step for step in records if step is not None)


def _parse_step(
    chain: str,
    index: int,
    entry: Any,
    first_seen: dict[str, int],
    workflows: Mapping[str, Any],
    licensed: bool,
    issues: list[Issue],
) -> StepDefinition | None:
    """One step's type, id, per-type key set and per-type values (§§3.1–3.3, §4.2, §6)."""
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
        # The step's name for a message: an invalid `id` is its own issue, and the gate/args
        # refusals still have to name *something* identifiable on a broken step.
        label = step_id if isinstance(step_id, str) else repr(step_id)
        workflow = _parse_workflow(entry, source, issues)
        args = _parse_args(entry, source, issues)
        gates = _parse_gates(entry, source, label, licensed, issues)
        if workflow is not None:
            # Only a name that passed the `DEFAULTS` check reaches the mapping lookup, so a
            # renamed workflow is still an `Issue` (exit 2) and never this raise.
            _check_args_keys(
                workflow,
                label,
                args,
                source,
                workflows,
                issues,
            )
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
    """``workflow:`` names a **chain-dispatchable** key of ``stage_registry.DEFAULTS`` (§3.1).

    07-C8.4: the registry names six workflows but a chain dispatches five, so a registered
    name in :data:`NON_CHAIN_WORKFLOWS` is refused here with its reason — an ``Issue``
    (exit 2 at load) rather than the caller-bug raise a missing mapping produces.
    """
    name = entry.get("workflow")
    if isinstance(name, str) and name in NON_CHAIN_WORKFLOWS:
        issues.append(
            Issue(
                ERROR,
                f"{source}.workflow",
                f"`{source}.workflow` names `{name}`, which is not chain-dispatchable: "
                f"{NON_CHAIN_WORKFLOWS[name]}",
            )
        )
        return None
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

    The shape is this function's; the **keys** are validated against the workflow's real
    ``run()`` signature by :func:`_check_args_keys` (C3.2, §4.2), one issue per key.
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


def _workflow_run(
    workflows: Mapping[str, Any], name: str, source: str
) -> Any:
    """The injected module for ``name``; :class:`ChainFieldError` when it is absent.

    A caller that declares a workflow in one place and omits it from the mapping it injects
    has broken its own contract, so this is the module's **one raise site** (C3.2,
    requirement 5) rather than an ``Issue``: there is no config edit that would fix it. It
    is eager — on the first lookup — because collecting the other issues first would only
    delay a failure the caller can already see.
    """
    try:
        return workflows[name]
    except KeyError:
        available = _format(sorted(str(key) for key in workflows))
        raise ChainFieldError(
            f"`{source}.workflow` names `{name}`, which the injected `workflows` mapping "
            f"does not provide (it provides {available or 'nothing'})"
        ) from None


def _check_args_keys(
    workflow: str,
    step_id: str,
    args: Mapping[str, Any],
    source: str,
    workflows: Mapping[str, Any],
    issues: list[Issue],
) -> None:
    """Every ``args:`` key must be in the workflow's accepted set (§4.2, docs/specs/08-decisions.md §17 Z42).

    One issue per offending key — never aggregated and never a shortened chain, the
    ``validate_stage_list`` discipline — on ``chains.<chain>.steps[i].args.<key>``; the
    ``…args`` path belongs to the *value*-token errors and mixing the two would make
    ``format_issues`` output non-uniform. Both refusal kinds are the one check
    ``key not in`` the derived set: an unknown keyword and an engine-supplied one are
    refused identically, and the message says which one it was (naming the step's ``gates:``
    key for a gate parameter, §7.2). The full accepted set is named, never truncated.
    """
    if not args:
        # Still resolve the module: a caller that omitted a declared workflow is broken
        # whether or not this step happens to pass arguments.
        _workflow_run(workflows, workflow, source)
        return

    module = _workflow_run(workflows, workflow, source)
    accepted = _accepted_args(module.run)
    accepted_text = _format(sorted(accepted))
    for key in args:
        name = str(key)
        if name in accepted:
            continue
        if name in GATE_PARAMETERS:
            reason = (
                f"the four gate parameters ({_format(sorted(GATE_PARAMETERS))}) are "
                f"supplied by the engine from the step's `gates:` policy and are never "
                f"settable from a chain (docs/specs/chain-contract.md §7.2)"
            )
        elif name in ENGINE_SUPPLIED:
            reason = (
                f"`{name}` is engine-supplied — `repo`, `aidt` and `workspace` are "
                f"resolved by the engine and `dry_run`/`stream` belong to the invocation "
                f"(docs/specs/chain-contract.md §4.2)"
            )
        else:
            reason = f"`{workflow}.run()` declares no such keyword parameter"
        issues.append(
            Issue(
                ERROR,
                f"{source}.args.{name}",
                f"step `{step_id}`: `args` key `{name}` is refused — {reason}; "
                f"`{workflow}.run()` accepts {accepted_text}",
            )
        )


def _parse_gates(
    entry: Mapping[Any, Any],
    source: str,
    step_id: str,
    licensed: bool,
    issues: list[Issue],
) -> Mapping[str, Any]:
    """``gates:`` — the four gates, three policies, and the protected-gate rule (§7.2/§7.3).

    Three checks, one row each in ``docs/specs/chain-contract.md`` §3.1's table and one issue per
    offending gate on the **bare** ``chains.<chain>.steps[i].gates`` seat: an unknown gate
    name (§7.2), a value outside :data:`GATE_POLICIES` (§7.2, 07-C5.3 requirement 1) and an
    ``approve`` on one of the three protected gates without the repo-wide
    ``allow_unattended_gates: true`` lever (§7.3, requirements 2/3).

    The protected-gate half is the reason this check is **here and not in the engine**: the
    loader is the one pre-engine validation point, so a refused chain never reaches
    :func:`aidw.workflows.chain.run_chain` and never writes a chain record (§10). The
    predicate is 07-C3.4's :func:`approved_protected_gates` — the same function ``aidw
    doctor`` warns with — never a second spelling of "which gates are protected".

    ``licensed`` is the caller's read of the lever; ``True`` licenses the three protected
    gates and nothing else (``approve-followups`` never needs it), and ``deny``/``ask`` are
    accepted for all four with or without it.
    """
    if "gates" not in entry:
        return MappingProxyType({})
    raw = entry.get("gates")
    seat = f"{source}.gates"
    if not isinstance(raw, Mapping):
        issues.append(
            Issue(
                ERROR,
                seat,
                f"`{seat}` must be a mapping of gate name to policy, "
                f"got {_kind(raw)}",
            )
        )
        return MappingProxyType({})
    for key, value in raw.items():
        name = str(key)
        if name not in GATE_NAMES:
            issues.append(
                Issue(
                    ERROR,
                    seat,
                    f"unknown gate `{key}` in `{seat}`; the four workflow "
                    f"gates are {_format(GATE_NAMES)}",
                )
            )
            continue
        if value not in GATE_POLICIES:
            issues.append(
                Issue(
                    ERROR,
                    seat,
                    f"step `{step_id}`: `{seat}` value for gate `{name}` must be one of "
                    f"{_format(GATE_POLICIES)}, got {value!r}",
                )
            )
    for gate in approved_protected_gates(raw):
        if licensed:
            continue
        issues.append(
            Issue(
                ERROR,
                seat,
                f"step `{step_id}`: gate `{gate}` in `{seat}` is a protected gate — "
                f"`approve` needs the repo-wide `allow_unattended_gates: true` lever "
                f"(docs/specs/chain-contract.md §7.3; docs/specs/08-decisions.md §17 Z34/Z48)",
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

    ``run`` and ``cwd`` are **required** (07-C5.2, docs/specs/08-decisions.md §17 Z58: an undeclared ``cwd`` is
    exit 2 rather than a default, so the artifact base and the recorded provenance are always
    the author's choice). ``env`` is validated as an allowlist and ``artifacts`` as relative
    paths inside ``cwd`` (Z57 (b)). Issue sources keep the ``steps[i].<field>`` shape the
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

    if "cwd" not in raw:
        issues.append(
            Issue(
                ERROR,
                f"{source}.cwd",
                f"`{source}.cwd` is required: a `script` step declares one of "
                f"{_format(SCRIPT_CWDS)}, so its artifacts resolve under a worktree its "
                f"author chose (docs/specs/chain-contract.md §3.3, docs/specs/08-decisions.md §17 Z58)",
            )
        )
    else:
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

    if "artifacts" in raw:
        # The contract's dotted path for an artifact is the only script field nested under
        # `.script`: `chains.<chain>.steps[i].script.artifacts.<name>` (§3.3, Z57 (b)), while
        # `run`/`cwd`/`env` sit at `steps[i].<field>` (Z41's pinned shape).
        _check_script_artifacts(
            raw.get("artifacts"), f"{source}.script.artifacts", issues
        )

    return _view(raw)


def _check_script_artifacts(raw: Any, source: str, issues: list[Issue]) -> None:
    """``artifacts:`` is a map of name to a path **inside** the step's ``cwd`` (§3.3, Z57 (b)).

    One issue each for a non-mapping, a non-string/empty name, a name that is not
    name-shaped, and a value that is not a non-empty relative path
    (:func:`_is_artifact_path`). The value is never resolved here and never through
    ``Path.joinpath`` semantics: an absolute value would replace ``cwd`` and a ``..``
    component would escape it, so both are refused at load with the path the contract
    prints — ``chains.<chain>.steps[i].script.artifacts.<name>``.

    A name is the key of a ``<step>.output.<name>`` token, so §3.3 requires it to be
    **name-shaped** for that form to stay atomic (§5.2). :func:`_is_name` is the one
    spelling of that half-token rule; without this check ``has space`` loads clean and
    ``<setup>.output.has space`` can never resolve — a declared artifact no token could
    name, which is a load-time config defect (exit 2), never an absent value (exit 4).
    """
    if not isinstance(raw, Mapping):
        issues.append(
            Issue(
                ERROR,
                source,
                f"`{source}` must be a mapping of artifact name to a relative path inside "
                f"the step's `cwd`, got {_kind(raw)}",
            )
        )
        return
    for key, value in raw.items():
        if not isinstance(key, str) or not key:
            issues.append(
                Issue(
                    ERROR,
                    source,
                    f"`{source}` has a non-string artifact name ({key!r})",
                )
            )
            continue
        if not _is_name(key):
            issues.append(
                Issue(
                    ERROR,
                    f"{source}.{key}",
                    f"`{source}.{key}` must be name-shaped — the artifact name is the key "
                    f"of a `<step>.output.<name>` token, so a name no token can carry is "
                    f"refused (docs/specs/chain-contract.md §3.3, §5.2), got {key!r}",
                )
            )
        if not _is_artifact_path(value):
            issues.append(
                Issue(
                    ERROR,
                    f"{source}.{key}",
                    f"`{source}.{key}` must be a non-empty relative path inside the "
                    f"step's `cwd` — an absolute value or one with a `..` component is "
                    f"refused (docs/specs/chain-contract.md §3.3, docs/specs/08-decisions.md §17 Z57 (b)), "
                    f"got {value!r}",
                )
            )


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
    accumulated as the list is walked. The producer *step* then decides the key rule of
    §5.3: a ``script`` step's declared ``artifacts`` are the only output keys, so a key it
    did not declare is an unknown key (07-C5.2, Z57 (b)).

    The declared step list is complete (and its ids unique, where they are valid) before
    this runs, so an unknown id and a forward/self reference are told apart by name.
    """
    all_ids = {step.id for step in records if step is not None}
    producers: dict[str, StepDefinition] = {}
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
        producers[step.id] = step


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
    ``producers`` maps the **earlier** steps' ids to the steps themselves — a ``script``
    step's declared ``artifacts`` decide its output-key membership (§5.3, Z57 (b)). Exit 4
    (a well-formed token whose value is absent) is deliberately not this function's: shape is
    load-time, resolution is the engine's.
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
    if produced_by.type == "workflow":
        issues.append(
            Issue(
                ERROR,
                source,
                f"{where} (`{value}`) names the output of `workflow` step "
                f"`{step_id}`; a `workflow` step's output keys are not defined yet "
                f"(docs/specs/chain-contract.md §5.3)",
            )
        )
        return
    if produced_by.type == "gate":
        issues.append(
            Issue(
                ERROR,
                source,
                f"{where} (`{value}`) names the output of `gate` step `{step_id}`; "
                f"only a `script` step declares output keys "
                f"(docs/specs/chain-contract.md §5.3)",
            )
        )
        return
    # A `script` step's declared `artifacts` are the only fixed output keys (§5.3, 07-C5.2):
    # a key the producer did not declare is an **unknown key** (exit 2), never a value that
    # might turn up at run time — the mismatch is a config defect, so it is refused here
    # rather than left to the resolver's exit 4 (a well-formed token whose value is absent).
    script = produced_by.script
    declared = script.get("artifacts") if isinstance(script, Mapping) else None
    if not isinstance(declared, Mapping) or key not in declared:
        issues.append(
            Issue(
                ERROR,
                source,
                f"{where} (`{value}`) names unknown artifact `{key}` of `script` step "
                f"`{step_id}`; `<step>.output.<key>` must name one of that step's "
                f"declared `artifacts:` keys (docs/specs/chain-contract.md §5.3)",
            )
        )
