# Integration Test Guide — 07-C4.3: worktree, PR and task-prompt discovery tokens

## 1. What this guide covers

This is a hand-run procedure for the change on branch `07-C4.3`, which registers the five
`builtin` chain tokens (`task_worktree`, `pr_worktree`, `pr_number`, `task_prompt`,
`review_followups`), the frozen `ChainContext`, and the pre-dispatch `requires:`/`on_unmet`
evaluation in `aidw/workflows/chain.py` and `aidw/discovery.py`. It walks the `aidw run <chain>`
CLI surface, the five built-in values and their absent/unresolvable paths, the `--dry-run` plan,
the boolean-precondition rule, and the read-only `gh pr view` boundary. Nothing in this document
has been executed by the toolkit: every command is for a human to run in their own environment.

The changed files touch no repository-tooling command, browser UI or cloud-provider surface, so
this guide has no scenario in those groups. The build results record no `unverified` rows; the
only recorded gaps are that this repository declares no lint or build gate and that per-file test
subsets were not re-run, neither of which this guide claims to exercise.

## 2. Scenarios

### Shared fixture (used by every scenario below)

Run these setup commands once in a shell. They create a disposable §3.2 workspace under a
temporary directory: a bare repo, a `main` control worktree, and a `07-C4.3` task worktree with a
task prompt. The current repository is not modified.

```bash
WS=$(mktemp -d "${TMPDIR:-/tmp}/aidw-c43.XXXXXX")
mkdir -p "$WS/seed"
git -C "$WS/seed" init -q -b main
printf 'seed\n' > "$WS/seed/f.txt"
git -C "$WS/seed" add .
git -C "$WS/seed" commit -qm init
git clone --bare -q "$WS/seed" "$WS/bare.git"
git -C "$WS/bare.git" worktree add -q ../main main
git -C "$WS/main" worktree add -q -b 07-C4.3 "$WS/07-C4.3" main
mkdir -p "$WS/07-C4.3/docs/task-prompts" "$WS/main/aidw"
printf 'prompt body\n' > "$WS/07-C4.3/docs/task-prompts/07-C4.3-prompt.md"

export CONTROL="$WS/main"
export AIDW_STATE_DIR="$WS/state-empty"
export FAKEBIN="$WS/fakebin"
export GH_CALL_LOG="$WS/gh-calls.log"
mkdir -p "$FAKEBIN"
cat > "$FAKEBIN/gh" <<'SH'
#!/bin/sh
echo "gh $*" >> "$GH_CALL_LOG"
if [ "${FAKE_GH_FAIL:-0}" = "1" ]; then
  exit 1
fi
printf '%s\n' "${FAKE_GH_PAYLOAD:-{\"headRefName\":\"07-C4.3\"}}"
SH
chmod +x "$FAKEBIN/gh"
export PATH="$FAKEBIN:$PATH"
```

Write the shared chain config. It declares one chain per scenario so no config rewrite is needed
between CLI scenarios.

