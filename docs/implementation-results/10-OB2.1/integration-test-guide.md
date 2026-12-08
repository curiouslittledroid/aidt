# Integration Test Guide — 10-OB2.1: Build the SQLite index and `sync`

## 1. What this guide covers

This procedure exercises the change on branch `10-OB2.1` recorded in
`docs/implementation-results/10-OB2.1/build-results.md`, which has two halves:

- **The index.** A new stdlib-`sqlite3` module `aidw/observability.py` whose
  `sync(state_root, *, full=False, lock_timeout=...)` walks
  `<state root>/<repo-slug>/runs/*/state.json` under the **whole-root base**
  (`WorkspacePaths.state_root.parent`) and populates `<state root>/observability.db` in WAL mode
  with the five tables `meta`/`repos`/`runs`/`stages`/`gate_outcomes`, deriving §4.1's eight
  `runs` totals columns at sync time, skipping unchanged runs by `mtime` against a start-stamped
  `meta.last_sync_at`, deleting rows whose directories are gone, replacing a corrupt DB whole,
  and taking a dedicated `<state root>/observability.db.lock` flock.
- **The read-side shape refusals (Z94).** `aidw/state.py` now makes `RunState.from_dict` /
  `load` and `ChainRecord.from_dict` / `load_chain` refuse a non-object document, a missing run
  identity and a wrong-shaped list or mapping field as `ValueError` — the one class `list_runs`,
  `list_chains` and `sync` skip — closing the §9 edge an earlier recording found red.

**No CLI command, TUI screen, HTTP route or workflow stage was added.** `aidw runs sync` and the
read/aggregation API belong to OB3.2/OB2.2 (`10-OB2.1-prompt.md`, *Explicit non-goals*; build
results, *Non-Goals*), so the new surface is reached as a **Python call**, not as a subcommand.
The surfaces walked are: the repo's existing tooling (its verification gates, `aidw config show`,
`aidw runs list`/`show`), the library entry point `aidw.observability.sync`, and the
library read path `aidw.state.load`/`load_chain` with `list_runs`/`list_chains`. The task prompt
and the build results name no browser UI and no external action (no cloud provider, bucket, role
or ARN), so those groups carry no scenario.

**This is a hand-run procedure, now walked end to end once and corrected from that run.** It was
executed on `2026-12-08` against `51b10a989933` on branch `10-OB2.1`, with every scenario
triggering the behaviour recorded below except the one labelled *known open defect* in B3. Where
this guide states a count it is the count observed on `51b10a989933`; the build results quote an
earlier tree (`e45b363d9dc5`) and differ for that reason alone (see A1). A number you do not
observe on your tree is still a discrepancy to report — this document is not a record of results
for your checkout.

---

## 2. Scenarios

### A. The repo's existing tooling

#### A1 — Re-run the recorded verification gate set

1. **Prerequisites.** The `10-OB2.1` working tree with `aidw/observability.py` and
   `tests/test_observability.py` present and `aidw/state.py`, `tests/test_state.py`,
   `tests/test_chain_state.py`, `docs/specs/05-run-state.md`, `docs/specs/run-observability.md`
   and `docs/specs/08-decisions.md` touched. On the committed branch these show **nothing** in
   `git status` — the change is in `51b10a989933` — while an uncommitted slice of the same work
   shows exactly that list. Both are valid starting points: check the file set, not the
   dirtiness. No credentials; a writable temp dir if you want the packaging row.
2. **Commands.** From the repository root, in this order:

   ```bash
   uv sync --frozen
   uv run --frozen pytest
   uv run --frozen pytest tests/test_observability.py
   uv run --frozen aidw doctor
   uv run --frozen aidw agents validate --strict
   uv run --frozen aidw prompts check
   git diff --check
   ```

   The recorded build row `uv build --out-dir <tmp>` used a temp output directory of the
   recorder's choosing; substitute your own empty one if you want that row too.
3. **Expected observable result.** As observed on `51b10a989933`, all rows are green:
   `uv sync --frozen` reports `Checked 19 packages in …` and leaves `uv.lock` untouched (a
   `VIRTUAL_ENV` mismatch warning is expected and does not affect the outcome); the full suite
   reports **`3520 passed`** in about 63s; `tests/test_observability.py` alone reports
   **`35 passed`**; `doctor` reports `26 checks: 0 failed, 1 warning(s)` on a clean tree — the
   single warning is the missing `.mcp.json`, and the second warning the build results recorded
   (dirty working tree) appears only if you leave the slice uncommitted; `agents validate
   --strict` reports `12 agent config(s): 0 error(s), 0 warning(s)`; `prompts check` reports
   `0 error(s), 0 warning(s)` for toolkit defaults and for the resolved repo prompts;
   `git diff --check` exits `0` with no output; `uv build --out-dir <tmp>` writes
   `aidt-2.1.3-py3-none-any.whl` and `aidt-2.1.3.tar.gz`.
4. **How to tell pass from fail.** Pass requires **zero** failures everywhere and passing counts
   of **at least** `3520` for the full suite and `35` for the task suite on this tree. The build
   results' `3509`/`26` belong to the earlier tree `e45b363d9dc5`; two follow-up commits
   (`472cc2a`, `51b10a9`) added the eleven tests that account for the difference, so `3509` here
   would mean those tests are missing from your checkout, and any count below the observed one
   means a test silently failed to collect. Any failure or collection error fails the scenario.
   The build results' full-suite row was a **cited reuse** of an earlier gate rather than a fresh
   execution; the numbers above are first-hand, and your own run supersedes them — report what
   you see, including the wall-clock time you measured.
