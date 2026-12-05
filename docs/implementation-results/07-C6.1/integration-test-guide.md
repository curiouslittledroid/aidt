# Integration Test Guide — C6.1: `--resume` and `--from <step-id>` on `aidw run`

**Branch:** `07-C6.1`
**Source of record:** `docs/implementation-results/07-C6.1/build-results.md`
**Task prompt:** `docs/task-prompts/07-C6.1-prompt.md`

## 1. What this guide covers

This is a hand-run procedure for a human to confirm, in their own environment, the change on
branch `07-C6.1`: the chain layer (`aidw run <chain>`) gained its own `--resume` and
`--from <step-id>` (`aidw/cli.py`, `aidw/workflows/chain.py`), the chain record gained the
additive top-level `branch` key plus a newest-record-for-branch lookup (`aidw/state.py`), and
`aidw/state.py` now claims a chain-run directory with a zero-padded suffix so two runs in the
same UTC second get distinct ids (`_claim_chain_directory`, design §17 Z65). It walks three
surfaces: the repository's own verification gates, the `aidw run` CLI (the two new flags,
`--dry-run` composition, the exit-2 refusals, the legacy refusal, the same-second record ids and
the record the run leaves on disk), and — in one flagged scenario — a live workflow step, which
is the only external action this change can reach. It touches no browser UI flow and no
cloud-provider command, because no changed file, build-results row or task-prompt statement
names one.

**Nothing in this guide has been executed by the toolkit.** Every expected result is derived
from the changed source, the changed tests, `docs/chain-contract.md` §8–§10/§12, `design.md`
§17 Z64/Z65, the task prompt and the recorded build results — not observed while writing this.
You run these; the toolkit did not.

## 2. Scenarios

Grouped by surface kind. Section C (browser UI) and the cloud half of section D carry no
scenario by evidence, not by omission.

Set these shell variables first. Everything below writes only inside `$WORK` (the scratch
target repo and `AIDW_STATE_DIR`), so the checked-out `07-C6.1` tree is never modified:

```bash
TOOLKIT=$(git -C /path/to/aidt rev-parse --show-toplevel)   # the aidt checkout on branch 07-C6.1
WORK=$(mktemp -d)
TARGET="$WORK/target"                 # a throwaway "target repo" the chains run against
export AIDW_STATE_DIR="$WORK/state"   # paths.py: STATE_DIR_ENV_VAR; keeps chain records out of the tree
mkdir -p "$AIDW_STATE_DIR" "$TARGET/aidw"

git -C "$TARGET" init -q
git -C "$TARGET" -c user.name=guide -c user.email=guide@example.invalid \
  commit -q --allow-empty -m init

cat > "$TARGET/aidw/config.yaml" <<'YAML'
schema_version: 2
chains:
  deliver:
    inputs:
      phase:
        type: string
      task:
        type: string
      note:
        type: string
        default: baseline
    steps:
      - id: author
        script:
          run: ["sh", "-c", "test -f approved || { : > approved; exit 1; }"]
          cwd: control_worktree
      - id: check
        script:
          run: ["true"]
          cwd: control_worktree
      - id: fix
        script:
          run: ["true"]
          cwd: control_worktree
  artifacts:
    inputs:
      phase:
        type: string
      task:
        type: string
    steps:
      - id: produce
        script:
          run: ["sh", "-c", "printf ready > out.txt"]
          cwd: control_worktree
          artifacts:
            ready: out.txt
      - id: consume
        script:
          run: ["sh", "-c", "exit 1"]
          cwd: control_worktree
        requires:
          - token: produce.output.ready
  plain:
    steps:
      - id: only
        script:
          run: ["true"]
          cwd: control_worktree
YAML

# Reset between independent scenarios: drops only the scratch run state and marker files.
reset_scratch() {
  rm -rf "$AIDW_STATE_DIR"
  rm -f "$TARGET/approved" "$TARGET/out.txt"
}

# One line per chain record: dir name, chain, recorded branch, step statuses (contract §8 keys).
records() {
  python3 - "$AIDW_STATE_DIR" <<'PY'
import glob, json, os, sys
for path in sorted(glob.glob(os.path.join(sys.argv[1], "*", "chains", "*", "chain.json"))):
    data = json.load(open(path, encoding="utf-8"))
    print(os.path.basename(os.path.dirname(path)), data["chain"], data["branch"],
          [row["status"] for row in data["steps"]])
PY
}

cd "$TOOLKIT"
```

