"""Execute a configured chain's ``workflow``, ``gate`` and ``script`` steps (07-C4.2/C5.1/C5.2).

``aidw run <chain>`` stops being a listing and becomes the chain layer's engine. This module
is the whole of it: it takes the already-validated :class:`aidw.chain_registry.ChainDefinition`
(the loader's job is C2.2/C3.x and is never re-done here), resolves each step's ``args:``
through one token binder, dispatches the five existing workflows in declared order through
:data:`aidw.chain_wiring.WORKFLOWS` (07-C4.2), pauses at a human approval checkpoint through
:func:`aidw.gates.decide` (07-C5.1), runs a repo-owned executable out-of-process (07-C5.2),
and writes the chain record C4.1 landed in :mod:`aidw.state`. The execution contract is
``docs/chain-contract.md`` §3.1 (the ``workflow`` step), §3.2 (the ``gate`` step), §3.3 (the
``script`` step), §5.2 (token resolution), §8 (the record) and §10 (exit codes); this module
owns the choices the contract leaves to it, recorded in design §17.

Six boundaries are deliberate, each bought by an earlier task's decision:

* **The five workflows are called, never changed.** ``run()`` keeps its signature, its
  preflight, its gates, its run state, its ``--resume`` and its **own** worktree lock
  (design §8.6). The chain holds no worktree lock at all, so a chain cannot deadlock against
  itself and two steps are never locked at once.
* **The engine supplies exactly nine keywords, intersected with each ``run()``.** Contract
  §4.2's caller-supplied set (:data:`aidw.chain_registry.ENGINE_SUPPLIED`): the three roots,
  the four gate parameters and the two mode/display flags. ``review.run()`` has no
  ``skip_gates``/``deny_gates``/``gate_default``, so the intersection is derived from the
  signature rather than assumed — passing them would raise ``TypeError`` mid-chain.
* **A step's gate authority is compiled, never reimplemented** (§7.2/§7.3, 07-C5.3).
  :func:`compile_gate_policy` turns one step's already-validated ``StepDefinition.gates``
  into that dispatch's ``skip_gates``/``deny_gates``: ``approve`` → ``skip_gates``,
  ``deny`` → ``deny_gates``, ``ask`` → neither, and ``approve_all`` is **never** set from a
  policy (it would approve gates the step did not name — the I1 widening §8.6 forbids). The
  loaded definition is read, never mutated, and each call returns fresh collections, so one
  step's policy cannot widen another's. ``gates.decide``'s ``deny`` > ``approve_all`` >
  ``skip`` order is still its own: this module hands the sets over and decides nothing.
  ``approve-followups`` is the one approval announced on the chain layer, through
  :data:`MESSAGES`' ``auto_approving`` row (decision I1's observable line, §7.3); a licensed
  protected-gate approval is deliberately silent here — its signal is ``aidw doctor``'s WARN.
* **One resolver registration point.** ``chain_registry`` gains no resolver (Z51 (b): its
  purity and its pinned AST import set stay exactly as they are); C4.3 registers the
  ``builtin`` family and C5.2 registers the ``step`` family by adding one entry to
  :data:`RESOLVERS`, never by editing the binder. A well-formed token whose value is absent
  is exit 4 in a real run (§10: the definition is not malformed — a malformed token is exit
  2 at load) and ``unknown (dry-run)`` under ``--dry-run`` (§11), whichever family reported
  it. The built-ins' repo-state discovery itself lives in :mod:`aidw.discovery`, never here,
  because ``run.py``'s same four helpers move there for C7.1.
* **A ``script`` step never sees a shell and never inherits the environment** (contract §3.3):
  its declared ``run:`` argv list is handed to :func:`subprocess.run` as a list, and the child
  environment is exactly :data:`aidw.chain_registry.SCRIPT_ENV_RESERVED`'s four names plus the
  step's declared ``env:`` pairs — an allowlist, because ``AGENTS.md``'s no-secrets rule
  applies to a repo-owned executable exactly as it applies to an agent (design §17 Z58). Its
  declared ``artifacts`` are resolved against the step's ``cwd``, recorded on the row and
  exposed to later steps as typed ``path`` tokens through the ``step`` family.

* **Every step type dispatches and every token family resolves.** 07-C5.2 retires the
  temporary ``DISPATCHABLE_STEP_TYPES``/``STEP_TYPE_OWNER``/``undispatchable_step``/
  ``TOKEN_FAMILY_OWNER`` surface: a step type with no engine and a family with no resolver no
  longer exists, so a refusal for one would be dead code. Exit 4 stays reachable through a
  built-in whose repo state is absent and through a recorded artifact that is missing.

Every operator-visible line goes through :func:`_say` — one function and one
:data:`MESSAGES` table, because C6.2 pins the strings byte-for-byte and three step types each
printing its own stop line is how formats drift (epic C6's Notes).
"""

from __future__ import annotations

import inspect
import shlex
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any

from aidw import discovery, gates, git, state
from aidw.chain_registry import (
    GATE_NAMES,
    ChainDefinition,
    ChainError,
    ChainFieldError,
    StepDefinition,
    _token_form,
)
from aidw.chain_wiring import WORKFLOWS
from aidw.paths import (
    REPO_ROOT_ENV_VAR,
    RUN_ID_ENV_VAR,
    SCRIPTS_DIR_ENV_VAR,
    STATE_DIR_ENV_VAR,
    TargetRepo,
    ToolkitPaths,
    WorkspacePaths,
)
from aidw.state import ChainRecord, ChainStepPlan, ChainStepRow
from aidw.workflows.implement import derive_branch_name

#: ``docs/chain-contract.md`` §10's chain-layer codes — the ones this module can raise. A
#: step's own code is never rewritten: it is returned unchanged, so ``1``/``2``/``3``/``4``
#: keep design §14's meaning. Declared locally rather than imported from ``aidw.cli``, which
#: imports this module (the workflows' own local ``EXIT_*`` constants are the precedent).
EXIT_OK = 0
EXIT_USAGE = 2
#: §10's **blocked, needs a human** code: a denied ``gate`` step. Not a step's own exit — a
#: gate has no subprocess — so it is declared here beside the chain layer's other codes, and a
#: denial is the existing :data:`aidw.state.FAILED` status with this exit code, never a sixth
#: status (§10, design §17 Z55 (c)).
EXIT_DENIED = 3
EXIT_REFUSED = 4

#: What a token whose value a plan cannot produce renders as under ``--dry-run`` (§11,
#: prompt-fixed decision (c)): the plan prints the whole argument list without resolving
#: anything that is not yet available — a built-in that costs a ``gh`` call, and a ``step``
#: output no step has recorded in a plan. A **real** run on the same token is exit 4.
UNKNOWN_DRY_RUN = "unknown (dry-run)"

#: The four toolkit-owned names a ``script`` step's child environment carries, in
#: :data:`aidw.chain_registry.SCRIPT_ENV_RESERVED`'s declared order (contract §3.3). The
#: constants live in :mod:`aidw.paths`; a test pins this tuple against ``SCRIPT_ENV_RESERVED``
#: so the engine and the loader's allowlist cannot drift.
SCRIPT_ENV_NAMES: tuple[str, ...] = (
    REPO_ROOT_ENV_VAR,
    STATE_DIR_ENV_VAR,
    SCRIPTS_DIR_ENV_VAR,
    RUN_ID_ENV_VAR,
)

#: The captured-stream filenames under the chain run directory (contract §3.3). This task's to
#: choose — the contract fixes only that they sit under the record directory — and deliberately
#: **not** in :data:`MESSAGES`: C6.2 pins operator-visible lines, and a filename is not one.
SCRIPT_STDOUT_SUFFIX = ".stdout.txt"
SCRIPT_STDERR_SUFFIX = ".stderr.txt"

#: §6's two ``on_unmet`` outcomes; ``fail`` is the default when an entry declares none.
#: Declared locally (like the exit codes) rather than indexed out of the loader's tuple.
ON_UNMET_FAIL = "fail"
ON_UNMET_END = "end"

#: The policy approvals the chain layer **announces** (§7.3, decision I1): exactly
#: ``approve-followups``, the one gate a chain may auto-approve by config, whose
#: ``chain:  auto-approving …`` line is I1's observable behaviour. A licensed protected-gate
#: ``approve`` (``allow_unattended_gates: true``) is **not** announced here — its signal is
#: ``aidw doctor``'s WARN and the workflow's own gate record (``--skip-gates <gate>``), so a
#: second chain-layer line per protected gate would be a format C6.2 has to pin for no gain.
ANNOUNCED_AUTO_APPROVALS: tuple[str, ...] = ("approve-followups",)

#: The reason recorded for a ``bool`` token that resolved to ``false`` — §6's one place a
#: token's *value* (not its absence) makes a precondition unmet. A reason, not a line: it
#: fills the ``unmet``/``unmet_end`` messages, so the formats stay in :data:`MESSAGES`.
FALSE_TOKEN_REASON = (
    "it resolves to `false` (§6: a `bool` token is unmet on `false` as well as absence)"
)

