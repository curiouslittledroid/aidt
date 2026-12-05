# Integration test guide — 07-C7.1c: Make the chain documentation configuration-first

## 1. What this guide covers

This procedure exercises the documentation change on branch `07-C7.1c` by running the
commands and configurations the changed documents now teach, not the documents themselves.
The surfaces walked are: the README's `### `aidw run` — chains` tutorial (`chains.example.yaml`
→ `aidw run --list [--json]` → `<chain> --set k=v …` / `--resume` / `--from <step-id>` /
`--dry-run`), its I2 mixed-stream example (`unmet_end` on stderr, `chain complete.` on stdout)
and its Gates-table `gates: {approve-followups: approve}` spelling; `docs/faq/gates.md` §1.6's
declared-chain policy YAML including the protected-gate boundary; `docs/workflow-stages.md`'s
replaced chain section (step types and token families, checked by the drift guard in
`tests/test_workflow_stages_doc.py`); and the `## Commands` `aidw run` usage line.

Everything below is a **hand-run procedure**. Nothing in it has been executed by the toolkit:
this guide is an instruction document. The recorded evidence for what was already verified is
`<paths.implementation_results_dir>/07-C7.1c/build-results.md`, which is not re-run here.

Two conventions used throughout:

- Commands are written as the documents write them (`aidw …`). From a checkout of this
  repository the same command runs as `uv run --frozen aidw …` — the form `AGENTS.md`'s gate
  commands use — and the global `--repo <path>` option selects a target other than the cwd.
- `<scratch>` stands for a throwaway directory you create below. It is the only place that
  writes anything; the toolkit checkout is left untouched.

---

## 2. Scenarios

### 2.1 The repo's existing tooling

#### S1 — The chain-table drift guard (`tests/test_workflow_stages_doc.py`)

**Prerequisites.** This checkout on branch `07-C7.1c`, with the dependencies installed
(`uv sync --frozen`). Python only — no network, no model, no credentials.

**Command(s).**

```bash
uv sync --frozen
uv run --frozen pytest \
  tests/test_workflow_stages_doc.py::test_chain_step_type_table_is_step_types_in_declared_order \
  tests/test_workflow_stages_doc.py::test_chain_token_family_table_is_the_resolver_registration \
  tests/test_workflow_stages_doc.py::test_the_chain_tables_are_not_vacuous_under_a_seeded_drop_or_rename
```

**Expected observable result.** Exit status `0` and a final line reporting `3 passed` (plus
the timing). No failure, error or skip lines.

**How to tell pass from fail.** Exit `0` **and** exactly three tests collected as passed. Any
`failed`/`error` line is a fail, and it prints the offending content: the first two tests print
`docs/workflow-stages.md's chain step-type table drifted from aidw/chain_registry.py:STEP_TYPES: […]`
(or `… chain token-family table drifted …`) with the violation list; the third fails with a
`("dropped", n)` / `("renamed", n)` tuple, which means the guard has become vacuous. A run that
deselects or skips a node id is not a pass — re-check the ids against the ticked files.

**Cost, permission or destructive warning.** `none` — local, in-process, no spend and no writes
outside pytest's temporary directories.

*Traces to:* `tests/test_workflow_stages_doc.py` (changed); build results row
`test_chain_step_type_table_is_step_types_in_declared_order` et al.

#### S2 — The README's own pins stay green

**Prerequisites.** Same checkout and installed dependencies as S1.

**Command(s).**

```bash
uv run --frozen pytest tests/test_readme_doc.py
```

**Expected observable result.** Exit status `0`; every collected test passes (no `failed`,
`error` or `skipped`).

**How to tell pass from fail.** Exit `0` with `0 failed`. A violation of
`_command_position_violations` names the README line that used `uv run aidw`/`uv sync` outside
`## Development`; a `_LAYOUT_ENTRIES` failure means the `## Layout` block gained or lost a line.
Either is a fail of this scenario even if the docs read plausibly.

**Cost, permission or destructive warning.** `none` — local only.

*Traces to:* `README.md` (changed); build results row "`tests/test_readme_doc.py` stays green
**unchanged**".

### 2.2 Custom CLI commands (`aidw run`)

#### S3 — The empty state in this repository

**Prerequisites.** This checkout, dependencies installed, and — critically — no
`aidw/config.yaml` in this repo yet (C7.2 is out of scope). Confirm first:

