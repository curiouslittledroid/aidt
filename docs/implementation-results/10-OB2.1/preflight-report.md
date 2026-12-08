# Preflight report — 10-OB2.1

Verdict: READY

- Phase: 10
- Task: OB2.1
- Branch: 10-OB2.1-preflight
- Base commit: fd59a10
- Focus: —

## Findings

- **Owner decision required (decision 1).** `docs/specs/run-observability.md` §4.1 says `sync`
  "computes totals (the same `RunState.totals()` rule)" while §5's `runs` DDL carries eight
  totals columns. `RunState.totals()` (`aidw/state.py:247`) returns only `input_tokens`,
  `output_tokens`, `cost_usd`, so `total_tokens`, `cache_read`, `duration_seconds`,
  `started_at`, `ended_at` have no defined derivation. Two spec statements disagree about the
  same mechanism, and the implementer cannot resolve it without inventing a rule OB2.2's
  aggregations then consume. This is the one owner decision the entry needs answered.
- **Citation coverage is incomplete (not a blocker).** The entry cites `05-run-state.md` §9.1
  (the walk-source layout) and `08-decisions.md` §17 Z84 (DB path / WAL / walk / upsert /
  corrupt-drop). The table DDL, the mtime-skip/`--full` boundary, delete-on-rescan, and the
  `repos`/`meta` tables live in `docs/specs/run-observability.md` §4/§5/§9, which the entry does
  **not** cite. The phase intro names that document as the design of record and tells the reader
  to read it first, but it is not one of the two cited labels, so the author must still direct
  the implementer there.
- **`Done when` names three tables; the schema has five.** §5 also requires `repos` and `meta`
  (the latter stores the `last_sync_at` the mtime skip reads). The entry omits both; settled by
  §5, but the prompt should state it so the implementer does not stop at `runs`/`stages`/
  `gate_outcomes`.
- **Terminology clash on "state root".** The observability spec's "state root" is the
  whole-root base (`<state root>/observability.db`, `<state root>/*/runs/…`), while the
  codebase's `WorkspacePaths.state_root` is the per-repo `<base>/<repo_slug>`
  (`aidw/paths.py:626`). Decision 2 pins the function argument so the walk is not silently
  scoped to one repo.
- No gate-impact line is named and none is needed: the scope adds a stdlib-`sqlite3` module and
  a test file only — no stage id, `when=` token, config key, schema node, prompt, script, agent
  id, checker, CI gate or `uv.lock` change; `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS`
  (`aidw/inventory.py:42`, `:72`) cover prompts/scripts only.

## Premises verified

- OB2.1 is unticked (`[ ]`) — a future task, correctly not yet built; `ls aidw/observability.py`
  and `ls tests/test_observability.py` both report "No such file or directory".
- Prerequisites OB0.1, OB1.1, OB1.2 are ticked (`[x]`) in
  `docs/tasks/10 - Run observability.md`.
- `aidw/outcome.py` exists and exports `Outcome` (`aidw/outcome.py:60`) and
  `classify_run(state, *, lock_held)` (`aidw/outcome.py:286`) — the derived
  `outcome`/`reason` source.
- `RunState.totals()` exists (`aidw/state.py:247`) and returns exactly
  `{input_tokens, output_tokens, cost_usd}`.
- `aidw.lock.is_held(state_root, worktree)` exists (`aidw/lock.py:155`) as the read-only probe,
  and `aidw/cli.py:1705-1706` already calls it once per `running` record for `runs list`/`show`
  — the pattern decision 3 reuses.
- `WorkspacePaths.state_root` is per-repo (`aidw/paths.py:626`, `:640`, `:668`); the whole-root
  base is `state_root.parent`.
- `list_runs` skips unreadable / `schema_version`-mismatched records (`aidw/state.py:719-731`)
  — the "one unreadable run does not block the rest" contract sync must mirror.
- `StageRecord.model` is populated with `agent.qualified_model` (`aidw/runner.py:898`), so §5's
  `stages.model` column is real data.
