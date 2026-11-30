# Integration Test Guide — M1.2: Split `tests/test_prompt_workflow.py` by area

**Branch:** `06-M1.2`
**Results directory (`paths.implementation_results_dir`):** `docs/implementation-results`
**Task prompt (`paths.task_prompts_dir`):** `docs/task-prompts/06-M1.2-prompt.md`
**Build results this guide is derived from:** `docs/implementation-results/06-M1.2/build-results.md`

## 1. What this guide covers

This procedure lets a human confirm, by hand, that the M1.2 relocation actually holds on branch
`06-M1.2`: the monolithic `tests/test_prompt_workflow.py` is gone, its tests now live in nine
`tests/test_prompt_workflow_*.py` modules plus one non-collected helper module
`tests/prompt_workflow_harness.py`, the collected test count is unchanged (304), and the
repository's own gates stay green against a `tests/`-only diff. It walks four surfaces: the
pytest test layout and collection behaviour, the hand-run test suite, the run-state guard in
`tests/conftest.py`, and the three read-only `aidw` verification commands that this change could
plausibly disturb (`doctor`, `agents validate --strict`, `prompts check`). **Nothing in this
document has been executed by the toolkit.** Every command below is meant to be typed and read
by the person running it; the recorded outcomes quoted as expectations come from the build
results, not from this guide.

There is no browser UI flow and no cloud-provider action in this change: no changed file, no
build-results row and no statement in the task prompt names one, so those surface groups are
empty here rather than untested by omission.

## 2. Scenarios

### Group A — Repository tooling (pytest test layout and collection)

#### A1. The split set collects exactly 304 tests, distributed as recorded

1. **Prerequisites** — A checkout of this repository on branch `06-M1.2` with the M1.2 change set
   present (`git status --short` lists the nine new `tests/test_prompt_workflow_*.py` modules,
   `tests/prompt_workflow_harness.py`, the deleted `tests/test_prompt_workflow.py`, and
   `tests/conftest.py`). `uv` is installed. The dependency environment has been synced once with
   the repository's recorded install gate, `uv sync --frozen` (build results row *Install*).
   No network access is needed after that sync: `pyproject.toml` sets
   `addopts = "-q -n auto"` and every command below runs with `--frozen`.
2. **Command(s) or steps** — From the repository root:
   ```bash
   uv run --frozen pytest --collect-only -q tests/test_prompt_workflow_*.py
   ```
   Then, one at a time, to see the per-module distribution the build results record:
   ```bash
   uv run --frozen pytest --collect-only -q tests/test_prompt_workflow_identity.py
   uv run --frozen pytest --collect-only -q tests/test_prompt_workflow_preflight.py
   uv run --frozen pytest --collect-only -q tests/test_prompt_workflow_rendering.py
   uv run --frozen pytest --collect-only -q tests/test_prompt_workflow_evidence.py
   uv run --frozen pytest --collect-only -q tests/test_prompt_workflow_revision_loop.py
   uv run --frozen pytest --collect-only -q tests/test_prompt_workflow_resume.py
   uv run --frozen pytest --collect-only -q tests/test_prompt_workflow_budget.py
   uv run --frozen pytest --collect-only -q tests/test_prompt_workflow_spec_gap.py
   uv run --frozen pytest --collect-only -q tests/test_prompt_workflow_cited_specs.py
   ```
   Finally, confirm the helper module is not itself collected:
   ```bash
   uv run --frozen pytest --collect-only -q tests/prompt_workflow_harness.py
   ```
3. **Expected observable result** — The glob run ends with a collected-count line reporting
   **304** tests. The per-module runs report, in the build results' recorded order: identity 15,
   preflight 59, rendering 15, evidence 17, revision_loop 47, resume 71, budget 31, spec_gap 14,
   cited_specs 35 — which sums to 304. The harness run reports no collected tests, because
   `tests/prompt_workflow_harness.py` does not match pytest's `test_*.py` file pattern.
   (The exact exit status pytest returns for "no tests collected" is pytest's own convention and
   is **unconfirmed** against this tree; judge that sub-step by the absence of any collected item
   rather than by an exit code.)
4. **How to tell pass from fail** — Pass: the glob total is exactly 304, every per-module number
   matches the list above, no line of output references `tests/test_prompt_workflow.py`, and no
   collection `ERROR`/`ImportError` appears (a broken harness import fails collection loudly).
   Fail: any other total, any module off by one or more, a residual reference to the removed
   monolith, or a collection error. A total that also includes the six unrelated
   `test_prompt_*` files (`test_prompt_classification.py`, `test_prompt_neutrality.py`,
   `test_prompt_resolution.py`, `test_prompts.py`, `test_summary_prompt.py`,
   `test_integration_guide_prompt.py`) is also a fail: the count must be scoped to the
   `tests/test_prompt_workflow_*.py` glob only, which is why the glob is spelled out above
   instead of being widened to `test_prompt_*`.
