# Phase 07: Configurable chains

AIDT ships five workflow orchestrators (`prompt`, `implement`, `review`, `fix`,
`approve-followups`) and, until this phase, three **chains** that compose them:
`task-to-pr`, `review-and-fix` and `prompt-to-fix`, hardcoded in
`aidw/workflows/run.py` plus three `if` branches in `aidw/cli.py`. That hardcoding is not
cosmetic: each chain also carries worktree location, the task-prompt lookup, PR-number
discovery, exactly one unattended gate approval, and one evidence-based graceful exit — none
of it expressible in configuration, all of it duplicated across the three functions
(`task_to_pr` and `prompt_to_fix` repeat the same ~40-line prompt→worktree→prompt-path block).

This phase inverts the relationship. **AIDT ships steps; a target repo defines its chains.**
A step is one whole workflow run, a human approval checkpoint, or a repo-owned executable.
A chain is an ordered list of steps in `schema_version: 2` config, with typed inputs,
declarative bindings to earlier steps' outputs, artifact preconditions, per-step gate policy,
and a chain record that makes a stopped chain resumable. AIDT then owns no chains at all,
which removes the question "how do I override AIDT's chain?" — there is nothing to override,
and `chains.example.yaml` ships as copy-paste reference rather than as behaviour.

Nothing about stages moves. The stage registry, `workflows.<name>.stages`, the five workflow
signatures, decision I1/I2/H3.3 and every gate stay exactly as they are; this phase adds a
layer above them and deletes the layer that duplicated them.

Ordering below is the suggested implementation order; the roadmap has no dependency graph, so
prerequisites are named in each entry's `Notes`.

```bash
uv run aidw tasks --phase 07
uv run aidw prompt 07 C1 C1.1     # then implement, test, review, PR
```

Parser guard (run after any edit to this file — a missing period after the task id silently
collapses every id and breaks `aidw prompt`):

```bash
uv run python -c 'import pathlib; from aidw.roadmap import load_tasks; t=load_tasks(pathlib.Path("docs/tasks"), "[0-9]* - *.md"); assert t, "no tasks parsed"; bad=[x.task for x in t if "." not in x.task]; assert not bad, f"MISPARSE: {bad}"; print(f"{len(t)} tasks, none collapsed")'
```

Roadmap validator (format errors with file/line/rule):

```bash
uv run aidw tasks --validate
```

The gates every task must keep green (from the repo AGENTS.md, quoted not re-defined):

```bash
uv sync --frozen
uv run --frozen pytest
uv run aidw doctor
uv run aidw agents validate --strict
uv run aidw prompts check
```

### Vocabulary fixed before any task

These names are settled and every task below uses them verbatim. Task C1.1 writes them down;
a later task that needs to change one amends C1.1's document in the same PR rather than
inventing a synonym.

| Term | Meaning |
|---|---|
| **step** | one element of a chain: a whole workflow run, a human approval checkpoint, or a repo-owned executable |
| **chain** | an ordered list of steps declared in `<aidw_dir>/config.yaml` under `chains:`. No chain ships with AIDT |
| **`workflow` step** | runs one of `prompt`, `implement`, `review`, `fix`, `approve` (the `aidw approve-followups` command) |
| **`gate` step** | a standalone human approval checkpoint (`aidw/gates.py`), not a verification command |
| **`script` step** | a repo-owned executable invoked out-of-process; not memoized |
| **token** | an atomic, typed reference (`$input`, `<step>.output.<key>`, or a built-in such as `task_worktree`). Never an expression |
| **precondition** | a declared token a step requires; unmet is `fail` (exit 4) by default or `end` (exit 0) |
| **chain record** | `<state root>/<repo-slug>/chains/<chain-run-id>/chain.json` — per-step status, exit code, produced run id, resolved args |

Step types are **hardcoded** in AIDT; a repo cannot declare a type. The escape hatch for new
behaviour is a `script` step, never an in-process plugin.

### Phase exit criteria

- `aidw/workflows/run.py` is deleted; no chain is hardcoded anywhere in `aidw/`.
- The three historical chains exist only as entries in `chains.example.yaml` and in this
  repo's own `docs/aidw/config.yaml`.
- `aidw run --list`, `aidw run <chain> --set k=v`, `--resume`, `--from <step-id>` and
  `--dry-run` all work against a chain declared purely in config.
- `docs/chain-contract.md`, `docs/target-repo-config.md` and `docs/workflow-stages.md` are
  drift-checked against the code they describe.
- All five gates green, including in this repo with its own `aidw.config.yaml`.

## Epic C1: Design of record

The phase changes a contract three documents currently describe differently, and
`design.md` §8.6 states "Chains are code, not configuration" as an explicit rule. The new
design must exist before code so that the vocabulary, exit codes and authority rules are
decided once rather than negotiated seventeen times.

