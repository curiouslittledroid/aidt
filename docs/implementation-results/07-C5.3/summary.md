# Summary — 07-C5.3: Add per-step gate policy with the protected-gate rule

This summary reads `build-results.md` in this directory. Every fact and every verification
outcome below comes from that document or from the task prompt at `paths.task_prompts_dir`;
nothing here is a second result, and no command was run to write it.

## 1. The problem it was solving

A `workflow` step could already declare `gates: {<name>: <policy>}`, and `_parse_gates` already
refused an unknown gate *name*, but nothing checked the *values*. A chain could therefore write
`gates: {approve-implementation-pr: approve}` and have the toolkit do exactly what decision-I1
exists to prevent — let a chain publish a PR or push to one with no human in the loop — while
`docs/chain-contract.md` §7.2/§7.3 described the policy and the protected-gate rule as if they
were enforced. The prose and the loader disagreed, and the disagreement was in the unsafe
direction: the contract promised a boundary that load-time validation did not hold.

That gap mattered for two reasons the recorded material states directly. First, I1 is a boundary
"bought with a live failure": the whole point of `allow_unattended_gates` is that widening it is
one explicit, reviewable config line, never a chain-local decision. Second, `aidw doctor`'s
`chains` line consumes `load_chains`, so with no load-time check the operator's only signal for
an unattended protected approval was a warning about a chain that would then run anyway.

## 2. The core idea

The central decision is **where** the rule lives: in `load_chains`, the one pre-engine validation
point, rather than in the engine. `run_chain` receives an already-validated `ChainDefinition`, so
an engine-side check would fire *after* the chain record had been written; a refusal in the
loader means a refused chain never reaches `run_chain` and never creates a record at all (§10).

From there the rest follows. The policy itself is compiled at the call site into the gate sets
the workflows already accept — `approve` → `skip_gates`, `deny` → `deny_gates`, `ask` → neither —
so no workflow's `run()` signature and no `aidw/gates.py` behaviour changes and
`gates.decide`'s `deny` > `approve_all` > `skip` order is handed through rather than
reimplemented. The competing option, compiling `approve` to `approve_all=True`, was rejected in
the recorded design decisions: `approve_all` approves every gate a workflow owns, so a step
approving only `approve-followups` would also auto-approve `approve-implementation-pr` and
`approve-fix-pr` — the I1 widening this task exists to close. A second rejected option was
reading the lever as a bare `config.allow_unattended_gates`: that raises `AttributeError` on the
`SimpleNamespace(chains=…)` stand-ins `tests/test_chain_script_step.py` passes to `load_chains`
(about ten sites), so the tolerant `getattr(config, "allow_unattended_gates", None) is True`
read was taken instead, with only the literal `True` licensing and `False`/`None`/absent refusing
(declared-only, Z48).

## 3. What was built, piece by piece

**Value validation in the loader.** `aidw/chain_registry.py` gained `GATE_POLICIES` and a value
check in `_parse_gates`, so any value outside `approve`/`deny`/`ask` is one load-time
`Issue(ERROR, …)` (exit 2) naming the step and the value. The issue lands on the bare
`chains.<chain>.steps[i].gates` seat — the one `_parse_gates` already uses for its name rows —
with a message fragment distinct from that seat's other rows, because
`tests/test_chain_contract_tables.py` keys contract rows by seat plus fragment.

**The protected-gate rule, also at load.** The same module now refuses `approve` on
`approve-implementation-pr`, `approve-fix-pr` and `approve-task-prompt` unless the config
declares `allow_unattended_gates: true`, emitting one `Issue` per offending gate that names the
gate and the lever. `approve-followups` is never refused, and `deny`/`ask` remain accepted on all
four gates. The check calls `approved_protected_gates` — C3.4's one shared predicate that
`aidw doctor` also uses — rather than a second spelling, so the loader's exit-2 refusal and
doctor's WARN cannot drift. The `_HasChains` protocol was widened to expose the lever, with no
new import and `load_chains` staying pure.

**Policy compilation in the engine's call site.** `aidw/workflows/chain.py` gained
`compile_gate_policy`, a pure function of one step's validated `gates` mapping returning
`(skip_gates, deny_gates)`, built in `GATE_NAMES` order so the result does not depend on the
declaration's key order. Each call returns fresh collections and never mutates the loaded
`StepDefinition.gates`, which is what makes the per-step scope in §7.2 real: a step's policy can
never accumulate into or widen another step's approvals. The engine hands those sets through the
existing `dispatch_keywords` path.

**The one transcript line.** `approve: approve-followups` reproduces I1's observable behaviour
including the `chain:  auto-approving …` line, emitted through the engine's single `MESSAGES`
table, never an inline print. `ANNOUNCED_AUTO_APPROVALS` keeps that line followups-only: a
licensed protected-gate approval prints no chain-layer line at all. The reasoning recorded for
that asymmetry is that §7.3 scopes the line to the I1 reproduction, the lever's operator signal
is doctor's WARN, and the workflow's own gate record — the `--skip-gates <gate>` mechanism, which
records every decision and skip — is the audit trail, so the record does not depend on the
transcript. The remaining tail bytes are C6.2's to pin.

