# Build Results — M1.5: Decompose `approve.run` into named phases (pilot)

**Branch:** `06-M1.5`
**Date:** 2026-12-01
**Spec:** design.md §8.5 (the `aidw approve-followups` contract), design.md §4 (architecture and the plan → render → run → record data flow), design.md §17 Z23 (the authorising decomposition decision)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Reduce `aidw/workflows/approve.py:run` from one ~212-line body to a short driver that sequences five named module-level phases — preflight, lock, plan, execute, record/report — with no change to the public signature, the module constants, the exit codes, the dry-run plan or the recorded state, so the phase-pipeline idiom is proven on the smallest orchestrator before M1.6–M1.9 copy it.

| Decision | Why it matters |
|----------|---------------|
| Phases return a small frozen result (`_Preflight`, `_Locked`, `_Planned`) or an early-exit marker (`_Stop(code)`) | Z23(a) asks for "a small result or an early-exit marker"; the phase owns the refusal text/code and any exit-owned write, while `run` owns only sequencing and the return decision. |
| The lock's `try/finally: locked.run_lock.release()` wraps the plan, execute and record phases | A refusal or `_Stop` from any post-lock phase still releases the per-worktree lock (E2.7), so the next invocation is not deadlocked. |
| `run_stage` and `decide` stay module-global names called unqualified inside the phases | The existing tests monkeypatch `approve.run_stage`/`approve.decide`; a qualified or aliased call would silently run a real stage in the suite. |
| `_planned_stage` and `_selection_summary` are kept as-is and re-invoked from each path | `_planned_stage` attaches the `github.verify_approvals` postcondition to A1 by id, per call; hoisting or caching the plan across the dry-run and execute paths would reorder or double-run repo-added stages (E4.5b). |
| `_print_dry_run_preview` extracted as a formatting helper for the plan phase | Keeps the plan phase within budget without inlining the dry-run preview output contract; it performs no run-state writes. |

**Where it fits in the roadmap:** Phase 06 (orchestrator decomposition), task M1.5. It follows M1.1–M1.4 (the layering fix, the test-module splits and the shared preflight helper) and is the pilot whose phase-pipeline shape M1.6 (`review.run`), M1.7 (`implement.run`), M1.8 (`fix.run`) and M1.9 (`prompt.run`) reuse. M1.4's `run_preflight` is called unchanged by the preflight phase.

**Scope:** A production-plus-test diff to `aidw/workflows/approve.py` and `tests/test_approve_workflow.py`, plus the committed task prompt. It deliberately stops short of changing `run`'s signature, the `GATE`/`STAGE`/`PROMPT`/`AGENT` constants, any exit code, stdout/stderr byte, dry-run plan, gate or `state.json`/`run.log` shape; it does not re-implement `plan_stages`, `run_stage`, `_planned_stage`'s postcondition attachment or `_selection_summary`; it touches no other workflow's `run()`; and it adds no checker, status vocabulary, config key, `when=` token, prompt/script inventory entry, CI gate or `design.md` row.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/task-prompts/06-M1.5-prompt.md` | Created | The committed task prompt (spec references, requirements, traps, non-goals, deliverables and tests) for this task. |
| `aidw/workflows/approve.py` | Modified | `run` becomes a 59-line driver over `_phase_preflight`, `_phase_lock`, `_phase_plan`, `_phase_execute` and `_phase_record`; adds the `_Stop`/`_Preflight`/`_Locked`/`_Planned` result types and the `_print_dry_run_preview`/`_run_planned_stages` helpers; signature and module constants unchanged. |
| `tests/test_approve_workflow.py` | Modified | Adds coverage for the missing-`gh` exit 4 before lock/run state, the dry-run-without-`gh` plan, and the saved terminal status/gate for success, stage failure and gate denial; existing test bodies and assertions are unchanged. |

---

## Verification Results

### Top-level verification

All gate commands were run through `aidw gate run <key> -- <command>` with the run's declared scope
as the earlier stages used it:
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`.

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 0.49ms`) — gate `install`, tree `3ceb65a7a99c`, stage `record-implementation-results`, 2026-12-01T00:16:05Z |
| Build | `uv build --out-dir <mktemp -d>` | ✅ Pass (`Successfully built aidt-1.6.1.tar.gz` and `aidt-1.6.1-py3-none-any.whl`) — gate `build`, tree `3ceb65a7a99c`, stage `record-implementation-results`, 2026-12-01T00:16:06Z |
| Test | `uv run --frozen pytest` | ✅ Pass (`2683 passed in 49.18s`) — **cited from `aidw gate`**: key `suite`, tree `3ceb65a7a99c`, stage `test`, recorded 2026-12-01T00:14:31Z, same declared scope. Re-asking for the gate on this tree printed `reused: gate 'suite' passed …`, i.e. this run's own recorded observation of this identical content. |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`25 checks: 0 failed, 2 warning(s)`) — gate `doctor`, tree `3ceb65a7a99c`, stage `record-implementation-results`, 2026-12-01T00:16:13Z |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) — gate `prompts-check`, tree `3ceb65a7a99c`, stage `record-implementation-results`, 2026-12-01T00:16:13Z |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass (`11 agent config(s): 0 error(s), 0 warning(s)`) — gate `agents-validate`, tree `3ceb65a7a99c`, stage `record-implementation-results`, 2026-12-01T00:16:14Z |
| Whitespace | `git diff --check` | ✅ Pass (exit 0, no output) |
| Lint | — | **unverified** — this repo configures no linter, formatter or type-checker (`AGENTS.md` "Gates — run exactly these, and only these"); there is no lint command to run. |

