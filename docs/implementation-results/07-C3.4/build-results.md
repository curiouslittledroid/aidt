# Build Results — 07-C3.4: Validate chains in `aidw doctor` and warn on unattended gates

**Branch:** `07-C3.4`
**Date:** 2026-12-03
**Spec:** Design 6, Design 8.6 (I1), Design 12.1, Design 17 (Z34, Z36, Z38, Z44, Z47, Z48); `docs/chain-contract.md` §2.2, §7.2, §7.3; `docs/target-repo-config.md`
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** `aidw doctor` now validates the target's `chains:` block and warns on every
(chain, protected gate) a step approves unattended, and the repo-wide `allow_unattended_gates`
lever those warnings name lands as a declared-only `schema_version: 2` key.

| Decision | Why it matters |
|----------|---------------|
| `allow_unattended_gates` is declared-only — never in `ResolvedConfig`, `config_hash` or `aidw config show`, documented default `unset` | Z47 attaches the lever to the declaration, not to resolved behaviour; a resolved default would move the config hash for every repo and conflate "absent" with "declared false" |
| The field is read by a new `_read_declared_bool` (`bool \| None`), not `_read_bool` | `_read_bool` takes `default: bool` and cannot keep "declared", "declared false" and "refused" distinct; C5.3's reader needs the three states apart |
| A bare `allow_unattended_gates:` (YAML null) is one `must be a boolean, got <type>` ERROR, storing `None` | Follows the `enabled:`/`_read_str` precedent rather than `chains:`'s null-is-the-absent-block rule: this key carries a bool, so null is a wrong type |
| `to_dict` re-emits the key only when a bool was stored (`is not None`), not by `chains:`'s `_declared` key-presence rule | Every accepted config round-trips losslessly; the key-presence form would re-emit a refused value as `null` |
| `_check_chains_schema_version` generalized to `_check_schema_version_gated_keys` over `SCHEMA_VERSION_GATED_KEYS = ("chains", "allow_unattended_gates")`, boundary still `< SUPPORTED_SCHEMA_VERSION` | One ERROR per declared key naming that key and both versions; `schema_version: 3` stays refused only by `check_compatibility`'s `>` comparison, never doubled |
| `approved_protected_gates(gates)` in `chain_registry` returns *which* protected gates are `approve`, in `GATE_NAMES` order | Gate-level results let doctor (and C5.3) name the gate; a shared predicate is what stops the warning and the load-time refusal from drifting. No new import — the AST import-set pin stays green |
| The `chains` doctor check is its own line, separate from `target config` and `compat status` | The roadmap pins "one `chains` check line"; the loader's ERRORs (version gate included) stay on `target config` and are never re-reported here |
| One WARN per (chain, protected gate), union taken across the chain's steps first | Two steps approving one gate yield one WARN; one step approving two gates yields two — matching §7.3 and roadmap clarification (d) |
| The WARN is predicate-driven, never flag-conditional | At this task a protected-gate `approve` loads clean whatever the flag says; suppressing the warning when the flag is set would hide exactly the cost the flag accepts |
| A bad `aidw.config.yaml` pointer FAILs the `chains` line with the discovery refusal (`_check_compat` shape) | Never an OK about a config that was not read |

**Where it fits in the roadmap:** the last task of Epic C3 (configurable chains). It depends on
C3.1 (the chain validator) and C2.2 (`chains:`-requires-v2), and it is the first consumer of the
protected-gate predicate. C5.3 consumes both the predicate and `allow_unattended_gates` for the
load-time exit-2 refusal, C4.x builds the engine on the validated block, and C7.1 later deletes
the legacy chain dispatch.

