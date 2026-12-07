# Build Results — 10-OB1.1: Implement `classify_run`: outcome and reason, derived and deterministic

**Branch:** `10-OB1.1`
**Date:** 2026-12-07
**Spec:** `docs/specs/run-observability.md` §3 (§3.1, §3.2), §12, §14; `docs/specs/05-run-state.md` §9.2; `docs/specs/08-decisions.md` §17 (Z84, Z85, Z86, Z87)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Add `aidw/outcome.py`, a pure `classify_run(state, *, lock_held) -> Outcome` that
derives how a recorded run ended and why from the `RunState` alone, so every later observability
surface (OB1.2's `runs list`/`show`, OB2's index, OB3–OB6's views) reads one fixed vocabulary
instead of re-deriving it.

| Decision | Why it matters |
|----------|---------------|
| Precedence is a data table, `REASON_PRECEDENCE`, not an inline chain of `if`s (Z85(a)) | §3.2's order — `gate-red` > `provider-error` > `no-output` > `stage-error`, then `test-failed` > `human-denied` > `review-blocked` > `author-blocked`, `unknown` last — is the one part of the taxonomy the document leaves to this task; a table is readable, testable on its own and impossible to reorder by accident, and the pinned tie tests keep `gate-red` above `no-output` even when a stage also produced no output |
| `succeeded`, `running`/`interrupted` and `aborted` are status-keyed and return before the table is consulted (Z85(a)) | A run that was aborted or lost its process was not failed by a gate; consulting a predicate first would mislabel it |
| `preflight-refused` stays in the closed vocabulary but is never returned (Z85(b)) | Every preflight refusal exits before `create_run`, so no `RunState` exists to classify; the reachability test asserts unreachability instead of synthesizing a marker no writer produces |
| `human-denied` is the residual gate decision, excluding `review-loop`, `spec-gap` and `unclassified` (Z86) | A Z18 classification stop records a denied `approve-task-prompt` gate with a classification mechanism; without the exclusion it would be swallowed as a person's gate decision at rank 6 instead of landing on `unknown`, which is what §3.2's `unknown` row states and what `blocked_resume_reason` already means |
| `Outcome` is a frozen two-field dataclass (Z85(d)) | A returned value cannot be edited in place, which is what lets the property sweep assert no mutation; `reason` is `None` — never `""` — exactly for `succeeded`/`running` |
| A `status` outside §3.1's vocabulary returns that status word with `reason="unknown"` (Z87) | `aidw/state.py` also defines `PLANNED`, which no published record carries; the fail-closed rule is "never an exception", and raising would crash the views this module exists to serve while `failed` would claim a failure the record never recorded |

**Where it fits in the roadmap:** Phase 10 (Run observability), epic OB1 (the derived failure
taxonomy). It implements the shape OB0.1 wrote down and the four choices Z85/Z86 settled during
its own preflight; OB1.2 — `runs list`/`show` and the workflows' final status line printing
`outcome (reason)` — is the first task that depends on it, and OB2's SQLite index and OB3–OB6's
surfaces consume the same vocabulary. It depends on `aidw/state.py`'s `RunState`/`StageRecord`/
`GateRecord`/`GateOutcome` (05-run-state.md §9.2) and changes none of them.

**Scope:** Two new files (`aidw/outcome.py`, `tests/test_outcome.py`) plus the §17 decision row
recording what shipped. The classifier is read-only: no lock file, no DB, no `state.json` read or
write, `SCHEMA_VERSION` stays 1, and `gates` (human decisions) is never confused with
`gate_outcomes` (verification). It deliberately stops short of every presentation surface — no
`aidw/cli.py`, no `aidw/report.py`, no workflow final-status call site — and adds no vocabulary
synonym: the twelve reason words and six outcome words are §3.1/§3.2's, as constants.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/outcome.py` | Created | `Outcome` (frozen dataclass of `outcome`/`reason`), the closed vocabularies and `REACHABLE_REASONS`, `REASON_PRECEDENCE` with one predicate per ranked reason, and the pure `classify_run(state, *, lock_held)` |
| `tests/test_outcome.py` | Created | 51 tests: an 18-row `CASES` table (one fixture per outcome, per reachable reason, both Z18 stops, the fail-closed fallbacks), a 13-row `TIES` table, the status-keyed short-circuit test, vocabulary/precedence pins, the `preflight-refused` unreachability test, the frozen-dataclass, signature, no-I/O, absent-mapping and unpublished-status tests, the writer-constant pins, and a seeded property sweep (`20261207`, 48 runs) asserting determinism and no mutation |
| `docs/specs/08-decisions.md` | Modified | §17 gains row **Z87** recording what shipped and settling the one choice the task prompt left open (an unpublished `status` fails closed to `unknown`, not an exception and not `failed`) |
| `docs/specs/run-observability.md` | Modified | From the prompt-review stage on this branch: §3.2's `human-denied` predicate excludes all three prompt-loop mechanisms, the `unknown` row and the mechanism paragraph are consistent with it, and §12's test list gains the two Z18 fixtures (Z86) |
| `docs/tasks/10 - Run observability.md` | Modified | The OB1.1 entry's `Tests`/`Notes` state the Z18 classification-stop requirement (Z86). The entry's checkbox is **not** ticked here — `update-roadmap` owns that single edit |
| `docs/implementation-results/10-OB1.1/10-OB1.1-prompt.md` | Created | The task prompt for this task, written by the preflight stage |

---

## Verification Results

Every row is an observation against the current working tree of `10-OB1.1`, tree id
**`10e740678470`**, recorded through the run (`aidw gate run <key> -- <command>`) with the scope
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks`. Rows marked
*reused* are this run's own recorded observation of the same content, cited with their origin
rather than bought a second time; nothing here is copied from another document.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 1ms`; `uv.lock` untouched |
| Lint | *(no lint command)* | ➖ not applicable — this repo configures no linter, formatter or type-checker (`AGENTS.md`; `docs/specs/07-quality.md` §15: pytest is the only verification) |
| Build | *(no build command)* | ➖ not applicable — `uv build` is not one of this repo's gate commands (`AGENTS.md` "Gates — run exactly these, and only these") |
| Test | `uv run --frozen pytest` | ✅ **`3443 passed in 65.42s (0:01:05)`** — *reused*: `gate 'suite' passed for tree 10e740678470 at 2026-12-07T09:46:23Z by stage 'update-traceability'` (key `suite`, same command, same ignore scope); `aidw gate run suite` re-confirmed it for this stage without re-running |
| Doctor | `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)` — warnings only: dirty working tree, missing `.mcp.json`; `passed: gate 'doctor' passed for tree 10e740678470 at 2026-12-07T09:47:47Z by stage 'record-implementation-results'` (ran here) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)`; `passed: gate 'agents-validate' passed for tree 10e740678470 at 2026-12-07T09:47:50Z by stage 'record-implementation-results'` (ran here) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)`; `passed: gate 'prompts-check' passed for tree 10e740678470 at 2026-12-07T09:47:52Z by stage 'record-implementation-results'` (ran here) |
| Whitespace | `git diff --check` | ✅ exit `0`, no output (ran here); `git diff --check main...HEAD` also exit `0` |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3443 | ✅ Pass (`3443 passed in 65.42s (0:01:05)`) — cited from `gate 'suite'`, tree `10e740678470`, stage `update-traceability`, 2026-12-07T09:46:23Z, reused for this stage |
| `tests/test_outcome.py` | 51 | ✅ Pass (`51 passed in 0.79s`) — `gate 'smoke'`, tree `10e740678470`, stage `record-implementation-results`, 2026-12-07T09:47:44Z (ran here) |

