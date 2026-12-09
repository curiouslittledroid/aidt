# Integration Test Guide — 04-X6.1: a resume hint must name a working path

**Branch:** `04-X6.1`
**Change under test:** the resume-only skip-before rule in `_should_run`
(`aidw/workflows/implement.py`), threaded through the four `_should_run` call sites
(`_execute_stage`, `_run_parallel_group`, `_phase_pr`, `_phase_post_pr`), so that on a
**resume** `aidw implement <task-prompt> --resume --from <stage>` starts at the named stage and
skips every earlier stage whatever its recorded status, while a **fresh** `--from <stage>`
without `--resume` keeps the fail-closed reading.
**Spec / decision it implements:** `docs/specs/05-run-state.md` §9.4; `docs/specs/04-workflows.md`
§8.2; `docs/specs/08-decisions.md` §17 Z103.
**Build results beside this guide:** `<paths.implementation_results_dir>/04-X6.1/build-results.md`.

## 1. What this guide covers

This is a hand-run procedure for the change recorded in the build results on branch `04-X6.1`.
It walks three surfaces: the repository's own test tooling (the three changed test files that pin
the decision matrix, both end-to-end resume cases, the hint text and the four call sites), the
custom CLI command `aidw implement` (the `--resume --from test` route both stop messages name,
the fresh `--from test` fail-closed half, and the `--parallel` dispatch path), and one external
action (the `--resume --from pr` route, which reaches `I6 pr` and would open a real pull
request). It walks no browser UI. Everything here is an instruction: **nothing in this guide has
been executed by the toolkit** — the person following it runs each step in their own
environment with their own credentials.

The two CLI starting states this guide needs (a run whose `I1 impliment-task` is `failed` with
the work already in the tree; a run whose `I6 pr` stage is `failed`) are described as
prerequisites rather than created by the guide. Section 4 is explicit about which of them a
normal developer environment may not be able to produce.

---

## 2. Scenarios

### 2a. Repository tooling

#### S1 — The pinned decision matrix, both end-to-end resume cases, the hint text and the four call sites

- **Prerequisites.** A checkout of branch `04-X6.1` with the working-tree changes present
  (`git status` shows `aidw/workflows/implement.py`, the three named test files and
  `docs/specs/08-decisions.md` modified). `uv` installed; the project's `.venv` is created by
  `uv sync --frozen` (run it if the environment is cold). No credentials, accounts or fixtures:
  the tests fake the argv/plan and never invoke a real Pi model.
- **Command(s) or steps.**

  ```bash
  uv sync --frozen
  uv run --frozen pytest \
    tests/test_implement_workflow_phases.py \
    tests/test_implement_workflow_resume.py \
    tests/test_implement_workflow_test_verdict.py
  ```

  Both commands are the ones `AGENTS.md` lists as this repo's gates
  (`uv sync --frozen`, `uv run --frozen pytest`), narrowed to the three files the change
  modified.
- **Expected observable result.** `uv` reports the environment is in sync; pytest exits `0` and
  prints a single `N passed` summary with no `failed`, `error` or `skipped` in it. The four
  tests that carry the contract are among those that run:
  `test_should_run_skip_before_from_is_resume_only`,
  `test_resume_from_test_skips_a_failed_i1`,
  `test_a_fresh_from_test_still_runs_a_failed_i1` and
  `test_the_resume_hint_names_a_path_should_run_takes` (plus
  `test_every_should_run_call_site_threads_the_resume_flag`, which walks all four call sites
  structurally).
- **How to tell pass from fail.** Pass is pytest exit `0` with no failing test named in the
  summary. Fail is any non-zero exit, any `failed`/`error` line, or a named test above being
  absent from the collected set (`-q` prints no per-test lines; add `-v` to list them). Do **not**
  compare the passed count with the build results' full-suite number: the build results record
  exactly one full-suite invocation (`3609 passed`), state that no subset was re-run for its own
  row, and therefore record no expected count for this focused invocation.
