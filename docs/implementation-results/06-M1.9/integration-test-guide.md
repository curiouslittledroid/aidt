# Integration Test Guide — M1.9: Decompose `prompt.run` and extract the revision loop

**Branch:** `06-M1.9`
**Build results:** `docs/implementation-results/06-M1.9/build-results.md`
**Task prompt:** `docs/task-prompts/06-M1.9-prompt.md`

## 1. What this guide covers

This is a **hand-run** procedure for the change on branch `06-M1.9`: `aidw/workflows/prompt.py`'s
`run` was reduced to a 79-line driver over 12 named module-level `_phase_*` functions, and its
`while True` revision-loop body was extracted into a module-level `_revise_once(...) -> Continue|Stop`
that sequences eight round sub-phases — plus the new structural shape test
`tests/test_prompt_workflow_phases.py`. No CLI flag, `run` signature, exit code, printed plan line,
prompt, agent config, config key or recorded `state.json`/`run.log` shape changed (task prompt
Requirements 2 and 6, `design.md` §17 Z23). The guide walks two surfaces the diff actually touches:
the repo's existing verification tooling (pytest, `aidw doctor`, `aidw agents validate`,
`aidw prompts check`, `aidw gate run`) and the existing custom CLI workflow
`aidw prompt <phase> <epic> <task>` (its `--dry-run` plan, its pre-side-effect refusal codes, and a
real Pi-backed run on a disposable clone). No browser UI and no cloud-provider surface exists in this
change, so this guide proposes none. **Nothing in this document has been executed by the toolkit.**
Every outcome quoted as "recorded" comes from `docs/implementation-results/06-M1.9/build-results.md`;
the commands below are instructions for you to run in your own environment.

## 2. Scenarios

### A. Repo tooling (existing, local, no external account)

#### A1. The recorded five-gate chain

*Traces to:* `build-results.md` "Top-level verification" rows and `AGENTS.md` "Gates"; `aidw prompt`'s
preflight requires the repo's own gates.

1. **Prerequisites.** A checkout of `06-M1.9` with `uv` installed and network access for the first
   dependency sync. No cloud account, no Pi credentials (no gate invokes a model), no environment
   variables. Run every command from the repository root.
2. **Commands** — in this order, one at a time:
   ```bash
   uv sync --frozen
   uv run --frozen pytest
   uv run --frozen aidw doctor
   uv run --frozen aidw agents validate --strict
   uv run --frozen aidw prompts check
   ```
   To record the suite once per tree instead of re-buying it in a workflow run (optional, and what
   `build-results.md` cites), use instead of the bare pytest line:
   ```bash
   aidw gate run suite -- uv run --frozen pytest
   ```
   The build results do not name the `--ignore` prefixes its gate used, so add none unless a command
   genuinely cannot read a path (`AGENTS.md`: documents other stages write, never source, tests,
   config or lockfiles).
3. **Expected observable result.** Recorded on tree `29e23f4ea1c1` on 2026-12-01:
   - `uv sync --frozen` → `Checked 19 packages`
   - full suite → `2720 passed in 46.72s` (your tree includes this guide, so the tree id — and
     therefore whether `aidw gate run` reuses or reruns — will differ; the test count changes only if
     the suite itself changed)
   - `aidw doctor` → `25 checks: 0 failed, 2 warning(s)` (warnings do not fail the command)
   - `aidw agents validate --strict` → `11 agent config(s): 0 error(s), 0 warning(s)`
   - `aidw prompts check` → `resolved repo prompts: 0 error(s), 0 warning(s)`
   - every command exits `0`; `aidw gate run` prints a one-line citation for the `suite` key after the
     pytest summary.
4. **How to tell pass from fail.** Pass = every command exits `0` **and** each summary line above is
   present (`pytest` prints no `failed`/`error` line). Fail = any non-zero exit, any pytest `FAILED`
   line, a `doctor` line with `failed` greater than `0`, or an `--strict` ERROR from `agents validate`
   or `prompts check`. A different `warning(s)` count in `doctor` is not automatically a failure — read
   the named check before deciding.
