# Integration Test Guide — C7.1b: Delete the hardcoded chains and the legacy chain surface

**Branch:** `07-C7.1b`
**Build results:** `docs/implementation-results/07-C7.1b/build-results.md` (the recorded evidence
this guide is built from; read it before starting)
**Task prompt:** `docs/task-prompts/07-C7.1b-prompt.md`

---

## 1. What this guide covers

This is a **hand-run** procedure for a person verifying, in their own environment, the change
the build results record: the retirement of the three hardcoded `aidw run` chains
(`task-to-pr`, `review-and-fix`, `prompt-to-fix`), `aidw/workflows/run.py` and the whole surface
that existed only to dispatch them — the ten legacy-only options, the three `phase`/`epic`/`task`
positionals, the legacy flag/resume refusals in `aidw/workflows/chain.py`, the `resolved_task_prompt`
helper in `aidw/discovery.py`, the stale `run.py` attributions in `aidw/`, and the four legacy
passages in `docs/chain-contract.md` — plus the new `aidw/` name sweep in `tests/test_cli.py`, the
historical marking of `docs/prompt-to-fix-stage-gating.md`, and the §3/§8.6/§17 edits in
`design.md`. The scenarios walk three surface kinds that a changed file or a build-results row
points at: **the repo's existing tooling** (the declared gate commands and the retirement's own
tests), **the `aidw run` CLI** (which is the only way a human can see the one-surface behaviour),
and **the documentation surfaces** (which a human reads and which `tests/test_design_doc.py`
drift-checks). There is no browser UI surface and no cloud-provider surface in this change — no
route, screen, page, bucket, role or deployed resource is touched by any changed file — so no
scenario exists for either kind.

**Nothing in this document has been executed by the toolkit.** Every command below is an
instruction for you to run; the outcomes the build results already recorded are cited as the
expectation, never re-derived here. Every command is confirmable in the changed files, the build
results or the task prompt, except where a step is marked **unconfirmed** with its reason.

Two `paths.*` facts you need before the first step: this repo resolves
`paths.implementation_results_dir` to the default `docs/implementation-results` and
`paths.task_prompts_dir` to the default `docs/task-prompts` (both defaults live in
`aidw/target_config.py`; this repo declares no `aidw/config.yaml`). The artifacts this guide
refers to are `<paths.implementation_results_dir>/07-C7.1b/build-results.md` and
`<paths.task_prompts_dir>/07-C7.1b-prompt.md`.

Run every command from the repository root of this branch unless a step says otherwise.

---

## 2. Scenarios

### Group A — the repo's existing tooling

#### A1. The full declared gate suite

1. **Prerequisites.** The branch checked out; `uv` installed; the network available only if `uv`
   needs to materialise the frozen environment. No credentials, no fixtures, no seed data.
2. **Command(s).**

   ```bash
   uv sync --frozen
   uv run --frozen pytest
   ```

3. **Expected observable result.** `uv sync --frozen` reports the environment in sync (the build
   results record `Checked 19 packages`). `uv run --frozen pytest` exits 0 with a `passed` summary
   line; the build results record `3301 passed in 62.78s` for tree `40f4f33befb1`.
4. **How to tell pass from fail.** Fail on any non-zero exit, any `failed`/`error` count, or a
   `uv.lock` resolution error (the suite is run `--frozen`, so a stale lock is a failure, never a
   silent update). A pass count that differs from 3301 is not by itself a failure — tests may
   legitimately be added — but any red test is.
5. **Cost, permission or destructive warning.** None. The suite spawns temporary git repositories
   under the system temp directory and cleans them up; it invokes no real Pi model and touches no
   network service.

#### A2. The retirement's own tests

1. **Prerequisites.** As A1. No credentials.
2. **Command(s).**

   ```bash
   uv run --frozen pytest tests/test_cli.py -k "retired or run_help or formerly_legacy"
   ```

   This selects the six functions the build results name as the retirement's evidence:
   `test_no_aidw_module_names_a_retired_chain`,
   `test_the_retired_chain_sweep_catches_a_module_that_names_one`,
   `test_each_retired_chain_name_is_now_an_unknown_chain` (three parametrised cases),
   `test_run_help_advertises_the_list_and_set_forms`,
   `test_run_help_advertises_the_chain_resume_and_from_options`,
   `test_a_retired_chain_option_is_an_unknown_option` (ten parametrised cases), and
   `test_a_broken_config_refuses_a_formerly_legacy_name_too` — 18 collected tests in total,
   because the `-k` expression also matches the two `run_help` tests.
