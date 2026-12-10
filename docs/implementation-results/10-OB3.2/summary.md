# Implementation Summary — 10-OB3.2

**Branch:** `10-OB3.2` · **Spec:** `docs/specs/run-observability.md` §6.2, §7.1, §9, §11, §12;
`docs/specs/06-configuration.md` §14; `docs/specs/08-decisions.md` §17 Z107–Z110

## 1. The problem it was solving

Phase 10 OB3 began the `aidw runs` CLI views: OB3.1 shipped `summary` and `stats` over the
derived index OB2.1 introduced, and OB2.2 shipped the query functions behind it. What was still
missing was the rest of the surface the planning preflight had spread across OB3.1 and OB3.2:
there was no way to ask the CLI *which runs failed, and why*; no explicit way to rebuild or
publish the index; and no machine-readable form of the run listing or a single run for the
TUI and HTTP views that OB4/OB5 would come to depend on. The failure question was the sharpest
gap, because OB2.2's `failures` query already carried a taxonomy of failure reasons in
`aidw/outcome.py` and a per-run `FailureDetail`, but nothing rendered it — the operator could
only read `outcome` in the plain listing and guess at the reason.

That mattered beyond convenience. The reason taxonomy is what distinguishes a genuinely
finished-but-failed run from one that was interrupted, blocked or aborted, and a live `running`
run must not be mistaken for a failure at all (AC-3, AC-4). Any CLI that answered "what failed"
by scanning for `outcome != succeeded` would have created exactly that confusion, so the
question was not merely unexposed but exposed nowhere on purpose.

## 2. The core idea

The central decision was that the CLI renders the shipped query functions and nothing else of
its own: `runs failures` calls `aidw/observability.py:failures` unchanged, `runs sync` calls the
shipped `sync`, and the text form is a new pure renderer (`report.py:failures_lines`) sitting
beside the existing `summary_lines`/`stats_lines`. One query path, one seat that owns the text
vocabulary, and therefore no second, looser definition of "failed" creeping in at the CLI layer.

Around that, the second organising idea was to distinguish explicitly *who owns the index*.
`failures` is index-backed and inherits the full view contract — a lock timeout gives §9's stale
read plus a stderr note, an `IndexUnavailable` exits 1. `list` and `show`, by contrast, read
`state.json` and only opportunistically refresh the index, so their lazy sync is best-effort:
a locked or corrupt cache costs a note and nothing else (AC-5, AC-6). And `sync` itself is
deliberately not a view: since publishing the rebuild is its whole job, a peer-held lock there
is exit 1 rather than the stale read a view would take.

The alternative these were chosen over — a Typer `Choice` on the shared flat command's options
— was rejected explicitly, because the `runs` options are declared once on the flat command and
a parse-time `Choice` would have failed every other action. Validation of `--reason` therefore
lives in the command body against `aidw.outcome.REASONS`, following the `_runs_stats_selection`
precedent, with an unknown value becoming the exit-2 usage error that names the set.

## 3. What was built, piece by piece

**The two new actions on the flat `runs` command (`aidw/cli.py`).** `failures` and `sync`
attach to the existing `runs` command rather than becoming a nested command group, keeping
Z107(a)'s flat-command hygiene intact. That in turn required the action-help and
unknown-action vocabulary to grow (`RUNS_ACTIONS`, `RUNS_VIEW_ACTIONS`, `RUNS_STATE_ACTIONS`,
`RUNS_FAILURE_REASONS`), which is why the corresponding test pins were re-baselined rather than
merely extended: the command's self-description is part of its contract. `--repo` on the new
actions inherits the unchanged exit-2 global-placement refusal, and `--full`/`--reason` on
actions that do not own them are accepted-and-unread, following the same precedent.

**Filtering and the reason vocabulary.** `--reason` is validated in the body against the
shipped set, so the reserved `preflight-refused` reason is accepted and matches nothing, while
an unknown value exits 2 naming the whole sorted vocabulary. `--since`/`--until` reuse the
query's own parsing, so malformed bounds stay the query's `ValueError` surfaced as exit 2. When
the index is missing or stale, all three of `failures`, `list` and `show` now refresh it before
reading — the wiring that previously covered only `stats`, extended to the new actions.

**The text renderer (`aidw/report.py:failures_lines`).** A pure function over a `FailuresView`:
one header per reason group in the view's order, rows newest-first through the shared
`outcome_line`, and the `FailureDetail` source/name when the view carries one. Its most
deliberate detail is the empty case. An empty root prints the literal `no runs`, while a root
full of successful runs prints `no failures`; the distinction is keyed on `run_count` rather
than on the group list, because a tree with runs in it is not empty and telling the operator
otherwise would be a lie. Purity is worth stating as a design property rather than a
convention: the function performs no I/O, mutates no view, and is deterministic, which is what
lets it be tested as a property rather than through the CLI.

