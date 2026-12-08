# Build Results — 10-OB1.2: Use the taxonomy in `aidw runs list`/`show` and the workflow final status line

**Branch:** `10-OB1.2`
**Date:** 2026-12-07
**Spec:** `docs/specs/run-observability.md` §2, §3.1, §3.3, §6.5, §8, §11 AC-6, §12; `docs/specs/05-run-state.md` §9.3; `docs/specs/06-configuration.md` §14; `docs/specs/08-decisions.md` §17 (Z87, Z88, Z91)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Put the derived outcome taxonomy on the two presentation surfaces the design names —
`aidw runs list`/`show` and every `state.json`-writing workflow's terminal exit — so operators
read one `outcome (reason)` vocabulary instead of six bare `status` words and six ad-hoc
`… complete` lines.

| Decision | Why it matters |
|----------|---------------|
| One formatter, `aidw/report.py:outcome_line`, renders `outcome` bare when `Outcome.reason is None` and `outcome (reason)` otherwise (Z88(a)) | `succeeded`/`running` print bare while `aborted (aborted)`/`interrupted (interrupted)` keep the redundant-looking parenthetical; no surface can invent a "reason differs from outcome" exception or word the same outcome differently |
| `runs list`/`show` take `lock_held` from a new read-only `aidw.lock.is_held` probe, and only for a `running` record (Z88(b)) | A live run must print `running` while a dead one prints `interrupted (interrupted)`; the probe opens the existing lock `O_RDONLY` and makes one non-blocking `flock` attempt, so it never calls `acquire` and never creates or truncates a lock file — the views stay read-only (§2, §6.5) |
| `final_status_line(state)` is printed once from each driver's post-lock `finally`, from the state the terminal `save(...)` wrote (Z88(c), Z91(a)) | Each workflow has several terminal `return`s; one call site cannot drift, and classifying the in-memory terminal state avoids the trap of printing `interrupted (interrupted)` for a run that actually succeeded |
| The six existing `… complete` / stderr terminal lines are byte-identical and the new `status:` line is additive | No operator- or script-parsed wording moves; the change is printed strings plus the one read-only probe, no state write |
| The chain engine is untouched | `chain.json`/`ChainRecord` is not a `RunState`, its output rows are pinned by Z67, and `classify_run` does not accept it |

**Where it fits in the roadmap:** Phase 10 (Run observability), epic OB1 (the derived failure
taxonomy). It consumes 10-OB1.1's pure `classify_run`/`Outcome` and the `status` vocabulary in
`docs/specs/05-run-state.md` §9.3; OB2's SQLite index and OB3–OB6's `runs summary|stats|failures`
views depend on this task's one-formatter rule and on `is_held` already existing.

