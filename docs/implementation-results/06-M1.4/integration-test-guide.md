# Integration Test Guide — M1.4: Extract the shared workflow preflight into one helper

**Branch:** `06-M1.4`
**Build results:** `docs/implementation-results/06-M1.4/build-results.md` (the configured
`paths.implementation_results_dir`, `docs/implementation-results`, at `<branch>/build-results.md`)
**Task prompt:** `docs/task-prompts/06-M1.4-prompt.md` (the configured `paths.task_prompts_dir`)

---

## 1. What this guide covers

This is a hand-run procedure for exercising the change on branch `06-M1.4`, which replaces the
preflight ladder copy-pasted across the five workflow orchestrators (`aidw prompt`,
`aidw implement`, `aidw review`, `aidw fix`, `aidw approve-followups`) with one pure helper,
`run_preflight` in `aidw/workflows/preflight.py` (design §8, §12.1, §17 Z23(b)). It walks the
repo's own verification tooling, the five `aidw` subcommands' refusal and dry-run surfaces, and
one read-only GitHub-facing preflight; it does **not** cover a browser UI (this toolkit has none)
or an end-to-end real workflow run. Nothing in this document has been executed by the toolkit
when it was written: you run every command yourself, in your own environment. Gates already
recorded in the build results are cited as recorded, not re-observed here.

---

## 2. Scenarios

Each scenario states prerequisites, the exact steps, the expected observable result, the
pass/fail discriminator, and the cost/permission/destructive warning. Run everything from a
scratch location; never edit the `aidt` checkout itself while following them.

### 2.1 Existing repo tooling

#### Scenario T1 — The recorded verification gate

**Prerequisites.** A checkout of `aidt` on branch `06-M1.4` with `uv` installed. Network access
is needed only if the uv cache is cold (`uv sync --frozen` resolves from the lock, but may still
download). No credentials and no git remote access beyond what the checkout already has.

**Command(s) or steps.** From the repository root, in this order:

```bash
uv sync --frozen
uv run --frozen pytest
uv run --frozen aidw doctor
uv run --frozen aidw agents validate --strict
uv run --frozen aidw prompts check
git diff --check
uv build --out-dir "$(mktemp -d)"
```

To exercise the recorded single-use gate instead of re-running the suite directly:

```bash
uv run aidw gate run suite --ignore docs/implementation-results --ignore docs/architecture \
  --ignore docs/tasks --ignore docs/task-prompts -- uv run --frozen pytest
```

**Expected observable result.** Each command exits 0. The build results record, for the same
tree (`8e825b6e5629`) and the same ignore scope:

| Command | Recorded outcome |
|---|---|
| `uv sync --frozen` | `Checked 19 packages in 0.60ms` |
| `uv run --frozen pytest` | `2678 passed in 60.01s` |
| `uv run --frozen aidw doctor` | `25 checks: 0 failed, 2 warning(s)` |
| `uv run --frozen aidw agents validate --strict` | `11 agent config(s): 0 error(s), 0 warning(s)` |
| `uv run --frozen aidw prompts check` | `resolved repo prompts: 0 error(s), 0 warning(s)` |
| `git diff --check` | exit 0, no output |
| `uv build --out-dir <dir>` | `Successfully built aidt-1.6.1.tar.gz` and `aidt-1.6.1-py3-none-any.whl` |

Your run may differ in timing and pass count if the tree has changed; the discriminator is a
zero exit status for every command and a pytest summary with no failures/errors.

**How to tell pass from fail.** Pass: every command exits 0 and the pytest summary reports zero
failed/errored tests. Fail: any non-zero exit, any `failed`/`error` line in pytest, a
`doctor` line reporting a failed check, or a `prompts check`/`agents validate` error count above
zero. A stale `uv.lock` shows up as `uv sync --frozen` failing (that is a real failure, not a
warning to work around).

**Cost, permission or destructive warning.** None: no credentials are used, nothing is
published. `uv sync` and `uv build` write only to `.venv`/the given temp output directory;
`git diff --check` is read-only. The suite takes about a minute and spawns many temporary git
repositories; do not run it on a machine where that is unwelcome.

