# Integration Test Guide — 07-C5.3

This is a hand-run procedure. Nothing in it has been executed by the toolkit while writing
it, and no result below is a new observation: the recorded outcomes are the ones in
`build-results.md` beside this file.

## 1. What this guide covers

This procedure exercises branch `07-C5.3`'s per-step gate policy and protected-gate rule. It
walks the validator and the CLI surface that now refuse an invalid `gates:` value or an
unlicensed protected-gate approval at load, the unchanged `--dry-run` plan path, `aidw
doctor`'s licensed-WARN and unlicensed-FAIL `chains` lines, and the real `aidw run` dispatch
where `approve: approve-followups` prints the `chain:  auto-approving …` line and a licensed
protected approval stays silent at the chain layer. It does not cover a browser UI or a
cloud-provider surface because no file changed by this task touches either.

The changed surfaces this guide traces to are `aidw/chain_registry.py`,
`aidw/workflows/chain.py`, `aidw/doctor.py`, `docs/chain-contract.md` §3.1,
`docs/schema/aidw-config.schema.json`, and the test files named in the build results.

## 2. Scenarios

### Repository tooling

#### T1. Focused regression suite

Traces to `tests/test_chain_gate_policy.py`, `tests/test_chain_registry.py`,
`tests/test_doctor.py`, `tests/test_chain_contract_tables.py` and the build-results
task-specific gate table.

1. **Prerequisites** — a checkout of branch `07-C5.3`; `uv` installed; network access only if
   `uv sync` needs to fetch the frozen lock; no Pi model, GitHub credential or cloud account
   is needed for these tests.
2. **Command(s) or steps** — from the repository root, run:
   ```bash
   uv sync --frozen
   uv run --frozen pytest tests/test_chain_gate_policy.py tests/test_chain_registry.py tests/test_doctor.py tests/test_chain_contract_tables.py
   ```
3. **Expected observable result** — `pytest` exits 0 and reports a green run for all four
   files. The recorded build result for the full suite is `3262 passed in 56.36s`, cited from
   gate `suite` by the build results; this focused selection is a subset of that recorded
   suite, not a substitute result.
4. **How to tell pass from fail** — pass is exit status 0 with no `failed`, `error` or
   `ERROR` summary lines. A non-zero exit, a traceback, or any failed test is a fail; in
   particular a failure in `test_chain_gate_policy.py` means the 4×3 compile matrix,
   deny-beats-approve, fail-closed or transcript contract has regressed.
5. **Cost, permission or destructive warning** — none beyond local CPU time and the frozen
   dependency sync; the tests use temporary repositories and fake workflow dispatch, so they
   do not invoke a Pi model or a GitHub write.

#### T2. `aidw doctor` reports a licensed protected-gate approval as a WARN

Traces to `aidw/doctor.py::_check_chains`, `tests/test_doctor.py`'s re-baselined C3.4 WARN
cases and `docs/chain-contract.md` §7.3.

1. **Prerequisites** — a scratch target repository directory that is a Git repository, with an
   `<target>/aidw/config.yaml` containing `schema_version: 2`, a chain whose `workflow` step
   approves `approve-implementation-pr`, and the top-level lever `allow_unattended_gates:
   true`. Use a throwaway target, not a real project working tree.
2. **Command(s) or steps** — write the scratch config (the same shape the recorded doctor
   tests use):
   ```bash
   export SCRATCH=/tmp/aidw-c53-doctor-licensed
   rm -rf "$SCRATCH"
   mkdir -p "$SCRATCH/aidw"
   git -C "$SCRATCH" init -q
   cat > "$SCRATCH/aidw/config.yaml" <<'YAML'
   schema_version: 2
   chains:
     release:
       steps:
         - id: implement
           workflow: implement
           gates: {approve-implementation-pr: approve}
   allow_unattended_gates: true
   YAML
   uv run --frozen aidw --repo "$SCRATCH" doctor
   ```
3. **Expected observable result** — the `chains` line is a WARN whose detail names the chain
   `release`, the gate `approve-implementation-pr` and the lever `allow_unattended_gates:
   true`; `run_doctor` exits 0. Because the approval is licensed, this is the C3.4 warning,
   not the loader refusal.
4. **How to tell pass from fail** — pass is exit 0 with a `chains` WARN containing all three
   names and no `error: chains.release.steps[0].gates` line. A FAIL on `chains`, a non-zero
   exit, or a detail naming only some of the three is a fail.
5. **Cost, permission or destructive warning** — none. `doctor` is read-only; it reads the
   config and does not run a workflow, use a cloud account or write a chain record.

