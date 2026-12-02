# Implementation Summary — C3.1: `aidw/chain_registry.py`, chain and step types plus the fail-closed validator

**Branch:** `07-C3.1`
**Spec:** `design.md` §12.1, §12.2, §17 (rows Z38/Z40/Z41); `docs/chain-contract.md` §3, §4.1, §5.1–§5.4, §6, §7.2
**Detail:** `build-results.md` beside this file, beneath `paths.implementation_results_dir`.

## 1. The problem it was solving

Phase 07 makes chains configurable, and `design.md` §12.1 settles the target config: unknown
keys are refused at every level, and a declared `chains:` block is carried **verbatim**, never
resolved by the loader. The C2 work landed that shape and gated a `chains:` file behind
`schema_version: 2`, but nothing yet turned the declared block into something a program could
use, and nothing yet told a user *where* in a chain declaration a mistake sits. A chain that
identified a step by typo, gave a `gate` step an `args:` key, referenced a later step's output,
or declared an input with an untyped or mistyped default would be accepted at load time and
then misbehave somewhere far from the declaration. The task prompt frames this as the first
task of epic C3, "The chain contract in code", whose point is that the contract in
`docs/chain-contract.md` should already be enforced — fail-closed, with one precise issue per
violation — before any engine exists to run a chain.

## 2. The core idea

The one decision the rest follows is that chain loading is a **pure, fail-closed validation
function returning either the whole mapped definition set or `None` plus issues** —
`load_chains(config, *, workflows)` returning
`(dict[str, ChainDefinition] | None, list[Issue])`, deliberately mirroring `load_and_resolve`.
Returning `None` for the chains whenever any issue exists is what makes the validator fail
closed: a caller cannot consume a partially validated, silently shortened chain. Returning
`Issue` rows rather than raising matches `validate_stage_list`'s discipline, so
`format_issues` output stays uniform across the config layer. `ChainError`,
`UnknownChainError` and `ChainFieldError` are declared as a mirror of `stage_registry`'s error
hierarchy but are **reserved** — C3.1 raises none of them, and the first raise site belongs to
a downstream consumer (C3.3/C4). The block's shape lives in this validator, not in
`target_config.py`: `TargetConfig.chains` stays the verbatim declared value (Z38), and the
`schema_version: 2` gate is deliberately **not** re-checked, because the loader already refuses
a v1 file carrying `chains:` and re-raising would double one refusal and break the "exactly one
issue" property.

## 3. What was built, piece by piece

**`aidw/chain_registry.py`** is the heart of the change. It holds frozen `ChainDefinition`,
`StepDefinition` and `ChainInput` models; the reserved exception hierarchy; closed tables for
step types, input types and gate names; and the pure `load_chains` validator. It imports only
`aidw.config` (`Issue`/`ERROR`) and `aidw.stage_registry` (`DEFAULTS`) — both safe directions,
and a deliberate constraint rather than an accident: importing a workflow module would cycle,
since the workflows import the config/runner layer. Because of that constraint the four gate
names (`approve-task-prompt`, `approve-implementation-pr`, `approve-fix-pr`,
`approve-followups`) are a second copy of the workflows' `GATE`/`GATE_FIX_PR` constants,
accepted knowingly and pinned by a test against the real constants so the copy cannot silently
drift.

The validator refuses unknown keys at every level — chain, `inputs.<name>`, step,
`requires[j]` entry, and the `script` step's inner mapping — with the **allowlist chosen per
step type**: a `workflow` step accepts `id`/`workflow`/`args`/`gates`/`requires`, a `gate` step
`id`/`gate`/`requires`, and a `script` step `id`/`script`/`requires` (whose inner mapping is
`run`/`cwd`/`env`/`artifacts`). That per-type choice is what turns dead config into a refusal:
`args:` on a `gate` step is reported at `chains.<name>.steps[i].args` instead of being silently
dropped. It also keeps two easily conflated things apart — a `gate` step's free-form checkpoint
name, which gets no vocabulary check so `gate: merge-check` still loads, versus a `workflow`
step's `gates` policy map, whose keys are restricted to the closed four while its values are
explicitly left to C5.3. Inputs are declared as `name → {type, default}` with type drawn from
`string`/`int`/`bool`/`path`, a default type-checked against its declared type, and absence of
a default meaning "required". `requires` entries are single-token mappings with an optional
`on_unmet` in `{fail, end}`. Token **shape** is enforced here — atomic, earlier-steps-only,
never an expression, `$input` names must be declared, bare names must come from the closed
built-in set, and a token naming a workflow step's output is refused until the engine defines
those keys — but resolvers are not built, so a well-formed token with an absent value remains
exit 4's job in C4. Every violation carries the dotted `source` the prompt fixed
(`chains.<name>`, `…inputs.<name>`, `…steps[i].<field>`, `…steps[i].requires[j]`), so one bad
declaration produces one locatable issue, never an aggregated message.

**`tests/test_chain_registry.py`** pins those rules with 43 tests, one per requirement from 2
to 8, plus the shapes that make a validator's tests worth anything: a table test asserting each
rule's exact dotted path, cross-type misplaced-key pins, hand-mutated non-vacuity cases that
each start from a *valid* config and break exactly one rule, the four-gate-name pin against the
workflows' constants, the reserved-exception pin (they exist, subclass correctly, none is
raised), an import-thinness pin, a purity test showing the declared block is unmutated, and an
example-config case.

