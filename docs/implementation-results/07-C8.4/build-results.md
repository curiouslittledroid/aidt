# Build Results — 07-C8.4: Give the preflight its own command, its own branch and its own PR, and let that PR be the approval

**Branch:** `07-C8.4`
**Date:** 2026-12-06
**Spec:** `docs/specs/04-workflows.md` §§8.1, 8.8; `docs/specs/06-configuration.md` §§13, 14; `docs/specs/05-run-state.md` §9; `docs/specs/chain-contract.md` §3.1; `docs/specs/workflow-stages.md`; `docs/specs/08-decisions.md` §17 (Z81, Z82)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Give the planning preflight a command of its own (`aidw preflight <phase> <epic> <task>`) that runs the shared four-rung ladder, produces the `preflight-report.md` inside its own `<phase>-<task>-preflight` worktree, and ends at a committed, pushed branch with one open PR — the PR review and merge being the approval, with no gate added.

| Decision | Why it matters |
|----------|---------------|
| The ladder moves unchanged to `aidw/workflows/ladder.py` rather than being copied | Two modules named `preflight` is exactly the drift the one-owner rule (Z23(b)) exists to prevent; every one of the thirteen importers moved in the same change, with no re-export shim |
| The roadmap/citation readers and `_verify_base_branch`/`REMOTE` move to `aidw/workflows/citations.py` | One definition per reader: `prompt` and the new workflow both import the same read-only helpers and the same base-branch fetch, so the two fetch refusals cannot drift; the import direction is `prompt` → `citations`, never the reverse |
| The commit set widens the *owned path set*, not the committer | One Python commit carries the report, the roadmap phase file and the spec files the report's own `## Coverage` dispositions cite; any other dirty path is an exit-3 refusal, so AIDW never commits a path it cannot attribute to the report (§13) |
| No gate and no approval record | A gate would ask the same human the same question twice and would still have to wait for a merge; the merged preflight PR is the approval (owner-settled, Z81) |
| `--resume` re-validates and never re-invokes Pi, and additionally requires the `## Decision` answer lines | The answer round is the owner's: an edit plus a re-check costs no tokens, and a re-validated `READY` can never be a report whose numbered decisions nobody answered |
| `aidw run` refuses `workflow: preflight` at load (exit 2) | A chain holds no step that waits for a merge, so such a step could only produce a guaranteed exit 2 at the next step; the registry names six while the chain surface stays five |

**Where it fits in the roadmap:** Phase 07 (`07 - Configurable chains.md`), the last entry of the C8 group. It depends on C8.3, whose `require_preflight` rung it satisfies (that key and rung are untouched), and on C8.2, whose in-run `P0` stage this design replaces with a branch-and-PR workflow. No later task depends on it; it unblocks the historical practice of merging the preflight report to the base branch before the task runs.

**Scope:** A sixth workflow registered in `aidw/stage_registry.py` (one core stage `P0`), its CLI surface, its own workflow module, the ladder and reader extraction, the prompt rewrite in the grammar `_preflight_report_gaps` validates, the deletion of the `.pi/` diagnostic, the chain-load refusal, and the documentation count/row sweeps the sixth registry name forces plus the `PREFLIGHT_*`/`REMOTE` producer re-point. It deliberately stops short of: any gate or approval record, any chain step, Phase 08 `aidw assess`/merge-readiness work, re-opening C8.3's `require_preflight` key or rung, the `update-traceability`/`update-roadmap` artefacts (both landed separately on this branch), and renaming the sixteen historical `preflight.md` reports.