#### Scenario T2 — The new helper's executable specification

**Prerequisites.** As T1 (`pytest` available through `uv`).

**Command(s) or steps.**

```bash
uv run --frozen pytest tests/test_preflight.py
```

**Expected observable result.** `20 passed` — the build results record 20 collected tests in
this file (`tests/test_preflight.py`, the new helper specification) and record that all of them
ran inside the full-suite invocation above.

**How to tell pass from fail.** Pass: `20 passed` (or the file's current collected count, all
passing) and exit 0. Fail: any failure, an error during collection, or a collected count of zero
(the file would then not be proving the helper at all).

**Cost, permission or destructive warning.** None.

### 2.2 Custom CLI/TUI commands

All scenarios in this section drive the `aidw` CLI (there is no TUI in this toolkit). They use a
global `--repo <path>` option to point at a scratch target repo and `AIDW_STATE_DIR` (the state
directory override the CLI documents) so run state never lands in your real workspace.

#### Scenario C1 — Clean ladder, planned implement run

**Prerequisites.** The `aidt` checkout from T1; a local clone of it at branch `06-M1.4` (the
clone supplies the roadmap entry `M1.4` and `docs/task-prompts/06-M1.4-prompt.md`, which the
implement dry-run resolves). No `gh`, no Pi credentials: the dry-run invokes no stage.

**Command(s) or steps.**

```bash
aidt_root=$(git rev-parse --show-toplevel)   # run this from the aidt checkout
work=$(mktemp -d)
git clone -q --branch 06-M1.4 "$aidt_root" "$work/clone"
AIDW_STATE_DIR="$work/state" uv run aidw --repo "$work/clone" implement 06 M1 M1.4 --dry-run
```

The `06 M1 M1.4` form is the CLI's documented `{phase} {epic} {task}` shape, resolved to the
canonical task-prompt path.

**Expected observable result.** Exit 0; stdout carries `branch: 06-M1.4`,
`prompt: docs/task-prompts/06-M1.4-prompt.md`, one `... [planned] agent=... model=...` line per
planned implement stage, a `gate (planned): approve-implementation-pr` line, and
`dry-run complete; Pi not invoked`. Nothing under `$work/clone` is modified and no run directory
is written (a lock file may appear under `$work/state`).

**How to tell pass from fail.** Pass: exit 0, the planned-stage lines name the registry stages
in order, `dry-run complete; Pi not invoked` is the last stdout line, and `git -C "$work/clone"
status --porcelain` is empty. Fail: exit 2 (a preflight refusal on a config that should be
clean), a traceback, any stage actually invoking Pi, or any change in the clone.

**Cost, permission or destructive warning.** None. The dry-run spends no model calls and writes
no run state or worktree; only a transient lock under `AIDW_STATE_DIR`.

#### Scenario C2 — The same config refusal from all five workflows

**Prerequisites.** A scratch git repository with one deliberately invalid target config. The
invalid key and the refusal behaviour are the ones pinned by
`tests/test_preflight.py::test_a_config_error_refuses_at_the_first_rung` and
`tests/test_implement_workflow_preflight.py::test_a_config_error_refuses_before_a_bad_parallel_group`.

**Command(s) or steps.**

```bash
fx=$(mktemp -d)/repo
mkdir -p "$fx/aidw"
git -C "$(dirname "$fx")" init -q repo
printf 'schema_version: 1\nunexpected_key: true\n' > "$fx/aidw/config.yaml"

export AIDW_STATE_DIR="$(dirname "$fx")/state"
uv run aidw --repo "$fx" prompt 06 M1 M1.4 --dry-run
uv run aidw --repo "$fx" implement 06 M1 M1.4 --dry-run
uv run aidw --repo "$fx" review --pr 1 --dry-run
uv run aidw --repo "$fx" fix --pr 1 --dry-run
uv run aidw --repo "$fx" approve-followups --pr 1 --dry-run
```

