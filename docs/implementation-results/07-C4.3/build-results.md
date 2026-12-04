# Build Results — 07-C4.3: Add the worktree, PR and task-prompt discovery tokens

**Branch:** `07-C4.3`
**Date:** 2026-12-04
**Spec:** `docs/chain-contract.md` §4.1, §5.2, §5.4, §6, §10, §11; `design.md` §1.1, §8.6, §9.1, §17 (Z33, Z53)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Register chain `builtin` tokens and preconditions so a configured chain can resolve the task worktree, PR worktree, PR number, task prompt and `review_followups` from repo state, reproduce decision I2's "nothing to review means nothing to fix" behaviour, and fail closed on absent repo state.

**Key design decisions:**

| Decision | Why it matters |
|----------|---------------|
| One frozen `ChainContext(repo, aidt, workspace, inputs, dry_run)` replaces the old `(form, inputs)` resolver protocol (Z53 (a)) | Every family shares one signature; `dry_run` travels with the context so a resolver cannot make the `gh` call a plan promised not to make. |
| Every built-in derives the branch from `$input.phase`/`$input.task` via `implement.derive_branch_name`, and one `recorded_pr_number` is the only branch→PR derivation | One branch spelling; tokens stay atomic and never compose a `pr_number` token internally. |
| A chain declaring no `phase`/`task` or a malformed `repo.branch_pattern` resolves **unmet** (exit 4) instead of raising `KeyError` | §4.1 permits such a chain; the failure stays inside §10's closed exit-code set. |
| With no recorded PR for the branch, `pr_number`, `pr_worktree` and `review_followups` are all unmet; `pr_worktree` short-circuits before any `gh` call | Avoids `gh pr view None` and a `None == None` match over review runs; recorded as §17 Z54 because §5.4 presupposes a derived PR. |
| `review_followups` resolves `true` for an absent review record of a **known** PR, and `false` is unmet (§6/Z53 (c)) | Reproduces decision I2 exactly: `on_unmet: end` ends on "nothing published", not on "no review ran". |
| Preconditions are evaluated before dispatch; several unmet entries take the stronger outcome (any `fail` wins) | A `requires:` list is a set of requirements, so declaration order cannot silently turn a failure into an early exit 0. |
| Under `--dry-run` nothing is unmet and every absent built-in renders `unknown (dry-run)` | §11 promises the ordered plan and exit 0; a plan truncating on a recorded `false` would break that promise. |

**Where it fits in the roadmap:** Phase 07 (Configurable chains), task C4.3. It builds on C4.1's chain record, C4.2's engine and resolver registration point, and C3.1's loader/contract; it is the dependency of C5.2 (`<step>.output.<key>` tokens, the only family still without a resolver) and C5.1/C5.3's gate steps and per-step gate policy, and C6.1's resume and precondition re-evaluation build on the evaluation landed here. C7.1 later deletes `aidw/workflows/run.py`'s duplicate discovery helpers.

**Scope:** `aidw/workflows/chain.py` gains the `builtin` family, the frozen context, the boolean/type rule and preconditions; new `aidw/discovery.py` rehomes `run.py`'s four discovery helpers behind one branch→PR derivation; `design.md` §17 records Z54; `tests/test_chain_tokens.py` is new and `tests/test_chain_workflow.py`'s three temporary assertions are re-baselined. It deliberately stops short of the `step` family, `gate`/`script` dispatch, `gates:` compilation, resume/`--from`, byte-pinned message strings and deleting the legacy `run.py` chains.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/discovery.py` | Created | Repo-state discovery for the five built-ins: one branch→PR derivation, task worktree/prompt, `pr_worktree`, and I2's follow-up predicate, reporting absence via `DiscoveryError`. |
| `tests/test_chain_tokens.py` | Created | 24 tests: each token's value and unmet path, the no-recorded-PR rule, no `phase`/`task`, malformed branch pattern, dry-run `unknown`, boolean preconditions and a seeded property test. |
| `aidw/workflows/chain.py` | Modified | Registers the `builtin` family behind a frozen `ChainContext`, renders `unknown (dry-run)` for registered resolvers reporting absence, adds token typing and pre-dispatch `requires:`/`on_unmet` evaluation with two new `MESSAGES` rows. |
| `design.md` | Modified | Adds §17 row Z54 recording the implementation and the prompt-fixed no-recorded-PR rule; no further row was needed. |
| `tests/test_chain_workflow.py` | Modified | Re-baselines the three temporary assertions (`RESOLVERS.keys() == {"input","builtin"}`, the `step`-family `07-C5.2` exit-4 case, and `pr_worktree` as the dry-run unknown case) and builds a `ChainContext` in its tests. |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 1ms`) |
| Test | `uv run --frozen pytest` (via `aidw gate run suite`) | ✅ Pass (`3099 passed in 51.36s`) — gate `suite`, tree `4b79eed4253a`, stage `record-implementation-results`, 2026-12-04T07:24:24Z |
| Doctor | `uv run --frozen aidw doctor` (via `aidw gate run doctor`) | ✅ Pass (`26 checks: 0 failed, 2 warning(s)`) — warnings are the dirty working tree and a missing `.mcp.json`; gate `doctor`, tree `4b79eed4253a`, 2026-12-04T07:24:29Z |
| Agents validate | `uv run --frozen aidw agents validate --strict` (via `aidw gate run agents`) | ✅ Pass (`11 agent config(s): 0 error(s), 0 warning(s)`) — gate `agents`, tree `4b79eed4253a`, 2026-12-04T07:24:30Z |
| Prompts check | `uv run --frozen aidw prompts check` (via `aidw gate run prompts`) | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) — gate `prompts`, tree `4b79eed4253a`, 2026-12-04T07:24:32Z |
| Whitespace | `git diff --check` | ✅ Pass (no output, exit 0) |

