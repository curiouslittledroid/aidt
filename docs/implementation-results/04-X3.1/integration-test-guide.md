# Integration-test guide — 04-X3.1: a path-scoped stage must be reachable by the change set that needs it

## 1. What this guide covers

This is a hand-run procedure for verifying, on the `04-X3.1` branch, that an explicit
`aidw implement --from <stage>` wins over that stage's own `when=paths-changed` trigger (so
`I4 update-architecture` can be run for a change set that never touches
`paths.architecture_dir`), that a path-scoped stage which is *not* named still withholds with a
recorded reason, that `--from` does **not** override `I7 update-roadmap`'s `evidence-green`
withhold, and that `aidw doctor` WARNs about a repository-declared `when_paths` set that sits
wholly inside the writing stage's own write target while staying silent for the toolkit default.
It walks three surfaces: the repo's own tooling (`aidw doctor`), the `aidw implement` CLI
(argument validation, `--dry-run` planning, serial and `--parallel` dispatch, resume), and
target-repo configuration (`aidw/config.yaml` `workflows.implement.stages[].when_paths`).

**Nothing in this document has been executed by the toolkit** — no gate, no integration test,
no cloud call, no browser or deployed-stack action was run while writing it. A human performs
every step below in their own environment with their own credentials. Every command quoted here
is transcribed from the changed files, the build results, or the task prompt; nothing was
guessed. The one behaviour this guide cannot make cheap or free is the end-to-end forced run,
because it invokes a real Pi model (see §4).

The only documented end-to-end check of this task that the build results could not verify is the
`unverified` row: *"End to end: `aidw implement <prompt> --resume --from update-architecture`
runs `I4` on a change set that does not touch `docs/architecture` and records it `succeeded` —
requires a real Pi model invocation."* Scenario 2.3 carries that row as **unverified**; its
result is not claimed here.

---

## 2. Scenarios

### A. The repo's own tooling

#### A.1 The `path-scoped trigger` doctor check on the toolkit repo

1. **Prerequisites.** The `aidt` checkout at the `04-X3.1` branch, `uv` available, and the lock
   already synchronised (`uv sync --frozen` if it is not). The toolkit repo itself has no
   target-repo `aidw/config.yaml`, so it exercises the "no declared `when_paths`" silent path.
2. **Command(s) or steps.**
   ```bash
   uv run --frozen aidw doctor
   ```
3. **Expected observable result.** The report ends with
   `25 checks: 0 failed, 2 warning(s)` (`docs/implementation-results/04-X3.1/build-results.md`,
   Doctor row — a changed-count claim, so re-read the count you actually see), the process exits
   `0`, and the report contains a line for the new check reading
   `path-scoped trigger` with the detail
   `no declared when_paths set lies wholly inside its stage's write target`. The two WARNs
   recorded by the build results are pre-existing/environmental (`git — branch …, dirty working
   tree` and `mcp config — missing .mcp.json`) and are not this change's.
4. **How to tell pass from fail.** Pass: the `path-scoped trigger` row is present with the `ok`
   symbol and that detail, and the exit status is `0`. Fail: the row is missing, carries
   `warn`/`fail`, or the exit status is non-zero. Note that a different total check count is not
   a failure of this change unless the `path-scoped trigger` row itself is wrong.
5. **Cost, permission or destructive warning.** None. Read-only; no model, no network write.

### B. Custom CLI (`aidw implement`)

All scenarios in this group need a target repo that is already in the supported layout
(control worktree plus the task worktree `aidw prompt` created for the branch) and a task
prompt committed inside the worktree. The exact prompt path is repo-specific: use the branch's
own prompt file under the resolved `paths.task_prompts_dir`.

#### B.1 `--from` name validation is unchanged and costs nothing (`--dry-run`)

1. **Prerequisites.** A target repo whose branch has an existing task prompt committed inside
   its task worktree, and a task id the prompt names. No Pi model call is needed for this
   scenario: `--dry-run` plans only and `--from` is validated against the planned stage names
   **before** any lookup.
2. **Command(s) or steps.** From the control worktree of the target repo (or with a global
   `--repo <path>` **before** the subcommand, e.g. `aidw --repo <path> implement …`), run the plan with a valid stage name, then with
   a bogus one:
   ```bash
   uv run --frozen aidw implement <path/to/branch-task-prompt.md> --dry-run --from update-architecture
   uv run --frozen aidw implement <path/to/branch-task-prompt.md> --dry-run --from not-a-stage
   ```
