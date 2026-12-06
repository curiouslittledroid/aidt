# Integration test guide — 07-C8.3

## 1. What this guide covers

This is a hand-run procedure for branch `07-C8.3`, which takes the planning preflight back out
of `aidw prompt` as an in-run stage (`P0`) and replaces it with a local, zero-Pi free-check rung
that reads a committed `preflight-report.md` produced by a human, gated on the new opt-in
top-level key `require_preflight`. It walks three surfaces: the repository's own local tooling
(the task's named pytest subset, `aidw prompts check`, the schema diff and the retired-surface
sweep), the configuration surface (`aidw config show` in this repo, in a repo that does not
declare the key, and with a non-boolean value), and the `aidw prompt` rung itself (dry run, the
four exit codes, the READY path, the control-worktree rule, the opt-out bypass and the takeover
skip). Nothing below has been executed by the toolkit: every step instructs the human reader,
and the outcome columns quote only what `07-C8.3/build-results.md` records, including the rows it
records as `unverified` or only partially observed.

## 2. Scenarios

### Group A — Existing repository tooling (local, no Pi, no network)

#### A1. The task's named pytest subset is green

1. **Prerequisites.** A checkout of branch `07-C8.3` with `uv` installed and `uv sync --frozen`
   already completed (the recorded install step passed with the frozen lock untouched). No Pi
   binary, no credentials, no network.
2. **Command(s) or steps.** From the repository root:
   `uv run --frozen pytest tests/test_prompt_workflow_preflight_report.py tests/test_prompt_workflow_preflight.py tests/test_target_config.py tests/test_target_repo_config_doc.py tests/test_workflow_stages_doc.py`
3. **Expected observable result.** Exit status 0 and a pytest summary line reporting zero
   failures. The recorded full-suite pass is `3343 passed in 59.13s`, which includes these five
   modules; the build results deliberately carry **no per-file count** for this subset, so do not
   expect a specific subset total.
4. **How to tell pass from fail.** Exit status is 0 and the summary reports no `failed` and no
   `error`. Any failure or collection error in those five modules is a fail, even if other
   modules pass.
5. **Cost, permission or destructive warning.** none — local CPU only (the suite's `-n auto`
   setting makes it parallel, and the modules spawn temporary git repos of their own).

#### A2. The retained `preflight.md` prompt still resolves, unreferenced

1. **Prerequisites.** Same checkout; `uv sync --frozen` done. No Pi, no network.
2. **Command(s) or steps.** `uv run --frozen aidw prompts check`
3. **Expected observable result.** Exit status 0; `preflight.md` appears in the resolved-prompt
   list and maps to the toolkit's bundled prompt copy (not a target-repo override); the final
   line reads `resolved repo prompts: 0 error(s), 0 warning(s)` (the recorded pass).
4. **How to tell pass from fail.** Exit status 0 and the final summary line reports
   `0 error(s)`. A non-zero exit, an `ERROR` issue block, or `preflight.md` missing from the
   resolved list is a fail — the task deliberately keeps that prompt, its `REQUIRED_PROMPTS`
   row and `agent-configs/preflight.yaml`.
5. **Cost, permission or destructive warning.** none.

#### A3. The schema diff is one added property and nothing else

1. **Prerequisites.** The branch checked out; the base branch (`repo.base_branch`, `main`) is
   available locally for the diff.
2. **Command(s) or steps.**
   `git diff --stat main -- docs/specs/aidw-config.schema.json`
   then
   `git diff main -- docs/specs/aidw-config.schema.json`
3. **Expected observable result.** One added `require_preflight` property object of type
   `boolean` — recorded as `4` insertions and `0` deletions in that file — and no other hunk.
4. **How to tell pass from fail.** The stat line shows only insertions (`4 +`, no `-` lines) and
   the full diff contains exactly one added JSON property. Any modification, removal or second
   added property is a fail.
5. **Cost, permission or destructive warning.** none — read-only git.

#### A4. The retired surface is gone