**Expected observable result.** Every one of the five commands exits **2**, writes a line
containing `unknown key` to stderr (the exact text the `unknown key` assertion matches), and
invokes no stage, no `gh` call and no Pi call. Nothing is written under `$AIDW_STATE_DIR`
(no run directory), because the config rung refuses before run creation.

**How to tell pass from fail.** Pass: all five exit 2 with the same `unknown key` refusal on
stderr and no run state. Fail: any command exits 0 or 4, a workflow-specific message appears
before the config refusal, a stage is planned/run, or a run directory appears. A differing exit
code for one workflow is a regression in the shared ladder.

**Cost, permission or destructive warning.** None: no credentials, no model calls, no writes.

#### Scenario C3 — Prompt: a stale base still beats a bad agent config

**Prerequisites.** A local bare origin and a control clone with committed fixture files (a valid
config declaring `paths.agent_configs_dir`, and one malformed agent config in that directory), a
second clone to advance the origin, and a git identity available for the fixture commits. This
exercises the split ladder order recorded by
`tests/test_prompt_workflow_preflight.py::test_a_stale_base_refuses_before_a_bad_agent_config`.

**Command(s) or steps.**

```bash
aidt_root=$(git rev-parse --show-toplevel)   # run this from the aidt checkout
f=$(mktemp -d)
git clone -q --bare "$aidt_root" "$f/origin.git"
git clone -q "$f/origin.git" "$f/control"
git -C "$f/control" checkout -q main
git -C "$f/control" config user.name "Guide Runner"
git -C "$f/control" config user.email "guide@example.invalid"

# A valid config plus an agent override that fails load_all.
mkdir -p "$f/control/aidw/agent-configs"
printf 'schema_version: 1\npaths:\n  agent_configs_dir: aidw/agent-configs\n' \
  > "$f/control/aidw/config.yaml"
printf 'id: broken\n' > "$f/control/aidw/agent-configs/broken.yaml"
git -C "$f/control" add -A
git -C "$f/control" commit -qm "preflight fixture"
git -C "$f/control" push -q origin main

# Advance origin/main from a second clone, so the control clone is behind.
git clone -q "$f/origin.git" "$f/pusher"
git -C "$f/pusher" checkout -q main
echo advance > "$f/pusher/advanced.txt"
git -C "$f/pusher" add advanced.txt
git -C "$f/pusher" commit -qm "advance origin"
git -C "$f/pusher" push -q origin main

# Real run (not --dry-run): the freshness check only refuses on a real run.
AIDW_STATE_DIR="$f/state" uv run aidw --repo "$f/control" \
  prompt 06 M1 M1.4 --allow-incomplete-prereqs
```

Then bring the base current and rerun the same command:

```bash
git -C "$f/control" pull -q --ff-only
AIDW_STATE_DIR="$f/state" uv run aidw --repo "$f/control" \
  prompt 06 M1 M1.4 --allow-incomplete-prereqs
```

**Expected observable result.**

- First run: exit **4**, stderr contains
  ``refusing: base branch `main` is behind `origin/main`.`` and does **not** contain
  `missing required field` (the agent-load refusal). No run directory exists under `$f/state`.
- Second run (base now current): exit **2**, stderr contains `broken.yaml` and
  ``missing required field `provider` `` — the agent-load rung now fires because the stale-base
  refusal no longer applies. No run directory exists under `$f/state`.

**How to tell pass from fail.** Pass: the first run is 4 and names the stale base while
suppressing the agent error; the second is 2 and names the agent error. Fail: the first run
reports the agent error (exit 2) or creates a run directory — the ladder's `load_all` remainder
has been hoisted ahead of the base-branch block, which is exactly the reordering this task
forbids. Also fail if the first run never reaches the freshness check (e.g. exit 3 for an
incomplete predecessor without the flag, or a path/spec refusal): fix the fixture, not the code.

**Cost, permission or destructive warning.** None: the origin is a local bare repository, the
fetch is local, and both runs refuse before any branch, worktree, prompt file or run directory is
created. `--allow-incomplete-prereqs` only waves through the roadmap-ordering warning for this
scratch clone; do not use it for real work.

