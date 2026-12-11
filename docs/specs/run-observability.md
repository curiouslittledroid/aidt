# Run observability — a presentation and history layer for `aidw` runs

**Status.** **Partially implemented.** The taxonomy (§3), the derived index (§4–§5, §8–§9),
the CLI surfaces (§6.2) and the `aidw dashboard` TUI (§6.3) shipped in Phase 10 OB1–OB4; the
HTTP view (§6.4) is pending. It is the design of record for the run-observability presentation
layer, written before the code so the vocabulary, the storage rule and the surface split are
settled once rather than negotiated per task. Implementation is Phase 10, tracked in
`docs/tasks/10 - Run observability.md`. The decision row that records this document is
§17 **Z84**; where this document and a task's implementation disagree, the implementation
wins and this document is the bug.

**Agreed (2026-12-07).** The document was reviewed and accepted before any task was
authored. The choices it fixes are therefore decisions, not drafts: the derived failure
taxonomy and its closed vocabulary (§3), the derived, delete-safe SQLite index (§4), the
one-package / opt-in-extras surface split (§6), the active-means-lock-held rule (§8), and
the read-only v1 boundary (§6.5). A task that needs one changed amends this document in
the same PR and records the new decision in `docs/specs/08-decisions.md` §17 — it does not
re-decide it locally.

**Amended (10-OB1.1 preflight).** The four choices §3 deliberately left to the implementation
task are now settled and written down here rather than re-decided in the code: the precedence
order (§3.2), the per-reason `RunState` predicate for every reason (§3.2), the reservation of
`preflight-refused` as a reason no `RunState` can currently carry (§3.2), and the `Outcome`
container's shape (§3). The decision row is §17 **Z85**; the implementation task is OB1.1 in
`docs/tasks/10 - Run observability.md`.

**Amended again (10-OB1.1 prompt review).** §3.2's `human-denied` predicate as Z85(c) wrote it
also matched the records Z18's two classification stops write, so the `unknown` row's note and
the predicate column could not both be literal: the stops record a denied
`approve-task-prompt` gate whose mechanism is `spec-gap`/`unclassified`, which `mechanism !=
"review-loop"` accepts at rank 6. The predicate now excludes all three mechanisms the prompt
loop writes for itself, so the stops land on `unknown` as the row says. The decision row is §17
**Z86**.

**Amended (10-OB1.2 preflight).** The phase's one user-visible presentation change is fixed
here as three literal rules rather than left to the task that ships it: the `(reason)`
parenthetical is printed exactly when `reason` is not `None` (§3.3), `runs list`/`show` read
`lock_held` from a new read-only `aidw.lock.is_held` probe (§3.3, §8), and "the workflows'
final status line" is one **new** `status: <outcome> (<reason>)` line per `state.json`-writing
workflow, never an amended `… complete` line and never the chain engine (§3.3). The decision
row is §17 **Z88**; the implementation task is OB1.2 in `docs/tasks/10 - Run observability.md`.

**Amended (10-OB2.1 preflight).** The index's sync semantics are fixed here as literal rules
rather than left to the task that builds them: the `runs` totals columns' derivation (§4.1) and
all eight of them populated (§5), the meaning of the state-root argument (§4.1), `is_active`
from the read-only probe (§8), the sync lock file (§4), `repos.root` (§5), whole-file
corrupt-DB replacement (§4, §9), `last_sync_at`'s ISO-8601 start-time form (§4.1, §5), the
repo-level delete scope (§4.1) and `gate_outcomes.command`'s JSON encoding (§5). The decision
row is §17 **Z92**; the implementation task is OB2.1 in `docs/tasks/10 - Run observability.md`.

**Amended (10-OB2.2 preflight).** The query functions' seams are fixed here rather than left to
the task that writes them: purity is literal over a caller-owned connection and the four views
return frozen dataclasses (Z105(a)–(b)); `summary`'s recent failures are the last seven UTC
days (Z105(c)); `failures` covers every outcome carrying a reason and never `running`
(Z105(d)), returns per-reason rows naming the failing stage/gate and filters by
`reason`/`since`/`until`/`repo` (Z105(e)); `since`/`until` are inclusive UTC calendar dates
(Z105(f)); and every returned structure is deterministically ordered (Z105(g)). §7.1 is the
one place the API is fixed. The decision row is §17 **Z105**; the implementation task is OB2.2
in `docs/tasks/10 - Run observability.md`.

**Amended (10-OB2.1a preflight).** §5's `gate_outcomes` identity is corrected here rather than
left to the task that fixes it: the primary key is `(repo_slug, run_id, ordinal)`, with `ordinal`
the outcome's **0-based** position in the run's append-ordered list and its column immediately
after `run_id`, while `key`, `tree` and `at` stay ordinary columns for the failures detail, whose
`(key, tree, at)` ties the query breaks with `ordinal ASC` (§5, §7.1). The whole-file replacement
answer also covers a cache whose tables exist but carry no `meta.schema_version` row — the state
a failed first sync leaves — so "an old cache rebuilds itself with no migration" is true for
that state too, and the per-run savepoint counts a `sqlite3.IntegrityError` as one `unreadable`
run while `sqlite3.ProgrammingError` still escapes (§9). The decision row is §17 **Z106**; the
implementation task is OB2.1a in `docs/tasks/10 - Run observability.md`.

**Amended (10-OB3.1 preflight).** The `runs summary`/`stats` surface's seams are fixed here
rather than left to the task that ships them: both actions attach to the existing **flat**
`runs` action command, with their options declared on it (Z107(a)); `--repo` on `runs` is
`stats`'s slug filter, a redeclaration of the global spelling, and every other action still
refuses it with the exit-2 usage error naming the global placement (Z107(b)); `--json` always
emits the full `StatsView` dict, with `--by`/`--metric` selecting the text rendering only
(Z107(c)); this task's two views wire the lazy sync and OB3.2 extends it to
`failures`/`list`/`show` rather than introducing it (Z107(d)); a sync lock held past the
timeout reads the existing DB with a one-line stderr note, exiting 1 only when the DB cannot
be opened at all (Z107(e)); a lazy sync that skipped damaged runs names the count on stderr
(Z107(f)); the empty-root form is the literal `no runs` `runs list` prints (Z107(g)); and
`summary` is text-only, `--json` being `stats`'s (Z107(h)). §6.2, §7.1, §9, §11 and §12 are
the places they are written down. The decision row is §17 **Z107**; the implementation task is
OB3.1 in `docs/tasks/10 - Run observability.md`.

**Amended (10-OB3.2 follow-up).** §9 gains the check that closes the state Z110(g) could only
contain. A cache whose tables and `meta.schema_version` are current but one of whose columns
was renamed, dropped or added — by a hand edit, never by this toolkit — is now a **third**
whole-file replacement trigger rather than a permanent exit-1 refusal, because the columns are
compared on open against the one `_COLUMNS` source the DDL and every `INSERT` derive from: a
mismatch can only come from a foreign file, never from a code defect. So `aidw runs sync` is
the recovery it is documented to be, a query command heals the cache itself, and the read
side keeps its refusal for the case it alone faces — a peer holding the sync lock, so the
repair cannot run. The decision row is §17 **Z111**.

**Amended (10-OB3.2 preflight).** The `failures`/`sync` surface and the two new `--json` shapes
are fixed here rather than left to the task that ships them: `failures` renders the shipped
reason-carrying query rather than a literal non-`succeeded` scan, `--reason` is validated
against the closed vocabulary at exit 2, its text form is a `report.py` renderer whose empty
cases are `no runs` (no runs at all) and `no failures` (nothing matching), and `--json` is the
full *filtered* `FailuresView` dict; `sync` reports one `SyncResult` counts line and exits 0
with the unreadable stderr note, exits 1 only on `SyncLockTimeout`, and refuses `--json`; the
lazy sync extends to `failures`/`list`/`show` best-effort, with `list`/`show` keeping
`state.json` as their source and never failing on an index error; and `list --json`/
`show --json` pin their containers, row keys and null rules. §4, §6.2, §7.1, §9, §11 and §12
are the places they are written down, and `docs/specs/06-configuration.md` §14's `runs`
synopsis now lists `failures`/`sync` and the `--json` on `list`/`show`. The decision row is
§17 **Z109**; the implementation task is OB3.2 in `docs/tasks/10 - Run observability.md`.

