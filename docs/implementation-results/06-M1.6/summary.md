# Summary — M1.6: Decompose `review.run` into named phases

## The problem it was solving

`aidw/workflows/review.py:run` had grown into a single ~422-line body that carried the whole
`aidw review --pr <n>` pipeline in one function: the preflight ladder, the `gh`/PR/base checks,
the worktree locate and re-resolve, lock acquisition, planning, the dry-run terminal, the R1
review and the fail-closed verdict/findings ladder, and the R2 publish path with its success
terminal. That concentration made the orchestrator hard to read and hard to change safely,
because every refusal, every exit code and every piece of recorded state lived side by side in
one region.

The design already authorises the remedy. §17 row Z23 records that the package's complexity is
concentrated in exactly five `run()` functions (including `review.run`, then quoted at 458
lines / complexity 88 in the roadmap, a stale pre-M1.4 figure) and authorises a
behaviour-preserving decomposition into named phase pipelines, with no per-task decision row,
no new checker or config key, and no change to dry-run plans, exit codes, `state.json`/`run.log`
shape or the workflow specification in §8.3. M1.6 is the second application of that decision
after the M1.5 `approve.run` pilot.

## The core idea

The central decision was to turn `run` into a 59-line driver that sequences six named
module-level phase functions — preflight, lock, plan, dry run, review, publish — and to let the
phases communicate through small frozen result dataclasses and a frozen `_Stop(code)`
early-exit marker, copying the M1.5 pilot idiom. Each phase owns its own refusals, refusal text
and exit-code choice; the driver owns only sequencing, acting on `_Stop`, and the return
decision. That division is what made the rest of the work follow: the fail-closed verdict
ladder could be extracted to `_verdict_decision` in its exact original order, the nested
`run_spec` could be hoisted into a shared module-level `_run_spec`, and the lock could be
released through one `try/finally` around every post-lock phase.

Where alternatives existed, the recorded material states the choice and its reason: phases
return a small result or an early-exit marker rather than sharing mutable state, because Z23(a)
asks for exactly that; `run_stage` and `load_all` stay module-global names called unqualified,
rather than being qualified or aliased, because the existing tests monkeypatch
`review_workflow.run_stage` and `review_workflow.load_all` and a qualified call would silently
run a real stage or read real config; and R1/R2 are located by id through `_index_of`, with R2's
`verify` postcondition attached in the plan phase, rather than by position, so repo-added stages
run in declared order and a publisher that publishes nothing fails the stage. The region-to-
phase mapping was prompt-fixed to the six natural phases, since Z23 fixes only the named-phase
shape and not the mapping.

## What was built, piece by piece

The work is a production-plus-test diff to `aidw/workflows/review.py` and
`tests/test_review_workflow.py`, plus the committed task prompt.

In `aidw/workflows/review.py`, the six phases now carry the pipeline in order. `_phase_preflight`
calls the shared `run_preflight` helper (M1.4, unchanged), performs the `gh`/PR/base checks, and
locates and re-resolves the PR-head worktree, reloading agents through the module-global
`load_all` and applying the `--force-model` "reviewer != author" warning filter at both the
preflight hook and the worktree reload. `_phase_lock` acquires the per-worktree lock keyed on the
re-resolved `repo.root`, including on the dry-run path. `_phase_plan` establishes the run record
and logger, plans the stages, attaches R2's `verify` by id, and splits the plan into
`before_r1`/`between`/`after_r2`. `_phase_dry_run` owns the byte-identical planned-output
terminal and returns `_Stop(0)`. `_phase_review` runs the before-R1 stages, R1, the artifact
write, and the fail-closed verdict decision, returning either a reviewed result or a `_Stop`.
`_phase_publish` runs the between and R2 stages, parses the publish result, runs the after-R2
stages, and owns the success terminal.

Supporting the phases are the `_Stop` marker, the `_Preflight`/`_Locked`/`_Planned`/`_Reviewed`
result types, and module-level helpers: `_locate_worktree`, `_new_run_record`,
`_verdict_decision`, `_run_spec` (the hoisted nested helper shared by review and publish), and
the `_author_warning_hook`/`_filter_author_warnings` pair. `run` itself wraps every post-lock
phase in `try/finally: locked.run_lock.release()`, so a refusal or `_Stop` on any of those paths
still releases the lock and cannot deadlock the next run.