5. **Cost, permission or destructive warning.** none — local only; `uv build` writes only into
   the temp directory you name. `pytest` spawns temporary git repositories and must leave no
   state behind (`tests/conftest.py` guards the toolkit `runs/` tree).

#### A2 — Resolve the whole-root state base and the repo slug

1. **Prerequisites.** A resolvable target repo (the branch's worktree satisfies that from its
   own root). Optional: `export AIDW_STATE_DIR=<temp base>` to keep the group B scenarios off
   your real state directory.
2. **Commands.**

   ```bash
   uv run --frozen aidw config show
   ```

   (`--json` emits the same six roots with per-value provenance.)
3. **Expected observable result.** A `state root: <path> (<source>)` line whose value is the
   **per-repo** directory `<base>/<repo-slug>` — for example `…/.aidw/state/<repo-slug>` — beside
   `workspace root:` and `config file:` lines. With `AIDW_STATE_DIR=/tmp/ob21-state` set, the
   printed state root is `/tmp/ob21-state/<repo-slug>` (on macOS it prints the resolved
   `/private/tmp/ob21-state/<repo-slug>` — same directory, and it does not affect any check).
4. **How to tell pass from fail.** Pass when `state root:` ends in exactly one slug path
   component and its parent (`state_root.parent`) is the directory B1's `sync` receives. Fail if
   `state root:` is the base itself with no slug component: passing *that* to `sync` is the trap
   Z92(b) records, silently indexing one repo while claiming to index all. Do not "correct" the
   printed value — use its parent.
5. **Cost, permission or destructive warning.** none — read-only.

#### A3 — `aidw runs list` / `runs show` read the state tree; a damaged run is skipped by `list`

1. **Prerequisites.** A state base holding at least one readable run plus one wrong-shaped run
   directory, both under **your** repo's slug (A2 prints it — the slug is repo-derived, do not
   invent one). The cheapest source is the B1 fixture base under `AIDW_STATE_DIR`, provided you
   built it with that slug, **plus the wrong-shaped run B8 writes**. B9's fixtures do not
   qualify: they live outside the state base, under `/tmp/ob21-load-shapes`, so `runs list`
   never sees them. The required order is therefore B1 → B8 → A3; A3 cannot be walked straight
   after B1.
2. **Commands.**

   ```bash
   uv run --frozen aidw runs list
   uv run --frozen aidw runs show <readable-run-id>
   uv run --frozen aidw runs show <damaged-run-id>
   ```

   `<readable-run-id>` is a directory name under `<state root>/runs/` (B1's fixture uses
   `20261208T090000Z-10-OB2.1-implement`); `<damaged-run-id>` is the wrong-shaped directory B8
   writes (`20261208T093000Z-wrong-shape-implement`). There is **no `sync` action** on this
   command in this branch — `aidw runs` accepts `list | show | resume` only (`aidw/cli.py`) —
   and the refusal is now hand-confirmed: `uv run --frozen aidw runs sync` exits `2` with
   `unknown action: sync (expected list | show | resume)`, and `aidw runs --help` lists just
   `list | show | resume`. The failure rendering of the third command is confirmed too: `runs
   show` goes through `find_run` → `load`, and the `ValueError` `load` raises surfaces as a rich
   traceback with exit status `1`, with no `status:` line printed.
3. **Expected observable result.** `runs list` prints one line per **readable** run of
   `<run-id>  <workflow>  <outcome>  <branch>` and silently omits the damaged directory (for the
   B1 fixture: `…  20261208T090000Z-10-OB2.1-implement  implement  succeeded  10-OB2.1`).
   `runs show <readable-run-id>` prints `run:`, `workflow:`, `status:` (an outcome line),
   `branch:` and one block per stage. `runs show <damaged-run-id>` does not print a `status:`
   line — it fails with the `ValueError` `load` raises (observed:
   `ValueError: malformed run record: 'stages' must be a list of objects`), surfacing as a rich
   traceback with exit status `1` rather than as an `AttributeError`.
4. **How to tell pass from fail.** Pass when `list` names the readable run **and not** the
   damaged one, and `show` on the readable run prints a complete block. Fail if `list` omits the
   readable run, includes the damaged one, or aborts — an abort is the §9 regression Z94 closed.
   For the third command, the discriminating detail is the **exception class**: `ValueError` with
   a `malformed`/`incomplete run record` message is the expected refusal; `AttributeError` or
   `TypeError` out of the field walk means the Z94 refusals are missing.
5. **Cost, permission or destructive warning.** none — both views are read-only by contract, and
   this scenario only reads the fixture base.

### B. The change's own surfaces — library calls (no CLI command was added)

B1–B8 call `aidw.observability.sync`; B9 calls `aidw.state.load`/`load_chain` and
`list_runs`/`list_chains`. `uv run --frozen python` is the uv interpreter invocation that matches
the repo's `uv run --frozen …` style and is **confirmed to resolve against this tree** (hand-run
on `51b10a989933`); the snippets below use it unchanged. It is still a plain uv passthrough that
no repo file quotes, so if a future tree breaks it, run the same snippets with an interpreter
that can import this checkout's `aidw` package (for example
`uv run --frozen --with-editable . python`).

