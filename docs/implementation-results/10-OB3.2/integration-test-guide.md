# Integration Test Guide — 10-OB3.2

Hand-run procedure for `aidw runs failures`, `aidw runs sync`, and the `--json` forms of
`aidw runs list` / `aidw runs show`, on branch `10-OB3.2`.

Companion documents in this directory: `build-results.md` (the recorded evidence this guide
cites) and `10-OB3.2-prompt.md` (the task prompt that fixes the acceptance criteria).

## 1. What this guide covers

This procedure exercises the CLI surface change of task 10-OB3.2: two new flat `runs`
actions (`failures`, `sync`), machine-readable `--json` output on the existing `list` and
`show` actions, the new pure text renderer `aidw/report.py:failures_lines`, and the lazy
sync that now runs before `failures`/`list`/`show`. It also walks the two one-line status
repairs in `docs/specs/07-quality.md` and `docs/specs/run-observability.md` and the
repository's own configured verification gates. It is a **hand-run procedure**: every command
below is quoted from the changed files, the build results or the task prompt, and the two rows
the build results mark `unverified` (build, lint) stay unverified here and are called out
where they belong.

**Hand-run on branch `10-OB3.2`.** The procedure was executed end to end and three scenarios
needed correcting as a result: C5 never exported `AIDW_STATE_DIR` into its lock script and
never made the resync due before the lock-held view, C9 inherited C8's damaged run directory,
and C10 described a renamed index column as permanently unhealable — which was true of the
code as shipped and is not after §17 **Z111** (recorded with that fix: the drift is now a
recognised whole-file rebuild trigger, so the guide's own recovery advice, `runs sync`, is
true as written). The scenarios' expected results below are the post-Z111 ones. The two rows
the build results mark `unverified` (build, lint) were not run here either. The scenarios are
grouped by surface kind: repository tooling and documents, then custom CLI commands. This change touches **no browser UI and no external/cloud surface**, so those two
groups carry no scenarios and are stated as empty in §2.3/§2.4.

Every `aidw` command below assumes the repository root as the working directory and the
`uv run --frozen` form `AGENTS.md` fixes for this repo:

```bash
cd /Users/phil/software-projects/aidt-workspace/10-OB3.2
```

## 2. Scenarios

### 2.1 Repository tooling and documents

#### Scenario T1 — The repository's configured verification gates

**Prerequisites.** This worktree checked out at `10-OB3.2` with `uv` on `PATH`; Pi installed
for the `doctor` and `agents validate` checks (CI installs it before these commands); no
network beyond what `uv sync` needs for the frozen lockfile.

