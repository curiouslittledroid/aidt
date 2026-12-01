# Integration-Test Guide — M1.6: Decompose `review.run` into named phases

## 1. What this guide covers

This is a **hand-run procedure, and nothing in it has been executed by the toolkit**. It
exercises the M1.6 change on branch `06-M1.6`, which turns
`aidw/workflows/review.py:run` into a 59-line driver sequencing six named module-level
phases (`_phase_preflight`, `_phase_lock`, `_phase_plan`, `_phase_dry_run`,
`_phase_review`, `_phase_publish`) joined by a frozen `_Stop(code)` marker and small frozen
result dataclasses. The decomposition is declared behaviour-preserving: the public
signature, `R1`/`R2`/`MANIFEST_REL`/`PR_FOLLOWUPS`, every exit code, the dry-run output,
the fail-closed verdict/findings ladder, the per-worktree run lock and the recorded
`state.json` shape must all be unchanged. The surfaces walked below are therefore the ones
the diff actually touches: the repo's own verification tooling, the `aidw review --pr <n>`
CLI command (dry run, refusals, live review, exit codes, recorded state, the lock), and the
external GitHub write that only a live review with findings performs. No browser UI surface
is touched by this change and none is covered here.

Artifacts of this change are written under the configured results directory
(`paths.implementation_results_dir`); the recorded evidence this guide is built from is
`<paths.implementation_results_dir>/06-M1.6/build-results.md`, whose only `unverified` row
is **lint** — this repository configures no linter, formatter or type-checker
(`AGENTS.md` "Gates — run exactly these, and only these"), so there is no lint command to
run by hand either.

## 2. Scenarios

### 2.1 Repo's existing tooling

#### Scenario A — Full suite and the two focused modules (behaviour preservation)

1. **Prerequisites.** A checkout of branch `06-M1.6` in the toolkit repo
   (`git rev-parse --show-toplevel` from your checkout), `uv` on `PATH`, and network
   access for the first `uv sync` if the environment is cold. No credentials, no GitHub PR
   and no Pi model run are needed: `AGENTS.md` states that no test may invoke a real Pi
   model.
2. **Command(s) or steps.** From the toolkit repo root:
   ```bash
   uv sync --frozen
   uv run --frozen pytest
   uv run --frozen pytest tests/test_review_workflow.py tests/test_stage_registry.py
   ```
3. **Expected observable result.** `uv sync --frozen` reports the frozen environment
   resolved without modifying `uv.lock`. The full run ends with a pytest summary line
   reporting all tests passed and exit status 0; the build results record the same suite as
   `2693 passed in 46.51s` (gate `suite`, tree `656859fb5c74`), with
   `tests/test_review_workflow.py` collecting 36 and `tests/test_stage_registry.py`
   collecting 100 tests. The focused run likewise ends `0`.
4. **How to tell pass from fail.** Check `echo $?` immediately after each command: `0` is a
   pass, non-zero is a fail. A failure that matters for this task names
   `test_review_driver_contract_and_phase_shape`,
   `test_force_model_filters_author_warning_at_both_preflight_rungs`,
   `test_missing_gh_is_refused_before_lock_or_run_state`,
   `test_ambiguous_verdict_blocks_without_publishing`,
   `test_request_changes_without_parsed_findings_blocks`,
   `test_core_stage_failure_is_failed_without_followup_marker` or
   `test_the_lock_is_released_on_every_exit_path` — the tests the diff adds. A pass means
   every one of them is collected and green; the build results record the suite as passing
   unrebaselined (no assertion changed).
5. **Cost, permission or destructive warning.** None beyond build time and disk use. Do not
   pass `--force`/`-k` filters that skip the added tests and then call the suite verified.

#### Scenario B — Environment preflight with `aidw doctor`

1. **Prerequisites.** Same checkout; `uv sync --frozen` already run; `pi` and `gh` present
   as `AGENTS.md` and `README.md` require.
2. **Command(s) or steps.** From the toolkit repo root:
   ```bash
   uv run aidw doctor
   ```
3. **Expected observable result.** A check summary and exit status 0. The build results
   record `25 checks: 0 failed, 2 warning(s)` and note that warnings (for example a dirty
   tree) do not fail the command.
4. **How to tell pass from fail.** `echo $?` is `0` **and** the summary line contains
   `0 failed`. Any `FAIL` line, or a non-zero exit, is a fail — fix it before running any
   live review below, because a live review re-runs the same preflight rungs internally.
