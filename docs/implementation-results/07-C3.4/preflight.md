# Preflight — 07-C3.4

- Verdict: NEEDS A DECISION FIRST
- Phase: 07
- Task: C3.4
- Date: 2026-12-03T22:11:24Z
- Branch: 07-C3.4-preflight
- Base commit: 9e8ae9b
- Focus: —
- Supersedes: — (first preflight for this entry)
- Decision: A — `allow_unattended_gates` is a **top-level**, `schema_version: 2`-gated key landed by 07-C3.4 (owner, 2026-12-03); applied to `docs/chain-contract.md` §7.3 and `design.md` §17 Z47 in `dbc3ebc`, and to the roadmap entry in `08306f5` at the owner's instruction. The entry now **matches** Z47: verdict cleared to READY WITH NOTES (the remaining notes are prompt content, not entry defects).

## 1. Verdict and why

**NEEDS A DECISION FIRST.** Every premise the entry makes about the *code it builds on* holds,
and AIDW's own preflight is clean — the entry is legible, its predecessors are ticked, and the
validator/doctor seams it names all exist and behave as claimed (`aidw/chain_registry.py:464`,
`aidw/doctor.py:1014-1036`, `aidw/chain_wiring.py:9`). The obstacle is a single factual claim in
the Done-when: a chain that approves a protected gate produces a WARN "with
`allow_unattended_gates: true` named as the way to accept it". **That config key does not exist.**
It is absent from `TOP_LEVEL_KEYS` (`aidw/target_config.py:127-144`), from
`docs/schema/aidw-config.schema.json`, and from `docs/target-repo-config.md` — the document
`docs/chain-contract.md:312-325` §7.3 explicitly says owns "the flag's position in the config tree
and its entry in the field inventory" — and the loader refuses it verbatim
(`error: config.yaml: unknown key 'allow_unattended_gates'`, run below). No phase-07 entry owns
landing it: C3.4's Deliverable (roadmap line 146) and C5.3's (line 196) both name only
`doctor.py`/`chain_registry.py`/`workflows/chain.py`/`docs/chain-contract.md`. C3.4 is the first
task that surfaces the key to an operator, so it is the task that has to know where the key lives
before it can phrase a truthful warning — and 08-MR6.1 (`docs/tasks/08 - Merge readiness.md:233`)
already assumes the key is writable.

## 2. Findings

