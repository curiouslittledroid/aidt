# Integration-test guide — M1.5: Decompose `approve.run` into named phases

## 1. What this guide covers

This is a **hand-run** procedure for exercising the M1.5 decomposition on branch `06-M1.5`.
`aidw/workflows/approve.py:run` is now a short driver that sequences five named module-level
phases — `_phase_preflight`, `_phase_lock`, `_phase_plan`, `_phase_execute`, `_phase_record` —
with `run_stage`/`decide` still called by their module-global names, the public signature and
`GATE`/`STAGE`/`PROMPT`/`AGENT` unchanged, and every exit code, dry-run line, recorded gate and
terminal `state.json` status preserved. The guide walks three surface kinds: the repository's
existing tooling (the decomposition shape check, the monkeypatch seam, the focused and full test
selections), the `aidw approve-followups` CLI (dry run, missing `gh`, denied gate, held lock),
and the external GitHub write a real, non-dry-run approval performs. There is no browser UI
surface in this change. **It is a hand-run procedure: nothing in this document has been
executed by the toolkit.** `build-results.md` beside this file records only what its own gate
run observed; you run each step in your own environment, with your own credentials, and compare
what you see against the expected result stated here.

A note used by several scenarios: the per-repo state root (where `runs/`, `state.json` and
`locks/` live) is resolved by `aidw/paths.py:WorkspacePaths.resolve` — `$AIDW_STATE_DIR` when
set, else `<workspace_root>/.aidw/state` when that directory is usable, else
`~/.aidw/state`, with a `<repo_slug>` appended. Print the resolved value instead of assuming a
directory:

```bash
# from the repository root of branch 06-M1.5
uv run --frozen python -c 'from aidw.paths import TargetRepo, WorkspacePaths; r = TargetRepo.resolve(); w = WorkspacePaths.resolve(r); print("state_root:", w.state_root); print("runs:", w.state_root / "runs")'
```

## 2. Scenarios

### Surface A — existing repo tooling

#### Scenario A1 — `run` is a short driver and no phase overshot its budget

- **Prerequisites:** a checkout of branch `06-M1.5`; the environment installed from the
  lockfile (`uv sync --frozen`). No credentials, services or seed data.