The behavioural contract was left intact and is what the test change proves. The public
signature is unchanged, including the unused `approve_all` parameter; `R1`, `R2`, `MANIFEST_REL`
and `PR_FOLLOWUPS` keep their values; every exit code and refusal precedence is preserved; the
fail-closed ladder keeps its order (empty output → 1 `FAILED`, ambiguous → 3, Blocked → 3, no
parsed findings and not Approve → 3, Approve with no findings → 0 with
`followups_published=False`, manifest `problems` → 3, publish → 0 with
`followups_published=True`), with `followups_published` written only on the two success exits.
Dry-run output, the dry-run's empty `runs/` directory, the manifest path and the recorded
`state.json`/`run.log` shape are preserved.

In `tests/test_review_workflow.py`, the existing test bodies and assertions are unchanged.
New coverage asserts the driver signature and the six-phase line/docstring budgets, the
`--force-model` filtering at both preflight rungs, the missing-`gh` exit 4 with no run state,
the ambiguous and request-changes-without-findings exit 3 with no follow-up key, a core-stage
failure exiting 1, and lock release on the ambiguous and empty exit paths. The other
orchestrators are untouched, so M1.7–M1.9 remain the tasks that will copy this idiom into
`implement.run`, `fix.run` and `prompt.run`.

## What it deliberately did not do

The task explicitly left the following out, each for a stated reason, so none of it should read
as an oversight.

It did not decompose any other workflow: M1.7 (`implement.run`), M1.8 (`fix.run`) and M1.9
(`prompt.run`) are separate tasks, and no other `aidw/workflows/*.py` `run()` body was touched.

It did not re-implement behaviour while moving code. `plan_stages`/`run_stage` grouping,
`_index_of`, `_read_out`, `_write_artifacts` and R2's verify attachment were not rewritten;
under Z23 this task moves code into phases without changing what any of it does. Likewise it did
not change `run`'s signature, the `R1`/`R2`/`MANIFEST_REL`/`PR_FOLLOWUPS` constants, or the
`aidw.workflows.implement.worktree_add_command` import.

It introduced no new checker, status vocabulary, config key, `when=` token,
`REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry or CI gate, made no `design.md` change (Z23 already
authorises the decomposition, and no new §17 row was opened), and did no test re-baselining.
No commit, push or pull request was made from this stage; the `/pr` stage owns delivery.

## Verification

The build results record the full top-level gate set for this branch, all run through
`aidw gate run <key> -- <command>` with the run's declared scope. `uv sync --frozen` passed (gate
`install`), `uv build` passed (gate `build`, producing the 1.6.1 sdist and wheel), and the full
`uv run --frozen pytest` passed with 2693 tests in 46.51s. That suite result is cited from gate
`suite` on tree `656859fb5c74`, recorded by stage `test`; the record stage confirmed reuse of the
gate rather than re-running the suite for identical content. `uv run --frozen aidw doctor` passed
with 25 checks and 2 warnings, `aidw prompts check` passed with 0 errors and 0 warnings, and
`aidw agents validate --strict` passed for 11 agent configs. `git diff --check` exited 0 with no
output.

The task-specific gate rows also passed. `run` is 59 lines and sequences the six phases; every
phase has a docstring and is within the ~80-line budget as measured with the roadmap's ast
snippet (`_phase_preflight` 80, `_phase_lock` 20, `_phase_plan` 70, `_phase_dry_run` 38,
`_phase_review` 60, `_phase_publish` 71, with helpers at 69/46/61/26 lines). The driver
signature and the module constants are asserted by
`test_review_driver_contract_and_phase_shape`; grep confirms `run_stage` and `load_all` are still
called by their unqualified module-global names; exit-code and refusal precedence are covered by
the 36 tests in `tests/test_review_workflow.py` and 100 in `tests/test_stage_registry.py`, both
collected inside the full-suite invocation with existing assertions unchanged; and the diff names
only `aidw/workflows/review.py`, `tests/test_review_workflow.py` and the committed task prompt,
with no `design.md` change.

One row is honestly unverified: no lint, formatter or type-checker was run, because the repo
configures none and `AGENTS.md` names only the five gate commands, so there is no lint command
to run. The build results also record two observations that qualify the above rather than
changing it: the working tree carried the two implementation files as uncommitted modifications
at record time, and the gate tree `656859fb5c74` covers that working-tree content; and the
roadmap's "458 lines, complexity 88" figure is stale, with the ast snippet used for shape proof
instead of chasing that count.
