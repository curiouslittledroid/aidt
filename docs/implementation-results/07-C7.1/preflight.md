# Preflight — 07-C7.1

- Verdict: BLOCKED
- Phase: 07
- Task: C7.1
- Date: 2026-12-05T07:22:08Z
- Branch: 07-C7.1-preflight
- Base commit: 984b547
- Focus: —
- Decision: three-entry split (C7.1a example config / C7.1b retirement / C7.1c documentation) — owner-settled 2026-12-05 and applied to the roadmap on branch `07-C7.1-preflight`; the split clears the BLOCKER, and each successor entry is authorable in turn as its predecessor is ticked

## 1. Verdict — BLOCKED, on the entry's shape rather than on its citations

The entry's facts are, with three exceptions, true: `aidw/workflows/run.py` exists and is the
deletion target, the three chain names and their compositions match the code, `prompt-to-fix`
really is the only chain that auto-approves a gate, both fix-bearing chains really do carry the
I2 graceful end, and `docs/workflow-stages.md` really does carry a `## Chains (`aidw run`)`
section that really is not drift-checked. AIDW's own preflight has nothing to say against it —
no incomplete predecessor, no cited-spec problem (`--dry-run` output in §4).

It is **BLOCKED** for two reasons that no implementation can work around:

1. **It trips the sizing rule that C8.2 shipped.** `prompts/task-prompt.md:56-59` (design §17
   Z61) says an entry that "bundles a temporary-surface retirement, **or** more than two
   doc/schema/test re-baselines beside its behaviour change, is never authored as one prompt and
   never rides a `READY` preflight note", and requires the author to return `blocked: <reason>`
   at exit 3 naming "the split it needs — one entry per deliverable class", because "the split is
   a roadmap edit outside this workflow (design §17 Z13)". C7.1 trips **both** clauses: it retires
   the temporary surface `aidw/workflows/run.py` (plus the legacy CLI/engine surface behind it)
   *and* it needs at least five test re-baselines and three doc rewrites (finding F1). C8.2 is
   `[x]` in this phase file — the rule post-dates C7.1's text, which is the ordering mismatch this
   pass exists to catch.
2. **Its `Deliverable:` does not cover its own `Done when:`.** "no chain is defined in `aidw/`"
   requires `aidw/cli.py` (`LEGACY_CHAINS` at :811, the three dispatch branches at :1177/:1198/
   :1222, ten legacy-only options at :1018-:1060) and `aidw/workflows/chain.py`
   (`LEGACY_FLAG_DEFAULTS` at :240-251, `legacy_flag_refusal` at :729-750,
   `legacy_resume_refusal` at :902-918, two `MESSAGES` rows at :202-206/:226-230) to change.
   The Deliverable names neither file (finding F2). The phase intro at
   `docs/tasks/07 - Configurable chains.md:5-6` is explicit that the hardcoding is "`aidw/workflows/run.py`
   plus three `if` branches in `aidw/cli.py`", and the phase exit criteria at `:77` say
   "no chain is hardcoded anywhere in `aidw/`".

