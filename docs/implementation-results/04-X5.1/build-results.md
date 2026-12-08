# Build Results — 04-X5.1: A re-review's finding must become its own child issue, never be absorbed by a closed one

**Branch:** `04-X5.1`
**Date:** 2026-12-08
**Spec:** `docs/specs/04-workflows.md` §§8.3, 8.4; `docs/specs/workflow-stages.md` (`R1`, `F4`); `docs/specs/03-gates-and-prompts.md` §7.2 (frozen marker contract, untouched); `docs/specs/target-repo-config.md` `github:` section (untouched); `docs/specs/08-decisions.md` §17 (Z98, Z99, Z100)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Make a published finding's identity include the review that produced it, so a
re-review's finding always becomes its own child issue instead of being matched onto — and hidden
by — an earlier review's closed child, the defect PR #276 hit where two `Must fix` findings were
reported `preserved closed` and nothing was published.

| Decision | Why it matters |
|----------|---------------|
| The manifest gains one required top-level `reviewId` beside `findings`; a finding's `id` stays the bare, review-local `F{n}` (Z99(1)/(2)) | `logic.py`'s `_ID_RE` and sequential check, `to_manifest_entry` and the prompt's "assign stable IDs in review order" are unchanged, and no manifest can ever store a double-scoped value |
| The publisher composes `<reviewId>:<id>` in exactly one place (`logic.scoped_finding_id`) and renders that into `finding={finding_id}`, its printed child line and the parent-table row | One composition site makes `<identity>:<identity>:F1` unreachable, while the frozen D5 marker templates and the `AIDW_REVIEW_FOLLOWUP_CONFIG` handoff stay byte-identical |
| The identity is `state.run_id` for `review` and `<state.run_id>:<batch.prefix>` (`iter{N}`) for a `fix` re-review (Z98(2)) | Run id alone collides across the iterations of one `fix` run; `iter{N}` alone collides across runs |
| Matching is two marker passes: exact scoped id first, then one open-only legacy pass for a bare `F{n}` marker; a closed bare-`F{n}` child never matches (Z98(3)) | A still-open finding on #263/#252/#254 is not duplicated, while a decided child is never re-absorbed or rewritten |
| `preserved-closed` is answered only by the exact scoped pass | Re-publishing the *same* identity still preserves a decided child; a new review never does |
| The parent table and PR summary are rebuilt from the parent's native children, each child's own marker supplying its scoped id, keyed on the scoped id rather than the bare `finding.id` (Z98(5)) | The rows are the union of every published child — one per finding per review — and cannot drift from GitHub or drop an earlier review's row |
| `to_manifest` fails closed on an identity `validate_manifest` would refuse; `published_rows` refuses a native child whose marker is missing or unclassifiable (Z100(a)/(b)) | An unpublishable manifest is stopped at the shape's own boundary, and a child that cannot be identified is surfaced rather than silently dropped |
| `aidw/github.py:_CHILD_LINE` matches the colon-bearing scoped id while still accepting a bare legacy id (Z100(e)) | Run state keys `child_issues` by the scoped id, and output from an older publisher checkout still parses |

