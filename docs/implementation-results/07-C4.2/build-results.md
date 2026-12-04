# Build Results — 07-C4.2: Run `workflow` steps: ordering, bindings, stop-on-nonzero, exit codes, dry run

**Branch:** `07-C4.2`
**Date:** 2026-12-04
**Spec:** Design §§8.6, 14, 17 (Z51, Z52); `docs/chain-contract.md` §3.1, §5.2, §8, §10, §11; `docs/tasks/07 - Configurable chains.md` (C4.2)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** `aidw run <configured-chain>` now executes a chain's declared `workflow` steps in
order through the five existing workflows, returning the first non-zero step exit unchanged and
recording each step in C4.1's chain record, so a configured chain is a real run instead of C3.3's
temporary refusal.

| Decision | Why it matters |
|----------|---------------|
| The binder is one `RESOLVERS` registration point owned by the engine; C4.2 registers only `$input`, and `chain_registry` gains no resolver | C4.3/C5.2 extend the binder by adding a family instead of editing it, and `chain_registry`'s pinned AST import set and purity stay exactly as they were (Z51 (b)) |
| Engine-supplied keywords are intersected with each workflow's `run()` signature | `review.run()` has no `skip_gates`/`deny_gates`/`gate_default`, so passing the full set would raise `TypeError` mid-chain; `review` receives only the roots, `approve_all`, `dry_run` and `stream` |
| The four gate parameters sit at their workflow defaults and the CLI's ten legacy flags are refused at exit 2 on a configured chain | §7.2 assigns gate authority to a step's `gates:` policy (C5.3) and inputs to `--set` only; silently dropping `--deny-gates` would leave an operator believing a protection is active |
| A `gate`/`script` step is refused at exit 2 before any record exists, naming the step id, type and owning task | A prefix run recorded as `skipped` would report exit 0 having run none of the later steps, and a later `--resume` would treat it as skippable |
| A well-formed token with no registered resolver is exit 4 (or `unknown (dry-run)`); a malformed token stays exit 2 at load | The contract keeps an absent value (4) distinct from a malformed definition (2); collapsing them would misdiagnose a complete config as broken |
| `run_id` is observed by snapshotting `state.list_runs` before dispatch, because `run()` returns only `int` | The chain record gains the produced run id without widening any workflow signature; no new run records `None`, as in `--dry-run` |
| Every operator-visible string goes through one `_say`/`MESSAGES` table | C6.2 pins the formats byte-for-byte; a single table is where they can be pinned |

**Where it fits in the roadmap:** epic 07 (configurable chains), task C4.2. It depends on C2.2's
loader/config work, C3.x's validated `ChainDefinition`, and C4.1's chain-record artifact, which it
writes before the first step and updates after each. C4.3 (built-in tokens), C5.1 (`gate` step),
C5.2 (`script` step and step-output tokens), C5.3 (per-step gate policy), C6.1 (`--resume`/`--from`)
and C6.2 (byte-pinned output) build on this engine, and C7.1 later removes the legacy dispatch.

