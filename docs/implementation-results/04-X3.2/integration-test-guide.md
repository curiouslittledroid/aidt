# Integration Test Guide — 04-X3.2: `--help` must not admit the argument shapes that are rejected

Branch: `04-X3.2`. Evidence: `docs/implementation-results/04-X3.2/build-results.md` (read, never
re-run by this guide).

## 1. What this guide covers

This is a **hand-run** procedure for the change on `04-X3.2`, which closes five operator-visible
mismatches between what `aidw`'s help text implies and what its CLI actually does: the missing
"Global options" footnote and the bare "No such option" on a misplaced global flag; `implement`'s
rejection of the `{phase} {epic} {task}` id form its siblings accept; `--from-prompt` resolving
against the control root instead of the task worktree; `exec --dry-run` claiming `[succeeded]` for
a stage that never ran; and `--resume` adopting a run without saying which run or by which rule
(plus the undocumented run-id grammar in `runs --help`).

It walks two surface kinds: the repository's own tooling (the frozen install and the `aidw` entry
point) and the custom CLI commands (`tasks`, `exec`, `implement`, `prompt`, `runs`). The change
set touches no browser UI, no HTTP route and no cloud-provider surface, so this guide has no
scenario for those. Every command below is quoted from behaviour that is present in the changed
files (`aidw/cli.py`, `aidw/workflows/prompt.py`, `aidw/workflows/implement.py`, `aidw/state.py`)
or pinned by the tests recorded in the build results. **Nothing in this document has been
executed by the toolkit**: it is an instruction sheet, and every outcome here is an expectation
for you to observe, not a recorded result.

The build results record no linter ("not configured") and no per-file pytest counts (the single
full-suite run is cited instead). No scenario here re-runs either; do not read this guide as
verification of them.

### Shared sandbox (used by scenarios C1–C4)

Scenarios C1–C4 must not touch your real run state, because `--resume`/`implement` refuse on a
stale `running` record and a dry run must still be provably side-effect-free. Create an isolated
sandbox once and keep these variables exported for the whole session:

```bash
export AIDW_STATE_DIR="$(mktemp -d)"          # run state override (AIDW_STATE_DIR)
export SANDBOX="$(mktemp -d)"
export TARGET="$SANDBOX/target"
mkdir -p "$TARGET/docs/tasks" "$TARGET/docs/task-prompts" "$TARGET/docs/implementation-results"
git init -q -b main "$TARGET"
cat > "$TARGET/docs/tasks/04 - Enhancements.md" <<'ROADMAP'
# Phase 4: Enhancements

## Epic X3: CLI honesty

- [ ] **X3.2. `--help` must not admit the argument shapes that are rejected**
  - Done when: the five reproducer commands behave as documented.
ROADMAP
printf '# Build results template\n' > "$TARGET/docs/implementation-results/TEMPLATE.md"
git -C "$TARGET" add -A
git -C "$TARGET" -c user.name=fixture -c user.email=fixture@example.invalid \
    commit -q -m "fixture: roadmap task X3.2 and the read-paths"
# The planned task-worktree path for branch 04-X3.2: a plain directory stand-in, not a git
# worktree. --from-prompt resolution is a pure path derivation (workspace_root / branch), so
# the file existing only here is what proves the worktree-first rule. No prompt file is
# created under $TARGET/docs/task-prompts/.
mkdir -p "$TARGET/04-X3.2/docs/task-prompts"
printf '# Implement X3.2\n' > "$TARGET/04-X3.2/docs/task-prompts/04-X3.2-prompt.md"
```

All `aidw` invocations below are run from the `04-X3.2` toolkit checkout with the frozen lock, so
the console script comes from the change under test. The target is always passed explicitly with
`--repo "$TARGET"` (the supported placement) rather than inferred from the cwd.

---

## 2. Scenarios

### Repo tooling

#### Scenario T1 — frozen install and the `aidw` entry point

1. **Prerequisites** — this branch checked out; `uv` installed; network access or a warm `uv`
   cache for the frozen sync; no target repo or credentials needed.
