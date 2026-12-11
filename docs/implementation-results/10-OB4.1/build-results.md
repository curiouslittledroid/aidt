# Build Results — 10-OB4.1: Ship the `aidw dashboard` TUI as an opt-in extra

**Branch:** `10-OB4.1`
**Date:** 2026-12-11
**Spec:** `docs/specs/run-observability.md` §6.1, §6.3, §7.1, §9, §11 (AC-8, AC-10, AC-11), §12; `docs/specs/06-configuration.md` §14; `docs/specs/07-quality.md` §16; `docs/specs/08-decisions.md` §17 Z112, Z113
**Pull request:** #305 — https://github.com/curiouslittledroid/aidt/pull/305

## Summary

**Purpose:** Ship the read-only `aidw dashboard` TUI — an opt-in `textual` surface over the
run-observability query layer — as the last presentation task before OB5.1's HTTP view, adding the
one all-runs query function the table needs and sharing the `runs show` renderer with it.

| Decision | Why it matters |
|----------|---------------|
| A fifth pure query function `runs(...)` → frozen `RunsView` (§17 Z112(a), Z113(a)) | `active`, `failures` and `summary` cannot reach a succeeded run older than seven days, so §6.3's filterable table had no legal query path; adding one keeps §7.1's "only query path" rule instead of letting the TUI `SELECT` the tables itself. |
| `model` is a `stages` semi-join carried on the row as `models: tuple[str, ...]` (Z112(a), Z113(b)) | `runs` has no model column and §5's `_COLUMNS` is the DDL's single source, so a new column would be a cache-rebuild event; the join result also gives the in-memory filter the same semantics as the SQL filter. |
| Filtering and sorting in memory over views fetched once at open (Z112(b), Z113(h)) | Z105(g) already requires a presentation layer to re-sort without re-querying, and §10 bounds the data size; a per-keystroke query would add a connection lifecycle inside the app for nothing. |
| `tui = ["textual"]` extra plus a `textual` mirror in `[dependency-groups] dev`, lock re-synced (Z112(c), Z113) | CI runs a plain `uv sync --frozen`, so the mirror is what makes the unchanged frozen gate execute the TUI component tests instead of skipping them; AC-8's no-hard-dependency rule concerns the package, not the dev env. |
| `aidw/report.py` gains the shared `runs show` renderer, recovery kept before rendering (Z112(e), Z113(g)) | The detail panel and `aidw runs show` must not disagree, and a renderer fed unrecovered stages would silently diverge text from `--json` on pre-recovery records. |
| Missing `textual` is one stderr line naming the extra at exit 1; unknown action stays exit 2 (Z112(d)) | The argv was valid, so a missing extra must not be indistinguishable from a typo'd flag; exit 2 stays reserved for argv misuse. |
| Sync-on-open mirrored from `_view_connection`, notes in an in-app status area, manual refresh key, no timer (Z112(f), Z113(d)/(i)) | Textual's alternate screen wipes stderr printed before `run()`, so §9's two notes have to render in the app; v1 needs no background sync or lock contention. |
| Flat `dashboard` command with an empty action-token tuple (Z112(g), Z113(c)) | One more action is all OB5.1's `serve` needs, and the global-option guard and `SUBCOMMANDS` footnote test keep assuming flat `@_command()` registrations. |

**Where it fits in the roadmap:** Phase 10 (run observability), task OB4.1, following the shipped
taxonomy/index (OB1), the OB2 query functions, and the OB3 CLI surfaces. It is the prerequisite for
OB5.1 (`aidw dashboard serve`, the HTTP view in `aidw/dashboard_serve.py`), which consumes the same
`runs` view and adds `serve` to `DASHBOARD_ACTIONS`, and it precedes OB6.1's interactive actions.
The observability cell in `docs/specs/07-quality.md` §16 and the Status header of
`docs/specs/run-observability.md` now read TUI implemented / HTTP pending.

