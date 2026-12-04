# Summary — 07-C4.2: Running `workflow` steps through the chain engine

## The problem it was solving

A configured chain was declarative but inert. C3.x could load, validate and list a chain, and C3.3
made `aidw run <configured-chain>` refuse outright because no engine existed; the build results
record that this temporary "no engine" refusal was still in place when this task started. The chain
contract (`docs/chain-contract.md` §3.1, §8, §10, §11; design §§8.6, 14) already described what a
`workflow` step *should* do — run exactly one existing workflow, stop the chain on a non-zero exit
and pass that code through unchanged, and leave a record. Until C4.2 nothing did any of it, so an
operator could write a chain and read its plan but could not run it, and no later part of epic 07
(`gate`/`script` steps, built-in tokens, per-step gates, `--resume`, byte-pinned output) had an
execution path to attach to.

A second problem was boundary honesty. The validator accepts all three step types and all three
token forms, so a perfectly *legal* config can reach the engine carrying a `script` step or a
built-in token whose implementation belongs to a later task. A naive engine would either crash
mid-chain or, worse, report success for a run that never happened.

## The core idea

The central decision is that the chain engine is a thin, pure dispatcher over the five existing
workflows, and it refuses what it cannot honestly do rather than approximating it. It consumes the
already-validated `ChainDefinition`, calls each `workflow` step's existing `run()` through
`aidw.chain_wiring.WORKFLOWS` in declared order, and returns the first non-zero step exit
*unchanged*. No workflow signature, gate or preflight was widened to make this fit, and the chain
takes no worktree lock of its own — each workflow keeps its own.

Everything else follows from that stance, and the build results record the specific choices that
made it work. The binder has exactly one registration point owned by the engine, and C4.2 registers
only `$input`, so C4.3/C5.2 extend the binder by adding a family instead of editing it, and
`chain_registry` keeps its pinned AST import set and purity. Engine-supplied keywords are
intersected with each workflow's actual `run()` signature, because `review.run()` does not accept
the gate parameters and passing the full set would raise `TypeError` mid-chain. A `gate` or
`script` step is refused at exit 2 before any record exists, naming the step, its type and the
task that lands it. An unresolvable (well-formed) token is exit 4, while a malformed token stays
exit 2 at load — the two codes are deliberately never collapsed.

## What was built, piece by piece

**The engine, `aidw/workflows/chain.py`.** This is where the ordering, dispatch and exit-code
contract lives. `run_chain` walks the steps in declaration order, one at a time, resolving each
step's `args:` before dispatch and calling the named workflow. The chain never rewrites a step's
code: a failing step's `1`/`2`/`3`/`4` keeps the meaning design §14 gives it, which is why the
return value is simply the first non-zero exit.

**The binder.** A single `RESOLVERS` registration table keyed by token family is the one place
resolution is extended. C4.2 fills in `$input.<name>` from the inputs the CLI already coerced, and
publishes nothing from `chain_registry`; the engine imports the private token-form helper
deliberately, since §5.2's shape rule has exactly one definition there. A family with no resolver
raises into exit 4 with a message naming the step, token and reason, and renders as
`unknown (dry-run)` under `--dry-run` instead of refusing — matching §11's exit-0-after-plan.

**Engine-supplied keywords and their intersection.** The engine supplies the contract's fixed set —
the three roots, the four gate parameters at their *workflow* defaults, and `dry_run`/`stream` from
the invocation — but intersects it with `inspect.signature(run).parameters` at the call site. This
is what lets a `review` step run at all: it receives the roots, `approve_all`, `dry_run` and
`stream` and never the gate parameters it does not declare.

**Legacy-flag refusal.** Because `aidw run` still declares ten flags for the three historical
chains, an operator can pass `--deny-gates` or `--yes` alongside a configured chain name. The
configured-chain branch now refuses any non-default one at exit 2, before loading anything, with a
message naming the flag(s) and explaining that a configured chain takes gate authority from its
declared `gates:` policy and inputs from `--set` only. Silently dropping the flag was rejected
because it would leave an operator believing a protection is active.

