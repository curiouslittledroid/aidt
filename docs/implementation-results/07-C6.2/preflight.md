# Preflight — 07-C6.2

- Verdict: NEEDS A DECISION FIRST
- Phase: 07
- Task: C6.2
- Date: 2026-12-05T06:36:33Z
- Branch: 07-C6.2-preflight
- Base commit: 2bdae8e
- Focus: —
- Supersedes: —
- Decision: all three recommendations accepted (Q1 A, Q2 C, Q3 A) — `docs/chain-contract.md` §13 and `design.md` §17 Z66 record them; the entry text correction is still open (I7/owner).

## 1. Verdict

**NEEDS A DECISION FIRST.** The entry is legible to AIDW and its two hard preconditions hold
(all four predecessors are ticked; no cited-spec-section problem, so `aidw prompt` does not
refuse), but three of its clauses cannot be implemented as written without a choice the specs
do not make: it requires a **step start line that the engine has never printed** while §17 `Z52`
states a real run prints *one* line per step; it prescribes a **stop line** (`chain stopped: step
`<id>` (`<workflow>`) exited <n>.`) that contradicts both the shipped `MESSAGES` row and its own
prose ("names the chain" — the template has no chain); and it requires the `on_unmet: end` path
to print "**the I2 message**", which exists only as the *legacy* PR-naming line in `run.py` and
`README.md`, while `docs/chain-contract.md` §6 says the generic `on_unmet: end` line already
"reproduces the I2 graceful end". Those three are Owner decisions (§10), not defects the task can
work around: each fixes operator-visible bytes that the task's whole purpose is to pin, and
`design.md` §17 already carries a settled statement (`Z52` R7) that one of the options would
supersede. Everything else is mechanical: one wrong citation (`Design 10`), one Deliverable that
claims work which already shipped, one missing `Gate impact:` line, and one contract section that
must be *appended* rather than inserted.

## 2. Findings

