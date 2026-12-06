# Chain contract (`aidw run`)

**Status:** design of record for phase 07 (`docs/tasks/07 - Configurable chains.md`). The layer
this document specifies is built by tasks C2.1–C7.1b of that phase and shipped. No chain ships
with AIDT: the three historical compositions (`task-to-pr`, `review-and-fix`, `prompt-to-fix`)
exist only as entries in `chains.example.yaml`, the copy-paste reference config nothing in
`aidw/` reads, and they are evidence for nothing stated here.
**Companion documents:** `docs/specs/04-workflows.md` §8.6 states the three invariants a chain layer must
preserve and points here; `docs/specs/target-repo-config.md` owns every config key's type, default
and provenance; `docs/specs/workflow-stages.md` owns the stages a `workflow` step runs. This document
owns the execution contract that sits between them: what a step is, what a token resolves to,
what is recorded, and what exit code a stop produces.

**AIDT ships steps; a target repo defines its chains.** No chain ships with the toolkit. The
vocabulary below is closed: a step type, token form or exit code that is not here does not
exist, and a repo cannot declare a new one. Adding one is a change to this document, and per
the phase file a later task amends this document in its own PR rather than inventing a synonym
or a second spelling.

---

## 1. Vocabulary

| Term | Meaning |
|---|---|
| **step** | One element of a chain: a whole workflow run, a human approval checkpoint, or a repo-owned executable. |
| **chain** | An ordered list of steps declared in `<aidw_dir>/config.yaml` under `chains:`. No chain ships with AIDT. |
| **`workflow` step** | Runs one of the five **chain-dispatchable** workflows — registry names `prompt`, `implement`, `review`, `fix`, `approve` (the last is the `aidw approve-followups` command) — one whole workflow run, with that workflow's own preflight, gates, state, resumability and worktree lock. A sixth registry name, `preflight`, is deliberately not chain-dispatchable and is refused at load (§3.1 below, docs/specs/04-workflows.md §8.8). |
| **`gate` step** | A standalone human approval checkpoint (`aidw/gates.py`), **not** a verification command. |
| **`script` step** | A repo-owned executable invoked out-of-process. Not memoized. |
| **token** | An atomic, typed reference (`$input.<name>`, `<step>.output.<key>`, or a built-in such as `task_worktree`). Never an expression. |
| **precondition** | A declared token a step requires; unmet is `fail` (exit 4) by default, or `end` (exit 0). |
| **chain record** | `<state root>/<repo-slug>/chains/<chain-run-id>/chain.json` — per-step status, exit code, produced run id, resolved args. |

**Step types are hardcoded in AIDT.** A repo cannot declare a type: there is no plugin
registry, no in-process extension point and no way to name a fourth kind of step. The escape
hatch for behaviour the three types do not cover is a `script` step and nothing else. The
reason is the one `docs/specs/06-configuration.md` §12.1 gives for config generally: a vocabulary that a repo can
extend is a vocabulary that can no longer be validated, recorded or resumed by the toolkit.

**The word "gate" means three different things in this repository**, and the contract keeps
them apart: a `gate` **step** is a human approval checkpoint a chain declares (this document,
§7.1); the four **workflow gates** (`approve-task-prompt`, `approve-implementation-pr`,
`approve-fix-pr`, `approve-followups`) are checkpoints inside existing workflows (§7.2–§7.3);
and `aidw gate run <key> -- <command>` is whole-repo verification inside a workflow, which is
**not** a step type at all (§12).

## 2. Where a chain is declared

### 2.1 Config discovery

A chain lives in the target repo's tracked config, never in the toolkit:

| Case | Resolved config | Resolved prompt / agent-config directories |
|---|---|---|
| `<target>/aidw.config.yaml` declares `aidw_dir: <dir>` | `<target>/<dir>/config.yaml` | `<target>/<dir>/prompts/`, `<target>/<dir>/agent-configs/` |
| no pointer, `<target>/aidw/config.yaml` exists | `<target>/aidw/config.yaml` | `<target>/aidw/prompts/`, `<target>/aidw/agent-configs/` |
| neither | none — pure toolkit defaults | toolkit `prompts/`, toolkit `agent-configs/` |

The pointer is the **whole convention**, not just the config file: config, `conventions.md`,
prompt overrides and the agent-config override directory move together, because a
half-relocated convention reintroduces the "shadow prompts inside the package" problem the
pointer exists to avoid. A pointer naming a directory or a config file that does not exist is
an error naming both the pointer file and the missing path — never a fallback to the default
location. `--repo`, `$AIDW_REPO` and the cwd walk-up are unchanged. `aidw doctor` prints the
resolved config path and its provenance (`pointer`, `default` or `absent`), which is what makes
a surprising resolution debuggable. The key's type, default and refusal messages belong to
`docs/specs/target-repo-config.md`; the relocation is task C2.1.

### 2.2 Schema version and the `chains:` gate

A file declaring `chains:` must declare `schema_version: 2`. That is a legibility gate, not a
safety gate — unknown keys are already errors at every object level, so a v1 toolkit refuses a
`chains:` file either way — and it exists so a file can never claim v1 compatibility while
depending on v2 semantics. The rules:

- `SUPPORTED_SCHEMA_VERSION` is `2` and the compatibility refusal stays a **greater-than**
  comparison, so a `schema_version: 1` file **without** `chains:` loads exactly as today and a
  `schema_version: 3` file is refused with the existing message.
- A file declaring `chains:` without `schema_version: 2` is refused with **one** error naming
  the key, the declared version and the required one.
- `aidw doctor` reports the mismatch; the bump itself is task C2.2 and its version table is
  `docs/specs/target-repo-config.md`'s.

## 3. Step types

Every chain is an ordered list of steps; each step declares exactly one of `workflow`, `gate`
or `script`. A step declares an `id` that is unique within its chain, and only the step type
that runs something out-of-process — `script` (§3.3) — declares a `cwd`, drawn from
`control_worktree`, `task_worktree` and `pr_worktree`; the `workflow` step (§3.1) runs its
orchestrator in-process and the `gate` step (§3.2) calls `gates.decide` in-process, so neither
declares a `cwd`. Steps run in declared order, one at a time: a chain holds no worktree lock
of its own, and each `workflow` step keeps acquiring and releasing the one it already
acquires.

### 3.1 `workflow` step

