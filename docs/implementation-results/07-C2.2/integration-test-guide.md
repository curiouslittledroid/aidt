# Integration-Test Guide — C2.2: schema version 2 and the `chains:` gate

## 1. What this guide covers

This is a hand-run procedure for branch `07-C2.2`, which raises
`aidw/target_config.py:SUPPORTED_SCHEMA_VERSION` from `1` to `2` and adds a loader rule
refusing a target config that declares `chains:` below `schema_version: 2`. It walks the
surfaces the change actually reaches: the loader refusal as seen through
`aidw config show`, `aidw tasks`, the workflow preflight and `aidw doctor`'s
`target config` / `compat status` lines; the v2 happy path where `chains:` loads and
round-trips without entering the resolved config; the unchanged `>` compatibility
verdict for `schema_version: 3`; and the schema/docs artifacts that describe the new key.
There is no browser surface, no cloud-provider surface and no chain runtime in this
change, so none is walked. **Every step below is an instruction for a human operator.
Nothing in this document has been executed by the toolkit as part of writing it**, and
the author of this guide ran none of these commands.

Path keys in this guide refer to the target config's `paths.*` fields (for example
`paths.implementation_results_dir`); substitute your own repository's values when they
differ from the toolkit defaults.

---

## 2. Scenarios

### 2a. Repository tooling — schema and documentation artifacts

#### Scenario T1 — the schema and config docs describe schema version 2 and `chains:`

**Prerequisites**

- A checkout of this repository at branch `07-C2.2`, with the change present in the
  working tree (`git status --short` shows `docs/schema/aidw-config.schema.json` and
  `docs/target-repo-config.md` as modified) and a local `main` ref to diff against.
- No credentials, services or fixtures; this scenario only reads tracked files.

**Command(s) or steps**

1. From the toolkit repository root:
   `git diff main -- docs/schema/aidw-config.schema.json docs/target-repo-config.md`
2. In the schema hunks, find the top-level `properties` object and its `chains` entry.
3. In the `docs/target-repo-config.md` hunks, find the `schema_version` row of the
   top-level table and the new `chains` row.

**Expected observable result**

- The schema diff adds a `chains` property of `"type": "object"` with **no**
  `additionalProperties: false` and no enumerated keys inside that node.
- The `schema_version` row's `SUPPORTED_SCHEMA_VERSION` cell reads `2` and states that a
  file declaring `chains:` must declare `2`.
- A `chains` row exists with type `mapping`, default `unset`, and the requirement
  `schema_version: 2`.

**How to tell pass from fail**

- Pass: the diff contains all three facts above. Fail: no `chains` property, a `chains`
  node that fixes keys or forbids additional properties (that is C3.1's job, not this
  task), or a `schema_version` row still naming `1` as the supported version.
- A stricter confirmation is the drift check recorded in the build results
  (`tests/test_target_repo_config_doc.py` and the schema-agreement cases in
  `tests/test_target_config.py`) — that evidence is cited from the build results, not
  re-run here.

**Cost, permission or destructive warning**

none — read-only `git diff`.

---

### 2b. Custom CLI commands — the loader refusal and the happy path

#### Scenario C1 — `aidw config show` refuses a v1 config that declares `chains:`

**Prerequisites**

- A target fixture that is a git repository. Create one (outside the toolkit repo):

  ```bash
  FIXTURE=$(mktemp -d)/c22-fixture
  mkdir -p "$FIXTURE"/docs/tasks "$FIXTURE"/docs/task-prompts "$FIXTURE"/docs/implementation-results
  git -C "$FIXTURE" init -q -b main
  printf 'x\n' > "$FIXTURE/f.txt"
  : > "$FIXTURE/docs/tasks/.gitkeep"
  : > "$FIXTURE/docs/task-prompts/.gitkeep"
  printf '# Build results template\n' > "$FIXTURE/docs/implementation-results/TEMPLATE.md"
  git -C "$FIXTURE" add -A
  git -C "$FIXTURE" -c user.name=c22 -c user.email=c22@example.invalid commit -qm init
  mkdir -p "$FIXTURE/aidw"
  printf 'schema_version: 1\nchains:\n' > "$FIXTURE/aidw/config.yaml"
  ```

  The three read-path files mirror the toolkit defaults (`paths.roadmap_dir`,
  `paths.task_prompts_dir`, `paths.implementation_results_dir`,
  `paths.build_results_template`); they are needed by the `aidw doctor` scenarios below
  and harmless here.
