# Implementation Summary — M1.9: Decomposing `prompt.run`

**Branch:** `06-M1.9`
**Spec:** `design.md` §8.1, `design.md` §4, `design.md` §17 row Z23

## The problem it was solving

`aidw/workflows/prompt.py:run` was the package's largest function — 1,341 lines and a
complexity of 232 when the roadmap entry was written, and slightly larger still by the time
this task ran (later work in H1.3/Z25 had grown it). A single function of that size made the
`aidw prompt <phase> <epic> <task>` workflow's real behaviour hard to read, hard to review and
hard to change safely: its preflight ladder, the author→review→fix reconciliation loop, the
revision budget and terminal-review rule, `blocked:` handling, the approval gate and the commit
tail all lived in one body. Epic M1 had already shown the remedy on the sibling workflows —
`approve`, `review`, `implement` and `fix` had been converted to phase pipelines in M1.5–M1.8 —
so `prompt` was the last function in the package still waiting for that treatment. The task
existed to bring it into line with zero observable behaviour change, so that the workflow's
load-bearing ordering (refusals, exit codes, recorded outcomes) became legible and pinned
rather than implicit in one very long body.

## The core idea

The central move was to split the function at two levels rather than one. `run` itself became a
short driver over twelve named module-level `_phase_*` functions, each carrying its own
docstring and line budget. The revision loop could not be extracted whole inside that budget —
its body was roughly 500 lines — so its interior was further split into eight named round
phases under a module-level `_revise_once(...) -> Continue|Stop` mini-driver, following the
idiom M1.8 had already established for its sibling revision loop. Z23 fixed the two-variant
return type but not how convergence is represented; the choice recorded here is that `Stop`
carries the exit code and the converged `Approve` outcome is a distinct flag on `Continue`,
because routing a successful approval through `Stop` would send it into `_mark_blocked` and
exit 3. Loop-carried state moved onto one mutable `_Loop` carrier rather than being threaded
through the return value, and the old `nonlocal forced_position` closure was replaced by a
mutable `_Selection` record — both decisions preserve state that the post-loop half and the
terminal-review budget rule silently depend on.

## What was built, piece by piece

The heart of the change is `aidw/workflows/prompt.py`. `run` is now a 79-line driver that
sequences twelve `_phase_*` functions, keeping the fail-closed order of the original body
intact: config/path refusal and task resolution first, then the continuation/`--from-prompt`
handling and loop budget, the base-branch and predecessor checks with the dry-run branch, the
worktree and lock phases, the open phase that creates or takes over the run and invokes the
author stage, then the revision loop, then the once-per-run post-loop half that carries the
verdict line, the `approve-task-prompt` gate, review-outcome recording, prompt commit and the
successful `state.status`. The lock's `try/finally: run_lock.release()` deliberately stayed in
the driver so that it wraps every post-lock phase, including every `Stop`, and the dry-run path
still acquires the same lock while writing nothing.

The revision loop body moved into `_revise_once` (47 lines), which sequences eight round
phases and translates their outcomes at its return edge: a round phase's `_Stop(code)` becomes
the loop `Stop` carrying the same exit code, the `Approve` break becomes the flagged
`Continue`, and any other outcome is a plain `Continue`. The three previously nested closures —
`note_from`, `should_run` and `execute_fix` — are now module-level functions with their
captured state threaded explicitly, so that `--from`/resume stage selection still forces a
position on encounter and the fix runner keeps its skip/snapshot/evidence-pointer order. The
loop locals became fields on the `_Loop` carrier (`review_index`, `revisions`, `rounds`,
`fix_batches`, `baseline_prompt`, `previous_review_text`, `verdict`, `review_text`), which
matters because the post-loop records `revisions`/`rounds` and the terminal-review rule reads
`revisions >= loop_max_revisions - 1` against the effective budget for a fix-cycle
continuation. All the monkeypatch seams the existing tests rely on (`run_stage`, `create_run`,
`load_tasks`, `derive_branch_name`, `save`, `decide`, `parse_verdict`, the git helpers and
`lock.acquire`) stayed module-global and are called unqualified; a qualified or aliased call
would silently defeat the patch and invoke a real Pi model.

