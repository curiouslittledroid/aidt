# Integration-test guide — 07-C5.2: Add the `script` step type

## 1. What this guide covers

This is a **hand-run** procedure for a human to exercise 07-C5.2 on branch `07-C5.2`: a chain
`script` step that `subprocess`-invokes a declared `run:` argv list directly (never a shell),
resolves its **required** `cwd:` from `control_worktree`/`task_worktree`/`pr_worktree`, runs with
an allowlisted child environment, validates artifact **values and names** at load, records the
resolved `artifacts` on the step's `chain.json` row, exposes them to later steps as
`<step>.output.<name>` `path` tokens, propagates a non-zero child exit unchanged, and prints its
argv/cwd/env additions under `--dry-run` without spawning anything.
The procedure walks the repo's own verification tooling, the `aidw run` CLI surface (config
declarations, load-time refusals, a real run, the recorded row and captured streams, `--dry-run`)
and the one external call the change can cost (`gh pr view` for `cwd: pr_worktree`).

**Nothing in this document has been executed by the toolkit.** Every command below was chosen by
reading the changed files (`aidw/workflows/chain.py`, `aidw/chain_registry.py`, `aidw/state.py`,
`aidw/paths.py`, `docs/schema/aidw-config.schema.json`, the four re-baselined suites and
`tests/test_chain_script_step.py`), the task prompt at `docs/task-prompts/07-C5.2-prompt.md`
(including its three settled Owner decisions), `docs/chain-contract.md` §3.3/§5.2–5.3/§8/§10–§12,
`design.md` §17 Z57/Z58, and the build results beside this file. It is instructions, not a result.

