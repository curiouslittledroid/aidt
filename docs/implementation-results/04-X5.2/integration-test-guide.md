# Integration Test Guide — 04-X5.2

**Branch:** `04-X5.2`
**Change:** a rejected fix iteration no longer strands its child in `Status: in progress` — the
operator-run `unstart` recovery
**Results directory (`paths.implementation_results_dir`):** `docs/implementation-results`
(this repo leaves `paths.*` unset, so the default under `docs/` applies)

---

## 1. What this guide covers

This is a **hand-run** procedure for exercising the change recorded in
`docs/implementation-results/04-X5.2/build-results.md` on branch `04-X5.2`. A failed `F2`/`F3`
fails the whole fix batch, so no `closed_issues` entry is recorded and the batch's children stay
`OPEN` carrying the exact `Status: in progress` comment `start` posted; `select` therefore skips
them and a later `aidw fix --pr <n>` has nothing to do. The change adds an operator-run subcommand
that deletes that one exact marker from **one named child** — `review_followup.py unstart --pr <n>
--issue <m>` — plus its `--dry-run` plan, its idempotent no-op, its post-delete re-read, and the
shell-free `gh api --method DELETE` helper behind it.

It walks these surfaces, and only these: the repository tooling that observes the strand
(`review_followup.py select`, `aidw fix --pr`), the new custom CLI subcommand and its bundled
`gh` write helper, and the external GitHub API write that helper performs. There is no browser UI
or HTML screen in this change, so no browser scenario exists. **Nothing in this document has been
executed by the toolkit** — it is an instruction document only; you run every command below in
your own environment with your own credentials.

---

## 2. Scenarios

### 2.1 Repository tooling — the bundled script's read path and `aidw fix`

#### Scenario A1 — `select` shows the rejected batch's child as unavailable

**Prerequisites**
- A checkout of this branch and a target repository with an **open** pull request whose base is
  `main` (`assert_processable` refuses a non-open PR and a non-`main` base).
- A parent issue in that repository whose body carries the exact `pr=<canonical PR URL>` marker,
  with the stranded child registered as a **native sub-issue** of it.
- The stranded child is `OPEN`, carries the `review-follow-up` and `approve-fix` labels, and its
  comment list contains the exact body `Status: in progress` (the comment `start` posted).
- `gh` installed and authenticated (`gh auth status` succeeds — the script probes exactly that).
- Read-only: this scenario writes nothing.
- You are on the PR's head branch, or you pass `--allow-branch-mismatch` (declared for `select`
  in its usage line).

**Command(s) / steps**
```bash
scripts_dir="${AIDW_SCRIPTS_DIR:-/path/to/toolkit/prompts/scripts}"
python3 "$scripts_dir/review-followup/review_followup.py" select --pr <PR_NUMBER>
```

**Expected observable result**
- No `selected` child is offered; the JSON payload lists the stranded child under `skipped` with
  the reason literal `STATUS_IN_PROGRESS` (`logic.availability`).
- Exit status `3` (`EXIT_NONE_AVAILABLE`, `review_followup.py` exit-code table).

**How to tell pass from fail**
- Pass: the stranded child appears under `skipped`, never under `selected`, and the exit status is
  exactly `3`.
- Fail: the child is offered as `selected` (the marker is missing or was already cleared — this
  scenario needs a freshly stranded child), or the exit status is not `3`. `0` means a child was
  selected, `2` means a usage or GitHub error, and `4` means a workflow conflict.

**Cost, permission or destructive warning**
- None. `select` is documented read-only; it needs only read access through your existing `gh`
  authentication.

#### Scenario A2 — `aidw fix --dry-run` plans no batch before the recovery

**Prerequisites**
- Scenario A1's state (the child still stranded).
- The toolkit installed/synced in this checkout (`uv sync --frozen` satisfied).
- `gh` on `PATH` and authenticated, and the PR checkable by the same guards as A1.
- `--dry-run` creates no run directory, invokes no Pi model and writes no GitHub state
  (`aidw/workflows/fix.py:_phase_dry_run`).

**Command(s) / steps**
```bash
cd <target-repo>
uv run --frozen aidw fix --pr <PR_NUMBER> --dry-run
```

**Expected observable result**
- A line `child:  none available`, followed by a `select argv: ` line, the planned iteration and
  post-loop half, `gates (planned): approve-followups, approve-fix-pr`, a
  `loop: bounded by --max-iterations=…` line, and finally
  `dry-run complete; Pi not invoked, no GitHub state written`.
- Exit status `0`.

