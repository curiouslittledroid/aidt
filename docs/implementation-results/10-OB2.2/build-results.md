# Build Results — 10-OB2.2: Provide the query functions

**Branch:** `10-OB2.2`
**Date:** 2026-12-10
**Spec:** `docs/specs/07-quality.md` §16; `docs/specs/run-observability.md` §3.2, §5, §7, §7.1, §12; `docs/specs/08-decisions.md` §17 Z105, Z92/Z93
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Add the four read-side query functions — `summary`, `stats`, `failures` and `active` — to the run-observability index, so the CLI, TUI and HTTP surfaces read one pure view layer over a caller-owned SQLite connection instead of each re-deriving run history.

| Decision | Why it matters |
|----------|---------------|
| Purity is literal: each function takes a caller-owned `sqlite3.Connection` and only SELECTs | `open_db` is a write path (it mkdirs, creates the schema and replaces a corrupt file whole), so a query that reused it would violate §9's command-owned rebuild and duplicate connection/corruption handling (Z105(a)). |
| Each view returns one frozen dataclass with a fixed-key `to_dict()` | The shape is pinned and cannot be edited in place, matching the `Outcome`/`SyncResult` precedent and giving the future `--json` surfaces a deterministic form (Z105(b)). |
| View fields are tuples, not lists | A `list` field on a frozen dataclass is still mutable in place, which (b)'s "cannot be edited in place" forbids; `to_dict()` emits JSON-ready lists. |
| `summary`'s recent window is the last seven UTC calendar days, `today - 6 <= date(created_at) <= today`, with an injectable keyword-only `today` | Seven days counting today, testable at both edges without clock stubbing; day comparison uses SQLite `date(created_at)`, never a raw string comparison or the local `date.today()` (Z105(c)). |
| `failures` is the reason-carrying outcomes `failed`/`blocked`/`aborted`/`interrupted` — never `running` or `succeeded` | A literal "non-`succeeded`" filter would show a live run as a reason-less failure (Z105(d)). |
| `stats` returns all three groupings (by model/day/workflow) in one structure, unrounded; `since`/`until` are inclusive UTC day bounds | §7.1's filters are only `since`/`until`/`repo`, `--metric`/`--by` selection is presentation-only, and §7 pins the model grouping to `SUM(stages.cost_usd)` — a six-decimal presentation rounding would change the number (Z105(f), (iii)). |
| Every structure is deterministically ordered (stat groups ascend by key; failure and active rows newest-first, `(repo_slug, run_id)` breaking ties) | Equal inputs produce byte-equal structures, so presentation layers re-sort without re-querying (Z105(g)). |

**Where it fits in the roadmap:** Phase 10 (Run observability), Epic OB2. It follows OB2.1, which built the SQLite index and `sync`, and it is the query seam that OB3.1 (`runs summary`/`stats`), OB3.2 (`runs failures`/sync and `--json`), OB4.1 (TUI) and OB5.1 (HTTP view) render. The roadmap entry's own checkbox is owned by `I7` and is untouched here.