5. **Cost, permission or destructive warning.** No spend and no cloud credentials. The first
   `uv sync --frozen` downloads dependencies (network). The full suite takes ~47s recorded. `aidw gate
   run` writes a gate outcome into an existing run's `state.json` when one exists for the current
   branch, and otherwise runs without recording anything.

#### A2. The new structural shape test

*Traces to:* changed file `tests/test_prompt_workflow_phases.py`; `build-results.md` "Files Changed"
and the `smoke` gate row.

1. **Prerequisites.** As A1 (checkout, `uv`, `uv sync --frozen` already run). No credentials.
2. **Commands:**
   ```bash
   uv run --frozen pytest -n0 tests/test_prompt_workflow_phases.py
   ```
3. **Expected observable result.** All tests in the file pass and pytest exits `0`. The build results
   record this file as green **inside** the 315-passed `smoke` gate (it was not recorded as a
   standalone run), so no standalone count is claimed here.
4. **How to tell pass from fail.** Pass = exit `0`, no `FAILED` line. Fail = any assertion failure;
   the failure names the contract it pins — `run`'s keyword-only signature or `-> int`, the
   `DRIVER_PHASES`/`ROUND_PHASES` name sets, a per-phase docstring or line budget (`run` ≤ 80, every
   `_phase_*`/`_revise_once` ≤ 100), a nested function inside `run`, a missing module-global
   monkeypatch seam, or the `Continue`/`Stop`/`_Loop`/`_Selection` protocol and carrier fields. A
   failure is a real regression in the decomposition, not a formatting nit.
5. **Cost, permission or destructive warning.** None. Local-only; no spend, no writes outside
   `.pytest_cache`/`__pycache__`.

#### A3. The M1.2 split modules, plan/registry and traceability drift checks

*Traces to:* `build-results.md` "Task-specific verification gates" rows `smoke` (315 passed) and
`interfaces` (158 passed), plus the traceability drift-check row (106 passed).

1. **Prerequisites.** As A1. No credentials. The modules named below all exist in `tests/` on this
   branch.
2. **Commands** — three independent runs, serial (`-n0`) as recorded:
   ```bash
   uv run --frozen pytest -n0 \
     tests/test_prompt_workflow_budget.py tests/test_prompt_workflow_cited_specs.py \
     tests/test_prompt_workflow_evidence.py tests/test_prompt_workflow_identity.py \
     tests/test_prompt_workflow_phases.py tests/test_prompt_workflow_preflight.py \
     tests/test_prompt_workflow_rendering.py tests/test_prompt_workflow_resume.py \
     tests/test_prompt_workflow_revision_loop.py tests/test_prompt_workflow_spec_gap.py
   uv run --frozen pytest -n0 tests/test_plan_stages.py tests/test_stage_registry.py
   uv run --frozen pytest -n0 \
     tests/test_design_doc.py tests/test_workflow_stages_doc.py tests/test_target_repo_config_doc.py
   ```
3. **Expected observable result.** Recorded, in the same order: `315 passed in 98.45s`,
   `158 passed in 5.98s`, `106 passed in 3.65s`. These are the counts `build-results.md` cites; treat
   them as the expected shape, not as a guarantee for a modified tree.
4. **How to tell pass from fail.** Pass = all three exit `0` with no `FAILED`/`ERROR` line. Fail = a
   test failure in the first run is a behaviour-preservation break in `prompt.py` (preflight refusals,
   `blocked:`/terminal-review/spec-gap/M2/reconcile/gate-denied paths, budget, recorded outcomes); a
   failure in the third run means a document drifted from code (`design.md`, the workflow-stage
   tables, or the target-config contract).
