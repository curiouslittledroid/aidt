# Build Results — 04-X3.2: `--help` must not admit the argument shapes that are rejected

**Branch:** `04-X3.2`
**Date:** 2026-11-30
**Spec:** design.md §§2, 9.4, 13, 14, 17
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Close the five operator-visible mismatches between what `aidw`'s help text accepts and what its CLI actually does — global-option discoverability, the `implement` id form, worktree-first `--from-prompt` resolution, the `exec --dry-run` `[planned]` label, and `--resume` transparency about which run it adopted.

| Decision | Why it matters |
|----------|---------------|
| One `GLOBAL_OPTIONS` table rendered as each subcommand's `epilog` | Every subcommand's help is generated from the options `_main` actually declares, so the footnote cannot drift from the real global block (§14). |
| Misplaced-global-option diagnosis as a pre-dispatch, pure `argv` rule on the CLI group | Click raises its bare "No such option" inside the invoked subcommand, where the group can no longer add context; a pre-dispatch rule can name the corrected form and exit 2 without running anything. |
| `implement`'s `{phase} {epic} {task}` id form derived at the CLI layer via `task_prompt_argument` | Keeps the existing single-positional path form and its call sites intact while making the sibling-consistent id form plan byte-identically. |
| `--from-prompt` resolved through the shared, made-public `implement.resolve_prompt_argument` against the **planned** worktree path | A relative path resolves where the flag is meant to work (the task worktree), and validation precedes `git.add_worktree`/lock/`create_run`, so a bad path leaves no worktree, branch or run behind. |
| `exec --dry-run` renders `[planned]` by replacing the returned record's status, not by changing `run_stage(dry_run=True)` | Keeps Z14's shared dry-run contract and the other workflows' `[succeeded] (planned)` plan lines; only `exec` is prompt-fixed to change. |
| One pure `state.resume_line` for both workflows, workflow-filtered selection unchanged | The printed rule makes the adoption visible; replacing the filtered lookup with `latest_for_branch` is exactly the failure the line prevents. |

**Where it fits in the roadmap:** X3.2 sits in phase 04's "Enhancements" epic and follows X3.1 (`--from <stage>` override), whose `withhold_stage`/`forced_by_from` machinery this task deliberately leaves untouched. It is the last of the CLI-honesty fixes: no stage id, `when=` token, config key, `paths.*` key, prompt file or agent id moves, so `STAGE_IDS`, `REQUIRED_PROMPTS` and `REQUIRED_SCRIPTS` stay byte-identical and no downstream task depends on a changed catalog.

