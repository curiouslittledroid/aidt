# Build Results — 04-X4.1: Derive the task prompt's path from `implementation_results_dir`

**Branch:** `04-X4.1`
**Date:** 2026-12-07
**Spec:** docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §12.1, docs/specs/target-repo-config.md, docs/specs/chain-contract.md §5.4, docs/specs/workflow-stages.md, docs/specs/08-decisions.md §17 Z83
**Pull request:** [#267](https://github.com/curiouslittledroid/aidt/pull/267)

## Summary

**Purpose:** the task prompt stops being the one artefact of a task run that lives outside
that run's own implementation-results directory: it is now derived to
`<paths.implementation_results_dir>/<branch>/<branch>-prompt.md`, beside `preflight-report.md`
and the `I5`/`I8`/`I9` documents, and the `paths.task_prompts_dir` config key is deleted.

| Decision | Why it matters |
|---|---|
| The location is **derived**, not configured (`canonical_prompt_rel(config, branch)`) | one rule instead of a key + a literal: a repo's layout is set by the leaf it already declares, and the prompt cannot drift from the report it sits beside |
| The directory key is the **branch**, not `<phase>-<task>` built by hand | the same formatter (`derive_branch_name`) that names the worktree and every other artefact keys it, so a custom `repo.branch_pattern` moves the prompt with the run |
| `paths.task_prompts_dir` is **deleted**, not deprecated | the loader is fail-closed on unknown keys; an accepted-and-ignored key is the exact "config that does nothing" §12.1 forbids |
| AIDT creates the per-run directory in a **Python phase** (`_phase_prompt_dir`) | a repo with `require_preflight: false` has no preflight report and therefore no directory; an agent told to `mkdir` its own output could invent a second location |
| `ChainContext` carries the resolved leaf; `aidw.cli.run_chain` resolves the config | the chain engine keeps zero config I/O, and a broken config stays exit 2 instead of collapsing into a token's exit 4 |

**Where it fits in the roadmap:** Epic X4 (new, phase 04) is a one-task epic. It depends on
nothing unmerged — 07-C8.3 (`require_preflight`) and X1.1/X1.2 (`summary.md`,
`integration-test-guide.md` in the same directory) are done, and both are why the split finally
costs something. Nothing else depends on it; `I7`'s evidence scope is unchanged in effect.

**Scope:** the prompt's directory, the config key that named it, the three readers of the
canonical path, the chain built-in that guessed it, the tick's ignore scope, nine prompts, one
agent guidance file, the drift-checked docs and this repo's own 134 prompts. Not in scope: the
prompt's filename, its budget, the review loop, the commit point, the gate, and the other five
workflows.

---

## Files Changed

New files before modified files.

| File | Action | Description |
|------|--------|-------------|
| `tests/test_prompt_location.py` | Created | Pins the derivation, the config-following behaviour, the directory AIDT creates, the dry-run note, the create-failure refusal and the key's removal (fail-closed). |
| `docs/implementation-results/04-X4.1/04-X4.1-prompt.md` | Created | This task's prompt, written at the new location (dogfooding the change). |
| `aidw/workflows/prompt.py` | Modified | `_PROMPTS_DIR` deleted; `canonical_prompt_rel(config, branch)` + `prompt_dir_rel`; new `_phase_prompt_dir` phase between `_phase_worktree` and `_phase_lock`; the leftover report and `--from-prompt` follow one value. |
| `aidw/discovery.py` | Modified | `IMPLEMENTATION_RESULTS_DEFAULT`; `find_task_prompt(root, branch, results_dir)`; `task_prompt(...)` takes the resolved leaf and its exit-4 reason names the derived path. |
| `aidw/workflows/chain.py` | Modified | `ChainContext.implementation_results_dir`; the `task_prompt` resolver passes it; `run_chain` threads it in. |
| `aidw/cli.py` | Modified | `_resolved_target_config`; `task_prompt_argument(args, config)` for the id form; `run_chain` resolves the config once; help text. |
| `aidw/target_config.py` | Modified | `task_prompts_dir` removed from `PATH_FIELDS`, `PathsConfig`, `TOOLKIT_DEFAULTS`, `READ_PATHS`. |
| `aidw/workflows/implement.py` | Modified | `TICK_EVIDENCE_IGNORE_PATHS` drops `paths.task_prompts_dir` (three fields). |
| `docs/specs/aidw-config.schema.json` | Modified | The `task_prompts_dir` property removed; `implementation_results_dir` documented as the prompt's home. |
| `docs/specs/08-decisions.md` | Modified | §17 row `Z83`, recording every prompt-fixed choice. |
| `docs/specs/target-repo-config.md` | Modified | Key row removed, "eight leaves" → seven, both read-path lists, the §3.4 YAML example. |
| `docs/specs/04-workflows.md` | Modified | §8.1 chain diagram and `I9`'s inputs; §8.2's scope is three write-targets. |
| `docs/specs/06-configuration.md` | Modified | §12.1's read-path list (four). |
| `docs/specs/workflow-stages.md` | Modified | `P1`'s output path and the created-directory note. |
| `docs/faq/gates.md` | Modified | `--ignore` scope example and prose (three prefixes). |
| `docs/faq/target-repo-overrides.md` | Modified | `paths:` leaf table (seven). |
| `README.md` | Modified | Where the generated prompt lands. |
| `prompts/task-prompt.md` | Modified | The author stores the prompt under `paths.implementation_results_dir` as `<branch>/<branch>-prompt.md`; AIDT creates the directory and the author never does. |
| `prompts/impliment-task.md`, `prompts/test.md`, `prompts/pr.md`, `prompts/record-implementation-results.md`, `prompts/fix-next-review-followup.md` | Modified | `SCOPE=` loses the fourth prefix; the "four/five write-targets" prose says three. |
| `prompts/record-implementation-results.md`, `prompts/test.md`, `prompts/summarize-implementation-results.md`, `prompts/write-integration-test-guide.md`, `prompts/update-traceability.md` | Modified | The prompt they read is named at its derived path. |
| `agents/recorder/AGENTS.md` | Modified | Reads the task prompt in the same results directory. |
| `docs/tasks/04 - Enhancements.md` | Modified | Epic X4 / task X4.1 entry, ticked. |
| `docs/task-prompts/*.md` → `docs/implementation-results/<id>/<id>-prompt.md` | Moved (134) | `git mv`, no renames: every destination directory already existed and the filename grammar is unchanged. |
| `tests/prompt_workflow_harness.py`, `tests/implement_workflow_harness.py` | Modified | The fixture prompt lives at the derived path; `_fixture_prompt_rel(branch_pattern)` derives it once; `EVIDENCE_IGNORE` is three prefixes. |
| `tests/test_target_config.py`, `tests/test_target_repo_config_doc.py` | Modified | Leaf sets, defaults, read-path vectors and the doc contract lose the key. |
| `tests/test_prompt_neutrality.py`, `tests/test_agent_guidance_neutrality.py` | Modified | `SCOPE_KEYS`/`NAMED_KEYS`/`RETAINED_KEYS` lose `task_prompts_dir`; the scope is three. |
| `tests/test_cli.py` | Modified | Id-form property + reproducer map to the derived path; `config show` leaves; a `_default_config()` helper. |
| `tests/test_chain_tokens.py` | Modified | The token resolves in `<results>/<branch>/`, the control-worktree decoy is never read, the context carries the leaf. |
| `tests/test_roadmap_tick.py`, `tests/test_implement_workflow_pr_and_tick.py`, `tests/test_implement_workflow_when_paths.py`, `tests/test_implement_workflow_preflight.py` | Modified | The tick scope is three; the fixtures' prompt path and directories follow. |
| `tests/test_prompt_workflow_*.py` | Modified | The prompt's fixture path, the author's output path and the blocked-leftover report name the derived location. |
| `tests/test_summary_prompt.py`, `tests/test_integration_guide_prompt.py` | Modified | The input they pin is the derived path. |
| `tests/test_doctor.py` | Modified | The read-path failure vector uses `implementation_results_dir`. |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages` (no dependency edit; lock untouched) |
| Test | `uv run --frozen pytest` | ✅ `3389 passed in 64.18s` (last of three green runs) |
| Doctor | `uv run --frozen aidw doctor` | ✅ `26 checks: 0 failed, 2 warning(s)` (the two pre-existing warnings: `specs_dir` unset→design.md channel, and the archify skill note) |
| Agents | `uv run --frozen aidw agents validate --strict` | ✅ `12 agent config(s): 0 error(s), 0 warning(s)` |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)` |
| Whitespace | `git diff --cached --check` | ✅ clean |

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3389 | ✅ Pass (`3389 passed`) |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| Id form resolves the derived path | ✅ `uv run --frozen aidw implement 04 X4 X4.1 --dry-run` prints `prompt: docs/implementation-results/04-X4.1/04-X4.1-prompt.md` and plans I1–I6, ending `dry-run complete; Pi not invoked` |
| The chain built-in resolves the same path | ✅ `uv run --frozen aidw run task-to-pr --set phase=04 --set epic=X4 --set task=X4.1 --dry-run` plans `implement … task_prompt_path=PosixPath('…/docs/implementation-results/04-X4.1/04-X4.1-prompt.md')` |
| The key is gone from the resolved surface | ✅ `uv run --frozen aidw config show` lists seven `paths.*` leaves and no `paths.task_prompts_dir` |
| The flag day is fail-closed | ✅ `tests/test_prompt_location.py::test_a_config_still_declaring_the_key_is_refused` — the loader reports `unknown key \`paths.task_prompts_dir\`` as an ERROR |
| The old directory is empty | ✅ `git ls-files docs/task-prompts` is empty; 135 `*-prompt.md` files live under `docs/implementation-results/` (134 moved + this task's) |

---

## Deviations observed during recording

- **The epic id moved from X2 to X4** — phase 04 already had an Epic X2 (delta-review verdict
  parsing), so the new epic appended as X4 and the task is X4.1. The roadmap entry, the branch
  name, the decision row and the prompt filename all use `04-X4.1`.
- **`docs/migration/EXTRACTION.md` is untouched** — it is the extraction plan of record and a
  historical document; the live contract is `docs/specs/target-repo-config.md`, which is
  drift-checked against `aidw/target_config.py` and updated. The same applies to the older
  `docs/implementation-results/**` documents, which keep their original text.
- **No summary or integration-test guide was written for this task** — `I5`/`I8`/`I9` did not run
  (the work was delivered by hand on this branch, no Pi invocation), so only the audit document
  the record stage owns exists. Nothing was invented to fill them.
- **`tests/test_prompt_workflow_revision_loop.py::test_review_uses_resolved_path_and_commits`**
  needed its fake author to report the path it actually wrote: the run trusts the reported path,
  and moving the fixture's file made the old reported path stale.

---

## Non-Goals (NOT implemented)

- ❌ No new `paths.*` key, template, agent id or stage — the location is derived and the
  directory is created by a Python phase, not a stage (§17 Z83).
- ❌ No change to the prompt's filename, its conciseness budget, the review loop, the single
  commit point or the `approve-task-prompt` gate.
- ❌ No change to `review`, `fix`, `approve` or `preflight`, and no change to how `implement`
  resolves a prompt *path* it is given on the command line.
- ❌ No rewrite of historical artefacts (`docs/migration/EXTRACTION.md`, older
  `docs/implementation-results/**` documents).
- ❌ No `schema_version` bump: removing a key is a validation tightening, and `requires_toolkit`
  is the lever for a repo that needs to pin a toolkit version.

## Human Reviewer Checklist

- [ ] `docs/specs/08-decisions.md` §17 `Z83` records every prompt-fixed choice (location, key
      deletion, write-target vs read-path, the create phase, `ChainContext`, the three-field tick
      scope).
- [ ] No prompt or agent guidance still tells an agent to create a directory.
- [ ] `docs/specs/target-repo-config.md` and `docs/specs/aidw-config.schema.json` agree with
      `aidw/target_config.py` (the drift test covers it, but the examples are human-read).
- [ ] The 134 moved prompts are byte-identical (`git status` shows renames, no content edits).
