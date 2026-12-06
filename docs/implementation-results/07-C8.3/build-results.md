# Build Results — 07-C8.3: Manage the prompt workflow's preflight as a committed, externally produced report rather than a stage the run performs

**Branch:** `07-C8.3`
**Date:** 2026-12-06T07:33:03Z
**Spec:** `docs/specs/04-workflows.md` §8.1; `docs/specs/06-configuration.md` §12; `docs/specs/target-repo-config.md` (config field inventory); `docs/specs/workflow-stages.md` (`prompt` stage inventory); `docs/specs/aidw-config.schema.json`; `docs/specs/08-decisions.md` §17 (Z80)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Remove 07-C8.2's in-run `P0` preflight stage and replace it with a local, zero-Pi free-check rung that reads a committed `preflight-report.md` produced by a human, gated on a new opt-in `require_preflight` config key.

| Decision | Why it matters |
|----------|---------------|
| Delete `P0` from `_PROMPT.stages` and `STAGE_IDS`; keep every reader the rung reuses | The stage registry and the drift-checked `docs/specs/workflow-stages.md` inventory must move together (`tests/test_workflow_stages_doc.py`), and deleting the readers would have cost the ladder its structural and `Done when`-coverage checks |
| The rung lives inside `_phase_base`'s existing `if not continuation.takeover:` guard, after the unticked-predecessor and cited-spec-gap refusals and before `_verify_base_branch` | A resume never re-runs a run-scoped check (H1.2), and an entry the free checks refuse spends neither the network nor a Pi invocation |
| The four exit codes are 07-C8.2's, unchanged and not interchangeable: absent/unreadable → 2, structural defect → 3, `NEEDS A DECISION FIRST` → 2, `BLOCKED` → 3 | Exit 2 is the decision signal and exit 3 names a malformed report or a blocked entry; swapping two sends the operator to repair the wrong thing |
| `require_preflight` is a **resolved** top-level boolean (default `false`), read by `_read_declared_bool` rather than `_read_bool` | It reaches `ResolvedConfig`, `config_hash` and `aidw config show`, while keeping "absent" distinct from a declared `false` so the leaf resolves `default`, not `config` |
| `PLANNED_RUN_ID` (`<planned>`) loses its last real-run consumer | 07-C8.2 ran a *planned* record for real, which Pi rejects at startup; that is why every real `aidw prompt` run on this tree died in its first stage |
| `prompts/preflight.md`, its `REQUIRED_PROMPTS` row and `agent-configs/preflight.yaml` stay byte-identical and unreferenced | C8.4 re-renders them for the `aidw preflight` workflow, so retiring them here would pre-empt that entry |

