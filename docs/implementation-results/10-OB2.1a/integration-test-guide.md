# Integration-Test Guide — 10-OB2.1a: `gate_outcomes` identity is `(repo_slug, run_id, ordinal)`

**Branch:** `10-OB2.1a`
**Companion evidence:** `docs/implementation-results/10-OB2.1a/build-results.md` (the only source for
every recorded outcome quoted below)

## 1. What this guide covers

This is a **hand-run procedure**: you execute the steps below in your own checkout with your own
environment, and nothing in this document has been run by the toolkit (the build results record
which verification commands the run itself recorded, and they are cited — not repeated — here).
It exercises the change on branch `10-OB2.1a`, which replaces `gate_outcomes`' primary key with
`(repo_slug, run_id, ordinal)` so a multi-command gate group can be indexed
(`aidw/observability.py`), bumps `INDEX_SCHEMA_VERSION` to `"2"`, adds the second whole-file
replacement trigger for a cache whose tables exist without a `meta.schema_version` row, extends
the failures-detail `ORDER BY` with `g.ordinal ASC`, and widens the per-run savepoint guard to
`(ValueError, sqlite3.IntegrityError)`. The surfaces walked are the repository's pytest tooling
(unchanged commands, re-baselined pins) and the observability index's Python API
(`aidw.observability.sync`, `open_db`, `failures`) — this task changes **no** CLI command, no
browser screen and no cloud/external action.

The guide never runs an integration test, a verification gate or anything that touches a cloud
account, a deployed stack or a paid service.

**Hand-run status.** Every scenario below (A1, A2, C1, C2a–c, C3 in both directions, C4) was
executed once by hand on tree `b6039cc690dbf79ba850ee69babfd5bf010decc3` and all passed: A1
`63 passed`, A2 `3637 passed in 68.99s`, `sync` `synced=407 unreadable=0` with 7 multi-row
groups indexed and `runs whose ordinals are not 0..n-1: []`, both old-cache states rebuilt to
`('2',)` with an `ordinal` column, C2(c) `run dirs visible: 407` / `synced=407`, the C3 detail
following the ordinal-0 row in both directions, and C4 `unreadable: 1` with unchanged row counts
(before and after both `(runs, stages, gates) = (1, 9, 21)`). Two steps carried bugs that only
surface when run — the (c) copy loop (fixed below, see the `${d%/}` note) and C4's `synced`
expectation (fixed in its step 3) — so follow the text as it now stands, not the earlier
revision.

## 2. Scenarios

### Group A — Repository tooling (pytest)

#### A1. The task's own test file

1. **Prerequisites** — a checkout of `10-OB2.1a` with the working-tree changes present
   (`git status --short` shows `aidw/observability.py`, `tests/test_observability.py`,
   `docs/specs/08-decisions.md`), `uv` installed, and a clean `uv.lock` (the command is
   `--frozen`). No credentials, no network service and no state directory are needed.
2. **Command(s) or steps**
   ```bash
   uv run --frozen pytest tests/test_observability.py
   ```
3. **Expected observable result** — exit status `0` and a last line of the form
   `63 passed in <n>.<nn>s`. The build results recorded `63 passed in 1.58s` for exactly this
   command (gate `smoke`, tree `7deb86010db0`); a fresh run should reproduce the same test
   count on the same tree, and may differ only in wall time.
4. **How to tell pass from fail** — pass is exit `0` **and** `63 passed` with no `failed`/
   `error` segment; a non-zero exit, any `failed`, or a collected count that dropped below 63
   is a fail (a *higher* count means tests were added since recording — note it, don't treat it
   as a failure). Note that `pyproject.toml` sets `addopts = "-q -n auto"`; if you want a
   serial run to read failures in order, use `uv run --frozen pytest tests/test_observability.py -n0`
   (the count must be identical).
5. **Cost, permission or destructive warning** — none. No spend, no credentials, no writes
   outside pytest's own temp directories.