```bash
test -e aidw/config.yaml && echo "PRESENT (premise broken)" || echo "absent"
```

If it prints `PRESENT`, stop: this repository is no longer the config-less case the README
describes, and the scenario cannot test the documented empty state.

**Command(s).**

```bash
uv run --frozen aidw run --list
uv run --frozen aidw run --list --json
```

**Expected observable result.** The text form prints exactly one line on stdout:

```text
no chains configured
```

and exits `0`. The JSON form prints one object on stdout, `{"chains": []}`, and exits `0`.

**How to tell pass from fail.** Exit status `0` **and** the exact text `no chains configured`
(stdout, not an error channel). A config-error or pointer refusal on stderr, or any non-`0`
exit, is a fail of the README's "that is the empty state, not an error" claim. `--list --json`
must parse as JSON and carry an empty `chains` array.

**Cost, permission or destructive warning.** `none` — read-only; it lists configuration and
runs nothing.

*Traces to:* `README.md` step 1's empty-state sentence; `aidw/cli.py:_print_chain_list`'s
`no chains configured`.

#### S4 — Copy the reference config and list what it declares

**Prerequisites.** A throwaway target repository. A fresh `git init` tree is enough — `aidw`
resolves its target through git:

```bash
mkdir -p /tmp/c7.1c-target && cd /tmp/c7.1c-target && git init -q
```

**Command(s).** Step 1 of the README, in the form it documents:

```bash
mkdir -p aidw
cp /path/to/aidt/chains.example.yaml aidw/config.yaml
```

then step 2, from inside the scratch repo (or with `--repo` from anywhere):

```bash
aidw --repo /tmp/c7.1c-target run --list
aidw --repo /tmp/c7.1c-target run --list --json
```

**Expected observable result.** The text form lists the three chains **in declaration order** —
`task-to-pr`, `review-and-fix`, `prompt-to-fix` — each followed by one line per declared input
of the shape `<name>  <type>  required|optional` (`task-to-pr` declares `phase`, `epic`, `task`;
`review-and-fix` declares `phase`, `task`; `prompt-to-fix` declares `phase`, `epic`, `task`).
Exit `0`. The JSON form prints one object whose `chains` array holds the same three names in the
same order, each with a `name` and an `inputs` array of `{name, type, required}` objects.

**How to tell pass from fail.** The names and their order must match the copied file exactly,
`required` must be `true` for every declared input here (none declares a `default`), and both
forms must exit `0`. Sorted order, a missing chain, or an input line whose type/required-ness
disagrees with the file is a fail. If `cp` fails because `aidw/` does not exist, that is a setup
error, not a scenario result.

**Cost, permission or destructive warning.** `none` beyond local disk: it writes only inside
`/tmp/c7.1c-target` and lists configuration without running a chain.

*Traces to:* `README.md` steps 1–2; `chains.example.yaml` (unchanged reference);
`aidw/cli.py:_print_chain_list` / `_chain_listing`.

#### S5 — `--dry-run` prints the ordered plan and writes nothing

**Prerequisites.** The scratch target from S4, with the copied `chains.example.yaml` as
`aidw/config.yaml`. Note the state location before you start, so "wrote nothing" is checkable:
chain records live under `<state base>/<repo_slug>/chains`, where `<state base>` is
`$AIDW_STATE_DIR` if you set it, else `<workspace>/.aidw/state` when usable, else
`~/.aidw/state` (`aidw/paths.py:_state_base`). Record what exists there for the scratch repo
before the run:

```bash
ls -la "$( realpath /tmp/c7.1c-target/.aidw/state 2>/dev/null || echo "$HOME/.aidw/state" )"
```

**Command(s).** The README's two invocations:

```bash
aidw --repo /tmp/c7.1c-target run task-to-pr --set phase=07 --set epic=C7 --set task=C7.1c --dry-run
aidw --repo /tmp/c7.1c-target run prompt-to-fix --set phase=07 --set epic=C7 --set task=C7.1c --dry-run
```

**Expected observable result.** Each command prints one plan line per step, on stdout, in
declared order, in the engine's format
`chain:  plan  <step-id>  <type>  <workflow>  args: <name>=<value>, …`:
`task-to-pr` prints two (`prompt`, `implement`), `prompt-to-fix` prints four (`prompt`,
`implement`, `review`, `fix`). Arguments supplied by `--set` appear as their values; a built-in
that a plan cannot produce renders `unknown (dry-run)`. Both exit `0`, and no chain record
appears under the chain-records root recorded above.

