# Preflight report — 10-OB1.1

Verdict: READY

- Phase: 10
- Task: OB1.1
- Branch: 10-OB1.1-preflight
- Base commit: 6e6d3a6
- Focus: —

## Findings

- **One closed-vocabulary reason is not representable in `RunState`, so the done-condition's
  "every reason … reachable from a synthesized `RunState` fixture" is unsatisfiable as written.**
  `preflight-refused` is in the closed reason set (`docs/specs/08-decisions.md:168`, Z84a;
  `docs/specs/run-observability.md:103` §3.2), but every preflight refusal — spec gap
  (`docs/specs/08-decisions.md:96` Z19: "refuses exit 3 before `load_all`, branch setup and
  `create_run`, so a refused run leaves no run directory"), stale base branch, missing
  PR/worktree, safety — happens before `create_run`, so no `state.json`/`RunState` is ever
  written for one. The shared ladder states this directly: `aidw/workflows/ladder.py:149`
  "Nothing is printed, exited or written here", and `aidw/workflows/implement.py:1391-1401`
  returns the refusal before `create_run` at `:1718`. `RunState` (`aidw/state.py:218`) has no
  field a preflight refusal could key on. This is decision 2 (owner).
- **The precedence table is explicitly delegated to this task**, not fixed by the cited spec:
  `docs/specs/run-observability.md:118` §3.2 "The precedence table is the one part of the
  taxonomy the implementation task fixes and pins with tests rather than leaves open", repeated
  at `:405` §14 "Precedence table exact ordering … fixed by the implementation task". The only
  anchor is the worked example at §3.2 (`gate-red` beats `no-output`). Decision 1.
- **The per-reason field mapping is prose-only** (§3.2's "Meaning" column) and three mappings
  are non-obvious: `author-blocked` records no gate and leaves the author stage `succeeded`
  (`aidw/workflows/prompt.py:3047-3066`, `_mark_blocked` at `:1853`); `no-output` leaves the
  stage `succeeded` while the run becomes `failed` (`aidw/runner.py:1014-1016` marks the stage
  `SUCCEEDED` for a clean exit, then the workflow calls `_mark_failed` at
  `aidw/workflows/prompt.py:3237-3241`); `provider-error`'s spec wording "stop_reason == error
  or errorMessage" has no `errorMessage` field on `StageRecord` (`aidw/state.py:133-176`) — the
  runner folds it into `record.error = "provider error: …"` (`aidw/runner.py:1007-1009`).
  Decision 3.
- **Minor, not a blocker:** `status == "aborted"` is a documented status
  (`docs/specs/05-run-state.md:225` §9.3) with a constant (`aidw/state.py:75`) but no workflow
  currently writes it; the `aborted` outcome is still reachable because the classifier maps the
  status field directly. The `preflight-refused` gap above is unlike this — there is no status
  or field at all.
- No shape defect: OB1.1 is one module plus its tests; nothing here belongs to a later task.

## Premises verified

- Worktree is clean and on the preflight branch: `git status --short` printed nothing;
  `git rev-parse --short HEAD` → `6e6d3a6`; branch `10-OB1.1-preflight`.
- Entry OB1.1 is unchecked (`- [ ]`, `docs/tasks/10 - Run observability.md:105`); its only
  earlier phase-file entry, OB0.1, is ticked (`- [x]`, same file, the `## Epic OB0` block) — the
  "earlier entries are ticked" ordering holds.
- Both citations resolve: `docs/specs/05-run-state.md` §9.2 heading exists at `:54`
  (`### 9.2 state.json (schema)`) and `docs/specs/08-decisions.md` §17 at `:1`
  (`## 17. Resolved decisions (interview log)`, with Z84 at `:168`).
- §9.2 documents the exact fields the classifier reads — `status`, `stages`, `gates`,
  `gate_outcomes` — in the schema example (`docs/specs/05-run-state.md:54-110`).
- Z84 fixes the closed vocabularies, the pure signature `classify_run(state, *, lock_held)`,
  "derived never stored", and "active means lock held" (`docs/specs/08-decisions.md:168`).
- The design-of-record document exists and carries the taxonomy contract
  (`docs/specs/run-observability.md`; §3.1 outcome table `:88`, §3.2 reason table `:103`, §12
  test approach naming `tests/test_outcome.py` at `:360`).
- `aidw/outcome.py` and `tests/test_outcome.py` do not exist (`ls` → "No such file or
  directory") — the task builds genuinely new files, and no name `Outcome` is taken (grep found
  only `GateOutcome`/`EvidenceOutcome`).
- `RunState`/`StageRecord`/`GateRecord`/`GateOutcome` field shapes verified
  (`aidw/state.py:133`, `:179`, `:188`, `:218`); status constants `RUNNING/SUCCEEDED/FAILED/
  BLOCKED/ABORTED` at `aidw/state.py:71-75`; gate mechanisms (`human`, `human-denied`, etc.) at
  `aidw/gates.py:29-38`; `test_verdict` lives in `state.pr` (`aidw/workflows/implement.py:645`,
  `:832`); review-loop blocks record a `denied` gate with `mechanism == "review-loop"`
  (`aidw/workflows/prompt.py:1292-1327`, `:3415-3440`).

## Not checked

- `tests/test_outcome.py` cannot be run — it does not exist yet; the done-condition's "the new
  tests are green" is a future gate, not a present-tree claim.
- No workflow, model or `pi` was invoked (preflight spends no tokens).

## Decisions

### 1. The precedence table ordering

- Options: A — `gate-red` first, then the failed branch `provider-error` > `no-output` > `stage-error`, then the blocked branch `test-failed` > `human-denied` > `review-blocked` > `author-blocked`, `unknown` last | B — most-specific-stage-signal first (`provider-error`/`no-output` above `gate-red`)
- Recommended default: A — the spec's one worked example makes `gate-red` the highest rank
  ("the gate verdict is the more actionable fact"), and the stage-level signals below it order
  by specificity
- Pin: `aidw/outcome.py:classify_run`
- Costs: A — a red whole-repo gate can mask the provider error that preceded it; B — contradicts
  the spec's only anchor, so the pinned test would re-decide the spec

### 2. `preflight-refused` cannot be reached from `RunState`

- Options: A — keep `preflight-refused` in the closed vocabulary but declare it currently unreachable, and relax the done-condition/test to "every reason except `preflight-refused` is reachable from a `RunState` fixture; `preflight-refused` is reserved until refusals are recorded" | B — keep the done-condition verbatim and synthesize `preflight-refused` from a marker no writer produces (e.g. a denied `gates` entry with `mechanism == "preflight"`), pinned only by the test fixture | C — record preflight refusals into `RunState` so the reason is genuinely reachable
- Recommended default: A — it preserves the closed vocabulary and the phase's read-only /
  `SCHEMA_VERSION`-stays-1 rule without inventing a representation or a write path
- Pin: `aidw/outcome.py:classify_run`
- Costs: A — the spec/done-condition text changes (an owner edit) and the reachability test
  covers 11 of 12 reasons; B — a classifier branch no real run can reach, i.e. an invented
  field meaning the writers never agreed to; C — a state-schema and write-path change that
  violates the phase's "read-only over recorded state" property

### 3. The `RunState` predicate for each reason

- Options: A — pin the exact predicate per reason (table below) | B — leave each predicate to
  the implementer, relying on §3.2's prose only
- Recommended default: A — three mappings are non-obvious and wrong without a pin (see
  Findings), and a mis-predicate silently mislabels a run, which is the exact failure this phase
  exists to prevent
- Pin: `aidw/outcome.py:classify_run`
- Costs: A — a longer prompt and a table to re-sync if the writers change; B — the implementer
  re-decides each mapping, with no test proving the field-level intent

Predicate table recommended under A:

- `gate-red`: any `gate_outcomes` row with `status != "passed"`.
- `provider-error`: any stage with `stop_reason == "error"` or `error` starting
  `"provider error:"` (there is no `errorMessage` field on `StageRecord`).
- `no-output`: any stage with `exit_code == 0`, `status == "succeeded"`, and
  `artifacts.get("out") is None`.
- `stage-error`: run `status == "failed"` with a stage whose `status == "failed"` and none of the
  three more-specific signals above.
- `test-failed`: `status == "blocked"` and `state.pr.get("test_verdict") == "Fail"`.
- `human-denied`: a `gates` entry with `decision == "denied"` and `mechanism` not `"review-loop"`.
- `review-blocked`: a `gates` entry with `decision == "denied"` and `mechanism == "review-loop"`.
- `author-blocked`: `workflow == "prompt"`, `status == "blocked"`, no denied `gates` entry, no
  `test_verdict` key.
- `interrupted` / `aborted`: status-keyed (reason equals the outcome).
- `unknown`: fallback; this is also where Z18's spec-gap/unclassified classification stops
  (`mechanism == "spec-gap"`/`"unclassified"`) land under the literal closed vocabulary, unless
  the owner broadens `review-blocked` to cover them.

### 4. The `Outcome` container shape and the no-failure reason value

- Options: A — frozen `@dataclass(frozen=True)` `Outcome` with `outcome: str` and `reason: str | None` (`None` for `succeeded`/`running`) | B — `typing.NamedTuple` `Outcome(outcome, reason)` with `reason: str` (`""` for `succeeded`/`running`) | C — a `TypedDict`
- Recommended default: A — a frozen dataclass is immutable for the determinism/no-mutation
  property sweep, and `None` marks "no failure reason" without a string sentinel
- Pin: `aidw/outcome.py:Outcome`
- Costs: A — slightly more boilerplate than a NamedTuple; B — `""` is a sentinel that must be
  documented and tested; C — no runtime type and no attribute access

## Decision

- decision 1 :: A — the spec's only anchor ranks gate-red first, then provider-error > no-output > stage-error (failed) and test-failed > human-denied > review-blocked > author-blocked (blocked), unknown last
- decision 2 :: A — reserves the vocabulary entry without inventing a RunState representation or a write path
- decision 3 :: A — pins the non-obvious author-blocked/no-output/provider-error mappings so every other reason is reachable
- decision 4 :: A — a frozen dataclass is immutable for the property sweep and None marks "no failure reason" unambiguously

## Applied

The four decisions are written into the design of record and the roadmap entry, not left in
this report: `docs/specs/run-observability.md` §3 (the `Outcome` container), §3.2 (the reason
predicates and the precedence order, and `preflight-refused` reserved), §12 (the reachability
test covers eleven of the twelve reasons) and §14 (the precedence question is closed); the
OB1.1 entry's `Done when`, `Tests` and `Notes` in `docs/tasks/10 - Run observability.md`; and
one row, `docs/specs/08-decisions.md` §17 Z85, recording all four.

## Coverage

- entry ::   - Done when: `aidw/outcome.py` exposes a pure `classify_run(state, *, lock_held)` returning⏎
- decision 4 ::     an `Outcome` — a frozen dataclass of `outcome` and `reason`, where `reason` is `None` for⏎
- cited 08-decisions.md ::     `succeeded`/`running`; every outcome in `succeeded`/`failed`/`blocked`/`aborted`/⏎
- cited 08-decisions.md ::     `running`/`interrupted` and every reason in the closed set except the reserved⏎
- decision 2 ::     `preflight-refused` is reachable from a synthesized `RunState` fixture, and⏎
- decision 2 ::     `preflight-refused` is asserted unreachable because no writer records it; the precedence⏎
- decision 1 ::     table and the
- decision 3 ::  per-reason predicates are the documented ones, deterministic and pinned;⏎
- cited 05-run-state.md ::     the classifier mutates nothing and reads only `RunState` fields plus the `lock_held`⏎
- entry ::     argument; and the new tests are green.