**Doctor, contract and schema.** `aidw/doctor.py` changed in docstrings only: its `chains` line
is now described as carrying the loader refusal and a licensed-only WARN, with no behaviour
change. `docs/chain-contract.md` §3.1 gained the invalid-value and unlicensed-protected-approval
rows plus one sentence naming §7.2/§7.3 as the prose homes — the §7.2/§7.3 prose itself is
unchanged. `docs/schema/aidw-config.schema.json` records in the `gates` node description that the
values and the protected-gate rule are enforced at load. `design.md` §17 gained the Z62
implementation row.

**Tests, and the fixtures this rule broke by design.** `tests/test_chain_gate_policy.py` is new
and carries the C5.3 proof suite: the 4×3 matrix asserted against the keywords a captured `run()`
receives, never-`approve_all`, deny-beats-approve at exit 3, the followups-only auto-approve line
plus licensed silence, purity and no mutation, fail-closed exit 2 with no chain record, unchanged
`--dry-run`, and seeded compile/load property sweeps. Three existing files were re-baselined
rather than relaxed. In `tests/test_chain_registry.py`, `VALID_CHAINS`/`_load` now declare the
lever (with an `_unlicensed` helper), because that fixture's `gates: {approve-implementation-pr:
approve}` example is exactly what this task turns into a refusal. In `tests/test_doctor.py`, the
three C3.4 WARN cases moved to a licensed config and a new FAIL case pins the unlicensed
loader-refusal path. In `tests/test_chain_contract_tables.py`, the counts moved 46 → 48 and §3.1
15 → 17 for the two new refusal rows. `tests/test_chain_script_step.py` needed no change, which
is the payoff of the tolerant lever read.

## 4. What it deliberately did not do

- **C6.1 (`--resume`/`--from`) and C6.2 (byte-pinning the engine's messages and exit codes)** are
  separate tasks. This is why the `auto-approving` line's tail bytes are left unpinned.
- **C7.1 (deleting `aidw/workflows/run.py` and its legacy chains)** is not this task:
  `run.py`, the legacy `--yes`/`--skip-gates`/`--deny-gates` dispatch and
  `tests/test_run_workflow.py` are untouched.
- **No workflow `run()` signature, `aidw/gates.py` or `gates.decide` change**, per §8.6/Z34 — the
  policy compiles into the existing sets instead. No new `summary:` key and no new step type was
  added; the `gate` and `script` step types are C5.1/C5.2's.
- **The roadmap checkbox is not ticked here.** The `design.md` §17 implementation row is the
  `/update-traceability` stage's work and is present; the roadmap tick belongs to its own stage.

## 5. Verification

The recorded gate set is the five commands `AGENTS.md` fixes, and all five pass on tree
`62e2545685bc`. `uv sync --frozen` passed (`Checked 19 packages in 0.45ms`, gate `sync`).
`uv run --frozen pytest` passed with `3262 passed in 56.36s` — but that row is **cited, not
re-run**: `aidw gate run suite` reported `reused: gate 'suite' passed … by stage
'update-traceability'` for the same tree, command and declared ignore scope
(`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks
--ignore docs/task-prompts`), so the recording stage cited the existing result rather than paying
for a second identical run. `uv run --frozen aidw doctor` passed with `26 checks: 0 failed, 2
warning(s)` (the two warnings being a dirty working tree and an absent `.mcp.json`).
`uv run --frozen aidw agents validate --strict` passed with `12 agent config(s): 0 error(s), 0
warning(s)`, and `uv run --frozen aidw prompts check` passed with `resolved repo prompts: 0
error(s), 0 warning(s)`. `git diff --check` passed with no output.

Two rows are recorded **unverified**, with their reasons: *lint* (this repo configures no linter,
formatter or type-checker, and `AGENTS.md` says pytest is the only verification and none is to be
added) and *build* (this repo's gate list names no build command, so there is no packaging gate
to run). Neither is a failure, and neither was substituted with something else.

The task-specific gates all read **Covered**, each against the named test — the 4×3 matrix and
gate-order determinism, never-`approve_all`, deny-beats-approve through the real `gates.decide` at
exit 3, the protected-gate refusals plus `approve-followups` never refused and `deny`/`ask`
accepted on all four gates, only-the-literal-`True` licensing and the no-attribute-is-unset case,
the invalid-value refusal and its distinct message, the followups-only auto-approving line
(including a licensed protected approval that runs from the CLI and stays silent), purity and
per-step scope, both fail-closed exit-2 cases with no chain record, unchanged `--dry-run`, the
followups end-to-end auto-approval, the two seeded property sweeps, the doctor FAIL and WARN
cases, and the §3.1 row coverage. The build results also record that per-file test counts for the
touched suites are not available: because the full suite was cited rather than re-run, the output
carries no per-file summary, and re-running a subset to obtain one is precisely what the
recording stage forbids. The touched suites are inside that single full-suite invocation.

One deviation is recorded in the build results and is reflected above: the full suite was reused
from the `update-traceability` stage's gate rather than executed again in the recording run.
