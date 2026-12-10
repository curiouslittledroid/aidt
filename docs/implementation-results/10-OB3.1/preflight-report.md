# Preflight report — 10-OB3.1

Verdict: READY

- Phase: 10
- Task: OB3.1
- Branch: 10-OB3.1-preflight
- Base commit: bdfd986
- Focus: —

## Findings

- **The sole citation is delegation-only, and §14's own synopsis is stale for this task.**
  `docs/specs/06-configuration.md` §14 (line 210) is the CLI reference; its `aidw runs` line
  (line 246) still reads `aidw runs      list | show <run-id> | resume <run-id>` — no
  `summary`/`stats`. The actual surface contract lives in `docs/specs/run-observability.md`
  §6.2 (lines 461–470), §7 (lines 505–514), §7.1 (lines 516–549) and §11's AC-1/AC-2/AC-5
  (lines 670–674), which the phase preamble names as the design of record
  (`docs/tasks/10 - Run observability.md`:11–13). Not a blocker — the delegation resolves
  uniquely — but every coverage fragment below is tagged `entry` or `decision`, never
  `cited`, because §14's own text settles none of the new surface. The task must amend
  §14's `aidw runs` synopsis line to add `summary`/`stats` in the same PR (the phase
  vocabulary rule, `docs/tasks/10 - Run observability.md`:60–61). No test pins that synopsis
  line: `tests/test_design_doc.py`:2070–2090 pins specific §14 sentences (the help block, the
  id form, the run-id grammar, the resume hint), not the `runs` action list, so the amendment
  is a spec edit, not a test re-baseline. The entry's `Deliverable:` bullet
  (`docs/tasks/10 - Run observability.md`:269) lists only `aidw/cli.py`/`aidw/report.py`; the
  §14 amendment is an owed companion edit, reported here, not a roadmap change.
- **Lazy-sync ownership is claimed by two entries and attributed to OB3.2 in shipped code.**
  OB3.1's `Notes:` (`docs/tasks/10 - Run observability.md`:270) say "The views call `sync`
  lazily when the DB is missing or stale." OB3.2's `Done when` (:275–276) also says "the lazy
  sync-on-query runs before each view when stale" and its `Deliverable:` (:279–280) names
  "lazy-sync wiring"; the shipped `aidw/observability.py` module docstring (:52) and the
  `ActiveRun`/`active` docstrings (:1069, :1569) attribute lazy sync to OB3.2. Decision 4
  settles OB3.1's half (its two views wire lazy sync now, because §9's missing-DB rule at
  `run-observability.md`:582 and AC-5 at :674 must hold for the commands this entry ships).
  Proposed reading for OB3.2, not an edit here: its lazy-sync clause extends the wiring to
  `failures`/`list`/`show` rather than introducing it.
- **`summary --json` is promised loosely and omitted concretely.** §1 (`run-observability.md`:87)
  describes the CLI views "with `--json` output for scripting" and §12's test bullet says
  "pin `summary`/`stats`/`failures`/`sync` text and `--json` shapes", but §6.2's synopsis
  (:463–464) shows no `--json` on `summary`, and the entry's `Done when` names `--json` only
  for `stats`. Decision 8 settles it: `summary` is text-only in OB3.1; `SummaryView.to_dict()`
  is already present for the TUI/HTTP consumers, so a later `--json` addition is a one-line
  surface change amending §6.2, not new query work.
- No gate-impact line is named by the entry, and none is needed: the scope is `aidw/cli.py`,
  `aidw/report.py` and `tests/test_cli.py` — no new prompt, bundled script, agent id, config
  key, JSON-schema node, stage id or dependency (`sqlite3`/`json` are stdlib;
  `pyproject.toml`:7–14 dependencies are unchanged), so `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS`
  (`aidw/inventory.py`), `doctor`, `prompts check` and `agents validate --strict` are untouched.

## Premises verified

- Entry unticked: `docs/tasks/10 - Run observability.md`:262 (`- [ ] **OB3.1. ...**`). Every
  earlier entry in the phase file is ticked: OB0.1 :91, OB1.1 :106, OB1.2 :132, OB2.1 :166,
  OB2.2 :191, OB2.1a :221 (`grep -n "\- \[.\] \*\*OB"`). OB2.1a's Notes (:257) say "land this
  before OB3.1"; it is ticked and `INDEX_SCHEMA_VERSION = "2"` (`aidw/observability.py`:103)
  confirms the identity fix shipped, so the index OB3.1 reads is the corrected one.