**Scope:** `aidw/observability.py` (`runs` + `RunsView`/`RunRow`), a new `aidw/dashboard.py`
(screen, filter layer, open path, status area, detail panel), a new shared renderer in
`aidw/report.py`, the flat `dashboard` command and the delegating `show` branch in `aidw/cli.py`,
the `tui` extra and dev mirror in `pyproject.toml` with a re-synced `uv.lock`, the two shipped-status
sentences, the §17 Z113 decision row, and the tests in `tests/test_dashboard.py`,
`tests/test_observability.py` and `tests/test_cli.py`. It deliberately stops short of the HTTP view,
interactive actions, a background timer, a sixth query function, any index schema change
(`SCHEMA_VERSION` stays 1) and any CI workflow edit.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/dashboard.py` | Created | The `DashboardApp` screen (header, filter input, in-app status area, run `DataTable`, cost-by-model and cost-by-day panels, detail panel) plus `DashboardFilters`/`parse_filters`/`matches`/`filter_rows`/`sort_rows`/`table_rows`/`summary_header`/`cost_by_model`/`cost_by_day`/`detail_lines`, `DashboardData`/`fetch_views` (the mirrored open path) and `DashboardState` (fetch-once state and refresh). |
| `tests/test_dashboard.py` | Created | 30 component tests (24 at review time, plus the two Z114 pairs): the extra, the filter layer (one fetched view, no second query, model via the row's `models`), the header/table/panels, the headless mount, the byte-identical `runs show` detail panel (with recovery, cross-repo resolution, unreadable record), the open path (stale sync, lock-timeout read, damaged-run note, refresh key, no timer), the missing-`textual` path, an unknown action, and the two seeded property runs. |
| `docs/implementation-results/10-OB4.1/10-OB4.1-prompt.md` | Created | The task prompt this implementation was produced from (committed by the prompt stage, not by the implementation). |
| `aidw/observability.py` | Modified | Adds `runs(conn, *, repo=, workflow=, outcome=, model=, since=, until=)` returning the frozen `RunsView`, with `RunRow`, `_runs_where` and `_run_models`: SELECT-only over the caller's connection, inclusive UTC day bounds, newest-first with `(repo_slug, run_id)` tie-break, models from a `stages` join. |
| `aidw/report.py` | Modified | Gains the shared `runs show` rendering (`run_outcome`, `recovered_stage`, `run_row`, `show_lines`, `show_dict`) and §9's two notes as `index_unreadable_note`/`INDEX_LAGGING_NOTE`, extracted from `aidw/cli.py`. |
| `aidw/cli.py` | Modified | Registers the flat `dashboard` command with `DASHBOARD_ACTIONS: tuple[str, ...] = ()`, `MISSING_TUI_MESSAGE`, the unknown-action refusal, the lazily guarded module import and the missing-`textual` exit-1 path; the `runs show` branch delegates to the shared renderer with text and `--json` output unchanged. |
| `tests/test_observability.py` | Modified | Adds the `runs` view tests: one row per run, distinct stage models, per-filter row selection, model semi-join, inclusive day bounds, malformed bound refusal, the sub-seven-day-window reach test, and the extended purity/frozen/order/property checks. |
| `tests/test_cli.py` | Modified | `SUBCOMMANDS` gains `dashboard`; new tests for the flat default, the exit-2 unknown action (five tokens including `serve`), the guarded TUI import, the AST scan for module-scope `textual` imports, and a plain CLI import in a fresh interpreter; the `runs show` rendering tests re-baselined on the shared renderer. |
| `pyproject.toml` | Modified | Adds `tui = ["textual"]` to `[project.optional-dependencies]` (no version bound) and mirrors `textual` into `[dependency-groups] dev`. |
| `uv.lock` | Modified | Re-synced for the new `textual` dev edge (resolved `textual` 8.2.8). |
| `docs/specs/07-quality.md` | Modified | §16's observability cell now reads TUI implemented (Phase 10 OB1–OB4) / HTTP view pending. |
| `docs/specs/run-observability.md` | Modified | Status header sentence now reads §6.3 TUI shipped in Phase 10 OB1–OB4, HTTP view pending. |
| `docs/specs/08-decisions.md` | Modified | Appends §17 row Z113 recording the implementation and the readings it left to the code. |

---

## Verification Results

### Top-level verification

Every gated command below used the same declared scope:
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks`.