**Scope:** three modules (`aidw/target_config.py`, `aidw/chain_registry.py`, `aidw/doctor.py`),
the schema node and the field-inventory document, their four test modules, and the `design.md`
§17 row Z48 recording the choices the spec left open. It deliberately stops short of validating
`gates:` *values* in the loader, adding the exit-2 refusal, touching the engine, the resume
flags or `script` steps, and it changes no `check_compatibility` boundary, no stage id, prompt,
agent id or CI gate.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/target_config.py` | Modified | Adds `allow_unattended_gates` to `TOP_LEVEL_KEYS` and `TargetConfig` as a declared-only `bool \| None` read by the new `_read_declared_bool`; generalizes the `chains:` v2 gate to `_check_schema_version_gated_keys` over `SCHEMA_VERSION_GATED_KEYS`; `to_dict` emits the key only when a bool was stored |
| `aidw/chain_registry.py` | Modified | Adds `PROTECTED_GATE_NAMES` (`GATE_NAMES` minus `approve-followups`) and the pure `approved_protected_gates(gates)` predicate returning which protected gates are set to `approve`, in `GATE_NAMES` order |
| `aidw/doctor.py` | Modified | Adds the `chains` check: re-reads the declared config (`resolve_config_path` + `load_target_config`), validates through `load_chains(..., workflows=WORKFLOWS)`, FAILs with `format_issues` dotted paths, and emits one WARN per (chain, protected gate) naming the chain, the gate and the `allow_unattended_gates: true` lever |
| `docs/schema/aidw-config.schema.json` | Modified | Adds the top-level `allow_unattended_gates` boolean node with its `schema_version: 2` / declared-only description |
| `docs/target-repo-config.md` | Modified | Adds the field-inventory row (`boolean`, default `unset`, effect naming doctor's WARN and C5.3's load refusal), the declared-only note, and the `schema_version` effect cell naming the second gated key |
| `design.md` | Modified | Appends §17 row Z48 recording the implementation and the prompt-fixed decisions |
| `tests/test_doctor.py` | Modified | New C3.4 cases: invalid chains block FAIL with dotted path, bad pointer FAIL, absent/empty chains OK, protected-gate WARN naming chain/gate/lever, `approve-followups` never warns, two steps one gate → one WARN, one step two gates → two WARNs, no re-check of the version gate |
| `tests/test_chain_registry.py` | Modified | New predicate cases: the protected set, each gate alone, nothing but literal `approve`, both gates in order, purity, a seeded property test, and the unchanged import-set pin |
| `tests/test_target_config.py` | Modified | New key cases: v1 refusal naming key and versions, v2 accepted and round-tripped, v3 refused only by `>`, wrong-type values (string, int, bare null) store `None` and emit nothing, declared-only never reaching the resolved config or hash, updated `TOP_LEVEL_CONFIG_KEYS` and schema agreement |
| `tests/test_target_repo_config_doc.py` | Modified | Re-baselines `EXPECTED_DEFAULTS["allow_unattended_gates"] == "unset"` and the inventory-row type/default/effect assertions |

---

## Verification Results

All five of the repo's gate commands were recorded through `aidw gate run` with the same scope:
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks
--ignore docs/task-prompts` (the four write-targets of this workflow's stages).

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 0.92ms` |
| Build | `uv build --out-dir <tmp>` | ✅ `aidt-1.7.0.tar.gz` and `aidt-1.7.0-py3-none-any.whl` built; gate `build`, tree `711177b4a845`, stage `record-implementation-results`, 2026-12-03T23:31:11Z |
| Test | `uv run --frozen pytest` | ✅ `3004 passed in 49.81s`; gate `suite`, tree `711177b4a845`, stage `update-traceability`, 2026-12-03T23:30:42Z — **reused**, cited not re-run (same key/command/scope/tree; `aidw gate run` reported `reused: gate 'suite' passed ...`) |
| Doctor | `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)`; gate `doctor`, tree `711177b4a845`, stage `record-implementation-results`, 2026-12-03T23:31:17Z (the `chains` line reports `no chains declared`; the 2 warnings are the dirty worktree and the missing `.mcp.json`, both pre-existing) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)`; gate `prompts-check`, tree `711177b4a845`, stage `record-implementation-results`, 2026-12-03T23:31:20Z |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `11 agent config(s): 0 error(s), 0 warning(s)`; gate `agents-validate`, tree `711177b4a845`, stage `record-implementation-results`, 2026-12-03T23:31:20Z |
| Whitespace | `git diff --check` | ✅ clean, exit 0 |
| Lint | — | **unverified** (this repo configures no linter, formatter or type-checker; `AGENTS.md` "Tests" and `design.md` §15 name `pytest` as the only verification) |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3004 | ✅ Pass (`3004 passed in 49.81s`) — gate `suite`, tree `711177b4a845`, stage `update-traceability`, 2026-12-03T23:30:42Z |

The four task-scoped modules are part of this one 3004-test run; no second invocation was made to
obtain a separate subset count, so no subset row is claimed.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `pytest` over the four task test modules (`tests/test_doctor.py`, `tests/test_chain_registry.py`, `tests/test_target_config.py`, `tests/test_target_repo_config_doc.py`) | ✅ covered by the full-suite row above (3004 passed, tree `711177b4a845`) |
| Traceability drift (`uv run --frozen pytest tests/test_design_doc.py tests/test_target_repo_config_doc.py tests/test_workflow_stages_doc.py`) | ✅ `130 passed in 0.82s`; gate `traceability`, tree `711177b4a845`, stage `update-traceability`, 2026-12-03T23:29:49Z (cited, not re-run) |
| `aidw doctor` `chains` line on this repo (no `config.yaml`) | ✅ `chains  no chains declared` — OK, never WARN, exit 0 |
| `allow_unattended_gates` absent from `aidw config show` / `config_hash` | ✅ asserted by `tests/test_target_config.py::test_declared_flag_never_reaches_the_resolved_config_or_config_hash`, green in the suite above |

---

## Deviations observed during recording

- **The suite gate was reused, not re-run** — `aidw gate run suite` reported
  `reused: gate 'suite' passed for tree 711177b4a845 ... by stage 'update-traceability'`. This is
  the same run's recorded observation of the same content (identical key, command and scope), so
  it is cited with its origin rather than paying for a second identical run.
- **No `lint` row can carry a real outcome** — the repo's resolved gate block names five commands
  and none of them is a linter, so the lint row is recorded as unverified with that reason rather
  than as a pass.

---

## Non-Goals (NOT implemented)

- ❌ C5.3's `gates:` value validation in `load_chains` and the exit-2 load-time refusal — the
  predicate is shared but its loader use is C5.3's.
- ❌ C4.x / C5.2 / C6.x — no engine, no step execution, no `--resume`/`--from`, no `script` step.
- ❌ No change to `check_compatibility` or the D10 verdict boundary (stays `>`).
- ❌ No change to `docs/workflow-stages.md`, `uv.lock`, or the three legacy chain names' dispatch.
- ❌ No commit, push or pull request — the `/pr` stage owns delivery.
