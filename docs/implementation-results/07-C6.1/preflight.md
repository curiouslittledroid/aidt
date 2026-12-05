# Preflight — 07-C6.1

- Verdict: NEEDS A DECISION FIRST
- Phase: 07
- Task: C6.1
- Date: 2026-12-05T04:36:30Z
- Branch: 07-C6.1-preflight
- Base commit: 6266142
- Focus: —
- Supersedes: —
- Decision: Q1 **B** — `--resume` adopts the newest chain record whose `chain` and recorded `branch` both match the invocation's (additive `branch` key)
- Decision: Q2 **A** — `--from` alone starts a new chain record; `--from` with `--resume` continues the adopted record in that run id
- Decision: Q3 **A** — the resume match covers the recorded step plan (ids, types, workflows, in order), refused at exit 2
- Clears the verdict: the three decisions are recorded in `design.md` §17 Z63 and `docs/chain-contract.md` §9/§10, and the entry carries them — the entry is then **READY**

## 1. Verdict

**NEEDS A DECISION FIRST.** The entry is buildable in shape — the engine gap it names is real
(`aidw/workflows/chain.py:1264` always mints a fresh record and dispatches every step; the CLI
has neither flag: `aidw run demo --resume` → exit 2 `No such option: --resume`), and almost every
clause of its `Done when` is a faithful restatement of `docs/chain-contract.md` §9, which C1.1
already wrote. What blocks it is three mechanisms the settled specs do not fix and this task must
pick: **which** chain record `--resume` adopts (the record carries no branch, while the decision
log promises the branch-scoped `latest_for_branch` idiom), whether `--from` continues the failed
record or starts a fresh one (the contract says only `--resume` skips, the operator story says
`--from` continues), and whether the resume's `chain`/`inputs` equality also covers the step plan
(the contract's match does not, but a drifted plan reaches `_row`'s `ChainFieldError` instead of
exit 2). Separately the entry carries a citation that is silent on everything it claims
(`Design 9.2` is the `state.json` schema), a stale deliverable (`aidw/state.py`'s attempt history
already shipped in C4.1 and only lacks a caller), a missing requirement (a resumed chain must seed
the skipped steps' recorded artifacts or every `<step>.output.<key>` dies at exit 4), a missing
rule for the three legacy chains that share the same command, and no `Gate impact:` line. Those
are mechanical and listed below.

## 2. Findings

| # | Class | Finding | Evidence |
|---|---|---|---|
| F1 | Wrong citation (silent section) | `Specs: Design 17, Design 9.2` — `design.md` §9.2 is **`state.json` (schema)** and never mentions the chain record, its attempt history or chain resumption; its only `resume` is the run record's `resume.next_stage`. The six clauses of the `Done when` are stated in `docs/chain-contract.md` §9 (`:501-521`) and §8 (`:476-499`), which the entry does not cite. AIDW cannot catch this: §9.2 exists and is non-empty, so exit 3 never fires — the dry run below prints `no cited-spec-section problems` while the load-bearing spec is uncited. | `design.md:1512`; no `chain` token anywhere in `design.md:1512-1683`; `design.md:1597-1600` (`"resume": {"next_stage": null}` in the state schema); `docs/chain-contract.md:476-521`; §4 output |
| F2 | Owner decision (Q1) | **Which chain record does `--resume` adopt?** Contract §9 says resume fails closed "when there is no chain record to resume", as if there were one, and never says how it is selected. The shipped record has no branch identity (`chain`, `chain_run_id`, `inputs`, `steps` — `state.py:993-997`; Z50 records "exactly the five keys §8 names"), the id grammar has none (`<utc-stamp>-<chain>-chain`, `state.py:114-126`), and `latest_for_branch` — the helper Z49(b) promised this task — filters `state.git["branch"]` (`state.py:740-743`), a key a chain record does not have. Every worktree of one repo shares `<state base>/<owner-name>/chains/` (remote-derived slug, `paths.py:558-570`; `chain.py:725-732`), so a chain-only match can adopt a sibling worktree's run and skip the steps it already ran — certain for a chain that declares no inputs. Two settled places point different ways: Z49(b) says "the existing `latest_for_branch` idiom", design §14 says resume prints *"the most recent `<workflow>` run for branch `<branch>`"*. | `design.md:2391` (Z49 (b)); `design.md:2164-2167`; `docs/chain-contract.md:503-506`; `aidw/state.py:740-743`, `:993-997`, `:114-126`; `aidw/paths.py:558-570`; `aidw/workflows/chain.py:725-732` |
| F3 | Owner decision (Q2) | **What does `--from` do to the record?** Contract §9 says only "starts at the named step"; §8 says a chain run creates its record *before its first step*; §12 says "the only way a step is not re-run is `--resume` skipping the steps the record already marks `succeeded`". Read literally, `--from` alone mints a **new** record (earlier rows stay `planned`), which makes the operator story ("chain `--from <next-step>` continues past it") lose the failed attempt and makes a later `--resume` restart at step 1. Nothing specifies `--from` together with `--resume`, though the workflow layer settled exactly that pair: "with `--resume` it takes precedence over `next_stage` in the same run id, without it the run is fresh". The entry's `Tests:` row ("`--from` past a failure") presupposes one of the two readings. | `docs/chain-contract.md:507-508`, `:478`, `:574`, `:519-521`; `design.md:1766`; entry `:211` |
| F4 | Owner decision (Q3) | **Does the resume match cover the step plan?** Contract §9's exit-2 condition is "the record's chain or resolved inputs do not match". A config edit between attempts that adds, renames or retypes a step passes that test, and the dispatch loop then calls `_row`, which raises `ChainFieldError` when the record has no row for a definition step (`chain.py:755-763`) — an uncaught exception, not the contract's exit 2. The record *can* be compared (it stores the plan; `state.py:1036-1049` resolves rows by id), and `_row`'s own docstring asserts "a loaded chain's rows are its plan's, in order", so the rule exists implicitly but no section states it. | `docs/chain-contract.md:503-506`; `aidw/workflows/chain.py:755-763`, `:1268-1272`; `aidw/state.py:1001-1049` |
| F5 | Stale task text (deliverable) | `aidw/state.py (attempt history on the chain record)` is **already landed** by C4.1: `ChainStepRow.attempts`, `archive_attempt()`, `_ATTEMPT_FIELDS`, `merge_chain_attempts`, `merge_chain_steps`, and `save_chain`'s lossless merge, all recorded in Z50. What is missing is a **caller** — `archive_attempt()` has no production call site (only `tests/test_chain_state.py`) — so C6.1 must call it before re-dispatching a row, and without that the row's failed observation is overwritten and "the failed attempt stays visible" is false. | `aidw/state.py:791-806`, `:930-949`, `:1102`, `:1140`, `:1270-1300`; `design.md:2392` (Z50); `tests/test_chain_state.py:465`, `:595`, `:930`; `grep -rn archive_attempt aidw/` → only `aidw/state.py:930` |
| F6 | Missing requirement | **A resumed chain must seed the skipped steps' recorded artifacts.** The loop builds one `ChainContext` with `artifacts={}` (`chain.py:277-285`, `:1213-1215`) and only a dispatched `script` step extends it (`chain.py:1316-1334`). A resume that starts at step *k* therefore cannot resolve a later step's `<earlier>.output.<key>`: `_resolve_step_token` reports "step `x` has recorded no artifacts in this run" → exit 4 (`chain.py:397-400`), even though the path is on the record (`state.py:900-903`: "C6.1's resume reads the row's recorded paths") and contract §6 requires the artifact be re-evaluated, not forgotten. Neither the `Done when` nor the `Tests:` row mentions it, and the C5.2 preflight explicitly left this unverified. | `aidw/workflows/chain.py:277-285`, `:383-418`, `:1316-1334`; `aidw/state.py:900-903`; `docs/chain-contract.md:422-426`, `:381-390`; `docs/implementation-results/07-C5.2/preflight.md` §8 |
| F7 | Missing rule (legacy chains) | `--resume`/`--from` are added to a command that still dispatches the three legacy chains, so the options are accepted for `task-to-pr`/`prompt-to-fix`/`review-and-fix` too. H13 records that chains deliberately do **not** forward `--resume`/`--from` into a workflow, and the `--set` precedent refuses a chain-level input on a legacy chain at exit 2. Accepting-and-dropping is precisely the silent no-op `legacy_flag_refusal` exists to prevent. The entry says "never forwarded" but not what happens when one is passed to a legacy chain. | `aidw/cli.py:811`, `:1134-1140`, `:1140-1230`; `design.md:2321` (H13); `aidw/workflows/chain.py:696-717`; entry `:209` |
| F8 | Stale task text (overbroad) | "stage-level recovery inside a step remains `aidw <workflow> --resume`" is true only for `prompt` and `implement`. `fix` has no resume in v1, and `review`/`approve-followups` have none either; the epic intro repeats it ("The workflows already answer this inside one run (`--resume`, `--from <stage>`)"). Not load-bearing for C6.1's code, but it misleads the prompt author about what a step can offer an operator. | `aidw/cli.py:1805-1810`; `design.md:1752`; entry `:203-205`, `:212` |
| F9 | Missing `Gate impact:` line (H10) | The entry's `Notes:` ends at "Depends on C4.2 and C4.1." with no Gate impact bullet, while every sibling in this phase has one. Its scope moves the chain record and contract §9, whose phrases are pinned by `tests/test_design_doc.py` (`never forwarded into a workflow`; §14's usage line already carrying both flags) — so the line must name those pins and say nothing else moves. | entry `:212`; `tests/test_design_doc.py:531`, `:653-658`; `AGENTS.md` H10 |
| F10 | Half-implemented idiom | If Q1 adds a top-level record key, `ChainRecord.with_steps` rebuilds the record field-by-field and `save_chain` publishes exactly that copy, so the key would be dropped on the next save; `to_dict`/`from_dict` need it too. Nothing in the entry names this. | `aidw/state.py:1001-1035`, `:1051-1059`, `:1298` |