#### A2. Full suite

1. **Prerequisites** — as A1 (the suite includes `tests/test_design_doc.py` and the
   re-baselined DDL pin).
2. **Command(s) or steps**
   ```bash
   uv run --frozen pytest
   ```
3. **Expected observable result** — exit `0`, last line `3637 passed in <n>.<nn>s (0:0n:nn)`
   for this tree. The build results cite this as a **reused** recorded gate rather than a fresh
   run: `reused: gate 'suite' passed for tree 7deb86010db0 at 2026-12-10T07:06:32Z by stage
   'update-traceability' (3637 passed in 68.06s (0:01:08))`.
4. **How to tell pass from fail** — pass is exit `0` and a `3637 passed` line with no
   `failed`/`error`; a non-zero exit or any failure segment is a fail. If your run collects a
   different number, that is a different tree (uncommitted edits, different branch) — record
   the number you saw rather than the recorded one.
5. **Cost, permission or destructive warning** — none. The suite spawns temporary git
   repositories (~300) under the system temp directory; it requires no network, no credentials
   and no cloud account.

### Group B — Custom CLI/TUI commands

**No scenario.** No changed file in this branch adds or alters a CLI command, flag, route or
TUI screen, and the task prompt's explicit non-goals exclude OB3.1 (`aidw runs summary|stats`)
and OB3.2 (`aidw runs failures|sync`, `--json` on `list`/`show`). In particular there is **no
`aidw` command in the tree that writes the index** — `aidw runs list|show` read `state.json`
directly — so all index scenarios below drive `aidw.observability` from Python. Do not invent a
`runs sync` subcommand; it does not exist on this branch.

### Group C — The observability index (Python API)

Shared preparation for C1–C4: work on a **copy** of the recorded state base, never on the live
one. The base is the whole-root state directory (`WorkspacePaths.state_root.parent`,
`<workspace_root>/.aidw/state` unless `AIDW_STATE_DIR` is set — `aidw/paths.py`). Resolve it and
copy it:

```bash
export OB21A_BASE="$(uv run --frozen python -c \
  'from aidw.paths import TargetRepo, WorkspacePaths; print(WorkspacePaths.resolve(TargetRepo.resolve()).state_root.parent)')"
export OB21A_SCRATCH="${TMPDIR:-/tmp}/ob2-1a-guide"
rm -rf "$OB21A_SCRATCH" && mkdir -p "$OB21A_SCRATCH"
cp -R "$OB21A_BASE/." "$OB21A_SCRATCH/"
ls "$OB21A_SCRATCH"
```

`ls` should show the `observability.db`, `observability.db.lock` and one or more
`<repo-slug>/` directories. If `$OB21A_BASE` is empty or the directory does not exist, stop and
report that the state base could not be resolved — do not substitute a path.

#### C1. A multi-command gate group indexes every row with its ordinal

1. **Prerequisites** — the shared preparation above. Additionally, the copied `state.json`
   records must contain at least one run whose `gate_outcomes` list holds two entries with the
   same `(key, tree, at)` (the `pr`-stage `lint`-group shape). Check before syncing, read-only:
   ```bash
   OB21A_SCRATCH="$OB21A_SCRATCH" uv run --frozen python - <<'PY'
   import json, os, collections
   from pathlib import Path
   groups = 0
   for path in Path(os.environ["OB21A_SCRATCH"]).glob("*/runs/*/state.json"):
       try:
           record = json.loads(path.read_text(encoding="utf-8"))
       except Exception:
           continue
       counts = collections.Counter(
           (g.get("key"), g.get("tree"), g.get("at"))
           for g in record.get("gate_outcomes") or []
       )
       for key, count in counts.items():
           if count > 1:
               groups += 1
               print(f"{path.parent.name}  {key[0]}  {count} rows at {key[2]}")
   print("duplicate (key, tree, at) groups:", groups)
   PY
   ```
   A read-only scan made while writing this guide found several such groups in the recorded
   state base; re-run the snippet rather than assuming it. If it prints `groups: 0`, this
   scenario is not exercisable from your state — record it as blocked and rely on the named
   test in step 4 instead of fabricating a fixture.
