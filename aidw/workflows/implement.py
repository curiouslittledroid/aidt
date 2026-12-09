"""``aidw implement`` — implement a task prompt and open the PR (docs/specs/04-workflows.md §8.2).

Stage order follows the registry (``aidw/stage_registry.py``; the focused stages run serially,
leaving the working tree uncommitted; ``/pr`` is the single owner of the delivery step):

```
I1 impliment-task                 agent implementer (session shared)
I2 test                           agent tester      (fresh)
I3 update-traceability            agent implementer (session shared)
I4 update-architecture            agent implementer (session shared)
I5 record-implementation-results  agent recorder    (fresh)  SYNC POINT
I8 summarize-implementation-results agent recorder  (fresh)  read-only summary
I9 write-integration-test-guide   agent recorder    (fresh)  human-run guide, runs nothing
I7 update-roadmap                 agent recorder    (fresh)  one checkbox, verified
◇  approve-implementation-pr
I6 pr                             agent pr-publisher (fresh)
…  any repo-added stages the repo declared before / after I6 (E4.5b)
```

``--parallel`` runs the target config's ``workflows.implement.parallel_groups``
(EXTRACTION.md §3.4/§3.5, R11): each group's members run concurrently at the position of
the group's earliest member, every non-member keeps registry order, and the registry
default is the one pair known to be safe — ``I2 test`` and ``I4 update-architecture``,
which touch disjoint trees. Without ``--parallel``, or with a declared
``parallel_groups: []``, every stage runs serially. The effective groups are validated in
the preflight (§3.5: every member exists and is not ordered against another member); an
invalid list is a config refusal (stderr + exit 2) before any run record or worktree.

I7 (H3.1) is the roadmap tick: a **core** stage that resolves its one entry itself, from the
configured ``paths.roadmap_dir``/``paths.roadmap_glob`` **after** the worktree locate (D15/D17;
the control root is the wrong tree for a chain invocation, design K1), and renders the entry's
own absolute file and its task id into the stage. A count other than exactly one refuses with
exit 2 before the stage runs, and the workflow re-reads the file afterwards: exactly the target
line may flip `- [ ]` -> `- [x]`, every other byte must be unchanged, and an already-`[x]` entry
is a successful no-op recorded as `tick: already`. The edit stays uncommitted — I6 commits it,
so the tick lands in the task's own PR.

Since H3.2 the tick is also **conditional on the run's own evidence**: I7's registry entry
carries `when=WHEN_EVIDENCE_GREEN`, and the workflow evaluates it itself, before
`run_stage` is ever invoked and on both dispatch paths (serial and a `--parallel` group
member). The condition is green iff the tree the tick edits has a content identity, at least
one recorded `gate_outcomes` row is for exactly that tree, and every such row passed —
computed with `aidw.verification.tree_identity`'s default base and with the four resolved
document write-targets as its `--ignore` scope, exactly as `aidw gate run` computed the
evidence it cites. Anything else (a red gate, no matching outcome, an identity that cannot
be computed) withholds the stage: it is recorded `skipped` with a reason naming the failing
gates or the absence, the roadmap file is never touched, the run's exit status is unchanged,
and no agent ever got the chance to make the claim. An already-`[x]` entry under green
evidence is still H3.1's successful no-op.

Since S1.1 `I3 update-traceability` is the first **path-scoped** stage: its registry entry
carries `when=WHEN_PATHS_CHANGED`, and a repo declares the paths it owns as the per-stage
`when_paths` list (repo-relative prefixes). The workflow evaluates the token in the same
two dispatch points as H3.2's evidence check and with the same change set I7 measures
(`git.changed_paths` against `BASE_DEFAULT` plus untracked paths, state root excluded);
when the change set touches none of the declared prefixes the stage is recorded `skipped`
with the prefixes in its reason and no agent is invoked. An **undeclared/empty**
`when_paths` is the toolkit default and means "unconditional" — today's behaviour — and an
unresolvable change set runs the stage rather than skipping it. The decision is
`paths_changed_reason` (pure); the I/O is `change_set_paths`.

Since 04-X3.1 (docs/specs/04-workflows.md §8.2, docs/specs/08-decisions.md §17 Z26) an explicit `--from <stage>` **wins over that stage's
own** `when=WHEN_PATHS_CHANGED`: `I4`'s registry default sits inside the directory the
stage writes, so a change set that needs those documents regenerated can never match it,
and the operator naming the stage is evidence the path heuristic cannot have. The override
is scoped to this token alone — I7's `WHEN_EVIDENCE_GREEN` tick stays fail-closed — and only
the named stage is forced: every other path-scoped stage still withholds per its own
`when_paths`. Both dispatch paths identify the named stage through the re-derived plan
index (`from_index`, E4.5b), and a forced stage short-circuits before the change set is
computed, so it pays none of `change_set_paths`'s git spawns.

X1.1 adds `I8` (docs/specs/04-workflows.md §8.2, docs/specs/08-decisions.md §17 Z3): a read-only narration of what `I5` recorded. It runs
no verification gate and re-runs no command — `I5` remains the single owner of the whole-repo
gate, so a second run here would double the run's most expensive step for no new evidence —
and it edits nothing but `<implementation_results_dir>/<branch>/summary.md`, uncommitted for
`I6`. Its five-section narrative structure lives in the prompt, not in config.

X1.2 adds `I9` (docs/specs/04-workflows.md §8.2, docs/specs/08-decisions.md §17 Z6): the integration-test **guide**, immediately after the
summary and before the tick. It reads the build results, the task prompt and the branch's
changed files through read-only `git`, and writes
`<implementation_results_dir>/<branch>/integration-test-guide.md` — the step-by-step procedure
a human follows to integration-test the change by hand. It **executes nothing**: no
integration test, no gate, no cloud, browser or deployed-stack command, so §1.3's
deployed-integration-tests non-goal still holds (AIDT writes the recipe, a human runs it).
Core and unconditional like `I8` (no `when=` token), serial between `I8` and `I7`, never in a
`parallel_group`, and its four-section structure and five per-scenario fields live in the
prompt, not in config.

Q1.1 adds the **I2 verdict gate** (docs/specs/04-workflows.md §8.2, docs/specs/08-decisions.md §17 Z10): a `test` stage that reports an
in-scope `Fail` exits 0 and stays `SUCCEEDED`, so its failure lives in the final *message*, not
in the stage status. The workflow parses a bare `Test verdict: Pass|Fail` declaration (plus, on
`Fail`, a following `Failing in-scope criteria:` line) from the recorded I2 `out.txt` with
:func:`_parse_test_verdict` — fenced blocks blanked and code-span/heading lines rejected, the
same prose-only discipline `aidw.verdict` records (M1/M3, docs/specs/09-risks-and-acceptance.md §18) — after the pre-PR stages
and **before** the `approve-implementation-pr` gate, so `I6 pr` never opens a PR for a failing
in-scope criterion. `Fail` and an unparseable verdict (including a missing or empty recorded
message) each stop the run `BLOCKED` with exit 3, mirroring `review.py`'s ambiguous verdict; a
`Pass` proceeds unchanged. `Unverified`, out-of-scope and pre-existing failures stay in the
tester's per-criterion report and never make the verdict `Fail`.

The nine stages are not hardcoded here since E4.3: ``run()`` builds them with
:func:`aidw.runner.plan_stages` over the ``aidw.stage_registry`` defaults, so the target
repo's per-stage ``prompt:`` overlay applies and the prompts resolve against the located
worktree (EXTRACTION.md §3.5, D2/D14). The shared preflight ladder
(:func:`aidw.workflows.ladder.run_preflight`, 06-M1.4/Z23(b)) runs first: the two
config refusals, the E4.4 parallel-group check, and a **declared**
``workflows.implement.stages`` list (E4.5a, D12/D13). Disabling, removing or reordering a
core stage is one ``ERROR`` per violation (stderr + exit 2, before any run record or
worktree), while a repo-optional ``enabled: false`` and a repo-added stage are accepted.

Branch setup is a Python stage: ``run()`` derives the branch/worktree name from
``repo.branch_pattern`` and **locates** the existing worktree (``git.worktree_for_branch``,
EXTRACTION.md §3.2) — ``aidw prompt`` (E2.5) is what creates it and commits the task
prompt inside it. When the worktree is missing, ``run()`` prints the exact ``worktree
add`` command and refuses (exit 4, docs/specs/06-configuration.md §14) without creating anything. The located
worktree is re-resolved into the target and agents so every stage runs in it. It no
longer refuses to run on ``main`` or on a branch that does not match the task id, but
still refuses when another implement run for the branch is marked ``running`` unless
``--resume``.

The run lock (``aidw.lock``, EXTRACTION.md §3.2/§3.10) is keyed on the **located
worktree path**, acquired immediately before the plan phase creates the run record and
released on every exit path (success, stage/gate failure, and the post-acquire refusals).
A live peer in the same worktree is refused with exit 4 and writes no run state.
``--dry-run`` creates no run (W1.2/Z14) but still acquires and releases the same lock, so
it holds and releases it on every exit path too.

The body is the 06-M1.7 phase pipeline (docs/specs/08-decisions.md §17 Z23(a)): :func:`run` sequences named
module-level phases — preflight, worktree locate, tick target, lock, plan, execute (with
the parallel dispatch, the serial loop, the tick's withhold/settle and the I2 verdict
gate), PR, post-PR stages and record — each carrying its own refusals, its own output and
its own docstring, and the driver owns only the early-exit decision and the lock's
``finally``. The decomposition is behaviour-preserving: every exit code, printed byte,
gate, ``state.json``/``run.log`` shape and dry-run plan line is unchanged, and the
``run_stage``/``load_all``/``decide``/``change_set_paths``/``_confirm_resume``
monkeypatch seams stay module globals because every phase calls them by that name.
"""

from __future__ import annotations

import json
import os
import re
import string
import sys
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, replace
from pathlib import Path

from aidw import __version__, git, lock, roadmap, verification
from aidw import stage_registry
from aidw.config import ERROR, WARNING, AgentConfig, format_issues, load_all
from aidw.gates import decide
from aidw.log import NullLogger, RunLogger
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.report import final_status_line, print_stage
from aidw.runner import StageSpec, plan_stages, record_skipped, run_stage
from aidw.state import (
    BLOCKED,
    FAILED,
    RUNNING,
    SUCCEEDED,
    GateOutcome,
    GateRecord,
    RunState,
    StageRecord,
    PLANNED_RUN_DIR_TEXT,
    create_run,
    list_runs,
    planned_run,
    resume_line,
    run_dir,
    save,
    utcnow_iso,
)
from aidw.target_config import (
    SOURCE_CONFIG,
    ResolvedConfig,
    agent_configs_override,
    config_identity,
)
from aidw.workflows.ladder import RUNG_CONFIG, run_preflight

GATE = "approve-implementation-pr"

#: The resolved §3.4 path of the config-driven parallel groups (R11/E4.4).
PARALLEL_GROUPS_PATH = "workflows.implement.parallel_groups"

#: The roadmap-tick stage's registry **name** (H3.1). Located by name, not id: a declared
#: stage list may carry repo-added stages, and the tick's postcondition attaches to this
#: stage wherever it was declared.
TICK_STAGE_NAME = "update-roadmap"

#: ``StageRecord.artifacts`` key carrying the tick outcome (H3.1 req 7; additive).
TICK_ARTIFACT_KEY = "tick"

#: The resolved §3.4 **document write-targets** whose edits are never evidence about the
#: tree the tick is judged against (H3.2 req 3). Every other stage of this workflow writes
#: into one of them, and the tick's own edit lands in ``roadmap_dir`` — so a tree identity
#: that included them would (a) differ from the ones ``aidw gate run`` recorded, because the
#: prompts pass the same scope as ``--ignore``, and (b) make the tick's own edit part of the
#: evidence checked against it. Prompt-fixed to the canonical scope ``prompts/pr.md`` and
#: ``prompts/record-implementation-results.md`` declare.
TICK_EVIDENCE_IGNORE_PATHS = (
    "paths.implementation_results_dir",
    "paths.architecture_dir",
    "paths.roadmap_dir",
)

