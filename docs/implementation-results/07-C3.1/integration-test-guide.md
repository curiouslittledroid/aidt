# Integration Test Guide — 07-C3.1: `aidw/chain_registry.py`, the chain and step types plus the fail-closed validator

**Branch:** `07-C3.1`
**Companion evidence:** `docs/implementation-results/07-C3.1/build-results.md` (records the tree
`2ca6f695d59a` this guide describes)
**Nature of this document:** a hand-run procedure. Nothing in it has been executed by the
toolkit, by the stage that wrote it, or by any automated step of this delivery. Every outcome
below is an *expectation* a human confirms, except where it is explicitly labelled as an outcome
the build results already recorded — and no gate is re-run here.

---

## 1. What this guide covers

This procedure exercises the C3.1 change on branch `07-C3.1`: a new pure module
`aidw/chain_registry.py` that turns a target config's declared `chains:` block into frozen
`ChainDefinition`/`StepDefinition`/`ChainInput` models, or into exactly one `Issue(ERROR, …)` per
violation on the violating value's dotted path, returning `None` for the whole chain mapping as
soon as anything is wrong. Alongside it the change tightens the `chains` node of
`docs/schema/aidw-config.schema.json`, re-baselines the drift test that reads that node, updates
the `chains` row of `docs/target-repo-config.md`, appends `design.md` §17 row Z41, and narrows one
pin in `tests/test_design_doc.py`. The surfaces walked are the repo's own tooling (the Python
library entry point `load_chains`, the schema file as data, the drift-checked docs row, and the
repository's configured gates) and one existing CLI boundary (`aidw config show`) that the change
deliberately does **not** move. There is no chain-execution surface, no browser surface and no
cloud surface in this change; §2 states that plainly rather than inventing scenarios for them.

---

## 2. Scenarios

Surfaces are grouped: **A. existing repo tooling** (library API, schema file, docs drift pins and
the configured gates), **B. existing custom CLI commands** (`aidw config show`, proving the
validator is not wired in), **C. browser UI flows** (none), **D. external actions such as
cloud-provider commands** (none).

All commands assume the current working directory is the toolkit checkout root (the repo that
contains `pyproject.toml` and `aidw/`). `uv` is required; `uv sync --frozen` is the only install
step and it must not need the network — a stale `uv.lock` is a failure, not a silent update.

### A. Existing repo tooling

#### Scenario A1 — a valid `chains:` block loads into the frozen models

1. **Prerequisites.** The checkout on branch `07-C3.1`; `uv` installed; `uv sync --frozen` run
   once. No target repo, no credentials, no network. Runs entirely in-process.
2. **Command(s) or steps.**
   ```bash
   uv run --frozen python - <<'PY'
   from aidw.chain_registry import load_chains
   from aidw.target_config import TargetConfig

   chains = {
       "deliver": {
           "inputs": {"task": {"type": "string"},
                      "dry_run": {"type": "bool", "default": False}},
           "steps": [
               {"id": "implement", "workflow": "implement",
                "args": {"phase": "$input.task"},
                "requires": [{"token": "$input.task"}]},
               {"id": "check", "gate": "merge-check",
                "requires": [{"token": "task_worktree", "on_unmet": "end"}]},
               {"id": "merge",
                "script": {"run": ["scripts/merge-pr.sh", "--squash"],
                           "cwd": "pr_worktree",
                           "env": {"MERGE_MODE": "squash"},
                           "artifacts": {"log": "merge.log"}}},
           ],
       }
   }
   loaded, issues = load_chains(TargetConfig(schema_version=2, chains=chains), workflows={})
   print("issues:", len(issues))
   print("chains:", None if loaded is None else sorted(loaded))
   print("steps:", [s.id for s in loaded["deliver"].steps] if loaded else None)
   print("required:", {n: i.required for n, i in loaded["deliver"].inputs.items()} if loaded else None)
   PY
   ```
   `TargetConfig(schema_version=2, chains=…)` is the shape the module's own tests use
   (`tests/test_chain_registry.py`, helper `_load`), and `load_chains` reads only
   `config.chains`.
3. **Expected observable result.** Exit status 0 and four lines: `issues: 0`,
   `chains: ['deliver']`, `steps: ['implement', 'check', 'merge']`, and
   `required: {'task': True, 'dry_run': False}` (the input without a `default` is required; the
   one with a `default` is not).
