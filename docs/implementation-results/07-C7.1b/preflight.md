# Preflight — 07-C7.1b

- Verdict: NEEDS A DECISION FIRST
- Phase: 07
- Task: C7.1b
- Date: 2026-12-05T08:39:08Z
- Branch: 07-C7.1b-preflight
- Base commit: 9bb02da
- Focus: —
- Supersedes: —
- Decision: Q1 → A (an assertion about the retired surface is part of the retirement; the rule's wording now states the count) and Q2 → B (`docs/faq/gates.md` is C7.1c's) — owner-settled 2026-12-05, applied on this branch; the verdict clears to **READY** once C7.1b is authored from the amended entry (§Decision).

## 1. Verdict — NEEDS A DECISION FIRST, on the sizing rule rather than on the retirement

Every factual claim the entry makes about the tree is true: `aidw/workflows/run.py` exists (469
lines) and is the deletion target; `LEGACY_CHAINS` (`aidw/cli.py:816`), the three dispatch
branches (`:1200`, `:1221`, `:1245`), the ten legacy-only options and the three
`phase`/`epic`/`task` positionals are all exactly as the entry describes; `chain.py`'s
`LEGACY_FLAG_DEFAULTS`/`legacy_flag_refusal`/`legacy_resume_refusal` and their two `MESSAGES`
rows are real and `_format_flags` has exactly those two callers, so all four go dead together;
`REST_OF_THE_TABLE` really does contain `legacy_flag`/`legacy_resume`; the chain contract's
Status and §13 prose really do name the retired surface; `design.md` §3's tree really does list
`run.py`; the FAQ line and the `prompt-to-fix` document really are as described; §17's next free
row is `Z70` and the entry wisely does not hardcode it. AIDW's own preflight is clean (§4).

What is not settled is the entry's own sizing classification — `Tests:`, `Notes:`. The entry
claims "seven cases … are deleted … and only two pins are re-baselined"; the tree holds **ten
test functions (eleven parametrised cases) that must be deleted and six further re-baselines**,
and the rule the author stage applies (`prompts/task-prompt.md:56-59`) says an entry with "more
than two doc/schema/test re-baselines beside its behaviour change … is never authored as one
prompt". The boundary between "part of the retirement" and "a re-baseline beside it" is stated
nowhere a stage reads — only in `docs/implementation-results/07-C7.1/preflight.md:378-380`, an
implementation-results file no stage consults. That is the decision this report asks for (§10
question 1), plus one scoping question about `docs/faq/gates.md` (question 2).

## 2. Findings

