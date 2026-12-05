# Integration Test Guide — C6.2: Pin the chain's observable contract: messages, exit codes and dry-run text

**Branch:** `07-C6.2`
**Source of record:** `docs/implementation-results/07-C6.2/build-results.md`
**Task prompt:** `docs/task-prompts/07-C6.2-prompt.md`

## 1. What this guide covers

This is a hand-run procedure for a human to confirm, in their own environment, the change on
branch `07-C6.2`: the chain engine's operator-visible bytes were pinned to
`docs/chain-contract.md` §13 (`aidw/workflows/chain.py`). A `workflow` or `script` step that
exits non-zero now prints one `stopped` row — ``chain `<chain>` stopped: step `<id>`
(`<workflow>`) exited <code>.`` — on **stderr**, at both non-zero call sites, with the step's
code still returned unchanged (§10); and the `on_unmet: end` graceful end now prints its
`unmet_end` line on **stderr** followed by `chain complete.` on **stdout**, and only there —
never as a success banner after a fully succeeded chain. It walks three surfaces: the
repository's own verification gates, the `aidw run` chain CLI (the one-line-per-step rule, the
stop line and its stream, the graceful end, the `on_unmet: fail` refusal, the byte-for-byte
`--dry-run` plan, and the records each leaves on disk), and — flagged in section D — a live
workflow-backed step, which needs a model provider and is therefore not executed here. It
touches no browser UI flow and no cloud-provider command, because no changed file,
build-results row or task-prompt statement names one.

**Nothing in this guide has been executed by the toolkit.** Every expected result is derived
from the changed source, the changed tests, `docs/chain-contract.md` §6/§10/§11/§13, the task
prompt and the recorded build results — not observed while writing this. You run these
commands; the toolkit did not. The build results also record that **no manual CLI invocation
was run** in the recording stage, so this guide is the missing hand-run evidence, not a second
run of a result that already exists.

## 2. Scenarios

Grouped by surface kind. Section C (browser UI) carries no scenario by evidence, not by
omission. Section D carries the one externally-visible path this change reaches and marks it
unverified.

Set these shell variables first. Everything below writes only inside `$WORK` (the scratch
target repo and `AIDW_STATE_DIR`), so the checked-out `07-C6.2` tree is never modified:

```bash
TOOLKIT=$(git -C /path/to/aidt rev-parse --show-toplevel)   # the aidt checkout on branch 07-C6.2
WORK=$(mktemp -d)
TARGET="$WORK/target"                 # a throwaway "target repo" the chains run against
export AIDW_STATE_DIR="$WORK/state"   # aidw/paths.py STATE_DIR_ENV_VAR: keeps chain records out of the tree
mkdir -p "$AIDW_STATE_DIR" "$TARGET/aidw"

git -C "$TARGET" init -q
git -C "$TARGET" -c user.name=guide -c user.email=guide@example.invalid \
  commit -q --allow-empty -m init

cat > "$TARGET/aidw/config.yaml" <<'YAML'
schema_version: 2
chains:
  allgood:
    inputs:
      phase: {type: string}
      task: {type: string}
    steps:
      - id: first
        script:
          run: ["true"]
          cwd: control_worktree
      - id: second
        script:
          run: ["true"]
          cwd: control_worktree
  stopper:
    inputs:
      phase: {type: string}
      task: {type: string}
    steps:
      - id: ok
        script:
          run: ["true"]
          cwd: control_worktree
      - id: boom
        script:
          run: ["sh", "-c", "exit 9"]
          cwd: control_worktree
      - id: never
        script:
          run: ["true"]
          cwd: control_worktree
  graceful:
    inputs:
      phase: {type: string}
      task: {type: string}
      use_fix: {type: bool}
    steps:
      - id: loop
        script:
          run: ["true"]
          cwd: control_worktree
        requires:
          - {token: $input.use_fix, on_unmet: end}
  strict:
    inputs:
      phase: {type: string}
      task: {type: string}
      use_fix: {type: bool}
    steps:
      - id: loop
        script:
          run: ["true"]
          cwd: control_worktree
        requires:
          - {token: $input.use_fix}
  mixed:
    steps:
      - id: author
        workflow: implement
      - id: checkpoint
        gate: merge-check
      - id: setup
        script:
          run: ["true"]
          cwd: control_worktree
YAML

# Reset between independent scenarios: drops only the scratch run state.
reset_records() {
  rm -rf "$AIDW_STATE_DIR"
  mkdir -p "$AIDW_STATE_DIR"
}

# One block per chain record: id, chain, branch, then id/status/exit_code per step row.
records() {
  python3 - "$AIDW_STATE_DIR" <<'PY'
import glob, json, os, sys
paths = sorted(glob.glob(os.path.join(sys.argv[1], "*", "chains", "*", "chain.json")))
if not paths:
    print("(no chain records)")
for path in paths:
    data = json.load(open(path, encoding="utf-8"))
    print(data["chain_run_id"], data["chain"], data["branch"])
    for row in data["steps"]:
        print("  ", row["id"], row["status"], row["exit_code"])
PY
}

cd "$TOOLKIT"
```

