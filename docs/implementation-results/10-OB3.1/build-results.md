# Build Results — 10-OB3.1: Ship `aidw runs summary` and `stats`

**Branch:** `10-OB3.1`
**Date:** 2026-12-10
**Spec:** docs/specs/run-observability.md §4.1, §6.2, §7, §7.1, §9, §11 (AC-1, AC-2, AC-5), §12; docs/specs/06-configuration.md §14; docs/specs/08-decisions.md §17 Z107
**Pull request:** #292 — https://github.com/curiouslittledroid/aidt/pull/292

## Summary

**Purpose:** Add the `summary` and `stats` views to the existing flat `aidw runs` command, rendering the shipped `SummaryView`/`StatsView` from `aidw/observability.py` (`docs/specs/06-configuration.md` §14, `docs/specs/run-observability.md` §7).

| Decision | Why it matters |
|----------|---------------|
| Both actions attach flat to `runs`; `stats`'s options are declared on the shared command | Keeps `GlobalOptionsGroup` and `misplaced_global_option` on their top-level-command map and keeps bare `aidw runs`/`list`/`show`/`resume`/`summary` parseable (§6.2, Z107(a)) |
| Per-action validity is checked in the command body, not by Typer-required options | A Typer-required `--by` would fail every other action at parse time; `stats` without `--by` and `summary --json` exit 2 from the body instead (Z107(a), Z107(h)) |
| `--repo` on `runs` is `stats`'s slug filter and never feeds target resolution | Redeclares the global spelling like `exec` does; non-`stats` actions still exit 2 with the corrected global placement (`aidw --repo <dir> runs …`) (Z107(b)) |
| `stats --json` always emits the full `StatsView.to_dict()` | `--by`/`--metric` are presentation only, so the JSON shape is pinned and byte-identical under any selection (Z107(c), AC-2) |
| Reads use the new read-only `open_db_readonly`, never `open_db` | `open_db` is the write path whose whole-file replacement must not run while a peer holds the sync lock (§4, §9, Z107(e)) |
| "Empty root" is `run_count(conn) == 0`, not an empty `SummaryView` | A root with only >7-day-old runs has an empty today-picture but is not empty; it prints the zero-today picture, not `no runs` (Z107(g), Z108(d)) |
| Lazy sync wired into both views | A missing or stale index must not show an empty index while runs exist (§4.1, §9, AC-5, Z107(d)) |

**Where it fits in the roadmap:** First entry of Epic OB3 (CLI views), depending on OB2.1/OB2.2's derived index and query functions and on the Z107 preflight decisions. It is the surface OB3.2 extends with `failures`/`sync` and `--json` on `list`/`show`, and the data path OB4.1's TUI and OB5.1's HTTP view consume later.

**Scope:** `aidw/cli.py` (`summary`/`stats` actions, options, per-action validation, lazy-sync wiring, shared corrected-placement formatter), `aidw/report.py` (`summary_lines`/`stats_lines` and the single grouping/metric vocabulary), `aidw/observability.py` (three pure read primitives: `is_stale`, `run_count`, `open_db_readonly` plus `IndexUnavailable`), and `tests/test_cli.py`. It deliberately stops at the two views: no `runs failures`/`sync` command, no `--json` on `list`/`show`/`summary`, no TUI, no HTTP page, and no re-decision of the Z107 seams.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/cli.py` | Modified | Adds `summary`/`stats` as flat `runs` actions with their options, per-action usage validation, `--repo` slug filter, lazy-sync wiring with the two stderr notes and the exit-1 refusal, and the shared `corrected_placement_message` formatter. |
| `aidw/report.py` | Modified | Adds `summary_lines`/`stats_lines` text renderers plus `STATS_GROUPINGS`/`STATS_METRICS`/`STATS_METRIC_ALL`, the single vocabulary shared with the CLI's validation; formatting only, no aggregate re-rounding. |
| `aidw/observability.py` | Modified | Adds the pure read primitives `is_stale`, `run_count` and `open_db_readonly` (with `IndexUnavailable`) so §7.1's one-query-path rule holds and no surface implements SQL or a write open itself. |
| `tests/test_cli.py` | Modified | Hand-calculated summary/stats text and `--json` cases over a seeded tree, empty/old-only roots, `--repo` filter versus non-`stats` refusal, lazy sync (missing/stale/fresh), lock-timeout stale read, skipped-damaged-run note, usage-error exits, AC-5 DB deletion, and seeded property runs. |
| `docs/specs/08-decisions.md` | Modified | Appends row Z108 recording the implementation-time readings the spec left to the code (helper seat/signatures, `mode=ro`, empty-root rule, `summary` ignoring stats-only selectors, shared placement formatter); traceability stage. |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 0.72ms`) |
| Build | `uv build --out-dir <tmp>` | ✅ Pass (sdist `aidt-3.0.2.tar.gz` and wheel `aidt-3.0.2-py3-none-any.whl` built) |
| Test | `uv run --frozen pytest` | ✅ Pass (`3668 passed in 66.24s (0:01:06)`) |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`26 checks: 0 failed, 2 warning(s)` — branch dirty; missing `.mcp.json`) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass (`12 agent config(s): 0 error(s), 0 warning(s)`) |
| Whitespace | `git diff --check` | ✅ Pass (exit 0, no output) |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3668 | ✅ Pass (`3668 passed in 66.24s (0:01:06)`) |
| `tests/test_cli.py` (collected from the same tree) | 198 | ✅ Pass (all cases are inside the full-suite run above; collection count only, no second run) |