**The `--json` forms.** `failures --json` emits the full `FailuresView.to_dict()` of the
*filtered* query — filters select rows here, unlike `stats`'s presentation selectors — and an
empty result is `{"groups": []}` rather than prose. `list --json` is one `{"runs": [...]}`
object with five pinned row keys in `list_runs` order, where `reason` is null exactly where the
text prints a bare outcome and `branch` is null exactly where the text prints `-`; the null
rules are defined against the text form so the two can never drift. `show --json` serialises the
post-recovery `StageRecord` — recovery applied once and rendered by both forms, so JSON and text
cannot disagree about a pre-recovery record — through `dataclasses.asdict`, and `gate_outcomes`
through `dataclasses.asdict(GateOutcome)`, carrying `exit_code` even though the text omits it.
The key inventory is the dataclasses' own field set, not an author-picked subset, and the
relationship to the text is §6.2's one-way rule: nothing in the text is invented that the JSON
lacks, which is not the same as equality of keys. The recovery stays display-only; no
`state.json` byte moves.

**One containment for a pre-existing fault.** A single `read_guard` now wraps the index-backed
views' lazy sync. It contains a raw-`sqlite3` traceback that could already surface on a stale
cache whose column had been renamed, applying §9's recorded exit-1 rule rather than
re-deciding it. This is expressed as a recorded implementation-time reading (Z110(g)) rather
than a new spec decision.

**Two one-line status repairs.** `docs/specs/07-quality.md` §16's observability cell and
`docs/specs/run-observability.md`'s header sentence each moved by a single line, from a state
that no longer matched the code to one that states the CLI surfaces (§6.2) shipped in Phase 10
OB1–OB3 and the TUI/HTTP views pending. The traceability stage appended Z110 recording the
readings the spec left to the code.

## 4. What it deliberately did not do

- **OB4.1 (`aidw dashboard`, the `textual` extra) and OB5.1 (`dashboard serve`)** were not
  started. They are separate tasks, and the consequence inside this one is that the query's
  `repo` filter stayed a TUI/HTTP surface with no CLI flag — adding one here would have invented
  a parameter the remaining views had not settled.
- **`summary --json` stays refused at exit 2.** `summary` is text-only by Z107(h)'s recorded
  decision; this task adds `--json` only to `list`/`show` and `failures`.
- **No changes to `aidw/observability.py`'s query/sync functions or `aidw/state.py`.** OB2.1's
  notes forbid giving `state.py` index knowledge, so this task is CLI and renderer wiring only.
  Where a behaviour looked wrong (the traceback above), it was contained at the CLI layer
  instead of being fixed at the query layer.
- **No roadmap checkbox and no substantive §17 decision row.** The record and traceability
  stages own those; only Z110's implementation-time readings were appended, by the
  traceability stage.
- **No commit, push or pull request.** The `/pr` stage owns delivery; the build-results header
  still carries its not-yet-opened note.

## 5. Verification

The repository's own gate list from `AGENTS.md` was run, plus the template's whitespace check;
no build or lint command was invented, because this repository configures neither.

The full test suite passed: `3711 passed in 68.26s (0:01:08)` via
`aidw gate run suite --ignore … -- uv run --frozen pytest`. That result is cited rather than
re-executed — the build results record that `aidw gate run suite` on this run reported
`reused: gate 'suite' passed for tree 4a61f069765a at 2026-12-10T22:57:49Z by stage
'update-traceability'`, and the build results cite that recorded observation with its origin
instead of paying for the suite twice. `tests/test_cli.py`'s 234 collected cases are part of that
same run; only the collection count was taken separately. `uv sync --frozen` passed (exit 0).
`uv run --frozen aidw doctor` passed with `26 checks: 0 failed, 2 warning(s)` — the warnings
being the dirty working tree and a missing `.mcp.json`. `prompts check` resolved with 0 errors
and 0 warnings, `agents validate --strict` reported 12 agent configs with 0 errors and
0 warnings, and `git diff --check` was clean. Every gated command used the same declared scope,
excluding `docs/implementation-results`, `docs/architecture` and `docs/tasks` — documents other
stages write, never source, tests, config or lockfiles.

Two gate rows are recorded as **unverified**, and they stay unverified here: **Build** — this
repository configures no build step and CI builds nothing, so no build was run rather than an
invented one; and **Lint** — no linter, formatter or type-checker is configured
(`AGENTS.md`; `docs/specs/07-quality.md` §15). No gate failed on this tree.

The task-specific gates were all satisfied inside that single suite run against tree
`4a61f069765a`, with no subset re-run. In substance: `failures` groups reason-carrying runs with
their failing stage/gate detail and never lists a live lock-held `running` run; `--reason`,
`--since` and `--until` select rows with both bounds inclusive, the reserved reason is accepted
and matches nothing, and an unknown reason is exit 2 naming the whole vocabulary; `no runs`
stays distinguishable from `no failures` in both text and `--json`; `failures --json` equals the
filtered `FailuresView.to_dict()` and is `{"groups": []}` when empty; `sync` prints one counts
line and exits 0 even with an unreadable run (count on stderr), exits 1 only on a peer-held
lock, and refuses `--json` at exit 2 while `--full` forces the rebuild; `list --json` holds its
five pinned keys, both null rules and `list_runs` order (empty root `{"runs": []}`); `show
--json` mirrors the text over the post-recovery `StageRecord` and the `GateOutcome` field set
including `exit_code`, and moves no `state.json` byte; deleting the index reproduces identical
output on the new surfaces, `list`/`show` still render and exit 0 when the index cannot be used,
and an index-backed view refuses a cache the lazy sync cannot repair without a traceback
(Z110(g)). `failures_lines` is proven pure, and the property runs confirm the new surfaces agree
with the shipped structures.