#: Every operator-visible line the chain layer prints, in one table — contract §13, pinned
#: byte-for-byte by 07-C6.2 (design §17 Z66/Z67). Plan/progress lines go to stdout and every
#: stop/refusal to stderr (:func:`_say`), and no other code in this module formats one.
MESSAGES: Mapping[str, str] = MappingProxyType(
    {
        "plan": "chain:  plan  {step}  {type}  {workflow}  args: {args}",
        "gate_plan": "chain:  plan  {step}  gate  {gate}  (checkpoint; nothing is prompted)",
        "script_plan": (
            "chain:  plan  {step}  script  run: {argv}  cwd: {cwd}  env: {env}"
        ),
        "step": "chain:  {step}  ({workflow})  succeeded",
        # §13/Z66 (2): a stop names the chain, the step and the code, on **stderr**. One row
        # describes every dispatched non-zero step; a `script` step renders `script` in the
        # workflow slot because it has no workflow. Replaces the old stdout
        # `chain:  {step}  ({workflow})  failed (exit {code})` row.
        "stopped": "chain `{chain}` stopped: step `{step}` (`{workflow}`) exited {code}.",
        "script_cwd": (
            "chain `{chain}` step `{step}`: cannot resolve `cwd: {cwd}` — {reason}; "
            "nothing was run"
        ),
        "script_launch": (
            "chain `{chain}` step `{step}`: cannot start `{argv}` in `{cwd}` — {reason}; "
            "no later step was run"
        ),
        "gate": "gate:   {gate} [{mechanism}]",
        "auto_approving": (
            "chain:  auto-approving `{gate}` for step `{step}` (recorded as "
            "`--skip-gates {gate}`)"
        ),
        "gate_denied": (
            "chain `{chain}` step `{step}`: gate `{gate}` was denied ({mechanism}) — the "
            "chain is blocked and needs a human (exit 3); no later step was run"
        ),
        "token": (
            "chain `{chain}` step `{step}`: cannot resolve `{token}` — {reason}; "
            "nothing was run"
        ),
        "unmet": (
            "chain `{chain}` step `{step}`: precondition `{token}` is unmet — {reason}; "
            "nothing was run"
        ),
        "unmet_end": (
            "chain `{chain}` step `{step}`: precondition `{token}` is unmet — {reason}; "
            "there is nothing to do, so the chain ends here (`on_unmet: end`)"
        ),
        # §13/Z66 (3): decision I2's graceful end, printed **only** after the `unmet_end` line
        # and never as a success banner — a chain whose every step succeeded prints its last
        # outcome row and nothing more (§13's third rule).
        "complete": "chain complete.",
        "legacy_flag": (
            "chain `{chain}` is a configured chain and takes no {flags}: it takes gate "
            "authority from its declared `gates:` policy (§7.2; 07-C5.3) and inputs from "
            "`--set` only (§4.1, §11); nothing was run"
        ),
        # C6.1's resume surface (§9). C6.2 pins these bytes; the wording is this task's.
        "resume_adopted": (
            "chain:  resume  {chain_run_id}  (the newest chain record for chain `{chain}` "
            "on branch {branch})"
        ),
        "resume_skipped": (
            "chain:  {step}  ({workflow})  skipped (already `succeeded`)"
        ),
        "resume_no_record": (
            "chain `{chain}`: no chain record to resume on branch {branch} — `--resume` "
            "adopts the newest record for its chain and branch (§9); nothing was run"
        ),
        "resume_mismatch": (
            "chain `{chain}`: cannot resume `{chain_run_id}` — {reason}; nothing was run"
        ),
        "unknown_from_step": (
            "chain `{chain}`: `--from {step}` names no step of this chain (steps: {steps}); "
            "nothing was run"
        ),
        "legacy_resume": (
            "chain `{chain}` is one of the legacy chains and has no chain record, so it takes "
            "no {flags}: a chain `--resume` adopts a chain record and a chain `--from` names "
            "a step id (§9); nothing was run"
        ),
    }
)

#: The legacy-only flags ``aidw run`` still declares for the three historical chains, with
#: the value each must keep for a configured chain (Req 3). Gate authority comes from a
#: step's declared ``gates:`` policy and inputs from ``--set`` only, so a non-default value
#: here would be **silently ignored** — and an operator passing ``--deny-gates`` believes a
#: protection is active. The defaults are ``aidw.cli.run_chain``'s own option defaults; the
#: CLI passes what it received and this table decides, so the rule has one home.
LEGACY_FLAG_DEFAULTS: tuple[tuple[str, Any], ...] = (
    ("--pr", None),
    ("--yes", False),
    ("--skip-gates", []),
    ("--deny-gates", []),
    ("--gate-default", None),
    ("--strict", False),
    ("--parallel", False),
    ("--force-model", False),
    ("--max-iterations", 10),
    ("--allow-incomplete-prereqs", False),
)


class UnresolvableToken(ChainError):
    """A well-formed token whose value this build cannot produce (§5.2, §10's exit 4).

    Raised by :func:`resolve_token` and rendered by :func:`run_chain` as **exit 4** naming
    the step, the token and the reason. Never for a malformed token — that is an exit-2
    ``Issue`` on the step's dotted path, raised by the loader before a chain runs (§5.2).
    """

    def __init__(self, token: str, reason: str) -> None:
        self.token = token
        self.reason = reason
        super().__init__(f"cannot resolve `{token}` — {reason}")


# --------------------------------------------------------------------------- #
# The one message point (C6.2 pins these strings)
# --------------------------------------------------------------------------- #


def _say(event: str, *, error: bool = False, **fields: Any) -> None:
    """Print one chain-layer line — the **one** place every message's format lives (Req 7).

    ``event`` selects a row of :data:`MESSAGES` and ``fields`` fills it; nothing else in the
    module formats an operator-visible string, so C6.2 has exactly one function and one table
    to pin and three step types cannot grow three drifting stop lines.
    """
    print(MESSAGES[event].format(**fields), file=sys.stderr if error else sys.stdout)


def _format_flags(flags: Sequence[str]) -> str:
    """A flag list for a message: ``"`--yes`, `--deny-gates`"``."""
    return ", ".join(f"`{flag}`" for flag in flags)


# --------------------------------------------------------------------------- #
# The token binder — one resolver registration point (Z51 (b))
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ChainContext:
    """What a token resolver may read, frozen for the whole chain (Z53 (a)).

    The three roots and the chain's resolved inputs are what the built-ins need to reach
    repo state (§5.4) — ``task_worktree`` reads §4.1's reserved ``phase``/``task`` inputs, the
    PR-derived tokens read the runs root under ``workspace`` — and ``dry_run`` rides along so
    one resolver signature covers every family and a resolver can never make a network call
    a plan promised not to (§11). The field names are this task's (Z53 fixes only "frozen"
    plus reachability); it is **read-only**, so resolving a token cannot change what a later
    step or the same plan sees, and a resolver reports absence instead of recording it.
    """

    repo: TargetRepo
    aidt: ToolkitPaths
    workspace: WorkspacePaths
    inputs: Mapping[str, Any]
    dry_run: bool = False
    #: The artifacts **recorded so far** by this run, keyed by step id: ``{step: {name: path}}``.
    #: The ``step`` resolver reads this map rather than re-deriving ``cwd`` or re-running
    #: ``gh`` (design §17 Z58, prompt-fixed): ``pr_worktree`` already cost its one
    #: ``gh pr view`` when the step ran (§5.4), and the recorded path is the provenance
    #: (§3.3 Record), so a consume-time recompute could disagree with the record and double
    #: the network cost. The engine rebuilds the context (:func:`dataclasses.replace`) after
    #: each ``script`` step instead of mutating one, so what a resolver saw cannot change
    #: under it.
    artifacts: Mapping[str, Mapping[str, Path]] = field(default_factory=dict)


#: A family resolver: the token's :func:`aidw.chain_registry._token_form` tuple and the
#: frozen :class:`ChainContext`. Taking the parsed form (not just the name) is what lets
#: C5.2's ``<step>.output.<key>`` family resolve a ``(step_id, key)`` pair without changing
#: the binder, and what keeps this the **one** registration point for every family.
TokenResolver = Callable[[tuple[str, ...], ChainContext], Any]


def _resolve_input_token(form: tuple[str, ...], context: ChainContext) -> Any:
    """``$input.<name>``: the chain's typed input, already coerced by the CLI (§4.1).

    ``aidw.cli._resolve_chain_inputs`` parsed every ``--set`` value, filled every declared
    default and resolved every ``path`` against the control worktree, so the mapping here is
    the chain's **complete** input set and resolving one is a lookup. A name the mapping
    lacks cannot come from a loaded chain (the loader refuses ``$input`` naming an undeclared
    input) — it is refused as unresolvable rather than raising ``KeyError`` mid-chain.
    """
    name = form[1]
    try:
        return context.inputs[name]
    except KeyError:
        raise UnresolvableToken(
            f"$input.{name}", f"the chain supplies no value for input `{name}`"
        ) from None


#: A built-in resolver: the frozen context, and the §5.4 value or a
#: :class:`aidw.discovery.DiscoveryError` naming why it is absent.
BuiltinResolver = Callable[[ChainContext], Any]

#: §5.4's five built-ins, one entry per :data:`aidw.chain_registry.BUILTIN_TOKENS` (a test
#: pins the key set by equality, so a name added to the contract without a resolver fails
#: there instead of resolving as a literal). The values come from :mod:`aidw.discovery` —
#: repo-state discovery lives there, beside ``aidw/git.py``, and never in the engine.
BUILTIN_RESOLVERS: Mapping[str, BuiltinResolver] = MappingProxyType(
    {
        "task_worktree": lambda context: discovery.task_worktree(
            context.repo, context.workspace, context.inputs
        ),
        "pr_worktree": lambda context: discovery.pr_worktree(
            context.repo, context.workspace, context.inputs
        ),
        "pr_number": lambda context: discovery.recorded_pr_number(
            context.repo, context.workspace, context.inputs
        ),
        "task_prompt": lambda context: discovery.task_prompt(
            context.repo, context.workspace, context.inputs
        ),
        "review_followups": lambda context: discovery.review_followups(
            context.repo, context.workspace, context.inputs
        ),
    }
)

