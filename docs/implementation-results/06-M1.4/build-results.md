# Build Results — M1.4: Extract the shared workflow preflight into one helper

**Branch:** `06-M1.4`
**Date:** 2026-11-30
**Spec:** design.md §8 (workflow specifications and the exit-code contract), design.md §12.1 (the resolved target config), design.md §17 Z23(b) (the authorising decision)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Replace the preflight ladder copy-pasted across the five workflow orchestrators with one pure shared helper, so every workflow refuses with the same exit codes and stderr bytes and the five copies can never drift apart.

| Decision | Why it matters |
|----------|---------------|
| One function + one dataclass (`run_preflight`, `PreflightResult`) in the new `aidw/workflows/preflight.py`, which never prints, exits or writes run state | The caller owns `print(refusal[1], file=sys.stderr); return refusal[0]`, so the helper is pure and each workflow's refusal contract stays visible at its call site (Z23(b)). |
| Re-enterable ladder via `stop_after`/`resume` | `prompt` splits the ladder around its base-branch/predecessor/spec-gap/fetch block (stale base must stay exit 4 before a bad agent config's exit 2) and `implement` splits it around `validate_parallel_groups` (config → groups → stage-list). Neither refusal order moves. |
| `warnings_hook: (warnings, agents) -> warnings` applied between `load_all` and the errors-or-strict check | Fix's filter-then-rotation-append and review's `force_model` filter stay in their workflows while the ladder stays in the helper; an ordinary strict run keeps every warning. |
| `overrides=ConfigOverrides(...)` parameter on the config rung | `aidw prompt`'s `--max-revisions` (design §12/H8) still reaches `resolve_workflow_config`; a uniform call shape would silently drop the CLI flag and change the revision-loop plan. |
| `load_all` keeps `override_dir=agent_configs_override(resolved, repo_root)` | E4.6's declared `paths.agent_configs_dir` shadow-by-id stays part of the ladder, not an optional argument; unset still passes `None` (toolkit defaults). |
| `validate_parallel_groups`, `validate_paths`, worktree `load_all` reloads and gh/PR checks stay in their workflows | They differ per workflow and belong to the later decomposition tasks M1.5–M1.9, not to M1.4 (task prompt non-goals). |

**Where it fits in the roadmap:** Phase 06 (orchestrator decomposition), task M1.4. It follows M1.1–M1.3 (the layering fix and the test-module splits) and is the prerequisite for M1.5–M1.9, which replace each `run()` body with named phase functions that call this helper instead of inlining the ladder.

**Scope:** A production plus test diff: the new helper module, all five `aidw/workflows/*.py` call sites re-routed, two harness modules extending their `load_all` fakes to the helper's control-root rung, and the preflight suites plus a new `tests/test_preflight.py`. It deliberately stops short of restructuring any `run()` body beyond replacing its inlined ladder, moving any workflow-specific check into the helper, re-baselining a refusal test, or adding any checker, config key, prompt/script inventory entry, CI gate or `design.md` change.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/workflows/preflight.py` | Created | The shared ladder: `PreflightResult` (resolved config, stage-list entry, agents, `(exit code, stderr)` refusal, last rung run) and `run_preflight` with `stop_after`/`resume`, `overrides` and `warnings_hook`; module docstring cites design §8. |
| `tests/test_preflight.py` | Created | Executable specification of the helper: four refusal rungs in code order, caller-owned refusal contract, re-entrancy, purity, and the `paths.agent_configs_dir` shadow-by-id case (20 tests). |
| `aidw/workflows/prompt.py` | Modified | Two call sites preserved: config + stage-list prefix before `validate_paths`, then resume after the stale-base/predecessor/spec-gap/fetch block for `load_all` + declared stages; passes its `--max-revisions` override. |
| `aidw/workflows/implement.py` | Modified | Ladder split around E4.4 `validate_parallel_groups`: prefix through the config refusal, the groups check, then resume through stage list → agents → declared settings. |
| `aidw/workflows/review.py` | Modified | Calls the helper once, passing its `force_model` warning filter through `warnings_hook`; keeps its gh/PR checks. |
| `aidw/workflows/fix.py` | Modified | Calls the helper with `warnings_hook` doing `_filter_force_model` then the reviewer-rotation append, preserving the `--force-model` exemption. |
| `aidw/workflows/approve.py` | Modified | Calls the helper once for the ladder; keeps its gh/PR checks. |
| `tests/implement_workflow_harness.py` | Modified | `_patch_load_all` helper installs the fake `load_all` on both `aidw.workflows.preflight` and the workflow, since the control-root rung moved. |
| `tests/fix_workflow_harness.py` | Modified | Same shared `_patch_load_all` treatment for fix's two agent-load sites. |
| `tests/test_implement_workflow_preflight.py` | Modified | `load_all` fakes retargeted; new tests pin config → parallel-group → stage-list refusal order across the split call. |
| `tests/test_prompt_workflow_preflight.py` | Modified | Fake `load_all` retargeted; new test pins stale-base exit 4 before a bad agent config's exit 2 across the two call sites. |
| `tests/test_prompt_workflow_identity.py` | Modified | Invalid-agent-config fake applied to both the helper and the workflow's worktree reload. |
| `tests/test_review_workflow.py` | Modified | Fake `load_all` extended to the helper's control-root rung. |
| `tests/test_fix_workflow_preflight.py` | Modified | Fake `load_all` routed through the harness `_patch_load_all`. |
| `tests/test_approve_workflow.py` | Modified | Fake `load_all` extended to the helper's single control-root call. |
| `tests/test_target_config.py` | Modified | Import-direction assertion now checks `aidw.workflows.preflight.run_preflight` reaches `target_config.resolve_workflow_config`, and that `prompt.run_preflight` is the shared helper. |

---

## Verification Results

### Top-level verification

All gate commands were run through `aidw gate run <key> -- <command>` with the same declared scope
as the earlier stages of this run:
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`.
`aidw gate` stamped every freshly run gate against tree `8e825b6e5629`.

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 0.60ms`) — gate `install`, tree `8e825b6e5629`, stage `record-implementation-results`, 2026-11-30T22:11:47Z |
| Build | `uv build --out-dir <mktemp -d>` | ✅ Pass (`Successfully built aidt-1.6.1.tar.gz` and `aidt-1.6.1-py3-none-any.whl`) — gate `build`, tree `8e825b6e5629`, stage `record-implementation-results`, 2026-11-30T22:11:52Z |
| Test | `uv run --frozen pytest` | ✅ Pass (`2678 passed in 60.01s`) — **cited from `aidw gate`**: key `suite`, tree `8e825b6e5629`, stage `test`, recorded 2026-11-30T22:09:32Z, same declared scope. Re-asking for the gate on this tree printed `reused: gate 'suite' passed …`, i.e. the recorded outcome is this run's own observation of this identical content. |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`25 checks: 0 failed, 2 warning(s)`) — gate `doctor`, tree `8e825b6e5629`, stage `record-implementation-results`, 2026-11-30T22:11:55Z |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) — gate `prompts-check`, tree `8e825b6e5629`, stage `record-implementation-results`, 2026-11-30T22:11:56Z |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass (`11 agent config(s): 0 error(s), 0 warning(s)`) — gate `agents-validate`, tree `8e825b6e5629`, stage `record-implementation-results`, 2026-11-30T22:11:56Z |
| Whitespace | `git diff --check` | ✅ Pass (exit 0, no output) |
| Lint | — | **unverified** — this repo configures no linter, formatter or type-checker (`AGENTS.md` "Gates — run exactly these, and only these"); there is no lint command to run. |

