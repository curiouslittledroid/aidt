# Integration Test Guide — 07-C4.1: the chain record artifact

**Branch:** `07-C4.1`
**Companion document:** `docs/implementation-results/07-C4.1/build-results.md`
**Nature of this document:** a hand-run procedure. Nothing in it has been executed by the
writing stage; every "recorded" outcome below is quoted from the build results, not observed
here.

## 1. What this guide covers

This procedure exercises the chain-record half of `aidw/state.py` on branch `07-C4.1`: the
`ChainRecord`/`ChainStepRow`/`ChainStepAttempt`/`ChainStepPlan` dataclasses, `create_chain_run`,
`planned_chain_run`, `save_chain`, `load_chain`, the per-step-type normalisation of the
declared workflow name, the colocated `chain.json.lock` writer mutex and the shared fsync +
`os.replace` publish. It is a hand-run procedure: the toolkit has not executed any of it. It
walks two surface kinds — this repository's own verification gates (install, the task-scoped
suite, the full suite, `aidw doctor`, `aidw agents validate --strict`, `aidw prompts check`,
whitespace and tree containment), and the new library API. The API has **no CLI command**:
`aidw run` is not wired to the record, since C4.2 (the engine) is an explicit non-goal that the
build results' Non-Goals section repeats, so the API is exercised from a Python process against
a throwaway chains root outside the repository. No browser UI surface and no cloud-provider
surface is touched by this change.

Two orientation notes before starting:

- The results directory used throughout is this repo's configured
  `paths.implementation_results_dir`; the guide refers to it that way rather than hardcoding a
  directory.
- `uv run python` is **not** named by the build results, the task prompt or the changed files.
  It is uv's documented way to run the project's interpreter and is the only practical harness
  for a library with no CLI surface, so the scenarios that use it are marked **unconfirmed**
  as a repo command in their own step. `uv run --frozen pytest`,
  `uv run --frozen aidw doctor`, `uv run --frozen aidw agents validate --strict`,
  `uv run --frozen aidw prompts check`, `uv sync --frozen` and `git diff --check` are the
  commands the build results record, and they are quoted verbatim.

---

## 2. Scenarios

### Group A — Repository tooling (this repo's own gates)

#### A1. Install the locked environment and run the task-scoped chain-record suite

1. **Prerequisites** — a checkout of branch `07-C4.1`; `uv` installed; network access for the
   first sync (the lockfile is `uv.lock`); no credentials needed.
2. **Command(s) or steps**
   ```bash
   uv sync --frozen
   uv run --frozen pytest tests/test_chain_state.py
   ```
