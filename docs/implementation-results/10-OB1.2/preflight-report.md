# Preflight report — 10-OB1.2

Verdict: READY 

- Phase: 10
- Task: OB1.2
- Branch: 10-OB1.2-preflight
- Base commit: a14d6a1
- Focus: the one user-visible presentation change in the phase; wording-only, never a state change

## Citations

| Citation | Exists? | Says what the task claims? | Evidence |
|---|---|---|---|
| `docs/specs/05-run-state.md` §9.3 | Yes | Partly — defines the `status` vocabulary (`running \| succeeded \| failed \| blocked \| aborted`) and the stage reporting `runs show` mirrors, but is silent on `outcome (reason)` and on any workflow final-status line | `### 9.3 Stage reporting` at `docs/specs/05-run-state.md:225`; "`status` ∈ `running | succeeded | failed | blocked | aborted`" in the same section |
| `docs/specs/06-configuration.md` §14 | Yes | Partly — lists `aidw runs list \| show <run-id> \| resume <run-id>` (the surface being changed), but is silent on the output wording | `## 14. CLI reference` at `docs/specs/06-configuration.md:209`; `aidw runs      list \| show <run-id> \| resume <run-id>` |

The change's own contract — `outcome (reason)` in `list`/`show` and the final-status-line reason —
lives in `docs/specs/run-observability.md` §3.3 (`:198-205`) and AC-6 (`:425`), which the task
line does **not** cite (the phase intro names it the design of record, but the two cited labels
are only the surface sections). Neither cited section is wrong or moved; both are simply silent
on the presentation change, so no coverage fragment below is `cited`-settled — the what is
carried by the entry's own wording plus the uncited design-of-record and the shipped
`aidw/outcome.py`.

## Findings

- **The "workflows' final status line" the done-condition and the spec assert does not exist as a
  single line.** There is no unified terminal status line in the tree. Each `state.json`-writing
  workflow prints its own terminal lines: success `implement workflow complete`
  (`aidw/workflows/implement.py:2253`), `prompt workflow complete` (`aidw/workflows/prompt.py:3759`),
  `review complete; follow-up issues published` (`aidw/workflows/review.py:796`),
  `fix workflow complete` (`aidw/workflows/fix.py:2433`), `approve-followups complete`
  (`aidw/workflows/approve.py:538`); failure `stage <name> failed: <error>` (stderr, e.g.
  `implement.py:2040`, `approve.py:529`); block `blocked: <reason>` (`prompt.py:3099`),
  `gate <GATE> denied (<mechanism>); stopping.` (`prompt.py:3735`, `approve.py:474-477`),
  `review is Blocked; findings recorded but not published.` (`review.py:696`),
  `re-review is Blocked; stopping.` (`fix.py:2221`). `run-observability.md` §3.3 item 3 and AC-6
  assert "the workflows' final status line … names the same `reason`" as if one line already
  existed; it does not, and neither the cited specs nor `run-observability.md` define which line it
  is or its exact form. **Decision 3 — this is the owner decision.**
- **`classify_run` needs a `lock_held` fact that `runs list`/`show` never compute.** The CLI prints
  the stored status word directly (`aidw/cli.py:1717` list column, `:1731` `status:` line);
  `list_runs`/`find_run` (`aidw/state.py:719,733`) do no lock I/O; and `aidw/lock.py` has no
  read-only "is held" probe (only `acquire`/`release`/`lock_path`, `:97,147`). A `running` record
  is non-`succeeded`, so the done-condition covers it, but `running` vs `interrupted` cannot be
  distinguished without new code. **Decision 2.**
- **`aborted` is a documented status no workflow writes** (`aidw/state.py:75`; no `status = ABORTED`
  site exists), and `classify_run` returns `reason == outcome` for both `aborted` and
  `interrupted` (`aidw/outcome.py:305-311`), while `running` (lock held) has `reason None`. The
  literal `outcome (reason)` form therefore yields `aborted (aborted)` / `interrupted (interrupted)`
  and leaves `running` with no parenthetical. **Decision 1.**
- **Scope note, not a defect:** the Deliverable's `aidw/workflows/*.py` glob includes `chain.py`,
  but the chain layer writes `chain.json` (`ChainRecord`, `aidw/state.py:load_chain`), not
  `state.json` (`RunState`); `classify_run` accepts only `RunState`, and the chain layer's output
  rows are pinned by Z67/§13. The final-status-line work is scoped to the `state.json`-writing
  workflows (`prompt`/`implement`/`review`/`fix`/`approve`, and `preflight`), not the chain engine.
- No shape defect: bundling `list`/`show` wording, the workflow final status line, and the test
  re-baseline in one task is the author stage's call, not a verdict here.

## Premises verified

- Worktree clean and on the preflight branch: `git status --short` printed nothing;
  `git rev-parse --short HEAD` → `a14d6a1`; branch `10-OB1.2-preflight`.
