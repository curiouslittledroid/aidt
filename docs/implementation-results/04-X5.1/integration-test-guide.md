# Integration Test Guide — 04-X5.1

**Branch:** `04-X5.1`
**Change:** a review finding's published identity includes the review that produced it
**Results directory (`paths.implementation_results_dir`):** `docs/implementation-results`
(this repo leaves `paths.*` unset, so the default under `docs/` applies)

---

## 1. What this guide covers

This is a **hand-run** procedure for exercising the change recorded in
`docs/implementation-results/04-X5.1/build-results.md` on branch `04-X5.1`: a finding's identity
now includes the review that produced it, so a re-review's finding always becomes its own child
issue instead of matching onto — and being hidden by — an earlier review's closed child. It walks
the surfaces the changed files actually touch: the `aidw review` / `aidw fix` workflows that write
the manifest's required top-level `reviewId` (`aidw/findings.py:to_manifest`,
`aidw/workflows/review.py`, `aidw/workflows/fix.py`), the bundled publisher
(`prompts/scripts/review-followup/publish_review_followups.py`, `logic.py`, `gh.py`) and the run
state it feeds (`aidw/github.py:parse_publish_output`), the GitHub web pages whose parent table and
PR summary the publisher now rebuilds from the parent's native children, and the GitHub API writes
(`gh`-backed) those steps perform. **Nothing in this document has been executed by the toolkit** —
it is an instruction document only. You run every command below in your own environment with your
own credentials.

A no-cost alternative for the pure parts already exists as unit tests
(`prompts/scripts/review-followup/tests/test_publish_logic.py`, `tests/test_findings.py`,
`tests/test_github.py`), and the build results record the full suite green
(`3554 passed`, tree `410e49f565af`). That is evidence, not an integration test: it does not
exercise a real GitHub repository, a real `gh` invocation, or a real `aidw` run.

---

## 2. Scenarios

### 2.1 Repository tooling — the `aidw` CLI

#### Scenario A1 — `aidw review --dry-run` plans the scoped publisher argv

**Prerequisites**
- A checkout of this branch with `uv sync --frozen` already satisfied.
- A target repository with an **open** pull request that targets `main` (the publisher refuses a
  non-`main` base and a non-open PR).
- No GitHub write permission needed: this scenario writes nothing.

**Command(s) / steps**
```bash
cd <target-repo>
uv run --frozen aidw review --pr <PR_NUMBER> --dry-run
```
(run from this toolkit checkout against the target repo, or from the target repo with the toolkit
installed — `--dry-run` is a declared option of `aidw review` in `aidw/cli.py`.)

**Expected observable result**
- The planned stages are printed one per line, R2 suffixed `(runs only when R1 reports findings)`.
- Lines beginning `manifest: ` and `publisher argv: ` ending with `--input <absolute
  manifest path> --dry-run`.
- A final line `dry-run complete; Pi not invoked, no GitHub state written`.
- Exit status `0`.

**How to tell pass from fail**
Pass only if the `publisher argv:` line contains `--dry-run` **and** ends with a manifest path under
the run's `artifacts/` directory (`artifacts/review-manifest.json`). A missing `--dry-run`, a
relative manifest path, or a non-zero exit is a fail.

**Cost, permission or destructive warning**
No model spend, no GitHub writes. `--dry-run` creates no run directory and writes nothing.

#### Scenario A2 — `aidw review` writes a manifest whose `reviewId` is the run id

**Prerequisites**
- A target repository with an open PR targeting `main`.
- Pi installed and configured, and any model credentials the repo's agent configs require — this
  scenario invokes real model stages.
- `gh` installed and authenticated with read/write access to the target repository (R2 writes
  issues and a PR comment).

**Command(s) / steps**
```bash
cd <target-repo>
uv run --frozen aidw review --pr <PR_NUMBER>
# then, on the run it reports:
#   <state root>/runs/<run id>/artifacts/review-manifest.json
#   <state root>/runs/<run id>/state.json
#   <state root>/runs/<run id>/artifacts/review.json
```
The run's directory and id are printed by the workflow; `runs/<run_id>/state.json` is the run state
file (`aidw/state.py:state_path`).