- The toolkit installed in this repository's checkout (`uv sync --frozen`). The build
  results record that install as passing; do not treat this guide as re-running it.

**Command(s) or steps**

1. From the toolkit repository root:
   `uv run --frozen aidw --repo "$FIXTURE" config show --json`
2. Capture the exit status, stdout and stderr separately.

**Expected observable result**

- Exit status `1`.
- Stdout is empty (JSON mode emits nothing when the config is refused).
- Stderr contains exactly one issue in this shape:

  ```text
  error: config.yaml: `chains` requires `schema_version` 2, but this config declares 1; raise `schema_version` to 2 to declare `chains` (design §17 Z36, `docs/chain-contract.md` §2.2)
  ```

**How to tell pass from fail**

- Pass: exit `1`, empty stdout, and stderr names `chains`, the declared `1`, the required
  `2`, and does **not** contain `unknown key \`chains\``. Fail: exit `0`, any JSON on
  stdout, the `unknown key` message instead of the version-gate message, or more than one
  chains error.
- Note that human (non-`--json`) mode prints the `toolkit root:`/`version:` lines before
  the refusal, so use `--json` if you want the empty-stdout criterion.

**Cost, permission or destructive warning**

none — reads one local config file and writes nothing. The fixture is disposable.

#### Scenario C2 — `aidw config show` accepts v2 and keeps `chains` out of the resolved leaves

**Prerequisites**

- The fixture from scenario C1, with its config replaced by a v2 declaration:

  ```bash
  printf 'schema_version: 2\nchains:\n  task-to-pr:\n    steps: []\n' > "$FIXTURE/aidw/config.yaml"
  ```

**Command(s) or steps**

1. From the toolkit repository root:
   `uv run --frozen aidw --repo "$FIXTURE" config show --json`
2. Capture the exit status and stdout.

**Expected observable result**

- Exit status `0`.
- Stdout is one JSON object with `toolkit_root`, `version`, `target_root`,
  `workspace_root`, `state_root`, `config_file` and `config`.
- `config_file.value` is `<fixture>/aidw/config.yaml` and `config_file.source` is
  `target repo`.
- `config.schema_version` is `{"value": 2, "source": "config"}`.
- No key under `config` is `chains` or starts with `chains` — the declared block is
  carried verbatim by the loader but is not resolved.

**How to tell pass from fail**

- Pass: exit `0`, `schema_version` shows `2` from `config`, and every `config` key names a
  `paths.*`, `repo.*`, `github.*` or similar resolved leaf — none names `chains`. Fail:
  a non-zero exit, an error on stderr, a `chains` leaf in `config` (it would also move
  `config_hash`), or a `schema_version` sourced from a default rather than `config`.

**Cost, permission or destructive warning**

none.

#### Scenario C3 — `aidw tasks` refuses the same v1+`chains:` config before listing anything

**Prerequisites**

- The fixture from scenario C1 restored to the v1+`chains:` config:

  ```bash
  printf 'schema_version: 1\nchains:\n' > "$FIXTURE/aidw/config.yaml"
  ```

- No roadmap file is required: the refusal happens at the config load, before the roadmap
  is read.

**Command(s) or steps**

1. From the toolkit repository root:
   `uv run --frozen aidw --repo "$FIXTURE" tasks`
2. Capture the exit status, stdout and stderr.

**Expected observable result**

- Exit status `1`.
- Stdout is empty — no task listing is printed.
- Stderr carries the same
  `error: config.yaml: \`chains\` requires \`schema_version\` 2, but this config declares 1; ...`
  issue as scenario C1, and not `unknown key \`chains\``.

**How to tell pass from fail**

- Pass: exit `1`, empty stdout, chains/version message on stderr. Fail: any task list on
  stdout, exit `0`, or an `unknown key` message (which would mean the key was never
  recognised and the gate not reached).

**Cost, permission or destructive warning**

none.

#### Scenario C4 — the workflow preflight refuses v1+`chains:` before any run is created

**Prerequisites**

- The fixture from scenario C1 with the v1+`chains:` config.
- The toolkit's workflow prompt/agent inventory present in this checkout (it is part of
  the repository); `pi` need not be invoked because the run is refused at the config rung.

**Command(s) or steps**

