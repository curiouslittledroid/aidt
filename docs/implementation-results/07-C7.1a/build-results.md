# Build Results — C7.1a: Ship `chains.example.yaml` as runnable config

**Branch:** `07-C7.1a`
**Date:** 2026-12-05
**Spec:** `docs/chain-contract.md` §2.2 (schema version and the `chains:` gate), §3 (step types), §4.1/§4.2 (chain inputs and args-vs-signature), §5.4 (built-in tokens), §7.3 (protected gates); `design.md` §3 (repository layout), §8.6 (chain-layer invariants I1/I2), §17 (Z68)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Ship `chains.example.yaml` — a complete, validator-clean `schema_version: 2`
target config declaring the three historical chains — so an operator migrating off `aidw run`
has a copy-paste target instead of a prose description of one.

**Key design decisions**

| Decision | Why it matters |
|----------|---------------|
| `review-and-fix` declares `inputs: {phase, task}`, no `epic`, and binds both steps `args: {pr: pr_number}` | `pr` is never a declared input: §5.4 makes `phase`/`task` the only input names a built-in reads, and `--pr` is one of the refused legacy flags. Cost, stated not implied: this chain reviews only a PR a recorded `implement` run opened on the derived branch. |
| `review-and-fix`'s `fix` carries `gates: {approve-fix-pr: ask}` and **no** `approve-followups` policy; `prompt-to-fix`'s `fix` carries `approve-followups: approve` and **no** `approve-fix-pr` policy | Swapping them would reproduce decision I1 in the wrong chain. `ask` is a deliberate no-op (§7.2: it compiles into neither `skip_gates` nor `deny_gates`) — written out so a reviewer does not strike it as dead config. |
| The file never sets `approve` on a protected gate and never declares `allow_unattended_gates` | §7.3 makes `approve` on a protected gate a load-time refusal; `approve-followups` is the one gate approvable by config without the lever, which is why `prompt-to-fix` loads unlicensed with zero issues. |
| Both `fix` steps carry `requires: [{token: review_followups, on_unmet: end}]` | Decision I2 in §6's mechanism: a review that published nothing ends the chain at exit 0. `on_unmet: fail` is the default, so the pair is load-bearing, not decoration. |
| Packaging adds a `ROOT_FILES` constant rather than a fourth `RUNTIME_ASSET_DIRS` key; `ASSET_PREFIXES` stays dirs-only | A file key would yield the match-nothing prefix `chains.example.yaml/` and silently narrow every assertion that uses it. One `_is_bundled(rel)` predicate now backs the completeness check, the wheel/sdist equality and the seeded property's `bundled` test. |
| `tests/test_packaging.py`'s seeded property's `bundled` predicate accepts the root file | Without it the property would assert the shipped `chains.example.yaml` is *not* bundled and stay green only because the pinned seed never sampled it (preflight F3). |

**Where it fits in the roadmap:** Phase 07 (Configurable chains), the migration-target task of the
C7 group. It depends on C4.2 (`MESSAGES`/`_say`), C5.1–C5.3 (the closed exit-code set, `on_unmet`,
gate decisions) and C6.1/C6.2 (the chain record and the pinned operator lines) — the chains it
writes are declarative equivalents of shipped behaviour. C7.1b (delete `aidw/workflows/run.py` and
the legacy chain surface) depends on it: the example must exist before the legacy path goes, so an
operator has somewhere to migrate to. C7.1c (the README rewrite) and C7.2 (this repo's own
`aidw/config.yaml` dogfood, which copies these three chains) come after.

