# Summary — 10-OB2.2: Provide the query functions

Branch `10-OB2.2`. This narrative summarises what the branch's build results record; that
document — `build-results.md` beside it under `paths.implementation_results_dir` — remains the
evidence of record for every verification outcome cited here.

## 1. The problem it was solving

OB2.1 shipped the derived SQLite index and its `sync` write path, so run history could be
stored and refreshed, but nothing could read it back in a shape a surface could render. The
task prompt frames OB2.2 as that missing read side of `docs/specs/run-observability.md` §7.1:
four read functions — `summary`, `stats`, `failures` and `active` — answering the aggregations
and views of §7. Without them every later presentation surface (§6.2's CLI, §6.3's TUI, §6.4's
HTTP view) would have to derive run history itself, and §7.1's "one rendering of the data"
rule — no surface queries the tables directly — could not hold.

The gap mattered for two reasons the recorded material makes explicit. First, the answers
("what did today cost, what is running, what failed and why over the last seven days") span
`runs`, `stages` and `gate_outcomes`; re-deriving them per surface is exactly the drift §3.3's
"one vocabulary everywhere" rule exists to prevent. Second, the read path has to be *pure*:
`open_db` is a write path (it mkdirs, creates the schema and replaces a corrupt file whole),
so a query that reused it would drag command-owned rebuild semantics into a read. OB2.2 exists
to put the reads behind a clean, caller-owned-connection seam before the commands that need
them are written.

## 2. The core idea

The central decision is that purity is taken literally: each of the four functions takes a
caller-owned `sqlite3.Connection` and only SELECTs, so it never opens, creates, migrates or
repairs anything. That choice keeps the ownership boundary §9 and Z105(a) already drew — the
missing/corrupt-DB rebuild and the lazy sync stay with the OB3.1/OB3.2 commands that own them —
and it lets the whole read API be tested against a hand-seeded index without touching the
filesystem.

Everything else follows from pinning the returned shapes rather than leaving them to
consumers. Each view is one frozen dataclass of primitives and tuples of frozen dataclasses
with a deterministic `to_dict()` form, mirroring the `Outcome`/`SyncResult` precedent, so the
future `--json` surfaces get a byte-stable form. The build results record the remaining seams
as decisions fixed up front rather than discovered while writing: the inclusive
`today - 6 <= date(created_at) <= today` seven-day window with an injectable keyword-only
`today`, `since`/`until` as inclusive UTC day bounds, `stats` returning all three groupings in
one unrounded structure, the reason-carrying failure predicate that excludes both `running`
and `succeeded`, and total ordering everywhere. Two alternatives are recorded as rejected: a
query layer that reused `open_db` would violate §9's command-owned rebuild, and letting
`stats` split its output by `--metric`/`--by` would misread §7.1, whose only filters are
`since`/`until`/`repo` and whose §7 wording leaves metric and grouping selection to the
presentation layer.

## 3. What was built, piece by piece

**The four query views in `aidw/observability.py`.** `summary` answers today's outcome counts,
active runs, today's cost and the recent failures; `stats` returns the by-model, by-day and
by-workflow groupings over cost, tokens and duration; `failures` returns reason-carrying
outcomes grouped by reason with each run naming its failing stage or gate; `active` returns
every `is_active` row across repos. They share the module with OB2.1's write path but never
call it. Day bucketing and the window both use SQLite `date(created_at)` rather than raw
string comparison or the local clock, stage-scoped groups join the parent run because `stages`
has no `created_at`, and `stats` sums the stored `duration_seconds` column instead of
re-deriving a start-to-end span, honouring Z92(a). A sum over only-NULL counters coalesces to
`0`, following Z93's empty-sum precedent, so no renderer has to special-case a NULL.

**The frozen containers and the rules they read.** `SummaryView`, `StatsView`/`StatGroup`,
`FailuresView`/`FailureGroup`/`FailureRun`/`FailureDetail`, `ActiveView`/`ActiveRun` and
`OutcomeCount` are the returned shapes; each carries a fixed-key `to_dict()`. The fields are
tuples rather than lists because a list field on a frozen dataclass is still mutable in place,
which the "cannot be edited in place" requirement forbids; `to_dict()` emits JSON-ready lists.
Beneath them sit the named rules the views use: `RECENT_FAILURE_DAYS` for the seven-day window,
`FAILURE_OUTCOMES` for the four reason-carrying outcomes, and `DETAIL_GATE`/`DETAIL_STAGE` for
naming exactly one failing gate or stage per run. Fixing the detail rule in one place — a red
gate beats a failing stage, then the smallest gate key or stage name — is what makes the
per-run choice deterministic, so ordering holds end to end rather than only at the list level.

**The arithmetic boundary in `stats`.** The grouping helper returns the bare SQL sums, neither
coalescing beyond the empty-sum rule nor re-rounding them in Python. The build results record
this as the substance of requirement 4 and of Z105(iii): five stage rows of `0.0000003` sum to
`0.0000015`, and a six-decimal presentation rounding would have reported `0.000002` instead.
Rounding belongs to the renderer, and float noise inside a group is not Z105(g)'s concern
because that decision fixes *ordering*, not arithmetic.

