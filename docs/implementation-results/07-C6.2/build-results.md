# Build Results — C6.2: Pin the chain's observable contract: messages, exit codes and dry-run text

**Branch:** `07-C6.2`
**Date:** 2026-12-05
**Spec:** `docs/chain-contract.md` §6 (Preconditions and `on_unmet`), §10 (Exit codes), §11 (CLI surface), §13 (Output); `design.md` §8.6 (chain layer invariants I1/I2), §17 (Z66, Z67)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Pin the chain engine's operator-visible contract — the message table's bytes, the
stream each line goes to, the closed exit-code set and the `--dry-run` plan text — so the chain
layer's output is a contract (contract §13) rather than whatever three step types happened to
print.

**Key design decisions**

| Decision | Why it matters |
|----------|---------------|
| `step_failed` is replaced by a new `stopped` row: ``chain `<chain>` stopped: step `<id>` (`<workflow>`) exited <code>.`` | Z66 (2) fixes the bytes and adds the chain name every other refusal already carries; the row is renamed because §13 names the *event*, and `MESSAGES` is module-private with no suite pinning the old key. |
| Both non-zero call sites (`_run_script_step` and the `workflow` dispatch) emit `stopped` with `error=True` | The old row went to stdout, so a denied/failed step's line landed on the wrong stream; every refusal prints to stderr. One row covers every dispatched non-zero step, with `script` filling the workflow slot. |
| The `unmet_end` emission gained `error=True` and is followed by `_say("complete")` on stdout | Z66 (3): decision I2's graceful end is refusal-shaped (stderr) yet still exits 0, and `chain complete.` prints *only* there — never as a success banner after a fully succeeded chain (contract §13 third rule). |
| No step *start* line was added; `MESSAGES` grew no second per-step row | Z52's R7 rule ("one operator-visible line per step") stands unamended — a start line beside the outcome row would print two lines per step and falsify it. The only line naming a step's id, type *and* workflow is the `--dry-run` plan row. |
| `chain complete.` is a `MESSAGES` row like every other line, not a bare `print` | Keeps the one-table/one-function rule (Req 4) exceptionless, so the §13 drift check and `test_the_one_message_point_is_the_only_print_in_the_engine` both hold. |
| `docs/chain-contract.md` needed no correction | All fourteen enumerated §13 cells match the `MESSAGES` values byte for byte once the cells' `<…>` placeholders are read as notation (markdown single-backtick spans cannot carry backticks); no heading moved and the file is untouched. |

**Where it fits in the roadmap:** Phase 07 (Configurable chains), the contract-pinning task of
the C6 group. It depends on C4.2 (`MESSAGES`/`_say`), C5.1–C5.2 (`on_unmet`, the closed exit-code
set), C5.3 (gate decisions) and C6.1 (resume refusals, all rows of the same table); 07-C7.1
depends on it, because the legacy chains' documented vocabulary (`chain stopped:`) and their I2
graceful end are reproduced *through* this contract before `run.py` is deleted.

