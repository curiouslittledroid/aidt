"""Execute a configured chain's ``workflow`` and ``gate`` steps (07-C4.2/C5.1; design §8.6).

``aidw run <chain>`` stops being a listing and becomes the chain layer's engine. This module
is the whole of it: it takes the already-validated :class:`aidw.chain_registry.ChainDefinition`
(the loader's job is C2.2/C3.x and is never re-done here), resolves each step's ``args:``
through one token binder, dispatches the five existing workflows in declared order through
:data:`aidw.chain_wiring.WORKFLOWS` (07-C4.2), pauses at a human approval checkpoint through
:func:`aidw.gates.decide` (07-C5.1), and writes the chain record C4.1 landed in
:mod:`aidw.state`. The execution contract is ``docs/chain-contract.md`` §3.1 (the ``workflow``
step), §3.2 (the ``gate`` step), §5.2 (token resolution), §8 (the record) and §10 (exit
codes); this module owns the choices the contract leaves to it, recorded in design §17.

Four boundaries are deliberate, each bought by an earlier task's decision:

* **The five workflows are called, never changed.** ``run()`` keeps its signature, its
  preflight, its gates, its run state, its ``--resume`` and its **own** worktree lock
  (design §8.6). The chain holds no worktree lock at all, so a chain cannot deadlock against
  itself and two steps are never locked at once.
* **The engine supplies exactly nine keywords, intersected with each ``run()``.** Contract
  §4.2's caller-supplied set (:data:`aidw.chain_registry.ENGINE_SUPPLIED`): the three roots,
  the four gate parameters (at their workflow defaults until C5.3 compiles a step's ``gates:``
  policy) and the two mode/display flags. ``review.run()`` has no ``skip_gates``/
  ``deny_gates``/``gate_default``, so the intersection is derived from the signature rather
  than assumed — passing them would raise ``TypeError`` mid-chain.
* **One resolver registration point.** ``chain_registry`` gains no resolver (Z51 (b): its
  purity and its pinned AST import set stay exactly as they are); C4.3 registers the
  ``builtin`` family and C5.2 registers the ``step`` family by adding one entry to
  :data:`RESOLVERS`, never by editing the binder. A well-formed token whose value is absent
  is exit 4 in a real run (§10: the definition is not malformed — a malformed token is exit
  2 at load) and ``unknown (dry-run)`` under ``--dry-run`` (§11), whichever family reported
  it. The built-ins' repo-state discovery itself lives in :mod:`aidw.discovery`, never here,
  because ``run.py``'s same four helpers move there for C7.1.
* **A step type this build cannot dispatch is refused, never skipped or half-run** (§10's
  temporary row): one message naming the step ``id``, its type and the task that lands it,
  at exit 2 and before any chain record exists. Running the prefix and recording the step
  ``skipped`` would report exit 0 having run none of the later steps. Since 07-C5.1 only
  ``script`` is refused; the ``gate`` seat is a checkpoint, not a verification command.

Every operator-visible line goes through :func:`_say` — one function and one
:data:`MESSAGES` table, because C6.2 pins the strings byte-for-byte and three step types each
printing its own stop line is how formats drift (epic C6's Notes).
"""

from __future__ import annotations

import inspect
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from aidw import discovery, gates, state
from aidw.chain_registry import (
    ChainDefinition,
    ChainError,
    ChainFieldError,
    StepDefinition,
    _token_form,
)
from aidw.chain_wiring import WORKFLOWS
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.state import ChainRecord, ChainStepPlan, ChainStepRow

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

#: The step types this build dispatches (Req 5, §3). ``script`` (07-C5.2) lands later; a chain
#: declaring one is refused at exit 2 rather than partially run. ``gate`` joined with 07-C5.1.
DISPATCHABLE_STEP_TYPES: tuple[str, ...] = ("workflow", "gate")

#: The task that lands each undispatchable step type, named in the refusal (§10's temporary
#: row). Pinned against :data:`DISPATCHABLE_STEP_TYPES` by test, so C5.2 must move both. Only
#: ``script`` is left, which is why the refusal can no longer fire for a ``gate`` step — and
#: that is what makes the dry-run checkpoint line (Req 7) reachable (Z55 (d)).
STEP_TYPE_OWNER: Mapping[str, str] = MappingProxyType({"script": "07-C5.2"})

