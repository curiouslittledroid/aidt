# Summary — M1.7: Decompose `implement.run` into named phases

## The problem it was solving

`aidw/workflows/implement.py:run` was a single orchestrator body carrying the whole
`aidw implement` pipeline: the preflight ladder, task-id and branch derivation, the worktree
locate and re-resolve, prompt resolution, the roadmap-tick target, the per-worktree lock, the
plan and dry-run terminal, the serial and `--parallel` dispatch with their stage withholding and
verdict stops, the I6 commit/PR run, the post-PR stages and the record terminus. That
concentration — the largest orchestrator so far, quoted in the design at 778 lines with
complexity 139, a figure the build results record as stale relative to later work — made every
refusal, every exit code and every piece of recorded state live side by side in one region, and
made the body hard to read and unsafe to change.

The remedy was already authorised. §17 row Z23 records the decision that the five concentrated
`run()` functions are decomposed behaviour-preservingly into named phase pipelines, each phase
with its own docstring and a line budget, with no per-task decision row, no new checker or
config key, and no change to dry-run plans, exit codes, `state.json`/`run.log` shape or the §8.2
workflow specification. M1.7 is the first application of that idiom to `implement.py`, after the
M1.5 `approve.run` pilot and the M1.6 `review.run` application.

## The core idea

The central decision was to reduce `run` to a 72-line driver that sequences named module-level
phase functions and to let them communicate through small frozen result dataclasses
(`_Preflight`, `_Worktree`, `_Located`, `_Locked`, `_Planned`) and a frozen `_Stop(code)`
early-exit marker — the M1.5/M1.6 idiom. Each phase owns its own refusal text, exit code and
exit-owned writes; the driver owns only sequencing and acting on `_Stop`. That division is what
made the rest follow: the refusals stayed in their original order, the tick could become two
distinct phases, and the lock could stay in one `try/finally` spanning every post-lock path.

Two further decisions shaped the work. The 15 keyword-only parameters are frozen once into a
`_Request` dataclass handed to every phase, which keeps the public signature byte-identical
instead of threading a 15-argument signature through each phase. And the former closures
(`_should_run`, `_record_skip`, `_forced_by_from`, `_withhold_paths_stage`, `_withhold_stage`,
`_execute_stage`) were hoisted to module-level helpers with their captured state threaded as
explicit arguments, so the driver contains no nested function and `state`/`logger`/`from_index`/
`tick`/`roadmap_file` are visible at the call site rather than captured silently. Where Z23 left
the region-to-phase mapping open, the task prompt fixed it to the natural split and allowed a
region to move between adjacent phases; here the roadmap-tick target became its own
`_phase_tick_target` rather than staying inside preflight.

## What was built, piece by piece

The diff is a production-plus-test change to `aidw/workflows/implement.py` and a new
`tests/test_implement_workflow_phases.py`, plus the committed task prompt.

In `aidw/workflows/implement.py` the driver now builds the `_Request` and calls
`_phase_preflight`, `_phase_worktree`, `_phase_tick_target`, `_phase_lock`, `_phase_plan`,
`_phase_execute`, `_phase_pr`, `_phase_post_pr` and `_phase_record`, returning the `_Stop` code
when a phase refuses or fails. `_phase_preflight` (81 lines) derives the task id and branch and
runs the shared M1.4 `run_preflight` ladder unchanged, plus the still-running/resume/`--from`
guards; `_phase_worktree` (98) locates or plans the worktree and re-resolves `load_all`;
`_phase_tick_target` (36) finds the roadmap file and its pre-tick bytes; `_phase_lock` (16)
acquires the per-worktree lock; `_phase_plan` (71) does `config_identity`, the
`planned_run`/`create_run` selection, the logger and header, `plan_stages`, the `pr_index` split
and the dry-run terminal; `_phase_execute` (16) dispatches to `_phase_serial_dispatch` (11) or
`_phase_parallel_dispatch` (36); `_phase_pr` (69) runs I6; `_phase_post_pr` (30) runs the
post-PR stages; `_phase_record` (12) writes the artifacts and returns `SUCCEEDED`.

The five sections the roadmap names are each their own phase. The serial loop and the
`--parallel` group dispatch are separate phases; the roadmap tick is split into
`_phase_tick_withhold` (40), which applies the evidence-red skip, and `_phase_tick_settle` (20),
which calls `settle_roadmap_tick` only for a succeeded, non-withheld `I7` record — and both are
reached from the serial and the parallel path, preserving the byte-exact tick postcondition. I6
is `_phase_pr` and the post-PR stages plus success terminal are `_phase_post_pr`.

Three invariants hold the behaviour together. `from_index` is re-derived from the run-path
`plan` names (`_from_index`), never from a registry index, and `_forced_by_from` compares against
that plan index, so a repo-added stage declared before a named one cannot shift `--from` or
resume to the wrong stage (E4.5b/Z26). The lock's `try/finally: locked.run_lock.release()` stays
in the driver and wraps every post-lock phase including each `_Stop`, so a BLOCKED or FAILED
exit cannot deadlock the next run. And the `planned_run`/`NullLogger`/`PLANNED_RUN_DIR_TEXT`
selection stays in `_phase_plan`, so `--dry-run` still acquires the same lock and creates no run —
no `runs/` entry, no `run:` line, no `RunLogger`/`create_run`/`save` call (W1.2/Z14). The
existing helpers `effective_parallel_groups`, `build_plan`, `settle_roadmap_tick`,
`roadmap_tick_evidence`, `paths_changed_reason`, `change_set_paths`, `_parse_test_verdict`,
`_test_verdict_stop`, `_latest_implement_run`, `_record_pr`, `_write_artifacts`, `_gate_summary`,
`worktree_add_command` and `resolve_prompt_argument` are unchanged and are called by the phases.
`run_stage`, `load_all`, `decide`, `change_set_paths` and `_confirm_resume` remain module-global
names called unqualified, because the existing test modules monkeypatch
`implement_workflow.<name>` and a qualified or aliased call would silently run a real stage or
read real config in the suite.