**Scope:** `aidw/cli.py` (help footnote, misplacement rule, id form, `exec` plan label, `runs --help` grammar), `aidw/workflows/prompt.py` and `aidw/workflows/implement.py` (worktree-first `--from-prompt`, resume line, public resolver), `aidw/state.py` (`resume_line`), `design.md` (§§9.4, 14, 17 decision row `Z27`) and four test files. It stops short of wiring `aidw runs resume <run-id>` into a real resume, keeps `runs resume` a documented stub, and adds no new stage, token, config key or prompt.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `tests/test_runs.py` | Created | Pins `--resume` adoption of the workflow-matching `implement` run over a newer sibling `exec` run, the shared adoption-line rule, and the run-id grammar in `runs --help`. |
| `aidw/cli.py` | Modified | Adds the `GLOBAL_OPTIONS` epilog table, the pure `misplaced_global_option` pre-dispatch rule, the pure `task_prompt_argument` id-form mapping, the `exec`-scoped `[planned]` label, and the `runs --help` grammar note. |
| `aidw/state.py` | Modified | Adds the pure `resume_line(run_id, workflow, branch)` helper naming both the adopted run and its selection rule; `latest_for_branch` is unchanged. |
| `aidw/workflows/implement.py` | Modified | Publishes `_resolve_prompt_argument` as `resolve_prompt_argument`, shares it with the `implement` id form, and prints `resume_line` on adoption. |
| `aidw/workflows/prompt.py` | Modified | `--from-prompt` now validates against the pure planned worktree path (`workspace_root / branch`) before any locate/lock/`create_run`, exits 2 for paths outside both roots, and uses `resume_line`; `canonical_prompt_rel` backs `default_rel`. |
| `design.md` | Modified | §9.4 states the worktree-first `--from-prompt` rule and its validate-before-create ordering, §14 documents the "Global options" block, the `implement` id form, the `[planned]` label and the run-id grammar, and §17 appends decision row `Z27`. |
| `tests/test_cli.py` | Modified | The five literal-argv reproducers (global option before/after the subcommand, id form vs path form, `exec --dry-run` label), the help-footnote sweep, the purity property for the argument and misplacement rules, and re-baselined help pins. |
| `tests/test_prompt_workflow.py` | Modified | Worktree-first `--from-prompt` resolution cases, the three-shape single-rule property, the outside-both-roots refusal, and the re-baselined `--from-prompt` fixture and blocked-run ordering pin. |
| `tests/test_design_doc.py` | Modified | Pins exactly one §17 row matching `04-X3.2`, §9.4's worktree-first rule, and §14's help block, id form and run-id grammar. |
| `docs/task-prompts/04-X3.2-prompt.md` | Created (earlier commit) | The task prompt for this task; committed on the branch before implementation, not an implementation artefact. |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass — `Checked 19 packages in 0.49ms` (gate `install`, tree `0af2de35741d`, stage `record-implementation-results`, 2026-11-30T12:06:02Z) |
| Build | `uv build --out-dir <mktemp -d>` | ✅ Pass — `aidt-1.6.1.tar.gz` and `aidt-1.6.1-py3-none-any.whl` built (gate `build`, tree `0af2de35741d`, 2026-11-30T12:06:05Z) |
| Test | `uv run --frozen pytest` | ✅ Pass — `2645 passed in 48.20s` (gate `suite`, tree `0af2de35741d`, stage `record-implementation-results`, 2026-11-30T12:06:56Z) |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass — `25 checks: 0 failed, 2 warning(s)` (gate `doctor`, tree `0af2de35741d`, 2026-11-30T12:07:00Z) |
| Agents validate | `uv run aidw agents validate --strict` | ✅ Pass — `11 agent config(s): 0 error(s), 0 warning(s)` (gate `agents-validate`, tree `0af2de35741d`, 2026-11-30T12:07:01Z) |
| Prompts check | `uv run aidw prompts check` | ✅ Pass — `resolved repo prompts: 0 error(s), 0 warning(s)` (gate `prompts-check`, tree `0af2de35741d`, 2026-11-30T12:07:02Z) |
| Whitespace | `git diff --check` | ✅ Pass — no output (clean) |
| Lint | — | not configured — this repo's gate list (`AGENTS.md` "Gates — run exactly these, and only these", design.md §15) names no linter, formatter or type-checker |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 2645 | ✅ Pass (`2645 passed in 48.20s`) |
| `tests/test_cli.py` (reproducers, help footnote, purity) | included above | ✅ Pass — covered by the single full-suite run; no separate invocation was made, so no per-file count is reported |
| `tests/test_runs.py` (new: adoption line, selection rule, run-id grammar) | included above | ✅ Pass — covered by the single full-suite run; no separate invocation was made |
| `tests/test_prompt_workflow.py` (`--from-prompt` resolution, ordering) | included above | ✅ Pass — covered by the single full-suite run; no separate invocation was made |
| `tests/test_design_doc.py` (§9.4, §14, single §17 row) | included above | ✅ Pass — covered by the single full-suite run; no separate invocation was made |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| Every `aidw <cmd> --help` contains a "Global options" block | ✅ covered by `tests/test_cli.py::test_every_subcommand_help_appends_the_global_options_block` in the passing full suite |
| Misplaced global option names the correct form and exits 2 | ✅ covered by `tests/test_cli.py::test_reproducer_a_global_option_after_the_subcommand_names_the_correct_form` and `::test_reproducer_every_global_spelling_after_the_subcommand_is_diagnosed` |
| `implement <phase> <epic> <task>` plans the same stages as the path form | ✅ covered by `tests/test_cli.py::test_reproducer_implement_accepts_the_id_form_and_plans_the_same_stages` |
| `exec --dry-run` prints `[planned]`, never `[succeeded]` | ✅ covered by `tests/test_cli.py::test_reproducer_exec_dry_run_renders_the_plan_label` |
| `--from-prompt` resolves worktree-first; unresolvable exits 2 with no side effect | ✅ covered by `tests/test_prompt_workflow.py::test_from_prompt_resolves_a_relative_path_from_the_task_worktree` and `::test_from_prompt_refuses_a_path_outside_both_roots` |
| `--resume` names the adopted run and its rule | ✅ covered by `tests/test_runs.py::test_resume_adopts_the_implement_run_not_a_newer_exec_run_for_the_branch` and `::test_the_adoption_line_is_one_rule_for_every_workflow` |
| Purity of the resolution/argument rules | ✅ covered by the property tests in `tests/test_cli.py` and `tests/test_prompt_workflow.py` |
| `STAGE_IDS` / `REQUIRED_PROMPTS` / `REQUIRED_SCRIPTS` unchanged | ✅ `uv run aidw prompts check` and `uv run aidw agents validate --strict` pass with 0 errors; no file in `prompts/` or `agent-configs/` is in the change set |

---

## Deviations observed during recording

- **No lint gate** — the workflow's generic gate block names `lint`, but this repo configures no linter (AGENTS.md "Gates — run exactly these, and only these"; design.md §15). The row is recorded as "not configured" rather than run or invented.
- **No build gate in the repo's own gate list** — `uv build` was run into a `mktemp -d` directory as the template's Build row requires; the repository's conventions name no build command.
- **Per-file test counts not reported** — the task's tests live in files covered by the single full-suite invocation; the recording rules forbid re-running a subset for a count, so those rows cite the full-suite result instead.

---

## Non-Goals (NOT implemented)

- ❌ Wiring `aidw runs resume <run-id>` into a real resume — §14 lists it, but finding #5 asks only for the run-id grammar in `runs --help` and the workflow `--resume` selection line; `runs resume` stays a stub (task prompt "Explicit non-goals").
- ❌ Anything from X3.1 (`--from <stage>` overriding `WHEN_PATHS_CHANGED`) — already done; `withhold_stage`/`forced_by_from` untouched (task prompt "Explicit non-goals").
- ❌ No new `when=` token, stage id, config key, `paths.*` key, prompt file, or agent id; no `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS`/`STAGE_IDS` change (task prompt "Explicit non-goals").
- ❌ No shared `run_stage(dry_run=True)` change — requirement 4 is `exec`-scoped, so Z14's contract and the other workflows' `[succeeded] (planned)` lines are preserved.
- ❌ No resume-selection change — requirement 5 is transparency only; the unfiltered `latest_for_branch` was not adopted.
- ❌ No PR opened, committed or pushed by the recording stage — the `/pr` stage owns delivery.
