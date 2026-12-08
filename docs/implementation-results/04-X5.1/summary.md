# Implementation Summary — 04-X5.1: A re-review's finding becomes its own child issue

## The problem it was solving

The review-follow-up publisher identified a child issue only by the bare, review-local finding id
`F{n}`. When a second review of the same pull request re-reported a finding that already had a
child, the publisher matched that child by its marker alone, so the earlier review's child absorbed
the new finding. If that child had already been closed — because a human decided it, or because an
earlier fix iteration finished it — the new finding was reported as `preserved closed` and nothing
was published at all. That is exactly what happened on PR #276: two `Must fix` findings from a
re-review were swallowed by closed children and no issue was created for either. The consequence is
not cosmetic: a finding a reviewer still considers live silently disappears from the follow-up
pipeline, and the run state that tracks published children cannot distinguish one review's `F1` from
another's. The task existed to make a published finding's identity include the review that produced
it, so a re-review's finding always becomes its own child.

## The core idea

The central decision is that identity is *scoped*, not fused. The manifest gains one required
top-level `reviewId` beside `findings`, while each finding's `id` stays the bare, review-local
`F{n}`. The publisher — and only the publisher — composes the two into `<reviewId>:<id>` in a single
place, and that one composition site then feeds the child's marker value, the printed child line and
the parent-table row. The identity itself is the `review` run id, and for a `fix` re-review the run
id plus the batch prefix, `<run id>:iter{N}`: the run id alone collides across the iterations of one
`fix` run, and `iter{N}` alone collides across runs.

Keeping the scope out of `id` is what made the rest follow. `logic.py`'s id pattern and sequential
check, `to_manifest_entry` and the `findings.json` evidence artifact all stay untouched, and a
double-scoped value like `<identity>:<identity>:F1` becomes unreachable rather than something to
guard against. The recorded build results state the alternative that was rejected — fusing the scope
into `id` — because it would have broken the id pattern and the sequential check. Two supporting
choices follow the same "one place, no drift" shape: matching is two marker passes (an exact scoped
pass first, then a single open-only legacy pass for a bare `F{n}` marker), and the parent table and
PR summary are rebuilt from the parent's native children, each child's own marker supplying its
scoped id.

## What was built, piece by piece

The identity has to be written before it can be matched, so the work starts at the two write sites.
`aidw/findings.py:to_manifest` now takes the identity and refuses to write a value the publisher
would reject — the writer fails closed at the shape's own boundary rather than emitting a manifest
that fails later. Its two callers supply different identities for good reason:
`aidw/workflows/review.py` writes `planned.state.run_id` for the R2 manifest, which covers a whole
`review` run, while `aidw/workflows/fix.py`'s `F4` publish writes
`f"{opened.state.run_id}:{batch.prefix}"`, so each loop iteration of one `fix` run gets its own
identity. Because the identity is a manifest-level sibling rather than part of the finding, the
`findings.json` evidence artifact is unchanged.

Validation lives with the rest of the manifest contract in `logic.py`: a required, validated
`reviewId`, a `Manifest.review_id`, the single composition function `scoped_finding_id`, and a
classifier `is_legacy_finding_id` that treats a bare `F{n}` as legacy and anything containing a
colon as scoped. `_ID_RE` and the sequential check still refuse a fused id, which keeps the "ids are
review-local" rule enforced rather than merely documented.

The publisher script is where the behaviour actually changes.
`prompts/scripts/review-followup/publish_review_followups.py` composes the scope once through
`PublishTarget`/`publish_targets`, then renders that value into `finding={finding_id}`, the printed
`<scoped id>: <action> #N <url>` line, and the parent-table row. Matching in
`find_published_child` became the two passes described above, with a duplicate match still raising
`UsageError`. The ordering of the passes is what fixes the PR #276 defect: a scoped miss that finds an
*open* bare-`F{n}` child reconciles that child instead of creating a duplicate, while a *closed*
bare-`F{n}` child never matches, so a decided child is never re-absorbed or rewritten.
`preserved-closed` is answered only by the exact scoped pass, which means re-publishing the same
identity still preserves a decided child while a new review never does. `published_rows` and the
parent table/summary rebuild derive their rows from the parent's native children keyed on the scoped
id — never the bare `finding.id` — so the table is the union of every published child, one row per
finding per review, with a legacy child keeping its bare `F{n}` row and no row drifting from GitHub.
A native child whose marker is missing or unclassifiable is refused rather than dropped. `dry_run`
mirrors both passes so the R2 read-only postcondition plans the same way `publish` executes, and the
title-matching recovery helper `legacy_child_number` was deleted: it matched on `finding.title` and
parsed the parent table back as a source of truth, both of which the spec forbids.

