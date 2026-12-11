# Preflight report — 10-OB4.1

Verdict: READY

- Phase: 10
- Task: OB4.1
- Branch: 10-OB4.1-preflight
- Base commit: e05c38b
- Focus: —

## Findings

- **The run table has no query function to render it (decision 1, owner).** The `Done when`
  demands a "filterable run table … over the OB2.2 query functions", but OB2.2 shipped exactly
  four functions — `summary`, `stats`, `failures`, `active` (`aidw/observability.py:1845`,
  `:1576`, `:1773`, `:1815`) — and none returns a general list of runs: `active` returns only
  `is_active` rows, `failures` only reason-carrying runs, `summary` only today's counts plus the
  seven-day failure window. `docs/specs/run-observability.md:613` declares the four functions
  "the only query path … no surface queries the tables itself", while §6.3
  (`docs/specs/run-observability.md:573-578`) demands "a run table filtered live by
  repo/workflow/outcome/model/day". The two sections cannot both hold as written: a succeeded
  run older than seven days is unreachable through any OB2.2 function. The `model` filter has
  no `runs` column either — model lives on `stages` (`docs/tasks/10 - Run observability.md:207`,
  OB2.2 Notes) — so the table's query needs a stages join. Settling this changes the shared
  query contract OB5.1 also consumes, so only the owner can take it.
- **The missing-`textual` exit code is unpinned (decision 4, owner).** §14's exit-code
  vocabulary (`docs/specs/06-configuration.md:308-309`: 0 success, 1 stage/gate failure,
  2 usage/config error, 3 blocked, 4 refusal) does not name a missing-optional-dependency
  case, and no in-repo degradation precedent exists: the `rich` extra
  (`pyproject.toml:17`) is declared but never imported by `aidw/` (`git grep -n "import rich"
  -- aidw/` is empty; typer itself hard-depends on rich, `uv.lock:283`). The nearest precedent
  is `config show`'s fail-closed stderr + `EXIT_STAGE_FAILURE` (`aidw/cli.py:1306-1308`).
- **The cited section is a pointer, not the contract.** `docs/specs/07-quality.md` §16
  (`docs/specs/07-quality.md:57-83`) is the Build-state table; its observability row
  (`docs/specs/07-quality.md:75`) says "TUI and HTTP views pending" and cites
  `docs/specs/run-observability.md` and §17 Z84 as evidence. The operative TUI contract is
  `docs/specs/run-observability.md` §6.1/§6.3/§7.1/§12, which the phase preamble names as the
  design of record (`docs/tasks/10 - Run observability.md:12-14`). The citation chain resolves;
  it is not a blocker, but no coverage fragment is settled by §16's own text, so none is tagged
  `cited 07-quality.md`.
- **Consequential re-baselines the entry's Deliverable does not name** (the author stage decides
  bundling; they are mandatory, not optional):
  - `tests/test_cli.py:3113-3131` pins `SUBCOMMANDS`, the tuple of every registered command, so
    a new `dashboard` command fails the X3.2 Global-options test until the tuple gains it.
  - `docs/specs/06-configuration.md` §14's CLI reference (`:210-273`) has no `aidw dashboard`
    line; AGENTS.md requires the doc to track the CLI surface.
  - `docs/specs/07-quality.md:75`'s "TUI and HTTP views pending" goes stale for the TUI half.
    Proposed text: "CLI views and TUI implemented (Phase 10 OB1–OB4); HTTP view pending".
  - If decision 1 takes option A, `docs/specs/run-observability.md` §7.1 must gain the fifth
    function in the same PR, and a new §17 row must record it (AGENTS.md: record new decisions
    in `docs/specs/08-decisions.md`, not only in code).
- **The entry pins the extra's content literally as `tui = ["textual"]`** — no lower bound,
  unlike the `rich = ["rich>=13"]` precedent (`pyproject.toml:17`) and the phase vocabulary
  table (`docs/tasks/10 - Run observability.md:72`). Implement it literally; adding a bound
  would deviate from the entry's own wording and is not a seam this report opens.