**Execution model.** `workflow: <name>` names one of the five **chain-dispatchable** workflows
and must resolve in `aidw.stage_registry.DEFAULTS`; the chain-dispatchable names are `prompt`,
`implement`, `review`, `fix` and `approve`, so `approve` — the behaviour behind the
`aidw approve-followups` command — is the key a chain declares, not the command spelling. The
registry names a sixth workflow, `preflight`, which a chain refuses at load with its reason: it
opens a PR a human merges before the task runs, and a chain holds no step that waits for a merge
(docs/specs/04-workflows.md §8.8). `args:` supplies that workflow's keyword
arguments, validated against its `run()` signature (§4.2). The step is exactly one workflow run: the workflow keeps
its own preflight, plan, gates, run state, `--resume` behaviour and per-worktree run lock, and
the chain adds no worktree lock and no stage of its own.

**Record.** One `chain.json` row (§8) carrying the step `id`, `type: workflow`, the declared
workflow, the resolved `args`, the step's status, its exit code and — when it produced one —
the workflow `run_id`, so a `state.json` under `runs/` can be found from the chain record. The
workflow's own record stays the authority for everything inside the run; the chain record
stores only what identifies it.

**Failure semantics.** A non-zero exit stops the chain and is returned **unchanged** (§10), so
a step's `1`/`2`/`3`/`4` keep the meaning `docs/specs/06-configuration.md` §14 gives them. A step whose `args`
cannot be resolved stops the chain at exit 4 with a message naming the step, the token and the
reason — never a partially-argumented invocation.

**Load-time refusals.** Every row below is a refusal `aidw/chain_registry.py` emits while the
chain loads, so each is exit 2 (§10 is the sole authority for exit codes) before any chain
record or worktree exists. `seat` is the exact `Issue.source` the validator prints, `rule` a
verbatim fragment of that issue's message that distinguishes the row from every other row on
the same seat. The `id` and `requires` rows are the **shared step-level rules**: one validator
site each, reached by all three step types, documented here once — never repeated in §3.2 or
§3.3. The `args` rows are §4.2's signature rule and §7.2's gate parameters, whose prose home is
§4.2/§7.2 but whose refusal site is this step type's. A token *shape* refusal that surfaces on
a `workflow` step's `args:` seat is owned by kind, never by this seat: its form kinds are §5.2's
rows and its `<step>.output` membership kinds are §3.3's, each on the same `args` seat. The
four `gates` rows are the same split: §7.2 states the closed gate set and the three policy
values, §7.3 the protected-gate rule, and this step type's `gates` seat is where each is
refused (07-C5.3) — one `Issue` per offending gate, never one naming two. The
`not chain-dispatchable` row is 07-C8.4's: `stage_registry.DEFAULTS` names six workflows and a
chain may dispatch five, so the sixth (`preflight`) is refused here with the reason a reader
needs — it opens a PR a human merges before the task runs, and a chain holds no step that waits
for a merge (docs/specs/04-workflows.md §8.8).

| rule | seat | exit | pinned by |
|---|---|---|---|
| must be a non-empty string, got | `chains.<chain>.steps[i].id` | 2 | `_parse_step`; `test_step_ids_are_required_and_unique_within_their_chain` |
| is declared more than once in | `chains.<chain>.steps[i].id` | 2 | `_parse_step`; `test_step_ids_are_required_and_unique_within_their_chain` |
| must name a registered workflow | `chains.<chain>.steps[i].workflow` | 2 | `_parse_workflow`; `test_a_workflow_names_a_stage_registry_key_not_the_command_spelling` |
| is not chain-dispatchable | `chains.<chain>.steps[i].workflow` | 2 | `_parse_workflow` (`NON_CHAIN_WORKFLOWS`); `test_workflow_preflight_is_refused_at_load_naming_the_reason` |
| must be a mapping of workflow keyword arguments, got | `chains.<chain>.steps[i].args` | 2 | `_parse_args`; `test_unknown_keys_are_refused_at_every_level` |
| `args` key `approve_all` is refused — the four gate parameters | `chains.<chain>.steps[i].args.<key>` | 2 | `_check_args_keys`; `test_a_gate_parameter_review_does_not_declare_is_still_refused` |
| `args` key `repo` is refused — `repo` is engine-supplied | `chains.<chain>.steps[i].args.<key>` | 2 | `_check_args_keys`; `test_each_engine_supplied_arg_is_refused_in_its_own_issue` |
| `args` key `plan` is refused — `prompt.run()` declares no such keyword parameter | `chains.<chain>.steps[i].args.<key>` | 2 | `_check_args_keys`; `test_an_args_key_the_workflow_does_not_accept_is_refused` |
| must be a mapping of gate name to policy, got | `chains.<chain>.steps[i].gates` | 2 | `_parse_gates`; `test_gates_names_only_the_four_workflow_gates` |
| the four workflow gates are | `chains.<chain>.steps[i].gates` | 2 | `_parse_gates`; `test_gates_names_only_the_four_workflow_gates` |
| value for gate | `chains.<chain>.steps[i].gates` | 2 | `_parse_gates` (`GATE_POLICIES`); `test_a_gates_value_outside_the_three_policies_is_refused` |
| is a protected gate | `chains.<chain>.steps[i].gates` | 2 | `_parse_gates` (`approved_protected_gates`); `test_approving_each_protected_gate_without_the_lever_is_refused` |
| must be a list of mappings, got | `chains.<chain>.steps[i].requires` | 2 | `_parse_requires`; `test_requires_entries_are_token_plus_optional_on_unmet` |
| must be a mapping with `token` and an optional `on_unmet`, got | `chains.<chain>.steps[i].requires[j]` | 2 | `_parse_requires`; `test_requires_entries_are_token_plus_optional_on_unmet` |
| a precondition entry declares only | `chains.<chain>.steps[i].requires[j]` | 2 | `_parse_requires`; `test_requires_entries_are_token_plus_optional_on_unmet` |
| declares no `token`; a precondition entry carries exactly one | `chains.<chain>.steps[i].requires[j]` | 2 | `_parse_requires`; `test_requires_entries_are_token_plus_optional_on_unmet` |
| must be one of `fail`, `end` | `chains.<chain>.steps[i].requires[j]` | 2 | `_parse_requires`; `test_requires_entries_are_token_plus_optional_on_unmet` |
| for a `workflow` step; a `workflow` step declares only `id`, `workflow`, `args`, `gates`, `requires` | `chains.<chain>.steps[i].<key>` | 2 | `_parse_step`'s `STEP_KEYS["workflow"]` allowlist; `test_the_per_type_step_allowlist_is_the_contracts` |