5. **Cost, permission or destructive warning.** No spend. The recorded serial runtime is ~108s
   combined; `-n0` is required to reproduce those counts (the default `addopts` is `-q -n auto`).

### B. Custom CLI workflow — `aidw prompt`

The change is inside `aidw prompt`'s implementation, so this is the surface where a human can see the
decomposition's behaviour. No new subcommand or flag was added; every flag below already exists in
`aidw/cli.py` and `design.md` §14.

#### B1. `--dry-run` plan and its zero-write contract

*Traces to:* changed file `aidw/workflows/prompt.py` (`_phase_base`, `_phase_worktree`,
`_phase_open`, `_phase_author`, `_phase_dry_run`); task prompt Requirement 8; `design.md` §17 Z14.

1. **Prerequisites.** This repository checked out on `06-M1.9`, `uv sync --frozen` done, and a clean
   working tree for the check to mean anything (`git status`). No Pi installation and no credentials
   are needed — a dry run never invokes Pi. On this repo the defaults apply (`repo.base_branch` =
   `main`, `repo.branch_pattern` = `{phase}-{task}`, `paths.roadmap_dir` = `docs/tasks`,
   `paths.task_prompts_dir` = `docs/task-prompts`); a target that declares `aidw/config.yaml` uses its
   own values through the same `paths.*` keys. The roadmap entry `M1.9` in
   `docs/tasks/06 - Orchestrator decomposition.md` must exist (it does on this branch).
2. **Steps, in order:**
   ```bash
   uv run --frozen aidw runs list        # note the output
   uv run --frozen aidw prompt 06 M1 M1.9 --dry-run; echo "exit=$?"
   uv run --frozen aidw runs list        # must be identical to the first
   ```
3. **Expected observable result.** Exit `0`. Stdout contains, in order: a `task:` line naming the
   M1.9 entry title; `[dry-run]` notes for the base branch, the clean tree, the incomplete
   predecessors (or `[dry-run] no incomplete predecessors in …`), the cited-spec-section state, and
   the note that a real run will fetch and verify against `origin/main`; a
   `branch-setup (planned): worktree add -b 06-M1.9 <workspace>/06-M1.9 main` line; a
   `stage:  task-prompt [succeeded] model=…` plan line; a
   `stage:  task-review-1 [succeeded] (planned) model=…` plan line; and the final
   `dry-run complete; Pi not invoked`. `aidw runs list` prints the same lines before and after
   (or `no runs` both times) — the dry run creates no run directory, `state.json`, `run.log` or
   rendered prompt. No `runs/`-shaped entry appears.
4. **How to tell pass from fail.** Pass = exit `0`, both stage plan lines and
   `dry-run complete; Pi not invoked` present, **and** the two `aidw runs list` outputs byte-identical,
   **and** `git status --short` unchanged after the command. Fail = a non-zero exit, a missing plan
   line, a new run entry in `runs list`, or any new untracked file (a `runs/` or `<run dir>` directory
   in the working tree is a specific Z14 regression).
5. **Cost, permission or destructive warning.** No spend, no Pi, no cloud. The dry run still acquires
   the one-run-per-worktree lock against the control worktree for the life of the process; a second
   run started at the same moment can refuse with exit `4` naming the lock. It writes nothing.

#### B2. Dry-run determinism (byte-identical repeat)

*Traces to:* task prompt Requirement 8 and `design.md` §17 Z14 (the planned run id is the literal
`<planned>`, so two dry runs print the same bytes).

1. **Prerequisites.** As B1, with the working tree unchanged between the two invocations.
2. **Steps:**
   ```bash
   uv run --frozen aidw prompt 06 M1 M1.9 --dry-run > /tmp/aidw-dry-1.txt 2>&1; echo "exit1=$?"
   uv run --frozen aidw prompt 06 M1 M1.9 --dry-run > /tmp/aidw-dry-2.txt 2>&1; echo "exit2=$?"
   diff -u /tmp/aidw-dry-1.txt /tmp/aidw-dry-2.txt; echo "diff=$?"
   ```
