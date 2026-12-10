# Build Results — 10-OB2.1a: Fix the `gate_outcomes` identity so a multi-command gate group can be indexed

**Branch:** `10-OB2.1a`
**Date:** 2026-12-10
**Spec:** `docs/specs/run-observability.md` §4, §5, §7.1, §9, §12; `docs/specs/08-decisions.md` §17 (Z92, Z94, Z95, Z97, Z105, Z106)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Replace `gate_outcomes`' primary key with `(repo_slug, run_id, ordinal)` so a
multi-command gate group — the `pr` stage's `lint` gate running `aidw doctor`,
`aidw agents validate --strict` and `aidw prompts check`, two of them in the same second — is
indexed as several rows instead of aborting `sync` with an `IntegrityError`.

| Decision | Why it matters |
|----------|---------------|
| `ordinal INTEGER` sits immediately after `run_id` and is part of the primary key (Z106(b)) | The identity columns are adjacent, so the generated DDL reads like its own primary key the way `stages` does; `key`/`tree`/`at` become ordinary ordering columns |
| `ordinal` is the outcome's **0-based** position in the record's append-ordered list, from `enumerate(record.gate_outcomes)` in `_write_run` (Z106(a)) | "Position in the list" is the list index, so no offset constant exists to drift; it is recomputed on every rescan and never persisted or autoincremented |
| `_gate_details` ends its `ORDER BY` with `g.ordinal ASC` (Z106(c)) | Extends Z105's ascending smallest-wins rule to a total order the SQL itself guarantees now that `at` is no longer in the key: the first-recorded row wins, and its docstring's "`at` is in the primary key" rationale is repaired |
| `INDEX_SCHEMA_VERSION` becomes `"2"` and `_connect` also rejects a DB whose tables exist but whose `meta` table carries no `schema_version` row, separated by the new `_index_tables_exist` (Z106(d)) | `_stored_schema_version` answers `None` for a fresh DB *and* for the cache a rolled-back first sync leaves (DDL committed, `meta` rows rolled back); without the distinction that file raises `OperationalError: no such column: ordinal` forever, contradicting "an old cache rebuilds itself with no migration" |
| The per-run savepoint guard catches `(ValueError, sqlite3.IntegrityError)` and nothing wider | `IntegrityError` is a constraint/data class that boundary validation cannot prevent every instance of (duplicate `stages` names pass `load`, because Z95 validates entries rather than their uniqueness); `sqlite3.ProgrammingError` still escapes so a wrong statement is never mistaken for damaged evidence (Z94/Z97) |

**Where it fits in the roadmap:** Phase 10 (Run observability), epic OB2 (the derived index),
immediately after 10-OB2.1 (which shipped the schema) and before 10-OB2.2 (whose integration
guide L4 hit the abort this task removes). It consumes 10-OB2.1's `_GATE_OUTCOMES`/`_PRIMARY_KEYS`
declarations and the Z95 savepoint precedent, and it unblocks every later `runs summary|stats|
failures` reader that assumes one indexed row per recorded gate outcome (OB3.1/OB3.2).

