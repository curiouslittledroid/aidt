---
description: Turn completed review findings into an idempotent GitHub follow-up hierarchy
argument-hint: "[PR number or URL]"
---

# Publish review findings as GitHub tasks

Use this prompt after a code review is complete. Publish one parent GitHub issue, one native sub-issue per actionable review finding, and one linked summary comment on the originating pull request.

## Source of truth

Use only the findings from the immediately preceding review in this pi session.

- Include only findings with priority `Must fix`, `Should fix`, or `Could fix`.
- Preserve each finding's priority, confidence, technical evidence, impact, trigger/effect, location, and suggested fix.
- Do not invent findings from a fresh review.
- Do not create tasks for test-environment failures, unverified risks, personal preferences, or review commentary unless they were explicitly reported as findings.
- If the preceding review findings are unavailable or their priorities are ambiguous, stop and ask the user.
- If the review reported no findings, report that no issues will be created and stop.
- Assign stable IDs in review order: `F1`, `F2`, `F3`, and so on.

The optional argument is `$1`. If supplied, pass it as the PR number or URL. Otherwise resolve the PR from the current branch through the publisher.

## Use the publisher script

Do not perform GitHub issue or PR writes directly. Use the script that ships beside this prompt:

```bash
# AIDW exports AIDW_SCRIPTS_DIR = the toolkit's absolute prompts/scripts directory, for
# every stage. It is inherited by each `bash` call, so the bundled script resolves no
# matter which repository is the working directory; fail fast if it is unset rather than
# guessing a path relative to the current directory.
: "${AIDW_SCRIPTS_DIR:?AIDW_SCRIPTS_DIR is not set; run this prompt via aidw (aidw review or aidw fix)}"

python3 "$AIDW_SCRIPTS_DIR/review-followup/publish_review_followups.py" [--pr <PR number or URL>] --input <manifest path> --dry-run
python3 "$AIDW_SCRIPTS_DIR/review-followup/publish_review_followups.py" [--pr <PR number or URL>] --input <manifest path>
```

If the prompt argument contains a PR number or URL, pass it with `--pr`. If no argument was supplied, omit `--pr`; the script will resolve the PR for the current branch with `gh pr view`.

The script is `publish_review_followups.py` in the toolkit's `prompts/scripts/review-followup/` directory (`$AIDW_SCRIPTS_DIR/review-followup/`). It invokes the GitHub CLI, validates the PR and manifest, creates missing labels, reconciles existing parent/child issues using stable markers, verifies native sub-issue relationships, and creates or updates the PR summary comment. It is intentionally idempotent and stops on ambiguous matches.

It has no install step and no third-party dependencies: run it with any Python 3.9+ (`python3`). If `AIDW_SCRIPTS_DIR` is unset or the script is missing, stop and report that the publisher is unavailable; do not hand-write the issue, label, sub-issue, and comment writes this prompt depends on.

The script requires:

- an authenticated GitHub CLI;
- an open PR targeting `main`;
- a JSON manifest containing the findings;
- `gh` as the only GitHub integration.

Exit codes are `0` success, `2` usage/validation/GitHub error. A non-zero exit means stop and report the exact error and the issues it says were already created or updated.

Run the dry run first. If it reports an ambiguity or validation failure, stop and report it. If the dry run succeeds, run the real command without `--dry-run`.

## Manifest format

Create a temporary JSON manifest from the preceding review. Use a quoted heredoc so Markdown content and backticks are not interpreted by the shell:

```bash
manifest_file="$(mktemp)"
trap 'rm -f "$manifest_file"' EXIT
cat > "$manifest_file" <<'EOF'
{
  "reviewId": "20261208T105852Z-pr-276-fix:iter2",
  "findings": [
    {
      "id": "F1",
      "priority": "must-fix",
      "confidence": 5,
      "title": "Short imperative task title",
      "whatFound": "The exact technical defect.",
      "whyItMatters": "The customer, caller, service, security, data, or operations impact.",
      "triggerAndEffect": "The exact condition and observable effect.",
      "where": "path/to/file.ts:10-20",
      "suggestedFix": "A practical direction for correcting it."
    }
  ]
}
EOF
```

The manifest must contain exactly these top-level fields:

- `reviewId`: the identity of the review that produced these findings — `aidw review` writes the
  run id, and a `fix` re-review writes `<run id>:iter<N>`. It must be a non-empty string
  matching `^[A-Za-z0-9][A-Za-z0-9._-]*(?::iter\d+)?$`: no whitespace, and a colon only as its
  own `:iter<N>` suffix. When `aidw` supplies the manifest, copy this value verbatim — it is what
  makes a re-review's finding its own child issue instead of a match on an earlier review's;
- `findings`: a non-empty array of finding objects; each object carries exactly the fields
  below.

Each finding object must contain exactly these fields:

- `id`: sequential `F1`, `F2`, ... in review order — the bare, review-local id. Never prefix it
  with `reviewId`: the publisher composes `<reviewId>:<id>` itself;
- `priority`: one of `must-fix`, `should-fix`, or `could-fix`;
- `confidence`: integer from 0 to 5;
- `title`, `whatFound`, `whyItMatters`, `triggerAndEffect`, `where`, and `suggestedFix`: non-empty strings.

Do not include findings with any other priority. Do not weaken technical evidence while converting the review into JSON. JSON escaping is required for embedded quotes, backslashes, or newlines.

## Reconciliation behavior

The script uses these exact browser-URL markers:

```text
<!-- mythical-forge-review-followups: pr=<canonical PR URL> -->
<!-- mythical-forge-review-follow-up: pr=<canonical PR URL> finding=<reviewId>:F1 -->
<!-- mythical-forge-review-follow-ups-summary: pr=<canonical PR URL> -->
```

The child marker's `finding=` value is the scoped id the publisher composes once from the
manifest's `reviewId` and the finding's `id` (for example
`20261208T105852Z-pr-276-fix:iter2:F3`). A marker value matching a bare `F1`-style id is a child
published before that scoping existed; one containing a colon is scoped.

It will:

- reuse exactly one existing parent for the PR, or create one;
- stop if duplicate parents or duplicate child markers exist;
- match each finding on its scoped id first, then, on a miss, reconcile an **open** child that
  still carries a bare `finding=<F{n}>` marker — so a still-open finding is not duplicated, while
  a **closed** child of an earlier review never matches and never absorbs a new finding;
- create missing children as native GitHub sub-issues, so a re-review's finding always gets its
  own child issue;
- update open children that still have `decision-pending`;
- preserve closed children and open children with an existing decision; a closed child is only
  reported as preserved when the same scoped id is published again;
- keep the parent table and PR summary synchronized, as the union of the parent's native
  children — one row per finding per review, each child's own marker supplying its id, with a
  legacy child keeping its bare `F{n}` row;
- preserve human decisions rather than reopening or rewriting decided children;
- stop if an existing child is not a native sub-issue of the selected parent.

Do not manually retry individual issue or comment writes. If the script exits unsuccessfully, report its exact error and the issues it says were already created or updated.

## Completion report

After the real command succeeds, report:

- PR number and canonical browser URL;
- parent issue number and browser URL;
- every finding ID (the scoped `<reviewId>:<finding id>`), child issue number, browser URL,
  priority, confidence, and title — and, for each child, the publisher's own
  `<scoped id>: <action> #N <url>` line verbatim, so the caller can record which child is
  which. Print those lines **one per line, each starting its own line, with no table and no
  surrounding backticks or bold**, in a plain fenced block:

  ```text
  20261208T105852Z-pr-276-review:F1: created #278 https://github.com/o/r/issues/278
  Parent issue: https://github.com/o/r/issues/100
  Summary comment: https://github.com/o/r/pull/276#issuecomment-999
  ```

  `aidw` records the run state from the publisher's own report file, so this block is the
  fallback for a publisher that writes none — and a table hides the lines from it; do not
  reformat, abbreviate, or summarise them;`
- labels created or reused;
- confirmation that native parent/child relationships and labels were verified;
- confirmation that each body was re-read and validated;
- confirmation that the PR summary comment exists exactly once;
- the scoped id (`<reviewId>:<finding id>`) of every child, so a re-review's children are
  distinguishable from an earlier review's;
- any preserved closed or previously decided children;
- the required human action: decide each open pending child with `Decision: approve-fix`, `Decision: accepted-risk`, or `Decision: not-a-bug`.

Do not claim that any task is approved, fixed, verified, or closed. Publication only records pending follow-up tasks.