3. **Expected observable result.** Both runs exit `0` and `diff` exits `0` with no output. This is a
   property the tree states (deterministic planned session id, no minted timestamp in a dry run); the
   build results do not record it as a separate row, so it is a property to confirm, not a recorded
   pass.
4. **How to tell pass from fail.** Pass = identical files. Fail = any differing line — a timestamp,
   minted run id or model/session id leaking into the plan. A differing line is a plan-output
   regression; report it, don't normalise the diff.
5. **Cost, permission or destructive warning.** None beyond B1's; the two temporary files under
   `/tmp` are yours to delete (see §3).

#### B3. Refusal codes before any side effect

*Traces to:* changed file `aidw/workflows/prompt.py` (`_phase_preflight`, `_phase_continuation`);
`design.md` §8.1/§14 exit codes; task prompt Requirement 6 (fail-closed order preserved) and its
`--from` validation note.

1. **Prerequisites.** As B1. No Pi, no credentials. `--dry-run` still validates these inputs before
   any write, so the refusals are observable without spending a model call.
2. **Steps, in order:**
   ```bash
   uv run --frozen aidw prompt 06 M1 M1.9 --max-revisions 0 --dry-run; echo "exit=$?"
   uv run --frozen aidw prompt 06 M1 M1.9 --from task-review-9 --dry-run; echo "exit=$?"
   uv run --frozen aidw prompt 06 M1 M1.99 --dry-run; echo "exit=$?"
   git worktree list
   git branch --list '06-M1.9'
   ```
3. **Expected observable result.** Three exit codes of `2`, each with its own stderr message:
   - `--max-revisions must be >= 1 (got 0).` (checked in `aidw/cli.py` before any work),
   - ``unknown stage `task-review-9` for the prompt loop with max_revisions=3: expected `task-prompt`, `task-review-1..3`, `task-review-fixes-1..2[-<n>]` and `task-review-reconcile-1..2` `` (the resolved default budget is `3`; adjust the numbers if you pass a different `--max-revisions`),
   - `roadmap task not found: phase=06 epic=M1 task=M1.99`.
   No worktree is added and no `06-M1.9` worktree appears; the branch listing shows no branch this
   invocation created.
4. **How to tell pass from fail.** Pass = exactly `2` for each invocation, each message as above, and
   `git worktree list` unchanged from before the sequence. Fail = any other exit code (`1`/`3`/`4`
   would mean a refusal moved to a different fail-closed stage after the refactor), a missing message,
   or a new worktree/branch.
5. **Cost, permission or destructive warning.** None. `--dry-run` writes nothing and no model is
   invoked; the third command's exit `2` is a usage refusal, not a defect in your roadmap.

#### B4. Real Pi-backed run on a disposable clone

*Traces to:* changed file `aidw/workflows/prompt.py` (`_phase_author` → `_phase_prompt` →
`_phase_revise`/`_revise_once` → `_phase_post_loop`); task prompt Requirements 6, 9 and the
"behaviour-preserving per §8.1" contract; `build-results.md` non-goal "a pull request — not yet
opened".

This is the only scenario that exercises the revision loop, the per-round summary and the post-loop
gate/commit/succeed tail against a real model. It is expensive and needs credentials, so it is
optional; everything cheaper is in A1–A3, B1–B3.

