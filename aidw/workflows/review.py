"""``aidw review`` — independent code review and findings publication (docs/specs/04-workflows.md §8.3).

```
preflight (PR exists, targets main, the PR head's worktree is located)
  → … stages declared before R1  (repo-added; docs/specs/04-workflows.md §8.3 order, E4.5b)
  → R1 code-review                 agent code-reviewer  (fresh, read-only)
  if findings:
    → … stages declared between R1 and R2 (repo-added)
    → R2 review-findings-to-github agent review-publisher (fresh, ungated)
    → … stages declared after R2     (repo-added)
  else: report Approved and stop
```

Publishing is deliberately **ungated**: the human decision happens on GitHub before
``aidw fix`` runs (docs/specs/03-gates-and-prompts.md §6, E2). A ``Blocked`` verdict, an ambiguous verdict, or a
finding that cannot be parsed into a manifest stops the workflow before publication.

The run state records ``pr.followups_published`` on both successful exits (decision I2),
so a chain can end after an approving review that published nothing — there is no
review-follow-up parent issue for the fix loop to work on.

The run lock (``aidw.lock``, EXTRACTION.md §3.2/§3.10) is keyed on ``repo.root``, acquired
immediately before ``create_run`` and released on every exit path. The preflight's
current-branch-equals-PR-head refusal is what makes ``repo.root`` reliably the task
worktree, so its key is the same key ``implement``/``fix`` use for that tree.

The body is the 06-M1.6 phase pipeline (docs/specs/08-decisions.md §17 Z23(a)), copying the 06-M1.5 pilot's
shape: :func:`run` sequences six module-level phases — preflight, lock, plan, dry-run,
review, publish — each carrying its own refusals, its own output and its own docstring,
and the driver owns only the early-exit decision and the lock's ``finally``. The
decomposition is behaviour-preserving: every exit code, printed byte, planned/output
artifact and recorded ``state.json`` shape is unchanged. :data:`R1`, :data:`R2`,
:data:`MANIFEST_REL` and :data:`PR_FOLLOWUPS` keep their values (the stage registry and
tests read them), and ``run_stage``/``load_all`` stay module-global names because the
suite monkeypatches them on this module.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from aidw import __version__, findings as findings_mod
from aidw import git, github, lock
from aidw.config import ERROR, WARNING, AgentConfig, Issue, format_issues, load_all
from aidw.log import NullLogger, RunLogger
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.report import empty_final_message_error, final_status_line, print_stage
from aidw.runner import StageSpec, plan_stages, run_stage
from aidw.state import (
    BLOCKED,
    FAILED,
    SUCCEEDED,
    PLANNED_RUN_DIR_TEXT,
    RunState,
    create_run,
    planned_run,
    run_dir,
    save,
)
from aidw.target_config import ResolvedConfig, agent_configs_override, config_identity
from aidw.verdict import APPROVE, BLOCKED as VERDICT_BLOCKED, parse_verdict
from aidw.workflows.implement import worktree_add_command
from aidw.workflows.ladder import WarningsHook, run_preflight

R1 = "code-review"
R2 = "review-findings-to-github"

#: The findings manifest the publisher stage is told to read (§8.3). It is the run-dir
#: relative path R1's findings are written to, and it is what the registry renders into
#: R2's ``extra`` — the plan builder takes it as an expansion field (E4.3), so the dry run
#: and the real run cannot disagree about it.
MANIFEST_REL = "artifacts/review-manifest.json"

#: ``state.pr`` key recording whether this review published follow-ups (decision I2).
#: Both successful exits write it — ``True`` after R2 published a parent issue, ``False``
#: for an approving review with nothing to publish — so ``aidw run`` can tell the two
#: apart by re-reading the state it just wrote instead of asking GitHub again. The chain
#: uses it to end gracefully instead of starting a fix loop for a PR that has no
#: review-follow-up parent issue; the failed and blocked exits never write it, because a
#: non-zero exit already stops the chain.
PR_FOLLOWUPS = "followups_published"


def _index_of(plan: list[StageSpec], stage_id: str) -> int:
    """The plan position of ``stage_id`` (E4.5b: by id, never by unpacking position).

    Both core stages are mandatory (D13), so a missing id is a programming error, not a
    config one; ``StopIteration`` is the loud failure.
    """
    return next(index for index, spec in enumerate(plan) if spec.id == stage_id)


def _read_out(record) -> str | None:
    out = record.artifacts.get("out")
    if out and Path(out).is_file():
        return Path(out).read_text(encoding="utf-8")
    return None


def _write_artifacts(
    directory: Path,
    *,
    pr: int,
    verdict: str | None,
    parsed: list[findings_mod.ParsedFinding],
    problems: list[str],
) -> None:
    artifacts = directory / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    record = {
        "pr": pr,
        "verdict": verdict,
        "findings": [f.to_manifest_entry(i) for i, f in enumerate(parsed, start=1)],
        "problems": problems,
    }
    (artifacts / "findings.json").write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8"
    )


def _filter_author_warnings(
    warnings: list[Issue], *, force_model: bool
) -> list[Issue]:
    """``--force-model`` explicitly accepts the author==judge independence warning.

    Shared by the two places ``review`` reloads/validates agents (E4.6): the control-root
    rung inside the shared preflight and the PR-head worktree reload below, so the two
    cannot disagree about whether the warning is a refusal under ``--strict``.
    """
    if not force_model:
        return warnings
    return [w for w in warnings if "reviewer != author" not in w.message]


def _author_warning_hook(force_model: bool) -> WarningsHook:
    """Bind this run's ``--force-model`` to the shared preflight's warning hook."""
    return lambda warnings, agents: _filter_author_warnings(
        warnings, force_model=force_model
    )


@dataclass(frozen=True)
class _Stop:
    """An early-exit marker: the phase stopped the run, and ``run`` returns ``code``.

    Z23(a)'s "small result or an early-exit marker": the phase decides *why* it stopped and
    performs the writes that exit owns (a ``BLOCKED``/``FAILED`` status, the approved
    ``pr`` record); the driver only decides to return. ``code`` is the docs/specs/04-workflows.md §8.3 exit
    code.
    """

    code: int


@dataclass(frozen=True)
class _Preflight:
    """What the preflight phase resolved for the rest of the run (docs/specs/04-workflows.md §8.3, K1)."""

    config: ResolvedConfig
    agents: Mapping[str, AgentConfig]
    #: The re-resolved PR-head worktree (or the control root when there is none to use).
    repo: TargetRepo
    #: The ``gh pr view`` payload on a real run; empty on a dry run that cannot read it.
    pr_info: dict
    branch: str | None


@dataclass(frozen=True)
class _Locked:
    """The held run lock — released by ``run``'s ``finally`` on every exit path."""

    run_lock: lock.RunLock