**Expected observable result**
- The manifest JSON has a top-level `"reviewId"` whose value equals the run id, and a `findings`
  array whose `id` values are the bare `F1`, `F2`, … in review order (no colon, no prefix).
- `state.json` and `artifacts/review.json` carry a `child_issues` object with one key per published
  finding, each key the **scoped** `<reviewId>:F{n}` — e.g. `20261208T105852Z-pr-276:F1`, never a
  bare `F1`.
- The publisher's own stdout lines, recorded in the R2 stage output, read
  `<reviewId>:F{n}: created #N <url>` (or `updated` / `preserved-open` / `preserved-closed`).

**How to tell pass from fail**
Fail if `reviewId` is absent, empty, contains whitespace, or is not the run id; fail if any manifest
`id` contains a colon; fail if any `child_issues` key is exactly `F1`/`F2`-shaped with no colon for a
newly published child.

**Cost, permission or destructive warning**
Paid model invocations (the R1 review stage), and **irreversible GitHub writes**: the R2 publish
creates a parent issue, child issues, labels and a PR summary comment in the target repository. Use
a scratch repository or a scratch PR, never a live customer repository. Gives `gh` write scope over
that repository for the duration.

#### Scenario A3 — `aidw fix`'s re-review manifest carries `<run id>:iter<N>`

**Prerequisites**
- Everything from A2, plus at least one **approved** open child (`approve-fix`) on the PR so a fix
  iteration has work (approval is applied by `aidw approve-followups` / the approval prompt; the
  exact command is whatever the target repo's chain uses).
- A fix run that reaches at least one batch and its F3→F4 re-review.

**Command(s) / steps**
```bash
cd <target-repo>
uv run --frozen aidw fix --pr <PR_NUMBER> --max-iterations 1
# then read the run's artifacts:
#   <state root>/runs/<run id>/artifacts/iter1-review-manifest.json
```
(`--max-iterations` bounds the batches; `--fix-batch` defaults to 3. Both are declared options of
`aidw fix`.)

**Expected observable result**
- `iter1-review-manifest.json` has `"reviewId": "<run id>:iter1"` and bare `F1..Fn` finding ids.
- The publisher lines for that iteration are scoped `<run id>:iter1:F{n}: <action> #N <url>`.
- If a second iteration runs, its manifest carries `<run id>:iter2` — a different identity from
  iteration 1 of the same run.

**How to tell pass from fail**
Fail if the re-review manifest's `reviewId` is the bare run id (that is the collision the change
fixes) or if two iterations of one run share an identity. A pass shows the `:iter<N>` suffix and two
distinct identities across iterations.

**Cost, permission or destructive warning**
Paid model invocations across test, code-review and commit/push stages; `aidw fix` **commits and
pushes** to the PR branch, which changes the PR under review. The re-review's publish creates or
updates issues. Run only against a scratch PR, and expect the branch to be rewritten by real fixes.

### 2.2 Custom CLI — the bundled `review-followup` publisher

These scenarios invoke the script directly, as the prompt does. It needs only Python 3.9+ and `gh`.
Set the scripts directory the way the README documents:

```bash
scripts_dir="${AIDW_SCRIPTS_DIR:-<path-to-toolkit>/prompts/scripts}"
```

#### Scenario B1 — publisher CLI surface is unchanged and the help text is reachable

**Prerequisites**
- Python 3.9+; no `gh` auth needed for `--help` (the help path raises before any GitHub call).

**Command(s) / steps**
```bash
python3 "$scripts_dir/review-followup/publish_review_followups.py" --help
python3 "$scripts_dir/review-followup/review_followup.py" --help
```

**Expected observable result**
- The publisher prints
  `Usage: publish_review_followups.py [--pr <number-or-url>] --input <manifest.json> [--repo <owner/name>] [--dry-run]`
  and exits `0`.
- `review_followup.py --help` lists `select`, `start`, `fixed`, `close`, `verify`, `approve`.

