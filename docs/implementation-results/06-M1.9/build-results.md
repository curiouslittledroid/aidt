# Build Results — M1.9: Decompose `prompt.run` and extract the revision loop

**Branch:** `06-M1.9`
**Date:** 2026-12-01
**Spec:** `design.md` §8.1, `design.md` §4, `design.md` §17 row Z23; roadmap `docs/tasks/06 - Orchestrator decomposition.md` M1.9
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Decompose `aidw/workflows/prompt.py:run` — the package's largest function (1,341 lines / complexity 232 when the roadmap entry was authored) — into a short driver over named module-level phases and extract its revision loop body into a `_revise_once(...) -> Continue|Stop` mini-driver, with zero observable behaviour change.

| Decision | Why it matters |
|----------|---------------|
| Driver/round split: 12 `_phase_*` driver phases at module level, plus 8 round sub-phases under `_revise_once` | The loop body was ~500 lines and could not be extracted whole within the ~100-line phase budget (M1.9 note, Z23(a)); sub-splitting the interior is the idiom M1.8 established for its sibling revision loop |
| Loop protocol is exactly `Continue` / `Stop` (module-level frozen dataclasses); `Stop` carries the exit code and the converged `Approve` outcome is a `converged` flag on `Continue` | Z23 fixes the two-variant return type but not how convergence is represented. A third return type or a `Stop` for `Approve` would route a successful approval into `_mark_blocked` + exit 3 |
| Loop-carried state moved onto one mutable `_Loop` carrier (`review_index`, `revisions`, `rounds`, `fix_batches`, `baseline_prompt`, `previous_review_text`, `verdict`, `review_text`) instead of loop locals | The post-loop half reads `revisions`/`rounds` and the terminal-review rule reads `revisions >= loop_max_revisions - 1` with the *effective* budget for a fix-cycle continuation; dropping one silently breaks the recorded per-round summary or the budget rule. The shape test pins the field set |
| The `nonlocal forced_position` closure became a mutable `_Selection` record threaded into `note_from`/`should_run`; `execute_fix` hoisted to a module-level function | `--from`/resume stage selection forces a position on *encounter*; keeping that in a closure would have re-introduced the capture the task explicitly forbids and left the position unpinnable |
| Monkeypatch seams left module-global (`run_stage`, `create_run`, `load_tasks`, `derive_branch_name`, `save`, `decide`, `parse_verdict`, git helpers, `lock.acquire`), called unqualified | The existing prompt test modules patch these names in the module dict; a qualified `runner.run_stage(...)` or a renamed alias would invoke a real Pi model or read real git state |
| Lock `try/finally: run_lock.release()` stays in the driver, wrapping every post-lock phase | The release must cover every `_Stop` path and the dry-run path must still acquire the same lock while writing nothing (W1.2/Z14) |

**Where it fits in the roadmap:** Final task of epic M1 (orchestrator decomposition), done last so the phase idiom was proven on M1.5–M1.8 first (`approve`, `review`, `implement`, `fix`). It implements Z23(a) only; the deferred complexity gate named in Z23 remains a future task, and no other task depends on it.

