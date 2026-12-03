# Summary — C3.2: Resolve `args:` against the real workflow signature

**Branch:** `07-C3.2` · **Spec:** `design.md` §8.6, `design.md` §17 (rows Z32, Z41, Z42, plus the
appended Z43), `docs/chain-contract.md` §4.2, `docs/tasks/07 - Configurable chains.md` (the C3.2
entry)

## 1. The problem it was solving

A chain step of type `workflow` may carry an `args:` block naming the arguments that workflow
should receive. Before this change nothing checked those keys against the workflow they were
aimed at: `load_chains` accepted the `workflows` mapping its predecessor task had left inert and
never consulted it. A chain could therefore declare a key the target workflow's `run()` does not
take, and the mistake surfaced only at execution time as a `TypeError` — mid-chain, after earlier
steps had already produced runs and worktrees, with no load-time refusal to point at the offending
line.

The contract text was already in place (`docs/chain-contract.md` §4.2, landed with decisions Z32
and Z42): every `args:` key is to be validated at load time against the workflow's real signature,
and nine parameters that only the caller may supply — the three roots `repo`/`aidt`/`workspace`,
the four gate parameters `approve_all`/`skip_gates`/`deny_gates`/`gate_default`, and the mode and
display flags `dry_run`/`stream` — must be refused exactly like an unknown key. Those nine matter
because each is assigned elsewhere: the roots are resolved by the engine and cannot be expressed by
any token form, the gate parameters are compiled from the step's `gates:` policy, which is the only
channel allowed to widen a gate outcome (§8.6's I1 invariant), and `dry_run`/`stream` belong to the
invocation — a chain-declared `dry_run` would be recorded as a `succeeded` step for a run that never
happened, and a later `--resume` would skip it forever. What was missing was the code that turns
that contract into a load-time error.

## 2. The core idea

The accepted set for a workflow is **derived, not curated**: it is that workflow's `run()` keyword
parameters minus the fixed nine-name engine-supplied set, computed in exactly one function,
`_accepted_args(run)`, which is the only place in the module allowed to call `inspect.signature`.
Everything else follows from that single subtraction. Because validation is one-directional — a
chain may pass any subset of the accepted keywords and the workflow's own defaults fill the rest —
a workflow signature that *grows* a keyword keeps loading, so the coupling this feature introduces
does not become a maintenance tax. And because the two refusal kinds ("not a keyword of this
workflow" and "engine-supplied") collapse into the one check `key not in` the derived set, a
workflow that lacks one of the nine names needs no special case: `review`, which declares no
`skip_gates`, simply has it fall outside its accepted set and is refused as an unknown key.

The competing option the recorded material names and rejects is accepting every keyword literally,
which would void §8.6's I1 gate-authority invariant rather than amend it and would leave the C4
engine to resolve a duplicate-keyword collision by precedence rule. A per-workflow whitelist is
rejected for the opposite failure: it would break §4.2's one-directional rule.

## 3. What was built, piece by piece

**The derivation, in one function.** `aidw/chain_registry.py` gains `_accepted_args(run)`,
returning `frozenset(inspect.signature(run).parameters) - ENGINE_SUPPLIED` with the subtraction
*inside* it, so no call site re-derives it and no call site inspects a signature. The module's
import set gains `inspect` and nothing else — no workflow module (the workflows import the
config/runner layer, so importing one back would cycle), no `target_config`, no I/O — and the
existing AST import-set test still asserts that set by equality.

**Two constants that name what config may not set.** `ENGINE_SUPPLIED` is a module-level
`frozenset` of exactly the nine caller-owned names. `GATE_PARAMETERS` is its four-name gate subset,
which exists for one reason: a refused gate parameter must point the reader at the step's `gates:`
key, because §7.2 is the only channel that may set a gate outcome, and a message that did not say
so would leave them guessing where the value belongs.

**The check itself.** The `workflows` mapping is threaded from `load_chains` down through
`_parse_chain` / `_parse_steps` / `_parse_step` to the `workflow` step's `args:` handling, where
each key is refused unless it is in the derived set. One `Issue(ERROR, …)` per offending key —
never aggregated, never a silently shortened chain, the discipline `validate_stage_list` already
establishes — on `source` exactly `chains.<chain>.steps[i].args.<key>`. That precise path is a
deliberate choice rather than a cosmetic one: the `…args` path stays the *value*-token errors'
(an embedded or malformed token), so `format_issues` output remains uniform and the exact-path
table test keeps holding. The message names the step `id`, the key, the **full** accepted set
(twelve names for `prompt`, never truncated) and whether the key is unknown to that `run()` or
engine-supplied.

**One raise site.** A `workflow:` name that is a `stage_registry.DEFAULTS` key but absent from the
injected `workflows` mapping raises `ChainFieldError`, eagerly on the first lookup. That is a
caller contract violation, not config a repository could fix by editing a file, so it is not an
`Issue`. The precedence is deliberate: the existing non-`DEFAULTS`-name refusal — an `Issue`, exit
2 — fires first and wins, so a renamed workflow still refuses cleanly instead of turning into a
traceback.

**Tests re-baselined and extended.** `tests/test_chain_registry.py` changed more than it grew,
because the shared fixture had been written against the pre-C3.2 literal block: `VALID_CHAINS`
declared `phase`, `pr`, `dry_run` and `iterations` for an `implement` step, of which `phase` and
`iterations` are not `implement.run()` keywords at all and `dry_run` is engine-supplied. The
fixture now declares `task_prompt_path`/`pr`/`resume`/`strict`, and `_load` injects the five real
workflow modules; the seam test became "keyword-only, required and consumed"; the import-set test
admits `inspect`. On top of that the file adds the §4.2 cases: an unknown key refused with the full
message, each of the nine engine-supplied names refused in its own issue (with the `gates:` pointer
for the four), the missing-mapping `ChainFieldError`, the eager-raise-versus-`Issue` precedence,
one-issue-per-key, purity against the real mapping, and a synthetic stub whose signature grows a
keyword to prove the derivation is live rather than whitelisted.

**The pin table.** The accepted sets for all five workflows are pinned as hand-calculated literals
in `ACCEPTED_BY_WORKFLOW`, deliberately never derived live from `inspect.signature`. A live
comparison would move both sides together whenever a signature changed and pass silently, voiding
the growth rule; a literal fails loudly until someone updates it on purpose. That is the mechanism
by which "a signature that grows a caller-supplied parameter is caught rather than exposed to
config" actually happens.

**The decision record.** `design.md` §17 gained one appended row, Z43, recording the implementation
and every prompt-fixed choice above. Z42 and §4.2 are untouched.

## 4. What it deliberately did not do

- **No `--list`, no typed `--set` parsing or coercion.** That is C3.3, a separate task with its own
  CLI surface and exit-code rules.
- **No `aidw doctor` chain validation.** That is C3.4; the loader this task completes is a
  dependency of it, not a substitute.
- **No token value resolution.** C4.2 owns resolving token *values*, exiting 4 for a well-formed
  token whose value is absent, and actually invoking the workflow's `run()`. This task validates
  `args:` **keys** only.
- **No `gates:` values and no protected-gate rule.** C5.3 owns `approve|deny|ask` and the rule that
  keeps a chain from widening a protected gate. Here the `gates:` key is only *named* in a refusal
  message.
- **No widening of any `run()` signature.** The chain is a caller; a chain that cannot express
  something is a token-vocabulary gap for C4.3, not a reason to change a workflow.
- **No change to `docs/schema/aidw-config.schema.json` or `docs/target-repo-config.md`.** The
  schema's `args` node stays an unenumerable object, and the config doc's `chains` row never claimed
  `args` keys.
- **No reword of `docs/chain-contract.md` §4.2.** Its exclusion paragraph and heading had already
  landed via PR #209 and its heading is pinned by `tests/test_design_doc.py`. This is a recorded
  deviation rather than an oversight: the roadmap entry lists §4.2 among the deliverables, but the
  task prompt states the paragraph is already merged and must not be re-added or reworded, and the
  tree carries the contract text unchanged.
- **No dependency added.** `uv.lock` is untouched.
- **No commit, push or pull request.** Delivery belongs to the `/pr` stage.

## 5. Verification

All gates were recorded on 2026-12-03 against tree `f93bc3ce5770`, with the scope
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks
--ignore docs/task-prompts`. Install passed (`uv sync --frozen`, "Checked 19 packages"); the build
produced both `aidt-1.7.0.tar.gz` and `aidt-1.7.0-py3-none-any.whl`; the full suite passed with
`2924 passed in 58.99s`; `aidw doctor` reported `25 checks: 0 failed, 2 warning(s)`, where both
warnings are pre-existing and unrelated (a dirty working tree, and an absent `.mcp.json`);
`aidw agents validate --strict` reported 11 agent configs with zero errors and zero warnings; and
`aidw prompts check` reported zero errors and zero warnings. `git diff --check` produced no output
at exit 0.

Two rows are honest non-results rather than passes. **Lint is `unverified`**: this repository
configures no lint, formatter or type-checker — `AGENTS.md` states that `pytest` is the only
verification — so there is no command to run. And the per-file counts for
`tests/test_chain_registry.py` and `tests/test_design_doc.py` are **not separately reported**: both
modules are inside the single full-suite invocation, and the recording stage deliberately bought no
second or subset run to manufacture a per-file number. Each of the task-specific gates in the build
results is marked as covered by that same full-suite run, by named test, rather than by an
independent execution — including the unknown-arg refusal, the nine engine-supplied names with the
`gates:` pointer for the four, `review`'s `{pr, strict, force_model}` set, the hand-calculated
accepted-key table for all five workflows, the synthetic signature growth, the confinement of
`inspect.signature` to `_accepted_args`, the eager `ChainFieldError` against a renamed workflow, one
issue per key, and purity against the real injected mapping. Nothing failed, and nothing was
retried and fixed.
