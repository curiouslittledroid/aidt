# Build Results — M1.2: Split `tests/test_prompt_workflow.py` by area

**Branch:** `06-M1.2`
**Date:** 2026-11-30
**Spec:** design.md §15 (Testing strategy for AIDT), design.md §17 (Z23 — this task implements part (c) of the recorded decision), `docs/tasks/06 - Orchestrator decomposition.md` (entry M1.2)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Relocate every test in the 9,619-line `tests/test_prompt_workflow.py` into nine
`tests/test_prompt_workflow_*.py` modules grouped by area, with the cross-area helpers hoisted
once to a new non-collected `tests/prompt_workflow_harness.py`, so M1.4–M1.9 extend organised
files instead of one monolith.

| Decision | Why it matters |
|----------|---------------|
| Nine modules, one per area/cluster, named `tests/test_prompt_workflow_*.py` | The five roadmap Notes areas plus the four clusters they do not name (resume/`--from-prompt`, L4.3 budget & L5.1–L5.3 conciseness, G11 spec-gap review, G12/G13 cited-spec resolution) each get one home. The `test_prompt_*` prefix was already taken by six unrelated files, so the names are namespaced one level deeper and every count is scoped to the split set only. |
| Cross-area helpers hoisted to `tests/prompt_workflow_harness.py`, not `conftest.py` | They take per-test runtime arguments (`tmp_path`, `monkeypatch`) and `_fake_stages` returns a tuple, so fixture conversion would rewrite test bodies (forbidden by Z23(c)). Two `conftest.py` modules are also collected under one top-level module name, so `from conftest import …` would bind whichever imported last. |
| Area-local helpers stay in their module | Helpers used by exactly one cluster (`_l51_*`, `_l52_*`, `_run_l53_case`, `_spec_*`, `_tree_snapshot`, `_synthesized_*`, `_x21_*`, …) are not cross-area duplication and stay with their tests, body unchanged. |
| Relocation only — no test body, name, parametrize decoration or in-test comment edited | M1.4–M1.9 argue behaviour preservation from byte-identical bodies; the 259 test functions are byte-identical to the monolith, and all 59 module-level non-test helpers are byte-identical too. |
| `RUN_LABEL = "pytest"` moves with the helpers and the conftest comment is re-pointed | `conftest.py`'s session `_clean_test_runs` fixture deletes `runs/*-pytest-*`; a drifting label would silently stop the guard and leak stale run state (AGENTS.md conftest guard). |

**Where it fits in the roadmap:** Epic M1 (Orchestrator decomposition,
`06 - Orchestrator decomposition.md`), second task after M1.1. It is pure test reorganisation and
must land before M1.4 so the production tasks extend organised files; M1.4 and M1.9 name the
split modules as their test surface, and M1.3 repeats the same split for
`tests/test_implement_workflow.py` / `tests/test_fix_workflow.py` using the conventions
established here. No follow-on task imports `tests/prompt_workflow_harness.py`.

