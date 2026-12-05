# Integration test guide — C8.2, `P0 preflight`

## 1. What this guide covers

This is a **hand-run** procedure for the change on branch `07-C8.2`, which adds a `P0 preflight`
stage to `aidw prompt`: it reads one roadmap entry plus every spec section the entry cites,
writes `<paths.implementation_results_dir>/<phase>-<task>/preflight-report.md`, and makes the
workflow act on the report's bare `Verdict:` line (`READY` / `NEEDS A DECISION FIRST` /
`BLOCKED`) only after a pure, Pi-free completeness check (`_preflight_report_gaps`). On `READY`
the report is moved into the task worktree and committed with the authored prompt; a move that
cannot happen is fail-closed (exit 3, run marked blocked). The guide walks the surfaces the change
actually touches: the repository's own product-contract commands and test suite, the `aidw prompt`
CLI (its plan, its refusal-ladder seat, the verdict refusals, and the `READY` report lifecycle),
and the author-side contract in `prompts/task-prompt.md`. It also names the one external
dependency the change inherits — a paid Pi model invocation — because `P0` cannot produce a report
without one. **Nothing in this guide has been executed by the toolkit while writing it**: it is an
instruction document, and every command below is one a human runs in their own environment with
their own credentials.

## 2. Scenarios

### 2.1 The repository's existing tooling

Build results for this branch were recorded against tree `a93fe208079a`; the suite pass they cite
was reused from `aidw gate` for that identical tree (`3216 passed in 66.07s`, recorded at
`2026-12-05T00:21:29Z` by stage `cli`), not re-run by the recording stage.

#### T1 — `preflight.md` ships and resolves

1. **Prerequisites** — a checkout of this branch with the dev environment synced
   (`uv sync --frozen`). No credentials, no network, no Pi.
2. **Command(s) or steps** — from the repository root:

   ```bash
   uv run --frozen aidw prompts check
   ```

3. **Expected observable result** — `resolved repo prompts: 0 error(s), 0 warning(s)`, including
   `preflight.md -> prompts/preflight.md (toolkit default)`; exit 0.
4. **How to tell pass from fail** — pass: exit 0, zero errors **and** zero warnings, and
   `preflight.md` listed as a required prompt resolving to the toolkit default. Fail: any error or
   warning, a non-zero exit, or `preflight.md` absent/pointing elsewhere. (Build results record
   this as passed for tree `a93fe208079a`: `preflight.md -> prompts/preflight.md`, 0 errors.)
5. **Cost, permission or destructive warning** — none.

#### T2 — the new `preflight` agent config loads

1. **Prerequisites** — as T1.
2. **Command(s) or steps** —

   ```bash
   uv run --frozen aidw agents validate --strict
   ```

3. **Expected observable result** — `12 agent config(s): 0 error(s), 0 warning(s)`, exit 0.
   `agent-configs/preflight.yaml` is the twelfth and declares `read` + `bash` + `write`,
   `session: fresh` and `agents_md: agents/preflight/AGENTS.md`.
4. **How to tell pass from fail** — pass: exactly 12 configs, zero errors **and** zero warnings
   under `--strict`. Fail: 11 configs (the new one is not picked up), any error, or a warning
   promoted to failure. (Build results record this as passed: 12 configs, 0 errors, 0 warnings.)
5. **Cost, permission or destructive warning** — none.

#### T3 — the report-contract suite

1. **Prerequisites** — as T1. This suite uses the `prompt_workflow_harness` fake-stage seam and
   **never invokes a real Pi model**, so no provider credentials are needed.
2. **Command(s) or steps** —

   ```bash
   uv run --frozen pytest tests/test_prompt_workflow_preflight_report.py
   ```

3. **Expected observable result** — exit 0; every test in the module passes. The build results
   record the full suite as `3216 passed in 66.07s` and state explicitly that this module is
   covered by that pass (naming, among others,
   `test_a_dropped_seam_is_the_defect_this_checker_exists_for`,
   `test_needs_a_decision_first_refuses_exit_2_before_anything_exists`,
   `test_blocked_refuses_exit_3`, `test_a_report_defect_refuses_exit_3_before_the_verdict`,
   `test_ready_proceeds_to_the_author_and_moves_the_report`,
   `test_a_report_that_cannot_be_moved_blocks_the_run_before_the_author` and
   `test_a_dry_run_plans_the_preflight_and_writes_nothing`). The reused gate did **not** itemise
   per-test outcomes, so that per-test split is the build results' reading, not an independently
   observed line.
