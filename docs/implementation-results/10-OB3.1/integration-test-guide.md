# Integration Test Guide — 10-OB3.1: `aidw runs summary` and `aidw runs stats`

## 1. What this guide covers

This is a hand-run procedure for task **10-OB3.1**, on branch `10-OB3.1`. It exercises the two
new actions the task added to the existing flat `aidw runs` command — `summary` (today's
outcome counts, active runs, recent failures, today's cost) and `stats` (`--by`/`--metric`,
`--since`/`--until`, `--repo <slug>`, `--json`) — together with the behaviour those actions
inherit from their surroundings: the unchanged `runs list`/`show`/`resume` actions and the
global `--repo` placement rule, the per-action usage errors, and the lazy index sync
(missing / fresh / stale index, a peer holding the sync lock, an unopenable index, a damaged
run skipped by a sync, and the delete-and-rebuild cache guarantee). The surfaces are grouped as
the repository's **existing tooling** (the pre-existing `runs` actions and global-option
handling, which must not regress), **custom CLI commands** (the two new views), and the two
kinds this change does not touch: **browser UI flows** and **external actions**.

**Everything here is a hand-run procedure: the toolkit does not execute these steps.** The build
results beside this file record what the automated suite proved; the steps below are what a
person reproduces in their own shell, on their own machine, with their own state. Where a step's
expectation is quoted, it is quoted from the recorded test assertions in `tests/test_cli.py` or
from the recorded build-results rows. (The steps were then hand-run in full against a throwaway
`AIDW_STATE_DIR` on branch `10-OB3.1` at `8100318`; every expectation matched except A1's `list`
and `show` rows, which named the fixture's runs instead of this repo's slug — the defect this
revision fixes.)

All commands assume the working tree is the `10-OB3.1` branch of this repository and that `uv`
is installed. The one owned artifact is
`<paths.implementation_results_dir>/10-OB3.1/integration-test-guide.md`.

### Fixture used by the scenarios below

Scenarios B2–B10 read from a **throwaway state base** seeded with four runs across two repo
slugs, three days and two models. The fixture uses the same writers a workflow uses
(`aidw.state.create_run`, `aidw.state.save`, `aidw.state.StageRecord`, `aidw.state.GateOutcome`)
and mirrors the helpers `_seed_view_tree`, `_seed_run` and `_view_stage` in `tests/test_cli.py`.
Nothing is written outside `$AIDW_STATE_DIR`.

Set the base once per shell, and clear it so every scenario starts from a known tree:

```bash
export AIDW_STATE_DIR="$(mktemp -d)/state"
mkdir -p "$AIDW_STATE_DIR"/{alpha/runs,beta/runs}
```

Seed the fixture:

```bash
uv run python - <<'PY'
import dataclasses, os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from aidw import state

base = Path(os.environ["AIDW_STATE_DIR"])
repo = Path.cwd()
OPUS, HAIKU = "anthropic/claude-opus-4.5", "anthropic/claude-haiku-4.5"
today = datetime.now(timezone.utc).date()
d0 = today.isoformat()
d2 = (today - timedelta(days=2)).isoformat()
d10 = (today - timedelta(days=10)).isoformat()

def stage(name, *, model, cost, tokens, duration, day):
    return state.StageRecord(
        name=name, agent="implementer", model=model, status=state.SUCCEEDED,
        exit_code=0, stop_reason="stop", attempts=1,
        started_at=f"{day}T09:00:00Z", ended_at=f"{day}T09:00:10Z",
        duration_seconds=duration,
        usage={"input_tokens": tokens, "output_tokens": 0,
               "cost_usd": cost, "total_tokens": tokens},
    )

def seed(slug, *, label, workflow, created_at, stages=(), status=state.SUCCEEDED,
         gate_outcomes=()):
    runs_root = base / slug / "runs"
    record = state.create_run(runs_root, repo, workflow, label=label, branch=label)
    record = dataclasses.replace(record, created_at=created_at, status=status,
                                 stages=list(stages), gate_outcomes=list(gate_outcomes))
    state.save(runs_root / record.run_id, record)
    print(f"{label}={record.run_id}")
    return record

seed("alpha", label="10-OB3.1-a1", workflow="implement",
     created_at=f"{d0}T09:00:00Z",
     stages=[stage("impliment-task", model=OPUS, cost=0.125, tokens=100, duration=10.0, day=d0),
             stage("test", model=HAIKU, cost=0.0625, tokens=20, duration=5.0, day=d0)])
seed("beta", label="10-OB3.1-b1", workflow="review",
     created_at=f"{d0}T10:00:00Z", status=state.FAILED,
     stages=[stage("task-reviewer", model=OPUS, cost=0.25, tokens=300, duration=30.0, day=d0)],
     gate_outcomes=[state.GateOutcome(
         key="suite", command=["uv", "run", "--frozen", "pytest"], tree="tree-ob31",
         status=state.GATE_FAILED, stage="record",
         at=f"{d0}T09:30:00Z", exit_code=1)])
seed("alpha", label="10-OB3.1-a2", workflow="fix",
     created_at=f"{d2}T09:00:00Z",
     stages=[stage("fixer", model=HAIKU, cost=0.0625, tokens=50, duration=7.0, day=d2)])
seed("beta", label="10-OB3.1-b2", workflow="implement",
     created_at=f"{d10}T09:00:00Z",
     stages=[stage("impliment-task", model=OPUS, cost=0.5, tokens=700, duration=70.0, day=d10)])
PY
```