```bash
cat > "$CONTROL/aidw/config.yaml" <<'YAML'
schema_version: 2
chains:
  show-tokens:
    inputs:
      phase: {type: string}
      task: {type: string}
    steps:
      - id: prompt-tokens
        workflow: prompt
        args:
          phase: "$input.phase"
          epic: "C4"
          task: "$input.task"
          from_prompt: task_worktree
          require_approval: review_followups
      - id: implement-prompt
        workflow: implement
        args: {task_prompt_path: task_prompt}
      - id: fix-number
        workflow: fix
        args: {pr: pr_number}
      - id: implement-pr-worktree
        workflow: implement
        args: {task_prompt_path: pr_worktree}
  require-worktree:
    inputs:
      phase: {type: string}
      task: {type: string}
    steps:
      - id: implement
        workflow: implement
        requires:
          - {token: task_worktree}
  require-prompt:
    inputs:
      phase: {type: string}
      task: {type: string}
    steps:
      - id: implement
        workflow: implement
        requires:
          - {token: task_prompt}
  require-pr:
    inputs:
      phase: {type: string}
      task: {type: string}
    steps:
      - id: fix
        workflow: fix
        args: {pr: pr_number}
        requires:
          - {token: pr_number}
  end-on-nothing:
    inputs:
      phase: {type: string}
      task: {type: string}
    steps:
      - id: fix
        workflow: fix
        args: {pr: pr_number}
        requires:
          - {token: review_followups, on_unmet: end}
  fail-on-nothing:
    inputs:
      phase: {type: string}
      task: {type: string}
    steps:
      - id: fix
        workflow: fix
        args: {pr: pr_number}
        requires:
          - {token: review_followups, on_unmet: fail}
  no-task-inputs:
    steps:
      - id: implement
        workflow: implement
        requires:
          - {token: task_worktree}
  gh-then-stop:
    inputs:
      phase: {type: string}
      task: {type: string}
      stop: {type: bool}
    steps:
      - id: implement
        workflow: implement
        requires:
          - {token: pr_worktree}
          - {token: "$input.stop"}
YAML
```

A helper that writes run state exactly as an earlier `implement`/`review` run would. It uses
`aidw.discovery.runs_root` and `aidw.state.create_run`, the same state the chain engine reads.
The first argument is the PR number; the second is `true`, `false`, `unmarked` or `absent`.

```bash
cat > "$WS/seed_state.py" <<'PY'
import os
import sys
from pathlib import Path

from aidw import discovery, state
from aidw.paths import TargetRepo, WorkspacePaths

control = Path(os.environ["CONTROL"])
pr_number = int(sys.argv[1])
followups = sys.argv[2]
target = TargetRepo.resolve(control)
workspace = WorkspacePaths.resolve(target)
runs = discovery.runs_root(workspace)

state.create_run(
    runs,
    target.root,
    "implement",
    label="07-C4.3",
    pr={"number": pr_number},
    branch="07-C4.3",
)
if followups != "absent":
    pr_state = {"number": pr_number}
    if followups != "unmarked":
        pr_state["followups_published"] = followups == "true"
    state.create_run(
        runs,
        target.root,
        "review",
        label=f"pr-{pr_number}-{followups}",
        pr=pr_state,
    )
PY
```

---

### 2.1 Custom CLI — `aidw run`

#### CLI-1 — `--list` sees the configured chains and their inputs

1. **Prerequisites.** The shared fixture and its config; no run state, no GitHub credentials.
2. **Command(s) or steps.**
   ```bash
   uv run --frozen aidw --repo "$CONTROL" run --list
   uv run --frozen aidw --repo "$CONTROL" run --list --json
   ```
3. **Expected observable result.** Exit status 0. The text form lists `show-tokens`,
   `require-worktree`, `require-prompt`, `require-pr`, `end-on-nothing`, `fail-on-nothing`,
   `no-task-inputs` and `gh-then-stop` in declaration order, each with its declared inputs; the
   JSON form has the same order under a `chains` key.
4. **How to tell pass from fail.** Pass only when both exit statuses are 0 and the text order
   matches the `chains:` declaration order. A non-zero exit, a re-sorted list, or a chain missing
   from either form is a failure.
5. **Cost, permission or destructive warning.** None. This command reads the temporary config and
   writes no chain record.

#### CLI-2 — `--dry-run` renders absent built-ins `unknown (dry-run)` and writes nothing

1. **Prerequisites.** Shared fixture; a state directory with no `implement`/`review` run for the
   selected task; the fake `gh` from the shared fixture on `PATH`; its call log empty.
2. **Command(s) or steps.**
   ```bash
   export AIDW_STATE_DIR="$WS/state-empty"
   : > "$GH_CALL_LOG"
   uv run --frozen aidw --repo "$CONTROL" run show-tokens \
     --set phase=07 --set task=Z9.9 --dry-run
   ```
