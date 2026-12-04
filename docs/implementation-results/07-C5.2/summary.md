# Summary — 07-C5.2: Add the `script` step type

This summary reads `build-results.md` in this directory. Every fact and every verification
outcome below comes from that document or from the task prompt at `paths.task_prompts_dir`;
nothing here is a second result, and no command was run to write it.

## 1. The problem it was solving

A chain could declare three step types, but only `workflow` and `gate` reached the engine.
`docs/chain-contract.md` §10 carried a **temporary** exit-2 row: a chain declaring a `script` step
in a build that cannot dispatch it prints one message naming the step, its type and the task that
lands it, and runs nothing. 07-C5.2 was that task — the third and last chain step type, and the
entry that closes the step-type epic.

The gap was more than one missing branch. §3.3 already specified the whole execution model — a
declared argv list with no shell, a `cwd` resolved from `control_worktree`/`task_worktree`/
`pr_worktree`, an environment **allowlist** rather than a passthrough, captured `stdout`/`stderr`,
declared `artifacts` resolved against `cwd` and exposed to later steps as typed `path` tokens, and a
non-zero exit passed through unchanged. None of it took effect, so a repo needing a component AIDT
does not model — initialising a codebase index is the motivating case, §3.4 — had nowhere to put it
and was told instead that its chain was undispatchable.

Two rules neither the contract nor Z57 settled were settled by the owner before implementation
rather than guessed at in code: **`cwd` is required** on every `script` step (owner decision 1), and
**each of the four reserved environment names has one fixed value** (owner decision 2). Both are
recorded in `design.md` §17 Z58.

## 2. The core idea

The central decision is that a `script` step's outputs are **recorded, not recomputed**. The step
resolves its declared artifacts against `cwd` once, writes them onto its `chain.json` row under an
additive `artifacts` key (`null` until it runs), and the `step` token family resolves
`<step>.output.<name>` by reading that recorded map. Z57 (a) chose the record over exposure-only
because the record is the chain's provenance: a resumed chain must be able to show the paths a
skipped step produced without recomputing them, and recomputing `cwd` at consume time could
disagree with the record while doubling `pr_worktree`'s single costly `gh pr view`.

Two supporting boundaries make the rest follow. `run:` is invoked as an argv list with
`shell=False`, `shlex.join` being display-only, so §3.3's injection surface stays closed because no
shell string is ever constructed. And the child environment is exactly `SCRIPT_ENV_RESERVED`'s four
names plus the declared `env:` pairs, never `os.environ`, because an inherited environment would
leak the operator's credentials into a repo-defined script (`AGENTS.md`'s no-secrets rule).

Requiring `cwd` rather than defaulting it to `control_worktree` is the other decision worth naming,
since it is a reversal of convenience. A default would have made the artifact base and the recorded
`path` provenance depend on a rule the author never wrote; requiring it keeps §3.3 byte-identical
and moves the failure to load time, where an undeclared `cwd` is one exit-2 issue. The four reserved
env values are likewise fixed per name so a name means one thing across seams: the slugged state
root would double-suffix in a nested `aidw`, so the pre-slug base is used, and the chain run id is
the only identity naming a record that exists at that moment.

## 3. What was built, piece by piece

**Dispatch in `aidw/workflows/chain.py`** is the heart of it. A `script` step spawns its argv list
with `shell=False` and captured streams, writes `stdout`/`stderr` to per-step files beside
`chain.json`, and returns a non-zero exit unchanged after the row is recorded — §10 forbids
rewriting a step's code. The stream filenames strip path separators, so a capture cannot escape the
record directory. A launcher `OSError` becomes a `failed` row at `EXIT_REFUSED` rather than a
traceback, because §10's exit set is closed, and captured streams decode with `errors="replace"` so
invalid UTF-8 cannot raise mid-chain.

**The `cwd` seam** maps `control_worktree` to `repo.root` and sends the other two through
`aidw.discovery`. A `DiscoveryError` is exit 4 with the row left `planned`, so an unresolvable
worktree is a preflight refusal, not a half-run step. The planned variant renders `pr_worktree` —
and an absent task worktree — as `unknown (dry-run)` *before* any resolution, which is what keeps a
plan at zero `gh` calls.

