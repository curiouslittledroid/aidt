# Integration test guide — 07-C4.2: running configured-chain `workflow` steps

**Branch:** `07-C4.2`
**Change under test:** the chain engine in `aidw/workflows/chain.py` and the configured-chain
branch of `aidw/cli.py`, as recorded in
`docs/implementation-results/07-C4.2/build-results.md`.

## 1. What this guide covers

This is a **hand-run** procedure for exercising `aidw run <chain>` against a configured chain
on branch `07-C4.2`. It walks the CLI surfaces the change actually touches: the real-run
dispatch of `workflow` steps, the `--dry-run` plan, the exit-2 refusals (undispatchable
`gate`/`script` step, legacy-only flag, malformed token) and the exit-4 refusal for a
well-formed token with no resolver, plus the chain record the engine writes. It ends with the
teardown and the parts a developer machine cannot exercise. Nothing in this document has been
executed by the toolkit: no command below was run while writing it, and every expected result
is what the changed code and the build results say should happen, not an observed run.

Commands use the toolkit's documented invocation (`uv run --frozen aidw …`) from the toolkit
root. `$SCRATCH` is a directory you create and own, and `$TOOLKIT` is the root of this
repository; export both before starting:

```bash
export TOOLKIT=/absolute/path/to/aidt          # this repository's root
export SCRATCH=$HOME/aidw-c42-integration
```

A scratch target repository and an isolated state directory are used throughout so the run
leaves nothing behind outside `$SCRATCH`. The state override `AIDW_STATE_DIR` is the one
`aidw/paths.py` documents; the chain record then lives under
`$AIDW_STATE_DIR/<repo-slug>/chains/<chain-run-id>/chain.json` (contract §8).

### 2.0 Preparation shared by the CLI scenarios

```bash
mkdir -p "$SCRATCH/target" "$SCRATCH/state"
cd "$SCRATCH/target"
git init -q
git -c user.name=integration -c user.email=integration@example.invalid \
  commit -q --allow-empty -m "scratch target"
mkdir -p aidw
export AIDW_STATE_DIR="$SCRATCH/state"
```

Every CLI scenario below uses this tree, then writes its own `aidw/config.yaml`. The
configured config is discovered at `<target>/aidw/config.yaml` with `schema_version: 2`
(contract §2.1/§2.2), and `aidw` is always pointed at it with the global `--repo` flag.

## 2. Scenarios

### 2.1 Custom CLI commands — `aidw run <chain>`

#### Scenario A1 — `--dry-run` prints the ordered plan and writes nothing

**Prerequisites.** The §2.0 scratch tree, with `aidw/config.yaml` declaring a two-step chain
and a `path` input whose file exists. Write:

```yaml
schema_version: 2
chains:
  author:
    inputs:
      prompt_file:
        type: path
    steps:
      - id: build
        workflow: implement
        args:
          task_prompt_path: $input.prompt_file
      - id: follow-up
        workflow: review
        args:
          pr: 7
```

and create the input file: `touch "$SCRATCH/target/task.md"`.

**Commands.**

```bash
cd "$TOOLKIT"
uv run --frozen aidw --repo "$SCRATCH/target" run author \
  --set prompt_file=task.md --dry-run
```

**Expected observable result.** Exit status `0`. Two `chain:  plan` lines on stdout, in
declaration order, from the `MESSAGES["plan"]` table in `aidw/workflows/chain.py`:
`build`/`workflow`/`implement` first (showing the resolved absolute path of `task.md`), then
`follow-up`/`workflow`/`review` (showing the literal `pr=7`). No `chains` directory is created under
`$AIDW_STATE_DIR`, and no run directory appears under `$AIDW_STATE_DIR/*/runs`.

**How to tell pass from fail.** Pass is: exit `0`, exactly two plan lines in that order, and
`find "$AIDW_STATE_DIR" -name chain.json` prints nothing afterwards. A refusal, a third
line, reversed order, an unresolved literal `$input.prompt_file` in the plan, or any
`chain.json` is a fail.

**Cost, permission or destructive warning.** None — `--dry-run` spawns no workflow and writes
no record (contract §11).

#### Scenario A2 — a legacy-only flag beside a configured chain is refused at exit 2

**Prerequisites.** The §2.0 scratch tree with the A1 config and `task.md`. No chain record may
exist yet in `$AIDW_STATE_DIR` (run this scenario before A4/A5 if reusing the tree).

**Commands.**

```bash
cd "$TOOLKIT"
uv run --frozen aidw --repo "$SCRATCH/target" run author \
  --set prompt_file=task.md --deny-gates approve-followups

uv run --frozen aidw --repo "$SCRATCH/target" run author \
  --set prompt_file=task.md --yes
```

