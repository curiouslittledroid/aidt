# Summary — 07-C8.3: the prompt workflow's preflight becomes a committed report the run reads, not a stage it performs

Branch `07-C8.3`. This narrative summarises what the branch's build results record; that
document remains the evidence of record for every verification outcome cited here.

## 1. The problem it was solving

The planning preflight had drifted away from what it actually is. Sixteen committed reports
under `paths.implementation_results_dir` and the human-run `task-preflight.md` diagnostic —
which states plainly that it "is not an AIDW stage" — describe a preflight as settled evidence a
human produces and commits in its own PR *before* a task runs. 07-C8.2 had instead shipped it as
`P0`, an in-run stage that invoked Pi, wrote the report, moved it out of the control worktree
and committed it. That made the run produce the very artifact meant to authorise the run, and it
put the preflight into the workflow's stage inventory where it did not belong.

The recorded consequence was worse than a modelling mismatch: `P0` ran a *planned* run record
for real, and Pi rejects the `<planned>` session id at startup, so on this tree every real
`aidw prompt` run died in its first stage. The task therefore had to do two things at once —
take the stage back out, and leave a mechanism behind that keeps the check without re-running
the diagnostic.

## 2. The core idea

The one decision that made the rest follow: the preflight becomes a **free-check rung** in the
existing preflight ladder rather than a stage, gated on a new opt-in config key
`require_preflight`, and it does what the sibling ladder checks do — read, validate, refuse,
write nothing, invoke no Pi.

Everything else falls out of that. Because it is a rung and not a stage, `P0` leaves
`aidw/stage_registry.py:_PROMPT.stages` and `STAGE_IDS`, and the drift-checked stage inventory in
`docs/specs/workflow-stages.md` moves in the same change. Because it only reads, the run's
single commit point commits the authored prompt alone and the report is no longer this run's
artifact. Because it is a ladder rung, it lives inside `_phase_base`'s existing
`if not continuation.takeover:` guard, after the unticked-predecessor and cited-spec-gap
refusals and before `_verify_base_branch`: a resume never re-runs a run-scoped check (H1.2), and
an entry refused by a free check spends neither the network nor a Pi invocation. And because the
readers that validate a report already existed, only the writers were deleted.

The build results also record the competing options that were resolved, several of them settled
by this task's own preflight report rather than left to guesswork. The four exit codes are
07-C8.2's, unchanged and deliberately not interchangeable — absent or unreadable report → 2,
structural defect → 3, `NEEDS A DECISION FIRST` → 2, `BLOCKED` → 3 — because exit 2 is the
decision signal and exit 3 names a malformed or blocked entry, so swapping two would send an
operator to repair the wrong thing. The absent-refusal names the producer that exists today, the
human-run `pi -p` over the `task-preflight.md` diagnostic, never the not-yet-built
`aidw preflight`. `--dry-run` prints one note and never refuses, like the sibling checks. The
rung is skipped on a takeover.

## 3. What was built, piece by piece

**The stage removal, and what stayed.** In `aidw/workflows/prompt.py` the writer-side names are
gone — `_phase_preflight_stage`, `_invoke_preflight_stage`, `_adopt_preflight_report`,
`_preflight_report_context`, `_refuse_preflight_not_adopted`, `_PREFLIGHT_TMP_PREFIX` and
`_Preflight.ready_report_rel` — so no path writes, adopts or commits a preflight report any more.
`_phase_open`'s adoption call and `_phase_post_loop`'s commit argument go with them, which is why
the run's single commit owns the prompt path only. The shared helper `_with_pointer` was kept:
the review loop (P2, P2a and the reconcile stages) renders its context through it, so deleting
the `P0` context builder had to stop short of the helper it called. In `aidw/stage_registry.py`,
`_PROMPT.stages` is now `P1` plus the review loop, and `P0` leaves both the stage list and
`STAGE_IDS`, replaced by a comment recording the reversal so a later reader knows the removal
was deliberate rather than an oversight.

**The rung.** `_requires_preflight` gates and `_preflight_report_rung` implements the check
inside `_phase_base`'s ladder. It resolves the report path through `preflight_report_rel`, reads
it from the **control** worktree (`repo.root`) — deliberately, because the preflight's own PR is
merged to the base branch before the task runs, so a copy in the task worktree must not satisfy
it — and maps absence or an `OSError` to exit 2 through `_refuse_preflight_report_absent`,
naming the path and the producer. Otherwise it validates the report with `_preflight_report_gaps`
against the entry's **current** `Done when` block and the labels its cited specs enumerate, and
dispatches on the verdict: structural defects exit 3 via `_refuse_preflight_gaps`,
`NEEDS A DECISION FIRST` exits 2, `BLOCKED` exits 3, `READY` continues. It reuses the entry, the
`Done when` block and the enumerated cited labels that `_phase_base` already holds, so it adds
no second roadmap read and no second `git ls-files` spawn. It writes nothing and invokes no Pi.