The config keys above are the contract's own: `schema_version: 2` and `chains:` (§2.2),
`inputs:` with `type: string` / `type: bool` (§4.1), a step declaring exactly one of
`workflow:` / `gate:` / `script:` (§3.2), a `script:` mapping with `run:` and `cwd:
control_worktree` (§3.3), a `requires:` entry of `{token, on_unmet}` (§6), and the free-form
checkpoint name `gate: merge-check` (§7.1 — a `gate` step's value is the chain's own checkpoint
name, not one of the four workflow gates). `--repo "$TARGET"` is the app-level target selector
(`aidw --repo <path> <command> ...`); it must come **before** the subcommand. `--set k=v` is the
only input channel (§4.1/§11). The `python3` block only reads the recorded `chain.json`; it is
not a toolkit command.

### A. Repo tooling — the branch's gates and its own test suites

#### S1 — the branch's verification gates

1. **Prerequisites.** The `07-C6.2` checkout, `uv` on `PATH`, and network access for the frozen
   sync if the environment is not already synced. No model, no credentials, no cloud account.
2. **Command(s) or steps.** Exactly the repo's gates from the root `AGENTS.md`, plus the
   whitespace check the build results record:
   ```bash
   cd "$TOOLKIT"
   uv sync --frozen
   uv run --frozen pytest
   uv run --frozen aidw doctor
   uv run --frozen aidw agents validate --strict
   uv run --frozen aidw prompts check
   git diff --check
   ```
3. **Expected observable result.** The build results record, for tree `8da477eddbfd`:
   `uv sync --frozen` → `Checked 19 packages in 1ms`, exit 0; `pytest` → **3319 passed** in
   64.77s (a **reused** gate recorded for this same tree by the `update-traceability` stage,
   cited rather than re-run by the recording stage); `aidw doctor` → `26 checks: 0 failed,
   2 warning(s)`; `agents validate --strict` → `12 agent config(s): 0 error(s), 0
   warning(s)`; `prompts check` → `resolved repo prompts: 0 error(s), 0 warning(s)`;
   `git diff --check` → no output, exit 0. The two `doctor` warnings are the dirty working tree
   and an absent `.mcp.json`, both expected during a run. Your own counts and warning set are
   machine-specific.
4. **How to tell pass from fail.** Pass: every command exits 0, pytest's summary shows no
   failure or error, and `git diff --check` prints nothing. Fail: any non-zero exit, any pytest
   failure/error, a `doctor` FAIL row, or an agent/prompt validation error. A `doctor` WARN
   unrelated to this change (your own Pi/`gh`/MCP state) is not this scenario's failure.
5. **Cost, permission or destructive warning.** None beyond disk and CPU time; the suite spawns
   hundreds of temporary git repositories. Do not edit `pyproject.toml` or `uv.lock` to make it
   pass — a stale lock is a build failure by design.

#### S2 — the contract suite, the re-baselined token suite and the design-doc pins

1. **Prerequisites.** S1 step 1 (synced environment). No credentials, no model.
2. **Command(s) or steps.**
   ```bash
   cd "$TOOLKIT"
   uv run --frozen pytest -v tests/test_chain_contract.py
   uv run --frozen pytest -v tests/test_chain_tokens.py
   uv run --frozen pytest -v tests/test_design_doc.py
   ```
