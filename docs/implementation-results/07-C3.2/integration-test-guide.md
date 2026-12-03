# Integration-test guide — 07-C3.2

## 1. What this guide covers

This is a **hand-run** procedure for branch `07-C3.2` ("Resolve `args:` against the real
workflow signature", task C3.2). It exercises the one behaviour the change adds: every
`args:` key on a `workflow` step of a declared `chains:` block is validated at load time
against that workflow's real `run()` signature minus the nine engine-supplied names
(`ENGINE_SUPPLIED`), and a `DEFAULTS` workflow missing from the caller-injected `workflows`
mapping raises `ChainFieldError` instead of producing an `Issue`. It also walks the repo's
own gate commands so the recorded gate outcomes can be re-observed. The surfaces are
`aidw/chain_registry.py:load_chains` (library), the repo's gate tooling, and the `design.md`
§17 `Z43` row; the change touches no custom CLI command, no browser UI and no cloud
provider. **Nothing in this guide has been executed by the toolkit** — it is an instruction
document, and the person running it supplies their own environment. No result below is
observed here; the only outcomes quoted are the ones `build-results.md` beside this file
already records.

Two facts from `build-results.md` bound what can be exercised by hand:

- `load_chains` has **no production caller yet** (C3.4 and C4.2 own the doctor and engine
  callers), so the refusals below are observed by calling the loader directly, exactly as
  `tests/test_chain_registry.py` does. A refusal reaching an `aidw` exit code cannot be
  observed on this branch.
- The build results record **no separate task-scoped pytest run**; per-file test counts are
  therefore not recorded and any count you see is a new observation, not a re-observation.

## 2. Scenarios

### Group A — the repo's existing tooling (the Python entry point)

All five scenarios below call the same public function the tests call,
`aidw.chain_registry.load_chains(config, *, workflows)`, with the five real workflow modules
injected. The invocation form `uv run python -` (reading a snippet from stdin) has a
precedent in this repository: `docs/implementation-results/07-C3.2/preflight.md` §4.1 records
`uv run python -c '…'` being used during this task. The `--frozen` flag is **not** used here:
the build results record it only for `pytest`, `doctor`, `agents validate` and `prompts
check`.

The five snippets are written to be pasted one at a time. Each starts from the same four
imports and the same injected mapping.

#### A0. Preamble (shared by A1–A5)

**Prerequisites** — the repo checked out at `07-C3.2`; `uv` installed and `uv sync --frozen`
already run (recorded as gate `install` in `build-results.md`); no credentials; no network.
Every snippet runs from the repository root.

**Command(s) or steps** — none on its own; paste it at the top of each of A1–A5:

```python
from aidw.chain_registry import load_chains
from aidw.config import format_issues
from aidw.target_config import TargetConfig
from aidw.workflows import approve, fix, implement, prompt, review

WORKFLOWS = {
    "prompt": prompt,
    "implement": implement,
    "review": review,
    "fix": fix,
    "approve": approve,
}
```

**Expected observable result** — no output; the imports resolve. The five names are exactly
the `DEFAULTS` keys (`tests/test_chain_registry.py::test_the_injected_mapping_covers_every_registered_workflow`).

**How to tell pass from fail** — `ImportError`/`AttributeError` on any import is a fail; a
silent, zero-exit preamble is a pass. A `KeyError` here would mean the registry and the
mapping disagree, which the test above pins.

**Cost, permission or destructive warning** — none.

#### A1. A valid chain loads, and a chain may supply a subset of the accepted keywords

Traces to: `aidw/chain_registry.py` (`_check_args_keys`, `_accepted_args`), task prompt
requirement 4 (one-directional validation) and `build-results.md`'s row for
`tests/test_chain_registry.py::test_a_chain_may_supply_a_subset_of_the_accepted_keywords`.

**Prerequisites** — A0 pasted.

**Command(s) or steps** — run from the repository root:

```bash
uv run python - <<'PY'
# A0's imports and WORKFLOWS mapping go here.
chains = {
    "deliver": {
        "steps": [
            {"id": "impl", "workflow": "implement", "args": {"pr": 7, "strict": False}},
            {"id": "rev", "workflow": "review", "args": {"pr": 7}},
        ]
    }
}
loaded, issues = load_chains(
    TargetConfig(schema_version=2, chains=chains), workflows=WORKFLOWS
)
print(format_issues(issues) or "<no issues>")
print("<not loaded>" if loaded is None else sorted(loaded))
PY
```

**Expected observable result** — two lines. Line 1: `<no issues>`. Line 2: `['deliver']`.
`pr` and `strict` are accepted by `implement.run()` and `pr` by `review.run()`; the workflows'
own defaults fill every keyword the chain does not pass.

**How to tell pass from fail** — pass = line 1 is exactly `<no issues>` **and** line 2 is
`['deliver']`. Fail = any printed `error: …` line (over-refusal of an accepted key), or
`<not loaded>` (the chain was rejected). A loader that returned `({}, [])` would pass line 1
and fail line 2.

**Cost, permission or destructive warning** — none. The declared block is read only.

#### A2. An `args:` key the workflow does not accept is refused on its own dotted path

Traces to: `aidw/chain_registry.py` (`_check_args_keys`), task prompt requirement 3,
`docs/chain-contract.md` §4.2, and `build-results.md`'s row for
`::test_an_args_key_the_workflow_does_not_accept_is_refused`.

**Prerequisites** — A0 pasted. `phase` is a real `prompt.run()` keyword but **not** one of
`implement.run()`'s — that is the point of the case.

**Command(s) or steps** — run from the repository root:

```bash
uv run python - <<'PY'
# A0's imports and WORKFLOWS mapping go here.
chains = {
    "deliver": {
        "steps": [{"id": "impl", "workflow": "implement", "args": {"phase": "07"}}]
    }
}
loaded, issues = load_chains(
    TargetConfig(schema_version=2, chains=chains), workflows=WORKFLOWS
)
print("<not loaded>" if loaded is None else sorted(loaded))
for issue in issues:
    print(issue.level, "|", issue.source)
    print(issue.message)
PY
```

**Expected observable result** — `<not loaded>` followed by exactly one issue: level
`error`, source `chains.deliver.steps[0].args.phase` (the key's own path, never
`chains.deliver.steps[0].args`), and a message naming the step id `impl`, the key `phase`,
and the full accepted set of `implement.run()` — `from_stage`, `parallel`, `pr`, `resume`,
`strict`, `task_prompt_path`.

**How to tell pass from fail** — pass = exactly one issue, `error` level, `source` ending in
`.args.phase`, the message containing `` `phase` `` and `` `implement.run()` accepts ``,
and the loaded mapping absent. Fail = zero issues (the key silently accepted — the
`TypeError`-mid-chain failure this task exists to prevent), a second issue, or a source of
`…steps[0].args`.

**Cost, permission or destructive warning** — none.

#### A3. Each engine-supplied key is refused; a gate parameter names the `gates:` key

Traces to: `ENGINE_SUPPLIED`/`GATE_PARAMETERS`, `docs/chain-contract.md` §4.2's exclusion
paragraph, design §17 Z42/Z43, and `build-results.md`'s rows for
`::test_each_engine_supplied_arg_is_refused_in_its_own_issue` and
`::test_a_gate_parameter_review_does_not_declare_is_still_refused`.

**Prerequisites** — A0 pasted. Note which workflow declares each name: `review.run()`
declares `skip_gates`? **No** — `review` declares `approve_all` but not
`skip_gates`/`deny_gates`/`gate_default`, which is exactly why the intersection case (A4)
exists.

**Command(s) or steps** — run from the repository root:

```bash
uv run python - <<'PY'
# A0's imports and WORKFLOWS mapping go here.
cases = [
    ("implement", {"repo": "owner/name"}),     # a root
    ("fix", {"dry_run": True}),                # an invocation flag
    ("review", {"skip_gates": "x"}),           # a gate parameter review lacks
    ("implement", {"approve_all": True}),      # a gate parameter implement has
]
for workflow, args in cases:
    chains = {"deliver": {"steps": [{"id": "s0", "workflow": workflow, "args": args}]}}
    loaded, issues = load_chains(
        TargetConfig(schema_version=2, chains=chains), workflows=WORKFLOWS
    )
    key = next(iter(args))
    print(f"{workflow}/{key}: loaded={loaded is not None} issues={len(issues)}")
    for issue in issues:
        print("   ", issue.source, "| gates: named =", "`gates:`" in issue.message)
PY
```

**Expected observable result** — four blocks, each with `loaded=False issues=1`, each source
`chains.deliver.steps[0].args.<key>`, and `gates: named` true for `skip_gates` and
`approve_all` and false for `repo` and `dry_run`. The messages for `repo` and `dry_run` say
the name is engine-supplied (roots resolved by the engine; `dry_run`/`stream` belong to the
invocation); the messages for the two gate parameters point at the step's `gates:` policy as
the owning channel.

**How to tell pass from fail** — pass = every line reads `loaded=False issues=1`, every
source ends in `.args.<key>` for that case's key, and the `gates:` flag is `True` exactly for
the two gate parameters. Fail = a `loaded=True` (an engine-supplied key accepted — it could
set a gate outcome or record a `succeeded` step for a run that never happened), a lost or
duplicated issue, or a `gates:` pointer on `repo`/`dry_run`.

**Cost, permission or destructive warning** — none.

#### A4. The intersection: `review` needs no special case

Traces to: `_accepted_args`'s subtraction, design §17 Z43(b), `docs/chain-contract.md` §4.2,
and `build-results.md`'s row for
`::test_a_gate_parameter_review_does_not_declare_is_still_refused`.

**Prerequisites** — A0 pasted.

**Command(s) or steps** — run from the repository root:

```bash
uv run python - <<'PY'
# A0's imports and WORKFLOWS mapping go here.
chains = {
    "deliver": {
        "steps": [
            {"id": "rev", "workflow": "review", "args": {"pr": 7, "skip_gates": "x"}}
        ]
    }
}
loaded, issues = load_chains(
    TargetConfig(schema_version=2, chains=chains), workflows=WORKFLOWS
)
print("<not loaded>" if loaded is None else sorted(loaded))
for issue in issues:
    print(issue.source)
    print(issue.message)
PY
```

**Expected observable result** — `<not loaded>` and exactly one issue on
`chains.deliver.steps[0].args.skip_gates`, naming step id `rev` and the full accepted set of
`review.run()` — `force_model`, `pr`, `strict`. No second issue and no `review`-specific
branch is exercised.

**How to tell pass from fail** — pass = one issue whose message contains `force_model`,
`pr` and `strict` and whose source is the `.args.skip_gates` path. Fail = a pass
(`loaded` printed) or an issue naming a set that includes `repo`, `aidt`, `workspace`,
`approve_all`, `dry_run` or `stream` — that would mean the subtraction stopped applying.

**Cost, permission or destructive warning** — none.

#### A5. A missing `workflows` entry raises; a renamed workflow stays an `Issue`

Traces to: `_workflow_run` (the module's one raise site), task prompt requirement 5 and its
precedence note, design §17 Z43(d), and `build-results.md`'s rows for
`::test_a_declared_workflow_absent_from_the_injected_mapping_raises` and
`::test_the_missing_mapping_raise_is_eager_but_a_renamed_workflow_is_an_issue`.

**Prerequisites** — A0 pasted. The first snippet deliberately injects a mapping missing
`review`; the second injects an empty mapping and a **non-registry** workflow name.

**Command(s) or steps** — run from the repository root, twice:

```bash
uv run python - <<'PY'
# A0's imports and WORKFLOWS mapping go here, then drop one name:
partial = {name: module for name, module in WORKFLOWS.items() if name != "review"}
chains = {"deliver": {"steps": [{"id": "rev", "workflow": "review", "args": {"pr": 7}}]}}
load_chains(TargetConfig(schema_version=2, chains=chains), workflows=partial)
PY
```

```bash
uv run python - <<'PY'
# A0's imports only; the mapping is deliberately empty.
from aidw.chain_registry import load_chains
from aidw.config import format_issues
from aidw.target_config import TargetConfig
chains = {"deliver": {"steps": [{"id": "x", "workflow": "assess"}]}}
loaded, issues = load_chains(
    TargetConfig(schema_version=2, chains=chains), workflows={}
)
print("<not loaded>" if loaded is None else sorted(loaded))
print(format_issues(issues))
PY
```

**Expected observable result** — snippet 1 ends in an uncaught `ChainFieldError` traceback
whose message names `review`, `` `chains.deliver.steps[0].workflow` `` and says the injected
mapping "does not provide" it. Snippet 2 prints `<not loaded>` and one `error:` line on
`chains.deliver.steps[0].workflow` saying the name must be a registered workflow — **no
traceback**, because the non-`DEFAULTS` refusal fires before the mapping lookup.

**How to tell pass from fail** — pass = snippet 1 raises `ChainFieldError` (not `Issue`,
not `KeyError`) and snippet 2 exits 0 with exactly one formatted issue. Fail = snippet 1
returns an issue instead of raising (a caller bug silently treated as config), snippet 1
raising bare `KeyError`, or snippet 2 raising `ChainFieldError` for the renamed workflow.

**Cost, permission or destructive warning** — none. Snippet 1 exits non-zero by design; do
not chain it with `&&` into later steps.

### Group B — the repo's gate tooling

#### B1. The recorded gates re-run and reproduce their recorded outcomes

Traces to: `build-results.md`'s top-level verification table and `AGENTS.md` "Gates — run
exactly these, and only these".

**Prerequisites** — `uv` installed; run from the repository root on `07-C3.2`; no
credentials needed (these gates do not call GitHub or any model). A dirty working tree is
expected on this branch and is one of the doctor warnings the build results record.

**Command(s) or steps** — in this order:

```bash
uv sync --frozen
uv run --frozen pytest
uv run --frozen aidw doctor
uv run --frozen aidw agents validate --strict
uv run --frozen aidw prompts check
git diff --check
```

Optionally narrow the suite to the task's own module, as the task prompt's Done-when does:

```bash
uv run pytest tests/test_chain_registry.py tests/test_design_doc.py
```

**Expected observable result** — the build results record: `Checked 19 packages` for the
sync; `2924 passed` for the full suite; `25 checks: 0 failed, 2 warning(s)` for doctor (the
`git` dirty-tree and `mcp config` warnings, both pre-existing); `11 agent config(s): 0
error(s), 0 warning(s)`; `resolved repo prompts: 0 error(s), 0 warning(s)`; no output from
`git diff --check`. The narrowed run's count is **not** recorded — any number you see is a
new observation.

**How to tell pass from fail** — pass = every command exits 0 and the pytest summary reports
`0 failed`; doctor's `failed` count is `0` with exactly the two named warnings. Fail = any
non-zero exit, a new doctor warning beyond `git`/`mcp config`, or any pytest failure. A
different passing test count is not by itself a failure (the suite may have grown), but it
is a **new** result, not a reproduction of the recorded one.

**Cost, permission or destructive warning** — none. `uv sync --frozen` must not modify
`uv.lock`; if it does, that is a stale-lock build failure, not something to accept. Note
that the full suite is documented as taking roughly a minute on the recording machine.

#### B2. Lint

**Prerequisites** — none.

**Command(s) or steps** — **none to run. This row is an honest blank.** `build-results.md`
records the Lint row as **`unverified`** because this repository configures no lint,
formatter or type-checker (`AGENTS.md`: "`pytest` is the only verification"), so there is no
command to run.

**Expected observable result** — not applicable; there is no tool.

**How to tell pass from fail** — not applicable. Adding a linter to satisfy this row would
change the repo's gate set, which is out of scope for this task and for this guide.

**Cost, permission or destructive warning** — none.

### Group C — documentation surface

#### C1. The `design.md` §17 row `Z43` is present and records the implementation

Traces to: the changed file `design.md` (one appended row) and `build-results.md`'s Files
Changed table.

**Prerequisites** — the branch checked out. No service, no credentials.

**Command(s) or steps** — from the repository root:

```bash
git diff --name-only
grep -n '^| Z43 ' design.md
```

**Expected observable result** — `git diff --name-only` lists exactly `aidw/chain_registry.py`,
`design.md` and `tests/test_chain_registry.py` (plus untracked files under
`docs/implementation-results/07-C3.2/`, which `git status` shows, not `git diff`). `grep`
prints one matching line: a `Z43` row citing `07-C3.2`, `design §§8.6, 12.2, 17`,
`docs/chain-contract.md` §4.2 and naming `aidw/chain_registry.py`,
`tests/test_chain_registry.py` and `design.md`.

**How to tell pass from fail** — pass = three tracked changed files and exactly one `Z43`
row. Fail = a fourth tracked source/test file, a missing `Z43` row, or more than one `Z43`
row (a duplicated id). `tests/test_design_doc.py` (part of B1's suite) is the automated half
of this check.

**Cost, permission or destructive warning** — none.

### Surfaces with no scenario (no evidence in the change)

- **Custom CLI/TUI commands** — none. `build-results.md` and the task prompt both state
  C3.3 (`aidw run --list`, typed `--set`) and C3.4 (doctor chain validation) are explicit
  non-goals, so this branch adds no subcommand, flag or exit code to exercise. Inventing one
  here would be fabricating a surface.
- **Browser UI flows** — none. No changed file touches a browser surface.
- **External actions (cloud provider, for example AWS)** — none. The change is a pure,
  I/O-free validator (`aidw/chain_registry.py`'s docstring: "No I/O, no subprocess"), and no
  changed file names a provider, bucket, role or ARN.

## 3. Teardown

The procedures above are read-only, so this section is short but not empty:

- **Files** — none are created inside the repository. Every snippet is fed to `uv run python
  -` on stdin; if you pasted one into a scratch file outside the tree (for example
  `/tmp/c32-check.py`), delete it.
- **Target-repo config** — no `aidw/config.yaml` is written or edited by any scenario. If you
  improvised one to load a chain from disk, delete it and restore `git status` to what it was
  before you started.
- **Branches, worktrees, fixtures, seed data** — none are created. Do not create a branch for
  this guide; the delivery stage owns branches and pull requests.
- **Deployed resources** — none. Nothing here deploys, starts or stops a service.
- **Environment variables** — none are set by any scenario; unset any you exported by hand.
- **Recorded run state** — `uv run --frozen pytest` and `uv run --frozen aidw doctor` write
  no repository state they do not already write on any run; `runs/` and `.aidw/` are
  machine-local and must not be committed. Check `git status --short` at the end and expect
  only the three tracked modifications plus the untracked files under
  `docs/implementation-results/07-C3.2/` that this workflow itself wrote.
- **Gate records** — if you recorded a gate with `aidw gate run …`, that record is yours for
  this session only; it is not this guide's to clean up, and it must not be committed.

## 4. Could not be exercised in this environment

- **A real `aidw` exit code for an `args:` refusal.** `load_chains` has no production caller
  on this branch (`build-results.md` and `preflight.md` F8 both record this; C3.4 adds the
  doctor caller and C4.2 the engine caller). The refusals are therefore observable only by
  calling the loader directly, as in Group A. A human with a tree containing C3.4 or C4.2
  could observe the exit-2 path; this branch cannot.
- **A chain declared in a real target repo's `aidw/config.yaml` and run end-to-end.** Same
  reason: no CLI path loads `chains:` and dispatches a step yet. A guide that showed
  `aidw run --list` or an `aidw` exit code here would be inventing the C3.3/C4 surfaces the
  task explicitly defers.
- **Any cloud-provider (for example AWS) action, deployed stack or browser flow.** The change
  touches none of them and no changed file names a provider resource, so there is nothing
  honest to exercise. No credentials or spend are involved anywhere in this guide.
- **The Lint row.** Recorded `unverified` in `build-results.md` with its reason ("this repo
  configures no lint, formatter or type-checker; there is no command to run"). It stays
  unverified here; the guide does not substitute a tool.
- **Per-file pytest counts.** Recorded as **not separately counted**: the task-scoped
  `tests/test_chain_registry.py` / `tests/test_design_doc.py` selection was exercised by the
  single full-suite invocation, and no second run was bought. If you run B1's narrowed
  command you are producing a new result, not reproducing a recorded one.
- **Reproduction of the recorded gate outputs on a different machine.** The build results
  record one machine's tree (`f93bc3ce5770`) and timestamps; package counts, warning lists
  and suite duration will differ elsewhere. Only "0 failed / 0 errors" is the transportable
  claim.