5. **Cost, permission or destructive warning.** None: `doctor` reads the environment and
   writes nothing into a target repo.

### 2.2 Custom CLI commands (`aidw`)

All scenarios in this group use the `aidw review` command (`aidw/cli.py::review`) with its
confirmed options `--pr`, `--yes`, `--strict`, `--dry-run`, `--force-model`, plus the
app-level `--repo` / `$AIDW_REPO` target selection, which `aidw/cli.py` documents as
preceding the subcommand. Run `aidw review --help` first if you want to confirm the option
set locally.

#### Scenario C — Dry-run plan: plan R1/R2, print the publisher argv, write no run state

1. **Prerequisites.** A target repository laid out as `README.md` describes: a control
   worktree on `main`, `aidw` installed in the toolkit (`uv run aidw --version`), `gh`
   authenticated (`gh auth status`) for the read-only `gh pr view`, and an **existing open
   PR targeting `main`**. Dry run invokes no Pi model and writes no `runs/` directory, but
   it does acquire the per-worktree run lock.
2. **Command(s) or steps.** From the control worktree (`main/`), with `<n>` the PR number:
   ```bash
   uv run aidw review --pr <n> --dry-run
   echo $?
   ```
   A `--repo <path>` may be given **before** the subcommand if you are not standing in the
   control worktree.
3. **Expected observable result.** Lines in this order: `branch: <headRefName>` (or
   `branch: unknown (…)` if the PR head cannot be read); `pr:     #<n> <url>`; one line per
   planned stage beginning with the stage name and reading `[<status>] (planned)
   agent=… model=…`, where only the `review-findings-to-github` line carries the suffix
   ` (runs only when R1 reports findings)`; `manifest: <run dir>/artifacts/review-manifest.json`
   with the `<run dir>` placeholder — not a fabricated run id; `publisher argv: …` naming
   `--pr <n> --input <manifest> --dry-run`; and finally
   `dry-run complete; Pi not invoked, no GitHub state written`. Exit status 0. Afterwards the
   repository's `state_root/runs` contains no new directory for this run, and
   `uv run aidw runs list` shows no new run record.
4. **How to tell pass from fail.** Pass requires **all** of: exit status 0; the last line is
   exactly `dry-run complete; Pi not invoked, no GitHub state written`; the
   `(runs only when R1 reports findings)` suffix appears on the R2 line and on no other
   stage line; the `manifest:` line names an absolute path ending in
   `artifacts/review-manifest.json`; and `aidw runs list` shows no run created by this
   invocation. Any Pi invocation, any `runs/` directory, a run-relative manifest path, or a
   suffix on the R1 line is a fail.
5. **Cost, permission or destructive warning.** Cost: none for models, but the read-only
   `gh pr view` call needs an authenticated `gh`. Rights: the dry run briefly holds the
   worktree's run lock, so a concurrent live run in the same worktree is refused. Writes:
   none intended — if you find a new `runs/` directory, treat that as a failure and delete
   only that run directory (see Teardown).

#### Scenario D — Refusals: missing `gh`, PR not found, PR not targeting `main`

1. **Prerequisites.** The same target repository. For the missing-`gh` case, a shell whose
   `PATH` does not contain the `gh` binary (for example a fresh shell with `gh` removed from
   `PATH`). For the other two cases, `gh` authenticated and (a) a PR number that does not
   exist, and (b) an open PR that targets a branch other than `main`.
2. **Command(s) or steps.**
   - Missing `gh`: in the `gh`-less shell, `uv run aidw review --pr <n>`.
   - PR not found: `uv run aidw review --pr <a-number-with-no-PR>`.
   - Wrong base: `uv run aidw review --pr <n-of-a-PR-not-targeting-main>`.
   - Then confirm no run state was written: `uv run aidw runs list`.

   The exact shell incantation to strip `gh` from `PATH` is environment-specific and is not
   recorded anywhere in the tree — **unconfirmed**: use whatever your shell requires and do
   not copy an invented one-liner from this guide.
3. **Expected observable result.** Missing `gh` prints `` `gh` was not found on PATH. `` to
   stderr and exits 4. A nonexistent PR prints `PR #<n> was not found (or `gh` failed).` to
   stderr and exits 2. A wrong base prints
   `PR #<n> targets `<branch>`, not `main`.` to stderr and exits 4. None of the three prints
   a `run:` line, none writes a run record, and none acquires or leaves held the run lock
   (these checks sit before the lock in `_phase_preflight`). `aidw runs list` is unchanged
   from before the scenario.
