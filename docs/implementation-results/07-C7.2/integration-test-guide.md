# Integration test guide — C7.2: dogfooding the chain config

**Branch:** `07-C7.2`
**Build results this guide is derived from:** `docs/implementation-results/07-C7.2/build-results.md`
under `paths.implementation_results_dir`
**Task prompt:** `docs/task-prompts/07-C7.2-prompt.md` under `paths.task_prompts_dir`

## 1. What this guide covers

This procedure exercises the change on branch `07-C7.2`, which makes this repository its own first
AIDT target: a root `aidw.config.yaml` pointer (`aidw_dir: docs/aidw`) relocates the whole target
convention to `docs/aidw/`, where `config.yaml` declares `schema_version: 2` plus the three
reference chains (`task-to-pr`, `review-and-fix`, `prompt-to-fix`), `conventions.md` now lives, and
`agent-configs/` is a tracked empty placeholder. It walks four kinds of surface that changed files
or build-results rows point at: the repository tooling (`uv sync`, `pytest`, `uv build`), the
`aidw` CLI (`config show`, `run --list`, `run --dry-run`, `doctor`, `prompts list`), the packaging
payload (sdist vs wheel contents) and the operator guide's `aidw run` tutorial text. Every step is
run by a human in their own checkout with their own environment; nothing in this document has been
executed by the toolkit, and no scenario below invokes a model, a cloud account, a browser or a
deployed stack.

The recorded starting state (build results, all local, tree `06ac09baf209`): `uv sync --frozen`
pass, `uv build` pass, full `pytest` 3309 passed, `aidw doctor` 26 checks / 0 failed / 2 warnings,
`aidw agents validate --strict` and `aidw prompts check` clean, `git diff --check` clean. The two
doctor warnings were `git — branch 07-C7.2, dirty working tree` and `mcp config — missing .mcp.json`,
both recorded as pre-existing and unrelated. No row in the build results is `unverified`.

## 2. Scenarios

Run every command from the repository root, on branch `07-C7.2`, in the checkout under test.

### A. Repository tooling

#### A1 — The environment syncs and the three changed suites pass

1. **Prerequisites** — `uv` installed; the branch checked out cleanly enough to run tests; no
   network access beyond what `uv` needs for a frozen sync. `uv.lock` is unchanged by this task, so
   the sync must not resolve anything.
2. **Command(s) or steps** — in order:

   ```bash
   git branch --show-current
   uv sync --frozen
   uv run --frozen pytest tests/test_target_config.py tests/test_doctor.py tests/test_packaging.py
   uv run --frozen pytest
   ```

   The first command must print `07-C7.2`. The focused run above is the three files the change
   modified; the full run is the gate the build results record.
3. **Expected observable result** — `uv sync --frozen` exits 0 without adding or updating a
   package (the build results record `Checked 19 packages`); the focused run reports
   `passed` for every selected test, including
   `tests/test_target_config.py::test_this_repos_config_loads_through_the_pointer_with_zero_issues`,
   `::test_this_repos_chains_are_the_example_chains_and_no_other_key`,
   `::test_this_repos_conventions_file_is_the_relocated_one_with_no_decoy`,
   `tests/test_doctor.py::test_c72_this_repos_target_config_is_the_relocated_pointer_config` and
   `tests/test_packaging.py::test_the_repo_config_and_its_pointer_are_dev_time_payload`; the full
   run reports `3309 passed` (the count recorded in the build results) with exit 0.
4. **How to tell pass from fail** — pass is: exit 0 from each command, `0 failed` in the summary
   line, and the five named tests present in the passing set. A `failed`, `error` or a test count
   that no longer includes those names fails this scenario; a *lower* full-suite count is only a
   failure if a test was removed or collected differently — count drift alone is not the
   discriminator, the named tests and the exit status are.
5. **Cost, permission or destructive warning** — none. The suite creates temporary git repositories
   under the system temp directory and removes them; it writes no run state into the tree
   (`tests/conftest.py` guards `runs/`).

#### A2 — Both config files ride the sdist and neither reaches the wheel