#### Scenario C4 — Prompt: `--max-revisions` reaches the resolved config

**Prerequisites.** The `aidt` checkout on branch `06-M1.4` (its roadmap has the `M1.4` entry and
its `docs/task-prompts/06-M1.4-prompt.md` exists). No Pi and no writes: the `--from` grammar
check runs before any lock or run creation.

**Command(s) or steps.**

```bash
AIDW_STATE_DIR="$(mktemp -d)" uv run aidw prompt 06 M1 M1.4 \
  --from task-review-2 --max-revisions 1 --dry-run
```

**Expected observable result.** Exit **2** with stderr
``unknown stage `task-review-2` for the prompt loop with max_revisions=1: expected `task-prompt`, `task-review-1`, ...``
(the rendered message lists the names valid for that budget). Because the CLI value is 1, the
loop has only `task-review-1`; no run directory appears under the state directory.

**How to tell pass from fail.** Pass: the refusal message says `max_revisions=1` and rejects
`task-review-2`. Fail: the command accepts `task-review-2` and proceeds to plan (the CLI flag was
dropped and the resolved budget fell back to the config/default of 3) — that is precisely the
regression the helper's `overrides=ConfigOverrides(max_revisions=...)` parameter exists to
prevent. Any mutation of tracked files is also a fail.

**Cost, permission or destructive warning.** None: the refusal happens before the base-branch
fetch, the lock and `create_run`; no network and no model calls.

#### Scenario C5 — Fix: `--force-model` filters the independence warning but not the rotation warning

**Prerequisites.** A scratch git repository whose config declares a per-repo agent-config
directory containing three overriding agents (`fixer`, `tester`, `code-reviewer`) that all carry
the same model. `gh` is not needed: the refusal is at the control-root ladder, before the gh/PR
checks. The filter-then-append order is what
`tests/test_fix_workflow_preflight.py` and the `_warnings` hook in `aidw/workflows/fix.py`
implement.

**Command(s) or steps.**

```bash
g=$(mktemp -d)/repo
mkdir -p "$g/aidw/agent-configs"
git -C "$(dirname "$g")" init -q repo
printf 'schema_version: 1\npaths:\n  agent_configs_dir: aidw/agent-configs\n' > "$g/aidw/config.yaml"
for id in fixer tester code-reviewer; do
  printf 'id: %s\ndescription: guide fixture\nprovider: openrouter\nmodel: openrouter/guide/shared\nthinking: low\ntools:\n  - read\n' \
    "$id" > "$g/aidw/agent-configs/$id.yaml"
done

AIDW_STATE_DIR="$(dirname "$g")/state" uv run aidw --repo "$g" \
  fix --pr 7 --strict --force-model --dry-run
```

**Expected observable result.** Exit **2**; stderr contains
``no reviewer model differs from the fixer model`` and does **not** contain
`reviewer != author`. No run directory is created, and no `gh`/PR message appears (the refusal
precedes those checks).

**How to tell pass from fail.** Pass: the rotation warning survives `--force-model` (exit 2,
rotation text present) while the configured independence warning is filtered (its text absent).
Fail: exit 0 or a later gh/PR message means the rotation warning was filtered away (the hook
appended before filtering); a stderr line with `reviewer != author` means `--force-model` did not
filter. Removing `--strict` should let the same fixture proceed past the ladder — use that only
to confirm the diagnostics, not as the pass criterion.

**Cost, permission or destructive warning.** None: dry-run, no model calls, no credentials, no
writes beyond a transient state directory.

#### Scenario C6 — Review: `--force-model` suppresses the independence warning (and proves the E4.6 override reaches `load_all`)

**Prerequisites.** A scratch git repository whose config declares an agent-config directory
containing overriding `task-author` and `task-reviewer` agents with the same model. `--pr` is
required by the command's interface but no real PR is contacted during the strict refusal.

**Command(s) or steps.**

