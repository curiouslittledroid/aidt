# Phase 10: Run observability

`aidw runs list` and `aidw runs show` answer one run at a time. Nothing answers the
questions an operator actually asks between runs: what ran today, what did it cost, which
model is costing the most, which runs failed this week and why, and what is running right
now across every repo in the state root. The data is already recorded — every
`<state root>/<repo-slug>/runs/<run-id>/state.json` carries the stages, models, usage,
timestamps, statuses and gate outcomes. This phase builds the layer that reads and
aggregates it.

The design of record is [`run-observability.md`](../specs/run-observability.md); the decision
row is §17 Z84. Read the document before the first task — this file orders the work, it
does not restate the contract.

Three properties shape every task below, and none may be re-decided inside one of them:

- **Read-only over recorded state.** The layer reads `state.json` and the worktree locks;
  it never adds a write path. `SCHEMA_VERSION` stays 1 and the H0.1 two-writer model is
  untouched; the only new artifact is a delete-safe cache.
- **Derived, not stored.** The failure taxonomy and the SQLite index are computed from
  `state.json`; deleting the database is always safe, and nothing the workflows write
  changes.
- **One package, opt-in extras.** The core CLI adds no hard dependency, `textual` is the
  only new optional dependency, and the HTTP view is the standard library.

Ordering below is the suggested implementation order; the roadmap has no dependency graph,
so prerequisites are named in each entry's `Notes`.

```bash
uv run aidw tasks --phase 10
uv run aidw prompt 10 OB1 OB1.1     # then implement, test, review, PR
```

Parser guard (run after any edit to this file — a missing period after the task id silently
collapses every id and breaks `aidw prompt`):

```bash
uv run python -c 'import pathlib; from aidw.roadmap import load_tasks; t=load_tasks(pathlib.Path("docs/tasks"), "[0-9]* - *.md"); assert t, "no tasks parsed"; bad=[x.task for x in t if "." not in x.task]; assert not bad, f"MISPARSE: {bad}"; print(f"{len(t)} tasks, none collapsed")'
```

Roadmap validator (format errors with file/line/rule):

```bash
uv run aidw tasks --validate
```

The gates every task must keep green (from the repo AGENTS.md, quoted not re-defined):

```bash
uv sync --frozen
uv run --frozen pytest
uv run aidw doctor
uv run aidw agents validate --strict
uv run aidw prompts check
```

### Vocabulary fixed before any task

These names are settled by the contract document and every task below uses them verbatim.
A task that needs to change one amends the contract in the same PR rather than inventing a
synonym.

| Name | Value | Introduced by |
|---|---|---|
| Classifier | `aidw/outcome.py::classify_run(state, *, lock_held)` | OB1.1 |
| Classifier result | `Outcome` — a frozen dataclass of `outcome` and `reason`, `reason` `None` for `succeeded`/`running` | OB1.1 |
| Outcome vocabulary | `succeeded` `failed` `blocked` `aborted` `running` `interrupted` | OB1.1 |
| Reason vocabulary | `gate-red` `stage-error` `author-blocked` `review-blocked` `test-failed` `preflight-refused` (reserved: no writer records it, so no `RunState` carries it) `human-denied` `provider-error` `no-output` `interrupted` `aborted` `unknown` | OB1.1 |
| Index module | `aidw/observability.py` (schema, `sync`, query functions) | OB2.1, OB2.2 |
| Index file | `<state root>/observability.db` (one DB for the whole root) | OB2.1 |
| Commands | `aidw runs summary|stats|failures|sync`; `aidw dashboard`; `aidw dashboard serve` | OB3.1, OB3.2, OB4.1, OB5.1 |
| Optional dep group | `tui = ["textual"]` in `pyproject.toml` | OB4.1 |

Two citation traps, worth stating once:

- **A module this phase creates cannot be cited by name in a task line.** A bare `.md`
  filename in the entry or its `Done when` must resolve *now*, so tasks that create
  `aidw/outcome.py` or `aidw/observability.py` name them in prose and put the exact path in
  `Deliverable`.
