# Preflight report — 04-X6.1

Verdict: READY

- Phase: 04
- Task: X6.1
- Branch: 04-X6.1-preflight
- Base commit: 9366fa0
- Focus: —

## Findings

- **The entry's diagnosis is correct.** `_should_run` (`aidw/workflows/implement.py:2023-2033`)
  forces only stages at or after the named plan index; every earlier stage falls through to
  `record is not SUCCEEDED`, so a `failed` I1 re-runs under *every* `--from`. Both hints name
  `--resume --from test` (`TEST_VERDICT_RESUME_HINT` at `aidw/workflows/implement.py:686-691`;
  the Z59 postcondition message at `aidw/workflows/implement.py:996-997`), so in the I1-failed
  state the hinted command re-runs I1, which reports success without changing the tree and
  re-fails the Z59 postcondition — a loop. No test today exercises a `failed` I1 together with
  `--from`: the only `FAILED` fixtures are I2 (`test_implement_workflow_phases.py:332`,
  `test_implement_workflow_resume.py:235`), and the `--from` tests use a `SUCCEEDED` I1.
- **No formal cited-spec labels.** The stage context enumerates `(none)`, and the entry's prose
  references (§9.4, §8.2, §17 Z59/Z64) are not in the recognised citation form, so the coverage
  section carries no `cited` lines; every fragment is `entry` or `decision <n>`.
- **The central seam is an open owner decision.** The entry itself presents it as
  "Either … or …" (headline/body): change the `--from` rule, or change the hints. Its `Notes`
  lean toward aligning the workflow layer with the chain layer's skip-before rule (Z64), but
  changing `aidw implement --from`'s contract is a user-facing CLI/spec change only the owner
  can settle — this is why the verdict is not `READY`.
- **Scope note for the author stage (not a verdict):** the `Deliverable:` lists
  `aidw/workflows/implement.py`, §9.4, §8.2, a §17 row and tests, but **not** `aidw/cli.py`,
  whose `--from` help text ("Re-run from this stage onward.",
  `aidw/cli.py:596-597` and `:723-724`) would go stale under option A. The author should decide
  whether to add `aidw/cli.py` or accept the unchanged help wording.
- **Spec/code drift on "recording the override":** §9.4 says `--from <stage>` "forces a stage
  (and everything after it) to run again, recording the override"
  (`docs/specs/05-run-state.md:318-319`), but neither `aidw/workflows/implement.py` nor
  `aidw/workflows/prompt.py` records a `--from` override anywhere in `state.json` today — the
  only write is `state.resume = {"next_stage": <name>}` on failure
  (`aidw/runner.py:1019-1032`, `aidw/workflows/implement.py:2065`). This is decision 3.

## Premises verified

- Entry X6.1 is the only unticked entry in the phase file; every earlier entry is `[x]`
  (X5.1 at `docs/tasks/04 - Enhancements.md:358`, X5.2 at `:421`, X6.1 unticked at `:490`),
  and the epic introduction (X6) is present.
