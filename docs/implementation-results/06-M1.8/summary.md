# Summary — M1.8: Decompose `fix.run` and extract the revision loop

## The problem it was solving

`aidw/workflows/fix.py:run` was a single orchestrator body carrying the whole `aidw fix --pr <n>`
pipeline: the preflight ladder, the worktree locate and re-resolve, the per-worktree lock, the
`config_identity`/run-logger headers, the dry-run terminal, the initial approval round, the
`while True` bounded-batch revision loop and, after convergence, the post-loop roadmap tick
(`I7`), the `F5` commit-and-push, the `fix.json`/`state.pr` writes and the deferred close. The
revision-loop body alone was roughly 293 lines at base (`fix.py` lines 1635–1927 at `c988f4f`),
and the roadmap quotes `run` at 1,150 lines with complexity 155 — a figure the build results
record as pre-dating later work rather than a current count. That concentration put every
refusal, every exit code and every piece of recorded state side by side in one region, and made
the fail-closed loop ordering hard to read and unsafe to change.

The remedy was already authorised and had a template. §17 row Z23 records the decision that the
concentrated `run()` functions are decomposed behaviour-preservingly into named phase pipelines,
each phase with a docstring and a line budget, with the revision-loop body extracted into
`_revise_once(...) -> Continue|Stop`, and with no per-task decision row, no new checker, config
key or gate. M1.8 is the second-largest orchestrator to take that idiom, after the M1.5
`approve.run` pilot, the M1.6 `review.run` application and the M1.7 `implement.run`
decomposition — and it is the one that proves the extraction of a *loop* body, which M1.9 then
copies on `prompt.run`.

## The core idea

The central decision was to reduce `run` to a 67-line driver that sequences named module-level
phases, each carrying a frozen result dataclass or a `_Stop(code)` early-exit marker — the
M1.5/M1.6/M1.7 idiom — and then to apply the same shape *one level down*: the revision loop
becomes a module-level `_revise_once(...)` that is itself a small driver over named round
phases. That two-level application is what made the rest follow. `run` owns only sequencing and
acting on `_Stop`; each phase keeps its own refusal text, exit code and exit-owned writes, so the
refusal order survives the move untouched; and the load-bearing loop check order (empty review →
verdict parse → `None`/`Blocked` → `problems` → `parsed` → no-findings → gate) stays inside a
recognisable phase sequence instead of a 293-line block.

Two consequences were decided explicitly rather than left to fall out. First, `Continue` (with a
`converged` flag) and `Stop` (carrying `code`) are module-level frozen dataclasses — the
loop-level counterparts of the round phases' `_Stop`. Within the two-variant return type Z23
fixes, the converged `select → EXIT_NONE_AVAILABLE` outcome is a *flagged `Continue`*, not a
`Stop`, so a successful no-op run still runs the post-loop and returns 0 instead of recording
spurious `I7`/`F5` skips and exiting 3. Second, the mutable run position that the post-loop reads
— `iterations`, `round_index`, `closed_issues`, `latest_verdict` — travels on one mutable `_Loop`
carrier threaded explicitly into every round phase and the post-loop. Requirement 3 forbids
closure capture, and the tick's green rule (an empty run is not green), D3's commit table and
the deferred-close fail-closed check all read that one position, so it had to be a single
inspectable object rather than four separate arguments drifting apart.

## What was built, piece by piece

The diff is a production-plus-test change to `aidw/workflows/fix.py` and the new
`tests/test_fix_workflow_phases.py`, plus the committed task prompt.

