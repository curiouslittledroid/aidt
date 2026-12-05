# Phase 06: Orchestrator decomposition

Behaviour-preserving decomposition of the five workflow orchestrators. The workflow `run()`
functions have accreted one branch per resolved decision (docs/specs/08-decisions.md §17) until the orchestrators
are the one concentrated source of complexity in the package — measured on the current tree:

| Orchestrator | Lines | Cyclomatic complexity |
|---|---|---|
| `aidw/workflows/prompt.py:run` | 1,341 | 232 |
| `aidw/workflows/fix.py:run` | 1,150 | 155 |
| `aidw/workflows/implement.py:run` | 778 | 139 |
| `aidw/workflows/review.py:run` | 458 | 88 |
| `aidw/workflows/approve.py:run` | 249 | 48 |

Everything below the top of that table is healthy: the package modules are small and cohesive,
the config/state/paths layer is well-factored, and the next-largest function (`runner.run_stage`)
is complexity 41. The goal of this phase is to shrink the five `run()` functions into short
drivers that sequence named phase functions, extract the one genuinely duplicated block (the
preflight ladder) into a shared helper, and split the mirror-image test modules so the
decomposition is reviewable — all without changing any observable behaviour. Each task is a
deliberate, self-contained refactor, authorable through the toolkit itself. Ordering below is
the suggested implementation order; the roadmap has no dependency graph, so prerequisites are
named in each entry's `Notes`. The approach is recorded as docs/specs/08-decisions.md §17 decision **Z23**; the tasks implement that one decision and cite `Z23` in their commits.

```bash
uv run aidw tasks --phase 06
uv run aidw prompt 06 M1 M1.1     # then implement, test, review, PR
```

Parser guard (run after any edit to this file — a missing period after the task id silently
collapses every id and breaks `aidw prompt`):

```bash
uv run python -c 'import pathlib; from aidw.roadmap import load_tasks; t=load_tasks(pathlib.Path("docs/tasks"), "[0-9]* - *.md"); assert t, "no tasks parsed"; bad=[x.task for x in t if "." not in x.task]; assert not bad, f"MISPARSE: {bad}"; print(f"{len(t)} tasks, none collapsed")'
```

Verification snippet for the decomposition tasks (reports a module's largest functions so an
agent can confirm the target `run()` shrank and no extracted phase overshot its budget):

```bash
uv run python -c 'import ast,sys; t=ast.parse(open(sys.argv[1]).read()); f=sorted(((n.end_lineno-n.lineno+1,n.name,n.lineno) for n in ast.walk(t) if isinstance(n,ast.FunctionDef)),reverse=True); [print(f"{l:4d} {name}  line {ln}") for l,name,ln in f[:8]]' aidw/workflows/prompt.py
```

The gates every task must keep green (from the repo AGENTS.md, quoted not re-defined):

```bash
uv sync --frozen
uv run --frozen pytest
uv run aidw doctor
uv run aidw agents validate --strict
uv run aidw prompts check
```

## Epic M1: Orchestrator decomposition

- [x] **M1.1. Decouple `doctor` from `workflows.prompt`** (docs/specs/02-architecture.md §4, docs/specs/04-workflows.md §8.1)
  - Done when: `aidw/doctor.py` no longer imports from `aidw.workflows.prompt`; the one shared symbol it needs (`spec_document_number`) lives in a non-workflow module that both `doctor` and the prompt workflow import, so a CLI inspection no longer reaches into a workflow's internals; behaviour is unchanged — `aidw doctor` reports byte-identically for the same target and the prompt workflow's cited-spec resolution is untouched; and the five gates above are green.
  - Deliverable: `aidw/doctor.py` (drop the workflow import), the shared module the helper moves to (a new `aidw/specs.py`, or an existing shared module such as `aidw/target_config.py`), `aidw/workflows/prompt.py` (re-import only), and the tests below.
  - Tests: `tests/test_doctor.py`, `tests/test_prompt_workflow.py` (the spec-document-number and specs-dir cases).
  - Notes: `spec_document_number` is the only symbol `doctor` reaches into a workflow for (grep `from aidw.workflows.prompt`). This is the smallest task and a warm-up for the phase: it establishes the layering rule — workflows may import shared modules, but nothing outside `aidw.workflows` imports a workflow — that the later decomposition relies on. No docs/specs/ change: a layering fix, behaviour-preserving.

