# Integration Test Guide — C3.4: Validate chains in `aidw doctor` and warn on unattended gates

**Branch:** `07-C3.4`
**Source of truth for what was built:** `docs/implementation-results/07-C3.4/build-results.md`
**Changes exercised:** `aidw/target_config.py`, `aidw/chain_registry.py`, `aidw/doctor.py`,
`docs/schema/aidw-config.schema.json`, `docs/target-repo-config.md` (and their four test
modules).

This is a **hand-run procedure**. Nothing in this document has been executed by the toolkit
while writing it: every command below is written for a human to run in their own environment,
with their own checkout, and every expected result is stated as an expectation, not as an
observed outcome.

---

## 1. What this guide covers

This procedure exercises the `07-C3.4` change: `aidw doctor`'s new `chains` check line, which
validates a target repo's declared `chains:` block through the C3.1 loader and emits one WARN
per (chain, protected gate) a step declares `approve` on; the new declared-only
`allow_unattended_gates` top-level config key and its `schema_version: 2` gate; and the shared
`approved_protected_gates` predicate in `aidw/chain_registry.py` that both the doctor warning
and (in a later task) the load-time refusal call. It walks three surface kinds: the repo's
existing tooling (the pytest suite and the toolkit's own Python environment), the `aidw`
command line (`aidw doctor`, `aidw config show`), and it states explicitly why there is no
browser UI or cloud/external-action surface to walk. Every assertion below is keyed to a
build-results row, a changed file or the task prompt
(`paths.task_prompts_dir`/`07-C3.4-prompt.md`).

---

## 2. Scenarios

### 2.0 The shared fixture these scenarios need

The `aidw` commands act on a **target repo** chosen by `--repo` before the subcommand
(`aidw/cli.py` app callback, `--repo > $AIDW_REPO > cwd`). Create a throwaway plain (non-bare)
git repo with a `schema_version: 2` config at the documented default location
`<target>/aidw/config.yaml` (`aidw/target_config.py:CONFIG_FILENAME`):

```bash
mkdir -p /tmp/aidw-c34-target && cd /tmp/aidw-c34-target
git init -b main
mkdir -p aidw
cat > aidw/config.yaml <<'YAML'
schema_version: 2
chains:
  release:
    steps:
      - id: implement
        workflow: implement
        gates: {approve-implementation-pr: approve}
YAML
git add -A && git commit -m "C3.4 integration fixture"
```

Run every `aidw` command from the **toolkit checkout** (this repo) so `uv run` finds the
project environment, and pass the fixture with `--repo`:

```bash
cd <aidt checkout>
uv sync --frozen
uv run --frozen aidw --repo /tmp/aidw-c34-target doctor
```

`aidw doctor` is read-only: it takes one pointer read and one config read and creates no run
state (`aidw/doctor.py:_check_chains` docstring). `--repo` must precede `doctor`; doctor takes
no per-command flag.

Two honest constraints on this fixture:

- The fixture is a single-checkout repo. `aidw doctor` runs many checks besides the two this
  guide asserts (`chains`, `target config`), and some of them depend on your machine (git, `gh`,
  `pi`, `uv`, layout, network). **Read the `chains` and `target config` rows and their statuses
  rather than the aggregate exit code alone**; a pre-existing layout/`gh`/`pi` WARN or FAIL on
  your machine is unrelated to this change.
- The scenario bodies replace the whole `aidw/config.yaml` for each case, as the recorded
  tests do (`tests/test_doctor.py:_write_target_config`). Restore it between scenarios, or copy
  `/tmp/aidw-c34-target` per scenario.

---

### 2.1 The repository's existing tooling

#### Scenario T1 — The task-scoped test modules still pass

1. **Prerequisites.** The toolkit checkout on branch `07-C3.4`; `uv` on `PATH`; no network
   beyond what `uv sync --frozen` already needed. No target repo, cloud account or browser.
2. **Command(s) or steps.**
   ```bash
   cd <aidt checkout>
   uv sync --frozen
   uv run --frozen pytest tests/test_doctor.py tests/test_chain_registry.py \
       tests/test_target_config.py tests/test_target_repo_config_doc.py
   ```
3. **Expected observable result.** A pytest summary with no `failed`/`error` entries, exit
   status `0`. The build results record the same coverage inside the full suite run
   (`3004 passed`, gate `suite`, tree `711177b4a845`) and record the traceability subset
   `130 passed`; this hand run is the four task modules only, so its collected count will be
   smaller and is not expected to equal `3004`.
4. **How to tell pass from fail.** Pass = exit `0` and a summary line with `0 failed` /
   `0 error`. Fail = any non-zero exit, or any `FAILED`/`ERROR` line naming a test in these
   four modules. A failure in an unrelated module would not appear here at all — this run
   covers only the four task modules.
5. **Cost, permission or destructive warning.** `none` — read-only test execution; tests use
   temporary repos under the system temp directory (`tests/conftest.py` guards the toolkit's
   `runs/` tree).

#### Scenario T2 — The shared protected-gate predicate, from the toolkit environment

1. **Prerequisites.** `uv sync --frozen` completed in the toolkit checkout (Scenario T1's
   first step). No target repo needed.
2. **Command(s) or steps.**
   ```bash
   cd <aidt checkout>
   uv run --frozen python -c \
     "from aidw.chain_registry import PROTECTED_GATE_NAMES, approved_protected_gates as a; \
      print(PROTECTED_GATE_NAMES); \
      print(a({'approve-fix-pr': 'approve', 'approve-implementation-pr': 'approve'})); \
      print(a({'approve-followups': 'approve'})); \
      print(a({'approve-task-prompt': 'deny'}))"
   ```
   (`PROTECTED_GATE_NAMES` and `approved_protected_gates` are the two new public names in
   `aidw/chain_registry.py`; the call shape is `gates: {<name>: approve|deny|ask}`, contract
   §7.2.)
3. **Expected observable result.**
   - `('approve-task-prompt', 'approve-implementation-pr', 'approve-fix-pr')` — the three
     protected gates, `GATE_NAMES` order, `approve-followups` excluded.
   - `('approve-implementation-pr', 'approve-fix-pr')` — both approved gates, in
     `GATE_NAMES` order even though the mapping declared `approve-fix-pr` first.
   - `()` — `approve-followups` is never protected.
   - `()` — `deny` (and `ask`) never count; only the literal `approve` does.
4. **How to tell pass from fail.** Pass = the four lines above, in that order, and exit `0`.
   Fail = `approve-followups` appearing in the first line; `approve-task-prompt` in the second;
   either of the last two non-empty; or a different ordering (proves the predicate is not
   returning `GATE_NAMES` order).
5. **Cost, permission or destructive warning.** `none` — a pure function call; no I/O, no
   config or flag read.

---

### 2.2 Custom CLI/TUI commands

#### Scenario C1 — An invalid `chains:` block FAILs the `chains` line with its dotted path

1. **Prerequisites.** The Scenario 2.0 fixture; replace `aidw/config.yaml` with a v2 config
   whose first step declares two step types (a `workflow:` and a `gate:` key):
   ```yaml
   schema_version: 2
   chains:
     release:
       steps:
         - id: implement
           workflow: implement
           gate: merge-check
   ```
2. **Command(s) or steps.** `uv run --frozen aidw --repo /tmp/aidw-c34-target doctor`
3. **Expected observable result.** A `chains` row rendered as a FAIL
   (`[ fail ] chains`) whose detail contains a line beginning
   `error: chains.release.steps[0].gate: ` followed by the loader's "declares more than one step
   type" message, and a separate `target config` row that stays `[  ok  ]` (the loader carries
   `chains:` verbatim — Z38 — so the block's shape is only this line's job). The `chains` detail
   is rendered through `format_issues`, whose `Issue.__str__` is `<level>: <source>: <message>`
   with the dotted path as the source.