- No gate-impact line is named and none is needed: no prompt, script, stage id, `when=` token
  or config key changes, so `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` (`aidw/inventory.py`),
  `STAGE_IDS`, `prompts check`, `agents validate --strict` and `doctor` are untouched
  (Z84's gate-impact paragraph, `docs/specs/08-decisions.md:168`, still holds for this task).

## Premises verified

- Entry is unticked at `docs/tasks/10 - Run observability.md:307` (`- [ ]`), and every earlier
  entry in the phase file is ticked: OB0.1, OB1.1, OB1.2, OB2.1, OB2.2, OB2.1a, OB3.1, OB3.2
  (read in full; OB2.2 at `:191`, OB3.2 at `:287`). The only prerequisite the `Done when`
  names — "the OB2.2 query functions" — exists and is ticked.
- The four OB2.2 query functions exist and are pure SELECTs over a caller-owned connection:
  `aidw/observability.py:1576` (`stats`), `:1773` (`failures`), `:1815` (`active`), `:1845`
  (`summary`); each returns a frozen dataclass with `to_dict()` (`StatsView` at `:1436`,
  `SummaryView` at `:1468`). No all-runs query exists (`grep -n "^def " aidw/observability.py`
  read in full; `run_count` at `:1535` counts only).
- `pyproject.toml:16-17` has exactly one optional group, `rich = ["rich>=13"]`; no `tui` group.
  `uv.lock:34` pins `provides-extras = ["rich"]`; `textual` appears nowhere in `uv.lock`
  (`grep -n textual uv.lock` empty). Adding the extra therefore owes a lock re-sync in the
  same change (AGENTS.md frozen-lock rule).
- The dev group (`pyproject.toml:46-55`) holds hatchling/pytest/pytest-xdist only, and CI runs
  plain `uv sync --frozen` then `uv run --frozen pytest` (`.github/workflows/ci.yml:43,46`) —
  proof the dev group is what the frozen gate installs, and that textual is absent from the
  test environment today.
- No `dashboard` command is registered: `grep -n "dashboard" aidw/*.py` is empty; every command
  is a flat `@_command()` registration (`aidw/cli.py:373-381`), and multi-action surfaces
  (`runs`, `gate`, `agents`, `worktree`) take an action positional with an exit-2 unknown-action
  refusal (`aidw/cli.py:2268-2271`). `tests/test_dashboard.py` does not exist yet — this task
  creates it (Tests bullet), consistent with §12's "component-level tests … no terminal
  automation required for v1" (`docs/specs/run-observability.md:852-853`).
- The lazy-sync/read machinery the dashboard can reuse exists: `_view_connection`
  (`aidw/cli.py:1895`, lazy sync + lock-timeout stale read + skipped-run stderr note),
  `read_guard`/`is_stale`/`open_db_readonly` (`aidw/observability.py:553`/`:607`/`:502`),
  `SYNC_LOCK_TIMEOUT_SECONDS` (`:128`). §9 fixes the semantics (`docs/specs/run-observability.md:679-777`).
- §6.3 (`docs/specs/run-observability.md:573-578`) pins the four widgets (summary header, live
  repo/workflow/outcome/model/day-filtered run table, cost-by-model and cost-by-day panels, a
  details shortcut) and the one-rendering rule; §6.1 (`:486-499`) and Z84(c)
  (`docs/specs/08-decisions.md:168`) pin one package, `textual` as the only new optional
  dependency, and AC-8 (`docs/specs/run-observability.md:804`) pins no new hard dependency.
- The `runs show` detail rendering is inline in the CLI, not a shared renderer
  (`aidw/cli.py:2135-2210`), and reads the current repo's `runs_root`
  (`aidw/cli.py:2099,2139`); a cross-repo dashboard detail must resolve
  `<state-root-base>/<repo_slug>/runs/<run-id>/state.json` itself. Pi-log recovery
  (`_recovered_stage`, `aidw/cli.py:2013`) runs before rendering, so an index-only detail would
  diverge from `runs show` (decision 5).
- Exit-code constants: `EXIT_STAGE_FAILURE = 1`, `EXIT_USAGE = 2`, `EXIT_BLOCKED = 3`
  (`aidw/cli.py:103-105`), matching `docs/specs/06-configuration.md:308-309`.
- The `Done when` block quoted by the stage context matches the file byte for byte
  (`sed -n '307,312p' "docs/tasks/10 - Run observability.md" | cat -et`, four-space
  continuation indents, no trailing whitespace).

## Not checked

- Actual interactive behaviour of a Textual app (no terminal automation in v1, and no TUI was
  launched); `textual` is not installed in this environment and was not installed.
- Textual's API surface and version compatibility — the entry pins no bound, so the
  implementer resolves the current API at build time.
- The full gate suite (`pytest`, `doctor`, `agents validate`, `prompts check`) was not run;
  preflight runs only the commands a finding needs.
- The plan a later `aidw prompt 10 OB4 OB4.1` run would print — not invoked (no model spend).

## Decisions

### 1. What query feeds the filterable run table, given OB2.2's four functions cannot list all runs

- Options: A — add a fifth pure query function `runs(conn, *, repo=None, workflow=None, outcome=None, model=None, since=None, until=None)` to `aidw/observability.py` returning a frozen `RunsView` (model filter via a stages join), and amend `docs/specs/run-observability.md` §7.1 plus a new §17 row in the same PR | B — compose the table from `active` + `failures` + `summary.recent_failures` only | C — let the TUI SELECT the `runs` table directly
- Recommended default: A, because it is the only option that satisfies both the `Done when`'s "filterable run table" and §7.1's one-query-path rule; B silently omits succeeded and older runs, C breaks the shared contract OB5.1 inherits
- Pin: `aidw/observability.py:runs` (the new function, beside `active` at `:1815`)
- Costs: A — owner must approve a contract amendment (§7.1 text, a §17 row, a new frozen dataclass and its tests) before authoring; B — no contract change but the done-condition is unmeetable as written and the table is misleading; C — no new function but a second divergent query path §7.1 explicitly forbids, and OB5.1 would inherit the divergence

### 2. Where live filtering happens: in-memory over one fetched view, or re-query per filter change

- Options: A — fetch once (unfiltered, all-time) and filter/sort in memory inside the TUI, panels defaulting to the full window `stats` already returns when `since`/`until` are `None` | B — re-run the query functions with filter arguments on every filter change
- Recommended default: A, because Z105(g) already says "a presentation layer re-sorts without re-querying" (`docs/specs/run-observability.md:648-651`) and §10 bounds the data at a few hundred KB to low MB
- Pin: `aidw/dashboard.py:RunTable` (the new table widget's filter layer)
- Costs: A — the whole run set is held in memory (bounded by §10's stated scale) and a refresh re-fetches everything; B — more query round-trips and a connection lifecycle inside the app, but scales past §10's bounds without rework

### 3. How the frozen pytest gate gets `textual` so the component tests actually execute

- Options: A — mirror the extra into `[dependency-groups] dev` (e.g. `textual` alongside pytest), re-sync `uv.lock`, CI unchanged; the missing-`textual` test simulates absence by monkeypatching the import guard | B — extra only, tests use `pytest.importorskip("textual")`, and CI's sync gains `--extra tui`
- Recommended default: A, because CI's plain `uv sync --frozen` (`.github/workflows/ci.yml:43`) installs the dev group (pytest itself arrives that way), so "component tests are green" is proven by the existing gate with no CI edit; the hatchling-in-dev precedent (`pyproject.toml:47-50`) covers test-only deps, and AC-8's no-hard-dependency rule is about the package, not the dev env
- Pin: `pyproject.toml:dev` (the `[dependency-groups]` dev list, with the `uv.lock` re-sync it owes)
- Costs: A — textual and its transitives enter every dev env and the lock, and the absence test must fake the import failure rather than observe a real one; B — the product install stays minimal but CI is edited and any env without the extra passes the gate vacuously via skips

### 4. The exit code and message when `textual` is not installed

- Options: A — exit 1 (`EXIT_STAGE_FAILURE`) with one stderr line naming the extra and the install command (e.g. "`aidw dashboard` requires the 'tui' extra; install it with `uv sync --extra tui` or `pip install aidt[tui]`") | B — exit 2 (`EXIT_USAGE`), treating the missing dependency as §14's "usage/config error"
- Recommended default: A, because the argv was valid and the nearest fail-closed precedent (`config show`, `aidw/cli.py:1306-1308`) exits 1 on an unusable environment while exit 2 stays reserved for argv misuse
- Pin: `aidw/cli.py:dashboard` (the new command's lazy-import guard; textual is imported only inside the action so the core CLI never needs it)
- Costs: A — extends exit 1's §14 meaning ("stage or gate failure") to an environment failure, which the owner should record; B — matches §14's "config error" wording literally but makes a missing extra indistinguishable from a typo'd flag to scripts

### 5. What the details key opens and where its content is read from

- Options: A — Enter opens a detail panel rendered from the run's own `state.json` at `<state-root-base>/<repo_slug>/runs/<run-id>/`, reusing the `runs show` rendering (extracted from `aidw/cli.py:2135-2210` into a pure `aidw/report.py` renderer, Pi-log recovery included) | B — an index-only panel rendered from the `runs`/`stages`/`gate_outcomes` rows, on a different key (e.g. `d`)
- Recommended default: A, because §6.3's one-rendering rule and AC-6's one-vocabulary rule mean the detail must show what `runs show` shows, and the index lacks the recovered tool-timing fields the show path displays
- Pin: `aidw/cli.py:runs` (the show branch the shared renderer is extracted from)
- Costs: A — a renderer extraction that re-baselines the pinned `runs show` tests, plus a cross-repo `state.json` read path; B — no refactor but a second, divergent rendering of a run, which §6.3 exists to prevent

### 6. The dashboard's index lifecycle: sync on open, refresh during the session, and where §9's notes render

- Options: A — mirror `_view_connection`'s semantics at open (lazy sync when stale, lock-timeout stale read, read-only connection), surface the two §9 notes (skipped-damaged-run count, lagging-peer note) in an in-app status/footer area with the same wording, and offer a manual refresh key that re-syncs | B — a periodic background re-sync timer with the notes in the same status area
- Recommended default: A, because §9 fixes the open-time semantics for every query command and v1 needs no timer; pre-app stderr notes would be wiped by Textual's alternate screen, so the in-app area is the only surface the operator actually sees
- Pin: `aidw/cli.py:_view_connection` (the lifecycle and note wordings the dashboard mirrors)
- Costs: A — numbers can lag until the operator presses refresh, and the note wording is duplicated in a second surface; B — always-fresh numbers but a timer, a re-entrant sync path and lock contention the spec never asked for

### 7. The command's registration shape, given OB5.1 will add `aidw dashboard serve`

- Options: A — a flat `@_command()` `dashboard` with an optional action positional defaulting to the TUI, unknown actions refused at exit 2 naming the expected set (the `runs`/`gate` precedent), so OB5.1 adds `serve` as one more action | B — a Typer sub-app with `invoke_without_command=True` whose callback opens the TUI
- Recommended default: A, because every multi-action surface in this CLI is flat (`aidw/cli.py:2038`, `:2448`), the misplaced-global guard and `SUBCOMMANDS` pin already assume flat commands, and OB5.1's synopsis (`docs/specs/run-observability.md:580-587`) reads as an action
- Pin: `aidw/cli.py:dashboard` (the registration; `tests/test_cli.py:3113`'s `SUBCOMMANDS` gains `dashboard` with it)
- Costs: A — the action vocabulary must be declared now with only the default action implemented (`serve` stays OB5.1's); B — idiomatic Typer nesting but a second command shape the global-option guard, help footnote tests and §14 synopsis style do not currently cover

### 8. Which module name ships the TUI, of the two the Deliverable offers

- Options: A — `aidw/dashboard.py` | B — `aidw/dashboard_tui.py`
- Recommended default: A, because it matches the command name and OB5.1's `aidw/dashboard_serve.py` already carries the surface suffix, so the unsuffixed module is the TUI by symmetry
- Pin: `aidw/dashboard.py:DashboardApp` (the new module and its App class)
- Costs: A — the name `dashboard` is generic if a third surface ever lands in one module; B — explicit about the surface but asymmetric beside `dashboard_serve.py` and longer to import

## Decision

- decision 1 :: A — add a fifth pure `runs` query function and amend §7.1 with a §17 row, the only reading that satisfies both the run table and the one-query-path rule (owner must approve the contract amendment)
- decision 2 :: A — in-memory filtering over one fetched view, as Z105(g)'s re-sorts-without-re-querying wording and §10's bounded scale imply
- decision 3 :: A — mirror textual into the dev group with a lock re-sync so the unchanged frozen CI gate executes the component tests
- decision 4 :: A — exit 1 with one stderr line naming the extra and its install command, the config-show fail-closed precedent (owner must settle the exit-code meaning)
- decision 5 :: A — Enter opens a state.json-backed detail panel through a shared renderer extracted from runs show, keeping one rendering of a run
- decision 6 :: A — sync-on-open with a manual refresh key and the §9 notes in an in-app status area, since the alternate screen hides pre-app stderr
- decision 7 :: A — a flat command with an optional action positional, the runs/gate precedent OB5.1's serve action extends
- decision 8 :: A — aidw/dashboard.py, symmetric with OB5.1's dashboard_serve.py

## Applied

- Decision 1 (A): `docs/specs/run-observability.md` §7.1 becomes five query functions — the new
  `runs` row, its stages-join `model` filter and its place in the deterministic-ordering bullet
  — and §12's query-functions bullet covers it; AC-11 added; §17 **Z112(a)** records it. The
  roadmap entry's `Done when` no longer claims the table sits "over the OB2.2 query functions",
  which the shipped four cannot provide.
- Decision 2 (A): §6.3 pins filtering and sorting in memory over views fetched once at open.
- Decision 3 (A): §12's TUI bullet states the `[dependency-groups]` dev mirror keeps the
  unchanged frozen gate executing the component tests; the entry's `Done when`/`Tests`/
  `Deliverable` name it; §17 **Z112(c)**.
- Decision 4 (A): §9's new missing-extra bullet, and `docs/specs/06-configuration.md` §14 gains
  the `aidw dashboard` synopsis and exit 1's "unusable environment" meaning; the entry's
  `Done when`/`Tests` pin exit 1 and the install line; §17 **Z112(d)**.
- Decision 5 (A): §6.3 pins `enter` → the row's own `state.json` through the `aidw/report.py`
  renderer shared with `runs show`, Pi-log recovery included; §12 re-baselines the `runs show`
  rendering; the entry's `Deliverable`/`Tests` name the extraction; §17 **Z112(e)**.
- Decision 6 (A): §6.3 pins sync-on-open, the manual refresh key and §9's notes in an in-app
  status area; §17 **Z112(f)**.
- Decision 7 (A): §6.3 pins the flat action command; `06-configuration.md` §14 carries the
  synopsis; §17 **Z112(g)**.
- Decision 8 (A): the entry's `Deliverable` names `aidw/dashboard.py` and the
  `aidw/dashboard_tui.py` alternative is closed; §17 **Z112(h)**.
- `docs/specs/07-quality.md` §16's status cell is **not** edited: it states what has shipped, so
  it moves with the implementation's own PR, the Z109/Z110 precedent.
- The `## Coverage` fragments were re-synced to the new `Done when` block and validated with the
  repo's own checker (`aidw/workflows/citations.py:_preflight_report_gaps`, 0 defects).

## Coverage

- entry :: `pyproject.toml` gains a `tui = ["textual"]` optional group,
- decision 3 ::  mirrored into the⏎
- decision 3 ::     dev group so the frozen gate runs the TUI tests;
- entry ::  `aidw dashboard` opens an interactive view⏎
- entry ::     (summary header, filterable run table, cost-by-model and cost-by-day panels,
- decision 5 ::  `enter` to⏎
- entry ::     open a run's details)
- decision 1 ::  over the §7.1 query functions — the OB2.2 four plus the new `runs`⏎
- entry ::     view;
- decision 4 ::  the command exits 1 with one message naming the `tui` extra and its install command⏎
- decision 4 ::     when `textual` is not installed;
- entry ::  and the component tests are green.