| # | Class | Finding | Evidence |
|---|---|---|---|
| F1 | **Owner decision** — settled text vs roadmap | The entry requires "a step's start line is one line naming the id, the type and the workflow". No such line exists: in a real run the engine prints exactly one line per step, *after* it, and it names the id and the workflow but **not** the type. The only line that names id + type + workflow is the `--dry-run` plan row. §17 `Z52` R7 states the shipped rule as "one operator-visible line per step naming the step id and the workflow on a real run", so adding a start line makes a real run print two lines per step and falsifies that row. | `aidw/workflows/chain.py:163` (`"step": "chain:  {step}  ({workflow})  succeeded"`), `:164` (`step_failed`), `:1708-1717` (the only `_say("step"/"step_failed")` call sites, both after the dispatch), `:158` (`"plan": "chain:  plan  {step}  {type}  {workflow}  args: {args}"`); `design.md:2394` ("`--dry-run` prints one plan line per step (id, type, workflow, resolved args) and a real run one outcome line per step") |
| F2 | **Owner decision** — internal contradiction + shipped bytes | The Done-when's stop template is `chain stopped: step `<id>` (`<workflow>`) exited <n>.`, but the engine prints `chain:  {step}  ({workflow})  failed (exit {code})`, and the legacy prefix it borrows is `chain stopped: `<workflow>` exited <n>.` (workflow only, no step id). The same sentence says the stop "names the chain" — the template contains no chain name, while every other chain-layer refusal opens `chain `<chain>` step `<step>`:`. A `gate` denial and a `script` stop have no workflow to render (`script` is passed as the literal `"script"`). | `docs/tasks/07 - Configurable chains.md:216`; `aidw/workflows/chain.py:164`, `:178` (`gate_denied`), `:1323` (`workflow="script"`), `:168-173` (`token`/`unmet` rows opening `chain `{chain}` step `{step}`:`); `aidw/workflows/run.py:221`, `:284`, `:368`, `:402`, `:435` |
| F3 | **Owner decision** — two documents disagree on the same mechanism | "prints the I2 message": decision I2 defines an *effect* (graceful exit 0, `fix` skipped), and its only byte-level text is the legacy PR-naming line, which `README.md` documents and `tests/test_run_workflow.py` asserts. `docs/chain-contract.md` §6 instead says `on_unmet: end` over the `review_followups` built-in "reproduces the I2 graceful end" through the generic `unmet_end` row — a different string that never names the PR. C7.1 promises the example chains "reproduce their documented behaviour, including … the I2 graceful end", and the surviving assertions from `test_run_workflow.py` "live in C6.2's contract tests", so the choice decides whether those bytes survive at all. | `design.md:1401-1409` (I2); `aidw/workflows/run.py:173-180`; `README.md:476-481`; `tests/test_run_workflow.py:663-664`; `docs/chain-contract.md:417-419`; `aidw/workflows/chain.py:190` (`unmet_end`); `docs/tasks/07 - Configurable chains.md:231` (C7.1) |
| F4 | Stale task text | The Deliverable's first item — `aidw/workflows/chain.py` "(the message functions, collected so they cannot drift between step types)" — is **already shipped**: one `MESSAGES` table plus one `_say`, and the module has exactly one `print`. C4.2's Notes said "collect them in one function", C5.1/C5.2/C5.3/C6.1 each appended rows. The only engine work left is whatever the three decisions above require. | `aidw/workflows/chain.py:58-60`, `:153-160`, `:265-272` (the module's only `print`, at `:272`) |
| F5 | Stale task text — wrong citation | The headline cites `Design 10`, i.e. `design.md` §10 "Error handling", which is the **stage-level** error table (Pi exit codes, gate denied, `postcondition not met`) and is silent on chain-layer messages and exit codes. The table the Done-when means — "C1.1's table" — is `docs/chain-contract.md` §10 "Exit codes". Mechanical fix; the entry's own wording already names the right artifact. | `design.md:1835-1859`; `docs/chain-contract.md:543-556`; `docs/tasks/07 - Configurable chains.md:215` |
| F6 | Spec silence — mechanical home | The Deliverable says `docs/chain-contract.md` "(the output section)"; there is no output section. §11 is CLI surface and §12 the memoization boundary, and both numbers are cited elsewhere (`design.md:2145-2146` cites §11; Z34/Z56/Z62 cite §11; C5.2's Notes pin §12's `never memoized`), so an inserted section renumbers two cited headings. The section must be **appended as `## 13.`**. Not asked in §10 because appending is the only option that moves nothing. | `docs/chain-contract.md` headings at `:557` (§11), `:581` (§12); `tests/test_design_doc.py:884-913` (section-number ↔ heading check, `CHAIN_DECISIONS` only) |
| F7 | Under-enumeration | "every exit code path in C1.1's table has one test asserting the code and the message" — §10 has 6 rows, but exit `2` alone is served by eight distinct `MESSAGES` rows and exit `4` by four, and six more rows arrived with C6.1 *after* this entry's Notes were written. "Path" must be enumerated as "every §10 row **and** every `MESSAGES` row", or the pin is satisfied by one test per code and half the table stays unpinned. Relatedly, the Notes say "Depends on C4.2, C5.1, C5.2" and omit C6.1, whose six resume rows are now part of the pin set (C6.1's own Notes: "Keep every operator-visible line in `MESSAGES`: C6.2 pins the bytes"). Not a blocker: C6.1 is earlier in the file and ticked. | `docs/chain-contract.md:543-556`; `aidw/workflows/chain.py:156-207` (20 rows; `resume_adopted`/`resume_skipped`/`resume_no_record`/`resume_mismatch`/`unknown_from_step`/`legacy_resume` are C6.1's); `docs/tasks/07 - Configurable chains.md:213`, `:219` |
| F8 | Missing convention line | The entry carries no "Gate impact:" line, while every other entry in the phase (C4.2, C4.3, C5.1, C5.2, C5.3, C6.1, C8.1) does. This task changes operator-visible bytes and the contract document, so the drift-checked surfaces and the re-baselined files need naming: `tests/test_design_doc.py` (must **not** move — see F9), the new `tests/test_chain_contract.py`, and the fragment assertions on `chain:  ` that a format change touches. | `docs/tasks/07 - Configurable chains.md:219` (Notes end with "Depends on …", no `Gate impact`); `AGENTS.md` §"Gates", `design.md` §17 `H10` |
| F9 | Trap the Tests line gets backwards | "re-baselined `tests/test_design_doc.py` if §8.6 quotes a message" resolves to **no**: §8.6 after C1.1 is a pointer plus I1/I2/H3.3 and quotes no message. Worse, the pin is the *reverse* of a re-baseline — the suite asserts `"chain complete." not in block`, so putting the new completion line into `design.md` §8.6 fails a test. The bytes belong in `MESSAGES` and the new contract section, never in §8.6. | `tests/test_design_doc.py:586-604` (assert `"chain complete." not in block`, `"followups_published" not in block`); `design.md:1380-1425` |

## 3. Premises verified

| # | Premise the entry (or its Done-when) makes | Result | Evidence |
|---|---|---|---|
| P1 | Predecessors C4.2, C5.1, C5.2 are ticked (and C6.1, the pin-set predecessor the Notes omit) | **verified** | `uv run aidw tasks --phase 07` — `[x]` for C4.2, C5.1, C5.2, C6.1; `aidw prompt … --dry-run` prints "no incomplete predecessors" |
| P2 | Messages are already collected in one place, so a single table can be pinned | **verified** | `aidw/workflows/chain.py:156` (`MESSAGES`), `:265-272` (`_say`, the module's only `print`), 20 rows |
| P3 | No existing test pins the current stop-line bytes, so the format is cheap to change | **verified** — `grep -rl "failed (exit" tests/*.py` → 0 files; only 9 fragment assertions on `chain:  ` exist (plan line, `auto-approving`, the resume-skip line) | `tests/test_chain_gate_policy.py:517-518`, `:648`; `tests/test_chain_resume.py:592`, `:995`, `:1043` |
| P4 | The dry-run plan is deterministic enough for a byte-for-byte golden | **verified** by code reading: the plan uses the fixed `PLANNED_CHAIN_RUN_ID` sentinel (no timestamp, no minted id), env renders in the mapping's declared order, args in resolution order | `aidw/state.py:833`, `:1373-1392`; `aidw/workflows/chain.py:1149-1156` (`_render_env`), `:941-945` (`_render_args`) |
| P5 | "C1.1's table" is closed and enumerable | **verified** — exactly 6 rows, and "There is no other exit code" | `docs/chain-contract.md:543-556` |
| P6 | `tests/test_run_workflow.py` is 840 lines and holds the observable contract that dies with `run.py` | **verified** — 840 lines; the I2 test asserts both the reason line and `chain complete.` | `wc -l tests/test_run_workflow.py`; `tests/test_run_workflow.py:663-664` |
| P7 | `chain complete.` today is printed **only** on the graceful (I2) end, not on a fully-succeeded chain — so the entry's scoping is consistent with legacy behaviour | **verified** — the string occurs once in `run.py`, inside `_ended_because_nothing_was_published` | `aidw/workflows/run.py:173-180`; `README.md:479-480` |
| P8 | The new test module name is free and does not collide with C8.1's table suite | **verified** | `ls tests/` — `test_chain_contract_tables.py` exists, `test_chain_contract.py` does not |
| P9 | The entry does not hardcode a `Z` number, and the next free row is `Z66` | **verified** — highest row is `Z65` (C6.1); the entry's Deliverable names no `Z` | `design.md:2407-2408`; `grep -o "^| Z[0-9]*" design.md \| sort -V \| tail` |
| P10 | `Design 8.6` resolves and is the chain-layer section, and it currently quotes no message | **verified** — pointer + I1 + I2 + H3.3, no literal line | `design.md:1380-1425`; `tests/test_design_doc.py:586-604` |
| P11 | I2's mechanism is already expressible generically: a `bool` built-in plus `on_unmet: end` | **verified** | `docs/chain-contract.md:389` (`review_followups`), `:404-431` (§6, "`on_unmet: end` reproduces the I2 graceful end"); `aidw/workflows/chain.py:1580-1595` |
| P12 | "Five gates green" means exactly the five `AGENTS.md` commands and no sixth | **verified** — this task adds no gate, prompt, script or dependency | `AGENTS.md` §"Gates — run exactly these, and only these" |
| P13 | The exit-3 message is the chain's own row **plus** `gates.decide`'s own output, so "asserting the message" must include both | **verified** — the engine prints no summary of its own; `decide` prints header, summary and prompt | `aidw/workflows/chain.py:1006-1007`, `:1043`; `aidw/gates.py:86`, `:150-151` |
| P14 | `git status` clean, no `07-C6.2` branch/worktree exists yet, so a real run would create one | **verified** | `git status --short` empty; `git branch --list "07-C6.2*"` → only `07-C6.2-preflight`; `git worktree list` |

## 4. What AIDW's own preflight said

`uv run aidw prompt 07 C6 C6.2 --dry-run --no-fetch` (real output, exit 0):

```text
[dry-run] a real run requires the base branch `main` (currently `07-C6.2-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C6.2`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
stage:  preflight [succeeded] (planned) model=deepseek/deepseek-v4-pro
[dry-run] the preflight writes no report; a real run refuses exit 2 when its verdict is `NEEDS A DECISION FIRST`.
branch-setup (planned): worktree add -b 07-C6.2 /Users/phil/software-projects/aidt-workspace/07-C6.2 main
task:   Pin the chain's observable contract: messages, exit codes and dry-run text
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

Parser guard (run after reading the entry):

```text
200 tasks, none collapsed
```

`uv run aidw tasks --validate` → no output (no format errors).

**Environment** (reported as environment, not as task findings):

- Branch `07-C6.2-preflight`, base commit `2bdae8e` — the same commit as `main`. A **real**
  `aidw prompt` run requires the base branch and would refuse (exit 4) from here.
- `git status --short` → empty. Nothing to preserve, nothing to disturb.
- `git worktree list` → 15 entries including `main` (`2bdae8e`) and this `07-C6.2-preflight`
  worktree; sibling phase worktrees `07-C4.3`, `07-C5.1`, `07-C5.2`, `07-C5.3`, `07-C6.1`,
  `07-C8.1`, `07-C8.2` and their `-preflight` twins exist. No `07-C6.2` branch or worktree
  exists, so the planned `branch-setup` step would create one.
- The workflow now plans a **`preflight` stage** (C8.2 shipped it) ahead of `task-prompt`.
- This repo has no `aidw.config.yaml` (C7.2 creates it), so toolkit defaults apply: roadmap
  `docs/tasks`, task prompts `docs/task-prompts`, implementation results
  `docs/implementation-results`.
- With a `NEEDS A DECISION FIRST` verdict written here, a real `aidw prompt 07 C6 C6.2` will
  now refuse at **exit 2**, naming this file. That is the intended gate, not a defect.

## 5. Proposed entry replacement (proposal only — **not applied**)

The roadmap is `I7`'s file and its postcondition is a byte-exact single checkbox flip (`Z13`),
so nothing below is applied here. Route: `aidw run`'s `update-roadmap` stage, or the owner's own
edit.

`docs/tasks/07 - Configurable chains.md:215` — fix the citation (mechanical; F5):

```markdown
- [ ] **C6.2. Pin the chain's observable contract: messages, exit codes and dry-run text** (Design 8.6, docs/chain-contract.md §10, Design 17)
```

`:216` — the Done-when, with the three decision slots left explicit:

```markdown
  - Done when: the engine's human-readable output is specified and tested: «DECISION 1 — either "a real run prints one line per step, naming the id, the workflow and the exit code (the existing `step` row), and the `--dry-run` plan line names the id, the type and the workflow" or "a step's start line names the id, the type and the workflow, beside the outcome line"»; a `workflow` or `script` stop prints one line «DECISION 2 — the exact bytes» that names the step id, its workflow and the exit code (a denied `gate` keeps `gate_denied`'s line and exit 3); a chain that ends early on `on_unmet: end` prints «DECISION 3 — the §6 `unmet_end` line, or the decision-I2 PR-naming line» and then `chain complete.` and returns 0; the dry-run plan is asserted byte-for-byte as one golden; every row of `docs/chain-contract.md` §10 and every row of `MESSAGES` (`aidw/workflows/chain.py:156`) has one test asserting its code and its bytes; five gates green.
```

`:217` — the Deliverable, with the already-shipped half removed (F4) and §13 named (F6):

```markdown
  - Deliverable: `docs/chain-contract.md` (a new `## 13.` output section — appended, never inserted between §11 and §12), `aidw/workflows/chain.py` (only the rows and the stop/plan lines the decisions above fix; the `MESSAGES`/`_say` collection already exists), and the tests below.
```

`:218` — the Tests line, with the conditional resolved (F9) and the re-baseline named (F3/F7):

```markdown
  - Tests: new `tests/test_chain_contract.py` (one test per `docs/chain-contract.md` §10 row and one per `MESSAGES` row, including C6.1's six resume rows; the byte-for-byte dry-run plan golden; the decision-I2 graceful end's two lines), plus the fragment assertions a format change touches (`tests/test_chain_gate_policy.py:517-518`, `tests/test_chain_resume.py:592,995,1043`). `tests/test_design_doc.py` needs **no** re-baseline: §8.6 quotes no message, and it asserts `chain complete.` is *absent* from §8.6.
```

`:219` — the Notes, adding the pin-set predecessor and the missing Gate-impact line:

```markdown
  - Notes: … (unchanged) … Depends on C4.2, C5.1, C5.2 and C6.1 (whose six resume rows are now part of the pin set). Gate impact (H10): no stage id, `when=` token, config key, prompt, agent id or CI gate moves and `uv.lock` is untouched; `docs/chain-contract.md` gains one appended §13 and moves no existing heading (§11 is cited by `design.md` §14 and by Z34/Z56/Z62; §12's `never memoized` phrase is pinned by `tests/test_design_doc.py`); `design.md` §8.6 must gain **no** message text — `tests/test_design_doc.py:586-604` asserts `chain complete.` is absent from it; `tests/test_chain_contract.py` is new and `tests/test_design_doc.py` is unchanged.
```

## 6. Proposed amendment text (offer, do not apply)

**(a) `docs/chain-contract.md` — new section, appended after §12** (F6):

```markdown
## 13. Output

Every operator-visible line the chain layer prints comes from one table,
`aidw/workflows/chain.py:MESSAGES`, printed through one function, `_say`. Step lines and
plans go to stdout; refusals go to stderr. `gates.decide` prints its own header, summary and
prompt for a `gate` step, and the workflows print their own stage lines — the chain layer adds
no second copy of either.

| Line | When | Stream |
|---|---|---|
| «the decision-1/2 rows» | | |
| «the decision-3 row» | | |
```

**(b) `design.md` §17 — one new row `Z66`** (next free; `Z65` is C6.1's), to be written once §10
is answered. It must record: which of the three options was chosen for each of the step line, the
stop line and the I2 message; that the output section is `§13` and no heading moved; and — if the
start line is added — that it **supersedes `Z52` R7's** "one operator-visible line per step"
sentence, in that row's own words rather than by editing `Z52`.

**(c) `README.md`** — only if decision 3 is "generic `unmet_end`": the I2 example at `:476-481`
then shows a line the engine no longer prints. It is C7.1's section to rewrite (C7.1 replaces the
whole `aidw run` section with a configuration tutorial), so C6.2 should **not** edit it; the
prompt must say so, or a follow-up will file it as a C6.2 defect.

## 7. What the prompt must carry

- **Trap (F9, highest value):** `design.md` §8.6 must not gain any message text. The suite
  asserts `chain complete.` is *absent* from §8.6 (`tests/test_design_doc.py:586-604`). The
  entry's own Tests line ("re-baselined … if §8.6 quotes a message") invites the opposite.
- **Trap (F4):** the `MESSAGES`/`_say` collection is already shipped — do not "add" it, and do
  not print anything inline; the module has exactly one `print` and must keep exactly one.
- **Trap (F6):** append `## 13.`; do not renumber §11/§12. `design.md` §14 cites §11, `Z34`/`Z56`/
  `Z62` cite §11, and §12's phrase is pinned.
- **Prompt-fixed, and say it:** every `MESSAGES` row is pinned, including C6.1's six resume rows
  and C5.2's deliberate exclusion ("the captured stream filenames are not fixed by the contract:
  … keep them out of C6.2's `MESSAGES` table") — `SCRIPT_STDOUT_SUFFIX`/`SCRIPT_STDERR_SUFFIX`
  stay out of the golden. `chain.py:129` already says so.
- **Non-goal:** do not touch `aidw/workflows/run.py` or `tests/test_run_workflow.py`. They are
  C7.1's to delete; C6.2 re-establishes the *engine-level* assertions in a new module and leaves
  the legacy ones in place. `Z54` says `run.py` "stays byte-identical until 07-C7.1".
- **Non-goal:** no new exit code, no sixth step status, no change to `docs/chain-contract.md` §10's
  rows — its pinned phrases (`a denied `gate` step`) must stay byte-identical.
- **Non-goal:** no linter, formatter or type-checker; `pytest` is the only verification
  (`design.md` §15), and no test may invoke Pi.
- **Gate discipline:** record the suite through `uv run aidw gate run suite -- uv run --frozen
  pytest` rather than paying for it twice; run exactly the five `AGENTS.md` gates.
- **If decision 2 changes the stop bytes:** also assert the *stream* (stderr for a stop today,
  `_say(..., error=True)`), because the entry says nothing about which stream a stop uses.
- **If decision 1 adds a start line:** the "exactly once" assertions on the existing step line
  (`tests/test_chain_resume.py:592`, `tests/test_chain_gate_policy.py:385`) become
  line-count assertions and must be re-baselined in the same change.

## 8. What I did not check

- **No live engine invocation.** This repo has no `aidw.config.yaml` and no `chains:` block until
  C7.2, so there is no chain to `aidw run --dry-run` here, and creating a fixture config would be
  a second write. The dry-run-plan determinism claim (P4) is code-read, not executed; the byte
  golden must be produced and asserted by the task's own tests.
- **No suite run.** I did not run `pytest`, `aidw doctor`, `agents validate --strict` or
  `prompts check`; I ran only the commands a finding needed (`aidw tasks`, `aidw prompt
  --dry-run`, the parser guard, `git`, `grep`). "Five gates green" is unverified for this tree.
- **No live GitHub read, no Pi invocation, no deployed behaviour** — out of scope by the prompt's
  own rules.
- **C7.1's wording** was read (`docs/tasks/07 - Configurable chains.md:224-231`) only to test
  whether it constrains C6.2's I2 message; I did not preflight C7.1 itself, and its
  "reproduces their documented behaviour" phrase may need the same decision-3 answer.
- **Not verified:** whether `docs/schema/aidw-config.schema.json` or `docs/target-repo-config.md`
  need touching (I read no evidence they do — C6.2 adds no config key — but I did not walk the
  schema).
- **Focus:** none was given, so this is the default pass: every factual claim in the entry and its
  Done-when, not an exhaustive sweep of the chain engine's code.

## 9. Decision (2026-12-05, owner)

**Restated:** the owner accepted all three §10 recommendations — **Q1 A** (no step start line;
the plan row is the line naming id, type and workflow), **Q2 C** (a stop prints
``chain `<chain>` stopped: step `<id>` (`<workflow>`) exited <code>.`` on stderr), **Q3 A** (the
generic `unmet_end` row is decision I2's message, followed by `chain complete.`).

Rejected, with the owner's acceptance of the recommendations' stated costs:

- Q1 **B** (add a start line beside the outcome line) — would print two lines per step,
  falsifying `Z52` R7's "one operator-visible line per step" (which must then be superseded in a
  new row) and turning the `exactly once` step-line assertions into line-count assertions.
- Q2 **A** (the entry's template verbatim, no chain name) — contradicts the same sentence that
  commissioned it, and leaves the stop as the only chain-layer line that does not name its
  chain. Q2 **B** (keep the shipped `chain:  {step} … failed (exit {code})` row) — retires the
  `chain stopped:` vocabulary `README.md` teaches, one task before C7.1 claims to reproduce the
  legacy chains' documented behaviour.
- Q3 **B** (special-case `review_followups` to print `run.py`'s legacy PR-naming line) — a
  built-in-token-shaped string inside a step-type-agnostic engine, against the one-table design
  (`Z52`); it would also freeze a line C7.1 is about to inherit.

What was applied (the amendment texts §6 offered, and nothing else):

1. `docs/chain-contract.md` — new **`## 13. Output`** section, appended after §12. No existing
   heading moved (§11 is cited by `design.md` §14 and `Z34`/`Z56`/`Z62`; §12's
   `never memoized` is pinned). It states the full line table with its streams, the one-table /
   one-function rule, the three decided rules (one line per step, a stop names the chain on
   stderr, `chain complete.` only after the graceful end), and the two neighbour exclusions.
2. `design.md` §17 — new row **`Z66`** recording all three decisions, their rejected options and
   the seat, plus an explicit statement that `Z52` R7 stands **unamended** (Q1 A) and that the
   README I2 example is C7.1's to rewrite (Q3 A).

Not applied, deliberately:

- **The roadmap entry** (`docs/tasks/07 - Configurable chains.md:215-219`). It is `I7`'s file and
  its postcondition is a byte-exact single checkbox flip (`Z13`); the preflight's rule that the
  entry is not applied does not soften because the decisions were answered. The replacement text
  in §5 above is the owner's (or `I7`'s) to apply. Until it lands, the entry still carries the
  three clause wordings the decisions superseded, the `Design 10` mis-citation, its
  already-shipped Deliverable half and its missing `Gate impact:` line.
- **`README.md:476-481`** — its I2 example shows `run.py`'s legacy line, which is still what the
  legacy chain prints today and which C7.1 replaces with the whole `aidw run` section.
- **`aidw/workflows/chain.py`** — no engine change: this pass records the contract the task must
  implement, it does not implement it.

**What clears the verdict:** apply §5's entry replacement (all four bullets). The three
blockers are settled and recorded in `docs/chain-contract.md` §13 and `Z66`; once the entry's
wording, citation and `Gate impact:` line follow them, the entry is **READY** and
`aidw prompt 07 C6 C6.2` has nothing left to refuse on. Re-running this preflight after that
edit should re-derive the decisions from the tree and not ask again.

**Divergence found after the report was written, recorded rather than fixed:** this file is
`preflight.md` because this prompt names it (§9) and ten sibling `preflight.md` reports exist,
but 07-C8.2 shipped the engine's own preflight stage (`prompts/preflight.md`, commit `fd26b5a`)
with a **different** artifact — `<implementation_results_dir>/<phase>-<task>/preflight-report.md`,
a bare `Verdict:` line, `### n.` decisions carrying `Options`/`Recommended default`/`Pin`/`Costs`
and a final `## Coverage` section — and that stage's refusal reads *that* file, not this one. So
a real `aidw prompt 07 C6 C6.2` will run its own preflight and write its own report; this
human-run report is not the gate. Whether the two report formats should converge (and whether
this diagnostic prompt should be retired in favour of the shipped stage) is an owner decision
this pass did not make.
