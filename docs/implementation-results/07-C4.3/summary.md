# Summary — 07-C4.3: worktree, PR and task-prompt discovery tokens

## 1. The problem it was solving

Configurable chains could already be loaded, validated and executed, but the tokens a chain
actually needs in practice were only half wired. The engine had one resolver family (`input`)
and the chain registry already carried the five `builtin` names — `task_worktree`,
`pr_worktree`, `pr_number`, `task_prompt` and `review_followups` — without any resolver behind
them, so any chain that asked the repository where the task worktree, the PR worktree, the PR
number, the task prompt or the review's "did it publish follow-ups?" answer was, simply could
not run. The only code that knew how to answer those questions was a set of four inline
discovery helpers buried inside `aidw/workflows/run.py`, written against the fixed shape of the
legacy chains rather than against a chain's declared inputs.

The absence mattered for two reasons. First, without those tokens a chain cannot express the
behaviour the design already promises: decision I2 — a review that published nothing means the
chain ends at exit 0 rather than failing — and its pre-I2 fallback where an absent review record
of a known PR counts as "published nothing" could not be reproduced in a configurable chain at
all. Second, the discovery helpers had never been forced to agree on one branch spelling: the
task worktree, the PR number and the review state each derived repo state their own way, and
nothing guaranteed that a chain declaring `phase`/`task` inputs would resolve all five built-ins
against the *same* branch. A chain with no `phase`/`task`, or with a malformed
`repo.branch_pattern`, would have raised a `KeyError` or a load error — an exit code outside the
contract's closed set — rather than failing closed the way §4.1 and §10 require.

## 2. The core idea

The central decision was to widen the resolver protocol **once**, before adding five resolvers
to it: a single frozen `ChainContext(repo, aidt, workspace, inputs, dry_run)` replaces the old
`(form, inputs)` pair (recorded as Z53 (a)). Everything else follows from that shape. Because
the context carries the chain's resolved inputs, the built-ins can read `$input.phase` and
`$input.task` — §4.1's reservation — instead of being handed ad-hoc arguments. Because it
carries `dry_run`, a resolver can honour the promise that a plan makes no `gh` call, without the
engine having to know which resolvers are network-backed. And because every resolver now has the
same signature, the engine can render an absent-but-registered built-in as
`unknown (dry-run)` and keep printing the plan, which is what §11 promises.

The second half of the idea is that there is exactly **one** branch spelling and exactly **one**
branch→PR derivation. Every built-in derives the branch through
`implement.derive_branch_name(repo.branch_pattern, ...)` and the PR number through a single
shared derivation, so the tokens stay atomic: `pr_worktree` and `review_followups` derive the PR
number internally rather than composing a `pr_number` token. The build results record the
alternative that was rejected — per-token special-casing, and copying `run.py`'s
`review_published_followups`, which returns `None` for an absent record; inverting that value
would have made `on_unmet: end` end on "no review ran" and broken I2, so the token deliberately
does not carry it verbatim.

## 3. What was built, piece by piece

The discovery layer came first, as a new `aidw/discovery.py` sitting beside `aidw/git.py` and
`aidw/github.py`. It rehomes the four inline helpers from `run.py` — the task-worktree locator,
the task-prompt glob, the PR-number finder and the review-follow-up predicate — behind one
branch→PR derivation, and reports absence through a single `DiscoveryError` rather than each
caller inventing its own "not found" value. Reimplementing rather than deleting matters here:
`run.py` and `tests/test_run_workflow.py` had to stay green until C7.1 removes them, so the
legacy helpers remain in place and the new module is the copy the chain engine uses. No `git`
helper moved out of `git.py`, which is why `tests/test_git.py` is untouched although the task
prompt allowed for it.

On top of that layer, `aidw/workflows/chain.py` gained the `builtin` family registered in
`RESOLVERS` — the engine's one registration point — keyed by the `("builtin", name)` form the
chain registry already produces. Each resolver returns the type its §5.4 row declares
(`path`→`Path`, `int`→`int`, `bool`→`bool`), and `resolve_token` renders `UNKNOWN_DRY_RUN`
whenever a registered resolver reports absence under `--dry-run`, so nothing raises out of a
plan and the plan still exits 0. `aidw/chain_registry.py` gained no resolver and no import; its
purity and pinned import set are asserted elsewhere and the engine continued to own
`RESOLVERS`.

The failure contract is the subtle part of the registration. A chain that legally declares no
`phase`/`task` (§4.1 permits it, and the loader checks nothing) now resolves **unmet** — exit 4
via `UnresolvableToken`, or exit 0 under `on_unmet: end`, or `unknown (dry-run)` — naming the
missing input, rather than indexing into `inputs` and producing a `KeyError` with an exit code
outside §10's set. The same fail-closed treatment applies to a `derive_branch_name` result of
`None` from a malformed `repo.branch_pattern`: unresolvable is exit 4, never a load-time exit 2
from the engine. For the PR-derived tokens the build recorded a rule that the contract does not
name: when the shared derivation yields no recorded PR for the branch — the first run of any
chain, whose `implement` has not opened a PR yet — `pr_number`, `pr_worktree` and
`review_followups` are all unmet, and `pr_worktree` short-circuits *before* any `gh` call. That
avoids `gh pr view None` and, more importantly, a `None == None` match across review runs that
recorded no PR number at all. Because §5.4's unmet rows presuppose a derived PR and do not name
this case, the rule is recorded in `design.md` §17 as a new row (Z54) rather than as a contract
edit; no further row was needed.

