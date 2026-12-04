# Preflight — 07-C4.2

- Verdict: NEEDS A DECISION FIRST
- Phase: 07
- Task: C4.2
- Date: 2026-12-04T04:53:13Z
- Branch: 07-C4.2-preflight
- Base commit: fc7c2d4
- Focus: —
- Supersedes: —
- Decision: A — a `gate`/`script` step is refused at exit 2 until C5.1/C5.2 land; recorded as `design.md` §17 Z51

## 1. Verdict

**NEEDS A DECISION FIRST.** The entry is legible, its predecessors are all ticked, its citations
resolve and its central premises about the code hold: C4.1's record API, C3.3's input channel,
C3.2's `args:` validation and C3.1's three-step-type validator all exist and are what the text
says they are. What is not settled is what the C4.2 engine does when a *valid* chain declares a
`gate` or `script` step — or a well-formed token whose resolver belongs to C4.3/C5.2 — because
C4.2 by its own title runs **`workflow` steps** and the step types, tokens and preconditions
that would make those paths reachable are all later tasks. `docs/chain-contract.md` permits all
three step types and validates them today (demonstrated in §5 below), so this is not a
hypothetical config: the engine will meet one. Neither the contract, the design nor any roadmap
entry says whether that is a refusal, a skip or an unmet precondition, and the three readings
differ in whether a chain can report success without running its steps. That is a §10 question,
not a preflight finding to settle by guessing.

Two Done-when clauses also overreach the roadmap position — "earlier steps' tokens" and the
exit-4 "cannot resolve" path have no producer before C4.3/C5.2 — which is the same ordering gap
seen from the other end, and is what the question resolves.

## 2. Findings