1. **Prerequisites.**
   - Pi installed and authenticated (`pi --version` succeeds; `aidw doctor`'s `pi` check is not a
     WARN), a model the repo's agent configs resolve, and a budget for paid model calls.
   - The change under test **committed** on `06-M1.9`: a local clone only carries commits, and in the
     recorded state the change is uncommitted (`git status` shows `M aidw/workflows/prompt.py` and
     untracked `tests/test_prompt_workflow_phases.py`). Committing is the delivery stage's job; if it
     has not happened, this scenario cannot be set up — record it as not exercised.
   - A disposable clone, because the workflow needs `main` checked out (the control worktree) while
     the task branch does not yet exist:
     ```bash
     git clone <local-path-or-url-of-this-repo> /tmp/aidw-it-06-M1.9
     cd /tmp/aidw-it-06-M1.9
     git checkout -B main 06-M1.9
     git branch -D 06-M1.9
     uv sync --frozen
     uv run --frozen aidw doctor
     ```
   - The roadmap entry `M1.9` is still unticked in the clone (it is until the roadmap stage flips it)
     and its earlier tasks `M1.1`–`M1.8` are ticked, so the predecessor check passes. `--no-fetch` is
     used because a disposable clone needs no origin freshness check.
   - Nothing else of yours may share the workspace root: the run creates a worktree at
     `<workspace>/06-M1.9` (`workspace_root` is the git common dir's parent; with the default,
     `aidw config show` reports the resolved paths).
2. **Steps, in order:**
   ```bash
   cd /tmp/aidw-it-06-M1.9
   uv run --frozen aidw prompt 06 M1 M1.9 --no-fetch --max-revisions 1; echo "exit=$?"
   uv run --frozen aidw runs list
   uv run --frozen aidw runs show <run-id-printed-above>
   git -C <workspace>/06-M1.9 log --oneline -1
   git -C <workspace>/06-M1.9 show --stat HEAD
   ```
3. **Expected observable result.** A `run:    <run-id>` line, the `task:` line, one
   `stage:  task-prompt …` line, one `round 1: findings=… fixes=…` line, one
   `approve-task-prompt: …` summary line, and `prompt workflow complete` with `branch: 06-M1.9` and
   `prompt: docs/task-prompts/06-M1.9-prompt.md`, exit `0`, **if** the reviewer approves round 1. With
   `--max-revisions 1` the single review is review-only: a non-approving review instead prints the
   gate summary and a blocked exit `3`, leaves the prompt uncommitted, and records the run
   `blocked` — that is the documented terminal-review path (`design.md` §17 G2), not a failure of
   this scenario. `aidw runs show <run-id>` reports `workflow: prompt`, `status: succeeded` (or
   `blocked`), `branch: 06-M1.9`, and one stage record per stage that ran. On success the last commit
   in the task worktree contains only `docs/task-prompts/06-M1.9-prompt.md`.
4. **How to tell pass from fail.** Pass = the exit code matches the path taken (`0` on approval, `3`
   on a terminal `Request changes`) **and** `aidw runs show` agrees (`succeeded`/`blocked`, one stage
   per name that printed) **and**, on exit `0`, the single commit touches only the prompt path. Fail =
   exit `1` with no stage error standing behind it, exit `2`/`4` for this valid invocation, a Python
   traceback, an exit `0` alongside a `Review verdict: Request changes`/`Blocked` summary (a
   successful-looking run accepting a non-approval — the risk the converged-`Continue` refactor was
   warned about), or, on exit `3`, a commit that landed anyway.
5. **Cost, permission or destructive warning.** **Paid model calls**: two Pi invocations at
   `--max-revisions 1` (author + review; more with a larger budget), billed to your account. Pi
   credentials are used and the model receives the roadmap entry, cited spec sections and repository
   context. The run creates branch `06-M1.9`, a git worktree at `<workspace>/06-M1.9`, a run directory
   under the workspace state root, and commits the prompt in the task worktree. It never merges or
   pushes. Deleting the clone or branch without the teardown steps in §3 destroys nothing outside
   `/tmp` and the disposable clone, but the worktree/branch must be cleared explicitly.

#### B5. Human-gate denial blocks the run and commits nothing

*Traces to:* changed file `aidw/workflows/prompt.py` (`_phase_post_loop`, `_mark_blocked`); task
prompt Requirement 9 ("a denied gate stays `_mark_blocked` + exit 3"); `design.md` §8.1/§9.4.