`--repo "$TARGET"` is the app-level target selector (`aidw --repo <path> <command> ...`); it
must come **before** the subcommand. `--set k=v` is the only input channel. A chain-run id is
`<utc-stamp>-<chain>-chain` (second resolution); when two runs mint the same stamp, the second
claims `<base>-002` (and further suffixes after that) instead of sharing the directory
(`_claim_chain_directory`, design §17 Z65), so the commands below need no delay between
invocations.

### A. Repo tooling — the branch's gates and its own test suite

#### S1 — the branch's verification gates

1. **Prerequisites.** The `07-C6.1` checkout, `uv` on `PATH`, and network access for the frozen
   sync if the environment is not already synced. No model, no credentials, no cloud account.
2. **Command(s) or steps.** Exactly the repo's gates from the root `AGENTS.md`:
   ```bash
   cd "$TOOLKIT"
   uv sync --frozen
   uv run --frozen pytest
   uv run --frozen aidw doctor
   uv run --frozen aidw agents validate --strict
   uv run --frozen aidw prompts check
   git diff --check
   ```
3. **Expected observable result.** The build results record, for tree `28bb4c8fb60f`:
   `uv sync --frozen` → `Checked 19 packages …`; `pytest` → `3306 passed in 77.25s (0:01:17)`
   (a **reused** gate recorded for this same tree by the `test` stage, not re-run by the
   recording stage); `doctor` → `26 checks: 0 failed, 2 warning(s)`; `agents validate
   --strict` → `12 agent config(s): 0 error(s), 0 warning(s)`; `prompts check` → `resolved repo
   prompts: 0 error(s), 0 warning(s)`; `git diff --check` → no output. `uv build --out-dir
   $(mktemp -d)` is also recorded as passing (`aidt-1.7.0` sdist and wheel) if you want to
   repeat it. Your own counts and warning set are machine-specific.
4. **How to tell pass from fail.** Pass: every command exits 0, pytest's summary shows no
   failure or error, and `git diff --check` prints nothing. Fail: any non-zero exit, any pytest
   failure/error, a `doctor` FAIL row, or an agent/prompt validation error. A `doctor` WARN
   unrelated to this change (your own Pi/`gh`/MCP state) is not this scenario's failure.
5. **Cost, permission or destructive warning.** None beyond disk and CPU time; the suite spawns
   hundreds of temporary git repositories. Do not edit `pyproject.toml` or `uv.lock` to make it
   pass — a stale lock is a build failure by design.

#### S2 — the task's own behaviour suites and the design-doc pins

1. **Prerequisites.** S1 step 1 (synced environment). No credentials, no model.
2. **Command(s) or steps.**
   ```bash
   cd "$TOOLKIT"
   uv run --frozen pytest -v tests/test_chain_resume.py
   uv run --frozen pytest -v tests/test_chain_state.py tests/test_cli.py tests/test_design_doc.py
   uv run --frozen pytest -v \
     tests/test_chain_resume.py::test_from_alone_preserves_the_previous_record_when_ids_share_a_second \
     tests/test_chain_resume.py::test_the_cli_end_to_end_fail_resume_and_from_pair \
     "tests/test_chain_state.py::test_a_second_chain_run_in_the_same_second_gets_its_own_record"
   ```
3. **Expected observable result.** The build results record, for tree `28bb4c8fb60f`, gate
   `smoke` (`tests/test_chain_resume.py` + `tests/test_chain_state.py` + `tests/test_cli.py`) as
   `226 passed in 12.51s`, gate `traceability-evidence` on the same three suites as `226 passed`,
   the same-second collision test as `1 passed in 0.36s` (closed by Z65), the CLI end-to-end
   pair as `1 passed in 0.26s`, and `tests/test_design_doc.py` as `68 passed`. The drift checks
   (`test_design_doc.py` + `test_workflow_stages_doc.py` + `test_target_repo_config_doc.py`) are
   recorded as `130 passed`. Per-file counts were not recorded separately, so no per-module
   total is an expectation.
