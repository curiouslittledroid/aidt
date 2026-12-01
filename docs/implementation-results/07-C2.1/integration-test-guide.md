# Integration Test Guide — C2.1: Locate the `aidw` directory through an optional root pointer

**Branch:** `07-C2.1`
**Evidence:** `docs/implementation-results/07-C2.1/build-results.md` (read in full)
**Task prompt:** `docs/task-prompts/07-C2.1-prompt.md`
**Configuration keys referenced:** `paths.implementation_results_dir`, `paths.task_prompts_dir`

## 1. What this guide covers

This is a **hand-run** procedure for verifying, by hand, that task C2.1 relocates a target
repo's whole tracked `aidw` convention through the optional `<target>/aidw.config.yaml`
pointer (`aidw_dir: <dir>`) — the config file, the prompt-shadow tree, `conventions.md` and
the default `paths.agent_configs_dir` — with a fail-closed refusal and no fallback to
`<target>/aidw/`. It walks the surfaces the change actually touches: the repository's own
test command (`uv run --frozen pytest`), and the `aidw doctor`, `aidw config show`,
`aidw tasks`, `aidw prompts list` / `aidw prompts check` commands plus the shared workflow
preflight that `aidw prompt` runs. **Nothing in this guide has been executed by the
toolkit**: every command below is for a human to run in their own checkout. Where a step's
outcome is already recorded in the build results, the expected result below says what the
record records — every gate in it is recorded as passing.

### Shared fixtures

Every scenario below runs `aidw` against a throw-away **target repo** (never against this
toolkit checkout), because the pointer is read from the resolved target root only
(`--repo` > `$AIDW_REPO` > cwd are unchanged). Create all fixtures once, from the toolkit
root, in the shell you will use for the scenarios:

