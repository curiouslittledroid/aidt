# Preflight report — 10-OB2.2

Verdict: READY

- Phase: 10
- Task: OB2.2
- Branch: 10-OB2.2-preflight
- Base commit: e060d90
- Focus: —

## Findings

- **The sole citation is delegation-only.** `docs/specs/07-quality.md` §16 (line 57) is the
  build-state table; it states no query rule itself. Its observability row (line 75) names
  `docs/specs/run-observability.md` as the design of record, and the phase file's preamble
  (`docs/tasks/10 - Run observability.md`:11–13) does the same. The actual query contract lives
  in `run-observability.md` §6.2 (lines 435–447), §7 (lines 477–486) and §8 (lines 488–512).
  Not a blocker — the delegation resolves uniquely and the phase preamble mandates reading the
  document — but every coverage fragment below is tagged `entry` or `decision`, never `cited`,
  because §16's own text settles none of them. A future entry should cite
  `docs/specs/run-observability.md` directly (the phase file's own citation-trap note,
  lines 79–87, says to cite that document by filename).
- **Stale spec row (propose, do not edit here).** `docs/specs/07-quality.md`:75 still reads
  `| Run observability (presentation layer) | Planned — nothing implemented | ... |` although
  OB1.1/OB1.2/OB2.1 are ticked and `aidw/outcome.py` (312 lines) and `aidw/observability.py`
  (959 lines) exist. Proposed replacement for the state cell:
  `In progress — taxonomy and derived index implemented (Phase 10 OB1–OB2); views pending`.
  The repair belongs in a task PR (the design doc's own rule: a task that changes a fixed
  choice amends the document in the same PR), never in this preflight.
- **Stale status header, same class.** `docs/specs/run-observability.md`:3 still says
  "**Planned. Nothing in this document is implemented.**" while its own Amended blocks
  (lines 20–49) record OB1.1/OB1.2/OB2.1 as shipped, and its contract clause (lines 8–9) says
  the implementation wins and the document is the bug. Proposed wording:
  "**Partially implemented.** The taxonomy (§3) and the derived index (§4–§5, §8–§9) shipped in
  Phase 10 OB1–OB2; the surfaces (§6) are pending." Again: a proposal, not an edit.
- **Minor drift the implementer should not trip on:** `run-observability.md`:442 shows
  `aidw runs failures [--reason <r>] [--since <date>] [--json]` — no `--until` — while OB3.2's
  done-condition (`docs/tasks/10 - Run observability.md`:216) includes `--since/--until`.
  Decision 5 below gives `failures()` both bounds so OB3.2 can expose them without a second
  query path; the §6.2 synopsis line should be amended in whichever PR touches it.
- No gate-impact line is named by the entry, and none is needed: the scope is new read
  functions plus tests inside an existing module — no config key, stage id, prompt, script,
  agent, dependency or lockfile moves (verified against the deliverable bullet,
  `docs/tasks/10 - Run observability.md`:199).

## Premises verified

- Entry unticked: `docs/tasks/10 - Run observability.md`:191 (`- [ ] **OB2.2. ...**`). Every
  earlier entry in the phase file is ticked: OB0.1 :91, OB1.1 :106, OB1.2 :132, OB2.1 :166
  (`rg -n "\- \[.\] \*\*OB"`). The entry names no other prerequisite; OB2.1's Notes
  (:183–189) pin the sync seams OB2.2 builds on (Z92, `docs/specs/08-decisions.md`:176).
- `aidw/observability.py` exists with the five tables (`TABLES`, line 167) and `sync` as the
  only writer (`sync(state_root, *, full, lock_timeout)`, line 928). Its module docstring
  (line 34) explicitly defers "the query/aggregation API (OB2.2)" — this entry is the named
  producer, not a consumer of later work.
- No query functions exist yet: `rg -n "def summary|def stats|def failures|def active|def query"
  aidw/observability.py aidw/cli.py aidw/report.py` returned nothing.
- Every column the aggregations need is already indexed: `runs` carries
  `created_at/outcome/reason/is_active/workflow/repo_slug/cost_usd/total_tokens/duration_seconds`
  (`aidw/observability.py`:102–127, `_RUNS`); `stages` carries `model/cost_usd/total_tokens/
  duration_seconds` (:128–151, `_STAGES`); `gate_outcomes` carries `status/stage/summary`
  (:152–164). The `RUN_TOTALS_COLUMNS` comment (:169–173) says the totals are populated
  "because OB2.2's token/cost/duration aggregations read them" — OB2.1 shipped its half of
  the idiom with this entry in mind.
- The metric composition is settled by the design of record, not a seam:
  `run-observability.md`:479 pins `SUM(cost_usd), SUM(total_tokens), SUM(duration_seconds)`
  per model, :480 pins day bucketing over `runs.created_at` (run-scoped) and `stages`
  (stage-scoped), and :486 says all three metrics are always available and `--metric` only
  selects what to print — so the functions return all metrics and selection is presentation.
  The entry's Notes (:200–201) pin UTC days from `runs.created_at`, `model` from
  `stages.model` (`qualified_model`), and no materialized tables — consistent with §5
  (:404–413) and §15 (:625).