1. **Prerequisites** — `uv` installed; the tree in the state A1 left it (A1 writes nothing to the
   tree). A writable temp directory. `/tmp` must have room for one sdist and one wheel.
2. **Command(s) or steps** —

   ```bash
   uv build --out-dir /tmp/aidtw-c72-dist
   ls /tmp/aidtw-c72-dist
   tar -tzf /tmp/aidtw-c72-dist/aidt-*.tar.gz | grep -E 'aidw\.config\.yaml|docs/aidw'
   unzip -l /tmp/aidtw-c72-dist/aidt-*.whl | grep -E 'aidw\.config\.yaml|docs/aidw'
   ```

   `uv build --out-dir` is the command the build results record; the artefact names recorded there
   are `aidt-1.7.0.tar.gz` and `aidt-1.7.0-py3-none-any.whl`. If `ls` shows a different version,
   substitute the names it printed in the two following commands and note the version bump — the
   version is not part of this task.
3. **Expected observable result** — the build prints `Successfully built …` for both artefacts. The
   `tar` listing shows these four entries (the assertion
   `test_the_repo_config_and_its_pointer_are_dev_time_payload` pins exactly this set): `aidw.config.yaml`,
   `docs/aidw/config.yaml`, `docs/aidw/conventions.md`, `docs/aidw/agent-configs/.gitkeep`. The
   `unzip` listing prints nothing and exits 1 (grep's "no match").
4. **How to tell pass from fail** — pass is: all four paths appear in the sdist listing **and** the
   wheel listing is empty. A wheel listing that shows `aidw.config.yaml` or anything under
   `docs/aidw/` fails — that leak is precisely what the pointer exists to prevent. An sdist missing
   one of the four (the `.gitkeep` especially) also fails: git does not track empty directories, so
   a missing `.gitkeep` means the directory is untracked.
5. **Cost, permission or destructive warning** — none beyond disk use. `--out-dir` keeps the build
   out of the tree's `dist/`; delete `/tmp/aidtw-c72-dist` afterwards (see §3).

#### A3 — The operator guide no longer advertises the empty chain state

1. **Prerequisites** — none beyond the checkout. The build results record the README edit and the
   `grep` gate row.
2. **Command(s) or steps** —

   ```bash
   grep -n 'until C7.2' README.md
   grep -n -A 20 'run --list' README.md | head -40
   ```

3. **Expected observable result** — the first `grep` prints nothing and exits 1. The second shows
   the tutorial's `aidw run --list` block listing `task-to-pr`, `review-and-fix` and
   `prompt-to-fix` with their declared inputs, and the sentence that `aidw/` here is the Python
   package with the config at `docs/aidw/config.yaml` behind the pointer. The dual-role note's
   literal `aidw/config.yaml` is still present elsewhere in the file and is not a match for the
   retired sentence.
4. **How to tell pass from fail** — pass is: no match for `until C7.2` **and** the printed block
   names the three chains. A remaining `no chains configured` claim in the tutorial section fails,
   and so does a tutorial that shows plain `aidw` as `uv run aidw` outside `## Development`
   (`tests/test_readme_doc.py:_command_position_violations` pins that); if uncertain, run A1, whose
   focused or full suite covers that doc test.
5. **Cost, permission or destructive warning** — none.

### B. Custom CLI commands (`aidw`)

Run these with `uv run --frozen aidw` from the repository root, which makes this checkout both the
toolkit root and the target repo. All four commands are read-only; none creates a run, a worktree or
a chain record.

#### B1 — The pointer resolves the config, and the default `agent-configs` leaf is set

1. **Prerequisites** — A1's frozen sync. The pointer `aidw.config.yaml` and `docs/aidw/config.yaml`
   present (they are tracked deliverables on this branch).
2. **Command(s) or steps** —

   ```bash
   uv run --frozen aidw config show
   uv run --frozen aidw config show --json
   ```

3. **Expected observable result** — the human form prints `config file: <abs>/docs/aidw/config.yaml
   (target repo)`, then one line per resolved leaf including `schema_version: 2 (config)` and
   `paths.agent_configs_dir: docs/aidw/agent-configs (default)`. The JSON form is one object whose
   `config_file.value` is that same path and whose `config["paths.agent_configs_dir"]` is
   `{"value": "docs/aidw/agent-configs", "source": "default"}`.
4. **How to tell pass from fail** — pass is: `config file:` names `docs/aidw/config.yaml`, **not**
   `aidw/config.yaml` and not `none`; `paths.agent_configs_dir` reads
   `docs/aidw/agent-configs (default)` — `unset` means the pointer's default leaf was not
   installed, and a `config` source there would mean the config declared the key, which it must not.
   `schema_version` must read `2` with source `config`.
5. **Cost, permission or destructive warning** — none. `config show` loads and resolves only; the
   test `test_this_repos_config_loads_through_the_pointer_with_zero_issues` pins that loading
   rewrites neither file.

#### B2 — `aidw run --list` prints the three configured chains in declaration order

1. **Prerequisites** — as B1. No `gh` authentication, no model access and no run state are needed:
   `--list` describes the config and executes nothing.
2. **Command(s) or steps** —

   ```bash
   uv run --frozen aidw run --list
   uv run --frozen aidw run --list --json
   ```

3. **Expected observable result** — the text form prints, in this order (the same block the README
   tutorial shows and the build results record):

   ```text
   task-to-pr
     phase  string  required
     epic  string  required
     task  string  required
   review-and-fix
     phase  string  required
     task  string  required
   prompt-to-fix
     phase  string  required
     epic  string  required
     task  string  required
   ```

   The JSON form prints `{"chains": [{"name": …, "inputs": [{"name": …, "type": …,
   "required": …}]}, …]}` with the same three names in the same order.
4. **How to tell pass from fail** — pass is: exit 0, exactly the three chain names, in declaration
   order, each with its declared inputs. `no chains configured` fails this scenario — that is the
   state the change removed. `review-and-fix` listing an `epic` input also fails: it declares only
   `phase` and `task` in the reference composition.
5. **Cost, permission or destructive warning** — none.

#### B3 — A configured chain's ordered plan, without running it

1. **Prerequisites** — as B2. `--dry-run` prints a plan and writes nothing: no chain record, no run
   directory, no worktree, no `gh` call (the engine renders network-dependent tokens as
   `unknown (dry-run)`).
2. **Command(s) or steps** —

   ```bash
   uv run --frozen aidw run task-to-pr --set phase=07 --set epic=C7 --set task=C7.2 --dry-run
   uv run --frozen aidw run prompt-to-fix --set phase=07 --set epic=C7 --set task=C7.2 --dry-run
   ```

3. **Expected observable result** — exit 0 from each, with one line per declared step in order, of
   the shape `chain:  plan  <step-id>  <type>  <workflow>  args: …`:

   - `task-to-pr`: `chain:  plan  prompt  workflow  prompt  args: phase='07', epic='C7', task='C7.2'`
     then `chain:  plan  implement  workflow  implement  args: task_prompt_path=…`.
   - `prompt-to-fix`: `prompt`, `implement`, `review`, `fix` — four plan lines in that order.

   A token the plan cannot resolve (for example `task_prompt_path` with no recorded task worktree,
   or `pr` in the review/fix steps, which would cost a `gh pr view`) is printed as
   `unknown (dry-run)`; that is a normal plan value, not a failure.
4. **How to tell pass from fail** — pass is: exit 0 and the step ids appear in the order the chain
   declares (`prompt → implement` for `task-to-pr`; `prompt → implement → review → fix` for
   `prompt-to-fix`). A refusal naming the legacy dispatch ("takes no `--set` inputs"), an unknown
   chain (exit 2) or a step order that differs fails this scenario.
5. **Cost, permission or destructive warning** — none: `--dry-run` prints the plan and writes
   nothing. Do **not** drop `--dry-run` for this task's verification — see §4.

#### B4 — `aidw doctor` reports the pointer config and the three chains as OK

1. **Prerequisites** — A1's sync; `docs/aidw/agent-configs/` present with its `.gitkeep` (the
   pointer makes that directory a set read-path, so its absence is a `fail` line). Other doctor
   checks may depend on tools unrelated to this change (`gh`, `.mcp.json`, git state).