4. **How to tell pass from fail.** Pass = `chains` status `fail`, its detail names
   `chains.release.steps[0].gate`, `target config` status `ok`. Fail = `chains` `ok`/`warn`;
   no dotted path in the detail; or the same violation also reported on `target config`
   (a doubled refusal).
5. **Cost, permission or destructive warning.** `none` — read-only; edits only the throwaway
   fixture file.

#### Scenario C2 — Absent and empty `chains:` are OK and never WARN

1. **Prerequisites.** The Scenario 2.0 fixture. Three config states, tested in turn:
   (a) no `aidw/config.yaml` at all; (b) a file containing exactly `schema_version: 2` and a
   bare `chains:` line; (c) `schema_version: 2` with `chains: {}`.
2. **Command(s) or steps.** For each state, write the file (or remove it) and run
   `uv run --frozen aidw --repo /tmp/aidw-c34-target doctor`.
3. **Expected observable result.** In all three states the `chains` row is
   `[  ok  ] chains  no chains declared`, never a WARN, and the row's detail contains no
   `allow_unattended_gates` mention. (`load_chains` returns `({}, [])` for a `None`/empty
   block.)
4. **How to tell pass from fail.** Pass = `ok` plus the exact detail `no chains declared` in
   all three states. Fail = a `warn`/`fail` status, or a WARN-style detail naming the lever.
   Note state (a) and (b) differ from (c) only in what the loader carried; all three are the
   normal "no chains declared" state.