3. **Expected observable result.** The first command prints `branch:`, `prompt:`, then one
   `"<id> <name> [<status>] (planned) agent=… model=…"` line per planned stage — one of which
   begins with the id `I4` and the name `update-architecture` — followed by
   `gate (planned): …` and `dry-run complete; Pi not invoked`; exit `0`. The second command
   prints to stderr ``unknown stage `not-a-stage` (expected one of <comma-separated stage
   names>)`` and exits `2`.
4. **How to tell pass from fail.** Pass: the valid name plans every stage and exits `0`; the
   bogus name refuses with the `unknown stage` message listing the real names and exits `2`.
   Fail: a valid name is refused, or a bogus name plans a run. **A dry run cannot demonstrate
   the override itself** — it plans all stages without evaluating any withhold — so do not read
   it as proof that `I4` was forced; that is scenario B.3.
5. **Cost, permission or destructive warning.** None: `--dry-run` invokes no Pi model and
   creates no run state. (It does take the per-worktree run lock; a peer run in the same
   worktree makes it refuse with exit `4`, not fail.)

#### B.2 A non-named path-scoped stage still withholds (serial dispatch)

1. **Prerequisites.** A target repo in the supported layout whose branch diff (the run's change
   set against `repo.base_branch`) contains **no** path under the resolved
   `paths.architecture_dir` (default `docs/architecture`), Pi installed and configured, and
   model credentials valid — this scenario runs a real workflow from the named stage onward.
   Budget the model spend of every stage after the named one (`I5`, `I8`, `I9`, `I7` and, if the
   gate is green, `I6`).
2. **Command(s) or steps.** Name a stage that is *not* `I4` and sits before it, e.g.
   `update-traceability` (`I3`), on a fresh run:
   ```bash
   uv run --frozen aidw implement <path/to/branch-task-prompt.md> --from update-traceability --yes
   ```
   Then inspect the run record:
   ```bash
   uv run --frozen aidw runs list
   uv run --frozen aidw runs show <run_id>
   ```
3. **Expected observable result.** During the run, `I4 update-architecture` is reported as a
   withheld stage: the block head reads `stage:  I4 update-architecture [skipped]` and the next
   line reads
   `skipped: no changed path matches the declared when_paths (docs/architecture): the change
   set does not touch any of them`. `error` is unset (`[skipped]`, never `[failed]`), and the run
   itself is not failed by the skip. In `runs show <run_id>`, the `update-architecture` stage is
   listed with status `skipped`.
4. **How to tell pass from fail.** Pass: `I4`'s block says `[skipped]` **and** carries the
   `no changed path matches the declared when_paths` reason, with no `error` line. Fail: `I4`
   runs (any model invocation reported for it) on a change set that does not touch the
   architecture directory, or it is recorded `failed`, or the skip appears for every stage
   (which would mean the change set could not be computed — a different, fail-open path).
5. **Cost, permission or destructive warning.** **Cost:** real Pi model invocations from the
   named stage onward, billed to your model provider. `--yes` auto-approves every gate, so a
   gate that would normally stop for a human proceeds. The later stages write into the task
   worktree (build results, summary, guide, roadmap tick) and `I6` would open/update a PR.
   Drop `--yes` if you want to approve each gate by hand.

#### B.3 A forced `I4` runs on a change set that matches nothing it watches — **unverified**

