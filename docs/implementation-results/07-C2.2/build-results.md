# Build Results — C2.2: Raise the target-config schema to version 2 and gate `chains:` on it

**Branch:** `07-C2.2`
**Date:** 2026-12-01
**Spec:** `design.md` §12.5 (Distribution, version, and compatibility — D9/D10), `design.md` §17 (resolved decisions, rows Z36/Z38), `docs/chain-contract.md` §2.2 (schema version and the `chains:` gate), `docs/migration/EXTRACTION.md` §3.11 (version and compatibility — D10), `docs/tasks/07 - Configurable chains.md` (the C2.2 entry)
**Pull request:** [#205](https://github.com/curiouslittledroid/aidt/pull/205)

## Summary

**Purpose:** Raise `SUPPORTED_SCHEMA_VERSION` to `2` and make a `chains:` declaration below schema version 2 a single loader `ERROR`, so a target config can declare chains without the toolkit having to be forked or guessed at.

| Decision | Why it matters |
|----------|---------------|
| The gate lives in the **loader** (`_check_chains_schema_version`, beside `_flag_unknown`), not in `check_compatibility` | Every consumer (`aidw tasks`, `aidw config show`, the workflow preflight, doctor's `target config`) reads the file through the loader, whereas `check_compatibility` runs only when a toolkit version is passed — a rule placed there would silently accept v1+`chains:` from the inspection commands. The compatibility check stays the pure D10 verdict (E8.3's exactly-one-check invariant). |
| The boundary is `< SUPPORTED_SCHEMA_VERSION`, never `!=` | A `schema_version: 3` file declaring `chains:` is refused by the existing greater-than comparison alone, with exactly one `_schema_version_issue` — the chains error is never doubled onto it (contract §2.2). |
| Declared-ness is **key presence in `raw`, not value**; `to_dict` therefore emits `"chains": None` | A bare `chains:` parses to YAML `null` and is still a declaration. Without the `_declared` presence pattern it would be dropped on reload (E3.1's lossless round-trip); without the presence rule a v1 bare `chains:` would slip through the gate. |
| `chains` is carried **verbatim** (`Any | None`) and stays out of `ConfigDefaults`/`resolve_config`/`ResolvedConfig` | It has no toolkit default and is gated, not resolved. Keeping it out of the resolved mapping means `aidw config show`'s leaves and `config_hash` (`config_identity` hashes `resolved.to_dict()`) do not move. The block shape is C3.1's. |
| `docs/schema/aidw-config.schema.json` gains a deliberately **permissive** `chains` node | The top object sets `additionalProperties: false` and the dataclass↔schema agreement case derives its expected set from `_dataclass_fields(TargetConfig)`, so a field with no matching property would fail that test and make a v2 `chains:` file schema-invalid. The shape stays C3.1's to tighten. |

**Where it fits in the roadmap:** Epic C3 "The chain contract in code", task C2.2 of phase 07 (Configurable chains). It depends on C2.1 (the `aidw_dir` pointer discovery path that reads `schema_version` from the relocated file) and is a prerequisite for C3.1 (the `aidw/chain_registry.py` validator and the `chains:` block shape) and everything after it in the epic (C3.2–C7.x: signature resolution, the chain engine, gate/script steps, resume, `from`, deleting `aidw/workflows/run.py`). It also discharges the §17 row Z36 design requirement; the implementation row is Z38.

**Scope:** `aidw/target_config.py` (the version constant, the `chains` key/field/`to_dict` round-trip, the loader gate), `aidw/doctor.py` (docstring only: `_check_target_config` names the gate), `docs/target-repo-config.md` (v2 row plus the `chains` row), `docs/schema/aidw-config.schema.json`, one `design.md` §17 row, and the drift/behaviour tests. It deliberately stops short of validating the `chains:` block, of any chain runtime, and of dogfooding a config into this repository.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/target_config.py` | Modified | `SUPPORTED_SCHEMA_VERSION = 2`; `chains` added to `TOP_LEVEL_KEYS` and to `TargetConfig` (`Any \| None`, carried verbatim), emitted by `to_dict` on `_declared` presence; new pure `_check_chains_schema_version` loader rule fired before the dataclass is built; module docstring records the deliberate loader-vs-`check_compatibility` exception. |
| `aidw/doctor.py` | Modified | `_check_target_config`'s docstring names the `chains:` gate as one of the loader `ERROR`s that FAIL the `target config` line, and states that `_check_compat` keeps reporting OK for that same file. No logic change. |
| `docs/target-repo-config.md` | Modified | `schema_version` row documents `SUPPORTED_SCHEMA_VERSION` `2`, the `chains:` requirement and the legibility-not-safety rationale; new `chains` row (type `mapping`, default `unset`, requires `schema_version: 2`, declared-only/never resolved); the container note marks `chains` as the declared-only exception. |
| `docs/schema/aidw-config.schema.json` | Modified | Permissive top-level `chains` property (`type: object`, no `additionalProperties: false`, no fixed keys) so the dataclass↔schema agreement stays truthful until C3.1 tightens the shape. |
| `design.md` | Modified | One appended §17 row, Z38, recording requirement 3's prompt-fixed choices (loader placement, `< 2` boundary) and the round-trip/declared-ness rules. |
| `tests/test_target_config.py` | Modified | New v1+`chains` refusal cases (including bare `chains:`), v1-without-`chains:` unchanged, v2 load/round-trip (including `"chains": None`), v3 refused by the `>` comparison only, no-chains/code-built compatible, `chains` never reaching `ResolvedConfig`/`config_hash`, the refusal-is-an-`Issue` purity case, the gate property test, and the permissive-schema case; `test_supported_schema_version_is_one` re-baselined to `_is_two` and the `2`-as-refused pins moved to `3`. |
| `tests/test_doctor.py` | Modified | New `target config`-FAIL/`compat status`-OK case for v1+`chains:`, the v2-both-OK case and the v3-compat-FAIL case; `COMPAT_STATUS_CASES`/`INCOMPATIBLE_CONFIG_CASES` `newer-schema` params, the evaluation-count fixture and the both-errors fixture re-baselined from `2` to `3`. |
| `tests/test_target_repo_config_doc.py` | Modified | `EXPECTED_DEFAULTS["chains"] == "unset"`, plus two cases pinning the `schema_version` row's `2`/legibility rationale and the `chains` row's type/default/v2 requirement. |
| `tests/test_cli.py` | Modified | Two cases proving `aidw config show` and `aidw tasks` refuse a v1+`chains:` config at the loader boundary with the gate's message, not "unknown key `chains`". |
| `tests/test_prompt_workflow_preflight.py` | Modified | The two `schema_version: 2`-as-refused fixtures moved mechanically to `3` (E3.3 refusal tests follow the declared/newer values). |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 0.46ms` (gate `install`, tree `4d286915c5b9`) |
| Build | `uv build --out-dir <mktemp -d>` | ✅ `aidt-1.7.0.tar.gz` and `aidt-1.7.0-py3-none-any.whl` built (gate `build`, tree `4d286915c5b9`) |
| Test | `uv run --frozen pytest` | ✅ `2820 passed in 49.97s` — **cited, not re-run here**: `reused: gate 'suite' passed for tree 4d286915c5b9 at 2026-12-01T22:41:34Z by stage 'update-traceability' (2820 passed in 49.97s)`, identical scope (`docs/architecture`, `docs/implementation-results`, `docs/task-prompts`, `docs/tasks` excluded) |
| Doctor | `uv run --frozen aidw doctor` | ✅ `25 checks: 0 failed, 2 warning(s)` (gate `doctor`, tree `4d286915c5b9`); warnings are `git` (dirty working tree) and `mcp config` (`.mcp.json` absent), both pre-existing |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `11 agent config(s): 0 error(s), 0 warning(s)` (gate `agents`, tree `4d286915c5b9`) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)` (gate `prompts`, tree `4d286915c5b9`) |
| Whitespace | `git diff --check` | ✅ no output, exit 0 |
| Lint | *(none configured)* | **unverified** — this repo configures no lint, formatter or type-checker (`AGENTS.md`: "`pytest` is the only verification"); there is no command to run. |

Every `aidw gate run` above used the same scope: `--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`.

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 2820 | ✅ Pass (`2820 passed in 49.97s`) — cited from gate `suite`, tree `4d286915c5b9`, at `2026-12-01T22:41:34Z` by stage `update-traceability` |
| Task-scoped files (`tests/test_target_config.py tests/test_doctor.py tests/test_target_repo_config_doc.py`) | 378 | ✅ Pass (`378 passed in 5.87s`) — gate `task-scoped`, tree `4d286915c5b9`, at `2026-12-01T22:42:49Z`, run once |

Per-file counts inside the full-suite run are not reported: the suite outcome is a recorded
gate citation rather than a local invocation, so no per-file breakdown was available and no
second suite run was bought to manufacture one.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `SUPPORTED_SCHEMA_VERSION == 2`; `check_compatibility` still refuses only `> 2` with the existing message | ✅ covered by the task-scoped run (`tests/test_target_config.py::test_supported_schema_version_is_two`, the new v3 case) |
| v1+`chains:` refused with exactly one error naming `chains`, `1`, `2`; v1 without `chains:` loads unchanged | ✅ covered by the task-scoped run |
| `aidw doctor` reports v1+`chains:` on `target config` (FAIL) while `compat status` stays OK | ✅ covered by the task-scoped run (`tests/test_doctor.py::test_c22_v1_with_chains_fails_target_config_while_compat_status_stays_ok`) |
| `docs/target-repo-config.md` documents v2 and `chains`; doc drift test green | ✅ covered by the task-scoped run (`tests/test_target_repo_config_doc.py`) |
| Schema-agreement cases stay green with the permissive `chains` property | ✅ covered by the task-scoped run (`tests/test_target_config.py::test_json_schema_chains_property_is_permissive_until_c3_1` and the `top` agreement case) |
| Purity/fail-closed: the gate is a pure `Issue`, never a raise; no traceback or silent fallback | ✅ covered by the task-scoped run (`::test_the_chains_gate_refusal_is_an_issue_not_an_exception_and_is_stable`) |
| `git status --porcelain` shows changes only under the Deliverables paths | ❌ **unverified as stated** — `tests/test_cli.py` and `tests/test_prompt_workflow_preflight.py` are also modified (see deviations below); every changed path is covered by the design row Z38 and the task's traps |

---

## Deviations observed during recording

- **Two test files changed outside the prompt's Deliverables list** — `tests/test_prompt_workflow_preflight.py` was named in the prompt's traps (its `schema_version: 2`-as-refused pins had to move to `3`) and `tests/test_cli.py` was not named at all; it gained two cases (`config show`, `tasks`) proving the loader refusal reaches the inspection commands. Both are recorded in design §17 Z38's file list. No source, config or document outside the deliverable list was touched.
- **The full suite was not re-run for this document** — the gate was already recorded for tree `4d286915c5b9` by `update-traceability` with the identical `--ignore` scope, so `aidw gate run suite` reported `reused: … (2820 passed in 49.97s)` and the row cites that origin rather than a second paid run.
- **No lint gate exists in this repository** — the resolved gate block names only `uv sync --frozen`, `uv run --frozen pytest`, `uv run aidw doctor`, `uv run aidw agents validate --strict` and `uv run aidw prompts check`; `AGENTS.md` states a linter/formatter/type-checker must not be added inside an unrelated task, so no lint row reports a run.
- **The PR was opened manually, outside the workflow** — the `implement` run withheld `/pr` on the Deliverables-path criterion above, so the branch was committed, pushed and opened by hand as [#205](https://github.com/curiouslittledroid/aidt/pull/205). The blocking criterion was a literal path-scope check, not a test or behaviour failure: all task-scoped and full-suite runs were green before delivery.

---

## Non-Goals (NOT implemented)

- ❌ C3.1 — no `aidw/chain_registry.py`, no `chains:` block-shape validation in `target_config.py`, no `stage_registry` import into the config layer (the next task)
- ❌ C3.2–C7.x — no signature resolution, chain engine, gate/script step execution, resume/`from`, and no deletion of `aidw/workflows/run.py` (separate tasks)
- ❌ C7.2 — no `aidw.config.yaml` dogfooding in this repository; this repo still has no target config, so `aidw doctor` reports `absent`
- ❌ `docs/chain-contract.md` untouched (it already states the rule; C2.2 implements it)
- ❌ No new checker, status vocabulary, prompt/agent id, CLI surface or CI gate
- ❌ No workflow-opened pull request — the `/pr` stage was withheld by the run's `Fail` verdict; [#205](https://github.com/curiouslittledroid/aidt/pull/205) was opened manually instead
