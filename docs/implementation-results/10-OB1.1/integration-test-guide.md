# Integration-test guide — 10-OB1.1: `classify_run`, outcome and reason

## 1. What this guide covers

This is a hand-run procedure for branch `10-OB1.1`, which adds `aidw/outcome.py` — the pure
`classify_run(state: RunState, *, lock_held: bool) -> Outcome` over the recorded run state — plus
`tests/test_outcome.py` and the §17 decision row Z87. It walks three surface groups: the
repository's existing tooling (`uv run --frozen pytest`, `aidw doctor`), the Python API the new
module exposes (imported directly, since no command calls it yet), and the existing
`aidw runs list`/`show` output that this branch deliberately leaves unchanged. The branch adds
no browser UI, no new CLI subcommand and no cloud-provider call; those absences are stated where
they belong rather than invented into scenarios. **Nothing in this document has been executed by
the toolkit**: every command below is for a human to run in their own checkout, and the only
results recorded so far are the ones in `build-results.md` beside this file.

## 2. Scenarios

### A. Existing repo tooling

#### A1. The task's own contract test

1. **Prerequisites** — a checkout of branch `10-OB1.1`; `uv` available; the lockfile synced from
   the toolkit root with `uv sync --frozen`; no network or credentials beyond that (the test
   synthesizes records and calls no Pi model).
2. **Command(s)** — from the toolkit root:

   ```bash
   uv run --frozen pytest tests/test_outcome.py
   ```

3. **Expected observable result** — `pytest` collects the 51 tests in `tests/test_outcome.py` and
   prints a summary of the form `51 passed in <N>s`, exit status `0`. (The build results record
   `51 passed in 0.79s` for gate `smoke`.)
4. **How to tell pass from fail** — pass is exit `0` **and** a summary line whose passed count is
   51 with no `failed`, `error`, `skipped` or `xfailed` term. A non-zero exit, any failing or
   erroring test, or a collected count other than 51 is a fail — a count below 51 means a case
   table lost rows, which is the regression these tests exist to catch.
5. **Cost, permission or destructive warning** — none for the command itself; it writes only
   pytest's own caches inside the repo.

#### A2. Full-suite regression

1. **Prerequisites** — as A1, plus roughly 70 seconds of wall clock (`addopts = "-q -n auto"`
   runs the suite in parallel).
2. **Command(s)** — from the toolkit root:

   ```bash
   uv run --frozen pytest
   ```

3. **Expected observable result** — a single summary line with no failures, exit status `0`. The
   build results record `3443 passed in 65.42s` for tree `10e740678470`; that count is a
   snapshot, not a contract.
4. **How to tell pass from fail** — pass is exit `0` with zero `failed`/`error` terms in the
   summary. The passed count may legitimately differ from 3443 if other work has landed on top;
   a difference in the count is not a failure, any failing or erroring test is.
5. **Cost, permission or destructive warning** — none; the suite builds temporary git repos under
   the system temp directory and `tests/conftest.py` guards the toolkit `runs/` tree against
   stray `*-pytest-*` directories.

#### A3. `aidw doctor` still reports the same shape

1. **Prerequisites** — as A1; the working tree may be dirty (the build results record the doctor
   warning "dirty working tree", which is expected on an uncommitted branch).
2. **Command(s)** — from the toolkit root:

   ```bash
   uv run --frozen aidw doctor
   ```

3. **Expected observable result** — a per-check report ending with a line of the form
   `26 checks: 0 failed, <N> warning(s)`. The build results record `26 checks: 0 failed, 2
   warning(s)` — dirty working tree and missing `.mcp.json`. It also prints a `state root:` line,
   which scenario B6 reuses.
4. **How to tell pass from fail** — pass is `0 failed` in the final tally and exit `0`. A failed
   check, or a check count other than 26, needs explaining before this branch is called
   integration-clean — the branch touches no stage id, config key, prompt or agent id, so doctor's
   check set is not expected to move.
5. **Cost, permission or destructive warning** — none; doctor is read-only.