1. **Prerequisites.** The branch checked out.
2. **Command(s) or steps.**
   `git grep -n "_invoke_preflight_stage" -- aidw/`
   `git grep -n "P0" -- aidw/`
   and read `aidw/stage_registry.py`'s `_PROMPT.stages` entry (search for `_PROMPT =`).
3. **Expected observable result.** The first command prints nothing and exits 1 (no match). The
   second prints only explanatory comment lines in `aidw/stage_registry.py` (the recorded
   inspection found two, at lines 48 and 754; line numbers shift as the file grows), never a
   registry entry and never a quoted `"P0"` stage-id literal. `_PROMPT.stages` opens with `P1`
   plus the review loop and contains no `P0`.
4. **How to tell pass from fail.** Any `_invoke_preflight_stage` match under `aidw/`, or any
   `P0` that is a stage id/registry entry rather than prose in a comment, is a fail. A `git grep`
   exit status of 1 on the first command is the *pass* condition, not an error.
5. **Cost, permission or destructive warning.** none.

### Group B — Custom CLI: the configuration surface (`aidw config show`)

#### B1. This repository resolves the key from its own config

1. **Prerequisites.** Branch `07-C8.3` checked out in the repository that declares
   `require_preflight: true` in its target config (`docs/aidw/config.yaml` here, reached through
   the root `aidw.config.yaml` pointer). `uv sync --frozen` done.
2. **Command(s) or steps.** From the repository root: `uv run --frozen aidw config show`
3. **Expected observable result.** Among the resolved leaf lines, exactly
   `require_preflight: True (config)` — the recorded observation. The command exits 0.
4. **How to tell pass from fail.** The leaf line reads `True` with provenance `config`. `False`
   (any provenance), `unset`, or a missing leaf is a fail. A loader error block on stderr with a
   non-zero exit is also a fail.
5. **Cost, permission or destructive warning.** none — display-only; the command writes nothing.

#### B2. The same value in the JSON view

1. **Prerequisites.** As B1.
2. **Command(s) or steps.** `uv run --frozen aidw config show --json`
3. **Expected observable result.** One JSON object whose `config` map is the flat dotted-path
   dump; `config.require_preflight` equals `{"value": true, "source": "config"}` and the key is
   present in that map (not omitted, not `{"value": null}`).
4. **How to tell pass from fail.** Parse the JSON and compare `config.require_preflight`
   against that exact object. An absent key, a `null` value, or a `source` other than `config`
   is a fail; invalid JSON is a fail.
5. **Cost, permission or destructive warning.** none.

#### B3. A repo that does not declare the key resolves the toolkit default

1. **Prerequisites.** A scratch git repository that contains no target config: create an empty
   directory outside this repository (the walkthrough uses `/tmp/aidw-c833-scratch`) and run
   `git init` in it. `uv sync --frozen` done in the
   toolkit checkout. No report, no roadmap, no `aidw/config.yaml` needed.
2. **Command(s) or steps.** From the toolkit repository root, pointing the global `--repo`
   option at the scratch directory (`/tmp/aidw-c833-scratch` here):
   `uv run --frozen aidw --repo /tmp/aidw-c833-scratch config show`
3. **Expected observable result.** Exit status 0 and the leaf line
   `require_preflight: False (default)` — `False` with provenance `default`, **not** `unset`,
   because the key is a resolved boolean with a toolkit default.
4. **How to tell pass from fail.** Provenance is `default`. `unset`, a missing leaf, or any
   non-zero exit is a fail. (This row is `unverified` in the build results: exercising it needs a
   scratch target repo, and it was recorded as pinned by `tests/test_target_config.py` in the
   full-suite pass instead.)
5. **Cost, permission or destructive warning.** Creates one scratch directory and its `.git`;
   no network, no credentials. Remove the scratch directory in teardown.

#### B4. A non-boolean value is refused, naming the field

1. **Prerequisites.** The scratch git repository from B3, plus a target config at
   `/tmp/aidw-c833-scratch/aidw/config.yaml` containing `require_preflight: yes-ish` (any non-boolean
   string). The documented contract is that a bare `require_preflight:` — YAML `null` — is
   refused the same way.