#: What a token whose resolver is not registered yet renders as under ``--dry-run`` (§11,
#: prompt-fixed decision (c)): the plan prints the whole argument list without resolving
#: anything that is not yet available. A **real** run on the same token is exit 4.
UNKNOWN_DRY_RUN = "unknown (dry-run)"

#: The task that registers each token family's resolver, named in the exit-4 reason. A
#: registered family never reaches it: ``builtin`` landed with 07-C4.3 and ``step`` is all
#: that is left, so the table stays until 07-C5.2 empties it.
TOKEN_FAMILY_OWNER: Mapping[str, str] = MappingProxyType({"step": "07-C5.2"})

#: §6's two ``on_unmet`` outcomes; ``fail`` is the default when an entry declares none.
#: Declared locally (like the exit codes) rather than indexed out of the loader's tuple.
ON_UNMET_FAIL = "fail"
ON_UNMET_END = "end"

#: The reason recorded for a ``bool`` token that resolved to ``false`` — §6's one place a
#: token's *value* (not its absence) makes a precondition unmet. A reason, not a line: it
#: fills the ``unmet``/``unmet_end`` messages, so the formats stay in :data:`MESSAGES`.
FALSE_TOKEN_REASON = (
    "it resolves to `false` (§6: a `bool` token is unmet on `false` as well as absence)"
)

