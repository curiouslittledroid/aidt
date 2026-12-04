"""Execute a configured chain's ``workflow`` steps (07-C4.2; design §8.6, §14).

``aidw run <chain>`` stops being a listing and becomes the chain layer's engine. This module
is the whole of it: it takes the already-validated :class:`aidw.chain_registry.ChainDefinition`
(the loader's job is C2.2/C3.x and is never re-done here), resolves each step's ``args:``
through one token binder, dispatches the five existing workflows in declared order through
:data:`aidw.chain_wiring.WORKFLOWS`, and writes the chain record C4.1 landed in
:mod:`aidw.state`. The execution contract is ``docs/chain-contract.md`` §3.1 (the ``workflow``
step), §5.2 (token resolution), §8 (the record) and §10 (exit codes); this module owns the
three choices the contract leaves to it, recorded in design §17.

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
* **One resolver registration point, and C4.2 registers ``$input`` only.** ``chain_registry``
  gains no resolver (Z51 (b): its purity and its pinned AST import set stay exactly as they
  are); C4.3 adds the ``builtin`` family and C5.2 the ``step`` family by adding an entry to
  :data:`RESOLVERS`, never by editing the binder. A well-formed token whose family has no
  resolver is exit 4 in a real run (§10: the value is absent, the definition is not malformed
  — a malformed token is exit 2 at load) and ``unknown (dry-run)`` under ``--dry-run`` (§11).
* **A step type this build cannot dispatch is refused, never skipped or half-run** (§10's
  temporary row): one message naming the step ``id``, its type and the task that lands it,
  at exit 2 and before any chain record exists. Running the prefix and recording the step
  ``skipped`` would report exit 0 having run none of the later steps.

Every operator-visible line goes through :func:`_say` — one function and one
:data:`MESSAGES` table, because C6.2 pins the strings byte-for-byte and three step types each
printing its own stop line is how formats drift (epic C6's Notes).
"""

from __future__ import annotations

import inspect
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any

from aidw import state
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
EXIT_REFUSED = 4

#: The step types this build dispatches (Req 5). ``gate`` (07-C5.1) and ``script``
#: (07-C5.2) land later; a chain declaring one is refused at exit 2 rather than partially run.
DISPATCHABLE_STEP_TYPES: tuple[str, ...] = ("workflow",)

#: The task that lands each undispatchable step type, named in the refusal (§10's temporary
#: row). Pinned against :data:`DISPATCHABLE_STEP_TYPES` by test, so C5.1/C5.2 must move both.
STEP_TYPE_OWNER: Mapping[str, str] = MappingProxyType(
    {"gate": "07-C5.1", "script": "07-C5.2"}
)

#: What a token whose resolver is not registered yet renders as under ``--dry-run`` (§11,
#: prompt-fixed decision (c)): the plan prints the whole argument list without resolving
#: anything that is not yet available. A **real** run on the same token is exit 4.
UNKNOWN_DRY_RUN = "unknown (dry-run)"

#: The task that registers each token family's resolver, named in the exit-4 reason.
TOKEN_FAMILY_OWNER: Mapping[str, str] = MappingProxyType(
    {"builtin": "07-C4.3", "step": "07-C5.2"}
)

