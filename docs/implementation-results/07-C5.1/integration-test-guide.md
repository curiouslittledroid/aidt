# Integration-test guide — 07-C5.1: Add the `gate` step type

## 1. What this guide covers

This is a **hand-run** procedure for a human to exercise 07-C5.1 on branch `07-C5.1`: the chain
engine in `aidw/workflows/chain.py` now dispatches a configured chain's `gate` step as a human
approval checkpoint, records the Z50 four-key decision on the step's `chain.json` row, stops the
chain at exit 3 on a denial, prints the checkpoint in a `--dry-run` plan without prompting, and
leaves `script` as the only step type refused at exit 2. The procedure walks the repo's own
verification tooling and the `aidw run` command surface (approval, denial, non-interactive
fail-closed, legacy-flag refusal, `script` refusal, `requires:` before the checkpoint, and the
dry-run plan). **Nothing in this document has been executed by the toolkit**: every command was
chosen by reading the changed files, `docs/chain-contract.md` §3.2/§6/§10/§11, the task prompt at
`docs/task-prompts/07-C5.1-prompt.md`, and the build results beside this file
(`build-results.md`). It is instructions, not a result.

Evidence note: `build-results.md` records no `unverified` row. Its deviations records that the
full `pytest` gate was **cited** (`reused`) from an earlier stage of the same run rather than
re-run, and that per-file test counts were not obtained; scenario A1 below is therefore a fresh
hand-run of the same gates, not a reproduction of a recorded number.

All paths are referenced by configuration key where the toolkit owns them. This document and
`build-results.md` live under `paths.implementation_results_dir`, in the `<branch>/` directory.

### Shared setup (prerequisite for every scenario in section 2)

Run these once, from a checkout of **this** repository (`aidt`), so the code under test is the
branch's tree. No scenario uses a cloud account, a browser, a deployed stack or a paid service.

```bash
# 1. The toolkit's own environment (AGENTS.md "Gates").
uv sync --frozen

# 2. A throwaway target repo (not part of the toolkit checkout) that declares chains with
#    `gate` steps. The config shape is docs/chain-contract.md §3/§3.2 (`schema_version: 2`,
#    `chains.<name>.steps[]` with exactly one of `workflow`/`gate`/`script`).
export GUIDE_DIR="$(mktemp -d)"
mkdir -p "$GUIDE_DIR/target/aidw"
git -C "$GUIDE_DIR/target" init -q
cat > "$GUIDE_DIR/target/aidw/config.yaml" <<'YAML'
schema_version: 2
chains:
  gated:
    steps:
      - id: checkpoint
        gate: merge-check
      - id: publish
        gate: publish-check
  unmet-gated:
    inputs:
      signoff:
        type: bool
        default: false
    steps:
      - id: checkpoint
        gate: merge-check
        requires:
          - token: $input.signoff
  scripted:
    steps:
      - id: probe
        script:
          run: ["true"]
YAML

# 3. Keep every chain record under a directory this guide can inspect and delete, instead of
#    the default `<workspace>/.aidw/state` (AIDW_STATE_DIR is aidw/paths.py's override).
export AIDW_STATE_DIR="$GUIDE_DIR/state"

# 4. The checkpoint must be reachable from an interactive terminal (contract §3.2, §11):
#    neither of these may suppress prompting.
unset AIDW_NONINTERACTIVE   # gates.py: "1" forces the non-interactive fail-closed path
unset AIDW_GATE_DEFAULT     # gates.py: "deny" would make Enter deny instead of approve
```

Sanity check that the chains load (exit 0, `gated`, `unmet-gated` and `scripted` listed):

```bash
uv run aidw --repo "$GUIDE_DIR/target" run --list
```

`aidw run` is the command surface this change touches; `--repo` is the global target selector
(README "Target repo root"; `aidw --repo <path> <subcommand>`). If you are running an installed
toolkit instead of this checkout, the same arguments apply to `aidw` in place of `uv run aidw`.

---

## 2. Scenarios

