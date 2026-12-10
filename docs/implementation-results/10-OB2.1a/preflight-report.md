# Preflight report — 10-OB2.1a

Verdict: READY

- Phase: 10
- Task: OB2.1a
- Branch: 10-OB2.1a-preflight
- Base commit: 7925301
- Focus: —

## Findings

- **The done-condition's mechanism claim is incomplete for one reachable cache state (decision 4).**
  `open_db`'s stored-version check answers a *versioned* old cache (`aidw/observability.py:363-368`
  raises `sqlite3.DatabaseError`, `:385-390` replaces the file whole), but `_stored_schema_version`
  returns `None` when the `meta` table has no `schema_version` row (`aidw/observability.py:328-339`)
  and `_connect` skips the check on `None` (`:363`). That state is exactly what the motivating
  abort leaves: `_create_schema` commits the DDL in its own `with conn:` (`:341-344`) while the
  `meta` rows are written inside sync's transaction (`:942-946`, `:978`) and roll back with it on
  the uncaught `IntegrityError`. On such a file the new `ordinal` INSERT raises
  `sqlite3.OperationalError` ("no such column"), which no guard catches, and every sync aborts
  until the file is deleted by hand — contradicting "an old cache rebuilds itself with no
  migration". On *this* machine the file is absent (the 10-OB2.2 integration guide's L4 cleanup
  deleted it; `ls /Users/phil/software-projects/aidt-workspace/.aidw/state/` shows only the repo
  slug dir), so the corner is not live here, but it is live on any machine where the abort
  happened and the file was kept. Decision 4 closes it with one added condition in `_connect`;
  the entry's own outcome clause demands the outcome, so this is settled against evidence, not
  an owner question.
- **The Notes' causal story is narrower than the real state (non-blocking).** A read-only scan
  of this machine's state root found exactly six runs with duplicate `(key, tree, at)` groups,
  as the Notes say — but only one is the `lint`-at-`pr` shape
  (`20261206T063640Z-07-C8.3-implement`: `aidw agents validate --strict` and `aidw prompts check`
  both at `2026-12-06T07:51:48Z`); the other five are `suite`/`smoke` keys at other stages (e.g.
  `test` in `20261119T044535Z-05-P1.1-implement`). The entry itself says "the same shape is legal
  for any gate group", so the fix is correctly identity-general; no roadmap edit is proposed.
  The new §17 row should record the wider evidence rather than only the lint-at-pr story.
- **The "(the Z94 rule)" attribution is one row short.** The never-catch-a-code-defect principle
  is Z94's (`docs/specs/08-decisions.md:178`), but the specific "`ProgrammingError` is deliberately
  not caught" wording lives in Z97 (`:181`) and §9 (`docs/specs/run-observability.md:561` ff.).
  Both support the clause; the new §17 row should cite Z94/Z97 together.
- **Same-PR spec amendments are owed and pinned.** §5's DDL still carries the old key
  (`docs/specs/run-observability.md:409-412`) and §9's text still says the guard is
  `except ValueError` with "no `sqlite3` error ever escapes" (via Z97). The spec header mandates
  amendment in the same PR ("A task that needs one changed amends this document in the same PR",
  `docs/specs/run-observability.md:16-18`), and the entry's Notes pin the new §17 row. The DDL
  drift pin `tests/test_observability.py:297` (`test_columns_and_primary_keys_are_the_spec_ddl`)
  hard-codes the exact column order and primary key (`:355-374`) and must be re-baselined — it is
  a pytest pin, not a CI gate definition. **No Gate impact line is needed:** no gate command,
  stage id, config key, prompt, agent id, checker or `uv.lock` entry moves (the same scope Z92/Z93
  recorded as "Gate impact: none").
- **A tension the new §17 row must state, not re-decide.** Z94–Z97 repeatedly reject widening the
  per-run catch ("refuse at the boundary, never widen the catch"), while this entry explicitly
  adds `sqlite3.IntegrityError` to it. The entry owns that choice and it is coherent:
  `IntegrityError` is a constraint/data class (boundary validation cannot prevent every instance —
  e.g. duplicate `stages` names pass `load`, since Z95 validates entries, not uniqueness), while
  `ProgrammingError` still escapes. A side consequence worth recording: a record with duplicate
  stage names becomes one `unreadable` run instead of aborting the whole sync, which is §9's
  "one damaged run directory never blocks the index" applied to that class too.

