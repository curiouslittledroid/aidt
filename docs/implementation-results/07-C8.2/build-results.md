# Build Results — C8.2: Make an unanswered owner decision a blocked task, and let the preflight settle every one

**Branch:** `07-C8.2`
**Date:** 2026-12-05
**Spec:** design.md §8.1, design.md §17 (rows Z19, Z59, Z61), docs/roadmap-format.md §8.2, docs/implementation-results/TEMPLATE.md
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Add the planning-side half of "an unanswered owner decision is a blocked task" by shipping a `P0 preflight` stage that reads a roadmap entry plus every spec section it cites, writes a mechanically-checkable `preflight-report.md`, and refuses to author (exit 2) when the entry leaves an owner decision open.

| Decision | Why it matters |
|----------|---------------|
| Stage id `P0`, runtime name and agent `preflight`, prompt `preflight.md`, variables `{phase} {epic} {task}` | The roadmap entry left the identifiers open; pinning them keeps the stage out of `aidw/workflows/preflight.py`'s namespace (the Z23(b) config ladder, which is Python, not a stage). |
| Artifact is `preflight-report.md`, never `preflight.md` | A `<NAME>.md` token resolves by unique basename (roadmap-format.md §8.2, Z19); eight `docs/implementation-results/*/preflight.md` reports already exist, so naming the artifact `preflight.md` would refuse the entry itself at exit 3. |
| Verdict read by a local `Verdict:` declaration rule, not `aidw.verdict.parse_verdict` | `parse_verdict`'s vocabulary is `Approve`/`Request changes`/`Blocked` and cannot express two of the three preflight verdicts. |
| Coverage section fragments the entry's `Done when` block byte-for-byte | Makes "nothing left open" mechanical: a dropped seam becomes a defect that names the divergence offset, instead of a silently short report (the C5.2 failure mode). |
| `_preflight_report_gaps` is pure and Pi-free, refusing exit 3 | A malformed report has no trustworthy verdict, so exit 2 (the needs-decision signal) is reserved for a *valid* `NEEDS A DECISION FIRST` report. |
| `P0` is the ladder's last rung — after the free checks and the L1.1 fetch | No entry a free check would refuse burns a paid Pi invocation, and a fetch refusal leaves no report in the control worktree. |
| Report written in the control worktree, moved into the task worktree on `READY`, then committed with the prompt; a move that cannot happen blocks the run at exit 3 | The refusal precedes any branch, so no task worktree exists yet; the single commit point covers both owned paths (§13), and a prompt is never committed without the report its decisions came from. |
| Sizing rule enforced by the author through the existing `blocked: <reason>` channel | The entry pins the rule's text to `task-prompt.md` but leaves enforcement open; the roadmap split itself stays `I7`'s byte-exclusive job (Z13). |

**Where it fits in the roadmap:** Phase 07 (Configurable chains), task C8.2 — the roadmap entry is now ticked. It depends on C8.1's refusal tables (untouched) and on Z59's `## Open decisions (blocking)` half in `aidw implement` (shipped); it extends that rule to the planning side. `docs/model-evals.md`'s `task-preflight.md` reference belongs to phase 09 and is not touched here.