2. **Command(s) or steps.** `uv run --frozen aidw --repo /tmp/aidw-c833-scratch config show`
3. **Expected observable result.** Exit status 1 (`EXIT_STAGE_FAILURE`); an issue block on
   stderr naming `require_preflight` and the expected/actual type; no resolved output on stdout,
   and empty stdout in the `--json` form.
4. **How to tell pass from fail.** Non-zero exit with the field named on stderr and no resolved
   leaves printed on stdout. Exit 0 with `False`/`True` resolved, or a traceback, is a fail.
5. **Cost, permission or destructive warning.** none beyond the scratch files; edit and delete
   `/tmp/aidw-c833-scratch/aidw/config.yaml` in teardown.

### Group C — Custom CLI: the `aidw prompt` preflight rung (local, zero-Pi)

The build results record every real-run step below as `unverified` (a real run acquires the run
lock, creates run state and invokes Pi, all of which the record stage must not do) or, for C1,
only partially observed. They remain unverified here: the guide tells you how to exercise them,
it does not report having done so.

#### C1. `--dry-run` prints the rung's note, plans no preflight row and writes nothing

1. **Prerequisites.** The repository on `07-C8.3`, `uv sync --frozen` done. **No active `aidw`
   run in this worktree**: an active run holds the one-run-per-worktree lock under
   the state root's `locks` directory, and a second invocation is refused exit 4 before planning. The build
   results observed exactly that: `another aidw run is already active in worktree
   …/07-C8.3 (it holds …/locks/07-C8.3-….lock)` printed by `aidw.lock.RunLocked`. Finish or stop
   the other run first.
2. **Command(s) or steps.** From the repository root:
   `uv run --frozen aidw prompt 08 MR1 MR1.1 --dry-run`
3. **Expected observable result.** Exit status 0, no writes (no run directory, no branch, no
   worktree, no report), the `[dry-run] a real run will fetch …` line, and this note verbatim
   (the recorded observation):

```text
[dry-run] `require_preflight` is true: a real run requires the committed report `docs/implementation-results/08-MR1.1/preflight-report.md` (produced with the human-run `pi -p` over `.pi/prompts/task-preflight.md`), refuses exit 2 when it is absent, and never writes one.
```
   The plan shows a `stage:  task-prompt …` line and a
   `stage:  task-review-1 … (planned) model=…` line, then `dry-run complete; Pi not invoked`.
   There is **no** `preflight` stage line.
4. **How to tell pass from fail.** Exit status 0, the note present verbatim with that exact
   report path and producer, both stage lines present, no `preflight` row, and `git status`
   unchanged afterwards. Exit 4 with `RunLocked` means the prerequisite was not met (retry after
   the other run ends), not that the change failed. A printed `preflight` stage, a missing note,
   or any created file is a fail.
   Recorded status: the note was observed verbatim, but the run exited 4 on the lock, so the
   exit-0/two-stage-plan half is **unverified** in the build results.
5. **Cost, permission or destructive warning.** none — a dry run invokes no Pi and writes
   nothing. It does acquire the run lock for its duration, so it can refuse while another run is
   active.

#### C2. A required-but-absent report refuses exit 2, naming the path and the producer

1. **Prerequisites.** The control worktree — the worktree that has `repo.base_branch` (`main`)
   checked out — with a **clean** working tree and `main` current. The branch under test must
   already be merged there, otherwise the rung does not exist yet. The report
   `<paths.implementation_results_dir>/08-MR1.1/preflight-report.md` must be **absent** (today
   only `docs/implementation-results/08-MR1.1/preflight.md` exists, the historical name, which
   the rung does not read). The roadmap entry `08 MR1 MR1.1` is unticked in
   `docs/tasks/08 - Merge readiness.md`, so no predecessor check should refuse first.
2. **Command(s) or steps.** From the control worktree:
   `uv run --frozen aidw prompt 08 MR1 MR1.1`
   Do not add `--yes`; the refusal happens before any gate or Pi call.
