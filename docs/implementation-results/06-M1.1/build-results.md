# Build Results — M1.1: Decouple `doctor` from `workflows.prompt`

**Branch:** `06-M1.1`
**Date:** 2026-12-01
**Spec:** design.md §8.1, design.md §4, design.md §17 (Z23)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Move G1.3's one numbered spec-document filename rule (`spec_document_number` and
its `_SPEC_DOCUMENT_RE`) out of the `aidw.workflows.prompt` workflow into a new non-workflow
module `aidw/specs.py`, so `aidw doctor` no longer reaches into a workflow's internals.

| Decision | Why it matters |
|----------|---------------|
| New module `aidw/specs.py` rather than an existing shared module | The predicate is G1.3 spec-resolution, not config loading; it keeps `aidw/target_config.py` config-only while giving both importers one non-workflow home. |
| Keep the predicate byte-identical (`^Design (\d+(?:\.\d+)?) - `, same signature) | The move is import relocation only; `_spec_document_matches`, `_spec_gaps` and the doctor `specs dir` WARN semantics must stay unchanged. |
| Re-export via a module-level `from aidw.specs import spec_document_number` in `prompt.py` | `prompt_workflow.spec_document_number` and the identity assertion in `tests/test_doctor.py` keep working, and `tests/test_roadmap_format.py` keeps importing it from the workflow module. |
| Move `_SPEC_DOCUMENT_RE` with the function | A stale second copy would recreate the "two copies can disagree" failure the shared import exists to prevent. |
| Layering direction is one-way | Workflows may import shared modules; a shared module never imports a workflow (`grep -r "from aidw.workflows.prompt" aidw/` returns nothing). |

**Where it fits in the roadmap:** Epic M1 (Orchestrator decomposition, `06 - Orchestrator
decomposition.md`), task M1.1 — the smallest task and warm-up for the phase. It depends on the
G1.3 work recorded in Z22 and establishes the layering rule (nothing outside `aidw.workflows`
imports a workflow) that M1.2–M1.9 rely on. No follow-on task imports this module directly.

**Scope:** Creates `aidw/specs.py`, re-imports in `aidw/workflows/prompt.py`, re-points
`aidw/doctor.py`'s import and its two stale references, and updates `tests/test_doctor.py` to
import from the shared module while keeping the identity assertion; adds `tests/test_specs.py`
contract tests for the predicate and the layering rule. It deliberately stops short of any
logic change, test-file reorganisation, orchestrator decomposition, design.md edit, config key,
checker or inventory entry.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/specs.py` | Created | Non-workflow module owning `_SPEC_DOCUMENT_RE` and `spec_document_number`, with a docstring citing design §8.1 and the one-copy/shared-status rationale. |
| `tests/test_specs.py` | Created | Contract tests: pure predicate cases, signature/purity/determinism, one-copy identity across `specs`/`doctor`/`prompt`, the one-direction import rule, and a seeded property sweep. |
| `aidw/workflows/prompt.py` | Modified | Deletes the local `_SPEC_DOCUMENT_RE` and `spec_document_number`; adds a module-level `from aidw.specs import spec_document_number` so `_spec_document_matches` and `prompt_workflow.spec_document_number` keep working. |
| `aidw/doctor.py` | Modified | Imports `spec_document_number` from `aidw.specs` instead of the workflow; updates the import comment and `_check_specs_dir` docstring to name the shared owner. |
| `tests/test_doctor.py` | Modified | Imports `spec_document_number` from `aidw.specs`, keeps `doctor.spec_document_number is spec_document_number`, and adds `test_m11_the_specs_dir_check_reads_the_shared_predicate_not_a_workflow`. |
| `docs/task-prompts/06-M1.1-prompt.md` | Created | Task prompt (committed earlier on this branch). |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages`) |
| Build | `uv build --out-dir <tmp>` | ✅ Pass (`aidt-1.6.1.tar.gz` and `aidt-1.6.1-py3-none-any.whl` built) |
| Test | `uv run --frozen pytest` | ✅ Pass (`2655 passed in 58.03s`) — cited from reusable gate `suite`, tree `057606c669f5`, stage `update-traceability`, 2026-11-30T19:55:20Z |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`25 checks: 0 failed, 2 warning(s)`) — cited from reusable gate `doctor`, tree `057606c669f5`, stage `test`, 2026-11-30T19:52:57Z |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass (`11 agent config(s): 0 error(s), 0 warning(s)`) |
| Whitespace | `git diff --check` | ✅ Pass (no output) |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 2655 | ✅ Pass (`2655 passed in 58.03s`, gate `suite`) |
| `tests/test_specs.py` | — | ✅ Included in the full suite above; not re-run separately |
| `tests/test_doctor.py`, `tests/test_prompt_workflow.py`, `tests/test_roadmap_format.py` | — | ✅ Included in the full suite above; task-scoped subset not re-run separately |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `grep -r "from aidw.workflows.prompt" aidw/` returns nothing | ✅ No matches (exit 1) |
| `aidw/specs.py` imports nothing from `aidw.workflows` | ✅ Only the docstring names the resolver; no `aidw.workflows` import |
| `doctor.spec_document_number is spec_document_number` identity | ✅ Pinned by `test_m11_the_specs_dir_check_reads_the_shared_predicate_not_a_workflow` (green in full suite) |
| `aidw doctor` output byte-identical before vs after for the same target | ✅ **unverified** — the before-state is not retrievable on this branch without reverting the change, which this stage must not do; behaviour preservation is covered by the unrebaselined doctor/prompt-workflow tests. |

---

## Deviations observed during recording

- **Suite and doctor gates were reused, not re-run** — both were already recorded for the same
  tree `057606c669f5` by earlier stages of this run (`update-traceability` for `suite`, `test`
  for `doctor`), inside the same declared scope. This run cites those recorded observations
  (key, tree, stage, timestamp above) instead of buying the same content twice.
- **The roadmap checkbox stays unticked** — `docs/tasks/06 - Orchestrator decomposition.md` line
  for M1.1 is still `- [ ]`; flipping it belongs to the `update-roadmap` stage (I7), not this
  one.

---

## Non-Goals (NOT implemented)

- ❌ M1.2 — splitting `tests/test_prompt_workflow.py` by area is the next task; no test file was
  split or reorganised here.
- ❌ M1.4–M1.9 — preflight extraction and orchestrator decomposition; no phase function was
  extracted and no `run()` body was touched.
- ❌ No change to G1.3 resolution behaviour (`_spec_document_matches`, `_spec_gaps`,
  `_cited_specs`) or the doctor `specs dir` WARN semantics — byte-identical, behaviour-preserving
  only.
- ❌ No new config key, checker, status vocabulary, or `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS`
  entry.
- ❌ No `design.md` edit — no §17 row and no §4 module-map row (Z23 already records the change).
- ❌ No commit, push, or pull request — the `/pr` stage owns that.
