# Implementation Summary — 10-OB2.1: Build the SQLite index and `sync`

## 1. The problem it was solving

Run history already existed, but only as a tree of `state.json` files. Anything that wanted to
answer "how are runs doing across repos?" had to re-parse that whole tree every time, and there
was no shared derived view of outcome, activity, cost, tokens or duration that the planned
summary, stats and failure surfaces could query. The task existed to add the storage layer for
that view: a delete-safe, derived SQLite index populated by a `sync` step, so later views can
read precomputed rows instead of walking JSON.

The problem was not just "add a database". `state.json` is the source of truth for `load`,
`find_run`, `resume` and gates, so the index had to be a cache that can always be deleted and
rebuilt, never a second write path the workflows commit to. Getting there required deciding what
"the state root" means for a whole-root walk, how each derived total is computed, how activity is
detected without mutating lock state, and how corruption and deletion are handled. The recorded
work also had to settle what makes a run record "unreadable", because `sync` mirrors
`list_runs`: one damaged directory must be skipped, not allowed to abort the whole walk. Those
decisions are the substance of what was delivered.

## 2. The core idea

The central decision is that the index is a **cache over `state.json`**, populated only by
`sync`, with everything derived at sync time and nothing read back as if it were a fact. That
single stance makes the rest follow: deleting the DB is safe, a corrupt DB can be replaced whole
rather than repaired, `sync` can be the only writer, and the stored totals are computed from the
run record rather than inferred later.

Within that stance, the task pinned several readings where the surrounding code invites the
opposite choice. The walk argument is the whole-root base
(`WorkspacePaths.state_root.parent`), not the codebase's per-repo `state_root`, so one sync
covers every `<repo-slug>` instead of silently covering one. `duration_seconds` is the sum of
stage durations, not the `started_at`→`ended_at` span, because the span counts gate decisions,
approvals and idle time the run never spent working. Active runs are detected with the read-only
`is_held` probe, never `acquire`, which raises for a live run and takes the lock for a dead one.

The follow-up recorded as Z94 applies the same "the JSON is the source of truth" logic to the
read side. Rather than widening the skip set to `AttributeError`/`TypeError`, `load` and
`load_chain` were narrowed to refuse malformed shapes as `ValueError` — the one class the walkers
already skip. The index therefore skips one damaged record without accepting a record it cannot
actually understand.

## 3. What was built, piece by piece

The new module is `aidw/observability.py`, built on the standard-library `sqlite3` module. It
opens `<state root>/observability.db` in WAL mode, so readers proceed while a writer is active,
and implements the five-table schema from §5: `meta`, `repos`, `runs`, `stages` and
`gate_outcomes`. The schema is the contract the later aggregation queries will read, which is why
the module stores all eight `runs` totals columns rather than leaving five of them NULL.

The `sync` step is the core of the module. It walks every `<repo-slug>/runs/*/state.json` under
the whole-root state directory, writes one `repos` row per slug with `repos.root` set to that
repo's state directory (a stable value, not a run's recorded worktree), and upserts the run,
stage and gate-outcome rows. The `meta` table holds the index's own schema version, the walked
state root, and `last_sync_at`, stamped as an ISO-8601 UTC value at sync start so a file modified
during the sync has a later mtime and is re-processed next time. The three totals that come from
`RunState.totals()` are carried through unchanged; the other five derive from stage usage and
timestamps, and `gate_outcomes.command` is JSON-encoded so a `list[str]` argument containing a
space survives instead of being flattened into an ambiguous string.

Incrementality is handled in the same pass. A run directory whose `state.json` mtime is at or
before the stored `last_sync_at` is skipped unless `--full` forces a rescan; the skip also
requires an existing `runs` row, so a restored or copied file with an old mtime is still indexed.
Directories that no longer exist lose their rows, and removing a whole `<repo-slug>` directory
takes its `repos` row with its run rows, so no orphan repo row survives into a per-repo grouping.
An incompatible index schema version is replaced whole on the same reasoning as corruption: the
index is rebuildable, so it should never fail at query time.

Concurrency and failure behavior are deliberate. `sync` takes a short exclusive
`fcntl.flock(LOCK_EX|LOCK_NB)` on a dedicated `<state root>/observability.db.lock`, not a
worktree lock key, because sync is whole-root and should not leak a global lock into the
per-worktree namespace. A corrupt database — detected as a `sqlite3.DatabaseError` at open or a
failing `PRAGMA quick_check` — is unlinked as a whole file and recreated, never repaired with an
in-place `DROP TABLE` that could leave a half-schema behind.

The other code change is in `aidw/state.py`, where `load` and `load_chain` and both `from_dict`s
now refuse a non-object document, a missing run identity, and wrong-shaped list or mapping fields
as `ValueError`, sharing one `_object_list`/`_object_field` pair. The shared helpers matter
because the two record types must not drift into two strictness regimes. The refusals exist so a
corrupt `state.json` reaches the skip path in `list_runs` and `sync` instead of raising an
exception none of their callers catch; absent fields still default, preserving the additive-field
contract at `SCHEMA_VERSION` 1.