2. **Command(s) or steps**
   ```bash
   OB21A_SCRATCH="$OB21A_SCRATCH" uv run --frozen python - <<'PY'
   import dataclasses, os
   from pathlib import Path
   from aidw import observability as obs
   base = Path(os.environ["OB21A_SCRATCH"])
   result = obs.sync(base)
   print("sync:", dataclasses.asdict(result))
   conn = obs.open_db(base)
   try:
       rows = conn.execute(
           "SELECT repo_slug, run_id, key, ordinal, status, at"
           "  FROM gate_outcomes"
           " ORDER BY repo_slug, run_id, ordinal"
       ).fetchall()
       print("gate rows:", len(rows))
       for row in rows[:40]:
           print(row)
       dupes = conn.execute(
           "SELECT repo_slug, run_id, key, tree, at, COUNT(*) AS n"
           "  FROM gate_outcomes"
           " GROUP BY repo_slug, run_id, key, tree, at HAVING n > 1"
       ).fetchall()
       print("indexed multi-row groups:", len(dupes))
       for dupe in dupes:
           print("  ", dupe)
       gaps = conn.execute(
           "SELECT repo_slug, run_id, COUNT(*) AS n, MIN(ordinal) AS lo, MAX(ordinal) AS hi"
           "  FROM gate_outcomes GROUP BY repo_slug, run_id"
       ).fetchall()
       bad = [g for g in gaps if g[3] != 0 or g[4] != g[2] - 1]
       print("runs whose ordinals are not 0..n-1:", bad)
   finally:
       conn.close()
   PY
   ```
3. **Expected observable result** — `sync` returns
   `{'synced': N, 'skipped': 0, 'unreadable': 0, 'removed_runs': 0, 'removed_repos': 0}` with
   `N` the number of run directories in the copy; `indexed multi-row groups` is the same count
   the pre-check printed; `runs whose ordinals are not 0..n-1` is `[]`. Before this task the
   same sync aborted — the build results record that the superseded identity made `sync` abort
   with an `IntegrityError` on such a group.
4. **How to tell pass from fail** — pass is: the command exits `0` (no
   `sqlite3.IntegrityError`, no `OperationalError: no such column: ordinal`), `unreadable` is
   `0`, the multi-row group count equals the pre-check's count, and the gap list is empty. Any
   exception, `unreadable > 0`, a group that vanished, or an ordinal run that is not a gapless
   `0..n-1` is a fail. The recorded pytest evidence for this behaviour is
   `test_a_multi_command_gate_group_indexes_every_outcome_with_its_ordinal` and
   `test_a_two_row_gate_group_indexes_both_with_ordinals_zero_and_one` (both among the 63
   passing tests cited in the build results).
5. **Cost, permission or destructive warning** — the writes hit only `$OB21A_SCRATCH`
   (the DB and its `.lock` file). No credentials, no spend. Do **not** point `sync` at
   `$OB21A_BASE` itself: it would rebuild your live cache (rebuildable, but you would then have
   to rescan to restore it). The sync takes `<base>/observability.db.lock`; if a peer sync is
   running you get `SyncLockTimeout` after the bounded wait — retry later rather than deleting
   the lock file.

#### C2. Both old-cache states rebuild whole; a fresh DB is not replaced