```bash
r=$(mktemp -d)/repo
mkdir -p "$r/aidw/agent-configs"
git -C "$(dirname "$r")" init -q repo
printf 'schema_version: 1\npaths:\n  agent_configs_dir: aidw/agent-configs\n' > "$r/aidw/config.yaml"
printf 'id: task-author\ndescription: guide fixture\nprovider: openrouter\nmodel: openrouter/guide/shared\nthinking: low\ntools:\n  - read\n' \
  > "$r/aidw/agent-configs/task-author.yaml"
printf 'id: task-reviewer\ndescription: guide fixture\nprovider: openrouter\nmodel: openrouter/guide/shared\nthinking: low\ntools:\n  - read\n' \
  > "$r/aidw/agent-configs/task-reviewer.yaml"

AIDW_STATE_DIR="$(dirname "$r")/state" uv run aidw --repo "$r" review --pr 1 --strict --dry-run
AIDW_STATE_DIR="$(dirname "$r")/state" uv run aidw --repo "$r" review --pr 1 --strict --force-model --dry-run
```

**Expected observable result.**

- Without `--force-model`: exit **2**, stderr contains `reviewer != author` (the warning comes
  from the shadowed `task-reviewer`), and no gh/PR message is reached.
- With `--force-model`: the ladder no longer refuses on that warning; `reviewer != author` is
  absent from stderr, and the run moves on to the gh/PR preflight. In `--dry-run` that preflight
  reports the PR-head state (`branch: unknown (`gh` not found)` without an authenticated `gh`, or
  the resolved branch when `gh` can answer) and then plans the R1/R2 stages or exits 4 depending
  on what it can read; that later outcome belongs to the gh/PR checks, not the ladder.

**How to tell pass from fail.** Pass: the strict independence refusal appears only without
`--force-model`, and its text disappears with the flag. In addition, the warning existing at all
proves the helper passed `override_dir=agent_configs_override(...)` into `load_all`: with the
override dropped, the toolkit's distinct `task-reviewer` model would load and neither run would
emit the warning. Fail: exit 0 on the first command (warning lost), the warning still present on
the second (`--force-model` not honoured), or a run directory under the state directory during
the exit-2 run.

**Cost, permission or destructive warning.** Read-only and credential-free in `--dry-run`; the
second run may call `gh pr view` if `gh` is installed and authenticated — a read-only GitHub API
call, no writes, no PR changes.

### 2.3 Browser UI flows

No scenario. No changed file, build-results row or task-prompt statement points at a browser,
web UI, route or rendered screen: the diff is `aidw/workflows/preflight.py` plus the five
orchestrators, their harnesses and pytest modules. There is no browser surface to drive.

### 2.4 External actions

#### Scenario E1 — `review` reaches, and keeps, its gh/PR preflight after the shared ladder

**Prerequisites.** An authenticated `gh` CLI (`gh auth status` succeeds) with read access to a
repository that has a pull request whose base branch is **not** `main`, and a local checkout
whose `origin` is that repository, with the PR's head branch fetched. This is the only scenario
that needs credentials; skip it if you do not have a suitable PR.

**Command(s) or steps.**

```bash
gh auth status
gh pr view <n> --json number,baseRefName,headRefName
s=$(mktemp -d)
AIDW_STATE_DIR="$s" uv run aidw --repo "$(git rev-parse --show-toplevel)" review --pr <n>
```

Use a **real run** (no `--dry-run`): the non-`main` base refusal is only checked on a real run in
`aidw/workflows/review.py`, and it refuses before any stage, worktree write or Pi invocation.