## 3. Premises verified (these held)

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| P1 | The entry is unticked and has no stale implementation artifacts | verified | `uv run aidw tasks --phase 07` → `[ ] 07 C6 C6.1`; `docs/implementation-results/` has no `07-C6.1` before this report; `docs/task-prompts/` has no `07-C6.1-*` |
| P2 | Every predecessor is ticked, including both named dependencies (C4.1, C4.2) | verified | `uv run aidw tasks --phase 07`: C1.1…C5.3 all `[x]`; the dry run prints `no incomplete predecessors in '07 - Configurable chains.md'` |
| P3 | The roadmap parses and validates cleanly; the entry's file:line resolves | verified | parser guard → `200 tasks, none collapsed`; `uv run aidw tasks --validate` → no output; `--show "07 C6 C6.1"` → `File: 07 - Configurable chains.md:208` |
| P4 | `docs/chain-contract.md` §9 already states the whole `Done when` (resume point, exit 2 on absent/mismatched record, `--from` unknown id, never forwarded, preconditions re-evaluated, locks) and §8 states the append/attempt history | verified | `docs/chain-contract.md:503-521`, `:487-490` (clause-by-clause identical to entry `:209`) |
| P5 | Both flags are absent from the CLI today | verified | `uv run aidw run demo --resume` → exit 2, `No such option: --resume (Possible options: --set, --yes)`; `uv run aidw run --help` lists `--list/--json/--set` only |
| P6 | The engine has no resume path: it always mints a fresh record and dispatches every step | verified | `aidw/workflows/chain.py:1142-1153` (`run_chain` has no `resume`/`from_step` parameter), `:1264` (`state.create_chain_run` unconditionally), `:1268` (`for step in definition.steps`) |
| P7 | Attempt history, the lossless merge and the "a `running` row is not success" predicate already exist | verified | `aidw/state.py:921-928` (`succeeded`), `:930-949` (`archive_attempt`), `:1102`, `:1140`, `:1270-1300` (`save_chain` merge, fail-closed on unreadable record) |
| P8 | `archive_attempt()` has no production caller | verified | `grep -rn "archive_attempt" aidw/` → only the definition at `aidw/state.py:930`; call sites are `tests/test_chain_state.py:465,595,930` |
| P9 | There is **no** chain-record lookup helper, so selection is new code — the Q1 seam | verified | `grep -rn "list_chain\|latest_chain\|find_chain" aidw/` → nothing; `state.py` exposes only `list_runs`/`find_run`/`latest_for_branch` for `state.json` |
| P10 | A `--dry-run` writes no chain record and can never become a resume target | verified | `aidw/workflows/chain.py:1217-1249` (plan only), `aidw/state.py:1243-1260` (`planned_chain_run` publishes nothing, `PLANNED_CHAIN_RUN_ID`) |
| P11 | Exit 2 for an absent/mismatched record is already in the closed exit table, so no new code is needed | verified | `docs/chain-contract.md:523-536`, row `**2**` at `:535` |
| P12 | Preconditions are evaluated per step inside the dispatch loop, so a resumed attempt re-evaluates them by construction | verified | `aidw/workflows/chain.py:1268-1287`; `docs/chain-contract.md:422-426`, `:514-515` |
| P13 | Locks need no stale handling | verified | `aidw/lock.py:15-22` ("the kernel releases an `flock` when the holding process dies, so there is no stale-lock …") |
| P14 | `design.md` §14 already prints `[--resume] [--from <step-id>]` on the `aidw run` line and says both are chain-level, never forwarded | verified | `design.md:2114`, `:2148-2149`; pinned by `tests/test_design_doc.py:653-658` |
| P15 | "Five gates green" is exactly the AGENTS.md list, and C6.1 adds no prompt/script, so no inventory entry is owed | verified | `AGENTS.md:24-28` (five commands); the task adds no file under `prompts/` and no bundled script |
| P16 | The next free §17 row is **Z63** (last is Z62), and `tests/test_design_doc.py` pins rows by task id + evidence, never by `Z` number | verified | `design.md:2405` (Z62 is last; `## 18` follows at `:2407`); `tests/test_design_doc.py:492-495` ("Rows are matched by **task id + evidence**, never by a hardcoded `Z` number") |
| P17 | No `aidw.config.yaml` exists, so toolkit defaults apply (`paths.roadmap_dir` = `docs/tasks`, `Design N` = §N of the root `design.md`) | verified | `ls aidw.config.yaml` → `No such file or directory`; the entry resolved against `docs/tasks` and `design.md` in §1/§4 |
| P18 | The contract §9 phrases the drift-checked suite pins survive any additive amendment | verified | `tests/test_design_doc.py:516-533` (`CHAIN_CONTRACT_REQUIRED`, incl. `never forwarded into a workflow`); the suite reads phrases, so added sentences do not break it |
| P19 | The environment is clean and no `07-C6.1` branch/worktree pre-exists | verified | `git status --short` → empty; `git worktree list` → no `07-C6.1`; `git branch --show-current` → `07-C6.1-preflight`; HEAD `6266142` = `main` |