Write the printed `10-OB3.1-b1=<run-id>` value down as `$B1_RUN_ID`; scenario B2 expects it in
one output line. The fixture's arithmetic (all sums of exactly representable costs) is:
today = 0.125 + 0.0625 + 0.25 = **0.4375**, opus = 0.125 + 0.25 + 0.5 = **0.875**, haiku =
0.0625 + 0.0625 = **0.125**, implement = 0.1875 + 0.5 = **0.6875**.

Because `base` has no `observability.db` yet, the first view in B2 builds it. `AIDW_STATE_DIR`
is the state **base**, not one repo's state root: `aidw` resolves the target from the current
working tree and writes nothing into it, and the per-repo root is
`<AIDW_STATE_DIR>/<repo-slug>` (`paths.WorkspacePaths.state_root`, `aidw/paths.py` — the slug is
`owner-name` from `origin`, else the workspace-root basename).

That split is load-bearing for these scenarios. `summary`/`stats` aggregate every slug under the
base (`state_root.parent`), so they see the fixture's `alpha`/`beta` runs; `runs list`/`runs show`
read **only** `<base>/<this repo's slug>/runs`, so they never do. A1 therefore seeds one run under
the real slug on its own base and hands `AIDW_STATE_DIR` back to the fixture afterwards — putting
that fifth run on the fixture's base would move B2–B10's arithmetic.

---

## 2. Scenarios

### A. Repo's existing tooling (must not regress)

#### A1. The pre-existing `runs` actions, the help text and the global `--repo` placement

**Prerequisites.** A **separate** throwaway base holding one run under *this repo's own* slug,
with `AIDW_STATE_DIR` exported to it — deliberately not the four-run preamble fixture, for the
reason given above. Re-export the preamble base after this scenario (B1 builds its own empty base
anyway). No index is needed for `list`; the views will build one if run.

```bash
export AIDW_STATE_DIR="$(mktemp -d)/state"
uv run python - <<'PY'
import dataclasses
from datetime import datetime, timezone
from pathlib import Path
from aidw import paths, state

today = datetime.now(timezone.utc).date().isoformat()
runs_root = paths.WorkspacePaths.resolve(paths.TargetRepo.resolve()).state_root / "runs"
runs_root.mkdir(parents=True, exist_ok=True)
print(f"state_root={runs_root.parent}")
stage = state.StageRecord(
    name="task-reviewer", agent="code-reviewer", model="anthropic/claude-opus-4.5",
    status=state.SUCCEEDED, exit_code=0, stop_reason="stop", attempts=1,
    started_at=f"{today}T09:00:00Z", ended_at=f"{today}T09:00:10Z", duration_seconds=10.0,
    usage={"input_tokens": 100, "output_tokens": 10,
           "cost_usd": 0.125, "total_tokens": 110})
record = state.create_run(runs_root, Path.cwd(), "review",
                          label="10-OB3.1-a1-listshow", branch="10-OB3.1")
record = dataclasses.replace(record, created_at=f"{today}T09:00:00Z",
                             status=state.SUCCEEDED, stages=[stage])
state.save(runs_root / record.run_id, record)
print(f"A1_RUN_ID={record.run_id}")
PY
```