3. **Expected observable result** — the build results record `uv sync --frozen` as
   `Checked 19 packages in 0.46ms` (gate `sync`, tree `86123a0b0a04`). The task-scoped suite is
   recorded as a **pass**, but note how: the build results' task-specific gate row states that
   `tests/test_chain_state.py`'s tests "are included in the full-suite run above (`3027
   passed`), including the per-step-type workflow-name normalisation case". No separate
   task-scoped invocation is recorded, so a dedicated run of this command yields its own
   result — it is not a replayed recorded observation. Expect every test in the file to pass,
   including
   `test_non_workflow_rows_have_no_declared_workflow_name_even_if_descriptor_has_one`.
4. **How to tell pass from fail** — pass is exit status 0 with no `failed` in the summary line.
   The file's tests are recorded as passing inside the full suite, so a failure here is either a
   tree that changed after recording or a failure the full-suite run did not surface; record it
   as a new observation rather than as this guide's expected result. The sync's pass is
   `Checked 19 packages` and exit status 0.
5. **Cost, permission or destructive warning** — none. `uv sync --frozen` will not mutate
   `uv.lock`; it fails rather than re-locking.

#### A2. Full suite

1. **Prerequisites** — A1 completed (same environment); `addopts` in `pyproject.toml` runs the
   suite in parallel (`-n auto`), so the recorded 48.96s came from a multi-core machine.
2. **Command(s) or steps**
   ```bash
   uv run --frozen pytest
   ```
3. **Expected observable result** — recorded: `3027 passed in 48.96s` (gate `suite`, tree
   `86123a0b0a04`). The build results note that this row was reused from stage
   `update-traceability` for the same tree and scope; a run now is a fresh observation of the
   current tree.
4. **How to tell pass from fail** — pass is exit status 0 and `3027 passed`, with no `failed`
   and no `error`. A different total, or any failure, is a change from the recorded result and
   should be reported as such — do not treat it as the expected outcome.
5. **Cost, permission or destructive warning** — none. The suite spawns many temporary git
   repositories under the system temp directory and cleans them up; it does not touch the
   repository's `runs/` tree (guarded by `tests/conftest.py`).

#### A3. `aidw doctor`

1. **Prerequisites** — A1 completed; run from the repository root so the toolkit is resolved
   from this checkout.
2. **Command(s) or steps**
   ```bash
   uv run --frozen aidw doctor
   ```
3. **Expected observable result** — recorded: `26 checks: 0 failed, 2 warning(s)` (gate
   `doctor`). This task adds no doctor line (C3.4 added the `chains` line; this task's gate
   impact is "none").
4. **How to tell pass from fail** — pass is exit status 0 with `0 failed`; a non-zero exit or
   any `FAIL` line is a failure. The two warnings are the recorded baseline — a third warning
   is a change, not a pass.
5. **Cost, permission or destructive warning** — none; doctor is read-only.

#### A4. Agent configuration validation

1. **Prerequisites** — A1 completed.
2. **Command(s) or steps**
   ```bash
   uv run --frozen aidw agents validate --strict
   ```
3. **Expected observable result** — recorded: `11 agent config(s): 0 error(s), 0
   warning(s)` (gate `agents`).
4. **How to tell pass from fail** — exit status 0 and the two zero counts. Any error, or any
   warning under `--strict`, is a failure; a different total than 11 means the agent-config
   set changed since recording.
5. **Cost, permission or destructive warning** — none.

#### A5. Prompt inventory check

1. **Prerequisites** — A1 completed.
2. **Command(s) or steps**
   ```bash
   uv run --frozen aidw prompts check
   ```
3. **Expected observable result** — recorded: `resolved repo prompts: 0 error(s), 0
   warning(s)` (gate `prompts`).
4. **How to tell pass from fail** — exit status 0 and both counts zero. This task creates
   `docs/task-prompts/07-C4.1-prompt.md` and no prompt under `prompts/`, so the resolved count
   is not expected to move.
5. **Cost, permission or destructive warning** — none.

#### A6. Whitespace and tree containment

1. **Prerequisites** — the branch checked out with the implementation and the result documents
   under `paths.implementation_results_dir` present.
2. **Command(s) or steps**
   ```bash
   git diff --check
   git status --porcelain
   ```
3. **Expected observable result** — recorded: `git diff --check` prints nothing and exits 0.
   The build results' `git status --porcelain` gate row records changes only under the
   deliverables: ` M aidw/state.py`, ` M design.md`, `?? tests/test_chain_state.py`, plus the
   earlier committed task prompt and this stage's results document. A run now also shows the
   untracked guide, summary and build-results documents under `paths.implementation_results_dir`
   — the workflow's own write target.
4. **How to tell pass from fail** — pass is no output from `git diff --check` and no path
   outside the deliverables, the task prompt and the results directory in `git status`. Any
   modification to `docs/chain-contract.md`, `docs/target-repo-config.md`,
   `docs/workflow-stages.md`, `docs/schema/aidw-config.schema.json`, `uv.lock` or a workflow
   `run()` signature is a failure — those are the task prompt's explicit non-goals.
5. **Cost, permission or destructive warning** — none. `git status` and `git diff --check` are
   read-only; do not run `git reset`, `git clean` or `git checkout --` to "tidy" the tree.

---

### Group B — Library API surface (`aidw/state.py` chain record)

There is **no CLI, TUI or route** for this change: no changed file adds a subcommand, flag or
endpoint, and `aidw run` remains unwired (non-goal C4.2). Every scenario below runs a short
Python program against a chains root created under the system temp directory, never under the
repository. Use a fresh directory per scenario so records do not interfere.

Shared harness for every B scenario: set a shell variable once per terminal session.

```bash
CHAINS_ROOT="$(mktemp -d)/chains"
```

`CHAINS_ROOT` is a shell variable chosen by this guide, not a repository environment variable —
nothing in the changed files, the build results or the task prompt defines such a variable.

#### B1. Create a chain record before the first step

1. **Prerequisites** — A1 completed (`uv sync --frozen`), so `aidw` imports from this checkout;
   a writable temp directory (`mktemp -d`) — the chain record is machine-local and must never be
   written into the repository tree; `CHAINS_ROOT` set as above.
2. **Command(s) or steps** — `uv run python` is **unconfirmed** as a command in the build
   results, the task prompt or the changed files (see §1); the API names it calls are
   confirmed in `aidw/state.py`.
   ```bash
   uv run python - <<'PY'
   import json, os
   from pathlib import Path
   from aidw.state import ChainStepPlan, chain_dir, chain_path, chain_lock_path, create_chain_run

   chains_root = Path(os.environ["CHAINS_ROOT"])
   record = create_chain_run(
       chains_root,
       "task-to-pr",
       {"task_prompt": "docs/task-prompts/07-C4.1-prompt.md", "pr": 42},
       (
           ChainStepPlan(id="implement", type="workflow", workflow="implement"),
           ChainStepPlan(id="merge-check", type="gate"),
       ),
   )
   directory = chain_dir(chains_root, record.chain_run_id)
   print("chain_run_id:", record.chain_run_id)
   print("directory name:", directory.name)
   print("directory contents:", sorted(p.name for p in directory.iterdir()))
   print("lock path:", chain_lock_path(directory))
   print(json.dumps(json.loads(chain_path(directory).read_text()), indent=2))
   PY
   ```
   Then inspect the record directly:
   ```bash
   ls "$CHAINS_ROOT"
   find "$CHAINS_ROOT" -maxdepth 3 -name 'chain.json' -o -maxdepth 3 -name 'chain.json.lock'
   ```
3. **Expected observable result** — one directory under `$CHAINS_ROOT` whose name follows the
   `new_run_id(chain, "chain")` grammar (`^\d{8}T\d{6}Z-task-to-pr-chain$`), containing exactly
   `chain.json` and `chain.json.lock` (no leftover `*.tmp`); the printed JSON has exactly the
   five top-level keys `schema_version`, `chain`, `chain_run_id`, `inputs`, `steps`;
   `schema_version` is `1` (`CHAIN_SCHEMA_VERSION`, not the run-record constant); `chain` is
   `task-to-pr`; `chain_run_id` equals the directory name; `inputs` carries both resolved inputs
   with the path as a string; and each step row carries `id`, `type`, `workflow`, `status`
   `"planned"`, `started_at`/`ended_at`/`exit_code`/`run_id`/`args`/`gate`/`skip_reason` all
   `null`, and `attempts` `[]`. On the `implement` row `workflow` is `"implement"`; on the
   `merge-check` (`gate`) row it is `null`.
4. **How to tell pass from fail** — pass requires all of: exactly two files in the chain run
   directory, an id matching the stamp grammar and equal to the directory name, the exact
   five-key top level (a sixth key, or a missing one, is a fail), `args` `null` on every
   `planned` row (a declared args value appearing there is a fail — contract §5.2 resolves args
   only at dispatch), and `workflow` `null` on the `gate` row. Anything else — including a
   `locks/` directory appearing under `$CHAINS_ROOT` — is a fail.
5. **Cost, permission or destructive warning** — none beyond disk writes in the temp directory.
   Do not point `CHAINS_ROOT` at a repository working tree: the record is never committed, and
   writing it into the tree would create files `git status` reports.

#### B2. A non-`workflow` descriptor's declared name is normalised to `null`

1. **Prerequisites** — a fresh, empty temp chains root; `uv sync --frozen` done.
2. **Command(s) or steps** — the build results record this invariant as a decision ("The
   workflow name is normalised by step type in `_new_chain_record`") and record the
   corresponding test as passing inside the full suite.
   ```bash
   uv run python - <<'PY'
   import json, os
   from pathlib import Path
   from aidw.state import ChainStepPlan, chain_dir, chain_path, create_chain_run, load_chain

   chains_root = Path(os.environ["CHAINS_ROOT_NORMALISE"])
   record = create_chain_run(
       chains_root,
       "task-to-pr",
       {},
       (
           ChainStepPlan(id="approval", type="gate", workflow="implement"),
           ChainStepPlan(id="setup", type="script", workflow="review"),
       ),
   )
   loaded = load_chain(chain_dir(chains_root, record.chain_run_id))
   print("workflows:", [row.workflow for row in loaded.steps])
   payload = json.loads(chain_path(chain_dir(chains_root, record.chain_run_id)).read_text())
   print("persisted:", [row["workflow"] for row in payload["steps"]])
   PY
   ```
   with the root set first:
   ```bash
   export CHAINS_ROOT_NORMALISE="$(mktemp -d)/chains"
   ```
3. **Expected observable result** — both lines print `workflows: [None, None]` and
   `persisted: [None, None]`, even though both descriptors supplied a workflow name. The
   in-memory record and the file on disk agree.
4. **How to tell pass from fail** — pass is `null` on both rows in both the loaded record and
   the persisted JSON. A `gate`/`script` row carrying `"implement"`/`"review"` — in memory or on
   disk — is a fail, because the field is meaningful only for `workflow` steps (contract §3.1)
   and `state.py` accepts hand-built descriptors from any caller.
5. **Cost, permission or destructive warning** — none.

#### B3. Transition one row and record the resolved args

1. **Prerequisites** — B1's record from the same `CHAINS_ROOT`, or B1 re-run first.
2. **Command(s) or steps** —
   ```bash
   uv run python - <<'PY'
   import json, os
   from pathlib import Path
   from aidw.state import chain_dir, load_chain, save_chain

   chains_root = Path(os.environ["CHAINS_ROOT"])
   directory = sorted(chain_dir(chains_root, p.name) for p in chains_root.iterdir()
                      if p.is_dir() and not p.name.startswith("."))[-1]
   record = load_chain(directory)
   row = record.step("implement")
   row.status = "running"
   row.started_at = "2026-12-14T10:00:00Z"
   save_chain(directory, record)
   print("after running:", json.dumps(load_chain(directory).step("implement").to_dict(), indent=2))

   row.status = "succeeded"
   row.ended_at = "2026-12-14T10:05:00Z"
   row.exit_code = 0
   row.run_id = "20261214T100000Z-07-C4.1-implement"
   row.args = {"task_prompt": "docs/task-prompts/07-C4.1-prompt.md", "pr": 42}
   save_chain(directory, record)
   print("after succeeded:", json.dumps(load_chain(directory).to_dict(), indent=2))
   PY
   ```
3. **Expected observable result** — after the first `save_chain`, the `implement` row loads
   with `status: "running"`, the `started_at` you set and `args: null` (nothing was dispatched,
   so nothing resolved), and `succeeded` is false; after the second, it loads with `status:
   "succeeded"`, `ended_at`, `exit_code: 0`, the `run_id` you set and the resolved `args`; the
   `merge-check` row is byte-identical to B1 (still `planned`, all dispatch fields `null`).
4. **How to tell pass from fail** — pass is the `implement` row moving
   `planned → running → succeeded` with the resolved `args` appearing only on the second
   publish, **and** the `merge-check` row unchanged between B1 and the final print. A changed
   sibling row, or `args` populated on the `running` publish, is a fail.
5. **Cost, permission or destructive warning** — none. This writes only inside the temp
   chain-run directory.

#### B4. A killed `running` row is not success

1. **Prerequisites** — a chains root (`CHAINS_ROOT`) and a record created by B1.
2. **Command(s) or steps** —
   ```bash
   uv run python - <<'PY'
   import os
   from pathlib import Path
   from aidw.state import chain_dir, load_chain, save_chain

   chains_root = Path(os.environ["CHAINS_ROOT"])
   directory = sorted(chain_dir(chains_root, p.name) for p in chains_root.iterdir()
                      if p.is_dir() and not p.name.startswith("."))[-1]
   record = load_chain(directory)
   row = record.step("implement")
   row.status = "running"
   row.started_at = "2026-12-14T10:00:00Z"
   save_chain(directory, record)
   # Deliberately stop here: emulate the process being killed mid-step.

   for attempt in range(2):
       loaded = load_chain(directory).step("implement")
       print(attempt, loaded.status, loaded.succeeded, loaded.ended_at, loaded.exit_code)
   PY
   ```
3. **Expected observable result** — both lines read `running False None None`; loading twice
   changes nothing, and no stale-lock cleanup is needed (the lock file is never unlinked).
4. **How to tell pass from fail** — pass is `succeeded` printing `False` for a `running` row
   on both reads. A `True`, a status other than `running`, or a second read that differs from
   the first is a fail. Only `succeeded` may be `True`.
5. **Cost, permission or destructive warning** — none.

#### B5. `--dry-run` sibling writes nothing

1. **Prerequisites** — a **fresh empty** temp directory for the plan; `uv sync --frozen` done.
2. **Command(s) or steps** —
   ```bash
   PLAN_ROOT="$(mktemp -d)/chains"
   uv run python - <<'PY'
   import os
   from pathlib import Path
   from aidw.state import ChainStepPlan, planned_chain_run, PLANNED_CHAIN_RUN_ID

   plan_root = Path(os.environ["PLAN_ROOT"])
   record = planned_chain_run(
       plan_root,
       "task-to-pr",
       {"pr": 42},
       (
           ChainStepPlan(id="implement", type="workflow", workflow="implement"),
           ChainStepPlan(id="merge-check", type="gate"),
       ),
   )
   print("chain_run_id:", record.chain_run_id)
   print("is the planned id:", record.chain_run_id == PLANNED_CHAIN_RUN_ID)
   print("chains root exists:", plan_root.exists())
   print("chains root contents:", list(plan_root.iterdir()) if plan_root.exists() else "absent")
   PY
   ```
3. **Expected observable result** — the printed id is the literal `<planned>`; `chains root
   exists:` prints `False` (or, if creation already happened, `chains root contents:` prints
   `[]`); no directory and no `chain.json` appears anywhere under `PLAN_ROOT`.
4. **How to tell pass from fail** — pass is the planned id plus **nothing written**: no new
   directory, no `chain.json`. A created chain-run directory means the dry-run path published
   state and a `--dry-run` could become a resume target — that is a fail.
5. **Cost, permission or destructive warning** — none. `chains_root` is accepted and unused by
   `planned_chain_run`, so passing a real chains root here is safe by design, but still use a
   temp path.

#### B6. The lock is colocated and there is no `locks/` tree

1. **Prerequisites** — a record created by B1; the same `CHAINS_ROOT`.
2. **Command(s) or steps** —
   ```bash
   uv run python - <<'PY'
   import os
   from pathlib import Path
   from aidw.state import chain_dir, chain_lock_path, chain_write_lock

   chains_root = Path(os.environ["CHAINS_ROOT"])
   directory = sorted(chain_dir(chains_root, p.name) for p in chains_root.iterdir()
                      if p.is_dir() and not p.name.startswith("."))[-1]
   print("lock:", chain_lock_path(directory))
   print("lock colocated:", chain_lock_path(directory).parent == directory)
   with chain_write_lock(directory, timeout=1.0):
       print("acquired:", chain_lock_path(directory).is_file())
   print("locks tree present:", (chains_root / "locks").exists())
   PY
   ```
3. **Expected observable result** — the lock path is `<chain run dir>/chain.json.lock`;
   `lock colocated:` and `acquired:` print `True`; `locks tree present:` prints `False`.
4. **How to tell pass from fail** — pass is a colocated `chain.json.lock` that exists after
   acquisition and **no** `locks/` directory under the chains root. A lock under `locks/`, or
   the worktree lock's filename, is a fail (design §9.1's non-conflation; a chain holds no
   worktree lock, §8.6).
5. **Cost, permission or destructive warning** — none. Do not delete `chain.json.lock` while
   a writer may hold it; `flock` releases with the descriptor, and unlinking races a second
   acquirer onto a new inode.

#### B7. Fail-closed refusals

1. **Prerequisites** — a record created by B1; write access to its `chain.json` (you will
   corrupt a **temp** copy, never a repo file).
2. **Command(s) or steps** —
   ```bash
   uv run python - <<'PY'
   import json, os
   from pathlib import Path
   from aidw.state import chain_dir, chain_path, load_chain, save_chain

   chains_root = Path(os.environ["CHAINS_ROOT"])
   directory = sorted(chain_dir(chains_root, p.name) for p in chains_root.iterdir()
                      if p.is_dir() and not p.name.startswith("."))[-1]
   record = load_chain(directory)

   # (a) schema-version mismatch, both directions
   for wrong in (0, 2):
       payload = json.loads(chain_path(directory).read_text())
       payload["schema_version"] = wrong
       chain_path(directory).write_text(json.dumps(payload))
       try:
           load_chain(directory)
       except ValueError as error:
           print("version", wrong, "refused:", error)

   # (b) truncated file
   chain_path(directory).write_text("{")
   try:
       load_chain(directory)
   except Exception as error:
       print("truncated refused:", type(error).__name__)

   # (c) publishing over an unreadable record fails closed
   chain_path(directory).write_text("{")
   try:
       save_chain(directory, record)
   except Exception as error:
       print("save refused:", type(error).__name__)
   print("still unreadable:", chain_path(directory).read_text())
   PY
   ```
3. **Expected observable result** — `version 0 refused:` and `version 2 refused:` each print
   a `ValueError` naming the unsupported `schema_version` and the expected `1`; `truncated
   refused: JSONDecodeError`; `save refused: JSONDecodeError`; and `still unreadable:` prints
   the single `{` — the failed save did not overwrite the evidence.
4. **How to tell pass from fail** — pass requires a refusal (an exception, not a half-parsed
   record) in all four cases **and** the corrupted bytes still on disk after the failed save.
   A `load_chain` returning a record from a version-0/2 file, or a `save_chain` that replaced
   the unreadable file, is a fail.
5. **Cost, permission or destructive warning** — this scenario deliberately destroys the
   record it works on. Use only a temp `CHAINS_ROOT`; never point it at a real
   `<state root>/<repo-slug>/chains` tree, because the corruption is irreversible for that
   record.

#### B8. A stale re-publish keeps a failed attempt visible

1. **Prerequisites** — a fresh chains root; a record with at least one step (B1 re-run is
   enough).
2. **Command(s) or steps** —
   ```bash
   uv run python - <<'PY'
   import json, os
   from pathlib import Path
   from aidw.state import chain_dir, load_chain, save_chain

   chains_root = Path(os.environ["CHAINS_ROOT"])
   directory = sorted(chain_dir(chains_root, p.name) for p in chains_root.iterdir()
                      if p.is_dir() and not p.name.startswith("."))[-1]
   stale = load_chain(directory)          # in-memory copy taken before the next publish
   fresh = load_chain(directory)
   row = fresh.step("implement")
   row.status = "failed"; row.exit_code = 1
   row.started_at = "2026-12-14T10:00:00Z"; row.ended_at = "2026-12-14T10:01:00Z"
   row.args = {"pr": 42}
   row.archive_attempt()
   save_chain(directory, fresh)           # the failed attempt is now on disk

   row = stale.step("implement")          # stale copy never saw that attempt
   row.status = "succeeded"; row.exit_code = 0
   row.ended_at = "2026-12-14T10:05:00Z"
   save_chain(directory, stale)

   loaded = load_chain(directory).step("implement")
   print("status:", loaded.status)
   print("attempts:", json.dumps([a.to_dict() for a in loaded.attempts], indent=2))
   print("argument unmutated:", stale.step("implement").attempts == [])
   PY
   ```
3. **Expected observable result** — `status: succeeded`, an `attempts` list whose first entry
   is the failed attempt (`status: "failed"`, `exit_code: 1`, `args: {"pr": 42}`), and
   `argument unmutated: True` — the re-publish appended rather than replaced, and `save_chain`
   did not fold the merge back into its argument.
4. **How to tell pass from fail** — pass is the failed attempt still present beside the
   success **and** the caller's `stale` record unchanged. A record holding only the latest
   attempt, or a mutated argument, is a fail — contract §8 requires the failed attempt to stay
   visible beside the re-run.
5. **Cost, permission or destructive warning** — none beyond temp-directory writes.

---

### Group C — Browser UI flows

**No scenario.** No changed file, build-results row or task-prompt statement points at a
browser, a route, a template or a rendered screen: the change is confined to `aidw/state.py`,
its contract suite, and the `design.md` §17 row. Adding a browser walkthrough here would be
invention.

### Group D — External actions (cloud provider, deployment, paid service)

**No scenario.** This change performs no network call, holds no credentials and provisions
nothing; the build results record no cloud gate, and the task prompt's gate impact is "no
stage id, `when=` token, config key, prompt, agent id or CI gate moves". There is no AWS (or
other provider) command to confirm against the tree, so none is invented.

---

## 3. Teardown

- **Temp chains roots** — delete every directory this guide created:
  ```bash
  rm -rf "$CHAINS_ROOT" "$CHAINS_ROOT_NORMALISE" "$PLAN_ROOT"
  ```
  All are `mktemp -d`-derived and outside the repository. B7 leaves a deliberately corrupted
  `chain.json` in its temp root, so do not skip this if you ran B7.
- **Leftover lock files and temp files** — they lived inside those same temp roots and go with
  them. No lock cleanup step is required by design: `flock` releases when the descriptor
  closes and the lock file is intentionally never unlinked.
- **Repository tree** — the scenarios themselves create nothing in the repository. Note,
  though, that `uv sync --frozen` populates `.venv/` (already ignored) and that A1/A2's test
  run may leave `__pycache__`/`.pytest_cache` (ignored). Do **not** use `git reset --hard`,
  `git clean` or `git checkout --` to tidy those — they are ignored build artefacts, and the
  repository warns against discarding working-tree changes that way.
- **Git state** — no scenario creates a branch, commits, or pushes. If you created one for the
  run, delete it only after confirming the delivery stage has the branch it needs; the delivery
  stage owns commit/push/PR, not this guide.
- **Environment** — unset the shell variables if you want them gone from the session:
  `unset CHAINS_ROOT CHAINS_ROOT_NORMALISE PLAN_ROOT`. No repository-defined environment
  variable was set by this guide (see §1 and B1).
- **What nothing above created** — no deployed resource, no cloud credential, no account state,
  no fixture under `paths.task_prompts_dir`, and no file under the configured
  `paths.implementation_results_dir` other than this guide.

---

## 4. Could not be exercised in this environment

- **Package build — recorded `unverified`.** The build results mark the Build row `uv build` as
  **unverified**, with this reason: the repo's gate list (`AGENTS.md`, "run exactly these, and
  only these") names no build command, and the package is pure Python with no build step, so
  none was run. This guide carries that row as unverified and deliberately gives it no
  scenario: there is no recorded command to reproduce. An environment that wanted a build
  signal would have to add one to the repo's declared gates first.
- **A dedicated task-scoped invocation's own result.** The build results record
  `tests/test_chain_state.py` as passing **inside the full-suite run** (`3027 passed`), not as
  a separate `uv run pytest tests/test_chain_state.py` invocation. A1 runs the dedicated
  command, but its output is a fresh observation rather than a replayed recorded result; the
  recorded evidence for the task-scoped gate is the full-suite inclusion, and the guide labels
  it that way rather than claiming a recorded task-scoped run.
- **End-to-end chain execution through `aidw run`.** Cannot be exercised because it does not
  exist on this branch: the engine (C4.2), the `gate`/`script` step types (C5.1/C5.2) and
  `--resume`/`--from` (C6.1) are explicit non-goals, so no CLI invocation writes or reads a
  chain record. Exercising it needs a branch where C4.2 is wired; until then, the record's whole
  surface is the library API in Group B.
- **Cross-process lock exclusion on a second host.** `chain.json.lock` uses `flock`, which is
  local to one filesystem/host. A same-host, second-process test is exercisable and is covered
  by the recorded suite (`test_the_chain_lock_excludes_a_second_process`, part of the `3027
  passed`), but it is **not** part of this guide's hand-run steps. Two chain runs on two
  machines sharing a network filesystem cannot be tested here and are not claimed to be
  excluded by this record.
- **B1–B8's harness command is unconfirmed as a repo command.** `uv run python` is not named by
  the changed files, the build results or the task prompt (see §1). The API names inside each
  program — `create_chain_run`, `planned_chain_run`, `save_chain`, `load_chain`, `chain_dir`,
  `chain_path`, `chain_lock_path`, `chain_write_lock`, `ChainStepPlan`, `PLANNED_CHAIN_RUN_ID`,
  `CHAIN_SCHEMA_VERSION`, `CHAIN_FILENAME`, `CHAIN_LOCK_FILENAME` — are confirmed against
  `aidw/state.py`, as is the per-step-type workflow normalisation exercised in B2. The recorded
  gate commands are `uv sync --frozen`, `uv run --frozen pytest`, `uv run --frozen aidw doctor`,
  `uv run --frozen aidw agents validate --strict`, `uv run --frozen aidw prompts check` and
  `git diff --check`; `uv run python` is a harness this guide adds.
- **No browser, cloud, deployment or paid-service surface exists for this change**, so nothing
  of that kind is listed as untested-but-plausible. Everything listed above is either unverified
  by the build results, absent from this branch, or a harness command this guide introduces.