- Entry OB1.2 is unchecked (`- [ ]`, `docs/tasks/10 - Run observability.md:132`); its in-epic
  predecessors are ticked — OB0.1 (`- [x]`, `:91`) and OB1.1 (`- [x]`, `:106`) — so the
  "earlier entries ticked" ordering holds and the taxonomy dependency is present.
- The taxonomy is delivered: `aidw/outcome.py` exists with `classify_run(state, *, lock_held) ->
  Outcome`, `Outcome` a frozen `@dataclass` of `outcome`/`reason`, `reason` `None` for
  `succeeded`/`running` (`aidw/outcome.py:66-72,310-311`).
- `runs list`/`show` print the bare `status` word today: `aidw/cli.py:1717`
  (`f"{item.run_id}  {item.workflow}  {item.status}  {branch}"`) and `:1731`
  (`f"status:   {loaded.status}"`); the read path is lock-free and read-only
  (`aidw/state.py:707-741`).
- The classifier is pure/no-I/O and derives, never stores — nothing writes `Outcome`/`reason` back
  into `state.json` (`aidw/outcome.py` module docstring, `classify_run` body; `SCHEMA_VERSION` stays
  1 per `run-observability.md` §2/§15).
- Pinned-string tests that this task must re-baseline exist and are representative of the surface:
  `tests/test_approve_workflow.py:297` (`approve-followups complete`), `:301`
  (`gate approve-followups denied (human-denied); stopping.`); `tests/test_report.py` pins
  `stage_lines`; `tests/test_cli.py:1192-1223` pins `runs show`'s `run:`/`workflow:`/`timing:`
  lines.
- The entry's own `Notes` fix the constraint this verdict leans on: "wording-only, never a state
  change" (`docs/tasks/10 - Run observability.md:141`).

## Not checked

- No gate was run (per non-goals: only commands a finding needed were executed — `git`, `rg`,
  `sed`, `ls`; the suite/doctor/validate gates were not run and are not claimed).
- No workflow, model or `pi` was invoked.
- The exact, exhaustive list of test pins needing re-baseline is not enumerated; I verified
  representatives (`test_cli.py`, `test_runs.py`, `test_approve_workflow.py`, `test_report.py`),
  not every pin in the suite.
- Whether the owner wants `preflight` included in the final-status-line scope alongside the five
  orchestrators (both write `state.json`; the recommendation below includes it).

## Decisions

### 1. The `(reason)` parenthetical rendering when `reason` is `None` or equals the outcome

- Options: A — print `outcome (reason)` whenever `Outcome.reason` is not `None`, so
  `succeeded`/`running` stay bare while `aborted`/`interrupted`/`failed`/`blocked` print
  `aborted (aborted)`, `interrupted (interrupted)`, `failed (gate-red)`, `blocked (review-blocked)`
  | B — print the parenthetical only when `reason` is not `None` **and** differs from `outcome`, so
  `aborted`/`interrupted` also print bare
- Recommended default: A — the entry and `run-observability.md` §3.3/AC-6 spell
  `outcome (reason)` with no redundancy exception, and §3.2's table assigns `aborted`/`interrupted`
  their equal-word reasons, so B invents a special case the spec never states
- Pin: `aidw/report.py:outcome_line`
- Costs: A — `aborted (aborted)`/`interrupted (interrupted)` read redundantly; B — deviates from the
  literal `outcome (reason)` formula and hides a reason the closed vocabulary carries

### 2. How `runs list`/`show` supply `lock_held` for a `running` record

- Options: A — add a read-only lock probe (`aidw.lock.is_held(state_root, worktree)`) and pass its
  result, so a live run reads `running` and a dead one `interrupted (interrupted)` | B — always
  `lock_held=False`, so every `running` reads `interrupted (interrupted)` | C — always
  `lock_held=True`, so every `running` reads `running` | D — leave `running` records on the bare
  status word and defer `interrupted` to OB2/OB3's index-backed views
- Recommended default: A — §3.1/§8 fix `interrupted` as `running` with no live lock and §2 names
  the lock files as the classifier's input, and AC-6 requires `list`/`show` to name the same
  outcome the summary views will, so B/C mislabel a live/dead run and D leaves the interrupted case
  unnamed
- Pin: `aidw/cli.py:runs`
- Costs: A — a new read-only probe (which must test the flock without taking it) plus one probe per
  `running` record, ahead of OB2's index; B — live runs mislabeled `interrupted`; C — dead runs
  mislabeled `running`, contradicting §8; D — `runs list`/`show` never show `interrupted`, so AC-6
  is unmet and `list`/`show` drift from OB3's views

### 3. What "the workflows' final status line" is, and its exact form

