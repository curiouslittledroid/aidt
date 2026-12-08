"""``aidw approve-followups`` — record approval decisions for a PR's review follow-ups.

```
preflight (PR exists; `gh` available)
  ◇  approve-followups   show the open children and confirm
  →  approve-review-followups   agent review-approver
  →  … repo-added stages, in the declared list's order (E4.5b)
```

This extracts the approval step that ``aidw fix`` performs at its entry, so a human can
apply the GitHub decision without starting the whole fix loop. The prompt itself is
``prompts/approve-review-followups.md``; all GitHub writes are performed by the
bundled ``review_followup.py`` script the prompt invokes (docs/specs/06-configuration.md §13).

The run lock (``aidw.lock``, EXTRACTION.md §3.2/§3.10) is keyed on ``repo.root``. Unlike
``implement``/``fix`` this workflow resolves no worktree, so its key is the invocation
worktree by design: two concurrent approvals started in the same tree refuse (exit 4,
before any run state), while approvals started in different worktrees both proceed.

The body is the 06-M1.5 phase pipeline (docs/specs/08-decisions.md §17 Z23(a)): :func:`run` sequences five
module-level phases — preflight, lock, plan, execute, record — each carrying its own
refusals, its own output and its own docstring, and the driver owns only the early-exit
decision and the lock's ``finally``. The decomposition is behaviour-preserving: every exit
code, printed byte, gate and recorded ``state.json``/``run.log`` shape is unchanged.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from aidw import __version__, git, github, lock
from aidw.config import AgentConfig
from aidw.gates import decide
from aidw.log import NullLogger, RunLogger
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.report import final_status_line, print_stage
from aidw.runner import StageSpec, plan_stages, run_stage
from aidw.state import (
    BLOCKED,
    FAILED,
    SUCCEEDED,
    GateRecord,
    RunState,
    create_run,
    PLANNED_RUN_DIR_TEXT,
    planned_run,
    run_dir,
    save,
    utcnow_iso,
)
from aidw.target_config import ResolvedConfig, config_identity
from aidw.workflows.ladder import run_preflight

GATE = "approve-followups"
STAGE = "approve-review-followups"
PROMPT = "approve-review-followups.md"
AGENT = "review-approver"


def _planned_stage(*, pr: int, config, aidt: Path, repo: Path) -> list[StageSpec]:
    """The approve plan — every stage, in declared order — from the registry (E4.3/E4.5b).

    §8.5 fixes one core stage (A1); a declared list may add repo-added stages anywhere, so
    the plan is returned whole and A1 is located **by id**, never by position: only A1
    carries the approval postcondition, and a repo-added stage runs without it.

    The postcondition stays workflow-side: only this module knows how to verify that the
    approvals were actually applied, so it is attached to the planned spec rather than
    being stage data the registry would have to carry. The gate itself is decided in
    :func:`_phase_execute` before any stage, so a repo-added stage never gates the approval.

    ``config`` is the one already-resolved config for this run: it plans the stages and it
    is the handoff the approval postcondition passes on (E6.1), so ``verify_approvals``
    re-reads the same markers aidw resolved rather than the frozen fallbacks.
    """
    plan = plan_stages(
        "approve",
        config=config,
        toolkit_root=aidt,
        target_root=repo,
        pr=pr,
    )
    return [
        replace(
            spec,
            verify=lambda: github.verify_approvals(aidt, repo, pr, config=config),
        )
        if spec.id == "A1"
        else spec
        for spec in plan
    ]


def _selection_summary(selection: github.ScriptResult) -> str:
    payload = github.parse_json_output(selection.stdout) or {}
    selected = payload.get("selected") or {}
    lines = ["Review follow-ups for this PR"]
    if selected:
        lines.append(
            f"  next approved child: #{selected.get('number')} "
            f"{selected.get('title')} ({selected.get('priority')})"
        )
    else:
        lines.append("  no approved child available")
    lines.append(
        f"  children inspected: {payload.get('childrenInspected', '?')} "
        f"of {payload.get('totalChildren', '?')}"
    )
    for skipped in list(payload.get("skipped", []))[:10]:
        lines.append(
            f"  skip #{skipped.get('number')} [{skipped.get('reason')}] "
            f"{skipped.get('title')}"
        )
    lines.append("")
    lines.append(
        "Approving runs /approve-review-followups, which applies `approve-fix` to every "
        "open child and removes `decision-pending`."
    )
    return "\n".join(lines)


@dataclass(frozen=True)
class _Stop:
    """An early-exit marker: the phase stopped the run, and ``run`` returns ``code``.

    Z23(a)'s "small result or an early-exit marker": the phase decides *why* it stopped and
    performs the writes that exit owns (a gate record, a ``BLOCKED``/``FAILED`` status); the
    driver only decides to return. ``code`` is the docs/specs/04-workflows.md §8.5 exit code.
    """

    code: int


@dataclass(frozen=True)
class _Preflight:
    """What the preflight phase resolved for the rest of the run (docs/specs/04-workflows.md §8.5, docs/specs/06-configuration.md §12.1)."""

    config: ResolvedConfig
    agents: Mapping[str, AgentConfig]
    #: The ``gh pr view`` payload on a real run; empty on a dry run, which reads no PR.
    pr_info: dict


@dataclass(frozen=True)
class _Locked:
    """The held run lock — released by ``run``'s ``finally`` — and the branch to record."""

    run_lock: lock.RunLock
    branch: str | None


