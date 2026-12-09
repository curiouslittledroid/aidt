# Build Results — 04-X6.1: A resume hint must name a working path, and `--from` must be able to skip a failed stage

**Branch:** `04-X6.1`
**Date:** 2026-12-09
**Spec:** `docs/specs/05-run-state.md` §9.4 (`Resumability`); `docs/specs/04-workflows.md` §8.2 (`aidw implement <task-prompt-path> [--pr <n>]`); `docs/specs/08-decisions.md` §17 Z103 (the settled decision this task executes)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Make `aidw implement <task-prompt> --resume --from test` the working route both stop
messages already print, by giving `_should_run` a resume-only skip-before rule so a `failed` I1 is
not re-run and re-failed by the Z59 postcondition when the work is already in the tree.

| Decision | Why it matters |
|----------|---------------|
| `_should_run` gains a keyword-only `resume: bool`; when `resume` is true and `from_index is not None`, every position `index < from_index` returns `False` whatever its recorded status (Z103 decision 1, §9.4) | It is the chain layer's own skip-before rule (`run_chain`, §8.6/Z64) applied to the stage layer, so the hinted `--resume --from test` reaches `I2` instead of re-running a failed `I1` that reports success without changing anything |
| The skip is gated on `resume`, not on `from_index` alone (Z103 decision 2) | A **fresh** `--from test` keeps the fail-closed reading — an earlier non-`SUCCEEDED` stage still runs — so naming a later stage never silently drops the implementation stage with no recorded failure |
| All four `_should_run` call sites thread `planned.request.resume`: `_execute_stage` (serial), `_run_parallel_group` (`--parallel`), `_phase_pr` (I6 at `planned.pr_index`) and `_phase_post_pr` (stages after I6 at `planned.pr_index + offset`) | §9.4 and Z103 state the rule universally ("every earlier stage") and §8.2 names `--resume --from pr` as a real route, so a `--parallel` resume and a resume naming `pr` or a later stage must skip the same earlier stages rather than re-run a failed one |
| The skip writes nothing: no `record_stage`/`save`, no new `state` key, no `skipped` `StageRecord` (Z103 decision 3) | The skipped stage keeps its historical record and `state.resume` is untouched, so the change stays a decision-only edit and re-baselines no state-reading test |
| `TEST_VERDICT_RESUME_HINT` and `_changed_since`'s postcondition message stay byte-identical (Z103 decision 1) | The rule was what made them false, not the wording; a reword would break the hint-pin test and write new documentation instead of correcting the rule |

**Where it fits in the roadmap:** Phase 04 (Enhancements), the last task of the `X6` epic — there is
no `X6.2` to hand off to. It executes Z103, which this task's preflight
(`docs/implementation-results/04-X6.1/preflight-report.md`) settled and committed together with the
§9.4 and §8.2 text (`e07bdd8`) and the §17 row. It consumes the `implement` workflow's stage layer
(`docs/specs/workflow-stages.md`, `I1`–`I6` and the stages declared after `pr`) and the chain layer's
precedent (`aidw/workflows/chain.py`), and nothing else depends on it.