**Evidence note — read before running anything.** `build-results.md` records the verification
gate as **PASSED**: `uv run --frozen pytest` reported `3140 passed in 58.41s`, but as a **cited**
gate (`reused: gate 'suite' passed for tree db7d090006fd … by stage 'update-traceability'`), not a
fresh run — the same command and `--ignore` scope, recorded with its origin. It also records that
this run supersedes an earlier recording of tree `a7b6137b7f3d`, which failed on
`tests/test_chain_script_step.py::test_loader_rejects_artifact_names_that_cannot_form_atomic_output_tokens`;
`aidw/chain_registry.py` and `design.md` changed afterwards, so that failure no longer reproduces and
the artifact-**name** rule now holds (the build results mark it covered: "the case that failed in the
previous recording and now passes"). Scenario B2 below therefore walks that rule as a refusal, and
no scenario in this guide is expected to fail on the recorded tree.

All toolkit-owned paths are referenced by configuration key. This document, `build-results.md`
and `summary.md` live under `paths.implementation_results_dir`, in the `<branch>/` directory.

### Shared setup (prerequisite for every scenario in section 2)

Run these once, from a checkout of **this** repository (`aidt`) on branch `07-C5.2`, so the code
under test is the branch's tree. No scenario needs a model, a cloud account, a browser or a
deployed stack.

```bash
# 1. The toolkit's own environment (AGENTS.md "Gates").
uv sync --frozen

# 2. A scratch target repo (NOT part of the toolkit checkout) declaring the chains below.
export GUIDE_DIR="$(mktemp -d)"
mkdir -p "$GUIDE_DIR/target/aidw"
git -C "$GUIDE_DIR/target" init -q
cat > "$GUIDE_DIR/target/aidw/config.yaml" <<'YAML'
schema_version: 2
chains:
  artifact-feeds-next:
    steps:
      - id: setup
        script:
          run: ["/bin/sh", "-c", "printf ready > out.log"]
          cwd: control_worktree
          artifacts:
            log: out.log
      - id: consume
        script:
          run: ["/bin/sh", "-c", "true"]
          cwd: control_worktree
        requires:
          - token: setup.output.log
  env-probe:
    steps:
      - id: probe
        script:
          run: ["/usr/bin/env"]
          cwd: control_worktree
          env:
            SCRIPT_MODE: literal
  fails-37:
    steps:
      - id: boom
        script:
          run: ["/bin/sh", "-c", "printf captured-out; printf captured-err >&2; exit 37"]
          cwd: control_worktree
          artifacts:
            log: boom.log
  missing-artifact:
    steps:
      - id: setup
        script:
          run: ["/bin/sh", "-c", "true"]
          cwd: control_worktree
          artifacts:
            log: never.log
      - id: consume
        script:
          run: ["/bin/sh", "-c", "true"]
          cwd: control_worktree
        requires:
          - token: setup.output.log
  plan-only:
    steps:
      - id: plan
        script:
          run: ["codegraph", "init"]
          cwd: control_worktree
          env:
            MODE: plan
  plan-pr:
    steps:
      - id: plan
        script:
          run: ["/bin/sh", "-c", "true"]
          cwd: pr_worktree
  no-worktree:
    steps:
      - id: probe
        script:
          run: ["/bin/sh", "-c", "true"]
          cwd: task_worktree
  launch-missing:
    steps:
      - id: probe
        script:
          run: ["/nonexistent/aidw-guide-probe"]
          cwd: control_worktree
  again:
    steps:
      - id: count
        script:
          run: ["/bin/sh", "-c", "printf x >> runs.txt"]
          cwd: control_worktree
YAML

# 3. Keep every chain record under a directory this guide can inspect and delete, instead of
#    the default `<workspace>/.aidw/state` (AIDW_STATE_DIR is aidw/paths.py's override, read as
#    the PRE-SLUG base: the record lands at $AIDW_STATE_DIR/<repo-slug>/chains/<id>/).
export AIDW_STATE_DIR="$GUIDE_DIR/state"
```

Notes on the config, so nothing is mistaken for invented detail:

- `run:` is an argv list, quoted as a contract requirement (`docs/chain-contract.md` §3.3). The
  executable is written as an **absolute path** (`/bin/sh`, `/usr/bin/env`) because the child
  environment is exactly the four reserved names plus the declared pairs — **`PATH` is not in
  it** (`aidw/workflows/chain.py:_script_env`, `SCRIPT_ENV_RESERVED`). A step may declare
  `PATH: "/usr/bin:/bin"` under `env:` if it wants a bare name; `env:` refuses only the four
  reserved `AIDW_*` names. Whether a bare `run[0]` resolves without a declared `PATH` is
  **unconfirmed** (it depends on how the interpreter searches for the executable with the
  supplied environment), so this guide never relies on it.
- `cwd:` is **required** on every `script` step (Owner decision 1; exit 2 when absent). Every
  chain in this file declares one; scenario B2 adds the deliberately-illegal fixtures in a
  **separate** target repo, because `load_chains` validates the whole `chains:` block and fails
  closed — one bad chain would refuse every run in this file.
- No consumer step here declares `args:`: a `workflow` step is the only place `args:` exists, and
  a real one invokes a model (section 4, item 2). Token wiring is exercised through `requires:`
  on a second `script` step, which resolves the same `step` family.
- Every artifact filename is **unique to the scenario that asserts on it**: `out.log` (B1),
  `boom.log` (B4), `never.log` (B5). The scenarios share `$GUIDE_DIR/target` and may be run in any
  order, so a file a scenario requires to be **absent** must not be a name another scenario writes —
  B4's `boom.log` is declared but created by nothing, and nothing in this guide creates
  `never.log`. Artifact existence is checked at the declared path, which is the same path every
  run, so a leftover file from an earlier run would satisfy a later run's precondition. The only
  thing that clears records is B6's `rm -rf "$AIDW_STATE_DIR"`.

A quick sanity check that the config loads and the chains are listed:

```bash
uv run aidw --repo "$GUIDE_DIR/target" run --list; echo "exit=$?"
```

Exit 0 and one listing entry per chain (`artifact-feeds-next`, `env-probe`, `fails-37`,
`missing-artifact`, `plan-only`, `plan-pr`, `no-worktree`, `launch-missing`, `again`) with its
declared inputs, in declaration order, is the expected result. A non-zero exit here means the
config file itself (schema, version, or a chain rule) is broken, not a script runtime defect.

---

## 2. Scenarios

### 2.1 The repo's existing tooling

#### A1 — The declared verification gates and the C5.2 suites

**Prerequisites.** The toolkit checkout on branch `07-C5.2`; `uv` installed. No target repo, no
credentials.

**Command(s).**

```bash
uv run --frozen pytest
uv run aidw doctor
uv run aidw agents validate --strict
uv run aidw prompts check
git diff --check
```

(`uv sync --frozen` from the shared setup is the sixth gate. `AGENTS.md` declares no lint and no
build gate for this repo; `build-results.md` records both as **unverified** for exactly that
reason, so neither is listed and neither should be invented.)

To re-check only the suites this change touches:

```bash
uv run --frozen pytest tests/test_chain_script_step.py tests/test_chain_registry.py \
  tests/test_chain_workflow.py tests/test_chain_state.py tests/test_target_config.py \
  tests/test_chain_gate_step.py
```

**Expected observable result.** `pytest` ends with one `… passed in …` summary line and exit 0;
`doctor` prints `26 checks: 0 failed, N warning(s)`; `agents validate --strict` prints
`0 error(s), 0 warning(s)`; `prompts check` prints `0 error(s), 0 warning(s)`; `git diff --check`
prints nothing. The build results record the full suite as **`3140 passed in 58.41s`**, but as a
**cited** gate (reused from the `update-traceability` stage of the same run, tree `db7d090006fd`),
not a fresh run — and per-file counts were not recorded, because obtaining them would have meant
re-running a subset. Your hand run is therefore a fresh observation, not a reproduction of a
recorded per-file number.

Two numbers on that line are **not** fixed by the tree, so read them as observations rather than
targets: the passing **total** (it depends on the checkout — a hand run of this guide's own tree
reported `3144 passed in 66.19s`) and `doctor`'s **warning count `N`** (it is environment-dependent:
the recorded run had 2, and a machine whose `.mcp.json` is absent reports 1, naming `mcp config`).
Neither is a task signal.

**How to tell pass from fail.** Read each command's exit status **and** its own summary line. A
non-zero exit, or any `failed`/`error(s)` count above zero, is a failure. In particular, a failing
`test_loader_rejects_artifact_names_that_cannot_form_atomic_output_tokens` means the artifact-name
rule has regressed (the build results record it covered on tree `db7d090006fd`), and any other
failing test is new information worth reporting. A passing summary whose total or warning count
differs from the recorded `3140` / `2` is not a task failure, but record both numbers.

**Cost, permission or destructive warning.** CPU and roughly a minute of wall clock (the recorded
run took 48.37 s); no network spend, no credentials; the suite creates and removes temporary git
repos and machine-local state (`tests/conftest.py` guards the toolkit `runs/` tree).

### 2.2 Custom CLI commands (`aidw run`)

