# Preflight — 07-C4.3

- Verdict: NEEDS A DECISION FIRST
- Phase: 07
- Task: C4.3
- Date: 2026-12-04T06:18:10Z
- Branch: 07-C4.3-preflight
- Base commit: 3248ddc
- Focus: —
- Supersedes: —
- Decision: B (boolean precondition + absent-resolves-true), A (widened resolver protocol), A (phase/task branch) — 2026-12-04, recorded as `design.md` §17 Z53; the spec amendments are applied on branch `07-C4.3-preflight`, so the entry is READY once the roadmap text below is applied by `I7` (update-roadmap).

## Verdict

**NEEDS A DECISION FIRST.** The entry is legible and its predecessors are all ticked, but three
mechanisms it builds on are not fixed by the specs: the shipped resolver protocol cannot reach
repo/state context or `--dry-run` (F2), `requires:`/`on_unmet` is loaded but evaluated nowhere and
C4.3's Done-when presupposes it (F3), the `review_followups` token cannot reproduce decision I2 in
either direction (F4), and nothing says which branch/PR a built-in resolves against (F5). Two
premises in the entry are simply false today — the resolvers are said to belong in the pure
`chain_registry`, and the inline `run.py` logic is said to be "replaced" although `run.py` must keep
working until C7.1 (F1, F7). The remaining findings are mechanical.

## Findings