### 2.1 The repo's existing tooling

#### A1 — The five declared verification gates

**Prerequisites.** The toolkit checkout on branch `07-C5.1`; `uv` installed; no target repo
needed (this run is about the toolkit itself). No credentials.

**Command(s).**

```bash
uv run --frozen pytest
uv run aidw doctor
uv run aidw agents validate --strict
uv run aidw prompts check
git diff --check
```

(`uv sync --frozen` from the shared setup is the sixth gate. `AGENTS.md` declares no lint and no
build gate for this repo, so none is listed here and none should be invented.)

**Expected observable result.** `pytest` ends with a single `… passed in …` summary line and
exit 0; `doctor` prints its check summary with `0 failed`; `agents validate --strict` reports
`0 error(s), 0 warning(s)`; `prompts check` reports `0 error(s), 0 warning(s)`; `git diff --check`
prints nothing.

**How to tell pass from fail.** Read the exit status of each command (`echo $?` is 0) **and**
the counts in its own summary line. A non-zero exit, a `failed` count above zero, or a `git
diff --check` line naming a file and line number is a failure. A passing summary line with a
changed warning count is not a failure of this task, but note it: the build results recorded
`doctor` with 2 warnings (dirty working tree, missing `.mcp.json`).

**Cost, permission or destructive warning.** CPU time and ~1 minute of wall clock in the build
results' environment; no network spend, no credentials, no writes outside the checkout and the
machine-local state directories the suite creates and removes (`tests/conftest.py` guards the
toolkit `runs/` tree).

### 2.2 Custom CLI commands (`aidw run`)

#### B1 — `--dry-run` prints the checkpoint, prompts nothing, writes nothing

**Prerequisites.** Shared setup; run from a terminal (a dry run must never need one, but the
check is about the absence of a prompt). No model is invoked.

**Command(s).**

```bash
uv run aidw --repo "$GUIDE_DIR/target" run gated --dry-run; echo "exit=$?"
find "$AIDW_STATE_DIR" -name chain.json 2>/dev/null | wc -l
```

**Expected observable result.** Exit 0; two stdout lines, in declared order:

```
chain:  plan  checkpoint  gate  merge-check  (checkpoint; nothing is prompted)
chain:  plan  publish  gate  publish-check  (checkpoint; nothing is prompted)
```

No `=== Gate:` header, no `Approve gate …` prompt, no `gate:` outcome line; the `chain.json`
count is `0` (a plan publishes no record — `state.planned_chain_run` writes nothing).

**How to tell pass from fail.** Pass requires **all** of: exit 0, both `chain:  plan` lines
present with their gate names on the `gate` rows, zero occurrences of `Approve gate`, and a
`chain.json` count of 0. Any prompt, a missing/`args:`-shaped checkpoint line, or a created
record is a fail. (Before this task `gate` was undispatchable, so this run refused at exit 2
with a message naming `07-C5.1`; seeing that refusal means the old tree is in use.)

**Cost, permission or destructive warning.** None: no prompt, no record, no network, no model
call.

#### B2 — An interactive terminal approval continues the chain

**Prerequisites.** Shared setup; a **real TTY** (not a pipe, not a captured CI shell — `gates.py`
checks `sys.stdin.isatty()`), `AIDW_NONINTERACTIVE` unset, `AIDW_GATE_DEFAULT` unset. A scratch
target repo only; no GitHub, cloud or model credentials.

**Command(s).**

```bash
uv run aidw --repo "$GUIDE_DIR/target" run gated; echo "exit=$?"
```

At the first prompt, press **Enter** (accept the default). At the second prompt (`publish-check`)
press **Enter** again.

**Expected observable result.**

```
=== Gate: merge-check ===
chain gated step checkpoint — checkpoint merge-check
Approve gate 'merge-check'? [Y/n]
gate:   merge-check [human-default]
=== Gate: publish-check ===
chain gated step publish — checkpoint publish-check
Approve gate 'publish-check'? [Y/n]
gate:   publish-check [human-default]
```