No per-file row is reported for the remaining files: they come from the same single full-suite
invocation, and no subset was re-run to manufacture a count.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `uv run --frozen pytest tests/test_outcome.py` (the task prompt's `Done when` command) | ✅ `51 passed in 0.79s` (gate `smoke`, tree `10e740678470`, 2026-12-07T09:47:44Z) |
| All six outcomes have a passing fixture | ✅ `CASES` covers `succeeded`, `failed`, `blocked`, `aborted`, `running`, `interrupted`; `test_every_outcome_and_reachable_reason_has_a_case` asserts the coverage, and the hand-calculated `succeeded`/`running`-with-lock/`interrupted`/`aborted` pairs have their own tests |
| All eleven reachable reasons have a passing fixture, and `preflight-refused` is unreachable | ✅ `test_every_outcome_and_reachable_reason_has_a_case` and `test_preflight_refused_is_reserved_and_never_returned` in the green `smoke` run |
| Precedence ties are pinned (§3.2's `gate-red`-beats-`no-output` worked example and the blocked-branch order) | ✅ the 13-row `TIES` table via `test_precedence_tie_resolves_to_the_first_rank` and `test_documented_worked_tie_gate_red_beats_no_output`; `test_reason_precedence_is_the_documented_order` pins the table's order |
| Z18 classification stops (`spec-gap`, `unclassified`) classify `("blocked", "unknown")` | ✅ `test_z18_classification_stops_are_unknown_not_human_denied` |
| Determinism and no-mutation property sweep; `Outcome` is frozen | ✅ `test_classify_run_property` (seed `20261207`, 48 runs), `test_outcome_is_a_frozen_two_field_dataclass`, `test_classify_run_performs_no_io` |
| `classify_run` performs no I/O; absent `pr`/`artifacts` keys read with `.get` | ✅ `test_classify_run_performs_no_io`, `test_absent_mapping_fields_read_as_absent_not_an_error` |
| Predicate constants match the modules that publish them | ✅ `test_predicate_constants_match_the_writers_they_read` (`SPEC_GAP_MECHANISM`, `UNCLASSIFIED_MECHANISM`, `TEST_VERDICT_KEY`, `TEST_FAIL`) |
| No `RunState`/`state.json` write path and no schema change | ✅ no file under `aidw/` outside `aidw/outcome.py` was touched; `SCHEMA_VERSION` unchanged by this branch. Read from the change set (`git status`, `git diff --stat`), not from a gate |

---

## Deviations observed during recording

- **The suite row is a reused gate outcome, not a fresh run** — `aidw gate run suite` printed
  `reused: gate 'suite' passed for tree 10e740678470 at 2026-12-07T09:46:23Z by stage
  'update-traceability'` and exited `0` without re-running, which is the same tree, command and
  ignore scope this stage would have gated. Its origin is named in the row.
- **The implementation files are still uncommitted at recording time** — `git status` shows
  `aidw/outcome.py` and `tests/test_outcome.py` untracked and `docs/specs/08-decisions.md`
  modified, with one commit on the branch (`b3a3661`, the Z86 spec edit). The change set recorded
  here is the working tree relative to `main`, and the `/pr` stage owns committing it.
- **The OB1.1 roadmap checkbox is still `- [ ]`** — `update-roadmap` is the stage that flips it,
  and this stage records results only.
- **The `aborted` fixture is hand-built** — `aidw/state.py` defines `ABORTED` but no workflow
  writes that status today, exactly as `preflight-refused` is reserved because no refusal is
  recorded. The fixture is built from the schema's vocabulary, and Z87 says so.

---

## Non-Goals (NOT implemented)

- ❌ OB1.2's presentation change — `aidw runs list`/`show` and the workflow final status line
  printing `outcome (reason)`; `aidw/cli.py`, `aidw/report.py` and every workflow final-status
  call site are untouched (task prompt, explicit non-goals).
- ❌ OB2.1/OB2.2's `aidw/observability.py` — no SQLite index, no `sync`, no query functions; the
  classifier never reads or writes a DB.
- ❌ No write path and no schema change — `Outcome`/`reason` are never written back into
  `state.json`, `SCHEMA_VERSION` stays 1, and the H0.1 two-writer model is untouched.
- ❌ No vocabulary synonyms — the exact §3.1/§3.2 words, as constants; renaming one amends the
  contract.
- ❌ No PR opened and no commit made — the `/pr` stage owns delivery.