### 3.2 `gate` step

**Execution model.** A standalone human approval checkpoint: the step calls
`gates.decide(<name>, <summary>)` with the defaults a configured chain has — `approve_all=False`,
`skip=None`, `deny=None`, `gate_default=None` (§11, docs/specs/08-decisions.md §17 Z55) — prints the same
`gate:   <name> [<mechanism>]` line a workflow prints, and pauses. `<name>` is the step's
free-form `gate:` value; `<summary>` is derived from the chain and the step
(`chain <chain> step <id> — checkpoint <gate>`) and is **never** a config key, so a gate step's
declaration stays the closed `id`/`gate`/`requires` shape (§3). Gate names are the chain's own;
the four workflow gates are **not** addressable here (§7.1). Under `--dry-run` the checkpoint —
including its gate name — is printed and no prompt is shown.

**Record.** The four-key `gate` mapping on the step's `chain.json` row —
`name`/`approved`/`mechanism`/`detail` (docs/specs/08-decisions.md §17 Z50) — and the step's status, so a denied
checkpoint is evidence rather than an exit code alone. The seat is a dict, not the
`state.GateRecord` dataclass, whose field names (`decision`, `at`) belong to the run record.

**Failure semantics.** A denial stops the chain at **exit 3** (blocked, needs a human), marks
the step `failed` with exit code 3, and records the decision. A non-interactive session fails
closed exactly as `gates.decide` already does — there is no human present, so there is no
approval. A configured chain refuses `--yes`/`--skip-gates`/`--deny-gates`/`--gate-default`
(§11, docs/specs/08-decisions.md §17 Z52), so a `gate` step is reachable only from an interactive terminal; an
unattended checkpoint is a `requires:` precondition (§6) or a `workflow` step's per-step policy
(§7.2), never a `gate` step.

**Load-time refusals.** A `gate` step's declaration is the closed `id`/`gate`/`requires` shape
(§3), so its load-time surface is two rows: the shared per-type unknown-key refusal, naming
this type's three-key allowlist, and the checkpoint name's shape. The `id` and `requires` rows
are the shared step-level rules §3.1 owns; they are not repeated here. Both rows are exit 2,
`seat` is the validator's `Issue.source`, and `rule` is the distinguishing verbatim fragment.

| rule | seat | exit | pinned by |
|---|---|---|---|
| must be a string checkpoint name, got | `chains.<chain>.steps[i].gate` | 2 | `_parse_gate`; `test_a_gate_steps_name_is_the_chains_own_free_form_checkpoint` |
| for a `gate` step; a `gate` step declares only `id`, `gate`, `requires` | `chains.<chain>.steps[i].<key>` | 2 | `_parse_step`'s `STEP_KEYS["gate"]` allowlist; `test_the_per_type_step_allowlist_is_the_contracts` |

### 3.3 `script` step

**Execution model.** `run:` is a declared **argv list**, never a shell string: the toolkit
`subprocess`-invokes it directly and `shlex`-joins it only for display, so there is no shell
quoting, no injection surface and no dependence on the operator's shell. `cwd` is resolved from
`control_worktree`/`task_worktree`/`pr_worktree`. The environment is an **allowlist**, never a
passthrough — `AIDW_REPO_ROOT`, `AIDW_STATE_DIR`, `AIDW_SCRIPTS_DIR`, `AIDW_RUN_ID`, plus the
pairs the step declares — because `AGENTS.md`'s no-secrets rule applies to a repo-owned
executable exactly as it applies to an agent. The declared pairs live under `env:`, a map of
name to **literal string**: a declared env value is **never a token**, because a token carries
a value out of repo state while this environment is a closed allowlist, so a value written like
one is an exit-2 issue rather than a value to resolve. A name that is already in the allowlist,
a non-string name or value, and any other key inside the step are exit-2 issues on
`chains.<chain>.steps[i].env`. `stdout` and `stderr` are captured under the chain record's
directory. A `script` step is a setup/extension hook, not a verification step (§12).

**Record.** The step's `chain.json` row, extended by one additive key: `artifacts`, a map of
`{<name>: <resolved path>}` written when the step runs and `null` until then — §8's additive-key
rule lets it land at the row's existing `schema_version` (docs/specs/08-decisions.md §17 Z57 (a)). The declared
`artifacts: {<name>: <relpath>}` are resolved against `cwd` and exposed to later steps as typed
`path` tokens (`<step>.output.<name>`), and the captured output files sit under the chain run
directory.

A declared artifact value is a **relative path inside `cwd`**. An absolute value, or one with a
`..` component, is an exit-2 issue on `chains.<chain>.steps[i].script.artifacts.<name>`: "resolved
against `cwd`" means *under* it, never outside, so a value that escapes the working directory is a
config defect rather than a path to resolve (docs/specs/08-decisions.md §17 Z57 (b)). The artifact's name is the key
of a `<step>.output.<name>` token, so it must be name-shaped for that form to stay atomic (§5.2).

**Failure semantics.** A non-zero exit stops the chain with that code, unchanged. A declared
artifact that does not exist afterwards is **unmet** for the step that requires it — never a
silent empty path — and a token naming an artifact the step did not declare is an unknown key
(exit 2, fail closed). `--dry-run` prints the argv, the `cwd` and the environment additions and
spawns nothing; the `cwd` follows §5.4's dry-run rule, so a `cwd: pr_worktree` renders
`unknown (dry-run)` rather than costing a `gh pr view`.

**Load-time refusals.** Every rule the two paragraphs above state is refused while the chain
loads, so every row below is exit 2 (§10). `seat` is the exact `Issue.source`, `rule` a
verbatim fragment of that issue's message that distinguishes the row from every other row on
the same seat — the artifact seat carries two rows told apart by nothing but that cell. Six
rows are §5.3's **one** membership rule surfacing on a consuming step's two seats, because
`_check_token` is seat-agnostic and its `Issue.source` is the bare seat threaded from
`_check_step_tokens`' two call sites: an unknown artifact of a `script` step, the output of a
`workflow` step and the output of a `gate` step, each on `…args` and on `…requires[j]`. The
step-level `id`/`requires`/unknown-key rows are §3.1's and §3.2's; they are not repeated here.