4. **How to tell pass from fail.** Pass requires the exact exit code for that case (4, 2, 4
   respectively), the quoted refusal text on **stderr**, no `run:` line on stdout, and an
   unchanged `aidw runs list`. A new run record, a `verdict:` line, any Pi invocation, or
   exit 0/1 for these cases is a fail.
5. **Cost, permission or destructive warning.** Cost: none — these refusals return before any
   model or GitHub write. Rights: read-only `gh pr view`. No teardown is required.

#### Scenario E — Refusal when the PR head has no local worktree, then the printed command

1. **Prerequisites.** `gh` authenticated, an open PR targeting `main` whose head branch is
   **not checked out as a local worktree** of that repository, and permission to add a git
   worktree in the workspace root (`README.md`: the workspace root contains the bare repo and
   the sibling worktrees).
2. **Command(s) or steps.**
   1. `uv run aidw review --pr <n>` from the control worktree.
   2. Read the refusal, which prints the exact `git -C <workspace>/main worktree add -b
      <head> <workspace>/<head> main` line (produced by
      `aidw.workflows.implement.worktree_add_command`); run that printed line as-is, or use
      `uv run aidw worktree add <branch>` which `aidw/cli.py` confirms.
   3. Re-run `uv run aidw review --pr <n> --dry-run` and check that the plan now resolves
      against the new worktree.
3. **Expected observable result.** Step 1 prints
   `branch-setup refused: no worktree for `<head>`. Create it first:` followed by the
   indented command, on stderr, and exits 4 — before any run record or lock. After creating
   the worktree, the dry run prints `worktree (planned): <path to that worktree>`, `branch:
   <head>`, and the planned stage lines for every configured stage, exiting 0.
4. **How to tell pass from fail.** Pass: step 1 exits 4 with exactly that refusal prefix plus
   a command line you can paste unchanged; `aidw runs list` gains no run; step 3 exits 0 and
   its plan lines come from the new worktree path rather than the control root. A refusal of
   exit 2/3, a refusal that prints a path you did not ask for, a run record created before
   the worktree existed, or a dry run that still plans against the control root is a fail.
5. **Cost, permission or destructive warning.** Destructive/irreversible only in the sense
   that it creates a git worktree and a branch directory on disk. Do **not** run the printed
   command if the branch name already exists as a worktree elsewhere — `git worktree add -b`
   will refuse, which is the safe outcome. Teardown must remove the worktree and the branch
   you created (see Teardown).

#### Scenario F — One-run-per-worktree lock refusal

1. **Prerequisites.** A resolvable PR-head worktree and the ability to run two `aidw`
   processes at once. The lock lives under the workspace's `state_root` at `locks` (see
   `aidw/lock.py`); a held lock is a *live* flock, never a stale file, so nothing needs
   cleaning up beforehand.
2. **Command(s) or steps.**
   1. In terminal A, start a run that holds the lock for long enough to observe:
      `uv run aidw review --pr <n>` (a live review; see the cost warning).
   2. While it is still running, in terminal B from the same target repository:
      `uv run aidw review --pr <n> --dry-run` and then `echo $?`.
   3. After terminal A finishes, re-run the terminal-B command.
3. **Expected observable result.** Terminal B refuses with the text
   `another aidw run is already active in worktree <path> (it holds <lock path>). One run per
   worktree (EXTRACTION.md §3.2): wait for that run to finish, or re-run with --resume once
   it has stopped.` on stderr and exits 4, with **no** plan output and **no** new run record
   (the dry run acquires the same lock, so it is refused too). After terminal A exits, the
   same command succeeds and exits 0.
4. **How to tell pass from fail.** Pass: the concurrent attempt exits 4 with that text before
   any `pr:`/stage line, and the post-run attempt exits 0. A second concurrent attempt that
   proceeds to plan, or a post-run attempt that is still refused, is a fail — the second
   would mean the lock leaked. Because the window is short, the deterministic proof of this
   path is `test_the_lock_is_released_on_every_exit_path` and the lock tests in
   `tests/test_review_workflow.py`, recorded green in the build results; treat a hand
   observation that misses the window as inconclusive, not as a pass.