#### T3. `aidw doctor` reports an unlicensed protected approval and an invalid value as FAILs

Traces to `aidw/doctor.py::_check_chains`, `aidw/chain_registry.py::_parse_gates`,
`tests/test_doctor.py::test_c53_an_unlicensed_protected_gate_approval_fails_the_chains_line`
and `docs/chain-contract.md` §3.1's two new refusal rows.

1. **Prerequisites** — the same scratch target setup as T2, but two separate throwaway configs:
   one without `allow_unattended_gates` while approving `approve-implementation-pr`, and one
   whose `gates` value is outside `approve`/`deny`/`ask` (for example `later`).
2. **Command(s) or steps** — run `doctor` once per config:
   ```bash
   export SCRATCH=/tmp/aidw-c53-doctor-unlicensed
   rm -rf "$SCRATCH"
   mkdir -p "$SCRATCH/aidw"
   git -C "$SCRATCH" init -q
   cat > "$SCRATCH/aidw/config.yaml" <<'YAML'
   schema_version: 2
   chains:
     release:
       steps:
         - id: implement
           workflow: implement
           gates: {approve-implementation-pr: approve}
   YAML
   uv run --frozen aidw --repo "$SCRATCH" doctor

   cat > "$SCRATCH/aidw/config.yaml" <<'YAML'
   schema_version: 2
   chains:
     release:
       steps:
         - id: implement
           workflow: implement
           gates: {approve-followups: later}
   YAML
   uv run --frozen aidw --repo "$SCRATCH" doctor
   ```
3. **Expected observable result** — each run exits non-zero and the `chains` line is a FAIL
   carrying `error: chains.release.steps[0].gates`. The first detail names the protected gate
   `approve-implementation-pr` and the `allow_unattended_gates: true` lever; the second says
   the value must be one of the three policies. The block's own shape stays the loader's
   verdict, so `target config` is not expected to report a second verdict for it.
4. **How to tell pass from fail** — pass is exit 1 with a `chains` FAIL containing the exact
   dotted seat `chains.release.steps[0].gates` and the case-appropriate message fragment
   (the gate plus lever for the first config, “must be one of” for the second). Exit 0, a WARN
   instead of a FAIL, or a missing dotted seat is a fail.
5. **Cost, permission or destructive warning** — none. `doctor` is read-only; no workflow,
   model, cloud account or chain record is involved.

### Custom CLI commands

#### C1. `aidw run` refuses an invalid `gates:` value before creating a chain record

Traces to `aidw/chain_registry.py::_parse_gates`, `tests/test_chain_gate_policy.py::test_an_invalid_gates_value_is_exit_2_with_no_chain_record`
and `docs/chain-contract.md` §3.1/§10.

1. **Prerequisites** — a scratch target repository with a v2 config declaring a single-step
   chain `deliver`; the step's `gates:` value must be an invalid value such as `later`. Set
   `AIDW_STATE_DIR` to a throwaway directory so no real run state is touched.
2. **Command(s) or steps** — write the config and invoke the CLI:
   ```bash
   export SCRATCH=/tmp/aidw-c53-run-invalid
   export AIDW_STATE_DIR=/tmp/aidw-c53-state
   rm -rf "$SCRATCH" "$AIDW_STATE_DIR"
   mkdir -p "$SCRATCH/aidw"
   git -C "$SCRATCH" init -q
   cat > "$SCRATCH/aidw/config.yaml" <<'YAML'
   schema_version: 2
   chains:
     deliver:
       steps:
         - id: implement
           workflow: approve
           gates: {approve-followups: later}
   YAML
   uv run --frozen aidw --repo "$SCRATCH" run deliver
   ```
3. **Expected observable result** — exit status 2, and stderr contains `error:
   chains.deliver.steps[0].gates` with a message saying the value must be one of the three
   policies. No chain record directory is created under the state root; for this scratch
   target with no `origin` remote, the state root is
   `$AIDW_STATE_DIR/aidw-c53-run-invalid` and no `chains/` directory should appear there.
4. **How to tell pass from fail** — pass is exit 2, the dotted seat, and no chain record. Exit
   0, a chain record, or an error on a different seat is a fail. A record directory created
   here would mean the refusal happened after the record write, which §10 forbids.
5. **Cost, permission or destructive warning** — none. The refusal happens at load, before any
   workflow dispatch, Pi model call, GitHub call or chain record write. Removing the scratch
   directories is still expected in teardown.

#### C2. `aidw run` refuses an unlicensed protected-gate approval before creating a chain record