- [x] **C1.1. Write the chain contract and shrink design §8.6 to a pointer** (Design 8.6, Design 12, Design 14, Design 17)
  - Done when: the chain contract document exists (at the path named in Deliverable) and covers, for each step type, its execution model, its record, and its failure semantics; the token vocabulary with its resolution rules (typed, atomic, earlier-steps-only); the exit-code table (step non-zero, unmet precondition 4, denied gate 3, `on_unmet: end` 0, usage 2); the `--resume`/`--from <step-id>` rule including "never forwarded into a workflow"; the gate-authority rule (only `approve-followups` approvable by config unless `allow_unattended_gates: true`, which `aidw doctor` warns about); and the statement that a `script` step is not memoized while verification gates remain inside workflows. `design.md` §8.6 is reduced to the invariants the chain layer must preserve — I1 (exactly one gate a chain approves), I2 (a review that published nothing ends the chain at exit 0), H3.3 (exactly one roadmap tick per cycle) — plus a pointer to the new document, and §17 gains one row per decision below, each naming this doc's section. `tests/test_design_doc.py` asserts the pointer and that each new §17 row names the contract document. No production behaviour changes. Five gates green.
  - Deliverable: `docs/chain-contract.md` (new); `design.md` §§8.6, 14 (the `aidw run` usage line), 17; `tests/test_design_doc.py`; `docs/target-repo-config.md` line 80's promise that `workflows:` lets "a repo add its own workflow" withdrawn (the registry never allowed it, and script steps are the honest answer).
  - Tests: `tests/test_design_doc.py`, `tests/test_target_repo_config_doc.py`.
  - Notes: First task; it fixes the vocabulary every later task implements. Claim decision rows as the **next free `Z` numbers** rather than hardcoding a future number in this roadmap — the repo's own precedent is `test_s1_2_design_sections_and_next_free_decision_row_are_recorded`. Expect roughly nine rows: step types and their hardcoding; the chain record and resume semantics; typed inputs and `--set`; tokens and the no-expressions rule; `args:` validated against the workflow signature; precondition `on_unmet`; per-step gate policy with the protected-gate rule; config discovery via the pointer; schema v2 and its `chains:` gate.
  - Notes (cont.): Two citation traps, because the cited-spec preflight runs before authoring and never guesses. (a) **A document the task itself creates cannot be cited**: a bare filename token in the task line or `Done when` must resolve *now*, so name the output in prose there and keep the exact path in `Deliverable`, which the preflight does not scan — that is why this entry says "the chain contract document" rather than its filename. (b) **A basename that is not unique under the target root cannot be a doc ref**: this repository carries several `AGENTS.md` files under `agents/` and more than one `README.md` (a stale copy under `.pytest_cache/` counts, and `_locate_doc` does not prune it), so refer to those in prose and cite `design.md` sections or `EXTRACTION.md §N` instead. Also note that `Design 3.4`/`3.5`/`3.11` do not exist — design.md §3 stops at 3.3 and those numbers belong to `EXTRACTION.md`.

## Epic C2: Config location and version

`<target>/aidw/config.yaml` is hardcoded (`aidw/target_config.py:1551`), and this repo's
package **is** `aidw/` — so dogfooding a config means putting it inside the shipped wheel.
The pointer file solves that generally (a monorepo wants the same), and schema v2 gives the
`chains:` key a legible refusal on an older toolkit instead of "unknown key `chains`".

