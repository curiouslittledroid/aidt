# Build Results — 07-C3.3: Add `aidw run --list` and typed `--set` input parsing

**Branch:** `07-C3.3`
**Date:** 2026-12-04
**Spec:** Design 14, Design 17 (Z44), `docs/chain-contract.md` §2.1, §4.1, §10, §11
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** `aidw run` gains the two config-driven surfaces that replace the three hardcoded
chain names — `--list [--json]` over the declared `chains:` block, and repeatable `--set k=v`
as the single, typed input channel — so a target repo can discover and invoke its own chains.

| Decision | Why it matters |
|----------|---------------|
| `--list` prints chains in **declaration order**, never sorted | The output follows the `chains:` mapping the operator reads; re-sorting would hide the author's intended order (Z44 (a)) |
| `--list --json` is exactly `{"chains": [{"name", "inputs": [{"name", "type", "required"}]}]}` and neither form prints `default` | One payload renders both forms, so they cannot disagree about content or order (Z44 (b)) |
| A parsed config-chain invocation refuses at **exit 2** naming C4.2, and nothing runs | Until the engine exists, exit 0 would be a silent no-op — the failure mode the phase exists to avoid (§10 temporary row, Z44 (c)) |
| Coercion stays pure in `chain_registry.coerce_input`; `path` resolution, the must-exist check and default-filling stay in `cli` | `chain_registry`'s AST import set is pinned by equality (no `pathlib`/`os`); only `cli._roots()` resolves the control worktree |
| One `workflows=` mapping lives in the new `aidw/chain_wiring.py` | `chain_registry` may not import a workflow module and `doctor` may not import `cli` (cli imports doctor), so both trapped homes force a neutral module (Z44 (d)) |
| The three legacy chain names keep their `phase epic task` positional form | Epic C7's intro keeps `run.py` and the new engine coexisting until C7.1; only a non-legacy name reaches the config path |
| `bool` matching is exact, never case-folded | §4.1 says *exactly* six spellings, so `TRUE`/`Yes` are refusals rather than a superset to keep in sync later |
| A resolved input set is the chain's **complete** set: unsupplied inputs take their declared `default` | The engine should receive a full binding, not a partial one; a default `path` goes through the same `_resolve_chain_path` resolution and must-exist rule as a supplied value, so the two cannot disagree |

**Where it fits in the roadmap:** the third task of Epic C3 (configurable chains). It depends
on C3.1 (the validator and `ChainInput`) and C3.2 (`load_chains(..., workflows=...)`); it is
the first consumer of the `workflows=` seam. C3.4 (`aidw doctor` chain validation), C4.1 (the
chain record) and C4.2 (the engine) build on it, and C7.1 later deletes the legacy dispatch and
the hardcoded chain names.