- `GateOutcome.command` is `list[str]` (`aidw/state.py`), while §5 declares `command TEXT` —
  decision 9's seam.
- No new dependency or inventory entry: sqlite3 is stdlib; `pyproject.toml:57` testpaths already
  includes `tests`; `aidw/doctor.py:_check_dependencies` checks only `yaml`/`typer`.

## Not checked

- AIDT's deterministic checks (target config + compatibility, declared stage list, agent
  configs, declared stage settings, roadmap entry existence, cited-section existence and
  non-emptiness, base-branch freshness) were run by AIDT before this stage; I cite rather than
  re-run them.
- `aidw runs sync --help` / any CLI wiring — the `aidw runs sync` command is OB3.2's deliverable
  and does not exist yet.
- The full test suite — not needed for this report, and running it is a non-goal.
- No real model or workflow was invoked (per the preflight rule).

## Decisions

### 1. The `runs` totals columns and their derivation

- Options: A — store only the three `RunState.totals()` values (`cost_usd`, `input_tokens`,
  `output_tokens`) and leave `total_tokens`/`cache_read`/`duration_seconds`/`started_at`/
  `ended_at` NULL | B — populate all eight §5 `runs` totals columns: the three `totals()`
  values, `total_tokens` and `cache_read` summed from stage `usage`, `started_at`/`ended_at`
  from the min/max stage timestamps, and `duration_seconds` from the stage-duration sum
- Recommended default: B, because the §5 DDL is the contract OB2.2's cost/tokens/duration
  queries read and NULL columns would make those aggregations wrong
- Pin: `aidw/observability.py:sync`
- Costs: A — five schema columns stay permanently NULL and OB2.2's token/duration aggregation
  breaks; B — fixes a derivation neither §4.1 ("the same `RunState.totals()` rule") nor §5
  spells out, and the `duration_seconds` sum-vs-span sub-rule must be pinned in the owner's
  answer

### 2. Which path `sync`'s state-root argument denotes

- Options: A — the whole-root base (`WorkspacePaths.state_root.parent`), the level holding
  `observability.db` and the `<repo-slug>/` children | B — the per-repo
  `WorkspacePaths.state_root` (`<base>/<repo_slug>`), the codebase's current `state_root`
  meaning
- Recommended default: A, because the spec's "state root" is consistently the base and the
  per-repo reading would silently walk one repo only
- Pin: `aidw/observability.py:sync`
- Costs: A — must document the parameter against the codebase's opposite `state_root` meaning;
  B — walking `state_root/runs/*` sees a single repo, silently failing "every `<repo-slug>`"

### 3. How sync computes `is_active`

- Options: A — per `running` record, call the existing read-only
  `aidw.lock.is_held(<base>/<slug>, Path(record.repo_root))`, exactly as `aidw/cli.py:_run_outcome`
  does | B — pre-walk each repo's `locks/` dir and join held files to records via `lock_filename`
- Recommended default: A, because it reuses the OB1.2 probe so the index and `runs list` cannot
  disagree (§3.3/§8), and the number of `running` records is tiny
- Pin: `aidw/observability.py:sync`
- Costs: A — one non-blocking flock attempt per running record (bounded, cheap); B — duplicates
  `lock_filename` logic in the index layer and risks a second, divergent reading of the same fact

### 4. The sync lock file

- Options: A — a dedicated `<state root>/observability.db.lock` colocated with the DB, held via
  the `fcntl.flock(LOCK_EX|LOCK_NB)` pattern | B — reuse `aidw.lock.lock_path` with a sentinel
  worktree path
- Recommended default: A, because sync is cross-repo/global and a fake worktree key would leak a
  global lock into the per-worktree `locks/` namespace
- Pin: `aidw/observability.py:sync`
- Costs: A — a new lock-file convention the spec never names (a path constant plus one test);
  B — a magic sentinel in the per-worktree lock namespace that could collide with a real
  worktree path

### 5. `repos.root`

- Options: A — the repo's state directory `<base>/<repo_slug>` (the directory the walk visited)
  | B — the run's recorded `repo_root` worktree path
