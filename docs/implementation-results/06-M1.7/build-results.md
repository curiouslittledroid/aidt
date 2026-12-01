# Build Results — M1.7: Decompose `implement.run` into named phases

**Branch:** `06-M1.7`
**Date:** 2026-12-01
**Spec:** design.md §8.2 (`aidw implement <task-prompt-path> [--pr <n>]` — the I1→I9→I7→◇→I6 pipeline, worktree-locate preflight (K1), `--parallel` group dispatch, `--dry-run` creates-no-run (W1.2/Z14), the carried `when=` tokens, the I2-verdict gate (Z10), the byte-exact roadmap tick, the I6 commit/PR contract), design.md §4 (architecture — module map, workflow/shared-module layering and the plan → render → run → record data flow), design.md §17 Z23 (the authorising decomposition decision)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Reduce `aidw/workflows/implement.py:run` from one long orchestrator body to a 72-line driver that sequences named module-level phases — preflight, worktree, tick target, lock, plan, execute (serial/parallel dispatch, tick withhold/settle), PR, post-PR and record — with no change to the public signature, module constants, exit codes, printed dry-run output or recorded `state.json`/`run.log` shape.

| Decision | Why it matters |
|----------|---------------|
| Phases return a small frozen result (`_Preflight`, `_Worktree`, `_Located`, `_Locked`, `_Planned`) or an early-exit marker (`_Stop(code)`), following the M1.5/M1.6 idiom | Z23(a) asks for a short driver sequencing named phases; each phase owns its refusal text, exit code and exit-owned writes, while `run` owns only sequencing and acting on `_Stop`. |
| The 15 keyword-only parameters are frozen into a single `_Request` dataclass handed to every phase | Keeps the public signature byte-identical while avoiding a 15-argument threaded signature on each phase, and makes the driver's input contract explicit. |
| The former closures (`_should_run`, `_record_skip`, `_forced_by_from`, `_withhold_paths_stage`, `_withhold_stage`, `_execute_stage`) are hoisted to module-level helpers with their captured state threaded as arguments | Requirement 4: the driver owns no nested function, and `state`/`logger`/`from_index`/`tick`/`roadmap_file` are now visible at the call site instead of captured silently. |
| `from_index` is re-derived from the run-path `plan` names (`_from_index`), never from a registry index, and `_forced_by_from` compares against that plan index | E4.5b/Z26: a repo-added stage declared before a named one must not shift `--from`/resume to the wrong stage. |
| The roadmap tick is two phases — `_phase_tick_withhold` (skip when evidence is red) and `_phase_tick_settle` (byte-exact settle only for a succeeded, non-withheld `I7`) — reached from both the serial and parallel paths | Z23's five named sections become distinct phases, and the tick's byte-exact postcondition keeps its original guard: never on a planned or skipped record. |
| `run_stage`, `load_all`, `decide`, `change_set_paths`, `_confirm_resume` remain module-global names called unqualified inside the phases | The existing `tests/test_implement_workflow_*.py` modules monkeypatch `implement_workflow.<name>`; a qualified or aliased call would silently run a real stage or read real config in the suite. |
| The lock `try/finally: locked.run_lock.release()` stays in the driver, wrapping every post-lock phase including each `_Stop` | E2.7: a refusal or a `_Stop` from any post-lock phase must still release the per-worktree lock, so a BLOCKED/FAILED exit cannot deadlock the next run. |
| The `planned_run`/`NullLogger`/`PLANNED_RUN_DIR_TEXT` selection stays in `_phase_plan`, and dry-run still acquires the lock and creates no run | W1.2/Z14: `--dry-run` must keep zero filesystem writes beyond the lock — no `runs/` entry, no `run:` line, and no `RunLogger`/`create_run`/`save` call. |

**Where it fits in the roadmap:** Phase 06 (orchestrator decomposition), task M1.7. It follows M1.1–M1.6 (the layering fix, the test-module splits, the shared `run_preflight` helper, the M1.5 `approve.run` pilot and the M1.6 `review.run` application) and applies the same `_Stop` + frozen-result-dataclass shape to the largest orchestrator so far. It is the first of M1.7–M1.9 on `implement.py`; M1.8 (`fix.run`) and M1.9 (`prompt.run`) copy this proven idiom, and `_phase_preflight` calls M1.4's `run_preflight` unchanged.