**The environment builder** assembles exactly the four reserved names plus declared pairs, with the
values owner decision 2 settled, and the pinned tests assert those values per name rather than
merely the key set, so a divergent guess cannot pass a set-equality check.

**Artifacts and the `step` family** are the payload of the core idea. The declared map is resolved
once against `cwd`; the row's `artifacts` is `null` until the step runs and a `{name: path}` map
afterwards at the same `CHAIN_SCHEMA_VERSION`, since §8 permits an additive key without a version
bump. `RESOLVERS["step"]` takes the binder's `("step", step_id, key)` form and reads a frozen
`ChainContext.artifacts` field, rebuilt with `dataclasses.replace` after each script step, raising
`UnresolvableToken` for an unrecorded step, an undeclared key, or a recorded path that no longer
exists. That single refusal path is what makes `args:` and `requires:` reach the same exit 4, so no
silent empty path exists. A plan renders the token as `unknown (dry-run)`.

**Validation in `aidw/chain_registry.py`** guards both halves of an artifact declaration.
`_parse_script` gains the `cwd`-absent branch beside its enum check, so requiredness is one issue on
`chains.<chain>.steps[i].cwd`. `_check_script_artifacts` refuses, per artifact, a non-mapping, a
non-string or empty name, a name `_is_name` rejects, and a value failing `_is_artifact_path` — the
structural equivalent of `ARTIFACT_PATH_PATTERN`, since the module cannot import `re`. The name rule
is the one that makes §3.3's "name-shaped" requirement real: a name that could never be carried by
an atomic `<step>.output.<name>` token is a config defect, never an absent value. `_check_step_tokens`
now carries each earlier `StepDefinition` instead of just its type, so a `<step>.output.<key>`
naming an artifact its producer never declared is exit 2 while a declared-but-absent file stays
exit 4 — the distinction §5.3 draws between an unknown key and an unmet value.

**The record and its constants.** `aidw/state.py` gains a row-only `ChainStepRow.artifacts` seat,
deliberately not in `_ATTEMPT_FIELDS`, so a resume reads the row rather than repeating the map.
`aidw/paths.py` gains `REPO_ROOT_ENV_VAR` beside the three existing env-name constants, each
documented with the value a chain script step receives; `SCRIPT_ENV_RESERVED` stays a literal tuple
in `chain_registry` so that module's pinned AST import set (`aidw.config` + `aidw.stage_registry`)
is not widened.

**The documents land with the code, not after it.** The schema's `artifacts` node carries the value
pattern via `additionalProperties` **and** a `propertyNames` name pattern mirroring `_is_name`, with
`$defs.script.required` becoming `["run", "cwd"]` in the same change, because the node mirrors the
validator. §10 loses its temporary `script` row, §3.3 and §12 keep the phrases
`tests/test_design_doc.py` pins, and §17 gains the Z58 implementation row recording decisions 1 and
2 — including, as the build results describe it, how the artifact-name gap was found and closed in
this run. The roadmap entry's checkbox was flipped by the `update-roadmap` stage, not by the
recording stage.

**The retirement is a deletion, not a disable.** `DISPATCHABLE_STEP_TYPES`, `STEP_TYPE_OWNER`,
`undispatchable_step`, `MESSAGES["unsupported"]`, `TOKEN_FAMILY_OWNER` and `_no_resolver_reason`'s
owner branch are all unreachable once every type dispatches and every family resolves, so they are
removed rather than left dead. The operator-visible outcome line reuses `MESSAGES["step"]` and
`["step_failed"]` with `script` in the workflow column, and `MESSAGES["script_plan"]` prints the
joined argv, the `cwd` and every environment addition.

**The tests carry the shape.** A new `tests/test_chain_script_step.py` proves the boundaries:
argv without a shell, `cwd` per token including requiredness, the four env values per name, artifact
value *and name* shapes, recording, the `step` family, failure propagation, a spawn-free dry run,
and a pin on the Z58 row. Five suites are re-baselined — `test_chain_workflow.py` for
dispatchability, the retired surface and `RESOLVERS.keys() == {"input", "builtin", "step"}`;
`test_chain_registry.py` for `cwd` requiredness, artifact shape and names, and step-token
membership, with the four env names pinned against the `paths.py` constants; `test_chain_state.py`
for the additive seat; `test_target_config.py` for the tightened node and `script.required`; and
`test_chain_gate_step.py` for a docstring that described the deleted `STEP_TYPE_OWNER` table, with
its assertions unchanged.