@dataclass(frozen=True)
class _Planned:
    """The run record, the plan and the three declared-order slices around R1/R2.

    ``r1``/``r2`` are the core stages located **by id** (E4.5b), with R2's postcondition
    already attached; ``before_r1``/``between``/``after_r2`` are the repo-added stages
    between them in declared order, never re-derived here.
    """

    state: RunState
    logger: RunLogger | NullLogger
    directory: Path
    runs_root: Path
    toolkit_root: Path
    manifest_path: Path
    plan: list[StageSpec]
    before_r1: list[StageSpec]
    r1: StageSpec
    between: list[StageSpec]
    r2: StageSpec
    after_r2: list[StageSpec]


@dataclass(frozen=True)
class _Reviewed:
    """A parsed, publishable R1 verdict handed from the review phase to the publish one."""

    verdict: str


def run(
    *,
    pr: int,
    repo: TargetRepo,
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
    approve_all: bool = False,
    strict: bool = False,
    dry_run: bool = False,
    force_model: bool = False,
    stream: bool = False,
) -> int:
    """Review the PR — the §8.3 phase pipeline, sequenced.

    The driver owns two things only: sequencing the phases and acting on an early-exit
    marker (docs/specs/08-decisions.md §17 Z23(a), 06-M1.6). Every refusal's text and code, the verdict
    ladder, the artifacts and all output live in the phase that owns them. ``approve_all``
    is accepted for the shared CLI surface and is deliberately unused: publishing is
    ungated (§6, E2).
    """
    preflight = _phase_preflight(
        pr=pr,
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        strict=strict,
        dry_run=dry_run,
        force_model=force_model,
    )
    if isinstance(preflight, _Stop):
        return preflight.code
    locked = _phase_lock(repo=preflight.repo, workspace=workspace)
    if isinstance(locked, _Stop):
        return locked.code
    # The ``finally`` wraps every post-lock phase, so a refusal or an early-exit marker
    # from any of them still releases the lock (E2.7, EXTRACTION.md §3.2/§3.10) and prints
    # the run's final status line (docs/specs/run-observability.md §3.3, Z88(c)) — one call
    # site for the success return and every ``_Stop``, from the state the terminal
    # ``save(...)`` wrote. A ``--dry-run`` creates no run (W1.2), so it gains no status line.
    planned: _Planned | _Stop | None = None
    try:
        planned = _phase_plan(
            pr=pr,
            aidt=aidt,
            workspace=workspace,
            dry_run=dry_run,
            stream=stream,
            strict=strict,
            force_model=force_model,
            preflight=preflight,
        )
        if dry_run:
            return _phase_dry_run(
                pr=pr, aidt=aidt, preflight=preflight, planned=planned
            ).code
        reviewed = _phase_review(pr=pr, preflight=preflight, planned=planned)
        if isinstance(reviewed, _Stop):
            return reviewed.code
        return _phase_publish(
            pr=pr, preflight=preflight, planned=planned, reviewed=reviewed
        )
    finally:
        locked.run_lock.release()
        if isinstance(planned, _Planned) and not dry_run:
            print(final_status_line(planned.state))