**How to tell pass from fail**
Pass if both exit `0` and the publisher usage shows exactly the four options above (`--pr`,
`--input`, `--repo`, `--dry-run`) and no others. An unknown-argument error or a changed flag set is
a fail.

**Cost, permission or destructive warning**
None — help text only, no network, no writes.

#### Scenario B2 — manifest validation fails closed on a missing or malformed `reviewId`

**Prerequisites**
- `gh` authenticated against the repo you will name.
- An **open** PR targeting `main` in that repo. This matters: the publisher authenticates and
  resolves the repo/PR *before* it reads the manifest, so an unauthenticated or wrong-repo run fails
  for a different reason and proves nothing about validation.
- A scratch manifest file.

**Command(s) / steps**
```bash
manifest_file="$(mktemp)"
trap 'rm -f "$manifest_file"' EXIT

# 1) missing reviewId
cat > "$manifest_file" <<'EOF'
{"findings": [{"id": "F1", "priority": "must-fix", "confidence": 4,
  "title": "t", "whatFound": "w", "whyItMatters": "y",
  "triggerAndEffect": "g", "where": "p:1", "suggestedFix": "s"}]}
EOF
python3 "$scripts_dir/review-followup/publish_review_followups.py" \
  --pr <PR_NUMBER> --repo <owner/name> --input "$manifest_file"

# 2) malformed reviewId (whitespace)
#    same JSON with "reviewId": "bad id" added at top level
python3 "$scripts_dir/review-followup/publish_review_followups.py" \
  --pr <PR_NUMBER> --repo <owner/name> --input "$manifest_file"

# 3) a scoped/fused finding id
#    same JSON with "reviewId": "20261208T105852Z-pr-276" and "id": "20261208T105852Z-pr-276:F1"
python3 "$scripts_dir/review-followup/publish_review_followups.py" \
  --pr <PR_NUMBER> --repo <owner/name> --input "$manifest_file"
```

**Expected observable result**
- Case 1: stderr begins `error: Manifest must contain a non-empty "reviewId" string matching` and
  names the pattern; exit code `2`.
- Case 2: the same missing/empty/invalid message (the pattern rejects whitespace); exit code `2`.
- Case 3: an id error naming the expected sequential ids `F1, F2, …`; exit code `2`.
- In all three cases the publisher's three banner lines (`Repository:`, `PR: #N <url>`,
  `Findings: N`) are **not** printed, because validation happens before any publish — and no issue,
  label or comment is created.

**How to tell pass from fail**
Pass requires exit `2` **and** an `error:` on stderr **and** no new issue on the PR. Exit `0`,
a traceback, or a partially created parent/child issue is a fail.

**Cost, permission or destructive warning**
No writes on a passing run. Uses `gh` read calls to resolve the repo and PR (authentication scope
only). The malformed manifests live in a `mktemp` file you delete.

#### Scenario B3 — `--dry-run` mirrors both matching passes and writes nothing

**Prerequisites**
- `gh` authenticated with at least read access; an open PR targeting `main`.
- A **valid** manifest you author, with a `reviewId` you have not published before and one finding,
  e.g. `{"reviewId": "20261208T105852Z-pr-276-fix:iter2", "findings": [{"id": "F3", …}]}` (the exact
  field list is in `prompts/review-findings-to-github.md` "Manifest format").

**Command(s) / steps**
```bash
python3 "$scripts_dir/review-followup/publish_review_followups.py" \
  --pr <PR_NUMBER> --repo <owner/name> --input "$manifest_file" --dry-run
```

**Expected observable result**
- `Repository:`, `PR: #N <url>`, `Findings: 1`.
- `[dry-run] parent: create` or `[dry-run] parent: reuse #<n>`.
- For the finding, exactly one of:
  `[dry-run] 20261208T105852Z-pr-276-fix:iter2:F3: create child "<title>"`,
  `[dry-run] <scoped id>: reconcile existing #<n>`,
  `[dry-run] <scoped id>: preserve closed #<n>`.
- `[dry-run] summary: create after children` or `[dry-run] summary: create or update`.
- Exit code `0`, and **no** new issue/comment/label on the PR.