3. **Expected observable result.** Exit 0 and a `passed` summary. The build results record these
   same tests as green inside the full 3301-pass run; they are not recorded as a separately
   counted selection, so the 18-test figure is this guide's count of the selection the `-k`
   expression makes against the current tree, not a recorded number.
4. **How to tell pass from fail.** Fail if any selected test fails or errors, or if the selection
   is empty (`no tests ran`), which would mean the sweep or its cases were removed. Confirm the
   selection non-destructively with
   `uv run --frozen pytest tests/test_cli.py -k "retired or run_help or formerly_legacy" --collect-only -q`
   if you want the case list before running.
5. **Cost, permission or destructive warning.** None. These tests use temporary directories and a
   faked argv/plan; none invokes a real Pi model.

#### A3. The remaining declared gates

1. **Prerequisites.** As A1. `aidw doctor` may report environment warnings; the build results
   record two, which the doctor run treats as warnings rather than failures.
2. **Command(s).**

   ```bash
   uv run --frozen aidw doctor
   uv run --frozen aidw agents validate --strict
   uv run --frozen aidw prompts check
   ```

3. **Expected observable result.** `doctor` exits 0 with a `26 checks: 0 failed, 2 warning(s)`
   summary; `agents validate --strict` exits 0 with `12 agent config(s): 0 error(s), 0 warning(s)`;
   `prompts check` exits 0 with `resolved repo prompts: 0 error(s), 0 warning(s)`. All three are
   recorded as passing in the build results.
4. **How to tell pass from fail.** Fail on a non-zero exit, a `FAIL` line in `doctor`, or any
   error count above zero. A changed warning count in `doctor` is worth reading, but the recorded
   pass is `0 failed`; anything else is a failure for the purposes of this check.
5. **Cost, permission or destructive warning.** None. These are read-only checks over the toolkit
   tree and the resolved config; no model call, no network service.

#### A4. The source-level absence check

1. **Prerequisites.** The branch checked out. No credentials.
2. **Command(s).**

   ```bash
   grep -rn "run\.py\|task-to-pr\|review-and-fix\|prompt-to-fix" aidw/ --include="*.py"
   ```

