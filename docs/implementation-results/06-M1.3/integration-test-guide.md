# Integration-Test Guide — M1.3: Split the two monolithic workflow test files by area

**Branch:** `06-M1.3`
**Results directory:** `paths.implementation_results_dir` → `docs/implementation-results/06-M1.3/`
**Build results:** `docs/implementation-results/06-M1.3/build-results.md` (the sole evidence base for
every outcome quoted below)

## 1. What this guide covers

This procedure exercises the change on branch `06-M1.3`: the relocation-only split of
`tests/test_implement_workflow.py` into ten `tests/test_implement_workflow_*.py` modules and of
`tests/test_fix_workflow.py` into seven `tests/test_fix_workflow_*.py` modules, with each file's
previously shared helpers hoisted once into `tests/implement_workflow_harness.py` and
`tests/fix_workflow_harness.py` respectively. It walks the surfaces the diff and the build-results
document point at: the pytest suite as the repo's own verification gate, the per-file collected-count
contract, the body-identity (relocation-only) claim, the harness modules' non-collection and
non-duplication, and the toolkit's own `aidw gate` / `aidw doctor` checks that the record stage cited.
There is no production `aidw/*` change, no new CLI subcommand, no route, no browser screen and no
cloud resource in this diff. **This is a hand-run procedure for a human operator: nothing in it has
been executed by the toolkit, and no scenario below has been run while writing this document.**

## 2. Scenarios

Each scenario lists **Prerequisites**, **Commands/steps**, **Expected observable result**, **How to
tell pass from fail**, and **Cost, permission or destructive warning**, in that order.

---

### A. Repo's existing tooling — pytest and the test tree

#### A1. The full `testpaths` suite stays green

1. **Prerequisites** —
   - The `06-M1.3` branch checked out; `uv` on `PATH`.
   - Dependencies synced: `uv sync --frozen` has already run (the lock is frozen, so a stale
     `uv.lock` is a failure, not an update).
   - A POSIX shell at the repo root, `git` available, and the `baseline-verbatim` tag reachable
     (the suite has a golden that reads it; a shallow, tagless clone fails — see
     `.github/workflows/ci.yml`).
   - No `aidw` config edits and no environment variables required.
2. **Commands/steps** —
   ```bash
   uv run --frozen pytest
   ```
   (Equivalently, and as the record stage did it, with the declared document scope:
   `aidw gate run suite --ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts -- uv run --frozen pytest` — see A7 for the gate form.)
3. **Expected observable result** — pytest runs both `testpaths` roots (`tests` and
   `prompts/scripts/review-followup/tests`) with the configured `addopts = "-q -n auto"`, exits `0`,
   and prints a single summary line of the form `2655 passed in …s`. The recorded outcome for this
   tree in the build results is `✅ Pass (2655 passed in 58.34s)`.
4. **How to tell pass from fail** — Exit status `0` **and** a summary line reporting `passed` with
   zero `failed`/`error` entries for the whole run. Any non-zero exit, any `failed`/`error` line, or
   a total that is not 2655 is a fail — a changed total means a test was added, dropped, merged or
   renamed, which this task forbids.
5. **Cost, permission or destructive warning** — No spend and no credentials. The suite creates
   roughly 300 temporary git repositories under pytest's `tmp_path` and removes them; it writes no
   toolkit `runs/` state (the session guard in `tests/conftest.py` deletes any stray
   `runs/*-pytest-*`). Nothing outside the repo and the OS temp directory is written.

#### A2. The split set alone (the 17 new modules)

1. **Prerequisites** — As A1; the two monoliths must be absent (`tests/test_implement_workflow.py`
   and `tests/test_fix_workflow.py` are deleted on this branch — their presence would signal a
   partially-applied split).
2. **Commands/steps** —
   ```bash
   uv run --frozen pytest tests/test_implement_workflow_*.py tests/test_fix_workflow_*.py
   ```
3. **Expected observable result** — The glob expands to 17 modules (10 implement, 7 fix) and pytest
   prints `224 passed in …s`. The build results record `✅ Pass (224 passed in 20.52s)` for this
   selection, and 224 is the recorded sum of the per-module collection counts (132 + 92).
4. **How to tell pass from fail** — Exit status `0` and a total of exactly `224 passed`. A different
   total, any failure, or a collection error (`exit 2`, e.g. `ModuleNotFoundError:
   implement_workflow_harness`) is a fail — the harness import block is the likeliest breakage.
5. **Cost, permission or destructive warning** — None. Same temporary-repo behaviour as A1.