## Premises verified

- **Entry and ordering.** `OB2.1a` is unticked (`docs/tasks/10 - Run observability.md:221`);
  every earlier entry in the phase file is ticked: OB0.1 `:91`, OB1.1 `:106`, OB1.2 `:132`,
  OB2.1 `:166`, OB2.2 `:191` (`grep -n '^- \['`). The Notes name no prerequisite other than
  "land this before OB3.1", which is ordering advice for later entries, not a dependency.
- **The wrong identity exists as described.** `_PRIMARY_KEYS["gate_outcomes"]` is
  `("repo_slug", "run_id", "key", "tree", "at")` (`aidw/observability.py:212`), matching §5's DDL
  (`docs/specs/run-observability.md:409-412`); `INDEX_SCHEMA_VERSION = "1"`
  (`aidw/observability.py:98`).
- **The abort mechanism is real.** `_insert_sql` is a plain `INSERT` (`aidw/observability.py:248`),
  `_write_run` inserts each gate outcome under that key (`:759-777`), the per-run guard catches
  only `ValueError` (`:841`), and sync wraps the walk in `with conn:` (`:978`), so an uncaught
  `IntegrityError` (a `DatabaseError` subclass, not a `ValueError`) rolls the whole transaction
  back — the Notes' "rolled the transaction back and left the cache empty" holds by code.
- **The version-check rebuild claim holds for versioned caches.** `_connect` raises on
  `stored != INDEX_SCHEMA_VERSION` (`aidw/observability.py:363-368`); `open_db` answers by
  unlinking the file with its WAL siblings and recreating (`:385-390`, `_discard_db` `:314`);
  pinned by `tests/test_observability.py:783` (`test_a_db_written_by_another_index_schema_is_rebuilt`).
  No test hard-codes the literal `"1"` for the index version (both assertions compare against
  `obs.INDEX_SCHEMA_VERSION`, `tests/test_observability.py:396,800`).
- **`ProgrammingError` escapes today and must keep escaping.** The guard's comment says so
  explicitly (`aidw/observability.py:843-848`); Z97 (`docs/specs/08-decisions.md:181`) and §9
  state the rule; `_text`'s docstring names the wrong-type bind as the case that must escape
  (`aidw/observability.py:543`).
- **The ordinal cannot collide.** `RunState.record_gate_outcome` appends
  (`aidw/state.py:396-397`); `merge_gate_outcomes` keeps base order then appends unseen rows,
  deduping only whole-row identity (`aidw/state.py:703-722`, T1 at `docs/specs/08-decisions.md`
  §17). Two outcomes differing only in `command`/`summary` have different identities, so both
  persist; positions in the persisted list are stable across writes, and `_write_run` deletes
  and rewrites all of a run's rows each sync (`aidw/observability.py:669`), so ordinals are
  recomputed, never stale.
- **The real-state evidence.** Read-only Python scan of
  `/Users/phil/software-projects/aidt-workspace/.aidw/state` (404 runs): exactly 6 runs carry
  duplicate `(key, tree, at)` groups; the lint-at-pr instance is
  `20261206T063640Z-07-C8.3-implement` with `['uv','run','aidw','agents','validate','--strict']`
  and `['uv','run','aidw','prompts','check']` both `passed` at `2026-12-06T07:51:48Z`. The
  `lint` key at stage `pr` comes from the product prompt `prompts/pr.md:35`
  (`aidw gate run lint $SCOPE -- …`), not from a toolkit gate definition.
- **`key`/`tree`/`at` are genuinely needed by the detail query.** `_gate_details` orders by
  `g.key ASC, g.tree ASC, g.at ASC` and its docstring relies on "`at` is in the primary key"
  (`aidw/observability.py:1357-1383`); Z105's implemented note records the same tie-break
  (`docs/specs/08-decisions.md:189`). Removing `at` from the key makes that order non-total —
  decision 3.
- **No other consumer of the index exists yet.** `grep -rn observability aidw/` shows no module
  outside `aidw/observability.py` imports it; OB3's CLI views are unticked
  (`docs/tasks/10 - Run observability.md:255,265`), so the schema change strands no reader.