**How to tell pass from fail**
- Pass: the preview prints `child:  none available` (the exact string in
  `_print_select_preview`) and ends with the `dry-run complete; …` line, exit `0`.
- Fail: it prints a `child:  #<n> …` line while the child is still stranded (the marker was not
  honoured), or it prints `select failed (exit …)`, or it exits non-zero.

**Cost, permission or destructive warning**
- No model spend (Pi is not invoked) and no write. It does call `gh` read-only against the real
  repository, so it consumes API quota.

#### Scenario A3 — the same preview offers the child again after `unstart`

**Prerequisites**
- Scenarios A1–A2 completed, then the child cleared by Scenario B2 (the real delete).
- Same environment as A2.

**Command(s) / steps**
```bash
cd <target-repo>
uv run --frozen aidw fix --pr <PR_NUMBER> --dry-run
```

**Expected observable result**
- A `child:  #<ISSUE_NUMBER> <title> (<priority>)` line, then a
  `children: <n> inspected of <total> (up to <fix_batch> per iteration)` line, then the rest of the
  plan and the `dry-run complete; Pi not invoked, no GitHub state written` line.
- Exit status `0`.

**How to tell pass from fail**
- Pass: the child number you cleared in B2 appears on the `child:  #…` line.
- Fail: the preview still says `child:  none available`, or names a different child.

**Cost, permission or destructive warning**
- None beyond `gh` read quota; no Pi invocation, no write.

#### Scenario A4 — a real `aidw fix --pr <n>` converges instead of re-fixing

**Prerequisites**
- A stranded child in the A1 state for the "before" half, and A3's recovered state for the "after"
  half.
- A synced checkout, `gh` authenticated, and whatever the fix workflow's own gates need.
- `jq` is **not** assumed; read `fix.json` with an editor or `python3 -m json.tool`.

**Command(s) / steps**
1. With the child still stranded, run:
   ```bash
   cd <target-repo>
   uv run --frozen aidw fix --pr <PR_NUMBER>
   ```
2. Inspect the newest run's `fix.json` (the run directory under the toolkit's run state, in
   `artifacts/fix.json`) and read the `iterations` and `closed_issues` fields.
3. Run `review_followup.py unstart --pr <PR_NUMBER> --issue <ISSUE_NUMBER>` (Scenario B2).
4. Run the same `aidw fix --pr <PR_NUMBER>` again and re-read `fix.json`.

**Expected observable result**
- Step 1: the run finds no available child, ends without fixing anything, and its `fix.json`
  records `iterations: 0` with an empty `closed_issues`.
- Step 4: the run selects the child, fixes it, and records it in `closed_issues` only after
  `run_commit` proves the push; the issue ends `CLOSED` with the exact `Status: fixed` comment.

**How to tell pass from fail**
- Pass: the first run's `iterations` is `0` and its `closed_issues` is empty while the child is
  stranded; after `unstart`, the second run's `closed_issues` contains that child number.
- Fail: the first run re-fixes the just-rejected child (a loop that should not exist — no
  `fix.py` clearing call site was added), or the second run still records `iterations: 0`.

**Cost, permission or destructive warning**
- **Real spend and real writes.** A non-dry `aidw fix` invokes Pi models, runs the repo's gates,
  commits and pushes to the PR head branch, and writes GitHub state (comments, labels, issue
  closes). Run it only on a throwaway PR you own. It will not merge anything.

### 2.2 Custom CLI — `review_followup.py unstart`

All scenarios in this group use the bundled script by path, exactly as the script's README
documents it:

```bash
scripts_dir="${AIDW_SCRIPTS_DIR:-/path/to/toolkit/prompts/scripts}"
python3 "$scripts_dir/review-followup/review_followup.py" unstart --pr <PR_NUMBER> --issue <ISSUE_NUMBER> [--dry-run]
```

`unstart` has `--pr`, `--issue` and `--dry-run` in its usage line (`review_followup.py:HELP`); it
is in `logic.COMMANDS` alongside `select/start/fixed/close/verify/approve`. It shares the script's
guards: `gh` must be authenticated, the PR `OPEN` and based on `main`, and the checked-out branch
must be the PR head branch (there is no `unstart`-specific branch-override in its usage line — check
out the PR branch rather than relying on one).

#### Scenario B1 — `--dry-run` prints the `wouldDelete` plan and writes nothing

