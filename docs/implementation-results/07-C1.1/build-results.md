# Build Results — C1.1: Write the chain contract and shrink design §8.6 to a pointer

**Branch:** `07-C1.1`
**Date:** 2026-12-01
**Spec:** `design.md` §§8.6, 12.1, 12.5, 14, 17; `docs/tasks/07 - Configurable chains.md`
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Fix the configuration-driven chain vocabulary in one authoritative contract document and reduce `design.md` §8.6 to the three invariants the chain layer must preserve plus a pointer to that contract.

| Decision | Why it matters |
|----------|---------------|
| The chain contract is `docs/chain-contract.md`, with step types, records, tokens, exit codes, resume/from, gate authority and the memoization boundary fixed in one place | Every later phase-07 task (C2–C7) implements the same vocabulary instead of inventing a synonym; a change to a term is an amendment to this document, not a code-local reinterpretation. |
| The three step types (`workflow`, `gate`, `script`) are hardcoded in AIDT; a repo cannot declare a fourth, and `script` is the only escape hatch | A vocabulary a repo can extend cannot be validated, recorded or resumed by the toolkit. |
| `design.md` §8.6 keeps only I1 (only `approve-followups` approvable by default), I2 (a review that published nothing ends the chain at exit 0) and H3.3 (exactly one roadmap tick per cycle) | These were each bought with a live failure; keeping them beside the pointer prevents a chain definition from re-deciding them. |
| `docs/target-repo-config.md` withdraws the claim that `workflows:` lets a repo add its own workflow | The registry never allowed a repo-added workflow; a new behaviour is a `script` step of a chain, not a config-declared workflow. |
| Nine new `design.md` §17 rows (`Z28`–`Z36`) each name their contract-document section and cite `07-C1.1` phase-qualified | Preserves the append-only decision log and avoids the existing `C1.1` collision with phase 01's `Z15`. |

**Where it fits in the roadmap:** First task of Epic C1 in phase 07 (Configurable chains). It depends on the phase file's fixed vocabulary and on the existing design decisions I1/I2/H3.3; every later task in C2 (config location/version), C3 (chain registry), C4–C6 (engine, gate/script steps, resume/from) and C7 (delete the hardcoded chains) cites this contract document as its vocabulary. It does not implement any chain behaviour.