- [x] **M1.2. Split `tests/test_prompt_workflow.py` by area** (docs/specs/07-quality.md §15)
  - Done when: the 9,194-line `tests/test_prompt_workflow.py` is split into several modules grouped by the areas named in Notes, with no test body changed (relocation and import/conftest adjustments only); `pytest --collect-only -q` collects the same total number of tests before and after and the full suite is green; no fixture is duplicated (shared fixtures are hoisted to `tests/conftest.py`); and the five gates above are green.
  - Deliverable: the new `tests/test_prompt_*` modules, `tests/conftest.py` (if shared fixtures are hoisted), and removal of the monolithic file.
  - Tests: the full suite — this task is itself test-only, so the whole `pytest` run is the acceptance check.
  - Notes: Suggested grouping: (a) run identity / worktree / branch derivation; (b) preflight (base branch, origin fetch, incomplete prerequisites, spec gaps, path resolution, blocked report); (c) prompt and context rendering (author, reviewer, fixer, gate block, conventions injection); (d) evidence bundle and fix-stage snapshots; (e) the review/fix revision loop (verdicts, delta briefs, terminal review). Pure mechanical relocation — do not "fix" or reword any test while moving it, or the behaviour-preservation argument for M1.4–M1.9 is lost. Do this before M1.4 so the later production tasks extend organised files.

- [x] **M1.3. Split `tests/test_implement_workflow.py` and `tests/test_fix_workflow.py` by area** (docs/specs/07-quality.md §15)
  - Done when: `tests/test_implement_workflow.py` (4,204 lines) and `tests/test_fix_workflow.py` (2,987 lines) are each split by the areas named in Notes, with no test body changed (relocation and import/conftest adjustments only); `pytest --collect-only -q` collects the same total number of tests before and after and the full suite is green; no fixture is duplicated; and the five gates above are green.
  - Deliverable: the new `tests/test_implement_*` and `tests/test_fix_*` modules, `tests/conftest.py` (if shared fixtures are hoisted), and removal of the two monolithic files.
  - Tests: the full suite — test-only task, so the whole `pytest` run is the acceptance check.
  - Notes: Suggested grouping for implement: preflight / group planning and parallel execution / PR creation and roadmap tick / post-PR stages / resume. For fix: preflight / issue selection and batch / the revision loop / post-loop commit-push-close. Same relocation-only rule as M1.2. Depends on M1.2 only for the shared conftest conventions; the two files are otherwise independent of each other.

- [x] **M1.4. Extract the shared workflow preflight into one helper** (docs/specs/04-workflows.md §8, docs/specs/06-configuration.md §12.1)
  - Done when: the five workflows stop each re-implementing the preflight ladder, and a single shared helper (a new `aidw/workflows/preflight.py` exposing one function and a small dataclass, or a function in `aidw/runner.py`) owns `resolve_workflow_config → config_issues → validate_stage_list → declared_stage_issues → format_issues → errors-or-strict`, with each workflow calling it; every refusal path keeps its exact exit code and stderr message, so the existing refusal tests stay green without re-baselining; the helper is pure (no I/O beyond what its arguments name) and its module docstring cites docs/specs/04-workflows.md §8; and the five gates above are green.
  - Deliverable: the new `aidw/workflows/preflight.py` (or the function in `aidw/runner.py`), and the five `aidw/workflows/*.py` files re-routed to it.
  - Tests: `tests/test_prompt_workflow.py` (preflight cases), `tests/test_implement_workflow.py`, `tests/test_review_workflow.py`, `tests/test_fix_workflow.py`, `tests/test_approve_workflow.py`, `tests/test_config.py`, `tests/test_stage_registry.py`.
  - Notes: The ladder is near-identical across the five: `resolve_workflow_config` → `config_issues` early return → `validate_stage_list`/`format_issues` (config-source stages only) → `declared_stage_issues`/`format_issues` → `errors or (strict and warnings)` early return. Own only that ladder here; leave the workflow-specific checks (path validation, base branch, worktree, resume) in place for now — they differ per workflow and are the decomposition tasks' job. Behaviour-preserving: a target repo's refusal for a bad config must be byte-identical. Prerequisite for M1.5–M1.9, which call the helper instead of inlining the ladder.

- [x] **M1.5. Decompose `approve.run` into named phases (pilot)** (docs/specs/04-workflows.md §8.5, docs/specs/02-architecture.md §4)
  - Done when: `aidw/workflows/approve.py`'s `run` (today 249 lines, complexity 48) is reduced to a short driver that sequences named module-level phase functions — preflight, lock, plan, execute, record/report — each phase carrying its own docstring and staying within ~60 lines; the module-level `run` signature and the observable behaviour (dry-run plan, exit codes, recorded gate and stage outcomes) are unchanged, proven by the existing tests passing without re-baselining; and the five gates above are green.
  - Deliverable: `aidw/workflows/approve.py`.
  - Tests: `tests/test_approve_workflow.py`, `tests/test_stage_registry.py`, `tests/test_plan_stages.py`.
  - Notes: Pilot task — establishes the phase-pipeline idiom on the smallest orchestrator so M1.6–M1.9 can copy the shape. Use `run_stage`/`plan_stages` from `aidw.runner` (already the shared seam) and the M1.4 preflight helper. A phase function returns a small result or an early-exit marker; the driver owns only sequencing and the early-return decision, never the validation detail. Do not change the public `run` signature — tests call it directly.

