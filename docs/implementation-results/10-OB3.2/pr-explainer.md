# PR Explainer — 10-OB3.2

**Branch:** `10-OB3.2` · **PR:** [#301](https://github.com/curiouslittledroid/aidt/pull/301)
**Task:** OB3.2 — ship the `runs failures` / `runs sync` actions and the `--json` forms of
`runs list` / `runs show`.
**Companion documents:** `10-OB3.2-prompt.md` (the acceptance criteria), `preflight-report.md`
(the readings this PR was authorised by), `build-results.md` (the implementation and its gates),
`integration-test-guide.md` (the hand-run verification, and the source of the fix in §5),
`summary.md` (the implementation story).

This document is for the reviewer: what was missing, which readings the PR had to settle, the two
defects it exposed and fixed, what it deliberately refuses to do, and how each claim is checked.

---

## 1. The setup

Phase 10 ("Run observability") is a presentation layer over run history that `aidw` already
writes but could not read across runs. **OB1** shipped the failure taxonomy
(`classify_run` → a frozen `Outcome(outcome, reason)` over closed vocabularies). **OB2.1**
shipped the derived SQLite index (`observability.db` + `sync`, its only writer). **OB2.2**
shipped four pure query functions. **OB3.1** shipped the first two CLI views, `summary` and
`stats`.

Three operator questions were still unanswerable:

- **Which runs failed this week, and *why* — which gate, which stage?** `aidw runs list` printed
  `<run_id>  <workflow>  <outcome>  <branch>`, and `aidw runs show` one record at a time. The
  reason vocabulary and the per-run `FailureDetail` existed in the index, rendered nowhere.
- **How does a script consume a run listing?** There was no `--json` on `list` or `show`, so
  every consumer re-parsed prose — including the TUI (OB4.1) and HTTP view (OB5.1) that are the
  next things to be built on this seam.
- **How does an operator force or repair the index?** The lazy sync was implicit. There was no
  explicit `sync`, so "the numbers look wrong" had no answer that did not involve deleting a
  file.

The question was also exposed nowhere *on purpose*: the taxonomy's whole point is that a live
`running` run is not a failure, that `aborted` is not `gate-red`, and that an interruption is not
a defect in the code under test (AC-3, AC-4). Any CLI that answered "what failed" by scanning for
`outcome != succeeded` would have flattened exactly those distinctions.

## 2. What the PR adds

Two new flat actions on the existing `runs` command, and machine-readable forms of the two
readers — no new sub-application, no new dependency:

```bash
aidw runs failures [--reason <r>] [--since <date>] [--until <date>] [--json]
aidw runs sync [--full]
aidw runs list --json
aidw runs show <run_id> --json
```

- **`failures`** renders OB2.2's `observability.failures` unchanged: the reason-carrying outcomes
  (`failed` / `blocked` / `aborted` / `interrupted`) grouped by reason, each row naming *the*
  failing gate or stage. `--reason` is validated against the closed vocabulary, `--since` /
  `--until` are inclusive UTC calendar dates, and the two empty cases stay distinguishable —
  `no runs` (nothing recorded) versus `no failures` (nothing failed).
- **`sync`** publishes the rebuild and reports what it did on one line —
  `synced=… skipped=… unreadable=… removed_runs=… removed_repos=…` — exiting 0 even with damaged
  runs (count on stderr), 1 only when a peer holds the lock, and refusing `--json` at exit 2.
- **`--json`** shapes are pinned dicts: the full filtered `FailuresView.to_dict()`,
  `{"runs": [...]}` of five-field rows in `list_runs` order, and a structured `show` object
  mirroring the text. Two null rules keep absent facts absent: `reason: null` where the text is a
  bare outcome, `branch: null` where the text prints `-`.
- **The text** is a pure `aidw/report.py:failures_lines` beside `summary_lines`/`stats_lines`, so
  the two forms cannot drift apart.
- **The lazy sync** now also runs before `failures`/`list`/`show` — best-effort on the readers,
  whose source stays `state.json` (AC-6).

## 3. The readings the design left open

The design named the surfaces without fixing their semantics, so the diff is mostly settling them
once — in code and in **Z109** (owner answers, at preflight) and **Z110** (the seams left to the
implementation):

| Question the design left open | Fixed as | Why the obvious alternative was refused |
|---|---|---|
| Does `failures` render the shipped query or a `!= succeeded` scan? | It renders `observability.failures` | A literal non-`succeeded` filter drags a live `running` run into *failures* with an empty reason (Z105(d) had already settled the predicate) |
| Is `--reason` free text or validated? | Membership of `aidw.outcome.REASONS`, an unknown value being exit 2 naming the whole sorted set | A typo would read as "nothing failed" |
| What is the empty view? | `no runs` from `run_count`, `no failures` from an empty filtered view, `{"groups": []}` for `--json` | One string for both calls a root full of successful runs empty |
| Does `--reason`/`--since`/`--until` select rows or columns? | Rows — unlike `stats`'s presentation selectors | A filter that leaves other groups in the JSON defeats scripting |
| What does `sync` print, and when does it fail? | One counts line from `SyncResult`'s own field names; exit 1 only for a peer-held lock; `--json` refused | Silent success discards the returned-to-report contract (Z93(c)); exit 1 on any unreadable run makes one damaged directory a permanent failure |
| May `list`/`show` depend on the index? | No — the refresh is best-effort and **silent**, and they render `state.json` | AC-5 and the delete-safe-cache rule forbid the two commands that never needed the index from failing on it |
| `list --json` container and `branch` rule? | One `{"runs": […]}` object; `branch: null` where the text prints `-` | A bare array forecloses additive keys; emitting `-` makes an absent branch look like a literal one |
| `show --json`'s `gate_outcomes`? | `state.GateOutcome`'s whole field set, including `exit_code` the text omits | Rendering `verification.describe`'s prose makes a consumer re-parse presentation |

## 4. What it deliberately does not do

- **No TUI, no HTTP, no new route or screen** — those are OB4.1/OB5.1, and their data shapes are
  what this PR pins.
- **No `summary --json`** — §6.2 gives `--json` to `stats`, `failures`, `list` and `show`
  (Z107(h)); `SummaryView.to_dict()` already exists for the future consumers.
- **No new writer, no schema change to `state.json`, no dependency.** `sqlite3`/`json` are stdlib,
  `uv.lock` is untouched, `sync` remains the index's only writer.
- **No gate moves.** No stage id, `when=` token, config key or path, JSON-schema node, prompt file,
  bundled script, agent id, checker, CI gate or exit code changes; `doctor`, `prompts check` and
  `agents validate --strict` are unmoved.

## 5. The two defects the work exposed — and the one it closed for good

Both were found by *running* the change rather than reading it, and both are in this PR.

**(i) A cache that cannot be repaired refused with a traceback (contained, Z110(g)).** A stale
index whose column was renamed is beyond `open_db`'s whole-file replacement — `CREATE TABLE IF
NOT EXISTS` restores a missing table, never a renamed column — and cannot be inserted into
either, so `sync` raised a raw `sqlite3.Error`. `summary`/`stats` exited 1 with **empty stderr and
a traceback**. One `read_guard` now turns that into §9's single allowed form: a line naming the
file, exit 1, no traceback — while `sqlite3.ProgrammingError` (a code defect) keeps its traceback.

**(ii) The containment left no way out — so the hole is now closed (Z111).** Hand-running
`integration-test-guide.md` scenario C10 against the shipped code showed the operator's only
recovery was `rm observability.db`: `aidw runs sync` and `sync --full` refused too, while the
guide claimed sync was a way out. The open validated tables and `meta.schema_version` but never
**columns**.

`_column_drift` now compares each of §5's tables with `_COLUMNS` — the single declaration `_ddl`
and `_insert_sql` both derive from, so a mismatch can only come from a file altered outside the
toolkit, never from our own DDL disagreeing with our own statements. It is §9's **third**
whole-file replacement trigger:

| Site | Behaviour on drift | Why |
|---|---|---|
| `_connect` (write path, after `_create_schema`) | `DatabaseError` → `open_db`'s existing single retry unlinks and rebuilds | `runs sync` is documented as the recovery; now it is one |
| `is_stale` | rebuild-due **before** the mtime rule | The same fail-open Z108(a) records for a version mismatch: a stamp newer than every `state.json` would call a file that can answer nothing "fresh" |
| `open_db_readonly` | `IndexUnavailable` (§9's refusal) | A plain read holds no sync lock and may not replace a file under a syncing peer |

Deliberately narrow, and worth checking in review: **a missing table is not drift** (it has an
owner on each path, the DDL heals it, and review follow-up #296's fresh-stamp `missing table(s)`
refusal stands); **names are compared, not declared types** (SQLite is dynamically typed, so a
retype changes nothing this code relies on — identity changes are `INDEX_SCHEMA_VERSION`'s job);
and `read_guard` stays the residue guard it was written for (a truncation `PRAGMA quick_check`
still calls `ok`).

## 6. How each claim is checked

| Claim | Where |
|---|---|
| Reason-carrying runs group with their failing gate/stage; a succeeded run never appears | `test_runs_failures_groups_the_reason_carrying_runs_with_their_detail` |
| A live `running` run is never a failure (AC-4) | `test_runs_failures_never_lists_a_live_running_run` |
| `--reason`/`--since`/`--until` select rows; both day bounds inclusive | `test_runs_failures_reason_and_inclusive_day_bounds_select_rows` |
| `no runs` and `no failures` stay distinguishable, text and JSON | `test_runs_failures_distinguishes_no_runs_from_no_failures` |
| `failures --json` is the filtered view dict, `{"groups": []}` when empty | `test_runs_failures_json_is_the_filtered_view_dict` |
| The reserved reason matches nothing; an unknown one exits 2 naming the vocabulary | `test_runs_failures_accepts_the_reserved_reason_that_matches_nothing`, `test_runs_failures_reason_refusal_names_the_whole_vocabulary` |
| `sync` reports one line, exits 0 with a damaged run, 1 on a peer lock, refuses `--json` | `test_runs_sync_prints_one_counts_line_and_exits_zero`, `…exits_zero_with_a_damaged_run_and_names_the_count`, `…exits_one_when_a_peer_holds_the_lock` |
| `list --json` five keys, both null rules, `list_runs` order, `{"runs": []}` when empty | `test_runs_list_json_is_the_pinned_row_shape`, `test_runs_list_json_on_an_empty_root_is_the_empty_object` |
| `show --json` mirrors the text, carries `exit_code`, moves no `state.json` byte | `test_runs_show_json_is_the_structured_mirror_of_the_text`, `test_runs_show_json_serialises_the_post_recovery_stage_fields` |
| Deleting the index reproduces identical output (AC-5) | `test_deleting_the_index_reproduces_the_new_query_outputs` |
| `list`/`show` render the tree even when the index is unusable (AC-6) | `test_list_and_show_render_the_tree_even_when_the_index_cannot_be_used` |
| `failures_lines` is pure | `test_failures_lines_is_pure_and_performs_no_io`, `test_property_failures_lines_render_every_group_and_row` |
| Text and JSON agree with the shipped structures | `test_property_the_new_surfaces_agree_with_the_shipped_structures` |
| Drift rebuilds whole, and a missing table is *not* drift | `test_a_cache_with_a_renamed_column_is_rebuilt_whole`, `test_a_cache_with_an_unexpected_column_is_drift_too`, `test_a_missing_table_is_not_column_drift` |
| Drift is refused by a read-only open and reported stale | `test_readonly_open_rejects_a_renamed_column`, `test_is_stale_notices_a_renamed_column` |
| A view heals a drifted cache — and refuses it only under a peer's lock | `test_an_index_backed_view_heals_a_cache_whose_column_was_renamed`, `test_a_view_refuses_a_drifted_cache_while_a_peer_holds_the_sync_lock` |
| `runs sync` heals a drifted cache instead of refusing | `test_runs_sync_rebuilds_a_cache_whose_column_was_renamed` |

Three CLI tests were **re-baselined** by the fix in §5(ii), so a reviewer grepping the build
results for the old names will not find them:
`test_a_view_read_that_fails_mid_render_exits_one_instead_of_a_traceback` →
`test_a_view_refuses_a_drifted_cache_while_a_peer_holds_the_sync_lock`;
`test_an_index_backed_view_refuses_a_cache_the_lazy_sync_cannot_repair` →
`…heals_a_cache_whose_column_was_renamed`;
`test_runs_sync_refuses_a_cache_the_rebuild_cannot_repair` →
`test_runs_sync_rebuilds_a_cache_whose_column_was_renamed`.

Gates: the implementation's own run recorded `suite` 3711 passed on tree `4a61f06` (build
results); after the follow-up fix the suite is **3717 passed** — five new cases, three
re-baselined — and `aidw gate run suite -- uv run --frozen pytest` recorded
`passed: gate 'suite' passed for tree 925ddc542822 … (3717 passed in 70.45s)`. `doctor` is
`26 checks: 0 failed` (plus the missing-`.mcp.json` warning), `prompts check` and
`agents validate --strict` report 0 error(s)/0 warning(s), and `git diff --check` is clean. Two
template rows stay **unverified** and were not invented: **build** (this repository configures no
build step) and **lint** (no linter, formatter or type-checker — `docs/specs/07-quality.md` §15).

## 7. Reviewing this PR — where to look first

1. **`RUNS_VIEW_ACTIONS` / `RUNS_STATE_ACTIONS`** (`aidw/cli.py`) — the line between "pays the
   full lazy-sync contract and may exit 1" and "renders `state.json` and must not". AC-6 lives
   here.
2. **`_runs_reason_selection`** — the closed-vocabulary check, and why it sits in the action body
   rather than in a Typer `Choice` (which would fail every other action at parse time).
3. **`report.py:failures_lines`** — one header per group, one row per run, the detail suffix
   exactly when there is a detail; it is pure, and the purity test should go red if it ever reads.
4. **`_column_drift` and its three call sites** — the drift rule, and the deliberate exclusions
   (absent table, declared types) listed in §5(ii).
5. **`is_stale`** — confirm drift really is checked before the mtime rule; that ordering is what
   makes a broken cache self-heal rather than refuse forever.

## 8. Two notes for the reviewer outside the code

- **The integration guide is part of this PR, and it changed.** Hand-running it found the defect
  in §5(ii), and the same run exposed two sequencing errors in the guide itself: C5 never exported
  `AIDW_STATE_DIR` into its lock script (so it locked the wrong state root and printed `no runs`)
  and never made the resync due before the lock-held view; C9 inherited C8's deliberately damaged
  run directory (so its `show` exited 1 and its first diff differed by the unreadable note). Both
  are corrected, and the guide's opening now says it was executed and what that changed.
- **The one class this PR still cannot heal is a cache that looks correct and is not** — a
  truncation `PRAGMA quick_check` still calls `ok`, or rows silently lost. That is why
  `read_guard` survives the fix rather than being deleted with the defect it was added for:
  §9's refusal form (one line naming the file, exit 1, no traceback) remains the answer for
  damage no probe can see, and `rm observability.db` remains the delete-safe repair.