- **Design section numbers must exist.** This phase cites `docs/specs/05-run-state.md` §9.1/§9.2,
  `docs/specs/06-configuration.md` §14, `docs/specs/07-quality.md` §15/§16 and
  `docs/specs/08-decisions.md` §17. The spec document `run-observability.md` carries its own
  `## N` headings, which are not the `§N` citation form; cite that document by filename.
- **A `§N` binds to the `.md` token before it.** Both preflight and the evidence bundle
  read a citation's section from the text between it and the next `.md` token, so
  `` `run-observability.md` … §17 `` claims a `## 17` in *that* file. A section belonging to
  another document must follow that document's own path token, never trail behind it.

## Epic OB0: Design of record

- [x] **OB0.1. Accept the run-observability spec and link it into the design** (docs/specs/08-decisions.md §17)
  - Done when: `docs/specs/run-observability.md` is marked Planned/Agreed; the decision row
    `docs/specs/08-decisions.md` §17 Z84 records it; `docs/specs/index.md` and
    `docs/specs/07-quality.md` §16 cite it;
    `tests/test_specs_layout.py`'s moved-contracts list includes it; the parser guard and
    `uv run aidw tasks --validate` are green and the doc-guard tests (`test_specs_layout`,
    `test_design_doc`, `test_specs`) are green.
  - Deliverable: `docs/specs/run-observability.md` (Agreed), `docs/specs/08-decisions.md` §17 Z84,
    `docs/specs/index.md`, `docs/specs/07-quality.md` §16, `docs/tasks/10 - Run observability.md`,
    `tests/test_specs_layout.py`.
  - Notes: the spec is planned, not implemented, so it has no drift guard yet (the
    `docs/specs/workflow-stages.md` precedent). This entry records the decision; it builds nothing.

## Epic OB1: The failure taxonomy