2. **Command(s) or steps**

   ```bash
   uv sync --frozen
   uv run --frozen aidw version
   ```

3. **Expected observable result** — the sync succeeds from `uv.lock` without modifying it (the
   build results record `Checked 19 packages`), and `aidw version` prints one line
   `aidt 1.6.1` (the version is `aidw.__version__`, rendered by `_version_line`), exit status 0.
4. **How to tell pass from fail** — pass: `uv sync --frozen` exits 0 and leaves `uv.lock`
   unchanged (`git status --short uv.lock` prints nothing), and `aidw version` exits 0 with output
   beginning `aidt `. Fail: a non-zero sync (a stale lock is a build failure in this repo), or a
   `version` that errors or names a different tool.
5. **Cost, permission or destructive warning** — none. `uv sync --frozen` may download wheels; it
   writes only inside the checkout's `.venv`, and the `--frozen` flag forbids lock edits.

### Custom CLI commands

#### Scenario C1 — every subcommand help carries the "Global options" block, and a misplaced global option is diagnosed

1. **Prerequisites** — the shared sandbox (`$TARGET`, `$AIDW_STATE_DIR`) exported. No Pi, no
   network, no credentials: the help sweep and the refusal are pure CLI work.
2. **Command(s) or steps**

   ```bash
   # 1. The footnote, on every registered subcommand.
   for cmd in version doctor prompt implement review fix approve-followups run tasks \
              worktree agents exec runs gate prompts config; do
     out="$(uv run --frozen aidw "$cmd" --help)"
     printf '%s\n' "$out" | grep -q 'Global options' || echo "MISSING header: $cmd"
     for form in '--repo <path>' '--verbose' \
                 '--retry-transient/--no-retry-transient' \
                 '--progress/--no-progress'; do
       printf '%s\n' "$out" | grep -qF -- "$form" || echo "MISSING $form: $cmd"
     done
   done

   # 2. The supported placement: a global option before the subcommand.
   uv run --frozen aidw --repo "$TARGET" tasks --todo; echo "exit=$?"

   # 3. A global option after the subcommand is diagnosed, not merely rejected.
   uv run --frozen aidw tasks --verbose; echo "exit=$?"

   # 4. The roadmap's original reproducer: `aidw exec --repo <dir> ...`.
   uv run --frozen aidw exec --repo "$TARGET" --agent code-reviewer \
       --prompt code-review --dry-run; echo "exit=$?"

   # 5. Nothing ran.
   uv run --frozen aidw --repo "$TARGET" runs list
   ```

3. **Expected observable result**
   - Step 1 prints no `MISSING …` line, and each help page contains the "Global options"
     heading followed by the four entries of design §14's `# global` block, spelled
     `--repo <path>`, `--verbose`, `--retry-transient/--no-retry-transient`,
     `--progress/--no-progress`.
   - Step 2 exits 0 and lists the unchecked `X3.2` task from the sandbox roadmap.
   - Step 3 exits 2 and writes to **stderr**: `No such option: --verbose`, a sentence saying
     `--verbose` is a global option that goes before the subcommand, and the corrected line
     `aidw --verbose tasks`.
   - Step 4 exits 2 and writes to stderr: `No such option: --repo`, the same "global option"
     sentence, and the corrected invocation
     `aidw --repo <$TARGET> exec --agent code-reviewer --prompt code-review --dry-run`
     (the flag and its value moved in front of `exec`, everything else in original order).
   - Step 5 prints `no runs` (the isolated state root is still empty).
4. **How to tell pass from fail** — pass requires all three: no `MISSING` line; exit code 2 from
   steps 3 and 4 *with the corrected invocation printed*, not Click's bare "No such option"; and
   step 5 still showing no runs. A refusal that exits 2 without naming the corrected form is the
   pre-change behaviour and a fail; exit 0 from step 3 or 4 is a fail (the option would have been
   accepted silently after the subcommand).