In `aidw/workflows/fix.py` the driver now calls `_phase_preflight`, `_phase_worktree`,
`_phase_lock`, `_phase_open`, `_phase_dry_run`, `_phase_initial_approval`, `_phase_revise` and
`_phase_post_loop`, returning the `_Stop` code when a phase refuses or fails. The split follows
the natural regions the task prompt fixed: preflight is the shared ladder plus the
`gh`/PR/base/existing-run/`max_iterations`/`fix_batch` refusals; worktree is locate plus the
re-resolved `load_all`; lock is the per-worktree lock; open is `config_identity` plus the
`planned_run`/`create_run` selection, logger and headers; dry-run is a terminal phase;
initial approval is the pre-loop approval round; `_phase_revise` is the loop driver; and
`_phase_post_loop` is the tick plus commit plus deferred close plus `SUCCEEDED`.

The revision loop is where the second level of the idiom lives. `_revise_once` sequences six
round phases — `_phase_round_budget`, `_phase_round_select`, `_phase_round_stages`,
`_phase_round_verdict`, `_phase_round_publish` and `_phase_round_clean` — and translates their
outcomes into the loop protocol at its return edge: a round phase's `_Stop(code)` becomes the
loop `Stop` carrying the same exit code, the converged round becomes the flagged `Continue`, and
any other round outcome is a plain `Continue`. The driver's `while` therefore inspects only
`Continue`/`Stop`, never a round-phase result or the phase `_Stop` marker, which is what keeps
the loop readable at one level of abstraction while the fail-closed order stays literal inside
the round phases.

The former closures — `_warnings`, `withhold_tick`, `withhold_commit`, `stop`, `run_commit`,
`run_closes`, `run_post_loop`, `_tick` — were hoisted to module-level helpers with their captured
state (`state`, `directory`, `logger`, `agents`, `resolved_config`, `runs_root`, `pr`, `branch`,
`fix_batch`, `round_index`, `closed_issues`, `latest_verdict`) threaded as explicit arguments, so
the driver contains no nested function. `stop` remains the single call site every stop path
shares and still records *both* `I7`'s and `F5`'s skip with the same reason, which is what the
roadmap-tick and commit skip-reason assertions depend on.

Three invariants hold the behaviour together. The lock's `try/finally:
run_lock.release()` stays in the driver rather than in a phase, wrapping every post-lock phase
including each `_Stop`, so a refusal cannot leave the worktree locked. The
`planned_run`/`NullLogger` selection stays in `_phase_open`, so `--dry-run` still acquires the
same lock while creating nothing — no `runs/` entry, no `save`, no `mkdir`, no Pi invocation, no
GitHub write (W1.2/Z14). And `run_stage` and `load_all` are called unqualified as module globals,
because the existing `tests/test_fix_workflow_*.py` modules monkeypatch `fix_workflow.run_stage`,
`fix_workflow.load_all` and `preflight_workflow.load_all`; an aliased or qualified call would
silently run a real stage or read real GitHub state in the suite. The same rule keeps
`GATE_FOLLOWUPS`, `GATE_FIX_PR`, `DEFAULT_FIX_BATCH`, `SELECT_NOT_A_BATCH`, `STOP_REASON`,
`COMMIT_STAGE_NAME`, the `PR_*` and `COMMIT_*` constants, `CommitDecision`, `commit_decision`,
`tick_evidence`, `resolve_roadmap_target`, `list_runs` and the rest at module level with their
values intact.

The pre-existing helpers (`_approval_round`, `_planned_iteration`, `_post_loop_specs`,
`resolve_roadmap_target`, `tick_evidence`, `commit_decision`, `run_close`,
`reverse_branch_pattern`, `is_test_stage`, `closing_bodies_dir`, `closing_body_path`,
`_selected_batch`, `_followup_summary`, `_write_json`, `_read_out`, `_latest_fix_run`,
`_filter_force_model`, `_recorded_task_identity`, `close_failure_message`,
`commit_failure_message`) are unchanged and are called by the phases; the task moved code into
phases without re-implementing the selection, tick, commit or close logic.

In `tests/test_fix_workflow_phases.py` the structural contract is pinned as eight tests: `run`'s
keyword-only signature and `-> int`, the driver and round phase name sets with docstrings and
line budgets (`run` ≤ 80, each phase and `_revise_once` ≤ 100), the absence of nested functions in
the driver, the `Continue`/`Stop` frozen-dataclass loop protocol, the `_Loop` carrier, the
module-global `run_stage`/`load_all` seam and the hoisted helpers, plus the round-outcome
translation properties. It parses `fix.py` with `ast` and pins the exact expected name sets, so a
renamed, dropped or re-scoped phase fails loudly instead of passing enumeration.

## What it deliberately did not do

Nothing here is an oversight; the task named each exclusion.

It did not take M1.9. `aidw/workflows/prompt.py` and every other workflow's `run()` body are
untouched — `prompt.run` plus its own revision-loop extraction is the next task, and it is the
one that will copy this idiom.

It did not re-implement behaviour while moving code. The preflight ladder, `_planned_iteration`,
`_post_loop_specs`, `resolve_roadmap_target`, `tick_evidence`, `commit_decision`, `run_close`,
`_approval_round`, `settle_roadmap_tick` and the selection logic were not rewritten; under Z23
the code moved into phases without changing what any of it does.

It did not change the public contract: `run`'s signature, the module constants, any exit code,
any printed dry-run or plan byte, or any recorded `state.json`/`run.log`/`fix.json` shape stayed
as it was. It introduced no new checker, status vocabulary, config key, `when=` token,
`REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry, stage id, prompt file or CI gate, made no
`design.md` change (Z23 already authorises the decomposition, and no new §17 row was opened), and
did no test re-baselining. No commit, push or pull request was made from this stage; the `/pr`
stage owns delivery.