**Scope:** `aidw run`'s parser and dispatch (`cli.py`), the pure per-type coercion and the
`UnknownChainError` raise site (`chain_registry.py`), one new neutral module
(`chain_wiring.py`), their two test modules, and the `design.md` §17 row Z46 that records the
implementation's choices. It deliberately stops short of executing anything: no engine, no
chain record, no `--resume`/`--from`, no doctor change, no legacy-dispatch deletion.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/chain_wiring.py` | Created | The one five-module `workflows=` mapping (a `MappingProxyType`) that `cli` — and later `doctor` and the engine — import instead of rebuilding (Z44 (d)) |
| `aidw/chain_registry.py` | Modified | Adds pure `coerce_input(raw, declared_type)` with the exact six-word `BOOL_INPUT_VALUES` table, keeps the AST import set unchanged, and documents `UnknownChainError` (Z41) and `ChainFieldError`'s second raise site |
| `aidw/cli.py` | Modified | `run` gains `--list`/`--json`/repeatable `--set` and an optional `<chain>`; adds `_configured_chains`, `_configured_chain`, `_chain_listing`, `_print_chain_list`, `_declared_inputs_text`, `_resolve_chain_path` and `_resolve_chain_inputs`; every refusal renders through `format_issues` at exit 2; the legacy dispatch is untouched under `LEGACY_CHAINS` |
| `design.md` | Modified | §17 gains row Z46, recording the implementation and every choice the task left open |
| `tests/test_cli.py` | Modified | 19 list/`--set`/pointer/invalid-block/defaults/legacy tests; re-baselines `test_run_chain_rejects_unknown_name` to the config-driven refusal |
| `tests/test_chain_registry.py` | Modified | Coercion table per type, the exact `bool` word set, purity/determinism, a seeded property test, an int metamorphic test, and the shared-mapping pin |
| `docs/task-prompts/07-C3.3-prompt.md` | Created | The task prompt for this task (committed earlier in this branch) |

---

## Verification Results

Scope passed to every `aidw gate run` invocation:
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`
(the four configured stage write-targets). Every row below is an outcome recorded for tree
`b5d1daf22b18`, which is the content of the change set relative to `main` (the four excluded
directories hold only stage-written documents).

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 0.52ms` (gate `install`, tree `b5d1daf22b18`, stage `record-implementation-results`, 2026-12-03T21:44:05Z) |
| Test | `uv run --frozen pytest` | ✅ `2968 passed in 59.40s` — **reused**, not re-run: gate `suite` already passed for tree `b5d1daf22b18` at 2026-12-03T21:43:36Z by stage `update-traceability`; `aidw gate run` printed `reused: gate 'suite' passed for tree b5d1daf22b18 …` |
| Doctor | `uv run --frozen aidw doctor` | ✅ `25 checks: 0 failed, 2 warning(s)` — warnings are `branch 07-C3.3, dirty working tree` and a missing `.mcp.json` (gate `doctor`, tree `b5d1daf22b18`, 2026-12-03T21:44:10Z) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `11 agent config(s): 0 error(s), 0 warning(s)` (gate `agents`, tree `b5d1daf22b18`, 2026-12-03T21:44:10Z) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)` (gate `prompts`, tree `b5d1daf22b18`, 2026-12-03T21:44:11Z) |
| Whitespace | `git diff --check` | ✅ no output, exit 0 |
| Task-scoped suite | `uv run --frozen pytest tests/test_chain_registry.py tests/test_cli.py` | ✅ `254 passed in 2.69s` (gate `smoke`, tree `b5d1daf22b18`, 2026-12-03T21:44:14Z) |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 2968 | ✅ Pass (`2968 passed in 59.40s`) |
| `tests/test_chain_registry.py` + `tests/test_cli.py` | 254 | ✅ Pass (`254 passed in 2.69s`, from the task-scoped gate `smoke` — the task prompt's own acceptance command, not a second run of the full suite) |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `tests/test_cli.py` — `--list` text, declaration order, each input's type and required-ness, legacy names absent | ✅ Passed (`test_run_list_prints_declaration_order_types_and_requiredness`, `…_with_no_declared_chains_is_a_normal_empty_state`, `…_reads_the_pointer_config_and_never_falls_back`) |
| `tests/test_cli.py` — the one fixed `--list --json` shape, same content and order as the text form | ✅ Passed (`test_run_list_json_is_the_one_fixed_shape`) |
| `tests/test_cli.py` — the two invocation forms are exclusive; positional inputs refused; `--set` without `=` refused | ✅ Passed (`test_the_two_invocation_forms_are_exclusive`, `test_a_configured_chain_refuses_inputs_carried_positionally`, `test_a_set_without_a_value_is_a_usage_error`) |
| `tests/test_cli.py` — every `--set` refusal (unknown input, bad int, bad bool, missing required, non-existent path) exits 2 naming chain/input/value/type | ✅ Passed (`test_every_set_refusal_exits_2_naming_chain_input_value_and_type`, plus `test_every_declared_bool_word_parses` and `test_a_path_input_accepts_an_absolute_value` for the accepted side) |
| `tests/test_cli.py` — declared defaults are applied and a default `path` resolved against the control worktree; a non-existent default `path` refuses at exit 2 | ✅ Passed (`test_set_parsing_applies_defaults_and_resolves_default_paths`, `test_a_declared_default_path_that_does_not_exist_is_the_exit_2_refusal`) |
| `tests/test_cli.py` — an invalid `chains:` block refuses both forms through `format_issues` on the dotted path before any chain record; a v1 config declaring `chains:` refuses through the loader | ✅ Passed (`test_an_invalid_chains_block_refuses_both_forms_before_any_record`, `test_a_v1_config_declaring_chains_refuses_through_the_loader`) |
| `tests/test_cli.py` — a valid invocation exits 2 naming C4.2 and runs nothing | ✅ Passed (`test_a_valid_set_invocation_exits_2_naming_c4_2_and_runs_nothing`) |
| `tests/test_cli.py` — the three legacy names keep their positional form and take no `--set`; unknown chain is the config-driven refusal; help advertises both forms | ✅ Passed (`test_legacy_chains_keep_their_positional_form_and_take_no_set`, `test_run_chain_rejects_unknown_name`, `test_run_help_advertises_the_list_and_set_forms`) |
| `tests/test_chain_registry.py` — per-type coercion table, exact `bool` word set, purity/determinism, seeded property test, int metamorphic test, undeclared type is a caller bug | ✅ Passed |
| `tests/test_chain_registry.py` — the pinned AST import set and the one shared five-module mapping | ✅ Passed (`test_the_module_imports_only_config_and_stage_registry`, `test_the_shared_mapping_is_the_five_registry_modules`) |
| `tests/test_run_workflow.py` (legacy dispatch unchanged) | ✅ Passed in the full-suite run |
| `tests/test_design_doc.py::test_section_14_documents_the_config_driven_run_surface` | ✅ Passed in the full-suite run |

---

## Deviations observed during recording

- **No lint or build gate exists in this repo.** `AGENTS.md` ("Gates — run exactly these, and
  only these") names five: `uv sync --frozen`, `uv run --frozen pytest`, `uv run aidw doctor`,
  `uv run aidw agents validate --strict`, `uv run aidw prompts check`. The template's example
  Build row (`uv build --out-dir …`) belongs to another stack; it was not run and is omitted
  rather than reported as a gate (§15: `pytest` is the only verification).
- **This is a second recording of the same branch.** The first recording run (tree
  `d22c3b713f1d`, 2026-12-03T21:25–21:26Z) recorded the suite as **failed**:
  `tests/test_cli.py::test_set_parsing_applies_defaults_and_resolves_default_paths` showed
  `_resolve_chain_inputs` returning only the supplied input, with declared defaults never
  applied. A later `test` stage fixed that in `aidw/cli.py` (`_resolve_chain_path` shared by
  supplied and defaulted values, `_resolve_chain_inputs` filling unsupplied inputs) and added
  the `test_a_declared_default_path_that_does_not_exist_is_the_exit_2_refusal` case; the Z46 row
  in `design.md` was amended to record it. The failing entry for tree `d22c3b713f1d` remains in
  `aidw gate list` as history; this document reports only the current tree's outcomes.
- **The suite outcome is cited from this run's own gate record, not re-bought.** The reuse is
  the same run's observation of the same tree under the same scope: key `suite`, tree
  `b5d1daf22b18`, stage `update-traceability`, 2026-12-03T21:43:36Z.
- **The verification scope excludes only the four stage write-targets**; `design.md`, `aidw/`
  and `tests/` are inside the gated tree, so the recorded outcomes were computed against the
  actual change set.

---

## Non-Goals (NOT implemented)

- ❌ The engine (C4.2) — inputs are parsed, coerced and then refused at exit 2 naming C4.2; no step is dispatched or executed.
- ❌ The chain record artifact (C4.1) — nothing is written; the refusals fire before any chain record directory exists.
- ❌ `aidw doctor` chain validation and the unattended-gate warning (C3.4) — no doctor change.
- ❌ `--resume` and `--from <step-id>` (C6.1) — flags not added.
- ❌ Deleting the hardcoded chains, `chains.example.yaml`, or rewriting `docs/workflow-stages.md`'s "Chains (`aidw run`)" section (C7.1) — the legacy dispatch stays.
- ❌ Widening any workflow `run()` signature; touching `docs/chain-contract.md`, `design.md` §14 or `docs/target-repo-config.md`.
- ❌ A byte-golden for the text `--list` layout — §11 fixes content and order, not whitespace.
- ❌ No commit, push or pull request opened by this stage — the `/pr` stage owns delivery.
