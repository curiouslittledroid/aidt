# Preflight — 07-C7.1c

- Verdict: NEEDS A DECISION FIRST
- Phase: 07
- Task: C7.1c
- Date: 2026-12-05T11:07:19Z
- Branch: 07-C7.1c-preflight
- Base commit: 6e6f704
- Focus: —
- Decision: A — `docs/workflow-stages.md`'s new section points at contract §3.1–§3.3's refusal tables instead of reprinting them; the entry correction and the `design.md` §1 amendment below clear the verdict, and `C7.1c` is READY once it is authored from the amended entry

## 1. Verdict — NEEDS A DECISION FIRST

`07-C7.1c` is legible to AIDW and its citations all resolve: `Design 8.6`, `Design 14` and
`Design 17` exist and say what the entry assumes, both predecessors (`C7.1a`, `C7.1b`) are `[x]`,
and the legacy surface the entry says to rewrite is really there and really retired. It is not
buildable as written because of one thing the specs leave open: the step-type table it orders is
**already an executable-pinned enumeration in the contract** (`docs/chain-contract.md`
§3.1–§3.3, pinned in both directions by `tests/test_chain_contract_tables.py`, shipped as
`07-C8.1`), so a second table in `docs/workflow-stages.md` is either a duplicate of the contract's
tables — which the entry's own `Notes:` forbids ("must not hand-keep a second copy of the
contract") — or a pointer, which is not what `Done when:` describes ("carrying … its load-time
refusals with the dotted seat and exit code"). `07-C8.1` shipped after this entry was written, so
the entry never accounts for it. Two smaller defects (a stale `design.md` table the entry's
`Deliverable:` omits, and a CLI usage block clause that under-specifies what must go) are
mechanical and are proposed below, not asked about.

## 2. Findings

