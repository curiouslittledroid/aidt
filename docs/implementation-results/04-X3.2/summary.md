# Summary — 04-X3.2: `--help` must not admit the argument shapes that are rejected

The build results for this branch record five operator-visible mismatches between what `aidw`'s
help text and argument handling admit and what its CLI actually does. This document summarises
that recorded work: the problem, the central idea behind the fix, the delivered pieces, what was
deliberately left out, and what verification the build results record.

## The problem it was solving

`aidw`'s surface was honest in behaviour but not in what it advertised. Global options live on
the app callback, so `aidw exec --repo <dir> …` failed with Click's bare "No such option" while
every subcommand's `--help` was silent about those options being global at all — an operator had
no way to discover the correct spelling from either end. The `implement` stage took only a single
positional path, unlike its siblings `prompt` and `run`, so the roadmap's reproducer
`aidw implement 04 X3 X3.2` simply did not exist as an accepted form. `--from-prompt` resolved a
relative path against the wrong root, printing `no such file` for a file that did exist in the
task worktree where the flag is meant to work. `aidw exec --dry-run` printed `[succeeded]` for
stages it had not run, because the label was inherited from the shared dry-run seam rather than
chosen per workflow. And `--resume` printed a bare `resume: <run-id>` with no indication of which
run it had adopted or why, inviting the reader to assume an unfiltered "latest run" selection
where the code actually filtered by workflow. Individually these are small; together they meant
the help text admitted argument shapes the CLI rejects and reported outcomes that had not
happened.

## The core idea

Treat every one of these as a difference between what is declared and what is true, and fix it at
the layer that owns the truth rather than by copying text. Help is generated from the same table
that declares the global options, so the footnote cannot drift from the real global block;
diagnosis of a misplaced global option happens as a pure, pre-dispatch rule on the CLI group,
because once Click is inside the subcommand it can no longer add the correction; the `implement`
id form is derived at the CLI layer so the existing single-path path and its call sites survive
intact; `--from-prompt` is resolved against the *pure planned* worktree path so validation
precedes every side effect; the `[planned]` label is scoped to `exec` rather than changed in the
shared dry-run contract; and the resume line is one pure rule shared by both workflows, leaving
the workflow-filtered selection exactly as it was. In each case the recorded material states the
narrow option was taken deliberately where a broader change was available — the shared
`run_stage(dry_run=True)` seam was not touched, and the unfiltered `latest_for_branch` was not
adopted — because the broad change would have rippled into unrelated workflows and, for resume,
would have reintroduced precisely the failure the printed line exists to prevent.

## What was built, piece by piece

**A single `GLOBAL_OPTIONS` table in `aidw/cli.py`, rendered as each subcommand's `epilog`.**
The options the app callback actually declares are now also the content of a "Global options"
block appended to every subcommand's help. This is what makes requirement 1 structural rather
than a paragraph of duplicated prose: adding or renaming a global option changes the help
automatically, so the block cannot silently fall behind §14's `# global` list.

**A pure `misplaced_global_option` pre-dispatch rule on the CLI group.** It inspects the `argv`
before dispatch, recognises a global option that appears after the subcommand, and exits 2 with a
message naming the corrected form (`aidw --repo <dir> exec …`) instead of letting Click emit a
context-free "No such option". It is pure — paths in, answer out — so it can be property-tested
without invoking the CLI, the same purity contract the path-resolution helpers carry.

**A pure `task_prompt_argument` id-form mapping in `aidw/cli.py`.** `implement` still accepts its
single positional `task_prompt_path`; the CLI layer detects the `{phase} {epic} {task}` form and
derives the canonical prompt path through the existing `resolve_prompt_argument`, mirroring how
`prompt` derives `default_rel`. `epic` is accepted for parity with `prompt`/`run` and plays no
part in the path. The value of this placement is that the sibling-consistent id form plans
byte-identically to the path form without a second resolution path, and the existing single-path
call sites are untouched.

**Worktree-first `--from-prompt` resolution in `aidw/workflows/prompt.py`.** A relative path now
resolves against the planned task worktree (`workspace_root / branch`), an absolute path under
the control root re-bases by its repo-relative subpath, an absolute path under the worktree
resolves as-is, and anything else is a usage error exiting 2. The worktree root is the same pure
derivation the dry-run plan line already prints — not the side-effecting branch-setup locate. That
ordering is the point: the `is_file()` check keeps its pre-side-effect position, so worktree and
branch creation, the lock and `create_run` all happen only after validation passes, and a typo'd
path leaves nothing behind. `resolve_prompt_argument` was published from `_resolve_prompt_argument`
in `aidw/workflows/implement.py` so `prompt`, the `implement` id form and this resolution share
one implementation instead of three similar ones.