5. **Cost, permission or destructive warning** — None. Collection reads the working tree and
   writes only pytest's cache under the ignored `.pytest_cache/` path; no network, no
   credentials, no spend.

#### A2. The split set passes as a serial run

1. **Prerequisites** — As A1. A serial run is used here because the build results record the
   split set's own serial pass (gate `smoke`, `304 passed in 104.85s`); `-n0` is the serial
   switch documented in `pyproject.toml`'s `addopts` comment.
2. **Command(s) or steps** —
   ```bash
   uv run --frozen pytest -n0 tests/test_prompt_workflow_*.py
   ```
3. **Expected observable result** — A summary line of `304 passed`, exit status 0, and a wall
   time in the region of 100 seconds (the build results record 104.85s serial). Because the
   modules are relocation-only, no skip, xfail or error count should appear.
4. **How to tell pass from fail** — Pass: `304 passed`, zero failed, zero errors, zero skips,
   exit 0. Fail: any failure or error, any non-zero exit, or a passed count below 304 (a
   dropped test — exactly the regression the same-count contract exists to catch). A passed
   count above 304 with the same glob indicates a duplicated test, also a fail.
5. **Cost, permission or destructive warning** — No spend or credentials, roughly two minutes of
   CPU. **Destructive side effect:** this run loads `tests/conftest.py`, whose session
   `_clean_test_runs` fixture deletes every directory under the toolkit root's `runs/` whose
   name has a `pytest` `-`-separated segment — before and after the session. Do not run the
   suite in a tree where `runs/` holds run state you need that is labelled `pytest`. See A4.

#### A3. The full `testpaths` suite passes through the recorded gate

1. **Prerequisites** — As A1, plus a branch state you are willing to let record a gate outcome
   into local run state. No Pi model is invoked by the suite: every workflow integration test
   fakes the argv/plan or uses `--dry-run`, per the task prompt and design.md §15. If you have a
   run for this branch under the state root's `runs/` tree, `aidw gate run` appends the outcome
   to that run's `state.json`; with no such run it still runs the command and prints the outcome
   without recording (`aidw gate run` resolves `--run` > `$AIDW_RUN_ID` > the latest run for the
   current branch).