@dataclass(frozen=True)
class _Planned:
    """The run record this invocation writes, and where its stages and gate go."""

    state: RunState
    logger: RunLogger | NullLogger
    directory: Path


def run(
    *,
    pr: int,
    repo: TargetRepo,
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
    approve_all: bool = False,
    skip_gates: list[str] | None = None,
    deny_gates: list[str] | None = None,
    gate_default: str | None = None,
    strict: bool = False,
    dry_run: bool = False,
    stream: bool = False,
) -> int:
    """Approve the PR's review follow-ups — the §8.5 phase pipeline, sequenced.

    The driver owns two things only: sequencing the five phases and acting on an
    early-exit marker (docs/specs/08-decisions.md §17 Z23(a), 06-M1.5). Every refusal's text and code, the
    gate, the recorded state and all output live in the phase that raises them.
    """
    preflight = _phase_preflight(pr=pr, repo=repo, aidt=aidt, strict=strict, dry_run=dry_run)
    if isinstance(preflight, _Stop):
        return preflight.code
    locked = _phase_lock(repo=repo, workspace=workspace)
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
            repo=repo,
            aidt=aidt,
            workspace=workspace,
            dry_run=dry_run,
            stream=stream,
            strict=strict,
            preflight=preflight,
            locked=locked,
        )
        if isinstance(planned, _Stop):
            return planned.code
        executed = _phase_execute(
            pr=pr,
            repo=repo,
            aidt=aidt,
            workspace=workspace,
            approve_all=approve_all,
            skip_gates=skip_gates,
            deny_gates=deny_gates,
            gate_default=gate_default,
            preflight=preflight,
            planned=planned,
        )
        if isinstance(executed, _Stop):
            return executed.code
        return _phase_record(planned)
    finally:
        locked.run_lock.release()
        if isinstance(planned, _Planned) and not dry_run:
            print(final_status_line(planned.state))


def _phase_preflight(
    *,
    pr: int,
    repo: TargetRepo,
    aidt: ToolkitPaths,
    strict: bool,
    dry_run: bool,
) -> _Preflight | _Stop:
    """Resolve the config, the agents and the PR this approval applies to (docs/specs/04-workflows.md §8.5).

    The shared preflight ladder (06-M1.4, Z23(b)) runs `aidw prompt`'s fail-closed refusals
    in their fixed order — config ERRORs and `check_compatibility`, a declared
    `workflows.approve.stages` list, `load_all` (with E4.6's global agent-config override),
    then the declared-stage settings — stderr + exit 2 before any run record and regardless
    of `--dry-run`. `validate_paths` stays prompt-only: an approve tree has no roadmap or
    build-results template to read. `approve` runs in the invoking worktree, so `repo.root`
    is the tree the override and the agents resolve against.

    §8.5's own preflight contract — "PR exists; `gh` available" — is real-run only and stays
    before the lock: a missing `gh` is exit 4, a missing PR exit 2, both with no run state.
    A dry run reads neither, so it plans the PR it was given and its child line degrades to
    ``unknown (`gh` not found)`` instead of refusing.
    """
    preflight = run_preflight(
        "approve",
        toolkit_root=aidt.root,
        repo_root=repo.root,
        toolkit_version=__version__,
        strict=strict,
    )
    if preflight.refusal is not None:
        print(preflight.refusal[1], file=sys.stderr)
        return _Stop(preflight.refusal[0])

    pr_info: dict = {}
    if not dry_run:
        if not github.gh_available():
            print("`gh` was not found on PATH.", file=sys.stderr)
            return _Stop(4)
        view = github.pr_view(repo.root, pr)
        if view is None:
            print(f"PR #{pr} was not found (or `gh` failed).", file=sys.stderr)
            return _Stop(2)
        pr_info = view
    return _Preflight(
        config=preflight.resolved_config,
        agents=preflight.agents,
        pr_info=pr_info,
    )


