# Build Results — 05-Y1.1: Decide how a shipped prompt cites the design of record, and apply it

**Branch:** `05-Y1.1`
**Date:** 2026-12-05
**Spec:** `docs/specs/03-gates-and-prompts.md` §7.1, §7.3; `docs/specs/08-decisions.md` §17
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Settle how a shipped prompt cites this repository's design of record and apply that one form to the nine `design §` sites, so a prompt rendered into a *target* repo no longer names a path or a section number that exists only here.

| Decision | Why it matters |
|----------|---------------|
| Neutralise, not repoint or drop (`docs/specs/08-decisions.md` §17 Z77) | A full `docs/specs/<file>.md §N` path dangles in every target repo and, where the target has its own `docs/specs/`, resolves into the *target's* documents; a bare `Z59` with no log named loses the maintainer trail. |
| The settled form is `the AIDT decision log (Zxx)`, ids comma-separated where a site carries two | One form for all nine sites, stated once in §7.1 so the next prompt edit follows it instead of re-deciding. |
| The `§8.1` on the Z59/Z61 site drops (`design §8.1, §17 Z59/Z61` → `the AIDT decision log (Z59, Z61)`) | The form forbids a section number, and Z61's own §17 row already cites §8.1, so the trail survives without it. |
| The double parenthesis (`(… the AIDT decision log (Z59))`) is kept | The form sits inside existing parentheticals; the owner's bytes are the contract, not a typo to tidy. |
| The guard asserts on rendered text at each stage's arity, never on the template | A repo override or the conventions injection changes the bytes the agent reads, so a template grep proves the wrong text (§7.3, decision D2). |

**Where it fits in the roadmap:** Phase 05 (Pipeline efficiency), task Y1.1 — the roadmap checkbox is `update-roadmap`'s single edit. It builds on Z75 (the specs split) and Z76 (path-form citations, the sibling decision for document citations) and closes the prompt-side half of the "citations that do not travel" problem; the other design-document mentions in these three prompts (`EXTRACTION.md §…`, the bare `§3.3`, the `design.md` §17-row example) remain a separate citation class.

**Scope:** Three shipped prompts (nine sites), one §7.1 convention sentence, one §17 decision row (Z77), and one rendered-convention test module addition. It deliberately stops short of neutralising the other design-document mentions, editing any already-generated prompt under `docs/task-prompts/`, and touching `aidw/prompts.py`, `CONVENTIONS_PROMPTS`, `GATE_PROMPTS` or `aidw/inventory.py`.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/task-prompts/05-Y1.1-prompt.md` | Created | The task prompt for this task (committed on the branch before the implementation). |
| `docs/specs/03-gates-and-prompts.md` | Modified | §7.1 gains the convention sentence: a shipped prompt cites the design of record as `the AIDT decision log (Zxx)`, no path, no section number, asserted on rendered text. |
| `docs/specs/08-decisions.md` | Modified | New §17 row Z77: the three candidates, the settlement (neutralise), the settled form, the nine sites and the gate impact. |
| `prompts/task-prompt.md` | Modified | Six `design §` sites become `the AIDT decision log (Z59 / Z70 / Z13 / Z59 / Z59 / Z59, Z61)`. |
| `prompts/task-review.md` | Modified | Two `design §17 Z59` sites become `the AIDT decision log (Z59)`. |
| `prompts/test.md` | Modified | One `design §17 Z59` site becomes `the AIDT decision log (Z59)`. |
| `tests/test_prompt_neutrality.py` | Modified | Adds the rendered-convention test (three arities, nine sites in document order), the `_dropped_or_dangling` guard and its live fail-closed test. |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` (via `aidw gate run install`) | ✅ exit 0 — `Checked 19 packages in 0.47ms` |
| Build | — (no build command) | ➖ not a repo gate: `AGENTS.md` declares no build command, `docs/aidw/conventions.md` adds none |
| Lint | — (no lint command) | ➖ not a repo gate: `pytest` is the only verification, `docs/specs/07-quality.md` §15 |
| Test | `uv run --frozen pytest` (via `aidw gate run suite`) | ✅ **3333 passed in 58.32s** — cited from this run's recorded gate for tree `2c796ed75d88` |
| Doctor | `uv run --frozen aidw doctor` (via `aidw gate run doctor`) | ✅ exit 0 — `26 checks: 0 failed, 2 warning(s)` (warnings: dirty working tree on `05-Y1.1`; missing `.mcp.json`) |
| Agents validate | `uv run --frozen aidw agents validate --strict` (via `aidw gate run agents-validate`) | ✅ exit 0 — `12 agent config(s): 0 error(s), 0 warning(s)` |
| Prompts check | `uv run --frozen aidw prompts check` (via `aidw gate run prompts-check`) | ✅ exit 0 — `resolved repo prompts: 0 error(s), 0 warning(s)` |
| Whitespace | `git diff --check` | ✅ exit 0 — no output |