### B. The Python API surface of `aidw/outcome.py`

No command calls `classify_run` on this branch (OB1.2 owns wiring it into `aidw runs list`/`show`
and the workflow final status line), so the callable surface is the module itself. Each scenario
below is a read-only in-process check: it imports the module, builds a `RunState` in memory and
classifies it. Values such as `agent="test"`/`model="test"` are placeholders the dataclasses
require, not real agent ids. The command form `uv run --frozen python -c "…"` is the form quoted
in `docs/faq/`, and each snippet is safe to run from the toolkit root.

#### B1. §3.2's worked tie: `gate-red` beats `no-output`

1. **Prerequisites** — as A1. No state tree, no run id, no fixture files.
2. **Command(s)** — from the toolkit root:

   ```bash
   uv run --frozen python -c "
   from aidw.outcome import classify_run
   from aidw.state import GateOutcome, RunState, StageRecord

   state = RunState(
       run_id=\"20261207T090000Z-10-OB1.1-implement\",
       workflow=\"implement\",
       created_at=\"2026-12-07T09:00:00Z\",
       repo_root=\".\",
       status=\"failed\",
       stages=[StageRecord(name=\"impliment-task\", agent=\"test\", model=\"test\",
                           status=\"succeeded\", exit_code=0, stop_reason=\"stop\")],
       gate_outcomes=[GateOutcome(key=\"suite\", command=[\"uv\", \"run\", \"--frozen\", \"pytest\"],
                                  tree=\"example\", status=\"failed\", stage=\"implement\",
                                  at=\"2026-12-07T09:00:00Z\", exit_code=1)],
   )
   print(classify_run(state, lock_held=False))
   "
   ```

3. **Expected observable result** — one line: `Outcome(outcome='failed', reason='gate-red')`.
   The stage has exit `0` and no `artifacts["out"]`, so a `no-output` predicate also matches;
   `gate-red` outranks it.
4. **How to tell pass from fail** — pass is exactly `reason='gate-red'`. If the line reads
   `reason='no-output'`, the precedence table has been reordered and this is a fail, not a
   stylistic difference.
5. **Cost, permission or destructive warning** — none; the record is in memory and nothing is
   written.

#### B2. `provider-error` reads the runner's folded message, not `errorMessage`

1. **Prerequisites** — as A1.
2. **Command(s)** — from the toolkit root:

   ```bash
   uv run --frozen python -c "
   from aidw.outcome import classify_run
   from aidw.state import RunState, StageRecord

   state = RunState(
       run_id=\"20261207T090000Z-10-OB1.1-implement\",
       workflow=\"implement\",
       created_at=\"2026-12-07T09:00:00Z\",
       repo_root=\".\",
       status=\"failed\",
       stages=[StageRecord(name=\"impliment-task\", agent=\"test\", model=\"test\",
                           status=\"failed\", exit_code=1, stop_reason=\"error\",
                           error=\"provider error: 402 insufficient credit\")],
   )
   print(classify_run(state, lock_held=False))
   "
   ```

3. **Expected observable result** — `Outcome(outcome='failed', reason='provider-error')`.
4. **How to tell pass from fail** — pass is `reason='provider-error'`. `reason='stage-error'`
   means the stage's `error` prefix or `stop_reason` is no longer read; a raised exception means a
   non-existent `errorMessage` field was reintroduced. Repeat once with `stop_reason="error"` and
   `error=None`: the reason must still be `provider-error`.
5. **Cost, permission or destructive warning** — none; this is a synthesized record, not a Pi
   call, so no provider spend.

#### B3. Status-keyed outcomes short-circuit