def _phase_lock(*, repo: TargetRepo, workspace: WorkspacePaths) -> _Locked | _Stop:
    """Take the one-run-per-worktree lock and read the branch ``create_run`` records.

    The key is the *resolved* worktree path -- ``repo.root``, the same value ``create_run``
    records as ``repo_root`` -- never the branch: a detached-HEAD worktree has no branch,
    and §3.2 says "keyed by worktree path". Acquired immediately before the plan phase
    creates the run record (the point where the key is final) and released by ``run``'s
    ``finally`` on every exit path, refusals and failures included, so the worktree cannot
    stay locked until process exit. It lives in the state root, never in a target repo or
    worktree (§3.1), and it is neither ``_STATE_LOCK`` (in-process, per ``state.json``
    write) nor ``--parallel`` (concurrent stages inside one run). A dry run acquires the
    same lock, so a peer run in this worktree is refused (exit 4, §19 item 8) before any
    plan output.

    ``git.current_branch`` is read here, after the gh/PR check and before the run record
    exists, so ``create_run`` keeps its ``branch=`` field on every path that gets that far.
    """
    branch = git.current_branch(repo.root)
    try:
        run_lock = lock.acquire(workspace.state_root, repo.root)
    except lock.LockHeldError as exc:
        print(str(exc), file=sys.stderr)
        return _Stop(4)
    return _Locked(run_lock=run_lock, branch=branch)


def _phase_plan(
    *,
    pr: int,
    repo: TargetRepo,
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
    dry_run: bool,
    stream: bool,
    strict: bool,
    preflight: _Preflight,
    locked: _Locked,
) -> _Planned | _Stop:
    """Create (or plan) the run record and print its header — and a dry run's whole plan.

    W1.2: a plan creates no run — `planned_run` is `create_run` under the never-saved
    PLANNED_RUN_ID (identical signature, no write) — and ``dry_run`` is the one flag that
    switches ``planned_run``/``NullLogger``/``<run dir>`` against
    ``create_run``/``RunLogger``/the real directory, so a dry run writes no ``runs/``
    directory and prints no ``run:`` line. A dry run that cannot read the selection still
    plans every stage and prints the gate line, then ends the run here with exit 0.
    """
    runs_root = workspace.state_root / "runs"
    config_schema_version, config_hash = config_identity(preflight.config)
    pr_url = preflight.pr_info.get("url")
    state = (planned_run if dry_run else create_run)(
        runs_root,
        repo.root,
        "approve",
        label=f"pr-{pr}",
        pr={"number": pr, **({"url": pr_url} if pr_url else {})},
        strict=strict,
        branch=locked.branch,
        # EXTRACTION.md §3.11 (E8.2): what produced this run, for after-the-fact
        # explanation. `exec` records the version only (it resolves no config).
        toolkit_version=__version__,
        config_schema_version=config_schema_version,
        config_hash=config_hash,
    )
    if dry_run:
        directory = Path(PLANNED_RUN_DIR_TEXT)
        logger = NullLogger(stream=stream)
    else:
        directory = run_dir(runs_root, state.run_id)
        logger = RunLogger(directory, stream=stream)
        print(f"run:    {state.run_id}")
    print(f"pr:     #{pr}" + (f" {pr_url}" if pr_url else ""))

    if not dry_run:
        return _Planned(state=state, logger=logger, directory=directory)

    _print_dry_run_preview(
        pr=pr,
        repo=repo,
        aidt=aidt,
        preflight=preflight,
        runs_root=runs_root,
        state=state,
        logger=logger,
    )
    return _Stop(0)