#: Why a tick is withheld when the change set has no tree identity. ``tree_identity``
#: returns ``None`` for an unresolvable base branch or an over-budget change set, and
#: "cannot prove" is never "green" (E4.8 is cite-or-run, never assume).
TICK_NO_TREE_REASON = (
    "no evidence: the change set has no tree identity (the base branch could not be "
    "resolved, or the change set is over budget), so no recorded gate outcome can "
    "cite it"
)

#: ``03-E4.1-prompt.md`` → phase ``03``, task ``E4.1``, branch ``03-E4.1``.
_PROMPT_NAME = re.compile(
    r"^(?P<phase>[0-9]+(?:\.[0-9]+)?)-(?P<task>.+?)(?:-prompt)?\.md$"
)

_PR_URL = re.compile(r"https?://\S*/pull/(\d+)")

#: `state.pr` key I6's PR number is recorded under (docs/specs/05-run-state.md §9.2). :func:`_record_pr`
#: writes it from the stage's transcript and :func:`_phase_pr` re-reads it, because the stage's
#: exit 0 is not evidence that the PR exists: the publisher is told to stop instead of
#: committing when a gate is red, and a stop is still a successful Pi turn. The same key is
#: what :mod:`aidw.discovery` hands a chain's `pr_number` token, so an absent number is a
#: failed run, never a succeeded one that leaves the chain with nothing to resolve
#: (docs/specs/08-decisions.md §17 Z90).
PR_NUMBER_KEY = "number"


def worktree_add_command(
    workspace: WorkspacePaths, branch: str, base_branch: str
) -> str:
    """The copy-pasteable §3.2 per-task worktree command (E2.6 req 4).

    Prompt-fixed to §3.2's per-task command with ``base_branch`` substituted for the
    literal ``main``: ``-C`` points at the base-branch worktree, so the new worktree is
    linked off the configured base. ``workspace.workspace_root`` is absolute, so every
    path in the returned string is absolute and the line can be pasted as-is.
    """
    root = workspace.workspace_root
    return (
        f"git -C {root / base_branch} worktree add -b {branch} "
        f"{root / branch} {base_branch}"
    )


def resolve_prompt_argument(
    task_prompt_path: Path, control_root: Path, worktree_root: Path
) -> tuple[Path, str] | None:
    """Resolve a prompt-path argument inside the task worktree (E2.6 req 2; X3.2 req 3).

    Returns ``(prompt_path, prompt_rel)`` where ``prompt_rel`` is the repo-relative
    subpath used by I1 and I5, or ``None`` when an absolute argument lives inside
    neither the control root nor the worktree (a usage error). Three argument shapes:

    * relative — a repo-relative subpath, resolved against ``worktree_root`` (never the
      control root or the cwd);
    * absolute under the control root — re-based by its repo-relative subpath;
    * absolute under the worktree root — resolved as-is (what the chain hands over).

    Pure apart from ``Path.resolve`` on the arguments; no file existence check here
    (the caller owns the real-run-only ``is_file`` refusal).

    X3.2 req 3 shares this one rule rather than copying it: ``aidw implement``'s
    ``{phase} {epic} {task}`` id form derives a repo-relative path and lets this resolver
    place it, and ``aidw prompt --from-prompt`` resolves its supplied file through it
    against the **pure** planned worktree path — no locate, no ``add_worktree``, no lock.
    """
    raw = Path(task_prompt_path)
    if not raw.is_absolute():
        rel = Path(os.path.normpath(raw))
        candidate = (worktree_root / rel).resolve()
        try:
            candidate.relative_to(worktree_root.resolve())
        except ValueError:
            return None
        return candidate, rel.as_posix()
    resolved = raw.resolve()
    control = control_root.resolve()
    worktree = worktree_root.resolve()
    try:
        rel = resolved.relative_to(control)
    except ValueError:
        pass
    else:
        return (worktree / rel).resolve(), rel.as_posix()
    try:
        rel = resolved.relative_to(worktree)
    except ValueError:
        return None
    return resolved, rel.as_posix()


def parse_task_id(prompt_path: Path) -> tuple[str, str, str] | None:
    """Derive ``(phase, task, task_id)`` from a task-prompt filename.

    Pure: one argument, no I/O. The third element is the task id ``f"{phase}-{task}"``;
    the *branch* name is ``repo.branch_pattern`` applied to it by :func:`run`. Accepts the
    canonical ``<phase>-<task>-prompt.md`` and the bare ``<phase>-<task>.md`` an author
    model may produce. Returns ``None`` when the filename carries no task id.
    """
    match = _PROMPT_NAME.match(prompt_path.name)
    if not match:
        return None
    phase = match.group("phase")
    task = match.group("task")
    return phase, task, f"{phase}-{task}"


def _branch_pattern_fields(pattern: str) -> set[str]:
    """Top-level replacement field names referenced by ``pattern``.

    ``string.Formatter().parse`` lets :func:`derive_branch_name` check "mentions both
    ``phase`` and ``task``" without formatting, and never raises on an arbitrary
    placeholder (unlike ``str.format``, which would). ````phase.foo```` / ``task[0]``
    still reference ``phase`` / ``task``.
    """
    fields: set[str] = set()
    for _literal, field_name, _spec, _conversion in string.Formatter().parse(pattern):
        if field_name:
            fields.add(re.split(r"[.\[]", field_name, maxsplit=1)[0])
    return fields


def derive_branch_name(pattern: str, *, phase: str, task: str) -> str | None:
    """Apply ``repo.branch_pattern`` to a task id (EXTRACTION.md §3.4), or ``None``.

    ``None`` means the pattern is malformed — ``str.format`` cannot apply it (unknown
    placeholder, unbalanced braces) or it does not reference both ``phase`` and
    ``task`` (a constant/partial name would collide across tasks; §3.2 one branch, one
    worktree). The caller turns ``None`` into a usage error (exit 2) before any worktree
    or stage. Under the §3.4 default this reproduces the old names byte-for-byte.
    """
    try:
        fields = _branch_pattern_fields(pattern)
    except ValueError:
        # Unbalanced braces; ``str.format`` would raise the same.
        return None
    if not {"phase", "task"} <= fields:
        return None
    try:
        return pattern.format(phase=phase, task=task)
    except (KeyError, IndexError, ValueError):
        return None


@dataclass(frozen=True)
class TickEvidence:
    """The verdict on I7's ``WHEN_EVIDENCE_GREEN`` condition (H3.2 req 3).

    ``tree`` is the content-tree identity the condition was evaluated for, or ``None``
    when it could not be computed. ``reason`` is the human-readable explanation carried by
    a skipped stage; it is empty exactly when ``green`` is true, so a green verdict can
    never be paired with a reason somebody might print as one.
    """

    green: bool
    tree: str | None
    reason: str


def tick_evidence(
    outcomes: Sequence[GateOutcome], tree: str | None
) -> TickEvidence:
    """**The rule**: is the tick's tree covered by green evidence? (H3.2, docs/specs/04-workflows.md §8.2).

    Green iff (a) the tree has an identity, (b) at least one recorded gate outcome is for
    exactly that tree, and (c) **every** such outcome passed. Anything else withholds the
    tick, and the reason says which:

    * ``tree is None`` — no identity, so no outcome can cite it (a ``None`` identity is
      also what an unresolvable base branch and an over-budget change set produce);
    * no matching outcome — "no evidence" is not "green" (E4.8 is cite-or-run, never
      assume), and a run whose gates recorded nothing has nothing to cite;
    * any non-``passed`` outcome — the red gate the roadmap's E6.1 incident exists for,
      named per failing ``GateOutcome.key`` so one line says *which* gate said no.

    Outcomes recorded for a **different** tree are ignored in both directions: another
    tree's pass is not evidence for this one, and another tree's failure is not this run's
    verdict (docs/specs/05-run-state.md §9.2 — the identity is the whole point of recording it).

    Pure: no I/O, no mutation of ``outcomes``, and the returned value is a frozen value.
    """
    if tree is None:
        return TickEvidence(False, None, TICK_NO_TREE_REASON)
    matching = [outcome for outcome in outcomes if outcome.tree == tree]
    if not matching:
        return TickEvidence(
            False,
            tree,
            f"no evidence for tree {tree}: no gate outcome is recorded for it "
            "(cite-or-run, never assume)",
        )
    failing = [outcome for outcome in matching if not outcome.passed]
    if failing:
        # Every failing key, once, in recorded order: the operator must not have to guess
        # which gate said no, and two failures of one key are still one key to fix.
        keys = list(dict.fromkeys(outcome.key for outcome in failing))
        label = "gate" if len(keys) == 1 else "gates"
        return TickEvidence(
            False, tree, f"red {label} for tree {tree}: {', '.join(keys)}"
        )
    return TickEvidence(True, tree, "")


def tick_evidence_ignore(
    resolved_config: ResolvedConfig, repo_root: Path
) -> tuple[str, ...]:
    """The four resolved document write-targets as ``--ignore`` prefixes (H3.2 req 3).

    ``paths.*`` values are target-relative by default and may be absolute, while
    ``tree_identity``'s ``ignore`` (and ``aidw gate run``'s ``--ignore``) take
    **repo-relative** prefixes — so an absolute value inside the tree is re-based, and one
    outside the tree is dropped (it cannot be a prefix of any path in the tree).
    Canonicalisation is :func:`aidw.verification.normalise_ignore`, the same rule the gate
    CLI applies, so the identity computed here matches the one the gate recorded instead
    of a lookalike.
    """
    root = Path(repo_root).resolve()
    prefixes: list[str] = []
    for path in TICK_EVIDENCE_IGNORE_PATHS:
        value = resolved_config[path].value
        if not isinstance(value, str) or not value.strip():
            continue
        candidate = Path(value)
        if candidate.is_absolute():
            try:
                relative = candidate.resolve().relative_to(root)
            except ValueError:
                continue
            prefixes.append(relative.as_posix())
            continue
        text = os.path.normpath(value).replace(os.sep, "/")
        # ``.``/``..`` would ignore the whole repository; ``normalise_ignore`` refuses them
        # (that would make every tree identical), so a pathological config scope empties
        # rather than crashing the run — and an emptied scope only ever *withholds* a tick.
        if text in ("", ".", "..") or text.startswith("../"):
            continue
        prefixes.append(text)
    return verification.normalise_ignore(prefixes)


def roadmap_tick_evidence(
    state: RunState,
    *,
    repo_root: Path,
    exclude: Sequence[Path],
    ignore: Sequence[str],
) -> TickEvidence:
    """I7's condition: this run's recorded outcomes against the **current** tree (H3.2).

    The tree is recomputed the way ``aidw gate run`` computed the ones it recorded:
    :func:`aidw.verification.tree_identity` with its **default** ``base``
    (``verification.BASE_DEFAULT``). Never ``repo.base_branch``: the prompts pass no
    ``--base`` to ``aidw gate run``, so every recorded outcome is measured against the
    default, and a different base would match nothing and silently never tick.

    ``exclude`` is the run's state root (the gate CLI's own exclusion — the run's logs are
    not part of the change set) and ``ignore`` is :func:`tick_evidence_ignore`'s scope, so
    the recomputed identity equals the one the gate recorded rather than a lookalike that
    matches nothing.

    Reads the **in-memory** run state, which is where H0.1's merge-on-write has already
    folded in every outcome a stage's ``aidw gate run`` subprocess appended; a fresh
    ``state.load`` or a ``run.log`` parse would re-introduce exactly the boundary loss H0.1
    closed. I/O: one ``git`` change-set read plus the content hashes.
    """
    tree = verification.tree_identity(repo_root, exclude=exclude, ignore=ignore)
    return tick_evidence(state.gate_outcomes, tree)


def _declared_prefixes(declared: Sequence[str]) -> tuple[str, ...]:
    """The workflow's name for :func:`aidw.verification.declared_path_prefixes` (Z26).

    Relocated to ``aidw/verification.py`` when 04-X3.1 made the forced-vs-withhold
    decision a pure, importable rule; this shim keeps the workflow's own call sites and
    any direct caller of the old private name working unchanged.
    """
    return verification.declared_path_prefixes(declared)