`aidw run` is the command surface this change touches. `--repo` is the global target selector and
precedes the subcommand; `<chain>` names a configured chain and inputs arrive only through
`--set k=v`. If you run an installed toolkit rather than this checkout, the same arguments apply
to `aidw` instead of `uv run aidw`. Record paths below are
`<state root>/<repo-slug>/chains/<chain-run-id>/chain.json` (`aidw/state.py`), plus that step's
`<step-id>.stdout.txt` and `<step-id>.stderr.txt` beside it.

#### B1 — A `script` step runs argv directly, records its artifact, and a later step resolves it

**Prerequisites.** Shared setup; the `artifact-feeds-next` chain. No credentials, no model: both
steps are `script` steps, and the second one only *requires* the token.

**Command(s).**

```bash
uv run aidw --repo "$GUIDE_DIR/target" run artifact-feeds-next; echo "exit=$?"
cat "$GUIDE_DIR/target/out.log"
RECORD="$(find "$AIDW_STATE_DIR" -name chain.json -exec ls -t {} + | head -1)"; echo "$RECORD"
cat "$RECORD"
```

**Expected observable result.** Exit 0, and two stdout lines in declared order:

```
chain:  setup  (script)  succeeded
chain:  consume  (script)  succeeded
```

The child's working directory was the target repo root (`cwd: control_worktree` = `repo.root`), so
`out.log` exists there holding `ready`. The newest `chain.json` has one `setup` row with
`"status": "succeeded"`, `"exit_code": 0` and
`"artifacts": {"log": "<target-root>/out.log"}` — an **absolute** resolved path (`<cwd>/<relpath>`,
Z57 (a)) — and a `consume` row equally `succeeded`. The `consume` step ran only because
`setup.output.log` resolved to that recorded path and the file exists.

**How to tell pass from fail.** Pass requires **all** of: exit 0, both `(script)  succeeded` lines,
`out.log` containing `ready`, and the row `artifacts` map holding the resolved absolute path rather
than the bare `out.log`. Fail: a non-zero exit, `out.log` absent (the argv never ran), `artifacts`
`null` after the step ran, or a bare relative path in the map (the record must hold the path a
consumer would use).

**Cost, permission or destructive warning.** Writes `out.log` into the scratch target repo and one
machine-local chain record with two captured-stream files under `$AIDW_STATE_DIR`. No network, no
model call, no account.

#### B2 — Load-time refusals: a missing `cwd`, illegal artifact values, unnameable artifact names, an undeclared output key (exit 2)

**Prerequisites.** Shared setup, plus two **separate** scratch target repos: one carrying chains that
must be refused for a `cwd`, value or token reason, and one carrying only the artifact-**name** rule so
its exit code is not masked by the other violations. They are kept out of the main config because
`load_chains` fails the whole `chains:` block closed — one bad chain would refuse every run in
section 2.

```bash
mkdir -p "$GUIDE_DIR/bad-config/aidw"
git -C "$GUIDE_DIR/bad-config" init -q
cat > "$GUIDE_DIR/bad-config/aidw/config.yaml" <<'YAML'
schema_version: 2
chains:
  no-cwd:
    steps:
      - id: probe
        script:
          run: ["/bin/sh", "-c", "true"]
  bad-artifact:
    steps:
      - id: setup
        script:
          run: ["/bin/sh", "-c", "true"]
          cwd: control_worktree
          artifacts:
            log: ../escape.log
  abs-artifact:
    steps:
      - id: setup
        script:
          run: ["/bin/sh", "-c", "true"]
          cwd: control_worktree
          artifacts:
            log: /tmp/aidw-guide.log
  empty-artifact:
    steps:
      - id: setup
        script:
          run: ["/bin/sh", "-c", "true"]
          cwd: control_worktree
          artifacts:
            log: ""
  unknown-key:
    steps:
      - id: setup
        script:
          run: ["/bin/sh", "-c", "true"]
          cwd: control_worktree
          artifacts:
            log: out.log
      - id: consume
        script:
          run: ["/bin/sh", "-c", "true"]
          cwd: control_worktree
        requires:
          - token: setup.output.missing
YAML

# The artifact-NAME rule gets its own repo: the block above already refuses at load for other
# reasons, and its exit code would hide whether the name itself was accepted.
mkdir -p "$GUIDE_DIR/name-config/aidw"
git -C "$GUIDE_DIR/name-config" init -q
cat > "$GUIDE_DIR/name-config/aidw/config.yaml" <<'YAML'
schema_version: 2
chains:
  unnameable-artifact:
    steps:
      - id: setup
        script:
          run: ["/bin/sh", "-c", "true"]
          cwd: control_worktree
          artifacts:
            "has space": out.log
YAML
```

`has space` is one of the three names the suite's
`test_loader_rejects_artifact_names_that_cannot_form_atomic_output_tokens` uses; `"has$marker"` and
`"has<angle>"` are the other two and can be added as further chains in the same file. The allowed
name shape is the schema's `propertyNames` pattern (taken from `docs/schema/aidw-config.schema.json`,
mirrored by `aidw/chain_registry.py:_is_name`): no `$`, `<`, `>`, `|`, `(`, `)`, `{`, `}`, `+`, `*`,
`,`, `"`, `'`, backtick, space or tab. Nothing is dispatched on either path.

**Command(s).**