def _print_dry_run_preview(
    *,
    pr: int,
    repo: TargetRepo,
    aidt: ToolkitPaths,
    preflight: _Preflight,
    runs_root: Path,
    state: RunState,
    logger: RunLogger | NullLogger,
) -> None:
    """Print a dry run's child selection, planned stage lines and gate line (W1.2, §9.4).

    The selection is the same read-only script a real run makes; with no ``gh`` it degrades
    to ``unknown`` and any non-zero selection is a stderr warning only — a plan that cannot
    read the PR still plans its stages.
    """
    if github.gh_available():
        selection = github.select_followups(aidt.root, repo.root, pr, config=preflight.config)
        payload = github.parse_json_output(selection.stdout) or {}
        if selection.exit_code == github.EXIT_NONE_AVAILABLE:
            print("child:  none available")
        elif selection.exit_code == github.EXIT_OK:
            selected = payload.get("selected") or {}
            print(
                f"child:  #{selected.get('number')} {selected.get('title')} "
                f"({selected.get('priority')})"
            )
            print(
                f"children: {payload.get('childrenInspected')} inspected "
                f"of {payload.get('totalChildren')}"
            )
        else:
            print(
                f"select failed (exit {selection.exit_code}): "
                f"{selection.stderr.strip()[:200]}",
                file=sys.stderr,
            )
    else:
        print("child:  unknown (`gh` not found)")
    for spec in _planned_stage(
        pr=pr,
        config=preflight.config,
        aidt=aidt.root,
        repo=repo.root,
    ):
        record = run_stage(
            spec,
            repo_root=repo.root,
            toolkit_root=aidt.root,
            runs_root=runs_root,
            state=state,
            logger=logger,
            agents=preflight.agents,
            dry_run=True,
            config=preflight.config,
        )
        print(
            f"{record.name} [{record.status}] (planned) "
            f"agent={record.agent} model={record.model}"
        )
    print(f"gate (planned): {GATE}")
    print("dry-run complete; Pi not invoked, no GitHub state written")


def _phase_execute(
    *,
    pr: int,
    repo: TargetRepo,
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
    approve_all: bool,
    skip_gates: list[str] | None,
    deny_gates: list[str] | None,
    gate_default: str | None,
    preflight: _Preflight,
    planned: _Planned,
) -> _Stop | None:
    """Decide the approval gate, record it, and run the plan in declared order (docs/specs/04-workflows.md §8.5).

    `decide` and `run_stage` are called by their module-global names on purpose: the tests
    monkeypatch ``approve.run_stage``/``approve.decide``, so a qualified or aliased call
    would run a real stage in the suite — the one seam this module must keep. The gate is
    decided before any stage, so a repo-added stage never gates the approval; a denial is
    recorded ``BLOCKED`` and returns exit 3 with nothing run. ``None`` (approved, every
    stage succeeded) tells the driver to sequence the record phase.
    """
    skip = set(skip_gates or [])
    deny = set(deny_gates or [])
    selection = github.select_followups(
        aidt.root, repo.root, pr, config=preflight.config
    )
    outcome = decide(
        GATE,
        _selection_summary(selection),
        approve_all=approve_all,
        skip=skip,
        deny=deny,
        gate_default=gate_default,
    )
    planned.state.record_gate(
        GateRecord(
            name=GATE,
            decision=outcome.decision,
            mechanism=outcome.mechanism,
            at=utcnow_iso(),
        )
    )
    save(planned.directory, planned.state)
    print(f"gate:   {GATE} [{outcome.mechanism}]")
    if not outcome.approved:
        planned.state.status = BLOCKED
        save(planned.directory, planned.state)
        print(
            f"gate {GATE} denied ({outcome.mechanism}); stopping.",
            file=sys.stderr,
        )
        return _Stop(3)
    return _run_planned_stages(
        pr=pr,
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        preflight=preflight,
        planned=planned,
    )


def _run_planned_stages(
    *,
    pr: int,
    repo: TargetRepo,
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
    preflight: _Preflight,
    planned: _Planned,
) -> _Stop | None:
    """Run every planned stage in its declared position; ``_Stop(1)`` on the first failure.

    A1 runs in its declared position: a repo-added stage declared before it runs before it
    and before the approval verification, one declared after it runs after, and only A1
    carries the postcondition. The plan is re-derived here through :func:`_planned_stage`
    rather than shared with the dry-run path, because that postcondition is attached per
    call (E4.5b). A failed stage is recorded ``FAILED`` before the driver returns.
    """
    runs_root = workspace.state_root / "runs"
    for spec in _planned_stage(
        pr=pr,
        config=preflight.config,
        aidt=aidt.root,
        repo=repo.root,
    ):
        record = run_stage(
            spec,
            repo_root=repo.root,
            toolkit_root=aidt.root,
            runs_root=runs_root,
            state=planned.state,
            logger=planned.logger,
            agents=preflight.agents,
            config=preflight.config,
        )
        print_stage(record, repo_root=repo.root)
        if record.status != SUCCEEDED:
            planned.state.status = FAILED
            save(planned.directory, planned.state)
            print(f"stage {spec.name} failed: {record.error}", file=sys.stderr)
            return _Stop(1)
    return None


def _phase_record(planned: _Planned) -> int:
    """Record the terminal success state and report completion (docs/specs/04-workflows.md §8.5)."""
    planned.state.status = SUCCEEDED
    save(planned.directory, planned.state)
    print("approve-followups complete")
    return 0