**How to tell pass from fail.** Exit `0`, exactly the declared number of plan lines in declared
order, and **no** `chain:  <step>  (<workflow>)  succeeded` progress rows and **no** new chain
record directory. Any spawned workflow, any written record, or a missing/extra plan line is a
fail of the README's "spawns nothing, writes no chain record and exits `0`".

**Cost, permission or destructive warning.** `none` — a plan spawns nothing and makes no
`gh` call (a built-in that would cost one is rendered `unknown (dry-run)`).

*Traces to:* `README.md` step 3's `--dry-run` paragraph; `aidw/workflows/chain.py:MESSAGES["plan"]`
and `UNKNOWN_DRY_RUN`.

#### S6 — `--from <step-id>` and `--resume` refuse before dispatching

**Prerequisites.** The scratch target from S4. No chain record exists for it (S5's dry runs
write none), which is exactly what the `--resume` refusal needs.

**Command(s).**

```bash
# a valid chain step id: accepted (the plan still prints, nothing is dispatched)
aidw --repo /tmp/c7.1c-target run prompt-to-fix --set phase=07 --set epic=C7 --set task=C7.1c --from review --dry-run

# a name that is not a step of this chain: refused at exit 2
aidw --repo /tmp/c7.1c-target run prompt-to-fix --set phase=07 --set epic=C7 --set task=C7.1c --from nope --dry-run

# no record to adopt: refused at exit 2
aidw --repo /tmp/c7.1c-target run prompt-to-fix --set phase=07 --set epic=C7 --set task=C7.1c --resume
```

**Expected observable result.** The first exits `0` and prints the plan (note honestly: under
`--dry-run` the engine prints the whole plan and returns, so the plan is not narrowed to the
`--from` step — validation is what is being exercised). The second exits `2` with, on stderr,
a line containing:

```text
chain `prompt-to-fix`: `--from nope` names no step of this chain (steps: [prompt:workflow/prompt, implement:workflow/implement, review:workflow/review, fix:workflow/fix]); nothing was run
```

The third exits `2` with, on stderr, a line of the shape:

```text
chain `prompt-to-fix`: no chain record to resume on branch `<branch>` — `--resume` adopts the newest record for its chain and branch (§9); nothing was run
```

and no chain record is created.

**How to tell pass from fail.** Exit codes `0`, `2`, `2`; the stderr texts must contain the
`names no step of this chain (steps: …)` and `no chain record to resume` fragments. The
discriminating check for the step-id/stage-name split is that `--from nope` is refused at all:
an acceptance, or a message naming *workflow stages* instead of the chain's step ids, is a fail.

**Cost, permission or destructive warning.** `none` — all three stop before any step is
dispatched and write no record.

*Traces to:* `README.md`'s `--resume` / `--from <step-id>` paragraph;
`aidw/workflows/chain.py:MESSAGES["unknown_from_step"]` / `["resume_no_record"]`.

#### S7 — `aidw run` has no gate flags; the workflow commands still do

**Prerequisites.** The scratch target from S4 (so the chain name is a declared one and the
refusal cannot be confused with an unknown-name error).

**Command(s).**

```bash
aidw --repo /tmp/c7.1c-target run task-to-pr --deny-gates approve-followups
aidw fix --help
```

**Expected observable result.** The first exits `2` with `No such option: --deny-gates` on
stderr and creates no chain record (the same holds for `--yes`, `--skip-gates`,
`--gate-default`, `--max-iterations` and the other retired chain options). The second prints the
`fix` command's help and lists `--deny-gates` among its Options.

**How to tell pass from fail.** Exit `2` with the exact `No such option: --deny-gates` text on
the first command, **and** `--deny-gates` present in `aidw fix --help`. If `aidw run` accepts
the flag, or if `--deny-gates` has disappeared from `fix`'s options, the scoped ban described by
the README and `docs/faq/gates.md` §1.6 is wrong.

**Cost, permission or destructive warning.** `none` — the CLI refuses the option before any
chain loads, and `--help` runs nothing.

