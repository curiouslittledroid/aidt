# Integration Test Guide — 10-OB2.2: Provide the query functions

**Branch:** `10-OB2.2`
**Change under test:** the read side of `docs/specs/run-observability.md` §7.1 —
`summary`, `stats`, `failures` and `active` in `aidw/observability.py`, with their frozen
view dataclasses and deterministic `to_dict()` form.
**Evidence of record:** `build-results.md` beside this file, under
`paths.implementation_results_dir`. This repository declares no `paths.*` override for that
key, so the default `docs/implementation-results` applies (recorded gate outcomes were taken
against tree `5f6479c0d7eb`).

## 1. What this guide covers

This is a hand-run procedure. Nothing in it has been executed by the toolkit: every command
below is for you to run in your own checkout, with your own environment, and every outcome
quoted as "recorded" is taken from `build-results.md` rather than observed here. It walks
three surfaces, which are the only ones any changed file, build-results row or task-prompt
statement points at: this repository's own verification tooling (`uv sync --frozen`,
`pytest`, `aidw doctor`, `aidw prompts check`, `aidw agents validate`), the Python library API
the four functions expose over a caller-owned `sqlite3.Connection`, and the two spec status
lines the branch repaired. The branch adds **no CLI subcommand**, **no TUI screen**, **no HTTP
route** and **no `--json` flag** — OB3.1, OB3.2, OB4.1 and OB5.1 are explicit non-goals in the
task prompt — so there are no browser-UI or cloud-provider scenarios, a fact recorded as such
in §2c and §2d.

## 2. Scenarios

### 2a. This repository's own tooling

#### Scenario T1 — The query-view test file

**Prerequisites.** A checkout of branch `10-OB2.2`; `uv` installed; `uv sync --frozen` already
run in this working tree (recorded: `Checked 19 packages in 1ms`, exit 0, lockfile unchanged).
No credentials, no model call, no network: the file is a filesystem-and-SQLite contract test
(`docs/specs/run-observability.md` §12, `docs/specs/07-quality.md` §15).

**Command(s) or steps.**

```bash
uv run --frozen pytest tests/test_observability.py
```

**Expected observable result.** **Recorded:** 55 tests, `55 passed` in `1.41s`, exit 0. (The
build results cite this from gate `smoke` on tree `5f6479c0d7eb`, stage `update-traceability`,
`2026-12-10T00:26:02Z`.)

Among the 55, the ones that matter most for this change are
`test_the_views_only_select_and_write_nothing` (purity, proven with an `sqlite3` authorizer
plus whole-tree, table-dump and file-set snapshots),
`test_each_query_returns_one_frozen_view_dataclass`,
`test_the_views_are_frozen_and_their_dict_form_is_deterministic`,
`test_summary_answers_today_and_the_seven_day_window`,
`test_failures_are_the_reason_carrying_outcomes_grouped_by_reason`,
`test_failures_names_the_single_failing_gate_or_stage`,
`test_stats_since_and_until_are_inclusive_utc_day_bounds`,
`test_every_view_is_deterministic_and_ordered` and
`test_stats_preserves_the_sql_sum_precision_for_model_costs`.

**How to tell pass from fail.** Pass is `55 passed` with exit 0 and no failure summary. Any
failing node id is a deviation from the recording and names the contract that broke — for
example `test_the_views_only_select_and_write_nothing` failing means a view wrote or opened
something, and `test_stats_preserves_the_sql_sum_precision_for_model_costs` failing means a
new rounding appeared in `stats`'s model grouping. A change to the collected count (not 55)
means the file itself differs from the recorded tree.

One piece of history is worth knowing when you read a red result here: an earlier recording of
this branch was red on `test_stats_preserves_the_sql_sum_precision_for_model_costs` against
tree `3e1f616628a2`, because `stats()` rounded the model-grouped `cost_usd` to six decimals.
The build results record that the rounding was removed and the gate re-bought for tree
`5f6479c0d7eb`; no result in the current record is carried over from the earlier run. A red
run today is therefore a new failure, not the old one.