In `tests/test_implement_workflow_phases.py` the structural contract is pinned as nine tests: the
keyword-only signature and `-> int` return, the `_phase_*` set with docstrings and line budgets
(`run` ≤ 80, each phase ≤ 100), the absence of nested functions in the driver, the frozen result
dataclasses and `_Stop`, the module-global monkeypatch seams and the module-level names the other
test modules read, plus properties for `_from_index`/`_should_run`/`_forced_by_from`. It parses
`implement.py` with `ast`, so a rename, a dropped phase or a closure moving back inside `run`
fails loudly instead of passing silently.

## What it deliberately did not do

Nothing here is an oversight; the task named each exclusion.

It did not decompose any other workflow. M1.8 (`fix.run` plus its revision-loop extraction) and
M1.9 (`prompt.run` plus its revision-loop extraction) are separate tasks, and no other
`aidw/workflows/*.py` `run()` body was touched. This task is the template those two will copy.

It did not re-implement behaviour while moving code.
`effective_parallel_groups`/`build_plan`/`settle_roadmap_tick`/`roadmap_tick_evidence`/
`_parse_test_verdict` and the preflight ladder were not rewritten; under Z23 the code moved into
phases without changing what any of it does.

It did not change the public contract: `run`'s signature, the module constants (`GATE`,
`TEST_STAGE_NAME`, `TEST_FAILING_CRITERIA_KEY`), any exit code, any printed dry-run or plan byte,
or any recorded `state.json`/`run.log` shape stayed as they were. It introduced no new checker,
status vocabulary, config key, `when=` token, `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry, stage
id, prompt file or CI gate, made no `design.md` change (Z23 already authorises the decomposition,
and no new §17 row was opened), and did no test re-baselining. No commit, push or pull request
was made from this stage; the `/pr` stage owns delivery.

## Verification

The build results record the top-level gate set for this branch, each command run through
`aidw gate run <key> -- <command>` with `--ignore` on the four document trees the run cannot
read, and `aidw gate` computed tree `11c18514153d` from the current working tree for every row.
`uv sync --frozen` passed (gate `sync`), `uv build` passed producing the 1.6.1 sdist and wheel
(gate `build`), `uv run --frozen pytest` passed with 2702 tests in 51.87s (gate `suite`),
`uv run aidw doctor` passed with 25 checks and 2 warnings, `uv run aidw agents validate
--strict` passed for 11 agent configs, and `uv run aidw prompts check` passed with 0 errors and
0 warnings. `git diff --check` exited 0 with no output. The suite, install, doctor, agents and
prompts results are cited from `aidw gate` records on that tree rather than re-run, and the
build results state that re-asking the gate printed `reused: …` for each.

The task-specific rows passed as well. `run` is 72 lines by the ast measure and its body only
builds `_Request` and calls the nine phases; every phase has a docstring and is inside the
~100-line budget (`_phase_worktree` 98, `_phase_preflight` 81, `_phase_plan` 71, `_phase_pr` 69,
`_phase_tick_withhold` 40, `_phase_tick_target` 36, `_phase_parallel_dispatch` 36,
`_phase_post_pr` 30, `_phase_tick_settle` 20, `_phase_lock` 16, `_phase_execute` 16,
`_phase_record` 12, `_phase_serial_dispatch` 11). The driver signature and module constants are
asserted by `test_implement_driver_contract_and_phase_shape`, which also proves the absence of
nested functions and that the five monkeypatch seams stay module-level. The `_from_index` and
`_forced_by_from` properties pass inside the full suite.

Behaviour preservation is evidenced by the split modules: all 11 `tests/test_implement_workflow_*.py`
modules passed with 143 tests (gate `smoke`, tree `11c18514153d`), with no test body edited; the
new phases module contributed 9 of those tests, and `tests/test_plan_stages.py` (58),
`tests/test_stage_registry.py` (100) and `tests/test_verdict.py` (16) are recorded as collected
and run inside the full-suite invocation, unchanged. The diff names only
`aidw/workflows/implement.py`, `tests/test_implement_workflow_phases.py` and the committed task
prompt, and `design.md` is not in it.

One row is honestly unverified: **Lint** — the repo configures no linter, formatter or
type-checker, and `AGENTS.md` names only the five gate commands, so there is no lint command to
run.

Two recorded observations qualify the above rather than changing it. The working tree carries
`aidw/workflows/implement.py` as a modification and `tests/test_implement_workflow_phases.py` as
untracked at record time, and tree `11c18514153d` covers that working-tree content rather than
the committed prompt alone. The build results also record that an **earlier `suite` record for
this run failed** — `failed (1 failed, 2702 passed)` against tree `ab9ed0509c7a` at
2026-12-01T02:34:52Z, a tree whose content differs from the current one — while the suite
recorded for tree `11c18514153d` passed; no failure was observed for the tree the build results
document, and nothing here should be read as a retry-and-fix narrative the build results do not
contain.
