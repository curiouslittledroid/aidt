# Build Results — M1.8: Decompose `fix.run` and extract the revision loop

**Branch:** `06-M1.8`
**Date:** 2026-12-01
**Spec:** design.md §8.4 (`aidw fix --pr <n>` — the preflight ladder, the bounded-batch revision loop, the post-loop roadmap tick `I7`, the post-loop `F5` commit-and-push, and the deferred close), design.md §4 (architecture — module map, workflow/shared-module layering and the plan → render → run → record data flow), design.md §17 Z23 (the authorising decomposition decision)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Reduce `aidw/workflows/fix.py:run` to a 67-line driver that sequences named module-level phases, and extract the `while True` revision-loop body into a module-level `_revise_once(...) -> Continue|Stop` that is itself a small driver over named round phases — with no change to the public signature, module constants, exit codes, printed dry-run/plan output or recorded `state.json`/`run.log`/`fix.json` shape.

| Decision | Why it matters |
|----------|---------------|
| The driver sequences `_phase_preflight`, `_phase_worktree`, `_phase_lock`, `_phase_open`, `_phase_dry_run`, `_phase_initial_approval`, `_phase_revise` and `_phase_post_loop`, each carrying a frozen result or the `_Stop(code)` marker (the M1.5/M1.6/M1.7 idiom) | Z23(a) asks for a short driver that sequences named phases; each phase keeps its own refusal text, exit code and exit-owned writes, while `run` owns only sequencing and acting on `_Stop`. |
| The loop body is `_revise_once`, sub-split into `_phase_round_budget`, `_phase_round_select`, `_phase_round_stages`, `_phase_round_verdict`, `_phase_round_publish` and `_phase_round_clean`, with `_phase_initial_approval` and `_phase_revise` framing the pre-loop approval and the loop driver | The ~293-line loop body could not be extracted whole inside the ~100-line budget; the roadmap's M1.9 note sanctions the sub-split, and the round phases keep the load-bearing fail-closed order unchanged (empty review → verdict parse → `None`/`Blocked` → `problems` → `parsed` → no-findings → gate). |
| `Continue` (with a `converged` flag) and `Stop` (carrying `code`) are module-level frozen dataclasses — the loop-level counterparts of the round phases' `_Stop` | Z23 fixes the two-variant return type. The converged `select → EXIT_NONE_AVAILABLE` outcome is a flagged `Continue`, not a `Stop`, so a successful no-op run runs the post-loop and returns 0 instead of recording spurious `I7`/`F5` skips and exiting 3. |
| Mutable run position (`iterations`, `round_index`, `closed_issues`, `latest_verdict`) travels on one mutable `_Loop` carrier threaded explicitly into every round phase and the post-loop | Requirement 3: no closure capture. The tick's green rule (empty run is not green), D3's commit table and the deferred-close fail-closed check all read that position, so it must be one explicit, inspected object. |
| The former closures (`_warnings`, `withhold_tick`, `withhold_commit`, `stop`, `run_commit`, `run_closes`, `run_post_loop`, `_tick`) are hoisted to module-level helpers with their captured state threaded as arguments | Requirement 4: the driver owns no nested function; `stop()` remains the single call site every stop path shares, still recording both `I7`'s and `F5`'s skip with the same reason. |
| `run_stage` and `load_all` are called unqualified as module globals, and the module-level names the tests read keep their values | The existing `tests/test_fix_workflow_*.py` modules monkeypatch `fix_workflow.run_stage`, `fix_workflow.load_all` and `preflight_workflow.load_all`; an aliased or qualified call would silently run a real stage or read real GitHub state in the suite. |
| The lock `try/finally: run_lock.release()` stays in the driver, and `_phase_open` keeps the `planned_run`/`NullLogger` selection | A `_Stop` from any post-lock phase must still release the per-worktree lock; `--dry-run` must still acquire the same lock while creating no run, no `runs/` entry, no `save`, no `mkdir` and no Pi invocation (W1.2/Z14). |

**Where it fits in the roadmap:** Phase 06 (orchestrator decomposition), task M1.8. It follows M1.1–M1.7 (the layering fix, the test-module splits, the shared `run_preflight` helper, the M1.5 `approve.run` pilot, the M1.6 `review.run` application and the M1.7 `implement.run` decomposition) and applies the same `_Stop` + frozen-result-dataclass shape to the second-largest orchestrator. It is the middle of M1.7–M1.9: M1.8 proves the extraction of a revision-loop body into `_revise_once`, and M1.9 (`prompt.run`) copies that idiom on the largest orchestrator.