**Scope:** Documentation and its drift tests only: a new contract document, the §8.6 pointer, the §14 `aidw run` usage line, nine §17 rows, the `workflows:` promise withdrawal, and re-baselined design/target-config doc tests. It deliberately stops short of production code: no `aidw/*.py` edit, no `chains.example.yaml`, no CLI change, and the three hardcoded chains in `aidw/workflows/run.py` remain until C7.1.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/chain-contract.md` | Created | Authoritative contract for config-declared chains: step types and their execution/record/failure semantics, chain record, typed atomic tokens, exit-code table, `--resume`/`--from` rule, gate-authority rule, and the script/verification memoization boundary. |
| `design.md` | Modified | §8.6 reduced to a pointer plus I1/I2/H3.3; §14 `aidw run` usage line moved to the config-driven `--list`/`<chain> --set`/`--resume`/`--from`/`--dry-run` shape; nine append-only §17 rows added (`Z28`–`Z36`). |
| `docs/target-repo-config.md` | Modified | `workflows` row no longer promises a repo may add its own workflow; it states the map only overrides the five coded workflows and points new behaviour at a chain's `script` step. |
| `tests/test_design_doc.py` | Modified | Re-baselined §8.6/§17 pins, added contract-document coverage checks, per-step-type execution/record/failure assertions, one-row-per-decision matching by task id plus filename, and cited-section resolution checks. |
| `tests/test_target_repo_config_doc.py` | Modified | Asserts the withdrawn "add its own workflow" promise is gone while the existing defaults/example pins still resolve, and that a repo-declared workflow name has no entry point. |
| `docs/task-prompts/07-C1.1-prompt.md` | Created | Task prompt authored and committed by the workflow before implementation; it is the source of the task's scope and non-goals. |

---

## Verification Results

### Top-level verification

All gates were run through `aidw gate run` with the same scope: `--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`.

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass — `Checked 19 packages in 0.45ms` (gate `install`, tree `b2a36a67c42c`, stage `record-implementation-results`, 2026-12-01T12:35:04Z) |
| Test | `uv run --frozen pytest` | ✅ Pass — `2731 passed in 55.81s` (cited from gate `suite`, tree `b2a36a67c42c`, stage `update-traceability`, 2026-12-01T12:32:57Z; reused for this same tree and scope, not re-run) |
| Doctor | `uv run aidw doctor` | ✅ Pass — `25 checks: 0 failed, 2 warning(s)` (gate `doctor`, tree `b2a36a67c42c`, stage `record-implementation-results`, 2026-12-01T12:35:12Z) |
| Agents validate | `uv run aidw agents validate --strict` | ✅ Pass — `11 agent config(s): 0 error(s), 0 warning(s)` (gate `agents-validate`, tree `b2a36a67c42c`, stage `record-implementation-results`, 2026-12-01T12:35:11Z) |
| Prompts check | `uv run aidw prompts check` | ✅ Pass — `resolved repo prompts: 0 error(s), 0 warning(s)` (gate `prompts-check`, tree `b2a36a67c42c`, stage `record-implementation-results`, 2026-12-01T12:35:15Z) |
| Whitespace | `git diff --check` | ✅ Pass — no output, exit 0 |

The two doctor warnings are the existing `git` warning (`branch 07-C1.1, dirty working tree`) and the missing optional `.mcp.json`; neither is a failure and neither is introduced by this task.

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 2731 | ✅ Pass (`2731 passed in 55.81s`) |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `uv run --frozen pytest tests/test_design_doc.py tests/test_target_repo_config_doc.py` | ✅ Pass — `98 passed in 0.77s` (gate `task-tests`, tree `b2a36a67c42c`, stage `record-implementation-results`, 2026-12-01T12:35:20Z) |
| Contract-document coverage (step types × execution/record/failure, tokens, exit codes, resume/from, gate authority) | ✅ Pass — covered by the task-scoped run above |
| `design.md` §8.6 is a pointer naming `docs/chain-contract.md` and keeps I1/I2/H3.3 | ✅ Pass — covered by the task-scoped run above |
| Each new `07-C1.1` §17 row names its contract-document section | ✅ Pass — covered by the task-scoped run above |
| `docs/target-repo-config.md` no longer promises a repo-added workflow | ✅ Pass — covered by the task-scoped run above |
| No production changes (`git diff --name-only main` limited to the five deliverables plus the workflow-authored prompt) | ✅ Pass — observed change set is exactly `docs/chain-contract.md`, `design.md`, `docs/target-repo-config.md`, `docs/task-prompts/07-C1.1-prompt.md`, `tests/test_design_doc.py`, `tests/test_target_repo_config_doc.py` |

---

## Deviations observed during recording

- **No lint or build gate is configured** — the repo's own `AGENTS.md` gate list contains neither `lint` nor `build`, so no lint command and no `uv build` command were run. The template's example `Build` row was therefore deleted rather than invented.
- **The full suite was cited, not re-run** — `aidw gate run suite` reported `reused: gate 'suite' passed for tree b2a36a67c42c at 2026-12-01T12:32:57Z by stage 'update-traceability' (2731 passed in 55.81s)` for this same tree and scope. The task-scoped suite was run once more because the task prompt names it as its own gate.

---

## Non-Goals (NOT implemented)

- ❌ C2.1 (the `aidw.config.yaml` pointer) and C2.2 (`schema_version: 2` + the `chains:` gate) — the contract describes them; neither the pointer resolution nor the schema bump is implemented here.
- ❌ C3.1 (`aidw/chain_registry.py` validator) and every C4/C5/C6 task (engine, gate/script steps, resume/from) — no production code is added.
- ❌ C7.1 (delete `aidw/workflows/run.py`; ship `chains.example.yaml`) — the three hardcoded chains remain in place.
- ❌ A drift test for the contract document against code — there is no chain code yet; the engine tasks own that.
- ❌ No CLI behaviour change, no `chains.example.yaml`, and no `aidw/*.py` edit.
- ❌ No commit, push, or pull request — the `/pr` stage owns delivery.

---

## Human Reviewer Checklist

- [ ] `docs/chain-contract.md` reads as the single source of the fixed vocabulary and does not introduce a step type, token form or exit code beyond the phase file's table.
- [ ] `design.md` §8.6 contains no old hardcoded-chain prose and keeps I1/I2/H3.3 verbatim in intent.
- [ ] Each `Z28`–`Z36` row is append-only, cites `07-C1.1`, and names its contract-document section.
- [ ] The `workflows:` row withdrawal is honest and does not assert chain behaviour that is not yet implemented.
- [ ] The recorded gate outcomes match the `aidw gate` lines quoted above.
