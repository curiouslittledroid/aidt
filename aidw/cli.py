"""AIDW command-line interface.

Typer application that dispatches to the workflow groups plus inspection
commands. Phase 0 registers every command from the design's CLI reference so the
surface is stable; workflow bodies are implemented in later phases.

Design reference: ``docs/specs/06-configuration.md`` §14 (CLI reference),
``docs/specs/07-quality.md`` §16 (build plan).
"""

from __future__ import annotations

import dataclasses
import json
import os
import sys
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

import typer
from typer.core import TyperGroup

from aidw import (
    __version__,
    git,
    inventory,
    observability,
    report,
    runner as runner_mod,
    state as state_mod,
)
from aidw import verification
from aidw.chain_registry import (
    ChainDefinition,
    ChainFieldError,
    UnknownChainError,
    coerce_input,
    load_chains,
)
# 07-C3.3 (docs/specs/08-decisions.md §17 Z44 (d)): the one five-module `workflows=` mapping. It lives in a
# neutral module because `chain_registry` may import no workflow module and `doctor` may
# import no `cli` module, so neither of the two obvious homes can hold it.
from aidw.chain_wiring import WORKFLOWS
from aidw.config import ERROR, WARNING, Issue, format_issues, load_all
from aidw.doctor import run_doctor
from aidw.gates import GateDefault
from aidw.layout import LayoutError, check_layout
from aidw.log import NullLogger, RunLogger
from aidw.outcome import REASONS
from aidw.paths import (
    PROVENANCE_ABSENT,
    RUN_ID_ENV_VAR,
    STAGE_ENV_VAR,
    STATE_DIR_ENV_VAR,
    RepoNotFoundError,
    TargetRepo,
    ToolkitPaths,
    WorkspacePaths,
    resolve_aidw_dir,
)
from aidw.roadmap import (
    filter_tasks,
    find_task,
    load_tasks,
    next_todo,
    validate_tasks,
)
from aidw.report import outcome_line, stage_lines
from aidw.runner import StageSpec, resolve_prompt, run_stage
from aidw.target_config import (
    ResolvedConfig,
    ResolvedValue,
    load_and_resolve,
    load_target_config,
    pointer_issues,
    resolve_config_path,
    resolve_workflow_config,
)
from aidw.workflows import approve as approve_workflow
from aidw.workflows import chain as chain_workflow
from aidw.workflows import fix as fix_workflow
from aidw.workflows import implement as implement_workflow
from aidw.workflows import preflight as preflight_workflow
from aidw.workflows import prompt as prompt_workflow
from aidw.workflows import review as review_workflow

if TYPE_CHECKING:  # `_view_connection`'s return type only; the type stays out of the CLI
    import sqlite3

# Exit codes (docs/specs/06-configuration.md §14).
EXIT_OK = 0
EXIT_STAGE_FAILURE = 1
EXIT_USAGE = 2
EXIT_BLOCKED = 3
EXIT_REFUSED = 4

#: Environment variable overriding ``--repo``'s target selection (EXTRACTION.md §3.3/D19).
AIDW_REPO_ENV_VAR = "AIDW_REPO"

# Populated by the top-level callback; read by commands.
_state: dict[str, object] = {"repo": None, "verbose": False}


@dataclasses.dataclass(frozen=True)
class GlobalOption:
    """One app-level option of docs/specs/06-configuration.md §14's ``# global`` block (X3.2 req 1).

    The same table drives both surfaces: the ``Global options`` footnote every
    subcommand's ``--help`` carries, and the misuse hint printed when a global option
    is passed *after* the subcommand. One table means the two cannot disagree with
    each other or with what :func:`_main` actually declares.
    """

    flags: tuple[str, ...]
    takes_value: bool
    summary: str
    metavar: Optional[str] = None

    def form(self) -> str:
        """The §14 spelling: ``--repo <path>``, ``--a/--b``."""
        head = "/".join(self.flags)
        return f"{head} {self.metavar}" if self.metavar else head


#: Design §14's ``# global`` block, verbatim in order and meaning (X3.2 req 1).
GLOBAL_OPTIONS: tuple[GlobalOption, ...] = (
    GlobalOption(
        ("--repo",),
        True,
        "select the TARGET repo (never the toolkit); default cwd, then $AIDW_REPO",
        "<path>",
    ),
    GlobalOption(("--verbose",), False, "stream the Pi transcript to the TTY"),
    GlobalOption(
        ("--retry-transient", "--no-retry-transient"),
        False,
        "retry once on a transient Pi invocation error, or once in a fresh session "
        "when an attempt produced no final message (default on; off disables both "
        "retries)",
    ),
    GlobalOption(
        ("--progress", "--no-progress"),
        False,
        "show '.' progress while Pi works (default: on when stderr is an interactive "
        "terminal)",
    ),
)

#: Heading every subcommand's help appends the block under (X3.2 req 1).
GLOBAL_OPTIONS_HEADER = "Global options"


def render_global_options() -> str:
    """The ``Global options`` block appended to every subcommand's ``--help``.

    Pure; rendered from :data:`GLOBAL_OPTIONS` so the footnote cannot drift from the
    options :func:`_main` declares. Each entry is its own paragraph: the help renderer
    re-flows a single paragraph, which would destroy the column alignment the table
    exists for.
    """
    width = max(len(option.form()) for option in GLOBAL_OPTIONS)
    entries = [
        f"  {option.form().ljust(width)}  {option.summary}"
        for option in GLOBAL_OPTIONS
    ]
    intro = (
        f"{GLOBAL_OPTIONS_HEADER} — app-level flags, so they go before the subcommand "
        "(for example `aidw --repo <path> exec ...`), never after it:"
    )
    return "\n\n".join([intro, *entries])


def global_option_form(
    token: str,
) -> tuple[Optional[GlobalOption], Optional[str], Optional[str]]:
    """``(option, spelling, inline value)`` for a ``--flag``/``--flag=value`` token.

    Pure: the token in, the matched table entry out — ``(None, None, None)`` when it is not
    a global option. Both a primary and a secondary spelling resolve to the same entry, and
    the spelling is returned so a diagnostic echoes the form the operator actually typed
    (``--no-progress`` must not be "corrected" into ``--progress``).
    """
    name, separator, value = token.partition("=")
    for option in GLOBAL_OPTIONS:
        if name in option.flags:
            return option, name, (value if separator else None)
    return None, None, None


def subcommand_position(
    argv: Sequence[str], subcommands: Collection[str]
) -> tuple[int, str] | None:
    """``(index, name)`` of the subcommand token, or ``None`` (X3.2 req 1).

    Pure. Only the app-level options can precede the subcommand, so their shapes are
    what the walk has to know: a flag (``--verbose``) is skipped alone and ``--repo``
    with its value, and an unknown first positional is left to Click's own
    ``No such command``. ``--`` ends option parsing here exactly as it does for Click.
    """
    index = 0
    while index < len(argv):
        token = argv[index]
        if token == "--":
            return None
        if token.startswith("-"):
            option, _spelling, inline = global_option_form(token)
            takes_value = option is not None and option.takes_value and inline is None
            index += 2 if takes_value else 1
            continue
        if token in subcommands:
            return index, token
        return None
    return None


def corrected_placement_message(
    spelling: str,
    *,
    token: str,
    value: Optional[str],
    command_tokens: Sequence[str],
) -> str:
    """The exit-2 text for a global option given *after* the subcommand (X3.2 req 1).

    One formatter for the two sites that must say the same thing: the pre-dispatch
    misplaced-global guard, and ``runs`` itself, which declares ``--repo`` as ``stats``'s
    slug filter and therefore owns the non-``stats`` diagnosis the guard can no longer make
    (docs/specs/run-observability.md §6.2, §17 Z107(b)). ``value=None`` keeps the
    documented metavar (``<path>``) so the correction stays copyable; ``command_tokens``
    are the subcommand and everything that trails it. Pure.
    """
    option, _name, _inline = global_option_form(spelling)
    flag = [spelling]
    if option is not None and option.takes_value:
        flag.append(value if value is not None else (option.metavar or "<value>"))
    corrected = ["aidw", *flag, *command_tokens]
    return (
        f"No such option: {token}. `{spelling}` is a global option of design "
        "§14's `# global` block, so it goes before the subcommand:\n"
        f"  {' '.join(corrected)}"
    )


def misplaced_global_option(
    argv: Sequence[str], accepted: Mapping[str, Mapping[str, bool]]
) -> Optional[str]:
    """Usage-error text for a global option placed *after* the subcommand, else ``None``.

    Pure: ``argv`` in, message (or ``None``) out; no I/O and no mutation of the input.
    ``accepted`` maps each subcommand name to its own option spellings and whether each
    takes a value. Two things follow. A command may legitimately redeclare a global
    spelling (``aidw exec`` carries ``--retry-transient``), and such a token is that
    command's option, not a misplaced global one. And a value that happens to spell a
    global flag (``--label --verbose``) belongs to the option before it, so the walk
    skips a declared option's value. The message names the corrected invocation — the
    offending flag and its value moved in front of the subcommand, everything else in
    order — so the operator never has to re-derive the placement rule from Click's bare
    ``No such option`` (X3.2 req 1).
    """
    position = subcommand_position(argv, accepted)
    if position is None:
        return None
    subcommand_index, subcommand = position
    declared = accepted.get(subcommand, {})
    index = subcommand_index + 1
    while index < len(argv):
        token = argv[index]
        if token == "--":
            return None
        option, spelling, inline = global_option_form(token)
        if option is not None and spelling is not None and spelling not in declared:
            end = index + 1
            value: Optional[str] = None
            if option.takes_value:
                # `--repo <path>` and `--repo=<path>` become the one corrected form; a
                # missing value keeps the documented metavar so the hint stays copyable.
                if inline is not None:
                    value = inline
                elif end < len(argv) and not argv[end].startswith("-"):
                    value = argv[end]
                    end += 1
            # The corrected invocation: the global flag (with its value) before the
            # subcommand, the subcommand and its own arguments in their original order.
            return corrected_placement_message(
                spelling,
                token=token,
                value=value,
                command_tokens=[*argv[subcommand_index:index], *argv[end:]],
            )
        # A declared option consumes its value, which must not be read as a flag.
        index += 2 if declared.get(token) and "=" not in token else 1
    return None


def _declared_options(command: object) -> dict[str, bool]:
    """Each option spelling a Click command declares, mapped to "it takes a value".

    Pure over the command object; used only to keep the misplacement rule from reading a
    command's own option (or an option's value) as a misplaced global flag (X3.2 req 1).
    """
    declared: dict[str, bool] = {}
    for parameter in getattr(command, "params", ()):
        takes_value = not getattr(parameter, "is_flag", False)
        spellings = (
            *getattr(parameter, "opts", ()),
            *getattr(parameter, "secondary_opts", ()),
        )
        for spelling in spellings:
            if spelling.startswith("-"):  # option spellings only; not a positional's name
                declared[spelling] = takes_value
    return declared


class GlobalOptionsGroup(TyperGroup):
    """The CLI group: a misplaced global option fails closed naming the correct form.

    Click raises its bare ``No such option`` deep inside the invoked subcommand, where
    the group cannot add context, so the mistake is decided here — before dispatch, on
    the same argv Click would parse (X3.2 req 1). A hit is docs/specs/06-configuration.md §14's usage error
    (exit 2) and nothing runs.
    """

    def main(  # type: ignore[override]
        self,
        args: Optional[Sequence[str]] = None,
        prog_name: Optional[str] = None,
        complete_var: Optional[str] = None,
        standalone_mode: bool = True,
        **extra: object,
    ) -> object:
        argv = list(sys.argv[1:] if args is None else args)
        # The argv Click is about to parse is the evidence `runs`'s body-level `--repo`
        # refusal (Z107(b)) rebuilds its copyable correction from: the guard below exempts
        # `runs`'s declared spellings, so that diagnosis happens after dispatch, in the
        # command body, where no other copy of the typed tokens exists (review follow-up
        # #298).
        _state["argv"] = argv
        accepted = {
            name: _declared_options(command) for name, command in self.commands.items()
        }
        hint = misplaced_global_option(argv, accepted)
        if hint is not None:
            typer.echo(hint, err=True)
            raise SystemExit(EXIT_USAGE)
        return super().main(
            args=args,
            prog_name=prog_name,
            complete_var=complete_var,
            standalone_mode=standalone_mode,
            **extra,
        )


app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    cls=GlobalOptionsGroup,
    help="AIDT = AI Developer Tools. Pi-driven development workflows for Mythical Forge.",
)


def _command(*args: object, **kwargs: object):
    """``app.command`` with the ``Global options`` footnote appended (X3.2 req 1).

    Every subcommand's ``--help`` carries the same block, rendered from the one table
    :func:`_main` is built from; the top-level ``--help`` already lists those options as
    options, so it takes no footnote.
    """
    kwargs.setdefault("epilog", render_global_options())
    return app.command(*args, **kwargs)


def _resolve_target_selection() -> tuple[Optional[Path], str]:
    """Return ``(explicit target override, winning provenance label)``.

    Precedence is ``--repo`` > ``$AIDW_REPO`` > cwd (EXTRACTION.md §3.3/D19),
    mirroring ``aidw/gates.py`` (``--gate-default`` > ``$AIDW_GATE_DEFAULT``).
    ``--repo`` is validated by Typer; ``AIDW_REPO`` is raw environment text
    normalised here — stripped, with an empty/whitespace-only value treated as
    unset — so a blank value never becomes ``Path("")``. The label is one of
    ``--repo`` | ``AIDW_REPO`` | ``cwd`` and is shared by :func:`_roots` and
    ``config show`` so the environment is read in exactly one place.
    """
    override = _state.get("repo")
    if override:
        return Path(override), "--repo"
    raw = (os.environ.get(AIDW_REPO_ENV_VAR) or "").strip()
    if raw:
        return Path(raw), AIDW_REPO_ENV_VAR
    return None, "cwd"