2. **Command(s) or steps** —

   ```bash
   uv run --frozen aidw doctor
   ```

3. **Expected observable result** — the build results record `26 checks: 0 failed, 2 warning(s)`,
   exit 0, with these two lines OK:
   `[ ok ] target config    …/docs/aidw/config.yaml (pointer) — schema version 2 (config)` and
   `[ ok ] chains   3 chain(s) valid; no protected gate is approved`. The two warnings recorded
   were the dirty working tree and the missing `.mcp.json`; both are pre-existing.
4. **How to tell pass from fail** — pass is: the `target config` line is `ok`, names
   `docs/aidw/config.yaml (pointer)` and `schema version 2 (config)`, and names no
   `paths.agent_configs_dir` read-path problem; the `chains` line is `ok` and says
   `3 chain(s) valid`. Any `fail` on those two lines fails this scenario, and so does a doctor run
   that reports `fail` on a check this change touches. A `fail` on a different check (for example
   `gh` absent on your machine) is an environment difference to record, not evidence about this
   change; the warning count may legitimately differ from 2 for the same reason.
5. **Cost, permission or destructive warning** — none. Doctor is read-only and creates no directory.

#### B5 — The conventions file and the prompt-override tree follow the pointer

1. **Prerequisites** — B1's resolution working; `docs/aidw/conventions.md` present and
   `aidw/conventions.md` absent. A scratch copy of the conventions file outside the tree (the probe
   below edits a tracked file for one command).
