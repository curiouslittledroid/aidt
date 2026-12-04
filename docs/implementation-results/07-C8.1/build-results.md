# Build Results — 07-C8.1: Give each step type one table of its load-time refusals, and keep the table honest

**Branch:** `07-C8.1`
**Date:** 2026-12-05
**Spec:** `docs/chain-contract.md` §3.1–§3.3, §5.2, §10; `design.md` §8.6, §17 (Z60; Z57–Z59 as context)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** give `workflow`, `gate` and `script` steps (and the resolution rules) one table each of the load-time refusals the chain validator actually emits, plus an AST-walking coverage test that reds the suite whenever a refusal branch exists without a table row — so a rule stated only in trailing prose (the 07-C5.2 artifact-name gap) cannot ship undocumented again.

Key design decisions (recorded in `design.md` §17 Z60):

| Decision | Why it matters |
|----------|---------------|
| One `\| rule \| seat \| exit \| pinned by \|` table in each of §3.1, §3.2, §3.3 and §5.2 — 46 rows in total (15 / 2 / 20 / 9) — never a per-step-type restatement of the validator | The tables document the validator as it stands; §10 stays the sole authority for exit codes and every refusal stays exit 2 |
| The coverage match key is the **seat plus a message fragment**, never the seat alone | Many refusal kinds share one `Issue.source` (every `_check_token` kind sits on `…args` and/or `…requires[j]`); seat-only matching is vacuous there |
| Shared step-level sites (`id` empty/duplicate, `_parse_requires`' five kinds) are documented **once**, in §3.1, and cover all three step types | Direction (b) of the coverage test maps validator sites, not per-type instances, so duplicating them per type would be false precision |
| `_check_token` kinds get **one row per caller seat** (`…args` and `…requires[j]`), the pairs told apart only by `seat`; the non-string-token-value kind carries only its `…requires[j]` row | `_check_token` is seat-agnostic and its `Issue.source` is the bare `source` threaded from `_check_step_tokens`' two call sites; the `args` call site passes only `isinstance(value, str) and _looks_like_token(value)` values, so that expansion is unreachable from any config |
| The exemption list is **closed**, exactly fourteen sites (four chain-level, five `_parse_inputs`, the steps-list seat, the `steps[i]` structure seat, `_step_type`'s two branches, and the one guarded-away `args` expansion) | "No config seat" reads as "no seat in these four tables"; a guarded-away key is no refusal any config can trigger, and an exemplary list would silently absorb new sites |
| §3.3's trailing prose refusals (env allowlist, artifact value **and name** shape, unknown `<step>.output` key) are **folded** into its table, not rewritten | Meaning, message wording and exit codes are unchanged; only the location moves |
| No validator line moves (`aidw/chain_registry.py` has zero diff), and §3.1/§3.2 add no backticked `cwd` | The tables mirror the validator and `tests/test_chain_registry.py` must pass unchanged; `tests/test_design_doc.py`'s absence pin on `cwd` in §3.1/§3.2 stays green |

**Where it fits in the roadmap:** 07-C8.1 sits inside the `07` "Configurable chains" epic and closes the documentation half of the C8 pair. It depends on C3.1–C3.4 (the chain validator whose refusal sites it enumerates), C4.x (the engine) and C5.1/C5.2 (the `gate` and `script` step types, whose §3.2/§3.3 rules it tabulates). C8.2 (the preflight verdict plus `aidw implement`'s prompt-stage refusal) is separate and not touched here.

**Scope:** `docs/chain-contract.md` (§3.1, §3.2, §3.3 and §5.2 gain one table each; §3.3's trailing prose rules become rows), `design.md` §17 (one new row, Z60) and the new `tests/test_chain_contract_tables.py`. It deliberately stops short of any validator, message, exit-code, `Issue.source`, schema, CI or step-type change, and of C8.2; §10 did not move because no exit-code wording moved.

---

## Files Changed

Working tree relative to `main` (`e1193b9` carries only the task prompt; the implementation itself is uncommitted in the working tree at recording time).

| File | Action | Description |
|------|--------|-------------|
| `tests/test_chain_contract_tables.py` | Created | AST walker over `aidw/chain_registry.py`'s `Issue(ERROR, …)` sites, keyed by normalised seat plus message fragment, asserted in both directions against the four parsed tables, plus the closed exemption list and a seeded drop-the-owning-rows property (`CHAIN_CONTRACT_TABLE_PROPERTY_SEED = 20261209`, `CHAIN_CONTRACT_TABLE_PROPERTY_RUNS = 24`). |
| `docs/chain-contract.md` | Modified | §3.1 (15 rows), §3.2 (2 rows), §3.3 (20 rows) and §5.2 (9 rows) each gain exactly one `\| rule \| seat \| exit \| pinned by \|` table; §3.3's env/artifact-value/artifact-name/`<step>.output` refusals folded in as rows with meaning unchanged. |
| `design.md` | Modified | §17 gains the Z60 implementation row (appended after Z59; Z57–Z59 untouched). |

---

## Verification Results

All rows are from this recording run against tree `f0326e44e8b2`, with the workflow's declared scope `--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 0.48ms`; gate `sync`, tree `f0326e44e8b2`, 2026-12-04T21:44:08Z) |
| Build | — | **unverified** (this repo's gate list in `AGENTS.md` names no build command; the package is not built as a gate, so there is nothing to run) |
| Test | `uv run --frozen pytest` | ✅ Pass (`3166 passed in 49.98s`; **cited, not re-run** — gate `suite`, tree `f0326e44e8b2`, 2026-12-04T21:43:36Z, stage `update-traceability`, same command and same declared scope: `aidw gate` printed `reused: gate 'suite' passed …`) |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`26 checks: 0 failed, 2 warning(s)`; gate `doctor`, tree `f0326e44e8b2`, 2026-12-04T21:44:14Z) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass (`11 agent config(s): 0 error(s), 0 warning(s)`; gate `agents-validate`, tree `f0326e44e8b2`, 2026-12-04T21:44:14Z) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`; gate `prompts-check`, tree `f0326e44e8b2`, 2026-12-04T21:44:15Z) |
| Whitespace | `git diff --check` | ✅ Pass (no output, exit 0) |
| Lint | — | **unverified** (this repo configures no linter, formatter or type-checker; `AGENTS.md` §Tests: pytest is the only verification and none is to be added) |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3166 | ✅ Pass (`3166 passed in 49.98s`; cited from gate `suite`, tree `f0326e44e8b2`, 2026-12-04T21:43:36Z, stage `update-traceability`) |

Per-file counts for the touched suites are not reported: the full suite was cited rather than re-run, so this run's output carries no per-file summary, and re-running a subset to obtain one is exactly what the recording stage forbids. `tests/test_chain_contract_tables.py` and the re-baselined `tests/test_design_doc.py` / `tests/test_chain_registry.py` are inside that single full-suite invocation.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| Exactly one `\| rule \| seat \| exit \| pinned by \|` table per section, with the roadmap's row distribution | ✅ Covered (`tests/test_chain_contract_tables.py::test_each_of_the_four_sections_carries_exactly_one_refusal_table`; the four tables read 15 / 2 / 20 / 9 = 46 rows) |
| Direction (a): every documented row's seat-plus-fragment pair names a real `Issue(ERROR, …)` site | ✅ Covered (`::test_every_documented_row_maps_to_a_real_refusal_site`) |
| Direction (b): every refusal site maps to a row or to the closed exemption | ✅ Covered (`::test_every_refusal_site_maps_to_a_row_or_a_closed_exemption`) |
| The exemption list is closed and owns nothing a table already owns | ✅ Covered (`::test_the_exemption_list_is_closed_and_owns_nothing_a_table_owns`) |
| The walker and table parser are deterministic and read-only | ✅ Covered (`::test_the_walker_and_the_parser_are_deterministic_and_read_only`) |
| Shared-seat rows are told apart only by the `rule` fragment (artifact name shape vs value) | ✅ Covered (`::test_the_artifact_seat_rows_are_told_apart_by_the_rule_cell`, `::test_the_row_cells_are_distinct_within_a_seat`) |
| §3.3's unknown-`<step>.output`-key membership rows sit on both consuming seats | ✅ Covered (`::test_the_unknown_output_key_rows_sit_on_both_consuming_seats`) |
| The non-string-token-value kind is exempt on `…args` and rowed on `…requires[j]`; dual-seat kinds carry matching rows on both seats | ✅ Covered (`::test_the_guarded_non_string_kind_is_exempt_on_args_and_rowed_on_requires`, `::test_the_dual_seat_token_kinds_carry_the_same_rows_on_both_seats`) |
| The shared unknown-key site has one row per named allowlist; the `_check_args_keys` site one row per reason branch | ✅ Covered (`::test_the_shared_unknown_key_site_has_one_row_per_allowlist`, `::test_the_args_key_site_has_one_row_per_reason_branch`) |
| Non-vacuity: dropping the rows that own a site fails the suite | ✅ Covered (`::test_dropping_the_rows_that_own_a_site_uncover_it`, seeded property) — the prompt's throwaway mutations (remove a sole-row row, remove a shared-seat row, add an unmapped `Issue(ERROR, …)`) were observed and reverted during implementation, not shipped |
| `tests/test_chain_registry.py` passes **unmodified** | ✅ Verified by command — `git diff --stat aidw/chain_registry.py tests/test_chain_registry.py docs/schema/aidw-config.schema.json` prints nothing; the file is byte-identical to `main` |
| `design.md` §17 gains one row (Z60) without touching Z57–Z59 | ✅ Verified by inspection of `git diff design.md` (one added line at the end of the Z-block) |

---

## Deviations observed during recording

- **Gate keys and rows** — the recording prompt asks for gates named `lint`, `build` and `suite`, but this repo's resolved gate list (`AGENTS.md`) has no lint or build command. Recorded `sync`, `suite`, `doctor`, `agents-validate` and `prompts-check` instead (the repo's own five), and marked lint and build unverified with that reason rather than inventing a command.
- **Suite outcome is cited, not re-run** — `aidw gate run suite` reported `reused: gate 'suite' passed … by stage 'update-traceability'` for tree `f0326e44e8b2` at the same command and same declared scope, so this document cites that recorded observation (key `suite`, tree `f0326e44e8b2`, 2026-12-04T21:43:36Z) instead of buying a second run.
- **Implementation is uncommitted** — at recording time the change set lives in the working tree (`design.md`, `docs/chain-contract.md` modified; `tests/test_chain_contract_tables.py` untracked) on top of `e1193b9` (the task prompt commit). The tree identity `f0326e44e8b2` is measured against that working tree, and committing the change set does not invalidate it.

---

## Non-Goals (NOT implemented)

- ❌ C8.2 — the preflight verdict plus `aidw implement`'s prompt-stage refusal; the prompt-format half (`## Open decisions (blocking)`) already shipped on 07-C8 (Z59) and is not re-implemented or extended here (task prompt, explicit non-goals).
- ❌ No validator behaviour change — no refusal, message, exit code or `Issue.source` added, removed or renamed; the non-vacuity mutation was throwaway and reverted, and `aidw/chain_registry.py` has zero diff (task prompt, explicit non-goals).
- ❌ No schema, `docs/target-repo-config.md` or CI-gate change; no new step type (task prompt, explicit non-goals).
- ❌ No roadmap edit — `docs/tasks/07 - Configurable chains.md` is owned by the `update-roadmap` stage, not by this one.
- ❌ No commit, push or pull request — the `/pr` stage owns delivery.