**Scope:** one new repo-root reference file, the fourth force-include entry, one new contract suite
and a re-baseline of `tests/test_packaging.py`'s payload invariants, plus `design.md` §3's tree and
opening sentence and the §17 Z68 implementation row. It deliberately stops short of C7.1b's
deletion of `run.py` and the legacy surface, C7.1c's README rewrite, C7.2's dogfood config, any
`run()` signature change, any new step type or token family, and any re-baselining of
`tests/test_design_doc.py` or `tests/test_workflow_stages_doc.py`.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `chains.example.yaml` | Created | Complete `schema_version: 2` target config declaring `task-to-pr`, `review-and-fix`, `prompt-to-fix` in that order; built-in tokens as bare names; I2's `requires` on both `fix` steps; exactly two gate policies. Copy-paste reference — nothing in `aidw/` reads it. |
| `tests/test_chains_example.py` | Created | Contract suite (10 test functions, 11 cases): loads through `load_target_config` + `load_chains(config, workflows=chain_wiring.WORKFLOWS)`, asserts §2.2's gate, reference-only status, one enumerated table (order, args, inputs, requires/`on_unmet`, gates), the closed two-policy set, three non-vacuity mutations (reorder, re-gate, drop I2), purity/read-only, and a seeded property run (seed `6825`, 32 runs). |
| `pyproject.toml` | Modified | Fourth force-include entry `"chains.example.yaml" = "chains.example.yaml"`; comment states the payload as the three runtime dirs plus that one reference file. |
| `tests/test_packaging.py` | Modified | `RUNTIME_ASSET_DIRS` stays the three dirs, new `ROOT_FILES`, `FORCE_INCLUDED` four-entry equality, `ASSET_PREFIXES` derived from dirs only, one `_is_bundled` predicate used everywhere, `BUILD_SCOPE` gains the file, new wheel-root/sdist assertion, docstrings state three dirs plus one root file. |
| `design.md` | Modified | §3's tree names `chains.example.yaml` and the opening sentence reads three dirs plus one root file; §17 gains appended row **Z68**. |
| `docs/task-prompts/07-C7.1a-prompt.md` | Created | The task prompt for this task (committed earlier on the branch by the task-prompt stage). |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 1ms`, exit 0 (lockfile in sync; `uv.lock` untouched by the change set) |
| Lint | — | **n/a** — this repo declares no lint gate (`AGENTS.md`: pytest is the only verification), so no lint command was invented or run |
| Build | `uv build --out-dir <tmp>` | ✅ Both `aidt-1.7.0.tar.gz` and `aidt-1.7.0-py3-none-any.whl` built; the wheel carries `chains.example.yaml` at its root (103 members), has **no** nested `*/chains.example.yaml` copy, **no** `docs/` member, and the wheel bytes are identical to the checkout's |
| Test | `uv run --frozen pytest` | ✅ **3331 passed** — cited from this run's recorded gate: `reused: gate 'suite' passed for tree 60f2ecb7917f at 2026-12-05T08:08:19Z by stage 'update-traceability' (3331 passed in 60.44s (0:01:00))`, same `--ignore` scope as below (that stage ran `uv run --frozen pytest -n0` → `3331 passed in 333.88s`, tree `ddd5010e4604`) |
| Doctor | `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)`, exit 0 (warnings: `git` — branch `07-C7.1a`, dirty working tree; `mcp config` — missing `.mcp.json`. Both expected during a run) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)`, exit 0 |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)`, exit 0 |
| Whitespace | `git diff --check` | ✅ exit 0, no output (`git diff --cached --check` likewise exit 0) |

The suite gate was recorded — and here reused — with the four configured write-targets excluded,
identical to `prompts/pr.md`'s scope:

```bash
SCOPE="--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts"
uv run --frozen aidw gate run suite $SCOPE -- uv run --frozen pytest
```

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3331 | ✅ Pass (`3331 passed in 60.44s`; gate `suite`, tree `60f2ecb7917f`, stage `update-traceability`, 2026-12-05T08:08:19Z) |

### Task-specific verification gates

Run as one command so no subset was bought twice —
`aidw gate run smoke $SCOPE -- uv run --frozen pytest tests/test_chains_example.py tests/test_packaging.py tests/test_design_doc.py -n0 --junitxml=<tmp>` →
`passed: gate 'smoke' passed for tree 60f2ecb7917f at 2026-12-05T08:09:24Z by stage 'record-implementation-results' (103 passed in 2.75s)`,
`103 passed`, 0 failures. Per-file counts below are taken from that invocation's JUnit report.

| Gate | Status |
|------|--------|
| `tests/test_chains_example.py` — the shipped file is a complete `schema_version: 2` config (`schema_version == 2`, `issues == []`, `allow_unattended_gates is None`, declaration order `task-to-pr`/`review-and-fix`/`prompt-to-fix`) | ✅ Pass (11 cases) |
| `tests/test_chains_example.py` — the enumerated table is a total description: order, per-step `args`, input names/types/required-ness, `requires`/`on_unmet`, `gates` | ✅ Pass (`test_the_three_historical_compositions_are_the_enumerated_table`, `test_exactly_two_gate_policies_and_never_a_protected_approval`) |
| Non-vacuity — a reordered chain, three re-gatings, and a dropped I2 `requires` each change the table while still loading with zero issues | ✅ Pass (`test_a_reordered_chain_fails_the_enumerated_table`, `test_a_re_gated_chain_fails_the_enumerated_table`, `test_a_chain_that_drops_the_i2_precondition_fails_the_enumerated_table`) |
| §2.2's gate actually runs (`load_target_config`, not `yaml.safe_load`): absent `schema_version` and `schema_version: 1` are each refused with exactly one `ERROR` naming `schema_version` | ✅ Pass (`test_a_chains_block_without_schema_version_2_is_refused`, 2 params) |
| Nothing in `aidw/` reads the file; loading is pure, the file is unmodified and the loaded models are read-only | ✅ Pass (`test_the_file_is_reference_and_nothing_in_aidw_reads_it`, `test_loading_is_pure_and_the_loaded_definition_is_read_only`) |
| Seeded property run (seed `6825`, 32 runs): every sampled single mutation either changes the table or is refused at load | ✅ Pass (`test_chains_example_property`) |
| `tests/test_packaging.py` — force-include equality against the four-entry set, wheel-root and sdist presence, `docs/` excluded, `_is_bundled` accepts the root file, `BUILD_SCOPE` includes it, seeded property run (seed `8101`, 40 runs) | ✅ Pass (24 tests) |
| `tests/test_design_doc.py` — unchanged and green, including §3's tree pin and §17's one-row-per-id pin (Z68 appended) | ✅ Pass (68 tests); the file is absent from the change set |
| `uv build` places `chains.example.yaml` at the wheel root with `docs/` absent | ✅ Confirmed by the standalone build above **and** by `tests/test_packaging.py::test_wheel_ships_the_chains_example_at_the_wheel_root` |

---

## Deviations observed during recording

- **The full-suite gate was cited, not re-run.** `aidw gate run suite` reported
  `reused: gate 'suite' passed for tree 60f2ecb7917f … by stage 'update-traceability'` for the same
  content and the same `--ignore` scope, so no second full-suite run was bought; its origin is
  recorded above. The task-specific `smoke` gate *did* run here, because the earlier `smoke`
  recordings were taken against trees `ee74e1471f9a`/`ddd5010e4604`, which differ from the current
  tree outside the declared scope (`design.md` gained the Z68 row, and `design.md` is not an
  ignored path).
- **No lint gate exists.** `AGENTS.md` names five commands and pytest is the only verification; the
  template's example lint row is marked `n/a` with that reason rather than filled with a command
  from another stack. A real `uv build` row is reported because this task changes packaging.
- **The task prompt says "fourth force-include entry" and "three runtime asset dirs"; the wheel
  member is asserted at the wheel root.** Both hold in the tree as built; the payload is three
  dirs plus one root file.
- **No pull request exists yet.** The PR line carries the not-yet-opened note; `/pr` replaces it
  with the real number when it delivers.

---

## Non-Goals (NOT implemented)

- ❌ C7.1b — deleting `aidw/workflows/run.py` and the legacy chain surface; `run.py` stays
  byte-identical here and `LEGACY_FLAG_DEFAULTS`/`legacy_flag_refusal`/`legacy_resume_refusal` in
  `aidw/workflows/chain.py` are untouched (task prompt, Explicit non-goals)
- ❌ C7.1c — rewriting README's `aidw run` section and its legacy-flag/I2 claims (task prompt,
  Explicit non-goals)
- ❌ C7.2 — this repo's own `aidw.config.yaml` and `docs/aidw/config.yaml` dogfood (task prompt,
  Explicit non-goals)
- ❌ Any change to a workflow `run()` signature (task prompt, Explicit non-goals)
- ❌ Any new step type or new token family (task prompt, Explicit non-goals)
- ❌ Any engine or CLI behaviour change — nothing in `aidw/` reads the example file (task prompt,
  Explicit non-goals)
- ❌ Re-baselining `tests/test_design_doc.py` or `tests/test_workflow_stages_doc.py` (task prompt,
  Explicit non-goals)
- ❌ Any `approve` policy on a protected gate, and no `allow_unattended_gates` lever in the example
  (task prompt, Traps; `docs/chain-contract.md` §7.3)
- ❌ Any commit, push or pull request from this stage — `/pr` owns delivery

---

## Deliverables Checklist

- [x] `chains.example.yaml` — complete `schema_version: 2` config, the three historical chains,
      zero issues through the real loader pair
- [x] `pyproject.toml` — fourth force-include entry `"chains.example.yaml" = "chains.example.yaml"`
- [x] `tests/test_chains_example.py` — new (10 functions / 11 cases: enumerated table, both
      non-vacuity classes, the §2.2 gate, purity, seeded property)
- [x] `tests/test_packaging.py` — re-baselined (`ROOT_FILES`, `FORCE_INCLUDED`, `_is_bundled`,
      `BUILD_SCOPE`, wheel-root assertion, docstrings)
- [x] `design.md` §3 — tree names the file; opening sentence reads three dirs plus one root file
- [x] `design.md` §17 — appended row Z68 (no existing row edited or renumbered)
- [x] `uv.lock`, `docs/workflow-stages.md`, `docs/target-repo-config.md` and
      `docs/chain-contract.md` — untouched (absent from the change set)
