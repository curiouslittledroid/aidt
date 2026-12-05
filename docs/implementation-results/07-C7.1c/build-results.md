# Build Results — 07-C7.1c: Make the chain documentation configuration-first

**Branch:** `07-C7.1c`
**Date:** 2026-12-05
**Spec:** Design §§1, 8.6, 14, 17; `docs/chain-contract.md` §§3.1–3.3, 5.4, 13
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** make every chain-facing document describe the shipped configuration-first
engine — a target-declared `chains:` block — instead of the hardcoded chains C7.1b deleted,
so the guide teaches how to *declare and run* a chain and the reference tables are the
chain layer's own definitions rather than a hand-kept copy.

| Decision | Why it matters |
|----------|---------------|
| The README's `aidw run` section is a three-step configuration tutorial (copy `chains.example.yaml`, `--list`, run/`--set`/`--resume`/`--from`/`--dry-run`), not a command listing | The layer ships no chain, so the first thing an operator must do is declare one; a command list implies three shipped names that no longer exist. Step 1 is copying a complete `schema_version: 2` target config, and the section states this repo prints `no chains configured` here until C7.2 — the empty state, not an error. |
| The I2 example keeps `review`'s two stdout lines and replaces the retired `chain:  review published no follow-ups …` sentence with the engine's `MESSAGES["unmet_end"]` (stderr) then `MESSAGES["complete"]` (stdout), naming each lane in prose | The capture is mixed-stream: the end line precedes `chain complete.`, and a single unlabelled block would mislead a reader piping stdout — which sees only `chain complete.`. Both lines stay byte-exact with `aidw/workflows/chain.py`. |
| The tutorial states the gate surface positively (`aidw run` has no gate flags at all; an approval is a step's `gates:` policy) and keeps the `auto_approving` line, attributed to the shipped `prompt-to-fix` step's `gates: {approve-followups: approve}` | No retired option is documented as a chain option, while `aidw fix --pr 42 --deny-gates approve-followups` survives as the *workflow* command it is — the ban is scoped to `aidw run <chain>`. `review-and-fix`'s `approve-fix-pr: ask` is taught as the human path. |
| `docs/workflow-stages.md`'s chain section becomes two tables derived from `chain_registry.STEP_TYPES` and `chain.RESOLVERS`, each step type pointing at contract §3.1/§3.2/§3.3 rather than reprinting the refusal table | The contract already owns those tables and `tests/test_chain_contract_tables.py` pins them both directions; a second copy is drift waiting to happen. The built-in row names all five `BUILTIN_TOKENS` and defers each token's `Unmet when` to §5.4 per token. |
| The drift guard lives in `tests/test_workflow_stages_doc.py`, reads the definitions (never a copy), and proves non-vacuity with a seeded drop/rename sweep | A hand-kept table would pass a prose-shaped check; the seeded mutation (`CHAIN_DOC_PROPERTY_SEED = 20270103`, 24 runs) fails a table that merely lists plausible names. |

**Where it fits in the roadmap:** phase 07 ("Configurable chains"), the documentation step of
the C7.1 split. It depends on C7.1a (the reference `chains.example.yaml` an operator copies)
and on C7.1b (the legacy chains and their whole surface are gone, so the documents must stop
describing them). C7.2 (dogfooding this repo's own `aidw.config.yaml`) follows it and is
deliberately out of scope here. `design.md` §17 gains this task's implementation row as the
next free id, Z72, appended after Z71 without renumbering anything.

**Scope:** `README.md`'s `aidw run` tutorial, I2 example, `## Commands` usage line and Gates
table row; `docs/workflow-stages.md`'s chain section (replaced) plus its two surviving
`aidw run prompt-to-fix` mentions and the "Keeping this document true" list;
`docs/faq/gates.md` §1.6; the drift guard in `tests/test_workflow_stages_doc.py`; and the Z72
row in `design.md` §17. It deliberately stops short of any code change in `aidw/`, any new
config key, stage id, `when=` token, prompt, agent id or gate, any edit to (or reprint of)
`docs/chain-contract.md` §3/§5/§13, any edit to `tests/test_chain_contract_tables.py`, and any
`docs/tasks/` roadmap edit.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `README.md` | Modified | `### `aidw run` — chains` becomes a configuration tutorial (copy `chains.example.yaml` → `--list` → run with `--set`/`--resume`/`--from`/`--dry-run`); the I2 example uses the engine's `unmet_end` (stderr) + `chain complete.` (stdout) pair with the lanes named; the `## Commands` `aidw run` line declares only the §14 surface; the Gates table's `approve-followups` row uses the declared-chain `gates:` spelling. |
| `docs/workflow-stages.md` | Modified | The `## Chains (`aidw run`)` section is replaced by a configuration-first reference: a step-type table (`STEP_TYPES` order, each pointing at contract §3.1–§3.3) and a token-family table (`RESOLVERS`' three keys, `builtin` naming the five `BUILTIN_TOKENS` and deferring to §5.4); the `review` I2 note and the gate-precedence note use the declared-chain vocabulary; "Keeping this document true" names the two new checks. |
| `docs/faq/gates.md` | Modified | §1.6 drops `aidw run prompt-to-fix --pr 42` and the "auto-approves exactly one gate" sentence for a declared `prompt-to-fix` chain's `gates: {approve-followups: approve}` YAML, keeping `aidw fix --pr 42 --deny-gates approve-followups` as the workflow command. |
| `tests/test_workflow_stages_doc.py` | Modified | Gains the chain-section guard: the step-type table equals `chain_registry.STEP_TYPES` in declared order, the token-family table equals `chain.RESOLVERS`' keys with the five built-ins named, a "never a reprint" check, and a seeded drop/rename sweep proving both non-vacuous. |
| `design.md` | Modified | §17 gains the appended Z72 row recording the implementation and every choice the prompt left open; §1's Chains row already named `chains.example.yaml` and is verified byte-identical (verify-only, requirement 7). |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 1ms` — lockfile current, nothing installed |
| Build | — | n/a — this repo configures no build gate; `AGENTS.md` ("Gates — run exactly these, and only these") names four gate commands and `uv build` is not one of them |
| Lint | — | n/a — no linter, formatter or type-checker is configured (`AGENTS.md` "Tests": `pytest` is the only verification), so there is no lint gate to run |
| Test | `uv run --frozen pytest` | ✅ `3304 passed in 67.79s (0:01:07)` — see the provenance note below |
| Doctor | `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)` — the two warnings are pre-existing and environmental: dirty working tree on `07-C7.1c`, and no `.mcp.json` |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)` |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)` |
| Whitespace | `git diff --check` | ✅ clean, no output |

**Provenance of the test row.** The suite outcome above was **not** re-run in this stage: it is
this run's own recorded gate, cited from `aidw gate run suite`:

```
reused: gate 'suite' passed for tree ff62b415c21d at 2026-12-05T12:08:14Z by stage
'update-traceability' (3304 passed in 67.79s (0:01:07)) [scope excludes: docs/architecture,
docs/implementation-results, docs/task-prompts, docs/tasks]
```

That is evidence rather than a copied number because the tree id and declared scope match the
gate this stage asked for — the only difference between the gated tree and the delivered tree
is the document this stage writes, inside the excluded `docs/implementation-results` prefix.
The other four gates were executed here and are recorded under their own keys against the same
tree: `doctor` (2026-12-05T12:08:58Z, by `record-implementation-results`), `agents`
(12:09:00Z), `prompts` (12:09:01Z). Every gate was run with the same scope:

```
--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts
```

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3304 | ✅ Pass (`3304 passed in 67.79s`) |

No subset was run separately: every task-specific case below executed inside this single
invocation.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `tests/test_workflow_stages_doc.py::test_chain_step_type_table_is_step_types_in_declared_order` — the step-type table equals `chain_registry.STEP_TYPES` in declared order, each row pointing at its contract §3.x table | ✅ passed in the full suite (`tests/test_workflow_stages_doc.py:632`) |
| `tests/test_workflow_stages_doc.py::test_chain_token_family_table_is_the_resolver_registration` — the token-family table equals `chain.RESOLVERS`' three keys, `builtin` naming all five `BUILTIN_TOKENS` and deferring to §5.4 | ✅ passed in the full suite (`:644`) |
| `tests/test_workflow_stages_doc.py::test_the_chain_tables_are_not_vacuous_under_a_seeded_drop_or_rename` — the seeded mutation fails the check, so neither table passes vacuously | ✅ passed in the full suite (`:657`) |
| `tests/test_readme_doc.py` stays green **unchanged** (no `uv run aidw` outside `## Development`, closed `_LAYOUT_ENTRIES`) — the file is untouched by this task | ✅ passed in the full suite; `git status` shows no change to it |
| `grep -n 'task-to-pr\|review-and-fix\|prompt-to-fix' README.md docs/workflow-stages.md docs/faq/gates.md` — the names appear only as chain ids / `--set` invocations, never as a legacy positional or `--pr` form | ✅ README:456–524 (`aidw run task-to-pr --set …`, `aidw run prompt-to-fix --set … --dry-run/--resume/--from review`, plus prose chain ids), `docs/workflow-stages.md:542`, `docs/faq/gates.md:139,145` — no `<phase> <epic> <task>` and no `--pr` on an `aidw run` line |
| README's `## Commands` `aidw run` line equals `design.md` §14's surface | ✅ README:741–742 and `design.md`:2116–2117 are byte-identical (`--list [--json]` / `<chain> [--set k=v ...] [--resume] [--from <step-id>] [--dry-run]`), with no `--yes`/`--deny-gates`/`--max-iterations`/positionals |
| README's I2 example lines match `aidw/workflows/chain.py:MESSAGES` byte-for-byte, lanes stated | ✅ `MESSAGES["unmet_end"]` (`chain.py:194–197`) and `MESSAGES["complete"]` (`:201`) render exactly the two documented lines; the prose names stderr for the end line and stdout for `chain complete.` |
| `design.md` §1's Chains row names `chains.example.yaml` (verify only) and §17 gains Z72 | ✅ §1 row at `design.md`:39 is unchanged (`git diff design.md` adds the Z72 row and its blank line only); Z72 at `design.md`:2419 is the next free id after Z71 |

---

## Deviations observed during recording

- **The template's `Build` and lint rows have no counterpart here** — this repo's `AGENTS.md`
  names four gate commands (`uv sync --frozen`, `pytest`, `doctor`, `agents validate --strict`,
  `prompts check`) and configures no linter, formatter, type-checker or `uv build` gate. Those
  two rows are recorded as n/a with that reason rather than run as an invented fifth gate.
- **The suite row is cited from the run's recorded gate, not re-run** — `aidw gate run suite`
  returned `reused: gate 'suite' passed for tree ff62b415c21d at 2026-12-05T12:08:14Z by stage
  'update-traceability' (3304 passed in 67.79s (0:01:07))` for this stage's own scope. Running
  it a second time would have bought the same count at the suite's full cost, which the prompt
  and `prompts/pr.md` both forbid.
- **`docs/task-prompts/07-C7.1c-prompt.md` is committed in `91984f1` and unmodified** in the
  working tree, so this task's change set relative to `main` is the five modified files above
  plus the staged task prompt. The prompt file is inside a stage write target
  (`paths.task_prompts_dir`) and is therefore inside the gate scope.

---

## Non-Goals (NOT implemented)

- ❌ C7.2 — dogfooding: this repo's own `aidw.config.yaml` and `docs/aidw/config.yaml`. No
  config is added and `aidw run --list` still prints `no chains configured` in this repo (task
  prompt, "Explicit non-goals").
- ❌ No code change in `aidw/`; no new config key, stage id, `when=` token, prompt, agent id or
  gate (task prompt, "Explicit non-goals").
- ❌ No edit to `docs/chain-contract.md` §3/§5/§13 tables and no reprint of them; no edit to
  `tests/test_chain_contract_tables.py` — the new section points at them (task prompt,
  "Explicit non-goals").
- ❌ No roadmap entry edit — `docs/tasks/` is `I7`'s byte-exclusive file (task prompt, "Explicit
  non-goals"; `aidw/conventions.md`).
- ❌ No commit, push or pull request — the `/pr` stage owns delivery.
- ❌ No `player-actions.md` or `integration-tests.md` — the `show-updated-*` prompts own those
  documents.