**Prerequisites**
- Scenario A1's stranded state, with the marker comment present on the named child.
- `gh` authenticated; you are on the PR head branch.
- A note of the child's current comment ids, so you can prove afterwards that nothing changed:
  ```bash
  gh api --paginate "repos/{owner}/{repo}/issues/<ISSUE_NUMBER>/comments" \
    --jq '.[] | "\(.id)\t\(.body)"'
  ```
  (this read step is the one the script README documents as the hand-run fallback's first step)

**Command(s) / steps**
```bash
scripts_dir="${AIDW_SCRIPTS_DIR:-/path/to/toolkit/prompts/scripts}"
python3 "$scripts_dir/review-followup/review_followup.py" unstart \
  --pr <PR_NUMBER> --issue <ISSUE_NUMBER> --dry-run
```

**Expected observable result**
- JSON on stdout with `"action": "dry-run"`, a `wouldDelete` array whose entries are
  `{"id": <comment id>, "body": "Status: in progress"}`, and an `issue` object carrying the
  child's `number`, `title`, `url`, `state`, `priority`, `labels` and
  `status: {"inProgress": true, "fixed": false}`.
- Exit status `0`.
- Re-running the `gh api --paginate … comments` read shows the same comment ids and bodies.

**How to tell pass from fail**
- Pass: `action` is `dry-run`, `wouldDelete` names exactly the marker comment id(s), exit `0`, and
  the follow-up read is unchanged.
- Fail: `action` is `unstarted` (the flag was ignored and it deleted), `wouldDelete` is empty while
  the marker is visible in the read, or the read after the command lost a comment.

**Cost, permission or destructive warning**
- None expected: it is designed to write nothing. It does perform `gh` reads against the real
  repository, and it is the one command you should trust only after checking the follow-up read.

#### Scenario B2 — the real delete clears the exact marker, prints the child, exits 0

**Prerequisites**
- Scenario B1 completed against the same stranded child (marker still present).
- **Write** permission on the repository's issues (the REST delete needs it).
- `gh` authenticated; you are on the PR head branch; the PR is `OPEN` with base `main`.

**Command(s) / steps**
```bash
scripts_dir="${AIDW_SCRIPTS_DIR:-/path/to/toolkit/prompts/scripts}"
python3 "$scripts_dir/review-followup/review_followup.py" unstart \
  --pr <PR_NUMBER> --issue <ISSUE_NUMBER>
```

**Expected observable result**
- JSON on stdout with `"action": "unstarted"`, `clearedComments` listing the deleted comment(s) with
  their numeric `id` and the body `Status: in progress`, and an `issue` object whose
  `status.inProgress` is `false`.
- No error on stderr; exit status `0`.
- On GitHub, the child still exists, is still `OPEN`, and the marker comment is gone from its
  comment list (`gh api --paginate "repos/{owner}/{repo}/issues/<ISSUE_NUMBER>/comments"`).

**How to tell pass from fail**
- Pass: exit `0`, `action: "unstarted"`, `issue.status.inProgress: false`, the marker gone from the
  `gh` comment read, and the issue's state still `OPEN` with its labels untouched.
- Fail: exit `1` with the stderr line `error: the exact "Status: in progress" comment on #<n>
  survived the delete` (the marker is still in the read), or exit `2` (usage/GitHub error), or the
  issue was closed or its labels changed — `unstart` must never do either.

**Cost, permission or destructive warning**
- **Destructive and irreversible.** It permanently deletes GitHub comments. It is deliberately
  bounded to one named child per invocation (`--issue` is required and the only selector) and to a
  comment whose body is exactly `Status: in progress`; a prose comment that merely mentions the
  status must survive. Test on a scratch issue first — a deleted comment cannot be restored.

#### Scenario B3 — a second `unstart` is an idempotent no-op, exit 0

**Prerequisites**
- Scenario B2 completed: the marker is already gone from the named child.
- Same environment as B2 (still on the PR head branch, `gh` authenticated).

**Command(s) / steps**
```bash
scripts_dir="${AIDW_SCRIPTS_DIR:-/path/to/toolkit/prompts/scripts}"
python3 "$scripts_dir/review-followup/review_followup.py" unstart \
  --pr <PR_NUMBER> --issue <ISSUE_NUMBER>
```

**Expected observable result**
- JSON on stdout with `"action": "none"`, `"reason": "NO_STATUS_IN_PROGRESS"`, an empty
  `clearedComments: []`, and the `issue` object.
- Exit status `0` (not an error — the recovery is idempotent, per Z102).

**How to tell pass from fail**
- Pass: exit `0` and `reason` is exactly `NO_STATUS_IN_PROGRESS`.
- Fail: exit `1` or `2`, or any comment deleted by this run (`clearedComments` non-empty).

**Cost, permission or destructive warning**
- None: it writes nothing when there is no exact marker.

#### Scenario B4 — a prose mention of the status is never deleted

**Prerequisites**
- A child of the same parent that is **not** the stranded child, carrying an ordinary comment whose
  body merely mentions the status, e.g. `still looking at it — not "Status: in progress" yet`, and
  no comment whose body is exactly `Status: in progress`.
- Same environment as B2.

**Command(s) / steps**
1. Record the child's comment ids:
   ```bash
   gh api --paginate "repos/{owner}/{repo}/issues/<OTHER_ISSUE>/comments" \
     --jq '.[] | "\(.id)\t\(.body)"'
   ```
2. Run `unstart --pr <PR_NUMBER> --issue <OTHER_ISSUE>` with the same script invocation as B2.
3. Repeat step 1.

**Expected observable result**
- Step 2 prints `"action": "none"`, `"reason": "NO_STATUS_IN_PROGRESS"`, `"clearedComments": []`
  and exits `0`.
- Step 3 lists exactly the same comments as step 1, the prose mention included.

**How to tell pass from fail**
- Pass: exit `0`, `action: "none"`, and the comment list is byte-identical before and after.
- Fail: the prose comment is gone, or `action` is `unstarted`.

**Cost, permission or destructive warning**
- **Destructive if it regresses.** The check is precisely that the strict-`==` rule holds; a
  substring match would delete an operator's prose comment irreversibly. Use a scratch issue.

#### Scenario B5 — usage refusals: missing `--issue`, `--all`, a non-child

**Prerequisites**
- The parent issue and its children from A1 exist; `<NOT_A_CHILD>` is an issue number that is not
  a native sub-issue of that parent.
- Same environment as B2.

**Command(s) / steps**
```bash
scripts_dir="${AIDW_SCRIPTS_DIR:-/path/to/toolkit/prompts/scripts}"
script="$scripts_dir/review-followup/review_followup.py"

# 1. no --issue
python3 "$script" unstart --pr <PR_NUMBER>

# 2. the refused --all form
python3 "$script" unstart --pr <PR_NUMBER> --issue <ISSUE_NUMBER> --all

# 3. an issue that is not a native child of the parent
python3 "$script" unstart --pr <PR_NUMBER> --issue <NOT_A_CHILD>
```

**Expected observable result**
- Step 1: stderr `error: Missing --issue <number>. \`unstart\` clears exactly one named child's
  "Status: in progress" comment; it never re-derives a selection.`; exit status `2`
  (`EXIT_USAGE`, the `UsageError` default).
- Step 2: stderr `error: Unknown flag "--all".`; exit status `2`; no comment deleted.
- Step 3: stderr `error: Issue #<n> is not a native child of this parent.`; exit status `2`; no
  comment deleted.

**How to tell pass from fail**
- Pass: each of the three exits `2` with the quoted error on stderr, and the child's comment list is
  unchanged afterwards.
- Fail: any of the three exits `0`, or `--all` is accepted, or the non-child invocation deletes
  something.

**Cost, permission or destructive warning**
- None expected: these are refusals. Step 1 raises before any `gh` call (`cmd_unstart` checks
  `--issue` first); step 2 fails in argument parsing; step 3 fails after read-only lookups, before
  any delete.

#### Scenario B6 — `--help` names the new subcommand and its semantics

**Prerequisites**
- None beyond the script being present in the tree.

**Command(s) / steps**
```bash
scripts_dir="${AIDW_SCRIPTS_DIR:-/path/to/toolkit/prompts/scripts}"
python3 "$scripts_dir/review-followup/review_followup.py" --help
```

**Expected observable result**
- A usage block containing `review_followup.py unstart --pr <number-or-url> --issue <n> [--dry-run]`,
  and notes stating that `close` and `unstart` are the `--issue`-required exceptions, that `unstart`
  deletes only an exact `Status: in progress` comment (strict equality), clears nothing else, has no
  `--all` form, and is an idempotent exit-0 no-op without a marker.
- Exit status `0`.

**How to tell pass from fail**
- Pass: the `unstart` usage line and all four note claims appear verbatim.
- Fail: the line is missing or the notes still name `close` as the sole `--issue`-required
  exception.

**Cost, permission or destructive warning**
- none

### 2.3 External actions — GitHub API writes through `gh`

#### Scenario C1 — the same delete by hand, as the README's last-resort fallback

**Prerequisites**
- A stranded child (A1 state) and its marker comment id from the read step.
- `gh` authenticated with **write** permission on the repository's issues.
- This is the fallback the script README documents; it is not the supported path and skips the
  exact-match rule, the report and the post-delete re-read.

**Command(s) / steps**
```bash
# 1. Find the child's comments; the id is the `id` field of the exact
#    "Status: in progress" comment, not the issue number.
gh api --paginate "repos/{owner}/{repo}/issues/<ISSUE_NUMBER>/comments" \
  --jq '.[] | "\(.id)\t\(.body)"'

# 2. Delete exactly that comment by id.
gh api --method DELETE "repos/{owner}/{repo}/issues/comments/<COMMENT_ID>"
```

**Expected observable result**
- Step 2 prints an empty body (a DELETE carries no representation) and exits `0`.
- Re-running step 1 no longer lists the deleted id.

**How to tell pass from fail**
- Pass: step 2 exits `0` **and** the follow-up step 1 read no longer lists `<COMMENT_ID>`. An exit-0
  `gh` call alone is not evidence the write happened — that is exactly why `unstart` re-reads and
  exits `1` (the O1 precedent).
- Fail: the id is still listed (the write did not take effect), or step 2 exits non-zero (`gh`
  rejects the call — wrong id, wrong endpoint, or insufficient scope).

**Cost, permission or destructive warning**
- **Destructive and irreversible.** This endpoint deletes a real GitHub comment; the manual form has
  no strict-`==` guard, so a wrong `<COMMENT_ID>` deletes the wrong comment permanently. Requires
  issue-write scope on the repository; it costs nothing in spend but consumes API quota.

---

## 3. Teardown

- **GitHub state created by these scenarios:** only B2, C1 and A4's fix run change state. Delete
  any scratch issues/PRs you created for the strand (`gh issue close <n>` and, if you created them
  for this procedure, `gh api --method DELETE repos/{owner}/{repo}/issues/<n>` is **not** recommended
  — close them and leave a note instead), and revert any label or comment your run added to a
  repository you do not own.
- **Local run state:** a non-dry `aidw fix` writes run state under the toolkit's run tree
  (`runs/`, machine-local and never committed). Remove the run directories that this procedure
  created if you do not want them kept as evidence; do not commit them.
- **Branch/worktree:** if you checked out the PR head branch for the branch guard, switch back to
  the branch you started on (`git switch -`). The change itself is uncommitted working-tree state on
  `04-X5.2` (build results, "Deviations"), so do not `git checkout`/`reset` it away.
- **Environment variables:** the commands set only the shell-local `scripts_dir` variable; unset it
  (`unset scripts_dir`) in any shell you keep open. `AIDW_SCRIPTS_DIR` and
  `AIDW_REVIEW_FOLLOWUP_CONFIG` are set by `aidw` for its own stages — do not set them by hand, and
  nothing in this guide requires `AIDW_REVIEW_FOLLOWUP_CONFIG`.
- **Nothing to undo for A1–A3, B1, B3, B4, B5, B6:** those scenarios write no GitHub state and
  create no local files beyond the JSON each command prints.

---

## 4. Could not be exercised in this environment

- **The fail-closed post-delete re-read (exit 1 when the marker survives)** — recorded in the build
  results only as covered by the suite (`test_unstart.py`'s delete that does not survive the re-read),
  not by a hand-run observation. It cannot be induced from a normal developer environment: it needs
  a `gh api --method DELETE` call that exits `0` while the comment still exists (a permissions or
  eventual-consistency fault on GitHub's side). It is exercisable only against a real repository
  where you can revoke issue-write scope mid-flight, or with a test double, i.e. the unit suite.
- **The 2026-12-09 recording's evidence itself** — the build results record tree `7c9b7404c489`
  (commits plus uncommitted working tree), so the suite row (`3603 passed`) and the gate rows were
  observed against content you must re-create by not editing the tree before running this guide.
  Nothing in this guide re-runs a gate; the build results record **no `unverified` row**, and this
  guide therefore carries none as unverified.
- **A browser or deployed-stack flow** — this change touches no route, endpoint, UI screen or
  deployed service (build results, Files Changed: two Python modules, the script entry point, its
  README, tests, and a spec note). There is nothing browser-only to exercise; a real GitHub
  repository plus an authenticated `gh` is the whole environment.
- **Model spend and gate execution inside `aidw fix` (Scenario A4)** — exercisable, but only in an
  environment with a configured model provider and the target repo's gates runnable; it costs real
  tokens and pushes commits. A developer environment with no provider credentials cannot run it,
  and the build results prove this path only through `tests/test_fix_workflow_revision_loop.py`'s
  fakes, which the task prompt explicitly excludes from Pi invocation.
- **A second, independent GitHub account acting as reviewer** — the rejection that strands the child
  originates from `F3`'s review agent; a hand-run rejection can be produced with a reviewer comment
  on the PR, but it needs write access to the same repository and is not covered by any recorded
  row.