3. **Expected observable result.** Exit status 0. Four `chain:  plan` lines print, one per step,
   in declaration order. The `prompt-tokens` line shows `from_prompt=unknown (dry-run)` and
   `require_approval=unknown (dry-run)`; `implement-prompt` shows
   `task_prompt_path=unknown (dry-run)`; `fix-number` shows `pr=unknown (dry-run)`;
   `implement-pr-worktree` shows `task_prompt_path=unknown (dry-run)`. No `gh` line is appended to
   `$GH_CALL_LOG`, and no chain directory appears under `$AIDW_STATE_DIR`.
4. **How to tell pass from fail.** Pass only when all four plan lines print, every absent token
   reads `unknown (dry-run)`, the exit status is 0, and `$GH_CALL_LOG` stays empty. An exit 4, a
   traceback, a truncation after the first unmet token, or any `gh` call is a failure.
5. **Cost, permission or destructive warning.** None. The plan resolves no network token and
   publishes no chain or run state.

#### CLI-3 — `task_worktree` is unmet with the copy-pasteable worktree command

1. **Prerequisites.** Shared fixture; no worktree exists for branch `07-Z9.9`; an empty state
   directory.
2. **Command(s) or steps.**
   ```bash
   export AIDW_STATE_DIR="$WS/state-worktree"
   uv run --frozen aidw --repo "$CONTROL" run require-worktree \
     --set phase=07 --set task=Z9.9
   ```
3. **Expected observable result.** Exit status 4. The line on stderr names the chain `require-worktree`,
   the step `implement`, the token `task_worktree`, says no worktree exists for branch `07-Z9.9`,
   and contains a `git -C ... worktree add -b 07-Z9.9 ... main` command ending in
   `nothing was run`.
4. **How to tell pass from fail.** Pass only when the exit status is 4 and the message contains
   both the branch name and the `git ... worktree add` command. Exit 2, a `KeyError` traceback, or
   a message without the add command is a failure.
5. **Cost, permission or destructive warning.** None. No workflow is dispatched and no worktree is
   created by the toolkit; the printed command is for the operator to run deliberately.

#### CLI-4 — `task_prompt` is read inside the task worktree, never the control worktree

1. **Prerequisites.** Shared fixture; create a second task worktree `07-C4.4` with no prompt, and
   place a same-named decoy prompt only in the control worktree.
2. **Command(s) or steps.**
   ```bash
   git -C "$CONTROL" worktree add -q -b 07-C4.4 "$WS/07-C4.4" main
   mkdir -p "$CONTROL/docs/task-prompts"
   printf 'control decoy\n' > "$CONTROL/docs/task-prompts/07-C4.4-prompt.md"
   export AIDW_STATE_DIR="$WS/state-prompt"
   uv run --frozen aidw --repo "$CONTROL" run require-prompt \
     --set phase=07 --set task=C4.4
   ```
3. **Expected observable result.** Exit status 4. The stderr line names `task_prompt`, the glob
   `docs/task-prompts/07-C4.4*.md`, and the path `$WS/07-C4.4` (the task worktree), not
   `$CONTROL`.
4. **How to tell pass from fail.** Pass only when the exit status is 4 and the reported search
   location is the task worktree despite the decoy existing in the control worktree. A pass that
   resolves the control decoy, exit 2, or a message naming `$CONTROL` is a failure.
5. **Cost, permission or destructive warning.** None beyond creating the temporary worktree and
   decoy, both removed in teardown. No workflow is dispatched.

#### CLI-5 — `pr_number` resolves from run state and is unmet when no PR was recorded

1. **Prerequisites.** Shared fixture; first an empty state directory, then a seeded state directory
   for the same branch. No GitHub credentials and no `gh` call.