**`docs/schema/aidw-config.schema.json`** replaces the previously permissive `chains` node with
a fixed object — `$defs` for chain, inputs, the three step types, `script` and `requires`, with
`additionalProperties: false` at every level — so schema and validator express the same
contract. Crucially, `script.artifacts` there carries **only a description and no constraint**,
keeping the prompt's requirement-6 boundary: describing the key must not become a rule that
rejects an artifact declaration early. **`docs/target-repo-config.md`**'s `chains` row now names
`aidw/chain_registry.py` as the block's implementation, states the fail-closed dotted-path
refusals and records that the validator is not yet wired into the loader, keeping the `C3.1`
and `docs/chain-contract.md` mentions its drift test pins. **`design.md` §17** gains one row —
Z41 — recording the implementation and its prompt-fixed decisions: reserved exceptions, the
`artifacts` boundary, the second-discriminator refusal, the free-form `gate` name, the
token-marker rule and the deliberate gate-name copy.

Two knock-on edits follow: in `tests/test_target_config.py` the schema test that asserted the
*permissive* `chains` node is re-baselined onto the tightened `$defs` shape, including the
`artifacts`-is-description-only boundary; and in `tests/test_design_doc.py` the Z40 pin is
narrowed from a bare row *count* to Z40's own `env:`-literal evidence, because Z41
legitimately adds a second `07-C3.1` row. The second sits outside the prompt's Deliverables
list and is recorded as a deviation.

## 4. What it deliberately did not do

The task stops at validation, on purpose, and the boundaries are worth stating so no omission
reads as an oversight. **`args:` keys** are not validated against each workflow's `run()`
signature: `load_chains` accepts a `workflows` parameter as the seam C3.2 consumes for
`inspect.signature`, but C3.1 accepts it and never uses it. There is **no CLI surface** — no
`aidw run --list`, no `--set` parsing or type coercion, no positional arguments (C3.3) — and
**`aidw doctor`** neither loads chains through this validator nor warns about unattended gates
(C3.4). Nothing executes: no chain engine, no `run_chain`, no chain record, no gate or script
dispatch, no resume or `from`, and `aidw/workflows/run.py` is not deleted (C4/C5/C6/C7).

At the rule level, `script.artifacts` is accepted verbatim and **not** validated — in the
validator and in the schema alike — because its shape belongs to C5.2 ("the script contract
validation from C3.1 completed here"); validating it now would pre-empt that task. `gates`
*values* and the protected-gate rule are C5.3's, so only the key set is checked.
`aidw/target_config.py` is untouched — `TargetConfig.chains` stays the verbatim declared value
per Z38 — and no resolvers are built, since a well-formed token with an absent value is the
engine's exit 4 case. Finally, no commit, push or pull request was made; delivery belongs to
the `/pr` stage.

## 5. Verification

Verification is recorded against tree `bb86a6eaad9b`, with every `aidw gate run` scoped by the
same `--ignore` list for the documents other stages write. Install passed (`uv sync --frozen`,
`Checked 19 packages`), the wheel and sdist build passed (`aidt-1.7.0`), `aidw doctor` passed
with `25 checks: 0 failed, 2 warning(s)` — the warnings being a dirty working tree and an absent
`.mcp.json`, both pre-existing — `aidw agents validate --strict` passed with 11 agent configs
and no errors, `aidw prompts check` passed with no errors, and `git diff --check` reported
nothing.

The full test suite passed: **`2903 passed in 58.75s`**. That outcome is a **recorded gate
citation, not a fresh invocation by the recording stage** — `aidw gate run suite` printed
`reused: gate 'suite' passed for tree bb86a6eaad9b … by stage 'update-traceability'`, with the
identical `--ignore` scope, so no second suite run was paid for. Because the outcome is a
citation rather than a local run, no per-file breakdown exists: `tests/test_chain_registry.py`
and `tests/test_target_config.py::test_json_schema_chains_property_is_permissive_until_c3_1`
are **not separately counted**; they are inside the cited passing run, and no second run was
bought to manufacture counts.

All task-specific gates are marked ✅ **covered by the cited full-suite run**, each attributed
to named tests: one issue per rule with the exact dotted `source`; frozen models, fail-closed
return shape, purity and import thinness; the reserved exceptions existing and never raised; the
four gate names pinned against the workflows' constants; the loader's `schema_version: 2` gate
not being re-checked; and the tightened `chains` schema node matching the validator. The build
results also record a `python3 -c` inspection of the tree confirming that
`script.properties.artifacts` has no `type` key, only its `description` — the point that
distinguishes this tree from the earlier one.

That earlier tree is worth stating plainly rather than swallowing. The build results record
that this is a **re-run of the recording stage**: an earlier gate run on tree `2ca6f695d59a`
recorded one suite failure in
`tests/test_target_config.py::test_json_schema_chains_property_is_permissive_until_c3_1`
(`script.artifacts` carried a `type: object` the boundary forbade). On the current tree that
node carries only its description and the whole suite passes — and the build results state that
**nothing in this recording stage changed code or tests to achieve that**. The current record is
therefore a pass; the earlier failure remains recorded in this document's own history and is not
attributed to any fix made during recording.

Two outcomes remain honestly incomplete rather than green. **Lint is `unverified`**: this repo
configures no lint, formatter or type-checker (`AGENTS.md`: "`pytest` is the only
verification"), so there is no command to run. **The `git status --porcelain` deliverable check
is `unverified` as stated**: `tests/test_design_doc.py` and
`docs/task-prompts/07-C3.1-prompt.md` also differ, the former recorded in Z41 and the latter
created by the workflow's own prompt stage.