3. **Expected observable result.** No output, exit status 1 (grep's "no matches"). This is the
   exact command the build results record as a passing task-specific gate.
4. **How to tell pass from fail.** Pass is *empty output and exit 1*. Any matching line is a fail:
   it names a module and a line that still refers to a retired chain or the deleted `run.py`. Do
   not "fix" the check by widening the path to `tests/` or `prompts/` — the retired names are
   legal fixture data there, which is why the sweep covers `aidw/` only.
5. **Cost, permission or destructive warning.** None. Read-only.

---

### Group B — the `aidw run` CLI surface

#### B1. `--list` in this repository declares no chains

1. **Prerequisites.** The branch checked out and the environment synced (`uv sync --frozen`). This
   repository deliberately has **no** `aidw/config.yaml` (C7.2 owns that), so its `chains:` block
   is empty. No credentials.
2. **Command(s).**

   ```bash
   uv run --frozen aidw run --list
   ```

3. **Expected observable result.** Exit 0 and the single line `no chains configured`. The build
   results record this as an expected deviation, not a regression: `chains.example.yaml` is
   copy-paste reference that nothing in `aidw/` reads.
4. **How to tell pass from fail.** Fail if the command exits non-zero, prints any chain name, or
   prints a traceback. Seeing the three historical names here would mean something is reading the
   example as this repo's config — the opposite of what this change ships.
5. **Cost, permission or destructive warning.** None. `--list` describes; it runs nothing and
   writes nothing.

#### B2. Each retired name is now the ordinary unknown-chain refusal

1. **Prerequisites.** As B1 (no `chains:` block in this repo). No credentials.
2. **Command(s).** Run each of the three, one at a time:

   ```bash
   uv run --frozen aidw run task-to-pr --dry-run
   uv run --frozen aidw run review-and-fix --dry-run
   uv run --frozen aidw run prompt-to-fix --dry-run
   ```

3. **Expected observable result.** Each command exits **2** and prints to stderr
   `unknown chain `task-to-pr`; configured chains are none` (with the corresponding name for the
   other two). The word `requires` must not appear: that was the retired positional dispatch's
   refusal and it no longer exists. These three rows are recorded as passing in the build results.
4. **How to tell pass from fail.** Pass is exit 2 **plus** the exact `unknown chain` wording for
   that name **plus** no `requires` text **plus** no chain record written. Fail on exit 0, on exit
   2 with a different message (for example the old `task-to-pr requires <phase> <epic> <task>`),
   or on any traceback.
5. **Cost, permission or destructive warning.** None. `--dry-run` is present and the refusal
   happens before any chain is loaded, so nothing is dispatched and no record is written.

#### B3. Every retired option is the CLI's own unknown-option error

1. **Prerequisites.** As B1. No credentials.
2. **Command(s).** Any one of the ten retired options demonstrates the rule; this one is the
   protection the change's recorded decision (Z71 (c)) is about:

   ```bash
   uv run --frozen aidw run task-to-pr --deny-gates approve-followups
   ```

   The full retired set is `--pr`, `--yes`, `--skip-gates`, `--deny-gates`, `--gate-default`,
   `--strict`, `--parallel`, `--force-model`, `--max-iterations`,
   `--allow-incomplete-prereqs`. Repeat with any of them to confirm none is silently accepted.
3. **Expected observable result.** Exit **2** with `No such option: --deny-gates` on stderr. The
   build results record the ten-case version of this check (one case per option) as passing, with
   `No such option: <flag>` for each.
4. **How to tell pass from fail.** Pass is exit 2 with `No such option:` naming the flag, and no
   chain record. Fail if the command exits 0, if the flag is accepted and ignored (the failure the
   retired refusal table existed to prevent), or if the option appears in `--help` (see B4).
5. **Cost, permission or destructive warning.** None. Click refuses the argv before the command
   body runs, so nothing is loaded, dispatched or written.

#### B4. `--help` advertises exactly the six kept options

1. **Prerequisites.** As B1. A terminal at least 120 columns wide is recommended for readable
   wrapping, though the check does not depend on width.
2. **Command(s).**

   ```bash
   uv run --frozen aidw run --help
   ```

3. **Expected observable result.** The command's **Options** block lists exactly `--list`,
   `--json`, `--set`, `--resume`, `--from`, `--dry-run` (plus `--help` itself). The retired ten
   options and the three positionals are absent, and so are the three historical chain names. A
   `Global options` block follows the Options block; that epilog is shared by every subcommand and
   is not part of this command's own surface.
4. **How to tell pass from fail.** Pass is the six option names and nothing else in the Options
   block; the build results record this as an equality assertion
   (`test_run_help_advertises_the_list_and_set_forms`). Fail if any retired option or chain name
   appears in the Options block, or if `--dry-run` is missing.
5. **Cost, permission or destructive warning.** None. `--help` executes nothing.

#### B5. A declared chain from the shipped reference config still lists and plans

1. **Prerequisites.** A scratch directory you are willing to delete, a working `git`, and the
   environment synced. No credentials, no network service, no existing repository state. Note that
   this is the one scenario that creates files, all inside the scratch directory.
2. **Command(s).**

   ```bash
   TARGET=$(mktemp -d)
   git -C "$TARGET" init -q
   mkdir -p "$TARGET/aidw"
   cp chains.example.yaml "$TARGET/aidw/config.yaml"

   uv run --frozen aidw --repo "$TARGET" run --list
   uv run --frozen aidw --repo "$TARGET" run prompt-to-fix \
     --set phase=07 --set epic=C7 --set task=C7.1a --dry-run
   ```

   These steps mirror the shape the build results cite for
   `tests/test_chains_example.py::test_the_shipped_ids_are_dispatchable_by_name` (copy the shipped
   file to a target's `aidw/config.yaml`, then reach it through the real CLI).
3. **Expected observable result.**
   * `--list` exits 0 and prints the three declared chains in **declaration order**:
     `task-to-pr`, `review-and-fix`, `prompt-to-fix`, each followed by its declared input rows.
   * The dry run exits **0** and prints one `chain:` plan row per step, in order —
     `prompt`, `implement`, `review`, `fix` — with the PR argument rendered
     `pr='unknown (dry-run)'` on the `review` row. No `takes no `--set`` refusal appears.
   * No chain record is written: `find "$TARGET" -name chain.json` prints nothing.
4. **How to tell pass from fail.** Pass is all three observations above, in that order. Fail if
   `--list` shows no chains or alphabetical/other order, if the dry run exits 2 (the retirement
   regressed into shadowing declared names), if any plan row is missing, or if a `chain.json`
   appears. The "nothing written" check is the one that distinguishes a plan from a run.
5. **Cost, permission or destructive warning.** No spend and no credentials. **Destructive only
   inside the scratch directory:** `mktemp -d` created it, and teardown deletes it (see §3). Do
   not point `--repo` at a real worktree for this scenario — `--dry-run` writes nothing today, but
   a mistakenly omitted `--dry-run` would dispatch real workflows.

---

### Group C — documentation surfaces

#### C1. `design.md` §§3, 8.6 and 17

1. **Prerequisites.** The branch checked out. A text editor or `grep`. No credentials.
2. **Command(s) / steps.**
   1. `grep -n "workflows/             #" design.md` — read the `aidw/workflows/` line in §3's
      tree.
   2. Read §8.6's closing paragraph (the one ending the "chain layer" subsections).
   3. `grep -n "Z71" design.md` — read the appended §17 row and the row immediately before it.
3. **Expected observable result.**
   * §3's line reads `prompt.py, implement.py, review.py, fix.py, approve.py` — no `run.py`.
   * §8.6's closing paragraph contains `chain holds no` and `worktree lock` verbatim and no longer
     promises deletion by a task named `C7.1`/`C7.1b`; the I1 sentence carrying
     `--deny-gates approve-followups` two paragraphs above is untouched.
   * §17 has exactly one `Z71` row, appended after `Z70`, with no earlier row renumbered.
4. **How to tell pass from fail.** Fail if the two pinned phrases are missing from §8.6's closing
   paragraph, if the stale "until C7.1b deletes `aidw/workflows/run.py`" sentence survives, if
   `run.py` remains in §3's workflows listing, or if `Z71` is missing or inserted before `Z70`.
   `tests/test_design_doc.py` is **unchanged** by this task and green in the recorded run; it pins
   the phrases, so a red run here is a fail even if the paragraph reads plausibly.
5. **Cost, permission or destructive warning.** None. Read-only.

#### C2. `docs/chain-contract.md` carries no legacy-chain or `run.py` reference

1. **Prerequisites.** The branch checked out. No credentials.
2. **Command(s).**

   ```bash
   grep -n "legacy\|run\.py" docs/chain-contract.md
   ```

3. **Expected observable result.** No output, exit status 1. The Status paragraph, §10's exit-code
   row, §11's surface bullets and §13's closing prose all describe the declared-chain-only world;
   §11 still lists the ten retired spellings, but as "not options of `aidw run` at all" rather than
   as a legacy path (that sentence contains `--deny-gates` etc. but neither `legacy` nor `run.py`).
4. **How to tell pass from fail.** Pass is empty output and exit 1. Any `legacy` or `run.py`
   mention is a fail, and so is deleting the §11 sentence that names the ten retired options: the
   contract must say they are not options, not be silent about them.
5. **Cost, permission or destructive warning.** None. Read-only.

#### C3. The historical document and its FAQ row

1. **Prerequisites.** The branch checked out. No credentials.
2. **Command(s) / steps.**
   1. Read the first fifteen lines of `docs/prompt-to-fix-stage-gating.md`.
   2. `grep -n "prompt-to-fix-stage-gating" FAQ.md`
   3. `grep -n "run.py" docs/faq/test-stage-and-tdd.md`
3. **Expected observable result.**
   * The document's heading marks it **historical** and a banner names `docs/chain-contract.md` and
     `docs/workflow-stages.md` as the live documents, dated pre-07-C7.1b.
   * `FAQ.md`'s row for that document is labelled historical and names the live contract; it does
     not present the document as current chain documentation.
   * `docs/faq/test-stage-and-tdd.md` no longer carries the "`run.py` is deleted only in C7.1"
     status clause (grep finds no `run.py`).
4. **How to tell pass from fail.** Fail if the historical banner or the FAQ relabelling is missing,
   if the banner fails to name the live documents, or if the retired-`run.py` clause survives in
   `docs/faq/test-stage-and-tdd.md`. Deleting the document outright is not a pass: this task chose
   to mark it historical, because its per-workflow guard walkthroughs are still accurate.
5. **Cost, permission or destructive warning.** None. Read-only.

---

**No browser UI flows.** No changed file adds or alters a route, screen, page or rendered
component, and no build-results row or task-prompt statement names one, so this guide contains no
browser scenario.

**No external actions (cloud provider, deployment, package publish).** No changed file touches a
cloud account, a bucket, a role, a deployed stack or a release channel; the task prompt's explicit
non-goals leave `uv.lock`, `pyproject.toml` and every CI gate untouched. `chains.example.yaml` is
copied from the checkout in B5 and is not fetched from anywhere.

---

## 3. Teardown

- **Scenario B5 created the only new files.** Delete the scratch directory, which also removes the
  copied `aidw/config.yaml` and any `chain.json` a mistaken non-dry run could have written:

  ```bash
  rm -rf "$TARGET"
  ```

  This is destructive by design and scoped to the directory `mktemp -d` created; verify the path
  with `echo "$TARGET"` before running it in a shell that may have reused the variable.
- **No branches were created or switched.** Every scenario is read-only or `--dry-run`, so there
  is no branch, worktree or commit to revert. If a run under B5 was mistakenly executed without
  `--dry-run`, it would have created a task branch/worktree and a chain record inside `$TARGET`
  (and possibly a PR via `gh`); in that case remove the scratch tree and the worktree with the
  commands the workflow printed, and close the PR if one was opened.
- **No environment variables were set** by any scenario. This repo needs no `AIDW_REPO` for these
  commands (they run from the repo root, or pass `--repo` explicitly), so there is nothing to
  unset.
- **No gate records, run state or roadmap edits** are produced by running the commands above as
  written: `pytest` does not write `runs/`, and `--list`/`--dry-run` write no chain record. The
  `aidw gate run` mechanism is **not** used by this guide; if you choose to run it instead of the
  bare commands in A1–A3, it records gate outcomes under the repo's machine-local state, which you
  may leave in place or clear per your normal practice.
- **Nothing else to undo.** Groups A, B1–B4 and C create no state.

---

## 4. Could not be exercised in this environment

- **A real declared-chain run end to end** (dispatching `prompt`/`implement`/`review`/`fix` through
  the engine, writing `chain.json`, opening a PR). Excluded from this guide because it invokes
  real Pi model sessions — spend — and needs `gh` credentials, a GitHub remote and branch/worktree
  writes. The build results record no such run; the dummy-free evidence is the `--dry-run`
  dispatch in B5 plus the suite's faked-argv tests. It would be exercised in a disposable clone
  with GitHub auth and a model budget, on a scratch target repo.
- **`--resume` and `--from <step-id>` behaviour on a declared chain.** They need a chain record
  from a real (non-dry) run to adopt, which the previous item is the only way to produce. The build
  results record the resume-surface tests as passing; this guide does not re-run them.
- **The `aidw/` name sweep's "fail" side against a real dirty tree.** B2 and A2 prove the sweep
  passes on the shipped `aidw/` tree and that its self-test constructs the failing case in a
  temporary package; a human-created module naming a retired chain would need to be written into
  `aidw/` and then removed, which would modify the tree this guide must leave alone. The tested
  self-test (`test_the_retired_chain_sweep_catches_a_module_that_names_one`) is the evidence.
- **A wheel/sdist build proving the retired module is absent from the package payload.** This
  repo declares no build command in its gate list (`AGENTS.md` "Gates — run exactly these, and
  only these"), and the build results record `Build` as n/a for that reason. Packaging of
  `chains.example.yaml` was C7.1a's subject and is covered by `tests/test_packaging.py` inside the
  recorded suite, not by a command this guide can quote.
- **Browser and cloud surfaces.** None exists in this change, so nothing there is untested — but
  nothing there is exercisable either, because there is nothing to exercise.

**Recorded `unverified` rows carried forward:** none. The build results mark no row `unverified`;
every executed row is recorded as passing, and the only non-executed rows are `Build` and the
implicit lint row, which the build results report as **n/a** with the reason that `AGENTS.md`
declares no build or lint command. This guide therefore adds no unverified row of its own, and it
does not upgrade either n/a row into a pass.