2. **Command(s) or steps.**
   ```bash
   export AIDW_STATE_DIR="$WS/state-pr-empty"
   uv run --frozen aidw --repo "$CONTROL" run require-pr \
     --set phase=07 --set task=C4.3

   export AIDW_STATE_DIR="$WS/state-pr-seeded"
   CONTROL="$CONTROL" uv run --frozen python "$WS/seed_state.py" 42 absent
   : > "$GH_CALL_LOG"
   uv run --frozen aidw --repo "$CONTROL" run show-tokens \
     --set phase=07 --set task=C4.3 --dry-run
   ```
3. **Expected observable result.** The first command exits 4, naming `pr_number` and saying no
   `implement` run recorded a PR number for branch `07-C4.3`. The dry-run then exits 0 and its
   `fix-number` plan line shows `pr=42`. `$GH_CALL_LOG` stays empty. The `task_worktree` and
   `task_prompt` tokens resolve to the `$WS/07-C4.3` paths, and `pr_worktree` still reads
   `unknown (dry-run)` because a plan never makes a `gh` call.
4. **How to tell pass from fail.** Pass only when the first run is exit 4 for "no recorded PR" and
   the seeded dry run prints `pr=42` with an empty `gh` log. Exit 0 for the first command, a
   `gh` call, or a different PR number is a failure.
5. **Cost, permission or destructive warning.** None. The helper writes only under the temporary
   `$AIDW_STATE_DIR`; no GitHub query is made.

#### CLI-6 — `review_followups: false` ends at exit 0 or fails at exit 4 by `on_unmet`

1. **Prerequisites.** Shared fixture; a seeded `implement` run with PR 42 and a `review` run that
   recorded `followups_published: false`; fake `gh` on `PATH` with an empty call log.
2. **Command(s) or steps.**
   ```bash
   export AIDW_STATE_DIR="$WS/state-followups"
   CONTROL="$CONTROL" uv run --frozen python "$WS/seed_state.py" 42 false
   : > "$GH_CALL_LOG"

   uv run --frozen aidw --repo "$CONTROL" run end-on-nothing \
     --set phase=07 --set task=C4.3
   uv run --frozen aidw --repo "$CONTROL" run fail-on-nothing \
     --set phase=07 --set task=C4.3
   ```
3. **Expected observable result.** The `end-on-nothing` run exits 0 with a stdout line naming the
   step `fix`, the token `review_followups`, "there is nothing to do" and `on_unmet: end`. The
   `fail-on-nothing` run exits 4 on stderr, naming the step `fix`, the token `review_followups`
   and the `false` reason, ending in `nothing was run`. Neither run appends to `$GH_CALL_LOG`.
4. **How to tell pass from fail.** Pass only when the same recorded `false` produces exit 0 under
   `on_unmet: end` and exit 4 under `on_unmet: fail`, with no workflow dispatch and no `gh` call.
   One code for both, a dispatch, or a `gh` call is a failure.
5. **Cost, permission or destructive warning.** None. The seeded review record is temporary local
   run state; no review workflow runs and no GitHub write occurs.

#### CLI-7 — a chain declaring no `phase`/`task` is unmet, not a `KeyError` or exit 2

1. **Prerequisites.** Shared fixture; empty state directory; the `no-task-inputs` chain declares
   no inputs and requires `task_worktree`.
2. **Command(s) or steps.**
   ```bash
   export AIDW_STATE_DIR="$WS/state-no-inputs"
   uv run --frozen aidw --repo "$CONTROL" run no-task-inputs
   ```
3. **Expected observable result.** Exit status 4. The stderr line names `task_worktree` and says
   the chain declares no `phase`/`task` input, with the reserved-input explanation; it ends with
   `nothing was run`.
4. **How to tell pass from fail.** Pass only when the exit status is 4 and the reason names the
   missing input. Exit 2 from the loader, a `KeyError` traceback, or any talk of an unregistered
   resolver is a failure.
5. **Cost, permission or destructive warning.** None. No workflow is dispatched.

#### CLI-8 — a malformed `repo.branch_pattern` is exit 4, never a load-time exit 2