Write the printed `A1_RUN_ID=…` value down as `$A1_RUN_ID` (run the block in this shell, not piped
into a subshell, or the `export` will not stick). The `state_root=` line must end in
`/<repo-slug>` (for example `…/state/curiouslittledroid-aidt`) — that directory is what `list` and
`show` read.

**Commands or steps.**

1. `uv run --frozen aidw runs --help`
2. `uv run --frozen aidw --repo . runs`
3. `uv run --frozen aidw --repo . runs list`
4. `uv run --frozen aidw --repo . runs show "$A1_RUN_ID"`
5. `uv run --frozen aidw --repo . runs bogus`
6. `uv run --frozen aidw --repo . runs list --repo alpha`
7. `uv run --frozen aidw --repo . runs summary --repo alpha`

**Expected observable result.**

1. Help names the action set including the two new entries, e.g.
   `list | show | resume | summary | stats`, and lists `--by`, `--metric`, `--since`,
   `--until`, `--repo`, `--json`.
2. Bare `runs` prints the same listing as `runs list` (step 3), exit `0`; it builds no index
   (`observability.db` does not appear under `$AIDW_STATE_DIR` just from this step).
3. Exactly one line — `$A1_RUN_ID  review  succeeded  10-OB3.1` (run id, workflow, outcome word,
   branch, two spaces between fields) — exit `0`.
4. `show` prints `run: $A1_RUN_ID`, `workflow: review`, `status: succeeded`,
   `branch: 10-OB3.1`, then
   `  stage task-reviewer: succeeded (code-reviewer, anthropic/claude-opus-4.5), 10s` and its
   `usage:` line; exit `0`.
5. `unknown action: bogus (expected list | show | resume | summary | stats)`, exit `2`.
6. Nothing on stdout; stderr contains `No such option: --repo`, the `global option of design`
   sentence, and a corrected last line `aidw --repo <path> runs list`; exit `2`.
7. Same refusal text, corrected last line `aidw --repo <path> runs summary`; exit `2`.

**How to tell pass from fail.** Steps 2 and 3 must print byte-identical stdout (compare with
`diff <(...) <(...)`); if bare `runs` differs, the default action regressed. A `no runs` listing
means `AIDW_STATE_DIR` is still the preamble fixture instead of A1's base — `list`/`show` cannot
see the `alpha`/`beta` runs, so this is a setup failure, not a regression. Steps 6 and 7 pass
only if the exit code is exactly `2`, stdout is empty, and the corrected invocation is the
last non-empty stderr line pointing at the **global** placement; a bare Click
`No such option` without the correction, or a traceback, is a fail. For step 1, fail if either
new action is missing from the help or the unknown-action message.

**Cost, permission or destructive warning.** none.

### B. Custom CLI commands (`aidw runs summary`, `aidw runs stats`)

All B scenarios run `uv run --frozen aidw --repo . runs …` from the branch checkout with
`AIDW_STATE_DIR` pointing at the throwaway base. Replace `…` with the command each scenario
names. (B1 exports a fresh empty base of its own; B2 onwards want the preamble fixture, so
re-export it after A1 and after B1.)

#### B1. Empty state root: the literal `no runs`, exit 0

**Prerequisites.** A fresh empty base, no runs seeded:
`export AIDW_STATE_DIR="$(mktemp -d)/state"` (do not create any slug directory). No
`observability.db` exists yet.

**Commands or steps.**

1. `uv run --frozen aidw --repo . runs summary`
2. `uv run --frozen aidw --repo . runs stats --by model`
3. `uv run --frozen aidw --repo . runs stats --by model --json`

**Expected observable result.**

1. stdout is exactly `no runs` and nothing else; stderr empty; exit `0`. Afterwards
   `$AIDW_STATE_DIR/observability.db` exists — the missing index was synced first.
2. stdout is exactly `no runs`; exit `0`.
3. stdout is one JSON object `{"by_model": [], "by_day": [], "by_workflow": []}`; exit `0`
   (the JSON form keeps its full shape and never prints the prose line).

**How to tell pass from fail.** Any other text, an empty stdout, a non-zero exit, or a missing
`observability.db` after step 1 is a fail. Step 1 must not print the today-picture block — on a
root with zero indexed runs the literal line is the whole output.

**Cost, permission or destructive warning.** none.

#### B2. `summary` on a seeded tree: today's counts, active runs, failures, cost

