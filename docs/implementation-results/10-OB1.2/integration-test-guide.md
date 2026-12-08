# Integration test guide — 10-OB1.2

## What this guide covers

This is a **hand-run** procedure for branch `10-OB1.2`, which puts the derived run-outcome
taxonomy on three printed surfaces: the `aidw runs list` column, the `aidw runs show <run-id>`
`status:` line, and one new `status: <outcome> (<reason>)` line at every workflow's terminal
exit (`aidw/workflows/{prompt,implement,review,fix,approve,preflight}.py`). It walks the repo's
own tooling gates, the two `aidw runs` commands, the read-only lock probe that decides
`running` versus `interrupted (interrupted)`, and the workflow status line on both its
`--dry-run` (no line) and real (line printed) paths. **Nothing in this guide has been executed
by the toolkit** — every command below is for you to run, in your own environment, with your own
credentials. The change touches no browser UI and no cloud-provider (for example AWS) surface:
no changed file, build-results row or task-prompt statement points at one, so this guide has no
such scenario.

Recorded evidence this guide must not overstate: the build results for this branch recorded the
full suite as **failing** (`1 failed, 3475 passed`) on a pin that also failed on `main`, and mark
four task-specific gate rows **`unverified`** because no isolated subset was run. The failure was
`main`'s and PR #273 repaired it (§17's restored Z89 row and the new Z90 row, with this task's
own row renumbered Z91 after the merge), so the branch's suite is green and the four rows are
covered by that run — the guide amends their standing below rather than claiming a per-file
count. The scenarios below tell you how to look, not what the toolkit already proved.

Results directory for this repo: `paths.implementation_results_dir` resolves to
`docs/implementation-results`, so this guide lives beside
`docs/implementation-results/10-OB1.2/build-results.md`.

---

## Scenarios

Grouped by surface kind. Every scenario has the same five fields, in this order.

### Surface kind: the repo's existing tooling

#### Scenario 1 — the full test suite reproduces the recorded outcome

1. **Prerequisites** — a checkout of branch `10-OB1.2` with a clean `uv` environment; Python and
   `uv` as pinned by `pyproject.toml`/`uv.lock`; no Pi model, GitHub or network credential is
   needed. Expect roughly one minute of wall time (`addopts = "-q -n auto"`).
2. **Command(s)** — from the repo root:

   ```bash
   uv sync --frozen
   uv run --frozen pytest
   ```