1. **Prerequisites.** Shared fixture; temporarily replace the shared config with one whose
   top-level `repo.branch_pattern` does not reference both `{phase}` and `{task}`; empty state
   directory.
2. **Command(s) or steps.**
   ```bash
   cp "$CONTROL/aidw/config.yaml" "$WS/config.good"
   cat > "$CONTROL/aidw/config.yaml" <<'YAML'
   schema_version: 2
   repo:
     branch_pattern: "{phase}"
   chains:
     require-worktree:
       inputs:
         phase: {type: string}
         task: {type: string}
       steps:
         - id: implement
           workflow: implement
           requires:
             - {token: task_worktree}
   YAML
   export AIDW_STATE_DIR="$WS/state-bad-pattern"
   uv run --frozen aidw --repo "$CONTROL" run require-worktree \
     --set phase=07 --set task=C4.3
   cp "$WS/config.good" "$CONTROL/aidw/config.yaml"
   ```
3. **Expected observable result.** Exit status 4. The stderr line names `task_worktree` and says
   `repo.branch_pattern` is malformed, requiring both `{phase}` and `{task}`. Restoring the config
   is part of the step.
4. **How to tell pass from fail.** Pass only when the malformed pattern is reported at resolution
   as exit 4. Exit 2, a `KeyError`/`ValueError` traceback, or a chain record created before the
   refusal is a failure.
5. **Cost, permission or destructive warning.** The scenario overwrites the temporary config; the
   final `cp` restores it. Do not run it against a real target repository.

#### CLI-9 — the boolean rule: `false` is unmet, while a non-boolean falsy value is a value

1. **Prerequisites.** Shared fixture; empty state directory. The `gh-then-stop` chain declares a
   `bool` input `stop` and requires it after `pr_worktree`; without a recorded PR the
   `pr_worktree` precondition is unmet first, so use the seeded PR setup from CLI-6 for the
   `pr_worktree`-met path.
2. **Command(s) or steps.**
   ```bash
   export AIDW_STATE_DIR="$WS/state-bool"
   CONTROL="$CONTROL" uv run --frozen python "$WS/seed_state.py" 42 absent
   : > "$GH_CALL_LOG"
   uv run --frozen aidw --repo "$CONTROL" run gh-then-stop \
     --set phase=07 --set task=C4.3 --set stop=false
   ```
3. **Expected observable result.** Exit status 4. The fake `gh` log has exactly one line
   (`gh pr view 42 --json ...`), proving `pr_worktree` was met and made its one call, and the
   error names the unmet precondition `$input.stop` because a `bool` `false` is unmet. The step is
   never dispatched.
4. **How to tell pass from fail.** Pass only when the `gh` log has exactly one line and the exit
   is 4 naming `$input.stop`. An error naming `pr_worktree`, zero `gh` calls, or a dispatch is a
   failure. This also shows `pr_worktree` itself is not treated as unmet when the PR/head/worktree
   all exist.
5. **Cost, permission or destructive warning.** None. The fake `gh` is a local shell script; no
   real GitHub account is contacted and nothing is approved or published.

---

### 2.2 External actions — the read-only `gh pr view` boundary

#### EXT-1 — `pr_worktree` makes exactly one `gh pr view`, and failure/short-circuit are exit 4

1. **Prerequisites.** Shared fixture with the fake `gh` on `PATH`; a seeded `implement` run with
   PR 42 and a local worktree for the fake head branch `07-C4.3`; empty `$GH_CALL_LOG`. For the
   failure variants, the same setup but the fake `gh` is told to fail or to report a head branch
   that has no local worktree.