#: §5.4's **Type** column, keyed by the bare name. The one place §5.2's type of a built-in
#: token is stated in the engine: the boolean rule (§6) needs it to know that
#: ``review_followups`` is the only built-in whose ``false`` makes a precondition unmet,
#: while an ``int`` ``0`` or an empty ``string`` is a value. Pinned against the resolved
#: values' Python types by test.
BUILTIN_TOKEN_TYPES: Mapping[str, str] = MappingProxyType(
    {
        "task_worktree": "path",
        "pr_worktree": "path",
        "pr_number": "int",
        "task_prompt": "path",
        "review_followups": "bool",
    }
)

#: The built-ins whose value costs a ``gh`` call, so a ``--dry-run`` never resolves them:
#: §5.4/§11 render them ``unknown (dry-run)`` without the network.
NETWORK_BUILTINS: frozenset[str] = frozenset({"pr_worktree"})


def _resolve_builtin_token(form: tuple[str, ...], context: ChainContext) -> Any:
    """``builtin``: one of §5.4's five repo-state values, or the reason it is absent.

    The network-dependent built-in is reported absent under ``--dry-run`` **before** any
    resolution, so a plan costs no ``gh`` call (§5.4, §11). Every :class:`DiscoveryError`
    becomes an :class:`UnresolvableToken` — exit 4 in a real run — rather than escaping as
    a traceback whose code is outside §10's closed set.
    """
    name = form[1]
    resolver = BUILTIN_RESOLVERS.get(name)
    if resolver is None:
        raise UnresolvableToken(name, _no_resolver_reason("builtin"))
    if context.dry_run and name in NETWORK_BUILTINS:
        raise UnresolvableToken(
            name, "resolving it costs one `gh pr view`, which a plan never makes"
        )
    try:
        return resolver(context)
    except discovery.DiscoveryError as exc:
        raise UnresolvableToken(name, exc.reason) from None


def _resolve_step_token(
    form: tuple[str, ...], context: ChainContext
) -> Path:
    """``<step>.output.<key>``: the producer's **recorded** artifact path, typed ``path``.

    Three ways the value is absent, each an :class:`UnresolvableToken` (exit 4 in a real run,
    ``unknown (dry-run)`` in a plan): the step recorded no artifacts in this run (a plan, or a
    step that never ran), the step declared no artifact of that name (a hand-built descriptor
    — a loaded chain refuses that at exit 2, §5.3), and the recorded path no longer exists.
    The last is §3.3's "a declared artifact that does not exist afterwards is unmet … never a
    silent empty path": a ``requires:`` entry reaches the same exit 4 through
    :func:`unmet_precondition`, and ``args:`` reaches it through this exception.

    The recorded map is the **only** source (design §17 Z58, prompt-fixed). Re-deriving the
    path from the declaration and ``cwd`` would re-resolve a worktree whose ``gh pr view``
    was already paid for and could disagree with what the record says the step produced.
    """
    step_id, key = form[1], form[2]
    token = f"{step_id}.output.{key}"
    recorded = context.artifacts.get(step_id)
    if recorded is None:
        raise UnresolvableToken(
            token, f"step `{step_id}` has recorded no artifacts in this run"
        )
    recorded_path = recorded.get(key)
    if recorded_path is None:
        raise UnresolvableToken(
            token, f"step `{step_id}` declares no artifact `{key}`"
        )
    path = Path(recorded_path)
    if not path.exists():
        raise UnresolvableToken(
            token,
            f"artifact `{key}` of step `{step_id}` does not exist at `{path}`",
        )
    return path


#: **The** resolver registration point (Z51 (b)). One entry per §5.1 family; the binder below
#: is never edited and ``aidw.chain_registry`` stays pure and import-thin. 07-C5.2 registers
#: ``step``, so every family the contract names now resolves.
RESOLVERS: dict[str, TokenResolver] = {
    "input": _resolve_input_token,
    "builtin": _resolve_builtin_token,
    "step": _resolve_step_token,
}


def _no_resolver_reason(family: str) -> str:
    """Why a family with no registered resolver is unresolvable in this build (§5.2, §10).

    Unreachable for a token :func:`aidw.chain_registry._token_form` can produce — all three
    families are registered — and kept as the fail-closed answer for a family the binder was
    handed from anywhere else (Z51 (b)'s register-only rule; 07-C5.2 deleted the owner table
    that used to name the task a missing family landed with).
    """
    return f"no resolver is registered for the `{family}` token family in this build"


def resolve_token(value: str, context: ChainContext) -> Any:
    """Resolve one atomic token, or return the literal it is (§5.1, §5.2, §11).

    A string that is not one whole well-formed token is a **literal** workflow argument
    (``main``, ``docs/x.md``) and passes through unchanged — the loader already refused a
    literal with a token embedded in it, so nothing here re-checks a shape rule.

    A token's family resolver is looked up in :data:`RESOLVERS`. A value the resolver cannot
    produce is :data:`UNKNOWN_DRY_RUN` under ``--dry-run`` — whether the family has no
    resolver or a **registered** resolver reported the value absent — and exit 4
    (:class:`UnresolvableToken`) on a real run (§10): a plan never refuses for a value it was
    never going to fetch (§11's exit-0-after-plan) and never invents one either.

    The shape rule is **not** re-implemented here: :func:`aidw.chain_registry._token_form` is
    the one definition (§5.2's three forms, atomicity and never-an-expression), imported
    because C3.1 publishes no public accessor and this module may not add one there.
    """
    form = _token_form(value)
    if form is None:
        return value
    try:
        resolver = RESOLVERS.get(form[0])
        if resolver is None:
            raise UnresolvableToken(value, _no_resolver_reason(form[0]))
        return resolver(form, context)
    except UnresolvableToken:
        if context.dry_run:
            return UNKNOWN_DRY_RUN
        raise


def resolve_args(step: StepDefinition, context: ChainContext) -> dict[str, Any]:
    """A ``workflow`` step's ``args:`` with every token resolved (§3.1, §5.2).

    Resolution happens **before** a step is dispatched, so an unresolvable token is a
    preflight refusal rather than a half-argumented invocation. Values that are not strings
    (``pr: 7``, ``strict: false``) are literals by construction and are passed through
    untouched; a non-mutating copy is returned.
    """
    return {
        key: resolve_token(value, context) if isinstance(value, str) else value
        for key, value in step.args.items()
    }


# --------------------------------------------------------------------------- #
# Preconditions and `on_unmet` (contract §6, Z33)
# --------------------------------------------------------------------------- #


def token_type(definition: ChainDefinition, token: str) -> str | None:
    """One token's §5.2 type, from its declaration or from §5.4's table (§6's bool rule).

    ``$input.<name>`` takes the type the chain **declared** for that input (§4.1) — the
    resolved value alone cannot tell a ``bool`` from an ``int`` — and a built-in takes
    §5.4's Type column (:data:`BUILTIN_TOKEN_TYPES`). ``None`` when the type is not
    knowable here (a ``step``-family output token, or a name the contract does not carry),
    which no loaded chain can resolve anyway; only ``bool`` participates in the rule, so an
    unknown type is simply never truthiness-checked.
    """
    form = _token_form(token)
    if form is None:
        return None
    if form[0] == "builtin":
        return BUILTIN_TOKEN_TYPES.get(form[1])
    if form[0] == "input":
        declared = definition.inputs.get(form[1])
        return declared.type if declared is not None else None
    return None


@dataclass(frozen=True)
class UnmetPrecondition:
    """One unmet ``requires:`` entry: the token, why, and what the chain does about it."""

    token: str
    reason: str
    on_unmet: str


def unmet_precondition(
    definition: ChainDefinition, step: StepDefinition, context: ChainContext
) -> UnmetPrecondition | None:
    """The precondition that stops ``step``, or ``None`` when every entry is met (§6).

    An entry is unmet when its token's value is **absent** (a resolver reports it, exit 4) or
    — for a ``bool`` token only (§6, Z53 (c)) — when it resolved ``false``. No other type is
    truthiness-checked: an ``int`` ``0`` and an empty ``string`` are values.

    When several entries are unmet the strongest outcome wins: any ``fail`` entry makes the
    chain stop at exit 4, and only an all-``end`` set ends it at exit 0. A ``requires:`` list
    is a set of requirements, not a sequence of decisions, so the outcome must not depend on
    declaration order — a chain that declared ``end`` next to ``fail`` must not silently end.

    Under ``--dry-run`` nothing is unmet: the plan prints in full and exits 0 (§10, §11), so a
    recorded ``followups_published: false`` and an absent built-in alike neither ``fail`` nor
    ``end`` a plan.
    """
    if context.dry_run:
        return None
    unmet: list[UnmetPrecondition] = []
    for entry in step.requires:
        token = entry["token"]
        outcome = entry.get("on_unmet", ON_UNMET_FAIL)
        try:
            value = resolve_token(token, context)
        except UnresolvableToken as exc:
            unmet.append(UnmetPrecondition(token, exc.reason, outcome))
            continue
        if token_type(definition, token) == "bool" and value is False:
            unmet.append(UnmetPrecondition(token, FALSE_TOKEN_REASON, outcome))
    for entry in unmet:
        if entry.on_unmet == ON_UNMET_FAIL:
            return entry
    return unmet[0] if unmet else None


# --------------------------------------------------------------------------- #
# The engine-supplied keyword set (contract §4.2, Req 3)
# --------------------------------------------------------------------------- #


