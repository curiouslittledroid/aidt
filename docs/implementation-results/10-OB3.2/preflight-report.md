# Preflight report — 10-OB3.2

Verdict: READY

- Phase: 10
- Task: OB3.2
- Branch: 10-OB3.2-preflight
- Base commit: 4b0140c
- Focus: —

## Findings

- **The cited section exists but is silent on everything this entry ships.** Citation table:

  | Citation | Exists? | Says what the task claims? | Evidence |
  |---|---|---|---|
  | `docs/specs/06-configuration.md` §14 | yes (`## 14. CLI reference`, line 210) | **no** — its `aidw runs` synopsis (lines 246–250) lists only `summary \| stats \| list \| show \| resume`: no `failures`, no `sync`, no `--json` on `list`/`show` | `sed -n '210,330p' docs/specs/06-configuration.md` |

  This is the same gap Z107 recorded for OB3.1 ("the entry's cited section settled none of the new
  surface", `docs/specs/08-decisions.md` §17 Z107). The design of record
  `docs/specs/run-observability.md` §6.2 (lines 475–504) *does* pin the `failures`/`sync` synopses
  and the `--json`-on-`list`/`show` rule, and Z105/Z106/Z107/Z108 pin the query and wiring contracts
  — but none of that is the cited label, so the implementation owes the §14 synopsis amendment
  (add `failures [--reason <r>] [--since <date>] [--until <date>] [--json]` and `sync [--full]`,
  and `--json` on `list`/`show`), exactly as OB3.1 amended it. No test pins that synopsis line:
  `grep -rn "summary | stats" tests/*.py` matches only `tests/test_cli.py` help pins, and the §14
  doc pin `tests/test_design_doc.py:2069` (`test_x32_section_14_documents_the_help_block_the_id_form_and_the_run_id_grammar`)
  pins the resume-hint sentence (line 2088), not the `runs` synopsis.
- **The entry's literal "non-`succeeded`" is wider than the shipped contract.** Z105(d)
  (`docs/specs/08-decisions.md:189`) and AC-3 (`docs/specs/run-observability.md:709`) narrow the
  failures predicate to the reason-carrying outcomes — `failed`/`blocked`/`aborted`/`interrupted`,
  never `running` — and `aidw/observability.py:failures` (line 1709) already implements that.
  Decision 1 records the reading; this is a citation-precision note, not a defect.
- **Pinned strings the new actions must re-baseline.** `tests/test_cli.py:4627` and `:4639` pin
  `list | show | resume | summary | stats` in the help text and the unknown-action stderr; the
  action help (`aidw/cli.py:1909`) and the unknown-action message (`aidw/cli.py:2067`) move with
  `failures`/`sync`. The `--since`/`--until`/`--json` help strings currently say "`stats`: …"
  (`aidw/cli.py:1922–1933`) and must be reworded once `failures`/`list`/`show` share them.
- **The Deliverable's "`aidw/state.py` or `aidw/cli.py` lazy-sync wiring" alternative is stale.**
  OB3.1 shipped the wiring in `aidw/cli.py:_view_connection` (line 1853) over
  `aidw/observability.py:is_stale` (line 548); `aidw/state.py:list_runs` (line 923) has no index
  knowledge and the phase forbids giving it any ("No workflow reads or writes it", OB2.1 Notes).
  The wiring extends in `cli.py`; `state.py` is not a real alternative.
- **Two status lines are already behind the tree and this task completes the CLI surfaces.**
  `docs/specs/07-quality.md:75` still reads "views pending" although OB3.1 shipped two views, and
  `docs/specs/run-observability.md:3` reads "the surfaces (§6) are pending". A one-line status
  repair (the Z105 "Status lines repaired" precedent) is owed by the implementation or the record
  stage; naming it here, not deciding its wording.
- **No gate-impact line is named and none is needed.** The change adds CLI actions and stdlib
  `json`/`sqlite3` usage only: no stage id, `when=` token, config key, prompt, agent id, schema
  node, checker or CI gate moves, no dependency or `uv.lock` line (the Z107/Z108 gate-impact
  scope, verified against the touched files below).
- **Why not READY:** decisions 7 and 8 fix the *schema shape* of two new machine-readable surfaces
  (`list --json`, `show --json`) that scripts will pin. No shipped `to_dict()` covers the display
  content (unlike `StatsView`/`FailuresView`), the two shipped list-JSON precedents disagree
  (`run --list --json` emits one keyed object, `aidw/cli.py:1231`; `worktree list --json` emits a
  bare array, `aidw/cli.py:1398`), and `show`'s text content includes Pi-log-recovered fields
  (`aidw/cli.py:1990–2003`) whose JSON representation nothing fixes. Only the owner should ratify
  those shapes; every other seam is settled against the evidence below.

## Premises verified

- Entry unticked; every earlier entry in the phase file ticked — OB0.1 (line 91), OB1.1 (106),
  OB1.2 (132), OB2.1 (166), OB2.2 (191), OB2.1a (221), OB3.1 (262); OB3.2 unticked at
  `docs/tasks/10 - Run observability.md:287` (`grep -n "^- \["`). No unmet prerequisite; the entry
  names no "Depends on" beyond the Z30 precedent its Notes cite.
- `failures(conn, *, reason, since, until, repo)` is shipped and pure, returning
  `FailuresView(groups)` of `FailureGroup(reason, runs)` of `FailureRun(..., detail)` with a
  fixed-key `to_dict()` (`aidw/observability.py:1709`, `:1340–1352`, `:1293–1338`); groups ascend
  by reason, rows newest-first, detail gate-before-stage with the Z106(c) ordinal tie-break.
- `sync(state_root, *, full=False, lock_timeout=SYNC_LOCK_TIMEOUT_SECONDS)` is shipped and is the
  only writer; it returns `SyncResult(synced, skipped, unreadable, removed_runs, removed_repos)`
  "returned rather than printed so a caller (the `aidw runs sync` command, OB3.2) reports what
  happened" (`aidw/observability.py:1180`, `:618–633`), and raises `SyncLockTimeout` (`:287`).
- The read primitives OB3.2 wires are shipped: `is_stale` (`aidw/observability.py:548`),
  `open_db_readonly` (`:447`), `read_guard` (`:494`), `IndexUnavailable` (`:427`),
  `run_count` (`:1471`).
- Lazy sync today covers `summary`/`stats` only: `RUNS_VIEW_ACTIONS = ("summary", "stats")`
  (`aidw/cli.py:1751`) through `_view_connection` (`aidw/cli.py:1853–1905`) — stale→sync,
  unreadable-count stderr note, `SyncLockTimeout`→read-with-note, `IndexUnavailable`→exit 1
  (`_exit_unreadable`, `aidw/cli.py:2073`). Z107(d) (`docs/specs/08-decisions.md:191`) reads this
  entry's lazy-sync clause as *extending* that wiring to `failures`/`list`/`show`.
- `list`/`show` read `state.json` directly, per-repo, and never touch the index:
  `state_mod.list_runs(runs_root)` / `find_run` (`aidw/cli.py:1962`, `:1976`;
  `aidw/state.py:923`, `:937`), taxonomy via `_run_outcome`'s read-only `is_held` probe
  (`aidw/cli.py:1733–1745`), the literal `no runs` at `aidw/cli.py:1963`. AC-6
  (`docs/specs/run-observability.md:714`) pins that rendering; nothing in the entry switches
  `list`/`show` to the index.
- `--json` is currently `stats`-only: `summary --json` is refused exit 2 (`aidw/cli.py:2041–2050`,
  Z107(h)); `list`/`show` parse the shared flag and ignore it. `--reason` and `--full` do not
  exist yet (`grep -n '\-\-full\|"--reason"' aidw/cli.py` — no match; `uv run aidw runs --help`
  shows only `--by/--metric/--since/--until/--repo/--json`).
- `--repo` on any non-`stats` action is the exit-2 global-placement refusal
  (`aidw/cli.py:1959–1960`, `_runs_refuse_repo:1800`); §6.2's `failures` synopsis
  (`docs/specs/run-observability.md:485`) and the entry both omit `--repo`, so `failures`/`sync`
  inherit that refusal unchanged — the query function's `repo` filter stays a TUI/HTTP surface.
- Shared options are accepted-and-unread on other actions (the `gate` precedent, Z108(e),
  pinned by `tests/test_cli.py:4661` `test_shared_runs_view_options_remain_parseable_on_non_stats_actions`),
  so `--full`/`--reason` on non-owning actions need no new refusal; malformed `--since`/`--until`
  already surface as exit 2 from the query's `ValueError` (Z108(e), `aidw/observability.py:_day:1425`).
- The reason vocabulary is a closed shipped set: `REASONS` (`aidw/outcome.py:101`), with
  `REACHABLE_REASONS = REASONS - {PREFLIGHT_REFUSED}` (`:120`) — the validation source decision 4
  needs exists now.
- Text rendering lives in `aidw/report.py` (Z108(g)): `outcome_line` (`:65`), `stats_lines`
  (`:296`, empty grouping prints `none`), `summary_lines` (`:322`); `show`'s gate outcomes render
  through `verification.describe` as text lines (`aidw/verification.py:507–522`), and `show`
  recovers `tool_seconds`/`tool_breakdown` from the Pi log display-only (`aidw/cli.py:1990–2003`).
- The `Done when` is testable at this roadmap point: every producer it asserts against
  (`failures()`, `sync()`, `is_stale`, the frozen views) is shipped and ticked (OB2.1/OB2.2/OB2.1a/
  OB3.1); the entry's Tests bullet names `tests/test_cli.py`, whose fake-run/seeded-tree seam
  (`_seed_view_tree`, `tests/test_cli.py:4013` ff.) already drives the OB3.1 views. No later
  unchecked task is a producer; OB4/OB5 are consumers.
- Working tree clean on `10-OB3.2-preflight` at `4b0140c` (`git status --short`,
  `git branch --show-current`, `git rev-parse --short HEAD`).

## Not checked

- The full gates (`uv sync --frozen`, `uv run --frozen pytest`, `aidw doctor`,
  `aidw agents validate --strict`, `aidw prompts check`) were not run — out of preflight scope;
  the only command executed against the CLI was `uv run aidw runs --help` (which created the
  worktree's machine-local `.venv`; `git status --short` stayed clean).
- The plan a later `aidw prompt 10 OB3 OB3.2` would print — not checked; no model or workflow
  was invoked.
- `sync` behaviour against this machine's real state root at scale — not exercised; the shipped
  OB2.1a evidence (Z106's 404-run scan) is cited, not re-run.

## Decisions

### 1. `failures` renders the shipped reason-carrying predicate and filters, not a literal non-`succeeded` scan

- Options: A — the CLI calls `aidw.observability.failures()` unchanged (excludes `running` per Z105(d)/AC-3; inclusive UTC `--since`/`--until` bounds per Z105(f); a malformed day is the query's `ValueError` surfaced as exit 2, the Z108(e) rule) | B — a literal non-`succeeded` filter that admits `running` rows into a `None`-reason bucket
- Recommended default: A — the query function is the single query path (§7.1) and Z105(d) already settled the predicate the entry's shorthand restates
- Pin: `aidw/cli.py:runs`
- Costs: A — the entry's literal wording reads narrower than written (already recorded in Z105(d), no new cost); B — a live run appears as a reasonless failure, contradicting AC-3/AC-4, and grows the second query path §7.1 forbids

### 2. The `failures` text form: renderer seat, group layout, and the empty vocabulary

- Options: A — a new pure `failures_lines(view)` in `aidw/report.py` beside `summary_lines`/`stats_lines` (Z108(g)): one header per reason group in the view's own order, run rows newest-first through `outcome_line` naming the `FailureDetail` source/name; empty root (`run_count == 0`) prints the literal `no runs`, runs present but no matching failure prints a `no failures` line | B — rendering inline in `cli.py`, with the literal `no runs` for every empty result (empty root and filtered-to-nothing alike)
- Recommended default: A — the report.py seat and the `no runs` empty-root line are shipped precedent, and a distinct `no failures` keeps "root is empty" distinguishable from "nothing failed" (the Z108(d) old-runs-picture distinction)
- Pin: `aidw/report.py:summary_lines`
- Costs: A — one new empty-case string (`no failures`) enters the operator vocabulary and must be pinned; B — `no runs` on a root full of successful runs is a false statement, and inline rendering forks the one-vocabulary seat Z108(g) fixed

### 3. `failures --json` is the full `FailuresView.to_dict()` of the filtered query

- Options: A — emit `FailuresView.to_dict()` whole (filters applied, since they select rows, unlike `stats`'s presentation selectors); an empty result is `{"groups": []}`, never prose | B — project the JSON to a counts-only or reason-keyed summary shape
- Recommended default: A — Z105(b) fixed the deterministic dict form and Z107(c)/Z108(d) fixed "full dict, empty is still the dict" for the sibling view
- Pin: `aidw/observability.py:FailuresView`
- Costs: A — none beyond pinning the existing `to_dict()` keys in `tests/test_cli.py`; B — invents a shape no `to_dict()` pins and owes a new schema decision, the exact rejection Z107(c) records

### 4. `--reason` validates against the closed vocabulary with an exit-2 usage error

- Options: A — validate against `aidw.outcome.REASONS` (the reserved `preflight-refused` accepted but matching nothing, since no writer records it); an unknown reason is exit 2 naming the expected set, the `--by`/`--metric` precedent (`_runs_stats_selection`) | B — pass the string through to the query, so a typo silently returns zero groups
- Recommended default: A — every other closed-vocabulary selector on this command refuses at exit 2, and Z105(iv) rejected silent-empty for a typo'd bound
- Pin: `aidw/outcome.py:REASONS`
- Costs: A — one more validation site to keep in sync with the vocabulary (importing the frozenset avoids a second spelling); B — a misspelled reason reads as "nothing failed", the wrong-answer risk §13 names

### 5. The `runs sync` report-and-exit contract: a counts line, exit 0 on completion, exit 1 on lock timeout, `--json` refused

- Options: A — print one stdout line summarizing `SyncResult` (synced/skipped/unreadable/removed counts), exit 0 even when `unreadable > 0` with the Z107(f) stderr note naming the count; `SyncLockTimeout` is exit 1 with a message naming the peer-held lock (an explicit sync cannot fall back to a stale read — writing is its whole job); `--json` is refused exit 2, the `summary` text-only precedent (Z107(h)), since §6.2's synopsis gives `sync` no `--json` | B — silent exit 0 on success, exit 1 whenever any run is unreadable, and `--json` emitting a `SyncResult` dict
- Recommended default: A — Z93(c) returned `SyncResult` precisely so this command "reports what happened", and a damaged record must not fail every explicit sync forever (the index is a delete-safe cache, §4)
- Pin: `aidw/observability.py:SyncResult`
- Costs: A — scripts parse one new line format, and unreadable runs do not fail the command (the operator must read stderr); B — silence discards Z93(c)'s contract, exit-1-on-unreadable turns one damaged directory into a permanent sync failure, and a JSON surface §6.2 does not list owes a synopsis amendment beyond the entry

### 6. Lazy sync before `list`/`show` is best-effort: the wiring runs, the views still read `state.json`, and an index failure never fails them

- Options: A — extend the stale→sync wiring (Z107(d)) to `failures`/`list`/`show`, but `list`/`show` keep rendering from `state.json` via `list_runs`/`find_run` + the `is_held` probe (AC-6/§3.3); on `SyncLockTimeout` or `IndexUnavailable` they print at most the stderr note and proceed — their data source is not the index | B — route `list`/`show` through `_view_connection` so an unreadable index exits 1 for them too | C — read "each view" as the index-backed views only and skip the sync for `list`/`show`
- Recommended default: A — Z107(d) explicitly extends the wiring to `list`/`show`, while AC-5 (deleting the DB reproduces identical results) and the delete-safe-cache property forbid making `list`/`show` depend on the index's readability
- Pin: `aidw/cli.py:_view_connection`
- Costs: A — every `list`/`show` pays the staleness check (a walk only when stale) and index errors are near-invisible on those actions; B — a corrupt or locked cache breaks the two commands that never needed it, contradicting AC-5's spirit; C — contradicts the recorded Z107(d) reading of this entry's clause

### 7. The `list --json` container and row keys

- Options: A — one JSON object `{"runs": [...]}` (the Z30 `run --list --json` precedent the Notes cite, `aidw/cli.py:1231`), each row `{"run_id", "workflow", "outcome", "reason", "branch"}` with `reason` `null` exactly when the text form is bare, rows in `list_runs` order; empty root emits `{"runs": []}` | B — a bare JSON array of the same row objects (the `worktree list --json` precedent, `aidw/cli.py:1398`), empty root `[]`
- Recommended default: A — the entry's Notes name the Z30 precedent specifically, and a keyed object leaves room for additive top-level fields without breaking parsers; **owner ratification requested**: this fixes a new scripting schema and the two shipped precedents disagree
- Pin: `aidw/cli.py:runs`
- Costs: A — diverges from `worktree list`'s array shape, so the CLI carries two list-JSON conventions; B — diverges from the precedent the Notes cite and forecloses additive top-level keys

### 8. The `show --json` object shape, including the display-recovered fields and gate outcomes

- Options: A — one structured object mirroring the text content: top-level `run_id`/`workflow`/`outcome`/`reason`/`branch`, a `stages` array carrying the displayed fields *after* the Pi-log recovery (`tool_seconds`/`tool_breakdown` included, so JSON and text agree per §6.2's "nothing in the text form is invented that the JSON lacks"), a `gates` array (`name`/`decision`/`mechanism`), and `gate_outcomes` as structured objects (`key`, `status`, `tree`, `stage`, `at`, `duration_seconds`, `ignored`, `summary`, `command` list) rather than `verification.describe`'s rendered lines | B — the same top-level object but `gate_outcomes` (and stage usage/timing) carried as the rendered text lines, keeping JSON a literal transcription of stdout
- Recommended default: A — structured fields are what a scripting consumer can use and `GateOutcome` already carries them; **owner ratification requested**: key names, nesting and the recovery rule are a new recorded schema no shipped `to_dict()` pins, and "same content as the text form" fixes the content, not the shape
- Pin: `aidw/cli.py:runs`
- Costs: A — a new key inventory to pin in `tests/test_cli.py` and keep stable, and the recovery logic must run before serialization; B — JSON consumers must re-parse prose (the `describe` format is presentation, free to change), which defeats the point of `--json`

## Decision

- decision 1 :: A — render the shipped `failures()` unchanged — Z105(d)/AC-3 already settled the reason-carrying predicate and §7.1 makes the query function the single path
- decision 2 :: A — pure `failures_lines` in `report.py`, `no runs` for an empty root and `no failures` for a filtered-to-nothing one — the Z108(g) seat and the Z108(d) empty-root/old-runs distinction carried over
- decision 3 :: A — the full `FailuresView.to_dict()` of the filtered query, empty still the dict — Z105(b)/Z107(c)/Z108(d) fix the full-dict rule for the sibling views
- decision 4 :: A — validate `--reason` against `REASONS` with an exit-2 usage error — the `--by`/`--metric` and Z105(iv) fail-loud precedent for closed vocabularies
- decision 5 :: A — one `SyncResult` counts line, exit 0 with the unreadable stderr note, exit 1 on `SyncLockTimeout`, `--json` refused — Z93(c)'s returned-to-report contract and the delete-safe-cache property
- decision 6 :: A — best-effort lazy sync before `list`/`show`, which keep reading `state.json` and never fail on an index error — Z107(d) extends the wiring while AC-5/§3.3 keep the views index-independent
- decision 7 :: A — one `{"runs": [...]}` object with `run_id`/`workflow`/`outcome`/`reason`/`branch` rows, `reason` null when bare — the Notes' Z30 precedent; placeholder pending owner ratification of the new scripting schema
- decision 8 :: A — a structured mirror of the text content with post-recovery stage fields and structured `gate_outcomes` — usable by scripts and content-equal to the text; placeholder pending owner ratification of the new schema shape

## Applied

Applied the eight answers in `## Decision` — 1A–6A as recorded, and 7A/8A once their
"placeholder pending owner ratification" text was ratified by the owner, with the two
sub-seams pinned as asked — together with the §14 amendment the report says this task owes,
on 2026-12-11. Nothing else moved.

- **Decision 1 (A).** `docs/specs/run-observability.md` §6.2 and AC-3 fix `failures` as the
  shipped `aidw.observability.failures` query — the reason-carrying predicate
  `failed`/`blocked`/`aborted`/`interrupted`, never `running` — and the entry's `Done when`
  no longer reads "non-`succeeded`".
- **Decision 2 (A).** §6.2 fixes the text form as a pure `aidw/report.py:failures_lines`
  beside `summary_lines`/`stats_lines`, with the literal `no runs` for an empty root and a
  new `no failures` when nothing matched; the entry's `Deliverable` now names
  `aidw/report.py`.
- **Decision 3 (A).** §6.2, §7.1 and AC-3 fix `failures --json` as the full *filtered*
  `FailuresView.to_dict()` — empty still `{"groups": []}` — and §7.1 states the
  row-selecting-filter rule that separates it from `stats`'s `--by`/`--metric`.
- **Decision 4 (A).** §6.2, §14 and AC-3 fix `--reason` as a validated member of
  `aidw.outcome.REASONS` with an exit-2 usage error otherwise, `preflight-refused` accepted
  and matching nothing.
- **Decision 5 (A).** §6.2, §9, AC-9 and §14 fix `sync` as one `SyncResult` counts line,
  exit 0 with the unreadable stderr note, exit 1 on `SyncLockTimeout` naming the held lock,
  and `--json` refused at exit 2.
- **Decision 6 (A).** §4, §6.2, §9 and the entry's `Done when` fix the lazy sync as
  best-effort on `list`/`show` — it runs, they keep rendering `state.json`, an index error
  never fails them — and the entry's `Deliverable` drops the stale `aidw/state.py`
  alternative the report's fourth finding retired.
- **Decision 7 (A).** §6.2, AC-10 and the entry's `Notes` fix `list --json` as one
  `{"runs": [...]}` object of `run_id`/`workflow`/`outcome`/`reason`/`branch` rows in
  `list_runs` order.
- **Decision 8 (A).** §6.2 and AC-10 fix `show --json` as the structured mirror of the text
  form: post-Pi-log-recovery stage fields, a `gates` array, and structured `gate_outcomes`.
- **Sub-seam (i), pinned.** `list --json`'s `branch` is `null` where the text form prints
  `-`, following the row's own `reason` rule.
- **Sub-seam (ii), pinned.** `show --json`'s `gate_outcomes` carry `state.GateOutcome`'s
  whole field set, `exit_code` included — the `gate list --json` `dataclasses.asdict`
  precedent, so the two surfaces cannot describe one outcome differently.
- **Finding applied.** `docs/specs/06-configuration.md` §14's `aidw runs` synopsis now lists
  `failures`/`sync` and the `--json` on `list`/`show`, with the `--reason` / text-only-`sync`
  notes and `failures`/`sync` added to the non-`stats` `--repo` refusal.
- **Findings deliberately not applied.** The two stale status lines (`docs/specs/07-quality.md`
  §16 and the `run-observability.md` header) state what has shipped, so they move with the
  implementation's own PR, not with this preflight. No code, test, prompt or agent config was
  touched, and the decision row is §17 `Z109`.
- **Coverage.** Re-synced to the new `Done when` block and verified with the repo's own
  checker (`aidw.workflows.citations._preflight_report_gaps`), not by eye.

## Coverage

- entry ::   - Done when: `aidw runs failures [--reason <r>] [--since/--until] [--json]` groups⏎
- decision 1 ::     the reason-carrying runs — `failed`/`blocked`/`aborted`/`interrupted`, never `running` —⏎
- decision 1 ::     by taxonomy reason and names the failing stage or gate, printing 
- decision 2 :: `no failures` when⏎
- decision 2 ::     nothing matched; 
- decision 5 :: `aidw runs sync [--full]` rebuilds the index and reports one counts⏎
- decision 5 ::     line, exiting 1 only when a peer holds the sync lock; 
- decision 7 :: `aidw runs list`
- decision 8 :: /`show` gain⏎
- decision 7 ::     `--json`; 
- decision 6 :: the lazy sync-on-query runs before each view when stale and never fails⏎
- decision 6 ::     `list`/`show`; 
- entry :: and the new tests are green.
