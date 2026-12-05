# Build Results — 07-C5.3: Add per-step gate policy with the protected-gate rule

**Branch:** `07-C5.3`
**Date:** 2026-12-05
**Spec:** `docs/chain-contract.md` §3.1 `workflow` step, §7.2 Per-step gate policy, §7.3 The protected-gate rule, §10 Exit codes; `design.md` §6, §8.6, §17 (Z34, Z47, Z48; Z62)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** make a `workflow` step's `gates:` policy a validated, load-time-enforced part of the chain contract, so `approve`/`deny`/`ask` compile into the gate sets the workflows already accept and a protected-gate approval is refused unless the repo-wide `allow_unattended_gates: true` lever licenses it.

Key design decisions (recorded in `design.md` §17 Z62):

| Decision | Why it matters |
|----------|---------------|
| `approve` compiles to `skip_gates` uniformly for all four gates, never `approve_all=True` | `approve_all` would approve gates the step never named, which is the §8.6 I1 widening this task exists to prevent; I1's mechanism is recorded as `--skip-gates approve-followups` |
| Both new refusal kinds are one `Issue(ERROR, …)` per offending gate on the bare `chains.<chain>.steps[i].gates` seat | Matches `_parse_gates`' existing name rows; the two messages need distinct fragments so the §3.1 table can key a row by seat plus fragment |
| The protected-gate rule calls the shared `approved_protected_gates` predicate, never a second spelling | The loader's exit-2 refusal and `aidw doctor`'s WARN cannot drift |
| The lever is read with `getattr(config, "allow_unattended_gates", None) is True` | Only the literal `True` licenses (`False`/`None`/absent refuse, Z48), and `SimpleNamespace(chains=…)` stand-ins in `tests/test_chain_script_step.py` keep working instead of raising `AttributeError` |
| A licensed protected-gate approval is silent in the chain-layer transcript; `approve: approve-followups` alone prints the `chain:  auto-approving …` line through `MESSAGES` | §7.3 ties that line to I1's reproduction; the licensed path's operator signal is doctor's WARN and its audit trail is the workflow's own `--skip-gates <gate>` record |
| The check lives in `load_chains`, the one pre-engine validation point | A refused chain never reaches `run_chain` and never writes a chain record (§10); an engine-side check would run after the record exists |

**Where it fits in the roadmap:** 07-C5.3 completes the gate-authority half of phase 07's configurable-chain work. It depends on C4.2 (the chain engine's dispatch and `dispatch_keywords` path) and C3.4 (the `allow_unattended_gates` lever and the shared protected-gate predicate), and builds on C5.1/C5.2's step types. C6.1 (`--resume`/`--from`) and C6.2 (byte-pinned messages and dry-run text) build on it. The roadmap entry `C5.3. Add per-step gate policy with the protected-gate rule` is ticked by the `update-roadmap` stage, not by this one.

**Scope:** `aidw/chain_registry.py` (value validation, protected-gate refusal, tolerant lever read), `aidw/workflows/chain.py` (pure policy compilation and the followups-only auto-approval line), `aidw/doctor.py` (docstrings only, behaviour unchanged), `docs/chain-contract.md` §3.1 (two refusal rows and one sentence), `docs/schema/aidw-config.schema.json` (the `gates` node description), `design.md` §17 (Z62), a new `tests/test_chain_gate_policy.py`, and three re-baselined test files. It deliberately stops short of C6.1 and C6.2, changing no workflow `run()` signature, no `aidw/gates.py`/`gates.decide` behaviour, no stage id, `when=` token, config key, prompt, agent id or CI gate, and leaving `aidw/workflows/run.py`, the legacy flags and `tests/test_run_workflow.py` untouched.

---

## Files Changed

Working tree relative to `main` (`8e2a435` plus the branch commit `a33705d`), including the untracked new test file.

