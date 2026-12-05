# Implementation Summary — C7.1c: Make the chain documentation configuration-first

**Branch:** `07-C7.1c`
**Build results:** `<paths.implementation_results_dir>/07-C7.1c/build-results.md`
**Task prompt:** `<paths.task_prompts_dir>/07-C7.1c-prompt.md`

## 1. The problem it was solving

C7.1b deleted the three hardcoded chains — `task-to-pr`, `review-and-fix`, `prompt-to-fix` — and
with them the whole legacy surface: ten legacy-only options, three positional arguments, the
flag and resume refusals, and the `MESSAGES` rows that served them. The engine that answers
`aidw run <chain>` now resolves a name only from the target repo's declared `chains:` block, and
C7.1a had already shipped `chains.example.yaml` as the reference an operator copies.

The documentation, however, still described the retired world. The README's `aidw run` section
read as a listing of commands and implied three chains that no longer ship; its I2 example still
printed `chain:  review published no follow-ups …`, a sentence the engine no longer emits; its
`## Commands` usage line still carried the legacy names, options and positionals; and
`docs/workflow-stages.md` and `docs/faq/gates.md` still taught `aidw run prompt-to-fix --pr 42`
as if a chain were invoked with a workflow flag. That mattered because the guide is where an
operator learns the layer: a reader following it would try to run a chain that does not exist,
reach for `--pr`/`--deny-gates` on `aidw run` and get an exit-2 usage error, and never learn the
one thing the layer requires — declare a `chains:` block first. The reference tables were also a
hand-kept copy of definitions the contract already owns, which is drift waiting to happen.

## 2. The core idea

The central decision was to make the chain documentation **configuration-first**: every
chain-facing document should start from "declare a chain in the target config, then run it by
name," instead of enumerating commands that presuppose the three deleted chains. The README's
`aidw run` section therefore becomes a three-step tutorial (copy `chains.example.yaml`, inspect
with `--list`, run with `--set`/`--resume`/`--from`/`--dry-run`), and the reference material is
derived from the code's own definitions rather than restated by hand.

The competing option for the reference tables was to reprint the refusal tables in
`docs/workflow-stages.md`. The recorded choice was the opposite — point at
`docs/chain-contract.md` §3.1–§3.3 and §5.4, which already own those tables and are already
pinned both directions by `tests/test_chain_contract_tables.py`, because a second copy drifts
and then lies. The same reasoning pushed the drift guard to read
`chain_registry.STEP_TYPES`, `chain.RESOLVERS` and `BUILTIN_TOKENS` directly instead of a copy
of their names.

## 3. What was built, piece by piece

**The README tutorial.** The `### `aidw run` — chains` section is rewritten as a configuration
tutorial rather than a command listing, because the layer ships no chain and the first thing an
operator must do is declare one. Step 1 is copying a complete `schema_version: 2` target config
from `chains.example.yaml`; the section states plainly that this repository prints `no chains
configured` at `--list` until C7.2, so the empty state reads as the expected state rather than
as a failure. The tutorial teaches `--list`, `<chain> --set k=v`, `--resume`,
`--from <step-id>` and `--dry-run`, and states the gate surface positively: `aidw run` has no gate
flags at all, and an approval is a step's `gates:` policy. That scoping is what lets
`aidw fix --pr 42 --deny-gates approve-followups` survive untouched as the *workflow* command it
is — the ban belongs to `aidw run <chain>`, not to the workflow commands.

**The I2 example.** The capture is a mixed-stream one: the engine's `MESSAGES["unmet_end"]` line
goes to stderr and precedes `MESSAGES["complete"]` (`chain complete.`) on stdout. Replacing the
retired sentence with a single unlabelled block would have misled anyone piping stdout, who sees
only `chain complete.`; so the example keeps the two lines and names the lane each is on, with
the lines byte-exact against `aidw/workflows/chain.py`. The `auto_approving` line survives,
attributed to the shipped `prompt-to-fix` step's `gates: {approve-followups: approve}`, and
`review-and-fix`'s `approve-fix-pr: ask` is taught as the human checkpoint path.

**The reference tables in `docs/workflow-stages.md`.** The `## Chains (`aidw run`)` section
becomes two tables: one row per step type in `STEP_TYPES` declared order, each row carrying its
execution model and a pointer at its contract §3.1/§3.2/§3.3 refusal table; and one row per
token family for `RESOLVERS`' three keys (`input`, `builtin`, `step`), where the `builtin` row
names all five `BUILTIN_TOKENS` and defers each token's "Unmet when" to §5.4 per token rather
than per family. Nothing is reprinted, so there is exactly one owner for each table. The two
surviving `aidw run prompt-to-fix` mentions in that file — the `review` I2 note and the
gate-precedence note — move to the same declared-chain `gates:` spelling, and "Keeping this
document true" names the new check.