**How to tell pass from fail**
Pass if the printed id is the fully scoped `<reviewId>:F3` (colon included) and GitHub's issue list
and PR comment count are unchanged before/after. A bare `F3` on the dry-run line is a fail: it means
the scope is not being composed once.

**Cost, permission or destructive warning**
Read-only; no spend. `gh` read scope only.

#### Scenario B4 — a re-review's finding is created, not absorbed by an earlier closed child (PR #276)

**Prerequisites**
- A scratch repository and an open PR targeting `main`.
- An existing **closed** child of the PR's review-follow-up parent carrying a bare legacy marker
  `finding=F1` (create and close it by hand, or reuse a PR with such a child, e.g. the #263/#252/#254
  family named in the task prompt).
- A valid manifest with a **new** `reviewId` and a finding `F1`.
- `gh` authenticated with write access (labels, issues, sub-issue links, PR comment), and a
  checkout of the target repo on the PR's head branch if you run step 3.

**Command(s) / steps**
```bash
# 1) publish the new review
python3 "$scripts_dir/review-followup/publish_review_followups.py" \
  --pr <PR_NUMBER> --repo <owner/name> --input "$manifest_file"

# 2) read the parent's native children and the earlier closed child
#    (`subIssues` is the JSON field the scripts themselves read)
gh issue view <EARLIER_CLOSED_CHILD> --repo <owner/name> --json number,state,title,labels
gh issue view <PARENT_ISSUE> --repo <owner/name> --json number,state,body,subIssues

# 3) confirm the new child is selectable downstream
#    (run from the target repo checkout on the PR's head branch; `select` has no --repo flag)
cd <target-repo-checkout>
python3 "$scripts_dir/review-followup/review_followup.py" select --pr <PR_NUMBER>
```

`review_followup.py select` has no `--repo` option (`logic.py`'s `parse_args` accepts only
`--pr`, `--body-file`, `--issue`, `--limit`, `--dry-run`, `--allow-branch-mismatch`), so the
repository comes from your current directory and `gh`'s default. If your checkout is not on the
PR's head branch, add `--allow-branch-mismatch`; otherwise the branch guard refuses before
selection.

**Expected observable result**
- A line `<new reviewId>:F1: created #<new child> <url>` and a final `Parent issue: <url>`.
- The earlier closed child is **still closed with its original title and priority labels** — its
  body, state and labels are byte-for-byte as before.
- The new child is open, is a native sub-issue of the parent, carries the marker
  `finding=<new reviewId>:F1`, has `review-follow-up` + `decision-pending` and exactly one priority
  label.
- `select --pr` returns the new child (exit `0`) instead of reporting no available follow-up.

**How to tell pass from fail**
Fail — and this is the exact defect the task fixes — if the output says
`<new reviewId>:F1: preserved-closed #<earlier child>`, if the earlier child's title or labels were
edited, or if no new child exists. Pass requires a *new* issue number in the `created` line and an
untouched earlier child.

**Cost, permission or destructive warning**
**Irreversible GitHub writes**: creates issues, labels, native sub-issue links and a PR comment in
the repository you name. Requires write scope on that repository. Use a scratch repo/PR only.

#### Scenario B5 — re-publishing the *same* scoped identity preserves a decided child

**Prerequisites**
- The state left by B4 (or a closed child whose marker carries the same scoped id you are about to
  re-publish).
- The **same** manifest used in B4, plus one open child with `decision-pending` for the `updated`
  branch.

**Command(s) / steps**
```bash
python3 "$scripts_dir/review-followup/publish_review_followups.py" \
  --pr <PR_NUMBER> --repo <owner/name> --input "$manifest_file"
gh issue view <PARENT_ISSUE> --repo <owner/name> --json number,state,subIssues
```

**Expected observable result**
- For the closed child of the same scoped id: `<reviewId>:F1: preserved-closed #<n> <url>`.
- For an open child with `decision-pending`: `<reviewId>:F2: updated #<n> <url>`; for an open child
  that already carries a decision: `preserved-open`.
- No new issue is created on the second run; `Parent issue:` and `Summary comment:` are printed with
  the same URLs as before.