- `_should_run` implements exactly the entry's claim — `from_index is not None and
  index >= from_index` forces the named stage onward, otherwise
  `record is not SUCCEEDED` decides (`aidw/workflows/implement.py:2023-2033`).
- Both hints name the same dead-end command: `TEST_VERDICT_RESUME_HINT`
  (`aidw/workflows/implement.py:686-691`) and the `_changed_since` postcondition message
  (`aidw/workflows/implement.py:996-997`).
- The chain layer already skips everything before the named step:
  `if index < start_index: continue` (`aidw/workflows/chain.py:1523-1527`), matching Z64 and the
  entry's "run_chain continues past `index < start_index`" claim.
- The Z59 fail-closed postcondition exists as claimed: `_require_a_changed_tree` snapshots
  `HEAD` + porcelain status before dispatch and attaches a `verify` closure to I1
  (`aidw/workflows/implement.py:1004-1018`); a no-change stage returns "changed nothing"
  (`:994-1001`). `docs/specs/04-workflows.md` §8.2 states the same rule, and
  `tests/test_implement_workflow_phases.py::test_the_implementation_postcondition_fails_a_worktree_that_did_not_change`
  covers it.
- §9.4's force wording is exactly as the entry quotes it: "`--from <stage>` forces a stage (and
  everything after it) to run again, recording the override."
  (`docs/specs/05-run-state.md:318-319`). It does **not** say "skips everything before" — the
  gap decisions 1/2/3 turn on.
- `aidw prompt`'s `--from` is a distinct namespace (loop stage-name grammar) with the same
  fail-closed `should_run` shape (`aidw/workflows/prompt.py:3792-3802`), so the entry's "must
  be checked before any rule is generalised" note is accurate.
- All three named test files exist: `tests/test_implement_workflow_resume.py`,
  `tests/test_implement_workflow_test_verdict.py`, `tests/test_implement_workflow_phases.py`.
- `--from`'s CLI help text is "Re-run from this stage onward." (`aidw/cli.py:596-597`,
  `:723-724`); the `implement` workflow reads `--from` via `from_stage` and re-derives its plan
  position with `_from_index` (`aidw/workflows/implement.py:1795-1813`).
- Base commit `9366fa0` (merge of PR #284, 04-X5.2); `git status --short` is empty.

## Not checked

- I did not run `uv run --frozen pytest` — the Done-when's green-suite clause is the implement
  run's obligation, and the preflight rules forbid running the full suite "to check health".
- I did not reproduce the historical run `20261208T094931Z-10-OB2.1-implement` (local run
  state, not in-tree); the diagnosis was verified by reading the code paths.
- I did not invoke any model or workflow (`aidw prompt`/`implement`/`exec`, bare `pi`); the plan
  a later workflow would print is therefore not checked.

## Decisions

### 1. Which side changes — the `--from` rule, or the two hints' text?

- Options: A — change `_should_run` so `aidw implement --from <stage>` on a resume means "start
  at this stage", skipping every earlier stage whatever its recorded status (align with the
  chain layer's Z64 skip-before rule), keeping both hints as-is | B — keep `_should_run`
  fail-closed (a failed earlier stage still re-runs) and change the two hints to name a path
  that actually reaches I2, which first requires inventing such a path
- Recommended default: A, because the chain layer already implements skip-before-the-named-step
  (Z64) and the entry's own Notes name A "the smaller and more consistent of the two readings".
- Pin: `aidw/workflows/implement.py:_should_run`
- Costs: A — changes the user-facing `--from` contract (and §9.4's wording), so a resume that
  wants to re-run a failed earlier stage must now name that stage itself (e.g.
  `--from impliment-task`); B — invents a new bypass surface (or new flag) with no existing
  consumer, and the "documented command" would be new documentation rather than a fixed rule.

### 2. Does the skip-before rule apply only under `--resume`, or also to a fresh `--from`?

- Options: A — resume-only: a resumed run's `--from <stage>` skips earlier stages regardless of
  status, while a fresh `aidw implement <prompt> --from <stage>` (no `--resume`) still runs the
  earlier stages | B — unconditional: any `--from` skips earlier stages, matching the chain
  layer's `--from`-alone which leaves earlier rows `planned`
- Recommended default: A, because the entry's own wording is "on a resume" and a fresh
  `--from test` that skipped I1 would drop the implementation stage with no recorded failure.
- Pin: `aidw/workflows/implement.py:_execute_stage`
- Costs: A — `_should_run`'s signature and its two call sites (`_execute_stage`,
  `_run_parallel_group`) must thread the `resume` flag, and their tests re-baseline; B — changes
  fresh-run `--from` semantics beyond what the entry asks, risking a fresh `--from test` that
  never implements the task.

### 3. What does "recording the override" write for the skipped `failed` I1?

- Options: A — leave the skipped earlier stage's historical record and `state.resume` untouched
  (the skip prints `[skipped]` and writes no new record; `_phase_record` clears `state.resume`
  on terminal success) | B — record the override explicitly (write a `skipped` StageRecord for
  the skipped I1, or a new `state` key naming the `--from` override)
- Recommended default: A, because the chain layer never rewrites a prior row and the existing
  resume-skip (`_should_run` → `[skipped]`) already writes no record, so no new state shape is
  introduced.
- Pin: `aidw/state.py:RunState.resume`
- Costs: A — the resumed run's record shows I1 `failed` with no marker distinguishing "failed on
  the prior attempt" from "skipped via `--from`"; B — adds a state write/key (a schema-shape
  change) and diverges from the chain layer's append-never-rewrite precedent, re-baselining
  state-reading tests.

## Decision

- decision 1 :: A — aligning `aidw implement --from` on resume with the chain layer's skip-before rule, the smaller and already-precedented reading.
- decision 2 :: A — the entry scopes the change to "on a resume", and a fresh `--from` skipping I1 would silently drop the implementation stage.
- decision 3 :: A — the chain layer never rewrites a prior row and the existing resume-skip writes no record, so no new state shape is needed.

## Applied

- decision 1 (A) — the rule, not the hint text, changes. `docs/specs/05-run-state.md` §9.4
  owns it: on a resume `--from <stage>` starts at that stage and skips every earlier stage
  whatever its recorded status. `docs/specs/04-workflows.md` §8.2 states the consequence for
  `implement` — both `TEST_VERDICT_RESUME_HINT` and `I1`'s postcondition message keep their
  text, because the rule was what made them false — and pins that text to `_should_run`.
- decision 2 (A) — the same §9.4 bullet keeps a fresh `--from` fail-closed: only the named
  stage and everything after it are forced, so an earlier non-`SUCCEEDED` `I1` still runs. The
  entry's `Done when` now asserts that case instead of leaving both readings alive.
- decision 3 (A) — the same §9.4 bullet states the skip records nothing: the earlier stage
  keeps its historical record, `state.resume` is untouched and the skip is the existing
  `[skipped]` line. §9.4's "recording the override" is withdrawn, and no `state.json` key is
  added.
- `docs/tasks/04 - Enhancements.md` X6.1: `Done when` and `Notes` narrowed to the three
  settled answers; `Tests` already names the files that pin them and is unchanged.
- Recorded as `docs/specs/08-decisions.md` §17 Z103. `aidw/cli.py`'s `--from` help ("Re-run
  from this stage onward.") stays accurate under A and was not edited.

## Coverage

- entry :: from a run whose I1 is `failed` and whose work is already in the tree, the⏎
- decision 1 ::     command both hints already print — `aidw implement <task-prompt> --resume --from test` —⏎
- decision 1 ::     reaches I2, because on a resume `--from <stage>` skips every earlier stage whatever its⏎
- decision 1 ::     recorded status, and a test asserts that this hint text is a path `_should_run` takes for⏎
- decision 2 ::     that state; a fresh `--from test` without `--resume` still runs the earlier non-`succeeded`⏎
- decision 3 ::     I1, and the skip writes no record (the earlier stage keeps its own); the existing⏎
- entry ::     fail-closed case — a stage that reports success without changing the worktree — still⏎
- entry ::     fails; and `uv run --frozen pytest` is green.
