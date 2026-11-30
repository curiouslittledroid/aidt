# Summary — M1.3: Split `tests/test_implement_workflow.py` and `tests/test_fix_workflow.py` by area

**Branch:** `06-M1.3`
**Build results:** `docs/implementation-results/06-M1.3/build-results.md`
**Spec:** design.md §15 (testing strategy), design.md §17 Z23(c) (authorisation for this split)

## The problem it was solving

AIDT's phase 06 decomposition (epic M1) takes the five monolithic workflow orchestrators and
breaks their `run()` bodies into named phase pipelines. That work is only reviewable if the
tests which pin each orchestrator's behaviour can be read and extended area by area, and the two
largest mirror suites were single files: `tests/test_implement_workflow.py` and
`tests/test_fix_workflow.py`. Every later task in the phase — M1.4's shared preflight extraction
and M1.5–M1.9's per-workflow `run()` splits — has to add tests next to a specific area of that
behaviour, and a monolith makes an added test hard to place, hard to review, and hard to prove
unrelated to its neighbours.

The constraint that made this more than a file-shuffling exercise is behaviour preservation.
Decision Z23(c) authorises splitting the mirror test modules by area on the explicit condition
that **no test body changes and the collected test count is identical**, so the existing suite
stays the accepted proof for the decomposition tasks that follow. A split that quietly rewrote an
assertion, or converted a helper into a fixture and thereby changed a test signature, would
destroy exactly the evidence M1.4–M1.9 depend on. Z23 had already recorded the decision, so this
task implements it and opens no new §17 row.

## The core idea

Treat the operation as pure relocation, and resolve every ambiguous helper question by asking
which option leaves test bodies byte-identical. Each file's shared helpers are hoisted **once**
into a non-collected harness module for that file (`tests/implement_workflow_harness.py`,
`tests/fix_workflow_harness.py`), and every test moves into one `*_workflow_<area>.py` module
without a single edited line in its body.

Two alternatives were rejected for stated reasons rather than taste. Merging the two lookalike
helper sets into one shared harness would change fixture semantics, because the two files are
independent (the roadmap Notes say so) and their similarly named helpers are not byte-identical —
`_init_repo` differs, `_roots` differs in its `state_dir_override`, and `_patch` has a different
signature. Converting helpers to pytest fixtures, or importing them from `conftest`, would
rewrite test signatures: the helpers take runtime arguments such as `_patch(monkeypatch)` and
`_make_bare_with_control(tmp_path)`, and two `conftest.py` modules would be collected under one
top-level name. So the harnesses stay plural, and the helpers stay plain functions in a module
pytest does not collect.

## What was built, piece by piece

**Two harness modules, one per split file.** `tests/implement_workflow_harness.py` is now the
single home for the implement suite's cross-area helpers and constants (`_roots`, `_patch`,
`_Recorder`, `_VerdictStages`, and the rest); `tests/fix_workflow_harness.py` does the same for
the fix suite (`_FakeStages`, `_fix_layout`, the `_select_*` helpers, `_tick_records`, …). These
exist because the helper sets dominate both files — nearly every area calls most of them — so
copying them per module is exactly the duplication the task's Done-when forbids. Hoisting them
once also means the per-area modules contain tests and nothing else, which is what makes them
extendable. Neither module is collected by pytest; it is imported by the test modules beside it.

**Ten implement modules.** The roadmap's suggested areas became
`tests/test_implement_workflow_preflight.py` (27 collected),
`..._parallel.py` (11 — group planning and parallel execution),
`..._pr_and_tick.py` (24 — PR creation and roadmap tick), `..._post_pr.py` (5), and
`..._resume.py` (8). The clusters the suggested areas do not name each got their own module, as
the task required: `..._test_verdict.py` (9 — `parse_test_verdict`, Q1.1),
`..._worktree_lock.py` (7 — worktree lock and concurrency),
`..._stage_preflight.py` (14 — stage preflight and repo-added-stage refusals),
`..._when_paths.py` (15 — the `when_paths` gate rule), and `..._withholding.py` (12 — the I3/I4
withholding and forcing block, Z26/X3.1). The module prefix was chosen because it was previously
unused, so the new names cannot collide with anything, and the before/after count comparison
stays scoped to the split set instead of some `test_*` glob that would absorb unrelated modules.

**Seven fix modules.** The suggested areas became `tests/test_fix_workflow_preflight.py` (19),
`..._selection.py` (15 — issue selection and batches), `..._revision_loop.py` (5), and
`..._commit_push_close.py` (26 — the post-loop commit, push and close). The unnamed clusters
became `..._roadmap_tick.py` (16 — the I7 tick), `..._branch_pattern.py` (4 — the
reverse-branch-pattern helpers), and `..._commit_decision.py` (7 — the commit-decision,
green-rule and `is_test_stage` helpers).