**Scope:** A production-plus-test diff to `aidw/workflows/fix.py` and the new `tests/test_fix_workflow_phases.py`, plus the committed task prompt. It deliberately stops short of changing `run`'s signature, the module constants (`GATE_FOLLOWUPS`, `GATE_FIX_PR`, `DEFAULT_FIX_BATCH`, `SELECT_NOT_A_BATCH`, `STOP_REASON`, `COMMIT_STAGE_NAME`, `PR_ROADMAP_TICKED`, `PR_ROADMAP_TICK_SKIP_REASON`, `PR_HEAD_SHA`, `PR_COMMIT_SKIP_REASON`, `COMMIT_ACTION_*`, `COMMIT_SKIP_*`), any exit code, gate/verdict precedence or recorded state shape; it does not re-implement the preflight ladder, `_planned_iteration`/`_post_loop_specs`/`resolve_roadmap_target`/`tick_evidence`/`commit_decision`/`run_close`/`_approval_round`/`settle_roadmap_tick` or the selection logic; it does not touch `aidw/workflows/prompt.py` or any other workflow's `run()`; and it adds no checker, status vocabulary, config key, `when=` token, prompt/script inventory entry, stage id, CI gate or `design.md` change.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `tests/test_fix_workflow_phases.py` | Created | The structural shape test (8 tests): pins `run`'s keyword-only signature and `-> int`, the driver and round phase name sets with docstrings and line budgets (`run` ≤ 80, each phase and `_revise_once` ≤ 100), the absence of nested functions in the driver, the `Continue`/`Stop` frozen-dataclass loop protocol, the `_Loop` carrier, the module-global `run_stage`/`load_all` seam and the hoisted helpers, plus the round-outcome translation properties. |
| `docs/task-prompts/06-M1.8-prompt.md` | Created | The committed task prompt (spec references, requirements, traps, non-goals, deliverables and tests) for this task. |
| `aidw/workflows/fix.py` | Modified | `run` becomes a 67-line driver over `_phase_preflight`, `_phase_worktree`, `_phase_lock`, `_phase_open`, `_phase_dry_run`, `_phase_initial_approval`, `_phase_revise` and `_phase_post_loop`; the revision-loop body moves into `_revise_once`, sub-split into the six `_phase_round_*` phases with the `Continue`/`Stop` loop protocol and the `_Loop` carrier; the in-function closures are hoisted to module-level helpers; signature, module constants and behaviour are unchanged. |

---

## Verification Results

Every row below is the real outcome of this recording run. The gate rows were run through
`aidw gate run <key>` with the same scope from every stage:
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 0.59ms` — gate `install`, tree `116a07825d4c`, 2026-12-01T03:49:51Z |
| Test | `uv run --frozen pytest` | ✅ `2710 passed in 55.23s` — gate `suite` **reused** from tree `116a07825d4c`, recorded at 2026-12-01T03:44:46Z by stage `impliment-task` (this run's own recorded observation of the same tree; the recording stage's tree hash matched, so the suite was not bought twice) |
| Doctor | `uv run --frozen aidw doctor` | ✅ `25 checks: 0 failed, 2 warning(s)` — gate `doctor`, tree `116a07825d4c`, 2026-12-01T03:49:57Z (warnings: dirty working tree; missing `.mcp.json`) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `11 agent config(s): 0 error(s), 0 warning(s)` — gate `agents`, tree `116a07825d4c`, 2026-12-01T03:49:59Z |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)` — gate `prompts`, tree `116a07825d4c`, 2026-12-01T03:50:00Z |
| Whitespace | `git diff --check` | ✅ exit 0, no output |

The repo's `AGENTS.md` lists no lint or build gate ("run exactly these, and only these"), so no
lint or `uv build` row is recorded — one is not part of this repository's verification gate.

### `uv run --frozen pytest` (full suite)

Derived from the single recorded full-gate invocation above; no subset was re-run.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite (`testpaths`) | 2710 | ✅ Pass (`2710 passed in 55.23s`) |

The new `tests/test_fix_workflow_phases.py` (8 tests) is inside that full run: the recorded tree
`116a07825d4c` is the current working tree, whose only non-ignored content includes the modified
`aidw/workflows/fix.py` and the untracked shape test.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `tests/test_fix_workflow_phases.py` — shape proof (signature, phase sets, docstrings, line budgets, no nested functions, `Continue`/`Stop`, module-global seams) | ✅ Pass, included in the 2710-test full suite |
| `tests/test_fix_workflow_*.py` — behaviour preservation, green unrebaselined (preflight refusals, D3 commit table, commit/push/deferred-close ordering, roadmap-tick green rule + byte-exact settle + skip reasons, batch selection, revision loop) | ✅ Pass, included in the 2710-test full suite |
| `tests/test_plan_stages.py`, `tests/test_stage_registry.py` | ✅ Pass, included in the 2710-test full suite |
| `run`'s signature and the module-global names/seams unchanged | ✅ Pinned by `tests/test_fix_workflow_phases.py` |

---

## Non-Goals (NOT implemented)

- ❌ M1.9 (`prompt.run` + revision-loop extraction) — `aidw/workflows/prompt.py` and every other workflow's `run()` body are untouched (task prompt, explicit non-goals)
- ❌ Re-implementing the preflight ladder, `_planned_iteration`/`_post_loop_specs`/`resolve_roadmap_target`/`tick_evidence`/`commit_decision`/`run_close`/`_approval_round`/`settle_roadmap_tick` or the selection logic — code moved into phases, behaviour unchanged (Z23)
- ❌ Changing `run`'s signature, the module constants, exit codes, printed dry-run/plan output, or any recorded `state.json`/`run.log`/`fix.json` shape
- ❌ A new checker, status vocabulary, config key, `when=` token, `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry, stage id, prompt file or CI gate; a `design.md` change; or test re-baselining
- ❌ Committing, pushing or opening a pull request (the `/pr` stage owns that)
