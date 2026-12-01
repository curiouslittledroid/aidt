# Integration Test Guide — M1.8: Decompose `fix.run` and extract the revision loop

## What this guide covers

This is a **hand-run** procedure for confirming that the M1.8 refactor of
`aidw/workflows/fix.py` — the 67-line `run` driver over named `_phase_*` functions, the
`_revise_once(...) -> Continue | Stop` mini-driver over named round phases, the hoisted
helpers and the unchanged module-global monkeypatch seam — still behaves exactly as the
pre-refactor orchestrator did, on branch `06-M1.8`. It walks three surfaces the diff actually
touches: the repository's own pytest tooling (the new structural shape test and the
behaviour-preservation modules under `tests/test_fix_workflow_*.py`), the `aidw fix` command's
observable contract (dry-run plan output, the two usage refusals, the missing-worktree
refusal, and a real end-to-end run), and the repo-wide verification gates the record stage
cites. Nothing in this document has been executed by the toolkit: the build results at
`<paths.implementation_results_dir>/06-M1.8/build-results.md` (this repo:
`docs/implementation-results/06-M1.8/build-results.md`) record what was already verified, and
every command below is yours to run in your own environment.

## Scenarios

### A. Repository tooling

#### A1. Structural shape test — the driver, the phase set and the loop protocol

**Prerequisites:** Branch `06-M1.8` checked out with its worktree content present
(`aidw/workflows/fix.py`, `tests/test_fix_workflow_phases.py`, the committed task prompt);
`uv` available with the frozen environment syncable; no credential or service of any kind.

**Command(s) or steps:**

```bash
uv run --frozen pytest tests/test_fix_workflow_phases.py -q
```

**Expected observable result:** pytest reports `8 passed` — the count the build results record
for this module — and exits 0. The test parses `aidw/workflows/fix.py` with `ast`; it touches
no real Pi model and creates no run directory.

