# Integration-test guide — M1.1: Decouple `doctor` from `workflows.prompt`

## 1. What this guide covers

This is a **hand-run** procedure for exercising the M1.1 layering change on branch `06-M1.1`.
G1.3's numbered spec-document rule `spec_document_number` and its `_SPEC_DOCUMENT_RE` now live
in the non-workflow module `aidw/specs.py`; `aidw doctor` and the `aidw prompt` workflow both
import that one object from there, and no `aidw` module imports a symbol from
`aidw.workflows.prompt`. The guide walks three surfaces — the repo's existing static/layering
checks and its task-scoped tests, the `aidw doctor` CLI (`specs dir` row), and the
`aidw prompt --dry-run` preflight that resolves `Design N` citations. **It is a hand-run
procedure: nothing in this document has been executed by the toolkit.** You run each step in
your own environment; `build-results.md` beside this file records only what its own gate run
observed.

## 2. Scenarios

### Surface A — existing repo tooling: static layering checks and task-scoped tests

#### Scenario A1 — no `aidw` module imports a symbol from the prompt workflow

- **Prerequisites:** a checkout of branch `06-M1.1`; `grep` available. No credentials, services
  or seed data.
- **Commands:**
  ```bash
  # from the repository root
  grep -rn "from aidw.workflows.prompt" aidw/
  ```
- **Expected observable result:** no lines of output and a non-zero exit status. The build
  results record this gate as passing with no matches.
- **How to tell pass from fail:** pass = the command prints nothing and exits 1. Fail = any
  printed `aidw/...py:...:from aidw.workflows.prompt import ...` line, or exit 0.
- **Cost, permission or destructive warning:** none — read-only.

#### Scenario A2 — the shared module imports nothing from the workflows package

- **Prerequisites:** a checkout of branch `06-M1.1`; `grep` available.
- **Commands:**
  ```bash
  # import statements only: anchored at start of line
  grep -n "^from aidw.workflows\|^import aidw.workflows" aidw/specs.py
  # the raw mention, for comparison
  grep -n "aidw\.workflows" aidw/specs.py
  ```
- **Expected observable result:** the first command prints nothing (exit 1). The second prints
  exactly one line, line 6: the module docstring's `:mod:`aidw.workflows.prompt`` reference
  describing the resolver — a docstring mention, not an import. The build results record this
  gate as passing ("only the docstring names the resolver; no `aidw.workflows` import").
- **How to tell pass from fail:** pass = the anchored grep is empty and the only `aidw.workflows`
  mention in the file is inside the docstring. Fail = any `from aidw.workflows...` /
  `import aidw.workflows...` line, or a mention outside the module docstring.
- **Cost, permission or destructive warning:** none — read-only.

#### Scenario A3 — one object, shared by `doctor`, the prompt workflow and `specs`

- **Prerequisites:** this repository's environment installed from the lockfile
  (`uv sync --frozen`). No network needed afterwards.
- **Commands:**
  ```bash
  uv run --frozen python -c "import aidw.doctor as d, aidw.specs as s, aidw.workflows.prompt as p; print(d.spec_document_number is s.spec_document_number, p.spec_document_number is s.spec_document_number); print(s.spec_document_number('Design 4 - Story.md'), s.spec_document_number('Design 20.1 - Sub.md'), s.spec_document_number('Design draft.md'), s.spec_document_number('design 4 - Lowercase.md'))"
  ```
- **Expected observable result:** the first printed line is `True True`; the second is
  `4 20.1 None None`. (The four filename cases are the task prompt's own examples; `None` for
  the lowercase name is the case-sensitivity the rule is specified with.)
- **How to tell pass from fail:** pass = `True True` then `4 20.1 None None`. Fail = any
  `False` (a second copy of the function exists — the failure the move exists to prevent) or a
  different number/`None` tuple (the filename rule changed).
- **Cost, permission or destructive warning:** none — read-only import and calls.

#### Scenario A4 — the task-scoped test files pass

- **Prerequisites:** the environment installed from the lockfile (`uv sync --frozen`); the four
  test files present (`tests/test_specs.py`, `tests/test_doctor.py`,
  `tests/test_prompt_workflow.py`, `tests/test_roadmap_format.py`).
- **Commands:**
  ```bash
  uv run --frozen pytest tests/test_specs.py tests/test_doctor.py tests/test_prompt_workflow.py tests/test_roadmap_format.py
  ```
  This is the task prompt's own task-scoped selection. The build results record these files as
  covered by the full-suite run (`2655 passed`), **not** re-run as a separate subset.