- **Citations resolve and say what the entry claims:**

  | Citation | Exists? | Says what the task claims? | Evidence |
  |---|---|---|---|
  | `run-observability.md` §4 | yes (`:299`) | yes — delete-safe cache, whole-file corrupt-DB replacement support "rebuilds itself with no migration" | `docs/specs/run-observability.md:299-327`, Z92(f) |
  | `run-observability.md` §5 | yes (`:377`) | yes — carries the identity the entry calls wrong; the entry amends it, per the header's same-PR rule | DDL `:409-412`; header `:16-18` |
  | `run-observability.md` §9 | yes (`:561`) | partly — pins the per-run savepoint and `ProgrammingError` escape, but is silent on `IntegrityError`; the entry pins that clause and the §17 row records it | `:561-604`, Z95/Z97 |
  | `08-decisions.md` §17 | yes (`:1`) | yes — Z94 (`:178`) never catch code-defect classes; Z97 (`:181`) `ProgrammingError` escapes; Z92/Z93 (`:176-177`) whole-file replacement and the version check; Z105 (`:189`) the detail tie-break decision 3 extends | rows read in full |

  Both basenames are unique among tracked files; the entry cites no module, flag or key created
  by a later task (`aidw/observability.py` and `tests/test_observability.py` exist now, shipped
  by the ticked OB2.1/OB2.2).
- **Deterministic-check inputs cited, not re-derived:** target config/compatibility, stage list,
  agent configs, stage settings, entry existence, cited-section existence and base freshness
  were verified by AIDT before this run.

## Not checked

- The full suite and the AGENTS.md gates were not run (preflight runs only finding-scoped
  commands); "the new tests are green" is the implementer's obligation.
- The `IntegrityError` abort was not reproduced by executing `sync` (that would write outside
  the report); it is verified by code reading plus the six real-run fixtures above.
- No workflow or model was invoked; no later-stage plan output was inspected.

## Decisions

### 1. The ordinal's base: 0-based or 1-based

- Options: 0-based (`enumerate(record.gate_outcomes)`) | 1-based (`enumerate(..., start=1)`)
- Recommended default: 0-based — "position in the … list" reads as the list index, and `enumerate`'s default needs no offset constant.
- Pin: `aidw/observability.py:_write_run`
- Costs: A — ordinal 0 is falsy, so any future reader must test `is None` rather than truthiness (no such reader exists today); B — a permanent +1 offset against the list index that every test and oracle must carry.

### 2. Where `ordinal` sits in the `gate_outcomes` column order

- Options: `ordinal INTEGER` immediately after `run_id` (identity columns adjacent, mirroring the PK) | appended after `summary` (minimal diff to the existing column list)
- Recommended default: immediately after `run_id` — the DDL reads identity-first like the PK and the `stages` table, and the drift pin is re-baselined either way.
- Pin: `aidw/observability.py:_GATE_OUTCOMES`
- Costs: A — a mid-list insertion in the §5 DDL and the drift pin's expected column list (`tests/test_observability.py:355-374`); B — column order diverges from PK order, and the same test/spec re-baseline is still owed because the pin asserts exact order.

### 3. The failures detail's tie-break when `(key, tree, at)` ties

- Options: append `g.ordinal ASC` as the final `ORDER BY` tie-break (first-recorded evidence wins) | append `g.ordinal DESC` (last-recorded wins) | leave the `ORDER BY` unchanged and rely on index scan order
- Recommended default: `g.ordinal ASC` — it extends Z105's ascending smallest-wins rule to a total order the SQL itself guarantees, satisfying the Tests bullet's "resolves to one of them deterministically".
- Pin: `aidw/observability.py:_gate_details`
- Costs: A — one more sort key, the docstring's "`at` is in the primary key" rationale repaired, and the new §17 row noting it extends Z105's tie-break; B — reverses evidence precedence with no spec statement behind it; C — SQL leaves sorter ties unspecified, so "deterministically" cannot be honestly pinned.

### 4. The meta-less old-schema cache the motivating abort leaves behind

