# Implementation Summary — C8.2: An unanswered owner decision becomes a blocked task

**Branch:** `07-C8.2`
**Source of record:** `docs/implementation-results/07-C8.2/build-results.md`

## 1. The problem it was solving

An owner decision left open in a roadmap entry had no gate in front of it on the planning
side. `aidw implement` already refused to start when a prompt carried an
`## Open decisions (blocking)` section (the shipped half of decision Z59), but the stage that
*authors* the prompt — the planning side — could still produce a prompt with a seam in it, and
an unattended run then discovered the problem at execution time, or worse, guessed.

The concrete failure this task was measured against is the C5.2 preflight's: it settled two
seams of its entry's `Done when` block and silently missed two. A preflight report that is
*short* is the dangerous case, because nothing about it looks wrong. The task therefore had
two jobs that only work together: give the planning workflow a stage that settles every open
seam, and make "every seam settled" a mechanical check rather than a hopeful read of prose.

## 2. The core idea

The central idea is an added `P0 preflight` stage that must produce a **machine-checkable
report**, not free-form advice. One decision cascades through the whole change: the `Done when`
block is fragmented byte-for-byte and every fragment must carry exactly one disposition —
`decision <n>`, `cited <label>` or `entry` — so a dropped seam becomes a structural defect
that names its divergence offset rather than a report that merely reads thin. The completeness
check (`_preflight_report_gaps`) validates coverage and references but deliberately never
judges whether a `cited`/`entry` disposition is *true*; that judgement stays the operator's
read of the named report. It was chosen over trusting the authored prose because the C5.2
failure mode was a *missed* seam, not a malformed one.

Two supporting choices follow from the same instinct about failure cost. The stage reads its
verdict through a local bare `Verdict:` declaration rule rather than
`aidw.verdict.parse_verdict`, whose vocabulary (`Approve`/`Request changes`/`Blocked`) cannot
express two of the three preflight verdicts. And the stage was pinned to the **end** of the
existing refusal ladder — after the free local checks and after the L1.1 fetch — so no entry a
cheap check would refuse ever burns a paid Pi invocation, and a fetch refusal leaves no report
in the control worktree.

## 3. What was built, piece by piece

**The stage itself.** `prompts/preflight.md` is a new neutral prompt with its own agent
(`agent-configs/preflight.yaml`, `agents/preflight/AGENTS.md`) carrying read, bash and write,
deny-by-default and a fresh session like the author. `aidw/inventory.py` gains
`preflight.md` in `REQUIRED_PROMPTS` so a later rename fails loudly instead of at Pi
invocation, and `aidw/stage_registry.py` gains stage id `P0` and the stage entry before `P1`.
Naming was prompt-fixed rather than left open because the entry left the identifiers
undecided: stage `P0`, runtime name and agent `preflight`, variables `{phase} {epic} {task}`.
That naming is kept deliberately out of `aidw/workflows/preflight.py`'s namespace, which is the
Z23(b) config ladder and not this stage.

**The report and its filename.** The artifact is `preflight-report.md` — never `preflight.md`.
A `<NAME>.md` token resolves by unique basename (roadmap-format.md §8.2, Z19), and eight
`docs/implementation-results/*/preflight.md` reports already exist, so the shorter name would
have refused the entry itself at exit 3. The prompt, the workflow and `prompts/task-prompt.md`
share that one literal.

**The workflow wiring.** `aidw/workflows/prompt.py` gains the ladder seat, the invocation and
report-adoption helpers, and the refusals. `NEEDS A DECISION FIRST` refuses at exit 2 with the
report path on stderr, before any branch, run record or prompt file exists — which is why the
stage runs in the control worktree with no run record yet, and why the report is written there
rather than through the run-record machinery. `BLOCKED` refuses at exit 3, mirroring the
author's `blocked:` channel. On `READY` the report is moved into the task worktree once it
exists and before the author stage, so the author reads it where it runs and the control tree
ends clean; the single commit point (`_commit_reviewed_prompt`) covers the report and the
prompt together, both being owned paths (design §13). The move is fail-closed: a report that
cannot be moved refuses through `_refuse_preflight_not_adopted` at exit 3 rather than warning
and continuing, so a prompt is never committed without the report its decisions came from.
After a non-`READY` refusal the report stays uncommitted in the control worktree as the
operator's decision input, and the operator removes a stale one before re-running since it is
regenerable. A `--dry-run` writes no report and so moves nothing (Z14).