3. **Expected observable result.** The build results record all of these as **passing inside
   the single full-suite invocation** (`3319 passed`), not as separate runs; no per-suite count
   is recorded. `tests/test_chain_contract.py` holds **13 test functions**, a count the build
   results state was made statically. Its rows include the six §10 exit-code rows, the
   byte-for-byte `--dry-run` plan golden, the purity/fail-closed checks, the §13→`MESSAGES`
   drift check, the one-message-point check and the seeded property run (seed `20261220`,
   24 runs). `tests/test_chain_tokens.py` is the re-baselined file (the two `on_unmet: end`
   cases now pin the end line on **stderr** and `chain complete.` as the whole stdout side).
   `tests/test_design_doc.py` is unchanged and green — the `chain complete.`-absent-from-§8.6
   pin and §13's pinned phrases still hold. Expect each command to exit 0 with no `FAILED` or
   `ERROR`.
4. **How to tell pass from fail.** Pass: no `FAILED`/`ERROR`, and each selection collects a
   non-zero number of tests (a green run that collects nothing is not a pass). Fail: any
   failure or error, or a collection count of zero for one of the three files. A
   `test_chain_contract.py` failure naming a stream means the engine and §13 disagree; a
   `test_design_doc.py` failure means the contract text and the implementation have drifted.
5. **Cost, permission or destructive warning.** None. The suite's temporary repositories live
   under the pytest tmp tree; check the toolkit's `runs/` tree afterwards for stray
   `*-pytest-*` directories left by a killed run and remove only those.

### B. Custom CLI — the chain layer's messages, exit codes and `--dry-run` plan

#### S3 — a fully succeeded chain prints one outcome row per step and no `chain complete.`

1. **Prerequisites.** The setup block above (`allgood` declared), `$AIDW_STATE_DIR` exported,
   and `cd "$TOOLKIT"`. Run `reset_records` first.
2. **Command(s) or steps.**
   ```bash
   reset_records
   uv run --frozen aidw --repo "$TARGET" run allgood \
     --set phase=07 --set task=C6.2 > "$WORK/out" 2> "$WORK/err"; echo "exit=$?"
   printf 'STDOUT:\n'; cat "$WORK/out"
   printf 'STDERR:\n'; cat "$WORK/err"
   records
   ```
   `run`, `--repo` and `--set` are confirmed surfaces of `aidw run` (`aidw/cli.py`,
   `docs/chain-contract.md` §11); the redirection is ordinary shell.