- Recommended default: A, because it is one stable value per repo row, independent of which run
  or worktree was read last
- Pin: `aidw/observability.py:sync`
- Costs: A — drops the per-run worktree root (not otherwise indexed) in favour of the stable
  state dir; B — ambiguous when two runs of one repo record different `repo_root`s

### 6. Corrupt-DB detection and rebuild

- Options: A — treat a `sqlite3.DatabaseError` on connect or a `PRAGMA quick_check` failure as
  corrupt, delete the whole DB file, and recreate the schema | B — `DROP TABLE` each table and
  recreate in place
- Recommended default: A, because "dropped and rebuilt" (§4) reads as whole-file deletion, the
  DB is delete-safe by design, and a partial rebuild cannot leave a half-schema
- Pin: `aidw/observability.py:open_db`
- Costs: A — loses nothing (JSON is the source of truth) but must re-run a full sync; B —
  preserves the file but can leave a half-repaired schema if the drop fails midway

### 7. `last_sync_at` representation and timestamp point

- Options: A — ISO-8601 UTC string via `aidw.state.utcnow_iso()`, recorded at sync **start** |
  B — unix epoch seconds as TEXT, recorded at sync **end**
- Recommended default: A, because it matches the repo's timestamp-string convention and the TEXT
  `meta.value`, and a start-time stamp means a `state.json` modified mid-sync is re-processed
  next time rather than skipped
- Pin: `aidw/observability.py:sync`
- Costs: A — the mtime comparison needs a parse step; B — an end-time stamp can skip a change
  that landed during the sync

### 8. Deletion scope for a removed repo slug

- Options: A — deleting a run directory (or a whole `<repo-slug>` dir) deletes its
  `runs`/`stages`/`gate_outcomes` rows **and** its `repos` row, mirroring the tree at repo level
  | B — delete only run-level rows and keep the orphan `repos` row
- Recommended default: A, because §4's "the index mirrors the tree" and no orphan-repo queries
- Pin: `aidw/observability.py:sync`
- Costs: A — a cascade delete on `repos`; B — stale `repos` rows leak into future group-by-repo
  queries

### 9. `gate_outcomes.command` serialization

- Options: A — JSON-encode the `list[str]` into the TEXT column | B — join with spaces
- Recommended default: A, because it is lossless and round-trippable while a space join corrupts
  commands whose args contain spaces (e.g. `--ignore` paths)
- Pin: `aidw/observability.py:sync`
- Costs: A — a decode step in any reader; B — unrecoverable ambiguity for args with spaces

## Decision

- decision 1 :: B — the §5 schema is the contract OB2.2's aggregations read, so all eight columns must be populated with a pinned derivation
- decision 2 :: A — the spec's "state root" is the base, and the per-repo reading silently breaks the walk
- decision 3 :: A — reuse the OB1.2 `is_held` probe so the index and `runs list` read one fact
- decision 4 :: A — a dedicated DB lock keeps a global lock out of the per-worktree namespace
- decision 5 :: A — a stable per-repo state dir beats a per-run worktree path that can disagree across runs
- decision 6 :: A — whole-file drop is the delete-safe reading and cannot half-rebuild
- decision 7 :: A — the repo's ISO-8601 convention plus a start-time stamp avoids mid-sync skips
- decision 8 :: A — mirror the tree at repo level so no orphan `repos` row survives
- decision 9 :: A — JSON is lossless where a space join corrupts spaced args

## Applied

Applied the nine answers in `## Decision` (all recommended defaults: 1B and 2A–9A) on
2026-12-08, and nothing else.

- **Decision 1 (B).** `docs/specs/run-observability.md` §4.1 now carries the `runs` totals as
  a derivation table — `RunState.totals()`'s three values unchanged, `total_tokens` and
  `cache_read` summed from stage `usage`, `started_at`/`ended_at` as the earliest/latest stage
  timestamps, and `duration_seconds` as the **sum** of stage durations rather than the span —
  replacing the "computes totals (the same `RunState.totals()` rule)" sentence that
  contradicted §5's eight columns. §5's prose says the same, and §12's index bullet asserts
  the derivation.