**The completeness checker.** `_preflight_report_gaps` (with a `_refuse_preflight_gaps`
refusal in the shape of the Z19 precedent) is pure and Pi-free and validates every report the
workflow reads: the verdict declaration, the decision fields (options, recommended default,
`path:Symbol` pin, each option's cost), fragment verbatim-ness and coverage, and every
disposition reference. A report failing any of these refuses at exit 3 — needs a human, never
2, which the needs-decision signal owns — before the verdict refusal and so before any branch
or prompt file. A `READY` verdict whose coverage is incomplete is exactly one of these defects,
never a silent pass.

**The author side.** `prompts/task-prompt.md` now cites the preflight report's settled
decisions into `Requirements`, carries no `Open decisions (blocking)` entry, and no longer
routes an open decision into the old "ask, never guess" clause — after this change an open seam
is a planning-time refusal, not a prompt clause an unattended run stops on. It also gains the
sizing rule: an entry bundling a temporary-surface retirement, or more than two
doc/schema/test re-baselines beside its behaviour change, is never authored as one prompt and
never rides a `READY` note; the author reports it through the pre-existing `blocked: <reason>`
channel (exit 3) naming the required split.

**Documentation and harness.** `docs/workflow-stages.md` (with its drift test),
`docs/migration/prompt-classification.md` (class-(iv) post-cutover row for `preflight.md`, never
back-dated into the §4.2 buckets), `README.md`'s operator-facing description (including the
fail-closed report move), and one new `design.md` §17 row (Z61) recording every prompt-fixed
decision. The fake-stage seam in `tests/prompt_workflow_harness.py` records `P0` and supplies a
report fixture, and the prompt-workflow, plan, registry, config, neutrality and classification
tests were re-baselined for the new stage.

## 4. What it deliberately did not do

- **The `aidw implement` side of the refusal.** Already shipped as Z59; only the planning side
  was in scope, so the refusal this task adds sits in `aidw prompt`, not `aidw implement`.
- **Splitting any roadmap entry.** The sizing rule *reports* an oversized entry; it never edits
  `docs/tasks/*.md`. The split is `I7 update-roadmap`'s byte-exclusive job (Z13), so only a
  re-authored entry unblocks a re-run.
- **`docs/model-evals.md`'s `task-preflight.md` reference.** Phase-09 scope; not renamed and not
  touched, which is also why the naming pins had to avoid colliding with it.
- **C8.1's refusal tables.** Left alone: not extended, no exit code moved.
- **The roadmap tick.** The C8.2 `- [ ]` → `- [x]` flip in `docs/tasks/07 - Configurable
  chains.md` is the `I7 update-roadmap` stage's edit, outside this task's implementation; it is
  recorded in the Files Changed list only so the delivered change set is complete.
- **Delivery.** No pull request was opened, and nothing was committed or pushed by the recording
  stage — the `/pr` stage owns delivery.

## 5. Verification

The recording run was made against tree `a93fe208079a` and records a clean sweep. Install
(`uv sync --frozen`), build (`uv build`, producing both the sdist and the wheel), whitespace
(`git diff --check`, exit 0 with no output), `aidw doctor` (26 checks, 0 failed, 2 warnings for a
dirty working tree and a missing `.mcp.json`), `aidw prompts check` (`preflight.md` resolved to
`prompts/preflight.md`, 0 errors and 0 warnings) and `aidw agents validate --strict` (12 agent
configs, 0 errors, 0 warnings) all passed. There is no lint row because this repository's
declared gate names no lint command.

The full suite passed: `uv run --frozen pytest` recorded `3216 passed in 66.07s`. That result
is cited from `aidw gate` rather than from a fresh subprocess — the document records
`reused: gate 'suite' passed for tree a93fe208079a at 2026-12-05T00:21:29Z by stage 'cli'`, so
the gate was keyed to identical content (same key, command and scope) and no second run was
bought. Because of that reuse there are no per-test or per-file lines. The four task-specific
rows — `preflight.md`'s presence and resolution, the new agent under `agents validate
--strict`, the neutrality sweep over `preflight.md`, and the `_preflight_report_gaps`
missed-seam catch with the verdict refusals and report lifecycle, plus the `task-prompt.md`
render assertions — are therefore marked ✅ on the strength of the suite pass, each carrying the
document's own caveat that the reused gate did not itemise per-test outcomes. None of them is
unverified.

One deviation is recorded and it matters to how this change reads: an **earlier** recording of
this task failed the suite with `1 failed, 3215 passed`, the failure being
`tests/test_prompt_workflow_preflight_report.py::test_ready_report_adoption_failure_cannot_finish_without_the_report`,
because `_adopt_preflight_report` warned and continued instead of blocking. The build results
record that the code now refuses through `_refuse_preflight_not_adopted` at exit 3, and that
the suite recorded for tree `a93fe208079a` passes — and that **no code was changed by this
recording stage**. So the failure is history in that document, not a standing one, and the
current state is a pass on the strength of the reused `suite` gate row.