- [x] **M1.6. Decompose `review.run` into named phases** (docs/specs/04-workflows.md §8.3, docs/specs/02-architecture.md §4)
  - Done when: `aidw/workflows/review.py`'s `run` (458 lines, complexity 88) is reduced to a driver within ~60 lines that sequences named phase functions each within ~80 lines; behaviour is unchanged (dry-run, exit codes, recorded outcomes) with the existing tests green unrebaselined; and the five gates above are green.
  - Deliverable: `aidw/workflows/review.py`.
  - Tests: `tests/test_review_workflow.py`, `tests/test_stage_registry.py`.
  - Notes: Follow the M1.5 idiom and use the M1.4 preflight helper. `review` reuses the `implement` workflow's stages — keep those imports; only restructure `run`'s body.

- [x] **M1.7. Decompose `implement.run` into named phases** (docs/specs/04-workflows.md §8.2, docs/specs/02-architecture.md §4)
  - Done when: `aidw/workflows/implement.py`'s `run` (778 lines, complexity 139) is reduced to a driver within ~80 lines that sequences named phase functions each within ~100 lines, with the parallel-group execution and the PR/tick/post-PR sections each becoming their own phase; behaviour is unchanged (dry-run, exit codes, recorded outcomes) with the existing tests green unrebaselined; and the five gates above are green.
  - Deliverable: `aidw/workflows/implement.py`.
  - Tests: `tests/test_implement_workflow.py` (the M1.3 split modules), `tests/test_plan_stages.py`, `tests/test_stage_registry.py`, `tests/test_verdict.py`.
  - Notes: The `parallel` group execution and the sequential `for entry in plan` path are the two densest regions — promote each to a phase. Keep `effective_parallel_groups` and the existing helpers as-is: this task moves code into phases, it does not re-implement the grouping logic.

- [x] **M1.8. Decompose `fix.run` and extract the revision loop** (docs/specs/04-workflows.md §8.4, docs/specs/02-architecture.md §4)
  - Done when: `aidw/workflows/fix.py`'s `run` (1,150 lines, complexity 155) is reduced to a driver within ~80 lines that sequences named phases each within ~100 lines, and the `while True` revision loop's body is extracted into a `_revise_once(...) -> Continue|Stop` function so the loop reads as a driver rather than a ~700-line inline body; behaviour is unchanged (dry-run, exit codes, batch selection, issue close, recorded outcomes) with the existing tests green unrebaselined; and the five gates above are green.
  - Deliverable: `aidw/workflows/fix.py`.
  - Tests: `tests/test_fix_workflow.py` (the M1.3 split modules), `tests/test_plan_stages.py`, `tests/test_stage_registry.py`.
  - Notes: `fix.py` already has in-function helpers (`_approval_round`, `run_commit`, `run_post_loop`) — finish the job upward. Keep the `while True` termination conditions and the per-iteration fail-closed returns identical; only the code's home changes.

- [x] **M1.9. Decompose `prompt.run` and extract the revision loop** (docs/specs/04-workflows.md §8.1, docs/specs/02-architecture.md §4)
  - Done when: `aidw/workflows/prompt.py`'s `run` (1,341 lines, complexity 232) is reduced to a driver within ~80 lines that sequences named phases each within ~100 lines, and the `while True` revision loop's body is extracted into a `_revise_once(...) -> Continue|Stop` function; behaviour is unchanged (dry-run, exit codes, revision budget, terminal review, blocked and reconcile paths, recorded outcomes) with the existing tests green unrebaselined; and the five gates above are green.
  - Deliverable: `aidw/workflows/prompt.py`.
  - Tests: `tests/test_prompt_workflow.py` (the M1.2 split modules, especially the loop module), `tests/test_plan_stages.py`, `tests/test_stage_registry.py`.
  - Notes: Largest of the five — do it last so the idiom is proven. The revision loop (the `while True` around line 3148) is the densest region: extract its body whole, then sub-split within the extracted function if a phase still exceeds ~100 lines. Preserve the exact G2 budget rule (terminal review is always last) and the blocked/reconcile/approve tail.
