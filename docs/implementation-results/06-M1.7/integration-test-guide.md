# Integration Test Guide — M1.7: Decompose `implement.run` into named phases

## What this guide covers

This is a **hand-run** procedure for confirming that the M1.7 refactor of
`aidw/workflows/implement.py` — the 72-line `run` driver over named `_phase_*` functions, the
hoisted helpers, the `_Stop`/frozen-result types and the unchanged module-global monkeypatch
seam — still behaves exactly as the pre-refactor orchestrator did, on branch `06-M1.7`. It walks
three surfaces the diff actually touches: the repo's own pytest tooling (the new structural
shape test and the behaviour-preservation modules under `tests/test_implement_workflow_*.py`),
the `aidw implement` command's observable contract (dry-run plan, preflight refusals, serial and
`--parallel` dispatch, the I7 roadmap tick, I6 and the post-PR stages, `runs show`), and the
whole-repo gate that records the suite. Nothing in this document has been executed by the
toolkit: the build results at `docs/implementation-results/06-M1.7/build-results.md` record what
was already verified, and every command below is yours to run in your own environment.

## Scenarios

### A. Repository tooling

#### A1. Structural shape test — the driver and phase contract

**Prerequisites:** The branch `06-M1.7` checked out with its worktree content present
(`aidw/workflows/implement.py`, `tests/test_implement_workflow_phases.py`); a working `uv` with
the frozen environment already synced; no credential or service of any kind.

**Command(s) or steps:**

```bash
uv run --frozen pytest tests/test_implement_workflow_phases.py -q
```

**Expected observable result:** pytest reports 9 passed (the count the build results recorded for
this module) and exits 0. No test may touch a real Pi model or a real run directory.

**How to tell pass from fail:** A non-zero exit, any failed/errored test, or a different collected
count than 9 is a fail. A pass must also mean the module that parses `implement.py` with `ast`
found the driver signature, every `_phase_*` function with its docstring and line budget, the
frozen result dataclasses plus `_Stop`, and `run_stage`/`load_all` present in the module globals —
if any of those broke, the failure names the assertion.

**Cost, permission or destructive warning:** none — this runs no model, no network write and
creates no run state.

#### A2. Behaviour preservation — the split workflow modules

**Prerequisites:** As A1; the 11 `tests/test_implement_workflow_*.py` modules present and
unmodified.

**Command(s) or steps:**

```bash
uv run --frozen pytest tests/test_implement_workflow_*.py -q
```

**Expected observable result:** 143 passed (the count recorded in the build results for these 11
modules) and exit 0. These modules monkeypatch `run_stage`, `load_all`, `decide`,
`change_set_paths` and `_confirm_resume` on `aidw.workflows.implement`; if a phase called any of
them qualified or through an alias, the suite would attempt a real stage or read real config and
fail.

**How to tell pass from fail:** Any failure or error is a fail, and so is a collected count well
below 143. The discriminating detail is *where* a failure lands: a shape-only break is A1, while a
failure here means sequencing, `--from`/resume, `when=` withholding, the tick postcondition, the
PR/post-PR positions or lock release changed behaviour.

**Cost, permission or destructive warning:** none — the tests use temporary git repositories and
fake the Pi argv; no model is invoked.

#### A3. The whole-repo gate that the record stage cites

**Prerequisites:** A1/A2 pass. The four document write-targets of this repo are the resolved
`paths.implementation_results_dir`, `paths.architecture_dir`, `paths.roadmap_dir` and
`paths.task_prompts_dir`; the values below are the ones `build-results.md` recorded for this repo
(`docs/implementation-results`, `docs/architecture`, `docs/tasks`, `docs/task-prompts`). Confirm
them for your own target with `uv run aidw config show` rather than retyping another repo's
defaults.

**Command(s) or steps:**

```bash
uv run aidw gate run suite --ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts -- uv run --frozen pytest
```

