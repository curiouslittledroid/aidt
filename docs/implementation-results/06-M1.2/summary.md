# Implementation Summary — M1.2: Split `tests/test_prompt_workflow.py` by area

## The problem it was solving

Before this change, everything the prompt workflow does was verified by a single test file,
`tests/test_prompt_workflow.py`, which had grown to 9,619 lines and held 259 test functions
across every area of the workflow. The build results record that this monolith was the surface
the later decomposition tasks (M1.4–M1.9) would have to extend, and that a 9,619-line file is a
poor place to do that: a reviewer cannot see which tests belong to preflight, rendering,
evidence collection or the review/fix loop without reading the whole file, and every change
lands against one undifferentiated body of tests. The task prompt ties this to design.md §15
(pytest is the only verification) and §17 row Z23, whose part (c) authorises exactly this split,
with the explicit contract that it be relocation only, keep the collected test count identical,
and open no new decision row. Splitting the file first means the production tasks extend
organised files instead of a monolith, and the same conventions can then be reused when M1.3
splits `tests/test_implement_workflow.py` and `tests/test_fix_workflow.py`.

## The core idea

The central decision was that this is a pure relocation, not a cleanup. Every test function and
every helper had to arrive in its new home byte-identical, so that later tasks can argue
behaviour preservation directly from the diff: only import blocks and the location of shared
helpers are allowed to differ. Everything else follows from that constraint — the grouping had
to be chosen so each test lands in exactly one area, the shared helpers had to be hoisted once
rather than copied, and every validation was designed to prove sameness (same collected count,
same test bodies, no duplicated helpers) rather than new behaviour. The build results state the
competing option that was rejected: converting the cross-area helpers into pytest fixtures in
`tests/conftest.py`. That was refused because the helpers take per-test runtime arguments
(`tmp_path`, `monkeypatch`) and `_fake_stages` returns a tuple, so fixture conversion would
rewrite test bodies, which Z23(c) forbids; two `conftest.py` modules are also collected under one
top-level module name, making `from conftest import …` unsafe. The helpers therefore live in one
uniquely named, non-collected module.

## What was built, piece by piece

Nine new test modules were created under `tests/test_prompt_workflow_*.py`, one per area. Five
follow the roadmap Notes' areas: identity/worktree/branch derivation, preflight, prompt and
context rendering, the evidence bundle and fix-stage snapshots, and the review/fix revision
loop. Four more cover clusters the Notes do not name but which the monolith already held:
resume and `--from-prompt`, the L4.3 revision budget together with the L5.1–L5.3 conciseness
tests, G11 spec-gap review, and G12/G13 cited-spec resolution. The one-level-deeper namespace was
necessary because six unrelated `test_prompt_*` files already exist; the build results note that
the same-count comparison is therefore scoped to the split set only and never to the wider glob.
Per-test placement was the implementer's judgement, with each test landing in exactly one module
and keeping its body unchanged. The collected counts recorded for the modules differ from their
raw test-function counts because parametrisation expands some functions into several collected
cases.

The shared machinery moved once into a new `tests/prompt_workflow_harness.py`. This holds the
`RUN_LABEL` constant, the fixture strings and path constants, and the cross-area helpers such as
`_init_repo`, `_make_control_repo`, `_patch_prompt_repo`, `_fake_stages`, `_roots`, `_runs_root`,
`_run_prompt` and the evidence helpers. Its purpose is to satisfy the no-duplication rule without
touching test bodies. Helpers used by only one area (for example the `_l51_*`/`_l52_*` helpers,
`_run_l53_case`, `_spec_*`, `_tree_snapshot`, `_synthesized_*` and `_x21_*`) stayed with their
tests, since they are not cross-area duplication. `tests/conftest.py` was changed only to
re-point the comment that names where `RUN_LABEL` lives — from the old monolith to the new
harness — because its session `_clean_test_runs` fixture deletes `runs/*-pytest-*` and depends on
the label staying in lock-step; `TEST_RUN_LABEL` remained `"pytest"`. With every test relocated,
`tests/test_prompt_workflow.py` was removed. No `aidw/*` production file, and no `design.md` or
other document, was changed.

## What it deliberately did not do

The build results are explicit about the omissions. It did not touch
`tests/test_implement_workflow.py` or `tests/test_fix_workflow.py`; those belong to M1.3. It did
not extract preflight or any phase function, touch an `aidw/workflows/*.py` `run()` body, or
otherwise restructure production code, because M1.4–M1.9 own that work. It did not edit a single
test body — no assertion, fixture string, expected output, in-test docstring or comment was
re-baselined, reworded or "improved" — because the behaviour-preservation argument depends on
byte-identical bodies. It added no config key, checker, status vocabulary, CI gate, or
`REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry. It did not update `design.md` §17 (Z23's part (c)
already records the split), nor `docs/onboarding-overview.md` or any other doc that still names
`tests/test_prompt_workflow.py`; those stale references are out of scope. Finally, it did not
commit, push or open a pull request, which the `/pr` stage owns, and it left the M1.2 roadmap
checkbox unticked because the `update-roadmap` stage owns that.

## Verification

The build results record the full gate list from AGENTS.md as passing for tree `176a7b1f339d`.
`uv sync --frozen` passed, and there is no build command in this repo's gate list, so the Build
row is recorded as not applicable rather than filled with an invented command. `uv run --frozen
pytest` passed with 2,655 tests in 49.90s, cited from the reusable `suite` gate rather than re-run
for the same tree. `uv run --frozen aidw doctor` passed with 0 failed checks and 2 warnings — the
dirty working tree and the absent `.mcp.json` — while `aidw agents validate --strict` and `aidw
prompts check` both passed with no errors or warnings. `git diff --check` found no whitespace
problems. Every gate used the same declared scope, ignoring `docs/implementation-results`,
`docs/architecture`, `docs/tasks` and `docs/task-prompts`.

On the task's own contract, the build results record the same collected count before and after:
304, measured from a `git archive HEAD` export of the pre-split tree (the monolith no longer
exists in the worktree) and from the split-set glob afterwards, with the split set also passing
as a serial run (304 passed in 104.85s, gate `smoke`). An AST comparison found 259 test functions
before and after, with 0 missing, 0 extra, 0 duplicate names and 0 bodies differing. All 59
module-level non-test helpers and constants are accounted for exactly once — 22 hoisted, 37
area-local — each byte-identical to its old definition. A grep for `from conftest import` over
the ten new files returned no match, and `RUN_LABEL` in the harness and `TEST_RUN_LABEL` in
conftest are both `"pytest"`, with the conftest comment naming the harness. The build results
also record that the working-tree status lists only `tests/` paths plus the results document, so
no `aidw/*`, `design.md` or other doc changed. No row in the verification tables was recorded as
failed or unverified; the only non-passing entries are the deliberate `n/a` Build row and the
two informational doctor warnings described above.
