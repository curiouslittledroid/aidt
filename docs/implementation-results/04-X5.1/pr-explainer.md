# PR Explainer — 04-X5.1

**Branch:** `04-X5.1` · **PR:** [#282](https://github.com/curiouslittledroid/aidt/pull/282)
**Task:** X5.1 — a re-review's finding must become its own child issue, never be absorbed by a
closed one.
**Companion documents:** `preflight-report.md` (the decisions this PR was authorised by),
`build-results.md` (the implementation and its gates), `integration-test-guide.md` /
`integration-test-results.md` (the hand-run verification), `summary.md` (the implementation story).

This document is for the reviewer: what was broken, why the obvious fixes were refused, what the
PR does instead, and how each claim is checked. It covers **two** problems, because the second was
found by the first one's own acceptance test and is fixed here rather than left red.

---

## 1. The setup

A review publishes each finding as its own GitHub child issue, marked with a comment
`<!-- mythical-forge-review-follow-up: pr=<PR URL> finding=<id> -->`. A human approves children on
GitHub, and `aidw fix` selects the first *open, approved* child and works through it. A fix's
re-review (`F4`) publishes its own findings the same way — into **the same parent issue**, on **the
same PR**.

So a mature PR accumulates children from several reviews, and something has to keep them apart.

## 2. The problem: two reviews of one PR collided on child identity

Three mechanisms each looked reasonable, and together they deleted findings:

1. **The child marker was keyed on `(pr URL, finding id)` only** — `gh.child_marker(pr_url,
   finding.id)` rendered `finding=F1`.
2. **Every review restarts its ids at `F1`** — `aidw/findings.py:to_manifest_entry` numbers findings
   `F1..Fn` in review order, which §8.4 keeps on purpose ("assign stable IDs in review order").
3. **A match on a `CLOSED` child wrote nothing** — `reconcile_child` answered `preserved-closed` and
   returned the issue untouched.

Consequently a re-review's `F1` was indistinguishable from an earlier review's `F1`, and it matched
onto it. Because that child was already closed, the publisher reported `preserved closed`, left it
alone and created nothing.

### What that looked like in the field

On **PR #276** the re-review matched both new findings onto the *previous* review's children
**#278/#279**, reported `preserved closed`, left their old titles and priorities in place, and
created no issue at all. Two `Must fix` findings then existed only as prose — in the parent's table
and in the PR summary comment — while `aidw fix` again reported "no available follow-up". The run was
green throughout: examining every exit code, every stage, every gate showed success.

### The human-facing surface had the mirror-image bug

`update_parent_table` keyed its rows on the bare id (`| F1 |`) and rendered them from **this run's
records**, so the table could not represent two reviews' `F1` — and in practice the next publish
*dropped the previous review's rows entirely*. Both the pipeline and the board a human reads lost the
finding, in different ways.

### Why that is a correctness problem, not cosmetics

The child issue **is** the unit of work: it carries the decision gate (`decision-pending`), the
approval label, the fix workflow's selection and the closing record. A finding with no child cannot
be approved, cannot be selected, cannot be fixed, and cannot be closed. Its only trace is a table
row that the next publish will overwrite.

## 3. Why the obvious fixes were refused

| Candidate | Why it was rejected |
|---|---|
| Put a review id in the **marker template** | That grammar is frozen by D5 (`docs/specs/03-gates-and-prompts.md` §7.2), pinned by a golden test against the `baseline-verbatim` tag, and already written into live issues on #263/#252/#254. Changing it orphans every existing child and owes a one-time live-issue migration. |
| **Reopen** the closed child instead | Reverses `prompts/review-findings-to-github.md`'s "preserve human decisions" rule and `logic.py:close_plan`'s refuse-to-reopen; keeps one child per finding, so a stale child still absorbs a finding whose code changed; and adds a `reopened` action the run state does not know. |
| Leave earlier reviews alone | Every still-open finding on the PRs the task names would then get a duplicate child on each later review. |

The constraint that shaped everything: **the marker grammar, the `AIDW_REVIEW_FOLLOWUP_CONFIG`
handoff and the `github.markers` inventory had to stay byte-identical.**

## 4. What the PR does instead — scope the identity, not the grammar

Decisions `Z98` (mechanism), `Z99` (manifest shape), `Z100` (the readings the code took), all in
`docs/specs/08-decisions.md` §17.

- The **manifest** gains one required top-level `reviewId`; each finding's `id` stays the bare
  `F{n}`. `aidw/findings.py:to_manifest` refuses an identity the publisher would refuse, so an
  unpublishable artifact is never handed to a paid stage.
- The **publisher** — and only the publisher — composes `<reviewId>:<id>` once
  (`logic.scoped_finding_id`). That single value feeds the marker's `finding=`, the printed
  `<scoped id>: <action> #N <url>` line, and the run state's `child_issues` key.
- The identity is the `review` run id, and `<run id>:iter<N>` for a fix re-review — the run id alone
  collides across iterations of one fix run; `iter{N}` alone collides across runs.
- **Matching is two passes**: exact on the scoped id, then, on a miss, one **legacy** pass for the
  bare `F{n}` marker that reconciles an **open** child only (so still-open findings on
  #263/#252/#254 are not duplicated). A **closed** bare-`F{n}` child never matches — that absorption
  is precisely what is forbidden — so `preserved-closed` now survives only for re-publishing the
  *same* scoped identity.
- The **parent table and PR summary are rebuilt from the parent's native children**, each child's own
  marker supplying its id. They are the union of every published child, one row per finding per
  review, a legacy child keeping its bare `F{n}` row. A native child the publisher cannot identify is
  **refused, never dropped** (`Z100(b)`).

### Before / after on PR #276's exact shape

| | before | after |
|---|---|---|
| Earlier review's `F1` child #278, closed | stays closed and **absorbs** the new `F1` | stays closed, untouched, still owned by its own review |
| Re-review's `F1` | nothing is created | `…-fix:iter1:F1: created #new` |
| Parent table | one `F1` row; earlier rows dropped by the next publish | one row per finding per review; bare `F1` only for a legacy child |
| `aidw fix` | "no available follow-up" while a `Must fix` finding existed | selects the new child |

Verified end to end in `integration-test-results.md`: one parent, **7 children, 7 table rows**, ids
`…-review:F1..F4` and `…-fix:iter1:F1..F3` — two distinct `F1`s coexisting under one parent and both
selectable.

## 5. The second problem this PR also fixes (`Z101`)

The task's own acceptance criterion (guide scenario A2) exposed an unrelated defect, which is fixed
here rather than shipped as a known-red check.

`review` recorded what a publish did by regex-scraping the **publisher agent's final message**. A
real run published parent **#18** and children **#19–#22**, printed every line correctly, and
recorded `parent_issue: null, child_issues: {}, summary_comment: null` in both `state.json` and
`artifacts/review.json` — because the agent reported the publisher's lines inside a Markdown table
and the patterns were `^`-anchored. The stage still recorded `followups_published: true` (R2's
postcondition only re-runs `publish --dry-run` and needs the parent to exist), and nothing read
`child_issues`, so it failed silently.

It matters here in particular: with scoping, `child_issues` keyed by the scoped id is the **only**
place two reviews' children are addressable in the run record.

The fix:

- **Primary** — the write path records the result. `run_stage` sets `AIDW_PUBLISH_REPORT` to the run
  directory's `artifacts/` (the seam that already carries `AIDW_SCRIPTS_DIR` and
  `AIDW_REVIEW_FOLLOWUP_CONFIG`), the publisher writes `<manifest stem>.report.json` after a real
  publish, and `aidw/github.py:published_issues` prefers that file. The file is named for the
  manifest so a fix run's iterations cannot collide; an unset variable or a `--dry-run` writes
  nothing; an earlier attempt's report is removed before R2 runs; a missing or corrupt report
  degrades to the text fallback instead of failing a publish that already happened.
- **Fallback** — the three patterns lose their `^` anchor, tolerate emphasis around a label, and
  stop a URL at a table pipe or backtick. It exists for a publisher run out of an older checkout,
  which writes no report (`Z100(e)`), and the prompt now asks for the lines one per line in a plain
  fenced block.

## 6. What the change deliberately does *not* do

- No marker migration, and no change to the marker templates, label definitions or exact comment
  bodies — `tests/test_baseline_verbatim_golden.py`, `tests/test_target_repo_config_doc.py` and the
  `AIDW_REVIEW_FOLLOWUP_CONFIG` handoff are unedited and green.
- No new stage, `when=` token, prompt file, agent id, config key, JSON-schema node, gate outcome or
  exit code. `docs/specs/workflow-stages.md` needs no edit.
- No manifest ever stores a scoped value, so `logic.py`'s `^F\d+$` pattern, the sequential check,
  `to_manifest_entry`'s shape and the `findings.json` evidence artifact are untouched.
- `preserved-closed` is not removed: it still answers for the *same* scoped id, which is what a
  repeat publish of one review means.
- One duplication is accepted on purpose: `REVIEW_ID_RE` lives in both `aidw/findings.py` and
  `prompts/scripts/review-followup/logic.py`, because the copy-portable scripts cannot import `aidw`
  and the wheel cannot import `prompts/`. A test pins the two equal.

## 7. How each claim is checked

| Claim | Evidence |
|---|---|
| A closed child of an earlier review never absorbs a new finding | `prompts/scripts/review-followup/tests/test_publish_logic.py::test_a_closed_child_of_an_earlier_review_never_absorbs_a_new_finding`; live: `integration-test-results.md` B4 |
| An open legacy child is reconciled, a closed one is not | `…::test_a_scoped_miss_reconciles_an_open_legacy_child_instead_of_duplicating_it`, `…::test_a_scoped_miss_with_only_a_closed_legacy_child_creates_a_new_child`; live: B6 |
| The scope is composed exactly once | `…::test_a_publish_composes_the_identity_once_and_prints_it`, `…::test_the_scoped_id_is_the_identity_then_the_bare_id` |
| Two reviews' children are distinct in the run state | `tests/test_github.py::test_parse_publish_output_keys_children_by_the_scoped_id`; live: parent #18 with 7 children |
| The manifest carries the run id / `<run id>:iter<N>` | `tests/test_findings.py`, `tests/test_review_workflow.py::test_request_changes_publishes_and_records`, `tests/test_fix_workflow_revision_loop.py::test_the_re_review_manifest_carries_run_id_and_iteration` |
| The table and summary carry every review's rows | `…::test_the_parent_table_and_summary_carry_one_row_per_finding_per_review`; live: 7 rows / 7 native children |
| `Z101`: the run state comes from the publisher's report | `tests/test_github.py::test_published_issues_prefers_the_publisher_report`, `tests/test_review_workflow.py::test_the_publish_record_comes_from_the_publishers_report`; live re-run recording parent #27 and children #28–#31 |

**Recorded gates on the pushed tree:** `uv run --frozen pytest` `3566 passed`, `aidw doctor`
`26 checks: 0 failed, 2 warning(s)` (dirty tree, missing `.mcp.json`), `aidw agents validate
--strict` and `aidw prompts check` `0 error(s), 0 warning(s)`, `git diff --check` clean, CI green on
the pushed commit.

## 8. Reviewing this PR — where to look first

1. `prompts/scripts/review-followup/publish_review_followups.py` — `publish_targets` (the one
   composition), `find_published_child` (the two passes), `published_rows` (the child-derived table)
   and `reconcile_child` (`preserved-closed` only reachable from the exact pass).
2. `aidw/findings.py:to_manifest` + its two callers — the identity is written once, and the manifest
   is the only place it is written.
3. `aidw/github.py:published_issues` + `aidw/workflows/review.py:_phase_publish` — the `Z101` fix,
   where the record now comes from the publisher rather than from prose.
4. `docs/specs/08-decisions.md` §17 `Z98`/`Z99`/`Z100`/`Z101` — every reading this PR took, with the
   alternatives it rejected, recorded before or with the code rather than after it.