1. **Prerequisites.** As B4 (committed change, disposable clone on `main`, Pi installed and
   authenticated, budget for paid calls, `uv sync --frozen`, roadmap entry unticked). The denial is
   forced with `--deny-gates approve-task-prompt`, which `gates.decide` checks before `--yes`, so no
   interactive answer is needed.
2. **Steps, in order:**
   ```bash
   cd /tmp/aidw-it-06-M1.9
   uv run --frozen aidw prompt 06 M1 M1.9 --no-fetch --max-revisions 1 \
     --require-approval --deny-gates approve-task-prompt; echo "exit=$?"
   uv run --frozen aidw runs show <run-id-printed-above>
   git -C <workspace>/06-M1.9 log --oneline -1
   git -C <workspace>/06-M1.9 status --short
   ```
3. **Expected observable result.** Exit `3`. The gate summary line names `approve-task-prompt` with a
   `denied` decision and the denial mechanism, stderr reports that the gate was denied and the
   workflow is stopping, `aidw runs show` reports `status: blocked`, and the reviewed prompt is
   **uncommitted**: the task worktree's `git status --short` still shows
   `docs/task-prompts/06-M1.9-prompt.md` (and the worktree's `log` still shows the cloned
   `docs: add task prompt for 06-M1.9` commit, if that is HEAD). The author/review stages before the
   gate still recorded as they ran.
4. **How to tell pass from fail.** Pass = exit `3`, a `denied` gate record, run `blocked`, and the
   prompt present but uncommitted. Fail = exit `0`, a committed prompt, a missing gate record, or an
   exit code other than `3`/`0` for this invocation.
5. **Cost, permission or destructive warning.** As B4: **paid model calls** (author + review), Pi
   credentials used, branch and worktree created, state written. The denial itself commits nothing —
   but the uncommitted prompt and created branch/worktree are left behind for you to clear (§3), and
   design §13 forbids the tool from discarding them for you.

### C. Browser UI flows

No scenario. No changed file, build-results row or task-prompt statement in this change touches a
browser, a web page or a rendered UI — the diff is one Python workflow module plus one pytest module.
Adding a browser scenario here would be fabrication.

### D. External actions (cloud provider, AWS, deployed stack)

No scenario. Nothing in `aidw/workflows/prompt.py`, the new shape test or the task prompt reaches a
cloud account, an AWS API, a deployed stack or a hosted service; the workflow is local git, local
files and Pi model calls. The only paid external action in this guide is the model spend in B4/B5,
warned about there.

## 3. Teardown

Undo, in this order, whatever your runs created. If you ran only A1–A3, B1–B3, sections 1–3 below do
not apply to you.

1. **Local test artifacts (A1–A3).** `uv`'s `.venv/`, `.pytest_cache/` and `__pycache__/` are
   gitignored build artifacts; if you want them gone, remove those directories. No tracked file is
   touched by the gates, so `git status --short` must show exactly the state it showed before A1.
2. **Temporary dry-run files (B2).**
   ```bash
   rm -f /tmp/aidw-dry-1.txt /tmp/aidw-dry-2.txt
   ```