Throughout group B, `<repo-slug>` is the **one slug A2 prints** for your repository (for example
`curiouslittledroid-aidt`). `sync` takes the slug from the directory name, so an invented name
indexes fine on its own but leaves A3 unable to see the run and B7 unable to key the lock — build
the fixture under your real slug.

#### B1 — Build the fixture state tree and run the first `sync`

1. **Prerequisites.** A writable temp base (`/tmp/ob21-state` below) containing no
   `observability.db`, and the repo on `10-OB2.1`. The record is written with
   `aidw.state.RunState.to_dict()` bytes — the shape a workflow publishes (spec
   `paths`-independent: `docs/specs/05-run-state.md` §9.1/§9.2).
2. **Commands.** Write the fixture, then sync it:

   ```bash
   uv run --frozen python - <<'PY'
   import json
   from pathlib import Path
   from aidw.state import GateOutcome, RunState, StageRecord

   base = Path("/tmp/ob21-state")
   run_id = "20261208T090000Z-10-OB2.1-implement"
   run_dir = base / "<repo-slug>" / "runs" / run_id
   run_dir.mkdir(parents=True, exist_ok=True)

   record = RunState(
       run_id=run_id,
       workflow="implement",
       created_at="2026-12-08T09:00:00Z",
       repo_root="/tmp/ob21-worktree",
       status="succeeded",
       toolkit_version="2.1.3",
       config_hash="sha256:9f2c",
       git={"branch": "10-OB2.1", "base": "main"},
       task={"phase": "10", "epic": "OB2", "task": "OB2.1"},
       pr={"number": 123},
       stages=[
           StageRecord(
               name="impliment-task", agent="implementer",
               model="anthropic/claude-opus-4.5", status="succeeded", exit_code=0,
               started_at="2026-12-08T09:00:00Z", ended_at="2026-12-08T09:00:10Z",
               duration_seconds=10.0,
               usage={"input_tokens": 10, "output_tokens": 2, "cost_usd": 0.10,
                      "total_tokens": 12, "cache_read": 100},
           ),
           StageRecord(
               name="test", agent="implementer",
               model="anthropic/claude-opus-4.5", status="succeeded", exit_code=0,
               started_at="2026-12-08T09:05:00Z", ended_at="2026-12-08T09:05:05Z",
               duration_seconds=5.0,
               usage={"input_tokens": 5, "output_tokens": 1, "cost_usd": 0.05,
                      "total_tokens": 6, "cache_read": 50},
           ),
       ],
       gate_outcomes=[
           GateOutcome(
               key="suite",
               command=["uv", "run", "--frozen", "pytest", "--ignore",
                        "docs/implementation results"],
               tree="tree-abc123", status="passed", stage="record",
               at="2026-12-08T09:10:00Z", exit_code=0, duration_seconds=391.2,
               summary="412 passed",
           )
       ],
   )
   (run_dir / "state.json").write_text(
       json.dumps(record.to_dict(), indent=2), encoding="utf-8"
   )

   from aidw import observability as obs
   print(obs.sync(base))
   PY
   ```

   Then inspect the five tables:

   ```bash
   uv run --frozen python - <<'PY'
   import sqlite3
   conn = sqlite3.connect("/tmp/ob21-state/observability.db")
   for table in ("meta", "repos", "runs", "stages", "gate_outcomes"):
       cursor = conn.execute(f"SELECT * FROM {table}")
       cols = [c[0] for c in cursor.description]
       rows = cursor.fetchall()
       print(table, len(rows))
       for row in rows:
           print("   ", dict(zip(cols, row)))
   print("journal_mode:", conn.execute("PRAGMA journal_mode").fetchone()[0])
   PY
   ```

3. **Expected observable result.** The first snippet prints
   `SyncResult(synced=1, skipped=0, unreadable=0, removed_runs=0, removed_repos=0)`. The second
   prints `meta` (3 rows), `repos` (1), `runs` (1), `stages` (2), `gate_outcomes` (1). The three
   `meta` keys are `schema_version` (`1`), `state_root` (`/tmp/ob21-state`) and `last_sync_at`
   (an ISO-8601 UTC `…Z` stamp, whole-seconds precision — see B3); `repos.root` reads
   `/tmp/ob21-state/<repo-slug>` — the slug's state directory, **not** the record's
   `/tmp/ob21-worktree`; `journal_mode:` reads `wal`.
4. **How to tell pass from fail.** Fail if any of the five tables is missing, if `meta` lacks
   one of the three keys, if `repos.root` equals the record's `repo_root`, or if `journal_mode`
   is not `wal`. A `sync` that raises fails this scenario; report the traceback rather than
   adjusting the fixture.
5. **Cost, permission or destructive warning.** none — writes only under `/tmp/ob21-state` (the
   DB, its `-wal`/`-shm` siblings and `observability.db.lock`). No `state.json` byte is modified
   (checked separately in B7).

#### B2 — The eight `runs` totals columns and the JSON-encoded gate command

1. **Prerequisites.** The fixture and first sync from B1, unchanged.
2. **Commands.**

   ```bash
   uv run --frozen python - <<'PY'
   import sqlite3
   conn = sqlite3.connect("/tmp/ob21-state/observability.db")
   print(conn.execute(
       "SELECT cost_usd, input_tokens, output_tokens, total_tokens, cache_read, "
       "duration_seconds, started_at, ended_at, outcome, reason, is_active "
       "FROM runs"
   ).fetchone())
   print(conn.execute("SELECT command FROM gate_outcomes").fetchone()[0])
   PY
   ```