**An `exec`-scoped `[planned]` label.** `run_stage(dry_run=True)` mints `SUCCEEDED` for a stage it
never ran; rather than change that shared seam, `exec`'s dry-run path replaces the returned
record's status with the existing `state.PLANNED`, which `stage_lines` already renders as
`[planned]`. Z14's shared contract and the other workflows' `[succeeded] (planned)` plan lines are
therefore preserved, and only the workflow the roadmap finding names changes.

**One pure `state.resume_line(run_id, workflow, branch)`.** Both `implement --resume` and `prompt
--resume` print this line, naming the adopted run *and* the selection rule — most recent
`<workflow>` run for branch `<branch>` — in place of the bare `resume: {run_id}`. The helper is
pure and shared so the two workflows cannot drift into two different explanations of the same
rule; `latest_for_branch` is unchanged and the workflow-filtered selection stands.

**`runs --help` run-id grammar.** The `runs` command's help now documents the
`<utc-stamp>-<label>-<workflow>` grammar §2 defines, so the identifiers `runs list` and `runs
show` print are legible from the CLI alone.

**Documentation and contract tests.** `design.md` §9.4 states the worktree-first `--from-prompt`
rule and its validate-before-create ordering, §14 documents the "Global options" block, the
`implement` id form, the `[planned]` label and the run-id grammar, and §17 records one new
decision row for this task's prompt-fixed decisions. The four test files hold the contract: the
literal-argv reproducers, the help-footnote sweep, the purity property for the argument and
misplacement rules, the new `tests/test_runs.py` adoption and selection-rule cases, the
`--from-prompt` resolution cases including the outside-both-roots refusal, and the doc pins in
`tests/test_design_doc.py`. Existing help and `--from-prompt` pins were re-baselined to the new
output rather than deleted, so the earlier guarantees still hold.

## What it deliberately did not do

- **Wiring `aidw runs resume <run-id>` into a real resume.** §14 lists the subcommand, but the
  roadmap finding behind this task asks only for the run-id grammar in `runs --help` and the
  workflow `--resume` selection line. `runs resume` stays a documented stub.
- **Anything from X3.1.** The `--from <stage>` override over `WHEN_PATHS_CHANGED` is already
  done; `withhold_stage` and `forced_by_from` are untouched.
- **Any change to the stage or config catalog.** No new `when=` token, stage id, config key,
  `paths.*` key, prompt file or agent id; `STAGE_IDS`, `REQUIRED_PROMPTS` and `REQUIRED_SCRIPTS`
  stay byte-identical, so nothing downstream depends on a moved catalog.
- **A shared `run_stage(dry_run=True)` change.** Requirement 4 is `exec`-scoped, so Z14's contract
  and the other workflows' `[succeeded] (planned)` plan lines remain.
- **A resume-selection change.** Requirement 5 is transparency only; the unfiltered
  `latest_for_branch` was deliberately not adopted.
- **Delivery.** No PR was opened, committed or pushed by the recording stage; the `/pr` stage
  owns that.

## Verification

The build results record one full-suite invocation on tree `0af2de35741d` and cite it for every
test-derived row rather than re-running subsets. `uv sync --frozen` passed (gate `install`), the
build produced `aidt-1.6.1.tar.gz` and `aidt-1.6.1-py3-none-any.whl` (gate `build`), and
`uv run --frozen pytest` passed with `2645 passed in 48.20s` (gate `suite`). `uv run --frozen
aidw doctor` passed with `25 checks: 0 failed, 2 warning(s)` — a pass that carries two warnings,
as recorded (gate `doctor`) — and `uv run aidw agents validate --strict` passed with 11 agent
configs and no errors or warnings (gate `agents-validate`). `uv run aidw prompts check` passed
with no errors or warnings for the resolved repo prompts (gate `prompts-check`), which together
with the change set containing no `prompts/` or `agent-configs/` file supports the recorded claim
that the prompt and script catalogs are unchanged. `git diff --check` reported nothing. Each of
the task-specific gates in the build results is recorded as covered by a named test in that
passing full suite, including the five reproducers, the help-footnote sweep, the worktree-first
`--from-prompt` cases with the outside-both-roots refusal, and the resume adoption and single-rule
property.

Two rows are honesty artefacts rather than passes. The **Lint** row is recorded as "not
configured": this repository's gate list in `AGENTS.md` and `design.md` §15 names no linter,
formatter or type-checker, so no lint command was run or invented. The **Build** row used
`uv build` into a `mktemp -d` directory because the template requires a Build row while the
repository's own conventions name no build command. Relatedly, the per-file test rows for
`tests/test_cli.py`, `tests/test_runs.py`, `tests/test_prompt_workflow.py` and
`tests/test_design_doc.py` do not report individual counts: those tests are covered by the single
full-suite invocation and re-running a subset for a count is forbidden, so the rows cite the
full-suite result instead. No test failed and no gate is recorded as unverified; nothing in this
document claims a fix the build results do not record.