| # | Class | Finding | Evidence |
|---|---|---|---|
| F1 | Stale task text (wrong home) | `Deliverable:` names `aidw/chain_registry.py` for "the built-in token table **and its resolvers**". The name table is already there, the module is purity-pinned by an equality check on its imports (no `os`/`pathlib`/workflow import), and Z51(b)/Z52 say it gains **no** resolver — the registration point is the engine's `RESOLVERS`. | `aidw/chain_registry.py:219` (`BUILTIN_TOKENS`), pinned by `tests/test_chain_registry.py:1526-1534`; `tests/test_chain_registry.py:1648-1672`; `aidw/workflows/chain.py:171` (`TokenResolver`), `:196-201` (`RESOLVERS`); `design.md:2315` (Z52 "`chain_registry` gained **no** resolver") |
| F2 | Half-implemented idiom + Owner decision | The shipped resolver protocol cannot express **any** of the five built-ins: a resolver receives `(form, inputs)` only — no `repo`, `aidt`, `workspace` or `dry_run` — and `resolve_token` renders `unknown (dry-run)` **only** for a family with no resolver. A *registered* built-in that is unmet would raise out of the plan, contradicting §11's "`--dry-run` … exits 0". Z51(b) says "the binder below is never edited", so the shipped seam and this task's Done-when cannot both hold. | `aidw/workflows/chain.py:171`, `:236-241`; `docs/chain-contract.md:413-416`; `design.md:2315` (Z51 (b), Z52 "the engine owns one resolver registration point") |
| F3 | Ordering/ownership gap | `requires:`/`on_unmet` are validated at load and **evaluated nowhere**. C4.3's Done-when ("is unmet (exit 4) when the worktree is absent") and `Tests:` ("each unmet case") presuppose the mechanism; no Deliverable item and no §17 row assigns it. Z52 defers it as "(C4.3/C5.2/C6.1)" — three candidate owners, one of which is this task. | `grep -n "requires\|on_unmet" aidw/workflows/chain.py` → no match; only load-time validation in `aidw/chain_registry.py`; `design.md:2315`; `aidw/workflows/chain.py:505-520` (dispatch path has no precondition step) |
| F4 | Owner decision (I2 cannot be expressed) | `review_followups` is a `bool` whose unmet condition is "no review run is recorded" (§5.4), and unmet is defined as **absence only** (Z33: "no implicit default from anything but absence"). So `on_unmet: end` ends the chain when the record is *absent* — today that runs `fix` (I2's pre-I2 fallback) — while a review that recorded `followups_published: false` is *met* and runs `fix` — today that is exactly the graceful exit 0. Both halves of I2 are inverted by the contract's own token definition. | `aidw/workflows/run.py:147-166` (three-valued: `True`/`False`/`None`), `:438-439` (`is False` → end, `True`/`None` → run fix); `design.md:1326` (I2 "an absent record keeps the pre-I2 behaviour of running `fix`"), `:2296` (Z33); `docs/chain-contract.md:265`, `:278` |
| F5 | Undefined subject + Owner decision | "for the branch" and "of the PR" are defined nowhere. `task_worktree` must derive the branch from `repo.branch_pattern`, which needs `phase` and `task`, but §4.1 reserves no input names and nothing says a built-in may read chain inputs at all (its resolver signature gets them, but the contract never grants that). Three of the five tokens have no defined parameter. | `docs/chain-contract.md:261-265`; `:169-182` (§4.1's only input keys are `type`/`default`); `aidw/workflows/chain.py:171`; `aidw/workflows/implement.py:324` (`derive_branch_name(pattern, *, phase, task)`) |
| F6 | Contradiction inside one section | §5.4's prose lists `pr_number` among "the network-dependent built-ins" while its own table row says "never a second `gh` query". The entry inherits the ambiguity as "the network-dependent tokens", unenumerated — recurring failure mode 7. | `docs/chain-contract.md:263` vs `:268-269`; `design.md:1326` ("never a second GitHub query") |
| F7 | Stale task text (parity claim) | "replacing the imperative logic currently inline in `run.py`" is false at this point: `run.py` and the new engine coexist until C7.1 deletes the module, and C4.2's Notes forbid breaking `tests/test_run_workflow.py` first. C4.3 **reimplements** the four functions as tokens; C7.1 removes the originals. | epic C7 intro in `docs/tasks/07 - Configurable chains.md` ("Until C7.1 lands, `run.py` and the new engine coexist"); C7.1 `Done when` (:215); C4.2 Notes (:167) |
| F8 | Missing `Tests:` rows | Three existing assertions must move and the entry names none of them: `chain.RESOLVERS.keys() == {"input"}` plus the `07-C4.3` reason string, the exit-4 case that uses `pr_number` as "no resolver in this build", and the dry-run case that uses `pr_number` as its `unknown (dry-run)` example. | `tests/test_chain_workflow.py:692-706`, `:656-690`, `:849-861` |
| F9 | Missing citation | The five tokens' types, resolution and unmet conditions are `docs/chain-contract.md` §5.4 (§5.2/§6 for the rules), and the entry cites neither document although its sentences are near-verbatim §5.4 and every sibling task cites the contract. | `docs/chain-contract.md:257-290`; entry `docs/tasks/07 - Configurable chains.md:169`; siblings `:103`, `:122`, `:139`, `:146`, `:157` |
| F10 | Missing Deliverable item | No `design.md` §17 row in the Deliverable, although an implementation row is this phase's pattern (C4.1, C4.2) and the answers to F2/F4/F5 need recording. The next free id is **Z53** (last row is Z52; no `Z53` exists anywhere in the tree). | `design.md:2315`; `grep -o "Z[0-9]+" design.md | sort -u -V | tail` → `Z45…Z52` |
| F11 | Trap (message home) | "printing the same copy-pasteable `git worktree add` command" inside a token resolver contradicts C4.2's one-message rule: every operator-visible line goes through `_say`/`MESSAGES`, and C6.2 pins those strings. An unmet message needs a new `MESSAGES` key, not a `print` in a resolver. | `aidw/workflows/chain.py:90-110`; `docs/chain-contract.md:261`; C4.2 Notes (:167, "collect them in one function") |
| F12 | Trap (exit-code parity) | A `task_prompt` token that is unmet by §6 exits **4**; today the same condition (no prompt found after `prompt`) stops the chain at **2** with its own message. The change is contract-fixed but is a behaviour change the prompt must state, and C7.1's example chain will need `on_unmet` set deliberately. | `aidw/workflows/run.py:233-240` (returns 2) vs `docs/chain-contract.md:264`, `:390` |
| F13 | Missing `Gate impact:` line (H10) | No `Gate impact:` line, while the task amends `docs/chain-contract.md`, whose required phrases (`task_worktree`, `` `on_unmet: fail` ``, `` `on_unmet` is `end` ``) are pinned. | entry `:169-173`; `tests/test_design_doc.py:517-538` (`CHAIN_CONTRACT_REQUIRED`) |

## Premises verified

Every claim below was checked against the tree at `3248ddc`; it is recorded so the next run does not
redo it.

| Claim | Verdict | Evidence |
|---|---|---|
| The entry is unticked and is the phase's only `C4.3` | true | `uv run aidw tasks --phase 07` → `[ ] 07 C4 C4.3`; `File: 07 - Configurable chains.md:169` |
| Every predecessor is ticked (`Depends on C4.2`, and C4.2's own C3.x/C4.1 set) | true | `uv run aidw tasks --phase 07` → C1.1, C2.1, C2.2, C3.1–C3.4, C4.1, C4.2 all `[x]` |
| All four named `run.py` functions exist, and the prompt lookup has a fifth unnamed helper | true | `aidw/workflows/run.py:67` (`_resolved_task_prompt`), `:81` (`_locate_task_worktree`), `:124` (`find_pr_number`), `:147` (`review_published_followups`), `:54` (`find_task_prompt`, called by `:78`) |
| `task_worktree` can derive the branch "exactly as the workflows do" through one formatter | true | `aidw/workflows/implement.py:324` (`derive_branch_name`), used by `run.py:99` and `prompt.py:2806` ("through `implement`'s one formatter so both workflows cannot drift") |
| The `git worktree add` command today is a reusable helper, not an inline string | true | `aidw/workflows/implement.py:229` (`worktree_add_command`); message at `run.py:107-113` |
| `pr_worktree`'s one `gh pr view` has a shipped helper, and the PR-head→worktree pattern exists twice | true | `aidw/github.py:217` (`pr_view`, fields include `headRefName` at `:62`); `aidw/git.py:311` (`worktree_for_branch`); `aidw/workflows/review.py:325`+`:382`, `aidw/workflows/fix.py:1165`+`:1250` |
| `pr_number` today re-reads the newest `implement` run's `pr.number` and never calls `gh` | true | `aidw/workflows/run.py:124-145`; `tests/test_run_workflow.py:316-322` pins it |
| `review_published_followups` is the I2 predicate over every `review` run of the PR | true | `aidw/workflows/run.py:147-166` (`state.workflow == "review" and state.pr["number"] == pr`, `any(flags)`) |
| `task_prompt` reads inside the task worktree, not the control worktree (non-dry) | true | `aidw/workflows/run.py:231`, `:378` — `prompt_root = repo.root if dry_run else worktree` |
| The built-in token names are **already** in `chain_registry`, and the loader already accepts all five in `requires:` | true | `aidw/chain_registry.py:219`; `_token_form` `:379-391`; `tests/test_chain_registry.py:1526-1534` (closed set), `:1777` (property fixture) |
| `chain_registry` cannot host resolvers (purity + pinned import set) | true | `tests/test_chain_registry.py:1648-1672` (equality on imports; no `os`, no `pathlib`, no workflow module) |
| The engine has one registration point, and it currently registers `input` only | true | `aidw/workflows/chain.py:171`, `:196-201`, `:241` |
| The engine already names C4.3 as the owner of an unimplemented `builtin` family | true | `aidw/workflows/chain.py:85-87` (`TOKEN_FAMILY_OWNER`), `:82` (`UNKNOWN_DRY_RUN`) |
| `--dry-run` writes no chain record and exits 0 | true | `aidw/workflows/chain.py:495-506`; `docs/chain-contract.md:413-416` |
| §8.6 is now a pointer plus I1/I2/H3.3, and I2 carries the absent-record rule the token contradicts | true | `design.md:1301-1345`, I2 at `:1326` |
| The contract fixes all five tokens and their unmet conditions | true | `docs/chain-contract.md:257-269` |
| Exit 4 is the unmet-precondition code; exit 2 is config/usage | true | `docs/chain-contract.md:390`, `:382-396` |
| `five gates green` means exactly the five `AGENTS.md` commands, and no gate is added here | true | `AGENTS.md` "Gates — run exactly these, and only these" (5 commands); no CI/config key in scope |
| Next free §17 id is Z53 | true | `design.md:2315` is Z52; `grep` finds no `Z53` |
| No prompt / results folder / new test file pre-exists | true | `docs/task-prompts/` has `07-C4.1/4.2` only; no `docs/implementation-results/07-C4.3/`; no `tests/test_chain_tokens.py` |
| The roadmap parses without id collapse and the file is format-valid | true | parser guard → `198 tasks, none collapsed`; `uv run aidw tasks --validate` → exit 0 |

## What AIDW's own preflight said

`uv run aidw prompt 07 C4 C4.3 --dry-run --no-fetch` (exit 0), verbatim:

```text
[dry-run] a real run requires the base branch `main` (currently `07-C4.3-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C4.3`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
branch-setup (planned): worktree add -b 07-C4.3 /Users/phil/software-projects/aidt-workspace/07-C4.3 main
task:   Add the worktree, PR and task-prompt discovery tokens
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

No refusal: predecessor check, base check and cited-spec check are all clean, so this is **not** a
code-3 or code-4 AIDW failure. `--no-fetch` was kept: the freshness of `origin/main` is not a
questioned premise here.

**Environment** (decides whether a *real* run can start, not the task's quality):

- branch `07-C4.3-preflight`, `git status --short` empty — the **control tree is clean**;
- `git worktree list` → `bare.git` (bare), `main` `3248ddc`, `07-C4.3-preflight` `3248ddc`;
- **no `07-C4.3` branch or worktree exists**, so the planned run would create both
  (`worktree add -b 07-C4.3 … main`);
- a real `aidw prompt` from here would still **refuse at exit 4** for the base branch: it requires
  `main` and this checkout is `07-C4.3-preflight`.

## Decision

Recorded 2026-12-04, owner of 07-C4.3. All three recommendations accepted; the spec amendments the
report proposed are applied on branch `07-C4.3-preflight` and recorded in the resolved-decisions log
as `design.md` §17 **Z53**. The roadmap entry was **not** edited (`I7` owns `docs/tasks/*.md`); its
replacement text below is the remaining work.

1. **`review_followups` / decision I2 — option B chosen.** A `bool` token is unmet when it resolves
   `false` as well as when it is absent, and `review_followups` resolves `true` for an absent record.
   Rejected: A (keep absence-only unmet and amend §8.6 I2), because §8.6's I2 is the authoritative
   invariant and states the absent record keeps the pre-I2 behaviour of running `fix`, which option A
   would withdraw while this phase's exit criteria promise to carry I2 into configuration.
   Applied: `docs/chain-contract.md` §5.4 (`review_followups` Unmet cell, §5.4 prose) and §6 (the
   boolean-precondition rule).
2. **Resolver protocol — option A chosen.** `TokenResolver` widens once to take a frozen chain
   context (repo, aidt, workspace, dry_run), and `resolve_token` renders `unknown (dry-run)` when a
   resolver reports a value absent under a dry run. Rejected: B (per-run factory — two registration
   paths for one property, and the binder changes anyway) and C (pre-seeding — eager `gh pr view` on
   every chain). Applied: `docs/chain-contract.md` §5.4 (the enumerated dry-run set) and the Z53 row,
   which records that this amends Z51 (b)'s "binder is never edited" at the protocol level while the
   one-registration-point property survives.
3. **Branch identity — option A chosen.** Chain inputs `phase` + `task` (type `string`) feed
   `derive_branch_name(repo.branch_pattern, …)`; `pr_number` is the newest `implement` run for that
   branch, and `pr_worktree`/`task_prompt`/`review_followups` resolve against that branch, its
   worktree or its PR. Rejected: B (the chain record's earlier `implement` run branch — works only
   after `implement`) and C (control-worktree HEAD — no workflow derives the branch that way).
   Applied: `docs/chain-contract.md` §4.1 (the two reserved input names) and §5.4 (the branch rule).

**Verdict status:** the tree this pass judged stays described by the header's verdict line. `Z53` and
the contract paragraphs are now in the tree, so the decision half is clear; what still clears
`NEEDS A DECISION FIRST` is applying the entry replacement below through `I7`, after which C4.3 is
**READY** (its remaining findings F7–F13 are mechanical corrections carried in that text).

## Proposed entry replacement (proposal only — do not apply)

The roadmap is `I7`'s file; its postcondition is a byte-exact checkbox flip (Z13). Route: `aidw run`'s
update-roadmap stage, or the owner's own edit.

```diff
-- [ ] **C4.3. Add the worktree, PR and task-prompt discovery tokens** (Design 1.1, Design 9.1, Design 8.6, Design 17)
-  - Done when: the built-in tokens `task_worktree`, `pr_worktree`, `pr_number`, `task_prompt` and `review_followups` resolve from repo state and earlier chain steps, replacing the imperative logic currently inline in `run.py` (`_locate_task_worktree`, `find_pr_number`, `_resolved_task_prompt`, `review_published_followups`); `task_worktree` derives the branch from `repo.branch_pattern` exactly as the workflows do and is unmet (exit 4) when the worktree is absent, printing the same copy-pasteable `git worktree add` command the chain prints today; `pr_worktree` costs one `gh pr view` and is unmet (exit 4) when the PR head has no local worktree; `pr_number` re-reads the newest `implement` run's recorded state for the branch rather than querying `gh`; `review_followups` is the I2 predicate over every `review` run of the PR; `--dry-run` reports the network-dependent tokens as `unknown (dry-run)` without running `gh`. Five gates green.
-  - Deliverable: `aidw/chain_registry.py` (the built-in token table and its resolvers), a shared discovery module if the logic is large enough to warrant one, and the tests below.
-  - Tests: new `tests/test_chain_tokens.py` (each token's resolved value, each unmet case, the `git worktree add` message, the dry-run unknown path, `pr_number` ignoring other branches and workflows), `tests/test_git.py` if a helper moves.
-  - Notes: These four functions are the reason this phase exists — they are the chain's real behaviour, and they must land as tokens, not as special-cased code inside the engine. `task_prompt` must read inside the **task worktree**, not the control worktree, matching today's `prompt_root = repo.root if dry_run else worktree`. Depends on C4.2.
+- [ ] **C4.3. Add the worktree, PR and task-prompt discovery tokens** (Design 1.1, Design 9.1, Design 8.6, Design 17, docs/chain-contract.md §5.4, §6)
+  - Done when: the five built-ins are registered as the engine's `builtin` family in `RESOLVERS` and resolve from repo state and earlier chain steps, **reimplementing** the logic that stays inline in `run.py` until C7.1 deletes it (`_locate_task_worktree`, `find_task_prompt`/`_resolved_task_prompt`, `find_pr_number`, `review_published_followups`) — `run.py` and `tests/test_run_workflow.py` must stay green in this task; `task_worktree` derives the branch from `repo.branch_pattern` through `implement.derive_branch_name` exactly as `prompt`/`implement` do and is unmet (exit 4) when the worktree is absent, with `implement.worktree_add_command`'s copy-pasteable command in the unmet message; `pr_worktree` costs one `gh pr_view` call and is unmet (exit 4) when the PR head has no local worktree; `pr_number` re-reads the newest `implement` run's recorded `pr.number` for the branch rather than querying `gh`; `review_followups` is the I2 predicate over every `review` run of the PR; `requires:`/`on_unmet` are evaluated before dispatch (the C4.2 engine does not evaluate them), `fail` → exit 4 and `end` → exit 0; `--dry-run` renders `pr_worktree` and every other unmet built-in as `unknown (dry-run)` without running `gh` and still exits 0. Five gates green.
+  - Deliverable: `aidw/workflows/chain.py` (the `builtin` family in `RESOLVERS`, the widened resolver protocol, the `requires:`/`on_unmet` evaluation, one `MESSAGES` key for the unmet line), a new `aidw/discovery.py` for the four discovery functions beside `aidw/git.py`/`aidw/github.py`, `docs/chain-contract.md` (§5.4's branch/PR source and dry-run set, §6's boolean-precondition rule), `design.md` §17 (the next free row, appended — never renumbered), and the tests below. `aidw/chain_registry.py` is **not** a deliverable: `BUILTIN_TOKENS` already carries the five names (`:219`) and the module gains no resolver and no import.
+  - Tests: new `tests/test_chain_tokens.py` (each token's resolved value, each unmet case, the `git worktree add` message, the dry-run unknown path, `pr_number` ignoring other branches and workflows), re-baselined `tests/test_chain_workflow.py` (`:692-706`'s `RESOLVERS.keys() == {"input"}` and the `07-C4.3` reason, `:656-690`'s exit-4 case which uses `pr_number` as the no-resolver token, `:849-861`'s dry-run `unknown` case), and `tests/test_git.py` if a helper moves.
+  - Notes: These four functions are the reason this phase exists — they are the chain's real behaviour and must land as tokens, not as special-cased code inside the engine; "replacing" is the phase's end state (C7.1 deletes `run.py`), not this task's. `requires:`/`on_unmet` evaluation is **this** task's (Z33 fixes the rule, Z52 records that C4.2 shipped none). `task_prompt` must read inside the **task worktree**, not the control worktree, matching today's `prompt_root = repo.root if dry_run else worktree`; note that its unmet code is 4 where `run.py` today returns 2, and that a chain reproduces the old path only by choosing `on_unmet` deliberately. Keep every operator-visible line in C4.2's `MESSAGES` table — C6.2 pins the strings. Gate impact (H10): no stage id, `when=` token, config key, prompt, agent id, checker or CI gate moves and `uv.lock` is untouched; `docs/chain-contract.md` §5.4/§6 gain text whose required phrases `tests/test_design_doc.py` already pins (`task_worktree`, `` `on_unmet: fail` ``, `` `on_unmet` is `end` ``) and `design.md` gains the §17 row. Depends on C4.2.
```

The sentences that change if §10 answers differently are the branch/PR rule (F5), the
`review_followups` unmet cell (F4) and the widened resolver protocol (F2); the rest is mechanical.

## Proposed amendment text (offer, do not apply)

**A1 — `docs/chain-contract.md` §5.4, lines 267-269** (F6 + the dry-run rule F2 needs):

> A built-in is resolved from repo state and earlier chain steps, not from a step the chain
> declares, and no built-in is writable. Under `--dry-run` the network-dependent built-in
> (`pr_worktree`) resolves to `unknown (dry-run)` and no `gh` call is made; **every** built-in whose
> value is absent also renders `unknown (dry-run)` under `--dry-run` rather than stopping the plan,
> because a plan exits 0 (§11). `pr_number` and `review_followups` read run state only and never a
> `gh` call.

**A2 — `docs/chain-contract.md` §5.4, one sentence after the table** (F5, pending the owner's answer):

> The branch a built-in resolves against is the task branch
> `derive_branch_name(repo.branch_pattern, phase=<input>, task=<input>)` — the same formatter
> `prompt` and `implement` use — so `phase` and `task` are the only input names a built-in reads;
> §4.1 records that reservation. `pr_number` is the newest `implement` run recorded for that branch,
> `pr_worktree` its PR's head worktree, and `review_followups` the I2 predicate over that PR.

**A3 — `docs/chain-contract.md` §6, after the `on_unmet` table** (F4, pending the owner's answer):

> A `bool` token is unmet when it resolves to `false` as well as when it is absent: this is the only
> place a token's *value* participates in `on_unmet`, and it exists because Z33 makes `on_unmet` the
> contract's only conditional. `review_followups` resolves `true` when no `review` run of the PR is
> recorded, preserving decision I2's pre-I2 fallback (design §8.6).

**A4 — `docs/chain-contract.md` §5.4, the `review_followups` row** (F4): replace the Unmet cell

> `No review run is recorded for the PR.`

with

> A `review` run of the PR recorded `followups_published: false` — an absent record resolves `true`,
> keeping decision I2's pre-I2 fallback.

**A5 — `design.md` §17, new row Z53** (F1, F2, F3, F4, F5; append, never renumber): one row in the
C4.2/Z52 shape recording (a) that the resolver protocol widened from `(form, inputs)` to include a
frozen chain context and `dry_run`, amending Z51 (b)'s "the binder is never edited"; (b) that
`requires:`/`on_unmet` evaluation lands here, not in C5.2/C6.1; (c) the branch/PR source for the five
built-ins; (d) the `review_followups` truthiness rule; (e) the enumerated `--dry-run` unknown set; and
(f) the re-baselined `tests/test_chain_workflow.py` cases.

**A6 — `docs/chain-contract.md` §4.1** (only if F5's answer is the input-derived branch): one
sentence reserving the input names `phase` and `task` as the built-ins' branch source.

## What the prompt must carry

Prompt-fixed decisions and non-goals (paste-ready):

- **Home.** Registration is `aidw/workflows/chain.py`'s `RESOLVERS`; implementation goes in a new
  `aidw/discovery.py` (git/github/state reads, beside `aidw/git.py`/`aidw/github.py`).
  `aidw/chain_registry.py` gains **no** resolver, no import and no public accessor; its
  `BUILTIN_TOKENS` (`:219`) already carries the five names and is pinned by
  `tests/test_chain_registry.py:1526`.
- **Do not touch** `aidw/workflows/run.py`, its five workflows' `run()` signatures, or
  `tests/test_run_workflow.py`: C7.1 owns the deletion. C4.3's tokens are a parallel implementation.
- **Reuse, do not re-derive**: `implement.derive_branch_name` (`:324`) for the branch,
  `implement.worktree_add_command` (`:229`) for the message, `github.pr_view` (`:217`) for the one
  `gh` read, `git.worktree_for_branch` (`:311`) for the location, `state.list_runs` for run-state
  reads. `review.py:325`+`:382` is the existing PR-head→worktree shape.
- **Parity traps.** `task_prompt`'s unmet code is 4 where `run.py:233-240` returns 2. `pr_number`
  must return the *newest implement run that carries a number* (`run.py:133-143`), never the newest
  implement run outright. `review_followups` must stay `any(flags)` over every review of the PR,
  never "the newest review".
- **Messages** go in C4.2's `MESSAGES` table through `_say` (C6.2 pins them byte-for-byte); a token
  resolver must not print.
- **Dry run** must spawn nothing, call no `gh`, write no record, **exit 0** — including when a
  built-in is unmet (the plan renders `unknown (dry-run)`).
- **Re-baselines** named above (`tests/test_chain_workflow.py:656`, `:692`, `:849`) plus the new
  suite; no other suite should move.
- **No new dependency**, so `uv.lock` stays untouched and `uv sync --frozen` stays meaningful.
- **Five gates**, recorded through `uv run aidw gate run suite -- uv run --frozen pytest` rather than
  run twice.
- **Delivery**: branch `07-C4.3`, one PR, never `main`, never a merge.

## What I did not check

- The full suite was **not** run (`pytest` never invoked), so "the three assertions break" is read
  from the source, not from a red test.
- `uv run aidw doctor` was not run (non-goal), and `ci.yml` was not read: the five-gate count comes
  from `AGENTS.md`.
- No live GitHub read: `gh` behaviour for a PR whose head has no worktree is unverified, and
  `review.py`/`fix.py`'s *refusal messages* for that case were not compared to what `pr_worktree`
  should print.
- No real Pi invocation anywhere (§ the dry run is the only workflow call, and it stayed a plan).
- `design.md` §9.2, §10 and §14 were not read in full; §9.1 was read for the state-root layout only.
- C7.1's example-chain reproduction of I2 was not simulated: F4 shows the contract's token cannot
  express it, but the exact `on_unmet` wiring a chain would need is the owner's answer's consequence.
- `docs/workflow-stages.md`, `docs/target-repo-config.md`, `docs/schema/` and the packaging tests were
  not inspected: the entry touches none of them, and no config key moves.
- Whether `pr_worktree` should reuse `PR_FOLLOWUPS`-style state keys or `pr_view`'s full field set is
  left to the implementation; no spec pins the extra fields.