**Scope:** A new neutral prompt and agent, the `P0` stage wiring in `aidw/workflows/prompt.py` (ladder seat, report lifecycle, verdict refusals, the pure completeness checker), the author-side dependency and sizing rule in `prompts/task-prompt.md`, registry/inventory/classification/docs updates, one `design.md` §17 row (Z61), and the harness plus test re-baselines. It deliberately stops short of touching the `aidw implement` refusal, splitting any roadmap entry, extending C8.1's refusal tables, and renaming `docs/model-evals.md`'s phase-09 reference.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `prompts/preflight.md` | Created | The neutral `P0` stage prompt: inputs, the verdict contract, the numbered-decision and coverage report shape, the sizing rule. |
| `agent-configs/preflight.yaml` | Created | New `preflight` agent config: `read` + `bash` + `write`, deny-by-default, fresh session, `agents_md: agents/preflight/AGENTS.md`. |
| `agents/preflight/AGENTS.md` | Created | Agent context file for the new preflight agent. |
| `tests/test_prompt_workflow_preflight_report.py` | Created | Report-contract suite: verdict reading, decision fields, coverage verbatim-ness, the missed-seam catch, the refusals, the report lifecycle (including a move that fails), and the task-prompt render assertions. |
| `docs/task-prompts/07-C8.2-prompt.md` | Created | The task prompt for this task (committed separately on the branch). |
| `aidw/workflows/prompt.py` | Modified | `P0` ladder seat, `_invoke_preflight_stage` / `_phase_preflight_stage`, `_adopt_preflight_report` (+ `_refuse_preflight_not_adopted`), `_preflight_report_gaps` + `_refuse_preflight_gaps`, the exit-2/exit-3 refusals, and `_commit_reviewed_prompt` covering two owned paths. |
| `aidw/stage_registry.py` | Modified | `STAGE_IDS` gains `P0`; `_PROMPT.stages` gains the preflight stage before `P1`. |
| `aidw/inventory.py` | Modified | `preflight.md` added to `REQUIRED_PROMPTS`. |
| `prompts/task-prompt.md` | Modified | The author cites the preflight report's settled decisions, carries no `Open decisions (blocking)` entry, and gains the sizing rule with its `blocked:` refusal. |
| `docs/workflow-stages.md` | Modified | `P0` row and the prompt workflow's stage table updated. |
| `docs/migration/prompt-classification.md` | Modified | `preflight.md` classified as a post-cutover addition (class (iv)). |
| `design.md` | Modified | §8.1 ladder text and the new §17 row Z61 recording every prompt-fixed decision. |
| `README.md` | Modified | Operator-facing description of the `P0` stage, its report, its refusals and the fail-closed report move. |
| `tests/prompt_workflow_harness.py` | Modified | Fake-stage seam records `P0` on `fake.preflight` and supplies a report fixture. |
| `tests/test_prompt_workflow_identity.py` | Modified | Stage-sequence and commit assertions re-baselined for `P0`. |
| `tests/test_prompt_workflow_phases.py` | Modified | Phase/worktree expectations re-baselined for the control-worktree preflight. |
| `tests/test_prompt_workflow_preflight.py` | Modified | Ladder-order assertions extend to the new last rung. |
| `tests/test_prompt_workflow_resume.py` | Modified | Takeover paths assert the preflight is not repeated. |
| `tests/test_prompt_workflow_revision_loop.py` | Modified | Revision-loop assertions re-baselined for the `P0` stage. |
| `tests/test_prompt_workflow_evidence.py` | Modified | Evidence-bundle assertions account for the preflight's inlined context. |
| `tests/test_prompt_neutrality.py` | Modified | Sweeps `preflight.md`; tolerates the product token only inside `preflight-report.md`. |
| `tests/test_prompt_classification.py` | Modified | `POST_CUTOVER` gains `preflight.md` (class (iv)). |
| `tests/test_plan_stages.py` | Modified | Prompt-plan pins re-baselined for `P0`. |
| `tests/test_stage_registry.py` | Modified | Registry pins re-baselined for `P0`. |
| `tests/test_config.py` | Modified | Expected-agent set gains the preflight agent. |
| `docs/tasks/07 - Configurable chains.md` | Modified | One `- [ ]` → `- [x]` flip on the C8.2 entry — the `I7 update-roadmap` stage's byte-exclusive edit, not part of this task's implementation. |

---

## Verification Results

Every row below is from this recording run against tree `a93fe208079a`.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Passed (`Checked 19 packages in 0.46ms`), gate `install`, tree `a93fe208079a`, 2026-12-05T01:14:50Z |
| Build | `uv build --out-dir <tmp>` | ✅ Passed (`aidt-1.7.0.tar.gz` and `aidt-1.7.0-py3-none-any.whl` built), gate `build`, tree `a93fe208079a`, 2026-12-05T01:14:54Z |
| Test | `uv run --frozen pytest` | ✅ Passed (`3216 passed in 66.07s`) — cited from `aidw gate`, not re-run here: `reused: gate 'suite' passed for tree a93fe208079a at 2026-12-05T00:21:29Z by stage 'cli'` |
| Doctor | `uv run --frozen aidw doctor` | ✅ Passed (`26 checks: 0 failed, 2 warning(s)`; warnings: dirty working tree, missing `.mcp.json`), gate `doctor`, tree `a93fe208079a`, 2026-12-05T01:14:59Z |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Passed (`resolved repo prompts: 0 error(s), 0 warning(s)`; `preflight.md -> prompts/preflight.md`), gate `prompts-check`, tree `a93fe208079a`, 2026-12-05T01:15:02Z |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Passed (`12 agent config(s): 0 error(s), 0 warning(s)`), gate `agents-validate`, tree `a93fe208079a`, 2026-12-05T01:15:02Z |
| Whitespace | `git diff --check` | ✅ Passed (exit 0, no output) |

