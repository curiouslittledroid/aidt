# Implementation Summary — 10-OB4.1: Ship the `aidw dashboard` TUI as an opt-in extra

## The problem it was solving

Run observability had, before this task, the taxonomy and index (OB1), the query functions
(OB2) and the CLI surfaces (OB3), but no human-facing, explorable view of that data. The
`docs/specs/run-observability.md` §6.3 design calls for a read-only TUI over the query layer,
and it was the last presentation task before OB5.1's HTTP view.

The gap was not merely "no TUI". §6.3's table must be filterable by repo, workflow, outcome,
model and day, and must show a summary header plus cost-by-model and cost-by-day panels. The
existing pure query functions could not supply that table honestly: as the build results
record, `active`, `failures` and `summary` cannot reach a succeeded run older than seven days.
So there was no legal query path for an all-time, filterable run table, and §7.1's rule that
the query functions are the only query path forbids letting the TUI reach into the tables
itself. Alongside that, the detail view had to agree with `aidw runs show`, and the TUI had to
remain optional so the core package acquires no hard dependency (AC-8).

## The core idea

The central move was to add a fifth pure query function, `runs(...)`, returning a frozen
`RunsView`, rather than invent a special path for the TUI. Once that function exists and is
filterable by repo, workflow, outcome, model and inclusive UTC day bounds, the TUI becomes a
presentation layer over views fetched once at open: filtering and sorting happen in memory, and
a filter or sort change re-renders without re-querying. That decision kept §7.1's "only query
path" rule intact and made the alternative — a screen that `SELECT`s the tables directly — a
non-option.

Two consequences follow directly. Because `runs` has no `model` column and the schema's
`_COLUMNS` is the single source the DDL and INSERTs derive from, a new column would be a
cache-rebuild event; instead the model dimension is a `stages` semi-join carried on each row as
`models: tuple[str, ...]`, which also gives the in-memory model filter the same semantics as
the SQL filter. And because the detail panel and `aidw runs show` must never disagree, the
`runs show` renderer was extracted into `aidw/report.py` and shared, with Pi-log recovery kept
before rendering. The build results record that these readings were settled in §17 Z112/Z113.

## What was built, piece by piece

The foundation is the new `runs(conn, *, repo=, workflow=, outcome=, model=, since=, until=)`
function in `aidw/observability.py`, beside `active`. It is SELECT-only over a caller-owned
connection — it opens no database, makes no directory and writes nothing, which is the literal
purity rule of §7.1. It returns one row per run, newest-first by `created_at` with
`(repo_slug, run_id)` breaking ties, filters that select rows without reshaping the view,
inclusive UTC `since`/`until` day bounds, and the `stages` semi-join that supplies each run's
distinct models sorted ascending for determinism. This function exists precisely because the
existing three could not reach an old succeeded run, and it is what makes the table's filters
and both cost panels possible without breaking the query-layer contract.

On top of it sits `aidw/dashboard.py`, a new module holding `DashboardApp` and its supporting
pieces. The app renders a summary header, the run `DataTable` (filterable and sortable in
memory), the cost-by-model and cost-by-day panels, a detail panel, and an in-app status area.
The filter layer, the table-row projection, the summary header and the cost panels are plain
functions so they can be tested without a terminal. The open path mirrors
`aidw/cli.py:_view_connection`: it lazily syncs when the index is missing or stale, reads the
existing index under a lock timeout rather than failing, opens read-only, and shows §9's two
notes — a skipped damaged run and a lagging peer — in the status area with the same wording.
The status area rather than stderr is deliberate: Textual's alternate screen wipes anything
printed before `run()`, so the notes must render in the app. A manual refresh key re-runs the
open path; there is no background timer.

The detail panel resolves the selected row's own repo (`<state-root-base>/<repo_slug>/runs/<run-id>/state.json`),
not the current working repo, and renders it through the extracted renderer. That extraction
lives in `aidw/report.py`, which now owns `run_outcome`, `recovered_stage`, `run_row`,
`show_lines`, `show_dict` and §9's two notes as `index_unreadable_note` and `INDEX_LAGGING_NOTE`.
`aidw/cli.py`'s `runs show` branch delegates to it with text and `--json` output unchanged
(AC-10). Keeping recovery before rendering matters because `_recovered_stage` fills
`tool_seconds`/`tool_breakdown` for records that predate them; a renderer fed unrecovered
stages would silently diverge text from JSON.

