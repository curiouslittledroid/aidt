# Summary — 10-OB1.1: `classify_run`, a derived and deterministic outcome-and-reason classifier

Branch `10-OB1.1`. This narrative summarises what the branch's build results record; that
document — `build-results.md` beside it under `paths.implementation_results_dir` — remains the
evidence of record for every verification outcome cited here.

## 1. The problem it was solving

Before this change, the answer to "how did this run end, and why" existed but was never stated
anywhere in one place. The build results describe the answer as spread across `status`, each
stage's `stop_reason`/`exit_code`/`error`, the prompt author's `blocked:` line, the review
loop's verdict and the recorded gate outcomes, leaving the human to assemble the diagnosis from
several fields. The task prompt frames the same gap from the other side: `/runs list` and
`/runs show` could name a bare `status` word, but not a reason, and no shared vocabulary existed
for the presentation layer that phase 10 is building.

That mattered because everything in Phase 10 reads this answer. OB1.2's `runs list`/`show` and
the workflows' final status line, OB2's SQLite index and OB3–OB6's views all need the same
"outcome plus reason" pair, and if each surface derived it independently they would drift. The
task prompt states the module's job accordingly: one pure function that every later surface
calls, so a run is described with one vocabulary everywhere.

## 2. The core idea

The central decision: `classify_run(state, *, lock_held) -> Outcome` is a **pure, derived**
function over the recorded `RunState`, and its taxonomy is a closed vocabulary that is never
written back into `state.json`. Nothing about what `aidw` records changes — `SCHEMA_VERSION`
stays 1 and the stored status words are untouched — so a classification is reproducible from
the record and OB2's index can only ever be a rebuildable cache.

Two consequences fall out of that and shape the rest of the work. Because the function is pure,
`lock_held` is an argument rather than something the classifier re-derives by reading a lock
file or a database: only the caller holding the lock knows whether the process is alive, and
reading it here would break the no-I/O contract the property sweep asserts. And because the
taxonomy must be deterministic, precedence between competing reasons is a data table rather
than an inline chain of `if`s — the order §3.2 fixes is readable on its own, testable without a
fixture for every combination, and impossible to reorder by accident.

The build results also record the choices that were settled before this task wrote any code,
four of them in the task's own preflight (Z85) and one after its prompt review (Z86). The
status-keyed outcomes are computed first and return before any predicate is consulted, so an
aborted run or one that lost its process is never mislabelled by a gate. `succeeded`, `running`
and `interrupted` are the only outcomes that consult the lock; `running` and `interrupted` split
on it. `preflight-refused` stays in the closed vocabulary but is never returned, because every
preflight refusal exits before `create_run` and therefore leaves no `RunState` to classify — the
task records that as unreachability asserted by a test, rather than inventing a marker no writer
produces. And `human-denied` is the *residual* gate decision: it excludes the three mechanisms
the prompt loop writes for itself, so a Z18 classification stop lands on `unknown` rather than
being swallowed as a person's refusal.

## 3. What was built, piece by piece

**The classifier, `aidw/outcome.py`.** The module exposes the frozen two-field `Outcome`
container and the pure `classify_run`. Both vocabularies are present as constants — the six
outcomes of §3.1 and the twelve reasons of §3.2 — with no synonyms, so a later rename is
visibly an amendment to the contract rather than a local edit. The status-keyed outcomes
(`succeeded`, `failed`, `blocked`, `aborted`, and `running`/`interrupted` split by `lock_held`)
return first; everything else walks `REASON_PRECEDENCE`, a table of one predicate per ranked
reason. The three mappings whose names mislead are read off the fields the writers actually
publish: `no-output` leaves its own stage `succeeded` while the run is `failed`; `provider-error`
reads `stop_reason == "error"` or an `error` beginning `provider error:`, since no `errorMessage`
field exists on `StageRecord`; and `author-blocked` is detected from the workflow, the run
status and the *absence* of a denied gate and a `test_verdict` key. The build results record
that the classifier is read-only in the strongest sense — no lock file, no database, no
`state.json` read or write — and that `gates` (human decisions) is never confused with
`gate_outcomes` (verification).

**What it reads, and what it refuses to guess.** Fields are read by their `aidw/state.py` names
only, per `05-run-state.md` §9.2: `RunState.status`/`workflow`/`pr`/`stages`/`gates`/
`gate_outcomes`, `StageRecord.status`/`exit_code`/`stop_reason`/`artifacts`/`error`, and
`GateRecord.decision`/`mechanism`, `GateOutcome.status`. Absent `pr`/`artifacts` entries are
read with `.get`, never a subscript, so a hand-built or older record does not raise. A status
outside §3.1's vocabulary fails closed to that status word with `reason="unknown"` — recorded as
Z87 — deliberately not an exception, because raising would crash the very views the module
exists to serve, and not `failed`, because that would claim a failure the record never recorded.

