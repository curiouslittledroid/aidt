# Integration Test Results — 04-X5.1

**Guide run:** `docs/implementation-results/04-X5.1/integration-test-guide.md`
**Branch:** `04-X5.1` (tree as checked out, clean working tree)
**Environment:** macOS, `gh` 2.105.0 authenticated as `curiouslittledroid` (scopes `gist`,
`read:org`, `repo`), Pi 1.5.2, Python 3.15.2, toolkit `2.1.3`.
**Target repositories:** aidt PR #282 (read-only scenarios) and a disposable scratch repository
`curiouslittledroid/aidt-itest-04-x51` (all write/model scenarios). The scratch repo was archived
at teardown; deleting it needs the `delete_repo` scope, which this token does not have.

| Scenario | Result | Notes |
|---|---|---|
| A1 `aidw review --dry-run` | **pass** | planned R2 suffixed "(runs only when R1 reports findings)"; `publisher argv:` ends `--input <run dir>/artifacts/review-manifest.json --dry-run`; exit 0. |
| A2 `aidw review` (real) | **partial — see defect 1** | manifest `reviewId` = run id, bare `F1..F4`; publisher printed scoped `<reviewId>:F{n}: created #N`; but `state.pr.child_issues` / `artifacts/review.json` came out empty. |
| A3 `aidw fix --max-iterations 1` (real) | **pass** | `iter1-review-manifest.json` `reviewId` = `20261208T225832Z-pr-17-fix:iter1`, ids `F1..F3`; publisher lines `<run id>:iter1:F{n}: created #N`. |
| B1 CLI help | **pass** | publisher usage shows exactly `--pr --input --repo --dry-run`; `review_followup.py --help` lists the six commands; both exit 0. |
| B2 invalid `reviewId` / fused id | **pass** | three cases exit 2 with an `error:` on stderr, no banner lines, issue count 81 before and after. |
| B3 `--dry-run` | **pass** (after fixing the guide's fixture) | printed `[dry-run] 20260101T000000Z-pr-282-itest:iter2:F1: create child …`, exit 0, issue count unchanged. The guide's own example (a lone `"id": "F3"`) is rejected: ids must be sequential from `F1`. |
| B4 re-review not absorbed by a closed legacy child | **pass** | `20260101T120000Z-pr-1:F1: created #4`; the closed bare-`F1` child #3 kept its state, title and labels byte-for-byte; `review_followup.py select` returned #4 and skipped #3 as `CLOSED`. |
| B5 repeat publish | **pass** | `updated #4` (open + `decision-pending`), `preserved-open #4` (open with a decision), `preserved-closed #4` (closed); zero new issues, same summary-comment URL each time. |
| B6 legacy reconciliation | **pass** | open bare-`F1` child #8 reconciled (`updated #8`, no new issue); closed bare-`F1` child #10 untouched while `20260101T140000Z-pr-6:F1: created #11`. |
| B7 duplicate markers | **pass** | duplicate child markers → `error: Found multiple child issues for …: 15, 14`, exit 2; duplicate parent markers → `error: Found multiple parent issues for …`, exit 2; no writes. |
| C1 parent table vs native children | **pass** (via GitHub API reads; no browser available) | parent #18: 7 table rows, 7 native children, ids `…-review:F1..F4` + `…-fix:iter1:F1..F3`, plus a bare `F1` row for a reconciled legacy child on the other PR. |
| C2 one summary comment | **pass** (API reads) | exactly one summary comment on each of PR #1/#5/#6/#17, rows = union of both reviews' findings after a second publish. |
| C3 child labels | **pass** | `review-follow-up` + `decision-pending` + exactly one priority label on every publisher-created child; no new label names in the repository. |
| D1 writes through `gh` | **pass** | `gh auth status` 0; children are native `subIssues` of the parent; label inventory unchanged after publish (the publisher re-created a deliberately deleted `could-fix` with its own definition). |

Model spend for the real runs: ≈ `$0.16` total (`review` ≈ `$0.009` plus `$0.006` for the
verifying re-run, `approve-followups` ≈ `$0.006` including one failed invocation, `fix` ≈
`$0.14`).

## Defect 1 — `parse_publish_output` misses the publisher's lines when R2 reports them in Markdown

**Status: fixed on this branch, recorded as decision `Z101`.** The *Fix* and *Verification of the
fix* sub-headings at the end of this section are the outcome; the text between is the defect as
observed.

`aidw/workflows/review.py:780` parses **the R2 agent's final message** (`_read_out`), not the raw
script stdout. In this run the agent reported the publisher's lines inside a Markdown table and
prefixed the parent line with bold:

```text
**Parent issue:** #18 — https://github.com/curiouslittledroid/aidt-itest-04-x51/issues/18
| `20261208T225434Z-pr-17-review:F1` | `20261208T225434Z-pr-17-review:F1: created #19 https://…/issues/19` | …
```

Both `_PARENT_LINE` and `_CHILD_LINE` (`aidw/github.py:64,70`) are anchored at `^`, so neither
matches. Result for run `20261208T225434Z-pr-17-review`:

```json
// state.json -> pr
"parent_issue": null, "child_issues": {}, "summary_comment": null
```

while GitHub showed a parent (#18), four native children (#19–#22) and one summary comment. The
same text parsed from plain lines returns the correct scoped map, so the **scoping** regex is
right; the failure is format sensitivity. `tests/test_github.py:51,68` only pin plain-line
fixtures, so nothing caught it. The raw stdout with line-start lines is present in
`stages/review-findings-to-github.jsonl`.

Severity: the run is recorded `succeeded` and `followups_published: true` (the R2 postcondition
re-runs the publisher with `--dry-run` and only needs the parent to exist), so the wrong
`child_issues` is silent. Any consumer of `state.pr.child_issues` / `artifacts/review.json` sees
"no children" for a successful publish.

### Fix

B (the primary source): the publisher records its own result, so `aidw` stops scraping prose.
`aidw/runner.py` sets `AIDW_PUBLISH_REPORT` to the run directory's `artifacts/` on every stage
(the same seam that carries `AIDW_SCRIPTS_DIR` and `AIDW_REVIEW_FOLLOWUP_CONFIG`), and
`publish_review_followups.py` writes `<manifest stem>.report.json` there after a successful real
publish — `parent_issue`, `child_issues` keyed by the scoped id, `summary_comment`, in exactly the
shape `parse_publish_output` returns. `aidw/github.py:published_issues` prefers that file and
falls back to the transcript only when it is absent (an older checkout's publisher) or unusable;
`aidw/workflows/review.py` removes any earlier attempt's report before `R2` runs, so a resume
cannot inherit it. Unset means no report, and a `--dry-run` writes none.

A (the fallback): `_PARENT_LINE` / `_SUMMARY_LINE` / `_CHILD_LINE` lost their `^` anchor, tolerate
the emphasis a model puts around a label, and capture a schemed URL that stops at a table pipe or
a backtick. `prompts/review-findings-to-github.md` now asks for the publisher's lines one per
line in a plain fenced block and states that they are the fallback.

### Verification of the fix

| Check | Result |
|---|---|
| `uv run --frozen pytest` | `3566 passed` (+12: 6 in `tests/test_github.py`, 4 in `prompts/scripts/review-followup/tests/test_publish_logic.py`, 2 in `tests/test_review_workflow.py`) |
| `uv run aidw doctor` | `26 checks: 0 failed, 2 warning(s)` (the pre-existing dirty tree and missing `.mcp.json`) |
| `aidw agents validate --strict`, `aidw prompts check` | `0 error(s), 0 warning(s)` each |
| `git diff --check` | clean |
| Real `aidw review` re-run (scratch PR #26, run `20261209T004921Z-pr-26-review`) | parent #27 **and** children #28–#31 recorded in `state.json` and `artifacts/review.json`; `artifacts/review-manifest.report.json` written; the workflow's `parent: <url>` line printed for the first time |
| The report really is the source | replaying that run's artifacts with a transcript claiming `#900` returned the report's `#27` and `#28–#31`, and ignored the transcript |

The reproduction of the original defect is pinned by
`tests/test_github.py::test_parse_publish_output_reads_a_markdown_report`, which replays the
observed agent report verbatim.

## Guide corrections found while running

1. §2.2 B3's fixture (`"findings": [{"id": "F3", …}]` alone) cannot pass: ids must be sequential
   from `F1` ("error: Finding IDs must be sequential in review order: expected F1, got F3"). Use
   `F1`.
2. §2.2 B5 says "the same manifest used in B4" but expects `…:F2: updated`; a single-finding
   manifest exercises only the F1 branches. Both `updated` and `preserved-open` were exercised by
   re-labelling the same child.
3. The publisher resolves the PR with `gh pr view <ref>` **without** forwarding `--repo`
   (`aidw/…`-adjacent `prompts/scripts/review-followup/gh.py:resolve_pr`), so `--repo <other>`
   from an unrelated checkout silently resolves *that* checkout's PR (observed: "PR #1 is
   CLOSED" for an open PR in the named repo). Run it from the target checkout, or let the PR
   number exist in the cwd repo.
4. `aidw review`/`fix` require the bare + sibling-worktree layout (`docs/migration/EXTRACTION.md`
   §3.2): a single checkout refuses with "branch-setup refused: no worktree for `<branch>`". The
   worktree also has to exist before `review` runs; `approve-followups`/`fix` must be pointed at
   the PR-head worktree, not `main`.

## Not run

- **C1–C3 in a browser.** No browser session is available here; the same assertions were made with
  read-only `gh issue view --json subIssues,body,labels` and `gh pr view --json comments`.
- **A second `aidw fix` iteration** (which would prove `<run id>:iter2`). `--max-iterations 1` as
  the guide specifies stops after iteration 1; the distinct identity for iteration 2 follows from
  the same code path but was not observed.
- **`gh api -X DELETE` teardown.** Unconfirmed by the tree (scoped to X5.2), so not run.

## Teardown performed

- Scratch repository archived, every issue and PR closed with a note, branches deleted; `/tmp`
  worktrees and manifest fixtures removed.
- `git status` in this checkout is clean; no `runs/` entries were created in the toolkit (run state
  lives under the target repo's `.aidw/state/`, which was deleted with the scratch tree).