Traces to `aidw/chain_registry.py::_parse_gates` and `load_chains`,
`tests/test_chain_gate_policy.py::test_an_unlicensed_protected_approval_is_exit_2_with_no_chain_record`
and `docs/chain-contract.md` §7.3/§10.

1. **Prerequisites** — a scratch target repository with a v2 config declaring a single-step
   chain `deliver` whose step approves `approve-implementation-pr` **without** the top-level
   `allow_unattended_gates: true` lever. Use a throwaway `AIDW_STATE_DIR`.
2. **Command(s) or steps** — write the config and invoke the CLI:
   ```bash
   export SCRATCH=/tmp/aidw-c53-run-unlicensed
   export AIDW_STATE_DIR=/tmp/aidw-c53-state
   rm -rf "$SCRATCH" "$AIDW_STATE_DIR"
   mkdir -p "$SCRATCH/aidw"
   git -C "$SCRATCH" init -q
   cat > "$SCRATCH/aidw/config.yaml" <<'YAML'
   schema_version: 2
   chains:
     deliver:
       steps:
         - id: implement
           workflow: approve
           gates: {approve-implementation-pr: approve}
   YAML
   uv run --frozen aidw --repo "$SCRATCH" run deliver
   ```
3. **Expected observable result** — exit status 2 and stderr contains `error:
   chains.deliver.steps[0].gates`, the gate name `approve-implementation-pr`, and the lever
   text `allow_unattended_gates: true`. No `chains/` record directory is created under the
   scratch state root.
4. **How to tell pass from fail** — pass is exit 2 with the dotted seat, the gate and the lever
   all named, and no chain record. Exit 0, a WARN-only result, a missing gate or lever, or a
   chain record created is a fail. The latter would mean the protected-gate check ran after
   the engine had already written the record.
5. **Cost, permission or destructive warning** — none. The refusal is at load and no workflow
   runs; the protected gate is exactly the kind of approval that must not be auto-accepted
   without the lever.

#### C3. `aidw run --dry-run` still prints only the plan and compiles nothing

Traces to `aidw/workflows/chain.py`'s dispatch-only `compile_gate_policy` call,
`tests/test_chain_gate_policy.py::test_a_dry_run_prints_the_plan_and_compiles_nothing` and
`docs/chain-contract.md` §11.

1. **Prerequisites** — a scratch target repository with a valid v2 config whose chain has one
   `workflow` step that would compile an approval policy; no chain record is needed.
2. **Command(s) or steps** — write a valid followups-approval config and run the plan:
   ```bash
   export SCRATCH=/tmp/aidw-c53-run-dry
   export AIDW_STATE_DIR=/tmp/aidw-c53-state
   rm -rf "$SCRATCH" "$AIDW_STATE_DIR"
   mkdir -p "$SCRATCH/aidw"
   git -C "$SCRATCH" init -q
   cat > "$SCRATCH/aidw/config.yaml" <<'YAML'
   schema_version: 2
   chains:
     deliver:
       steps:
         - id: implement
           workflow: approve
           gates: {approve-followups: approve}
   YAML
   uv run --frozen aidw --repo "$SCRATCH" run deliver --dry-run
   ```
3. **Expected observable result** — exit 0 and a plan line of the form `chain:  plan  implement
   workflow  approve  args: none`. The output contains no `auto-approving` line and no
   `skip_gates` detail, and no `chains/` record directory is created under the scratch state
   root.
4. **How to tell pass from fail** — pass is exit 0, exactly the plan line for the step, no
   auto-approval announcement, and no chain record. Any prompt, any `auto-approving` text, any
   gate-set output, a non-zero exit or a created record is a fail.
5. **Cost, permission or destructive warning** — none. `--dry-run` spawns no workflow,
   resolves no network-only token, prompts for nothing and writes no chain record by contract.

### External actions

#### E1. Real `aidw run` dispatch: followups auto-approval and licensed silence

Traces to `aidw/workflows/chain.py`'s `MESSAGES["auto_approving"]` and
`ANNOUNCED_AUTO_APPROVALS`, `tests/test_chain_gate_policy.py`'s transcript cases, and the task
prompt's end-to-end requirement. This is the only scenario that leaves the load/plan path and
dispatches a real workflow.

1. **Prerequisites** — a throwaway target repository whose config declares a chain with one
   `workflow: approve` step; the real `approve` workflow's own prerequisites must be met
   (a usable Pi model configuration, Git and GitHub access where that workflow needs them, and
   any worktree/PR state it requires). Set `AIDW_STATE_DIR` to a throwaway directory. Do not
   run this against a real project or a live pull request unless you intend the workflow's
   real side effects.