```bash
uv run aidw --repo "$GUIDE_DIR/bad-config" run no-cwd; echo "exit=$?"
uv run aidw --repo "$GUIDE_DIR/bad-config" run bad-artifact; echo "exit=$?"
uv run aidw --repo "$GUIDE_DIR/bad-config" run abs-artifact; echo "exit=$?"
uv run aidw --repo "$GUIDE_DIR/bad-config" run empty-artifact; echo "exit=$?"
uv run aidw --repo "$GUIDE_DIR/bad-config" run unknown-key; echo "exit=$?"
uv run aidw --repo "$GUIDE_DIR/name-config" run unnameable-artifact; echo "exit=$?"
find "$AIDW_STATE_DIR" -name chain.json 2>/dev/null | wc -l
```

**Expected observable result.** Exit **2** for every command, on stderr, one
`error: <source>: <message>` line per violation (the `format_issues` shape,
`aidw/config.py:Issue.__str__`).

For the five `bad-config` commands, because `load_chains` validates the whole `chains:` block and
returns `(None, issues)` if **any** chain has an issue, each prints the **same full issue set**,
regardless of which chain name it names:

- `chains.no-cwd.steps[0].cwd` — message containing `required` and the three `cwd` names;
- `chains.bad-artifact.steps[0].script.artifacts.log`, `chains.abs-artifact…` and
  `chains.empty-artifact…` — message naming the non-empty, relative, no-`..` rule;
- a `chains.unknown-key.steps[1].requires[0]…` line naming `setup.output.missing` as an **unknown
  artifact** of a `script` step.

For the `name-config` command: exit **2** with
`chains.unnameable-artifact.steps[0].script.artifacts.has space`, naming the artifact **name** that
cannot form an atomic `<step>.output.<name>` token — the rule
`tests/test_chain_script_step.py::test_loader_rejects_artifact_names_that_cannot_form_atomic_output_tokens`
pins, which `build-results.md` records as covered on tree `db7d090006fd`.

The `chain.json` count is unchanged from what B1 left: a load refusal happens before any chain
record exists.

**How to tell pass from fail.** Pass: exit 2 six times, with every dotted source above present in
the stderr lines and no new record. Fail: exit 0 anywhere (a defaulted `cwd`, an escaping artifact, an
unnameable artifact name, or an undeclared token key loading), a traceback, a `chain.json` created, or
a line naming a *different* source. In particular, a message about a missing token *value* instead of
an undeclared *key* means the wrong rule answered.

**Cost, permission or destructive warning.** None: every refusal precedes dispatch, so no process is
spawned and nothing is written.

#### B3 — The child environment is exactly the four reserved names (with their settled values) plus declared pairs

**Prerequisites.** Shared setup; the `env-probe` chain; the operator's shell exports a sentinel the
child must **not** inherit (`export AIDW_PARENT_SECRET=must-not-leak`). `/usr/bin/env` exists on
this platform (it is an OS binary chosen to print the environment; it is not a toolkit surface).

**Command(s).**

```bash
export AIDW_PARENT_SECRET=must-not-leak
uv run aidw --repo "$GUIDE_DIR/target" run env-probe; echo "exit=$?"
RECORD_DIR="$(dirname "$(find "$AIDW_STATE_DIR" -name chain.json -exec ls -t {} + | head -1)")"
cat "$RECORD_DIR/probe.stdout.txt"
grep -c '^AIDW_PARENT_SECRET=' "$RECORD_DIR/probe.stdout.txt"   # expect 0
basename "$RECORD_DIR"                                          # the chain run id
```

**Expected observable result.** Exit 0 and `chain:  probe  (script)  succeeded`. The captured
`probe.stdout.txt` shows exactly these five names (never more, never fewer):

| Name | Value it must carry (Owner decision 2) |
|---|---|
| `AIDW_REPO_ROOT` | the target repo root — the control worktree (`repo.root`) |
| `AIDW_STATE_DIR` | the **pre-slug base**, i.e. exactly the `AIDW_STATE_DIR` you exported (no repo slug appended) |
| `AIDW_SCRIPTS_DIR` | the toolkit's `prompts/scripts` directory, absolute |
| `AIDW_RUN_ID` | the chain run id — the record directory's own name (`basename "$RECORD_DIR"`) |
| `SCRIPT_MODE` | `literal` (the declared pair) |

`AIDW_PARENT_SECRET` does **not** appear, and no reserved name carries the value you exported for
it. Since `/usr/bin/env` is invoked by absolute path, the missing `PATH` does not matter here.

**How to tell pass from fail.** Pass: `exit=0`; the four `AIDW_*` values match the table above
(check `AIDW_STATE_DIR` against `realpath "$AIDW_STATE_DIR"` on macOS, where `/var` is a symlink);
`SCRIPT_MODE=literal` present; zero `AIDW_PARENT_SECRET` lines. Fail: the sentinel appearing (env
passthrough — the security defect this task closes), any reserved name carrying your exported
value or an empty value, `AIDW_STATE_DIR` ending in the repo slug (the nested-`aidw` double-suffix
defect), or `AIDW_RUN_ID` not equal to the record directory name.

**Cost, permission or destructive warning.** None beyond the record it writes. Unset
`AIDW_PARENT_SECRET` afterwards (section 3).

#### B4 — A non-zero child exit stops the chain with that code, and the row and streams record it

**Prerequisites.** Shared setup; the `fails-37` chain, whose single script step exits 37 without
creating its declared `boom.log` — no chain in this guide creates that file, so the recorded path
names something that does not exist.

**Command(s).**

