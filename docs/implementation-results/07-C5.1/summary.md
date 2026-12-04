# Summary — 07-C5.1: Add the `gate` step type

A human-readable account of what this change is for, what it does, what it deliberately leaves
out, and what was actually verified. Every statement below is taken from the build results
beside this file (`build-results.md`) and the task prompt; the build results remain the
authority on what was done and on every verification outcome.

## 1. The problem it was solving

`docs/chain-contract.md` §3.2 has always described a `gate` step as a standalone human approval
checkpoint inside a configured chain: the chain calls `gates.decide`, prints the same
`gate:   <name> [<mechanism>]` line a workflow prints, and pauses. The chain loader (C3.1)
accepted that step type from the start, but the engine (C4.2) could not dispatch it. A chain
declaring a `gate` step was refused at exit 2 before any chain record existed, recorded as a
**temporary** row in §10, and the roadmap successor C5.2 was expected to delete what was left of
that row.

That gap was not merely a missing branch. A config that is legal at load time (C3.1 validates
all three step types) would fail at run time with a refusal naming a later task, so a repo could
not declare the checkpoint the contract promised it. And the shape of the step, once
dispatcheable, had to answer questions the contract deliberately left to the preflight: a
`gate` step's declared key set is the closed `id`/`gate`/`requires` shape, so there is no field
to say *what* is being approved and no `summary:` key to pass through; `gates.decide` requires a
`summary` positional and a set of authority arguments that `run_chain` did not have; and the
record vocabulary — the Z50 four-key mapping — is not the run record's `state.GateRecord`.

The 07-C5.1 preflight (design §17 Z55) settled those questions before implementation: a
configured chain has **no** gate-authority channel, so a `gate` step uses the workflow defaults
and is reachable only from an interactive terminal; the summary is **derived** from the chain
and the step rather than configured; and both the record and the operator output reuse existing
vocabularies instead of inventing new ones. This task implements that decision.

## 2. The core idea

The central decision is that a `gate` step's authority is **the workflow defaults, unchanged and
unreachable from config**. The step calls `gates.decide` with `approve_all=False`, `skip=None`,
`deny=None` and `gate_default=None`, and deliberately does *not* supply `noninteractive`, so the
real TTY detection applies. That single choice makes the rest follow: a checkpoint is
interactive-only, a non-interactive session fails closed exactly as `gates.decide` already
does, no legacy `--yes`/`--skip-gates`/`--deny-gates`/`--gate-default` flag is threaded into a
configured chain, and no declarative approval surface is added to the step's closed key set.