### `uv run --frozen pytest` (full suite)

Every row below is derived from the single full-suite invocation whose outcome is cited above, or
from read-only `--collect-only` collection (which runs no test). No suite was re-run to obtain a
count.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite (`testpaths`: `tests/` + `prompts/scripts/review-followup/tests`) | 2678 | ✅ Pass (`2678 passed in 60.01s`, cited from gate `suite`, tree `8e825b6e5629`, stage `test`, 2026-11-30T22:09:32Z) |
| `tests/test_preflight.py` (new helper specification) | 20 | ✅ Pass — collected 20 with `--collect-only -q`; all ran inside the full-suite invocation above. |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| Helper exists with one function + one dataclass, a module docstring citing design §8, and no `print`/`sys.exit`/run-state write | ✅ `aidw/workflows/preflight.py` defines `run_preflight` and `PreflightResult` only; docstring cites §8/§12.1/Z23(b); no `print`/`sys.exit`/state write in the module. |
| All five workflows call the helper and no longer inline `resolve_workflow_config` / `validate_stage_list` / `declared_stage_issues` | ✅ `grep -nE "resolve_workflow_config|validate_stage_list|declared_stage_issues" aidw/workflows/{prompt,implement,review,fix,approve}.py` returns only two docstring mentions in `prompt.py` (lines 104, 2408); no inline call remains. `run_preflight` imports/ calls are in all five. |
| Per-workflow refusal byte-identity, unrebaselined | ✅ The existing prompt/implement/fix/review/approve preflight and refusal tests pass in the full suite without exit-code or stderr re-baselining. |
| Order preservation — prompt stale base (exit 4) before bad agent config (exit 2) | ✅ `tests/test_prompt_workflow_preflight.py::test_a_stale_base_refuses_before_a_bad_agent_config` passes in the full suite. |
| Order preservation — implement config → parallel groups → stage list | ✅ `tests/test_implement_workflow_preflight.py::test_a_config_error_refuses_before_a_bad_parallel_group` and `::test_a_bad_parallel_group_refuses_before_a_bad_stage_list` pass in the full suite. |
| Purity and E4.6 shadow-by-id | ✅ `tests/test_preflight.py` proves the same arguments/stub layout return an identical result twice, write nothing under the toolkit `runs/` tree, and show the declared `paths.agent_configs_dir` shadowing a toolkit agent by id. |
| No `design.md` change | ✅ `design.md` is not in the diff; Z23(b) already records this extraction. |

---

## Deviations observed during recording

- **The suite is cited from `aidw gate`, not re-run here** — it was recorded by stage `test` against
  tree `8e825b6e5629` with the same declared `--ignore` scope, and `aidw gate run` confirmed reuse
  on this tree. Re-running would have produced a second, unreviewed result for identical content.
- **No lint command exists** — `AGENTS.md` names the five gate commands and the repo configures no
  linter, so the template's lint expectation is recorded as `unverified` with that reason.

---

## Non-Goals (NOT implemented)

- ❌ M1.5 (`approve.run`) and M1.6–M1.9 (the other `run()` decompositions) — no `run()` body restructured beyond replacing its inlined ladder with a helper call (task prompt).
- ❌ No workflow-specific check moved into the helper — path validation, base branch, worktree, resume, gh/PR and parallel-group checks stay where they are (task prompt).
- ❌ No refusal test's exit code or stderr text re-baselined (task prompt).
- ❌ No new checker, status vocabulary, config key, `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry or CI gate (task prompt).
- ❌ No `design.md` change and no new §17 decision row — Z23(b) already authorises this extraction (task prompt).
- ❌ No commit, push or pull request from this stage — the `/pr` stage owns delivery.