5. **Cost, permission or destructive warning** — none. Step 2 is read-only (`tasks --todo`), and
   steps 3–4 exit before dispatch, so no stage runs, no run directory is created and no Pi call is
   made.

#### Scenario C2 — `implement <phase> <epic> <task>` plans exactly what the path form plans

1. **Prerequisites** — the shared sandbox. The sandbox intentionally has **no**
   `$TARGET/docs/task-prompts/04-X3.2-prompt.md`; the prompt exists only at the planned worktree
   path (`$TARGET/04-X3.2/…`), and a dry run with no located worktree plans without an existence
   check, so both forms must still agree.
2. **Command(s) or steps**

   ```bash
   uv run --frozen aidw --repo "$TARGET" implement 04 X3 X3.2 --dry-run \
       > "$SANDBOX/by-id.txt" 2>&1;   echo "id-form exit=$?"
   uv run --frozen aidw --repo "$TARGET" implement \
       docs/task-prompts/04-X3.2-prompt.md --dry-run \
       > "$SANDBOX/by-path.txt" 2>&1; echo "path-form exit=$?"
   diff "$SANDBOX/by-id.txt" "$SANDBOX/by-path.txt"; echo "diff exit=$?"

   # A positional count that is neither form is a usage error, not a Click crash.
   uv run --frozen aidw --repo "$TARGET" implement 04 X3; echo "two-arg exit=$?"
   ```

3. **Expected observable result**
   - Both invocations exit 0 and print the same plan, including
     `worktree (planned): <$TARGET>/04-X3.2`, a `branch-setup (planned): worktree add …` line, a
     reference to `docs/task-prompts/04-X3.2-prompt.md`, the per-stage
     `… [succeeded] (planned)` plan lines, and `dry-run complete; Pi not invoked`.
   - `diff` exits 0 with no output: the id form derives the canonical
     `<paths.task_prompts_dir>/04-X3.2-prompt.md` and resolves it through the same rule, so the
     two plan byte-identically.
   - The two-argument invocation exits 2 with a message naming the
     `` `{phase} {epic} {task}` id form ``.
4. **How to tell pass from fail** — pass: both dry runs exit 0 and `diff` reports no difference
   (exit 0), with the prompt path visible in the plan. Fail: a non-empty `diff`, the id form
   exiting 2 with an "unexpected extra argument(s)" style error (the pre-change behaviour), or the
   two-argument form exiting for any reason other than 2 with the id-form message.
5. **Cost, permission or destructive warning** — none. Each invocation is `--dry-run`: no run
   directory, `state.json`, worktree or branch is created, no prompt is written, and Pi is not
   invoked. The sandbox's `04-X3.2/` directory is untouched (nothing is located or added).

#### Scenario C3 — `exec --dry-run` renders `[planned]`, and the other workflows keep `[succeeded] (planned)`

1. **Prerequisites** — the shared sandbox. The toolkit's own `agent-configs/code-reviewer.yaml`
   and the `code-review` prompt are resolved from the installed package, so no target-side assets
   are needed. No Pi, no credentials.
2. **Command(s) or steps**

   ```bash
   uv run --frozen aidw --repo "$TARGET" exec --agent code-reviewer \
       --prompt code-review --dry-run; echo "exec exit=$?"

   # Scope check: the shared dry-run contract is unchanged for the workflows.
   uv run --frozen aidw --repo "$TARGET" implement 04 X3 X3.2 --dry-run \
       | grep -E '\[planned\]|\[succeeded\] \(planned\)'; echo "grep exit=$?"

   # A plan must not have minted run state.
   uv run --frozen aidw --repo "$TARGET" runs list
   ```

3. **Expected observable result**
   - `exec --dry-run` exits 0 and prints a stage block whose head reads
     `stage:  code-review [planned] …` (possibly with model/duration suffixes), then
     `dry-run complete; Pi not invoked`. The output contains **no** `[succeeded]`.
   - The implement dry run prints `[succeeded] (planned)` lines (one per planned stage) and no
     bare `[planned]` status: only `exec` was changed, so the other workflows' plan wording is
     what it was.
   - `runs list` prints `no runs`.