**Scope:** the engine's message table and its two non-zero call sites, the `on_unmet: end` branch's
stream and its `chain complete.` line, a new contract suite (`tests/test_chain_contract.py`) and
the two graceful-end re-baselines in `tests/test_chain_tokens.py`, plus the `design.md` §17 Z67
implementation row. It deliberately stops short of C7.1's legacy-chain deletions and README
rewrite, C7.2's own `aidw/config.yaml` dogfood, any `run()` signature change, any new step type,
token family or memoization, and any re-baselining of `tests/test_design_doc.py`.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `tests/test_chain_contract.py` | Created | New contract suite: one test per §10 exit-code row, a byte-for-byte `--dry-run` plan golden, purity/fail-closed checks, the §13 table drift check, the one-message-point check and a seeded property run (13 test functions). |
| `aidw/workflows/chain.py` | Modified | `MESSAGES`' `step_failed` row replaced by `stopped` (Z66 (2) bytes), a `complete` row added; both non-zero call sites pass `error=True`; the `unmet_end` emission gained `error=True` and is followed by `_say("complete")` before `return EXIT_OK`. |
| `tests/test_chain_tokens.py` | Modified | The two `on_unmet: end` cases pinned the old stdout stream: their assertions now pin the end line on stderr (one exact single-line assertion in the engine test) and `chain complete.` as the whole stdout side. |
| `design.md` | Modified | §17 gains row **Z67**, recording the implementation and every mechanic Z66 left open (the rename, `complete` as a table row, the placeholder-pattern drift check, the fail-closed statement). |
| `docs/task-prompts/07-C6.2-prompt.md` | Created | The task prompt for this task (committed earlier on the branch by the task-prompt stage). |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 1ms`, exit 0 (lockfile in sync, `uv.lock` untouched) |
| Lint | — | **n/a** — this repo declares no lint gate (`AGENTS.md`: "pytest is the only verification"), so no lint command was invented or run |
| Build | — | **n/a** — this repo declares no build gate (`AGENTS.md` lists no build step), so no build command was invented or run |
| Test | `uv run --frozen pytest` | ✅ **3319 passed** in 64.77s — cited from this run's recorded gate: `reused: gate 'suite' passed for tree 8da477eddbfd at 2026-12-05T07:10:14Z by stage 'update-traceability' (3319 passed in 64.77s (0:01:04))`, same `--ignore` scope as below |
| Doctor | `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)`, exit 0 (warnings: dirty working tree, absent `.mcp.json` — both expected during a run) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)`, exit 0 |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)` (all 18 workflow prompts resolve to toolkit defaults), exit 0 |
| Whitespace | `git diff --check` | ✅ exit 0, no output |

The suite gate was recorded with the four configured write-targets excluded, identical to
`prompts/pr.md`'s scope:

```bash
SCOPE="--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts"
uv run --frozen aidw gate run suite $SCOPE -- uv run --frozen pytest
```

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3319 | ✅ Pass (`3319 passed in 64.77s`; gate `suite`, tree `8da477eddbfd`, stage `update-traceability`, 2026-12-05T07:10:14Z) |
| Contract and chain suites (`tests/test_chain_contract.py`, `test_chain_tokens.py`, `test_chain_workflow.py`, `test_chain_script_step.py`, `test_chain_gate_step.py`, `test_chain_gate_policy.py`, `test_chain_resume.py`) | — | ✅ Pass — included in the single full-suite invocation above; not re-invoked, so no separate count is claimed. `tests/test_chain_contract.py` holds 13 test functions (counted statically). |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| §10's six exit-code rows, each asserting the returned code and the exact line(s) on the correct stream (`test_exit_code_row_1…6`) | ✅ Pass in the full suite |
| `--dry-run` plan golden over a `workflow` + `gate` + `script` chain, byte for byte, writing nothing (`test_the_dry_run_plan_is_byte_for_byte_stable_and_writes_nothing`) | ✅ Pass in the full suite |
| Purity / fail-closed: no mutation of `definition`/`inputs`, no new record on refusal, no refusal on stdout (`test_dispatching_never_mutates_the_definition_or_the_inputs`, `test_every_refusal_leaves_the_records_it_contracts_for`) | ✅ Pass in the full suite |
| `chain complete.` printed only after the graceful end (`test_chain_complete_is_printed_only_after_the_graceful_end`) | ✅ Pass in the full suite |
| Contract §13 reconciled with `MESSAGES`: every §13 row is a table row and `_say` is the only print (`test_every_section_13_output_row_is_a_messages_row`, `test_the_one_message_point_is_the_only_print_in_the_engine`) | ✅ Pass in the full suite |
| Seeded property run (`test_chain_contract_property`, seed `20261220`, 24 runs) | ✅ Pass in the full suite |
| Existing chain suites re-baselined only where needed (`test_chain_workflow`, `test_chain_script_step`, `test_chain_gate_step`, `test_chain_resume`, `test_chain_gate_policy` unchanged; `test_chain_tokens` re-baselined for the stderr stream) | ✅ Pass in the full suite |
| `tests/test_design_doc.py` unchanged and green (`chain complete.`-absent-from-§8.6 pin, §13 pinned phrases) | ✅ Pass in the full suite; file untouched by the change set |
| `docs/chain-contract.md` unchanged (no cell needed byte-accurate reconciliation) | ✅ Verified by `git status` — the file is absent from the change set |
| End-to-end pair (a failing step's stop line on stderr with the code passed through; `on_unmet: end` printing `unmet_end` on stderr then `chain complete.` on stdout) | ✅ Covered by exit-code rows 2 and 3; no manual CLI invocation was run in this stage (it runs no verification beyond the gates) |

---

## Deviations observed during recording

- **The suite gate was cited, not re-run.** `aidw gate run suite` reported
  `reused: gate 'suite' passed for tree 8da477eddbfd … by stage 'update-traceability'` for the
  same content and the same `--ignore` scope, so no second full-suite run was bought. The
  outcome and its origin are recorded above; everything outside the declared scope was unchanged
  between that run and this one.
- **The task prompt's suite list omits `tests/test_chain_tokens.py`.** That file pinned the old
  stdout stream for the two graceful-end cases and had to be re-baselined in this change — the
  gap in the prompt is recorded in `design.md` §17 Z67 rather than in the roadmap entry (which
  `update-roadmap` owns byte-exclusively).
- **No lint or build gate exists.** `AGENTS.md` names five commands and pytest is the only
  verification; the template's example lint/build rows are marked `n/a` with that reason rather
  than filled with a command from another stack.
- **No pull request exists yet.** The PR line carries the not-yet-opened note; `/pr` replaces it
  with the real number when it delivers.

---

## Non-Goals (NOT implemented)

- ❌ C7.1 — deleting `aidw/workflows/run.py`, shipping `chains.example.yaml`, rewriting README's
  `aidw run` section and its legacy I2 example, and touching the three legacy chains' message
  bytes (task prompt, Explicit non-goals)
- ❌ C7.2 — this repo's own `aidw/config.yaml` dogfood (task prompt, Explicit non-goals)
- ❌ Any workflow `run()` signature change (task prompt, Explicit non-goals)
- ❌ Any new step type or new token family (task prompt, Explicit non-goals)
- ❌ Memoization of any kind (task prompt, Explicit non-goals; contract §12's boundary unchanged)
- ❌ Re-baselining `tests/test_design_doc.py`, or adding `chain complete.` to `design.md` §8.6
  (task prompt, Explicit non-goals and Traps)
- ❌ A per-step *start* line (Z66 (1); contract §13 first rule)
- ❌ Any commit, push or pull request from this stage — `/pr` owns delivery

---

## Deliverables Checklist

- [x] `aidw/workflows/chain.py` — `stopped` and `complete` rows, `error=True` at both stop call
      sites and on `unmet_end`, `_say("complete")` after the graceful end only
- [x] `design.md` §17 — implementation row Z67
- [x] `docs/chain-contract.md` §13 — untouched; no cell needed byte-accurate reconciliation
- [x] `tests/test_chain_contract.py` — new (13 test functions: six exit-code rows, the dry-run
      golden, purity/fail-closed, the §13 drift check, the one-message-point check, the property run)
- [x] `tests/test_chain_workflow.py` — unchanged; its assertions do not pin the old `step_failed` bytes
- [x] `tests/test_chain_tokens.py` — re-baselined for the graceful end's stderr stream
