# Build Results — X3.1: A path-scoped stage must be reachable by the change set that needs it

**Branch:** `04-X3.1`
**Date:** 2026-11-30
**Spec:** `design.md` §8.2 (`aidw implement` — `I3`/`I4`'s `when=WHEN_PATHS_CHANGED` paragraphs), §17 (rows **Z11**/**Z12** and the new row **Z26**), §12.2 (declared-ness and resolved `paths.*` values); roadmap `docs/tasks/04 - Enhancements.md` entry X3.1
**Pull request:** not yet opened — the `/pr` stage records it here once the PR exists

## Summary

**Purpose:** Make a path-scoped stage reachable by the change set that needs it — an explicit
`--from <stage>` now wins over that stage's own `when=WHEN_PATHS_CHANGED`, and `aidw doctor` WARNs
when a repo declares a `when_paths` set that lies wholly inside the stage's own write target.

| Decision | Why it matters |
|----------|---------------|
| The forced-vs-withhold rule is pure and lives in `aidw/verification.py`: `withhold_paths_reason(changed, declared, *, forced=False)` and `declared_path_prefixes(...)` | The roadmap's test list puts the unit test in `tests/test_verification.py`, and the matcher belongs beside the `_excluded`/`normalise_ignore` rule it reuses; the workflow keeps `paths_changed_reason`/`_declared_prefixes` as thin wrappers, so existing callers and tests are unchanged. |
| `forced` returns "run" **before** the change set is inspected; the caller passes `None` for a forced stage | `change_set_paths` costs three read-only `git` spawns, and AGENTS.md notes git spawns dominate suite runtime — a stage the operator already forced must not pay them. |
| Both dispatch paths identify the named stage through the **re-derived plan index** (`from_index`, E4.5b) with the registry name as fallback (`forced_by_from(entry, index)`) | A repo-added stage declared before the named one shifts every later position, so forcing by a registry-name index would force the wrong stage. |
| The override is scoped to `WHEN_PATHS_CHANGED` only — `withhold_tick`/`WHEN_EVIDENCE_GREEN` is untouched | H3.2's fail-closed `I7` tick must not be operator-forcible: `--from update-roadmap` still withholds the tick on red gates. |
| The new doctor check reads the **declared** `when_paths` set only (`entry.when_paths`) | An absent key (the toolkit default) and a declared `["docs/architecture"]` are the same value; the Done-when requires the toolkit default to stay silent, and an explicit `[]` is already WARNed by `_check_architecture_trigger` — no double warning. |
| "Inside" is keyed on the **resolved** `paths.architecture_dir`, and the write target is associated with the stage **through the registry** | Z12's literal-default vs resolved-path split: a repo with a custom `architecture_dir` writes elsewhere, and `WRITE_TARGETS` maps `architecture_dir → "architecture"`, not to the stage id `I4`. |
| `aidw/stage_registry.py` comment only — the `I4` default is documented, not widened | A broader default would be a product literal (§7.1); the comment plus `--from` and the doctor WARN make the existing default reachable and diagnosable. |
| The decision is recorded as **`Z26`** | The roadmap's §17 candidate had no id, `Z25` is 04-X2.1, and `aidw/conventions.md` forbids reusing or renumbering an id. |

**Where it fits in the roadmap:** The next task of Epic X3 ("`aidw implement` reachability") in
`docs/tasks/04 - Enhancements.md`. It builds directly on the two decisions it never reverses —
S1.1/S1.2's `when=WHEN_PATHS_CHANGED` token, its deliberate skip shape and Z12's declared-vs-resolved
path split — and on E4.5b's re-derived `from_index`. It is motivated by the live `mythical-forge`
`04-B4.1` runs, where `I4` self-skipped twice and `I6 pr` was withheld. X3.2 (`--help` must not admit
rejected argument shapes) is the neighbouring task and is not started here.

**Scope:** `aidw/verification.py` (the pure decision and the relocated prefix canonicaliser),
`aidw/workflows/implement.py` (`forced_by_from`, the `forced` parameter through
`withhold_paths_stage`/`withhold_stage`, both dispatch sites), `aidw/stage_registry.py` (the `I4`
trigger comment), `aidw/doctor.py` (the advisory `path-scoped trigger` WARN),
`design.md` (§8.2 and the §17 `Z26` row), and four test modules. It deliberately stops short of
changing `I4`'s default `when_paths`, the `when=` token vocabulary, the path matcher, `aidw/cli.py`,
and of making `--from` bypass `I7`'s `WHEN_EVIDENCE_GREEN` gate or any gate verdict.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/task-prompts/04-X3.1-prompt.md` | Created | The task prompt this change implements (committed on the branch). |
| `aidw/verification.py` | Modified | Adds the pure `withhold_paths_reason(changed, declared, *, forced=False)` decision and `declared_path_prefixes(...)`, with the module docstring naming the path-scoped-stage job (§8.2, Z26). |
| `aidw/workflows/implement.py` | Modified | `paths_changed_reason`/`_declared_prefixes` become thin wrappers over the pure rule; new `forced_by_from(entry, index)`; `withhold_paths_stage(entry, *, forced=...)` skips `change_set_paths` for a forced stage; `withhold_stage(entry, index)` and both dispatch sites (serial `execute`, `--parallel` member filter) pass the plan index. |
| `aidw/doctor.py` | Modified | New `_path_scoped_write_target` + `_check_path_scope_write_target` (advisory WARN `path-scoped trigger`) for a declared `when_paths` set wholly inside the stage's resolved write target. |
| `aidw/stage_registry.py` | Modified | Comment only on the `I4` `when_paths` trigger: what it can and cannot fire on, and that `--from update-architecture` is the reachable path. |
| `design.md` | Modified | §8.2's path-gate rule gains the `--from` override and the doctor self-defeating-shape WARN; §17 gains the `Z26` row. |
| `tests/test_verification.py` | Modified | Tests for the pure decision: forced runs on a non-matching change set, a forced stage does not stop another path-scoped stage withholding, purity (no I/O, no mutation), plus a property test. |
| `tests/test_implement_workflow.py` | Modified | Replays the `04-B4.1` shape then `--resume --from update-architecture`; `--from` naming another stage leaves `I4` withheld; the `--parallel` path; a forced stage never computes the change set; `--from update-roadmap` does not override `WHEN_EVIDENCE_GREEN`; a repo-added stage shifting the plan does not shift which stage is forced. |
| `tests/test_doctor.py` | Modified | The new WARN only for a declared self-defeating set, its message naming stage/target/escape hatch, that it never fails `run_doctor`, and graceful degradation on a broken config. |
| `tests/test_design_doc.py` | Modified | Pins §8.2's naming of the `--from` override and the `Z26` row (matched by task id, not `Z` number). |
| `docs/implementation-results/04-X3.1/build-results.md` | Created | This document, written by the record stage after gating. |

---

## Verification Results

### Top-level verification

All gate commands are the repo's own (`AGENTS.md`, "Gates — run exactly these, and only these"),
run through `aidw gate run <key>` with the scope `--ignore docs/implementation-results --ignore
docs/architecture --ignore docs/tasks --ignore docs/task-prompts`.

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 0.46ms` — gate `install`, tree `56907cdc7780`, 2026-11-30T10:23:36Z |
| Build | `uv build --out-dir <tmp>` | ✅ `Successfully built aidt-1.6.1.tar.gz` and `aidt-1.6.1-py3-none-any.whl` — gate `build`, tree `56907cdc7780`, 2026-11-30T10:23:51Z |
| Test | `uv run --frozen pytest` | ✅ `2603 passed in 45.89s` — cited from gate `suite`, tree `56907cdc7780`, stage `impliment-task`, 2026-11-30T10:13:16Z (same tree and scope; the gate reused rather than re-ran) |
| Doctor | `uv run --frozen aidw doctor` | ✅ `25 checks: 0 failed, 2 warning(s)` — gate `doctor`, tree `56907cdc7780`, 2026-11-30T10:23:43Z. The two warnings are pre-existing/environmental: `git — branch 04-X3.1, dirty working tree` and `mcp config — missing .mcp.json`. The new `path-scoped trigger` check reports `ok — no declared when_paths set lies wholly inside its stage's write target`. |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `11 agent config(s): 0 error(s), 0 warning(s)` — gate `agents`, tree `56907cdc7780`, 2026-11-30T10:23:47Z |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `43 file(s)`; `resolved repo prompts: 0 error(s), 0 warning(s)` — gate `prompts`, tree `56907cdc7780`, 2026-11-30T10:23:45Z |
| Whitespace | `git diff --check` | ✅ clean (no output, exit 0) |

No lint or type-check gate exists in this repository: `AGENTS.md` states pytest is the only
verification and no linter, formatter or type-checker is configured (design §15). There is no
`lint` row to report.

### `uv run --frozen pytest` (full suite)

The suite was recorded once for this tree; per-selection counts were not re-derived, because a
second run of the same suite buys nothing.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 2603 | ✅ Pass (`2603 passed in 45.89s`) — gate `suite`, tree `56907cdc7780`, stage `impliment-task` |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| Pure decision in `aidw/verification.py` (`tests/test_verification.py`: forced runs on a non-matching change set, another path-scoped stage still withholds, purity, property) | ✅ covered by the full-suite run above (not selected separately) |
| `04-B4.1` replay + `--resume --from update-architecture` reaches `I4`, plus the `--parallel` path, the no-change-set short-circuit, the `WHEN_EVIDENCE_GREEN` non-override and the plan-shift case (`tests/test_implement_workflow.py`) | ✅ covered by the full-suite run above (not selected separately) |
| Doctor WARN for a declared self-defeating set, silent for the toolkit default and for a prefix outside the write target, `run_doctor` still exits 0 (`tests/test_doctor.py`) | ✅ covered by the full-suite run above; `uv run aidw doctor` on this repo shows `path-scoped trigger: ok` and no new WARN |
| `design.md` §8.2 names the override and the §17 `Z26` row exists (`tests/test_design_doc.py`) | ✅ covered by the full-suite run above |
| End to end: `aidw implement <prompt> --resume --from update-architecture` runs `I4` on a change set that does not touch `docs/architecture` and records it `succeeded` | ❌ **unverified** — requires a real Pi model invocation; `AGENTS.md` forbids a test invoking one and this record stage runs no model. The behaviour is pinned by the replayed `tests/test_implement_workflow.py` case in the full-suite run above, not exercised live here. |

---

## Deviations observed during recording

- **The suite gate was reused, not re-run** — the implement stage had already recorded a passing
  `suite` gate for tree `56907cdc7780` with the same declared scope, so `aidw gate run suite`
  printed `reused: … (2603 passed in 45.89s)` and exited 0. The row cites that origin. All other
  gates were run here.
- **`uv build` is not in the repo's gate list** — the configured template's Build row names
  `uv build --out-dir <tmp>`, so it was run (into a `mktemp -d`) as the packaging check; the repo's
  own `AGENTS.md` gate list has no separate build command.

---

## Non-Goals (NOT implemented)

- ❌ X3.2 — `--help` must not admit rejected argument shapes: `aidw/cli.py` help text and argument
  parsing are untouched (task prompt, "Explicit non-goals").
- ❌ `I4`'s default `when_paths`, the `when=` token vocabulary and the path matcher are unchanged;
  the trigger keeps its self-defeating default (documented by the new comment, made reachable by
  `--from` and diagnosable by the doctor WARN).
- ❌ `--from` never bypasses `I7`'s `WHEN_EVIDENCE_GREEN` gate or any gate verdict (`withhold_tick`
  is untouched).
- ❌ No edits to `docs/workflow-stages.md`, `docs/target-repo-config.md` or `docs/schema/` — no stage
  structure, config key or token changes, so their drift checks stay green with no edits.
- ❌ No new surface: no stage id, `when=` token, config key, `paths.*` key, state-schema field,
  prompt file or agent id; `STAGE_IDS`, `REQUIRED_PROMPTS` and the `--dry-run` plan output stay
  byte-identical.
- ❌ No pull request opened, nothing committed or pushed by this record stage — `/pr` owns delivery.