No lint command exists in this repository's declared gate (`AGENTS.md` names install, pytest,
`doctor`, `agents validate --strict` and `prompts check`, and `aidw/conventions.md` adds none), so
there is no lint row to report.

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3216 | ✅ Pass (`3216 passed in 66.07s`) |

The count and duration are the reused gate's recorded observation for this tree, by stage `cli`
at `2026-12-05T00:21:29Z`; this stage asked for the gate and was told it had already passed for
identical content (same key, command and scope), so no second run was bought. No subset rows are
reported, because a per-file breakdown would require a re-run the gate deliberately avoided.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `preflight.md` present in `REQUIRED_PROMPTS` and resolved | ✅ `uv run --frozen aidw prompts check` → `preflight.md -> prompts/preflight.md (toolkit default)`, 0 errors |
| New agent loads and passes `agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)` |
| Neutrality sweep over `preflight.md` (`tests/test_prompt_neutrality.py`) | ✅ Covered by the passing full suite; the reused gate did not itemise per-test outcomes, so this row cites the suite pass rather than a per-test line |
| `_preflight_report_gaps` missed-seam catch, verdict refusals, report lifecycle (`tests/test_prompt_workflow_preflight_report.py`) | ✅ Covered by the passing full suite (same per-test caveat); the module includes `test_a_dropped_seam_is_the_defect_this_checker_exists_for`, `test_needs_a_decision_first_refuses_exit_2_before_anything_exists`, `test_blocked_refuses_exit_3`, `test_a_report_defect_refuses_exit_3_before_the_verdict`, `test_ready_proceeds_to_the_author_and_moves_the_report`, `test_a_report_that_cannot_be_moved_blocks_the_run_before_the_author` and `test_a_dry_run_plans_the_preflight_and_writes_nothing` |
| `task-prompt.md` render assertions (preflight dependency + sizing rule) | ✅ Covered by the passing full suite; asserted by `test_the_task_prompt_states_the_preflight_dependency_and_the_sizing_rule` and `test_the_task_prompt_no_longer_routes_an_open_decision_into_ask` |

---

## Deviations observed during recording

- **An earlier recording of this task failed the suite; this run passes.** The previous run
  recorded `1 failed, 3215 passed`, with
  `tests/test_prompt_workflow_preflight_report.py::test_ready_report_adoption_failure_cannot_finish_without_the_report`
  failing because `_adopt_preflight_report` warned and continued instead of blocking. The code now
  refuses through `_refuse_preflight_not_adopted` (exit 3), and the suite recorded for tree
  `a93fe208079a` passes. No code was changed by this recording stage.
- **The roadmap entry is already ticked.** `docs/tasks/07 - Configurable chains.md` carries the
  C8.2 `- [x]` flip in the working tree, made by the `I7 update-roadmap` stage. It is outside this
  task's implementation and outside this stage's write set; it is listed in Files Changed only so
  the delivered change set is complete.
- **Sibling result artifacts exist and were not written here.** `docs/implementation-results/07-C8.2/summary.md`
  and `integration-test-guide.md` belong to the `summarize-implementation-results` and
  `write-integration-test-guide` stages. This stage wrote only `build-results.md`.

---

## Non-Goals (NOT implemented)

- ❌ The `aidw implement` side of the refusal — already shipped as Z59; only the `aidw prompt`/planning side is in scope.
- ❌ Splitting any actual roadmap entry — that is `I7 update-roadmap`'s byte-exclusive job (Z13); the sizing rule reports, never edits `docs/tasks/*.md`.
- ❌ `docs/model-evals.md`'s `task-preflight.md` reference — phase-09 scope; not renamed or touched.
- ❌ C8.1's refusal tables — not extended, and no exit code moved.
- ❌ No pull request opened, nothing committed or pushed by this stage — `/pr` owns delivery.
