# Integration-test guide — 07-C8.4: `aidw preflight`, its own branch and its own PR

## 1. What this guide covers

This is a **hand-run** procedure for exercising the change on branch `07-C8.4`: the new sixth
workflow `aidw preflight <phase> <epic> <task>` (`--dry-run`, `--resume`, `--strict`), its
`<phase>-<task>-preflight` branch and worktree lifecycle, its one Python commit (report +
roadmap phase file + the specs the report's `## Coverage` cites), its push and single
`gh pr create` with no gate and no merge, the `--resume` re-validation that never re-invokes Pi,
the re-pointed `aidw prompt` preflight producer (`aidw preflight`), the moved shared ladder
(`aidw.workflows.ladder`) and the extracted readers (`aidw.workflows.citations`), the deleted
`.pi/prompts/task-preflight.md`, and the `workflow: preflight` chain-load refusal. It walks the
repo's existing tooling, the custom CLI surface, and the external actions the workflow performs
(a Pi model invocation and a GitHub push/PR). **Nothing in this document has been executed by
the toolkit as a test**: every expected result below is what the changed code and the recorded
build results say should happen, not an observation this document made.

Read `docs/implementation-results/07-C8.4/build-results.md` first. That record has the full suite
green (`3376 passed`) and every other gate green, **except** one task-prompt gate it records as
`unverified`: the `--dry-run` invocation produced its correct plan output but exited `4` on the
one-run-per-worktree lock the recording stage itself held, so exit `0` was never observed. That
row stays **unverified** in this guide, with its reason, and is never rounded to a pass.

`<workspace_root>` below means the folder that contains the bare repository and all sibling
worktrees (this repo currently has its base branch checked out at `<workspace_root>/main`); a
plain single-checkout clone is its own workspace root.

---

## 2. Scenarios

### 2.1 The repo's existing tooling

#### S1 — Re-run the full suite and confirm the recorded green

1. **Prerequisites.** A clean-ish checkout of `07-C8.4`; `uv` installed; the frozen environment
   already synced (`uv sync --frozen`). No network, credentials or fixtures.
2. **Command(s) or steps.** From the repository root:

   ```bash
   uv sync --frozen
   uv run --frozen pytest
   ```

3. **Expected observable result.** `uv sync --frozen` prints a check line and leaves
   `uv.lock` untouched. `pytest` ends green: `3376 passed in 55.01s`, exit `0`. The build
   results record that number as a **reused** gate outcome (`gate 'suite'`, tree
   `86c5fb0851b3`), so a fresh local run is a new observation of the same content, not a
   contradiction of it. The narrower six-file gate is recorded separately as
   `268 passed in 3.67s`:

   ```bash
   uv run --frozen pytest tests/test_preflight_workflow.py tests/test_preflight.py tests/test_chain_registry.py tests/test_chain_contract_tables.py tests/test_target_repo_config_doc.py tests/test_workflow_stages_doc.py
   ```
4. **How to tell pass from fail.** Pass: exit `0` with the full suite reporting no failures and
   3376 tests collected/run (a different total means the tree differs from the recorded tree),
   and the six-file selection green at 268 tests. Any failure, error or collection error is a
   fail: it means the recorded green no longer describes this tree, and the guide must not be
   "corrected" to match — the build results need re-recording by the record stage.
5. **Cost, permission or destructive warning.** None: no network, no credentials, no writes
   outside the pytest temp dirs. Runtime is about a minute; the suite spawns many temporary git
   repositories.

#### S2 — The other recorded gates

1. **Prerequisites.** As S1.
2. **Command(s) or steps.**

   ```bash
   uv run --frozen aidw doctor
   uv run --frozen aidw agents validate --strict
   uv run --frozen aidw prompts check
   git diff --check
   ```

3. **Expected observable result.** `doctor`: `26 checks: 0 failed, 2 warning(s)` — warnings for a
   dirty working tree and a missing `.mcp.json` only. `agents validate --strict`:
   `12 agent config(s): 0 error(s), 0 warning(s)`. `prompts check`:
   `resolved repo prompts: 0 error(s), 0 warning(s)`. `git diff --check`: exit `0`, no output.
4. **How to tell pass from fail.** Any `failed` count above zero, any `error(s)` above zero, a
   non-zero exit, or output from `git diff --check` is a fail. The two `doctor` warnings are
   expected and are not fails.
5. **Cost, permission or destructive warning.** None.

#### S3 — The prompt now has one home

1. **Prerequisites.** As S1; `ripgrep` or `grep`.
2. **Command(s) or steps.**

   ```bash
   grep -rn '\.pi/' prompts/
   test -e .pi/prompts/task-preflight.md && echo PRESENT || echo ABSENT
   test -e prompts/preflight.md && echo PRESENT || echo ABSENT
   grep -n '"preflight.md"' aidw/inventory.py
   ```

3. **Expected observable result.** No matches from the `grep` (empty output, exit 1).
   `.pi/prompts/task-preflight.md` → `ABSENT`. `prompts/preflight.md` → `PRESENT`. The inventory
   `grep` shows `"preflight.md"` inside `REQUIRED_PROMPTS`, and `uv run --frozen aidw prompts check`
   (S2) stays green.
4. **How to tell pass from fail.** A single match under `prompts/` naming `.pi/prompts` is a
   fail (`inventory.FOREIGN_PREFIX` refuses it); `PRESENT` for the deleted diagnostic is a fail;
   `ABSENT` for `prompts/preflight.md`, or its absence from `REQUIRED_PROMPTS`, is a fail.
5. **Cost, permission or destructive warning.** None (read-only inspection).

### 2.2 Custom CLI commands

#### S4 — The new subcommand's flag surface

1. **Prerequisites.** As S1.
2. **Command(s) or steps.**

   ```bash
   uv run --frozen aidw preflight --help
   ```

3. **Expected observable result.** Usage shows `aidw preflight [OPTIONS] PHASE EPIC TASK` with
   the arguments described as a zero-padded phase, an epic id and a task id, and **exactly**
   three command options: `--resume`, `--strict`, `--dry-run`. The `Global options` block
   (`--repo`, `--verbose`, `--retry-transient`, `--progress/--no-progress`, `--version`) is
   appended as for every subcommand.
4. **How to tell pass from fail.** Pass: all three options present, no `--no-fetch`,
   `--allow-incomplete-prereqs`, `--pr`, `--parallel`, `--force-model`, `--gate-default`,
   `--skip-gates` or `--deny-gates` offered. Any of those appearing is a fail.
5. **Cost, permission or destructive warning.** None.

#### S5 — `--dry-run` plans the worktree and `P0` and writes nothing (recorded **unverified at exit 0**)

1. **Prerequisites.** A roadmap entry that exists in the target's roadmap directory. The build
   results used `08 MR1 MR1.1`; on this branch the `08-MR1.1-preflight` branch and worktree
   already exist from PR #256, so a dry run is the safe form. No clean tree is required.
2. **Command(s) or steps.**

   ```bash
   uv run --frozen aidw preflight 08 MR1 MR1.1 --dry-run
   ```

3. **Expected observable result.** The plan output, as the build results record it, carries
   among the phase notes:
   - a `no cited-spec-section problems for 'MR1.1'` note (or the `have problems:` variant
     listing the gaps);
   - a note that a real run will fetch and verify the base branch against `origin/main`;
   - `branch-setup (planned): worktree add -b 08-MR1.1-preflight <workspace_root>/08-MR1.1-preflight main`;
   - a `task:` line, a `branch:` line and the report path
     `<paths.implementation_results_dir>/08-MR1.1/preflight-report.md`;
   - a `P0 … (planned) agent=preflight …` line and the closing `dry-run complete; Pi not invoked,
     no branch, worktree or report written` note.

   **No** `gate` line appeared, **no** `run:` line appeared, and nothing was written (no report
   under the recorded `08-MR1.1` results directory, no new branch or worktree — `08-MR1.1-preflight`
   predates the recording run from PR #256).

   **Exit status is recorded `unverified`:** the recording invocation exited **4**, refusing on
   the one-run-per-worktree lock that the recording stage itself held
   (`…/locks/07-C8.4-….lock`, `aidw/lock.py`, §19 item 8). Exit `0` could not be observed from
   inside a run holding that lock and is **not** claimed. The build results say so explicitly and
   leave the row unverified rather than rounding it to a pass.
4. **How to tell pass from fail.** Pass: the planned `worktree add -b …` line names
   `<phase>-<task>-preflight`, `P0` is listed as planned, no gate line and no `run:` line appear,
   nothing is created (check `git worktree list`, `git branch --list '*preflight'`,
   `uv run --frozen aidw runs list`, and `ls` of the entry's results directory), **and** the
   command exits `0`. Fail: a missing or wrongly-derived planned branch, a gate line, a `run:`
   line, any created branch/worktree/run/report, or any non-zero exit. The exit status is the
   part the build results could not confirm — observe it yourself outside any active `aidw` run;
   if you see exit `4` with the lock message, that is the recorded `unverified` condition, not a
   planning defect, and the command was simply run inside another run.
5. **Cost, permission or destructive warning.** None: no Pi invocation, no push, no PR, no
   writes. It reads the roadmap and specs and may consult `git` locally.

#### S6 — The chain surface stays five-wide

1. **Prerequisites.** As S1.
2. **Command(s) or steps.** First the recorded pass:

   ```bash
   uv run --frozen aidw run --list
   ```

   Then the load refusal. **Unconfirmed as a standalone command:** the build results record this
   refusal only through the green tests
   (`tests/test_preflight_workflow.py::test_workflow_preflight_is_refused_at_load_naming_the_reason`,
   plus `tests/test_chain_registry.py` / `tests/test_chain_contract_tables.py`), and state that
   *"no standalone CLI command exercises it without a scratch target config, so it is not
   separately reproduced here."* The intent is a scratch target repository whose
   `aidw/config.yaml` declares a chain with a `workflow: preflight` step, run with the app-level
   `--repo` option (which goes **before** the subcommand):

   ```bash
   uv run --frozen aidw --repo /path/to/scratch-target run <chain-name> --dry-run
   ```

   This exact scratch-config layout and chain name are **not** established by the changed files
   or the build results, so treat the command above as unconfirmed until the scratch target
   exists; the refusal message itself is confirmed in `aidw/chain_registry.py`
   (`… is not chain-dispatchable: the planning preflight opens a PR a human reviews and merges
   before the task runs, and a chain holds no step that waits for a merge …`).
3. **Expected observable result.** `aidw run --list` exits `0` and lists only the configured
   chains `task-to-pr`, `review-and-fix`, `prompt-to-fix` — never a `preflight` chain. A chain
   step naming `workflow: preflight` is refused at load with exit `2` and a message naming the
   step's `workflow` key and the reason.
4. **How to tell pass from fail.** Pass: no `preflight` entry in `--list`, and the refusal exits
   **2** with the `is not chain-dispatchable` reason. A `preflight` chain appearing in the list,
   exit code other than 2, or a message about an unregistered workflow instead of the
   chain-dispatchable reason is a fail.
5. **Cost, permission or destructive warning.** None for `--list`. The scratch target is a local
   directory; `--dry-run` writes nothing.

#### S7 — The preflight producer is re-pointed to `aidw preflight`

1. **Prerequisites.** A target repo whose resolved config sets `require_preflight: true` (this
   repo sets it in `docs/aidw/config.yaml`), and `uv` installed.
2. **Command(s) or steps.**

   ```bash
   uv run --frozen aidw prompt <phase> <epic> <task> --dry-run
   ```

   Use an entry that exists in the roadmap, e.g. `08 MR1 MR1.1` on this tree. This is the
   zero-cost form: a dry run prints notes and never refuses.
3. **Expected observable result.** Exit `0`, with the preflight rung's note naming the
   **re-pointed** producer:

   ```text
   [dry-run] `require_preflight` is true: a real run requires the committed report
   `<paths.implementation_results_dir>/<phase>-<task>/preflight-report.md` (produced with
   `aidw preflight`), refuses exit 2 when it is absent, and never writes one.
   ```

   A real run with the report genuinely absent refuses **exit 2** with
   `… the required planning preflight report `<rel>` is absent or unreadable (…)` followed by
   `… Produce it with `aidw preflight`, commit it in its own PR, then re-run `aidw prompt``.
4. **How to tell pass from fail.** Pass: the note names `aidw preflight` and never
   `pi -p` or `.pi/prompts/task-preflight.md`. Any surviving reference to the deleted diagnostic
   is a fail. For the real-run form, pass is exit **2** with the producer sentence present;
   exit 0 or a message naming the deleted file is a fail.
5. **Cost, permission or destructive warning.** `--dry-run` is free. The real-run form requires
   the target to be on its base branch with a clean worktree and refuses (exit 4) otherwise; it
   writes no report and invokes no Pi before refusing.

#### S8 — A full `aidw preflight` run: worktree, report, one commit, push, one PR

1. **Prerequisites.**
   - A **scratch target repository** is strongly recommended: this repo already has
     `07-C8.4-preflight` and `08-MR1.1-preflight` branches and worktrees, so a run for those ids
     reuses them instead of creating a fresh branch.
   - The target on its base branch with a clean worktree, and `origin` reachable and not behind
     (`git fetch` succeeds; a stale base refuses exit 4).
   - A roadmap entry naming `<phase>`, `<epic>`, `<task>` that exists in the target's
     `<paths.roadmap_dir>`, is unticked, has all earlier same-phase entries ticked, and whose
     cited spec sections exist and are non-empty.
   - The `preflight` agent config resolvable (`uv run --frozen aidw agents validate --strict`
     green), a Pi model available, and `gh` authenticated against the target's remote with
     permission to create a pull request.
   - The report path `<paths.implementation_results_dir>/<phase>-<task>/` may be absent; the
     stage creates it.
2. **Command(s) or steps.**

   ```bash
   uv run --frozen aidw preflight <phase> <epic> <task>
   ```

   Optionally watch with `--verbose` (the app-level `--verbose` goes **before** the subcommand).
   Then inspect the outcome:

   ```bash
   uv run --frozen aidw runs list
   uv run --frozen aidw runs show <run-id>
   git worktree list
   git -C <workspace_root>/<phase>-<task>-preflight status --short
   git -C <workspace_root>/<phase>-<task>-preflight log --stat -1
   gh pr view <phase>-<task>-preflight
   ```

   `git worktree list`/`git log`/`gh pr view` are read-only; `runs list`/`runs show` only read
   run state.
3. **Expected observable result.** A `run: <run-id>` line (a `preflight` run for branch
   `<phase>-<task>-preflight`), `task:`, `branch:` and `report:` lines, one `P0` stage record
   from the `preflight` agent writing `<paths.implementation_results_dir>/<phase>-<task>/preflight-report.md`,
   then `preflight: <report_rel> [READY]`, `commit: N path(s)`, `pushed: <branch>`,
   `pr: <url>` and `preflight complete`, exit `0`. The worktree at
   `<workspace_root>/<phase>-<task>-preflight` is clean; the single commit carries exactly the
   report, the roadmap phase file and the spec files the report's `## Coverage` dispositions
   cite; **no gate line** is printed and nothing is merged.
4. **How to tell pass from fail.** Pass: exit `0`; the report exists and is non-empty at the
   stated path; `git status --short` in the preflight worktree is empty; `git log --stat -1`
   shows one commit whose paths are only the report, the roadmap phase file and cited specs;
   `gh pr view <phase>-<task>-preflight` shows an **open** PR with base = the target's base
   branch and head = the preflight branch. Fail if: the commit carries any other path; more than
   one PR is opened for the run; the run merges anything; a gate line appears; or the run exits
   `1`/`3`/`4` (see S9/S10/S11 for the two refusal codes).
5. **Cost, permission or destructive warning.** **This scenario spends money and writes to a
   remote.** It invokes a real Pi model (token cost per the configured agent), pushes a new
   branch to `origin`, and opens a pull request (GitHub write; needs a `gh` token with PR-create
   permission on that repository). It never merges. Do not run it against a repository whose
   branches or PRs you are not willing to create, and prefer a scratch target. The model may edit
   nothing but the report by construction, but the stage runs an agent — review what it wrote.

#### S9 — Branch setup refusals: dirty worktree or leftover branch (exit 4)

1. **Prerequisites.** An existing `<phase>-<task>-preflight` worktree with an uncommitted change,
   **or** a leftover branch with no worktree. On this tree, `07-C8.4-preflight` and
   `08-MR1.1-preflight` both exist, so both cases are reachable.
2. **Command(s) or steps.**

   ```bash
   # make the tree dirty (deliberately, on a scratch target/preflight worktree only)
   git -C <workspace_root>/<phase>-<task>-preflight status --short
   printf '\n' >> <workspace_root>/<phase>-<task>-preflight/scratchpad.txt
   uv run --frozen aidw preflight <phase> <epic> <task>
   ```

3. **Expected observable result.** Exit `4`, with:

   ```text
   branch-setup refused: the preflight worktree <path> for `<phase>-<task>-preflight` has uncommitted changes. Clear it explicitly and re-run:
     aidw worktree remove <phase>-<task>-preflight --force
     git -C <workspace_root>/main branch -D <phase>-<task>-preflight
   ```

   The leftover-branch case prints `cannot be created (a leftover branch with no worktree, or git
   refused)` in place of `has uncommitted changes`, and the same two commands. No Pi invocation,
   no run record, no commit, no push.
4. **How to tell pass from fail.** Pass: exit **4**, the branch name and worktree path named, and
   both recovery commands printed. Exit 3 or 2, a generic git error, a missing recovery command,
   or a Pi invocation is a fail.
5. **Cost, permission or destructive warning.** Free (no model, no remote). The scenario
   deliberately dirties a worktree: **do not** do this on a tree holding work you need. The
   recovery commands discard work — `aidw worktree remove … --force` and `git branch -D` are
   irreversible; run them only on the scratch tree you dirtied.

#### S10 — An unattributable dirty path refuses the commit (exit 3)

1. **Prerequisites.** A preflight worktree where the report is written and `READY` but an extra
   path is dirty — e.g. a stray untracked file at a path the report does not own. Cheapest safe
   form: a scratch target, or a preflight worktree you own.
2. **Command(s) or steps.**

   ```bash
   printf 'scratch\n' > <workspace_root>/<phase>-<task>-preflight/unrelated.txt
   uv run --frozen aidw preflight <phase> <epic> <task> --resume
   ```

3. **Expected observable result.** Exit `3`, with:

   ```text
   refusing: the preflight worktree holds changes this report does not own; nothing is committed:
     unrelated.txt
     A preflight commit carries exactly the report, the roadmap phase file and the spec files its `## Coverage` dispositions cite (docs/specs/06-configuration.md §13). Commit, stash or discard the rest yourself, then re-run with `--resume`.
   ```

   The run is recorded `blocked`; nothing is committed or pushed.
4. **How to tell pass from fail.** Pass: exit **3** and the offending path listed by name. A
   commit that includes `unrelated.txt`, or an exit `0`, is a fail. If the run gets further
   because the report is not `READY`, that is S11's path, not this one.
5. **Cost, permission or destructive warning.** Free (`--resume` invokes no Pi and this refusal
   happens before commit/push). Creates one throwaway file in the preflight worktree — delete it
   (see Teardown). Never "fix" it with `git reset --hard` or `git clean`.

#### S11 — `--resume` re-validates without Pi, refuses a non-`READY`/unanswered report, then publishes

1. **Prerequisites.**
   - A recorded, blocked `preflight` run for `<phase>-<task>-preflight` (produced by S8 ending at
     exit `3`, or by S10) and its worktree left dirty on purpose.
   - The report present at `<paths.implementation_results_dir>/<phase>-<task>/preflight-report.md`.
   - To exercise the answer check, a report declaring `Verdict: READY` and a `## Decisions`
     section whose `## Decision` answers section is missing one declared decision, duplicates
     one, names an undeclared index, lacks the ` — ` delimiter, or has an empty side.
2. **Command(s) or steps.**

   ```bash
   uv run --frozen aidw preflight <phase> <epic> <task> --resume
   ```

   For the refusal cases, edit the report's `## Decision` answers in the worktree, then repeat
   the command. For the pass case, make each answer exactly
   `- decision <n> :: <chosen option> — <one-clause rationale>` (one per declared decision, in
   `## Decision`, before `## Coverage`, which stays last), then repeat.
3. **Expected observable result.**
   - **Refusal:** exit `3`, the report path named, the offending answer line(s) listed
     (`decision <n> has no answer line in `## Decision``, `… is answered twice …`,
     ``decision <n>` answers a decision the report does not carry``, `decision <n>'s answer needs
     a non-empty option and a one-clause rationale…`), the run recorded `blocked`, the worktree
     left dirty as it stood.
   - **Non-`READY` verdict:** exit `3` with
     `blocked: the preflight report `<rel>` is not `READY`; nothing is committed or pushed …`, plus
     the roadmap-split sentence for `BLOCKED`.
   - **Pass:** a `resume: <run-id> (the most recent `preflight` run for branch
     `<phase>-<task>-preflight`)` line, then `preflight: <report_rel> [READY]`, `commit: N path(s)`,
     `pushed: <branch>`, `pr: <url>`, `preflight complete`, exit `0`. **No** stage line appears:
     Pi is never invoked.
4. **How to tell pass from fail.** Pass: exit `0` with no `P0`/stage record and the run recorded
   `succeeded`; the refusal cases pass only when exit is **3** and the specific defect is named.
   A stage record, a new model call, exit `0` on an unanswered decision, or exit `1` is a fail.
5. **Cost, permission or destructive warning.** Free in model terms — `--resume` never invokes
   Pi — but the pass case **pushes** to `origin` and **creates or updates a PR** (GitHub write,
   same permission as S8). The refusal cases leave the worktree dirty by design; do not discard
   that work unless you wrote it.

### 2.3 Browser UI flows

None. No changed file, build-results row or task-prompt statement points at a browser UI: the
change is a CLI workflow, a chain-load validator, prompt/config inventory and documentation.

### 2.4 External actions (GitHub and the model provider)

#### S12 — `gh` failure leaves the commit made and findable

1. **Prerequisites.** A scratch target with `origin` reachable for `git push`, a Pi model
   available, and a `gh` binary **not** on `PATH` for the command's environment (so the PR step
   fails). This is the only way the guide can force the recorded failure mode without asking for
   a broken token.
2. **Command(s) or steps.**

   ```bash
   PATH=/usr/bin:/bin uv run --frozen aidw preflight <phase> <epic> <task>
   ```

   (`aidw preflight` shells out to `gh` by its bare name, so a `PATH` without `gh` fails only
   that call — the push has already happened by then.)
3. **Expected observable result.** Exit `1` with
   `opening the PR failed (<reason>); the commit is made and the branch is pushed, so a re-run
   finds it.` The run is recorded `failed`. The branch exists on `origin` with the one commit,
   and re-running the command finds the existing worktree, commits nothing new, and prints the
   PR line or retries `gh pr create`.
4. **How to tell pass from fail.** Pass: exit **1**, the sentence above, and
   `git -C <workspace_root>/<phase>-<task>-preflight log --stat -1` still showing the commit
   with only the owned paths. Fail: a repository state where the commit was rolled back, a second
   commit created by the re-run, or exit `0` despite `gh` being absent.
5. **Cost, permission or destructive warning.** Invokes a real Pi model (token cost) and pushes
   to `origin` (remote write). It does not open a PR in this scenario, so the branch is left
   pushed — delete it in Teardown.

#### S13 — The workflow never merges and never records an approval

1. **Prerequisites.** A scratch target; a completed S8/S11 run with an open preflight PR.
2. **Command(s) or steps.**

   ```bash
   gh pr view <phase>-<task>-preflight --json state,mergeable,mergedAt
   grep -RIn "approve-preflight-report\|gh pr merge" aidw/ prompts/ || echo NONE
   ```

   The grep is a read-only check of the tree; the `gh` read needs `gh` authentication.
3. **Expected observable result.** The PR is `OPEN`, `mergedAt` is `null`. The grep prints
   `NONE` (the workflow has no gate, no approval record and no merge call). The run's
   `state.json` shows status `succeeded` and carries no gate entry.
4. **How to tell pass from fail.** Pass: PR open and unmerged, no gate/approval/merge token in
   `aidw/`/`prompts/`, and `uv run --frozen aidw runs show <run-id>` lists no `gate …` line.
   Any gate line, any approval record, or a merged PR caused by the workflow is a fail.
5. **Cost, permission or destructive warning.** `gh pr view` is read-only but needs an
   authenticated `gh`; the grep is free. Do not merge the PR to "test" this — merging is the
   delivery pipeline's job and is irreversible on the base branch.

---

## 3. Teardown

Scenarios S5, S6 and S7's dry-run form create nothing. Everything else can leave the following;
undo all of it so the environment matches what the guide found:

1. **Branches and worktrees** created or reused by S8/S10/S11/S12 (use the same recovery form the
   workflow prints — never `rm -rf`, `git reset --hard` or `git clean`):

   ```bash
   aidw worktree remove <phase>-<task>-preflight --force
   git -C <workspace_root>/main branch -D <phase>-<task>-preflight
   ```

   If the run in S12 pushed the branch, also delete it on the remote
   (`git push origin --delete <phase>-<task>-preflight`) — **unconfirmed**: the tree bundles no
   wrapper for remote branch deletion, so this is plain git, not a confirmed AIDT surface. The
   exact command is the standard git form, but nothing in the changed files or build results
   establishes it.

2. **Pull requests** opened by S8/S11: close them in the GitHub web UI. **Unconfirmed:** the
   tree's `aidw/github.py` exposes only `pr_view` (a read) plus a generic `gh` runner, so no
   bundled command closes a PR; `gh pr close …` is a plausible `gh` spelling but is not confirmed
   against this tree by any changed file or build-results row.

3. **Local files.** Delete the report and any throwaway file made during S9/S10:
   `<workspace_root>/<phase>-<task>-preflight/unrelated.txt`, the appended line in the scratch
   target's `scratchpad.txt`, and any report directory you created:
   `<paths.implementation_results_dir>/<phase>-<task>/`. Restore any report you edited for S11 to
   the content you found (or delete your copy), and remove the scratch target repository
   entirely, including its `.aidw/` state if it holds any.

4. **Run state.** Run records and logs are machine-local under the resolved state root's
   `runs/` directory (`uv run --frozen aidw runs list` to see them). Remove the `preflight` run
   directories you created if you want a pristine state; leave runs you did not create alone.
   Delete any leftover `locks/*.lock` only if you are certain no peer run is active — the build
   results record a leftover lock needing `--resume`, so check `uv run --frozen aidw runs list`
   before deleting anything.

5. **Environment variables.** This guide sets none. If you exported `AIDW_STATE_DIR` to isolate
   the run, unset it; if you narrowed `PATH` for S12, run subsequent commands in a fresh shell.

6. **Nothing else.** No cloud resource, database, container or deployment is created by any
   scenario above, so there is no cloud teardown to perform.

---

## 4. Could not be exercised in this environment

- **A live end-to-end run against a real model and GitHub (S8, S11 pass, S12, S13).** It needs a
  paid Pi model invocation, `origin` push permission and a `gh` token with PR-create rights, and
  it creates branches and pull requests on a remote. A developer laptop with those credentials
  and a **scratch** GitHub repository can exercise it; a CI box without credentials cannot.
- **The `workflow: preflight` load refusal as a standalone CLI observation (S6).** The build
  results record it only through the green tests and state plainly that *"no standalone CLI
  command exercises it without a scratch target config, so it is not separately reproduced
  here."* It therefore stays **unverified** as a hand-run observation; the scratch-config
  commands in S6 are **unconfirmed** because neither the changed files nor the build results fix
  the scratch layout or chain name.
- **A real Pi invocation of `P0` in isolation.** Every test fakes the argv/plan and the build
  results record no real model call; the only way to see the agent write a report is S8, which
  carries the cost warning above.
- **GitHub-side effects that need a privileged account:** branch protection, required reviewers,
  and anything else the target's settings enforce. They change what a PR can do, not what the
  workflow prints; a repository where the authenticated user can create PRs is the environment
  that would exercise the rest.
- **`aidw preflight <phase> <epic> <task> --dry-run` exiting `0` (S5).** The build results mark
  this row **unverified at exit 0**, with the reason they give: the recording invocation produced
  the correct plan output and wrote nothing, but exited **4** refusing on the one-run-per-worktree
  lock (`…/locks/07-C8.4-….lock`) held by the recording stage itself, so exit `0` could not be
  observed from inside that run. It stays unverified here; a shell with no active `aidw` run in
  that workspace is the environment that would exercise it. This guide does not claim exit `0`
  was ever seen, and it does not claim the `unverified` row is a pass.