### Task-specific verification gates

Each row is covered by the single full-suite run above against tree `5a967331c49d`; no subset was re-run.

| Gate | Status |
|------|--------|
| Summary text shows today's counts, active runs, recent failures and today's cost | ✅ `test_runs_summary_prints_todays_picture`, `test_runs_summary_lists_a_live_run_as_active_never_as_a_failure` |
| Stats text renders the selected `--by` grouping and `--metric` columns over the full view | ✅ `test_runs_stats_text_renders_the_selected_grouping_and_columns`, `test_runs_stats_filters_by_repo_and_inclusive_day_bounds` |
| `stats --json` is the full `StatsView` dict, byte-identical under any selection | ✅ `test_runs_stats_json_is_the_full_view_whatever_the_selection` |
| Empty root prints literal `no runs`; old-only root prints the zero-today picture | ✅ `test_runs_summary_on_an_empty_root_prints_the_literal_no_runs`, `test_runs_summary_on_a_root_with_only_old_runs_prints_the_zero_today_picture` |
| `--repo` is `stats`'s slug filter; non-`stats` `--repo` exits 2 naming the global placement; global `--repo` still resolves the target | ✅ `test_a_repo_flag_on_a_non_stats_action_is_the_global_placement_usage_error`, `test_the_global_repo_flag_before_the_subcommand_still_selects_the_target`, `test_stats_repo_slug_filter_does_not_change_global_target_resolution` |
| Help and unknown-action message name `summary`/`stats`; shared options stay parseable on non-`stats` actions | ✅ `test_runs_help_and_unknown_action_name_the_observability_actions`, `test_shared_runs_view_options_remain_parseable_on_non_stats_actions` |
| Missing/stale index syncs first; fresh index does not; lock timeout reads existing rows with one stderr note; unopenable index exits 1 | ✅ `test_each_view_syncs_lazily_when_the_index_is_missing_or_stale`, `test_a_view_reads_the_existing_index_when_a_peer_holds_the_sync_lock`, `test_a_view_exits_one_when_the_index_cannot_be_opened_at_all` |
| A damaged run skipped by the lazy sync is named once on stderr, stdout/JSON unchanged | ✅ `test_a_lazy_sync_that_skips_a_damaged_run_names_it_on_stderr` |
| Usage errors (`stats` without `--by`, malformed `--since`, invalid `--by`/`--metric`, `summary --json`) exit 2 without a traceback | ✅ `test_runs_view_usage_errors_exit_two_without_a_traceback` |
| AC-5: deleting the index reproduces identical stdout and moves no `state.json` byte | ✅ `test_deleting_the_index_reproduces_identical_output_and_moves_no_state_byte` |

### Verification after delivery (review follow-ups and the CI fix)

The rows above record the delivery stage's run against tree `5a967331c49d`. Everything after
that — review follow-ups #294/#295/#296/#297, the CI-only help-assertion fix and the §9
read-guard refinement — landed on the same branch, so the current head's own numbers are
recorded here from a fresh full-suite run against the code they describe (same commands, no
result carried over):