**Expected observable result.** Both invocations exit `2`. Each prints one stderr line
(the `legacy_flag` message) naming the flag(s) passed, saying the chain is a configured chain,
that gate authority comes from its declared `gates:` policy and inputs from `--set` only, and
ending `nothing was run`. No `chain.json` is created. Repeating with the default value
(`--max-iterations 10`) instead of a non-default one is **not** refused — that invocation
reaches the engine.

**How to tell pass from fail.** Pass is: each non-default flag yields exit `2`, the flag name
appears in stderr, and `find "$AIDW_STATE_DIR" -name chain.json` stays empty. An exit `0`, a
dispatch, a missing record refusal, or a refusal that omits the flag name is a fail. Passing
`--max-iterations 10` and seeing the chain attempt to run (rather than the exit-2 refusal) is
also a pass signal for the "defaults are tolerated" half.

**Cost, permission or destructive warning.** None for the refusals. The tolerated-default
variant reaches the engine and may start a real workflow — see the cost warning in B1.

#### Scenario A3 — a `gate` (or `script`) step is refused at exit 2, with no record

**Prerequisites.** The §2.0 scratch tree, with `aidw/config.yaml` declaring only a `gate`
step:

```yaml
schema_version: 2
chains:
  guarded:
    steps:
      - id: checkpoint
        gate: merge-check
```