## 4. What AIDW's own preflight said

```text
$ uv run aidw prompt 07 C6 C6.1 --dry-run --no-fetch
[dry-run] a real run requires the base branch `main` (currently `07-C6.1-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C6.1`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
stage:  preflight [succeeded] (planned) model=deepseek/deepseek-v4-pro
[dry-run] the preflight writes no report; a real run refuses exit 2 when its verdict is `NEEDS A DECISION FIRST`.
branch-setup (planned): worktree add -b 07-C6.1 /Users/phil/software-projects/aidt-workspace/07-C6.1 main
task:   Add `--resume` and `--from <step-id>`
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

Exit 0. Its half is clean (no predecessor, no base, no cited-spec-section problem — F1 passes
that check precisely because §9.2 exists and is non-empty). Note that since C8.2/Z61 a **real**
`aidw prompt` runs its own `preflight` stage first and refuses exit 2 on a `NEEDS A DECISION
FIRST` verdict, so this hand report and that stage are parallel mechanisms, not substitutes.

**Environment** (this decides whether a real run refuses):

| Item | Value | Consequence |
|---|---|---|
| Branch | `07-C6.1-preflight` | not the base branch — a real `aidw prompt` refuses from here (exit 4) |
| Dirty paths | none (`git status --short` empty) | the tree itself is not the obstacle |
| Existing `07-C6.1` worktree/branch | none | the real run would **create** `07-C6.1` via `worktree add -b 07-C6.1 … main` |
| Base commit | `6266142`, also `main`'s HEAD | base is current at this commit; `--no-fetch` means `origin/main` freshness was **not** verified |
| Other worktrees | `07-C4.3`, `07-C4.3-preflight`, `07-C5.1`, `07-C5.1-preflight`, `07-C5.2`, `07-C5.2-preflight`, `07-C5.3`, `07-C8.1`, `07-C8.2`, `main`, `spec-refactor`, `bare.git` | none named `07-C6.1`; the several task branches are exactly why F2/Q1 matters (they share one `<repo-slug>/chains/` tree) |

## 5. Proposed entry replacement (proposal only — not applied)

`docs/tasks/07 - Configurable chains.md` is `I7`'s file and its postcondition is a byte-exact
single checkbox flip (Z13). Route: `aidw run`'s `update-roadmap` stage, or the owner's own edit.
Placeholders `<Q1>`/`<Q2>`/`<Q3>` are filled from the decision recorded in §10.

**`Specs:` line**

```text
- Specs:     docs/chain-contract.md §9, Design 17
```

**`Done when:`** — keep the existing six clauses; insert the missing rules (the first two
sentences are new, the third is qualified):

```text
  - Done when: `aidw run <chain> --resume` adopts <Q1: the record selection rule> and resumes at
    the first step whose recorded status is not `succeeded`, re-running that step from its
    beginning — a recorded plan that no longer matches the chain definition is the same exit-2
    refusal (it never reaches the engine as a traceback) — and fails closed (exit 2) when there is
    no chain record to resume or the record's chain/inputs do not match the invocation, comparing
    a `path` input as the string the record stores; a record whose every step is `succeeded`
    resumes as a no-op at exit 0; `aidw run <chain> --from <step-id>` <Q2: starts a fresh record /
    continues the adopted record> and refuses an unknown id; neither flag is ever forwarded into a
    workflow, so a resumed chain step begins a fresh workflow run, and both are refused at exit 2
    on one of the three legacy chains, which have no chain record; every precondition is
    re-evaluated on every attempt, so a worktree that vanished since the failure stops the chain
    again rather than being assumed good, and a skipped step's recorded artifacts are seeded into
    the run's context so a later `<step>.output.<key>` still resolves to the recorded path (and
    is unmet once that path is gone); a resumed chain appends to the existing record rather than
    replacing it, archiving the failed observation with `ChainStepRow.archive_attempt()` before
    the step is re-dispatched, so the failed attempt stays visible. Five gates green.