3. **Task worktree and branch (B4/B5).** From the clone root, remove the worktree first, then the
   local branch in the clone (`--force` is the only override design §13 allows for a worktree with
   uncommitted prompt edits; these are the same two commands the workflow prints in its branch-setup
   refusal):
   ```bash
   cd /tmp/aidw-it-06-M1.9
   uv run --frozen aidw worktree remove 06-M1.9 --force
   git -C <workspace>/main branch -D 06-M1.9
   ```
   `<workspace>` is the workspace root the plan's `branch-setup (planned)` line named; with the
   defaults it is the parent of the clone's git common dir (confirm with `uv run --frozen aidw config
   show`). The branch deletion is **destructive**: it deletes only the disposable clone's local
   branch, which is intentional here and must never be run in your real checkout.
4. **Run records (B4/B5).** The run directory is machine-local state under the workspace state root
   (`runs/<run-id>`, with the run id printed at the start of the invocation). No `aidw` command
   deletes a run, so remove it by path if you want the environment back:
   `rm -rf <workspace-state-root>/runs/<run-id>` — **destructive**: it destroys the recorded gate
   outcomes and stage logs for that run. Confirm the path is inside the state root (not the working
   tree) before deleting; leaving it in place is harmless and is the safe default.
5. **The disposable clone (B4/B5).**
   ```bash
   cd /
   rm -rf /tmp/aidw-it-06-M1.9
   ```
   **Destructive** to that directory only — it exists solely for this guide.
6. **Environment variables.** This guide exports none. If you set `AIDW_REPO`, `AIDW_WORKSPACE_DIR`,
   `AIDW_STATE_DIR`, `AIDW_RUN_ID`, `AIDW_STAGE` or `AIDW_GATE_DEFAULT` for a run, unset them in the
   shell that set them; they are otherwise not read by any step above.

If a scenario creates nothing (all of A1–A3 and B1–B3 except the gitignored test caches and the two
`/tmp` text files), that is stated above rather than left implicit.

## 4. Could not be exercised in this environment

- **The revision loop's multi-round shapes against a real model** — fix batches, reconcile stages, the
  M2 "Approve plus blocking findings" stop, the delta brief and the terminal review's findings-on-
  stderr shape. They need a reviewer model that returns `Request changes` and a fixer that responds;
  no deterministic hand procedure can force that, and AIDT's own tests are forbidden to invoke a real
  Pi model (`AGENTS.md`, `design.md` §15), so the recorded suite covers them with faked argv/plans
  only. Environment that would exercise them: a machine with an installed, authenticated Pi and a
  model budget (B4 with a larger `--max-revisions`, accepting whatever verdicts the model returns).
- **`--resume`, `--from <stage>` and `--from-prompt` continuations of a real run** — each requires a
  previously `blocked` or failed run produced by real Pi stages, i.e. the output of the scenario
  above. They are also destructive-adjacent (they rewrite the canonical prompt path or add a review
  round), so this guide does not script them. Environment: same Pi-capable machine, run only after
  B4 has produced a `blocked` run.
- **The one-run-per-worktree lock's contention refusal** — needs two simultaneous `aidw prompt`
  invocations against the same worktree. It is local and would be exercisable with two shells, but
  the guide does not include it because a race is not a reliable hand check.
- **Lint — recorded `unverified`, and carried as unverified here.** `build-results.md`'s Lint row
  says: *"this repo configures no linter, formatter or type-checker — `AGENTS.md` "Gates" and
  `design.md` §15 name `pytest` as the only verification; there is no lint command to run."* This
  guide therefore has no lint scenario and claims no lint result.
- **A pull request / GitHub interaction** — `build-results.md` records "Pull request: not yet opened —
  the /pr stage records it here once the PR exists". Delivery owns that; no scenario above opens,
  pushes or merges anything.
- **A browser UI or a cloud/AWS/deployed-stack action** — no surface in this change, so no environment
  can exercise one. If a later task adds such a surface, this guide must gain its own scenario rather
  than borrowing one.
- **`aidw prompt` against a different target repository** — the guide uses this repo because the
  `M1.9` entry, its cited spec sections and its `paths.*` defaults live here. Another target would
  need its own entry under its configured `paths.roadmap_dir`, a `paths.task_prompts_dir` and
  resolvable citations before the same steps apply.

**Recorded outcomes this guide does not re-verify:** the counts quoted in A1/A3 are
`build-results.md`'s, on tree `29e23f4ea1c1`, 2026-12-01. No gate, cloud, browser or deployed-stack
command was run while writing this document.