**Scope:** The read API in `aidw/observability.py`, its tests in `tests/test_observability.py`, the two one-line status repairs the preflight proposed (`docs/specs/07-quality.md` §16 and `docs/specs/run-observability.md`'s header), and the Z105 traceability row's *Implemented* appendix. It deliberately stops short of every CLI/TUI/HTTP surface, lazy sync, missing/corrupt-DB rebuild wiring, any schema, `sync`, classifier, `SCHEMA_VERSION` or `state.json` change, and any dependency or `uv.lock` change.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/implementation-results/10-OB2.2/10-OB2.2-prompt.md` | Created | Task prompt for OB2.2 (committed on the branch). |
| `aidw/observability.py` | Modified | Adds the four pure query functions with their frozen views (`SummaryView`, `StatsView`/`StatGroup`, `FailuresView`/`FailureGroup`/`FailureRun`/`FailureDetail`, `ActiveView`/`ActiveRun`, `OutcomeCount`) and the named rules `RECENT_FAILURE_DAYS`, `FAILURE_OUTCOMES`, `DETAIL_GATE`/`DETAIL_STAGE`; `_stat_groups` returns the bare SQL sums; module docstring now documents the read side. |
| `tests/test_observability.py` | Modified | Adds the query-function coverage: hand-calculated two-repo aggregation, inclusive bounds, the seven-day window at both edges, the reason-carrying failures predicate with the single gate/stage detail, deterministic ordering, purity via an sqlite3 authorizer plus tree/table/file snapshots, frozen containers, the SQL-sum precision pin, and a seeded property. |
| `docs/specs/07-quality.md` | Modified | §16 observability state cell repaired to "In progress — taxonomy and derived index implemented (Phase 10 OB1–OB2); views pending". |
| `docs/specs/run-observability.md` | Modified | Status header repaired to "Partially implemented… the surfaces (§6) are pending". |
| `docs/specs/08-decisions.md` | Modified | Z105 row gains its *Implemented* appendix, the implementation-time readings (i)–(v), the evidence list, the resolved view-shape mismatch and the note closing requirement 4's rounding defect. |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 1ms`, exit 0 (lockfile frozen, no changes) |
| Build | `uv build --out-dir <tmp>` | **unverified** — this repository configures no build step (`AGENTS.md`, "Gates — run exactly these, and only these") and CI builds nothing; the template's example `uv build` row is not a configured gate here, so no build was run rather than an invented one. |
| Test | `uv run --frozen pytest` | ✅ `3629 passed in 71.75s` |
| Doctor | `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)` — warnings: dirty working tree, missing `.mcp.json`. Exit 0. |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ toolkit defaults and resolved repo prompts both `0 error(s), 0 warning(s)`. |
| Whitespace | `git diff --check` | ✅ no output, exit 0. |
| Lint | *(none configured)* | **unverified** — no linter, formatter or type-checker is configured (`AGENTS.md`; `docs/specs/07-quality.md` §15). |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)`, exit 0. |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3629 | ✅ Pass (`3629 passed` in `71.75s`) |
| `tests/test_observability.py` | 55 | ✅ Pass (`55 passed` in `1.41s`) — cited from gate `smoke`, tree `5f6479c0d7eb`, stage `update-traceability`, `2026-12-10T00:26:02Z` (the same tree this run gated, unchanged outside the declared scope) |
| `tests/test_design_doc.py`, `tests/test_workflow_stages_doc.py`, `tests/test_target_repo_config_doc.py`, `tests/test_specs_layout.py`, `tests/test_specs.py` | 153 | ✅ Pass (`153 passed` in `1.16s`) — cited from gate `traceability-doc-guard`, tree `5f6479c0d7eb`, stage `update-traceability`, `2026-12-10T00:26:00Z` (same tree, same scope) |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `summary`/`stats`/`failures`/`active` exposed and pure over a caller-owned connection (sqlite3 authorizer + tree/table/file snapshots) | ✅ `test_the_views_only_select_and_write_nothing` passes; no file, schema, row or `state.json` byte changes from any of the four calls |
| Every view's top-level container is one frozen dataclass (§7.1, Z105(b)) | ✅ `test_each_query_returns_one_frozen_view_dataclass` passes — `failures`/`active` return `FailuresView`/`ActiveView` wrappers |
| `stats` returns `SUM(stages.cost_usd)` without invented rounding (requirement 4) | ✅ `test_stats_preserves_the_sql_sum_precision_for_model_costs` passes — five `0.0000003` stage rows sum to `0.0000015` |
| Window-edge, inclusive-bound, grouping, filter, ordering and NULL-sum assertions on the seeded index | ✅ covered by the green `tests/test_observability.py` run (`55 passed`) |
| Two status-line repairs in place; doc-guard tests green | ✅ the five doc-guard files pass (`153 passed`) |

---

## Deviations observed during recording

- **This is a re-recording against a repaired tree.** The earlier recording of this branch captured a red suite against tree `3e1f616628a2` (`1 failed, 3628 passed`): `stats()` rounded the model-grouped `cost_usd` to six decimals, failing `test_stats_preserves_the_sql_sum_precision_for_model_costs`. The implementation has since removed that rounding and the Z105 row records requirement 4's defect as closed; the gate was therefore re-bought for tree `5f6479c0d7eb` rather than reusing any earlier outcome. No result in this document is carried over from the earlier run.
- **No build step exists to record.** The template carries a Build row, but this repository's conventions name no build command and CI runs none; it is marked unverified rather than substituting an invented `uv build` gate.
- **No pull request exists yet.** `gh pr view 10-OB2.2` returns `no pull requests found for branch "10-OB2.2"`, so the header carries the not-yet-opened note the `/pr` stage replaces.
- **Gate outcomes.** Run here against tree `5f6479c0d7eb` by stage `record-implementation-results`: `suite` passed at `2026-12-10T00:27:47Z` (`3629 passed in 71.75s`), `doctor` passed at `2026-12-10T00:27:50Z` (`26 checks: 0 failed, 2 warning(s)`), `agents-validate` passed at `2026-12-10T00:27:50Z` (`12 agent config(s): 0 error(s), 0 warning(s)`), `prompts-check` passed at `2026-12-10T00:27:51Z` (`resolved repo prompts: 0 error(s), 0 warning(s)`). Cited from earlier stages of this run on the same tree: `smoke` (`55 passed`, `update-traceability`, `00:26:02Z`) and `traceability-doc-guard` (`153 passed`, `update-traceability`, `00:26:00Z`) — both answered `reused`. Scope on every gate: `--ignore docs/architecture --ignore docs/implementation-results --ignore docs/tasks`.

---

## Non-Goals (NOT implemented)

- ❌ OB3.1/OB3.2 (`aidw runs summary|stats|failures|sync`, `--json` on `list`/`show`, lazy sync-on-query, missing-DB rebuild wiring) — no CLI or `aidw/report.py` change (task prompt, explicit non-goals).
- ❌ OB4.1 (TUI, `textual` extra) and OB5.1 (HTTP view) — no dependency added (task prompt).
- ❌ No materialized rollup tables (§5 rules them out), and no change to `sync`, the schema, the classifier, `SCHEMA_VERSION`, or any `state.json` write path (task prompt).
- ❌ No §17 row edits beyond the Z105 *Implemented* appendix, and no §15 coverage-list rewrite — the record/traceability stages own those artefacts (task prompt; the Z105 appendix was written by the traceability stage).
- ❌ No pull request opened and nothing committed or pushed by this stage — the `/pr` stage owns delivery.