1. From the toolkit repository root:
   `uv run --frozen aidw --repo "$FIXTURE" prompt 07 C2.2 C3.1 --dry-run`
2. Capture the exit status and stderr.
3. Optionally rerun without `--dry-run` and compare: the refusal must happen in both
   cases, before a plan or a run record exists.

**Expected observable result**

- Exit status `2` (the workflow config-refusal code), with no plan printed to stdout.
- Stderr contains the chains version-gate issue prefixed `error: config.yaml:`, and no
  run directory or branch is created for the fixture.
- The phase/epic/task arguments are not consulted before the config refusal; they are
  supplied only to make the invocation well-formed.

**How to tell pass from fail**

- Pass: exit `2` and the chains message, in both the `--dry-run` and real invocation, with
  no run state created. Fail: a plan, a created run, exit `0`, or a refusal naming a
  different problem (which would mean the config rung did not carry the gate).

**Cost, permission or destructive warning**

none: the refusal precedes any agent invocation, so no model spend occurs. A passing v2
fixture would change this — do not run these scenarios with a valid v2 config unless you
intend to pay for a real workflow run.

#### Scenario C5 — `aidw doctor` reports v1+`chains:` on `target config` while `compat status` stays OK

**Prerequisites**

- The fixture from scenario C1 with the v1+`chains:` config and the three read-path files
  present (they make `target config`'s path validation pass, so the only loader error is
  the chains gate).
- `git`, `python`/`uv` and (ideally) `pi` available; unrelated checks may still WARN
  (for example `gh` absent or `.mcp.json` missing), which does not affect the two lines
  under test.

**Command(s) or steps**

1. From the toolkit repository root:
   `uv run --frozen aidw --repo "$FIXTURE" doctor`
2. Read the `target config` and `compat status` lines in the printed table.

**Expected observable result**

- The `target config` line is `[ fail ]`, names `<fixture>/aidw/config.yaml (default)`,
  and the following detail line is
  `error: config.yaml: \`chains\` requires \`schema_version\` 2, but this config declares 1; ...`.
- The `compat status` line is `[  ok  ]` with `... — toolkit <version> is compatible`
  and no chains text.
- The process exits `1` (doctor exits non-zero when any check FAILs). The footer count may
  report more than one failure if your machine has unrelated environment failures.

**How to tell pass from fail**

- Pass: those two lines have the statuses and details above, and `chains` appears on the
  `target config` line only. Fail: the gate's message on `compat status` (the D10 verdict
  would have been moved out of place), `target config` OK, or the refusal rendered as an
  `unknown key` error. Judge by the two lines, not by the overall exit status, which other
  checks can move.

**Cost, permission or destructive warning**

none — doctor is read-only.

#### Scenario C6 — `aidw doctor` is green for v2+`chains:`

**Prerequisites**

- The fixture with the v2 config from scenario C2
  (`schema_version: 2` plus a `chains:` block), read-path files present.

**Command(s) or steps**

1. From the toolkit repository root:
   `uv run --frozen aidw --repo "$FIXTURE" doctor`
2. Read the `target config` and `compat status` lines.

**Expected observable result**

- `target config` is `[  ok  ]` with the resolved path and
  `— schema version 2 (config)`.
- `compat status` is `[  ok  ]` with `— toolkit <version> is compatible`.
- Exit status is `0` when no unrelated check FAILs.

**How to tell pass from fail**

- Pass: both lines `ok`, `schema version 2 (config)` present, no chains error anywhere.
  Fail: `target config` FAIL, or a compat refusal for a v2 file.

**Cost, permission or destructive warning**

none.

#### Scenario C7 — `schema_version: 3` plus `chains:` is refused only by the compatibility verdict

**Prerequisites**

- The fixture with a v3 declaration:

  ```bash
  printf 'schema_version: 3\nchains:\n' > "$FIXTURE/aidw/config.yaml"
  ```

- Read-path files present as in scenario C5.

**Command(s) or steps**

1. From the toolkit repository root:
   `uv run --frozen aidw --repo "$FIXTURE" doctor`
2. Read the `target config` and `compat status` lines.

**Expected observable result**

- `target config` is `[  ok  ]` with `— schema version 3 (config)` and no chains text —
  the loader gate does not fire above the supported version.