2. **Command(s) or steps** — first the followups case:
   ```bash
   export SCRATCH=/tmp/aidw-c53-run-followups
   export AIDW_STATE_DIR=/tmp/aidw-c53-state
   rm -rf "$SCRATCH" "$AIDW_STATE_DIR"
   mkdir -p "$SCRATCH/aidw"
   git -C "$SCRATCH" init -q
   cat > "$SCRATCH/aidw/config.yaml" <<'YAML'
   schema_version: 2
   chains:
     deliver:
       steps:
         - id: implement
           workflow: approve
           gates: {approve-followups: approve}
   YAML
   uv run --frozen aidw --repo "$SCRATCH" run deliver
   ```
   Then, as a separate scratch run, replace `approve-followups: approve` with
   `approve-implementation-pr: approve` and add the top-level line
   `allow_unattended_gates: true`; run the same `aidw run deliver` command.
3. **Expected observable result** — in the first case, exit 0, the workflow reaches its gate,
   and the chain layer prints exactly one line beginning `chain:  auto-approving`
   followed by the gate and step names (`approve-followups`, `implement`) and containing
   `recorded as --skip-gates approve-followups`. The gate is auto-approved by the workflow's real
   `gates.decide` skip mechanism, and a chain record exists with the step recorded as
   succeeded. In the second (licensed) case, the config loads, the run exits according to the
   real workflow's own result, and the chain layer prints **no** `chain:  auto-approving` line
   for the protected gate; the chain record is the audit trail for any skip.
4. **How to tell pass from fail** — for the followups case, pass is exit 0, the
   `auto-approving` line appears exactly once, its gate is `approve-followups`, and the chain
   record shows the step. A missing line, a second line, a different gate, or a gate that was
   not skipped is a fail. For the licensed case, pass is the absence of any
   `chain:  auto-approving` line for `approve-implementation-pr`; an announced auto-approval
   there is a fail. The licensed case confirms chain-layer silence only; it does not by itself
   prove the workflow owned or acted on that gate, because the `approve` workflow may not own
   `approve-implementation-pr`.
5. **Cost, permission or destructive warning** — this scenario can spend model tokens, need
   Pi and GitHub credentials, and cause the real `approve` workflow to read or write the
   configured repository or PR. Run it only against a throwaway target and a disposable PR.
   It can create local worktrees, run state and chain records, and it may push or comment if
   the workflow does so. Never point it at a live PR you do not want changed; do not merge
   anything. The build results do not record a real-model execution of this scenario — their
   transcript evidence comes from tests with a fake workflow module — so treat any real-model
   side effect as yours to review.

## 3. Teardown

After the scenarios, remove everything they created:

- Delete the scratch targets and the throwaway state directory, for example `rm -rf
  /tmp/aidw-c53-run-invalid /tmp/aidw-c53-run-unlicensed /tmp/aidw-c53-run-dry
  /tmp/aidw-c53-run-followups /tmp/aidw-c53-doctor-licensed
  /tmp/aidw-c53-doctor-unlicensed /tmp/aidw-c53-state`.
- Unset `SCRATCH` and `AIDW_STATE_DIR` in the shell used for the scenarios, or close that
  shell.
- If E1 ran a real workflow, inspect the run state it created (`aidw runs list` and `aidw runs
  show <id>` are the documented read commands) and remove any test branches, worktrees or
  pull requests you created. Do not merge a test PR; close or delete it if it was disposable.
- No cloud-provider resource is created by this guide, so there is no cloud teardown. No
  browser session or deployed stack is involved.

## 4. Could not be exercised in this environment

- **Real Pi-model execution and real GitHub side effects of `aidw run`.** The build results
  record the followups transcript and the licensed-silence case through tests that replace the
  workflow module with a fake, and they record no real-model `aidw run`. Exercising E1 for real
  needs Pi model access, a configured model, Git/GitHub credentials where the `approve` workflow
  needs them, and a disposable PR or worktree; it can spend tokens and write to GitHub. That
  environment is a developer machine or CI runner with those credentials, not the environment
  in which this guide was written.
- **Browser UI flows.** No changed file, build-results row or task-prompt statement points at a
  browser-rendered surface, so there is no browser scenario to run.
- **Cloud-provider actions (for example AWS).** No changed file, build-results row or
  task-prompt statement points at a cloud account, provider command or deployed resource, so
  there is no AWS or other cloud scenario to run and no cloud teardown obligation.
- **Lint and Build gate rows.** The build results record both as `unverified`: lint because this
  repository configures no linter, formatter or type-checker and `AGENTS.md` says pytest is the
  only verification, and build because the repository's gate list names no build command. This
  guide therefore carries no lint or build scenario and does not claim either passed.