**The tests, `tests/test_outcome.py`.** The suite is organised around the contract rather than
around the implementation. An eighteen-row `CASES` table gives one fixture per outcome, one per
reachable reason, both Z18 classification stops and the fail-closed fallbacks, and asserts
coverage so a missing case cannot hide. A thirteen-row `TIES` table pins precedence, including
§3.2's worked example where a `failed` run with a succeeded-but-outputless stage *and* a red
gate outcome is `gate-red`, not `no-output`. Separate tests pin the status-keyed short-circuit,
the vocabulary and the table's exact order, the unreachability of `preflight-refused`, the
frozen container and the signature, the absence of I/O, absent-mapping reads, unpublished
statuses, the predicate constants against the modules that publish them, and a seeded property
sweep (seed `20261207`, 48 runs) asserting determinism and no mutation.

**The traceability edits.** `docs/specs/08-decisions.md` §17 gains row Z87, which records what
shipped and settles the one choice the task prompt left open. `docs/specs/run-observability.md`
carries the prompt-review amendment that narrowed `human-denied` (Z86), and `docs/tasks/10 - Run
observability.md` states the Z18 requirement in OB1.1's `Tests`/`Notes`. The build results note
that the roadmap entry's checkbox is deliberately left un-ticked, because `update-roadmap` owns
that single edit — and in this run the file was left unchanged for exactly that reason.

## 4. What it deliberately did not do

- **No presentation change.** OB1.2's `aidw runs list`/`show` and the workflows' final status
  line printing `outcome (reason)` are a separate task; `aidw/cli.py`, `aidw/report.py` and
  every workflow final-status call site are untouched. This module is the vocabulary those
  surfaces will consume, not the surfaces themselves.
- **No index.** OB2.1/OB2.2's `aidw/observability.py` — the SQLite index, `sync` and query
  functions — is not built here, and the classifier never reads or writes a database.
- **No write path and no schema change.** `Outcome`/`reason` are never written back into
  `state.json`, `SCHEMA_VERSION` stays 1, and the H0.1 two-writer model is untouched. This is
  what keeps the classification reproducible and the future index a cache rather than a second
  source of truth.
- **No vocabulary synonyms.** The exact §3.1/§3.2 words are used as constants; renaming one
  amends the contract, and the build results state that explicitly so a future reader does not
  treat a synonym as harmless.
- **No fixture for a refusal no writer produces.** `preflight-refused` is asserted unreachable
  rather than made reachable by a synthesised denied gate with a `preflight` mechanism. The
  build results make the same point about the `aborted` fixture: `aidw/state.py` defines
  `ABORTED` but no workflow writes that status today, so the fixture is hand-built from the
  schema's vocabulary and the deviation is recorded rather than hidden.
- **No commit and no PR.** Delivery belongs to the `/pr` stage; at recording time the change set
  was the working tree relative to `main`, with `aidw/outcome.py` and `tests/test_outcome.py`
  untracked and the spec edit committed as `b3a3661`.

## 5. Verification

The build results record every row against tree id `10e740678470`, gated through the run with
the ignore scope `--ignore docs/implementation-results --ignore docs/architecture
--ignore docs/tasks`. The full suite passed: `3443 passed in 65.42s (0:01:05)`, cited as a
*reused* gate outcome — `gate 'suite' passed for tree 10e740678470 at 2026-12-07T09:46:23Z by
stage 'update-traceability'`, same command and same ignore scope — and the build results name
that origin rather than presenting it as a fresh run. The task prompt's own `Done when` command,
`uv run --frozen pytest tests/test_outcome.py`, passed with `51 passed in 0.79s` under the
`smoke` gate at 2026-12-07T09:47:44Z on the same tree. `uv sync --frozen` succeeded without
touching `uv.lock`; `uv run --frozen aidw doctor` passed 26 checks with 0 failures and 2
warnings (a dirty working tree and a missing `.mcp.json`); `aidw agents validate --strict`
reported 12 agent configs with no errors or warnings; `aidw prompts check` reported no errors or
warnings for the resolved repo prompts. `git diff --check` and `git diff --check main...HEAD`
both exited 0 with no output.

There is no lint and no build row to report, and the build results mark both **not applicable**
rather than unverified: this repository configures no linter, formatter or type-checker
(`AGENTS.md`; `docs/specs/07-quality.md` §15 makes pytest the only verification), and `uv build`
is not one of the repo's gate commands. No row in the build results is recorded as `unverified`.

The task-specific gates all pass and are evidenced by named tests in the green `smoke` run: all
six outcomes and all eleven reachable reasons have a fixture, with `preflight-refused` asserted
unreachable; precedence is pinned by the thirteen-row tie table including the `gate-red`-beats-
`no-output` worked example and the blocked-branch order; both Z18 stops classify
`("blocked", "unknown")`; the determinism and no-mutation sweep and the frozen container pass;
`classify_run` performs no I/O and reads absent mappings with `.get`; and the predicate constants
match the modules that publish them. The last gate — no `RunState`/`state.json` write path and no
schema change — is recorded as read from the change set (`git status`, `git diff --stat`), not
from a gate, which is exactly how the build results describe it.

Three recorded observations deserve carrying forward unchanged. The suite row is a *reused* gate
outcome with its origin named, not a second run of the same content. The implementation files
were still uncommitted at recording time, so the change set is the working tree relative to
`main`. And the roadmap checkbox was still `- [ ]` at recording because `update-roadmap` owns
that edit — a state that also holds after this stage, which changed nothing.
