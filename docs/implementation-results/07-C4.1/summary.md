# Implementation Summary — 07-C4.1: Add the chain record artifact

**Branch:** `07-C4.1`
**Source of every outcome below:** `docs/implementation-results/07-C4.1/build-results.md` (this
summary runs no gate of its own).

## 1. The problem it was solving

Epic 07 makes chains a first-class way to run AIDT: an ordered list of workflow, gate and script
steps declared in configuration. C4.2 will build the engine that runs them, but an engine cannot be
written against nothing — a chain that is killed mid-way, or resumed, needs a durable,
machine-local record of what it planned, what it actually ran, and what it ran *with*. The contract
(`docs/chain-contract.md` §8) specifies that record in *what it carries*, deliberately leaving the
JSON key spellings, the lock mechanic, the attempt-history shape and the exact function signatures
to the implementation. Nothing existed to hold that shape: `aidw/state.py` owned only the per-run
`state.json`, whose schema version, lock and merge semantics are specific to a single workflow run
and must not be borrowed by a second, independently versioned artifact.

The gap mattered in two directions. Without a pinned record API, C4.2 has no seam to write against;
without attempt history, C6.1's `--resume`/`--from` has no evidence of a failed attempt to re-run and
could only guess or trust a stale in-memory state. The task therefore existed to turn §8's prose
into one concrete, fail-closed artifact and one pinned API, and to record the choices so downstream
tasks cannot re-litigate them.

## 2. The core idea

The central decision was to make the chain record **a peer of `state.json`, not a variant of it**.
It lives at `<state root>/<repo-slug>/chains/<chain-run-id>/chain.json`, carries its own
`CHAIN_SCHEMA_VERSION = 1` rather than `state.SCHEMA_VERSION`, takes its own colocated lock
`chain.json.lock`, and has its own merge rule (attempt history, never `gate_outcomes`). That
separation is what makes the rest of the work follow: because the two records version independently,
a later bump to the chain record cannot invalidate every `state.json` on disk, and because the record
owns its own parsing, pinning the signatures does not drag `chain_registry`'s types into a module
that today imports nothing from `aidw`.

The one genuinely open choice the prior preflight row (Z49) left — how to give the chain record its
own lock filename — was resolved by **extracting the flock loop into a private
`_write_lock(directory, filename)` and keeping two thin named wrappers**, `state_write_lock` and
`chain_write_lock`. The alternative, widening `state_write_lock` with a keyword filename default, was
rejected because a lock named for one record type taking another's filename reads as a mistake, while
a shared loop keeps the two from drifting into two locking regimes and leaves every existing caller's
signature untouched.

## 3. What was built, piece by piece

**The record's data model** in `aidw/state.py` is two dataclasses. The chain record holds the schema
version, chain name, chain run id and resolved inputs, plus one row per step in declared order. The
step row holds identity (`id`, `type`, and the declared `workflow` name), the observation (`status`,
`started_at`/`ended_at`, `exit_code`, `run_id`, and the **resolved** `args`), the additive
C5.1/C5.2 seats (`gate`, `skip_reason`, `null` for now), and an `attempts` list. Status values reuse
the existing `PLANNED`/`RUNNING`/`SUCCEEDED`/`FAILED`/`SKIPPED` constants rather than inventing a
second vocabulary, so a reader does not have to learn two spellings of "failed".

**The create/update/load trio** mirrors `create_run`/`save`/`load`. `create_chain_run` mints the id
with `new_run_id(chain, "chain")` — keeping the leading UTC stamp so directory sort order stays
chronological for C6.1's newest-record selection — writes
`<chains root>/<chain-run-id>/chain.json`, and carries the id inside the payload as well as in the
directory name, so a record found by any route can identify itself. `planned_chain_run` is its
no-write sibling with an identical argument list, returning the record under
`PLANNED_CHAIN_RUN_ID = "<planned>"` and creating no directory: design §9.4's guarantee that
`--dry-run` leaves no trace, expressed as the same shape `planned_run` already uses.

**Three conventions got deliberate sub-rules inside record creation.** A `planned` row records the
declared workflow *name* but `args: None`, because contract §5.2 resolves a step's args only at
dispatch — a token there may name an earlier step's output or repo state that does not exist before
the first step — so writing the declared form would mislabel it as resolved and break C6.1's
provenance read of "what the failed attempt actually ran with". Timing, `exit_code` and `run_id` sit
at their `None` pre-dispatch values for the same reason. Conversely, the declared workflow name *is*
known at creation time (it comes from the chain definition), so it is recorded from the start — but
only where it means something: `_new_chain_record` keeps the name on a `workflow` row and forces it
to `null` on a `gate`/`script` row. That normalisation is by step type rather than trusting the
caller, because `state.py` accepts plain descriptors from any caller and cannot lean on
`chain_registry`'s loader refusal, so the invariant has to hold for a hand-built plan too.