**How to tell pass from fail**
Pass if a repeat publish produces **zero** new issues (same count before/after), `preserved-closed`
appears only for the same scoped id, and the closed child stays closed. Fail if a duplicate child
appears, if the closed child is reopened, or if a *different* review's closed child is reported
`preserved-closed`.

**Cost, permission or destructive warning**
Irreversible writes only for the open `decision-pending` child (body/label edit) and the PR summary
comment update; both are the documented idempotent behaviour.

#### Scenario B6 — the legacy pass reconciles an OPEN bare-`F{n}` child and never a closed one

**Prerequisites**
- An open child of the same parent carrying a bare legacy marker `finding=F1` (the pre-scoping
  shape), and separately a closed bare-`F1` child — e.g. two scratch PRs to keep the two cases
  apart.
- A valid manifest whose `reviewId` has never been published, with finding `F1`.

**Command(s) / steps**
```bash
# on the PR with the OPEN legacy child
python3 "$scripts_dir/review-followup/publish_review_followups.py" \
  --pr <PR_OPEN_LEGACY> --repo <owner/name> --input "$manifest_file"

# on the PR with only a CLOSED legacy child
python3 "$scripts_dir/review-followup/publish_review_followups.py" \
  --pr <PR_CLOSED_LEGACY> --repo <owner/name> --input "$manifest_file"
```

**Expected observable result**
- Open-legacy PR: `<reviewId>:F1: updated #<existing child>` or `: preserved-open #<existing child>`
  — the existing child reconciled, **no** new issue.
- Closed-legacy PR: `<reviewId>:F1: created #<new child>` — a new child, and the closed child
  untouched.
- The parent table and PR summary carry **both** rows where both exist (one per finding per review);
  a reconciled legacy child keeps its bare `F{n}` row.

**How to tell pass from fail**
Pass if the open-legacy case reuses the existing issue number and the closed-legacy case creates a
new one. Fail if the open case duplicates the child, or if the closed case reports
`preserved-closed`/`reconcile existing` against the closed number.

**Cost, permission or destructive warning**
Irreversible writes in two scratch repositories/PRs: issues, labels, sub-issue links, PR comments.
Write scope required.

#### Scenario B7 — duplicate markers for one identity stop the publish

**Prerequisites**
- Two children of the same parent carrying an **identical** scoped marker
  `finding=<reviewId>:F1` (deliberately duplicated by hand on a scratch repo).
- A manifest with that same `reviewId` and `F1`.

**Command(s) / steps**
```bash
python3 "$scripts_dir/review-followup/publish_review_followups.py" \
  --pr <PR_NUMBER> --repo <owner/name> --input "$manifest_file"
```

**Expected observable result**
- stderr: `error: Found multiple child issues for <reviewId>:F1: <n1>, <n2>`; exit code `2`.
- No issue is created, edited or closed by this run, and the summary comment is not rewritten.

**How to tell pass from fail**
Pass requires exit `2` with that message. Exit `0`, an arbitrary pick of one duplicate, or a
partially applied write is a fail.

**Cost, permission or destructive warning**
Set-up requires hand-creating duplicate marker comments in a scratch repo (irreversible writes). The
publish itself refuses to write. A duplicate parent marker instead produces
`error: Found multiple parent issues for …` — also exit `2`.

### 2.3 Browser UI flows (GitHub web)

#### Scenario C1 — the parent issue page shows one row per finding per review

**Prerequisites**
- A browser session signed in to GitHub with read access to the scratch repo.
- The state after B4/B6 (children from more than one review identity, plus at least one legacy
  child).

**Command(s) / steps**
1. Open the parent review-follow-up issue in the browser.
2. Read the child table, the native sub-issue list, and each child's body.

**Expected observable result**
- The table has **one row per finding per review**, each row's `Finding` cell showing the scoped id
  (`<reviewId>:F1`, `<new reviewId>:F1`, and a bare `F1` for a reconciled legacy child).
- Rows appear in GitHub's native sub-issue order.
- The native sub-issue list below the body matches the rows — same count, same issues.
- Each child issue body's first line is the marker
  `<!-- mythical-forge-review-follow-up: pr=<PR URL> finding=<reviewId>:F1 -->`.

