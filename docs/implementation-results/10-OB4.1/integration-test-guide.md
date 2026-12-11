# Integration Test Guide — 10-OB4.1

Hand-run procedure for the opt-in `aidw dashboard` TUI, the fifth query function
`aidw.observability.runs`, the shared `runs show` renderer, and the packaging change that makes
`textual` an optional `tui` extra, on branch `10-OB4.1`.

Companion documents in this directory: `build-results.md` (the recorded evidence this guide
cites) and `10-OB4.1-prompt.md` (the task prompt that fixes the acceptance criteria and the
explicit non-goals). This guide is written from those two documents and from the changed files;
**nothing in it has been executed by the toolkit**. Every outcome below is either quoted from
the changed files or cited from a build-results row — no run was performed to produce it.

> **Revision (10-OB4.1, hand-run pass, `docs/specs/08-decisions.md` §17 Z114).** The guide was
> then executed on this worktree with a real terminal. Two of its expectations were wrong about
> the code, and the code was wrong twice over: the run table now holds focus at mount so the
> single-letter bindings work before `tab`, `escape` clears the filter input's text as well as
> the filter set, and the two empty states are worded apart (the `reflect()` branches were
> swapped). S3, S4, S10 and S11 below state the corrected behaviour, Z114 records the decision,
> and the gate counts are the ones re-measured after the fix (`3766 passed`, gate `suite`).

## 1. What this guide covers

This procedure exercises the change of task 10-OB4.1 on branch `10-OB4.1`: the new pure query
function `aidw.observability.runs(...)` and its frozen `RunsView`/`RunRow`; the new
`aidw/dashboard.py` screen (summary header, live-filtered run table, cost-by-model and
cost-by-day panels, `enter` detail panel, in-app status area, manual refresh); the `runs show`
renderer extracted into `aidw/report.py` and shared by the TUI and `aidw runs show`; the flat
`dashboard` command with its empty action set, its exit-2 unknown-action refusal and its
exit-1 missing-extra path; the `tui = ["textual"]` extra plus the dev-group mirror and the
re-synced lock; and the two shipped-status documentation lines. It walks the repository's own
tooling and documents, then the custom CLI/library/TUI surfaces.