- [x] **OB1.1. Implement `classify_run`: outcome and reason, derived and deterministic** (docs/specs/05-run-state.md §9.2, docs/specs/08-decisions.md §17)
  - Done when: `aidw/outcome.py` exposes a pure `classify_run(state, *, lock_held)` returning
    an `Outcome` — a frozen dataclass of `outcome` and `reason`, where `reason` is `None` for
    `succeeded`/`running`; every outcome in `succeeded`/`failed`/`blocked`/`aborted`/
    `running`/`interrupted` and every reason in the closed set except the reserved
    `preflight-refused` is reachable from a synthesized `RunState` fixture, and
    `preflight-refused` is asserted unreachable because no writer records it; the precedence
    table and the per-reason predicates are the documented ones, deterministic and pinned;
    the classifier mutates nothing and reads only `RunState` fields plus the `lock_held`
    argument; and the new tests are green.
  - Tests: `tests/test_outcome.py` — one case per outcome, one per reason (eleven; the
    reserved `preflight-refused` gets an unreachability case instead), and one per precedence
    tie; one per Z18 classification-stop mechanism (`spec-gap`, `unclassified`: a `blocked` run
    carrying the denied `approve-task-prompt` gate the stop records) asserting `unknown`, not
    `human-denied` (Z86); a property sweep asserting determinism and no mutation.
  - Deliverable: `aidw/outcome.py` plus its tests.
  - Notes: `interrupted` is `status == running` with `lock_held` false; `running` is
    `status == running` with `lock_held` true. The classifier never reads a DB and never
    writes anything. The precedence order, the per-reason predicates and the reserved reason
    are fixed in `run-observability.md`'s *Reason vocabulary* section and in
    `docs/specs/08-decisions.md` §17 Z85 (this task's own preflight settled them): implement
    them, never re-decide one locally. `human-denied` is the residual gate decision: it
    excludes the prompt loop's own `review-loop`, `spec-gap` and `unclassified` mechanisms, so
    a Z18 classification stop — `blocked` plus a denied `approve-task-prompt` gate with one of
    those two classification mechanisms — classifies `unknown`, not `human-denied` (Z86).

- [x] **OB1.2. Use the taxonomy in `aidw runs list`/`show` and the workflow final status line** (docs/specs/05-run-state.md §9.3, docs/specs/06-configuration.md §14)
  - Done when: `aidw runs list` and `aidw runs show` print the taxonomy in place of the bare
    `status` word — `outcome (reason)` whenever `Outcome.reason` is not `None`, and the bare
    `outcome` for `succeeded`/`running`, so an `aborted` run reads `aborted (aborted)` and an
    `interrupted` one `interrupted (interrupted)` — taking each `running` record's `lock_held`
    from a new read-only `aidw.lock.is_held(state_root, worktree)` probe that tests the flock
    without taking it, so a live run prints `running` and a dead one
    `interrupted (interrupted)`; each `state.json`-writing workflow (`prompt`/`implement`/
    `review`/`fix`/`approve`, and `preflight`) prints one new terminal line
    `status: <outcome> (<reason>)`, bare for `succeeded`, computed from
    `classify_run(state, lock_held=False)` on every terminal exit, with the existing
    `… complete` and stderr lines left in place and the chain engine out of scope; the bytes
    of `state.json` are unchanged; and the pinned-string tests are re-baselined.
  - Tests: `tests/test_cli.py` (runs list/show wording: the bare `succeeded`/`running` form,
    the `aborted (aborted)`/`interrupted (interrupted)` form, and the live/dead `running`
    split through the probe), `tests/test_lock.py` (the probe is read-only: it reports a held
    lock without taking it and creates nothing), the workflow tests that pin each workflow's
    own terminal lines (`prompt`/`implement`/`review`/`fix`/`approve`/`preflight`), and
    `tests/test_report.py` (`outcome_line` and `final_status_line` rendering).
  - Deliverable: `aidw/report.py` (`outcome_line`, `final_status_line`), `aidw/cli.py`
    (`runs list`/`show` and their probe call), `aidw/lock.py` (`is_held`), and the
    `aidw/workflows/{prompt,implement,review,fix,approve,preflight}.py` call sites.
  - Notes: this is the one user-visible presentation change in the phase; it is wording-only,
    never a state change. The three readings this entry left open are fixed by its preflight
    (10-OB1.2) and recorded in `docs/specs/08-decisions.md` §17 Z88: the parenthetical is
    printed exactly when `reason` is not `None` (so `aborted (aborted)`/
    `interrupted (interrupted)` are literal and `succeeded`/`running` stay bare); `lock_held`
    comes from the read-only `aidw.lock.is_held` probe, never `acquire`; and the final status
    line is one new additive `status: <outcome> (<reason>)` line per `state.json`-writing
    workflow, never an amended `… complete` line and never the chain engine (`chain.json`,
    not `state.json`). Implement them; do not re-decide one locally.

## Epic OB2: The derived index

- [x] **OB2.1. Build the SQLite index and `sync`** (docs/specs/run-observability.md §4, §5, docs/specs/05-run-state.md §9.1, docs/specs/08-decisions.md §17)
  - Done when: `aidw/observability.py` opens `<state root>/observability.db` in WAL mode and
    `sync` walks every `<repo-slug>/runs/*/state.json` under the state root, upserts
    `runs`/`stages`/`gate_outcomes` rows plus one `repos` row per walked slug and the `meta`
    rows, computes the derived `outcome`/`reason`/`is_active` and all eight `runs` totals
    columns by the derivations pinned in `run-observability.md` §4.1, skips a run directory
    whose `state.json` mtime is at or before the ISO-8601 `last_sync_at` stamped at sync start
    (unless `--full`), drops rows whose run directory is gone and a removed `<repo-slug>`
    directory's `repos` row with them, and replaces a corrupt DB by deleting the file and
    recreating the schema; a test proves no `state.json` is modified; and the new tests are
    green.
  - Tests: `tests/test_observability.py` — sync over a temp state tree, the five tables' row
    shapes (including the eight totals columns, `repos.root` and the JSON-encoded
    `gate_outcomes.command`), run- and repo-level delete-on-rescan, the mtime skip against the
    start-stamped `last_sync_at`, `--full`, corrupt-DB whole-file rebuild, one unreadable run
    does not block the rest.
  - Deliverable: `aidw/observability.py` (schema + `sync`) plus its tests.
  - Notes: the index is a cache; deleting it is always safe. No workflow reads or writes it;
    `sync` is the only writer. Every seam this entry left open is fixed in
    `run-observability.md` §4/§4.1/§5/§8/§9 and in `docs/specs/08-decisions.md` §17 Z92 — the
    eight totals columns' derivation, the state-root argument's meaning, `is_active` from the
    read-only probe, the dedicated `observability.db.lock`, `repos.root`, whole-file
    corrupt-DB replacement, `last_sync_at`'s ISO-8601 start stamp, the repo-level delete scope
    and `gate_outcomes.command`'s JSON encoding. Implement them; do not re-decide one locally.

- [x] **OB2.2. Provide the query functions** (docs/specs/07-quality.md §16)
  - Done when: `aidw/observability.py` exposes pure read functions that take a caller-owned
    `sqlite3.Connection` and only SELECT — no `open_db`, mkdir, schema creation or write, because
    the missing/corrupt-DB rebuild and the lazy sync stay with the query commands that own them —
    summary (today's outcome counts, active runs, the last seven UTC days of failures newest
    first, today's cost), stats (group by model/day/workflow over cost/tokens/duration, with
    inclusive UTC calendar-date `since`/`until` filters and a `repo` filter), failures (the
    outcomes carrying a reason — `failed`/`blocked`/`aborted`/`interrupted`, never `running` —
    grouped by reason, each group naming its failing stage/gate from `stages`/`gate_outcomes`,
    with `reason`/`since`/`until`/`repo` filters) and active (all `is_active` rows across
    repos) — each returning a frozen dataclass of primitives and lists of frozen dataclasses the
    CLI and the TUI/web share, ordered deterministically (stat groups ascending by group key;
    failure and active rows newest first by `created_at`, `(repo_slug, run_id)` breaking ties);
    and the new tests are green.
  - Tests: `tests/test_observability.py` — aggregation correctness on a seeded index
    (cost/token/duration sums, day bucketing, reason grouping, active set), the seven-UTC-day
    recent-failures window at both edges, `running` absent from `failures` while
    `failed`/`blocked`/`aborted`/`interrupted` are grouped with their failing stage/gate
    named, the inclusive `since`/`until` day bounds and the `reason`/`repo` filters, each
    structure's deterministic order, and that a call only SELECTs: no file, schema, row or
    `state.json` is created or changed.
  - Deliverable: `aidw/observability.py` query functions plus their tests.
  - Notes: days are UTC from `runs.created_at`; `model` comes from `stages.model`
    (`qualified_model`). No materialized tables. Every seam this entry left open is fixed in
    `run-observability.md` §7 and `docs/specs/08-decisions.md` §17 Z105 — purity over a
    caller-owned connection with the rebuild and the lazy sync left to the commands, the frozen
    dataclasses, the seven-UTC-day recent window, the reason-carrying failures predicate with its
    stage/gate detail and filters, the inclusive date bounds, and the deterministic ordering.
    Implement them; do not re-decide one locally.

- [x] **OB2.1a. Fix the `gate_outcomes` identity so a multi-command gate group can be indexed** (docs/specs/run-observability.md §4, §5, §9, docs/specs/08-decisions.md §17)
  - Done when: `gate_outcomes`'s primary key is `(repo_slug, run_id, ordinal)` — `ordinal`
    being the outcome's 0-based position in the run's append-ordered `gate_outcomes` list and
    the column immediately after `run_id` — with `key`, `tree` and `at` kept as ordinary
    columns for the failures view's detail query, whose `(key, tree, at)` ties it breaks with
    `ordinal ASC`, so a run whose gate outcomes share one `(key, tree, at)` indexes every row
    instead of aborting the sync; `INDEX_SCHEMA_VERSION` is `"2"`, which `open_db` answers by
    replacing the file whole — a stored version that differs from it, and a file whose tables
    exist but carry no `meta.schema_version` row — so an old cache, including the one the
    motivating abort leaves, rebuilds itself with no migration; a `sqlite3.IntegrityError`
    raised inside the per-run savepoint counts one `unreadable` run rather than rolling back
    the whole transaction, with `sqlite3.ProgrammingError` still escaping (the Z94 rule, so a
    wrong statement is never mistaken for damaged evidence); and the new tests are green.
  - Tests: `tests/test_observability.py` — a seeded run carrying a multi-command gate group
    that repeats `(key, tree, at)` (two `GateOutcome`s differing only in `command`/`summary`:
    the `lint`-at-stage-`pr` shape) indexes both rows with `ordinal` 0 and 1 in list order,
    `failures`'s detail still resolves to one of them deterministically — the first-recorded
    row — and the rest of the tree is still reported as synced; a forced collision counts one
    `unreadable` while every other run's rows survive; and a cache left with its tables but no
    `meta.schema_version` row is replaced whole, so the sync succeeds instead of raising.
  - Deliverable: `aidw/observability.py` (the `gate_outcomes` primary key,
    `INDEX_SCHEMA_VERSION`, the per-run guard) plus its tests.
  - Notes: found by running 10-OB2.2's integration guide, scenario L4, against this machine's
    real state root — six runs already carry such a group, because the `pr` stage's `lint`
    gate records `aidw doctor`, `aidw agents validate --strict` and `aidw prompts check` and
    two of them land in the same second. `sync` therefore raised `IntegrityError`, rolled the
    transaction back and left the cache empty, which is exactly the index OB3.1 would have
    shipped against; the same shape is legal for any gate group, so this is a wrong identity
    in the §5 schema rather than damaged history. Rejected: `INSERT OR REPLACE` on the present
    key, which keeps one row per group and silently drops the other's evidence (doctor's 26
    checks and the agents/prompts checks are separate results); and adding `command` to the
    key, which a same-command retry inside one second collides on again. The ordinal cannot
    collide, because the list is append-only. The cache state the abort leaves is a file whose
    `meta` rows rolled back after the DDL committed, so the rebuild answer must cover a
    tables-exist-but-no-`schema_version` file as well as a versioned old cache. Record the
    change as a new row in
    `docs/specs/08-decisions.md` §17 and land this before OB3.1 — it is the first consumer that
    would show an empty index to an operator.