| Step | Command | Result |
|------|---------|--------|
| Install | `aidw gate run packaging … -- uv sync --frozen` | ✅ Pass (`Checked 24 packages in 0.79ms`), gate `packaging`, tree `36d3924004e3`, stage `record-implementation-results`, `2026-12-11T07:38:59Z` |
| Build | `aidw gate run build … -- uv build --out-dir "$(mktemp -d)"` | ✅ Pass (`Successfully built …/aidt-3.0.2-py3-none-any.whl`), gate `build`, tree `36d3924004e3`, stage `record-implementation-results`, `2026-12-11T07:39:03Z` |
| Lint | *(none configured)* | **unverified** — no linter, formatter or type-checker is configured (`AGENTS.md`, "Gates — run exactly these, and only these"; `docs/specs/07-quality.md` §15), so no lint command was invented. |
| Test | `aidw gate run suite … -- uv run --frozen pytest` | ✅ Pass (`3758 passed in 65.69s (0:01:05)`) — cited, not re-run: gate `suite`, tree `36d3924004e3`, stage `update-traceability`, `2026-12-11T07:38:23Z`; this run asked the same key, command and scope against the same tree and received `reused: gate 'suite' passed …`. |
| Doctor | `aidw gate run doctor … -- uv run --frozen aidw doctor` | ✅ Pass (`26 checks: 0 failed, 2 warning(s)` — dirty working tree, missing `.mcp.json`), gate `doctor`, tree `36d3924004e3`, `2026-12-11T07:39:34Z` |
| Prompts check | `aidw gate run prompts … -- uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`), gate `prompts`, tree `36d3924004e3`, `2026-12-11T07:39:34Z` |
| Agents validate | `aidw gate run agents … -- uv run --frozen aidw agents validate --strict` | ✅ Pass (`12 agent config(s): 0 error(s), 0 warning(s)`), gate `agents`, tree `36d3924004e3`, `2026-12-11T07:39:34Z` |
| Whitespace | `git diff --check` | ✅ Pass (exit 0, no output) |

### `uv run --frozen pytest` (full suite)

Both rows are single invocations against tree `36d3924004e3`; no suite was re-run to obtain a count.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3758 | ✅ Pass (`3758 passed in 65.69s (0:01:05)`) — cited from gate `suite` (tree `36d3924004e3`, stage `update-traceability`, `2026-12-11T07:38:23Z`) |
| `tests/test_dashboard.py tests/test_observability.py tests/test_cli.py` | 351 | ✅ Pass (`351 passed in 9.81s`) — gate `smoke`, tree `36d3924004e3`, stage `record-implementation-results`, `2026-12-11T07:39:21Z` |

`tests/test_dashboard.py` collects 24 cases on this tree (`uv run --frozen pytest --collect-only -q
tests/test_dashboard.py` → `24`); none is skipped, since `textual` is present in the dev environment
via the mirror. The collection count is a count, not a second execution. *After the integration
pass below, the same file collects 30 (24 + the two Z114 corrections, one of them a pair of mounted
screens).*

### Task-specific verification gates

Each status below is covered by the full-suite and targeted runs recorded above; no gate was re-run
for a row.

