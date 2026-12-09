# Build Results — 04-X5.2: A rejected fix iteration must not strand its child in `Status: in progress`

**Branch:** `04-X5.2`
**Date:** 2026-12-09
**Spec:** `docs/specs/04-workflows.md` §8.4 (the failed-batch strand and its operator-run recovery); `docs/specs/08-decisions.md` §17 Z102 (the settled mechanism, and its amendment of Z20's "`start --issue` is the recovery"); `docs/specs/03-gates-and-prompts.md` §7.2 (frozen comment bodies/labels and the strict-`==` comparison contract, untouched)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Give the operator a supported recovery — `review_followup.py unstart --pr <n> --issue <m>` — for the child a rejected fix batch strands `OPEN` carrying the exact `Status: in progress` comment, so a later `aidw fix --pr <n>` can offer that child again instead of converging with `iterations: 0` and nothing to fix.

| Decision | Why it matters |
|----------|---------------|
| The recovery is a new subcommand (`COMMANDS` gains `unstart`, `cmd_unstart` mirrors `cmd_close`), not a loop behaviour and not a marker change (Z102(1)/(2)) | Clearing mid-loop would re-expose the just-rejected child to the same run's next `select` in native order — a re-fix loop until `--max-iterations` — and moving the marker would orphan every marker already on an open PR |
| The delete is keyed on the numeric comment `id` from `list_comments`, never on a re-derived body guess; the match stays strict `==` on the body (`logic.unstart_plan` over `logic.IssueComment`) | The frozen §7.2 contract and `constants.STATUS_IN_PROGRESS` stay byte-identical, and a prose comment that merely mentions the status is never deleted |
| `gh.py` gains its one comment delete — `delete_comment` running `gh api --method DELETE repos/{repo}/issues/comments/{id}` through `proc.run` as an argument array | `gh issue comment` has no `--delete` flag; the REST endpoint is the only shell-free route, and it is the same call the README's manual fallback documents |
| `--issue` is required and is the only selector (`find_child`, never `resolve_target`/`select_first_available`) | The stranded child is in flight, not first-available, so selection would return nothing or demand the override — the reason `cmd_close` exists |
| One named child per invocation, `--dry-run` prints a `wouldDelete` plan and writes nothing, a marker-less child is `NO_STATUS_IN_PROGRESS` exit 0, and a marker that survives the re-read is exit 1 | The recovery is idempotent rather than a refusal, and an exit-0 `gh` call is not evidence the write happened (the O1 precedent, as in `apply_close`) |
| `aidw/workflows/fix.py` gains no clearing call site and `constants.py` is untouched | The stop/close ordering (deferred close only after `run_commit` proves the push, `_phase_post_loop` only after `head_sha`) and the frozen literals stay proven by the diff, not by an edit |

**Where it fits in the roadmap:** Phase 04 (Enhancements), the `X5` review-follow-up epic, immediately after X5.1 — which shipped the scoped review identity (Z98/Z99/Z100) this recovery operates beside. It implements Z102, settled by this task's preflight (`docs/implementation-results/04-X5.2/preflight-report.md`, verdict READY, spec committed as PR #283). X6.1 (resume hints naming a working path) is the next entry and is deliberately not started here.

**Scope:** The change adds the pure rule (`logic.IssueComment`, `logic.UnstartPlan`, `logic.parse_comments`, `logic.unstart_plan`, `COMMANDS`), the one write helper (`gh.delete_comment`), the subcommand (`review_followup.py:cmd_unstart` plus its `--help` text), the script README's `unstart` usage line and hand-run `gh api --method DELETE` fallback, the Z102 implementation note appended to the same §17 row, and the tests (`tests/test_logic.py` plan/parser table, the new sibling `tests/test_unstart.py` command suite, and the rejected-iteration/recovery pair in `tests/test_fix_workflow_revision_loop.py`). It deliberately stops short of any loop clearing (`fix.py` byte-unchanged), any marker/label migration or run-scoped marker identity, any auto-close/auto-reopen, any `--all` form, and any stage, config, schema, inventory or exit-code change — `docs/specs/workflow-stages.md` needs no edit (`F1`'s agent, prompt, arguments, condition and context are unchanged).

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/implementation-results/04-X5.2/04-X5.2-prompt.md` | Created | The task prompt for this task, written by `prompt-to-fix` from the preflight report |
| `docs/implementation-results/04-X5.2/build-results.md` | Created | This document — the recorded gate outcomes for this tree |
| `prompts/scripts/review-followup/tests/test_unstart.py` | Created | The `unstart` command suite over an in-memory `FakeGithub`: delete + confirmation, duplicate markers, availability restored, idempotent no-op, prose mention never deleted, missing `--issue`/`--pr`, `--all` refused, non-child refused, `--issue`-alone resolution, `--dry-run` writes nothing, the shell-free `delete_comment` argv, and a delete that did not survive the re-read exiting 1 |
| `prompts/scripts/review-followup/logic.py` | Modified | Adds `UNSTART_ACTION_DELETE`/`UNSTART_ACTION_NOOP`, the `IssueComment` and `UnstartPlan` records, the fail-closed `parse_comments` and the pure `unstart_plan` (strict `==` on the frozen body, in `list_comments` order); `COMMANDS` gains `unstart` |
| `prompts/scripts/review-followup/gh.py` | Modified | Adds `delete_comment`, the one comment delete: `gh api --method DELETE repos/{repo}/issues/comments/{comment_id}` through `proc.run`, keyed on the numeric id `list_comments` returned |
| `prompts/scripts/review-followup/review_followup.py` | Modified | Adds `cmd_unstart` (mirroring `cmd_close`: `--issue` required and the only selector, `assert_processable`, no-op exit 0, `--dry-run` plan, print child + cleared comments, post-delete re-read failing exit 1), its dispatch in `main`, and the usage/notes text naming both `--issue`-required exceptions |
| `prompts/scripts/review-followup/README.md` | Modified | Documents the `unstart` usage line beside the other subcommands, its one-named-child/idempotent/`--issue`-alone semantics, and the hand-run `gh api --method DELETE repos/{owner}/{repo}/issues/comments/<comment_id>` last-resort fallback; updates the module/test table rows |
| `prompts/scripts/review-followup/tests/test_logic.py` | Modified | Adds the `unstart_plan` table (exact marker by id, duplicated marker, no-op without an exact marker, agreement with the availability rule, purity) plus a pinned-seed property run, and the `parse_comments` fail-closed cases with `test_parses_an_unstart_invocation` |
| `tests/test_fix_workflow_revision_loop.py` | Modified | Adds the pair `test_a_rejected_iteration_strands_its_children_and_unstart_re_exposes_them`: a rejected batch records no `closed_issues` and its children's next `select` returns `EXIT_NONE_AVAILABLE`; after the real `logic.unstart_plan` clears the marker the next run offers the child again and closes it after the push |
| `docs/specs/08-decisions.md` | Modified | §17 Z102 gains the implementation note appended to the same row (what shipped, the four prompt-fixed readings, and the evidence), because the decision is implemented, not re-decided; no row is renumbered or folded |

---

## Verification Results

Every row is an observation of the current working tree of `04-X5.2` — commits plus uncommitted work — tree id **`7c9b7404c489`**, recorded through this run (`aidw gate run <key> -- <command>`) with the scope `--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks`. A row marked *reused* is this run's own recorded observation of this same content, cited with its origin (key, tree, stage, timestamp) rather than bought a second time; nothing here is copied from another document or from an earlier run against different content.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 3ms` — `passed: gate 'sync' passed for tree 7c9b7404c489 at 2026-12-09T03:31:28Z by stage 'record-implementation-results'` (ran here); `uv.lock` untouched |
| Lint | *(no lint command)* | ➖ not applicable — this repo configures no linter, formatter or type-checker (`AGENTS.md` "Gates — run exactly these, and only these"; `docs/specs/07-quality.md` §15: pytest is the only verification) |
| Build | `uv build --out-dir <tmp>` | ✅ Built `aidt-2.1.3.tar.gz` and `aidt-2.1.3-py3-none-any.whl`; `passed: gate 'build' passed for tree 7c9b7404c489 at 2026-12-09T03:31:31Z by stage 'record-implementation-results'` (ran here) |
| Test | `uv run --frozen pytest` | ✅ **`3603 passed in 58.67s`** — *reused*: `gate 'suite' passed for tree 7c9b7404c489 at 2026-12-09T03:30:53Z by stage 'update-traceability'`, re-confirmed by `aidw gate run suite` for this stage without re-running |
| Doctor | `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)` — warnings only: branch `04-X5.2`, dirty working tree; missing `.mcp.json`; `passed: gate 'doctor' passed for tree 7c9b7404c489 at 2026-12-09T03:31:37Z by stage 'record-implementation-results'` (ran here) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)`; `passed: gate 'agents' passed for tree 7c9b7404c489 at 2026-12-09T03:31:37Z by stage 'record-implementation-results'` (ran here) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)`; `passed: gate 'prompts' passed for tree 7c9b7404c489 at 2026-12-09T03:31:38Z by stage 'record-implementation-results'` (ran here) |
| Whitespace | `git diff --check` | ✅ exit `0`, no output (ran here) |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3603 | ✅ Pass (`3603 passed in 58.67s`) — `gate 'suite'`, tree `7c9b7404c489`, stage `update-traceability`, 2026-12-09T03:30:53Z, reused for this stage |

