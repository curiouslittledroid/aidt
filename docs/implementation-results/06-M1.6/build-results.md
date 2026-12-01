# Build Results — M1.6: Decompose `review.run` into named phases

**Branch:** `06-M1.6`
**Date:** 2026-12-01
**Spec:** design.md §8.3 (`aidw review --pr <n>` — the R1→R2 pipeline, PR-head worktree preflight (K1), the fail-closed verdict/findings ladder, the R2 read-only publish postcondition, `pr.followups_published` on both success exits, output artifacts), design.md §4 (architecture and the plan → render → run → record data flow), design.md §17 Z23 (the authorising decomposition decision)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Reduce `aidw/workflows/review.py:run` from one ~422-line body to a 59-line driver that sequences named module-level phases — preflight, lock, plan, dry run, review, publish — with no change to the public signature, the module constants, the exit codes, the fail-closed verdict ladder, the dry-run output or the recorded state, applying the M1.5 phase-pipeline idiom to the first orchestrator after the pilot.

| Decision | Why it matters |
|----------|---------------|
| Phases return a small frozen result (`_Preflight`, `_Locked`, `_Planned`, `_Reviewed`) or an early-exit marker (`_Stop(code)`), following M1.5 | Z23(a) asks for a small result or an early-exit marker; each phase owns its refusal text/code and exit-owned writes, while `run` owns only sequencing and the return decision. |
| `run` wraps every post-lock phase (plan, dry run, review, publish) in `try/finally: locked.run_lock.release()` | A refusal or a `_Stop` from any post-lock phase still releases the per-worktree lock (E2.7), so a BLOCKED/FAILED exit cannot deadlock the next run. |
| `run_stage` and `load_all` stay module-global names called unqualified inside the phases | `tests/test_review_workflow.py` monkeypatches `review_workflow.run_stage` and `review_workflow.load_all`; a qualified or aliased call would silently run a real stage or read real config in tests. |
| R1/R2 are located **by id** via `_index_of`, and R2's `verify` postcondition is attached in the plan phase | Repo-added stages run in declared order around R1/R2 without the verify (E4.5b), and a publisher that publishes nothing fails the stage rather than being recorded as published. |
| The fail-closed verdict ladder is extracted to `_verdict_decision` in its exact original order | Precedence is load-bearing (§8.3, I2): empty-out → 1 `FAILED` (handled in `_phase_review`), ambiguous → 3, Blocked → 3, no parsed findings + not Approve → 3, Approve-no-findings → 0 with `followups_published=False`, manifest `problems` → 3; only the two success exits write `followups_published`. |
| `run_spec` is hoisted to module-level `_run_spec`, shared by the review and publish phases | The repo-added stages keep one failure contract (stage error, `state.status = FAILED`, exit 1) while `R1`/`R2` keep their own handling because their records are read. |

**Where it fits in the roadmap:** Phase 06 (orchestrator decomposition), task M1.6. It follows M1.1–M1.5 (the layering fix, the test-module splits, the shared preflight helper and the M1.5 `approve.run` pilot) and reuses the pilot's `_Stop` + frozen-result-dataclass shape. It is the first of M1.7–M1.9 (`implement.run`, `fix.run`, `prompt.run`) to copy it; M1.4's `run_preflight` is called unchanged by `_phase_preflight`.

**Scope:** A production-plus-test diff to `aidw/workflows/review.py` and `tests/test_review_workflow.py`, plus the committed task prompt. It deliberately stops short of changing `run`'s signature, the `R1`/`R2`/`MANIFEST_REL`/`PR_FOLLOWUPS` constants, any exit code, stdout/stderr byte, dry-run plan, verdict precedence or `state.json`/`run.log` shape; it does not re-implement `plan_stages`/`run_stage` grouping, `_index_of`, `_read_out`, `_write_artifacts` or R2's verify attachment; it touches no other workflow's `run()`; and it adds no checker, status vocabulary, config key, `when=` token, prompt/script inventory entry, CI gate or `design.md` row.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/task-prompts/06-M1.6-prompt.md` | Created | The committed task prompt (spec references, requirements, traps, non-goals, deliverables and tests) for this task. |
| `aidw/workflows/review.py` | Modified | `run` becomes a 59-line driver over `_phase_preflight`, `_phase_lock`, `_phase_plan`, `_phase_dry_run`, `_phase_review` and `_phase_publish`; adds the `_Stop`/`_Preflight`/`_Locked`/`_Planned`/`_Reviewed` result types plus `_locate_worktree`, `_new_run_record`, `_verdict_decision`, `_run_spec` and the `_author_warning_hook`/`_filter_author_warnings` helpers; signature and module constants unchanged. |
| `tests/test_review_workflow.py` | Modified | Adds coverage for the driver signature and six-phase line/docstring budgets, `--force-model` filtering at both preflight rungs, missing-`gh` exit 4 with no run state, ambiguous/request-changes-no-findings exit 3 without a follow-up key, core-stage failure exit 1, and the lock released on the ambiguous/empty exit paths; existing test bodies and assertions are unchanged. |

---

## Verification Results

### Top-level verification