**Scope:** A production-plus-test diff to `aidw/workflows/implement.py` and `tests/test_implement_workflow_phases.py`, plus the committed task prompt. It deliberately stops short of changing `run`'s signature, the module constants (`GATE`, `TEST_STAGE_NAME`, `TEST_FAILING_CRITERIA_KEY`), any exit code, stdout/stderr byte, dry-run plan, gate/verdict precedence or `state.json`/`run.log` shape; it does not re-implement `effective_parallel_groups`/`build_plan`/`settle_roadmap_tick`/`roadmap_tick_evidence`/`_parse_test_verdict` or the preflight ladder; it touches no other workflow's `run()`; and it adds no checker, status vocabulary, config key, `when=` token, prompt/script inventory entry, stage id, CI gate or `design.md` change.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `tests/test_implement_workflow_phases.py` | Created | The structural shape test (9 tests): pins `run`'s keyword-only signature and `-> int`, the `_phase_*` set with docstrings and line budgets (`run` ≤ 80, each phase ≤ 100), the absence of nested functions in the driver, the frozen result dataclasses/`_Stop`, the module-global monkeypatch seams and the module-level names the other test modules read, plus `_from_index`/`_should_run`/`_forced_by_from` property tests. |
| `docs/task-prompts/06-M1.7-prompt.md` | Created | The committed task prompt (spec references, requirements, traps, non-goals, deliverables and tests) for this task. |
| `aidw/workflows/implement.py` | Modified | `run` becomes a 72-line driver over `_phase_preflight`, `_phase_worktree`, `_phase_tick_target`, `_phase_lock`, `_phase_plan`, `_phase_execute`, `_phase_pr`, `_phase_post_pr` and `_phase_record`; the five named sections become `_phase_serial_dispatch`, `_phase_parallel_dispatch`, `_phase_tick_withhold`/`_phase_tick_settle`, `_phase_pr` and `_phase_post_pr`; adds the `_Stop`/`_Request`/`_Preflight`/`_Worktree`/`_Located`/`_Locked`/`_Planned` types and the hoisted helpers; signature and module constants unchanged. |

---

## Changes Made

### 1. `aidw/workflows/implement.py`

`run` is reduced to a driver that builds the `_Request`, calls each phase in §8.2's order, and returns the `_Stop` code when a phase refuses or fails. It owns no validation detail.

- **Phase shape** — `_phase_preflight` (81 lines) derives the task id/branch and runs the shared ladder plus the still-running/resume/`--from` guards; `_phase_worktree` (98) locates or plans the worktree and re-resolves `load_all`; `_phase_tick_target` (36) finds the roadmap file and its pre-tick bytes; `_phase_lock` (16) acquires the worktree lock; `_phase_plan` (71) does `config_identity`, `planned_run`/`create_run`, the logger/header, `plan_stages`, the `pr_index` split and the dry-run terminal; `_phase_execute` (16) dispatches to `_phase_serial_dispatch` (11) or `_phase_parallel_dispatch` (36); `_phase_pr` (69) runs I6; `_phase_post_pr` (30) runs the post-PR stages; `_phase_record` (12) writes artifacts and returns `SUCCEEDED`.
- **Tick phases** — `_phase_tick_withhold` (40) applies the evidence-red skip and `_phase_tick_settle` (20) calls `settle_roadmap_tick` only for a succeeded, non-withheld `TICK_STAGE_NAME` record; both are reached from the serial and parallel paths.
- **Preserved helpers** — `effective_parallel_groups`, `build_plan`, `settle_roadmap_tick`, `roadmap_tick_evidence`, `paths_changed_reason`, `change_set_paths`, `_parse_test_verdict`, `_test_verdict_stop`, `_latest_implement_run`, `_record_pr`, `_write_artifacts`, `_gate_summary`, `worktree_add_command` and `resolve_prompt_argument` are unchanged and are called by the phases.

### 2. `tests/test_implement_workflow_phases.py`

The structural contract that the behaviour modules cannot see: the public signature, the pinned phase pipeline and its budgets, the frozen result types, the hoisted helpers, and the monkeypatch seam. It parses `implement.py` with `ast`, so a rename, a dropped phase or a closure moving back inside `run` fails loudly instead of passing silently.

---

## Verification Results

### Top-level verification