Reading identity back out of GitHub needed two modest additions. `gh.py:child_marker_value` extracts a
child's marker value from the *effective* template by splitting on `{finding_id}`, which is what lets
the table be child-derived without touching the template itself. `aidw/github.py:_CHILD_LINE` now
matches the colon-bearing scoped id while still accepting a bare legacy id, so `parse_publish_output`
keys run-state `child_issues` by the scoped id and output from an older publisher checkout still
parses.

The documented contract follows the code rather than leading it. The publisher prompt
`prompts/review-findings-to-github.md` documents the required `reviewId`, the bare per-finding `id`,
the scoped marker value and the matching and child-derived table rules; the script README states the
same. The prompt's classification was revisited too: `tests/test_prompt_classification.py` moves it
into `RECLASSIFIED_AFTER_CUTOVER` / class `(v)` and out of `BYTE_FROZEN`, with
`docs/migration/prompt-classification.md` recording the move, because a prompt that now documents new
manifest keys can no longer be byte-frozen. On the design side, `docs/specs/04-workflows.md` §8.4
states the rule and §8.3's `findings`/`child_issues` bullets defer to it,
`docs/specs/workflow-stages.md` restates it at `R1`/`F4` without adding a stage, and §17 of
`docs/specs/08-decisions.md` gains Z100, which records the readings this task took. The frozen D5
marker templates, the labels and the `AIDW_REVIEW_FOLLOWUP_CONFIG` handoff stay byte-identical, so the
change is visible in the specs but invisible to anyone who only implements the marker contract.

## What it deliberately did not do

The next roadmap entry, X5.2 — a rejected fix iteration stranding its child `Status: in progress` —
was left alone on purpose: `unstart`/`reopen`, availability-rule changes and run-scoped marker
identity belong there, and this task only had to make the identity distinct and selectable.

The marker grammar itself was not touched. No `reviewId` placeholder was added to the D5 templates and
no live-issue marker migration was performed, because §7.2 and `docs/migration/EXTRACTION.md` §9 own
that contract; only the substituted value changed. For the same reason
`docs/specs/target-repo-config.md`'s `github:` section — the marker and label inventory — has no edit.

Reopening or rewriting decided children was rejected outright; preserving a human decision is the
existing rule, and `preserved-closed` surviving only for the same scoped identity is how this change
honours it instead of overriding it.

No inventory or gate change was made: `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS`, the machine-readable
schema, stage ids and exit codes are untouched, since Z98 recorded the gate impact as none.

One deliverable in the task prompt's list, `prompts/scripts/review-followup/constants.py`, remains
untouched, and the build results record it as a deviation rather than an omission: the only candidate
content was the identity/legacy rules, which belong in `logic.py`, and the frozen D5 home must not
gain unrelated literals.

Delivery is not part of this stage either: no commit, push or pull request was made, and the
build-results note that "no pull request exists yet" still stands for `/pr` to replace.

## Verification

All verification was recorded against one tree, id `410e49f565af`, through the configured gate
runner, with scope ignoring the documentation trees that later stages write
(`docs/implementation-results`, `docs/architecture`, `docs/tasks`).

The full frozen suite passed: `uv run --frozen pytest` recorded `3554 passed in 66.31s (0:01:06)`,
reused from gate `suite` for that same tree at stage `update-traceability` and re-confirmed for this
stage without re-running it. That single invocation is also the evidence for the task-specific
families — the publisher's scoped/legacy/child-derived-table cases, the two identity write sites, and
the end-to-end `F3→F4` re-review case — and no subset was re-run to manufacture a separate count for
its own row.

The other gates passed as well: `uv sync --frozen` reported `Checked 19 packages` with `uv.lock`
untouched; `uv build` produced `aidt-2.1.3.tar.gz` and `aidt-2.1.3-py3-none-any.whl`;
`uv run --frozen aidw doctor` reported `26 checks: 0 failed, 2 warning(s)`, the warnings being a dirty
working tree and a missing `.mcp.json`; `uv run --frozen aidw agents validate --strict` reported
`12 agent config(s): 0 error(s), 0 warning(s)`; `uv run --frozen aidw prompts check` reported
`resolved repo prompts: 0 error(s), 0 warning(s)`; and `git diff --check` exited `0` with no output.
No lint row was recorded as a pass because this repository configures no linter, formatter or
type-checker — the build results mark that row not applicable, citing `docs/specs/07-quality.md` §15.

Two honest qualifications belong here. The `/test` stage had recorded gate `smoke` (`234 passed`) and
gate `purity` (`107 passed`) against an earlier tree, `b36ca30705fb`, which the traceability stage
then changed outside this gate's ignore scope; those numbers are therefore *not* cited as outcomes for
`410e49f565af`, and the equivalent tests are covered by that tree's full suite instead. And the frozen
contracts — the marker templates, labels and handoff — stayed green with no edit to
`tests/test_target_repo_config_doc.py`, `tests/test_baseline_verbatim_golden.py` or the script's
`test_github_config.py`, all three unmodified in `git status`. The build results record no failing
row and no `unverified` row for this tree.