1. **Prerequisites** — a *fresh* copy of the state base for each of the three sub-steps below
   (re-run the `rm -rf`/`cp -R` pair from the shared preparation). A read-only inspection made
   while writing this guide found the recorded cache in the **second** state — the five tables
   present, `meta` empty, and no `ordinal` column — but re-check rather than assume:
   ```bash
   OB21A_SCRATCH="$OB21A_SCRATCH" uv run --frozen python - <<'PY'
   import os, sqlite3
   from pathlib import Path
   from aidw import observability as obs
   db = obs.db_path(Path(os.environ["OB21A_SCRATCH"]))
   print("db:", db, "exists:", db.exists())
   if db.exists():
       conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
       try:
           tables = [r[0] for r in conn.execute(
               "SELECT name FROM sqlite_master WHERE type='table'")]
           print("tables:", tables)
           print("meta rows:", conn.execute("SELECT key, value FROM meta").fetchall())
           print("gate_outcomes columns:",
                 [r[1] for r in conn.execute("PRAGMA table_info(gate_outcomes)")])
       finally:
           conn.close()
   PY
   ```
2. **Command(s) or steps** — run the three states in this order, each on its own fresh copy.

   **(a) tables exist, no `meta.schema_version` row** (leave the copy as it is, if the inspection
   above showed tables and no `meta` rows):
   ```bash
   OB21A_SCRATCH="$OB21A_SCRATCH" uv run --frozen python - <<'PY'
   import dataclasses, os, sqlite3
   from pathlib import Path
   from aidw import observability as obs
   base = Path(os.environ["OB21A_SCRATCH"])
   print("sync:", dataclasses.asdict(obs.sync(base)))
   conn = obs.open_db(base)
   try:
       print("schema_version row:",
             conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone())
       print("columns:", [r[1] for r in conn.execute("PRAGMA table_info(gate_outcomes)")])
   finally:
       conn.close()
   PY
   ```

   **(b) an incompatible stored version.** On a fresh copy whose DB exists and is not the
   meta-less state, force the version to `"1"` and sync:
   ```bash
   OB21A_SCRATCH="$OB21A_SCRATCH" uv run --frozen python - <<'PY'
   import os, sqlite3
   from pathlib import Path
   from aidw import observability as obs
   db = obs.db_path(Path(os.environ["OB21A_SCRATCH"]))
   conn = sqlite3.connect(str(db))
   with conn:
       conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', '1')")
   conn.close()
   print("forced:", sqlite3.connect(str(db)).execute(
       "SELECT value FROM meta WHERE key='schema_version'").fetchone())
   PY
   OB21A_SCRATCH="$OB21A_SCRATCH" uv run --frozen python - <<'PY'
   import dataclasses, os
   from pathlib import Path
   from aidw import observability as obs
   base = Path(os.environ["OB21A_SCRATCH"])
   print("sync:", dataclasses.asdict(obs.sync(base)))
   conn = obs.open_db(base)
   try:
       print("schema_version row:",
             conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone())
       print("has ordinal column:",
             any(r[1] == "ordinal"
                 for r in conn.execute("PRAGMA table_info(gate_outcomes)")))
   finally:
       conn.close()
   PY
   ```

   **(c) a genuinely fresh DB.** Build a base that holds the `<repo-slug>/` children but **no**
   database file, then sync:
   ```bash
   export OB21A_FRESH="${TMPDIR:-/tmp}/ob2-1a-guide-fresh"
   rm -rf "$OB21A_FRESH" && mkdir -p "$OB21A_FRESH"
   for d in "$OB21A_BASE"/*/; do
     [ -d "$d" ] && cp -R "${d%/}" "$OB21A_FRESH/"
   done
   ls "$OB21A_FRESH"
   OB21A_FRESH="$OB21A_FRESH" uv run --frozen python - <<'PY'
   import dataclasses, os
   from pathlib import Path
   from aidw import observability as obs
   base = Path(os.environ["OB21A_FRESH"])
   print("db exists before:", obs.db_path(base).exists())
   print("run dirs visible:", len(list(base.glob("*/runs/*"))))
   print("sync:", dataclasses.asdict(obs.sync(base)))
   conn = obs.open_db(base)
   try:
       print("schema_version row:",
             conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone())
   finally:
       conn.close()
   PY
   ```

   The `${d%/}` there is load-bearing: the `*/` glob yields paths with a trailing slash, and on
   macOS/BSD `cp -R src/ dest/` copies the **contents** of `src`, so `cp -R "$d"` silently
   drops the `<repo-slug>/` level and leaves `runs/` at the top of the fresh base. The scan
   then finds no `<repo-slug>/runs/<run>/state.json`, `sync` reports `synced: 0`, and the
   snippet still ends on a valid `('2',)` — a false pass. A hand run of the earlier revision
   hit exactly this; `run dirs visible:` in the snippet exists to catch it.