3. **Expected observable result.** Exit status 2 and two stderr lines of this shape (quoted
   from `aidw/workflows/prompt.py:_refuse_preflight_report_absent`; the report path is printed
   again in parentheses after "absent or unreadable", and the roadmap path spelling is whatever
   the roadmap reader reports for `entry.file`):

```text
refusing: cannot author `MR1.1` in `docs/tasks/08 - Merge readiness.md`: the required planning preflight report `docs/implementation-results/08-MR1.1/preflight-report.md` is absent or unreadable (…/08-MR1.1/preflight-report.md).
  `require_preflight: true` in this repo's `aidw/config.yaml` requires that **committed** report in the control worktree. Produce it with the human-run `pi -p` over `.pi/prompts/task-preflight.md`, commit it in its own PR, then re-run `aidw prompt`; this workflow reads the report and never writes, moves or regenerates one.
```
4. **How to tell pass from fail.** Exit 2 **and** both the report path and the
   `.pi/prompts/task-preflight.md` producer named on stderr. Exit 3, exit 4, a refusal that names
   `aidw preflight` (that command does not exist until 07-C8.4), or any created branch, worktree
   or run directory is a fail.
   Recorded status: **unverified** — a real run would acquire the run lock, create run state and
   invoke the workflow, which the record stage must not do.
5. **Cost, permission or destructive warning.** none observed on this path — the rung writes
   nothing and invokes no Pi. It does acquire the run lock for its duration, so it will refuse
   exit 4 while another run holds the same worktree.

#### C3. A `READY` report lets the run proceed to `task-prompt`

1. **Prerequisites.** Everything from C2's prerequisites, plus a committed
   `docs/implementation-results/08-MR1.1/preflight-report.md` on the control worktree that is
   structurally valid and declares `READY`. To be valid, the report must:
   - carry `Verdict: READY` on a line of its own (not a heading, not a code span; two
     contradictory `Verdict:` lines are a defect);
   - make `## Coverage` its **last** section and put nothing but coverage entries under it;
   - reproduce the entry's full `Done when` block byte for byte — copy it from
     `docs/tasks/08 - Merge readiness.md` starting at its `  - Done when:` line through its last
     continuation line, split it across fragments, prefix each fragment with
     `- entry :: ` (or a `decision`/`cited` tag in its place), and end every fragment that
     ends a block line with the marker `⏎` so concatenation restores the newline;
   - give every `- decision 1 ::` a matching `### 1.` heading (a number and a title) with the four fields
     `Options` (at least two, separated by ` | `), `Recommended default`, `Pin:` (a backticked
     `path:Symbol`) and `Costs`; every `cited` entry must name a label the entry's cited
     specs enumerate.
   These rules are what `aidw/workflows/prompt.py:_preflight_report_gaps` checks; they are
   quoted from the code and its tests, not from a successful run.
2. **Command(s) or steps.** Commit the report on `main` in the control worktree (its own PR is
   the approval — there is no gate), then run:
   `uv run --frozen aidw prompt 08 MR1 MR1.1`
3. **Expected observable result.** The rung prints
   `preflight: docs/implementation-results/08-MR1.1/preflight-report.md [READY]`, then the run
   continues to the `task-prompt` stage (`stage:  task-prompt …`), i.e. Pi is invoked, a task
   worktree/branch is created and run state is written. The run's single commit owns the authored
   prompt only; the report is not moved or re-committed.
4. **How to tell pass from fail.** The `preflight: … [READY]` line is printed and the run reaches
   `task-prompt` (that stage line, or a run directory containing its record). Absence of that
   line, a refusal, or a commit in the task worktree that includes the report path is a fail.
   Recorded status: **unverified** — that path invokes Pi, which the record stage must not do;
   the build results cite the full-suite pass for it instead.
5. **Cost, permission or destructive warning.** **Paid model invocations** (the author and the
   review loop, up to `max_revisions`), plus a new branch and worktree and a run directory under
   the state root. Requires Pi installed and credentials configured. The control worktree must
   stay clean on `main`; the run creates the task worktree itself. Do not run this on a worktree
   you are not prepared to see a branch and a commit appear in.