4. **How to tell pass from fail.** Pass: no `FAILED`/`ERROR`, and each selection collects a
   non-zero number of tests (a green run that collects nothing is not a pass). Fail: any
   failure or error, or an empty collection for one of the three named tests. The
   `test_design_doc.py` pins that matter here are `never forwarded into a workflow` and §14's
   usage line; a failure there means the contract text and the implementation disagree.
5. **Cost, permission or destructive warning.** None. The suite's temporary repos live under
   the pytest tmp tree; check the toolkit's `runs/` tree afterwards for stray `*-pytest-*`
   directories left by a killed run and remove only those.

### B. Custom CLI — the chain layer's `--resume` / `--from <step-id>`

#### S3 — the chains load, `--help`/`--list` advertise the surface, and `--dry-run` composes with it

1. **Prerequisites.** The setup block above (scratch target with `deliver`, `artifacts`,
   `plain`), `$AIDW_STATE_DIR` exported, and `cd "$TOOLKIT"`.
2. **Command(s) or steps.**
   ```bash
   uv run --frozen aidw run --help; echo "exit=$?"
   uv run --frozen aidw --repo "$TARGET" run --list; echo "exit=$?"

   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1 --dry-run; echo "exit=$?"

   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1 --resume --dry-run; echo "exit=$?"

   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1 --from nope --dry-run; echo "exit=$?"

   records; find "$AIDW_STATE_DIR" -name chain.json
   ```
   `--help`, `--dry-run`, `--list`, `--resume`, `--from` and `--set` are all confirmed options
   of `aidw run` in `aidw/cli.py` on this branch; `--from` is validated before the dry-run
   branch, so an unknown step id is refused without printing a plan.
3. **Expected observable result.** `--help` exits 0 and its option list includes `--resume` and
   `--from` with the chain-layer wording (a step id, never a stage name). `--list` prints
   `deliver`, then its three declared inputs (`phase  string  required`, `task  string
   required`, `note  string  optional`), then `artifacts` and `plain` (which prints
   `(no inputs)`), exit 0. Each dry run prints one
   `chain:  plan  <step>  script  run: <argv>  cwd: <path>  env: <pairs>` line per step and
   exits 0 — **including** `--resume --dry-run`, which adopts nothing and prints the fresh
   plan. The `--from nope --dry-run` invocation prints
   `chain \`deliver\`: \`--from nope\` names no step of this chain (steps: [author:script,
   check:script, fix:script]); nothing was run` on stderr and exits 2, with no plan lines.
   `records` prints nothing and `find` lists no `chain.json`: no dry run wrote a record
   (contract §11).
4. **How to tell pass from fail.** Pass: `--help` and `--list` exit 0 naming the flags/chains;
   the first two dry runs exit 0 with one plan line per step and no `resume  ` adoption line;
   the third exits 2 with the unknown-step message and **no** plan line; the record listing
   stays empty. Fail: any dry run that writes a `chain.json`, a `--resume --dry-run` that
   prints an adoption line or exits non-zero, or a `--from` that prints a plan for a step the
   chain does not have.
5. **Cost, permission or destructive warning.** None: no model, no subprocess of the steps
   (`--dry-run` spawns nothing), no record written. The scratch repo is disposable.

#### S4 — fail, `--resume` re-runs only the failed step and appends, a second `--resume` is a no-op

1. **Prerequisites.** S3's setup; run `reset_scratch` first so the state directory starts empty.
2. **Command(s) or steps.**
   ```bash
   reset_scratch
   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1; echo "exit=$?"
   records

   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1 --resume; echo "exit=$?"
   records
   python3 - "$AIDW_STATE_DIR" <<'PY'
import glob, json, os, sys
paths = sorted(glob.glob(os.path.join(sys.argv[1], "*", "chains", "*", "chain.json")))
data = json.load(open(paths[0], encoding="utf-8"))
print(data["chain_run_id"], data["branch"])
for row in data["steps"]:
    print(row["id"], row["status"], [attempt["status"] for attempt in row["attempts"]])
PY

   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1 --resume; echo "exit=$?"
   records
   ```
   The first run fails because `author` creates `approved` and exits 1; the resume finds
   `approved` already present and succeeds. Every option above is a confirmed `aidw run`
   option; the `python3` block is only a JSON reader for the record, not a toolkit command.
