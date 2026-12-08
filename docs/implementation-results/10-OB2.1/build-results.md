# Build Results — 10-OB2.1: Build the SQLite index and `sync`

**Branch:** `10-OB2.1`
**Date:** 2026-12-08
**Spec:** `docs/specs/run-observability.md` §4, §4.1, §5, §8, §9, §12; `docs/specs/05-run-state.md` §9.1, §9.2; `docs/specs/08-decisions.md` §17 (Z84, Z92, Z93, Z94)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Add `aidw/observability.py`, the delete-safe SQLite index of run state that `sync`
populates from every `<repo-slug>/runs/*/state.json` under the whole-root state directory, so the
later `runs summary|stats|failures` views can query derived data instead of re-parsing the tree.

| Decision | Why it matters |
|----------|---------------|
| All eight `runs` totals columns are derived at sync time, with `duration_seconds` the sum of stage durations rather than the `started_at`→`ended_at` span (Z92(a)) | A stage duration measures work; the span also counts gate decisions, human approvals and idle time, so the span would overstate time spent working |
| `sync`'s state-root argument is the whole-root base (`WorkspacePaths.state_root.parent`), not the per-repo `state_root` (Z92(b)) | The walk must visit every `<repo-slug>`; the codebase's per-repo meaning would silently index one repo while claiming to index all |
| `is_active` comes from the read-only `aidw.lock.is_held` probe, never `acquire` (Z92(c)) | `acquire` raises for a live run and takes the lock for a dead one, which would turn sync into a writer |
| The sync lock is the dedicated `<state root>/observability.db.lock`, not a worktree lock (Z92(d)) | Sync is whole-root; a sentinel worktree key would leak a global lock into the per-worktree namespace |
| `repos.root` is the repo's state directory `<state root>/<repo-slug>` (Z92(e)) | One stable value per repo row, rather than a run's recorded `repo_root` worktree that can disagree between runs |
| A corrupt DB is unlinked whole and rebuilt, never repaired with `DROP TABLE` (Z92(f)) | A table-by-table rebuild can leave a half-schema if it fails midway; the JSON tree is the source of truth |
| `last_sync_at` is an ISO-8601 UTC stamp taken at sync start (Z92(g)) | A `state.json` modified while the sync runs then has a later mtime and is re-processed next time |
| Removing a `<repo-slug>` directory removes its `repos` row with its run rows (Z92(h)) | The index mirrors the tree at repo level and no orphan repo row leaks into a per-repo group-by |
| `gate_outcomes.command` is the `list[str]` JSON-encoded into its TEXT column (Z92(i)) | A space-join would corrupt any argument containing a space, such as an `--ignore` path |
| The mtime skip also requires an existing `runs` row, and an incompatible index schema version is replaced whole (Z93(a), Z93(b)) | A restored or copied `state.json` with an old mtime is still indexed, and a rebuildable cache never fails at query time |
| `load`/`load_chain` narrow what they *accept*: a non-object document, a missing identity and a wrong-shaped list or mapping field are refused as `ValueError`, the class the walkers already skip (Z94) | Z93's open §9 edge is closed without widening the catch set to `AttributeError`/`TypeError`; one damaged record is skipped instead of aborting the whole walk |

**Where it fits in the roadmap:** Phase 10 (Run observability), epic OB2 (the derived index). It
consumes the outcome taxonomy and the read-only lock probe from 10-OB1.1/10-OB1.2 and supplies the
DB that OB2.2's pure query functions read; the `aidw runs sync` CLI and lazy sync-on-query belong
to OB3.2, and the CLI/TUI/HTTP views to OB3.1/OB4.1/OB5.1. The Z94 follow-up closes the §9 edge the
`/test` stage found and keeps the same task boundary.