def _phase_preflight(
    *,
    pr: int,
    repo: TargetRepo,
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
    strict: bool,
    dry_run: bool,
    force_model: bool,
) -> _Preflight | _Stop:
    """Resolve the config, the agents, the PR and the PR-head worktree (docs/specs/04-workflows.md §8.3, K1).

    The shared preflight ladder (06-M1.4, Z23(b)) runs `aidw prompt`'s fail-closed refusals
    in their fixed order — config ERRORs and `check_compatibility`, a declared
    `workflows.review.stages` list, `load_all` (with E4.6's global agent-config override),
    then the declared-stage settings — stderr + exit 2 before any run record or worktree
    and regardless of `--dry-run`. `validate_paths` stays prompt-only. Control-root only:
    the worktree re-resolve keeps its own `load_all` refusal and, like the stage-list rung,
    is not re-run.

    §8.3's own preflight contract — `gh` available, PR exists, targets `main` — is real-run
    only except for the **read** (E2.6 req 6): `pr_view` runs in both modes so the PR head
    resolves for the plan, while a missing `gh`/PR/base is exit 4/2/4 with no run state and
    no lock. The PR head, not this process's branch, is what every later phase resolves
    against.
    """
    preflight = run_preflight(
        "review",
        toolkit_root=aidt.root,
        repo_root=repo.root,
        toolkit_version=__version__,
        strict=strict,
        warnings_hook=_author_warning_hook(force_model),
    )
    if preflight.refusal is not None:
        print(preflight.refusal[1], file=sys.stderr)
        return _Stop(preflight.refusal[0])
    resolved_config = preflight.resolved_config
    agents = preflight.agents

    if not dry_run and not github.gh_available():
        print("`gh` was not found on PATH.", file=sys.stderr)
        return _Stop(4)
    view = github.pr_view(repo.root, pr) if github.gh_available() else None
    if not dry_run:
        if view is None:
            print(f"PR #{pr} was not found (or `gh` failed).", file=sys.stderr)
            return _Stop(2)
        if view.get("baseRefName") != "main":
            print(
                f"PR #{pr} targets `{view.get('baseRefName')}`, not `main`.",
                file=sys.stderr,
            )
            return _Stop(4)
    pr_info = view or {}
    branch = pr_info.get("headRefName")

    located = _locate_worktree(
        repo=repo,
        branch=branch,
        agents=agents,
        aidt=aidt,
        workspace=workspace,
        config=resolved_config,
        strict=strict,
        dry_run=dry_run,
        force_model=force_model,
    )
    if isinstance(located, _Stop):
        return located
    resolved_repo, agents = located
    if branch:
        print(f"branch: {branch}")
    return _Preflight(
        config=resolved_config,
        agents=agents,
        repo=resolved_repo,
        pr_info=pr_info,
        branch=branch,
    )