| # | Class | Finding | Evidence | Severity |
|---|---|---|---|---|
| F1 | **Owner decision** (spec silence + no owner) | `allow_unattended_gates` is named as a live config lever by `docs/chain-contract.md` §7.3 and `design.md` §8.6 I1, but exists in no code, schema or document, and no roadmap task lands it. C3.4's WARN would therefore advise a line the toolkit rejects; C5.3's load-time refusal and 08-MR6.1 both depend on the same missing key. | `docs/chain-contract.md:312-325`: "unless the config sets `allow_unattended_gates: true` … The flag's position in the config tree and its entry in the field inventory are `docs/target-repo-config.md`'s". `grep -n allow_unattended_gates docs/target-repo-config.md` → no match. `aidw/target_config.py:127-144` (`TOP_LEVEL_KEYS` has `schema_version`, `requires_toolkit`, `max_revisions`, `gates_heading`, `repo`, `paths`, `workflows`, `github`, `chains` — nothing else). Verified refusal: `load_target_config` on a `schema_version: 2` file with `allow_unattended_gates: true` → `error: config.yaml: unknown key 'allow_unattended_gates'`. Deliverables: roadmap lines 146 and 196. `design.md:1319` (I1) promises "an explicit, reviewable config line". | Blocker for the WARN's remedy; Owner decision |
| F2 | **Stale/incomplete citation** | The entry cites `Design 6` and `Design 17` but not `docs/chain-contract.md` §7.3, which is the rule the Done-when actually restates; and `Design 6` is the wrong source for "the gate set" — §6's table has **five** rows (`confirm-review-publish` included, "Not used by default"), while the chain layer addresses exactly four, and the fifth is **refused** by the validator. | `docs/tasks/07 - Configurable chains.md:144` (Specs `Design 17, Design 6`). `design.md:469-505` (the gate table, five rows). `aidw/chain_registry.py:156-162` (`GATE_NAMES`, four). Verified: `gates: {confirm-review-publish: approve}` → `error: chains.c.steps[0].gates: unknown gate \`confirm-review-publish\` … the four workflow gates are …`. `docs/chain-contract.md:312` `### 7.3 The protected-gate rule` exists, so the added citation resolves. | Note (mechanical fix) |
| F3 | **Missing "Gate impact:" line** (H10) | Neither the entry's Notes nor any Done-when names one, but the task changes `aidw doctor`'s output — one of the five gate commands — by adding a check line and moving its WARN/FAIL accounting. | `design.md:2239` (H10: name a "Gate impact:" line "whenever a task touches a checker, status vocabulary or CI gate"). Phase 07's precedent: roadmap lines 130 and 136 carry explicit `Gate impact (H10)` text; C3.4 does not. `aidw/doctor.py:1014-1036` (`run_doctor` prints every check and the `N checks: … failed, … warning(s)` summary). | Note (mechanical fix) |
| F4 | **Prompt-fixed decision** (trap, not a defect) | "one WARN naming the chain and the gate" does not fix the *rendering shape*: doctor's WARN is per-check, checks must have unique names, and a chain may approve two protected gates. The implementation must pick one `chains` check with one line per (chain, gate) pair, or one check per pair, and must fix the status precedence when errors and warnings coexist. | `aidw/doctor.py:98` (`_SYMBOL` keyed by status), `:1029-1036` (failures/warnings counted per check, exit 1 only on FAIL). `tests/test_doctor.py:92-96` (`_named` asserts exactly one check per name). Rendering seam exists: `aidw/config.py:59-68` (`Issue` with `ERROR`/`WARNING`, `str` → `"{level}: {source}: {message}"`) and `:447` (`format_issues`). | Carry into the prompt |
| F5 | Premise that held, stated because it is *half*-shipped | The Done-when's second clause ("reports an empty or absent `chains:` as a normal state (not a warning)") is **already implemented by C3.1** — doctor needs to preserve it, not build it. | `aidw/chain_registry.py:487-493`: `declared is None` → `return {}, issues` with the comment "(C3.4's contract). There is nothing to validate." Verified: `load_chains(SimpleNamespace(chains=None), …)` → `chains=[] issues=0`. | Not a finding — pin it in a test |

## 3. Premises verified

