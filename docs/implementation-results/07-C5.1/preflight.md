# Preflight — 07-C5.1

- Verdict: NEEDS A DECISION FIRST
- Phase: 07
- Task: C5.1
- Date: 2026-12-04T07:38:29Z
- Branch: 07-C5.1-preflight
- Base commit: ec4f092
- Focus: —
- Supersedes: —
- Decision: A + A — gate steps carry the workflow-default gate authority and a derived
  summary; applied 2026-12-04, so the entry is READY WITH NOTES at worst once this
  commit's tree is re-judged (`## Decision` below).

## 1. Verdict

**NEEDS A DECISION FIRST.** The entry is legible to AIDW and its cited documents exist, but the
Done-when's central premise — "with the chain's own `approve_all`/`skip`/`deny`/`gate_default`
context" — names a context that does not exist: a configured chain has no gate-authority channel
at all (`aidw/workflows/chain.py:491-516` hardcodes the workflow defaults;
`aidw/cli.py:1225-1244` refuses `--yes`/`--skip-gates`/`--deny-gates`/`--gate-default` on a
configured chain, per Z52 Req 3). `docs/chain-contract.md:129-130` says the opposite —
"`--yes`/`--skip-gates` remain the only ways through" — so two sections of the same contract
disagree about the mechanism this task must implement. Second, `gates.decide` requires a
`summary` positional (`aidw/gates.py:114-116`) and the gate step declares none: its closed key set
is `id`/`gate`/`requires` (`aidw/chain_registry.py:113`), and neither the contract nor any `Z` row
says where a summary comes from. Both are decisions the specs never made and the implementation
cannot avoid. Everything else in the entry is buildable: the gate step type loads today, the
chain record already has a `gate` seat, `decide`'s fail-closed semantics are exactly as the entry
describes, and the dry-run/exit-code/record machinery is in place from C4.2/C4.3.

## 2. Findings