3. **Expected observable result.** Run 1 exits 1 with
   `chain:  author  (script)  failed (exit 1)`; the record is
   `[failed, planned, planned]` with `branch: "07-C6.1"` (derived from the two reserved inputs
   through `repo.branch_pattern`, not the worktree's branch). The first resume exits 0 and
   prints, in order: `chain:  resume  <chain_run_id>  (the newest chain record for chain
   \`deliver\` on branch \`07-C6.1\`)`, then `chain:  author  (script)  succeeded`,
   `chain:  check  (script)  succeeded`, `chain:  fix  (script)  succeeded` — `author` is
   **re-dispatched** (it failed), not skipped. The printed id, the record directory and the
   record's own `chain_run_id` are the **same** id as run 1 (one directory for both
   invocations); the record ends `[succeeded, succeeded, succeeded]`, and `author`'s attempts
   are `[failed, succeeded]`. The second resume exits 0, prints only the adoption line
   (record unchanged, still `[succeeded, succeeded, succeeded]`) and dispatches nothing.
4. **How to tell pass from fail.** Pass: run 1 exits 1; there is exactly one `chain.json` after
   both resumes; the resumed record's `chain_run_id` equals run 1's; `author`'s attempts list
   keeps the failed attempt beside the new one; the second resume prints no step lines. Fail: a
   new record directory appearing on `--resume`; an `author` row whose attempts lost the failed
   attempt; a resume that skips `author` (it is `failed`, so only `succeeded` may be skipped and
   it is not); or a second resume that dispatches anything.
5. **Cost, permission or destructive warning.** None — every step is a local `script` step; no
   model, no network. It writes only under `$AIDW_STATE_DIR` and the marker file
   `$TARGET/approved`; `reset_scratch` removes both.

#### S5 — `--from <step-id>` alone starts a new record; an unknown id refuses at exit 2

1. **Prerequisites.** S3's setup. The commands below re-create the prior failing record
   themselves, because this scenario needs an earlier record left untouched.
2. **Command(s) or steps.**
   ```bash
   reset_scratch
   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1; echo "exit=$?"      # author fails, exit 1

   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1 --from check; echo "exit=$?"
   records

   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1 --from nope; echo "exit=$?"
   records
   ```
3. **Expected observable result.** The `--from check` run exits 0 with a **new** chain run id
   (so `records` shows two records: the first `[failed, planned, planned]`, the newest
   `[planned, succeeded, succeeded]`); its `author` row stays `planned`, because `--from` alone
   never adopts the old record. The `--from nope` run exits 2 with
   `chain \`deliver\`: \`--from nope\` names no step of this chain (steps: [author:script,
   check:script, fix:script]); nothing was run`, and `records` is unchanged (still two).
4. **How to tell pass from fail.** Pass: two record directories with different ids; the newest
   has `author` `planned` and `check`/`fix` `succeeded`; the first record is untouched; the
   unknown-id refusal adds no record and dispatches no step (no `chain:  ` step lines). Fail: a
   `--from check` that continues the old run id, an `author` row that ran, a single record
   where two are expected, or any new record after the refused invocation.
5. **Cost, permission or destructive warning.** None; local `script` steps only. Two
   record-creating invocations inside one UTC second now get distinct ids (next scenario); no
   delay is needed.

#### S6 — two runs in the same UTC second each get their own record (Z65)

1. **Prerequisites.** S3's setup; `reset_scratch`. Nothing else — the two invocations must
   follow one another immediately to have a chance of sharing a second.