def paths_changed_reason(
    changed: Sequence[str] | None,
    declared: Sequence[str],
    *,
    forced: bool = False,
) -> str | None:
    """**The rule**: withhold a ``WHEN_PATHS_CHANGED`` stage? (S1.1, docs/specs/04-workflows.md §8.2, Z26).

    The decision itself lives in :func:`aidw.verification.withhold_paths_reason` so it is
    importable and testable without a workflow (04-X3.1 req 4); this wrapper keeps the
    workflow-side name the run path and its tests already use. ``forced`` is the
    operator's ``--from`` override: it returns "run" before the change set is read, and it
    is scoped to this token only — ``WHEN_EVIDENCE_GREEN`` is never operator-forcible.
    Pure: no I/O, no mutation of either argument.
    """
    return verification.withhold_paths_reason(changed, declared, forced=forced)


def change_set_paths(
    repo_root: Path, *, exclude: Sequence[Path] = ()
) -> list[str] | None:
    """The change set I7's evidence already measures against (S1.1 req 6, docs/specs/04-workflows.md §8.2).

    ``git.changed_paths`` against :data:`aidw.verification.BASE_DEFAULT` — never
    ``repo.base_branch``: the prompts pass no ``--base`` to ``aidw gate run``, so a
    different base would silently always- or never-skip — plus every untracked path, with
    ``exclude`` removed exactly as :func:`aidw.verification.tree_identity` removes its own
    ``exclude`` (the run's state root: the run's logs are not a change a stage could have to
    trace). ``verification._relative_prefixes``/``_excluded`` are reused rather than
    restated, so this exclusion is the gate's own rule.

    ``None`` **only** when ``changed_paths`` could not resolve the base; an empty list is a
    real answer ("no changes") and does skip. I/O: three read-only ``git`` invocations.
    """
    changed = git.changed_paths(repo_root, verification.BASE_DEFAULT)
    if changed is None:
        return None
    prefixes = verification._relative_prefixes(repo_root, exclude)
    return sorted(
        path
        for path in (*changed, *git.untracked_paths(repo_root))
        if not verification._excluded(path, prefixes)
    )


def build_plan(
    *,
    aidt: Path,
    prompt_rel: str,
    branch: str,
    task_id: str,
    base_branch: str = "main",
    roadmap_file: str,
    checkbox_id: str,
) -> list[stage_registry.PlannedStage]:
    """The eight stages, in order, exactly as the registry expands them (compat wrapper).

    ``base_branch`` is I4's ``$2`` (``base_ref``): the architecture stage measures
    against the configured PR base, not a hardcoded ``main`` (EXTRACTION.md §3.4/R4).

    Since E4.3 this is a thin wrapper over :func:`aidw.stage_registry.expand`, kept for the
    one caller that needs only the stage **names** before the target config is resolved and
    the prompt located (``run``'s ``--from`` validation). It is deliberately *not* on the
    ``implement`` run path: ``run`` builds its stages with
    :func:`aidw.runner.plan_stages`, so a repo's ``prompt:`` override (D14) applies and the
    prompts resolve against the target repo rather than the toolkit unconditionally.
    ``aidt`` is accepted and unused now that the plan carries prompt *names*: keeping it
    keeps every existing call site (and its ``aidt=`` argument) working.

    ``roadmap_file``/``checkbox_id`` are I7's ``$1``/``$2`` (H3.1). ``expand`` renders every
    stage from one field mapping, so a field the mapping lacks raises ``StageFieldError`` on
    the first render; the pre-locate caller passes safe placeholders (see ``run``'s ``--from``
    validation), because it reads only the stage names (H3.1 req 6).
    """
    return list(
        stage_registry.expand(
            "implement",
            prompt_rel=prompt_rel,
            branch=branch,
            task_id=task_id,
            base_branch=base_branch,
            roadmap_file=roadmap_file,
            checkbox_id=checkbox_id,
        )
    )


def settle_roadmap_tick(
    record: StageRecord,
    *,
    checkbox_id: str,
    roadmap_file: Path,
    before: str,
    logger: RunLogger,
    state: RunState,
    directory: Path,
) -> None:
    """Verify I7's byte-exact postcondition and record which outcome happened (H3.1 req 7).

    The agent's exit 0 is not evidence the write happened (docs/specs/05-run-state.md §10, the O1 precedent), so
    the workflow re-reads the file the stage actually edited and applies
    :func:`aidw.roadmap.verify_checkbox_flip` — exactly the target line ``- [ ]`` ->
    ``- [x]``, every other byte unchanged; an already-``[x]`` file is a successful no-op.
    Everything else (a neighbour edit, a reflow, a vanished or duplicated entry, an
    unreadable file) marks the stage ``failed`` with the reason, which the caller's normal
    failure path then reports and stops on.

    The outcome is pinned observably without a transcript: ``artifacts["tick"]`` is
    ``flipped``/``already`` on the record and one ``run.log`` line names the checkbox and the
    outcome. ``already`` stays ``succeeded`` — ``skipped`` is H3.2's word for a tick
    withheld behind red gates — and ``error`` stays unset on both successful paths. The
    state is saved here because ``run_stage`` already published its own record before this
    workflow-owned check runs. Mutates only ``record`` (and the run state it persists).

    Shared with ``fix`` since H3.3: ``fix``'s post-loop tick runs the same ``I7`` stage and
    applies the same byte-exact rule, so the two workflows cannot disagree about what a
    legal flip is. ``implement`` calls it ``settle_tick``; ``fix`` calls the same function.
    """
    if record.exit_code not in (None, 0):
        record.status = FAILED
        record.error = (
            "roadmap tick stage exited non-zero "
            f"({record.exit_code}); postcondition cannot claim success"
        )
        logger.warn(f"stage {record.name}: {record.error}")
        save(directory, state)
        return

    try:
        after = roadmap_file.read_text(encoding="utf-8")
        outcome = roadmap.verify_checkbox_flip(before, after, checkbox_id=checkbox_id)
    except (OSError, roadmap.RoadmapTickError) as exc:
        record.status = FAILED
        record.error = f"roadmap tick postcondition not met: {exc}"
        logger.warn(f"stage {record.name}: {record.error}")
    else:
        record.artifacts[TICK_ARTIFACT_KEY] = outcome
        if outcome == roadmap.TICK_ALREADY:
            logger.info(f"roadmap {checkbox_id}: already `[x]`, file unchanged")
        else:
            logger.info(f"roadmap {checkbox_id}: flipped `[ ]` -> `[x]`")
    save(directory, state)


#: Pre-H3.3 spelling of :func:`settle_roadmap_tick`, kept as an alias because
#: ``tests/test_roadmap_tick.py`` pins the helper under this (private) name. The function
#: itself is public since H3.3 so ``fix`` imports the one flip rule instead of duplicating
#: it — the tick's postcondition must not exist twice.
_settle_roadmap_tick = settle_roadmap_tick


#: The registry **name** of I2, whose final message carries the tester's verdict block
#: (Q1.1, docs/specs/04-workflows.md §8.2). Matched by name — never by position — so a repo-declared stage list
#: (`workflows.implement.stages`) cannot move the stage the gate reads.
TEST_STAGE_NAME = "test"

#: The two verdict tokens the tester declares (Q1.1; prompt-fixed by `prompts/test.md`,
#: because §8.2 names none). Case is load-bearing: only the capitalised token parses, so a
#: lowercase `pass`/`fail` mention in prose can never be read as a declaration.
PASS = "Pass"
FAIL = "Fail"

#: `state.pr` keys recording I2's parsed verdict (Q1.1; additive at the same
#: `schema_version`, docs/specs/05-run-state.md §9.2). `test_verdict` is always written by the gate — `None` for
#: an unreadable verdict, so "no verdict parsed" is distinguishable from "never reached".
TEST_VERDICT_KEY = "test_verdict"
TEST_FAILING_CRITERIA_KEY = "test_failing_criteria"

#: `state.pr` key recording the **tree** the verdict describes (07-C8). A `gate_outcomes[]`
#: row has carried a `tree` since R16, so a citation can only match the tree it gated; the
#: verdict carried none, which is how a `Fail` recorded before I3 wrote its §17 row kept
#: withholding I6 after the tree it described was repaired. With the tree recorded a resume
#: can tell "the same verdict" from "a verdict about a tree that no longer exists" and
#: re-test the second instead of repeating a stop whose subject is gone.
TEST_VERDICT_TREE_KEY = "test_verdict_tree"

#: The registry **name** of I1, whose postcondition this module owns (07-C8): a stage that
#: reports success without changing the task worktree has not implemented the task. Matched
#: by name, never by position, exactly as I2 and I7 are.
IMPLEMENT_STAGE_NAME = "impliment-task"