Exit 0. The newest chain record (`find "$AIDW_STATE_DIR" -name chain.json`, newest by directory
name — the run id begins with a UTC stamp) shows both rows `"status": "succeeded"`,
`"exit_code": 0`, `"run_id": null`, `"args": null`, non-null `started_at`/`ended_at`, and a
four-key mapping, e.g.

```json
{"name": "merge-check", "approved": true, "mechanism": "human-default", "detail": ""}
```

Typing `y` instead of Enter is equivalent for the decision but records `"mechanism": "human"`.

**How to tell pass from fail.** Pass: exit 0, a `gate:   <name> [human-default]` line per
approved step, and a record whose rows are `succeeded`/exit 0 with `gate` carrying exactly
`name`, `approved`, `mechanism`, `detail` (no `decision`, no `at`, no `skip_reason`). Fail: a
non-zero exit, a missing `gate:` line, a prompt without the header/summary pair, or a mapping
with different keys. If the run stops at exit 3 with `mechanism: noninteractive`, the session
was not a TTY — fix the terminal, not the code.

**Cost, permission or destructive warning.** None: the checkpoint runs no workflow and no
model, spends nothing, and needs no account. It does write one machine-local chain record under
`$AIDW_STATE_DIR`, which teardown removes.

#### B3 — Denying the checkpoint stops the chain at exit 3

**Prerequisites.** As B2 (real TTY, both environment variables unset), shared setup.

**Command(s).**

```bash
uv run aidw --repo "$GUIDE_DIR/target" run gated; echo "exit=$?"
```

At the first prompt answer `n` (and Enter). The second checkpoint must never be reached.

**Expected observable result.** The `=== Gate: merge-check ===` header and derived summary, the
prompt, then one line on **stderr**:

```
chain `gated` step `checkpoint`: gate `merge-check` was denied (human-denied) — the chain is blocked and needs a human (exit 3); no later step was run
```

Exit **3**. No `gate:   merge-check …` success line anywhere (a denial prints none). Neither
`=== Gate: publish-check ===` nor a prompt for it appears. The chain record's rows read
`checkpoint` = `"failed"` with `"exit_code": 3` and
`{"name": "merge-check", "approved": false, "mechanism": "human-denied", "detail": ""}`, and
`publish` = `"planned"` with `"exit_code": null`, `"gate": null`.

**How to tell pass from fail.** Pass: exit code exactly `3`; the denial line on stderr naming
chain, step, gate, mechanism and `exit 3`; the failed row with `exit_code` 3 and the four-key
mapping; the later row still `planned` with no dispatch evidence (`run_id`/`args` null). Fail:
exit 0, exit 4, a sixth status value such as `denied`/`skipped`, a missing mapping, or any sign
the second checkpoint ran.

**Cost, permission or destructive warning.** None beyond the machine-local record this run
writes; no workflow, model, account or spend.

#### B4 — A non-interactive session fails closed at exit 3

**Prerequisites.** Shared setup; **no** TTY for this invocation (piped stdin or the environment
override). Note that this is the deliberately supported outcome, not a defect (design §6).

**Command(s).**

```bash
uv run aidw --repo "$GUIDE_DIR/target" run gated < /dev/null; echo "exit=$?"
```

or, equivalently, keep a terminal but force the path:

```bash
AIDW_NONINTERACTIVE=1 uv run aidw --repo "$GUIDE_DIR/target" run gated; echo "exit=$?"
```

**Expected observable result.** Exit **3**, and the same stderr denial line as B3 except the
mechanism reads `noninteractive`:

```
chain `gated` step `checkpoint`: gate `merge-check` was denied (noninteractive) — the chain is blocked and needs a human (exit 3); no later step was run
```

No `=== Gate:` header, no prompt, no `gate:` success line. The record's `checkpoint` row is
`failed` with `exit_code` 3 and
`{"name": "merge-check", "approved": false, "mechanism": "noninteractive", "detail": ""}`;
`publish` stays `planned`.