This is exactly the build-results row marked `unverified` ("requires a real Pi model
invocation"). The suite pins the same behaviour by replaying the `04-B4.1` shape with a faked
stage result; this scenario is the live version the build results did **not** exercise, so no
outcome is claimed for it here.

1. **Prerequisites.** An existing `implement` run on the branch whose change set touches nothing
   under the resolved `paths.architecture_dir` (for example the run from B.2, which recorded
   `I4` as `skipped`). `--resume` refuses with exit `2` (`no implement run to resume for
   <branch>.`) when there is no such run. Pi installed, model credentials valid, and budget for
   the model spend of `I4` plus every stage after it (`I7`, and `I6` only if the gate is green).
2. **Command(s) or steps.**
   ```bash
   uv run --frozen aidw implement <path/to/branch-task-prompt.md> --resume --from update-architecture --yes
   ```
   Then inspect the run:
   ```bash
   uv run --frozen aidw runs show <run_id>
   ```
3. **Expected observable result** (per the task prompt's Done-when and the replayed test, **not**
   observed live by this task): `I4 update-architecture` is invoked and its block reports
   `stage:  I4 update-architecture [succeeded]` with **no** `skipped:` line, and `runs show`
   lists `update-architecture` with status `succeeded`, even though the branch diff still
   touches nothing under the architecture directory. Stages before the named one are not
   re-run. If the recorded test verdict still fails an in-scope criterion, the run stops before
   `I6 pr` and prints the `--from test` re-test hint with exit `3` — that is the unchanged
   `I7`/`I6` gate rule, not a failure of the override.
4. **How to tell pass from fail.** Pass: `I4` is recorded `succeeded` and has no
   `skip_reason` artifact while the change set matches none of its declared prefixes. Fail: `I4`
   is skipped again with the `no changed path matches …` reason, or a *different* stage is
   invoked/skipped in its place. The overall run's exit status does **not** discriminate this
   check — a red test verdict legitimately exits `3` even when the override worked, so read the
   `I4` stage record, not the run exit code.
5. **Cost, permission or destructive warning.** **Cost:** a real Pi model invocation for `I4`
   and every later active stage. `--yes` auto-approves gates. `I4` rewrites architecture
   documents under the resolved `paths.architecture_dir` in the task worktree, and a green gate
   would let `I6` commit and open/update the PR — review `git status`/`git diff` in the
   worktree afterwards. Nothing here is irreversible until `I6` pushes, but the PR publication
   is an external write.

#### B.4 The same override on the `--parallel` dispatch path

1. **Prerequisites.** As B.3, on a repo whose effective `parallel_groups` include the default
   pair `[test, update-architecture]` (the toolkit default, used when the config declares no
   groups).
2. **Command(s) or steps.** Same as B.3 with `--parallel` added, on the run from B.2:
   ```bash
   uv run --frozen aidw implement <path/to/branch-task-prompt.md> --resume --from update-architecture --parallel --yes
   ```
3. **Expected observable result.** `I4 update-architecture` is invoked exactly once and is
   recorded `succeeded`; no other member of the group is forced, and `I4` is not run twice
   (once concurrently, once serially).
4. **How to tell pass from fail.** Pass: exactly one `update-architecture` stage record, status
   `succeeded`, no `skip_reason` for it. Fail: `I4` is skipped under `--parallel` although it is
   named, or its record appears twice.
5. **Cost, permission or destructive warning.** As B.3, plus concurrency: two stages touch the
   worktree at once, which is the run's normal money-spend shape but makes a half-inspected
   worktree harder to read.

#### B.5 `--from update-roadmap` must not override the `evidence-green` withhold

1. **Prerequisites.** An existing run on the branch whose recorded gate evidence is **red** for
   at least one gate (i.e. the situation in which `I7 update-roadmap` normally withholds the
   roadmap tick). Pi installed and configured — this is a real run.
2. **Command(s) or steps.**
   ```bash
   uv run --frozen aidw implement <path/to/branch-task-prompt.md> --resume --from update-roadmap --yes
   ```
3. **Expected observable result.** `I7 update-roadmap` is **not** invoked. It is reported as
   `stage:  I7 update-roadmap [skipped]` with a `skipped:` reason that names the failing gate
   evidence (the suite writes the gate name into the skip reason, e.g. `suite`), and the
   roadmap checkbox in `paths.roadmap_dir` is unchanged (compare
   `git diff -- <roadmap file>` in the worktree before and after).
4. **How to tell pass from fail.** Pass: the tick stage is `skipped` with a reason naming the
   red evidence **and** the roadmap file bytes are identical before and after. Fail: the tick
   stage runs, the checkbox flips, or the skip reason is the path-scoped one (which would mean
   the wrong withhold fired).
5. **Cost, permission or destructive warning.** **Cost:** real model spend for whatever stages
   are active from `update-roadmap` onward; `--yes` auto-approves gates. Destructive risk if the
   check fails: a forced tick would edit a tracked roadmap file in the worktree — revert it with
   `git checkout -- <roadmap file>` in the worktree, do not commit it.

### C. Target-repo configuration and the `aidw doctor` WARN

The new check reads the **declared** `workflows.implement.stages[].when_paths` of a stage whose
registry definition carries `when=paths-changed`, and compares it with the **resolved**
`paths.architecture_dir`. The declared `stages` list replaces the workflow's whole list, so it
must carry every core id in registry order (`I1 I2 I3 I4 I5 I8 I9 I7 I6`); omitting or
reordering a core id is a `target config` ERROR, not this check.

#### C.1 WARN on a declared self-defeating `when_paths` set

1. **Prerequisites.** A target repo in the supported layout whose `uv run --frozen aidw --repo <control> doctor` currently reports `0 failed` (so the only new line is attributable
   to this change), with `paths.architecture_dir` at its default. Back up any existing
   `aidw/config.yaml` first.
2. **Command(s) or steps.** Write `aidw/config.yaml` in the target repo root:
   ```yaml
   schema_version: 1
   workflows:
     implement:
       stages:
         - id: I1
         - id: I2
         - id: I3
         - id: I4
           when_paths:
             - docs/architecture
         - id: I5
         - id: I8
         - id: I9
         - id: I7
         - id: I6
   ```
   Then run doctor against that repo (the global `--repo` precedes the subcommand):
   ```bash
   uv run --frozen aidw --repo <path/to/control/worktree> doctor
   ```
3. **Expected observable result.** One line with the `warn` symbol named `path-scoped trigger`
   whose detail names the stage `I4 update-architecture`, the declared set
   `when_paths (docs/architecture)`, its own `write target (docs/architecture)`, and the escape
   hatch ``--from update-architecture``. The summary line counts one more warning than the
   baseline and still `0 failed`, and the exit status is `0` (a WARN never moves the exit code).
4. **How to tell pass from fail.** Pass: the `path-scoped trigger` row is `warn`, its text
   contains all four of `I4 update-architecture`, `when_paths`, `docs/architecture` **and**
   `--from update-architecture`, failures are `0`, and the exit status is `0`. Fail: no such row
   appears, the row is `fail`, or the process exits non-zero.
5. **Cost, permission or destructive warning.** None for cost (read-only). **Destructive
   warning:** this writes `aidw/config.yaml` into the target repo — a tracked file in most
   repos — which changes how every subsequent run of that repo behaves. Restore or delete it in
   §3.

#### C.2 Silent when a declared prefix lies outside the write target

1. **Prerequisites.** Same repo as C.1, with the same declared stage list.
2. **Command(s) or steps.** Change only the `I4` entry's `when_paths` so it names repository
   input that is *not* the stage's own output directory, then re-run the same doctor command:
   ```yaml
         - id: I4
           when_paths:
             - docs/architecture
             - docs/diagrams
   ```
   ```bash
   uv run --frozen aidw --repo <path/to/control/worktree> doctor
   ```
3. **Expected observable result.** The `path-scoped trigger` row returns to `ok` with
   `no declared when_paths set lies wholly inside its stage's write target`, and the warning
   count returns to the baseline.
4. **How to tell pass from fail.** Pass: the row is `ok` and no warning names this stage. Fail:
   the row still `warn`s although one declared prefix (`docs/diagrams`) is outside the resolved
   architecture directory.
5. **Cost, permission or destructive warning.** None for cost (read-only). Same
   `aidw/config.yaml` write warning as C.1.

#### C.3 Silent for the toolkit default (no `when_paths` key)

1. **Prerequisites.** Same repo as C.1.
2. **Command(s) or steps.** Remove the `I4` entry's `when_paths` key entirely (keep the declared
   stage list), then re-run:
   ```yaml
         - id: I4
   ```
   ```bash
   uv run --frozen aidw --repo <path/to/control/worktree> doctor
   ```