5. **Cost, permission or destructive warning.** Cost: terminal A is a real review — it
   invokes the reviewer model (provider billing) and may publish to GitHub if the verdict
   carries findings (see Scenario H). Rights: authenticated `gh`. Do not hold the lock from a
   shell you then kill with `SIGKILL` in a way that leaves terminal A's worktree dirty.

#### Scenario G — Live review, Approve with no findings: exit 0, nothing published

1. **Prerequisites.** `gh` authenticated, a PR targeting `main` whose head worktree exists
   locally, `pi` on `PATH` authenticated for the configured providers, toolkit prompts and
   agent configs valid (`uv run aidw prompts check`, `uv run aidw agents validate --strict`),
   and — because `--strict` upgrades the author==judge warning to a refusal — either an
   agent model that differs from the implementer's, or `--force-model` with the intent to
   accept that warning.
2. **Command(s) or steps.**
   ```bash
   uv run aidw review --pr <n>
   echo $?
   ```
   Then inspect the run the command names:
   ```bash
   uv run aidw runs list
   uv run aidw runs show <run-id>
   ```
3. **Expected observable result.** A `run:` line with the run id, `pr: #<n> <url>`, `branch:
   <head>`, the R1 stage line and `verdict: Approve`, then
   `review approved with no findings; nothing to publish`; exit status 0. The run's
   `state.json` records `status` `succeeded`, a `pr.verdict` of the approved verdict, and
   `pr.followups_published` set to `false`; `<run dir>/artifacts/findings.json` exists with an
   empty findings list. R2 (`review-findings-to-github`) does not run, and the report flags
   no GitHub write.
4. **How to tell pass from fail.** Pass: exit 0 **and** the success line above **and**
   `followups_published` present with value `false` **and** no R2 stage line **and** no new
   issue on the PR. Fail: exit 0 with `followups_published` `true` or absent, any R2 line, or
   any published issue. This path is only reachable when the reviewer model actually returns
   an approving verdict with no findings; if your PR's review returns findings instead, see
   Scenario H, and record that this scenario could not be observed on that PR — there is no
   CLI flag that forces a verdict (see section 4).
5. **Cost, permission or destructive warning.** Cost: one real reviewer-model run (provider
   spend, wall-clock time). Rights: authenticated `gh` for read-only PR reads; the run writes
   a local run directory under `state_root/runs`. Destructive: none on GitHub in this
   branch, but note that the same command on another PR *does* publish (Scenario H) — check
   the verdict before assuming nothing was written.

#### Scenario H — Live review with findings: the fail-closed ladder and the publish path

1. **Prerequisites.** As Scenario G, plus authority to create GitHub issues on the target
   repository: a real publish creates a parent issue plus one child issue per finding through
   the bundled publisher script. Decide in advance whether that write is acceptable, or use a
   scratch repository/PR you own.
2. **Command(s) or steps.**
   ```bash
   uv run aidw review --pr <n>
   echo $?
   uv run aidw runs show <run-id>
   ```
   Then inspect `<run dir>/artifacts/findings.json` (written **before** any verdict check) and,
   on the publish path only, `<run dir>/artifacts/review.json`.
3. **Expected observable result.** Exactly one of these, matching the verdict the reviewer
   model returned:
   - **Request changes with parsed findings** — R2 runs, the run ends with
     `review complete; follow-up issues published`, optionally `parent: <issue url>`, and
     `human action: decide each open pending child on GitHub before `aidw fix`.`; exit 0;
     `state.json` has `status` `succeeded`, `pr.followups_published` `true`, and
     `parent_issue` / `child_issues` / `summary_comment` recorded. `review.json` exists.
   - **Blocked** — stderr `review is Blocked; findings recorded but not published.`, exit 3,
     `status` `blocked`, `findings.json` present with the findings, R2 not run,
     `followups_published` **absent**, `review.json` absent.
   - **Ambiguous** — stderr `review verdict is ambiguous; failing closed without publishing.`,
     exit 3, `status` `blocked`, `followups_published` absent.
   - **Request changes with no parsable findings** — stderr `verdict requires changes but no
     findings could be extracted; failing closed without publishing.`, exit 3, `status`
     `blocked`, `followups_published` absent.
   - **Neither stage succeeds** — stderr `stage <name> failed: <error>`, exit 1, `status`
     `failed`, `followups_published` absent.