#: The heading an unanswered owner decision lives under (07-C8, `prompts/task-prompt.md`).
#: Its **presence is the refusal**: the owner answers by moving each decision into
#: `Requirements` and deleting the section, so the check stays mechanical. This is the
#: unattended half of the C5.2 lesson — an implementer that correctly stopped to ask cost a
#: whole invocation, because a chain has nobody to answer.
OPEN_DECISIONS_HEADING = "Open decisions (blocking)"
_OPEN_DECISIONS_RE = re.compile(
    rf"^#{{1,6}}[ \t]*{re.escape(OPEN_DECISIONS_HEADING)}[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)

#: The forward path every Q1.1 stop message must name (docs/specs/04-workflows.md §8.2's resume rule, §9.4). A
#: plain `--resume` skips the already-`SUCCEEDED` I2 (`should_run`) and re-reads the *same*
#: recorded verdict, so it repeats the stop identically — correct while the verdict is
#: unchanged, not "stuck". Re-testing therefore needs `--from test`, which overrides §9.4's
#: completed-stages-never-rerun rule; `--resume` keeps the same run.
TEST_VERDICT_RESUME_HINT = (
    "A plain `--resume` skips the already-SUCCEEDED I2 and re-reads this same recorded "
    "verdict, so it stops here again while the verdict and the tree it describes are "
    "unchanged (a repeat-stop, not a stuck run). A tree that changed since the verdict "
    "re-runs I2 on its own; to re-test by hand, run `aidw implement <task-prompt> "
    "--resume --from test`."
)

#: The bare declaration line (Q1.1 req 2/4): the label, a colon, exactly one capitalised
#: token and nothing else on the line. Anchored, so a heading (`## Test verdict: Fail`), a
#: code span (`` `Test verdict: Fail` ``) or a sentence that *mentions* the declaration is
#: never a declaration — `verdict.py`'s M1/M3 lesson, specialised to a token that needs no
#: prose fallback because there is exactly one place this verdict is stated.
_TEST_VERDICT_RE = re.compile(
    rf"^[ \t]*Test verdict:[ \t]*(?P<verdict>{PASS}|{FAIL})[ \t]*\r?$", re.MULTILINE
)

#: The criteria line a `Fail` declaration is followed by. Read **best-effort**: a `Fail`
#: without it is still `Fail` (the list only names what to re-test), so a missing line never
#: turns a definite failure into an "ambiguous" stop.
_TEST_CRITERIA_RE = re.compile(
    r"^[ \t]*Failing in-scope criteria:[ \t]*(?P<criteria>[^\n]*)$", re.MULTILINE
)

#: Fenced code blocks quote the required shape (`prompts/test.md`'s own per-criterion
#: template) or an example; they are never the tester's own conclusion (M1, docs/specs/09-risks-and-acceptance.md §18).
_TEST_FENCE_RE = re.compile(r"```.*?```|~~~.*?~~~", re.DOTALL)

#: Markdown decoration (and a CRLF's carriage return) stripped from each criterion, so the
#: recorded list holds the tester's wording rather than its emphasis markers.
_CRITERION_DECORATION = " \t\r`*_\u201c\u201d\"'"


def _read_out(record) -> str | None:
    out = record.artifacts.get("out")
    if out and Path(out).is_file():
        return Path(out).read_text(encoding="utf-8")
    return None


def _blank_test_fences(text: str) -> str:
    """``text`` with fenced code blocks blanked, offsets and line starts preserved (M1)."""
    return _TEST_FENCE_RE.sub(
        lambda match: re.sub(r"[^\n]", " ", match.group(0)), text
    )


def _failing_criteria(prose: str, start: int) -> list[str]:
    """The criteria named on the first ``Failing in-scope criteria:`` line after ``start``.

    Returns ``[]`` when the tester named none: the verdict is still `Fail`, and the criteria
    are only the wording a human needs to re-test (Q1.1 req 5).
    """
    for match in _TEST_CRITERIA_RE.finditer(prose, start):
        items = (
            item.strip(_CRITERION_DECORATION)
            for item in match.group("criteria").split(",")
        )
        return [item for item in items if item]
    return []


def _parse_test_verdict(text: str) -> tuple[str, list[str]] | None:
    """Parse I2's verdict block (Q1.1; docs/specs/04-workflows.md §8.2, docs/specs/08-decisions.md §17 Z10). Pure.

    Returns ``(PASS, [])``, ``(FAIL, [criteria...])``, or ``None`` when no declaration line
    parses. Fenced code blocks are blanked first, because `prompts/test.md` shows the block
    as a template inside a fence and a naive read would take the *example* for the verdict
    (docs/specs/09-risks-and-acceptance.md §18's M1 lesson, E4.5b). A code-span declaration (`` `Test verdict: Fail` ``) is
    rejected by the same anchoring: only a bare line is a declaration, while
    `verdict.py`'s `DECLARATION_RE` deliberately *accepts* backticked tokens for a label that
    carries its own meaning — this label does not, so prose must not supply it.

    No I/O, no mutation, no state: every workflow decision about I2 is derived from the text
    it is handed. When several declarations parse, the **last** wins, mirroring
    `verdict.parse_verdict`'s declaration pass: a report's conclusion is its final word.
    """
    prose = _blank_test_fences(text)
    declarations = list(_TEST_VERDICT_RE.finditer(prose))
    if not declarations:
        return None
    declaration = declarations[-1]
    verdict = declaration.group("verdict")
    if verdict == PASS:
        return (PASS, [])
    return (FAIL, _failing_criteria(prose, declaration.end()))


def _test_verdict_ambiguity(record: StageRecord | None, text: str | None) -> str:
    """Why I2's verdict could not be read, named for the operator (Q1.1 req 5).

    A missing record and an empty message are distinct failures — a resumed run can carry a
    `SUCCEEDED` `test` record whose `out.txt` is gone, and a fresh run whose I2 exhausted the
    U1 retry records a successful stage with an empty final message (H1.1: `runner.py` leaves
    the empty-final-message case to the workflow) — and both fail closed here.
    """
    if record is None:
        return "no recorded `test` stage to read"
    if text is None:
        return "the recorded `test` stage has no readable out.txt"
    if not text.strip():
        return "the recorded `test` final message is empty"
    return (
        "no bare `Test verdict: Pass|Fail` declaration line parses from the recorded "
        "final message"
    )


def _test_verdict_stop(
    state: RunState,
    directory: Path,
    logger: RunLogger,
    *,
    tree: Callable[[], str | None] | None = None,
) -> int | None:
    """Withhold I6 unless the tester's in-scope verdict is `Pass` (Q1.1, docs/specs/04-workflows.md §8.2).

    The verdict is in I2's **message**, not its stage status: the tester exits 0 and reports
    an in-scope `Fail` in prose, so a `record.status == SUCCEEDED` check would let the failure
    through. The message is read from the *recorded* stage through :func:`_read_out`, so a
    resumed run (whose I2 is skipped as already-`SUCCEEDED`) reaches the same decision as a
    fresh one — the flip side is that a plain `--resume` re-reads the same verdict and stops
    again, which :data:`TEST_VERDICT_RESUME_HINT` states rather than leaving as a dead end.

    Returns the exit code to stop with (3, `state.status = BLOCKED`) or ``None`` to continue
    to the approve gate and I6. Both stop paths write `state.pr` before returning, so the
    decision is recorded even though the run ends here.

    ``tree`` is a **lazy** content identity for the worktree this verdict describes (07-C8;
    the same ``verification.tree_identity`` a gate outcome carries), called only on the stop
    paths: a `Pass` needs no identity, and issue #165's rule is that an ordinary run pays no
    change-set git read it does not use. A `Pass` clears the identity with the criteria, so
    the key always describes the *current* verdict; :func:`_retest_index_for_a_stale_verdict`
    re-runs I2 when a `Fail`'s identity no longer matches.
    """
    record = state.stage(TEST_STAGE_NAME)
    text = _read_out(record) if record is not None else None
    parsed = _parse_test_verdict(text) if text is not None else None

    if parsed is None:
        reason = _test_verdict_ambiguity(record, text)
        state.pr[TEST_VERDICT_KEY] = None
        state.pr[TEST_VERDICT_TREE_KEY] = tree() if tree is not None else None
        state.status = BLOCKED
        save(directory, state)
        logger.warn(f"test verdict: unreadable ({reason}); withholding I6 pr")
        print(
            f"test verdict gate: cannot read I2's verdict — {reason}; failing closed "
            "with state.status = BLOCKED and no PR opened.",
            file=sys.stderr,
        )
        print(TEST_VERDICT_RESUME_HINT, file=sys.stderr)
        return 3

    verdict, criteria = parsed
    state.pr[TEST_VERDICT_KEY] = verdict
    if verdict == PASS:
        # Both keys state the *current* decision, never a history: a `Pass` reached by
        # re-testing after an earlier `Fail` must not carry the old criteria list — nor the
        # old tree, which a later `Fail` would otherwise be compared against — into the
        # record the PR cites (07-C8).
        state.pr.pop(TEST_FAILING_CRITERIA_KEY, None)
        state.pr.pop(TEST_VERDICT_TREE_KEY, None)
        save(directory, state)
        logger.info("test verdict: Pass; I6 pr may run")
        print(f"test verdict: {PASS}")
        return None

    state.pr[TEST_FAILING_CRITERIA_KEY] = criteria
    state.pr[TEST_VERDICT_TREE_KEY] = tree() if tree is not None else None
    state.status = BLOCKED
    save(directory, state)
    named = ", ".join(criteria)
    logger.warn(
        f"test verdict: Fail ({named or 'criteria not named'}); withholding I6 pr"
    )
    print(
        "test verdict gate: I2 test reported `Fail` for in-scope criteria: "
        f"{named or '(the message names no `Failing in-scope criteria:` line)'}",
        file=sys.stderr,
    )
    print(
        "no PR opened: `I6 pr` is withheld, so this run opens no pull request.",
        file=sys.stderr,
    )
    print(TEST_VERDICT_RESUME_HINT, file=sys.stderr)
    return 3


def _change_tree(
    *,
    repo_root: Path,
    workspace: WorkspacePaths,
    resolved_config: ResolvedConfig,
) -> str | None:
    """The content identity of the task worktree right now (07-C8).

    The same ``verification.tree_identity`` a ``gate_outcomes[]`` row carries, with the two
    scope additions the tick evidence already uses: the run's state root is excluded (it can
    live inside the tree) and the four resolved document write-targets are ignored (they are
    what the post-test stages write). ``None`` means "cannot prove" — an unresolvable base or
    an oversized change set — and every caller treats it as *not comparable*, never as
    "changed".
    """
    return verification.tree_identity(
        repo_root,
        exclude=(workspace.state_root,),
        ignore=tick_evidence_ignore(resolved_config, repo_root),
    )


def _retest_index_for_a_stale_verdict(
    state: RunState,
    plan: Sequence[StageSpec],
    from_index: int | None,
    logger: RunLogger | NullLogger,
    *,
    tree: Callable[[], str | None],
) -> int | None:
    """Re-run I2 when the recorded `Fail` describes a tree that no longer exists (07-C8).

    A `Fail` is evidence about a **tree**, not about a run: `I3` writing the §17 row that `I2`
    stopped on is a repair, and a resume that re-stated the old `Fail` withheld `I6` from a
    tree that satisfied every criterion. Only a recorded `Fail` **with** a recorded tree can
    be stale, so a `Pass`, an unreadable verdict and a record written before this field
    existed all keep their own semantics — the last one included, because calling an
    unmeasured verdict stale would re-run a paid stage on no evidence. Pure apart from the log
    and the operator line: the caller owns every write.
    """
    recorded = state.pr.get(TEST_VERDICT_TREE_KEY)
    if state.pr.get(TEST_VERDICT_KEY) != FAIL or not isinstance(recorded, str):
        return from_index
    # The identity is read only here: a fresh run, a `Pass` and a record written before this
    # field existed all return above, so issue #165's "no change-set git read unless a stage
    # needs one" holds for every ordinary run (07-C8).
    current = tree()
    if current is None or recorded == current:
        return from_index
    test_index = next(
        (index for index, spec in enumerate(plan) if spec.name == TEST_STAGE_NAME), None
    )
    if test_index is None:
        return from_index
    logger.info(
        f"test verdict: the recorded `Fail` describes tree {recorded[:12]}; the tree is "
        f"now {current[:12]}, so I2 re-runs instead of repeating a stop whose subject is gone"
    )
    print(
        "re-test: the recorded `Fail` describes a tree that has since changed "
        f"({recorded[:12]} -> {current[:12]}); I2 re-runs (docs/specs/08-decisions.md §17 Z59)"
    )
    return test_index if from_index is None else min(from_index, test_index)


def _has_open_decisions(prompt_path: Path) -> bool:
    """Whether the task prompt still carries an unanswered owner-decision section (07-C8).

    Presence, not content: ``prompts/task-prompt.md`` makes the section the prompt's way of
    declaring a decision it could not settle, and the owner's answer is moving the decision
    into ``Requirements`` and deleting the heading. Anything finer would need a second
    vocabulary for "answered" and a parser this workflow does not have.
    """
    try:
        text = prompt_path.read_text(encoding="utf-8")
    except OSError:
        return False
    return _OPEN_DECISIONS_RE.search(text) is not None


def _refuse_open_decisions(prompt_path: Path) -> _Stop | None:
    """The preflight refusal for a prompt that still carries an owner decision (07-C8).

    Split from ``_phase_worktree`` only to keep that phase inside its line budget
    (``tests/test_implement_workflow_phases.py``): the phase owns *when* the check runs
    (after the prompt is located and before any stage), this owns *what* it says.
    """
    if not _has_open_decisions(prompt_path):
        return None
    print(
        f"task prompt has unanswered owner decisions: {prompt_path} still carries a "
        f"`{OPEN_DECISIONS_HEADING}` section. Answer each decision, move the answer into "
        "`Requirements`, and delete the section — an unattended implement run cannot stop "
        "and ask, so a prompt that still asks is refused before any stage runs (07-C8).",
        file=sys.stderr,
    )
    return _Stop(2)


def _worktree_state(repo_root: Path) -> tuple[str | None, str]:
    """The observable state a stage must change: ``HEAD`` plus the porcelain status (07-C8)."""
    return git.rev_parse(repo_root, "HEAD"), git.status_short(repo_root)


def _changed_since(
    repo_root: Path, before: tuple[str | None, str]
) -> Callable[[], str | None]:
    """I1's postcondition: the task worktree must differ from the plan-time snapshot (07-C8).

    A zero exit from the agent is not evidence that the work happened — that is
    ``StageSpec.verify``'s own contract (docs/specs/05-run-state.md §10) — and an implementer that stops to ask a
    question or refuses to guess exits 0 and reports it. Both ``HEAD`` and the porcelain
    status are compared, so a stage that committed its own work counts as a change while one
    that reverted its edits does not.
    """

    def check() -> str | None:
        if _worktree_state(repo_root) != before:
            return None
        return (
            "the implementation stage reported success but changed nothing in the task "
            f"worktree ({repo_root}). If the work is already in the tree, resume from the "
            "test stage (`--from test`); a stage that stopped to ask, or that refused an "
            "edit, must fail here rather than pass silently (docs/specs/08-decisions.md §17 Z59)"
        )

    return check


def _require_a_changed_tree(
    plan: list[StageSpec], repo_root: Path
) -> list[StageSpec]:
    """Attach I1's postcondition to the run-path plan (07-C8).

    The snapshot is taken here — before any stage is dispatched — because the postcondition
    has nothing else to compare against; ``run_stage`` evaluates the closure only after Pi
    reports success. A repo-declared stage that already carries a ``verify`` keeps it: this
    workflow adds a check, it never replaces a repo's. The snapshot is the whole worktree, so
    on a ``--parallel`` schedule where a repo grouped I1 with another writer the comparison
    covers both — a looser check, never a false alarm.
    """
    before = _worktree_state(repo_root)
    return [
        replace(spec, verify=_changed_since(repo_root, before))
        if spec.name == IMPLEMENT_STAGE_NAME and spec.verify is None
        else spec
        for spec in plan
    ]


def _latest_implement_run(runs_root: Path, branch: str) -> RunState | None:
    matches = [
        state
        for state in list_runs(runs_root)
        if state.workflow == "implement" and state.git.get("branch") == branch
    ]
    return matches[-1] if matches else None


def effective_parallel_groups(
    config: ResolvedConfig | None,
) -> tuple[tuple[str, ...], ...]:
    """The groups ``--parallel`` schedules: the repo's declared list, else the default (E4.4).

    Declared-ness decides, never value equality (matching :func:`resolve_config`'s
    whole-list semantics): a config that declares ``parallel_groups: []`` resolves with
    ``source == "config"`` and means "no parallel groups" — serial, never a fallback to
    the default. When the config did not declare the list the entry is **absent** from the
    resolved config (not an ``unset`` entry), and the registry default (E4.1's
    ``(('test', 'update-architecture'),)``) applies. Members are stage *names* (R6/R11),
    which is what the ``by_name``/``index_of`` lookups below key on.

    Pure; ``config`` is ``None`` only for a caller that has not resolved one — the
    preflight refuses before that can happen — and then the registry default is used.
    """
    entry = None if config is None else config.get(PARALLEL_GROUPS_PATH)
    if entry is None or entry.source != SOURCE_CONFIG:
        return stage_registry.get_workflow("implement").parallel_groups
    return tuple(tuple(group) for group in (entry.value or []))


def _confirm_resume(assume_yes: bool) -> bool:
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        return True
    try:
        answer = input("Resume this implement run? [y/N] ").strip().lower()
    except EOFError:
        return True
    return answer in ("y", "yes")


def _print_completed(state: RunState) -> None:
    for record in state.stages:
        print(f"  {record.name}: {record.status}")


def _gate_summary(state: RunState, repo: TargetRepo, branch: str, prompt_rel: str) -> str:
    lines = [f"Implementation for {branch}", f"Task prompt: {prompt_rel}", ""]
    for record in state.stages:
        lines.append(f"  {record.name}: {record.status} ({record.agent}, {record.model})")
    files = git.changed_files(repo.root, repo.base_branch)
    if files:
        lines.append("")
        lines.append(f"Changed files ({len(files)}):")
        lines.extend(f"  {name}" for name in files[:50])
    return "\n".join(lines)


def _record_pr(state: RunState, repo: TargetRepo, record) -> None:
    text = _read_out(record) or ""
    match = _PR_URL.search(text)
    if match:
        state.pr = {**state.pr, PR_NUMBER_KEY: int(match.group(1)), "url": match.group(0)}
    state.pr["changed_files"] = git.changed_files(repo.root, repo.base_branch)


def _write_artifacts(directory: Path, state: RunState, branch: str) -> Path:
    artifacts_dir = directory / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "branch": branch,
        "pr_number": state.pr.get("number"),
        "pr_url": state.pr.get("url"),
        "build_results_path": f"docs/implementation-results/{branch}/build-results.md",
        "changed_files": state.pr.get("changed_files", []),
    }
    path = artifacts_dir / "implementation.json"
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