## Epic OB3: CLI views

- [x] **OB3.1. Ship `aidw runs summary` and `stats`** (docs/specs/06-configuration.md §14)
  - Done when: `aidw runs summary` prints the summary and exits 0 (on an empty root the
    literal `no runs` line `runs list` prints); `aidw runs stats --by
    model|day|workflow --metric cost|tokens|duration|all --since/--until --repo --json`
    prints the aggregates, with `--json` emitting the full `StatsView` dict whatever
    `--by`/`--metric` select, and `summary` staying text-only; both actions attach flat to
    the existing `runs` command, so `--repo` is `stats`'s slug filter while
    `list`/`show`/`resume` still refuse it with the exit-2 usage error naming the global
    placement; both views sync lazily when the DB is missing or stale, read the existing DB
    with a one-line stderr note when a peer holds the sync lock past the timeout, and name a
    skipped-damaged-run count on stderr when that sync skipped any; and the new tests are
    green.
  - Tests: `tests/test_cli.py` — summary/stats text and `--json` shapes against a seeded
    state tree, the literal `no runs` empty root, `stats`'s `--repo` slug filter beside the
    non-`stats` exit-2 refusal, a missing or stale DB syncing before the view, the
    lock-timeout stale read with its stderr note, and the skipped-damaged-run note.
  - Deliverable: `aidw/cli.py` (`runs summary`/`stats`) and `aidw/report.py` rendering.
  - Notes: no new hard dependency. The views call `sync` lazily when the DB is missing or
    stale. Every seam this entry left open is fixed in `run-observability.md` §6.2, §7.1, §9
    and `docs/specs/08-decisions.md` §17 Z107 — the flat `runs` action command, `--repo` as
    `stats`'s redeclared slug filter, `--json` as the full `StatsView` dict, the lazy sync
    OB3.2 extends to `failures`/`list`/`show` rather than introduces, the lock-timeout stale
    read with its stderr note, the skipped-run note, the literal `no runs` and `summary`'s
    text-only surface. Implement them; do not re-decide one locally.