2. **Command(s) or steps.**
   ```bash
   export AIDW_STATE_DIR="$WS/state-gh"
   CONTROL="$CONTROL" uv run --frozen python "$WS/seed_state.py" 42 absent

   # Success of the gh call; the trailing bool precondition stops before dispatch.
   : > "$GH_CALL_LOG"
   FAKE_GH_FAIL=0 FAKE_GH_PAYLOAD='{"headRefName":"07-C4.3"}' \
     uv run --frozen aidw --repo "$CONTROL" run gh-then-stop \
     --set phase=07 --set task=C4.3 --set stop=false

   # gh failure.
   : > "$GH_CALL_LOG"
   FAKE_GH_FAIL=1 \
     uv run --frozen aidw --repo "$CONTROL" run gh-then-stop \
     --set phase=07 --set task=C4.3 --set stop=false

   # gh reports a head branch with no local worktree.
   : > "$GH_CALL_LOG"
   FAKE_GH_FAIL=0 FAKE_GH_PAYLOAD='{"headRefName":"not-checked-out"}' \
     uv run --frozen aidw --repo "$CONTROL" run gh-then-stop \
     --set phase=07 --set task=C4.3 --set stop=false
   ```
3. **Expected observable result.** Each run exits 4. The first call log has exactly one line and
   the error names `$input.stop` (so `pr_worktree` resolved through exactly one `gh pr view`). The
   second log has exactly one line and the error names `pr_worktree` with "`gh pr view 42` failed".
   The third log has exactly one line and the error names `pr_worktree` with head branch
   `not-checked-out` having no local worktree. No workflow step is dispatched in any run.
4. **How to tell pass from fail.** Pass only when each case makes exactly one fake `gh` call and
   the resulting message distinguishes the three outcomes as above. A second `gh` call, a missing
   call in the success case, exit 0, or a workflow dispatch is a failure.
5. **Cost, permission or destructive warning.** The fake `gh` makes no network call and needs no
   credentials. Against a real `gh`, this boundary is read-only (`gh pr view`) but needs an
   authenticated account with read access to the target repository; do not substitute a write
   command.

---

## 3. Teardown

The shared fixture and every scenario use only the temporary directory and the temporary state
directories. After the scenarios:

```bash
unset CONTROL AIDW_STATE_DIR FAKEBIN GH_CALL_LOG FAKE_GH_FAIL FAKE_GH_PAYLOAD
rm -rf "$WS"
```

`rm -rf "$WS"` is destructive only inside the `mktemp` directory created by this guide; verify
that `$WS` is the temporary path printed by the setup commands before running it. No branch,
commit, worktree registry entry or state file in the current `07-C4.3` checkout is created by
these scenarios. If a step failed before its cleanup `cp`, restore the shared config from
`$WS/config.good` or discard `$WS` entirely. No deployed resource, cloud account or GitHub object
is created, so there is nothing else to delete.

## 4. Could not be exercised in this environment

- **A successful `pr_worktree` against a live GitHub PR.** The guide exercises the `gh` boundary
  with a deterministic fake `gh`, not a real PR. A real success needs an authenticated `gh` with
  read access to the target repository, a recorded `implement` run whose PR number matches a real
  PR, and that PR's head branch checked out in a local worktree. That is a connected GitHub
  environment with repository access; it is not available in the normal developer environment
  used to write this guide.
- **Dispatching a workflow after a met built-in precondition.** The scenarios deliberately stop
  before dispatch with a second unmet precondition. Actually dispatching would invoke Pi, write
  run state and, for `implement`/`review`/`fix`, may push branches or write to GitHub. That needs
  the full toolkit credentials and a disposable remote repository, not a local hand-run fixture.
- **A full configured chain end to end (`implement` → `review` → `fix`).** This guide covers the
  token/precondition layer in isolation because the build results already record the full
  `pytest` suite. A real end-to-end chain needs Pi model access, a GitHub remote, and spend/time;
  it cannot be exercised here.
- **Browser UI, cloud-provider, and hardware surfaces.** The changed files touch none of these,
  so there is no scenario to run and no environment that would change that.
- **The build results record no `unverified` rows.** Their two honest gaps are that this
  repository declares no lint or build gate and that per-file test subsets were not re-run
  separately; this guide does not claim to exercise either.