**How to tell pass from fail.** Pass: exit 3 **and** `mechanism: noninteractive` recorded, with
no prompt shown. Fail: exit 0 (an auto-approval — precisely what this task forbids), any prompt
output, or a status other than `failed`.

**Cost, permission or destructive warning.** None; no prompt is shown, so nothing can block an
unattended shell. One machine-local record is written.

#### B5 — A legacy gate flag is refused on a configured chain

**Prerequisites.** Shared setup. Nothing else: the refusal happens before the chain loads.

**Command(s).**

```bash
uv run aidw --repo "$GUIDE_DIR/target" run gated --yes; echo "exit=$?"
find "$AIDW_STATE_DIR" -name chain.json 2>/dev/null | wc -l
```

**Expected observable result.** Exit **2**, one stderr line:

```
chain `gated` is a configured chain and takes no `--yes`: it takes gate authority from its declared `gates:` policy (§7.2; 07-C5.3) and inputs from `--set` only (§4.1, §11); nothing was run
```

No prompt, no `chain:` plan line, and no additional `chain.json` (the count must equal what the
previous scenario left). `--skip-gates`, `--deny-gates` and `--gate-default` are refused the same
way and are listed together if several are passed.

**How to tell pass from fail.** Pass: exit 2, the message naming the flag(s) actually passed,
and an unchanged record count. Fail: exit 0 or 3, a prompt, a new chain record, or a message
naming a flag you did not pass.

**Cost, permission or destructive warning.** None; nothing runs and nothing is written.

#### B6 — A `script` step is still refused at exit 2

**Prerequisites.** Shared setup (its `scripted` chain declares one `script` step; the argv
`["true"]` is never executed — the refusal precedes dispatch).

**Command(s).**

```bash
uv run aidw --repo "$GUIDE_DIR/target" run scripted; echo "exit=$?"
find "$AIDW_STATE_DIR" -name chain.json 2>/dev/null | wc -l
```

**Expected observable result.** Exit **2**, one stderr line naming the step, the type and the
task that lands it:

```
chain `scripted` step `probe`: a `script` step cannot be dispatched by this build — it lands with 07-C5.2; nothing was run
```

No chain record is created for this run (the count is unchanged from before it).

**How to tell pass from fail.** Pass: exit 2, `script` named in the message with `07-C5.2`, and
**no** new `chain.json`. A run that proceeds or that names `07-C5.1` is a fail: `gate` leaving
`STEP_TYPE_OWNER` must not have moved `script` with it.

**Cost, permission or destructive warning.** None; the declared command is never spawned.

#### B7 — An unmet `requires:` stops a gate step before it prompts

**Prerequisites.** Shared setup; the `unmet-gated` chain declares a `bool` input `signoff` whose
default is `false` and a `gate` step requiring it. Run this **without** `--set`, so the default
applies.

**Command(s).**

```bash
uv run aidw --repo "$GUIDE_DIR/target" run unmet-gated; echo "exit=$?"
```

**Expected observable result.** Exit **4**, one stderr line and no prompt:

```
chain `unmet-gated` step `checkpoint`: precondition `$input.signoff` is unmet — it resolves to `false` (§6: a `bool` token is unmet on `false` as well as absence); nothing was run
```

No `=== Gate:` header, no `Approve gate …` prompt, no `gate:` line. The chain record's
`checkpoint` row stays `"status": "planned"` with `"gate": null`, `"exit_code": null` and no
`started_at`, because the step was never dispatched.

**How to tell pass from fail.** Pass: exit 4, the unmet message naming `$input.signoff`, and a
`planned` row with `gate: null` — i.e. the precondition was evaluated before the checkpoint and
no human was asked. Fail: any prompt, exit 3, or a row that was marked `running`/`failed` by a
checkpoint that should never have been reached. (For contrast, `--set signoff=true` should reach
the prompt.)

**Cost, permission or destructive warning.** None.

### 2.3 Browser UI flows