(Use `- id: setup` / `script: {run: ["true"], cwd: control_worktree}` for the `script`
variant; the step keys are `aidw/chain_registry.py`'s `STEP_KEYS`/`SCRIPT_KEYS`.)

**Commands.**

```bash
cd "$TOOLKIT"
uv run --frozen aidw --repo "$SCRATCH/target" run guarded
```

**Expected observable result.** Exit status `2`. One stderr line (the `unsupported` message)
naming the chain, the step id `checkpoint`, the type `gate`, and the owning task `07-C5.1`
(`07-C5.2` for the `script` variant), ending `nothing was run`. No chain record and no
`chains` directory exists — not even a partially run prefix.

**How to tell pass from fail.** Pass is: exit `2`, the step id/type/owner all appear, and
`find "$AIDW_STATE_DIR" -name chain.json` is empty. An exit `0`, a skipped-and-recorded step,
exit `4`, or any record is a fail. Note that `--dry-run` on this same chain refuses the same
way: the refusal is checked before the plan is printed.

**Cost, permission or destructive warning.** None — the step is never dispatched.

#### Scenario A4 — a well-formed built-in token is exit 4, distinct from exit 2

**Prerequisites.** The §2.0 scratch tree, with `aidw/config.yaml` declaring a `review` step
whose `pr:` argument is the built-in `pr_number` (a declared built-in per contract §5.4):

```yaml
schema_version: 2
chains:
  tokenised:
    steps:
      - id: review-it
        workflow: review
        args:
          pr: pr_number
```

`pr_number` is well-formed, so the loader accepts the chain; this build registers no
`builtin` resolver (C4.3 lands it), which is exactly the exit-4 case.

**Commands.**

```bash
cd "$TOOLKIT"
uv run --frozen aidw --repo "$SCRATCH/target" run tokenised
```

**Expected observable result.** Exit status `4`. One stderr line (the `token` message) naming
the chain, the step `review-it`, the token `pr_number`, and the reason that no `builtin`
resolver is registered in this build / those tokens land with `07-C4.3`, ending `nothing was
run`. The chain record **does** exist (it is created before the first step), with the
`review-it` row still `planned` and no exit code. Running the same chain with `--dry-run`
instead exits `0` and prints `unknown (dry-run)` for that argument.

**How to tell pass from fail.** Pass is: real run exits `4` (not `2`), the token and owner
appear in stderr, and the record's row status is `planned` with a null exit code. A dry run
exits `0` and renders `unknown (dry-run)`. Exit `2`, a `failed` row, or a dispatch is a fail.

**How to distinguish this from a malformed token (exit 2).** Add a second chain whose
`implement` step declares a literal with a token embedded, e.g.
`args: {task_prompt_path: "docs/$input.prompt_file"}`, and run it: that invocation must exit
`2` from the loader and create no record. Exit `2` therefore means "the
definition is malformed"; exit `4` means "the definition is fine, the value is absent".

**Cost, permission or destructive warning.** None — the step is refused before dispatch; the
record write under `$AIDW_STATE_DIR` is the only side effect.

#### Scenario A5 — a real run creates the chain record; a failing step's code is returned unchanged

**Prerequisites.** The §2.0 scratch tree with **no** roadmap read-paths (`docs/tasks/`,
`docs/task-prompts/`, `docs/implementation-results/TEMPLATE.md`) and `aidw/config.yaml`
declaring:

```yaml
schema_version: 2
chains:
  two-step:
    inputs:
      phase:
        type: string
      epic:
        type: string
      task:
        type: string
    steps:
      - id: author-prompt
        workflow: prompt
        args:
          phase: $input.phase
          epic: $input.epic
          task: $input.task
      - id: build
        workflow: implement
```

The `prompt` workflow's shared preflight refuses at **exit 2** when a resolved `paths:`
read-path is absent, before any model call — this is the cheap, deterministic failing step
for this scenario. If you deliberately create those read-paths instead, the step can proceed
and call the model; that is the (paid) variant described in B1, not this one.

**Commands.**

```bash
cd "$TOOLKIT"
uv run --frozen aidw --repo "$SCRATCH/target" run two-step \
  --set phase=99 --set epic=Z9 --set task=Z9.9
echo "chain exit: $?"

find "$AIDW_STATE_DIR" -name chain.json -print -exec cat {} \;
```

**Expected observable result.** The process exits with a non-zero code — the first step's own
code, returned unchanged (for the missing-read-path preflight, `2`). stderr carries that
workflow's preflight refusal. Exactly one `chain.json` exists under
`$AIDW_STATE_DIR/<repo-slug>/chains/<chain-run-id>/`; its `author-prompt` row is `failed`
with the same `exit_code` as the process exit code, its resolved `args` are recorded, and the
later `build` row is still `planned` with no exit code and no `run_id`. No second step line
(`build  (implement)  succeeded`) is printed.

**How to tell pass from fail.** Pass is: process exit code == the failed row's `exit_code`,
the later row is `planned` and never ran, and only one step was attempted. A rewritten exit
code (e.g. always `1`), a second dispatched step, a `succeeded` row for a failing step, or a
chain exit of `0` is a fail. If the run succeeds because you supplied the read-paths, this
scenario proves nothing about stop-on-nonzero — use a task id that does not exist instead and
expect a non-zero exit with the same record shape.

**Cost, permission or destructive warning.** The missing-read-path variant makes no model
call. If the preflight does not stop it (because you created the read-paths, or the task id
resolves), the `prompt` workflow will start a real agent run: **model spend and possible
branch/worktree creation** follow. See B1's warnings.

### 2.2 External actions — a real `workflow` step via the Pi model provider

#### Scenario B1 — one real `prompt` step runs through the engine and records its run id

**Prerequisites.**
- Pi installed and a model provider configured for the agent configs the `prompt` workflow
  uses (this is a paid, credentialed action).
- A target **clone** (not the bare `git init` tree) with an `origin` remote and a base
  branch, because the `prompt` workflow's preflight fetches the base branch.
- The read-paths the shared preflight validates: `docs/tasks/` with a roadmap containing the
  task you name, `docs/task-prompts/`, `docs/implementation-results/`, and
  `docs/implementation-results/TEMPLATE.md`; a clean working tree.
- `aidw/config.yaml` declaring the chain:

```yaml
schema_version: 2
chains:
  author:
    inputs:
      phase:
        type: string
      epic:
        type: string
      task:
        type: string
    steps:
      - id: author-prompt
        workflow: prompt
        args:
          phase: $input.phase
          epic: $input.epic
          task: $input.task
```

- `AIDW_STATE_DIR` pointing at a scratch state directory, so the record is easy to find and
  remove.

**Commands.**

```bash
cd "$TOOLKIT"
uv run --frozen aidw --repo /path/to/your/clone run author \
  --set phase=<phase> --set epic=<EPIC> --set task=<TASK>
echo "chain exit: $?"

find "$AIDW_STATE_DIR" -name chain.json -print -exec cat {} \;
```

Use the phase/epic/task identifiers your roadmap actually declares in the fixture you chose;
the three `--set` values are the only input channel (contract §4.1).

**Expected observable result.** On success: exit `0`, one stdout line
`chain:  author-prompt  (prompt)  succeeded`, and a `chain.json` with the resolved inputs and
one `succeeded` row carrying `exit_code: 0`, the resolved `args`, and a **non-null `run_id`**.
A matching run directory/`state.json` appears under the state root's `runs/` tree.

**How to tell pass from fail.** Pass is: exit `0`, the step line names the id and `prompt`, the
row is `succeeded` with `exit_code: 0`, and `run_id` is not null and can be found in the
`runs/` tree. A null `run_id` on a real success, a row left `running`, or a chain exit that
differs from the row's exit code is a fail. If the workflow refuses (preflight, blocked,
gate), the chain must instead exit with that step's code and record the row `failed` with
the same code — that is still a pass of the engine contract, not a pass of the workflow.

