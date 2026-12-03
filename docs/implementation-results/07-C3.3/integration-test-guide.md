# Integration Test Guide — 07-C3.3: `aidw run --list` and typed `--set` input parsing

## 1. What this guide covers

This is a **hand-run** procedure for exercising, on branch `07-C3.3`, the two config-driven
surfaces that task C3.3 added to `aidw run`: `--list [--json]` over a target repo's declared
`chains:` block, and repeatable `--set k=v` as the only input channel for a declared chain,
together with the exit-2 refusals the chain contract requires before any chain record exists
and the filling of declared defaults into the resolved input set. It walks the repository's
own tooling (the recorded verification gate outcomes), the custom CLI surface (`aidw run`'s
listing, its discovery through `aidw.config.yaml`, its input coercion, default filling and
refusals), the untouched legacy-chain dispatch, and the documentation row the task added. It
is an instruction document only: **nothing in it has been executed by the toolkit** while
writing it, and none of the outcomes below were observed by this guide's author.

The recorded evidence this guide is built from is
`<implementation_results_dir>/07-C3.3/build-results.md` (there
`paths.implementation_results_dir` resolves to `docs/implementation-results`). The task prompt
is `docs/task-prompts/07-C3.3-prompt.md`; the changed files are `aidw/cli.py`,
`aidw/chain_registry.py`, `aidw/chain_wiring.py`, `tests/test_cli.py`,
`tests/test_chain_registry.py` and `design.md`.

## 2. Scenarios

In every command block below, `$TOOLKIT` is the absolute path of the toolkit checkout (the
directory holding `pyproject.toml`); set it once from that directory with
`export TOOLKIT=$(pwd)`. Nothing else is assumed about where the checkout lives.

### Shared fixture (used by Scenarios 3–11)

Run these one-time setup commands in a scratch shell from the toolkit checkout (the directory
holding `aidw/`, `prompts/` and `uv.lock`). They build a target repo outside the toolkit tree,
so no fixture can be mistaken for toolkit content. The `chains:` block is the one
`tests/test_cli.py:CHAINS_CONFIG` uses: `zulu` declares all four input types (two required,
two defaulted) and is declared first; `alpha` is declared second and has one step.

```bash
cd "$TOOLKIT"
TARGET=$(mktemp -d)
git -C "$TARGET" init -q
mkdir -p "$TARGET/aidw" "$TARGET/seed"
printf 'x\n' > "$TARGET/seed/prompt.md"
cat > "$TARGET/aidw/config.yaml" <<'YAML'
schema_version: 2
chains:
  zulu:
    inputs:
      phase:
        type: string
      revisions:
        type: int
        default: 2
      unattended:
        type: bool
        default: false
      prompt_file:
        type: path
    steps:
      - id: author
        workflow: implement
        args:
          task_prompt_path: $input.prompt_file
  alpha:
    steps:
      - id: review
        workflow: review
        args:
          pr: 7
YAML
export AIDW_STATE_DIR=$(mktemp -d)
```

Every invocation below uses the app-level `--repo` option, which must precede the subcommand
(the misplaced-option guard in `aidw/cli.py` refuses the reversed order at exit 2).

---

### Scenario 1 — Repository tooling: the recorded test gates

**Prerequisites.** The toolkit checkout on branch `07-C3.3`; the frozen sync already done or
performable (`uv sync --frozen`); no target repo needed. The build results record both runs
below for tree `b5d1daf22b18`.

**Command(s) or steps.**

```bash
cd "$TOOLKIT"
uv run --frozen pytest
uv run --frozen pytest tests/test_chain_registry.py tests/test_cli.py
```

**Expected observable result.** Per the build results: the full suite prints
`2968 passed in 59.40s` and the task-scoped run prints `254 passed in 2.69s`, both exit 0. The
build results are explicit that the full-suite outcome was **reused, not re-run** — the `suite`
gate for tree `b5d1daf22b18` had already passed in the `update-traceability` stage — so your
own full-suite invocation legitimately takes about a minute rather than returning instantly.