The suite row is cited, not re-run:
`reused: gate 'suite' passed for tree 2c796ed75d88 at 2026-12-05T23:12:42Z by stage
'update-traceability' (3333 passed in 58.32s) [scope excludes: docs/architecture,
docs/implementation-results, docs/task-prompts, docs/tasks]`. The scope is the four configured
write-targets this workflow's stages write (`docs/implementation-results`, `docs/architecture`,
`docs/tasks`, `docs/task-prompts`); the tree differs from the one gated at that time only inside
it, so the recorded outcome is this run's own observation. The install, doctor,
agents-validate and prompts-check rows were run in this stage and their one-line outcomes were
observed (`passed: gate 'install' … tree 2c796ed75d88`, `passed: gate 'doctor' … tree
2c796ed75d88`, `passed: gate 'agents-validate' … tree 2c796ed75d88`, `passed: gate
'prompts-check' … tree 2c796ed75d88`).

### `uv run --frozen pytest` (full suite)

Every row is taken from the single full-suite gate identified above; no subset was re-run to
produce a count.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3333 | ✅ Pass (`3333 passed` in 58.32s) |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `uv run --frozen pytest tests/test_prompt_neutrality.py tests/test_prompt_workflow_rendering.py -p no:cacheprovider` (the task's `Done when` focused command) | ✅ Pass — `78 passed in 1.49s` (the new rendered-convention cases green; the render-arity suite green unedited) |
| `grep -rn "design §" prompts/task-prompt.md prompts/task-review.md prompts/test.md` returns nothing | ✅ Verified in this stage: exit 1, no match |
| `tests/test_conventions_injection.py` needed no change (`CONVENTIONS_PROMPTS` untouched) | ✅ Covered by the recorded full-suite gate: the module is unmodified (`git status` shows no change) and passed inside it |

---

## Deviations observed during recording

- **The change set is uncommitted.** `main..HEAD` carries only the task-prompt commit
  (`4ea935d docs: add task prompt for 05-Y1.1`); all six implementation, test and spec changes are
  in the working tree (`git status --short`), and the change set recorded here is the working tree
  relative to `main`. `/pr` owns committing it.
- **No lint or build gate exists in this repo**, so neither a `lint` nor a `build` key was
  recorded; both rows are marked as not-a-repo-gate rather than as passing, and the gates
  `AGENTS.md` actually names (install, test, doctor, agents validate, prompts check) were each run
  under their own key with the same `--ignore` scope.

---

## Non-Goals (NOT implemented)

- ❌ Neutralising the other design-document mentions in these three prompts (`EXTRACTION.md` §3.2/§3.4/§3.8 with D16, the bare `§3.3`, the `design.md` §17-row example) — a different citation class, separate work (`docs/tasks/05 - Pipeline efficiency.md` Y1.1 `Notes`)
- ❌ Regenerating or editing any already-generated prompt under `docs/task-prompts/` — they are the record of past authoring; only the template change and future renders are in scope
- ❌ Any change to `aidw/prompts.py` rendering/injection code, `CONVENTIONS_PROMPTS`, `GATE_PROMPTS` or `aidw/inventory.py`
- ❌ Renaming, adding or removing a prompt (`REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` untouched)
- ❌ Any edit to `docs/tasks/*.md` — the roadmap checkbox is `update-roadmap`'s single edit
- ❌ No commit, push or pull request opened by this stage (`/pr` owns delivery)