3. **Expected observable result.** `(0.15, 15, 3, 18, 150, 15.0, '2026-12-08T09:00:00Z',
   '2026-12-08T09:05:05Z', 'succeeded', None, 0)` — the task prompt's hand-calculated example.
   `duration_seconds` is the **sum** of the two stage durations (10.0 + 5.0) while the
   `started_at`→`ended_at` span is 305 seconds. The `gate_outcomes.command` value is the JSON
   array `["uv", "run", "--frozen", "pytest", "--ignore", "docs/implementation results"]`, with
   the argument containing a space intact.
4. **How to tell pass from fail.** `15.0` versus `305.0` is the discriminating check for
   Z92(a): a `duration_seconds` of `305` (or `None`) fails even if every other number is right. A
   `command` value that is a space-joined string, or one whose space-bearing argument was split,
   fails Z92(i). `cost_usd` must be `0.15`; `is_active` must be `0` for this `succeeded` record.
5. **Cost, permission or destructive warning.** none — read-only.

#### B3 — mtime skip and `full=True` *(line 1 carries a known open defect — read item 4 first)*

1. **Prerequisites.** The fixture and first sync from B1. The skip rule requires the run's
   `state.json` mtime to be at or before `meta.last_sync_at` **and** the run to have a row. That
   is the trap: `meta.last_sync_at` is written by `utcnow_iso()` (`aidw/state.py`), which
   truncates to **whole seconds**, while `st_mtime` carries sub-second precision. A `state.json`
   written in the same wall-clock second as the sync start therefore reads as *newer* and is
   re-read once more — which is exactly what the B1 fixture produces. Expect it, and score it
   per item 4 rather than treating it as your walk's failure.
2. **Commands.**

   ```bash
   uv run --frozen python - <<'PY'
   import os, time
   from pathlib import Path
   from aidw import observability as obs

   base = Path("/tmp/ob21-state")
   state = base / "<repo-slug>" / "runs" / "20261208T090000Z-10-OB2.1-implement" / "state.json"

   print("unchanged:", obs.sync(base))          # line 1: synced=1 on a just-written file (defect)
   print("unchanged again:", obs.sync(base))    # line 1b: skipped=1 once the second has passed
   future = time.time() + 3600
   os.utime(state, (future, future))
   print("mtime bumped:", obs.sync(base))       # expect synced=1
   print("full:", obs.sync(base, full=True))    # expect synced=1 regardless
   PY
   ```

   The `unchanged again:` line is added by this guide: it separates "the skip rule is broken"
   from "the sub-second stamp cost one redundant read".
3. **Expected observable result.** As observed on `51b10a989933`:
   - **line 1** prints `synced=1, skipped=0` — *not* `skipped=1`. B1 wrote `state.json` in the
     same second the first sync stamped, so the truncated stamp is earlier than the mtime.
   - **line 1b** prints `skipped=1, synced=0` once the clock has moved past the truncated
     second — the evidence that the skip rule itself honours the start-stamped value.
   - **line 2** prints `synced=1`: the mtime bump forced a re-read.
   - **line 3** prints `synced=1` with `full=True`, even though the mtime is now in the future.
   Re-running B2 after line 1 must show the same eight values — a redundant re-read rewrites
   identical rows, and the B2 check confirms it (verified: unchanged after lines 1–3).