- [x] **OB3.2. Ship `aidw runs failures` and `sync`, and add `--json` to `list`/`show`** (docs/specs/06-configuration.md §14)
  - Done when: `aidw runs failures [--reason <r>] [--since/--until] [--json]` groups
    the reason-carrying runs — `failed`/`blocked`/`aborted`/`interrupted`, never `running` —
    by taxonomy reason and names the failing stage or gate, printing `no failures` when
    nothing matched; `aidw runs sync [--full]` rebuilds the index and reports one counts
    line, exiting 1 only when a peer holds the sync lock; `aidw runs list`/`show` gain
    `--json`; the lazy sync-on-query runs before each view when stale and never fails
    `list`/`show`; and the new tests are green.
  - Tests: `tests/test_cli.py` — failures grouping/filter and its `no runs`/`no failures`
    empty forms with `--reason`'s exit-2 refusal, sync's counts line and exits, `--json` on
    list/show (container, row keys, the `reason`/`branch` null rules), staleness-triggered
    sync.
  - Deliverable: `aidw/cli.py` (`runs failures`/`sync` and the extended lazy-sync wiring),
    `aidw/report.py` (`failures_lines`).
  - Notes: `--json` on `list`/`show` emits the same content as the text form (the
    `aidw run --list --json` precedent, Z30) — one `{"runs": [...]}` object for `list` and a
    structured object for `show`; the shapes are pinned in `run-observability.md` §6.2/Z109.