4. **How to tell pass from fail.** `issues` must be exactly `0` **and** `chains` must print
   `['deliver']` — not `None`. `None` means the validator refused something in a block the
   contract calls valid; a non-empty `issues` list with `chains: None` is a fail even though the
   script exits 0. A `TypeError`/`KeyError` traceback is a fail (the public shapes named in the
   task prompt would have moved).
5. **Cost, permission or destructive warning.** None.

#### Scenario A2 — a violation fails the whole mapping closed, on its own dotted path

1. **Prerequisites.** As A1.
2. **Command(s) or steps.**
   ```bash
   uv run --frozen python - <<'PY'
   from aidw.chain_registry import load_chains
   from aidw.config import format_issues
   from aidw.target_config import TargetConfig

   # `args:` belongs to a `workflow` step, never to a `gate` step — dead config a lenient
   # validator would silently drop (task prompt requirement 3).
   chains = {"deliver": {"steps": [
       {"id": "check", "gate": "merge-check", "args": {"pr": "pr_number"}},
   ]}}
   loaded, issues = load_chains(TargetConfig(schema_version=2, chains=chains), workflows={})
   print("chains:", loaded)
   print("count:", len(issues))
   print(format_issues(issues))
   PY
   ```
3. **Expected observable result.** Exit status 0; `chains: None`; `count: 1`; one formatted line
   of the shape `error: chains.deliver.steps[0].args: unknown key
   `chains.deliver.steps[0].args` for a `gate` step; …` (`Issue.__str__` is
   `"{level}: {source}: {message}"`, `aidw/config.py`).
4. **How to tell pass from fail.** `loaded` must be `None` (fail closed, never a shortened chain)
   **and** `count` must be exactly `1` (one issue per violation, never aggregated). The `source`
   in the printed line must be `chains.deliver.steps[0].args` — a different path (for example
   `chains.deliver.steps[0]` or `chains.deliver`) is a fail, because the four dotted-path shapes
   are the task's requirement 9. Any traceback is a fail: C3.1 raises none of
   `ChainError`/`UnknownChainError`/`ChainFieldError`.
5. **Cost, permission or destructive warning.** None.

#### Scenario A3 — the chain contract's worked example is expressible

1. **Prerequisites.** As A1. Read `docs/merge-readiness.md` §10 for the documented shape.
2. **Command(s) or steps.** Copy the §10 `chains: task-queue` block and load it with the two
   *planned* pieces replaced by their today-spellings, exactly as
   `tests/test_chain_registry.py::test_the_documented_merge_readiness_example_loads` does
   (`workflow: assess` has no entry point yet, and a `workflow` step's output key is refused until
   the engine defines them):
   ```bash
   uv run --frozen python - <<'PY'
   from aidw.chain_registry import load_chains
   from aidw.config import format_issues
   from aidw.target_config import TargetConfig

   chains = {"task-queue": {"steps": [
       {"id": "implement", "workflow": "implement",
        "gates": {"approve-implementation-pr": "approve"}},
       {"id": "review", "workflow": "review", "args": {"pr": "pr_number"}},
       {"id": "merge-check", "gate": "merge-check",
        "requires": [{"token": "pr_worktree", "on_unmet": "fail"}]},
       {"id": "merge", "script": {"run": ["scripts/merge-pr.sh"],
                                  "cwd": "pr_worktree",
                                  "env": {"MERGE_MODE": "squash"}}},
   ]}}
   loaded, issues = load_chains(TargetConfig(schema_version=2, chains=chains), workflows={})
   print("issues:", format_issues(issues) if issues else 0)
   print("steps:", [s.id for s in loaded["task-queue"].steps] if loaded else None)
   PY
   ```
3. **Expected observable result.** Exit status 0; `issues: 0`;
   `steps: ['implement', 'review', 'merge-check', 'merge']`. In particular the free-form
   `gate: merge-check` name and the `script` step's `run`/`cwd`/`env` mapping are accepted.
4. **How to tell pass from fail.** `issues` must be `0` and all four step ids must appear in
   declared order. A refusal of `gate: merge-check` as an unknown gate name is a fail — that
   would mean the closed four-name set had been wrongly applied to a `gate` **step** instead of a
   `workflow` step's `gates:` policy.
5. **Cost, permission or destructive warning.** None. The `scripts/merge-pr.sh` path is only
   declared data here — nothing is executed.

#### Scenario A4 — the schema's `chains` node versus the rule it is pinned to