3. **Expected observable result** — `3478 passed`. **Amended after the merge with `main`
   (PR #273):** the build results recorded `1 failed, 3475 passed`, the one failure being
   `tests/test_design_doc.py::test_z87_decision_row_records_the_carve_out` — a pin that was
   **pre-existing on `main`**, because the original Z87 spec-gap row was absent from §17 and
   the classifier row from 10-OB1.1 occupied Z87. PR #273 restored that row as **Z89**, added
   **Z90** (I6's PR postcondition) and renamed the pin to
   `test_z89_decision_row_records_the_carve_out`; this branch merged `main` and renumbered its
   own §17 row to **Z91**. The suite is green, and no test invokes a real Pi model.
4. **How to tell pass from fail** — any failure is a regression: this branch's record is now a
   fully green suite. A failure in `test_z89_decision_row_records_the_carve_out` means the
   restored §17 row went missing again (a `main` regression, not this change set's); a
   failure anywhere else — `tests/test_report.py`, `tests/test_lock.py`, `tests/test_cli.py`,
   `tests/test_runs.py` or a workflow suite — is a regression in this change set.
5. **Cost, permission or destructive warning** — `none`: local processes only. It leaves
   `runs/`-style test temporaries under the system temp directory, which pytest cleans up.

#### Scenario 2 — the three green gates are still green

1. **Prerequisites** — the environment from Scenario 1; the repo's Pi configuration installed as
   described in `AGENTS.md`. No model call: these three commands validate configuration.
2. **Command(s)** — from the repo root:

   ```bash
   uv run --frozen aidw doctor
   uv run --frozen aidw agents validate --strict
   uv run --frozen aidw prompts check
   ```

3. **Expected observable result** — the build results record `26 checks: 0 failed, 2 warning(s)`
   for `doctor`, `12 agent config(s): 0 error(s), 0 warning(s)` for `agents validate --strict`,
   and `resolved repo prompts: 0 error(s), 0 warning(s)` for `prompts check`.
4. **How to tell pass from fail** — pass when each command exits `0` and reports `0 failed` /
   `0 error(s)`; a different warning count on `doctor` is acceptable only if you can name the
   environmental cause. Any error, or a non-zero exit, is a fail.
5. **Cost, permission or destructive warning** — `none`: read-only validation, no model call, no
   files written.

### Surface kind: custom CLI commands

#### Scenario 3 — `aidw runs list` prints `outcome (reason)` in place of the bare status word

1. **Prerequisites** — at least one recorded run in the state root, ideally one per recorded
   status (`succeeded`, `failed`, `blocked`, `aborted`, and a `running` record). The state root
   is `$AIDW_STATE_DIR` if set, else `<workspace root>/.aidw/state`, else `~/.aidw/state`
   (`docs/specs/05-run-state.md` §9.1); any run you have produced in this workspace will do. Set
   `AIDW_STATE_DIR` if you want to point at a specific state root.
2. **Command(s)** — from the repo root:

   ```bash
   uv run --frozen aidw runs list
   ```

   Then compare each line's third field against this table (§3.3 of
   `docs/specs/run-observability.md`, implemented by `aidw/report.py:outcome_line`):

   | Recorded status / condition | Column must read |
   |---|---|
   | `succeeded` | `succeeded` |
   | `running` with its worktree lock held | `running` |
   | `running` with no lock held | `interrupted (interrupted)` |
   | `aborted` | `aborted (aborted)` |
   | `failed` with a failed gate outcome | `failed (gate-red)` |
   | `failed` from a stage error | `failed (stage-error)` |
   | `blocked` (for example a review block) | `blocked (<reason>)` |

3. **Expected observable result** — one line per run of the shape
   `<run-id>  <workflow>  <outcome (reason)>  <branch>`, exit `0`. A bare `running`, `aborted`
   or `failed` word no longer appears as the whole third field; `succeeded` and a live `running`
   do print bare.
4. **How to tell pass from fail** — for every listed run, the third field must equal the table's
   rendering for that record. Distinguish fail from pass by the two shapes that prove the
   formatter is wired in: a non-live `running` record must read `interrupted (interrupted)` (not
   `running`, not `interrupted` alone), and an `aborted` record must read `aborted (aborted)` (not
   `aborted` alone). A line still showing the stored word alone is a fail.
5. **Cost, permission or destructive warning** — `none`: the command is read-only (Scenario 6
   checks that). It reads the state root you already have; no model, GitHub or network call.

#### Scenario 4 — `aidw runs show <run-id>` prints the same taxonomy on its `status:` line

1. **Prerequisites** — the run id of a recorded run from Scenario 3.
2. **Command(s)** — from the repo root:

   ```bash
   uv run --frozen aidw runs show <run-id>
   ```

   (The command is `runs show <run-id>` per `aidw/cli.py`; `<run-id>` is the first column of
   Scenario 3's output.)
3. **Expected observable result** — exit `0`, and the line `status:   <outcome (reason)>`
   rendering the same value Scenario 3's column shows for that run (for example
   `status:   succeeded`, `status:   interrupted (interrupted)`).
4. **How to tell pass from fail** — the `status:` line must be byte-equal to
   `status:   ` + the third field `runs list` printed for the same run. A discrepancy between
   the two commands is a fail; a `status:` line carrying the old bare stored word is a fail.
5. **Cost, permission or destructive warning** — `none`: read-only, no model, GitHub or network
   call.

#### Scenario 5 — a live `running` record prints `running`; the same record without the lock prints `interrupted (interrupted)`

This is the one behaviour a human cannot see from a still record, because both states are stored
as `status == running` and only the worktree flock distinguishes them
(`docs/specs/run-observability.md` §3.3, §8, Z88(b); probe in `aidw/lock.py:is_held`).

1. **Prerequisites** — a target repo and state root where a workflow can run; Pi model
   credentials and any GitHub credentials that workflow needs; a branch/worktree it may create.
   **Use a scratch target repo you do not mind pushing a branch and opening a PR in.** The run
   must be one of the six `RunState`-writing workflows — `prompt`, `implement`, `review`, `fix`,
   `approve-followups`, `preflight` — not the chain engine.
2. **Command(s)** — two terminals, same repo:
   - Terminal 1: start the workflow and let it reach its first stage, for example

     ```bash
     uv run --frozen aidw preflight 10 OB1 OB1.2
     ```

     (`preflight` takes `<phase> <epic> <task>`; `10 OB1 OB1.2` is this repository's roadmap
     entry. Any workflow that creates a run record works.)
   - Terminal 2, while terminal 1 is still inside its stage:

     ```bash
     uv run --frozen aidw runs list
     uv run --frozen aidw runs show <the-run-id-just-listed>
     ```

   - Then let terminal 1 finish, or interrupt it, and repeat both commands.
3. **Expected observable result** — while terminal 1 holds the run: the new record's column
   reads `running` and `runs show` prints `status:   running`. After the workflow exits (or is
   interrupted) and the lock is released: the same record reads
   `interrupted (interrupted)` unless it wrote a terminal status, in which case it reads that
   terminal outcome (for example `succeeded`).
4. **How to tell pass from fail** — the discriminating pair is the *same run id* read while the
   lock is held and after it is released. `running` → `interrupted (interrupted)` (or a terminal
   outcome) proves the probe is real; a value that never changes in either direction, or a live
   run labelled `interrupted (interrupted)`, is a fail. A workflow that exits before you read it
   gives you no live half — repeat it with a longer stage rather than concluding pass.
5. **Cost, permission or destructive warning** — **this scenario spends real money and writes
   external state.** It invokes a real Pi model (model cost), and `preflight` commits exactly its
   report, pushes `<phase>-<task>-preflight`, and opens a PR with `gh`. Interrupting the workflow
   leaves its branch/worktree behind. Do not run it in this repository unless you intend to
   create that branch and PR; prefer a disposable scratch target repo.

#### Scenario 6 — `runs list` and `runs show` write nothing

1. **Prerequisites** — the same state root and at least one run from Scenarios 3 and 4. A shell
   with `find` and `shasum` (the commands are ordinary shell utilities, not `aidw`
   subcommands).
2. **Command(s)** — locate the state root per Scenario 3, then:

   ```bash
   find <state-root> -type f -exec shasum -a 256 {} + | sort > /tmp/aidw-state-before.txt
   uv run --frozen aidw runs list
   uv run --frozen aidw runs show <run-id>
   find <state-root> -type f -exec shasum -a 256 {} + | sort > /tmp/aidw-state-after.txt
   diff /tmp/aidw-state-before.txt /tmp/aidw-state-after.txt
   ```

   Also check that no lock file appeared where none existed:

   ```bash
   find <state-root> -name '*.lock'
   ```

3. **Expected observable result** — `diff` prints nothing and exits `0`; the `find … -name
   '*.lock'` list contains only the lock files that already existed before the two commands. The
   build results establish the same property from the change set (no new state writer,
   `SCHEMA_VERSION` stays 1) and mark the isolated `tests/test_cli.py` / `tests/test_runs.py`
   assertions **unverified**, so this hand check is the substitute for that row.
4. **How to tell pass from fail** — any byte difference in a `state.json`, or a lock file that
   `find` now reports and did not before, is a fail: `is_held` must open the lock read-only and
   never create or truncate it.
5. **Cost, permission or destructive warning** — `none` for the `aidw` commands; the two `/tmp`
   snapshot files are yours to delete in teardown.

### Surface kind: workflow output

#### Scenario 7 — `--dry-run` gains no `status:` line and keeps its existing dry-run line

1. **Prerequisites** — a target repo where the chosen workflow's `--dry-run` plan can be built
   (roadmap entry present, config readable, prompts available). `--dry-run` invokes no Pi model,
   but it does take the run lock and may fetch the base branch.
2. **Command(s)** — for `preflight`:

   ```bash
   uv run --frozen aidw preflight 10 OB1 OB1.2 --dry-run
   ```

   The other five workflows take the same flag: `aidw prompt <phase> <epic> <task> --dry-run`,
   `aidw implement <task-prompt-path> --dry-run` (or `aidw implement <phase> <epic> <task>
   --dry-run`), `aidw review --pr <n> --dry-run`, `aidw fix --pr <n> --dry-run`,
   `aidw approve-followups --pr <n> --dry-run`.
3. **Expected observable result** — exit `0`, the planned stages, and the workflow's existing
   dry-run line unchanged. The confirmed strings are: `dry-run complete; Pi not invoked, no
   branch, worktree or report written` (`preflight`), `dry-run complete; Pi not invoked`
   (`prompt`, `implement`), and `dry-run complete; Pi not invoked, no GitHub state written`
   (`review`, `fix`, `approve-followups`). **No line beginning `status:` appears** — a dry run
   creates no `RunState` to classify.
4. **How to tell pass from fail** — grep the output for `^status:`. Any `status:` line is a
   fail. The dry-run line must still be present and byte-identical to the string above for that
   workflow; if it is missing or reworded, the additive-line rule was broken.
5. **Cost, permission or destructive warning** — **no model spend and no branch, worktree, report
   or GitHub state is written**, but the run does take the worktree lock (so a peer workflow in
   the same worktree is refused with exit 4 while it runs) and `preflight`'s dry run performs the
   shared base-branch fetch (network read from `origin`).

#### Scenario 8 — a real terminal exit prints exactly one `status:` line, additively

1. **Prerequisites** — the same as Scenario 5: a scratch target repo, Pi model credentials, and
   whatever GitHub credentials the chosen workflow's publish step needs. The workflow must reach
   a terminal exit that has a `RunState`.
2. **Command(s)** — run one of the six workflows for real and read its last lines, for example:

   ```bash
   uv run --frozen aidw preflight 10 OB1 OB1.2
   ```

   Repeat with any of `aidw prompt`, `aidw implement`, `aidw review`, `aidw fix`,
   `aidw approve-followups` if you want every call site exercised.
3. **Expected observable result** — the workflow's pre-existing success and error lines are
   unchanged (`… complete` on stdout; `stage <name> failed: <error>`, `blocked: <reason>`,
   `gate <GATE> denied …` on stderr), and **one** additional final line prints:
   `status: succeeded` bare for a successful run, or `status: failed (<reason>)` /
   `status: blocked (<reason>)` for those exits, rendered by
   `aidw/report.py:final_status_line`. The recorded examples from §3.3 are `status: succeeded`,
   `status: failed (stage-error)`, `status: blocked (review-blocked)`.
4. **How to tell pass from fail** — count the `status:` lines: exactly one, and it must be the
   last line the workflow prints. The pre-existing success/error wording must be byte-identical
   to what the workflow printed before this change. A run that succeeds but prints
   `status: interrupted (interrupted)` is a fail — that is the pre-save classification trap the
   task prompt names. A `status:` line on a `--dry-run` is a fail for Scenario 7, not this one.
5. **Cost, permission or destructive warning** — **real spend and external writes**: Pi model
   cost, and the workflow commits, pushes, and may open or update a PR/approve follow-ups with
   `gh`. A `blocked`/`failed` exit can leave a dirty worktree and a pushed branch. Use a
   disposable scratch target repo and expect to clean up in teardown.

### Surface kind: browser UI flows

None. No changed file in this branch is a browser asset, route or template, no build-results row
describes a rendered screen, and the task prompt names only printed strings — so this guide
deliberately has no browser scenario rather than inventing one.

### Surface kind: external actions (cloud provider, for example AWS)

None. No changed file issues a cloud-provider command, no build-results row records one, and the
task prompt lists none. The only external side effects the change can trigger are the workflows'
existing `git` push and `gh` calls, which are warned about in Scenarios 5 and 8.

---

## Teardown

Put the environment back the way this guide found it:

- **Snapshot files** — delete `/tmp/aidw-state-before.txt` and
  `/tmp/aidw-state-after.txt` from Scenario 6.
- **Environment variables** — `unset AIDW_STATE_DIR` (or your shell's equivalent) if you set it
  for Scenarios 3–6, and `AIDW_REPO` if you exported one. Neither is required by any scenario;
  do not leave a pointing override behind.
- **State root** — Scenarios 3–6 create no run and no lock. If you produced runs in Scenario 5
  or 8, they are ordinary run records under `<state-root>/<repo-slug>/runs/`; delete only the run
  directories you created, and never delete a state root that existed before this guide (it
  holds your own run history).
- **Branches and worktrees** — Scenario 5 or 8 may have created `<phase>-<task>-preflight` (or
  the prompt/implement branch) plus its worktree. Remove the worktree with
  `git worktree remove <path>` and delete the branch with `git branch -D <branch>` in the
  scratch repo you used. Do not run `git worktree remove` or `git clean` in a tree you intend to
  keep.
- **Pull requests** — close any PR that Scenarios 5 or 8 opened in the scratch repo; this guide
  never merges one, and neither does `aidw`.
- **Lock files** — a lock file is never unlinked by `aidw` (`docs/specs/05-run-state.md` §9.10);
  a leftover `*.lock` for a finished run is harmless and is released by its holder's exit. Delete
  one only if you created it in a scratch state root you are discarding.
- Scenarios 1, 2, 3 (read-only), 4 and 7 create nothing that needs reverting beyond their test
  temporaries.

---

## Could not be exercised in this environment

- **A live `running` → `interrupted (interrupted)` transition by hand (Scenario 5).** It needs a
  real workflow run, so it needs Pi model credentials and real spend; it also pushes a branch and
  opens a PR. The build results record the deterministic evidence for the same behaviour as
  **`unverified`** — `tests/test_cli.py` / `tests/test_runs.py` are marked unverified because no
  isolated subset was run (the full-suite output carries no per-file count). A machine with Pi
  model access and a disposable GitHub fork can exercise it as written.
- **Every one of the six workflows' terminal `status:` lines (Scenario 8).** Each real terminal
  exit costs model tokens and may write GitHub state; a normal developer environment without
  those credentials can confirm only the `--dry-run` negative (Scenario 7). The build results
  mark each workflow suite's new `status:` pins **`unverified`** for the same reason: no separate
  subset run, and the single full-suite failure is outside those files. Exercising them needs Pi
  model credentials for all six workflows plus a GitHub token for the review/fix/approve paths.
- **The isolated per-file assertions of this change's tests.** The build results mark
  `tests/test_report.py` (every §3.3 cell, `final_status_line` per outcome, the no-mutation
  property), `tests/test_lock.py` (read-only probe contract), `tests/test_cli.py` +
  `tests/test_runs.py`, and each workflow suite's `status:` pins **`unverified`**: only one
  full-suite invocation was made, and its output does not carry per-file counts. You can run
  them serially with `uv run --frozen pytest -n0 tests/test_report.py tests/test_lock.py
  tests/test_cli.py tests/test_runs.py`, but that result would be a new observation, not the
  recorded one — this guide does not claim it for you.
- **The recorded full-suite failure was `main`'s, and is now fixed.** The recording stage's `uv run
  --frozen pytest` was `1 failed, 3475 passed` on
  `tests/test_design_doc.py::test_z87_decision_row_records_the_carve_out`, a pin the build
  results established as pre-existing on `main` from the diff, not from a green gate. PR #273
  restored the dropped §17 row (as Z89) and Scenario 1's expectation was amended with the
  merge: the suite is green, and reproducing the old failure is no longer possible without
  reverting that repair.
- **Deployed stacks, production-only accounts, paid services and hardware** — this change has no
  such surface (no cloud provider, no browser UI, no deployment), so there is nothing of that
  kind to exercise. The only capital needed is Pi model credentials and, for the publishing
  paths, a GitHub identity with push and PR rights in a scratch repo.
