# Build Results — C3.2: Resolve `args:` against the real workflow signature

**Branch:** `07-C3.2`
**Date:** 2026-12-03
**Spec:** `design.md` §8.6 (the chain layer — the `gates:` channel and why `args:` must not set a gate parameter), `design.md` §17 (resolved decisions — rows Z32, Z41, Z42 and the appended Z43), `docs/chain-contract.md` §4.2 (`args:` are validated against the workflow signature, including the engine-supplied exclusion), `docs/tasks/07 - Configurable chains.md` (the C3.2 entry)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Consume the `workflows` seam C3.1 left inert and make `load_chains` validate every `workflow` step's `args:` keys against that workflow's real `run()` signature, so an unknown or engine-supplied key becomes a load-time `ERROR` issue instead of a `TypeError` mid-chain.

| Decision | Why it matters |
|----------|---------------|
| The accepted set is `frozenset(inspect.signature(run).parameters) - ENGINE_SUPPLIED`, derived in exactly one function (`_accepted_args`) | Keeps the rule one-directional (Z32/§4.2): a chain may pass any subset of the keywords, the workflow's defaults fill the rest, and a growing signature keeps loading. No call site re-derives the subtraction. |
| `ENGINE_SUPPLIED` is a module-level `frozenset` of exactly the nine caller-owned names (`repo`, `aidt`, `workspace`, `approve_all`, `skip_gates`, `deny_gates`, `gate_default`, `dry_run`, `stream`) | Those nine are assigned by the engine/invocation; accepting one would collide with the engine's own keyword, bypass a gate policy (§7.3) or record a `succeeded` step for a run that never happened. |
| `GATE_PARAMETERS` names the four gate subset, and a refusal of one points at the step's `gates:` key | §7.2 is the only channel that may set a gate outcome; the message must send the reader there rather than leave them guessing. |
| Refusal is the single check `key not in` the derived set, one `Issue` per key on `chains.<chain>.steps[i].args.<key>` | Both refusal kinds (unknown keyword, engine-supplied) are the same check, so `review` (which lacks `skip_gates`/`deny_gates`/`gate_default`) needs no special case; the exact `…args.<key>` path keeps `format_issues` output uniform with the value-token errors. |
| A `workflow:` name declared in `DEFAULTS` but absent from the injected mapping raises `ChainFieldError` eagerly | A caller that omits a workflow it declared has broken its own contract; there is no config edit that fixes it. The non-`DEFAULTS`-name `Issue` still fires first, so a renamed workflow stays exit 2 rather than a traceback. |
| The accepted sets are pinned in `tests/test_chain_registry.py` as hand-calculated literals (`ACCEPTED_BY_WORKFLOW`), never derived live from `inspect.signature` | A live comparison would move both sides together when a signature grows and pass silently, voiding the growth rule; a literal fails loudly until it is deliberately updated. |

**Where it fits in the roadmap:** Epic C3 ("The chain contract in code"), phase 07 (Configurable chains), second task after C3.1. It depends on C3.1 (the frozen models, the fail-closed validator and the `workflows` seam) and on the contract text landed by PR #209 (`docs/chain-contract.md` §4.2 exclusion paragraph, `design.md` §17 Z42). C3.3 (`--list`/typed `--set`) and C3.4 (doctor chain validation), C4 the engine (`run_chain`, argument binding) and C5 (gate/script steps) build on the validated `ChainDefinition` this task completes.

