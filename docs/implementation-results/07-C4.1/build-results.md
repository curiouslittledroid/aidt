# Build Results — 07-C4.1: Add the chain record artifact

**Branch:** `07-C4.1`
**Date:** 2026-12-04
**Spec:** Design §§8.6, 9.1, 9.2, 9.4, 17 (Z49, Z50); `docs/chain-contract.md` §8, §3.1, §5.2; `docs/tasks/07 - Configurable chains.md` (C4.1)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** `aidw/state.py` now creates, updates and loads the machine-local chain record
(`<state root>/<repo-slug>/chains/<chain-run-id>/chain.json`) that C4.2's engine will write before
its first step and update after every step, so a killed or resumed chain leaves an accurate,
attempt-preserving record.

| Decision | Why it matters |
|----------|---------------|
| The record carries its own `CHAIN_SCHEMA_VERSION = 1`, never `state.SCHEMA_VERSION` | `load` refuses a mismatch with `!=`, so borrowing the run record's constant would make any later chain-record bump invalidate every `state.json` on disk |
| `create_chain_run` takes plain `ChainStepPlan(id, type, workflow)` descriptors, not `chain_registry`'s `StepDefinition`/`ChainDefinition` | `state.py` imports nothing from `aidw` today; the engine (C4.2) adapts at its call site instead of adding that first `aidw` edge |
| A `planned` row records the declared workflow name but `args: None` | Contract §5.2 resolves a step's args only at dispatch (a token may name an earlier step's output), so the declared form would be mislabelled as resolved and break C6.1's provenance read |
| The workflow name is normalised by step type in `_new_chain_record` — kept only on a `workflow` row, forced to `null` on `gate`/`script` rows | The persisted field is meaningful only for `workflow` steps (§3.1); `state.py` takes plain descriptors from any caller and cannot lean on `chain_registry`'s loader refusal, so the invariant must hold for a hand-built plan too |
| The chain lock is `<chain dir>/chain.json.lock`, colocated with the record | Design §9.1's non-conflation: never under `locks/` (one worktree lock per resolved worktree path) and never the worktree lock, which a chain does not hold (§8.6) |
| `state_write_lock`'s flock loop is extracted into private `_write_lock(directory, filename)`; named `state_write_lock`/`chain_write_lock` wrappers stay | A lock named for one record type taking another's filename reads as a mistake, while one shared loop keeps the two from drifting into two locking regimes and leaves existing callers' signatures unchanged |
| `_write_atomic`'s fsync + `os.replace` body is extracted into `_publish_json`, reused by `_write_chain_atomic` | A direct `write_text` to `chain.json` would reopen the torn-read window the lock-free `load_chain` read depends on |
| Attempt history is an additive `attempts` list of `ChainStepAttempt` observations; a resumed chain appends and `merge_chain_steps` unions on-disk history with the rows being published | Contract §8 requires the failed attempt to stay visible; `succeeded` is the one resume predicate, so a killed process's `running` row is re-run rather than trusted |
| `save_chain` reloads inside the lock, merges rows/attempts, refuses to publish over an unreadable record or another chain run's directory, and never mutates its argument | Fail-closed: an in-memory record loaded before a failed attempt was written must not publish over that evidence |

**Where it fits in the roadmap:** epic 07 (configurable chains), task C4.1. It depends on C2.2's
config work and Z49's preflight mechanics, and it is the artifact C4.2 (the engine) writes and
C6.1 (`--resume` / `--from`) reads. C5.1/C5.2 later seat the gate decision and skip reason.