def engine_supplied(
    *,
    repo: TargetRepo,
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
    dry_run: bool,
    stream: bool,
) -> dict[str, Any]:
    """The nine keywords the engine assigns and a chain may never declare (§4.2, Req 3).

    Exactly :data:`aidw.chain_registry.ENGINE_SUPPLIED` (a test pins the coverage by equality,
    so a name added there fails that test rather than silently being omitted from a
    dispatch):

    * the three roots, resolved once by ``aidw.cli._roots`` and passed as the same typed
      objects the CLI's own workflow calls pass;
    * the four gate parameters at their **workflow defaults** — ``approve_all=False``,
      ``skip_gates=None``, ``deny_gates=None``, ``gate_default=None``. This function keeps
      them at those defaults; the one channel that widens them is a step's declared
      ``gates:`` policy, compiled by :func:`compile_gate_policy` at the dispatch call site
      and **only** into ``skip_gates``/``deny_gates`` (§7.2, 07-C5.3). ``approve_all`` is
      never set from a policy — it would approve gates the step did not name — and
      ``gate_default`` stays ``None``. The CLI's legacy ``--yes``/``--skip-gates``/… are
      refused on a configured chain rather than threaded in (Req 3): an operator believing
      a gate was approved when it was not is exactly the failure §7.3's authority rule
      exists to prevent;
    * ``dry_run`` and ``stream``, from the invocation. A dispatch only ever happens on a real
      run (§11 returns after printing the plan), so ``dry_run`` is ``False`` here; it is
      still supplied because §4.2 makes the pair the caller's, never config's.
    """
    return {
        "repo": repo,
        "aidt": aidt,
        "workspace": workspace,
        "approve_all": False,
        "skip_gates": None,
        "deny_gates": None,
        "gate_default": None,
        "dry_run": dry_run,
        "stream": stream,
    }


def compile_gate_policy(
    gates: Mapping[str, Any]
) -> tuple[list[str], list[str]]:
    """One step's ``gates:`` policy as ``(skip_gates, deny_gates)`` (§7.2, 07-C5.3 Req 4).

    The policy is a pure function of **one** step's already-validated
    :attr:`~aidw.chain_registry.StepDefinition.gates` mapping: ``approve`` appends the gate
    to ``skip_gates``, ``deny`` appends it to ``deny_gates`` and ``ask`` adds it to neither
    (the workflow keeps its own ``--yes``/``--gate-default``/interactive semantics).

    Two rules this function exists to keep:

    * **``approve_all`` is never produced.** ``approve_all`` approves every gate the
      workflow owns, so a step that named only ``approve-followups`` would also approve
      ``approve-implementation-pr``/``approve-fix-pr`` — exactly the decision-I1 widening
      design §8.6 forbids. ``approve`` is ``skip_gates``, uniformly, for all four gates.
    * **Nothing accumulates.** Each call returns **fresh** lists built from that one
      mapping in :data:`~aidw.chain_registry.GATE_NAMES` order (deterministic, independent
      of the declaration's key order), and the loaded mapping is read, never mutated — so a
      step's policy can never widen what another step may approve (§7.2).

    ``gates.decide``'s ``deny`` > ``approve_all`` > ``skip`` order is **not** reimplemented
    here: this only hands the two sets through the existing ``dispatch_keywords`` path.
    """
    skip: list[str] = []
    deny: list[str] = []
    for name in GATE_NAMES:
        policy = gates.get(name)
        if policy == "approve":
            skip.append(name)
        elif policy == "deny":
            deny.append(name)
    return skip, deny


def dispatch_keywords(
    run: Any, supplied: Mapping[str, Any], resolved: Mapping[str, Any]
) -> dict[str, Any]:
    """The keywords one ``run()`` receives: resolved ``args:`` plus its accepted subset.

    Contract §4.2's rule is a subtraction, and this is the call-site half of it: each
    workflow receives only the engine-supplied names **its own** ``run()`` accepts, mirroring
    :func:`aidw.chain_registry._accepted_args`. ``review.run()`` declares no
    ``skip_gates``/``deny_gates``/``gate_default``, so passing the full set would raise
    ``TypeError`` mid-chain after earlier steps had already run. Derived from
    :func:`inspect.signature` per dispatch, never a hand-maintained per-workflow table, so a
    workflow that gains a caller-supplied keyword starts receiving it with no edit here.

    A chain can never set one of these keys itself (the loader refuses them, §4.2), so the
    two mappings cannot collide.
    """
    accepted = inspect.signature(run).parameters
    keywords = {name: value for name, value in supplied.items() if name in accepted}
    keywords.update(resolved)
    return keywords


# --------------------------------------------------------------------------- #
# The record's run-id seam (Req 4)
# --------------------------------------------------------------------------- #


def produced_run_id(
    before: Sequence[state.RunState], runs_root: Path, workflow: str
) -> str | None:
    """The newest ``workflow`` run that appeared since ``before`` — observed, not read back.

    ``run()`` returns only an ``int`` and the five signatures are not changed (design §8.6),
    so the chain record's ``run_id`` is observed from ``runs/``: snapshot
    :func:`aidw.state.list_runs` before dispatch, then take the newest run of **this step's**
    workflow that the snapshot did not carry (:func:`list_runs` is directory-sorted and a run
    id begins with its UTC stamp, so the last match is the newest). No new run ⇒ ``None`` —
    a workflow that refuses before ``create_run`` produces none, exactly as a ``--dry-run``
    does, and inventing an id would mislabel a run that never happened.
    """
    seen = {run.run_id for run in before}
    fresh = [
        run
        for run in state.list_runs(runs_root)
        if run.run_id not in seen and run.workflow == workflow
    ]
    return fresh[-1].run_id if fresh else None


# --------------------------------------------------------------------------- #
# The two preflight refusals (Req 3, Req 5)
# --------------------------------------------------------------------------- #


def legacy_flag_refusal(
    chain: str, passed: Mapping[str, Any]
) -> int | None:
    """Refuse a legacy-only flag on a configured chain: exit 2, before any record (Req 3).

    ``aidw.cli.run_chain`` declares the three historical chains' flags alongside the chain
    surface, so an operator can pass one with a configured chain's name. Dropping it silently
    is the failure this refuses: ``--deny-gates approve-followups`` would leave the operator
    believing a protection is active while the chain took its gate authority from nowhere.
    ``passed`` is what the invocation received, keyed by flag spelling; a value equal to
    :data:`LEGACY_FLAG_DEFAULTS` is the default and harmless. Returns ``None`` when nothing
    was passed, else :data:`EXIT_USAGE` after printing the one message naming every flag.
    """
    offending = [
        flag
        for flag, default in LEGACY_FLAG_DEFAULTS
        if passed.get(flag, default) != default
    ]
    if not offending:
        return None
    _say("legacy_flag", error=True, chain=chain, flags=_format_flags(offending))
    return EXIT_USAGE


# --------------------------------------------------------------------------- #
# The resume surface (contract §9, design §17 Z63/Z64)
# --------------------------------------------------------------------------- #

#: The two §4.1-reserved input names the run branch is derived from (contract §9). A chain
#: declaring **both** is branch-identified by ``repo.branch_pattern``; one declaring neither
#: is identified by the invoking worktree's branch.
BRANCH_INPUTS: tuple[str, str] = ("phase", "task")


def chain_branch(
    repo: TargetRepo, definition: ChainDefinition, inputs: Mapping[str, Any]
) -> str | None:
    """The **run branch** a chain record carries (contract §9, design §17 Z63 (a)).

    ``derive_branch_name(repo.branch_pattern, phase, task)`` — the formatter ``prompt`` and
    ``implement`` already use — when the chain declares both §4.1-reserved inputs; else
    :func:`aidw.git.current_branch` of the invoking worktree; else ``None``. A
    ``derive_branch_name`` returning ``None`` (a malformed ``branch_pattern``) records
    ``None`` too, and never falls back to the worktree: the branch is provenance, and ``null``
    is the fail-closed direction — :func:`aidw.state.latest_chain_for_branch` never adopts a
    record with no recorded branch (§9), so a chain whose branch cannot be derived simply
    cannot be resumed rather than being resumed against a sibling worktree's run.

    Pure: reads the definition, the inputs and (in the fallback) git state; writes nothing.
    """
    if all(name in definition.inputs for name in BRANCH_INPUTS):
        phase = inputs.get("phase")
        task = inputs.get("task")
        if not isinstance(phase, str) or not isinstance(task, str):
            # A declared-but-supplied value is a ``string`` by §4.1, so this is the hand-built
            # caller case; formatting a ``None`` into the pattern would invent a branch name.
            return None
        return derive_branch_name(repo.branch_pattern, phase=phase, task=task)
    return git.current_branch(repo.root)


def branch_label(branch: str | None) -> str:
    """A run branch for a message: the backticked name, or the fail-closed ``null`` case."""
    if branch is None:
        return "none (`null` never adopts, §9)"
    return f"`{branch}`"


def _render_inputs(inputs: Mapping[str, Any]) -> str:
    """A chain's inputs for a refusal: ``phase='07', task='C6.1'`` or ``none``."""
    if not inputs:
        return "none"
    return ", ".join(f"{name}={value!r}" for name, value in inputs.items())


def _render_plan(entries: Sequence[tuple[str, str, str | None]]) -> str:
    """A step plan for a refusal: ``[a:workflow/implement, b:gate]``.

    The three fields the resume match compares (§9: step ids, types and workflows, in order)
    and that ``_row`` keys on, so a drift names itself — a changed id, a changed type, a
    changed workflow or a changed count all show up as a different bracketed list.
    """
    if not entries:
        return "[no steps]"
    return "[" + ", ".join(
        f"{step_id}:{step_type}" + (f"/{workflow}" if workflow else "")
        for step_id, step_type, workflow in entries
    ) + "]"