3. **Expected observable result.** Exit **0**. `STDOUT` is exactly two rows, one per step and
   in declaration order, with no start line and no banner:
   ```text
   chain:  first  (script)  succeeded
   chain:  second  (script)  succeeded
   ```
   `STDERR` is empty — in particular **no** `chain complete.` (§13's third rule). `records`
   prints one record for chain `allgood` on branch `07-C6.2` with both rows `succeeded` and
   exit code `0`.
4. **How to tell pass from fail.** Pass: exit 0; two stdout lines; stdout contains no
   `chain complete.`; stderr is empty; the record shows both rows `succeeded`. Fail: an extra
   start line per step (the superseded Z66 (1) shape), any `chain complete.`, any stderr line,
   or a row that is not `succeeded`.
5. **Cost, permission or destructive warning.** None: two local `script` steps running `true`,
   no model, no network. It writes only under `$AIDW_STATE_DIR`.

#### S4 — a `script` step exit is passed through with one `stopped` line on stderr

1. **Prerequisites.** S3's setup (`stopper` declared); `reset_records` first.
2. **Command(s) or steps.**
   ```bash
   reset_records
   uv run --frozen aidw --repo "$TARGET" run stopper \
     --set phase=07 --set task=C6.2 > "$WORK/out" 2> "$WORK/err"; echo "exit=$?"
   printf 'STDOUT:\n'; cat "$WORK/out"
   printf 'STDERR:\n'; cat "$WORK/err"
   records
   ```
3. **Expected observable result.** Exit **9**, the script step's own code, returned unchanged
   (§10 row 3). `STDOUT` is only the earlier success row:
   ```text
   chain:  ok  (script)  succeeded
   ```
   `STDERR` is exactly the one stop row, naming the chain, the step, `script` in the workflow
   slot, and the code, with the trailing period:
   ```text
   chain `stopper` stopped: step `boom` (`script`) exited 9.
   ```
   `records` shows `ok` `succeeded` (0), `boom` `failed` (9), `never` `planned` (`None`): the
   later step was never dispatched. The captured `boom.stdout.txt` / `boom.stderr.txt` files
   sit beside `chain.json` and are not operator lines.
4. **How to tell pass from fail.** Pass: exit 9; the stop line is on **stderr** with backticks,
   the chain name and the trailing period; stdout carries no stop line; `never` stays
   `planned`; no traceback. Fail: the old stdout shape (`chain:  boom  (script)  failed (exit
   9)`), a stop line without the chain name or trailing period, a rewritten code, a dispatched
   `never` row, or a traceback.
5. **Cost, permission or destructive warning.** None: local `script` steps only. The failing
   step deliberately exits 9; that is the scenario, not a fault.

#### S5 — `on_unmet: end` prints the end line on stderr, then `chain complete.` on stdout

1. **Prerequisites.** S3's setup (`graceful` declared with `use_fix: {type: bool}`);
   `reset_records` first.
2. **Command(s) or steps.**
   ```bash
   reset_records
   uv run --frozen aidw --repo "$TARGET" run graceful \
     --set phase=07 --set task=C6.2 --set use_fix=false > "$WORK/out" 2> "$WORK/err"; echo "exit=$?"
   printf 'STDOUT:\n'; cat "$WORK/out"
   printf 'STDERR:\n'; cat "$WORK/err"
   records
   ```
   `bool` inputs accept `true`/`false`/`yes`/`no`/`1`/`0` (`docs/chain-contract.md` §4.1), so
   `--set use_fix=false` resolves the declaration's `false` value.
3. **Expected observable result.** Exit **0** (decision I2's graceful end, §10 row 2). `STDOUT`
   is exactly one line:
   ```text
   chain complete.
   ```
   `STDERR` is exactly one line naming the step, the token and the reason, ending in the
   graceful-end clause:
   ```text
   chain `graceful` step `loop`: precondition `$input.use_fix` is unmet — it resolves to `false` (§6: a `bool` token is unmet on `false` as well as absence); there is nothing to do, so the chain ends here (`on_unmet: end`)
   ```
   `records` shows `loop` still `planned` with exit code `None`: the step was never dispatched,
   so no attempt is fabricated.
4. **How to tell pass from fail.** Pass: exit 0; the end line is on **stderr**; the whole stdout
   side is `chain complete.`; the row stays `planned`. Fail: either line on the wrong stream
   (the pre-change shape put the end line on stdout), `chain complete.` missing or repeated, a
   `failed` row, or exit 4.
5. **Cost, permission or destructive warning.** None: the step is never dispatched, runs no
   subprocess and needs no model. Only the state directory is written.

#### S6 — `on_unmet: fail` (the default) is exit 4 with no `chain complete.`

1. **Prerequisites.** S3's setup (`strict` declared with no `on_unmet`, i.e. the default
   `fail`); `reset_records` first.
2. **Command(s) or steps.**
   ```bash
   reset_records
   uv run --frozen aidw --repo "$TARGET" run strict \
     --set phase=07 --set task=C6.2 --set use_fix=false > "$WORK/out" 2> "$WORK/err"; echo "exit=$?"
   printf 'STDOUT:\n'; cat "$WORK/out"
   printf 'STDERR:\n'; cat "$WORK/err"
   records
   ```
3. **Expected observable result.** Exit **4** (§10 row 5). `STDOUT` is **empty** — no
   `chain complete.`, which follows the graceful `end` and nothing else. `STDERR` is exactly
   one line, the same text as S5 without the graceful-end clause:
   ```text
   chain `strict` step `loop`: precondition `$input.use_fix` is unmet — it resolves to `false` (§6: a `bool` token is unmet on `false` as well as absence); nothing was run
   ```
   `records` shows `loop` `planned` with exit code `None`.
4. **How to tell pass from fail.** Pass: exit 4; one stderr line ending `nothing was run`;
   stdout empty; the row `planned`. Fail: exit 0 (the `end` path taken instead), any
   `chain complete.`, any stdout refusal, or a dispatched/`failed` row.
5. **Cost, permission or destructive warning.** None: no dispatch, no model, no network.

#### S7 — `--dry-run` prints the byte-identical three-line plan and writes nothing

1. **Prerequisites.** S3's setup (`mixed` declares one `workflow`, one `gate` and one `script`
   step); `reset_records` first. The workflow step is **planned only** — `--dry-run` spawns and
   prompts nothing (contract §11).
2. **Command(s) or steps.**
   ```bash
   reset_records
   uv run --frozen aidw --repo "$TARGET" run mixed --dry-run > "$WORK/out" 2> "$WORK/err"; echo "exit=$?"
   printf 'STDOUT:\n'; cat "$WORK/out"
   printf 'STDERR:\n'; cat "$WORK/err"
   records
   find "$AIDW_STATE_DIR" -name chain.json
   ```