```

**`Deliverable:` line**

```text
  - Deliverable: `aidw/workflows/chain.py` (resume/`--from` selection, the seeded artifact context,
    and `archive_attempt()` before a re-dispatch), `aidw/cli.py` (`--resume`, `--from`, and their
    exit-2 refusal on a legacy chain), `aidw/state.py` (the record lookup — <Q1>; and, only if Q1
    lands a record key, its `to_dict`/`from_dict`/`with_steps` mirrors), `docs/chain-contract.md`
    §9 (the selection, `--from` and plan-match rules — §8 already states append and attempt
    history, so it does not move again), `design.md` §17 (the implementation row; Z63 is this
    task's preflight row), and the tests below.
```

**`Tests:` line**

```text
  - Tests: new `tests/test_chain_resume.py` (resume at the first failed step; resume at a
    `skipped` row — §9 re-runs it, because only `succeeded` may be skipped; `--from` at the named
    step and its record behaviour; `--from` with `--resume`; unknown step id; no record;
    mismatched inputs; a `path` input compared as the recorded string; a drifted plan refused exit
    2; both flags refused on a legacy chain; an all-`succeeded` record's exit-0 no-op; flags never
    reach the workflow — assert the captured call's keywords contain no `resume`/`from_stage`;
    precondition re-evaluated after a vanished worktree; a skipped script step's
    `<step>.output.<key>` resolving while the recorded path exists and unmet once removed; history
    preserved across two resumes), plus re-baselined `tests/test_chain_state.py` (only if Q1 adds
    a record key) and `tests/test_cli.py` if its run-option pins are shape-sensitive.
```

**`Notes:`** — append these clauses:

```text
    The attempt-history seat already exists (C4.1, Z50): C6.1 supplies the caller
    (`archive_attempt()` before a re-dispatch) and the record lookup, not the schema.
    The resume selection is <Q1>; a chain-only match can adopt a sibling worktree's run because
    every worktree shares one `<repo-slug>/chains/` tree.
    `--from` is <Q2>; do not model the chain on `run.py`'s forwarding — H13 says neither flag is
    forwarded.
    A recorded plan that drifted from the definition is exit 2, never `_row`'s
    `ChainFieldError` traceback.
    A resumed chain seeds `ChainContext.artifacts` from the record's rows, or every later
    `<step>.output.<key>` is exit 4 ("recorded no artifacts") even though the step succeeded.
    `--resume`/`--from` with one of the three legacy chains is exit 2 through one `MESSAGES` row,
    like `--set` (they have no chain record and H13 forbids forwarding).
    A `path` input arrives as a `Path` from `_resolve_chain_inputs` and is stored as the string
    it named (Z50), so the equality must compare the published form.
    An all-`succeeded` record resolves `--resume` as a no-op at exit 0 (§10's "every step
    succeeded" row), with one line naming the record and no dispatch.
    Keep every operator-visible line in `MESSAGES`; C6.2 pins the bytes.
    Z63 is this task's preflight row; the next free id for the implementation row is Z64.
    Gate impact (H10): no stage id, `when=` token, config key, prompt, agent id or CI gate moves
    and `uv.lock` is untouched; `docs/chain-contract.md` §9 gains the selection/`--from`/match
    sentences and keeps `tests/test_design_doc.py`'s pinned phrases (`never forwarded into a
    workflow`), `design.md` §14's usage line does not move (it already carries both flags, pinned
    at `tests/test_design_doc.py:653-658`), `tests/test_chain_resume.py` is new, and
    `tests/test_chain_state.py`/`tests/test_cli.py` are re-baselined only as above.
    Depends on C4.1 and C4.2 (both ticked).
```

## 6. Proposed amendment text (offer, not applied)

**`docs/chain-contract.md` §9 — three additive bullets** (the existing five keep their text;
`tests/test_design_doc.py` pins phrases, not bullets):

```text
- **Which record.** `--resume` adopts <Q1: the newest chain record whose `chain` matches — and,
  when the record carries one, whose branch matches the invoking chain's branch>; the adopted
  record and the rule that selected it are printed once, in the `MESSAGES` table.
- **`--from` and the record.** <Q2: `--from` alone starts a new chain record, so the steps before
  the named one stay `planned`; with `--resume` it continues the adopted record in that run id,
  taking precedence over the first-not-succeeded rule.>
- **The plan is part of the match.** A resume whose record's step ids, types or workflows differ
  from the chain definition's, in order, is the same exit-2 mismatch as a changed chain name or
  input — the engine never resumes a record it cannot line up row for row.
```

**`docs/chain-contract.md` §10 — one clarifying half-sentence** in the `**2**` row (no new code):
`an unknown \`--from\` step id, \`--resume\` with no record or a record whose chain/inputs/step plan
do not match, or either flag on a legacy chain that has no chain record`.

**`design.md` §17 — the new row (next free `Z63`; C6.1's implementation row then takes `Z64`):**

> | Z63 | **`--resume` adopts <Q1> and `--from` <Q2>, and the resume match covers the step plan**
> (07-C6.1 preflight; design §§9.2, 14, 17; `docs/chain-contract.md` §8 The chain record, §9
> `--resume` and `--from <step-id>`; `aidw/state.py`, `aidw/workflows/chain.py`). The entry's six
> clauses were already §9's, but three mechanisms it needs were unfixed: which record a resume
> adopts (the record has no branch identity, while Z49 (b) promised `latest_for_branch` and §14
> prints "the most recent … run for branch"), what `--from` does to the record (§9 says only
> "starts at the named step" while §12 says only `--resume` skips), and whether the `chain`/`inputs`
> match covers the recorded plan (a drifted plan reaches `_row`'s `ChainFieldError`). Rejected
> options and their costs are recorded with the answers. The attempt-history seat and its lossless
> merge are C4.1's (Z50); C6.1 calls `archive_attempt()` before a re-dispatch and seeds the skipped
> steps' recorded artifacts into `ChainContext.artifacts`, because contract §6 requires an artifact
> be re-evaluated rather than forgotten. <Q answers, with the rejected options and the branch
> identity chosen> |

## 7. What the prompt must carry

- **The record selection rule (Q1) verbatim**, plus the fact that every worktree shares one
  `<repo-slug>/chains/` tree and that a chain-only match can skip another worktree's steps.
- **`--from`'s record behaviour (Q2)**, including `--from` + `--resume`, and that neither flag is
  ever passed into `run(**keywords)` — assert the captured keywords.
- **The plan-match refusal (Q3)**: a drifted record is exit 2, never `_row`'s
  `ChainFieldError` traceback. `_row` stays the belt, not the rule.
- **`archive_attempt()` before a re-dispatch** — the seat exists (Z50) and nothing calls it; the
  failed observation lives only in the row's current fields, so without the call the history is
  lost even though `save_chain` would merge it.
- **Seed the artifact context** from the record's rows for every step before the resume point;
  re-check `Path.exists()` (that is §6's "re-evaluated"), and keep the recorded path as the only
  source (never re-derive it from the declaration and `cwd`).
- **Compare inputs in the published form**: `_resolve_chain_inputs` yields a `Path` for a `path`
  input, the record stores the string (`_json_value`, Z50), so a naive `==` refuses every valid
  resume of a path-bearing chain.
- **`--resume`/`--from` on a legacy chain is exit 2** through one `MESSAGES` row; do not accept
  and drop them, and do not forward them (H13).
- **An all-`succeeded` record is a no-op at exit 0** — one line naming the adopted record, no
  dispatch, no new record.
- **Keep every string in `MESSAGES`** — C6.2 pins the bytes; do not invent its formats here.
- **Do not touch** `save_chain`/`merge_chain_*` semantics, the exit-code table, the stage registry,
  the workflows' signatures, or `aidw/lock.py` (flock needs no stale handling).
- **Non-goals:** a chain-level worktree lock, memoization, `aidw runs resume` for chains, resume
  of a `--dry-run`, and any change to `aidw <workflow> --resume`.

## 8. What I did not check

- **No real Pi invocation** (rule): only `--dry-run --no-fetch`, so `origin/main` freshness and
  the real `preflight` stage's behaviour were not exercised.
- **No live GitHub read.** No `gh` call was made; the PR-derived built-ins were not touched.
- **No full suite, no `aidw doctor`, no `agents validate`, no `prompts check`, no `uv sync`** —
  this is a diagnosis, not a gate. Only the parser guard, `tasks --validate`, `tasks --show`,
  `run --help`, one `run --resume` refusal and the dry run were run.
- **No two-worktree experiment.** The F2 cross-worktree adoption is read from the code
  (`state.py`, `paths.py`, `chain.py`) and not reproduced live; it is the reason Q1 is asked, not
  a measured failure.
- **No `--deep` pass**: premises were checked where the entry and its `Done when`/`Notes` make a
  claim. C6.2's, C7.1's and C7.2's own correctness is out of scope; their text was read only for
  what it says about C6.1 (C6.2 owns the strings, C7.1 deletes `run.py`).
- **The `preflight.md` vs `preflight-report.md` split** was observed, not audited: this report
  is the human diagnostic's artifact (8 predecessors under `docs/implementation-results/`), while
  the shipped stage (Z61) writes `preflight-report.md`. No roadmap entry cites either basename
  today, so writing this file introduces no ambiguous citation.
- **Platform behaviour** (Windows `fcntl`, subprocess portability) was not examined.
- Anything a `focus` argument would have narrowed — none was given.

## 10. Questions asked (answered 2026-12-05)

Asked and answered in the same run; the choice, the rejected options and what was applied are
recorded in `## Decision` below.

1. **Which chain record does `--resume` adopt?** — blocks: the lookup helper and the whole
   `record's chain/inputs do not match` refusal.
   A) Newest record whose `chain` matches, full stop (Z49 (b)'s literal idiom; contract §9 names
      no branch). cost: every worktree shares `<state base>/<owner-name>/chains/`, so a chain
      with no inputs — or one whose inputs coincide — can adopt a sibling worktree's run and skip
      steps that never ran there.
   B) Newest record whose `chain` matches **and** whose recorded branch matches the invocation
      (derive the branch as §5.4 does when `phase`/`task` are declared, else the invoking
      worktree's branch; an additive `branch` key, licensed by contract §8's additive rule).
      cost: a record key, `create_chain_run`'s pinned signature (Z50) gains a keyword, and
      `tests/test_chain_state.py` is re-baselined; a chain that declares neither `phase` nor
      `task` invoked from the base branch still records the base branch, so its protection is
      only as good as its inputs.
   C) `--resume` names the chain-run id explicitly. cost: design §14's usage line and §11's are
      amended, `tests/test_design_doc.py:653-658` is re-baselined, and the operator needs a way to
      discover ids.
   → **recommended: B**, because Z49 (b) promised this task `latest_for_branch` and design §14
   prints *"the most recent `<workflow>` run for branch `<branch>`"* as the repo's resume rule
   (`design.md:2391`, `:2164-2167`), and the chain record is the one record that would then have
   no way to honour it; A is the literal §9 text, but it contradicts both and can skip work.

2. **What does `--from` do to the chain record?** — blocks: the record-continuity code and the
   `--from`/`--resume` interaction.
   A) `--from` alone starts a **new** record (earlier rows stay `planned`); `--from` with
      `--resume` continues the adopted record in the same id, taking precedence over the
      first-not-succeeded rule. cost: a `--from`-only continuation does not show the failed
      attempt in the record it runs under (the old record stays on disk), and a later `--resume`
      of the new record restarts at step 1.
   B) `--from` always adopts the newest matching record and continues it, exactly like
      `--resume` plus a start position. cost: contradicts §12's "the only way a step is not
      re-run is `--resume`", and an accidental `--from` silently appends to an old run with no
      opt-out.
   C) `--from` refuses (exit 2) when a matching record exists unless `--resume` is also given.
      cost: a new refusal rule in §9 and one more thing an operator must know; no silent choice.
   → **recommended: A**, because it is the same pair the workflow layer already settled one level
   down (design §9.4: "with `--resume` it takes precedence over `next_stage` in the same run id,
   without it the run is fresh", `design.md:1766`), and it keeps §12 true without a new refusal.

3. **Does the resume match include the recorded step plan?** — blocks: whether a config edit
   between attempts is a clean exit 2 or a traceback.
   A) Yes — the record's step ids, types and workflows, in order, must equal the definition's;
      otherwise exit 2, the same refusal family as a changed chain or input. cost: a config-only
      reorder or rename forces a fresh run (which is correct, since a row must mean one step),
      one more sentence in §9 and one test.
   B) No — only `chain`/`inputs` (the contract's literal text), and handle the miss defensively
      inside the loop. cost: `_row`'s `ChainFieldError` is the only place the mismatch surfaces,
      so either it leaks as a traceback or the engine acquires a second, undocumented fallback
      that re-maps rows by id — the half-idiom this preflight exists to catch.
   → **recommended: A**, because `_row` already asserts "a loaded chain's rows are its plan's, in
   order" (`chain.py:756`) and §10's exit-2 row is the contract's only code for "a record whose
   chain/inputs do not match" — the plan belongs in that set.

**Already settled, not asked:** exit 2 for an absent/mismatched record (contract §9/§10), a
`skipped` row is re-run because only `succeeded` may be skipped (`state.py:921-928`), the append
and attempt-history shape (Z50, already shipped), five gates (AGENTS.md), the five-gates count and
the `Specs:`/citation and `Gate impact:` corrections (mechanical), and the `aidw/state.py`
deliverable correction (the seat exists; only the caller is missing). The proposals in §5–§6 are
mechanical apart from the three answers above.

## Decision — 2026-12-05

**Owner answer, in one line:** all three recommendations accepted — Q1 **B**, Q2 **A**, Q3 **A**.

**Q1 — branch-scoped selection (B).** Chosen over **A, chain-name-only** (Z49 (b)'s literal
`latest_for_branch` idiom) and **C, an explicit chain-run id**. Why B: Z49 (b) promised this task
`latest_for_branch`, design §14 prints *"the most recent `<workflow>` run for branch `<branch>`"*
as the repository's resume rule, and every worktree shares one `<repo-slug>/chains/` tree, so A
can adopt a sibling worktree's run and skip steps that never ran there (certain for a chain that
declares no inputs). Cost accepted: the additive `branch` key on the chain record (with its
`to_dict`/`from_dict`/`with_steps` mirrors — `with_steps` rebuilds field-by-field and would drop
it), `create_chain_run`'s pinned signature (Z50) gains the branch keyword, and
`tests/test_chain_state.py` is re-baselined. Residual: a chain declaring neither `phase` nor
`task`, invoked from the base branch, records the base branch, so its protection is only as good
as its inputs.