- [x] **C2.1. Locate the aidw directory through an optional root pointer** (Design 12.1, Design 17, EXTRACTION.md §3.4)
  - Done when: a `<target>/aidw.config.yaml` declaring `aidw_dir: <dir>` makes `<dir>/config.yaml` the target config, `<dir>/prompts/` the prompt-shadow directory, and `<dir>/agent-configs/` the default for `paths.agent_configs_dir`, **materialised during resolution as a resolved leaf whose `source` is `default`** — so `validate_paths` and `agent_configs_override` both see it with no signature change and a missing `<dir>/agent-configs/` is the ordinary `paths.agent_configs_dir` read-path `ERROR` — while with no pointer the leaf stays unset and the no-pointer `ResolvedConfig` stays byte-identical (so `config_hash` does not move and `EXPECTED_DEFAULTS["agent_configs_dir"] == "unset"` stays green); a pointer naming a directory or config that does not exist is an error naming both the pointer file and the missing path, with no fallback to the default location; a repo with neither the pointer nor `aidw/` resolves toolkit defaults byte-identically to today; `aidw doctor` prints the resolved config path and its provenance (`pointer`, `default`, `absent`); `--repo`, `$AIDW_REPO` and the cwd walk-up are unchanged; `docs/target-repo-config.md` documents the pointer and a drift test pins it; five gates green.
  - Deliverable: `aidw/paths.py` (aidw-directory resolution beside `TargetRepo.resolve`), `aidw/target_config.py` (`resolve_config_path`, `load_and_resolve`, `agent_configs_override`, and the additive keyword-only parameter on `resolve_config` that supplies the pointer default so the leaf resolves with `source=default`), `aidw/runner.py` (`resolve_prompt`'s shadow level), `aidw/doctor.py` (provenance line and refusal), `docs/target-repo-config.md`, and the tests below. `aidw/config.py` is **not** a deliverable: it consumes the caller-resolved `override_dir` and already refuses a missing directory, so it needs no change.
  - Tests: `tests/test_paths.py`, `tests/test_target_config.py`, `tests/test_doctor.py`, `tests/test_prompt_resolution.py` or the nearest existing prompt-resolution suite, `tests/test_target_repo_config_doc.py`.
  - Notes: The pointer relocates the **whole convention** (config + prompts + agent-configs), not just the config file, because a half-relocated convention reintroduces exactly the "shadow prompts inside the package" problem this task exists to avoid. Keep the pointer schema to one key so it can never grow into a second config. `aidw doctor`'s provenance line is what makes a surprising resolution debuggable. The mechanism in the Done-when is settled because it is not free: `validate_paths` iterates `READ_PATHS` and `continue`s on an unset leaf (`_resolved_path` returns `None`), and `agent_configs_override` skips identically, so a pointer default wired only through `agent_configs_override` would make `load_all` refuse while `validate_paths` stayed silent. Threading the aidw dir into `validate_paths` is the wrong fix — it changes a signature and pulls in `aidw/workflows/prompt.py:2775`, which is not a deliverable.

- [x] **C2.2. Raise the target-config schema to version 2 and gate `chains:` on it** (Design 12.5, Design 17, EXTRACTION.md §3.11)
  - Done when: `SUPPORTED_SCHEMA_VERSION` is `2` and the refusal stays a `>` comparison, so a `schema_version: 1` file without `chains:` loads exactly as today and a `schema_version: 3` file is refused with the existing message; a file declaring `chains:` without `schema_version: 2` is refused with one error naming the key, the declared version and the required one; `aidw doctor` reports the mismatch; `docs/target-repo-config.md`'s version table documents v2 and why the bump exists; five gates green.
  - Deliverable: `aidw/target_config.py` (`SUPPORTED_SCHEMA_VERSION`, `check_compatibility`, the `chains:`-requires-v2 rule), `aidw/doctor.py`, `docs/target-repo-config.md`, and the tests below.
  - Tests: `tests/test_target_config.py` (v1-with-chains refused, v1-without-chains accepted, v3 refused, unset accepted), `tests/test_doctor.py`, `tests/test_target_repo_config_doc.py`.
  - Notes: The bump is for legibility, not safety — unknown keys are already errors at every level (`target_config.py:37`), so a v1 toolkit refuses a `chains:` file either way. The version gate earns its keep by preventing a file from claiming v1 compatibility while depending on v2 semantics. Depends on C2.1 for the discovery path that reads `schema_version` from the relocated file.

## Epic C3: The chain contract in code

Before an engine can run a chain, the chain has to be loadable, validatable and inspectable,
and invalid config has to fail at exit 2 before any run record exists — the same shape
`validate_stage_list` (D12/D13) and `declared_stage_issues` (E4.5b) already established for
stages.

- [x] **C3.1. Add `aidw/chain_registry.py`: chain and step types plus the fail-closed validator** (Design 12.1, Design 12.2, Design 17, docs/chain-contract.md §3)
  - Done when: a frozen `ChainDefinition`/`StepDefinition`/`ChainInput` model exists with a pure `load_chains(config, *, workflows)` that validates: unknown keys refused at every level (the `chains:`-requires-`schema_version: 2` gate stays the **loader's**, Z38 — `load_chains` must not re-check it); each step declares exactly one of `workflow`/`gate`/`script`; `id` present and unique within its chain; `workflow` names a key of `stage_registry.DEFAULTS` (`approve`, not `approve-followups`); `inputs` types are drawn from `string`/`int`/`bool`/`path` with `default` type-checked against its declared type; `requires` entries are the contract's mappings — one known token or built-in under `token:` with an optional `on_unmet` in `{fail, end}` — and any other key inside an entry is refused; `cwd` is declared by `script` steps only and is one of `control_worktree`/`task_worktree`/`pr_worktree`; `gates` names are drawn from the closed set of four; a `script` step's `run` is a non-empty list of strings and its `env:` is an allowlisted map of literal strings; every token in an `args:` value or a `requires` entry matches one of the contract's three forms (atomic — an embedded token is refused — and earlier-steps-only); and every violation is one `Issue` whose `source` is the dotted path — `chains.<name>`, `chains.<name>.inputs.<name>`, `chains.<name>.steps[i].<field>`, `chains.<name>.steps[i].requires[j]` — so `format_issues` output is uniform. Pure: no I/O, no workflow import, no mutation. Five gates green.
  - Deliverable: `aidw/chain_registry.py` (new: the types, the validator, `ChainError`/`UnknownChainError`/`ChainFieldError`), `docs/schema/aidw-config.schema.json` (tighten the `chains` node), and the tests below. `aidw/target_config.py` changes only if the block-shape split is resolved in the loader's favour (see Notes); as Z38 records it, `TargetConfig.chains` stays the declared value carried verbatim and the shape belongs to the validator.
  - Tests: new `tests/test_chain_registry.py` (one test per rule, plus a table test asserting every rule reports the exact dotted path, hand-mutated non-vacuity cases, and one case pinning the four gate names against the workflows' `GATE`/`GATE_FIX_PR` constants), `tests/test_target_config.py` (re-baseline `test_json_schema_chains_property_is_permissive_until_c3_1` to the tightened node).
  - Notes: Mirror `validate_stage_list`'s discipline exactly — pure, one `ERROR` per violation, `Issue.source` = the dotted path, never a silently shortened chain. `aidw/target_config.py` must not import a workflow module, so the validator takes what it needs as arguments; `chain_registry` may import `stage_registry` for `DEFAULTS` (that direction already exists). The `requires:` entry shape, the script step's `env:` key and the load-time seat of the token shape rules are fixed by `docs/chain-contract.md` §3.3/§5.2/§6 (design §17 Z40) — implement them, do not invent a second spelling. The four gate names are the one deliberate second copy of the workflows' constants (`chain_registry` may not import a workflow), so pin them in a test. Name a "Gate impact:" line in the prompt (H10): the drift-checked files are `docs/schema/aidw-config.schema.json` (→ `tests/test_target_config.py`) and `docs/target-repo-config.md`'s `chains` row (→ `tests/test_target_repo_config_doc.py`), while no stage id, `when=` token, prompt, agent id or CI gate moves and `uv.lock` is untouched.

- [x] **C3.2. Resolve `args:` against the real workflow signature** (Design 8.6, Design 17, docs/chain-contract.md §4.2)
  - Done when: every `args:` key on a `workflow` step is validated at load against that workflow's `run()` keyword parameters (via `inspect.signature`) **minus the engine-supplied set** — `repo`, `aidt`, `workspace`, `approve_all`, `skip_gates`, `deny_gates`, `gate_default`, `dry_run`, `stream` — and a key that is unknown, or known but engine-supplied, is one `ERROR` `Issue` on `chains.<chain>.steps[i].args.<key>` naming the step, the key, the accepted set and, for a refused gate parameter, the `gates:` key that owns it; a change to any workflow's `run()` signature that a chain still satisfies keeps loading, and one it breaks fails a test rather than raising `TypeError` mid-chain; the accepted-key table is derivable in tests without importing a workflow module into the config layer; a `workflow` name absent from the injected `workflows` mapping raises `ChainFieldError` rather than producing a config `Issue`. Five gates green.
  - Deliverable: `aidw/chain_registry.py` (signature extraction + validation, with the workflow modules injected by the caller), `docs/chain-contract.md` §4.2 (the engine-supplied exclusion), `design.md` §17 (the row recording it), and the tests below.
  - Tests: `tests/test_chain_registry.py` (unknown arg refused; each engine-supplied arg refused, with the `gates:` pointer where one exists; every workflow's accepted-key set pinned against its real `run()` signature; a synthetic signature change fails; a missing `workflows` entry raises `ChainFieldError`; and the re-baselines the current fixture needs — `VALID_CHAINS` to signature-valid `args:`, `_load` to a real injected mapping, `test_the_workflows_seam_is_accepted_and_deliberately_unused` to the now-used seam, and `test_an_args_literal_is_not_treated_as_a_token` to keys `implement.run()` accepts, and `test_the_module_imports_only_config_and_stage_registry` to admit `inspect` to its AST import set), `tests/test_plan_stages.py` only if the seam turns out to touch it (today it does not).
  - Notes: This is the drift-sensitive part: the validation is a *feature* (a workflow signature change is caught at load time instead of mid-chain) but it couples the schema to five signatures, so pin the accepted-key sets in a test that fails loudly. Keep the extraction in one function so a workflow adding a parameter is a one-line test update. The excluded set is **derived, not curated** — the contract already assigns those values elsewhere: the three roots are resolved by the engine and no token form can produce a `TargetRepo`/`ToolkitPaths`/`WorkspacePaths` (§5.1), the four gate parameters are compiled from a step's `gates:` policy (§7.2, §7.3), and `dry_run`/`stream` belong to the invocation (`--dry-run` on the chain, the global `--verbose`); a key that could set one would either collide with the engine's own keyword or reach a gate outcome §7.3 and §8.6 I1 promise is impossible. Refused = that set intersected with the workflow's own parameters, so a workflow that lacks a name (`review` has no `skip_gates`) needs no special case, and a signature that *grows* a caller-supplied parameter fails the pin test instead of silently exposing it. The missing-mapping case is a caller bug, not config: `ChainFieldError`, never an `Issue`. Gate impact (H10): no prompt, agent id, `when=` token, stage id or CI gate moves; `docs/schema/aidw-config.schema.json`'s `args` node stays an unenumerable object and `docs/target-repo-config.md`'s `chains` row never claimed `args` keys; this PR adds one paragraph to `docs/chain-contract.md` §4.2 (its heading is pinned by `tests/test_design_doc.py`) and the `design.md` §17 row, and re-baselines `tests/test_chain_registry.py`'s shared fixture.

- [x] **C3.3. Add `aidw run --list` and typed `--set` input parsing** (Design 14, Design 17, docs/chain-contract.md §4.1)
  - Done when: `aidw run --list` prints every configured chain with its declared inputs, each input's type and whether it is required, in declaration order — the order the `chains:` mapping declares, which `load_chains` returns — never alphabetical and never otherwise re-sorted, and exits 0; `aidw run --list --json` emits exactly `{"chains": [{"name": …, "inputs": [{"name": …, "type": …, "required": …}]}]}`, the same content and order as the text form (`default` is printed by neither); `aidw run <chain> --set k=v` is the only way to supply chain inputs; an unknown input name, a value that does not parse as the declared type, or a missing required input is a usage error (exit 2) naming the chain, the input, the value and the expected type, before any chain record exists; `bool` accepts `true/false/yes/no/1/0` and refuses anything else; a `path` input resolves against the control worktree and must exist; the chain name is the only positional argument accepted, positional arguments carrying inputs are **not** accepted, and the three legacy chain names keep their `phase epic task` positional form until C7.1 removes them. Five gates green.
  - Deliverable: `aidw/cli.py` (`run` command rewritten: `--list`, repeatable `--set`, the chain name as the only positional), `aidw/chain_registry.py` (input parsing/coercion), `aidw/chain_wiring.py` (new: the one five-module `workflows=` mapping), and the tests below.
  - Tests: `tests/test_cli.py` (list text, the `--json` shape, declaration order, the legacy names not leaking into `--list`, unknown chain, every `--set` refusal path, exit codes), `tests/test_chain_registry.py` (coercion table per type).
  - Notes: `--set` is the single input channel by decision (design §17 Z44); resist adding per-input flags later (that is how `run` grew fourteen options). Positional arguments carry no inputs, but `<chain>` is positional and the three legacy names keep their `phase epic task` form until C7.1 — the epic C7 intro ("Until C7.1 lands, `run.py` and the new engine coexist") is the constraint, so do not delete the legacy dispatch or break `tests/test_run_workflow.py` here. Until C4.2's engine exists, an invocation whose inputs parse refuses at exit 2 with one message naming C4.2 (`docs/chain-contract.md` §10 carries that as a temporary row); build the `workflows=` mapping once in `aidw/chain_wiring.py`, never inside `chain_registry` (its import set is pinned) and never in `cli.py` (doctor cannot import cli). The `--list` output is the discoverability replacement for the three chains that used to be in `--help`, so it must be complete, not best-effort; this repository has no `aidw.config.yaml` until C7.2, so the list tests build their own target config. Depends on C3.1.

- [x] **C3.4. Validate chains in `aidw doctor` and warn on unattended gates** (Design 6, Design 17, docs/chain-contract.md §7.3)
  - Done when: `aidw doctor` loads the target's `chains:` through the C3.1 validator and reports each violation as an error with its dotted path, and reports an empty or absent `chains:` as a normal state (not a warning); a chain that approves any gate other than `approve-followups` produces one WARN naming the chain and the gate, with the repo-wide `allow_unattended_gates: true` named as the way to accept it (the key this task adds beside `chains:`, `schema_version: 2`-gated per design §17 Z47); doctor's exit code stays 0 for warnings and non-zero for errors, matching its existing contract; five gates green.
  - Deliverable: `aidw/doctor.py`, `aidw/chain_registry.py` (the protected-gate predicate, shared with C5.3 so the warning and the runtime rule cannot drift), `aidw/target_config.py` (`TOP_LEVEL_KEYS`), `docs/schema/aidw-config.schema.json` (the top-level `allow_unattended_gates` node), `docs/target-repo-config.md` (its field-inventory row and `EXPECTED_DEFAULTS` entry — one change with the loader key and the schema node, design §17 Z47), and the tests below.
  - Tests: `tests/test_doctor.py`, new `tests/test_chain_registry.py` (the protected-gate predicate), `tests/test_target_config.py` (the key's `schema_version: 2` gate, mirroring C2.2's `chains:` cases, and its acceptance at v2), `tests/test_target_repo_config_doc.py` (the field-inventory and `EXPECTED_DEFAULTS` re-baseline).
  - Notes: One predicate, two consumers — doctor warns with it and the engine refuses with it. Depends on C3.1. Gate impact (H10): `aidw doctor` gains one `chains` check line and its WARN/FAIL accounting, so `tests/test_doctor.py` gains the new cases and `tests/test_chain_registry.py` the predicate cases; the `allow_unattended_gates` key moves `aidw/target_config.py`'s `TOP_LEVEL_KEYS`, `docs/schema/aidw-config.schema.json` and `docs/target-repo-config.md` together, re-baselining `tests/test_target_repo_config_doc.py` and `tests/test_target_config.py`. No stage id, `when=` token, prompt, agent id or CI gate moves, `docs/workflow-stages.md` does not move, and `uv.lock` is untouched.

## Epic C4: The engine

The engine replaces `aidw/workflows/run.py`. It executes steps in order, binds each step's
arguments from typed tokens, stops at the first non-zero, and records what happened so a
stopped chain can be resumed.

- [ ] **C4.1. Add the chain record artifact** (Design 9.1, Design 9.2, Design 17, docs/chain-contract.md §8)
  - Done when: a chain run creates `<state root>/<repo-slug>/chains/<chain-run-id>/chain.json` before its first step, with a schema version, the chain name, the chain run id, the resolved inputs, and one row per step carrying `id`, type, status (`planned`/`running`/`succeeded`/`failed`/`skipped`), timing, exit code, the workflow `run_id` the step produced (when any) and the resolved `args`, with a seat for the gate decision or skip reason a later step type records (additive, `null` until C5.1/C5.2); the row is updated after each step under the state lock so a killed process leaves an accurate record; a `running` row left by a killed process is not treated as success; `--dry-run` writes no chain record and creates no directory; the record's planned form (`create_chain_run`'s no-write sibling, per `state.planned_run` and design §9.4) writes nothing and creates no directory, and the end-to-end `--dry-run` assertion belongs to C4.2's engine; the record is machine-local and never committed. Five gates green.
  - Deliverable: `aidw/state.py` (chain-record dataclasses, `create_chain_run`, `save_chain`, `load_chain`, beside `create_run`/`save`/`load` and reusing the same lock convention), `design.md` §17 (the row recording the record's schema, its own schema-version constant and the chain run id's grammar), and the tests below.
  - Tests: new `tests/test_chain_state.py` (create, save, load, a partial record, a killed `running` row, dry-run creates nothing), `tests/test_lock.py` if the lock seam moves.
  - Notes: This is the one new on-disk artifact in the phase, so it carries the schema discipline: additive fields default to `None`, a version key exists from day one, and nothing reads the record to derive run state that `runs/` already owns. Resolved `args` are recorded for provenance — a resumed chain must be able to show what the failed attempt actually ran with. The record's `schema_version` is its **own** constant, never `state.SCHEMA_VERSION`: `load` refuses `!=` (`aidw/state.py:672`), so a later chain-record bump must not be able to invalidate every `state.json`. The lock is `<chain dir>/chain.json.lock` by the `state.json.lock` convention (`aidw/state.py:50`), which means either widening `state_write_lock` with a keyword default or recording why the name stays. The chain run id reuses `new_run_id` (`aidw/state.py:105`) so the leading `<utc-stamp>` keeps `latest_for_branch`-style newest-record selection working for C6.1. "Never committed" is the bare+sibling layout's property, not a `.gitignore` guarantee: `runs/` is ignored and `chains/` is not (`.gitignore:4`), and the single-checkout fallback puts the state root inside the working tree (`aidw/paths.py:585-602`).
  - Gate impact (H10): no stage id, `when=` token, config key, prompt, agent id or CI gate moves; `docs/schema/aidw-config.schema.json` is the config schema and stays untouched, no drift-checked document moves, and `uv.lock` is untouched. `tests/test_chain_state.py` is new; no existing suite is re-baselined.

- [ ] **C4.2. Run `workflow` steps: ordering, bindings, stop-on-nonzero, exit codes, dry run** (Design 8.6, Design 10, Design 17)
  - Done when: `aidw run <chain>` executes a chain's **`workflow`** steps in declared order, calling each workflow's existing `run()` with keywords resolved from the chain's typed inputs and earlier steps' tokens, and returns the first non-zero exit code unchanged; the chain prints one line per step naming the step id, the workflow and its outcome; a step whose `args` cannot resolve stops the chain at exit 4 with a message naming the step, the token and why; `--dry-run` prints the ordered plan (step id, type, workflow, resolved arguments or `unknown (dry-run)` for anything needing the network), spawns nothing, writes no record, and exits 0; the chain holds no worktree lock and each workflow keeps acquiring and releasing its own. Five gates green.
  - Deliverable: `aidw/workflows/chain.py` (new: `run_chain` and the step dispatch), `aidw/cli.py` (the `run` command's execution path), and the tests below.
  - Tests: new `tests/test_chain_workflow.py` (ordering, argument binding per type, stop-on-nonzero with the code preserved, unresolvable binding exit 4, dry-run plan text and no writes, two workflows' locks never held at once), `tests/test_cli.py`.
  - Notes: The five workflows' `run()` signatures are **not** changed by this task — the chain is a caller, so a chain that cannot express something is a token-vocabulary gap for C4.3, not a reason to widen a signature. Depends on C3.1, C3.2, C4.1.

- [ ] **C4.3. Add the worktree, PR and task-prompt discovery tokens** (Design 1.1, Design 9.1, Design 8.6, Design 17)
  - Done when: the built-in tokens `task_worktree`, `pr_worktree`, `pr_number`, `task_prompt` and `review_followups` resolve from repo state and earlier chain steps, replacing the imperative logic currently inline in `run.py` (`_locate_task_worktree`, `find_pr_number`, `_resolved_task_prompt`, `review_published_followups`); `task_worktree` derives the branch from `repo.branch_pattern` exactly as the workflows do and is unmet (exit 4) when the worktree is absent, printing the same copy-pasteable `git worktree add` command the chain prints today; `pr_worktree` costs one `gh pr view` and is unmet (exit 4) when the PR head has no local worktree; `pr_number` re-reads the newest `implement` run's recorded state for the branch rather than querying `gh`; `review_followups` is the I2 predicate over every `review` run of the PR; `--dry-run` reports the network-dependent tokens as `unknown (dry-run)` without running `gh`. Five gates green.
  - Deliverable: `aidw/chain_registry.py` (the built-in token table and its resolvers), a shared discovery module if the logic is large enough to warrant one, and the tests below.
  - Tests: new `tests/test_chain_tokens.py` (each token's resolved value, each unmet case, the `git worktree add` message, the dry-run unknown path, `pr_number` ignoring other branches and workflows), `tests/test_git.py` if a helper moves.
  - Notes: These four functions are the reason this phase exists — they are the chain's real behaviour, and they must land as tokens, not as special-cased code inside the engine. `task_prompt` must read inside the **task worktree**, not the control worktree, matching today's `prompt_root = repo.root if dry_run else worktree`. Depends on C4.2.

## Epic C5: The other two step types

An engine that can only call workflows is not much better than the hardcoded chains. The
`gate` step type restores the human checkpoint the chain used to hardcode, the `script` step
type is the extensibility story (a repo can wire in its own component — initialising a
codebase index is the motivating case), and per-step gate policy is what replaces decision
I1's single hardcoded auto-approval.

- [ ] **C5.1. Add the `gate` step type** (Design 6, Design 17)
  - Done when: a `gate` step calls `gates.decide(name, summary, …)` with the chain's own `approve_all`/`skip`/`deny`/`gate_default` context, records a `GateRecord` in the chain record, prints the same `gate:   <name> [<mechanism>]` line a workflow prints, and stops the chain at exit 3 on denial; a non-interactive session fails closed exactly as `gates.decide` already does; `--dry-run` prints the checkpoint without prompting. Five gates green.
  - Deliverable: `aidw/workflows/chain.py` (the gate dispatch), `aidw/state.py` (gate rows on the chain record), `aidw/gates.py` only if a reuse seam is needed, and the tests below.
  - Tests: new `tests/test_chain_gate_step.py` (approved, denied exit 3, non-interactive fail-closed, mechanism recorded, dry-run does not prompt), `tests/test_gates.py` if the seam moves.
  - Notes: A `gate` step is a **human approval checkpoint** only — not a verification command. `aidw gate run` (whole-repo verification, E4.8) stays inside the workflows and is deliberately not a step type; saying so is part of C1.1's contract doc because the word "gate" already means three things in this repo. Gate names are the repo's own for a chain-level checkpoint (the four workflow gates are not addressable here). Depends on C4.2.

- [ ] **C5.2. Add the `script` step type** (Design 13, Design 17)
  - Done when: a `script` step runs a declared `argv` list (never a shell string) through `subprocess` with `cwd` resolved from `control_worktree`/`task_worktree`/`pr_worktree`, an environment limited to the allowlist (`AIDW_REPO_ROOT`, `AIDW_STATE_DIR`, `AIDW_SCRIPTS_DIR`, `AIDW_RUN_ID`) plus declared pairs, and stdout/stderr captured under the chain record's directory; a non-zero exit stops the chain with that code; declared `artifacts: {name: <relpath>}` resolve against `cwd` and are exposed as typed `path` tokens for later steps; `--dry-run` prints the argv, the cwd and the env additions without spawning anything; a `script` step is never memoized and never consulted for verification. Five gates green.
  - Deliverable: `aidw/workflows/chain.py` (the script dispatch), `aidw/chain_registry.py` (the script contract validation from C3.1 completed here), `docs/chain-contract.md` (the script contract section), and the tests below.
  - Tests: new `tests/test_chain_script_step.py` (argv without a shell, cwd per token, env allowlist rejects an undeclared key, artifacts exposed, non-zero stops the chain, dry-run spawns nothing — asserted by a sentinel that fails if executed, output captured).
  - Notes: The motivating case is `script: [codegraph, init]` with `cwd: task_worktree` — a setup step, not a verification one, which is why memoization is out of scope here and belongs to a later task if ever needed. Never a shell string: `shlex`-joining a declared list is the only quoting, so no injection surface and no dependence on the operator's shell. Env must be an allowlist, not a passthrough, for the no-secrets rule in AGENTS.md. Depends on C4.2.

- [ ] **C5.3. Add per-step gate policy with the protected-gate rule** (Design 6, Design 17)
  - Done when: a `workflow` step may declare `gates: {<name>: approve|deny|ask}`, compiled at the call site into the `approve_all`/`skip_gates`/`deny_gates` sets that workflow already accepts, with no change to any workflow's signature or gate logic; `deny` and `ask` are accepted for any of the four gates; `approve` for `approve-followups` is accepted unconditionally and reproduces today's decision I1 behaviour with the same `chain:  auto-approving …` line; `approve` for `approve-implementation-pr`, `approve-fix-pr` or `approve-task-prompt` is refused at load (exit 2) unless the config sets `allow_unattended_gates: true`, and then produces the C3.4 doctor warning; a step's `gates` never widens what another step may approve. Five gates green.
  - Deliverable: `aidw/workflows/chain.py` (policy compilation), `aidw/chain_registry.py` (the protected-gate predicate shared with C3.4), `docs/chain-contract.md` (the authority section completed), and the tests below.
  - Tests: new `tests/test_chain_gate_policy.py` (each of the four gates × each of the three values; `approve` on a protected gate refused without the flag, accepted with it; deny beats approve; the documented `--deny-gates` precedence still wins), `tests/test_chain_registry.py` (the predicate), `tests/test_doctor.py`.
  - Notes: This is the task that decides whether the toolkit keeps its promise that a chain cannot publish a PR or push to one unattended. Decision I1 said exactly one gate may be chain-approved; the rule here preserves that as the default and makes widening it an explicit, reviewable config line plus a doctor warning. Compiling to the existing three sets is deliberate — zero workflow changes, and `gates.decide`'s `deny` > `approve_all` > `skip` priority is preserved rather than reimplemented. Depends on C4.2 and C3.4.

## Epic C6: Stopping and restarting

A chain that stops must be safely restartable, and the operator must choose whether to redo
the failed step or continue past it. The workflows already answer this inside one run
(`--resume`, `--from <stage>`); the chain needs its own answer above them without the two
being confused.

- [ ] **C6.1. Add `--resume` and `--from <step-id>`** (Design 9.2, Design 17)
  - Done when: `aidw run <chain> --resume` resumes at the first step whose recorded status is not `succeeded`, re-running that step from its beginning, and fails closed (exit 2) when there is no chain record to resume or the record's chain/inputs do not match the invocation; `aidw run <chain> --from <step-id>` starts at the named step and refuses an unknown id; neither flag is ever forwarded into a workflow, so a resumed chain step begins a fresh workflow run; every precondition is re-evaluated on every attempt, so a worktree that vanished since the failure stops the chain again rather than being assumed good; a resumed chain appends to the existing record rather than replacing it, so the failed attempt stays visible. Five gates green.
  - Deliverable: `aidw/workflows/chain.py` (resume selection and record continuity), `aidw/cli.py` (`--resume`, `--from`), `aidw/state.py` (attempt history on the chain record), `docs/chain-contract.md` (the resume section), and the tests below.
  - Tests: new `tests/test_chain_resume.py` (resume at the first failed step, resume after a `skipped` step, `--from` past a failure, unknown step id, no record, mismatched inputs, flags never reach the workflow — asserted by capturing the workflow call's keywords, precondition re-evaluated, history preserved).
  - Notes: The naming collision is the trap: `--from` on a chain takes a **step id**, while `--from` on a workflow takes a **stage runtime name** — the pair must never be passed through. The recommended operator story is: chain `--resume` redoes the failed step; chain `--from <next-step>` continues past it; and stage-level recovery inside a step remains `aidw <workflow> --resume`, which this task must not shadow. Locks need no stale handling: `aidw/lock.py` uses `flock`, which the kernel releases when a holder dies. Depends on C4.2 and C4.1.

- [ ] **C6.2. Pin the chain's observable contract: messages, exit codes and dry-run text** (Design 8.6, Design 10, Design 17)
  - Done when: the engine's human-readable output is specified and tested: a stop names the chain, the step id and the exit code (`chain stopped: step `<id>` (`<workflow>`) exited <n>.`), a chain that ends early on `on_unmet: end` prints the I2 message and `chain complete.` and returns 0, a step's start line is one line naming the id, the type and the workflow, and the dry-run plan is stable enough to assert byte-for-byte; every exit code path in C1.1's table has one test asserting the code and the message; five gates green.
  - Deliverable: `aidw/workflows/chain.py` (the message functions, collected so they cannot drift between step types), `docs/chain-contract.md` (the output section), and the tests below.
  - Tests: new `tests/test_chain_contract.py` (one test per exit path and message; the dry-run plan golden), plus re-baselined `tests/test_design_doc.py` if §8.6 quotes a message.
  - Notes: `tests/test_run_workflow.py` (840 lines) pinned these strings for the three hardcoded chains; that file is deleted in C7.1, so its observable contract must be re-established here at the engine level or the phase silently loses it. Keep messages in one place: three step types each printing their own stop line is how the strings drift. Depends on C4.2, C5.1, C5.2.

## Epic C7: Migration and dogfooding

The phase ends by deleting the hardcoded chains and proving the new layer works in the
repository that builds it. Until C7.1 lands, `run.py` and the new engine coexist; after it,
there is exactly one way to run a chain.

- [ ] **C7.1. Delete the hardcoded chains and ship `chains.example.yaml`** (Design 8.6, Design 14, Design 17)
  - Done when: `aidw/workflows/run.py` is deleted and no chain is defined in `aidw/`; `chains.example.yaml` ships in the wheel (force-included, asserted by the packaging test) and contains the three historical chains (`task-to-pr`, `review-and-fix`, `prompt-to-fix`) as `schema_version: 2` config that reproduces their documented behaviour, including the auto-approval of `approve-followups` on `prompt-to-fix` only and the I2 graceful end on both fix-bearing chains; the README's `aidw run` section becomes a configuration tutorial citing the example file; `docs/workflow-stages.md`'s "Chains (`aidw run`)" section is replaced by the step-type and token reference with a drift test; `tests/test_run_workflow.py` and its three-chain fixtures are removed and their surviving assertions live in C6.2's contract tests; five gates green.
  - Deliverable: delete `aidw/workflows/run.py`; `chains.example.yaml` (new, repo root); `pyproject.toml` (force-include); `README.md`; `docs/workflow-stages.md`; new `tests/test_workflow_stages_doc.py` cases for the step tables; delete `tests/test_run_workflow.py`.
  - Tests: `tests/test_packaging.py`, `tests/test_workflow_stages_doc.py`, `tests/test_cli.py` (the three names now fail as unknown chains), and the example file parsed by a test that loads it through C3.1's validator — the example must be valid config, not plausible-looking YAML.
  - Notes: This is the breaking change, and `chains.example.yaml` is the whole mitigation — it must be *runnable* after a copy-paste, which is why the loader test on it matters more than its prose. `review-and-fix` keeps its "human action" message rather than auto-approving (that was never I1's scope), so the example shows `approve-fix-pr: ask` and no `gates:` entry for `approve-followups`. Depends on every earlier task.

- [ ] **C7.2. Dogfood: this repository runs its own chains from config** (Design 12.1, Design 3.2, Design 17)
  - Done when: this repository has `aidw.config.yaml` at its root declaring `aidw_dir: docs/aidw` and `docs/aidw/config.yaml` with `schema_version: 2` carrying this repo's `chains:` (the three from the example) and any toolkit-repo overrides; `aidw run --list` in this repo lists them; `aidw doctor` is green and prints the resolved config path with `pointer` provenance; the target config does not appear in the built wheel (asserted by the packaging test); and CI's gate list still runs unchanged. Five gates green.
  - Deliverable: `aidw.config.yaml` (new, repo root), `docs/aidw/config.yaml` (new), `tests/test_packaging.py` (the config and `docs/aidw/` are not wheel content), `AGENTS.md` only if a gate is added.
  - Tests: `tests/test_packaging.py`, `tests/test_target_config.py` (this repo's own config loads), `tests/test_doctor.py`.
  - Notes: The reason the pointer exists — `main/aidw/config.yaml` would sit inside the `aidw` package (`[tool.hatch.build.targets.wheel] packages = ["aidw"]`) and ship in the wheel. This task is also the first real exercise of C2.1 in a repository with an unusual layout, so any discovery bug shows up here. Depends on C2.1 and C7.1.