**How to tell pass from fail:** A non-zero exit, any failed/errored test, or a collected count
other than 8 is a fail. The pass must mean all of the shape contract held: `run`'s exact
keyword-only signature and `-> int`, the pinned driver-phase and round-phase name tuples (with
each phase's docstring and ≤100-line budget, `run` ≤80), no nested function in `run`, the
`Continue`/`Stop` frozen dataclasses with `Stop` carrying the exit code and the converged flag
on `Continue`, the `_Loop` carrier, and `run_stage`/`load_all` present in the module globals.
A renamed, dropped or re-scoped phase fails by name rather than silently enumerating.

**Cost, permission or destructive warning:** none — no model call, no network write, no run
state created.

#### A2. Behaviour preservation — the split `fix` workflow modules

**Prerequisites:** As A1. The eight `tests/test_fix_workflow_*.py` modules present and
unmodified (including the new shape module from A1).

**Command(s) or steps:**

```bash
uv run --frozen pytest tests/test_fix_workflow_*.py -q
```

**Expected observable result:** Exit 0 with no failed or errored tests. These modules pin the
behaviour the refactor had to preserve — preflight refusals, branch-pattern reversal, the D3
commit-decision table, commit/push/deferred-close ordering and fail-closed exit, the roadmap
tick's green rule plus byte-exact settle and skip reasons, batch selection, and the revision
loop itself (clean iteration, findings → F4 + second approval, gate denied before the
approver, `--max-iterations`, empty re-review). They monkeypatch `run_stage` and `load_all` on
`aidw.workflows.fix` and `preflight_workflow`; a qualified or aliased call would run a real
stage or read real GitHub state and fail.

**How to tell pass from fail:** Any failure or error is a fail. The build results record the
new shape module as 8 tests but do **not** record a per-module count for the other `fix`
workflow modules, so the discriminating check is "zero failures, zero errors, exit 0" rather
than a guessed total. Where a failure lands is itself diagnostic: a shape-only break is A1; a
failure here means sequencing, the loop's fail-closed order, the tick/commit/close contract or
lock release changed behaviour.

**Cost, permission or destructive warning:** none — the tests use temporary git repositories
and fake the Pi argv; no model is invoked and nothing is written outside `tmp`.

#### A3. The repo-wide verification gates the build results cite

**Prerequisites:** A working frozen environment and Pi installed on `PATH` (the doctor and
agents checks read the toolkit's bundled configs; the suite fakes Pi invocations). The four
document write-targets this repo declares are the resolved
`paths.implementation_results_dir`, `paths.architecture_dir`, `paths.roadmap_dir` and
`paths.task_prompts_dir`; confirm them for your checkout with `uv run aidw config show` rather
than retyping another repo's defaults.

**Command(s) or steps:**

```bash
uv sync --frozen
uv run aidw gate run suite --ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts -- uv run --frozen pytest
uv run --frozen aidw doctor
uv run --frozen aidw agents validate --strict
uv run --frozen aidw prompts check
git diff --check
```

The `--ignore` list is the one the build results record for this run's gate scope; adjust it
only to your own resolved `paths.*` values, and keep it identical across stages.

**Expected observable result:** `uv sync --frozen` prints a `Checked 19 packages …` line. The
suite either re-runs to `2710 passed` or prints a `reused: gate 'suite' passed …` line citing
the recorded outcome for this tree — both are documented behaviour, and both exit 0.
`doctor` prints `25 checks: 0 failed, 2 warning(s)` when run against this still-dirty tree (the
recorded warnings are a dirty working tree and a missing `.mcp.json`).
`agents validate --strict` prints `11 agent config(s): 0 error(s), 0 warning(s)`.
`prompts check` prints `resolved repo prompts: 0 error(s), 0 warning(s)`. `git diff --check`
exits 0 with no output.

**How to tell pass from fail:** A non-zero exit from any command, a `failed` gate outcome, or a
summary whose counts differ from the above (a new doctor warning is a fail unless you have
added an untracked file or removed `.mcp.json` yourself) is a fail. A `reused:` line is not a
failure — but if the suite re-runs, the `--ignore` list must be exactly the four configured
write-targets; a narrower list makes the gate re-buy the suite for document-only changes.

**Cost, permission or destructive warning:** the suite spawns roughly 300 temporary git
repositories and takes about a minute of CPU. `aidw gate run` writes a gate outcome into the
run it names or, with no `--run`, into the latest run for the current branch — that is
machine-local state under the resolved `paths` state root, never committed.

### B. Custom CLI commands

#### B1. `aidw fix --pr <n> --dry-run` — plan output and no run created

**Prerequisites:** A checkout of a target repository (not the toolkit repo) on a machine with
`gh` authenticated for that repository, with an open PR number you may read. The PR's head
branch need not have a worktree — a dry run plans the corrective command instead of refusing.
No Pi credentials are needed: a dry run invokes nothing. Note the current run list first.

**Command(s) or steps:**

```bash
uv run aidw runs list
uv run aidw fix --pr <n> --dry-run
uv run aidw runs list
```

Replace `<n>` with a real PR number. If the head branch has no worktree, the run prints the
planned worktree path and a `branch-setup (planned):` line containing the corrective command
(generated by the toolkit, so do not retype it by hand).

**Expected observable result:** In order: `pr: #<n>` (with the PR URL when `gh` resolved it),
`branch: <head>`; then either `worktree (planned): <path>` or the planned worktree path plus
`branch-setup (planned): <command>`; then the select preview — either `child: none available`,
one `child: #<n> <title> (<priority>)` line per child plus a `children: … inspected of …
(up to <fix_batch> per iteration)` line, or `child: unknown (`gh` not found)` when `gh` is
absent — followed by a `select argv: …` line; then one
`<stage> [<status>] (planned) agent=<agent>` line per planned stage of round 1 and iteration 1;
then the post-loop half: `update-roadmap … (planned) …` once (or the withheld-tick skip line
when the branch maps to no single roadmap entry) and `commit-and-push … (planned) …` once;
then `gates (planned): approve-followups, approve-fix-pr`, the
`loop: bounded by --max-iterations=… (iterations; up to --fix-batch=… fixes each)` line, and
finally `dry-run complete; Pi not invoked, no GitHub state written`. Exit 0. The two
`runs list` outputs are identical, and no `run:` line is printed.

**How to tell pass from fail:** Pass requires all of: exit 0, the closing `dry-run complete; Pi
not invoked, no GitHub state written` line, `I7` and `F5` each planned exactly once and marked
`(planned)`, and an unchanged `runs list`. A new run id appearing, a printed `run:` line, a
missing or duplicated post-loop plan line, or evidence being evaluated (a withheld tick on a
green-or-unknowable dry run) is a fail — the dry-run terminal is W1.2/Z14's zero-write
contract.

**Cost, permission or destructive warning:** none by contract — the dry run acquires and
releases the per-worktree lock but writes no run directory, no `state.json`, no `run.log`, no
`runs/` entry, no `mkdir` and no GitHub state. It reads one PR via `gh`, which is a read-only
API call within your existing `gh` auth scope.

#### B2. Usage refusals — `--max-iterations 0` and `--fix-batch 0`

**Prerequisites:** As B1 (the same target checkout). The shared config ladder must resolve; the
two usage refusals are checked immediately after it, and `--dry-run` keeps them reachable
without Pi or a writable run state.

**Command(s) or steps:**

```bash
uv run aidw fix --pr <n> --max-iterations 0 --dry-run
echo "exit: $?"
uv run aidw fix --pr <n> --fix-batch 0 --dry-run
echo "exit: $?"
uv run aidw runs list
```

**Expected observable result:** The first prints `--max-iterations must be positive.` to stderr
and exits 2; the second prints `--fix-batch must be positive.` to stderr and exits 2. Neither
prints any plan line, and `runs list` is unchanged. When both are invalid, the
`--max-iterations` message fires first — the order is fixed.

**How to tell pass from fail:** Pass is exactly exit 2 with the named stderr message and no new
run and no plan output. Exit 0, a traceback, a created run, or the other refusal's message
first is a fail — the refactor moved these guards into `_phase_preflight`, so a dropped
argument or reordered guard shows up here.

**Cost, permission or destructive warning:** none — refused before any run record, worktree or
stage.

#### B3. Missing-worktree refusal in a real run (exit 4)

**Prerequisites:** As B1, plus a PR whose head branch exists on the remote and has **no** local
worktree, a PR base of `main` (the workflow refuses any other base with exit 4 before this
check), no other `fix` run for that branch still marked running, and an authenticated `gh`.
No Pi credentials are needed: the refusal happens before any stage.

**Command(s) or steps:**

```bash
uv run aidw fix --pr <n>
echo "exit: $?"
uv run aidw runs list
```

**Expected observable result:** stderr carries the text
`branch-setup refused: no worktree for <head>. Create it first:` followed by the toolkit's
own corrective command on the next line; exit 4; `runs list` unchanged — no run record is
created.

**How to tell pass from fail:** Pass is exit 4 with that stderr text and no new run. Any other
exit code, a created run, or a refusal naming a different cause (base branch, missing `gh`,
existing running run) means `_phase_preflight`/`_phase_worktree` were reordered — check which
message you actually got before calling it a pass.

**Cost, permission or destructive warning:** none — nothing is written; the refusal precedes
`create_run` and the lock.

#### B4. A real end-to-end run — the loop, the tick, the commit and the deferred close

**Prerequisites:** A PR in a repository you control whose approved review follow-up issues
exist (the `review-and-fix` chain normally produces them), the PR head branch's worktree
already created (B3 documents the refusal that otherwise fires), Pi installed and
authenticated with the models the agent configs name, and the roadmap file the branch maps to
present in the worktree with its entry in the state you expect. `gh` must be authenticated for
the repository, and the working tree must be yours to commit and push.

**Command(s) or steps:**

```bash
uv run aidw fix --pr <n> --yes
```

Run it once with `--yes` to auto-approve `approve-followups` and `approve-fix-pr`; omit
`--yes` to review each gate prompt by hand (the same command without it). `--max-iterations`
and `--fix-batch` keep their defaults (10 iterations, 3 fixes per iteration) unless you pass
them.

**Expected observable result:** A `run: <run_id>` line, then the entry `approve-followups`
gate and the approver stage, then per iteration the F-stage blocks (fix, test, code-review,
and the findings-to-github stage only when the re-review reports findings), then after
convergence the post-loop half exactly once: `update-roadmap` (I7) and `commit-and-push` (F5).
I7 ticks the roadmap entry only when this run's evidence is green, and it writes at most the
single `- [ ]` → `- [x]` flip (or records the already-ticked skip: `already [x], file unchanged`). F5 commits and
pushes the accumulated change set through the `pr-publisher` agent and verifies the push.
The run ends with `fix workflow complete`, then `closed: #<n>, …` for every closed follow-up
issue, or `no approved children required a fix` for a successful no-op. Exit 0. The run's
directory (under the resolved workspace state root, `runs/<run_id>/`) contains `state.json`,
`run.log`, and `artifacts/fix.json` carrying `pr`, `iterations`, `closed_issues` and
`latest_verdict`.

**How to tell pass from fail:** Pass is exit 0 **and** the observable postconditions: the
roadmap diff shows only the one checkbox flip (or no change for an already-ticked or
withheld entry); `git log`/the PR show a new commit carrying the fixes and any tick; the
recorded `latest_verdict` is an approval; and every close happened only after the push
(`fix.json`'s `closed_issues` matches the issues actually closed on GitHub). A spurious
`update-roadmap [skipped]`/`commit-and-push [skipped]` on a converged, clean run, a second
ticked entry, a reflowed roadmap file, exit 1/3 instead of 0, or a close recorded without a
verified push (`PR_HEAD_SHA` absent → exit 1, nothing closed) is a fail. An empty run must
record `iterations == 0` and no tick.

**Cost, permission or destructive warning:** this is the expensive and irreversible scenario.
It invokes a real Pi model for every executed stage (token spend, bounded by the agent configs'
timeouts), it commits and **pushes** to the PR head branch, it may edit the roadmap file and it
closes GitHub issues. Do not run it on a repository you are unwilling to have pushed to or a
roadmap you are unwilling to have ticked. A withheld tick is deliberate — never "fix" it by
hand-editing the roadmap. The run holds the per-worktree lock while it runs and releases it on
every exit path.

### C. Browser UI flows

No scenario belongs here. Nothing in the diff (`aidw/workflows/fix.py`,
`tests/test_fix_workflow_phases.py`, `docs/task-prompts/06-M1.8-prompt.md`), in the build
results, or in the task prompt names a browser surface: this is an internal decomposition of an
orchestration function with no HTTP route, page or rendered screen.

### D. External actions such as cloud-provider (for example AWS) commands

No scenario belongs here. The change invokes no cloud-provider CLI, no AWS API, no bucket, role
or ARN, and neither the changed files, the build results nor the task prompt name one. The only
external write the execute path can reach is the GitHub push and the follow-up issue closes
that B4 exercises, with its warnings; the dry-run and refusal scenarios only read a PR via
`gh`.

## Teardown

- **B4 leaves real external state.** If you ran it against a scratch repository, close the
  follow-up issues and the PR it touched only if they are yours to close, and confirm the
  pushed commit is the one you expect; if you ran it against a shared repository, do **not**
  merge anything and do **not** hand-edit the roadmap — leave the recorded tick exactly as the
  workflow wrote it, and let the delivery stage decide. This guide does not delete branches,
  PRs or commits.
- **Run state:** B1, B2 and B3 create no run. B4 writes `runs/<run_id>/` (plus `state.json`,
  `run.log`, `artifacts/fix.json`) under the resolved state root — the machine-local runs tree,
  never committed. If A3 ran `aidw gate run`, it wrote a gate outcome into the run it cited.
  Remove only the run directories you created, with `rm -rf "<state root>/runs/<run_id>"`
  after recording anything you still need.
- **Worktrees and branches:** B4 requires the PR-head worktree to exist already; this guide
  never creates one. If you created a scratch worktree to reach B4, remove it with
  `git worktree remove <path>` once you are done and delete the scratch branch you created.
- **Local files:** B4 may leave the roadmap tick and stage artifacts uncommitted if F5 skipped
  (a clean tree, no closed issue). Do not `git checkout --` them away while a run is
  unfinished; once finished, reconcile them with the PR. A1/A2 and B1–B3 leave the working
  tree as they found it.
- **Environment variables / credentials:** none of the scenarios requires a variable beyond
  your existing `aidw`/Pi/`gh` setup. If you exported `AIDW_STATE_DIR`, `AIDW_REPO`,
  `AIDW_RUN_ID` or `AIDW_STAGE` for a session, unset them and confirm
  `uv run aidw config show` resolves the paths you expect again.
- Scenarios A1, A2, B1, B2 and B3 create nothing that needs undoing beyond the gate outcome
  noted above.

## Could not be exercised in this environment

- **No `unverified` rows.** `build-results.md` records every gate and task-specific check as
  passing, so this guide carries nothing as unverified. It also records no lint or build row,
  because this repository configures neither (`AGENTS.md` "Gates — run exactly these, and only
  these").
- **A real (non-dry-run) `aidw fix` end-to-end run** — B4's prerequisites — cannot be
  exercised by writing this guide: it needs an authenticated Pi with the configured models,
  spends real model money, pushes to a GitHub repository you control, and closes issues. A
  normal developer machine with those credentials and an approved-follow-up PR can run it; a
  sandboxed or offline environment cannot. The build results record the behaviour through the
  test suite, not through a hand run.
- **The deferred-close fail-closed path** (entries recorded but no verified push → exit 1,
  nothing closed) is only observable by making F5 fail after the loop recorded a fixed issue;
  this guide does not stage that, and the build results cover it in
  `tests/test_fix_workflow_commit_push_close.py`, not by hand.
- **The withheld roadmap tick against red or absent gate evidence** requires a converged run
  whose recorded evidence is red, which a guide cannot arrange without a paid run that fails a
  gate. The rule is proved by `tests/test_fix_workflow_roadmap_tick.py`; here you can only
  read a run's record after the fact.
- **Lock contention** (a peer run in the same worktree → exit 4) needs a second concurrent
  `aidw fix` process holding the lock; B1 only proves a dry run acquires and releases the same
  lock. The refusal is covered by the existing lock tests, not by a hand-run step.
- **A browser flow or a deployed stack** is not involved at all: this change has no HTTP
  route, page, cloud resource, service endpoint or production-only account, so there is
  nothing there to exercise or to miss.
