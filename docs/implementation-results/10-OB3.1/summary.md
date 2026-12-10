# Implementation Summary — 10-OB3.1: Ship `aidw runs summary` and `stats`

## The problem it was solving

`aidw` already records everything an operator needs to know about what it ran, what it cost and
what failed — but only one run at a time. The flat `aidw runs` command could `list` runs and
`show` one run by id, and nothing else. There was no answer to "what did I spend today", "which
model is costing me the most", "which runs failed this week and why", or "what is running right
now across my repos", even though the underlying `state.json` records held every number needed
to answer them (`docs/specs/run-observability.md` §1).

Epic OB2 had already built the missing half of that story: a derived, delete-safe SQLite index of
the run state and the pure read functions — `SummaryView` and `StatsView` in
`aidw/observability.py` — that answer the aggregate questions (§7.1). What was still absent was
the CLI surface that renders them. OB3.1 is the first entry of Epic OB3 (CLI views), and it
closes that gap for two of the four planned views: `aidw runs summary` and `aidw runs stats`.

## The core idea

The central decision was that the two views attach **flat to the existing `runs` command**, with
`stats`'s options declared on that shared command — the shape the `gate` command already
established — rather than as a Typer sub-app. Everything else follows from what that forces.

Because a Typer-required `--by` on a shared command would fail bare `runs`, `list`, `show`,
`resume` and `summary` at parse time, before any action branch could run, every option is
declared optional and per-action validity is checked in the command body instead (Z107(a)).
`stats` without `--by`, malformed dates, invalid `--by`/`--metric` choices and `summary --json`
therefore all exit 2 as usage errors from inside the body, without a traceback. The same
reasoning applies to `--repo`: redeclared on `runs` as `stats`'s slug filter the way `exec`
redeclares a global spelling, it must stay an exit-2 usage error — naming the corrected global
placement — for every non-`stats` action, and it must never feed target resolution (Z107(b)).

The second decision that shaped the work was keeping the read path honest. `--json` always emits
the full `StatsView.to_dict()`, so `--by` and `--metric` are presentation only and the JSON is
byte-identical under any selection (Z107(c), AC-2). Reads go through a new read-only
`open_db_readonly`, never `open_db`, which is the write path whose whole-file corrupt-DB
replacement must not run while a peer holds the sync lock (§4, §9, Z107(e)). And "empty root"
means zero runs in the index — `run_count(conn) == 0` — not an empty `SummaryView`, because a
root whose runs are all older than seven days has an empty today-picture but is not empty
(Z107(g), Z108(d)).

The recorded build results name no competing option that was rejected on grounds other than
these; the Z107 preflight decisions were taken as binding, and the implementation's job was to
follow them rather than reopen them.

## What was built, piece by piece

