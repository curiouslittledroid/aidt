"""``aidw prompt`` — task prompt generation and review (docs/specs/04-workflows.md §8.1).

Stages:

0. ``preflight``        — agent ``preflight`` (07-C8.2, docs/specs/08-decisions.md §17 Z61) runs **before** branch
                          setup and **before** ``create_run``, in the control worktree, as the
                          preflight ladder's last rung: it reads the roadmap entry plus every
                          spec section the entry cites (the ``P2`` evidence bundle's own
                          enumerators, composed into the stage's ``extra``) and writes
                          ``<paths.implementation_results_dir>/<phase>-<task>/preflight-report.md``.
                          The report states a bare ``Verdict:`` (``READY`` / ``NEEDS A DECISION
                          FIRST`` / ``BLOCKED``), enumerates every seam the entry's ``Done when``
                          implies as a numbered decision with its options, default, pin and
                          costs, and covers the ``Done when`` block verbatim.
                          :func:`_preflight_report_gaps` validates it before any verdict is acted
                          on (exit 3 naming every defect); ``NEEDS A DECISION FIRST`` refuses at
                          exit 2 and ``BLOCKED`` at exit 3, both before any branch, run record or
                          prompt file exists. On ``READY`` the report moves into the task
                          worktree and is committed with the prompt; a move that cannot happen
                          blocks the run at exit 3 (never authoring a prompt without the report).
1. ``task-prompt``      — agent ``task-author`` writes ``docs/task-prompts/<phase>-<task>-prompt.md``
                          in the AIDT-created task worktree; AIDT commits the reviewed
                          prompt after the loop. Immediately after the author, the
                          workflow measures that just-generated file against the
                          conciseness budget (``prompts/task-prompt.md``): every produced
                          prompt gets a ``budget:`` count line, an over-budget prompt warns
                          and names its longest requirement, and ``--strict`` refuses
                          (exit 1, ``FAILED``, no gate) before the review loop (L5.3,
                          docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §14).
2. ``task-review-N``    — agent ``task-reviewer`` reviews the prompt (read-only); N starts at 1.
                          Every round receives a pointer to its own evidence bundle
                          (``<run_dir>/stages/<stage>.evidence.md``, L2.4); rounds 2+ also
                          receive a delta brief (``extra=``): a per-finding resolution
                          instruction, the previous review verbatim, and a real ``git diff``
                          of the prompt since that review (L2.3).
3. ``task-review-fixes`` — repeated (bounded) rework when the review requests changes. One
                          stage per blocking (must-fix/should-fix) finding, plus one combined
                          stage for the non-blocking could-fix findings; a single combined stage
                          carrying the whole review when it does not parse into findings. The
                          budget is ``max_revisions`` (CLI ``--max-revisions``, default 3);
                          ``max_revisions - 1`` fix batches run and the ``max_revisions``-th
                          review is review-only (the terminal review), so a review is always the
                          last stage for a non-approving prompt. Every fix
                          stage also receives a pointer to its own evidence bundle (L2.4),
                          and its input prompt is snapshotted to
                          ``<run_dir>/stages/<stage>.prompt.md`` before it runs (L3.3).
4. ``task-review-reconcile-N`` — one stage per fix batch, after the batch and before the
                          next review. It uses the ``task-fixer`` agent with
                          ``prompts/task-review-fixes.md`` and an ``extra=`` that carries the
                          whole review plus that batch's combined diff (L3.4).
5. optional gate ``approve-task-prompt``. Every verdict-bearing exit — approve,
                          human-deny, terminal ``Request changes`` and ``Blocked`` —
                          records that gate (``decision`` stays ``approved``/``denied``)
                          with a per-round ``key=value`` summary in ``detail``, writes
                          the same summary to ``run.log`` and stdout, and prints one
                          per-round findings/fixes line (L4.2, docs/specs/05-run-state.md §§9.2, 9.3).
                          Verdict-less exits record no gate and no summary.

A real run requires the configured base branch (``repo.base_branch``) checked out in the
control worktree and a clean working tree. It then refuses (exit 4) when an earlier task in
the same roadmap phase file is unticked, unless ``--allow-incomplete-prereqs``
is given, then refuses (exit 3) when a spec section the entry cites is missing, not
uniquely locatable or empty (G1.2: a local, Pi-free check of both citation channels through
the one enumerator the evidence bundle uses; G1.3 extends the ``Design N`` channel with the
optional ``paths.specs_dir``, resolving the numbered document and the sections in its own
window), and then fetches ``origin`` and refuses
(exit 4) when the base branch is behind or diverged from ``origin/<base>``; ``--no-fetch``
skips both the fetch and the comparison. A ``--dry-run`` reports each of those findings as a
note and never refuses.
It derives the branch/worktree name from ``repo.branch_pattern`` and **locates** the task
worktree before the author stage, creating it only when none exists; a malformed pattern is
a usage error (exit 2) and a git refusal is exit 4, both before any stage or run state
(EXTRACTION.md §3.2/§3.4). A re-run or a resume finds the worktree an earlier run created
(``git.add_worktree`` returns ``None`` for an already-checked-out branch), so a located
worktree is reused: a resume always proceeds in the failed run's own tree, while a fresh
re-run reuses it only when it is clean and otherwise refuses (exit 4) printing the two
commands that clear it (H1.2, docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §13).
A ``--dry-run`` plans the stages without those preconditions, reports the incomplete
predecessors and the planned ``worktree add``, and never touches the network or creates a
worktree.

Resumability (H1.2, docs/specs/05-run-state.md §9.4) mirrors ``aidw implement``: ``--resume`` reads the latest
**prompt** run for the derived branch, prints its completed stages and confirms before
continuing; ``--from <stage>`` re-runs that stage and everything after it. A failed run
stamps ``state.resume.next_stage`` at every ``return 1`` site and a run that succeeds clears
it; a *blocked* run records none (docs/specs/05-run-state.md §9.3). A resume keeps
the run's single id and appends to the same ``state``: the loop's in-memory counters are
reconstructed from the recorded stage records (``review_index``/``revisions`` from the stage
names, each round's fix batch re-parsed from that round's recorded review ``.out.txt``), so
no author or review stage is re-run to recover them and no ``FixBatch`` or baseline diff is
fabricated. ``--dry-run`` always plans the fresh author + ``task-review-1`` baseline — never
a resumed plan — exactly as ``implement.py`` layers the same flags.

A **blocked** run's forward path is H1.3's, scoped by the shape of the block (docs/specs/05-run-state.md §9.4).
A *review-loop* block — a blocked run holding the loop's own `denied`
``approve-task-prompt`` gate (``mechanism == "review-loop"``: the terminal `Request
changes`, a `Blocked` verdict, or M2's approve-with-blocking-findings) — continues with
``--resume``: the same loop, in the same run id and worktree, under an *extended* budget of
one added review round (``state.task["effective_max_revisions"]``), so the recorded round's
findings finally get their fix batch and reconcile and the added review is terminal (L4.1).
An author-``blocked:`` run, a human-gate denial, and the two **classification** stops
(``spec-gap`` / ``unclassified``, G1.1) hold no terminal review whose findings a fix batch
could take, so ``--resume`` keeps H1.2's exit-3 refusal naming the recorded reason.
``--from-prompt <path>`` is either shape's path: it copies the operator's content into the
canonical prompt path (refusing exit 4 when the blocked run left uncommitted edits there,
docs/specs/06-configuration.md §13), records its provenance in ``state.task["from_prompt"]``, and re-runs the review
loop from ``task-review-1`` under the resolved ``max_revisions``. A blocked continuation whose
task worktree is gone refuses exit 4 naming the run, the missing worktree and the re-author
command; it never re-authors silently.
Before any of that — and regardless of ``--dry-run`` — the target repo's
``<target>/aidw/config.yaml`` is loaded and resolved (E3.2): its ``max_revisions`` is the
budget under the CLI flag, and a config carrying validation ERRORs refuses with
``format_issues`` on stderr and exit 2 rather than silently resolving to
``DEFAULT_MAX_REVISIONS`` (docs/specs/06-configuration.md §12, H8; EXTRACTION.md §3.4). A config this toolkit
cannot *understand* refuses at the same site and with the same contract (E3.3, D10):
:func:`aidw.target_config.check_compatibility` reports a ``schema_version`` newer than
``SUPPORTED_SCHEMA_VERSION`` or an unsatisfied ``requires_toolkit`` pin, and the issues go
to stderr with exit 2 before ``load_tasks``/``derive_branch_name``, so the run leaves no
state, branch or worktree (EXTRACTION.md §3.11 "refuses to run"). Both of those refusals
live once, in :func:`aidw.target_config.resolve_workflow_config`, which all five workflows
share so they cannot drift (E4.3), and reach them through the shared preflight ladder
(:func:`aidw.workflows.preflight.run_preflight`, 06-M1.4/Z23(b)).

Every stage of every round — the author, each review, each fix stage and each reconcile —
comes from :func:`aidw.runner.plan_stages` over the ``aidw.stage_registry`` defaults, with
the target repo's ``prompt:`` overlay applied (E4.3, EXTRACTION.md §3.5). The loop
re-expands per round as real verdicts accumulate, so there is no hand-built stage list here;
the runtime-only parts (the L2.4 evidence pointer, the brief payloads, the L3.3 snapshots)
stay workflow-side and are composed in front of the registry's body text.
The same preflight then refuses (exit 2, stderr) when a resolved ``paths:`` read-path does
not exist in the target — by default or by config, since D17's defaults are Mythical
Forge's layout (E3.7, §3.4 "Configured read-paths must exist"). Every issue names the
field and the resolved path, so the operator sees what to create or override; there is no
fallback and no agent-side improvisation.
When the author's first output line is ``blocked: <reason>`` the run ends ``blocked``
(exit 3) with the reason in the run log and on stderr; the created task worktree and any
uncommitted change under ``docs/task-prompts/`` in it are reported, never repaired
(docs/specs/06-configuration.md §13, L1.3).
The approval gate is off by default; pass ``--require-approval`` to pause for a human decision.

The run lock (``aidw.lock``, EXTRACTION.md §3.2/§3.10) is keyed on the **task worktree**
(``target.root``), acquired after branch setup — located or created first — and released on
every exit path. A resume reuses the failed run's worktree, so its lock key is the same one
the failed invocation held. It is therefore the same key a concurrent
``implement``/``fix``/``review``/``approve`` started in that worktree takes. A dry run
locates and creates no worktree, so it locks the control worktree it plans against.

The body is a phase pipeline (06-M1.9, docs/specs/08-decisions.md §17 Z23(a)): :func:`run` is a short driver
that sequences named module-level ``_phase_*`` functions, each with its own docstring and
line budget, and the revision loop's body lives in :func:`_revise_once` — a
``Continue|Stop`` mini-driver over named round phases. The hoisted helpers the pipeline
calls (``note_from``, ``should_run``, ``execute_fix``) take the run's state as explicit
arguments instead of closing over it, so a phase cannot read a stale value from an
enclosing scope. Only the code's home changed: every refusal, exit code, printed line,
plan and recorded field is the same as before.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from tempfile import mkdtemp

from aidw import __version__, git, lock
from aidw import stage_registry
from aidw.config import AgentConfig, format_issues, load_all
from aidw.findings import (
    ParsedFinding,
    # G1.1: the classification stop surfaces the offending finding(s) in the reviewer's own
    # block format, which is what ``_finding_text_block`` emits (``stage_registry`` reuses it
    # for the delta brief's shrink for the same reason: one re-emitter, no second format).
    _finding_text_block,
    SPEC_GAP,
    # X2.1: the M2 stop speaks the same label the delta brief asks for and the parser reads,
    # and reports how many blocking findings carry no parsed verdict (docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z25).
    RESOLUTION_LABEL,
    findings_summary,
    finding_title,
    parse_review_findings,
    partition_findings,
    unparsed_resolution_count,
)
from aidw.gates import GateOutcome, decide
from aidw.log import NullLogger, RunLogger
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
# ``_gates_section`` and ``resolved_gate_block`` are the single gate-list definitions in
# ``aidw.prompts`` (C1.2/C1.3, docs/specs/03-gates-and-prompts.md §7.3 steps 4-5), so this reader, the stage-prompt
# injection and ``aidw doctor`` cannot drift on the heading set, the resolution order or the
# comparison. ``_gates_section`` is a re-exported shim: the symbol moved to ``aidw.prompts``
# and existing callers/tests keep importing it from here.
from aidw.prompts import (
    gates_section as _gates_section,
    resolved_gate_block,
)
from aidw.report import empty_final_message_error, print_stage
from aidw.roadmap import DONE_RE, TASK_RE, RoadmapTask, find_task, load_tasks
from aidw.runner import StageSpec, plan_stages, run_stage
# G1.3's filename rule lives in the non-workflow ``aidw.specs`` (docs/specs/02-architecture.md §4, docs/specs/08-decisions.md §17 Z23): the
# resolver and ``aidw doctor`` must share one copy, and no CLI inspection may reach into a
# workflow. Re-exported by this import, so ``prompt_workflow.spec_document_number`` (and
# ``_spec_document_matches`` below) keep working unchanged.
from aidw.specs import spec_document_number
# ``DEFAULT_MAX_REVISIONS`` lives in ``aidw.target_config``, its single home (design
# §12/H8). The direction must not be reversed: ``target_config`` is the low-level config
# module, and importing this workflow module from it would be an import cycle.
from aidw.target_config import (
    DEFAULT_MAX_REVISIONS,
    ConfigOverrides,
    ResolvedConfig,
    agent_configs_override,
    config_identity,
    validate_paths,
)
from aidw.state import (
    BLOCKED,
    FAILED,
    RUNNING,
    SUCCEEDED,
    GateRecord,
    RunState,
    StageRecord,
    PLANNED_RUN_DIR_TEXT,
    create_run,
    list_runs,
    new_run_id,
    planned_run,
    resume_line,
    run_dir,
    save,
    utcnow_iso,
)
from aidw.verdict import APPROVE, BLOCKED as VERDICT_BLOCKED, parse_verdict
# ``derive_branch_name`` and ``resolve_prompt_argument`` are ``implement``'s pure
# derivations, shared rather than copied (E2.6/X3.2): the branch name both workflows
# derive, and the one worktree-first path rule ``--from-prompt`` applies to the file an
# operator supplies (X3.2 req 3).
from aidw.workflows.implement import derive_branch_name, resolve_prompt_argument
from aidw.workflows.preflight import (
    RUNG_STAGE_LIST,
    PreflightResult,
    run_preflight,
)

GATE = "approve-task-prompt"

#: Gate mechanisms for the two fail-closed classification stops (G1.1, docs/specs/04-workflows.md §8.1). Both
#: are deliberately **not** ``review-loop``: :func:`review_loop_block` keys W1's fix-cycle
#: ``--resume`` continuation on that mechanism, and handing a spec-gap (or an unclassifiable
#: review) straight back to the fixer is exactly the behaviour this stop removes.
SPEC_GAP_MECHANISM = SPEC_GAP
UNCLASSIFIED_MECHANISM = "unclassified"

#: Remote the base-branch preflight fetches (L1.1, docs/specs/04-workflows.md §8.1). Full ``git fetch origin``
#: keeps ``refs/remotes/origin/<base>`` current; a partial refspec would not.
REMOTE = "origin"

#: Exit code for a preflight/safety refusal (docs/specs/06-configuration.md §14).
EXIT_REFUSED = 4

#: The revision budget, and the number of revision slots (docs/specs/06-configuration.md §12).
#: ``max_revisions`` (CLI ``--max-revisions``, default 3): ``max_revisions - 1`` fix batches
#: run (one stage per blocking finding, one combined stage for the could-fix findings) and
#: the ``max_revisions``-th review is review-only (the terminal review), so a review is always
#: the last stage for a non-approving prompt. A residual `Request changes` after that terminal
#: review fails closed (``BLOCKED``, exit 3) with the findings on stderr — a reviewer that
#: keeps requesting changes must not have its last fixes accepted unreviewed. A `Blocked`
#: verdict short-circuits earlier and still fails closed, since it means a human must settle
#: a material ambiguity. The floor default is ``DEFAULT_MAX_REVISIONS``, imported above from
#: its single home; the effective value is resolved in :func:`run` via ``resolve_config``:
#: CLI flag > target config > ``DEFAULT_MAX_REVISIONS``.

#: Note used when the two prompt snapshots are byte-identical, so the reviewer is not left
#: wondering whether a diff section went missing.
#: The delta-brief and reconcile wording itself lives in ``aidw.stage_registry`` since E4.3
#: (``DELTA_BRIEF_INSTRUCTION``/``RECONCILE_INSTRUCTION``/``DIFF_UNAVAILABLE`` and the pure
#: ``render_delta_brief``/``render_reconcile``); this workflow now only produces the diff
#: that those renderers embed, so the text has exactly one home.
_DIFF_EMPTY = "The prompt is unchanged since the previous review."

#: Temp-directory prefix for the two stable-named diff snapshots. The directory is
#: removed in a ``finally`` on every path; it is never the run directory (L3.3 owns
#: ``stages/<stage>.prompt.md`` snapshots).
_DIFF_TMP_PREFIX = "aidw-prompt-diff-"


def _capture_prompt(path: Path) -> str | None:
    """The prompt's current content, or ``None`` when it cannot be read (L2.3).

    The baseline is captured in memory after a review's verdict and before that round's
    fix stages run. ``_commit_reviewed_prompt`` runs only once after the loop, so there
    are no per-round commits and a bare ``git diff -- <path>`` would be cumulative; a
    capture-then-diff makes round N's diff exactly the previous fix batch's net effect.
    """
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def _no_index_diff(directory: Path, name: str) -> tuple[int, str, str]:
    """Run ``git diff --no-index`` from ``directory`` under stable relative names.

    Running from the temp directory keeps both path arguments deterministic, so the
    ``diff --git a/baseline/<name> b/current/<name>`` header is identical across rounds
    and runs — the brief must never carry a random ``/tmp/...`` path. ``git diff``
    reports differences as exit code 1, so callers must accept ``{0, 1}`` as success; the
    ``code == 0`` guards in :mod:`aidw.git` (``diff_stat``/``changed_files``) would drop
    exactly the diff this brief exists for. ``GIT_DIR``/``GIT_WORK_TREE`` are removed from
    the environment so a caller's repository context cannot redirect the comparison.
    """
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
    }
    return git._git_out(
        directory,
        ["diff", "--no-index", f"baseline/{name}", f"current/{name}"],
        env=environment,
    )


def _prompt_diff(baseline: str, current: str, *, name: str) -> str | None:
    """A real unified diff between two prompt snapshots, or ``None`` (L2.3).

    Never hand-builds a summary: both snapshots are written under stable names into a
    ``tempfile`` directory (not the run directory) and compared with ``git diff --no-index``.
    Exit 0 (identical) and exit 1 (differences) are both success; anything else is a failed
    invocation, which warns on stderr and returns ``None`` so the caller degrades the
    brief instead of failing the run. The temp directory is removed in a ``finally`` on
    every path, so a multi-round run leaves no residue.
    """
    directory = Path(mkdtemp(prefix=_DIFF_TMP_PREFIX))
    try:
        for sub, text in (("baseline", baseline), ("current", current)):
            (directory / sub).mkdir()
            (directory / sub / name).write_text(text, encoding="utf-8")
        code, out, err = _no_index_diff(directory, name)
        if code not in (0, 1):
            reason = next(
                (line.strip() for line in err.splitlines() if line.strip()),
                "git diff failed",
            )[:300]
            print(
                f"warning: could not render the prompt diff for this review round "
                f"({reason}); the delta brief names it unavailable.",
                file=sys.stderr,
            )
            return None
        if code == 0:
            return _DIFF_EMPTY
        return out.rstrip("\n")
    except OSError as exc:
        print(
            f"warning: could not stage the prompt diff for this review round "
            f"({exc}); the delta brief names it unavailable.",
            file=sys.stderr,
        )
        return None
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def _brief_diff(
    *,
    index: int,
    baseline: str | None,
    current: str | None,
    rel: str,
    verb: str,
    brief_name: str,
) -> str | None:
    """The diff payload a delta/reconcile brief embeds, or ``None`` when unavailable (L2.3/L3.4).

    Only the workflow has the two prompt snapshots (a captured baseline plus the prompt as
    it stands now), so producing the diff is its job; the *wording* around it is the
    registry's (:func:`aidw.stage_registry.render_delta_brief`/
    :func:`~aidw.stage_registry.render_reconcile`). ``None`` is passed through as-is, which
    those renderers turn into an explicit unavailable note — never a silently empty diff
    section. ``verb``/``brief_name`` only shape this warning.
    """
    if baseline is None or current is None:
        print(
            f"warning: could not read the reviewed prompt `{rel}` to {verb} review "
            f"round {index}; the {brief_name} names the prompt diff unavailable.",
            file=sys.stderr,
        )
        return None
    return _prompt_diff(baseline, current, name=Path(rel).name)


# ---------------------------------------------------------------------------
# Evidence bundle (L2.4, docs/specs/04-workflows.md §8.1; EXTRACTION.md §3.8 / D16)
# ---------------------------------------------------------------------------

#: Note for a bundle section whose source could not be read. It is a normal degraded
#: state, never an error: the agent is told the evidence is missing rather than the run
#: being marked failed (L2.4, requirement 4).
_EVIDENCE_UNAVAILABLE = "unavailable — could not be read"

#: A field bullet inside a roadmap task entry (``  - Tests:``). The full ``Done when:``
#: block ends at the next field bullet, because that bullet introduces a different field.
_FIELD_BULLET_RE = re.compile(r"^  - [A-Za-z][\w ]*:")

#: A markdown filename token inside a task's citation detail (``EXTRACTION.md``).
_DOC_TOKEN_RE = re.compile(r"[A-Za-z0-9_.\-]+\.md")

#: A backticked code span naming a document by repo-relative **path** (G1.4): its text
#: contains a ``/`` and ends in ``.md``. Group 1 is the path *without* the backticks — what
#: ``_locate_doc`` receives and the label renders — while the match span includes the
#: closing backtick, so the merged scan can never also emit the span's last space-delimited
#: segment (``Manager.md``) or an inner ``Design N`` token, and the section window starts
#: after the span (roadmap-format.md §8.2). Spans whose text carries no ``/`` are not path
#: tokens: they fall through to the basename rule, byte-identically to before.
_DOC_PATH_TOKEN_RE = re.compile(r"`(?=[^`\n]*/)([^`\n]*?\.md)`")

#: The version-control and dependency directories a document search never descends into
#: (G1.4). Filtered from the git enumeration as well as from the non-git walk, so a
#: *tracked* file under one of them stays pruned instead of becoming searchable merely
#: because git tracks it (roadmap-format.md §8.2: the directories pruned today stay pruned).
_PRUNED_DIRS = frozenset({".git", ".venv", "node_modules"})

#: A section marker (``§3.8``) and a decision id (``D16``) inside a citation window.
_SECTION_RE = re.compile(r"§\s*(\d+(?:\.\d+)?)")
_DECISION_RE = re.compile(r"\bD\d+\b")

#: A ``Design N`` citation token inside a task's citation text. The same shape
#: ``aidw.roadmap.CITATION_RE`` collects; here it is one half of the merged citation-token
#: scan whose windows the preflight and the evidence bundle share (G1.3 req 3).
_DESIGN_TOKEN_RE = re.compile(r"Design\s+\d+(?:\.\d+)?")

#: One citation token of **either** channel (``Design N``, a backticked path span, or a
#: bare ``<NAME>.md``) in a task's citation text. Windows are measured on one merged scan,
#: never on two separate scans, so a ``§`` following a ``Design N`` belongs to that
#: citation and not to the next file's window (G1.3 req 3). The path alternative comes
#: first so a backticked span is one non-overlapping match covering its own inner tokens
#: (G1.4 req 1); only group 1 (the path text) is ever set, by that alternative alone.
_CITATION_TOKEN_RE = re.compile(
    rf"{_DOC_PATH_TOKEN_RE.pattern}|{_DESIGN_TOKEN_RE.pattern}|{_DOC_TOKEN_RE.pattern}"
)

#: A markdown heading's numbering (``### 3.8 Task-prompt format ...``).
_HEADING_NUMBER_RE = re.compile(r"^#+\s+(\d+(?:\.\d+)?)\b")


def _roadmap_lines(
    repo: TargetRepo, entry: RoadmapTask, *, roadmap_dir: str
) -> list[str] | None:
    """Re-read the entry's own roadmap file, or ``None`` when it cannot be read.

    ``roadmap_dir`` is the resolved ``paths.roadmap_dir`` (D15/D17): the second consumer
    of the roadmap directory (roadmap-format.md §6, "two readers"), so it must follow the
    same configured location the entry was parsed from rather than a fixed path. It is
    joined against ``repo`` — the tree the stage runs in — and an absolute value wins.
    """
    try:
        return (
            (repo.root / roadmap_dir / entry.file)
            .read_text(encoding="utf-8")
            .splitlines()
        )
    except OSError:
        return None


def _done_when_block(lines: list[str], task_index: int) -> str:
    """The full ``Done when:`` block for the task at ``task_index`` (L2.4).

    ``RoadmapTask.done_when`` is filled from the first physical line only, so a
    multi-line ``Done when:`` (L2.4's own is four lines) truncates to a fragment. This
    re-reads the entry's line and keeps every continuation line up to the first blank
    line, the next ``  - <Word>:`` field bullet, the next task line, or a heading.
    """
    index = task_index
    while index < len(lines):
        if index > task_index and (
            lines[index].startswith("#") or TASK_RE.match(lines[index])
        ):
            return _EVIDENCE_UNAVAILABLE
        if DONE_RE.match(lines[index]):
            break
        index += 1
    if index >= len(lines):
        return _EVIDENCE_UNAVAILABLE

    block = [lines[index].rstrip()]
    index += 1
    while index < len(lines):
        line = lines[index]
        if (
            not line.strip()
            or line.startswith("#")
            or TASK_RE.match(line)
            or _FIELD_BULLET_RE.match(line)
        ):
            break
        block.append(line.rstrip())
        index += 1
    return "\n".join(block)


def _task_citation_inputs(
    repo: TargetRepo, entry: RoadmapTask, *, roadmap_dir: str
) -> tuple[str, str]:
    """The entry's own line and full ``Done when:`` block (L2.4; G1.2 shares them).

    One reader for the two consumers that must agree about what an entry cites: the
    ``P2`` evidence bundle (``_render_evidence_bundle``) and the cited-spec preflight
    (:func:`_spec_feasibility_gaps`). Both start from the same ``_roadmap_lines`` re-read
    of ``entry.file`` and the same ``entry.line - 1`` index, so a citation the bundle shows
    is a citation the preflight checked.
    """
    lines = _roadmap_lines(repo, entry, roadmap_dir=roadmap_dir)
    index = entry.line - 1
    if lines is None:
        return "", _EVIDENCE_UNAVAILABLE
    done_block = _done_when_block(lines, index)
    task_line = lines[index] if index < len(lines) else ""
    return task_line, done_block


@dataclass(frozen=True)
class _LocatedDoc:
    """The outcome of resolving one document citation token (G1.4).

    ``path`` is the located file; ``candidates`` is non-empty **only** for the ambiguous
    cause and holds every matching path repo-relative and sorted, which is exactly what the
    ambiguity message prints. Neither is set for the absent cause: a token that names no
    file, or names a path that is absolute, escapes the root through ``..``, or is not a
    file at all. The enumerator carries that cause onto :class:`_CitedSpec`, so the preflight
    and the ``P2`` bundle report the two outcomes distinctly from one reading.
    """

    path: Path | None = None
    candidates: tuple[str, ...] = ()


def _is_pruned(relative: str) -> bool:
    """Whether a repo-relative path sits **under** one of :data:`_PRUNED_DIRS`.

    Only directories are pruned, so the check drops the last component: a file whose own
    name is ``.venv`` stays a candidate.
    """
    return any(part in _PRUNED_DIRS for part in Path(relative).parts[:-1])


def _walked_paths(root: Path) -> list[str]:
    """Every file under ``root``, repo-relative, skipping :data:`_PRUNED_DIRS` (G1.4).

    The enumeration of last resort: it answers only for a tree that is not a git working
    tree at all (the plain-directory unit fixtures, and a target an operator pointed at
    without git). The exclusion list is the one the walk always applied, kept in one place
    so both enumerations answer one question with one rule.
    """
    paths: list[str] = []
    for directory, children, files in os.walk(root):
        children[:] = [child for child in children if child not in _PRUNED_DIRS]
        for name in files:
            paths.append((Path(directory) / name).relative_to(root).as_posix())
    return paths


def _git_kept_paths(repo: TargetRepo) -> list[str] | None:
    """Every repo-relative path git keeps under ``repo.root``, or ``None`` outside git.

    One spawn per preflight, hoisted out of the per-token loop (G1.4 req 4; AGENTS.md's
    git-spawn budget): ``--cached`` contributes tracked files and
    ``--others --exclude-standard`` untracked-but-not-ignored ones in one invocation, so a
    gitignored build cache holding a second copy of a cited filename is not a candidate while
    an untracked copy still is. ``-z`` keeps a path containing spaces intact — the whole
    point of the path citation form. :data:`_PRUNED_DIRS` is filtered here rather than left
    to gitignore: a tracked file under one of them must stay pruned. The spawn reuses
    :func:`aidw.git._git_out` (the module's one git-spawn seam, already used by
    :func:`_no_index_diff`) so a missing git reports an exit code instead of raising.

    ``None`` means "not a git working tree" — ``repo.git_dir`` does not exist, which is the
    plain directory the pure unit fixtures build; there "what git keeps" has no answer and
    the caller walks with the same pruning. A *present* git directory that cannot answer
    yields ``[]`` instead, so a broken checkout makes a basename token unlocatable (a gap)
    rather than silently re-admitting the gitignored copies this enumeration exists to
    exclude. That is deliberately not a silent walk fallback.
    """
    if not repo.git_dir.exists():
        return None
    code, out, _error = git._git_out(
        repo.root, ["ls-files", "--cached", "--others", "--exclude-standard", "-z"]
    )
    if code != 0:
        return []
    return [path for path in out.split("\0") if path and not _is_pruned(path)]


def _locate_doc(root: Path, token: str, kept: list[str] | None) -> _LocatedDoc:
    """Resolve one document citation token against ``root`` (roadmap-format.md §8.2).

    Two forms, never a fallback from one to the other:

    * A token containing a ``/`` names **one** repo-relative path (G1.4). It is refused —
      never retried as a basename search — when it is absolute, carries a ``..`` component
      (which can escape the root, so the exact-path form refuses it rather than normalising
      it) or is not a file. The escape is checked before existence, so a path outside the
      root stays refused even when it happens to exist on disk. Existence for this form is
      ``is_file()``: unlike the basename search there is nothing to disambiguate, and the
      token is an explicit statement about the tree.
    * A token with no ``/`` keeps the unique-basename search, but over ``kept`` — what git
      keeps — so a gitignored cache copy cannot turn a correct citation into an ambiguity.
      ``kept is None`` is a tree that is not a git working tree, where the walk with the same
      pruned directories is the only enumeration available.

    Several matches are the ambiguous cause, carrying every candidate sorted; none are the
    absent cause. The caller renders both distinctly, so an absent citation never reads as a
    duplicate.
    """
    if "/" in token:
        named = Path(token)
        if named.is_absolute() or ".." in named.parts:
            return _LocatedDoc()
        path = root / named
        return _LocatedDoc(path=path) if path.is_file() else _LocatedDoc()

    paths = _walked_paths(root) if kept is None else kept
    matches = tuple(sorted(path for path in paths if Path(path).name == token))
    if len(matches) == 1:
        return _LocatedDoc(path=root / matches[0])
    return _LocatedDoc(candidates=matches) if matches else _LocatedDoc()


def _decision_section(text: str, decision: str) -> str | None:
    """The section number of the heading naming ``decision`` (``D16`` → ``§3.8``)."""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("#"):
            continue
        if not re.search(rf"\b{re.escape(decision)}\b", stripped):
            continue
        match = _HEADING_NUMBER_RE.match(stripped)
        if match:
            return f"§{match.group(1)}"
    return None


#: The two, deliberately distinct ways a document citation fails to resolve (G1.4 req 5;
#: roadmap-format.md §8.2). The old single string made a correct spaced-path citation look
#: like a duplicate and cost a diagnosis round (the task entry's ``Notes``), so the cause
#: travels on :class:`_CitedSpec` and both consumers print the same two messages from it.
_CAUSE_ABSENT = "absent"
_CAUSE_AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class _CitedSpec:
    """One cited spec reference, after both citation channels are enumerated (G1.2/G1.3).

    ``path`` is the file the citation names — ``repo.root / "design.md"`` for the
    ``Design N`` channel when no ``paths.specs_dir`` is declared (that file need not
    exist; the checker reports it), the one resolved spec document when it is, and the
    located file for a ``<NAME>.md`` token — or ``None`` when the reference could not be
    resolved. ``relative`` is the path the evidence bundle prints (repo-relative where
    possible), and ``section`` is the cited (or decision-resolved) section number exactly
    as the citation writes it, so the bundle prints it verbatim while
    :func:`_spec_feasibility_gaps` compares it canonically; ``decision`` is set when the
    section came from a ``D<nn>`` id rather than a literal ``§N``.

    G1.3 adds two document-level states: ``problem`` carries a reason the *document*
    itself could not be resolved (zero or several candidate files, the resolved directory
    named by ``relative``), and ``document_level`` marks a bare ``Design N`` in
    specs-directory mode, whose claim is only that the resolved document exists and holds
    content — never that it carries a ``## N`` heading (the document *is* ``N``).

    G1.4 adds the ``<NAME>.md`` channel's two unresolved causes: ``cause`` is
    :data:`_CAUSE_ABSENT` or :data:`_CAUSE_AMBIGUOUS`, and ``candidates`` carries the
    ambiguous cause's every match, repo-relative and sorted. Both consumers render them
    through :func:`_unlocated_message`, so the preflight and the ``P2`` bundle cannot spell
    the same failure differently.
    """

    label: str
    relative: str
    path: Path | None
    section: str | None = None
    decision: str | None = None
    problem: str | None = None
    document_level: bool = False
    cause: str | None = None
    candidates: tuple[str, ...] = ()


def _display_path(root: Path, path: Path) -> str:
    """``path`` relative to ``root`` when it lies inside it, else its absolute spelling."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _unlocated_message(cited: _CitedSpec, root: Path) -> str:
    """The one wording both consumers print for an unresolved document citation (G1.4).

    Rendered from the same :class:`_CitedSpec` fields the enumerator filled (``cause`` +
    ``candidates``), so the ``P2`` bundle and the preflight cannot spell one failure two
    ways — the defect that made an *absent* citation read as an *ambiguous* one. The two
    causes stay distinct because their repairs are: absent names the root searched,
    ambiguous names every candidate path, sorted and repo-relative. The citation token itself
    is the ``{label} →`` prefix both consumers already print.
    """
    if cited.cause == _CAUSE_AMBIGUOUS:
        return (
            f"ambiguous under the repository root {root}: "
            + ", ".join(f"`{candidate}`" for candidate in cited.candidates)
        )
    return f"no such file under the repository root {root}"


def _spec_document_matches(specs_root: Path, number: str) -> list[Path]:
    """Every numbered spec document **directly** in ``specs_root`` (flat scan, G1.3).

    No recursion on purpose: a nested ``Design N`` document is not one of the directory's
    own documents, and walking into subdirectories would silently change the zero/one/many
    result the gap rule depends on. The number comparison reuses :func:`_canonical_number`,
    so a zero-padded citation and an unpadded filename are the same document while a parent
    number never matches a sub-numbered filename. An unreadable/absent directory yields no
    candidates (the caller reports the gap naming the directory); sorted output keeps the
    ambiguity message and the scan deterministic.
    """
    target = _canonical_number(number)
    try:
        children = sorted(specs_root.iterdir())
    except OSError:
        return []
    matches: list[Path] = []
    for child in children:
        if not child.is_file():
            continue
        carried = spec_document_number(child.name)
        if carried is None or _canonical_number(carried) != target:
            continue
        matches.append(child)
    return matches


def _citation_tokens(blob: str) -> list[tuple[int, int, str, str]]:
    """Every citation token in ``blob``, in one pass, as ``(start, end, kind, text)``.

    ``kind`` is ``"design"`` for a ``Design N`` token and ``"document"`` for either
    document form — a bare ``<NAME>.md`` or a backticked path span (G1.4). Both kinds are
    one scan so the window boundaries include the other channel: a ``§`` after ``Design 11``
    and before the next ``.md`` token belongs to the ``Design`` citation (G1.3 req 3).

    A path span is **one** token whose ``end`` is after its closing backtick, so the span
    can never also yield a basename-tail token (``Manager.md``) or an inner ``Design N``
    one, and the window after it starts where the span ends — the token ``text`` is the path
    without the backticks, while the consumed span keeps them (G1.4 req 1; the label and the
    ``_locate_doc`` input are the path, the window boundary is the closing backtick).
    """
    tokens: list[tuple[int, int, str, str]] = []
    for match in _CITATION_TOKEN_RE.finditer(blob):
        if match.group(1) is not None:
            tokens.append((match.start(), match.end(), "document", match.group(1)))
            continue
        text = match.group(0)
        kind = "design" if _DESIGN_TOKEN_RE.fullmatch(text) else "document"
        tokens.append((match.start(), match.end(), kind, text))
    return tokens


def _citation_window(
    blob: str, tokens: list[tuple[int, int, str, str]], position: int
) -> str:
    """The text after token ``position`` up to the next token of either channel."""
    _start, end, _kind, _text = tokens[position]
    window_end = tokens[position + 1][0] if position + 1 < len(tokens) else len(blob)
    return blob[end:window_end]


def _design_windows(
    blob: str, tokens: list[tuple[int, int, str, str]], label: str
) -> list[str]:
    """Every window after a ``Design N`` token spelling ``label`` (possibly none).

    One window per **occurrence**, never only the first, because ``RoadmapTask.citations``
    is the de-duplicated enumerated channel (roadmap-format.md §8): a `Done when` block that
    cites one design twice with two sections — ``(Design 11 §5.3; Design 11 §5)`` — collapses
    to a single ``Design 11`` label, so stopping at the first token silently drops ``§5`` and
    reports no gap for a section that does not exist. Iterating the tokens keeps both
    windows; :func:`_specs_mode_citations` still dedups on the ``(document, section)`` pair,
    so the same pair cited twice is checked and rendered once (roadmap-format.md §8.1: "a
    repeated citation is not checked twice while `§5.3` and `§5` together are two pairs").

    A citation whose token is not literally in the citation text (a caller passing a
    citation explicitly) has no window; that keeps the enumeration byte-identical while
    still letting the merged scan supply the boundaries for the tokens that are there.
    """
    key = " ".join(label.split())
    return [
        _citation_window(blob, tokens, position)
        for position, (_start, _end, kind, text) in enumerate(tokens)
        if kind == "design" and " ".join(text.split()) == key
    ]


def _specs_mode_citations(
    *,
    repo: TargetRepo,
    entry: RoadmapTask,
    blob: str,
    tokens: list[tuple[int, int, str, str]],
    specs_dir: str,
    pairs: set[tuple[object, ...]],
) -> list[_CitedSpec]:
    """The ``Design N`` channel resolved against ``paths.specs_dir`` (G1.3 reqs 2/3).

    One entry per ``(document, section)`` pair: the document comes from the flat scan and
    the sections from the ``§M`` tokens in **that occurrence's** window, so a citation whose
    token is written twice is two windows and each carries its own claim — ``(Design 11
    §5.3; Design 11 §5)`` checks both sections, and an occurrence with no ``§`` token is
    document-level (exists + non-empty) even when a sibling occurrence names a section.
    ``pairs`` is shared across citations, so the same pair cited twice is checked (and
    rendered) once — dedupe is on the pair, never on the token spelling or on the
    occurrence. Zero or several candidates is a gap naming the resolved directory and the
    reason; there is deliberately no fallback to a root ``design.md``.
    """
    specs_root = repo.root / specs_dir
    specs_display = _display_path(repo.root, specs_root)
    cited: list[_CitedSpec] = []
    for citation in entry.citations:
        number = citation.split(maxsplit=1)[-1]
        # A citation passed without its token in the text (a caller handing one in
        # explicitly) opens no window; one empty window keeps the document-level claim.
        windows = _design_windows(blob, tokens, citation) or [""]
        matches = _spec_document_matches(specs_root, number)
        if len(matches) != 1:
            key: tuple[object, ...] = ("gap", specs_display, _canonical_number(number))
            if key in pairs:
                continue
            pairs.add(key)
            problem = (
                f"no spec document numbered {number}"
                if not matches
                else (
                    f"{len(matches)} spec documents numbered {number}: "
                    + ", ".join(path.name for path in matches)
                )
            )
            cited.append(
                _CitedSpec(
                    label=citation,
                    relative=specs_display,
                    path=None,
                    problem=problem,
                )
            )
            continue
        document = matches[0]
        display = _display_path(repo.root, document)
        for window in windows:
            sections = [match.group(1) for match in _SECTION_RE.finditer(window)]
            if not sections:
                key = ("document", display)
                if key in pairs:
                    continue
                pairs.add(key)
                cited.append(
                    _CitedSpec(
                        label=citation,
                        relative=display,
                        path=document,
                        document_level=True,
                    )
                )
                continue
            for section in sections:
                key = ("section", display, _canonical_number(section))
                if key in pairs:
                    continue
                pairs.add(key)
                cited.append(
                    _CitedSpec(
                        label=citation,
                        relative=display,
                        path=document,
                        section=section,
                    )
                )
    return cited


def _cited_specs(
    repo: TargetRepo,
    entry: RoadmapTask,
    task_line: str,
    done_block: str,
    *,
    specs_dir: str | None = None,
) -> list[_CitedSpec]:
    """Enumerate every cited spec reference, in citation order (roadmap-format.md §8).

    The single enumerator the evidence bundle and the cited-spec preflight share (G1.2,
    extended by G1.3), so they cannot drift on what is cited. ``{task_line}\\n{done_block}``
    is scanned **once** for the tokens of both channels, and each citation's window is the
    text after its token up to the next token of either channel.

    - ``Design N`` comes from ``RoadmapTask.citations``. With ``specs_dir`` declared it
      resolves to the one flat ``Design <number> - <title>.md`` document and each ``§M``
      in its window is a ``(document, section)`` pair (G1.3); with ``specs_dir`` unset the
      channel is byte-identical to G1.2 — the document is a root ``design.md`` and the
      section is the citation's own number.
    - ``<NAME>.md`` tokens recovered from the blob resolve in one of two forms (G1.4): a
      backticked span whose text contains a ``/`` names exactly that repo-relative path,
      while a token with no ``/`` keeps the unique-basename search — now over what git
      keeps, enumerated **once** for the whole call, so a gitignored cache copy cannot make
      a citation ambiguous. The section is a ``§N`` taken verbatim from the token's window
      or, failing that, a ``D<nn>`` id mapped to the section of the file's heading that
      names it. An unresolved token carries its cause (``absent`` or ``ambiguous``) and the
      sorted candidates onto :class:`_CitedSpec`, so both consumers print the same two
      messages (:func:`_unlocated_message`).

    The bare ``design.md`` token is skipped because the ``Design N`` channel already covers
    that file (roadmap-format.md §8.2), and a repeated ``<NAME>.md`` token is enumerated
    once, so neither a duplicated reference nor the two channels covering one file can
    report the same citation twice.
    """
    blob = f"{task_line}\n{done_block}"
    tokens = _citation_tokens(blob)

    cited: list[_CitedSpec] = []
    if specs_dir is not None:
        cited.extend(
            _specs_mode_citations(
                repo=repo,
                entry=entry,
                blob=blob,
                tokens=tokens,
                specs_dir=specs_dir,
                pairs=set(),
            )
        )
    else:
        cited.extend(
            _CitedSpec(
                label=citation,
                relative="design.md",
                path=repo.root / "design.md",
                section=citation.split(maxsplit=1)[-1],
            )
            for citation in entry.citations
        )

    seen: set[str] = set()
    document_tokens = [
        (position, token)
        for position, (_start, _end, kind, token) in enumerate(tokens)
        if kind == "document" and token != "design.md"
    ]
    # One git enumeration per call, never one per token (G1.4 req 4; AGENTS.md's git-spawn
    # budget). No document token means no spawn at all: a `Design N`-only entry is unchanged.
    kept = _git_kept_paths(repo) if document_tokens else None
    for position, token in document_tokens:
        if token in seen:
            continue
        seen.add(token)
        window = _citation_window(blob, tokens, position)
        located = _locate_doc(repo.root, token, kept)
        if located.path is None:
            cited.append(
                _CitedSpec(
                    label=token,
                    relative=token,
                    path=None,
                    cause=(
                        _CAUSE_AMBIGUOUS if located.candidates else _CAUSE_ABSENT
                    ),
                    candidates=located.candidates,
                )
            )
            continue
        path = located.path
        relative = path.relative_to(repo.root).as_posix()
        section_match = _SECTION_RE.search(window)
        section: str | None = None
        decision: str | None = None
        if section_match:
            section = section_match.group(1)
        else:
            decision_match = _DECISION_RE.search(window)
            if decision_match:
                decision = decision_match.group(0)
                try:
                    resolved = _decision_section(
                        path.read_text(encoding="utf-8"), decision
                    )
                except OSError:
                    resolved = None
                # ``_decision_section`` returns ``§N``; the number is what is compared.
                section = resolved[1:] if resolved else None
        cited.append(
            _CitedSpec(
                label=token,
                relative=relative,
                path=path,
                section=section,
                decision=decision,
            )
        )
    return cited


def _document_has_content(lines: list[str]) -> bool:
    """Whether a document holds at least one non-blank, non-heading line (G1.3 req 3).

    The document-level analogue of :func:`_section_state`: a file carrying only a title
    and headings documents nothing, exactly as a heading with no body does. It counts
    hash-prefixed prose (``#not a heading``) as content because :func:`_heading_level`
    does.
    """
    return any(_heading_level(line) is None and line.strip() for line in lines)


def _render_cited_specs(
    repo: TargetRepo,
    entry: RoadmapTask,
    task_line: str,
    done_block: str,
    *,
    specs_dir: str | None = None,
) -> str:
    """``Design N`` citations plus the ``<NAME>.md`` doc refs ``RoadmapTask`` drops.

    ``CITATION_RE`` captures only ``Design N`` tokens, so the non-``Design`` doc
    references (``EXTRACTION.md D16``) are recovered by re-reading the task line's
    parenthesised detail and the ``Done when:`` line and mapping each ``<NAME>.md``
    token to file+section — ``§n`` directly, ``D<nn>`` via the heading that names it.
    The enumeration itself is :func:`_cited_specs` (G1.2/G1.3); this function only renders
    it, printing each section number verbatim. With ``specs_dir`` declared it therefore
    renders the resolved document path and every section the preflight checked, from the
    same enumeration, so the bundle and the preflight cannot disagree (G1.3 req 6). An
    unresolved document citation renders :func:`_unlocated_message`'s two causes — the same
    strings the preflight's gaps carry, because both read the same ``_CitedSpec`` fields
    (G1.4 req 5).
    """
    rendered: list[str] = []
    for cited in _cited_specs(
        repo, entry, task_line, done_block, specs_dir=specs_dir
    ):
        if cited.problem is not None:
            rendered.append(f"- {cited.label} → {cited.relative}: {cited.problem}")
        elif cited.path is None:
            rendered.append(
                f"- {cited.label} → {_unlocated_message(cited, repo.root)}"
            )
        elif cited.section:
            rendered.append(f"- {cited.label} → {cited.relative} §{cited.section}")
        else:
            rendered.append(f"- {cited.label} → {cited.relative}")
    return "\n".join(rendered) if rendered else _EVIDENCE_UNAVAILABLE


def _heading_level(line: str) -> int | None:
    """The ``#`` count of an ATX heading line, or ``None`` when it is not one.

    The boundary is :data:`_HEADING_NUMBER_RE`'s — the ``#`` run must be followed by
    whitespace or the end of the line — so ``#not a heading`` and ``#hashtag`` stay body
    prose, as CommonMark's ATX rule has it. Section emptiness depends on it (G1.2 req 2),
    and a laxer test here reported a section whose body is hash-prefixed text as empty.
    """
    stripped = line.strip()
    if not stripped.startswith("#"):
        return None
    hashes = len(stripped) - len(stripped.lstrip("#"))
    if len(stripped) > hashes and not stripped[hashes].isspace():
        return None
    return hashes


def _canonical_number(number: str) -> tuple[int, ...]:
    """A dotted section number as an integer tuple, so leading zeros never matter.

    ``CITATION_RE`` accepts zero-padded citations (roadmap-format.md §8.1), so ``Design 09``
    and ``## 9`` are the same section: compare ``(9,) == (9,)``, never the strings. G1.3's
    spec-document resolver reuses it for the filename's number, so ``Design 04`` and
    ``Design 4 - …`` are one document while ``(20,) != (20, 1)`` keeps a parent citation
    from matching a sub-numbered document. The canonical form lives in these comparisons
    only — the evidence bundle keeps printing the cited number verbatim (G1.2 req 2).
    """
    return tuple(int(part) for part in number.split("."))


def _section_state(lines: list[str], number: str) -> bool | None:
    """Whether the section numbered ``number`` exists, and whether it has content.

    ``None`` — no heading is numbered ``number`` (compared canonically). ``True`` — the
    heading is followed, before the next heading of equal-or-higher level, by at least one
    non-blank, non-heading line. ``False`` — the heading exists but its body holds only
    blank lines and deeper subheadings, so it is an empty section (G1.2 requirement 2).

    "Non-empty" is deliberately not "any text anywhere after the heading": a title
    immediately followed by the next equal-level heading, or by subheadings with no prose,
    documents nothing.
    """
    target = _canonical_number(number)
    for index, line in enumerate(lines):
        level = _heading_level(line)
        if level is None:
            continue
        match = _HEADING_NUMBER_RE.match(line.strip())
        if match is None or _canonical_number(match.group(1)) != target:
            continue
        for body in lines[index + 1 :]:
            body_level = _heading_level(body)
            if body_level is not None and body_level <= level:
                return False
            if body_level is None and body.strip():
                return True
        return False
    return None


def _spec_feasibility_gaps(
    repo: TargetRepo,
    entry: RoadmapTask,
    task_line: str,
    done_block: str,
    *,
    specs_dir: str | None = None,
) -> list[str]:
    """Every cited-spec problem for ``entry``, one gap string per problem (G1.2/G1.3).

    A pure, deterministic, Pi-free preflight for ``aidw prompt`` (docs/specs/04-workflows.md §8.1): it walks
    :func:`_cited_specs` in citation order and reports, per cited reference, a file that
    is absent or ambiguous (two distinct messages since G1.4, naming the root searched and
    the sorted candidates respectively), a ``D<nn>`` id no numbered heading names, a cited
    section number no heading carries, and a section with no content. A bare ``<NAME>.md``
    ref asks only that the file locate uniquely; a backticked path ref asks that the exact
    repo-relative path be a file.

    With ``paths.specs_dir`` declared (G1.3) the ``Design N`` channel is document-mode: zero
    or several candidate documents is a gap naming the resolved directory and the reason,
    each ``§M`` in the citation's window is checked as a section of *that* document, and a
    bare citation is a document-level claim (exists and holds content). Every gap names the
    resolved path and its reason.

    It never judges *whether* the section contradicts the roadmap or whether a
    prerequisite's work exists — that is the author's ``blocked:`` job (docs/specs/04-workflows.md §8.1).
    """
    gaps: list[str] = []
    for cited in _cited_specs(
        repo, entry, task_line, done_block, specs_dir=specs_dir
    ):
        if cited.problem is not None:
            gaps.append(f"{cited.label} → {cited.relative}: {cited.problem}")
            continue
        if cited.path is None:
            gaps.append(f"{cited.label} → {_unlocated_message(cited, repo.root)}")
            continue
        if not cited.path.is_file():
            gaps.append(f"{cited.label} → {cited.relative}: file not found")
            continue
        if cited.decision is not None and cited.section is None:
            gaps.append(
                f"{cited.label} → {cited.relative}: no numbered heading names "
                f"`{cited.decision}`"
            )
            continue
        if cited.section is None:
            if not cited.document_level:
                # A bare ``<NAME>.md``: located uniquely is all it claims.
                continue
            try:
                document = cited.path.read_text(encoding="utf-8").splitlines()
            except OSError:
                gaps.append(f"{cited.label} → {cited.relative}: could not read the file")
                continue
            if not _document_has_content(document):
                gaps.append(f"{cited.label} → {cited.relative}: the document is empty")
            continue
        try:
            lines = cited.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            gaps.append(f"{cited.label} → {cited.relative}: could not read the file")
            continue
        state = _section_state(lines, cited.section)
        if state is None:
            gaps.append(
                f"{cited.label} → {cited.relative}: no heading numbered §{cited.section}"
            )
        elif not state:
            gaps.append(f"{cited.label} → {cited.relative}: §{cited.section} is empty")
    return gaps


def _refuse_spec_gaps(
    entry: RoadmapTask,
    gaps: list[str],
    *,
    repo: TargetRepo,
    specs_dir: str | None,
) -> None:
    """Exit-3 refusal naming the entry and every cited-spec gap (G1.2/G1.3, docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §14).

    Exit 3 is "workflow blocked (needs human)": a missing, unlocatable or empty cited
    section is a spec/roadmap defect only a human can fix, exactly the condition the
    author's ``blocked:`` line reports later and more expensively.

    When the cause is the whole channel — no ``paths.specs_dir`` declared and no root
    ``design.md`` to resolve ``Design N`` against — the refusal appends a remedy line
    naming the config key as the fix (G1.3 req 5). It is appended for that one cause only:
    a section gap inside a present document, or a doc-ref gap, already names its own
    repair and would be misdirected by "declare a specs directory".
    """
    print(
        f"refusing: cannot author `{entry.task}` in `{entry.file}`; a cited spec section "
        "is missing, not uniquely locatable, or empty:",
        file=sys.stderr,
    )
    for gap in gaps:
        print(f"  {gap}", file=sys.stderr)
    print(
        "Repair the cited spec or the roadmap entry — this check is deterministic and "
        "never guesses — then re-run `aidw prompt`.",
        file=sys.stderr,
    )
    if specs_dir is None and not (repo.root / "design.md").is_file():
        print(
            "Remedy: declare `paths.specs_dir` in `aidw/config.yaml`, naming the directory "
            "that holds the numbered spec documents (`Design <number> - <title>.md`), or "
            "commit the root `design.md` the `Design N` channel resolves against.",
            file=sys.stderr,
        )


# ---------------------------------------------------------------------------
# P0's preflight report — verdict vocabulary, completeness checker, lifecycle
# (07-C8.2, docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z61)
# ---------------------------------------------------------------------------

#: The preflight report's file name (prompt-fixed by 07-C8.2's task prompt). Deliberately
#: **not** ``preflight.md``: a ``<NAME>.md`` token inside a roadmap entry resolves by unique
#: basename (roadmap-format.md §8.2, docs/specs/08-decisions.md §17 Z19), and eight
#: ``<implementation_results_dir>/*/preflight.md`` reports already exist in this repo, so an
#: entry spelling its own artifact that way refuses itself at exit 3. The prompt, the
#: workflow and `prompts/task-prompt.md` share this one literal; entries describe the
#: artifact by directory, never by a repeated file name.
PREFLIGHT_REPORT_NAME = "preflight-report.md"

#: The report's verdict vocabulary (requirement 2), read mechanically from a **bare**
#: ``Verdict:`` declaration line. ``aidw.verdict.parse_verdict`` is deliberately not reused:
#: its vocabulary is ``Approve``/``Request changes``/``Blocked`` (docs/specs/09-risks-and-acceptance.md §18, M3) and misses
#: two of these three values.
PREFLIGHT_READY = "READY"
PREFLIGHT_NEEDS_DECISION = "NEEDS A DECISION FIRST"
PREFLIGHT_BLOCKED = "BLOCKED"
PREFLIGHT_VERDICTS = (PREFLIGHT_READY, PREFLIGHT_NEEDS_DECISION, PREFLIGHT_BLOCKED)

#: The four fields every numbered decision must carry (requirement 3).
PREFLIGHT_DECISION_FIELDS = ("Options", "Recommended default", "Pin", "Costs")

#: A coverage fragment's line-break marker. A ``Done when`` block is prose, so its line
#: boundaries carry no meaning of their own; the marker is what lets a line be split into
#: the fragments its seams actually divide on (a line may open two seams) while still
#: reproducing the block byte for byte. It never occurs in a roadmap ``Done when`` block.
COVERAGE_BREAK = "⏎"

#: The entry's own ``Done when`` field label (``  - Done when: ``, tolerating the bold and the
#: bare spellings ``roadmap-format.md`` §7 accepts). The block is quoted with it because that is
#: how the roadmap writes it, but a label is not entry text: a coverage section that reproduces
#: the field's **content** verbatim and omits the label is complete, so both spellings are
#: accepted (docs/specs/04-workflows.md §8.1).
_DONE_WHEN_LABEL_RE = re.compile(r"^\s*(?:-\s*)?\**Done when:?\**\s*", re.IGNORECASE)

#: The report's coverage heading — the last ``##`` section, so a report cannot append a
#: narrative section after the one thing the checker reads.
_COVERAGE_HEADING = "## Coverage"

#: ``Verdict: READY`` on a line of its own. M3's rule (docs/specs/09-risks-and-acceptance.md §18) applied to this
#: vocabulary: only markdown emphasis may surround the label and the value, so a heading, a
#: code span or a sentence that merely mentions the word is never a declaration.
_VERDICT_LABEL = "Verdict:"

#: ``### 3. <title>`` — one numbered decision.
_DECISION_HEADING_RE = re.compile(r"^###[ \t]+(?P<number>\d+)\.[ \t]*(?P<title>\S.*)$")

#: ``- Options: a | b`` — one of a decision's four fields.
_DECISION_FIELD_RE = re.compile(
    r"^[ \t]*[-*][ \t]*(?P<field>"
    + "|".join(re.escape(field) for field in PREFLIGHT_DECISION_FIELDS)
    + r"):[ \t]*(?P<value>.*)$"
)

#: The ``path:Symbol`` pin a decision must carry, as a backticked code span.
_PIN_RE = re.compile(r"`(?P<pin>[^`\s:]+:[A-Za-z_][\w.]*)`")


def preflight_report_rel(config: ResolvedConfig, entry: RoadmapTask) -> str:
    """The preflight report's repo-relative path for ``entry`` (requirement 1).

    ``<paths.implementation_results_dir>/<phase>-<task>/preflight-report.md`` — the
    ``entry.key`` form the shipped implementation-results trees use, so the report sits
    beside the build results the same task later writes. It takes the **resolved** config
    (never a default literal) for the same reason every other consumer does, and it is
    repo-relative because the report is written in the control worktree and then moved to
    the **same** path in the task worktree (requirement 1's lifecycle).
    """
    directory = str(config["paths.implementation_results_dir"].value)
    return (Path(directory) / entry.key / PREFLIGHT_REPORT_NAME).as_posix()


def _declared_preflight_verdict(report: str) -> tuple[str | None, list[str]]:
    """The report's declared verdict plus every defect in the declaration (requirement 2).

    A **bare** line: a markdown heading (``## Verdict: READY``), a code span and a sentence
    that mentions the word are all rejected, and a trailing full stop is tolerated because
    it is punctuation around the value, not part of it. Several declarations are legal only
    when they agree, so a report that states two verdicts is a defect rather than
    last-one-wins — the workflow must never act on a report it had to interpret.
    """
    declared: list[tuple[int, str]] = []
    for number, line in enumerate(report.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "`" in stripped:
            continue
        candidate = stripped.lstrip("*_ ")
        if not candidate.startswith(_VERDICT_LABEL):
            continue
        # Markdown emphasis is decoration (`**NEEDS A DECISION FIRST**.`) and a trailing full
        # stop is punctuation around the value, never part of it; anything else after the
        # label is prose, which leaves the value outside the closed vocabulary below.
        value = (
            candidate[len(_VERDICT_LABEL) :]
            .translate({ord(mark): None for mark in "*_`"})
            .strip()
            .rstrip(".")
            .strip()
        )
        declared.append((number, value))
    if not declared:
        return None, [
            "no bare `Verdict:` line: state exactly one of "
            + ", ".join(PREFLIGHT_VERDICTS)
            + " on a line of its own"
        ]
    values = {value for _number, value in declared}
    defects: list[str] = []
    for number, value in declared:
        if value not in PREFLIGHT_VERDICTS:
            defects.append(
                f"line {number}: `Verdict: {value}` is not one of "
                + ", ".join(PREFLIGHT_VERDICTS)
            )
    if len(values) > 1:
        defects.append(
            "contradictory `Verdict:` lines ("
            + "; ".join(f"line {number}: {value}" for number, value in declared)
            + "): a report states one verdict"
        )
    unique = sorted(values)
    verdict = unique[0] if len(unique) == 1 else None
    if verdict is not None and verdict not in PREFLIGHT_VERDICTS:
        verdict = None
    return verdict, defects


def _report_decisions(
    lines: list[str],
) -> tuple[dict[int, dict[str, str]], list[str]]:
    """Every numbered decision's fields, plus the defects in how they are declared.

    A decision is a ``### <n>. <title>`` heading followed by its four fields. The heading
    form (rather than a list item) keeps the numbering out of the way of the coverage
    dispositions that reference it, and a duplicate number is a defect because
    ``decision <n>`` would then be ambiguous.
    """
    decisions: dict[int, dict[str, str]] = {}
    defects: list[str] = []
    current: dict[str, str] | None = None
    current_number: int | None = None
    for number, line in enumerate(lines, 1):
        heading = _DECISION_HEADING_RE.match(line)
        if heading is not None:
            index = int(heading.group("number"))
            if index in decisions:
                defects.append(f"decision {index} is declared twice (line {number})")
            current = {}
            current_number = index
            decisions[index] = current
            continue
        field = _DECISION_FIELD_RE.match(line)
        if field is None:
            continue
        name = field.group("field")
        if current is None:
            defects.append(
                f"line {number}: `{name}:` appears outside any decision heading"
            )
            continue
        if name in current:
            defects.append(f"decision {current_number} repeats its `{name}:` field")
        current[name] = field.group("value").strip()
    return decisions, defects


def _coverage_entry(line: str) -> tuple[str, str] | None:
    """One ``- <disposition> :: <fragment>`` coverage line as ``(tag, fragment)``.

    The separator is exactly ``\" :: \"``: the tag never contains it and the fragment is
    everything after it, byte for byte — a fragment that itself contains ``::`` is still
    reproduced exactly, because only the first separator is consumed, and the line is **not**
    right-stripped, because a fragment that ends a line mid-sentence keeps the space before
    the next fragment's first word.
    """
    if not line.startswith(("- ", "* ")):
        return None
    tag, separator, fragment = line[2:].partition(" :: ")
    if not separator:
        return None
    tag = tag.strip()
    if tag == "entry":
        return "entry", fragment
    decision = re.fullmatch(r"decision[ \t]+(\d+)", tag)
    if decision is not None:
        return f"decision {int(decision.group(1))}", fragment
    cited = re.fullmatch(r"cited[ \t]+(.+)", tag)
    if cited is not None:
        return f"cited {' '.join(cited.group(1).split())}", fragment
    return None


def _coverage_fragments(
    report_lines: list[str],
) -> tuple[list[tuple[str, str]] | None, list[str]]:
    """The ``## Coverage`` section's entries, plus every defect in the section itself.

    ``None`` (with a defect) means the report has no usable coverage section at all: the
    heading is missing, appears twice, or is not the report's last ``##`` section. A blank
    line inside the section is formatting; any other line that is not a coverage entry is a
    defect, because it is either a dropped fragment or prose the checker cannot attribute.
    """
    headings = [
        number
        for number, line in enumerate(report_lines)
        if line.strip().startswith("## ")
    ]
    coverage = [
        number
        for number in headings
        if report_lines[number].strip().rstrip(":").lower()
        == _COVERAGE_HEADING.rstrip(":").lower()
    ]
    if not coverage:
        return None, [f"no `{_COVERAGE_HEADING}` section: the report must end with one"]
    defects: list[str] = []
    if len(coverage) > 1:
        defects.append(f"`{_COVERAGE_HEADING}` appears {len(coverage)} times")
    start = coverage[-1]
    trailing = [number for number in headings if number > start]
    if trailing:
        defects.append(
            f"`{_COVERAGE_HEADING}` must be the report's last section; line "
            f"{trailing[0] + 1} starts another"
        )
    entries: list[tuple[str, str]] = []
    for number in range(start + 1, len(report_lines)):
        line = report_lines[number]
        if not line.strip():
            continue
        entry = _coverage_entry(line)
        if entry is None:
            defects.append(
                f"line {number + 1} is not a coverage entry: expected "
                "`- decision <n> :: <fragment>`, `- cited <label> :: <fragment>` or "
                "`- entry :: <fragment>`"
            )
            continue
        entries.append(entry)
    if not entries:
        defects.append(f"`{_COVERAGE_HEADING}` carries no coverage entries")
    return entries, defects


def _coverage_forms(block: str) -> tuple[str, ...]:
    """The reconstructions of ``block`` a coverage section may produce (requirement 3).

    The entry's block is quoted with its own field label (``  - Done when: ``), and the
    fragments may reproduce it — or reproduce the field's **content** and omit the label,
    which is a markdown field name rather than entry text. Both are complete; they differ
    only in that fixed prefix, so nothing a dropped, reordered, overlapping or reworded
    fragment would change becomes acceptable (docs/specs/04-workflows.md §8.1).
    """
    label = _DONE_WHEN_LABEL_RE.match(block)
    if label is not None and label.end() < len(block):
        return (block, block[label.end() :])
    return (block,)


def _coverage_mismatch(reconstructed: str, block: str) -> str | None:
    """The first divergence between the rebuilt block and the entry's own block, or ``None``.

    One defect naming the offset and the two texts beside it is more useful than a
    line-by-line diff: a dropped fragment, a reordered fragment, an overlapping fragment and
    a reworded fragment all surface as one precise offset. The offset is measured against
    whichever accepted form the report came closest to, so a report that omitted the field
    label is still diagnosed at the character it really diverged at.
    """
    forms = _coverage_forms(block)

    def shared_prefix(form: str) -> int:
        limit = min(len(reconstructed), len(form))
        return next(
            (index for index in range(limit) if reconstructed[index] != form[index]), limit
        )

    if reconstructed in forms:
        return None
    nearest = max(forms, key=shared_prefix)
    offset = shared_prefix(nearest)
    window = 60
    return (
        f"the coverage fragments do not reproduce the entry's `Done when` block: they "
        f"diverge at character {offset} — the report has "
        f"{reconstructed[offset : offset + window]!r}, the entry has "
        f"{nearest[offset : offset + window]!r} "
        f"(report {len(reconstructed)} chars, entry {len(nearest)} chars)"
    )


def _preflight_report_gaps(
    report: str,
    *,
    done_block: str,
    cited_labels: Sequence[str],
) -> list[str]:
    """Every defect that stops the workflow acting on a preflight report (requirement 3).

    Pure, deterministic and Pi-free: it validates the report's **shape and its coverage**,
    and never judges whether a ``cited``/``entry`` disposition is *true* — that stays the
    operator's read of the named report. What it makes impossible is a *silently dropped*
    seam: every line of the entry's ``Done when`` block must appear, verbatim and in order,
    behind exactly one disposition, and every ``decision <n>`` it names must exist with all
    four fields. A ``READY`` verdict whose coverage is incomplete is one of these defects,
    never a silent pass.

    ``done_block`` is :func:`_done_when_block`'s output — the same text the stage's context
    and the ``P2`` evidence bundle carry, and the one thing a report may restate without the
    block's ``Done when:`` field label (:func:`_coverage_forms`) — and ``cited_labels`` is the labels
    :func:`_cited_specs` enumerated, so the two readers cannot disagree about what an entry
    cites (G1.2's rule, extended here).

    The caller prints every returned defect and refuses exit 3 (needs human: a report is
    repaired by a human or regenerated by a re-run, never guessed at), which is the same
    shape as :func:`_refuse_spec_gaps` (Z19).
    """
    report_lines = report.splitlines()
    defects: list[str] = []

    verdict, verdict_defects = _declared_preflight_verdict(report)
    defects.extend(verdict_defects)

    decisions, decision_defects = _report_decisions(report_lines)
    defects.extend(decision_defects)

    entries, coverage_defects = _coverage_fragments(report_lines)
    defects.extend(coverage_defects)

    if entries is not None:
        labels = {" ".join(label.split()) for label in cited_labels}
        fragments: list[str] = []
        for tag, fragment in entries:
            fragments.append(fragment)
            if tag == "entry":
                continue
            if tag.startswith("decision "):
                index = int(tag.split()[1])
                if index not in decisions:
                    defects.append(
                        f"`{tag}` names a decision the report does not carry"
                    )
                continue
            label = tag[len("cited ") :]
            if label not in labels:
                defects.append(
                    f"`cited {label}` names a spec the entry does not cite "
                    f"(cited: {', '.join(sorted(labels)) or 'none'})"
                )
        reconstructed = "".join(fragments).replace(COVERAGE_BREAK, "\n")
        mismatch = _coverage_mismatch(reconstructed, done_block)
        if mismatch is not None:
            defects.append(mismatch)

    for index in sorted(decisions):
        fields = decisions[index]
        for name in PREFLIGHT_DECISION_FIELDS:
            if not fields.get(name):
                defects.append(f"decision {index} has no `{name}:` field")
        options = fields.get("Options")
        if options and "|" not in options:
            defects.append(
                f"decision {index} names one option: separate the options with ` | `"
            )
        pin = fields.get("Pin")
        if pin and _PIN_RE.search(pin) is None:
            defects.append(
                f"decision {index}'s `Pin:` carries no backticked `path:Symbol`"
            )

    # A `READY` verdict is never accepted on coverage it does not have: the coverage
    # defects above already refuse it, and this line keeps the rule stated where the
    # verdict is read.
    if verdict == PREFLIGHT_READY and defects:
        defects.append(
            "a `READY` verdict is only honoured on a report with no defects"
        )
    return defects


def _refuse_preflight_gaps(
    entry: RoadmapTask, report_rel: str, gaps: list[str]
) -> None:
    """Exit-3 refusal naming the report and every defect in it (requirement 3).

    Exit 3 — never 2 — because the Requirement 4 exit-2 signal is reserved for a *well-formed*
    ``NEEDS A DECISION FIRST``: a malformed report has no trustworthy verdict at all, so it is
    a human's to fix, exactly like a ``spec-gap`` finding (docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §14). It is the same
    shape as :func:`_refuse_spec_gaps` (Z19), one step later in the same preflight.
    """
    print(
        f"refusing: the preflight report for `{entry.task}` in `{entry.file}` cannot be "
        f"acted on ({report_rel}):",
        file=sys.stderr,
    )
    for gap in gaps:
        print(f"  {gap}", file=sys.stderr)
    print(
        "Repair the report, or remove it and re-run `aidw prompt` to regenerate it — this "
        "check is deterministic and never guesses — then re-run `aidw prompt`.",
        file=sys.stderr,
    )


def _refuse_needs_decision(entry: RoadmapTask, report_rel: str) -> None:
    """Exit-2 refusal: the entry needs an owner decision before anything is authored.

    Exit 2 (a usage/decision refusal) is this task's prompt-fixed choice for the planning
    side of Z59's ``Open decisions (blocking)``: ``aidw implement`` refuses a prompt that
    still carries one with the same code, so the two sides of one rule speak the same
    language. It lands before branch setup, the run record and the prompt file, and the
    report it names stays **uncommitted in the control worktree** as the operator's decision
    input.
    """
    print(
        f"refusing: cannot author `{entry.task}` in `{entry.file}`: its preflight verdict "
        f"is `{PREFLIGHT_NEEDS_DECISION}` ({report_rel}).",
        file=sys.stderr,
    )
    print(
        "  Answer every decision the report enumerates — in the cited spec or the roadmap "
        "entry — remove the stale report, then re-run `aidw prompt`.",
        file=sys.stderr,
    )


def _refuse_preflight_not_adopted(report_rel: str, error: OSError) -> None:
    """Exit-3 refusal: the ``READY`` report could not be moved into the task worktree.

    Fail-closed, because the move *is* requirement 1's lifecycle: the author reads the report
    in the worktree it runs in, and the run's single commit point commits it with the prompt.
    Continuing after a failed move would commit a prompt whose settled decisions were never in
    the author's worktree and leave the report behind in the control tree — the one state the
    requirement forbids (docs/specs/06-configuration.md §13's owned-paths rule, §17 Z61).

    Exit 3, never 2 or 4: the verdict is already read and trusted, so this is not a report
    defect and not a usage error — §14's "workflow blocked (needs human)" is the code for an
    obstacle (full disk, permissions, a conflicting path) only an operator can clear. The
    report is left exactly where it is, uncommitted, as the operator's input.
    """
    print(
        f"blocked: could not move the preflight report `{report_rel}` into the task worktree "
        f"({error}).",
        file=sys.stderr,
    )
    print(
        "  The report is still in the control worktree. Clear the obstacle (free space, a "
        "permission, a path in the way) and re-run `aidw prompt`; the run stops here rather "
        "than commit a prompt without the report its decisions came from.",
        file=sys.stderr,
    )


def _refuse_preflight_blocked(entry: RoadmapTask, report_rel: str) -> None:
    """Exit-3 refusal: the preflight reported ``BLOCKED`` (prompt-fixed, docs/specs/04-workflows.md §8.1).

    It mirrors the author's own ``blocked:`` report — the run cannot proceed and only a human
    can unblock it — one stage earlier and without spending the author invocation.
    """
    print(
        f"blocked: the preflight for `{entry.task}` in `{entry.file}` reports "
        f"`{PREFLIGHT_BLOCKED}` ({report_rel}).",
        file=sys.stderr,
    )
    print(
        "  A human must settle it before a prompt is authored; remove the stale report "
        "and re-run `aidw prompt` once it is settled.",
        file=sys.stderr,
    )


def _preflight_report_context(
    *,
    repo: TargetRepo,
    entry: RoadmapTask,
    entries: list[RoadmapTask],
    task_line: str,
    done_block: str,
    roadmap_dir: str,
    specs_dir: str | None,
    report_rel: str,
) -> str:
    """The ``P0`` stage's runtime context — the evidence it reads, composed into ``extra``.

    The ``P2`` evidence bundle cannot be reused: ``P0`` runs before ``create_run``, so no run
    directory (and no ``stages/<stage>.evidence.md``) exists yet. The same
    :func:`_render_evidence_bundle` inputs are therefore rendered here and composed into the
    stage's ``extra`` through :func:`_with_pointer`'s shape, and the resolved report path is
    named absolutely because the agent's cwd is the control worktree while the path is only
    known here.
    """
    report_path = repo.root / report_rel
    return "\n".join(
        [
            "## Preflight context (provided by aidw)",
            "",
            f"- Task: {entry.task} — {entry.title}",
            f"- Roadmap file: {entry.file}:{entry.line}",
            f"- Report to write: `{report_path.resolve()}`",
            "",
            "### Roadmap entry line",
            "",
            task_line or _EVIDENCE_UNAVAILABLE,
            "",
            "### Done when (verbatim)",
            "",
            done_block,
            "",
            "### Cited spec sections",
            "",
            _render_cited_specs(
                repo, entry, task_line, done_block, specs_dir=specs_dir
            ),
            "",
            "### Prerequisites (earlier tasks in the same phase file)",
            "",
            _render_prerequisites(entries, entry),
            "",
            "### Report requirements",
            "",
            f"- Write `{PREFLIGHT_REPORT_NAME}` at the path above, and nothing else.",
            "- The `Verdict:` line carries exactly one of: "
            + ", ".join(PREFLIGHT_VERDICTS)
            + ".",
            "- Cover every line of `Done when` above, verbatim and in order, each behind one "
            "`decision <n>`, `cited <label>` or `entry` disposition; end a line with "
            f"`{COVERAGE_BREAK}` and split a line where its seams divide. The "
            "`Done when:` label itself may be reproduced or omitted; nothing else may move.",
            "- A `cited <label>` must name one of the labels listed under *Cited spec "
            "sections* above.",
            "",
        ]
    )


def _render_prerequisites(entries: list[RoadmapTask], entry: RoadmapTask) -> str:
    """Every earlier task in the same phase file with its tick state (L2.4).

    Ordering matches ``_incomplete_predecessors`` (same file, strictly earlier line), but
    shows *all* predecessors — ticked and unticked — because the reviewer needs the state
    the author acted on, not only the ones that would block the run.
    """
    predecessors = [
        candidate
        for candidate in entries
        if candidate.file == entry.file and candidate.line < entry.line
    ]
    if not predecessors:
        return "- (none — this is the first task in the phase file)"
    return "\n".join(
        f"- [{'x' if predecessor.done else ' '}] {predecessor.task} — "
        f"{predecessor.title}"
        for predecessor in predecessors
    )


def _gate_block(repo: TargetRepo) -> str:
    """The target repo's gate commands, degrading to the bundle's unavailable note (L2.4).

    C1.3 moved the resolution to :func:`aidw.prompts.resolved_gate_block` — one path shared
    with the stage-prompt injection (:func:`aidw.prompts.inject_gate_block`) — and this is
    the evidence bundle's thin wrapper. The only difference is the **consumer's** contract:
    the bundle needs an explicit ``_EVIDENCE_UNAVAILABLE`` note where the resolver returns
    ``None`` (L2.4 requirement 4, unchanged), while a stage prompt must stay byte-identical.

    Sources are read through :func:`aidw.prompts.read_conventions_sources` — the same
    single conventions channel the five-prompt injection uses — in D16 order: the root
    ``AGENTS.md``, then the optional ``aidw/conventions.md``. Each source contributes its
    ``## Gates``/``## Gate commands`` section verbatim, joined in that order, so a repo that
    publishes its gates in either file is honoured rather than silently ignoring the one R14
    names for new commands. The target's optional ``gates_heading`` is loaded from **this
    target's** ``<repo.root>/aidw/config.yaml``, never the toolkit root.

    ``repo.root`` is the *target* root, never the toolkit root or a cwd-relative path. In
    a self-hosted run the two roots coincide, so a wrong-root read would pass every test
    here and break only after extraction (AGENTS.md "Two roots").
    """
    block = resolved_gate_block(repo.root)
    return _EVIDENCE_UNAVAILABLE if block is None else block


def _render_base_branch(repo: TargetRepo) -> str:
    """The base branch and its remote-tracking ref as shas, or explicit absent notes.

    Mirrors ``_verify_base_branch``'s warn-and-continue: a failed ``rev_parse`` is
    reported in the bundle, never raised, and never blocks the stage.
    """
    base = repo.base_branch
    local = git.rev_parse(repo.root, base)
    remote = git.rev_parse(repo.root, f"{REMOTE}/{base}")
    return "\n".join(
        [
            f"- {base}: {local or 'absent/unverifiable'}",
            f"- {REMOTE}/{base}: {remote or 'absent/unverifiable'}",
        ]
    )


def _render_evidence_bundle(
    *,
    stage: str,
    repo: TargetRepo,
    entry: RoadmapTask,
    entries: list[RoadmapTask],
    rel: str,
    roadmap_dir: str,
    specs_dir: str | None = None,
) -> str:
    """Render the six-element bundle (L2.4) for one stage.

    Every source read is degraded to an explicit ``unavailable`` note by the section
    renderers, so the bundle is always produced even when ``AGENTS.md`` is missing or the
    roadmap file cannot be read. ``specs_dir`` is the resolved ``paths.specs_dir`` (G1.3)
    and is threaded exactly as ``roadmap_dir`` is: the bundle renders the same enumeration
    the preflight checked, so the two cannot disagree about the resolved document or the
    sections checked in it.
    """
    task_line, done_block = _task_citation_inputs(
        repo, entry, roadmap_dir=roadmap_dir
    )
    return "\n".join(
        [
            f"# Evidence bundle — stage `{stage}`",
            "",
            "Gathered for this stage so it does not re-derive the same context. Treat it",
            "as evidence: re-open a cited file when a decision turns on it.",
            "",
            "## Task prompt",
            "",
            f"- path: `{rel}`",
            (
                "- status: available"
                if (repo.root / rel).is_file()
                else f"- status: {_EVIDENCE_UNAVAILABLE}"
            ),
            "",
            "## Roadmap entry",
            "",
            f"- task: {entry.task} — {entry.title}",
            f"- file: {entry.file}:{entry.line}",
            "",
            "Done when:",
            "",
            done_block,
            "",
            "## Cited spec sections",
            "",
            _render_cited_specs(
                repo, entry, task_line, done_block, specs_dir=specs_dir
            ),
            "",
            "## Prerequisites (earlier tasks in the same phase file)",
            "",
            _render_prerequisites(entries, entry),
            "",
            "## Gate commands (target repo `AGENTS.md` + `aidw/conventions.md`)",
            "",
            _gate_block(repo),
            "",
            "## Base-branch revisions",
            "",
            _render_base_branch(repo),
            "",
        ]
    )


def _write_evidence_bundle(
    *,
    stage: str,
    directory: Path,
    repo: TargetRepo,
    entry: RoadmapTask,
    entries: list[RoadmapTask],
    rel: str,
    roadmap_dir: str,
    specs_dir: str | None = None,
) -> Path | None:
    """Write ``stages/<stage>.evidence.md`` and return its absolute path, or ``None``.

    ``mkdir(parents=True, exist_ok=True)`` is on ``stages/``: the writer runs *before*
    ``run_stage``, which creates that directory lazily. A failure to write warns on
    stderr and returns ``None`` so the run continues with ``_evidence_pointer(None)`` —
    the bundle is an optimisation, never a gate (L2.4, requirement 4).
    """
    try:
        body = _render_evidence_bundle(
            stage=stage,
            repo=repo,
            entry=entry,
            entries=entries,
            rel=rel,
            roadmap_dir=roadmap_dir,
            specs_dir=specs_dir,
        )
        stages = directory / "stages"
        stages.mkdir(parents=True, exist_ok=True)
        destination = stages / f"{stage}.evidence.md"
        destination.write_text(body, encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 - a bundle failure must never stop the run
        print(
            f"warning: could not write the evidence bundle for stage `{stage}` "
            f"({exc}); the stage runs without it.",
            file=sys.stderr,
        )
        return None
    return destination.resolve()


def _evidence_pointer(path: Path | None) -> str:
    """The pointer prepended to a review or fix stage's ``extra`` (L2.4).

    The path is absolute because the agent's cwd is the repo root while the run directory
    lives under the state root, outside the tree: a relative ``stages/...`` pointer
    resolves nowhere. When the bundle could not be written, an explicit unavailable note
    (with no path) is shipped instead so no dangling pointer remains.
    """
    if path is None:
        return (
            "## Evidence bundle\n\n"
            "The gathered evidence bundle for this stage could not be written; derive the "
            "repository conventions, the cited spec sections, the prerequisite tick "
            "state and the base-branch revisions from the repository yourself."
        )
    return (
        "## Evidence bundle\n\n"
        f"Read `{path}` before working: it is the evidence bundle gathered for this "
        "stage (the prompt path, the roadmap entry with its full `Done when`, the cited "
        "spec sections, the prerequisite tick state, the target repo's gate commands and "
        "the base-branch revisions). Re-open the original sources when a decision turns "
        "on them."
    )


def _stage_evidence_pointer(
    *,
    stage: str,
    directory: Path,
    repo: TargetRepo,
    entry: RoadmapTask,
    entries: list[RoadmapTask],
    rel: str,
    roadmap_dir: str,
    specs_dir: str | None = None,
) -> str:
    """Write this stage's bundle and return the pointer to prepend to its ``extra``."""
    return _evidence_pointer(
        _write_evidence_bundle(
            stage=stage,
            directory=directory,
            repo=repo,
            entry=entry,
            entries=entries,
            rel=rel,
            roadmap_dir=roadmap_dir,
            specs_dir=specs_dir,
        )
    )


def _with_evidence(pointer: str, extra: str) -> str:
    """Prepend the evidence pointer to a stage's existing ``extra`` (compose, never replace)."""
    return f"{pointer}\n\n{extra}" if extra else pointer


# ---------------------------------------------------------------------------
# Prompt snapshot (L3.3, docs/specs/05-run-state.md §9.1)
# ---------------------------------------------------------------------------

#: Suffix of a fix stage's prompt snapshot. Distinct from the L2.4 ``.evidence.md``
#: bundle, the stage ``.jsonl``/``.out.txt``/``.meta.json`` files, and the L2.3
#: ``baseline/``/``current/`` diff names, so no two writers share a path (L3.3, req 5).
_SNAPSHOT_SUFFIX = ".prompt.md"


def _write_prompt_snapshot(
    *, stage: str, directory: Path, prompt_path: Path
) -> Path | None:
    """Write ``stages/<stage>.prompt.md`` from the prompt's on-disk content (L3.3).

    Called *before* a fix stage's ``run_stage``, so ``snapshot(i)`` is exactly stage
    ``i``'s input: it already carries every earlier fix stage's mutation and none of
    this stage's. The snapshot lives under the run directory — never the L2.3
    ``_DIFF_TMP_PREFIX`` temp directory, which ``_prompt_diff`` deletes in a
    ``finally`` — and is a plain run-dir artifact, so ``state.json`` gains no field.

    ``stages.mkdir(parents=True, exist_ok=True)`` creates the directory lazily, exactly
    as :func:`_write_evidence_bundle` does. A write failure raises; the caller
    :func:`_snapshot_fix_stage` turns it into the warn-and-continue a fix stage needs.
    """
    text = _capture_prompt(prompt_path)
    if text is None:
        print(
            f"warning: could not read the prompt `{prompt_path}` to snapshot it for "
            f"stage `{stage}`; the stage runs without a snapshot.",
            file=sys.stderr,
        )
        return None
    stages = directory / "stages"
    stages.mkdir(parents=True, exist_ok=True)
    destination = stages / f"{stage}{_SNAPSHOT_SUFFIX}"
    destination.write_text(text, encoding="utf-8")
    return destination.resolve()


def _snapshot_fix_stage(
    *, stage: str, directory: Path, prompt_path: Path
) -> Path | None:
    """Warn-and-continue guard around :func:`_write_prompt_snapshot` (L3.3, req 3).

    Mirrors :func:`_write_evidence_bundle`: a snapshot failure — an unreadable prompt,
    a read-only or odd run directory — is a stderr warning that lets the fix stage run.
    The snapshot is recoverability, never a gate, so it must not fail a run.
    """
    try:
        return _write_prompt_snapshot(
            stage=stage, directory=directory, prompt_path=prompt_path
        )
    except Exception as exc:  # noqa: BLE001 - a snapshot failure must never stop the run
        print(
            f"warning: could not write the prompt snapshot for stage `{stage}` "
            f"({exc}); the stage runs without it.",
            file=sys.stderr,
        )
        return None


def _read_out(record) -> str | None:
    out = record.artifacts.get("out")
    if out and Path(out).is_file():
        return Path(out).read_text(encoding="utf-8")
    return None


def _resolve_prompt_path(
    repo: Path, record, default_rel: str
) -> Path | None:
    """Prefer the path the agent reported; fall back to the conventional location."""
    out = _read_out(record)
    if out:
        first = out.strip().splitlines()[0].strip().strip("`").strip()
        candidate = Path(first)
        if not candidate.is_absolute():
            candidate = repo / candidate
        try:
            if candidate.is_file():
                return candidate.resolve()
        except OSError:
            pass

    fallback = repo / default_rel
    return fallback if fallback.is_file() else None


# ---------------------------------------------------------------------------
# Conciseness budget (L5.3, docs/specs/04-workflows.md §8.1; prompts/task-prompt.md §Conciseness budget)
# ---------------------------------------------------------------------------

#: A generated task prompt's byte budget. Decimal 15KB = 15000 bytes, matching the
#: roadmap's own decimal KB (L5.3: "17.9KB" = 17855 bytes); a binary 15360 budget would
#: shift every boundary by 360 bytes.
PROMPT_BYTE_BUDGET = 15000

#: A generated task prompt's line budget — the larger-task ceiling in the budget text.
PROMPT_LINE_BUDGET = 150

#: Heading that opens the numbered requirement list the over-budget message attributes
#: the size to (``Requirements:`` or a ``#### Requirements`` variant).
_REQUIREMENTS_HEADING_RE = re.compile(r"^#{0,6}\s*Requirements\s*:?\s*$")

#: A numbered requirement item (``1. ...`` / ``12) ...``). A nested ordered list reads
#: as further items, which is harmless because the check only names the longest one(s).
_NUMBERED_ITEM_RE = re.compile(r"^\s*(\d+)[.)]\s+(.*)$")


def _budget_counts(text: str) -> tuple[int, int]:
    """``(bytes, lines)`` of the prompt text — UTF-8 bytes and physical lines (L5.3)."""
    return len(text.encode("utf-8")), len(text.splitlines())


def _requirement_items(text: str) -> list[tuple[int, str]]:
    """The numbered items under ``Requirements:`` as ``(number, body)`` (L5.3).

    Reads the section that starts at a ``Requirements:`` heading and ends at the
    next heading or at the first column-0 line that is not a numbered item: the
    task-prompt format's trailing sections (``Traps / prior review findings:``,
    ``Explicit non-goals``, ``Deliverables:``, ``Tests``, ``Done when:``) are
    plain-text labels and bullets, never ``#`` headings, so folding them into the
    last item would misattribute the over-budget message (review follow-up #38,
    PR #36 finding F1). Only an indented line continues the item above it; a
    blank line separates entries without ending the list. An empty list means the
    section is absent or holds no numbered item, so the caller degrades to a
    totals-only message. Never raises: a parse failure is a warning, never a
    failed run or check.
    """
    lines = text.splitlines()
    start: int | None = None
    for index, line in enumerate(lines):
        if _REQUIREMENTS_HEADING_RE.match(line.strip()):
            start = index + 1
            break
    if start is None:
        return []

    items: list[tuple[int, list[str]]] = []
    for line in lines[start:]:
        if line.lstrip().startswith("#"):
            break
        match = _NUMBERED_ITEM_RE.match(line)
        if match:
            items.append((int(match.group(1)), [match.group(2).strip()]))
        elif not line.strip():
            # A blank line separates entries; it does not end the section, so a
            # blank-separated numbered item below still parses.
            continue
        elif line.startswith((" ", "\t")):
            # Only an indented line continues the item above it: wrapped item
            # text is indented, trailing-section labels and bullets are not.
            if items:
                items[-1][1].append(line.strip())
        else:
            # Column-0 prose that is neither a heading nor a numbered item opens
            # a trailing section, so the Requirements list ends here.
            break
    return [(number, " ".join(parts)) for number, parts in items]


def _longest_requirements(items: list[tuple[int, str]]) -> list[tuple[int, int]]:
    """The ``(number, word count)`` for the longest requirement item(s) (L5.3).

    Ties are all returned so the message names every equally long offender. The word
    count is whitespace-separated tokens, the same reading the budget text uses.
    """
    if not items:
        return []
    counted = [(number, len(body.split())) for number, body in items]
    longest = max(words for _, words in counted)
    return [entry for entry in counted if entry[1] == longest]


def _budget_reason(
    rel: str,
    *,
    byte_count: int,
    line_count: int,
    items: list[tuple[int, str]],
) -> str:
    """The one-line over-budget reason, with the longest requirement when parseable (L5.3).

    The totals are always named; the attribution is appended only when the requirements
    parsed, so a prompt without a parseable ``Requirements:`` section still warns with
    totals only instead of crashing or staying silent.
    """
    reason = (
        f"task prompt {rel} is over the conciseness budget: "
        f"{byte_count / 1000:.1f}KB, {line_count} lines "
        f"(limits {PROMPT_BYTE_BUDGET / 1000:.1f}KB / {PROMPT_LINE_BUDGET})"
    )
    longest = _longest_requirements(items)
    if longest:
        named = ", ".join(
            f"requirement {number} ({words} words)" for number, words in longest
        )
        reason = f"{reason}; longest: {named}"
    return reason


def _check_conciseness(prompt_path: Path, rel: str) -> str | None:
    """Count the just-generated prompt, warn when over budget, return the reason (L5.3).

    Reads exactly ``prompt_path`` — never a scan of ``docs/task-prompts/``. Prints the
    ``budget:`` count line on stdout for every produced prompt, independently of the
    outcome. Returns ``None`` when within budget, else the one-line reason for the
    ``--strict`` refusal (the default caller instead prints it as a warning and reviews).
    A read failure degrades to a warning and ``None``: a measurement failure cannot fail
    a run.
    """
    try:
        text = prompt_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(
            f"warning: could not read the task prompt `{rel}` to check the conciseness "
            f"budget ({exc}); skipping the check.",
            file=sys.stderr,
        )
        return None

    byte_count, line_count = _budget_counts(text)
    print(f"budget: {line_count} lines / {byte_count / 1000:.1f}KB")
    if byte_count <= PROMPT_BYTE_BUDGET and line_count <= PROMPT_LINE_BUDGET:
        return None
    return _budget_reason(
        rel,
        byte_count=byte_count,
        line_count=line_count,
        items=_requirement_items(text),
    )


#: Directory the author owns. A blocked run reports uncommitted changes here and never
#: commits or removes them (docs/specs/06-configuration.md §13, L1.3).
_PROMPTS_DIR = "docs/task-prompts"


def canonical_prompt_rel(phase: str, task: str) -> str:
    """``docs/task-prompts/<phase>-<task>-prompt.md`` — the run's canonical prompt path.

    Pure: strings in, the repo-relative path out. One definition for the three readers
    that must agree on the filename: the author's ``default_rel``, the ``--from-prompt``
    copy destination, and ``aidw implement``'s ``{phase} {epic} {task}`` id form (X3.2
    req 2). ``epic`` is deliberately absent — it is not part of the path.
    """
    return f"{_PROMPTS_DIR}/{phase}-{task}-prompt.md"


#: First-line marker the author uses to report it cannot author the task (L1.3).
_BLOCKED_MARKER = "blocked:"


def _parse_blocked(out: str | None) -> str | None:
    """Reason when the author's first output line is ``blocked: <reason>`` (L1.3).

    Uses the same strip-then-first-line convention as :func:`_resolve_prompt_path`, so a
    backticked or fenced marker is recognised, and is case-insensitive. Returns ``None``
    when the output is absent/empty or does not start with the marker; an empty string
    means the author reported ``blocked:`` without a reason.
    """
    if not out or not out.strip():
        return None
    lines = out.strip().splitlines()
    first = lines[0].strip().strip("`").strip()
    if not first.lower().startswith(_BLOCKED_MARKER):
        return None
    remainder = [first[len(_BLOCKED_MARKER):].strip(), *lines[1:]]
    return "\n".join(part.strip() for part in remainder if part.strip()).strip()


def _uncommitted_prompt_paths(repo: Path) -> list[str]:
    """Repo-relative paths under ``docs/task-prompts/`` with uncommitted changes.

    ``repo`` is the task worktree (where the author writes), never the control root: the
    clean-tree preflight already guaranteed the control tree had no prompt changes.
    Uncommitted changes are enumerated one file at a time. ``git status --porcelain``
    collapses a wholly-untracked directory to a single ``?? docs/task-prompts/`` line, so
    untracked paths come from :func:`aidw.git.untracked_paths` instead; a blocked run must
    name every file it did not commit, not the directory it sits in.
    """
    prefix = f"{_PROMPTS_DIR}/"
    paths: list[str] = []
    for line in git.status_short(repo, paths=[_PROMPTS_DIR]).splitlines():
        if len(line) < 4 or line[:2] == "??":
            continue
        entry = line[3:].strip()
        if " -> " in entry:
            entry = entry.split(" -> ", 1)[1]
        entry = entry.strip('"')
        if entry not in paths:
            paths.append(entry)
    for rel in git.untracked_paths(repo):
        if rel.startswith(prefix) and rel not in paths:
            paths.append(rel)
    return paths


def _report_blocked_leftovers(repo: Path, *, branch: str) -> None:
    """Report — never repair — what a blocked run left behind (docs/specs/06-configuration.md §13, L1.3).

    Branch setup is deterministic Python, so the task worktree always exists on a blocked
    run and is reported unconditionally; the old before/after branch probe is superseded.
    AIDT never deletes a worktree or discards work, so the report names it instead and the
    caller leaves it in place for a human to decide. ``repo`` is the task worktree, where
    the author's uncommitted changes live.
    """
    for rel in _uncommitted_prompt_paths(repo):
        print(
            f"warning: blocked run left an uncommitted change under `{_PROMPTS_DIR}/`: "
            f"{rel} (the run neither committed nor removed it).",
            file=sys.stderr,
        )
    print(
        f"warning: blocked run left the task worktree `{repo}` on branch `{branch}`; the "
        "run does not delete it. Remove it manually if it is not wanted.",
        file=sys.stderr,
    )


def _commit_reviewed_prompt(
    repo: Path,
    rel: str,
    phase: str,
    task: str,
    *,
    report_rel: str | None = None,
) -> bool:
    """Commit the authored (initial or reviewed) prompt — the single commit point.

    The author no longer commits, so this runs once after the review loop, in the task
    worktree, on the branch it already has checked out. It skips when every path it owns is
    clean. Only owned paths are committed (docs/specs/06-configuration.md §13): the prompt, and — since 07-C8.2's
    requirement 1 — the ``READY`` preflight report, which is ``implementation_results_dir``
    evidence of the same run (the ``I6 pr`` build-results precedent). The report is one
    commit with the prompt on purpose: one run, one reviewable change.
    """
    paths = [rel]
    # The report is committed only when it really is in this worktree: a failed move leaves
    # it behind in the control tree, and `git add` on a missing path would fail the prompt's
    # commit too — the prompt is the run's product, the report is its evidence.
    if report_rel is not None and (repo / report_rel).is_file():
        paths.append(report_rel)
    if not any(git.status_short(repo, paths=[path]) for path in paths):
        return True
    return git.commit_paths(
        repo, paths, f"docs: add task prompt for {phase}-{task}"
    )


def _verify_base_branch(repo: TargetRepo, *, no_fetch: bool) -> int | None:
    """Fetch and require the base branch to be current (L1.1, docs/specs/04-workflows.md §8.1).

    Returns :data:`EXIT_REFUSED` when the base branch is provably stale or diverged, else
    ``None``. The fetch outcome is reported as a warning but never decides the verdict on
    its own: the comparison against ``origin/<base>`` (last known refs after a failed
    fetch) is what refuses, so an offline run still catches a stale base. Every message is
    operator-facing on stderr and carries no credential (docs/specs/06-configuration.md §13).
    """
    base = repo.base_branch
    remote_ref = f"{REMOTE}/{base}"

    if no_fetch:
        print(
            f"warning: --no-fetch: base branch `{base}` was not verified against "
            f"`{remote_ref}`.",
            file=sys.stderr,
        )
        return None

    fetched, reason = git.fetch(repo.root, REMOTE)
    if not fetched:
        detail = f" ({reason})" if reason else ""
        print(
            f"warning: could not fetch `{REMOTE}`{detail}; comparing `{base}` against "
            f"the last known `{remote_ref}`.",
            file=sys.stderr,
        )

    local = git.rev_parse(repo.root, base)
    remote = git.rev_parse(repo.root, remote_ref)
    if local is None or remote is None:
        print(
            f"warning: cannot verify base branch `{base}` against `{remote_ref}` "
            f"(no such remote-tracking ref); continuing.",
            file=sys.stderr,
        )
        return None

    if local == remote:
        return None

    behind = git.is_ancestor(repo.root, local, remote)
    if behind is True:
        print(
            f"refusing: base branch `{base}` is behind `{remote_ref}`.\n"
            f"  local  {base}  {local}\n"
            f"  remote {remote_ref}  {remote}\n"
            "Run `git pull --ff-only` in the base worktree, then retry.",
            file=sys.stderr,
        )
        return EXIT_REFUSED

    ahead = git.is_ancestor(repo.root, remote, local)
    if ahead is True:
        print(
            f"warning: base branch `{base}` is ahead of `{remote_ref}` "
            f"(unpushed commits); continuing.",
            file=sys.stderr,
        )
        return None

    if behind is False and ahead is False:
        print(
            f"refusing: base branch `{base}` has diverged from `{remote_ref}`.\n"
            f"  local  {base}  {local}\n"
            f"  remote {remote_ref}  {remote}\n"
            "Reconcile the base branch with its remote before authoring.",
            file=sys.stderr,
        )
        return EXIT_REFUSED

    # ``is_ancestor`` answered ``None`` (git could not decide): warn, never pass as current.
    print(
        f"warning: could not verify whether base branch `{base}` is current with "
        f"`{remote_ref}`; continuing.",
        file=sys.stderr,
    )
    return None


def _incomplete_predecessors(
    entries: list[RoadmapTask], entry: RoadmapTask
) -> list[RoadmapTask]:
    """Earlier, unticked tasks in the target's own roadmap file (L1.2, docs/specs/05-run-state.md §11).

    Roadmap ordering is the line order within ``RoadmapTask.file``; an epic-id sort is
    not the authority. ``load_tasks`` returns every phase file, so the filter is on the
    file, not the phase id — otherwise an unticked backlog in phase 00 would block every
    other phase.
    """
    return [
        candidate
        for candidate in entries
        if candidate.file == entry.file
        and candidate.line < entry.line
        and not candidate.done
    ]


def _render_predecessors(predecessors: list[RoadmapTask]) -> str:
    """One ``id — title`` line per predecessor, in roadmap order (never a bare count)."""
    return "\n".join(f"  {p.task} — {p.title}" for p in predecessors)


def _refuse_incomplete_predecessors(
    entry: RoadmapTask, predecessors: list[RoadmapTask]
) -> None:
    """Exit-4 refusal naming the target, its phase file and every predecessor."""
    print(
        f"refusing: cannot author `{entry.task}` in phase file `{entry.file}`; "
        "earlier tasks in the same file are incomplete:",
        file=sys.stderr,
    )
    print(_render_predecessors(predecessors), file=sys.stderr)
    print(
        "Tick each predecessor once its work is merged (a merged task may still be "
        "unticked, so the roadmap cannot tell the difference), or re-run with "
        "`--allow-incomplete-prereqs` to author anyway.",
        file=sys.stderr,
    )


def _warn_incomplete_predecessors(
    entry: RoadmapTask, predecessors: list[RoadmapTask]
) -> None:
    print(
        f"warning: --allow-incomplete-prereqs: authoring `{entry.task}` anyway; "
        "skipping incomplete predecessor(s):",
        file=sys.stderr,
    )
    print(_render_predecessors(predecessors), file=sys.stderr)


#: One review round's telemetry (L4.2, docs/specs/05-run-state.md §9.2):
#: ``(review_index, findings_count, fix_stage_count)``.
ReviewRound = tuple[int, int, int]


def _record_round(
    rounds: list[ReviewRound],
    review_index: int,
    findings_count: int,
    fix_stage_count: int,
) -> None:
    """Append one round's telemetry and print its stdout stage-report line (L4.2).

    ``fix_stage_count`` is the number of ``task-review-fixes-*`` stages the round
    actually ran: ``0`` for the approve, ``Blocked`` and terminal-review exits, and the
    in-loop count for a fixing round (the authoritative source — counting the stage
    names after the fact would undercount the fallback round, which runs one stage for
    the whole review). A fixing round is recorded only after its fix batch and
    reconcile succeeded (review follow-up #31): the count is a prediction made before
    the batch, so printing it there would overstate a run that dies mid-batch —
    stdout would claim more fix stages than the stage list in ``state.json`` holds.
    """
    rounds.append((review_index, findings_count, fix_stage_count))
    print(f"round {review_index}: findings={findings_count} fixes={fix_stage_count}")


def _loop_summary(
    *,
    verdict: str | None,
    revisions: int,
    max_revisions: int,
    rounds: list[ReviewRound],
    unparsed_resolutions: int | None = None,
) -> str:
    """One named ``key=value`` summary of the review loop (L4.2, docs/specs/05-run-state.md §§9.2, 9.3).

    The single source for the gate ``detail``, the ``run.log`` line and the stdout line,
    so the three cannot drift. ``findings``/``fixes`` are the per-round counts joined by
    ``/``; ``approved=yes`` iff the final verdict is ``Approve`` (a human denial still
    reports the reviewer's verdict here, and its refusal in the gate ``decision``); and
    ``fixes_after_last_review`` is derived from the last round's fix-stage count, never a
    constant — after L4.1 the terminal review runs no fix stage, so a ``yes`` would prove
    an unreviewed fix shipped.

    ``unparsed_resolutions`` is the M2 stop's only addition (X2.1, docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z25): it
    appends how many blocking findings carried no parsed ``Verdict on this finding:`` line, so
    ``run.log`` and ``state.json`` answer "did the reviewer contradict itself, or did the parser
    not read its verdicts?" after the run. ``None`` means the exit has no such diagnosis and
    the summary stays byte-identical — every exit other than M2 is unchanged.
    """
    findings = "/".join(str(count) for _, count, _ in rounds)
    fixes = "/".join(str(count) for _, _, count in rounds)
    approved = "yes" if verdict == APPROVE else "no"
    fixes_after = "yes" if rounds and rounds[-1][2] > 0 else "no"
    diagnosis = (
        ""
        if unparsed_resolutions is None
        else f"; unparsed_resolutions={unparsed_resolutions}"
    )
    return (
        f"verdict={verdict or 'ambiguous'}; revisions={revisions}; "
        f"max_revisions={max_revisions}; rounds={len(rounds)}; "
        f"findings={findings}; fixes={fixes}; "
        f"approved={approved}; fixes_after_last_review={fixes_after}{diagnosis}"
    )


def _record_review_outcome(
    state: RunState,
    logger: RunLogger,
    *,
    verdict: str | None,
    revisions: int,
    max_revisions: int,
    rounds: list[ReviewRound],
    decision: str,
    mechanism: str,
    unparsed_resolutions: int | None = None,
) -> str:
    """Record and log one verdict-bearing review-loop exit (L4.2).

    Writes the ``approve-task-prompt`` gate record (``detail`` is the summary), a
    ``run.log`` line carrying the same summary, and the stdout line. ``decision`` stays
    ``approved``/``denied`` — the verdict travels in the summary, never as new gate
    vocabulary. Verdict-less exits must not call this: a ``denied`` would claim a review
    outcome that never happened.
    """
    summary = _loop_summary(
        verdict=verdict,
        revisions=revisions,
        max_revisions=max_revisions,
        rounds=rounds,
        unparsed_resolutions=unparsed_resolutions,
    )
    state.record_gate(
        GateRecord(
            name=GATE,
            decision=decision,
            mechanism=mechanism,
            at=utcnow_iso(),
            detail=summary,
        )
    )
    if decision == "denied":
        # A denied gate ends the run BLOCKED, so run.log says so explicitly; the terminal
        # `Request changes` branch used to print to stderr only (L4.2).
        logger.error(f"{GATE} denied; run BLOCKED: {summary}")
    else:
        logger.info(f"{GATE} approved: {summary}")
    print(f"{GATE}: {summary}")
    return summary


def classification_stop(
    findings_: list[ParsedFinding],
) -> tuple[str, list[ParsedFinding]] | None:
    """The fail-closed classification stop this review triggers, or ``None`` (G1.1).

    Pure and total, and ordered deliberately. An **unclassified** finding is checked first:
    when a review carries both an unclassified and a ``spec-gap`` finding, the stop whose
    classification cannot be trusted wins, because such a review must not be acted on even
    in part. A ``spec-gap`` then wins over every verdict branch the loop evaluates after
    this check (``Approve``, ``Blocked``, the terminal budget), because no fix batch can
    close it — only the cited spec or roadmap can (docs/specs/04-workflows.md §8.1).

    ``kind`` is already normalised by :func:`aidw.findings.parse_review_findings`, so an
    empty value covers missing, empty and unrecognised alike. A resolution verdict never clears a
    spec-gap: the loop never fixes one, so a reviewer marking one resolved is a
    self-contradiction and the conservative reading is the stop.
    """
    unclassified = [finding for finding in findings_ if not finding.kind]
    if unclassified:
        return UNCLASSIFIED_MECHANISM, unclassified
    spec_gaps = [finding for finding in findings_ if finding.kind == SPEC_GAP]
    if spec_gaps:
        return SPEC_GAP_MECHANISM, spec_gaps
    return None


def _report_classification_stop(
    *,
    mechanism: str,
    offending: list[ParsedFinding],
) -> str:
    """The one headline both classification stops print (stderr, ``run.log``)."""
    if mechanism == UNCLASSIFIED_MECHANISM:
        return (
            f"task review left {len(offending)} finding(s) unclassified (missing, empty "
            "or unrecognised `Kind:`); a review whose classification cannot be trusted is "
            "not acted on and a human must settle it."
        )
    return (
        f"task review reported {len(offending)} spec-gap finding(s); only the cited spec "
        "or roadmap can close them, so no fix batch can — a human must settle it."
    )


def _prompt_plan(
    *,
    config: ResolvedConfig,
    toolkit_root: Path,
    target_root: Path,
    phase: str,
    epic: str,
    task: str,
    rel: str,
    max_revisions: int,
    rounds: list[stage_registry.FixBatch],
) -> tuple[dict[str, StageSpec], dict[str, str]]:
    """This round's stage specs plus the registry's ``brief`` markers, by stage name (E4.3).

    The loop is driven by real verdicts, so it cannot plan the whole chain up front: each
    round re-expands through :func:`aidw.runner.plan_stages` as the returned reviews'
    :class:`~aidw.stage_registry.FixBatch` values accumulate in ``rounds``, and the stages
    it has not reached yet are simply ignored. That is the registry expanding the chain,
    not a hand-built list (EXTRACTION.md §3.5).

    Two results because :class:`aidw.runner.StageSpec` deliberately has no ``brief`` field:
    the marker (``BRIEF_DELTA``/``BRIEF_RECONCILE``, already unprimed on round 1 by the
    registry) says *which* runtime text to render, and the workflow renders it with the
    registry's pure helpers once it has the payload only the loop has — the previous
    review and the batch's diff.
    """
    fields = {
        "phase": phase,
        "epic": epic,
        "task": task,
        "rel": rel,
        "max_revisions": max_revisions,
        "rounds": tuple(rounds),
    }
    specs = {
        spec.name: spec
        for spec in plan_stages(
            "prompt",
            config=config,
            toolkit_root=toolkit_root,
            target_root=target_root,
            **fields,
        )
    }
    briefs = {
        planned.name: planned.brief
        for planned in stage_registry.expand("prompt", **fields)
    }
    return specs, briefs


def _with_pointer(spec: StageSpec, pointer: str, rendered: str = "") -> StageSpec:
    """The stage spec with the L2.4 evidence pointer composed in front of its body.

    The body is the registry-rendered :attr:`StageSpec.extra`, plus the runtime text the
    registry's ``brief`` marker asked for (a delta brief or a reconcile brief). The pointer
    is **prepended**, never substituted, so no run path clears or rewrites a
    registry-rendered extra (E4.3 req 5).
    """
    body = spec.extra
    if rendered:
        body = f"{body}\n\n{rendered}" if body else rendered
    return replace(spec, extra=_with_evidence(pointer, body))


# ---------------------------------------------------------------------------
# Resumability (H1.2, docs/specs/05-run-state.md §§9.3, 9.4)
# ---------------------------------------------------------------------------

#: The prompt loop's stage-name grammar (H1.2 req 5), derived from
#: :func:`aidw.stage_registry._expand_prompt_loop`'s expansion: one review per round, then
#: that round's fix stages and its single reconcile, and the final round review-only.
_REVIEW_STAGE_RE = re.compile(r"task-review-(\d+)")
_FIXES_STAGE_RE = re.compile(r"task-review-fixes-(\d+)(?:-(\d+))?")
_RECONCILE_STAGE_RE = re.compile(r"task-review-reconcile-(\d+)")


def prompt_stage_position(name: str) -> tuple[int, int, int] | None:
    """The canonical loop position of a prompt stage name, or ``None`` when unknown (H1.2).

    Pure. ``task-prompt`` sorts before every round (position ``0``); within round ``r``
    (position ``r + 1``) the review comes first, then the round's fix stages in finding
    order, then its reconcile. The tuple is what ``--from``/``resume.next_stage`` compare
    with, so "re-run from here" is one ordering rule rather than a second stage list.
    """
    if name == "task-prompt":
        return (0, 0, 0)
    match = _REVIEW_STAGE_RE.fullmatch(name)
    if match:
        return (int(match.group(1)) + 1, 0, 0)
    match = _FIXES_STAGE_RE.fullmatch(name)
    if match:
        # The fallback stage carries no finding index; it sorts where the first would.
        return (int(match.group(1)) + 1, 1, int(match.group(2) or 1))
    match = _RECONCILE_STAGE_RE.fullmatch(name)
    if match:
        return (int(match.group(1)) + 1, 2, 0)
    return None


def is_from_stage(name: str, max_revisions: int) -> bool:
    """Whether ``name`` is a grammar-valid prompt stage under this budget (H1.2 req 5).

    Pure, and consulted *before* any side effect. The bounds are the loop's own: reviews
    run ``1..max_revisions``; fix batches and reconciles run only for rounds
    ``1..max_revisions - 1`` because ``terminal_last`` breaks before the final round's
    body; and a fix stage's finding index has no upper bound because a review's finding
    count is not budgeted. Every name the loop records is grammar-valid within budget, so
    validation needs no run record — ``task-review-5`` under ``--max-revisions 3`` is
    simply unknown.
    """
    position = prompt_stage_position(name)
    if position is None:
        return False
    round_index, kind, index = position
    if round_index == 0:
        return True  # task-prompt
    budgeted_round = round_index - 1
    if kind == 0:
        return 1 <= budgeted_round <= max_revisions
    if not 1 <= budgeted_round <= max_revisions - 1:
        return False
    # A fix stage's finding index starts at 1 and is otherwise unbudgeted; a reconcile
    # stage carries no index at all.
    return kind != 1 or index >= 1


def _unknown_from_stage_message(name: str, max_revisions: int) -> str:
    """The exit-2 message for an unknown or out-of-budget ``--from`` name (H1.2 req 5).

    The grammar has no finite name list (a fix stage's finding index is unbounded), so the
    message states the bounded shape under the resolved budget instead of enumerating it.
    """
    fix_last = max_revisions - 1
    fixes = (
        f"`task-review-fixes-1..{fix_last}[-<n>]` and "
        f"`task-review-reconcile-1..{fix_last}`"
        if fix_last >= 1
        else "no fix or reconcile stage (max_revisions=1)"
    )
    return (
        f"unknown stage `{name}` for the prompt loop with max_revisions={max_revisions}: "
        f"expected `task-prompt`, `task-review-1..{max_revisions}`, {fixes}"
    )


def _latest_prompt_run(runs_root: Path, branch: str) -> RunState | None:
    """The newest **prompt** run recorded for ``branch``, or ``None`` (H1.2 req 1).

    Mirrors :func:`aidw.workflows.implement._latest_implement_run`: filtered on the
    workflow *and* the recorded branch, so an ``implement`` run for the same branch is
    never mistaken for the run this invocation continues.
    """
    matches = [
        state
        for state in list_runs(runs_root)
        if state.workflow == "prompt" and state.git.get("branch") == branch
    ]
    return matches[-1] if matches else None


def _confirm_resume(assume_yes: bool) -> bool:
    """Ask before a resume continues, mirroring ``implement._confirm_resume`` (H1.2 req 1).

    ``--yes`` skips the question. A non-interactive session (and EOF) confirms: the
    operator already passed ``--resume`` explicitly and a piped run has nobody to ask, the
    same trade-off the implement workflow records.
    """
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        return True
    try:
        answer = input("Resume this prompt run? [y/N] ").strip().lower()
    except EOFError:
        return True
    return answer in ("y", "yes")


def _print_completed(state: RunState) -> None:
    for record in state.stages:
        print(f"  {record.name}: {record.status}")


def worktree_clear_commands(
    workspace: WorkspacePaths, branch: str, base_branch: str
) -> tuple[str, str]:
    """The two copy-pasteable commands that clear a stale task worktree and branch (H1.2).

    Derived from the ``aidw worktree`` surface and
    :func:`aidw.workflows.implement.worktree_add_command`'s base-worktree ``-C`` form —
    never a hand-rolled ``rm -rf``, ``git reset --hard`` or ``git clean``, because docs/specs/06-configuration.md §13 makes the discard an explicit operator action and ``--force`` the only override.
    """
    base_worktree = workspace.workspace_root / base_branch
    return (
        f"aidw worktree remove {branch} --force",
        f"git -C {base_worktree} branch -D {branch}",
    )


def _recorded_fix_rounds(state: RunState) -> int:
    """How many fix rounds a recorded run spent, from its stage names (H1.2 req 4)."""
    rounds = {
        int(match.group(1))
        for record in state.stages
        if (match := _FIXES_STAGE_RE.fullmatch(record.name))
    }
    return len(rounds)


def _recorded_fix_names(state: RunState, round_index: int) -> list[str]:
    """The recorded fix stage names for one review round, in record order (H1.2 req 4)."""
    names: list[str] = []
    for record in state.stages:
        match = _FIXES_STAGE_RE.fullmatch(record.name)
        if match and int(match.group(1)) == round_index:
            names.append(record.name)
    return names


def _reconcile_recorded_fixes(recorded: list[str], rebuilt: list[str]) -> str | None:
    """Why a rebuilt fix batch cannot stand in for the recorded stages, or ``None`` (H1.2).

    Pure. The stage names carry only counts, so the rebuilt :class:`FixBatch` (re-parsed
    from the round's recorded review text) is the authority for what will run, and the
    recorded names are the inventory it must be able to account for. A recorded name the
    rebuilt plan lacks means the batch cannot be reconstructed faithfully — a parser or
    budget change between invocations — so the caller fails closed rather than silently
    dropping a stage. A recorded prefix shorter than the rebuilt plan is normal: that is
    the in-flight batch a failed fix stage or a crash left half-run.
    """
    missing = [name for name in recorded if name not in rebuilt]
    if not missing:
        return None
    return (
        f"recorded fix stage(s) {', '.join(missing)} are not in the rebuilt batch "
        f"({', '.join(rebuilt) or 'none'})"
    )


def _recorded_later_stage(
    state: RunState, position: tuple[int, int, int]
) -> str | None:
    """The first recorded stage positioned after ``position``, or ``None`` (H1.2 req 4).

    Pure read of the recorded stage names. A resume walks the rounds in canonical order, so
    a recorded stage this walk never reaches means the reconstruction disagrees with what
    the run recorded.
    """
    for record in state.stages:
        recorded_position = prompt_stage_position(record.name)
        if recorded_position is not None and recorded_position > position:
            return record.name
    return None


def _last_review_record(state: RunState):
    """The last recorded ``task-review-N`` record, or ``None`` (H1.2 req 6)."""
    for record in reversed(state.stages):
        if _REVIEW_STAGE_RE.fullmatch(record.name):
            return record
    return None


def _recorded_review_count(state: RunState) -> int:
    """How many review rounds a recorded run ran, from its stage names (H1.3 req 2).

    Pure read of ``state.stages``. The count is the run's *review* rounds, which is what the
    revision budget counts (the ``max_revisions``-th review is review-only), so it is also
    the budget the run actually consumed.
    """
    return sum(
        1 for record in state.stages if _REVIEW_STAGE_RE.fullmatch(record.name)
    )


def effective_max_revisions(state: RunState) -> int:
    """The budget a blocked-run continuation runs under: recorded reviews + 1 (H1.3 req 2).

    Pure. The continuation grants exactly **one** added review round, never a larger default
    budget (roadmap H1.3 Notes): with ``N`` recorded reviews the loop's own expansion then
    plans the recorded rounds' fix batches (all recorded but the last, so they are skipped),
    the last recorded round's ``FixBatch`` — which the original run never appended, because
    ``terminal_last`` broke before it — its reconcile, and ``task-review-{N+1}``, which is
    the ``max_revisions``-th review and therefore review-only (L4.1). Each further
    ``--resume`` is its own explicit operator decision and adds one more round.
    """
    return _recorded_review_count(state) + 1


def review_loop_block(state: RunState) -> bool:
    """Whether a blocked run's latest review gate is the loop's own `denied` one (H1.3 req 1).

    Pure. The marker is ``_record_review_outcome``'s ``mechanism == "review-loop"``: the
    terminal `Request changes`, a `Blocked` verdict, and M2's approve-with-blocking-findings
    exit. An author-``blocked:`` run recorded no gate, a human-gate denial recorded
    ``decide``'s own mechanism, and G1.1's classification stops record ``spec-gap`` /
    ``unclassified``; none has terminal findings that a fix batch could drive (a spec-gap is
    closed by the spec or roadmap, and an unclassifiable review must not be acted on), so
    none is a fix-cycle continuation. Branching on the ``mechanism`` rather than on
    ``status == BLOCKED`` alone is what keeps a human-gate-denied run (review already
    approved) out of the fix cycle, which would re-commit an approved prompt.

    The **latest** ``approve-task-prompt`` record decides, not "any": a continuation appends
    its own gate after the block it continues, so a fix cycle re-blocked by a human denial
    holds *both* a `review-loop` denial and that human one, and its next `--resume` must meet
    the human-gate denial's refusal (req 1/3). The earlier records stay in ``state.gates`` as
    history, which is what makes the original decision reviewable.
    """
    latest = None
    for gate in state.gates:
        if gate.name == GATE:
            latest = gate
    return (
        latest is not None
        and latest.decision == "denied"
        and latest.mechanism == "review-loop"
    )


def _apply_from_prompt(
    worktree: Path,
    rel: str,
    supplied: Path,
    *,
    run_id: str,
    workspace: WorkspacePaths,
    branch: str,
    base_branch: str,
) -> tuple[int | None, dict[str, str]]:
    """Copy an operator-supplied prompt onto the canonical path (H1.3 req 4).

    Returns ``(refusal, provenance)``: a docs/specs/06-configuration.md §14 exit code when the copy must not happen,
    otherwise ``None`` plus the ``state.task["from_prompt"]`` mapping — the *supplied* path
    and a ``sha256:<hex>`` over the very bytes written (docs/specs/05-run-state.md §9.2's ``config_hash``
    convention, so the fingerprint can be reproduced with any sha256 tool).

    The supplied file **is** the prompt being reviewed, but the review loop, the evidence
    bundle and :func:`_commit_reviewed_prompt` all key off the worktree-relative canonical
    ``docs/task-prompts/<phase>-<task>-prompt.md``; copying the content in keeps those three
    working without inventing a second path, and the committed version stays in git history.

    Design §13: a blocked run may itself have left uncommitted edits on that path — exactly
    what :func:`_report_blocked_leftovers` reports and never repairs — so a dirty path
    refuses (exit 4) before the copy rather than silently discarding the operator's work. A
    clean path destroys nothing. The refusal prints the same two copy-pasteable clear
    commands the fresh-path dirty-tree refusal does.
    """
    if git.status_short(worktree, paths=[rel]):
        remove_command, branch_command = worktree_clear_commands(
            workspace, branch, base_branch
        )
        print(
            f"--from-prompt refused: run {run_id} left uncommitted changes on the "
            f"canonical prompt path `{rel}` in {worktree}; copying the supplied file over "
            "them would discard that work, which AIDT never does. The path was left "
            "untouched. Commit or stash it, or clear the worktree and branch and start a "
            "fresh run:",
            file=sys.stderr,
        )
        print(f"  {remove_command}", file=sys.stderr)
        print(f"  {branch_command}", file=sys.stderr)
        return EXIT_REFUSED, {}
    try:
        content = supplied.read_bytes()
    except OSError as exc:
        print(f"--from-prompt: cannot read {supplied}: {exc}", file=sys.stderr)
        return 2, {}
    destination = worktree / rel
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
    except OSError as exc:
        print(f"--from-prompt: cannot write {destination}: {exc}", file=sys.stderr)
        return EXIT_REFUSED, {}
    return None, {
        "path": str(supplied),
        "hash": f"sha256:{hashlib.sha256(content).hexdigest()}",
    }


def blocked_resume_reason(state: RunState) -> str:
    """A blocked run's recorded reason, re-read from its own records (H1.2 req 6).

    Three shapes, in the order the loop records them: the author's ``blocked:`` line; the
    last recorded review's verdict plus findings summary (the loop's own
    :func:`aidw.verdict.parse_verdict`/:func:`aidw.findings.parse_review_findings`, the
    same re-read a resume rebuild uses); and a denied ``approve-task-prompt`` gate, whose
    mechanism ``review-loop`` marks the loop's own verdict shapes, ``spec-gap`` /
    ``unclassified`` mark G1.1's classification stops, and anything else is a gate decision.
    Never raises: artifacts that are gone degrade to
    ``the run recorded no reason`` rather than a traceback.
    """
    parts: list[str] = []
    author = state.stage("task-prompt")
    author_reason = _parse_blocked(_read_out(author)) if author is not None else None
    if author_reason is not None:
        parts.append(
            "the task-prompt author reported `blocked:` "
            f"{author_reason or '(no reason given)'}"
        )
    review = _last_review_record(state)
    if review is not None:
        text = _read_out(review) or ""
        verdict = parse_verdict(text)
        findings, _problems = parse_review_findings(text)
        parts.append(
            f"the last recorded review ({review.name}) returned "
            f"{verdict or 'an ambiguous verdict'} — {findings_summary(findings)}"
        )
    gate = next(
        (
            gate
            for gate in reversed(state.gates)
            if gate.name == GATE and gate.decision == "denied"
        ),
        None,
    )
    if gate is not None:
        if gate.mechanism == "review-loop":
            parts.append(f"the `{GATE}` gate was denied by the review loop")
        elif gate.mechanism in (SPEC_GAP_MECHANISM, UNCLASSIFIED_MECHANISM):
            # G1.1's stops are the loop's own decisions about the review's classification,
            # not a human-gate denial, so the generic wording below would mislabel them.
            parts.append(
                f"the `{GATE}` gate was denied by the task review's finding "
                f"classification (mechanism `{gate.mechanism}`)"
            )
        else:
            parts.append(
                f"the `{GATE}` gate was denied by a human decision "
                f"(mechanism `{gate.mechanism}`)"
            )
    return "; ".join(parts) if parts else "the run recorded no reason"


def _refuse_blocked_resume(state: RunState, branch: str) -> None:
    """Print the exit-3 refusal for a blocked run with no fix-cycle path (H1.2/H1.3).

    Mutates nothing. A blocked run is not a failed one: docs/specs/05-run-state.md §9.3 sets
    ``resume.next_stage`` only when a stage fails, so there is no stage to continue from,
    and re-authoring would discard the reviewed prompt silently. H1.3 scopes the refusal to
    the shapes a fix cycle cannot help — an author ``blocked:`` report (no recorded review)
    and a human-gate denial (the review already approved) — because neither holds terminal
    findings to batch; ``--from-prompt`` is their forward path. Exit 3 is docs/specs/06-configuration.md §14's
    "workflow blocked (needs human)" — not a usage error (2) and not a preflight refusal
    (4), which stay reserved for the no-matching-run, still-running and worktree cases.
    """
    print(
        f"resume refused: run {state.run_id} for `{branch}` is blocked, not failed — a "
        "blocked run records no `resume.next_stage` (docs/specs/05-run-state.md §9.3), so there is no stage "
        "to continue from, and this block shape has no terminal review whose findings a "
        f"fix cycle could take. Recorded reason: {blocked_resume_reason(state)}. Fix the "
        "cause and start a fresh run, or continue the review loop from a prompt file you "
        "supply with `--from-prompt <path>`.",
        file=sys.stderr,
    )


def _mark_failed(state: RunState, directory: Path, stage_name: str) -> None:
    """Record a failed stop and the stage a ``--resume`` continues at (H1.2 req 3).

    One helper for every ``return 1`` site in :func:`run`, because the key the resume
    read-back keys on must not be missed at any of them.
    """
    state.status = FAILED
    state.resume = {"next_stage": stage_name}
    save(directory, state)


def _mark_blocked(state: RunState, directory: Path) -> None:
    """Record a blocked stop with **no** ``next_stage`` (H1.2 req 3, docs/specs/05-run-state.md §9.3).

    Clearing rather than leaving the resumed run's previous ``next_stage`` in place is
    load-bearing: a resumed failed run that ends blocked must not look resumable.
    """
    state.status = BLOCKED
    state.resume = {}
    save(directory, state)


# --------------------------------------------------------------------------- #
# The phase pipeline (06-M1.9, docs/specs/08-decisions.md §17 Z23(a))
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Request:
    """The CLI invocation this run answers, threaded to every driver phase (06-M1.9).

    One frozen record instead of twenty-one driver parameters, so a phase reads the flags
    it needs from here and cannot capture a stale value from an enclosing scope — the
    closure-capture trap this decomposition had to avoid. ``from_prompt`` is the operator's
    *argument*; :class:`_Continuation` carries the path it resolves to.
    """

    phase: str
    epic: str
    task: str
    repo: TargetRepo
    aidt: ToolkitPaths
    workspace: WorkspacePaths
    label: str | None
    approve_all: bool
    skip_gates: frozenset[str]
    deny_gates: frozenset[str]
    gate_default: str | None
    require_approval: bool
    strict: bool
    dry_run: bool
    no_fetch: bool
    allow_incomplete_prereqs: bool
    max_revisions: int | None
    resume: bool
    from_stage: str | None
    from_prompt: Path | None
    stream: bool


@dataclass(frozen=True)
class _Stop:
    """A **driver** phase stopped the run, so the driver returns ``code`` (06-M1.9).

    The idiom every decomposed workflow shares (06-M1.5/M1.7, Z23(a)): the phase decides
    *why* it stopped and performs the writes that exit owns (``_mark_failed``/
    ``_mark_blocked``, the ``save``); the driver only decides to return. ``code`` is the
    docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §14 exit code. It is deliberately distinct from the revision loop's
    :class:`Stop` — a round phase's marker is translated at :func:`_revise_once`'s return
    edge.
    """

    code: int


@dataclass(frozen=True)
class Continue:
    """The revision loop goes round again (06-M1.9 req 3, Z23(a)).

    ``converged`` marks the loop's **successful** end: the round's review returned
    ``Approve``, so the driver runs the post-loop half and returns 0. It is a flag on
    ``Continue`` rather than a third variant because Z23 fixes the return type as the
    two-variant ``Continue|Stop``. Representing the converged round as a :class:`Stop`
    would route a successful approval through the stopped path — ``_mark_blocked`` and
    exit 3 where the design says commit and 0.
    """

    converged: bool = False


@dataclass(frozen=True)
class Stop:
    """The revision loop stops and the driver returns ``code`` (06-M1.9 req 3, Z23(a)).

    ``code`` is the exit code the round phase already decided and recorded — its status,
    its ``_mark_blocked``/``_mark_failed`` and its review-outcome record all happened before
    this marker was built. It is the loop-level counterpart of :class:`_Stop`, which the
    round phases themselves return.
    """

    code: int


@dataclass(frozen=True)
class _Preflight:
    """What the config ladder and the roadmap resolution settled before any run exists.

    ``resolved_config``/``max_revisions`` come from the shared ladder (06-M1.4, Z23(b))
    plus the §3.4 path check; ``entries``/``entry``/``branch_name`` from the roadmap;
    ``incomplete`` (L1.2) and ``spec_gaps`` (G1.2) are computed once here, beside each
    other and before the ``dry_run`` split, so the dry-run note and the real-run refusal
    cannot disagree.
    """

    ladder: PreflightResult
    resolved_config: ResolvedConfig
    max_revisions: int
    runs_root: Path
    roadmap_dir: str
    specs_dir: str | None
    entries: list[RoadmapTask]
    entry: RoadmapTask
    branch_name: str
    incomplete: list[RoadmapTask]
    spec_gaps: list[str]
    #: The ``READY`` preflight report's repo-relative path (07-C8.2 requirement 1). ``None``
    #: until :func:`_phase_preflight_stage` has read a passing report, and on every path that
    #: has none: a ``--dry-run`` (which plans ``P0`` and writes nothing), a takeover (a resume
    #: never repeats a run-scoped preflight) and every refused run.
    ready_report_rel: str | None = None


@dataclass(frozen=True)
class _Continuation:
    """The run this invocation continues or replaces, and the budget its loop runs under.

    ``takeover`` is what the rest of the run means by "this invocation resumes" (H1.2
    req 1/6); ``block_continuation`` is true only for a *blocked* run's forward path; a
    ``fix_cycle`` is that path without ``--from-prompt``, which runs one round past the
    recorded reviews (H1.3 req 2, L4.1) under ``loop_max_revisions``.
    """

    existing: RunState | None
    takeover: bool
    block_continuation: bool
    fix_cycle: bool
    loop_max_revisions: int
    #: The ``--from-prompt`` argument, resolved worktree-first by this phase (X3.2 req 3).
    from_prompt: Path | None


@dataclass(frozen=True)
class _Base:
    """The ladder's remainder — the loaded agents and the canonical prompt path (§3.2/E4.6)."""

    agents: Mapping[str, AgentConfig]
    default_rel: str


@dataclass(frozen=True)
class _Located:
    """The task worktree, with the target and agents re-resolved against it (§3.2, E2.4).

    A dry run never creates one: ``target`` stays the control root and the plan prints the
    ``worktree add`` it would have run (W1.2).
    """

    target: TargetRepo
    agents: Mapping[str, AgentConfig]


@dataclass(frozen=True)
class _Locked:
    """The held run lock — released by ``run``'s ``finally`` on every exit path (§3.2)."""

    run_lock: lock.RunLock


@dataclass
class _Selection:
    """The two *forcing* stage positions, mutated as the run encounters stages (H1.2 req 4/5).

    ``resume_position`` is where the failed run stopped (``state.resume.next_stage``) and
    ``forced_position`` is ``--from``'s explicit override, applied on *encounter* rather
    than from an up-front name list. Both used to be ``nonlocal`` closures over ``run``'s
    locals; they live on this one mutable record instead so :func:`note_from` and
    :func:`should_run` can be module-level and thread the state explicitly.
    """

    resume_position: tuple[int, int, int] | None = None
    forced_position: tuple[int, int, int] | None = None


@dataclass(frozen=True)
class _Opened:
    """The run record plus every value the post-lock phases read (06-M1.9 req 4).

    The resolved chain (``request`` → ``preflight`` → ``continuation`` → ``base`` →
    ``located``) is referenced rather than copied, so a phase reads one resolution and
    cannot drift from it; ``state``/``directory``/``logger`` are the run's own record and
    ``selection`` is the mutable ``--from``/resume position the author and every later stage
    consult.
    """

    request: _Request
    preflight: _Preflight
    continuation: _Continuation
    base: _Base
    located: _Located
    state: RunState
    directory: Path
    logger: RunLogger | NullLogger
    selection: _Selection


@dataclass(frozen=True)
class _Authored:
    """The opened run plus the author round's plan, record and reuse decision.

    ``dry_specs`` is the registry's ``rounds=()`` expansion (the author plus
    ``task-review-1``), which the dry-run terminal prints as its plan; ``reuse_author`` is
    false whenever the author actually ran — including under ``--dry-run`` — so the
    conciseness budget is measured exactly once, on the author's own output (L5.3).
    """

    opened: _Opened
    author: str
    dry_specs: Mapping[str, StageSpec]
    rec1: StageRecord
    reuse_author: bool


@dataclass(frozen=True)
class _Prompted:
    """The authored run plus the verified prompt the loop reviews and the commit owns."""

    authored: _Authored
    prompt_path: Path
    rel: str

    @property
    def opened(self) -> _Opened:
        """The run the prompt belongs to — the one record every later phase threads."""
        return self.authored.opened


@dataclass
class _Loop:
    """The revision loop's position, threaded explicitly through every round phase (§8.1).

    ``review_index``, ``revisions``, ``rounds``, ``fix_batches``, ``baseline_prompt``,
    ``previous_review_text``, ``verdict`` and ``review_text`` are mutated across iterations
    and read afterwards — ``_record_review_outcome`` needs ``revisions``/``rounds``, the
    terminal-review rule needs ``revisions >= loop_max_revisions - 1`` with the *effective*
    budget, and the post-loop summary needs ``verdict`` — so they live on one mutable record
    every round phase receives (06-M1.9 req 4), never in a closure and never in
    ``_revise_once``'s return value, whose two-variant ``Continue|Stop`` protocol Z23 fixes.
    Losing one breaks the recorded per-round summary or the terminal-review rule.
    """

    review_index: int = 0
    revisions: int = 0
    rounds: list[ReviewRound] = field(default_factory=list)
    fix_batches: list[stage_registry.FixBatch] = field(default_factory=list)
    baseline_prompt: str | None = None
    previous_review_text: str | None = None
    verdict: str | None = None
    review_text: str = ""


@dataclass(frozen=True)
class _Reviewed:
    """One round's review: its verdict, parsed findings and whether it ran here (L2.3/L4.2).

    ``review_ran`` is false for a round the run already recorded (a resume re-reads it),
    and ``replay_only`` is a *fix-cycle* continuation's recorded round, whose verdict was
    already decided by the blocked run (H1.3 req 2/3). Both are carried so the round phases
    can order their refusals without re-deriving them.
    """

    name: str
    verdict: str | None
    findings: list[ParsedFinding]
    problems: list[str]
    findings_count: int
    blocking: list[ParsedFinding]
    could_fix: list[ParsedFinding]
    review_ran: bool
    replay_only: bool


@dataclass(frozen=True)
class _Converged:
    """This round's plain ``Approve``: the loop's successful end, never a stop (L4.2)."""


@dataclass(frozen=True)
class _Fix:
    """The round's fix and reconcile stages, expanded from the appended batch (E4.3, L3.4)."""

    fix_specs: tuple[StageSpec, ...]
    reconcile_spec: StageSpec
    fix_stage_count: int
    briefs: Mapping[str, str]
    unparseable: bool
    problems: list[str]
    blocking: list[ParsedFinding]
    could_fix: list[ParsedFinding]


def run(
    *,
    phase: str,
    epic: str,
    task: str,
    repo: TargetRepo,
    aidt: ToolkitPaths,
    workspace: WorkspacePaths,
    label: str | None = None,
    approve_all: bool = False,
    skip_gates: list[str] | None = None,
    deny_gates: list[str] | None = None,
    gate_default: str | None = None,
    require_approval: bool = False,
    strict: bool = False,
    dry_run: bool = False,
    no_fetch: bool = False,
    allow_incomplete_prereqs: bool = False,
    max_revisions: int | None = None,
    resume: bool = False,
    from_stage: str | None = None,
    from_prompt: Path | None = None,
    stream: bool = False,
) -> int:
    """Author and review a task prompt — the §8.1 phase pipeline, sequenced.

    The driver owns two things only: sequencing the phases and acting on an early-exit
    marker (Z23(a), 06-M1.9); every refusal, plan and field lives in the phase that owns
    it, and the ``finally`` here releases the worktree lock on every path (§3.2/§3.10).
    """
    request = _Request(
        phase=phase, epic=epic, task=task, repo=repo, aidt=aidt, workspace=workspace,
        label=label, approve_all=approve_all, skip_gates=frozenset(skip_gates or ()),
        deny_gates=frozenset(deny_gates or ()), gate_default=gate_default,
        require_approval=require_approval, strict=strict, dry_run=dry_run,
        no_fetch=no_fetch, allow_incomplete_prereqs=allow_incomplete_prereqs,
        max_revisions=max_revisions, resume=resume, from_stage=from_stage,
        from_prompt=from_prompt, stream=stream,
    )
    preflight = _phase_preflight(request)
    if isinstance(preflight, _Stop):
        return preflight.code
    continuation = _phase_continuation(request, preflight)
    if isinstance(continuation, _Stop):
        return continuation.code
    guarded = _phase_base(request, preflight, continuation)
    if isinstance(guarded, _Stop):
        return guarded.code
    base = _phase_confirm(request, preflight, continuation)
    if isinstance(base, _Stop):
        return base.code
    # 07-C8.2: P0, the ladder's last rung — before branch setup, after the L1.1 fetch.
    preflight = _phase_preflight_stage(request, preflight, continuation, base)
    if isinstance(preflight, _Stop):
        return preflight.code
    located = _phase_worktree(request, preflight, continuation, base)
    if isinstance(located, _Stop):
        return located.code
    locked = _phase_lock(request, located)
    if isinstance(locked, _Stop):
        return locked.code
    try:
        opened = _phase_open(request, preflight, continuation, base, located)
        if isinstance(opened, _Stop):
            return opened.code
        authored = _phase_author(opened)
        if isinstance(authored, _Stop):
            return authored.code
        if request.dry_run:
            return _phase_dry_run(authored)
        prompted = _phase_prompt(authored)
        if isinstance(prompted, _Stop):
            return prompted.code
        loop = _Loop()
        revised = _phase_revise(prompted, loop)
        if isinstance(revised, _Stop):
            return revised.code
        return _phase_post_loop(prompted, loop)
    finally:
        locked.run_lock.release()


def _phase_preflight(request: _Request) -> _Preflight | _Stop:
    """Run the shared config ladder, the read-path check and the roadmap resolution.

    Everything here refuses **before** any run record, branch or worktree, and regardless of
    ``--dry-run``: config ERRORs and ``check_compatibility`` (E3.2/E3.3, D10) and the
    declared stage list at ``RUNG_STAGE_LIST`` (E4.5a) come from the one shared ladder
    (06-M1.4, Z23(b)); a named-but-missing ``paths:`` read-path is exit 2 (E3.7,
    EXTRACTION.md §3.4); a roadmap task that does not exist and a malformed
    ``repo.branch_pattern`` are usage errors (exit 2, docs/specs/06-configuration.md §14, docs/specs/01-overview.md §3.4); an entry citing a
    missing/unlocatable/empty spec section is a human-fixable defect (exit 3, G1.2).
    """
    # The ladder stops after the stage-list rung: `validate_paths`, the predecessor /
    # spec-gap / fetch block and — crucially — the stale-base refusal must keep firing
    # *before* `load_all`, so a stale base leaves no run directory (exit 4 before any
    # bad-agent-config exit 2). The remainder resumes in `_phase_confirm`.
    ladder = run_preflight(
        "prompt",
        toolkit_root=request.aidt.root,
        repo_root=request.repo.root,
        toolkit_version=__version__,
        strict=request.strict,
        overrides=ConfigOverrides(max_revisions=request.max_revisions),
        stop_after=RUNG_STAGE_LIST,
    )
    if ladder.refusal is not None:
        print(ladder.refusal[1], file=sys.stderr)
        return _Stop(ladder.refusal[0])
    resolved_config = ladder.resolved_config
    path_issues = validate_paths(resolved_config, request.repo.root)
    if path_issues:
        print(format_issues(path_issues), file=sys.stderr)
        return _Stop(2)
    max_revisions = resolved_config["max_revisions"].value
    # D15/D17: the roadmap location is target-repo configuration — `paths.roadmap_dir` plus
    # `paths.roadmap_glob`, both resolved above; `roadmap.py`'s `_FILENAME_RE` stays the
    # phase authority. G1.3's optional `paths.specs_dir` is not a read-path, so
    # `validate_paths` never stat's it.
    roadmap_dir = str(resolved_config["paths.roadmap_dir"].value)
    specs_entry = resolved_config.get("paths.specs_dir")
    specs_dir = (
        str(specs_entry.value)
        if specs_entry is not None and specs_entry.is_set and specs_entry.value is not None
        else None
    )
    entries = load_tasks(
        request.repo.root / roadmap_dir,
        str(resolved_config["paths.roadmap_glob"].value),
    )
    entry = find_task(entries, request.phase, request.epic, request.task)
    if entry is None:
        print(
            f"roadmap task not found: phase={request.phase} "
            f"epic={request.epic} task={request.task}",
            file=sys.stderr,
        )
        return _Stop(2)

    # EXTRACTION.md §3.4: the branch/worktree name comes from `repo.branch_pattern`, not
    # the task id, through `implement`'s one formatter so both workflows cannot drift.
    branch_name = derive_branch_name(
        request.repo.branch_pattern, phase=request.phase, task=request.task
    )
    if branch_name is None:
        print(
            f"malformed repo.branch_pattern {request.repo.branch_pattern!r}: it must be a "
            "format string referencing both `{phase}` and `{task}` "
            '(e.g. "{phase}-{task}").',
            file=sys.stderr,
        )
        return _Stop(2)

    # L1.2 (docs/specs/04-workflows.md §8.1, docs/specs/05-run-state.md §11): a strictly earlier line of the target's own phase file,
    # never epic-id order and never across files (phase 00's backlog must not block 02).
    incomplete = _incomplete_predecessors(entries, entry)
    # G1.2 (docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z19): from exactly the inputs `_render_evidence_bundle` uses,
    # so the evidence bundle and this check cannot drift on what an entry cites.
    citation_task_line, citation_done_block = _task_citation_inputs(
        request.repo, entry, roadmap_dir=roadmap_dir
    )
    spec_gaps = _spec_feasibility_gaps(
        request.repo,
        entry,
        citation_task_line,
        citation_done_block,
        specs_dir=specs_dir,
    )
    return _Preflight(
        ladder=ladder,
        resolved_config=resolved_config,
        max_revisions=max_revisions,
        runs_root=request.workspace.state_root / "runs",
        roadmap_dir=roadmap_dir,
        specs_dir=specs_dir,
        entries=entries,
        entry=entry,
        branch_name=branch_name,
        incomplete=incomplete,
        spec_gaps=spec_gaps,
    )


def _phase_continuation(request: _Request, preflight: _Preflight) -> _Continuation | _Stop:
    """Settle which run this invocation continues, its flags' usage errors and its budget.

    The lookup runs on a fresh invocation too, mirroring ``implement.run``: a crashed run
    releases its worktree lock but keeps a stale ``running`` record, and a fresh run that
    ignored it would mint a second run id over the same worktree. Every refusal here lands
    before the confirmation, the base-branch preflights, the locate, the lock and any state
    write (H1.2 req 1/5/6, H1.3 req 1/4/7).
    """

    branch_name = preflight.branch_name
    runs_root = preflight.runs_root
    # `--dry-run` never takes a run over (req 8, W1.2): it always plans the fresh author +
    # `task-review-1` baseline. `--from-prompt` alone is a takeover (H1.3 req 4/7).
    existing = _latest_prompt_run(runs_root, branch_name)
    takeover = (request.resume or request.from_prompt is not None) and not request.dry_run
    if existing is not None and existing.status == RUNNING and not request.resume and not takeover:
        # Not `--dry-run`-gated: a dry run must not plan a second author over a run that a
        # live-or-crashed process still owns.
        print(
            f"another prompt run for `{branch_name}` is still marked running: "
            f"{existing.run_id}. Use --resume or finish it.", file=sys.stderr,
        )
        return _Stop(EXIT_REFUSED)

    from_prompt = request.from_prompt
    if from_prompt is not None:
        if request.from_stage is not None:
            print(
                "--from and --from-prompt cannot be combined: `--from-prompt` starts the "
                "continuation's review loop at `task-review-1` over the supplied content, "
                "so a `--from` stage name would contradict the route.", file=sys.stderr,
            )
            return _Stop(2)
        # X3.2 req 3: worktree-first, through the same pure rule `aidw implement` applies.
        # The worktree root is the *planned* path, never `git.worktree_for_branch`, so this
        # refusal lands before branch setup's side effects (`add_worktree`, the lock,
        # `create_run`) on a typo'd path.
        from_prompt_root = (request.workspace.workspace_root / branch_name).resolve()
        resolved_from_prompt = resolve_prompt_argument(from_prompt, request.repo.root, from_prompt_root)
        if resolved_from_prompt is None:
            print(
                f"--from-prompt: the path must live inside the repository: {from_prompt} "
                f"(resolved against the task worktree {from_prompt_root} or the control "
                f"root {request.repo.root}, never the cwd). Pass a repo-relative path, or "
                "an absolute one under either root.", file=sys.stderr,
            )
            return _Stop(2)
        from_prompt, _from_prompt_rel = resolved_from_prompt
        if not from_prompt.is_file():
            print(f"--from-prompt: no such file: {from_prompt}", file=sys.stderr)
            return _Stop(2)
        if not request.dry_run and (existing is None or existing.status != BLOCKED):
            detail = "no earlier prompt run exists for it" if existing is None else (
                f"run {existing.run_id} is `{existing.status}`, not `blocked`"
            )
            print(
                "--from-prompt continues a *blocked* prompt run for "
                f"`{branch_name}`: {detail}. A failed run uses --resume/--from.",
                file=sys.stderr,
            )
            return _Stop(2)

    # H1.3 req 1: a blocked run's forward path is scoped by the shape of the block. Only a
    # review-loop block (and `--from-prompt`, for either shape) continues; an author
    # `blocked:` run and a human-gate denial keep the exit-3 refusal. Deliberately not
    # `--dry-run`-gated — a dry run must not plan an author through a route that is not a
    # forward path for that shape.
    block_continuation = False
    blocked_resume = request.resume or from_prompt is not None
    if existing is not None and existing.status == BLOCKED and blocked_resume:
        if from_prompt is None and not review_loop_block(existing):
            _refuse_blocked_resume(existing, branch_name)
            return _Stop(3)
        block_continuation = not request.dry_run
    if request.resume and not request.dry_run and existing is None:
        print(f"no prompt run to resume for `{branch_name}`.", file=sys.stderr)
        return _Stop(2)

    # Grammar only, and only under the resolved `max_revisions`: every stage the loop
    # records is grammar-valid within budget, so a run record would add no accepted names.
    if request.from_stage is not None and not is_from_stage(request.from_stage, preflight.max_revisions):
        print(_unknown_from_stage_message(request.from_stage, preflight.max_revisions), file=sys.stderr)
        return _Stop(2)

    # H1.3 req 2/4/6: a fix cycle continues the *existing* loop one round past the reviews
    # it recorded (`effective_max_revisions`); `--from-prompt` reviews new content, so it
    # runs under the resolved budget, never a stale extension. `max_revisions` itself stays
    # the resolved value everywhere the grammar is consulted, so a per-run extension never
    # leaks into the loop's bounded name grammar.
    fix_cycle = block_continuation and from_prompt is None
    loop_max_revisions = preflight.max_revisions
    if fix_cycle and existing is not None:
        loop_max_revisions = effective_max_revisions(existing)
    return _Continuation(
        existing=existing, takeover=takeover, block_continuation=block_continuation,
        fix_cycle=fix_cycle, loop_max_revisions=loop_max_revisions,
        from_prompt=from_prompt,
    )


def _phase_base(
    request: _Request, preflight: _Preflight, continuation: _Continuation
) -> _Stop | None:
    """Refuse (or, in a dry run, note) the base-branch preflights that need no agent config.

    The control worktree is whichever worktree has ``repo.base_branch`` checked out (R4),
    never a fixed name. A dry run reports every finding as a note and falls through to the
    plan (docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z14 — never an early return and never a refusal); a real run
    refuses a wrong branch or a dirty tree (exit 4), then — for a run that is not a
    takeover — the unticked predecessors (4, L1.2), the cited-spec gaps (3, G1.2) and the
    stale base (4, L1.1), in that order, because the two local checks are in-memory and an
    unreachable ``origin`` must not be spent first. Everything here runs before
    ``load_all``/``create_run``, so a refusal leaves no run directory, branch, worktree or
    prompt file behind.
    """

    repo = request.repo
    control_branch = git.current_branch(repo.root)
    if request.dry_run:
        if control_branch != repo.base_branch:
            print(
                "[dry-run] a real run requires the base branch "
                f"`{repo.base_branch}` (currently `{control_branch}`)."
            )
        if not git.is_clean(repo.root):
            print("[dry-run] a real run requires a clean working tree.")
        if preflight.incomplete:
            print(
                f"[dry-run] incomplete predecessors for `{preflight.entry.task}` in "
                f"`{preflight.entry.file}`:\n"
                f"{_render_predecessors(preflight.incomplete)}"
            )
        else:
            print(f"[dry-run] no incomplete predecessors in `{preflight.entry.file}`.")
        if preflight.spec_gaps:
            print(
                f"[dry-run] cited spec sections for `{preflight.entry.task}` have problems:\n"
                + "\n".join(f"  {gap}" for gap in preflight.spec_gaps)
            )
        else:
            print(f"[dry-run] no cited-spec-section problems for `{preflight.entry.task}`.")
        print(
            "[dry-run] a real run will fetch and verify the base branch against "
            f"`{REMOTE}/{repo.base_branch}`."
        )
    else:
        if control_branch != repo.base_branch:
            print(
                f"`aidw prompt` must run on the base branch `{repo.base_branch}`; "
                f"currently on `{control_branch}`.",
                file=sys.stderr,
            )
            return _Stop(EXIT_REFUSED)
        if not git.is_clean(repo.root):
            print("working tree is dirty; commit or stash first.", file=sys.stderr)
            return _Stop(EXIT_REFUSED)
        # H1.2: the two *run-scoped* preflights (L1.2's predecessors and L1.1's fetch)
        # belong to the run being resumed and are not repeated (roadmap Notes); the
        # worktree identity and the one-run-per-worktree lock below are.
        if not continuation.takeover:
            if preflight.incomplete:
                if not request.allow_incomplete_prereqs:
                    _refuse_incomplete_predecessors(preflight.entry, preflight.incomplete)
                    return _Stop(EXIT_REFUSED)
                _warn_incomplete_predecessors(preflight.entry, preflight.incomplete)
            if preflight.spec_gaps:
                _refuse_spec_gaps(
                    preflight.entry,
                    preflight.spec_gaps,
                    repo=repo,
                    specs_dir=preflight.specs_dir,
                )
                return _Stop(3)
            refusal = _verify_base_branch(repo, no_fetch=request.no_fetch)
            if refusal is not None:
                return _Stop(refusal)

    return None


def _phase_confirm(
    request: _Request, preflight: _Preflight, continuation: _Continuation
) -> _Base | _Stop:
    """Finish the shared ladder, then confirm a resume before the locate and the lock.

    The ladder's remainder — ``load_all`` (E4.6) and the declared-stage settings (E4.5b) —
    is resumed from the stage-list rung, so the config is not resolved twice and the stage
    list is not re-validated. It runs after :func:`_phase_base` and before branch setup: a
    stale base is exit 4 before a bad agent config's exit 2. implement's F2 position (PR #49
    review follow-up) then prints the completed stages and asks *before* the worktree
    locate, the lock and ``create_run``, so a declined resume exits 4 with no side effect at
    all; ``--yes`` skips the question and a non-interactive session confirms. The rebuilt
    batches are checked against *this* invocation's budget here (H1.2 req 4, H1.3 req 2), so
    a run that recorded more fix rounds than the loop allows refuses (exit 2) as a
    usage/config error before the locate rather than crashing inside the loop.
    """
    repo = request.repo
    preflight_result = run_preflight(
        "prompt",
        toolkit_root=request.aidt.root,
        repo_root=repo.root,
        toolkit_version=__version__,
        strict=request.strict,
        resume=preflight.ladder,
    )
    if preflight_result.refusal is not None:
        print(preflight_result.refusal[1], file=sys.stderr)
        return _Stop(preflight_result.refusal[0])

    if continuation.takeover and continuation.existing is not None:
        print(resume_line(continuation.existing.run_id, "prompt", preflight.branch_name))
        print("completed stages:")
        _print_completed(continuation.existing)
        if not _confirm_resume(request.approve_all):
            print("resume declined.", file=sys.stderr)
            return _Stop(EXIT_REFUSED)
        # `_expand_prompt_loop` raises for more batches than it allows; consult the budget
        # the loop will actually run under, never the resolved one.
        recorded_fix_rounds = (
            0
            if continuation.from_prompt is not None
            else _recorded_fix_rounds(continuation.existing)
        )
        if recorded_fix_rounds > continuation.loop_max_revisions - 1:
            print(
                f"cannot resume run {continuation.existing.run_id}: it recorded "
                f"{recorded_fix_rounds} fix round(s), but max_revisions="
                f"{continuation.loop_max_revisions} allows at most "
                f"{continuation.loop_max_revisions - 1}. Re-run with a budget at least as "
                "large as the run used, or start a fresh run.",
                file=sys.stderr,
            )
            return _Stop(2)
    return _Base(
        agents=preflight_result.agents,
        default_rel=canonical_prompt_rel(request.phase, request.task),
    )


#: Temp-directory prefix for ``P0``'s throwaway run root (07-C8.2 requirement 4). The stage
#: runs **before** ``create_run``, so its transcript must not land in the runs tree: a refusal
#: has to leave no run directory behind, and the report is the stage's durable artifact.
_PREFLIGHT_TMP_PREFIX = "aidw-preflight-"


def _invoke_preflight_stage(
    spec: StageSpec,
    *,
    request: _Request,
    preflight: _Preflight,
    base: _Base,
    dry_run: bool,
) -> StageRecord:
    """Invoke (or plan) ``P0`` outside run state, on the control worktree.

    ``run_stage`` persists into ``run_dir(runs_root, state.run_id)``, and ``P0``'s whole
    reason for sitting where it does is that a refusal leaves **no run record**: the exit-2
    ``NEEDS A DECISION FIRST`` refusal and the exit-3 report/``BLOCKED`` refusals all happen
    before ``create_run``, before the branch and before the prompt file. So the stage runs
    under a throwaway run root in a temp directory that is removed on every path — the
    in-memory ``planned_run`` and ``NullLogger`` pair W1.2/Z14 introduced for the same
    write-free contract, reused here around a real Pi invocation.

    A dry run plans the stage and writes nothing at all (it passes the real runs root and
    ``dry_run=True``, where ``run_stage`` performs no filesystem write), so no report appears
    and the completeness check never runs. A real invocation mints its own run id: the
    planned record's ``<planned>`` placeholder is not a value Pi accepts for
    ``--session-id``, and the stage is the one caller that runs a planned record for real.
    """
    temporary: Path | None = None
    if dry_run:
        runs_root = preflight.runs_root
    else:
        temporary = Path(mkdtemp(prefix=_PREFLIGHT_TMP_PREFIX))
        runs_root = temporary / "runs"
    label = request.label or f"{request.phase}-{request.task}"
    run = planned_run(
        runs_root,
        request.repo.root,
        "prompt",
        label=label,
        strict=request.strict,
        branch=preflight.branch_name,
        toolkit_version=__version__,
    )
    if not dry_run:
        # ``planned_run``'s id is the dry-run placeholder ``<planned>``, and Pi validates
        # ``--session-id`` itself (alphanumerics plus ``-``, ``_`` and ``.``, alphanumeric at
        # both ends), so handing it to a **real** invocation made Pi exit 1 before its first
        # event: every real `aidw prompt` run died in this stage. P0 publishes no record, so
        # only an id is minted here and nothing is ever created under it. ``--dry-run`` keeps
        # the placeholder, so its plan lines stay byte-identical (Z14).
        run = replace(run, run_id=new_run_id(label, "prompt"))
    try:
        record = run_stage(
            spec,
            repo_root=request.repo.root,
            toolkit_root=request.aidt.root,
            state=run,
            logger=NullLogger(stream=request.stream),
            agents=base.agents,
            dry_run=dry_run,
            runs_root=runs_root,
        )
    finally:
        if temporary is not None:
            shutil.rmtree(temporary, ignore_errors=True)
    # The transcript lived in the directory just removed, so the record must not point at it.
    record.artifacts.pop("out", None)
    return record


def _phase_preflight_stage(
    request: _Request,
    preflight: _Preflight,
    continuation: _Continuation,
    base: _Base,
) -> _Preflight | _Stop:
    """Run ``P0`` (or plan it), then act on its report — the preflight ladder's last rung.

    Requirement 4 put it here: after the base-branch, clean-tree, unticked-predecessor and
    cited-spec-gap refusals and after the L1.1 fetch (all of :func:`_phase_base`), and before
    :func:`_phase_worktree` creates anything — so no entry a free check would refuse burns a
    paid Pi invocation, and a fetch refusal leaves no report in the control worktree. The
    check order inside this phase is requirement 3's, and it is load-bearing: a report that
    does not pass the checker is refused **exit 3** (a malformed report is a human's to fix,
    and the Requirement 4 exit-2 signal owns a *well-formed* ``NEEDS A DECISION FIRST``)
    before any verdict is acted on, so a ``READY`` with incomplete coverage can never pass.

    The report is written in the **control** worktree — the refusal precedes the branch — and
    a ``READY`` run carries its relative path forward on :class:`_Preflight` for
    :func:`_phase_open` to move into the task worktree and :func:`_phase_post_loop` to commit
    with the prompt. Every refused path leaves it uncommitted there, named by the refusal, as
    the operator's decision input. A takeover repeats none of this (H1.2's run-scoped rule).
    """
    if continuation.takeover:
        return preflight
    entry = preflight.entry
    report_rel = preflight_report_rel(preflight.resolved_config, entry)
    task_line, done_block = _task_citation_inputs(
        request.repo, entry, roadmap_dir=preflight.roadmap_dir
    )
    specs, _briefs = _prompt_plan(
        config=preflight.resolved_config,
        toolkit_root=request.aidt.root,
        target_root=request.repo.root,
        phase=request.phase,
        epic=request.epic,
        task=request.task,
        rel=base.default_rel,
        max_revisions=preflight.max_revisions,
        rounds=[],
    )
    stage = _with_pointer(
        specs["preflight"],
        _preflight_report_context(
            repo=request.repo,
            entry=entry,
            entries=preflight.entries,
            task_line=task_line,
            done_block=done_block,
            roadmap_dir=preflight.roadmap_dir,
            specs_dir=preflight.specs_dir,
            report_rel=report_rel,
        ),
    )
    record = _invoke_preflight_stage(
        stage, request=request, preflight=preflight, base=base, dry_run=request.dry_run
    )
    if request.dry_run:
        print(f"stage:  {record.name} [{record.status}] (planned) model={record.model}")
        print(
            "[dry-run] the preflight writes no report; a real run refuses exit 2 when its "
            f"verdict is `{PREFLIGHT_NEEDS_DECISION}`."
        )
        return preflight
    print_stage(record, repo_root=request.repo.root)
    if record.status != SUCCEEDED:
        print(f"preflight stage failed: {record.error}", file=sys.stderr)
        return _Stop(1)

    report_path = request.repo.root / report_rel
    try:
        report = report_path.read_text(encoding="utf-8")
    except OSError:
        _refuse_preflight_gaps(
            entry,
            report_rel,
            [f"`{PREFLIGHT_REPORT_NAME}` was not written ({report_path})"],
        )
        return _Stop(3)
    cited = _cited_specs(
        request.repo, entry, task_line, done_block, specs_dir=preflight.specs_dir
    )
    gaps = _preflight_report_gaps(
        report, done_block=done_block, cited_labels=[item.label for item in cited]
    )
    if gaps:
        _refuse_preflight_gaps(entry, report_rel, gaps)
        return _Stop(3)
    verdict, _defects = _declared_preflight_verdict(report)
    if verdict == PREFLIGHT_NEEDS_DECISION:
        _refuse_needs_decision(entry, report_rel)
        return _Stop(2)
    if verdict == PREFLIGHT_BLOCKED:
        _refuse_preflight_blocked(entry, report_rel)
        return _Stop(3)
    print(f"preflight: {report_rel} [{verdict}]")
    return replace(preflight, ready_report_rel=report_rel)


def _adopt_preflight_report(
    *,
    control_root: Path,
    target_root: Path,
    report_rel: str,
    logger: RunLogger | NullLogger,
) -> bool:
    """Move a ``READY`` report from the control worktree into the task worktree (Req 1).

    Requirement 1's lifecycle: ``P0`` writes it in the control worktree because the refusal
    precedes any branch; on ``READY`` the workflow moves it to the same relative path in the
    task worktree once ``_phase_worktree`` has created it — before the author stage, so the
    author reads the report in the worktree it runs in, and the control tree ends clean. The
    move is not a commit: :func:`_commit_reviewed_prompt` is the run's single commit point and
    covers the report and the prompt together, both of them this run's owned paths (docs/specs/06-configuration.md §13; the ``I6 pr`` build-results precedent for ``implementation_results_dir`` artifacts).

    Returns whether the report now sits in the task worktree, and **fails closed** when it does
    not: the verdict being settled says nothing about where the file lives, so a move that
    cannot happen leaves the author without its input and the commit without one of its two
    owned paths. That is exit 3 through :func:`_refuse_preflight_not_adopted`, never a warning
    — the run is complete-or-refused, and a half-adopted report is neither.
    """
    source = control_root / report_rel
    destination = target_root / report_rel
    if destination == source:
        return True
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(destination))
    except OSError as exc:  # the lifecycle is not best-effort; see the docstring
        logger.error(f"preflight report not adopted: {report_rel}: {exc}")
        _refuse_preflight_not_adopted(report_rel, exc)
        return False
    logger.info(f"preflight report adopted: {report_rel}")
    return True


def _phase_worktree(
    request: _Request,
    preflight: _Preflight,
    continuation: _Continuation,
    base: _Base,
) -> _Located | _Stop:
    """Locate the task worktree before the author stage, creating it only when none exists.

    Inline Python before any stage, so a refusal leaves no stage record or run state behind
    (EXTRACTION.md §3.2, E2.4). ``git.add_worktree`` returns ``None`` for an
    already-checked-out branch — exactly what an earlier prompt/implement run leaves behind
    — so locating first is what lets a re-run and a resume work at all (H1.2). A resume
    proceeds in the failed run's own worktree; a fresh re-run reuses a located one only when
    it is clean, because a truncated fixer can leave partial prompt edits (docs/specs/06-configuration.md §13). A
    takeover with no worktree is refused (4) naming the recovery command rather than
    re-created silently. A dry run prints the plan and creates nothing.
    """

    repo = request.repo
    branch_name = preflight.branch_name
    if request.dry_run:
        planned_worktree = request.workspace.workspace_root / branch_name
        print(
            f"branch-setup (planned): worktree add -b {branch_name} "
            f"{planned_worktree} {repo.base_branch}"
        )
        return _Located(target=repo, agents=base.agents)

    planned_worktree = (request.workspace.workspace_root / branch_name).resolve()
    worktree = git.worktree_for_branch(repo.root, branch_name)
    if worktree is not None:
        if not continuation.takeover and not git.is_clean(worktree):
            remove_command, branch_command = worktree_clear_commands(request.workspace, branch_name, repo.base_branch)
            print(
                f"branch-setup refused: the existing worktree for `{branch_name}` at "
                f"{worktree} has uncommitted changes (a truncated fixer can leave partial "
                "prompt edits), so a fresh run will neither reuse nor discard them. "
                "Inspect or commit them, or clear the worktree and branch and start again:",
                file=sys.stderr,
            )
            print(f"  {remove_command}", file=sys.stderr)
            print(f"  {branch_command}", file=sys.stderr)
            return _Stop(EXIT_REFUSED)
    elif continuation.takeover and continuation.existing is not None:
        if continuation.block_continuation:
            # H1.3 req 5: a blocked continuation continues in the run's own worktree and
            # never silently re-creates it or re-authors the prompt. Plain `git worktree add`
            # is not offered: a block commits nothing, so the branch's commits are not
            # where the reviewed prompt was.
            print(
                f"continuation refused: run {continuation.existing.run_id} has no worktree "
                f"for `{branch_name}` (missing: {planned_worktree}). A blocked-run "
                "continuation runs in the run's own worktree and never re-creates or "
                "re-authors it; re-author the task prompt with:",
                file=sys.stderr,
            )
            print(f"  aidw prompt {request.phase} {request.epic} {request.task}", file=sys.stderr)
            return _Stop(EXIT_REFUSED)
        base_worktree = request.workspace.workspace_root / repo.base_branch
        print(
            f"resume refused: run {continuation.existing.run_id} has no worktree for "
            f"`{branch_name}` (expected at {planned_worktree}). A resume continues in the "
            "run's own worktree and never re-creates or re-authors it; re-create the "
            "worktree for the existing branch first:",
            file=sys.stderr,
        )
        print(
            f"  git -C {base_worktree} worktree add {planned_worktree} {branch_name}",
            file=sys.stderr,
        )
        return _Stop(EXIT_REFUSED)
    else:
        worktree = git.add_worktree(repo.root, branch_name, base_branch=repo.base_branch)
        if worktree is None:
            remove_command, branch_command = worktree_clear_commands(request.workspace, branch_name, repo.base_branch)
            print(
                f"branch-setup refused: git could not create a worktree for "
                f"`{branch_name}` from `{repo.base_branch}` at {planned_worktree}. The "
                "branch is probably left over from an earlier failed run (one branch, one "
                "worktree) or git refused for another reason; clear it and re-run:",
                file=sys.stderr,
            )
            print(f"  {remove_command}", file=sys.stderr)
            print(f"  {branch_command}", file=sys.stderr)
            return _Stop(EXIT_REFUSED)
    # Re-resolve the target and agents against the worktree: `agent.cwd` was resolved
    # against the control root and would silently keep P1 and every review or fix stage in
    # the wrong worktree (§3.2, E2.4's branch-setup order).
    target = replace(
        TargetRepo.resolve(worktree),
        base_branch=repo.base_branch,
        branch_pattern=repo.branch_pattern,
    )
    agents, _ = load_all(
        request.aidt.root, target.root,
        override_dir=agent_configs_override(preflight.resolved_config, target.root),
    )
    return _Located(target=target, agents=agents)


def _phase_lock(request: _Request, located: _Located) -> _Locked | _Stop:
    """Acquire the one-run-per-worktree lock (EXTRACTION.md §3.2/§3.10, E2.7).

    The key is the *resolved* worktree path — ``target.root``, the same value ``create_run``
    records as ``repo_root`` — never the branch: a detached-HEAD worktree has no branch.
    Acquired immediately before ``create_run`` (the point where the key is final) and
    released on every exit path by the driver's ``finally``, so the worktree cannot stay
    locked until process exit. A dry run acquires the same lock against the control
    worktree, the only tree it has.
    """

    try:
        run_lock = lock.acquire(request.workspace.state_root, located.target.root)
    except lock.LockHeldError as exc:
        print(str(exc), file=sys.stderr)
        return _Stop(EXIT_REFUSED)
    return _Locked(run_lock=run_lock)


def _phase_open(
    request: _Request,
    preflight: _Preflight,
    continuation: _Continuation,
    base: _Base,
    located: _Located,
) -> _Opened | _Stop:
    """Open or take over the run record and settle the stage-selection positions.

    A takeover reuses the recorded object and its run directory exactly as ``implement.py``
    does — no ``create_run``, so later stages append to the same ``state.stages`` and the
    recorded gate outcomes survive ``save()`` (H1.2 req 4/7). A fresh run creates one, or —
    under ``--dry-run`` — the never-saved ``planned_run`` with the ``<run dir>`` placeholder
    (W1.2/Z14: no write, no run, no Pi). ``--from-prompt`` copies the supplied content onto
    the canonical path and records its provenance, refusing exit 4 on a dirty canonical
    path (docs/specs/06-configuration.md §13).
    """

    runs_root = preflight.runs_root
    if continuation.takeover and continuation.existing is not None:
        state = continuation.existing
        directory = run_dir(runs_root, state.run_id)
        logger = RunLogger(directory, stream=request.stream)
        if continuation.fix_cycle:
            # Additive in the free-form `task` dict (docs/specs/05-run-state.md §9.2), so a pre-H1.3
            # `state.json` still loads and no schema field moves.
            state.task["effective_max_revisions"] = continuation.loop_max_revisions
        if continuation.from_prompt is not None:
            refusal, provenance = _apply_from_prompt(
                located.target.root,
                base.default_rel,
                continuation.from_prompt,
                run_id=state.run_id,
                workspace=request.workspace,
                branch=preflight.branch_name,
                base_branch=request.repo.base_branch,
            )
            if refusal is not None:
                return _Stop(refusal)
            state.task["from_prompt"] = provenance
    else:
        # EXTRACTION.md §3.11 (E8.2): one helper so the five workflows cannot record
        # different values for one config.
        config_schema_version, config_hash = config_identity(preflight.resolved_config)
        state = (planned_run if request.dry_run else create_run)(
            runs_root,
            located.target.root,
            "prompt",
            label=request.label or f"{request.phase}-{request.task}",
            task={
                "phase": request.phase,
                "epic": request.epic,
                "task": request.task,
                "title": preflight.entry.title,
            },
            strict=request.strict,
            branch=preflight.branch_name,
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
    logger.info(
        f"prompt workflow {request.phase}/{request.epic}/{request.task}: "
        f"{preflight.entry.title}"
    )
    if not request.dry_run:
        print(f"run:    {state.run_id}")
    print(f"task:   {preflight.entry.title}")

    selection = _Selection()
    if continuation.takeover and continuation.existing is not None:
        next_stage = (continuation.existing.resume or {}).get("next_stage")
        if isinstance(next_stage, str):
            selection.resume_position = prompt_stage_position(next_stage)
            if selection.resume_position is not None:
                logger.info(f"resume: continuing at {next_stage}")
    if continuation.from_prompt is not None and not request.dry_run:
        # H1.3 req 4: position 2 is `task-review-1`; `task-prompt` sorts before it, so the
        # author record is still reused and the run never re-authors. A bound rather than
        # skipping the old reviews is load-bearing: their recorded `succeeded` text would
        # otherwise re-parse as stale findings.
        selection.forced_position = prompt_stage_position("task-review-1")
        logger.info("--from-prompt: re-running the review loop from task-review-1")
    return _Opened(
        request=request,
        preflight=preflight,
        continuation=continuation,
        base=base,
        located=located,
        state=state,
        directory=directory,
        logger=logger,
        selection=selection,
    )


def _phase_author(opened: _Opened) -> _Authored | _Stop:
    """Run P1 — or reuse the author a resume already recorded — and plan the first review.

    P1 and the first review come from the registry (E4.3). ``rounds=()`` expands to the
    author plus one review (``task-review-1``) — the unchanged dry-run baseline; the loop
    re-expands as real verdicts accumulate. A resume that already has a ``succeeded`` author
    never re-authors: the recorded stage is the review loop's input, so its record (and
    ``out.txt``) is read instead. ``--from task-prompt`` forces it back on, and a failed
    author re-runs because its record is not ``succeeded`` (H1.2 req 4).
    """
    request = opened.request
    # 07-C8.2 req 1: a READY report moves from the control worktree into the task worktree at
    # the same relative path, before the author stage reads it. A dry run never has one. A move
    # that cannot happen blocks the run here (exit 3) instead of authoring a prompt whose
    # settled decisions never reached the worktree and then committing it without the report
    # (Z61; the run record exists by now, so the stop is recorded, not just printed).
    if opened.preflight.ready_report_rel is not None and not request.dry_run:
        adopted = _adopt_preflight_report(
            control_root=request.repo.root,
            target_root=opened.located.target.root,
            report_rel=opened.preflight.ready_report_rel,
            logger=opened.logger,
        )
        if not adopted:
            _mark_blocked(opened.state, opened.directory)
            return _Stop(3)
    dry_specs, _dry_briefs = _prompt_plan(
        config=opened.preflight.resolved_config,
        toolkit_root=request.aidt.root,
        target_root=opened.located.target.root,
        phase=request.phase,
        epic=request.epic,
        task=request.task,
        rel=opened.base.default_rel,
        max_revisions=opened.continuation.loop_max_revisions,
        rounds=[],
    )
    author = dry_specs["task-prompt"]
    note_from(opened.selection, author.name, request=request, logger=opened.logger)
    author_record = opened.state.stage(author.name)
    reuse_author = (
        not request.dry_run
        and author_record is not None
        and author_record.status == SUCCEEDED
        and not should_run(opened.selection, opened.state, author.name)
    )
    if reuse_author:
        print(f"stage:  {author.name} [skipped]")
        rec1 = author_record
    else:
        rec1 = run_stage(
            author,
            repo_root=opened.located.target.root,
            toolkit_root=request.aidt.root,
            runs_root=opened.preflight.runs_root,
            state=opened.state,
            logger=opened.logger,
            agents=opened.located.agents,
            dry_run=request.dry_run,
            config=opened.preflight.resolved_config,
        )
        print_stage(rec1, repo_root=opened.located.target.root)
    return _Authored(
        opened=opened,
        author=author.name,
        dry_specs=dry_specs,
        rec1=rec1,
        reuse_author=reuse_author,
    )


def _phase_dry_run(authored: _Authored) -> int:
    """Plan ``task-review-1`` and end the dry run — no Pi, no run, no write (W1.2/Z14).

    The plan is exactly the fresh baseline: the author it already planned plus one review.
    It never enters the revision loop, and it prints the same ``dry-run complete; Pi not
    invoked`` line as before.
    """
    opened = authored.opened
    rec2 = run_stage(
        authored.dry_specs["task-review-1"],
        repo_root=opened.located.target.root,
        toolkit_root=opened.request.aidt.root,
        runs_root=opened.preflight.runs_root,
        state=opened.state,
        logger=opened.logger,
        agents=opened.located.agents,
        dry_run=True,
        config=opened.preflight.resolved_config,
    )
    print(f"stage:  {rec2.name} [{rec2.status}] (planned) model={rec2.model}")
    print("dry-run complete; Pi not invoked")
    return 0


def _phase_prompt(authored: _Authored) -> _Prompted | _Stop:
    """Verify the author's output: the ``blocked:`` marker, the prompt path, its budget.

    L1.3: the blocked report is detected **before** ``_resolve_prompt_path`` tries the first
    line as a path and falls back to the conventional location, so a ``blocked:`` line is
    never silently ignored. The author stage stays ``succeeded`` (it exited 0 with a valid
    report); the *run* is what is blocked (exit 3) and no commit, review or fix stage
    follows. A ``--from-prompt`` route reviews the canonical path it wrote, never the
    author's stale output. The conciseness budget (L5.3) is the author's postcondition, so
    it is not re-measured on a resume. Then the run's branch is recorded and saved.
    """

    opened = authored.opened
    request = opened.request
    state = opened.state
    target = opened.located.target
    if authored.rec1.status != SUCCEEDED:
        print(f"task-prompt stage failed: {authored.rec1.error}", file=sys.stderr)
        _mark_failed(state, opened.directory, authored.rec1.name)
        return _Stop(1)
    # H1.3 req 4: a `--from-prompt` continuation reviews the operator's content, so the
    # author's recorded marker no longer governs the run — re-reading the old line would
    # re-block it before the supplied prompt was ever reviewed.
    blocked_reason = (
        None
        if opened.continuation.from_prompt is not None
        else _parse_blocked(_read_out(authored.rec1))
    )
    if blocked_reason is not None:
        reason = blocked_reason or "no reason given"
        opened.logger.error(f"task-prompt author reported blocked: {reason}")
        _report_blocked_leftovers(target.root, branch=opened.preflight.branch_name)
        _mark_blocked(state, opened.directory)
        print(f"blocked: {reason}", file=sys.stderr)
        return _Stop(3)

    prompt_path = (
        target.root / opened.base.default_rel
        if opened.continuation.from_prompt is not None
        else _resolve_prompt_path(target.root, authored.rec1, opened.base.default_rel)
    )
    if prompt_path is None:
        print(
            f"generated task prompt not found at {opened.base.default_rel}",
            file=sys.stderr,
        )
        # H1.2 req 3: name the author. Its record is `succeeded`, but a resume forces from
        # `next_stage`, so re-authoring is exactly the recovery.
        _mark_failed(state, opened.directory, authored.author)
        return _Stop(1)
    rel = prompt_path.relative_to(target.root).as_posix()
    print(f"prompt: {rel}")
    if not authored.reuse_author:
        budget_reason = _check_conciseness(prompt_path, rel)
        if budget_reason is not None:
            # L5.3: a workflow-level quality bound, not a gate. At the default it warns and
            # the review loop still runs; `--strict` refuses with the stage-failure exit 1,
            # records FAILED and no gate, and leaves the committed prompt/branch as-is.
            if request.strict:
                print(f"refusing (--strict): {budget_reason}", file=sys.stderr)
                _mark_failed(state, opened.directory, authored.author)
                return _Stop(1)
            print(f"warning: {budget_reason}", file=sys.stderr)
    state.git["branch"] = opened.preflight.branch_name
    save(opened.directory, state)
    return _Prompted(authored=authored, prompt_path=prompt_path, rel=rel)


def _phase_revise(prompted: _Prompted, loop: _Loop) -> _Stop | None:
    """Drive the revision loop until it converges, or carry a round's exit code out.

    The loop itself is :func:`_revise_once`'s job (Z23(a)): this phase only owns iteration —
    round again on a plain ``Continue``, stop on the converged flag, return on a ``Stop``.
    A converged loop is **not** a stop: the caller runs the post-loop half and returns 0.
    """
    while True:
        outcome = _revise_once(prompted, loop)
        if isinstance(outcome, Stop):
            return _Stop(outcome.code)
        if outcome.converged:
            return None


def _revise_once(prompted: _Prompted, loop: _Loop) -> Continue | Stop:
    """One bounded review round — the loop's body, as a driver (Z23(a), 06-M1.9 req 3).

    Sequences the round phases and translates their outcomes into the loop protocol at its
    return edge: a round phase's :class:`_Stop` becomes the loop :class:`Stop` carrying the
    same exit code, the converged round (an ``Approve`` review) becomes the flagged
    :class:`Continue`, and any other round outcome is a plain ``Continue``. The enclosing
    ``while`` inspects only ``Continue``/``Stop`` — never a round phase's result and never
    its ``_Stop`` marker.

    The fail-closed order is the spec's and is load-bearing: the review, the resume-drift
    guard, the classification stop, M2, ``Approve``, ``Blocked``, the terminal budget, then
    the fix batch and its reconcile. Reordering changes which failure fires first when
    several hold.
    """
    reviewed = _phase_round_review(prompted, loop)
    if isinstance(reviewed, _Stop):
        return Stop(reviewed.code)
    guarded = _phase_round_guard(prompted, loop, reviewed)
    if isinstance(guarded, _Stop):
        return Stop(guarded.code)
    classified = _phase_round_classify(prompted, loop, reviewed)
    if isinstance(classified, _Stop):
        return Stop(classified.code)
    contradicted = _phase_round_contradiction(prompted, loop, reviewed)
    if isinstance(contradicted, _Stop):
        return Stop(contradicted.code)
    decided = _phase_round_verdict(prompted, loop, reviewed)
    if isinstance(decided, _Stop):
        return Stop(decided.code)
    if isinstance(decided, _Converged):
        return Continue(converged=True)
    batch = _phase_round_batch(prompted, loop, reviewed)
    if isinstance(batch, _Stop):
        return Stop(batch.code)
    fixed = _phase_round_fix(prompted, loop, batch)
    if isinstance(fixed, _Stop):
        return Stop(fixed.code)
    reconciled = _phase_round_reconcile(prompted, loop, batch)
    if isinstance(reconciled, _Stop):
        return Stop(reconciled.code)
    # L4.2 (review follow-up #31): recorded only now that the whole fix batch and its
    # reconcile ran — a round line printed earlier would outlive a mid-batch stop above.
    _record_round(
        loop.rounds, loop.review_index, reviewed.findings_count, batch.fix_stage_count
    )
    return Continue()


def _phase_round_review(prompted: _Prompted, loop: _Loop) -> _Reviewed | _Stop:
    """Run (or re-read) this round's review and parse its verdict, findings and partition.

    A resume reconstructs the loop by walking the *recorded* rounds, never by re-running
    them: a round whose record says ``succeeded`` is skipped and its text re-read, exactly
    as if it had just run — that is what keeps the verdict, the findings and the round's
    fix batch real rather than inferred from stage names (H1.2 req 4). ``--from``/
    ``next_stage`` force a re-run at or after their position; a failed or missing record,
    or one whose saved output is gone, re-runs by default. Round 1 is deliberately
    unprimed; every round still receives its evidence pointer (L2.4) and rounds 2+ a
    delta brief (L2.3).
    """
    opened = prompted.opened
    loop.review_index += 1
    name = f"task-review-{loop.review_index}"
    specs, briefs = _prompt_plan(
        config=opened.preflight.resolved_config,
        toolkit_root=opened.request.aidt.root,
        target_root=opened.located.target.root,
        phase=opened.request.phase,
        epic=opened.request.epic,
        task=opened.request.task,
        rel=prompted.rel,
        max_revisions=opened.continuation.loop_max_revisions,
        rounds=loop.fix_batches,
    )
    spec = specs[name]
    note_from(opened.selection, name, request=opened.request, logger=opened.logger)
    record = opened.state.stage(name)
    review_ran = True
    if not should_run(opened.selection, opened.state, name):
        recorded_text = _read_out(record) or ""
        if recorded_text.strip():
            print(f"stage:  {name} [skipped]")
            loop.review_text = recorded_text
            review_ran = False
        else:
            # A recorded review whose output is gone cannot drive the loop; re-run it
            # instead of fabricating a verdict from a name.
            print(
                f"warning: the recorded review `{name}` has no saved output; re-running it.",
                file=sys.stderr,
            )
    if review_ran:
        delta = ""
        if briefs.get(name) == stage_registry.BRIEF_DELTA:
            delta = stage_registry.render_delta_brief(
                previous_review=loop.previous_review_text or "",
                diff=_brief_diff(
                    index=loop.review_index, baseline=loop.baseline_prompt,
                    current=_capture_prompt(prompted.prompt_path), rel=prompted.rel,
                    verb="baseline", brief_name="delta brief",
                ),
            )
        pointer = _stage_evidence_pointer(
            stage=name, directory=opened.directory, repo=opened.located.target,
            entry=opened.preflight.entry, entries=opened.preflight.entries,
            rel=prompted.rel, roadmap_dir=opened.preflight.roadmap_dir,
            specs_dir=opened.preflight.specs_dir,
        )
        rec = run_stage(
            _with_pointer(spec, pointer, delta),
            repo_root=opened.located.target.root, toolkit_root=opened.request.aidt.root,
            runs_root=opened.preflight.runs_root, state=opened.state,
            logger=opened.logger, agents=opened.located.agents,
            config=opened.preflight.resolved_config,
        )
        print_stage(rec, repo_root=opened.located.target.root)
        if rec.status != SUCCEEDED:
            print(f"stage {name} failed: {rec.error}", file=sys.stderr)
            _mark_failed(opened.state, opened.directory, name)
            return _Stop(1)
        loop.review_text = _read_out(rec) or ""
        if not loop.review_text.strip():
            message = empty_final_message_error(rec)
            opened.logger.error(message)
            print(f"{message}; stopping.", file=sys.stderr)
            _mark_failed(opened.state, opened.directory, name)
            return _Stop(1)
    loop.verdict = parse_verdict(loop.review_text)
    findings, problems = parse_review_findings(loop.review_text)
    blocking, could_fix = partition_findings(findings)
    if loop.verdict == APPROVE:
        print(f"verdict: {loop.verdict}")
    else:
        print(f"verdict: {loop.verdict or 'ambiguous'} — {findings_summary(findings)}")
    return _Reviewed(
        name=name, verdict=loop.verdict, findings=findings, problems=problems,
        findings_count=len(findings), blocking=blocking, could_fix=could_fix,
        review_ran=review_ran,
        # H1.3 req 2/3: a fix-cycle continuation's recorded round was already decided by
        # the blocked run, so it contributes only its re-parsed fix batch.
        replay_only=opened.continuation.fix_cycle and not review_ran,
    )


def _phase_round_guard(
    prompted: _Prompted, loop: _Loop, reviewed: _Reviewed
) -> _Stop | None:
    """Refuse a resume whose recorded review would now end a run that went further (exit 4).

    H1.2 req 4: a *skipped* review is the record of what this run decided. If its re-parsed
    verdict is now an exit (approve, ``Blocked``, or the terminal budget) while the run
    recorded later stages, the loop cannot be rebuilt from its records — the toolkit's
    parsers changed between invocations. Fail closed, nothing written by this invocation,
    rather than "finishing" a run that still holds a failed stage. A continuation replays
    deliberately, so the guard does not apply to it.
    """
    if reviewed.review_ran or reviewed.replay_only:
        return None
    ends_run = reviewed.verdict in (APPROVE, VERDICT_BLOCKED) or (
        loop.revisions >= prompted.opened.continuation.loop_max_revisions - 1
    )
    if not ends_run:
        return None
    later = _recorded_later_stage(
        prompted.opened.state, prompt_stage_position(reviewed.name) or (0, 0, 0)
    )
    if later is None:
        return None
    print(
        f"cannot resume: the recorded review `{reviewed.name}` now reads "
        f"`{reviewed.verdict or 'ambiguous'}` and would end the run, but the run "
        f"recorded `{later}` after it. The loop cannot be rebuilt faithfully from its "
        "records; nothing was changed.",
        file=sys.stderr,
    )
    return _Stop(EXIT_REFUSED)


def _phase_round_classify(
    prompted: _Prompted, loop: _Loop, reviewed: _Reviewed
) -> _Stop | None:
    """Stop when a finding's ``Kind:`` is a spec-gap or unclassified (exit 3, G1.1).

    Classification is enforced here, in the prompt review only — the shared parser stays
    optional because §8.3's code-review findings carry no ``Kind:``. Deliberately *before*
    the M2/``Approve``/``Blocked``/terminal branches and the unparseable whole-review
    fallback: a spec-gap wins over any verdict token, and an unclassified finding must never
    reach the fixer even when the rest of the review parsed cleanly. A replayed recorded
    round is exempt for the same reason the verdict branches are. The prompt stays
    uncommitted, and the gate records the classification as its ``mechanism`` — a
    non-``review-loop`` value, so W1's ``--resume`` refuses this block instead of offering a
    fix cycle it cannot satisfy.
    """
    if reviewed.replay_only:
        return None
    classification = classification_stop(reviewed.findings)
    if classification is None:
        return None
    opened = prompted.opened
    mechanism, offending = classification
    headline = _report_classification_stop(mechanism=mechanism, offending=offending)
    _record_round(loop.rounds, loop.review_index, reviewed.findings_count, 0)
    opened.logger.error(headline)
    _record_review_outcome(
        opened.state,
        opened.logger,
        verdict=loop.verdict,
        revisions=loop.revisions,
        max_revisions=opened.continuation.loop_max_revisions,
        rounds=loop.rounds,
        decision="denied",
        mechanism=mechanism,
    )
    _mark_blocked(opened.state, opened.directory)
    print(headline, file=sys.stderr)
    for finding in offending:
        print(_finding_text_block(finding), file=sys.stderr)
    return _Stop(3)


def _phase_round_contradiction(
    prompted: _Prompted, loop: _Loop, reviewed: _Reviewed
) -> _Stop | None:
    """Stop when an ``Approve`` review also reports blocking findings (M2, exit 3).

    ``Approve`` while reporting must-fix/should-fix findings is a self-contradicting review
    — the mirror image of ``review``'s "requires changes but no findings could be extracted"
    refusal. The evidence is not silently dropped and the verdict is not silently
    overridden: the run stops so a human can decide which half of the report to trust.
    Without this, E4.5b approved a prompt whose first finding made its central construction
    requirement a ``TypeError`` (2026-11-04). X2.1 (docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z25) keeps the existing
    substrings and appends the count of blocking findings whose verdict line was never read.
    """
    if not (reviewed.verdict == APPROVE and reviewed.blocking and not reviewed.replay_only):
        return None
    opened = prompted.opened
    _record_round(loop.rounds, loop.review_index, reviewed.findings_count, 0)
    unparsed = unparsed_resolution_count(reviewed.blocking)
    unread = (
        f"; {unparsed} carry no recognised {RESOLUTION_LABEL}: line, so their "
        "verdicts were never read"
    )
    opened.logger.error(
        f"task review approved but reported {len(reviewed.blocking)} blocking "
        f"finding(s){unread}; failing closed."
    )
    _record_review_outcome(
        opened.state,
        opened.logger,
        verdict=loop.verdict,
        revisions=loop.revisions,
        max_revisions=opened.continuation.loop_max_revisions,
        rounds=loop.rounds,
        decision="denied",
        mechanism="review-loop",
        unparsed_resolutions=unparsed,
    )
    _mark_blocked(opened.state, opened.directory)
    print(
        f"task review approved but reported {len(reviewed.blocking)} blocking "
        f"finding(s) ({findings_summary(reviewed.blocking)}){unread}; a human must "
        "settle it.",
        file=sys.stderr,
    )
    print(loop.review_text, file=sys.stderr)
    return _Stop(3)


def _phase_round_verdict(
    prompted: _Prompted, loop: _Loop, reviewed: _Reviewed
) -> _Converged | _Stop | None:
    """Resolve the round's verdict: converge on ``Approve``, else ``Blocked`` or the budget.

    In that order: ``Approve`` converges (L4.2 records its round with no fix stage), a
    ``Blocked`` verdict short-circuits before any fix stage — a material ambiguity only a
    human can settle, so the prompt stays uncommitted and the run fails closed (docs/specs/04-workflows.md §§8.1, 8.3, L2.1) — and a residual ``Request changes`` once the budget is spent is the
    terminal review: there is no further revision slot, so it fails closed rather than being
    applied unreviewed. A replayed recorded round is exempt: its verdicts already decided
    the blocked run.
    """
    opened = prompted.opened
    if reviewed.replay_only:
        return None
    if reviewed.verdict == APPROVE:
        _record_round(loop.rounds, loop.review_index, reviewed.findings_count, 0)
        return _Converged()
    if reviewed.verdict == VERDICT_BLOCKED:
        # Before `revisions += 1`, so a Blocked review never spawns a fixer, with or
        # without parsed findings.
        _record_round(loop.rounds, loop.review_index, reviewed.findings_count, 0)
        opened.logger.error("task review returned Blocked; failing closed.")
        _record_review_outcome(
            opened.state,
            opened.logger,
            verdict=loop.verdict,
            revisions=loop.revisions,
            max_revisions=opened.continuation.loop_max_revisions,
            rounds=loop.rounds,
            decision="denied",
            mechanism="review-loop",
        )
        _mark_blocked(opened.state, opened.directory)
        print(
            "task review returned Blocked; a human must settle it.",
            file=sys.stderr,
        )
        print(loop.review_text, file=sys.stderr)
        return _Stop(3)
    if loop.revisions >= opened.continuation.loop_max_revisions - 1:
        _record_round(loop.rounds, loop.review_index, reviewed.findings_count, 0)
        opened.logger.error(
            "task review did not approve within the revision budget; run BLOCKED"
        )
        _record_review_outcome(
            opened.state,
            opened.logger,
            verdict=loop.verdict,
            revisions=loop.revisions,
            max_revisions=opened.continuation.loop_max_revisions,
            rounds=loop.rounds,
            decision="denied",
            mechanism="review-loop",
        )
        _mark_blocked(opened.state, opened.directory)
        print(
            "task review did not approve within the revision budget; failing closed.",
            file=sys.stderr,
        )
        print(loop.review_text, file=sys.stderr)
        return _Stop(3)
    return None


def _phase_round_batch(
    prompted: _Prompted, loop: _Loop, reviewed: _Reviewed
) -> _Fix | _Stop:
    """Append this round's fix batch and expand its fix and reconcile stages (E4.3, L3.4).

    The baseline is captured *here*: after the verdict and its ``Blocked``/terminal exits,
    before the fix stages run, so the next round's diff is exactly this fix batch's net
    effect and not a cumulative diff across rounds (there is no per-round commit to diff
    against). On a resume the prompt already carries this round's recorded fixes, so
    capturing it now would fabricate a baseline — the brief degrades instead. A *skipped*
    round's rebuilt batch must also account for every fix stage the run recorded for it: a
    recorded name it cannot reproduce means the loop cannot be rebuilt faithfully, and
    nothing has been written in this invocation, so the refusal leaves the run untouched.
    """
    opened = prompted.opened
    loop.baseline_prompt = (
        _capture_prompt(prompted.prompt_path) if reviewed.review_ran else None
    )
    loop.previous_review_text = loop.review_text
    loop.revisions += 1
    unparseable = not reviewed.findings or bool(reviewed.problems)
    loop.fix_batches.append(
        stage_registry.FixBatch(
            review_text=loop.review_text,
            # ``FixBatch`` is a frozen value object whose fields are declared as tuples
            # (``stage_registry``): coerce the review's lists here or the stored batch is
            # unhashable and compares unequal to the same tuple-held batch (PR #198, F1).
            blocking=tuple(reviewed.blocking),
            could_fix=tuple(reviewed.could_fix),
            unparseable=unparseable,
        )
    )
    specs, briefs = _prompt_plan(
        config=opened.preflight.resolved_config,
        toolkit_root=opened.request.aidt.root,
        target_root=opened.located.target.root,
        phase=opened.request.phase,
        epic=opened.request.epic,
        task=opened.request.task,
        rel=prompted.rel,
        max_revisions=opened.continuation.loop_max_revisions,
        rounds=loop.fix_batches,
    )
    # This batch's stages: everything the expansion put after this round's review and
    # before the next one — its fix stages plus its single reconcile stage (L3.4).
    ordered = list(specs)
    next_review = f"task-review-{loop.review_index + 1}"
    batch_specs = [
        specs[stage_name]
        for stage_name in ordered[ordered.index(reviewed.name) + 1 : ordered.index(next_review)]
    ]
    fix_specs = tuple(
        spec for spec in batch_specs if spec.id != stage_registry.PROMPT_RECONCILE
    )
    (reconcile_spec,) = [
        spec for spec in batch_specs if spec.id == stage_registry.PROMPT_RECONCILE
    ]
    if not reviewed.review_ran:
        rebuilt_names = [spec.name for spec in fix_specs]
        problem = _reconcile_recorded_fixes(
            _recorded_fix_names(opened.state, loop.review_index), rebuilt_names
        )
        if problem is not None:
            print(
                f"cannot resume: {problem} for review round {loop.review_index} "
                f"({reviewed.name}); the run's fix batch cannot be rebuilt from its recorded "
                "review. Nothing was changed.",
                file=sys.stderr,
            )
            return _Stop(EXIT_REFUSED)
    # L4.2: a fixing round's fix count comes from the expansion, so it cannot drift from
    # the stages that actually run: the fallback is one stage, a parsed review one per
    # blocking finding plus one combined could-fix stage.
    return _Fix(
        fix_specs=fix_specs,
        reconcile_spec=reconcile_spec,
        fix_stage_count=len(fix_specs),
        briefs=briefs,
        unparseable=unparseable,
        problems=reviewed.problems,
        blocking=reviewed.blocking,
        could_fix=reviewed.could_fix,
    )


def _phase_round_fix(prompted: _Prompted, loop: _Loop, batch: _Fix) -> _Stop | None:
    """Run this batch's fix stages, one per blocking finding plus one combined (E4.3).

    An unparseable review falls back to the single whole-review stage the registry planned;
    otherwise blocking findings are fixed one at a time so progress is visible per change,
    and the non-blocking could-fix findings share a single stage, so they cost one
    invocation instead of one each. The registry renders each stage's finding block into
    ``extra`` from the same partition; this phase only reports the banner.
    """
    if batch.unparseable:
        if batch.problems:
            print(
                f"         {len(batch.problems)} finding block(s) did not parse cleanly "
                f"({batch.problems[0]}); reworking with the whole review instead"
            )
        for spec in batch.fix_specs:
            if not execute_fix(prompted, spec):
                return _Stop(1)
        return None
    steps: list[tuple[str, list[ParsedFinding]]] = [
        ("finding", [finding]) for finding in batch.blocking
    ]
    if batch.could_fix:
        steps.append(("combined", batch.could_fix))
    total = len(steps)
    for index, (spec, (kind, group)) in enumerate(
        zip(batch.fix_specs, steps, strict=True), start=1
    ):
        prefix = f"fix {loop.revisions}.{index}/{total}:"
        if kind == "finding":
            banner = f"{prefix} {finding_title(group[0])} [{group[0].priority}]"
        else:
            noun = "finding" if len(group) == 1 else "findings"
            banner = f"{prefix} {len(group)} could-fix {noun} combined"
        if not execute_fix(prompted, spec, banner):
            return _Stop(1)
    return None


def _phase_round_reconcile(
    prompted: _Prompted, loop: _Loop, batch: _Fix
) -> _Stop | None:
    """Run this batch's single reconcile stage, briefed with the batch's net diff (L3.4).

    One reconcile stage per fix batch, after the batch and before the next review: the
    fixers work one finding at a time and prefer the smallest edit, so the batch can end
    internally inconsistent. After L4.1 there is no final fix batch to reconcile — a review
    is always the last stage for a non-approving prompt. Its name matches neither
    ``task-review-N`` nor ``task-review-fixes-*``, so the L3.3 snapshot writer, the
    ``_fix_round`` regex and the harness's ``fix_status`` branch all leave it alone. A
    resume skips a reconcile that already succeeded, and renders the brief only when the
    stage actually runs.
    """
    opened = prompted.opened
    reconcile = batch.reconcile_spec
    note_from(opened.selection, reconcile.name, request=opened.request, logger=opened.logger)
    if not should_run(opened.selection, opened.state, reconcile.name):
        print(f"stage:  {reconcile.name} [skipped]")
        return None
    reconcile_render = ""
    if batch.briefs.get(reconcile.name) == stage_registry.BRIEF_RECONCILE:
        reconcile_render = stage_registry.render_reconcile(
            review=loop.review_text,
            diff=_brief_diff(
                index=loop.review_index,
                baseline=loop.baseline_prompt,
                # Captured here, before run_stage: this is the fix batch's net effect, not
                # a diff polluted by the reconcile edit itself.
                current=_capture_prompt(prompted.prompt_path),
                rel=prompted.rel,
                verb="reconcile",
                brief_name="reconcile brief",
            ),
        )
    pointer = _stage_evidence_pointer(
        stage=reconcile.name,
        directory=opened.directory,
        repo=opened.located.target,
        entry=opened.preflight.entry,
        entries=opened.preflight.entries,
        rel=prompted.rel,
        roadmap_dir=opened.preflight.roadmap_dir,
        specs_dir=opened.preflight.specs_dir,
    )
    rec_reconcile = run_stage(
        _with_pointer(reconcile, pointer, reconcile_render),
        repo_root=opened.located.target.root,
        toolkit_root=opened.request.aidt.root,
        runs_root=opened.preflight.runs_root,
        state=opened.state,
        logger=opened.logger,
        agents=opened.located.agents,
        config=opened.preflight.resolved_config,
    )
    print_stage(rec_reconcile, repo_root=opened.located.target.root)
    if rec_reconcile.status != SUCCEEDED:
        print(
            f"stage {reconcile.name} failed: {rec_reconcile.error}",
            file=sys.stderr,
        )
        _mark_failed(opened.state, opened.directory, reconcile.name)
        return _Stop(1)
    return None


def _phase_post_loop(prompted: _Prompted, loop: _Loop) -> int:
    """The once-per-run tail, after convergence only: gate, record, commit, succeed.

    docs/specs/05-run-state.md §9.4: a gate already recorded ``approved`` is not re-asked, and the human gate is
    optional and off by default — the prompt was verified by the reviewer above, so the
    auto-decision is recorded anyway. The recorded outcome reports the budget this loop
    actually ran under, so a fix-cycle continuation's gate is distinguishable from the
    blocked run's by its ``detail`` (H1.3 req 6). A denied gate blocks the run (exit 3) and
    commits nothing; otherwise the reviewed prompt is committed once, the resume key is
    cleared and the run succeeds (H1.2 req 3).
    """
    opened = prompted.opened
    request = opened.request
    state = opened.state
    logger = opened.logger
    verdict_line = f"Review verdict: {loop.verdict or 'ambiguous'}"
    summary = "\n".join(
        [
            f"Task: {request.phase} {request.epic} {request.task} — {opened.preflight.entry.title}",
            f"Prompt: {prompted.prompt_path.relative_to(opened.located.target.root)}",
            verdict_line,
        ]
    )
    already_approved = any(
        gate.name == GATE and gate.decision == "approved" for gate in state.gates
    )
    if already_approved:
        print(f"gate:   {GATE} [already approved]")
        outcome = GateOutcome(GATE, True, "already approved")
    elif request.require_approval:
        outcome = decide(
            GATE,
            summary,
            approve_all=request.approve_all,
            skip=set(request.skip_gates),
            deny=set(request.deny_gates),
            gate_default=request.gate_default,
        )
    else:
        # The prompt is verified by the reviewer; the human gate is off by default. Record
        # the auto-decision so state still shows what happened.
        outcome = GateOutcome(GATE, True, "optional (default)")
    _record_review_outcome(
        state,
        logger,
        verdict=loop.verdict,
        revisions=loop.revisions,
        max_revisions=opened.continuation.loop_max_revisions,
        rounds=loop.rounds,
        decision=outcome.decision,
        mechanism=outcome.mechanism,
    )
    if not outcome.approved:
        _mark_blocked(state, opened.directory)
        print(f"gate {GATE} denied ({outcome.mechanism}); stopping.", file=sys.stderr)
        return 3

    # The author no longer commits: this is the single commit point for the authored
    # (initial or reviewed) prompt, in the task worktree on the branch it already has
    # checked out. Only the owned prompt path is committed.
    # The report is this run's evidence wherever it came from: a fresh run's `READY` preflight
    # just moved it here, and a resumed run finds the report the failed attempt already wrote
    # in its own worktree. Computing the path (rather than carrying the `READY` marker only)
    # is what keeps a resumed run from ending with the evidence uncommitted; the helper skips
    # a path that is not there.
    report_rel = opened.preflight.ready_report_rel or preflight_report_rel(
        opened.preflight.resolved_config, opened.preflight.entry
    )
    if _commit_reviewed_prompt(
        opened.located.target.root,
        prompted.rel,
        request.phase,
        request.task,
        report_rel=report_rel,
    ):
        logger.info(f"reviewed prompt committed or unchanged: {prompted.rel}")
    else:
        logger.error(f"failed to commit reviewed prompt {prompted.rel}")
        print(
            f"warning: could not commit the reviewed prompt ({prompted.rel}); "
            "the branch is dirty",
            file=sys.stderr,
        )
    state.status = SUCCEEDED
    state.resume = {"next_stage": None}
    save(opened.directory, state)
    print("prompt workflow complete")
    print(f"branch: {opened.preflight.branch_name}")
    print(f"prompt: {prompted.rel}")
    return 0


# --------------------------------------------------------------------------- #
# The hoisted in-function helpers (06-M1.9 req 4)
# --------------------------------------------------------------------------- #


def note_from(
    selection: _Selection, name: str, *, request: _Request, logger: RunLogger | NullLogger
) -> None:
    """Apply the ``--from`` override when the run reaches the named stage (H1.2 req 5).

    ``--from`` is applied on *encounter* rather than from an up-front name list, so a
    grammar-valid name absent from this run's plan (a fix index that round never had)
    degrades as ``implement.py`` does: no position override, no crash. Hoisted from a
    ``nonlocal`` closure, so the position it forces is threaded explicitly through
    :class:`_Selection`.
    """
    if not request.dry_run and request.from_stage is not None and name == request.from_stage:
        selection.forced_position = prompt_stage_position(name)
        logger.info(f"--from {name}: re-running from {name}")


def should_run(selection: _Selection, state: RunState, name: str) -> bool:
    """Whether this invocation runs ``name``: a resume reuses what already succeeded.

    A stage at or after a forcing position runs even when its record says ``succeeded``:
    "completed stages are never re-run implicitly" (docs/specs/05-run-state.md §9.4) — both flags are the
    explicit override. Everything else keeps its own skip decision, which is exactly
    ``record is not succeeded``, so a stage that never ran or failed re-runs.
    """
    position = prompt_stage_position(name)
    if position is not None:
        for bound in (selection.resume_position, selection.forced_position):
            if bound is not None and position >= bound:
                return True
    record = state.stage(name)
    return not (record is not None and record.status == SUCCEEDED)


def execute_fix(prompted: _Prompted, spec: StageSpec, banner: str = "") -> bool:
    """Run one fix stage unless it already succeeded; return its success (H1.2 req 4).

    The order is load-bearing: the ``--from``/resume decision first (a skipped stage
    renders no banner and takes no snapshot), then the banner, then the L3.3 input snapshot,
    then the L2.4 evidence pointer. A stage that does not succeed records ``FAILED`` through
    :func:`_mark_failed`, so the caller only decides to return 1.
    """
    opened = prompted.opened
    note_from(opened.selection, spec.name, request=opened.request, logger=opened.logger)
    if not should_run(opened.selection, opened.state, spec.name):
        print(f"stage:  {spec.name} [skipped]")
        return True
    if banner:
        print(banner)
    _snapshot_fix_stage(
        stage=spec.name, directory=opened.directory, prompt_path=prompted.prompt_path
    )
    pointer = _stage_evidence_pointer(
        stage=spec.name,
        directory=opened.directory,
        repo=opened.located.target,
        entry=opened.preflight.entry,
        entries=opened.preflight.entries,
        rel=prompted.rel,
        roadmap_dir=opened.preflight.roadmap_dir,
        specs_dir=opened.preflight.specs_dir,
    )
    rec_fix = run_stage(
        _with_pointer(spec, pointer),
        repo_root=opened.located.target.root,
        toolkit_root=opened.request.aidt.root,
        runs_root=opened.preflight.runs_root,
        state=opened.state,
        logger=opened.logger,
        agents=opened.located.agents,
        config=opened.preflight.resolved_config,
    )
    print_stage(rec_fix, repo_root=opened.located.target.root)
    if rec_fix.status != SUCCEEDED:
        print(f"stage {spec.name} failed: {rec_fix.error}", file=sys.stderr)
        _mark_failed(opened.state, opened.directory, spec.name)
        return False
    return True