All gate commands were run through `aidw gate run <key> -- <command>` with the run's declared scope:
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`.
`aidw gate` computed tree `11c18514153d` from the current working tree for every row below.

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 0.48ms`) — **cited from `aidw gate`**: key `sync`, tree `11c18514153d`, stage `test`, recorded 2026-12-01T02:33:12Z, same declared scope; re-asking printed `reused: gate 'sync' passed …`. |
| Build | `uv build --out-dir <mktemp -d>` | ✅ Pass (`Successfully built aidt-1.6.1.tar.gz` and `aidt-1.6.1-py3-none-any.whl`) — gate `build`, tree `11c18514153d`, stage `record-implementation-results`, 2026-12-01T02:37:13Z. |
| Test | `uv run --frozen pytest` | ✅ Pass (`2702 passed in 51.87s`) — **cited from `aidw gate`**: key `suite`, tree `11c18514153d`, stage `impliment-task`, recorded 2026-12-01T02:30:57Z, same declared scope; re-asking printed `reused: gate 'suite' passed …`, i.e. this run's own recorded observation of this identical content. |
| Doctor | `uv run aidw doctor` | ✅ Pass (`25 checks: 0 failed, 2 warning(s)`) — **cited from `aidw gate`**: key `doctor`, tree `11c18514153d`, stage `test`, recorded 2026-12-01T02:33:15Z. |
| Agents validate | `uv run aidw agents validate --strict` | ✅ Pass (`11 agent config(s): 0 error(s), 0 warning(s)`) — **cited from `aidw gate`**: key `agents`, tree `11c18514153d`, stage `test`, recorded 2026-12-01T02:33:17Z. |
| Prompts check | `uv run aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) — **cited from `aidw gate`**: key `prompts`, tree `11c18514153d`, stage `test`, recorded 2026-12-01T02:33:19Z. |
| Whitespace | `git diff --check` | ✅ Pass (exit 0, no output). |
| Lint | — | **unverified** — this repo configures no linter, formatter or type-checker (`AGENTS.md` "Gates — run exactly these, and only these"); there is no lint command to run. |

### `uv run --frozen pytest` (full suite)

Every row below is derived from the single full-suite invocation cited above, or from read-only
`--collect-only -q` collection (which runs no test). No suite was re-run to obtain a count.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite (`testpaths`: `tests/` + `prompts/scripts/review-followup/tests`) | 2702 | ✅ Pass (`2702 passed in 51.87s`, cited from gate `suite`, tree `11c18514153d`, stage `impliment-task`, 2026-12-01T02:30:57Z) |
| The 11 `tests/test_implement_workflow_*.py` split modules (incl. the new phases module) | 143 | ✅ Pass (`143 passed in 8.15s`) — **cited from `aidw gate`**: key `smoke`, tree `11c18514153d`, stage `impliment-task`, recorded 2026-12-01T02:31:09Z. |
| `tests/test_implement_workflow_phases.py` | 9 | ✅ Pass — collected 9 with `--collect-only -q`; all ran inside the full-suite invocation above. |
| `tests/test_plan_stages.py` | 58 | ✅ Pass — collected 58 with `--collect-only -q`; all ran inside the full-suite invocation above. |
| `tests/test_stage_registry.py` | 100 | ✅ Pass — collected 100 with `--collect-only -q`; all ran inside the full-suite invocation above. |
| `tests/test_verdict.py` | 16 | ✅ Pass — collected 16 with `--collect-only -q`; all ran inside the full-suite invocation above. |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `run` is a short driver sequencing named module-level phases, holding no validation detail | ✅ 72 lines (ast `end_lineno - lineno + 1`); body builds `_Request` and calls `_phase_preflight` → `_phase_worktree` → `_phase_tick_target` → `_phase_lock` → `_phase_plan` → `_phase_execute` → `_phase_pr` → `_phase_post_pr` → `_phase_record`, owning only the `_Stop` returns and the lock `finally`. |
| Each phase carries its own docstring and stays within the ~100-line budget | ✅ Measured with an ast snippet: `_phase_worktree` 98, `_phase_preflight` 81, `_phase_plan` 71, `_phase_pr` 69, `_phase_tick_withhold` 40, `_phase_tick_target` 36, `_phase_parallel_dispatch` 36, `_phase_post_pr` 30, `_phase_tick_settle` 20, `_phase_lock` 16, `_phase_execute` 16, `_phase_record` 12, `_phase_serial_dispatch` 11; every one has a docstring. |
| The five roadmap-named sections are each their own phase | ✅ `_phase_parallel_dispatch`, `_phase_serial_dispatch`, `_phase_pr` (I6), `_phase_tick_withhold`/`_phase_tick_settle` (I7) and `_phase_post_pr`; pinned by `ALL_PHASES` in `tests/test_implement_workflow_phases.py`. |
| `run`'s public signature and the module constants are unchanged | ✅ Asserted by `test_implement_driver_contract_and_phase_shape`: 15 keyword-only parameters, `-> 'int'`, `GATE == "approve-implementation-pr"`, `TEST_STAGE_NAME == "test"`, `TEST_FAILING_CRITERIA_KEY == "test_failing_criteria"`. |
| The closures are hoisted; the driver contains no nested function | ✅ `test_implement_driver_contract_and_phase_shape` asserts no nested `FunctionDef`/`Lambda` inside `run` and that `_should_run`, `_record_skip`, `_forced_by_from`, `_withhold_paths_stage`, `_withhold_stage`, `_execute_stage` are module-level. |
| `run_stage`/`load_all`/`decide`/`change_set_paths`/`_confirm_resume` remain module-global (the monkeypatch seam) | ✅ Asserted by the same test via `implement_workflow.__dict__`; the module calls them unqualified. |
| `from_index` is re-derived from the run-path plan, not a registry index | ✅ `test_from_index_is_rederived_from_the_run_path_plan`, `test_from_index_fails_closed_for_a_stage_the_declared_list_dropped`, `test_property_from_index_names_the_stage_and_shifts_with_repo_added_stages` and `test_forced_by_from_matches_the_plan_index_not_a_registry_position` pass inside the full suite. |
| Behaviour preservation with the M1.3 split modules green unrebaselined | ✅ All 11 `tests/test_implement_workflow_*.py` modules pass (143 passed, gate `smoke`, tree `11c18514153d`, 2026-12-01T02:31:09Z) with no test body edited. |
| No other workflow's `run()` body touched | ✅ `git diff --stat main...HEAD` and `git status --short --untracked-files=all` name only `aidw/workflows/implement.py`, `tests/test_implement_workflow_phases.py` and the committed task prompt. |
| No `design.md` change and no new §17 row | ✅ `design.md` is not in the diff; Z23 already authorises this decomposition. |

---

## Deviations observed during recording

- **The suite is cited from `aidw gate`, not re-run here** — the full suite was recorded by stage `impliment-task` against tree `11c18514153d` with the same declared `--ignore` scope, and `aidw gate run` confirmed reuse on this tree. Re-running would have produced a second, unreviewed result for identical content.
- **The `install`, `doctor`, `agents` and `prompts` gates are cited from stage `test`** — all four were recorded against the same tree `11c18514153d` and the same declared scope; asking again printed `reused: …` for each.
- **An earlier `suite` record for this run failed against a different tree** — gate `suite` was recorded as `failed (1 failed, 2702 passed)` against tree `ab9ed0509c7a` at 2026-12-01T02:34:52Z by stage `test`, i.e. a tree whose content differs from the current working tree. The tree recorded here is `11c18514153d`, computed by `aidw gate` from the current content, whose suite passed. No failure was observed for the tree this document records.
- **The working tree carries uncommitted implementation changes** — `aidw/workflows/implement.py` is modified and `tests/test_implement_workflow_phases.py` is untracked at record time; tree `11c18514153d` covers that working-tree content, not only the committed prompt. The record stage changed nothing in either file.
- **No lint command exists** — `AGENTS.md` names the five gate commands and the repo configures no linter, so the template's lint expectation is recorded as `unverified` with that reason.
- **The roadmap's "778 lines, complexity 139" figure is stale** — the task prompt pins it to pre-later-work `run`; the ast snippet was used for shape proof, not to chase the stale count.

---

## Non-Goals (NOT implemented)

- ❌ M1.8 (`fix.run` + revision-loop extraction) and M1.9 (`prompt.run` + revision-loop extraction) — no other `aidw/workflows/*.py` `run()` body touched (task prompt).
- ❌ No re-implementation of `effective_parallel_groups`/`build_plan`/`settle_roadmap_tick`/`roadmap_tick_evidence`/`_parse_test_verdict` or the preflight ladder — code moved into phases, behaviour unchanged (Z23).
- ❌ No change to `run`'s signature, the module constants, exit codes, printed dry-run/plan output, or any recorded `state.json`/`run.log` shape (task prompt).
- ❌ No new checker, status vocabulary, config key, `when=` token, `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry, stage id, prompt file or CI gate; no `design.md` change; no test re-baselining (task prompt).
- ❌ No commit, push or pull request from this stage — the `/pr` stage owns delivery.