**Q2 — `--from` starts a new record (A).** Chosen over **B, always adopt the newest record** and
**C, refuse `--from` unless `--resume` is also given**. Why A: it is the pair the workflow layer
already settled one level down (design §9.4: "with `--resume` it takes precedence over
`next_stage` in the same run id, without it the run is fresh"), and it keeps §12's "the only way
a step is not re-run is `--resume`" true without a new refusal. Cost accepted: a `--from`-only
continuation does not carry the failed attempt in its own record (the old record stays on disk),
and a later `--resume` of the new record restarts at step 1.

**Q3 — the plan is part of the match (A).** Chosen over **B, the literal `chain`/`inputs`-only
test**. Why A: `_row` already asserts "a loaded chain's rows are its plan's, in order", and B
surfaces a drifted plan as a `ChainFieldError` traceback or as an undocumented row-remapping
fallback. Cost accepted: a config-only rename or reorder forces a fresh run (correct — a row must
mean one step).

**Applied by this run (branch `07-C6.1-preflight`, commit below, never to `main`):**

| File | Change |
|---|---|
| `docs/chain-contract.md` | §9 gains the three bullets — record selection with the run branch and the additive `branch` key, `--from` and the record, the plan in the match — and the operator story is corrected; §10's `2` row now names a chain/branch/inputs/step-plan mismatch and the legacy-chain refusal |
| `design.md` | §17 row **Z63** records the three decisions, the rejected options and their costs, the attempt-history and artifact-seeding facts, and its Gate impact line (the implementation row, next free `Z64`, is C6.1's) |
| `docs/tasks/07 - Configurable chains.md` | C6.1: `Specs:` → `docs/chain-contract.md §9, Design 17`; the missing rules added to `Done when:`; `Deliverable:` and `Tests:` corrected (the attempt-history seat landed in C4.1, so only the caller and the lookup are owed; the `branch` key; artifact seeding; the legacy refusal; the all-`succeeded` no-op; plan drift); `Notes:` carries the traps, the citation and the H10 line; the epic intro's "the workflows already answer this" claim is qualified (`prompt`/`implement` only). The checkbox is **not** ticked |
| `docs/implementation-results/07-C6.1/preflight.md` | This header, the answered-questions heading and this section |

**Not applied, deliberately:** the roadmap entry's checkbox — its postcondition is `I7`'s
byte-exact single-checkbox flip (Z13). The entry's prose was edited under the owner's explicit
instruction, on a branch.

**Gates run for this amendment (docs-only change):** the phase file's parser guard (`200 tasks,
none collapsed`), `uv run aidw tasks --validate` (clean), `uv run aidw prompt 07 C6 C6.1
--dry-run --no-fetch` (`no cited-spec-section problems for `C6.1``, now resolving the
`docs/chain-contract.md §9` citation the entry adds), `uv run --frozen pytest -q -n0
tests/test_design_doc.py tests/test_roadmap.py tests/test_roadmap_format.py
tests/test_roadmap_validate.py tests/test_chain_contract_tables.py` → exit 0, 143 tests (a second
`-q` suppresses pytest's summary line; the exit status is the result), and `uv run aidw prompts
check` → `0 error(s), 0 warning(s)`. The five gates were **not** run: no code, schema, prompt or
agent config changed, and this pass does not run the suite to certify health.