**Scope:** the chain-record half of `aidw/state.py` (dataclasses, `create_chain_run`,
`planned_chain_run`, `save_chain`, `load_chain`, the colocated lock, the shared atomic publish),
its new contract suite `tests/test_chain_state.py`, and the `design.md` §17 Z50 row recording the
schema, key spellings, id grammar, lock mechanic and pinned signatures. It deliberately stops short
of wiring the record into `aidw run` (C4.2), the `gate`/`script` step types (C5.1/C5.2), resume
flags (C6.1), and any change to workflow `run()` signatures or the drift-checked documents.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `tests/test_chain_state.py` | Created | Contract suite: create/save/load round-trip, exact persisted key set, schema-version refusal, killed `running` row, attempt merge, colocated lock, no-write sibling, fail-closed refusals, seeded property test |
| `docs/task-prompts/07-C4.1-prompt.md` | Created | Task prompt for this task (committed before the implementation stage) |
| `aidw/state.py` | Modified | Chain-record dataclasses and `create_chain_run`/`planned_chain_run`/`save_chain`/`load_chain`; own `CHAIN_SCHEMA_VERSION`; per-step-type workflow-name normalisation; colocated `chain.json.lock` via the shared `_write_lock`; `_publish_json`/`_write_chain_atomic` under the same fsync + `os.replace` publish |
| `design.md` | Modified | §17 row Z50 recording the record's schema, key spellings, own constant, id grammar, planned-row `args` convention, workflow-name normalisation, lock filename and rationale, attempt-history shape, and pinned signatures |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass — `Checked 19 packages in 0.46ms` (gate `sync`, tree `86123a0b0a04`, 2026-12-04T04:11:36Z) |
| Build | `uv build` | **unverified** — the repo's gate list (`AGENTS.md`, "run exactly these, and only these") names no build command; the package is pure Python with no build step, so none was run |
| Test | `uv run --frozen pytest` | ✅ Pass — `3027 passed in 48.96s` (gate `suite`, tree `86123a0b0a04`, cited from stage `update-traceability` at 2026-12-04T04:11:06Z; this run's `aidw gate run` reported it as reused for the same tree and scope) |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass — `26 checks: 0 failed, 2 warning(s)` (gate `doctor`, tree `86123a0b0a04`, 2026-12-04T04:11:42Z) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass — `11 agent config(s): 0 error(s), 0 warning(s)` (gate `agents`, tree `86123a0b0a04`, 2026-12-04T04:11:42Z) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass — `resolved repo prompts: 0 error(s), 0 warning(s)` (gate `prompts`, tree `86123a0b0a04`, 2026-12-04T04:11:43Z) |
| Whitespace | `git diff --check` | ✅ Pass — no output, exit 0 |

All gate commands ran with the same declared scope: `--ignore docs/implementation-results
--ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`, the four write-targets
of this workflow's stages. Every outcome above is against tree
`86123a0b0a04`; the suite row is this run's own `aidw gate run` observation of that tree (reused
from `update-traceability`, which had recorded it against identical content outside this stage's
write-targets), and the other rows were run here.

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3027 | ✅ Pass — `3027 passed in 48.96s` |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `uv run pytest tests/test_chain_state.py` (task-scoped, as the prompt names it) | ✅ Pass — the file's tests are included in the full-suite run above (`3027 passed`), including the per-step-type workflow-name normalisation case |
| `git status --porcelain` shows changes only under the deliverables | ✅ Pass — ` M aidw/state.py`, ` M design.md`, `?? tests/test_chain_state.py` (plus the earlier committed task prompt and this stage's results document) |
| `design.md` §17 carries the new C4.1 row | ✅ Pass — row Z50 appended; existing rows unchanged |

---

## Non-Goals (NOT implemented)

- ❌ C4.2 — the engine (ordering, bindings, stop-on-nonzero, exit codes, dry-run) is not wired into
  `aidw run`; this task provides the record functions only (task prompt, "Explicit non-goals")
- ❌ C5.1/C5.2 — the `gate` and `script` step types are not implemented; the gate-decision and
  skip-reason seats stay additive `null` and those rows' target-name seat stays `None` until then
- ❌ C6.1 — `--resume` and `--from <step-id>` are not wired; the record supports append/attempt
  history but no resume path reads it yet
- ❌ No change to `docs/chain-contract.md`, `docs/target-repo-config.md`,
  `docs/workflow-stages.md`, `docs/schema/aidw-config.schema.json`, or any workflow `run()`
  signature
- ❌ No `chains/` entry added to `.gitignore`; "never committed" is the bare + sibling-worktree
  layout's property, not a `.gitignore` guarantee
- ❌ No pull request opened — the `/pr` stage owns delivery