3. **Expected observable result** — (a) `sync` succeeds with `unreadable: 0` and the reopened
   DB reports `schema_version row: ('2',)` and a `gate_outcomes` column list that contains
   `ordinal` immediately after `run_id`; (b) the same, after the forced `'1'` is replaced — the
   file is rebuilt whole, not migrated; (c) `db exists before: False`, `run dirs visible:`
   matches the number of run directories in your state base (407 at guide-writing time),
   `sync` reports `unreadable: 0` and a `synced` equal to that count (a hand run: `synced=407`),
   and the reopened DB reports `('2',)`.
4. **How to tell pass from fail** — pass is: every `sync` exits `0`; (a) and (b) both end with
   `('2',)` and an `ordinal` column; (c) starts with `db exists before: False`, shows a
   non-zero `run dirs visible:` and a `synced` equal to it, and ends with `('2',)`. Fail is any
   raise (in particular `OperationalError: no such column: ordinal`, which is what the unfixed
   code raised forever on state (a)), a surviving `('1',)` row, or a missing `ordinal` column;
   in (c) a `run dirs visible: 0` / `synced: 0` means the copy flattened the `<repo-slug>/`
   level (the `${d%/}` note above), not that the code passed — redo the copy. The recorded pytest evidence is
   `test_a_versioned_old_cache_rebuilds_whole_with_the_ordinal_identity`,
   `test_a_cache_with_tables_but_no_schema_version_row_is_replaced_whole` (a `scratch`
   sentinel proves whole-file replacement) and
   `test_a_fresh_db_is_not_treated_as_an_interrupted_build` (a `_discard_db` spy). Note that
   "the fresh DB was **not** replaced" is only directly observable from inside the process (the
   `_discard_db` spy); from the shell you can only observe that whitespace of the outcome (no
   error, a valid `('2',)` schema). Do not claim more than that from a shell run.
5. **Cost, permission or destructive warning** — writes are confined to the copies; deleting
   and rebuilding a cache file is intentional and matches §4's delete-safe rule. Never force
   `meta.schema_version` on `$OB21A_BASE` — that is your live cache. No credentials, no spend.

#### C3. The failures detail breaks a `(key, tree, at)` tie on the smallest `ordinal`

1. **Prerequisites** — a fresh copy of the state base, plus (at guide-writing time) every
   recorded run that carried a duplicate `(key, tree, at)` group had run status `succeeded`, so
   it does not appear in the failures view. You therefore need a **synthetic edit on the copy**:
   pick one run id from C1's pre-check output and record which of its two duplicate gate rows
   comes first in the list (ordinal 0). Only the copy is edited. The run must end up with
   `status: "failed"` and at least one non-`passed` gate outcome, which is what makes its reason
   `gate-red` (`aidw/outcome.py:_gate_red`, `REASON_PRECEDENCE`).