4. **How to tell pass from fail.** Score line 1 as a **known open defect, not a failure of your
   walk**: `synced=1` there is expected on any tree whose `utcnow_iso()` truncates to whole
   seconds, and it is fail-open — it re-reads, it never skips a change. It is a real discrepancy
   against the expectation this guide was first written with (`skipped=1` on that line) and
   against a reading of §4.1 as "the first post-write sync skips"; it needs a follow-up task
   (a sub-second `last_sync_at` stamp, or a floored comparison, which trades away the "modified
   during the sync is re-processed" guarantee the truncation currently provides). The scenario
   **does** fail if **line 1b** is not `skipped=1` — that is the skip rule genuinely not
   honouring the stamp — or if lines 2/3 return `skipped=1`, which would mean the mtime bump or
   `full=True` did not force a re-read.
   **Repair the fixture before the later scenarios:** the `os.utime` above leaves a future mtime
   that makes every later `sync` re-read, so reset it first, e.g.
   `past = time.time() - 3600; os.utime(state, (past, past))`. B4/B6/B7 assume a skippable base.
5. **Cost, permission or destructive warning.** none — `os.utime` rewrites only the fixture's
   mtime under `/tmp`.

#### B4 — Delete-on-rescan at run and repo level

1. **Prerequisites.** The fixture and first sync from B1, plus a second repo slug for the
   repo-level half.
2. **Commands.**

   ```bash
   uv run --frozen python - <<'PY'
   import json, shutil
   from pathlib import Path
   from aidw import observability as obs
   from aidw.state import RunState

   base = Path("/tmp/ob21-state")
   other = "20261208T100000Z-10-OB2.1-review"
   other_dir = base / "acme-other" / "runs" / other
   other_dir.mkdir(parents=True, exist_ok=True)
   (other_dir / "state.json").write_text(json.dumps(RunState(
       run_id=other, workflow="review", created_at="2026-12-08T10:00:00Z",
       repo_root="/tmp/ob21-worktree", status="succeeded").to_dict(), indent=2),
       encoding="utf-8")
   print("second repo:", obs.sync(base))

   shutil.rmtree(base / "<repo-slug>" / "runs" / "20261208T090000Z-10-OB2.1-implement")
   print("run removed:", obs.sync(base))

   shutil.rmtree(base / "acme-other")
   print("repo removed:", obs.sync(base))
   PY
   ```

   Then confirm the deleted rows are gone (`sqlite3` through `uv run --frozen python`):
   `SELECT count(*) FROM runs`, `… FROM stages`, `… FROM gate_outcomes`, `… FROM repos`.
   The deleted run must contribute **no** row to any of the four, and `acme-other`'s `repos` row
   must be gone. Do **not** assert all four at `0` unless the base holds nothing else: a run
   created by B7, or the damaged directory B8 leaves, still counts, and `<repo-slug>` keeps its
   own `repos` row for as long as its directory exists. Reaching literal `0/0/0/0` needs
   `rm -rf base/<repo-slug> base/acme-other` followed by one more `sync` (verified: `4` rows →
   `runs 2 / stages 0 / gate_outcomes 0 / repos 2` after the run removal with B7's run and B8's
   directory present, then `1/0/0/1`, then `0/0/0/0` once both slug directories are gone).
3. **Expected observable result.** `synced=1` for the added repo; `removed_runs=1` after the run
   directory is removed, and the deleted run's `stages`/`gate_outcomes` rows with it;
   `removed_repos=1` after the whole `acme-other` slug directory is removed, taking its `repos`
   row with it.
4. **How to tell pass from fail.** The three **deltas** are the check, not the absolute counts: a
   surviving `runs`/`stages`/`gate_outcomes` row *for the deleted run*, or an orphan `repos` row
   *for `acme-other`*, fails Z92(h). Note a slug directory whose `runs/` became empty **keeps**
   its `repos` row — only removing the directory deletes it (verified both ways).
5. **Cost, permission or destructive warning.** **Destructive, local only**: `shutil.rmtree`
   deletes fixture directories irreversibly. Never point these paths at a real state root — the
   `/tmp/ob21-state` base exists so no recorded run can be lost.

#### B5 — A corrupt DB is replaced whole, and an incompatible index schema rebuilds

1. **Prerequisites.** A throwaway base (the `/tmp` fixture) you are willing to corrupt.
2. **Commands.**

   ```bash
   uv run --frozen python - <<'PY'
   import sqlite3
   from pathlib import Path
   from aidw import observability as obs

   base = Path("/tmp/ob21-state")
   db = base / obs.DB_FILENAME

   db.write_bytes(b"not-a-sqlite-database" * 512)
   print("garbage file:", obs.sync(base))
   print("sqlite magic:", db.read_bytes().startswith(b"SQLite format 3\x00"))
   print("garbage gone:", b"not-a-sqlite-database" not in db.read_bytes())

   conn = sqlite3.connect(db)
   conn.execute("UPDATE meta SET value = '99' WHERE key = 'schema_version'")
   conn.commit(); conn.close()
   print("other index schema:", obs.sync(base))
   conn = sqlite3.connect(db)
   print("schema_version now:", conn.execute(
       "SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0])
   PY
   ```

3. **Expected observable result.** The garbage file is deleted and recreated: `synced` counts
   the tree again, the file starts with `SQLite format 3\x00`, and the garbage bytes are absent.
   After `meta.schema_version` is forced to `99`, the next sync rebuilds the file whole and
   `schema_version` reads `1` again.
4. **How to tell pass from fail.** A repair that keeps the old bytes (garbage still present), or a
   `schema_version` still reading `99` after a sync, fails Z92(f)/Z93(b). An escaping
   `sqlite3.DatabaseError` also fails: the replacement retry is a single one and a rebuildable
   cache must not raise on corruption.
5. **Cost, permission or destructive warning.** **Destructive, local only**: this scenario
   deliberately destroys the fixture DB file and its `-wal`/`-shm`/`-journal` siblings. Point it
   only at a throwaway base.

#### B6 — The dedicated sync lock, and a peer sync failing closed

1. **Prerequisites.** The fixture base from B1 and no other sync running.
2. **Commands.**

   ```bash
   uv run --frozen python - <<'PY'
   import fcntl, os
   from pathlib import Path
   from aidw import observability as obs

   base = Path("/tmp/ob21-state")
   print("lock file:", (base / obs.DB_LOCK_FILENAME).is_file())
   print("no worktree locks dir:", not (base / "locks").exists())

   fd = os.open(obs.db_lock_path(base), os.O_RDWR | os.O_CREAT)
   try:
       fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
       try:
           obs.sync(base, lock_timeout=0.0)
       except obs.SyncLockTimeout as exc:
           print("refused while held:", exc)
   finally:
       fcntl.flock(fd, fcntl.LOCK_UN)
       os.close(fd)

   print("after release:", obs.sync(base, lock_timeout=0.0))
   PY
   ```

3. **Expected observable result.** `observability.db.lock` exists beside the DB; no
   `<base>/locks/` and no `<base>/<slug>/locks/` was created by `sync`; the held lock produces
   `SyncLockTimeout` naming the lock path; and the sync immediately after the release completes
   (`skipped=1` for the unchanged run, or `synced=1` if B3 left a future mtime).
4. **How to tell pass from fail.** Pass when the second sync is refused with `SyncLockTimeout`
   **and** the third completes — a lock that is never released is distinguishable from a mutex. A
   lock file at `<base>/locks/<name>.lock` instead of `<base>/observability.db.lock` fails
   Z92(d).
5. **Cost, permission or destructive warning.** none — flock on the fixture base only; the lock
   file is intentionally never unlinked.

#### B7 — `is_active` from the read-only probe, and no `state.json` byte changed

1. **Prerequisites.** The fixture base; a worktree path that exists (`/tmp/ob21-worktree`, a
   plain directory is enough) so `aidw.lock` can key its lock file. A `running` record is needed
   for `is_active` to be probed at all.
2. **Commands.**

   ```bash
   uv run --frozen python - <<'PY'
   import json, sqlite3
   from pathlib import Path
   from aidw import lock, observability as obs
   from aidw.state import RunState

   base = Path("/tmp/ob21-state")
   slug_dir = base / "<repo-slug>"
   worktree = Path("/tmp/ob21-worktree"); worktree.mkdir(exist_ok=True)
   run_id = "20261208T110000Z-10-OB2.1-prompt"
   run_dir = slug_dir / "runs" / run_id
   run_dir.mkdir(parents=True, exist_ok=True)
   (run_dir / "state.json").write_text(json.dumps(RunState(
       run_id=run_id, workflow="prompt", created_at="2026-12-08T11:00:00Z",
       repo_root=str(worktree), status="running").to_dict(), indent=2), encoding="utf-8")

   def row():
       conn = sqlite3.connect(base / obs.DB_FILENAME)
       try:
           return conn.execute(
               "SELECT is_active, outcome, reason FROM runs WHERE run_id = ?",
               (run_id,)).fetchone()
       finally:
           conn.close()

   obs.sync(base, full=True)
   print("no holder:", row())            # expect (0, 'interrupted', ...)
   holder = lock.acquire(slug_dir, worktree)
   try:
       obs.sync(base, full=True)
       print("held:", row())             # expect (1, 'running', None)
       try:
           lock.acquire(slug_dir, worktree)
           print("PROBLEM: a second acquire succeeded — sync took the lock")
       except lock.LockHeldError:
           print("holder still holds the lock")
   finally:
       holder.release()
   PY
   ```

   The `row()` helper reads the derived trio before and during the hold; both
   `RunLock.release()` and the `with lock.acquire(...)` context-manager form are confirmed in
   `aidw/lock.py`, so use whichever you prefer and keep the `row()` prints inside the hold.

   Then prove no `state.json` byte moved:

   ```bash
   uv run --frozen python - <<'PY'
   from pathlib import Path
   from aidw import observability as obs

   base = Path("/tmp/ob21-state")
   def snapshot():
       return {p.relative_to(base).as_posix(): p.read_bytes()
               for p in sorted(base.rglob("*"))
               if p.is_file() and not p.name.startswith(obs.DB_FILENAME)}
   before = snapshot()
   obs.sync(base); obs.sync(base, full=True)
   print("state tree unchanged:", snapshot() == before)
   print("top level:", sorted(p.name for p in base.iterdir()))
   PY
   ```

3. **Expected observable result.** `state tree unchanged: True`; the base's top level is exactly
   the slug directories plus `observability.db` and `observability.db.lock` (the two artefacts §4
   allows `sync` to write). `is_active` follows the lock: `0`/`interrupted` without a holder,
   `1`/`running` with one, and a correct probe leaves the holder holding (the inner
   `lock.acquire` raises `LockHeldError`).
4. **How to tell pass from fail.** A changed `state.json` byte, a new file anywhere under the
   tree other than the DB and its lock, or an `is_active` that does not flip with the lock is the
   failure. `is_active=0` on a held lock means the probe was replaced by `acquire`-style logic
   (Z92(c)); then the snippet's inner `lock.acquire` would print
   `PROBLEM: a second acquire succeeded` — that message is the discriminating symptom.
5. **Cost, permission or destructive warning.** none — local fixture; the lock file created by
   `lock.acquire` lives under the fixture's slug directory only and `release()` leaves the (now
   unheld) file on disk, as `aidw/lock.py` documents. The teardown removes it with the tree.