- **Commands:** the roadmap's own verification snippet
  (`docs/tasks/06 - Orchestrator decomposition.md`, "Verification snippet for the decomposition
  tasks"), run against `approve.py` instead of the snippet's default `prompt.py`:
  ```bash
  uv run python -c 'import ast,sys; t=ast.parse(open(sys.argv[1]).read()); f=sorted(((n.end_lineno-n.lineno+1,n.name,n.lineno) for n in ast.walk(t) if isinstance(n,ast.FunctionDef)),reverse=True); [print(f"{l:4d} {name}  line {ln}") for l,name,ln in f[:8]]' aidw/workflows/approve.py
  ```
  Then list the phase definitions and their docstrings:
  ```bash
  grep -nE '^def (run|_phase_|_print_dry_run_preview|_run_planned_stages)' aidw/workflows/approve.py
  ```
- **Expected observable result:** the snippet's first rows show `run` near the bottom of the
  size ranking (the build results measure it at 59 lines) and the five phase functions within
  roughly 60 lines each — build results measure `_phase_preflight` 49, `_phase_lock` 24,
  `_phase_plan` 60, `_phase_execute` 61, `_phase_record` 6, plus helpers
  `_print_dry_run_preview` 62 and `_run_planned_stages` 41. The grep lists `run`,
  `_phase_preflight`, `_phase_lock`, `_phase_plan`, `_phase_execute`, `_phase_record`; a
  `sed -n '<start>,<end>p'` over each definition shows a docstring as its first statement.
- **How to tell pass from fail:** pass = `run` is the short driver and each of the five phase
  functions appears with a docstring and a body of about 60 lines or less (`_phase_execute` at
  61 is the recorded one-line overage, inside the task's "~60" allowance). Fail = `run` still
  holds validation/selection/gate logic (its line count stays large), or a named phase is
  missing, has no docstring, or materially exceeds ~60 lines.
- **Cost, permission or destructive warning:** none — read-only parsing of a source file.

#### Scenario A2 — the monkeypatch seam is intact: `run_stage`/`decide` are unqualified

- **Prerequisites:** branch `06-M1.5` checkout; `grep`.
- **Commands:**
  ```bash
  grep -nE '(run_stage|decide)\(' aidw/workflows/approve.py
  ```
- **Expected observable result:** only unqualified calls — the build results record
  `run_stage(` at lines 409 and 515 and `decide(` at line 455 (line numbers may shift if the
  file is edited later; the shape is what matters). No `runner.run_stage(` or
  `gates.decide(`, and no `from aidw.runner import run_stage as …` alias.
- **How to tell pass from fail:** pass = every match is an unqualified `run_stage(`/`decide(`
  call, and `grep -n 'as _' aidw/workflows/approve.py` shows no aliased import of either name.
  Fail = a qualified call or an import alias: `tests/test_approve_workflow.py` patches
  `approve.run_stage`/`approve.decide`, so an alias would let the suite invoke a real stage.
- **Cost, permission or destructive warning:** none — read-only.

#### Scenario A3 — `run`'s signature and the module constants are unchanged from `main`

- **Prerequisites:** branch `06-M1.5` checkout with `main` reachable locally; `git`.
- **Commands:**
  ```bash
  git show main:aidw/workflows/approve.py | grep -nE '^(GATE|STAGE|PROMPT|AGENT) ='
  grep -nE '^(GATE|STAGE|PROMPT|AGENT) =' aidw/workflows/approve.py
  git diff main -- aidw/workflows/approve.py | grep -E '^[+-].*(def run\(|GATE =|STAGE =|PROMPT =|AGENT =)'
  ```
- **Expected observable result:** the two constant listings are identical
  (`GATE = "approve-followups"`, `STAGE = "approve-review-followups"`,
  `PROMPT = "approve-review-followups.md"`, `AGENT = "review-approver"`). The diff filter
  prints only the keyword-only `run(` signature lines that are unchanged (or nothing for the
  signature if the diff's context elides it); it must not print a changed constant value.
- **How to tell pass from fail:** pass = constant values identical and `run`'s keyword-only
  parameter list (`pr`, `repo`, `aidt`, `workspace`, `approve_all`, `skip_gates`, `deny_gates`,
  `gate_default`, `strict`, `dry_run`, `stream`) unchanged. Fail = any differing constant
  value, or a renamed/added/removed parameter.
- **Cost, permission or destructive warning:** none — read-only `git`.

#### Scenario A4 — the focused test selection passes unrebaselined

- **Prerequisites:** environment installed from the lockfile (`uv sync --frozen`); the three
  test files present.
- **Commands:** the selection the build results record under gate key `smoke`:
  ```bash
  uv run --frozen pytest -n0 tests/test_approve_workflow.py tests/test_stage_registry.py tests/test_plan_stages.py
  ```
- **Expected observable result:** a pytest run with no failures and no errors, exit status 0.
  The build results record `180 passed` for this selection and `22` for
  `tests/test_approve_workflow.py`; do not treat those counts as pass criteria if the suite has
  grown since — the zero-failure result is the check.
- **How to tell pass from fail:** pass = exit 0 and a summary line with zero failed/zero error.
  Fail = any `F`/`E`, a non-zero exit, a collection error, or a failure whose fix required
  editing an existing assertion (the task forbids re-baselining).
- **Cost, permission or destructive warning:** none — local test run. The tests create
  temporary git repositories under pytest temp directories and must leave no `*-pytest-*`
  directory in the toolkit's `runs/` tree (`tests/conftest.py` guard).

#### Scenario A5 — the full gate suite

- **Prerequisites:** environment installed from the lockfile (`uv sync --frozen`); this repo's
  five gate commands from `AGENTS.md` available.
- **Commands:**
  ```bash
  uv sync --frozen
  uv run --frozen pytest
  uv run aidw doctor
  uv run aidw agents validate --strict
  uv run aidw prompts check
  ```
  The build results also record the suite through the gate recorder; you may use the same form:
  ```bash
  uv run aidw gate run suite -- uv run --frozen pytest
  ```
- **Expected observable result:** every command exits 0; pytest reports no failures; `doctor`
  reports `25 checks: 0 failed, 2 warning(s)` (the two warnings are recorded as pre-existing
  by the build results); `agents validate --strict` reports `11 agent config(s): 0 error(s),
  0 warning(s)`; `prompts check` reports `0 error(s), 0 warning(s)`.
- **How to tell pass from fail:** pass = all five exit 0 and the reported counters have zero
  failures/errors. Fail = any non-zero exit, any `FAIL`/error counter, or a `doctor` failure.
  Do not treat the recorded `2 warning(s)` as a failure — they are advisory and the build
  results record them as passing.
- **Cost, permission or destructive warning:** none — local commands, no network or spend.
  **Recorded as `unverified`:** the build results' **Lint** row is `unverified` because this
  repository configures no linter, formatter or type-checker (`AGENTS.md`: "Gates — run
  exactly these, and only these"); there is no lint command to run, so this guide cannot offer
  one.

### Surface B — custom CLI command: `aidw approve-followups`

`approve-followups` takes `--pr <n>` (required), `--yes`, `--skip-gates`, `--deny-gates`,
`--gate-default`, `--strict` and `--dry-run`; `--repo <path>` is an **app-level** flag and must
precede the subcommand (`aidw --repo <path> approve-followups …`). Precedence is `--repo` >
`$AIDW_REPO` > cwd. Run all of these from the branch `06-M1.5` checkout so `uv run` resolves
the toolkit. Choose a PR number `<n>` that exists on the target repository; for a dry run it
need only be a number.

#### Scenario B1 — a dry run plans the stage and the gate and writes no run state

- **Prerequisites:** branch `06-M1.5` checkout; nothing else strictly required. If `gh` is
  absent the run still plans (see the child line below); if `gh` is present it performs the
  same read-only selection script a real run uses, so it needs `gh` authentication for a repo
  you can read.
- **Commands:**
  ```bash
  uv run --frozen aidw approve-followups --pr <n> --dry-run
  echo "exit=$?"
  uv run --frozen python -c 'from aidw.paths import TargetRepo, WorkspacePaths; w = WorkspacePaths.resolve(TargetRepo.resolve()); p = w.state_root / "runs"; print(p, "exists" if p.exists() else "absent"); print(sorted(x.name for x in p.iterdir()) if p.exists() else [])'
  ```
- **Expected observable result:** exit 0. Printed: a `pr:     #<n> …` header; a child line —
  `child:  #<number> <title> (<priority>)` plus a `children: … inspected of …` line, or
  `child:  none available`, or (with no `gh`) `child:  unknown (\`gh\` not found)`; one
  `[succeeded] (planned) agent=… model=…` line per planned stage including
  `approve-review-followups [succeeded] (planned) agent=review-approver`; the line
  `gate (planned): approve-followups`; and the final line
  `dry-run complete; Pi not invoked, no GitHub state written`. No `run:` line is printed. The
  state-root check prints `absent` or an empty list — the build results record a dry run
  creating no `runs/` directory.
- **How to tell pass from fail:** pass = exit 0, all four groups of output above present in
  order, and the resolved `runs/` path did not gain a directory. Fail = a missing planned
  stage or gate line, a printed `run:` id, a new directory under `runs/`, or a non-zero exit
  for a well-formed `--pr`.
- **Cost, permission or destructive warning:** none — a dry run invokes no Pi model and writes
  no GitHub state. It does acquire the per-worktree run lock for the duration, so a concurrent
  real run in the same worktree will be refused while it is in flight.

#### Scenario B2 — a real (non-dry) run with no `gh` on `PATH` exits 4 before any run state

- **Prerequisites:** branch `06-M1.5` checkout, and a way to run `aidw` with `gh` absent from
  the child process's `PATH`. The simplest local construction is a scratch `PATH` directory
  that symlinks only the executables the invocation needs:
  ```bash
  SCRATCH=$(mktemp -d)
  mkdir -p "$SCRATCH/bin"
  for t in uv git python3; do ln -sf "$(command -v "$t")" "$SCRATCH/bin/$t"; done
  PATH="$SCRATCH/bin:/usr/bin:/bin" command -v gh   # expect: no output, exit 1
  ```
  **Unconfirmed detail:** the exact minimal set of executables `uv run` needs on this machine
  is not established from the tree — if the invocation fails to start, add the missing tool's
  directory to `PATH` until `aidw` runs and `gh` still does not resolve.
- **Commands:**
  ```bash
  PATH="$SCRATCH/bin:/usr/bin:/bin" uv run --frozen aidw approve-followups --pr <n>
  echo "exit=$?"
  ```
  Then re-run the state-root print from Scenario B1.
- **Expected observable result:** exit 4, stderr exactly
  `` `gh` was not found on PATH. ``, no `run:` line and no other stdout, and the `runs/` path
  still absent or empty.
- **How to tell pass from fail:** pass = exit 4, that stderr line, and no run directory
  created. Fail = any other exit code, a run directory, or a prompt/selection attempt being
  made before the refusal.
- **Cost, permission or destructive warning:** none — the refusal happens before any lock,
  run record or GitHub call.

#### Scenario B3 — denying the gate exits 3, records `BLOCKED`, and runs no stage

- **Prerequisites:** branch `06-M1.5` checkout; `gh` installed and authenticated read-only for
  the target PR (the gate is decided after a read-only selection script). A repository where
  the approval stage is not pre-disabled. **Warning:** this is **not** a dry run — it creates a
  run directory and writes a `BLOCKED` `state.json`, though it must not reach a stage or a
  GitHub write.
- **Commands:**
  ```bash
  uv run --frozen aidw approve-followups --pr <n> --deny-gates approve-followups
  echo "exit=$?"
  ```
  To inspect the recorded state, read the newest run directory under the resolved `runs/`
  path printed by Scenario B1 (its `state.json` is the run state; the file layout is
  `aidw/state.py`'s).
- **Expected observable result:** exit 3; stdout shows the `run:` id, the `pr:` header and a
  `gate:   approve-followups [<mechanism>]` line (the mechanism string depends on how the
  decision was made — the build results record `[--yes]` for an approval, not a denial, so do
  not assert a specific denial mechanism); stderr ends with
  `gate approve-followups denied (<mechanism>); stopping.`; no `[succeeded]` stage line is
  printed; the recorded `state.json` has `status: blocked` and exactly one gate,
  `approve-followups`.
- **How to tell pass from fail:** pass = exit 3, the denial stderr line, no stage output, and
  `state.json` status `blocked`. Fail = exit 0, any stage line, or a `state.json` with no gate
  record or status other than `blocked`.
- **Cost, permission or destructive warning:** creates a local run directory and `state.json`
  under the resolved state root. No GitHub write, no model call. The run lock is acquired and
  released on this path.

#### Scenario B4 — a held per-worktree lock refuses the run with exit 4

- **Prerequisites:** branch `06-M1.5` checkout plus a `gh`-authenticated or `gh`-absent
  environment (either is fine: this refusal should be tested with `--dry-run`, which skips the
  `gh`/PR checks and still acquires the lock). A second terminal. The holder below uses the
  toolkit's internal `aidw.lock` API — `lock.acquire(state_root, worktree)` — not a supported
  CLI subcommand.
- **Commands:** in terminal 1, hold the lock for two minutes:
  ```bash
  uv run --frozen python -c 'import time; from aidw import lock; from aidw.paths import TargetRepo, WorkspacePaths; r = TargetRepo.resolve(); w = WorkspacePaths.resolve(r); h = lock.acquire(w.state_root, r.root); print("holding", h.path, flush=True); time.sleep(120)'
  ```
  In terminal 2, while it prints `holding`, from the same repository root:
  ```bash
  uv run --frozen aidw approve-followups --pr <n> --dry-run
  echo "exit=$?"
  ```
- **Expected observable result:** terminal 2 exits 4 and prints the `LockHeldError` text on
  stderr: `another aidw run is already active in worktree <path> (it holds <lock path>). One
  run per worktree (EXTRACTION.md §3.2): wait for that run to finish, or re-run with --resume
  once it has stopped.` No plan output (`child:`, planned stage lines, gate line) is printed and
  no run directory is created.
- **How to tell pass from fail:** pass = exit 4, that stderr text, and no plan output or run
  directory. Fail = exit 0 with a plan, a hang, or a missing lock file in
  `<state_root>/locks/`. After terminal 1 exits, a repeat of Scenario B1 must succeed — that is
  the proof the lock was released.
- **Cost, permission or destructive warning:** none beyond a transient local lock file. The
  kernel releases the `flock` on process exit; the lock file intentionally stays on disk and
  holds nothing. Do not delete it while a run is active.

### Surface C — browser UI flows

None. No changed file, build-results row or task-prompt statement for M1.5 names a browser, a
web route or a rendered screen; the whole diff is `aidw/workflows/approve.py`,
`tests/test_approve_workflow.py` and the committed task prompt. Nothing to click through, and
the guide deliberately invents no URL.

### Surface D — external actions: a real approval's GitHub writes

#### Scenario D1 — a real non-dry approval applies `approve-fix` and posts the decision comment

- **Prerequisites:**
  - A **disposable** target repository and PR `<n>` with open review-follow-up child issues,
    at least one carrying `decision-pending` — `approve` is meant to convert the pending
    decision. Do not use a production PR.
  - `gh` installed and authenticated with write access to that repository's issues and labels;
    the toolkit requires a token scoped for it because the bundled scripts perform every write
    (`design.md` §13). No `aidw` GitHub write is implemented in Python.
  - Pi installed and available on `PATH` with a working model configuration for the
    `review-approver` agent (`agent-configs/review-approver.yaml`) — the approval stage is a
    real Pi invocation.
  - The repo's `workflows.approve` config resolves (built-in A1 at minimum), and the approval
    gate is reachable (an interactive terminal, or `--yes` for a non-interactive run).
- **Commands:**
  ```bash
  # from the branch 06-M1.5 checkout, targeting the disposable repo:
  uv run --frozen aidw --repo /path/to/disposable-repo approve-followups --pr <n>
  echo "exit=$?"
  ```
  (`--yes` instead of the interactive prompt is the non-interactive form the build results cite
  as the `[--yes]` gate mechanism.) Inspect the resulting GitHub state read-only:
  ```bash
  gh issue list --repo <owner>/<name> --label decision-pending --state open
  gh issue view <child-number> --repo <owner>/<name> --comments
  ```
- **Expected observable result:** exit 0; stdout shows the `run:` id, the `pr:` header, the
  gate line, a `[succeeded]` line for `approve-review-followups` (agent `review-approver`) and
  the final `approve-followups complete`; the recorded `state.json` for the newest run
  directory has `status: succeeded` and one gate `approve-followups`. On GitHub, each open
  child has the `approve-fix` label, no longer has `decision-pending` when it had it, and
  carries the exact comment `Decision: approve-fix` once (the bundled
  `prompts/scripts/review-followup/review_followup.py approve` is what the prompt invokes).
- **How to tell pass from fail:** pass = the four stdout groups, exit 0, `state.json` succeeded
  with the gate, and the GitHub labels/comment above. Fail = exit 3 (gate denied), exit 1 with
  `stage approve-review-followups failed:` (stage failure; `state.json` status `failed`), a
  child still holding `decision-pending`, or the comment/label absent. The approval is verified
  by `github.verify_approvals` attached to A1 by id, so a stage that reports success without
  the GitHub change is a failure, not a pass.
- **Cost, permission or destructive warning:** **write-scoped `gh` credentials** and an
  **irreversible GitHub change** on the target repo (labels added/removed, a comment posted;
  the guide does not assume those can be reverted by a command). It invokes a **real Pi model**,
  which may bill your provider. Never point this at a production PR; use a disposable repo.

## 3. Teardown

Scenario by scenario, restore the environment the guide found:

- **A1–A5, B1:** nothing to undo — read-only inspection and a dry run. A dry run creates no
  `runs/` directory (verified in B1's second command). Delete the scratch `$SCRATCH` directory
  from B2 if you created it: `rm -rf "$SCRATCH"`.
- **B2:** nothing persisted; restore your normal `PATH` in the shell that was narrowed.
- **B3:** a run directory with a `BLOCKED` `state.json` remains under the resolved state root.
  Run directories are machine-local and never committed. **Destructive option:** remove only
  that newest run directory if you do not need the evidence (deleting run state loses the gate
  record); the guide does not prescribe deleting anything else.
- **B4:** stop terminal 1 (`Ctrl-C`) so the holder exits and the kernel releases the lock. A
  leftover file under `<state_root>/locks/` is expected and holds nothing — do not delete it
  while any run may be active. Confirm the release by re-running Scenario B1.
- **D1:** the GitHub writes are **not automatically reversible**. Revert them deliberately on
  the disposable PR only — restore `decision-pending`, remove `approve-fix`, and delete the
  `Decision: approve-fix` comment if the test must leave no trace; the comment body and labels
  are recorded in `prompts/scripts/review-followup/constants.py`
  (`DECISION_APPROVE_FIX`, `LABEL_APPROVE_FIX`, `LABEL_DECISION_PENDING`). Then delete the
  disposable repo/branch and any local run directory if you do not need it. If you cannot
  safely revert, say so and abandon the disposable repo rather than touching a live one.
- **Whole guide:** no implementation file, test, spec, roadmap entry or committed document is
  modified by these steps; the only new local state is under the resolved `state_root` and
  whatever scratch directories you created. Unset any `$AIDW_STATE_DIR`, `$AIDW_REPO` or
  `$SCRATCH` variables you exported.

## 4. Could not be exercised in this environment

- **A real approval stage succeeding or failing without credentials (B/`D1`).** The stage runs
  Pi with a model, and the approval postcondition calls GitHub; a normal developer environment
  without a model key and a write-scoped `gh` token cannot reach a genuine pass. Exercise it in
  a disposable repository with Pi installed and a provider key. The build results record the
  stage outcomes only through mocked tests, not a live run.
- **The stage-failure exit 1 path against the real CLI.** Forcing `run_stage` to fail from the
  CLI requires a real stage failure (bad model config, missing Pi, an unapproved/invalid
  target). No supported flag makes the stage fail deterministically, so this guide does not
  invent one; the test suite's monkeypatched `_FakeStages(status="failed")` is the evidence
  the build results cite (`stage approve-review-followups failed:` and `state.json` `failed`).
  Exercise it with a disposable target whose model is deliberately misconfigured.
- **The repo-added-stage ordering with a real agent (declared `[A1, I7, F5]`-style list).**
  Requires a target repo whose `workflows.approve.stages` adds stages and real agents for them;
  only the test fake covers it here. The build results record it as passing in
  `tests/test_approve_workflow.py` (`test_a_repo_added_stage_plans_and_runs_in_declared_order`,
  `test_a1_runs_in_its_declared_position_with_the_only_verify`), not as a live run.
- **Browser UI flows: none exist for this change,** so nothing is missing for that surface.
- **Cloud-provider (for example AWS) commands: none.** No changed file, build-results row or
  task-prompt statement names a cloud account, bucket, role or ARN, so no cloud scenario belongs
  in this guide and none was written.
- **The lint row.** The build results mark **Lint** `unverified` — the repository configures no
  linter, formatter or type-checker, so there is no command to exercise; this guide carries that
  row as `unverified` rather than offering a substitute.