| # | Class | Finding | Evidence |
|---|---|---|---|
| F1 | **Owner decision** — two settled sections disagree | The step-type table's content is already the contract's (§3.1/§3.2/§3.3 each carry one `\| rule \| seat \| exit \| pinned by \|` table — 17 + 2 + 20 rows), and `07-C8.1` pins them against the validator's real refusal sites with an AST walker (both directions + seeded non-vacuity). The entry asks `docs/workflow-stages.md` to carry "one row per step type carrying its execution model and its load-time refusals with the dotted seat and exit code" while the same entry's `Notes:` forbids "a second copy of the contract". The contract also claims the closed vocabulary and defers only the *stages* to this document. Nothing in either document says which document wins. | entry `docs/tasks/07 - Configurable chains.md:246` and `:249`; `docs/chain-contract.md:5-18` (Status: "The vocabulary below is closed… a later task amends this document in its own PR rather than inventing a synonym or a second spelling", and "`docs/workflow-stages.md` owns the stages a `workflow` step runs"); `docs/chain-contract.md:133-149`, `:184-185`, `:235-254`; `tests/test_chain_contract_tables.py:1-34`, and its `[x]` tick at `docs/tasks/07 - Configurable chains.md` (`uv run aidw tasks --phase 07`: `[x] 07 C8 C8.1`) |
| F2 | **Stale task text (mechanical)** | `design.md` §1's workflow-group table still declares the three retired chains as `aidw run`'s content. `C7.1b`'s `Done when:` enumerated §3, §8.6 and §17 only, so this row survived it, and `C7.1c`'s `Deliverable:` omits `design.md` §1. No test pins that table, so the correction re-baselines nothing. | `design.md:39` — `\| Chains \| \`aidw run\` \| \`task-to-pr\`, \`review-and-fix\`, \`prompt-to-fix\` \|`; contrast `design.md:1427-1429` (already correct: "No chain ships with AIDT… exist only as entries in `chains.example.yaml`"); `tests/test_design_doc.py:1094-1107` pins §1 *phrases* only, never the table |
| F3 | **Under-specified `Done when:` (mechanical)** | "the README's CLI usage block no longer declares the three legacy chains" is not enough: the same block declares the ten retired options and the three positionals, which the shipped `aidw run` no longer accepts. Removing only the three names leaves a usage block whose other lines all exit 2. | `README.md:689-694` (`[--yes] [--strict] [--parallel] [--force-model] [--max-iterations N] … [--allow-incomplete-prereqs]`, and the three positionals); shipped surface from `uv run aidw run --help` → Options are exactly `--list --json --set --resume --from --dry-run` (verbatim in §4) |
| F4 | Trap (not a defect) | A README rewrite must not introduce `uv run aidw …` in the tutorial: `_command_position_violations` fails on either `uv run aidw` or `uv sync` outside the `## Development` section. | `tests/test_readme_doc.py:217-247` |
| F5 | Trap (not a defect) | The tutorial's first taught command cannot work in this repository until `C7.2`: with no `aidw.config.yaml` and no `aidw/config.yaml`, `aidw run --list` prints `no chains configured`. A configuration tutorial citing `chains.example.yaml` must therefore start with the copy into `<target>/aidw/config.yaml`. | ran here: `uv run aidw run --list` → `no chains configured`; entry `:249` ("this repository has no `aidw.config.yaml` until C7.2" is C3.3's note, not this entry's) |
| F6 | Note — stale pointer inside a settled row | `design.md` `Z66` records the I2-example rewrite as "07-C7.1's", a task id the three-way split retired; `C7.1c` is the successor. The row is append-only, so this is context for the prompt, not an edit. | `design.md:2412`: "…is 07-C7.1's to rewrite in the section it already replaces" |
| F7 | Note — bytes the prompt must carry | The replacement the entry asks for has an exact spelling and two streams: `MESSAGES["unmet_end"]` prints to **stderr**, `MESSAGES["complete"]` (`chain complete.`) to **stdout**. The README block that gets replaced is a single mixed-stream block, so the rewrite must either say which lane is which or keep the convention it already uses. | `aidw/workflows/chain.py:193-201`, `:1523-1536`; pinned by `tests/test_chain_contract.py:9-13`, `:88-92` (`UNMET_END_LINE`) |
| F8 | Verified — nothing to do | The `auto_approving` line survives the retirement and stays the engine's I1 observable, so the README may keep it; only the flag-based guidance (`--yes`/`--deny-gates`) goes. | `aidw/workflows/chain.py:175-179`; `docs/chain-contract.md:445-450` |

## 3. Premises verified — what held