4. **How to tell pass from fail.** Pass requires that the exit code, stdout/stderr text and
   `state.json` agree with **the same row above**: `0` only with
   `followups_published` `true` and the publish lines; `3` only with `status` `blocked`,
   a `findings.json` that exists, and **no** `followups_published` key at all; `1` only with
   `status` `failed`. Any other combination — in particular exit 0 with
   `followups_published` absent, exit 3 with an issue actually created, a Blocked/ambiguous
   exit with no `findings.json`, or a run whose lock is still held afterwards (verify with a
   second `aidw review --pr <n> --dry-run`) — is a fail.
5. **Cost, permission or destructive warning.** Cost: a real reviewer-model run plus, on the
   publish path, a real GitHub write through `prompts/scripts/review-followup/` (the bundled
   publisher). Destructive and hard to reverse: the parent and child issues are real issues on
   a real repository; publishing is ungated by design (`README.md`), and AIDT never calls a
   mutating `gh` command, so cleanup is your manual job (see Teardown). Permissions: issue
   write scope on that repository, plus an authenticated `gh`.

#### Scenario I — `--force-model` accepted at both preflight rungs

1. **Prerequisites.** A configuration where the reviewer agent's model equals the author/
   implementer's model, so the author==judge check emits its warning; `pi` and `gh` available
   as above.
2. **Command(s) or steps.**
   ```bash
   uv run aidw review --pr <n> --strict --dry-run      # expect a refusal
   uv run aidw review --pr <n> --strict --dry-run --force-model
   ```
3. **Expected observable result.** The first command prints the formatted config/agent
   issues on stderr and exits 2 before planning. The second proceeds to the dry-run plan and
   exits 0, and the same acceptance applies at the second rung (the PR-head worktree agent
   reload), so a worktree-resolved run does not re-refuse the warning the control root
   accepted.
4. **How to tell pass from fail.** Pass: exit 2 for the first command with the
   `reviewer != author` issue text visible, and exit 0 with a complete dry-run plan for the
   second. Fail: `--force-model` changing nothing (exit 2 again — the filter is not applied at
   one of the rungs), or the first command planning despite `--strict`. The deterministic
   proof is `test_force_model_filters_author_warning_at_both_preflight_rungs`, recorded green.
5. **Cost, permission or destructive warning.** None: both commands are dry runs, no model is
   invoked and no GitHub state is written.

### 2.3 Browser UI flows

No changed file, build-results row or task-prompt statement points at a browser UI surface:
the diff is `aidw/workflows/review.py` plus `tests/test_review_workflow.py`. There is
therefore no browser scenario in this guide, and none is claimed.

### 2.4 External actions (GitHub)

#### Scenario J — The published follow-up issues after a findings review

1. **Prerequisites.** A completed Scenario H publish run: a run id, the `<run dir>/artifacts/
   review.json` written only by the publish path, an authenticated browser session on the
   target repository, and rights to read (and later close) issues there.
2. **Command(s) or steps.**
   1. Open `<run dir>/artifacts/review.json` locally and read `parent_issue`,
      `child_issues` and `summary_comment`.
   2. In the GitHub UI, open the PR and the parent issue it references, and confirm each
      child issue in `child_issues` exists, is open, and is labelled as the publish run
      recorded it.
   3. Compare against `state.json`'s `pr.parent_issue` / `pr.child_issues` /
      `pr.summary_comment` and against the `parent:` URL that the run printed.
3. **Expected observable result.** One parent issue and one child issue per finding, matching
   the identifiers in `review.json` and `state.json` exactly; the summary comment linked from
   the PR's timeline; every child open and pending the human decision that `aidw fix` needs.
   A dry run leaves all of this unchanged and prints the publisher's `--dry-run` argv instead
   of writing.
4. **How to tell pass from fail.** Pass requires the identities to match in all three places
   (`review.json`, `state.json`, GitHub) and exactly one child per recorded finding. Fail: a
   recorded `child_issues` entry that does not exist on GitHub, a second duplicate parent from
   a re-run, an issue created by a run whose `state.json` says `blocked`, or a publish run
   whose `followups_published` is not `true`. If a publisher published nothing, R2's `verify`
   postcondition must have failed the stage with exit 1 rather than recording success — an
   exit 0 with no issues is a fail.
5. **Cost, permission or destructive warning.** Cost/spend: none beyond the review run that
   created them; quota: real issues on a real repository. Permissions: issue write scope.
   Destructive: nothing here deletes or edits; closing the issues afterwards is a manual,
   visible action you must decide on (Teardown). AIDT itself never calls a mutating `gh`
   command, so any `gh issue …` write in this scenario would be yours alone, and its exact
   form is **unconfirmed** against this tree — prefer the GitHub UI.

