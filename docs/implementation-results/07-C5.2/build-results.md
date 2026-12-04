# Build Results — 07-C5.2: Add the `script` step type

**Branch:** `07-C5.2`
**Date:** 2026-12-04
**Spec:** `docs/chain-contract.md` §3.3, §5.2, §5.3, §6, §8, §10, §11, §12; `design.md` §17 (Z57, Z58; Z50–Z52 as context)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** add the third and last chain step type, `script`, so a chain can run a repo-owned executable out-of-process — a declared argv list with no shell, a discovery-resolved `cwd`, an allowlisted child environment — and hand the files it produces to later steps as `<step>.output.<name>` tokens.

Key design decisions (recorded in `design.md` §17 Z58):

| Decision | Why it matters |
|----------|---------------|
| `cwd:` is **required** on every `script` step (load-time exit 2 when absent), never defaulted to `control_worktree` | A default would make the artifact base and the recorded `path` provenance depend on a rule the author never wrote; requiring it keeps contract §3.3 byte-identical (owner decision 1) |
| `run:` is invoked as an argv list with `shell=False`; `shlex.join` is display-only | Keeps §3.3's injection surface closed — no shell string is ever constructed |
| The child environment is exactly `SCRIPT_ENV_RESERVED`'s four names plus the declared `env:` pairs — never `os.environ` passthrough | AGENTS.md's no-secrets rule: an inherited environment would leak the operator's credentials into a repo-defined script |
| The four reserved values are fixed per name: `AIDW_REPO_ROOT`=`repo.root`, `AIDW_STATE_DIR`=`workspace.state_root.parent` (the pre-slug base), `AIDW_SCRIPTS_DIR`=`aidt.scripts_dir`, `AIDW_RUN_ID`=the chain run id | One meaning per name across seams; the slugged state root would double-suffix in a nested `aidw`, and the chain run id is the only identity naming a record that exists (owner decision 2) |
| `aidw/paths.py` gains `REPO_ROOT_ENV_VAR`; `SCRIPT_ENV_RESERVED` stays a literal tuple | All four names get a constant without importing `paths` into `chain_registry`, whose pinned AST import set is `aidw.config` + `aidw.stage_registry` |
| Resolved artifacts are recorded on the step's row under the additive `artifacts` key; the `step` resolver reads that record | The record is the provenance (§3.3 `Record`); recomputing `cwd` at consume time could disagree with it and would double `pr_worktree`'s one `gh pr view` (Z57 (a), prompt-fixed Req 5) |
| An artifact **value** is a non-empty relative path with no `..` component, and an artifact **name** must be name-shaped (`_is_name`), both exit 2 at load | An absolute value silently replaces `cwd` under `joinpath` and `..` escapes it; a name that is not name-shaped can never be carried by an atomic `<step>.output.<name>` token, so it is a config defect, never an absent value (§3.3 "name-shaped", §5.2). The schema mirrors both with `additionalProperties` and `propertyNames` — the widening of Z57's literal node that Z58 recorded as owed |
| A launcher `OSError` becomes a `failed` row at `EXIT_REFUSED`; captured streams decode with `errors="replace"` | §10's exit set is closed — a traceback would be outside it — and invalid UTF-8 must not raise mid-chain |
| The temporary "cannot dispatch" surface is deleted, not disabled | `DISPATCHABLE_STEP_TYPES`/`STEP_TYPE_OWNER`/`undispatchable_step`/`MESSAGES["unsupported"]`/`TOKEN_FAMILY_OWNER`/`_no_resolver_reason`'s owner branch are all unreachable once every type dispatches and every family resolves |