3. **Expected observable result.** Exit **0**, stderr empty, and stdout exactly three plan
   lines, one per step and in declaration order (the plan row is the only line naming a step's
   id, its type and its workflow — §13 rule 1):
   ```text
   chain:  plan  author  workflow  implement  args: none
   chain:  plan  checkpoint  gate  merge-check  (checkpoint; nothing is prompted)
   chain:  plan  setup  script  run: true  cwd: <TARGET>  env: AIDW_REPO_ROOT=<TARGET>, AIDW_STATE_DIR=<AIDW_STATE_DIR>, AIDW_SCRIPTS_DIR=<toolkit>/scripts, AIDW_RUN_ID=<planned>
   ```
   `<TARGET>` is `$TARGET`, `<AIDW_STATE_DIR>` is the exported `$WORK/state`, and
   `<toolkit>/scripts` is `aidw.paths.ToolkitPaths.scripts_dir` for your checkout. No
   `chain complete.` appears. `records` prints `(no chain records)` and `find` lists no
   `chain.json`: a dry run writes no record.
4. **How to tell pass from fail.** Pass: exit 0; exactly three plan lines; the workflow row
   carries `args:` (here `none`), the gate row says `(checkpoint; nothing is prompted)`, the
   script row carries `run:`, `cwd:` and the four reserved `AIDW_*` names with
   `AIDW_RUN_ID=<planned>`; stderr empty; no record anywhere under the state directory. Fail: a
   4th line, a missing column, a different environment name set, a written `chain.json`, or any
   spawned script (the plan must run neither the workflow nor `true`).
5. **Cost, permission or destructive warning.** None: `--dry-run` spawns nothing, prompts
   nothing and writes no state. Do not add `--set` here — `mixed` declares no inputs, and an
   unknown input is an exit-2 refusal (§4.1), not a plan.

### C. Browser UI flows

No scenario. No changed file, build-results row or task-prompt statement names a route, page or
rendered screen; this change is the chain CLI's stdout/stderr bytes and its exit codes.

### D. External actions (live model runs)

#### S8 — a live `workflow` step's stop line (recorded `unverified`, not executed here)

1. **Prerequisites.** A real target repo with a configured chain whose step is a real
   `workflow:` step, a Pi model provider configured and authenticated for that target, available
   credit, and whatever that workflow's own preflight requires. The scratch target in this guide
   satisfies none of them. The build results record the workflow-stop case only through the
   **fake** workflow in `tests/test_chain_contract.py::test_exit_code_row_3_a_step_exit_is_passed_through_with_a_stop_line_on_stderr`
   (a fake `implement` returning 7) and state that **no manual CLI invocation was run**.
2. **Command(s) or steps.** Using a chain you have declared with a real `workflow:` step (the
   shape is the same `workflow: implement` / `workflow: review` entry S7 plans), in an
   environment meeting step 1:
   ```bash
   uv run --frozen aidw --repo <a real target repo> run <chain> --set <input>=<value>
   ```
   **Unconfirmed:** the exact workflow, its required `args:` and inputs, the exit code it
   returns under your environment, and every precondition it enforces before dispatch. None of
   those is established by this branch's changed files or by the build results. The chain-layer
   row itself (`stopped`, its streams, the passthrough) **is** confirmed by the changed source
   and the recorded fake-workflow test.
3. **Expected observable result.** **No live output is recorded**, so none is an expectation.
   If the workflow exits non-zero, the chain-layer expectation is one line on stderr of the
   form ``chain `<chain>` stopped: step `<id>` (`<workflow>`) exited <code>.`` and the chain's
   own exit equal to `<code>`; stdout keeps only the earlier `chain:  <id>  (<workflow>)
   succeeded` rows. Whether the workflow itself does that is outside this task.
4. **How to tell pass from fail.** The chain-layer check is structural: the step's non-zero
   exit appears unchanged as the chain's exit, the stop line is on **stderr** with the chain
   name, the step id, the workflow name and the trailing period, and stdout carries no stop
   line. Do **not** report a pass for the workflow's own behaviour from this scenario — the
   build results record no live outcome and keep the hand-run pair unverified.
5. **Cost, permission or destructive warning.** **This scenario can spend money** (model
   tokens) and needs provider credentials and possibly GitHub access; it writes run state under
   the state root and whatever the workflow writes in the target repo. Never point it at a
   working tree you care about. If you only want the chain-layer bytes, use S4 (script) and S7
   (plan) instead — they exercise the same `stopped` row and plan text with no spend.