**Cost, permission or destructive warning.** none — the tests write only under pytest's
temporary directories.

#### Scenario T2 — Full suite, install and the repository gates

**Prerequisites.** As T1. For `aidw doctor`, a dirty working tree is expected on a branch with
uncommitted changes and is reported as a warning, not a failure.

**Command(s) or steps.**

```bash
uv sync --frozen
uv run --frozen pytest
uv run --frozen aidw doctor
uv run --frozen aidw prompts check
uv run --frozen aidw agents validate --strict
git diff --check
```

To record the suite as a gate instead of paying for it twice, `AGENTS.md` prescribes:

```bash
uv run --frozen aidw gate run suite -- uv run --frozen pytest
```

**Expected observable result** — all of these are **recorded** outcomes:

| Command | Recorded result |
|---|---|
| `uv sync --frozen` | ✅ `Checked 19 packages in 1ms`, exit 0, lockfile unchanged |
| `uv run --frozen pytest` | ✅ `3629 passed` in `71.75s` |
| `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)`, exit 0 (warnings: dirty working tree, missing `.mcp.json`) |
| `uv run --frozen aidw prompts check` | ✅ toolkit defaults and resolved repo prompts both `0 error(s), 0 warning(s)` |
| `uv run --frozen aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)`, exit 0 |
| `git diff --check` | ✅ no output, exit 0 |

**How to tell pass from fail.** Each command is discriminated by exit status and its own
count: the suite by `3629 passed` (any `failed`/`error` line is a failure), `doctor` by
`0 failed`, `prompts check` and `agents validate` by `0 error(s)` and `0 warning(s)`. Silence
from `git diff --check` is a pass; any output names the offending line.

**The `doctor` warning count depends on the tree, and only `0 failed` is a pass.** The
recorded `2 warning(s)` is the *dirty-working-tree* state the prerequisites describe. A
checkout whose changes are all committed drops that warning, so the same command then prints
`26 checks: 0 failed, 1 warning(s)` with `missing .mcp.json` the only one. Both are green;
neither is a deviation, and a third warning — or any `failed` — is not.

**Cost, permission or destructive warning.** none. `aidw gate run` writes run state under the
toolkit's `runs/` tree, which `AGENTS.md` records as machine-local and never committed.

#### Scenario T3 — The two repaired spec status lines

**Prerequisites.** Branch checkout only.

**Command(s) or steps.**

```bash
grep -n "In progress — taxonomy and derived index implemented" docs/specs/07-quality.md
grep -n "Partially implemented" docs/specs/run-observability.md
git diff --stat docs/specs/
```

**Expected observable result.** One match in `docs/specs/07-quality.md` — §16's run
observability state cell, which the branch changed from "Planned — nothing implemented" to
"In progress — taxonomy and derived index implemented (Phase 10 OB1–OB2); views pending" — and
one in `docs/specs/run-observability.md` — the status header, now "**Partially implemented.** The
taxonomy (§3) and the derived index (§4–§5, §8–§9) shipped in Phase 10 OB1–OB2; the surfaces
(§6) are pending." `git diff --stat docs/specs/` reports three files: 1 changed line in
`docs/specs/07-quality.md`, 2 in `docs/specs/run-observability.md` (the status header is the
one paragraph, wrapped over the same sentences) and 1 in `docs/specs/08-decisions.md` (the Z105
*Implemented* appendix).

**How to tell pass from fail.** Pass means both new wordings are present **and** each of the
two status documents changed only its status line — no stage table, no §7 table, no other
paragraph. Any further line moving in `docs/specs/07-quality.md` or
`docs/specs/run-observability.md` fails requirement 8, which fixes "one line each; nothing else
in either document moves".

**Cost, permission or destructive warning.** none.

#### Scenario T4 — The documentation guard tests