2. **Command(s) or steps.**
   ```bash
   reset_scratch
   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1 --from check; echo "exit=$?"
   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1 --from fix; echo "exit=$?"
   records
   ```
   `--from` alone mints a record each time, and `_claim_chain_directory` (design §17 Z65)
   claims `<stamp>-deliver-chain`, then `<stamp>-deliver-chain-002` when the stamp is already
   taken. Both flags are confirmed `aidw run` options; the record directory names are the
   observable.
3. **Expected observable result.** Both invocations exit 0 and `records` prints **two** records
   with different directory names. If they share a UTC stamp, the second ends in `-002` (for
   example `20261205T120000Z-deliver-chain` and `20261205T120000Z-deliver-chain-002`); if they
   land in different seconds, the stamps differ instead. Either way both records load and the
   step statuses differ (`[planned, succeeded, succeeded]` for `--from check`,
   `[planned, planned, succeeded]` for `--from fix`).
4. **How to tell pass from fail.** Pass: exactly **two** record directories, both loadable, with
   distinct ids. Fail: a single record (the pre-Z65 overwrite — the second run publishing over
   the first), a partial or unreadable record, or an id whose suffix sorts before the id it
   extends (for example `-2` ahead of `-002`'s ordering). If the two ids carry different stamps,
   you have **not** exercised the collision path — repeat the two commands immediately; if your
   machine cannot produce the collision, rely on the recorded
   `tests/test_chain_state.py::test_a_second_chain_run_in_the_same_second_gets_its_own_record`
   and `tests/test_chain_resume.py::test_from_alone_preserves_the_previous_record_when_ids_share_a_second`
   rows instead, and say so.
5. **Cost, permission or destructive warning.** None; local `script` steps only. The suffix is
   created only on collision, so ordinary runs keep the plain id.

#### S7 — fail-closed refusals: no record, changed inputs, drifted plan, `null` branch

1. **Prerequisites.** S3's setup; `reset_scratch` between sub-cases as indicated. A chain run
   must exist for the mismatch sub-cases (recreate with one `deliver` run).
2. **Command(s) or steps.**
   ```bash
   # (a) no record at all for this chain+branch
   reset_scratch
   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1 --resume; echo "exit=$?"
   records

   # (b) changed inputs: create a record, then resume with a different `note`
   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1; echo "exit=$?"
   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1 --set note=changed --resume; echo "exit=$?"

   # (c) drifted step plan: add a step to the config, then resume unchanged
   python3 - "$TARGET/aidw/config.yaml" <<'PY'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
text = text.replace(
    "      - id: fix\n",
    "      - id: extra\n        script:\n          run: [\"true\"]\n          cwd: control_worktree\n      - id: fix\n",
    1,
)
open(path, "w", encoding="utf-8").write(text)
PY
   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1 --resume; echo "exit=$?"
   records

   # restore the three-step plan so the later scenarios see the original chain
   python3 - "$TARGET/aidw/config.yaml" <<'PY'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
text = text.replace(
    '      - id: extra\n        script:\n          run: ["true"]\n          cwd: control_worktree\n',
    "",
    1,
)
open(path, "w", encoding="utf-8").write(text)
PY

   # (d) a null-branch record never adopts, even for a null-branch invocation
   reset_scratch
   git -C "$TARGET" checkout -q --detach
   uv run --frozen aidw --repo "$TARGET" run plain; echo "exit=$?"
   uv run --frozen aidw --repo "$TARGET" run plain --resume; echo "exit=$?"
   records
   git -C "$TARGET" checkout -q -
   ```
   All flags are confirmed `aidw run` / git options. The `python3` blocks only edit the scratch
   YAML and read records; they are not toolkit commands.
3. **Expected observable result.**
   - (a) exit 2, `chain \`deliver\`: no chain record to resume on branch \`07-C6.1\` — …;
     nothing was run`, `records` empty.
   - (b) exit 2, `chain \`deliver\`: cannot resume \`<id>\` — its recorded inputs … differ
     from this invocation's …; nothing was run`.
   - (c) exit 2, `chain \`deliver\`: cannot resume \`<id>\` — its recorded step plan
     [author:script, check:script, fix:script] differs from the chain's [author:script,
     check:script, extra:script, fix:script]; nothing was run`.
   - (d) `plain` on a detached HEAD exits 0 and records `branch: null`; its `--resume` exits 2
     with `… no chain record to resume on branch none (\`null\` never adopts, §9) — …`.
   Every refusal leaves the record count unchanged.
4. **How to tell pass from fail.** Pass: each refusal is exit **2**, names the cause from the
   list above, and leaves `records` exactly as it was; no traceback appears. Fail: exit 1/4, a
   Python traceback (`ChainFieldError`) instead of the exit-2 message, a refusal that still
   writes a record, or a `null`-branch resume that adopts.
5. **Cost, permission or destructive warning.** None; local `script` steps only, and the config
   edit and detached checkout are confined to `$TARGET`. Both are reversed above and in
   teardown.

#### S8 — resume selection is branch-scoped, and recorded artifacts are seeded

1. **Prerequisites.** S3's setup; `reset_scratch`. Run S8a in a **single** state directory (do
   not reset between its runs).