**Scope:** Printed strings in `aidw/report.py`, `aidw/cli.py` and the six `state.json`-writing
workflows, plus the read-only `aidw/lock.py:is_held`; the pinned-string tests are re-baselined
beside their unchanged `… complete`/stderr pins, and `docs/specs/08-decisions.md` §17 gains Z91.
`state.json`'s bytes, its writers and `SCHEMA_VERSION` (1) are unchanged. It deliberately stops
short of the SQLite index (`aidw/observability.py`), the `runs summary|stats|failures|sync`
commands and `--json` flags, and the chain engine. One terminal exit — an I6 `pr` stage failure in
`aidw/workflows/implement.py:_phase_pr` that records no terminal status — stays classified
`interrupted (interrupted)` and is reported in Z91 as a deferred state-writer fix, not special-cased
inside a renderer.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/implementation-results/10-OB1.2/10-OB1.2-prompt.md` | Created | The task prompt for this task, written by the preflight stage |
| `aidw/report.py` | Modified | Adds `outcome_line(outcome)` and `final_status_line(state)`; module docstring records the one-formatter rule |
| `aidw/lock.py` | Modified | Adds the read-only `is_held(state_root, worktree)` flock probe |
| `aidw/cli.py` | Modified | `runs list`/`show` print `outcome_line` via `_run_outcome`, which supplies `lock_held` from `is_held` for `running` records only |
| `aidw/workflows/prompt.py` | Modified | Prints `final_status_line(state)` from the post-lock `finally` on non-dry-run terminal exits |
| `aidw/workflows/implement.py` | Modified | Same final-status line at the driver's exit edge |
| `aidw/workflows/review.py` | Modified | Same final-status line at the driver's exit edge |
| `aidw/workflows/fix.py` | Modified | Same final-status line at the driver's exit edge |
| `aidw/workflows/approve.py` | Modified | Same final-status line at the driver's exit edge |
| `aidw/workflows/preflight.py` | Modified | Same final-status line at the driver's exit edge |
| `tests/test_report.py` | Modified | Pins every §3.3 table cell, `final_status_line` per terminal outcome, and the seeded no-mutation property |
| `tests/test_lock.py` | Modified | Pins `is_held`'s read-only contract: absent/unheld/held answers, foreign holder, nothing created or truncated, holder still holds after the probe |
| `tests/test_cli.py` | Modified | Pins `runs list`/`show` wording, the live/dead `running` split from a real lock, and that both commands write nothing |
| `tests/test_runs.py` | Modified | Pins the `runs list` outcome column against the real state root |
| `tests/test_approve_workflow.py` | Modified | Adds the `status:` line beside the unchanged `approve-followups complete`/denied-gate pins |
| `tests/test_prompt_workflow_preflight.py` | Modified | Adds the success/failure/block `status:` pins |
| `tests/test_prompt_workflow_cited_specs.py` | Modified | Pins the dry-run negative (no `status:` line) |
| `tests/test_prompt_workflow_phases.py` | Modified | Re-baselines `DRIVER_LINE_BUDGET` 80 → 85 for the new call site |
| `tests/test_implement_workflow_pr_and_tick.py` | Modified | Adds success/block/failure `status:` pins |
| `tests/test_implement_workflow_preflight.py` | Modified | Pins the dry-run negative |
| `tests/test_review_workflow.py` | Modified | Adds success/block/failure `status:` pins and re-baselines its inline driver budget 60 → 65 |
| `tests/test_fix_workflow_revision_loop.py` | Modified | Adds the success `status:` pin |
| `tests/test_fix_workflow_commit_push_close.py` | Modified | Adds the failure/block `status:` pins |
| `tests/test_fix_workflow_preflight.py` | Modified | Pins the dry-run negative |
| `tests/test_preflight_workflow.py` | Modified | Adds success/block `status:` pins and the dry-run negative |
| `docs/specs/08-decisions.md` | Modified | §17 gains row Z91 recording the implementation, the three settled call-site/probe choices, the two re-baselined driver budgets and the deferred `implement._phase_pr` exit |

---

## Verification Results

Every row is an observation against the current working tree of `10-OB1.2`, tree id
**`d2126458ded1`**, recorded through the run (`aidw gate run <key> -- <command>`) with the scope
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks`. Nothing
here is copied from another document.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 1ms`, exit `0`; `uv.lock` untouched |
| Lint | *(no lint command)* | ➖ not applicable — this repo configures no linter, formatter or type-checker (`AGENTS.md`; `docs/specs/07-quality.md` §15: pytest is the only verification) |
| Build | *(no build command)* | ➖ not applicable — `uv build` is not one of this repo's gate commands (`AGENTS.md` "Gates — run exactly these, and only these") |
| Test | `uv run --frozen pytest` | ❌ **`1 failed, 3475 passed in 60.47s (0:01:00)`** — `tests/test_design_doc.py::test_z87_decision_row_records_the_carve_out`; `failed: gate 'suite' failed for tree d2126458ded1 at 2026-12-07T21:22:27Z by stage 'record-implementation-results'` (ran here) |
| Doctor | `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)`; `passed: gate 'doctor' passed for tree d2126458ded1 at 2026-12-07T21:22:51Z by stage 'record-implementation-results'` (ran here) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)`; `passed: gate 'agents-validate' passed for tree d2126458ded1 at 2026-12-07T21:22:51Z by stage 'record-implementation-results'` (ran here) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)`; `passed: gate 'prompts-check' passed for tree d2126458ded1 at 2026-12-07T21:22:52Z by stage 'record-implementation-results'` (ran here) |
| Whitespace | `git diff --check` | ✅ exit `0`, no output (ran here); `git diff --check main...HEAD` also exit `0` |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3476 | ❌ Fail (`1 failed, 3475 passed in 60.47s (0:01:00)`) — gate `suite`, tree `d2126458ded1`, stage `record-implementation-results`, 2026-12-07T21:22:27Z (ran here) |

No per-file row is reported: the failure is a single pre-existing pin, and the prompt files'
counts are not separately re-run to manufacture them — the full-suite invocation is the only
execution of the suite in this stage.

> **Amended after the merge with `main` (PR #273).** The failure above was `main`'s, not this
> change set's: PR #273 restored the dropped §17 spec-gap row as **Z89** and added **Z90** (I6's
> PR postcondition), and this branch renumbered its own row to **Z91** while merging. The suite
> is now green in this worktree: `uv run --frozen pytest` → `3478 passed in 72.78s`. The rows
> that this stage recorded as ❌ or `unverified` keep their original verdicts — they describe
> that stage's evidence, not this one — and the green full suite now covers every assertion
> they name.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `tests/test_report.py` — every §3.3 table cell, `final_status_line` per terminal outcome, bare `succeeded`, no-mutation property | ❌ **unverified** — no separate subset run: the prompt forbids re-running a subset for its own row, and the full-suite output does not carry a per-file count. The full suite's single failure is outside this file (the file's assertions did not appear in the failure summary) |
| `tests/test_lock.py` — read-only probe (absent/unheld/held), nothing created or truncated, holder still holds | ❌ **unverified** — same reason: not isolated by the single full-suite invocation |
| `tests/test_cli.py` + `tests/test_runs.py` — `list`/`show` wording, live/dead `running`, no writes | ❌ **unverified** — same reason |
| Each workflow suite's new `status:` pins on success/failure/block with the old `… complete` pin unchanged | ❌ **unverified** — same reason |
| No `state.json`/lock write path and no schema change | ✅ established from the change set (`git diff --stat`, `git status`), not from a gate: `SCHEMA_VERSION` and every state writer are untouched; the only library additions are renderers and the read-only probe |
| The pre-existing failing pin was unrelated to this change set | ✅ At recording time `tests/test_design_doc.py` and the `docs/specs/08-decisions.md` §17 file were byte-identical to `main` (the branch diff only appended this task's row); the test looks for the phrase "a later round's `resolved` verdict" in a §17 row, and neither `main` nor this tree had one. Commit `1b24aa8` records the same failure at `main` HEAD `a14d6a1` and traces it to commit `9dc1965`'s merge resolution dropping the original Z87 spec-gap row. **Amended after the merge with `main`:** PR #273 restored that row as **Z89** and added **Z90** (I6's PR postcondition), so the pin is green here under its new name `test_z89_decision_row_records_the_carve_out` and this task's own row is **Z91** |

---

## Deviations observed during recording

- **Pre-existing suite failure recorded, not fixed here** — `tests/test_design_doc.py::test_z87_decision_row_records_the_carve_out` failed identically on `main`: the original Z87 spec-gap carve-out row (added by `6162152`) was absent from §17, and the classifier row from 10-OB1.1 occupies Z87. Restoring the dropped row needed a decision-id renumbering, which `docs/aidw/conventions.md` forbids inside another task, so the gate was recorded as ❌ and left untouched. **Resolved by the merge with `main`:** PR #273 restored the row as Z89, added Z90 and renamed the pin, and this branch's own row became Z91; the suite is green again.
- **Two structural pins moved with the new call site** — `tests/test_prompt_workflow_phases.py`'s `DRIVER_LINE_BUDGET` 80 → 85 and `tests/test_review_workflow.py`'s inline driver budget 60 → 65, recorded in Z91. No stage id, `when=` token, config key, prompt file, agent id, checker or CI gate moved.

---

## Non-Goals (NOT implemented)

- ❌ OB2.1's `aidw/observability.py` SQLite index, `sync`, `last_sync_at` and DB path (task prompt, "Explicit non-goals")
- ❌ OB3.1/OB3.2's `aidw runs summary|stats|failures|sync` commands and `--json` on `list`/`show` (task prompt, "Explicit non-goals")
- ❌ The chain engine's final status line — `aidw/workflows/chain.py`, `ChainRecord`, `chain.json` are untouched (task prompt; Z88(c), Z67)
- ❌ Any change to `state.json`'s schema, its writers or `SCHEMA_VERSION` (stays 1) (task prompt, "Explicit non-goals")
- ❌ A terminal status write for the I6 `pr`-stage failure in `implement._phase_pr`; it stays `interrupted (interrupted)` and is deferred in Z91 (task prompt guard; Z88's no-state-change rule)
- ❌ No commit, push or pull request from this stage — the `/pr` stage owns delivery (this prompt's non-goals)