#: Every operator-visible line the chain layer prints, in one table. ``step``/``plan`` go to
#: stdout, the refusals to stderr (:func:`_say`). The formats are this module's for now:
#: C6.2 pins them byte-for-byte, so they live here and nowhere else (Req 7).
MESSAGES: Mapping[str, str] = MappingProxyType(
    {
        "plan": "chain:  plan  {step}  {type}  {workflow}  args: {args}",
        "step": "chain:  {step}  ({workflow})  succeeded",
        "step_failed": "chain:  {step}  ({workflow})  failed (exit {code})",
        "token": (
            "chain `{chain}` step `{step}`: cannot resolve `{token}` — {reason}; "
            "nothing was run"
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

#: A family resolver: the token's :func:`aidw.chain_registry._token_form` tuple and the
#: chain's resolved inputs. Taking the parsed form (not just the name) is what lets C5.2's
#: ``<step>.output.<key>`` family resolve a ``(step_id, key)`` pair without changing the
#: binder, and what keeps this the **one** registration point for every family.
TokenResolver = Callable[[tuple[str, ...], Mapping[str, Any]], Any]


def _resolve_input_token(form: tuple[str, ...], inputs: Mapping[str, Any]) -> Any:
    """``$input.<name>``: the chain's typed input, already coerced by the CLI (§4.1).

    ``aidw.cli._resolve_chain_inputs`` parsed every ``--set`` value, filled every declared
    default and resolved every ``path`` against the control worktree, so the mapping here is
    the chain's **complete** input set and resolving one is a lookup. A name the mapping
    lacks cannot come from a loaded chain (the loader refuses ``$input`` naming an undeclared
    input) — it is refused as unresolvable rather than raising ``KeyError`` mid-chain.
    """
    name = form[1]
    try:
        return inputs[name]
    except KeyError:
        raise UnresolvableToken(
            f"$input.{name}", f"the chain supplies no value for input `{name}`"
        ) from None


#: **The** resolver registration point (Z51 (b)). C4.2 registers ``$input`` and nothing
#: else: the five built-ins are C4.3's and a ``<step>.output`` key is C5.2's (a ``workflow``
#: step's output keys do not exist yet — §5.3 refuses one at load). A later family is one
#: entry here; the binder below is never edited, and ``aidw.chain_registry`` stays pure and
#: import-thin.
RESOLVERS: dict[str, TokenResolver] = {"input": _resolve_input_token}


def _no_resolver_reason(family: str) -> str:
    """Why a family with no registered resolver is unresolvable in this build (§5.2, §10)."""
    owner = TOKEN_FAMILY_OWNER.get(family)
    if owner is None:
        return f"no resolver is registered for the `{family}` token family in this build"
    return (
        f"no resolver for the `{family}` token family is registered in this build; "
        f"those tokens land with {owner}"
    )


def resolve_token(
    value: str, inputs: Mapping[str, Any], *, dry_run: bool = False
) -> Any:
    """Resolve one atomic token, or return the literal it is (§5.1, §5.2, §11).

    A string that is not one whole well-formed token is a **literal** workflow argument
    (``main``, ``docs/x.md``) and passes through unchanged — the loader already refused a
    literal with a token embedded in it, so nothing here re-checks a shape rule.

    A token's family resolver is looked up in :data:`RESOLVERS`. A family without one is exit
    4 in a real run (:class:`UnresolvableToken`) and :data:`UNKNOWN_DRY_RUN` under
    ``--dry-run``: a plan never refuses for a value it is not supposed to fetch (§11's
    exit-0-after-plan), and never invents a value either.

    The shape rule is **not** re-implemented here: :func:`aidw.chain_registry._token_form` is
    the one definition (§5.2's three forms, atomicity and never-an-expression), imported
    because C3.1 publishes no public accessor and this module may not add one there.
    """
    form = _token_form(value)
    if form is None:
        return value
    resolver = RESOLVERS.get(form[0])
    if resolver is None:
        if dry_run:
            return UNKNOWN_DRY_RUN
        raise UnresolvableToken(value, _no_resolver_reason(form[0]))
    return resolver(form, inputs)


def resolve_args(
    step: StepDefinition, inputs: Mapping[str, Any], *, dry_run: bool = False
) -> dict[str, Any]:
    """A ``workflow`` step's ``args:`` with every token resolved (§3.1, §5.2).

    Resolution happens **before** a step is dispatched, so an unresolvable token is a
    preflight refusal rather than a half-argumented invocation. Values that are not strings
    (``pr: 7``, ``strict: false``) are literals by construction and are passed through
    untouched; a non-mutating copy is returned.
    """
    return {
        key: resolve_token(value, inputs, dry_run=dry_run)
        if isinstance(value, str)
        else value
        for key, value in step.args.items()
    }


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
) -> int:
    """Run one configured chain's ``workflow`` steps in declared order (Req 1).

    Returns the chain's exit code (§10): ``0`` when every step succeeded, or the **first**
    non-zero step exit **unchanged** — a step's ``1``/``2``/``3``/``4`` keep design §14's
    meaning and an arbitrary code is never rewritten. The chain layer's own codes are
    :data:`EXIT_USAGE` (an undispatchable step type, Req 5) and :data:`EXIT_REFUSED` (a step
    whose ``args:`` cannot resolve, Req 6), both before or instead of dispatching the step.

    The record exists **before** the first step on a real run (:func:`aidw.state.create_chain_run`)
    and each row is updated through :func:`aidw.state.save_chain` under ``chain.json.lock``
    after each step — status, exit code, the observed ``run_id`` and the resolved ``args``
    (contract §8). ``--dry-run`` builds the same record through
    :func:`aidw.state.planned_chain_run` and publishes neither it nor its directory (§11,
    design §9.4), so a plan can never become a ``--resume`` target.

    ``workflows`` is the injected seam (defaults to :data:`aidw.chain_wiring.WORKFLOWS`, the
    one five-module mapping) and ``inputs`` is the chain's complete typed input set from
    :func:`aidw.cli._resolve_chain_inputs`. Neither is mutated.
    """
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

    if dry_run:
        # §11: the plan prints and nothing is written. `planned_chain_run` mints no id and
        # creates no directory, and it is the same record shape a real run publishes — so a
        # dry run can never disagree with the record about what a chain carries.
        planned = state.planned_chain_run(root, definition.name, inputs, plans)
        for row, step in zip(planned.steps, definition.steps, strict=True):
            _say(
                "plan",
                chain=definition.name,
                step=row.id,
                type=row.type,
                workflow=row.workflow or "-",
                args=_render_args(resolve_args(step, inputs, dry_run=True)),
            )
        return EXIT_OK

    record = state.create_chain_run(root, definition.name, inputs, plans)
    directory = state.chain_dir(root, record.chain_run_id)
    runs_root = workspace.state_root / "runs"

    for step in definition.steps:
        try:
            resolved = resolve_args(step, inputs)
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

        run = modules[step.workflow].run
        keywords = dispatch_keywords(
            run,
            engine_supplied(
                repo=repo,
                aidt=aidt,
                workspace=workspace,
                dry_run=dry_run,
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