**Persistence reuses the existing publish discipline rather than inventing one.** `_write_atomic`'s
fsync + `os.replace` body was extracted into `_publish_json`, and `_write_chain_atomic` uses it, so a
direct `write_text` to `chain.json` — which would reopen the torn-read window the lock-free
`load_chain` read depends on — is not expressible. `load_chain` takes no lock, mirroring `load`, and
refuses a schema-version mismatch with `!=` in both directions.

**Attempt history** is the piece that makes resume honest. `save_chain` reloads the record inside
`chain_write_lock`, merges the rows and attempts it is publishing with what is on disk
(`merge_chain_steps`/`merge_chain_attempts` are lossless unions: identical attempts collapse, two
that differ survive with on-disk order first, and a row only the disk carries is kept in place), and
then publishes the merged result without mutating its argument. `ChainStepRow.archive_attempt()`
snapshots the current observation into `attempts`, returning `None` for a `planned` row because an
undispatched step is not an attempt. The single resume predicate is `ChainStepRow.succeeded`, so a
`running` row left by a killed process answers "no" and is re-run rather than trusted. `save_chain`
also refuses to publish over a record it cannot parse, or one chain run over another's directory —
fail-closed, because an in-memory record loaded before a failed attempt was written must not
overwrite that evidence.

**The contract suite** `tests/test_chain_state.py` pins all of it, including a hand-calculated
two-step example asserting the exact persisted top-level key set (no more, no fewer), the
per-step-type workflow-name normalisation case, fail-closed refusal cases, cross-process lock
exclusion, and a seeded property test over record round-trips.

**The record of the decision** is `design.md` §17 row Z50, which states the schema and key
spellings, the own-constant rule, the id grammar, the planned-row `args` convention, the
workflow-name normalisation, the lock filename and why it beat the alternative, the attempt-history
shape, and the pinned signatures. Gate impact was expected to be nil and the recording confirms it:
no stage id, `when=` token, config key, prompt, agent id, CI gate or dependency moved.

## 4. What it deliberately did not do

- **C4.2, the engine, is not wired into `aidw run`.** This task supplies the record functions and the
  pinned API only; ordering, bindings, stop-on-nonzero, exit codes and the end-to-end CLI dry-run
  assertion belong to the engine, which adapts its `StepDefinition`s to the plain `ChainStepPlan`
  descriptors at its own call site.
- **C5.1/C5.2 are not implemented.** The `gate` and `script` step types do not exist yet, so their
  rows' `gate`/`skip_reason` seats stay additive `null` and the target-name seat stays `None`.
- **C6.1's resume flags are not implemented.** The record supports append and attempt history, but no
  `--resume`/`--from` path reads it yet.
- **No drift-checked document was touched** — `docs/chain-contract.md`, `docs/target-repo-config.md`,
  `docs/workflow-stages.md`, `docs/schema/aidw-config.schema.json` and every workflow `run()`
  signature are unchanged.
- **No `chains/` entry was added to `.gitignore`.** "Never committed" is a property of the bare +
  sibling-worktree layout (plus the single-checkout warning), not something a `.gitignore` line can
  be substituted for; the record is never written into the repo tree.
- **No pull request was opened** — delivery is the `/pr` stage's job.

## 5. Verification

The recording gate ran the repo's declared commands with a declared scope ignoring the workflow's
own write-targets (`docs/implementation-results`, `docs/architecture`, `docs/tasks`,
`docs/task-prompts`), all against tree `86123a0b0a04`.

`uv sync --frozen` passed (`Checked 19 packages in 0.46ms`). `uv run --frozen aidw doctor` passed with
`26 checks: 0 failed, 2 warning(s)`. `uv run --frozen aidw agents validate --strict` passed with
`11 agent config(s): 0 error(s), 0 warning(s)`. `uv run --frozen aidw prompts check` passed with
`resolved repo prompts: 0 error(s), 0 warning(s)`. `git diff --check` passed with no output, and
`git status --porcelain` showed changes only under the deliverables (`aidw/state.py`, `design.md`,
`tests/test_chain_state.py`, plus the earlier committed task prompt and this stage's results
document). `design.md` §17 carries the new Z50 row, appended with existing rows unchanged.

**The test gate passed:** `uv run --frozen pytest` recorded `3027 passed in 48.96s`. One provenance
detail is worth stating plainly rather than smoothing: that suite row was **reused** for this tree.
The build results record it as cited from stage `update-traceability`, which had recorded it against
identical content outside this stage's write-targets, and this run's `aidw gate run` reported it as
reused for the same tree and scope — so it is the same recorded result, not a second one. The
task-scoped `uv run pytest tests/test_chain_state.py` row is a pass on the same basis: the file's
tests are included in that full-suite run, including the per-step-type workflow-name normalisation
case. No subset was separately re-run, and this summary claims nothing beyond those rows.

**The build row is `unverified`.** `uv build` was not run, because the repo's gate list names no
build command and the package is pure Python with no build step. That is the reason the build results
give, and it stands as unverified rather than being rounded to a pass.