**How to tell pass from fail.** Both commands must exit 0 with no `failed`/`error` summary. A
failure here means your tree or environment differs from the recorded tree. The build results
also record an **earlier, superseded** recording of tree `d22c3b713f1d` in which
`tests/test_cli.py::test_set_parsing_applies_defaults_and_resolves_default_paths` failed; the
build results state that a later `test` stage fixed it in `aidw/cli.py` (`_resolve_chain_path`
shared by supplied and defaulted values, unsupplied inputs filled in `_resolve_chain_inputs`).
That red entry is history in `aidw gate list`, **not** the expectation for this tree: do not
treat a failure of that test as "the recorded outcome". A green run with the counts above
reproduces the current record.

**Cost, permission or destructive warning.** None beyond local CPU and `uv`'s local package
cache; no network service, credentials or paid resource. The full suite spawns temporary git
repositories and must leave no state behind (its own guard covers the toolkit `runs/` tree).

### Scenario 2 — Repository tooling: the other recorded gates

**Prerequisites.** Same checkout; an environment matching the recorded one for the
environmental warnings. `git diff --check` needs the branch's working tree.

**Command(s) or steps.**

```bash
cd "$TOOLKIT"
uv sync --frozen
uv run --frozen aidw doctor
uv run --frozen aidw agents validate --strict
uv run --frozen aidw prompts check
git diff --check
```

**Expected observable result.** Per the build results: `uv sync --frozen` prints
`Checked 19 packages`; `aidw doctor` prints `25 checks: 0 failed, 2 warning(s)` where the two
warnings are the dirty `07-C3.3` working tree and a missing `.mcp.json`; `aidw agents validate
--strict` prints `11 agent config(s): 0 error(s), 0 warning(s)`; `aidw prompts check` prints
`resolved repo prompts: 0 error(s), 0 warning(s)`; `git diff --check` prints nothing and exits
0.

**How to tell pass from fail.** Compare each line and exit status to the recorded one. A
`doctor` run with different warning text is not automatically a failure (the recorded warnings
are environmental), but any `failed` check, any agent/prompt error, non-empty
`git diff --check` output, or a non-zero exit on any of these commands contradicts the record.

**Cost, permission or destructive warning.** None beyond `uv`'s local package cache. Do not
run `uv sync` without `--frozen` in a tree you want to compare byte-for-byte: this repo treats
a stale `uv.lock` as a build failure rather than a silent update.

---

### Scenario 3 — CLI: text `--list` is declaration order and complete

**Prerequisites.** The shared fixture above (`$TARGET` with the `zulu`/`alpha` config).
No network, no credentials.

**Command(s) or steps.**

```bash
cd "$TOOLKIT"
uv run --frozen aidw --repo "$TARGET" run --list
```

**Expected observable result.** Exit 0 on stdout, `zulu` printed before `alpha` (the order
the `chains:` mapping declares), each chain followed by one line per declared input carrying
its name, its declared type and `required`/`optional`:

- `phase` — `string`, required
- `revisions` — `int`, optional
- `unattended` — `bool`, optional
- `prompt_file` — `path`, required
- `alpha`, whose config declares no inputs, annotated `(no inputs)` rather than left bare

No `default` value is printed by this form, and none of `task-to-pr`, `prompt-to-fix`,
`review-and-fix` appears (they are the legacy chains, not configured ones).

**How to tell pass from fail.** `text.index("zulu") < text.index("alpha")` must hold, not the
reverse: a sorted listing is the failure this scenario is designed to catch. Every declared
input must appear exactly once with the right type and required-ness; any `default` token or
any legacy chain name in the output is a failure. The build results record this behaviour as
passing.

**Cost, permission or destructive warning.** None.

### Scenario 4 — CLI: `--list --json` is the one fixed shape

**Prerequisites.** Scenario 3's fixture and toolkit checkout.

**Command(s) or steps.**

```bash
cd "$TOOLKIT"
uv run --frozen aidw --repo "$TARGET" run --list --json
```

**Expected observable result.** Exit 0, one JSON object on stdout, parsing to exactly:

```json
{"chains": [
  {"name": "zulu", "inputs": [
    {"name": "phase", "type": "string", "required": true},
    {"name": "revisions", "type": "int", "required": false},
    {"name": "unattended", "type": "bool", "required": false},
    {"name": "prompt_file", "type": "path", "required": true}
  ]},
  {"name": "alpha", "inputs": []}
]}
```

Same content and order as Scenario 3, no `default` key anywhere.

**How to tell pass from fail.** The top-level object has the single key `chains`; each entry
has exactly `name` and `inputs`; each input has exactly `name`, `type`, `required`; the chain
order matches the text form. Any extra key (especially `default`), any re-ordering, or a JSON
array at the top level is a failure.

**Cost, permission or destructive warning.** None.

### Scenario 5 — CLI: an absent `chains:` block is a normal empty state

**Prerequisites.** A second scratch target repo with **no** `aidw/config.yaml` (the valid
config-less repo):

```bash
BARE_TARGET=$(mktemp -d)
git -C "$BARE_TARGET" init -q
```

**Command(s) or steps.**

```bash
uv run --frozen aidw --repo "$BARE_TARGET" run --list
uv run --frozen aidw --repo "$BARE_TARGET" run --list --json
```

**Expected observable result.** Both forms exit 0. The text form prints `no chains configured`;
the JSON form prints `{"chains": []}`. An absent `chains:` is not an exit-2 refusal.

**How to tell pass from fail.** Exit 0 with the two outputs above. Any refusal, any traceback,
or a listing that invents chains (for example the legacy names) is a failure.

**Cost, permission or destructive warning.** None.

### Scenario 6 — CLI: discovery follows the `aidw.config.yaml` pointer, never the default location

**Prerequisites.** A pointer target repo, built as the changed tests do: the root pointer
moves the whole convention to `docs/aidw`, and a decoy config is planted at the default
`aidw/config.yaml` location.

```bash
POINTER_TARGET=$(mktemp -d)
git -C "$POINTER_TARGET" init -q
mkdir -p "$POINTER_TARGET/docs/aidw" "$POINTER_TARGET/aidw"
printf 'aidw_dir: docs/aidw\n' > "$POINTER_TARGET/aidw.config.yaml"
cat > "$POINTER_TARGET/docs/aidw/config.yaml" <<'YAML'
schema_version: 2
chains:
  moved:
    inputs:
      phase:
        type: string
YAML
cat > "$POINTER_TARGET/aidw/config.yaml" <<'YAML'
schema_version: 2
chains:
  shadow:
    steps: []
YAML
```

**Command(s) or steps.**

```bash
uv run --frozen aidw --repo "$POINTER_TARGET" run --list
uv run --frozen aidw --repo "$POINTER_TARGET" run shadow
uv run --frozen aidw --repo "$POINTER_TARGET" run moved
```

**Expected observable result.**

1. The listing shows `moved` (and its required `string` input `phase`) and **does not** show
   `shadow`.
2. `run shadow` exits 2 on stderr with `unknown chain` and names the configured chain
   `` `moved` ``.
3. `run moved` exits 2 on stderr naming `` chain `moved` `` and `` `phase` `` as required.

**How to tell pass from fail.** The discriminating check is `shadow`: it is declared only in
the default-location file. Any output that contains `shadow`, or any `run shadow` that is
accepted, means the default location was read — the silent fallback the contract forbids. The
`run moved` refusal must be about the missing required input, not about an unknown chain: an
"unknown chain `moved`" message means the pointer was not followed.

**Cost, permission or destructive warning.** None.

### Scenario 7 — CLI: every `--set` refusal exits 2, naming chain, input, value and type

**Prerequisites.** Scenario 3's fixture. Within it, `zulu` declares `phase` (`string`,
required), `revisions` (`int`, default `2`), `unattended` (`bool`, default `false`) and
`prompt_file` (`path`, required). `AIDW_STATE_DIR` from the shared fixture must still be
exported.

**Command(s) or steps.** Run each line and note its exit status:

```bash
uv run --frozen aidw --repo "$TARGET" run zulu --set nope=1
uv run --frozen aidw --repo "$TARGET" run zulu --set revisions=x
uv run --frozen aidw --repo "$TARGET" run zulu --set revisions=3.5
uv run --frozen aidw --repo "$TARGET" run zulu --set unattended=TRUE
uv run --frozen aidw --repo "$TARGET" run zulu --set unattended=on
uv run --frozen aidw --repo "$TARGET" run zulu
uv run --frozen aidw --repo "$TARGET" run zulu --set phase=07
uv run --frozen aidw --repo "$TARGET" run zulu --set prompt_file=missing.md
uv run --frozen aidw --repo "$TARGET" run zulu --set phase
```

Then confirm no chain record was created:

```bash
find "$AIDW_STATE_DIR" -type d -name chains
```

**Expected observable result.** Every command exits **2**, prints a refusal to **stderr** and
nothing to stdout, and the refusal names the chain (`` chain `zulu` ``), the input name and —
where a value was supplied — the value, plus the declared type where one exists. In order: an
undeclared input `nope` with value `'1'`; `revisions` value `'x'` and `'3.5'` refused as
`int`; `unattended` value `'TRUE'` and `'on'` refused as `bool` (the accepted spellings are
exactly `true`, `false`, `yes`, `no`, `1`, `0` — matching is exact, never case-folded); a
missing required `phase` (`string`); a missing required `prompt_file` (`path`) after `phase` is
supplied; `prompt_file=missing.md` refused because it resolves under the target root and does
not exist; and `--set phase` refused because it has no `=` (`--set` takes the form `k=v` and
splits on the first `=` only). The final `find` prints **no output**: no `chains` directory
exists under the state root.

**How to tell pass from fail.** Exit 2 is necessary but not sufficient — a refusal that omits
the chain, the input, the value or the declared type is a failure of the contract this task
implements. `unattended=true` being *accepted* would also be wrong. Any `chains` directory
appearing under `$AIDW_STATE_DIR` means a refusal ran after a record could exist, which is the
ordering bug the contract's "before any chain record exists" clause guards.

**Cost, permission or destructive warning.** None; all writes are confined to the temporary
target and `$AIDW_STATE_DIR`.

### Scenario 8 — CLI: a parsed invocation refuses at exit 2 naming C4.2 and runs nothing

**Prerequisites.** Scenario 3's fixture with `seed/prompt.md` present (created in the shared
fixture), so the required `path` input resolves. `AIDW_STATE_DIR` still exported.

**Command(s) or steps.**

```bash
uv run --frozen aidw --repo "$TARGET" run zulu \
  --set phase=07 --set revisions=3 --set unattended=yes --set prompt_file=seed/prompt.md
find "$AIDW_STATE_DIR" -type d -name chains
```

**Expected observable result.** Exit **2**, nothing on stdout, stderr naming the chain and
stating that the inputs parse but this build has no chain engine — the message names **C4.2**
(`07-C4.2`) and says **nothing was run**. `find` prints no output: no chain record directory
exists. This is the recorded temporary §10 exit-code row, not a failure to fix here.

**How to tell pass from fail.** Exit 2 with **C4.2** and "nothing was run" in stderr, and no
chain record. Exit 0 would be the silent no-op the record warns against; a `--set` refusal
(e.g. "does not parse") instead of the C4.2 message means the input contract, not the missing
engine, rejected the invocation. `--dry-run` is not an escape hatch here: the build results
record that the plan belongs to C4.2, so the refusal is expected with or without it.

**Cost, permission or destructive warning.** None.

### Scenario 9 — CLI: declared defaults fill the resolved input set, and a missing default `path` refuses

**Prerequisites.** A third scratch target repo whose chains declare defaults, one with a
`path` default that exists and one with a `path` default that does not. This is the
`ChainDefinition` shape `tests/test_cli.py::test_set_parsing_applies_defaults_and_resolves_default_paths`
and `::test_a_declared_default_path_that_does_not_exist_is_the_exit_2_refusal` exercise,
expressed as config:

```bash
DEFAULTS_TARGET=$(mktemp -d)
git -C "$DEFAULTS_TARGET" init -q
mkdir -p "$DEFAULTS_TARGET/aidw" "$DEFAULTS_TARGET/seed"
printf 'x\n' > "$DEFAULTS_TARGET/seed/default.txt"
cat > "$DEFAULTS_TARGET/aidw/config.yaml" <<'YAML'
schema_version: 2
chains:
  defaults_ok:
    inputs:
      name:
        type: string
      count:
        type: int
        default: 2
      enabled:
        type: bool
        default: false
      where:
        type: path
        default: seed/default.txt
  defaults_missing:
    inputs:
      name:
        type: string
      where:
        type: path
        default: missing.txt
YAML
```

**Command(s) or steps.**

```bash
uv run --frozen aidw --repo "$DEFAULTS_TARGET" run defaults_ok --set name=demo
uv run --frozen aidw --repo "$DEFAULTS_TARGET" run defaults_missing --set name=demo
find "$AIDW_STATE_DIR" -type d -name chains
```

**Expected observable result.**

1. `defaults_ok` (only `name` supplied; `count`, `enabled` and `where` left to their declared
   defaults) exits **2** with the C4.2 message and "nothing was run" — an existing default
   `path` causes no refusal, so the invocation gets as far as the missing engine. On its own
   this line does **not** distinguish default filling from default ignoring: with either
   behaviour the invocation reaches C4.2.
2. `defaults_missing` (only `name` supplied; `where` defaults to `missing.txt`) exits **2** on
   stderr with a refusal naming `` chain `defaults_missing` ``, **`declared default for input
   `where``**, the resolved path under the target root, and `which does not exist`.
3. `find` prints no output: neither invocation created a chain record.

**How to tell pass from fail.** The **second** command is the discriminating check, because
it is the only one whose outcome differs between filling and ignoring defaults. It must be the
**default-specific** refusal, naming `declared default for input `where`` and the resolved
path that does not exist. A C4.2 message there means the missing default `path` was never
resolved — the pre-fix behaviour the build results' earlier recording describes; a "required
and no `--set` value was supplied" message means a declared default was still treated as
required. The first command must reach C4.2 rather than failing on the existing default path,
but passing it proves only that an existing default is not wrongly refused. Note honestly that
the coerced `int`/`bool` defaults (`2`, `false`) are filled into the complete binding handed to
the future engine but are **not printed** by this CLI, so their values cannot be read off the
terminal until C4.2 prints a plan; only the default `path` resolution is observable by hand.

**Cost, permission or destructive warning.** None; all writes are confined to the temporary
target.

### Scenario 10 — CLI: exclusivity, unknown chain and invalid config refusals

**Prerequisites.** Scenario 3's fixture for the usage refusals. For the invalid-block and v1
cases, two further scratch targets:

```bash
BROKEN_TARGET=$(mktemp -d)
git -C "$BROKEN_TARGET" init -q
mkdir -p "$BROKEN_TARGET/aidw"
cat > "$BROKEN_TARGET/aidw/config.yaml" <<'YAML'
schema_version: 2
chains:
  broken:
    inputs:
      phase:
        type: string
    nonsense: true
YAML

V1_TARGET=$(mktemp -d)
git -C "$V1_TARGET" init -q
mkdir -p "$V1_TARGET/aidw"
printf 'schema_version: 1\nchains:\n  old:\n    steps: []\n' > "$V1_TARGET/aidw/config.yaml"
```

**Command(s) or steps.**

```bash
uv run --frozen aidw --repo "$TARGET" run --json
uv run --frozen aidw --repo "$TARGET" run --list zulu
uv run --frozen aidw --repo "$TARGET" run --list --set phase=07
uv run --frozen aidw --repo "$TARGET" run
uv run --frozen aidw --repo "$TARGET" run nosuchchain
uv run --frozen aidw --repo "$TARGET" run zulu 07
uv run --frozen aidw --repo "$BROKEN_TARGET" run --list
uv run --frozen aidw --repo "$BROKEN_TARGET" run --list --json
uv run --frozen aidw --repo "$BROKEN_TARGET" run broken --set phase=07
uv run --frozen aidw --repo "$V1_TARGET" run --list
```

**Expected observable result.** All ten exit **2** on stderr:

- `--json` without `--list` → a message saying `--json requires --list`, with the corrected
  form `aidw run --list --json`.