#### C4. A structurally defective report refuses exit 3, listing every defect

1. **Prerequisites.** The C3 setup, but with one deliberate structural defect: for example a
   `## Coverage` section whose fragments do not reproduce the `Done when` block byte for byte, a
   coverage entry that references a decision the report never declares, a declared decision missing
   its `Pin:`/`Costs:` field, a `cited` entry naming a label the entry does not cite, or a missing
   `Verdict:` line.
2. **Command(s) or steps.** Commit the defective report on `main` in the control worktree, then
   `uv run --frozen aidw prompt 08 MR1 MR1.1`
3. **Expected observable result.** Exit status 3, stderr opening with a line of this shape
   (code-derived, not quoted by the build results) and then one indented line per defect: for a
   coverage mismatch, one naming the divergence character offset with the report's and the
   entry's text beside it. It closes with the repair advice naming the report's own PR and the
   producer.

```text
refusing: the preflight report for `MR1.1` in `docs/tasks/08 - Merge readiness.md` cannot be acted on (docs/implementation-results/08-MR1.1/preflight-report.md):
  the coverage fragments do not reproduce the entry's `Done when` block: they diverge at character 57 — the report has 'the entry', the entry has '  - Done when: ' (report 402 chars, entry 6551 chars)
  `decision 2` names a decision the report does not carry
```

   The defect lines are the checker's own wording (`_coverage_mismatch`,
   `_preflight_report_gaps`), so the ones you see are whichever defects you planted.

   A `READY` verdict with any defect additionally reports the line
   "a `READY` verdict is only honoured on a report with no defects".
4. **How to tell pass from fail.** Exit 3 **and** the named defect(s) match what you planted.
   Exit 2 (that is the decision/absent signal), a single generic message with no defect list, or
   a run that proceeds is a fail. Conversely, if you believed the report valid and got exit 3,
   the printed offset tells you your coverage fragments were not byte-identical — that is the
   checker working, not a defect in the change.
   Recorded status: **unverified** by hand; the build results cite
   `tests/test_prompt_workflow_preflight_report.py` in the full-suite pass for each outcome.
5. **Cost, permission or destructive warning.** none — exit 3 lands before branch setup, the run
   record and any Pi invocation. The report stays exactly where you put it; repair or delete it
   in its own PR.

#### C5. `NEEDS A DECISION FIRST` refuses exit 2 (and `BLOCKED` refuses exit 3)

1. **Prerequisites.** The C3 setup, with a structurally valid report whose bare `Verdict:` line
   is `NEEDS A DECISION FIRST` for the first check, and `BLOCKED` for the second. Both must pass
   the structural/coverage check — an invalid report exits 3 for its defects, not for its
   verdict.
2. **Command(s) or steps.** Commit the report on `main`, then
   `uv run --frozen aidw prompt 08 MR1 MR1.1` once per verdict.
3. **Expected observable result.** Both refusals are two-line stderr blocks, quoted here from
   `_refuse_needs_decision`/`_refuse_preflight_blocked` (code-derived; the build results do not
   quote them). For `NEEDS A DECISION FIRST`, exit status 2:

```text
refusing: cannot author `MR1.1` in `docs/tasks/08 - Merge readiness.md`: its preflight verdict is `NEEDS A DECISION FIRST` (docs/implementation-results/08-MR1.1/preflight-report.md).
  Answer every decision the report enumerates in the report's own PR — in the cited spec or the roadmap entry, committed there — then remove the stale report and stop: `aidw prompt` no longer regenerates one.
```

   For `BLOCKED`, exit status 3:

```text
blocked: the preflight for `MR1.1` in `docs/tasks/08 - Merge readiness.md` reports `BLOCKED` (docs/implementation-results/08-MR1.1/preflight-report.md).
  A human must settle it before a prompt is authored: settle it in the report's own PR — in the cited spec or the roadmap entry — then remove the stale report and stop: `aidw prompt` no longer regenerates one.
```
4. **How to tell pass from fail.** The exit code is the discriminator: `2` for the decision
   verdict, `3` for `BLOCKED`. Swapping them, or any branch/worktree/run directory appearing
   afterwards, is a fail. (This is exactly why the task pinned the codes: exit 2 is the decision
   signal, exit 3 names a malformed or blocked entry.)
   Recorded status: **unverified** by hand; cited from the same test module in the full-suite
   pass.