**Scope:** `aidw/workflows/chain.py` (the engine, binder, engine-supplied keyword intersection,
record writes, dry-run plan, messages and legacy-flag refusal table), the configured-chain branch of
`aidw/cli.py`, `docs/chain-contract.md` §10, the C4.2 row in `design.md` §17, the new
`tests/test_chain_workflow.py`, and the re-baselined/added cases in `tests/test_cli.py`. It
deliberately stops short of the built-in token families, `gate`/`script` step dispatch, per-step
`gates:` compilation, `requires:`/`on_unmet` evaluation, resume/from selection, golden output
strings, and deleting the legacy chains.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/workflows/chain.py` | Created | The chain engine: ordered `workflow` dispatch through `chain_wiring.WORKFLOWS`, the one `RESOLVERS` binder (`$input` only), signature-intersected engine keywords, `gate`/`script` refusal, exit-4 unresolvable tokens, real-run record writes via `create_chain_run`/`save_chain`, `planned_chain_run` dry run, the `_say`/`MESSAGES` table and `legacy_flag_refusal` |
| `tests/test_chain_workflow.py` | Created | Contract suite: declared order, strict serial dispatch, unchanged non-zero exit, per-type binding and literals, the nine-keyword set and per-workflow intersection, `review` without gate params, `gate`/`script` exit 2 with no record, exit 4, record lifecycle and observed `run_id`, dry-run plan with no writes, no worktree lock, legacy-flag refusal, purity and a seeded property sweep |
| `docs/task-prompts/07-C4.2-prompt.md` | Created | Task prompt for this task (committed before the implementation stage) |
| `aidw/cli.py` | Modified | The configured-chain branch now resolves inputs and calls `chain_workflow.run_chain`, returns its exit code, and applies `legacy_flag_refusal` before loading; the C3.3 "no engine" refusal is gone |
| `tests/test_cli.py` | Modified | The three temporary C3.3 refusal assertions are re-baselined to assert the engine ran, and the Req 3 legacy-flag refusal and tolerated-default cases are added |
| `docs/chain-contract.md` | Modified | §10 loses C3.3's temporary "until C4.2 ships" row; the `gate`/`script` temporary row remains |
| `design.md` | Modified | §17 gains row Z52 recording the engine, the binder's single registration point, the engine-supplied gate defaults, the observed `run_id`, messages and locks |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass — `Checked 19 packages in 0.47ms` (gate `sync`, tree `8f28d7eaca9e`, 2026-12-04T05:56:49Z) |
| Build | `uv build` | **unverified** — the repo's gate list (`AGENTS.md`, "run exactly these, and only these") names no build command; the package is pure Python with no build step, so none was run |
| Test | `uv run --frozen pytest` | ✅ Pass — `3075 passed in 59.36s` (gate `suite`, tree `8f28d7eaca9e`, cited from stage `update-traceability` at 2026-12-04T05:56:20Z; this run's `aidw gate run` reported it as reused for the same tree and scope) |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass — `26 checks: 0 failed, 2 warning(s)` (gate `doctor`, tree `8f28d7eaca9e`, 2026-12-04T05:56:55Z) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass — `11 agent config(s): 0 error(s), 0 warning(s)` (gate `agents`, tree `8f28d7eaca9e`, 2026-12-04T05:56:55Z) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass — `resolved repo prompts: 0 error(s), 0 warning(s)` (gate `prompts`, tree `8f28d7eaca9e`, 2026-12-04T05:56:56Z) |
| Whitespace | `git diff --check` | ✅ Pass — no output, exit 0 |

All gate commands ran with the same declared scope: `--ignore docs/implementation-results
--ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`, the four write-targets
of this workflow's stages. Every outcome above is against tree `8f28d7eaca9e`; the suite row is this
run's own `aidw gate run` observation of that tree (reused from `update-traceability`, which had
recorded it against identical content outside this stage's write-targets), and the other rows were
run here.

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3075 | ✅ Pass — `3075 passed in 59.36s` |

The new `tests/test_chain_workflow.py` and the re-baselined `tests/test_cli.py` cases are included
in this single full-suite run; no subset was re-invoked for a separate count.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| Ordering, per-type binding, stop-on-nonzero with code preserved, `gate`/`script` exit 2 with no record, unresolvable-args exit 4, record lifecycle with `run_id`, dry-run plan with no writes, strict serial dispatch and no engine worktree lock, per-workflow keyword intersection (`review` not `TypeError`) | ✅ Pass — covered by `tests/test_chain_workflow.py` in the full-suite run above |
| End-to-end `aidw run <chain> --set ...` creates `<state root>/<repo-slug>/chains/<id>/chain.json` and returns the step's exit code | ✅ Pass — covered by the new `tests/test_cli.py` configured-chain cases in the full-suite run above |
| `docs/chain-contract.md` §10 no longer carries the "until C4.2 ships" row and retains the `gate`/`script` row | ✅ Pass — the C3.3 row was removed and the C4.2 temporary row remains |
| `design.md` §17 carries the new C4.2 implementation row (Z52) | ✅ Pass — row Z52 appended; existing rows unchanged |
| `git status --porcelain` shows changes only under the deliverables | ✅ Pass — `aidw/cli.py`, `design.md`, `docs/chain-contract.md`, `tests/test_cli.py`, plus the new `aidw/workflows/chain.py` and `tests/test_chain_workflow.py` (and this stage's results document) |

---

## Non-Goals (NOT implemented)

- ❌ C4.3 — the built-in tokens `task_worktree`, `pr_worktree`, `pr_number`, `task_prompt` and
  `review_followups` are not resolved; a built-in token is exit 4 / `unknown (dry-run)` here (task
  prompt, "Explicit non-goals")
- ❌ C5.1 — the `gate` step is not implemented; such a step is refused at exit 2
- ❌ C5.2 — the `script` step and step-output tokens are not implemented; such a step is refused at
  exit 2 and `(step_id, key)` tokens have no resolver
- ❌ C5.3 — per-step `gates:` policy is not compiled; the four gate parameters stay at their
  workflow defaults
- ❌ C6.1 — `--resume` and `--from <step-id>` are not built; this task writes the record but no
  resume selection reads it
- ❌ C6.2 — the operator-visible output strings are not byte-pinned; they live in one
  `_say`/`MESSAGES` table for C6.2 to pin later
- ❌ C7.1 — the legacy dispatch and the three legacy chains in `aidw/cli.py` are untouched
- ❌ `requires:`/`on_unmet` preconditions are not evaluated; C4.2's exit 4 is `args` resolution only
- ❌ No workflow `run()` signature, gate or preflight is widened, and no worktree lock is taken by
  the chain
- ❌ No pull request opened — the `/pr` stage owns delivery