## Verification

The build results record the top-level gate set for this branch, each command run through
`aidw gate run <key> -- <command>` with `--ignore` on `docs/implementation-results`,
`docs/architecture`, `docs/tasks` and `docs/task-prompts`, and `aidw gate` computed tree
`116a07825d4c` for every row. `uv sync --frozen` passed (`Checked 19 packages in 0.59ms`, gate
`install`). `uv run --frozen pytest` passed with 2710 tests in 55.23s — and the build results are
explicit that the `suite` gate was **reused** from tree `116a07825d4c`, recorded at
2026-12-01T03:44:46Z by the recording run's earlier stage `impliment-task`; the tree hash matched,
so the suite was not bought twice. `uv run --frozen aidw doctor` passed with 25 checks and 2
warnings (a dirty working tree and a missing `.mcp.json`), `uv run --frozen aidw agents validate
--strict` passed for 11 agent configs with 0 errors and 0 warnings, and `uv run --frozen aidw
prompts check` passed with 0 errors and 0 warnings. `git diff --check` exited 0 with no output.
No lint or `uv build` row is recorded, because `AGENTS.md` lists no lint or build gate ("run
exactly these, and only these") — one is simply not part of this repository's verification gate.

The task-specific rows passed inside that single full-suite invocation; no subset was re-run. The
new `tests/test_fix_workflow_phases.py` (8 tests) proved the shape: the signature, the phase
name sets, docstrings, the line budgets, the absence of nested functions and the `Continue`/`Stop`
protocol. The `tests/test_fix_workflow_*.py` behaviour modules passed green and unrebaselined —
preflight refusals, the D3 commit table, commit/push/deferred-close ordering, the roadmap-tick
green rule with byte-exact settle and skip reasons, batch selection and the revision loop —
as did `tests/test_plan_stages.py` and `tests/test_stage_registry.py`. `run`'s signature and the
module-global names and seams are recorded as unchanged and pinned by the new module.

Two observations qualify the above without changing any outcome. The recorded tree
`116a07825d4c` is the working tree, whose non-ignored content includes the modified
`aidw/workflows/fix.py` and the then-untracked `tests/test_fix_workflow_phases.py`, so it covers
the working-tree change rather than the committed prompt alone. And the header's `Pull request`
line reads "not yet opened" — the `/pr` stage owns that, so no PR was verified here. The build
results record no failing and no `unverified` row for this task.