```bash
set -euo pipefail
FIXTURES="$(mktemp -d /tmp/c21-guide.XXXXXX)"
echo "FIXTURES=$FIXTURES"

read_paths() {   # $1 = target repo dir: the read-paths `validate_paths` requires
  mkdir -p "$1/docs/tasks" "$1/docs/task-prompts" "$1/docs/implementation-results"
  printf '# template\n' > "$1/docs/implementation-results/TEMPLATE.md"
  printf '# Fixture repo\n' > "$1/AGENTS.md"
}

commit() {       # $1 = target repo dir
  git -C "$1" add -A
  git -C "$1" -c user.email=guide@example.invalid -c user.name=guide commit -qm fixture
}

new_repo() {     # $1 = target repo dir
  mkdir -p "$1"
  git -C "$1" init -q
  read_paths "$1"
  commit "$1"
}

# F1: no pointer, no aidw/ (the `absent` provenance case)
new_repo "$FIXTURES/f1"

# F2: healthy pointer — the whole convention relocated to docs/aidw/
new_repo "$FIXTURES/f2"
printf 'aidw_dir: docs/aidw\n' > "$FIXTURES/f2/aidw.config.yaml"
mkdir -p "$FIXTURES/f2/docs/aidw/agent-configs" "$FIXTURES/f2/docs/aidw/prompts" \
         "$FIXTURES/f2/docs/relocated-tasks"
printf 'schema_version: 1\nmax_revisions: 5\npaths:\n  roadmap_dir: docs/relocated-tasks\n' \
  > "$FIXTURES/f2/docs/aidw/config.yaml"
printf '# relocated conventions\n' > "$FIXTURES/f2/docs/aidw/conventions.md"
printf '# relocated shadow prompt\n' > "$FIXTURES/f2/docs/aidw/prompts/code-review.md"
cat > "$FIXTURES/f2/docs/relocated-tasks/07 - Fixture Phase.md" <<'EOF'
# Phase 7: Fixture Phase

## Epic C2: Fixture Epic

- [ ] **C2.1. Fixture task in the relocated roadmap** per Design 07..
  - Done when: a fixture task lists.
EOF
# Decoys at the default location: a different config and a different roadmap.
mkdir -p "$FIXTURES/f2/aidw/prompts"
printf 'schema_version: 1\nmax_revisions: 9\n' > "$FIXTURES/f2/aidw/config.yaml"
printf '# decoy shadow prompt\n' > "$FIXTURES/f2/aidw/prompts/code-review.md"
cat > "$FIXTURES/f2/docs/tasks/07 - Decoy Phase.md" <<'EOF'
# Phase 7: Decoy Phase

## Epic D9: Decoy Epic

- [ ] **D9.9. Decoy task at the default location** per Design 07..
  - Done when: this must never list.
EOF
commit "$FIXTURES/f2"

# F3: pointer naming a directory that does not exist (with a decoy config at the default)
new_repo "$FIXTURES/f3"
printf 'aidw_dir: docs/aidw\n' > "$FIXTURES/f3/aidw.config.yaml"
mkdir -p "$FIXTURES/f3/aidw"
printf 'schema_version: 1\n' > "$FIXTURES/f3/aidw/config.yaml"
commit "$FIXTURES/f3"

# F4: malformed pointer (unknown key) plus a decoy conventions file at the default location
new_repo "$FIXTURES/f4"
printf 'aidw_dir: docs/aidw\n' > "$FIXTURES/f4/aidw.config.yaml"
mkdir -p "$FIXTURES/f4/docs/aidw" "$FIXTURES/f4/aidw"
printf 'schema_version: 1\n' > "$FIXTURES/f4/docs/aidw/config.yaml"
mkdir -p "$FIXTURES/f4/docs/aidw/agent-configs"
printf 'unknown: true\n' > "$FIXTURES/f4/aidw.config.yaml"
printf '# decoy conventions\n\n## Gate Commands\n\nDECOY-GATE-COMMAND\n' \
  > "$FIXTURES/f4/aidw/conventions.md"
commit "$FIXTURES/f4"

# F5: F2-shaped but without the pointer-default agent-configs/ directory
new_repo "$FIXTURES/f5"
printf 'aidw_dir: docs/aidw\n' > "$FIXTURES/f5/aidw.config.yaml"
mkdir -p "$FIXTURES/f5/docs/aidw"
printf 'schema_version: 1\n' > "$FIXTURES/f5/docs/aidw/config.yaml"
commit "$FIXTURES/f5"

# F6: no pointer, config at the default location (the `default` provenance case)
new_repo "$FIXTURES/f6"
mkdir -p "$FIXTURES/f6/aidw"
printf 'schema_version: 1\n' > "$FIXTURES/f6/aidw/config.yaml"
commit "$FIXTURES/f6"
```

If you want the fixtures outside `/tmp`, set `FIXTURES` to any scratch directory you own.
Every fixture is a separate git repository because `TargetRepo.resolve` and `aidw doctor`
need one.

---

## 2. Scenarios

### A. The repository's existing tooling

#### A1 — The task-scoped test selection

**Prerequisites.** The toolkit checkout on branch `07-C2.1` (verify with
`git branch --show-current`), `uv` installed and able to run the project environment, no
network access required, no fixture. This is the task-scoped command the build results
record under "Task-specific verification gates".

**Commands or steps.** From the toolkit root:

```bash
uv run --frozen pytest tests/test_paths.py tests/test_target_config.py tests/test_doctor.py \
  tests/test_prompt_resolution.py tests/test_conventions_injection.py \
  tests/test_target_repo_config_doc.py
```

Optionally run the full suite for the same evidence at whole-repo scope:

```bash
uv run --frozen pytest
```

**Expected observable result.** The build results record this selection as
`575 passed in 8.43s` (gate `smoke`, tree `389dd1f8666c`) and the full suite as
`2797 passed in 51.28s` (gate `suite`, cited as `reused` for that same tree and scope rather
than re-run). Both are green: no `FAILED` line, and the selection summarises 575 passed
tests.