**How to tell pass from fail**
Pass if table row count equals native sub-issue count and every `Finding` cell's identity matches
the marker in that child's own body. Fail if a row is missing, duplicated, carries a bare id for a
scoped child, or disagrees with the native child list.

**Cost, permission or destructive warning**
None — read-only browsing. Reaching this state required the writes from B4/B6.

#### Scenario C2 — the PR conversation carries exactly one summary comment

**Prerequisites**
- Same state as C1; `gh` or browser read access to the PR.

**Command(s) / steps**
1. Open the PR in the browser and scroll the conversation.
2. Count comments bearing `<!-- mythical-forge-review-followups-summary: pr=<PR URL> -->`.

**Expected observable result**
- Exactly one summary comment, with a table whose rows are the same union of findings as the parent
  issue table, and links to the parent issue and the PR.
- No second summary comment after any number of re-publishes.

**How to tell pass from fail**
Pass requires a comment count of exactly `1` for that marker and a row set identical to C1's.
Two comments, or rows that only contain the latest review's findings, is a fail.

**Cost, permission or destructive warning**
None — read-only.

#### Scenario C3 — labels on the children are unchanged by the scoping

**Prerequisites**
- Children from B4/B6.

**Command(s) / steps**
1. Open each child issue in the browser.
2. Read its labels.

**Expected observable result**
- `review-follow-up`, `decision-pending` and exactly one of `must-fix` / `should-fix` / `could-fix`.
- `approve-fix` is **not** present until a human approves.
- No new label names exist in the repository beyond the five the publisher maintains plus
  `approve-fix`.

**How to tell pass from fail**
Pass if the label set is exactly as above on every newly created child and the repository's label
list gained no new review-related label. A missing `decision-pending`, two priority labels, or a
pre-created `approve-fix` is a fail.

**Cost, permission or destructive warning**
None — read-only.

### 2.4 External actions — GitHub API writes via `gh`

#### Scenario D1 — the publisher's writes go through `gh` with the documented arguments

**Prerequisites**
- `gh` installed and authenticated, `GH_TOKEN`/`GITHUB_TOKEN` scoped to the scratch repo
  (whatever your environment uses — the guide does not assert a specific variable).
- Write permission on the scratch repository.

**Command(s) / steps**
1. Run B4 once with `--dry-run` first, and capture `gh`'s authenticated identity:
   ```bash
   gh auth status
   ```
2. Run B4 for real.
3. Confirm the resulting writes with read-only `gh`:
   ```bash
   gh issue view <PARENT_ISSUE> --repo <owner/name> --json number,state,labels,subIssues,body
   gh label list --repo <owner/name> --limit 1000 --json name,color,description
   ```
   (Both forms are the ones the scripts themselves use; the PR summary comment's count is checked
   in the browser in C2, because the tree has no `gh pr view --json comments` call to confirm.)

**Expected observable result**
- `gh auth status` exits `0` and names the account/host before the publish.
- After the publish: exactly one parent issue for the PR, the new child as a native sub-issue
  (listed in `subIssues`), the parent's body table carrying that child's scoped id, and exactly one
  summary comment on the PR (count it in the browser, per C2).
- `gh label list` shows no change in the review-related label inventory (the publisher creates only
  the five definitions it owns, and reuses them on repeat runs).

**How to tell pass from fail**
Pass if each `gh … --json` read reflects the publish and a repeat publish adds no issue and no
comment. Fail if the publish exits non-zero, if the parent/child relationship is not native
(`subIssues` empty), or if a second summary comment exists.

**Cost, permission or destructive warning**
**Irreversible writes to a real GitHub account**: issues, labels, sub-issue links and a PR comment in
the named repository, performed with the token's scope. `gh` consumes no paid quota for these calls
beyond the account's normal API allowance. Never point this at a repository whose issue history you
must preserve.

---

## 3. Teardown

After the scenarios, restore the environment:

- **Scratch repositories / PRs.** The scenarios create parent issues, child issues, labels,
  sub-issue links and PR summary comments. Close and, where you have permission, delete the scratch
  issues made by these runs; if you cannot delete, close them with a note that they were a test.
  **No teardown command is recorded in this tree** for removing a published parent/child/summary.
  The roadmap entry that mentions a hand repair (`gh api -X DELETE`) belongs to X5.2 and is *not*
  implemented or documented here, so treat any such command as **unconfirmed** — verify it against
  `gh api --help` in your own environment before running it, and never run it against a repository
  whose history matters.
- **Branches.** `aidw fix` (Scenario A3) commits and pushes to the PR branch. Revert or delete the
  scratch branch/PR, or discard the scratch repository entirely. Do not reset a branch that has
  unrelated work.
- **Local files.** The manifest fixtures use `mktemp` with a `trap 'rm -f "$manifest_file"' EXIT`;
  confirm the temp file is gone. Run-local state stays under the run's own directory under the state
  root (`runs/<run id>/state.json` and `artifacts/`) — it is machine-local, never committed, and you
  may delete the scratch run directories.
- **Environment variables.** If you exported `AIDW_SCRIPTS_DIR` or a `GH_TOKEN`/`GITHUB_TOKEN` for
  these runs, unset them. Do not leave a token exported in a shared shell.
- **Repository config.** No spec, config, marker template or label definition was changed by this
  branch; if you edited a target repo's `aidw/config.yaml` or marker templates while testing, revert
  it. Nothing in the scenarios requires such an edit.

If you only ran the read-only scenarios (A1, B1, B2, B3, C1–C3 read-only inspection) nothing above
was created and only the temp manifest needs deleting.

---

## 4. Could not be exercised in this environment

- **The toolkit never ran any of this.** The build results record the verification gates for tree
  `410e49f565af` — `uv sync --frozen`, `uv build`, `3554 passed` for `uv run --frozen pytest`,
  `aidw doctor` (`26 checks: 0 failed, 2 warning(s)`; warnings only: dirty tree, missing
  `.mcp.json`), `aidw agents validate --strict` (`12 config(s): 0 error(s), 0 warning(s)`),
  `aidw prompts check` (`0 error(s), 0 warning(s)`), and `git diff --check` clean. The build results
  record **no `unverified` row**; the only non-pass row is **Lint**, recorded as
  `➖ not applicable` because this repo configures no linter, formatter or type-checker. All of that
  is unit/CI-level evidence, not an integration test on a real repository, and this guide adds no
  new results.
- **No pull request exists for this branch yet.** The build results state "not yet opened" and the
  PR field will be filled by `/pr`. Any check that needs the change itself to be on a PR (reviewing
  *this branch's* PR, the PR summary comment for this change) cannot be exercised until then.
- **A real GitHub publish was never performed by the toolkit**, so the exact `gh` API responses,
  native sub-issue linking behaviour and browser rendering described in §2.3/§2.4 are expectations
  derived from the code and the unit tests, not observations. A GitHub account with write access to
  a scratch repository — and a `gh` version supporting native sub-issue JSON fields — is the
  environment that would exercise them.
- **The PR #276 reproduction state is not available.** Scenarios B4/B6 need an existing closed child
  carrying a bare `finding=F1` marker and an open bare-`F{n}` child. Those live in the real
  repository's history (#263/#252/#254 are named in the task prompt); reproducing them requires
  hand-created fixtures in a scratch repository, so the exact PR #276 numbers cannot be replayed
  here.
- **No cloud-provider surface exists in this change.** No changed file, build-results row or task
  prompt statement touches AWS or any other cloud account; the only external account involved is
  GitHub. There is therefore no cloud scenario in this guide and no cloud teardown obligation.
- **Model-backed stages (A2, A3) cost money and need Pi credentials.** They cannot be run without
  a configured Pi installation and a model the target repo's agent configs allow; the exact model
  and credential variables are environment-specific and deliberately not asserted here.
- **`gh api -X DELETE` teardown** is **unconfirmed**: the roadmap note describing a hand repair is
  scoped to X5.2, and neither the publisher README nor any changed file documents that command, so
  this guide does not give it as a step.