**Prerequisites.** The preamble fixture, freshly seeded (delete
`$AIDW_STATE_DIR/observability.db` first if it exists so the view syncs the fixture), and
the `10-OB3.1-b1` run id the seed printed, exported as `$B1_RUN_ID`. No worktree lock is held for any
seeded run.

**Commands or steps.**

1. `uv run --frozen aidw --repo . runs summary`

**Expected observable result.** Exit `0`, stderr empty, and stdout is exactly:

```
today <UTC date of the day you ran the seed>
outcomes: failed=1 succeeded=1
cost: $0.4375
active runs: 0
recent failures: 1
  beta  $B1_RUN_ID  failed (gate-red)
```

The first line's date is the UTC calendar date, which may differ from your local date; the
`fix` run two days ago succeeded (so it is not a recent failure) and the `implement` run ten
days ago is outside the seven-day failure window, so exactly one failure row is printed.

**How to tell pass from fail.** Compare line by line with the block above. Fail on: a
`no runs` line, a wrong cost (the hand sum is `0.4375`), `recent failures: 0`, or a failure row
that names a run other than `b1` / a reason other than `gate-red`. Any stderr output at all is
a fail in this scenario.

**Cost, permission or destructive warning.** none.

#### B3. `stats` text: `--by` selects the grouping, `--metric` the columns

**Prerequisites.** The preamble fixture already synced by B2 (or the index absent — the view
syncs lazily). No lock held.

**Commands or steps.**

1. `uv run --frozen aidw --repo . runs stats --by model`
2. `uv run --frozen aidw --repo . runs stats --by model --metric cost`
3. `uv run --frozen aidw --repo . runs stats --by day`
4. `uv run --frozen aidw --repo . runs stats --by workflow --metric duration`
5. `uv run --frozen aidw --repo . runs stats --by workflow --repo alpha`
6. `uv run --frozen aidw --repo . runs stats --by day --since <two days ago, YYYY-MM-DD> --until <today, YYYY-MM-DD>`
7. `uv run --frozen aidw --repo . runs stats --by day --until <ten days ago, YYYY-MM-DD>`

**Expected observable result.** Each is exit `0` with empty stderr and exactly these stdout
lines (`<d0>`, `<d2>`, `<d10>` are today, today−2 and today−10 in UTC; groups ascend by key):

1. `by model`, then
   `  anthropic/claude-haiku-4.5  cost=$0.1250  tokens=70  duration=12s` and
   `  anthropic/claude-opus-4.5  cost=$0.8750  tokens=1100  duration=110s`
2. `by model`, then the same two lines with only the `cost=$…` cells.
3. `by day`, then `<d10>  cost=$0.5000  tokens=700  duration=70s`,
   `<d2>  cost=$0.0625  tokens=50  duration=7s`,
   `<d0>  cost=$0.4375  tokens=420  duration=45s`
4. `by workflow`, then `fix  duration=7s`, `implement  duration=85s`, `review  duration=30s`
   (one line each, `  ` between the key and the cell).
5. `by workflow`, then `fix  cost=$0.0625  tokens=50  duration=7s` and
   `implement  cost=$0.1875  tokens=120  duration=15s` — the `alpha` slug only, so the
   `review` group disappears and `implement` drops to a1's figures.
6. `by day`, then exactly two groups: `<d2>  cost=$0.0625  tokens=50  duration=7s` and
   `<d0>  cost=$0.4375  tokens=420  duration=45s`.
7. `by day`, then exactly one group: `<d10>  cost=$0.5000  tokens=700  duration=70s`.

**How to tell pass from fail.** For each step: the first line must be `by <the value you
passed>`, the number of group lines must match the block above, group order must be ascending
by key (model name, ISO date, workflow name), and each line must carry exactly the columns
selected — `--metric cost` printing a `tokens=` cell, or `--metric all` omitting one, is a fail.
`--since`/`--until` are inclusive calendar-day bounds; a bound that drops the boundary day
(step 6 giving one group) is a fail. `--repo alpha` filtering the *slug* (step 5), not the
target path, is the discriminator for that step.

**Cost, permission or destructive warning.** none.

#### B4. `stats --json`: the full view, byte-identical under any selection

**Prerequisites.** The synced fixture.

**Commands or steps.**

1. `uv run --frozen aidw --repo . runs stats --by model --json`
2. `uv run --frozen aidw --repo . runs stats --by day --metric cost --json`
3. `uv run --frozen aidw --repo . runs stats --by workflow --metric duration --json`
4. Compare the three outputs: `diff <(uv run --frozen aidw --repo . runs stats --by model --json) <(uv run --frozen aidw --repo . runs stats --by day --metric cost --json)`