| Claim (task text / Done-when / Notes) | Result | Evidence |
|---|---|---|
| Predecessors are ticked (depends on C3.1; C3.2, C3.3 also precede it) | verified | `uv run aidw tasks --phase 07` → `[x] C3.1`, `[x] C3.2`, `[x] C3.3`; roadmap lines 126, 133, 139; `docs/implementation-results/07-C3.1|C3.2|C3.3` all exist |
| "the C3.1 validator" exists and is callable with an injected workflow mapping | verified | `aidw/chain_registry.py:464-470` `load_chains(config, *, workflows)`; adapter protocol `_HasChains` at `:310-320` (`chains: Any`) |
| Doctor can load the target's `TargetConfig` without changing `load_and_resolve`'s signature | verified | `aidw/target_config.py:602` (`TargetConfig.chains` carried verbatim), `:1818` (`load_and_resolve` returns `ResolvedConfig`, not the declared config). Four existing doctor checks already re-load the config this way: `aidw/doctor.py:548`, `:656`, `:726`, `:768` (`load_target_config(resolve_config_path(root).path)`, functions `_check_architecture_trigger` 521, `_check_path_scope_write_target` 631, `_check_gates_heading` 697, `_check_specs_dir` 750) |
| Doctor's exit contract: 0 for warnings, non-zero for errors | verified | `aidw/doctor.py:1030-1036`: exits 1 only when `failures`; `warnings` never move the exit code |
| A multiline detail is the established rendering for N findings | verified | `aidw/doctor.py:453-455` (`Check("target config", FAIL, f"{source}\n{format_issues(...)}")`); `_check_specs_dir` 750-820 as the one-WARN-per-state precedent |
| The `workflows=` mapping doctor needs already exists and doctor is its intended consumer | verified | `aidw/chain_wiring.py:1-20` ("every consumer (`aidw/cli.py` now; `aidw/doctor.py` and the C4.2 engine later) imports it instead of rebuilding it"); `WORKFLOWS` keys `('prompt','implement','review','fix','approve')` |
| Importing `chain_wiring` from `doctor` creates no cycle | verified | `grep -rn "from aidw.doctor\|import doctor" aidw/` → only `aidw/cli.py:44`; `import aidw.doctor; import aidw.chain_wiring` succeeds. `aidw/doctor.py` currently imports **no** workflow module |
| A protected-gate approval is reachable at C3.4, i.e. the WARN can fire (C5.3's refusal does not exist yet) | verified | verified load of `gates: {approve-implementation-pr: approve}` → `chains=['c'] issues=0`; `aidw/chain_registry.py:906-935` `_parse_gates` docstring: "`gates:` names only the four workflow gates (§7.2); **values are C5.3's**" |
| `gates:` *values* are unvalidated (so the predicate must match the literal `approve`) | verified | verified load of `gates: {approve-implementation-pr: bogus}` → accepted, 0 issues |
| The gate set is the four constants, not design §6's five-row table | verified | `aidw/chain_registry.py:156-162`; pin test `tests/test_chain_registry.py:1010` (`test_the_four_gate_names_are_pinned_against_the_workflows_own_constants`); `confirm-review-publish` refused (F2) |
| Dotted paths are already the `Issue.source`, so "reports each violation … with its dotted path" needs no new plumbing | verified | `aidw/chain_registry.py:464-493` + `aidw/config.py:64-68`; e.g. the live issue text `error: chains.c.steps[0].gates: unknown gate …` |
| The C2.2 doctor fixture (`chains:` with `steps: []`) will not have to be re-baselined by this task | verified | `tests/test_doctor.py:1275-1288` writes `chains:\n  task-to-pr:\n    steps: []` and asserts green; verified `load_chains({"task-to-pr": {"steps": []}})` → 1 chain, 0 issues (also `steps` absent → 0 issues) |
| This repository's own `aidw doctor` will stay green with the new check (no `aidw.config.yaml`) | verified | no `aidw.config.yaml` at the root (C2.1/C7.2); `load_chains` on an absent block → `{}`, 0 issues, so the check must render OK/absent here |
| Doctor tests can build the fixture cheaply | verified | `tests/test_doctor.py:166` `_write_target_config`, `:181` `_make_plain_clone`, `fake_external_clis` fixture used by every target-side check test |
| Code-built stand-in works for `load_chains` in tests | verified | `tests/test_chain_registry.py:210-215` `_load` passes `TargetConfig(schema_version=2, chains=chains)` |
| No prompt has been authored yet | verified | `ls docs/task-prompts/ \| grep 07-C3` → `07-C3.1`, `07-C3.2`, `07-C3.3` only; no `07-C3.4-prompt.md` |
| §17 already records the rule this task implements (no new row required) | verified | `design.md:2297` row **Z34**: "one shared predicate serves the loader's refusal and the doctor's warning so they cannot drift". Highest existing row is Z46 (`design.md:2309`), so the next free number is **Z47** |
| The five gates are exactly the five commands and this task adds none | verified | `AGENTS.md` "Gates — run exactly these, and only these"; no entry in C3.4's scope adds a gate command, prompt, agent id or CI job |

## 4. What AIDW's own preflight said

```text
$ uv run aidw prompt 07 C3 C3.4 --dry-run --no-fetch
[dry-run] a real run requires the base branch `main` (currently `07-C3.4-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C3.4`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
branch-setup (planned): worktree add -b 07-C3.4 /Users/phil/software-projects/aidt-workspace/07-C3.4 main
task:   Validate chains in `aidw doctor` and warn on unattended gates
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

Exit code 0 — no predecessor refusal (4), no cited-spec refusal (3), no config/agent/stage
refusal (2). The roadmap parser guard also passes:

```text
$ uv run python -c '... load_tasks ... assert "." in x.task ...'
198 tasks, none collapsed
```

`uv run aidw tasks --validate` printed no format errors; `uv run aidw tasks --show "07 C3 C3.4"`
resolves the entry to `07 - Configurable chains.md:144` with `[ ]` and `Specs: Design 17, Design 6`.

### Environment (decides whether a real run refuses)

| Fact | Value | Consequence |
|---|---|---|
| `git status --short` | empty (clean) | a real run's clean-tree requirement is satisfied |
| `git branch --show-current` | `07-C3.4-preflight` | **not the base branch** — a real `aidw prompt 07 C3 C3.4` run from here would refuse at exit 4; run it from `main` |
| `git rev-parse --short HEAD` | `9e8ae9b` | same commit as `main` |
| `git worktree list` | `bare.git` (bare), `07-C3.3` @ `8ec7410`, `07-C3.4-preflight` @ `9e8ae9b`, `main` @ `9e8ae9b` | no pre-existing `07-C3.4` branch or worktree, so the real run will create one (`worktree add -b 07-C3.4 … main`), exactly as the dry run planned |

## 5. Entry replacement — APPLIED in `08306f5` (owner's instruction)

The roadmap is `update-roadmap`'s file (`I7`; design §17 Z13; `aidw/conventions.md`) and its
postcondition is a byte-exact single checkbox flip, which is why this pass never applied an entry
edit itself. The owner then instructed the edit directly, on `07-C3.4-preflight` only (never
`main`). It is a **five-line change to one entry** — no neighbouring entry, no reflow — and the
checkbox is still `[ ]`.

| Line | Correction |
|---|---|
| 144 headline | `(Design 6, Design 17, docs/chain-contract.md §7.3)` — F2. This is the **doc-ref channel** (`docs/roadmap-format.md` §8), not the parser's `Specs:` field: `CITATION_RE` collects only `Design N` (`aidw/roadmap.py:45`), so `aidw tasks --show` still prints `Specs: Design 17, Design 6` — exactly as C3.2's `docs/chain-contract.md §4.2` citation behaves. The prompt preflight now also resolves §7.3 (output below). |
| 145 Done-when | the flag is "the repo-wide `allow_unattended_gates: true` … (the key this task adds beside `chains:`, `schema_version: 2`-gated per design §17 Z47)" — F1 applied. |
| 146 Deliverable | gains `aidw/target_config.py` (`TOP_LEVEL_KEYS`), `docs/schema/aidw-config.schema.json`, `docs/target-repo-config.md` — **F6**, the correction the decision created: without it the prompt author plans a doctor check whose WARN names a key no loader accepts. |
| 147 Tests | gains `tests/test_target_config.py` (the v2 gate on the key, mirroring C2.2's `chains:` cases) and `tests/test_target_repo_config_doc.py` (the inventory/`EXPECTED_DEFAULTS` re-baseline). |
| 148 Notes | appends the `Gate impact (H10)` line naming all three drift-checked homes — F3. |

Verified after the edit: `uv run aidw tasks --validate` exit 0; parser guard `198 tasks, none
collapsed`; `uv run aidw prompt 07 C3 C3.4 --dry-run --no-fetch` reports no cited-spec-section
problems, so §7.3 now resolves; `tests/test_roadmap.py`, `test_roadmap_format.py`,
`test_roadmap_validate.py`, `test_roadmap_tick.py` → exit 0.

## 6. Amendment text — status of each part

**(a) `docs/chain-contract.md` §7.3, second paragraph** — **APPLIED** in `dbc3ebc`. The text
that was replaced, and the replacement that landed:

> The flag's position in the config tree and its entry in the field inventory are
> `docs/target-repo-config.md`'s; the predicate itself is one function shared by the loader and
> `aidw doctor`, so the warning and the refusal cannot drift.

→

> The flag is the **top-level** key `allow_unattended_gates: true`, beside `chains:` and
> repo-wide rather than per chain or per step, and like `chains:` it requires
> `schema_version: 2`. `aidw/target_config.py`'s `TOP_LEVEL_KEYS` carries the key,
> `docs/target-repo-config.md`'s field inventory carries its row, and
> `docs/schema/aidw-config.schema.json` carries its node. The predicate itself is one function
> shared by the loader and `aidw doctor`, so the warning and the refusal cannot drift.

**(b) `docs/target-repo-config.md`, `### Top level` table** — **NOT APPLIED, and not applicable
without the code**: this is the one row whose only home is a drift-checked set. The exact row to
add, shaped like the `chains` row (the drift test reads it as a 3-cell row: type, default,
effect):

```
| `allow_unattended_gates` | boolean | unset | Licenses a chain step to auto-approve the three **protected** gates (`approve-implementation-pr`, `approve-fix-pr`, `approve-task-prompt`), which are otherwise refused at load (07-C5.3, `docs/chain-contract.md` §7.3); `approve-followups` never needs it. **Requires `schema_version: 2`**, like `chains:`. `aidw doctor` warns, naming the chain and the gate, whenever a chain approves a protected gate — the warning is the accepted cost of the lever, not a fault. |
```

It is **07-C3.4's** to land, together with `"allow_unattended_gates": "unset"` in
`tests/test_target_repo_config_doc.py`'s `EXPECTED_DEFAULTS`, the key in
`aidw/target_config.py`'s `TOP_LEVEL_KEYS` and the schema's top-level `properties` — the drift test
pins all four lists together
(`tests/test_target_repo_config_doc.py:477-489`: "Every accepted key is documented, and no
rejected one is documented as a field" / `set(EXPECTED_DEFAULTS) == DOCUMENTED_KEYS`).

**(c) `design.md` §17** — **APPLIED** in `dbc3ebc` as the new row **Z47** (the next free number;
Z46 was the highest, verified), naming this task, `docs/chain-contract.md` §7.3 and
`docs/target-repo-config.md`, with `tests/test_target_repo_config_doc.py::test_field_inventory_documents_exactly_the_loader_keys`
as its evidence. **Z34 is untouched** — rows are appended, never folded into, renumbered or reused
(`aidw/conventions.md`), and `tests/test_design_doc.py` pins rows by task id, never by `Z` number.

**(d) `design.md` §6** — no change proposed. §6 is the gate inventory; the protected-gate rule
correctly lives in §8.6 I1, §17 Z34 and contract §7.3. The only trap §6 creates is F2's fifth
row, which is a prompt-level caution, not a doc defect.

## 7. What the prompt must carry

Paste-ready, as traps / prompt-fixed decisions / non-goals:

1. **Do not invent the flag's home.** `allow_unattended_gates` is a *string the WARN names* in
   this task. Unless the owner's decision says it lands here, do not add the key to
   `TOP_LEVEL_KEYS`, the JSON schema or `docs/target-repo-config.md`: `aidw/target_config.py`
   fails closed on unknown top-level keys (`:226`), and the drift test pins the doc's inventory
   to exactly the loader's keys, so a half-landed key breaks two suites. If it does land here,
   all four places move in one PR (findings F1, §6(a)/(b)).
2. **The gate set is `chain_registry.GATE_NAMES`' four**, never design §6's five-row table:
   `confirm-review-publish` is refused by the validator before this check ever sees it
   (`aidw/chain_registry.py:156-162`, verified).
3. **`gates:` values are unvalidated until C5.3.** Match the literal `"approve"`; `ask` and
   `deny` never warn, and a bogus value is not this task's to refuse (verified:
   `{approve-implementation-pr: bogus}` loads clean).
4. **Do not build the "absent `chains:`" half** — C3.1 already returns `{}` with zero issues for
   an absent or bare block (`aidw/chain_registry.py:487-493`). Doctor must render it OK and a
   test must pin "not a warning".
5. **Load the config the way doctor already does** — `load_target_config(resolve_config_path(root).path)`
   then `load_chains(declared, workflows=WORKFLOWS)` from `aidw.chain_wiring`, the idiom of
   `_check_architecture_trigger`/`_check_gates_heading`/`_check_specs_dir`
   (`aidw/doctor.py:548/726/768`). Do **not** widen `load_and_resolve`'s return type (not a
   deliverable) and do **not** copy `cli._configured_chains`' exit-2 ladder into doctor.