**How to tell pass from fail.** Read the summary line and the `FAILED` lines. Pass is exit 0
and a summary with no failing count — the recorded figure is `575 passed` for this selection
and `2797 passed` for the full suite. Any `FAILED` line, a collection error or a traceback is
a fail; a passed count lower than recorded means tests were deselected, not that the change
regressed. Scenario B9 re-checks one of these requirements — the conventions channel under a
malformed pointer — at CLI level.

**Cost, permission or destructive warning.** None. The suite writes only into pytest
temporary directories; `tests/conftest.py` guards the toolkit `runs/` tree against stray
`*-pytest-*` directories. No network, no credentials, no cloud resource.

### B. Custom CLI commands

All B scenarios run `aidw` through `uv run` from the toolkit root and select the fixture with
`--repo`, which is an app-level option that must precede the subcommand
(`aidw --repo <path> doctor`, never `aidw doctor --repo <path>`).

#### B1 — `aidw doctor` renders `pointer` provenance for a relocated convention

**Prerequisites.** Fixture F2 on disk (`$FIXTURES/f2`): `aidw.config.yaml` declaring
`aidw_dir: docs/aidw`, a `docs/aidw/config.yaml` with `schema_version: 1`, an (empty)
`docs/aidw/agent-configs/`, and the read-paths `docs/tasks`, `docs/task-prompts`,
`docs/implementation-results` + `TEMPLATE.md`. No network, no credentials.

**Commands or steps.**

```bash
uv run aidw --repo "$FIXTURES/f2" doctor
```

**Expected observable result.** Exit 0 with no `fail` line. The two target-side lines name
the **relocated** file and the token `pointer`:

```
[  ok  ] target config    /…/f2/docs/aidw/config.yaml (pointer) — schema version 1 (config)
[  ok  ] compat status    /…/f2/docs/aidw/config.yaml (pointer) — toolkit … is compatible
```

The check names in that output are `target config` and `compat status`; the summary line
ends `0 failed` (the total check and warning counts depend on your machine — warnings from
a missing `.mcp.json` or an uncommitted tree are unrelated to this change).

**How to tell pass from fail.** Pass requires all three: no `fail` lines; both details
contain `(pointer)`; and neither detail reports the fixture's own `aidw/config.yaml` — F2
deliberately carries a decoy config there (`max_revisions: 9`) and a decoy at the default
location must never be the file reported. A detail ending in `(default)` here, or a
`FAIL` naming the pointer, is a fail.

**Cost, permission or destructive warning.** None. `doctor` is read-only (one pointer read,
one config read, one existence check per set read-path) and writes nothing.

#### B2 — `default` and `absent` provenance

**Prerequisites.** Fixture F6 (no pointer, `<target>/aidw/config.yaml`) and fixture F1 (no
pointer, no `aidw/` at all).

**Commands or steps.**

```bash
uv run aidw --repo "$FIXTURES/f6" doctor
uv run aidw --repo "$FIXTURES/f1" doctor
```

**Expected observable result.** For F6 both target-side lines name the default location with
the token `default`:

```
[  ok  ] target config    /…/f6/aidw/config.yaml (default) — schema version 1 (config)
[  ok  ] compat status    /…/f6/aidw/config.yaml (default) — toolkit … is compatible
```

For F1 `target config` renders the bare token only — `absent` — and `compat status` renders
`absent — toolkit … is compatible`. Neither line contains a path, because there is
no file to name. Both runs exit 0.

**How to tell pass from fail.** F6: both details contain `(default)` and the default path.
F1: `target config`'s detail is exactly `absent` (not `none (defaults)`, which is the
pre-pointer wording this change replaces) and `compat status`'s detail starts with `absent —`.
Any path in F1's two details, or a `FAIL`, is a fail.

**Cost, permission or destructive warning.** None; read-only.

#### B3 — A bad pointer is a `FAIL` on both target-side lines, never `absent`, never a fallback

**Prerequisites.** Fixture F3 (pointer naming a missing directory, with a decoy
`aidw/config.yaml` at the default location).

