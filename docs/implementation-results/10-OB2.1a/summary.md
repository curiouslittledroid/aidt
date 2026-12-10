# Summary — 10-OB2.1a: Fix the `gate_outcomes` identity so a multi-command gate group can be indexed

Branch `10-OB2.1a`. This narrative summarises what the branch's build results record; that
document — `build-results.md` beside it under `paths.implementation_results_dir` — remains the
evidence of record for every verification outcome cited here.

## 1. The problem it was solving

10-OB2.1 shipped the derived SQLite index and its `sync` write path, but it made
`gate_outcomes`'s primary key the `(repo_slug, run_id, key, tree, at)` tuple. That identity
assumes a run records at most one outcome per gate key per tree per second. A real gate group
can break that assumption: the `pr` stage's `lint` gate runs `aidw doctor`,
`aidw agents validate --strict` and `aidw prompts check` in sequence, and two of them land in
the same second, so three outcomes share `key`, `tree` and `at` and the second insert
violates the primary key. The observed effect was not a local hiccup: `sync` aborts with an
`IntegrityError`, so the whole derived cache stops updating and the run's evidence is never
indexed at all.

The build results record the second half of the problem too. The motivating abort leaves a
particular wreck behind — the schema DDL committed, the `meta` rows rolled back by the
failed transaction — and `_stored_schema_version` answers `None` for that file and for a
genuinely fresh database alike. Any fix that keys rebuild decisions off the stored version
alone would therefore have left the first sync after the abort raising
`OperationalError: no such column: ordinal` forever, directly contradicting §4's promise that
an old cache rebuilds itself with no migration.

The task prompt ties the priority to the roadmap: 10-OB2.2's integration guide L4 hit this
abort, and every later `runs summary|stats|failures` reader (OB3.1/OB3.2) assumes one indexed
row per recorded gate outcome. Without this fix the read side being built next would rest on
an index that silently drops or refuses multi-command evidence.

## 2. The core idea

The central decision is to give the outcome an identity it already has implicitly: its
**position in the run's append-ordered `gate_outcomes` list**. A new `ordinal INTEGER` column
sits immediately after `run_id` and joins the primary key, making it
`(repo_slug, run_id, ordinal)`, so `key`/`tree`/`at` become ordinary columns that may repeat
freely. `_write_run` derives the value with `enumerate(record.gate_outcomes)`: it is the
0-based list index, recomputed on every rescan and never persisted, autoincremented or read
back from the database. That is what makes it safe — `_write_run` deletes and rewrites all of
a run's rows each sync, so the ordinal can never drift from the source list, and no offset
constant exists to fall out of step with it.

Everything else follows from that one choice, and the build results record each as
implementation-time reasoning rather than discovery. The identity columns being adjacent
mirrors the `stages` table layout and makes the generated DDL read like its own primary key.
Because `at` leaves the key, `_gate_details`' ascending smallest-wins tie-break from Z105
gains `g.ordinal ASC` as its final ordering term, restoring a total order that the SQL itself
guarantees; the first-recorded row wins deterministically. And because the column set changed,
`INDEX_SCHEMA_VERSION` becomes `"2"`, which is what makes every versioned old cache rebuild
whole through the existing mismatch path.

Two competing answers were rejected on the record rather than relitigated: `INSERT OR REPLACE`
would silently drop one command's evidence, and adding `command` to the identity would collide
again on a same-second same-command retry. The prompt names both as rejected by the entry's
Notes, and the ordinal is the fix.

## 3. What was built, piece by piece

**The schema identity in `aidw/observability.py`.** `_GATE_OUTCOMES` gains
`ordinal INTEGER` directly after `run_id`, and `_PRIMARY_KEYS["gate_outcomes"]` becomes
`("repo_slug", "run_id", "ordinal")`. Those two declarations are the single source the rest of
the schema follows from — the generated DDL, `SCHEMA_STATEMENTS` and the `_insert_sql`
statement are all derived, so the column order and the key cannot disagree with each other.
The build results note the drift pin was re-baselined regardless of column position, which is
why position was not treated as a free choice.

**The write path's ordinal.** `_write_run` now inserts `enumerate(record.gate_outcomes)`, so
each row carries its position in the run's current list. This is the piece that turns the new
column from a constraint into a working identity: because every sync rewrites the run's rows,
the ordinal is always recomputed from the state record in front of it.