5. **Cost, permission or destructive warning.** `none`.

#### Scenario C3 — A protected-gate approval WARNS, naming chain, gate and lever, and keeps exit 0

1. **Prerequisites.** The Scenario 2.0 fixture as written (chain `release`, one
   `workflow: implement` step with `gates: {approve-implementation-pr: approve}`).
2. **Command(s) or steps.** `uv run --frozen aidw --repo /tmp/aidw-c34-target doctor`
3. **Expected observable result.** Exactly one `chains` WARN row whose detail is exactly one
   line:
   ```
   chain `release` approves `approve-implementation-pr`: set `allow_unattended_gates: true` repo-wide to accept it (design §17 Z34/Z47, `docs/chain-contract.md` §7.3)
   ```
   and `target config` / `compat status` rows both `ok`. Per `run_doctor`'s contract a WARN does
   not move the exit code, so doctor exits `0` (assuming no unrelated FAIL on your machine —
   check the summary line's `N failed`).
4. **How to tell pass from fail.** Pass = `chains` status `warn`; its detail contains the chain
   name in backticks, the gate name in backticks, and the literal string
   `allow_unattended_gates: true`; detail is a single line; `target config` `ok`. Fail =
   `chains` `fail`, detail missing one of the three names, more than one line, or
   `target config` `fail` (the approval must load clean at this task — C5.3's refusal does not
   exist yet).
5. **Cost, permission or destructive warning.** `none` for the command itself. The warning is
   the point: the declaration widens what a chain may approve unattended. Do not carry the
   fixture config into a real repo. The exit-2 load refusal that will enforce this is **not
   implemented at this branch** (see §4).

#### Scenario C4 — `approve-followups` alone never WARNs

1. **Prerequisites.** The fixture config replaced with a v2 chain whose step declares only
   `gates: {approve-followups: approve}`:
   ```yaml
   schema_version: 2
   chains:
     release:
       steps:
         - id: approve
           workflow: approve
           gates: {approve-followups: approve}
   ```
   (`approve` is the registry key for the `aidw approve-followups` behaviour — contract §3.1.)
2. **Command(s) or steps.** `uv run --frozen aidw --repo /tmp/aidw-c34-target doctor`
3. **Expected observable result.** `chains` row is `[  ok  ]` with detail
   `1 chain(s) valid; no protected gate is approved`, and contains no
   `allow_unattended_gates`. Exit `0`.
4. **How to tell pass from fail.** Pass = `ok` plus that exact detail, no lever mentioned.
   Fail = any `warn`, or a detail naming `approve-followups` as a protected gate (decision I1:
   it is approvable by config unconditionally).
5. **Cost, permission or destructive warning.** `none`.

#### Scenario C5 — One WARN per (chain, gate): two steps one gate vs one step two gates

1. **Prerequisites.** The fixture config, written twice, in turn.
   (a) Two steps in chain `release`, both declaring
   `gates: {approve-implementation-pr: approve}` (for example `workflow: implement` then
   `workflow: fix`, with distinct `id`s). (b) One step declaring
   `gates: {approve-fix-pr: approve, approve-implementation-pr: approve}`.
2. **Command(s) or steps.** For each config run
   `uv run --frozen aidw --repo /tmp/aidw-c34-target doctor`.
3. **Expected observable result.** (a) `chains` status `warn` with **one** WARN line total —
   the gate name appears once. (b) `chains` status `warn` with **two** WARN lines, the first
   naming `approve-implementation-pr` and the second `approve-fix-pr` (that is `GATE_NAMES`
   order: `approve-task-prompt`, `approve-implementation-pr`, `approve-fix-pr`,
   `approve-followups`). Exit `0` in both.
4. **How to tell pass from fail.** Pass = (a) exactly one line and one occurrence of the gate
   name; (b) exactly two lines, in that order. Fail = two identical WARN lines in (a) (the
   per-chain union was not taken) or one line/one gate in (b) (the per-gate fan-out collapsed),
   or reversed order in (b).
5. **Cost, permission or destructive warning.** `none`.

#### Scenario C6 — A bad `aidw.config.yaml` pointer FAILs `chains` with the discovery refusal

1. **Prerequisites.** The fixture, plus a pointer file at `<target>/aidw.config.yaml` naming a
   directory that does not exist, e.g. `aidw_dir: docs/aidw`, while a *decoy* valid config sits
   at the default `<target>/aidw/config.yaml`.
2. **Command(s) or steps.** `uv run --frozen aidw --repo /tmp/aidw-c34-target doctor`
3. **Expected observable result.** The `chains` row is `[ fail ]` and its detail is **identical**
   to the `target config` row's detail (both render the discovery refusal via
   `format_issues`, naming `<target>/aidw.config.yaml` and the missing path). No `ok`/`warn`
   about the decoy config — a config that was never read is never judged.