- The query functions this entry renders already exist and are pure over a caller-owned
  connection: `summary(conn, *, today=None) -> SummaryView` (`aidw/observability.py`:1594),
  `stats(conn, *, since, until, repo) -> StatsView` (:1325), each with a fixed-key `to_dict()`
  (`SummaryView` :1232, `StatsView` :1200/1212). `StatsView` always returns all three groupings
  and all metrics; its docstring (:1203–1207) pins "`--by` selection is presentation", citing
  §7.1's Filters column and §7's "`--metric` just selects which to print"
  (`run-observability.md`:513). So `--by`/`--metric` are CLI presentation over a full structure.
- `sync(state_root, *, full=False, lock_timeout=...)` is the only writer
  (`aidw/observability.py`:1008); its `state_root` is the whole-root base
  `WorkspacePaths.state_root.parent` (Z92(b), `aidw/paths.py`:500/637), never the per-repo
  slugged `state_root`. The staleness rule OB3.1's lazy sync implements is §4.1's: run `sync`
  first if the DB is missing or its `last_sync_at` is older than the newest `state.json` mtime
  (`run-observability.md`:384). `sync` waits a bounded `SYNC_LOCK_TIMEOUT_SECONDS = 30.0`
  (:120) then raises `SyncLockTimeout` (:279); `SyncResult` (:446) carries `unreadable`.
- No `summary`/`stats` CLI surface exists yet: `runs` is a flat action command
  (`aidw/cli.py`:1712) handling `list`/`show`/`resume` only, with an unknown action exiting
  `EXIT_USAGE` (:1806). `aidw/report.py` has `outcome_line`/`final_status_line` (:42/:57) but
  no summary/stats renderer. This entry is the named producer, not a consumer of later work.
- The flat-action idiom is the codebase's own: `gate` (`aidw/cli.py`:1813) declares its
  `run`-specific options (`--run`/`--stage`/`--base`/`--force`/`--ignore`/`--tail`/`--timeout`/
  `--json`) on the shared flat command even though they apply only to `run`; `worktree`,
  `agents`, `prompts` and `config` are flat action commands too. Extending `runs` flat
  (decision 1) follows that precedent; a Typer sub-app would instead require reworking
  `GlobalOptionsGroup`, whose `accepted` map is built from top-level commands only
  (`aidw/cli.py`:317–320).
- The global-option guard supports a command redeclaring a global spelling:
  `misplaced_global_option` skips a subcommand's own declared options
  (`aidw/cli.py`:225–273, `_declared_options` :277), and `exec` redeclares `--retry-transient`
  (`tests/test_cli.py`:3204). `--repo` is a value-taking global (`GLOBAL_OPTIONS`,
  `aidw/cli.py`:133). So `stats`'s `--repo <slug>` filter can redeclare the spelling
  (decision 2) exactly as `exec` does, while non-`stats` actions keep today's exit-2 diagnosis.
- Exit codes are already pinned by the cited §14 (`docs/specs/06-configuration.md`:298):
  `0` success, `2` usage/config error. An invalid `--by`/`--metric` (a Click `Choice`) and a
  malformed `--since`/`--until` (`stats`'s `_day` raises `ValueError`,
  `aidw/observability.py`:1252) map to exit 2; no new exit code is introduced.