**Where it fits in the roadmap:** Phase 07 (C-series, `aidw prompt` hardening), entry C8.3 (ticked in `docs/tasks/07 - Configurable chains.md` by this workflow's roadmap stage). It reverses 07-C8.2 (§17 Z61), which had shipped the preflight as stage `P0`, and it deliberately leaves the surface for 07-C8.4 — `aidw preflight`, the sixth workflow, the `--resume` re-validation and the `## Decision` completeness rule — unbuilt.

**Scope:** `aidw/workflows/prompt.py` (stage code out, rung in), `aidw/stage_registry.py`, `aidw/target_config.py`, the schema and the documented config inventory, this repo's own `docs/aidw/config.yaml`, the four specs that carry the workflow and the decision row, the README paragraph, and the prompt-workflow/config tests. It stops short of any new CLI command, any gate or chain surface, and any renaming of the sixteen historical `preflight.md` reports.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/implementation-results/07-C8.3/preflight-report.md` | Created | This task's own planning preflight report (`Verdict: READY`), committed evidence produced by the human-run diagnostic |
| `docs/task-prompts/07-C8.3-prompt.md` | Created | The authored task prompt for 07-C8.3; amended once by `41fb8fb` so requirement 7 says what the tree needs (keep §8.1's ladder line, replace its `P0` clause) |
| `aidw/workflows/prompt.py` | Modified | Deletes `_phase_preflight_stage`, `_invoke_preflight_stage`, `_adopt_preflight_report`, `_preflight_report_context`, `_refuse_preflight_not_adopted`, `_PREFLIGHT_TMP_PREFIX` and `_Preflight.ready_report_rel`; adds the `require_preflight`-gated rung in `_phase_base` plus `_requires_preflight`, `_preflight_report_rung` and `_refuse_preflight_report_absent`; repairs `_refuse_needs_decision`'s closing advice; the single commit point commits the prompt alone |
| `aidw/stage_registry.py` | Modified | `_PROMPT.stages` becomes `P1` plus the review loop; `P0` leaves `STAGE_IDS` and the id vocabulary docstring, replaced by a comment recording the reversal |
| `aidw/target_config.py` | Modified | Adds `require_preflight` to `TOP_LEVEL_KEYS` and the resolved defaults (`ConfigDefaults.require_preflight = False`), read through `_read_declared_bool`, whose docstring now covers both the declared-only and the resolved-boolean consumers |
| `tests/prompt_workflow_harness.py` | Modified | Drops the `P0` report writer and the post-preflight explode helper the review-loop harness no longer needs |
| `tests/test_prompt_workflow_preflight_report.py` | Modified | Rewritten around the rung: one case per outcome (absent, unreadable, structurally defective, `NEEDS A DECISION FIRST`, `BLOCKED`, `READY`), each asserting exit code, that no branch/worktree/run directory exists, and that no Pi invocation happened; plus the control-tree-only case and the takeover case |
| `tests/test_prompt_workflow_preflight.py` | Modified | Session-id regression renamed and re-baselined: a real `prompt` run's first stage is `task-prompt`, with no `<planned>` id in the Pi argv |
| `tests/test_target_config.py` | Modified | Adds the `require_preflight` block: default `false` resolving `default`, a declared bool resolving `config`, a declared `false` fingerprinting apart from the default, the non-boolean refusal, and a property test |
| `tests/test_target_repo_config_doc.py` | Modified | Adds the key to the pinned documented inventory with its toolkit `false` default (not `unset`), beside `EXPECTED_DEFAULTS` |
| `tests/test_cli.py` | Modified | Pins `require_preflight` as an `aidw config show` leaf and part of `config_hash`, and sweeps the retired surface (`P0` absent from the prompt inventory, no `_invoke_preflight_stage` under `aidw/`) |
| `tests/test_stage_registry.py` | Modified | The declared static half's expectations open with `P1`; `P0` removed from the id-set assertions |
| `tests/test_plan_stages.py` | Modified | The planned static half is `P1` + `X9` + the loop, unchanged otherwise |
| `tests/test_prompt_workflow_phases.py` | Modified | No pre-worktree stage is left: the rung lives inside `_phase_base`'s ladder and branch setup follows the confirmation |
| `tests/test_prompt_workflow_resume.py` | Modified | The resumed run's single commit owns the prompt alone, with no report left uncommitted |
| `tests/test_prompt_workflow_revision_loop.py` | Modified | Every stage now runs in the created task worktree (the one control-worktree stage is gone) |
| `tests/test_prompt_workflow_evidence.py` | Modified | The commit owns the prompt path only; the report is evidence from its own PR |
| `tests/test_prompt_workflow_identity.py` | Modified | The control worktree stays on the base branch and clean because no stage moves a report out of it |
| `tests/test_prompt_classification.py` | Modified | `preflight.md` classification re-commented as shipped with `P0`, retained by 07-C8.3, unreferenced by any stage |
| `tests/test_prompt_neutrality.py` | Modified | The neutrality group is described as the `preflight.md` default, unreferenced since 07-C8.3 |
| `tests/test_config.py` | Modified | The `P0` agent-config expectation is re-commented as retained with its prompt for C8.4 |
| `docs/specs/04-workflows.md` | Modified | §8.1 keeps the ladder's `preflight (…)` diagram line and replaces its `P0` clause with the rung; the `P0` bullet becomes the rung's paragraph with its four codes; the worktree-setup and commit lines drop the report |
| `docs/specs/06-configuration.md` | Modified | §12 carries `require_preflight` beside `max_revisions` |
| `docs/specs/workflow-stages.md` | Modified | The `prompt` inventory loses the `P0` row and its *What each stage does* paragraph |
| `docs/specs/target-repo-config.md` | Modified | The field inventory documents `require_preflight` with `false` in its `Default` cell |
| `docs/specs/aidw-config.schema.json` | Modified | One added property: `require_preflight` (boolean) |
| `docs/specs/08-decisions.md` | Modified | Appends §17 row `Z80` recording the reversal, the report name for new runs and the opt-in default |
| `docs/aidw/config.yaml` | Modified | Opts this repository in with `require_preflight: true` and a one-line comment (`41fb8fb` condensed it after the first test verdict) |
| `README.md` | Modified | The prompt section's preflight paragraph is rewritten around the committed report and the opt-in key |
| `docs/tasks/07 - Configurable chains.md` | Modified | One checkbox: entry C8.3 `- [ ]` → `- [x]`, flipped by this workflow's `update-roadmap` stage; no other byte changes |

---

## Verification Results

### Top-level verification

The gate commands are this repo's own, taken verbatim from `AGENTS.md` ("Gates — run exactly these, and only these"). Every command was run through `aidw gate run` with the four write-target scopes of this workflow's stages:

```bash
SCOPE="--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts"
```

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 1ms`; the frozen lock was satisfied, `uv.lock` untouched) |
| Build | — (not a configured gate) | **unverified** — `AGENTS.md` defines no build command and says to run exactly its five gates and only those, so `uv build` is not run here |
| Test | `uv run --frozen pytest` via `aidw gate run suite $SCOPE -- …` | ✅ Pass (`3343 passed in 59.13s`) — **reused** from `gate 'suite'`, tree `1da721773cc0`, stage `update-traceability`, at `2026-12-06T07:32:22Z`: `reused: gate 'suite' passed for tree 1da721773cc0 at 2026-12-06T07:32:22Z by stage 'update-traceability' (3343 passed in 59.13s) [scope excludes: docs/architecture, docs/implementation-results, docs/task-prompts, docs/tasks]` |
| Doctor | `uv run --frozen aidw doctor` via `aidw gate run doctor $SCOPE -- …` | ✅ Pass (`26 checks: 0 failed, 2 warning(s)`) — gate `doctor`, tree `1da721773cc0`, `2026-12-06T07:33:02Z`, stage `record-implementation-results`; the warnings are the expected dirty working tree and a missing `.mcp.json` |
| Agents validate | `uv run --frozen aidw agents validate --strict` via `aidw gate run agents-validate $SCOPE -- …` | ✅ Pass (`12 agent config(s): 0 error(s), 0 warning(s)`) — gate `agents-validate`, tree `1da721773cc0`, `2026-12-06T07:33:03Z`, stage `record-implementation-results` |
| Prompts check | `uv run --frozen aidw prompts check` via `aidw gate run prompts-check $SCOPE -- …` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) — gate `prompts-check`, tree `1da721773cc0`, `2026-12-06T07:33:03Z`, stage `record-implementation-results`; `preflight.md` still resolves to the toolkit default |
| Lint | — (not a configured gate) | **unverified** — no linter is configured (`docs/specs/07-quality.md` §15) and `AGENTS.md` forbids adding one |
| Whitespace (working tree) | `git diff --check` | ✅ Pass (exit 0) |

### `uv run --frozen pytest` (full suite)

Every row is derived from the single full-gate invocation recorded above. No suite, module or subset was re-run for a count.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3343 | ✅ Pass (`3343 passed in 59.13s`) |
| The task's named subset — `tests/test_prompt_workflow_preflight_report.py`, `test_prompt_workflow_preflight.py`, `test_target_config.py`, `test_target_repo_config_doc.py`, `test_workflow_stages_doc.py` | — | ✅ Covered by the full-suite pass above (these files are collected by the same invocation). No per-file count is reported: obtaining one would mean a second run of the same suite |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `uv run --frozen aidw config show` reads `require_preflight: true` (source `config`) in this repository | ✅ `require_preflight: True (config)` |
| `git diff --stat docs/specs/aidw-config.schema.json` shows one added property and nothing else | ✅ One `require_preflight` property object added (4 added lines, 0 removed) and no other change in the file |
| Retired-surface sweep: no `P0` in the prompt inventory and no `_invoke_preflight_stage` anywhere under `aidw/` | ✅ Read-only inspection: `_invoke_preflight_stage` has no match under `aidw/`, and no `"P0"` stage id literal remains in `aidw/stage_registry.py` (also pinned by `tests/test_cli.py`) |
| `uv run --frozen aidw prompt 08 MR1 MR1.1 --dry-run` prints the rung's note, plans `task-prompt` and `task-review-1` only, writes nothing, exits 0 | ⚠️ **Partially observed** — the note printed verbatim (``[dry-run] `require_preflight` is true: a real run requires the committed report `docs/implementation-results/08-MR1.1/preflight-report.md` (produced with the human-run `pi -p` over `.pi/prompts/task-preflight.md`), refuses exit 2 when it is absent, and never writes one.``), but the process exited **4** with `another aidw run is already active in worktree …/07-C8.3 (it holds …/locks/07-C8.3-….lock)` from `aidw.lock.RunLocked`. That lock is this record stage's own run, so the dry run was refused before planning the stages and the exit-0 / two-stage-plan half of the claim could not be observed here |
| A real `aidw prompt 08 MR1 MR1.1` with the report absent refuses exit 2 naming the path and the producer | **unverified** — a real run would acquire the run lock, create run state and invoke the workflow; this stage must not write run state, and the same worktree lock applies. Covered instead by `tests/test_prompt_workflow_preflight_report.py` in the full-suite pass |
| A `READY` report there lets a real run proceed to `task-prompt` | **unverified** — that path invokes Pi, which this stage must not do; covered by the same module and by `tests/test_prompt_workflow_preflight.py`'s session-id regression |
| `require_preflight` reads `false` (source `default`) for a repo that does not declare it | **unverified** — would need a scratch target repo; pinned by `tests/test_target_config.py` in the full-suite pass |

---

## Deviations observed during recording

- **No build or lint gate exists** — `AGENTS.md`'s gate list has neither and says to run exactly its five commands and only those. The template's example `Build` (`uv build`) and `Lint` rows are therefore recorded as unverified / not applicable rather than invented by running a command this repo does not gate on.
- **The suite was cited, not re-run** — `aidw gate run suite` printed `reused: gate 'suite' passed for tree 1da721773cc0 at 2026-12-06T07:32:22Z by stage 'update-traceability' (3343 passed in 59.13s)` for the identical tree and identical `--ignore` scope, so no second suite run was bought (`docs/specs/05-run-state.md` §9.2).
- **The change set moved after the first test verdict** — commit `41fb8fb` corrected the task prompt's requirement 7 (keep §8.1's ladder diagram line, replace its `P0` clause) and condensed `docs/aidw/config.yaml`'s opt-in comment to one line. The gate above is the first to cover that tree (`1da721773cc0`), not the earlier one.
- **`git diff --check` on the full change set vs `main` reports 9 trailing-whitespace lines** — all inside `docs/implementation-results/07-C8.3/preflight-report.md` (lines 56–64), which the preflight authoring stage committed before this one. `git diff --check` on the uncommitted working tree passes (exit 0). That file is another stage's artifact and this stage does not edit it.
- **The `--dry-run` task gate is refused by this record run's own lock** — an `aidw prompt` invocation inside an active run's worktree is refused exit 4 by `aidw.lock`, which is a declared precondition (`EXTRACTION.md` §3.2), not a defect in the change. The rung's note itself was observed as required.
- **Two other results documents exist untracked in this directory** — `summary.md` and `integration-test-guide.md`, written by this workflow's own later stages. They sit inside `implementation_results_dir`, which is in the `--ignore` scope, and this stage neither writes nor edits them.

---

## Non-Goals (NOT implemented)

- ❌ No `aidw preflight` command, no sixth workflow, no `-preflight` branch or PR, no `--resume` re-validation, no `## Decision` completeness rule — those are 07-C8.4 (`docs/task-prompts/07-C8.3-prompt.md`, "Explicit non-goals")
- ❌ No copying, rewriting or deleting of `.pi/prompts/task-preflight.md` — C8.4 copies it over `prompts/preflight.md` first and retires it
- ❌ No gate for the preflight: no `approve-preflight-report`, no protected-gate entry, no `gates:` key — the merged preflight PR is the approval
- ❌ No renaming or migration of the sixteen historical `docs/implementation-results/*/preflight.md` reports
- ❌ No `require_preflight` on a chain sheet, a step policy or a workflow block — it is repo-wide, on `ResolvedConfig` only
- ❌ `prompts/preflight.md`, its `REQUIRED_PROMPTS` row and `agent-configs/preflight.yaml` are not retired (byte-identical, unreferenced by any stage)
- ❌ No PR opened and nothing committed by this stage (the `/pr` stage owns delivery)

---

## Human Reviewer Checklist

- [x] `aidw config show` reads the new key with source `config` in this repo — confirmed here as `require_preflight: True (config)`
- [ ] Read `aidw/workflows/prompt.py:_preflight_report_rung` and confirm the four exit codes land before branch setup, the run lock, `create_run` and the prompt file, and that a takeover skips the rung
- [ ] Confirm the commit point now owns the prompt alone (`_phase_post_loop`) and that no code path can still derive Pi's `--session-id` from `PLANNED_RUN_ID` (`<planned>`)
- [ ] Confirm `docs/specs/workflow-stages.md`'s `prompt` table and `aidw/stage_registry.py:_PROMPT.stages` agree (`tests/test_workflow_stages_doc.py` is green)
- [ ] Exercise the `--dry-run` and real-refusal rows above outside an active run, since this stage's own worktree lock prevented them