**Verification status of this run:** the full suite passes — `3376 passed` — and every other gate (doctor, agents validate `--strict`, prompts check, the six-file task gate, whitespace) is green. One task-prompt gate, the `--dry-run` invocation, produced its correct plan output but exited `4` on the one-run-per-worktree lock this recording stage itself holds; that is recorded as unverified at exit `0` rather than rounded to a pass.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/workflows/preflight.py` | Created | The sixth workflow: shared ladder + citation readers, base-branch fetch-and-refuse, `<phase>-<task>-preflight` worktree lifecycle, the `P0` invocation, the owned-path commit, the push and the single `gh pr create`, and `--resume` re-validation with the `## Decision` completeness check |
| `aidw/workflows/citations.py` | Created | The extracted roadmap and citation readers (`_cited_specs`, `_citation_tokens`, `_done_when_block`, `preflight_report_rel`, `_declared_preflight_verdict`, `_preflight_report_gaps`, the `PREFLIGHT_*` constants except `PREFLIGHT_PRODUCER`, `COVERAGE_BREAK`, `_coverage_*`, `_report_decisions`, `_spec_feasibility_gaps`, `_refuse_spec_gaps`, the locators and their transitive helpers), plus `REMOTE`, `EXIT_REFUSED = 4` and the one shared `_verify_base_branch` |
| `tests/test_preflight_workflow.py` | Created | The workflow's executable spec: shared-ladder refusals, the one fetch helper, branch/worktree lifecycle, the stage write set, the commit set, the single PR, `--resume` (zero Pi calls, `READY` vs non-`READY`, decision-completeness refusals), the prompt home, the chain-load refusal and a seeded property for the answer checker |
| `docs/implementation-results/07-C8.4/build-results.md` | Created | This document (the `record-implementation-results` stage's output) |
| `docs/implementation-results/07-C8.4/summary.md` | Created | The `summarize-implementation-results` stage's human-readable summary of this document |
| `docs/implementation-results/07-C8.4/integration-test-guide.md` | Created | The `write-integration-test-guide` stage's hand-run guide |
| `aidw/workflows/ladder.py` | Renamed (from `aidw/workflows/preflight.py`) | The shared four-rung ladder (`run_preflight`, `PreflightResult`, the `RUNG_*` constants, `_RUNG_ORDER`, `WarningsHook`, `_stages_path`, `_is_declared`), moved unchanged so the new workflow can own the `preflight` module name |
| `.pi/prompts/task-preflight.md` | Deleted | The human-run diagnostic retired; the prompt now has one home under `prompts/` |
| `aidw/chain_registry.py` | Modified | `NON_CHAIN_WORKFLOWS` plus the load-time `workflow:` refusal (exit 2) that keeps `aidw run` five-wide |
| `aidw/chain_wiring.py` | Modified | Invariant comment only: six registry names, five chain-dispatchable; the five keys are unchanged |
| `aidw/cli.py` | Modified | The `aidw preflight` subcommand and its `--dry-run` / `--resume` / `--strict` surface on top of the app-callback globals |
| `aidw/stage_registry.py` | Modified | The `preflight` `WorkflowDefinition` (one core stage `P0`, runtime name and agent `preflight`, prompt `preflight.md`, variables phase/epic/task, no loop, no post-loop, no gate) and `"P0"` back in `STAGE_IDS` |
| `aidw/workflows/prompt.py` | Modified | Readers extracted to `citations` and re-imported where staying code and tests still name them; `PREFLIGHT_PRODUCER` re-pointed to `aidw preflight`; the rung's own refusals and `_requires_preflight`/`_preflight_report_rung` stay |
| `aidw/workflows/approve.py` | Modified | Ladder import site only (`ladder` instead of `preflight`) |
| `aidw/workflows/fix.py` | Modified | Ladder import site only |
| `aidw/workflows/implement.py` | Modified | Ladder import site only |
| `aidw/workflows/review.py` | Modified | Ladder import site only |
| `prompts/preflight.md` | Modified | Rewritten from the diagnostic's content into the grammar the validator enforces: bare `Verdict:`, `### <n>.` decisions with `Options:`/`Recommended default:`/`Pin:`/`Costs:`, `## Coverage` last, the `⏎` fragment marker and the `- decision <n> :: <option> — <rationale>` answer line; writes `preflight-report.md` and names no `.pi/` path |
| `README.md` | Modified | `aidw preflight` in `## Commands` and the prompt-workflow producer sentence re-pointed |
| `docs/specs/01-overview.md` | Modified | The `aidw preflight` row in §1's workflow-group table and the module-tree line that followed the rename |
| `docs/specs/06-configuration.md` | Modified | §14's usage block gains the `aidw preflight` line with its flag surface |
| `docs/specs/07-quality.md` | Modified | "All five workflows" to six |
| `docs/specs/08-decisions.md` | Modified | §17 row Z82: the implementation row for this task (Z81's shape, now with runtime evidence) |
| `docs/specs/09-risks-and-acceptance.md` | Modified | §19 item 10's "each of the five workflows" to six (§18's `CONVENTIONS_PROMPTS` five stays) |
| `docs/specs/chain-contract.md` | Modified | The `workflow`-step vocabulary row and §3.1's execution-model line disambiguated to "five chain-dispatchable", plus §3.1's new refusal-table row for `is not chain-dispatchable` |
| `docs/specs/model-evals.md` | Modified | Both places that named the `.pi/` diagnostic (:52's task-type row and :85's prose) |
| `docs/specs/workflow-stages.md` | Modified | The `P0` stage-id row (kind `core`, workflow `preflight`) and the workflow's stage inventory with its gates-table `none` row |
| `docs/task-prompts/07-C8.4-prompt.md` | Created (committed) | This task's prompt (committed as `93b5d1d`) |
| `tests/fix_workflow_harness.py` | Modified | Ladder import site only |
| `tests/implement_workflow_harness.py` | Modified | Ladder import site only |
| `tests/test_approve_workflow.py` | Modified | Ladder import site only |
| `tests/test_fix_workflow_phases.py` | Modified | Ladder import site only |
| `tests/test_preflight.py` | Modified | Moved with the ladder module it is the executable spec of (import site) |
| `tests/test_prompt_workflow_identity.py` | Modified | Ladder import site only |
| `tests/test_review_workflow.py` | Modified | Ladder import site only |
| `tests/test_chain_contract_tables.py` | Modified | Refusal-table row-count re-baseline (48→49; §3.1 17→18) forced by the new `is not chain-dispatchable` row |
| `tests/test_chain_registry.py` | Modified | The two `set(WORKFLOWS) == set(DEFAULTS)` pins re-baselined to subset, and the seeded generator now samples `WORKFLOWS` |
| `tests/test_cli.py` | Modified | `SUBCOMMANDS` pin gains `preflight` |
| `tests/test_stage_registry.py` | Modified | `STAGE_IDS` pin gains `P0` |
| `tests/test_target_config.py` | Modified | Ladder import site only |
| `tests/test_prompt_workflow_cited_specs.py` | Modified | Reader attribute re-points to `citations.` (`_cited_specs`, `_citation_tokens`, `_spec_feasibility_gaps`) |
| `tests/test_prompt_workflow_phases.py` | Modified | The single `getattr`-list `_spec_feasibility_gaps` entry re-pointed to `citations.` |
| `tests/test_prompt_workflow_preflight.py` | Modified | Ladder import site only |
| `tests/test_prompt_workflow_preflight_report.py` | Modified | Reader/constant re-points to `citations.` and the absent-report producer assertions flipped to the re-pointed `aidw preflight` message (the `task-preflight.md` expectation dropped) |
| `tests/test_roadmap_format.py` | Modified | `_done_when_block` / `_citation_tokens` re-pointed to `citations.` |
| `tests/test_target_repo_config_doc.py` | Modified | The `set(DEFAULTS)` pin moves to six names, with its "the five, and only the five" comment updated |
| `tests/test_workflow_stages_doc.py` | Modified | The `P0` / `preflight` inventory expectations |

---

## Verification Results

Every row is an observation against the current working tree of `07-C8.4`, tree id **`86c5fb0851b3`**, recorded through the run (`aidw gate run <key> -- <command>`) with the scope `--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`. Rows marked *reused* are this run's own recorded observation of the same content, cited with their origin rather than bought a second time; nothing here is copied from another document.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 1ms`; `uv.lock` untouched |
| Lint | *(no lint command)* | ➖ not applicable — this repo configures no linter, formatter or type-checker (`AGENTS.md`; `docs/specs/07-quality.md` §15: pytest is the only verification) |
| Build | *(no build command)* | ➖ not applicable — `uv build` is not one of this repo's gate commands (`AGENTS.md` "Gates — run exactly these, and only these") |
| Test | `uv run --frozen pytest` | ✅ **`3376 passed in 55.01s`** — *reused*: `gate 'suite' passed for tree 86c5fb0851b3 at 2026-12-06T20:22:14Z by stage 'update-traceability'` (key `suite`, same command, same ignore scope), which `aidw gate run suite` re-confirmed for this stage without re-running |
| Doctor | `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)` — warnings only: dirty working tree, missing `.mcp.json`; `passed: gate 'doctor' passed for tree 86c5fb0851b3 at 2026-12-06T20:22:54Z by stage 'record-implementation-results'` (ran here) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)`; `passed: gate 'agents' passed for tree 86c5fb0851b3 at 2026-12-06T20:22:54Z by stage 'record-implementation-results'` (ran here) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)`; `passed: gate 'prompts' passed for tree 86c5fb0851b3 at 2026-12-06T20:22:54Z by stage 'record-implementation-results'` (ran here) |
| Whitespace | `git diff --check` | ✅ exit `0`, no output (ran here) |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3376 | ✅ Pass (`3376 passed in 55.01s`) — cited from `gate 'suite'`, tree `86c5fb0851b3`, stage `update-traceability`, 2026-12-06T20:22:14Z, reused for this stage |
| `tests/test_preflight_workflow.py` and the five contract suites | 268 | ✅ Pass (`268 passed in 3.67s`) — `gate 'smoke'`, tree `86c5fb0851b3`, stage `record-implementation-results`, 2026-12-06T20:22:59Z (ran here) |