#### A3. Collected-count parity, per file (the task's acceptance contract)

The contract is equality per file, not any line count: the roadmap's "4,204 lines" figure is stale
and is not the criterion (task prompt requirement 4).

1. **Prerequisites** — As A1. The pre-split monoliths must be readable from git history; at record
   time they were read with `git show HEAD:tests/…` while they were still staged as deletions. After
   delivery, `main` still holds them, so use `main` as the base below (`git rev-parse --verify main`
   confirms it resolves locally).
2. **Commands/steps** — "Before", per file, collected from history into a temp directory (no test is
   executed), then "after" on the split glob:
   ```bash
   before=$(mktemp -d)
   git show main:tests/test_implement_workflow.py > "$before/test_implement_workflow.py"
   git show main:tests/test_fix_workflow.py      > "$before/test_fix_workflow.py"

   uv run --frozen pytest --collect-only -q "$before/test_implement_workflow.py"
   uv run --frozen pytest --collect-only -q "$before/test_fix_workflow.py"

   uv run --frozen pytest --collect-only -q tests/test_implement_workflow_*.py
   uv run --frozen pytest --collect-only -q tests/test_fix_workflow_*.py
   ```
   If `main` does not yet contain the monoliths in your clone, substitute the commit that still did
   (`git log --oneline -- tests/test_implement_workflow.py` lists it). The build results record that
   the before-counts were reproduced this way "into a temporary directory (`--collect-only`, no test
   executed)".
3. **Expected observable result** — Four summary lines, in order, reading `132 tests collected`,
   `92 tests collected`, `132 tests collected`, `92 tests collected`. The build results record
   `✅ 132 = 132` (11 + 5 + 24 + 27 + 8 + 14 + 9 + 15 + 12 + 7) and `✅ 92 = 92` (4 + 7 + 26 + 19 +
   5 + 16 + 15). Parametrized tests keep their expanded instances, so the totals are instance counts.
4. **How to tell pass from fail** — Compare before vs after **per file**: implement must be equal and
   fix must be equal. An unequal pair means a test was added, dropped, merged or renamed. A
   collection error (non-zero exit, `errors during collection`) is also a fail: the monoliths are
   import-self-contained, so collecting them from a temp directory should not need `tests/conftest.py`.
5. **Cost, permission or destructive warning** — None. `--collect-only` imports test modules but
   executes no test. The `$before` directory is scratch and must be removed in teardown.

#### A4. Relocation-only: every `def test_*` body is unchanged