**Scope:** The identity change in `aidw/observability.py` (DDL declarations, the primary-key
declaration, the schema-version bump, the two old-cache triggers, the failures-detail tie-break,
the per-run catch set and their docstrings) and the re-baselined plus new pins in
`tests/test_observability.py`; the traceability stage appended the final "Implemented" paragraph to
`docs/specs/08-decisions.md` §17 Z106. It deliberately stops short of OB3.1's `runs summary|stats`
CLI and OB3.2's `runs failures|sync` CLI and `--json` flags, of any migration or in-place
`ALTER TABLE` path for old caches, and of any change to `aidw/state.py`'s `load` validation,
`record_gate_outcome` or `merge_gate_outcomes`.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/observability.py` | Modified | `ordinal INTEGER` after `run_id` in `_GATE_OUTCOMES` with `_PRIMARY_KEYS["gate_outcomes"] = ("repo_slug", "run_id", "ordinal")` (DDL, `SCHEMA_STATEMENTS` and `_insert_sql` follow from those two declarations); `INDEX_SCHEMA_VERSION = "2"`; new `_index_tables_exist` and the `stored is None` branch in `_connect` so a meta-less table set is replaced whole while a fresh DB passes untouched; `_write_run` inserts `enumerate(record.gate_outcomes)`; `_walk_repo`'s savepoint guard catches `(ValueError, sqlite3.IntegrityError)`; `_gate_details`'s `ORDER BY` ends `g.ordinal ASC` with its rationale repaired; module and function docstrings updated |
| `tests/test_observability.py` | Modified | `_gate` gains `key`/`tree`/`stage`/`at` keyword arguments; `test_columns_and_primary_keys_are_the_spec_ddl` re-baselined on the exact column order plus `_PRIMARY_KEYS` and an `INDEX_SCHEMA_VERSION != "1"` assertion; eight new tests (three-command and two-row gate groups, the ordinal tie-break in `failures`, both old-cache rebuild states, the fresh-DB guard via a `_discard_db` spy, one `IntegrityError` run with its rows intact, and `ProgrammingError` escaping); `test_sync_property` pins each row's `ordinal` to its list position and `test_views_property`'s red-gate sort key gains `ordinal` |
| `docs/specs/08-decisions.md` | Modified | §17 Z106 gains its "Implemented" paragraph recording what was built, the two implementation-time readings (any-table "tables exist"; the pin asserting a version bump rather than a literal `"2"`) and the recorded gate outcomes — appended by the traceability stage, not by this one |

---

## Verification Results

Every row is an observation against this working tree, recorded through the run
(`aidw gate run <key> -- <command>`) with the scope
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks`. Nothing
here is copied from another document or from an earlier run.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 0.95ms`, exit `0`; `uv.lock` untouched |
| Lint | *(no lint command)* | ➖ not applicable — this repo configures no linter, formatter or type-checker (`AGENTS.md`; `docs/specs/07-quality.md` §15: pytest is the only verification) |
| Build | `uv build --out-dir <tmp>` | ✅ Built `aidt-3.0.2.tar.gz` and `aidt-3.0.2-py3-none-any.whl`; `passed: gate 'build' passed for tree 7deb86010db0 at 2026-12-10T07:07:08Z by stage 'record-implementation-results'` (ran here) |
| Test | `uv run --frozen pytest` | ✅ **`3637 passed in 68.06s (0:01:08)`** — `reused: gate 'suite' passed for tree 7deb86010db0 at 2026-12-10T07:06:32Z by stage 'update-traceability'` (cited from the run's own recorded gate for this same tree and scope; not re-run here) |
| Doctor | `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)` (dirty working tree, missing `.mcp.json`); `passed: gate 'doctor' passed for tree 7deb86010db0 at 2026-12-10T07:07:12Z by stage 'record-implementation-results'` (ran here) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)`; `passed: gate 'agents' passed for tree 7deb86010db0 at 2026-12-10T07:07:11Z by stage 'record-implementation-results'` (ran here) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Toolkit defaults and resolved repo prompts each `0 error(s), 0 warning(s)`; `passed: gate 'prompts' passed for tree 7deb86010db0 at 2026-12-10T07:07:13Z by stage 'record-implementation-results'` (ran here) |
| Whitespace | `git diff --check` | ✅ exit `0`, no output (ran here) |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3637 | ✅ Pass (`3637 passed in 68.06s (0:01:08)`) — gate `suite`, tree `7deb86010db0`, stage `update-traceability`, 2026-12-10T07:06:32Z (reused for this same tree and scope) |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `uv run --frozen pytest tests/test_observability.py` (task prompt's Done-when) | ✅ Pass (`63 passed in 1.58s`) — gate `smoke`, tree `7deb86010db0`, stage `record-implementation-results`, 2026-12-10T07:07:17Z (ran here) |
| A multi-command gate group repeating `(key, tree, at)` indexes every row (ordinals 0,1,2 in list order) with the rest of the tree unaffected | ✅ Pass — `test_a_multi_command_gate_group_indexes_every_outcome_with_its_ordinal` and `test_a_two_row_gate_group_indexes_both_with_ordinals_zero_and_one`; both are among the 63 passing smoke-gate tests |
| The failures detail resolves a `(key, tree, at)` tie to the smallest `ordinal` (first-recorded row) | ✅ Pass — `test_the_failures_detail_breaks_a_gate_tie_on_the_smallest_ordinal` (the same red pair in opposite list order) |
| Both old-cache states rebuild whole with no migration, and a fresh DB is not replaced | ✅ Pass — `test_a_versioned_old_cache_rebuilds_whole_with_the_ordinal_identity`, `test_a_cache_with_tables_but_no_schema_version_row_is_replaced_whole` (a `scratch` sentinel proves whole-file replacement) and `test_a_fresh_db_is_not_treated_as_an_interrupted_build` |
| An `IntegrityError` run counts one `unreadable` with its existing rows intact while `ProgrammingError` escapes | ✅ Pass — `test_a_constraint_violation_is_one_unreadable_run_with_its_rows_intact` (`synced=2, unreadable=1`) and `test_a_programming_error_still_escapes_the_per_run_guard` |
| The DDL pin proves `_PRIMARY_KEYS["gate_outcomes"] == ("repo_slug", "run_id", "ordinal")` with `ordinal` immediately after `run_id` in the column list | ✅ Pass — `test_columns_and_primary_keys_are_the_spec_ddl` asserts the exact §5 column order and the primary-key tuple |
| Purity/fail-closed invariants stay pinned under the new identity | ✅ Pass — `test_sync_modifies_no_state_json_byte`, `test_sync_property` and `test_views_property` are among the 63 passing smoke-gate tests; `tests/test_design_doc.py` is part of the full suite that passed |

---

## Deviations observed during recording

- **The suite row is a cited reuse, not a fresh run.** `aidw gate run suite` printed
  `reused: gate 'suite' passed for tree 7deb86010db0 at 2026-12-10T07:06:32Z by stage
  'update-traceability' (3637 passed in 68.06s (0:01:08)) [scope excludes: docs/architecture,
  docs/implementation-results, docs/tasks]`, and noted `this run already passed this gate for this
  tree`. That is this run's own recorded observation of identical content inside the declared
  scope, and the tree id matches every other gate row. Build, doctor, agents, prompts and smoke
  ran fresh against the same tree.
- **Gate keys.** `agents validate --strict` and `prompts check` were recorded under the keys
  `agents` and `prompts`, and the task-specific file run under `smoke`; `pr.md` names no key for
  them, so no key collides with the `lint`/`build`/`suite` keys it does name.
- **`VIRTUAL_ENV` warning.** Each `uv` invocation printed
  `VIRTUAL_ENV=/Users/phil/software-projects/aidt-workspace/main/.venv ... will be ignored`; the
  commands used this repo's `.venv` and returned the results above. No gate outcome is affected.
- **Change set is uncommitted.** The branch carries one commit (`06898f2 docs: add task prompt for
  10-OB2.1a`); the implementation lives in the working tree (`aidw/observability.py`,
  `tests/test_observability.py`, `docs/specs/08-decisions.md`), so the change set recorded here is
  the tree relative to `main`, as this stage requires.

---

## Non-Goals (NOT implemented)

- ❌ OB3.1 (`aidw runs summary`/`stats` CLI) and OB3.2 (`runs failures`/`sync`, `--json` on
  `list`/`show`) — no CLI surface changed (10-OB2.1a prompt, explicit non-goals).
- ❌ No migration or in-place `ALTER TABLE` path for old caches: `docs/specs/run-observability.md`
  §4 fixes whole-file replacement as the only answer; both old-cache states are replaced whole
  instead.
- ❌ No changes to `aidw/state.py` (`load` validation, `record_gate_outcome`,
  `merge_gate_outcomes`): the ordinal cannot collide because the list is append-only, and adding
  uniqueness validation there is a different contract.
- ❌ No `INSERT OR REPLACE` and no `command` column added to the identity — the entry's Notes
  reject both; the ordinal is the fix.
- ❌ No spec edits: `docs/specs/run-observability.md` §4/§5/§7.1/§9/§12 were already amended at
  preflight; the §17 Z106 "Implemented" note, the roadmap checkbox and this document belong to the
  traceability/record stages.
- ❌ No pull request opened by this stage — the `/pr` stage owns that and replaces the
  "not yet opened" line above.