| File | Action | Description |
|------|--------|-------------|
| `tests/test_chain_gate_policy.py` | Created | The C5.3 proof suite: the 4×3 matrix against captured `run()` keywords, never-`approve_all`, deny-beats-approve at exit 3, the followups-only auto-approve line, licensed silence, purity/no-mutation, fail-closed exit 2 with no record, dry run unchanged, and seeded compile/load property sweeps. |
| `docs/task-prompts/07-C5.3-prompt.md` | Created (committed) | The task prompt, including the prompt-fixed seat and message-fragment decisions. |
| `aidw/chain_registry.py` | Modified | `GATE_POLICIES`; value validation in `_parse_gates`; protected-gate refusal via `approved_protected_gates`; tolerant lever read in `load_chains`; `_HasChains` exposes the lever. |
| `aidw/workflows/chain.py` | Modified | `compile_gate_policy` builds fresh `skip_gates`/`deny_gates` from one step's mapping; dispatch hands them through `dispatch_keywords`; the `auto_approving` message and `ANNOUNCED_AUTO_APPROVALS` keep the line followups-only. |
| `aidw/doctor.py` | Modified | Docstrings only — the `chains` line now describes the loader refusal and licensed-only WARN; no behaviour change. |
| `docs/chain-contract.md` | Modified | §3.1 gains the invalid-value and unlicensed-protected-approval rows plus the sentence naming §7.2/§7.3 as the prose homes; §7.2/§7.3 prose is unchanged. |
| `docs/schema/aidw-config.schema.json` | Modified | The `gates` node description records that values and the protected-gate rule are enforced at load by 07-C5.3. |
| `design.md` | Modified | §17 gains the Z62 implementation row. |
| `tests/test_chain_registry.py` | Modified | Re-baselined `VALID_CHAINS`/`_load` to declare the lever, with an `_unlicensed` helper; new value and protected-gate refusal cases; predicate non-mutation. |
| `tests/test_doctor.py` | Modified | The three C3.4 WARN cases moved to a licensed config; a new unlicensed-protected-approval FAIL case pins the loader-refusal path. |
| `tests/test_chain_contract_tables.py` | Modified | Re-baselined counts: 46 → 48 rows and §3.1 15 → 17 for the two new refusal rows. |

---

## Verification Results