**Scope:** Two source/test files gain the signature-validation behaviour (`aidw/chain_registry.py`, `tests/test_chain_registry.py`) and one appended `design.md` §17 row (Z43) records the implementation. It stops short of resolving or coercing `args:` **values** (C4), of any CLI surface (`--list`, `--set`), of `gates:` values and the protected-gate rule (C5.3), of widening any `run()` signature, and of touching the JSON schema, `docs/target-repo-config.md` or any prompt/agent/stage/CI gate.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/task-prompts/07-C3.2-prompt.md` | Created | The task prompt, committed by the workflow's prompt stage; not authored by this task's implementation. |
| `aidw/chain_registry.py` | Modified | Adds `inspect`, `ENGINE_SUPPLIED`, `GATE_PARAMETERS`, the `_accepted_args`/`_workflow_run`/`_check_args_keys` functions and threads the `workflows` mapping down through `_parse_chain`/`_parse_steps`/`_parse_step` to the `workflow` `args:` handling. 1210 lines. |
| `design.md` | Modified | One appended §17 row, Z43, recording the implementation and the prompt-fixed decisions (one `_accepted_args`, the nine-name exclusion, the `gates:` pointer, one-directional validation, the eager `ChainFieldError`, the fixture re-baseline). Z42 and §4.2 are untouched. |
| `tests/test_chain_registry.py` | Modified | Re-baselines `VALID_CHAINS`/`_load` and the pinned seam/import/token tests, and adds the §4.2 cases: unknown arg, all nine engine-supplied names (with the `gates:` pointer for the four), the hand-calculated accepted-key table for all five workflows, the synthetic signature-growth case, the missing-mapping `ChainFieldError` case and the one-issue-per-key case. 1851 lines. |

---

## Verification Results

Every `aidw gate run` below used the same scope: `--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`, against tree `f93bc3ce5770`.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 0.46ms` (gate `install`, tree `f93bc3ce5770`, 2026-12-03T11:44:50Z) |
| Build | `uv build --out-dir <mktemp -d>` | ✅ `aidt-1.7.0.tar.gz` and `aidt-1.7.0-py3-none-any.whl` built (gate `build`, tree `f93bc3ce5770`, 2026-12-03T11:44:53Z) |
| Test | `uv run --frozen pytest` | ✅ `2924 passed in 58.99s` (gate `suite`, tree `f93bc3ce5770`, 2026-12-03T11:45:55Z) |
| Doctor | `uv run --frozen aidw doctor` | ✅ `25 checks: 0 failed, 2 warning(s)` (gate `doctor`, tree `f93bc3ce5770`, 2026-12-03T11:46:00Z); the warnings are `git` (dirty working tree) and `mcp config` (`.mcp.json` absent), both pre-existing |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `11 agent config(s): 0 error(s), 0 warning(s)` (gate `agents`, tree `f93bc3ce5770`, 2026-12-03T11:45:59Z) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)` (gate `prompts`, tree `f93bc3ce5770`, 2026-12-03T11:45:59Z) |
| Whitespace | `git diff --check` | ✅ no output, exit 0 |
| Lint | *(none configured)* | **unverified** — this repo configures no lint, formatter or type-checker (`AGENTS.md`: "`pytest` is the only verification"); there is no command to run. |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 2924 | ✅ Pass (`2924 passed in 58.99s`) — gate `suite`, tree `f93bc3ce5770`, 2026-12-03T11:45:55Z |
| `tests/test_chain_registry.py` / `tests/test_design_doc.py` | — | **not separately counted** — both modules are part of the single full-suite invocation; no second run or subset run was bought to manufacture a per-file count |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| Unknown arg refused: one `Issue(ERROR, …)` on `chains.deliver.steps[0].args.phase` naming the step, key and accepted set | ✅ covered by the full-suite run (`tests/test_chain_registry.py::test_an_args_key_the_workflow_does_not_accept_is_refused`) |
| Each of the nine engine-supplied names refused in its own issue; the four gate parameters name `gates:` | ✅ covered by the full-suite run (`::test_the_engine_supplied_set_is_the_nine_names`, `::test_each_engine_supplied_arg_is_refused_in_its_own_issue`, `::test_every_engine_supplied_name_has_a_declaring_workflow_case`) |
| `review` accepts exactly `{pr, strict, force_model}`; a gate parameter it lacks is still refused | ✅ covered by the full-suite run (`::test_a_gate_parameter_review_does_not_declare_is_still_refused`, `::test_the_accepted_key_table_is_hand_calculated_for_all_five_workflows`) |
| Hand-calculated accepted-key table pinned for all five real signatures | ✅ covered by the full-suite run (`::test_the_accepted_key_table_is_hand_calculated_for_all_five_workflows`) |
| Synthetic signature growth moves the derived set and the loader follows | ✅ covered by the full-suite run (`::test_a_synthetic_growth_moves_the_derived_set_and_the_loader_follows`) |
| `inspect.signature` is confined to `_accepted_args`; the module's import set admits only `inspect` | ✅ covered by the full-suite run (`::test_signature_inspection_is_confined_to_accepted_args`, `::test_the_module_imports_only_config_and_stage_registry`) |
| Missing `workflows` entry raises `ChainFieldError`, eagerly, while a renamed workflow stays an `Issue` | ✅ covered by the full-suite run (`::test_a_declared_workflow_absent_from_the_injected_mapping_raises`, `::test_the_missing_mapping_raise_is_eager_but_a_renamed_workflow_is_an_issue`) |
| One issue per offending key, never aggregated, never a shortened chain | ✅ covered by the full-suite run (`::test_an_args_key_issue_is_one_per_key_never_aggregated`) |
| Purity and no mutation of the declared block with the real injected mapping | ✅ covered by the full-suite run (`::test_load_chains_is_pure_and_does_not_mutate_the_declared_block`, `::test_load_chains_property`) |

---

## Deviations observed during recording

- **`docs/chain-contract.md` §4.2 was not modified by the implementation** — the roadmap entry lists it as a deliverable, but the task prompt states the exclusion paragraph already landed via PR #209 and must not be re-added or reworded. The tree therefore carries the contract text unchanged, and the implementation files are exactly the three under `aidw/`, `design.md` and `tests/`.
- **No separate task-scoped pytest run was bought** — the prompt's task-scoped `tests/test_chain_registry.py` / `tests/test_design_doc.py` check is exercised by the single full-suite invocation; per-file counts are therefore not reported.
- **No lint gate exists in this repository** — the resolved gate block names `uv sync --frozen`, `uv run --frozen pytest`, `uv run aidw doctor`, `uv run aidw agents validate --strict` and `uv run aidw prompts check`; no linter, formatter or type-checker was added.

---

## Non-Goals (NOT implemented)

- ❌ C3.3 — no `aidw run --list`, no typed `--set` parsing or coercion (C3.3)
- ❌ C3.4 — `aidw doctor` does not load or validate chains through this module (C3.4)
- ❌ C4.2 — no token **value** resolution, no exit 4 for a well-formed token with an absent value, no `run()` invocation; this task validates `args:` **keys** only (C4.2)
- ❌ C5.3 — `gates:` values (`approve|deny|ask`) and the protected-gate rule are not implemented; the refusal only *names* the `gates:` key (C5.3)
- ❌ No `run()` signature is widened — the chain is a caller, not a reason to change a workflow (C4.2's rule)
- ❌ No change to `docs/schema/aidw-config.schema.json` or `docs/target-repo-config.md`
- ❌ No reword of `docs/chain-contract.md` §4.2's heading or exclusion paragraph (landed via PR #209)
- ❌ No dependency added — `uv.lock` untouched
- ❌ No commit, push or pull request — the /pr stage owns delivery