**Scope:** One decision point in `aidw/workflows/implement.py` — `_should_run`'s signature and body
plus the four dispatch sites that pass `resume` — pinned by three test files and by the §17 Z103 row
(appended "Implemented", not re-decided). It deliberately stops short of `aidw prompt`'s
`--resume --from`, `aidw/cli.py`'s `--from` help text, the chain layer (`run_chain`), `_from_index`,
any new `state` key or `skipped` record, and any edit to the two hint messages or to the
already-committed §9.4/§8.2/Z103 contract text. No stage id, `when=` token, config key or path,
JSON-schema node, prompt file, bundled script, agent id, checker, CI gate or exit code moves;
`uv.lock` is untouched.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/implementation-results/04-X6.1/04-X6.1-prompt.md` | Created | The task prompt for this task, written by `prompt-to-fix` from the preflight report (committed as `d7fdd7f`) |
| `docs/implementation-results/04-X6.1/build-results.md` | Created | This document — the recorded gate outcomes for this tree |
| `aidw/workflows/implement.py` | Modified | `_should_run` takes keyword-only `resume: bool` and implements the resume-only skip-before; `_execute_stage`, `_run_parallel_group`, `_phase_pr` and `_phase_post_pr` thread `planned.request.resume` |
| `tests/test_implement_workflow_phases.py` | Modified | Re-baselines `test_should_run_honours_from_and_completed_stages` onto `resume=`, adds the resume × `--from` × status matrix with purity checks (`test_should_run_skip_before_from_is_resume_only`), a seeded property sweep (`seed` 7_103, `numRuns` 96) and the structural four-call-site pin (`test_every_should_run_call_site_threads_the_resume_flag`) |
| `tests/test_implement_workflow_resume.py` | Modified | Adds `test_resume_from_test_skips_a_failed_i1` (I1 prints `[skipped]`, keeps its one `failed` record, I2 runs) and `test_a_fresh_from_test_still_runs_a_failed_i1` |
| `tests/test_implement_workflow_test_verdict.py` | Modified | Adds `test_the_resume_hint_names_a_path_should_run_takes` — the literal backticked `` `aidw implement <task-prompt> --resume --from test` `` plus the `resume=True` skip and `resume=False` re-run it names |
| `docs/specs/08-decisions.md` | Modified | §17 Z103 gains the "Implemented" paragraph recording what shipped (the resume-only rule, the four threaded sites, the unchanged hint text, the `when=` interaction) and the two prompt-fixed readings (the whole-literal hint pin; the structural pin of the `pr`/post-PR sites) |

---

## Verification Results

Every row is an observation of the current working tree of `04-X6.1`, tree id **`03fbe5f15575`**,
recorded through this run (`aidw gate run <key> -- <command>`) with the scope
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks`. Nothing here
is copied from another document or from an earlier run against different content.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 0.46ms` — `passed: gate 'sync' passed for tree 03fbe5f15575 at 2026-12-09T10:13:39Z by stage 'record-implementation-results'` (ran here); `uv.lock` untouched |
| Lint | *(no lint command)* | ➖ not applicable — this repo configures no linter, formatter or type-checker (`AGENTS.md` "Gates — run exactly these, and only these"; `docs/specs/07-quality.md` §15: pytest is the only verification) |
| Build | `uv build --out-dir <tmp>` | ✅ Built `aidt-2.1.3.tar.gz` and `aidt-2.1.3-py3-none-any.whl` in a `mktemp -d` directory — `passed: gate 'build' passed for tree 03fbe5f15575 at 2026-12-09T10:13:40Z by stage 'record-implementation-results'` (ran here) |
| Test | `uv run --frozen pytest` | ✅ **`3609 passed in 61.95s (0:01:01)`** — `passed: gate 'suite' passed for tree 03fbe5f15575 at 2026-12-09T10:14:45Z by stage 'record-implementation-results'` (ran here, exactly once) |
| Doctor | `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)` — warnings only: `git: branch 04-X6.1, dirty working tree` and `mcp config: missing /Users/phil/software-projects/aidt-workspace/04-X6.1/.mcp.json` — `passed: gate 'doctor' passed for tree 03fbe5f15575 at 2026-12-09T10:14:51Z by stage 'record-implementation-results'` (ran here) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)` — `passed: gate 'agents' passed for tree 03fbe5f15575 at 2026-12-09T10:14:51Z by stage 'record-implementation-results'` (ran here) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)` — `passed: gate 'prompts' passed for tree 03fbe5f15575 at 2026-12-09T10:14:52Z by stage 'record-implementation-results'` (ran here) |
| Whitespace | `git diff --check` | ✅ exit `0`, no output (ran here) |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3609 | ✅ Pass (`3609 passed in 61.95s (0:01:01)`) — `gate 'suite'`, tree `03fbe5f15575`, stage `record-implementation-results`, 2026-12-09T10:14:45Z |

No subset row is reported here: the task prompt's three named test files
(`tests/test_implement_workflow_phases.py`, `tests/test_implement_workflow_resume.py`,
`tests/test_implement_workflow_test_verdict.py`) and the fail-closed Z59 postcondition test
(`test_the_implementation_postcondition_fails_a_worktree_that_did_not_change`) all ran inside that
single full-suite invocation, and no subset was re-run to manufacture a count for its own row.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `_should_run` decision matrix (resume × `--from` × recorded status) and purity — `tests/test_implement_workflow_phases.py` | ✅ covered by the full suite above (`3609 passed`, tree `03fbe5f15575`, 2026-12-09T10:14:45Z); no separate invocation run |
| End-to-end resume route — `tests/test_implement_workflow_resume.py::test_resume_from_test_skips_a_failed_i1`, `::test_a_fresh_from_test_still_runs_a_failed_i1` | ✅ covered by the full suite above; no separate invocation run |
| Hint pin — `tests/test_implement_workflow_test_verdict.py::test_the_resume_hint_names_a_path_should_run_takes` | ✅ covered by the full suite above; `TEST_VERDICT_RESUME_HINT` is unmodified in `git diff`, so its text is byte-identical |
| Z59 postcondition stays fail-closed — `tests/test_implement_workflow_phases.py::test_the_implementation_postcondition_fails_a_worktree_that_did_not_change` | ✅ covered by the full suite above, with that test unmodified |
| `uv run aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)` (gate `agents`, tree `03fbe5f15575`, 2026-12-09T10:14:51Z) |
| `uv run aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)` (gate `prompts`, tree `03fbe5f15575`, 2026-12-09T10:14:52Z) |

---

## Deviations observed during recording

- **The earlier `/test` stage's counts are not cited** — that stage recorded `gate 'smoke'`
  (`38 passed in 6.64s` for the three named task files, then `160 passed in 43.33s` for the
  `test_implement_workflow_*` family) against tree `3d6b4ce7fbd6`, which the `/update-traceability`
  stage then changed outside this gate's `--ignore` scope (the §17 Z103 row in
  `docs/specs/08-decisions.md`). Those numbers are therefore **not** outcomes of tree
  `03fbe5f15575`; every one of those tests ran inside this tree's full suite instead, and no subset
  was bought a second time.
- **The implementation is uncommitted** — at recording time `git log main..HEAD` carries only the
  task prompt (`d7fdd7f`); the code, test and §17 changes are working-tree modifications, so the
  change set recorded here is the working tree relative to `main`, and tree `03fbe5f15575` is that
  content.
- **`_from_index` is named in the roadmap entry's deliverable list but unchanged** — the task
  prompt states it already re-derives from the run-path plan's names and that the settled change
  does not alter it; the Z103 row agrees.
- **The `pr`/post-PR call sites are pinned structurally, not end to end** — `_phase_preflight`
  validates `--from` against `_plan_stage_names` and `stage_registry.validate_declared_stages`
  refuses a reordered core stage, so no `--from` name can currently resolve to a plan position
  after `I6`. `test_every_should_run_call_site_threads_the_resume_flag` walks all four calls
  instead; this is recorded as Z103's prompt-fixed choice (ii).
- **The X6.1 roadmap checkbox is still `- [ ]`** — flipping it is `/update-roadmap`'s byte-exclusive
  edit and is deliberately not done by this stage.
- **No pull request exists yet** — resolved read-only with `gh pr view 04-X6.1`, which answered
  nothing; `/pr` opens it after this document and replaces the note above.

---

## Non-Goals (NOT implemented)

- ❌ Any adjacent `--from` work beyond the resume-only stage-layer skip — X6.1 is the last task in
  epic X6 and there is no X6.2 to hand off to (task prompt, explicit non-goals)
- ❌ `aidw prompt --resume --from <stage>` — a different namespace with the prompt loop's own
  stage-name grammar (§9.4), not changed here
- ❌ `aidw/cli.py`'s `--from` help text ("Re-run from this stage onward.") — it stays accurate and is
  not edited
- ❌ The chain layer — `aidw/workflows/chain.py:run_chain`'s `if index < start_index: continue`
  already implements skip-before (Z64); this task only aligns the stage layer
- ❌ Any re-edit of §9.4, §8.2 or §17 Z103's settled contract text — already written by the
  preflight (`e07bdd8`) and cited, not re-edited
- ❌ Any new `state` key or `skipped` `StageRecord` for the override (Z103 decision 3)
- ❌ Any reword of `TEST_VERDICT_RESUME_HINT` or `_changed_since`'s postcondition message
  (Z103 decision 1)
- ❌ No PR opened, no commit, no push by this stage — `/pr` owns delivery
