# PR Explainer — 10-OB2.2

**Branch:** `10-OB2.2` · **PR:** [#288](https://github.com/curiouslittledroid/aidt/pull/288)
**Task:** OB2.2 — provide the query functions: `summary`, `stats`, `failures` and `active`.
**Companion documents:** `preflight-report.md` (the readings this PR was authorised by),
`build-results.md` (the implementation and its gates), `integration-test-guide.md` (the hand-run
verification), `summary.md` (the implementation story).

This document is for the reviewer: what was missing, which readings of the design the PR had to
settle, what it deliberately refuses to do, and how each claim is checked.

---

## 1. The setup

Phase 10 ("Run observability") exists because of one operator question the toolkit could not
answer. Every `aidw` run already writes `<state root>/<repo-slug>/runs/<run-id>/state.json` —
stages, models, token usage, cost, timestamps, statuses, gate outcomes. The data was all there.
But its only readers were `aidw runs list` and `aidw runs show`, which answer **one run at a
time**. The questions actually asked between runs had no answer anywhere:

- what ran today, and what did it cost?
- which model is burning the most money, this week against last?
- which runs failed this week, and *why* — which gate, which stage?
- what is running right now, across every repo in the state root?

Answering those by hand means walking hundreds of `state.json` files with `jq`.

The phase is sequenced so each layer rests on the one before it: **OB1** shipped the failure
taxonomy (`classify_run` → a frozen `Outcome(outcome, reason)` over closed vocabularies), **OB2.1**
shipped the derived SQLite index (`observability.db` + `sync`, the only writer). This PR is the
**read side** of that index.

## 2. What the PR adds

Four pure functions over a caller-owned `sqlite3.Connection`, one frozen view dataclass each, with
a deterministic dict form:

```python
summary(conn, *, today=None)               # -> SummaryView(today, outcome_counts,
                                           #      cost_usd_today, active_runs, recent_failures)
stats(conn, *, since=None, until=None, repo=None)     # -> StatsView(by_model, by_day, by_workflow)
failures(conn, *, reason=None, since=None, until=None, repo=None)   # -> FailuresView(groups)
active(conn)                               # -> ActiveView(runs)
```

- **`stats`** aggregates `cost_usd` / `total_tokens` / `duration_seconds` by model, UTC day and
  workflow, with inclusive calendar-date and `repo` filters.
- **`failures`** groups the reason-carrying outcomes by reason, each row naming *the* failing gate
  or stage.
- **`summary`** is the "what happened today" header: today's outcome counts and cost, the live
  runs, and the last seven UTC days of failures.
- **`active`** is the cross-repo "what is running right now".

That is the feature. There is **no** new subcommand, flag, TUI screen or HTTP route — OB3.1,
OB3.2, OB4.1 and OB5.1 are explicit non-goals here. This PR builds the seam those three render.

## 3. The problem it prevents, which is most of the diff

The design named the four views without fixing any of their semantics. Left open, each consumer
(CLI, TUI, HTTP) would have written its own SQL and its own reading, and "which model costs most"
would have had three slightly different answers. So the bulk of the work is settling seven
questions once, in code and in Z105:

| Question the design left open | What this PR fixes it as | Why the obvious alternative was refused |
|---|---|---|
| What does "recent" mean in `summary`? | The last **seven UTC calendar days counting today** (`today - 6 <= day <= today`), newest first, uncapped | "The last ten failures" makes "recent" silently mean *months*, and a count cap is a second invented constant |
| What does "non-`succeeded`" mean in `failures`? | The **reason-carrying** set: `failed` / `blocked` / `aborted` / `interrupted` | Taken literally it drags live `running` runs into *failures* with an empty reason, and every consumer then special-cases a `None` bucket |
| Are `since`/`until` inclusive? | Inclusive UTC calendar-date bounds on `runs.created_at`'s day; a malformed bound **raises `ValueError` naming the parameter** | A half-open `[since, until)` interval silently excludes the whole `--until` day; an empty result for a typo hides the typo |
| How is output ordered? | Stat groups ascending by group key; failure and active rows newest-first by `created_at`, `(repo_slug, run_id)` breaking ties | Magnitude ordering is prettier but shifts whenever a value changes, so "stable structure" tests would have to sort before comparing |
| Which detail does a failed run name? | The single failing gate **outranks** the failing stage; smallest gate `key` / stage `name` wins, gate ties broken on `(key, tree, at)` | Naming stage `I1` when the truth is gate `test` sends the operator to the wrong place |
| May a query write? | No. Only SELECT — `open_db`, the corrupt-DB rebuild and the lazy sync stay with the commands that own them | `open_db` is a *write* path (mkdirs, schema creation, whole-file replacement of a corrupt DB), so a query reusing it would break §9's command-owned rebuild and duplicate corruption handling |
| What is the container shape? | One frozen dataclass per view, tuple fields, repeatable `to_dict()` | Plain JSON-ready dicts leave the shape unpinned (a key rename is silent) and the container mutable |

Two implementation-time readings are worth flagging to a reviewer because the code would look
arbitrary without them:

- **The view fields are tuples, not lists.** A list field on a frozen dataclass is still mutable in
  place, which Z105(b)'s "cannot be edited in place" forbids. `to_dict()` emits JSON-ready lists.
- **`summary`'s `today` defaults to `None`,** resolved inside the call. A literal
  `datetime.date` default is evaluated once at import and would freeze the day.

## 4. The bug the test stage caught — precision is part of the contract

The first implementation rounded `stats`'s `cost_usd` aggregates to six decimals — the precision
`RunState.totals()` and §4.1's stored `runs.cost_usd` carry — on the theory that float-addition
noise (`0.10 + 0.05` is `0.15000000000000002`) could break the byte-equality the ordering rule
implies.

That was wrong. Requirement 4 and §7 pin **`SUM(stages.cost_usd)`**, and the regression test
`tests/test_observability.py::test_stats_preserves_the_sql_sum_precision_for_model_costs` shows
five stage rows of `0.0000003` summing to `1.5e-06` while `stats()` returned `2e-06`. The rounding
is gone from `_stat_groups`, which now converts the driver's numbers and never re-rounds them —
byte-equality is the *ordering* rule and does not require rounding.

`summary`'s `cost_usd_today` **keeps** its six-decimal rounding, because it sums already-rounded,
stored run totals. That asymmetry is deliberate, and the regression test exists to keep the two
cases distinguishable. Integration guide scenario L2 reproduces exactly this: the two printed
numbers must be equal, and the third (the stored run-scoped total, `2e-06`) must *not* match them.

## 5. What the change deliberately does *not* do

- **No user-facing surface.** No `aidw runs summary|stats|failures|sync`, no `--json`, no TUI, no
  HTTP. Only a Python caller can reach these functions today; the surfaces are OB3.1/OB3.2, OB4.1
  and OB5.1.
- **No write authority and no new dependency.** `SCHEMA_VERSION` stays 1, the H0.1 two-writer model
  is untouched, `sync` remains the index's only writer, and `uv.lock` does not move.
- **No materialized aggregate tables.** At this scale the views are `GROUP BY` queries over
  `runs`/`stages`, which stay fast and cannot go stale.
- **No gate moves.** No stage id, `when=` token, config key, prompt, agent, checker, schema node or
  CI gate changes. The only spec edits are the two status lines and the Z105 appendix.

## 6. How each claim is checked

| Claim | Where |
|---|---|
| A view only SELECTs and writes nothing | `test_the_views_only_select_and_write_nothing` — an `sqlite3` **authorizer** plus whole-tree, table-dump and file-set snapshots |
| One frozen container per view, repeatable dict form | `test_each_query_returns_one_frozen_view_dataclass`, `test_the_views_are_frozen_and_their_dict_form_is_deterministic` |
| The seven-day window, both edges | `test_summary_answers_today_and_the_seven_day_window` (injected day), `test_summary_defaults_to_the_current_utc_date` |
| `running` absent from `failures`, all four reason-carrying outcomes present | `test_failures_are_the_reason_carrying_outcomes_grouped_by_reason` |
| The single failing gate/stage, red gate outranking a failing stage | `test_failures_names_the_single_failing_gate_or_stage` |
| Inclusive bounds and the fail-closed malformed bound | `test_stats_since_and_until_are_inclusive_utc_day_bounds`, `test_stats_and_failures_refuse_a_malformed_day_bound` |
| Deterministic ordering | `test_every_view_is_deterministic_and_ordered`, `test_stats_groups_ascend_by_key_not_by_magnitude` |
| `SUM(stages.cost_usd)` unrounded | `test_stats_preserves_the_sql_sum_precision_for_model_costs` |
| All of it at once, against an independent oracle | `test_views_property` (seeded, 12 runs) |

Gates on the final tree: `tests/test_observability.py` 55 passed, full suite 3629 passed,
`doctor` 0 failed, `prompts check` and `agents validate --strict` 0 error(s)/0 warning(s). The
hand-run procedure and its per-scenario expectations are in `integration-test-guide.md`.

## 7. Reviewing this PR — where to look first

1. **`FAILURE_OUTCOMES` and the seven-day window** (`aidw/observability.py`) — the two places where
   the design's wording and the taxonomy's closed vocabulary had to be reconciled. Z105(d) explains
   the reading; disagreeing with it is a design conversation, not a bug report.
2. **`_stat_groups`** — confirm no rounding survives, and that the `summary` rounding in the other
   direction is intentional (§4 above).
3. **The detail rank** — a red gate must beat a failing stage, or `failures` misdirects the
   operator.
4. **The purity test** — if a future edit adds a write to a view, this is the test that should go
   red, and it is the one worth re-reading when it does.

## 8. One finding outside this PR's scope

Running the integration guide's purity scenario (L4) against this machine's real state root turned
up a **pre-existing index defect from OB2.1**, not a regression here: the `gate_outcomes` primary
key `(repo_slug, run_id, key, tree, at)` collides on a naturally occurring multi-command gate
group — the `pr` stage's `lint` gate records `aidw doctor`, `aidw agents validate --strict` and
`aidw prompts check`, and two land in the same second. `sync` raises `sqlite3.IntegrityError`, the
transaction rolls back and the cache stays empty, so on a populated root the index cannot be built
at all.

This PR does not touch that code path (`git diff` shows no change to `_write_run` or the schema),
and the defect is tracked as roadmap task **OB2.1a**, which specifies the fix — an `ordinal`-based
primary key, `INDEX_SCHEMA_VERSION` `"2"`, and an `IntegrityError` counted as one unreadable run
instead of a whole-transaction rollback. **`OB2.1a` must land before OB3.1**, which is the first
consumer that would show an empty index to an operator.