def _roots() -> tuple[TargetRepo, ToolkitPaths, WorkspacePaths]:
    """Resolve ``(target repo, toolkit, workspace)`` once for a command.

    Target selection comes from :func:`_resolve_target_selection` (``--repo`` >
    ``$AIDW_REPO`` > cwd); the chosen override is passed as ``explicit=`` so an
    invalid one refuses rather than falling back to cwd. The toolkit root always
    comes from the installed package location, so no flag can point the toolkit at
    a checkout. This is the single ``TargetRepo``/``WorkspacePaths`` resolution
    site: the chain engine and the workflows receive the typed objects and pass
    those same objects on.
    """
    explicit, _source = _resolve_target_selection()
    try:
        target = TargetRepo.resolve(explicit=explicit)
    except RepoNotFoundError as exc:
        # One catch site for every `explicit=` failure: a bad AIDW_REPO, or a --repo
        # that passed Typer's exists=True but is not a repo or is bare
        # (BareRepositoryError subclasses RepoNotFoundError and keeps its message).
        typer.echo(str(exc), err=True)
        raise typer.Exit(EXIT_REFUSED)
    workspace = WorkspacePaths.resolve(target)
    try:
        # E2.2 layout guards (§3.2/§3.10). The clone-of-a-worktree trap is a hard
        # failure mirroring the RepoNotFoundError catch above; the state-inside-tree
        # case is advisory and is echoed to stderr without blocking.
        warnings = check_layout(target, workspace)
    except LayoutError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(EXIT_REFUSED)
    for warning in warnings:
        typer.echo(warning, err=True)
    return target, ToolkitPaths.resolve(), workspace


def _state_root_source(workspace: WorkspacePaths) -> str:
    """Label which ``_state_base`` tier produced ``workspace.state_root``.

    ``config show`` gets its workspace from :func:`_roots` with
    ``state_dir_override`` at its ``None`` default, so only three tiers are
    reachable: ``$AIDW_STATE_DIR``, ``<workspace_root>/.aidw/state``, else
    ``~/.aidw/state``. The already-resolved ``state_root`` encodes which one won,
    so compare its parent to the candidates in ``_state_base``'s post-override
    order instead of re-running the usability walk (which could disagree).

    The env candidate mirrors ``_state_base`` exactly — a bare truthiness test and
    ``Path(env).resolve()``, no strip — so a whitespace-only value counts as "set".
    Both candidates are resolved before comparison because ``state_root.parent`` is
    already resolved (``WorkspacePaths.resolve`` resolves every tier).
    """
    parent = workspace.state_root.parent
    env = os.environ.get(STATE_DIR_ENV_VAR)
    if env and Path(env).resolve() == parent:
        return STATE_DIR_ENV_VAR
    if (workspace.workspace_root / ".aidw" / "state").resolve() == parent:
        return "workspace"
    return "home"


def _gate_default_value(value: Optional[GateDefault]) -> Optional[str]:
    """Narrow the CLI enum to the plain string the workflows thread to `decide`."""
    return value.value if value is not None else None


def _version_line() -> str:
    """The one rendering of the toolkit version (E8.3, docs/specs/08-decisions.md §17 Q1).

    Both surfaces use it: the ``version`` subcommand and the eager top-level
    ``--version`` flag. The version itself is :data:`aidw.__version__` — never a
    ``git``/``uv`` shell-out or a ``pyproject.toml`` parse (E1.6, §17 P1) — so the
    two cannot disagree about what this checkout ships.
    """
    return f"aidt {__version__}"


def _version_callback(value: bool) -> bool:
    """Print :func:`_version_line` and exit before any target resolution.

    Eager and target-free (E8.3, EXTRACTION.md §3.11): Click runs eager options before
    the rest of the parameter processing, so ``aidw --version`` works from a directory
    that is not a repository at all. Routing it through :func:`_roots` would make it
    fail with ``RepoNotFoundError`` outside a repo — the exact predicate the roadmap
    states as "without a target repo". The default ``<prog>, version <v>`` rendering
    is deliberately not used: it disagrees with the ``version`` subcommand.
    """
    if value:
        typer.echo(_version_line())
        raise typer.Exit(EXIT_OK)
    return value


def _gate_default_option() -> Optional[GateDefault]:
    """Build a fresh OptionInfo per command; Click mutates these during decoration."""
    return typer.Option(
        None,
        "--gate-default",
        help=(
            "What Enter at an approval gate means: approve (the default) or deny. "
            "Env fallback: AIDW_GATE_DEFAULT."
        ),
    )


def _deny_gates_option() -> list[str]:
    return typer.Option(
        [],
        "--deny-gates",
        help="Gate name(s) to refuse, overriding --yes/--skip-gates (repeatable).",
    )


@app.callback()
def _main(
    ctx: typer.Context,
    repo: Optional[Path] = typer.Option(
        None,
        "--repo",
        help=(
            "Override the target repository root (default: $AIDW_REPO, else "
            "auto-detect via git). Never selects the toolkit."
        ),
        exists=True,
        file_okay=False,
        dir_okay=True,
        resolve_path=True,
    ),
    verbose: bool = typer.Option(
        False, "--verbose", help="Echo the run log lines (stages, models, prompts) to stderr."
    ),
    retry_transient: bool = typer.Option(
        True,
        "--retry-transient/--no-retry-transient",
        help="Retry once when Pi reports a transient invocation error.",
    ),
    progress: Optional[bool] = typer.Option(
        None,
        "--progress/--no-progress",
        help=(
            "Show '.' progress while Pi works (default: on when stderr is an "
            "interactive terminal)."
        ),
    ),
    version: Optional[bool] = typer.Option(
        None,
        "--version",
        is_eager=True,
        callback=_version_callback,
        help="Print the toolkit version and exit (same text as `aidw version`).",
    ),
) -> None:
    """AIDT = AI Developer Tools — Pi-driven workflows for Mythical Forge.

    The target repository is ``--repo > $AIDW_REPO > cwd`` (EXTRACTION.md §3.3/D19).
    """
    _state["repo"] = repo
    _state["verbose"] = verbose
    _state["retry_transient"] = retry_transient
    _state["progress"] = progress
    runner_mod.DEFAULT_RETRY_TRANSIENT = retry_transient
    runner_mod.DEFAULT_PROGRESS = progress
    ctx.obj = _state


@_command()
def version() -> None:
    """Print the AIDT version."""
    typer.echo(_version_line())


@_command()
def doctor() -> None:
    """Validate the local environment and prerequisites."""
    # The app-level ``--repo``/``$AIDW_REPO`` selection (E2.8, EXTRACTION.md §3.1/§3.3):
    # ``--repo`` precedes the subcommand, so doctor takes no per-command flag. Doctor
    # reports a bad or bare target as a named FAIL instead of refusing via ``_roots``.
    explicit, _source = _resolve_target_selection()
    raise typer.Exit(
        run_doctor(verbose=bool(_state["verbose"]), explicit=explicit)
    )


# --------------------------------------------------------------------------- #
# Workflow groups
# --------------------------------------------------------------------------- #