All four `aidw gate run` invocations used the scope `--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`. This repo declares **no lint and no build gate** in `AGENTS.md` or `aidw/conventions.md`, so no such row exists rather than being invented.

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3099 | ✅ Pass (`3099 passed in 51.36s`) |

Per-file subsets were not re-run to obtain separate counts; the new modules are covered by this single full-suite run.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| All five built-in values resolve with their §5.4 types (`test_chain_tokens.py::test_task_worktree_and_task_prompt_resolve_from_the_task_branch`, `::test_each_resolved_value_has_its_declared_python_type`, `::test_pr_number_reads_the_newest_recorded_implement_run`, `::test_pr_worktree_costs_exactly_one_gh_view_and_locates_the_head`, `::test_review_followups_resolves_true_for_an_absent_record_of_a_known_pr`) | ✅ Pass (part of the 3099-test suite run above) |
| Every unmet built-in case: absent worktree with the `git worktree add` command, absent prompt inside the task worktree, failed `gh`/head with no worktree, no `phase`/`task`, malformed branch pattern (`::test_an_absent_worktree_names_the_worktree_add_command`, `::test_an_absent_prompt_is_unmet_inside_the_task_worktree`, `::test_a_failed_gh_call_and_a_head_with_no_local_worktree_are_unmet`, `::test_a_chain_declaring_no_phase_or_task_is_unmet_for_every_builtin`, `::test_a_malformed_branch_pattern_is_exit_4_not_a_load_error`) | ✅ Pass (part of the suite run above) |
| No recorded PR makes all three PR-derived tokens unmet without a `gh` call (`::test_no_recorded_pr_makes_all_three_pr_derived_tokens_unmet_without_gh`) | ✅ Pass (part of the suite run above) |
| `pr_number` ignores other branches, other workflows, non-int and zero values (`::test_pr_number_ignores_other_branches_workflows_non_ints_and_zero`) | ✅ Pass (part of the suite run above) |
| Dry run renders every absent built-in `unknown (dry-run)` with no `gh` call and still prints every plan line under `requires` (`::test_every_absent_builtin_renders_unknown_on_a_dry_run`, `::test_a_dry_run_prints_every_plan_line_despite_requires`) | ✅ Pass (part of the suite run above) |
| Boolean-precondition rule: `false` bool unmet, `int` 0 and empty string are values, `fail`+`end` takes the safer outcome (`::test_a_false_bool_token_is_unmet_and_a_zero_int_is_a_value`, `::test_a_step_declaring_fail_and_end_takes_the_safer_outcome`) | ✅ Pass (part of the suite run above) |
| Real-CLI behaviours: `on_unmet: end` exits 0 on `review_followups`, a missing `task_worktree` exits 4 with the worktree-add command (`::test_the_real_cli_ends_on_unmet_review_followups`, `::test_the_real_cli_reports_a_missing_task_worktree_command`) | ✅ Pass (part of the suite run above) |
| Precondition evaluation is pure and dispatch is suppressed on unmet entries (`::test_an_unmet_fail_precondition_is_exit_4_without_a_dispatch`, `::test_an_unmet_end_precondition_ends_the_chain_at_exit_0`, `::test_a_met_precondition_dispatches_the_step`, `::test_evaluating_preconditions_is_pure`, `::test_precondition_property` with seed 20261216 / 16 runs) | ✅ Pass (part of the suite run above) |
| Re-baselined temporary assertions in `tests/test_chain_workflow.py` (`::test_an_unresolvable_token_stops_the_chain_at_exit_4`, `::test_a_token_family_without_a_resolver_is_unresolvable_or_unknown`, `::test_the_dry_run_renders_an_unregistered_token_as_unknown`) | ✅ Pass (part of the suite run above) |
| `tests/test_run_workflow.py` still passes with `run.py`'s helpers untouched | ✅ Pass (part of the suite run above) |

---

## Deviations observed during recording

- **No lint or build gate exists** — `AGENTS.md` names exactly five gates (`uv sync --frozen`, `pytest`, `doctor`, `agents validate --strict`, `prompts check`) and this repo has no configured formatter, type-checker or build step, so the template's Build row is omitted rather than filled with an invented command.
- **`tests/test_git.py` was not modified** — the prompt allowed it only if a worktree helper moved into `aidw/discovery.py`; no `git` helper moved, so the file is unchanged.

---

## Non-Goals (NOT implemented)

- ❌ C5.2 (`<step>.output.<key>` tokens and `script` artifacts) — the `step` family stays unresolvable (exit 4 real run / `unknown (dry-run)`).
- ❌ C5.1 (`gate` step) and C5.3 (per-step `gates:` policy) — `gate`/`script` steps are still refused at exit 2 and `gates:` is never compiled.
- ❌ C6.1 (`--resume`/`--from <step-id>` and precondition re-evaluation across attempts) — preconditions are evaluated on the forward run only.
- ❌ C6.2 (byte-pinned output) — messages live in the one `MESSAGES` table but no golden strings are pinned.
- ❌ C7.1 (delete `aidw/workflows/run.py` and the legacy chains) — `run.py` and its three chains stay; only their discovery logic is reimplemented.
- ❌ No pull request opened by this stage — the `/pr` stage owns it.