| # | Class | Finding | Evidence |
|---|---|---|---|
| F1 | **Owner decision** — sizing rule (Z61) vs this entry's shape | The `Tests:` bullet's arithmetic is false against the tree and the rule it satisfies is undetermined for a retirement. Entry: "the seven cases that exercise the retired surface are deleted with it and only two pins are re-baselined". Tree: 10 test functions must be deleted (11 parametrised cases, enumerated in §3 P-e below) and 6 more must be re-baselined (4 test functions plus `REST_OF_THE_TABLE` and the §17 phrase list). The rule's letter ("an entry that bundles a temporary-surface retirement, **or** more than two doc/schema/test re-baselines") blocks *any* retirement, including this one; the reading the C7.1 split used ("deleting an assertion that exercises only the retired surface is part of the retirement") is recorded only in a preflight report. | entry `docs/tasks/07 - Configurable chains.md:242` and `:243`; `prompts/task-prompt.md:56-59`, `:31`; `docs/implementation-results/07-C7.1/preflight.md:376-381` |
| F2 | **Missing deliverable** | `aidw/workflows/review.py` names `prompt-to-fix` twice, in docstrings, so the new `aidw/` name sweep fails until they change — but `review.py` is not in the `Deliverable:`. | `aidw/workflows/review.py:19` ("so ``aidw run prompt-to-fix`` can end the chain"), `:369` ("``aidw run prompt-to-fix`` right after its ``implement`` stage"); entry `:241` |
| F3 | **Missing deliverable + stale spec** | Two more places in the chain contract describe only the retired surface: §10's exit-2 row ends "or either flag on a legacy chain, which has no chain record", and §11's third bullet is Z69's *legacy precedence* paragraph. The `Done when:` names only the Status paragraph and §13's prose, and the `Deliverable:` says "`docs/chain-contract.md` (Status, §13 prose)". | `docs/chain-contract.md:552`, `:571-580`; entry `:240`, `:241` |
| F4 | **Missing deliverable + pin trap** | `design.md` §8.6's closing paragraph still says "Until C7.1 deletes `aidw/workflows/run.py`, the three historical chains … remain the compatibility path", and C7.1 no longer exists as a task. The `Done when:` names only §3's tree and §17. The trap: the same paragraph carries the two phrases `tests/test_design_doc.py` pins (`"chain holds no"`, `"worktree lock"`), and the entry asserts that file is unchanged — so the paragraph must be edited, not deleted, and the phrases kept. | `design.md:1424-1428`; `tests/test_design_doc.py:606-607`; entry `:240`, `:242` |
| F5 | **Premise narrow / dead code** | The entry plans a docstring-only edit to `aidw/discovery.py` ("stops promising that `run.py` still holds the four helpers it rehomed"). One of those four — `resolved_task_prompt` — has **no caller other than `run.py`**, so deleting `run.py` leaves it dead, which the entry's own Notes rule forbids ("Delete with the surface, never leave dead code"). The Done-when also names only the module docstring, while three further `run.py` mentions survive. | `aidw/discovery.py:107-120` (`resolved_task_prompt`), callers: only `aidw/workflows/run.py:232`, `:379`; other mentions `aidw/discovery.py:93`, `:112`; entry `:240`, `:243` |
| F6 | **Untestable as worded** | "`aidw run --help` advertises only `--list`/`--json`/`--set`/`--resume`/`--from`/`--dry-run`" cannot hold literally: `--help` is always an option, and every subcommand's help appends the `Global options` epilog (`--repo`, `--verbose`, `--retry-transient`, `--progress`). Observed in this run's `uv run aidw run --help`. The claim needs a scope (the command's own Options block). | `aidw/cli.py:150`, `:331-338` (`_command` → `render_global_options()`); observed output quoted in §4 |
| F7 | **Stale text with no owner** | `docs/faq/gates.md` §1.6 presents `aidw run prompt-to-fix --pr 42` as live, plus "`aidw run prompt-to-fix` auto-approves exactly one gate … `--deny-gates approve-followups` still refuses it". After this task that is an unknown chain with two options that no longer exist. It is in no entry's `Deliverable:` — C7.1c owns the README and `docs/workflow-stages.md` only. | `docs/faq/gates.md:136-139`; `docs/tasks/07 - Configurable chains.md:248-249` (C7.1c) |
| F8 | **Stale pointers the sweep cannot catch** | Four more `run.py` references survive silently because the new assertion only sweeps the three chain *names*: `aidw/workflows/fix.py:46`, `:518` (`run.py:find_pr_number`), `aidw/workflows/chain.py:43` ("``run.py``'s same four helpers move there for C7.1"), `aidw/cli.py:369` ("``run.py`` and the workflows receive the typed objects"), `aidw/cli.py:806-808` ("ships until C7.1 deletes ``aidw/workflows/run.py``"). | as cited |
| F9 | **Forward-looking (C7.1c's debt, recorded here)** | `docs/workflow-stages.md` names the legacy chains in three places *outside* the `## Chains (aidw run)` section C7.1c replaces: `:355` ("which is how `aidw run prompt-to-fix` tells published from approved"), `:540` ("`aidw run prompt-to-fix` …"), `:613-614` (the chain table). Gates stay green either way; C7.1c's `Done when:` does not name them. | `docs/workflow-stages.md:355`, `:540`, `:613-614`; entry `:245` |
| F10 | **Tooling divergence (not a task finding)** | Two planning-preflight artefacts now exist with different names. The shipped stage writes `preflight-report.md` and says "never `preflight.md`"; `.pi/prompts/task-preflight.md` (this run) writes `preflight.md`. Nothing in AIDW reads this file, so a live `aidw prompt` run re-authors its own `preflight-report.md` from scratch and the notes below must reach it through the entry or the task prompt. | `prompts/preflight.md:14-18`; `aidw/workflows/prompt.py:1067-1073` (`PREFLIGHT_REPORT_NAME`); `prompts/task-prompt.md:46`; `.pi/prompts/task-preflight.md:36`, `:316` |

## 3. Premises verified — what held, with evidence

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| P1 | `aidw/workflows/run.py` exists and is the deletion target | verified | `wc -l aidw/workflows/run.py` → `469` |
| P2 | `aidw/cli.py` imports it | verified | `aidw/cli.py:88` `from aidw.workflows import run as run_workflow`; no other importer (`grep -rn "workflows import run\|workflows\.run" aidw/ tests/` → this line plus `tests/test_run_workflow.py`) |
| P3 | `LEGACY_CHAINS` exists and names the three | verified | `aidw/cli.py:816` `LEGACY_CHAINS: tuple[str, ...] = ("task-to-pr", "prompt-to-fix", "review-and-fix")` |
| P4 | Exactly three dispatch branches | verified | `aidw/cli.py:1200`, `:1221`, `:1245` |
| P5 | Exactly three legacy positionals | verified | `aidw/cli.py:1032`, `:1033`, `:1034` |
| P6 | Exactly ten legacy-only options, and `--dry-run` is not one of them | verified | `aidw/cli.py:1035` `--pr`, `:1038` `--yes`, `:1039` `--skip-gates`, `:1042` `--deny-gates`, `:1043` `--gate-default`, `:1044` `--strict`, `:1046` `--parallel`, `:1047` `--force-model`, `:1052` `--max-iterations`, `:1053` `--allow-incomplete-prereqs` — ten; `:1045` is `--dry-run`, which stays |
| P7 | `chain.py`'s legacy surface is exactly the four symbols named, plus two `MESSAGES` rows | verified | `LEGACY_FLAG_DEFAULTS` `aidw/workflows/chain.py:240`; `_format_flags` `:283`; `legacy_flag_refusal` `:729`; `legacy_resume_refusal` `:902`; rows `legacy_flag` `:202`, `legacy_resume` `:226` |
| P8 | `_format_flags` has no caller once the two refusals go | verified | `grep -n "_format_flags" aidw/workflows/chain.py` → `:283` (def), `:749`, `:917` — only the two refusals |
| P9 | `tests/test_run_workflow.py` exists and is the whole legacy behavioural suite | verified | `wc -l` → `840`; `grep -c "^def test_"` → `26`; no test outside it imports `aidw.workflows.run` |
| P10 | `REST_OF_THE_TABLE` is closed and contains exactly the two retired rows | verified | `tests/test_chain_contract.py:747-757` → `{legacy_flag, legacy_resume, resume_mismatch, resume_no_record, script_cwd, script_launch, unknown_from_step}`; the arithmetic at `:824-826` (`matched` = 14 enumerated, rest = the set) still closes after losing two rows from both sides |
| P11 | `test_chain_resume.py` pins `legacy_resume_refusal` in its §17 phrase list | verified | `tests/test_chain_resume.py:1440` test, phrase list `:1467` |
| P12 | The chain contract's Status calls the chains a compatibility path, and §13's prose names the legacy refusals | verified | `docs/chain-contract.md:3-6` ("until C7.1 deletes `aidw/workflows/run.py`, the three historical chains … remain the compatibility path"); `:629` ("the `--resume`/`--from` refusals, the legacy-chain refusals and the two `script` launch failures") |
| P13 | `design.md` §3's workflows listing names `run.py` | verified | `design.md:138` `│   └── workflows/  # prompt.py, implement.py, review.py, fix.py, approve.py, run.py` |
| P14 | `Design 14` and `Design 8.6` exist, and §14 already carries the config-first `aidw run` surface, so it does not move | verified | `design.md:2093` (§14), `:2111-2114` (`aidw run --list [--json] | <chain> [--set k=v ...] [--resume] [--from <step-id>] [--dry-run]`), `:1383` (§8.6); `tests/test_design_doc.py:651-661` pins that surface |
| P15 | §17's next free row is `Z70`, and the entry does not hardcode it | verified | 69 rows `Z1…Z69` in §17 (`awk` over `## 17.`…`## 18.`); entry says only "§17 gains the implementation row" (`:240`) |
| P16 | `aidw/discovery.py` promises the four helpers are still in `run.py` | verified | `aidw/discovery.py:29-33` ("`aidw/workflows/run.py`'s four inline helpers (…) are rehomed here so that 07-C7.1 deletes one copy …; `run.py` itself stays byte-identical until then") |
| P17 | The FAQ line exists as described | verified | `docs/faq/test-stage-and-tdd.md:153` "`aidw/workflows/run.py` is deleted only in C7.1." |
| P18 | `docs/prompt-to-fix-stage-gating.md`'s `run.py` content is exactly the four pointers, and `FAQ.md` is its only link | verified | `:8` (`aidw/workflows/run.py`), `:59` (`run.py:task_to_pr` / `prompt_to_fix`), `:96` (`run.py:prompt_to_fix`), `:110` (`run.py:review_and_fix`); `grep -rn "prompt-to-fix-stage-gating"` → `FAQ.md:61` only |
| P19 | `tests/test_design_doc.py` pins the §8.6 I1 `--deny-gates` phrase, so keeping it is what keeps that pin green | verified | `tests/test_design_doc.py:623` `assert "--deny-gates approve-followups" in block`; `design.md:1398-1400` |
| P20 | Every predecessor is ticked and AIDW's own preflight is clean | verified | `uv run aidw tasks --phase 07` shows `C7.1a` `[x]`; dry-run quoted in §4 |
| P21 | No prompt and no implementation-results folder exist for this task yet, so nothing here is stale | verified | `ls docs/task-prompts/ \| grep 07-C7` → only `07-C7.1a-prompt.md`; `ls -d docs/implementation-results/07-C7*` → `07-C7.1`, `07-C7.1a` |
| P22 | Z69's *outcome* survives the retirement even though its mechanism does not: a target that declares `task-to-pr` runs it through the engine, so that test needs no change | verified | `tests/test_cli.py:1030-1063` uses only `run <chain> --set … --dry-run`; after `LEGACY_CHAINS` goes there is no legacy branch to shadow and the same argv reaches `aidw/cli.py:1290-1307` |
| P23 | A precedent exists for the new sweep, and its shape already answers the "which files under `aidw/`?" question | verified | `tests/test_chains_example.py:272-281` — `(toolkit_root()/"aidw").rglob("*.py")`, so `__pycache__` (`.pyc` copies of the names), `aidw/conventions.md` and the `aidw/aidw` shim are out of scope by construction; `tests/test_specs.py:127-129` uses the same shape |

### P-e — the enumerated test surface (replaces "seven cases … two pins")

| File:line | Test | Disposition | Why |
|---|---|---|---|
| `tests/test_cli.py:189` | `test_run_chain_requires_arguments` | **delete** | invokes `run task-to-pr`, expects `"requires"` (`:190-192`); after the change the name is an unknown chain |
| `tests/test_cli.py:195` | `test_run_chain_prompt_to_fix_requires_arguments` | **delete** | asserts `"prompt-to-fix requires"` (`:197`) |
| `tests/test_cli.py:201` | `test_run_chain_rejects_unknown_name` | **re-baseline** | keeps the unknown-chain assertions (`:211-215`), drops `assert "prompt-to-fix" in result.stderr` (`:216`) — the clause comes from `aidw/cli.py:865` |
| `tests/test_cli.py:235` | `test_run_chain_accepts_allow_incomplete_prereqs` | **delete** | asserts the flag is in `run --help` (`:242`) |
| `tests/test_cli.py:1007` | `test_legacy_chains_keep_their_positional_form_and_take_no_set` | **delete** | whole body (`:1008-1027`) is the legacy dispatch |
| `tests/test_cli.py:1030` | `test_a_declared_chain_shadows_the_same_named_legacy_dispatch` | **unchanged** | P22; only its docstring's premise dies |
| `tests/test_cli.py:1066` | `test_a_declared_legacy_name_refuses_the_positional_form` | **delete** | asserts `"configured chain"`/`"never positionally"` (`:1073-1075`), the message at `aidw/cli.py:1262-1265` that becomes unreachable |
| `tests/test_cli.py:1078` | `test_a_declared_legacy_name_refuses_the_legacy_flags` | **delete** | asserts a `legacy_flag_refusal` message for `--pr` (`:1101-1104`); Click now refuses `--pr` as an unknown option |
| `tests/test_cli.py:1111` | `test_a_broken_config_refuses_a_legacy_name_too` | **re-baseline** | drop the three positionals from argv (`:1117`), keep `chains.broken`/`nonsense` (`:1119-1121`) |
| `tests/test_cli.py:1127` | `test_run_help_advertises_the_list_and_set_forms` | **re-baseline** | drop the `for legacy in (...)` loop (`:1134-1135`), keep `--list`/`--json`/`--set` (`:1132-1133`); this is the home for F6's scoped "only" assertion |
| `tests/test_chain_workflow.py:951` | `test_legacy_flags_are_refused_on_a_configured_chain` | **delete** | calls `chain.legacy_flag_refusal`/`LEGACY_FLAG_DEFAULTS` (`:960-975`) |
| `tests/test_chain_workflow.py:979` | `test_the_legacy_flag_table_is_the_surface_a_configured_chain_cannot_use` | **delete** | asserts the ten flags (`:981-996`) |
| `tests/test_chain_resume.py:1176` (2 params, `:1174`) | `test_a_legacy_chain_refuses_resume_and_from_at_exit_2` | **delete** (2 cases) | invokes `run task-to-pr --resume/--from 07 C6 C6.1` (`:1185-1188`) |
| `tests/test_chain_resume.py:1199` | `test_the_legacy_resume_refusal_is_silent_when_neither_flag_is_given` | **delete** | calls `chain.legacy_resume_refusal` (`:1201-1207`) |
| `tests/test_chain_resume.py:1440` | `test_the_section_17_row_records_the_resume_choices` | **re-baseline** | phrase list `:1467` drops `legacy_resume_refusal` |
| `tests/test_chain_contract.py:491` | `test_exit_code_row_6_the_chain_layer_refuses_at_exit_2_before_any_record` | **re-baseline** | deletes the legacy assertions `:521-547`, keeps the unknown-name/`--from`/`--resume` rows (`:496-519`) |
| `tests/test_chain_contract.py:747` | `REST_OF_THE_TABLE` | **re-baseline** | loses `legacy_flag`/`legacy_resume` (P10) |

Totals: **10 test functions deleted (11 parametrised cases), 4 test functions and 2 module-level pins
re-baselined, 1 test untouched**, plus deleting `tests/test_run_workflow.py` (840 lines, 26 tests)
and adding the `aidw/` name sweep and one unknown-chain case per retired name in
`tests/test_cli.py`. No test outside these four files changes.

## 4. What AIDW's own preflight said

```text
$ uv run aidw prompt 07 C7 C7.1b --dry-run --no-fetch
[dry-run] a real run requires the base branch `main` (currently `07-C7.1b-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C7.1b`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
stage:  preflight [succeeded] (planned) model=deepseek/deepseek-v4-pro
[dry-run] the preflight writes no report; a real run refuses exit 2 when its verdict is `NEEDS A DECISION FIRST`.
branch-setup (planned): worktree add -b 07-C7.1b /Users/phil/software-projects/aidt-workspace/07-C7.1b main
task:   Delete the hardcoded chains and the legacy chain surface
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

Exit 0. None of the three refusal classes fires: not a predecessor/base refusal (4), not a
cited-spec refusal (3), not a config/agent/stage-list refusal (2). The cited sections
(`Design 8.6`, `Design 14`, `Design 17`) resolve and are non-empty. `--no-fetch` was kept: the
freshness of `origin/main` is not a questioned premise here.

`uv run aidw tasks --validate` → no output, exit 0. The parser guard →

```text
202 tasks, none collapsed
```

**Environment.** Branch `07-C7.1b-preflight` (a preflight worktree, not a base branch), tree
clean (`git status --short` printed nothing). No `07-C7.1b` worktree or branch exists yet, so the
planned run's `worktree add -b 07-C7.1b … main` creates one. A **real** run therefore refuses
today at exit 4 on the base branch alone — expected, not a task finding; the pass belongs on a
base branch (or the owner runs `aidw prompt` from `main` once the tree is merged).

## 5. Proposed entry replacement (proposal only — not applied)

The roadmap is `I7`'s file and its postcondition is a byte-exact single checkbox flip (Z13). The
route is `aidw run`'s `update-roadmap` stage, or the owner's own edit.

**(a) `Tests:` (`docs/tasks/07 - Configurable chains.md:242`) — replace the count with the
enumeration.** Replace the clause "the four re-baselined suites — the seven cases that exercise
the retired surface are deleted with it and only two pins are re-baselined, `tests/test_chain_contract.py`'s
closed `REST_OF_THE_TABLE` (losing `legacy_flag` and `legacy_resume`, while the enumerated §13 rows
are untouched) and `tests/test_chain_resume.py`'s surface-introspection list" with:

> Deleting `tests/test_run_workflow.py` and, in the four affected suites, exactly these:
> **deleted** — `tests/test_cli.py`'s `test_run_chain_requires_arguments`,
> `test_run_chain_prompt_to_fix_requires_arguments`, `test_run_chain_accepts_allow_incomplete_prereqs`,
> `test_legacy_chains_keep_their_positional_form_and_take_no_set`,
> `test_a_declared_legacy_name_refuses_the_positional_form`,
> `test_a_declared_legacy_name_refuses_the_legacy_flags`; `tests/test_chain_workflow.py`'s
> `test_legacy_flags_are_refused_on_a_configured_chain`,
> `test_the_legacy_flag_table_is_the_surface_a_configured_chain_cannot_use`;
> `tests/test_chain_resume.py`'s two-parametrised
> `test_a_legacy_chain_refuses_resume_and_from_at_exit_2` and
> `test_the_legacy_resume_refusal_is_silent_when_neither_flag_is_given`;
> **re-baselined** — `tests/test_cli.py`'s `test_run_chain_rejects_unknown_name`,
> `test_a_broken_config_refuses_a_legacy_name_too`, `test_run_help_advertises_the_list_and_set_forms`;
> `tests/test_chain_contract.py`'s `test_exit_code_row_6_the_chain_layer_refuses_at_exit_2_before_any_record`
> and its closed `REST_OF_THE_TABLE` (losing `legacy_flag` and `legacy_resume`, while the enumerated
> §13 rows are untouched); `tests/test_chain_resume.py`'s `test_the_section_17_row_records_the_resume_choices`
> phrase list; **unchanged** — `tests/test_cli.py`'s
> `test_a_declared_chain_shadows_the_same_named_legacy_dispatch`, because Z69's outcome survives a
> legacy dispatch having ever existed.

**(b) `Done when:` (`:240`) — add four clauses it does not have.** After the existing
"`aidw/discovery.py`'s docstring stops promising that `run.py` still holds the four helpers it
rehomed" insert:

> its `resolved_task_prompt` helper is deleted with the surface that was its only caller rather than
> left dead, and the module's remaining `run.py` mentions (`:93`, `:112`) are rewritten; the chain
> contract's §10 row 2 stops naming the legacy-chain refusals and §11's third bullet stops describing
> the declared-chain-wins precedence, which no longer has anything to win against; `design.md` §8.6's
> closing paragraph stops promising that `run.py` is deleted by `C7.1` while keeping the two phrases
> `tests/test_design_doc.py` pins; `aidw/workflows/review.py` no longer names a chain

and reword the `--help` clause to

> `aidw run --help`'s own Options block advertises only `--list`/`--json`/`--set`/`--resume`/`--from`/`--dry-run` (`--help` itself and the `Global options` epilog every subcommand carries are not part of that block)

**(c) `Deliverable:` (`:241`)** — add `aidw/workflows/review.py`; change
"`docs/chain-contract.md` (Status, §13 prose)" to "`docs/chain-contract.md` (Status, §10 row 2, §11,
§13 prose)"; change "`design.md` §§3, 17" to "`design.md` §§3, 8.6, 17".

**(d) `Notes:` (`:243`)** — replace the sizing sentence "every test change here is the deletion of
an assertion about the deleted surface plus the two pins that name the retired rows" with the
classification the owner rules on in §10 question 1, naming the ten deletions and six re-baselines
explicitly, so the author stage does not have to re-derive it.

## 6. Proposed amendment text (offer only — not applied)

**(a) `docs/chain-contract.md:3-6` — Status.** Replace with:

```markdown
**Status:** design of record for phase 07 (`docs/tasks/07 - Configurable chains.md`). The layer
this document specifies is built by tasks C2.1–C7.1b of that phase and shipped; the three
historical chains (`task-to-pr`, `review-and-fix`, `prompt-to-fix`) exist only as entries in
`chains.example.yaml` and in this repo's own config, and are evidence for nothing stated here.
```

**(b) `docs/chain-contract.md:552` — §10 row 2.** Delete the trailing clause
", or either flag on a legacy chain, which has no chain record" (leaving the `--resume`
mismatch as the only pre-record exception).

**(c) `docs/chain-contract.md:571-580` — §11's third bullet.** Replace with:

```markdown
- `<chain>` is a declared chain name and the only positional argument accepted; `--set` is the
  only input channel (§4.1), and `--pr`/`--yes`/`--skip-gates`/`--deny-gates`/`--gate-default`/
  `--strict`/`--parallel`/`--force-model`/`--max-iterations`/`--allow-incomplete-prereqs` are not
  options of `aidw run` at all, so passing one is the CLI's own exit-2 usage error before any
  chain is loaded. A broken or mis-versioned `chains:` block refuses at exit 2 (§10's row 2)
  rather than falling back to anything.
```

**(d) `docs/chain-contract.md:629` — §13's closing prose.** Delete
"the legacy-chain refusals and" so the sentence reads "…— the `--resume`/`--from` refusals and the
two `script` launch failures — is the same shape…".

**(e) `design.md:1424-1428` — §8.6's closing paragraph.** Replace the final sentence with text
that keeps the two pinned phrases verbatim:

```markdown
Nothing about stages moves: the stage registry, `workflows.<name>.stages`, the five workflow
signatures and every gate stay as they are. The chain layer only orders whole runs, so each
step keeps its own preflight, gates, state, resumability and worktree lock, the chain holds no
worktree lock, and a step's non-zero exit stops the chain and is returned unchanged (§14, and
`docs/chain-contract.md` §10). No chain ships with AIDT: the three historical compositions exist
only as entries in `chains.example.yaml` and in this repo's own config.
```

**(f) `design.md:138` — §3's tree.** `│   └── workflows/  # prompt.py, implement.py, review.py,
fix.py, approve.py, run.py` → drop `run.py` from the list.

**(g) `design.md` §17 — a new row `Z70`** (next free, verified Z1–Z69 present) for this task's
implementation row, and — if the owner settles §10 question 1 in favour of a rule rather than a
precedent — one more row recording that C7.1b's test edits are all assertions about the retired
surface. `tests/test_design_doc.py` pins rows **by task id, never by `Z` number**, so a `Z70`-first
or `Z71`-first assignment both work; do not renumber.

## 7. What the prompt must carry

- **The retirement is total, so the sweep is over `*.py` under `aidw/` only** —
  `tests/test_chains_example.py:272-281` is the shape to copy (`(toolkit_root()/"aidw").rglob("*.py")`).
  Do not sweep `__pycache__` (stale `.pyc` copies of the names), `aidw/conventions.md` or the
  `aidw/aidw` shim. `aidw/workflows/review.py:19,369` and `aidw/cli.py` are the only remaining
  offenders once `run.py` goes; the test names in `tests/` may keep the three names.
- **`--help` claims are scoped to the Options block.** `--help` and the `Global options` epilog
  (`aidw/cli.py:150`, `:331-338`) are always there; assert the *chain* options, not the whole page.
- **`resolved_task_prompt` is dead, not merely undocumented.** Its only callers are
  `aidw/workflows/run.py:232`/`:379`. The entry's own rule ("delete with the surface, never leave
  dead code") says delete it; then the module docstring's "four helpers" becomes three and
  `:93`/`:112` stop attributing the rule to `run.py`.
- **`design.md` §8.6 is edited, never deleted.** `tests/test_design_doc.py:606-607` pins
  `"chain holds no"` and `"worktree lock"` inside the paragraph that carries the stale
  `C7.1`/`run.py` sentence, and `:602-605` asserts the *old* hardcoded-chain prose stays absent.
- **Leave the I1 `--deny-gates approve-followups` sentence alone** — `tests/test_design_doc.py:623`
  pins it, and `aidw fix --deny-gates approve-followups` still refuses. The `Notes:` already say so.
- **Keep every `MESSAGES` row that survives; the two that go are `legacy_flag` and
  `legacy_resume`.** §13's table arithmetic (`tests/test_chain_contract.py:824-826`) counts
  fourteen enumerated rows plus a closed rest — do not renumber or reword the other fourteen.
- **Non-goals:** do not touch `prompts/`, `agent-configs/`, `agents/`, `aidw/conventions.md`,
  `aidw/target_config.py`, `docs/schema/`, `docs/target-repo-config.md`, `docs/workflow-stages.md`
  (C7.1c's), the README (C7.1c's), `aidw.config.yaml` (C7.2's), `docs/tasks/*.md` (I7's), or
  `uv.lock`. No prompt edit means `tests/test_prompt_classification.py`,
  `tests/test_prompt_neutrality.py` and `tests/test_agent_guidance_neutrality.py` stay untouched.
- **Gates:** the five in `AGENTS.md`, recorded through the run (`aidw gate run suite -- uv run
  --frozen pytest`), plus `uv sync --frozen` because no dependency moves — a stale `uv.lock` would
  be a build failure, so the lockfile must simply stay unchanged, not be re-synced.
- **Do not create a `preflight-report.md`** for this task merely because a shipped stage looks for
  one — that artefact is `P0`'s own write during a real `aidw prompt` run (F10).

## 8. What I did not check

- **No real Pi invocation, no workflow run**: only `uv run aidw prompt … --dry-run --no-fetch`.
  The `preflight`/`task-prompt`/`task-review` stages above are the plan's own `(planned)` lines.
- **No suite run**: no `uv run --frozen pytest`, no `aidw gate run`, no `aidw doctor`, no
  `aidw agents validate --strict`, no `aidw prompts check`. No finding needed them; the claims
  about gates are from `AGENTS.md` and file contents, not from executing them.
- **No live GitHub read**: nothing here depends on `gh`, `origin/main`'s freshness, or a PR state.
- **Deployed behaviour not checked**: nothing in this task runs a chain end to end; the post-change
  `aidw run --help` and the unknown-chain message are derived from the code paths
  (`aidw/cli.py:1262-1265`, `:1290-1307`, `:865`), not observed.
- **Not judged**: whether the *other* Phase 07 entries (`C7.1c`, `C7.2`) carry their own stale
  text — F9 records one that C7.1c's `Done when:` does not name, but their entries were not
  preflighted here.
- **Focus**: none given, so nothing was skipped by exclusion; the code-premise pass was run over
  every claim the entry's text and Done-when make, not `--deep` beyond that.

## Decision

Owner-settled **2026-12-05**, in this run, on the report above. Both answered recommendations
were accepted and applied on branch `07-C7.1b-preflight` (one commit, not pushed to `main`, not
merged).

### Q1 — how Z61's sizing rule counts C7.1b's test edits → **A**

Chosen: **A** — every test change that exists only because the legacy surface is retired is part
of the retirement, so **10 deleted test functions (11 parametrised cases) plus 6 re-baselines of
assertions about surviving behaviour is still one deliverable class**, and the rule's wording was
amended so its letter matches that practice. Rejected: **B** (only whole-test deletions count,
re-baselines trip the limit) — it would split an entry whose halves cannot be sequenced, because
the six re-baselined tests assert behaviour only reachable while the surface still exists, so no
ordering satisfies both halves. Texts applied:

- `prompts/task-prompt.md`'s sizing bullet — now "an entry that bundles a temporary-surface
  retirement **with** more than two doc/schema/test re-baselines beside its behaviour change",
  plus the counting rule both ways ("deleting, or re-baselining, an assertion **about the surface
  being retired** is part of the retirement and never counts toward the limit … while a change to
  a test, table, drift guard or document that describes **surviving** behaviour is a re-baseline
  and does count") and "Enumeration beats a count".
- `design.md` §17 — new row **`Z70`** (next free; `Z1–Z69` were present) recording the boundary,
  the finding that the old letter refused every retirement, the six re-baselines by name, and the
  rationale. Rows are pinned by task id, so nothing was renumbered.
- `docs/tasks/07 - Configurable chains.md` C7.1b — `Tests:` carries the enumerated
  delete/re-baseline/unchanged list instead of "seven cases … two pins"; `Notes:` states the same
  classification; `Done when:` gains `aidw/workflows/review.py`, the `aidw/`-sweep scope, the
  contract's §10/§11 passages, `design.md` §8.6, `resolved_task_prompt`'s deletion and the scoped
  `--help` wording; `Deliverable:` gains `aidw/workflows/review.py`, `docs/chain-contract.md`
  (Status, §10 row 2, §11, §13) and `design.md` §8.6.

### Q2 — which entry owns `docs/faq/gates.md`'s example → **B**

Chosen: **B** — `docs/faq/gates.md` is **C7.1c**'s, because C7.1c already rewrites the same I1
guidance in the README tutorial and one home keeps two spellings from drifting. Rejected: **A**
(C7.1b takes it) — it would add a third document to an entry whose sizing was the subject of Q1,
and its `Notes:` claim every document it touches "describes only the deleted code". Texts applied:
C7.1c's `Done when:` now requires §1.6's `aidw run prompt-to-fix --pr 42` line and the
"auto-approves exactly one gate" sentence to be replaced by a declared chain and its `gates:`
policy (no `--pr`, no `--deny-gates`), and `docs/workflow-stages.md`'s two surviving
`aidw run prompt-to-fix` mentions outside the replaced section; its `Deliverable:` gains
`docs/faq/gates.md`; its `Notes:` records why the file rides there.

### What was deliberately not applied, and why

The report's §6 also proposed contract and design edits that describe the **post-retirement**
state — `docs/chain-contract.md` §10 row 2, §11's third bullet, §13's prose, the Status
replacement that says the chains "exist only as entries in `chains.example.yaml`", and
`design.md` §3's tree dropping `run.py`. Applying them today would make the design of record
assert a tree that does not exist yet (`aidw run task-to-pr` still dispatches to `run.py`), so
they stay C7.1b's deliverables — now named in its `Done when:` and `Deliverable:` — and only the
two corrections that are true **now** were made: the contract Status' dead task id
(`C7.1` → `C7.1b`, `docs/chain-contract.md:4-5`) and `design.md` §8.6's same clause
(`:1426-1427`).

### What clears the verdict

Merge this amendment and author C7.1b from the amended entry; the entry is then **READY** — no
Blocker remains (predecessor ticked, citations resolve, AIDW's own preflight clean at §4).
`uv run aidw tasks --validate` exits 0 and the parser guard reports `202 tasks, none collapsed`
after the edits; a real `aidw prompt 07 C7 C7.1b` run still refuses at exit 4 until the control
tree is on the base branch, which is environment, not the entry.