@dataclass(frozen=True)
class _Request:
    """The CLI invocation this run answers, threaded to every phase (06-M1.7, Z23(a)).

    One frozen record instead of fifteen driver parameters: every phase reads the flags it
    needs from here, so a phase cannot silently capture a stale value from an enclosing
    scope (the closure-capture trap this decomposition had to avoid).
    """

    task_prompt_path: Path
    repo: TargetRepo
    aidt: ToolkitPaths
    workspace: WorkspacePaths
    pr: int | None
    resume: bool
    from_stage: str | None
    parallel: bool
    approve_all: bool
    skip_gates: frozenset[str]
    deny_gates: frozenset[str]
    gate_default: str | None
    strict: bool
    dry_run: bool
    stream: bool


@dataclass(frozen=True)
class _Stop:
    """An early-exit marker: the phase stopped the run, and ``run`` returns ``code``.

    Z23(a)'s "small result or an early-exit marker": the phase decides *why* it stopped and
    performs the writes that exit owns (a gate record, a ``BLOCKED``/``FAILED`` status);
    the driver only decides to return. ``code`` is the docs/specs/04-workflows.md §8.2 exit code.
    """

    code: int


@dataclass(frozen=True)
class _Preflight:
    """What the preflight phase resolved before the worktree locate (docs/specs/04-workflows.md §8.2).

    ``existing`` is the branch's newest implement run, read only by ``--resume``; it is kept
    so the resume confirmation and the resumed run record are the same snapshot.
    """

    phase: str
    task: str
    task_id: str
    branch: str
    resolved_config: ResolvedConfig
    agents: Mapping[str, AgentConfig]
    parallel_groups: tuple[tuple[str, ...], ...]
    existing: RunState | None


@dataclass(frozen=True)
class _Worktree:
    """The located tree the stages run in, plus I7's roadmap directory (K1, D15).

    ``agents`` is the **reloaded** mapping when the worktree was located (agent cwds were
    resolved against the control root) and the preflight's own mapping otherwise.
    """

    target: TargetRepo
    agents: Mapping[str, AgentConfig]
    plan_root: Path
    prompt_rel: str
    roadmap_root: Path


@dataclass(frozen=True)
class _Located:
    """The located tree plus I7's one tick entry and the bytes its flip is judged against."""

    target: TargetRepo
    agents: Mapping[str, AgentConfig]
    plan_root: Path
    prompt_rel: str
    tick: roadmap.RoadmapTask
    roadmap_file: Path
    tick_before: str


@dataclass(frozen=True)
class _Locked:
    """The held run lock — released by ``run``'s ``finally`` on every exit path (§3.2)."""

    run_lock: lock.RunLock


@dataclass(frozen=True)
class _Planned:
    """The run record, its plan and the I6 slices the execution phases key on (E4.5b).

    ``pr_index`` locates I6 **by id**, never positionally, and ``pre_pr``/``pr_plan``/
    ``post_pr`` are that split: a declared list may carry repo-added stages on either side.
    ``from_index`` is re-derived from ``plan``'s names (never a registry-name index), so a
    repo-added stage declared before the named one cannot shift the wrong position.
    """

    request: _Request
    preflight: _Preflight
    locate: _Located
    state: RunState
    logger: RunLogger | NullLogger
    directory: Path
    runs_root: Path
    plan: list[StageSpec]
    pr_index: int
    pre_pr: list[StageSpec]
    pr_plan: StageSpec
    post_pr: list[StageSpec]
    from_index: int | None


def run(
    *,
    task_prompt_path: Path,
    repo: TargetRepo,
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
    pr: int | None = None,
    resume: bool = False,
    from_stage: str | None = None,
    parallel: bool = False,
    approve_all: bool = False,
    skip_gates: list[str] | None = None,
    deny_gates: list[str] | None = None,
    gate_default: str | None = None,
    strict: bool = False,
    dry_run: bool = False,
    stream: bool = False,
) -> int:
    """Implement the task prompt and open the PR — the §8.2 phase pipeline, sequenced.

    The driver owns two things only: sequencing the phases and acting on an early-exit
    marker (docs/specs/08-decisions.md §17 Z23(a), 06-M1.7). Every refusal's text and code, the plan, the five
    dispatch sections, the gate, the PR, the roadmap-tick postcondition and all recorded
    state live in the phase that owns them. The ``finally`` around the post-lock phases is
    the driver's own: a ``_Stop`` or a failure from any of them must still release the
    worktree lock (E2.7, EXTRACTION.md §3.2/§3.10).
    """
    request = _Request(
        task_prompt_path=task_prompt_path,
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        pr=pr,
        resume=resume,
        from_stage=from_stage,
        parallel=parallel,
        approve_all=approve_all,
        skip_gates=frozenset(skip_gates or ()),
        deny_gates=frozenset(deny_gates or ()),
        gate_default=gate_default,
        strict=strict,
        dry_run=dry_run,
        stream=stream,
    )
    preflight = _phase_preflight(request)
    if isinstance(preflight, _Stop):
        return preflight.code
    worktree = _phase_worktree(request, preflight)
    if isinstance(worktree, _Stop):
        return worktree.code
    located = _phase_tick_target(preflight, worktree)
    if isinstance(located, _Stop):
        return located.code
    locked = _phase_lock(request, located)
    if isinstance(locked, _Stop):
        return locked.code
    # docs/specs/run-observability.md §3.3 (Z88(c)): one ``status: <outcome> (<reason>)`` line
    # on every terminal exit, printed from the ``finally`` because the driver has several
    # ``return`` paths. ``planned.state`` is the object the terminal ``save(...)`` wrote; it is
    # a ``_Stop`` when a phase stopped before one, and a ``--dry-run`` creates no run (W1.2/Z14).
    planned: _Planned | _Stop | None = None
    try:
        planned = _phase_plan(request, preflight, located)
        if isinstance(planned, _Stop):
            return planned.code
        executed = _phase_execute(planned)
        if isinstance(executed, _Stop):
            return executed.code
        published = _phase_pr(planned)
        if isinstance(published, _Stop):
            return published.code
        posted = _phase_post_pr(planned)
        if isinstance(posted, _Stop):
            return posted.code
        return _phase_record(planned)
    finally:
        locked.run_lock.release()
        if isinstance(planned, _Planned) and not request.dry_run:
            print(final_status_line(planned.state))


def _phase_preflight(request: _Request) -> _Preflight | _Stop:
    """Derive the task id and branch, run the shared config ladder, and check the run.

    The task id comes from the filename alone (E2.5 commits the prompt in the task worktree,
    so the file is not readable from the control root here) and the branch is the configured
    ``repo.branch_pattern`` applied to it. The shared preflight ladder (06-M1.4, Z23(b)) runs
    in its fixed order across two calls — the config rung, then E4.4's effective parallel
    groups, then the stage-list/agents/declared-settings rung — because
    ``validate_parallel_groups`` needs the resolved config and sits between them. Every
    refusal is stderr + exit 2, before the locate and before any run record or worktree,
    ``--dry-run`` included.

    The retained implement preflight follows, still before any side effect: the
    still-running guard (exit 4), ``--resume`` with no run to resume (exit 2), the ``--from``
    name check against the registry plan (exit 2, so a typo leaves no run directory), and the
    resume confirmation (exit 4 when declined).
    """
    raw_path = Path(request.task_prompt_path)
    parsed = parse_task_id(raw_path)
    if parsed is None:
        print(
            f"cannot derive a task id from prompt filename: {raw_path.name}",
            file=sys.stderr,
        )
        return _Stop(2)
    phase, task, task_id = parsed
    branch_name = derive_branch_name(request.repo.branch_pattern, phase=phase, task=task)
    if branch_name is None:
        print(
            f"malformed repo.branch_pattern {request.repo.branch_pattern!r}: it must be a "
            "format string referencing both `{phase}` and `{task}` "
            '(e.g. "{phase}-{task}").',
            file=sys.stderr,
        )
        return _Stop(2)

    carried = _resolve_config(request)
    if isinstance(carried, _Stop):
        return carried
    resolved_config, parallel_groups, agents = carried

    existing = _latest_implement_run(
        request.workspace.state_root / "runs", branch_name
    )
    if existing is not None and existing.status == RUNNING and not request.resume:
        print(
            f"another implement run for `{branch_name}` is still marked running: "
            f"{existing.run_id}. Use --resume or finish it.",
            file=sys.stderr,
        )
        return _Stop(4)
    if request.resume and not request.dry_run and existing is None:
        print(f"no implement run to resume for `{branch_name}`.", file=sys.stderr)
        return _Stop(2)

    names = _plan_stage_names(request, branch_name, task_id)
    if request.from_stage is not None and request.from_stage not in names:
        print(
            f"unknown stage `{request.from_stage}` (expected one of {', '.join(names)})",
            file=sys.stderr,
        )
        return _Stop(2)

    if request.resume and not request.dry_run:
        print(resume_line(existing.run_id, "implement", branch_name))
        print("completed stages:")
        _print_completed(existing)
        if not _confirm_resume(request.approve_all):
            print("resume declined.", file=sys.stderr)
            return _Stop(4)

    return _Preflight(
        phase=phase,
        task=task,
        task_id=task_id,
        branch=branch_name,
        resolved_config=resolved_config,
        agents=agents,
        parallel_groups=parallel_groups,
        existing=existing,
    )


