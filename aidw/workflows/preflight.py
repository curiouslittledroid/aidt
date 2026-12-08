"""``aidw preflight`` — produce the planning preflight report on its own branch and PR.

```
preflight (shared ladder; then the roadmap readers and the cited-spec gap check; fetch and
           refuse when the base branch is behind origin)
  → create the preflight worktree for the derived branch (Python-owned branch setup)
  → P0 preflight       (agent preflight)  writes
                        <implementation_results_dir>/<phase>-<task>/preflight-report.md
  → commit (Python, one commit): the report, the roadmap phase file, and every spec file the
                                 report's ``## Coverage`` dispositions cite
  → push the branch and open the PR — never a gate, never a merge
```

Design: ``docs/specs/04-workflows.md`` §8.8 (the workflow), §8.1 (the ladder, the
report grammar and the branch-setup refusals this workflow reuses), ``docs/specs/06-configuration.md`` §13
(the widened **owned path set** of the one Python commit) and §17 Z81 (the settled scope:
its own branch ``<phase>-<task>-preflight``, ``P0`` re-owned as the only core stage, no gate,
no chain step, and ``--resume`` that re-validates instead of re-invoking Pi).

The preflight report is settled evidence a human produces and commits **behind a PR**
before the task runs; the review of that PR is the approval (owner-settled 2026-12-06), and
merging stays the delivery pipeline's job. So this workflow adds no gate, records no
approval and never merges: it ends at a committed, pushed branch with an open PR.

The body is the phase pipeline of ``docs/specs/08-decisions.md`` §17 Z23(a): :func:`run` sequences
module-level phases — preflight, base-branch, worktree, lock, open, stage, publish — and
the driver owns only the early-exit decision and the lock's ``finally``. Nothing is
re-implemented here: the four-rung config ladder is :mod:`aidw.workflows.ladder`'s, the
roadmap and citation readers and the report grammar are :mod:`aidw.workflows.citations`'s,
the base-branch fetch is that module's one :func:`~aidw.workflows.citations._verify_base_branch`,
and the branch derivation is ``implement``'s formatter — all one owner each (Z23(b)).
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from aidw import __version__, git, github, lock
from aidw.config import AgentConfig, load_all
from aidw.log import NullLogger, RunLogger
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.report import final_status_line, print_stage
from aidw.roadmap import RoadmapTask, find_task, load_tasks
from aidw.runner import StageSpec, plan_stages, run_stage
from aidw.state import (
    BLOCKED,
    FAILED,
    SUCCEEDED,
    PLANNED_RUN_DIR_TEXT,
    RunState,
    create_run,
    list_runs,
    planned_run,
    resume_line,
    run_dir,
    save,
)
from aidw.target_config import (
    ResolvedConfig,
    agent_configs_override,
    config_identity,
)
# ``worktree_clear_commands`` is ``prompt``'s one derivation of §8.1's two copy-pasteable
# recovery commands. A module import (never a symbol import — ``tests/test_specs.py`` bans
# the symbol form for every ``aidw`` module) keeps the one definition while this workflow
# prints the identical two lines, so the two branch-setup refusals cannot drift (Z23(b)).
from aidw.workflows import prompt as prompt_workflow
from aidw.workflows.citations import (
    PREFLIGHT_BLOCKED,
    PREFLIGHT_READY,
    _coverage_entry,
    _coverage_fragments,
    _cited_specs,
    _declared_preflight_verdict,
    _preflight_report_gaps,
    _refuse_spec_gaps,
    _report_decisions,
    _spec_feasibility_gaps,
    _task_citation_inputs,
    _verify_base_branch,
    preflight_report_rel,
)
from aidw.workflows.implement import derive_branch_name
from aidw.workflows.ladder import PreflightResult, run_preflight

#: The workflow name the shared registry, the state record and the chain refusal share.
WORKFLOW = "preflight"

#: ``P0`` — the report's producer, and this workflow's only core stage (docs/specs/04-workflows.md §8.8).
STAGE_ID = "P0"

#: The branch is the task branch suffixed, derived from ``repo.branch_pattern`` — never a
#: second configurable pattern (docs/specs/04-workflows.md §8.8). The suffix is what keeps the
#: planning edits off the task branch, so the amendments reach the base branch first.
BRANCH_SUFFIX = "-preflight"

#: Exit code for a preflight/safety refusal (docs/specs/06-configuration.md §14). Owned here as a
#: local literal (the ``chain.py``/``cli.py`` precedent) rather than imported back from a
#: sibling workflow.
EXIT_REFUSED = 4


# --------------------------------------------------------------------------- #
# The request and the phase results
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Request:
    """The invocation this run answers, threaded to every phase.

    Deliberately the *whole* flag surface (requirement 4): ``--dry-run``, ``--resume`` and
    ``--strict`` plus the roots. There is no ``--no-fetch`` (§8.8's fetch is unconditional),
    no ``--allow-incomplete-prereqs``, no gate, loop or PR flag — a missing feature is not
    an accidental omission here, it is the spec.
    """

    phase: str
    epic: str
    task: str
    repo: TargetRepo
    aidt: ToolkitPaths
    workspace: WorkspacePaths
    strict: bool
    dry_run: bool
    resume: bool
    stream: bool


@dataclass(frozen=True)
class _Stop:
    """An early-exit marker: the phase stopped the run, and ``run`` returns ``code``."""

    code: int


@dataclass(frozen=True)
class _Preflight:
    """What the shared ladder and the roadmap readers settled before any run exists."""

    ladder: PreflightResult
    config: ResolvedConfig
    roadmap_dir: str
    specs_dir: str | None
    entries: list[RoadmapTask]
    entry: RoadmapTask
    branch: str
    task_line: str
    done_block: str
    cited_labels: tuple[str, ...]
    spec_gaps: list[str]
    report_rel: str


@dataclass(frozen=True)
class _Located:
    """The preflight worktree, with the target and agents re-resolved against it."""

    target: TargetRepo
    agents: Mapping[str, AgentConfig]


@dataclass(frozen=True)
class _Locked:
    """The held run lock — released by ``run``'s ``finally`` on every exit path."""

    run_lock: lock.RunLock


@dataclass(frozen=True)
class _Opened:
    """The run record this invocation writes (or adopts), and where its stages go."""

    request: _Request
    preflight: _Preflight
    located: _Located
    state: RunState
    directory: Path
    logger: RunLogger | NullLogger
    #: The planned stages, built before the run record so a missing prompt home is exit 2
    #: with no run directory behind it (§8.8's exit-code bullet). ``None`` on ``--resume``,
    #: which re-validates and never runs a stage.
    plan: list[StageSpec] | None = None


# --------------------------------------------------------------------------- #
# Driver
# --------------------------------------------------------------------------- #


def run(
    *,
    phase: str,
    epic: str,
    task: str,
    repo: TargetRepo,
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
    strict: bool = False,
    dry_run: bool = False,
    resume: bool = False,
    stream: bool = False,
) -> int:
    """Produce and publish the planning preflight report — the §8.8 phase pipeline.

    The driver owns two things only: sequencing the phases and acting on an early-exit
    marker (Z23(a)); every refusal, plan and write lives in the phase that owns it, and the
    ``finally`` releases the worktree lock on every path.
    """
    request = _Request(
        phase=phase,
        epic=epic,
        task=task,
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        strict=strict,
        dry_run=dry_run,
        resume=resume,
        stream=stream,
    )
    preflight = _phase_preflight(request)
    if isinstance(preflight, _Stop):
        return preflight.code
    guarded = _phase_base(request, preflight)
    if isinstance(guarded, _Stop):
        return guarded.code
    located = _phase_worktree(request, preflight)
    if isinstance(located, _Stop):
        return located.code
    locked = _phase_lock(request, located)
    if isinstance(locked, _Stop):
        return locked.code
    # docs/specs/run-observability.md §3.3 (Z88(c)): the final status line prints from the
    # ``finally`` — one call site for every terminal exit this pipeline can take, from the
    # state the terminal ``save(...)`` wrote. A ``--dry-run`` creates no run (Z14).
    opened: _Opened | _Stop | None = None
    try:
        opened = _phase_open(request, preflight, located)
        if isinstance(opened, _Stop):
            return opened.code
        if request.dry_run:
            return _phase_dry_run(opened)
        if request.resume:
            return _phase_resume(opened)
        staged = _phase_stage(opened)
        if isinstance(staged, _Stop):
            return staged.code
        return _phase_publish(opened)
    finally:
        locked.run_lock.release()
        if isinstance(opened, _Opened) and not request.dry_run:
            print(final_status_line(opened.state))


# --------------------------------------------------------------------------- #
# Phases
# --------------------------------------------------------------------------- #


def _phase_preflight(request: _Request) -> _Preflight | _Stop:
    """Run the shared ladder, locate the roadmap entry and enumerate its citations.

    Everything here refuses before any branch, worktree or run record: the ladder's four
    rungs are exit 2 (config, declared stage list, agent configs, declared stages — the
    same order the five workflows use, Z23(b)), a missing roadmap task and a malformed
    ``repo.branch_pattern`` are usage errors (exit 2), and the cited-spec enumeration is
    handed to :func:`_phase_base`, which refuses a gap at exit 3.
    """
    ladder = run_preflight(
        WORKFLOW,
        toolkit_root=request.aidt.root,
        repo_root=request.repo.root,
        toolkit_version=__version__,
        strict=request.strict,
    )
    if ladder.refusal is not None:
        print(ladder.refusal[1], file=sys.stderr)
        return _Stop(ladder.refusal[0])
    config = ladder.resolved_config
    if config is None:  # pragma: no cover - the ladder never passes a missing config
        print("refusing: the target config did not resolve.", file=sys.stderr)
        return _Stop(2)

    # D15/D17: the roadmap location is target-repo configuration; G1.3's optional
    # ``paths.specs_dir`` is not a read-path, so its absence is not an error here.
    roadmap_dir = str(config["paths.roadmap_dir"].value)
    specs_entry = config.get("paths.specs_dir")
    specs_dir = (
        str(specs_entry.value)
        if specs_entry is not None and specs_entry.is_set and specs_entry.value is not None
        else None
    )
    entries = load_tasks(
        request.repo.root / roadmap_dir,
        str(config["paths.roadmap_glob"].value),
    )
    entry = find_task(entries, request.phase, request.epic, request.task)
    if entry is None:
        print(
            f"roadmap task not found: phase={request.phase} "
            f"epic={request.epic} task={request.task}",
            file=sys.stderr,
        )
        return _Stop(2)

    # EXTRACTION.md §3.4: the branch name comes from ``repo.branch_pattern`` through
    # ``implement``'s one formatter, then takes §8.8's suffix — never a second pattern.
    branch = derive_branch_name(
        request.repo.branch_pattern, phase=request.phase, task=request.task
    )
    if branch is None:
        print(
            f"malformed repo.branch_pattern {request.repo.branch_pattern!r}: it must be a "
            "format string referencing both `{phase}` and `{task}` "
            '(e.g. "{phase}-{task}").',
            file=sys.stderr,
        )
        return _Stop(2)

    # §8.8's ``--resume`` bullet: the report branch is the human's **editing surface**, so a
    # resumed run re-reads the roadmap entry, its ``Done when`` block and its cited specs
    # from that worktree — the report it validates was edited there, and comparing it against
    # the control checkout's unchanged text would refuse a correct report (the same rule
    # ``_read_report`` already follows by reading from ``opened.located.target``). The config
    # ladder above stays on the control root: configuration is not a resume-editable input.
    text_repo = request.repo
    if request.resume:
        planned = (request.workspace.workspace_root / f"{branch}{BRANCH_SUFFIX}").resolve()
        if planned.is_dir():
            text_repo = replace(
                TargetRepo.resolve(planned),
                base_branch=request.repo.base_branch,
                branch_pattern=request.repo.branch_pattern,
            )
            entries = load_tasks(
                text_repo.root / roadmap_dir,
                str(config["paths.roadmap_glob"].value),
            )
            resumed_entry = find_task(entries, request.phase, request.epic, request.task)
            if resumed_entry is not None:
                entry = resumed_entry
    task_line, done_block = _task_citation_inputs(
        text_repo, entry, roadmap_dir=roadmap_dir
    )
    cited = _cited_specs(
        text_repo, entry, task_line, done_block, specs_dir=specs_dir
    )
    gaps = _spec_feasibility_gaps(
        text_repo,
        entry,
        task_line,
        done_block,
        specs_dir=specs_dir,
        cited=cited,
    )
    return _Preflight(
        ladder=ladder,
        config=config,
        roadmap_dir=roadmap_dir,
        specs_dir=specs_dir,
        entries=entries,
        entry=entry,
        branch=f"{branch}{BRANCH_SUFFIX}",
        task_line=task_line,
        done_block=done_block,
        cited_labels=tuple(reference.label for reference in cited),
        spec_gaps=gaps,
        report_rel=preflight_report_rel(config, entry),
    )


def _phase_base(request: _Request, preflight: _Preflight) -> _Stop | None:
    """Refuse a cited-spec gap (3) and a stale base branch (4); a dry run notes both.

    §8.8's order: the local, in-memory cited-spec check comes **before** the network
    fetch, so an entry it refuses spends neither ``origin`` nor a Pi invocation. The fetch
    is the shared :func:`~aidw.workflows.citations._verify_base_branch` — the same helper
    ``prompt`` calls, never a second copy — and it is always called with
    ``no_fetch=False``: §8.8's fetch-and-refuse is unconditional, and ``--no-fetch`` is
    ``prompt``'s flag alone.
    """
    if request.dry_run:
        if preflight.spec_gaps:
            print(
                f"[dry-run] cited spec sections for `{preflight.entry.task}` have problems:\n"
                + "\n".join(f"  {gap}" for gap in preflight.spec_gaps)
            )
        else:
            print(
                f"[dry-run] no cited-spec-section problems for `{preflight.entry.task}`."
            )
        print(
            "[dry-run] a real run will fetch and verify the base branch against "
            f"`origin/{request.repo.base_branch}`."
        )
        return None
    if preflight.spec_gaps:
        _refuse_spec_gaps(
            preflight.entry,
            preflight.spec_gaps,
            repo=request.repo,
            specs_dir=preflight.specs_dir,
        )
        return _Stop(3)
    refusal = _verify_base_branch(request.repo, no_fetch=False)
    if refusal is not None:
        return _Stop(refusal)
    return None


def _phase_worktree(request: _Request, preflight: _Preflight) -> _Located | _Stop:
    """Create or reuse ``<phase>-<task>-preflight``'s worktree — §8.1's branch setup.

    A clean existing worktree is **reused**; a dirty one is refused exit 4 printing
    §8.1's two copy-pasteable recovery commands, because docs/specs/06-configuration.md §13 makes the
    discard an explicit operator action. A leftover branch with no worktree is the same
    refusal. ``--resume`` is the exception: its whole point is a worktree left dirty by the
    non-``READY`` run, so a dirty tree is exactly what it re-validates.
    """
    repo = request.repo
    branch = preflight.branch
    if request.dry_run:
        planned = request.workspace.workspace_root / branch
        print(
            f"branch-setup (planned): worktree add -b {branch} {planned} "
            f"{repo.base_branch}"
        )
        return _Located(target=repo, agents=preflight.ladder.agents)

    planned = (request.workspace.workspace_root / branch).resolve()
    worktree = git.worktree_for_branch(repo.root, branch)
    if worktree is not None:
        if not request.resume and not git.is_clean(worktree):
            _refuse_stale_worktree(request, worktree, branch=branch, dirty=True)
            return _Stop(EXIT_REFUSED)
    elif request.resume:
        base_worktree = request.workspace.workspace_root / repo.base_branch
        print(
            f"continuation refused: the preflight branch `{branch}` has no worktree "
            f"(expected at {planned}), so there is nothing to re-validate. Re-create it "
            "and re-run the preflight from the start:",
            file=sys.stderr,
        )
        print(
            f"  git -C {base_worktree} worktree add {planned} {branch}",
            file=sys.stderr,
        )
        return _Stop(EXIT_REFUSED)
    else:
        worktree = git.add_worktree(repo.root, branch, base_branch=repo.base_branch)
        if worktree is None:
            _refuse_stale_worktree(request, planned, branch=branch, dirty=False)
            return _Stop(EXIT_REFUSED)

    # Re-resolve the target and the agents against the worktree: an agent's ``cwd``
    # resolved against the control root would silently run P0 in the wrong tree.
    target = replace(
        TargetRepo.resolve(worktree),
        base_branch=repo.base_branch,
        branch_pattern=repo.branch_pattern,
    )
    agents, _issues = load_all(
        request.aidt.root,
        target.root,
        override_dir=agent_configs_override(preflight.config, target.root),
    )
    return _Located(target=target, agents=agents)


def _refuse_stale_worktree(
    request: _Request, worktree: Path, *, branch: str, dirty: bool
) -> None:
    """Print §8.1's branch-setup refusal with its two copy-pasteable commands.

    The commands come from ``prompt.worktree_clear_commands`` — one derivation — so a
    reader sees the identical two lines whichever workflow refused. ``dirty=True`` is the
    reused tree with uncommitted changes; ``dirty=False`` is the leftover-branch case (git
    refused ``worktree add``).
    """
    remove_command, branch_command = prompt_workflow.worktree_clear_commands(
        request.workspace, branch, request.repo.base_branch
    )
    reason = (
        "has uncommitted changes"
        if dirty
        else "cannot be created (a leftover branch with no worktree, or git refused)"
    )
    print(
        f"branch-setup refused: the preflight worktree {worktree} for `{branch}` "
        f"{reason}. Clear it explicitly and re-run:",
        file=sys.stderr,
    )
    print(f"  {remove_command}", file=sys.stderr)
    print(f"  {branch_command}", file=sys.stderr)


def _phase_lock(request: _Request, located: _Located) -> _Locked | _Stop:
    """Acquire the one-run-per-worktree lock (EXTRACTION.md §3.2/§3.10).

    The key is the resolved worktree path, never the branch. A dry run takes the same lock
    against the control worktree, the only tree it has, so a peer is refused there too.
    """
    try:
        run_lock = lock.acquire(request.workspace.state_root, located.target.root)
    except lock.LockHeldError as exc:
        print(str(exc), file=sys.stderr)
        return _Stop(EXIT_REFUSED)
    return _Locked(run_lock=run_lock)


def _phase_open(
    request: _Request, preflight: _Preflight, located: _Located
) -> _Opened | _Stop:
    """Create the run record — or adopt it on ``--resume`` — and print the header.

    ``--resume`` adopts the most recent ``preflight`` run for the branch, exactly as the
    five workflows adopt theirs (docs/specs/05-run-state.md §9.4), so a blocked run's id,
    records and log are the ones the re-validation continues. A dry run builds the
    never-saved ``planned_run`` and prints no ``run:`` line (Z14).
    """
    runs_root = request.workspace.state_root / "runs"
    if request.resume and not request.dry_run:
        existing = _latest_preflight_run(runs_root, preflight.branch)
        if existing is None:
            print(
                f"no preflight run to resume for `{preflight.branch}`.",
                file=sys.stderr,
            )
            return _Stop(2)
        state = existing
        directory = run_dir(runs_root, state.run_id)
        logger = RunLogger(directory, stream=request.stream)
        print(resume_line(state.run_id, WORKFLOW, preflight.branch))
        plan: list[StageSpec] | None = None
    else:
        # The plan is built **before** the run record: a prompt home that resolves nowhere
        # is §8.8's exit 2, and it must not leave a run directory behind (a broken
        # installation is a config-shaped refusal, not a stage failure).
        try:
            plan = _preflight_plan(request, preflight, located)
        except FileNotFoundError as exc:
            print(f"refusing: {exc}", file=sys.stderr)
            return _Stop(2)
        config_schema_version, config_hash = config_identity(preflight.config)
        state = (planned_run if request.dry_run else create_run)(
            runs_root,
            located.target.root,
            WORKFLOW,
            label=f"{request.phase}-{request.task}",
            task={
                "phase": request.phase,
                "epic": request.epic,
                "task": request.task,
                "title": preflight.entry.title,
            },
            strict=request.strict,
            branch=preflight.branch,
            toolkit_version=__version__,
            config_schema_version=config_schema_version,
            config_hash=config_hash,
        )
        if request.dry_run:
            directory = Path(PLANNED_RUN_DIR_TEXT)
            logger = NullLogger(stream=request.stream)
        else:
            directory = run_dir(runs_root, state.run_id)
            logger = RunLogger(directory, stream=request.stream)
            print(f"run:    {state.run_id}")
    logger.info(
        f"preflight workflow {request.phase}/{request.epic}/{request.task}: "
        f"{preflight.entry.title}"
    )
    print(f"task:   {preflight.entry.title}")
    print(f"branch: {preflight.branch}")
    print(f"report: {preflight.report_rel}")
    return _Opened(
        request=request,
        preflight=preflight,
        located=located,
        state=state,
        directory=directory,
        logger=logger,
        plan=plan,
    )


def _phase_dry_run(opened: _Opened) -> int:
    """Plan ``P0`` and stop: no run, no branch, no worktree, no report (Z14, §9.4)."""
    for spec in opened.plan or []:
        record = run_stage(
            spec,
            repo_root=opened.located.target.root,
            toolkit_root=opened.request.aidt.root,
            runs_root=opened.request.workspace.state_root / "runs",
            state=opened.state,
            logger=opened.logger,
            agents=dict(opened.located.agents),
            dry_run=True,
            config=opened.preflight.config,
        )
        print(
            f"{record.name} [{record.status}] (planned) "
            f"agent={record.agent} model={record.model}"
        )
    print("dry-run complete; Pi not invoked, no branch, worktree or report written")
    return 0


def _phase_stage(opened: _Opened) -> _Stop | None:
    """Run the plan (``P0`` plus any repo-added stage) and fail closed on a failed stage."""
    runs_root = opened.request.workspace.state_root / "runs"
    for spec in opened.plan or []:
        record = run_stage(
            spec,
            repo_root=opened.located.target.root,
            toolkit_root=opened.request.aidt.root,
            runs_root=runs_root,
            state=opened.state,
            logger=opened.logger,
            agents=dict(opened.located.agents),
            config=opened.preflight.config,
        )
        print_stage(record, repo_root=opened.located.target.root)
        if record.status != SUCCEEDED:
            opened.state.status = FAILED
            save(opened.directory, opened.state)
            print(f"stage {spec.name} failed: {record.error}", file=sys.stderr)
            return _Stop(1)
    return None


def _preflight_plan(
    request: _Request, preflight: _Preflight, located: _Located
) -> list[StageSpec]:
    """This run's stages, from the registry (E4.3/E4.5b), with ``P0``'s context and check.

    ``P0`` carries two things no other stage does: the preflight *context* (the report
    path, the entry's task line and ``Done when`` block, and the labels the cited-spec
    enumeration produced) and the postcondition that the report was actually written. Both
    are attached here because only this workflow knows them; a repo-added stage the target
    declares runs without either, in its declared position.
    """
    plan = plan_stages(
        WORKFLOW,
        config=preflight.config,
        toolkit_root=request.aidt.root,
        target_root=located.target.root,
        phase=request.phase,
        epic=request.epic,
        task=request.task,
    )
    context = _preflight_context(preflight)
    report_path = located.target.root / preflight.report_rel
    return [
        replace(
            spec,
            extra=context,
            verify=_report_written(report_path),
        )
        if spec.id == STAGE_ID
        else spec
        for spec in plan
    ]


def _preflight_context(preflight: _Preflight) -> str:
    """The stage context ``P0`` receives: where to write, what to settle, what it cites.

    The report path is the only write this stage may perform, so it is named first. The
    ``Done when`` block and the cited labels come from the same enumeration the coverage
    checker validates against (``aidw.workflows.citations``), so a report the stage writes
    is a report this workflow and ``aidw prompt``'s rung can both validate — never two
    grammars.
    """
    entry = preflight.entry
    labels = preflight.cited_labels
    label_lines = (
        "\n".join(f"- `{label}`" for label in labels) if labels else "- (none)"
    )
    return "\n".join(
        [
            "## Preflight inputs",
            "",
            f"- report: `{preflight.report_rel}` — write this file and nothing else",
            f"- task: {entry.task} — {entry.title}",
            f"- file: `{preflight.roadmap_dir}/{entry.file}`:{entry.line}",
            f"- branch: `{preflight.branch}`",
            "",
            "### Roadmap task line",
            "",
            "```text",
            preflight.task_line,
            "```",
            "",
            "### `Done when` block",
            "",
            "```text",
            preflight.done_block,
            "```",
            "",
            "### Cited spec labels",
            "",
            label_lines,
            "",
        ]
    )


def _report_written(path: Path):
    """``P0``'s postcondition: the report exists and holds content (O1's precedent).

    A zero exit only means the agent finished. The report is this stage's whole external
    change, so the workflow re-reads it rather than trusting the final message.
    """

    def verify() -> str | None:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return f"the preflight report was not written at {path}"
        if not text.strip():
            return f"the preflight report at {path} is empty"
        return None

    return verify


def _phase_resume(opened: _Opened) -> int:
    """Re-validate the report a human or agent edited, then publish it — no Pi invocation.

    §8.8's ``--resume`` bullet: re-read the report, re-run the coverage/grammar checker and
    the verdict read, and on ``READY`` commit, push and update the PR. A ``READY`` verdict
    additionally requires the ``## Decision`` answers — one per numbered decision — because
    completeness is what a re-validation exists to check (a report can be structurally
    perfect and still have nobody answer its decisions). Nothing here invokes Pi.
    """
    report = _read_report(opened)
    if isinstance(report, _Stop):
        return report.code
    return _validate_and_publish(opened, report, require_answers=True)


def _phase_publish(opened: _Opened) -> int:
    """Validate the agent-written report, then make one commit, push and open the PR.

    The initial run does **not** require the ``## Decision`` answers: completeness is
    ``--resume``'s check alone (§8.8), and the PR review is the human checkpoint that
    settles the decisions — so a ``READY`` report the agent wrote is committed on the
    verdict read and the commit-set attribution, exactly as the spec states.
    """
    report = _read_report(opened)
    if isinstance(report, _Stop):
        return report.code
    return _validate_and_publish(opened, report, require_answers=False)


def _read_report(opened: _Opened) -> str | _Stop:
    """The report's text, or a failed-stage exit naming the path it could not read."""
    path = opened.located.target.root / opened.preflight.report_rel
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        opened.state.status = FAILED
        save(opened.directory, opened.state)
        print(
            f"cannot read the preflight report `{opened.preflight.report_rel}` ({exc}).",
            file=sys.stderr,
        )
        return _Stop(1)


def _validate_and_publish(
    opened: _Opened, report: str, *, require_answers: bool
) -> int:
    """Run the report grammar and verdict read, then the commit/push/PR sequence."""
    preflight = opened.preflight
    defects = _preflight_report_gaps(
        report,
        done_block=preflight.done_block,
        cited_labels=preflight.cited_labels,
    )
    if defects:
        _refuse_report(opened, defects, roadmap_split=False)
        return _block(opened, 3)
    verdict, _declaration_defects = _declared_preflight_verdict(report)
    if verdict != PREFLIGHT_READY:
        _refuse_report(opened, [], roadmap_split=verdict == PREFLIGHT_BLOCKED)
        return _block(opened, 3)
    if require_answers:
        missing = _decision_answer_gaps(report)
        if missing:
            _refuse_report(opened, missing, roadmap_split=False)
            return _block(opened, 3)
    print(f"preflight: {preflight.report_rel} [{PREFLIGHT_READY}]")
    committed = _commit(opened, report)
    if isinstance(committed, _Stop):
        return committed.code
    pushed = _push(opened)
    if isinstance(pushed, _Stop):
        return pushed.code
    published = _publish_pr(opened)
    if isinstance(published, _Stop):
        return published.code
    opened.state.status = SUCCEEDED
    save(opened.directory, opened.state)
    print("preflight complete")
    return 0


def _block(opened: _Opened, code: int) -> int:
    """Record the run ``blocked`` and return ``code``, leaving the worktree dirty.

    A non-``READY`` verdict (or an unusable report) is not discarded and not repaired: the
    report stays exactly as written so a human edits it in place, and ``--resume``
    continues from there (§8.8).
    """
    opened.state.status = BLOCKED
    save(opened.directory, opened.state)
    return code


def _refuse_report(
    opened: _Opened, defects: list[str], *, roadmap_split: bool
) -> None:
    """Exit-3 refusal naming the report — and, for ``BLOCKED``, the roadmap split it needs."""
    report_rel = opened.preflight.report_rel
    if defects:
        print(
            f"refusing: the preflight report `{report_rel}` cannot be published — it is not "
            "a report this workflow can validate:",
            file=sys.stderr,
        )
        for defect in defects:
            print(f"  {defect}", file=sys.stderr)
    else:
        print(
            f"blocked: the preflight report `{report_rel}` is not `{PREFLIGHT_READY}`; "
            "nothing is committed or pushed and the worktree is left as it stands.",
            file=sys.stderr,
        )
    if roadmap_split:
        print(
            "  A `BLOCKED` report needs the roadmap entry split: settling it is a roadmap "
            "edit outside this workflow (docs/specs/08-decisions.md §17 Z13), so re-author "
            "`docs/tasks/` and re-run the preflight.",
            file=sys.stderr,
        )
    print(
        f"  Edit the report in `{opened.preflight.branch}` (its `## Decision` answers, the "
        "cited specs or the roadmap entry), then re-run with `--resume` — no Pi is "
        "invoked again.",
        file=sys.stderr,
    )


# --------------------------------------------------------------------------- #
# The `--resume` answers check
# --------------------------------------------------------------------------- #

#: The `## Decision` answers section a `READY` report carries, and the delimiter its one
#: line per decision uses. The line is ``_coverage_entry``'s own shape — the `decision <n>`
#: tag it already fullmatches — plus the fragment ` — `-split into the chosen option and a
#: one-clause rationale, the delimiter `.pi/prompts/task-preflight.md` §10's
#: ``- Decision: <option> — <one line>`` convention uses and ``prompts/preflight.md`` teaches.
_ANSWER_HEADING = "## Decision"
_ANSWER_DELIMITER = " — "


def _decision_answer_gaps(report: str) -> list[str]:
    """Every defect in the report's ``## Decision`` answers section (07-C8.4 req 6).

    A ``READY`` report must carry one answer per numbered decision ``_report_decisions``
    declares, each the exact line ``- decision <n> :: <option> — <rationale>`` with both
    sides non-empty. Missing, duplicated, undeclared-index and delimiter-less entries are
    each a defect, refused at exit 3 like any other report gap — a re-validated ``READY`` is
    never a report whose decisions nobody answered.
    """
    lines = report.splitlines()
    decisions, _defects = _report_decisions(lines)
    headings = [
        number
        for number, line in enumerate(lines)
        if line.strip().startswith("## ")
        and line.strip().rstrip(":").lower() == _ANSWER_HEADING.rstrip(":").lower()
    ]
    defects: list[str] = []
    if not headings:
        if decisions:
            defects.append(
                f"no `{_ANSWER_HEADING}` section: a `{PREFLIGHT_READY}` report carries one "
                f"`- decision <n> :: <option>{_ANSWER_DELIMITER}<rationale>` line per decision"
            )
        return defects
    if len(headings) > 1:
        defects.append(f"`{_ANSWER_HEADING}` appears {len(headings)} times")
    start = headings[-1]
    end = next(
        (
            number
            for number in range(start + 1, len(lines))
            if lines[number].strip().startswith("## ")
        ),
        len(lines),
    )
    answered: dict[int, int] = {}
    for number in range(start + 1, end):
        line = lines[number]
        if not line.strip():
            continue
        # The contract's answer spelling is exactly ``- decision <n> :: …``. Coverage
        # entries tolerate a ``* `` bullet, answers do not: an operator's (or agent's)
        # ``* decision …`` must be refused rather than published as an answer.
        answer = _coverage_entry(line) if line.startswith("- ") else None
        if answer is None or not answer[0].startswith("decision "):
            defects.append(
                f"line {number + 1} is not a decision answer: expected "
                f"`- decision <n> :: <option>{_ANSWER_DELIMITER}<rationale>`"
            )
            continue
        index = int(answer[0].split()[1])
        option, separator, rationale = answer[1].partition(_ANSWER_DELIMITER)
        if not separator or not option.strip() or not rationale.strip():
            defects.append(
                f"decision {index}'s answer needs a non-empty option and a one-clause "
                f"rationale, separated by the first `{_ANSWER_DELIMITER}`"
            )
        if index not in decisions:
            defects.append(
                f"`decision {index}` answers a decision the report does not carry"
            )
        if index in answered:
            defects.append(
                f"decision {index} is answered twice (lines {answered[index]} and "
                f"{number + 1})"
            )
        answered.setdefault(index, number + 1)
    for index in sorted(decisions):
        if index not in answered:
            defects.append(
                f"decision {index} has no answer line in `{_ANSWER_HEADING}`"
            )
    return defects


# --------------------------------------------------------------------------- #
# The commit, the push and the PR (§8.8; docs/specs/06-configuration.md §13)
# --------------------------------------------------------------------------- #


def _commit(opened: _Opened, report: str) -> _Stop | None:
    """One Python commit carrying exactly the report's attributable path set (§13).

    The set is widened by the **path set**, never by the committer: the report, the
    roadmap phase file and each spec file the report's own ``## Coverage`` dispositions
    cite. Any other dirty path is refused exit 3, so AIDW never commits a path it cannot
    attribute to the report. A run whose owned paths are all clean commits nothing (a
    re-validation with no edits) and still pushes and opens/updates the PR.
    """
    worktree = opened.located.target.root
    owned = _owned_paths(opened, report)
    dirty = _dirty_paths(worktree)
    if dirty is None:
        # F2 (PR #263 review): an unknown worktree state is a failed run, never "clean" —
        # returning [] here would push a branch whose report commit was never made.
        opened.state.status = FAILED
        save(opened.directory, opened.state)
        print(
            "refusing: `git status` failed in the preflight worktree, so the set of "
            "dirty paths is unknown; nothing was committed or pushed.",
            file=sys.stderr,
        )
        return _Stop(1)
    unattributable = [path for path in dirty if path not in owned]
    if unattributable:
        opened.state.status = BLOCKED
        save(opened.directory, opened.state)
        print(
            "refusing: the preflight worktree holds changes this report does not own; "
            "nothing is committed:",
            file=sys.stderr,
        )
        for path in unattributable:
            print(f"  {path}", file=sys.stderr)
        print(
            "  A preflight commit carries exactly the report, the roadmap phase file and "
            "the spec files its `## Coverage` dispositions cite "
            "(docs/specs/06-configuration.md §13). Commit, stash or discard the rest "
            "yourself, then re-run with `--resume`.",
            file=sys.stderr,
        )
        return _Stop(3)
    changed = [path for path in owned if path in dirty]
    if not changed:
        print("commit: nothing to commit (the owned paths are clean)")
        return None
    if not git.commit_paths(
        worktree,
        changed,
        f"docs: add the {opened.request.phase}-{opened.request.task} preflight report",
    ):
        opened.state.status = FAILED
        save(opened.directory, opened.state)
        print("commit failed; nothing was pushed.", file=sys.stderr)
        return _Stop(1)
    print(f"commit: {len(changed)} path(s)")
    return None


def _owned_paths(opened: _Opened, report: str) -> list[str]:
    """The report, the roadmap phase file and every cited spec file, repo-relative.

    The cited spec files come from the same enumeration the coverage checker validated
    against (``_cited_specs``): a ``cited <label>`` disposition that resolves is a path this
    commit may carry, and a label outside the enumeration was already refused as a report
    defect. Order is deterministic (report, roadmap, then cited files in citation order).

    The enumeration reads ``opened.located.target`` — the tree this commit runs in — never
    the control checkout: on ``--resume`` the report branch is the human's editing surface
    (§8.8), so a spec drafted there resolves only from the worktree, and re-enumerating
    against the control root would drop it from the owned set and refuse a correct report
    as "unattributable" (the same rule ``_read_report`` follows by reading the report from
    ``opened.located.target``).
    """
    preflight = opened.preflight
    cited_paths: list[str] = []
    entries, _defects = _coverage_fragments(report.splitlines())
    labels = {
        tag[len("cited ") :]
        for tag, _fragment in (entries or [])
        if tag.startswith("cited ")
    }
    if labels:
        references = _cited_specs(
            opened.located.target,
            preflight.entry,
            preflight.task_line,
            preflight.done_block,
            specs_dir=preflight.specs_dir,
        )
        for reference in references:
            if reference.label not in labels or reference.path is None:
                continue
            # ``relative`` is the repo-relative path of the file the enumeration resolved
            # against ``opened.located.target`` — the very tree this commit runs in — so
            # the path it hands ``git add`` names that file and no other.
            relative = reference.relative
            if relative not in cited_paths:
                cited_paths.append(relative)
    owned = [
        preflight.report_rel,
        (Path(preflight.roadmap_dir) / preflight.entry.file).as_posix(),
        *cited_paths,
    ]
    return list(dict.fromkeys(owned))


def _dirty_paths(repo: Path) -> list[str] | None:
    """Every dirty path in the worktree, repo-relative (porcelain v1, ``-z`` form).

    ``-z`` keeps a path containing spaces intact (``git status --porcelain`` would quote
    it). A rename/copy entry is followed by the original path as its own token, which is
    skipped: the commit set names destinations.

    Fails closed (F2, PR #263 review): a non-zero ``git status`` exit returns ``None``,
    never ``[]`` — an unknown worktree state must stop the run, and every other git
    failure in this module already does (§8.8's exit-code rule). The git diagnostic is
    printed here so the operator sees the cause; ``_commit`` turns ``None`` into the
    run failure.
    """
    # ``--untracked-files=all`` is load-bearing: the default porcelain output collapses an
    # entirely-new directory to ``?? <dir>/``, which is not the report path the owned set
    # names and would make a fresh report look unattributable.
    code, out, error = git._git_out(
        repo, ["status", "--porcelain", "-z", "--untracked-files=all"]
    )
    if code != 0:
        reason = git._failure_reason(error) or f"git status exited {code}"
        print(f"git status failed in the preflight worktree ({reason}).", file=sys.stderr)
        return None
    tokens = out.split("\0")
    paths: list[str] = []
    index = 0
    while index < len(tokens):
        entry = tokens[index]
        index += 1
        if not entry or len(entry) < 4:
            continue
        status = entry[:2]
        paths.append(entry[3:])
        if "R" in status or "C" in status:
            index += 1
    return sorted(set(paths))


def _push(opened: _Opened) -> _Stop | None:
    """``git push -u origin <branch>``; a failure fails the run with the commit made.

    §8.8's rule for the ``gh`` call applies to the push too: a failure leaves the commit
    findable, so a re-run finds the work rather than a second copy of it.
    """
    branch = opened.preflight.branch
    code, _out, err = git._git_out(
        opened.located.target.root, ["push", "-u", "origin", branch]
    )
    if code != 0:
        opened.state.status = FAILED
        save(opened.directory, opened.state)
        reason = git._redact_credentials(
            next(
                (line.strip() for line in err.splitlines() if line.strip()),
                f"git push exited {code}",
            )[:300]
        )
        print(
            f"push failed for `{branch}` ({reason}); the commit is made and stays on the "
            "branch.",
            file=sys.stderr,
        )
        return _Stop(1)
    print(f"pushed: {branch}")
    return None


def _publish_pr(opened: _Opened) -> _Stop | None:
    """Open the PR for the derived head and base — or print the existing one.

    Never a merge and never an approval: §8.8 makes the PR review the human checkpoint and
    leaves the merge to the delivery pipeline. A ``gh`` failure fails the run with the
    commit already made, so a re-run finds the pushed branch.
    """
    branch = opened.preflight.branch
    base = opened.request.repo.base_branch
    # ``gh pr view <branch>`` is the branch-name form of the same read-only helper: it finds
    # the PR whose head is this branch, which is exactly "is this run's PR already open?".
    # A re-run (or a `gh` failure after the commit) therefore reports the existing PR rather
    # than opening a second one.
    existing = github.pr_view(opened.located.target.root, branch)
    if existing is not None:
        print(
            f"pr:     #{existing.get('number')} {existing.get('url', '')}".rstrip()
        )
        return None
    title = (
        f"Preflight {opened.request.phase}-{opened.request.task}: "
        f"{opened.preflight.entry.title}"
    )
    body = "\n".join(
        [
            f"The planning preflight report for `{opened.request.phase}-"
            f"{opened.request.task}`.",
            "",
            f"- report: `{opened.preflight.report_rel}`",
            f"- roadmap entry: `{opened.request.phase}-{opened.request.task}`",
            "",
            "Reviewing and merging this PR is the approval; AIDT never merges.",
        ]
    )
    code, out, err = github._run(
        [
            github.GH,
            "pr",
            "create",
            "--base",
            base,
            "--head",
            branch,
            "--title",
            title,
            "--body",
            body,
        ],
        opened.located.target.root,
    )
    if code != 0:
        opened.state.status = FAILED
        save(opened.directory, opened.state)
        reason = git._redact_credentials(
            next(
                (line.strip() for line in err.splitlines() if line.strip()),
                f"gh pr create exited {code}",
            )[:300]
        )
        print(
            f"opening the PR failed ({reason}); the commit is made and the branch is "
            f"pushed, so a re-run finds it.",
            file=sys.stderr,
        )
        return _Stop(1)
    print(f"pr:     {out.strip()}")
    return None


def _latest_preflight_run(runs_root: Path, branch: str) -> RunState | None:
    """The newest **preflight** run recorded for ``branch``, or ``None``.

    Filtered on the workflow *and* the recorded branch, exactly as
    ``prompt._latest_prompt_run``/``implement._latest_implement_run`` are, so a sibling run
    for the same branch can never be mistaken for this invocation's.
    """
    matches = [
        state
        for state in list_runs(runs_root)
        if state.workflow == WORKFLOW and state.git.get("branch") == branch
    ]
    return matches[-1] if matches else None