**Where it fits in the roadmap:** Phase 04 (Enhancements), the `X5` review-follow-up epic. It
consumes Z98/Z99 (settled in this task's preflight, `docs/implementation-results/04-X5.1/preflight-report.md`)
and the frozen D5 marker/label contract from §7.2/E6.1; X5.2 — a rejected fix iteration stranding
its child `Status: in progress` — is the next entry and deliberately builds on this identity. The
R1/R2 stage definitions of `review` and the `F3`/`F4` stages of `fix` are where the two write
sites live, so the change is visible in `docs/specs/workflow-stages.md` without adding a stage.

**Scope:** The review identity is written (`aidw/findings.py:to_manifest` plus its two callers in
`aidw/workflows/review.py` and `aidw/workflows/fix.py`), validated (`logic.py:validate_manifest`,
`REVIEW_ID_RE`, `Manifest.review_id`), composed and matched once in the publisher
(`publish_review_followups.py`: `PublishTarget`/`publish_targets`, `find_published_child`,
`published_rows`, `dry_run` mirroring both passes), read back from a child's own marker
(`gh.py:child_marker_value`), and parsed back into run state (`aidw/github.py:parse_publish_output`).
It updates the publisher prompt's manifest key list, the script README, the
`prompt-classification` bucket-`(v)` re-classification of `review-findings-to-github.md`, the
`§8.4`/`§8.3` and `R1`/`F4` spec text, and adds Z100 (the readings this task took) to §17. It
deliberately stops short of any marker-grammar change (no `reviewId` placeholder in the D5
templates, no live-issue marker migration), any `docs/specs/target-repo-config.md` `github:` edit,
any reopening or rewriting of decided children, and any inventory/gate change
(`REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS`, the schema, stage ids and exit codes are untouched).

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/implementation-results/04-X5.1/04-X5.1-prompt.md` | Created | The task prompt for this task, written by `prompt-to-fix` from the preflight report |
| `docs/implementation-results/04-X5.1/build-results.md` | Created | This document — the recorded gate outcomes for this tree |
| `aidw/findings.py` | Modified | Adds `REVIEW_ID_RE` and the required `review_id` argument of `to_manifest`, which fails closed on an identity the publisher would refuse; `to_manifest_entry` is unchanged |
| `aidw/github.py` | Modified | `_CHILD_LINE` matches the composed scoped id (colon included) while still accepting a bare legacy id, so `parse_publish_output` keys `child_issues` by the scoped id |
| `aidw/workflows/review.py` | Modified | The R2 manifest write passes `review_id=planned.state.run_id` — a single `review` run's whole identity |
| `aidw/workflows/fix.py` | Modified | The `F4` publish writes `review_id=f"{opened.state.run_id}:{batch.prefix}"` so each loop iteration of one `fix` run has its own identity |
| `prompts/scripts/review-followup/publish_review_followups.py` | Modified | Composes the scope once (`PublishTarget`/`publish_targets`), matches in the scoped-then-open-only-legacy passes (`find_published_child`, duplicate a `UsageError`), prints `<scoped id>: <action> #N <url>`, answers `preserved-closed` only from the exact pass, rebuilds the parent table and summary from the parent's native children (`PublishedRow`/`published_rows`), mirrors both passes in `dry_run`, and deletes the title-match recovery `legacy_child_number` |
| `prompts/scripts/review-followup/logic.py` | Modified | Adds `REVIEW_ID_RE`, `Manifest.review_id`, the required-and-validated `reviewId` in `validate_manifest`, the single composition site `scoped_finding_id` and the pass selector `is_legacy_finding_id`; `_ID_RE` and the sequential check keep refusing a fused id |
| `prompts/scripts/review-followup/gh.py` | Modified | Adds `child_marker_value`, which reads a child's own marker value back out of the **effective** template by splitting it on `{finding_id}` |
| `prompts/review-findings-to-github.md` | Modified | Documents the required top-level `reviewId` and the bare per-finding `id` in its manifest key list and heredoc example, the scoped marker value, and the scoped/legacy matching and child-derived table rules |
| `prompts/scripts/review-followup/README.md` | Modified | States the manifest's `reviewId`, the single composition, the two matching passes and the child-derived table; updates the `test_publish_logic.py` row |
| `prompts/scripts/review-followup/tests/test_publish_logic.py` | Modified | Adds the fail-closed manifest table, the hand-calculated scoped-id composition and printed line, the PR #276 cases (closed child never absorbs, open legacy reconciled, closed legacy creates, same-scope `preserved-closed`, duplicate markers), the child-derived table/summary cases, the `dry_run` mirror and a seeded scoping property |
| `tests/test_findings.py` | Modified | Pins `reviewId` beside bare `F{n}` ids, the writer's fail-closed refusal and the one shared identity pattern across `aidw` and the scripts |
| `tests/test_github.py` | Modified | Pins `parse_publish_output` keying `child_issues` by the colon-bearing scoped id |
| `tests/test_review_workflow.py` | Modified | Pins `reviewId == state.run_id` in the written manifest and the unchanged `findings.json` evidence artifact |
| `tests/test_fix_workflow_revision_loop.py` | Modified | Pins the `F3→F4` re-review manifest carrying `<run id>:iter1` end to end |
| `tests/test_prompt_classification.py` | Modified | Moves `review-findings-to-github.md` into `RECLASSIFIED_AFTER_CUTOVER` / class `(v)` and out of `BYTE_FROZEN`, asserted in both directions |
| `docs/migration/prompt-classification.md` | Modified | Records the bucket-`(i)` → `(v)` re-classification of `review-findings-to-github.md` (three files now carry `(v)`) |
| `docs/specs/04-workflows.md` | Modified | §8.4 states the manifest's required `reviewId`, the bare `F{n}` id, the one composition site and the two marker passes; §8.3's `findings`/`child_issues` bullets defer to it |
| `docs/specs/workflow-stages.md` | Modified | `R1`/`F4` restate that ids stay review-local and the review identity rides in the manifest's `reviewId` |
| `docs/specs/08-decisions.md` | Modified | §17 gains Z100, recording what shipped and the readings this task took (writer fail-closed, unidentifiable child refused, cells read from the child, one listing for both passes, legacy id still parsed, the pattern's two homes, the prompt's re-classification, `constants.py` untouched) |
| `docs/tasks/04 - Enhancements.md` | Modified | The X5.1 entry carried, and now carries, its settled manifest shape (Z98/Z99) and the corrected deliverable list; its checkbox is flipped by `/update-roadmap`, not by this stage |

---

## Verification Results

Every row is an observation of the current working tree of `04-X5.1`, tree id **`410e49f565af`**,
recorded through this run (`aidw gate run <key> -- <command>`) with the scope
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks`. Rows marked
*reused* are this run's own recorded observation of this same content, cited with their origin
(key, tree, stage, timestamp) rather than bought a second time; nothing here is copied from another
document or from an earlier run against different content.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages` (0.70ms) — *reused*: `gate 'sync' passed for tree 410e49f565af at 2026-12-08T22:22:54Z by stage 'update-traceability'`, re-confirmed by `aidw gate run sync` for this stage without re-running; `uv.lock` untouched |
| Lint | *(no lint command)* | ➖ not applicable — this repo configures no linter, formatter or type-checker (`AGENTS.md` "Gates — run exactly these, and only these"; `docs/specs/07-quality.md` §15: pytest is the only verification) |
| Build | `uv build --out-dir <tmp>` | ✅ Built `aidt-2.1.3.tar.gz` and `aidt-2.1.3-py3-none-any.whl`; `passed: gate 'build' passed for tree 410e49f565af at 2026-12-08T22:23:52Z by stage 'record-implementation-results'` (ran here) |
| Test | `uv run --frozen pytest` | ✅ **`3554 passed in 66.31s (0:01:06)`** — *reused*: `gate 'suite' passed for tree 410e49f565af at 2026-12-08T22:22:47Z by stage 'update-traceability'`, re-confirmed by `aidw gate run suite` for this stage without re-running |
| Doctor | `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)` — warnings only: dirty working tree, missing `.mcp.json`; *reused*: `gate 'doctor' passed for tree 410e49f565af at 2026-12-08T22:22:53Z by stage 'update-traceability'` |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)`; *reused*: `gate 'agents' passed for tree 410e49f565af at 2026-12-08T22:22:54Z by stage 'update-traceability'` |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)`; *reused*: `gate 'prompts' passed for tree 410e49f565af at 2026-12-08T22:22:54Z by stage 'update-traceability'` |
| Whitespace | `git diff --check` | ✅ exit `0`, no output (ran here) |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3554 | ✅ Pass (`3554 passed in 66.31s (0:01:06)`) — `gate 'suite'`, tree `410e49f565af`, stage `update-traceability`, 2026-12-08T22:22:47Z, reused for this stage |