4. **How to tell pass from fail.** Pass = `chains` `fail`; its detail equals the
   `target config` detail; both name the pointer file and the missing directory. Fail = the
   `chains` row reads the decoy at the default location and reports `ok`/`warn`, or its detail
   differs from `target config`'s.
5. **Cost, permission or destructive warning.** `none`.

#### Scenario C7 — The declared-only key never appears in `aidw config show`

1. **Prerequisites.** The fixture config with the lever declared alongside a valid chain:
   ```yaml
   schema_version: 2
   allow_unattended_gates: true
   chains:
     release:
       steps:
         - id: implement
           workflow: implement
   ```
   plus the same config with the lever absent, for comparison.
2. **Command(s) or steps.**
   ```bash
   cd <aidt checkout>
   uv run --frozen aidw --repo /tmp/aidw-c34-target config show
   uv run --frozen aidw --repo /tmp/aidw-c34-target config show --json
   ```
3. **Expected observable result.** Both the human output (one `<dotted.path>: <value> (<source>)`
   line per **resolved** leaf) and the JSON payload's `config` object contain no
   `allow_unattended_gates` entry, in either variant. The two outputs otherwise agree, and the
   command exits `0`.
4. **How to tell pass from fail.** Pass = `grep -F allow_unattended_gates` over both outputs
   finds nothing, and the resolved-leaf set is identical between the lever-absent and
   lever-declared configs. Fail = the key appears as a leaf (it would then have reached
   `ResolvedConfig`, which the change explicitly prevents), or the command refuses a config
   that declares `allow_unattended_gates: true` at `schema_version: 2`.