**The two old-cache triggers in `_connect`.** `INDEX_SCHEMA_VERSION` is now `"2"`, so a
versioned old cache is replaced whole by the existing mismatch path with no migration or
`ALTER TABLE` anywhere. The subtle half is the second trigger: a new `_index_tables_exist`
helper distinguishes "no tables yet" from "tables exist but `meta` carries no
`schema_version` row". `_connect` now rejects the latter as unusable so `open_db` replaces it
whole — exactly what a corrupt file gets — while a genuinely fresh database still passes
untouched. This is the branch that keeps the motivating abort's leftovers from wedging the
cache while honouring §4's rule that a fresh open must not take the replacement path.

**The failures ordering and its repaired rationale.** `_gate_details`' `ORDER BY` ends with
`g.ordinal ASC`, extending Z105's ascending smallest-wins rule to the total order the new
identity makes available. Its docstring previously justified its tie-break by "`at` is in the
primary key"; that sentence is no longer true, so the rationale was rewritten alongside the
clause. A reader of that function now sees why the first-recorded row wins instead of
inheriting a claim about the old key.

**The narrowed catch set on the per-run savepoint.** The guard beside `_write_run`'s call in
`sync` now catches `(ValueError, sqlite3.IntegrityError)` and nothing wider. `IntegrityError`
belongs because it is a constraint/data class that upstream validation cannot fully prevent —
duplicate `stages` names pass `load`, since Z95 validates entries rather than their
uniqueness — so one such run becomes a single `unreadable` entry in `SyncResult` with its
previously indexed rows intact under the Z95 savepoint precedent, and the rest of the tree
still syncs. `sqlite3.ProgrammingError` deliberately still escapes, keeping Z94/Z97's rule
that a wrong statement is a code defect and never damaged evidence.

**The test coverage in `tests/test_observability.py`.** The `_gate` helper gained `key`/`tree`/
`stage`/`at` keyword arguments so a test can construct outcomes that differ only in
`command`/`summary` — the `lint`-at-stage-`pr` shape. The DDL pin
`test_columns_and_primary_keys_are_the_spec_ddl` was re-baselined on the exact §5 column order
and the full `_PRIMARY_KEYS` tuple, keeping its strictness rather than loosening it, and it
asserts the version is no longer `"1"` instead of hard-coding the literal `"2"` so the next
bump does not break it. Eight new tests were added around the contract: a three-command gate
group and a two-row group proving ordinals `0,1,2` in list order; the failures-detail
tie-break run in both list orders so the smallest ordinal must win; both old-cache rebuild
states, with a `scratch` sentinel proving whole-file replacement, plus a fresh-DB case
guarded by a `_discard_db` spy; a forced `IntegrityError` run whose earlier rows survive; and
a `ProgrammingError` case proving the guard's scope rather than only its happy path.
`test_sync_property` now pins each row's `ordinal` to its list position and
`test_views_property`'s red-gate sort key gains `ordinal`, so the property oracle's detail
choice mirrors `_gate_details`' total order.

**The Z106 traceability appendix.** `docs/specs/08-decisions.md` §17 Z106 gained its
"Implemented" paragraph recording what was built, two implementation-time readings (that
"tables exist" means *any* table, and that the pin asserts a version bump rather than a
literal), and the recorded gate outcomes. The build results state this was appended by the
traceability stage, not by the recording stage, which is where the reasoning behind the
`_index_tables_exist` distinction lives for a later reader.

## 4. What it deliberately did not do

The non-goals below are the task prompt's own, repeated in the build results so an omission is
not read as an oversight.

No CLI surface changed. OB3.1's `aidw runs summary`/`stats` and OB3.2's `runs
failures`/`sync` with `--json` on `list`/`show` are separate tasks, and starting either here
would have mixed an index identity fix with the command layer that consumes it.

No migration and no in-place `ALTER TABLE` path was added for old caches, not even "for
convenience": §4 fixes whole-file replacement as the only answer, and both old-cache states are
instead replaced whole.

`aidw/state.py` was left entirely alone — `load`'s validation, `record_gate_outcome` and
`merge_gate_outcomes` are untouched. The ordinal cannot collide because the list is
append-only, and adding uniqueness validation there would be a different contract.