## Epic OB4: TUI

- [ ] **OB4.1. Ship the `aidw dashboard` TUI as an opt-in extra** (docs/specs/07-quality.md §16)
  - Done when: `pyproject.toml` gains a `tui = ["textual"]` optional group, mirrored into the
    dev group so the frozen gate runs the TUI tests; `aidw dashboard` opens an interactive view
    (summary header, filterable run table, cost-by-model and cost-by-day panels, `enter` to
    open a run's details) over the §7.1 query functions — the OB2.2 four plus the new `runs`
    view; the command exits 1 with one message naming the `tui` extra and its install command
    when `textual` is not installed; and the component tests are green.
  - Tests: `tests/test_dashboard.py` — the query/rendering layer (no terminal automation
    required for v1, executed because `textual` is in the dev group), the missing-`textual`
    exit 1 and its install line, and the `runs show` rendering re-baselined on the renderer the
    detail panel now shares.
  - Deliverable: `aidw/dashboard.py` plus the `tui` extra and its `textual` mirror in the dev
    group; `aidw/report.py`'s shared `runs show` renderer and the `aidw/cli.py` extraction it
    comes from.
  - Notes: the TUI reads the index through the same functions as the CLI — the OB2.2 four and
    the `runs` view this task adds — and filters them in memory over one fetched set, so there
    is one rendering of the data.

## Epic OB5: HTTP view

- [ ] **OB5.1. Ship `aidw dashboard serve` over stdlib HTTP** (docs/specs/06-configuration.md §14, docs/specs/07-quality.md §16)
  - Done when: `aidw dashboard serve [--host 127.0.0.1|0.0.0.0] [--port 8000]` serves a
    read-only JSON API over the OB2.2 functions plus one static page; it binds 127.0.0.1 by
    default and refuses `0.0.0.0` unless `--host 0.0.0.0` is given; every endpoint is
    read-only; and the new tests are green.
  - Tests: `tests/test_dashboard.py` — start on an ephemeral loopback port, assert the JSON
    endpoints, assert the non-loopback refusal without the flag, assert no endpoint writes.
  - Deliverable: `aidw/dashboard_serve.py` (stdlib `http.server`) and the static page.
  - Notes: loopback by default, LAN on explicit opt-in; no auth and no TLS in v1 (documented).

## Epic OB6: Interactive actions and later integrations

- [ ] **OB6.1. Add read-only command actions and first-class views over Phase 08/09 artifacts** (docs/specs/07-quality.md §16)
  - Done when: the surfaces offer read-only actions — "resume this run" renders and offers
    `aidw <workflow> ... --resume`, "open the PR" renders the recorded `pr.url`/`pr.number` —
    never executing or writing; the views gain first-class summaries over Phase 08
    `assessments.jsonl` and Phase 09 eval results when those artifacts exist; and the new
    tests are green.
  - Tests: `tests/test_dashboard.py`/`tests/test_observability.py` — action rendering is
    read-only (no write), and the Phase 08/09 views over fixture corpora.
  - Deliverable: the action-rendering layer and the corpus views.
  - Notes: this task is deliberately last and depends on the Phase 08/09 artifacts existing;
    it invokes existing commands, never new write authority.