1. **Prerequisites** — as A1.
2. **Command(s)** — from the toolkit root:

   ```bash
   uv run --frozen python -c "
   from aidw.outcome import classify_run
   from aidw.state import RunState, StageRecord

   def state(status):
       return RunState(run_id=\"r\", workflow=\"implement\", created_at=\"2026-12-07T09:00:00Z\",
                       repo_root=\".\", status=status,
                       stages=[StageRecord(name=\"s\", agent=\"test\", model=\"test\",
                                           status=\"failed\", exit_code=1, stop_reason=\"error\")])

   print('running+lock :', classify_run(state(\"running\"), lock_held=True))
   print('running-lock :', classify_run(state(\"running\"), lock_held=False))
   print('aborted      :', classify_run(state(\"aborted\"), lock_held=False))
   print('succeeded    :', classify_run(state(\"succeeded\"), lock_held=False))
   "
   ```

3. **Expected observable result** — four lines, in order:
   `('running+lock :', Outcome(outcome='running', reason=None))`,
   `('running-lock :', Outcome(outcome='interrupted', reason='interrupted'))`,
   `('aborted      :', Outcome(outcome='aborted', reason='aborted'))`,
   `('succeeded    :', Outcome(outcome='succeeded', reason=None))`.
   Every one of these records carries a failed, `stop_reason="error"` stage, so any line showing
   `provider-error` proves a predicate was consulted before the status short-circuit.
4. **How to tell pass from fail** — pass is all four lines matching exactly, including
   `reason=None` (not `''`) for `running`/`succeeded`. Any reason on the `failed`-looking stage
   instead of `None`/`interrupted`/`aborted` is a fail.
5. **Cost, permission or destructive warning** — none.

#### B4. A Z18 classification stop is `("blocked", "unknown")`, not `human-denied`

1. **Prerequisites** — as A1.
2. **Command(s)** — from the toolkit root, run twice, changing `mechanism` between
   `"spec-gap"` and `"unclassified"`:

   ```bash
   uv run --frozen python -c "
   from aidw.outcome import classify_run
   from aidw.state import GateRecord, RunState

   state = RunState(
       run_id=\"20261207T071230Z-10-OB1.1-prompt\",
       workflow=\"prompt\",
       created_at=\"2026-12-07T07:12:30Z\",
       repo_root=\".\",
       status=\"blocked\",
       gates=[GateRecord(name=\"approve-task-prompt\", decision=\"denied\",
                         mechanism=\"spec-gap\", at=\"2026-12-07T07:20:00Z\")],
   )
   print(classify_run(state, lock_held=False))
   "
   ```

3. **Expected observable result** — `Outcome(outcome='blocked', reason='unknown')` for both
   mechanisms. For contrast, change `mechanism` to `"review-loop"`: the reason must become
   `review-blocked`, and to any other value (for example `"human"`): the reason must become
   `human-denied`.
4. **How to tell pass from fail** — pass is `unknown` for `spec-gap`/`unclassified` **and** the
   two contrast values landing on `review-blocked`/`human-denied`. `human-denied` on a Z18 stop is
   the exact regression Z86 settled, and is a fail.
5. **Cost, permission or destructive warning** — none.

#### B5. `Outcome` is frozen; classification is deterministic and mutates nothing

1. **Prerequisites** — as A1.
2. **Command(s)** — from the toolkit root:

   ```bash
   uv run --frozen python -c "
   import copy
   from dataclasses import FrozenInstanceError
   from aidw.outcome import classify_run
   from aidw.state import RunState, StageRecord

   state = RunState(run_id=\"r\", workflow=\"implement\", created_at=\"2026-12-07T09:00:00Z\",
                    repo_root=\".\", status=\"failed\",
                    stages=[StageRecord(name=\"s\", agent=\"test\", model=\"test\",
                                        status=\"failed\", exit_code=1, stop_reason=\"error\")],
                    pr={})
   before = copy.deepcopy(state)
   first = classify_run(state, lock_held=False)
   second = classify_run(state, lock_held=False)
   print('deterministic:', first == second, first)
   print('unmutated   :', state == before)
   try:
       first.reason = \"x\"
       print('frozen      : False (assignment succeeded)')
   except FrozenInstanceError:
       print('frozen      : True')
   "
   ```