**No scenario.** No changed file, build-results row or task-prompt statement names a browser
surface — the change is chain-engine and CLI only (`aidw/workflows/chain.py`, `design.md`,
`tests/test_chain_gate_step.py`, `tests/test_chain_workflow.py`). Adding one here would invent a
surface.

### 2.4 External actions (cloud, e.g. AWS)

**No scenario.** The change makes no cloud call and creates no external resource; the checkpoint
is an in-process prompt (`aidw/gates.py`), and `gate` steps dispatch no workflow, so no model
provider, GitHub API or cloud credential is reached on any path in section 2.2. Anything
requiring such an account would be a fabricated step.

---

## 3. Teardown

The scenarios create nothing outside the scratch directory and the machine-local state root this
guide set; there is no cloud resource, deployment, branch, PR or fixture to delete.

```bash
# Show what will be removed first (read-only).
find "$AIDW_STATE_DIR" -maxdepth 3 -print 2>/dev/null
git -C "$GUIDE_DIR/target" status --short

# Remove the scratch target repo and every chain record this guide wrote, then drop the
# environment overrides and the temp directory in one step.
unset AIDW_STATE_DIR
unset AIDW_NONINTERACTIVE
unset AIDW_GATE_DEFAULT
rm -rf "$GUIDE_DIR"
unset GUIDE_DIR
```

Notes:

- `AIDW_STATE_DIR` pointed at `$GUIDE_DIR/state`; if you changed it while reading the scenarios,
  remove that directory too — chain records live under `<state root>/<repo-slug>/chains/`.
- No chain record is ever written into a working tree (`docs/chain-contract.md` §8), so no
  `git rm`, `git checkout` or `git clean` is needed. Do **not** run `git clean` or
  `git reset --hard` in the toolkit checkout (AGENTS.md "Never").
- If a scenario was skipped, removing `$GUIDE_DIR` is still sufficient: nothing else was created.
- The build results and this guide are files in `paths.implementation_results_dir`; leaving them
  in place is expected — the delivery stage owns committing them.

---

## 4. Could not be exercised in this environment

- **A real interactive terminal session executed by the toolkit's own verification.** The
  recorded suite covers the approval path with `gates.decide` and an arranged TTY (build results:
  "Interactive Enter approves via a real `gates.decide` with `mechanism` `human-default`"), but
  the build results record no check of a physical terminal answering a prompt. Scenario B2 is
  what would cover it; it needs a human at a TTY and cannot be a recorded gate row.
- **A checkpoint inside a chain whose neighbouring `workflow` steps actually run.** The recorded
  tests use faked workflows for the `[workflow, gate, workflow]` hand-calculation, and the
  scenarios here deliberately use gate-only chains so a human pays nothing. Exercising a real
  `prompt`/`implement`/`review` step around a checkpoint needs model credentials, a Pi install
  and GitHub access, and would spend money; it belongs to a manual run on a real target repo, not
  to this guide.
- **Per-file and per-test counts.** Not obtainable from the build results — it records only the
  suite total (`3117 passed`) and states that a second `pytest` invocation was forbidden to buy a
  count. Scenario A1 re-runs the gates but produces your own summary line, not that recorded one.
- **The full suite gate as an independent re-run.** The build results' `pytest` row is a
  **reused** gate from the same run's `update-traceability` stage against tree `c091be82d8dd`;
  it is cited, not freshly bought. A1 is the honest way to obtain a new result.
- **`doctor`'s two warnings as a baseline.** The build results record 2 warnings (dirty working
  tree, missing `.mcp.json`). Your checkout may differ; a different warning count is not a task
  failure, and this guide cannot predict your baseline.
- **Anything cloud- or browser-based.** There is no such surface in this change, so nothing is
  missing for completeness — but nothing here has been, or could be, checked against a deployed
  stack, a GitHub App installation or an AWS account. None is required.
- **`--resume` re-running a `running` gate row.** The pre-`decide` `running` save is recorded as
  verified by the suite, but resuming a killed chain is C6.1's surface and a flag this build does
  not have; a human cannot exercise the resume half here without inventing a command.