- **Cost, permission or destructive warning.** None. No model, network, cloud or GitHub call is
  made; the suite runs against `tmp_path` repositories. Note only that running pytest writes
  `.pytest_cache/` in the repo root (already git-ignored) and that the suite's own guard fails if
  it leaves a `*-pytest-*` directory under the toolkit `runs/` tree.

### 2b. Custom CLI/TUI commands

All commands below use the same placeholder the spec uses: `<task-prompt-path>` is the task
prompt's path (`<paths.implementation_results_dir>/<branch>/<branch>-prompt.md` for the branch
in question), and the `{phase} {epic} {task}` id form (`aidw implement 04 X6 X6.1`) is the other
accepted argument shape. `--resume`, `--from`, `--parallel`, `--yes`, `--pr` and `--dry-run` are
the `aidw implement` options in `aidw/cli.py`. Run the command against the target repository
(the workflow locates the task branch's worktree itself; it does not require the invoking
worktree to be the task worktree).

#### S2 — `--resume --from test` skips a `failed` I1 and reaches I2 (the route both stop messages name)

- **Prerequisites.**
  1. A run of the branch whose prompt you pass, for which the **latest** implement run records
     `impliment-task` as `failed` and whose work is already in that branch's worktree. Inspect
     the run state read-only with:

     ```bash
     uv run aidw runs list
     uv run aidw runs show <run_id>
     ```

     `runs list` prints one line per run (`<run_id>  implement  <outcome>  <branch>`);
     `runs show` prints each stage as `stage impliment-task: failed (<agent>, <model>) …` with
     the recorded `error:` line underneath. Two conditions beyond the status must also hold:
     the task branch's worktree still exists (the workflow refuses with exit `4` and prints a
     `git worktree add` command otherwise), and the target repo has exactly one roadmap entry
     for that task (I7's tick preflight refuses otherwise with exit `2`).
  2. That run is not marked `running` (a `running` record makes a non-resume invocation refuse
     with exit `4`; for `--resume` it is the run you adopt).
  3. Pi installed and a provider/model configured, because I2 and the stages after it invoke
     real model calls. This is the expensive step — see the warning.
- **Command(s) or steps.**

  ```bash
  uv run aidw implement <task-prompt-path> --resume --from test --yes
  ```

  `--yes` answers the resume confirmation (`Resume this implement run? [y/N]`) and approves the
  `approve-implementation-pr` gate; without it the confirmation is asked interactively, and in a
  non-interactive shell the confirmation is skipped but the gate is not auto-approved.
- **Expected observable result.**
  - stderr/stdout starts with
    ``resume: <run_id> (the most recent `implement` run for branch `<branch>`)``
    followed by `completed stages:` and the recorded stage statuses.
  - The run prints `run:    <run_id>`, `branch: <branch>`, `prompt: <rel>`.
  - The **first** stage line is exactly `stage:  I1 impliment-task [skipped]` and nothing
    follows it (a `_should_run` skip prints that one line only; a `when=` withholding would add
    a `skipped: <reason>` line underneath, which is a different decision).
  - `I2 test` then runs (`stage:  I2 test [<status>] model=…`), and the run continues into the
    later stages.
  - `uv run aidw runs show <run_id>` afterwards lists **exactly one** `impliment-task` record and
    it is still `failed` — the skip writes nothing (Z103 decision 3). `state.resume` is not
    rewritten by the skip.
  - If the re-run I2 records an in-scope `Fail`, the verdict gate prints
    `test verdict gate: I2 test reported `Fail` for in-scope criteria: …` followed by
    `TEST_VERDICT_RESUME_HINT`, whose text names the literal
    `` `aidw implement <task-prompt> --resume --from test` ``.
- **How to tell pass from fail.** Pass is the presence of `stage:  I1 impliment-task [skipped]`
  as the first stage block **and** exactly one `impliment-task` record (still `failed`) in
  `runs show`. Fail is any of: `stage:  I1 impliment-task [failed]` printed again; a second
  `impliment-task` record; or an I1 failure whose error reads
  ``the implementation stage reported success but changed nothing in the task worktree (…). If the
  work is already in the tree, resume from the test stage (`--from test`)`` — that error means the
  skip-before rule did not take effect and the old loop is back. The run's final exit code is
  **not** the check: it depends on later stages (a later failure is `1`, a verdict stop is `3`,
  a clean finish is `0`).
- **Cost, permission or destructive warning.** This is a real end-to-end `implement` run: it
  spends money on Pi model calls for I2 and every later stage the run reaches, and later stages
  **write** (record results, summary, this guide, the roadmap tick in `I7`, commits and a push
  when `I6 pr` runs). `I6 pr` also opens a real pull request and needs a configured remote and
  whatever GitHub credentials the publisher uses. `I7` flips the task's roadmap checkbox. Do not
  run this against a branch whose artefacts must stay untouched. The skip itself writes nothing,
  but the stages it reaches can, and cannot be undone by this guide.

#### S3 — a fresh `--from test` (no `--resume`) still runs the `failed` I1

- **Prerequisites.** The same starting state as S2: the launch is by the same branch's latest
  implement run, so the run you inspect must be the latest for that branch and must not be
  `running`. Branch worktree, roadmap entry and task prompt present, and Pi configured (I1 is
  re-invoked).
- **Command(s) or steps.**

  ```bash
  uv run aidw implement <task-prompt-path> --from test --yes
  ```

  Note the absence of `--resume`: this is a **fresh** run (a new run id and run directory), and
  the preflight refuses `--from` names that are not in the registry plan (exit `2`, before any
  run is created).
- **Expected observable result.** The new run prints its own `run: <new run id>` line, then the
  first stage block is `stage:  I1 impliment-task [<status>]` — **not** `[skipped]`. With the
  work already in the tree and the implementer changing nothing, the Z59 postcondition records
  `I1` as `failed` and the block carries
  `error: the implementation stage reported success but changed nothing in the task worktree (…).`
  The run stops there with exit `1`. If the implementer does change the worktree, I1 succeeds and
  the run continues to I2 — that is still the contract, because the check is that I1 ran at all.
- **How to tell pass from fail.** Pass is that I1 was dispatched — its block has a status and a
  model, not `[skipped]` — and that the new run's `state.json` gains its own `impliment-task`
  record. Fail is `stage:  I1 impliment-task [skipped]` in a run launched **without**
  `--resume`: that is the fail-closed half of Z103 decision 2 broken, and it means a fresh
  `--from test` silently dropped the implementation stage.
- **Cost, permission or destructive warning.** One real Pi model invocation for I1 (money), and
  the agent may edit, commit or push in the task worktree. The fresh run creates a new run
  directory under the run-state root. No PR is opened when I1 fails.

#### S4 — `--parallel --resume --from test` skips the same I1 on the parallel dispatch path

- **Prerequisites.** The S2 starting state again (latest implement run for the branch with
  `impliment-task: failed`; worktree, roadmap entry and task prompt present; Pi configured). The
  parallel groups come from the target config's `parallel_groups`, or the registry default
  `(("test", "update-architecture"),)` when the config declares none — the `--parallel` run logs
  the groups it schedules.
- **Command(s) or steps.**

  ```bash
  uv run aidw implement <task-prompt-path> --resume --from test --parallel --yes
  ```
- **Expected observable result.** The same resume header and the same first stage line
  `stage:  I1 impliment-task [skipped]`, then the group's members (`test` and
  `update-architecture` under the default groups) run concurrently and their stage blocks
  interleave. `runs show <run_id>` again lists exactly one `impliment-task` record, still
  `failed`.
