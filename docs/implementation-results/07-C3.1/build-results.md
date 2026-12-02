# Build Results — C3.1: Add `aidw/chain_registry.py`: chain and step types plus the fail-closed validator

**Branch:** `07-C3.1`
**Date:** 2026-12-02
**Spec:** `design.md` §12.1 (the resolved target config — fail-closed unknown keys at every level; the `chains:` block carried verbatim), `design.md` §12.2 (stage registry and value overrides), `design.md` §17 (resolved decisions, rows Z38/Z40/Z41), `docs/chain-contract.md` §3 (step types), §4.1 (typed inputs), §5.1–§5.4 (token forms, resolution, shape, built-ins), §6 (preconditions and the `requires` entry), §7.2 (per-step gate policy), `docs/tasks/07 - Configurable chains.md` (the C3.1 entry)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Add `aidw/chain_registry.py` — frozen chain/step/input models plus a pure, fail-closed `load_chains(config, *, workflows)` that turns the declared `chains:` block into definitions or into one `Issue` per violation with a dotted `source`.

| Decision | Why it matters |
|----------|---------------|
| The block shape lives in the validator, not the loader; the `chains:`-requires-`schema_version: 2` gate is **not** re-checked | Z38 keeps `TargetConfig.chains` the verbatim declared value and already refuses a v1 file with `chains:` in `_check_chains_schema_version`. Re-raising it here would double one refusal and break the "exactly one issue" pins. |
| `load_chains` returns `(dict[str, ChainDefinition] \| None, list[Issue])`, mirroring `load_and_resolve` | `None` for the chains whenever any issue exists is what makes the validator fail closed: a caller cannot accidentally consume a silently shortened chain. |
| `ChainError` / `UnknownChainError` / `ChainFieldError` are **reserved** — declared, never raised in C3.1 | Every load-time violation is a returned `Issue`, matching `validate_stage_list`'s discipline; the first raise site belongs to a downstream consumer (C3.3/C4). |
| The four gate names are a deliberate second copy of the workflows' `GATE`/`GATE_FIX_PR` constants | `chain_registry` may not import a workflow module (the workflows import the config/runner layer, so it would cycle); `tests/test_chain_registry.py` pins the copy against the real constants. |
| Per-step allowlists are per step **type**, and a key belonging to another type is refused on its own field | `args:` on a `gate` step is dead config a lenient validator would silently drop; `gate:` (the chain's free-form checkpoint) is kept distinct from `gates:` (the closed four-name policy). |
| The `gates` names are the closed four; a `gate` step's own name gets no vocabulary check | §7.1/§7.2 are different things: the four names belong to the `workflow` step's `gates` policy, while a `gate` step is the chain's own checkpoint (`gate: merge-check` must load). |
| `script.artifacts` is accepted as a known key and carried verbatim, with no shape in the schema either | Its shape is C5.2's ("the script contract validation from C3.1 completed here"); describing it must not become a constraint that rejects an artifact declaration early. |
| Token *shape* is a load-time rule; resolvers are not built | Atomic, earlier-steps-only, never an expression, `$input` must name a declared input, closed built-in set. Exit 4 for a well-formed token with an absent value stays C4's. |

**Where it fits in the roadmap:** Epic C3 "The chain contract in code", phase 07 (Configurable chains), first task of the epic. It depends on C2.2 (the `schema_version: 2` gate that makes a `chains:` declaration legal, Z36/Z38) and on the C1.1/C1.2 contract in `docs/chain-contract.md`. C3.2 (signature resolution via `inspect.signature`), C3.3 (`--list`/`--set`), C3.4 (doctor), C4 (the engine), C5 (gate/script steps, resume) and C7 (deleting `aidw/workflows/run.py`) all build on it; the `workflows` parameter is C3.2's seam, accepted here and deliberately unused.

**Scope:** one new source module (`aidw/chain_registry.py`), one new test module (`tests/test_chain_registry.py`), the tightened `chains` node in `docs/schema/aidw-config.schema.json` with its re-baselined drift test, the `chains` row in `docs/target-repo-config.md`, one appended `design.md` §17 row (Z41), and a narrowed pin in `tests/test_design_doc.py`. It stops short of validating `args:` keys, of any CLI surface, of loading/executing a chain, of `artifacts` shape validation, of `gates` values and the protected-gate rule, and of any change to `aidw/target_config.py`.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/chain_registry.py` | Created | Frozen `ChainDefinition`/`StepDefinition`/`ChainInput` models, the reserved `ChainError`/`UnknownChainError`/`ChainFieldError` hierarchy, the closed step-type/input-type/gate-name tables, and the pure `load_chains(config, *, workflows)` validator (one `Issue(ERROR, …)` per violation on a dotted source; `None` chains when anything is wrong). 1058 lines. |
| `tests/test_chain_registry.py` | Created | 43 tests: one per rule in requirements 2–8, the dotted-path table test, hand-mutated non-vacuity cases, the cross-type misplaced-key pins, the four-gate-name pin against the workflows' constants, the reserved-exception pin, the import-thinness pin, purity, and a documented example-config case. 1424 lines. |
| `docs/schema/aidw-config.schema.json` | Modified | The permissive `chains` node is replaced by a fixed object with `chain`/`chainInput`/`chainStep`/`workflowStep`/`gateStep`/`scriptStep`/`script`/`requires` `$defs` and `additionalProperties: false` at every level; `script.artifacts` carries a description only, no constraint (C5.2's shape). |
| `docs/target-repo-config.md` | Modified | The `chains` row now names `aidw/chain_registry.py` as the block's implementation, the fail-closed dotted-path refusals, and that the validator is not wired into the loader. |
| `design.md` | Modified | One appended §17 row, Z41, recording the implementation and its prompt-fixed decisions (reserved exceptions, `artifacts` boundary, second-discriminator refusal, free-form `gate` name, token-marker rule, the deliberate gate-name copy). |
| `tests/test_target_config.py` | Modified | `test_json_schema_chains_property_is_permissive_until_c3_1` re-baselined from the permissive `chains` node to the tightened `$defs` shape, including the `artifacts`-is-description-only boundary. |
| `tests/test_design_doc.py` | Modified | `test_z40_row_records_the_chain_schema_spellings` narrowed from a row *count* to Z40's own `env:`-literal evidence, because Z41 legitimately adds a second `07-C3.1` row. |
| `docs/task-prompts/07-C3.1-prompt.md` | Modified | The task prompt, committed by the workflow's prompt stage; not authored by this task's implementation. |

---

## Verification Results

Every `aidw gate run` below used the same scope: `--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`, against tree `bb86a6eaad9b`.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 0.47ms` (gate `install`, tree `bb86a6eaad9b`, 2026-12-02T22:13:46Z) |
| Build | `uv build --out-dir <mktemp -d>` | ✅ `aidt-1.7.0.tar.gz` and `aidt-1.7.0-py3-none-any.whl` built (gate `build`, tree `bb86a6eaad9b`, 2026-12-02T22:13:50Z) |
| Test | `uv run --frozen pytest` | ✅ `2903 passed in 58.75s` — **cited, not re-run here**: `reused: gate 'suite' passed for tree bb86a6eaad9b at 2026-12-02T22:13:20Z by stage 'update-traceability' (2903 passed in 58.75s)`, identical scope (`docs/architecture`, `docs/implementation-results`, `docs/task-prompts`, `docs/tasks` excluded) |
| Doctor | `uv run --frozen aidw doctor` | ✅ `25 checks: 0 failed, 2 warning(s)` (gate `doctor`, tree `bb86a6eaad9b`, 2026-12-02T22:13:56Z); warnings are `git` (dirty working tree) and `mcp config` (`.mcp.json` absent), both pre-existing |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `11 agent config(s): 0 error(s), 0 warning(s)` (gate `agents`, tree `bb86a6eaad9b`, 2026-12-02T22:13:57Z) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)` (gate `prompts`, tree `bb86a6eaad9b`, 2026-12-02T22:13:57Z) |
| Whitespace | `git diff --check` | ✅ no output, exit 0 |
| Lint | *(none configured)* | **unverified** — this repo configures no lint, formatter or type-checker (`AGENTS.md`: "`pytest` is the only verification"); there is no command to run. |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 2903 | ✅ Pass (`2903 passed in 58.75s`) — cited from gate `suite`, tree `bb86a6eaad9b`, at 2026-12-02T22:13:20Z by stage `update-traceability` |
| `tests/test_chain_registry.py` | — | **not separately counted** — the suite outcome is a recorded gate citation rather than a local invocation, so no per-file breakdown was available and no second suite run was bought to manufacture one |
| `tests/test_target_config.py::test_json_schema_chains_property_is_permissive_until_c3_1` | — | **not separately counted** for the same reason; it is part of the passing full suite (the node is inside that run's tree `bb86a6eaad9b`) |

Per-file counts inside the full-suite run are not reported: the suite outcome is a recorded
gate citation rather than a local invocation, so no per-file breakdown was available and no
second suite run was bought to manufacture one.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| One `Issue(ERROR, …)` per rule with the exact dotted `source` (`chains.<name>`, `…inputs.<name>`, `…steps[i].<field>`, `…steps[i].requires[j]`) | ✅ covered by the cited full-suite run (`tests/test_chain_registry.py::test_every_rule_reports_its_exact_dotted_path`, `::test_one_violation_is_one_issue_and_a_chain_is_never_shortened`, `::test_every_hand_mutated_break_is_non_vacuous`) |
| Frozen models, fail-closed return shape, purity, no mutation, import-thin (`aidw.config` + `aidw.stage_registry` only) | ✅ covered by the cited full-suite run (`::test_the_module_imports_only_config_and_stage_registry`, `::test_load_chains_is_pure_and_does_not_mutate_the_declared_block`, `::test_a_valid_block_loads_into_the_frozen_models`) |
| The three exception types exist, subclass correctly, and none is raised by `load_chains` | ✅ covered by the cited full-suite run (`::test_the_reserved_exception_types_exist_and_none_is_raised`) |
| The four `gates` names are pinned against `aidw/workflows/{prompt,implement,fix,approve}.py` constants | ✅ covered by the cited full-suite run (`::test_the_four_gate_names_are_pinned_against_the_workflows_own_constants`) |
| The loader's `schema_version: 2` gate is not re-checked | ✅ covered by the cited full-suite run (`::test_load_chains_does_not_re_check_the_schema_version_gate`) |
| The tightened `chains` schema node matches the validator (per-type allowlists, closed inputs/gates/cwd/env, `artifacts` described but unconstrained) | ✅ covered by the cited full-suite run (`tests/test_target_config.py::test_json_schema_chains_property_is_permissive_until_c3_1`); `python3 -c` inspection of the tree confirms `script.properties.artifacts` has no `type` key, only `description` |
| `git status --porcelain` shows changes only under the Deliverables paths | ❌ **unverified as stated** — `tests/test_design_doc.py` and `docs/task-prompts/07-C3.1-prompt.md` also differ; `Z41` records the former and the workflow's prompt stage created the latter |

---

## Deviations observed during recording

- **The full suite was not re-run for this document** — the gate was already recorded for tree `bb86a6eaad9b` by `update-traceability` with the identical `--ignore` scope, so `aidw gate run suite` printed `reused: … (2903 passed in 58.75s)` and the row cites that origin rather than a second paid run.
- **This is a re-run of the recording stage** — an earlier gate run on an older tree (`2ca6f695d59a`) recorded one suite failure in `tests/test_target_config.py::test_json_schema_chains_property_is_permissive_until_c3_1` (`script.artifacts` carried a `type: object` the boundary forbade). On the current tree that node carries only its description and the whole suite passes; nothing in this stage changed code or tests to achieve that.
- **No separate task-scoped run was bought** — `tests/test_chain_registry.py` and the re-baselined schema test were exercised by the cited full-suite invocation; per-file counts are therefore not reported.
- **No lint gate exists in this repository** — the resolved gate block names only `uv sync --frozen`, `uv run --frozen pytest`, `uv run aidw doctor`, `uv run aidw agents validate --strict` and `uv run aidw prompts check`; no linter, formatter or type-checker was added.
- **`tests/test_design_doc.py` changed outside the prompt's Deliverables list** — its Z40 pin was narrowed from a row count to Z40's own evidence because Z41 adds a second `07-C3.1` row; recorded in Z41's gate-impact paragraph.

---

## Non-Goals (NOT implemented)

- ❌ C3.2 — `args:` **keys** are not validated against each workflow's `run()` signature (`inspect.signature`); the `workflows` parameter is accepted and unused (C3.2)
- ❌ C3.3 — no `aidw run --list`, no `--set` parsing or type coercion, no positional arguments
- ❌ C3.4 — `aidw doctor` does not load chains through this validator or warn on unattended gates
- ❌ C4/C5/C6/C7 — no chain engine, no `run_chain`, no chain record, no gate/script dispatch, no resume or `from`, no deletion of `aidw/workflows/run.py`
- ❌ C5.2 — `script.artifacts` shape is not validated (accepted verbatim in the validator and unconstrained in the schema) and C5.3 — `gates` values and the protected-gate rule are not checked
- ❌ No change to `aidw/target_config.py` — `TargetConfig.chains` stays the verbatim declared value (Z38)
- ❌ No resolvers — a well-formed token with an absent value stays exit 4's job (C4)
- ❌ No commit, push or pull request — the /pr stage owns delivery