**The test coverage in `tests/test_observability.py`.** The new cases sit beside the existing
sync tests and are organised around the contract: hand-calculated aggregation on a seeded
two-repo index, the seven-day window asserted at both edges through the injected `today`,
inclusive `since`/`until` bounds, the `running`/`succeeded` exclusions with the single-detail
selection and its None case, deterministic ordering including the `created_at` tie broken by
`(repo_slug, run_id)`, frozen-container immutability, the SQL-sum precision pin, a seeded
property case, and purity proved with an sqlite3 authorizer plus tree, schema, row and
`state.json` byte snapshots. The precision pin is the case the previous recording caught red;
the build results now record it green because the rounding was removed, not because the
assertion was weakened.

**The two status-line repairs.** `docs/specs/07-quality.md` §16's observability state cell and
`docs/specs/run-observability.md`'s status header were stale about what had shipped, so each
gained one line — the wording the preflight proposed — bringing it in line with the code. No
stage id, config key, prompt, agent, checker, schema node, dependency or `uv.lock` line moved,
and the doc-guard tests were expected to remain green; the build results record that they are.

**The Z105 traceability appendix.** `docs/specs/08-decisions.md`'s Z105 row gained its
*Implemented* appendix, the implementation-time readings, an evidence list, the resolved
view-shape mismatch and the note closing requirement 4's rounding defect. It is where the
reasoning behind the precision boundary above lives, so a later reader can see why the sums
are not rounded for presentation.

## 4. What it deliberately did not do

The non-goals are those the task prompt set, and the build results repeat them so an omission
is not read as an oversight. No CLI or `aidw/report.py` change was made: `aidw runs
summary|stats|failures|sync`, `--json` on `list`/`show`, lazy sync-on-query and the missing-DB
rebuild wiring belong to OB3.1/OB3.2, and starting them here would have mixed the read API with
the command layer that owns that wiring. The TUI (OB4.1) and HTTP view (OB5.1) were left alone
and no dependency was added, since both are separate tasks that should consume this seam rather
than reshape it.

No materialized rollup tables were introduced, because §5 rules them out; `sync`, the schema,
the classifier, `SCHEMA_VERSION` and every `state.json` write path are untouched, so the index
remains a rebuildable cache whose only writer is still OB2.1's sync. No §17 edits beyond the
Z105 *Implemented* appendix and no §15 coverage-list rewrite were made, because the record and
traceability stages own those artefacts. The roadmap entry itself was not edited — its checkbox
is owned by `I7`. No pull request was opened and nothing was committed or pushed by the
recording stage; delivery is the `/pr` stage's.

## 5. Verification

Every configured gate that could run is recorded green. `uv sync --frozen` reported 19 packages
checked against a frozen lockfile with no changes. `uv run --frozen pytest` passed the full
suite, `3629 passed in 71.75s`. `uv run --frozen aidw doctor` reported 26 checks with 0
failures and 2 warnings — a dirty working tree and a missing `.mcp.json`. `uv run --frozen
aidw prompts check` reported 0 errors and 0 warnings for both the toolkit defaults and the
resolved repo prompts. `uv run --frozen aidw agents validate --strict` reported 12 agent
configs with 0 errors and 0 warnings. `git diff --check` produced no output.

The two narrower selections were answered `reused` from earlier stages of the same run on the
same tree rather than re-run: `tests/test_observability.py` at 55 passed and the five doc-guard
files (`test_design_doc`, `test_workflow_stages_doc`, `test_target_repo_config_doc`,
`test_specs_layout`, `test_specs`) at 153 passed, both cited against tree `5f6479c0d7eb` from
the `update-traceability` stage. All five task-specific gates are recorded as passing: purity
over a caller-owned connection, one frozen view per query, the requirement-4 precision pin,
the window/bound/grouping/filter/ordering/NULL-sum assertions, and the two status repairs with
green doc guards.

This is a re-recording against a repaired tree, and the build results say so explicitly. The
earlier recording captured a red suite against tree `3e1f616628a2` (`1 failed, 3628 passed`),
where `stats()` rounded the model-grouped `cost_usd` to six decimals and returned `2e-06`
instead of `1.5e-06`. The implementation has since removed that rounding and the Z105 row
records requirement 4's defect as closed, so the gate was re-bought for tree
`5f6479c0d7eb`; no result in the document is carried over from the earlier run. The failures
this summary could previously report — the frozen-container mismatch and the precision defect —
are recorded as resolved in that document, not smoothed over here.

Two rows stay **unverified** with the reasons the build results give. The Build row is
unverified because this repository's named gates and CI define no build step, so the
template's example `uv build` was not substituted. The Lint row is unverified because no
linter, formatter or type-checker is configured, per `AGENTS.md` and
`docs/specs/07-quality.md` §15. No pull request exists yet, so the header carries the
not-yet-opened note the `/pr` stage replaces. Recorded gate outcomes were keyed to tree
`5f6479c0d7eb`, with scope `--ignore docs/architecture --ignore docs/implementation-results
--ignore docs/tasks` on every gate.