- **How to tell pass from fail.** Pass is the same discriminator as S2 — one `[skipped]` line
  and no new I1 record — with `--parallel` on the command line. Fail is I1 being re-dispatched
  (`[failed]` or a new record): this is the call site (`_run_parallel_group`) the task prompt
  calls "the easy one to forget", and forgetting it re-runs the failed I1 and re-hits the Z59
  postcondition.
- **Cost, permission or destructive warning.** Same as S2: real model spend for the parallel
  members and every stage the run reaches afterwards, with the same writes, roadmap tick,
  commit/push and possible real PR from `I6`.

### 2c. Browser UI flows

No scenario. No changed file, build-results row or task-prompt statement points at a browser
surface: this change is one internal decision function and its four dispatch sites, plus three
test files and a decision-log paragraph. Nothing renders, serves or clicks.

### 2d. External actions (cloud or GitHub)

#### S5 — `--resume --from pr` skips every earlier stage and re-runs `I6 pr` (opens a real pull request)

- **Prerequisites.**
  1. A run for the branch whose `pr` stage is recorded `failed` with an error naming
     `opened no pull request` / `I6's transcript carries no PR URL`, and whose recorded I2
     verdict is a `Pass` (the verdict gate re-reads the recorded `test` output **before**
     `_phase_pr`, and a `Fail` or unreadable verdict stops the run at exit `3` regardless of
     `--from`). Find it with `uv run aidw runs list` / `uv run aidw runs show <run_id>`.
  2. The task branch's worktree exists and its commits are pushable; a configured remote and
     working GitHub credentials for the bundled publisher script; Pi configured (I6 is a real
     model call, and it commits, pushes and opens the PR).
  3. The task prompt and the single roadmap entry for that task, exactly as S2.