**Expected observable result.** Exit **4** with stderr
``PR #<n> targets `<base>`, not `main`.``, no stage runs, no Pi call, and no run directory under
`s` (the shared ladder passed and the workflow's own gh/PR check then refused). If `gh` is
missing, the equivalent preflight line is `` `gh` was not found on PATH. `` with exit 4 — also
after the ladder.

**How to tell pass from fail.** Pass: exit 4 with the gh/PR refusal message and no run state,
and no config/stage-list/agent refusal in the output. Fail: exit 2 with a config refusal (the
ladder did not pass), any planned or executed stage, a Pi invocation, or a run directory. A PR
that targets `main` is a fail of the fixture, not of the code: pick a non-`main` PR or expect a
different (successful) path that this guide does not cover.

**Cost, permission or destructive warning.** Read-only GitHub access through your `gh` session;
no writes, no comments, no merges, no branch changes. No spend. Do not point this at a
production repository if you are unwilling to have it read PR metadata.

---

## 3. Teardown

Every scenario builds its fixture in a fresh `mktemp -d` directory and writes run state only
under an `AIDW_STATE_DIR` inside that directory. To restore the environment:

1. Delete every fixture root created above (the `mktemp -d` path behind `work`, `fx`, `f`, `g`,
   `r`, `s`): `rm -rf "$work" "$(dirname "$fx")" "$f" "$(dirname "$g")" "$(dirname "$r")" "$s"`.
   This removes the local bare origin, both clones per stale-base scenario, the per-repo config
   and agent-override files, and the state directories with any lock or run directories.
2. Delete the `uv build` output directory: `rm -rf "<the temporary directory you passed to --out-dir>"`.
3. Remove local caches the gate may have created, if you do not want them:
   `rm -rf .pytest_cache` (and any `.venv` change from `uv sync` is normal and need not be
   reverted; `--frozen` does not rewrite `uv.lock`).
4. Confirm the `aidt` checkout is untouched: `git status --porcelain` should report only files
   that were already modified or untracked before you started (this guide, the build results and
   the summary live under the configured `paths.implementation_results_dir`). If a scenario
   modified tracked files, that is a failure of this guide's contract — revert only the fixture
   changes you recognise, never unrelated user work.
5. No branches, worktrees, deployed resources, cloud accounts, environment variables or GitHub
   state are created by these scenarios: every workflow run refuses before branch/worktree
   creation, and every stateful path is a temporary directory. `AIDW_STATE_DIR` was only ever
   set for the lifetime of one command; do not export it globally.

---

## 4. Could not be exercised in this environment

- **A full real workflow run (author, implement, review, fix, approve stages).** Every scenario
  stops at a refusal or a `--dry-run`. A real run invokes a Pi model, costs money and needs Pi
  credentials; `AGENTS.md` also forbids any test from invoking a real Pi model. A developer
  machine with Pi credentials and a spend budget would be needed, and even then the outcome
  depends on model output rather than on this refactor.
- **The success path after `review`/`fix`/`approve-followups`' gh/PR preflight.** Scenario E1
  only reaches the refusal. A real PR on a non-default branch, an authenticated `gh`, and the
  repo's GitHub permissions are needed to let those workflows plan and run their stages; that
  environment is not a normal developer checkout.
- **The lint gate.** The build results record this row as **`unverified`**: "this repo configures
  no linter, formatter or type-checker (`AGENTS.md` "Gates — run exactly these, and only these");
  there is no lint command to run." It stays unverified here; there is no command for this guide
  to exercise, and inventing one would contradict the repo's gate list. A future repo that adds a
  linter would need a gate entry and a CI job before it could be exercised.
- **A cloud-provider (for example AWS) action.** No changed file, build-results row or
  task-prompt statement names one; this change touches only local config resolution, agent
  loading, stage-list validation and stderr/exit-code contracts. Nothing in this guide needs an
  AWS account, role, bucket or ARN, and none is invented.
- **A browser-only flow.** There is no browser UI in this toolkit, so nothing could be exercised
  there.
- **Cross-platform behaviour (Windows/macOS-specific path and git behaviour).** The guide assumes
  a POSIX shell and the host's `git`; path handling in `aidw/target_config.py` and
  `aidw/config.py` is covered by the suite's own platform-independent tests, not by this
  hand-run document on another OS.
- **The delivery stages (record/summary/PR).** They belong to other stages of the run; this guide
  intentionally does not run them, and the build results record that the PR was not yet opened.