4. **How to tell pass from fail** — pass: the `exec` output contains `[planned]` **and does not
   contain** `[succeeded]`; the implement output contains `[succeeded] (planned)`; `runs list`
   still reports no runs. Fail: any `[succeeded]` in the `exec` block (the pre-change label), a
   missing `[planned]`, or a run directory appearing under the isolated state root.
5. **Cost, permission or destructive warning** — none. Both commands are `--dry-run`: no Pi
   invocation, no rendered prompt, no run state, no network.

#### Scenario C4 — `--from-prompt` resolves worktree-first and refuses a path outside both roots

1. **Prerequisites** — the shared sandbox. The supplied file exists **only** under the planned
   task-worktree path `$TARGET/04-X3.2/docs/task-prompts/04-X3.2-prompt.md`; the control root's
   `docs/task-prompts/` is empty. This is deliberate: a cwd/control-root-relative check finds
   nothing here, so a pass proves the worktree-first rule. Isolated empty run state, so no
   pre-existing prompt run can short-circuit the ordering.
2. **Command(s) or steps**

   ```bash
   printf 'outside\n' > "$SANDBOX/outside-prompt.md"

   # A. Relative path: resolved against the planned task worktree, never the cwd.
   uv run --frozen aidw --repo "$TARGET" prompt 04 X3 X3.2 \
       --from-prompt docs/task-prompts/04-X3.2-prompt.md --dry-run; echo "A exit=$?"

   # B. Absolute path under the control root: re-based by its repo-relative subpath.
   uv run --frozen aidw --repo "$TARGET" prompt 04 X3 X3.2 \
       --from-prompt "$TARGET/docs/task-prompts/04-X3.2-prompt.md" --dry-run; echo "B exit=$?"

   # C. Absolute path under neither root: usage error, before every side effect.
   uv run --frozen aidw --repo "$TARGET" prompt 04 X3 X3.2 \
       --from-prompt "$SANDBOX/outside-prompt.md" --dry-run; echo "C exit=$?"

   # No worktree, branch or run was created by any of the three.
   git -C "$TARGET" worktree list
   git -C "$TARGET" branch --list 04-X3.2
   uv run --frozen aidw --repo "$TARGET" runs list
   ```

3. **Expected observable result**
   - A exits 0 and its stderr contains **no** `--from-prompt: no such file`; it prints the planned
     lines (including `branch-setup (planned): worktree add -b 04-X3.2 …`) and ends
     `dry-run complete; Pi not invoked`.
   - B exits 0 with the same shape: the absolute control-root path is re-based onto the planned
     worktree, where the file exists.
   - C exits 2 and its stderr reads
     `--from-prompt: the path must live inside the repository: <$SANDBOX>/outside-prompt.md
     (resolved against the task worktree <$TARGET>/04-X3.2 or the control root <$TARGET>, never
     the cwd). Pass a repo-relative path, or an absolute one under either root.`
   - `git worktree list` shows only `$TARGET`; `git branch --list 04-X3.2` prints nothing;
     `runs list` still prints `no runs`.
4. **How to tell pass from fail** — pass: A and B exit 0 with no "no such file" on stderr, C
   exits 2 with the "must live inside the repository" message naming both roots, and the three
   post-checks show no worktree, branch or run. Fail: A or B exiting 2 with
   `--from-prompt: no such file` (the pre-change control-root/cwd behaviour — the file is only at
   the worktree path), C exiting with any other code or message, or a worktree/branch/run
   appearing after the refusals.
5. **Cost, permission or destructive warning** — none for the commands as written (`--dry-run`
   never locates, locks or creates anything; the resolution is a pure path derivation). Do **not**
   drop `--dry-run`: a real `--from-prompt` is a takeover that copies the file over the run's
   canonical prompt path, requires a *blocked* prompt run, and then invokes Pi (see §4).