def resume_mismatch(
    record: ChainRecord,
    chain: str,
    plans: Sequence[ChainStepPlan],
    inputs: Mapping[str, Any],
) -> str | None:
    """Why ``record`` cannot be resumed by this invocation, or ``None`` (contract §9).

    The chain, the resolved **inputs** and the **recorded step plan** are part of the match,
    so an engine refuses a record it cannot line up row for row rather than resuming it and
    failing at :func:`_row`'s ``ChainFieldError`` (design §17 Z63 (c)). Every comparison is
    against a *published* form — :func:`aidw.state.published_inputs` for inputs (a ``path``
    input is a :class:`pathlib.Path` at the CLI and a string in the record, Z50), and
    ``id``/``type``/``workflow`` in order for the plan — so a valid resume never mismatches
    and a drifted one always does. Pure: reads its arguments, formats a reason, calls no tool.
    """
    if record.chain != chain:
        return f"its record is for chain `{record.chain}`, not `{chain}`"
    supplied = state.published_inputs(inputs)
    if record.inputs != supplied:
        return (
            f"its recorded inputs {_render_inputs(record.inputs)} differ from this "
            f"invocation's {_render_inputs(supplied)}"
        )
    recorded = [(row.id, row.type, row.workflow) for row in record.steps]
    expected = [(plan.id, plan.type, plan.workflow) for plan in plans]
    if recorded != expected:
        return (
            f"its recorded step plan {_render_plan(recorded)} differs from the chain's "
            f"{_render_plan(expected)}"
        )
    return None


def from_step_index(definition: ChainDefinition, step_id: str) -> int | None:
    """The index of the step ``--from`` names, or ``None`` when the chain has no such step.

    A chain ``--from`` takes a **step id**, never a workflow stage name (§9): the two are
    different namespaces and the pair must never be passed through to a workflow, which is
    why this engine's own keyword is named ``from_step`` and not ``from_stage``.
    """
    for index, step in enumerate(definition.steps):
        if step.id == step_id:
            return index
    return None


def first_not_succeeded(record: ChainRecord) -> int | None:
    """The index of the first row whose recorded status is not ``succeeded`` (§9).

    ``ChainStepRow.succeeded`` is the one predicate: a ``running`` row left by a killed
    process, a ``failed`` row, a ``skipped`` row and a ``planned`` row all resume, and only a
    recorded :data:`aidw.state.SUCCEEDED` is skipped (§12: ``--resume`` skipping succeeded
    rows is the chain layer's *only* skip). ``None`` means every row succeeded — the exit-0
    no-op of §10.
    """
    for index, row in enumerate(record.steps):
        if not row.succeeded:
            return index
    return None


def recorded_artifacts(record: ChainRecord) -> dict[str, dict[str, Path]]:
    """Every artifact the record already carries, keyed by step id (contract §6/§9).

    A resumed chain must seed :attr:`ChainContext.artifacts` from the record: the ``step``
    resolver reads **the recorded path** and nothing else, so without the seed every later
    ``<step>.output.<key>`` on a resume is exit 4 ("has recorded no artifacts in this run")
    even though the step succeeded. Seeding is not trusting: ``_resolve_step_token`` still
    re-evaluates ``Path.exists()`` on the recorded path (§6's re-evaluation — a vanished
    artifact stops the chain again at exit 4 rather than resolving a silent path). Pure: the
    record is read, never mutated, and no path is stat-ed here.
    """
    seeded: dict[str, dict[str, Path]] = {}
    for row in record.steps:
        if row.artifacts is None:
            continue
        seeded[row.id] = {
            str(name): Path(str(path)) for name, path in row.artifacts.items()
        }
    return seeded


def legacy_resume_refusal(
    chain: str, *, resume: bool, from_step: str | None
) -> int | None:
    """Refuse ``--resume``/``--from`` on a legacy chain: exit 2, before any dispatch (§9).

    The three historical chains are positional commands with **no chain record**, so there is
    nothing to adopt, and H13 forbids forwarding their flags into a workflow (a chain
    ``--from`` is a step id; a workflow ``--from`` is a stage runtime name). Same pre-dispatch
    seat and same return convention as :func:`legacy_flag_refusal`: ``None`` when neither flag
    was given, else :data:`EXIT_USAGE` after the one message naming them.
    """
    given = {"--resume": resume, "--from": from_step is not None}
    flags = [flag for flag, passed in given.items() if passed]
    if not flags:
        return None
    _say("legacy_resume", error=True, chain=chain, flags=_format_flags(flags))
    return EXIT_USAGE


# --------------------------------------------------------------------------- #
# The engine
# --------------------------------------------------------------------------- #


def chains_root(workspace: WorkspacePaths) -> Path:
    """``<state root>/<repo-slug>/chains`` — the chain records' root (contract §8).

    :attr:`aidw.paths.WorkspacePaths.state_root` is already ``<state base>/<repo_slug>``
    (design §9.1), so this is the contract's path with no second slug composition, and it is
    machine-local: no chain record is ever written into a working tree.
    """
    return workspace.state_root / "chains"


def _plan_steps(definition: ChainDefinition) -> list[ChainStepPlan]:
    """The plain descriptors :func:`aidw.state.create_chain_run` takes (design §17 Z50).

    ``aidw.state`` imports nothing from ``aidw``, so the engine adapts its loaded
    :class:`~aidw.chain_registry.StepDefinition` models into ``ChainStepPlan`` here — the one
    place that coupling belongs.
    """
    return [
        ChainStepPlan(id=step.id, type=step.type, workflow=step.workflow)
        for step in definition.steps
    ]


def _render_args(resolved: Mapping[str, Any]) -> str:
    """A step's resolved arguments for the ``--dry-run`` plan line (§11)."""
    if not resolved:
        return "none"
    return ", ".join(f"{name}={value!r}" for name, value in resolved.items())


def _row(record: ChainRecord, step_id: str) -> ChainStepRow:
    """The record's row for ``step_id`` — a loaded chain's rows are its plan's, in order."""
    row = record.step(step_id)
    if row is None:
        raise ChainFieldError(
            f"chain `{record.chain}`: the record has no row for step `{step_id}` "
            "(a chain record is built from the chain's own steps)"
        )
    return row


# --------------------------------------------------------------------------- #
# The `gate` step (contract §3.2, design §17 Z55)
# --------------------------------------------------------------------------- #

#: §3.2's four-key ``gate`` mapping, in order, taken from :class:`aidw.gates.GateOutcome`
#: (design §17 Z50). **Never** :class:`aidw.state.GateRecord`: its ``decision``/``at`` names
#: belong to the workflow run record, and ``dataclasses.asdict`` on it would record the wrong
#: vocabulary on a chain row (§3.2, Z55 (c)). Pinned by test, so a fifth key cannot appear.
GATE_MAPPING_KEYS: tuple[str, ...] = ("name", "approved", "mechanism", "detail")


def gate_summary(chain: str, step: str, gate: str) -> str:
    """``chain <chain> step <id> — checkpoint <gate>``: §3.2's **derived** summary.

    Never a config key (Z55 (b)): a ``gate`` step's declaration stays the closed
    ``id``/``gate``/``requires`` shape (§3), so the chain, the step and the free-form
    ``gate:`` name are the only material a summary can be built from. One function, so the
    engine and its tests cannot disagree about the string ``gates.decide`` prints.
    """
    return f"chain {chain} step {step} — checkpoint {gate}"


def gate_mapping(outcome: gates.GateOutcome) -> dict[str, Any]:
    """The Z50 four keys of one gate decision, read off ``decide``'s own outcome.

    ``name``/``approved``/``mechanism``/``detail`` exactly — the same dataclass the workflows
    record — so a chain row and a ``state.json`` gate record can never describe one decision
    two ways. No ``skip_reason``: a denial is a decision, not a skip (that is C5.2's seat).
    """
    return {key: getattr(outcome, key) for key in GATE_MAPPING_KEYS}


def _run_gate_step(
    definition: ChainDefinition,
    step: StepDefinition,
    record: ChainRecord,
    directory: Path,
    decide: Callable[..., gates.GateOutcome],
) -> int:
    """Pause at one ``gate`` step and record its decision (contract §3.2, Req 5/Req 8).

    The checkpoint's authority is a configured chain's own: no ``--yes``/``--skip-gates``/
    ``--deny-gates``/``--gate-default`` reaches it (§11, Z52), so ``decide`` is called with
    ``approve_all=False``, ``skip=None``, ``deny=None``, ``gate_default=None`` and its
    ``noninteractive`` left at ``None`` — the real TTY detection applies, and a non-interactive
    session fails closed inside :func:`aidw.gates.decide` exactly as §6 says (Z55 (a)).
    ``gate_name`` is the step's free-form ``gate:`` value and ``summary`` is
    :func:`gate_summary`; the engine prints no summary of its own — ``decide`` already prints
    ``=== Gate: <name> ===``, the summary and the prompt.

    The row is marked ``running`` and saved **before** ``decide`` (mirroring the ``workflow``
    branch's pre-dispatch save), so a process killed at the prompt leaves a ``running`` row on
    disk and ``--resume`` re-runs it rather than treating it as success (§8, Z50). An
    approval is :data:`aidw.state.SUCCEEDED` with exit 0 and the chain continues; a denial is
    :data:`aidw.state.FAILED` with :data:`EXIT_DENIED` and stops the chain — no sixth status,
    and ``run_id``/``args`` stay ``None`` because a gate runs no workflow (§8, Z55 (c)).
    """
    gate = step.gate
    if gate is None:
        # A loaded chain cannot reach this (the loader makes `gate` mandatory for the type,
        # §3/§7.1); a hand-built descriptor fails closed rather than prompting for `None`.
        raise ChainFieldError(
            f"chain `{definition.name}`: step `{step.id}` is a `gate` step with no gate name"
        )
    row = _row(record, step.id)
    row.status = state.RUNNING
    row.started_at = state.utcnow_iso()
    state.save_chain(directory, record)

    outcome = decide(
        gate,
        gate_summary(definition.name, step.id, gate),
        approve_all=False,
        skip=None,
        deny=None,
        gate_default=None,
    )

    row.gate = gate_mapping(outcome)
    row.ended_at = state.utcnow_iso()
    if outcome.approved:
        row.status = state.SUCCEEDED
        row.exit_code = EXIT_OK
        state.save_chain(directory, record)
        _say("gate", gate=outcome.name, mechanism=outcome.mechanism)
        return EXIT_OK

    row.status = state.FAILED
    row.exit_code = EXIT_DENIED
    state.save_chain(directory, record)
    _say(
        "gate_denied",
        error=True,
        chain=definition.name,
        step=step.id,
        gate=outcome.name,
        mechanism=outcome.mechanism,
    )
    return EXIT_DENIED