| rule | seat | exit | pinned by |
|---|---|---|---|
| must be a mapping with `run`, `cwd`, `env`, `artifacts`, got | `chains.<chain>.steps[i].script` | 2 | `_parse_script`; `test_unknown_keys_are_refused_at_every_level` |
| a `script` step declares only `run`, `cwd`, `env`, `artifacts` | `chains.<chain>.steps[i].script` | 2 | `_parse_script`; `test_unknown_keys_are_refused_at_every_level` |
| must be a non-empty list of strings (an argv, never a shell string), got | `chains.<chain>.steps[i].run` | 2 | `_parse_script`; `test_script_run_is_a_non_empty_list_of_strings` |
| is required: a `script` step declares one of | `chains.<chain>.steps[i].cwd` | 2 | `_parse_script`; `test_script_cwd_is_required_and_one_of_three_and_only_a_script_declares_it` |
| must be one of `control_worktree`, `task_worktree`, `pr_worktree` | `chains.<chain>.steps[i].cwd` | 2 | `_parse_script`; `test_script_cwd_is_required_and_one_of_three_and_only_a_script_declares_it` |
| must be a mapping of environment name to literal string, got | `chains.<chain>.steps[i].env` | 2 | `_check_script_env`; `test_script_env_is_an_allowlisted_map_of_literal_strings` |
| has a non-string environment name | `chains.<chain>.steps[i].env` | 2 | `_check_script_env`; `test_script_env_is_an_allowlisted_map_of_literal_strings` |
| re-declares the reserved environment name | `chains.<chain>.steps[i].env` | 2 | `_check_script_env`, `SCRIPT_ENV_RESERVED`; `test_script_env_is_an_allowlisted_map_of_literal_strings` |
| must be a literal string, got | `chains.<chain>.steps[i].env` | 2 | `_check_script_env`; `test_script_env_is_an_allowlisted_map_of_literal_strings` |
| declares a token | `chains.<chain>.steps[i].env` | 2 | `_check_script_env`; `test_script_env_is_an_allowlisted_map_of_literal_strings` |
| must be a mapping of artifact name to a relative path inside the step's `cwd` | `chains.<chain>.steps[i].script.artifacts` | 2 | `_check_script_artifacts`; `test_loader_rejects_non_mapping_script_and_enforces_artifact_paths` |
| has a non-string artifact name | `chains.<chain>.steps[i].script.artifacts` | 2 | `_check_script_artifacts`; `test_script_artifacts_are_relative_non_empty_paths_and_are_carried` |
| must be name-shaped — the artifact name is the key of a `<step>.output.<name>` token | `chains.<chain>.steps[i].script.artifacts.<name>` | 2 | `_check_script_artifacts` (`_is_name`); `test_loader_rejects_artifact_names_that_cannot_form_atomic_output_tokens` |
| must be a non-empty relative path inside the step's `cwd` | `chains.<chain>.steps[i].script.artifacts.<name>` | 2 | `_check_script_artifacts` (`_is_artifact_path`); `test_script_artifacts_are_relative_non_empty_paths_and_are_carried` |
| names unknown artifact | `chains.<chain>.steps[i].args` | 2 | `_check_token`; `test_a_step_output_token_must_name_a_declared_script_artifact` |
| names the output of `workflow` step | `chains.<chain>.steps[i].args` | 2 | `_check_token`; `test_a_workflow_steps_output_key_is_refused_until_the_engine_defines_them` |
| names the output of `gate` step | `chains.<chain>.steps[i].args` | 2 | `_check_token`; `test_a_gate_step_declares_no_output_keys` |
| names unknown artifact | `chains.<chain>.steps[i].requires[j]` | 2 | `_check_token`; `test_a_step_output_token_must_name_a_declared_script_artifact` |
| names the output of `workflow` step | `chains.<chain>.steps[i].requires[j]` | 2 | `_check_token`; `test_a_workflow_steps_output_key_is_refused_until_the_engine_defines_them` |
| names the output of `gate` step | `chains.<chain>.steps[i].requires[j]` | 2 | `_check_token`; `test_a_gate_step_declares_no_output_keys` |

### 3.4 What a step type is not

There is no verification step type, no "approve the PR" step type and no per-repo step type.
A repo that needs a component AIDT does not model — initialising a codebase index is the
motivating case — wires it in as a `script` step. A repo that needs a *different workflow* gets
no new type: the five workflow entry points are code, `workflows:` in the config can override
their stages and may not author a sixth (`docs/specs/target-repo-config.md`), and a new workflow is a
toolkit change.

## 4. Chain inputs and `--set`

### 4.1 Typed inputs

A chain declares `inputs:` — a map of `name` to `{type, default}` — with `type` drawn from
`string`, `int`, `bool` and `path`; `default`, when present, is type-checked against the
declared type. An input with no `default` is **required**. Every other key is refused at every
level with one issue on its dotted path (`chains.<chain>.inputs.<name>`).

`--set k=v` is the **only** input channel: the chain name is the sole positional argument
accepted, and there are no per-input flags (that is how `run` grew fourteen options). A chain
invocation refuses at **exit 2**, before any chain record exists, on an unknown input name, a
value that does not parse as the declared type, or a missing required input, naming the chain,
the input, the value and the expected type. `bool` accepts `true`/`false`/`yes`/`no`/`1`/`0` and
refuses anything else; a `path` input resolves against the control worktree and must exist.

Two input names are reserved by the built-in token vocabulary (§5.4): `phase` and `task`, of type
`string`, are the values `task_worktree` formats through `repo.branch_pattern` to find the task
branch, and every other built-in resolves against that branch or the worktree/pr it names. A chain
that declares neither is a legal chain — it simply cannot use a built-in.

### 4.2 `args:` are validated against the workflow signature

Every `args:` key on a `workflow` step is checked against that workflow's `run()` keyword
parameters (via `inspect.signature`) at load time. An unknown key that the workflow does not
accept is one exit-2 issue naming the step, the key and the accepted set — so a workflow
signature change is caught **before** a chain runs instead of raising `TypeError` mid-chain.
The accepted-key table is derivable in tests without importing a workflow module into the config
layer, and the extraction lives in one function so a workflow adding a parameter is a one-line
test update.