- **Command(s) or steps.**

  ```bash
  uv run aidw implement <task-prompt-path> --resume --from pr --yes
  ```

  `--from pr` names `I6`'s registry stage name, which is the one stage after the pre-PR block;
  §8.2 and §17 Z90 name `--resume --from pr` as a real route.
- **Expected observable result.** The resume header; then every pre-PR stage prints
  `stage:  <id> <name> [skipped]` (under `--resume` all of them are earlier than `pr_index`);
  then the gate (`gate:   approve-implementation-pr [--yes]` under `--yes`, or
  `[already approved]`); then `stage:  I6 pr [succeeded]`, and `uv run aidw runs show <run_id>`
  records the `pr` stage as `succeeded` with a PR number/URL in the run's `pr` mapping. `I6`'s
  own postcondition still applies: a transcript with no PR URL records `failed` even on exit 0.
- **How to tell pass from fail.** Pass is: every pre-PR stage line is `[skipped]`, `I6 pr` is
  dispatched and records `succeeded`, and the run's `pr` mapping carries a number/URL. Fail is
  `stage:  I1 impliment-task [failed]`/a re-run earlier stage (the flag did not reach
  `_phase_pr`), or `stage pr opened no pull request: …` after I6 (the publisher stopped without
  a PR — a real failure, not a skip). Note that a `Fail` verdict recorded by I2 makes the run
  stop at the verdict gate before `_phase_pr`; that stop is correct behaviour, not this
  scenario's failure.
- **Cost, permission or destructive warning.** Destructive and external: this **pushes a commit
  and opens a real pull request** on the configured remote, spends money on the I6 model call,
  and the PR is visible to everyone with access to the repository. It does not merge. Credential
  scope is whatever the publisher needs (PR creation plus branch push). Run it only on a branch
  where an extra PR is acceptable, and tear it down explicitly (section 3).

---

## 3. Teardown

- **S1:** nothing persistent to undo. pytest works in system temp directories; the repo may gain
  a git-ignored `.pytest_cache/`. This guide, the build results and the summary are repository
  files and stay; the guide itself must not be edited by this procedure.
- **S2 / S4:** resume **appends** to the existing run and continues it. Records the resumed run
  wrote after `I1` remain in that run's `state.json`; the run may have committed and pushed, ticked
  the roadmap entry in `I7`, and opened a PR in `I6`. Undo only what this hand test created:
  - If `I6` opened a PR for this exercise, close it and delete its branch through the GitHub UI
    (the exact `gh pr close` invocation is **unconfirmed** here — no such command appears in the
    changed files, the build results or the task prompt, so it is not quoted).
  - The roadmap checkbox `I7` flipped may need to be put back by hand if this exercise was not
    meant to tick it; check `git diff` on the roadmap file first.
  - The run directory itself is machine-local run state (never committed); delete it only if you
    created it solely for this hand test, and only after you have read what you needed from
    `runs show`.
- **S3:** the fresh invocation creates a new run directory and its own stage records; delete that
  directory only if it was created solely for this exercise. Any edit the implementer agent made
  in the worktree is a real change to a task worktree — review it with `git status` in that
  worktree and revert only your own scratch edits. Do **not** use `git reset --hard` or
  `git clean` (AGENTS.md "Never").