**Command(s) or steps.** Run exactly these, in order (`AGENTS.md`, "Gates — run exactly
these, and only these"), plus the whitespace check the build results also record:

```bash
uv sync --frozen
uv run --frozen pytest
uv run aidw doctor
uv run aidw agents validate --strict
uv run aidw prompts check
git diff --check
```

**Expected observable result.** `uv sync` exits 0. `pytest` exits 0 with the whole suite
passing — the build results record `3711 passed` on tree `4a61f069765a`. `aidw doctor`
exits 0 and reports `26 checks: 0 failed` plus its warnings (the build results record
`2 warning(s)` — a dirty working tree and a missing `.mcp.json`; a clean tree removes the
first). `aidw agents validate --strict` reports `12 agent config(s): 0 error(s), 0
warning(s)`. `aidw prompts check` reports `resolved repo prompts: 0 error(s), 0 warning(s)`.
`git diff --check` prints nothing; the two documentation files changed by this task are
already tracked, so an uncommitted tree is expected and is not a failure.

**How to tell pass from fail.** Any non-zero exit, a `failed` pytest summary line, a
`doctor` line containing `failed` with a non-zero count, or any `error(s)` count above 0 in
the agents/prompts lines is a fail. A `doctor` warning is not a fail on its own; a *new*
failed check is. Separately: this repository configures **no build step and no linter**
(`AGENTS.md`; `docs/specs/07-quality.md` §15), so do not run one — the build results mark
those two template rows `unverified` for exactly that reason, and the same rows stay
unverified here.

**Cost, permission or destructive warning.** No spend beyond local compute; `pytest` spawns
many temporary git repositories and takes roughly 70 seconds on the recorded machine. It
writes only under the pytest temp tree and never to this repository's state directory.

#### Scenario T2 — The two repaired status lines

**Prerequisites.** None beyond the worktree.

**Command(s) or steps.** Read the two edited lines:

```bash
git diff -- docs/specs/07-quality.md docs/specs/run-observability.md
```

Or read them in place:

```bash
rg -n "Run observability \(presentation layer\)" docs/specs/07-quality.md
sed -n '1,8p' docs/specs/run-observability.md
```

**Expected observable result.** Two one-line changes, nothing else in either file: the
§16 table cell in `docs/specs/07-quality.md` reads "Run observability (presentation layer) |
In progress — taxonomy, derived index and CLI views implemented (Phase 10 OB1–OB3); TUI and
HTTP views pending", and the `docs/specs/run-observability.md` status header reads "…the
taxonomy (§3), the derived index (§4–§5, §8–§9) and the CLI surfaces (§6.2) shipped in Phase
10 OB1–OB3; the TUI/HTTP views are pending." The `git diff` for these two files shows one
changed line each.

**How to tell pass from fail.** Fail if either sentence still says the CLI surfaces are
pending, if either file shows more than the one changed line, or if the wording claims the
TUI or HTTP views shipped (they are the explicit non-goals of this task).

**Cost, permission or destructive warning.** none.

### 2.2 Custom CLI commands

All commands below run against a scratch state directory under `/tmp/ob32-it`, never against
this repository's own `.aidw/state`, so no real run history is touched.

#### Scenario C0 — Seed a scratch state tree with the shipped writers

**Prerequisites.** `git` on `PATH`; a spare directory `/tmp/ob32-it`; this repository's
environment synced (`uv sync --frozen`). This scenario seeds *recorded* runs directly through
the shipped `aidw.state` writers, the same ones `tests/test_cli.py::_seed_run` /
`_seed_view_tree` use. It exists because a real failing run can only be produced by running a
workflow against a real Pi model (see §4).

**Command(s) or steps.**

```bash
mkdir -p /tmp/ob32-it
git init -q /tmp/ob32-it/alpha
```

Then, from the repository root, seed four records in `/tmp/ob32-it/state` and one clean
record in `/tmp/ob32-it/clean`:

```bash
uv run --frozen python - <<'PY'
import dataclasses
from pathlib import Path

from aidw import state as state_mod
from aidw.paths import TargetRepo, WorkspacePaths

repo = Path("/tmp/ob32-it/alpha")

red_gate = state_mod.GateOutcome(
    key="suite",
    command=["uv", "run", "--frozen", "pytest"],
    tree="tree-it",
    status=state_mod.GATE_FAILED,
    stage="record",
    at="2026-12-10T09:30:00Z",
    exit_code=1,
)


def seed(base: str, label: str, workflow: str, status: str, gates=()) -> None:
    state_root = WorkspacePaths.resolve(
        TargetRepo.resolve(repo), state_dir_override=Path(base)
    ).state_root
    runs_root = state_root / "runs"
    record = state_mod.create_run(runs_root, repo, workflow, label=label, branch=label)
    record = dataclasses.replace(record, status=status, gate_outcomes=list(gates))
    state_mod.save(state_mod.run_dir(runs_root, record.run_id), record)
    print(base, record.run_id)


mixed = "/tmp/ob32-it/state"
seed(mixed, "10-OB3.2-clean", "implement", state_mod.SUCCEEDED)
seed(mixed, "10-OB3.2-gate-red", "review", state_mod.FAILED, [red_gate])
seed(mixed, "10-OB3.2-aborted", "fix", state_mod.ABORTED)
seed(mixed, "10-OB3.2-running", "implement", state_mod.RUNNING)
seed("/tmp/ob32-it/clean", "10-OB3.2-only", "implement", state_mod.SUCCEEDED)
PY
```

Record the four printed run ids: the `gate-red` and `aborted` ids are used by later
scenarios, and the `running` id by C5.

**Expected observable result.** Five printed lines of `<base> <run-id>`, and
`/tmp/ob32-it/state/alpha/runs/<run-id>/state.json` existing for each of the four mixed
records (plus `.../observability.db` only once a command below runs). The repo slug is
`alpha` (the workspace-root basename, `aidw/paths.py:_repo_slug`, because the scratch repo
has no `origin` remote).

**How to tell pass from fail.** Fail if the script raises (typically a missing `/tmp/ob32-it`
parent or a non-git `alpha`), if fewer than five run ids print, or if
`/tmp/ob32-it/state/alpha/runs` contains no `*/state.json`. Confirm each file parses as JSON
(`python -m json.tool <file>`).

**Cost, permission or destructive warning.** Writes only under `/tmp/ob32-it`; it creates no
git commit, branch or worktree. Do not point `AIDW_STATE_DIR` at this repository's own state
directory.

#### Scenario C1 — `failures` on an empty root and on an all-succeeded root

**Prerequisites.** The `/tmp/ob32-it/alpha` repo from C0; `/tmp/ob32-it/clean` seeded. The
empty case uses a state base that has never been written.

**Command(s) or steps.**

```bash
AIDW_STATE_DIR=/tmp/ob32-it/empty uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures
AIDW_STATE_DIR=/tmp/ob32-it/empty uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures --json
AIDW_STATE_DIR=/tmp/ob32-it/clean uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures
AIDW_STATE_DIR=/tmp/ob32-it/clean uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures --json
```

**Expected observable result.** In order: the literal line `no runs` (exit 0); the object
`{"groups": []}` (exit 0); the literal line `no failures` (exit 0); again
`{"groups": []}` (exit 0). No stderr in any of the four.

**How to tell pass from fail.** Fail if the empty root prints `no failures` or the
succeeded-only root prints `no runs` — the two are keyed differently on purpose (`no runs`
comes from `observability.run_count(conn) == 0`, `no failures` from an empty filtered view).
Fail if either `--json` invocation prints prose instead of a JSON object, or prints `null` /
`[]` at the top level.

**Cost, permission or destructive warning.** none (read-only commands; the only write is the
derived `observability.db` under each scratch state base).

#### Scenario C2 — `failures` groups reason-carrying runs and names the failing gate

**Prerequisites.** The mixed tree from C0, including the printed `gate-red` and `aborted` run
ids.

**Command(s) or steps.**

```bash
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures
```

**Expected observable result.** Three reason groups, ascending by reason (`aborted`,
`gate-red`, `interrupted` — the seeded `running` record has no live lock at this point, so it
classifies as interrupted), each headed `<reason>: <count>`, each row indented and in the
form `<repo_slug>  <run_id>  <workflow>  <outcome> (<reason>)`, with `gate suite` appended
to the `gate-red` row because that run's failing `GateOutcome` is indexed:

```
aborted: 1
  alpha  <aborted-run-id>  fix  aborted (aborted)
gate-red: 1
  alpha  <gate-red-run-id>  review  failed (gate-red)  gate suite
interrupted: 1
  alpha  <running-run-id>  implement  interrupted (interrupted)
```

The succeeded `10-OB3.2-clean` run must not appear. Exit status 0, empty stderr.

**How to tell pass from fail.** Fail if the succeeded run appears in any group, if the
`gate-red` row omits `gate suite`, if a group header's count disagrees with the number of
rows under it, or if the groups are not in ascending reason order.

**Cost, permission or destructive warning.** none.

#### Scenario C3 — `failures` row filters: `--reason`, `--since`, `--until`, and the shared `--repo` refusal

**Prerequisites.** The mixed tree from C0 and the four run ids it printed.

**Command(s) or steps.**

```bash
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures --reason gate-red
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures --reason preflight-refused
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures --reason gate_red
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures --since "$(date -u +%F)" --until "$(date -u +%F)"
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures --since 2026-13-40
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures --repo alpha
```

**Expected observable result.** In order: only the `gate-red: 1` group with its one row
(exit 0); the literal `no failures` (exit 0 — `preflight-refused` is in the closed
vocabulary but no writer records it); exit 2 with stderr exactly
`invalid --reason: gate_red (expected aborted | author-blocked | gate-red | human-denied |
interrupted | no-output | preflight-refused | provider-error | review-blocked | stage-error |
test-failed | unknown)` on one line and empty stdout; the same three groups as C2 when both
bounds are today, because all seeded records were created today and both bounds are
inclusive (exit 0); exit 2 with stderr `since must be an ISO-8601 UTC calendar date
(YYYY-MM-DD)` and no traceback; exit 2 with the misplaced-global `--repo` message
(`corrected_placement_message`, the wording `runs` already prints for every non-`stats`
action) and empty stdout.

**How to tell pass from fail.** Fail if an unknown reason exits 0 or prints an empty view
instead of the usage error naming the whole sorted vocabulary, if `preflight-refused` errors
out instead of matching nothing, if a malformed date produces a traceback, or if
`failures --repo alpha` is accepted as a slug filter (that spelling belongs to `stats`
only). To check the `--until` inclusivity boundary specifically, seed a run whose
`created_at` is two days ago (adjust `created_at` in the C0 snippet with
`dataclasses.replace(record, created_at=...)`) and confirm a `--until` equal to that day
still returns it.

**Cost, permission or destructive warning.** none.

#### Scenario C4 — `failures --json` is the filtered view

**Prerequisites.** The mixed tree from C0.

**Command(s) or steps.**

```bash
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures --json
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures --reason gate-red --json
```

**Expected observable result.** Two single-line JSON objects with a top-level `groups` array.
Each group has `reason`, `count` and `runs`; each run has `repo_slug`, `run_id`, `workflow`,
`outcome`, `reason`, `created_at` and `detail`; `detail` is an object with `source`, `name`,
`status` for the `gate-red` row and `null` for the aborted/interrupted rows. The second
invocation is strictly smaller: `groups` holds only `gate-red`, and its single `detail` reads
`{"source": "gate", "name": "suite", "status": "failed"}`.

**How to tell pass from fail.** Fail if `--reason` leaves other groups in the JSON (the
filter must select rows, unlike `stats`'s presentation selectors), if either output is not
one parseable JSON object, or if `detail` is missing or rendered as a string.

**Cost, permission or destructive warning.** none.

#### Scenario C5 — A live `running` run is never a failure (AC-4)

**Prerequisites.** The mixed tree from C0 and the printed `running` run id. This scenario
temporarily holds the run lock via `aidw.lock.acquire`, exactly as
`tests/test_cli.py::test_runs_summary_lists_a_live_run_as_active_never_as_a_failure` does.

**Command(s) or steps.**

```bash
export AIDW_STATE_DIR=/tmp/ob32-it/state
# Make the lazy sync due *before* the lock is taken: the index already classifies this run
# as `interrupted` from C2, and the mtime rule would otherwise skip the re-probe that sees
# the live lock.
touch /tmp/ob32-it/state/alpha/runs/*/state.json

uv run --frozen python - <<'PY'
import subprocess
from pathlib import Path

from aidw import lock
from aidw.paths import TargetRepo, WorkspacePaths

repo = Path("/tmp/ob32-it/alpha")
state_root = WorkspacePaths.resolve(TargetRepo.resolve(repo)).state_root
with lock.acquire(state_root, repo):
    subprocess.run(
        ["uv", "run", "--frozen", "aidw", "--repo", str(repo), "runs", "failures"],
        cwd="/Users/phil/software-projects/aidt-workspace/10-OB3.2",
        check=False,
    )
PY
touch /tmp/ob32-it/state/alpha/runs/*/state.json
uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures
```

`AIDW_STATE_DIR` must be **exported**, not prefixed onto the `python` line alone: the heredoc
resolves the state root itself, and an inline assignment reaches the interpreter's environment
only for that one command — the `subprocess.run` inside it would inherit nothing and read the
repository's default state root instead (printing `no runs`).

**Expected observable result.** While the lock is held, the seeded `running` record is active
and therefore absent: the output has the `aborted` and `gate-red` groups only, and no
`running` or `interrupted` group. After the lock is released, the run's `state.json` mtime is
bumped past the stored sync stamp (the second `touch`), the next command resyncs, and the same
run now appears under `interrupted: 1` as `interrupted (interrupted)`.

**How to tell pass from fail.** Fail if the lock-held run lists as `running` inside
`failures`, if it appears under any reason while the lock is held, or if it never appears as
`interrupted` after the lock is released and the `touch`. (A missing *first* appearance is the
pre-`touch` trap: `meta.last_sync_at` is newer than every `state.json`, so the lazy sync skips
the run and the index keeps C2's `interrupted` row — an earlier scenario, not a lock, decided
it. A missing *second* appearance usually means the `touch` did not land: re-check the run's
`state.json` mtime against the index's `meta.last_sync_at`.)

**Cost, permission or destructive warning.** The lock-held subprocess blocks until it
finishes; it takes the exclusive non-blocking run lock, so a concurrent real run of the same
repo would be refused while it is held. It holds no lock once the script exits.

#### Scenario C6 — `list --json` row shape and the two null rules

**Prerequisites.** The mixed tree from C0; the empty tree base used by C1.

**Command(s) or steps.**

```bash
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs list
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs list --json
AIDW_STATE_DIR=/tmp/ob32-it/empty uv run --frozen aidw --repo /tmp/ob32-it/alpha runs list --json
```

**Expected observable result.** The text form is unchanged (one line per run:
`<run_id>  <workflow>  <outcome>  <branch>`), and the JSON form is one object
`{"runs": [...]}` whose rows have exactly the five keys `run_id`, `workflow`, `outcome`,
`reason`, `branch`, in the same order as the text lines. `reason` is `null` for the
succeeded run and a string (`aborted`, `gate-red`, `interrupted`) for the others. Every
seeded run has a branch label, so to see the `branch: null` rule you must `dataclasses.replace`
a seeded record's `git` to `{}` and re-save it — the text form then prints `-` for that run.
The empty base prints `{"runs": []}` (exit 0), never the `no runs` line.

**How to tell pass from fail.** Fail if any row has extra or missing keys, if the row order
differs from the text order, if `reason` is `""`/absent instead of `null` for a succeeded
run, if a `-` branch is serialized as the string `"-"`, or if the empty root outputs prose.

**Cost, permission or destructive warning.** none (the lazy sync writes only the scratch
index).

#### Scenario C7 — `show --json` mirrors the text

**Prerequisites.** The mixed tree from C0 and the printed `gate-red` run id.

**Command(s) or steps.**

```bash
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs show <gate-red-run-id>
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs show <gate-red-run-id> --json
```

**Expected observable result.** The text form prints `run:`, `workflow:`, `status:   failed
(gate-red)` and `branch:` lines (no `exit` anywhere), and the JSON form is one object with
the keys `run_id`, `workflow`, `outcome`, `reason`, `branch`, `stages`, `gates`,
`gate_outcomes` in that order. Top-level values agree with the text: `outcome` `failed`,
`reason` `gate-red`, `branch` the seeded label. `stages` is `[]` for this record; `gates` is
`[]`; `gate_outcomes` holds the seeded outcome with `key` `suite`, `status` `failed`,
`exit_code` `1` — the field the text form omits, carried in JSON. Reading the command must
not modify `state.json`:

```bash
shasum -a 256 /tmp/ob32-it/state/alpha/runs/<gate-red-run-id>/state.json
# run both `show` forms again, then repeat the shasum: the digest must be unchanged
```

**How to tell pass from fail.** Fail if any of the eight top-level keys is missing, if
`gate_outcomes` is rendered as `verification.describe` lines instead of objects, if
`exit_code` is absent, or if `state.json`'s digest changes across the two read-only forms.

**Cost, permission or destructive warning.** none.

#### Scenario C8 — `sync` reports its counts, its refusals and its one failure

**Prerequisites.** The mixed tree from C0 (fresh index), and — for the damaged-run step — a
directory under the scratch state base you are willing to fill with invalid JSON.

**Command(s) or steps.**

```bash
# 1. First sync of a never-indexed tree.
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs sync

# 2. Nothing changed: the mtime rule skips every run.
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs sync

# 3. `--full` rescans regardless of mtime.
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs sync --full

# 4. `--json` is refused.
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs sync --json

# 5. One damaged run: exit stays 0, the count rides on stderr.
mkdir -p /tmp/ob32-it/state/alpha/runs/20261130T000000Z-10-OB3.2-damaged-implement
printf '{not json' > /tmp/ob32-it/state/alpha/runs/20261130T000000Z-10-OB3.2-damaged-implement/state.json
AIDW_STATE_DIR=/tmp/ob32-it/state uv run --frozen aidw --repo /tmp/ob32-it/alpha runs sync
```

**Expected observable result.** One stdout line each for steps 1–3 and 5, in the form
`synced=<n> skipped=<n> unreadable=<n> removed_runs=<n> removed_repos=<n>`. On a tree an
earlier scenario already indexed, step 1 reports `synced=0 skipped=4`; on a state base that
has never been indexed it reports `synced=4 skipped=0`. Step 2 then reports `synced=0
skipped=4`; step 3 reports `synced=4 skipped=0` (the forced rescan); step 5 keeps that
`synced`/`skipped` shape with `unreadable=1` and stderr `note: 1 run(s) could not be read and
are left out of the index`, exit 0. Step 4 exits 2 with stderr `` `runs sync` is text-only; it
reports its counts on one line `` and empty stdout.

**How to tell pass from fail.** Fail if step 5 exits non-zero or prints the note on stdout,
if step 4 exits 0, if any counts line has a different shape or extra lines, or if `--full`
returns `synced=0` on an unchanged tree. The step-1 `synced`/`skipped` split depends on
whether an earlier scenario already built the index — only the line *shape* and the `--full`
result are fixed checks. A peer-held lock (exit 1) is not covered by these steps — see §4.

**Cost, permission or destructive warning.** Rewrites `/tmp/ob32-it/state/observability.db`
only; a damaged `state.json` is read and skipped, never repaired or deleted, and the derived
index is delete-safe. Do not create the damaged directory inside a real state root.

#### Scenario C9 — Lazy sync: deleting the index reproduces identical output (AC-5)

**Prerequisites.** The mixed tree from C0 with an index built by any earlier scenario, and
C8's damaged run directory removed (the first step below).

**Command(s) or steps.**

```bash
export AIDW_STATE_DIR=/tmp/ob32-it/state
# C8 left a deliberately unreadable run directory behind. Remove it first: `show` on it is
# exit 1 by design, and a rebuild that must read it prints C8's unreadable note on stderr —
# neither belongs in a reproduction check.
rm -rf /tmp/ob32-it/state/alpha/runs/20261130T000000Z-10-OB3.2-damaged-implement
RUN=$(ls /tmp/ob32-it/state/alpha/runs | head -1)

# 1. Capture the three surfaces and the state.json digests.
uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures   > /tmp/ob32-it/before-failures.txt 2>&1
uv run --frozen aidw --repo /tmp/ob32-it/alpha runs list       > /tmp/ob32-it/before-list.txt 2>&1
uv run --frozen aidw --repo /tmp/ob32-it/alpha runs show "$RUN" > /tmp/ob32-it/before-show.txt 2>&1
shasum -a 256 /tmp/ob32-it/state/alpha/runs/*/state.json > /tmp/ob32-it/before-digests.txt

# 2. Delete the derived index (and its WAL siblings), never state.json.
rm -f /tmp/ob32-it/state/observability.db /tmp/ob32-it/state/observability.db-wal /tmp/ob32-it/state/observability.db-shm

# 3. Re-run the same three commands: the lazy sync rebuilds the index first.
uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures   > /tmp/ob32-it/after-failures.txt 2>&1
uv run --frozen aidw --repo /tmp/ob32-it/alpha runs list       > /tmp/ob32-it/after-list.txt 2>&1
uv run --frozen aidw --repo /tmp/ob32-it/alpha runs show "$RUN" > /tmp/ob32-it/after-show.txt 2>&1
shasum -a 256 /tmp/ob32-it/state/alpha/runs/*/state.json > /tmp/ob32-it/after-digests.txt

diff /tmp/ob32-it/before-failures.txt /tmp/ob32-it/after-failures.txt
diff /tmp/ob32-it/before-list.txt     /tmp/ob32-it/after-list.txt
diff /tmp/ob32-it/before-show.txt     /tmp/ob32-it/after-show.txt
diff /tmp/ob32-it/before-digests.txt  /tmp/ob32-it/after-digests.txt
```

**Expected observable result.** All three `diff`s print nothing (identical stdout and
stderr, byte for byte), the fourth `diff` prints nothing either (no `state.json` was
rewritten), the index file exists again, and every command exited 0.

**How to tell pass from fail.** Fail if any `diff` reports a difference, if a command exits
non-zero after the deletion, or if a `state.json` digest moved. `diff` producing no output is
the only pass.

**Cost, permission or destructive warning.** Deletes and rebuilds only the derived index under
`/tmp/ob32-it/state`; `state.json` is never deleted or rewritten. This is destructive only if
you point `AIDW_STATE_DIR` somewhere you care about — don't.

#### Scenario C10 — An unusable index never fails `list`/`show` (AC-6)

Since §17 **Z111** (this guide's own hand run found the hole it closes), a renamed column in
the derived index is a *recognised* rebuild trigger rather than an unhealable state, so the
scenario has two halves: the views keep rendering `state.json` regardless (AC-6), and the
drifted cache is **repaired** by the lazy sync — while a peer holding the sync lock, which is
the one case the repair cannot run in, still gets §9's refusal.

**Prerequisites.** The mixed tree from C0 with a built index, plus a way to damage that index.
The steps use the `sqlite3` CLI, **confirmed present** on the recorded machine (3.54.0); the
Python form below performs the identical `ALTER TABLE` for a machine without it.

**Command(s) or steps.**

```bash
export AIDW_STATE_DIR=/tmp/ob32-it/state

# Damage the derived cache: rename a column, so the file's tables and its
# meta.schema_version both stay current and only the column set is wrong.
sqlite3 /tmp/ob32-it/state/observability.db \
  'ALTER TABLE runs RENAME COLUMN cost_usd TO cost_usd_moved;'
touch /tmp/ob32-it/state/alpha/runs/*/state.json

uv run --frozen aidw --repo /tmp/ob32-it/alpha runs list
uv run --frozen aidw --repo /tmp/ob32-it/alpha runs show "$(ls /tmp/ob32-it/state/alpha/runs | head -1)"
uv run --frozen aidw --repo /tmp/ob32-it/alpha runs failures
sqlite3 /tmp/ob32-it/state/observability.db 'PRAGMA table_info(runs);' | cut -d'|' -f2 | tr '\n' ' '
```

If `sqlite3` is unavailable, the same damage from Python:

```bash
uv run --frozen python - <<'PY'
import sqlite3
conn = sqlite3.connect("/tmp/ob32-it/state/observability.db")
conn.execute("ALTER TABLE runs RENAME COLUMN cost_usd TO cost_usd_moved")
conn.commit()
conn.close()
PY
```

**Expected observable result.** All three commands print their normal text and exit 0, with
nothing on stderr. `list` and `show` print it because their source is `state.json`, never the
index (AC-6); `failures` prints it because its lazy sync **heals** the drifted cache — the
column set is checked on open against the DDL's own column source, the whole file is replaced
and rebuilt, and the second read answers with the numbers of the pre-damage view. The last
line proves the repair: the `runs` column list again carries `cost_usd` and no
`cost_usd_moved`.

The refusal §9 still owes is the case where the repair cannot run — a peer holding the sync
lock. That half is checked against the primitive the CLI uses, in-process, so it needs no
30 s `SYNC_LOCK_TIMEOUT_SECONDS` wait:

```bash
export AIDW_STATE_DIR=/tmp/ob32-it/state
sqlite3 /tmp/ob32-it/state/observability.db \
  'ALTER TABLE runs RENAME COLUMN cost_usd TO cost_usd_moved;'
uv run --frozen python - <<'PY'
import fcntl
import os
from pathlib import Path

from aidw import observability as obs

base = Path("/tmp/ob32-it/state")
fd = os.open(obs.db_lock_path(base), os.O_RDWR | os.O_CREAT)
try:
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    # With the lock unavailable a plain read is the whole answer, and it is the same one
    # `aidw runs failures` gives — the CLI merely waits out SYNC_LOCK_TIMEOUT_SECONDS first
    # and then takes exactly this path.
    try:
        obs.open_db_readonly(base)
    except obs.IndexUnavailable as error:
        print("refused:", error)
    else:
        print("FAIL: the drifted cache was accepted for reading")
finally:
    fcntl.flock(fd, fcntl.LOCK_UN)
    os.close(fd)
PY
```

It must print one line naming the file and the drift — `refused: cannot read
<…>/observability.db: index table 'runs' missing column(s): cost_usd; unexpected column(s):
cost_usd_moved` on the recorded machine; the exact path spelling follows whatever the state
root resolved to (`/tmp` or `/private/tmp`). The CLI's own peer-lock path is pinned by
`tests/test_cli.py::test_a_view_refuses_a_drifted_cache_while_a_peer_holds_the_sync_lock`,
which shortens the timeout instead of waiting it out.

**How to tell pass from fail.** Fail if `list`/`show` exit non-zero or emit a `Traceback`, if
any of the three exits 1 while the lock is free (the cache is derived and rebuildable, so a
refusal there is the hole Z111 closes), if the `runs` column list still shows
`cost_usd_moved`, or if the lock-held read accepts the drifted cache. Recovery needs no
manual step after Z111: `runs sync` rebuilds the file (it did not before), and so does any
view once no peer holds the lock. `rm /tmp/ob32-it/state/observability.db*` remains safe and
equally correct.

**Cost, permission or destructive warning.** Renames a column in the **derived** index only;
`state.json` is untouched and `rm /tmp/ob32-it/state/observability.db*` rebuilds the index from
it. Never run the `ALTER TABLE` against a state root you did not create for this test.

### 2.3 Browser UI flows

None. This change adds no route, screen, TUI screen or HTML surface — the task's explicit
non-goals are the `aidw dashboard` TUI (OB4.1) and `dashboard serve` (OB5.1), and no changed
file contains one. There is no browser scenario to run.

### 2.4 External actions (cloud providers and other out-of-process systems)

None. No changed file calls a cloud provider, deploys anything, publishes a PR, or reads a
remote credential. The only external processes involved are local `git`, `sqlite3` and
`pytest` (C8/C10 and T1). There is no AWS/cloud scenario to run, and therefore no spend or
cloud credential is required by this guide.

## 3. Teardown

Everything the scenarios create lives under `/tmp/ob32-it`; nothing is written inside this
repository, its own state root, or any branch.

```bash
# 1. Remove the scratch state trees, seeded runs, damaged run and captured outputs.
rm -rf /tmp/ob32-it

# 2. Drop the state-base override the C9/C10 steps exported.
unset AIDW_STATE_DIR
```

Confirm the repository is back where the guide found it: `git status --short` still shows only
the pre-existing modifications and the untracked `docs/implementation-results/10-OB3.2/`
files, with no new `runs/` or `.aidw/` directory. If you ran the C5 lock script, it released
the lock on exit; verify no stray lock file remains with
`ls /tmp/ob32-it/state/alpha/locks 2>/dev/null` (the directory disappears with step 1). No branch,
worktree, commit, deployment or environment variable created by this guide survives teardown.

## 4. Could not be exercised in this environment

- **A real end-to-end failing run.** Producing a genuinely recorded `failed`/`blocked`/
  `aborted`/`interrupted` run requires running a workflow (`aidw prompt`/`implement`/…)
  against a real Pi model, which is paid and credential-dependent — and this repo's rules
  forbid a test from invoking a real Pi model (`AGENTS.md`, "Tests"). Scenario C0 therefore
  seeds records through the shipped `aidw.state` writers, the same seam
  `tests/test_cli.py` uses, and C1–C8 consume them; the workflow→`state.json`→index path
  itself is exercised only by real runs and by the automated suite recorded in the build
  results. Environment that would
  exercise it: a developer box with Pi installed and model credentials, spending real tokens.
- **The peer-held sync lock (`sync` exit 1).** It needs a second process to hold
  `<state base>/observability.db.lock` for the whole 30 s `SYNC_LOCK_TIMEOUT_SECONDS`
  (`aidw/observability.py`), which is a concurrency test rather than a hand step. The build
  results record it as covered by
  `test_runs_sync_exits_one_when_a_peer_holds_the_lock`; a hand run would need a lock-holding
  helper script (the `fcntl.flock` form in `tests/test_cli.py`) and a ~30 s wait, so the exact
  message (`\`runs sync\` could not take the index lock: another sync held <lock path> for more
  than <n>s`) is not re-verified by this guide.
- **`show --json` post-recovery on a pre-recovery record.** C7 uses a freshly seeded record,
  which already carries `tool_seconds`/`tool_breakdown` as `null`. Seeing the recovery itself
  needs a run recorded before those fields existed plus its Pi stage log
  (`stages/<name>.jsonl` with per-call `durationMs`), the shape
  `test_runs_show_json_serialises_the_post_recovery_stage_fields` fabricates. Environment that
  would exercise it: any machine holding an old run directory from before those fields shipped.
- **The damaged-cache step of C10 without a `sqlite3` client.** The binary was confirmed
  present when this guide was hand-run (`/usr/bin/sqlite3`, 3.54.0), so the CLI form is the
  recorded path; the Python fallback in C10 stays for machines that lack it.
- **The CLI's own peer-held *sync*-lock refusal for a drifted cache.** C10 checks the same
  refusal through `observability.open_db_readonly`, in-process, because the command form
  must first wait out the 30 s `SYNC_LOCK_TIMEOUT_SECONDS`; the command-level behaviour is
  pinned by `tests/test_cli.py::test_a_view_refuses_a_drifted_cache_while_a_peer_holds_the_sync_lock`
  (which bounds the timeout with `monkeypatch`).
- **CI itself.** `.github/workflows/ci.yml` (Pi install, `uv sync --frozen`, pytest, doctor)
  runs only on GitHub Actions; the build results cite local gate runs, not a CI run. A local
  shell cannot reproduce the runner image. Environment that would exercise it: the PR run on
  GitHub.
- **The template's `build` and `lint` rows** stay **unverified**, exactly as the build results
  record them: this repository configures no build step (`AGENTS.md`; CI builds nothing) and
  no linter, formatter or type-checker (`AGENTS.md`; `docs/specs/07-quality.md` §15). No
  command was invented for either row, and this guide does not invent one.
- **`summary --json` and the TUI/HTTP views** are absent by design (task non-goals: Z107(h),
  OB4.1, OB5.1). There is nothing to exercise, and treating their absence as a failure would
  be wrong.