```bash
uv run aidw --repo "$GUIDE_DIR/target" run fails-37; echo "exit=$?"
RECORD_DIR="$(dirname "$(find "$AIDW_STATE_DIR" -name chain.json -exec ls -t {} + | head -1)")"
cat "$RECORD_DIR/chain.json"
cat "$RECORD_DIR/boom.stdout.txt"; cat "$RECORD_DIR/boom.stderr.txt"
```

**Expected observable result.** Exit **37**, unchanged, with one stdout line
`chain:  boom  (script)  failed (exit 37)`. The `boom` row reads `"status": "failed"`,
`"exit_code": 37`, and `"artifacts": {"log": "<target-root>/boom.log"}` — the map records the
*declared, resolved* path even though the child never created the file; existence is a consumer's
concern (B5). The captured `boom.stdout.txt` reads `captured-out` and `boom.stderr.txt` reads
`captured-err`, both beside `chain.json`. The chain stopped there (no later step exists).

**How to tell pass from fail.** Pass: exit code exactly 37, `failed` status with `exit_code: 37`,
both stream files present with their content, and the resolved artifact path recorded. Fail: exit
0, exit 2/4 (a wrapper code the contract forbids), a row still `running`, missing stream files, or
`artifacts` `null` after a dispatched step.

**Cost, permission or destructive warning.** None beyond the record and the two stream files; the
argv is a `sh -c` you declared, so keep operator-supplied `run:` lists trusted — the toolkit
deliberately runs repo-declared executables without a shell, which is why B3's allowlist matters.

#### B5 — A declared-but-missing artifact is unmet at exit 4, never an empty value

**Prerequisites.** Shared setup; the `missing-artifact` chain, whose `setup` step declares
`artifacts: {log: never.log}` but (`sh -c true`) creates nothing, and whose `consume` step requires
`setup.output.log`. `never.log` is unique to this scenario — no other chain in this guide writes it
— so the premise holds whichever order the scenarios are run in.

**Command(s).**

```bash
rm -f "$GUIDE_DIR/target/never.log"            # the declared path must not exist for this scenario
uv run aidw --repo "$GUIDE_DIR/target" run missing-artifact; echo "exit=$?"
RECORD_DIR="$(dirname "$(find "$AIDW_STATE_DIR" -name chain.json -exec ls -t {} + | head -1)")"
cat "$RECORD_DIR/chain.json"
```

**Expected observable result.** Exit **4**, and one stderr line of the shape
`chain \`missing-artifact\` step \`consume\`: precondition \`setup.output.log\` is unmet — …; nothing was run`
(the reason names the recorded path that does not exist). The `setup` row is `succeeded` with
`"artifacts": {"log": "<target-root>/never.log"}`; the `consume` row is still `"status": "planned"`
with `"exit_code": null`, because it was never dispatched. No empty-string argument exists
anywhere.

**How to tell pass from fail.** Pass: exit 4, the unmet line naming `setup.output.log`, and a
`planned` consumer row. Fail: exit 0 (a missing artifact became a silent empty value — the exact
failure §3.3 forbids), a `running`/`failed` consumer row (it was dispatched), or a traceback.

**Cost, permission or destructive warning.** None: the consumer never runs, and no file is
produced by either step.

#### B6 — `--dry-run` prints argv/cwd/env with `<planned>` and spawns nothing

**Prerequisites.** Shared setup; the `plan-only` and `plan-pr` chains. No `gh` auth is needed: the
`plan-pr` case must not reach the network at all.

**Command(s).**

```bash
rm -rf "$AIDW_STATE_DIR"                       # clean record history; path is the one exported above
uv run aidw --repo "$GUIDE_DIR/target" run plan-only --dry-run; echo "exit=$?"
uv run aidw --repo "$GUIDE_DIR/target" run plan-pr --dry-run; echo "exit=$?"
find "$AIDW_STATE_DIR" -name chain.json 2>/dev/null | wc -l
ls "$GUIDE_DIR/target"                          # a real codegraph run would have left an index here
```

**Expected observable result.** Exit 0 for both, one line each on stdout, in this exact format
(`MESSAGES["script_plan"]`):

```
chain:  plan  plan  script  run: codegraph init  cwd: <target-root>  env: AIDW_REPO_ROOT=<target-root>, AIDW_STATE_DIR=<state base>, AIDW_SCRIPTS_DIR=<toolkit prompts/scripts>, AIDW_RUN_ID=<planned>, MODE=plan
chain:  plan  plan  script  run: /bin/sh -c true  cwd: unknown (dry-run)  env: AIDW_REPO_ROOT=<target-root>, AIDW_STATE_DIR=<state base>, AIDW_SCRIPTS_DIR=<toolkit prompts/scripts>, AIDW_RUN_ID=<planned>
```

Note `AIDW_RUN_ID=<planned>` (`state.PLANNED_RUN_ID = "<planned>"`): a plan mints no id and creates
no directory. The `chain.json` count is `0`, and the target repo gains no index (nothing was
spawned).

**How to tell pass from fail.** Pass: exit 0 twice; the `plan-only` line naming `codegraph`, `init`,
the target root and both `MODE=plan` and `AIDW_RUN_ID=<planned>`; the `plan-pr` line showing
`cwd: unknown (dry-run)`; zero `chain.json`; no new file in the target repo. Fail: a spawned child
(a `codegraph` index, a record, a `gh` call), a resolved path instead of `unknown (dry-run)` for
`pr_worktree`, or an env column missing one of the four reserved names.