- `compat status` is `[ fail ]` with a single issue in this shape:

  ```text
  error: config.yaml: `schema_version` 3 is newer than this toolkit understands (2); upgrade `aidt` to a version that supports schema version 3, or lower the config's `schema_version` to 2.
  ```

- The process exits `1`.

**How to tell pass from fail**

- Pass: exactly one issue, on `compat status` only, and no `chains` mention. Fail: a second
  chains error (the `< 2` boundary was implemented as `!= 2`), or the refusal on
  `target config` instead of `compat status`.

**Cost, permission or destructive warning**

none.

---

### 2c. Browser UI flows

No scenario. No changed file, build-results row or task-prompt statement names a browser
screen, route or web UI; the change is loader, CLI and documentation only.

---

### 2d. External actions (cloud-provider commands, deployments)

No scenario. No changed file, build-results row or task-prompt statement names a cloud
account, AWS command, bucket, role, ARN or deployed stack. No step in this guide spends
money or needs provider credentials.

---

## 3. Teardown

Run these after the scenarios; none of them undoes a deployed resource because none was
created.

1. Restore or discard the fixture config edits: they live only inside `$FIXTURE`, so
   deleting the fixture is sufficient.
2. Delete the fixture and its temporary parent:

   ```bash
   rm -rf "$(dirname "$FIXTURE")"
   ```

   Confirm afterwards that `$FIXTURE` no longer exists and that `git -C "$FIXTURE" status`
   is not reachable.
3. If the preflight or doctor scenarios created any state under
   `paths.implementation_results_dir`-style config paths or under the resolved state root
   for the fixture, remove it with the fixture. The recorded behaviour is that the refusal
   happens before a run record is created, so a clean run leaves nothing to remove; verify
   rather than assume, and delete only paths inside the fixture or the machine-local state
   root you observed.
4. Unset anything you exported for the scenarios. The commands above use only `--repo`
   and a shell variable, so if you exported `AIDW_REPO`, `AIDW_STATE_DIR` or similar, unset
   them now (`unset AIDW_REPO AIDW_STATE_DIR`).
5. Do not delete or revert the branch, the implementation, the build results or this guide;
   delivery owns the branch and any pull request.
6. `uv sync --frozen` may have touched the toolkit checkout's `.venv`; leave it in place.

---

## 4. Could not be exercised in this environment

- **`chains:` block-shape validation and the chain runtime** — not implemented in this
  task. The task prompt and build results list C3.1 (`aidw/chain_registry.py` and the block
  shape), C3.2–C7.x (signature resolution, the chain engine, gate/script steps, resume,
  `from`) and `aidw run` consumption as explicit non-goals. No command can exercise them
  until those tasks land; a toolkit checkout with C3.x implemented would be needed.
- **Dogfooding this repository's own target config** — C7.2 is a non-goal and this
  repository has no `aidw/config.yaml`, so `aidw doctor` here reports `target config:
  absent`. The gate can only be exercised against a fixture (scenarios C1–C7) or a real
  target repository that adopts schema version 2.
- **A relocated config through the `aidw.config.yaml` pointer** — that discovery path is
  C2.1's surface, unchanged by this task. The gate reads whichever file the loader
  discovers, but no scenario here creates a pointer repo; a target repository using
  `aidw.config.yaml` with an `aidw_dir` would exercise it.
- **No browser or cloud surface exists to exercise** for this change, so nothing is
  omitted for lack of credentials or spend. If a future task adds a cloud-touching
  surface, it would need provider credentials and a sandbox account that a normal
  developer environment does not have.
- **Recorded `unverified` rows the guide therefore does not claim as passes**:
  - **Lint** — the build results mark it `unverified` because this repository configures
    no lint, formatter or type-checker ("`pytest` is the only verification"; `AGENTS.md`),
    so there is no command to run. Nothing in this guide substitutes for it.
  - **`git status --porcelain` shows changes only under the Deliverables paths** — the
    build results mark it `unverified as stated`: `tests/test_cli.py` and
    `tests/test_prompt_workflow_preflight.py` are also modified. This is a recorded
    deviation, not a pass; scenario T1 only inspects the two documentation/schema
    artifacts and does not re-adjudicate the changed-file set.
- **Per-file test counts** — the build results record the full suite as a cited gate
  rather than a local invocation, so no per-file breakdown exists. No scenario here
  re-runs the suite to manufacture one; the suite and task-scoped rows stay as recorded.