- The empty-root wording has a literal precedent: `runs list` echoes `no runs` on an empty
  root (`aidw/cli.py`:1730), which decision 7 reuses for `summary` (AC-1's "stable 'no runs'
  form", `run-observability.md`:670).
- No new hard dependency: `pyproject.toml`:7–14 dependencies are `packaging`/`pyyaml`/`typer`;
  `sqlite3` and `json` are stdlib, and the task touches only `cli.py`/`report.py`/tests.
- The done-condition is testable at this point in the roadmap: it asserts CLI text and `--json`
  over a seeded state tree, and every producer (`sync`, `summary`, `stats`) is ticked and
  shipped. `tests/test_cli.py` exists with the fake-run/fake-stage seam and `runs list`/`show`
  cases (:1213–1398); `tests/test_observability.py` has seeded-tree helpers the CLI tests can
  reuse. No later unchecked task is a producer of anything the done-condition asserts.
- Decision rows cited by the phase exist: Z84 (`docs/specs/08-decisions.md`:168), Z92 (:176),
  Z93 (:177), Z105 (:189), Z106 (:190). `git status --short` was clean at start; branch
  `10-OB3.1-preflight`, HEAD `bdfd986`.

## Not checked

- The full pytest suite, `doctor`, `agents validate --strict` and `prompts check` were not run
  — a preflight runs only the commands a finding needs; "the new tests are green" is the
  implement stage's gate to record.
- The plan a later `aidw prompt` run would print (no model or workflow invocation is allowed
  here).
- The exact `summary`/`stats` text layout and the `--json` byte output are reasoned from the
  shipped `to_dict()` forms and §6.2, not executed — no `summary`/`stats` CLI exists yet to
  execute.

## Decisions

### 1. How the two new views attach to the `runs` command

- Options: A — extend the existing flat `runs` action command (`aidw/cli.py:runs`) with `summary`/`stats` actions and their options declared on the shared command, the `gate` precedent | B — convert `runs` into a Typer sub-app with one subcommand per action
- Recommended default: A — every multi-action command in this CLI is flat with action-specific options on the shared command (`gate`, `aidw/cli.py`:1813), and the misplaced-global guard's `accepted` map is built from top-level commands only (:317–320), so a sub-app would force a rework of a pinned safety surface (X3.2)
- Pin: `aidw/cli.py:runs`
- Costs: A — `stats`-only options appear in `aidw runs --help` for every action (the `gate` precedent already accepts this) and `--repo` needs per-action handling (decision 2); B — cleaner option scoping, but `GlobalOptionsGroup`/`misplaced_global_option` must learn nested commands, bare `aidw runs` defaulting to `list` needs `invoke_without_command`, and each subcommand owes its own Global-options footnote

### 2. What `stats --repo` means beside the global `--repo <path>`

- Options: A — declare `--repo` on the `runs` command as `stats`'s slug filter (redeclaring the global spelling, the `exec`/`--retry-transient` precedent), and for non-`stats` actions a supplied `--repo` stays a usage error (exit 2) naming the global placement | B — rename the filter to `--repo-slug`, amending §6.2's pinned `--repo <slug>` synopsis | C — accept `--repo` on every action as a slug filter
- Recommended default: A — §6.2 pins the filter's spelling as `--repo <slug>` (`run-observability.md`:466) and the guard already exempts a command's own redeclared spelling (`aidw/cli.py`:225–273, `tests/test_cli.py`:3204), so no contract moves and `list`/`show`/`resume` keep today's fail-closed exit-2 diagnosis
- Pin: `aidw/cli.py:runs`
- Costs: A — the guard no longer fires for `runs … --repo` (the command owns the diagnosis), so the non-`stats` message must be kept equivalent to the corrected-placement hint; B — avoids the collision but amends the contract surface and diverges from §6.2's pinned spelling (an owner change); C — silently changes `list`/`show` semantics and accepts a slug where a path was meant

### 3. What `stats --json` emits under a `--by`/`--metric` selection

- Options: A — `--json` always emits the full `StatsView.to_dict()` (all three groupings, all metrics); `--by`/`--metric` select the text rendering only | B — `--json` projects to the selected `--by` grouping and `--metric` columns
- Recommended default: A — Z105(b) fixes "a deterministic dict form for `--json`" (`docs/specs/08-decisions.md`:189, `run-observability.md`:535) and §7.1 pins "`--by` selection is presentation" (`aidw/observability.py`:1203–1207), so the `--json` shape is the dataclass's existing `to_dict()`; the entry asks only for "the identical numbers", which the full dict carries
- Pin: `aidw/observability.py:StatsView`
- Costs: A — `--by model --json` and `--by day --json` emit identical bytes (selection is text-only), which a scripter must understand; B — the JSON matches the selected text table, but invents a projection shape no `to_dict()` pins, loosening Z105(b)'s fixed dict form and needing a new schema decision

### 4. Whether OB3.1 wires lazy sync or leaves it to OB3.2

- Options: A — OB3.1 wires the lazy sync-on-query for its own `summary`/`stats` (sync when the DB is missing or `last_sync_at` is older than the newest `state.json` mtime), and OB3.2 extends it to `failures`/`list`/`show` | B — OB3.1 ships the views without lazy sync, leaving all wiring to OB3.2's Deliverable
- Recommended default: A — the entry's own Notes pin it ("The views call `sync` lazily when the DB is missing or stale", `docs/tasks/10 - Run observability.md`:270), and §9's missing-DB rule (`run-observability.md`:582) plus AC-5 (:674) require a fresh install and a deleted DB to show data for the commands this entry ships
- Pin: `aidw/cli.py:runs`
- Costs: A — OB3.2's lazy-sync clause is partially pre-satisfied (it extends rather than introduces; see the finding), so its wording should be clarified in its own PR; B — `summary`/`stats` on a fresh install or deleted DB would show an empty index while runs exist, violating §9/AC-5 at this roadmap point

### 5. What a view does when a peer holds the sync lock past the timeout

- Options: A — on `SyncLockTimeout`, read the existing DB as-is with a one-line stderr note (a WAL reader proceeds while a writer is active), exiting 1 only if the DB cannot be opened at all | B — fail closed with exit 1 on any `SyncLockTimeout`
- Recommended default: A — §4 opens the DB in WAL so readers proceed while a writer is active (`run-observability.md`:357), Z93(d)'s bounded wait exists so "a wedged one must not hang a view" (`docs/specs/08-decisions.md`:177), and §13 accepts a stale read as correctable; reading a consistent pre-sync snapshot is the designed reader path, not a second rebuild
- Pin: `aidw/cli.py:runs`
- Costs: A — the numbers may lag a peer's in-flight sync (noted on stderr, stdout/JSON unaffected); B — a wedged peer turns every view into an error even when a readable DB exists, contradicting the WAL reader guarantee

### 6. Whether a lazy sync that skipped damaged runs is surfaced

- Options: A — when the lazy sync's `SyncResult.unreadable > 0`, print one stderr line naming the skipped count so the operator knows the aggregates exclude damaged runs (stdout numbers unchanged) | B — stay silent, matching `list_runs`' silent skip of unreadable records
- Recommended default: A — `SyncResult` exists "so a caller … reports what happened" (Z93(c), `docs/specs/08-decisions.md`:177), and an aggregate silently excluding runs is exactly the wrong-answer risk §13 names; a stderr note keeps the exclusion auditable without touching the stdout/JSON contract
- Pin: `aidw/cli.py:runs`
- Costs: A — one extra stderr line a script must tolerate (stderr, not stdout, so `--json` is unaffected); B — consistent with `list_runs` silence, but hides that damaged runs were excluded from the totals

### 7. The literal empty-root form for `summary`

- Options: A — the exact `no runs` line, reusing `runs list`'s empty-root string (`aidw/cli.py`:1730), exit 0 | B — a richer form naming the state root (e.g. `no runs recorded under <base>`)
- Recommended default: A — AC-1 asks for "a stable 'no runs' form" (`run-observability.md`:670) and `runs list` already prints the literal `no runs`, so one vocabulary describes an empty root everywhere
- Pin: `aidw/cli.py:runs`
- Costs: A — terse, but consistent with the existing empty-root wording; B — more informative, but invents a second empty-root string the operator must learn and a path that may leak into scripted output

### 8. Whether `summary` gains `--json` in this task

- Options: A — `summary` is text-only in OB3.1 (no `--json`), matching §6.2's synopsis and the Done when, which names `--json` only for `stats` | B — add `--json` to `summary` now, emitting `SummaryView.to_dict()`
- Recommended default: A — §6.2's concrete synopsis shows no `--json` on `summary` (`run-observability.md`:463–464) and the entry's Done when pins `--json` only for `stats`; `SummaryView.to_dict()` already exists for the TUI/HTTP consumers, so a later CLI `--json` is a one-line surface change amending §6.2, not new query work
- Pin: `aidw/cli.py:runs`
- Costs: A — §1's loose "with `--json` output for scripting" promise (:87) stays unmet for `summary` until a later amendment; B — satisfies §1's prose, but adds a surface beyond the Done when and obliges a §6.2 synopsis amendment in the same PR

## Decision

- decision 1 :: A — the flat-action idiom is the codebase's own (`gate`) and a sub-app would rework the pinned top-level-only misplaced-global guard
- decision 2 :: A — §6.2 pins `--repo <slug>` and the guard exempts a redeclared spelling, so non-`stats` actions keep today's exit-2 diagnosis with no contract change
- decision 3 :: A — Z105(b) fixes the dataclass's deterministic dict form as the `--json` shape and §7.1 makes `--by`/`--metric` presentation, so the full `to_dict()` is emitted
- decision 4 :: A — the entry's Notes pin lazy sync for its views and §9/AC-5 require a fresh install and a deleted DB to show data now
- decision 5 :: A — WAL readers proceed while a writer is active and Z93(d)'s bounded wait exists so a wedged peer never hangs a view, so read the existing DB with a note
- decision 6 :: A — `SyncResult` is returned so a caller reports what happened, and a stderr note keeps excluded damaged runs auditable without touching stdout/JSON
- decision 7 :: A — AC-1's "stable 'no runs' form" and `runs list`'s literal `no runs` give one empty-root vocabulary
- decision 8 :: A — §6.2's synopsis and the Done when name `--json` only for `stats`, and `SummaryView.to_dict()` is already ready for a later surface amendment

## Applied

Applied the eight answers in `## Decision` (all recommended defaults, 1A–8A) on 2026-12-10, and
nothing else.

- **Decision 1 (A).** `docs/specs/run-observability.md` §6.2 records the two new actions as
  flat on the existing `runs` command, `stats`' options declared on it (the `gate` precedent),
  so `GlobalOptionsGroup`'s top-level-only option map is untouched.
- **Decision 2 (A).** §6.2 and `docs/specs/06-configuration.md` §14 fix `--repo <slug>` as
  `stats`'s filter — a redeclaration of the global spelling — while `list`/`show`/`resume`
  keep the exit-2 usage error naming the global placement.
- **Decision 3 (A).** §7.1's container bullet and AC-2 fix `--json` as the full
  `StatsView.to_dict()` — all three groupings, every metric — with `--by`/`--metric` selecting
  the text rendering only.
- **Decision 4 (A).** The header amendment and OB3.1's `Notes` state that this task's two views
  wire the lazy sync and OB3.2 extends it to `failures`/`list`/`show` rather than introducing
  it; §4.1 already named `summary`/`stats`/`failures` as the commands that sync first, so no
  sentence there moved and OB3.2's block is untouched (its wording is its own PR's edit).