2. **Command(s) or steps.**
   ```bash
   # (a) two branches, two records: resume must adopt this branch's newest only
   reset_scratch
   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1; echo "exit=$?"      # author fails (creates marker), exit 1
   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.2; echo "exit=$?"      # author sees the marker, exit 0
   records
   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.1 --resume; echo "exit=$?"
   records
   uv run --frozen aidw --repo "$TARGET" run deliver \
     --set phase=07 --set task=C6.2 --resume; echo "exit=$?"

   # (b) a resumed chain seeds a skipped script step's recorded artifact
   reset_scratch
   uv run --frozen aidw --repo "$TARGET" run artifacts \
     --set phase=07 --set task=C6.1; echo "exit=$?"      # produce ok, consume exit 1
   records
   uv run --frozen aidw --repo "$TARGET" run artifacts \
     --set phase=07 --set task=C6.1 --resume; echo "exit=$?"   # still exit 1, never exit 4
   records
   rm -f "$TARGET/out.txt"
   uv run --frozen aidw --repo "$TARGET" run artifacts \
     --set phase=07 --set task=C6.1 --resume; echo "exit=$?"   # exit 4: recorded path gone
   records
   ```
3. **Expected observable result.**
   - (a) Two records exist, one with `branch: "07-C6.1"` (`[failed, planned, planned]`) and one
     with `branch: "07-C6.2"` (`[succeeded, succeeded, succeeded]`). The `C6.1` resume prints
     the adoption line naming **the C6.1 record's id** and exits 0 (the marker now exists);
     the `C6.2` resume prints the adoption line naming **the C6.2 record's id**, prints no
     step lines, and exits 0. Both resumes leave exactly two records.
   - (b) Run 1 exits 1 (record `[succeeded, failed]`, with `produce` carrying an `artifacts`
     map and `consume` attempts `[failed]`). The second resume exits **1** — `produce` is
     skipped (`chain:  produce  (script)  skipped (already \`succeeded\`)`) and `consume`
     re-runs and exits 1 again, attempts now `[failed, failed]`; it must **not** exit 4.
     After deleting `out.txt`, the third resume exits **4** with
     `chain \`artifacts\` step \`consume\`: cannot resolve \`produce.output.ready\` — artifact
     \`ready\` of step \`produce\` does not exist at \`<path>\`; nothing was run`, and `consume`
     still has two attempts (nothing was dispatched).
4. **How to tell pass from fail.** Pass: each resume's adoption line names the record whose
   recorded `branch` matches the invocation's `phase`/`task`, not the other branch's;
   (b)'s second resume is exit 1 with two `consume` attempts and no exit-4 token error; its
   third resume is exit 4 naming the vanished recorded path and appends no attempt. Fail: a
   `C6.1` invocation adopting the `C6.2` record (or the reverse); a `null`-branch record being
   adopted; an exit-4 token error before the artifact is deleted (that is the seeding bug this
   task fixes); or a third resume that re-runs `consume`.
5. **Cost, permission or destructive warning.** None; local `script` steps only. (a) relies on
   the two branches sharing one control worktree, so the `approved` marker written by the first
   run is what makes the second succeed — that is intended, and `reset_scratch` removes it.

