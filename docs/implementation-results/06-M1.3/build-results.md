# Build Results — M1.3: Split `tests/test_implement_workflow.py` and `tests/test_fix_workflow.py` by area

**Branch:** `06-M1.3`
**Date:** 2026-12-01
**Spec:** design.md §15 (testing strategy), design.md §17 Z23(c) (authorisation for this split)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Relocate every test out of the two monolithic `tests/` files into per-area modules
(with each file's shared helpers hoisted once into its own harness module), changing no test body
and no production code, so the decomposition tasks M1.4–M1.9 extend organised files.

| Decision | Why it matters |
|----------|---------------|
| Two separate harnesses, `tests/implement_workflow_harness.py` and `tests/fix_workflow_harness.py` | The two files are independent (roadmap Notes) and their lookalike helpers are not byte-identical (`_init_repo`, `_roots`, `_patch` differ in body/signature); merging them would change fixture semantics for one side. |
| Helpers stay plain functions in a non-collected module, never pytest fixtures and never `from conftest import` | They take runtime arguments (`_patch(monkeypatch)`, `_make_bare_with_control(tmp_path)`), so fixture conversion would rewrite test signatures; and two `conftest.py` modules collect under one top-level name. |
| Module names fixed to `tests/test_implement_workflow_*.py` / `tests/test_fix_workflow_*.py` | The prefixes were unused before the split, so the new names cannot collide, and the same-count comparison stays scoped to the split set instead of a broad `test_*` glob. |
| Relocation only — no reword, merge, rename or "cleanup" | Z23(c) makes body identity the behaviour-preservation argument M1.4–M1.9 depend on. |

**Where it fits in the roadmap:** Phase 06 (orchestrator decomposition), task M1.3. It follows
M1.2 (the same split for `tests/test_prompt_workflow.py`) and is the prerequisite for M1.4
(shared preflight extraction) and M1.5–M1.9 (decomposing each workflow's `run()` into phases),
which extend these organised modules. The roadmap entry remains unticked by this stage —
`/update-roadmap` owns that one-line flip.

**Scope:** A `tests/`-only diff: 17 new test modules, 2 new harness modules, and the deletion of
the two monoliths. It deliberately stops short of touching any `aidw/*` production file, any
assertion or expected output, and any documentation that still names the monolithic files
(`design.md` §17, `docs/onboarding-overview.md`), and it opens no new §17 decision row because
Z23(c) already records this split.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `tests/implement_workflow_harness.py` | Created | Single hoisted-helper home for the implement suite (`_roots`, `_patch`, `_Recorder`, `_VerdictStages`, …); not collected by pytest. |
| `tests/fix_workflow_harness.py` | Created | Single hoisted-helper home for the fix suite (`_FakeStages`, `_fix_layout`, `_select_*`, `_tick_records`, …); not collected by pytest. |
| `tests/test_implement_workflow_preflight.py` | Created | Preflight tests (27 collected). |
| `tests/test_implement_workflow_parallel.py` | Created | Group planning and parallel execution tests (11 collected). |
| `tests/test_implement_workflow_pr_and_tick.py` | Created | PR creation and roadmap tick tests (24 collected). |
| `tests/test_implement_workflow_post_pr.py` | Created | Post-PR stage tests (5 collected). |
| `tests/test_implement_workflow_resume.py` | Created | Resume tests (8 collected). |
| `tests/test_implement_workflow_test_verdict.py` | Created | `parse_test_verdict` tests (Q1.1) (9 collected). |
| `tests/test_implement_workflow_worktree_lock.py` | Created | Worktree-lock / concurrency tests (7 collected). |
| `tests/test_implement_workflow_stage_preflight.py` | Created | Stage-preflight and repo-added-stage refusal tests (14 collected). |
| `tests/test_implement_workflow_when_paths.py` | Created | `when_paths` gate-rule tests (15 collected). |
| `tests/test_implement_workflow_withholding.py` | Created | I3/I4 withholding/forcing block tests (Z26/X3.1) (12 collected). |
| `tests/test_fix_workflow_preflight.py` | Created | Preflight tests (19 collected). |
| `tests/test_fix_workflow_selection.py` | Created | Issue selection and batch tests (15 collected). |
| `tests/test_fix_workflow_revision_loop.py` | Created | Revision-loop tests (5 collected). |
| `tests/test_fix_workflow_commit_push_close.py` | Created | Post-loop commit-push-close tests (26 collected). |
| `tests/test_fix_workflow_roadmap_tick.py` | Created | Roadmap tick (I7) tests (16 collected). |
| `tests/test_fix_workflow_branch_pattern.py` | Created | Reverse-branch-pattern helper tests (4 collected). |
| `tests/test_fix_workflow_commit_decision.py` | Created | Commit-decision / green-rule / `is_test_stage` helper tests (7 collected). |
| `tests/test_implement_workflow.py` | Removed | Monolith replaced by the ten `tests/test_implement_workflow_*.py` modules. |
| `tests/test_fix_workflow.py` | Removed | Monolith replaced by the seven `tests/test_fix_workflow_*.py` modules. |

---

## Verification Results

### Top-level verification

All gate commands were run through `aidw gate run <key> -- <command>` with the same declared scope
as the earlier stages of this run:
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`.
`aidw gate` stamped every freshly run gate against tree `d9146484e404`.

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 0.46ms`) — gate `install`, tree `d9146484e404`, stage `record-implementation-results`, 2026-11-30T21:18:49Z |
| Build | `uv build --out-dir <mktemp -d>` | ✅ Pass (`Successfully built aidt-1.6.1.tar.gz` and `aidt-1.6.1-py3-none-any.whl`) — gate `build`, tree `d9146484e404`, stage `record-implementation-results`, 2026-11-30T21:19:04Z |
| Test | `uv run --frozen pytest` | ✅ Pass (`2655 passed in 58.34s`) — **cited from `aidw gate`**: key `suite`, tree `d9146484e404`, stage `impliment-task`, recorded 2026-11-30T21:14:29Z, same declared scope. Re-asking for the gate on this tree printed `reused: gate 'suite' passed …`, i.e. the recorded outcome is this run's own observation of this identical content. |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`25 checks: 0 failed, 2 warning(s)`) — gate `doctor`, tree `d9146484e404`, stage `record-implementation-results`, 2026-11-30T21:18:57Z |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) — gate `prompts-check`, tree `d9146484e404`, stage `record-implementation-results`, 2026-11-30T21:19:01Z |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass (`11 agent config(s): 0 error(s), 0 warning(s)`) — gate `agents-validate`, tree `d9146484e404`, stage `record-implementation-results`, 2026-11-30T21:19:01Z |
| Whitespace | `git diff --check` | ✅ Pass (exit 0, no output) |
| Lint | — | **unverified** — this repo configures no linter/formatter/type-checker (`AGENTS.md` "Gates — run exactly these, and only these"); there is no lint command to run. |

### `uv run --frozen pytest` (full suite)

Every row below is derived from the single full-suite invocation whose outcome is cited above, or
from `--collect-only` collection (which runs no test). No suite was re-run to obtain a count.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite (`testpaths`: `tests/` + `prompts/scripts/review-followup/tests`) | 2655 | ✅ Pass (`2655 passed in 58.34s`, cited from gate `suite`, tree `d9146484e404`, stage `impliment-task`, 2026-11-30T21:14:29Z) |
| Split set, `tests/test_implement_workflow_*.py` + `tests/test_fix_workflow_*.py` (17 modules) | 224 | ✅ Pass (`224 passed in 20.52s`) — **cited from `aidw gate`**: key `smoke`, tree `d9146484e404`, stage `impliment-task`, recorded 2026-11-30T21:12:00Z, same declared scope; re-asking for the gate on this tree printed `reused: gate 'smoke' passed …`. The 224 equals the 132 + 92 collection totals below. |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| Same collected count — implement: `git show HEAD:tests/test_implement_workflow.py` collected in a temp dir vs `uv run --frozen pytest --collect-only -q tests/test_implement_workflow_*.py` | ✅ 132 = 132 (`132 tests collected` before; 11 + 5 + 24 + 27 + 8 + 14 + 9 + 15 + 12 + 7 = 132 after) |
| Same collected count — fix: `git show HEAD:tests/test_fix_workflow.py` collected in a temp dir vs `uv run --frozen pytest --collect-only -q tests/test_fix_workflow_*.py` | ✅ 92 = 92 (`92 tests collected` before; 4 + 7 + 26 + 19 + 5 + 16 + 15 = 92 after) |
| No test added, dropped, merged or renamed | ✅ The per-file counts above sum to the same per-file totals; no test id was introduced or lost. Collection was read-only (`--collect-only`). |
| Split is `tests/`-only (no `aidw/*` production change) | ✅ `git diff HEAD --name-status` lists 21 paths, all under `tests/`. |
| No shared helper duplicated; two harnesses stay separate | ✅ `grep -rlE "^(def|class) <name>\b" tests/*.py`: `_Recorder` only in `tests/implement_workflow_harness.py`; `_fix_layout`, `_state_of`, `_tick_records` only in `tests/fix_workflow_harness.py`; `_roots`, `_runs_root` and `_patch` appear once per split set, i.e. in that file's own harness and in none of the new test modules. The two harnesses are distinct files. |
| Body identity (import block + helper relocation only) | ✅ AST comparison of each `def test_*` against `git show HEAD:tests/...`: implement 124 old / 124 new functions, fix 88 old / 88 new; no name missing or added, and **0** bodies differ. Only import blocks and the hoisted-helper location changed. |
| No `design.md` change | ✅ Not in the diff; Z23(c) already records this split. |

---

## Deviations observed during recording

- **The "before" collection counts are not on the branch any more** — both monoliths are deleted in
  the working tree, so the before-counts were reproduced read-only from `git show HEAD:tests/...`
  into a temporary directory (`--collect-only`, no test executed) rather than from files in the
  tree. Both monoliths are import-self-contained (no `tests.conftest` import), so the collection is
  sound; the results are recorded above.
- **The suite and split-set rows are cited from `aidw gate`, not re-run here** — both were recorded
  by stage `impliment-task` against tree `d9146484e404` with the same declared `--ignore` scope, and
  `aidw gate run` confirmed reuse on this tree. Re-running would have produced a second, unreviewed
  result for identical content.
- **No lint command exists** — `AGENTS.md` names the five gate commands and the repo configures no
  linter, so the template's lint expectation is recorded as `unverified` with that reason.

---

## Non-Goals (NOT implemented)

- ❌ M1.4–M1.9 (preflight extraction, orchestrator decomposition) — no phase function extracted, no
  `aidw/workflows/*.py` `run()` body touched, no production restructure (task prompt).
- ❌ No assertion, fixture string or expected output re-baselined, reworded or "improved" (task prompt; Z23(c)).
- ❌ No config key, checker, status vocabulary, CI gate, or `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry added (task prompt).
- ❌ No update to `design.md` §17, `docs/onboarding-overview.md`, or other docs still naming the
  monolithic files — stale references are out of scope, and no new §17 row was opened (task prompt).
- ❌ `tests/test_prompt_workflow_*.py` / `tests/prompt_workflow_harness.py` (M1.2's output) not
  reorganised or re-split (task prompt).
- ❌ No `tests/conftest.py` guard or `RUN_LABEL` change; both suites keep writing run state under
  `tmp_path` via `state_dir_override` (task prompt).
- ❌ No commit, push, or pull request from this stage — the `/pr` stage owns delivery.