# ---------------------------------------------------------------------------
# The `script` step (contract §3.3, design §17 Z57/Z58)
# ---------------------------------------------------------------------------


def _script_mapping(step: StepDefinition) -> Mapping[str, Any]:
    """A ``script`` step's declared inner mapping, or fail closed on a hand-built descriptor.

    A loaded chain always carries one (the loader makes ``script`` the step's discriminator and
    requires ``run``/``cwd``), so this raises rather than treating an absent mapping as "no
    argv" — dispatching nothing and reporting success would be a silent no-op.
    """
    if not isinstance(step.script, Mapping):
        raise ChainFieldError(
            f"step `{step.id}` is a `script` step with no script mapping"
        )
    return step.script


def _script_argv(step: StepDefinition) -> list[str]:
    """The declared ``run:`` argv list — the value handed to :func:`subprocess.run` directly.

    Never a string and never ``shell=True``: the loader already refuses anything but a
    non-empty list of strings (§3.3), and this returns a **copy** so a dispatch cannot mutate
    the definition (purity). ``shlex.join`` is used for display only, in the plan line.
    """
    run = _script_mapping(step).get("run")
    if not isinstance(run, list) or not run or not all(
        isinstance(item, str) for item in run
    ):
        raise ChainFieldError(
            f"step `{step.id}` is a `script` step whose `run` is not a non-empty argv list"
        )
    return list(run)


def _script_artifacts(step: StepDefinition, cwd: Path) -> dict[str, Path]:
    """The declared ``artifacts`` resolved **against** ``cwd``, ``{name: cwd/<relpath>}``.

    The loader has already refused an absolute value and one with a ``..`` component
    (:func:`aidw.chain_registry._is_artifact_path`, Z57 (b)), so joining here stays under
    ``cwd`` — never ``Path.joinpath``'s absolute-wins rule and never a process-cwd fallback.
    The values are resolved once, when the step runs, and both recorded and handed to later
    steps, so the record and the token cannot disagree.
    """
    declared = _script_mapping(step).get("artifacts") or {}
    return {
        str(name): Path(cwd) / str(relpath)
        for name, relpath in dict(declared).items()
    }


def _script_env(
    step: StepDefinition,
    *,
    repo: TargetRepo,
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
    run_id: str,
) -> dict[str, str]:
    """The child environment: exactly the four reserved names plus the declared pairs (§3.3).

    An **allowlist**, never ``os.environ`` passthrough (``AGENTS.md``'s no-secrets rule). The
    four values are design §17 Z58's, one per name, and never the operator's:

    * ``AIDW_REPO_ROOT`` — ``repo.root``, the control worktree: repo *identity*, constant for
      the chain (the step's own ``cwd`` says where the process runs).
    * ``AIDW_STATE_DIR`` — ``workspace.state_root.parent``, the **pre-slug base**. The name is
      read as a base (``aidw.paths._state_base``), so the slugged ``state_root`` would resolve
      as ``<base>/<slug>/<slug>`` in a nested ``aidw`` invocation.
    * ``AIDW_SCRIPTS_DIR`` — ``aidt.scripts_dir``, byte-identical to the stage seam's value, so
      one name never means two directories.
    * ``AIDW_RUN_ID`` — the **chain** run id (``run_id``), the only identity naming a record
      that exists. A misuse by a script running ``aidw gate run`` then fails loud at exit 2
      rather than silently recording against a phantom run.

    The declared pairs are literal strings the loader already validated (no reserved name, no
    token value), so ``update`` cannot shadow a reserved one.
    """
    values = {
        REPO_ROOT_ENV_VAR: str(repo.root),
        STATE_DIR_ENV_VAR: str(workspace.state_root.parent),
        SCRIPTS_DIR_ENV_VAR: str(aidt.scripts_dir),
        RUN_ID_ENV_VAR: run_id,
    }
    # Ordered by SCRIPT_ENV_NAMES, so the child environment's order is one declaration and a
    # plan line reads the same on every run. A name here without a value is a code bug the
    # script suite catches (it asserts the four names and their values one by one).
    env = {name: values[name] for name in SCRIPT_ENV_NAMES}
    declared = dict(_script_mapping(step).get("env") or {})
    env.update({str(name): value for name, value in declared.items()})
    return env


def _render_env(env: Mapping[str, str]) -> str:
    """The ``--dry-run`` plan's environment column, in the map's declared order."""
    return ", ".join(f"{name}={value}" for name, value in env.items())


def _declared_cwd_name(step: StepDefinition) -> str:
    """The step's declared ``cwd:`` token, for a message (a loaded chain always has one)."""
    return str(_script_mapping(step).get("cwd"))


def _script_cwd(
    step: StepDefinition,
    repo: TargetRepo,
    workspace: WorkspacePaths,
    inputs: Mapping[str, Any],
) -> Path:
    """Resolve the step's declared ``cwd:`` to a worktree (§3.3, Req 1/Req 7).

    ``control_worktree`` is ``repo.root`` with no discovery at all; the other two go through
    :mod:`aidw.discovery`, which raises :class:`~aidw.discovery.DiscoveryError` for an absent
    worktree, a failed ``gh`` or no recorded PR — the caller turns it into **exit 4**, never a
    traceback (§10's table is closed). A value outside the three names cannot come from a
    loaded chain; it fails closed rather than falling back to the process cwd.
    """
    name = _declared_cwd_name(step)
    if name == "control_worktree":
        return Path(repo.root)
    if name == "task_worktree":
        return discovery.task_worktree(repo, workspace, inputs)
    if name == "pr_worktree":
        return discovery.pr_worktree(repo, workspace, inputs)
    raise ChainFieldError(
        f"step `{step.id}` declares `cwd: {name}`, which is not one of "
        "`control_worktree`, `task_worktree`, `pr_worktree`"
    )


def _planned_script_cwd(
    step: StepDefinition,
    repo: TargetRepo,
    workspace: WorkspacePaths,
    inputs: Mapping[str, Any],
) -> str:
    """The plan line's ``cwd``: a resolved path, or :data:`UNKNOWN_DRY_RUN` (§11, §5.4).

    ``cwd: pr_worktree`` is rendered **before** any resolution, so a plan costs no ``gh pr
    view`` — the same rule the built-in token follows (§5.4). A ``task_worktree`` that cannot
    be found is the same unknown: a plan prints every step and exits 0, so an absent worktree
    must not stop it.
    """
    if _declared_cwd_name(step) == "pr_worktree":
        return UNKNOWN_DRY_RUN
    try:
        return str(_script_cwd(step, repo, workspace, inputs))
    except (discovery.DiscoveryError, ChainFieldError):
        return UNKNOWN_DRY_RUN


def _stream_filename(step_id: str, suffix: str) -> str:
    """One captured stream's filename under the chain run directory (§3.3).

    Derived from the step id — unique within its chain and readable beside ``chain.json`` —
    with path separators replaced so an id can never point outside the record directory. The
    filename only distinguishes two streams; the record is the authority for what ran.

    The replacement is percent-encoding, not flattening (review follow-up #229): a step id
    only has to be a non-empty string, so ``a/b`` and ``a_b`` are both valid ids of one
    chain, and a ``_`` substitution would map both to ``a_b.stdout.txt`` — the second step
    silently overwriting the first's captured streams. Escaping ``%`` first (to ``%25``)
    keeps the mapping injective: an id already containing an escape sequence can never
    collide with one that produced it.
    """
    safe = step_id.replace("%", "%25").replace("/", "%2F").replace("\\", "%5C")
    return f"{safe}{suffix}"


def _write_stream(directory: Path, filename: str, text: str | None) -> None:
    """Publish one captured stream beside ``chain.json`` (:data:`SCRIPT_STDOUT_SUFFIX`)."""
    (Path(directory) / filename).write_text(text or "", encoding="utf-8")