- **Decision 5 (A).** §9's `Concurrent sync` bullet fixes the `SyncLockTimeout` answer: read
  the existing WAL snapshot and say so once on stderr, exiting 1 only when the DB cannot be
  opened at all.
- **Decision 6 (A).** §9 gains the skipped-damaged-run bullet: one stderr line naming
  `SyncResult.unreadable`, with stdout and `--json` unchanged.
- **Decision 7 (A).** AC-1 and §6.2 fix the empty root as the literal `no runs` line
  `aidw runs list` prints, exit 0.
- **Decision 8 (A).** §6.2 and AC-1 fix `summary` as text-only here, `--json` belonging to
  `stats` (and later to `failures`/`list`/`show`).
- **Design of record.** §6.2, §7.1, §9, §11 and §12 carry the rules, and the header gains the
  matching *Amended (10-OB3.1 preflight)* paragraph — that document's own convention for a
  preflight amendment.
- **Finding closed.** `docs/specs/06-configuration.md` §14's `aidw runs` synopsis now lists
  `summary`/`stats` with `stats`'s options and the `--repo` note, so the entry's cited CLI
  section no longer omits the surface it ships. No test pinned that line.
- **Decision log.** `docs/specs/08-decisions.md` §17 gains **Z107** — the next free id after
  Z106, appended, nothing renumbered — recording all eight answers with the alternative each
  rejected.
