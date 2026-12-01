# Implementation Summary — M1.5: Decompose `approve.run` into named phases (pilot)

## 1. The problem it was solving

The package's complexity was concentrated in a handful of orchestrator functions, and
`aidw/workflows/approve.py:run` was the smallest of them: one long body of roughly 212 lines
that carried preflight refusals, the `gh`/PR checks, lock acquisition, run creation and
logging, the dry-run preview, follow-up selection, the gate decision, the stage loop and the
terminal state write all in a single flat sequence. Design.md §17's decision Z23 records that
concentration and authorises a plan of record — `docs/tasks/06 - Orchestrator
decomposition.md`, tasks M1.1–M1.9 — in which each `run()` becomes a short driver over named
module-level phase functions. The consequence of leaving it alone is that the validation
detail, the exit-code precedence and the record-before-return ordering stay mixed together, so
every later change to one concern risks silently disturbing the others.

M1.5 is the pilot for that plan: it takes the smallest orchestrator first, so the
phase-pipeline idiom is proven where the blast radius is lowest before `review.run`,
`implement.run`, `fix.run` and `prompt.run` copy the shape. The roadmap's "249 lines,
complexity 48" figure was stale — the task prompt pinned the real starting point at about 212
lines after M1.4's preflight extraction, and the shape proof was to be taken from the
roadmap's ast snippet rather than by chasing that stale count.

## 2. The core idea

The organising decision is that a phase owns the work *and* the refusal that belongs to it,
while the driver owns only sequencing and the single early-return decision. Concretely, each
phase returns either a small frozen result — `_Preflight`, `_Locked`, `_Planned` — or an
early-exit marker, `_Stop(code)`; `run` calls the five phases in order and returns the code
when a marker comes back, never inspecting or re-deriving the validation detail itself. That
split is what Z23(a) asks for ("a small result or an early-exit marker"), and it is what keeps
the extracted phases from simply being arbitrary slices of the original body.

The second half of the idea is that the decomposition must be behaviour-preserving in the
strict sense: the public signature, the `GATE`/`STAGE`/`PROMPT`/`AGENT` constants, every exit
code, every stdout/stderr byte, the dry-run plan, the gate outcome and the `state.json` /
`run.log` shape all stay as they were. Because Z23 already records the decomposition, no new
§17 row was opened, and the acceptance criterion is the existing suite green without
re-baselining rather than any new assertion.

## 3. What was built, piece by piece

`aidw/workflows/approve.py` is the whole of the production change. `run` is now a 59-line
driver that calls `_phase_preflight`, `_phase_lock`, `_phase_plan`, `_phase_execute` and
`_phase_record` in sequence, holding only the `_Stop` returns and the `try/finally` that
releases the lock. It is the only place that decides to exit early; the phases themselves do
not know they are being sequenced.

`_phase_preflight` keeps `run_preflight` and its refusal exactly where it was and adds the
`gh`/PR check under the `if not dry_run:` guard, before the lock — so a non-dry-run in a tree
with no `gh` still exits 4 with no lock and no run state, while a dry-run still plans and
prints the unknown-child line. `_phase_lock` holds `git.current_branch(repo.root)` plus the
lock acquisition keyed on `repo.root`, the invocation worktree; the branch value has to be
read there because `create_run` needs it and moving it later in the driver would drop the
`branch=` field. `_phase_plan` covers `config_identity`, the `planned_run` versus `create_run`
switch, the `NullLogger` versus `RunLogger` switch, the run header, and the dry-run child
selection and planned-stage lines. The dry-run preview formatting was pulled out into
`_print_dry_run_preview` so the plan phase stays inside budget without inlining the preview
contract; that helper performs no run-state writes. `_phase_execute` covers
`select_followups`, the `decide` gate call, the gate record, and the stage loop with its
per-stage failure handling, with the loop body factored into `_run_planned_stages` for the
same reason. `_phase_record` is the success terminal: `SUCCEEDED`, save, and the
`approve-followups complete` message.

Two seams were treated as load-bearing rather than incidental. First, `run_stage` and `decide`
remain module-global names called unqualified from inside the phases, because the existing
tests monkeypatch `approve.run_stage` and `approve.decide`; a qualified `runner.run_stage(...)`
or an aliased import would silently defeat the patch and run a real stage in the suite.
Second, `_planned_stage` and `_selection_summary` were kept as they were and are re-invoked by
each path. `_planned_stage` re-plans through `plan_stages("approve", …)` and attaches the
`github.verify_approvals` postcondition to A1 by id rather than position, with repo-added
stages running in declared order and without the verify (E4.5b) — so the plan is deliberately
not hoisted or cached across the dry-run and execute paths, since a shared cached plan could
reorder or double-run those repo-added stages.