**Scope:** A new stdlib-`sqlite3` module `aidw/observability.py` with the five-table schema, WAL
mode, the whole-root walk, the dedicated sync lock, the eight-column totals derivation, the
mtime-skip/`--full` boundary, run- and repo-level delete-on-rescan, and whole-file corrupt-DB
replacement; a new `tests/test_observability.py`; the `aidw/state.py` shape refusals that make one
damaged run skippable, with their `tests/test_state.py` and `tests/test_chain_state.py` pins; the
matching §9 / §9.2 spec text; and Z93/Z94 rows in `docs/specs/08-decisions.md` §17. It deliberately
stops short of the OB2.2 query/aggregation API, any `aidw runs sync` CLI wiring, any workflow
reading or writing the DB, materialized/rollup tables and any `state.json` schema change
(`SCHEMA_VERSION` stays 1).

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/implementation-results/10-OB2.1/10-OB2.1-prompt.md` | Created | The task prompt for this task, written by the preflight stage |
| `aidw/observability.py` | Created | Opens `<state root>/observability.db` in WAL mode and implements `sync`: the whole-root walk, five-table upserts, eight-column totals derivation, mtime skip/`--full`, delete-on-rescan, corrupt-DB whole-file rebuild and the dedicated sync lock |
| `tests/test_observability.py` | Created | Pins the five tables' row shapes, totals derivation, mtime skip, run/repo delete-on-rescan, corrupt-DB rebuild, read-only `is_active`, dedicated sync lock, no-`state.json`-mutation and a seeded property run |
| `aidw/state.py` | Modified | `load`/`load_chain` and both `from_dict`s refuse a non-object document, a missing run identity and wrong-shaped list/mapping fields as `ValueError`, sharing one `_object_list`/`_object_field` pair (Z94) |
| `tests/test_state.py` | Modified | Adds the non-object, missing-identity and wrong-shape refusals plus `list_runs` skipping one damaged run |
| `tests/test_chain_state.py` | Modified | Adds the chain record's non-object document refusal |
| `docs/specs/run-observability.md` | Modified | §9 defines "unreadable" as whatever `load` refuses, all as `ValueError`, and states the skip set is not widened (Z94) |
| `docs/specs/05-run-state.md` | Modified | §9.2 records the read side's one `ValueError` refusal for every malformed class, with absent fields still defaulting |
| `docs/specs/08-decisions.md` | Modified | §17 gains Z93 (the index implementation and its readings) and Z94 (the `load` shape refusals that close the §9 edge) |

---

## Verification Results

Every row is an observation against this working tree, recorded through the run
(`aidw gate run <key> -- <command>`) with the scope
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks`. Nothing
here is copied from another document or from an earlier run.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 1ms`, exit `0`; a `VIRTUAL_ENV` mismatch warning only (the shell exports `main/.venv`; `uv` used this repo's `.venv`); `uv.lock` untouched |
| Lint | *(no lint command)* | ➖ not applicable — this repo configures no linter, formatter or type-checker (`AGENTS.md`; `docs/specs/07-quality.md` §15: pytest is the only verification) |
| Build | `uv build --out-dir <tmp>` | ✅ Built `aidt-2.1.3.tar.gz` and `aidt-2.1.3-py3-none-any.whl`; `passed: gate 'build' passed for tree e45b363d9dc5 at 2026-12-08T10:36:57Z by stage 'record-implementation-results'` (ran here) |
| Test | `uv run --frozen pytest` | ✅ **`3509 passed in 65.78s (0:01:05)`** — `reused: gate 'suite' passed for tree e45b363d9dc5 at 2026-12-08T10:36:22Z by stage 'update-traceability'` (cited from the run's own recorded gate for this same tree and scope; not re-run here) |
| Doctor | `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)` (dirty working tree, missing `.mcp.json`); `passed: gate 'doctor' passed for tree e45b363d9dc5 at 2026-12-08T10:36:56Z by stage 'record-implementation-results'` (ran here) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)`; `passed: gate 'agents' passed for tree e45b363d9dc5 at 2026-12-08T10:36:55Z by stage 'record-implementation-results'` (ran here) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Toolkit defaults and resolved repo prompts each `0 error(s), 0 warning(s)`; `passed: gate 'prompts' passed for tree e45b363d9dc5 at 2026-12-08T10:36:55Z by stage 'record-implementation-results'` (ran here) |
| Whitespace | `git diff --check` | ✅ exit `0`, no output (ran here) |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3509 | ✅ Pass (`3509 passed in 65.78s (0:01:05)`) — gate `suite`, tree `e45b363d9dc5`, stage `update-traceability`, 2026-12-08T10:36:22Z (reused for this same tree and scope) |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `uv run --frozen pytest tests/test_observability.py` (task prompt's Done-when) | ✅ Pass (`26 passed in 11.54s`) — gate `smoke`, tree `e45b363d9dc5`, stage `record-implementation-results`, 2026-12-08T10:37:15Z (ran here) |
| §9 edge: a structurally unreadable `state.json` does not block the rest | ✅ Pass — `test_structurally_unreadable_state_does_not_block_other_runs` is among the 26 passing tests in the smoke gate |
| `sync` populates all five tables with §4.1's eight-column totals derivation | ✅ Pass (covered by the 26 passing smoke-gate tests) |
| mtime skip, `--full`, run- and repo-level delete-on-rescan, corrupt-DB whole-file rebuild each have a dedicated passing test | ✅ Pass (covered by the 26 passing smoke-gate tests) |
| No `state.json` byte is modified by `sync` | ✅ Pass (`test_sync_modifies_no_state_json_byte` in the smoke gate) |
| `load`/`load_chain` refuse malformed shapes as `ValueError`, and `list_runs` skips one damaged run (Z94) | ✅ Pass — `tests/test_state.py` and `tests/test_chain_state.py` are part of the 3509-test full suite that passed; not run as a separate subset in this stage |

---

## Deviations observed during recording

- **The suite row is a cited reuse, not a fresh run.** The full gate did not re-execute here:
  `aidw gate run suite` printed `reused: gate 'suite' passed for tree e45b363d9dc5 at
  2026-12-08T10:36:22Z by stage 'update-traceability' (3509 passed in 65.78s) [scope excludes:
  docs/architecture, docs/implementation-results, docs/tasks]`. That is this run's own recorded
  observation of identical content outside the declared scope, and the tree id matches every
  other gate row. The build, doctor, agents, prompts and smoke gates ran fresh against the same
  tree.
- **`VIRTUAL_ENV` warning.** Each `uv` invocation printed
  `VIRTUAL_ENV=/Users/phil/software-projects/aidt-workspace/main/.venv ... will be ignored`; the
  commands used this repo's `.venv` and returned the results above. No gate outcome is affected.
- **Gate keys.** `agents validate --strict` and `prompts check` were recorded under the keys
  `agents` and `prompts`; `pr.md` names no key for them, so no key collides with the `suite`,
  `lint` or `build` keys it does name.

---

## Non-Goals (NOT implemented)

- ❌ OB2.2's pure query functions (summary/stats/failures/active) — no read/aggregation API was
  added (`10-OB2.1-prompt.md`, Explicit non-goals)
- ❌ The `aidw runs sync` CLI command and lazy sync-on-query (OB3.2), the CLI views (OB3.1),
  TUI (OB4.1) and HTTP view (OB5.1) — no `aidw/cli.py` wiring (`10-OB2.1-prompt.md`)
- ❌ No workflow reads or writes the DB; `sync` is the only writer and no `state.json` write path
  was added (`10-OB2.1-prompt.md`)
- ❌ No materialized/rollup tables and no state-schema change — `SCHEMA_VERSION` stays 1
  (`10-OB2.1-prompt.md`)
- ❌ No PR opened — the /pr stage owns commit, push and pull-request creation