*Traces to:* `README.md`'s "`aidw run` has no gate flags at all" and the `aidw fix --pr 42
--deny-gates approve-followups` sentence; `docs/faq/gates.md` §1.6;
`tests/test_cli.py::test_a_retired_chain_option_is_an_unknown_option` (build-results scope).

#### S8 — A declared chain's gate policy, and the protected-gate boundary

**Prerequisites.** The scratch target from S4. This scenario edits only copies inside
`/tmp/c7.1c-target`.

**Command(s) or steps.**

1. In `/tmp/c7.1c-target/aidw/config.yaml`, confirm the shipped `prompt-to-fix` `fix` step
   carries the policy `docs/faq/gates.md` §1.6 teaches:

   ```yaml
   chains:
     prompt-to-fix:
       steps:
         - id: fix
           workflow: fix
           gates:
             approve-followups: approve
   ```

   (The FAQ snippet is a **fragment**: `chains:` is refused below `schema_version: 2`
   (`aidw/target_config.py:SCHEMA_VERSION_GATED_KEYS`, `docs/chain-contract.md` §2.2), so merge
   it into a complete `schema_version: 2` config — the copied `chains.example.yaml` — rather
   than pasting it as a bare file. Note also that the fragment declares no `args:`; the copied
   chain binds `pr: pr_number`, which `fix.run()` requires.)

2. Add a protected-gate approval next to it, `approve-fix-pr: approve`, still without any
   lever, and list:

   ```bash
   aidw --repo /tmp/c7.1c-target run --list
   ```

3. Add the repo-wide lever as a top-level key beside `chains:` — `allow_unattended_gates: true`
   — then run:

   ```bash
   aidw --repo /tmp/c7.1c-target run --list
   aidw --repo /tmp/c7.1c-target doctor
   ```

4. Undo step 2/3 in the `/tmp` copy (remove `approve-fix-pr: approve` and the lever) and
   re-run `aidw --repo /tmp/c7.1c-target run --list`.

**Expected observable result.** Step 2 exits `2` and prints an error whose seat is
`chains.prompt-to-fix.steps[3].gates`, containing `gate `approve-fix-pr``, `is a protected gate`
and ``approve` needs the repo-wide `allow_unattended_gates: true` lever`. Step 3's `--list`
exits `0` and lists the three chains, and `doctor`'s `chains` line is a **WARN** whose text
contains `chain `prompt-to-fix` approves `approve-fix-pr`: set `allow_unattended_gates: true`
repo-wide to accept it`. Step 4's `--list` exits `0` again with no protected-gate message.

**How to tell pass from fail.** The unlicensed file must be *refused* (exit `2`, that message)
and never load; with the lever it must *load* and `doctor` must report WARN — not OK, not FAIL.
If the unlicensed config loads, or `doctor` says OK or FAIL under the lever, the boundary the
README and FAQ describe is wrong. The reverted file must list cleanly, proving the WARN belonged
to the lever, not to `approve-followups: approve` (which needs no lever).

**Cost, permission or destructive warning.** `none` — read-only commands on a `/tmp` config; no
gate is prompted, no chain runs, no GitHub call is made.

*Traces to:* `docs/faq/gates.md` §1.6 (changed); `README.md`'s boundary sentence;
`aidw/chain_registry.py:_parse_gates` and `aidw/doctor.py`'s `chains` check.

### 2.3 Browser UI flows

No scenario belongs here. No changed file, build-results row or task-prompt statement names a
web route, screen, template or asset: the change set is `README.md`, `docs/workflow-stages.md`,
`docs/faq/gates.md`, `tests/test_workflow_stages_doc.py` and one row of `design.md` §17.

### 2.4 External actions (GitHub; no cloud provider)

#### S9 — The I2 end lines and the `auto_approving` line on a real chain run

**Prerequisites.** A real target repository on GitHub you are willing to write to, `gh`
authenticated with `repo` scope, Pi/model access (the workflows spawn agents), a roadmap task
the `prompt`/`implement` steps can act on, and a task branch whose PR review resolves to
`Approve` with **no findings** (the state that ends the chain at `fix`). Use a throwaway
repository and a throwaway PR.

**Command(s).** The README's run invocation, seen per stream:

```bash
aidw run prompt-to-fix --set phase=<NN> --set epic=<X> --set task=<id>
aidw run prompt-to-fix --set phase=<NN> --set epic=<X> --set task=<id> 2>/dev/null   # stdout only
aidw run prompt-to-fix --set phase=<NN> --set epic=<X> --set task=<id> 1>/dev/null   # stderr only
```

**Expected observable result.** On the approving-and-empty path, stdout carries `review`'s own
`verdict: Approve`, then `review approved with no findings; nothing to publish`, then
`chain complete.`; stderr carries only the end line:

```text
chain `prompt-to-fix` step `fix`: precondition `review_followups` is unmet — it resolves to `false` (§6: a `bool` token is unmet on `false` as well as absence); there is nothing to do, so the chain ends here (`on_unmet: end`)
```

Exit `0`. On a path where the `fix` step dispatches, stdout also carries
`chain:  auto-approving `approve-followups` for step `fix` (recorded as `--skip-gates approve-followups`)`.

**How to tell pass from fail.** The discriminating check is the **stream split**: `chain
complete.` must appear with stdout while the `precondition `review_followups` is unmet …` line
appears only with stderr, each exactly once, in that order. If both land on the same stream, the
README's lane statement is false. Separately, the workflow command must still refuse the
auto-approval: `aidw fix --pr <n> --deny-gates approve-followups` on the same PR exits non-zero
at the gate rather than applying it.

**Cost, permission or destructive warning.** **This one costs money and writes to GitHub.**
Every dispatched workflow spawns model-backed stages (spend per stage); `review` publishes
children/comments, and `fix` commits, pushes and applies the approved follow-up decisions. The
auto-approval above is the chain exercising decision I1's trust boundary on your behalf. Do not
run it against `main`, a shared repository, or a PR whose history you need. Treat the resulting
branches, comments and commits as disposable.

*Traces to:* `README.md`'s I2 example and Gates-table row (changed); build results record **no
live chain run** — every row there is a suite/gate result.

---

## 3. Teardown

- **Scratch target:** `rm -rf /tmp/c7.1c-target`. Nothing else outside it was written.
- **Chain records:** the dry runs and refusals above write none, but if an earlier manual run
  left records for the scratch slug, delete that repo's directory under the chain-records root
  (`<state base>/<repo_slug>/chains`, with `<state base>` as described in S5). Do not delete
  other repositories' records.
- **Environment variables:** if you exported `AIDW_STATE_DIR` (or `AIDW_REPO`) for these
  scenarios, unset it; the guide assumes neither is set.
- **GitHub (S9 only):** close the throwaway PR without merging, delete its branches, and confirm
  no review-follow-up children were left open. The toolkit never merges — neither should you.
- **Toolkit checkout:** this guide writes nothing there. `git status --short` should show only
  the task's five modified files plus the untracked files under
  `<paths.implementation_results_dir>/07-C7.1c/`. Do not commit, push or open a PR from this
  guide — the delivery stage owns that.

---

## 4. Could not be exercised in this environment

- **The I2 end path (S9) and the `auto_approving` line.** Both need a real GitHub PR plus
  model-backed workflow runs; the approving review that publishes *nothing* cannot be produced
  deterministically from a developer machine. The build results record no live chain run, so
  the guide carries the stream-split claim as **unexercised**, not as verified. Environment that
  would exercise it: a disposable GitHub repository with `gh` authenticated and Pi access.
- **A real `--resume` adoption and a real `--from review` dispatch.** S6 checks only the two
  refusals; adoption needs an interrupted chain record, which only real workflow runs create
  (spend + GitHub writes), and the dispatch path re-runs whole workflows.
- **`aidw fix --pr <n> --deny-gates approve-followups` end to end.** It needs a PR with approved
  review follow-ups; S7 only confirms the option still exists on the workflow command and S9
  names the expected refusal without executing it.
- **Cloud-provider actions (e.g. AWS).** None can be exercised because none exist for this
  change: no changed file, build-results row or prompt statement names a cloud account,
  resource, role or command.
- **Browser UI flows.** None exist for this change, for the reason given in §2.3.
- **Recorded non-results carried as recorded.** `<paths.implementation_results_dir>/07-C7.1c/build-results.md`
  contains no `unverified` row. Its `Build` and `Lint` rows are recorded **n/a**: this repo
  configures neither a build gate nor a linter/formatter/type-checker (`AGENTS.md`, "Gates —
  run exactly these, and only these"), so there is nothing further to exercise there.