| Gate | Status |
|------|--------|
| `runs` returns one row per run, all time, newest-first | ✅ `test_runs_lists_one_row_per_run_all_time_newest_first` |
| Each row carries its run's distinct stage models, ascending | ✅ `test_runs_carries_each_runs_distinct_stage_models_ascending` |
| Filters select rows and never reshape the view | ✅ `test_runs_filters_select_rows_and_never_reshape` |
| The `model` filter matches any stage's model through the join | ✅ `test_runs_model_filter_matches_any_stage_model` |
| `since`/`until` are inclusive UTC day bounds at both edges | ✅ `test_runs_since_and_until_are_inclusive_utc_day_bounds` |
| A malformed day bound is refused | ✅ `test_runs_refuses_a_malformed_day_bound` |
| A succeeded run older than the seven-day `summary` window is reachable through `runs` (Z112(a)) | ✅ `test_runs_reaches_a_succeeded_run_older_than_the_summary_window` |
| Purity: the queries SELECT only, write no row, file or `state.json` byte | ✅ `test_the_views_only_select_and_write_nothing` |
| Every query returns one frozen view dataclass with a deterministic dict form | ✅ `test_each_query_returns_one_frozen_view_dataclass`, `test_the_views_are_frozen_and_their_dict_form_is_deterministic`, `test_every_view_is_deterministic_and_ordered` |
| Seeded property run over the views (seed `20261209`) | ✅ `test_views_property` |
| The TUI extra is the only new optional dependency | ✅ `test_the_tui_extra_is_the_only_new_optional_dependency` |
| The filter layer narrows one fetched view without a second query call | ✅ `test_the_filter_layer_narrows_one_fetched_view_without_a_second_query` |
| The model dimension matches through the row's `models` | ✅ `test_filter_rows_matches_through_the_rows_own_models` |
| The header, table and both cost panels render the query functions | ✅ `test_the_header_table_and_panels_render_the_five_query_functions` |
| The app mounts and paints the fetched views headlessly | ✅ `test_the_app_mounts_and_paints_the_fetched_views` |
| The detail panel is byte-identical to `aidw runs show`, including pre-recovery records | ✅ `test_the_detail_panel_is_byte_identical_to_runs_show`, `test_the_detail_panel_recovers_tool_time_before_rendering` |
| The detail panel resolves the row's own repo, not the cwd repo | ✅ `test_the_detail_panel_resolves_the_rows_own_repo` |
| An unreadable record is reported in the panel, not raised | ✅ `test_the_detail_panel_reports_an_unreadable_record` |
| The open path syncs a missing or stale index and surfaces §9's notes in the status area | ✅ `test_the_open_path_syncs_a_missing_or_stale_index`, `test_the_open_path_names_a_skipped_damaged_run_in_the_status_area` |
| A peer-held lock reads the existing index instead of failing | ✅ `test_the_open_path_reads_the_existing_index_when_a_peer_holds_the_sync_lock` |
| The refresh key re-runs the open path and there is no timer | ✅ `test_the_refresh_key_reruns_the_open_path_and_there_is_no_timer` |
| A monkeypatched missing `textual` is one stderr line naming the `tui` extra and exit 1 | ✅ `test_a_missing_textual_extra_is_one_stderr_line_and_exit_one` |
| An unknown action (including `serve`) is the exit-2 usage error naming no expected token | ✅ `test_an_unknown_action_stays_the_exit_two_usage_error`, `test_an_unknown_dashboard_action_is_the_exit_two_usage_error` |
| `dashboard` is a flat command whose default is the TUI (`SUBCOMMANDS` footnote test stays green) | ✅ `test_dashboard_is_a_flat_command_whose_default_is_the_tui` |
| The core CLI imports and runs with the TUI import guarded; `textual` is module-scope only in `aidw/dashboard.py` | ✅ `test_the_core_cli_runs_with_the_tui_import_guarded`, `test_only_the_tui_module_imports_textual_at_module_scope`, `test_a_plain_cli_import_never_loads_the_tui_module` |
| Seeded property runs for the filter layer and the show renderer (seeds `20261214`, `20261215`) | ✅ `test_filter_layer_property`, `test_show_renderer_property` |

---

## Integration-pass corrections (after the review rounds)

The hand-run procedure in `integration-test-guide.md` was executed on this worktree with a real
terminal, against the scratch state tree it seeds. It found two defects that the component suite
structurally could not see (it mounts the tree headlessly and never presses a letter key against a
focused `Input`, and no test pinned either empty-table string), and both are fixed here:

| Defect | Found by | Fix |
|--------|----------|-----|
| On mount the filter `Input` held focus, so `r`/`s`/`o`/`q` were typed into it (`q` produced `filter term 'q' is not key=value …` instead of quitting) and the footer showed only `esc Clear filters` until one `tab` | S3, S4 | `DashboardApp.on_mount` focuses the run table; `tab` still reaches the filter |
| `reflect()`'s empty-table message had its branches swapped: a filtered-to-nothing view read `no runs`, an empty state root read `no runs match these filters` | S4 (`model=model-zz`), S11 | `no runs match these filters` when the fetched view is non-empty, `no runs` when it is empty |

Both are pinned by new component tests — `test_the_table_holds_focus_at_mount_so_the_bindings_reach_the_app`
and `test_the_two_empty_states_are_worded_apart` — each confirmed to fail against the pre-fix tree.
The decision is recorded as §17 **Z114**, §6.3 of `docs/specs/run-observability.md` now states both
readings, and the guide's S3/S4/S10/S11 expectations were corrected (its S10 "unconfirmed" wheel
recipe was confirmed).

Re-measured gates after the fix (`3766 passed`; the run below is the last measurement, and the
documentation sentences added after it — this section, §17 Z114, §6.3 and the guide — shift the
gate's tree id without moving a test outcome):

| Step | Command | Result |
|------|---------|--------|
| Test | `aidw gate run suite -- uv run --frozen pytest` | ✅ Pass (`3766 passed in 60.56s`), gate `suite`, tree `911fbfd17cc4`, stage `cli`, `2026-12-11T09:00:10Z` (an earlier identical run on the code-only tree `4c00a7024e45` gave `3766 passed in 70.66s` at `2026-12-11T08:56:47Z`) |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`26 checks: 0 failed, 2 warning(s)` — dirty tree, missing `.mcp.json`) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass (`12 agent config(s): 0 error(s), 0 warning(s)`) |
| Whitespace | `git diff --check` | ✅ Pass (exit 0, no output) |

The rows above are this section's own measurements; the review-time rows earlier in this document
remain the record of tree `36d3924004e3` and were not rewritten.

---

## Deviations observed during recording

- **No `lint` gate exists in this repo** — `AGENTS.md` names `uv sync --frozen`, `uv run --frozen pytest`, `uv run aidw doctor`, `uv run aidw agents validate --strict` and `uv run aidw prompts check`, so those are the gates recorded, plus the template's build and `git diff --check` rows; no lint command was invented.
- **`uv build` is not one of the repo's named gates** — it is the template's Build row, so it was run explicitly into a `mktemp -d` output directory and recorded as an observation rather than a configured gate.
- **The `suite` gate was cited rather than re-run** — `aidw gate run suite` reported `reused: gate 'suite' passed for tree 36d3924004e3 at 2026-12-11T07:38:23Z by stage 'update-traceability' (3758 passed in 65.69s (0:01:05)) [scope excludes: docs/architecture, docs/implementation-results, docs/tasks]`. That is this run's own recorded observation of the same content.
- **No pull request exists yet.** `gh pr view 10-OB4.1` returned no pull request for the branch, so the header carries the not-yet-opened note the `/pr` stage replaces.

---

## Non-Goals (NOT implemented)

- ❌ OB5.1 (`aidw dashboard serve`, the HTTP view, `aidw/dashboard_serve.py`) — not started; `serve` stays an unknown action refused at exit 2 and outside the empty expected set (task prompt, "Explicit non-goals"; Requirement 3).
- ❌ OB6.1 interactive actions (resume, open-PR) — v1 is read-only (§6.5).
- ❌ No background refresh timer, no sixth query function, no index schema change (`SCHEMA_VERSION` stays 1), no CI workflow edit (task prompt, "Explicit non-goals"; §17 Z112(f)).
- ❌ No version bound on `textual` and no `rich`-extra rework — the entry pins the extra literally (task prompt; §17 Z112(c)).
- ❌ No commit, push or pull request — the `/pr` stage owns delivery.