It is a **hand-run procedure**: the person reading it runs the commands, in their own
environment, with their own credentials. It touches **no browser UI and no external/cloud
surface** — no changed file, build-results row or task-prompt statement points at one (the HTTP
view is OB5.1's explicit non-goal) — so those two groups are stated as empty in §2.3 and §2.4.

Two build-results rows bound what this guide may claim. The **`Lint` row is `unverified`** — no
linter, formatter or type-checker is configured in this repository (`build-results.md`,
"Deviations observed during recording"; `AGENTS.md`, "Gates"), so no lint command appears
below and none may be invented. The build results also **cite** the `suite` gate rather than
re-running it; the recorded count is cited here the same way.

All commands assume this worktree as the working directory and the `uv run --frozen` form
`AGENTS.md` fixes:

```bash
cd /Users/phil/software-projects/aidt-workspace/10-OB4.1
```

Two configuration keys matter and are referenced by name, not by a path belonging to one repo:
the results live under `paths.implementation_results_dir` (`docs/implementation-results/` in
this repo, whose `paths:` block is deliberately unset — `docs/aidw/config.yaml`), and every
scenario that needs recorded runs redirects the state base with the `AIDW_STATE_DIR`
environment variable (`aidw/paths.py:STATE_DIR_ENV_VAR`) so this workspace's real run history
is never touched.

## 2. Scenarios

### 2.1 Repository tooling and documents

#### Scenario T1 — The repository's configured verification gates

**Prerequisites.** This worktree checked out at `10-OB4.1`; `uv` on `PATH`; Pi installed for
`doctor` and `agents validate` (CI installs it before those commands); network access only for
what the frozen lockfile sync needs.

**Command(s) or steps.** Run exactly these, in order (`AGENTS.md`, "Gates — run exactly these,
and only these"), plus the whitespace check and the build row the build results also record:

```bash
uv sync --frozen
uv run --frozen pytest
uv run aidw doctor
uv run aidw agents validate --strict
uv run aidw prompts check
git diff --check
uv build --out-dir "$(mktemp -d)"
```

**Expected observable result.** `uv sync --frozen` exits 0 and reports a `Checked … packages`
line (the build results record `Checked 24 packages`). `pytest` exits 0; the build results
record `3758 passed` on tree `36d3924004e3`, cited from gate `suite` — the hand-run revision's
re-measurement after the Z114 fix is `3766 passed` (the two new tests are why). `aidw doctor` exits 0 and
reports `26 checks: 0 failed, 2 warning(s)` — the two warnings are a dirty working tree and a
missing `.mcp.json`, so a clean tree tonight may show fewer. `aidw agents validate --strict`
reports `12 agent config(s): 0 error(s), 0 warning(s)`. `aidw prompts check` reports
`resolved repo prompts: 0 error(s), 0 warning(s)`. `git diff --check` prints nothing and exits
0. `uv build` exits 0 and writes `aidt-3.0.2-py3-none-any.whl` into the temporary directory;
`uv build` is **not** one of the repo's named gates — it is the build-results template's Build
row, recorded as a pass.

**How to tell pass from fail.** Any non-zero exit is a fail. A pytest summary line that is not
`… passed` (or any `failed`/`error` count), a `doctor` line naming a failed check, an
`error(s)` count above 0 in the agents/prompts lines, or output from `git diff --check` is a
fail. A *pre-existing* `doctor` warning is not a failure; a *new* failed check is. This
repository configures **no build step and no linter** — do not run one, and do not treat the
missing lint step as a gap you can close: the `Lint` row of the build results is `unverified`
for exactly that reason (`AGENTS.md`; `docs/specs/07-quality.md` §15).

**Cost, permission or destructive warning.** No spend beyond local compute. `pytest` spawns
many temporary git repositories and took ~66 s on the recorded machine. `uv sync --frozen`
writes `.venv/` inside this worktree (the normal dev environment). `uv build` writes only into
the `mktemp -d` directory — record its path, §3 deletes it.

#### Scenario T2 — The `tui` extra, its dev mirror and the guarded import

**Prerequisites.** T1's `uv sync --frozen` completed, so the locked dev environment (which
mirrors `textual` from the `tui` extra) is in place.

**Command(s) or steps.**

```bash
sed -n '/\[project.optional-dependencies\]/,/^\[project.scripts\]/p' pyproject.toml
sed -n '/\[dependency-groups\]/,/pytest.ini_options/p' pyproject.toml
uv run --frozen python -c "import textual, sys; print(textual.__version__)"
rg -n "^(from|import) textual" aidw/
rg -n "textual" uv.lock | head -5
```

**Expected observable result.** `[project.optional-dependencies]` declares `tui = ["textual"]`
with no version bound, unchanged `rich = ["rich>=13"]` beside it. `[dependency-groups] dev`
carries `"textual"` beside `hatchling`, `pytest` and `pytest-xdist`. The import prints a
version — the build results record the resolved `textual` **8.2.8**. `rg` over `aidw/` returns
**one** file, `aidw/dashboard.py`, and no match in `aidw/cli.py`, so the core CLI never imports
the TUI at module scope (the build results' `test_only_the_tui_module_imports_textual_at_module_scope`
and `test_a_plain_cli_import_never_loads_the_tui_module`). `uv.lock` names `textual` for the
dev edge.

**How to tell pass from fail.** Fail if `tui` carries a version specifier or sits in
`[project.dependencies]` (AC-8: no hard dependency), if the dev group lacks `textual` (the
frozen gate would then skip the TUI component tests instead of running them — the reason the
mirror exists), if `rg` matches `textual` anywhere except `aidw/dashboard.py`, or if the import
fails in the dev environment.

**Cost, permission or destructive warning.** none (reads and one import; no install beyond
T1's).

#### Scenario T3 — The two shipped-status lines

**Prerequisites.** None beyond the worktree.

**Command(s) or steps.** Read the two edited lines:

```bash
git diff -- docs/specs/07-quality.md docs/specs/run-observability.md
rg -n "Run observability \(presentation layer\)" docs/specs/07-quality.md
sed -n '1,9p' docs/specs/run-observability.md
```

**Expected observable result.** Exactly one changed line in each file. The §16 cell in
`docs/specs/07-quality.md` reads "In progress — taxonomy, derived index, CLI views and the
`aidw dashboard` TUI implemented (Phase 10 OB1–OB4); HTTP view pending". The
`docs/specs/run-observability.md` status header reads "…the taxonomy (§3), the derived index
(§4–§5, §8–§9), the CLI surfaces (§6.2) and the `aidw dashboard` TUI (§6.3) shipped in Phase 10
OB1–OB4; the HTTP view (§6.4) is pending."

**How to tell pass from fail.** Fail if either sentence still calls the TUI pending, if either
file shows more than one changed line, or if the wording claims the HTTP view shipped (it is
OB5.1's explicit non-goal — task prompt, "Explicit non-goals").

**Cost, permission or destructive warning.** none.

### 2.2 Custom CLI, library and TUI surfaces

All scenarios below run against a scratch state base at `/tmp/ob41-it/state`, selected with
`AIDW_STATE_DIR`, and two scratch repositories. They never read or write this workspace's own
run history.

#### Scenario S0 — Seed a scratch state tree

**Prerequisites.** `git` on `PATH`; T1's frozen environment; a spare directory `/tmp/ob41-it`.
This seeds *recorded* runs through the shipped `aidw.state` writers — the same `create_run` /
`save` pair `tests/test_cli.py` and the prior task's guide use — because a real failed run can
only be produced against a real Pi model (see §4). A hand seed is what makes the expected row
sets calculable.

**Command(s) or steps.**

```bash
mkdir -p /tmp/ob41-it
git init -q /tmp/ob41-it/alpha
git init -q /tmp/ob41-it/beta
```

Then, from this worktree:

```bash
uv run --frozen python - <<'PY'
import dataclasses
from datetime import datetime, timedelta, timezone
from pathlib import Path

from aidw import state as state_mod
from aidw.paths import TargetRepo, WorkspacePaths

base = Path("/tmp/ob41-it/state")
repos = {"alpha": Path("/tmp/ob41-it/alpha"), "beta": Path("/tmp/ob41-it/beta")}
now = datetime.now(timezone.utc)
old_day = (now - timedelta(days=30)).strftime("%Y-%m-%d")


def seed(repo_name, label, workflow, status, *, model, cost, created_at):
    repo = repos[repo_name]
    state_root = WorkspacePaths.resolve(
        TargetRepo.resolve(repo), state_dir_override=base
    ).state_root
    runs_root = state_root / "runs"
    record = state_mod.create_run(runs_root, repo, workflow, label=label, branch=label)
    stage = state_mod.StageRecord(
        name="stage-1",
        agent="implementer",
        model=model,
        status=status,
        exit_code=0,
        cost_usd=cost,
        usage={"input_tokens": 1000, "output_tokens": 500, "cost_usd": cost},
        artifacts={"out": f"stages/stage-1.out.md"},
    )
    record = dataclasses.replace(
        record, status=status, created_at=created_at, stages=[stage]
    )
    state_mod.save(state_mod.run_dir(runs_root, record.run_id), record)
    print(repo_name, record.run_id)


seed("alpha", "10-OB4.1-ok", "implement", state_mod.SUCCEEDED,
     model="model-a", cost=0.1234, created_at=state_mod.utcnow_iso())
seed("alpha", "10-OB4.1-red", "review", state_mod.FAILED,
     model="model-b", cost=0.05, created_at=state_mod.utcnow_iso())
seed("alpha", "10-OB4.1-old", "implement", state_mod.SUCCEEDED,
     model="model-a", cost=0.2, created_at=f"{old_day}T09:00:00Z")
seed("beta", "10-OB4.1-beta", "implement", state_mod.SUCCEEDED,
     model="model-a", cost=0.01, created_at=state_mod.utcnow_iso())
print("old_day", old_day)
PY
```

Record the four printed run ids and the printed `old_day`.

**Expected observable result.** Four `<repo-name> <run-id>` lines plus one `old_day
<YYYY-MM-DD>` line. `<base>/alpha/runs/<run-id>/state.json` exists for the three alpha runs and
`<base>/beta/runs/<run-id>/state.json` for the beta run. The repo slugs are `alpha` and `beta`:
the scratch repos have no `origin` remote, so `aidw/paths.py:_repo_slug` falls back to the
workspace-root basename. No `observability.db` exists until the next scenario runs.

**How to tell pass from fail.** Fail if the script raises (typically a missing `/tmp/ob41-it`
parent or a non-git directory), if fewer than four run ids print, or if any `state.json` is
missing or does not parse (`python -m json.tool <file>`).

**Cost, permission or destructive warning.** Writes only under `/tmp/ob41-it`. No git commit,
branch or worktree is created. Never point `AIDW_STATE_DIR` at this repository's own state
directory for any scenario in this guide.

#### Scenario S1 — The fifth query function `runs(...)` and its purity

**Prerequisites.** S0's seed; the printed `old_day`.

**Command(s) or steps.** First build the index through the CLI's own sync path (the query
function itself must never sync):

```bash
export AIDW_STATE_DIR=/tmp/ob41-it/state
uv run --frozen aidw --repo /tmp/ob41-it/alpha runs sync
shasum -a 256 /tmp/ob41-it/state/observability.db   # sha256sum on Linux
```

Then call the view directly over the built index:

```bash
uv run --frozen python - <<'PY'
from pathlib import Path

from aidw import observability

base = Path("/tmp/ob41-it/state")
conn = observability.open_db_readonly(base)
try:
    def ids(**filters):
        return [row.run_id for row in observability.runs(conn, **filters).runs]

    print("all:", len(ids()))
    print("repo=beta:", ids(repo="beta"))
    print("workflow=review:", ids(workflow="review"))
    print("outcome=failed:", ids(outcome="failed"))
    print("model=model-a:", len(ids(model="model-a")))
    print("model=model-b:", ids(model="model-b"))
    first = observability.runs(conn).runs[0]
    print("first:", first.to_dict())
finally:
    conn.close()
PY
shasum -a 256 /tmp/ob41-it/state/observability.db
```

**Expected observable result.** `runs sync` exits 0 with one `synced=… skipped=… unreadable=0
removed_runs=0 removed_repos=0` line. The view prints `all: 4`; `repo=beta:` the beta id;
`workflow=review:` the red id; `outcome=failed:` the red id; `model=model-a: 3`; `model=model-b:`
the red id; and `first:` a `RunRow` dict with the keys `repo_slug`, `run_id`, `workflow`,
`created_at`, `outcome`, `reason`, `cost_usd`, `models` — `reason` is `null` for a succeeded
row, and `models` is a list with the run's distinct models ascending. The two checksums are
identical.

**How to tell pass from fail.** Fail if `all` is not 4, if `model=model-a` is not 3 (the
`model` filter must match through the `stages` join, any stage carrying that model), if any id
list is in a different order than newest-first by `created_at`, if `reason` is `""`/absent
instead of `null` on a succeeded row, if `models` is a string rather than a list, or if the two
checksums differ (the query must SELECT only and create no file). The authoritative purity gate
is the recorded test `test_the_views_only_select_and_write_nothing`, and the inclusivity gate is
`test_runs_since_and_until_are_inclusive_utc_day_bounds`; if you want the day bound by hand,
call `observability.runs(conn, since=old_day, until=old_day)` and expect exactly the old run.

**Cost, permission or destructive warning.** `runs sync` writes only
`/tmp/ob41-it/state/observability.db` (and its lock file) under the scratch base; no
`state.json` byte changes.

#### Scenario S2 — `aidw dashboard --help` is one flat command

**Prerequisites.** T1's environment; T2's `textual` present.

**Command(s) or steps.**

```bash
uv run --frozen aidw dashboard --help
echo "exit=$?"
```

**Expected observable result.** Exit `0`. A usage line of the form `aidw dashboard [ACTION]`,
the argument help "No action: opens the interactive TUI (`tui` extra required).", the command
docstring's opening sentence, and the trailing **Global options** block every subcommand's help
carries (`docs/specs/06-configuration.md` §14). No sub-app, no `dashboard serve` listing: the
action set is empty in this task (`DASHBOARD_ACTIONS: tuple[str, ...] = ()`).

**How to tell pass from fail.** Fail if the help nests a sub-command group, lists `serve` or any
other action token, omits the global-options footnote, or exits non-zero. The recorded
`test_dashboard_is_a_flat_command_whose_default_is_the_tui` and the `SUBCOMMANDS` footnote test
pin the same shape.

**Cost, permission or destructive warning.** none.

#### Scenario S3 — Bare `aidw dashboard` opens the TUI

**Prerequisites.** S0 and S1 (the scratch index exists at `/tmp/ob41-it/state`); a real terminal
— the TUI opens an alternate screen and needs a TTY.

**Command(s) or steps.**

```bash
AIDW_STATE_DIR=/tmp/ob41-it/state uv run --frozen aidw --repo /tmp/ob41-it/alpha dashboard
```

**Expected observable result.** The terminal switches to the alternate screen showing the title
`aidw dashboard`, the sub-title "runs, cost and failures from the derived index", a summary
header (lines `today <UTC date>`, `outcomes: …`, `cost: $0.1834`, `active runs: 0`,
`recent failures: 1` and its row — the expected cost is the sum of the seed's three *today*
costs, $0.1234 + $0.0500 + $0.0100), a filter input whose placeholder reads `filter: repo=…
workflow=… outcome=… model=… day=… sort=… order=…`, an empty status pane, a table with the
columns `created`, `repo`, `run`, `workflow`, `outcome`, `cost`, `models`, the two cost panels
(`by model` with `model-a  cost=$0.3334` and `model-b  cost=$0.0500`; `by day` with the two
seeded days), the detail pane reading "select a run and press enter for its details", and a
footer with the bindings `r Refresh`, `s Sort`, `o Order`, `escape Clear filters`, `q Quit`.
The table holds focus from the moment the screen paints (Z114), so those bindings and the
arrow keys work immediately and one `tab` moves into the filter input.
The table holds **4** rows, newest first; the old alpha run is last; the failed row's outcome
cell reads `failed (stage-error)` (§3.2's precedence: a failed run with a failed stage) and the
`models` cells read `model-a` / `model-b`. Press `q`: the app exits `0`.

**How to tell pass from fail.** Fail if the app exits non-zero, if any of the five regions is
absent, if the footer shows only `esc Clear filters` or typing `q` puts `filter term 'q' is not
key=value …` in the status area instead of quitting (that is the pre-Z114 input-first default),
if the table has other than 4 rows or other than the seven declared columns, if the cost cells
are not the seed's costs (a panel rendering something else is not reading `stats`), or if the
summary's `cost:` line is not the three today-costs. A traceback instead of a screen
is a fail: the open path maps an unusable index to §9's exit-1 message, never to a traceback
behind the alternate screen.

**Cost, permission or destructive warning.** The open path may rebuild the derived index under
the state base — that is the only write, and it never touches a `state.json`. Opening against
this repository's own default state base would likewise rewrite only the derived
`observability.db` there; do not do that unless you intend it.

#### Scenario S4 — Live filtering, sort cycling and clear-filters in memory

**Prerequisites.** S3's app open (or reopen it), S0's seed, the printed `old_day`.

**Command(s) or steps.** Press `tab` once to move focus off the run table into the filter
input (the table holds focus at mount, Z114), then type each filter, clearing it between
terms, in this order:

```
repo=beta
workflow=review
outcome=succeeded
model=model-b
day=<old_day>
model=model-zz
sort=cost order=asc
bogus=1
xyz
```

Then press `s` and `o` with an empty filter, and finally `escape` after typing
`repo=beta`.

**Expected observable result.** `repo=beta` → one row, the beta run. `workflow=review` → one row,
the red run. `outcome=succeeded` → three rows. `model=model-b` → one row, the red run.
`day=<old_day>` → one row, the old run. `model=model-zz` → no rows, and the detail pane reads
"no runs match these filters" (the filter input still shows the term). `sort=cost order=asc` →
four rows with the cheapest first ($0.0100), and `sort=cost` alone (default `desc`) puts the
most expensive first ($0.2000). `bogus=1` → the status pane shows
`unknown filter: bogus (expected repo | workflow | outcome | model | day | sort | order)` and
the table keeps its previous rows. `xyz` → the status pane shows
`filter term 'xyz' is not key=value (expected repo | workflow | outcome | model | day | sort |
order)`. With an empty filter, `s` cycles the sort key `created_at` → `cost` and `o` flips the
direction — the row order changes while the summary header and both cost panels stay
byte-identical. After typing `repo=beta` and pressing `escape`, the table shows all four rows
again and the input is cleared back to its `filter: …` placeholder: the binding drops the
filter set **and** the text that produced it, while keeping the sort (Z114; the
`prevent(Input.Changed)` comment in `aidw/dashboard.py:action_clear_filters` is why).

**How to tell pass from fail.** Fail if any filter leaves a non-matching row, if a filter
*reshapes* the view (the summary header or either panel changes when a filter is typed — they
are fetched once and must not re-query), if an unknown key or a non-`key=value` term silently
empties the table instead of naming the expected set in the status pane, if `s`/`o` change the
header or the panels, or if `escape` leaves the table filtered. Wording above is quoted from
`aidw/dashboard.py:parse_filters`.

**Cost, permission or destructive warning.** none (in-memory re-renders; no query, no write).

#### Scenario S5 — The detail panel is the `runs show` rendering, across repos

**Prerequisites.** S3's app open; S1's index; S0's four run ids. A second terminal for the CLI
comparison.

**Command(s) or steps.** In the app, select a row with the arrow keys and press `enter`. Do this
for (a) an alpha row and (b) the beta row. In the second terminal, render the same runs through
the CLI:

```bash
export AIDW_STATE_DIR=/tmp/ob41-it/state
uv run --frozen aidw --repo /tmp/ob41-it/alpha runs show <alpha-run-id>
uv run --frozen aidw --repo /tmp/ob41-it/beta runs show <beta-run-id>
```

**Expected observable result.** The detail pane shows the same lines the CLI printed for that
run: `run:`, `workflow:`, `status:`, `branch:`, then `  stage stage-1: <status> (implementer,
<model>) …` with its `usage:`/`timing:` lines where the record carries them. For the beta row
the pane names the **beta** run id and renders beta's record even though the command was opened
with `--repo …/alpha` — the detail path is rebuilt from the row's own `repo_slug`
(`<base>/<repo_slug>/runs/<run-id>/state.json`). Both forms go through the same
`aidw/report.py:show_lines`, so a beta row read from alpha's runs root would show
"detail unavailable: no readable state.json at …" — it must not.

**How to tell pass from fail.** Diff the pane's text against the CLI output line for line.
Fail on any wording, ordering or value difference, on a pane that shows the *cwd* repo's record
for the beta row, or on a traceback. A record written before `tool_seconds` existed must read
the same in both surfaces (recovery runs inside the shared renderer); that case cannot be built
from a hand seed — see §4.

**Cost, permission or destructive warning.** none (both surfaces are read-only).

#### Scenario S6 — The refresh key re-runs the open path, and there is no timer

**Prerequisites.** S3's app open; the seeding snippet from S0 available in a second terminal
with the *same* `state_dir_override` base.

**Command(s) or steps.** With the app open on 4 rows, in the second terminal seed one more run
into the same scratch base:

```bash
uv run --frozen python - <<'PY'
import dataclasses
from pathlib import Path

from aidw import state as state_mod
from aidw.paths import TargetRepo, WorkspacePaths

repo = Path("/tmp/ob41-it/alpha")
runs_root = WorkspacePaths.resolve(
    TargetRepo.resolve(repo), state_dir_override=Path("/tmp/ob41-it/state")
).state_root / "runs"
record = state_mod.create_run(runs_root, repo, "implement", label="10-OB4.1-new", branch="10-OB4.1-new")
stage = state_mod.StageRecord(name="stage-1", agent="implementer", model="model-a",
                              status=state_mod.SUCCEEDED, cost_usd=0.0,
                              artifacts={"out": "stages/stage-1.out.md"})
state_mod.save(state_mod.run_dir(runs_root, record.run_id),
               dataclasses.replace(record, status=state_mod.SUCCEEDED, stages=[stage]))
print(record.run_id)
PY
```

Wait ~60 s **without touching the app**, then press `r` in the app.

**Expected observable result.** During the wait the table still shows 4 rows — v1 has no
background timer. After `r` the table shows 5 rows, the new run among them, and the summary
header's `outcomes:`/`active runs:` lines re-render from the re-fetched views. The status pane
stays empty (the resync found nothing damaged and no peer).

**How to tell pass from fail.** Fail if the new row appears before `r` (a timer exists), if it
does not appear after `r` (the refresh does not re-run the open path), or if the panels/header
keep pre-refresh numbers after the table gained the row.

**Cost, permission or destructive warning.** The refresh re-runs the open path, which may
rewrite the derived `observability.db` under the scratch base. The seeding script writes only
under `/tmp/ob41-it`.

#### Scenario S7 — An unknown action is the exit-2 usage error naming no expected token

**Prerequisites.** T1's environment. Both commands are argv-only; neither opens the TUI, so no
TTY or extra is needed, and neither writes the index.

**Command(s) or steps.**

```bash
uv run --frozen aidw dashboard serve; echo "exit=$?"
uv run --frozen aidw dashboard bogus; echo "exit=$?"
```

**Expected observable result.** Each prints **one** stderr line and nothing on stdout:

```
unknown action: serve (expected no action — the bare `aidw dashboard` is the only valid form)
unknown action: bogus (expected no action — the bare `aidw dashboard` is the only valid form)
```

Both exit `2` (`EXIT_USAGE`). No traceback either time.

**How to tell pass from fail.** Fail if `serve` exits 0 or 1, if the message names `serve` — or
any other token — as an expected action (the set is empty in this build; OB5.1 adds `serve`),
if the message is more than one line, if anything reaches stdout, or if a missing-`textual`
message appears instead. The recorded `test_an_unknown_dashboard_action_is_the_exit_two_usage_error`
and `test_an_unknown_action_stays_the_exit_two_usage_error` pin this.

**Cost, permission or destructive warning.** none.

#### Scenario S8 — `aidw runs show` text and `--json` are unchanged through the shared renderer

**Prerequisites.** S0's seed and S1's index; the printed run ids.

**Command(s) or steps.**

```bash
export AIDW_STATE_DIR=/tmp/ob41-it/state
uv run --frozen aidw --repo /tmp/ob41-it/alpha runs list
uv run --frozen aidw --repo /tmp/ob41-it/alpha runs show <alpha-run-id>
uv run --frozen aidw --repo /tmp/ob41-it/alpha runs show <alpha-run-id> --json | python -m json.tool
uv run --frozen aidw --repo /tmp/ob41-it/alpha runs show no-such-run; echo "exit=$?"
```

**Expected observable result.** `runs list` prints one line per alpha run in the form
`<run-id>  <workflow>  <outcome>  <branch>`, wording each outcome exactly as the table does.
`runs show` prints the text block the TUI's detail pane showed in S5 (`run:`, `workflow:`,
`status:`, `branch:`, then the `  stage …` lines with `usage:`/`timing:` where recorded).
`--json` parses to one object whose top-level keys are `run_id`, `workflow`, `outcome`,
`reason`, `branch`, `stages`, `gates`, `gate_outcomes`; each stage object carries `tool_seconds`
and `tool_breakdown` (a record predating them is recovered before either form renders, so text
and JSON agree). The unknown run prints `unknown run: no-such-run` on stderr and exits `2`.

**How to tell pass from fail.** Fail if the text block's wording or line order changed from the
pre-change rendering (the recorded `runs show` tests were re-baselined on the shared renderer,
not rewritten), if `reason` is absent or `""` where it must be `null` for a succeeded run, if
`--json` emits prose or a top-level array, if `--json` and the text disagree on a recovered
`tool_seconds`, or if the unknown run exits 0 or 1.

**Cost, permission or destructive warning.** none (read-only; `--json` writes nothing).

#### Scenario S9 — §9's two notes render in the in-app status area

**Prerequisites.** S0's seed, S1's index, a terminal, and — for the second half — the ability to
hold a file lock and wait ~35 s.

**Command(s) or steps, part A (a skipped damaged run).** Create one damaged run directory and
force the index stale, then open the dashboard:

```bash
mkdir -p /tmp/ob41-it/state/alpha/runs/20261231T000000Z-10-OB4.1-bad-implement
printf 'not json' > /tmp/ob41-it/state/alpha/runs/20261231T000000Z-10-OB4.1-bad-implement/state.json
rm -f /tmp/ob41-it/state/observability.db
AIDW_STATE_DIR=/tmp/ob41-it/state uv run --frozen aidw --repo /tmp/ob41-it/alpha dashboard
```

Part B (a lagging peer). Build the index again, make it stale, hold the sync lock in a second
terminal, then open the dashboard:

```bash
AIDW_STATE_DIR=/tmp/ob41-it/state uv run --frozen aidw --repo /tmp/ob41-it/alpha runs sync
touch /tmp/ob41-it/state/alpha/runs/*/state.json
```

```bash
# second terminal — hold <base>/observability.db.lock for 40 s
uv run --frozen python - <<'PY'
import fcntl, os, time
from pathlib import Path
from aidw import observability

base = Path("/tmp/ob41-it/state")
fd = os.open(observability.db_lock_path(base), os.O_RDWR | os.O_CREAT)
fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
print("holding", observability.db_lock_path(base), flush=True)
time.sleep(40)
PY
```

```bash
AIDW_STATE_DIR=/tmp/ob41-it/state uv run --frozen aidw --repo /tmp/ob41-it/alpha dashboard
```

**Expected observable result.** Part A: the status pane — the full-width area between the filter
input and the table — shows exactly
`note: 1 run(s) could not be read and are left out of the index`, the four valid rows are still
listed, and nothing about the damaged run is printed as a diagnostic before the screen (the
alternate screen would wipe it). Note that Textual's Linux driver writes the screen to fd 2, so
redirecting stderr captures the whole UI — grep it for the note rather than expecting an empty
file.
Part B: the app takes roughly 30 s to open (the lock timeout is `SYNC_LOCK_TIMEOUT_SECONDS =
30.0`), then the status pane shows exactly `note: another sync holds the index lock; showing the
last synced numbers, which may lag it` and the table renders from the existing index.

**How to tell pass from fail.** Fail if either note is missing from the status pane, if it is
worded differently (both strings are constants in `aidw/report.py`, shared with the CLI's stderr
lines), if the damaged run aborts the open instead of being skipped, or if part B exits 1
instead of opening: an unusable cache is the exit-1 case, a *peer holding the lock* is the
read-and-warn case.

**Cost, permission or destructive warning.** Part A deletes only the scratch
`observability.db`; the damaged `state.json` is a scratch fixture. Part B blocks the open for up
to 30 s and holds an exclusive flock on the scratch lock file for 40 s — it holds nothing after
it exits. Neither part touches a real run record.

#### Scenario S10 — A missing `tui` extra is one stderr line and exit 1

**Prerequisites.** An environment where `textual` is **not** installed, with the `aidw` console
script available, and a repository to point `--repo` at (S0's `alpha`).

**Command(s) or steps.** The dev environment cannot reproduce this — the dev dependency group
mirrors `textual`, so the import always succeeds and the recorded test monkeypatches the import
guard instead (`tests/test_dashboard.py::test_a_missing_textual_extra_is_one_stderr_line_and_exit_one`).
Two ways to check, in order of honesty:

1. Confirm the recorded behaviour through the shipped test:
   ```bash
   uv run --frozen pytest tests/test_dashboard.py -k missing_textual -q
   ```
2. Reproduce it end to end in a throwaway environment without the extra:
   ```bash
   uv build --out-dir /tmp/ob41-it/dist
   python -m venv /tmp/ob41-it/no-tui
   /tmp/ob41-it/no-tui/bin/pip install /tmp/ob41-it/dist/aidt-3.0.2-py3-none-any.whl
   AIDW_STATE_DIR=/tmp/ob41-it/state /tmp/ob41-it/no-tui/bin/aidw --repo /tmp/ob41-it/alpha dashboard; echo "exit=$?"
   ```

   **Confirmed** by the hand-run pass (previously marked unconfirmed): `uv build` writes
   `aidt-3.0.2-py3-none-any.whl`, `python -m venv` + `pip install <wheel>` resolves without
   `textual`, and `/tmp/ob41-it/no-tui/bin/aidw … dashboard` prints the one stderr line below at
   exit 1 with no traceback and no screen. `textual`'s absence is worth asserting first
   (`/tmp/ob41-it/no-tui/bin/python -c "import textual"` must raise).

**Expected observable result.** Step 1: one passing test, exit 0 (measured on the hand-run pass).
Step 2: exactly one stderr line and nothing on stdout —

```
the dashboard needs the `tui` extra: install it with `pip install "aidt[tui]"` (or `uv sync --extra tui`)
```

— and exit `1` (`EXIT_STAGE_FAILURE`), with no traceback and no TUI. The message is
`aidw/cli.py:MISSING_TUI_MESSAGE`, verbatim.

**How to tell pass from fail.** Fail if the exit code is `2` (argv misuse is reserved for the
unknown-action refusal), if the message does not name the `tui` extra and an install command,
if more than one stderr line appears, if a traceback appears, or if copying between src and
site-packages changes anything. Exit `1`, one line, no screen is the pass.

**Cost, permission or destructive warning.** Step 2 installs into a scratch virtualenv and
writes `/tmp/ob41-it/dist` and `/tmp/ob41-it/no-tui` — both removed in §3. No credential and no
network beyond the wheel build's own backend (already in the locked dev env).

#### Scenario S11 — An empty state base renders "no runs", not a traceback

**Prerequisites.** T1's environment; a state base that has never been written.

**Command(s) or steps.**

```bash
AIDW_STATE_DIR=/tmp/ob41-it/empty uv run --frozen aidw --repo /tmp/ob41-it/alpha dashboard
```

**Expected observable result.** The app opens on an empty picture: a header whose counts are
`none` and cost `$0.0000`, no table rows, both cost panels reading `by model` / `  none` and
`by day` / `  none`, and the detail pane reading `no runs` — the "no runs match these filters"
text is reserved for a filtered non-empty view, and the two branches were swapped before Z114.
`q` exits `0` (the table holds focus at mount, so no `tab` is needed); the open path creates the
derived index under the empty base.

**How to tell pass from fail.** Fail if the open exits `1` (an absent index must be rebuilt, not
refused — §9's missing-DB bullet), if the detail pane says "no runs match these filters", or if
a traceback appears. The inverse is the S4 check: an index with runs and a filter matching none
must read "no runs match these filters", never "no runs".

**Cost, permission or destructive warning.** Creates `/tmp/ob41-it/empty/observability.db` and
its lock file; delete them in §3.

### 2.3 Browser UI flows

**No scenario.** No changed file, build-results row or task-prompt statement points at a browser
surface. The HTTP view (`aidw dashboard serve`, §6.4, `aidw/dashboard_serve.py`) is OB5.1's task
and an explicit non-goal here — `serve` is exercised only as the exit-2 refusal in S7. Nothing in
this guide opens a browser, a URL or a served endpoint.

### 2.4 External actions (cloud providers)

**No scenario.** No changed file, build-results row or task-prompt statement touches a cloud
provider, a bucket, a role, an ARN, a deployed stack or a paid API. The TUI reads the local
derived index only; the whole change is local filesystem and terminal. Nothing in this guide
spends money or needs cloud credentials.

## 3. Teardown

Run these after the scenarios; all of them are confined to scratch paths.

```bash
# stop any leftover lock-holder and drop the exported base
jobs -l; wait            # the part-B holder from S9 sleeps 40 s; let it exit
unset AIDW_STATE_DIR

# every scratch repository, state base, marker, wheel and clean venv
rm -rf /tmp/ob41-it
```

- **Files created.** `/tmp/ob41-it/{alpha,beta}` (scratch git repos, no commits), `/tmp/ob41-it/state`
  (the four seeded runs and the derived `observability.db` plus `.db.lock`), `/tmp/ob41-it/empty`
  (S11's derived index), `/tmp/ob41-it/dist` and `/tmp/ob41-it/no-tui` (S10), and the
  `mktemp -d` output directory from T1's `uv build` — remove each; deleting `/tmp/ob41-it`
  covers all but the build directory, whose path you recorded.
- **Environment variables.** `AIDW_STATE_DIR` was exported in S1, S5, S8 and S3–S9; unset it so
  later commands resolve this repository's default state base again.
- **The repository's own state.** If you opened the dashboard or ran `runs sync` without
  `AIDW_STATE_DIR`, only the derived `<state base>/observability.db` and its lock file were
  written (they are machine-local and gitignored). Nothing to revert; delete that file if you
  want the next command to rebuild it from scratch.
- **Run records.** No scenario modifies a `state.json` outside `/tmp/ob41-it`; no scenario
  writes a run into this workspace's history.
- **Git.** No branch, commit, worktree, tag or remote was created, so there is nothing to
  revert in git. `uv sync --frozen` populated `.venv/` — the expected dev environment, not
  scratch state.
- **Processes and locks.** S9's holder releases its flock when the script exits; confirm with
  `jobs` that nothing is still sleeping before deleting its lock file with the tree.
- **Cloud resources.** None were created; there is nothing to stop or bill.

## 4. Could not be exercised in this environment

Each item below is either recorded as `unverified` in the build results or genuinely outside a
normal developer environment, with the environment that would cover it.

1. **Lint — recorded `unverified`.** The build results mark the template's `Lint` row
   `unverified` with the reason "no linter, formatter or type-checker is configured
   (`AGENTS.md`, `docs/specs/07-quality.md` §15), so no lint command was invented". This guide
   carries that row as unverified and names no lint command. Covering it would mean first
   choosing and configuring a linter, which is out of scope for this task.
2. **The missing-`tui`-extra path inside the gate environment.** The dev dependency group
   mirrors `textual`, so the import guard never fails in the locked environment; there the proof
   stays the monkeypatched import
   (`test_a_missing_textual_extra_is_one_stderr_line_and_exit_one`). The path itself is exercisable
   end to end — S10 step 2 was marked **unconfirmed** in the first revision and the hand-run pass
   confirmed it in a clean virtualenv built from the wheel, one stderr line at exit 1 — but that
   is a second environment, not the gate's.
3. **The pre-recovery Pi-log detail path (`tool_seconds`/`tool_breakdown` recovery before
   rendering).** Reproducing it needs a `state.json` written before those fields existed *and*
   its real Pi stage log carrying per-call `durationMs`; a hand seed cannot fabricate a Pi log
   honestly. The recorded component tests
   (`test_the_detail_panel_is_byte_identical_to_runs_show`,
   `test_the_detail_panel_recovers_tool_time_before_rendering`) are the evidence. A workspace
   with run history recorded by an older toolkit version would exercise it.
4. **The HTTP view and any browser flow.** Not shipped in this task (OB5.1 owns
   `aidw dashboard serve`, `aidw/dashboard_serve.py`); there is no route, endpoint or page to
   open, and `serve` is deliberately the exit-2 refusal in S7. Exercising it needs OB5.1's
   implementation.
5. **`textual` version compatibility beyond the locked one.** The `tui` extra carries no
   version bound — that is the recorded decision (Z112(c)), not an oversight — and the lock
   resolved `textual` 8.2.8. Every recorded TUI test ran against that one version, and the
   hand-run pass measured the same version's key routing (a focused `Input` swallowing
   `r`/`s`/`o`/`q`, which Z114 answers by focusing the table). Whether the pinned widgets and
   those routing rules behave the same on other `textual` releases needs a version-matrix
   environment, which this repo does not configure and which the build results therefore do not
   claim.
6. **CI.** The build results record local gate runs on tree `36d3924004e3`; no CI run is
   recorded and no pull request exists yet (`build-results.md`, header and "Deviations"). The
   frozen-command CI behaviour can only be observed after the delivery stage pushes and opens
   the PR.
7. **A genuinely concurrent sync from another worktree.** S9's part B simulates a peer by
   holding `observability.db.lock` with `flock`; a real second `aidw` process syncing the same
   state base at the same moment is the production shape of that condition and needs two live
   toolkits sharing one state base. The lock-timeout code path is the same; the race is not
   staged by hand here.
8. **A real workflow run producing the row S6 refreshes.** S6 seeds with the shipped state
   writers instead, because a real run needs Pi and a paid model. A workspace with Pi
   credentials and budget would cover the real-writer path end to end.
9. **The failed-run reason beyond `stage-error`.** The hand seed produces the
   `failed (stage-error)` row; `gate-red`, `provider-error`, `test-failed`, `human-denied` and
   `review-blocked` rows need gates, verdicts or denials recorded by real workflow runs, and
   are covered by the recorded taxonomy/query tests rather than by this guide.