The plan line's format is pinned **by this tree** (`MESSAGES["script_plan"]`), not by the contract;
C6.2 owns byte-pinning later, so treat a formatting change that preserves the fields as a note, not
a task failure.

**Cost, permission or destructive warning.** None: a plan spawns nothing, writes nothing, and makes
no network call. `rm -rf "$AIDW_STATE_DIR"` removes only records this guide created — confirm the
exported path first.

#### B7 — An unresolvable declared `cwd` is exit 4, no traceback, row stays `planned`

**Prerequisites.** Shared setup; the `no-worktree` chain (`cwd: task_worktree`), run in the scratch
target repo that carries **no** task worktree and no recorded task state, so
`aidw/discovery.py:task_worktree` cannot resolve it.

**Command(s).**

```bash
uv run aidw --repo "$GUIDE_DIR/target" run no-worktree; echo "exit=$?"
RECORD_DIR="$(dirname "$(find "$AIDW_STATE_DIR" -name chain.json -exec ls -t {} + | head -1)")"
cat "$RECORD_DIR/chain.json"
```

**Expected observable result.** Exit **4**, no traceback, and one stderr line of the shape
`chain \`no-worktree\` step \`probe\`: cannot resolve \`cwd: task_worktree\` — <discovery reason>; nothing was run`
(`MESSAGES["script_cwd"]`). The `probe` row is `"status": "planned"` with `"artifacts": null` and
`"exit_code": null`: the step never ran, so no attempt is fabricated.

**How to tell pass from fail.** Pass: exit 4, a readable refusal naming `cwd: task_worktree` and
the discovery reason, and a `planned` row. Fail: a traceback, exit 1, exit 2 (that is a *shape*
error, i.e. the load refused the declaration), a `running`/`failed` row, or a spawned child. If
discovery unexpectedly *does* resolve a task worktree in your environment, this scenario's
premise is void rather than failed — make the scratch repo cleaner instead of changing the config.

**Cost, permission or destructive warning.** None: no subprocess runs for an unresolvable `cwd`.

#### B8 — An unlaunchable program is exit 4 with a `failed` row and the reason captured

**Prerequisites.** Shared setup; the `launch-missing` chain, whose `run[0]` is an absolute path
that does not exist.

**Command(s).**

```bash
uv run aidw --repo "$GUIDE_DIR/target" run launch-missing; echo "exit=$?"
RECORD_DIR="$(dirname "$(find "$AIDW_STATE_DIR" -name chain.json -exec ls -t {} + | head -1)")"
cat "$RECORD_DIR/chain.json"; cat "$RECORD_DIR/probe.stderr.txt"
```

**Expected observable result.** Exit **4**, one stdout line `chain:  probe  (script)  failed (exit 4)`
and one stderr line of the shape
`chain \`launch-missing\` step \`probe\`: cannot start \`/nonexistent/aidw-guide-probe\` in \`<target-root>\` — <OSError text>; no later step was run`
(`MESSAGES["script_launch"]`). The row is `"status": "failed"` with `"exit_code": 4` and
`"artifacts": {}` — an **empty map**, not `null`: the step was dispatched and declares no
`artifacts:`, which is what distinguishes it from B7's never-dispatched `null`. `probe.stderr.txt`
contains the `OSError` text (`no such file or directory`), so the failure is diagnosable after the
fact.