| # | Class | Finding | Evidence |
|---|---|---|---|
| F1 | **Owner decision** | A `gate` step has no gate-authority channel. `docs/chain-contract.md:129-130` says "`--yes`/`--skip-gates` remain the only ways through"; `docs/chain-contract.md:419-440` (CLI surface) declares neither flag for a configured chain, and the engine refuses them (`aidw/workflows/chain.py:139-150`, `:561-582`; pinned by `tests/test_cli.py::test_a_configured_chain_refuses_every_legacy_only_flag`, run green). Z52 (a) records the refusal as deliberate (`design.md:2315`). The entry must pass *some* values to `decide`; no document fixes which. | `docs/chain-contract.md:129-130` vs `:419-440`; `aidw/workflows/chain.py:491-516`, `:561-582`; `design.md:2315` (Z52 (a)); `uv run --frozen pytest tests/test_cli.py -q -n0 -k 'legacy_only_flag or legacy_flag_defaults'` → `............ [100%]` |
| F2 | **Owner decision (spec silence)** | `gates.decide(gate_name, summary, *, …)` has a required `summary`; a `gate` step's allowlist is `("id", "gate", "requires")` — no summary field — and the contract's §3.2 does not say what the summary is. The Done-when writes `decide(name, summary, …)` as if one existed. | `aidw/gates.py:114-116`; `aidw/chain_registry.py:113`; `uv run python -c …` → `STEP_KEYS['gate'] = ('id', 'gate', 'requires')`, `protocol kwargs = ['gate_name', 'summary', 'approve_all', 'skip', 'deny', 'gate_default', 'noninteractive']`; `docs/chain-contract.md:116-131` (silent) |
| F3 | **False premise** | "the chain's own `approve_all`/`skip`/`deny`/`gate_default` context" does not exist. `run_chain` takes no gate parameter (`aidw/workflows/chain.py:631-645`), the CLI passes none (`aidw/cli.py:1256-1268`), and the only gate values in the engine are the four workflow defaults in `engine_supplied` (`:482-485`). | `aidw/workflows/chain.py:482-485`, `:631-645`; `aidw/cli.py:1256-1268` |
| F4 | **Stale deliverable** | `aidw/state.py` (gate rows on the chain record) was already landed by C4.1: `ChainStepRow.gate: dict[str, Any] \| None` is the additive seat, `null` until this task, recorded in Z50. Unless C5.1 adds a helper, this deliverable line is satisfied by the tree. | `aidw/state.py:889-905`; `design.md:2313` (Z50: "`gate`, C5.1's decision mapping (`name`/`approved`/`mechanism`/`detail` …)") |
| F5 | **Missing test re-baseline** | Two shipped assertions fail the moment `gate` becomes dispatchable, and the entry's `Tests:` line does not name them: the parametrised refusal case for `("gate", "07-C5.1")` and the owner-table assertion `DISPATCHABLE_STEP_TYPES == ("workflow",)`. | `tests/test_chain_workflow.py:628-632`, `:659-665`; `aidw/workflows/chain.py:74`, `:78-80` |
| F6 | **Missing deliverable** | The temporary exit-2 row C4.2 landed must be narrowed to `script` by this task — the row says so itself — but `docs/chain-contract.md` is absent from the Deliverable. | `docs/chain-contract.md:414` ("**Temporary** — 07-C5.1 narrows this row to `script` and 07-C5.2 deletes it"); roadmap `07 - Configurable chains.md:185` (Deliverable omits it) |
| F7 | **Missing `Gate impact:` line (H10)** | Every sibling entry C3.1–C4.3 names one; C5.1's `Notes:` does not, although it moves a drift-visible document row (§10) and re-baselines an existing suite. | roadmap `:187` (C5.1 Notes, no line) vs `:130` (C3.1), `:148` (C3.4), `:161` (C4.1), `:167` (C4.2), `:173` (C4.3) |
| F8 | **Terminology trap** | "records a `GateRecord`" collides with two shapes: `state.GateRecord` is `name`/`decision`/`mechanism`/`at`/`detail`, while the record seat's settled mapping is `name`/`approved`/`mechanism`/`detail`. Serialising the dataclass verbatim would contradict Z50; the mapping is what §3.2/Z50 fix. | `aidw/state.py:179-186`; `design.md:2313` (Z50); `docs/chain-contract.md:124-126` |
| F9 | **Spec silence (minor, mechanical)** | "`--dry-run` prints the checkpoint" has no slot in the plan line: `MESSAGES["plan"]` carries `{step} {type} {workflow} {args}` and a gate row's `workflow` is `None`, so the gate name would not be printed by the existing format. Contract §11 describes the plan as "step id, type, workflow, resolved arguments". C6.2 pins the final text. | `aidw/workflows/chain.py:108`, `:600-611`, `:692-706`; `docs/chain-contract.md:435-437` |
| F10 | **Duplication trap** | The `gate:   <name> [<mechanism>]` line is not printed by `gates.decide`; it is copied at five workflow call sites. C5.1 must add exactly one row to `MESSAGES`, not a sixth inline format, or C6.2's "one place" goal is already lost. | `aidw/workflows/approve.py:472`, `fix.py:858`, `fix.py:2354`, `implement.py:1968`, `prompt.py:4024`; `aidw/workflows/chain.py:107-135` |
| F11 | **Missing §17 row** | The entry cites `Design 17` but neither the Done-when nor the Deliverable records a new row, unlike C3.1–C4.3 which all append one. The task will make choices the spec leaves open (denial status, summary, dry-run line). Next free `Z` is `Z55`; a decision row for F1/F2 takes it and the implementation row takes `Z56` — neither may be hardcoded in the roadmap. | `design.md:2185-2317` (`max Z 54`, no gaps, recounted by script); `AGENTS.md` "Where truth lives"; `design.md:2314` (Z51's "append its own implementation row on the Z49→Z50 pattern") |

## 3. Premises verified

| Claim | Holds? | Evidence |
|---|---|---|
| Every earlier entry in `07 - Configurable chains.md` is ticked; `Depends on C4.2` is satisfied | yes | `uv run aidw tasks --phase 07` → C1.1–C4.3 all `[x]`, C5.1–C7.2 `[ ]`; `uv run aidw prompt 07 C5 C5.1 --dry-run --no-fetch` → "no incomplete predecessors" |
| A `gate` step type exists in the loader and loads today | yes | `aidw/chain_registry.py:106` (`STEP_TYPES`), `:113` (`STEP_KEYS["gate"]`); `aidw tasks` parser guard: `198 tasks, none collapsed` |
| A gate step's name is free-form, so "gate names are the repo's own" is true | yes | `aidw/chain_registry.py:66-68`; Z41 (d) `design.md:2310`; contract §7.1 `:315-321` |
| The four workflow gates are not addressable on a `gate` step | yes | `STEP_KEYS["gate"]` has no `gates` key (`aidw/chain_registry.py:113`); Z41 (c) rejects a key belonging to another step type; contract §7.1 |
| `gates.decide` exists with `approve_all`/`skip`/`deny`/`gate_default` and a fail-closed non-interactive path | yes | `aidw/gates.py:114-140` (`_is_noninteractive`, `NONINTERACTIVE` outcome at `:139-140`) |
| The chain record already has an additive `gate` seat that survives save/load | yes | `aidw/state.py:889-905`, `:853-886` (attempts carry it too), `:1263` (`save_chain`) |
| Exit 3 is defined for a denied gate step and the contract phrase is pinned | yes | `docs/chain-contract.md:411` ("a denied `gate` step"); `tests/test_design_doc.py:528` pins that phrase |
| No `EXIT_DENIED` constant exists yet — C5.1 must add one | yes | `aidw/workflows/chain.py:68-70` (`EXIT_OK`/`EXIT_USAGE`/`EXIT_REFUSED` only) |
| `aidw gate run` (whole-repo verification) is E4.8 and is not a step type | yes | `docs/tasks/00 - Extraction.md:382`; contract §12 `:443-459`; `docs/workflow-stages.md` has no gate step |
| "Five gates green" is the right count and no gate is added | yes | `AGENTS.md` "Gates — run exactly these, and only these" lists exactly five; no CI/prompt/config-inventory file is in the Deliverable |
| The four gate names in code match the contract | yes | `uv run python -c` → `GATE_NAMES = ('approve-task-prompt', 'approve-implementation-pr', 'approve-fix-pr', 'approve-followups')`, `PROTECTED_GATE_NAMES` = the first three |
| `requires:`/`on_unmet` already run before dispatch for every step type, gate included | yes | `aidw/workflows/chain.py:713-741`, `:410-450` (`unmet_precondition` is type-agnostic; dry run returns `None`) |
| The unsupported-step refusal runs **before** the dry-run branch, so the gate plan line is unreachable today | yes | `aidw/workflows/chain.py:676-693`; `uv run --frozen pytest tests/test_chain_workflow.py -q -n0 -k undispatchable` → `... [100%]` |
| No task prompt exists yet for C5.1 (so nothing is reusable or stale) | yes | `ls docs/task-prompts/` ends at `07-C4.3-prompt.md` |
| `docs/chain-contract.md` is the design of record and §3.2/§7.1/§10 are its gate sections | yes | `docs/chain-contract.md:1-19` (status/pointer), `:116-131`, `:313-321`, `:404-417`; `design.md:1301-1330` (§8.6 pointer) |
| This repo still has no `aidw.config.yaml`, so §0's defaults apply | yes | `ls aidw.config.yaml` → absent; `uv run aidw prompt … --dry-run` resolved the roadmap without a pointer |

## 4. What AIDW's own preflight said

Command: `uv run aidw prompt 07 C5 C5.1 --dry-run --no-fetch` (exit 0)

```text
[dry-run] a real run requires the base branch `main` (currently `07-C5.1-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C5.1`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
branch-setup (planned): worktree add -b 07-C5.1 /Users/phil/software-projects/aidt-workspace/07-C5.1 main
task:   Add the `gate` step type
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

No refusal of any of the three classes (4 = predecessor/base, 3 = cited spec, 2 =
config/agent/stage list). The dry run also confirms `Design 6` and `Design 17` resolve to
non-empty sections of the root `design.md` — which is all that check proves.

**Environment** (from §0 commands): branch `07-C5.1-preflight`, tree **clean** (`git status
--short` empty), HEAD `ec4f092` = `main`'s tip. Worktrees present: `bare.git` (bare), `07-C4.3`
and `07-C4.3-preflight` (earlier tasks, untouched), `07-C5.1-preflight`, `main`. There is **no**
`07-C5.1` branch or worktree, so the real run creates one rather than reusing one. The one thing
a real run will refuse on: the control tree is not on the base branch — the planned
`worktree add -b 07-C5.1 … main` is how AIDW resolves that, so no action is needed here.

## 5. Proposed entry replacement (applied 2026-12-04 at the owner's instruction)

The block below is the applied replacement, re-read from
`docs/tasks/07 - Configurable chains.md:183-187`. It differs from the pre-decision proposal
in four ways: the gate authority is the workflow defaults (no `--yes`/`--skip-gates`
threading), the `summary` is derived rather than a parameter named as if it existed, the
denial records the Z50 four-key mapping with a `failed` row, and the §3.2/§10 text this
pass applied is described as already applied rather than as work the task must repeat. Same
checkbox state (`[ ]`), same entry position, no neighbouring entry touched.

```markdown
- [ ] **C5.1. Add the `gate` step type** (Design 6, Design 17)
  - Done when: a `gate` step calls `gates.decide` with its free-form `gate:` name and a summary derived from the chain and step, and with the defaults a configured chain has — `approve_all=False`, `skip=None`, `deny=None`, `gate_default=None`, because a configured chain declares no gate-authority channel (contract §11, design §17 Z52) — prints the `gate:   <name> [<mechanism>]` line through the engine's one `MESSAGES` table, records the Z50 `gate` mapping (`name`/`approved`/`mechanism`/`detail`) on the step's `chain.json` row, marks the row `failed` with exit code 3 on denial and stops the chain at exit 3; an interactive session prompts with Enter approving; a non-interactive session fails closed exactly as `gates.decide` already does; `--dry-run` prints the checkpoint including its gate name, prompts nothing and writes no record; `gate` leaves `STEP_TYPE_OWNER`/`DISPATCHABLE_STEP_TYPES`, so the already-narrowed `docs/chain-contract.md` §10 row refuses `script` only. Five gates green.
  - Deliverable: `aidw/workflows/chain.py` (the gate dispatch, the `EXIT_DENIED = 3` constant, the gate message rows in `MESSAGES`), `aidw/state.py` only if a gate-mapping helper is wanted (the `gate` seat landed in C4.1), `aidw/gates.py` only if a reuse seam is needed, `docs/chain-contract.md` only if the implementation finds a correction (the §3.2 paragraphs and the §10 narrowing are applied — design §17 Z55), `design.md` §17 (the implementation row; the preflight row is Z55), and the tests below.
  - Tests: new `tests/test_chain_gate_step.py` (approved, denied exit 3 with the row `failed` and the Z50 mapping recorded, non-interactive fail-closed, interactive Enter approves, mechanism recorded, dry-run prints the checkpoint and does not prompt), `tests/test_gates.py` if the seam moves, and re-baselined `tests/test_chain_workflow.py` (the `("gate", "07-C5.1")` refusal case and the `DISPATCHABLE_STEP_TYPES == ("workflow",)` assertion).
  - Notes: A `gate` step is a **human approval checkpoint** only — not a verification command. `aidw gate run` (whole-repo verification, E4.8) stays inside the workflows and is deliberately not a step type; saying so is part of C1.1's contract doc because the word "gate" already means three things in this repo. Gate names are the repo's own for a chain-level checkpoint (the four workflow gates are not addressable here). The authority is the workflow defaults (Z55): a configured chain refuses `--yes`/`--skip-gates`/`--deny-gates`/`--gate-default`, so the checkpoint is interactive-only and an unattended one is a `requires:` precondition or a `workflow` step's policy, never a `gate` step; the `summary` is derived, never a config key; do not thread the legacy flags into the engine and do not add a `summary:` key. A denial is `failed` + exit 3 — no sixth status — and the mapping is the Z50 four keys, not `dataclasses.asdict(GateRecord)`. Depends on C4.2. Gate impact (H10): no stage id, `when=` token, config key, prompt, agent id or CI gate moves and `uv.lock` is untouched; `docs/chain-contract.md` §3.2/§10 were amended by the preflight (Z55) and keep the pinned exit-3 wording **a denied `gate` step**, so the task moves neither again; `docs/schema/aidw-config.schema.json` does not move, and `tests/test_chain_workflow.py`'s two temporary-refusal assertions are re-baselined.
```

Applied on the owner's explicit instruction. This departs from `aidw/conventions.md`'s
"`docs/tasks/` belongs to `update-roadmap`" rule for this pre-implementation text
correction only; it is not the `I7` postcondition edit (no checkbox flipped), and no
`aidw run` snapshot for this entry exists to invalidate (`runs/` is empty and the dry run
wrote nothing, Z14).

## 6. Proposed amendment text (applied 2026-12-04)

Both recommendations were accepted, so **A–E below are the applied text**, not offers.

**A. `docs/chain-contract.md` §3.2 "Execution model"** — applied:

```text
**Execution model.** A standalone human approval checkpoint: the step calls
`gates.decide(<name>, <summary>)` with the defaults a configured chain has — `approve_all=False`,
`skip=None`, `deny=None`, `gate_default=None` (§11, design §17 Z55) — prints the same
`gate:   <name> [<mechanism>]` line a workflow prints, and pauses. `<name>` is the step's
free-form `gate:` value; `<summary>` is derived from the chain and the step
(`chain <chain> step <id> — checkpoint <gate>`) and is **never** a config key, so a gate step's
declaration stays the closed `id`/`gate`/`requires` shape (§3). Gate names are the chain's own;
the four workflow gates are **not** addressable here (§7.1). Under `--dry-run` the checkpoint —
including its gate name — is printed and no prompt is shown.
```

**B. `docs/chain-contract.md` §3.2 "Failure semantics"** — applied:

```text
**Failure semantics.** A denial stops the chain at **exit 3** (blocked, needs a human), marks
the step `failed` with exit code 3, and records the decision. A non-interactive session fails
closed exactly as `gates.decide` already does — there is no human present, so there is no
approval. A configured chain refuses `--yes`/`--skip-gates`/`--deny-gates`/`--gate-default`
(§11, design §17 Z52), so a `gate` step is reachable only from an interactive terminal; an
unattended checkpoint is a `requires:` precondition (§6) or a `workflow` step's per-step policy
(§7.2), never a `gate` step.
```

**C. `docs/chain-contract.md` §3.2 "Record"** — applied:

```text
**Record.** The four-key `gate` mapping on the step's `chain.json` row —
`name`/`approved`/`mechanism`/`detail` (design §17 Z50) — and the step's status, so a denied
checkpoint is evidence rather than an exit code alone. The seat is a dict, not the
`state.GateRecord` dataclass, whose field names (`decision`, `at`) belong to the run record.
```

**D. `docs/chain-contract.md` §10, the temporary row** — applied:

```markdown
| **2** | the chain layer itself, **until C5.2 ships** (07-C4.2, narrowed by 07-C5.1) | The chain declares a `script` step this build cannot dispatch: one message names the step `id`, its type and the task that lands it, and nothing runs — no chain record, no partially-executed chain. **Temporary** — 07-C5.2 deletes this row. |
```

**E. `design.md` §17** — applied as **Z55**, the decision row (the gate step's authority,
derived summary, record/output rules and the four things the task must also move). It names
`docs/chain-contract.md` §3.2/§10/§11 and `07-C5.1`, records no runtime evidence because none
exists yet, and leaves **Z56** for C5.1's own implementation row on the Z49→Z50 pattern. The
id was recounted, never hardcoded: `max Z 54` with no gaps before this edit.

## 7. What the prompt must carry

- **Gate authority is defaults-only unless the owner rules otherwise.** A configured chain refuses
  `--yes`/`--skip-gates`/`--deny-gates`/`--gate-default` (`chain.legacy_flag_refusal`,
  `aidw/cli.py:1225-1244`); do not thread them into a gate step and do not add a config key
  without the owner's answer. If the answer is "defaults only", say so in the prompt and assert a
  non-interactive refusal plus an interactive Enter-approves path.
- **`summary` has no config source.** Derive it (recommended) or add the key the owner chose; do
  not add a `summary:` field silently — `aidw/chain_registry.py`'s `STEP_KEYS` and
  `docs/schema/aidw-config.schema.json`'s `$defs` are drift-checked.
- **Record the Z50 mapping, not `asdict(GateRecord)`.** The seat is
  `ChainStepRow.gate: dict[str, Any] | None`; the settled keys are `name`/`approved`/`mechanism`/
  `detail`. A denial is the existing `failed` status with `exit_code: 3` — the status vocabulary
  is closed at five values (`aidw/state.py`'s constants), so invent no `denied` status.
- **The `gate:   …` line goes into `MESSAGES`** (`aidw/workflows/chain.py:107-135`), not a sixth
  inline `print`. Workflows keep their five copies; refactoring them is not this task and is not
  in the Deliverable.
- **`--dry-run` must print the gate name.** The plan row has no slot for it today; extend
  `MESSAGES["plan"]` or add a row, and remember `undispatchable_step` runs **before** the
  dry-run branch (`:676-693`), so `gate` must leave that table or the plan line is unreachable.
- **Narrow `docs/chain-contract.md` §10 to `script`** and keep the pinned phrase "a denied
  `gate` step" in the main exit table (`tests/test_design_doc.py:528`).
- **Re-baseline `tests/test_chain_workflow.py`'s two temporary-refusal assertions** (the
  `("gate", "07-C5.1")` case at `:628-632`, the owner-table pin at `:659-665`); the `script` half
  stays until C5.2.
- **Non-goals:** no verification step type; no `aidw gate run` dispatch; no workflow signature or
  gate-logic change; no per-step `gates:` policy (that is C5.3); no new status value; no
  `chain_registry` resolver or config-shape change; no `uv.lock` change.
- **Gate impact:** state the H10 line the entry is missing (see §5).

## 8. What I did not check

- No real Pi invocation, no `aidw exec`, no workflow without `--dry-run` (by rule), so the
  task-prompt/implementation stages themselves are unexercised.
- No full `pytest` run, no `uv sync --frozen`, no `aidw doctor`, no `aidw agents validate`, no
  `aidw prompts check` — only the focused suites a finding needed
  (`tests/test_chain_workflow.py -k undispatchable`, `tests/test_cli.py -k 'legacy_only_flag or
  legacy_flag_defaults'`).
- No live GitHub read; nothing here depends on one.
- Interactive behaviour was read from `aidw/gates.py`, not exercised at a TTY (the suite is
  non-interactive, which is the fail-closed path).
- `design.md:469-512` (§6) was read in full; the five-row gate table there (including
  `confirm-review-publish`) was not reconciled with `chain_registry.GATE_NAMES`' four, because
  C5.1 does not touch `gates:` — flagged for C5.3, not for this task.
- `docs/schema/aidw-config.schema.json` was not read line-by-line; `STEP_KEYS` is the code truth
  for the gate step's key set.

## Decision

Recorded 2026-12-04, owner of 07-C5.1. Both recommendations accepted; the spec amendments
and the entry replacement this report proposed are applied on branch
`07-C5.1-preflight`. The roadmap entry is the one path `I7` owns exclusively
(`aidw/conventions.md` §"`docs/tasks/` belongs to `update-roadmap`", design §17 Z13); it was
applied here only because the owner instructed this pass to make the changes directly. It is
the same unticked entry in the same position with no neighbouring entry touched, and no open
`aidw run` snapshot exists for it to invalidate (`runs/` is empty, the earlier `--dry-run`
wrote none — Z14).

1. **Gate-step authority — option A chosen (defaults only).** A `gate` step calls
   `gates.decide` with `approve_all=False`, `skip=None`, `deny=None`, `gate_default=None`, so
   the checkpoint is interactive-only and a non-interactive session fails closed. Rejected:
   B (thread `--yes`/`--skip-gates` into gate steps — voids Z52 (a)'s reason and gives a
   configured chain's workflow gates and its gate steps two authority channels) and C (a
   per-step declarative approval — config surface C3.1's closed `STEP_KEYS` and the schema do
   not carry, and C5.3's `gates:` policy is the `workflow` step's). Applied:
   `docs/chain-contract.md` §3.2 "Failure semantics" and the entry's Done-when.
2. **Gate-step summary — option A chosen (derived).** The required `summary` is derived from
   the chain and step (`chain <chain> step <id> — checkpoint <gate>`), never a config key.
   Rejected: B (an optional `summary:` key — growth that re-opens C3.1's allowlist, the JSON
   schema's `$defs` and `docs/target-repo-config.md`'s drift checks) and C (the gate name as
   the summary — a duplicated line with no chain/step context). Applied:
   `docs/chain-contract.md` §3.2 "Execution model" and the entry's Done-when.

**Verdict status:** the header's verdict line describes the tree this pass judged, before the
answers. With §3.2 and §10 applied, `design.md` §17 Z55 recorded and the entry text now
carrying both answers, every finding is closed: F1/F3 by §3.2's defaults and Z55 (a); F2 by
§3.2's derived summary and Z55 (b); F4/F8 by Z55 (c) and the entry's Deliverable; F6 by the §10
narrowing applied with Z55 (d); F5/F7 by the entry's Tests and Notes; F9/F10 by Z55 (c) and the entry's Done-when; F11 by Z55.
A fresh preflight should return **READY WITH NOTES** at worst — the remaining notes are the
implementation traps (the plan-line slot, the two test re-baselines, the `MESSAGES` row),
not open questions.

**Verification of this application** (commands run, real output):

```text
uv run aidw tasks --validate                     -> exit 0, no output
parser guard                                    -> 198 tasks, none collapsed
uv run aidw prompt 07 C5 C5.1 --dry-run --no-fetch -> exit 0; lines in §4 plus
  `[dry-run] a real run requires a clean working tree.` (the tree is dirty by this commit)
uv run aidw prompts check                       -> resolved repo prompts: 0 error(s), 0 warning(s)
uv run aidw agents validate --strict            -> 11 agent config(s): 0 error(s), 0 warning(s)
uv run --frozen pytest tests/test_design_doc.py -q -n0 -> 68 passed
```

Files changed: `docs/chain-contract.md` (§3.2 three paragraphs, §10 temporary row),
`design.md` (§17 Z55), `docs/tasks/07 - Configurable chains.md` (C5.1 Done when,
Deliverable, Tests, Notes), and this report. Commits: `docs(chain): record the C5.1 gate-step
decisions (07-C5.1 preflight)` and `docs(roadmap): apply the C5.1 entry text (07-C5.1
preflight)`, both on `07-C5.1-preflight`; neither pushed nor merged. The full suite, `uv sync
--frozen`, `aidw doctor` and any real Pi invocation were not run — the changes are documents
plus one roadmap entry, and no source, schema, prompt, agent config, CI gate or `uv.lock`
moved.