**Expected observable result.** All three exit `0`, stderr empty, and their stdout bytes are
identical (step 4 prints nothing). Each is one JSON **object** whose keys are exactly
`by_model`, `by_day`, `by_workflow` in that order, every entry carrying `key`, `cost_usd`,
`total_tokens`, `duration_seconds` — every grouping and every metric whatever flags selected
it. E.g. the `review` entry of `by_workflow` is
`{"key": "review", "cost_usd": 0.25, "total_tokens": 300, "duration_seconds": 30.0}`.

**How to tell pass from fail.** Any byte difference between the three outputs is a fail —
`--by`/`--metric` are presentation only and must not change the JSON. Parsing the output and
finding only the selected grouping, or a missing metric key, is also a fail. Pipe stdout
through `python -m json.tool` to confirm it is a single parseable object with no prose line
before or after it.

**Cost, permission or destructive warning.** none.

#### B5. `stats` without `--by`, invalid selectors, malformed dates, `summary --json`

**Prerequisites.** The synced fixture (any tree works; usage errors are decided before
rendering).

**Commands or steps.** Run each, expecting failure:

1. `uv run --frozen aidw --repo . runs stats`
2. `uv run --frozen aidw --repo . runs stats --by bogus`
3. `uv run --frozen aidw --repo . runs stats --by model --metric bogus`
4. `uv run --frozen aidw --repo . runs stats --by model --since 08/12/2026`
5. `uv run --frozen aidw --repo . runs stats --by model --until 2026-13-01`
6. `uv run --frozen aidw --repo . runs summary --json`

**Expected observable result.** Every command exits `2`, writes nothing to stdout, and writes
one message to stderr with no traceback:

1. `` `runs stats` requires --by model | day | workflow ``
2. `invalid --by: bogus (expected model | day | workflow)`
3. `invalid --metric: bogus (expected cost | tokens | duration | all)`
4. `since must be an ISO-8601 UTC calendar date (YYYY-MM-DD)`
5. `until must be an ISO-8601 UTC calendar date (YYYY-MM-DD)`
6. `` `runs summary` is text-only; use `runs stats --json` for a JSON view ``

**How to tell pass from fail.** The discriminator is the **exit code**: `2` for a usage error,
never `1` and never `0`. A traceback, an empty stderr, or any stdout output is a fail. Step 6
must refuse rather than silently ignore `--json` — `summary` has no JSON form in this task.

**Cost, permission or destructive warning.** none.

#### B6. Lazy sync: missing index, fresh index, stale index

**Prerequisites.** The seeded fixture with **no** `observability.db` under `$AIDW_STATE_DIR`
(delete `observability.db`, `observability.db-wal`, `observability.db-shm` if present). The
fixture's `state.json` files are the only recorded data.

**Commands or steps.**

1. `uv run --frozen aidw --repo . runs summary` — record the output.
2. Read the stored stamp:
   ```bash
   uv run python - <<'PY'
   import os, sqlite3, pathlib
   db = pathlib.Path(os.environ["AIDW_STATE_DIR"]) / "observability.db"
   print(sqlite3.connect(db).execute(
       "SELECT value FROM meta WHERE key='last_sync_at'").fetchone())
   PY
   ```
3. Age every `state.json` into the past, then re-read the stamp:
   ```bash
   uv run python - <<'PY'
   import os, time, pathlib
   past = time.time() - 3600
   for p in pathlib.Path(os.environ["AIDW_STATE_DIR"]).glob("*/runs/*/state.json"):
       os.utime(p, (past, past))
   PY
   ```
4. `uv run --frozen aidw --repo . runs summary` — compare with step 1; then repeat the stamp
   read from step 2.