**Both monoliths removed.** With every test living in exactly one module, the two original files
are deleted. The complete diff is 21 paths, all under `tests/` — 17 new test modules, two new
harnesses, and the two deletions — so nothing in `aidw/*` production code moved, and no doc that
still names the monolithic files was touched. The relocation is what it claims to be: the
recorded AST comparison finds 124 old and 124 new `def test_*` functions on the implement side and
88 and 88 on the fix side, with no name added or lost and zero bodies differing. Only the import
blocks and the location of the hoisted helpers changed.

## What it deliberately did not do

This task is one prerequisite in a larger phase, and it stops precisely where the next task
begins. M1.4–M1.9 are untouched: no phase function was extracted, no `run()` body in
`aidw/workflows/*.py` was edited, and no production restructuring happened, because those are
separate tasks in the plan of record. No assertion, fixture string or expected output was
re-baselined, reworded or improved — Z23(c) makes body identity the whole argument, so a "small
cleanup" while moving a test would have invalidated it. No config key, checker, status
vocabulary, CI gate or `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry was added, since a
`tests/`-only relocation changes no contract surface.

Documentation was left stale on purpose: `design.md` §17 and `docs/onboarding-overview.md` still
name the monolithic files, and they were not updated because stale doc references are explicitly
out of scope and no new §17 row belongs to this task (Z23(c) already records the split). M1.2's
output — `tests/test_prompt_workflow_*.py` and `tests/prompt_workflow_harness.py` — was neither
reorganised nor re-split. And `tests/conftest.py` gained no guard and no `RUN_LABEL` change: both
suites already write run state under `tmp_path` via `state_dir_override`, never the toolkit
`runs/` tree, so adding one would have been scope creep touching every collected module's session
fixture. Finally, this stage committed nothing, pushed nothing and opened no pull request; the
build results record the PR as not yet opened, and delivery is the `/pr` stage's job.

## Verification

All gates were run through `aidw gate run <key> -- <command>` with the same declared scope as the
earlier stages of the run (`--ignore` for the results, architecture, tasks and task-prompts
document directories), and every freshly run gate was stamped against tree `d9146484e404`.

The full suite passed: `uv run --frozen pytest` reported `2655 passed in 58.34s`, cited from gate
`suite` recorded by stage `impliment-task` on the same tree and the same scope, with `aidw gate`
confirming reuse rather than a re-run. The split set — the 17 new modules together — passed as
`224 passed in 20.52s`, cited from gate `smoke` in the same way. Alongside them, `uv sync
--frozen` passed, `uv build --out-dir <mktemp -d>` built both the sdist and the wheel
successfully, `uv run --frozen aidw doctor` passed with 25 checks, 0 failed and 2 warnings,
`aidw prompts check` reported 0 errors and 0 warnings, `aidw agents validate --strict` reported
11 agent configs with 0 errors and 0 warnings, and `git diff --check` exited 0 with no output.

The task-specific gates are the ones that make the split credible rather than merely green. The
collected counts match exactly per file: 132 before and 132 after for implement
(11 + 5 + 24 + 27 + 8 + 14 + 9 + 15 + 12 + 7), and 92 before and 92 after for fix
(4 + 7 + 26 + 19 + 5 + 16 + 15). No test was added, dropped, merged or renamed. Helper
non-duplication was checked by grep: `_Recorder` is defined only in the implement harness,
`_fix_layout`, `_state_of` and `_tick_records` only in the fix harness, and `_roots`, `_runs_root`
and `_patch` appear once per split set, in that file's own harness and in no test module. The
`tests/`-only scope was confirmed from `git diff HEAD --name-status`, which lists 21 paths, all
under `tests/`. No `design.md` change appears in the diff.

One row could not be verified and stays that way: **lint** is recorded `unverified`, because this
repository configures no linter, formatter or type-checker — `AGENTS.md` names the five gate
commands and nothing else — so there was no lint command to run. One deviation is worth knowing
when reading the counts: both monoliths are deleted in the working tree, so the "before" counts
were reproduced read-only from `git show HEAD:tests/...` into a temporary directory using
`--collect-only` (no test executed), which is sound because both files are import-self-contained.
The full-suite and split-set outcomes are cited from `aidw gate` rather than re-run here, since
re-running identical content would have produced a second, unreviewed result.