| # | Class | Finding | Evidence |
|---|---|---|---|
| F1 | **Owner decision** | C4.2's title and Done-when run **`workflow` steps only**, yet a valid chain may declare `gate`/`script` steps, which C5.1/C5.2 add later. Nothing in `design.md` §8.6, `docs/chain-contract.md` §§3/10 or any roadmap entry states what the C4.2 engine does when it meets one. Both plausible readings (refuse / skip) are defensible and differ in safety. | `docs/chain-contract.md:84-93` (three types, all required); `:91-93` ("Steps run in declared order, one at a time"); loader accepts all three today — see §5 command output; `docs/tasks/07 - Configurable chains.md:185` (C5.1), `:191` (C5.2); `docs/chain-contract.md:388-392` (exit table, no row for an unimplemented step type) |
| F2 | Trap (Done-when overclaim) | The Done-when resolves `args` "from the chain's typed inputs **and earlier steps' tokens**". At this point no earlier-step token can exist: `<step>.output.<key>` is load-legal only when the producer is a **`script`** step, and script `artifacts` become typed tokens in **C5.2**; a `workflow` step's output keys are refused at load. `$input.*` is the only resolvable form C4.2 can exercise. The `Tests:` row ("argument binding per type") stays satisfiable; the Done-when sentence does not. | `aidw/chain_registry.py:1336-1338` ("only a `script` step declares output keys"; `artifacts` carried verbatim, C5.2's); `:1317-1323` (a `workflow` step's output keys refused); `docs/chain-contract.md:251-255` (§5.3); `docs/tasks/07 - Configurable chains.md:191-192` (C5.2 exposes artifacts as tokens) |
| F3 | Trap (Done-when overclaim) | "a step whose `args` cannot resolve stops the chain at **exit 4**" has no reachable trigger at C4.2. `$input` values are complete before dispatch — a missing required input is exit 2 and defaults are filled — so no `$input` token can be unresolvable; the only well-formed-but-unresolvable tokens are the five built-ins (**C4.3**) and script artifacts (**C5.2**). The exit-4 test therefore needs a token whose resolver is a later task. | `aidw/cli.py:961-973` (the complete input set: defaults filled, required refused at exit 2); `aidw/chain_registry.py:49` ("no resolver: exit 4 is the engine's"); `:76` ("exit 4 is the engine's, C4.2/C4.3"); `docs/chain-contract.md:237-241` (§5.2: exit 4 is "a well-formed token whose **value is absent**", not a missing resolver) |
| F4 | Incomplete Deliverable | The **temporary `docs/chain-contract.md` §10 row that C4.2 exists to delete** is not in the entry's `Deliverable:`, which lists only `aidw/workflows/chain.py`, `aidw/cli.py` and tests. The row says so itself. Mechanical to fix. | `docs/chain-contract.md:392` ("**Temporary** — C4.2 deletes this row"); `design.md` §17 row Z44 (c) ("recorded as a **temporary** §10 row that C4.2 deletes"); `docs/tasks/07 - Configurable chains.md:165` (Deliverable omits it) |
| F5 | Trap (test re-baseline) | Three assertions pin the temporary exit-2 refusal and break the moment the engine ships; one of them is the whole body of a purpose-built test, and another sits inside an unrelated path-input test. The `Tests:` row names `tests/test_cli.py` only in general. | `tests/test_cli.py:567-597` (`test_a_valid_set_invocation_exits_2_naming_c4_2_and_runs_nothing`, asserts `"C4.2"` at `:595` and `"nothing was run"` at `:596`); `:564`; `:684` (inside `test_a_path_input_accepts_an_absolute_value`); named as Z46 requirement R6's evidence |
| F6 | Notes gap | The Done-when says `--dry-run` "writes no record" but never says a **real** run creates the chain record and updates each row after the step — which contract §8 requires and C6.1's `--resume` depends on. Only the negative is asserted. Mechanical addition. | `docs/chain-contract.md:337` ("creates … **before** its first step"); `aidw/state.py:1204,1263` (`create_chain_run`, `save_chain`); `docs/tasks/07 - Configurable chains.md:208-212` (C6.1 `--resume` reads the record) |
| F7 | Missing convention line | No `Gate impact:` line, while all four siblings (C3.2, C3.3, C3.4, C4.1) carry one. C4.2 moves a contract row and CLI behaviour, so it owes one. Mechanical. | `docs/tasks/07 - Configurable chains.md:163-167` (no line); `:130`, `:142`, `:150`, `:161` (siblings have one); `AGENTS.md` "Gate impact (H10)" per the preflight brief |
| F8 | Citation weakness | `Design 10` is the workflow error-handling table; it does not state the chain's exit-code pass-through or the ordered-plan text. The rule lives in `design.md` §14 and contract §10 — and contract §3.1 already cites §14 explicitly. `Design 8.6` and `Design 17` hold. Mechanical (add §14). | `design.md:1756-1780` (§10 table: stage/gate failures, lock and config refusals — no chain step pass-through); `design.md:2098` (exit codes 0–4); `docs/chain-contract.md:109-113` ("keep the meaning `design.md` §14 gives them") |
| F9 | Roadmap coverage note | `requires:` / `on_unmet` execution is owed by **no phase-07 task**: C3.1 validates its shape at load, contract §6 fixes its two outcomes and §10's exit-4/0 rows are written for it, but the first task to exercise it is in phase 08. This is why F3's "exit 4" needs care — §10's exit-4 row is the *precondition* row, not the `args` row §3.1 assigns. Not C4.2's to fix; recorded so the next reader does not assume preconditions are in scope. | `docs/chain-contract.md:271-290` (§6), `:390` (`on_unmet: fail` → 4), `:387` (`end` → 0); `docs/tasks/07 - Configurable chains.md:163-167` (C4.2's Done-when is `args` only); `docs/tasks/08 - Merge readiness.md:221-223` (first task naming the two `on_unmet` paths) |

No **Blocker** was found: every prerequisite is ticked, every cited section resolves and no cited
premise about the tree is false.

## 3. Premises verified

| Claim (from the entry) | Verdict | Evidence |
|---|---|---|
| Depends on C3.1, C3.2, C4.1 — all satisfied | verified | `uv run aidw tasks --phase 07`: `[x]` C3.1, C3.2, C3.3, C3.4, C4.1; `uv run aidw tasks --validate` printed nothing |
| The entry parses as `C4.2` (no id collapse) | verified | parser guard: `198 tasks, none collapsed` |
| `aidw run <chain>` is the chain layer's surface and `<chain>` is positional | verified | `design.md:2034-2035`; `docs/chain-contract.md:397-415` (§11) |
| Chain runs steps "in declared order, one at a time" | verified | `docs/chain-contract.md:91-93` |
| `workflow` steps are dispatched in-process with typed `args` | verified | `docs/chain-contract.md:95-113` (§3.1) |
| A non-zero step exit is returned **unchanged** | verified | `docs/chain-contract.md:109-113`, `:388`; `design.md:1340-1345` |
| `--dry-run` prints the ordered plan, `unknown (dry-run)` for network tokens, no record, exit 0 | verified | `docs/chain-contract.md:413-416` (§11), `:241`, `:269`; `design.md` §17 Z46 (f) (the plan line is the engine's to print) |
| The chain holds no worktree lock; each workflow keeps its own | verified | `docs/chain-contract.md:91-93`, `:101-103`; `aidw/workflows/implement.py:121-125` (lock keyed on the located worktree, acquired before `create_run`, released on every exit path) |
| The five workflows' `run()` signatures are not changed by this task | verified — nothing requires it | `docs/chain-contract.md:207` (engine-supplied set is a fixed nine names; Z42/Z43) |
| C4.1's record API that C4.2 consumes exists | verified | `aidw/state.py:1204` `create_chain_run`, `:1236` `planned_chain_run`, `:1263` `save_chain`, `:1295` `load_chain`, `:838` `ChainStepPlan`, `:786` `PLANNED_CHAIN_RUN_ID` |
| The dry-run no-write sibling exists (C4.1's delegated end-to-end assertion is C4.2's) | verified | `aidw/state.py:1236-1238`; `docs/tasks/07 - Configurable chains.md:157` |
| One shared `workflows=` mapping exists and must be reused, not rebuilt | verified | `aidw/chain_wiring.py:25-36` (`WORKFLOWS`, five modules, `MappingProxyType`); `docs/chain-contract.md:207`; Z44 (d) |
| `args:` keys are validated at load against `run()`, so C4.2 resolves **values** only | verified | `aidw/chain_registry.py:76` ("C3.2 validates `args:` **keys** only"); `docs/chain-contract.md:183-207` (§4.2) |
| `chain_registry` ships **no** token resolver (resolution is the engine's) | verified | `aidw/chain_registry.py:49` ("no resolver: exit 4 is the engine's"), `:1187` ("a load-time rule, never a resolver") |
| `Design 8.6` is not stale task text — it is the pointer plus I1/I2/H3.3 and still carries the claims C4.2 needs | verified | `design.md:1301-1346` (heading, pointer to the contract, I1/I2/H3.3, and `:1340-1345` the lock/pass-through sentences) |
| `Design 17` resolves and the next free row is `Z51` (Z50 is the last) | verified | `grep -oE "^\| Z[0-9]+ " design.md` → max `Z50`; `grep -c "\| Z51 "` → 0 |
| `docs/chain-contract.md` exists and resolves uniquely (a filename citation would not: `AGENTS.md`/`README.md` are ambiguous) | verified | the entry cites it only inside prose/Notes and as `docs/chain-contract.md`; the toolkit has one copy |
| No C4.2 prompt exists yet (so nothing is reusable and nothing is stale) | verified | `ls docs/task-prompts/ \| grep -i 07-C4` → only `07-C4.1-prompt.md` |
| No C4.2 implementation results exist (the tick is genuinely open) | verified | `ls docs/implementation-results/ \| grep -i 07-C4` → only `07-C4.1` |
| A later task owns the message goldens, so C4.2 must not invent them | verified | `docs/tasks/07 - Configurable chains.md:215-218` (C6.2 pins the stop/start/plan strings byte-for-byte) |

## 4. What AIDW's own preflight said

`uv run aidw prompt 07 C4 C4.2 --dry-run --no-fetch` (exit 0, verbatim):

```text
[dry-run] a real run requires the base branch `main` (currently `07-C4.2-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C4.2`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
branch-setup (planned): worktree add -b 07-C4.2 /Users/phil/software-projects/aidt-workspace/07-C4.2 main
task:   Run `workflow` steps: ordering, bindings, stop-on-nonzero, exit codes, dry run
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

It refused nothing: predecessors are complete and every cited section is locatable and non-empty.
That is the whole of its claim — none of F1–F9 is visible to it.

`uv run aidw tasks --show "07 C4 C4.2"`:

```text
07 C4 C4.2  [ ] Run `workflow` steps: ordering, bindings, stop-on-nonzero, exit codes, dry run
Epic:      The engine
Branch:    07-C4.2
File:      07 - Configurable chains.md:163
Specs:     Design 10, Design 17, Design 8.6
```

**Environment** (`git status --short` run first, before this report existed — it printed nothing;
the tree is clean):

- branch: `07-C4.2-preflight`, and `main` is at the same commit `fc7c2d4`;
- no untracked or modified tracked paths;
- worktrees: `bare.git` (bare), `07-C4.2-preflight` (this one), `main`. **No `07-C4.2` branch or
  worktree exists** locally (`git branch --list 07-C4.2` → empty) or on origin
  (`git branch -r --list origin/07-C4.2` → empty), so the planned `worktree add -b 07-C4.2` creates
  one rather than reusing one.

Consequence for the real run: from this branch a real `aidw prompt` refuses at the base-branch
check (exit 4) — the dry run says so in its first line. A run must be launched from `main` with a
clean tree; `--no-fetch` was correct here because `origin/main` freshness was not a questioned
premise (nothing in the entry depends on the remote).

## 5. Code-premise evidence for F1–F3

The loader accepts every step type and a built-in token today — so both the decisions F1 and F3
raise are reachable from a legal config, not hypothetical:

```text
$ uv run python -  # load_chains over a config with script + gate + workflow steps
chains: ['demo']
step types: ['script', 'gate', 'workflow']
issues: []
```

`aidw run` then refuses at the temporary exit-2 row (`aidw/cli.py:1223-1230`), which C4.2 deletes
(F4). Removing that row leaves the engine holding a chain it cannot fully dispatch and no stated
policy — the gap F1 names.

## 6. Proposed entry replacement (proposal only — do not apply)

The roadmap is `update-roadmap`'s file (`I7`, Z13) and its postcondition is a byte-exact single
checkbox flip. Route: `aidw run`'s update-roadmap stage, or the owner's own edit.

Replace `- Done when:` at `docs/tasks/07 - Configurable chains.md:164` with:

```markdown
  - Done when: `aidw run <chain>` executes a chain's **`workflow`** steps in declared order, calling each workflow's existing `run()` with keywords resolved from the chain's typed inputs (`$input.<name>`; earlier-step and built-in tokens arrive in C5.2 and C4.3), and returns the first non-zero exit code unchanged; a real run creates the chain record before its first step and updates each step's row after it (`create_chain_run`/`save_chain`, C4.1); the chain prints one line per step naming the step id, the workflow and its outcome; a step whose `args` cannot resolve — a well-formed token with no resolver in this build — stops the chain at exit 4 with a message naming the step, the token and why, and a `gate`/`script` step is refused as `<the owner's answer to §7>`; `--dry-run` prints the ordered plan (step id, type, workflow, resolved arguments or `unknown (dry-run)` for anything needing the network), spawns nothing, writes no record, and exits 0; the chain holds no worktree lock and each workflow keeps acquiring and releasing its own. Five gates green.
```

Add to `- Deliverable:` (line 165):

```markdown
`docs/chain-contract.md` §10 (delete the temporary "until C4.2 ships" row — `:392`), `design.md` §17 (the Z51 row), and the tests below.
```

Add to `- Tests:` (line 166):

```markdown
plus the re-baselines the temporary refusal leaves behind — `tests/test_cli.py:567-597` (`test_a_valid_set_invocation_exits_2_naming_c4_2_and_runs_nothing` is deleted or re-aimed), `:564`, `:684`.
```

Add to `- Notes:` (line 167), replacing the existing final sentence:

```markdown
Depends on C3.1, C3.2, C3.3, C4.1. Gate impact (H10): no stage id, `when=` token, config key, prompt, agent id or CI gate moves and `uv.lock` is untouched; `docs/chain-contract.md` §10 loses the temporary row and `tests/test_design_doc.py`'s required-phrase pins (`CHAIN_CONTRACT_REQUIRED`) stay green because no required phrase is on that row; `tests/test_cli.py`'s three temporary-refusal assertions are re-baselined and `tests/test_chain_workflow.py` is new. The message strings are C6.2's to pin — collect them in one place and do not invent C6.2's formats here.
```

## 7. Proposed amendment text (proposal only — do not apply)

**a. `docs/chain-contract.md` §10 — one row for a step type this build does not implement**
(only under option A of the question; C5.1/C5.2 delete it in turn):

```markdown
| **2** | the chain layer itself, **until C5.1/C5.2 ship** (07-C4.2) | A chain declares a `gate` or `script` step this build cannot dispatch: one message names the step id, its type and the task that lands it, and nothing runs. **Temporary** — C5.1 deletes the `gate` half and C5.2 the `script` half. |
```

**b. `design.md` §17 — a new row appended as `Z51`** (never folded into Z49/Z50), following the
Z47→Z48 / Z49→Z50 shape: it records (i) the engine's token-resolution seam (`$input` only in this
build, with resolvers registered by C4.3/C5.2), (ii) the step-type answer the owner gives, (iii)
that `chain_registry` gains no resolver, and (iv) the F6 record-write rule; plus its evidence row
in `tests/test_chain_workflow.py`. `tests/test_design_doc.py` matches rows by task id, never by `Z`
number, so appending cannot break a pin.

**c. No change to `design.md` §8.6 or §14.** Both are current: §8.6 is already the pointer plus
I1/I2/H3.3 and still carries the lock and pass-through sentences (F8 is an entry-side citation
gap, not a spec defect).

## 8. What the prompt must carry

- **Only `$input.<name>` tokens are resolvable in this build.** `<step>.output.<key>` is load-legal
  only from a `script` producer (C5.2); a `workflow` step's outputs are refused at load; the five
  built-ins are C4.3. Write the resolver seam so each family is one registration, and do not
  "make earlier-step tokens work" by widening a workflow signature (the entry forbids that).
- **Exit 4 must be reachable and tested** with a token that is well-formed but has no resolver in
  this build; do not fake it with a malformed token (that is exit 2, and `chain_registry` already
  refuses it at load).
- **Delete `docs/chain-contract.md:392`** and `aidw/cli.py:1223-1230` together, and re-baseline
  `tests/test_cli.py:564`, `:595`/`:596` and `:684`. Z46 R6's evidence test disappears; say so in
  the new §17 row rather than leaving a dangling citation.
- **Write the record on a real run** — `create_chain_run` before the first step, `save_chain` after
  each (under `chain.json.lock`), `run_id`/`args` filled by the dispatch; `--dry-run` uses
  `planned_chain_run` and writes nothing and creates no directory.
- **Reuse `aidw.chain_wiring.WORKFLOWS`**; do not rebuild the mapping in `chain_wiring`'s place or
  in `cli.py`.
- **Keep the chain lock-free.** Workflows acquire and release their own worktree lock; the chain
  must not hold one, including across a step.
- **Do not pre-empt C6.2.** Collect the start/stop/plan strings in one function but do not pin the
  final formats here; C6.2 owns the byte-for-byte goldens and the `chain stopped: step …` shape.
- **Non-goals:** no `gate`/`script` dispatch, no precondition/`on_unmet` evaluation (F9 — unowned
  until phase 08), no `--resume`/`--from` (C6.1), no per-step `gates:` (C5.3), no signature change
  to any of the five workflows, and no `aidw/workflows/run.py` removal (C7.1).
- **Five gates, exactly** (`AGENTS.md`); no new dependency, so `uv.lock` stays untouched; no test may
  invoke a real Pi model — `--dry-run` and a faked argv/plan are the seams.

## 9. What I did not check

- **No real Pi invocation, no workflow run** (not even with a fake plan) — out of scope by the rules;
  the engine's argv was reasoned from the contract, not observed.
- **The full pytest suite was not run.** I ran only what a finding needed: `aidw tasks --phase`,
  `--show`, `--validate`, the parser guard, `aidw prompt --dry-run`, git reads, greps, and one
  `load_chains` call. `uv run aidw doctor`, `agents validate --strict` and `prompts check` were not
  run — no finding depended on them, and the brief's non-goals forbid running them "to check the
  repo is healthy".
- **No live GitHub read** (`gh` not used); the freshness of `origin/main` was not a questioned
  premise, hence `--no-fetch`.
- **`tests/test_run_workflow.py`'s interaction** with the new engine was not read in depth: C4.2
  must leave the three legacy chains' dispatch intact until C7.1, and I verified only that the legacy
  path is separate (`aidw/cli.py:806-810`, `LEGACY_CHAINS`) and that the file exists.
- **No `--deep` pass:** the focus argument was empty, so I checked every claim the entry's text and
  Done-when make, not every code path the engine will touch (routing, lock timing under failure,
  signal handling).
- **Deployed/operator behaviour** — nothing outside this checkout.

## Decision

**Date:** 2026-12-04 · **Owner:** the task owner (the operator running this preflight) ·
**Task:** 07-C4.2 · **Recorded as:** `design.md` §17 `Z51` · **Contract:**
`docs/chain-contract.md` §10 (one new temporary row)

**Restated in one line:** a chain that declares a `gate` or `script` step is refused at **exit 2**
with one message naming the step id, its type and the task that lands it, until 07-C5.1/07-C5.2
implement those types — the same fail-closed shape C3.3's Z44 (c) used for a valid declaration
whose implementation is a later task.

**Chosen: A — temporary exit-2 refusal.**

**Rejected:**

- **B — run the prefix and record the step `skipped`, continuing at exit 0.** Rejected because a
  chain would report success having run none of its later steps: that is the exact "succeeded for a
  run that never happened" hazard Z42 rejects for a config-declared `dry_run`, and a later
  `--resume` would treat the step as skippable rather than pending.
- **C — stop at exit 4 (preflight/safety refusal).** Rejected because `docs/chain-contract.md:390`
  defines exit 4 as a well-formed token whose *value* is absent, not an unimplemented step type, and
  because it tells an operator with a complete, valid config that their config is missing something.

**What this settles beyond the step-type question** (the same ordering gap, seen from the token
end): C4.2 resolves `$input.<name>` only — a `workflow` step's output keys are refused at load
(§5.3), a `script` step's artifacts become typed tokens in C5.2, and the five built-ins arrive in
C4.3 — so the exit-4 path named in the Done-when stays reachable only through a well-formed token
with no registered resolver, and `aidw/chain_registry.py` gains no resolver at all.

**Texts applied on branch `07-C4.2-preflight`** (never on `main`, not pushed, not merged):

1. `docs/chain-contract.md` §10 — one new temporary row: the chain layer refuses an undispatchable
   `gate`/`script` step at exit 2, before any chain record exists; 07-C5.1 narrows it to `script`
   and 07-C5.2 deletes it.
2. `design.md` §17 — `Z51` appended after `Z50` (never folded into it): the boundary, the three
   rejected readings and their costs, the token-registration seam, the record-write rule, the
   verification command that proved the gap is reachable from a legal config, and its gate impact.
3. `docs/tasks/07 - Configurable chains.md:163-167` — the entry's own text: `Design 14` added to the
   citations (F8), the Done-when reworded for the `$input`-only binding, the real-run record write,
   the exit-2 step-type refusal and a precise definition of exit 4 (F2/F3/F6); `Deliverable:` gains
   contract §10 and the §17 implementation row (F4); `Tests:` gains the step-type refusal, the
   built-in exit-4 route and the three `tests/test_cli.py` re-baselines (F5); `Notes:` gains the
   no-resolver rule, the `Depends on …` correction (C3.3) and the `Gate impact:` line (F7, F9's
   boundary stated). **The checkbox is untouched** — ticking belongs to `update-roadmap` (`I7`),
   and C4.2's implementation is not this run's work.

**What clears the verdict:** the amendments above plus this entry correction. The entry is then
**READY** — F1/F3 are answered by Z51 and §10, F2/F4/F5/F6/F7/F8/F9 are corrected in the entry text,
and no Blocker was ever found. C4.2's own implementation still owes the engine, the deletion of
C3.3's temporary row, the `tests/test_cli.py` re-baselines and its own §17 implementation row.