3. **Expected observable result.** `path-scoped trigger` stays `ok`: an absent key is the
   toolkit default (`docs/architecture` in the registry) and is deliberately not WARNed — the
   `I4` registry comment documents it and `--from update-architecture` is its escape hatch. The
   toolkit repo's own doctor run (scenario A.1) is the no-config equivalent of this case.
4. **How to tell pass from fail.** Pass: `ok` with no warning for `I4` and failures still `0`.
   Fail: the row `warn`s on the default, or a second, duplicated warning appears for the same
   stage (an explicitly empty `when_paths: []` is a *different* existing WARN about the stage
   becoming unconditional — that one legitimately appears for `[]`, never together with this
   check's message).
5. **Cost, permission or destructive warning.** None for cost (read-only). Same
   `aidw/config.yaml` write warning as C.1.

### D. Browser UI flows and external actions

None. No changed file, build-results row or task-prompt statement names a browser UI, an HTTP
route, a cloud-provider command or any other external write besides GitHub PR publication by
`I6` (which is exercised only as an incident of the real-run scenarios above and is the
delivery stage's own concern). No scenario is written for them because there is no evidence of
such a surface in this change.

---

## 3. Teardown

- **`aidw/config.yaml` in the target repo (C.1–C.3).** Restore the backup you took before C.1,
  or, if the repo had none, delete the file you created:
  `rm <target>/aidw/config.yaml` (and `rmdir <target>/aidw` if it is now empty). Confirm with
  `git status` in the control worktree that the file is no longer modified or untracked, then
  re-run `uv run --frozen aidw --repo <control> doctor` and check the `path-scoped trigger` row
  is back to its baseline state.
- **Run state from B.*.** Runs live under the per-repo state root (machine-local, never
  committed) and are keyed by worktree; `uv run --frozen aidw runs list` shows them. Leave the
  run records in place while you cite the evidence, and delete the run directories you created
  for this exercise when you are finished with them (`<state root>/runs/<run_id>`, resolved from
  the target repo, not from this document).
- **Worktree changes from B.2–B.5.** The stages wrote into the task worktree (build results,
  summary, guide, roadmap tick) and `I4` rewrote documents under `paths.architecture_dir`.
  Inspect with `git status`/`git diff` **in the task worktree** and either commit them as the
  run intended or revert the files you did not mean to keep
  (`git checkout -- <path>` / `git restore <path>` per file). Nothing in this guide tells you to
  discard a change you wanted; do not run destructive resets on a branch other work depends on.
- **PR opened by `I6` (only on a green gate).** If a real run reached `I6`, it may have pushed
  the branch and opened or updated a pull request. That is an external write: either keep it
  (the normal delivery path) or close it — this guide does not close it for you.
- **Environment variables.** None are required or set by any scenario above; if you set
  `AIDW_REPO` instead of using the global `--repo`, unset it (`unset AIDW_REPO`) so later
  commands resolve the target from the cwd again.
- **Scratch repositories (optional).** If you built a throwaway target repo for C.*, delete it
  with the same tooling you created it with; no deployed resource, cloud account or browser
  state was created by any scenario, so nothing else needs tearing down.

---

## 4. Could not be exercised in this environment

- **The end-to-end forced run (B.3, B.4).** The build results mark it `unverified` with the
  reason "requires a real Pi model invocation; `AGENTS.md` forbids a test invoking one and this
  record stage runs no model". It therefore stays unverified here. Environment that would
  exercise it: a developer machine with Pi installed, valid model-provider credentials, and a
  target repo in the supported layout whose branch has an existing implement run — i.e. a paid
  model invocation, not a harness check. The behaviour's shape is pinned only by the replayed
  `tests/test_implement_workflow.py` case in the recorded full-suite run.
- **Any real `aidw implement` run at all (B.2, B.5 included).** These spend money at a model
  provider and, on a green gate, publish to GitHub through `gh`. Neither a provider account nor
  a GitHub credential is assumed to exist in a normal developer environment; anybody running
  them needs both, plus the repo's gate commands to pass, so they are deliberately not part of
  the free path.
- **GitHub PR publication by `I6 pr`.** Only reachable as the tail of a real, fully green run
  and it writes to a remote (repository, branch push, pull request). It needs a `gh`-authenticated
  account with write permission on the target repo and a reachable remote; it is not exercised
  by any command in this guide.
- **A production-only target repository.** The doctor scenarios (C.*) assume a repo whose
  current `aidw doctor` reports `0 failed`, and they temporarily edit `aidw/config.yaml`. A
  production repo you must not reconfigure cannot host C.*; use a scratch clone or a
  non-production target repo there instead.
- **No browser, cloud-provider (for example AWS), hardware or deployed-stack surface exists for
  this change.** Nothing in the changed files (`aidw/verification.py`,
  `aidw/workflows/implement.py`, `aidw/stage_registry.py`, `aidw/doctor.py`, `design.md` and the
  four test modules), the build-results rows, or the task prompt names one, so there is nothing
  to declare as untested in those categories — the honest statement is that they are out of
  scope, not that they were skipped.