**Commands or steps.** Run the first step, then create the second bad-pointer shape
(a directory that exists but holds no `config.yaml`) in a copy of F3:

```bash
uv run aidw --repo "$FIXTURES/f3" doctor; echo "exit=$?"

cp -R "$FIXTURES/f3" "$FIXTURES/f3b"
rm -rf "$FIXTURES/f3b/aidw"
mkdir -p "$FIXTURES/f3b/docs/aidw"
uv run aidw --repo "$FIXTURES/f3b" doctor; echo "exit=$?"
```

**Expected observable result.** In both runs `target config` and `compat status` are `fail`
and their details are **identical**, naming both the pointer file
(`…/aidw.config.yaml`) and the missing path — the directory `…/docs/aidw` for F3, the config
file `…/docs/aidw/config.yaml` for F3b. The word `absent` does not appear on either line.
`doctor` exits 1. The refusal text reads (F3, abbreviated):

```
ERROR: aidw.config.yaml: `aidw_dir: docs/aidw` in `…/aidw.config.yaml` names the aidw
directory …/docs/aidw, which does not exist; create it with its `config.yaml`, or remove
`aidw_dir` from `…/aidw.config.yaml` to use …/aidw — there is no fallback to the default
location (design §17 Z35)
```

**How to tell pass from fail.** Pass requires all of: both lines `fail`; both details equal
(they cannot disagree about which file the verdict was made against); both name the pointer
file **and** the missing path; neither renders `absent`; the process exit status is `1`; and
the F3 decoy config at `<target>/aidw/config.yaml` is not read — if the run silently used it
the two lines would be `ok` with `(default)`, which is exactly the fallback this task forbids.

**Cost, permission or destructive warning.** None; read-only. The `cp -R`/`rm -rf` operate
only inside the scratch `$FIXTURES` tree.

#### B4 — The workflow preflight refuses a bad pointer before anything runs, exit 2

**Prerequisites.** Fixture F3. No roadmap task, task prompt, Pi installation or model
credentials are needed: the config ladder is the first rung of
`aidw/workflows/prompt.py:_phase_preflight`, and it refuses before `validate_paths`, the
roadmap lookup, any run record, branch or worktree — `--dry-run` included.

**Commands or steps.**

```bash
uv run aidw --repo "$FIXTURES/f3" prompt 07 C2 C2.1 --dry-run; echo "exit=$?"
```

**Expected observable result.** The same discovery refusal is printed on **stderr**, stdout
carries no plan, and the process exits `2` (the workflows' config/usage code, distinct from
`aidw doctor`'s `1` and from the inspection commands' `1` below). No run directory is created
under the workspace state root.

**How to tell pass from fail.** Pass is exactly exit status `2` with stderr naming
`aidw.config.yaml` and the missing `docs/aidw` path, and empty stdout. An exit 1 (inspection
command code), a plan printed on stdout, or a refusal deferred until after a run directory
appears means the discovery refusal is not on the workflow path.

**Cost, permission or destructive warning.** Do **not** run this command shape against a
fixture with a *valid* config: without the refusal, `aidw prompt` would proceed to author a
task prompt through a real Pi model, spending model tokens and writing a branch/worktree.
Against F3 it cannot get that far. It creates no run record on the refusal path.

#### B5 — A missing pointer-default `<aidw_dir>/agent-configs/` fails the read-path check

**Prerequisites.** Fixture F5: a `pointer` with `<aidw_dir>/config.yaml` but **no**
`docs/aidw/agent-configs/` directory, and none declared in the config.

**Commands or steps.**

```bash
uv run aidw --repo "$FIXTURES/f5" doctor; echo "exit=$?"
```

**Expected observable result.** `target config` is `fail` and its detail names the field,
the path and the provenance of the default:

```
[ fail ] target config    /…/f5/docs/aidw/config.yaml (pointer)
ERROR: config.yaml: `paths.agent_configs_dir` /…/f5/docs/aidw/agent-configs does not exist (read-path, source: default)
```