| # | Claim (from the entry) | Verdict | Evidence |
|---|---|---|---|
| P1 | `chains.example.yaml` exists at the repo root, declares the three compositions in that order, `prompt-to-fix` is the only chain that approves a gate | verified | `chains.example.yaml:21`, `:32-38`, `:59-77` (`approve-fix-pr: ask`), `:104-116` (`approve-followups: approve`) |
| P2 | `aidw/workflows/run.py` is gone and no `aidw/` module names a retired chain | verified | `ls aidw/workflows/` → `approve chain fix implement preflight prompt review`; `grep -rn "prompt-to-fix\|task-to-pr\|review-and-fix" aidw/ --include=*.py` → empty |
| P3 | The README's `aidw run` section is a legacy tutorial, including the I2 block and the "do **not** pass `--yes`" guidance the retirements invalidate | verified | `README.md:448-491`: `:451-453` (three legacy invocations), `:457-459`, `:462-472`, `:476-489` (I2 block), `:479` (the deleted engine's sentence) |
| P4 | The README's CLI usage block declares the three legacy chains | verified | `README.md:689-694` |
| P5 | `docs/workflow-stages.md` carries a `## Chains (`aidw run`)` section that says "Chains are code, not configuration" and lists the three chains | verified | `docs/workflow-stages.md:605-615` |
| P6 | That section is **not** drift-checked today; the guard matches only `### <workflow> — stage inventory` headings | verified | `tests/test_workflow_stages_doc.py:269` — `re.findall(r"^### \`([A-Za-z0-9_-]+)\` — stage inventory$", …)`; no other chain-shaped parse in the module |
| P7 | Exactly two surviving `aidw run prompt-to-fix` mentions outside that section — `review`'s I2 note and the gate-precedence note | verified | `docs/workflow-stages.md:355` and `:540` (repo-wide grep for the three names in `docs/` returns only these two plus the table at `:613-615`) |
| P8 | `docs/faq/gates.md` §1.6 carries the `aidw run prompt-to-fix --pr 42` line and the "auto-approves exactly one gate" sentence, and the `deny` > `skip` rule it teaches survives elsewhere | verified | `docs/faq/gates.md:136`, `:139-140`; rule also at `docs/chain-contract.md:449-450`, `:474` and `design.md` §8.6 (pinned by `tests/test_design_doc.py:623`) |
| P9 | Step types and token families are machine-readable in the validator's own modules | verified | `aidw/chain_registry.py:113` (`STEP_TYPES = ("workflow", "gate", "script")`), `:117-123` (`STEP_KEYS`), `:244-250` (`BUILTIN_TOKENS`, 5 names); `aidw/workflows/chain.py:418-426` (`RESOLVERS`, "One entry per §5.1 family" → keys `input`, `builtin`, `step`), `:344` (`BUILTIN_TOKEN_TYPES`) |
| P10 | The contract's token sections exist and close over three forms, five built-ins | verified | `docs/chain-contract.md:312-322` (§5.1's three-form table; `:322` applies the word *family* to only two of the three), `:382-390` (§5.4's five rows, each with its own `Unmet when`) |
| P11 | `Design 14` already describes the configuration surface, not the legacy chains | verified | `design.md:2116` (`aidw run --list [--json]`), `:2148` ("The `aidw run` surface is the chain layer's, specified in `docs/chain-contract.md` §11") |
| P12 | `Design 8.6` is the shrunk pointer carrying I1/I2/H3.3, and does not itself quote the I2 message | verified | `design.md:1383-1429`; `tests/test_design_doc.py:589-605` asserts `chain complete.` is absent from the block |
| P13 | `Design 17` is the append-only decision log and the entry hardcodes no `Z` number | verified | 71 `Z` rows in §17, highest `Z71` (`design.md:2418`); next free is **Z72**; the entry says only "§17 gains the implementation row" (`:247`) |
| P14 | `docs/faq/gates.md` riding here (not on C7.1b) is the owner's decision | verified | `design.md:2418` `Z71` (g): "`docs/faq/gates.md` §1.6 and `docs/workflow-stages.md`'s chain mentions are **not** this task's: the owner settled them onto C7.1c"; `docs/implementation-results/07-C7.1b/preflight.md:11` (Q2 → B) |
| P15 | `tests/test_readme_doc.py`'s `_LAYOUT_ENTRIES` moves only if the layout block gains a line | verified | `tests/test_readme_doc.py:94-107` is a closed 12-entry tuple asserted against the `## Layout` section (`:293-300`); the run tutorial adds no layout line, so it does not move |
| P16 | The README is wheel metadata only, so `tests/test_packaging.py` does not move | verified | `pyproject.toml:5` (`readme = "README.md"`); `tests/test_packaging.py:83`, `:284-285`, `:426` |
| P17 | Both predecessors are ticked, so the ordering gate passes | verified | `uv run aidw tasks --phase 07` → `[x] … C7.1a`, `[x] … C7.1b`, `[ ] … C7.1c`, `[ ] … C7.2` |
| P18 | The `Gate impact:` line is accurate: five gates, no inventory/CI change, `uv.lock` untouched | verified | `AGENTS.md` "Gates — run exactly these, and only these" lists the five; scope is three documents + one test, no prompt/script added, so `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` and CI do not move |

**Is the `Done when:` testable with what exists?** Yes — after F1 is settled. `STEP_TYPES`
(`chain_registry.py:113`) is the enumerated step-type source; `RESOLVERS`' three keys
(`chain.py:418-426`) are the enumerated family source; `BUILTIN_TOKENS` + `BUILTIN_TOKEN_TYPES`
enumerate the built-ins. "A dropped or renamed row fails" is only honest as a *seeded mutation*
case, the shape `tests/test_chain_contract_tables.py:771`
(`test_dropping_the_rows_that_own_a_site_uncover_it`) and `tests/test_chains_example.py` already
use — not as a prose claim.

**Does the task quietly require a decision the specs never made?** Yes, one: F1.

## 4. What AIDW's own preflight said

`uv run aidw prompt 07 C7 C7.1c --dry-run --no-fetch` — exit **0**, verbatim:

```text
[dry-run] a real run requires the base branch `main` (currently `07-C7.1c-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C7.1c`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
stage:  preflight [succeeded] (planned) model=deepseek/deepseek-v4-pro
[dry-run] the preflight writes no report; a real run refuses exit 2 when its verdict is `NEEDS A DECISION FIRST`.
branch-setup (planned): worktree add -b 07-C7.1c /Users/phil/software-projects/aidt-workspace/07-C7.1c main
task:   Make the chain documentation configuration-first
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

`uv run aidw tasks --validate` → no output (no format errors). Parser guard:
`202 tasks, none collapsed`.

Environment (decides whether a real run refuses):

- branch `07-C7.1c-preflight`; HEAD `6e6f704` (identical to `main`); `git status --short` **clean**.
- `git worktree list` shows no `07-C7.1c` worktree and `git branch --list '07-C7.1c*'` shows only
  the preflight branch, so a real run would create `-b 07-C7.1c main` as planned above.
- **The real run will refuse from this worktree**: it requires the base branch `main`, and this
  checkout is on a preflight branch (exit 4). The run must be launched from the control worktree
  on `main`.
- No prior `docs/implementation-results/07-C7.1c/` existed (nothing to supersede).

## 5. Proposed entry replacement (proposal only — not applied)

The roadmap is `I7`'s file; its postcondition is a byte-exact single checkbox flip (Z13). Route:
`aidw run`'s `update-roadmap` stage, or the owner's own edit — never this pass.

**`- Done when:` (`docs/tasks/07 - Configurable chains.md:246`) — replace two clauses, keep the
rest byte-identical:**

```text
the README's CLI usage block declares only `aidw run --list [--json]` and
`aidw run <chain> --set k=v … [--resume] [--from <step-id>] [--dry-run]`, dropping the three legacy
names, the ten legacy-only options and the three `phase`/`epic`/`task` positionals;
`docs/workflow-stages.md`'s "Chains (`aidw run`)" section is replaced by a configuration-first
step-type and token reference — one row per step type, read from `aidw.chain_registry.STEP_TYPES`,
carrying its execution model and a pointer to the contract's own refusal table (§3.1/§3.2/§3.3,
which `tests/test_chain_contract_tables.py` already pins against the validator) rather than a second
copy of it, one row per token family, read from `aidw.workflows.chain.RESOLVERS`'s three keys, with
the `builtin` row naming `aidw.chain_registry.BUILTIN_TOKENS` and deferring each token's own unmet
rule to contract §5.4 — with a drift test that reads those same definitions and a seeded
non-vacuity case proving a dropped or renamed row fails, and "Keeping this document true" names
that new check;
```

**`- Done when:` — add one clause before "five gates green":**

```text
and `design.md` §1's workflow-group table stops naming the three chains as `aidw run`'s content
(the reference example is named instead);
```

**`- Deliverable:` (`:247`)** — `design.md` §17 becomes `design.md` §§1, 17.

**`- Notes:` (`:249`) — append:**

```text
`tests/test_chain_contract_tables.py` (07-C8.1, shipped after this entry was written) already pins
contract §3.1–§3.3/§5.2's `| rule | seat | exit | pinned by |` tables against the validator's real
refusal sites in both directions, so the new section points at those tables instead of reprinting
them: a second enumeration would make every future validator branch a two-document edit and would
need the walker extended to cover it. The tutorial must open with the copy of `chains.example.yaml`
into `<target>/aidw/config.yaml` — with no config, `aidw run --list` prints `no chains configured`
in this repository until C7.2 — and it must keep `uv run aidw` out of every non-Development section
(`tests/test_readme_doc.py`'s `_command_position_violations`). The I2 example's two lines are
different streams: `unmet_end` on stderr, `chain complete.` on stdout.
```

## 6. Proposed amendment text (offer, do not apply)

**(a) `design.md:39`** — the table cell becomes:

```text
| Chains | `aidw run` | a target-declared `chains:` block; `chains.example.yaml` is the reference |
```

No `tests/test_design_doc.py` change: §1's *phrases* are pinned (`:1094-1107`), its table is not.

**(b) If F1 is answered "print the refusal rows"** — `docs/chain-contract.md` §1's Status paragraph
must gain the carve-out, because today it says the vocabulary "is closed… Adding one is a change to
this document" and the closed tables already have an executable pin:

```text
`docs/workflow-stages.md` reprints §3.1–§3.3's refusal tables as a reader's reference; the
enumerations in this document remain the source of truth and `tests/test_chain_contract_tables.py`
pins both copies against the validator.
```

**(c) No `design.md` §17 row is proposed here.** `C7.1c`'s own implementation row is `Z72` (next free
of 71 `Z` rows, highest `Z71` at `:2418`) and belongs to the implementation, not to this pass.

## 7. What the prompt must carry

- **Traps.** (i) `uv run aidw` anywhere outside `## Development` fails `tests/test_readme_doc.py` —
  the tutorial uses `aidw`. (ii) `aidw run --list` prints `no chains configured` here until `C7.2`,
  so the tutorial's step 1 is copying `chains.example.yaml` to `<target>/aidw/config.yaml`. (iii) The
  I2 replacement is two lines on two streams, byte-pinned by `tests/test_chain_contract.py`:
  `MESSAGES["unmet_end"]` (stderr) then `MESSAGES["complete"]` = `chain complete.` (stdout). (iv) The
  `auto_approving` line survives — `gates: {approve-followups: approve}` still prints it; only the
  `--yes`/`--deny-gates` guidance is wrong. (v) `aidw fix --pr 42 --deny-gates approve-followups`
  and `--max-iterations` remain valid on the *workflow* commands; the ban is scoped to
  `aidw run <chain>`. (vi) `_LAYOUT_ENTRIES` does not move (the tutorial adds no layout line).
- **Prompt-fixed decisions this pass settles (do not re-decide).** The token row set is `RESOLVERS`'
  three families, because `aidw/workflows/chain.py:419` defines the term: "One entry per §5.1
  family" — so `input`, `builtin`, `step`, with the operator spelling `<step>.output.<key>` in the
  row. The `builtin` row names the five `BUILTIN_TOKENS` and defers each token's unmet rule to
  contract §5.4, because `Unmet when` is per token, never per family. The step-type row set is
  `STEP_TYPES`, in its declared order.
- **Non-goals.** No code change, no new config key, no new stage id, no new `Z` row before `Z72`, no
  edit to `docs/chain-contract.md` §3/§5 tables, no edit to `tests/test_chain_contract_tables.py`,
  no reprint of the contract's closed tables, no `--pr`/`--deny-gates`/`--yes`/`--max-iterations`
  taught as `aidw run` options.

## 8. What I did not check

- Any real Pi invocation: the `preflight` stage `aidw prompt` now plans (`stage: preflight
  [succeeded] (planned) model=deepseek/deepseek-v4-pro`) was **not** run — no tokens were spent, so
  its verdict on F1 is unknown.
- The full suite: I ran `pytest` never; every test claim above is a read of the test source, not an
  execution.
- A wheel build, so the "README is metadata only" claim rests on `pyproject.toml:5` and the existing
  assertions, not on a built artifact.
- `gh` reads: none needed, none made.
- The README outside the `aidw run` section and the `Commands` block — I did not audit the rest of
  the guide for other pre-C7.1b run claims.
- `docs/faq/*` beyond `gates.md` §1.6: a repo-wide grep for the three chain names returned only
  `docs/faq/test-stage-and-tdd.md:133` (`tdd-task-to-pr:`, a reader's own chain id in a config
  example — legitimate) and the historical `docs/prompt-to-fix-stage-gating.md`, which `C7.1b`
  already marked historical.
- Whether `docs/workflow-stages.md`'s new tables should live in `tests/test_workflow_stages_doc.py`
  or extend `tests/test_chain_contract_tables.py`'s walker — that follows from F1's answer, not from
  this pass.

## Decision

- Date: 2026-12-05T11:22:00Z
- Question: F1 — does `docs/workflow-stages.md`'s new step-type/token section reprint the
  contract's per-step-type load-time refusal tables, or point at them?
- Owner's answer: **A** — point at them. The section names each step type from
  `aidw.chain_registry.STEP_TYPES`, carries its execution model and the refusal *form* (dotted
  seat, exit 2), and defers the enumeration to `docs/chain-contract.md` §3.1/§3.2/§3.3. The
  separate list of per-step-type rows is not reprinted.
- Rejected: **B** — reprint the rows in `docs/workflow-stages.md`. Rejected because
  `tests/test_chain_contract_tables.py` (07-C8.1, ticked `[x]`, shipped after this entry was
  written) already pins those four tables against the validator's real `Issue(ERROR, …)` sites in
  both directions, with a seeded non-vacuity sweep; a second enumeration would make every future
  validator branch a two-document edit and would need that walker extended to cover it, and
  `docs/chain-contract.md:13-18` states that a closed-vocabulary change is a change to *that*
  document "rather than inventing a synonym or a second spelling".
- Also settled by this pass (not asked, because the tree decides them): the token row set is
  `aidw.workflows.chain.RESOLVERS`' three families — `aidw/workflows/chain.py:419`, "One entry per
  §5.1 family" — with the `builtin` row naming the five `BUILTIN_TOKENS` and deferring each
  token's `Unmet when` rule to contract §5.4, because that column is per token and never per
  family.

### Texts applied on `07-C7.1c-preflight`

1. `docs/tasks/07 - Configurable chains.md:246` — the CLI-usage clause now reads "declares only
   `aidw run --list [--json]` and `aidw run <chain> --set k=v … [--resume] [--from <step-id>]
   [--dry-run]`, dropping the three legacy names, the ten legacy-only options and the three
   `phase`/`epic`/`task` positionals"; the `workflow-stages.md` clause now names the read sources
   (`STEP_TYPES`, `RESOLVERS`, `BUILTIN_TOKENS`), the pointer to §3.1–§3.3 and §5.4, and the
   seeded non-vacuity case; a new clause adds `design.md` §1's table.
2. `docs/tasks/07 - Configurable chains.md:247` — `Deliverable:` becomes `design.md` §§1, 17.
3. `docs/tasks/07 - Configurable chains.md:249` — `Notes:` records 07-C8.1's walker as the reason
   for the pointer, the `no chains configured` first step, the `uv run aidw` trap and the two
   stderr/stdout lanes of the I2 example.
4. `design.md:39` — §1's workflow-group table now reads "a target-declared `chains:` block;
   `chains.example.yaml` is the reference". No test re-baseline: §1's pins are phrase-level
   (`tests/test_design_doc.py:1094-1107`), never the table.

**Not applied, deliberately:** no `docs/chain-contract.md` carve-out (option A needs none), no
`design.md` §17 row (C7.1c's implementation row is `Z72` and belongs to the implementation), no
change to `README.md`, `docs/workflow-stages.md`, `docs/faq/gates.md` or
`tests/test_workflow_stages_doc.py` (those are the task's work), and no checkbox flip — the
roadmap tick is `I7`'s postcondition (Z13), not this pass's.

### What clears the verdict

Merge this amendment with the corrected entry; `C7.1c` is then **READY** and authorable as
written. The header's verdict line stays as it is: it describes the tree this pass judged, before
these texts were applied.