**The stale advice.** `_refuse_needs_decision`'s closing line told the operator to remove the
stale report "then re-run `aidw prompt`". That is no longer true — `aidw prompt` does not
regenerate a report — so the repair now names the report's own PR: answer the decision in the
cited spec or the roadmap entry, commit it there, and stop. The pinned `remove the stale report`
substring survived the rewrite.

**The config key.** `require_preflight` is a new top-level boolean with toolkit default `false`,
declared in `aidw/target_config.py`'s `TOP_LEVEL_KEYS`, read through `_read_declared_bool` with
the same non-boolean refusal as its neighbours, and resolved onto `ResolvedConfig` via
`ConfigDefaults.require_preflight = False`. Reading it as a *declared* bool while still
resolving it is the point: "absent" stays distinguishable from a declared `false`, so the leaf
resolves source `default` rather than `config`, while the resolved value still reaches
`config_hash` and `aidw config show`. The default is `false` because a target repo with no
roadmap must keep working; the cost, accepted in the decision row, is that an opt-out repo has
no planning protection until it opts in. The key arrives in all its homes in one change: the
loader, `docs/specs/aidw-config.schema.json` (one added property and nothing else),
`docs/specs/target-repo-config.md`'s inventory with `false` — not `unset` — in its `Default`
cell, and `tests/test_target_repo_config_doc.py`'s pinned key set and `EXPECTED_DEFAULTS`.

**This repository's own opt-in.** `docs/aidw/config.yaml` sets `require_preflight: true` with a
one-line comment explaining that this repo's roadmap work is preflighted as committed reports.
`docs/implementation-results/07-C8.3/preflight-report.md` was created as this task's own
planning report (`Verdict: READY`), which is what lets the task exercise the rung against real
committed evidence. The task prompt itself was authored from that report and amended once
(`41fb8fb`) so its requirement 7 describes what the tree actually needs — keeping §8.1's ladder
diagram line and replacing only the `P0` clause.

**The documents, moved with the code.** `docs/specs/04-workflows.md` §8.1 is the subtlest piece.
The flow diagram's first `preflight (…)` line is the free-check **ladder**, not the stage, so it
stays — `tests/test_design_doc.py` requires it to carry the cited-spec refusal — and only its
`P0` clause is replaced with the rung. The worktree-setup line loses its "moving the READY
preflight report into it" tail, the closing commit line becomes prompt-only, and the `P0` bullet
becomes the rung's paragraph in the ladder's own list with its four codes.
`docs/specs/06-configuration.md` §12 carries `require_preflight` beside `max_revisions`;
`docs/specs/workflow-stages.md`'s `prompt` inventory loses the `P0` row and its *What each stage
does* paragraph; `docs/specs/08-decisions.md` §17 gains row `Z80`, recording the reversal, the
report name for new runs and the opt-in default. `README.md`'s prompt section is rewritten
around the committed report and the opt-in key. Traceability closes with one checkbox in
`docs/tasks/07 - Configurable chains.md` — entry C8.3 flipped to `- [x]` by this workflow's
`update-roadmap` stage, with no other byte changed.

**The tests, re-pointed rather than piled on.** `tests/prompt_workflow_harness.py` loses the `P0`
report writer and the post-preflight explode helper the review loop no longer needs;
`tests/test_prompt_workflow_preflight_report.py` is rewritten around the rung with one case per
outcome, each asserting the exit code, that no branch, worktree or run directory exists
afterwards, and that no Pi invocation happened — plus the control-tree-only case and the
takeover case. The session-id regression in `tests/test_prompt_workflow_preflight.py` is renamed
and re-baselined so a real run's first stage is `task-prompt` and its Pi argv carries no
`<planned>` id; that assertion is what closes the `PLANNED_RUN_ID` defect. The remaining
prompt-workflow suites are adjusted to the new shape — no pre-worktree stage, every stage in the
task worktree, a commit that owns the prompt alone, a control worktree left clean — and
`tests/test_cli.py` sweeps the retired surface: `P0` absent from the prompt inventory and no
`_invoke_preflight_stage` anywhere under `aidw/`, while pinning `require_preflight` as a
`config show` leaf and part of `config_hash`.

## 4. What it deliberately did not do

The task stops short of 07-C8.4 entirely, and the build results record each omission as
intended. There is no `aidw preflight` command, no sixth workflow, no `-preflight` branch or PR,
no `--resume` re-validation and no `## Decision` completeness rule — those are the next entry's
job. `.pi/prompts/task-preflight.md` is neither copied, rewritten nor deleted, because C8.4
copies it over `prompts/preflight.md` first and retires it.

Nothing was retired prematurely: `prompts/preflight.md`, its `REQUIRED_PROMPTS` row and
`agent-configs/preflight.yaml` remain byte-identical and unreferenced by any stage, precisely
because C8.4 re-renders them for the new command. The sixteen historical
`docs/implementation-results/*/preflight.md` reports were neither renamed nor migrated; the new
name `preflight-report.md` applies to new runs only, and is deliberately not `preflight.md` so a
roadmap entry spelling a `<NAME>.md` token cannot resolve it ambiguously.