2. **Command(s) or steps** —

   ```bash
   git status --short aidw/conventions.md docs/aidw/conventions.md
   uv run --frozen aidw prompts list | head -5
   uv run --frozen aidw prompts check

   cp docs/aidw/conventions.md /tmp/c72-conventions.md.bak
   printf '\n## Verification gates\n' >> docs/aidw/conventions.md
   uv run --frozen aidw doctor | grep 'gates heading'
   cp /tmp/c72-conventions.md.bak docs/aidw/conventions.md
   git diff -- docs/aidw/conventions.md
   ```

   The `git status` line shows the rename (old path deleted, new path added) and no modification of
   `aidw/conventions.md`; the `prompts list` line (`repo overrides (…)`) names the pointer-relocated
   override directory, `docs/aidw/prompts`; `prompts check` reports
   `resolved repo prompts: 0 error(s), 0 warning(s)`. The temporary `## Verification gates` heading
   is deliberately one doctor recognises as gates-*like* but not as a canonical gate heading, so the
   `gates heading` check names the file it read; it is removed again in the last two steps.
3. **Expected observable result** — `prompts check` exits 0 with `0 error(s)` in the
   `resolved repo prompts` summary. The doctor `gates heading` line becomes
   `[ warn ] gates heading  unrecognised gate heading(s): `docs/aidw/conventions.md`: `## Verification gates` …`
   naming **`docs/aidw/conventions.md`**, and reverts to
   `[ ok ] gates heading  every gates-like heading is recognised` after the restore. The final
   `git diff -- docs/aidw/conventions.md` prints nothing.
4. **How to tell pass from fail** — the discriminator is the **file name in the warning**: it must
   be `docs/aidw/conventions.md`. If the probe produces no warning at all, the relocated conventions
   file is not the source `read_conventions_sources` reads, which is exactly the silent degradation
   design §17 Z73 rules out. If the warning names `AGENTS.md` only, or the pre-pointer
   `aidw/conventions.md`, that is the same failure. A non-empty final `git diff` means the probe was
   not fully undone.
5. **Cost, permission or destructive warning** — **this scenario writes to a tracked file**: it
   appends one heading to `docs/aidw/conventions.md` and restores it from the backup. If you
   interrupt between the two, restore the backup (`cp /tmp/c72-conventions.md.bak
   docs/aidw/conventions.md`) before doing anything else. Do not use `git checkout --` or
   `git restore` for the restore in a tree with unrelated changes, and do not run this probe on a
   branch you are not willing to re-verify with A1 afterwards. The final `git diff` is the check
   that the tree is back to the state the guide found.