Preconditions are the other delivered behaviour. The engine shipped none in C4.2, so this task
owns the evaluation of `requires:`/`on_unmet` and runs it **before** dispatching any step. Each
entry's `token:` is resolved; absence — or `False`, for a token whose type is `bool` (§6) — is
unmet. `fail`, the default, prints the unmet message naming the step, the token and the reason
and returns exit 4; `end` prints the "nothing to do" message and returns exit 0. Several unmet
entries in one list take the stronger outcome, any `fail` winning, because a `requires:` list is
a set of requirements and declaration order should not be able to turn a failure into a silent
exit 0. Under `--dry-run` this evaluation never stops the plan: `unknown (dry-run)` is never
unmet, and a resolvable `False` — a recorded `followups_published: false` needs no `gh` — neither
fails nor ends it, so every step's plan line still prints and the run exits 0. The step is never
dispatched and its run row stays `planned`: recording a failure would fabricate an attempt that
never ran, and `skipped`/`skip_reason` belong to C5.1/C5.2. Both new operator-visible lines live
in the engine's single `MESSAGES` table, so C6.2 can pin them later without hunting for strings.

The tests follow the same split. `tests/test_chain_tokens.py` is new with 24 tests covering each
token's resolved value and unmet path, the no-recorded-PR rule, the no-`phase`/`task` and
malformed-branch-pattern cases, dry-run `unknown`, the boolean-precondition rule and a seeded
property test. `tests/test_chain_workflow.py` re-baselines its three temporary assertions to the
world this task creates: `RESOLVERS` keys are now `{"input", "builtin"}`, the no-resolver exit-4
case uses a `step`-family token whose reason names `07-C5.2` instead of `pr_number`/`07-C4.3`,
and the dry-run unknown case uses an absent built-in rather than an unregistered `pr_number`.
Those three tests also build a `ChainContext`, since the protocol they exercise changed shape.

## 4. What it deliberately did not do

The scope edge is the C5–C7 tasks, and each stopping point has a reason recorded in the build
results. The `step` family (`<step>.output.<key>` tokens and `script` artifacts) belongs to
C5.2, so a `step`-family token remains unresolvable — exit 4 on a real run, `unknown (dry-run)`
under a dry run — and that is why the re-baselined test names `07-C5.2`. `gate` and `script`
steps are C5.1, and per-step `gates:` policy is C5.3, so `gate`/`script` steps are still refused
at exit 2 and `gates:` is never compiled. C6.1 owns `--resume`/`--from <step-id>` and
precondition re-evaluation across attempts; here preconditions are evaluated on the forward run
only. C6.2 owns byte-pinned output: the two new messages live in the one `MESSAGES` table but no
golden strings are pinned, deliberately, so that pinning stays that task's job.

C7.1 owns deleting `aidw/workflows/run.py` and the legacy chains. This task reimplements their
discovery logic in `aidw/discovery.py` and leaves `run.py` and its three chains in place, which
is why `tests/test_run_workflow.py` is expected to keep passing unchanged rather than being
retired. Finally, no pull request was opened by this stage — the delivery stage owns that.

## 5. Verification

Every gate the repository configures passed. `uv sync --frozen` completed (`Checked 19 packages
in 1ms`). The full suite ran through `aidw gate run suite`: `3099 passed in 51.36s`, gate
`suite`, tree `4b79eed4253a`. `uv run --frozen aidw doctor` passed with `26 checks: 0 failed, 2
warning(s)` — the two warnings being the dirty working tree and a missing `.mcp.json` — and
`aidw agents validate --strict` passed with 11 agent configs and no errors or warnings. `aidw
prompts check` passed with 0 errors and 0 warnings. `git diff --check` produced no output and
exited 0. All four `aidw gate run` invocations were scoped with `--ignore
docs/implementation-results --ignore docs/architecture --ignore docs/tasks
--ignore docs/task-prompts`, which is the configured allowance for paths a gate cannot read.

Two honest gaps are recorded rather than smoothed over. This repository declares no lint and no
build gate — `AGENTS.md` names exactly five — so the template's Build row is omitted instead of
being filled with an invented command; that is a documented deviation, not a skipped check.
And the per-file test subsets were not re-run to obtain separate counts: the task-specific gates
(all five built-ins' resolved and unmet paths, the no-recorded-PR rule, `pr_number`'s filtering,
dry-run `unknown` including a `requires:`-bearing plan, the boolean-precondition rule, the
real-CLI exit-0/exit-4 behaviours, the purity of precondition evaluation, the re-baselined
assertions and `tests/test_run_workflow.py`) are recorded as passing **as part of the single
3099-test full-suite run above**, not by individual invocations. A property test with seed
20261216 over 16 runs is part of that same run. Nothing in this stage was re-executed: the
outcomes above are the ones the build results already recorded.
