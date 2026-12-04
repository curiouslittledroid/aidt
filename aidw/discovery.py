"""Repo-state discovery for the chain layer's built-in tokens (07-C4.3; design §8.6).

``docs/chain-contract.md`` §5.4's five built-in tokens are values the toolkit resolves from
repo state — the task branch's worktree, a PR head's local worktree, the PR number an
earlier ``implement`` run recorded, the task prompt read **inside** the task worktree, and
decision I2's follow-up predicate. This module is that discovery, deliberately beside
:mod:`aidw.git` and :mod:`aidw.github` rather than inside the engine (Req 7) and never in
:mod:`aidw.chain_registry`, whose purity and pinned import set stay exactly as they are
(Z51 (b)).

Three rules shape it:

* **One branch→PR derivation.** Every built-in resolves against the task branch
  ``implement.derive_branch_name(repo.branch_pattern, phase=…, task=…)`` — the *one*
  formatter ``prompt`` and ``implement`` use, never a second spelling (Z53 (b)) — and
  :func:`recorded_pr_number` is the one place a branch becomes a recorded PR number.
  Tokens are atomic and never composed (§5.1), so ``pr_worktree`` and ``review_followups``
  derive the PR number here instead of reading a ``pr_number`` token.
* **Absence is reported, never returned as ``None``.** Every function raises
  :class:`DiscoveryError` carrying the operator-facing reason, so §10's single code for "a
  well-formed token whose value is absent or unresolvable" — exit 4 — is decided by the
  engine and the reason survives into its message. A ``KeyError`` over a chain that
  declares no ``phase``/``task`` input (§4.1: legal) would be a traceback outside §10's
  closed exit-code set.
* **Read-only.** ``gh`` is called exactly once, only by :func:`pr_worktree` (design §13:
  read-only, structured JSON), and every helper here never writes repo state — the chain
  record is :mod:`aidw.state`'s.

``aidw/workflows/run.py``'s four inline helpers (:func:`find_task_prompt`,
:func:`resolved_task_prompt`, :func:`find_pr_number`,
:func:`review_published_followups`) are rehomed here so that 07-C7.1 deletes one copy
rather than re-deriving the rules; ``run.py`` itself stays byte-identical until then (no
workflow ``run()`` signature, gate or preflight changes).
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from aidw import git, github, state
from aidw.paths import TargetRepo, WorkspacePaths
from aidw.workflows import implement as implement_workflow
from aidw.workflows import review as review_workflow

#: ``docs/task-prompts/`` — where the prompt stage writes ``<phase>-<task>*-prompt.md``.
TASK_PROMPTS_SUBDIR: tuple[str, ...] = ("docs", "task-prompts")

#: §4.1's two reserved input names: the built-ins' branch source (Z53 (b)). A chain may
#: legally declare neither (§4.1), which is why the derivation fail-closes instead of
#: indexing into the mapping.
PHASE_INPUT = "phase"
TASK_INPUT = "task"

#: The workflow and state keys the PR/follow-up discovery reads (design §9.2).
IMPLEMENT_WORKFLOW = "implement"
REVIEW_WORKFLOW = "review"
PR_NUMBER_KEY = "number"
PR_BRANCH_KEY = "branch"

#: ``review``'s ``state.pr`` key for decision I2 (the constant itself lives in ``review``).
PR_FOLLOWUPS = review_workflow.PR_FOLLOWUPS


class DiscoveryError(ValueError):
    """Repo state a built-in token names is absent or unresolvable (§5.4, §10's exit 4).

    Carries the operator-facing ``reason``; the engine renders it as exit 4 naming the
    step, the token and this text. Never raised for a malformed token — that is exit 2 at
    load, and the two codes are never collapsed (§5.2).
    """

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


# --------------------------------------------------------------------------- #
# Run state and the task prompt (the legacy helpers, rehomed)
# --------------------------------------------------------------------------- #


def runs_root(workspace: WorkspacePaths) -> Path:
    """``<state root>/<repo-slug>/runs`` — the one place a run record is discovered (§9.1)."""
    return workspace.state_root / "runs"


def find_task_prompt(root: Path, phase: str, task: str) -> Path | None:
    """Newest ``docs/task-prompts/<phase>-<task>*.md`` (the author may not use ``-prompt``).

    ``root`` is the tree to read: the **task worktree** for the ``task_prompt`` token (§5.4
    is explicit that the control worktree is never read), and ``run.py`` passes the control
    root for its dry run, which is why the root is a parameter rather than a constant.
    """
    directory = root.joinpath(*TASK_PROMPTS_SUBDIR)
    if not directory.is_dir():
        return None
    candidates = sorted(
        directory.glob(f"{phase}-{task}*.md"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


def resolved_task_prompt(
    root: Path, phase: str, task: str, *, dry_run: bool
) -> Path | None:
    """The prompt path ``implement`` should consume, or ``None`` when none was produced.

    ``run.py``'s dry-run fallback: a plan never writes the prompt, so it keeps the
    conventional path (the same contract ``prompt --dry-run`` prints) rather than scanning
    for a file that cannot exist yet. The ``task_prompt`` **token** does not use this — a
    dry run renders it ``unknown (dry-run)`` (§5.4, §11) — but the rule is rehomed here so
    07-C7.1 deletes one copy instead of two spellings.
    """
    if dry_run:
        return root.joinpath(*TASK_PROMPTS_SUBDIR, f"{phase}-{task}-prompt.md")
    return find_task_prompt(root, phase, task)


def find_pr_number(runs_root: Path, branch: str | None) -> int | None:
    """The PR number the newest ``implement`` run recorded for ``branch``.

    ``implement``'s ``/pr`` stage writes ``pr.number`` into its ``state.json`` when it
    parses the PR URL (``implement._record_pr``); this re-reads that instead of asking
    ``gh`` for the branch's PR, so the chain adds no new GitHub call and works even when
    the PR was opened moments ago. Newest first: ``list_runs`` is directory-sorted and a
    run id begins with its UTC stamp. A non-``int``, a ``bool`` or a non-positive value is
    not a PR number, so a record that stores something else is skipped rather than
    reported.
    """
    if not branch:
        return None
    matches = [
        run
        for run in state.list_runs(runs_root)
        if run.workflow == IMPLEMENT_WORKFLOW and run.git.get(PR_BRANCH_KEY) == branch
    ]
    for run in reversed(matches):
        number = run.pr.get(PR_NUMBER_KEY)
        if isinstance(number, int) and not isinstance(number, bool) and number > 0:
            return number
    return None


def review_published_followups(runs_root: Path, pr: int) -> bool | None:
    """Whether any ``review`` run of ``pr`` published review follow-ups (decision I2).

    ``review`` records ``pr.followups_published`` in its run state on both successful
    exits, so the chain re-reads the state it just wrote instead of asking ``gh`` a second
    time. ``True`` as soon as one review of this PR published a parent issue (an earlier
    round's follow-ups outlive a later "nothing to publish" review). ``False`` when the
    only recorded outcome is "nothing to publish". ``None`` when no review run of this PR
    is on disk — an **absence**, which decision I2 keeps as the pre-I2 behaviour of running
    ``fix`` and which :func:`review_followups` turns into the token's ``True`` (Z53 (c)).
    """
    recorded = [
        run.pr.get(PR_FOLLOWUPS)
        for run in state.list_runs(runs_root)
        if run.workflow == REVIEW_WORKFLOW and run.pr.get(PR_NUMBER_KEY) == pr
    ]
    flags = [value for value in recorded if isinstance(value, bool)]
    if not flags:
        return None
    return any(flags)


# --------------------------------------------------------------------------- #
# The branch→PR derivation every built-in shares (Req 3, Req 4)
# --------------------------------------------------------------------------- #


def branch_name(repo: TargetRepo, inputs: Mapping[str, Any]) -> str:
    """The task branch: ``repo.branch_pattern`` formatted from ``phase``/``task`` (§5.4).

    ``phase`` and ``task`` are §4.1's reserved ``string`` inputs and are the only names a
    built-in reads. A chain that declares neither is a legal chain (§4.1) that simply
    cannot use a built-in, so the missing input is reported (exit 4) instead of raising a
    ``KeyError`` — and a ``branch_pattern`` that is malformed yields ``None`` from the one
    formatter, which §10 classes as **unresolvable** (exit 4), never a load-time exit 2.
    """
    missing = [name for name in (PHASE_INPUT, TASK_INPUT) if name not in inputs]
    if missing:
        raise DiscoveryError(
            "the chain declares no `" + "`/`".join(missing) + "` input; a task branch is "
            "`repo.branch_pattern` formatted from the reserved `phase` and `task` string "
            "inputs (§4.1, §5.4)"
        )
    branch = implement_workflow.derive_branch_name(
        repo.branch_pattern,
        phase=str(inputs[PHASE_INPUT]),
        task=str(inputs[TASK_INPUT]),
    )
    if branch is None:
        raise DiscoveryError(
            f"`repo.branch_pattern` {repo.branch_pattern!r} is malformed: it must be a "
            'format string referencing both `{phase}` and `{task}` '
            '(e.g. "{phase}-{task}")'
        )
    return branch


def task_worktree(
    repo: TargetRepo, workspace: WorkspacePaths, inputs: Mapping[str, Any]
) -> Path:
    """The task branch's worktree, or exit 4 with the copy-pasteable ``git worktree add``.

    The command is ``implement.worktree_add_command``'s — the same line §3.2's per-task
    worktree command prints — so the reason is actionable without a second spelling of it.
    """
    branch = branch_name(repo, inputs)
    worktree = git.worktree_for_branch(repo.root, branch)
    if worktree is None:
        command = implement_workflow.worktree_add_command(
            workspace, branch, repo.base_branch
        )
        raise DiscoveryError(
            f"no worktree for branch `{branch}`; create it first: {command}"
        )
    return worktree


def task_prompt(
    repo: TargetRepo, workspace: WorkspacePaths, inputs: Mapping[str, Any]
) -> Path:
    """The newest task prompt **inside the task worktree** (§5.4), or exit 4 when absent.

    Read inside the task worktree, never the control worktree: the prompt is committed on
    the task branch by ``prompt``, and a control-worktree scan would happily find a prompt
    the task branch does not have. A missing worktree is the same unmet token — there is
    nothing to read inside it — so its reason is :func:`task_worktree`'s.
    """
    worktree = task_worktree(repo, workspace, inputs)
    phase, task = str(inputs[PHASE_INPUT]), str(inputs[TASK_INPUT])
    prompt = find_task_prompt(worktree, phase, task)
    if prompt is None:
        raise DiscoveryError(
            f"no `docs/task-prompts/{phase}-{task}*.md` inside the task worktree "
            f"`{worktree}`"
        )
    return prompt


def recorded_pr_number(
    repo: TargetRepo, workspace: WorkspacePaths, inputs: Mapping[str, Any]
) -> int:
    """The derived branch's newest recorded PR number, or exit 4 naming the missing PR.

    The one derivation behind ``pr_number``, ``pr_worktree`` and ``review_followups``.
    ``pr_number`` is read from run state, **never** a ``gh`` query (§5.4), so the "no
    recorded PR" case is decided before any network call: it is the first run of any chain,
    whose ``implement`` has not opened a PR yet, and all three PR-derived built-ins are
    unmet for it.
    """
    branch = branch_name(repo, inputs)
    number = find_pr_number(runs_root(workspace), branch)
    if number is None:
        raise DiscoveryError(
            f"no `implement` run recorded a PR number for branch `{branch}` "
            "(the PR number is read from run state, never `gh`)"
        )
    return number


def pr_worktree(
    repo: TargetRepo, workspace: WorkspacePaths, inputs: Mapping[str, Any]
) -> Path:
    """The PR head's local worktree, costing exactly one ``gh pr view`` (§5.4).

    The recorded PR number is derived first, so a chain with no recorded PR never reaches
    the network. A failed ``gh`` call, a payload without a head branch, and a head branch
    with no local worktree are all the same unmet token (exit 4). A ``--dry-run`` never
    calls this — the engine renders the token ``unknown (dry-run)`` before resolving it
    (§5.4, §11).
    """
    number = recorded_pr_number(repo, workspace, inputs)
    payload = github.pr_view(repo.root, number)
    if payload is None:
        raise DiscoveryError(
            f"`gh pr view {number}` failed, so PR #{number}'s head branch is unknown"
        )
    head = payload.get("headRefName")
    if not isinstance(head, str) or not head:
        raise DiscoveryError(f"`gh pr view {number}` reported no head branch")
    worktree = git.worktree_for_branch(repo.root, head)
    if worktree is None:
        raise DiscoveryError(
            f"PR #{number}'s head branch `{head}` has no local worktree"
        )
    return worktree


def review_followups(
    repo: TargetRepo, workspace: WorkspacePaths, inputs: Mapping[str, Any]
) -> bool:
    """Decision I2's predicate as §5.4's ``bool`` token: did **any** review publish?

    ``True`` when no ``review`` run of the derived PR is recorded — I2's pre-I2 fallback
    (an absent record keeps running ``fix``), which is exactly why
    :func:`review_published_followups`'s ``None`` is not returned here verbatim (Z53 (c)).
    ``False`` when a run recorded ``followups_published: false`` and none recorded ``true``.

    With **no** derived PR number there is no PR to match, so the token is exit 4 naming
    the missing recorded PR rather than a literal ``None`` comparison over review runs'
    ``state.pr`` — that comparison would match every run that recorded no ``number`` at all.
    """
    number = recorded_pr_number(repo, workspace, inputs)
    published = review_published_followups(runs_root(workspace), number)
    return True if published is None else published