- **Roadmap.** `docs/tasks/10 - Run observability.md` OB3.1's `Done when`, `Tests` and `Notes`
  state the settled readings and name `run-observability.md` §6.2/§7.1/§9 with §17 Z107 as
  their home. Nothing else in the entry moved; OB3.2's `Done when`/`Tests`/`Deliverable` are
  what they were.
- The `## Coverage` fragments below were re-synced to the new `Done when` block and verified
  with the repo's own checker (`aidw.workflows.citations._preflight_report_gaps`), not by eye.

## Coverage

- entry ::   - Done when: `aidw runs summary` prints the summary and exits 0 
- decision 7 :: (on an empty root the⏎    literal `no runs` line `runs list` prints)
- entry :: ; `aidw runs stats --by⏎    model|day|workflow --metric cost|tokens|duration|all --since/--until 
- decision 2 :: --repo 
- entry :: --json`⏎    prints the aggregates, with 
- decision 3 :: `--json` emitting the full `StatsView` dict whatever⏎    `--by`/`--metric` select, 
- decision 8 :: and `summary` staying text-only
- decision 1 :: ; both actions attach flat to⏎    the existing `runs` command, so 
- decision 2 :: `--repo` is `stats`'s slug filter while⏎    `list`/`show`/`resume` still refuse it with the exit-2 usage error naming the global⏎    placement
- decision 4 :: ; both views sync lazily when the DB is missing or stale, 
- decision 5 :: read the existing DB⏎    with a one-line stderr note when a peer holds the sync lock past the timeout
- decision 6 :: , and name a⏎    skipped-damaged-run count on stderr when that sync skipped any
- entry :: ; and the new tests are⏎    green.