- **Expected observable result:** a pytest summary with no failures and no errors, exit status 0.
- **How to tell pass from fail:** pass = exit 0 and a summary line reporting zero failed/zero
  error. Fail = any `F`/`E` in the summary, any non-zero exit, or a collection error naming one
  of these files. Do not compare the collected count to `2655`: that number is the full suite's,
  and this subset is smaller.
- **Cost, permission or destructive warning:** none — local test run, no network or spend. The
  suite creates temporary git repositories under pytest temp directories; it must leave no
  `*-pytest-*` directory in the toolkit's `runs/` tree (the repo's `tests/conftest.py` guard).

### Surface B — custom CLI command: `aidw doctor`

`aidw doctor` resolves its target from `--repo` > `$AIDW_REPO` > cwd, and `--repo` is an
**app-level** flag that precedes the subcommand (`aidw --repo <path> doctor`). The `specs dir`
row is advisory: a miss is a `WARN`, never a `FAIL`, and never changes the exit code. Rows are
printed as `[  ok  ] <name>  <detail>`, `[ warn ] …`, or `[ fail ] …`.

#### Scenario B1 — a declared `paths.specs_dir` with one numbered document is `ok`

- **Prerequisites:** a scratch git repository with an `aidw/` directory whose `aidw/config.yaml`
  declares `paths.specs_dir`, plus a directory holding at least one
  `Design <number> - <title>.md` file. The YAML leaf is a `paths` child, as documented in
  `docs/target-repo-config.md`:
  ```bash
  WORK=$(mktemp -d)
  cd "$WORK" && git init -q . && mkdir -p aidw specs
  printf 'paths:\n  specs_dir: specs\n' > aidw/config.yaml
  : > "specs/Design 4 - Story.md"
  ```
- **Commands:** run from a checkout of branch `06-M1.1` so `uv run` resolves the toolkit, with
  `--repo` pointing at the scratch target:
  ```bash
  uv run --frozen aidw --repo "$WORK" doctor
  ```
- **Expected observable result:** a row beginning `[  ok  ] specs dir` whose detail ends in
  `1 numbered spec document(s)` (the detail is `<specs path> — 1 numbered spec document(s)`).
- **How to tell pass from fail:** pass = that row shows `ok` and the count is exactly `1`.
  Fail = the row shows `warn` for a directory that does hold one numbered document, or a count
  other than 1.
- **Cost, permission or destructive warning:** none. Everything written lives under a `mktemp`
  directory; see Teardown.

#### Scenario B2 — a declared directory with no numbered document is a `warn`

- **Prerequisites:** the scratch repo from B1, with only files that do **not** match
  `Design <number> - <title>.md`.
- **Commands:**
  ```bash
  rm -f "$WORK/specs/Design 4 - Story.md"
  : > "$WORK/specs/Design draft.md"
  uv run --frozen aidw --repo "$WORK" doctor
  ```
- **Expected observable result:** a row beginning `[ warn ] specs dir` whose detail says
  `holds no numbered spec document (`Design <number> - <title>.md`)` and appends the remedy
  naming `paths.specs_dir` in `aidw/config.yaml`.
- **How to tell pass from fail:** pass = `warn` on that row with that wording. Fail = `ok` (the
  rule is matching files it should reject — e.g. a loosened glob), `fail`, or an exit code
  driven by this advisory row.
- **Cost, permission or destructive warning:** none. The file removal is confined to the
  scratch repo.

#### Scenario B3 — a declared directory that does not exist is a `warn`

- **Prerequisites:** the scratch repo from B1, with `paths.specs_dir` pointing at a directory
  that is absent.
- **Commands:**
  ```bash
  printf 'paths:\n  specs_dir: missing-specs\n' > "$WORK/aidw/config.yaml"
  uv run --frozen aidw --repo "$WORK" doctor
  ```
- **Expected observable result:** a row beginning `[ warn ] specs dir` whose detail says
  `` `paths.specs_dir` <path> does not exist `` and appends the remedy.
- **How to tell pass from fail:** pass = `warn` with `does not exist`. Fail = `fail` (a missing
  specs directory must never fail `validate_paths`), `ok`, or a non-zero exit caused by it.
- **Cost, permission or destructive warning:** none.

#### Scenario B4 — no `paths.specs_dir` and no root `design.md` is a `warn`

- **Prerequisites:** a **separate** scratch git repository (not the B1 one, whose config
  declares `specs_dir`) with **no** `aidw/config.yaml` at all — the check's documented
  behaviour is that a missing config degrades to "nothing declared" — and no root
  `design.md`.
- **Commands:**
  ```bash
  WORK2=$(mktemp -d)
  cd "$WORK2" && git init -q . && cd - >/dev/null
  uv run --frozen aidw --repo "$WORK2" doctor
  ```