2. **Command(s) or steps**
   ```bash
   export OB21A_RUN_ID="<run id from C1's pre-check output>"
   OB21A_SCRATCH="$OB21A_SCRATCH" OB21A_RUN_ID="$OB21A_RUN_ID" uv run --frozen python - <<'PY'
   import json, os
   from pathlib import Path
   base = Path(os.environ["OB21A_SCRATCH"])
   run_id = os.environ["OB21A_RUN_ID"]
   path = next(base.glob(f"*/runs/{run_id}/state.json"))
   record = json.loads(path.read_text(encoding="utf-8"))
   record["status"] = "failed"
   outcomes = record["gate_outcomes"]
   target = next(
       (k, t, a) for k, t, a in
       ((g.get("key"), g.get("tree"), g.get("at")) for g in outcomes)
       if sum(1 for g in outcomes if (g.get("key"), g.get("tree"), g.get("at")) == (k, t, a)) > 1
   )
   seen = 0
   for gate in outcomes:
       if (gate.get("key"), gate.get("tree"), gate.get("at")) != target:
           continue
       gate["status"] = "blocked" if seen == 0 else "failed"
       seen += 1
   path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
   print("edited", path, "group", target, "rows set to blocked, failed")
   PY
   OB21A_SCRATCH="$OB21A_SCRATCH" uv run --frozen python - <<'PY'
   import os
   from pathlib import Path
   from aidw import observability as obs
   base = Path(os.environ["OB21A_SCRATCH"])
   print("sync:", obs.sync(base))
   conn = obs.open_db(base)
   try:
       view = obs.failures(conn)
       for group in view.groups:
           for run in group.runs:
               print(group.reason, run.run_id, run.outcome,
                     None if run.detail is None else run.detail.to_dict())
   finally:
       conn.close()
   PY
   ```
3. **Expected observable result** — a line naming the edited run under reason `gate-red`, with
   `detail` `{'source': 'gate', 'name': '<the gate key>', 'status': 'blocked'}` — the
   first-recorded (ordinal 0) row's status. Then repeat the edit with the two statuses swapped
   (`failed` first, `blocked` second), re-sync, and the detail's `status` becomes `'failed'`,
   proving the ordinal — not the status word or insertion order — selects the row.
4. **How to tell pass from fail** — pass is the two runs agreeing with the list order: the
   detail's `status` must equal the **ordinal-0** row's status in both directions. If the detail
   always shows the same status word regardless of the swap, the tie-break is not ordinal-driven
   (fail). If the run does not appear in the failures view at all, check that you edited the
   copied `state.json` (not the live one) and that `status` is `failed`. The recorded pytest
   evidence is `test_the_failures_detail_breaks_a_gate_tie_on_the_smallest_ordinal` (the same
   red pair in opposite list order).
5. **Cost, permission or destructive warning** — you are hand-editing a **copy** of recorded
   run evidence; that is irreversible for the copy only. Never edit `state.json` under
   `$OB21A_BASE`: it is the evidence itself. No credentials, no spend.

#### C4. One `IntegrityError` run counts one `unreadable` with its rows intact