#### B8 — The §9 edge: a wrong-shaped `state.json` is skipped, not fatal

1. **Prerequisites.** The fixture base from B1 (one readable run) and the Z94 refusals in place
   (`aidw/state.py` modified).
2. **Commands.** Write a valid-JSON, wrong-shape record beside the readable one and sync:

   ```bash
   uv run --frozen python - <<'PY'
   import json
   from pathlib import Path
   from aidw import observability as obs

   base = Path("/tmp/ob21-state")
   broken = base / "<repo-slug>" / "runs" / "20261208T093000Z-wrong-shape-implement"
   broken.mkdir(parents=True, exist_ok=True)
   (broken / "state.json").write_text(json.dumps({
       "schema_version": 1,
       "run_id": "20261208T093000Z-wrong-shape-implement",
       "workflow": "implement",
       "created_at": "2026-12-08T09:30:00Z",
       "repo_root": "/tmp/ob21-worktree",
       "stages": {"not": "a list"},
   }), encoding="utf-8")

   print(obs.sync(base, full=True))
   PY
   ```

   The same case is pinned by
   `uv run --frozen pytest tests/test_observability.py::test_structurally_unreadable_state_does_not_block_other_runs`
   and by `tests/test_state.py::test_list_runs_skips_a_record_of_the_wrong_shape`.