3. **Expected observable result** — three lines:
   `deterministic: True Outcome(outcome='failed', reason='provider-error')`,
   `unmutated   : True`, `frozen      : True`.
4. **How to tell pass from fail** — pass is `True`/`True`/`True`. `frozen: False` means the
   dataclass lost `frozen=True`; `unmutated: False` means a predicate writes to the record.
5. **Cost, permission or destructive warning** — none.

#### B6. Classify a real recorded run, read-only

1. **Prerequisites** — A1, plus at least one recorded run under `<state root>/runs` (the id looks
   like `<utc-stamp>-<label>-<workflow>`). Locate the state root by running `uv run --frozen aidw
   doctor` (A3) and reading its `state root:` line, or `uv run --frozen aidw config`, which prints
   `state root: …`; the runs live in that directory's `runs/` child (`aidw/cli.py`).
2. **Command(s)** — from the toolkit root, listing runs and then classifying one by id:

   ```bash
   uv run --frozen aidw runs list
   uv run --frozen python -c "
   from pathlib import Path
   from aidw.outcome import classify_run
   from aidw.state import find_run

   runs_root = Path(\"<STATE_ROOT>/runs\")
   state = find_run(runs_root, \"<RUN_ID>\")
   print(state.status, classify_run(state, lock_held=False))
   "
   ```

   Substitute the printed state root and a run id from `runs list`. Pass `lock_held=False` for a
   finished run: whether a worktree lock is held is the caller's knowledge, deliberately not
   re-derived inside the classifier. Note that no command in the tree prints a classification yet,
   so comparing against a printed `outcome` is not possible — the printed `status` and the
   classifier's outcome are the only two values to compare.
3. **Expected observable result** — `runs list` prints one line per run of the form
   `<run id>  <workflow>  <status>  <branch>` (or `no runs`); the snippet prints the recorded
   status followed by an `Outcome(...)`. For a `succeeded` record: `succeeded
   Outcome(outcome='succeeded', reason=None)`. For a `failed` record the reason is one of
   `gate-red`, `provider-error`, `no-output`, `stage-error` or `unknown`.
4. **How to tell pass from fail** — pass is: the snippet exits `0` for a record the tree wrote;
   the printed `status` equals the outcome word for `succeeded`/`failed`/`blocked`/`aborted`; a
   `running` record with `lock_held=False` yields `interrupted`; `reason` is `None` only for
   `succeeded`/`running`; and the reason matches the record's evidence (a `gate_outcomes` entry
   with `status: failed` gives `gate-red`; `pr.test_verdict == "Fail"` gives `test-failed`; a
   denied `gates` entry with `mechanism: review-loop` gives `review-blocked`). An exception, a
   reason absent from the twelve-word vocabulary, or `preflight-refused` is a fail — that word is
   reserved and `classify_run` must never return it.
5. **Cost, permission or destructive warning** — none; `runs list`, `find_run` and `classify_run`
   are all read-only, and the classifier performs no I/O of its own. Do not point it at a run whose
   process is still alive with `lock_held=False` unless you intend the `interrupted` reading.

### C. Custom CLI / TUI commands

This branch adds **no** CLI or TUI command: OB1.2 owns `aidw runs list`/`show` printing
`outcome (reason)` and the workflow final status line. The only CLI scenario is therefore a
regression check that the existing output is unchanged.

#### C1. `aidw runs list`/`show` still prints the pre-OB1.2 output

1. **Prerequisites** — A1, plus at least one recorded run (as B6) for the `show` half; `list`
   alone works on an empty state root.
2. **Command(s)** — from the toolkit root:

   ```bash
   uv run --frozen aidw runs list
   uv run --frozen aidw runs show <RUN_ID>
   ```

   `<RUN_ID>` comes from `runs list`. `aidw runs show` takes exactly one positional run id; an
   unknown id prints `unknown run: <RUN_ID>` to stderr and exits non-zero.