`tests/test_approve_workflow.py` gained three cases rather than being rewritten: the
missing-`gh` exit 4 before any lock or run state, the dry-run-without-`gh` plan, and the saved
terminal status and gate for success, stage failure and gate denial. No existing test body or
assertion was changed — the point of the task was that they pass unrebaselined. The committed
task prompt, `docs/task-prompts/06-M1.5-prompt.md`, is the third file in the diff.

## 4. What it deliberately did not do

- No other workflow's `run()` body was touched. M1.6 (`review.run`) and M1.7–M1.9
  (`implement`, `fix`, `prompt`) are separate tasks that will copy this idiom; doing any of
  them here would have put four more orchestrators' behaviour at risk in a pilot task.
- `plan_stages` / `run_stage` grouping logic, `_planned_stage`'s postcondition attachment and
  `_selection_summary` were not re-implemented. Z23 scopes this task to moving code into
  phases, not changing what any of it does.
- `run`'s public signature and the `GATE`/`STAGE`/`PROMPT`/`AGENT` constants are unchanged,
  because tests read both by name (`test_approve_chain_reproduces_the_single_stage`,
  `test_gates_table_matches_the_workflow_constants`).
- No new checker, status vocabulary, config key, `when=` token, `REQUIRED_PROMPTS` /
  `REQUIRED_SCRIPTS` entry or CI gate was added, and `design.md` was not amended — Z23
  already authorises the decomposition. The complexity *gate* (a McCabe or line-count
  threshold in CI) was deliberately left out of this phase as its own future task; the line
  budgets live in each task's Done-when instead.
- No test re-baselining: existing assertions were left exactly as they were.

## 5. Verification

All gate commands were run through `aidw gate run <key> -- <command>` with the run's declared
scope, which excluded `docs/implementation-results`, `docs/architecture`, `docs/tasks` and
`docs/task-prompts`. On tree `3ceb65a7a99c`, `uv sync --frozen` passed (`Checked 19 packages`),
`uv build` passed (sdist and wheel built), `uv run --frozen pytest` passed with `2683 passed in
49.18s`, `aidw doctor` passed with `25 checks: 0 failed, 2 warning(s)`, `aidw prompts check`
passed with 0 errors and 0 warnings, and `aidw agents validate --strict` passed across 11 agent
configs. `git diff --check` was clean.

The full suite result is cited from the `aidw gate` record for key `suite`, stage `test`,
recorded 2026-12-01T00:14:31Z, rather than re-run during recording; asking for the gate again on
the same tree printed `reused: gate 'suite' passed …`. A focused gate, key `smoke`, stage
`test`, recorded 2026-12-01T00:13:40Z, covers `tests/test_approve_workflow.py`,
`tests/test_stage_registry.py` and `tests/test_plan_stages.py` together: `180 passed in
13.11s`. The per-file counts in the build results (22 for the approve tests, 100 + 58 for the
registry and plan tests) come from read-only `--collect-only` collection and were all exercised
inside that full-suite invocation.

One row is recorded as **unverified**: lint. This repository configures no linter, formatter or
type-checker — `AGENTS.md` names exactly five gate commands and none of them is a lint — so
there was no command to run and the row stays unverified with that reason rather than being
reported as a pass.

The task's own shape gates also passed: `run` measures 59 lines and its body is the five phase
calls plus the `_Stop` returns and the lock `finally`; `_phase_preflight` is 49 lines,
`_phase_lock` 24, `_phase_plan` 60, `_phase_execute` 61 and `_phase_record` 6, measured with the
roadmap's ast snippet. `_phase_execute` at 61 is one line over the nominal 60; the task allowed
"~60 lines", and the phase was left as written because the record stage does not change code and
the overage is inside that tolerance. The extraction helpers `_print_dry_run_preview` and
`_run_planned_stages` measure 62 and 41 lines. A `git show main:aidw/workflows/approve.py`
comparison confirmed the signature and the four module constants are unchanged, and a grep
confirmed `run_stage` and `decide` appear only as unqualified calls, with no `runner.`/`gates.`
qualification or import alias. `design.md` is absent from the diff, and no pull request was
opened by this stage — delivery belongs to `/pr`, which records the PR reference in the build
results once it exists.