No subset row is reported here: the task prompt's test families
(`prompts/scripts/review-followup/tests/test_publish_logic.py`, `test_matching_semantics.py`,
`test_close.py`, `tests/test_findings.py`, `tests/test_github.py`, `tests/test_review_workflow.py`,
`tests/test_fix_workflow_revision_loop.py`, `tests/test_target_repo_config_doc.py`,
`tests/test_baseline_verbatim_golden.py`, `prompts/scripts/review-followup/tests/test_github_config.py`,
`tests/test_prompt_classification.py`) all ran inside that single full-suite invocation, and no
subset was re-run to manufacture a count for its own row.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| Scoped-id publish semantics — `prompts/scripts/review-followup/tests/test_publish_logic.py` (+ the unmodified `test_matching_semantics.py`, `test_close.py`) | ✅ covered by the full suite above (`3554 passed`, tree `410e49f565af`, 2026-12-08T22:22:47Z); no separate invocation run |
| The two identity write sites — `tests/test_findings.py`, `tests/test_github.py`, `tests/test_review_workflow.py`, `tests/test_fix_workflow_revision_loop.py` | ✅ covered by the full suite above; no separate invocation run |
| Frozen contracts stay green with no edit — `tests/test_target_repo_config_doc.py`, `tests/test_baseline_verbatim_golden.py`, `prompts/scripts/review-followup/tests/test_github_config.py` | ✅ covered by the full suite above; those three files are unmodified in `git status`, so the marker templates, labels and the `AIDW_REVIEW_FOLLOWUP_CONFIG` handoff are byte-identical |
| `uv run aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)` (gate `agents`, tree `410e49f565af`, 2026-12-08T22:22:54Z) |
| `uv run aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)` (gate `prompts`, tree `410e49f565af`, 2026-12-08T22:22:54Z) |