**Scope:** Creates nine test modules and one shared helper module, deletes the monolith, and
changes `tests/conftest.py` only to re-point the `TEST_RUN_LABEL` comment. The collected test
count is identical before and after (304) and no test was added, dropped, renamed or merged. It
deliberately stops short of any test-body edit, any `aidw/*` production change, the M1.3 splits,
any phase extraction or `run()` restructuring, and any `design.md` edit (Z23 already records the
split as part (c) of one decision).

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `tests/prompt_workflow_harness.py` | Created | Single hoisted-helper home: `RUN_LABEL`, the `TASK_REVIEW_*`/`ROADMAP_*`/`*_EVIDENCE_FIXTURE`/`READ_PATH_FILES`/`_STATE_DIR_SUFFIX` constants and the cross-area helpers (`_init_repo`, `_make_control_repo`, `_patch_prompt_repo`, `_fake_stages`, `_roots`, `_runs_root`, `_run_prompt`, `_evidence_*`, …), each moved byte-identically. |
| `tests/test_prompt_workflow_identity.py` | Created | Area (a): run identity / worktree / branch derivation (12 test functions). |
| `tests/test_prompt_workflow_preflight.py` | Created | Area (b): base branch, origin fetch, incomplete prerequisites, path resolution, blocked report (47 test functions). |
| `tests/test_prompt_workflow_rendering.py` | Created | Area (c): author/reviewer/fixer prompt and context rendering, gate block, conventions injection (15 test functions). |
| `tests/test_prompt_workflow_evidence.py` | Created | Area (d): evidence bundle and fix-stage snapshots (16 test functions). |
| `tests/test_prompt_workflow_revision_loop.py` | Created | Area (e): review/fix revision loop — verdicts, delta briefs, terminal review (44 test functions). |
| `tests/test_prompt_workflow_resume.py` | Created | Cluster beyond the Notes' five: resume and `--from-prompt` (51 test functions). |
| `tests/test_prompt_workflow_budget.py` | Created | Cluster beyond the Notes' five: L4.3 revision budget plus L5.1–L5.3 conciseness tests (28 test functions). |
| `tests/test_prompt_workflow_spec_gap.py` | Created | Cluster beyond the Notes' five: G11 spec-gap review (11 test functions). |
| `tests/test_prompt_workflow_cited_specs.py` | Created | Cluster beyond the Notes' five: G12/G13 cited-spec resolution (35 test functions). |
| `tests/conftest.py` | Modified | Re-points the `"Must match ``RUN_LABEL`` in …"` comment from `tests/test_prompt_workflow.py` to `tests/prompt_workflow_harness.py`; `TEST_RUN_LABEL = "pytest"` unchanged. |
| `tests/test_prompt_workflow.py` | Removed | The 9,619-line monolith, removed once every test lived in a named module. |
| `docs/task-prompts/06-M1.2-prompt.md` | Created | Task prompt, committed earlier on this branch. |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 0.46ms`) — gate `install`, tree `176a7b1f339d`, stage `record-implementation-results`, 2026-11-30T20:49:50Z |
| Build | _n/a_ | This repo's gate list (AGENTS.md, "Gates — run exactly these, and only these") defines no build command; none was run. |
| Test | `uv run --frozen pytest` | ✅ Pass (`2655 passed in 49.90s`) — cited from reusable gate `suite`, tree `176a7b1f339d`, stage `test`, 2026-11-30T20:47:20Z (`reused: … passed for tree 176a7b1f339d`) |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`25 checks: 0 failed, 2 warning(s)` — the two warnings are the dirty working tree and the absent `.mcp.json`) — gate `doctor`, tree `176a7b1f339d`, stage `record-implementation-results`, 2026-11-30T20:49:56Z |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass (`11 agent config(s): 0 error(s), 0 warning(s)`) — gate `agents`, tree `176a7b1f339d`, stage `record-implementation-results`, 2026-11-30T20:49:58Z |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) — gate `prompts`, tree `176a7b1f339d`, stage `record-implementation-results`, 2026-11-30T20:50:01Z |
| Whitespace | `git diff --check` | ✅ Pass (no output, exit 0) |

All gate invocations used the same declared scope:
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`.

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite (`testpaths`: `tests/` plus `prompts/scripts/review-followup/tests`) | 2655 | ✅ Pass (`2655 passed in 49.90s`, gate `suite`, tree `176a7b1f339d`, stage `test`) |
| Split set `tests/test_prompt_workflow_*.py` | 304 collected | ✅ Included in the full suite above; the set also passed as a serial run (`304 passed in 104.85s (0:01:44)`, gate `smoke`, tree `176a7b1f339d`, stage `test`, 2026-11-30T20:46:02Z). Not re-run by this stage. |