## 3. Teardown

- Delete the build artefacts: `rm -rf /tmp/aidtw-c72-dist` (scenario A2).
- Delete the conventions backup: `rm -f /tmp/c72-conventions.md.bak` (scenario B5), **after**
  confirming `git diff -- docs/aidw/conventions.md` is empty and
  `grep -c 'Verification gates' docs/aidw/conventions.md` prints `0`.
- Confirm the probe left no trace: `git status --short` should show only the files this branch
  already carried (`aidw.config.yaml`, `docs/aidw/config.yaml`,
  `docs/aidw/agent-configs/.gitkeep`, `docs/aidw/conventions.md`, `README.md`, `design.md`,
  `tests/test_doctor.py`, `tests/test_packaging.py`, `tests/test_target_config.py`, plus the
  untracked files under `paths.implementation_results_dir`).
- Delete any temporary git repositories the pytest scenario would have created: the suite removes
  its own temporary repositories, so normally there is nothing to delete; check the system temp
  directory for leftovers only if A1 failed mid-run.
- No branch, worktree, run record, chain record or `gh` state is created by any scenario: `config
  show`, `run --list`, `run --dry-run`, `doctor` and `prompts list` are read-only, and `--dry-run`
  documents that it prints a plan and writes nothing. If you nevertheless find a new directory under
  the machine-local state root after running them, treat that as a finding and keep it for
  inspection rather than deleting it silently.
- Nothing in this guide creates a cloud resource, a browser session or a deployed stack, so there is
  no cloud-side teardown. The `uv sync --frozen` environment (`.venv/`) is ordinary development
  state and may stay.

## 4. Could not be exercised in this environment

- **Running a configured chain for real** (`uv run --frozen aidw run task-to-pr --set …` without
  `--dry-run`, and the same for `prompt-to-fix`). The build results record no chain execution: it
  would spend real model tokens, create a task worktree and run records, and — through the
  `implement` step — open a pull request via `gh`. It needs Pi credentials, a `gh` token with write
  scope and a real roadmap task, and it must not be pointed at the delivery branch. Environment that
  would exercise it: a disposable branch (or a fork) of this or a scratch target repository, with
  model budget and a throwaway GitHub repository, run by a human who intends to review the PR it
  opens. The plan in B3 is the safe, recorded substitute.
- **CI (`.github/workflows/ci.yml`)**: the change depends on CI's doctor and pytest gates staying
  green, but GitHub Actions cannot be exercised from a developer checkout. Environment: the branch
  pushed to the fork/remote with Actions enabled — the delivery stage's PR is where this is
  observed.
- **`aidw doctor`'s unrelated checks** on a machine without `gh`, without `.mcp.json`, or with a
  different git state. The build results recorded 26 checks / 0 failed / 2 warnings on the recording
  machine; those two warnings (`git — branch 07-C7.2, dirty working tree`, `mcp config — missing
  .mcp.json`) are pre-existing and unrelated, and other machines may show a different warning or
  failure count for the same reason. The discriminating check in B4 is the two named lines, not the
  totals.
- **The full `pytest` result is a reused recorded gate, not a fresh run at record time.** The build
  results' "Deviations observed during recording" section states that gate `suite` was reused for
  the same tree (`06ac09baf209`) and scope, originating from the `update-traceability` stage, and
  that no subset was re-invoked for a count. A1 lets a human re-run it; if you do, your result is a
  new observation and does not contradict or replace the recorded one.
- **No browser UI, no cloud provider (AWS or otherwise) and no deployed stack is touched by this
  change.** The changed files are YAML configuration, Markdown (README, `docs/aidw/conventions.md`,
  `design.md`) and three test modules; nothing here renders a screen or calls a cloud API, so there
  is no surface of those kinds that this guide could be unable to cover. The only credentials any
  scenario could need are the ones A1/A2 (`uv`) and B2–B5 (none) already have.
- **Nothing in the build results is marked `unverified`.** This guide therefore carries no
  `unverified` row forward; every outcome it cites is a recorded pass, with the reuse and
  environment caveats stated above.