def _locate_worktree(
    *,
    repo: TargetRepo,
    branch: str | None,
    agents: Mapping[str, AgentConfig],
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
    config: ResolvedConfig,
    strict: bool,
    dry_run: bool,
    force_model: bool,
) -> tuple[TargetRepo, Mapping[str, AgentConfig]] | _Stop:
    """Locate the PR head's worktree and re-resolve the target and agents against it (K1).

    Since E2.6 the task branch lives in its own worktree, so the control root a chain
    invokes us from is on `main` while the PR head is checked out in a sibling directory: a
    ``git.current_branch(repo.root) == headRefName`` test could never pass for a chain
    running this workflow right after its ``implement`` step. A known head with no
    local worktree is a preflight refusal (exit 4, docs/specs/06-configuration.md §14) with the same
    copy-pasteable command ``implement``/``fix`` print; a dry run prints it as planned
    output and keeps planning against ``repo.root``.

    A located worktree is re-resolved and its agents reloaded, because ``agent.cwd`` was
    resolved against the control root and would silently review the wrong tree. The
    reload's refusal is exit 2 (the control root's may have passed); ``--force-model``'s
    warning filter is applied here as it is in the shared ladder. An unanswerable PR read
    (``gh`` missing, or the chain's placeholder PR 0) plans against the control root.
    """
    worktree: Path | None = None
    if branch:
        worktree = git.worktree_for_branch(repo.root, branch)
    if branch and worktree is None:
        command = worktree_add_command(workspace, branch, repo.base_branch)
        if dry_run:
            print(f"worktree (planned): {(workspace.workspace_root / branch).resolve()}")
            print(f"branch-setup (planned): {command}")
            return repo, agents
        print(
            f"branch-setup refused: no worktree for `{branch}`. "
            f"Create it first:\n  {command}",
            file=sys.stderr,
        )
        return _Stop(4)
    if worktree is None:
        reason = "`gh` not found" if not github.gh_available() else "PR head unknown"
        print(f"branch: unknown ({reason})")
        return repo, agents

    resolved = TargetRepo.resolve(worktree)
    repo = replace(
        resolved,
        base_branch=repo.base_branch,
        branch_pattern=repo.branch_pattern,
    )
    agents, issues = load_all(
        aidt.root,
        repo.root,
        override_dir=agent_configs_override(config, repo.root),
    )
    errors = [i for i in issues if i.level == ERROR]
    warnings = _filter_author_warnings(
        [i for i in issues if i.level == WARNING], force_model=force_model
    )
    if errors or (strict and warnings):
        print(format_issues(errors + (warnings if strict else [])), file=sys.stderr)
        return _Stop(2)
    if dry_run:
        print(f"worktree (planned): {worktree}")
    return repo, agents


