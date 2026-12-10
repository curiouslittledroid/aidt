# Build Results — 10-OB3.2: Ship `aidw runs failures` and `sync`, and `--json` on `list`/`show`

**Branch:** `10-OB3.2`
**Date:** 2026-12-10
**Spec:** `docs/specs/run-observability.md` §6.2, §7.1, §9, §11 (AC-3, AC-5, AC-6, AC-9, AC-10), §12; `docs/specs/06-configuration.md` §14; `docs/specs/07-quality.md` §16; `docs/specs/08-decisions.md` §17 Z107, Z108, Z109, Z110
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Complete the `aidw runs` CLI surface Phase 10 OB3 opened, by rendering the shipped
reason-carrying `failures` query, exposing an explicit `sync`, and giving `list`/`show` the
machine-readable `--json` forms the TUI and HTTP views (OB4/OB5) will consume.

| Decision | Why it matters |
|----------|---------------|
| `failures` renders `aidw/observability.py:failures` unchanged | §7.1's single query path: a literal non-`succeeded` scan would put a live `running` run in a reasonless bucket and contradict AC-3/AC-4 (Z109(1)). |
| Text is a pure `report.py:failures_lines(view)` beside `summary_lines`/`stats_lines` | One seat owns the text vocabulary (Z108(g)); `no runs` (empty root, keyed on `run_count`) stays distinguishable from `no failures` (runs present, none matching) (Z109(2)). |
| `--reason` validated in the command body against `aidw.outcome.REASONS` | A Typer `Choice` on the shared flat command would fail every other action at parse time; an unknown value is the exit-2 usage error naming the set, `preflight-refused` accepted and matching nothing (Z109(4)). |
| `failures --json` is the full filtered `FailuresView.to_dict()` | Filters select rows here, unlike `stats`'s presentation selectors; an empty result is `{"groups": []}`, never prose (Z109(3)). |
| `runs sync` reports `SyncResult` and exits 0 even when `unreadable > 0` | Z93(c) returns the structure so a caller reports what happened; a peer-held lock is exit 1 (publishing the rebuild is the command's whole job), and `--json` is refused at exit 2 (Z109(5), AC-9). |
| The lazy sync is best-effort on `list`/`show`, full-contract on `failures` | AC-5/AC-6 forbid a corrupt or locked cache breaking the two commands that read `state.json`; `failures` is index-backed and inherits the whole view contract (Z109(6)). |
| `list --json` is one `{"runs": [...]}` object with five row keys | The Z30 keyed-object precedent leaves room for additive top-level fields; `reason`/`branch` are `null` exactly where the text prints a bare outcome or `-` (Z109(7) + sub-seam (i), AC-10). |
| `show --json` serializes the post-recovery `StageRecord` and `dataclasses.asdict(GateOutcome)` | Recovery is applied once and rendered by both forms, so JSON and text cannot disagree on a pre-recovery record; `exit_code` is carried even though the text omits it (Z109(8) + sub-seam (ii), AC-5). |
| One `read_guard` around the index-backed views' lazy sync | Contains a pre-existing raw-`sqlite3` traceback on a stale cache with a renamed column, applying §9's recorded exit-1 rule instead of re-deciding it (Z110(g)). |

**Where it fits in the roadmap:** Second entry of Epic OB3 (CLI views), after OB3.1's
`summary`/`stats` and on top of OB2.1's derived index and OB2.2's query functions. It is the
data path OB4.1's TUI and OB5.1's `dashboard serve` HTTP view render later, and it closes the
last CLI surface the preflight spread across OB3.1/OB3.2.

**Scope:** `aidw/cli.py` (the `failures`/`sync` actions, `list`/`show --json`, the extended
lazy-sync wiring and its new `RUNS_ACTIONS`/`RUNS_VIEW_ACTIONS`/`RUNS_STATE_ACTIONS`/
`RUNS_FAILURE_REASONS` vocabulary), `aidw/report.py` (`failures_lines`), `tests/test_cli.py`,
and the two one-line status repairs (`docs/specs/07-quality.md` §16 cell and
`docs/specs/run-observability.md`'s header sentence) plus the Z110 traceability row. It
deliberately stops short of the TUI, the HTTP view, `summary --json`, and any change to
`aidw/observability.py`'s query/sync functions or `aidw/state.py`.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/implementation-results/10-OB3.2/10-OB3.2-prompt.md` | Created | Task prompt for OB3.2 (committed on the branch). |
| `aidw/cli.py` | Modified | Adds `failures`/`sync` as flat `runs` actions, `list`/`show --json`, the three action constants and the sorted `--reason` vocabulary, `_refresh_index`/`_run_row`/`_recovered_stage`/`_print_failures`, and extends the stale→sync wiring to the new actions under `read_guard`. |
| `aidw/report.py` | Modified | Adds the pure `failures_lines(view)` renderer (header per reason group in view order, rows newest-first through `outcome_line`, the `FailureDetail` source/name when present, `no failures` for an empty view) and updates the module docstring to name it. |
| `tests/test_cli.py` | Modified | Adds the failures/sync/`--json`/lazy-sync cases, the two new property runs (`test_property_failures_lines_render_every_group_and_row`, `test_property_the_new_surfaces_agree_with_the_shipped_structures`), the purity pin, and re-baselines the help/unknown-action, shared-options, `--repo` placement and global-target pins. |
| `docs/specs/07-quality.md` | Modified | §16 observability state cell now reads "In progress — taxonomy, derived index and CLI views implemented (Phase 10 OB1–OB3); TUI and HTTP views pending" — one line. |
| `docs/specs/run-observability.md` | Modified | Status header now reads "…the taxonomy (§3), the derived index (§4–§5, §8–§9) and the CLI surfaces (§6.2) shipped in Phase 10 OB1–OB3; the TUI/HTTP views are pending" — one sentence. |
| `docs/specs/08-decisions.md` | Modified | Appends row Z110 recording the implementation-time readings the spec left to the code (action constants, counts-line and header wordings, the silent best-effort refresh, the `read_guard` containment, the status-line repairs); traceability stage. |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 0.89ms`, exit 0) |
| Build | *(none configured)* | **unverified** — this repository configures no build step (`AGENTS.md`, "Gates — run exactly these, and only these") and CI builds nothing; no build was run rather than an invented one. |
| Lint | *(none configured)* | **unverified** — no linter, formatter or type-checker is configured (`AGENTS.md`; `docs/specs/07-quality.md` §15). |
| Test | `aidw gate run suite --ignore … -- uv run --frozen pytest` | ✅ Pass (`3711 passed in 68.26s (0:01:08)`) — cited, not re-run: gate `suite`, tree `4a61f069765a`, stage `update-traceability`, `2026-12-10T22:57:49Z`; this run asked the same key, command and scope against the same tree and received `reused: gate 'suite' passed …`. |
| Doctor | `aidw gate run doctor --ignore … -- uv run --frozen aidw doctor` | ✅ Pass (`26 checks: 0 failed, 2 warning(s)` — dirty working tree; missing `.mcp.json`), gate recorded for tree `4a61f069765a` at `2026-12-10T22:58:33Z`, stage `record-implementation-results` |
| Prompts check | `aidw gate run prompts --ignore … -- uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`), tree `4a61f069765a` at `2026-12-10T22:58:34Z` |
| Agents validate | `aidw gate run agents --ignore … -- uv run --frozen aidw agents validate --strict` | ✅ Pass (`12 agent config(s): 0 error(s), 0 warning(s)`), tree `4a61f069765a` at `2026-12-10T22:58:34Z` |
| Whitespace | `git diff --check` | ✅ Pass (exit 0, no output) |

Every gated command used the same declared scope:
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks`.

### `uv run --frozen pytest` (full suite)

Every row below is the single full-gate run (or, for the last row, a collection of the same
tree), not a second execution.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3711 | ✅ Pass (`3711 passed in 68.26s (0:01:08)`) |

### Task-specific verification gates

Each row is covered by the single full-suite run above against tree `4a61f069765a`; no subset was re-run.

| Gate | Status |
|------|--------|
| `failures` groups reason-carrying runs by reason, naming the failing stage/gate detail | ✅ `test_runs_failures_groups_the_reason_carrying_runs_with_their_detail` |
| A live lock-held `running` run never appears in `failures` (AC-4) | ✅ `test_runs_failures_never_lists_a_live_running_run` |
| `--reason`/`--since`/`--until` select rows, both bounds inclusive | ✅ `test_runs_failures_reason_and_inclusive_day_bounds_select_rows` |
| Empty root prints `no runs`; all-succeeded root prints `no failures`, including under `--json` | ✅ `test_runs_failures_distinguishes_no_runs_from_no_failures` |
| `failures --json` equals the filtered `FailuresView.to_dict()`; empty is `{"groups": []}` | ✅ `test_runs_failures_json_is_the_filtered_view_dict` |
| The reserved `preflight-refused` reason is accepted and matches nothing | ✅ `test_runs_failures_accepts_the_reserved_reason_that_matches_nothing` |
| An unknown `--reason` is exit 2 naming the whole sorted vocabulary | ✅ `test_runs_failures_reason_refusal_names_the_whole_vocabulary` |
| `sync` prints one counts line and exits 0; `--full` forces the rebuild | ✅ `test_runs_sync_prints_one_counts_line_and_exits_zero` |
| A damaged run gives exit 0 with the unreadable count on stderr (AC-9) | ✅ `test_runs_sync_exits_zero_with_a_damaged_run_and_names_the_count` |
| A peer-held lock is exit 1 naming the lock, nothing rebuilt | ✅ `test_runs_sync_exits_one_when_a_peer_holds_the_lock` |
| `list --json` carries the five pinned row keys, both null rules and `list_runs` order | ✅ `test_runs_list_json_is_the_pinned_row_shape` |
| `list --json` on an empty root is `{"runs": []}` | ✅ `test_runs_list_json_on_an_empty_root_is_the_empty_object` |
| `show --json` mirrors the text: `StageRecord` field set, gates trio, `GateOutcome` with `exit_code` | ✅ `test_runs_show_json_is_the_structured_mirror_of_the_text` |
| `show --json` serializes the post-recovery stage fields and moves no `state.json` byte | ✅ `test_runs_show_json_serialises_the_post_recovery_stage_fields` |
| Lazy sync runs before `failures`/`list`/`show` when the index is missing or stale | ✅ `test_list_show_and_failures_refresh_a_missing_or_stale_index` |
| AC-5: deleting the index reproduces identical output for the new surfaces | ✅ `test_deleting_the_index_reproduces_the_new_query_outputs` |
| `list`/`show` still render and exit 0 when the index is unreadable or the lock is held (AC-6) | ✅ `test_list_and_show_render_the_tree_even_when_the_index_cannot_be_used` |
| An index-backed view refuses a cache the lazy sync cannot repair, without a traceback (Z110(g)) | ✅ `test_an_index_backed_view_refuses_a_cache_the_lazy_sync_cannot_repair` |
| `failures_lines` is pure: no I/O, no view mutation, deterministic | ✅ `test_failures_lines_is_pure_and_performs_no_io`, `test_property_failures_lines_render_every_group_and_row` |
| The new surfaces agree with the shipped structures and move no `state.json` byte | ✅ `test_property_the_new_surfaces_agree_with_the_shipped_structures` |
| Re-baselined flat-command vocabulary, shared-option parsing, `--repo` placement and global target resolution | ✅ `test_runs_help_and_unknown_action_name_the_observability_actions`, `test_shared_runs_view_options_remain_parseable_on_non_stats_actions`, `test_a_repo_flag_on_a_non_stats_action_is_the_global_placement_usage_error`, `test_the_global_repo_flag_before_the_subcommand_still_selects_the_target` |

`tests/test_cli.py` collects 234 cases on this tree (`uv run --frozen pytest --collect-only -q
tests/test_cli.py`), all of them inside the single full-suite run above; no second execution.

---

## Deviations observed during recording

- **No `lint` gate exists in this repo** — `AGENTS.md` names `uv sync --frozen`, `uv run --frozen pytest`, `uv run aidw doctor`, `uv run aidw agents validate --strict` and `uv run aidw prompts check`, so those are the gates recorded, plus the template's `git diff --check`; no lint or build command was invented.
- **The `suite` gate was cited rather than re-run** — `aidw gate run suite` reported `reused: gate 'suite' passed for tree 4a61f069765a at 2026-12-10T22:57:49Z by stage 'update-traceability' (3711 passed in 68.26s (0:01:08)) [scope excludes: docs/architecture, docs/implementation-results, docs/tasks]`. That is this run's own recorded observation of the same content, cited with its origin instead of paying for the suite twice.
- **`tests/test_cli.py` was not run a second time** — its 234 collected cases are part of the full-suite run; only the collection count was taken.
- **No pull request exists yet.** `gh pr view 10-OB3.2` returned no pull request for the branch, so the header carries the not-yet-opened note the `/pr` stage replaces.

---

## Non-Goals (NOT implemented)

- ❌ OB4.1 (`aidw dashboard` TUI, the `textual` extra) and OB5.1 (`dashboard serve`) — separate tasks; the query's `repo` filter stayed a TUI/HTTP surface with no CLI flag (task prompt).
- ❌ `summary --json` stays refused at exit 2 (Z107(h)).
- ❌ No changes to `aidw/observability.py`'s query/sync functions or `aidw/state.py` — this task is CLI + renderer wiring only (task prompt; OB2.1 `Notes`).
- ❌ No roadmap checkbox or `§17`-row restatement beyond the Z110 implementation-time row the traceability stage owns (task prompt).
- ❌ No commit, push, or pull request opened — the `/pr` stage owns delivery.