**Engine-supplied parameters are not settable from a chain.** Nine of the five workflows' keyword
parameters are assigned by the caller, never by config, and an `args:` key naming one of them is the same
exit-2 issue as an unknown key, on `chains.<chain>.steps[i].args.<key>`, naming the step, the key and the
accepted set. The three roots — `repo`, `aidt`, `workspace` — are resolved by the engine and can never be
written in config: §5.1's token vocabulary yields a `string`, `int`, `bool` or `path`, never a
`TargetRepo`, `ToolkitPaths` or `WorkspacePaths`. The four gate parameters — `approve_all`, `skip_gates`,
`deny_gates`, `gate_default` — are compiled from the step's `gates:` policy (§7.2), which is the only
channel that may widen what a chain approves (§7.3). The two mode and display flags — `dry_run` and
`stream` — belong to the invocation: `--dry-run` on the chain (§11) and the global `--verbose` that
streams the transcript. A step that could declare its own `dry_run` would be recorded `succeeded` for a
run that never happened, with no run id to tell it apart from a real success, and a later `--resume`
would skip it forever. A workflow that does not accept one of these names has nothing to refuse, so the
rule is the excluded set intersected with that workflow's own parameters, pinned in a test against all
five signatures: a workflow that grows a caller-supplied parameter fails that test rather than silently
exposing it to config.

## 5. Tokens

### 5.1 The three forms

| Form | Names | Type |
|---|---|---|
| `$input.<name>` | a chain input declared in `inputs:` (§4.1) | the input's declared type |
| `<step>.output.<key>` | a named output of an **earlier** step (§5.3) | the producer's declared type (an artifact is a `path`) |
| built-in (§5.4) | a value the toolkit resolves from repo state | fixed per built-in |

The `$input` family and the `<step>.output` family are the whole set; a built-in is a bare name
in that vocabulary, never a namespaced call.

### 5.2 Resolution rules

- **Typed.** Every token has exactly one of the four types (`string`, `int`, `bool`, `path`). A
  value whose type does not match its destination — a workflow argument, a declared input, a
  precondition — is an exit-2 issue naming the token, the value and the expected type. Nothing
  is coerced implicitly.
- **Atomic.** The token is the whole value. A literal with a token embedded in it —
  `docs/$input.task/output.md`, `"<upload.output.dir>/x"` — is not a token; it is refused.
- **Earlier steps only.** A token may name only a step declared **before** the referring step
  in the same chain. A forward reference or a self-reference is an exit-2 issue on the step's
  dotted path. This is what keeps a chain acyclic and its record resumable.
- **Never an expression.** There is no arithmetic, comparison, concatenation, conditional,
  default operator, function call, environment lookup or shell expansion. `$input.n + 1`,
  `${step}.output.key`, `<step>.output.key|default('x')`, `$(…)`, `env.HOME` and `*` are all
  unknown tokens, refused at exit 2. A value a step needs conditionally is a precondition
  (§6) — `on_unmet` is the only conditional the contract has.

Resolution happens **before** a step is dispatched, so an unresolvable token is a preflight
refusal, not a half-run step. `--dry-run` resolves nothing that needs the network: those tokens
render as `unknown (dry-run)`.

The **shape** rules above are load-time rules, not resolution rules: a value that is not one of
the three forms, a token embedded in a larger literal, `$input` naming an undeclared input, and
a forward or self step reference are each refused at **exit 2** by the chain validator when the
chain loads — never discovered mid-chain. Exit 2 is the malformed definition; exit 4 is a
well-formed token whose value is absent (§6).

**Load-time refusals.** `_check_token` is seat-agnostic: its `Issue.source` is the bare seat
threaded from `_check_step_tokens`' two call sites, `chains.<chain>.steps[i].args` and
`chains.<chain>.steps[i].requires[j]`, so every form kind carries one row per seat it can
surface on and the paired rows differ only in `seat`. One kind has no `args` row: the
non-string token value, because the `args` call site passes only values satisfying
`isinstance(value, str) and _looks_like_token(value)` — a non-string `args` value is a plain
literal and is never inspected — so it surfaces on `…requires[j]` only. The `<step>.output`
membership kinds are §3.3's rows on these same two seats. Every row is exit 2 and its `rule`
is the distinguishing verbatim fragment of the message.

