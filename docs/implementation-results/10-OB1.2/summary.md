# Summary — 10-OB1.2: The taxonomy on `aidw runs list`/`show` and the workflow final status line

Branch `10-OB1.2`. This narrative summarises what the branch's build results record; that
document — `build-results.md` beside it under `paths.implementation_results_dir` — remains the
evidence of record for every verification outcome cited here.

## 1. The problem it was solving

10-OB1.1 delivered the derived outcome taxonomy as a pure classifier, but nothing printed it.
Operators still read a bare `status` word from `aidw runs list` and `aidw runs show`, and each
`state.json`-writing workflow ended on its own ad-hoc `… complete` success line or its own stderr
failure and block lines. The build results frame the gap as "six bare `status` words and six
ad-hoc `… complete` lines", with no shared vocabulary on the surfaces people actually use.

That mattered for two reasons the recorded material names. First, the answer to "how did this run
end, and why" was only available to someone willing to reassemble it from several fields; the
classifier existed but had no consumer. Second, the rest of Phase 10 is built on those surfaces:
OB2's SQLite index and OB3–OB6's `runs summary|stats|failures` views need the same rendering, and
if `list`/`show`, the workflow exit line and the future views each formatted it themselves they
would drift. The task prompt states the contract accordingly — §3.3's "one vocabulary everywhere"
— and the build results record that this task is where that rule becomes visible output.

## 2. The core idea

The central decision, recorded as Z88 and implemented literally rather than re-decided: **one
formatter renders `outcome (reason)` for every surface**, and the rest of the design follows from
taking that seriously.

`aidw/report.py:outcome_line` prints the parenthetical exactly when `Outcome.reason` is not
`None`, so `succeeded` and `running` are bare while `aborted (aborted)` and
`interrupted (interrupted)` keep the redundant-looking parentheses. The build results explain the
trade-off: there is no "reason differs from outcome" exception because suppressing the
parenthetical for those two would hide a value the closed vocabulary deliberately carries. The
alternative — letting each surface decide when to elide — is exactly the drift the one-formatter
rule exists to prevent.

Two consequences shaped the rest of the work. The `running` versus `interrupted` split cannot be
read from the record, since both are `status == running` in `state.json`, so `list`/`show` had to
learn whether the worktree lock is live. Rather than calling `acquire`, which raises on a held
lock and takes one on a free lock, the branch adds a genuinely read-only
`aidw/lock.py:is_held` probe that opens the existing file without creating or truncating it and
makes one non-blocking `flock` attempt. And because each of the six workflows has several terminal
`return` paths, the final line is printed from the driver's post-lock `finally` off the state the
terminal `save(...)` wrote, so one call site cannot drift and a run that actually succeeded is not
misclassified as `interrupted (interrupted)`.

## 3. What was built, piece by piece

**The renderers, `aidw/report.py`.** `outcome_line(outcome)` is the single place a taxonomy string
becomes text, and `final_status_line(state)` wraps it as `status: <outcome> (<reason>)`, computed
with `classify_run(state, lock_held=False)` — a workflow's terminal write means its own run is no
longer live. The module docstring records the one-formatter rule so a later surface has a written
reason not to format inline.

**The read-only probe, `aidw/lock.py:is_held`.** This is the only genuinely new I/O in the
change. It answers `False` for an absent or unheld lock and `True` only when an exclusive lock is
actually held by someone else, and it leaves the original holder holding. The build results are
explicit that it never calls `acquire` and never creates or truncates a lock file, which is what
keeps `runs list`/`show` read-only as §2 and §6.5 require.

**The CLI, `aidw/cli.py`.** `runs list` and `runs show` replace the bare status word with
`outcome_line(classify_run(...))` through a small `_run_outcome` helper. The probe is called only
for `running` records; every other record classifies with `lock_held=False`, which no reason
predicate reads. A live run therefore prints `running` and a dead one
`interrupted (interrupted)`, matching what the taxonomy says rather than labelling every
`running` record in one direction.

**The six workflow call sites.** `prompt`, `implement`, `review`, `fix`, `approve` and `preflight`
each print `final_status_line(state)` on every terminal exit — success, failure and block alike —
after the terminal `save(...)`. The build results stress that the line is additive: the existing
`… complete` success lines and the `stage <name> failed:` / `blocked:` / `gate <GATE> denied …`
stderr lines are byte-identical, so no wording an operator or a script already parses moves. The
`--dry-run` path creates no `RunState` and keeps its existing line with no `status:` line added.

**The tests.** The pinned-string suites were re-baselined beside their unchanged pins: `test_cli.py`
and `test_runs.py` pin the new `list`/`show` wording and the live/dead `running` split from a real
lock; `test_lock.py` pins the probe's read-only contract, including that a foreign holder still
holds after the probe and that nothing is created or truncated; `test_report.py` pins every §3.3
table cell, `final_status_line` per terminal outcome, and a seeded no-mutation property; and each
workflow suite asserts its new `status:` line on success, failure and block exits while the old
`… complete` pin stays. Two structural pins moved with the new call site — `DRIVER_LINE_BUDGET`
80 → 85 and the review suite's inline driver budget 60 → 65 — both recorded in Z91. No stage id,
`when=` token, config key, prompt file, agent id, checker or CI gate moved.