1. **Prerequisites** — As A3; the pre-split files readable from git history.
2. **Commands/steps** —
   - Confirm the diff is `tests/`-only:
     ```bash
     git diff main --name-status
     ```
     Every listed path must be under `tests/` (the build results record 21 paths, all under `tests/`).
   - Inspect a sample of moved tests by hand against history, e.g.:
     ```bash
     git diff main -- tests/test_implement_workflow_preflight.py tests/test_fix_workflow_preflight.py
     ```
     and read the corresponding `def test_*` blocks in the new file beside
     `git show main:tests/test_implement_workflow.py`.
   - **Unconfirmed:** the build results' full body-identity check ("AST comparison of each `def
     test_*` against `git show HEAD:tests/...`; implement 124 old / 124 new functions, fix 88 old /
     88 new; 0 bodies differ") was performed by a comparison script that is **not** in this tree and
     whose command is not recorded. Do not expect a ready-made command for it; reproduce it with your
     own AST walk, or accept the recorded row as the evidence and limit the hand check to the sample
     diff above. Any stricter automation you write is yours, not this repo's.
3. **Expected observable result** — `git diff main --name-status` lists only `tests/` paths; the
   sampled diffs show no change to any `def test_*` body, its name, its `parametrize` decoration, its
   assertion or its in-test docs/comment — only import blocks and helper definitions differ. The
   build results record "**0** bodies differ".
4. **How to tell pass from fail** — A changed assertion, a renamed test, a reworded in-test docstring,
   or any non-`tests/` path in the name-status output is a fail. Absence of the AST script is **not**
   a fail — it is the reason this step is partly unconfirmed.
5. **Cost, permission or destructive warning** — None. Read-only `git` and file reads; do not edit the
   branch to "make the diff smaller".

#### A5. Helpers are defined once, and the two harnesses stay separate

1. **Prerequisites** — As A1 (files present in the working tree).
2. **Commands/steps** —
   ```bash
   grep -rlE "^(def|class) _Recorder\b" tests/*.py
   grep -rlE "^(def|class) (_fix_layout|_state_of|_tick_records)\b" tests/*.py
   grep -rlE "^(def|class) (_roots|_runs_root|_patch)\b" tests/*.py
   ls tests/*harness*.py
   ```
3. **Expected observable result** —
   - First grep: only `tests/implement_workflow_harness.py`.
   - Second grep: only `tests/fix_workflow_harness.py`.
   - Third grep: `_roots`/`_runs_root`/`_patch` appear once per split set — in that set's own harness
     and in none of the new test modules (both harnesses define their own copy, with different
     bodies/signatures, and that is intended).
   - `ls` lists exactly three harness modules: `tests/fix_workflow_harness.py`,
     `tests/implement_workflow_harness.py`, and `tests/prompt_workflow_harness.py` (M1.2's output,
     out of scope).
   The build results record the same result for the `_Recorder`, `_fix_layout`, `_state_of`,
   `_tick_records`, `_roots`, `_runs_root` and `_patch` names.
4. **How to tell pass from fail** — A helper symbol defined in more than one module of its own split
   set (a harness **and** a test module, or two test modules) is a fail. The two workflows' lookalike
   helpers (`_init_repo`, `_roots`, `_patch`) legitimately differ in body and must not be merged; an
   attempt to unify them is a fail of the "harnesses stay separate" rule, not a cleanup.
5. **Cost, permission or destructive warning** — None. Read-only greps.

#### A6. The harness modules are not collected as tests

1. **Prerequisites** — As A1.
2. **Commands/steps** —
   ```bash
   uv run --frozen pytest --collect-only -q tests/ | grep -c harness
   ```
   (Or drop the pipe and read the output.) `pyproject.toml` sets no `python_files` override, so
   pytest's defaults (`test_*.py`, `*_test.py`) apply and neither `*_harness.py` name matches.
3. **Expected observable result** — `0` (or no output lines mentioning a harness module). The three
   harness modules contribute no test IDs.
4. **How to tell pass from fail** — Any collected ID naming a harness module, or a collection error
   caused by importing one as a test module, is a fail.
5. **Cost, permission or destructive warning** — None. Collection only; no test executes.

---

### B. Custom CLI/TUI commands — the toolkit's own `aidw` gates

#### B1. `aidw gate run suite` records (or reuses) the suite outcome

1. **Prerequisites** — As A1, plus a run to record into: `aidw gate run` records into the latest run
   for the current branch unless `AIDW_RUN_ID`/`AIDW_STAGE` or `--run`/`--stage` name one, and a
   missing run is reported rather than silently created (README "`aidw gate`"). You need a resolvable
   base branch (`--base`, default `main`) for the tree identity.
2. **Commands/steps** —
   ```bash
   aidw gate run suite \
     --ignore docs/implementation-results --ignore docs/architecture \
     --ignore docs/tasks --ignore docs/task-prompts \
     -- uv run --frozen pytest
   aidw gate list
   ```
   If your earlier stage already gated this content, add `--force` **only** when the environment
   changed under a passing gate (dependencies reinstalled, a gitignored cache rebuilt).
3. **Expected observable result** — The first ask runs the command and prints its output tail followed
   by one outcome line, then `aidw gate list` shows a `suite` row with command, summary, duration and
   the four declared `--ignore` paths. On an unchanged tree a later ask prints
   `note: this run already passed this gate for this tree` and
   `reused: gate 'suite' passed for tree <id> at <timestamp> by stage '<name>' (<n> passed in …s)`
   and exits `0` without running anything. The build results record such a citation for tree
   `d9146484e404`, stage `impliment-task`, `2026-11-30T21:14:29Z`.
4. **How to tell pass from fail** — Exit status equals the gate's own exit code: `0` on a pass or a
   legitimate reuse; a non-zero exit fails the stage that asked. A citation whose key, command, tree
   or declared `--ignore` set differs from yours must not be trusted — the gate fails closed and
   re-runs in that case, so seeing a reuse for a *different* scope is a fail of the scope declaration.
5. **Cost, permission or destructive warning** — Writes run state under the toolkit/run root
   (`runs/`, gitignored and machine-local per `design.md` §13). No network, no spend, no credentials.
   The gate execs your own command, so it inherits A1's effects only.

#### B2. `aidw doctor` is unchanged by a `tests/`-only diff

1. **Prerequisites** — As A1, plus whatever the doctor checks require locally (it reports a missing
   `pi` as a hard failure; CI installs
   `npm install -g --ignore-scripts @earendil-works/pi-coding-agent` for exactly that reason).
2. **Commands/steps** —
   ```bash
   uv run --frozen aidw doctor
   ```
3. **Expected observable result** — A summary line in the recorded shape
   `25 checks: 0 failed, 2 warning(s)` (build results record `✅ Pass` with that text). Exit `0`.
4. **How to tell pass from fail** — Any `failed` check (in particular a missing `pi`) is a fail. The
   two warnings are the recorded baseline; a *third* warning, or a different total, means something
   other than this `tests/`-only change moved.
5. **Cost, permission or destructive warning** — Read-only inspection of the toolkit and target repo
   config. No spend; the `pi` prerequisite is an install you own, not something this guide performs.

---

### C. Browser UI flows

**None.** No changed file, build-results row or task-prompt statement names a screen, route, page or
browser-facing surface — the diff is `tests/`-only (17 new test modules, 2 harness modules, 2
deletions).

### D. External actions (cloud provider, deployed stack, paid service)

**None.** No changed file, build-results row or task-prompt statement names a cloud account, bucket,
role, ARN, deployed stack or paid API. `design.md` §15 fixes that no test invokes a real Pi model, so
even the suite's agent paths are faked.

## 3. Teardown

1. **Scratch directories** — Remove the `mktemp -d` directory created in A3:
   ```bash
   rm -rf "$before"
   ```
   (and any directory you made for A4's own AST comparison). Verify with
   `git status --short` that no scratch file was left in the tree.
2. **Run state** — `aidw gate run` / `aidw gate list` and `aidw doctor` may create or append under
   the machine-local run root (`runs/`, gitignored) and `.pytest_cache/`. Delete them only if you
   created them and do not want the recorded gate citation any more:
   ```bash
   rm -rf runs .pytest_cache
   ```
   `aidw` run state is machine-local and never committed; removing it discards the `suite` citation
   B1 produced.
3. **Working tree / branches** — No scenario creates a branch, commit, worktree, tag or pull request.
   Confirm with `git branch --show-current` (still `06-M1.3`) and `git status --short` (unchanged from
   before the guide; the two monolith deletions and the new modules are this branch's own content, not
   guide output). Do not revert, reset or clean anything to "tidy up".
4. **Environment variables** — None were set. If you exported `AIDW_RUN_ID`/`AIDW_STAGE` to pin B1 to a
   run, unset them.
5. **External resources** — None were created, so there is nothing to delete, stop or drain; no spend
   was incurred.

## 4. Could not be exercised in this environment

- **CI as CI actually runs** (`.github/workflows/ci.yml`) — the workflow runs on
  `ubuntu-latest`, installs Pi with `npm`, then runs `uv sync --frozen`, `uv run --frozen pytest` and
  `uv run --frozen aidw doctor` with `fetch-depth: 0`. A local run reproduces the commands but not the
  hosted Ubuntu runner, the Pi install, or the Actions cache/checkout semantics. Exercise it by
  pushing the branch and reading the Actions run on the pull request; the delivery (`/pr`) stage opens
  that PR, and this guide does not.
- **The full body-identity AST comparison** (A4) — the comparison that produced the build results'
  "124 old / 124 new, 88 old / 88 new, 0 bodies differ" result is not committed as a script and its
  command is not recorded, so the exact check is **unconfirmed** here; a human must write their own
  AST walk or rely on the recorded row plus a sampled diff. Nothing about this is a deployed-stack or
  paid-service limitation — it is a missing artefact in the tree.
- **A second reviewer's reading of the split** (per-test placement across the 17 modules, and the
  judgement that no test fits two areas) — the task prompt makes placement the implementer's
  judgement, and the build results only assert per-module counts and body identity. Confirm it by
  reading `docs/tasks/06 - Orchestrator decomposition.md` entry M1.3 alongside the module docstrings;
  it cannot be mechanised from this guide.
- **Nothing requires a cloud account, a paid service, hardware, a browser or a deployed stack** — this
  change has no such surface. The only credential- or spend-shaped prerequisites anywhere in the gate
  set belong to the hosted CI runner (Pi install, GitHub Actions minutes), not to the change.

### Recorded `unverified` rows this guide carries as unverified

- **Lint** — the build results record `unverified` with the reason: this repo configures no
  linter/formatter/type-checker (`AGENTS.md` "Gates — run exactly these, and only these"), so there is
  no lint command to run. This guide therefore contains no lint scenario; do not substitute one.