**Prerequisites.** As T1. These are drift checks over `docs/specs/` (`AGENTS.md`, "Where truth
lives").

**Command(s) or steps.**

```bash
uv run --frozen pytest tests/test_design_doc.py tests/test_workflow_stages_doc.py tests/test_target_repo_config_doc.py tests/test_specs_layout.py tests/test_specs.py
```

**Expected observable result.** **Recorded:** `153 passed` in `1.16s`, exit 0 (gate
`traceability-doc-guard`, tree `5f6479c0d7eb`, `2026-12-10T00:26:00Z`).

**How to tell pass from fail.** 153 collected, 153 passed. A failure names the drift — most
plausibly the two edited status lines or the Z105 row, which the guards read.

**Cost, permission or destructive warning.** none.

### 2b. The library read API (`aidw/observability.py`)

These four functions take a caller-owned `sqlite3.Connection` and only SELECT (Z105(a)). The
caller owns `aidw.observability.open_db` — a write path that mkdirs, creates the schema and
replaces a corrupt file whole — and `aidw.observability.sync`, the only writer. Each scenario
is a throwaway heredoc through `uv run --frozen python -`; none of them adds a file to the
tree, and each seeds its own temporary state tree so it can be run on its own.

The seeded layout is `<base>/<repo-slug>/runs/<run-id>/state.json`, with the bytes
`RunState.to_dict()` produces — the tree `docs/specs/05-run-state.md` §9.1 fixes and `sync`
walks. `base` is the **whole-root** directory (`WorkspacePaths.state_root.parent`), not the
per-repo one (Z92(b)).

#### Scenario L1 — Aggregation, the failures predicate and the seven-day window

**Prerequisites.** `uv sync --frozen` already run. A writable temp directory (`tempfile`
supplies one). No credentials, no model, no network.

**Command(s) or steps.**

```bash
uv run --frozen python - <<'PY'
import json, tempfile
from datetime import date
from pathlib import Path

from aidw import observability as obs
from aidw.state import BLOCKED, FAILED, GATE_FAILED, SUCCEEDED, GateOutcome, RunState, StageRecord

base = Path(tempfile.mkdtemp(prefix="ob22-guide-")) / "state"
MODEL = "anthropic/claude-opus-4"

def seed(slug, run_id, created_at, status, gate=None):
    directory = base / slug / "runs" / run_id
    directory.mkdir(parents=True, exist_ok=True)
    record = RunState(
        run_id=run_id,
        workflow="implement",
        created_at=created_at,
        repo_root="/tmp/acme-aidt",
        status=status,
        stages=[StageRecord(
            name="I1", agent="implementer", model=MODEL,
            status=FAILED if gate else SUCCEEDED,
            duration_seconds=10.0, cost_usd=0.25,
            usage={"input_tokens": 100, "output_tokens": 200,
                   "total_tokens": 300, "cost_usd": 0.25},
        )],
        gate_outcomes=[] if gate is None else [gate],
    )
    (directory / "state.json").write_text(json.dumps(record.to_dict(), indent=2), encoding="utf-8")

def red_gate(at):
    return GateOutcome(
        key="test", command=["uv", "run", "--frozen", "pytest"], tree="deadbeef",
        status=GATE_FAILED, stage="I1", at=at, exit_code=1, summary="1 failed",
    )

# today-6 (2026-12-03) and today-7 (2026-12-02) relative to the injected day 2026-12-09.
seed("acme-aidt", "20261209T090000Z-10-OB2.2-implement", "2026-12-09T09:00:00Z", SUCCEEDED)
seed("acme-aidt", "20261203T090000Z-10-OB2.2-implement", "2026-12-03T09:00:00Z", BLOCKED, red_gate("2026-12-03T09:10:00Z"))
seed("acme-aidt", "20261202T090000Z-10-OB2.2-implement", "2026-12-02T09:00:00Z", BLOCKED, red_gate("2026-12-02T09:10:00Z"))

print("sync:", obs.sync(base))
conn = obs.open_db(base)
try:
    for name, view in (
        ("summary", obs.summary(conn, today=date(2026, 12, 9))),
        ("stats", obs.stats(conn)),
        ("failures", obs.failures(conn)),
        ("active", obs.active(conn)),
    ):
        print(f"--- {name} ---")
        print(json.dumps(view.to_dict(), indent=2, sort_keys=True))
finally:
    conn.close()

print("base:", base)
PY
```

**Expected observable result.** Deterministic for this seed:

- `summary` with `today = 2026-12-09`: `"today": "2026-12-09"`; `outcome_counts` is exactly
  `[{"outcome": "succeeded", "count": 1}]`; `cost_usd_today` is `0.25`; `active_runs` is
  empty; `recent_failures` holds **one** row — the `2026-12-03` run — with
  `"outcome": "blocked"`, `"reason": "gate-red"` and
  `"detail": {"source": "gate", "name": "test", "status": "failed"}`. The `2026-12-02` run
  lies outside `[today - 6, today]` and must not appear there.
- `stats.by_day` keys ascend as `["2026-12-02", "2026-12-03", "2026-12-09"]`, each
  `cost_usd: 0.25`, `total_tokens: 300`, `duration_seconds: 10.0`. `by_model` has one group
  (`anthropic/claude-opus-4`: `0.75` / `900` / `30.0`) and `by_workflow` one
  (`implement`: `0.75` / `900` / `30.0`). Those token counts are the stage record's
  `usage["total_tokens"]` counter, which is why the seed carries it: `sync` sums that one
  counter and never adds `input_tokens` to `output_tokens` (`run-observability.md` §4.1, "the
  sum of the run's stage `usage` counters named `total_tokens`"). A record seeded without
  that key indexes `total_tokens: 0` in every group — the correct answer for that record,
  not a `stats` fault.
- `failures` with no filters has exactly one group, reason `gate-red`, holding **both** blocked
  runs newest-first (`2026-12-03` before `2026-12-02`). Neither the `succeeded` run nor any
  `running` row appears.
- `active` is `{"runs": []}` — no seeded run has `is_active = 1`.
- The last line prints the temporary `base`; you need it for the teardown, not for later
  scenarios.

**How to tell pass from fail.** Fail if the `2026-12-02` row appears in
`summary.recent_failures` (window too wide) or the `2026-12-03` row is missing (too narrow);
if a `succeeded` or `running` run appears anywhere in `failures` (predicate too wide); if any
group order is not ascending in `stats` or not newest-first in `failures`; or if a `detail`
names the stage `I1` instead of the gate `test` (a red gate must outrank a failing stage,
§3.2's rank-1 `gate-red` rationale, Z105(e)).

**Cost, permission or destructive warning.** none — only a temp directory is written. The
`repo_root` in the seed is a placeholder path that no run probes, because no seeded run has
`status = running` (the lock probe only runs for those, §8).

#### Scenario L2 — The model grouping returns the SQL sum, unrounded

**Prerequisites.** As L1. This scenario exists because requirement 4 and §7 pin
`SUM(stages.cost_usd)`, and the recorded test that proves it
(`test_stats_preserves_the_sql_sum_precision_for_model_costs`) uses sub-microdollar numbers a
normal aggregate would mask.

**Command(s) or steps.**

```bash
uv run --frozen python - <<'PY'
import json, tempfile
from pathlib import Path

from aidw import observability as obs
from aidw.state import SUCCEEDED, RunState, StageRecord

base = Path(tempfile.mkdtemp(prefix="ob22-guide-")) / "state"
MODEL = "anthropic/claude-opus-4"
run_id = "20261209T090000Z-10-OB2.2-implement"
directory = base / "acme-aidt" / "runs" / run_id
directory.mkdir(parents=True, exist_ok=True)

# Five stages at 0.0000003 each: 5 * 3e-07 = 1.5e-06. Six-decimal rounding would print 2e-06.
record = RunState(
    run_id=run_id,
    workflow="implement",
    created_at="2026-12-09T09:00:00Z",
    repo_root="/tmp/acme-aidt",
    status=SUCCEEDED,
    stages=[
        StageRecord(name=f"S{index}", agent="implementer", model=MODEL,
                    status=SUCCEEDED, cost_usd=0.0000003)
        for index in range(1, 6)
    ],
)
(directory / "state.json").write_text(json.dumps(record.to_dict(), indent=2), encoding="utf-8")

print("sync:", obs.sync(base))
conn = obs.open_db(base)
try:
    sql_sum = conn.execute("SELECT SUM(cost_usd) FROM stages").fetchone()[0]
    group = {g.key: g for g in obs.stats(conn).by_model}[MODEL]
    print("SQL SUM(stages.cost_usd):", repr(sql_sum))
    print("stats by_model cost_usd :", repr(group.cost_usd))
    print("stored runs.cost_usd    :", repr(conn.execute("SELECT cost_usd FROM runs").fetchone()[0]))
finally:
    conn.close()
PY
```

**Expected observable result.** `SQL SUM(stages.cost_usd): 1.5e-06` and
`stats by_model cost_usd : 1.5e-06` — the two values must be equal. `stored runs.cost_usd` is
`2e-06`, because a run's persisted total is a separately derived six-decimal value
(`RunState.totals()`); that difference is expected and is exactly why the view must not copy
it.

**How to tell pass from fail.** Compare the first two printed numbers: `stats` returning
`2e-06`, or any value other than the SQL sum, means a presentation rounding has reappeared in
`_stat_groups`. Reading the third line as if it should match the second is a misreading — the
view is stage-scoped, the stored total is run-scoped.

**Cost, permission or destructive warning.** none — temporary directory only.

#### Scenario L3 — Filters, inclusive day bounds and the malformed-bound refusal

**Prerequisites.** As L1.

**Command(s) or steps.**

```bash
uv run --frozen python - <<'PY'
import json, tempfile
from pathlib import Path

from aidw import observability as obs
from aidw.state import BLOCKED, FAILED, GATE_FAILED, SUCCEEDED, GateOutcome, RunState, StageRecord

base = Path(tempfile.mkdtemp(prefix="ob22-guide-")) / "state"
MODEL = "anthropic/claude-opus-4"

def seed(slug, run_id, created_at, status, gate=None):
    directory = base / slug / "runs" / run_id
    directory.mkdir(parents=True, exist_ok=True)
    record = RunState(
        run_id=run_id, workflow="implement", created_at=created_at,
        repo_root="/tmp/acme-aidt",
        status=status,
        stages=[StageRecord(
            name="I1", agent="implementer", model=MODEL,
            status=FAILED if gate else SUCCEEDED,
            duration_seconds=10.0, cost_usd=0.25,
            usage={"input_tokens": 100, "output_tokens": 200, "cost_usd": 0.25},
        )],
        gate_outcomes=[] if gate is None else [gate],
    )
    (directory / "state.json").write_text(json.dumps(record.to_dict(), indent=2), encoding="utf-8")

def red_gate(at):
    return GateOutcome(key="test", command=["uv", "run", "--frozen", "pytest"], tree="deadbeef",
                       status=GATE_FAILED, stage="I1", at=at, exit_code=1, summary="1 failed")

seed("acme-aidt", "20261209T090000Z-10-OB2.2-implement", "2026-12-09T09:00:00Z", SUCCEEDED)
seed("acme-aidt", "20261203T090000Z-10-OB2.2-implement", "2026-12-03T09:00:00Z", BLOCKED, red_gate("2026-12-03T09:10:00Z"))
seed("acme-aidt", "20261202T090000Z-10-OB2.2-implement", "2026-12-02T09:00:00Z", BLOCKED, red_gate("2026-12-02T09:10:00Z"))
obs.sync(base)

conn = obs.open_db(base)
try:
    print("until 2026-12-03 :", [g.key for g in obs.stats(conn, until="2026-12-03").by_day])
    print("since 2026-12-09 :", [g.key for g in obs.stats(conn, since="2026-12-09").by_day])
    print("repo acme-aidt   :", [g.key for g in obs.stats(conn, repo="acme-aidt").by_day])
    print("failures gate-red:", [(r.run_id, r.reason, r.detail.name if r.detail else None)
                                 for g in obs.failures(conn, reason="gate-red").groups for r in g.runs])
    print("failures other   :", obs.failures(conn, repo="acme-other").to_dict())
    for call in (
        lambda: obs.stats(conn, since="2026-13-01"),
        lambda: obs.failures(conn, until="not-a-date"),
    ):
        try:
            call()
            print("NO ERROR RAISED")
        except ValueError as error:
            print("ValueError:", error)
finally:
    conn.close()
PY
```

**Expected observable result.**

- `until 2026-12-03` → `['2026-12-02', '2026-12-03']`: the bound is inclusive, so the whole
  `until` day is included.
- `since 2026-12-09` → `['2026-12-09']`.
- `repo acme-aidt` → all three days; every seeded run is that slug.
- `failures gate-red` → the two blocked runs, newest first, each with reason `gate-red` and
  detail name `test`.
- `failures other` → `{'groups': []}`.
- The two malformed calls each print a `ValueError` whose message names the offending
  parameter (`since must be an ISO-8601 UTC calendar date (YYYY-MM-DD)`, and the `until`
  equivalent), and `NO ERROR RAISED` is never printed.

**How to tell pass from fail.** Fail if `until 2026-12-03` omits that day (a half-open bound),
if `since 2026-12-09` returns more than one day, if a malformed bound silently returns empty
groups instead of raising, or if a filter returns rows for the absent repo `acme-other`.

**Cost, permission or destructive warning.** none — temporary directory only.

#### Scenario L4 — Purity against a real workspace index

**Prerequisites.** A machine with a resolved workspace for this repository — the whole-root
base is `WorkspacePaths.resolve(TargetRepo.resolve(...)).state_root.parent`. If no workflow has
ever run here, the index is empty; the assertions below still hold, only the printed counts are
zero. The one write is `sync`'s own (`observability.db`, a rebuildable cache —
`docs/specs/run-observability.md` §4, Z84(b)).

**Known blocker on a populated root (not this branch's).** `sync` cannot index a history that
contains a multi-command gate group — several `gate_outcomes` sharing one `(key, tree, at)`,
which the `pr` stage's `lint` gate produces (`aidw doctor`, `aidw agents validate --strict`,
`aidw prompts check`; two land in the same second). Such a run raises
`sqlite3.IntegrityError` on the index's primary key, the whole transaction rolls back and the
cache stays empty, so this scenario cannot run at all. That is a **pre-existing index defect**
from OB2.1, tracked as roadmap task `OB2.1a`, and nothing in this branch touches it — see that
entry before reading a failure here as a regression. On a root with no such group the scenario
runs as written.

**Command(s) or steps.**

```bash
uv run --frozen python - <<'PY'
import hashlib
from pathlib import Path

from aidw import observability as obs
from aidw.paths import TargetRepo, WorkspacePaths

base = WorkspacePaths.resolve(TargetRepo.resolve(Path.cwd())).state_root.parent
print("whole-root base:", base)

def state_digests():
    return {
        str(path.relative_to(base)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(base.rglob("state.json"))
    }

def table_dumps(conn):
    dumps = {}
    for table in ("repos", "runs", "stages", "gate_outcomes", "meta"):
        rows = [tuple(row) for row in conn.execute(f"SELECT * FROM {table}")]
        dumps[table] = sorted(rows, key=repr)
    return dumps

print("sync:", obs.sync(base))
conn = obs.open_db(base)
try:
    before_states, before_tables = state_digests(), table_dumps(conn)
    views = {
        "summary": obs.summary(conn).to_dict(),
        "stats": obs.stats(conn).to_dict(),
        "failures": obs.failures(conn).to_dict(),
        "active": obs.active(conn).to_dict(),
    }
    after_states, after_tables = state_digests(), table_dumps(conn)
finally:
    conn.close()

print("state.json bytes unchanged:", before_states == after_states)
print("table rows unchanged    :", before_tables == after_tables)
print("runs indexed            :", len(before_tables["runs"]))
print("today                   :", views["summary"]["today"])
print("active runs             :", len(views["summary"]["active_runs"]))
print("failure reasons         :", [group["reason"] for group in views["failures"]["groups"]])
print("by_day keys             :", [group["key"] for group in views["stats"]["by_day"]])
PY
```

**Expected observable result.** `sync` prints a `SyncResult`; then
`state.json bytes unchanged: True` and `table rows unchanged: True`. The four views print
against whatever history the machine holds: `today` is **today's UTC date** (`summary`
defaults to `datetime.now(timezone.utc).date()`, never the local date), `by_day keys` are
ascending ISO dates, and `failure reasons` contains only words from the reason-carrying set —
never a live `running` run and never a `succeeded` one.

**How to tell pass from fail.** Fail if either `unchanged` line prints `False`: a view that
wrote would have mutated `state.json` (never allowed — `sync` is the only writer) or a table
(Z105(a)). Be precise about what this proves: a file-and-table snapshot detects writes, but it
is not the same instrument as the `sqlite3` authorizer assertion recorded for T1, so `True`
here is supporting evidence, not a substitute. Opening a WAL database may create or grow
`observability.db-wal`/`-shm` beside it; those are SQLite's files, not the views', and this
scenario deliberately does not count them.

**Cost, permission or destructive warning.** Writes only `observability.db` and its
`-wal`/`-shm`/`.lock` siblings under the state root; `sync` is idempotent and the file is a
rebuildable cache. No `state.json` byte and no git state is touched. No credentials, no spend.

#### Scenario L5 — The frozen containers and the deterministic dict form

**Prerequisites.** As L1 (an empty index suffices — the containers exist either way).

**Command(s) or steps.**

```bash
uv run --frozen python - <<'PY'
import tempfile
from dataclasses import FrozenInstanceError
from pathlib import Path

from aidw import observability as obs

base = Path(tempfile.mkdtemp(prefix="ob22-guide-")) / "state"
obs.sync(base)  # an empty index: the schema, no rows

conn = obs.open_db(base)
try:
    view = obs.stats(conn)
    print("to_dict repeatable:", view.to_dict() == obs.stats(conn).to_dict())
    for attribute in ("by_day", "by_model", "by_workflow"):
        try:
            setattr(view, attribute, ())
            print("SETTABLE:", attribute)
        except FrozenInstanceError:
            print("frozen as recorded:", attribute)
    print("stats dict keys  :", sorted(view.to_dict()))
    print("active dict keys :", sorted(obs.active(conn).to_dict()))
    print("summary dict keys:", sorted(obs.summary(conn).to_dict()))
    print("failures keys    :", sorted(obs.failures(conn).to_dict()))
finally:
    conn.close()
PY
```

**Expected observable result.** `to_dict repeatable: True`; three `frozen as recorded:` lines
and no `SETTABLE:` line. The key sets are `stats` →
`['by_day', 'by_model', 'by_workflow']`, `active` → `['runs']`, `summary` →
`['active_runs', 'cost_usd_today', 'outcome_counts', 'recent_failures', 'today']`,
`failures` → `['groups']`.

**How to tell pass from fail.** Any `SETTABLE:` line, a non-repeatable `to_dict()`, or a
top-level key set that differs from the four above is a failure: the one-frozen-container-per
-view rule and the fixed-key dict form are the pinned contract (Z105(b)), and the view names
are the ones the build results list under *Files Changed*.

**Cost, permission or destructive warning.** none.

### 2c. Browser UI flows

**None.** No changed file, no build-results row and no task-prompt statement points at a
browser surface. The task prompt's explicit non-goals exclude the TUI (OB4.1, `textual` extra)
and the HTTP view (OB5.1), the diff contains only `aidw/observability.py`,
`tests/test_observability.py` and three spec documents, and no dependency moved. There is no
scenario to run here, and writing one would describe a surface this branch does not have.

### 2d. External actions (cloud providers)

**None.** No changed file or recorded row calls a cloud provider; no credential, endpoint,
bucket, role or ARN is introduced. "Add no dependency" is an explicit non-goal in the task
prompt, and `docs/specs/run-observability.md`'s design is a local SQLite cache over local
`state.json` files. Do not run any cloud command for this branch.

Two further rows have nothing to exercise, and the build results mark both **unverified**:

- **Build** (`uv build`, the template's example command) — this repository
  configures no build step (`AGENTS.md`, "Gates — run exactly these, and only these") and CI
  builds nothing, so no build was run rather than an invented one.
- **Lint** — no linter, formatter or type-checker is configured (`AGENTS.md`;
  `docs/specs/07-quality.md` §15).

Both stay unverified in this guide; it does not substitute a plausible command for either.

## 3. Teardown

- **Temporary seeded trees (L1, L2, L3, L5).** Each heredoc created a directory under the OS
  temp directory named `ob22-guide-*`. List them first, confirm they are yours, then remove:

  ```bash
  ls -d "${TMPDIR:-/tmp}"/ob22-guide-* 2>/dev/null
  rm -rf "${TMPDIR:-/tmp}"/ob22-guide-*
  ```

- **The rebuildable index (L4).** `obs.sync` created or updated `<state root>/observability.db`
  in your real workspace state root, with `observability.db.lock` and possibly
  `observability.db-wal`/`-shm` beside it. Deleting `observability.db` is always safe (Z84(b):
  `sync` rebuilds it); if the file did not exist before L4 and you want the machine as you
  found it, remove the `.db`, `-wal` and `-shm` files. Delete nothing else in that directory —
  the `<repo-slug>/` children are real run state.
- **`aidw gate run` (T2, optional).** It writes a run directory under the toolkit's `runs/`
  tree. That tree is machine-local and never committed (`AGENTS.md`); remove the gate run you
  created there if you do not want it kept.
- **Repository state.** No scenario creates a branch, tag, worktree, commit, fixture inside the
  tree, environment variable or deployed resource, and none pushes or opens a pull request. If
  you created a branch or worktree by hand to run this procedure, remove it yourself — this
  guide does not ask you to create one.
- **Environment variables.** None are required or set anywhere in this guide; in particular
  `AIDW_STATE_DIR` is never set, so L4 resolves whatever your environment already gives it.

## 4. Could not be exercised in this environment

- **The *Build* row stays `unverified`.** No build command is configured in this repository and
  CI builds none, so there is nothing to run; the build results refuse to invent one. A
  repository that configured a build gate would exercise it.
- **The *Lint* row stays `unverified`.** No linter, formatter or type-checker is configured
  (`docs/specs/07-quality.md` §15). Nothing to run here; a repository with a lint gate would.
- **Every consumer of these four functions is out of scope and therefore untestable end to
  end.** There is no `aidw runs summary|stats|failures|sync` subcommand, no `--json` flag, no
  TUI screen and no HTTP endpoint on this branch — OB3.1, OB3.2, OB4.1 and OB5.1 are explicit
  non-goals in the task prompt. Only a Python caller can exercise the read API today, which is
  what L1–L5 do. The CLI path would be exercised by OB3.1/OB3.2's own guide in a terminal, the
  TUI path by OB4.1's in a `textual`-capable Python environment, and the HTTP path by OB5.1's
  against a locally served endpoint.
- **No live model run is exercised anywhere here, by design.** The recorded evidence is
  credential-free — no Pi model, no workflow run, no `gh` call — and every scenario above works
  on hand-seeded or already-recorded state. Confirming the views against a *freshly produced*
  run (an `aidw implement` writing its own `state.json`, then `sync`, then the four views)
  needs a Pi model and API credentials, which this environment cannot provide; it also costs
  model spend, so it is not something this guide should trigger.
- **No browser-only, deployed-stack or production-account flow applies.** The change has no
  HTTP surface, no UI and no cloud resource, so there is no environment in which such a flow
  could be exercised for this branch — not a gap in coverage but an absence of the surface.
- **The superseded red recording is not reproducible.** The earlier run against tree
  `3e1f616628a2` (`1 failed, 3628 passed`, the six-decimal `stats` rounding) is history: the
  build results record the rounding removed and the gate re-bought for tree `5f6479c0d7eb`, and
  no result was carried over. Re-observing that failure would mean checking out a tree that is
  no longer under test; this guide does not ask you to.