## 3. Teardown

After the scenarios, restore the environment to the state the guide found it in:

- **Run records.** Each real run wrote `<state_root>/runs/<run-id>/` (with `state.json`,
  `run.log` and `artifacts/`). `state_root` is `$AIDW_STATE_DIR` when set, else
  `<workspace_root>/.aidw/state`, else `~/.aidw/state`, plus the repo slug — confirm the
  exact directory with `uv run aidw runs show <run-id>` rather than guessing. Delete only the
  run directories this guide created; leave any earlier run in place. Dry runs created none,
  so a directory from a `--dry-run` invocation is itself a failure to investigate.
- **Locks.** Lock files live under `<state_root>/locks` and are deliberately never unlinked
  (`aidw/lock.py`); a file's presence does not mean "held". Do not delete them, and do not
  treat them as leftovers. If a refusal persists after every `aidw` process has exited, that
  is a real defect to report, not something to clean up by hand.
- **Worktree and branch.** If Scenario E (or the refusal's printed command) created a
  worktree, remove it with `uv run aidw worktree remove <branch>` (add `--force` only if you
  accept overriding its dirty-tree/unmerged-branch refusals) and delete the branch you
  created if it was only for this procedure. Check with `uv run aidw worktree list` that the
  workspace is back to the worktrees it had.
- **GitHub issues.** Close (or delete, if your repository allows it) the parent and child
  issues created by a Scenario H publish, and remove the summary comment if you added one
  during verification. AIDT will not do this for you: it never calls a mutating `gh` command,
  and an issue closed by hand is a normal, visible action. If you ran the publish against a
  scratch repository, delete nothing there — delete the scratch repository itself if that is
  how you provisioned it.
- **Target repository files.** Confirm `git status` in the target worktree is no worse than
  when you started: the workflows write run state outside the worktree, so a modified tracked
  file is a failure, not a side effect to revert blindly.
- **Environment variables.** No new environment variables are required by any scenario except
  `AIDW_STATE_DIR`/`$AIDW_REPO` if you set them for isolation. Unset them (or close the shell
  that set them) so later commands target the default roots again.
- **Toolkit repo.** Leave `docs/implementation-results/06-M1.6/` as the record stages wrote
  it; do not edit `build-results.md` or `summary.md` while testing.

If a scenario creates nothing — Scenarios A, B, C, D, I and the refusal half of E — say so
plainly: only the run records, the created worktree/branch and the published GitHub issues
above need undoing.

## 4. Could not be exercised in this environment

- **Lint is `unverified`.** The build results carry lint as **unverified** for the recorded
  reason that this repository configures no linter, formatter or type-checker (`AGENTS.md`
  lists exactly five gate commands). This guide likewise has no lint step; a normal developer
  environment cannot exercise one because none exists.
- **Forcing a specific verdict is not possible from the CLI.** Observations of the Blocked,
  ambiguous, request-changes-without-findings and publish branches depend on what the reviewer
  model returns; no changed file, build-results row or prompt names a flag that pins a verdict,
  and no such flag is invented here. The deterministic coverage of every branch is the recorded
  `tests/test_review_workflow.py` suite; a hand run can only confirm the branch that actually
  occurs on your PR. Exercising a specific branch requires a fake stage harness — the test
  suite — not a hand-run command.
- **A real publish needs a real repository, real credentials and real issue-write scope.**
  Scenarios H and J cannot be exercised without an authenticated `gh` with write scope on a
  target repository, and they cost a live model run (provider billing). A sandboxed or
  read-only account can only reach the refusal and dry-run paths.
- **The missing-`gh` refusal (Scenario D).** Reproducing it requires a shell whose `PATH`
  excludes a working `gh`; the environment-specific command to do that is not in the tree and
  is reported as unconfirmed rather than guessed.
- **The concurrent lock refusal (Scenario F)** is timing dependent: a hand run may miss the
  window between `lock.acquire` and release. The environment that exercises it reliably is
  the test suite, not a human under a terminal.
- **A deployed stack, cloud account or browser-only flow does not exist for this change.** The
  diff is a single Python module plus its tests, with one external write (GitHub issues). There
  is no AWS account, deployed service, hardware or browser UI for this procedure to cover, so
  none is claimed.