## 4. What it deliberately did not do

The non-goals are decisions with reasons, not oversights. C5.3's per-step `gates:` policy and
protected-gate rule is a separate task and was not started. C6.1's `--resume`/`--from` and attempt
history and C6.2's byte-by-byte pinning of every message and the dry-run plan are later tasks — this
one chooses the `script` message lines and capture filenames but deliberately leaves them unpinned.
Memoization of `script` steps is out of scope per §12, which places it in a later task if ever
needed; a `script` step runs every time the chain reaches it and is never consulted for
verification. No new step type was added, no workflow's `run()` signature was widened, and
`docs/target-repo-config.md`'s `chains` row was not edited because it never claimed the script keys.
Delivery — commit, push, pull request — belongs to the `/pr` stage.

Two scope notes the build results record honestly: `tests/test_chain_gate_step.py` was re-baselined
even though it is not on the task prompt's deliverables list, because its docstring named the table
this task deletes; and `docs/tasks/07 - Configurable chains.md` carries a modified H10 line naming
the `cwd` requiredness (commit `eb9d3bd`) plus the ticked checkbox from the `update-roadmap` stage —
neither edit belongs to the recording stage.

## 5. Verification

Every gate this repository defines was run once against tree `db7d090006fd`, in the workflow's
declared scope. `uv sync --frozen` passed (`Checked 19 packages in 0.46ms`, gate `sync`).
`uv run --frozen pytest` passed with `3140 passed in 58.41s` (gate `suite`) — recorded as **cited,
not re-run**: `aidw gate` reported `reused: gate 'suite' passed for tree db7d090006fd … by stage
'update-traceability'` for the identical command and `--ignore` scope, so the outcome rests on that
run's own recorded observation of this same content rather than a second execution.
`uv run --frozen aidw doctor` passed with `26 checks: 0 failed, 2 warning(s)`; `uv run --frozen aidw
agents validate --strict` passed with `11 agent config(s): 0 error(s), 0 warning(s)`; and
`uv run --frozen aidw prompts check` passed with `resolved repo prompts: 0 error(s),
0 warning(s)`. `git diff --check` passed with no output and exit 0.

Two rows are **unverified**, and stay so with their recorded reason. There is no lint gate because
this repo configures no linter, formatter or type-checker, and `AGENTS.md` §Tests names pytest as
the only verification with none to be added. There is no build gate because the gate list in
`AGENTS.md` names no build command and there is no packaging gate to run.

Every task-specific gate is marked covered by that passing suite, with the test names that carry
each one: argv without a shell and the list-form refusal; `cwd` per token with exactly one
`gh pr view`, undeclared `cwd` at exit 2, unresolvable `cwd` at exit 4 without a traceback; the
environment asserted per name with no parent passthrough; artifact **values** — shape, schema
agreement, recording, undeclared-key exit 2 and missing-artifact unmet rather than empty; artifact
**names** formable as atomic `<step>.output.<name>` tokens; non-zero exit passed through with a
`running` row before the subprocess and the final status after, under the lock; the spawn-free dry
run with `unknown (dry-run)` and no `gh` call; dispatchability with the temporary surface retired;
a real `aidw run <chain>` in which a `script` step's artifact reaches a later step and the row's
`artifacts` matches `{<name>: <cwd>/<relpath>}` (a fake `run()` plus a real CLI script-only chain,
no Pi model); and the §3.3/§12 phrases surviving while §10's temporary row is gone.

One historical note is worth carrying rather than hiding. The build results record that an earlier
recording of this branch failed on
`tests/test_chain_script_step.py::test_loader_rejects_artifact_names_that_cannot_form_atomic_output_tokens`,
and that this run supersedes it: `aidw/chain_registry.py` and `design.md` changed after that failure,
outside the `--ignore` scope, so this run re-gated a new tree and the failure no longer reproduces.
The build results are explicit that nothing was fixed by the recording stage itself, and the name
check is now present in both the loader and the schema mirroring it. Per-file counts for the touched
suites are not reported, because the full suite was cited rather than re-run and obtaining them would
require exactly the subset re-run the recording stage forbids.