#### S9 — a legacy chain refuses both flags at exit 2

1. **Prerequisites.** S3's setup. A legacy chain needs no configured `chains:` entry; the
   refusal sits before the legacy dispatch.
2. **Command(s) or steps.**
   ```bash
   reset_scratch
   uv run --frozen aidw --repo "$TARGET" run task-to-pr --resume; echo "exit=$?"
   uv run --frozen aidw --repo "$TARGET" run task-to-pr --from check; echo "exit=$?"
   records
   ```
   `task-to-pr` is one of `LEGACY_CHAINS` in `aidw/cli.py`; the refusal is the `legacy_resume`
   `MESSAGES` row and runs before the legacy argument check or any dispatch.
3. **Expected observable result.** Both invocations exit 2 with one message of the form
   `chain \`task-to-pr\` is one of the legacy chains and has no chain record, so it takes no
   --resume: a chain \`--resume\` adopts a chain record and a chain \`--from\` names a step id
   (§9); nothing was run` (the flag list names whichever flags you passed). `records` prints
   nothing and no workflow runs.
4. **How to tell pass from fail.** Pass: exit 2, the one legacy message, no record, and no
   prompt/implementation lines. Fail: any dispatch, a traceback, exit 0, or a message about a
   missing positional argument (`task-to-pr requires <phase> <epic> <task>`) — that would mean
   the refusal did not seat before the legacy check.
5. **Cost, permission or destructive warning.** None: nothing is dispatched and no model is
   invoked. Do **not** run the legacy chain without the flags in this scratch repo to "see what
   it does" — that dispatches real workflows.

### C. Browser UI flows

No scenario. No changed file, build-results row or task-prompt statement names a route, page or
rendered screen; this change is a CLI surface plus a JSON record on disk.

### D. External actions (cloud-provider commands, live model runs)

#### S10 — a live, model-backed workflow step inside a resumed chain (recorded `unverified`)

1. **Prerequisites.** Not confirmable from this tree without a real environment: a Pi model
   provider configured and authenticated for the target repo, available credit, whatever the
   chosen workflow's own preflight requires (the task worktree for the derived branch, and
   GitHub access for a PR-reading workflow), and a target repo those workflows can operate on.
   The scratch target in this guide satisfies none of them, and the build results record the
   live, Pi-backed end-to-end pair as **unverified** with that reason.
2. **Command(s) or steps.** Add one more entry inside the existing `chains:` mapping of the
   scratch config (not a second top-level `chains:` key), using the real-workflow step shape the
   branch's tests declare (`tests/test_chain_resume.py`, `CHAINS_CONFIG`):
   ```yaml
     live:
       inputs:
         phase:
           type: string
         task:
           type: string
       steps:
         - id: impl
           workflow: implement
         - id: check
           workflow: review
   ```
   Then, in an environment that meets step 1, `cd "$TOOLKIT"` and run
   `aidw --repo <a real target repo> run live --set phase=<p> --set task=<t>` and, after a
   failure, the same command with `--resume`. **Unconfirmed** beyond this: the exact
   preconditions each workflow enforces before it dispatches, the flags those workflows need,
   and the output/exit codes they produce here. The chain-layer flags themselves are confirmed
   (`aidw run` options and `run_chain` keywords on this branch); the workflow internals are not
   exercised by this guide and are not recorded in the build results.
3. **Expected observable result.** If it dispatches, the chain prints its own
   `chain:  resume  …` / `chain:  <step>  (<workflow>)  succeeded` lines and the workflow prints
   its own stage lines; a resume re-runs the first non-`succeeded` step as a **fresh** workflow
   run (the chain flags are never forwarded into the workflow). The build results record **no**
   live output for this path, so no such output is an expectation here.
4. **How to tell pass from fail.** The chain-layer check is the same as S4: adoption line names
   the record for the derived branch, the resumed record keeps its run id and appends, and only
   `succeeded` rows are skipped. Whether the workflow itself behaves correctly is outside this
   task and outside the recorded evidence — do not report a pass for the workflow from this
   scenario; the build results keep the live pair `unverified`.