def _phase_lock(*, repo: TargetRepo, workspace: WorkspacePaths) -> _Locked | _Stop:
    """Take the one-run-per-worktree lock keyed on the re-resolved ``repo.root``.

    The key is the *resolved* worktree path -- ``repo.root``, the same value
    ``create_run`` records as ``repo_root`` -- never the branch: a detached-HEAD worktree
    has no branch, and §3.2 says "keyed by worktree path". Acquired immediately before
    ``create_run`` (the point where the key is final) and released by ``run``'s
    ``finally`` on every exit path, refusals and failures included, so the worktree cannot
    stay locked until process exit. It lives in the state root, never in a target repo or
    worktree (§3.1), and it is neither ``_STATE_LOCK`` (in-process, per ``state.json``
    write) nor ``--parallel`` (concurrent stages inside one run). A dry run acquires the
    same lock, so a peer run in this worktree is refused (exit 4, §19 item 8) before any
    plan output.
    """
    try:
        run_lock = lock.acquire(workspace.state_root, repo.root)
    except lock.LockHeldError as exc:
        print(str(exc), file=sys.stderr)
        return _Stop(4)
    return _Locked(run_lock=run_lock)


def _phase_plan(
    *,
    pr: int,
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
    dry_run: bool,
    stream: bool,
    strict: bool,
    force_model: bool,
    preflight: _Preflight,
) -> _Planned:
    """Create (or plan) the run record, print the header and build the by-id plan (E4.3).

    W1.2's no-run-on-a-plan rule is :func:`_new_run_record`'s. The manifest path is the
    **absolute** run-dir path: R2's agent runs with the target repo as its cwd, so a
    run-relative value sent the publisher looking for
    ``<repo>/artifacts/review-manifest.json`` (E7.3's PR 110). Since E4.5b a declared list
    may also carry repo-added stages, so the two core stages are located **by id** (never
    by unpacking position) and everything else runs in declared order around them
    (§8.3's gating and stops are unchanged).
    """
    runs_root, state, logger, directory = _new_run_record(
        pr=pr,
        workspace=workspace,
        dry_run=dry_run,
        stream=stream,
        strict=strict,
        force_model=force_model,
        preflight=preflight,
    )
    manifest_path = directory / MANIFEST_REL
    plan = plan_stages(
        "review",
        config=preflight.config,
        toolkit_root=aidt.root,
        target_root=preflight.repo.root,
        pr=pr,
        manifest_path=str(manifest_path),
        findings=True,
    )
    r1_index = _index_of(plan, "R1")
    r2_index = _index_of(plan, "R2")
    # R2's postcondition is workflow-side, not stage data (E4.3 req 5), exactly as the
    # approve stage's is: the registry knows the stage, only this workflow knows which
    # manifest to re-read. A publisher that publishes nothing must fail the stage here,
    # not be recorded as `followups_published` and break `aidw fix` one workflow later.
    r2 = replace(
        plan[r2_index],
        verify=lambda: github.verify_published(
            aidt.root,
            preflight.repo.root,
            pr,
            manifest_path,
            config=preflight.config,
        ),
    )
    return _Planned(
        state=state,
        logger=logger,
        directory=directory,
        runs_root=runs_root,
        toolkit_root=aidt.root,
        manifest_path=manifest_path,
        plan=plan,
        before_r1=plan[:r1_index],
        r1=plan[r1_index],
        between=plan[r1_index + 1 : r2_index],
        r2=r2,
        after_r2=plan[r2_index + 1 :],
    )