`doctor` exits 1.

**How to tell pass from fail.** Pass requires the `fail` line naming
`paths.agent_configs_dir`, the `docs/aidw/agent-configs` path and `source: default` — a
*silent* skip (no issue at all, as happens when a repo has no pointer and the leaf stays
unset) is the fail this scenario discriminates. Creating the empty directory is the remedy:
`mkdir -p "$FIXTURES/f5/docs/aidw/agent-configs"` and re-running must show `target config`
`ok` again.

**Cost, permission or destructive warning.** None; read-only. The `mkdir` above is the
remedy, inside the scratch fixture only.

#### B6 — `aidw config show` reads the relocated config and keeps its own wording

**Prerequisites.** Fixture F2 (relocated config with `max_revisions: 5`; decoy default config
with `max_revisions: 9`). Fixture F3 for the refusal half.

**Commands or steps.**

```bash
uv run aidw --repo "$FIXTURES/f2" config show
uv run aidw --repo "$FIXTURES/f3" config show; echo "exit=$?"
```

**Expected observable result.** For F2 the `config file:` line names the relocated file and
keeps the pre-pointer `(target repo)` wording — this command deliberately does **not** use
doctor's `pointer`/`default`/`absent` tokens — and the resolved leaves come from the
relocated file:

```
config file: /…/f2/docs/aidw/config.yaml (target repo)
max_revisions: 5 (config)
paths.agent_configs_dir: docs/aidw/agent-configs (default)
```

For F3 the pointer refusal is printed on stderr, stdout carries no resolved output, and the
process exits `1`.

**How to tell pass from fail.** F2: `config file:` names `docs/aidw/config.yaml` with
`(target repo)`; `max_revisions` is `5 (config)` — if it reads `9 (config)` the decoy at the
default location was loaded; and `paths.agent_configs_dir` is `docs/aidw/agent-configs
(default)`, the pointer-default leaf. F3: exit `1`, stderr names the pointer file and the
missing path, stdout empty. `echo "exit=$?"` printed *after* the command in the same line
(`;`) reports the command's status; run each command in its own shell line if you prefer.

**Cost, permission or destructive warning.** None; read-only.

#### B7 — `aidw tasks` resolves the roadmap through the relocated config

**Prerequisites.** Fixture F2: the relocated config declares
`paths.roadmap_dir: docs/relocated-tasks`, which holds the task `C2.1`; the default
`docs/tasks` holds the decoy task `D9.9`.

**Commands or steps.**

```bash
uv run aidw --repo "$FIXTURES/f2" tasks; echo "exit=$?"
uv run aidw --repo "$FIXTURES/f3" tasks; echo "exit=$?"
```

**Expected observable result.** F2 lists the relocated roadmap (exit 0) and the output
contains `C2.1` and `Fixture task in the relocated roadmap`. F3 prints the same pointer
refusal as B3/B6 on stderr and exits `1` with no listing.

**How to tell pass from fail.** F2 must show `C2.1` and must **not** show `D9.9` or
`Decoy task at the default location` — the decoy id appearing means the default-location
config supplied `paths.roadmap_dir`. F3 must exit `1` with the refusal on stderr and no task
output; a listing here is a silent fallback.

**Cost, permission or destructive warning.** None; read-only.

#### B8 — `aidw prompts list` / `aidw prompts check` follow the relocated override tree

**Prerequisites.** Fixture F2: `<aidw_dir>/prompts/code-review.md` is a shadow, and
`<target>/aidw/prompts/code-review.md` is a decoy shadow at the default location.

**Commands or steps.**

```bash
uv run aidw --repo "$FIXTURES/f2" prompts list
uv run aidw --repo "$FIXTURES/f2" prompts check; echo "exit=$?"
uv run aidw --repo "$FIXTURES/f3" prompts list; echo "exit=$?"
```