**Amended (10-OB4.1 preflight).** §6.3's TUI surface is fixed here rather than left to the task
that ships it: the run table is fed by a **fifth** pure query function `runs` — the only reading
that satisfies both the table and §7.1's one-query-path rule, since the OB2.2 four cannot list a
succeeded run older than seven days — whose `model` filter is a `stages` join (§7.1,
Z112(a)); filtering and sorting happen in memory over views fetched once at open (Z112(b)); the
`textual` dependency is mirrored into the `[dependency-groups]` dev list so the unchanged frozen
gate executes the component tests (Z112(c)); a missing `textual` is one stderr line naming the
`tui` extra and its install command at exit 1 (§9, Z112(d)); `enter` opens the `runs show`
rendering of the row's own `state.json` through a renderer shared from `aidw/report.py`
(Z112(e)); the lifecycle is sync-on-open plus a manual refresh, with §9's notes in an in-app
status area (Z112(f)); and the command is a flat action surface whose default action is the TUI
(Z112(g)), in `aidw/dashboard.py` (Z112(h)). §6.3, §7.1, §9, §11 (AC-11) and §12 are the places
they are written down, and `docs/specs/06-configuration.md` §14 gains the `aidw dashboard`
synopsis and exit 1's unusable-environment meaning. The decision row is §17 **Z112**; the
implementation task is OB4.1 in `docs/tasks/10 - Run observability.md`.

---

## 1. Purpose and scope

`aidw` already records everything needed to answer "what ran, what did it cost, what
failed and why" — it is spread across `<state root>/<repo-slug>/runs/<run-id>/state.json`
and the per-stage `.meta.json` files (§9.1). What does not exist is any *aggregate* view
of that data: today the operator can `aidw runs list` and `aidw runs show <id>` one run at
a time, and has no answer to "what did I spend today", "which model is costing me the
most", "which runs failed this week and why", or "what is running right now across my
repos".

This design adds a read-oriented presentation layer over the recorded run state:

- a small set of **CLI views** (`aidw runs summary`, `aidw runs stats`, `aidw runs
  failures`) with `--json` output for scripting;
- an **interactive TUI** and a **local-network HTTP view** as opt-in extras;
- a **derived, delete-safe SQLite index** of the run state that makes the cross-repo,
  cross-day aggregations cheap without ever becoming the source of truth;
- a **closed failure taxonomy** used both by these views and by `aidw`'s own run output,
  so a run is described with one vocabulary everywhere.

**In scope:** one operator, one machine, two or more target repos sharing one state root.
Aggregation across model, day and workflow; cost, token and duration metrics; trends over
time; failure reasons; active runs. Read-only views first, interactive actions (resume,
open PR) as a later, explicitly-scoped addition.

**Out of scope (v1):** multi-machine or team aggregation (the state root is machine-local
by design, §9.1), any authentication or authorization, and writing run data through the
index (the index is read-only; `aidw` keeps writing `state.json` exactly as it does now).

## 2. The data already exists

The presentation layer is a *reader* of records the workflows already write. It adds no
new data capture. The inputs are:

- `RunState` from each `state.json` — run id, workflow, `created_at`, `status`,
  `git.branch`/`base`, `task` coordinates, `pr.number`, `toolkit_version`, `config_hash`,
  and the `stages`, `gates`, `gate_outcomes` lists (§9.2);
- `StageRecord` per stage — `agent`, `model`, `status`, `exit_code`, `stop_reason`,
  `attempts`, `duration_seconds`, `cost_usd`, `usage` (input/output/cache/reasoning/total
  tokens and cost), `tool_seconds`, `generation_seconds`, `error` (§9.2);
- the worktree lock files at `<state root>/<repo-slug>/locks/<path>.lock` (§9.1), the
  source of truth for "is a run live right now".

Nothing in this design changes what is *recorded*. `SCHEMA_VERSION` stays 1, the
`state.json` writers (the workflow process and `aidw gate run` subprocesses, H0.1) are
untouched, and a run written by an older toolkit loads and classifies exactly as it does
today.

## 3. The failure taxonomy

The single most load-bearing choice in this design is a **closed, derived vocabulary** for
describing how a run ended. Today that answer is spread across several fields —
`status`, per-stage `stop_reason`/`exit_code`/`error`, the prompt author's `blocked:` line,
the review-loop verdict, gate outcomes — and the human has to assemble it.

The taxonomy is a pure function

```text
classify_run(state: RunState, *, lock_held: bool) -> Outcome
```

computed at presentation time. `Outcome` is a frozen dataclass of exactly two fields —
`outcome: str` and `reason: str | None` — and `reason` is `None` for the `succeeded` and
`running` outcomes, which carry no failure reason. Frozen rather than a `NamedTuple` or a
`TypedDict` so the determinism/no-mutation property sweep can assert a returned value cannot
be edited in place, and `None` rather than a `""` sentinel so "no failure reason" needs no
special case in any reader (decision 4 of the OB1.1 preflight, `docs/specs/08-decisions.md`
§17 Z85). It is **never written back into `state.json`**: the stored
`status` values (`succeeded`/`failed`/`blocked`/`aborted`/`running`, §9.2) are unchanged,
so the classification is reproducible from the record and there is no migration and no
third writer. The index (§4) stores the *derived* `outcome`/`reason` columns as a cache,
not as authority.

### 3.1 Outcome vocabulary

| Outcome | Derivation |
|---|---|
| `succeeded` | `status == succeeded` |
| `failed` | `status == failed` |
| `blocked` | `status == blocked` (needs a human; not a defect) |
| `aborted` | `status == aborted` (operator aborted the run) |
| `running` | `status == running` **and** the run's worktree lock is held |
| `interrupted` | `status == running` **and** no live lock — the process died without a terminal write (the V1(e) "still running" case) |

`interrupted` is deliberately a distinct outcome rather than a hidden state: the operator
asked for no separate "stale runs" view, and an interrupted run is the honest answer to
"what is not running and not finished". It surfaces under failures, not under "active".

### 3.2 Reason vocabulary (for non-`succeeded` outcomes)

`reason` is `None` exactly for the `succeeded` and `running` outcomes; every other outcome
carries one reason from this closed set. The third column is the predicate over `RunState`,
written down because three of the mappings are not the obvious reading of the "Meaning"
column — `author-blocked` records no gate and leaves the author stage `succeeded`,
`no-output` leaves its own stage `succeeded` while the run becomes `failed`, and
`provider-error`'s wording used to name an `errorMessage` field `StageRecord` does not have —
and a wrong predicate silently mislabels a run (decision 3 of the OB1.1 preflight,
`docs/specs/08-decisions.md` §17 Z85).