Neither `INSERT OR REPLACE` nor a `command` column in the identity was introduced; the entry's
Notes reject both, as described in section 2.

No spec edits were made. `docs/specs/run-observability.md` §4/§5/§7.1/§9/§12 were already
amended at preflight, and the §17 Z106 note, the roadmap checkbox and the build results
document belong to the traceability and record stages.

No pull request was opened and nothing was committed by the recording stage — the build
results' header still carries "not yet opened", which the `/pr` stage replaces. The build
results also record that the implementation itself lives in an uncommitted working tree
relative to `main`, so the change set they describe is that tree, not a commit.

## 5. Verification

The full recorded set is green. `uv sync --frozen` checked 19 packages in under a millisecond
with `uv.lock` untouched. `uv build --out-dir <tmp>` produced `aidt-3.0.2.tar.gz` and the
matching wheel. `uv run --frozen pytest` reported **3637 passed in 68.06s**; the build results
are explicit that this suite row is a **cited reuse**, not a fresh run — `aidw gate run suite`
printed `reused: gate 'suite' passed for tree 7deb86010db0 ... by stage 'update-traceability'`,
and the recording stage recorded that reuse as an observation of identical content within the
same declared scope, with the tree id matching every other gate row. `uv run --frozen aidw
doctor` reported 26 checks with 0 failed and 2 warnings (a dirty working tree and a missing
`.mcp.json`). `uv run --frozen aidw agents validate --strict` reported 12 agent configs with 0
errors and 0 warnings. `uv run --frozen aidw prompts check` reported 0 errors and 0 warnings
for both the toolkit defaults and the resolved repo prompts. `git diff --check` exited `0` with
no output. Recorded gate outcomes were keyed to tree `7deb86010db0`, with scope `--ignore
docs/implementation-results --ignore docs/architecture --ignore docs/tasks`.

The task's own Done-when was answered by the `smoke` gate, `uv run --frozen pytest
tests/test_observability.py`, which ran fresh in the recording stage and reported **63 passed
in 1.58s**. Each task-specific gate row is recorded as passing against that same run: the
multi-command gate group indexing every row with ordinals in list order
(`test_a_multi_command_gate_group_indexes_every_outcome_with_its_ordinal` and
`test_a_two_row_gate_group_indexes_both_with_ordinals_zero_and_one`); the failures detail
resolving a `(key, tree, at)` tie to the smallest ordinal
(`test_the_failures_detail_breaks_a_gate_tie_on_the_smallest_ordinal`); both old-cache states
rebuilding whole with no migration and a fresh DB left unreplaced
(`test_a_versioned_old_cache_rebuilds_whole_with_the_ordinal_identity`,
`test_a_cache_with_tables_but_no_schema_version_row_is_replaced_whole`,
`test_a_fresh_db_is_not_treated_as_an_interrupted_build`); an `IntegrityError` run counted as
one `unreadable` with `synced=2` and its rows intact while `ProgrammingError` escapes
(`test_a_constraint_violation_is_one_unreadable_run_with_its_rows_intact`,
`test_a_programming_error_still_escapes_the_per_run_guard`); the DDL pin; and the
purity/fail-closed invariants, with `test_sync_modifies_no_state_json_byte`,
`test_sync_property`, `test_views_property` and `tests/test_design_doc.py` all inside the
passing runs above.

Two things must not be read as passes. The **Lint** row is recorded not as unverified but as
**not applicable**: this repository configures no linter, formatter or type-checker, per
`AGENTS.md` and `docs/specs/07-quality.md` §15, where pytest is the only verification. The
`pr` stage's `lint` gate group is a runtime subject of this change, not a gate this repository
runs here. There are no recorded failures on this branch and therefore no failure to carry
forward, and no row is marked `unverified` with a reason in this document.

Two recording deviations are worth a reader's attention because they qualify the evidence. Gate
keys `agents` and `prompts` were chosen by the recording stage for `agents validate --strict`
and `prompts check`, and the task-specific file run under `smoke`, because `pr.md` names no key
for them and no key may collide with the `lint`/`build`/`suite` keys it does name. And every
`uv` invocation printed a `VIRTUAL_ENV=.../main/.venv ... will be ignored` warning; the
commands used this repository's `.venv`, and the build results state no gate outcome is
affected.