**Expected observable result.** `prompts list` prints a `repo overrides (…)` heading that
names the relocated directory (`/…/f2/docs/aidw/prompts`) and lists
`docs/aidw/prompts/code-review.md (shadows a required prompt)`; the resolved line reads
`code-review -> docs/aidw/prompts/code-review.md (repo)`. `prompts check` reports
`resolved repo prompts: 0 error(s), 0 warning(s)` and exits 0. For F3 both actions print the
malformed pointer's refusal on stderr — `ERROR: aidw.config.yaml: …`, from the same
`pointer_issues` conversion the config commands use — with no `repo overrides` listing and
exit `1`.

**How to tell pass from fail.** The reported override label must be the relocated
`docs/aidw/prompts/…` and the listed override path must live under `docs/aidw/prompts`, not
under the fixture's `aidw/prompts`. Seeing `aidw/prompts` (the pre-pointer literal) means the
override tree was not relocated. For F3, pass is exit `1`, the refusal on stderr naming
`aidw.config.yaml`, and empty stdout; a `repo overrides` listing here means the command
reported the legacy `<target>/aidw/prompts` tree under a bad pointer, which is the fallback
the task forbids.

**Cost, permission or destructive warning.** None; both actions are read-only (they list and
sweep files, they do not write).

#### B9 — The conventions channel degrades to nothing under a bad pointer

**Prerequisites.** Fixture F4: `aidw.config.yaml` containing `unknown: true` (a malformed
pointer) and a decoy `<target>/aidw/conventions.md` carrying the unrecognised gates heading
`## Gate Commands` and the marker `DECOY-GATE-COMMAND`. The build results record this
requirement as passing for the conventions channel: the task-scoped run's `575 passed`
includes
`tests/test_conventions_injection.py::test_a_bad_pointer_does_not_fallback_to_the_default_conventions_file`,
which asserts the channel returns only its `AGENTS.md` source despite that decoy.

**Commands or steps.** Inspect the `gates heading` line of doctor output:

```bash
uv run aidw --repo "$FIXTURES/f4" doctor; echo "exit=$?"
```

To isolate the same requirement at test level:

```bash
uv run --frozen pytest \
  "tests/test_conventions_injection.py::test_a_bad_pointer_does_not_fallback_to_the_default_conventions_file"
```

**Expected observable result.** A malformed pointer resolves no usable aidw directory, so
the conventions channel contributes nothing beyond its root `AGENTS.md` source and the
`gates heading` check reports `ok  every gates-like heading is recognised` with no reference
to `aidw/conventions.md` — the decoy is never read. The isolated pytest command passes
(`1 passed`). The `target config` and `compat status` lines in the same doctor run are
`fail` per B3, because the pointer itself is refused; that is expected and independent of
this check.

**How to tell pass from fail.** The discriminating detail is the `gates heading` line. Pass
means its detail is `every gates-like heading is recognised` and the string
`aidw/conventions.md` does not appear anywhere in it. Fail is a `warn` line of the form
``unrecognised gate heading(s): `aidw/conventions.md`: `## Gate Commands` … ``, which proves
the decoy at the default location was read — exactly the fallback this requirement forbids.
At assertion level the pytest command prints `1 passed` on pass and `1 failed` on fail,
with the decoy line in the assertion diff.

**Cost, permission or destructive warning.** None; doctor is read-only and the single test
writes only to a pytest temporary directory.

### C. Browser UI flows

None. No changed file, build-results row or task-prompt statement names a browser surface,
route, endpoint or screen; this change is configuration discovery in the CLI/library only.

### D. External actions (for example AWS/cloud commands)

None. No changed file, build-results row or task-prompt statement names a cloud provider,
account, role, bucket or other external resource. The build-results "Non-Goals" section
names C2.2, C3.x, C4–C6, C7.1 and C7.2 as out of scope; none of them is exercised here. The
only external process any scenario touches is the local `git` and the local `uv`/`pytest`
toolchain that the repository's own gate already uses.