3. **Expected observable result.** `sync` **returns** a `SyncResult` with `unreadable=1` and the
   readable run still indexed — `synced` counts the other run(s), and the `runs` table still holds
   the readable `run_id`. The damaged run's own rows are absent (it never had any). No exception
   is raised. This row is recorded **green** in the build results (`26 passed` in the task suite
   as then recorded; `35 passed` on `51b10a989933` — see A1);
   the earlier recording's red is closed by Z94).
4. **How to tell pass from fail.** Pass when the call returns and `unreadable=1`. A raised
   `AttributeError`/`TypeError` out of the field walk is the regression Z94 closed; a
   `ValueError` escaping `sync` would mean the skip set was narrowed rather than the refusal
   widened. Also check the readable run's row still exists — a sync that "skips" by losing the
   rest of the tree fails §9.
5. **Cost, permission or destructive warning.** none — writes only a throwaway fixture run
   directory under `/tmp`.

#### B9 — `load` / `load_chain` refuse each malformed class as `ValueError`

1. **Prerequisites.** Any temp directory; no state base is needed. This is the read-side half of
   the change (Z94) and the class contract `list_runs`, `list_chains` and `sync` depend on.
2. **Commands.**

   ```bash
   uv run --frozen python - <<'PY'
   import json
   from pathlib import Path
   from aidw import state

   tmp = Path("/tmp/ob21-load-shapes"); tmp.mkdir(parents=True, exist_ok=True)
   run = tmp / "run"; run.mkdir(exist_ok=True)
   state_file = run / "state.json"

   identity = {
       "schema_version": state.SCHEMA_VERSION,
       "run_id": "20260101T000000Z-x-implement",
       "workflow": "implement",
       "created_at": "2026-01-01T00:00:00Z",
       "repo_root": str(tmp),
   }
   cases = {
       "not an object":      "[1, 2]",
       "no identity":        json.dumps({"schema_version": state.SCHEMA_VERSION,
                                         "run_id": "x"}),
       "stages wrong shape": json.dumps({**identity, "stages": {"not": "a list"}}),
       "stage not an object":json.dumps({**identity, "stages": ["not-an-object"]}),
       "gates not a list":   json.dumps({**identity, "gates": "once"}),
       "git not an object":  json.dumps({**identity, "git": "main"}),
       "resume not an object": json.dumps({**identity, "resume": False}),
   }
   for label, text in cases.items():
       state_file.write_text(text, encoding="utf-8")
       try:
           state.load(run)
       except ValueError as exc:
           print(f"{label}: ValueError: {exc}")
       except BaseException as exc:                     # anything else is the failure
           print(f"{label}: UNEXPECTED {type(exc).__name__}: {exc}")

   chain = tmp / "chain"; chain.mkdir(exist_ok=True)
   (chain / "chain.json").write_text("[1, 2]", encoding="utf-8")
   try:
       state.load_chain(chain)
   except ValueError as exc:
       print(f"chain not an object: ValueError: {exc}")
   PY
   ```

   Confirm the walkers skip rather than abort (the `list_runs` half is pinned by
   `tests/test_state.py::test_list_runs_skips_a_record_of_the_wrong_shape`):

   ```bash
   uv run --frozen pytest tests/test_state.py tests/test_chain_state.py
   ```

3. **Expected observable result.** One line per case, every one a `ValueError` with the
   module's own wording: `malformed run record in <dir>: the document must be a JSON object`;
   `incomplete run record: missing or non-string workflow, created_at, repo_root`;
   `malformed run record: 'stages' must be a list of objects`; the same for a non-object stage
   entry, `'gates' must be a list of objects`, `'git' must be an object`, `'resume' must be an
   object`; and `malformed chain record in <dir>: the document must be a JSON object` for the
   chain. The pytest run is green, first-hand: `60 passed` for
   `tests/test_state.py tests/test_chain_state.py` on `51b10a989933`, inside the `3520 passed`
   full suite from A1.
4. **How to tell pass from fail.** Any line printed as `UNEXPECTED <Type>` fails — specifically
   `AttributeError` or `TypeError`, which are in no caller's skip set. A case that loads
   **silently** also fails: a wrong shape must be refused, not read as an empty default (only an
   **absent** key takes a default, per the spec text Z94 added to §9/§9.2). Where the identity is
   missing *and* a shape is wrong, the identity refusal wins — that is why the "no identity" case
   writes only `run_id`/`schema_version`.
5. **Cost, permission or destructive warning.** none — creates only files under
   `/tmp/ob21-load-shapes`; no state root, DB or lock file is touched. Note the refusal is a
   *reader* change: `SCHEMA_VERSION` stays 1 and no `state.json` writer moved.

### C. Browser UI flows

None. No changed file, build-results row or task-prompt statement names a screen, route, endpoint
or HTTP surface: the index is stdlib `sqlite3` with no server, and the TUI/HTTP views belong to
OB4.1/OB5.1 (build results, *Non-Goals*). No scenario belongs here.

### D. External actions (cloud providers, deployments, paid services)

None. The change is a local file-walking cache over `state.json` plus local JSON shape refusals;
no changed file, build-results row or task-prompt statement names an AWS (or other provider)
command, credential, bucket, role, ARN, endpoint or deployment, and `sync` makes no network call.
No scenario belongs here; the only irreversible writes in this guide are the local fixture
deletions in B4/B5, each warned about in its own field.