def _resolve_config(
    request: _Request,
) -> tuple[ResolvedConfig, tuple[tuple[str, ...], ...], Mapping[str, AgentConfig]] | _Stop:
    """Run the shared preflight ladder across its two calls and E4.4's group check.

    The ladder runs in its fixed order (06-M1.4, Z23(b)): the config rung — `aidw prompt`'s
    two refusals and `check_compatibility`, at the same site and with the same contract
    (stderr + exit 2, before the locate and before any run record or worktree, `--dry-run`
    included) — then E4.4's effective parallel groups, then the resumed rung (a declared
    stage list, `load_all` with E4.6's global agent-config override, and the declared stage
    settings). Two calls rather than one because `validate_parallel_groups` needs the
    resolved config and sits between the config refusal and the stage-list rung, so a single
    call would reorder one of the two.

    `validate_paths` stays prompt-only: its read-paths (`roadmap_dir`, the build-results
    template) need not exist in an implement tree, and a missing one surfaces fail-closed at
    the stage that reads it. A `parallel_groups: []` declaration is valid and means serial;
    an empty *inner* group is not.
    """
    preflight = run_preflight(
        "implement",
        toolkit_root=request.aidt.root,
        repo_root=request.repo.root,
        toolkit_version=__version__,
        strict=request.strict,
        stop_after=RUNG_CONFIG,
    )
    if preflight.refusal is not None:
        print(preflight.refusal[1], file=sys.stderr)
        return _Stop(preflight.refusal[0])
    resolved_config = preflight.resolved_config

    parallel_groups = effective_parallel_groups(resolved_config)
    group_issues = stage_registry.validate_parallel_groups("implement", parallel_groups)
    if group_issues:
        print(format_issues(group_issues), file=sys.stderr)
        return _Stop(2)

    preflight = run_preflight(
        "implement",
        toolkit_root=request.aidt.root,
        repo_root=request.repo.root,
        toolkit_version=__version__,
        strict=request.strict,
        resume=preflight,
    )
    if preflight.refusal is not None:
        print(preflight.refusal[1], file=sys.stderr)
        return _Stop(preflight.refusal[0])
    return resolved_config, parallel_groups, preflight.agents


def _plan_stage_names(
    request: _Request, branch: str, task_id: str
) -> list[str]:
    """The registry plan's stage **names**, before the target config is resolved (F1).

    ``build_plan`` is the pure registry expansion; ``prompt_rel``/``roadmap_file`` are
    placeholders because this caller reads only names (H3.1 req 6) — the real values are
    resolved after the locate and the run-path plan is built by ``plan_stages``.
    """
    return [
        entry.name
        for entry in build_plan(
            aidt=request.aidt.root,
            prompt_rel="",
            branch=branch,
            task_id=task_id,
            base_branch=request.repo.base_branch,
            roadmap_file="",
            checkbox_id="",
        )
    ]


def _phase_worktree(
    request: _Request, preflight: _Preflight
) -> _Worktree | _Stop:
    """Locate the task worktree, re-resolve the target, and resolve the prompt (K1).

    Branch setup is Python-owned: ``aidw prompt`` (E2.5) created the worktree and committed
    the task prompt inside it; implement only locates it. A missing worktree is a preflight
    refusal (exit 4, docs/specs/06-configuration.md §14) printing the copy-pasteable ``worktree add`` command in a
    real run, and planned output in a ``--dry-run`` that keeps planning against the control
    root. A located worktree is re-resolved into the target and the agents reloaded, because
    ``agent.cwd`` was resolved against the control root and would silently keep every stage
    in the wrong tree; that reload's refusal is exit 2.

    The prompt argument is then resolved inside the located worktree (E2.6 req 2): an
    absolute path outside both roots is exit 2, and a missing file is exit 2 whenever a tree
    is actually available (a dry run with no worktree plans the re-based path unchecked).
    I7's tick target is resolved **after** the locate and from the tree the stage edits —
    the control root a chain invokes us from is on the base branch and is the wrong tree
    (D15/D17, K1).
    """
    raw_path = Path(request.task_prompt_path)
    planned_worktree = (request.workspace.workspace_root / preflight.branch).resolve()
    worktree = git.worktree_for_branch(request.repo.root, preflight.branch)
    if worktree is None:
        command = worktree_add_command(
            request.workspace, preflight.branch, request.repo.base_branch
        )
        if request.dry_run:
            print(f"worktree (planned): {planned_worktree}")
            print(f"branch-setup (planned): {command}")
            target = request.repo
            agents = preflight.agents
            worktree_root = planned_worktree
        else:
            print(
                f"branch-setup refused: no worktree for `{preflight.branch}`. "
                f"Create it first:\n  {command}",
                file=sys.stderr,
            )
            return _Stop(4)
    else:
        resolved = TargetRepo.resolve(worktree)
        target = replace(
            resolved,
            base_branch=request.repo.base_branch,
            branch_pattern=request.repo.branch_pattern,
        )
        agents, issues = load_all(
            request.aidt.root,
            target.root,
            override_dir=agent_configs_override(
                preflight.resolved_config, target.root
            ),
        )
        reloaded_errors = [i for i in issues if i.level == ERROR]
        reloaded_warnings = [i for i in issues if i.level == WARNING]
        if reloaded_errors or (request.strict and reloaded_warnings):
            print(
                format_issues(
                    reloaded_errors + (reloaded_warnings if request.strict else [])
                ),
                file=sys.stderr,
            )
            return _Stop(2)
        worktree_root = target.root
        if request.dry_run:
            print(f"worktree (planned): {worktree}")

    resolved_prompt = resolve_prompt_argument(raw_path, request.repo.root, worktree_root)
    if resolved_prompt is None:
        print(
            f"task prompt must live inside the repository: {raw_path}",
            file=sys.stderr,
        )
        return _Stop(2)
    prompt_path, prompt_rel = resolved_prompt
    if not request.dry_run or worktree is not None:
        if not prompt_path.is_file():
            print(f"task prompt not found: {prompt_path}", file=sys.stderr)
            return _Stop(2)
        if (refused := _refuse_open_decisions(prompt_path)) is not None:
            return refused

    # A dry run with no worktree plans against the control root (the fallback review/fix
    # document): resolving against the planned-but-absent path would make every repo-declared
    # `prompt:` fail closed in every dry run, a state a real run never sees.
    plan_root = (
        worktree_root if (worktree is not None or not request.dry_run) else request.repo.root
    )

    roadmap_root = (
        plan_root / str(preflight.resolved_config["paths.roadmap_dir"].value)
    ).resolve()
    return _Worktree(
        target=target,
        agents=agents,
        plan_root=plan_root,
        prompt_rel=prompt_rel,
        roadmap_root=roadmap_root,
    )


def _phase_tick_target(
    preflight: _Preflight, worktree: _Worktree
) -> _Located | _Stop:
    """Resolve I7's one roadmap entry and the bytes its postcondition compares (H3.1).

    Resolved **after** the locate and from the tree the stage edits: the control root a
    chain invokes ``implement`` from is on the base branch and is the wrong tree (D15/D17,
    K1). The two config values are the same ones ``prompt.py`` reads, so a repo that keeps
    its roadmap elsewhere still ticks. A count other than exactly one refuses before the
    stage runs: ``find_task`` returns the first match, so a duplicate would silently tick
    the wrong entry. ``tick_before`` is read here — before the stage runs — from the same
    file the stage is told to edit.
    """
    try:
        tick = roadmap.tick_entry(
            roadmap.load_tasks(
                worktree.roadmap_root,
                str(preflight.resolved_config["paths.roadmap_glob"].value),
            ),
            phase=preflight.phase,
            task=preflight.task,
        )
    except roadmap.RoadmapTickError as exc:
        print(f"roadmap tick refused: {exc}", file=sys.stderr)
        return _Stop(2)
    roadmap_file = roadmap.entry_path(worktree.roadmap_root, tick)
    tick_before = roadmap_file.read_text(encoding="utf-8")
    return _Located(
        target=worktree.target,
        agents=worktree.agents,
        plan_root=worktree.plan_root,
        prompt_rel=worktree.prompt_rel,
        tick=tick,
        roadmap_file=roadmap_file,
        tick_before=tick_before,
    )


def _phase_lock(request: _Request, located: _Located) -> _Locked | _Stop:
    """Take the one-run-per-worktree lock keyed on the **located** worktree path (§3.2).

    ``located.target.root`` is the same value ``create_run`` records as ``repo_root``, so the
    key is the resolved worktree path, never the branch: a detached-HEAD worktree has no
    branch. Acquired immediately before the plan phase creates the run record (the point
    where the key is final) and released by ``run``'s ``finally`` on every exit path,
    refusals and failures included. A dry run acquires the same lock, so a peer run in this
    worktree is refused (exit 4, §19 item 8) whether the invocation would write or plan.
    """
    try:
        run_lock = lock.acquire(request.workspace.state_root, located.target.root)
    except lock.LockHeldError as exc:
        print(str(exc), file=sys.stderr)
        return _Stop(4)
    return _Locked(run_lock=run_lock)


def _phase_plan(
    request: _Request, preflight: _Preflight, located: _Located
) -> _Planned | _Stop:
    """Build the run-path plan and the run record, print the header, and end a dry run.

    The plan is the registry's stages mapped to specs through ``resolve_prompt`` with the
    repo's ``prompt:`` overlay applied (E4.3), and I6 is located **by id** so a declared list
    may carry repo-added stages on either side (E4.5b). A resumed run reuses the confirmed
    record; a new run records EXTRACTION.md §3.11's config identity.

    W1.2: a plan creates no run — ``planned_run`` is ``create_run`` under the never-saved
    PLANNED_RUN_ID, and ``dry_run`` is the one flag that switches
    ``planned_run``/``NullLogger``/``<run dir>`` against ``create_run``/``RunLogger``/the
    real directory, so a dry run writes no ``runs/`` directory and prints no ``run:`` line.
    A dry run prints every stage in its run position plus the planned gate and ends the run
    here with exit 0.

    ``from_index`` is re-derived from the run-path plan's **names** (E4.5b, Z26) only on the
    real path: the ``--from`` log line waits for the run's logger, and a dry run evaluates
    no stage selection at all.
    """
    plan = plan_stages(
        "implement",
        config=preflight.resolved_config,
        toolkit_root=request.aidt.root,
        target_root=located.plan_root,
        prompt_rel=located.prompt_rel,
        branch=preflight.branch,
        task_id=preflight.task_id,
        base_branch=request.repo.base_branch,
        roadmap_file=str(located.roadmap_file),
        checkbox_id=located.tick.task,
    )
    plan = _require_a_changed_tree(plan, located.target.root)
    pr_index = next(index for index, spec in enumerate(plan) if spec.id == "I6")
    runs_root = request.workspace.state_root / "runs"
    state, directory, logger = _open_run(request, preflight, located, runs_root)

    logger.info(f"implement workflow {preflight.task_id}: {located.prompt_rel}")
    if not request.dry_run:
        print(f"run:    {state.run_id}")
    print(f"branch: {preflight.branch}")
    print(f"prompt: {located.prompt_rel}")

    if request.dry_run:
        _print_dry_run_plan(
            plan=plan,
            state=state,
            logger=logger,
            agents=located.agents,
            config=preflight.resolved_config,
            aidt=request.aidt.root,
            runs_root=runs_root,
            target_root=located.target.root,
        )
        return _Stop(0)

    # ``--from`` first, then the stale-verdict re-test: the explicit instruction wins when it
    # points further back, and a stale `Fail` pulls I2 in when it would otherwise be skipped
    # (07-C8). Both are plan positions over the same names, so a repo-added stage moves neither.
    from_index = _from_index(plan, request.from_stage, logger)
    from_index = _retest_index_for_a_stale_verdict(
        state,
        plan,
        from_index,
        logger,
        tree=lambda: _change_tree(
            repo_root=located.target.root,
            workspace=request.workspace,
            resolved_config=preflight.resolved_config,
        ),
    )
    return _Planned(
        request=request,
        preflight=preflight,
        locate=located,
        state=state,
        logger=logger,
        directory=directory,
        runs_root=runs_root,
        plan=plan,
        pr_index=pr_index,
        pre_pr=plan[:pr_index],
        pr_plan=plan[pr_index],
        post_pr=plan[pr_index + 1 :],
        from_index=from_index,
    )