def _new_run_record(
    *,
    pr: int,
    workspace: WorkspacePaths,
    dry_run: bool,
    stream: bool,
    strict: bool,
    force_model: bool,
    preflight: _Preflight,
) -> tuple[Path, RunState, RunLogger | NullLogger, Path]:
    """Create (or plan) the run record and print the ``run:``/``pr:`` header (W1.2).

    ``dry_run`` is the one flag that switches ``planned_run``/``NullLogger``/``<run dir>``
    against ``create_run``/``RunLogger``/the real directory, so a dry run writes no
    ``runs/`` directory and prints no ``run:`` line. ``config_identity`` records what
    produced the run (EXTRACTION.md §3.11, E8.2), so the five workflows cannot record
    different values for one config.
    """
    runs_root = workspace.state_root / "runs"
    config_schema_version, config_hash = config_identity(preflight.config)
    pr_info = preflight.pr_info
    state = (planned_run if dry_run else create_run)(
        runs_root,
        preflight.repo.root,
        "review",
        label=f"pr-{pr}",
        pr={
            "number": pr,
            **({"url": pr_info["url"]} if pr_info.get("url") else {}),
            **({"force_model": True} if force_model else {}),
        },
        strict=strict,
        toolkit_version=__version__,
        config_schema_version=config_schema_version,
        config_hash=config_hash,
        branch=preflight.branch,
    )
    if dry_run:
        directory = Path(PLANNED_RUN_DIR_TEXT)
        logger = NullLogger(stream=stream)
    else:
        directory = run_dir(runs_root, state.run_id)
        logger = RunLogger(directory, stream=stream)
        print(f"run:    {state.run_id}")
    print(f"pr:     #{pr}" + (f" {pr_info['url']}" if pr_info.get("url") else ""))
    return runs_root, state, logger, directory


def _phase_dry_run(
    *,
    pr: int,
    aidt: ToolkitPaths,
    preflight: _Preflight,
    planned: _Planned,
) -> _Stop:
    """Print a dry run's whole plan and end the run with exit 0 (W1.2, §9.4).

    Every planned stage is walked in declared order; only R2 carries §8.3's
    ``(runs only when R1 reports findings)`` suffix. The manifest pointer and the
    publisher argv are the *planned* ones (`<run dir>` placeholder, never a fabricated
    id), and the same absolute manifest path a real run would write is what both the plan
    line and the argv name.
    """
    for spec in planned.plan:
        record = run_stage(
            spec,
            repo_root=preflight.repo.root,
            toolkit_root=planned.toolkit_root,
            runs_root=planned.runs_root,
            state=planned.state,
            logger=planned.logger,
            agents=preflight.agents,
            dry_run=True,
            config=preflight.config,
        )
        suffix = " (runs only when R1 reports findings)" if spec.name == R2 else ""
        print(
            f"{record.name} [{record.status}] (planned) "
            f"agent={record.agent} model={record.model}{suffix}"
        )
    publisher = github.script_path(aidt.root, github.PUBLISH_SCRIPT)
    argv = github.build_publish_argv(publisher, pr, planned.manifest_path, dry_run=True)
    print(f"manifest: {planned.manifest_path}")
    print("publisher argv: " + " ".join(argv))
    print("dry-run complete; Pi not invoked, no GitHub state written")
    return _Stop(0)