4. **How to tell pass from fail** — pass: exit 0 with no failures and no errors. Fail: any failed
   test, a collection error, or a **skipped** coverage of the report/lifecycle cases. Note that an
   earlier recording of this task did record a failure in this module
   (`test_ready_report_adoption_failure_cannot_finish_without_the_report`); the build results for
   tree `a93fe208079a` record that the implementation now refuses a failed report move through
   `_refuse_preflight_not_adopted` at exit 3 and that the suite passes. A failure here contradicts
   the recorded run — report it, do not round it to a pass.
5. **Cost, permission or destructive warning** — none. (The suite writes only temporary
   repositories under pytest's `tmp_path`.)

#### T4 — the neutrality sweep over `preflight.md`

1. **Prerequisites** — as T1; no model invocation.
2. **Command(s) or steps** —

   ```bash
   uv run --frozen pytest tests/test_prompt_neutrality.py
   ```

3. **Expected observable result** — exit 0; the sweep covers every toolkit prompt including the
   new `prompts/preflight.md`, tolerating the product token only inside `preflight-report.md`.
   Build results mark this row ✅ "covered by the passing full suite", with the same caveat that
   per-test outcomes were not itemised by the reused gate.
4. **How to tell pass from fail** — pass: exit 0 with the neutrality tests collected and passed.
   Fail: any assertion naming `preflight.md` or an unexpected product token. A failure is new
   evidence against the recorded suite pass; report it rather than treating the recorded pass as
   confirmation of your run.
5. **Cost, permission or destructive warning** — none.

#### T5 — the full suite

1. **Prerequisites** — as T1.
2. **Command(s) or steps** —

   ```bash
   uv run --frozen pytest
   ```

3. **Expected observable result** — exit 0, `3216 passed`. That is the build results' recorded
   observation for tree `a93fe208079a` (`3216 passed in 66.07s`), reused from `aidw gate` because
   the gate had already passed for identical content.
4. **How to tell pass from fail** — pass: exit 0 and 3216 passed. Fail: any failure, error or
   collection failure, or a materially different count (the tree or the suite changed). The
   build results report no subset rows, because a per-file breakdown would have required a re-run
   the gate deliberately avoided.
5. **Cost, permission or destructive warning** — none.

### 2.2 Custom CLI commands — `aidw prompt`

The scenarios below use a throwaway fixture target repo in the **supported layout** (a bare repo
with a `main` control worktree as its sibling), because `aidw`'s layout guards expect it. Build it
once, then reuse it. The roadmap and spec fixture text is copied verbatim from
`tests/prompt_workflow_harness.py` (`ROADMAP_FIXTURE` and `READ_PATH_FILES`), including the doubled
full stop in `per Design 09..`.

#### F0 — the fixture target repo

1. **Prerequisites** — `git` on `PATH`; a writable temporary directory; the two read paths the
   prompt preflight validates must exist in the fixture: `paths.task_prompts_dir` and
   `paths.build_results_template` (defaults `docs/task-prompts` and
   `docs/implementation-results/TEMPLATE.md`).
2. **Command(s) or steps** —

   ```bash
   WORK=/tmp/aidw-c82-fixture
   rm -rf "$WORK"
   mkdir -p "$WORK/seed"
   cd "$WORK/seed"
   git init -q -b main
   mkdir -p docs/tasks docs/task-prompts docs/implementation-results

   cat > "docs/tasks/03 - Test Phase.md" <<'EOF'
   # Phase 3: Test Phase

   ## Epic E4: Defensive Combat

   - [ ] **E4.1. Implement Total Defense** per Design 09..
     - Done when: applyTotalDefense returns the fixed effect.
   EOF

   cat > design.md <<'EOF'
   # Design

   ## 9. Test fixture

   A fixture section with prose, so a `Design 09` citation is non-empty.
   EOF

   printf '%s\n' '# Build results template' > docs/implementation-results/TEMPLATE.md
   : > docs/task-prompts/.gitkeep

   git add .
   git commit -qm init
   cd "$WORK"
   git clone --bare -q seed bare.git
   git worktree add -q "$WORK/control" main
   ```

   Result: workspace root `/tmp/aidw-c82-fixture`, control worktree
   `/tmp/aidw-c82-fixture/control`, bare common dir `/tmp/aidw-c82-fixture/bare.git`. No `origin`
   exists, so every real run below passes `--no-fetch`, which skips the fetch and the
   base-freshness comparison (documented in `aidw/workflows/prompt.py` and `README.md`).

3. **Expected observable result** — `git -C "$WORK/control" status --short` prints nothing (clean
   tree), and `git -C "$WORK/control" branch --show-current` prints `main`.
4. **How to tell pass from fail** — pass: exactly those two outputs and the roadmap file present
   at `docs/tasks/03 - Test Phase.md`. Fail: a dirty tree, another base branch, or a missing read
   path (the run would refuse before `P0`).
5. **Cost, permission or destructive warning** — writes only under `/tmp`; `rm -rf "$WORK"` is
   destructive but scoped to the fixture directory.

#### C1 — `--dry-run` plans `P0` and writes nothing

1. **Prerequisites** — F0; the toolkit environment synced; **no Pi needed**.
2. **Command(s) or steps** — from the toolkit repository root:

   ```bash
   uv run --frozen aidw --repo /tmp/aidw-c82-fixture/control prompt 03 E4 E4.1 --dry-run
   ```

3. **Expected observable result** — exit 0. The plan prints the stage line and the dry-run note
   (the second is one line in the output, with literal backticks around the verdict value):

   ```text
   stage:  preflight [succeeded] (planned) model=...
   [dry-run] the preflight writes no report; a real run refuses exit 2 when its verdict is `NEEDS A DECISION FIRST`.
   ```

   No `docs/implementation-results/03-E4.1/preflight-report.md` is created, and no `03-E4.1`
   worktree appears. (Asserted by `test_a_dry_run_plans_the_preflight_and_writes_nothing`, which
   the build results place under the passing suite, with the per-test caveat.)
4. **How to tell pass from fail** — pass: exit 0, the `preflight ... (planned)` line present, and
   `ls /tmp/aidw-c82-fixture/control/docs/implementation-results/03-E4.1` fails with "No such file
   or directory". Fail: a report file, a created worktree, a real Pi invocation, or a missing
   `preflight` plan line.
5. **Cost, permission or destructive warning** — none: no Pi, no writes, no network.

#### C2 — `P0` sits after the free checks: an unticked predecessor refuses at exit 4

1. **Prerequisites** — F0, with its roadmap replaced by an entry that has an unticked earlier task
   in the same phase file, committed so the control tree is clean.
2. **Command(s) or steps** —

   ```bash
   cat > "/tmp/aidw-c82-fixture/control/docs/tasks/03 - Test Phase.md" <<'EOF'
   # Phase 3: Test Phase

   ## Epic E4: Defensive Combat

   - [ ] **E3.1. An earlier unticked task** per Design 09..
     - Done when: it is unticked.

   - [ ] **E4.1. Implement Total Defense** per Design 09..
     - Done when: applyTotalDefense returns the fixed effect.
   EOF
   git -C /tmp/aidw-c82-fixture/control add .
   git -C /tmp/aidw-c82-fixture/control commit -qm "unticked predecessor"

   uv run --frozen aidw --repo /tmp/aidw-c82-fixture/control prompt 03 E4 E4.1 --no-fetch
   ```

3. **Expected observable result** — exit **4**. Stderr begins:

   ```text
   refusing: cannot author `E4.1` in phase file `03 - Test Phase.md`; earlier tasks in the same file are incomplete:
   ```

   followed by `E3.1`. No Pi invocation happens, no
   `docs/implementation-results/03-E4.1/preflight-report.md` is written, and no `03-E4.1`
   branch/worktree is created. (Asserted by
   `test_the_preflight_runs_after_the_free_checks_and_the_fetch`, under the passing suite with
   the per-test caveat.)
4. **How to tell pass from fail** — pass: exit code exactly 4, the stderr names `E3.1`, and the
   report path does not exist. Fail: exit 2 or 3 (that would mean `P0` ran and spent a model
   call), a report file, or a created worktree.
5. **Cost, permission or destructive warning** — none: the refusal precedes the paid stage and the
   network. `--no-fetch` only matters if the earlier checks somehow pass; keep it so no remote is
   needed.

#### C3 — a real preflight run acts on the verdict it writes (exit 2 / exit 3 / READY)

1. **Prerequisites** — the fixture on `main` with a **clean** working tree; `pi` on `PATH`,
   authenticated for the provider and model declared in `agent-configs/preflight.yaml`
   (`provider: deepseek`, `model: deepseek-v4-pro`). The verdict is produced by that model and
   **cannot be prescribed** by this guide: the fixture entry cites only a prose spec section, so a
   seam may or may not be judged open. Prerequisite check (documented in `README.md`):

   ```bash
   pi --list-models
   ```

2. **Command(s) or steps** — restore the clean single-entry fixture from F0, then run the real
   workflow and read the verdict it wrote before judging the exit code:

   ```bash
   uv run --frozen aidw --repo /tmp/aidw-c82-fixture/control prompt 03 E4 E4.1 --no-fetch; echo "exit=$?"
   cat /tmp/aidw-c82-fixture/control/docs/implementation-results/03-E4.1/preflight-report.md
   ```

3. **Expected observable result** — the report exists at
   `<paths.implementation_results_dir>/03-E4.1/preflight-report.md`, and its own bare `Verdict:`
   line determines the outcome:
   - `NEEDS A DECISION FIRST` → exit **2**; stderr contains a line beginning

     ```text
     refusing: cannot author `E4.1` in ...: its preflight verdict is `NEEDS A DECISION FIRST` (docs/implementation-results/03-E4.1/preflight-report.md).
     ```

     plus the line `Answer every decision the report enumerates ... remove the stale report, then
     re-run `aidw prompt`.` The report is left **untracked in the control worktree**, so
     `git -C /tmp/aidw-c82-fixture/control status --short` shows
     `?? docs/implementation-results/03-E4.1/preflight-report.md`.
   - `BLOCKED` → exit **3**; stderr contains a line beginning

     ```text
     blocked: the preflight for `E4.1` in ... reports `BLOCKED` (docs/implementation-results/03-E4.1/preflight-report.md).
     ```

     The report likewise stays untracked in the control worktree.
   - `READY` → the workflow prints
     `preflight: docs/implementation-results/03-E4.1/preflight-report.md [READY]` and continues
     into C4.

   In both refusal cases no `03-E4.1` branch/worktree exists (`uv run --frozen aidw --repo
   /tmp/aidw-c82-fixture/control worktree list` lists only `main`), there is no
   `docs/task-prompts/03-E4.1-prompt.md`, and no run record was created.
4. **How to tell pass from fail** — the discriminating check is the **correspondence** between the
   report's `Verdict:` value and the exit code: pass only if `NEEDS A DECISION FIRST` → 2,
   `BLOCKED` → 3, `READY` → continues to the author. Fail on any mismatch, on a refusal that still
   created a branch/worktree/prompt/run record, or on an unreadable `Verdict:` line. **The build
   results record no real model invocation**, so this outcome is unexercised by the recorded run —
   a human run here produces new evidence, never a confirmation of a recorded pass.
5. **Cost, permission or destructive warning** — **paid**: one real model invocation against the
   configured provider, charged to that provider's account/quota. The run writes the report in
   the control worktree; on a refusal it is left uncommitted on purpose and must be removed before
   re-running (teardown). Do not loop: each attempt spends again.

#### C4 — the `READY` lifecycle: report moved into the task worktree and committed with the prompt

1. **Prerequisites** — C3 ended with a `READY` verdict (or a clean fixture whose preflight report
   is `READY`); `pi` authenticated for the preflight, author and reviewer agents; clean control
   worktree on `main`; no leftover `03-E4.1` branch or worktree.
2. **Command(s) or steps** —

   ```bash
   uv run --frozen aidw --repo /tmp/aidw-c82-fixture/control prompt 03 E4 E4.1 --no-fetch; echo "exit=$?"
   uv run --frozen aidw --repo /tmp/aidw-c82-fixture/control worktree list
   git -C /tmp/aidw-c82-fixture/control status --short
   git -C /tmp/aidw-c82-fixture/03-E4.1 log -1 --stat
   ls /tmp/aidw-c82-fixture/03-E4.1/docs/implementation-results/03-E4.1/
   grep -n "## Open decisions (blocking)" /tmp/aidw-c82-fixture/03-E4.1/docs/task-prompts/03-E4.1-prompt.md
   ```

   (Substitute the worktree path `aidw worktree list` prints; the default `repo.branch_pattern`
   `{phase}-{task}` yields `03-E4.1`.)

3. **Expected observable result** — exit **0** after the author and review loop. The worktree list
   shows `03-E4.1`; `git status --short` on the **control** worktree prints nothing (the report was
   moved out); the task worktree's last commit lists **both**
   `docs/implementation-results/03-E4.1/preflight-report.md` and
   `docs/task-prompts/03-E4.1-prompt.md`; the report exists only inside the task worktree; the
   `grep` prints nothing (exit 1) because the authored prompt carries no
   `## Open decisions (blocking)` heading — the author cites the settled decisions instead.
4. **How to tell pass from fail** — pass: exit 0 **and** a clean control tree **and** one commit
   containing both owned paths **and** no report in the control worktree **and** no
   `Open decisions (blocking)` heading in the prompt. Fail: exit 0 with the report still in the
   control tree, a commit containing only the prompt, a surviving `preflight.md` (the artifact
   name must be `preflight-report.md`), or the blocking heading in the prompt.

   **Fail-closed move branch.** If the report cannot be moved into the task worktree (for example
   a full disk, a permission, or a path in the way), the run must stop rather than author. Expect
   exit **3**, stderr beginning

   ```text
   blocked: could not move the preflight report `docs/implementation-results/03-E4.1/preflight-report.md` into the task worktree (...).
   ```

   then a line beginning `The report is still in the control worktree.`; the author and review
   stages are **not** invoked, no commit exists in the task worktree, the report is still in the
   control worktree, and the run record's status is `blocked`. Treat any authoring after a failed
   move, or a prompt committed without the report, as a fail. (Asserted by
   `test_a_report_that_cannot_be_moved_blocks_the_run_before_the_author`, under the passing suite
   with the per-test caveat.)
   **Recorded status:** unexercised by the build results — no real invocation was recorded, and
   the lifecycle assertions are fake-stage tests.
5. **Cost, permission or destructive warning** — **paid**: the preflight, the author and up to
   `max_revisions` (default 3) review rounds each invoke a model. Creates a real branch
   `03-E4.1`, a real worktree under the workspace root, and one commit on that branch; it opens no
   pull request. Remove the worktree and branch in teardown; a failed-move run leaves the report
   behind and the task worktree present but empty.

#### C5 — the author-side contract names the preflight dependency and the sizing rule

1. **Prerequisites** — the branch checked out; no Pi, no fixture.
2. **Command(s) or steps** — from the repository root:

   ```bash
   grep -n -e "preflight-report.md" -e "sizing rule" -e "blocked: <reason>" \
     -e "Open decisions (blocking)" prompts/task-prompt.md
   ```

3. **Expected observable result** — matches in the author instructions: the bullet telling the
   author to read `preflight-report.md` under `paths.implementation_results_dir` and cite its
   settled decisions into `Requirements`; the bullet saying the prompt must carry **no**
   `Open decisions (blocking)` entry; the sizing-rule bullet whose refusal is the pre-existing
   `blocked: <reason>` channel (one entry per deliverable class); and the self-check item routing
   an unsettled seam to `blocked:`, never to the ask-if-ambiguous clause.
4. **How to tell pass from fail** — pass: all four tokens appear in those authoring paragraphs and
   no remaining instruction routes a foreseeable owner decision into the ask-if-ambiguous clause.
   Fail: the sizing rule absent, or an instruction still listing an owner decision under
   `Open decisions (blocking)`. (The rendered-text assertions
   `test_the_task_prompt_states_the_preflight_dependency_and_the_sizing_rule` and
   `test_the_task_prompt_no_longer_routes_an_open_decision_into_ask` sit under the passing suite,
   with the per-test caveat.)
5. **Cost, permission or destructive warning** — none: read-only inspection.

### 2.3 Browser UI flows

None. The change adds no route, page, screen or browser-rendered surface; every file it touches is
a prompt, an agent config, Python workflow code, a test, or documentation. There is no browser
scenario to run, and none is omitted by oversight.

### 2.4 External actions (model provider, network)

The change adds no cloud-provider command — no AWS, GCP or Azure surface is referenced in any
changed file, in the build results or in the task prompt. The only external actions it inherits
are:

- **A paid Pi model invocation** for `P0` (and, on `READY`, the author and review stages),
  exercised only through C3 and C4. It needs `pi` on `PATH`, authenticated for the provider and
  model in the relevant `agent-configs/*.yaml`, and it spends provider quota.
- **A `git fetch origin` of the base branch** in `aidw prompt`'s ladder, before `P0`. The fixture
  has no `origin` and every real run above passes `--no-fetch`, so that rung is not exercised by
  this guide (see section 4).

No external resource is created, so teardown has nothing cloud-side to delete.

## 3. Teardown

Run these after the scenarios; each is safe to skip when its target does not exist.

1. **Remove a stale report from the control worktree** (it is regenerable, and it must not survive
   into the next run, which requires a clean tree):

   ```bash
   rm -f /tmp/aidw-c82-fixture/control/docs/implementation-results/03-E4.1/preflight-report.md
   ```

2. **Remove the task worktree the run created** (also the empty worktree left by a failed report
   move). Prefer `aidw`'s own command; it refuses a dirty worktree unless forced:

   ```bash
   uv run --frozen aidw --repo /tmp/aidw-c82-fixture/control worktree remove 03-E4.1
   ```

   `--force` **discards uncommitted changes in that worktree** — use it only after inspecting
   `git -C /tmp/aidw-c82-fixture/03-E4.1 status`.

3. **Delete the branch** if it remains:

   ```bash
   git -C /tmp/aidw-c82-fixture/bare.git branch -D 03-E4.1
   ```

4. **Remove the machine-local run state** under the workspace root
   (`<workspace_root>/.aidw/state/<repo-slug>/`):

   ```bash
   rm -rf /tmp/aidw-c82-fixture/.aidw
   ```

5. **Remove the fixture workspace and its bare repo** (control worktree, `bare.git`, seed):

   ```bash
   rm -rf /tmp/aidw-c82-fixture
   ```

6. **Environment variables** — the guide sets none; if you used `$AIDW_REPO` instead of `--repo`,
   unset it (`unset AIDW_REPO`). No service, daemon or cloud resource was started. **This
   repository's own tree** is not modified by any scenario; if you deliberately pointed `--repo`
   at it, remove the untracked
   `docs/implementation-results/03-E4.1/preflight-report.md` (or the entry you ran) before leaving
   the branch.

## 4. Could not be exercised in this environment

- **A real Pi-produced preflight verdict (C3, C4).** The build results record no real model
  invocation — every refusal and lifecycle row they cite comes from
  `tests/prompt_workflow_harness.py`'s fake-stage seam. C3/C4 need an authenticated Pi provider
  (`deepseek` / `deepseek-v4-pro` per `agent-configs/preflight.yaml`, plus the author and reviewer
  agents' providers) and spend money. Environment that would exercise it: a developer workstation
  or CI job with Pi installed and provider credentials, run under a spend budget.
- **The malformed-report exit-3 refusal** (missing or malformed `Verdict:` line, a decision
  missing one of its four fields, coverage that drops/rewords a fragment, an unknown
  `cited <label>`). **Unconfirmed as a hand-run command**: `P0` writes the report and the workflow
  reads and validates it inside the same `aidw prompt` process, and `--resume` skips `P0`
  entirely — no documented flag, subcommand or seam lets an operator substitute a malformed
  report. The deterministic exercise is the automated suite
  (`tests/test_prompt_workflow_preflight_report.py`, under the recorded passing suite with the
  per-test caveat). Environment that would exercise it by hand: a debugger with a breakpoint
  between the stage's write and the checker, which is not a supported operator path.
- **The fail-closed report-move branch (C4).** Reproducing it by hand needs a filesystem failure
  during `shutil.move` (a full disk, a permission change, or a directory in the destination's
  place). Only the suite exercises it, by monkeypatching `shutil.move`; the build results record
  the exit-3 behaviour and the passing test, not a live filesystem failure.
- **The `origin` fetch and base-freshness rung before `P0`.** F0 has no remote and every real run
  uses `--no-fetch`, so the "P0 runs after the fetch" ordering is attested only by the tests and
  by the code's phase order. Environment that would exercise it: a clone with a real `origin`
  whose base branch can be moved behind or ahead of local `main`.
- **The sizing-rule refusal in a live author run.** The rule is visible and checkable in
  `prompts/task-prompt.md` (C5), but forcing an author agent to return `blocked: <reason>` for an
  oversized entry requires a deliberately oversized roadmap entry plus a paid author invocation,
  and the model's response is not deterministic. Only the rendered-text assertions cover it, and
  they are in the recorded passing suite with the per-test caveat.
- **Per-test attestation inside the reused gate.** The build results cite the full suite pass for
  tree `a93fe208079a` and explicitly note that the reused gate did not itemise per-test outcomes.
  T3/T4/T5 and the task-specific gate rows are therefore suite-level evidence, not per-test lines;
  this guide does not upgrade them.
- **No browser-only flow, deployed stack, hardware, or cloud account** is involved in this change,
  so none is listed as an unexercised surface — there is genuinely nothing of that kind to run.

The build results for this recording contain **no `unverified` rows**: every task-specific gate is
recorded as passing (with the per-test caveat above), so this guide carries no `unverified` row
forward. The rows above are unexercised *by this guide's hand-run procedure*, which is a different
statement from a recorded `unverified` build-results row.