**Expected observable result:** Either a fresh full-suite result (`2702 passed` and a `suite` gate
outcome recorded against the tree's identity), or `reused: gate 'suite' passed …` when this exact
tree content already has a passing `suite` outcome under the same declared scope. Both are the
tool's documented behaviour; exit 0 in either case.

**How to tell pass from fail:** A failing summary, a non-zero exit, or a gate outcome recorded as
`failed` is a fail. If the tool *re-runs* rather than citing, that is not a failure — but check
that the `--ignore` list is exactly the four configured write-targets; a narrower list would make
the gate re-buy the suite for document-only changes.

**Cost, permission or destructive warning:** the suite spawns roughly 300 temporary git
repositories and takes about a minute of CPU; it writes a gate outcome into the run's
`state.json`. It does not touch GitHub, the network or any paid service.

### B. Custom CLI commands

#### B1. `aidw implement --dry-run` — plan output, and no run created

**Prerequisites:** The repo checked out on `06-M1.7`; this repo declares no `aidw/config.yaml`, so
the defaults apply and `paths.task_prompts_dir` resolves to `docs/task-prompts` with the task
prompt `docs/task-prompts/06-M1.7-prompt.md` present. No Pi credentials are needed — a dry run
plans and invokes nothing. Note the current run list first.

**Command(s) or steps:**

```bash
uv run aidw runs list
uv run aidw implement docs/task-prompts/06-M1.7-prompt.md --dry-run
uv run aidw runs list
```

**Expected observable result:** The dry run prints a `worktree (planned): …` line (either the
located worktree, or the planned one plus a `branch-setup (planned): …` line when the worktree
does not exist), then `branch: 06-M1.7` and `prompt: docs/task-prompts/06-M1.7-prompt.md`, then
one planned line per stage in the form
`<id> <name> [<status>] (planned) agent=<agent> model=<model>`, then
`gate (planned): approve-implementation-pr`, then `dry-run complete; Pi not invoked`. Exit 0. The
two `runs list` outputs are identical, and no `run:` line appears in the dry-run output.

**How to tell pass from fail:** Pass requires all four: exit 0, the closing
`dry-run complete; Pi not invoked` line, a `gate (planned)` line, and an unchanged `runs list`.
A new run id appearing, a printed `run:` line, or a missing planned stage line (the default chain
plans nine stages: I1, I2, I3, I4, I5, I8, I9, I7, I6) is a fail.

**Cost, permission or destructive warning:** none — the workflow acquires and releases the
per-worktree lock but writes no run directory, no `state.json` and no `run.log` by contract
(W1.2/Z14).

#### B2. Preflight refusal — an unknown `--from` stage

**Prerequisites:** As B1. Choose a stage name that does not exist, for example `not-a-stage`.

**Command(s) or steps:**

```bash
uv run aidw implement docs/task-prompts/06-M1.7-prompt.md --from not-a-stage --dry-run
echo "exit: $?"
uv run aidw runs list
```

**Expected observable result:** One stderr line in the form
``unknown stage `not-a-stage` (expected one of <stage names>)``, exit status 2, and an unchanged
`runs list` — the `--from` check runs before any run directory or worktree side effect.

**How to tell pass from fail:** Pass is exactly exit 2 with that stderr message and no new run.
Exit 0, a created run, or a traceback is a fail — the refactor moved this check into
`_phase_preflight`, so a dropped argument or a reordered guard shows up here first.

**Cost, permission or destructive warning:** none.

#### B3. A real serial run — every phase end to end

**Prerequisites:** A target repo whose `aidw/config.yaml` (if any) resolves; the branch `06-M1.7`
worktree already created by `aidw prompt` (a missing worktree is a refusal, not this scenario);
Pi installed and authenticated with the model the agent configs name; the roadmap file
`docs/tasks/06 - Orchestrator decomposition.md` present with its `M1.7` entry in the state you
expect; a GitHub remote you are willing to have I6 open a pull request against.

**Command(s) or steps:**

```bash
uv run aidw implement docs/task-prompts/06-M1.7-prompt.md
```

Run it once, without `--yes`, so each gate prompt is shown; `--yes` (approve all gates) is the
documented shortcut if you want the gate auto-approved. For the parallel dispatch variant, run the
same command with `--parallel` added — see B4.

**Expected observable result:** A `run: <run_id>` line, then each stage's block in the §8.2 order
(I1, I2, I3, I4, I5, I8, I9, I7, gate `approve-implementation-pr`, I6, then any repo-added
post-PR stage). Exit 0 with `SUCCEEDED` at the end. For I7 the roadmap file gains exactly one
change: the `M1.7` line `- [ ]` → `- [x]`, and `run.log` in the run directory carries
``roadmap M1.7: flipped `[ ]` -> `[x]` `` (or ``already `[x]`, file unchanged`` if the entry was
already ticked). I7 must be recorded `skipped` with a reason rather than run, whenever the run's
own recorded gate evidence for the ticked tree is red or absent; a withheld tick leaves the
roadmap byte-identical and does **not** change the run's exit status.

**How to tell pass from fail:** Pass is exit 0 **and** the roadmap postcondition: `git diff --
"docs/tasks/06 - Orchestrator decomposition.md"` shows only the one checkbox flip (or no change
for a withheld/already-ticked entry). A second-stage hexdump-visible neighbour edit, a reflow, a
`roadmap tick postcondition not met` error, a resume hint on a failure you did not expect, or exit
1/3 instead of 0 is a fail. Verify the recorded shape with `uv run aidw runs show <run_id>`: stage
statuses, agents and models, and the gate outcomes must all be present.

**Cost, permission or destructive warning:** this is the expensive scenario. It invokes a real Pi
model for every executed stage (token spend, bounded by the agent configs' timeouts), it writes a
pull request through I6 to the configured GitHub repository, it edits the roadmap file, and it
leaves a worktree lock only while running. Do not run it on a repository you are unwilling to
have a PR opened against, and note that a withheld tick is deliberately **not** an error you
should "fix" by hand-editing the roadmap.

#### B4. `--parallel` group dispatch

**Prerequisites:** As B3. The effective `parallel_groups` must validate: the config default pair
is `I2 test` and `I4 update-architecture`, which touch disjoint trees; a repo-declared group is
refused with exit 2 if a member is unknown or ordered against another member.

**Command(s) or steps:**

```bash
uv run aidw implement docs/task-prompts/06-M1.7-prompt.md --parallel
```

**Expected observable result:** The same overall order as B3, except the members of each group run
concurrently at the position of the group's earliest member; their stage blocks and `run.log`
lines may interleave. Exit 0 on success. If one member fails, the run records the **earliest
failed member by plan order** in `state.resume.next_stage`, prints
`stage <name> failed: <error>` on stderr, and exits 1 after the remaining members finish.

**How to tell pass from fail:** Pass is exit 0 with every stage recorded exactly once (no member
appearing twice, none missing) and no group member run out of its group position. A reordering that
moves a non-member, a member recorded twice, or a resume hint naming a later member than the
earliest failure is a fail.

**Cost, permission or destructive warning:** As B3 (real model spend, a GitHub PR, a roadmap
edit), plus the concurrency note: two agents write into the same worktree at once, which is only
safe for the disjoint groups the config declares.

#### B5. Inspecting a completed run's recorded contract

**Prerequisites:** A completed run id from B3 or B4 (or an earlier recorded run for this branch).
`aidw runs show` is read-only; the run directory lives under the workspace state root (the
`AIDW_STATE_DIR` override when set, else `<workspace_root>/.aidw/state/<repo_slug>`), in
`runs/<run_id>/`.

**Command(s) or steps:**

```bash
uv run aidw runs show <run_id>
```

Then, only if you need the tick or skip reason that `runs show` does not print, read
`<state root>/runs/<run_id>/state.json` and `run.log` as files.

**Expected observable result:** A `run:`, `workflow: implement`, `status:` and `branch:` block,
one `stage <name>: <status> (<agent>, <model>)` line per stage including `update-roadmap`, and one
`gate <name>: <decision> (<mechanism>)` line per gate plus the recorded gate outcomes. A withheld
tick appears as stage `update-roadmap` with status `skipped`, no `error`, and its reason in the
run state; a settled tick appears as `succeeded` with `tick: flipped` or `tick: already`.

**How to tell pass from fail:** Pass means every stage the run claims to have executed has a
recorded status and agent/model, the gate outcomes exist, and no stage is `succeeded` while
`run.log` contradicts it (a failed tick postcondition, a gate recorded `failed`). A stage missing
from the record, a `skipped` tick with an empty reason, or a `skipped` tick whose roadmap file did
change is a fail.

**Cost, permission or destructive warning:** none — `runs show` is a read command and leaves
`state.json` untouched; reading the files directly is also read-only.

### C. Browser UI flows

No scenario belongs here. Nothing in the diff (`aidw/workflows/implement.py`,
`tests/test_implement_workflow_phases.py`, `docs/task-prompts/06-M1.7-prompt.md`), in the build
results, or in the task prompt names a browser surface: this change is an internal decomposition
of an orchestration function with no HTTP route, page or rendered screen.

### D. External actions such as cloud-provider (for example AWS) commands

No scenario belongs here. The change invokes no cloud-provider CLI, no AWS API, no bucket, role
or ARN, and neither the changed files, the build results nor the task prompt name one. The only
external write the execute path can reach is the GitHub pull request that the unchanged I6 stage
owns; that write is covered, with its warning, by scenario B3/B4.

## Teardown

- **B3/B4 leave a real PR and a real roadmap edit.** If you ran them against a scratch repository,
  close the pull request the I6 stage opened and revert or discard the branch; if you ran them
  against a shared repository, do **not** merge the PR and do not hand-edit the roadmap — leave
  the recorded tick exactly as the workflow wrote it, and let the delivery stage decide. Deleting
  the branch or the PR is outside this guide.
- **Worktrees and branches:** the scenarios never create a worktree (B1's dry run only plans one,
  and B3/B4 require one to exist already). If you created a scratch worktree for B3/B4, remove it
  with `git worktree remove <path>` once the run is finished and the PR is closed, and delete the
  scratch branch you created for it.
- **Run state:** every real run (B3/B4) writes a directory under the workspace state root. Remove
  the run directories you created with `rm -rf "<state root>/runs/<run_id>"` — that path is the
  machine-local `runs/` tree, which is never committed. A1/A2/A3 and B1/B2 create no run of their
  own (`aidw gate run` writes a gate outcome into the run it is told about).
- **Environment variables:** none of the scenarios require a variable beyond the ones your
  existing `aidw`/Pi setup already uses. If you exported `AIDW_STATE_DIR` or `AIDW_REPO` for the
  session, unset them and confirm `uv run aidw config show` resolves the paths you expect again.
- **Local files:** B3/B4 may leave uncommitted edits in the worktree (the roadmap tick and the
  stage artifacts are I6's to commit). Do not `git checkout --` them away while a run is
  unfinished; once finished, reconcile them with the PR as you would any delivery.
- Scenarios A1, A2, A3, B1, B2 and B5 create nothing that needs undoing.

## Could not be exercised in this environment

- **The `lint` row is `unverified`** in `docs/implementation-results/06-M1.7/build-results.md`:
  this repo configures no linter, formatter or type-checker (`AGENTS.md` "Gates — run exactly
  these, and only these"), so there is no lint command to hand-run and no result to confirm. It
  stays unverified here for the same reason.
- **A real (non-dry-run) `aidw implement` end-to-end run** — scenarios B3, B4 and B5's
  prerequisites — cannot be exercised by writing this guide: it needs an authenticated Pi with
  the configured models, spends real model money, and writes a pull request to a GitHub
  repository you control. A normal developer machine with those credentials can run it; a
  sandboxed or offline environment cannot.
- **The roadmap-tick postcondition against red gate evidence** is only observable by arranging the
  ticked tree's recorded `gate_outcomes` to be red or absent (a real run whose gate failed), which
  this guide does not stage. It is exercised here only by reading a run's record after the fact
  (B5); the underlying rule is covered by the test modules in A2, not by a hand-run command.
- **A deployed stack or production-only account** is not involved at all: this change has no
  deployed surface, no cloud resource and no service endpoint, so there is nothing there to
  exercise. No browser flow exists to miss for the same reason.
- **`--parallel` failure ordering** was not run by hand while writing this guide (it would require
  forcing a member stage to fail in a paid run); B4 states the expected record so you can check it
  if you induce such a failure deliberately, but the observed evidence in
  `build-results.md` comes from the test suite, not from a hand run.