**The traceability edit.** `docs/specs/08-decisions.md` §17 gains Z91, recording the implementation,
the three settled call-site/probe choices and the two re-baselined budgets.

## 4. What it deliberately did not do

- **No SQLite index.** OB2.1's `aidw/observability.py`, `sync`, `last_sync_at` and DB path are a
  separate task. The build results list them under "Explicit non-goals"; this change only adds
  printed strings plus the read-only probe.
- **No new query commands or flags.** OB3.1/OB3.2's `aidw runs summary|stats|failures|sync` and
  `--json` on `list`/`show` are not built here.
- **No chain-engine line.** `aidw/workflows/chain.py`, `ChainRecord` and `chain.json` are
  untouched: the chain writes `chain.json`, not a `RunState`, its output rows are pinned by Z67,
  and `classify_run` does not accept it. §3.3 fixes the final status line to the six
  `state.json`-writing workflows only.
- **No state change.** The bytes of `state.json` are unchanged, `SCHEMA_VERSION` stays 1, and no
  write path is added. The change is presentational, which is what keeps the classification a
  derived view rather than a recorded one.
- **No terminal status write for one known exit.** An I6 `pr`-stage failure in
  `aidw/workflows/implement.py:_phase_pr` records no terminal status, so it stays classified
  `interrupted (interrupted)`. The build results record this as a deferred state-writer fix in Z91
  rather than something a renderer special-cases — a guard against papering over a missing write
  with presentation logic.
- **No commit or PR.** Delivery belongs to the `/pr` stage; the build results record that none was
  opened at recording time.

## 5. Verification

The build results record every row against tree id `d2126458ded1`, gated through the run with the
scope `--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks`.

**What passed.** `uv sync --frozen` succeeded without touching `uv.lock`. `uv run --frozen aidw
doctor` passed 26 checks with 0 failures and 2 warnings. `uv run --frozen aidw agents validate
--strict` reported 12 agent configs with no errors or warnings, and `uv run --frozen aidw prompts
check` reported no errors or warnings for the resolved repo prompts. `git diff --check` and
`git diff --check main...HEAD` both exited 0 with no output. There is no lint and no build row:
the build results mark both **not applicable** rather than unverified, because this repository
configures no linter, formatter or type-checker (`AGENTS.md`; `docs/specs/07-quality.md` §15 makes
pytest the only verification) and `uv build` is not one of the repo's gate commands.

**What failed.** `uv run --frozen pytest` recorded `1 failed, 3475 passed in 60.47s (0:01:00)`.
The failure is `tests/test_design_doc.py::test_z87_decision_row_records_the_carve_out`, and the
build results do not fix it: they record it as **pre-existing on `main`**, byte-identical in both
that test and the §17 Z87 row, traced by commit `1b24aa8` to commit `9dc1965`'s merge resolution
dropping the original Z87 spec-gap row. Restoring it would require renumbering a decision id,
which the repo's conventions forbid inside another task, so the gate is recorded ❌ and left
untouched. That failure is also why the task-specific gates below are unverified rather than
passing.

**Amended after the merge with `main`.** The failure was `main`'s, and it is fixed: PR #273
restored the dropped §17 spec-gap row as **Z89**, added **Z90** (I6's PR postcondition) and
renamed the pin to `test_z89_decision_row_records_the_carve_out`. This branch merged `main`
and renumbered its own §17 row to **Z91**, and `uv run --frozen pytest` is now
`3478 passed in 72.78s` in the task worktree, so every task-specific assertion the build
results recorded as `unverified` is covered by that green run.

**What could not be run.** Four task-specific gates are recorded **`unverified`**, each for the
same stated reason: the recording stage did not run a separate subset, because the prompt forbids
re-running a subset for its own row, and the single full-suite invocation does not carry a
per-file count. Those rows are `tests/test_report.py`; `tests/test_lock.py`; `tests/test_cli.py`
plus `tests/test_runs.py`; and each workflow suite's new `status:` pins. The build results add that
the file-level assertions in `test_report.py` did not appear in the failure summary. The one
task-specific row that is established — "no `state.json`/lock write path and no schema change" —
is recorded as read from the change set (`git diff --stat`, `git status`), not from a gate, and the
build results say so.

Two further recorded observations should be carried forward unchanged. The failure row is a
pre-existing pin outside this change set, not evidence about the taxonomy; the build results
establish that separately from a gate, by comparing the branch to `main`. And the test count is
the full-suite total only: no per-file counts are claimed anywhere in the build results, so this
summary claims none either.