No subset row is reported: the task prompt's test families
(`prompts/scripts/review-followup/tests/test_logic.py`, the new
`prompts/scripts/review-followup/tests/test_unstart.py`, `tests/test_fix_workflow_revision_loop.py`,
`tests/test_baseline_verbatim_golden.py`, `prompts/scripts/review-followup/tests/test_github_config.py`,
`tests/test_fix_workflow_commit_push_close.py`) all ran inside that single full-suite invocation
(`pyproject.toml` `testpaths = ["tests", "prompts/scripts/review-followup/tests"]`), and no subset
was re-run to manufacture a count for its own row.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| Pure `unstart` rule and its parser — `prompts/scripts/review-followup/tests/test_logic.py` | ✅ covered by the full suite above (`3603 passed`, tree `7c9b7404c489`, 2026-12-09T03:30:53Z); no separate invocation run |
| `unstart` command: delete + confirmation, idempotent no-op, `--all` refused, fail-closed re-read — `prompts/scripts/review-followup/tests/test_unstart.py` | ✅ covered by the full suite above; no separate invocation run |
| The rejected-iteration/recovery pair — `tests/test_fix_workflow_revision_loop.py` | ✅ covered by the full suite above; no separate invocation run |
| Frozen contracts stay green with no edit — `tests/test_baseline_verbatim_golden.py`, `prompts/scripts/review-followup/tests/test_github_config.py` | ✅ covered by the full suite above; neither file appears in `git status`, so the marker templates, labels, exact comment bodies and the `AIDW_REVIEW_FOLLOWUP_CONFIG` handoff are byte-identical |
| `aidw/workflows/fix.py` unchanged and the close ordering intact — `git diff main -- aidw/workflows/fix.py` empty, `tests/test_fix_workflow_commit_push_close.py` | ✅ no diff for `fix.py` (`constants.py` likewise unmodified); the ordering cases passed inside the full suite above |
| `uv run aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)` (gate `agents`, tree `7c9b7404c489`, 2026-12-09T03:31:37Z, ran here) |
| `uv run aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)` (gate `prompts`, tree `7c9b7404c489`, 2026-12-09T03:31:38Z, ran here) |