- `--list zulu` and `--list --set phase=07` → refusals saying `--list` takes no `<chain>` /
  positional arguments, and no `--set`.
- No arguments → a message that `aidw run` requires a chain name or `--list`, naming both
  forms and the legacy chain names.
- `nosuchchain` → `unknown chain` naming the configured chains (`` `zulu` ``, `` `alpha` ``)
  and the legacy three.
- `zulu 07` → a refusal that a configured chain's inputs are supplied with `--set k=v`, never
  positionally.
- Each `BROKEN_TARGET` command → one `format_issues`-rendered refusal whose line names the
  dotted path **`chains.broken`** and the unexpected key `nonsense`.
- `V1_TARGET` → the loader's refusal naming both `chains` and `schema_version` (a file
  declaring `chains:` must declare `schema_version: 2`; the CLI does not re-check this, the
  loader owns it).

**How to tell pass from fail.** Exit 2 alone is not the check: the broken-block rows must name
the dotted path `chains.broken`, and the v1 row must name `schema_version`, because those two
are the fail-closed conditions this task added. A traceback, exit 1, or exit 0 is a failure.

**Cost, permission or destructive warning.** None.

### Scenario 11 — CLI: the legacy chains keep their own form and take no `--set`

**Prerequisites.** Scenario 3's fixture (which declares no legacy chain) and the toolkit
checkout. No Pi model invocation is needed: every command below is expected to refuse at the
argument check, before any workflow stage starts.

**Command(s) or steps.**

```bash
uv run --frozen aidw --repo "$TARGET" run task-to-pr
uv run --frozen aidw --repo "$TARGET" run prompt-to-fix
uv run --frozen aidw --repo "$TARGET" run review-and-fix
uv run --frozen aidw --repo "$TARGET" run task-to-pr --set phase=07
uv run --frozen aidw run --help
```

**Expected observable result.** The first exits 2 with `task-to-pr requires <phase> <epic>
<task>`; the second with `prompt-to-fix requires <phase> <epic> <task>`; the third with
`review-and-fix requires --pr <n>`. The fourth exits 2 saying `task-to-pr` is a legacy chain
and takes no `--set` inputs. `run --help` exits 0 and shows `--list`, `--json`, `--set` beside
the legacy names and the pre-existing run options (`--pr`, `--yes`, `--skip-gates`,
`--deny-gates`, `--gate-default`, `--strict`, `--dry-run`, `--parallel`, `--force-model`,
`--max-iterations`, `--allow-incomplete-prereqs`).

**How to tell pass from fail.** Each legacy command must reach its own argument check (the
messages above), not an `unknown chain` refusal — the latter would mean the legacy dispatch
was replaced. The help text must still advertise every pre-existing option: their removal is
a regression, not a cleanup.

**Cost, permission or destructive warning.** None, provided you do not supply a full
`phase epic task` triple or a real `--pr`: doing so would start a real workflow, which may
invoke Pi and spend model budget. This scenario deliberately stops at the argument refusals.

### Scenario 12 — Documentation: the recorded design row and the §14 surface

**Prerequisites.** The toolkit checkout on `07-C3.3`. No target repo, no credentials.

**Command(s) or steps.**

```bash
cd "$TOOLKIT"
git diff --stat -- design.md
grep -n "^| Z46 |" design.md
grep -n "aidw run --list" design.md
```

**Expected observable result.** `design.md` is changed exactly by the addition of the §17
decision row **Z46** (the build results record "§17 gains row Z46" and that the row was
amended to record default filling); the `grep` for the row finds one line starting `| Z46 |`,
and the §14 CLI reference contains the `aidw run --list` usage line it already carried before
this task. `git diff --stat` reports `design.md` as a one-line addition.

**How to tell pass from fail.** Exactly one `Z46` row must exist (a duplicate is a
traceability failure), and the `--list` usage line must still be present in §14 — its removal
would be the regression the unchanged
`tests/test_design_doc.py::test_section_14_documents_the_config_driven_run_surface` guards. A
`design.md` diff that reformats unrelated rows is also a failure of this task's "one row
added" record.

**Cost, permission or destructive warning.** None.

## 3. Teardown