In `aidw/cli.py` the command is a flat `dashboard` registered with `@_command()`, not a Typer
sub-app, so the misplaced-global guard and the `SUBCOMMANDS` footnote test keep their flat-command
assumptions. The action positional defaults to the TUI, and the module-level action-token tuple
`DASHBOARD_ACTIONS` is deliberately empty in this task — `serve` is OB5.1's and is refused at
exit 2, outside the expected set. The `textual` import happens only inside the dashboard action;
on failure the CLI prints one stderr line naming the `tui` extra and its install command and
exits 1, so a missing extra cannot be confused with a typo'd flag (exit 2 stays argv misuse).

Packaging is the final piece: `pyproject.toml` gains `tui = ["textual"]` with no version bound
in `[project.optional-dependencies]`, and mirrors `textual` into `[dependency-groups] dev`.
The mirror exists because CI runs a plain `uv sync --frozen`; with it, the unchanged frozen gate
executes the TUI component tests instead of skipping them, while the package itself gains no
hard dependency. `uv.lock` is re-synced for the new dev edge (resolved `textual` 8.2.8). Finally,
the two shipped-status sentences move — §16's observability cell in `docs/specs/07-quality.md`
and the Status header of `docs/specs/run-observability.md` both read TUI implemented / HTTP
view pending — and §17 Z113 records the implementation and the readings left to the code.

## What it deliberately did not do

The task prompt marks several things out of scope and the build results confirm none of them
was started. OB5.1 (`aidw dashboard serve`, the HTTP view, `aidw/dashboard_serve.py`) remains a
separate task; `serve` is still an unknown action refused at exit 2 and is not in the expected
set. OB6.1's interactive actions (resume, open-PR) are likewise absent — v1 is read-only per
§6.5. There is no background refresh timer, no sixth query function, no index schema change
(`SCHEMA_VERSION` stays 1) and no CI workflow edit. The `tui` extra carries no version bound and
there is no `rich`-extra rework, because the entry pins the extra literally. Delivery — commit,
push, pull request — is left to the `/pr` stage; the build-results header records that no pull
request was open at recording time.

## Verification

The build results record the repository's configured gates plus the template's build and
whitespace rows, all gated at tree `36d3924004e3` with the scope
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks`.
`uv sync --frozen` passed (`Checked 24 packages in 0.79ms`), `uv build` into a `mktemp -d`
passed (the wheel built successfully), `uv run --frozen pytest` passed with `3758 passed in
65.69s`, `uv run --frozen aidw doctor` passed all 26 checks with 2 warnings (dirty working tree,
missing `.mcp.json`), `aidw prompts check` passed with 0 errors and 0 warnings, `aidw agents
validate --strict` passed with 12 agent configs and 0 errors and warnings, and `git diff
--check` exited 0 with no output. The targeted run over `tests/test_dashboard.py`,
`tests/test_observability.py` and `tests/test_cli.py` passed all `351` tests in 9.81s, and
`tests/test_dashboard.py` collects 24 cases, none skipped because `textual` is present via the
dev mirror.

One row is not verified: the lint row is **unverified**, because no linter, formatter or
type-checker is configured in this repository (`AGENTS.md`, "Gates — run exactly these, and only
these"; `docs/specs/07-quality.md` §15), and the build results record that no lint command was
invented. The build results also note two recording deviations rather than failures: `uv build`
is not one of the repo's named gates and was run explicitly as the template's Build row, and the
`suite` gate was cited rather than re-run — `aidw gate run suite` reported `reused: gate 'suite'
passed for tree 36d3924004e3 … (3758 passed in 65.69s …)`, which is the same run's own recorded
observation of the same content, not a second unreviewed execution. Every task-specific gate row
in the build results is marked ✅ and is covered by those full-suite and targeted runs; no row
was re-run to obtain a status.