5. Seed one more run whose `state.json` is newer than the stamp, then run
   `uv run --frozen aidw --repo . runs stats --by workflow --json`:
   ```bash
   uv run python - <<'PY'
   import dataclasses, os
   from datetime import datetime, timedelta, timezone
   from pathlib import Path
   from aidw import state
   base = Path(os.environ["AIDW_STATE_DIR"])
   today = datetime.now(timezone.utc).date().isoformat()
   st = state.StageRecord(
       name="late", agent="implementer", model="anthropic/claude-haiku-4.5",
       status=state.SUCCEEDED, exit_code=0, stop_reason="stop", attempts=1,
       started_at=f"{today}T23:00:00Z", ended_at=f"{today}T23:00:01Z",
       duration_seconds=1.0,
       usage={"input_tokens": 5, "output_tokens": 0, "cost_usd": 0.0625,
              "total_tokens": 5})
   runs_root = base / "beta" / "runs"
   record = state.create_run(runs_root, Path.cwd(), "review",
                             label="10-OB3.1-late", branch="10-OB3.1-late")
   late = dataclasses.replace(record, created_at=f"{today}T23:00:00Z",
                              status=state.SUCCEEDED, stages=[st])
   state.save(runs_root / late.run_id, late)
   print(late.run_id)
   PY
   ```

**Expected observable result.**

1. Exit `0`; `$AIDW_STATE_DIR/observability.db` now exists and the output is the B2 summary.
2. A stamp tuple such as `('2026-12-10T…Z',)` — note the value.
3. No output.
4. The step-4 output equals step 1's byte for byte, **and** the stamp read again is unchanged:
   a fresh index is not re-synced.
5. Exit `0`; the `by_workflow` JSON's `review` entry is now
   `{"key": "review", "cost_usd": 0.3125, "total_tokens": 305, "duration_seconds": 31.0}` —
   the run written after the stamp was synced in before rendering.