6. **Rendering decision to fix explicitly** (F4): one check named `chains`; status `FAIL` if any
   `ERROR` issue else `WARN` if any protected-gate approval else `OK`; detail lines rendered
   through `Issue.level/source/message` so each line carries its dotted path (the
   `_check_target_config` FYI at `aidw/doctor.py:453-455` is the precedent). Point out that
   `tests/test_doctor.py:92`'s `_named` requires unique check names, so a per-(chain, gate)
   check would need unique names.
7. **Do not "fix" `tests/test_doctor.py:1275`.** Its `chains: {task-to-pr: {steps: []}}` fixture
   loads clean (verified), so the C2.2 green-doc test stays green; a `steps: []` chain is legal.
8. **Place the check after the bare-repo early return** — `collect_checks` returns before the
   target-side checks on a bare repo / missing repo (`aidw/doctor.py:975-1010`), and a bare
   directory has no `aidw/` to read.
9. **This repo has no `aidw.config.yaml`** until C7.2, so `uv run aidw doctor` (gate 3) must stay
   green here with `chains:` absent.
10. **Non-goals**: no runtime refusal (that is C5.3's, and it consumes the same predicate); no
    chain execution; no new `when=` token, stage id, prompt, agent id or CI gate; no new §17 row
    unless the flag's position is being recorded there; do not tick the checkbox and do not edit
    `docs/tasks/*.md`.

## 8. What I did not check

- **No gate run.** I did not run `uv sync --frozen`, `uv run --frozen pytest`, `uv run aidw doctor`,
  `uv run aidw agents validate --strict` or `uv run aidw prompts check` — none was needed to settle
  a finding, and this pass does not buy gates. The `uv run aidw prompt … --dry-run` invocation
  created the `.venv` it needed (it was absent); that is a build artefact, not run state.
- **No real Pi invocation** and no workflow beyond `--dry-run --no-fetch`; `--no-fetch` means
  `origin/main` freshness was not verified (it was not a questioned premise).
- **C5.3's behaviour** is unimplemented, so "the loader refuses unless the flag is set" is a
  roadmap claim, not something I could observe.
- **Phase 08's MR6.1** dependence (`docs/tasks/08 - Merge readiness.md:233` writes
  `allow_unattended_gates: true` into a repo config) was noted from the roadmap text only; I did
  not preflight phase 08.