def _run_script_step(
    definition: ChainDefinition,
    step: StepDefinition,
    record: ChainRecord,
    directory: Path,
    *,
    inputs: Mapping[str, Any],
    repo: TargetRepo,
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
) -> tuple[int, dict[str, Path] | None]:
    """Run one ``script`` step out-of-process and record what it produced (§3.3).

    Returns the step's exit code **unchanged** (§10: a script's arbitrary code is returned as
    it is) and the artifacts it was told to produce, or ``(EXIT_REFUSED, None)`` when its
    declared ``cwd`` cannot be resolved — that is the chain layer's code, so the row stays
    ``planned`` (the step never ran) exactly as an unresolvable ``args:`` token does.

    The row goes ``running`` **before** the subprocess, so a killed process leaves an accurate
    record (§8, Z50). Afterwards the row carries the status, the exit code, the resolved
    ``artifacts`` map (``null`` until now, Z57 (a)) and the `ended_at` time, and the two
    captured streams sit beside ``chain.json``. A launcher failure (``OSError``, a missing
    executable) is a ``failed`` row at :data:`EXIT_REFUSED` with the reason printed: §10 has no
    code for "could not start", and a traceback would be outside its closed set.
    """
    row = _row(record, step.id)
    argv = _script_argv(step)
    child_env = _script_env(
        step, repo=repo, aidt=aidt, workspace=workspace, run_id=record.chain_run_id
    )
    try:
        cwd = _script_cwd(step, repo, workspace, inputs)
    except discovery.DiscoveryError as exc:
        _say(
            "script_cwd",
            error=True,
            chain=definition.name,
            step=step.id,
            cwd=_declared_cwd_name(step),
            reason=exc.reason,
        )
        return EXIT_REFUSED, None

    artifacts = _script_artifacts(step, cwd)
    row.status = state.RUNNING
    row.started_at = state.utcnow_iso()
    state.save_chain(directory, record)

    try:
        completed = subprocess.run(
            argv,
            cwd=cwd,
            env=child_env,
            capture_output=True,
            text=True,
            # A repo-owned executable can emit bytes that are not valid UTF-8; refusing to
            # decode them would raise outside §10's closed set, so the capture stores them
            # lossily instead (the record still shows it ran, and the exit code is unchanged).
            errors="replace",
            check=False,
            shell=False,
        )
        code = completed.returncode
        stdout, stderr = completed.stdout, completed.stderr
    except OSError as exc:
        code, stdout, stderr = EXIT_REFUSED, "", str(exc)
        _say(
            "script_launch",
            error=True,
            chain=definition.name,
            step=step.id,
            argv=shlex.join(argv),
            cwd=str(cwd),
            reason=str(exc),
        )

    _write_stream(directory, _stream_filename(step.id, SCRIPT_STDOUT_SUFFIX), stdout)
    _write_stream(directory, _stream_filename(step.id, SCRIPT_STDERR_SUFFIX), stderr)

    row.artifacts = {name: str(path) for name, path in artifacts.items()}
    row.exit_code = code
    row.ended_at = state.utcnow_iso()
    row.status = state.SUCCEEDED if code == EXIT_OK else state.FAILED
    state.save_chain(directory, record)

    if code == EXIT_OK:
        # A script step has no workflow; the workflow column carries its type so one
        # `MESSAGES` row still describes every dispatched step (C6.2 pins the strings).
        _say("step", chain=definition.name, step=step.id, workflow="script")
    else:
        # §13/Z66 (2): the stop names the chain, the step and the code and goes to stderr —
        # the same stream every other refusal uses. `script` fills the workflow slot.
        _say(
            "stopped",
            error=True,
            chain=definition.name,
            step=step.id,
            workflow="script",
            code=code,
        )
    return code, artifacts