def _phase_review(
    *, pr: int, preflight: _Preflight, planned: _Planned
) -> _Reviewed | _Stop:
    """Run the before-R1 stages, R1, and the fail-closed verdict/findings ladder (§8.3).

    Stages declared before R1 run first, before any verdict exists. R1's final message is
    parsed for the verdict (§18) and the findings block, and both are written to
    ``artifacts/findings.json`` **before** any verdict check, so a Blocked/ambiguous exit
    still leaves its evidence. The ladder itself lives in :func:`_verdict_decision`; a
    reviewed result means the decision fell through to publication, and only then is the
    findings manifest written (the absolute path R2 is told to read).
    """
    for spec in planned.before_r1:
        if not _run_spec(spec, preflight=preflight, planned=planned):
            return _Stop(1)

    rec1 = run_stage(
        planned.r1,
        repo_root=preflight.repo.root,
        toolkit_root=planned.toolkit_root,
        runs_root=planned.runs_root,
        state=planned.state,
        logger=planned.logger,
        agents=preflight.agents,
        config=preflight.config,
    )
    print_stage(rec1, repo_root=preflight.repo.root)
    if rec1.status != SUCCEEDED:
        print(f"stage {R1} failed: {rec1.error}", file=sys.stderr)
        planned.state.status = FAILED
        save(planned.directory, planned.state)
        return _Stop(1)

    text = _read_out(rec1) or ""
    if not text.strip():
        print(f"{empty_final_message_error(rec1)}; stopping.", file=sys.stderr)
        planned.state.status = FAILED
        save(planned.directory, planned.state)
        return _Stop(1)

    verdict = parse_verdict(text)
    print(f"verdict: {verdict or 'ambiguous'}")
    parsed, problems = findings_mod.parse_review_findings(text)
    _write_artifacts(
        planned.directory,
        pr=pr,
        verdict=verdict,
        parsed=parsed,
        problems=problems,
    )
    decision = _verdict_decision(
        verdict=verdict, parsed=parsed, problems=problems, planned=planned
    )
    if decision is not None:
        return decision
    # The manifest carries the **review identity** every published finding is scoped by
    # (docs/specs/04-workflows.md §8.4, docs/specs/08-decisions.md §17 Z98(2)): a single `review` run re-runs
    # its ids at `F1`, so the run id is the whole identity here. `fix`'s re-review adds its loop
    # iteration on top (`<run id>:iter<N>`) — one run re-reviews once per iteration, so the run
    # id alone would collide inside it.
    planned.manifest_path.write_text(
        json.dumps(
            findings_mod.to_manifest(parsed, review_id=planned.state.run_id),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"findings: {len(parsed)} (manifest: {planned.manifest_path})")
    return _Reviewed(verdict=verdict)


def _verdict_decision(
    *,
    verdict: str | None,
    parsed: list[findings_mod.ParsedFinding],
    problems: list[str],
    planned: _Planned,
) -> _Stop | None:
    """The fail-closed ladder: which verdicts stop, and which state each exit writes.

    The precedence is load-bearing (§8.3, I2): empty-out → 1 ``FAILED`` (handled before
    this call); ambiguous → 3 ``BLOCKED``; Blocked → 3 ``BLOCKED`` (findings recorded, not
    published); no parsed findings and not Approve → 3 ``BLOCKED``; Approve with no
    findings → 0 ``SUCCEEDED`` with ``pr.followups_published = False``; a manifest that
    cannot be built → 3 ``BLOCKED``. Only the Approve-no-findings exit writes a
    ``PR_FOLLOWUPS`` key here; a non-``None`` result *is* the ``_Stop`` the driver returns,
    and ``None`` means the caller publishes.
    """
    if verdict is None:
        planned.state.status = BLOCKED
        save(planned.directory, planned.state)
        print(
            "review verdict is ambiguous; failing closed without publishing.",
            file=sys.stderr,
        )
        return _Stop(3)

    if verdict == VERDICT_BLOCKED:
        planned.state.status = BLOCKED
        save(planned.directory, planned.state)
        print("review is Blocked; findings recorded but not published.", file=sys.stderr)
        return _Stop(3)

    if not parsed:
        if verdict != APPROVE:
            planned.state.status = BLOCKED
            save(planned.directory, planned.state)
            print(
                "verdict requires changes but no findings could be extracted; "
                "failing closed without publishing.",
                file=sys.stderr,
            )
            return _Stop(3)
        planned.state.status = SUCCEEDED
        planned.state.pr["verdict"] = verdict
        planned.state.pr[PR_FOLLOWUPS] = False
        save(planned.directory, planned.state)
        print("review approved with no findings; nothing to publish")
        return _Stop(0)

    if problems:
        planned.state.status = BLOCKED
        save(planned.directory, planned.state)
        print(
            "could not build a findings manifest (failing closed without publishing):",
            file=sys.stderr,
        )
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return _Stop(3)

    return None


def _phase_publish(
    *, pr: int, preflight: _Preflight, planned: _Planned, reviewed: _Reviewed
) -> int:
    """Run the between stages, R2 and the after-R2 stages, then report success (§8.3).

    The between stages run after the verdict/artifacts and before R2; R2's ``extra`` is the
    registry-rendered manifest pointer (E4.3) and is never rebuilt here. A failed stage is
    recorded ``FAILED`` with exit 1, and R2's postcondition (attached in the plan phase)
    makes a publisher that published nothing fail rather than be recorded as published.
    Only the publish path writes ``review.json`` and the ``pr`` record's publish fields
    (``parent_issue``/``child_issues``/``summary_comment`` plus ``followups_published =
    True``), and the after-R2 stages run only after that publish.
    """
    for spec in planned.between:
        if not _run_spec(spec, preflight=preflight, planned=planned):
            return 1

    _clear_publish_report(planned)
    rec2 = run_stage(
        planned.r2,
        repo_root=preflight.repo.root,
        toolkit_root=planned.toolkit_root,
        runs_root=planned.runs_root,
        state=planned.state,
        logger=planned.logger,
        agents=preflight.agents,
        config=preflight.config,
    )
    print_stage(rec2, repo_root=preflight.repo.root)
    if rec2.status != SUCCEEDED:
        print(f"stage {R2} failed: {rec2.error}", file=sys.stderr)
        planned.state.status = FAILED
        save(planned.directory, planned.state)
        return 1

    published = _published(planned, rec2)
    planned.state.pr.update(
        {
            "verdict": reviewed.verdict,
            PR_FOLLOWUPS: True,
            "parent_issue": published["parent_issue"],
            "child_issues": published["child_issues"],
            "summary_comment": published["summary_comment"],
        }
    )
    planned.state.status = SUCCEEDED
    save(planned.directory, planned.state)
    (planned.directory / "artifacts" / "review.json").write_text(
        json.dumps(
            {
                "pr": pr,
                "verdict": reviewed.verdict,
                "parent_issue": published["parent_issue"],
                "child_issues": published["child_issues"],
                "summary_comment": published["summary_comment"],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    for spec in planned.after_r2:
        if not _run_spec(spec, preflight=preflight, planned=planned):
            return 1

    parent = published["parent_issue"]
    print("review complete; follow-up issues published")
    if isinstance(parent, dict) and parent.get("url"):
        print(f"parent: {parent['url']}")
    print("human action: decide each open pending child on GitHub before `aidw fix`.")
    return 0


def _clear_publish_report(planned: _Planned) -> None:
    """Drop any earlier attempt's report, so R2 can only be read back from its own write (Z101).

    A resumed or re-run publish phase shares one run directory; leaving the previous attempt's
    file in place would record that attempt's children as this one's.
    """
    github.publish_report_path(
        planned.directory / "artifacts", planned.manifest_path
    ).unlink(missing_ok=True)


def _published(planned: _Planned, record) -> dict[str, object]:
    """What R2 published: the publisher's own report, else its agent's final message (Z101).

    Scraping the message is what recorded a real publish — parent #18 and children #19–#22 — as
    ``parent_issue: null, child_issues: {}``, because the agent reported the publisher's lines
    inside a Markdown table. The transcript stays the fallback for a publisher out of an older
    checkout, which writes no report (`docs/specs/08-decisions.md` §17 Z100(e)).
    """
    return github.published_issues(
        planned.directory / "artifacts", planned.manifest_path, _read_out(record) or ""
    )


def _run_spec(spec: StageSpec, *, preflight: _Preflight, planned: _Planned) -> bool:
    """Run one repo-added stage; on failure mark the run failed and return ``False``.

    The repo-added stages share this, so their failure contract is the core stages': the
    stage's error on stderr, ``state.status = FAILED``, the same exit 1. ``R1``/``R2`` keep
    their own handling because their records are read. ``run_stage`` is called by its
    module-global name on purpose: the suite monkeypatches ``review.run_stage``, so a
    qualified or aliased call would run a real stage in tests.
    """
    record = run_stage(
        spec,
        repo_root=preflight.repo.root,
        toolkit_root=planned.toolkit_root,
        runs_root=planned.runs_root,
        state=planned.state,
        logger=planned.logger,
        agents=preflight.agents,
        config=preflight.config,
    )
    print_stage(record, repo_root=preflight.repo.root)
    if record.status != SUCCEEDED:
        print(f"stage {spec.name} failed: {record.error}", file=sys.stderr)
        planned.state.status = FAILED
        save(planned.directory, planned.state)
        return False
    return True