No gate was introduced for the preflight — no `approve-preflight-report`, no protected-gate
entry, no `gates:` key — because the merged preflight PR *is* the approval. And
`require_preflight` was kept repo-wide on `ResolvedConfig` only: no chain sheet, step policy or
workflow block carries it. Finally, this stage opened no PR and committed nothing; delivery is
the `/pr` stage's work.

## 5. Verification

The gate commands are the repository's own five, taken verbatim from `AGENTS.md`, each run
through `aidw gate run` with the four write-target scopes of this workflow's stages. Recorded
outcomes:

The install gate passed — `uv sync --frozen`, with the frozen lock satisfied and `uv.lock`
untouched. The test gate passed: 3343 tests, `3343 passed in 59.13s`. It is recorded as
**reused**, not re-run: `aidw gate run suite` cited the existing pass for tree `1da721773cc0` at
`2026-12-06T07:32:22Z` from the `update-traceability` stage under an identical `--ignore` scope,
so no second suite run was bought. `aidw doctor` passed with `26 checks: 0 failed, 2 warning(s)`
— the warnings being the expected dirty working tree and a missing `.mcp.json`. `aidw agents
validate --strict` passed with `12 agent config(s): 0 error(s), 0 warning(s)`, and `aidw prompts
check` passed with `resolved repo prompts: 0 error(s), 0 warning(s)`, `preflight.md` still
resolving to the toolkit default. `git diff --check` on the working tree passed (exit 0).

Two gate rows could not be run and are recorded honestly rather than filled in. **Build** is
**unverified**: `AGENTS.md` defines no build command and says to run exactly its five gates and
only those, so `uv build` was not run. **Lint** is **unverified** for the same reason from the
other side — no linter is configured (`docs/specs/07-quality.md` §15) and `AGENTS.md` forbids
adding one. Within the suite table, the task's named subset
(`test_prompt_workflow_preflight_report.py`, `test_prompt_workflow_preflight.py`,
`test_target_config.py`, `test_target_repo_config_doc.py`, `test_workflow_stages_doc.py`) is
recorded as covered by the full-suite pass, with no per-file count: obtaining one would mean a
second run of the same suite.

Of the task-specific gates, three passed as recorded. `aidw config show` reads
`require_preflight: True (config)` in this repository. `git diff --stat` on the schema shows one
`require_preflight` property object added (4 added lines, 0 removed) and no other change. The
retired-surface sweep is clean by read-only inspection: `_invoke_preflight_stage` has no match
under `aidw/`, and no `"P0"` stage id literal remains in `aidw/stage_registry.py` — also pinned
by `tests/test_cli.py`.

The `uv run --frozen aidw prompt 08 MR1 MR1.1 --dry-run` gate is recorded as **partially
observed**. The rung's note printed verbatim, but the process exited 4 with "another aidw run is
already active in worktree …" from `aidw.lock.RunLocked`. That lock is this record stage's own
run, so the invocation was refused before planning the stages, and the exit-0/two-stage-plan
half of the claim could not be observed. The build results treat the refusal as a declared
precondition (`EXTRACTION.md` §3.2), not a defect in the change.

Three task gates are recorded as **unverified**, each with its reason. A real
`aidw prompt 08 MR1 MR1.1` with the report absent refusing exit 2 naming the path and producer
was not run, because a real run would acquire the run lock, create run state and invoke the
workflow — things this stage must not do — and the same worktree lock applied; it is covered
instead by `tests/test_prompt_workflow_preflight_report.py` in the full-suite pass. A `READY`
report letting a real run proceed to `task-prompt` was not run because that path invokes Pi,
which this stage must not do; it is covered by the same module and by
`tests/test_prompt_workflow_preflight.py`'s session-id regression. `require_preflight` reading
`false` (source `default`) for a repo that does not declare it was not demonstrated because it
would need a scratch target repo; it is pinned by `tests/test_target_config.py` in the
full-suite pass.

Three further recordings matter to a reader of this change. The change set moved after the first
test verdict: commit `41fb8fb` corrected the task prompt's requirement 7 and condensed the
opt-in comment, and the gate above is the first to cover that tree (`1da721773cc0`), not the
earlier one. `git diff --check` across the full change set against `main` reports nine
trailing-whitespace lines, all inside `docs/implementation-results/07-C8.3/preflight-report.md`
(lines 56–64), a file another stage committed; the working-tree diff is clean and this stage
does not edit that artifact. And `summary.md` and `integration-test-guide.md` sit untracked in
the same results directory, written by this workflow's later stages; they fall inside the
`--ignore` scope and this stage neither writes nor edits them.

The human-reviewer checklist in the build results records one of its five items as already
confirmed — `aidw config show` reading the key with source `config` — and four as outstanding
reviewer actions: the four exit codes landing before branch setup, the run lock, `create_run` and
the prompt file with the rung skipped on takeover; the commit point owning the prompt alone with
no `PLANNED_RUN_ID` session id left; the stage registry agreeing with
`docs/specs/workflow-stages.md`; and exercising the `--dry-run` and real-refusal rows outside an
active run, since this stage's own worktree lock prevented them.