- `open_db` (`aidw/observability.py`:353) is a **write** path: it mkdirs the parent, creates
  the schema (`_create_schema`, :319) and replaces a corrupt file whole (:365–371). A "pure
  read function" therefore cannot delegate missing-DB handling to it — this is decision 1.
  §9's rebuild rule ("Missing DB: query commands rebuild it", `run-observability.md`:518)
  is assigned to *commands*, and OB3.1/OB3.2's Notes own the lazy-sync wiring
  (`docs/tasks/10 - Run observability.md`:213, :222–223).
- Container precedent for decision 2: `Outcome` is a frozen dataclass (`aidw/outcome.py`:60,
  pinned by Z85, `docs/specs/08-decisions.md`:169) and `SyncResult` is a frozen dataclass
  "returned rather than printed so a caller ... reports what happened"
  (`aidw/observability.py`:378).
- `active` reads a stored fact, not a fresh probe: `is_active` is computed at sync from the
  read-only `aidw.lock.is_held` probe (`aidw/lock.py`:147; `run-observability.md` §8,
  Z92(c) at `docs/specs/08-decisions.md`:176), and the entry's own wording — "all `is_active`
  rows across repos" — pins reading the column. Freshness is the CLI's lazy-sync job (OB3.2).
- The done-condition is testable at this point in the roadmap: it requires functions plus
  tests only, no CLI surface. `tests/test_observability.py` exists (1573 lines) with
  seeded-tree helpers (`_base` :62, `_write_run` :67) that OB2.2's tests can reuse; the
  Tests bullet (:197–198) enumerates the assertions (cost/token/duration sums, day bucketing,
  reason grouping, active set). The CLI consumers (OB3.1 :205, OB3.2 :215) are later and
  unticked, and the entry does not assert against them.
- Decision rows cited by the phase exist: Z84 (`docs/specs/08-decisions.md`:168), Z92 (:176),
  Z93 (:177). `git status --short` was clean at start; branch `10-OB2.2-preflight`,
  HEAD `e060d90`.

## Not checked

- The full pytest suite, `doctor`, `agents validate` and `prompts check` were not run — a
  preflight runs only the commands a finding needs; "the new tests are green" is the
  implement stage's gate to record.
- The plan a later `aidw prompt` run would print (no model or workflow invocation is allowed
  here).
- OB3.1's future `--json` shape compatibility is reasoned from the shared-structure rule
  (`run-observability.md`:456, :461), not executed — no CLI exists yet to execute.

## Decisions

### 1. What "pure read functions" means for DB access and the missing/corrupt-DB case

- Options: A — each function takes an already-open `sqlite3.Connection` and only SELECTs; the caller (OB3.1/OB3.2 commands) owns `open_db`, the §9 rebuild rule and lazy sync | B — each function takes the whole-root `state_root` and opens its own read-only connection, returning an empty structure (or raising) when the DB is missing
- Recommended default: A — it keeps the functions literally pure over the connection, leaves §9's "query commands rebuild" rule with the commands it names, and avoids re-deciding `open_db`'s corrupt-replace path (a write) inside a read API
- Pin: `aidw/observability.py:open_db`
- Costs: A — OB3.1/OB3.2 must wire open/lazy-sync before calling (already their stated job, so no new work); B — every function duplicates connection and corruption handling, and a read-only open cannot use `open_db`'s whole-file replacement, so §9's failure behavior gets a second, divergent implementation

### 2. The family of the "stable structure" all four functions return

- Options: A — frozen dataclasses (one per view, primitive/list-of-dataclass fields), the `Outcome`/`SyncResult` precedent, with a deterministic dict form for the future `--json` surfaces | B — plain JSON-ready dicts returned directly
- Recommended default: A — the module and the taxonomy already return frozen dataclasses for exactly this "returned rather than printed" reason (Z85, `SyncResult`), and frozen containers make the no-mutation property assertions natural
- Pin: `aidw/observability.py:SyncResult`
- Costs: A — a small serialization step is owed at the CLI/HTTP boundary (OB3.1/OB5.1); B — no serialization step, but the shape is unpinned (any key rename is silent), mutation is possible, and it breaks the module's own container precedent

### 3. What summary's "recent failures" window is

- Options: A — non-`succeeded`, non-`running` runs whose UTC `created_at` day falls in the last 7 days, newest first, uncapped | B — the last 10 non-`succeeded`, non-`running` runs regardless of age
- Recommended default: A — the phase introduction's operator question is "which runs failed this week and why" (`docs/tasks/10 - Run observability.md`:5), and at ~10 runs/day the week window is bounded in practice
- Pin: `aidw/observability.py:summary`
- Costs: A — a quiet month shows an empty recent-failures list (honest, but the operator must widen via `failures --since`); B — always shows something, but "recent" can silently mean months old, and the count cap is a second invented constant