### `uv run --frozen pytest` (full suite)

Every row below is derived from the single full-suite invocation cited above, or from read-only
`--collect-only` collection (which runs no test). No suite was re-run to obtain a count.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite (`testpaths`: `tests/` + `prompts/scripts/review-followup/tests`) | 2683 | ✅ Pass (`2683 passed in 49.18s`, cited from gate `suite`, tree `3ceb65a7a99c`, stage `test`, 2026-12-01T00:14:31Z) |
| `tests/test_approve_workflow.py` | 22 | ✅ Pass — collected 22 with `--collect-only -q`; all ran inside the full-suite invocation above. |
| `tests/test_stage_registry.py` + `tests/test_plan_stages.py` | 158 | ✅ Pass — collected 100 + 58 with `--collect-only -q`; all ran inside the full-suite invocation above. |
| `tests/test_approve_workflow.py` + `tests/test_stage_registry.py` + `tests/test_plan_stages.py` | 180 | ✅ Pass (`180 passed in 13.11s`) — **cited from `aidw gate`**: key `smoke`, tree `3ceb65a7a99c`, stage `test`, recorded 2026-12-01T00:13:40Z, same declared scope (`uv run --frozen pytest -n0 tests/test_approve_workflow.py tests/test_stage_registry.py tests/test_plan_stages.py`). |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `run` is a short driver sequencing the five named phases, holding no validation detail | ✅ 59 lines; body calls `_phase_preflight` → `_phase_lock` → `_phase_plan` → `_phase_execute` → `_phase_record` and owns only the `_Stop` returns and the lock `finally`. |
| Each extracted phase carries its own docstring and stays within ~60 lines | ✅ Measured with the roadmap's ast snippet: `_phase_preflight` 49, `_phase_lock` 24, `_phase_plan` 60, `_phase_execute` 61, `_phase_record` 6 lines; `_print_dry_run_preview` (preview helper) 62 and `_run_planned_stages` 41. All within ~60 apart from `_phase_execute` at 61 (one line over the nominal budget, inside the "~60" allowance — no behaviour was changed to chase a line). |
| `run`'s public signature and `GATE`/`STAGE`/`PROMPT`/`AGENT` are byte-identical to `main` | ✅ `git show main:aidw/workflows/approve.py` comparison: the keyword-only signature and `GATE="approve-followups"`, `STAGE="approve-review-followups"`, `PROMPT="approve-review-followups.md"`, `AGENT="review-approver"` are unchanged. |
| `run_stage`/`decide` remain module-global names called unqualified (the monkeypatch seam) | ✅ `grep -nE "(run_stage|decide)\(" aidw/workflows/approve.py` shows only unqualified `run_stage(` (lines 409, 515) and `decide(` (line 455); no `runner.`/`gates.` qualification or import alias. |
| `_planned_stage` and `_selection_summary` kept as-is | ✅ Both functions retain their bodies and are re-invoked by the dry-run preview and the execute path; A1's `github.verify_approvals` attachment stays inside `_planned_stage`. |
| Exit-code and refusal precedence preserved; terminal state/gate saved before return | ✅ Covered by `tests/test_approve_workflow.py` (22 tests) and the 180-test focused gate above, which pass unrebaselined (existing assertions unchanged). |
| No other workflow's `run()` body touched | ✅ `git diff --stat main...HEAD` and `git diff --stat` name only `aidw/workflows/approve.py`, `tests/test_approve_workflow.py` and the committed task prompt. |
| No `design.md` change and no new §17 row | ✅ `design.md` is not in the diff; Z23 already authorises this decomposition. |

---

## Deviations observed during recording

- **The suite and focused gates are cited from `aidw gate`, not re-run here** — the full suite was recorded by stage `test` against tree `3ceb65a7a99c` with the same declared `--ignore` scope, and `aidw gate run` confirmed reuse on this tree. Re-running would have produced a second, unreviewed result for identical content.
- **`_phase_execute` measures 61 lines, not ≤60** — the task allows "~60 lines"; the phase was left as the implementation wrote it because the record stage does not change code and the overage is within the stated tolerance. `_print_dry_run_preview` is a formatting helper rather than one of the five named phases and measures 62.
- **The test file gained three tests rather than staying byte-identical** — the task required the existing tests to stay green *unrebaselined*; no existing test body or assertion changed, and the added cases (missing-`gh` exit 4 with no run state, dry-run without `gh`, and the saved terminal status/gate per exit) are extra coverage. The record stage made no test change.
- **The roadmap's "249 lines, complexity 48" figure is stale** — the prompt pinned this to pre-M1.4 `run` at ~212 lines; the ast snippet was used for shape proof, not to chase the stale count.
- **No lint command exists** — `AGENTS.md` names the five gate commands and the repo configures no linter, so the template's lint expectation is recorded as `unverified` with that reason.

---

## Non-Goals (NOT implemented)

- ❌ M1.6 (`review.run`) and M1.7–M1.9 (`implement`/`fix`/`prompt`) — no other `run()` body touched (task prompt).
- ❌ No re-implementation of `plan_stages`/`run_stage` grouping logic, `_planned_stage`'s postcondition attachment, or `_selection_summary` — code moved into phases, behaviour unchanged (Z23).
- ❌ No change to `run`'s signature or the `GATE`/`STAGE`/`PROMPT`/`AGENT` constants (task prompt).
- ❌ No new checker, status vocabulary, config key, `when=` token, `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry or CI gate; no `design.md` change; no test re-baselining (task prompt).
- ❌ No commit, push or pull request from this stage — the `/pr` stage owns delivery.