Per-module collected counts of the split set (from `uv run --frozen pytest --collect-only -q tests/test_prompt_workflow_*.py`):
budget 31, cited_specs 35, evidence 17, identity 15, preflight 59, rendering 15, resume 71,
revision_loop 47, spec_gap 14 — **304 total**.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| Same collected count, before vs after | ✅ 304 before, 304 after. *Before* was measured by exporting `git archive HEAD` to a `mktemp -d` checkout (the monolith is deleted in the worktree) and running `uv run --frozen pytest --collect-only -q tests/test_prompt_workflow.py` → `tests/test_prompt_workflow.py: 304`. *After* is the split-set glob above → 304. |
| Body identity of every test function | ✅ AST comparison of `git show HEAD:tests/test_prompt_workflow.py` against the nine new modules: 259 test functions before, 259 after, 0 missing, 0 extra, 0 duplicated names, **0 bodies differing** (byte-identical source segments). |
| Helper non-duplication | ✅ The monolith's 59 module-level non-test helpers/constants are accounted for exactly once: 22 hoisted to `tests/prompt_workflow_harness.py`, 37 area-local, all 59 byte-identical to the old definitions. `_roots`, `_runs_root`, `_patch_prompt_repo`, `_fake_stages`, `_make_control_repo`, `_init_repo`, `RUN_LABEL`, `READ_PATH_FILES` are each defined once inside the split set (the same-named helpers in `test_fix_workflow.py`, `test_implement_workflow.py` etc. are pre-existing, unrelated modules left untouched by M1.3). |
| No `from conftest import` in the split set or the harness | ✅ `grep -rn "from conftest import"` over the ten new files returns no match (exit 1); each module imports the hoisted helpers from `prompt_workflow_harness`. |
| `RUN_LABEL` / `TEST_RUN_LABEL` in lock-step | ✅ `tests/prompt_workflow_harness.py:29` `RUN_LABEL = "pytest"`; `tests/conftest.py:45` `TEST_RUN_LABEL = "pytest"`; the conftest comment now names `tests/prompt_workflow_harness.py`. |
| Monolith removed, diff is `tests/`-only | ✅ `git status --short --untracked-files=all` lists only `tests/` paths plus this results document; `git diff --stat main -- aidw design.md docs/` shows only `docs/task-prompts/06-M1.2-prompt.md` (the prompt committed earlier on the branch), so no `aidw/*`, `design.md` or other doc change. |
| No `design.md` change | ✅ No `design.md` modification; Z23's part (c) already records the split. |

---

## Deviations observed during recording

- **The `suite` gate was reused, not re-run** — it was already recorded for the same tree
  `176a7b1f339d` by the `test` stage of this run at 2026-11-30T20:47:20Z inside the same declared
  scope, so `aidw gate run suite …` printed `reused: …` and exited 0. This document cites that
  observation with its origin rather than buying the same content twice.
- **The before-split count was measured from a `git archive HEAD` export in a temp directory** —
  the monolith no longer exists in the working tree, and reverting the change set is not
  permitted here. The export is the pre-split tree, so the count is a real observation of the
  monolith.
- **The Build row is not applicable** — the repo's conventions define five gates and none of them
  builds a distribution; no extra command was invented for the row.
- **The roadmap checkbox stays unticked** — the M1.2 entry in
  `docs/tasks/06 - Orchestrator decomposition.md` is still `- [ ]`; flipping it belongs to the
  `update-roadmap` stage (I7), not this one.

---

## Non-Goals (NOT implemented)

- ❌ M1.3 — splitting `tests/test_implement_workflow.py` and `tests/test_fix_workflow.py`; both
  files are untouched.
- ❌ M1.4–M1.9 — no preflight extraction, no phase function extracted, no `aidw/workflows/*.py`
  `run()` body touched, no production code restructured.
- ❌ No test-body edits — no assertion, fixture string, expected output or in-test docstring/
  comment was re-baselined, reworded or "improved".
- ❌ No new config key, checker, status vocabulary, CI gate, or `REQUIRED_PROMPTS`/
  `REQUIRED_SCRIPTS` entry.
- ❌ No `design.md` §17 row, no `docs/onboarding-overview.md` or other doc update — stale
  references to `tests/test_prompt_workflow.py` in docs are out of scope.
- ❌ No commit, push, or pull request — the `/pr` stage owns that.