**The record.** A real run creates the chain record before its first step via
`create_chain_run`, marks each row `running` before dispatch and updates it after with status, exit
code, resolved `args` and the step's `run_id`, all under `chain.json.lock`. The `run_id` is
*observed* rather than returned: `run()` returns only `int`, so the engine snapshots
`state.list_runs` before dispatch and takes the newest same-workflow run the snapshot did not
carry, recording `None` when nothing appeared — as under `--dry-run`. A step whose `args` cannot
resolve is never dispatched, so its row stays `planned`; a `failed` row would fabricate an attempt.
`--dry-run` builds the same record through `planned_chain_run` and publishes neither it nor its
directory, so a plan can never become a `--resume` target.

**Messages.** Every operator-visible line goes through one `_say`/`MESSAGES` table — one outcome
line per step on a real run, one plan line per step under `--dry-run`. This is deliberately a
single place because C6.2 will pin the formats byte-for-byte later; C4.2 does not invent those
formats.

**The CLI and the contract documents.** The configured-chain branch of `aidw/cli.py` now resolves
inputs, applies the legacy-flag refusal, calls `run_chain` and returns its exit code; C3.3's
"no engine" refusal is gone. `docs/chain-contract.md` §10 drops C3.3's temporary "until C4.2 ships"
row while keeping the `gate`/`script` temporary row, and `design.md` §17 gains row Z52 recording
the engine, the binder's single registration point, the gate defaults, the observed `run_id`,
messages and lock posture.

## What it deliberately did not do

Each of these is a later task's scope, not an oversight, and the build results list them as
explicit non-goals:

- **C4.3 — built-in tokens** (`task_worktree`, `pr_worktree`, `pr_number`, `task_prompt`,
  `review_followups`) are not resolved; such a token is exit 4 on a real run and
  `unknown (dry-run)` in a plan.
- **C5.1 — `gate` steps** are not implemented; a chain declaring one is refused at exit 2.
- **C5.2 — `script` steps and step-output tokens** are not implemented; such a step is refused at
  exit 2 and `(step_id, key)` tokens have no resolver.
- **C5.3 — per-step `gates:` policy** is not compiled; the four gate parameters stay at their
  workflow defaults.
- **C6.1 — `--resume` and `--from <step-id>`** are not built: the engine writes the record but no
  resume selection reads it.
- **C6.2 — byte-pinned output strings** are not pinned; they live in one table for C6.2 to pin.
- **C7.1 — the legacy dispatch** and the three legacy chains in `aidw/cli.py` are untouched.
- **`requires:`/`on_unmet` preconditions** are not evaluated; C4.2's exit 4 covers `args`
  resolution only.
- No workflow `run()` signature, gate or preflight was widened, no worktree lock is taken by the
  chain, and no pull request was opened — delivery belongs to the `/pr` stage.

## Verification

All gate outcomes below are as the build results record them, against tree `8f28d7eaca9e`.

Install passed (`uv sync --frozen`, gate `sync`). The full pytest suite passed: **3075 passed in
59.36s** (gate `suite`), and the build results state that the new `tests/test_chain_workflow.py`
and the re-baselined `tests/test_cli.py` cases were included in that single full-suite run, with
no subset re-invoked for a separate count. That suite row is cited from the `update-traceability`
stage's own `aidw gate run` observation of the same tree, which this run's gate invocation reported
as reused for identical tree and scope. `aidw doctor` passed with 26 checks, 0 failed and 2
warnings (gate `doctor`); `aidw agents validate --strict` passed with 11 configs, 0 errors and 0
warnings (gate `agents`); `aidw prompts check` passed with 0 errors and 0 warnings (gate
`prompts`); and `git diff --check` produced no output and exited 0.

**Build is `unverified`.** `uv build` was not run, and the build results give the reason: the
repo's gate list in `AGENTS.md` names no build command, and the package is pure Python with no build
step. That row stays unverified here rather than being rounded to a pass.

Task-specific checks are recorded as passing against the same full-suite run: declared order and
strict serial dispatch, per-type binding and literal pass-through, stop-on-nonzero returning the
code unchanged, `gate`/`script` refusal at exit 2 with no record, unresolvable args at exit 4,
record lifecycle with the observed `run_id`, the dry-run plan writing nothing, per-workflow keyword
intersection (a `review` step running rather than raising `TypeError`), and the end-to-end
`aidw run <chain> --set ...` case creating `chain.json` and returning the step's exit code. The
traceability checks also passed: §10 no longer carries the C3.3 row and keeps the `gate`/`script`
row, §17 carries the new Z52 row, and `git status --porcelain` showed changes only under the
deliverables.