Alongside the module came `tests/test_prompt_workflow_phases.py`, a 675-line structural shape
test. It is not a behaviour test — the M1.2 split modules already cover behaviour — but the
guard that keeps the decomposition from regressing. It pins `run`'s exact keyword-only
signature and `-> int`, the `DRIVER_PHASES`/`ROUND_PHASES` name sets, each phase's docstring,
the line budgets (`run` ≤ 80, every phase and `_revise_once` ≤ 100), the absence of nested
functions in `run`, the module-global seams, and the `Continue`/`Stop`/`_Loop`/`_Selection`
protocol so that dropping a carrier field fails loudly. The task prompt authored for this
work (`docs/task-prompts/06-M1.9-prompt.md`) is also part of the delivered set, recorded by the
authoring stage and unchanged by the recording stage.

Everything the original function did outside its own body was left alone. The entire pre-`run`
helper set, the citation/preflight/verdict/reconcile/commit logic, the public signature, the
module constants, the exit codes, the printed dry-run/plan/output lines and the recorded
`state.json`/`run.log` shapes were preserved rather than rewritten — the phases call the
existing helpers, they do not re-implement them.

## What it deliberately did not do

The deferred complexity gate — a McCabe or line-count threshold in CI — was left out, exactly
as Z23 names it as its own future task; this task proves the budgets structurally through the
shape test, not through a new gate. It did not re-implement the citation, preflight, verdict,
reconcile or commit logic, nor any pre-`run` helper, because the task is a movement of code
into phases, not a behaviour change. It did not alter `run`'s signature, the module constants,
exit codes, printed lines or any recorded state shape. It did not touch the already-decomposed
`approve.py`, `review.py`, `implement.py`, `fix.py`, or the M1.4 `preflight.py` helper. It added
no new checker, status vocabulary, config key, `when=` token, `REQUIRED_PROMPTS`/
`REQUIRED_SCRIPTS` entry, stage id, prompt file or CI gate, made no `design.md` change and did
not re-baseline any existing test. No pull request was opened — the `/pr` stage owns that.

## Verification

The build results record a green run for every gate this repository defines. The full suite
passed under the recorded `suite` gate with `2720 passed in 46.72s`, and that same row is the
source for the full-suite table — no suite or subset was re-run to obtain a second count. The
install gate (`uv sync --frozen`) passed with 19 packages checked, and the build gate
(`uv build --out-dir <tmp>/dist`) produced both the sdist and the wheel. The doctor gate passed
with 25 checks and 2 warnings, `aidw agents validate --strict` passed with 11 agent configs and
no errors or warnings, and `aidw prompts check` passed with no errors or warnings. The suite,
doctor, agents and prompts outcomes were cited from gates recorded earlier in the same run
against the same tree (`29e23f4ea1c1`), and every cited row names its origin key, tree, stage
and timestamp in the build results. A whitespace check (`git diff --check`) passed with no
output and exit 0.

The task-specific gates were green as well: the serial `pytest -n0` run over the M1.2 split
modules plus the new shape test passed with `315 passed in 98.45s`; the plan-stage and
stage-registry interfaces passed with `158 passed in 5.98s`; and the traceability drift checks
(`test_design_doc.py`, `test_workflow_stages_doc.py`, `test_target_repo_config_doc.py`) passed
with `106 passed in 3.65s`. The shape budgets were measured on this tree as `run` = 79 lines,
the largest `_phase_*` at 99–100 lines, and `_revise_once` = 47 lines, all inside the budgets
the shape test pins.

One row is not a pass: the lint check is recorded as **unverified**. This repository configures
no linter, formatter or type-checker — `AGENTS.md` and `design.md` §15 name `pytest` as the only
verification — so there is no lint command to run, and the build results record it as
unverified with that reason rather than claiming a pass. The build row is the template's build
row (`uv build`) and was actually run here. A further recorded deviation is that the roadmap's
"1,341 lines, complexity 232" figure predates later work: `run` had grown since H1.3/Z25, so the
budget rather than the stale count was the target, and the driver now measures 79 lines.