def run_chain(
    definition: ChainDefinition,
    inputs: Mapping[str, Any],
    *,
    repo: TargetRepo,
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
    dry_run: bool = False,
    stream: bool = False,
    workflows: Mapping[str, Any] | None = None,
    decide: Callable[..., gates.GateOutcome] | None = None,
    resume: bool = False,
    from_step: str | None = None,
) -> int:
    """Run one configured chain's steps in declared order (Req 1).

    Returns the chain's exit code (§10): ``0`` when every step succeeded, or the **first**
    non-zero step exit **unchanged** — a step's ``1``/``2``/``3``/``4`` keep design §14's
    meaning and a ``script`` step's arbitrary code is returned as it is. The chain layer's own
    codes are :data:`EXIT_USAGE` (a legacy flag on a configured chain) and :data:`EXIT_REFUSED`
    (an unmet ``requires:`` entry, a step whose ``args:`` cannot resolve, a ``script`` step
    whose declared ``cwd`` cannot be resolved, or one that could not be launched), each before
    or instead of dispatching the step; an all-``end`` unmet set returns ``0`` (§6).

    Each step's ``requires:`` is evaluated **before** it is dispatched (:func:`unmet_precondition`,
    §6): ``fail`` — the default — stops the chain at exit 4 naming step, token and why, and
    ``end`` ends it by design at exit 0. A stopped step is never dispatched, so its row stays
    ``planned``: exit 4 is the chain layer's code, not a step's, and a ``failed`` row would
    fabricate an attempt that never happened (§8, Z50). The graceful ``end`` prints its
    ``unmet_end`` line on **stderr** and is the one path that then prints ``chain complete.``
    on stdout (§13); a chain whose every step succeeded prints its last outcome row and
    nothing more, so that line is never a success banner.

    The record exists **before** the first step on a real run (:func:`aidw.state.create_chain_run`)
    and each row is updated through :func:`aidw.state.save_chain` under ``chain.json.lock``
    after each step — status, exit code, the observed ``run_id`` and the resolved ``args``
    (contract §8). ``--dry-run`` builds the same record through
    :func:`aidw.state.planned_chain_run` and publishes neither it nor its directory (§11,
    design §9.4), so a plan can never become a ``--resume`` target.

    ``resume`` adopts the **newest** chain record whose chain and run branch both match
    (:func:`aidw.state.latest_chain_for_branch`) and starts at its first row that is not
    ``succeeded`` (:func:`first_not_succeeded`); a record whose chain, inputs or published
    step plan do not match, or no record at all, is exit 2 before any dispatch
    (:func:`resume_mismatch`). ``from_step`` names a **step id** — never a workflow stage
    name, so this keyword is deliberately not called ``from_stage`` and is never forwarded
    into a workflow (H13, contract §9): with ``resume`` it continues the adopted record in
    that run id, without it a **new** record starts with the steps before the named one left
    ``planned``. The named step is **forced** to run again even when its row is ``succeeded``
    (it takes precedence over the first-not-succeeded rule); every later row keeps §12's rule,
    so only a ``succeeded`` row is skipped. A resumed or ``--from``-started step is a fresh
    workflow run, its failed attempt archived first
    (:meth:`aidw.state.ChainStepRow.archive_attempt`). The run branch
    (``derive_branch_name`` over the chain's reserved ``phase``/``task`` inputs, else the
    worktree's branch, else ``None``) is recorded on every new record, so a later resume can
    select by it (§9, Z63 (a)).

    A ``gate`` step (:func:`_run_gate_step`, contract §3.2) pauses at its checkpoint and
    returns :data:`EXIT_DENIED` on a denial — §10's blocked-needs-a-human code — after
    recording the four-key mapping (design §17 Z50) and marking the row ``failed``. Its
    ``requires:`` is evaluated **before** the checkpoint like any other step's, so a step
    stopped there never prompts.

    A ``script`` step (:func:`_run_script_step`, contract §3.3) runs its declared argv list
    out-of-process under the four-name allowlist, captures both streams beside ``chain.json``,
    records the resolved ``artifacts`` on its row (Z57 (a)) and folds them into the frozen
    context, so a later step's ``<step>.output.<name>`` reads **the recorded path** rather than
    re-deriving a worktree. It is never memoized (§12) and never consulted for verification.

    A ``workflow`` step's declared ``gates:`` policy (07-C5.3) is compiled **per dispatch**
    by :func:`compile_gate_policy` into ``skip_gates``/``deny_gates`` — never
    ``approve_all`` — and an ``approve: approve-followups`` step prints decision I1's
    ``chain:  auto-approving …`` line through :func:`_say`. The authority check itself is
    the loader's (§7.3): an unlicensed protected-gate ``approve`` is exit 2 before this
    function is reached, so no chain record exists for it.

    ``workflows`` is the injected seam (defaults to :data:`aidw.chain_wiring.WORKFLOWS`, the
    one five-module mapping), ``decide`` is the ``gate`` step's (defaults to
    :func:`aidw.gates.decide`, so a test can capture the exact authority arguments and the
    outcome it returns — the "authority is the workflow defaults" claim of Z55 (a) is
    otherwise unprovable), and ``inputs`` is the chain's complete typed input set from
    :func:`aidw.cli._resolve_chain_inputs`. None is mutated, and the frozen
    :class:`ChainContext` handed to every resolver is built from them rather than replacing
    them, so a token can never write back what a later step reads.
    """
    gate_decider = gates.decide if decide is None else decide
    modules = WORKFLOWS if workflows is None else workflows

    root = chains_root(workspace)
    plans = _plan_steps(definition)

    # §9: a chain `--from` names a **step id** — never a workflow stage name — and is
    # validated before anything runs or is written, under `--dry-run` too (validation is not
    # dry-run-gated, so a plan is never printed for a step the chain does not have).
    start_index = 0
    if from_step is not None:
        named = from_step_index(definition, from_step)
        if named is None:
            _say(
                "unknown_from_step",
                error=True,
                chain=definition.name,
                step=from_step,
                steps=_render_plan(
                    [(step.id, step.type, step.workflow) for step in definition.steps]
                ),
            )
            return EXIT_USAGE
        start_index = named

    # One frozen context for the whole chain: the roots and inputs a built-in resolves
    # against, plus the mode (§5.4). Resolving a token reads it, never writes it.
    context = ChainContext(
        repo=repo, aidt=aidt, workspace=workspace, inputs=inputs, dry_run=dry_run
    )

    if dry_run:
        # §11: the plan prints and nothing is written. `planned_chain_run` mints no id and
        # creates no directory, and it is the same record shape a real run publishes — so a
        # dry run can never disagree with the record about what a chain carries.
        # `--resume` adopts nothing here (Req 9 / H1.2's "no matching run plans fresh"): a plan
        # prints the fresh ordered plan and writes nothing, so it can never become an
        # adoption target or disturb the record a later resume adopts. The run branch is
        # deliberately **not** computed: §11 says a plan spawns nothing, and the fallback
        # costs a `git branch --show-current` process. A plan records no branch, and it
        # writes no record for one to be missing from.
        planned = state.planned_chain_run(
            root, definition.name, inputs, plans, branch=None
        )
        for row, step in zip(planned.steps, definition.steps, strict=True):
            if step.type == "script":
                # §3.3/§11: argv, cwd and the environment additions are **printed** and
                # nothing is spawned. `pr_worktree` renders unknown before any `gh` call, and
                # the planned run id is what the child would receive (the plan mints no id).
                _say(
                    "script_plan",
                    chain=definition.name,
                    step=row.id,
                    argv=shlex.join(_script_argv(step)),
                    cwd=_planned_script_cwd(step, repo, workspace, inputs),
                    env=_render_env(
                        _script_env(
                            step,
                            repo=repo,
                            aidt=aidt,
                            workspace=workspace,
                            run_id=planned.chain_run_id,
                        )
                    ),
                )
                continue
            if step.type == "gate":
                # §3.2/§11: the checkpoint is **named** in the plan and nothing is prompted —
                # `decide` is never called, so a plan cannot block on a human and exits 0.
                _say(
                    "gate_plan",
                    chain=definition.name,
                    step=row.id,
                    gate=step.gate or "-",
                )
                continue
            _say(
                "plan",
                chain=definition.name,
                step=row.id,
                type=row.type,
                workflow=row.workflow or "-",
                args=_render_args(resolve_args(step, context)),
            )
        return EXIT_OK

    # §9's run branch, computed once for the record a real run writes and for the resume
    # selection: `derive_branch_name` over the chain's reserved `phase`/`task` inputs, else
    # the invoking worktree's branch, else `None` (a `null` branch never adopts).
    branch = chain_branch(repo, definition, inputs)

    record: ChainRecord
    adopted: ChainRecord | None = None
    if resume:
        # §9's selection: the newest record whose chain **and branch** both match. The lookup
        # never matches a `null` branch, so a detached invocation with only a `null`-branch
        # record finds nothing and refuses below rather than adopting a sibling's run.
        adopted = state.latest_chain_for_branch(root, definition.name, branch)
        if adopted is None:
            _say(
                "resume_no_record",
                error=True,
                chain=definition.name,
                branch=branch_label(branch),
            )
            return EXIT_USAGE
        mismatch = resume_mismatch(adopted, definition.name, plans, inputs)
        if mismatch is not None:
            # §9/§10: a record whose chain, inputs or published step plan do not match is the
            # same exit-2 mismatch as "no record" — never `_row`'s ChainFieldError traceback,
            # and never a re-dispatch of rows this invocation cannot line up (Z63 (c)).
            _say(
                "resume_mismatch",
                error=True,
                chain=definition.name,
                chain_run_id=adopted.chain_run_id,
                reason=mismatch,
            )
            return EXIT_USAGE
        _say(
            "resume_adopted",
            chain=definition.name,
            chain_run_id=adopted.chain_run_id,
            branch=branch_label(branch),
        )
        if from_step is None:
            position = first_not_succeeded(adopted)
            if position is None:
                # §10: every row `succeeded` — an exit-0 no-op. The adoption line is the whole
                # output: nothing is re-dispatched and the record is not rewritten.
                return EXIT_OK
            start_index = position
        record = adopted
        # §6/§9: the recorded artifacts are the **only** source for a later
        # `<step>.output.<key>`; without this seed every one of them is exit 4 on a resume
        # even though the step succeeded. `_resolve_step_token` still re-evaluates the path.
        context = replace(context, artifacts=recorded_artifacts(adopted))
    else:
        # `--from` alone mints a **new** record (§9): the steps before the named one stay
        # `planned` in it (they were not attempted) and any earlier record stays on disk,
        # uncontinued.
        record = state.create_chain_run(
            root, definition.name, inputs, plans, branch=branch
        )
    directory = state.chain_dir(root, record.chain_run_id)
    runs_root = workspace.state_root / "runs"

    # `--from` **forces** the named step to run again even when its row is `succeeded`
    # (§9's "taking precedence over the first-not-succeeded rule"; design §9.4's force rule
    # applies to the named step only). Every row **after** it keeps §12's rule: only a
    # `succeeded` row is skipped, so the chain layer's single memoization skip is unchanged.
    forced_index = start_index if from_step is not None else None

    for index, step in enumerate(definition.steps):
        if index < start_index:
            # Before the resumed/named step: not attempted in this record and never
            # dispatched (the rows stay `planned` for `--from`, `succeeded` for a resume).
            continue
        row = _row(record, step.id)
        if row.succeeded and index != forced_index:
            # §12: a `succeeded` row is the chain layer's **only** skip, and only a resume can
            # reach one. Its recorded artifacts were seeded above, so a later step's
            # `<step>.output.<key>` still resolves — and is re-evaluated on `Path.exists()`.
            _say(
                "resume_skipped",
                chain=definition.name,
                step=step.id,
                workflow=row.workflow or step.type,
            )
            continue
        # §8: a resumed chain **appends**. Archiving before the re-dispatch keeps the failed
        # attempt visible beside the new one; it returns `None` for a `planned` row with no
        # observation, which is correct and must not be fabricated (Z50's `archive_attempt`).
        row.archive_attempt()

        unmet = unmet_precondition(definition, step, context)
        if unmet is not None and unmet.on_unmet == ON_UNMET_END:
            # §6/§10: the chain ends early **by design** at exit 0 — the "there is nothing
            # to do" outcome — and the step is never dispatched, so its row stays `planned`
            # (an `end`ed step did not attempt anything; `skip_reason` is C5.1/C5.2's).
            _say(
                "unmet_end",
                error=True,
                chain=definition.name,
                step=step.id,
                token=unmet.token,
                reason=unmet.reason,
            )
            # §13/Z66 (3): `chain complete.` follows the graceful end **and nothing else** —
            # never a general success banner (§13's third rule).
            _say("complete")
            return EXIT_OK
        if unmet is not None:
            # §6's default: a preflight/safety refusal at exit 4 naming step, token and why.
            _say(
                "unmet",
                error=True,
                chain=definition.name,
                step=step.id,
                token=unmet.token,
                reason=unmet.reason,
            )
            return EXIT_REFUSED

        try:
            resolved = resolve_args(step, context)
        except UnresolvableToken as exc:
            # Req 6/§10: exit 4 naming the step, the token and why. The row stays `planned` —
            # the step was never dispatched, so recording a failure would fabricate an
            # attempt that did not happen (§8's status vocabulary) and exit 4 is the chain
            # layer's code, not a step's.
            _say(
                "token",
                error=True,
                chain=definition.name,
                step=step.id,
                token=exc.token,
                reason=exc.reason,
            )
            return EXIT_REFUSED

        if step.type == "script":
            # §3.3: out-of-process, `cwd` from the three tokens, the child environment an
            # allowlist. A non-zero exit is returned unchanged, so the chain stops with the
            # script's own code; the artifacts it was told to produce are recorded on the row
            # and become this run's `step` tokens for every later step.
            code, produced = _run_script_step(
                definition,
                step,
                record,
                directory,
                inputs=inputs,
                repo=repo,
                aidt=aidt,
                workspace=workspace,
            )
            if produced is not None:
                context = replace(
                    context,
                    artifacts={**context.artifacts, step.id: produced},
                )
            if code != EXIT_OK:
                return code
            continue

        if step.type == "gate":
            # §3.2: the row is `running` on disk before the prompt (inside the helper), and a
            # denial stops the chain at exit 3. A gate step has no `args:`/`run_id`, so the
            # workflow dispatch below is never reached for it.
            code = _run_gate_step(definition, step, record, directory, gate_decider)
            if code != EXIT_OK:
                return code
            continue

        run = modules[step.workflow].run
        # §7.2 (07-C5.3): the step's declared policy is the **only** channel that widens
        # what this dispatch approves — compiled here, at the call site, into the two sets
        # the workflow already accepts. `None` (not `[]`) keeps the workflow's own defaults
        # when the step declares no policy for a gate, and `approve_all` stays `False`.
        skip_gates, deny_gates = compile_gate_policy(step.gates)
        for gate in ANNOUNCED_AUTO_APPROVALS:
            if gate in skip_gates:
                # Decision I1's observable line (§7.3), through the one `MESSAGES` table.
                # Announced only for a step that actually runs: an `on_unmet: end` step
                # returns above, so an approval that is never applied is never announced.
                _say("auto_approving", gate=gate, step=step.id)
        supplied = engine_supplied(
            repo=repo,
            aidt=aidt,
            workspace=workspace,
            dry_run=context.dry_run,
            stream=stream,
        )
        supplied["skip_gates"] = skip_gates or None
        supplied["deny_gates"] = deny_gates or None
        keywords = dispatch_keywords(run, supplied, resolved)
        row = _row(record, step.id)

        # §8: the row goes `running` before the dispatch, so a killed process leaves an
        # accurate record and a `running` row is never mistaken for success by a later resume.
        row.status = state.RUNNING
        row.started_at = state.utcnow_iso()
        state.save_chain(directory, record)

        before = state.list_runs(runs_root)
        code = run(**keywords)

        row.status = state.SUCCEEDED if code == EXIT_OK else state.FAILED
        row.exit_code = code
        row.ended_at = state.utcnow_iso()
        row.run_id = produced_run_id(before, runs_root, step.workflow)
        row.args = dict(resolved)
        state.save_chain(directory, record)

        if code == EXIT_OK:
            _say("step", chain=definition.name, step=step.id, workflow=step.workflow)
            continue
        # §13/Z66 (2): the stop names the chain, the step and the code, on stderr; the step's
        # own exit is returned unchanged (§10).
        _say(
            "stopped",
            error=True,
            chain=definition.name,
            step=step.id,
            workflow=step.workflow,
            code=code,
        )
        return code

    return EXIT_OK