BLOCKED per §7's third clause: a premise — "this is one authorable task whose Deliverable covers
its Done-when" — is false in a way the task cannot work around, because the fix is a roadmap edit
(`I7`'s byte-exclusive job, Z13). §5 proposes the split; §10 records that no further owner
decision is needed to unblock a re-run.

## 2. Findings

Every row is either a false premise, a missing deliverable, stale text or an unenumerated
assertion. No row is an implementation proposal.

| # | Class | Finding | Evidence |
|---|---|---|---|
| F1 | **Blocker** — sizing rule (Z61) | The entry bundles a temporary-surface retirement **and** ≥5 doc/schema/test re-baselines beside its behaviour change, so the `task-prompt` author stage is instructed to answer `blocked:` at exit 3 instead of authoring a prompt. Re-baselines the current entry implies: `tests/test_packaging.py` (F4), `tests/test_cli.py` (:839, :969, :992), `tests/test_chain_contract.py` (:525, :534, `REST_OF_THE_TABLE` :747-757), `tests/test_chain_workflow.py` (:951, :979), `tests/test_chain_resume.py` (:1199-1207, :1467), plus deleting `tests/test_run_workflow.py`; docs: `README.md`, `docs/workflow-stages.md`, `design.md` §3/§8.6/§17, `docs/chain-contract.md:3-6`. | `prompts/task-prompt.md:31` (the `blocked:` reason list includes "the entry bundles more than one deliverable class"), `:56-59` (the rule itself); `design.md` row `Z61`; C8.2 is ticked in `docs/tasks/07 - Configurable chains.md:239ff` |
| F2 | **Blocker** — Deliverable under-scoped | `Done when:` requires "no chain is defined in `aidw/`", but `Deliverable:` lists only "delete `aidw/workflows/run.py`". Removing the three names from `aidw/` requires `aidw/cli.py` and `aidw/workflows/chain.py`, neither of which appears in the Deliverable; without them `aidw run task-to-pr` still dispatches `run_workflow.task_to_pr`. | entry `docs/tasks/07 - Configurable chains.md:228` vs `:229`; `aidw/cli.py:811` `LEGACY_CHAINS`, `:88` `from aidw.workflows import run as run_workflow`, `:1177`, `:1198`, `:1222`; phase intro `:5-6`, exit criteria `:77` |
| F3 | **False premise** | "their surviving assertions live in C6.2's contract tests" — C6.2 shipped **engine-level** output pins (`MESSAGES`/`_say`, the §13 table, one test per §10 exit row). It asserts nothing about the three chains' *compositions*; its only mention of a legacy chain is the `--resume` refusal (`tests/test_chain_contract.py:534-546`). The surviving behaviour claims of `tests/test_run_workflow.py` have no home in C6.2 and will be silently lost. Also, that file has **no** pytest fixtures (26 tests, module-level helpers `_init_repo`/`_roots`/`_make_bare_with_control`/`_chain_layout`), so "its three-chain fixtures" is imprecise. | `grep -c '^def test_' tests/test_chain_contract.py` → `13`; `grep -n 'task_to_pr\|task-to-pr' tests/test_chain_contract.py` → only `:534-546`; `grep -n '@pytest.fixture' tests/test_run_workflow.py` → no matches; `wc -l tests/test_run_workflow.py` → `840` |
| F4 | **False premise, self-negating** | "`chains.example.yaml` ships in the wheel (force-included, **asserted by the packaging test**)" — the packaging test asserts the exact **opposite** today: `force-include == RUNTIME_ASSET_DIRS`, a three-key mapping, under a docstring that says "Exactly three — nothing else is bundled." The requirement is implementable, but only by re-baselining that test *and* its invariant comment, which the entry presents as an existing guarantee. | `tests/test_packaging.py:47-53` (`RUNTIME_ASSET_DIRS`, "Exactly three"), `:278-289` (`assert wheel_target["force-include"] == RUNTIME_ASSET_DIRS`); `pyproject.toml:43-46` (three entries today) |
| F5 | **Untestable Done-when** | "reproduces their documented behaviour" is never enumerated, and two documented behaviours are **not expressible in config at all**: (a) `--yes` / `approve_all` — a step may not declare `approve_all` in `args:` and a `gates:` policy compiles to `skip_gates` never `approve_all` (Z62); (b) `--deny-gates`/`--max-iterations`/`--parallel`/`--force-model` — all refused on a configured chain. README documents `--yes` for the chains (`README.md:456-457`). Nothing in the entry's `Tests:` row asserts step order, gates or preconditions of the example. | `docs/chain-contract.md:136` (`args` key `approve_all` is refused), `aidw/chain_registry.py:231` (`GATE_PARAMETERS`), `aidw/workflows/chain.py:240-251` + `:742-750` (`LEGACY_FLAG_DEFAULTS`, `legacy_flag_refusal`); entry `:230` (`Tests:`) |
| F6 | **Missing deliverable — `design.md`** | The entry cites `Design 17` but its Deliverable names no `design.md` path, while the change makes three parts of it false: §3's tree lists `run.py`; §3's opening sentence says the toolkit ships "three repo-root sibling directories that ship in the wheel"; §8.6:1423 says "Until C7.1 deletes `aidw/workflows/run.py`, the three historical chains … remain the compatibility path", which C7.1's own PR falsifies. Every sibling entry (C5.2, C5.3, C6.1, C6.2, C8.1) carries an explicit "design.md §17 … next free `Z`" deliverable. | `design.md:129` ("three repo-root sibling directories that ship in the wheel"), `:138` (`… approve.py, run.py`), `:1423`; entry `:227` (cites `Design 17`) vs `:229` |
| F7 | **Stale spec text** | `docs/chain-contract.md`'s Status paragraph is time-boxed to this task: "The layer this document specifies is built by tasks C2.1–C7.1 of that phase; until C7.1 deletes `aidw/workflows/run.py`, the three historical chains … remain the compatibility path". After C7.1 that sentence is false and the document is the design of record. Not in the Deliverable. | `docs/chain-contract.md:3-6` |
| F8 | **Stale text C7.1 owes but does not list** | (a) `README.md:479` is the legacy I2 line (`` chain:  review published no follow-ups for PR #72 … ``) — Z66 explicitly assigns that example to 07-C7.1; (b) `README.md:689-692` is the CLI usage block, which still declares the three legacy chains and their flags; (c) `aidw/discovery.py:29` documents `aidw/workflows/run.py`'s four inline helpers as still present "until 07-C7.1"; (d) `docs/faq/test-stage-and-tdd.md:153` ("`aidw/workflows/run.py` is deleted only in C7.1"); (e) `docs/prompt-to-fix-stage-gating.md:8,59,96,110` documents `run.py:task_to_pr`/`:prompt_to_fix`/`:review_and_fix` internals. | `README.md:473-484`, `:689-692`; `design.md` row `Z66`; `aidw/discovery.py:29-33`; `docs/faq/test-stage-and-tdd.md:153`; `docs/prompt-to-fix-stage-gating.md:8` |
| F9 | **Missing `Gate impact:` line (H10)** | The entry's `Notes:` has no "Gate impact (H10):" line, unlike every neighbour in this phase. It changes a drift-checked document (`docs/workflow-stages.md`, whose drift guard is described at `:669-687`), adds a force-include (`tests/test_packaging.py`), and moves `design.md` §3. `uv.lock` and the five gate commands are untouched, and no config key, `when=` token, prompt, agent id or CI gate moves. | entry `:231`; `docs/workflow-stages.md:669-687`; neighbours `:213` (C5.3), `:219` (C6.2), `:212`/`:211` region (C6.1) |
| F10 | **Doc/pin collision (mechanical)** | `design.md` §8.6 I1 says "a `--deny-gates approve-followups` still refuses the auto-approval because `deny` is checked before `skip` in §6", and `tests/test_design_doc.py` pins that literal phrase. After the legacy surface is retired, `--deny-gates` is either gone from `aidw run` or refused on every chain, so a §8.6 sentence about a *chain* invocation describes an invocation that no longer exists — while the underlying `gates.decide` precedence stays true for `aidw fix --deny-gates approve-followups`. Keeping the phrase and reading it as the gate-precedence statement is the cheap option and keeps the pin green; rewording to the config spelling (`gates: {approve-followups: deny}`) requires re-baselining the pin. | `design.md:1398-1400`; `tests/test_design_doc.py:619-631` (`assert "--deny-gates approve-followups" in block`) |
| F11 | **Trap — new repo-root file** | A new repo-root `chains.example.yaml` that ships in the wheel makes `design.md:129`'s "three repo-root sibling directories" false and needs a line in §3's tree, which `README`'s Layout section defers to; `tests/test_packaging.py:180-183`'s `BUILD_SCOPE` (the "a build rewrites nothing" snapshot) omits the file, so a build that rewrote it would go unobserved. | `design.md:129`, `:138`; `tests/test_readme_doc.py:292-300` (Layout defers to §3), `_LAYOUT_ENTRIES` at `:94-107`; `tests/test_packaging.py:180-183` |

## 3. Premises verified — what held, with evidence

These were checked against the tree and are **correct**; a later run need not redo them.

| # | Claim in the entry | Verdict | Evidence |
|---|---|---|---|
| P1 | `aidw/workflows/run.py` is the deletion target and exists now | verified | `wc -l aidw/workflows/run.py` → `469`; `aidw/workflows/` listing |
| P2 | The three historical chains are `task-to-pr`, `review-and-fix`, `prompt-to-fix` | verified | `aidw/cli.py:811` `LEGACY_CHAINS = ("task-to-pr", "prompt-to-fix", "review-and-fix")`; `aidw/workflows/run.py:3-9` |
| P3 | `task-to-pr` = `prompt` → `implement` | verified | `run.py:183-254`: `prompt_workflow.run(...)` then worktree + task-prompt discovery then `implement_workflow.run(task_prompt_path=…)` |
| P4 | `review-and-fix` = `review` → `fix` | verified | `run.py:256-315` |
| P5 | `prompt-to-fix` = `prompt` → `implement` → `review` → `approve-followups` → `fix` | verified | `run.py:317-462`; docstring `:6-9` |
| P6 | The auto-approval is `approve-followups` on `prompt-to-fix` **only** | verified | `run.py:15-18` ("the only chain that auto-approves a gate"); the skip is appended at `run.py:448-453`; no other function appends `GATE_FOLLOWUPS` |
| P7 | `review-and-fix` keeps the "human action" message and does not auto-approve | verified | `run.py:290-299` prints either the `--skip-gates` note or "human action: decide the published follow-up issues on GitHub…"; it never appends `approve-followups` |
| P8 | Both **fix-bearing** chains carry the I2 graceful end (`task-to-pr` carries none — it has no `fix`) | verified | `run.py:287-288` (`review_and_fix`), `run.py:438-439` (`prompt_to_fix`); `task_to_pr` at `:183-254` has neither call. "Both" is correct |
| P9 | `docs/workflow-stages.md` has a `## Chains (`aidw run`)` section | verified | `docs/workflow-stages.md:605`; body at `:607-614` |
| P10 | That section says chains are code, i.e. is the text the Done-when replaces | verified | `docs/workflow-stages.md:607` "Chains are code, not configuration (`aidw/workflows/run.py`)" |
| P11 | The Chains section is **not** currently drift-checked, so replacing it breaks no existing pin | verified | `tests/test_workflow_stages_doc.py` matches only `^### \`([A-Za-z0-9_-]+)\` — stage inventory$` (`:269`); `grep -c 'chains' tests/test_workflow_stages_doc.py` → 0 |
| P12 | Every state the example must reproduce is expressible with shipped tokens | verified | `docs/chain-contract.md:385-389`: `task_worktree`, `pr_worktree`, `control_worktree`, `task_prompt`, `review_followups`; precondition `on_unmet: end` at `:404-431` |
| P13 | `schema_version: 2` is the required version for a `chains:` file, so a standalone example file is a valid target config | verified | `docs/chain-contract.md:69-83`; `docs/target-repo-config.md:143`, `:151` |
| P14 | C3.1's validator can load the example in a test, so "must be valid config" is checkable | verified | `aidw/chain_registry.py:559-561` `load_chains(config, *, workflows)`; the pattern a test uses is `tests/test_chain_registry.py:232-243` (`_load` with the real five-module mapping) |
| P15 | A step can declare `gates:` policy but cannot smuggle `approve_all` into `args:`, so decision I1 survives the migration | verified | `docs/chain-contract.md:136`; `aidw/chain_registry.py:231` `GATE_PARAMETERS = {"approve_all", …}` |
| P16 | All earlier entries in `07 - Configurable chains.md` are ticked — no predecessor blocker | verified | `uv run aidw tasks --phase 07 --todo` lists only `C7.1` and `C7.2` |
| P17 | No task prompt and no implementation-results dir exist for this task, so a prompt is not stale | verified | `ls docs/task-prompts/ \| grep 07-C7` → nothing; `ls docs/implementation-results/ \| grep 07-C7` → nothing |
| P18 | `design.md` §8.6 is already the reduced pointer + I1/I2/H3.3, so citing `Design 8.6` is current, not stale | verified | `design.md:1380-1426`; `tests/test_design_doc.py:588-631` pins the shrink |
| P19 | `design.md` §8.6 mandates this task and names the example file | verified | `design.md:1423-1425`: "Until C7.1 deletes `aidw/workflows/run.py`, the three historical chains … remain the compatibility path; after it they exist only as entries in `chains.example.yaml` and in this repo's own config" |
| P20 | `Design 14` documents the post-C7.1 `aidw run` surface (`--list`, `<chain>`, `--set`, `--resume`, `--from <step-id>`) | verified | `design.md:2113-2114`; `:2130-2134` |
| P21 | The task edits no prompt and no agent config, so prompt-inventory and neutrality gates are untouched | verified | Deliverable `:229` names no `prompts/` or `agent-configs/` path |
| P22 | The example's clause "an absolute or `..` artifact is refused" is C5.2's, already shipped — the example needs no new schema | verified | `docs/chain-contract.md:186-254` (§3.3 `script`); `design.md` row `Z57` |

## 3b. Gates and conventions the implementation will hit (§6)

| Row | Applies? | Note |
|---|---|---|
| Five gates, exactly | **yes** | `AGENTS.md` "Gates — run exactly these"; no sixth gate is added by this change, so the "five gates green" clause stands as written |
| Stale lockfile is a build failure | no | no dependency is added; `uv.lock` stays untouched |
| Tests: no real Pi, `--dry-run` seam, `GIT_IDENTITY`, no `*-pytest-*` under `runs/` | **yes** | the new example-loader test is pure (`load_chains` on a `TargetConfig`), so it spends no Pi and no git |
| Gate impact (H10) | **yes, missing** | finding F9 |
| Drift-checked suites | **yes** | `tests/test_packaging.py` (F4), `tests/test_workflow_stages_doc.py` (new cases for the step/token tables), `tests/test_design_doc.py` (§8.6/§14 pins, F10), `tests/test_cli.py`, `tests/test_chain_contract.py`. `tests/test_prompt_classification.py` and both neutrality suites are **not** touched (no prompt edit); `tests/test_baseline_verbatim_golden.py` is not touched (no frozen-contract edit); `tests/test_target_repo_config_doc.py` and `tests/test_conventions_injection.py` are not touched (no config key, no artefact-list change) |
| Prompts/agent configs are the contract | no | no prompt or agent config edited |
| Two roots | no | no path resolution changes |
| Conventions channel (`aidw/conventions.md`) | no | the traceability artefact list does not change |
| Terminology | **yes** | the entry already uses the settled `step`/`chain`/`token`/`precondition`/`gate` vocabulary; the split must not introduce a synonym |
| Existing prompt | n/a | none exists (`P17`), so nothing to reuse or regenerate |
| Layering | **yes** | the example is copy-paste reference, not behaviour; `design.md` remains authoritative, `README.md` operator-facing |

## 4. What AIDW's own preflight said, and the environment

`uv run aidw prompt 07 C7 C7.1 --dry-run --no-fetch` — verbatim:

```text
[dry-run] a real run requires the base branch `main` (currently `07-C7.1-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C7.1`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
stage:  preflight [succeeded] (planned) model=deepseek/deepseek-v4-pro
[dry-run] the preflight writes no report; a real run refuses exit 2 when its verdict is `NEEDS A DECISION FIRST`.
branch-setup (planned): worktree add -b 07-C7.1 /Users/phil/software-projects/aidt-workspace/07-C7.1 main
task:   Delete the hardcoded chains and ship `chains.example.yaml`
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

Read as the three checks it is: no exit 4 (base branch and predecessors), no exit 3 (cited spec
sections), no exit 2 (config/agent/stage list). `aidw tasks --validate` printed nothing (no
format errors) and the parser guard reported `200 tasks, none collapsed`.

Environment, which decides whether a real run would refuse:

| Fact | Value |
|---|---|
| Branch | `07-C7.1-preflight`, clean tree (`git status --short` empty) |
| Base commit | `984b547` — identical to `main`'s head (`git worktree list`) |
| Base branch for a real run | `main` (the dry run says so; this is not a base branch) |
| Existing `07-C7.1` branch/worktree | none — no `07-C7.1` entry in `git worktree list`, so `branch-setup` would create one |
| Other task worktrees present | `07-C4.3`, `07-C5.1`, `07-C5.2`, `07-C5.3`, `07-C6.1`, `07-C6.2`, `07-C8.1`, `07-C8.2`, plus their `-preflight` twins, `main`, `spec-refactor`, and the bare repo |

A real `aidw prompt` would therefore refuse at exit 4 from *this* worktree (not on `main`) — that
is environment, not a task finding — and would start from `main`'s `984b547`.

## 5. Proposed entry replacement — a proposal, not an edit

The roadmap file is `I7`'s (a byte-exact single checkbox flip, Z13) and this preflight writes
nothing to it. What must happen first is a **split into one entry per deliverable class**, per
`prompts/task-prompt.md:56-59`. Proposed, in dependency order (each needs the entry shape the
author prompt requires; full `Deliverable:`/`Tests:`/`Notes:` are the roadmap owner's to draft):

**C7.1a. Ship `chains.example.yaml` and prove it loads** — retires nothing, deletes nothing.

```text
- [ ] **C7.1a. Ship `chains.example.yaml` as runnable config** (Design 8.6, Design 17)
  - Done when: `chains.example.yaml` at the repo root is a valid `schema_version: 2` target
    config whose `chains:` block declares `task-to-pr`, `review-and-fix` and `prompt-to-fix`,
    each reproducing the composition the code has today — `task-to-pr`: prompt → implement with
    `args: {task_prompt_path: task_prompt}`; `review-and-fix`: review → fix with the fix step
    declaring `requires: [review_followups]` and `on_unmet: end` and `gates: {approve-fix-pr: ask}`;
    `prompt-to-fix`: prompt → implement → review → fix with the same precondition and
    `gates: {approve-followups: approve}` and no `approve-fix-pr` policy — asserted by a test
    that loads the file through `aidw.chain_registry.load_chains` and compares each chain's
    ordered `[(step id, type, workflow)]`, its `requires`/`on_unmet` and its `gates` mapping to
    that table; the file ships in the wheel via a fourth `force-include` entry, and
    `tests/test_packaging.py` is re-baselined from "exactly three runtime asset dirs" to the
    four-entry set with the root-file exception stated; `design.md` §3's tree and its "three
    repo-root sibling directories" sentence are updated, and §17 gains the implementation row.
    Five gates green.
  - Deliverable: `chains.example.yaml` (new, repo root); `pyproject.toml`; `tests/test_packaging.py`;
    `design.md` §§3, 17; new `tests/test_chains_example.py`.
  - Tests: `tests/test_chains_example.py`, `tests/test_packaging.py`.
  - Notes: config alone cannot express `--yes`/`--deny-gates`/`--max-iterations`/`--parallel`/
    `--force-model`/`--allow-incomplete-prereqs` (all refused on a configured chain, and
    `approve_all` is refused as an `args:` key), so "reproduces their documented behaviour" is
    bounded to step order, gates and preconditions — the README rewrite is C7.1c's. Depends on
    C3.1, C4.2, C4.3, C5.1, C5.2, C5.3. Gate impact (H10): one force-include is added; no stage
    id, `when=` token, config key, prompt, agent id, checker or CI gate moves; `uv.lock` untouched.
```

**C7.1b. Delete `aidw/workflows/run.py` and the legacy chain surface** — the retirement only.

```text
- [ ] **C7.1b. Delete the hardcoded chains and the legacy chain surface** (Design 8.6, Design 14, Design 17)
  - Done when: `aidw/workflows/run.py` is deleted; `aidw/cli.py` declares no chain name
    (`LEGACY_CHAINS` gone, the three dispatch branches gone, the ten legacy-only options and the
    three `phase`/`epic`/`task` positionals gone with them) so `aidw run task-to-pr` is the same
    exit-2 "unknown chain" refusal as any other undeclared name; `aidw/workflows/chain.py` keeps
    no dead legacy surface (`LEGACY_FLAG_DEFAULTS`, `legacy_flag_refusal`,
    `legacy_resume_refusal` and the `legacy_flag`/`legacy_resume` `MESSAGES` rows are deleted,
    never left unreachable); `tests/test_run_workflow.py` is deleted and its surviving behaviour
    assertions are re-expressed against C7.1a's example through the engine; `docs/chain-contract.md`'s
    Status paragraph no longer calls the chains a compatibility path; `design.md` §3's tree no
    longer lists `run.py`. Five gates green.
  - Deliverable: delete `aidw/workflows/run.py`, `tests/test_run_workflow.py`; `aidw/cli.py`;
    `aidw/workflows/chain.py`; `aidw/discovery.py` (its docstring's "until 07-C7.1"); `design.md`
    §§3, 17; `docs/chain-contract.md` (Status); re-baselined `tests/test_cli.py`,
    `tests/test_chain_contract.py` (`REST_OF_THE_TABLE`), `tests/test_chain_workflow.py`,
    `tests/test_chain_resume.py`.
  - Tests: the five re-baselined files plus a new assertion that no module under `aidw/` names
    `task-to-pr`/`review-and-fix`/`prompt-to-fix`.
  - Notes: `--resume`/`--from`/`--set` on a now-unknown name must still be exit 2 with no chain
    record; keep §13's table test (`test_every_section_13_output_row_is_a_messages_row`) honest by
    removing the two names from `REST_OF_THE_TABLE` in the same change. Depends on C7.1a.
```

**C7.1c. Rewrite the `aidw run` documentation** — docs only.

```text
- [ ] **C7.1c. Make the chain documentation configuration-first** (Design 8.6, Design 14, Design 17)
  - Done when: `README.md`'s `aidw run` section is a configuration tutorial citing
    `chains.example.yaml`, with the legacy I2 example (`chain:  review published no follow-ups …`)
    replaced by the engine's `on_unmet: end` + `chain complete.` lines and the `--yes` guidance
    removed; the CLI usage block no longer declares the three legacy chains; `docs/workflow-stages.md`'s
    `## Chains (`aidw run`)` section is replaced by the step-type and token reference, and
    `Keeping this document true` names the new drift check; `docs/faq/test-stage-and-tdd.md` and
    `docs/prompt-to-fix-stage-gating.md` are corrected or marked historical. Five gates green.
  - Deliverable: `README.md`; `docs/workflow-stages.md`; `tests/test_workflow_stages_doc.py`;
    `docs/faq/test-stage-and-tdd.md`; `docs/prompt-to-fix-stage-gating.md`; `design.md` §17.
  - Notes: the drift check must read the two tables it publishes (one row per step type with its
    load-time seats, one row per token family with its §5.2 resolution rule) from a single source
    in `aidw/chain_registry.py` or `docs/chain-contract.md`, not a hand-kept copy. Depends on C7.1b.
```

If the owner prefers two entries rather than three, the natural fold is `C7.1c` into `C7.1b`
(docs about a deleted surface land with the deletion) — but that re-trips the ">2 doc/test
re-baselines" clause on the merged entry, so it is not recommended.

## 6. Proposed amendment text — offer, do not apply

**(a) `design.md` §3, line 129** — the sentence becomes false once the example ships:

```text
runtime is inside the installed package plus three repo-root sibling directories and one
repo-root example file that ship in the wheel; everything else is development-time.
```

**(b) `design.md` §3, line 138** — the workflows listing, after `run.py` is deleted:

```text
│   └── workflows/             # prompt.py, implement.py, review.py, fix.py, approve.py
```

**(c) `design.md` §3, the tree** — add one line beside `pyproject.toml`:

```text
├── chains.example.yaml        # the three historical chains as runnable config (copy-paste reference)
```

**(d) `design.md` §8.6, line 1423** — after C7.1 the compatibility clause is history; the two
sentences become:

```text
worktree lock, and a step's non-zero exit stops the chain and is returned unchanged (§14, and
`docs/chain-contract.md` §10). The three historical chains (`task-to-pr`, `review-and-fix`,
`prompt-to-fix`) exist only as entries in `chains.example.yaml` and in this repo's own config;
the toolkit ships no chain.
```

`tests/test_design_doc.py:588-606` must stay green through this: it asserts `followups_published`,
`chain complete.`, "runs `prompt` then `implement`" and the legacy usage line are **absent** from
the §8.6 block, all of which the replacement satisfies. It does **not** pin "Until C7.1", so the
edit is free.

**(e) `design.md` §8.6, I1 (F10)** — no change required if the clause is read as the
gate-precedence statement. If the owner prefers the config spelling, the replacement sentence is
"a step's `gates: {approve-followups: deny}` still refuses the auto-approval because `deny` is
checked before `skip` in §6" — and `tests/test_design_doc.py:626` must be re-baselined in the same
commit. Not recommended for C7.1: it buys no capability.

**(f) `docs/chain-contract.md:3-6`** — the Status paragraph, after C7.1:

```text
**Status:** design of record for phase 07 (`docs/tasks/07 - Configurable chains.md`). The layer
this document specifies is built by tasks C2.1–C7.1 of that phase and shipped; the three
historical chains (`task-to-pr`, `review-and-fix`, `prompt-to-fix`) exist only as entries in
`chains.example.yaml` and are evidence for nothing stated here.
```

**(g) `docs/chain-contract.md` §13** — the prose line "The rest of the table — the `--resume`/`--from`
refusals, the legacy-chain refusals and the two `script` launch failures — is the same shape"
loses "the legacy-chain refusals" when the two rows go, and
`tests/test_chain_contract.py:747-757`'s `REST_OF_THE_TABLE` loses `legacy_flag`/`legacy_resume`
in the same change.

**(h) `design.md` §17** — one implementation row per split entry, each claiming the **next free
`Z`** at the time it lands (never a number hardcoded here; the roadmap's own precedent is
`test_s1_2_design_sections_and_next_free_decision_row_are_recorded`). The row for `C7.1b` must
record the two things the spec leaves to the implementer: that the legacy refusals are **deleted**
rather than left unreachable, and that `--deny-gates approve-followups` in §8.6 is read as the
gate-precedence statement rather than a chain invocation.

## 7. What the prompt must carry

Traps, prompt-fixed decisions and non-goals discovered by this pass, phrased for pasting into a
task prompt's own sections:

- **The `--yes` gap is real and must not be papered over.** Config cannot express
  `approve_all` (`docs/chain-contract.md:136`, `aidw/chain_registry.py:231`) and every other
  legacy flag is refused on a configured chain (`aidw/workflows/chain.py:240-251`). The example
  reproduces *step order, gates and preconditions*, nothing else. The README rewrite drops the
  `--yes` guidance rather than inventing a config equivalent.
- **"Reproduces their documented behaviour" is enumerated, never asserted in prose.** The test
  table is `chain → ordered [(step id, type, workflow)] + requires/on_unmet + gates`; anything
  not in that table is not claimed.
- **The packaging test currently asserts the opposite of the requirement.**
  `tests/test_packaging.py:278-289` requires `force-include == RUNTIME_ASSET_DIRS` ("Exactly
  three — nothing else is bundled"). Re-baseline the constant *and* that comment together; do not
  add the key and hope the test tolerates it.
- **A repo-root file is a layout change, not just a build change.** `design.md:129`, the §3 tree,
  and `tests/test_packaging.py:180-183`'s `BUILD_SCOPE` all need the new file named or the
  documentation asserts a tree the repository no longer has.
- **Never leave the legacy refusals unreachable.** `LEGACY_FLAG_DEFAULTS`, `legacy_flag_refusal`,
  `legacy_resume_refusal` and the `legacy_flag`/`legacy_resume` `MESSAGES` rows must be deleted
  with the surface they guard (the C5.2 precedent: "delete it with the temporary surface rather
  than leaving dead code"), and `tests/test_chain_contract.py`'s `REST_OF_THE_TABLE` moves with
  them.
- **`chain complete.` after the graceful end is C6.2's pinned bytes** (`Z66`/`Z67`); the README's
  new I2 example shows `on_unmet: end` + `chain complete.`, never a chain-specific sentence.
- **Do not touch `docs/prompt-to-fix-stage-gating.md`'s reasoning, only its pointers**, unless
  the split makes it a C7.1c deliverable — it is linked from `FAQ.md` but no gate reads it.
- **Non-goal:** no config key, schema node, stage id, `when=` token, prompt, agent config, gate
  command or CI gate moves; `uv.lock` is untouched; `docs/aidw/config.yaml` and `aidw.config.yaml`
  are C7.2's, not this task's.

## 8. What I did not check

- No real Pi invocation, no `aidw run`/`implement`/`review` run — only `aidw prompt --dry-run
  --no-fetch`, `aidw tasks`, and the parser guard.
- I did not run the full suite or `uv run --frozen pytest`; each finding above cites a static
  `path:line` rather than an observed failure. The F4 collision is deduced from the assertion
  text, not from a red test.
- I did not run `uv sync --frozen`, `uv run aidw doctor`, `aidw agents validate --strict` or
  `aidw prompts check` — no finding in this pass depends on their outcome.
- No live GitHub read, no `gh` call, no network: `--no-fetch` was kept deliberately, so the
  freshness of `origin/main` is unverified (it is not a questioned premise here).
- I did not verify what the shipped `P0 preflight` stage (`prompts/preflight.md`,
  `aidw/workflows/preflight.py`, Z61) would do with this entry: it is a Pi-driven stage whose
  verdict is a model output, and this pass is the human-run variant (it writes `preflight.md`,
  Z61's shipped stage writes `preflight-report.md`). Whether the shipped stage would reach the
  same BLOCKED judgement is unverified.
- I did not evaluate whether splitting C7.1 unbalances the phase (C7.2's "the three from the
  example" reference survives any split; nothing else in the phase refers to C7.1 by letter).
- I did not check deployed or released behaviour of any published wheel, and I did not build a
  wheel.

## Decision

**Owner-settled 2026-12-05.** The owner's answer to §5 was *"make the necessary changes to the
roadmap"*: take the proposed split, apply it, commit and open a PR. The verdict above is
unchanged and still describes the tree this pass judged (the **pre-split** entry); the split is
what clears it.

**Chosen: A — three entries, one deliverable class each.** Applied on branch
`07-C7.1-preflight` in `docs/tasks/07 - Configurable chains.md`:

| Change | Detail |
|---|---|
| the entry | `C7.1` (was `:227-231`) replaced by `C7.1a` (`:233`), `C7.1b` (`:239`), `C7.1c` (`:245`) |
| the epic intro | "Until C7.1 lands, `run.py` and the new engine coexist" → "Until **C7.1b** lands…", plus one paragraph recording why the class was split (the sizing rule C8.2 wrote into the author prompt) |
| `C7.2` | its `Notes` `Depends on C2.1 and C7.1` → `Depends on C2.1 and C7.1a (the example whose three chains it copies); C7.1b is what removes the legacy path this task replaces` |
| `C7.1a` | the example config, an enumerated composition table asserted through `load_chains`, the fourth `force-include` + re-baselined `tests/test_packaging.py`, `design.md` §§3/17 |
| `C7.1b` | the retirement: `run.py`, the `cli.py` legacy dispatch and options, the `chain.py` legacy refusals and their two `MESSAGES` rows, `tests/test_run_workflow.py`, and the documents that describe only the deleted code |
| `C7.1c` | the documentation rewrite: the README tutorial and I2 example, the `docs/workflow-stages.md` step/token reference, the new drift check |

**Rejected.** *Two entries* (`C7.1c` folded into `C7.1b`) — it re-trips the ">2 doc/test
re-baselines" clause on the merged entry, which is the exact failure the split exists to remove.
*No split, with the report carried as notes* — Z61 says such an entry "never rides a `READY`
preflight note", and `prompts/task-prompt.md:31` makes "the entry bundles more than one
deliverable class" a `blocked:` reason, so a live `aidw prompt` would stop at the author stage
regardless.

**The sizing count this split rests on** (recorded because the author stage re-applies the rule):
deleting an assertion that exercises *only* the surface being retired is part of the retirement,
not a "re-baseline beside its behaviour change" — otherwise no retirement could ever be authored
as one prompt. `C7.1b` is therefore one class: seven such cases are **deleted**, exactly **two**
pins are re-baselined (`tests/test_chain_contract.py`'s `REST_OF_THE_TABLE`,
`tests/test_chain_resume.py`'s surface-introspection list), and every document it touches
describes only the deleted code. Each of the three entries carries that classification in its own
`Notes:` so the judgement is legible where it is made.

**Not applied, and deliberately so** — the roadmap was the only file the owner licensed:

- the §6 amendments. `design.md` §3's tree and `:129` (F11) and §8.6's compatibility clause
  (`:1423`, F6) are `C7.1a`'s and `C7.1b`'s deliverables now; `docs/chain-contract.md:3-6` (F7),
  the README/FAQ/legacy-doc corrections (F8) and `tests/test_packaging.py`'s "exactly three"
  invariant (F4) are named in the entries that need them. §8.6 I1's `--deny-gates` sentence (F10)
  is **not** amended: the recommendation is to keep it as the `gates.decide` precedence statement
  and leave `tests/test_design_doc.py`'s pin green.
- **Bare `C7.1` outside the roadmap now means `C7.1b`.** These still say "C7.1" and are not this
  pass's to edit: `design.md:1423`, `design.md`'s `Z66` row ("is 07-C7.1's to rewrite" — a
  resolved-decisions row is history and is never rewritten; `C7.1b`'s own §17 row records the
  effect), `docs/chain-contract.md:5`, `aidw/cli.py:808`, `aidw/discovery.py:29-33`,
  `docs/faq/test-stage-and-tdd.md:153`, and the comments at `tests/test_chain_resume.py:1165`,
  `:1182` and `tests/test_cli.py:211`, `:993`. Every one of those files is already in `C7.1b`'s
  `Deliverable:` or its re-baseline list, so the reference is corrected where it is touched
  rather than in a separate sweep.

**Verification run for this edit** (all from this worktree, no Pi invoked):

| Command | Result |
|---|---|
| `uv run aidw tasks --validate` | no output, exit 0 |
| the E0.7 parser guard | `202 tasks, none collapsed` (was 200: `C7.1` → 3 entries) |
| `uv run aidw tasks --phase 07` | `C7.1a`, `C7.1b`, `C7.1c`, `C7.2` unticked, in that file order |
| `uv run aidw tasks --show "07 C7 C7.1a\|C7.1b\|C7.1c"` | all three resolve at `:233`, `:239`, `:245`; `Specs:` parse as `Design 8.6`, `Design 14`, `Design 17` (+ the contract sections for `C7.1a`) |
| `uv run aidw prompt 07 C7 C7.1a --dry-run --no-fetch` | `no incomplete predecessors`, `no cited-spec-section problems for C7.1a`, branch `07-C7.1a` |
| `uv run aidw prompt 07 C7 C7.1b --dry-run --no-fetch` | `incomplete predecessors for C7.1b: C7.1a` — the ordering the split intends (a real run refuses exit 4 until `C7.1a` is ticked) |
| `uv run --frozen pytest tests/test_roadmap.py tests/test_prompt_resolution.py -q -n0` | 35 passed |
| `uv run --frozen pytest tests/test_roadmap_format.py tests/test_roadmap_tick.py tests/test_plan_stages.py tests/test_stage_registry.py tests/test_extraction_doc.py -q -n0` | 251 passed |

The full five gates were **not** run by this pass: this branch changes one roadmap document and
one report, and CI runs `uv sync --frozen`, `pytest` and `aidw doctor` on the PR.