- Options: A — one new terminal line per `state.json`-writing workflow
  (`prompt`/`implement`/`review`/`fix`/`approve`, and `preflight`), printed on every terminal exit,
  computed from `classify_run(state, lock_held=False)` — e.g. `status: succeeded`,
  `status: failed (stage-error)`, `status: blocked (review-blocked)` — with the existing
  `… complete`/stderr lines left in place | B — no new line; amend each existing terminal line in
  place to append the taxonomy reason (e.g. `stage <name> failed: <error> (stage-error)`,
  `gate <GATE> denied (<mechanism>); stopping. (review-blocked)`), leaving the success `… complete`
  lines unchanged
- Recommended default: A — §3.3 says "the workflows' final status line" (singular) and AC-6 says it
  names the same `outcome (reason)`, which one shared `classify_run`-derived helper can produce
  identically across all workflows, whereas B keeps five different formats that can drift
- Pin: `aidw/report.py:final_status_line`
- Costs: A — a new operator-visible line on every workflow exit (more re-baselined pins, and its
  placement must be chosen once); B — fewer new lines but a per-call-site format re-decided at each
  workflow, and the success path names no outcome at all

## Decision

- decision 1 :: A — the entry and §3.3/AC-6 spell `outcome (reason)` with no redundancy exception, so `aborted (aborted)`/`interrupted (interrupted)` are the literal form and `succeeded`/`running` stay bare
- decision 2 :: A — §8 fixes interrupted as running-with-no-lock and AC-6 requires list/show to name it, so a read-only lock probe is the only way both a live and a dead running record read correctly
- decision 3 :: A — one shared `classify_run`-derived terminal line satisfies AC-6's "name the same outcome (reason)" without per-workflow formats drifting

## Applied

Applied the three answers in `## Decision` (all recommended defaults: 1A, 2A, 3A) on
2026-12-08, and nothing else.

- **Decision 1 (A).** `docs/specs/run-observability.md` §3.3 now carries the rendering as a
  table over the six outcomes — the parenthetical printed exactly when `Outcome.reason` is not
  `None`, so `succeeded`/`running` stay bare and `aborted (aborted)`/`interrupted (interrupted)`
  are the literal form — with no redundancy exception, produced by
  `aidw/report.py:outcome_line`. AC-6 restates the same rule.
- **Decision 2 (A).** §3.3 and §8 record the read-only `aidw/lock.py:is_held(state_root,
  worktree)` probe that `aidw runs list`/`show` call once per `running` record: it tests the
  flock without taking it (never `acquire`, never creating or truncating a lock file), so a
  live run reads `running` and a dead one `interrupted (interrupted)`, while every other record
  classifies with `lock_held=False`.
- **Decision 3 (A).** §3.3 replaces the bare "the workflows' final status line" with one new
  additive `status: <outcome> (<reason>)` line from `aidw/report.py:final_status_line`, printed
  on every terminal exit of the six `RunState` writers (`prompt`/`implement`/`review`/`fix`/
  `approve`/`preflight`) with the existing `… complete` and stderr lines left in place and the
  chain engine out of scope; AC-6 and §12's test approach match, and the report's own scope
  question about `preflight` is closed by that list.
- **Decision log.** `docs/specs/08-decisions.md` §17 gains **Z88** — the next free id, appended,
  nothing renumbered — recording the three choices, their rejected alternatives and the gate
  impact.
- **Roadmap.** `docs/tasks/10 - Run observability.md` OB1.2's `Done when` now states the three
  literal rules instead of an undefined "final status line"; its `Tests`, `Deliverable` and
  `Notes` name the pins and the files they imply (`tests/test_lock.py`, `aidw/lock.py`, the two
  `aidw/report.py` renderers, the six workflow modules, Z88). The `## Coverage` fragments below
  were re-synced to the new block and verified with the repo's own checker
  (`aidw.workflows.citations._preflight_report_gaps`), not by eye.

## Coverage

- decision 1 ::   - Done when: `aidw runs list` and `aidw runs show` print the taxonomy in place of the bare⏎
- decision 1 ::     `status` word — `outcome (reason)` whenever `Outcome.reason` is not `None`, and the bare⏎
- decision 1 ::     `outcome` for `succeeded`/`running`, so an `aborted` run reads `aborted (aborted)` and an⏎
- decision 2 ::     `interrupted` one `interrupted (interrupted)` — taking each `running` record's `lock_held`⏎
- decision 2 ::     from a new read-only `aidw.lock.is_held(state_root, worktree)` probe that tests the flock⏎
- decision 2 ::     without taking it, so a live run prints `running` and a dead one⏎
- decision 3 ::     `interrupted (interrupted)`; each `state.json`-writing workflow (`prompt`/`implement`/⏎
- decision 3 ::     `review`/`fix`/`approve`, and `preflight`) prints one new terminal line⏎
- decision 3 ::     `status: <outcome> (<reason>)`, bare for `succeeded`, computed from⏎
- decision 3 ::     `classify_run(state, lock_held=False)` on every terminal exit, with the existing⏎
- decision 3 ::     `… complete` and stderr lines left in place and the chain engine out of scope; the bytes⏎
- entry ::     of `state.json` are unchanged; and the pinned-string tests are re-baselined.