- **S5:** close and delete the pull request and its branch through the GitHub UI if they were
  created for this exercise. The pushed commit remains on the remote branch unless you delete
  the branch as part of that cleanup.
- **Environment variables:** none of the scenarios sets one. If you exported `AIDW_STATE_DIR` to
  keep scratch state apart, unset it to return to the default state root
  (`<workspace>/.aidw/state/<repo-slug>`, falling back to `~/.aidw/state`).

---

## 4. Could not be exercised in this environment

- **A real end-to-end `implement` run (S2–S5).** Every CLI scenario above invokes Pi models
  against a configured provider; the toolkit's own verification (the build results) is pytest
  only and records no model invocation. A developer environment without Pi credentials, or one
  where spending model budget is not acceptable, cannot run them and should treat S1 as the
  verification that was actually available.
- **Producing the two starting states.** No scenario creates its own `failed` I1 run or
  `failed` I6 run. The build results record that the historical run named in Z103
  (`20261208T094931Z-10-OB2.1-implement`) is local run state and was not reproduced. On the
  recording machine, reading the run-state tree turned up one implement run that does record
  `impliment-task: failed` with the Z59 postcondition error
  (`20261206T191417Z-07-C8.3-implement`, branch `07-C8.3`), but its branch worktree
  (`<workspace>/07-C8.3`) no longer exists and the branch is no longer listed by
  `git worktree list`/`git branch`, so `--resume` against it would refuse with exit `4` and the
  printed `git worktree add` command; recreating it is not a step this guide instructs. A
  `failed` I1 arises naturally when a task's work is already in the tree, and a `failed` I6 when
  the publisher stops before opening a PR — both depend on real model behaviour and on run
  history you may not have. Environments that can exercise them: one that already holds such a
  run together with its live branch worktree, or one willing to spend a model invocation to
  produce one.
- **The `_phase_post_pr` call site.** The build results record that this site is pinned
  **structurally only**: `_phase_preflight` validates `--from` against `_plan_stage_names`, which
  expands the registry plan, and `validate_declared_stages` refuses a reordered core stage, so no
  `--from` name can currently resolve to a plan position after `I6`. There is no registry stage
  after `I6` and no command in this tree that would name one. The only evidence for the post-PR
  site is `test_every_should_run_call_site_threads_the_resume_flag` in S1. A repo that could
  declare a trailing stage and name it via `--from` would be needed, and the build results do not
  record that as possible today.
- **The `TEST_VERDICT_RESUME_HINT` stop path itself (S2, secondary observable).** Printing the
  hint requires a real I2 `Fail` (or unreadable verdict) from the tester model on a task with
  genuinely failing in-scope criteria. The build results verify the message is byte-identical and
  that `_should_run` takes the route it names (S1's hint-pin test), but no recorded step in the
  build results printed the hint from a live run. A task with an intentionally failing
  acceptance criterion, run with configured Pi credentials, would exercise it.
- **GitHub PR creation/teardown commands.** The publisher runs through the bundled script; this
  guide intentionally does not quote a `gh` subcommand for creating or closing a PR because none
  is confirmable in the changed files, the build results or the task prompt. S5's PR creation is
  exercised through `aidw implement`'s `I6`, and its teardown is left to the GitHub UI.
- **Cloud provider (for example AWS) actions.** None. No changed file, build-results row or
  task-prompt statement touches a cloud account, bucket, role or ARN, so there is nothing to
  exercise and no spend of that kind.

**Recorded outcomes carried as-is.** The build results contain no `unverified` row: every gate
row is a recorded pass against tree `03fbe5f15575` (`sync`, `build`, `suite` `3609 passed`,
`doctor`, `agents validate --strict`, `prompts check`, whitespace), and the lint row is recorded
**not applicable** because this repo configures no linter, formatter or type-checker
(`docs/specs/07-quality.md` §15). This guide makes no pass claim about any scenario it instructs;
it only states the outcomes the build results record and the observations a human should look
for.
