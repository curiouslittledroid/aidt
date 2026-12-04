# Build Results — 07-C5.1: Add the `gate` step type

**Branch:** `07-C5.1`
**Date:** 2026-12-04
**Spec:** `docs/chain-contract.md` §3.2, §8, §10, §11; `design.md` §6, §17 (Z50, Z52, Z55)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Make `gate` a dispatchable chain step so a configured chain can pause at an in-process human approval checkpoint, record the decision in the Z50 four-key shape, and stop the chain at exit 3 when a human denies it.

**Key design decisions:**

| Decision | Why it matters |
|----------|---------------|
| `gate` joins `DISPATCHABLE_STEP_TYPES` (`("workflow", "gate")`) and leaves `STEP_TYPE_OWNER`, which now holds only `{"script": "07-C5.2"}` | The unsupported-step refusal runs before the dry-run branch; if `gate` stayed in the owner table the §3.2 checkpoint plan line would be unreachable (Z55 (d), contract §10's narrowed temporary row). |
| A gate step calls `gates.decide(gate, <derived summary>, approve_all=False, skip=None, deny=None, gate_default=None)` with `noninteractive` left at `None` | A configured chain declares no gate-authority channel (contract §11, Z52 (a)); the checkpoint is reachable only from an interactive terminal and a non-interactive session fails closed inside `decide` (Z55 (a)). No legacy flag is threaded and `STEP_KEYS["gate"]` stays `("id", "gate", "requires")`. |
| The summary is derived by `gate_summary(chain, step, gate)` as `chain <chain> step <id> — checkpoint <gate>` | The declaration stays the closed `id`/`gate`/`requires` shape, so no `summary:` config key was added (Z55 (b)). One function, so engine and tests cannot disagree about the string. |
| `run_chain` gains one keyword seam `decide: Callable[..., gates.GateOutcome] | None = None`, defaulting to `aidw.gates.decide` | Follows the `workflows=` precedent; the "authority is the workflow defaults" claim of Z55 (a) is only provable with a seam a test can capture the exact four authority arguments and returned outcome from. |
| Denial is `state.FAILED` with `EXIT_DENIED = 3` (new constant beside `EXIT_USAGE`/`EXIT_REFUSED`), never a sixth status | The five `aidw/state.py` status constants stay; §10's exit-3 row is the chain layer's code, and `state.SKIPPED`/`skip_reason` are C5.2's seat (Z55 (c)). |
| The record row is saved `running` with `started_at` **before** `decide` is called, then `ended_at` and the mapping after | A process killed at the prompt leaves a `running` row on disk, so `--resume` re-runs it rather than treating it as success (contract §8, Z50). |
| `row.gate` is built from `gates.GateOutcome` (`name`/`approved`/`mechanism`/`detail`) via `gate_mapping`, never `dataclasses.asdict(state.GateRecord)` | `state.GateRecord`'s `decision`/`at` are the workflow run record's vocabulary; the Z50 mapping is what a chain row carries. |
| Three rows join the one `MESSAGES` table — `gate` (`gate:   <name> [<mechanism>]`, three spaces like the workflows), `gate_denied` (stderr) and `gate_plan` (`chain:  plan  <id>  gate  <name>  (checkpoint; nothing is prompted)`) | No sixth inline format; C6.2 pins the bytes later, and `gates.decide` still prints the header, summary and prompt itself. |
| `--dry-run` branches on `step.type == "gate"` before the `workflow`/`args` plan row and never calls `decide` | Contract §3.2/§11: the checkpoint is named in the plan, nothing is prompted, no record is written, exit 0. |

**Where it fits in the roadmap:** Phase 07 (Configurable chains), task C5.1. It builds on C4.1's chain record (the `ChainStepRow.gate` seat landed there), C4.2's engine and dispatch loop, C4.3's preconditions and C3.1's loader/contract; the preflight row Z55 settled the authority, summary and record/output shape. It is the predecessor of C5.2 (`script` steps and `<step>.output.<key>`, the only remaining `STEP_TYPE_OWNER` entry), C5.3 (per-step `gates:` policy on a `workflow` step), C6.1 (`--resume`/`--from`, which re-runs the `running` gate row this task leaves on disk) and C6.2 (byte-pinned operator messages, which pins these three `MESSAGES` rows).

**Scope:** `aidw/workflows/chain.py` gains the `gate` dispatch branch, the `decide` seam, `EXIT_DENIED` and three `MESSAGES` rows; `design.md` §17 records the implementation as Z56; `tests/test_chain_gate_step.py` is new and `tests/test_chain_workflow.py`'s temporary-refusal assertions are re-baselined. It deliberately stops short of `script` steps, per-step `gates:` compilation, resume/`--from`, byte-pinned message strings, `aidw gate run` as a step type, and any change to `aidw/gates.py`, `aidw/state.py`, `docs/chain-contract.md` or `docs/schema/aidw-config.schema.json`.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/task-prompts/07-C5.1-prompt.md` | Created | The task prompt for this task (authored by the task-prompt stage; already committed on this branch ahead of the implementation). |
| `tests/test_chain_gate_step.py` | Created | 12 tests for the gate branch: approved (with the pre-`decide` `running` row observable on disk), denied at exit 3, non-interactive fail-closed, interactive Enter approving as `human-default`, mechanism recording, unmet `requires:` never prompting, dry-run printing the checkpoint without deciding, the four-key mapping, the derived summary, the missing-gate-name fail-closed path, a real-CLI dry run and a seeded property test. |
| `aidw/workflows/chain.py` | Modified | Moves `gate` into `DISPATCHABLE_STEP_TYPES` and out of `STEP_TYPE_OWNER` (leaving `script`), adds `EXIT_DENIED`, `gate_summary`/`gate_mapping`/`_run_gate_step`, the `decide` keyword seam on `run_chain`, the dry-run checkpoint branch and three `MESSAGES` rows. |
| `design.md` | Modified | Adds §17 row Z56 recording the implementation, the `decide` seam choice and the record/output shape; no further row beyond Z55's decisions was needed. |
| `tests/test_chain_workflow.py` | Modified | Re-baselines the two temporary-refusal assertions (`DISPATCHABLE_STEP_TYPES == ("workflow", "gate")`, owner table `{"script": "07-C5.2"}`, `script`-only refusal case), adds a gate-step denial test and extends the purity test with a `gate` step. |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 1ms`, exit 0) |
| Test | `uv run --frozen pytest` (via `aidw gate run suite`) | ✅ Pass (`3117 passed in 59.01s`) — **cited from `aidw gate`, not run here**: gate `suite`, tree `c091be82d8dd`, stage `update-traceability`, 2026-12-04T08:24:07Z, `reused: … [scope excludes: docs/architecture, docs/implementation-results, docs/task-prompts, docs/tasks]` |
| Doctor | `uv run --frozen aidw doctor` (via `aidw gate run doctor`) | ✅ Pass (`26 checks: 0 failed, 2 warning(s)`) — warnings are the dirty working tree and a missing `.mcp.json`; gate `doctor`, tree `c091be82d8dd`, stage `record-implementation-results`, 2026-12-04T08:25:47Z |
| Agents validate | `uv run --frozen aidw agents validate --strict` (via `aidw gate run agents`) | ✅ Pass (`11 agent config(s): 0 error(s), 0 warning(s)`) — gate `agents`, tree `c091be82d8dd`, stage `record-implementation-results`, 2026-12-04T08:25:49Z |
| Prompts check | `uv run --frozen aidw prompts check` (via `aidw gate run prompts`) | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) — gate `prompts`, tree `c091be82d8dd`, stage `record-implementation-results`, 2026-12-04T08:25:49Z |
| Whitespace | `git diff --check` | ✅ Pass (no output, exit 0) |

All `aidw gate run` invocations used the scope `--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`. This repo declares **no lint and no build gate** in `AGENTS.md` or `aidw/conventions.md`, so those template rows are omitted rather than filled with an invented command.

The `suite` outcome was **reused**, not re-run: it was recorded earlier in this same run by the `update-traceability` stage against tree `c091be82d8dd`, and the tree is unchanged outside the declared scope (this document is the only file this stage writes, and it lives inside `docs/implementation-results`). The other four gates were run by this stage against the same tree id.

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3117 | ✅ Pass (`3117 passed in 59.01s`, gate `suite`, tree `c091be82d8dd`, stage `update-traceability`, 2026-12-04T08:24:07Z) |

Per-file and per-test counts were **not** obtained: the prompt forbids a second invocation to buy a count, so every row below is covered by this single full-suite run and no separate number is claimed for it.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| Approved checkpoint: the record on disk already shows the gate row `running` with `started_at` when `decide` is called, then `succeeded` + exit 0 + the `gate:` line + the four-key mapping (`test_chain_gate_step.py::test_an_approved_checkpoint_continues_and_records_the_mapping`) | ✅ Pass (part of the 3117-test suite run above) |
| Denied checkpoint: exit 3, row `failed` with `exit_code` 3, mapping recorded, denial line on stderr, no later step dispatched (`::test_a_denied_checkpoint_stops_the_chain_at_exit_3`) | ✅ Pass (part of the suite run above) |
| Non-interactive fail-closed reaches the same exit-3 path (`::test_a_noninteractive_session_fails_closed_at_exit_3`) | ✅ Pass (part of the suite run above) |
| Interactive Enter approves via a real `gates.decide` with `mechanism` `human-default` (`::test_pressing_enter_at_an_interactive_prompt_approves`) | ✅ Pass (part of the suite run above) |
| Every mechanism value lands in `row.gate["mechanism"]` (`::test_every_mechanism_lands_in_the_recorded_mapping`) | ✅ Pass (part of the suite run above) |
| An unmet `requires:` stops the step before the checkpoint and never prompts (`::test_a_gate_whose_requires_is_unmet_never_prompts`) | ✅ Pass (part of the suite run above) |
| Dry run prints the checkpoint with its gate name, never calls `decide`, writes nothing, exit 0 (`::test_a_dry_run_prints_the_checkpoint_and_never_decides`) and the real CLI does the same (`::test_the_real_cli_dry_run_prints_the_checkpoint_without_prompting`) | ✅ Pass (part of the suite run above) |
| The recorded mapping is exactly the Z50 four keys and the summary is the derived string (`::test_the_gate_mapping_is_the_z50_four_keys`, `::test_the_summary_is_derived_from_the_chain_and_step`) | ✅ Pass (part of the suite run above) |
| A hand-built gate step with no gate name fails closed (`::test_a_gate_step_without_a_gate_name_fails_closed`) and the seeded property test (`::test_chain_gate_property`) | ✅ Pass (part of the suite run above) |
| Re-baselined `tests/test_chain_workflow.py`: `script`-only refusal at exit 2 with no record, the owner table vs dispatchable set, the gate denial record shape, and engine purity (`::test_an_undispatchable_step_is_refused_at_exit_2_without_a_record`, `::test_the_undispatchable_owner_table_covers_every_undispatchable_type`, `::test_a_gate_step_is_dispatchable_and_a_denial_stops_the_chain`, `::test_the_engine_does_not_mutate_its_inputs`) | ✅ Pass (part of the suite run above) |
| `tests/test_chain_state.py` and `tests/test_chain_registry.py` still pass unchanged | ✅ Pass (part of the suite run above; neither file is in the change set) |
| A real `aidw run <chain> --dry-run` on a chain with a `gate` step prints the checkpoint line and exits 0 with no prompt and no `chains/` directory | ✅ Pass (`::test_the_real_cli_dry_run_prints_the_checkpoint_without_prompting`, part of the suite run above) |
| `design.md` §17 carries the implementation row on the Z49→Z50 pattern (Z56) | ✅ Present in the change set (`design.md` diff, one added row) |

---

## Deviations observed during recording

- **The full test gate was cited rather than re-run** — `aidw gate run suite` returned `reused: gate 'suite' passed for tree c091be82d8dd at 2026-12-04T08:24:07Z by stage 'update-traceability' (3117 passed in 59.01s)` and exited 0 without re-running, because the tree is unchanged outside the declared ignore scope. That is this run's own recorded observation of this content, and it is reported with its origin instead of being re-bought.
- **No lint or build gate exists** — `AGENTS.md` names exactly five gates (`uv sync --frozen`, `pytest`, `doctor`, `agents validate --strict`, `prompts check`) and the repo configures no formatter, type-checker or build step, so the template's Lint/Build rows are omitted rather than invented.
- **No per-file test counts** — the run's summary line reports the suite total only; obtaining per-file numbers would need a second `pytest` invocation, which the stage forbids.

---

## Non-Goals (NOT implemented)

- ❌ C5.2 (`script` step, its artifacts and `<step>.output.<key>`) — `script` is still refused at exit 2 (contract §10's temporary row) and the `step` token family stays unresolvable.
- ❌ C5.3 (per-step `gates:` policy on a `workflow` step) — `engine_supplied`'s four gate parameters stay at their workflow defaults and `gates:` is never compiled.
- ❌ C6.1 (`--resume`/`--from <step-id>`) and C6.2 (byte-pinned operator messages) — the gate lines live in the one `MESSAGES` table but no golden strings are pinned.
- ❌ `aidw gate run` (whole-repo verification, E4.8) as a step type — it stays inside workflows and is deliberately not addressable from a chain (contract §3.4/§12).
- ❌ `aidw/gates.py`, `aidw/state.py`, `docs/chain-contract.md` and `docs/schema/aidw-config.schema.json` — untouched; `docs/chain-contract.md` §3.2/§10 were amended by the Z55 preflight and keep the pinned exit-3 wording **a denied `gate` step**.
- ❌ No pull request opened by this stage — the `/pr` stage owns it.