5. **Cost, permission or destructive warning.** none — nothing is written and no Pi is invoked on
   either refusal. Remove the stale report in its own PR before retrying.

#### C6. An unreadable report maps to the absent refusal (exit 2)

1. **Prerequisites.** The C3 setup, with the report committed, then made unreadable in the
   control worktree, for example `chmod 000 docs/implementation-results/08-MR1.1/preflight-report.md`.
   Note that a root shell ignores the permission bits, so run this as a normal user.
2. **Command(s) or steps.** `uv run --frozen aidw prompt 08 MR1 MR1.1`
3. **Expected observable result.** Exit status 2 with the **absent-or-unreadable** message from
   C2, naming the path and the producer — not the exit-3 defect list.
4. **How to tell pass from fail.** Exit 2 with the absent-or-unreadable wording. Exit 3 (which
   would send you to repair report bytes that cannot be read) is a fail.
   Recorded status: **unverified** by hand; cited from the same test module.
5. **Cost, permission or destructive warning.** You are changing file permissions in a committed
   tree: restore them (`chmod 644 …`) before any commit or `git status` reading, or git will show
   a mode change.

#### C7. A report present only in the task worktree does not satisfy the rung

1. **Prerequisites.** The C2 setup (no report in the control worktree), plus an existing task
   worktree for the derived branch that contains
   `docs/implementation-results/08-MR1.1/preflight-report.md`. The rung reads the **control**
   worktree only, because the preflight's own PR is merged to the base branch before the task
   runs.
2. **Command(s) or steps.** `uv run --frozen aidw prompt 08 MR1 MR1.1`
3. **Expected observable result.** Exit status 2 with the absent-or-unreadable refusal, even
   though the file exists in the task worktree.
4. **How to tell pass from fail.** Exit 2 with the path named. A `[READY]` continuation (i.e. the
   run reading the task worktree copy) is a fail.
   Recorded status: **unverified** by hand; the control-tree-only case is cited from the test
   module in the full-suite pass.
5. **Cost, permission or destructive warning.** none.

#### C8. Opting out bypasses the rung (`require_preflight` absent or `false`)

1. **Prerequisites.** A target repository (this one after removing `require_preflight` /
   `docs/aidw/config.yaml`'s `require_preflight: true` **in a scratch clone, not the branch under
   test**, or a scratch repo) with no committed report. Both shapes must be tried: the key
   absent, and the key explicitly `false`.
2. **Command(s) or steps.** `uv run --frozen aidw --repo /tmp/aidw-c833-scratch prompt 08 MR1 MR1.1 --dry-run`
   first (safe, zero-Pi), then a real run only if you can afford one.
3. **Expected observable result.** The dry run prints no `require_preflight` note at all, plans
   the same stages as before (author plus one review), writes nothing and exits 0. A real run
   with no report behaves exactly as it did before 07-C8.3 (no report refusal).
4. **How to tell pass from fail.** The absence of the note is the discriminator for the dry run;
   for a real run, that no exit 2/3 report refusal occurs. A note or a report refusal with the
   key absent or `false` is a fail.
   Recorded status: **unverified** — this row needs a scratch target repo; pinned by
   `tests/test_target_config.py` in the full-suite pass.
5. **Cost, permission or destructive warning.** The dry run costs nothing. A real run spends paid
   Pi invocations and creates a branch/worktree in the scratch repo — use the dry run unless the
   real path is what you are testing, and delete the scratch repo afterwards.

#### C9. A takeover does not re-check the report

1. **Prerequisites.** A run of `aidw prompt 08 MR1 MR1.1` that already reached at least
   `task-prompt` (so run state exists), with the committed report then removed from the control
   worktree. Since a resume never repeats a run-scoped check, the rung must not refuse.