5. **Cost, permission or destructive warning.** `none`.

#### Scenario C8 — The `schema_version: 2` gate, the v3 boundary and the wrong-type refusal

1. **Prerequisites.** The fixture, with `aidw/config.yaml` replaced in turn by each of these
   five configs:
   1. `schema_version: 1` plus a `chains:` block;
   2. `schema_version: 1` plus `allow_unattended_gates: true` (no `chains:`);
   3. `schema_version: 2` plus `allow_unattended_gates: true` (the accepted case);
   4. `schema_version: 3` plus `chains:` (a valid block);
   5. `schema_version: 2` plus a wrongly-typed lever — both `allow_unattended_gates: "true"`
      (a string) and a bare `allow_unattended_gates:` line.
2. **Command(s) or steps.** For each config, run the two commands
   `uv run --frozen aidw --repo /tmp/aidw-c34-target doctor` and
   `uv run --frozen aidw --repo /tmp/aidw-c34-target config show`, and record each exit status
   (`echo $?`).
3. **Expected observable result.**
   1. `doctor`: `target config` row `[ fail ]` with a `format_issues` line containing
      `` `chains` requires `schema_version` 2 `` and the declared version; the `chains` row is
      **not** a second version refusal (it reports the block's shape — a WARN if the block
      approves a protected gate, `ok` otherwise). `config show`: no resolved output, the issue
      on stderr, exit `1`.
   2. Same shape, with `` `allow_unattended_gates` requires `schema_version` 2 `` naming that
      key and both versions.
   3. Both commands exit `0`; the config is accepted; `config show` still omits the key
      (Scenario C7).
   4. `doctor`: the failure is on `compat status` (the `check_compatibility` greater-than
      verdict), **not** doubled as a gated-key error on `target config`. `config show` exits
      `0` — the loader does not compare versions (`config show` calls `load_and_resolve`
      without a toolkit version).
   5. `doctor`: `target config` `[ fail ]` carrying one line
      `` `allow_unattended_gates` must be a boolean, got str `` (string case) or
      `` ... must be a boolean, got null `` (bare-key case); the `chains` row still reports its
      own block's shape because the shape check does not re-report loader issues. `config show`:
      stderr line with the same message, exit `1`.
4. **How to tell pass from fail.** Pass = exactly the per-case statuses above, with cases 1–2
   producing **one** version error naming the declared key and both versions (not zero, not
   two), case 3 accepted, case 4 refused only as a compatibility verdict, and case 5 refused
   with `must be a boolean, got` and the observed type. Fail = a missing or doubled version
   error; case 3 refused; case 4 refused twice; case 5 accepted, or refused with a message that
   includes the key path but not `must be a boolean`.
5. **Cost, permission or destructive warning.** `none` — all five configs live only in the
   throwaway fixture; nothing is written outside it.

---

### 2.3 Browser UI flows

**No scenario.** No file in this change touches a browser, a rendered screen, a route or an
HTTP endpoint: the diff is three Python modules, one JSON schema node, one Markdown inventory
document and their tests (see
`docs/implementation-results/07-C3.4/build-results.md` → "Files Changed"). A browser scenario
here would be invented, so none is given.

### 2.4 External actions (cloud providers, GitHub, deployed stacks)

**No scenario.** The change introduces no cloud-provider command, no bucket, role, ARN or
deployed resource, and no new GitHub write: the gate names it reasons about are existing
workflow gate **decision points**, and this task does not execute any chain, workflow or gate
(C4.x/C5.2/C5.3/C6.x are explicit non-goals in the build results). `aidw doctor` — the surface
this guide drives — only reads the local tree; Scenario 2.0's constraint about `gh`/`pi` WARNs
concerns the machine's own tooling, not a call this change adds. Adding a cloud scenario would
require inventing credentials, a bucket and a command that do not exist in the tree.