5. **Cost, permission or destructive warning.** **This scenario spends money** (model tokens)
   and needs provider and possibly GitHub credentials, and it writes run state under the state
   root plus whatever the workflow writes in the target repo. Never point it at a working tree
   you care about. The recorded `tests/test_chain_resume.py::test_the_cli_end_to_end_fail_resume_and_from_pair`
   uses fakes and proves the chain layer only; it does not license a claim about a live run.

No cloud-provider command, bucket, role or ARN appears in any changed file, build-results row
or task-prompt statement, so none is offered here.

## 3. Teardown

- Reset the scratch target and remove the throwaway tree (scratch repo, markers, chain records,
  copied config):
  ```bash
  cd "$TOOLKIT"
  unset AIDW_STATE_DIR        # or restore its previous value
  rm -rf "$WORK"              # target repo, state dir, all records and markers
  ```
- If you left S7's detached checkout in place, return the scratch target to a branch before
  deleting it: `git -C "$TARGET" checkout -q -` (the tree is removed anyway by `rm -rf "$WORK"`).
- If you ran S1/S2 against the toolkit and it has a `runs/` tree, check it for stray
  `*-pytest-*` directories left by a killed suite and remove only those
  (`find "$TOOLKIT/runs" -maxdepth 1 -name '*-pytest-*' 2>/dev/null`); the fixtures normally
  clean up after themselves.
- Unset any other variable you exported for these steps (`--repo` was used everywhere, so no
  `AIDW_REPO` needs unsetting unless you set it).
- Confirm the real checkout is untouched: `git -C "$TOOLKIT" status --short` shows nothing you
  did not already have, and no scenario above wrote into `$TOOLKIT` — every write was inside
  `$WORK` or `$AIDW_STATE_DIR`.

## 4. Could not be exercised in this environment

- **`lint` gate — `unverified`.** This repository configures no linter, formatter or
  type-checker, so there is no lint command to run. The build results record this row as
  `unverified` with that reason. This guide cannot turn it into a pass; the closest honest
  check is `git diff --check`, which the build results record as passing.
- **A live, Pi-backed `aidw run <chain>` end-to-end pair — `unverified`.** The build results
  record this row as unverified because no Pi model invocation is permitted in this repo's tests
  and none was made. The CLI end-to-end pair is proved only with the Pi-invoking module faked
  (`tests/test_chain_resume.py::test_the_cli_end_to_end_fail_resume_and_from_pair`). Exercising
  it for real needs a provider-authenticated machine with credit (and, for a PR-reading
  workflow, GitHub access); S10 is a checklist for that environment, not a covered scenario.
- **A real same-second collision guarantee from the hand commands.** S6 only exercises Z65 when
  two invocations actually land in one UTC second; a slow shell may not reproduce it. The
  recorded collision rows (`tests/test_chain_state.py::test_a_second_chain_run_in_the_same_second_gets_its_own_record`
  and `tests/test_chain_resume.py::test_from_alone_preserves_the_previous_record_when_ids_share_a_second`)
  are the deterministic evidence; S6 must say so rather than claim the path was exercised when
  the stamps differed.
- **Per-file pytest counts.** The build results record gate totals (`226 passed` for the three
  task suites, `68 passed` for `test_design_doc.py`, `130 passed` for the drift checks) and the
  full suite (`3306 passed`), not per-file counts, so no per-module total is a recorded
  expectation.
- **An earlier recording pass on tree `2e87f186ec9a` was red.** It recorded `1 failed, 3304
  passed` on the same-second collision test. The build results state that gap was closed by
  design §17 Z65 between the two passes, that the test now passes, and that the earlier failing
  number is not carried into any row. Do not treat it as an expectation for this tree.
- **`doctor` totals and warnings.** `26 checks: 0 failed, 2 warning(s)` is the build machine's
  state; the two warnings are pre-existing and not enumerated in the recorded summary. Your
  environment's Pi/`gh`/MCP state will change the counts.
- **A deployed stack, production account or browser** is irrelevant to this change: it is a CLI
  surface plus a local JSON record, with no deployable artefact, service endpoint or page. No
  scenario above touches one.