2. **Command(s) or steps** — From the repository root, using the same declared scope the build
   results record for every gate invocation:
   ```bash
   uv run aidw gate run suite -- uv run --frozen pytest \
     --ignore docs/implementation-results --ignore docs/architecture \
     --ignore docs/tasks --ignore docs/task-prompts
   ```
   If that form is rejected for the option placement, use the scope declaration the build
   results record on the gate itself (`--ignore` repeated on `aidw gate run` **before** `--`):
   ```bash
   uv run aidw gate run suite \
     --ignore docs/implementation-results --ignore docs/architecture \
     --ignore docs/tasks --ignore docs/task-prompts \
     -- uv run --frozen pytest
   ```
   The second form is the one the CLI help documents (`--ignore <prefix>` is a `gate` option;
   everything after `--` is passed to the gate's command untouched). The first form is shown
   only because the build results describe the scope as applied to the command — treat its
   exact argument placement as **unconfirmed** and prefer the documented second form.
3. **Expected observable result** — Either a `reused: …` citation line when this tree is the
   already-verified tree `176a7b1f339d` and a matching run exists (exit 0), or the suite's tail
   followed by a citation line recording a pass. A fresh run reports `2655 passed` (the build
   results' full-suite figure, gate `suite`, tree `176a7b1f339d`, about 50 seconds) and exits 0.
4. **How to tell pass from fail** — Pass: exit status 0 **and** a citation line stating a pass
   (fresh or reused) for `suite`. Fail: a non-zero exit, a citation line naming a failure, or a
   passed count other than 2655 on a fresh run. A `reused:` line is not a fail — the gate is
   keyed to tree content, and re-buying an identical verification is the behaviour it documents.
5. **Cost, permission or destructive warning** — No spend, no credentials, no network beyond what
   the frozen environment already provides. **Writes local run state:** a recorded outcome is
   appended to the branch's run `state.json` under the state root. That tree is gitignored, so
   nothing enters the commit; do not delete an existing run directory to "clean up" (see
   Teardown).

#### A4. The run-state guard still matches the moved `RUN_LABEL`

1. **Prerequisites** — As A2, and a look at the two files the label is duplicated across:
   `tests/conftest.py` (`TEST_RUN_LABEL = "pytest"`, with its comment now naming
   `tests/prompt_workflow_harness.py`) and `tests/prompt_workflow_harness.py`
   (`RUN_LABEL = "pytest"`). The toolkit root is resolved from the installed package, so `runs/`
   in the checklist below is `<toolkit root>/runs`, not a directory inside a target repository.
2. **Command(s) or steps** —
   1. Note the run directories present before the suite:
      ```bash
      ls -1 runs 2>/dev/null
      ```
      (If `runs/` does not exist — it is gitignored and absent in a fresh checkout — that is
      fine; the guard creates nothing and simply returns early.)
   2. Run A2 once.
   3. Repeat the same listing.
   4. Read both label definitions and the conftest comment:
      ```bash
      grep -n 'RUN_LABEL' tests/conftest.py tests/prompt_workflow_harness.py
      ```
3. **Expected observable result** — Both listings show the same set of entries, and no directory
   whose name has a `pytest` `-`-separated segment survives the session (the fixture removes such
   names both before and after). The `grep` shows `TEST_RUN_LABEL = "pytest"` in
   `tests/conftest.py` and `RUN_LABEL = "pytest"` in `tests/prompt_workflow_harness.py`, with the
   conftest comment pointing at the harness module rather than the deleted monolith.
4. **How to tell pass from fail** — Pass: no `*-pytest-*` directory remains after the session
   **and** both labels read `"pytest"`. Fail: a leftover directory whose name has a `pytest`
   segment (the guard stopped matching — the drift the moved constant could cause), or the two
   labels disagreeing, or the conftest comment still naming `tests/test_prompt_workflow.py`.
5. **Cost, permission or destructive warning** — No spend or credentials. **Destructive:** step 2
   deletes `runs/*-pytest-*` directories as designed; that is the behaviour under test, so run
   this only where such run state is disposable. Do not manufacture a `*-pytest-*` directory in a
   `runs/` tree that also holds state you need.

### Group B — Custom CLI commands

Three read-only `aidw` commands could plausibly be disturbed by a `tests/`-only relocation
because they load the same toolkit inventory the test modules import from. All three were
recorded green in the build results against tree `176a7b1f339d`.

#### B1. `aidw doctor`

1. **Prerequisites** — As A1, run from the repository root (the `--repo` global option precedes
   the subcommand if you run from elsewhere). A clean or dirty working tree is fine; the recorded
   warnings depend on that state.
2. **Command(s) or steps** —
   ```bash
   uv run --frozen aidw doctor
   ```
3. **Expected observable result** — A per-check listing followed by a summary of the form
   `25 checks: 0 failed, 2 warning(s)`. The build results identify the two warnings as the dirty
   working tree and the absent `.mcp.json`. If you have committed the change set, the dirty-tree
   warning may not appear and the count may differ — that is a difference in your environment,
   not a regression.
4. **How to tell pass from fail** — Pass: `0 failed` in the summary and exit status 0. Fail: any
   non-zero `failed` count, or a non-zero exit. Warnings alone are not a failure here; the
   recorded baseline itself has two.
5. **Cost, permission or destructive warning** — None: read-only inspection of the repository and
   toolkit, no network, no credentials, no writes to tracked files.

#### B2. `aidw agents validate --strict`

1. **Prerequisites** — As B1.
2. **Command(s) or steps** —
   ```bash
   uv run --frozen aidw agents validate --strict
   ```
3. **Expected observable result** — The recorded summary line
   `11 agent config(s): 0 error(s), 0 warning(s)`, exit status 0.
4. **How to tell pass from fail** — Pass: exactly `0 error(s), 0 warning(s)` on the 11 recorded
   agent configs, and exit 0. Fail: any error or warning (this command was run `--strict`
   precisely so warnings count), a different config count, or a non-zero exit.
5. **Cost, permission or destructive warning** — None: validation is read-only over
   `agent-configs/`; no network, no credentials.

#### B3. `aidw prompts check`

1. **Prerequisites** — As B1.
2. **Command(s) or steps** —
   ```bash
   uv run --frozen aidw prompts check
   ```
3. **Expected observable result** — The required prompts are listed with their provenance
   (toolkit default vs. `aidw/prompts/` override), ending in the recorded summary
   `resolved repo prompts: 0 error(s), 0 warning(s)`, exit status 0.
4. **How to tell pass from fail** — Pass: `0 error(s), 0 warning(s)` and exit 0. Fail: any error
   or warning, a prompt reported as missing from the inventory, or a non-zero exit.
5. **Cost, permission or destructive warning** — None: read-only over `prompts/` and
   `aidw/prompts/`; no network, no credentials.

### Group C — Browser UI flows

No scenario. No changed file, build-results row or task-prompt statement points at a browser
surface: the change set is `tests/`-only (plus the task prompt document) and the task prompt
states the diff must be `tests/`-only with no `aidw/*` change.

### Group D — External actions (cloud provider, deployment, third-party service)

No scenario. No changed file, build-results row or task-prompt statement names a cloud account,
a deployed stack or a paid service. See section 4 for the one external surface that exists but is
not hand-runnable locally (CI).

## 3. Teardown

- **Run state.** A2, A4 and A3 touch local run state only: the session fixture deletes
  `runs/*-pytest-*` by design, and A3 may append a `suite` gate outcome to this branch's run
  `state.json`. Nothing there is tracked (`runs/` is gitignored). Do **not** delete unrelated run
  directories; if you must reverse A3's append, that is a manual edit of a local
  `state.json` — prefer leaving it, since a recorded pass is harmless and re-running the gate on
  the same tree reuses it.
- **Working tree.** No scenario creates a branch, a worktree, a commit, a tag or a remote. The
  temporary git repositories the suite builds live under pytest's own temporary root and are not
  part of the repository; pytest retains its last few sessions there by convention, and removing
  that temporary root is optional and outside this repository. Verify the tree is unchanged with
  `git status --short`: it should still list exactly the M1.2 change set (nine split modules plus
  `tests/prompt_workflow_harness.py`, the deleted monolith, `tests/conftest.py`) and the
  untracked `docs/implementation-results/06-M1.2/` documents — nothing else.
- **Environment variables.** The suite sets `GIT_AUTHOR_*`/`GIT_COMMITTER_*` in-process for the
  session and restores the previous values on teardown, so nothing leaks into your shell. No
  scenario asks you to export a variable; if you set `AIDW_RUN_ID` for A3, unset it afterwards.
- **Files this guide's scenarios create.** Only pytest's cache under the ignored
  `.pytest_cache/` path, which needs no cleanup.
- **Not created, therefore nothing to tear down:** no fixtures, seed data, services, containers,
  deployed resources, cloud roles or buckets. This change seeds no data and provisions nothing.
- **Documents.** Do not commit or edit `build-results.md`, `summary.md` or this guide; delivery is
  a later stage's job.

## 4. Could not be exercised in this environment

Every scenario above is a local, offline-capable developer run: none of them requires
credentials, spend, hardware or a deployed stack. These are the things this guide nevertheless
cannot confirm from a normal developer environment:

- **The AST body-identity comparison the build results record** (259 test functions before and
  after, 0 bodies differing). The comparison script is not committed to this tree, so the exact
  check is **unconfirmed**: it cannot be reproduced by hand from the repository. Only spot checks
  are available — e.g. `git show HEAD:tests/test_prompt_workflow.py` to read the pre-split
  monolith and compare selected function bodies against the new modules. Reproducing the recorded
  result mechanically would need the tooling kept alongside the build results.
- **The pre-split collected count of 304.** The monolith is deleted in the working tree, so the
  "before" number can only be re-measured from a pre-split checkout. The build results describe
  the approach (`git archive HEAD` exported to a `mktemp -d` directory, then
  `uv run --frozen pytest --collect-only -q tests/test_prompt_workflow.py` → `tests/test_prompt_workflow.py: 304`),
  but the exact command pipeline is **unconfirmed** as written: `git archive` and the pytest
  invocation are both named in the build results, the extraction-to-temp-directory step between
  them is described rather than quoted. Environment that would exercise it: a workstation with
  `git` and `uv`, and a commit whose `HEAD` tree still contains the monolith.
- **CI (`.github/workflows/ci.yml`).** The frozen-lock `uv sync --frozen`, the pytest run and
  `aidw doctor` on a GitHub-hosted runner cannot be reproduced locally: the workflow file is
  part of the tree but the runner, its secrets and the PR trigger are not. It would be exercised
  by pushing the branch and opening the pull request — which the delivery stage owns and this
  guide must not perform.
- **The exact warning count in B1.** `aidw doctor`'s recorded `2 warning(s)` reflects the
  recording environment's dirty working tree and absent `.mcp.json`. On a clean, committed tree
  the warning count legitimately differs, so this guide treats only `0 failed` as the pass
  criterion there and cannot promise the literal `25 checks` / `2 warning(s)` line.
- **No browser UI or cloud/third-party surface exists in this change.** Those groups are empty
  because there is no evidence for them in the change set, the build results or the task prompt —
  not because they were skipped. Nothing here needs credentials or spend; the only thing that
  would is the CI/PR path named above.