---

## 3. Teardown

The scenarios create exactly three kinds of local state. Undo all of them; nothing else was
created (no branch, no commit in the toolkit repo, no PR, no deployed resource, no cloud
resource, no spend).

1. **The throwaway target repo** — delete it, including every config variant written into it
   and its git objects:
   ```bash
   rm -rf /tmp/aidw-c34-target
   ```
   It is inside `/tmp` and is not a toolkit worktree, so `git clean`/`git reset` are not needed
   and must not be run in the toolkit checkout.
2. **The environment variable, if you used it instead of `--repo`** —
   `unset AIDW_REPO`. Nothing else set by these scenarios persists; no `$AIDW_STATE_DIR`,
   gate-key or run-state variable was required.
3. **The toolkit checkout** — these scenarios write nothing into the checkout itself (doctor and
   `config show` are read-only, and the pytest run uses temporary repos). `git status` in the
   toolkit checkout should show only the files the branch already had at the start of the
   guide. If `aidw doctor` reported run state under the toolkit's `runs/` tree, that is
   pre-existing machine-local state, never committed.

No fixtures were seeded, no branches were created, and no service was started, so there is
nothing else to stop or revert.

---

## 4. Could not be exercised in this environment

This section is mandatory and is deliberately not empty.

- **C5.3's load-time exit-2 refusal for a protected-gate `approve`.** It is **not implemented
  at this branch** — the build results list it under "Non-Goals (NOT implemented)", and the
  task prompt makes it an explicit non-goal. They also record that at this task such an
  approval loads clean and is only warned about. A scenario asserting exit `2` would therefore
  fail by design; it needs the environment of the C5.3 branch, not this one.
- **`config_hash` stability as an observable by hand.** `config_hash`
  (`aidw/target_config.py`) is internal run state (`aidw/state.py:StateRecord`); no `aidw`
  subcommand prints it. The build results' evidence for it is the recorded passing assertion
  `tests/test_target_config.py::test_declared_flag_never_reaches_the_resolved_config_or_config_hash`,
  not a CLI surface. To observe it directly you would need a completed workflow run's
  `state.json`, which requires a real Pi model call and a GitHub-connected target repo — i.e.
  an environment this guide must not drive.
- **The `lint` verification row.** The build results mark it **unverified**, with the recorded
  reason: this repo configures no linter, formatter or type-checker (`AGENTS.md` "Tests",
  `design.md` §15). This guide carries that row as unverified — there is no command to run and
  no result to reproduce.
- **A fully green `aidw doctor` run.** The scenarios assert the `chains` and `target config`
  rows only. A whole-report pass additionally needs the supported bare-repo-plus-worktrees
  layout (`aidw/layout.py:check_layout`), authenticated `gh` ≥ 2.94.0, Pi ≥ 0.85, git ≥ 2.31
  and a `.mcp.json` where the check expects one (`aidw/doctor.py`), plus network for the
  capability probes. The build results record that on the toolkit checkout itself the two
  standing warnings are a dirty worktree and a missing `.mcp.json`, both pre-existing; those
  belong to a developer machine, not to this change.
- **The full five-gate CI run and gate-keyed reuse.** The build results record the suite,
  doctor, prompts-check, agents-validate and build rows (and that the `suite` gate was *reused*
  from the `update-traceability` stage rather than re-run at the same tree `711177b4a845`).
  Reproducing that reuse depends on the machine-local gate store under the state root; this
  guide therefore verifies behaviour by hand instead of re-deriving gate provenance.
- **Any browser or cloud/deployed-stack flow.** Nothing in this change has such a surface (§2.3,
  §2.4). If a later task wires `allow_unattended_gates` into chain execution (C5.3/C4.x), a
  guide for *that* branch would need a GitHub-connected target repo and Pi credentials; none of
  that is required, or possible, here.