**Scope:** `aidw/workflows/prompt.py` (decomposition only) plus one new structural shape test. The pre-`run` helper set, the citation/preflight/verdict/reconcile/commit logic, the public `run` signature, module constants, exit codes, printed output lines and recorded `state.json`/`run.log` shapes are untouched. Deliberately stops short of adding a CI complexity threshold, re-baselining any existing test, or changing `design.md`.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `tests/test_prompt_workflow_phases.py` | Created | Structural shape test (675 lines): pins `run`'s keyword-only signature and `-> int`, the `DRIVER_PHASES`/`ROUND_PHASES` name sets, per-phase docstrings and line budgets (`run` ≤ 80, every `_phase_*`/`_revise_once` ≤ 100), no nested function in `run`, the module-global seams, and the `Continue`/`Stop`/`_Loop`/`_Selection` protocol |
| `aidw/workflows/prompt.py` | Modified | `run` reduced to a 79-line driver sequencing 12 named `_phase_*` functions; the revision loop body extracted into `_revise_once` (47 lines) over 8 named round phases; `note_from`, `should_run` and `execute_fix` hoisted to module level with explicit state; loop locals replaced by the `_Loop` carrier and the `nonlocal` by `_Selection` |
| `docs/task-prompts/06-M1.9-prompt.md` | Created | The authored task prompt for this task (added by the authoring stage; unchanged by this recording) |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 0.45ms`) — gate `install`, tree `29e23f4ea1c1`, stage `record-implementation-results`, 2026-12-01T06:01:44Z |
| Build | `uv build --out-dir <tmp>/dist` | ✅ Pass (`aidt-1.6.1.tar.gz` and `aidt-1.6.1-py3-none-any.whl` built) — gate `build`, tree `29e23f4ea1c1`, stage `record-implementation-results`, 2026-12-01T06:01:48Z |
| Test | `uv run --frozen pytest` | ✅ Pass (`2720 passed in 46.72s`) — cited from gate `suite`, tree `29e23f4ea1c1`, stage `test`, 2026-12-01T05:59:26Z (reused: same tree, same `--ignore` scope) |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`25 checks: 0 failed, 2 warning(s)`) — cited from gate `doctor`, tree `29e23f4ea1c1`, stage `test`, 2026-12-01T05:58:29Z |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass (`11 agent config(s): 0 error(s), 0 warning(s)`) — cited from gate `agents`, tree `29e23f4ea1c1`, stage `test`, 2026-12-01T05:58:28Z |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) — cited from gate `prompts`, tree `29e23f4ea1c1`, stage `test`, 2026-12-01T05:58:28Z |
| Lint | — | ❌ **unverified** (this repo configures no linter, formatter or type-checker — `AGENTS.md` "Gates" and `design.md` §15 name `pytest` as the only verification; there is no lint command to run) |
| Whitespace | `git diff --check` | ✅ Pass (no output, exit 0 — run here, after this document was written) |

### `uv run --frozen pytest` (full suite)

Every row below derives from the single recorded full-suite gate run above (`2720 passed in 46.72s`); no suite or subset was re-run to obtain a count.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite (`testpaths`) | 2720 | ✅ Pass (`2720 passed in 46.72s`) |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `uv run --frozen pytest -n0` on the M1.2 split modules + the new shape test (`_budget`, `_cited_specs`, `_evidence`, `_identity`, `_phases`, `_preflight`, `_rendering`, `_resume`, `_revision_loop`, `_spec_gap`) | ✅ Pass (`315 passed in 98.45s`) — gate `smoke`, tree `29e23f4ea1c1`, stage `test`, 2026-12-01T05:58:03Z |
| `uv run --frozen pytest -n0 tests/test_plan_stages.py tests/test_stage_registry.py` | ✅ Pass (`158 passed in 5.98s`) — gate `interfaces`, tree `29e23f4ea1c1`, stage `test`, 2026-12-01T05:58:14Z |
| Traceability drift checks `tests/test_design_doc.py tests/test_workflow_stages_doc.py tests/test_target_repo_config_doc.py` | ✅ Pass (`106 passed in 3.65s`) — gate `smoke`, tree `29e23f4ea1c1`, stage `update-traceability`, 2026-12-01T06:00:55Z |
| Shape budget, measured on this tree (AST line spans, not asserted here) | ✅ `run` = 79 lines; largest `_phase_*` = 99–100; `_revise_once` = 47 — all within the ≤80 / ≤100 budgets the shape test pins |

---

## Deviations observed during recording

- **No lint gate exists in this repo** — `pr.md` names a `lint` gate for repos that configure one; this repo configures none, so the check is recorded as unverified rather than passed. The `build` gate (`uv build`) is the template's build row and was run here.
- **The suite, doctor, agents and prompts outcomes are cited, not re-bought** — all four were recorded earlier in this same workflow run against the same tree (`29e23f4ea1c1`) with the same `--ignore` scope, so `aidw gate run` reused them and printed their origin (key, tree, stage, timestamp) instead of re-running. Every cited row names that origin.
- **The roadmap's "1,341 lines, complexity 232" is pre-later-work** — as the task prompt states, `run` had grown since (H1.3/Z25); the budget, not the stale count, was the target, and the driver now measures 79 lines.

---

## Non-Goals (NOT implemented)

- ❌ The deferred complexity gate (a McCabe/line-count threshold in CI) — named in Z23 as "deliberately left out of this phase as its own future task" (`design.md` §17 Z23)
- ❌ Re-implementing the citation/preflight/verdict/reconcile/commit logic or any pre-`run` helper — this task moves code into phases, it does not change what they do (Z23)
- ❌ Changing `run`'s signature, the module constants, exit codes, printed dry-run/plan/output lines, or any recorded `state.json`/`run.log` shape
- ❌ Touching the already-decomposed `aidw/workflows/approve.py`, `review.py`, `implement.py`, `fix.py`, or the M1.4 `aidw/workflows/preflight.py` helper
- ❌ Any new checker, status vocabulary, config key, `when=` token, `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry, stage id, prompt file or CI gate; any `design.md` change; any test re-baselining
- ❌ A pull request — the `/pr` stage owns opening it

---

## Deliverables Checklist

- [x] `aidw/workflows/prompt.py` — `run` is a 79-line driver; `_revise_once` is a module-level `Continue|Stop` mini-driver within budget
- [x] `tests/test_prompt_workflow_phases.py` — structural shape test present and green (part of the 315-passed gate)