- **Decision 2 (A).** §4.1's first bullet fixes the state root `sync` walks as the whole-root
  base (`WorkspacePaths.state_root.parent`), not the per-repo `WorkspacePaths.state_root`, so
  the walk is never silently scoped to one repo.
- **Decision 3 (A).** §8 records `is_active` as one read-only
  `aidw.lock.is_held(<state root>/<repo-slug>, Path(record.repo_root))` probe per `running`
  record, replacing the `locks/` pre-walk the previous wording described and naming that
  pre-walk as rejected.
- **Decision 4 (A).** §4's sync-lock bullet names `<state root>/observability.db.lock` and says
  why it is not a worktree lock under `locks/`.
- **Decision 5 (A).** §5's post-DDL prose fixes `repos.root` as the repo's state directory
  `<state root>/<repo-slug>`, never a run's recorded `repo_root`.
- **Decision 6 (A).** §4 and §9 make corrupt-DB handling whole-file deletion plus schema
  recreation — triggered by a `sqlite3.DatabaseError` or a failing `PRAGMA quick_check` — not
  a table-by-table rebuild.
- **Decision 7 (A).** §4.1 and §5 fix `last_sync_at` as an ISO-8601 UTC
  `aidw.state.utcnow_iso()` string stamped at sync **start**, which is the value the mtime skip
  reads.
- **Decision 8 (A).** §4.1 deletes a removed `<repo-slug>` directory's `repos` row together
  with its run rows, so no orphan repo row survives a removed repo.
- **Decision 9 (A).** §5's post-DDL prose fixes `gate_outcomes.command` as the `list[str]`
  JSON-encoded into its TEXT column.
- **Decision log.** `docs/specs/08-decisions.md` §17 gains **Z92** — the next free id after
  Z91, appended, nothing renumbered — recording all nine rules with the readings each
  rejected. `docs/specs/run-observability.md`'s header gains the matching *Amended (10-OB2.1
  preflight)* paragraph, that document's own convention for a preflight amendment.
- **Roadmap.** `docs/tasks/10 - Run observability.md` OB2.1 now cites
  `docs/specs/run-observability.md` §4/§5 (the second finding: the design of record that owns
  the DDL and the sync boundary was not one of the entry's cited labels), names the five
  tables (`repos` and `meta` beside `runs`/`stages`/`gate_outcomes`), and states the pinned
  eight-column derivation, the ISO-8601 start stamp, the repo-level delete scope and the
  whole-file corrupt-DB replacement; its `Tests` and `Notes` name the pins and Z92. The
  `## Coverage` fragments below were re-synced to the new block and verified with the repo's
  own checker (`aidw.workflows.citations._preflight_report_gaps`), not by eye.

## Coverage

- cited run-observability.md ::   - Done when: `aidw/observability.py` opens `<state root>/observability.db` in WAL mode and⏎
- cited 05-run-state.md ::     `sync` walks every `<repo-slug>/runs/*/state.json` under the state root, upserts⏎
- cited run-observability.md ::     `runs`/`stages`/`gate_outcomes` rows plus one `repos` row per walked slug and the `meta`⏎    rows, computes the derived `outcome`/`reason`/
- decision 3 :: `is_active`
- decision 1 ::  and all eight `runs` totals⏎    columns by the derivations pinned in `run-observability.md` §4.1, skips a run directory⏎    whose `state.json` mtime is at or before the ISO-8601 
- decision 7 :: `last_sync_at` stamped at sync start⏎
- entry ::     (unless `--full`)
- decision 8 :: , drops rows whose run directory is gone and a removed `<repo-slug>`⏎    directory's `repos` row with them
- entry :: , and replaces a corrupt DB
- decision 6 ::  by deleting the file and⏎    recreating the schema
- entry :: ; a test proves no `state.json` is modified; and the new tests are⏎    green.