| rule | seat | exit | pinned by |
|---|---|---|---|
| is not a token: the whole value must be one | `chains.<chain>.steps[i].args` | 2 | `_check_token` (`_token_form`); `test_an_args_value_that_tries_to_be_a_token_is_refused` |
| names input | `chains.<chain>.steps[i].args` | 2 | `_check_token`; `test_an_input_token_must_name_a_declared_input` |
| names unknown step | `chains.<chain>.steps[i].args` | 2 | `_check_token`; `test_a_token_may_name_only_earlier_steps` |
| is not declared before this step (a forward reference or a self reference is refused | `chains.<chain>.steps[i].args` | 2 | `_check_token`; `test_a_token_may_name_only_earlier_steps` |
| must be a token string, got | `chains.<chain>.steps[i].requires[j]` | 2 | `_check_token`; `test_a_token_must_be_a_string` |
| is not a token: the whole value must be one | `chains.<chain>.steps[i].requires[j]` | 2 | `_check_token` (`_token_form`); `test_a_requires_token_must_be_one_whole_well_formed_token` |
| names input | `chains.<chain>.steps[i].requires[j]` | 2 | `_check_token`; `test_an_input_token_must_name_a_declared_input` |
| names unknown step | `chains.<chain>.steps[i].requires[j]` | 2 | `_check_token`; `test_a_token_may_name_only_earlier_steps` |
| is not declared before this step (a forward reference or a self reference is refused | `chains.<chain>.steps[i].requires[j]` | 2 | `_check_token`; `test_a_token_may_name_only_earlier_steps` |

### 5.3 `<step>.output.<key>`

The only output keys the contract fixes today are a `script` step's declared `artifacts:`
(§3.3). A `workflow` step's output keys are added to this section when the engine defines them;
until then a token naming a `workflow` step's output is an unknown key and is refused at exit
2 rather than guessed. A key the named step did not produce is unmet (§6), never `null` and
never an empty string.

### 5.4 Built-in tokens

| Token | Type | Resolves to | Unmet when |
|---|---|---|---|
| `task_worktree` | `path` | The task branch's worktree; the branch is derived from `repo.branch_pattern` exactly as the workflows derive it. | The worktree is absent — exit 4, printing the same copy-pasteable `git worktree add` command the chains print today. |
| `pr_worktree` | `path` | The PR head's local worktree. Costs one `gh pr view`. | The PR head has no local worktree — exit 4. |
| `pr_number` | `int` | The newest `implement` run's recorded `pr.number` for the branch — never a second `gh` query. | No recorded `implement` run carries a PR number. |
| `task_prompt` | `path` | The task prompt file, read inside the **task worktree** (never the control worktree), matching today's `prompt_root = repo.root if dry_run else worktree`. | The prompt file does not exist. |
| `review_followups` | `bool` | The decision-I2 predicate over every `review` run of the PR: whether **any** of them recorded `followups_published: true`. | A `review` run of the PR recorded `followups_published: false` — an absent record resolves `true`, keeping decision I2's pre-I2 fallback. |

A built-in is resolved from repo state and earlier chain steps, not from a step the chain
declares, and no built-in is writable. The branch a built-in resolves against is the task branch
`derive_branch_name(repo.branch_pattern, phase=<input>, task=<input>)` — the same formatter
`prompt` and `implement` use — so `phase` and `task` are the only input names a built-in reads
(§4.1 records that reservation). `pr_number` is the newest `implement` run recorded for that
branch, `pr_worktree` that PR's head worktree (one `gh pr view`), and `review_followups` the
decision-I2 predicate over that PR's `review` runs. `task_prompt` is read inside the task
worktree, never the control worktree. `pr_number` and `review_followups` read run state only and
never make a `gh` call. Under `--dry-run` the network-dependent built-in (`pr_worktree`) resolves
to `unknown (dry-run)` and no `gh` call is made; **every** built-in whose value is absent also
renders `unknown (dry-run)` under `--dry-run` rather than stopping the plan, because a plan
exits 0 (§11).

## 6. Preconditions and `on_unmet`

A step's `requires:` is a list of mappings, and each entry declares exactly one token (a chain
input, an earlier step's output, or a built-in) under `token:`, plus an optional `on_unmet:` of:

| Value | Effect |
|---|---|
| `fail` (the default) | The step does not run and the chain stops at **exit 4** (preflight/safety refusal), naming the step, the token and why it is unmet. |
| `end` | The chain ends **early by design at exit 0** and records why — the "there is nothing to do" outcome, not a failure. |

A `bool` token is unmet when it resolves to `false` as well as when it is absent — the one place a
token's *value* participates in `on_unmet`, and it exists because `on_unmet` is the contract's only
conditional. `review_followups` is the only `bool` built-in today: it resolves `true` when no
`review` run of the PR is recorded, preserving decision I2's pre-I2 fallback (`docs/specs/04-workflows.md` §8.6),
and `false` when one recorded `followups_published: false`, so `on_unmet: end` reproduces the I2
graceful end. No other type is truthiness-checked: an `int` `0` or an empty `string` is a value,
and for those only absence is unmet.

Every precondition is re-evaluated on **every** attempt: a resumed chain does not assume a
worktree or an artifact that was there when the failed step ran is still there, so a vanished
precondition stops the chain again rather than being taken on trust. A `requires:` entry that
names an unknown token or an `on_unmet` outside `{fail, end}` is an exit-2 issue on
`chains.<chain>.steps[i].requires[j]`. The entry's shape is part of that same rule: `token:` is
its only token key and every other key inside the entry is an unknown key, so an entry that is
not a mapping, declares no `token:`, or carries a second or misspelled key is one exit-2 issue
on the same `chains.<chain>.steps[i].requires[j]` path. `on_unmet` is optional and defaults to
`fail`; `token:` is not.

## 7. Gates and authority

### 7.1 A `gate` step is a human checkpoint

A `gate` step (§3.2) is the chain's own approval checkpoint, declared by the repo. It is not a
workflow gate, it cannot stand in for one, and it is not a verification command: approval of a
`gate` step records a decision and nothing else. A denial is exit 3. The four workflow gates are
reachable only through the `workflow` step that owns them, and only through the per-step policy
below.

### 7.2 Per-step gate policy

A `workflow` step may declare `gates: {<name>: approve|deny|ask}` for the four workflow gates
`approve-task-prompt`, `approve-implementation-pr`, `approve-fix-pr` and `approve-followups`
(any other name is an exit-2 issue). The policy is compiled at the call site into the
`approve_all`/`skip_gates`/`deny_gates` sets those workflows already accept, so no workflow's
signature or gate logic changes and `gates.decide`'s `deny` > `approve_all` > `skip` priority is
preserved rather than reimplemented. `deny` and `ask` are accepted for any of the four. A
step's `gates` never widens what **another** step may approve: the policy is per step, and the
chain cannot accumulate approvals.

### 7.3 The protected-gate rule

**Only `approve-followups` is approvable by config.** `approve: approve-followups` is accepted
unconditionally and reproduces today's decision-I1 behaviour, including the
`chain:  auto-approving …` line. `approve` for `approve-implementation-pr`, `approve-fix-pr` or
`approve-task-prompt` is refused **at load** (exit 2) unless the config sets
`allow_unattended_gates: true`, and then produces one `aidw doctor` WARN naming the chain and
the gate. That is the whole exception: the flag never makes any *other* gate approvable, it
licenses exactly those three, and it is the reason the toolkit can still promise that a chain
cannot publish a PR or push to one unattended by default. The flag is the **top-level** key
`allow_unattended_gates: true`, declared beside `chains:` and **repo-wide** rather than per
chain or per step, so one reviewable line licenses the three protected gates for the whole
repository; like `chains:` it requires `schema_version: 2` (§2.2), so an older toolkit refuses
a file that depends on v2 semantics instead of failing on an unknown key. Its three homes move
as one change, never separately: `TOP_LEVEL_KEYS` in `aidw/target_config.py`, the top-level
`properties` node in `docs/specs/aidw-config.schema.json`, and the `docs/specs/target-repo-config.md`
field-inventory row with its `EXPECTED_DEFAULTS` entry — because
`tests/test_target_repo_config_doc.py` pins that inventory to exactly the keys the loader
accepts, a documented-but-unaccepted key (or the reverse) is a red gate rather than a wording
choice. The predicate itself is one function shared by the loader and `aidw doctor`, so the
warning and the refusal cannot drift. `deny` still wins over an approval: `--deny-gates
approve-followups` continues to refuse the auto-approval.

## 8. The chain record

A chain run creates `<state root>/<repo-slug>/chains/<chain-run-id>/chain.json` **before** its
first step, under the state root `docs/specs/05-run-state.md` §9.1 defines — machine-local and never committed.
The record carries, at a schema version from day one:

- the chain name, the chain run id and the resolved inputs;
- one row per step with the step `id`, its `type`, its status
  (`planned`/`running`/`succeeded`/`failed`/`skipped`), timing, exit code, the workflow
  `run_id` the step produced (when any), the resolved `args`, and the gate decision or skip
  reason where a step recorded one;
- the attempt history: a resumed chain **appends** to the record rather than replacing it, so
  the failed attempt stays visible and the record shows what a resumed run actually ran with.

The record's JSON key spellings are the implementation's, recorded in `docs/specs/08-decisions.md` §17 (07-C4.1)
rather than fixed here: this section fixes *what* the record carries, §17 fixes how it is spelled
and why. A key this section does not name may be added additively (`null` when absent) at the same
`schema_version`; a key it names may not be renamed without a version bump.

The row is updated after each step **under the state lock**, so a killed process leaves an
accurate record; a `running` row left behind by a killed process is **not** treated as success —
`--resume` re-runs it. `--dry-run` writes no chain record and creates no directory. Nothing
reads the chain record to derive run state that `runs/` already owns: `state.json` stays the
authority inside a step, and the chain record stores only what identifies and resumes the chain.

## 9. `--resume` and `--from <step-id>`

- `aidw run <chain> --resume` resumes at the **first step whose recorded status is not
  `succeeded`**, re-running that step from its beginning. It fails closed at **exit 2** when
  there is no chain record to resume, or when the record's chain or resolved inputs do not
  match the invocation.
- `aidw run <chain> --from <step-id>` starts at the named step and refuses an unknown step id
  at exit 2 — before any step runs.
- **`--resume` and `--from` are never forwarded into a workflow.** A chain `--from` takes a
  **step id**; a workflow `--from` takes a **stage runtime name**. They are different namespaces and the pair
  must never be passed through: a resumed or `--from`-started chain step begins a **fresh**
  workflow run. Stage-level recovery inside a step remains `aidw <workflow> --resume` /
  `--from <stage>`, and this layer must not shadow it.
- Every precondition is re-evaluated on every attempt (§6), so a worktree that vanished since
  the failure stops the chain again rather than being assumed good.
- Locks need no stale handling: `aidw/lock.py` uses `flock`, which the kernel releases when a
  holder dies.
- **Which record.** A chain run carries its **run branch**: `derive_branch_name(
  repo.branch_pattern, phase, task)` when the chain declares both §4.1-reserved inputs, else the
  invoking worktree's branch, else `null`. It is recorded once, as the additive top-level
  `branch` key of §8 — a key §8 does not name, added at the same `schema_version`, so a record
  written before it carries `null`. `--resume` adopts the **newest** record whose `chain` and
  `branch` both equal the invocation's (directory sort order, last match) and prints the adopted
  chain run id and that rule once, through the engine's one `MESSAGES` table. Equality includes
  `null`: a record with no recorded branch never adopts, which is the fail-closed direction. The
  selection is branch-scoped because every worktree of a repository shares one
  `<state root>/<repo-slug>/chains/`, so a chain-only match could adopt a sibling worktree's run
  and skip steps that never ran there (docs/specs/08-decisions.md §17 Z63).
- **`--from` and the record.** `--from` alone starts a **new** chain record, so the steps before
  the named one stay `planned` in it (they were not attempted) and the failed record stays on
  disk, uncontinued; with `--resume` it continues the adopted record in that run id, taking
  precedence over the first-not-succeeded rule. `--from` never adopts a record on its own, so it
  can never be confused with the stage-level flag.
- **The plan is part of the match.** A resume whose record's step ids, types and workflows differ
  from the chain definition's, in order, is the same exit-2 mismatch as a changed chain name or
  input: the engine never resumes a record it cannot line up row for row.

The operator story is therefore: chain `--resume` redoes the failed step, appending to the adopted
record; chain `--from <next-step>` starts a new record at it; and stage-level recovery inside a
step is the workflow's own `--resume` where that workflow has one (`prompt` and `implement`;
`fix`, `review` and `approve-followups` have none in this build).

## 10. Exit codes

| Code | Raised by | Meaning |
|---|---|---|
| **0** | every step `succeeded` | The chain completed. |
| **0** | an unmet precondition whose `on_unmet` is `end` | The chain ended early by design; nothing was there to do. |
| **n ≠ 0** | a `workflow` or `script` step that exited `n` | **Passed through unchanged**: the chain returns the first non-zero step exit as its own. A `workflow` step's `1`/`2`/`3`/`4` keep `docs/specs/06-configuration.md` §14's meaning, and a `script` step's arbitrary code is returned as it is. |
| **3** | a denied `gate` step | The chain is blocked and needs a human. |
| **4** | an unmet precondition with `on_unmet: fail` (the default) | A preflight/safety refusal: a required token or artifact is absent or unresolvable. |
| **2** | the chain layer itself | Usage or config error, always **before** any chain record exists except the mismatched `--resume`: an unknown chain, an invalid chain definition, an unknown `--set` input or an unparseable/missing required input, an unknown `--from` step id, or `--resume` with no record or a record whose chain, branch, inputs or step plan do not match (§9). |

`--dry-run` exits 0 after printing the plan. There is no other exit code: the chain layer never
invents one, and a step's own code is never rewritten.

## 11. CLI surface

```text
aidw run --list [--json]
aidw run <chain> [--set k=v ...] [--resume] [--from <step-id>] [--dry-run]
```

- `--list` prints every configured chain with its declared inputs, each input's type and
  whether it is required, and exits 0. The order is **declaration order** — the order the
  `chains:` mapping declares and `load_chains` returns — never alphabetical and never otherwise
  re-sorted, so the output follows the config the operator reads. `--list --json` emits exactly
  the same content and order as one JSON object:
  `{"chains": [{"name": …, "inputs": [{"name": …, "type": …, "required": …}]}]}` (neither
  form prints `default`). This output is the discoverability surface that replaced the
  hardcoded chains once listed in `--help`, so it is complete, not best-effort.
- `<chain>` is a declared chain name and the only positional argument accepted — there is no
  hardcoded chain and no second invocation form (docs/specs/08-decisions.md §17 Z69, Z71). `--set` is the only
  input channel (§4.1), and `--pr`/`--yes`/`--skip-gates`/`--deny-gates`/`--gate-default`/
  `--strict`/`--parallel`/`--force-model`/`--max-iterations`/`--allow-incomplete-prereqs` are
  not options of `aidw run` at all, so passing one is the CLI's own exit-2 usage error before
  any chain is loaded. A broken or mis-versioned `chains:` block refuses at exit 2 (§10's row
  2) rather than falling back to anything.
- `--dry-run` prints the ordered plan — step id, type, workflow, resolved arguments or
  `unknown (dry-run)` for anything needing the network — spawns nothing, writes no chain record
  and exits 0.

`docs/specs/06-configuration.md` §14 carries this usage line as the CLI reference; the individual flags' help text
and refusal messages belong to the tasks that implement them (C3.3, C6.1).

## 12. The memoization boundary

- A **`script` step is never memoized.** It runs every time the chain reaches it, its output is
  not cached, and it is never consulted for verification. The motivating case is a setup step —
  initialising a codebase index — which is why memoization is out of scope rather than
  deferred behaviour a repo could come to depend on.
- **Verification gates remain inside workflows.** `aidw gate run <key> -- <command>` (one
  whole-repo verification per content tree, cited by a later stage instead of re-run) keeps its
  existing home and its existing reuse rule; it is deliberately **not** a step type and cannot
  be declared as one. A chain that wants verification runs a `workflow` step whose stages
  perform it, so the evidence, the ignore scope and the `reused:` citation stay where they are
  recorded.
- Re-running a chain re-runs its steps. The only way a step is not re-run is `--resume`
  skipping the steps the record already marks `succeeded` (§9).

---

## 13. Output

Every operator-visible line the chain layer prints comes from **one table** — `MESSAGES` in
`aidw/workflows/chain.py` — through **one** function, `_say`. Progress and plan lines go to
stdout, stops and refusals to stderr, and nothing else in the engine formats a string: three
step types each printing their own line is how formats drift (`docs/specs/08-decisions.md` §17 Z52, Z66).

| Line | When | Stream |
|---|---|---|
| `chain:  plan  <id>  <type>  <workflow>  args: <args>` | `--dry-run`, one per `workflow` step, in declared order | stdout |
| `chain:  plan  <id>  gate  <gate>  (checkpoint; nothing is prompted)` | `--dry-run`, one per `gate` step | stdout |
| `chain:  plan  <id>  script  run: <argv>  cwd: <cwd>  env: <env>` | `--dry-run`, one per `script` step | stdout |
| `chain:  <id>  (<workflow>)  succeeded` | a step that exited 0 | stdout |
| `chain <chain> stopped: step <id> (<workflow>) exited <code>.` | a `workflow` or `script` step that exited non-zero | stderr |
| `gate:   <gate> [<mechanism>]` | a `gate` step's outcome | stdout |
| `chain <chain> step <id>: gate <gate> was denied (<mechanism>) — the chain is blocked and needs a human (exit 3); no later step was run` | a denied `gate` step | stderr |
| `chain <chain> step <id>: cannot resolve <token> — <reason>; nothing was run` | an unresolvable token (exit 4) | stderr |
| `chain <chain> step <id>: precondition <token> is unmet — <reason>; nothing was run` | `on_unmet: fail` (exit 4) | stderr |
| `chain <chain> step <id>: precondition <token> is unmet — <reason>; there is nothing to do, so the chain ends here (on_unmet: end)` | `on_unmet: end` — **decision I2's message** | stderr |
| `chain complete.` | immediately after that line, and only there, at exit 0 | stdout |
| `chain:  auto-approving <gate> for step <id> (recorded as --skip-gates <gate>)` | decision I1's approval, for a step that runs | stdout |
| `chain:  resume  <chain-run-id>  (the newest chain record …)` | `--resume` adopted a record (§9) | stdout |
| `chain:  <id>  (<workflow>)  skipped (already succeeded)` | `--resume` skipped a `succeeded` row (§9) | stdout |

The rest of the table — the `--resume`/`--from` refusals and the two `script` launch failures —
is the same shape: the row name is the event, the text is the line.
A refusal is never printed to stdout.

Four rules make this section the contract rather than a sample:

- **A real run prints one line per step.** The line that names a step's id, its type and its
  workflow is the `--dry-run` **plan** row; a real run's outcome row names the id and the
  workflow only, and no separate start line is printed (`docs/specs/08-decisions.md` §17 Z52, Z66).
- **A stop names the chain, the step and the exit code** and goes to stderr — the same stream
  every refusal uses. A denied `gate` step keeps its own row and exit 3 (§10); a `script` step's
  stop renders `script` in the workflow slot because a script has no workflow.
- **`chain complete.` prints only after the graceful end.** It follows the `on_unmet: end` line
  and nowhere else: a chain whose every step succeeded prints its last outcome row and nothing
  more, which is decision I2's graceful exit-0 end and not a general success banner.
- **Two neighbours are not the chain layer's output.** `gates.decide` prints a `gate` step's
  header, summary and prompt itself, and each `workflow` step's stages print their own lines.
  The chain layer never repeats them, and this section never restates them.

Not operator lines, and deliberately outside this section: a `script` step's captured
`stdout`/`stderr` filenames under the chain record's directory (§3.3) — a filename is not a line
anyone reads to follow a chain.

---

## Related documents

- `docs/specs/04-workflows.md` §8.6 — the chain layer's pointer and the three invariants: I1 (exactly one gate a
  chain approves), I2 (a review that published nothing ends the chain at exit 0), H3.3 (exactly
  one roadmap tick per cycle).
- `docs/specs/target-repo-config.md` — every key named here: its type, default, provenance, the
  `chains:` block's shape and the `schema_version` table.
- `docs/specs/workflow-stages.md` — every stage a `workflow` step runs, with agent, prompt, arguments,
  conditions and gates.
- `docs/specs/03-gates-and-prompts.md` §6 (gates), §9 (run state and locks), §13 (git/GitHub safety), §14 (exit codes).