Because the authority is a set of values the engine supplies rather than reads. The draft of the
prompt noted the engine had no `gates=` seam — the `workflows=` parameter was the precedent — so
the task chose a single keyword seam, `decide: Callable[..., gates.GateOutcome] | None = None`
on `run_chain`, defaulting to `aidw.gates.decide`, rather than monkeypatching a module binding.
The recorded reason is provability: only a seam lets a test capture the exact four authority
arguments and the returned outcome, which is what makes the "authority is the workflow
defaults" claim testable at all. Two competing options were rejected and are recorded: threading
the legacy flags in (which would give a configured chain's workflow gates and its `gate` steps
two different authority channels, and would let an operator believe a gate had been approved
when nothing asked), and a per-step declarative approval key (which would reopen C3.1's closed
`STEP_KEYS` allowlist, the schema's `$defs`, and drift-checked target-repo documentation).

The second idea, smaller but load-bearing, is that `gate` had to leave
`STEP_TYPE_OWNER` in the same change that added it to `DISPATCHABLE_STEP_TYPES`. The
unsupported-step refusal runs *before* the `--dry-run` branch, so if `gate` had stayed in the
owner table the checkpoint plan line would have been unreachable and a dry run would have
refused a step the engine dispatches.

## 3. What was built, piece by piece

**Dispatch.** In `aidw/workflows/chain.py`, `DISPATCHABLE_STEP_TYPES` becomes
`("workflow", "gate")` and `STEP_TYPE_OWNER` holds only `{"script": "07-C5.2"}`. The two move
together and a test pins them against each other, because the refusal path and the dispatch path
must agree on the same set. The practical effect is that `undispatchable_step` now refuses only
`script`, narrowing §10's temporary row (which C5.2 will delete) rather than deleting it early.

**The gate branch.** `_run_gate_step` is the new seat of the checkpoint. It derives the
summary with `gate_summary(chain, step, gate)` — `chain <chain> step <id> — checkpoint <gate>`
— and builds the record mapping with `gate_mapping`, which copies `name`/`approved`/
`mechanism`/`detail` off `gates.GateOutcome`. Both are small functions for a reason: the engine
and the tests cannot disagree about the summary string, and `GATE_MAPPING_KEYS` pins the four
keys so the mapping can never drift into `dataclasses.asdict(state.GateRecord)`, whose
`decision`/`at` names belong to the workflow run record. The step keeps `run_id` and `args` at
`None` throughout, because a gate runs no workflow and resolves no arguments.

**The record, written in the right order.** The row is saved `running` with `started_at` **before**
`decide` is called, mirroring the `workflow` branch's pre-dispatch save, and `ended_at` plus the
mapping are written by the outcome save. This ordering is the point of the design: a process
killed at the prompt leaves a `running` row *on disk*, which §8 and the Z50 invariant say is
re-run by `--resume` rather than mistaken for success. Approval sets `state.SUCCEEDED` and exit
0 and continues to the next step; denial sets `state.FAILED`, `exit_code` 3 and returns.

**Exit codes and status.** `EXIT_DENIED = 3` joins `EXIT_USAGE`/`EXIT_REFUSED` in `chain.py` and
matches §10's "a denied `gate` step" row. No sixth status is introduced: the five
`aidw/state.py` constants stay, and `state.SKIPPED`/`skip_reason` are left for C5.2,
which owns skipping rather than denying.

**Operator output.** Three rows join the engine's one `MESSAGES` table: `gate`
(`gate:   <name> [<mechanism>]`, the same three-space format the workflows print), `gate_denied`
on stderr, and `gate_plan` for the dry run
(`chain:  plan  <id>  gate  <name>  (checkpoint; nothing is prompted)`). Nothing is printed
inline — a sixth inline `print` is how the three step types' stop lines would drift, and C6.2
owns pinning those bytes later. `gates.decide` itself still prints the header, summary and
prompt; the engine adds only the outcome and denial lines.

**Dry run.** The plan loop branches on `step.type == "gate"` before the `workflow`/`args` plan
row, prints the checkpoint with its gate name, never calls `decide`, writes no record and no
directory, and exits 0. Precondition evaluation stays ahead of the checkpoint in the shared
loop, so a gate step with an unmet `requires:` never prompts and leaves its row `planned`.

**Tests and traceability.** `tests/test_chain_gate_step.py` is new and asserts the properties
above, including the one moment the pre-`decide` save is observable (the `running` row visible
from inside the fake `decide`), a real interactive `gates.decide` reached by pressing Enter
(recorded as `human-default`, the only approval path under the Z55 defaults), every mechanism
value landing in the record, and a seeded property test. `tests/test_chain_workflow.py` is
**re-baselined rather than softened**: the `gate` case leaves the refusal parametrize list, the
dispatchable set and owner table assertions are updated, `script`-only refusal is proven at exit
2 with no record, a denial record shape is added, and the purity test gains a `gate` step.
`design.md` §17 records the implementation as Z56 on the Z49→Z50 pattern, covering the seam
choice and the record/output shape; it explicitly states that no further row beyond Z55's
decisions was needed.

## 4. What it deliberately did not do

- **C5.2 — the `script` step, its artifacts and `<step>.output.<key>`.** Left as a separate
  task, so `script` is still refused at exit 2 with one message naming the step id, its type and
  the owning task, and the `step` token family stays unresolvable. Removing that refusal here
  would mean dispatching something this build cannot honour.
- **C5.3 — per-step `gates:` policy on a `workflow` step.** `engine_supplied`'s four gate
  parameters stay at their workflow defaults and `gates:` is never compiled. §7.2 assigns that
  policy to the `workflow` step, and this task does not pre-empt it.
- **C6.1 — `--resume`/`--from`.** The engine leaves a `running` row on disk precisely so C6.1
  can re-run it; the resume mechanics themselves are not built here.
- **C6.2 — byte-pinned operator messages.** The three new lines live in the one `MESSAGES` table
  but no golden strings are pinned. The formats are stable and centralised, which is what C6.2
  needs, without this task claiming the pin.
- **`aidw gate run` (whole-repo verification) as a step type.** It stays inside workflows and is
  deliberately not addressable from a chain (§3.4/§12): a chain gate records a decision and
  nothing else.
- **No changes to `aidw/gates.py`, `aidw/state.py`, `docs/chain-contract.md` or
  `docs/schema/aidw-config.schema.json`.** The §3.2 and §10 amendments had already been applied
  by the Z55 preflight, including the pinned exit-3 wording **a denied `gate` step**; this task
  moves neither again. The schema and the two modules were not needed and were not touched.
- **No pull request.** The `/pr` stage owns opening it.

## 5. Verification

The recording stage ran the repo's five declared gates and recorded all five as passing, against
one tree id, `c091be82d8dd`. `uv sync --frozen` passed (`Checked 19 packages in 1ms`, exit 0),
`uv run --frozen pytest` passed with `3117 passed in 59.01s`, `uv run --frozen aidw doctor`
passed with 26 checks and 0 failures (2 warnings: the dirty working tree and a missing
`.mcp.json`), `uv run --frozen aidw agents validate --strict` passed with 11 configs and 0
errors or warnings, and `uv run --frozen aidw prompts check` passed with 0 errors or warnings.
`git diff --check` reported no whitespace problems. Each gate went through `aidw gate run` with
the ignore scope covering the documents other stages write
(`docs/implementation-results`, `docs/architecture`, `docs/tasks`, `docs/task-prompts`).

Two honesty notes belong with those numbers. First, the `suite` result was **reused, not
re-run**: `aidw gate run suite` returned that the gate had already passed for tree
`c091be82d8dd` at 2026-12-04T08:24:07Z by the `update-traceability` stage, exited 0 without
re-executing, and the recording stage reports it with its origin rather than buying it twice.
The other four gates were run by the recording stage against the same tree. Second, the repo
declares **no lint and no build gate** in `AGENTS.md` or `aidw/conventions.md`, so those
template rows are omitted rather than filled with an invented command, and no per-file or
per-test counts are claimed: obtaining them would require a second `pytest` invocation, which
the stage forbids. Every task-specific gate row is therefore recorded as covered by that single
full-suite run rather than with a separate number.

On the task-specific side, every row is recorded as passing as part of that suite: the approved
checkpoint (including the on-disk `running` row observed from inside `decide`, then `succeeded`,
exit 0, the `gate:` line and the four-key mapping); the denied checkpoint at exit 3 with a
`failed` row, `exit_code` 3, the mapping on disk, the denial line on stderr and no later step
dispatched; the non-interactive fail-closed path reaching the same exit 3; the real interactive
Enter approving as `human-default`; every mechanism value landing in `row.gate["mechanism"]`; an
unmet `requires:` stopping the step before the checkpoint without prompting; the dry run printing
the checkpoint with its gate name, never deciding, writing nothing and exiting 0 — proven both
through the engine and through a real `aidw run <chain> --dry-run`; the mapping being exactly the
Z50 four keys and the summary being the derived string; a hand-built gate step with no gate name
failing closed; and the seeded `test_chain_gate_property` sweep. The re-baselined
`tests/test_chain_workflow.py` assertions (the `script`-only refusal at exit 2 with no record,
the owner table against the dispatchable set, the gate denial record shape, and engine purity)
are also recorded as passing, as are `tests/test_chain_state.py` and `tests/test_chain_registry.py`,
neither of which is in the change set. `design.md` §17 is recorded as carrying the Z56 row.

No gate failed and no row was recorded as `unverified`. The only limits on the verification are
the two stated above: one reused gate result, and the absence of a lint/build gate and of
per-file counts in this repository and this stage.