No per-file row is reported for the remaining files: they come from the same single full-suite invocation and no subset was re-run to manufacture a count.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `uv run --frozen pytest tests/test_preflight_workflow.py tests/test_preflight.py tests/test_chain_registry.py tests/test_chain_contract_tables.py tests/test_target_repo_config_doc.py tests/test_workflow_stages_doc.py` | ✅ `268 passed in 3.67s` (gate `smoke`, tree `86c5fb0851b3`, 2026-12-06T20:22:59Z) |
| `uv run --frozen aidw preflight 08 MR1 MR1.1 --dry-run` plans the `worktree add` and the `P0` stage, prints no gate line, and writes nothing | ⚠️ **unverified at exit 0** — the plan output was correct (`[dry-run] no cited-spec-section problems for 'MR1.1'`, `[dry-run] a real run will fetch and verify the base branch against 'origin/main'`, `branch-setup (planned): worktree add -b 08-MR1.1-preflight … main`), **no gate line** appeared, and nothing was written (no report under `docs/implementation-results/08-MR1.1/`, which still holds only the historical `preflight.md`; no new branch or worktree: `08-MR1.1-preflight` predates this run from PR #256). But the process exited **4**, refusing on the one-run-per-worktree lock `…/locks/07-C8.4-88fced59….lock` — held by this very `record-implementation-results` run (`aidw/lock.py`, §19 item 8, exit 4). Exit `0` could not be observed from inside a run that holds that lock, so it is not claimed |
| `uv run --frozen aidw run --list` | ✅ exit `0` — lists only `task-to-pr`, `review-and-fix`, `prompt-to-fix`; no `preflight` chain |
| A chain declaring `workflow: preflight` is refused at load (exit 2) naming the reason | ✅ observed through `tests/test_preflight_workflow.py::test_workflow_preflight_is_refused_at_load_naming_the_reason` and the chain suites inside the green `smoke`/`suite` runs; no standalone CLI command exercises it without a scratch target config, so it is not separately reproduced |
| No file under `prompts/` names `.pi/`; `.pi/prompts/task-preflight.md` gone; `REQUIRED_PROMPTS` names `preflight` | ✅ `grep -rn '\.pi/' prompts/` → no matches; `.pi/prompts/task-preflight.md` absent; `aidw/inventory.py` still lists `preflight.md`; `aidw prompts check` green |

---

## Deviations observed during recording

- **This document supersedes an earlier recording on a different tree** — a previous invocation of this stage recorded a red suite on tree `99c82d070bb0` (`2 failed, 3374 passed`: `test_resume_refuses_incomplete_decision_answers` asserting `0 == 3` and `test_resume_re_reads_roadmap_and_spec_inputs_from_the_preflight_worktree` asserting `3 == 0`). The implementation changed afterwards and the later stages recorded `3376 passed` on tree `86c5fb0851b3`; this run re-gated that tree rather than carrying the stale failure forward. The earlier rows are not reproduced here because they describe content that no longer exists.
- **`aidw/chain_registry.py` changed although requirement 8 says `chain_wiring` stays the only chain file** — the exit-2 load refusal requirement 8 asks for needs a refusal site, and it landed as `NON_CHAIN_WORKFLOWS` plus a `_parse_workflow` issue. This also forced `docs/specs/chain-contract.md`'s new refusal-table row, the `tests/test_chain_contract_tables.py` row-count re-baseline (48→49) and the `tests/test_stage_registry.py`/`tests/test_cli.py` pin updates. The implementation records each of these as forced rather than chosen in `docs/specs/08-decisions.md` §17 Z82.
- **`docs/specs/04-workflows.md` is not modified by this branch** — §8.8 landed on the base branch through this task's own preflight PR, as the task prompt states; only the Gate-impact documentation sweeps are in this change set.
- **The suite row is a reused gate outcome, not a fresh run** — `aidw gate run suite` printed `reused: gate 'suite' passed for tree 86c5fb0851b3 at 2026-12-06T20:22:14Z by stage 'update-traceability'` and exited `0` without re-running, which is the same tree, command and ignore scope this stage would have gated. Its origin is named in the row.
- **The `--dry-run` gate exited 4 on the recording run's own lock** — see the task-gate table above; the cause is the one-run-per-worktree lock held by this stage, not a planning defect, and it was not worked around (this stage does not touch run state or worktrees).

---

## Non-Goals (NOT implemented)

- ❌ No gate, no approval record: no `approve-preflight-report`, no protected-gate entry, no `gates:` key on this workflow — the merged preflight PR is the approval (task prompt, "Explicit non-goals"; §17 Z81).
- ❌ No chain step: `aidw run` does not accept `workflow: preflight`; `chain_wiring` stays five keys (task prompt; §8.8).
- ❌ No `aidw assess` / merge-readiness work (Phase 08), and no re-opening of C8.3's `require_preflight` key or rung — both stay exactly as shipped (task prompt, "Explicit non-goals").
- ❌ The `docs/specs/08-decisions.md` §17 implementation row and the roadmap checkbox belong to `update-traceability` / `update-roadmap` — this stage writes neither; Z82 and the roadmap tick landed in their own stages (task prompt, "Explicit non-goals").
- ❌ The sixteen historical `docs/implementation-results/*/preflight.md` reports are not renamed or migrated (task prompt, "Explicit non-goals"; §17 Z80(e)).
- ❌ No commit, push or pull request from this stage — delivery is the `/pr` stage's job.