---

## 3. Teardown

- **Fixture trees.** `rm -rf /tmp/ob21-state /tmp/ob21-worktree /tmp/ob21-load-shapes`. This
  removes the `observability.db`, its `-wal`/`-shm` siblings, `observability.db.lock`, the
  fixture `state.json` files and any `locks/` directory created under them. Nothing else on disk
  is touched by this guide.
- **Environment variables.** `unset AIDW_STATE_DIR` in every shell where A2/A3/B set it, then
  confirm with `uv run --frozen aidw config show` that `state root:` points at your normal
  directory again. Leaving it set would redirect later `aidw` runs, gates and views.
- **Your real state directory.** If you ran a `sync` against your **real** whole-root base (you
  should not need to), delete `<base>/observability.db` (with `-wal`/`-shm`) and
  `<base>/observability.db.lock`; the index is a rebuildable cache, so deleting it restores the
  pre-guide state. Do **not** delete a recorded run directory.
- **Repository.** This guide creates no branch, commit, tag or worktree, so nothing needs
  reverting with git. On the committed branch `git status` starts and ends **empty** (the change
  is in `51b10a989933`); an uncommitted slice of the same work instead shows `M aidw/state.py`,
  `M docs/specs/05-run-state.md`, `M docs/specs/08-decisions.md`,
  `M docs/specs/run-observability.md`, `M tests/test_chain_state.py`, `M tests/test_state.py`
  plus the untracked `aidw/observability.py`, `tests/test_observability.py` and the
  `docs/implementation-results/10-OB2.1/` documents. Neither list is a target to restore:
  revert only what you yourself changed — never `git reset --hard`, `git clean` or a discard of
  unrelated changes.
- **Pytest leftovers.** Confirm no `*-pytest-*` directory survived under the toolkit `runs/`
  tree; `tests/conftest.py` guards it, and a survivor is worth reporting.

## 4. Could not be exercised in this environment

- **`aidw runs sync` (a CLI command) — not implemented.** The task prompt assigns it (with lazy
  sync-on-query) to OB3.2, and `aidw runs` accepts only `list | show | resume` in this branch.
  The refusal is hand-confirmed: `uv run --frozen aidw runs sync` exits `2` with
  `unknown action: sync (expected list | show | resume)`, and `aidw runs --help` lists just
  `list | show | resume`. There is no CLI surface to exercise, so B1–B8 call
  `aidw.observability.sync` directly. Environment that would exercise it: a branch carrying
  OB3.2.
- **The read/aggregation API (`summary`/`stats`/`failures`/`active`) — not implemented.** OB2.2
  owns it; this branch can only *populate* the columns those views will read, which B2 checks
  directly.
- **The TUI and HTTP views (OB4.1/OB5.1).** No route, screen or server exists yet.
- **A chain-record refusal through its real caller.** `load_chain`/`list_chains` reach the CLI
  only through `aidw run <chain> --resume` adopting the newest recorded chain
  (`aidw/workflows/chain.py`), which starts a workflow step — it would invoke a Pi model, which
  the repo forbids in tests and which costs model spend. B9 therefore exercises the refusal
  directly. Environment: a configured chain with a recorded chain directory plus a deliberate
  wrong-shape `chain.json`, driven by someone willing to spend a model call.
- **A genuinely live `running` record with a workflow-held lock.** B7 simulates the holder with
  `aidw.lock.acquire` on a plain directory; a real live run's lock is taken by a workflow driver.
  Environment: a real `aidw implement`/`aidw prompt` run in progress on the same whole-root base,
  observed from a second shell.
- **A real workflow-produced state tree at scale.** `tests/test_observability.py::test_sync_property`
  (pinned seed `20261208`, 12 runs) exercises many runs but as a synthesized fixture; a tree built
  by dozens of real runs across several repos (mixed `SCHEMA_VERSION`s, chain runs, restored
  backups) needs accumulated run history on a developer machine or a restored state backup.
- **A `PRAGMA quick_check` corruption.** B5 covers the non-SQLite-file trigger; a file that opens
  but fails `quick_check` requires deliberate page-level damage, which is not a safe hand-run
  step. The recorded `tests/test_observability.py::test_a_db_failing_quick_check_is_replaced_whole`
  is the evidence for that trigger.
- **The recorded suite as a first-hand observation in the recording stage.** The build results
  record the full-suite row as a **cited reuse** of the run's own gate for the same tree
  (`e45b363d9dc5`, `3509 passed`) rather than a fresh execution, and the
  "`load`/`load_chain` refuse malformed shapes" row says the `tests/test_state.py` /
  `tests/test_chain_state.py` pins passed as part of that suite "not run as a separate subset in
  this stage". Both stay recorded exactly as such here; A1 and B9 are where a human produces
  first-hand evidence, and that has now happened on `51b10a989933`: `3520 passed` for the full
  suite (A1) and `60 passed` for the walkers subset (B9), both green. Nothing in the build
  results is marked `unverified` — the lint row is recorded as *not applicable* (this repo
  configures no linter, formatter or type-checker), so there is no command to substitute for it.
- **The B3 skip on the first post-write sync.** Not exercisable as green on this tree: the
  whole-second `last_sync_at` stamp makes the first sync after a same-second write re-read (B3,
  item 4). Environment: a follow-up task that stores a sub-second stamp or floors the
  comparison; then B3 line 1 becomes `skipped=1` and this item can be deleted.