The scenarios create only temporary directories and no repository content:

```bash
rm -rf "$TARGET" "$BARE_TARGET" "$POINTER_TARGET" "$DEFAULTS_TARGET" \
       "$BROKEN_TARGET" "$V1_TARGET" "$AIDW_STATE_DIR"
unset AIDW_STATE_DIR
```

- All six targets and the state directory are `mktemp -d` directories outside the toolkit
  tree; deleting them removes the fixture configs, `seed/`, the decoy `shadow` config and any
  pytest cache those targets hold.
- No scenario deploys, uploads, or writes to a cloud account, so there is no remote resource
  to destroy. No scenario creates a branch, commit, worktree or chain record, so no git state
  needs reverting.
- `uv sync --frozen` and the test runs may populate or refresh the local `uv`, pytest and
  `.pytest_cache` state; that is shared developer state, not scenario state, and needs no
  cleanup.
- If you exported `AIDW_REPO` for any run instead of using `--repo`, unset it as well.

## 4. Could not be exercised in this environment

- **Lint and build are unverified.** The build results' "Deviations observed during recording"
  state that this repository configures no lint, formatter, type-checker or build step —
  `AGENTS.md` names exactly five gates and `design.md` §15 makes `pytest` the only
  verification — so the template's example `uv build` row was not run and was omitted rather
  than reported as a gate. With no outcome recorded, this guide carries lint and build as
  **`unverified`**: there is nothing to confirm by hand, and a normal developer environment
  cannot exercise a gate that does not exist.
- **The superseded first recording is not reproducible as a pass or a failure.** The build
  results record an earlier recording of tree `d22c3b713f1d` in which
  `tests/test_cli.py::test_set_parsing_applies_defaults_and_resolves_default_paths` failed and
  was later fixed in `aidw/cli.py`. That tree is no longer the working tree, so its red entry
  remains only as history in `aidw gate list`; this guide instructs the current tree's green
  outcome (Scenario 1) and does not claim the historical failure can be reproduced.
- **No browser UI exists to exercise.** The change touches `aidw/cli.py`,
  `aidw/chain_registry.py` and a new `aidw/chain_wiring.py`; nothing in the changed files
  serves or renders a web surface. There is consequently no browser scenario in this guide.
- **No cloud-provider or deployed-stack surface exists to exercise.** No changed file, build
  results row or task-prompt statement names an AWS (or other provider) command, role, bucket,
  endpoint or deployment, so no scenario here touches an account or costs money. The chain
  engine that would eventually spawn steps is C4.2's and does not exist in this build, so even
  a fully parsed invocation cannot reach external work (Scenarios 8–9).
- **The `--dry-run` plan cannot be checked.** `docs/chain-contract.md` §11 gives `--dry-run`
  a plan to print, but the task prompt and design §17 Z44 (c) place the plan in C4.2; the build
  results record that this build refuses a parsed invocation at exit 2 regardless. A human
  cannot confirm a plan that is not implemented, and this guide does not claim one.
- **The resolved `int`/`bool` default values cannot be observed through the CLI.** Scenario 9
  can prove a default `path` was resolved (its existence check is observable), but the
  complete coerced binding (`count=2`, `enabled=false`) is only handed to the absent C4.2
  engine and is never printed. Confirming those values by hand needs C4.2's plan output.
- **The pull request is not opened.** The build results record
  `Pull request: not yet opened — the /pr stage records it here once the PR exists`, so no
  PR-level check (CI run on the PR, review comment, merge state) can be part of this
  procedure. The delivery stage owns it.
- **The full five-gate run is not repeated here.** Only the recorded command lines are given
  (Scenarios 1–2). `aidw doctor`'s two warnings are environmental (a dirty working tree and a
  missing `.mcp.json`); an environment without that file will always warn, and an environment
  with a clean tree will not reproduce the first warning — neither changes the pass/fail of
  the change itself.
- **A real end-to-end chain run cannot be exercised at all** until C4.2 ships the engine, C4.1
  ships the chain record, and C6.1 ships `--resume`/`--from`. Those are explicit non-goals of
  this task, so this guide stops at the parse/coerce/fill/refuse boundary.