#### Scenario C5 — `--resume` names the adopted run and its rule, and `runs --help` documents the run-id grammar

1. **Prerequisites** — do **not** use the sandbox here, and unset `AIDW_STATE_DIR` first
   (`unset AIDW_STATE_DIR`) so the command reads your real per-repo state root. You need:
   - a real target checkout that carries the `X3.2` roadmap entry under `paths.roadmap_dir`, the
     prompt file under `paths.task_prompts_dir`, and the other read-paths the prompt workflow
     validates (e.g. this `04-X3.2` worktree);
   - at least one run recorded for the task branch in that target's state root, for workflow
     `prompt` and one for workflow `implement` — for example on a machine that has run this task
     before. Minting such runs costs a real Pi invocation (see §4).

   Select the target and confirm the two roots first:

   ```bash
   export TARGET5=/absolute/path/to/your/target   # e.g. this 04-X3.2 checkout
   uv run --frozen aidw --repo "$TARGET5" config show    # read `target root:` and `state root:`
   ```

   Use an **interactive terminal**: the resume confirmation is auto-confirmed when stdin is not a
   TTY, which would start the run and spend money.
2. **Command(s) or steps**

   ```bash
   # 1. The run-id grammar in help.
   uv run --frozen aidw --repo "$TARGET5" runs --help

   # 2. Record the runs you have: run id, workflow, status, branch.
   uv run --frozen aidw --repo "$TARGET5" runs list

   # 3. Adopt the newest prompt run for the branch — then DECLINE the question.
   uv run --frozen aidw --repo "$TARGET5" prompt 04 X3 X3.2 --resume; echo "prompt exit=$?"

   # 4. The same line from the sibling workflow.
   uv run --frozen aidw --repo "$TARGET5" implement \
       docs/task-prompts/04-X3.2-prompt.md --resume; echo "implement exit=$?"
   ```

   At each `Resume this … run? [y/N]` prompt type `n` and press Enter.

3. **Expected observable result**
   - `runs --help` documents the run-id shape `<utc-stamp>-<label>-<workflow>` (stamp first so a
     directory listing sorts chronologically, label = task id or `pr-<n>`, workflow last so
     sibling runs of one task are distinguishable) and carries the same "Global options" block as
     every other subcommand.
   - `runs list` prints one line per run: `run_id  workflow  status  branch`.
   - Step 3 prints exactly one adoption line of the form
     ``resume: <run-id> (the most recent `prompt` run for branch `04-X3.2`)``, then
     `completed stages:` with one `  <stage>: <status>` line per recorded stage, then the
     `Resume this prompt run? [y/N]` question. After `n`: `resume declined.` on stderr and exit
     status **4**.
   - Step 4 prints the same shape with ``the most recent `implement` run for branch `04-X3.2` ``,
     asks `Resume this implement run? [y/N]`, and exits **4** on `n`.
   - The run id in the adoption line equals the **newest row in step 2 whose workflow column is
     `prompt`** (step 3) / **`implement`** (step 4) for that branch — which is not necessarily the
     newest row overall.
4. **How to tell pass from fail** — pass: the adoption line names a run id **and** the rule, the
   named id matches the newest same-workflow run for the branch in the step-2 listing, and
   declining exits 4 with `resume declined.` and no further output. Fail: no adoption line (the
   pre-change `resume: <run-id>` alone, or no line at all), an id belonging to another workflow
   for the same branch (an `exec`/`stage`/`review` run adopted because selection fell back to the
   unfiltered newest-for-branch), the wrong branch named in the rule, or a continuation starting
   after `n`.
5. **Cost, permission or destructive warning** — **cost and permissions**: answering `y` (or
   running non-interactively) continues the run and invokes Pi, which spends model credit and
   needs the credentials your `pi` installation uses; a `--from-prompt` continuation would also
   copy the supplied file over the run's canonical prompt path. Answering `n` spends nothing and,
   because the confirmation sits before the worktree locate, the lock and any write, leaves
   `state.json` and every worktree untouched. `runs list` and `runs --help` are read-only. Do not
   point this scenario at a run you still need to resume — only decline.