def _open_run(
    request: _Request,
    preflight: _Preflight,
    located: _Located,
    runs_root: Path,
) -> tuple[RunState, Path, RunLogger | NullLogger]:
    """Return the run record, its directory and its logger — new, resumed or planned.

    A resumed run was confirmed in the preflight and reuses the run it confirmed. A new run
    records EXTRACTION.md §3.11's config identity (`config_identity`, one helper so the five
    workflows cannot record different values for one config).

    W1.2: a plan creates no run — `planned_run` is `create_run` under the never-saved
    PLANNED_RUN_ID (identical signature, no write), the plan's directory is the `<run dir>`
    placeholder a real run replaces with `run_dir(...)`, and its logger is a `NullLogger`
    that performs no `mkdir` and no write. So a dry run leaves the runs tree byte-identical
    and prints no `run:` line (there is no run id to name).
    """
    if request.resume and not request.dry_run:
        state = preflight.existing
        directory = run_dir(runs_root, state.run_id)
        return state, directory, RunLogger(directory, stream=request.stream)

    config_schema_version, config_hash = config_identity(preflight.resolved_config)
    state = (planned_run if request.dry_run else create_run)(
        runs_root,
        located.target.root,
        "implement",
        label=preflight.branch,
        task={
            "phase": preflight.phase,
            "task": preflight.task,
            "prompt_path": located.prompt_rel,
        },
        strict=request.strict,
        branch=preflight.branch,
        toolkit_version=__version__,
        config_schema_version=config_schema_version,
        config_hash=config_hash,
    )
    if request.pr is not None:
        state.pr = {**state.pr, "number": request.pr}
    if request.dry_run:
        return state, Path(PLANNED_RUN_DIR_TEXT), NullLogger(stream=request.stream)
    directory = run_dir(runs_root, state.run_id)
    logger = RunLogger(directory, stream=request.stream)
    save(directory, state)
    return state, directory, logger


def _print_dry_run_plan(
    *,
    plan: Sequence[StageSpec],
    state: RunState,
    logger: RunLogger | NullLogger,
    agents: Mapping[str, AgentConfig],
    config: ResolvedConfig,
    aidt: Path,
    runs_root: Path,
    target_root: Path,
) -> None:
    """Print a dry run's planned stage lines and its gate line; write nothing (W1.2/Z14).

    ``run_stage(dry_run=True)`` performs no filesystem write, so the plan is exactly the
    output a real run's stage block would show, with the resolved agent and model, and
    ``<run dir>`` standing in for a run directory that is never created.
    """
    for entry in plan:
        record = run_stage(
            entry,
            repo_root=target_root,
            toolkit_root=aidt,
            runs_root=runs_root,
            state=state,
            logger=logger,
            agents=agents,
            dry_run=True,
            config=config,
        )
        print(f"{entry.id} {record.name} [{record.status}] (planned) "
              f"agent={record.agent} model={record.model}")
    print(f"gate (planned): {GATE}")
    print("dry-run complete; Pi not invoked")


def _from_index(
    plan: Sequence[StageSpec], from_stage: str | None, logger: RunLogger | NullLogger
) -> int | None:
    """Re-derive ``--from``'s plan position from the run-path plan's names (E4.5b, Z26).

    The named stage is always a registry name, so a repo-added stage declared before it
    shifts every later position; comparing full-plan positions against a registry-name index
    would re-run the wrong stages. A name the declared list dropped (a disabled repo-optional
    stage) leaves no position, so every stage keeps its own succeeded-skip decision instead
    of crashing on a missing one.
    """
    if from_stage is None:
        return None
    plan_names = [spec.name for spec in plan]
    if from_stage in plan_names:
        logger.info(f"--from {from_stage}: re-running from {from_stage}")
        return plan_names.index(from_stage)
    logger.info(f"--from {from_stage}: stage is not in this run's plan")
    return None


def _phase_execute(planned: _Planned) -> _Stop | None:
    """Dispatch the pre-PR stages (serial or ``--parallel``), then read I2's verdict.

    Both dispatch sections are phases of their own; this one owns only the choice between
    them. The I2 verdict gate follows the whole pre-PR block (I1..I9 plus I7 on both dispatch
    paths) and precedes the approve gate: an in-scope `Fail` withholds I6 (Q1.1, Z10).
    """
    stopped = (
        _phase_parallel_dispatch(planned)
        if planned.request.parallel
        else _phase_serial_dispatch(planned)
    )
    if stopped is not None:
        return stopped
    withheld = _test_verdict_stop(
        planned.state,
        planned.directory,
        planned.logger,
        tree=lambda: _change_tree(
            repo_root=planned.locate.target.root,
            workspace=planned.request.workspace,
            resolved_config=planned.preflight.resolved_config,
        ),
    )
    return None if withheld is None else _Stop(withheld)


def _phase_serial_dispatch(planned: _Planned) -> _Stop | None:
    """Run the pre-PR stages serially in plan order; ``_Stop(1)`` on the first failure.

    ``execute`` is the one stage-running path here, so a resume/``--from`` skip, a carried
    ``when=`` withholding, the tick postcondition and the failure record behave identically
    to the parallel member path.
    """
    for index, entry in enumerate(planned.pre_pr):
        if not _execute_stage(planned, entry, index):
            return _Stop(1)
    return None


def _phase_parallel_dispatch(planned: _Planned) -> _Stop | None:
    """Run the config-driven parallel groups; ``_Stop(1)`` on the first failed member.

    Every member of a group runs concurrently at the position of the group's **earliest**
    member (registry order) and every non-member keeps its registry order, so the default
    pair still schedules I1 → {I2, I4} → I3 → I5 → I6. The preflight proved each member
    exists and is not ordered against another member; file-ownership safety is the repo's
    declaration, not something the toolkit infers (R11). Run-state writes are serialized
    inside ``run_stage`` (``_STATE_LOCK``).
    """
    groups = planned.preflight.parallel_groups
    planned.logger.info(
        "--parallel: groups: "
        + ("; ".join(", ".join(group) for group in groups) or "none (every stage serially)")
    )
    group_of: dict[str, int] = {}
    for group_index, group in enumerate(groups):
        for member in group:
            group_of.setdefault(member, group_index)
    index_of = {entry.name: index for index, entry in enumerate(planned.pre_pr)}
    by_name = {entry.name: entry for entry in planned.pre_pr}
    handled: set[str] = set()
    for index, entry in enumerate(planned.pre_pr):
        if entry.name in handled:
            continue
        group_index = group_of.get(entry.name)
        if group_index is None:
            if not _execute_stage(planned, entry, index):
                return _Stop(1)
            continue
        members = [by_name[name] for name in groups[group_index] if name in by_name]
        handled.update(member.name for member in members)
        stopped = _run_parallel_group(planned, members, index_of)
        if stopped is not None:
            return stopped
    return None


def _run_parallel_group(
    planned: _Planned, members: Sequence[StageSpec], index_of: Mapping[str, int]
) -> _Stop | None:
    """Run one group's eligible members concurrently; record the earliest failure.

    Members that already succeeded are reported and left out of the pool, exactly as the
    serial path skips them (resume/``--from``). A group is a dispatch path in its own right,
    so the carried ``when=`` check runs per member here too — before anything is submitted to
    the pool, because a repo-declared group may legally name ``update-traceability`` or
    ``update-roadmap``. The failure recorded in ``state.resume`` is the **earliest failed
    member in registry order**, not whichever the pool happened to finish first, so the
    resume hint is deterministic.
    """
    active = [
        member
        for member in members
        if _should_run(
            planned.state,
            planned.from_index,
            index_of[member.name],
            member.name,
            resume=planned.request.resume,
        )
    ]
    for member in members:
        if member not in active:
            print(f"stage:  {member.id} {member.name} [skipped]")
    if not active:
        return None
    runnable = [
        member
        for member in active
        if not _withhold_stage(planned, member, index_of[member.name])
    ]
    if not runnable:
        return None
    failed: list[StageSpec] = []
    with ThreadPoolExecutor(max_workers=len(runnable)) as pool:
        futures = {
            pool.submit(
                run_stage,
                member,
                repo_root=planned.locate.target.root,
                toolkit_root=planned.request.aidt.root,
                runs_root=planned.runs_root,
                state=planned.state,
                logger=planned.logger,
                agents=planned.locate.agents,
            ): member
            for member in runnable
        }
        for future in as_completed(futures):
            member = futures[future]
            record = future.result()
            _phase_tick_settle(planned, member, record)
            print_stage(record, repo_root=planned.locate.target.root, prefix=member.id)
            if record.status != SUCCEEDED:
                print(
                    f"stage {member.name} failed: {record.error}",
                    file=sys.stderr,
                )
                failed.append(member)
    if failed:
        first = min(failed, key=lambda item: index_of[item.name])
        _mark_failed(planned.state, planned.directory, first.name)
        return _Stop(1)
    return None


def _phase_tick_withhold(planned: _Planned, entry: StageSpec) -> bool:
    """H3.2: evaluate I7's ``WHEN_EVIDENCE_GREEN`` **before** ``run_stage`` does.

    Called on both dispatch paths because ``validate_parallel_groups`` only refuses unknown
    or double-listed members, so a repo-declared group may legally contain
    ``update-roadmap``. Evaluating here, before any Pi invocation, is what makes the
    condition real: an agent that ran could tick a box the run has no green evidence for,
    and routing the skip around the settle phase (which only runs after a stage returns)
    keeps a ``tick: already`` stamp off a stage that never ran.

    Green evidence is necessary but not sufficient: the tick is also withheld when the task's
    recorded build-results document names the Done-when and denies it (Z7), because a tick is
    a completion claim the run's own recording must not contradict. A withheld tick is a
    **success** on both paths — no ``state.status``/``state.resume`` write, because the red
    gate already decided the run.
    """
    if entry.name != TICK_STAGE_NAME or entry.when != stage_registry.WHEN_EVIDENCE_GREEN:
        return False
    evidence = roadmap_tick_evidence(
        planned.state,
        repo_root=planned.locate.target.root,
        exclude=(planned.request.workspace.state_root,),
        ignore=tick_evidence_ignore(
            planned.preflight.resolved_config, planned.locate.target.root
        ),
    )
    reason = evidence.reason
    if evidence.green:
        conclusion = roadmap.recorded_unmet_conclusion(
            planned.locate.target.root,
            implementation_results_dir=(
                planned.preflight.resolved_config["paths.implementation_results_dir"].value
            ),
            phase=planned.locate.tick.phase,
            task=planned.locate.tick.task,
        )
        if conclusion is None:
            return False
        reason = roadmap.unmet_conclusion_reason(conclusion)
    return _record_skip(planned, entry, reason)