All rows are from this recording run, against tree `62e2545685bc`, with the workflow's declared scope `--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 0.45ms`; gate `sync`, tree `62e2545685bc`, 2026-12-05T04:10:44Z) |
| Test | `uv run --frozen pytest` | ✅ Pass (`3262 passed in 56.36s`; **cited, not re-run** — gate `suite`, tree `62e2545685bc`, 2026-12-05T04:10:14Z, stage `update-traceability`, same command and same scope: `aidw gate` printed `reused: gate 'suite' passed …`) |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`26 checks: 0 failed, 2 warning(s)` — dirty working tree and absent `.mcp.json`; gate `doctor`, tree `62e2545685bc`, 2026-12-05T04:10:50Z) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass (`12 agent config(s): 0 error(s), 0 warning(s)`; gate `agents-validate`, tree `62e2545685bc`, 2026-12-05T04:10:50Z) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`; gate `prompts-check`, tree `62e2545685bc`, 2026-12-05T04:10:50Z) |
| Whitespace | `git diff --check` | ✅ Pass (no output, exit 0) |
| Lint | — | **unverified** (this repo configures no linter, formatter or type-checker; `AGENTS.md` §Tests: pytest is the only verification and none is to be added) |
| Build | — | **unverified** (this repo's gate list in `AGENTS.md` names no build command; there is no packaging gate to run) |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3262 | ✅ Pass (`3262 passed in 56.36s`; cited from gate `suite`, tree `62e2545685bc`, 2026-12-05T04:10:14Z, stage `update-traceability`) |

Per-file counts for the touched suites are not reported: the full suite was cited rather than re-run, so this run's output carries no per-file summary, and re-running a subset to obtain one is exactly what the recording stage forbids. The touched suites are inside that single full-suite invocation.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| The 4×3 matrix: `approve` → `skip_gates`, `deny` → `deny_gates`, `ask` → neither, asserted against the keywords a captured `run()` receives | ✅ Covered (`tests/test_chain_gate_policy.py::test_each_gate_and_policy_compiles_into_the_expected_sets`, `::test_the_compiled_order_is_gate_names_order_not_declaration_order`) |
| `approve` never compiles to `approve_all`; deny beats approve through the real `gates.decide` at exit 3 | ✅ Covered (`::test_approve_is_never_compiled_to_approve_all`, `::test_deny_beats_approve_and_the_gate_is_refused_at_exit_3`, `::test_ask_leaves_the_workflows_own_gate_behaviour_intact`) |
| Each protected gate refused without the lever, one issue naming the gate and the lever; `approve-followups` never refused; `deny`/`ask` accepted on all four | ✅ Covered (`tests/test_chain_registry.py::test_approving_each_protected_gate_without_the_lever_is_refused`, `::test_approve_followups_is_never_refused_by_the_protected_gate_rule`, `::test_deny_and_ask_are_accepted_on_every_gate_including_the_protected_three`) |
| Only the literal `True` licenses; `False`/`None`/absent refuse; a config without the attribute is unset, not `AttributeError` | ✅ Covered (`::test_only_the_literal_true_licenses_a_protected_approval`, `::test_a_config_without_the_lever_attribute_is_unset_not_an_attribute_error`) |
| A `gates:` value outside `approve`/`deny`/`ask` is refused on the bare gates seat, distinct from the protected-gate refusal | ✅ Covered (`::test_a_gates_value_outside_the_three_policies_is_refused`, `::test_the_two_gates_refusal_kinds_share_the_seat_but_never_the_message`) |
| The `chain:  auto-approving …` line prints exactly once for `approve: approve-followups`, never for a licensed protected approval | ✅ Covered (`tests/test_chain_gate_policy.py::test_approve_followups_prints_the_auto_approving_line_exactly_once`, `::test_a_licensed_protected_approval_prints_no_chain_layer_line`, `::test_a_licensed_protected_approval_runs_from_the_cli_and_stays_silent`) |
| Purity and per-step scope: fresh collections, no mutation of the loaded step, no accumulation across steps | ✅ Covered (`::test_compilation_returns_fresh_collections_and_never_mutates_the_step`, `::test_compilation_reads_one_mapping_and_touches_nothing_else`, `::test_a_steps_policy_never_widens_what_another_step_may_approve`) |
| Fail-closed: invalid value and unlicensed protected approval each exit 2 with no chain record | ✅ Covered (`::test_an_invalid_gates_value_is_exit_2_with_no_chain_record`, `::test_an_unlicensed_protected_approval_is_exit_2_with_no_chain_record`) |
| `--dry-run` unchanged: prints the plan and compiles nothing | ✅ Covered (`::test_a_dry_run_prints_the_plan_and_compiles_nothing`) |
| End to end: a followups approval prints the line and the real `gates.decide` auto-approves it with `--skip-gates approve-followups` | ✅ Covered (`::test_a_followups_approval_runs_end_to_end_and_auto_approves_the_gate`) |
| Seeded property sweeps over compilation and load | ✅ Covered (`::test_gate_policy_compilation_property` with `GATE_POLICY_COMPILE_PROPERTY_SEED = 5317`, `::test_gate_policy_load_property` with `GATE_POLICY_LOAD_PROPERTY_SEED = 6203`) |
| Doctor: unlicensed protected approval FAILs via the loader refusal; licensed approval WARNs naming chain and gate | ✅ Covered (`tests/test_doctor.py::test_c53_an_unlicensed_protected_gate_approval_fails_the_chains_line`, `::test_c34_a_protected_gate_approval_warns_naming_chain_gate_and_lever`) |
| Every new refusal site has a `docs/chain-contract.md` §3.1 row | ✅ Covered (`tests/test_chain_contract_tables.py`; suite green with 48 rows and §3.1 at 17) |

---

## Deviations observed during recording

- **Full suite reused rather than re-run** — `aidw gate run suite` reported `reused: gate 'suite' passed for tree 62e2545685bc at 2026-12-05T04:10:14Z by stage 'update-traceability' (3262 passed in 56.36s)` with the same command and scope. The row cites that recorded observation rather than paying for a second identical run; no source, test, config or lockfile differs inside the declared ignore scope.

---

## Non-Goals (NOT implemented)

- ❌ C6.1 (`--resume`/`--from`) and C6.2 (pinning the engine's messages/exit codes byte-for-byte) — separate tasks.
- ❌ C7.1 (deleting `aidw/workflows/run.py` and its legacy chains) — `run.py`, the legacy `--yes`/`--skip-gates`/`--deny-gates` dispatch, and `tests/test_run_workflow.py` are untouched.
- ❌ No workflow `run()` signature, `aidw/gates.py`, or `gates.decide` change (§8.6, Z34); no new `summary:` key or new step type (`gate`/`script` are C5.1/C5.2's).
- ❌ The `design.md` §17 implementation row and the roadmap checkbox belong to the `/update-traceability` stage — the row is present here as that stage's work, but the roadmap checkbox is not touched by this stage.