- Options: extend `_connect`'s usability check so a DB whose tables exist but carry no `meta.schema_version` row is also replaced whole (one condition, one test, one §9 sentence) | leave the check exactly as the entry describes and document that such a cache must be deleted manually
- Recommended default: extend the check — the entry's own outcome clause ("an old cache rebuilds itself with no migration") is otherwise false for precisely the cache state the L4 abort leaves, and a fresh DB (no tables yet) still passes untouched.
- Pin: `aidw/observability.py:_connect`
- Costs: A — one more whole-file-replacement trigger to state in §9 and pin in a test, consistent with Z92(f)'s delete-safe philosophy; B — on any machine where the abort left the file, every sync raises `OperationalError` until manual deletion, contradicting the done-condition.

## Decision

- decision 1 :: 0-based (`enumerate(record.gate_outcomes)`) — "position in the list" is the list index, and enumerate's default needs no offset constant.
- decision 2 :: `ordinal INTEGER` immediately after `run_id` — identity columns adjacent mirrors the PK and the `stages` table layout, and the drift pin is re-baselined either way.
- decision 3 :: append `g.ordinal ASC` as the final tie-break — extends Z105's ascending smallest-wins rule to a total order the SQL itself guarantees.
- decision 4 :: extend `_connect` to replace a tables-exist-but-no-schema_version DB whole — the only option that makes "an old cache rebuilds itself with no migration" true for the cache state the motivating abort leaves.

## Applied

- `docs/specs/run-observability.md` — a new *Amended (10-OB2.1a preflight)* header paragraph; §5's
  `gate_outcomes` DDL gains `ordinal INTEGER` immediately after `run_id` and
  `PRIMARY KEY (repo_slug, run_id, ordinal)`, with prose fixing the 0-based base and the ordinary
  `key`/`tree`/`at` columns; §7.1 gains the failures detail's `ordinal ASC` tie-break; §9 gains the
  tables-exist-but-no-`schema_version` whole-file replacement trigger and the
  `sqlite3.IntegrityError` savepoint clause, with `ProgrammingError` still escaping; §12's index
  bullet gains the three new test obligations.
- `docs/specs/08-decisions.md` §17 — new row **Z106** under the next free id (nothing reused or
  renumbered), recording decisions 1–4, the `IntegrityError`-versus-Z94–Z97 tension, the wider
  six-run real-state evidence, the Z94/Z97 attribution and a Gate impact of none.
- `docs/tasks/10 - Run observability.md` OB2.1a — `Done when` fixes the 0-based ordinal, its column
  position and the `ordinal ASC` tie-break, and states the extended whole-file replacement (`open_db`
  also replaces a tables-exist-but-no-`meta.schema_version` cache); `Tests` pins the ordinal values,
  the deterministic detail and the meta-less rebuild; `Notes` records the cache state the abort
  leaves.
- `## Coverage` re-synced to the new `Done when` block and verified with the repo's own checker,
  `aidw.workflows.citations._preflight_report_gaps`.

## Coverage

- entry ::   - Done when: `gate_outcomes`'s primary key is `(repo_slug, run_id, ordinal)` — `ordinal`⏎
- decision 1 ::     being the outcome's 0-based position in the run's append-ordered `gate_outcomes` list and⏎
- decision 2 ::     the column immediately after `run_id` — with `key`, `tree` and `at` kept as ordinary⏎
- entry ::     columns for the failures view's detail query, whose `(key, tree, at)` ties it breaks with⏎
- decision 3 ::     `ordinal ASC`, so a run whose gate outcomes share one `(key, tree, at)` indexes every row⏎
- entry ::     instead of aborting the sync; `INDEX_SCHEMA_VERSION` is `"2"`, which `open_db` answers by⏎
- decision 4 ::     replacing the file whole — a stored version that differs from it, and a file whose tables⏎    exist but carry no `meta.schema_version` row — so an old cache, including the one the⏎    motivating abort leaves, rebuilds itself with no migration; 
- entry :: a `sqlite3.IntegrityError`⏎    raised inside the per-run savepoint counts one `unreadable` run rather than rolling back⏎    the whole transaction, with `sqlite3.ProgrammingError` still escaping (
- cited 08-decisions.md :: the Z94 rule, so a⏎    wrong statement is never mistaken for damaged evidence); 
- entry :: and the new tests are green.