No cloud-provider command, bucket, role, ARN or other external endpoint appears in any changed
file, build-results row or task-prompt statement, so none is offered here.

## 3. Teardown

- Reset and remove the throwaway tree (scratch repo, chain records, captured stdout/stderr):
  ```bash
  cd "$TOOLKIT"
  unset AIDW_STATE_DIR        # or restore its previous value
  rm -rf "$WORK"              # target repo, state dir, all records, $WORK/out and $WORK/err
  ```
- If you exported anything else for these steps, unset it. `--repo` was used everywhere, so no
  `AIDW_REPO` needs unsetting unless you set one.
- If you ran S1/S2 against the toolkit and it has a `runs/` tree, check it for stray
  `*-pytest-*` directories left by a killed suite and remove only those
  (`find "$TOOLKIT/runs" -maxdepth 1 -name '*-pytest-*' 2>/dev/null`); the fixtures normally
  clean up after themselves.
- Confirm the real checkout is untouched: `git -C "$TOOLKIT" status --short` shows nothing you
  did not already have. No scenario above wrote into `$TOOLKIT` — every write was inside
  `$WORK` or `$AIDW_STATE_DIR`.
- No scenario in sections A–C deploys a resource, opens a cloud account or leaves background
  work running, so there is nothing else to stop or revert. S8, if you chose to run it, wrote
  run state and target-repo files in your own environment; clean those in that environment.

## 4. Could not be exercised in this environment

- **A live workflow-backed stop row — `unverified`.** The build results record the `stopped`
  row for a `workflow` step only through a fake workflow returning 7 in
  `tests/test_chain_contract.py`, and explicitly state that no manual CLI invocation was run.
  This guide's S8 is a checklist for an environment with a provider-authenticated target repo,
  credit and the workflow's own preconditions; it is not a covered scenario, and S8 must not be
  reported as a pass.
- **The manual end-to-end pairs the task prompt asks for.** The build results say the
  end-to-end pair is "covered by exit-code rows 2 and 3; no manual CLI invocation was run in
  this stage". S4 (stop line on stderr, code passed through) and S5 (end line on stderr then
  `chain complete.` on stdout) are that hand-run evidence; until a human runs them, no outcome
  is recorded, and this guide does not claim one.
- **Lint gate — `n/a`, not run.** The build results record the lint row as **n/a** because this
  repository configures no linter, formatter or type-checker (`AGENTS.md`: pytest is the only
  verification). There is no command to run, so this guide cannot turn it into a pass.
- **Build gate — `n/a`, not run.** The build results record the build row as **n/a** because
  `AGENTS.md` lists no build step. No build command was invented here either.
- **Per-suite and per-file test counts.** The build results record the full-suite total
  (`3319 passed`) and state that `tests/test_chain_contract.py` holds 13 test functions
  (counted statically). No separate run or per-file count for `tests/test_chain_tokens.py` or
  `tests/test_design_doc.py` is recorded, so S2 expects "no failures" and a non-zero collection,
  not a specific count.
- **The suite number is from a reused gate on tree `8da477eddbfd`.** The build results cite
  `reused: gate 'suite' passed for tree 8da477eddbfd … by stage 'update-traceability'` with the
  four configured write-target directories excluded. If your checkout has moved past that tree
  (for example because a later stage wrote documents), your run is a fresh measurement and may
  differ; it does not contradict the recorded row.
- **`doctor` totals and warnings.** `26 checks: 0 failed, 2 warning(s)` is the build machine's
  state; the warnings are the dirty working tree and the absent `.mcp.json`. Your environment's
  Pi/`gh`/MCP state will change the counts and the warning set.
- **A gate-step denial (exit 3) and a human approval.** Those rows are unchanged by this
  change and no changed file or build-results row names them as a failure; exercising them by
  hand needs an interactive TTY and a human decision. The recorded evidence for them is the
  unit-test rows only (`tests/test_chain_gate_step.py`, and
  `test_exit_code_row_4_a_denied_gate_is_exit_3_with_no_later_step`), not a hand run.
- **A deployed stack, production account or browser** is irrelevant to this change: it is the
  chain CLI's stdout/stderr bytes, its exit codes and a local JSON record, with no deployable
  artefact, service endpoint or page. No scenario above touches one.