---

## Deviations observed during recording

- **`prompts/scripts/review-followup/tests/test_close.py` was not touched; a sibling `test_unstart.py` was created instead** — the task prompt's Tests section explicitly permits "`test_close.py` (or a sibling `test_unstart.py` with the same in-memory `FakeGithub`)", and the Deliverables list is what named `test_close.py`. The §17 Z102 row records the sibling as "the one path this row did not name when it was written".
- **The change set is uncommitted** — `git log main..HEAD` contains only the task-prompt commit `7c5d65d`; every implementation file above is working-tree state (`git status --short`), which is why the tree id was taken over the working tree, not over a commit.
- **`uv sync` and `uv build` are not in this repo's `AGENTS.md` gate list** — the template's Install/Build rows were filled from the repository's standard install and packaging commands (`uv sync --frozen`, `uv build --out-dir <tmp>`), while the five gated commands remain exactly the ones `AGENTS.md` names.
- **No gate failed and nothing was unverified** — no row is marked unverified in this recording.

---

## Non-Goals (NOT implemented)

- ❌ X6.1 (resume hints naming a working path) — not started (task prompt, Explicit non-goals)
- ❌ Marker/label migration and the rejected options — run-scoped marker identity, a label replacing the marker, "unavailable only for this record's child" (task prompt; Z102(1), `docs/migration/EXTRACTION.md` §9)
- ❌ Auto-close/auto-reopen — ruled out by Z20, kept by Z102; no close/reopen path was added (task prompt)
- ❌ Loop clearing at rejection or at convergence/post-loop — the rejected decision-2 option; `_phase_round_publish`/`_phase_post_loop` were not taught to clear markers (task prompt; Z102(2))
- ❌ No `--all` form — one invocation touches one named child (Z102(3))
- ❌ No stage, `when=` token, config key, JSON-schema node, gate outcome or exit-code change; `docs/specs/workflow-stages.md` and `prompts/fix-next-review-followup.md` were not edited (task prompt, Gate impact)
- ❌ No commit, push or pull request — the `/pr` stage owns delivery