#: Every operator-visible line the chain layer prints, in one table. ``step``/``plan`` go to
#: stdout, the refusals to stderr (:func:`_say`). The formats are this module's for now:
#: C6.2 pins them byte-for-byte, so they live here and nowhere else (Req 7).
MESSAGES: Mapping[str, str] = MappingProxyType(
    {
        "plan": "chain:  plan  {step}  {type}  {workflow}  args: {args}",
        "gate_plan": "chain:  plan  {step}  gate  {gate}  (checkpoint; nothing is prompted)",
        "step": "chain:  {step}  ({workflow})  succeeded",
        "step_failed": "chain:  {step}  ({workflow})  failed (exit {code})",
        "gate": "gate:   {gate} [{mechanism}]",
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
        "unsupported": (
            "chain `{chain}` step `{step}`: a `{type}` step cannot be dispatched by this "
            "build — it lands with {owner}; nothing was run"
        ),
        "legacy_flag": (
            "chain `{chain}` is a configured chain and takes no {flags}: it takes gate "
            "authority from its declared `gates:` policy (§7.2; 07-C5.3) and inputs from "
            "`--set` only (§4.1, §11); nothing was run"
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


#: **The** resolver registration point (Z51 (b)). C4.3 registers ``builtin`` beside
#: ``$input``; a ``<step>.output`` key is C5.2's (a ``workflow`` step's output keys do not
#: exist yet — §5.3 refuses one at load). A later family is one entry here; the binder below
#: is never edited, and ``aidw.chain_registry`` stays pure and import-thin.
RESOLVERS: dict[str, TokenResolver] = {
    "input": _resolve_input_token,
    "builtin": _resolve_builtin_token,
}


def _no_resolver_reason(family: str) -> str:
    """Why a family with no registered resolver is unresolvable in this build (§5.2, §10)."""
    owner = TOKEN_FAMILY_OWNER.get(family)
    if owner is None:
        return f"no resolver is registered for the `{family}` token family in this build"
    return (
        f"no resolver for the `{family}` token family is registered in this build; "
        f"those tokens land with {owner}"
    )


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
      ``skip_gates=None``, ``deny_gates=None``, ``gate_default=None``. C5.3 is the task that
      compiles a step's ``gates:`` policy into them (§7.2), so until then a configured chain
      approves nothing, and the CLI's legacy ``--yes``/``--skip-gates``/… are refused rather
      than threaded in (Req 3): an operator believing a gate was approved when it was not is
      exactly the failure §7.3's authority rule exists to prevent;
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


def undispatchable_step(definition: ChainDefinition) -> StepDefinition | None:
    """The first step whose type this build cannot dispatch (Req 5, §10's temporary row).

    Refused rather than skipped: a chain that ran its ``workflow`` prefix and recorded the
    rest ``skipped`` would report exit 0 having done none of the work it declares, and a
    later ``--resume`` would treat those steps as skippable (Z51 (a) rejects both). Exit 4 is
    rejected too — §10 defines it as a well-formed token whose *value* is absent, not as an
    unimplemented step type, and it would tell an operator with a complete config that
    something in their config is missing.
    """
    for step in definition.steps:
        if step.type not in DISPATCHABLE_STEP_TYPES:
            return step
    return None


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
) -> int:
    """Run one configured chain's steps in declared order (Req 1).

    Returns the chain's exit code (§10): ``0`` when every step succeeded, or the **first**
    non-zero step exit **unchanged** — a step's ``1``/``2``/``3``/``4`` keep design §14's
    meaning and an arbitrary code is never rewritten. The chain layer's own codes are
    :data:`EXIT_USAGE` (an undispatchable step type, Req 5) and :data:`EXIT_REFUSED` (an
    unmet ``requires:`` entry, or a step whose ``args:`` cannot resolve, Req 6), both before
    or instead of dispatching the step; an all-``end`` unmet set returns ``0`` (§6).

    Each step's ``requires:`` is evaluated **before** it is dispatched (:func:`unmet_precondition`,
    §6): ``fail`` — the default — stops the chain at exit 4 naming step, token and why, and
    ``end`` ends it by design at exit 0. A stopped step is never dispatched, so its row stays
    ``planned``: exit 4 is the chain layer's code, not a step's, and a ``failed`` row would
    fabricate an attempt that never happened (§8, Z50).

    The record exists **before** the first step on a real run (:func:`aidw.state.create_chain_run`)
    and each row is updated through :func:`aidw.state.save_chain` under ``chain.json.lock``
    after each step — status, exit code, the observed ``run_id`` and the resolved ``args``
    (contract §8). ``--dry-run`` builds the same record through
    :func:`aidw.state.planned_chain_run` and publishes neither it nor its directory (§11,
    design §9.4), so a plan can never become a ``--resume`` target.

    A ``gate`` step (:func:`_run_gate_step`, contract §3.2) pauses at its checkpoint and
    returns :data:`EXIT_DENIED` on a denial — §10's blocked-needs-a-human code — after
    recording the four-key mapping (design §17 Z50) and marking the row ``failed``. Its
    ``requires:`` is evaluated **before** the checkpoint like any other step's, so a step
    stopped there never prompts.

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
    unsupported = undispatchable_step(definition)
    if unsupported is not None:
        _say(
            "unsupported",
            error=True,
            chain=definition.name,
            step=unsupported.id,
            type=unsupported.type,
            owner=STEP_TYPE_OWNER[unsupported.type],
        )
        return EXIT_USAGE

    root = chains_root(workspace)
    plans = _plan_steps(definition)

    # One frozen context for the whole chain: the roots and inputs a built-in resolves
    # against, plus the mode (§5.4). Resolving a token reads it, never writes it.
    context = ChainContext(
        repo=repo, aidt=aidt, workspace=workspace, inputs=inputs, dry_run=dry_run
    )

    if dry_run:
        # §11: the plan prints and nothing is written. `planned_chain_run` mints no id and
        # creates no directory, and it is the same record shape a real run publishes — so a
        # dry run can never disagree with the record about what a chain carries.
        planned = state.planned_chain_run(root, definition.name, inputs, plans)
        for row, step in zip(planned.steps, definition.steps, strict=True):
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

    record = state.create_chain_run(root, definition.name, inputs, plans)
    directory = state.chain_dir(root, record.chain_run_id)
    runs_root = workspace.state_root / "runs"

    for step in definition.steps:
        unmet = unmet_precondition(definition, step, context)
        if unmet is not None and unmet.on_unmet == ON_UNMET_END:
            # §6/§10: the chain ends early **by design** at exit 0 — the "there is nothing
            # to do" outcome — and the step is never dispatched, so its row stays `planned`
            # (an `end`ed step did not attempt anything; `skip_reason` is C5.1/C5.2's).
            _say(
                "unmet_end",
                chain=definition.name,
                step=step.id,
                token=unmet.token,
                reason=unmet.reason,
            )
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

        if step.type == "gate":
            # §3.2: the row is `running` on disk before the prompt (inside the helper), and a
            # denial stops the chain at exit 3. A gate step has no `args:`/`run_id`, so the
            # workflow dispatch below is never reached for it.
            code = _run_gate_step(definition, step, record, directory, gate_decider)
            if code != EXIT_OK:
                return code
            continue

        run = modules[step.workflow].run
        keywords = dispatch_keywords(
            run,
            engine_supplied(
                repo=repo,
                aidt=aidt,
                workspace=workspace,
                dry_run=context.dry_run,
                stream=stream,
            ),
            resolved,
        )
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
        _say(
            "step_failed",
            chain=definition.name,
            step=step.id,
            workflow=step.workflow,
            code=code,
        )
        return code

    return EXIT_OK