def _phase_tick_settle(
    planned: _Planned, entry: StageSpec, record: StageRecord
) -> None:
    """Apply I7's byte-exact postcondition on both schedules (H3.1).

    Only the tick stage has one, and only when the stage itself reported success: a failed
    stage keeps its own error, and a ``--dry-run`` returned before either call site, so no
    planned stage is ever verified as if it had run.
    """
    if entry.name != TICK_STAGE_NAME or record.status != SUCCEEDED:
        return
    settle_roadmap_tick(
        record,
        checkbox_id=planned.locate.tick.task,
        roadmap_file=planned.locate.roadmap_file,
        before=planned.locate.tick_before,
        logger=planned.logger,
        state=planned.state,
        directory=planned.directory,
    )


def _should_run(
    state: RunState,
    from_index: int | None,
    index: int,
    name: str,
    *,
    resume: bool,
) -> bool:
    """Whether the stage at plan position ``index`` should run (resume / ``--from``).

    ``--from`` wins over the succeeded-skip from its position onwards, using the plan index
    re-derived from the run-path plan (E4.5b); otherwise an already-``SUCCEEDED`` stage is
    skipped. On a **resume** the named stage is where the run starts, so every earlier stage
    is skipped whatever its recorded status — the chain layer's skip-before rule (§8.6, Z64)
    applied to the stage layer, which is what makes the `--resume --from test` route both
    stop messages name reachable from a failed I1 (§9.4, §17 Z103 decision 1). Without
    ``--resume`` an earlier stage keeps the fail-closed succeeded-skip, so a fresh
    ``--from test`` never drops the implementation stage (Z103 decision 2). The skip writes
    nothing (Z103 decision 3). Pure: it reads the run state and never mutates it.
    """
    if from_index is not None:
        if index >= from_index:
            return True
        if resume:
            return False
    record = state.stage(name)
    return not (record is not None and record.status == SUCCEEDED)


def _execute_stage(planned: _Planned, entry: StageSpec, index: int) -> bool:
    """Run one stage unless it already succeeded or is withheld; return its success."""
    if not _should_run(
        planned.state,
        planned.from_index,
        index,
        entry.name,
        resume=planned.request.resume,
    ):
        print(f"stage:  {entry.id} {entry.name} [skipped]")
        return True
    if _withhold_stage(planned, entry, index):
        return True
    record = run_stage(
        entry,
        repo_root=planned.locate.target.root,
        toolkit_root=planned.request.aidt.root,
        runs_root=planned.runs_root,
        state=planned.state,
        logger=planned.logger,
        agents=planned.locate.agents,
        config=planned.preflight.resolved_config,
    )
    _phase_tick_settle(planned, entry, record)
    print_stage(record, repo_root=planned.locate.target.root, prefix=entry.id)
    if record.status != SUCCEEDED:
        print(f"stage {entry.name} failed: {record.error}", file=sys.stderr)
        _mark_failed(planned.state, planned.directory, entry.name)
        return False
    return True


def _mark_failed(state: RunState, directory: Path, name: str) -> None:
    """Record a failed stage as the run's terminal failure and resume point (§9.4)."""
    state.status = FAILED
    state.resume = {"next_stage": name}
    save(directory, state)


def _withhold_stage(planned: _Planned, entry: StageSpec, index: int) -> bool:
    """Evaluate a carried ``when=`` token before ``run_stage`` (S1.1 req 5, Z26).

    Both carried tokens dispatch here — ``paths-changed`` (I3/I4) and ``evidence-green``
    (I7) — and both dispatch paths call *this*, never one token's evaluator directly.
    ``index`` is the stage's plan position, so a ``--from``-named stage is identified the
    same way on both paths.
    """
    if entry.when == stage_registry.WHEN_PATHS_CHANGED:
        forced = _forced_by_from(
            entry,
            index,
            from_index=planned.from_index,
            from_stage=planned.request.from_stage,
        )
        return _withhold_paths_stage(planned, entry, forced=forced)
    return _phase_tick_withhold(planned, entry)


def _forced_by_from(
    entry: StageSpec,
    index: int,
    *,
    from_index: int | None,
    from_stage: str | None,
) -> bool:
    """Whether the operator's ``--from`` named *this* stage (04-X3.1, Z26).

    The plan index is primary: ``from_index`` is re-derived from the run-path plan (E4.5b)
    because a repo-added stage declared before the named one shifts every later position, so
    forcing by a registry-name index would force the wrong stage. The registry name is the
    identity fallback for a caller whose index does not come from that plan. No ``--from``
    at all forces nothing — the fail-closed direction, since a forced stage bypasses its own
    ``when_paths`` check.
    """
    if from_index is None:
        return False
    return index == from_index or entry.name == from_stage


def _withhold_paths_stage(
    planned: _Planned, entry: StageSpec, *, forced: bool
) -> bool:
    """S1.1: withhold a ``WHEN_PATHS_CHANGED`` stage the change set proves unused.

    The change set is computed at the stage's own position (after I1/I2 have done their
    work), with the run's state root excluded — the same scope ``roadmap_tick_evidence``
    uses, so both conditions read one change set. An undeclared/empty ``when_paths`` and a
    change set that cannot be computed both make ``paths_changed_reason`` return ``None``,
    i.e. the stage runs: dropping a stage that may be needed is never the fail-closed
    direction.

    The **pure** decision comes first (#165): an empty (or unusable) declared set returns
    before the change set is ever computed, so the toolkit default pays none of
    ``change_set_paths``'s git spawns. A ``--from``-named stage is **forced** (Z26) and
    passes no change set at all — the pure rule returns "run" before looking at it.
    """
    if not _declared_prefixes(entry.when_paths):
        return False
    changed: Sequence[str] | None = None
    if not forced:
        changed = change_set_paths(
            planned.locate.target.root,
            exclude=(planned.request.workspace.state_root,),
        )
    reason = paths_changed_reason(changed, entry.when_paths, forced=forced)
    return False if reason is None else _record_skip(planned, entry, reason)


def _record_skip(planned: _Planned, entry: StageSpec, reason: str) -> bool:
    """Record a withheld stage and report it; always ``True`` (a skip is success).

    The one publishing path both conditions use, so a path-scoped skip and an
    evidence-withheld tick are indistinguishable in shape: ``record_skipped`` (a ``skipped``
    StageRecord carrying the agent and model the stage *would* have run, the reason in
    ``SKIP_REASON_KEY``, ``error`` unset), one ``run.log`` line and the stage block. No
    ``state.status``/``state.resume`` write — a skip is not a failure.
    """
    record = record_skipped(
        entry,
        state=planned.state,
        directory=planned.directory,
        agents=planned.locate.agents,
        reason=reason,
    )
    planned.logger.info(f"stage {entry.name}: skipped — {reason}")
    print_stage(record, repo_root=planned.locate.target.root, prefix=entry.id)
    return True


def _phase_pr(planned: _Planned) -> _Stop | None:
    """Decide the approve gate and run I6 (the PR) — withheld when the gate denies.

    An already-approved gate is reported rather than re-prompted, so a resumed run does not
    ask twice. A denial is recorded ``BLOCKED`` with exit 3 and I6 never runs, so no PR is
    opened. I6's own plan position is ``pr_index`` (E4.5b): ``len(plan) - 1`` is only I6 when
    nothing is declared after it, so a trailing repo-added stage would make the skip/resume
    test ask about the wrong stage.
    """
    state = planned.state
    request = planned.request
    approved = any(g.name == GATE and g.decision == "approved" for g in state.gates)
    if approved:
        print(f"gate:   {GATE} [already approved]")
    else:
        summary = _gate_summary(
            state,
            planned.locate.target,
            planned.preflight.branch,
            planned.locate.prompt_rel,
        )
        outcome = decide(
            GATE,
            summary,
            approve_all=request.approve_all,
            skip=set(request.skip_gates),
            deny=set(request.deny_gates),
            gate_default=request.gate_default,
        )
        state.record_gate(
            GateRecord(
                name=GATE,
                decision=outcome.decision,
                mechanism=outcome.mechanism,
                at=utcnow_iso(),
            )
        )
        save(planned.directory, state)
        if not outcome.approved:
            state.status = BLOCKED
            save(planned.directory, state)
            print(
                f"gate {GATE} denied ({outcome.mechanism}); stopping.",
                file=sys.stderr,
            )
            return _Stop(3)
        print(f"gate:   {GATE} [{outcome.mechanism}]")

    if not _should_run(
        state,
        planned.from_index,
        planned.pr_index,
        planned.pr_plan.name,
        resume=planned.request.resume,
    ):
        print(f"stage:  {planned.pr_plan.id} {planned.pr_plan.name} [skipped]")
        return None
    record = run_stage(
        planned.pr_plan,
        repo_root=planned.locate.target.root,
        toolkit_root=request.aidt.root,
        runs_root=planned.runs_root,
        state=state,
        logger=planned.logger,
        agents=planned.locate.agents,
        config=planned.preflight.resolved_config,
    )
    print_stage(record, repo_root=planned.locate.target.root, prefix=planned.pr_plan.id)
    if record.status != SUCCEEDED:
        print(f"stage {planned.pr_plan.name} failed: {record.error}", file=sys.stderr)
        return _Stop(1)
    _record_pr(state, planned.locate.target, record)
    if state.pr.get(PR_NUMBER_KEY) is None:
        # I6's postcondition is "the PR exists", and this stage's exit 0 does not prove it:
        # `prompts/pr.md` tells the publisher to stop and fix the failure before committing,
        # and a Pi turn that stops successfully still exits 0. Observed live in
        # `20261207T204536Z-10-OB1.2-implement`, where a red gate made the publisher obey that
        # rule and the run then recorded `succeeded` with no PR — so the chain's `pr_number`
        # token had nothing to resolve and the next step failed instead of this one
        # (docs/specs/08-decisions.md §17 Z90).
        print(
            "stage pr opened no pull request: I6's transcript carries no PR URL, so the "
            "commit/push/PR step did not run (the publisher stops before committing when a "
            "gate is red). Fix the failure the transcript names, then re-run "
            "`aidw implement <task-prompt> --resume --from pr`.",
            file=sys.stderr,
        )
        _mark_failed(state, planned.directory, planned.pr_plan.name)
        return _Stop(1)
    return None


def _phase_post_pr(planned: _Planned) -> _Stop | None:
    """Run the stages declared after I6, in declared order, under the same skip rule.

    Only after a successful (or skipped-because-resumed) I6: a denied gate and a failed I6
    return before this phase, so nothing declared after I6 runs on either — exactly as a
    trailing stage did not exist before E4.5b. Their full-plan positions are
    ``pr_index + offset``, so a resume/``--from`` decision is index-correct.
    """
    for offset, spec in enumerate(planned.post_pr, start=1):
        if not _should_run(
            planned.state,
            planned.from_index,
            planned.pr_index + offset,
            spec.name,
            resume=planned.request.resume,
        ):
            print(f"stage:  {spec.id} {spec.name} [skipped]")
            continue
        record = run_stage(
            spec,
            repo_root=planned.locate.target.root,
            toolkit_root=planned.request.aidt.root,
            runs_root=planned.runs_root,
            state=planned.state,
            logger=planned.logger,
            agents=planned.locate.agents,
            config=planned.preflight.resolved_config,
        )
        print_stage(record, repo_root=planned.locate.target.root, prefix=spec.id)
        if record.status != SUCCEEDED:
            print(f"stage {spec.name} failed: {record.error}", file=sys.stderr)
            _mark_failed(planned.state, planned.directory, spec.name)
            return _Stop(1)
    return None


def _phase_record(planned: _Planned) -> int:
    """Record the terminal success state, write the run artifacts and report completion."""
    _write_artifacts(planned.directory, planned.state, planned.preflight.branch)
    planned.state.status = SUCCEEDED
    planned.state.resume = {"next_stage": None}
    save(planned.directory, planned.state)

    print("implement workflow complete")
    print(f"branch: {planned.preflight.branch}")
    if planned.state.pr.get("url"):
        print(f"pr:     {planned.state.pr['url']}")
    return 0