1. **Prerequisites.** As A1. Read-only.
2. **Command(s) or steps.**
   ```bash
   uv run --frozen python -c "import json; s=json.load(open('docs/schema/aidw-config.schema.json')); \
   print('chains:', s['properties']['chains']['additionalProperties']); \
   print('chain closed:', s['\$defs']['chain']['additionalProperties']); \
   print('artifacts keys:', sorted(s['\$defs']['script']['properties']['artifacts']))"
   ```
   Then read `tests/test_target_config.py::test_json_schema_chains_property_is_permissive_until_c3_1`
   (the assertion near `assert set(artifacts) == {"description"}`).
3. **Expected observable result — as recorded, this one currently mismatches.** The command
   prints `chains: {'$ref': '#/$defs/chain'}`, `chain closed: False`, and
   `artifacts keys: ['description', 'type']`. The test requires `artifacts` to carry its
   description only, because the task prompt fixes `script.artifacts` as *accepted verbatim and
   never validated* (its shape is C5.2's) — so the schema's `type: object` on `artifacts` is a
   constraint C3.1 was told not to add. This is exactly the single failure the build results
   record (see A6 and §4); it has not been fixed on this branch.
4. **How to tell pass from fail.** The `chains`/`chain` lines must be as above (the map is
   repo-defined by chain name, every object below it fixed). For `artifacts`, the current pass
   condition — the one the re-baselined test states — is `artifacts keys: ['description']`. Seeing
   `['description', 'type']` means the recorded drift is **still present**: that is the truthful
   current state, not a new regression. If `artifacts keys` later prints `['description']`, the
   drift has been fixed by someone else and the build results are stale for that row.
5. **Cost, permission or destructive warning.** None.

#### Scenario A5 — the `chains` row of the config document is still drift-pinned

1. **Prerequisites.** As A1.
2. **Command(s) or steps.**
   ```bash
   uv run --frozen pytest \
     tests/test_target_repo_config_doc.py::test_c22_chains_row_documents_type_default_and_the_v2_requirement
   ```
   Also read the `chains` row of the "Field inventory → Top level" table in
   `docs/target-repo-config.md` and check it still says `mapping` / `unset` /
   `schema_version: 2`, still names `docs/chain-contract.md`, and now also names
   `aidw/chain_registry.py` as the block's implementation.
3. **Expected observable result.** The test passes. The build results do not report this test
   separately — it was exercised inside the single full-suite invocation, which recorded exactly
   one failure and that failure was not this test — so treat a *failure here* as new information
   about the tree, not as a recorded result.
4. **How to tell pass from fail.** The selection must report a pass; a failure means the doc row
   and the pins have drifted apart (for example a cell no longer containing `C3.1` or
   `docs/chain-contract.md`). Removing the v2 requirement wording from the row is a fail even if
   the test were adjusted to agree.
5. **Cost, permission or destructive warning.** None.

#### Scenario A6 — the repository's configured gates

1. **Prerequisites.** As A1; plus `git` on `PATH` (the suite spawns temporary repos) and a clean
   checkout that has not been edited mid-run. The full suite takes about a minute.
2. **Command(s) or steps.** Run the gates `AGENTS.md` names, in this order, from the checkout
   root — this is the same scope the build results used:
   ```bash
   uv sync --frozen
   uv run --frozen pytest
   uv run --frozen aidw doctor
   uv run --frozen aidw agents validate --strict
   uv run --frozen aidw prompts check
   ```
3. **Expected observable result — the build results' recorded outcomes, for comparison.**
   | Gate | Recorded outcome |
   |---|---|
   | `uv sync --frozen` | ✅ `Checked 19 packages` |
   | `uv run --frozen pytest` | ❌ **`1 failed, 2902 passed`** — `tests/test_target_config.py::test_json_schema_chains_property_is_permissive_until_c3_1`, with `AssertionError: assert {'description', 'type'} == {'description'}` |
   | `uv run --frozen aidw doctor` | ✅ `25 checks: 0 failed, 2 warning(s)` — warnings `git` (dirty tree) and `mcp config` (`.mcp.json` absent), both pre-existing |
   | `uv run --frozen aidw agents validate --strict` | ✅ `11 agent config(s): 0 error(s), 0 warning(s)` |
   | `uv run --frozen aidw prompts check` | ✅ `resolved repo prompts: 0 error(s), 0 warning(s)` |
   The failure above is the same drift A4 describes. `tests/test_chain_registry.py` has **no
   separately recorded count**: it passed inside that single full-suite invocation and no per-file
   run was bought, so do not expect a number for it here.
4. **How to tell pass from fail.** The suite is expected to reproduce that one failure and no
   other: the discriminating check is that the failure set is exactly
   `{tests/test_target_config.py::test_json_schema_chains_property_is_permissive_until_c3_1}`.
   Any *additional* failure — in particular anything in `tests/test_chain_registry.py` — is a
   fail. A wholly green suite means the drift was fixed elsewhere and the build results are stale
   for that row. For `doctor`, a third warning or a failed check is a deviation. For
   `agents`/`prompts`, any reported error or warning is a deviation.
   There is **no lint, formatter or type-checker** gate: this repo configures none
   (`AGENTS.md`: "`pytest` is the only verification"). The build results record that row as
   **`unverified`** for exactly that reason — there is no command to run, and this guide keeps it
   unverified rather than inventing one.
5. **Cost, permission or destructive warning.** None. `uv sync --frozen` writes only the local
   virtualenv and refuses a stale lock; the suite creates and removes its own temporary repos.

### B. Existing custom CLI commands

There is **no new CLI surface** in this change: nothing in `aidw/cli.py` calls `load_chains`, and
`aidw run --list`, `--set`, and the `aidw doctor` chain checks are C3.3/C3.4's non-goals. The two
scenarios below use the existing `aidw config show` only to prove that boundary — that the loader
still carries `chains:` verbatim and does not run this validator.

`--repo` is the app-level flag (`uv run aidw --repo <path> config show`), not a per-command one,
and the target must be a git working tree.

#### Scenario B1 — a v2 target declaring `chains:` still resolves, with no chain validation

1. **Prerequisites.** `uv` and `git`; a scratch directory you are willing to delete.
2. **Command(s) or steps.**
   ```bash
   SCRATCH=$(mktemp -d /tmp/aidw-c31-v2.XXXXXX)
   mkdir -p "$SCRATCH/aidw"
   git -C "$SCRATCH" init -q
   cat > "$SCRATCH/aidw/config.yaml" <<'YAML'
   schema_version: 2
   chains:
     deliver:
       steps:
         - id: check
           gate: merge-check
           args: {pr: pr_number}   # deliberately invalid for C3.1
   YAML
   uv run --frozen aidw --repo "$SCRATCH" config show
   echo "exit: $?"
   ```
3. **Expected observable result.** Exit status 0 and the resolved-config dump (toolkit root,
   version, then the flat resolved leaves with provenance). The deliberately invalid `args:` on a
   `gate` step is **not** reported, and no `chains` leaf appears in the resolved output — the
   loader carries the block verbatim and the block is never resolved.
4. **How to tell pass from fail.** Pass: exit `0`, resolved leaves printed, no `error:` line, and
   no `chains` key in the resolved section. Fail: any refusal naming
   `chains.deliver.steps[0].args` from `config show` — that would mean the validator had been
   wired into the loader, contradicting `docs/target-repo-config.md`'s `chains` row and the task's
   explicit non-goal. A refusal naming `chains` for a **version** reason is also a fail here,
   since this file is `schema_version: 2`.
5. **Cost, permission or destructive warning.** Creates a scratch directory under `/tmp` that you
   must delete (§3). No writes to the repository.

#### Scenario B2 — the C2.2 version gate still refuses `chains:` below `schema_version: 2`

1. **Prerequisites.** As B1, a fresh scratch directory.
2. **Command(s) or steps.**
   ```bash
   SCRATCH=$(mktemp -d /tmp/aidw-c31-v1.XXXXXX)
   mkdir -p "$SCRATCH/aidw"
   git -C "$SCRATCH" init -q
   cat > "$SCRATCH/aidw/config.yaml" <<'YAML'
   schema_version: 1
   chains:
     deliver:
       steps:
         - id: check
           gate: merge-check
   YAML
   uv run --frozen aidw --repo "$SCRATCH" config show
   echo "exit: $?"
   ```
3. **Expected observable result.** Exit status **1** (`EXIT_STAGE_FAILURE`) with one `error:`
   line on stderr naming `chains`, the declared `schema_version` and the required `2`, and no
   resolved output. This refusal comes from the loader (`_check_chains_schema_version`), not from
   `chain_registry`, which deliberately does not re-check it.
4. **How to tell pass from fail.** Exactly one error line, its `source` being the config file and
   its message naming `chains` with versions `1` and `2`; exit status exactly `1`. Exit `0`, or
   two error lines about the same `chains` key, is a fail — two would mean the version gate had
   been doubled into the validator.
5. **Cost, permission or destructive warning.** Creates a scratch directory under `/tmp` that you
   must delete (§3). No writes to the repository.

### C. Browser UI flows

None. No changed file in this branch produces or consumes a browser surface: the change is one
Python module, one JSON schema file, one Markdown document, `design.md` and three test modules.
No scenario is offered, because none would trace to a changed file, a build-results row or the
task prompt.

### D. External actions such as cloud-provider commands

None. No changed file issues a network call, and `aidw/chain_registry.py` is asserted pure (no
I/O, no subprocess); the build results record no cloud or deployed-stack check. No AWS, GCP or
other external command is part of this change, so no scenario carries one.

---

## 3. Teardown

- **Scratch target repos (B1, B2):** `rm -rf /tmp/aidw-c31-v2.* /tmp/aidw-c31-v1.*`, or remove the
  exact `mktemp -d` paths the two scenarios printed. Nothing in them is referenced by the toolkit
  afterwards.
- **Local environment:** `uv sync --frozen` and `uv run --frozen …` write only the checkout's
  local virtualenv; no environment variable is set by any scenario, and none needs unsetting.
  There is no `AIDW_REPO` to clean up because every CLI step passes `--repo` explicitly.
- **Repository tree:** A1–A6 and B1–B2 are read-only against the checkout. `pytest` creates and
  removes its own temporary repos, and `tests/conftest.py` guards the toolkit `runs/` tree against
  stray `*-pytest-*` directories. After the scenarios, `git status` must show the same branch's
  pre-existing changes and nothing new — in particular no new `runs/` directory, no edited
  schema, doc or test file, and no `uv.lock` change.
- **Fixtures / seed data:** none created. `fixtures/target-repo/` is read, never modified.
- **Deployed resources:** none created by this change or by any scenario above; nothing to
  destroy.

---

## 4. Could not be exercised in this environment

- **Chain execution end to end.** There is no engine: C4 (`run_chain`, the chain record, exit 4
  for a well-formed token with an absent value), C5 (gate/script dispatch, `artifacts` shape,
  `gates` values and the protected-gate rule), C6 (resume/`from`) and C7 (deleting
  `aidw/workflows/run.py`) are explicit non-goals of this task, recorded as such in the build
  results. No environment can exercise them until those tasks land.
- **`aidw run --list`, `--set` parsing/coercion, and the `aidw doctor` chain checks.** C3.3 and
  C3.4 do not exist yet, so no command, flag or doctor line exists to try. This is why scenarios
  B1/B2 use `aidw config show` rather than a chain command.
- **A real target repo's chain being consumed by a workflow.** `load_chains` has no production
  caller on this branch; only the library and its tests reach it. Wiring it into a loader or a
  workflow is a later task's decision, and exercising it would require that caller to exist.
- **A third-party JSON-Schema validation of a sample `chains:` block.** Not attempted and not
  offered as a step: `pyproject.toml` declares no `jsonschema` (or equivalent) dependency —
  runtime dependencies are `packaging`, `pyyaml` and `typer`; the dev group is `hatchling`,
  `pytest` and `pytest-xdist` — so the schema is only ever read as JSON data by
  `tests/test_target_config.py`. A command that validated an instance against the schema would
  need a dependency this repo does not have; **unconfirmed** for that reason, rather than guessed
  at.
- **Making A4/A6's recorded failure pass.** The one failing test
  (`tests/test_target_config.py::test_json_schema_chains_property_is_permissive_until_c3_1`,
  `assert {'description', 'type'} == {'description'}`) stays **failing/unverified** exactly as the
  build results record it: the recorder records and stops, and the fix belongs to a later
  implementation or review pass. No environment can honestly demonstrate a pass without that fix
  landing.
- **The `git status --porcelain` deliverable-scope row.** The build results record it as
  **`unverified` as stated** — `tests/test_design_doc.py` and
  `docs/task-prompts/07-C3.1-prompt.md` also differ, and Z41 records why the former changed while
  the workflow's prompt stage created the latter. This guide therefore carries that row as
  unverified; confirming it would be a review judgement about scope, not a command outcome.
- **The lint row.** **Unverified**: this repo configures no linter, formatter or type-checker, so
  there is no command to run in any environment (the build results record the same).
- **Any spend, credential or permission-dependent surface.** None exists in this change; there is
  nothing here that needs credentials or incurs cost, and no scenario makes an irreversible write
  other than creating and deleting its own `/tmp` scratch directory.