**The read primitives in `aidw/observability.py`.** Three small pure read helpers — `is_stale`
(§4.1's staleness probe), `run_count`, and `open_db_readonly` with its `IndexUnavailable`
error — exist so that §7.1's one-query-path rule survives contact with the CLI. The spec fixes
the staleness *rule*, not where the helper lives; seating the probe and the count here keeps SQL
out of the command layer, and the read-only open keeps the lock-timeout path from ever becoming a
second rebuild.

**The renderers in `aidw/report.py`.** `summary_lines` and `stats_lines` turn the shipped frozen
dataclasses into text: the summary prints today's outcome counts, active runs, recent failures
and today's cost (AC-1); the stats renderer lays out the selected `--by` grouping and the
selected `--metric` columns over the full structure. Alongside them sit `STATS_GROUPINGS`,
`STATS_METRICS` and `STATS_METRIC_ALL` — one vocabulary shared with the CLI's validation, so the
help text, the error messages and the renderer cannot drift apart. This layer is formatting only
and deliberately does not re-round aggregates, because §7.1's `_stat_groups` docstring pins
rounding as presentation and six-decimal rounding was already found to corrupt sums.

**The command surface in `aidw/cli.py`.** This is where the two actions, their options, the
per-action usage validation, the `--repo` slug filter that leaves target resolution alone, and
the shared `corrected_placement_message` formatter live. It is also where the lazy sync is wired
into both views: the views run `sync` first if and only if the index is missing or its
`last_sync_at` is older than the newest `state.json` mtime (§4.1, AC-5), because a missing or
stale index must never render as an empty index while runs exist. Two stderr notes complete the
failure behaviour: a `SyncLockTimeout` reads the existing rows with one note that the numbers may
lag the peer's sync (exit 1 only when the index cannot be opened at all), and a lazy sync that
skipped `SyncResult.unreadable > 0` damaged runs names that count once on stderr while leaving
stdout and `--json` untouched.

**The tests in `tests/test_cli.py`.** The new cases are built over a seeded state tree with known
costs, tokens and durations across days, models and workflows, so the expected summary counts and
per-grouping sums are hand-calculated rather than derived from the code under test. They cover
the text renderings, `--json` byte-identity across selections, the empty root versus the
old-only root, `stats --repo` filtering against non-`stats` refusal and the working global
`--repo`, the three lazy-sync cases (missing, stale, fresh), the lock-timeout stale read, the
unopenable-index exit, the skipped-damaged-run note, the usage-error exits, AC-5's
delete-the-index reproduction, and seeded property runs.

**The traceability row in `docs/specs/08-decisions.md`.** The preflight had already amended
§6.2/§7.1/§9/§11/§12 and §14's synopsis and logged Z107, so the implementation added only row
Z108, recording the readings the spec left to the code: the helper seat and signatures,
`mode=ro`, the empty-root rule, `summary` ignoring stats-only selectors, and the shared placement
formatter.

## What it deliberately did not do

The task stopped at the two views, and each omission was a documented decision rather than an
oversight.

OB3.2 — `runs failures`, `runs sync`, `--json` on `list`/`show`, and extending lazy sync to
those views — is the next roadmap entry and was left untouched, including its roadmap block.
OB4's `dashboard` TUI and OB5's `dashboard serve` HTTP view consume the same structures later and
were left for their own tasks. `--json` was deliberately not added to `summary`, which stays
text-only (Z107(h)). No spec or roadmap re-decision was made, because the preflight already owned
that work and the implementation's only documentation edit was the Z108 traceability row. And no
commit, push or pull request was opened — delivery belongs to the `/pr` stage.

The spec's own §15 out-of-scope list — multi-machine aggregation, writing through the index,
authentication/TLS, rollup tables, and any change to `SCHEMA_VERSION` or the `state.json` writers
— remains out of scope; this task did not narrow it.

## Verification

Every gate the repository defines was run against a single tree, `5a967331c49d`, and every one
passed. `uv sync --frozen` and `uv build` into a temporary out-dir succeeded (sdist and wheel for
`aidt-3.0.2`). `uv run --frozen pytest` passed in full: 3668 tests, 66.24s. `uv run --frozen aidw
doctor` reported 26 checks with 0 failures and 2 warnings (a dirty branch and a missing
`.mcp.json`). `uv run --frozen aidw prompts check` reported 0 errors and 0 warnings, `uv run
--frozen aidw agents validate --strict` reported 12 agent configs with 0 errors and 0 warnings,
and `git diff --check` exited 0 with no output.

The build results record three deliberate deviations, and they are citations rather than
substitutions. No `lint` gate exists in this repository, so none was invented — the gates
recorded are the ones `AGENTS.md` names plus the template's `uv build` and `git diff --check`.
The `suite` gate was **cited rather than re-run**: `aidw gate run suite` reported the gate as
reused, having passed for the same tree `5a967331c49d` at 2026-12-10T08:42:16Z by the
`update-traceability` stage, and the recorded observation is used with that origin stated instead
of buying the suite twice. `tests/test_cli.py` was likewise not run a second time: its 198
collected cases are inside the full-suite run above, and the build results state that only the
collection count was taken — the task-specific gate rows are all covered by that single
full-suite run, with no subset re-run.

All eleven task-specific gate rows are recorded as passing, each naming the tests that cover it:
the summary text and its active-vs-failure classification, the stats text grouping and columns
plus the `--repo`/day-bounds filter, the full-and-identical `stats --json`, the empty root versus
the old-only root, the three `--repo` placement cases, the help and unknown-action message plus
shared-option parseability, the three lazy-sync cases and the unopenable-index exit, the skipped
damaged run's stderr note, the four usage-error exits, and AC-5's identical output with no
`state.json` byte moved.

There are no recorded failures and no `unverified` rows. The two `doctor` warnings are the only
non-clean signal in the record, and they are pre-existing environmental conditions — a dirty
working branch and an absent `.mcp.json` — not verification of this change failing.