3. **Expected observable result** — `list` prints `<run id>  <workflow>  <status>  <branch>` per
   run (or `no runs`). `show` prints `run:`, `workflow:`, `status:`, `branch:` lines, then one
   `  stage <name>: <status> (<agent>, <model>)` line per stage with optional indented `usage:`,
   `timing:`, `tools:`, `out:`, `error:` detail, then `  gate <name>: <decision> (<mechanism>)`
   and the verification-gate lines. **No** line contains an `outcome` word or a `(<reason>)`
   parenthetical.
4. **How to tell pass from fail** — pass is every expected line present, exit `0`, and zero
   occurrences of `outcome` in the output (`uv run --frozen aidw runs show <RUN_ID> | grep -c
   outcome` prints `0`). An `outcome`/`(reason)` line on this branch means OB1.2's presentation
   change was pulled into a task that explicitly excludes it. `unknown run:` with a non-zero exit
   is the documented refusal for a bad id, not a failure of this check.
5. **Cost, permission or destructive warning** — none; both commands read `state.json` and never
   write it.

### D. Browser UI flows

None. No changed file, build-results row or task-prompt statement in this branch points at a
browser surface — the phase's dashboard/TUI work is OB3–OB5 — so there is no browser scenario to
hand-run and none is invented here.

### E. External actions (cloud provider, deployment)

None on this branch. `classify_run` makes no provider call and no cloud resource is touched; the
one provider-adjacent reason (`provider-error`) is exercised only against a synthesized record in
B2, because causing a real provider failure would require a live Pi model call (see §4).

## 3. Teardown

- Nothing created by these scenarios needs deleting: A1–A3 and C1 are read-only over the repo and
  the run state, and B1–B5 build their `RunState` in memory inside a short-lived process.
- B6 and C1 read existing `state.json` files and must leave them byte-identical. If you want proof,
  record `git status` in the target repo and the mtime of the run's `state.json` before and after;
  any change is a bug in the read path, not something to clean up by hand.
- `uv sync --frozen` creates or refreshes `.venv/` in the toolkit root, which is a normal
  developer-environment artifact already covered by ignore rules — no action needed.
- No environment variables, branches, fixtures, deployed resources or credentials are created by
  this guide. If you created a scratch copy of a `state.json` to experiment with, delete that copy.

## 4. Could not be exercised in this environment

- **A live `provider-error` produced by the runner.** The classifier's predicate is exercised
  against a synthesized `StageRecord` (B2), but confirming that `aidw/runner.py` really folds a
  provider failure into `StageRecord.error` as `provider error: …` requires a real Pi model call
  that fails (bad credentials, exhausted credit, network fault). That needs Pi credentials and
  spends money, and `AGENTS.md` forbids a test invoking a real Pi model. A developer machine with
  Pi configured and a deliberately failing provider (or a revoked key) would exercise it.
- **A real Z18 classification stop end-to-end.** B4 reproduces the recorded shape by hand; driving
  the `prompt` workflow into a live classification stop needs a real model, a real task prompt and
  a live run (spend), so only the synthesized record is exercised here.
- **The `aborted` status as written by a workflow.** `aidw/state.py` defines `ABORTED`, but no
  workflow writes that status today (recorded in the build results' deviations), so no recorded
  run can carry it; B3's synthesized record is the only exercise. It becomes exercisable once a
  writer records `aborted`.
- **`preflight-refused`.** Reserved by decision Z85(b) and never returned: every preflight refusal
  exits before `create_run`, so no `RunState` exists to classify. There is nothing to exercise
  beyond B6's observation that no record yields it; exercising it would require recording
  refusals, which is not part of this task.
- **A user-visible downtime/regression surface.** There is none: no CLI, TUI, HTTP or cloud
  resource is added or changed, so there is no deployed stack, paid service or hardware to test
  against.

Nothing in the build results is marked `unverified`, so this guide carries no unverified row
forward. Two rows are marked "not applicable" there rather than unverified — lint and build, since
the repository configures neither (`AGENTS.md`; `docs/specs/07-quality.md` §15) — and this guide
likewise has no lint or build scenario for that reason.