2. **Command(s) or steps.** `uv run --frozen aidw prompt 08 MR1 MR1.1 --resume`
3. **Expected observable result.** The run resumes from its recorded position without the
   absent-or-unreadable refusal, printing the resume line and the completed stages.
4. **How to tell pass from fail.** No exit-2 report refusal on the resume. An absent-report
   refusal on a takeover is a fail (it would make a resume re-run a check the fresh run already
   passed).
   Recorded status: **unverified** — reaching a resumable state needs a real (Pi-invoking) run;
   cited from `tests/test_prompt_workflow_resume.py`/`tests/test_prompt_workflow_preflight_report.py`
   in the full-suite pass.
5. **Cost, permission or destructive warning.** Resuming continues a run, which can spend further
   paid Pi invocations and write run state. Do not resume a run you do not intend to continue.

### Group D — Browser UI flows and external actions

No scenario is listed here, and none belongs: no changed file, build-results row or task-prompt
statement in this task points at a browser flow, a web route, a deployed stack or a cloud-provider
command. The change is confined to `aidw prompt`'s local free checks, the target-config resolver,
the specs and the tests.

## 3. Teardown

- **Scratch repositories (B3, B4, C8):** delete the directories you created, including their
  `.git` and any `aidw/config.yaml` you wrote.
- **Scratch config edits:** restore `docs/aidw/config.yaml`'s `require_preflight: true` line in the
  branch under test if you edited it in place (prefer a scratch clone, as C8 says), and delete any
  `require_preflight` lines you added to a scratch repo's config.
- **Preflight reports created for C3–C7:** remove them from the control worktree in their own
  branch/PR, or revert the commit that added them. Do not leave a fake `READY` report on `main`:
  the next real `aidw prompt` run would trust it.
- **File permissions (C6):** `chmod 644` the report file again and confirm `git status` shows no
  mode change.
- **Branches, worktrees and run state (C3, C8, C9):** if a real run created the derived branch
  (`08-MR1.1` by `repo.branch_pattern`), its worktree, or a run directory under the state root,
  remove the worktree and branch and stop the run before deleting state; do not delete a run
  directory you still need for a review.
- **Locks (C1–C9):** confirm no run lock remains under the state root's `locks/` directory for
  this worktree; an interrupted run's lock is what makes the next invocation exit 4.
- **Nothing else is created by Group A or B** (B1/B2 are display-only; A1–A4 spawn only their own
  temporary repos and print only). A1's temporary repositories clean themselves up.

## 4. Could not be exercised in this environment

- **Every real `aidw prompt` scenario (C2–C7, C9)** requires Pi installed, model credentials and
  paid invocations, plus run state and the one-run-per-worktree lock. The record stage must not
  write run state or invoke Pi, so the build results mark these `unverified` and this guide
  carries them as unverified with the same reasons. Environment needed: a developer machine with
  Pi configured and a clean control worktree on `repo.base_branch`.
- **C1's exit-0/two-stage-plan half** was refused by the recording run's own lock (exit 4,
  `RunLocked`) in the build results, so it is carried here as unverified; the note itself was
  recorded verbatim. Environment needed: the same checkout with no active `aidw` run.
- **B3 (and the scratch-repo half of C8)** needs a scratch target repo, which the record stage did
  not create; the build results cite `tests/test_target_config.py` instead. Exercisable on any
  developer machine with `uv`.
- **Whether the committed `docs/implementation-results/07-C8.3/preflight-report.md` would pass
  today's `_preflight_report_gaps` is unconfirmed.** Its `## Coverage` fragments appear to begin
  at the text after the `  - Done when:` label, while the checker compares the concatenated
  fragments against the block as `_done_when_block` reads it (from the `  - Done when:` line
  through its continuations). The guide does not run the checker, so it neither asserts a pass
  nor reports a failure; C3's rules — not that file — are what a human should follow when
  producing a report for this rung.
- **No browser, deployed stack, cloud account or paid service is involved**, so nothing of that
  kind is missing from this guide. What still needs credentials or spend is exactly the Pi-backed
  real-run scenarios above.