**How to tell pass from fail.** Pass only if all three rules are visible: missing → built
(step 1 creates the DB and shows data), fresh → untouched (step 4's stamp identical), stale →
re-synced (step 5's `review` sums include the new `0.0625`/`5`/`1s` run). A step-5 output still
showing `0.25`/`300`/`30` means the staleness rule failed; a changed stamp in step 4 means the
freshness rule failed.

**Cost, permission or destructive warning.** none (the fixture is a throwaway directory).

#### B7. A peer holds the sync lock: read the stale snapshot with one note

**Prerequisites.** The synced fixture **plus one unsynced newer run**, i.e. the state left by
B6 step 5 before you run the view (if B6 already synced it, seed another run or restore the
fixture and skip the B6 view). `observability.db` must exist and hold the older numbers.

**Commands or steps.**

1. In a second terminal, hold the sync lock and wait (this blocks for 60 seconds; the holding
   process must stay alive):
   ```bash
   uv run python - <<'PY'
   import fcntl, os, pathlib, time
   lock = pathlib.Path(os.environ["AIDW_STATE_DIR"]) / "observability.db.lock"
   fd = os.open(lock, os.O_RDWR | os.O_CREAT)
   fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
   print("holding", lock, flush=True)
   time.sleep(60)
   PY
   ```
2. In the first terminal, while that holds:
   `uv run --frozen aidw --repo . runs summary`
3. After the holder exits, run
   `uv run --frozen aidw --repo . runs stats --by workflow`.

**Expected observable result.**

2. The view waits for the sync lock up to the production bound (30 s,
   `SYNC_LOCK_TIMEOUT_SECONDS`) and then prints the **previously synced** summary on stdout —
   identical to what you saw before the newer run was seeded — with exit `0` and exactly one
   stderr line: `note: another sync holds the index lock; showing the last synced numbers,
   which may lag it`.
3. Exit `0`, stderr empty, and the `review` group now includes the run the peer's lock had
   prevented indexing.

**How to tell pass from fail.** Pass only if step 2 exits `0` (not `1`, not `2`), prints the
old numbers rather than failing, and puts the single note on **stderr** while stdout stays
unchanged. A rebuild behind the held lock (step 2's stdout containing the newer run), a second
note, any note mixed into stdout, or a traceback are all fails.

**Cost, permission or destructive warning.** none, but note the deliberate 30-second wait: the
command appears to hang before printing. Do not `kill -9` the holder mid-write; let it exit or
interrupt it with Ctrl-C after the check.

#### B8. An unopenable index exits 1 — no traceback

**Prerequisites.** A seeded base with **no** `observability.db` (delete the DB and its `-wal`
/ `-shm` siblings) so no snapshot can be read, and a peer holding the sync lock from a second
terminal exactly as in B7 step 1.

**Commands or steps.**

1. With the lock held and no DB present, run
   `uv run --frozen aidw --repo . runs stats --by model`.
2. Release the holder (Ctrl-C or let it exit).

**Expected observable result.** Step 1 exits `1`, prints nothing on stdout, and prints one
stderr message naming the DB path (`…/observability.db`) with the reason it cannot be opened
or read; there is **no** traceback and **no** lag note (there are no numbers to promise).
Step 2 leaves the environment clean.

**How to tell pass from fail.** Exit code must be `1` — not `0` (invented numbers), not `2`
(usage error), not a Python traceback with a non-zero exception exit. The stderr must name the
DB path. After release, a plain `runs summary` must build the index and exit `0`.

**Cost, permission or destructive warning.** none.

#### B9. A damaged run skipped by the sync is named once on stderr

**Prerequisites.** The preamble fixture rebuilt and already synced, so the index is fresh and its
`by workflow` table is the four-run one (rebuild it if you ran B6/B7, whose extra `late` runs
change those sums — delete the base, re-run the preamble seed, then `runs summary` once to sync),
then one extra run directory containing an unreadable `state.json`:

```bash
mkdir -p "$AIDW_STATE_DIR/alpha/runs/20261130T000000Z-10-OB3.1-damaged-implement"
printf '{not json' > "$AIDW_STATE_DIR/alpha/runs/20261130T000000Z-10-OB3.1-damaged-implement/state.json"
```

The note appears because that directory is newer than the index's `last_sync_at`, so the staleness
rule (B6) re-runs the sync even though the index was fresh a moment ago.

**Commands or steps.**

1. `uv run --frozen aidw --repo . runs stats --by workflow`
2. `uv run --frozen aidw --repo . runs stats --by workflow --json`
3. Delete the damaged directory and the index, then repeat both commands and compare:
   ```bash
   rm -rf "$AIDW_STATE_DIR/alpha/runs/20261130T000000Z-10-OB3.1-damaged-implement"
   rm -f "$AIDW_STATE_DIR/observability.db" "$AIDW_STATE_DIR/observability.db-wal" "$AIDW_STATE_DIR/observability.db-shm"
   ```

**Expected observable result.**

1. Exit `0`; stderr is exactly one line:
   `note: 1 run(s) could not be read and are left out of the index`; stdout is the fixture's own
   `by workflow` table, unchanged (cost shown to four decimals here, unlike the B3 tables that
   selected a single metric):

   ```
   by workflow
     fix  cost=$0.0625  tokens=50  duration=7s
     implement  cost=$0.6875  tokens=820  duration=85s
     review  cost=$0.2500  tokens=300  duration=30s
   ```

2. Exit `0`; the same one-line stderr note; stdout is the B4 JSON, unchanged — byte-identical to
   what the clean fixture prints, with the `review` entry
   `{"key": "review", "cost_usd": 0.25, "total_tokens": 300, "duration_seconds": 30.0}`.
3. The repeated commands print **byte-identical stdout** to steps 1 and 2 and have empty stderr.

**How to tell pass from fail.** Pass only if the note appears exactly once, only on stderr, and
the stdout/JSON bytes are unaffected by the presence of the damaged run. A skipped run folded
into the numbers, a note on stdout, a missing note, or a non-zero exit is a fail.

**Cost, permission or destructive warning.** none beyond deleting the throwaway fixture
directories named above.

#### B10. AC-5: the index is a delete-safe cache; no view writes a `state.json` byte

**Prerequisites.** A freshly seeded fixture (rebuild it with the preamble script if you ran
B6/B9) with no `observability.db`. In this checkout, `state.json` files are files: record their
content hashes.

**Commands or steps.**

1. Record the hashes:
   ```bash
   uv run python - <<'PY'
   import hashlib, os, pathlib
   for p in sorted(pathlib.Path(os.environ["AIDW_STATE_DIR"]).glob("*/runs/*/state.json")):
       print(hashlib.sha256(p.read_bytes()).hexdigest(), p)
   PY
   ```
2. `uv run --frozen aidw --repo . runs summary` → save stdout as `before-summary.txt`.
3. `uv run --frozen aidw --repo . runs stats --by day --json` → save stdout as
   `before-stats.json`.
4. Delete the index cache:
   `rm -f "$AIDW_STATE_DIR"/observability.db{,-wal,-shm}`
5. Re-run steps 2 and 3 into `after-summary.txt` / `after-stats.json`, and re-run the step-1
   hash listing.

**Expected observable result.** All commands exit `0`; `diff before-summary.txt
after-summary.txt` and `diff before-stats.json after-stats.json` print nothing; the step-5 hash
listing equals the step-1 listing exactly (same hashes, same paths).

**How to tell pass from fail.** Any hash difference, any missing `state.json`, or any diff
between before/after output is a fail — the index must be reproducible and read-only with
respect to the recorded evidence. A non-zero exit on the second run, or a `no runs` line after
deletion, is also a fail.

**Cost, permission or destructive warning.** none; only the throwaway `observability.db`
cache is deleted, and it is rebuilt by the next view.

### C. Browser UI flows

**No browser scenario applies to this change, and none is included.** The changed files
(`aidw/cli.py`, `aidw/report.py`, `aidw/observability.py`, `tests/test_cli.py`,
`docs/specs/08-decisions.md`) contain no route, page, template or HTTP handler, and the task
prompt records the TUI (`dashboard`, OB4.1) and the HTTP view (`dashboard serve`, OB5.1) as
explicit non-goals. The build-results row set contains no browser-facing gate.

### D. External actions (cloud provider, deploy, paid service)

**No external-action scenario applies, and none is included.** The change makes no cloud,
AWS, deployment or network call: `aidw/observability.py`'s new helpers open a local SQLite file
and walk a local state directory, and `aidw/cli.py` renders their results. The task prompt
states `Gate impact: none`, and the build results record no cloud or deployment verification.
The only external-looking read is the existing record-time gate, not something this change
added.

---

## 3. Teardown

Every scenario above ran against a **throwaway state base** and touched no real operator state:

- Delete the throwaway base and its index cache:
  `rm -rf "$AIDW_STATE_DIR"` (this removes the seeded `state.json` files, `observability.db`,
  its `-wal`/`-shm` siblings and `observability.db.lock`).
- If you exported `AIDW_STATE_DIR` in a shell, `unset AIDW_STATE_DIR` so later `aidw` commands
  in that shell use the real state root again.
- Delete any saved comparison files (`before-summary.txt`, `before-stats.json`,
  `after-summary.txt`, `after-stats.json`) if you wrote them into the working tree; note that
  `git status` must show nothing new, because nothing in this guide writes into the repository.
- Stop any lock-holding helper process from B7/B8 (Ctrl-C or let it exit) before deleting the
  base; a `kill`ed holder may leave the `observability.db.lock` file behind, which is harmless
  and removed with the base.
- No branch, commit, PR, deployed resource or cloud object is created by any scenario, so there
  is nothing else to revert. The working tree is left exactly as the guide found it.

---

## 4. Could not be exercised in this environment

- **Real workflow-produced run records (a live Pi-model run).** The guide's fixture is built
  with the same writers a workflow uses, but it is not the output of an actual run. Producing
  genuine records requires invoking a real workflow (for example `aidw prompt`, `aidw
  implement`, `aidw review`), which invokes real Pi models, costs real spend and needs model
  credentials plus a prepared target repository (preflight report, roadmap task, git identity).
  A developer machine with those credentials and an authorised budget would exercise it; this
  guide deliberately prescribes no such command and records no such run.
- **The `runs summary` / `runs stats` actions against a production or shared state root.** All
  scenarios use a throwaway `AIDW_STATE_DIR`. A shared base is exercised only by someone with
  access to that host/account and a reason to read it; the guide does not, and reading it would
  not be a teardown-safe check.
- **A genuine two-process sync race with OS-level scheduling.** B7/B8 hold the lock with a
  deliberate `flock` helper, which reproduces the contention deterministically; a true
  simultaneous-build race on a slow filesystem is timing-dependent and is not reproducible on
  demand here. An environment with a large multi-repo state tree and concurrent workflows would
  exercise it.
- **Long-run staleness at real wall-clock scale** (an index older than a day's worth of runs
  across many repos). The guide ages `state.json` mtimes by one hour to cross the staleness
  boundary; the boundary rule is the same, but the volume effects are not exercised.
- **The parallel test suite's timing-sensitive cases** are recorded as passing in the build
  results (`3668 passed in 66.24s`); they are not re-run here, and no scenario above substitutes
  for them. A slower or more loaded machine may show different wall-clock behaviour in the
  lock-timeout scenario (the 30-second wait is the discriminator, not the exact duration).
- **No browser-only flow, deployed stack or paid service exists for this change**, so nothing
  in those categories is left uncovered — there is nothing to exercise, not merely something
  unexercised. Anything that would require credentials or spend is limited to the live-workflow
  bullet above.