**The gates FAQ.** `docs/faq/gates.md` §1.6 loses the `aidw run prompt-to-fix --pr 42` line and
its "auto-approves exactly one gate" sentence, replaced by a declared `prompt-to-fix` chain and
its `gates: {approve-followups: approve}` YAML. This is the same stale-reference class as the
README: it taught a chain invocation shaped like a workflow invocation.

**The drift guard.** `tests/test_workflow_stages_doc.py` gains the chain-section guard: the
step-type table must equal `chain_registry.STEP_TYPES` in declared order, the token-family table
must equal `chain.RESOLVERS`' keys with the five built-ins named, a check that the section is
never a reprint, and — the important part — a seeded drop/rename sweep
(`CHAIN_DOC_PROPERTY_SEED = 20270103`, 24 runs) proving the guard is non-vacuous. Without the
seeded mutation a table that merely listed plausible names would pass a prose-shaped check; with
it, a dropped row or a renamed family fails.

**The decision record.** `design.md` §17 gains the appended Z72 row recording the implementation
and the choices the prompt left open, as the next free id after Z71 with nothing renumbered.
§1's Chains row already named `chains.example.yaml` from the preflight and was verified
byte-identical rather than re-edited.

## 4. What it deliberately did not do

C7.2 — dogfooding, this repository's own `aidw.config.yaml` and `docs/aidw/config.yaml` — is out
of scope as a separate task. No config is added, and `aidw run --list` still prints `no chains
configured` in this repository; the tutorial says so explicitly rather than papering over it.

No code changed in `aidw/`: no new config key, stage id, `when=` token, prompt, agent id or gate.
The task is a documentation change with a drift guard, so the engine's behaviour and the stage
registry were left alone by design — a gate or stage moved here would have made this an
unrelated behaviour change.

`docs/chain-contract.md` §3/§5/§13 was neither edited nor reprinted, and
`tests/test_chain_contract_tables.py` was not touched: the new section points at the contract,
and the contract's own test keeps pinning it. Editing either would have created the second copy
this task exists to avoid.

No roadmap entry edit: `docs/tasks/` is the traceability stage's byte-exclusive file.

No commit, push or pull request — delivery belongs to the `/pr` stage. No `player-actions.md` or
`integration-tests.md`: the `show-updated-*` prompts own those documents.

## 5. Verification

The install gate passed: `uv sync --frozen` reported `Checked 19 packages in 1ms`, meaning the
lockfile is current and `uv.lock` did not move. This repository configures no build gate and no
linter, formatter or type-checker, so the template's Build and Lint rows are recorded as n/a with
that reason rather than run as an invented fifth gate.

The full suite passed: `uv run --frozen pytest` recorded `3304 passed in 67.79s (0:01:07)`. The
build results are explicit that this outcome was **not** re-run while recording: it is the run's
own gate, cited from `aidw gate run suite`, which returned `reused: gate 'suite' passed for tree
ff62b415c21d at 2026-12-05T12:08:14Z by stage 'update-traceability'`. The gated tree and the
delivered tree differ only by the results document itself, inside the excluded
`docs/implementation-results` prefix, so the reuse is evidence rather than a copied number.

The remaining gates were executed while recording and passed: `aidw doctor` reported
`26 checks: 0 failed, 2 warning(s)` — the two warnings are recorded as pre-existing and
environmental (a dirty working tree on `07-C7.1c`, and no `.mcp.json`); `aidw agents validate
--strict` reported `12 agent config(s): 0 error(s), 0 warning(s)`; `aidw prompts check` reported
`resolved repo prompts: 0 error(s), 0 warning(s)`; and `git diff --check` was clean with no
output.

The task-specific checks all passed inside that single suite invocation, no subset run
separately: the step-type table equalling `STEP_TYPES` in declared order; the token-family table
equalling `RESOLVERS`' three keys with the five built-ins named and deferring to §5.4; the seeded
drop/rename mutation failing the check, proving non-vacuity; and `tests/test_readme_doc.py`
staying green unchanged (that file is untouched, and both `_command_position_violations` — no
`uv run aidw` outside `## Development` — and the closed `_LAYOUT_ENTRIES` still hold). Three
hand-checks are recorded as passed rather than as rows in a test: the `grep` sweep over
`README.md`, `docs/workflow-stages.md` and `docs/faq/gates.md` showing the three names only as
chain ids or `--set` invocations and never a legacy positional or `--pr` form; the README
`## Commands` `aidw run` line being byte-identical to `design.md` §14's surface with no
`--yes`/`--deny-gates`/`--max-iterations`/positionals; and the I2 example's two lines matching
`MESSAGES["unmet_end"]` and `MESSAGES["complete"]` byte-for-byte with their lanes stated.

No row in the build results is `unverified` and no gate failed, so nothing in this summary is
recorded as outstanding on the verification side. The one open delivery fact is the pull
request: the build results record it as "not yet opened — the /pr stage records it here once the
PR exists," so this change is not yet delivered.