1. **Prerequisites** — a fresh copy of the state base, a successful first `sync` (so the chosen
   run has indexed rows), and write access to the copy. The trigger used here is a run record
   with two `stages` entries of the same `name`: `aidw.state.load` accepts it (it validates each
   entry's shape, not their uniqueness) and the `stages` primary key
   `(repo_slug, run_id, name)` then refuses the second insert — the constraint class the guard
   now catches.
2. **Command(s) or steps** — pick any run id with at least one stage, sync once, count its rows,
   duplicate a stage name in the copy, sync again, recount:
   ```bash
   export OB21A_RUN_ID="<run id that has at least one stage>"
   OB21A_SCRATCH="$OB21A_SCRATCH" uv run --frozen python - <<'PY'
   import os
   from pathlib import Path
   from aidw import observability as obs
   base = Path(os.environ["OB21A_SCRATCH"])
   print("first sync:", obs.sync(base))
   PY
   OB21A_SCRATCH="$OB21A_SCRATCH" OB21A_RUN_ID="$OB21A_RUN_ID" uv run --frozen python - <<'PY'
   import json, os
   from pathlib import Path
   base = Path(os.environ["OB21A_SCRATCH"])
   path = next(base.glob(f"*/runs/{os.environ['OB21A_RUN_ID']}/state.json"))
   record = json.loads(path.read_text(encoding="utf-8"))
   stages = record["stages"]
   stages.append(dict(stages[0]))
   path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
   print("duplicated stage", stages[0]["name"], "->", path)
   PY
   OB21A_SCRATCH="$OB21A_SCRATCH" OB21A_RUN_ID="$OB21A_RUN_ID" uv run --frozen python - <<'PY'
   import dataclasses, os
   from pathlib import Path
   from aidw import observability as obs
   base = Path(os.environ["OB21A_SCRATCH"])
   run_id = os.environ["OB21A_RUN_ID"]
   def snapshot(conn):
       stages = conn.execute(
           "SELECT COUNT(*) FROM stages WHERE run_id = ?", (run_id,)).fetchone()[0]
       gates = conn.execute(
           "SELECT COUNT(*) FROM gate_outcomes WHERE run_id = ?", (run_id,)).fetchone()[0]
       runs = conn.execute(
           "SELECT COUNT(*) FROM runs WHERE run_id = ?", (run_id,)).fetchone()[0]
       return runs, stages, gates
   conn = obs.open_db(base)
   try:
       print("before:", snapshot(conn))
   finally:
       conn.close()
   print("second sync:", dataclasses.asdict(obs.sync(base)))
   conn = obs.open_db(base)
   try:
       print("after: ", snapshot(conn))
   finally:
       conn.close()
   PY
   ```
3. **Expected observable result** — the second `sync` **returns normally** with
   `unreadable: 1`, and the `after` snapshot equals the `before` snapshot for that run id — the
   savepoint rolled the run's whole write back, so its already-indexed
   `runs`/`stages`/`gate_outcomes` rows survive. The recorded pytest evidence is
   `test_a_constraint_violation_is_one_unreadable_run_with_its_rows_intact`
   (`synced=2, unreadable=1`).

   Do **not** expect `synced` to be "one lower than the first sync": only one record changed, so
   the mtime skip pushes the rest into `skipped`, and that split is not stable between passes (two
   hand runs of this step gave `synced: 24, skipped: 382` and `synced: 33, skipped: 373` for the
   same `unreadable: 1` outcome — `synced + skipped` is the 407 runs either way). To observe the
   arithmetic acceptance criterion directly, follow the second `sync` with
   `obs.sync(base, full=True)`, which re-reads every record: both hand runs reported
   `{'synced': 406, 'skipped': 0, 'unreadable': 1, ...}` for 407 runs, with the row counts still
   `(1, 9, 21)`.
4. **How to tell pass from fail** — pass is: no exception from the second `sync`,
   `unreadable == 1`, and identical before/after row counts for the edited run. The
   `synced`/`skipped` split is **not** a pass criterion (the mtime skip explains it). Fail is an
   aborted sync (`sqlite3.IntegrityError` escaping), `unreadable == 0` (the duplicate was never
   attempted), or a lost row count (the savepoint did not restore). If the second sync reports
   `unreadable: 0` and `synced: 0`, the mtime skip treated the file as already synced — re-write
   the copy or use `obs.sync(base, full=True)` and re-check.
5. **Cost, permission or destructive warning** — the edit is confined to the copy; the recorded
   pytest test is the authoritative proof. No credentials, no spend.

### Group D — Browser UI flows

**No scenario.** Nothing in this change has a browser surface: no template, static asset or
HTTP route is touched by `aidw/observability.py`, `tests/test_observability.py` or
`docs/specs/08-decisions.md`.

### Group E — External actions (cloud providers, GitHub, deployed stacks)

**No scenario.** This change issues no provider call, no GitHub write and no deployment. The
build results' non-goals explicitly exclude a pull request from this stage; the only external
effect any scenario above can have is a write to a scratch directory on your machine.

## 3. Teardown

Nothing was deployed, no cloud resource was created, and no branch, tag or pull request was
made. Undo the local artefacts:

```bash
rm -rf "${TMPDIR:-/tmp}/ob2-1a-guide" "${TMPDIR:-/tmp}/ob2-1a-guide-fresh"
unset OB21A_BASE OB21A_SCRATCH OB21A_FRESH OB21A_RUN_ID
```

Also check and revert, if you created them:

- **Live state base (`$OB21A_BASE`)** — the procedures above never touch it, but if you pointed
  `sync` at it, delete the rebuilt `observability.db` (and its `observability.db.lock` only if no
  sync is running) and run a normal `sync` again to regenerate the cache from `state.json`; the
  records are the authority, the DB is a rebuildable cache (`docs/specs/run-observability.md` §4).
- **`state.json` edits** — all edits were made inside the copies; verify with
  `git status --short` that no tracked file changed, and, if you edited a live state record by
  mistake, restore it from your own backup (there is no toolkit command to undo that).
- **Python bytecode / venv** — `uv run` may create or refresh `.venv` and `__pycache__`
  directories; both are disposable and not tracked.
- **`uv.lock`** — every command above used `--frozen`; if a command changed the lock, discard
  that change rather than committing it.

## 4. Could not be exercised in this environment

- **`sqlite3.ProgrammingError` still escapes `sync` (Z94/Z97).** Reproducing it requires a wrong
  statement or placeholder count, i.e. injecting a code defect into `aidw/observability.py`.
  That is a code change, not a hand-run, so this guide does not cover it. The recorded evidence
  is `test_a_programming_error_still_escapes_the_per_run_guard`, among the 63 passing tests.
  Exercisable only by a developer deliberately patching a scratch clone.
- **The motivating `pr`-stage `lint` gate group (three commands, two in the same second).**
  Producing one for real means running the `pr` workflow, which needs a GitHub-authenticated
  environment, a branch with an open pull request and a Pi model call. The guide's C1 covers the
  same shape from recorded evidence instead. Exercisable in a developer environment with GitHub
  credentials and a disposable pull request.
- **"The fresh DB was not replaced", observed directly.** The distinction between a fresh DB and
  an interrupted one is internal to `_connect`/`_discard_db`; from a shell you can only observe
  the successful outcome. The direct proof is the `_discard_db` spy in
  `test_a_fresh_db_is_not_treated_as_an_interrupted_build`; a hand-run needs a debugger or a
  patched clone.
- **A pre-existing *live* cache upgrade in the wild.** C2 reproduces both replacement triggers
  synthetically on copies. Upgrading a real older cache belonging to another machine or another
  clone cannot be done here (no such cache is on this machine under this guide's control); it
  requires running `sync` on that machine after upgrading the toolkit.
- **`lint`, `build`, `doctor`, `agents validate --strict`, `prompts check` as behaviour** — the
  build results record these as passing (`build`, `doctor`, `agents`, `prompts` gates) or as
  not applicable (`lint`: this repo configures no linter, formatter or type-checker —
  `AGENTS.md`, `docs/specs/07-quality.md` §15). A1/A2 re-run the pytest half by hand; the other
  gate commands are unchanged by this task and are already recorded, so repeating them adds no
  new surface coverage. If you want them anyway, the recorded commands are
  `uv run --frozen aidw doctor`,
  `uv run --frozen aidw agents validate --strict` and
  `uv run --frozen aidw prompts check`; they need no credentials and cause no spend.
- **No row in the build results is marked `unverified`.** Every top-level row is either ✅ or ➖
  (not applicable), and the suite row is a cited reuse of this run's own recorded gate for the
  same tree and scope, not a failure. This guide therefore carries no unverified row forward —
  but it also cannot confirm any of those recorded outcomes, and never claims to.