| Step | Command | Result |
|------|---------|--------|
| Test | `aidw gate run suite -- uv run --frozen pytest` | ✅ Pass (`3681 passed in 71.52s (0:01:11)`; gate `suite` recorded for tree `687482368644` at `2026-12-10T12:29:48Z`, stage `cli`) |
| Test (CI colour env) | `GITHUB_ACTIONS=true uv run --frozen pytest` | ✅ Pass (`3681 passed in 73.72s (0:01:13)`) — the environment that failed the check on `5adf78a` |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`26 checks: 0 failed, 2 warning(s)` — branch dirty; missing `.mcp.json`) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) |
| Agents validate | `uv run aidw agents validate --strict` | ✅ Pass (`12 agent config(s): 0 error(s), 0 warning(s)`) |

`tests/test_cli.py` now collects 204 cases (was 198). The rows the follow-ups added or
hardened, each verified to fail when its fix is reverted:

| Finding | Test(s) | Mutation that fails it |
|---|---|---|
| #294 — a v1 cache whose stamp is fresh still rebuilds | `test_a_view_heals_a_v1_index_whose_stamp_is_fresh`, `tests/test_observability.py::test_is_stale_fails_open_toward_rebuild_on_a_version_mismatch` | drop `is_stale`'s schema-version check → `assert obs.is_stale(base) is True` fails |
| #295 — the lock-timeout reader refuses a v1 cache cleanly | `test_a_view_locked_out_of_a_v1_index_exits_one_instead_of_a_traceback` | revert the probe to `SELECT 1 FROM runs LIMIT 1` → uncaught `OperationalError: no such column: g.ordinal` |
| #296 — the read-only open rejects any missing index table | `test_a_view_exits_one_when_an_index_table_is_missing`, `tests/test_observability.py::test_readonly_open_rejects_any_missing_index_table` (parametrized over `obs.TABLES`) | same revert → uncaught `OperationalError: no such table: stages` |
| #297 — the stats sibling proves the same rebuild | `test_stats_json_also_rebuilds_a_fresh_v1_index` | drop the version check → the healed `meta.schema_version` assertion fails |
| §9 residue: a read that fails after the probe still refuses | `test_a_view_read_that_fails_mid_render_exits_one_instead_of_a_traceback`, `tests/test_observability.py::test_read_guard_translates_driver_errors_but_not_a_code_defect` | drop `observability.read_guard` from `_print_summary`/`_print_stats` → `OperationalError('no such column: r.cost_usd')` escapes with empty stderr |

No gate was skipped, and no recorded row above was edited: the delivery-stage numbers stand
as they were observed, and this section is the later run's record beside them.

---

## Deviations observed during recording

- **No `lint` gate exists in this repo** — `AGENTS.md` names `uv sync --frozen`, `uv run --frozen pytest`, `uv run aidw doctor`, `uv run aidw agents validate --strict` and `uv run aidw prompts check`, so those are the gates recorded, plus the template's `uv build` and `git diff --check`; no lint command was invented.
- **The `suite` gate was cited rather than re-run** — `aidw gate run suite` reported `reused: gate 'suite' passed for tree 5a967331c49d at 2026-12-10T08:42:16Z by stage 'update-traceability' (3668 passed in 66.24s (0:01:06)) [scope excludes: docs/architecture, docs/implementation-results, docs/tasks]`. This is the same tree the other gates ran against (`5a967331c49d`); the recorded observation is cited with its origin instead of buying the suite twice.
- **`tests/test_cli.py` was not run a second time** — its 198 collected cases are part of the full-suite run above; only the collection count was taken.

---

## Non-Goals (NOT implemented)

- ❌ OB3.2: `runs failures`, `runs sync`, `--json` on `list`/`show`, and extending lazy sync to those views (task prompt; roadmap OB3.2) — left for the next entry, its roadmap block untouched.
- ❌ OB4's `dashboard` TUI and OB5's `dashboard serve` HTTP view (task prompt; roadmap OB4.1/OB5.1).
- ❌ `--json` on `summary` — `summary` stays text-only (Z107(h)).
- ❌ No spec or roadmap re-decision — the preflight already amended §6.2/§7.1/§9/§11/§12 and §14's synopsis and logged Z107; the implementation only appends the Z108 traceability row.
- ❌ No commit, push, or pull request opened — the `/pr` stage owns delivery.