### 4. Whether `failures()` includes `running` rows (the literal "non-`succeeded`" reading)

- Options: A — exclude `running`: failures covers `failed`/`blocked`/`aborted`/`interrupted`, every row carrying a non-`None` reason | B — the literal non-`succeeded` filter, including `running` under a `None`-reason bucket
- Recommended default: A — `running` has `reason None` (§3.2) so it cannot be "grouped by reason", §8 routes live runs to active and dead ones to failures, and AC-4 (`run-observability.md`:594) lists a lock-held `running` record under active, never failures
- Pin: `aidw/observability.py:failures`
- Costs: A — the entry's and §7's literal "non-`succeeded`" wording is narrowed (record the reading in §17 beside Z92's precedent); B — a live run appears as a "failure" with no reason, contradicting §8 and AC-4, and every consumer must special-case the `None` bucket

### 5. What `failures()` returns per group and which filters it accepts

- Options: A — per-reason groups of run rows (repo, run id, workflow, outcome, reason, created_at) each naming the failing stage/gate from `stages`/`gate_outcomes`, with `reason`/`since`/`until`/`repo` filter parameters | B — counts-only grouping now; OB3.2 derives the failing stage/gate and filters with its own queries
- Recommended default: A — §7 (:483) pins "with the failing stage/gate named from `stages`/`gate_outcomes`" and §6.3 (:456) requires the TUI to read through the same functions, so the detail must live in the shared structure, and OB3.2's `--reason`/`--since`/`--until` need a function-level home
- Pin: `aidw/observability.py:failures`
- Costs: A — a slightly larger query surface than OB2.2's own done-condition names (justified by its consumers); B — OB3.2 and OB4.1 each invent a second query path for the same facts, exactly the drift the one-rendering rule forbids

### 6. The `since`/`until` bound semantics at the function level

- Options: A — inclusive UTC calendar-date bounds on the run's `created_at` day (`since <= day <= until`), parameters typed as date strings, either optional | B — half-open timestamp interval `[since, until)` over the raw `created_at` stamp
- Recommended default: A — §6.2's placeholders are `<date>` (:440, :442), the Notes pin day bucketing to the UTC date of `created_at`, and "this week" reads inclusively at both ends
- Pin: `aidw/observability.py:stats`
- Costs: A — a caller wanting sub-day precision cannot express it (out of scope at this scale); B — finer-grained, but `--until 2026-12-08` silently excludes that whole day, the classic off-by-one the operator will hit

### 7. The ordering that makes the returned structures "stable"

- Options: A — deterministic key order: stat groups sorted ascending by group key (model name, ISO day, workflow), failure/active rows newest-first by `created_at` with a `(repo_slug, run_id)` tie-break | B — magnitude order (cost-descending groups, severity-ordered reasons), presentation-friendly but value-dependent
- Recommended default: A — equal inputs then always produce byte-equal structures (the property the tests and the future `--json` pin cheaply), and any presentation layer can re-sort without re-querying
- Pin: `aidw/observability.py:stats`
- Costs: A — the CLI/TUI must sort by cost themselves for a "top spenders" view (a one-line sort over returned rows); B — the default view is prettier, but ordering shifts whenever a value changes, so "stable structure" tests must sort before comparing anyway

## Decision

- decision 1 :: A — purity is literal over a caller-owned connection, and §9's rebuild rule stays with the commands it names
- decision 2 :: A — frozen dataclasses follow the module's own `Outcome`/`SyncResult` precedent and pin the shared shape
- decision 3 :: A — the phase's operator question defines "recent" as this week, and the scale bounds the window
- decision 4 :: A — `running` carries no reason and §8/AC-4 route it to active, so the literal filter is narrowed by the document's own rules
- decision 5 :: A — §7's failing-stage/gate detail and §6.3's one-rendering rule put the detail and filters in the shared function, not in each consumer
- decision 6 :: A — §6.2's `<date>` placeholders and the UTC-day Notes imply inclusive calendar-date bounds
- decision 7 :: A — key-sorted groups and newest-first rows make equal inputs produce byte-equal structures, which is what "stable" must mean for tests and `--json`

## Coverage

- entry ::   - Done when: 
- decision 1 :: `aidw/observability.py` exposes pure read functions
- entry ::  — summary (today's outcome⏎    counts, active runs, 
- decision 3 :: recent failures
- entry :: , today's cost), stats (group by model/day/workflow⏎    over cost/tokens/duration, with 
- decision 6 :: `--since`/`--until`
- entry ::  and repo filters), failures⏎    (non-
- decision 4 :: `succeeded`
- decision 5 ::  grouped by reason
- entry :: ), and active (all `is_active` rows across repos) — each⏎    returning 
- decision 7 :: a stable 
- decision 2 :: structure the CLI and the TUI/web share
- entry :: ; and the new tests are green.