- **No live GitHub read**; no `gh` command ran.
- **The WARN's exact wording** is deliberately not fixed here — it is prompt freedom, subject to
  the two constraints in F4 (names the chain, the gate, and the flag).
- The `07-C3.3` worktree at `8ec7410` was recorded as environment only; I did not inspect it.

## 9. Decision (owner, 2026-12-03)

**Question put:** where does `allow_unattended_gates` live, and which task lands it? (Finding F1.)

**Answered: option A** — the lever is the **top-level** key `allow_unattended_gates: true`,
declared beside `chains:` and repo-wide rather than per chain or per step, and like `chains:` it
requires `schema_version: 2`; 07-C3.4 lands it together with the doctor check. Options B (leave
the key to C5.3 and let C3.4's WARN say so) and C (a per-chain or in-`chains:` position) were
rejected: B leaves C3.4 emitting advice the loader contradicts and moves the same four files to
C5.3 anyway; C needs a reserved pseudo-key inside a name-keyed mapping, a mechanism no settled
document describes.

**What was applied** — the amendment texts of §6, on the current branch `07-C3.4-preflight`,
committed as **`dbc3ebc`**, pushed to `origin/07-C3.4-preflight` and opened as **PR #214** against
`main` (never to `main` directly, never force-pushed, not merged — merging is the delivery
pipeline's job, `AGENTS.md`):

| File | Change |
|---|---|
| `docs/chain-contract.md` | §7.3 now states the flag's position (top-level, beside `chains:`, repo-wide, `schema_version: 2`) and that its three homes — `TOP_LEVEL_KEYS`, the schema's top-level `properties`, the `docs/target-repo-config.md` inventory row with `EXPECTED_DEFAULTS` — move as one change, instead of deferring the position to a document that never carried it. |
| `design.md` §17 | New row **Z47** (the next free number; highest was Z46) recording the decision, the rejected options, the rationale and the evidence. Z34 is untouched — rows are appended, never folded in. |

Verified after the change: `uv run --frozen pytest tests/test_design_doc.py tests/test_target_repo_config_doc.py -q -n0` → exit 0.

**What was deliberately not applied.**

- `docs/target-repo-config.md`'s field-inventory row, `aidw/target_config.py`'s `TOP_LEVEL_KEYS`,
  `docs/schema/aidw-config.schema.json` and `tests/test_target_repo_config_doc.py`'s
  `EXPECTED_DEFAULTS`: these are **code/schema** changes, not the documentation the owner licensed,
  and they are drift-checked as one set — adding the doc row alone fails
  `test_field_inventory_documents_exactly_the_loader_keys` ("documented keys the loader rejects").
  07-C3.4 lands all four together.
- `docs/tasks/07 - Configurable chains.md`: the roadmap is `I7`'s file byte-exclusively (design §17
  Z13, `aidw/conventions.md`); a §10 answer does not soften that. **F2** (add
  `docs/chain-contract.md §7.3` to the Specs line) and **F3** (the `Gate impact (H10)` line) remain
  proposals in §5 for the owner's own edit or the `update-roadmap` stage.
- This file was originally left uncommitted; the task owner asked for it to join PR #214, so it is
  committed on the same branch (its own commit, after the amendments) and is not part of any AIDW
  stage: `build-results.md` belongs to `record-implementation-results` and `docs/tasks/*.md` to
  `update-roadmap`; nothing in AIDW reads or writes `preflight.md`.

**Entry corrections applied** at the owner's instruction, after the decision, in **`08306f5`**
(see §5): F2 (the §7.3 citation), F3 (the `Gate impact (H10)` line), and **F6** — the correction the
decision itself created, since option A hands C3.4 the key's three homes and the `Deliverable`/
`Tests` lines did not list them. The checkbox is untouched (`[ ]`), no neighbouring entry moved, and
`aidw tasks --validate`, the parser guard and the four roadmap suites all pass.

**Verdict after the decision and the entry correction:** the entry is **READY WITH NOTES** — every
claim in it now resolves, and the remaining notes are the prompt-content traps of §7 (the four
`GATE_NAMES`, unvalidated `gates:` values, the already-shipped absent-`chains:` state, the
doctor config-reload idiom), not defects in the entry.