All gate commands were run through `aidw gate run <key> -- <command>` with the run's declared scope:
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`.

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 0.46ms`) — gate `install`, tree `656859fb5c74`, stage `record-implementation-results`, 2026-12-01T01:58:29Z |
| Build | `uv build --out-dir <mktemp -d>` | ✅ Pass (`Successfully built aidt-1.6.1.tar.gz` and `aidt-1.6.1-py3-none-any.whl`) — gate `build`, tree `656859fb5c74`, stage `record-implementation-results`, 2026-12-01T01:58:32Z |
| Test | `uv run --frozen pytest` | ✅ Pass (`2693 passed in 46.51s`) — **cited from `aidw gate`**: key `suite`, tree `656859fb5c74`, stage `test`, recorded 2026-12-01T01:56:44Z, same declared scope. Re-asking for the gate on this tree printed `reused: gate 'suite' passed …`, i.e. this run's own recorded observation of this identical content. |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`25 checks: 0 failed, 2 warning(s)`) — gate `doctor`, tree `656859fb5c74`, stage `record-implementation-results`, 2026-12-01T01:58:39Z |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) — gate `prompts-check`, tree `656859fb5c74`, stage `record-implementation-results`, 2026-12-01T01:58:39Z |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass (`11 agent config(s): 0 error(s), 0 warning(s)`) — gate `agents-validate`, tree `656859fb5c74`, stage `record-implementation-results`, 2026-12-01T01:58:39Z |
| Whitespace | `git diff --check` | ✅ Pass (exit 0, no output) |
| Lint | — | **unverified** — this repo configures no linter, formatter or type-checker (`AGENTS.md` "Gates — run exactly these, and only these"); there is no lint command to run. |

### `uv run --frozen pytest` (full suite)

Every row below is derived from the single full-suite invocation cited above, or from read-only
`--collect-only` collection (which runs no test). No suite was re-run to obtain a count.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite (`testpaths`: `tests/` + `prompts/scripts/review-followup/tests`) | 2693 | ✅ Pass (`2693 passed in 46.51s`, cited from gate `suite`, tree `656859fb5c74`, stage `test`, 2026-12-01T01:56:44Z) |
| `tests/test_review_workflow.py` | 36 | ✅ Pass — collected 36 with `--collect-only -q`; all ran inside the full-suite invocation above. |
| `tests/test_stage_registry.py` | 100 | ✅ Pass — collected 100 with `--collect-only -q`; all ran inside the full-suite invocation above. |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `run` is a short driver sequencing the six named phases, holding no validation detail | ✅ 59 lines; body calls `_phase_preflight` → `_phase_lock` → `_phase_plan` → `_phase_dry_run`/`_phase_review` → `_phase_publish` and owns only the `_Stop` returns and the lock `finally`. |
| Each extracted phase carries its own docstring and stays within ~80 lines | ✅ Measured with the roadmap's ast snippet: `_phase_preflight` 80, `_phase_lock` 20, `_phase_plan` 70, `_phase_dry_run` 38, `_phase_review` 60, `_phase_publish` 71; every phase has a docstring. Helpers: `_locate_worktree` 69, `_new_run_record` 46, `_verdict_decision` 61, `_run_spec` 26. |
| `run`'s public signature and `R1`/`R2`/`MANIFEST_REL`/`PR_FOLLOWUPS` are byte-identical to `main` | ✅ Asserted by `test_review_driver_contract_and_phase_shape` (`R1="code-review"`, `R2="review-findings-to-github"`, `MANIFEST_REL="artifacts/review-manifest.json"`, `PR_FOLLOWUPS="followups_published"`, keyword-only signature with `approve_all` retained). |
| `run_stage`/`load_all` remain module-global names called unqualified (the monkeypatch seam) | ✅ `grep -nE "(run_stage|load_all)\(" aidw/workflows/review.py` shows only unqualified `load_all(` (line 406) and `run_stage(` (lines 581, 621, 747, 812); no `runner.`/`config.` qualification or import alias. |
| Exit-code and refusal precedence preserved | ✅ Covered by `tests/test_review_workflow.py` (36 tests) and `tests/test_stage_registry.py` (100 tests), both inside the full-suite invocation, with existing assertions unchanged. |
| No other workflow's `run()` body touched | ✅ The working-tree diff and `main...HEAD` name only `aidw/workflows/review.py`, `tests/test_review_workflow.py` and the committed task prompt. |
| No `design.md` change and no new §17 row | ✅ `design.md` is not in the diff; Z23 already authorises this decomposition. |

---

## Deviations observed during recording

- **The suite is cited from `aidw gate`, not re-run here** — the full suite was recorded by stage `test` against tree `656859fb5c74` with the same declared `--ignore` scope, and `aidw gate run` confirmed reuse on this tree. Re-running would have produced a second, unreviewed result for identical content.
- **The working tree carried uncommitted implementation changes** — `aidw/workflows/review.py` and `tests/test_review_workflow.py` are modified but uncommitted at record time; the gate's tree `656859fb5c74` covers that working-tree content, not only the committed prompt. The record stage changed nothing in either file.
- **No lint command exists** — `AGENTS.md` names the five gate commands and the repo configures no linter, so the template's lint expectation is recorded as `unverified` with that reason.
- **The roadmap's "458 lines, complexity 88" figure is stale** — the prompt pinned this to pre-M1.4 `run` at ~422 lines; the ast snippet was used for shape proof, not to chase the stale count.

---

## Non-Goals (NOT implemented)

- ❌ M1.7 (`implement.run`), M1.8 (`fix.run`) and M1.9 (`prompt.run`) — no other `aidw/workflows/*.py` `run()` body touched (task prompt).
- ❌ No re-implementation of `plan_stages`/`run_stage` grouping, `_index_of`, `_read_out`, `_write_artifacts` or R2's verify attachment — code moved into phases, behaviour unchanged (Z23).
- ❌ No change to `run`'s signature, the `R1`/`R2`/`MANIFEST_REL`/`PR_FOLLOWUPS` constants, or the `aidw.workflows.implement.worktree_add_command` import (task prompt).
- ❌ No new checker, status vocabulary, config key, `when=` token, `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry or CI gate; no `design.md` change; no test re-baselining (task prompt).
- ❌ No commit, push or pull request from this stage — the `/pr` stage owns delivery.