**Cost, permission or destructive warning.** **This scenario spends model tokens** and needs
provider credentials; a full `prompt` run is multi-stage. It can also create/commit on a task
branch and a git worktree. Use a disposable clone, never a repository with uncommitted work.
See §3 for what to remove.

#### Scenario B2 — strict ordering and stop-on-nonzero with a real dispatch

**Prerequisites.** The A5 scratch tree (or the B1 clone) with a two-step chain, first a
`prompt` step that you know will refuse at preflight, second an `implement` step:

```yaml
schema_version: 2
chains:
  two-step:
    inputs:
      phase:
        type: string
      epic:
        type: string
      task:
        type: string
    steps:
      - id: author-prompt
        workflow: prompt
        args:
          phase: $input.phase
          epic: $input.epic
          task: $input.task
      - id: build
        workflow: implement
```

**Commands.**

```bash
cd "$TOOLKIT"
uv run --frozen aidw --repo "$SCRATCH/target" run two-step \
  --set phase=99 --set epic=Z9 --set task=Z9.9
echo "chain exit: $?"

find "$AIDW_STATE_DIR" -name chain.json -print -exec cat {} \;
```

The phase/epic/task deliberately name a task the roadmap does not declare, so the first step
fails before the second is reached.

**Expected observable result.** Exit with the first step's non-zero code. stderr carries the
first workflow's refusal; no `build  (implement)  succeeded` line is printed. The record has
`author-prompt` `failed` with that exit code and `build` still `planned` with no exit code
and no `run_id`. At most one workflow run was produced.

**How to tell pass from fail.** Pass is: the chain's process exit code equals the failed
row's `exit_code`, the second row is `planned`, and no second dispatch happened. A second
step line, a `succeeded`/`failed` second row, a rewritten exit code, or continued execution
after the first failure is a fail.

**Cost, permission or destructive warning.** Intended to stop at preflight with no model call.
If the identifiers unexpectedly resolve and the first step proceeds, **model spend and
branch/worktree creation** follow — stop it and clean up per §3.

## 3. Teardown

1. Stop any workflow still running, then release the state you created:
   `rm -rf "$SCRATCH"` (this removes the scratch target, its `aidw/config.yaml`, and the
   isolated state directory including every `chains/<id>/chain.json` and `runs/` entry).
2. If you used your own clone for B1/B2, remove what the workflow created there:
   check `git -C <clone> branch --list`, `git -C <clone> worktree list`, and
   `git -C <clone> status`; delete only the branches/worktrees the test run created and
   discard the test commits. Do not touch branches or changes that predate the scenario.
3. Unset the environment you exported: `unset AIDW_STATE_DIR SCRATCH TOOLKIT`.
4. No deployed stack, cloud resource, bucket, database or browser session is created by any
   scenario in this guide, so there is nothing else to delete. The `gate`/`script`/token
   refusals write nothing at all; the dry run writes nothing at all.

## 4. Could not be exercised in this environment

- **The successful real `prompt` step (B1) needs a paid model provider and credentials.**
  A normal developer machine without a configured Pi model cannot run it; use a machine with
  provider credentials and accept the model spend, or leave B1 unverified.
- **GitHub-facing workflows (`review`, `approve`, `fix`) are not covered by a hand scenario.**
  They need an authenticated `gh`, a real pull request and network access. The build results
  verify their dispatch shape with fakes, not with a live PR; the guide cannot confirm a live
  PR flow.
- **No browser UI and no cloud/AWS surface is touched by this change**, so those groups have
  no scenarios. There is no deployed stack, bucket, role or environment variable of that kind
  to exercise or tear down.
- **The no-worktree-lock property and strict serial dispatch** (design §8.6) are not
  observable by hand beyond `ps`/timing; the build results record them as covered by
  `tests/test_chain_workflow.py`, and this guide carries them as verified only there.
- **`uv build` is `unverified` in the build results**: the repo's gate list names no build
  command and the package has no build step. This guide therefore has no build scenario and
  does not claim one was run.
- **The `run_id` observation seam** (snapshotting `state.list_runs` before dispatch) is only
  observable through the non-null `run_id` in the record; a hand run cannot distinguish it
  from a read-back, so its correctness rests on the recorded test row, not on this guide.