- **Expected observable result:** a row beginning `[ warn ] specs dir` whose detail says
  `` `paths.specs_dir` is unset and there is no root `design.md`, so a `Design N` citation
  cannot resolve `` and appends the remedy.
- **How to tell pass from fail:** pass = exactly that `warn` wording. Fail = `ok`/`fail`, or a
  different cause named in the detail (which would mean the check's branch order changed).
- **Cost, permission or destructive warning:** none.

### Surface C — custom CLI command: `aidw prompt` preflight (`--dry-run`)

`aidw prompt <phase> <epic> <task>` takes three positional arguments — the roadmap file's own
usage line is `uv run aidw prompt 06 M1 M1.1`. `--dry-run` plans only (no writes) and
`--no-fetch` skips the fetch and base-branch freshness check, so no network is needed. This
drives the same shared predicate through the workflow's `_spec_document_matches` / `_spec_gaps`
path.

#### Scenario C1 — the `Design 4` / `Design 8.1` citations for M1.1 resolve, with no writes

- **Prerequisites:** a checkout of branch `06-M1.1` as the target (this repository has a root
  `design.md` and no `aidw/config.yaml`, so `Design N` resolves against `design.md` by
  default); the roadmap line for `M1.1` in `docs/tasks/06 - Orchestrator decomposition.md` is
  currently `- [x]`; environment installed (`uv sync --frozen`). Network is not required with
  `--no-fetch`.
- **Commands:**
  ```bash
  uv run --frozen aidw prompt 06 M1 M1.1 --dry-run --no-fetch
  # then confirm nothing was written:
  git status --short
  ```
- **Expected observable result:** the dry-run plan is printed (the stages the run would take)
  with **no** `refusing: cannot author` block, and `git status --short` shows the same entries
  it showed before the command. The exact dry-run transcript is not recorded in
  `build-results.md`, so do not compare its text to a saved copy.
- **How to tell pass from fail:** pass = exit 0, no `refusing: cannot author \`M1.1\`` block on
  stderr, and no new untracked file or directory (in particular nothing under the machine-local
  `runs/` tree) compared with the `git status --short` you took before running. Fail = a
  spec-gap refusal naming a cited section of `Design 4` / `Design 8.1` that did not occur
  before the change (the predicate or resolution moved, not just relocated), or any write
  despite `--dry-run`.
- **Cost, permission or destructive warning:** `--dry-run` is specified to write nothing; no
  spend and no credentials. It must not be run without `--dry-run` (that would start a real
  authoring run and a model call).

## 3. Teardown

- Delete the scratch target repositories: `rm -rf "$WORK" "$WORK2"`. Both were created under
  `mktemp` directories by Surface B.
- Scenario C1 creates no run directory or file. If one appears, treat it as a failure of that
  scenario's "writes nothing" check and remove it per your normal `runs/` hygiene.
- Scenario A4 leaves pytest temporary directories only; ensure no `*-pytest-*` directory
  remains in the toolkit's `runs/` tree.
- No branches, commits, environment variables, cloud resources or committed files are created
  by any scenario. If you used `$AIDW_REPO` instead of `--repo`, unset it
  (`unset AIDW_REPO`). If you changed the shell's cwd with `cd "$WORK"`, return to the
  repository checkout.

## 4. Could not be exercised in this environment

- **`aidw doctor` output byte-identical before vs after the change for the same target.**
  `build-results.md` records this row as **unverified**, with the reason: the before-state is
  not retrievable on this branch without reverting the change, which the recording stage must
  not do; behaviour preservation is instead covered by the unrebaselined doctor and
  prompt-workflow tests. This guide carries it as unverified. To exercise it by hand you would
  need a second checkout at the parent of this branch, run `aidw doctor` against an identical
  target in both trees, and diff the two outputs — an environment this guide does not assume.
- **The full suite and the doctor gate as fresh runs.** `build-results.md` cites both from
  reusable gates recorded earlier for the same tree (`suite`, tree `057606c669f5`;
  `doctor`, tree `057606c669f5`); it does not record a fresh run of either in the record stage.
  This guide does not ask you to re-record them — A4 is the task-scoped subset, and the full
  suite belongs to the repo's gate run.
- **A target repo that declares `paths.specs_dir` and relies on per-document `Design N`
  resolution end to end.** B1–B3 exercise the doctor side of that channel against scratch
  repos, and A3 exercises the predicate; a real `aidw prompt` run against such a target would
  need that target checked out, configured and (for a non-dry run) a model call. C1 therefore
  runs against this repository's root `design.md` channel.
- **Any deployed stack, cloud account (including AWS), browser flow or paid service.** None is
  involved in this change — no scenario here touches one, and no credentials or spend are
  required beyond the local `uv`/`pytest` toolchain.