| Reason | Meaning | Predicate over `RunState` |
|---|---|---|
| `gate-red` | a recorded `gate_outcomes` row is not `passed` | any `gate_outcomes` row with `status != "passed"` |
| `provider-error` | the provider failed the call (402, network, provider error) | any stage with `stop_reason == "error"`, or an `error` beginning `provider error:` — the runner folds the provider's `errorMessage` there, so no `errorMessage` field is read |
| `no-output` | a stage exited 0 with no final text (U1) | any stage with `exit_code == 0`, `status == "succeeded"` and `artifacts.get("out") is None` |
| `stage-error` | a stage failed (`status == failed`) with no more specific reason | `status == "failed"` with a stage whose `status == "failed"`, and none of the three more specific signals above |
| `test-failed` | `implement`'s in-scope tester `Fail` verdict (Z10) | `status == "blocked"` and `pr.get("test_verdict") == "Fail"` |
| `human-denied` | a human gate decision recorded `denied` (not the prompt loop's own refusal) | a `gates` entry with `decision == "denied"` and `mechanism` not in `{"review-loop", "spec-gap", "unclassified"}` |
| `review-blocked` | terminal review verdict `Request changes`/`Blocked`, or M2's approve-with-blocking-findings | a `gates` entry with `decision == "denied"` and `mechanism == "review-loop"` |
| `author-blocked` | the task-prompt author reported `blocked:` (L1.3) | `workflow == "prompt"`, `status == "blocked"`, no denied `gates` entry and no `test_verdict` key |
| `preflight-refused` | a preflight refusal (spec gap, base branch, missing PR, safety) | **none — reserved**, see below |
| `interrupted` | derived as in §3.1 | `status == "running"` with no live lock; the reason equals the outcome |
| `aborted` | `status == aborted` | `status == "aborted"`; the reason equals the outcome |
| `unknown` | nothing above matched | the fallback, and also where Z18's `spec-gap`/`unclassified` gate blocks land — a denied `approve-task-prompt` gate with either mechanism is excluded from `human-denied` precisely so it reaches this row |

**The prompt loop's own refusals are not human denials.** `human-denied` is the *residual*
gate decision: a recorded denied gate whose mechanism is none of the three the `prompt` loop
writes for itself — `review-loop` (terminal `Request changes`, `Blocked`, M2's
approve-with-blocking-findings) and Z18's two classification stops `spec-gap` and
`unclassified`. The stops record exactly such a denied gate:
`_record_review_outcome(..., decision="denied", mechanism=mechanism)` at the
classification-stop site, followed by `_mark_blocked` (`aidw/workflows/prompt.py`). Without
the exclusion that record satisfies
`human-denied` at rank 6 and never reaches `unknown`; with it the two stops fall through
`test-failed`, `human-denied`, `review-blocked` and `author-blocked` (which requires *no*
denied gate) to `unknown`. That three-way split is not new: `blocked_resume_reason` already
distinguishes "denied by the review loop", "denied by the task review's finding
classification" and "denied by a human decision" by exactly this mechanism set. An earlier
wording of this row said only `mechanism != "review-loop"`, which contradicted the `unknown`
row above; §17 **Z86** records the correction.

**`preflight-refused` is reserved, not reachable.** Every preflight refusal — a cited-spec
gap (Z19: it "refuses exit 3 before `load_all`, branch setup and `create_run`, so a refused
run leaves no run directory"), a stale base branch, a missing PR or worktree, and the safety
refusals — happens before `create_run`, so no `state.json` and therefore no `RunState` exists
for one; the shared ladder prints and exits without recording anything. `RunState` has no
field a refusal could key on, and inventing one (a denied `gates` entry with a `preflight`
mechanism, say) would be a representation no writer produces. The word stays in the closed
vocabulary because the refusal is real to the operator and the eventual fix is to record
refusals, not to drop the reason; until then `classify_run` never returns it, and the
reachability test asserts exactly that rather than inventing a fixture no writer could make
(decision 2 of the OB1.1 preflight, `docs/specs/08-decisions.md` §17 Z85).

**Precedence.** The status-keyed reasons short-circuit first: `status == "aborted"` is
`aborted`, and `status == "running"` is `running` with the lock held or `interrupted` without
it, before any predicate is consulted. Otherwise a deterministic precedence resolves the
ambiguity — for example a `failed` run whose stage both produced no output and recorded a red
gate is `gate-red`, because the gate verdict is the more actionable fact — and the first
matching rank wins, in exactly this order (decision 1 of the OB1.1 preflight,
`docs/specs/08-decisions.md` §17 Z85):

| Rank | Reason | Why here |
|---|---|---|
| 1 | `gate-red` | the gate verdict is the more actionable fact (the worked example above) |
| 2 | `provider-error` | the most specific stage-level failure: the model never answered |
| 3 | `no-output` | the stage "succeeded" and produced nothing (U1) |
| 4 | `stage-error` | the failed branch's fallback, and its last rank |
| 5 | `test-failed` | the blocked branch starts here: a recorded `Fail` verdict |
| 6 | `human-denied` | a person's explicit refusal |
| 7 | `review-blocked` | the review loop refused the work |
| 8 | `author-blocked` | the author reported the blocker itself |
| 9 | `unknown` | nothing matched |

### 3.3 One vocabulary everywhere

The same classifier drives three surfaces so they cannot drift:

1. the presentation layer's `summary`/`failures` views;
2. `aidw runs list` and `aidw runs show`, which print §3's rendering in place of the bare
   `status` word (below);
3. the workflows' final status line — one new terminal line on every `state.json`-writing
   workflow (below).

**The rendering is one form, `outcome (reason)`, and the parenthetical is unconditional.** It
is printed whenever `Outcome.reason` is not `None` and never otherwise, so the two outcomes
that carry no reason print bare and the two equal-word reasons print redundantly:

| `Outcome` | printed |
|---|---|
| `succeeded` | `succeeded` |
| `running` | `running` |
| `failed` | `failed (<reason>)` |
| `blocked` | `blocked (<reason>)` |
| `aborted` | `aborted (aborted)` |
| `interrupted` | `interrupted (interrupted)` |

There is no "the reason differs from the outcome" exception: §3.2 assigns `aborted` and
`interrupted` their own word as the reason, so suppressing the parenthetical for them would
hide a value the closed vocabulary deliberately carries and leave `aborted (aborted)` a
reader's guess rather than the contract. One formatter, `aidw/report.py:outcome_line`,
produces this string for every surface that prints an `Outcome` (decision 1 of the OB1.2
preflight, `docs/specs/08-decisions.md` §17 Z88).

**`runs list`/`show` supply `lock_held` from a read-only probe.** §3.1's `running` versus
`interrupted` split cannot come from the record: both are `status == running` in `state.json`,
and only the worktree lock says whether the process is alive (§8). The read path is lock-free
— `list_runs` and `find_run` perform no lock I/O — so the two commands read the fact
themselves through a new **read-only** `aidw/lock.py:is_held(state_root, worktree)` probe that
tests the flock **without taking it**: it never calls `acquire`, never creates or truncates a
lock file, and answers `False` for a worktree whose lock file is absent or unheld. It is
called once per `running` record; every other record is classified with `lock_held=False`,
which no reason predicate reads. A live run therefore prints `running` and a dead one
`interrupted (interrupted)` — the same answer the index-backed views give — rather than every
`running` record being mislabelled in one direction (decision 2 of the OB1.2 preflight,
`docs/specs/08-decisions.md` §17 Z88).

**The final status line is one new line, printed on every terminal exit.** There is no single
terminal line to amend: each `state.json`-writing workflow already prints its own `… complete`
success line and its own stderr failure and block lines, and `docs/specs/05-run-state.md` §9.3
records the run statuses and the per-stage blocks, not the workflow's terminal wording. So
`aidw/report.py:final_status_line` produces one line from `classify_run(state,
lock_held=False)` — a workflow's terminal write means its own run is no longer live — and
**each** such workflow prints it on **every** terminal exit, success included:

```text
status: succeeded
status: failed (stage-error)
status: blocked (review-blocked)
```

The form is the same `outcome (reason)` rendering as the other two surfaces, bare when
`reason` is `None`. The line is **additive**: the existing `… complete` success lines and the
`stage <name> failed: <error>` / `blocked: <reason>` / `gate <GATE> denied …` stderr lines
stay exactly as they are, so no wording an operator or a script already parses moves. The
scope is the six workflows that write a `RunState` — `prompt`, `implement`, `review`, `fix`,
`approve` and `preflight`. The chain engine is **out of scope**: it writes `chain.json`
(`ChainRecord`), not `state.json`; `classify_run` accepts only a `RunState`; and its output
rows are pinned by Z67 (decision 3 of the OB1.2 preflight, `docs/specs/08-decisions.md`
§17 Z88).

This is a *presentation* change to existing output, not a state change: the strings on
stdout change, the bytes of `state.json` do not. Existing tests that pin the old printed
status lines are re-baselined exactly like any other prompt-fixed wording change. The
taxonomy lives in one module (`aidw/outcome.py`) so the three surfaces classify through one
function, and the two renderers live beside the other report helpers in `aidw/report.py`, so
a surface prints a string it does not itself format.

## 4. Storage: a derived index, not a new write path

The index is SQLite at `<state root>/observability.db` — one database for the whole state
root, so the CLI never swaps databases between repos and aggregation across repos is one
query. It is a **cache over `state.json`**, and three rules keep it that way:

- **The JSON is the source of truth.** `state.json` remains what `load`, `find_run`,
  `resume` and the gates read. The index is populated only by a `sync` step that walks
  `<state root>/*/runs/*/state.json` and upserts rows.
- **Deleting the DB is always safe.** `aidw runs sync` rebuilds it. No workflow ever
  reads or writes the DB, so there is no loss if it is removed or corrupted; a corrupt DB
  is **deleted as a whole file** and rebuilt, never repaired in place. Corruption is a
  `sqlite3.DatabaseError` raised while opening the file or a failing `PRAGMA quick_check`;
  the answer is to unlink the file and recreate the schema, because the JSON is the source
  of truth and an in-place table-by-table rebuild can leave a half-schema when it fails
  midway (Z92(f)).
- **One writer, WAL, and a sync lock.** Only `sync` writes. It takes a short exclusive
  lock on `<state root>/observability.db.lock` — the `aidw/lock.py` pattern,
  `fcntl.flock(LOCK_EX|LOCK_NB)` on a dedicated file opened beside the DB — so two
  concurrent queries do not both rebuild, and the DB opens in WAL mode so readers proceed
  while a writer is active. The sync lock is **not** a `<state root>/locks/<name>.lock`
  worktree lock: sync is whole-root, and reusing a sentinel worktree key would leak a
  global lock into the per-worktree namespace of `docs/specs/05-run-state.md` §9.1 (Z92(d)).

This is the answer to the question "should we store metrics in SQLite": yes, but as a
derived index, *not* as a second write path the workflows commit to. Making the workflows
write the DB directly would add a third writer alongside the workflow process and the
`aidw gate run` subprocess (H0.1) and would have to reproduce the `state.json.lock` +
temp-file + `os.replace` discipline for no correctness gain. Rejected.

### 4.1 Sync semantics

`sync` is idempotent and incremental:

- **The state root is the whole-root base** — the directory that holds `observability.db`
  and the `<repo-slug>/` children — which in the codebase is
  `WorkspacePaths.state_root.parent`, whose own `state_root` is the per-repo
  `<base>/<repo-slug>`. That base is the walk's argument, so a sync is never silently
  scoped to one repo (Z92(b));
- it walks every `<repo-slug>` under that state root, recording one `repos` row per slug
  (§5);
- for each run directory it reads `state.json`, classifies it (§3), derives every `runs`
  totals column by the rules below, and upserts the `runs`/`stages`/`gate_outcomes` rows;
- a run directory whose `state.json` `mtime` is at or before the stored `last_sync_at`
  is skipped, so the common "only today changed" case is cheap; `--full` forces a rescan;
- rows for run directories that no longer exist are deleted (the index mirrors the tree),
  and a removed whole `<repo-slug>` directory takes its `repos` row with it, so no orphan
  repo row survives a removed repo (Z92(h));
- `last_sync_at` is stored in the `meta` table as an **ISO-8601 UTC string**
  (`aidw.state.utcnow_iso()`), stamped at sync **start**, so a `state.json` modified while
  a sync runs has a later mtime than the stamp and is re-processed next time instead of
  being skipped (Z92(g)).

**The `runs` totals are derived in exactly one way (Z92(a)).** §5's DDL is the contract the
§7 aggregations read, so all eight columns are populated rather than left NULL:

| Column | Derivation |
|---|---|
| `cost_usd`, `input_tokens`, `output_tokens` | `RunState.totals()`'s three values, unchanged |
| `total_tokens` | the sum of the run's stage `usage` counters named `total_tokens` |
| `cache_read` | the sum of the run's stage `usage` counters named `cache_read` |
| `started_at`, `ended_at` | the earliest stage `started_at` and the latest stage `ended_at` |
| `duration_seconds` | the **sum** of the run's stage `duration_seconds`, never the `started_at`→`ended_at` span |

`duration_seconds` is the sum and not the span because a stage's duration is measured work
(G1's generation plus tool time) while the span between the first stage's start and the last
stage's end also counts gate decisions, human approvals and idle time the run never spent
working; the sum is what "time this run spent" means everywhere else in the toolkit. A run
with no stages leaves the timestamps and the token sums exactly as empty as the record is —
nothing here invents a value.

At the intended scale (roughly 10 runs/day across two or three repos, a handful of stages
each) a full rescan is a few milliseconds of JSON parsing, so the incremental path is an
optimization, not a correctness requirement. Query commands (`summary`, `stats`, `failures`,
`list`, `show`) run `sync` first if the DB is missing or its `last_sync_at` is older than the
newest `state.json` mtime, so the views are fresh without a manual step; `aidw runs sync`
exists for explicit control and for scripts. On `list`/`show` that pre-sync is
**best-effort**: their data source is `state.json` (§3.3, AC-6), never the index, so a lock
timeout or an unusable index costs them at most one §9 stderr note (Z109).

## 5. Data model

The index normalizes the run record into five tables — `meta`, `repos`, `runs`, `stages` and
`gate_outcomes`. Derived columns (`outcome`, `reason`, `is_active`, the
`*_tokens`/`cost`/`duration` totals on `runs`) are computed during sync — the classifier for
the first three, §4.1's pinned derivations and `RunState.totals()` for the totals — never
read back from a stale row as if they were facts.

```text
meta(key TEXT PRIMARY KEY, value TEXT)          -- schema version, state root, last_sync_at
                                               -- (ISO-8601 UTC, stamped at sync start)

repos(slug TEXT PRIMARY KEY, root TEXT)

runs(
  repo_slug TEXT, run_id TEXT, workflow TEXT, created_at TEXT,
  status TEXT, outcome TEXT, reason TEXT, is_active INTEGER,
  branch TEXT, base TEXT, task_phase TEXT, task_epic TEXT, task_task TEXT,
  pr_number INTEGER, toolkit_version TEXT, config_hash TEXT,
  cost_usd REAL, input_tokens INTEGER, output_tokens INTEGER, total_tokens INTEGER,
  cache_read INTEGER, duration_seconds REAL, started_at TEXT, ended_at TEXT,
  PRIMARY KEY (repo_slug, run_id))

stages(
  repo_slug TEXT, run_id TEXT, name TEXT, agent TEXT, model TEXT,
  status TEXT, exit_code INTEGER, stop_reason TEXT, attempts INTEGER,
  started_at TEXT, ended_at TEXT, duration_seconds REAL,
  cost_usd REAL, input_tokens INTEGER, output_tokens INTEGER, total_tokens INTEGER,
  cache_read INTEGER, cache_write INTEGER, reasoning INTEGER,
  tool_seconds REAL, generation_seconds REAL, error TEXT,
  PRIMARY KEY (repo_slug, run_id, name))

gate_outcomes(
  repo_slug TEXT, run_id TEXT, ordinal INTEGER, key TEXT, command TEXT, tree TEXT,
  status TEXT, stage TEXT, at TEXT, exit_code INTEGER, duration_seconds REAL, summary TEXT,
  PRIMARY KEY (repo_slug, run_id, ordinal))
```

`stage.model` is the stage's recorded `qualified_model` (§9.2), so "usage by model" is a
`GROUP BY model` over `stages`. `repos.root` is the repo's **state directory**
`<state root>/<repo-slug>` — the directory the walk visited, one stable value per row —
never a run's recorded `repo_root` worktree path, which can disagree between two runs of
one repo and is not otherwise indexed (Z92(e)). `gate_outcomes.command` holds
`GateOutcome.command` **JSON-encoded** into the one TEXT column, so a `list[str]` argument
that contains a space (an `--ignore` path, say) round-trips instead of being lost to a
space-join (Z92(i)). `gate_outcomes.ordinal` is the outcome's **0-based** position in the
run's append-ordered `gate_outcomes` list — the list index `sync` recomputes from the record
on every rescan — so two outcomes that differ only in `command`/`summary` are two rows rather
than one identity collision, and the key is total for any record `load` accepts (Z106(a)).
`key`, `tree` and `at` stay ordinary columns because the failures detail orders by them, with
`ordinal` as the final tie-break (§7.1, Z106(c)). Days are UTC, derived from `runs.created_at`
(the same UTC stamp the `run_id` carries, §9.1). There is no materialized daily table: at this scale
the aggregates are `GROUP BY` queries over `runs`/`stages`, which stay fast and cannot go
stale.

## 6. Surfaces and packaging

### 6.1 Packaging — one package, opt-in extras

Everything ships in the existing `aidt` package under the single `aidw` dispatcher
(decision F2). The core statistics commands add **no new hard dependency**. The only new
optional dependency in the whole feature is `textual`, in a new
`[project.optional-dependencies]` group, for the interactive TUI; the HTTP view uses the
Python standard library (`http.server`) so it costs nothing to ship.

This resolves the open "one artifact or two" question: one artifact, because F2 already
committed the toolkit to a single dispatcher and splitting the presentation layer into a
second installable would double the release, install and `doctor` surface for no benefit.
The opt-in groups are the mechanism that keeps the core install minimal (the F1
"packaging + pyyaml + typer, rich optional" decision) while still offering the richer
surfaces.

### 6.2 CLI (core, no new deps)

```
aidw runs summary                 # today's runs across all repos: counts by outcome,
                                  # active runs, recent failures, today's cost
aidw runs stats --by model|day|workflow
                  [--metric cost|tokens|duration|all]   # default all
                  [--since <date>] [--until <date>] [--repo <slug>]
                  [--json]
aidw runs failures [--reason <r>] [--since <date>] [--until <date>] [--json]
aidw runs sync [--full]
```

`aidw runs failures` renders the `failures` query of §7.1 unchanged: the reason-carrying
predicate Z105(d)/AC-3 fix — `failed`/`blocked`/`aborted`/`interrupted`, never `succeeded`
and never `running` — rather than a literal non-`succeeded` scan of the `runs` table, because
§8 routes a live run to *active* and a dead one to `interrupted`, so a literal filter would
invent a reasonless `None` bucket (Z109). `--reason <r>` selects one reason and is validated
against the closed vocabulary `aidw.outcome.REASONS`; a value outside it is the exit-2 usage
error naming the expected set — the `--by`/`--metric` and Z105(iv) fail-loud precedent —
while the reserved `preflight-refused` is accepted and matches nothing, because no writer
records it (§3.2). A malformed `--since`/`--until` stays the query's `ValueError` surfaced as
exit 2 (Z108(e)). Its text form is `aidw/report.py:failures_lines(view)`, a pure function
of the view beside `summary_lines`/`stats_lines` (Z108(g)): one header per reason group in
the view's own order, the group's rows newest-first through §3.3's `outcome_line` and naming the
`FailureDetail` it carries (source and name). A root with no runs prints the literal
`no runs` `runs list` prints; a root whose runs carry no matching failure prints
`no failures` — so "nothing was recorded" and "nothing failed" are distinguishable, the
Z108(d) old-runs-picture distinction. `--json` emits the **full** `FailuresView.to_dict()`
of the filtered query (a row-selecting filter is applied, unlike `stats`'s presentation
selectors — §7.1) and an empty result is still the dict, `{"groups": []}`, never prose
(Z109).

`aidw runs sync` is the explicit rebuild §4.1 describes, and it **reports what it did**: one
stdout line carrying `SyncResult`'s counts (synced, skipped, unreadable, removed runs and
removed repos), exit 0 even when `unreadable > 0`, with §9's stderr note naming the skipped
count. `SyncLockTimeout` is **exit 1**, with a message naming the peer-held lock: an explicit
sync never falls back to the stale read a view takes, because writing the rebuild is its
whole job. It is text-only — `--json` is refused at exit 2, the `summary` precedent
(Z107(h)), because this synopsis gives it none (Z109).

`aidw runs list` and `aidw runs show` also gain `--json`, and both switch to the §3
taxonomy for their human output. `--json` emits a stable object with the same content as
the text form (the `aidw run --list --json` precedent, Z30); nothing in the text form is
invented that the JSON lacks. `list --json` is one `{"runs": [...]}` object — the Z30
keyed-object shape, which leaves room for additive top-level fields — whose rows are
`run_id`/`workflow`/`outcome`/`reason`/`branch` in `list_runs` order; `reason` is `null`
exactly when the text form is a bare outcome and `branch` is `null` when the text form prints
`-`, and an empty root is `{"runs": []}`. `show --json` is one structured object mirroring
that text: top-level `run_id`/`workflow`/`outcome`/`reason`/`branch`, a `stages` array
carrying every displayed stage field **after** the Pi-log recovery (`tool_seconds` and
`tool_breakdown` included, so JSON and text agree on a record written before those fields
existed), a `gates` array of `name`/`decision`/`mechanism` objects, and a `gate_outcomes`
array of structured objects over `state.GateOutcome`'s own fields — `key`, `command`,
`tree`, `status`, `stage`, `at`, `exit_code`, `duration_seconds`, `summary`, `ignored` —
never `verification.describe`'s rendered lines, which are presentation and free to change
(the `gate list --json` `dataclasses.asdict` precedent, Z109).

The new actions attach to the **flat** `runs` command: `summary` and `stats` declare their
options on that shared command rather than on a sub-app of their own, so `aidw runs --help`
lists `stats`'s options for every action — the `gate` command's precedent, and the reason
`GlobalOptionsGroup`'s top-level-only option map needs no rework (Z107(a)). `--repo <slug>`
on `runs` is defined by `stats` and selects one repo slug, redeclaring the global
`--repo <path>` spelling the way `exec` redeclares `--retry-transient`; a `--repo` given to
`list`/`show`/`resume`/`failures`/`sync` stays a usage error (exit 2) whose message names the
global placement, because `runs` now owns the diagnosis the misplaced-global guard otherwise
gives (Z107(b)).
`summary` is **text-only** in OB3 — `--json` belongs to `stats` (and, in OB3.2, to
`failures`/`list`/`show`) — while `SummaryView.to_dict()` already exists for the TUI and HTTP
consumers (Z107(h)). On an empty state root `summary` prints the same literal `no runs` line
`aidw runs list` prints, and exits 0 (Z107(g), AC-1).

### 6.3 TUI (opt-in `textual`)

`aidw dashboard` opens an interactive terminal view: a header of today's summary, a run
table filtered live by repo/workflow/outcome/model/day, a cost-by-model and cost-by-day
panel, and `enter` on a selected row opens that run's details. It reads the index through
the same query functions as the CLI, so there is one rendering of the data.

**The run table holds focus when the screen opens**, and `tab` moves into the filter input:
the surface's own bindings are single letters (`r`, `s`, `o`, `q`), and a focused text input
swallows printable keys, so an input-first default makes them unreachable until the operator
tabs away (Z114). The two empty states read differently for the same reason the CLI's do —
`no runs` for an index with no runs at all, `no runs match these filters` when the fetched
runs are all filtered out.

The command is **flat** — one `dashboard` action command whose optional action positional
defaults to the TUI and whose unknown action is the exit-2 usage error naming the expected
set, the `runs`/`gate` precedent — so OB5's `serve` (§6.4) is one more action and never a
second command shape (Z112(g)).

**The table and both panels are rendered from views fetched once, and filtering is in
memory.** The table is one unfiltered, all-time `runs` view (§7.1's fifth query function);
the panels are `summary`/`stats` with `since`/`until` unset. A filter or sort change
re-renders without re-querying — Z105(g)'s "a presentation layer re-sorts without
re-querying" applied to the whole surface — which §10's few-hundred-KB-to-low-MB bound
makes a non-question (Z112(b)).

**The details panel is the `runs show` rendering.** `enter` resolves the selected row's own
`<state-root-base>/<repo_slug>/runs/<run-id>/state.json` and renders it through the renderer
`aidw/report.py` shares with `aidw runs show`, Pi-log recovery included, so a record written
before `tool_seconds` existed reads the same in both surfaces: one rendering of a run
(§6.3's own rule, AC-6's one vocabulary), and never an index-only panel, which would lack
the recovered tool-timing fields the show path displays (Z112(e)).

**The lifecycle is sync-on-open plus a manual refresh.** The app mirrors
`aidw/cli.py:_view_connection` at open — a lazy sync when the index is stale, a sync lock
held past the timeout reading the existing DB, a read-only connection — and shows §9's two
notes (a skipped damaged run, a lagging peer's sync) in an in-app status area with the same
wording, because Textual's alternate screen wipes whatever the command printed to stderr
before the app started. A refresh key re-runs that open path; v1 has no background timer
(Z112(f)).

### 6.4 HTTP view (stdlib, zero new deps)

`aidw dashboard serve [--host 127.0.0.1|0.0.0.0] [--port 8000]` serves a read-only JSON
API over the same query functions plus a single static page that renders summary, stats
and failures in a browser. It binds `127.0.0.1` by default; `--host 0.0.0.0` is the
explicit opt-in for access from another machine on the local network (the operator said
they reach the machine via SSH or a local port, so loopback-by-default and LAN-opt-in are
both needed).

### 6.5 Interactive actions (later, explicitly read-only to start)

The user wants interactive actions eventually, and named Phase 08 merge readiness and
Phase 09 model evals as the places it becomes most useful. For v1 the surfaces are
read-only: every view only reads the index and the recorded state. Interactive actions in
a later phase are **invocations of existing commands, not new write paths** — "resume this
run" renders and offers `aidw <workflow> ... --resume`, "open the PR" renders the recorded
`pr.url`/`pr.number`, never a new authority. The `READ_ONLY_AGENTS` precedent is the
model: a viewer does not get write tools until it earns them.

## 7. Aggregations and views

- **By model:** `SELECT model, SUM(cost_usd), SUM(total_tokens), SUM(duration_seconds) FROM stages GROUP BY model`, optionally per workflow and per day.
- **By day:** `GROUP BY date(created_at)` over `runs` (run-scoped: runs, cost, failures) and over `stages` (stage-scoped: cost/tokens by model).
- **By workflow:** `GROUP BY workflow` — the actionable "implement vs fix vs prompt" split.
- **Trends:** the same groups over a `--since/--until` window, so cost-per-day and failure-rate-per-day are one query each.
- **Failures:** `runs` filtered to the outcomes that carry a reason — `failed`, `blocked`, `aborted` and `interrupted`, never `succeeded` or `running` (§3.2) — grouped by `reason`, with the failing stage/gate named from `stages`/`gate_outcomes` and the `reason`/`since`/`until`/`repo` filters optional.
- **Active runs:** `runs` with `is_active`, across every repo in the state root.

All three metrics (cost, tokens, duration) are always available; `--metric` just selects
which to print.

### 7.1 The query functions

The five views are five pure read functions in `aidw/observability.py`, and they are the
only query path: the CLI (§6.2), the TUI (§6.3) and the HTTP view (§6.4) each render one of
these structures, so no surface queries the tables itself and "one rendering of the data"
(§6.3) is the returned shape rather than a convention.

| Function | Answers | Filters |
|---|---|---|
| `summary` | today's outcome counts, active runs, recent failures (the last seven UTC calendar days, uncapped), today's cost | — |
| `stats` | the By model / By day / By workflow aggregations over cost, tokens and duration | `since`, `until`, `repo` |
| `failures` | the Failures bullet above, grouped by reason with each group naming its failing stage/gate | `reason`, `since`, `until`, `repo` |
| `active` | the Active runs bullet above | — |
| `runs` | one row per run in the state root — the row set §6.3's table renders | `repo`, `workflow`, `outcome`, `model`, `since`, `until` |

- **`runs` is the fifth view, added by OB4.1's preflight (Z112(a)).** It answers §6.3's
  filterable table, which the other four cannot: `active` returns only `is_active` rows,
  `failures` only reason-carrying runs, and `summary`/`stats` only aggregates, so a succeeded
  run older than `summary`'s seven-day window is unreachable through them. It returns a frozen
  `RunsView`, and its filters select rows rather than reshape the answer. `model` is the one
  filter with no `runs` column — model lives on `stages` (§5) — so that filter is a `stages`
  join, matching a run when any of its stages recorded that model.
- **Purity is literal.** Every function takes a caller-owned `sqlite3.Connection` and only
  SELECTs: no `open_db`, no mkdir, no schema creation and no write. `open_db` is a write path
  (§4's whole-file corrupt-DB replacement), so a read never calls it; §9's "query commands
  rebuild it" rule and the lazy sync (§4.1) stay with the commands that own them (Z105(a)).
- **The containers are frozen dataclasses**, one per view, with primitive and
  list-of-frozen-dataclass fields and a deterministic dict form for `--json` — the same
  "returned rather than printed" reason `Outcome` (§3) and `SyncResult` (§4) are frozen
  (Z105(b)). `--json` always emits that **full** dict — all three groupings and every metric —
  so `--by`/`--metric` select the text rendering only and two invocations differing in nothing
  but those flags emit identical JSON (Z107(c)). A filter that **selects rows** — `failures`'s
  `reason`/`since`/`until` — is applied to `--json` too, because it changes which rows the
  view holds rather than how they are printed (Z109).
- **`failures` carries its detail and its filters**, because §6.3's one-rendering rule and the
  Failures bullet above put the failing stage/gate and the `reason`/`since`/`until`/`repo`
  selection in the shared structure rather than in each consumer (Z105(e)). The gate it names
  is the smallest `key`, then `tree`, then `at`, and a `(key, tree, at)` tie goes to the
  smallest `ordinal` — the first-recorded row — so one gate group resolves to one row by the
  SQL's own order rather than by whatever order the sorter emitted (Z106(c)).
- **`since` and `until` are inclusive UTC calendar-date bounds on the run's `created_at` day**
  (`since <= day <= until`), date strings, either optional, so `--until 2026-12-08` includes
  that day (Z105(f)).
- **Ordering is deterministic**: stat groups ascend by group key (model name, ISO day or
  workflow), and the failure lists (`summary`'s recent failures and `failures`' groups),
  `active`'s rows and `runs`' rows are newest-first by `created_at` with `(repo_slug, run_id)`
  breaking ties, so equal inputs return byte-equal structures and a presentation layer re-sorts
  without re-querying (Z105(g)).

## 8. Active runs and interruptions

"Active" is derived, not stored, and it is correct against the one fact that cannot lie:
the worktree lock. A run is active when `status == running` **and** its worktree lock is
held. The lock is released on every exit path (§9.1), so a `running` record with no held
lock is a process that died mid-run, and it is classified `interrupted` (§3.1). This is
the same fact the workflows already use for the still-running guard (V1(e)); the
presentation layer reuses it rather than inventing a process scan.

Detecting "active across all repos" is the same read-only probe §3.3 names, called once per
`running` record during `sync`: `aidw.lock.is_held(<state root>/<repo-slug>,
Path(record.repo_root))` — the repo's state directory as the probe's `state_root`, the run's
recorded worktree as its `worktree` — so the index and `runs list`/`show` read one fact
through one function and cannot disagree. The number of `running` records is tiny, so the
per-record probe is bounded and cheap, and because the probe takes nothing and creates no
file, a sync never changes the lock state it records (Z92(c)). Rejected there: pre-walking
each repo's `locks/` directory and joining held lock filenames to records, which duplicates
`aidw.lock.lock_filename` in the index layer and gives the same fact a second, divergent
reading. A `running` record whose lock is not held is `interrupted`. There is no separate
stale-run view, matching the operator's request; interrupted runs appear in the failures
view with reason `interrupted`.

The single-record form of that fact is the read-only `aidw/lock.py:is_held(state_root,
worktree)` probe `aidw runs list`/`show` call (§3.3): it tests the flock without taking it, so
printing a run never changes the lock state it reports, and a per-run view cannot disagree
with the index about whether a lock is live.

## 9. Failure behavior and lifecycle

- **Missing DB:** query commands rebuild it (`sync`) and proceed; there is no state where
  a fresh install cannot show data.
- **Corrupt DB:** the whole file is deleted and the schema recreated (§4, Z92(f)); the JSON
  is untouched, so nothing is lost but the time the rebuild takes.
- **A cache from another index schema, or from an interrupted first build:** the file is
  replaced whole exactly as a corrupt one is, on the same delete-safe ground (Z92(f)). Two
  states trigger it — a stored `meta.schema_version` that differs from `INDEX_SCHEMA_VERSION`
  (a cache from an older toolkit), and a file whose tables already exist but whose `meta` table
  carries no `schema_version` row at all, which is what a failed first sync leaves when its rows
  roll back after the DDL committed (Z106(d)). The check runs on open, so an old cache rebuilds
  itself with no migration and no manual delete, while a genuinely fresh DB (no tables yet)
  passes untouched.
- **A cache whose tables are current but whose columns are not:** `CREATE TABLE IF NOT
  EXISTS` restores a missing table and never a renamed, dropped or added column, so a hand
  edit that changes one leaves a file that answers every earlier probe — the version row,
  the table set — while the next `INSERT` dies on `table runs has no column named
  cost_usd`. The column set is therefore checked on open, per table, against §5's **one**
  source: the same `_COLUMNS` the DDL and every `INSERT` derive from, so a mismatch can
  only come from a file altered outside the toolkit, never from a disagreement between our
  own DDL and our own statements. It answers the same whole-file replacement a corrupt file
  gets (Z92(f)): `open_db` unlinks and rebuilds, so an explicit `aidw runs sync` is the
  recovery it is documented to be, and `is_stale` counts the drift as rebuild-due even when
  the mtime rule would call the file fresh, so a query command heals the cache instead of
  exiting 1 until someone deletes a file. A **read-only** open keeps the refusal, because it
  holds no sync lock and may not replace the file under a syncing peer: one line naming
  `observability.db` and its drifted column, exit 1, never a traceback — the same form §9
  gives every other unusable cache (Z107(e), Z111).
- **A run's `state.json` unreadable or a schema mismatch:** `list_runs` already skips
  unreadable records (`aidw/state.py`); `sync` does the same, so one damaged run directory
  never blocks the index, matching the existing `list_runs`/`list_chains` contract. "Unreadable"
  is whatever `load` **refuses**, and since Z94 that is every malformed class, all as
  `ValueError`: a file that will not parse (`OSError`, `json.JSONDecodeError`), a
  `schema_version` mismatch, a document that is not a JSON object, a record missing its
  `run_id`/`workflow`/`created_at`/`repo_root`, and a record whose list fields
  (`stages`/`gates`/`gate_outcomes`) or mapping fields (`git`/`task`/`pr`/`resume`) are the
  wrong shape. Since Z95 the refusal reaches one level deeper, to the entries themselves: a
  `stages`/`gates`/`gate_outcomes` entry missing its required keys (`stages: [{}]`), a stage
  `usage` that is not an object, and a gate outcome `command` that is not a list are the same
  `ValueError` — the `TypeError`/`AttributeError` they escaped as before is in no skip set.
  The skip set is not widened to `AttributeError`/`TypeError`: those signal a
  defect in this codebase, and a shape they hid would be reported as damaged evidence by every
  walk instead of failing loudly once. `sync` counts such a run in `SyncResult.unreadable` and
  leaves any rows it already had; the per-run derivation runs inside the same guard and inside
  a savepoint (Z95), so a scalar `load` does not type-check but no `float()` takes
  (`duration_seconds: "abc"`) is one unreadable run with its rows intact, never an aborted
  sync. Since Z96 a scalar that *parses* but is not a finite number is refused the same way:
  `json` parses `1e999` as `inf`, which `float()` takes, so the bare `int()` raised the
  `OverflowError` in no skip set — `RunState.totals()` and the index's own scalar derivations
  each convert through one finite-checking boundary that refuses it (and anything `float()`
  refuses) as the `ValueError` above, and a `nan` cost is refused rather than written through.
  Since Z97 every value the index **binds** is validated at the same boundary, because the
  driver's own refusals are the wrong class to catch: a huge-but-finite integer (`10**30`
  passes every finite check and then exceeds SQLite's signed 64-bit `INTEGER`), a value of
  the wrong type for a `TEXT` or `REAL` column (`git.branch` as an object, a string
  `duration_seconds`), and a non-string stage `started_at`/`ended_at` (which made the
  `min`/`max` over stage stamps raise `TypeError`) are each refused as the same
  `ValueError` by `_sqlite_int`/`_text`/`_real` and by the entry validation, so one damaged
  run is skipped and no `sqlite3` error a record's own data can cause escapes. That covers the
  **aggregates** as well as the parts — a summed counter, a summed duration and the total cost
  are validated like single values, since two in-range stages can still sum out of range or to
  `inf` — and the record fields the classifier dereferences *before* any column is written
  (`error`, `stop_reason`), which are entry-validated at the load boundary for the same reason.
  Since Z106(b) the per-run savepoint also catches `sqlite3.IntegrityError`: a constraint the
  record violates but `load` cannot refuse — a duplicated row, and most visibly a record
  carrying two stages of one name, which Z95's entry validation accepts because it validates
  each entry's shape rather than their uniqueness — counts one `unreadable` run with its rows
  intact instead of rolling the whole transaction back. `IntegrityError` is a constraint/data
  class that boundary validation cannot prevent every instance of; that is why it joins the
  per-run catch while the class named next stays outside it.
  `ProgrammingError` is deliberately **not** caught: a wrong statement or placeholder count
  raises it too, and a code defect must never be reported as damaged evidence.
- **A run deleted from the tree:** its rows are dropped on the next `sync`.
- **Concurrent `sync`:** the flock + WAL pair means readers never block and two rebuilds
  serialize instead of corrupting. A view's lazy sync waits `SYNC_LOCK_TIMEOUT_SECONDS` for
  that lock and, if a peer still holds it, reads the existing DB as it is and prints one
  stderr note that the numbers may lag that peer's sync — the WAL reader path, not a second
  rebuild — exiting 1 only when the DB cannot be opened or read at all: a file the
  read-only open cannot make sense of, or one a query fails on (Z93(d), Z107(e), Z108(b)).
  Only the index-backed views (`summary`, `stats`, `failures`) can fail on the index at all:
  `list`/`show` render `state.json`, so a lock timeout or an unusable index costs them at
  most that note and they proceed (§4, Z109). An **explicit** `aidw runs sync` is not a view —
  a peer still holding the lock past the timeout is exit 1 naming the peer-held lock, never
  the stale read, because publishing the rebuild is the command's whole job (§6.2, Z109).
- **A lazy sync that skipped damaged runs:** the view prints one stderr line naming the
  `SyncResult.unreadable` count before rendering, so an aggregate that excludes damaged runs
  is never silent; stdout and `--json` are unchanged by it (Z107(f)). An explicit sync reports
  the same count inside its `SyncResult` line and still exits 0 (§6.2, Z109).
- **New toolkit versions:** the classifier runs over `RunState`, whose fields are
  additive at `SCHEMA_VERSION` 1; a future field the classifier does not know simply does
  not affect the derivation, and a future `SCHEMA_VERSION` bump is refused by `load`
  exactly as today, which `sync` surfaces as a skipped run rather than a crash. Additive
  means *absent*, not *retyped*: a record that omits a field still loads with its default,
  while a field holding the wrong shape is a `ValueError` (Z94), so an additive writer must
  never publish a placeholder of the wrong type.
- **State root inside a working tree (single-checkout):** the DB sits beside `state.json`
  in the already-machine-local, already-ignored state root; it adds no new
  write-outside-the-repo surface beyond the state root `aidw` already owns.
- **A missing opt-in extra:** `textual` is imported only inside the `dashboard` action, so the
  core CLI never needs it; when the import fails the command prints one stderr line naming the
  `tui` extra and its install command and exits **1**. That extends exit 1's §14 meaning
  ("stage or gate failure") to an unusable environment, the `config show` fail-closed
  precedent, while exit 2 stays reserved for argv misuse — a valid `aidw dashboard` told that
  an extra is missing must not read as a typo'd flag to a script (Z112(d)).

## 10. Security, privacy, and operations

- **Trust boundary:** the machine is the operator's own. The state root holds cost,
  token, prompt-path, repo-root and PR data, all of which are already readable by the
  operator; the presentation layer reads no more than the operator could already read.
- **HTTP:** loopback by default, LAN only on explicit `--host 0.0.0.0`; no auth in v1
  (documented), no TLS, read-only endpoints only. A later phase that adds actions must add
  a listen-address guard before it adds any write surface.
- **Sensitive data:** nothing is copied out of the state root; the index contains derived
  numbers and the same strings `state.json` already carries. No secret is stored in the
  DB that is not already in the state root.
- **Limits:** at the stated scale the DB is small (a few hundred KB to low MB) and sync is
  milliseconds; the one bounded resource is the sync walk, which is bounded by the number
  of run directories and is skipped when the tree is unchanged. No rate limit, connection
  budget or memory budget beyond that applies to a single-operator, single-machine tool.

## 11. Acceptance criteria

- `AC-1`: `aidw runs summary` on an empty state root prints the literal `no runs` line `aidw runs list` prints and exits 0; with runs present it prints today's outcome counts, active runs, recent failures and today's cost.
- `AC-2`: `aidw runs stats --by model --metric cost` aggregates cost per model across every repo in the state root; `--by day` and `--by workflow` aggregate the same; `--json` emits the identical numbers — the full `StatsView` dict, so `--by`/`--metric` select only the text rendering (Z107(c)).
- `AC-3`: `aidw runs failures` groups the runs that carry a taxonomy `reason` — `failed`, `blocked`, `aborted` and `interrupted`, never `succeeded` or `running` — by that `reason` and names the failing stage or gate; `--reason <r>` filters to one reason, a value outside the closed vocabulary being the exit-2 usage error; an empty root prints the literal `no runs`, a root with no matching failure prints `no failures`, and `--json` emits the filtered `FailuresView` dict (`{"groups": []}` when nothing matched).
- `AC-4`: a `running` record with its worktree lock held is listed under "active"; the same record with the lock absent is classified `interrupted` and appears in failures, never under active.
- `AC-5`: deleting `<state root>/observability.db` and re-running any query reproduces identical results; no `state.json` byte is ever modified by any command in this design.
- `AC-6`: `aidw runs list`/`show` and the workflow final status line name the same `outcome (reason)` the summary views do, for the same run: `list`/`show` print it in place of the bare `status` word using §3.3's literal rendering (the parenthetical exactly when `reason` is not `None`, so `succeeded`/`running` are bare and `aborted`/`interrupted` print `aborted (aborted)`/`interrupted (interrupted)`), a `running` record's `lock_held` comes from the read-only `is_held` probe, and each `state.json`-writing workflow prints one new `status: <outcome> (<reason>)` line on every terminal exit with its existing success and stderr lines unchanged.
- `AC-7`: `aidw dashboard serve` binds 127.0.0.1 by default, serves the JSON API and page, and refuses to bind `0.0.0.0` unless `--host 0.0.0.0` is given; all endpoints are read-only.
- `AC-8`: no new hard dependency is added to the core package; `textual` is the only new optional dependency.
- `AC-9`: `aidw runs sync` prints one line of `SyncResult` counts and exits 0, naming an `unreadable` count on stderr; a peer holding the sync lock past the timeout is exit 1 naming that lock, never a stale read, and `--json` is refused at exit 2.
- `AC-10`: `aidw runs list --json` emits one `{"runs": [...]}` object of `run_id`/`workflow`/`outcome`/`reason`/`branch` rows in `list_runs` order — `reason` and `branch` `null` where the text form is a bare outcome or `-`, `{"runs": []}` on an empty root — and `aidw runs show --json` emits one object of `run_id`/`workflow`/`outcome`/`reason`/`branch`/`stages`/`gates`/`gate_outcomes` whose stage fields are the ones the text form displays (Pi-log recovery included) and whose `gate_outcomes` are `state.GateOutcome`'s structured fields, never `verification.describe`'s rendered lines.
- `AC-11`: `aidw dashboard` opens the §6.3 view over the §7.1 query functions — the summary header, the `runs` table filtered in memory by repo/workflow/outcome/model/day, and the cost-by-model and cost-by-day panels — and `enter` on a selected row prints for that run the same rendering `aidw runs show` prints, read from its own `state.json`; §9's notes appear in the app's status area, and a missing `textual` is one stderr line naming the `tui` extra and its install command at exit 1.

## 12. Test approach

All of this is provable without a real Pi model, per §15: the classifier is a pure
function over `RunState`, and `sync` is a pure function over a fixture state tree.

- The taxonomy (`INV`-level): unit tests over synthesized `RunState` fixtures for every
  `outcome`/`reason` cell and every precedence tie — eleven of the twelve reasons, because
  `preflight-refused` is reserved and has no writer (§3.2), plus one fixture per Z18
  classification-stop mechanism (`spec-gap`, `unclassified`: a `blocked` run carrying the
  denied `approve-task-prompt` gate the stop records) asserting `unknown`, not `human-denied`,
  plus one assertion that the reserved reason is unreachable from any fixture — asserting
  `classify_run` is deterministic and that no fixture mutates the source dict.
  `tests/test_outcome.py`.
- The index: `sync` over a temp state tree (reusing the suite's `GIT_IDENTITY` and
  temp-repo fixtures, `tests/conftest.py`), asserting the five tables' rows — including
  §4.1's eight-column totals derivation, `repos.root` and the JSON-encoded
  `gate_outcomes.command` — delete-on-rescan at run and repo level, skip-when-unchanged (and
  the ISO-8601 `last_sync_at` start stamp it reads), corrupt-DB whole-file rebuild (and the
  rebuild of a cache whose tables exist but carry no `meta.schema_version` row), the
  `gate_outcomes` identity (a multi-command gate group repeating `(key, tree, at)` indexes
  every row with its 0-based `ordinal`; a forced collision counts one `unreadable` while the
  other runs' rows survive; the failures detail breaks the tie on `ordinal ASC`), and
  one-damaged-run-does-not-block. `tests/test_observability.py`.
- The query functions: over a seeded index, the five views' aggregation and row-selection
  correctness, the seven-UTC-day recent window at both edges, `running` absent from `failures`
  while `failed`/`blocked`/`aborted`/`interrupted` are grouped with their failing stage/gate
  named, the inclusive `since`/`until` day bounds and the `reason`/`repo` filters, `runs`'
  unfiltered all-time row set with each of its filters narrowing it and `model` matching
  through `stages` (a succeeded run older than seven days is reachable there and not through
  `summary`), each structure's deterministic order, and that every function is pure over a
  caller-owned connection — a call creates no file, no schema and no row, and changes neither
  the index nor a `state.json`. `tests/test_observability.py`.
- The CLI: the existing fake-run/fake-stage seam (`tests/test_cli.py`) extended to pin
  `summary`/`stats`/`failures`/`sync` text and `--json` shapes (the literal `no runs` empty
  root, `stats`'s `--repo` slug filter beside the non-`stats` exit-2 refusal, `summary`'s
  text-only surface, `--json`'s full-dict shape under a `--by`/`--metric` selection, a missing
  or stale DB syncing before the view, and the lock-timeout stale read and skipped-run stderr
  notes — Z107; `failures`' grouping and filters with its `no runs`/`no failures` empty forms
  and `--reason`'s exit-2 refusal, the filtered `FailuresView` dict, `sync`'s counts line
  beside its exit-1 lock timeout and `--json` refusal, `list`/`show`'s `--json` key inventory
  and null rules, and a `list`/`show` that still renders `state.json` when the index cannot be
  read — Z109), and the `runs list`/`show` taxonomy wording — §3.3's literal rendering (the bare `succeeded`/`running` forms and the
  `aborted (aborted)`/`interrupted (interrupted)` ones) and the live/dead `running` split,
  driven by the probe over a worktree whose lock is and is not held (`tests/test_lock.py` pins
  that probing takes nothing).
- The workflow final status line: `tests/test_report.py` pins `final_status_line`'s rendering
  for each terminal outcome, and each workflow's existing fake-stage seam asserts its own new
  `status:` line on the success, failure and block exits, with the `… complete` lines still
  pinned unchanged beside it. No real Pi model is involved.
- The HTTP view: start the stdlib server on an ephemeral loopback port, assert the JSON
  endpoints are read-only and that non-loopback binding is refused without the flag.
  `tests/test_dashboard.py`.
- The TUI: component-level tests over its query functions and rendering (no terminal
  automation required for v1), executed by the unchanged frozen gate because `textual` is
  mirrored into the `[dependency-groups]` dev list rather than installed by a CI-only extra —
  the missing-`textual` path is the import guard monkeypatched, never an environment without
  the extra — plus the `runs show` rendering re-baselined on the renderer the detail panel now
  shares. `tests/test_dashboard.py`.
- Doc drift: once agreed, the decision row and the `index.md`/`07-quality.md` citations
  are pinned by the existing `tests/test_design_doc.py` / `tests/test_specs_layout.py`
  conventions, exactly as Phase 08/09 do.

## 13. Risks and tradeoffs

- **A derived taxonomy can disagree with a field the operator reads raw.** Mitigation: the
  views show `outcome (reason)` *and* the raw `status`, and the precedence is pinned by
  tests, so the derivation is a named, auditable rule, never a guess.
- **A cache can go stale.** Mitigation: staleness is detected by `mtime` and the DB is
  delete-safe and rebuildable, so the worst case is a slow query, never a wrong answer
  that cannot be corrected.
- **A second storage format is a second thing to keep consistent.** Mitigation: the index
  has one writer, mirrors the tree, and is never read by the workflows, so the blast
  radius of a bug is the presentation layer alone.
- **The taxonomy rewords existing output.** This is the one user-visible behavior change;
  it is contained to printed strings and re-baselined tests, and it is the point of the
  feature (one vocabulary everywhere).
- **Textual and the web view are more surface to maintain.** Mitigation: both are opt-in,
  both call the same query functions as the CLI, and the web view is stdlib-only.

## 14. Open questions

- **Web framework:** stdlib `http.server` + a static page is recommended (zero deps). If
  richer interactivity or a realtime push is wanted later, FastAPI/uvicorn becomes a
  second optional group. Does not block starting the CLI and index work.
- **Interactive actions scope:** resume/open-PR are agreed as "later"; whether they are
  "render the command and let the operator run it" (recommended) or "execute on a
  keypress" is a decision for that later phase. Does not block v1.

The precedence table (§3.2) is no longer open: 10-OB1.1's preflight fixed its exact ordering
and the per-reason predicates, and `docs/specs/08-decisions.md` §17 Z85 records it.

## 15. Out of scope

- Multi-machine or team aggregation, and any sync of the state root or index between
  machines.
- Writing run data through the index; the workflows keep writing `state.json` only.
- Authentication, authorization, TLS, or any internet-exposed serving.
- Materialized/rollup tables, and any query planner work beyond plain `GROUP BY`.
- Changes to `aidw`'s record schema (`SCHEMA_VERSION` stays 1) or to the `state.json`
  writers.

## 16. Phase breakdown

Suggested epic order; each epic is a task or small set of tasks when this is scheduled.

| Epic | Owner | Content |
|---|---|---|
| OB0 | This doc | Spec review, decision row, `index.md`/`07-quality.md` citations |
| OB1 | `aidw/outcome.py` | The `classify_run` taxonomy and its tests |
| OB2 | `aidw/observability.py` | The SQLite index, `sync`, and its tests |
| OB3 | `aidw/cli.py`, `aidw/report.py` | `runs summary`/`stats`/`failures`/`sync`, `--json`, taxonomy in `list`/`show`/final status |
| OB4 | optional `textual` | The `aidw dashboard` TUI |
| OB5 | stdlib | `aidw dashboard serve` HTTP API + static page |
| OB6 | later | Interactive actions, and first-class views over Phase 08 `assessments.jsonl` and Phase 09 eval results |