**How to tell pass from fail.** Pass: exit 4, both lines present, `failed` row at exit 4, and the
reason in the captured stderr file. Fail: a traceback (§10's exit set is closed), exit 0, or a row
left `running`.

**Cost, permission or destructive warning.** None: nothing launches, nothing is written except the
record and the empty/reason-bearing stream files.

#### B9 — `script` steps are never memoized: a second run spawns again

**Prerequisites.** Shared setup; the `again` chain, which appends one `x` to `runs.txt` in the
target root per execution.

**Command(s).**

```bash
uv run aidw --repo "$GUIDE_DIR/target" run again; echo "exit=$?"
uv run aidw --repo "$GUIDE_DIR/target" run again; echo "exit=$?"
cat "$GUIDE_DIR/target/runs.txt"
ls -d "$AIDW_STATE_DIR"/*/chains/*-again-chain 2>/dev/null | wc -l   # this chain's records only
```

**Expected observable result.** Exit 0 twice, and `runs.txt` containing `xx`: two appends, so the
child was spawned twice. The second run does not reuse the first run's artifacts as a cache. Note
that `new_run_id` stamps the record id to the **second**
(`<utc-stamp>-again-chain`, `aidw/state.py`), so two runs started within the same second share the
record directory: the `*-again-chain` count above is **1 or 2**, depending on whether the two runs
straddle a second boundary. That count is therefore **not** the discriminating check, and neither
is a plain `find "$AIDW_STATE_DIR" -name chain.json | wc -l` — that total also counts the records
B7 and B8 leave in the same state root. The double append is what discriminates.

**How to tell pass from fail.** Pass: `xx` in `runs.txt` (two executions) and exit 0 both times.
Fail: `x` after two runs (a memoized or skipped second execution), or a second run reusing the
first run's exit status and streams.

**Cost, permission or destructive warning.** Adds `runs.txt` to the scratch target repo and one or
two machine-local records (same-second runs share a run id). Nothing outside `$GUIDE_DIR`.

### 2.3 Browser UI flows

**No scenario.** No changed file, build-results row or task-prompt statement names a browser
surface: the change is chain-engine, config-validation and CLI only. Adding one would invent a
surface.

### 2.4 External actions (GitHub via `gh`, no cloud provider)

The change's only external call is `aidw/discovery.py:pr_worktree`'s single `gh pr view` when a
`script` step declares `cwd: pr_worktree` (`docs/chain-contract.md` §3.3/§5.4, Z58). No AWS or
other cloud command appears in any changed file, build-results row or prompt statement, so no
cloud scenario belongs here.

#### C1 — `cwd: pr_worktree` costs exactly one `gh pr view` and runs in the PR worktree

**Prerequisites.** Shared setup **plus**: `gh` installed and authenticated for a repository you
control (`gh auth status`), and a target workspace (call it `$WORKSPACE`; this is **not** the scratch
`$GUIDE_DIR/target`, which has no PR) in the layout AIDW requires — a **bare repo with worktrees**.
A plain clone with worktrees hanging off it is refused before anything runs ("the workspace root
… is itself a registered worktree of this repository … `EXTRACTION.md` §3.2 rejected layout"), so
build it this way instead of cloning into `$TARGET` directly:

```bash
WORKSPACE="$(mktemp -d)"
git clone --bare /path/to/your/bare.git "$WORKSPACE/bare.git"
git -C "$WORKSPACE/bare.git" remote set-url origin https://github.com/<owner>/<repo>.git
git -C "$WORKSPACE/bare.git" worktree add "$WORKSPACE/main" main          # the control worktree
git -C "$WORKSPACE/bare.git" worktree add "$WORKSPACE/pr-head" <pr-head-branch>
export TARGET="$WORKSPACE/main"
```

`pr_worktree` returns an **existing** worktree; it never creates one, so `$WORKSPACE/pr-head` must
be present before the run, and it must be a worktree of the same repository `gh` resolves from
`$TARGET` (the `origin` URL is what makes the PR readable). Read-only GitHub permission suffices.

The PR number comes from recorded run **state**, never `gh` (`aidw/discovery.py:find_pr_number`):
the state root must hold an `implement` run whose `state.json` records
`{"git": {"branch": "<pr-head-branch>"}, "pr": {"number": <n>}}`. If that state is not the
workspace's own `.aidw/state`, point `AIDW_STATE_DIR` at the **pre-slug** base that holds it —
`aidw/paths.py` appends the repo slug:

```bash
export AIDW_STATE_DIR=/path/to/.aidw/state
```

The chain must also declare the reserved `phase`/`task` `string` inputs. A PR-derived built-in
derives its branch from `repo.branch_pattern` formatted out of them (`docs/chain-contract.md`
§4.1/§5.4), so a chain that declares neither exits 4 at `branch_name` **before any `gh` call** —
the same refusal B7 shows, with an empty shim log as the tell. The supplied values must format to
the PR's head branch: with the default `repo.branch_pattern` of `{phase}-{task}`, a PR on branch
`07-C5.2` takes `--set phase=07 --set task=C5.2`. Add to `$TARGET/aidw/config.yaml`:

```yaml
chains:
  pr-probe:
    inputs:
      phase:
        type: string
      task:
        type: string
    steps:
      - id: probe
        script:
          run: ["/bin/sh", "-c", "pwd > where.txt"]
          cwd: pr_worktree
          artifacts:
            where: where.txt
```

The `artifacts` value is what proves the resolved base is the PR worktree rather than the target
root.

**Command(s).**

```bash
gh auth status

# Make the "exactly one gh pr view" claim observable: shim gh and log each invocation.
mkdir -p "$WORKSPACE/bin"
printf '#!/bin/sh\necho "gh $*" >> "%s/gh-calls.log"\nexec %s "$@"\n' \
  "$WORKSPACE" "$(command -v gh)" > "$WORKSPACE/bin/gh"
chmod +x "$WORKSPACE/bin/gh"
export PATH="$WORKSPACE/bin:$PATH"
: > "$WORKSPACE/gh-calls.log"

uv run aidw --repo "$TARGET" run pr-probe --set phase=07 --set task=C5.2; echo "exit=$?"
wc -l < "$WORKSPACE/gh-calls.log"           # must be 1
RECORD_DIR="$(dirname "$(find "$AIDW_STATE_DIR" -name chain.json -exec ls -t {} + | head -1)")"
cat "$RECORD_DIR/probe.stdout.txt" 2>/dev/null; cat "$RECORD_DIR/probe.stderr.txt" 2>/dev/null
cat "$RECORD_DIR/chain.json"
```

**Expected observable result.** Exit 0 for the readable-PR case, `chain:  probe  (script)  succeeded`,
and a `probe` row whose `"artifacts"` is `{"where": "<pr-worktree>/where.txt"}` — resolved under the
PR worktree, never the target root — with the file's content being the directory `pwd` reported
inside that worktree. Exactly one `gh pr view` is attributable to the step — the shim log holds
exactly one line on the success path **and** on the failure path, because there is no second
lookup at consume time: `<step>.output.<name>` reads the recorded map (Z58). When `gh` fails, the PR
has no head branch, or no local worktree exists for it, the expected outcome is the **failure**
path: exit **4** with a `MESSAGES["script_cwd"]` refusal naming `cwd: pr_worktree` and the
discovery reason, and the row left `planned`.

**How to tell pass from fail.** Pass: exit 0 with the child's output/artifacts based in the PR
worktree, or exit 4 with the refusal line on the known-missing-worktree path; the shim log holding
**one** `gh pr view` line per run, never two. Fail: a second `gh pr view` for one step (consume-time
recompute), a traceback,
execution in the target root instead of the PR worktree, or exit 4 when the worktree plainly
exists.

**Cost, permission or destructive warning.** One read-only GitHub API call per run against your own
token; no branch, PR or worktree creation or deletion. It **does** write `where.txt` inside the
pre-existing PR worktree (the step's `cwd`), so the worktree is dirty until teardown removes it — and
do **not** delete the worktree itself, which this scenario never created.

---

## 3. Teardown

The scenarios create no cloud resource, deployment, branch, PR or committed fixture. They create the
scratch target repo and the `$GUIDE_DIR/bad-config` and `$GUIDE_DIR/name-config` repos (the
`out.log`, `runs.txt` and the `aidw/config.yaml` files this guide wrote), C1's `$WORKSPACE` bare
repo with its two worktrees, shim `gh` and `gh-calls.log`, chain records with captured stream
files, and one exported sentinel.

```bash
# Inspect before removing (read-only).
find "$AIDW_STATE_DIR" -maxdepth 4 -print 2>/dev/null
git -C "$GUIDE_DIR/target" status --short
cat "$GUIDE_DIR/target/runs.txt" 2>/dev/null

# Remove the scratch repo and every record this guide wrote, then drop the overrides.
unset AIDW_STATE_DIR
unset AIDW_PARENT_SECRET
unset TARGET          # only if scenario C1 set it
rm -rf "$WORKSPACE"   # only if scenario C1 created it
unset WORKSPACE
rm -rf "$GUIDE_DIR"
unset GUIDE_DIR
```

Notes:

- `AIDW_STATE_DIR` pointed at `$GUIDE_DIR/state`, so `rm -rf "$GUIDE_DIR"` removes every record.
  If you redirected it elsewhere, delete only that state root's `chains/` subtree for the scratch
  repo's slug.
- C1's `$WORKSPACE` is created by the guide, so `rm -rf "$WORKSPACE"` takes its `pr-head`
  worktree, its `where.txt` and the shim with it; the bare repo is unregistered with the directory.
  If instead you pointed C1 at a **pre-existing** PR worktree you control, leave that worktree in
  place and remove only the `where.txt` the `pr-probe` chain wrote into it
  (`rm <pr-worktree>/where.txt`), and leave any other change alone.
- C1 may also leave records in a state root outside `$GUIDE_DIR` when you pointed
  `AIDW_STATE_DIR` at your own `.aidw/state`; delete only the `chains/<…>-pr-probe-chain`
  directories those runs created.
- Nothing was committed, pushed or opened; no branch needs deleting. `git status` in the toolkit
  checkout should show only the branch's own changed files and the untracked results documents
  after the run.

---

## 4. Could not be exercised in this environment

1. **A real `workflow` step consuming `<step>.output.<name>` in `args:`.** `args:` exists only on
   `workflow` steps, and running one invokes a real workflow — a Pi model call with your own
   provider credentials, plus whatever that workflow writes to the repository. This guide therefore
   exercises the same `step` resolver through a second `script` step's `requires:` (B5 and B1) and
   leaves the `args:` path to the recorded suite: `build-results.md` marks
   `tests/test_chain_script_step.py::test_artifact_is_recorded_and_passed_as_a_later_workflow` and
   `::test_a_missing_artifact_in_args_is_exit_4_not_a_silent_path` as covered (the handshake is
   proven with a fake `run()` — **no real Pi model**, per the build results) inside a suite run
   recorded as passing. A machine with Pi installed, a model provider key and a throwaway target
   repo would exercise the literal step.
2. **`cwd: task_worktree` against a *real* task worktree.** B7 covers the unresolvable case only;
   the resolvable case needs recorded task state (a task id/phase) and an actual git worktree,
   which the scratch repo does not have. `cwd: pr_worktree` is covered by C1 but needs `gh`
   credentials and a real PR. Everything else in section 2 needs no account or spend.
3. **Whether a bare `run[0]` (e.g. `codegraph`) resolves without a declared `PATH`.** The child
   environment deliberately omits `PATH`, and this guide could not confirm from the tree whether the
   interpreter's executable search consults the parent process's `PATH` in that case. Every
   scenario therefore uses absolute executable paths; a declared `PATH:` pair is the supported
   workaround (only the four reserved `AIDW_*` names are refused). Unconfirmed, not passed.
4. **Behaviour of a real external executable such as `codegraph`.** The plan scenarios print its
   argv but never spawn it; no changed file, build-results row or prompt statement names `codegraph`
   as anything but a display example, so its real behaviour is out of scope here.
5. **`lint` and `build` gates.** `build-results.md` records both **unverified**: this repository
   configures no linter, formatter or type-checker, and `AGENTS.md`'s gate list names no build
   command. A1 lists only the five gates `AGENTS.md` names plus `git diff --check`.
6. **Per-file test counts.** The recorded suite result is a **cited** gate
   (`reused: gate 'suite' passed … 3140 passed in 58.41s`, tree `db7d090006fd`), not a fresh run, so
   no per-file summary exists to compare against; A1's hand run produces its own.
7. **No cloud-provider (e.g. AWS) surface, no deployed stack, no browser flow, no hardware.** Nothing
   in the changed files, the build results or the task prompt names one, so no such scenario exists
   to exercise; inventing one would fabricate a surface.