---

## Deviations observed during recording

- **The task-specific subsets were not re-run for this tree** — the `/test` stage recorded
  `gate 'smoke'` (`234 passed`) and `gate 'purity'` (`107 passed`) against tree `b36ca30705fb`,
  which the `/update-traceability` stage then changed (the §17 Z100 row, `docs/migration` and the
  spec text) outside this gate's `--ignore` scope. Those two numbers are therefore *not* cited as
  outcomes of tree `410e49f565af`; every one of those tests ran inside this tree's full suite
  (`3554 passed`) instead, and no subset was bought a second time.
- **`prompts/scripts/review-followup/constants.py` is in the task prompt's deliverable list but
  untouched** — the only candidate content was the identity/legacy *rules*, which belong in
  `logic.py`, and the frozen D5 home must not gain unrelated literals (recorded as Z100(h)).
- **The X5.1 roadmap checkbox is still `- [ ]`** — flipping it is `/update-roadmap`'s byte-exclusive
  edit and is deliberately not done by this stage.
- **No pull request exists yet** — resolved read-only with `gh pr view 04-X5.1`, which answered
  nothing; `/pr` opens it after this document and replaces the note above.

---

## Non-Goals (NOT implemented)

- ❌ X5.2's `unstart`/`reopen` behaviour, availability-rule changes and run-scoped marker identity — a
  rejected fix iteration stranding its child `Status: in progress` is the next task
  (`docs/tasks/04 - Enhancements.md` X5.2)
- ❌ Any marker-grammar change: no `reviewId` placeholder in the D5 templates and no live-issue
  marker migration (`docs/specs/03-gates-and-prompts.md` §7.2, `docs/migration/EXTRACTION.md` §9 are
  out of scope)
- ❌ Any `docs/specs/target-repo-config.md` `github:` edit — the marker/label inventory is unchanged
- ❌ Reopening or rewriting decided children (Z98's rejected option (c))
- ❌ Any inventory or gate change: `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS`, the machine-readable
  schema, stage ids and exit codes are untouched (Z98 gate impact: none)
- ❌ No PR opened, no commit, no push by this stage — `/pr` owns delivery