### Browser UI flows and external actions

The change set contains no browser-rendered surface and no cloud-provider command: no route, no
endpoint, no bucket, role or ARN, and no `gh` write. There is therefore no scenario for those
surface kinds, and none is claimed.

---

## 3. Teardown

The scenarios create nothing outside the temporary sandbox and the isolated state root. Undo the
environment in this order:

```bash
# 1. Remove the isolated run state and the sandbox fixture (including the stand-in worktree
#    directory and the captured plan files).
rm -rf "$AIDW_STATE_DIR" "$SANDBOX"

# 2. Drop the environment variables so later `aidw` calls see your real state root again.
unset AIDW_STATE_DIR SANDBOX TARGET TARGET5

# 3. Confirm the checkout is unchanged: the scenarios created no worktree, branch, commit,
#    prompt file, rendered prompt or run record in the real repo/state.
git worktree list
git status --short
```

Scenario T1's `uv sync --frozen` leaves only the local `.venv`; it does not change `uv.lock`
(step 4 of T1 checks that). Scenario C5 is read-only apart from a declined confirmation: no run
was resumed, so there is nothing to revert in the real state root — confirm with
`uv run --frozen aidw --repo <target> runs list` that no new run id appeared. If you did mint runs
while preparing C5, they are your own run records; deleting them is not required and this guide
does not ask you to hand-edit `state.json`. No branch, commit or pull request is created by this
guide, so there is nothing to push or close.

---

## 4. Could not be exercised in this environment

- **A real `--from-prompt` takeover (non-dry-run).** Scenario C4 exercises only the resolution
  rule under `--dry-run`. The real route copies the supplied file over the run's canonical prompt
  path and requires an existing **`blocked`** prompt run for the branch (`no earlier prompt run
  exists` / `run <id> is <status>, not blocked` otherwise), then invokes Pi for the review loop.
  That needs model credentials and spends credit; it also writes prompt content and run state.
  It would be exercised on a workstation with `pi` configured and a repo holding a blocked prompt
  run — the build results verify that route through the recorded `tests/test_prompt_workflow.py`
  cases, not by hand.
- **The worktree-first case with a real `git worktree`.** C4 uses a plain directory at the
  planned worktree path because the resolution rule is a pure `workspace_root / branch` derivation:
  existence of the file *there only* is what proves the rule. A variant using
  `aidw worktree add 04-X3.2` would first need the sandbox's base branch to be committed and the
  branch name `04-X3.2` free; when the branch is already checked out in another worktree
  (one-branch-one-worktree), `worktree add` refuses by design. Such a variant would be exercised
  in a clone where `04-X3.2` is not already checked out.
- **Minting the runs C5 needs.** If your state root has no `prompt`/`implement` run for the task
  branch, the only ways to get one are a real `prompt`/`implement` invocation (Pi cost,
  credentials, and it must reach at least one recorded stage) or a prior session's state. Without
  one, `--resume` can only be observed refusing with `no prompt run to resume for '…'` (exit 2),
  which does not exercise the adoption line. The discriminating case — a newer `exec`/`stage` run
  for the same branch that must **not** be adopted — additionally needs such a sibling run, which
  only a real Pi invocation creates.
- **`aidw runs resume <run-id>`.** Documented in `runs --help`, but a deliberate non-goal of this
  task: it remains a stub and is not wired into a real resume. There is no behaviour to integrate
  test, so this guide deliberately contains no scenario for it.
- **The recorded tests themselves.** The build results record a single full-suite `pytest` pass
  (2645 tests) and no per-file counts; re-running it is a verification gate, out of scope here.
  No scenario above substitutes for it, and none of them runs it.
- **Cloud accounts, browsers and deployed stacks.** The change touches no such surface, so there
  is nothing to exercise and no credentials or spend are involved anywhere in this guide. The
  only spend risk in the whole document is a resumed workflow run in C5, which the guide tells you
  to decline.