**Where it fits in the roadmap:** 07-C5.2 closes the step-type epic. It depends on C4.2 (the chain engine), C5.1 (gate steps, which narrowed §10's temporary refusals to `script` alone) and C3.1 (the `script:` validator whose `artifacts` node and `cwd` requirement this task tightens). C6.1 (`--resume`/`--from`) and C6.2 (byte-pinned messages and dry-run plans) build on it. The roadmap entry `C5.2. Add the `script` step type` is ticked in the working tree by the `update-roadmap` stage, not by this one.

**Scope:** `aidw/workflows/chain.py` (dispatch, cwd resolution, env allowlist, artifact recording, the `step` resolver, retirement of the temporary surface), `aidw/chain_registry.py` (the `cwd`-required branch, the artifact value and name shapes, `<step>.output` key membership), `aidw/state.py` (the additive `ChainStepRow.artifacts` seat), `aidw/paths.py` (`REPO_ROOT_ENV_VAR`), `docs/schema/aidw-config.schema.json` (`artifacts` node plus `script.required`), `docs/chain-contract.md` §10 (temporary row removed), `design.md` §17 (Z58), a new `tests/test_chain_script_step.py`, and five re-baselined test files. It deliberately stops short of per-step gate policy (C5.3), resume/attempt history (C6.1), byte-pinned messages and plans (C6.2) and `script` memoization (§12 leaves it to a later task if ever needed).

---

## Changes Made

### 1. `aidw/workflows/chain.py`

- **Dispatch** — `_run_script_step` calls `subprocess.run(argv, cwd=…, env=…, capture_output=True, text=True, errors="replace", check=False, shell=False)`, writes `stdout`/`stderr` to `<step-id>.stdout.txt`/`.stderr.txt` beside `chain.json` (`_stream_filename` strips path separators so a capture cannot escape the directory) and returns a non-zero exit code unchanged (§10) after the row is recorded.
- **`cwd`** — `_script_cwd` maps `control_worktree` to `repo.root` and the other two through `aidw.discovery`; a `DiscoveryError` is exit 4 via `MESSAGES["script_cwd"]` and leaves the row `planned`. `_planned_script_cwd` renders `pr_worktree` (and an absent task worktree) as `unknown (dry-run)` before any resolution, so a plan makes no `gh` call.
- **Environment** — `_script_env` builds exactly the four reserved names plus the declared pairs, with the values settled in owner decision 2.
- **Artifacts and the `step` family** — `_script_artifacts` resolves the declared map once against `cwd`; the row's `artifacts` is `null` until the step runs and a `{name: path}` map afterwards, at the same `CHAIN_SCHEMA_VERSION`. `RESOLVERS["step"] = _resolve_step_token` takes the binder's `("step", step_id, key)` form and reads the frozen `ChainContext.artifacts` field (rebuilt with `dataclasses.replace` after each script step), raising `UnresolvableToken` for an unrecorded step, an undeclared key or a recorded path that no longer exists — so `args:` and `requires:` reach the same exit 4 and no silent empty path exists. A plan renders it `unknown (dry-run)`.
- **Retirement** — the two owner tables, `undispatchable_step`, `MESSAGES["unsupported"]` and `_no_resolver_reason`'s owner branch are deleted; a `script` step's outcome line reuses `MESSAGES["step"]`/`["step_failed"]` with `script` in the workflow column, and `MESSAGES["script_plan"]` prints the joined argv, the `cwd` and every environment addition.

### 2. `aidw/chain_registry.py`

- `_parse_script` gains the `"cwd" not in raw` branch beside its enum check, so an undeclared `cwd` is one issue on `chains.<chain>.steps[i].cwd`.
- `_check_script_artifacts` now refuses, per artifact: a non-mapping, a non-string/empty name, a name `_is_name` rejects (not name-shaped, so no atomic `<step>.output.<name>` token could carry it), and a value failing `_is_artifact_path` — the structural equivalent of `ARTIFACT_PATH_PATTERN` = `^(?!/)(?!.*(^|/)\.\.(/|$)).+$`, since the module cannot import `re`.
- `_check_step_tokens` now carries each earlier `StepDefinition` rather than only its type, so `_check_token` refuses a `<step>.output.<key>` naming an artifact its producer never declared (exit 2) while a declared-but-absent file stays exit 4.

### 3. `aidw/state.py`, `aidw/paths.py`, schema and docs

- `ChainStepRow.artifacts` — row-only additive seat (not in `_ATTEMPT_FIELDS`, so a resume reads the row rather than repeating the map).
- `REPO_ROOT_ENV_VAR = "AIDW_REPO_ROOT"` added beside the other three env-name constants, each documented with the value a chain script step receives.
- `docs/schema/aidw-config.schema.json`: the `artifacts` node carries the value pattern via `additionalProperties` **and** a `propertyNames` name pattern mirroring `_is_name`, and `$defs.script.required` becomes `["run", "cwd"]`, in the same change.
- `docs/chain-contract.md` §10 loses its temporary `script` row; §3.3/§12 keep the phrases `tests/test_design_doc.py` pins. `design.md` §17 gains Z58 (one row, appended after Z57), including how the artifact-name gap was found and closed in this run.

---

## Files Changed

Working tree relative to `main` (`ad9837c` plus the branch commits `ce63bcd`, `eb9d3bd`).

| File | Action | Description |
|------|--------|-------------|
| `tests/test_chain_script_step.py` | Created | The C5.2 proof suite: argv without a shell, `cwd` per token incl. requiredness, the four env values asserted per name, artifact value and name shapes, recording, the `step` family, failure propagation, spawn-free dry run and the Z58 row pin. |
| `aidw/workflows/chain.py` | Modified | `script` dispatch, `cwd` resolution, env allowlist, artifact recording and the `step` resolver; temporary owner surface deleted. |
| `aidw/chain_registry.py` | Modified | `cwd` required at load, artifact value and name shapes, `<step>.output` key membership against declared artifacts. |
| `aidw/state.py` | Modified | Additive `ChainStepRow.artifacts` seat. |
| `aidw/paths.py` | Modified | `REPO_ROOT_ENV_VAR` added; the other three env constants document the script-step values. |
| `docs/schema/aidw-config.schema.json` | Modified | `artifacts` node gains the value pattern and a `propertyNames` name pattern; `script.required` gains `cwd`. |
| `docs/chain-contract.md` | Modified | §10's temporary `script`-refusal row removed. |
| `design.md` | Modified | §17 Z58 implementation row (one line appended to §17). |
| `tests/test_chain_workflow.py` | Modified | Re-baselined: `script` dispatchable, owner surface gone, `RESOLVERS.keys() == {"input", "builtin", "step"}`, exit-4 `step` case no longer names `07-C5.2`. |
| `tests/test_chain_registry.py` | Modified | Re-baselined: `cwd` required, artifacts shape and names, step-token membership; the four env names pinned against the `paths.py` constants. |
| `tests/test_chain_state.py` | Modified | Re-baselined for the additive `artifacts` seat. |
| `tests/test_target_config.py` | Modified | Re-baselined for the tightened `artifacts` node and `script.required`. |
| `tests/test_chain_gate_step.py` | Modified | Docstring re-baselined — the `STEP_TYPE_OWNER` table it referred to no longer exists (assertions unchanged). |
| `docs/task-prompts/07-C5.2-prompt.md` | Created (committed) | The task prompt, including the two owner decisions settled before implementation. |
| `docs/tasks/07 - Configurable chains.md` | Modified | The C5.2 H10 note names the `cwd` requiredness (`eb9d3bd`), and the `update-roadmap` stage flipped the entry's checkbox — neither edit is this stage's. |

---

## Verification Results

All rows are from this recording run, against tree `db7d090006fd`, with the workflow's declared scope `--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 0.46ms`; gate `sync`, tree `db7d090006fd`, 2026-12-04T12:45:07Z) |
| Test | `uv run --frozen pytest` | ✅ Pass (`3140 passed in 58.41s`; **cited, not re-run** — gate `suite`, tree `db7d090006fd`, 2026-12-04T12:44:48Z, stage `update-traceability`, same command and same scope: `aidw gate` printed `reused: gate 'suite' passed …`) |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`26 checks: 0 failed, 2 warning(s)`; gate `doctor`, tree `db7d090006fd`, 2026-12-04T12:45:14Z) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass (`11 agent config(s): 0 error(s), 0 warning(s)`; gate `agents-validate`, tree `db7d090006fd`, 2026-12-04T12:45:14Z) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`; gate `prompts-check`, tree `db7d090006fd`, 2026-12-04T12:45:15Z) |
| Whitespace | `git diff --check` | ✅ Pass (no output, exit 0) |
| Lint | — | **unverified** (this repo configures no linter, formatter or type-checker; `AGENTS.md` §Tests: pytest is the only verification and none is to be added) |
| Build | — | **unverified** (this repo's gate list in `AGENTS.md` names no build command; there is no packaging gate to run) |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3140 | ✅ Pass (`3140 passed in 58.41s`; cited from gate `suite`, tree `db7d090006fd`, 2026-12-04T12:44:48Z, stage `update-traceability`) |

Per-file counts for the touched suites are not reported: the full suite was cited rather than re-run, so this run's output carries no per-file summary, and re-running a subset to obtain one is exactly what the recording stage forbids. The touched suites are inside that single full-suite invocation.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `run:` invoked as argv, no shell string; the list form refused at load | ✅ Covered (`tests/test_chain_script_step.py::test_script_step_runs_argv_directly_and_uses_the_declared_cwd_and_allowlist`, `::test_loader_rejects_non_mapping_script_and_enforces_artifact_paths`) |
| `cwd` per token, exactly one `gh pr view` for `pr_worktree`; an undeclared `cwd` exit 2; a declared-but-unresolvable `cwd` exit 4 without a traceback | ✅ Covered (`::test_script_cwd_tokens_use_their_discovery_seams_and_pr_costs_one_lookup`, `::test_an_undeclared_cwd_is_refused_at_load_and_never_dispatched`, `::test_missing_script_cwd_is_exit_4_without_a_traceback`, `::test_failed_pr_discovery_is_exit_4_without_a_traceback`, `tests/test_chain_registry.py::test_script_cwd_is_required_and_one_of_three_and_only_a_script_declares_it`) |
| Child environment is exactly the four reserved names plus declared pairs, each value asserted per name, no parent passthrough | ✅ Covered (`::test_the_reserved_env_names_carry_the_settled_values`, `::test_an_undeclared_environment_name_never_reaches_the_child`) |
| Artifact **values**: shape at load, schema in the same change, resolved against `cwd`, recorded on the row, undeclared key exit 2, missing artifact unmet not empty | ✅ Covered (`::test_loader_rejects_non_mapping_script_and_enforces_artifact_paths`, `::test_loader_rejects_undeclared_script_output_key_at_exit_2`, `::test_artifact_is_recorded_and_passed_as_a_path_to_a_later_workflow`, `::test_missing_declared_artifact_is_unmet_and_never_becomes_an_empty_argument`, `::test_a_missing_artifact_in_args_is_exit_4_not_a_silent_path`, `::test_schema_matches_the_fail_closed_contract`, `tests/test_target_config.py::test_json_schema_chains_property_is_permissive_until_c3_1`) |
| Artifact **names** must be formable as atomic `<step>.output.<name>` tokens | ✅ Covered (`::test_loader_rejects_artifact_names_that_cannot_form_atomic_output_tokens` — the case that failed in the previous recording and now passes) |
| Non-zero exit stops the chain with that code unchanged; `running` row before the subprocess, `succeeded`/`failed` after, under the lock | ✅ Covered (`::test_script_failure_records_failed_row_and_passes_exit_code_unchanged`, `tests/test_chain_state.py::test_create_chain_run_writes_the_record_before_the_first_step`) |
| Dry run prints argv/cwd/env additions, spawns nothing, writes no record; `pr_worktree` renders `unknown (dry-run)` with no `gh` call | ✅ Covered (`::test_dry_run_prints_script_plan_without_spawning_or_writing_a_record`, `::test_pr_worktree_dry_run_never_calls_discovery_and_prints_unknown_cwd`) |
| Every step type dispatches and every family resolves; the temporary surface is retired | ✅ Covered (`tests/test_chain_workflow.py::test_script_is_dispatchable_and_the_temporary_owner_surface_is_retired`, `::test_a_token_family_without_a_resolver_is_unresolvable_or_unknown`) |
| A real `aidw run <chain>`: a `script` step runs and a later step receives its artifact path, with the row's `artifacts == {<name>: <cwd>/<relpath>}` | ✅ Covered (`::test_real_aidw_run_records_a_script_artifact_and_dry_run_is_spawn_free` — a fake `run()` plus a real CLI script-only chain, no Pi model) |
| `--dry-run` of that chain prints the script step's argv/cwd/env and spawns nothing | ✅ Covered by the same test |
| `tests/test_design_doc.py` pins §3.3/§12's phrases while §10's temporary row is gone | ✅ Covered (suite green; `::test_design_records_the_z58_implementation_row` pins Z58) |

---

## Deviations observed during recording

- **The full suite was cited, not re-run** — `aidw gate run suite` printed `reused: gate 'suite' passed for tree db7d090006fd at 2026-12-04T12:44:48Z by stage 'update-traceability' (3140 passed in 58.41s)` for the identical command and `--ignore` scope. That is this run's own recorded observation of this same content, cited with its origin; no number is copied from another document.
- **This supersedes a failed recording of an earlier tree** — the previous recording run gated tree `a7b6137b7f3d` and failed on `…::test_loader_rejects_artifact_names_that_cannot_form_atomic_output_tokens`. `aidw/chain_registry.py` (23:39) and `design.md` (23:43) changed after that, outside the `--ignore` scope, so this run re-gated tree `db7d090006fd` and that failure no longer reproduces. Nothing was fixed by this stage.
- **`tests/test_chain_gate_step.py` is not in the task prompt's deliverables list** — it was re-baselined anyway (docstring only, assertions unchanged) because the docstring described the `STEP_TYPE_OWNER` table this task deletes.
- **`docs/tasks/07 - Configurable chains.md` is modified in the working tree** — the C5.2 H10 note names the `cwd` requiredness (commit `eb9d3bd`), and the entry's checkbox is `[x]` from the `update-roadmap` stage. This stage edited no roadmap byte.
- **`summary.md` and `integration-test-guide.md` were already present** under `docs/implementation-results/07-C5.2/` when this stage started (written by other stages of this workflow). This stage wrote only `build-results.md` and left both untouched.

---

## Non-Goals (NOT implemented)

- ❌ C5.3 — per-step `gates:` policy / protected-gate rule (task prompt, explicit non-goals)
- ❌ C6.1 — `--resume`/`--from` and attempt history (task prompt, explicit non-goals)
- ❌ C6.2 — pinning every message and the dry-run plan byte-for-byte (task prompt, explicit non-goals)
- ❌ Memoization of `script` steps — §12 leaves it to a later task if ever needed (task prompt; `docs/chain-contract.md` §12)
- ❌ No new step type and no widening of any workflow's `run()` signature (task prompt, explicit non-goals)
- ❌ No edit to `docs/target-repo-config.md`'s `chains` row (task prompt, explicit non-goals)
- ❌ No commit, push or pull request opened by this stage (`/pr` owns delivery)