On the test side, `tests/test_observability.py` pins the behavior the spec cares about: the five
tables' row shapes, the eight totals columns including the hand-calculated sum example, the
JSON-encoded command, the mtime skip and `--full`, run- and repo-level delete-on-rescan,
corrupt-DB rebuild, the read-only activity probe, the dedicated sync lock, the guarantee that no
`state.json` byte is modified, and a seeded property run. `tests/test_state.py` adds the
non-object, missing-identity and wrong-shape refusals plus a `list_runs` case that skips one
damaged run, and `tests/test_chain_state.py` adds the chain record's non-object refusal. The
traceability docs were updated to match: `docs/specs/run-observability.md` §9 defines
"unreadable" as whatever `load` refuses, all as `ValueError`, and states the skip set is not
widened; `docs/specs/05-run-state.md` §9.2 records the read side's one `ValueError` refusal for
every malformed class with absent fields still defaulting; and `docs/specs/08-decisions.md` §17
gains Z93 (the index implementation and its readings) and Z94 (the shape refusals that close the
§9 edge).

The pieces fit as a foundation rather than a finished surface. This module supplies the DB that
OB2.2's pure query functions will read. The `aidw runs sync` CLI and lazy sync-on-query belong to
OB3.2, and the CLI, TUI and HTTP views to OB3.1, OB4.1 and OB5.1; none of that wiring is here.

## 4. What it deliberately did not do

The read and aggregation API (summary, stats, failures, active) was left to OB2.2. Adding it here
would have mixed the writer and the reader into one task and pre-empted a separate design step.

The `aidw runs sync` CLI command and lazy sync-on-query were left to OB3.2, and the CLI views, TUI
and HTTP view to OB3.1, OB4.1 and OB5.1. No `aidw/cli.py` wiring was added, so there is no
user-facing command yet: `sync` exists as module behavior, not as a shipped entry point.

No workflow reads or writes the DB, and no `state.json` write path was added. `sync` is the only
writer, which is what keeps the "cache, not a second write path" decision true. The `aidw/state.py`
change narrows what the read side accepts; it does not add a writer or change the on-disk format.
No materialized or rollup tables were added, on the spec's argument that at this scale `GROUP BY`
queries stay fast and cannot go stale. The state schema did not change: `SCHEMA_VERSION` stays 1.

Finally, no pull request was opened; the /pr stage owns commit, push and pull-request creation.

## 5. Verification

The build results record the gate outcomes against tree `e45b363d9dc5`. The install check
`uv sync --frozen` passed with exit 0 and left `uv.lock` untouched; each `uv` invocation printed a
`VIRTUAL_ENV` mismatch warning, and the build results note that the commands used this repo's
`.venv` and that no gate outcome is affected. The build passed: `uv build --out-dir <tmp>`
produced the `aidt-2.1.3` sdist and wheel. `uv run --frozen aidw doctor` passed with 26 checks, 0
failed and 2 warnings (a dirty working tree and a missing `.mcp.json`). `uv run --frozen aidw
agents validate --strict` passed with 12 agent configs and no errors or warnings, and `uv run
--frozen aidw prompts check` passed for both toolkit defaults and resolved repo prompts. `git diff
--check` exited 0 with no output. Lint is recorded as not applicable because the repository
configures no linter, formatter or type-checker.

The full suite is recorded as passing: `3509 passed in 65.78s (0:01:05)`. The build results are
explicit that this row is a cited reuse rather than a fresh execution in the recording stage —
`aidw gate run suite` reported `reused: gate 'suite' passed for tree e45b363d9dc5 at
2026-12-08T10:36:22Z by stage 'update-traceability'`, with the same declared scope exclusions,
and the tree id matches every other gate row. The build, doctor, agents, prompts and smoke gates
ran fresh against that same tree.

The task-specific `smoke` gate over `tests/test_observability.py` passed with `26 passed in
11.54s`. That covers the task's Done-when conditions: `sync` populates all five tables with the
eight-column totals derivation; mtime skip, `--full`, run- and repo-level delete-on-rescan, and
corrupt-DB whole-file rebuild each have a dedicated passing test; `test_sync_modifies_no_state_json_byte`
proves no `state.json` byte is modified; and the §9 edge —
`test_structurally_unreadable_state_does_not_block_other_runs` — is among the 26 passing tests.
The Z94 read-side refusals are recorded as passing through `tests/test_state.py` and
`tests/test_chain_state.py`, which are part of the 3509-test full suite that passed; the build
results note they were not run as a separate subset in the recording stage.

No verification row is recorded as failed, unverified or ambiguous: every gate carries an
explicit pass or not-applicable status, and the one cited-reuse row is identified as such with
its originating stage and timestamp.