---

## 3. Teardown

The scenarios create nothing outside the scratch fixture tree and pytest's own temporary
directories. To restore the environment:

1. **Remove the fixtures.** The fixture repos are plain directories under `$FIXTURES`; their
   git metadata lives inside them, so deleting the tree is complete:

   ```bash
   rm -rf "$FIXTURES"
   ```

   Confirm nothing was left behind by checking `ls "$FIXTURES"` fails.

2. **Remove the B5 remedy directory** — if you created
   `$FIXTURES/f5/docs/aidw/agent-configs` to observe the pass state, it goes with the tree
   above; nothing outside `$FIXTURES` was created.

3. **No workspace/run state to delete.** B4's refusal happens before any run record, branch
   or worktree, so no `runs/` entry and no `.aidw/` state directory under a workspace root
   belongs to these scenarios. If you suspect one (for example you ran a command against a
   fixture with a *valid* config), inspect the workspace state root reported by
   `uv run aidw --repo "$FIXTURES/f2" config show`'s `state root:` line **before**
   deleting `$FIXTURES` — it is machine-local run state and never committed. Delete only the
   entry you created; do not remove the shared state root.

4. **Environment variables.** The scenarios set none. If your shell happens to export
   `AIDW_REPO`, unset it for these runs (`unset AIDW_REPO`) so `--repo` is the only target
   selector, or the fixture selection may be overridden by the environment.

5. **Nothing to revert in the repository.** The guide's commands do not modify the toolkit
   checkout; `git status` should show only the pre-existing branch changes
   (`git status --porcelain`) with no new file from this guide other than
   `<implementation_results_dir>/07-C2.1/integration-test-guide.md`.

---

## 4. Could not be exercised in this environment

- **The conventions injection as a rendered prompt (a full workflow run).** The behaviour B9
  probes is observable at doctor/test level, but confirming that `conventions.md` is actually
  injected into the `task-prompt`, `impliment-task`, `test`, `record-implementation-results`
  and `update-traceability` prompts requires running a workflow stage against a real Pi
  model. That needs Pi on `PATH` plus model credentials, and the repository forbids tests
  that invoke a real Pi model (`AGENTS.md`), so no recorded gate covers it. Environment that
  would exercise it: a developer machine with `pi` authenticated, a target repo with a
  pointer, a valid config, a roadmap task and the read-paths, and a real `aidw prompt`/
  `aidw implement` run (which spends model tokens and writes branches/worktrees).
- **A successful `--dry-run` plan's relocated prompt paths.** B4 covers only the refusal
  path. The plan's use of `<aidw_dir>/prompts/` is recorded by
  `tests/test_prompt_resolution.py` (`test_the_runner_plan_resolves_the_relocated_shadow`)
  rather than by a hand-run command, because a plan needs a roadmap task and a task prompt
  in the fixture and would otherwise author through Pi.
- **The workflow-refusal exit code for the other four workflows.** B4 confirms `aidw prompt`
  only. `implement`, `review`, `fix` and `approve-followups` share the same
  `resolve_workflow_config` rung, but running them by hand needs a branch, worktree and PR
  prerequisites this guide does not build; their pointer refusal is covered by the recorded
  tests (`tests/test_target_config.py::test_the_compatibility_refusal_is_only_on_the_workflow_path`
  and the seam pins), not by a hand-run command.
- **The `pointer`/`default`/`absent` rendering on a real-world bare + sibling-worktree
  layout.** All B scenarios use a plain single-checkout fixture. The bare + worktree layout
  is exercised by the recorded tests (`tests/test_doctor.py::test_c21_a_pointer_repo_passes_doctor`)
  but building it by hand is out of scope for this guide; nothing in the change depends on
  the layout beyond `TargetRepo.resolve`.
- **Anything requiring a cloud account, a deployed stack or a paid service.** Not
  applicable: no such surface is named by any changed file, build-results row or task-prompt
  statement.