@_command()
def preflight(
    phase: str = typer.Argument(..., help="Zero-padded phase, e.g. 03."),
    epic: str = typer.Argument(..., help="Epic id, e.g. E2."),
    task: str = typer.Argument(..., help="Task id, e.g. E2.9."),
    resume: bool = typer.Option(
        False,
        "--resume",
        help=(
            "Re-validate the edited preflight report and publish it; never re-invokes Pi."
        ),
    ),
    strict: bool = typer.Option(False, "--strict", help="Fail on config warnings."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Plan only; no writes."),
) -> None:
    """Produce the planning preflight report on its own branch and PR (workflow group 6).

    The report is settled evidence a human reviews and merges before the task runs; this
    command writes it, commits exactly it (plus the roadmap phase file and the specs its
    ``## Coverage`` cites), pushes ``<phase>-<task>-preflight`` and opens the PR. It never
    merges and records no approval (docs/specs/04-workflows.md §8.8).
    """
    repo, aidt, workspace = _roots()
    code = preflight_workflow.run(
        phase=phase,
        epic=epic,
        task=task,
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        strict=strict,
        dry_run=dry_run,
        resume=resume,
        stream=bool(_state["verbose"]),
    )
    raise typer.Exit(code)


@_command()
def prompt(
    phase: str = typer.Argument(..., help="Zero-padded phase, e.g. 03."),
    epic: str = typer.Argument(..., help="Epic id, e.g. E2."),
    task: str = typer.Argument(..., help="Task id, e.g. E2.9."),
    resume: bool = typer.Option(False, "--resume", help="Resume the latest run."),
    from_stage: Optional[str] = typer.Option(
        None, "--from", help="Re-run from this stage onward."
    ),
    from_prompt: Optional[Path] = typer.Option(
        None,
        "--from-prompt",
        help=(
            "Continue a blocked run's review loop from task-review-1 with this prompt "
            "file's content (copied over the run's canonical prompt path)."
        ),
    ),
    yes: bool = typer.Option(False, "--yes", help="Approve all gates."),
    skip_gates: list[str] = typer.Option(
        [], "--skip-gates", help="Gate name(s) to skip (repeatable)."
    ),
    deny_gates: list[str] = _deny_gates_option(),
    gate_default: Optional[GateDefault] = _gate_default_option(),
    require_approval: bool = typer.Option(
        False,
        "--require-approval",
        help="Pause at the approve-task-prompt gate (default: no approval required).",
    ),
    strict: bool = typer.Option(False, "--strict", help="Fail on config warnings."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Plan only; no writes."),
    no_fetch: bool = typer.Option(
        False,
        "--no-fetch",
        help="Skip fetching and the base-branch freshness check (offline runs).",
    ),
    allow_incomplete_prereqs: bool = typer.Option(
        False,
        "--allow-incomplete-prereqs",
        help="Author even when earlier tasks in the same phase file are unticked.",
    ),
    max_revisions: Optional[int] = typer.Option(
        None,
        "--max-revisions",
        help=(
            "Review-round budget (default 3); the last round is review-only. "
            "Must be >= 1."
        ),
    ),
) -> None:
    """Generate and review a task prompt (workflow group 1)."""
    # Usage error before any work: a sub-review budget (0 or negative) is meaningless, so
    # refuse it here rather than after the author has written and committed a prompt (L4.3).
    if max_revisions is not None and max_revisions < 1:
        typer.echo(
            f"--max-revisions must be >= 1 (got {max_revisions}).", err=True
        )
        raise typer.Exit(EXIT_USAGE)
    repo, aidt, workspace = _roots()
    code = prompt_workflow.run(
        phase=phase,
        epic=epic,
        task=task,
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        approve_all=yes,
        skip_gates=list(skip_gates),
        deny_gates=list(deny_gates),
        gate_default=_gate_default_value(gate_default),
        require_approval=require_approval,
        strict=strict,
        dry_run=dry_run,
        no_fetch=no_fetch,
        allow_incomplete_prereqs=allow_incomplete_prereqs,
        max_revisions=max_revisions,
        resume=resume,
        from_stage=from_stage,
        from_prompt=from_prompt,
        stream=bool(_state["verbose"]),
    )
    raise typer.Exit(code)


def task_prompt_argument(
    args: Sequence[str], config: ResolvedConfig | None = None
) -> Optional[Path]:
    """``implement``'s task-prompt path from its one-or-three positional shape (X3.2 req 2).

    Two shapes are accepted: the single path an existing invocation passes, and the
    ``{phase} {epic} {task}`` id form. The id form is derived through
    :func:`aidw.workflows.prompt.canonical_prompt_rel` — the same helper ``aidw prompt`` uses
    for its ``default_rel`` — so the two commands cannot disagree about the canonical path,
    which since 04-X4.1 is
    ``<paths.implementation_results_dir>/<branch>/<branch>-prompt.md``
    (docs/specs/08-decisions.md §17 Z83) and therefore needs the resolved ``config``. ``epic``
    is parity-only: the canonical path carries no epic. The returned id-form path is
    repo-relative, so :func:`aidw.workflows.implement.resolve_prompt_argument` resolves it
    worktree-first exactly as it resolves the path form.

    The count rule stays pure and config-free so :func:`implement` can refuse a malformed
    shape before :func:`_roots` resolves anything: a shape that is neither one nor three
    positionals returns ``None`` whatever ``config`` says, and a single path is returned
    unchanged.
    """
    parts = list(args)
    if len(parts) == 1:
        return Path(parts[0])
    if len(parts) != 3 or config is None:
        return None
    phase, _epic, task = parts
    branch = implement_workflow.derive_branch_name(
        str(config["repo.branch_pattern"].value), phase=phase, task=task
    )
    if branch is None:
        # A malformed pattern is the workflow's own exit-2 refusal, with its own message;
        # this pure helper cannot render it, and inventing a path would hide it.
        return None
    return Path(prompt_workflow.canonical_prompt_rel(config, branch))


@_command()
def implement(
    args: list[str] = typer.Argument(
        ...,
        metavar="[TASK_PROMPT_PATH | PHASE EPIC TASK]",
        help=(
            "The generated task prompt's path, or the `{phase} {epic} {task}` id form "
            "(e.g. `04 X3 X3.2`), which resolves to the canonical "
            "`<implementation_results_dir>/<branch>/<branch>-prompt.md`."
        ),
    ),
    pr: Optional[int] = typer.Option(None, "--pr", help="Existing PR number, if any."),
    resume: bool = typer.Option(False, "--resume", help="Resume the latest run."),
    from_stage: Optional[str] = typer.Option(
        None, "--from", help="Re-run from this stage onward."
    ),
    parallel: bool = typer.Option(
        False, "--parallel", help="Run safe stage pairs concurrently."
    ),
    yes: bool = typer.Option(False, "--yes", help="Approve all gates."),
    skip_gates: list[str] = typer.Option([], "--skip-gates"),
    deny_gates: list[str] = _deny_gates_option(),
    gate_default: Optional[GateDefault] = _gate_default_option(),
    strict: bool = typer.Option(False, "--strict"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Implement a task prompt and open the PR (workflow group 2)."""
    if len(args) not in (1, 3):
        typer.echo(
            "implement takes either a task-prompt path or the `{phase} {epic} {task}` id "
            "form (e.g. `aidw implement 04 X3 X3.2`); got "
            f"{len(args)} argument(s): {' '.join(args)}",
            err=True,
        )
        raise typer.Exit(EXIT_USAGE)
    repo, aidt, workspace = _roots()
    # The id form's path is config-derived (04-X4.1), so the config is resolved only for it:
    # a plain path invocation keeps working in a repo whose config this toolkit cannot read,
    # until the workflow's own preflight refuses it with the same exit code and message.
    task_prompt_path = task_prompt_argument(
        args, _resolved_target_config(repo) if len(args) == 3 else None
    )
    if task_prompt_path is None:
        typer.echo(
            f"cannot derive the task prompt's path from `{' '.join(args)}`: a "
            "`repo.branch_pattern` that references both `{phase}` and `{task}` is "
            "required, or pass the prompt path directly",
            err=True,
        )
        raise typer.Exit(EXIT_USAGE)
    code = implement_workflow.run(
        task_prompt_path=task_prompt_path,
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        pr=pr,
        resume=resume,
        from_stage=from_stage,
        parallel=parallel,
        approve_all=yes,
        skip_gates=list(skip_gates),
        deny_gates=list(deny_gates),
        gate_default=_gate_default_value(gate_default),
        strict=strict,
        dry_run=dry_run,
        stream=bool(_state["verbose"]),
    )
    raise typer.Exit(code)


@_command()
def review(
    pr: int = typer.Option(..., "--pr", help="Pull request number."),
    yes: bool = typer.Option(False, "--yes"),
    strict: bool = typer.Option(False, "--strict"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    force_model: bool = typer.Option(
        False, "--force-model", help="Bypass the author/judge model check (recorded)."
    ),
) -> None:
    """Review a PR and publish findings as GitHub issues (workflow group 3)."""
    repo, aidt, workspace = _roots()
    code = review_workflow.run(
        pr=pr,
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        approve_all=yes,
        strict=strict,
        dry_run=dry_run,
        force_model=force_model,
        stream=bool(_state["verbose"]),
    )
    raise typer.Exit(code)


@_command()
def fix(
    pr: int = typer.Option(..., "--pr", help="Pull request number."),
    max_iterations: int = typer.Option(
        10,
        "--max-iterations",
        help="Bound the number of fix iterations (batches), not the number of fixes.",
    ),
    fix_batch: int = typer.Option(
        3,
        "--fix-batch",
        help=(
            "Approved follow-ups to fix per iteration (default 3); each iteration runs "
            "one test and one code-review over the whole batch. Must be positive."
        ),
    ),
    yes: bool = typer.Option(False, "--yes"),
    skip_gates: list[str] = typer.Option([], "--skip-gates"),
    deny_gates: list[str] = _deny_gates_option(),
    gate_default: Optional[GateDefault] = _gate_default_option(),
    strict: bool = typer.Option(False, "--strict"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    force_model: bool = typer.Option(False, "--force-model"),
) -> None:
    """Fix approved review follow-ups in bounded batches (workflow group 4)."""
    repo, aidt, workspace = _roots()
    code = fix_workflow.run(
        pr=pr,
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        max_iterations=max_iterations,
        fix_batch=fix_batch,
        approve_all=yes,
        skip_gates=list(skip_gates),
        deny_gates=list(deny_gates),
        gate_default=_gate_default_value(gate_default),
        strict=strict,
        dry_run=dry_run,
        force_model=force_model,
        stream=bool(_state["verbose"]),
    )
    raise typer.Exit(code)


@_command(name="approve-followups")
def approve_followups(
    pr: int = typer.Option(..., "--pr", help="Pull request number."),
    yes: bool = typer.Option(False, "--yes", help="Approve the gate without prompting."),
    skip_gates: list[str] = typer.Option([], "--skip-gates", help="Gate name(s) to skip."),
    deny_gates: list[str] = _deny_gates_option(),
    gate_default: Optional[GateDefault] = _gate_default_option(),
    strict: bool = typer.Option(False, "--strict"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Approve a PR's open review follow-up issues (workflow group 5)."""
    repo, aidt, workspace = _roots()
    code = approve_workflow.run(
        pr=pr,
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        approve_all=yes,
        skip_gates=list(skip_gates),
        deny_gates=list(deny_gates),
        gate_default=_gate_default_value(gate_default),
        strict=strict,
        dry_run=dry_run,
        stream=bool(_state["verbose"]),
    )
    raise typer.Exit(code)


def _resolved_target_config(repo: TargetRepo) -> ResolvedConfig:
    """The target's resolved config, or a ``format_issues`` refusal at exit 2.

    One resolution for the two CLI surfaces that need a resolved leaf before a workflow
    exists: ``implement``'s ``{phase} {epic} {task}`` id form needs
    ``paths.implementation_results_dir`` and ``repo.branch_pattern`` to build the prompt's
    path, and ``run`` hands that same leaf to the chain engine for the ``task_prompt``
    built-in (04-X4.1, docs/specs/08-decisions.md §17 Z83).
    :func:`aidw.target_config.resolve_workflow_config` is the workflows' own seam, so the
    refusals here — a config carrying validation ``ERROR``s and
    :func:`aidw.target_config.check_compatibility` — are exit 2 with the same text the
    workflow preflight would print, before any run record, chain record or worktree exists
    (docs/specs/06-configuration.md §12, docs/specs/chain-contract.md §10).
    """
    resolved, issues = resolve_workflow_config(repo.root, toolkit_version=__version__)
    if resolved is None:
        typer.echo(format_issues(issues), err=True)
        raise typer.Exit(EXIT_USAGE)
    return resolved


def _configured_chains(repo: TargetRepo) -> dict[str, ChainDefinition]:
    """The target's declared ``chains:``, in declaration order (07-C3.3).

    The discovery ladder is C2.1's and is not re-implemented here: ``resolve_config_path``
    is the only place ``<aidw_dir>/config.yaml`` is composed (so an ``aidw.config.yaml``
    pointer moves the chains too, never falling back to ``<target>/aidw/config.yaml``,
    §2.1), and ``load_target_config`` is the loader that applies the
    ``chains:``-requires-``schema_version: 2`` gate (never re-checked here, requirement 4).

    Every refusal — a bad pointer, a loader ``ERROR`` (including a mis-versioned
    ``chains:``), or a non-empty ``load_chains`` issue set (an invalid chain definition) —
    renders through ``format_issues`` and exits 2 before any chain record exists
    (``docs/specs/chain-contract.md`` §10; §2.2, §4.1). ``load_chains`` receives the one shared
    ``workflows=`` mapping (docs/specs/08-decisions.md §17 Z44 (d)), so a chain's ``args:`` keys are checked
    against the real ``run()`` signatures exactly as in the workflow preflight.
    """
    discovered = resolve_config_path(repo.root)
    if discovered.issues:
        typer.echo(format_issues(list(discovered.issues)), err=True)
        raise typer.Exit(EXIT_USAGE)
    declared = load_target_config(discovered.path)
    loader_errors = [issue for issue in declared.issues if issue.level == ERROR]
    if loader_errors:
        typer.echo(format_issues(loader_errors), err=True)
        raise typer.Exit(EXIT_USAGE)
    chains, issues = load_chains(declared, workflows=WORKFLOWS)
    if chains is None:
        typer.echo(format_issues(issues), err=True)
        raise typer.Exit(EXIT_USAGE)
    return chains


def _configured_chain(
    chains: Mapping[str, ChainDefinition], name: str
) -> ChainDefinition:
    """The declared chain ``name``, or :class:`UnknownChainError` (07-C3.3, Z41).

    An unknown ``<chain>`` is the exit-2 usage refusal of ``docs/specs/chain-contract.md`` §10,
    and Z41 names C3.3 as the first raise site of the reserved hierarchy. The message names
    the configured chains and nothing else: since 07-C7.1b a name is either declared in the
    target's ``chains:`` block or unknown (§11's ``<chain>`` is a *declared* name).
    """
    try:
        return chains[name]
    except KeyError:
        configured = ", ".join(f"`{chain}`" for chain in chains) or "none"
        raise UnknownChainError(
            f"unknown chain `{name}`; configured chains are {configured}"
        ) from None


def _chain_listing(chains: Mapping[str, ChainDefinition]) -> list[dict[str, Any]]:
    """The ``--list`` payload, in declaration order (§11, docs/specs/08-decisions.md §17 Z44 (a)/(b)).

    One entry per chain with its declared inputs' ``name``/``type``/``required``, in the
    order ``load_chains`` returns (the ``chains:`` mapping's declaration order, never
    sorted) and the order the inputs declare. ``default`` is printed by neither form (§11).
    """
    return [
        {
            "name": chain.name,
            "inputs": [
                {
                    "name": declared.name,
                    "type": declared.type,
                    "required": declared.required,
                }
                for declared in chain.inputs.values()
            ],
        }
        for chain in chains.values()
    ]


def _print_chain_list(chains: Mapping[str, ChainDefinition]) -> None:
    """The text ``--list`` form: every chain, then its inputs' name/type/required-ness.

    §11 fixes the *content* and the *order*, not the layout, so this is deliberately not a
    byte-stable format (no test goldens whitespace). One line per input keeps it greppable;
    a chain with no inputs says so rather than printing a bare name.
    """
    if not chains:
        typer.echo("no chains configured")
        return
    for chain in chains.values():
        typer.echo(chain.name)
        if not chain.inputs:
            typer.echo("  (no inputs)")
            continue
        for declared in chain.inputs.values():
            requiredness = "required" if declared.required else "optional"
            typer.echo(f"  {declared.name}  {declared.type}  {requiredness}")


def _declared_inputs_text(definition: ChainDefinition) -> str:
    """The declared inputs for a refusal message: ``a (string), b (int)``."""
    if not definition.inputs:
        return "none"
    return ", ".join(
        f"`{declared.name}` ({declared.type})"
        for declared in definition.inputs.values()
    )


def _resolve_chain_path(
    definition: ChainDefinition,
    subject: str,
    value: str,
    control_worktree: Path,
) -> Path:
    """Resolve one declared ``path`` value and require it to exist (§4.1, reqs 4–5).

    The one place the target-dependent half of a ``path`` input lives, shared by a supplied
    ``--set`` value and a declared ``default`` so the two cannot disagree about the rule:
    ``control_worktree / value``, pathlib's absolute-wins rule — the same convention
    :func:`aidw.target_config._target_path` and ``aidw tasks`` use — and the result must
    exist. ``subject`` is how the refusal names whose value failed (an ``--set`` input or a
    declaration), because the two need different fixes: a supplied value is the operator's
    to correct, an absent default is the config's.
    """
    resolved = control_worktree / value
    if not resolved.exists():
        raise ChainFieldError(
            f"chain `{definition.name}`: {subject} (declared `path`) — {value!r} resolves "
            f"to {resolved}, which does not exist"
        )
    return resolved


def _resolve_chain_inputs(
    definition: ChainDefinition,
    raw_inputs: Sequence[str],
    control_worktree: Path,
) -> dict[str, Any]:
    """Parse and check ``--set k=v`` against a chain's declared inputs (§4.1, reqs 3–5).

    The value half is :func:`aidw.chain_registry.coerce_input` (pure, per type); the two
    steps that need the target are here, because only the CLI resolves it: a ``path``
    value resolves against the control worktree and must exist (:func:`_resolve_chain_path`).

    ``--set`` splits on the **first** ``=`` only (a path may legitimately contain one)
    and must contain one. Each refusal raises :class:`ChainFieldError` naming the chain,
    the input, the value and the declared type; the caller renders it as the exit-2 usage
    refusal, before any chain record exists.

    Inputs not supplied carry their declared ``default``, so the returned mapping is the
    chain's **complete** input set rather than only what the operator typed: defaults are
    values, not listing metadata — the point of declaring one in §4.1 — and a ``path``
    default goes through the same resolution and must-exist rule as a supplied value.
    ``required`` is ``True`` exactly when the declaration has no ``default``
    (:class:`aidw.chain_registry.ChainInput`), so a *missing required* input is the only
    other refusal and every input is either supplied, defaulted or refused.
    """
    values: dict[str, Any] = {}
    for raw in raw_inputs:
        name, separator, value = raw.partition("=")
        if not separator:
            raise ChainFieldError(
                f"chain `{definition.name}`: `--set {raw}` is not a `name=value` input — "
                "`--set` takes the form `--set k=v`"
            )
        declared = definition.inputs.get(name)
        if declared is None:
            raise ChainFieldError(
                f"chain `{definition.name}`: input `{name}` is not declared, so value "
                f"{value!r} has no expected type — the declared inputs are "
                f"{_declared_inputs_text(definition)}"
            )
        try:
            coerced = coerce_input(value, declared.type)
        except ChainFieldError as exc:
            raise ChainFieldError(
                f"chain `{definition.name}`: input `{name}` (declared `{declared.type}`) "
                f"— {exc}"
            ) from None
        if declared.type == "path":
            coerced = _resolve_chain_path(
                definition, f"input `{name}`", coerced, control_worktree
            )
        values[name] = coerced

    for declared in definition.inputs.values():
        if declared.name in values:
            continue
        if declared.required:
            raise ChainFieldError(
                f"chain `{definition.name}`: input `{declared.name}` (declared "
                f"`{declared.type}`) is required and no `--set` value was supplied"
            )
        values[declared.name] = (
            _resolve_chain_path(
                definition,
                f"declared default for input `{declared.name}`",
                str(declared.default),
                control_worktree,
            )
            if declared.type == "path"
            else declared.default
        )
    return values


@_command(name="run")
def run_chain(
    chain: Optional[str] = typer.Argument(
        None,
        help="A configured chain name: a `chains:` entry of the target's config.",
    ),
    list_chains: bool = typer.Option(
        False,
        "--list",
        help=(
            "List every configured chain with its declared inputs (name, type, "
            "required-ness) in declaration order, and exit 0."
        ),
    ),
    json_output: bool = typer.Option(
        False, "--json", help="With --list, emit one JSON object instead of text."
    ),
    set_inputs: list[str] = typer.Option(
        [],
        "--set",
        help=(
            "Set a declared chain input as k=v (repeatable; the first `=` splits). "
            "The only input channel — there are no per-input flags."
        ),
    ),
    resume: bool = typer.Option(
        False,
        "--resume",
        help=(
            "Resume the newest chain record for this chain and run branch: re-run the "
            "first step whose recorded status is not `succeeded`."
        ),
    ),
    from_step: Optional[str] = typer.Option(
        None,
        "--from",
        help=(
            "Start at this chain step id (a step id, never a workflow stage name). "
            "Alone it starts a new chain record; with `--resume` it continues the adopted "
            "record at that step."
        ),
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Print the ordered plan and write nothing (§11)."
    ),
) -> None:
    """List the configured chains, or run one workflow chain (``docs/specs/chain-contract.md`` §11).

    ``--list`` prints every configured chain and its declared inputs in declaration order
    (``--json`` emits the same content and order as one object); ``<chain>`` runs a
    configured chain, whose inputs arrive only through repeatable ``--set k=v``. Since
    07-C4.2 the run is the chain engine's — ``aidw.workflows.chain.run_chain`` executes the
    declared ``workflow`` steps in order and returns the first non-zero step exit unchanged
    (``docs/specs/chain-contract.md`` §3.1, §10; docs/specs/04-workflows.md §8.6).

    ``--resume`` and ``--from <step-id>`` are the chain layer's own (``docs/specs/chain-contract.md``
    §9, 07-C6.1): ``--resume`` adopts the newest chain record for this chain and run branch
    and re-runs the first step that is not ``succeeded``; ``--from`` names a **chain step id**
    (never a workflow stage name) and starts a new record at it unless ``--resume`` continues
    the adopted one. Neither is ever forwarded into the workflow a step dispatches (H13).

    Since 07-C7.1b there is **one** surface: ``<chain>`` is a name the target's ``chains:``
    block declares, and any other name — including the three historical compositions the
    reference config happens to use — is the same exit-2 unknown-chain refusal (§10). Gate
    authority is a step's declared ``gates:`` policy (§7.2) and inputs are ``--set`` only
    (§4.1), so ``aidw run`` declares no per-stage option at all.
    """
    if json_output and not list_chains:
        typer.echo("--json requires --list: use `aidw run --list --json`", err=True)
        raise typer.Exit(EXIT_USAGE)

    # §11's two invocation forms are exclusive. `<chain>` is itself positional, so the
    # refusal is about that positional and `--set`: `--list` describes, it never runs, so
    # an input to run with or a chain to run cannot accompany it.
    if list_chains and chain is not None:
        typer.echo(
            "--list takes no <chain>: "
            "`aidw run --list [--json]` lists; `aidw run <chain> [--set k=v ...]` runs",
            err=True,
        )
        raise typer.Exit(EXIT_USAGE)
    if list_chains and set_inputs:
        typer.echo(
            "--list takes no `--set`: a `--set` belongs to `aidw run <chain> --set k=v`",
            err=True,
        )
        raise typer.Exit(EXIT_USAGE)

    repo, aidt, workspace = _roots()

    if list_chains:
        configured = _configured_chains(repo)
        if json_output:
            typer.echo(json.dumps({"chains": _chain_listing(configured)}))
        else:
            _print_chain_list(configured)
        return

    if chain is None:
        typer.echo(
            "aidw run requires a chain name or --list: `aidw run <chain> [--set k=v ...]` "
            "or `aidw run --list [--json]`",
            err=True,
        )
        raise typer.Exit(EXIT_USAGE)

    # The declared block is loaded under the same discovery ladder as `--list`, so both
    # forms read one file (§2.1). An unknown name raises UnknownChainError (Z41) and every
    # refusal here happens at exit 2 *before* a chain record could exist (§10).
    try:
        definition = _configured_chain(_configured_chains(repo), chain)
        inputs = _resolve_chain_inputs(definition, set_inputs, repo.root)
    except (UnknownChainError, ChainFieldError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(EXIT_USAGE) from None
    # The ``task_prompt`` built-in's directory is config-derived (04-X4.1): resolved here,
    # once, so the engine holds no config I/O and a broken config is this exit-2 refusal
    # rather than a token's exit 4.
    resolved = _resolved_target_config(repo)
    # The engine (07-C4.2, docs/specs/04-workflows.md §8.6, `docs/specs/chain-contract.md` §3.1): steps in declared
    # order, one whole workflow run each, the first non-zero exit returned unchanged
    # (§10). `--dry-run` prints the plan and writes nothing (§11). `--resume`/`--from`
    # are the **chain** layer's (C6.1, contract §9): the engine's keyword is `from_step`
    # because a chain `--from` takes a step id, never a workflow stage name — and neither
    # flag is ever forwarded into the workflow a step dispatches. The chain holds no
    # worktree lock: each workflow acquires and releases its own.
    raise typer.Exit(
        chain_workflow.run_chain(
            definition,
            inputs,
            repo=repo,
            aidt=aidt,
            workspace=workspace,
            implementation_results_dir=str(
                resolved["paths.implementation_results_dir"].value
            ),
            dry_run=dry_run,
            stream=bool(_state["verbose"]),
            resume=resume,
            from_step=from_step,
        )
    )


# --------------------------------------------------------------------------- #
# Inspection
# --------------------------------------------------------------------------- #


@_command()
def tasks(
    todo: bool = typer.Option(False, "--todo", help="Only unchecked tasks."),
    phase: Optional[str] = typer.Option(None, "--phase", help="Filter by phase."),
    epic: Optional[str] = typer.Option(None, "--epic", help="Filter by epic."),
    show: Optional[str] = typer.Option(
        None, "--show", help='Show one task: "<phase> <epic> <task>".'
    ),
    next_: bool = typer.Option(False, "--next", help="Show the next unchecked task."),
    validate: bool = typer.Option(
        False,
        "--validate",
        help="Report malformed entries as `{file}:{line}: {rule} — {message}`.",
    ),
) -> None:
    """List, inspect or validate roadmap tasks parsed from the configured roadmap."""
    repo, _aidt, _workspace = _roots()
    # D15/D17: where the roadmap lives is target-repo configuration, not an AIDT constant
    # — ``paths.roadmap_dir`` plus ``paths.roadmap_glob``. Loaded and resolved here exactly
    # like ``config show`` so a broken config fails closed (stderr + EXIT_STAGE_FAILURE, no
    # listing) instead of silently listing the wrong or an empty roadmap (E3.2/E3.3).
    # 07-C2.1: the config path comes from the one discovery resolution, so an
    # ``aidw.config.yaml`` pointer's ``<aidw_dir>/config.yaml`` is the file this listing
    # resolves — never a second composition of ``<target>/aidw/config.yaml``. A bad
    # pointer is refused like a broken config (fail closed, no fallback).
    # 07-C2.1: one load+resolve, through the same entry point the workflows use, so a
    # pointer repo's `<aidw_dir>/config.yaml` is the file this listing reads and the
    # resolved leaves are the ones the workflows run. A bad pointer or a broken config is
    # refused like every other config error, never resolved partially.
    resolved, config_issues = load_and_resolve(repo.root, toolkit_version=None)
    if resolved is None:
        typer.echo(format_issues(list(config_issues)), err=True)
        raise typer.Exit(EXIT_STAGE_FAILURE)
    # ``repo.root / value``: pathlib lets an absolute value win, which is the same rule
    # every other §3.4 read-path resolves by (``target_config._target_path``). Deliberately
    # no ``validate_paths`` here: this command only needs the roadmap location, so it must
    # work on a roadmap-only repo (the read-path preflight belongs to the workflows, E3.7).
    roadmap_dir = repo.root / str(resolved["paths.roadmap_dir"].value)
    entries = load_tasks(roadmap_dir, str(resolved["paths.roadmap_glob"].value))
    if not entries:
        typer.echo("no roadmap tasks found", err=True)
        raise typer.Exit(EXIT_USAGE)

    # E5.3: format validation is a full-list report, so it runs before (and instead of)
    # every filter/show branch — the filters must never narrow what is validated, or an
    # issue outside the filter would go unreported. Issues go to stdout (the report
    # convention `agents validate`/`prompts check` follow); stderr stays the refusal
    # channel used above. Exit is nonzero because a malformed roadmap is a bad request.
    if validate:
        issues = validate_tasks(entries)
        for issue in issues:
            typer.echo(f"{issue.file}:{issue.line}: {issue.rule} — {issue.message}")
        if issues:
            raise typer.Exit(EXIT_USAGE)
        return

    if show:
        parts = show.split()
        if len(parts) != 3:
            typer.echo('--show requires "<phase> <epic> <task>"', err=True)
            raise typer.Exit(EXIT_USAGE)
        entry = find_task(entries, parts[0], parts[1], parts[2])
        if entry is None:
            typer.echo(f"task not found: {show}", err=True)
            raise typer.Exit(EXIT_USAGE)
        typer.echo(
            f"{entry.phase} {entry.epic} {entry.task}  "
            f"[{'x' if entry.done else ' '}] {entry.title}"
        )
        if entry.epic_title:
            typer.echo(f"Epic:      {entry.epic_title}")
        typer.echo(f"Branch:    {entry.branch}")
        typer.echo(f"File:      {entry.file}:{entry.line}")
        if entry.done_when:
            typer.echo(f"Done when: {entry.done_when}")
        if entry.citations:
            typer.echo(f"Specs:     {', '.join(entry.citations)}")
        return

    if next_:
        entry = next_todo(entries, phase=phase)
        if entry is None:
            typer.echo("no unchecked tasks match")
            return
        typer.echo(f"{entry.phase} {entry.epic} {entry.task}  {entry.title}")
        return

    result = filter_tasks(entries, phase=phase, epic=epic, todo=todo)
    if not result:
        typer.echo("no matching tasks")
        return
    for entry in result:
        mark = "x" if entry.done else " "
        typer.echo(
            f"[{mark}] {entry.phase:<5} {entry.epic:<3} {entry.task:<8} {entry.title}"
        )


@_command()
def worktree(
    action: str = typer.Argument("list", help="add | list | remove"),
    branch: Optional[str] = typer.Argument(
        None, help="Branch for `add` (created) or `remove` (removed)."
    ),
    base: Optional[str] = typer.Option(
        None,
        "--base",
        help="Base branch for `add` (default: the target's base branch, currently main).",
    ),
    json_output: bool = typer.Option(
        False, "--json", help="Emit `list` as a JSON array of path/branch/detached."
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="`remove`: override the dirty-tree and unmerged-branch refusals.",
    ),
) -> None:
    """Add, list, or remove the task worktree (EXTRACTION.md §3.3).

    A thin, safe wrapper over the E2.1 primitives: every git call happens inside this
    command body, so resolving the roots gains no spawn, and the only mutating calls
    are git's own worktree add and worktree remove. Remove takes a branch and resolves
    it to a path first — passing the branch name to git as a path would fail opaquely,
    or target an unrelated same-named directory.

    Remove refuses a dirty tree or an unmerged branch (checked here because git's own
    worktree remove accepts a clean-but-unmerged branch), reporting the dirty cause
    first; --force is the only override. Unmerged is is_ancestor(branch,
    target.base_branch) and anything but True fails closed, including None (git could
    not answer), so a missing base branch can never pass the check.
    """
    if action not in {"add", "list", "remove"}:
        typer.echo(f"unknown action: {action} (expected add | list | remove)", err=True)
        raise typer.Exit(EXIT_USAGE)
    if action != "list" and not branch:
        typer.echo(f"usage: aidw worktree {action} <branch>", err=True)
        raise typer.Exit(EXIT_USAGE)
    if action == "list" and (branch is not None or base is not None or force):
        typer.echo("usage: aidw worktree list [--json]", err=True)
        raise typer.Exit(EXIT_USAGE)
    if action == "add" and (json_output or force):
        typer.echo("usage: aidw worktree add <branch> [--base <branch>]", err=True)
        raise typer.Exit(EXIT_USAGE)
    if action == "remove" and (base is not None or json_output):
        typer.echo("usage: aidw worktree remove <branch> [--force]", err=True)
        raise typer.Exit(EXIT_USAGE)

    target, _toolkit, _workspace = _roots()

    if action == "list":
        entries = git.worktrees(target.root)
        if json_output:
            # One object per worktree, never a {branch: path} mapping: a detached HEAD
            # has no branch, and a dict would silently drop it. ``str(Path)`` is
            # required because ``json.dumps`` rejects Path objects.
            typer.echo(
                json.dumps(
                    [
                        {
                            "path": str(entry.path),
                            "branch": entry.branch,
                            "detached": entry.detached,
                        }
                        for entry in entries
                    ]
                )
            )
            return
        for entry in entries:
            label = entry.branch if entry.branch is not None else "<detached>"
            typer.echo(f"{label}  {entry.path}")
        return

    if action == "add":
        existing = git.worktree_for_branch(target.root, branch)
        if existing is not None:
            # §3.2 one-branch-one-worktree: git would refuse this second checkout too,
            # but the pre-check names the branch and the path instead of relaying an
            # opaque failure.
            typer.echo(
                f"refusing to add worktree for '{branch}': already checked out at "
                f"{existing} (one branch, one worktree)",
                err=True,
            )
            raise typer.Exit(EXIT_REFUSED)
        base_branch = base or target.base_branch
        created = git.add_worktree(target.root, branch, base_branch=base_branch)
        if created is None:
            # ``add_worktree`` discards git's stderr, so only an actionable generic
            # refusal can be emitted here.
            typer.echo(
                f"refusing to add worktree for '{branch}' from '{base_branch}': git "
                "declined (does the branch already exist, or is the target path "
                "occupied?)",
                err=True,
            )
            raise typer.Exit(EXIT_REFUSED)
        typer.echo(str(created))
        return

    # remove — resolve branch -> path before touching anything.
    path = git.worktree_for_branch(target.root, branch)
    if path is None:
        typer.echo(f"unknown worktree branch: {branch}", err=True)
        raise typer.Exit(EXIT_USAGE)

    if not force:
        # Dirty first: "never delete uncommitted work" is the headline invariant, so it
        # wins when both unsafe cases hold.
        if not git.is_clean(path):
            typer.echo(
                f"refusing to remove worktree '{branch}' at {path}: it has uncommitted "
                "changes (re-run with --force to discard them)",
                err=True,
            )
            raise typer.Exit(EXIT_REFUSED)
        merged = git.is_ancestor(target.root, branch, target.base_branch)
        if merged is not True:
            if merged is False:
                cause = f"is not merged into '{target.base_branch}'"
            else:
                cause = (
                    "has an unverifiable merge state against "
                    f"'{target.base_branch}' (git could not answer)"
                )
            typer.echo(
                f"refusing to remove worktree '{branch}' at {path}: the branch {cause} "
                "(re-run with --force to discard it)",
                err=True,
            )
            raise typer.Exit(EXIT_REFUSED)

    if not git.remove_worktree(target.root, path, force=force):
        # ``remove_worktree`` discards git's stderr, so only a generic refusal can be
        # emitted here. Vary the hint on ``force``: a user who already passed
        # ``--force`` must not be told to re-run it (review follow-up #47).
        if force:
            hint = "even with --force (is the worktree locked or busy?)"
        else:
            hint = "(re-run with --force to retry)"
        typer.echo(
            f"refusing to remove worktree '{branch}' at {path}: git declined {hint}",
            err=True,
        )
        raise typer.Exit(EXIT_REFUSED)
    typer.echo(str(path))


@_command()
def agents(
    action: str = typer.Argument("list", help="list | show | validate"),
    agent_id: Optional[str] = typer.Argument(None, help="Agent id for `show`."),
    strict: bool = typer.Option(
        False, "--strict", help="Treat warnings as failures when validating."
    ),
) -> None:
    """List, inspect, or validate agent configs."""
    repo, aidt, _workspace = _roots()
    configs, issues = load_all(aidt.root, repo.root)

    if action == "list":
        width = max((len(a.id) for a in configs.values()), default=4)
        for agent in sorted(configs.values(), key=lambda a: a.id):
            marker = "" if not agent.issues else "  (invalid)"
            typer.echo(
                f"{agent.id.ljust(width)}  {agent.qualified_model}  "
                f"tools=[{','.join(agent.tools) or 'none'}]  "
                f"session={agent.session}{marker}"
            )
        return

    if action == "show":
        if not agent_id or agent_id not in configs:
            typer.echo(f"unknown agent: {agent_id}", err=True)
            raise typer.Exit(EXIT_USAGE)
        agent = configs[agent_id]
        typer.echo(f"id:          {agent.id}")
        typer.echo(f"description: {agent.description}")
        typer.echo(f"model:       {agent.qualified_model}")
        typer.echo(f"thinking:    {agent.thinking}")
        typer.echo(f"tools:       {', '.join(agent.tools) or '(none)'}")
        typer.echo(f"session:     {agent.session}")
        typer.echo(f"cwd:         {agent.cwd}")
        typer.echo(f"agents_md:   {agent.agents_md}")
        if agent.system_prompt.file:
            typer.echo(f"system:      {agent.system_prompt.mode} {agent.system_prompt.file}")
        typer.echo(f"timeout:     {agent.timeout_seconds}s")
        for issue in agent.issues:
            typer.echo(f"  [{issue.level}] {issue.message}")
        return

    if action == "validate":
        errors = [i for i in issues if i.level == ERROR]
        warnings = [i for i in issues if i.level == WARNING]
        if issues:
            typer.echo(format_issues(issues))
        typer.echo(
            f"{len(configs)} agent config(s): {len(errors)} error(s), {len(warnings)} warning(s)"
        )
        if errors or (strict and warnings):
            raise typer.Exit(EXIT_STAGE_FAILURE)
        return

    typer.echo(f"unknown action: {action} (expected list | show | validate)", err=True)
    raise typer.Exit(EXIT_USAGE)


@_command(name="exec")
def exec_stage(
    agent: str = typer.Option(..., "--agent", help="Agent id from agent-configs."),
    prompt: str = typer.Option(..., "--prompt", help="Prompt name (e.g. code-review) or path."),
    var: list[str] = typer.Option(
        [], "--var", help="Positional prompt variable (repeatable)."
    ),
    workflow: str = typer.Option("stage", "--workflow", help="Workflow label for the run."),
    label: str = typer.Option("manual", "--label", help="Run label (run id suffix)."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Plan only; no writes."),
    strict: bool = typer.Option(False, "--strict", help="Fail on config warnings."),
    retry_transient: bool = typer.Option(
        True, "--retry-transient/--no-retry-transient",
        help="Retry once on a transient Pi invocation error.",
    ),
) -> None:
    """Run a single agent stage (the primitive workflows build on)."""
    repo, aidt, workspace = _roots()
    state_root = workspace.state_root
    runs_root = state_root / "runs"
    agents, issues = load_all(aidt.root, repo.root)
    errors = [i for i in issues if i.level == ERROR]
    warnings = [i for i in issues if i.level == WARNING]
    if errors or (strict and warnings):
        typer.echo(format_issues(errors + (warnings if strict else [])))
        raise typer.Exit(EXIT_STAGE_FAILURE)

    # `exec` accepts a prompt *name* or a *path* (D14 precedence 1). An absolute value,
    # or one containing a directory separator, is the declared explicit prompt — the
    # resolver resolves it against the target root (a bare path would otherwise be
    # ambiguous with a name). A bare name, including the `code-review.md` form, goes
    # through the shadow/toolkit levels after normalisation (E4.2). The raw declared
    # value also rides on the spec so the same file reaches Pi's `--prompt-template`
    # roots (EXTRACTION.md §3.6).
    is_explicit = (
        Path(prompt).is_absolute()
        or os.sep in prompt
        or (os.altsep is not None and os.altsep in prompt)
    )
    explicit_prompt = prompt if is_explicit else None
    prompt_name = Path(prompt).stem if is_explicit else prompt

    try:
        prompt_path = resolve_prompt(
            aidt.root, repo.root, prompt_name, explicit_prompt
        )
    except Exception as exc:  # pragma: no cover - defensive
        typer.echo(str(exc), err=True)
        raise typer.Exit(EXIT_USAGE) from exc

    # `exec` resolves no target config (wiring the config preflight into it would change
    # its failure surface, which E8.2 does not own), so it records the toolkit version and
    # leaves both config fields `None` rather than asserting an identity it never used.
    # W1.2: `exec --dry-run` is a plan, so it creates no run — the same rule the five
    # workflows follow. `state_mod.planned_run` has `create_run`'s exact signature and
    # publishes nothing, and `NullLogger` has `RunLogger`'s interface without the mkdir,
    # so neither the run directory nor `state.json` nor a `run.log` is created.
    run = (state_mod.planned_run if dry_run else state_mod.create_run)(
        runs_root,
        repo.root,
        workflow,
        label=label,
        strict=strict,
        branch=git.current_branch(repo.root),
        toolkit_version=__version__,
    )
    if dry_run:
        directory = Path(state_mod.PLANNED_RUN_DIR_TEXT)
        logger = NullLogger(stream=bool(_state["verbose"]))
    else:
        directory = state_mod.run_dir(runs_root, run.run_id)
        logger = RunLogger(directory, stream=bool(_state["verbose"]))
    spec = StageSpec(
        name=prompt_path.stem,
        agent_id=agent,
        prompt=prompt_path,
        variables=list(var),
        workflow=workflow,
        explicit_prompt=explicit_prompt,
    )

    try:
        record = run_stage(
            spec,
            repo_root=repo.root,
            toolkit_root=aidt.root,
            state=run,
            logger=logger,
            agents=agents,
            dry_run=dry_run,
            retry_transient=retry_transient,
            runs_root=runs_root,
        )
    except (ValueError, FileNotFoundError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(EXIT_USAGE) from exc

    if not dry_run:
        typer.echo(f"run:      {run.run_id}")
    else:
        # X3.2 req 4: `run_stage(dry_run=True)` mints the shared plan record as `succeeded`
        # (Z14 keeps that for every workflow's `[succeeded] (planned)` line), so `exec` —
        # the one command whose plan block *is* `stage_lines` — renders it as the plan it
        # is. `state.PLANNED` already renders `[planned]`; nothing in the runner moves.
        record = dataclasses.replace(record, status=state_mod.PLANNED)
    for line in stage_lines(record, repo_root=repo.root):
        typer.echo(line)
    # A dry run writes no `prompts/<stage>.rendered.md`, so it echoes no path: a *planned*
    # path would name the run id this plan never created (W1.2 req 6). The real-run echo is
    # unchanged.
    if record.rendered_prompt and not dry_run:
        rendered_rel = (
            runs_root / run.run_id / record.rendered_prompt
        ).relative_to(state_root)
        typer.echo(f"rendered: {rendered_rel}")

    if (
        not dry_run
        and record.status == state_mod.SUCCEEDED
        and run.status != state_mod.SUCCEEDED
    ):
        run.status = state_mod.SUCCEEDED
        state_mod.save(directory, run)

    if dry_run:
        typer.echo("dry-run complete; Pi not invoked")
        return

    out = record.artifacts.get("out")
    if out and Path(out).is_file():
        typer.echo("--- final message ---")
        typer.echo(Path(out).read_text(encoding="utf-8").rstrip())

    if record.status != state_mod.SUCCEEDED:
        raise typer.Exit(EXIT_STAGE_FAILURE)


#: The §3.3 classification, the run-row shape and the Pi-log recovery moved to
#: :mod:`aidw.report` in 10-OB4.1 (docs/specs/run-observability.md §6.3, Z112(e)) so the
#: dashboard's detail panel and ``runs show`` render through one implementation. These names
#: stay as re-export shims for the two the CLI still calls (`_run_outcome`, `_run_row`) and
#: for `_recovered_stage`, so nothing that referenced them by this module's spelling breaks.
_run_outcome = report.run_outcome
_recovered_stage = report.recovered_stage
_run_row = report.run_row


#: `aidw dashboard`'s actions, in the order the help and the unknown-action message list
#: them. **Empty in this task** (docs/specs/run-observability.md §6.3, §17 Z112(g)): the bare
#: command opens the TUI, and OB5.1's `serve` (the HTTP view, §6.4) is the first — and only —
#: token this tuple gains. Keeping the set as one module constant, the `RUNS_ACTIONS`
#: precedent, is what makes that one edited tuple plus one dispatch branch rather than a
#: second command shape the flat-command guard and `tests/test_cli.py:SUBCOMMANDS` do not cover.
DASHBOARD_ACTIONS: tuple[str, ...] = ()

#: The one stderr line a missing `tui` extra prints (§9's missing-extra bullet, §14's
#: exit-code paragraph, Z112(d)): exit 1 naming the extra and its install command, because
#: the argv was valid and an unusable environment is not a usage error.
MISSING_TUI_MESSAGE = (
    "the dashboard needs the `tui` extra: install it with "
    '`pip install "aidt[tui]"` (or `uv sync --extra tui`)'
)

#: `aidw runs`'s actions, in the order the help and the unknown-action message list them.
#: One vocabulary for both, so `aidw runs --help` and a refusal cannot disagree.
RUNS_ACTIONS: tuple[str, ...] = (
    "list",
    "show",
    "resume",
    "summary",
    "stats",
    "failures",
    "sync",
)

#: The actions that render one of the shipped query functions over the derived index
#: (`summary`/`stats` from OB3.1, `failures` from OB3.2). They are flat on this command
#: (the `gate` precedent) rather than a sub-app, so `GlobalOptionsGroup`'s top-level-only
#: option map needs no rework (§6.2, Z107(a)), and each pays the full lazy-sync contract:
#: a lock timeout reads the existing DB with a note, an unusable index is exit 1 (§9).
RUNS_VIEW_ACTIONS: tuple[str, ...] = ("summary", "stats", "failures")

#: The actions whose source is ``state.json`` rather than the index. §4.1's lazy sync runs
#: before them too (Z107(d), Z109(6)) but **best-effort**: their data never depends on the
#: index, so neither a peer's lock nor a damaged cache may fail them (AC-5, §9).
RUNS_STATE_ACTIONS: tuple[str, ...] = ("list", "show")

#: `aidw runs failures --reason`'s vocabulary, ordered for the usage message only. The
#: closed set is `aidw.outcome.REASONS` (Z109(4)); this is that set sorted, so the message
#: cannot drift from the validator and the reserved `preflight-refused` is accepted here
#: exactly as the query accepts it (it matches nothing, because no writer records it).
RUNS_FAILURE_REASONS: tuple[str, ...] = tuple(sorted(REASONS))

#: `aidw runs stats --by`'s vocabulary — the keys of :data:`aidw.report.STATS_GROUPINGS`,
#: which is also the renderer's lookup, so the two cannot spell a grouping differently.
RUNS_STATS_GROUPINGS: tuple[str, ...] = tuple(report.STATS_GROUPINGS)

#: `aidw runs stats --metric`'s vocabulary: the three metrics plus the `all` column set.
RUNS_STATS_METRICS: tuple[str, ...] = (*report.STATS_METRICS, report.STATS_METRIC_ALL)


def _runs_refused_command_tokens(action: str, run_id: Optional[str]) -> list[str]:
    """The `command_tokens` for :func:`_runs_refuse_repo`, from the argv the group parsed.

    The same shape :func:`misplaced_global_option` builds for the guard: the subcommand
    and every trailing token the operator typed, minus the misplaced `--repo` and its
    value — so a copyable correction keeps `--json`/`--by`/… instead of silently dropping
    them (review follow-up #298). The walk is the guard's own (a declared option consumes
    its value; `--repo` is declared here, so it is found *before* the skip line), over the
    argv :class:`GlobalOptionsGroup` stashed, the exact tokens Click dispatched on. A
    direct callback invocation outside the group has no stash and falls back to the
    subcommand and its positional alone: still correct, just less helpful.
    """
    fallback = ["runs", action, *([run_id] if run_id else [])]
    argv = _state.get("argv")
    if not isinstance(argv, list):
        return fallback
    position = subcommand_position(argv, ("runs",))
    if position is None:
        return fallback
    start, _subcommand = position
    declared = _declared_options(typer.main.get_command(app).commands["runs"])
    index = start + 1
    while index < len(argv):
        token = argv[index]
        if token == "--":
            return fallback
        option, spelling, inline = global_option_form(token)
        if option is not None and spelling == "--repo":
            # The offending flag and its value are excised together, as the guard does;
            # `--repo=<slug>` is one token, so there is no second token to skip.
            end = index + 1
            if inline is None and end < len(argv) and not argv[end].startswith("-"):
                end += 1
            return [*argv[start:index], *argv[end:]]
        # A declared option consumes its value, which must not be read as the flag.
        index += 2 if declared.get(token) and "=" not in token else 1
    return fallback


def _runs_refuse_repo(action: str, run_id: Optional[str]) -> None:
    """`runs`'s own exit-2 diagnosis for a `--repo` on a non-`stats` action (Z107(b)).

    `runs` now *declares* `--repo` as `stats`'s slug filter, and the pre-dispatch guard
    exempts a command's declared options — so the token never reaches
    :func:`misplaced_global_option` and the command owns the diagnosis. The text is that
    function's own, from the one formatter, so the two sites cannot drift; the command
    tokens are the guard's own shape too — the subcommand and every trailing token the
    operator typed, minus the misplaced flag and its value (#298) — while the metavar is
    kept and the slug is not echoed as a path, because a slug is exactly what the global
    spelling would misread here.
    """
    typer.echo(
        corrected_placement_message(
            "--repo",
            token="--repo",
            value=None,
            command_tokens=_runs_refused_command_tokens(action, run_id),
        ),
        err=True,
    )
    raise typer.Exit(EXIT_USAGE)


def _runs_reason_selection(reason: Optional[str]) -> Optional[str]:
    """Validate `failures`'s `--reason` against the closed vocabulary (Z109(4)).

    Checked here, in the body, rather than by a Typer ``Choice``: `--reason` is declared on
    the shared `runs` command, so a parse-time constraint would fail bare `runs`, `list`,
    `show`, `resume`, `summary`, `stats` and `sync` before the action branch runs (the same
    reason `_runs_stats_selection` exists). An unknown value is §14's usage error (exit 2)
    naming the expected set — never a silent empty result, which would read as "nothing
    failed" (Z105(iv)).
    """
    if reason is None or reason in REASONS:
        return reason
    expected = " | ".join(RUNS_FAILURE_REASONS)
    typer.echo(f"invalid --reason: {reason} (expected {expected})", err=True)
    raise typer.Exit(EXIT_USAGE)


def _runs_stats_selection(by: Optional[str], metric: str) -> str:
    """Validate `stats`'s two presentation selectors, returning the grouping (Z107(a)).

    Checked here, in the body, rather than by a Typer ``Choice``: `--by`/`--metric` are
    declared on the shared `runs` command, so a parse-time constraint would fail bare
    `runs`, `list`, `show`, `resume` and `summary` before the action branch runs. An
    invalid or absent selector is §14's usage error (exit 2) with a message naming the
    vocabulary, never a traceback.
    """
    if by is None:
        typer.echo(
            f"`runs stats` requires --by {' | '.join(RUNS_STATS_GROUPINGS)}", err=True
        )
        raise typer.Exit(EXIT_USAGE)
    if by not in RUNS_STATS_GROUPINGS:
        typer.echo(
            f"invalid --by: {by} (expected {' | '.join(RUNS_STATS_GROUPINGS)})",
            err=True,
        )
        raise typer.Exit(EXIT_USAGE)
    if metric not in RUNS_STATS_METRICS:
        typer.echo(
            f"invalid --metric: {metric} (expected {' | '.join(RUNS_STATS_METRICS)})",
            err=True,
        )
        raise typer.Exit(EXIT_USAGE)
    return by


def _view_connection(base: Path) -> sqlite3.Connection:
    """The read connection `summary`/`stats` render from, after the lazy sync (§9).

    The sync runs iff the index is missing or stale — :func:`aidw.observability.is_stale`
    is §4.1's mtime rule as one pure read — over the **whole-root base**
    (``WorkspacePaths.state_root.parent``), never the slugged root (Z92(b), Z107(d)).

    Both failure notes are stderr and change neither stdout nor ``--json``:

    * a peer holding the sync lock past the bounded wait means *read*, not fail: the DB is
      opened read-only and the numbers may lag that peer's sync (§9, Z107(e));
    * a sync that skipped damaged runs names the count, so an aggregate excluding them is
      never silent (§9, Z107(f)).

    The connection is read-only in every case: :func:`aidw.observability.open_db` is the
    write path — it replaces a corrupt file whole — and must not run under a peer's sync
    lock, nor on a plain read (§7.1, Z105(a)). A DB that cannot be opened at all is the one
    condition §9 exits 1 for.

    The lazy sync runs under :func:`aidw.observability.read_guard` for that same §9 rule.
    A cache whose tables, version *and* columns are the declared ones is what the open
    validates (Z111 added the column set), so this guard is the residue: whatever a
    ``sync`` or a caller's own SQL raises that the open could not foresee — a truncation
    ``PRAGMA quick_check`` still calls ``ok``, an error only the query hits. §9 allows
    exactly one form there — the DB cannot be read, so exit 1 with a message naming the
    file — and never a traceback (Z108(b)); the guard turns that residue into the same
    :class:`IndexUnavailable` the read-only open raises, and a ``ProgrammingError`` (a code
    defect) keeps its traceback.
    """
    lagging = False
    try:
        with observability.read_guard(base):
            if observability.is_stale(base):
                # The module constant is read at call time so a test can bound the wait; the
                # production value is the one §4/Z93(d) fixes.
                result = observability.sync(
                    base, lock_timeout=observability.SYNC_LOCK_TIMEOUT_SECONDS
                )
                if result.unreadable:
                    # The wording lives in `aidw/report.py` so the dashboard's in-app status
                    # area cannot word the same §9 condition differently (Z112(f)).
                    typer.echo(
                        report.index_unreadable_note(result.unreadable), err=True
                    )
    except observability.SyncLockTimeout:
        # A peer is mid-sync: the designed reader path is to read the WAL snapshot, not to
        # rebuild behind a lock this process does not hold (§9, Z107(e)). The note is
        # printed only once the read actually succeeds, so it never promises numbers that
        # do not exist.
        lagging = True
    except observability.IndexUnavailable as error:
        _exit_unreadable(error)
    try:
        conn = observability.open_db_readonly(base)
    except observability.IndexUnavailable as error:
        _exit_unreadable(error)
    if lagging:
        typer.echo(report.INDEX_LAGGING_NOTE, err=True)
    return conn


def _refresh_index(base: Path) -> None:
    """Best-effort lazy sync before `list`/`show` read ``state.json`` (Z109(6), §9).

    Z107(d) extends §4.1's lazy sync to the two ``state.json`` readers so the index stays
    fresh for the views that need it, but it must never make them *depend* on it: their
    source is the tree (:func:`aidw.state.list_runs`/`find_run`), so a peer holding the sync
    lock is simply skipped and an unusable cache heals through :func:`aidw.observability.open_db`'s
    whole-file replacement instead of failing the command. AC-5 is the point — deleting the
    DB reproduces identical output — and the delete-safe-cache property is what makes a
    swallowed index failure acceptable here and a refusal (§9's exit 1) wrong.

    Neither note :func:`_view_connection` prints applies: "showing the last synced numbers"
    would be false for a command that shows none, and "left out of the index" is not why a
    damaged run is missing from a ``list_runs`` walk. So a best-effort sync stays silent.

    :func:`aidw.observability.read_guard` is what makes "best-effort" true for a *damaged*
    index as well: a cache whose tables are present and versioned but broken one level down
    (a dropped column, a missing table) is one ``_sync`` insert away from a raw
    ``sqlite3.Error``, and a raw error here would be a traceback out of the two commands that
    never needed the index (AC-5). The guard turns it into the :class:`IndexUnavailable`
    swallowed below — the same refusal the index-backed views exit 1 for — while keeping
    ``sqlite3`` out of this module's imports (Z108(b)) and letting
    ``sqlite3.ProgrammingError``, a code defect, keep its traceback.
    """
    try:
        if observability.is_stale(base):
            with observability.read_guard(base):
                observability.sync(
                    base, lock_timeout=observability.SYNC_LOCK_TIMEOUT_SECONDS
                )
    except (observability.IndexUnavailable, observability.SyncLockTimeout, OSError):
        return


@_command()
def runs(
    action: str = typer.Argument("list", help=" | ".join(RUNS_ACTIONS)),
    run_id: Optional[str] = typer.Argument(None, help="Run id for `show`/`resume`."),
    by: Optional[str] = typer.Option(
        None,
        "--by",
        help=f"`stats` grouping: {' | '.join(RUNS_STATS_GROUPINGS)} (required).",
    ),
    metric: str = typer.Option(
        report.STATS_METRIC_ALL,
        "--metric",
        help=f"`stats` columns: {' | '.join(RUNS_STATS_METRICS)}.",
    ),
    since: Optional[str] = typer.Option(
        None,
        "--since",
        help="`stats`/`failures`: inclusive UTC start date (YYYY-MM-DD).",
    ),
    until: Optional[str] = typer.Option(
        None,
        "--until",
        help="`stats`/`failures`: inclusive UTC end date (YYYY-MM-DD).",
    ),
    reason: Optional[str] = typer.Option(
        None,
        "--reason",
        help=f"`failures`: one taxonomy reason ({' | '.join(RUNS_FAILURE_REASONS)}).",
    ),
    full: bool = typer.Option(
        False,
        "--full",
        help="`sync`: rescan every run, not only the ones changed since the last sync.",
    ),
    repo_slug: Optional[str] = typer.Option(
        None, "--repo", help="`stats`: select one repo slug (not a path)."
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="`stats`/`failures`/`list`/`show`: emit one JSON object instead of text.",
    ),
) -> None:
    """List, inspect, resume, or aggregate workflow runs.

    A run id is ``<utc-stamp>-<label>-<workflow>`` (docs/specs/01-overview.md §2, docs/specs/06-configuration.md §14): the UTC stamp comes
    first so a directory listing sorts chronologically, the label is the task id (for
    example ``03-E4.1``) or ``pr-<n>``, and the workflow trails it so sibling runs of one
    task — ``...-03-E4.1-prompt`` and ``...-03-E4.1-implement`` — are distinguishable
    without opening each ``state.json``.

    ``summary`` renders today's picture, ``stats`` the by-model/by-day/by-workflow
    aggregations and ``failures`` the reason-carrying runs with their failing stage or gate
    — all three from the derived index, synced lazily first when it is missing or stale
    (§4.1, §6.2, Z107(d), Z109(1)) — and ``sync`` rebuilds that index and reports what it
    did (Z109(5)). ``list``/``show`` keep reading ``state.json`` and render it as text or as
    one ``--json`` object (Z109(7)/(8)); their lazy sync is best-effort, so a damaged or
    locked cache cannot break them (AC-5, Z109(6)). The shared options are declared here (the
    `gate` precedent) and checked per action in the body, so bare ``runs`` and the other
    actions parse unchanged (Z107(a), Z108(e)).
    """
    repo, _aidt, workspace = _roots()
    runs_root = workspace.state_root / "runs"
    base = workspace.state_root.parent

    # Z107(b): `--repo` on this command is `stats`'s slug filter (a redeclaration of the
    # global spelling, like `exec`'s `--retry-transient`). Every other action still leaves
    # the token an exit-2 usage error naming the global placement — and because the
    # pre-dispatch guard exempts a command's declared options, this command is where that
    # diagnosis now has to be made.
    if repo_slug is not None and action != "stats":
        _runs_refuse_repo(action, run_id)

    if action in RUNS_STATE_ACTIONS:
        _refresh_index(base)

    if action == "list":
        states = state_mod.list_runs(runs_root)
        if json_output:
            # Z109(7): one keyed object in `list_runs` order; an empty root is still the
            # object, never the text line.
            typer.echo(
                json.dumps(
                    {"runs": [_run_row(item, workspace.state_root) for item in states]}
                )
            )
            return
        if not states:
            typer.echo("no runs")
            return
        for item in states:
            branch = item.git.get("branch") or "-"
            # §3.3: the taxonomy in place of the bare `status` word — one formatter, so
            # `list`, `show` and the workflows' final line cannot drift (Z88(a)).
            outcome = outcome_line(_run_outcome(item, workspace.state_root))
            typer.echo(f"{item.run_id}  {item.workflow}  {outcome}  {branch}")
        return

    if action == "show":
        if not run_id:
            typer.echo("`runs show` requires a run id", err=True)
            raise typer.Exit(EXIT_USAGE)
        loaded = state_mod.find_run(runs_root, run_id)
        if loaded is None:
            typer.echo(f"unknown run: {run_id}", err=True)
            raise typer.Exit(EXIT_USAGE)
        run_directory = state_mod.run_dir(runs_root, loaded.run_id)
        # One renderer for both forms, owned by `aidw/report.py` (Z112(e)): the Pi-log
        # recovery runs inside it, once for the text and once for `--json`, so the two
        # cannot disagree on a record written before `tool_seconds` existed (Z109(8),
        # AC-5, AC-10). The dashboard's detail panel calls the same two functions.
        if json_output:
            typer.echo(
                json.dumps(
                    report.show_dict(
                        loaded,
                        run_directory=run_directory,
                        state_root=workspace.state_root,
                    )
                )
            )
            return
        for line in report.show_lines(
            loaded, run_directory=run_directory, state_root=workspace.state_root
        ):
            typer.echo(line)
        return

    if action == "resume":
        typer.echo(
            "`runs resume` is wired per-workflow; use the workflow's own --resume flag "
            "(`aidw prompt --resume`, `aidw implement --resume`; `aidw fix` has no "
            "resume in v1).",
            err=True,
        )
        raise typer.Exit(EXIT_USAGE)

    if action == "sync":
        if json_output:
            # Z109(5): §6.2's synopsis gives `sync` no `--json`, and the counts line is the
            # whole report. Refusing beats silently ignoring a flag a script may rely on
            # (the `summary` precedent, Z107(h)).
            typer.echo(
                "`runs sync` is text-only; it reports its counts on one line", err=True
            )
            raise typer.Exit(EXIT_USAGE)
        _print_sync(base, full=full)
        return

    if action in RUNS_VIEW_ACTIONS:
        if action == "summary":
            # Z107(h): `summary` is text-only; `--json` is `stats`'s, and (OB3.2)
            # `failures`/`list`/`show`'s. Refusing beats silently ignoring a flag a script
            # might be relying on.
            if json_output:
                typer.echo(
                    "`runs summary` is text-only; use `runs stats --json` for a JSON "
                    "view",
                    err=True,
                )
                raise typer.Exit(EXIT_USAGE)
            _print_summary(base)
            return

        if action == "failures":
            _print_failures(
                base,
                reason=_runs_reason_selection(reason),
                since=since,
                until=until,
                json_output=json_output,
            )
            return

        grouping = _runs_stats_selection(by, metric)
        _print_stats(
            base,
            by=grouping,
            metric=metric,
            since=since,
            until=until,
            repo=repo_slug,
            json_output=json_output,
        )
        return

    typer.echo(
        f"unknown action: {action} (expected {' | '.join(RUNS_ACTIONS)})", err=True
    )
    raise typer.Exit(EXIT_USAGE)


def _exit_unreadable(error: observability.IndexUnavailable) -> None:
    """§9's exit-1 refusal for an index that cannot be read (Z107(e), Z108(b)).

    One site for both views, the ``corrected_placement_message`` precedent (Z108(f)): the
    probe's refusals and :func:`aidw.observability.read_guard`'s render-time ones reach the
    operator as the same message and the same exit code, and the two views cannot drift.
    """
    typer.echo(str(error), err=True)
    raise typer.Exit(EXIT_STAGE_FAILURE)


def _print_summary(base: Path) -> None:
    """`aidw runs summary`: today's picture, or the literal ``no runs`` (§6.2, AC-1).

    "Empty root" is Z107(g)'s *zero indexed runs* — :func:`aidw.observability.run_count` —
    not an empty :class:`SummaryView`: a root whose runs are all older than seven days has
    an empty today-picture and must print it, not ``no runs``. The literal line is
    `runs list`'s own string and the exit stays 0.
    """
    conn = _view_connection(base)
    try:
        with observability.read_guard(base):
            if observability.run_count(conn) == 0:
                typer.echo("no runs")
                return
            for line in report.summary_lines(observability.summary(conn)):
                typer.echo(line)
    except observability.IndexUnavailable as error:
        _exit_unreadable(error)
    finally:
        conn.close()


def _print_stats(
    base: Path,
    *,
    by: str,
    metric: str,
    since: Optional[str],
    until: Optional[str],
    repo: Optional[str],
    json_output: bool,
) -> None:
    """`aidw runs stats`: the selected text table, or the **full** view as JSON (§7.1).

    ``--json`` is :meth:`StatsView.to_dict` whole — all three groupings, every metric —
    whatever ``--by``/``--metric`` select, so two invocations differing only in those flags
    emit identical bytes (Z107(c), AC-2). ``--by``/``--metric`` therefore choose the text
    rendering only, and the JSON has one shape a script can parse.

    ``since``/``until`` are normalized inside :func:`aidw.observability.stats`, whose
    ``ValueError`` for a malformed date is §14's usage error: caught here so a bad bound is
    exit 2, never a traceback.
    """
    conn = _view_connection(base)
    try:
        with observability.read_guard(base):
            try:
                view = observability.stats(conn, since=since, until=until, repo=repo)
            except ValueError as error:
                typer.echo(str(error), err=True)
                raise typer.Exit(EXIT_USAGE)
            if json_output:
                typer.echo(json.dumps(view.to_dict()))
                return
            if observability.run_count(conn) == 0:
                # Z107(g)'s one empty-root vocabulary: the text form says `no runs` exactly
                # as `runs list` and `runs summary` do. `--json` above keeps its shape.
                typer.echo("no runs")
                return
            for line in report.stats_lines(view, by=by, metric=metric):
                typer.echo(line)
    except observability.IndexUnavailable as error:
        _exit_unreadable(error)
    finally:
        conn.close()


def _print_failures(
    base: Path,
    *,
    reason: Optional[str],
    since: Optional[str],
    until: Optional[str],
    json_output: bool,
) -> None:
    """`aidw runs failures`: the reason groups as text, or the **filtered** view as JSON.

    The query is :func:`aidw.observability.failures` itself — §7.1's single query path — so
    the reason-carrying predicate (`failed`/`blocked`/`aborted`/`interrupted`, never
    ``running``) and the inclusive UTC day bounds are the shipped ones and this command
    never re-queries the tables (Z109(1), AC-3).

    ``--json`` emits the **filtered** view's :meth:`FailuresView.to_dict` whole (Z109(3)):
    ``--reason``/``--since``/``--until`` select *rows* here, not the rendering, so unlike
    ``stats``'s presentation selectors they are applied to the JSON too, and an empty result
    is still the dict (``{"groups": []}``), never prose.

    The text form's two empty cases are distinguishable (§6.2, Z109(2)): zero indexed runs is
    Z107(g)'s literal ``no runs``, printed here from :func:`aidw.observability.run_count`
    (never from an empty group list), while a root whose runs carry no matching failure
    renders :func:`aidw.report.failures_lines`'s ``no failures``.
    """
    conn = _view_connection(base)
    try:
        with observability.read_guard(base):
            try:
                view = observability.failures(
                    conn, reason=reason, since=since, until=until
                )
            except ValueError as error:
                # A malformed `--since`/`--until` is the query's own refusal — §14's usage
                # error, never a traceback (Z108(e)).
                typer.echo(str(error), err=True)
                raise typer.Exit(EXIT_USAGE)
            if json_output:
                typer.echo(json.dumps(view.to_dict()))
                return
            if observability.run_count(conn) == 0:
                typer.echo("no runs")
                return
            for line in report.failures_lines(view):
                typer.echo(line)
    except observability.IndexUnavailable as error:
        _exit_unreadable(error)
    finally:
        conn.close()


def _print_sync(base: Path, *, full: bool) -> None:
    """`aidw runs sync`: rebuild the index and report what it did (§6.2, AC-9, Z109(5)).

    One stdout line carries :class:`SyncResult`'s five counts — the reason OB2.1 returned the
    result instead of printing it (Z93(c)) — and the exit stays **0** even when a run was
    unreadable: §9's note names that count on stderr, because one damaged directory must not
    turn every explicit sync into a failure.

    ``SyncLockTimeout`` is the one **exit 1**, and its message names the peer-held lock. A
    view falls back to the numbers it already has (§9, Z107(e)); an explicit sync may not,
    because publishing the rebuild is its whole job — a stale read here would report work
    that was never done (Z109(5)).

    The explicit sync runs under the same :func:`aidw.observability.read_guard` the lazy
    syncs use (Z108(b)): ``open_db``'s whole-file replacement cannot heal a cache whose
    tables and version are current but which lost a column — the guard turns that residue
    into the §9 exit-1 refusal naming the file, never a traceback. :class:`SyncLockTimeout`
    is a ``RuntimeError``, not a :class:`sqlite3.Error`, so the guard leaves it for the
    handler below.
    """
    try:
        with observability.read_guard(base):
            result = observability.sync(
                base, full=full, lock_timeout=observability.SYNC_LOCK_TIMEOUT_SECONDS
            )
    except observability.SyncLockTimeout as error:
        typer.echo(f"`runs sync` could not take the index lock: {error}", err=True)
        raise typer.Exit(EXIT_STAGE_FAILURE)
    except observability.IndexUnavailable as error:
        _exit_unreadable(error)
    if result.unreadable:
        typer.echo(report.index_unreadable_note(result.unreadable), err=True)
    typer.echo(
        f"synced={result.synced} skipped={result.skipped} "
        f"unreadable={result.unreadable} removed_runs={result.removed_runs} "
        f"removed_repos={result.removed_repos}"
    )

def _unknown_dashboard_action(action: str) -> str:
    """The exit-2 refusal for an action this build does not implement (§6.3, Z112(g)).

    With :data:`DASHBOARD_ACTIONS` empty the message names **no** expected token and states
    the one valid form — the bare command — because naming a token this build does not
    implement (OB5.1's `serve`, say) would be a lie an operator could act on. When OB5.1
    adds `serve`, the first branch takes over and the set is named as written.
    """
    if DASHBOARD_ACTIONS:
        return f"unknown action: {action} (expected {' | '.join(DASHBOARD_ACTIONS)})"
    return (
        f"unknown action: {action} "
        "(expected no action — the bare `aidw dashboard` is the only valid form)"
    )


def _dashboard_module() -> Any:
    """Import the TUI module, lazily (§6.1, §9, Z112(c)/(d)).

    ``aidw/dashboard.py`` imports ``textual`` at module scope — it *is* the TUI — so this is
    the one import site the missing-extra refusal guards, and the reason the core CLI never
    needs the extra. A named function on purpose: the missing-extra test monkeypatches this
    guard instead of uninstalling an extra the dev group carries (§12, Z112(c)).
    """
    from aidw import dashboard

    return dashboard


def _is_missing_textual(error: ImportError) -> bool:
    """Whether ``error`` is the absent ``tui`` extra, not a defect in this codebase.

    Only the absent optional dependency is translated into §9's exit-1 refusal — the
    ``ModuleNotFoundError`` whose missing name is ``textual`` itself — and any other import
    failure keeps its traceback (Z94's fail-loud rule): an ``ImportError`` raised *from*
    a present ``textual`` (a bad name of ours in ``aidw/dashboard.py``, a missing symbol in a
    present package) is a bug in code, not an environment to install around, so the message
    text is never consulted — the old ``"textual" in str(error)`` fallback would eat those
    tracebacks behind the exit-1 refusal (PR #305 #309).
    """
    name = getattr(error, "name", None) or ""
    return isinstance(error, ModuleNotFoundError) and name.split(".")[0] == "textual"


@_command()
def dashboard(
    action: Optional[str] = typer.Argument(
        None, help="No action: opens the interactive TUI (`tui` extra required)."
    ),
) -> None:
    """Open the interactive run dashboard (docs/specs/run-observability.md §6.3).

    The flat command of §6.3/§17 Z112(g): the optional action positional defaults to the
    TUI, so bare ``aidw dashboard`` is the whole surface this task ships and an unknown
    action — `serve` included, until OB5.1 adds it — is the exit-2 usage error naming the
    (empty) expected set.

    ``textual`` is imported only here (§9's missing-extra bullet): the core CLI, every other
    command and ``doctor``/``prompts check``/``agents validate`` stay dependency-free, and a
    missing ``tui`` extra is one stderr line naming it and its install command at exit 1
    (:data:`MISSING_TUI_MESSAGE`), never the exit 2 reserved for argv misuse. The index is
    read once before the screen is drawn, so an unusable cache is §9's exit 1 with a message
    rather than a traceback behind an alternate screen.
    """
    if action is not None and action not in DASHBOARD_ACTIONS:
        typer.echo(_unknown_dashboard_action(action), err=True)
        raise typer.Exit(EXIT_USAGE)

    _repo, _aidt, workspace = _roots()
    try:
        module = _dashboard_module()
    except ImportError as error:
        if not _is_missing_textual(error):
            raise
        typer.echo(MISSING_TUI_MESSAGE, err=True)
        raise typer.Exit(EXIT_STAGE_FAILURE)

    # The whole-root base: `observability.db` and the `<repo-slug>/` children live here,
    # while `workspace.state_root` is the *current* repo's slugged root (Z92(b)). The table
    # spans every repo, so the app is handed the base, not the slugged root.
    base = workspace.state_root.parent
    try:
        data = module.fetch_views(base)
    except observability.IndexUnavailable as error:
        _exit_unreadable(error)
    module.DashboardApp(base, data=data).run()


@_command(
    context_settings={"ignore_unknown_options": True, "allow_extra_args": True}
)
def gate(
    ctx: typer.Context,
    action: str = typer.Argument("list", help="run | list"),
    key: Optional[str] = typer.Argument(
        None, help="Gate key for `run` — a short name such as suite, lint, build."
    ),
    run_id: Optional[str] = typer.Option(
        None,
        "--run",
        help=f"Run id to record into (default: ${RUN_ID_ENV_VAR}, which a stage sets).",
    ),
    stage: Optional[str] = typer.Option(
        None,
        "--stage",
        help=f"Stage to cite as the origin (default: ${STAGE_ENV_VAR}, else cli).",
    ),
    base: str = typer.Option(
        verification.BASE_DEFAULT,
        "--base",
        help="Base branch the tree identity is measured against.",
    ),
    force: bool = typer.Option(
        False, "--force", help="Run even when this tree already passed this gate."
    ),
    ignore: list[str] = typer.Option(
        [],
        "--ignore",
        help=(
            "Repo-relative prefix this gate's command cannot read (repeatable). A gate "
            "never re-runs for a change confined to an ignored path, so cite it only for "
            "paths the command genuinely does not read — documents other stages write, "
            "never source, tests, config or lockfiles."
        ),
    ),
    tail: int = typer.Option(
        verification.DEFAULT_TAIL, "--tail", help="Lines of output to show."
    ),
    timeout: Optional[float] = typer.Option(
        None, "--timeout", help="Seconds before the gate command is killed."
    ),
    json_output: bool = typer.Option(
        False, "--json", help="Emit one JSON object instead of text."
    ),
) -> None:
    """Run a whole-repo verification gate, or list the ones this run recorded (E4.8).

    A gate is run **once per tree**: the second and later stages of a run to ask for the
    same gate against unchanged content cite the recorded outcome instead of paying for
    it again, and the citation names its origin. Content is what counts, so committing
    the verified change set does not invalidate its own verification.

    The command is the **repo's own** and is passed after ``--`` (click stops parsing
    options there, so a gate's own flags come through untouched):

    \b
        aidw gate run suite -- uv run --frozen pytest
        aidw gate run suite -- pnpm -r test

    Use ``--ignore <prefix>`` (repeatable) for paths this gate's command cannot read, and
    pass the same values from every stage that runs it. Without it the gate is tied to the
    whole tree, and in the implement chain it will re-run: ``record`` writes its results
    document after running the gate, so the tree ``pr`` delivers never matches the tree
    ``test`` gated. With the documents declared, the suite is bought once per run.

    Nothing is skipped that cannot be proven: without a resolvable base branch, without
    a run to cite from, with a differently declared scope, or with a previously *failed*
    outcome for this tree, the command runs. Use ``--force`` to run regardless.

    A recorded outcome is written to the run's ``state.json`` under that run's
    ``state.json.lock`` (docs/specs/05-run-state.md §9.2), so it survives the workflow's next save and is
    still there for a later stage — or a later process — to cite (H0.1).
    """
    repo, _aidt, workspace = _roots()
    runs_root = workspace.state_root / "runs"
    # The run's own artifacts must never count as part of the gated content: with
    # AIDW_STATE_DIR inside the repo (and not gitignored) every stage writes logs, so
    # nothing would ever be reusable.
    exclude = (workspace.state_root,)

    if action == "list":
        target = _gate_run(runs_root, run_id, repo.root)
        if target is None:
            typer.echo(
                f"no run to list gates for (pass --run, set {RUN_ID_ENV_VAR}, or run a "
                "workflow first)",
                err=True,
            )
            raise typer.Exit(EXIT_USAGE)
        if json_output:
            typer.echo(
                json.dumps(
                    {
                        "run": target.run_id,
                        "gates": [dataclasses.asdict(o) for o in target.gate_outcomes],
                    }
                )
            )
            return
        if not target.gate_outcomes:
            typer.echo(f"no gate outcomes recorded for {target.run_id}")
            return
        typer.echo(f"run: {target.run_id} ({target.git.get('branch') or '-'})")
        for outcome in target.gate_outcomes:
            for line in verification.describe(outcome):
                typer.echo(line)
        return

    if action != "run":
        typer.echo(f"unknown action: {action} (expected run | list)", err=True)
        raise typer.Exit(EXIT_USAGE)

    command = list(ctx.args)
    if not key or not command:
        typer.echo(
            "usage: aidw gate run <key> -- <command> [args...] "
            '(for example: aidw gate run suite -- uv run --frozen pytest)',
            err=True,
        )
        raise typer.Exit(EXIT_USAGE)

    try:
        verification.normalise_ignore(ignore)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(EXIT_USAGE)

    recorded = _gate_run(runs_root, run_id, repo.root)

    result = verification.run_gate(
        key,
        command,
        repo_root=repo.root,
        run=recorded,
        stage=stage or os.environ.get(STAGE_ENV_VAR) or "cli",
        base=base,
        exclude=exclude,
        ignore=ignore,
        force=force,
        tail=tail,
        timeout=timeout,
    )
    if recorded is not None and not result.reused and result.outcome is not None:
        # Append-only, under the state lock (H0.1 Req 3(ii)): a full-state save of the
        # ``recorded`` copy loaded before the gate ran would drop any stage record the
        # workflow wrote while this process was executing the command.
        state_mod.append_gate_outcomes(
            state_mod.run_dir(runs_root, recorded.run_id), [result.outcome]
        )

    if json_output:
        typer.echo(json.dumps(result.to_dict()))
        raise typer.Exit(result.exit_code)

    # The real output first, the one-line outcome last: the summary is the takeaway, and
    # a failed gate is legible without re-reading the tail.
    if not result.reused:
        for line in result.tail_lines(tail):
            typer.echo(line)
    typer.echo(result.citation)
    if result.note:
        typer.echo(f"note: {result.note}", err=True)
    raise typer.Exit(result.exit_code)


def _gate_run(
    runs_root: Path, run_id: Optional[str], repo_root: Path
) -> state_mod.RunState | None:
    """Resolve the run a gate records into: ``--run`` > ``$AIDW_RUN_ID`` > this branch.

    The environment variable is how a stage's agent finds its own run; the branch
    fallback is for a human at a terminal, who has no run id to hand and means the one
    they are working in. An explicitly named run that does not exist is an error rather
    than a silent fall-through to the branch, so a typo cannot quietly record an outcome
    against the wrong run.
    """
    value = run_id or (os.environ.get(RUN_ID_ENV_VAR) or "").strip()
    if value:
        found = state_mod.find_run(runs_root, value)
        if found is None:
            typer.echo(f"unknown run: {value}", err=True)
            raise typer.Exit(EXIT_USAGE)
        return found
    branch = git.current_branch(repo_root)
    return state_mod.latest_for_branch(runs_root, branch) if branch else None


def _prompt_group_summary(label: str, issues: list[Issue]) -> str:
    """One group's counts, in the ``agents validate`` summary shape."""
    errors = [issue for issue in issues if issue.level == ERROR]
    warnings = [issue for issue in issues if issue.level == WARNING]
    return f"{label}: {len(errors)} error(s), {len(warnings)} warning(s)"


@_command()
def prompts(
    action: str = typer.Argument("list", help="list | check"),
) -> None:
    """List or check the toolkit's defaults and the target's resolved prompts.

    EXTRACTION.md §3.6 splits the inventory in two, and this command reports both:

    - **toolkit defaults** — ``<toolkit>/prompts/``, the prompts and bundled scripts AIDT
      owns (docs/specs/03-gates-and-prompts.md §7.2).
    - **resolved repo prompts** — what the target repo actually runs: a same-named file
      in ``<target>/aidw/prompts/`` shadows the default, otherwise the default is used.
      Each required prompt is printed with its provenance, and the target's override tree
      gets the ``.pi/prompts``/``AIDW_SCRIPTS_DIR`` sweeps the defaults half cannot see.

    The target comes from :func:`_roots`, so ``--repo``/``$AIDW_REPO`` apply here exactly
    as in every other target-aware command (no per-subcommand flag). Self-hosted — run
    from the toolkit repo, which has no ``aidw/prompts/`` — every required prompt simply
    resolves to a toolkit default.

    Issues go to stdout (the ``agents validate``/``prompts check`` convention) and each
    group is summarised under its own heading. Either group's ERROR fails the command:
    the groups are checked independently, so neither can mask the other.
    """
    if action not in ("list", "check"):
        # Validated before target resolution, so a doubly-bad invocation reports the
        # usage error rather than a repo refusal.
        typer.echo(f"unknown action: {action} (expected list | check)", err=True)
        raise typer.Exit(EXIT_USAGE)

    target, aidt, _workspace = _roots()
    # 07-C2.1: the override tree follows the same resolved aidw directory the stage
    # runner reads its prompts from, so an ``aidw.config.yaml`` pointer relocates the
    # report and the run together — never one without the other.
    resolved_aidw_dir = resolve_aidw_dir(target.root)
    if resolved_aidw_dir.problems:
        # 07-C2.1 req 3 (Z35): a malformed pointer resolves no override tree. Refuse with
        # the pointer's own message instead of silently reporting — or checking — the
        # legacy `<target>/aidw/prompts/`, which would name a directory this repo does not
        # use. Same fail-closed shape `tasks`/`config show` give a bad pointer.
        typer.echo(format_issues(list(pointer_issues(resolved_aidw_dir))), err=True)
        raise typer.Exit(EXIT_STAGE_FAILURE)
    aidw_dir = resolved_aidw_dir.path
    toolkit_prompts = inventory.prompts_dir(aidt.root)
    target_prompts = inventory.resolved_prompts_dir(target.root, aidw_dir=aidw_dir)
    target_prompts_label = inventory.prompts_label(target.root, target_prompts)

    if action == "list":
        files = inventory.list_files(aidt.root)
        if not files:
            typer.echo("no prompts found", err=True)
            raise typer.Exit(EXIT_USAGE)
        resolved = inventory.check_resolved(aidt.root, target.root, aidw_dir=aidw_dir)

        typer.echo(f"toolkit defaults ({toolkit_prompts}):")
        for rel in files:
            typer.echo(f"  {rel}")
        typer.echo(f"toolkit defaults: {len(files)} file(s)")
        typer.echo("")

        typer.echo(f"resolved repo prompts (target: {target.root}):")
        for prompt in resolved.prompts:
            typer.echo(f"  {prompt.name} -> {prompt.display} ({prompt.label})")
        typer.echo("")

        # Whole override tree, not only the required names: repo-added prompt files live
        # here too, and listing them is how an operator sees what the repo brings.
        typer.echo(f"repo overrides ({target_prompts}):")
        shadowed = {
            prompt.name
            for prompt in resolved.prompts
            if prompt.origin == inventory.ORIGIN_TARGET
        }
        overrides = inventory.target_prompt_files(target.root, aidw_dir=aidw_dir)
        if not overrides:
            typer.echo("  none")
        for path in overrides:
            rel = path.relative_to(target_prompts).as_posix()
            # A shadow is the direct child `<target>/aidw/prompts/<name>` — the only
            # level `resolve_prompt` searches (§3.6) — so a same-basename file in a
            # nested directory never carries the marker (mirrors `check_resolved`'s
            # `path.parent == root` gate).
            marker = (
                " (shadows a required prompt)"
                if path.parent == target_prompts and path.name in shadowed
                else ""
            )
            typer.echo(f"  {target_prompts_label}/{rel}{marker}")
        return

    # check: the two halves run independently — a failure in either is reported under
    # its own heading, so a missing default never hides a target-side sentinel violation.
    default_issues = inventory.check_defaults(aidt.root)
    resolved = inventory.check_resolved(aidt.root, target.root, aidw_dir=aidw_dir)
    resolved_issues = list(resolved.issues)

    typer.echo(f"prompts check — toolkit defaults ({toolkit_prompts}):")
    if default_issues:
        typer.echo(format_issues(default_issues))
    typer.echo(_prompt_group_summary("toolkit defaults", default_issues))
    typer.echo("")

    typer.echo(
        "prompts check — resolved repo prompts "
        f"(target: {target.root}; toolkit defaults: {toolkit_prompts}):"
    )
    for prompt in resolved.prompts:
        typer.echo(f"  {prompt.name} -> {prompt.display} ({prompt.label})")
    if resolved_issues:
        typer.echo(format_issues(resolved_issues))
    typer.echo(_prompt_group_summary("resolved repo prompts", resolved_issues))

    errors = [
        issue for issue in (*default_issues, *resolved_issues) if issue.level == ERROR
    ]
    if errors:
        raise typer.Exit(EXIT_STAGE_FAILURE)


def _render_resolved(entry: ResolvedValue) -> str:
    """One human-mode value: scalars bare, containers as JSON, so a list stays readable."""
    value = entry.value
    if isinstance(value, (list, dict)):
        return json.dumps(value)
    return str(value)


@_command()
def config(
    action: str = typer.Argument("show", help="show"),
    json_output: bool = typer.Option(
        False, "--json", help="Emit one JSON object with per-value provenance."
    ),
) -> None:
    """Show the resolved roots and the resolved target config, with provenance.

    EXTRACTION.md §3.3: "the resolved config merged from defaults + target repo, **with
    the provenance of each value**" — the main debugging aid for D4/D14. The six root
    entries (E1.6) keep their shape; ``config_file`` now comes from the loader rather
    than ``is_file()``, and a ``config`` section dumps
    :func:`aidw.target_config.resolve_config` — one flat object keyed by §3.4 dotted
    path, each leaf ``{value, source}``, an unset leaf ``{"value": null}``.

    This command takes no per-value override flag (§3.3 lists none), so it displays
    ``default``/``config``/``unset``; ``override`` provenance is exercised through
    ``resolve_config``'s ``overrides`` argument and ``aidw prompt --max-revisions``.

    Fail-closed on a config the loader rejects (unparseable YAML, an unreadable file —
    including a directory in place of it — a non-mapping root, an unknown key, a wrong
    type): the issues go to stderr and the exit code is ``EXIT_STAGE_FAILURE``, with no
    resolved output. JSON stdout stays empty (E1.6's all-or-nothing rule) and human mode
    keeps the two no-repo root lines printed before resolution. A broken symlink is
    absent to the loader's ``exists()``, exactly as it was to ``is_file()``, so it still
    resolves ``none``/``defaults`` with exit 0.

    The action is validated before any printing or resolution so a doubly-bad invocation
    (unknown action plus a bad target) exits ``EXIT_USAGE`` with empty stdout; a bad
    target still refuses via :func:`_roots`'s ``RepoNotFoundError`` -> ``EXIT_REFUSED``.
    """
    if action != "show":
        typer.echo(f"unknown action: {action} (expected show)", err=True)
        raise typer.Exit(EXIT_USAGE)

    if not json_output:
        # Human-mode debug aid: these two resolve with no repo, so a wrong target
        # still shows them before the refusal below. JSON buffers all six values and
        # emits nothing until resolution succeeds, so a refusal leaves stdout empty.
        typer.echo(f"toolkit root: {ToolkitPaths.resolve().root} (package)")
        typer.echo(f"version: {__version__} (package)")

    # Do not catch _roots()'s RepoNotFoundError: a bad --repo/AIDW_REPO, a non-repo
    # cwd or a bare target must still refuse with EXIT_REFUSED naming the path.
    target, _toolkit, workspace = _roots()
    _explicit, target_source = _resolve_target_selection()
    state_source = _state_root_source(workspace)

    # Loaded, not merely detected: per-value provenance is impossible without parsing
    # the file, and a broken config must surface here instead of displaying as "none".
    discovered = resolve_config_path(target.root)
    if discovered.issues:
        # 07-C2.1: a bad ``aidw.config.yaml`` pointer is refused exactly like a broken
        # config — stderr, exit 1, no resolved output — never a silent fallback.
        typer.echo(format_issues(list(discovered.issues)), err=True)
        raise typer.Exit(EXIT_STAGE_FAILURE)
    config_path = discovered.path
    # Fail closed (E3.2 Requirement 6): a broken or partial config is never silently
    # resolved to defaults. Nothing below this point runs, so no resolved output is
    # emitted — for ``--json`` that means empty stdout, as on the wrong-target refusal.
    #
    # 07-C2.1: through `load_and_resolve`, not `resolve_config(declared)` — the pointer's
    # `<aidw_dir>/agent-configs` default exists only as the `source == "default"` leaf
    # that helper installs, so resolving directly would display
    # `paths.agent_configs_dir: unset` in a pointer repo and disagree with the workflows.
    resolved, config_issues = load_and_resolve(target.root, toolkit_version=None)
    if resolved is None:
        typer.echo(format_issues(list(config_issues)), err=True)
        raise typer.Exit(EXIT_STAGE_FAILURE)

    config_value: Optional[str]
    if discovered.provenance == PROVENANCE_ABSENT:
        config_value = None
        config_source = "defaults"
    else:
        config_value = str(config_path.resolve())
        config_source = "target repo"

    if json_output:
        payload = {
            "toolkit_root": {
                "value": str(ToolkitPaths.resolve().root),
                "source": "package",
            },
            "version": {"value": __version__, "source": "package"},
            "target_root": {"value": str(target.root), "source": target_source},
            "workspace_root": {
                "value": str(workspace.workspace_root),
                "source": "workspace",
            },
            "state_root": {"value": str(workspace.state_root), "source": state_source},
            "config_file": {"value": config_value, "source": config_source},
            "config": resolved.to_dict(),
        }
        typer.echo(json.dumps(payload))
        return

    typer.echo(f"target root: {target.root} ({target_source})")
    typer.echo(f"workspace root: {workspace.workspace_root} (workspace)")
    typer.echo(f"state root: {workspace.state_root} ({state_source})")
    typer.echo(f"config file: {config_value or 'none'} ({config_source})")
    # One line per resolved leaf, in the same order as the JSON section, so the two modes
    # report the same set of values. An unset leaf prints ``unset`` and no source, since
    # no source describes it (that is what E3.4's defaults turn into ``default``).
    for path, entry in resolved.items():
        if entry.is_set:
            typer.echo(f"{path}: {_render_resolved(entry)} ({entry.source})")
        else:
            typer.echo(f"{path}: unset")


def main() -> None:
    """Console-script entry point."""
    app()


if __name__ == "__main__":
    main()
