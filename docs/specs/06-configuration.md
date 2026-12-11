## 12. Configuration, environment, and secrets

### 12.1 The resolved target config

A target repo's tracked configuration is a small `aidw/` folder (EXTRACTION.md §3.4):

```text
<target>/
├── aidw.config.yaml         # optional: pointer relocating the whole convention (§17 Z35)
├── aidw/                    # the default; or <aidw_dir>, when the pointer names one
│   ├── config.yaml          # required if the folder exists
│   ├── conventions.md       # optional: repo stack rules injected into prompts
│   └── prompts/             # optional: repo prompt overrides, by filename
├── AGENTS.md                # the project's system prompt (already loaded by Pi)
└── …
```

`conventions.md` is also where a repo declares its **traceability artefacts** (W1.1, Z13): the
files `I3 update-traceability` maintains, with their drift checks, or the explicit "no artefact to
update" outcome when it has none. That channel (`AGENTS.md` then `aidw/conventions.md`, D16)
reaches `I3` because `update-traceability.md` is one of `CONVENTIONS_PROMPTS` (five since W1.1).
The roadmap is never one of the artefacts a repo may declare: `paths.roadmap_dir` belongs to `I7`
byte-exclusively (§8.2, §17 Z13), so "none" is the correct declaration for a repo with no other
artefact.

`<target>/aidw/` is the default location, never the only one: an optional
`<target>/aidw.config.yaml` declaring the single key `aidw_dir: <dir>` relocates the whole
convention — `<dir>/config.yaml`, `<dir>/conventions.md`, `<dir>/prompts/` and
`<dir>/agent-configs/` — because a half-relocated convention reintroduces the "shadow prompts
inside the package" problem the pointer exists to avoid. There is no fallback to the default
location: a pointer that is malformed, or that names a missing directory or config file, is an
error naming both files (§17 Z35, Z37; the key's type, refusal wording and worked example are
`docs/specs/target-repo-config.md`'s). `<dir>/agent-configs/` then becomes
`paths.agent_configs_dir`'s **default** (`source: default`), so it must exist exactly as a
declared value must, while `<dir>/conventions.md` stays optional — an absent conventions file
is the normal "no conventions yet" state. This repository uses the pointer because its package
**is** `aidw/` (§3.2), so a config at `<target>/aidw/config.yaml` would ship in the wheel.

`config.yaml` is YAML (D11) declaring `schema_version` (required in the file), an optional
`requires_toolkit` PEP 440 pin, and optional `max_revisions`, `require_preflight`, `repo`,
`paths`, `workflows` and `github` sections. `max_revisions` and `require_preflight` sit beside
each other because both steer a workflow's behaviour through the resolver: `max_revisions` is
the `prompt` loop's budget (H8), and `require_preflight` is whether `aidw prompt` requires the
entry's committed planning preflight report (07-C8.3, docs/specs/04-workflows.md §8.1,
docs/specs/08-decisions.md §17 Z80) — a toolkit default of `false`, resolved onto
`ResolvedConfig` so it reaches `config_hash` and `aidw config show`, and never a declared-only
lever. The **normative field names, defaults, worked examples and the marker/label tables**
live in `docs/specs/target-repo-config.md`; the machine-readable contract is
`docs/specs/aidw-config.schema.json`. This design cross-links them rather than restating them —
a second copy drifts from `aidw/target_config.py` and from the schema.

Three rules the design does own, because every consumer depends on them:

- **Layered resolution with per-value provenance.** `resolve_config` merges the toolkit defaults
  under the declared config under per-invocation overrides, and records each value's `source`:
  `override` | `config` | `default` | unset. Declared-ness, never value equality, decides
  `config` — a config that explicitly sets `max_revisions: 3` fingerprints differently from the
  default `3`. `aidw config show` prints every resolved leaf with its provenance and the roots it
  resolved; `aidw config show --json` prints the same object `config_hash` is computed over.
- **Fail closed on anything it cannot understand.** Unknown keys are errors at every object
  level, wrong types name the offending field path, a missing `schema_version` in an existing
  file is an error, and `check_compatibility` refuses a `schema_version` newer than
  `SUPPORTED_SCHEMA_VERSION` or an unsatisfied `requires_toolkit`. All of these are exit 2 before
  any run state, never a silent fallback to defaults.
- **Configured read-paths must exist.** `build_results_template`, `roadmap_dir`,
  `implementation_results_dir` and `agent_configs_dir` are read-paths: a
  resolved path that does not exist is an error naming the field, the path and its provenance
  (`source: default` included). Write-targets (`architecture_dir` today) are the opposite: they
  may legitimately be absent, no read-path check applies, and `ensure_write_targets` is the
  helper that creates an enabled stage's directory and reports a failure per field — it has no
  workflow caller yet, so today absence is a normal state and the writing stage creates what it
  needs. `roadmap_glob` is a pattern and is neither classified nor stat-checked. G1.3's optional
  `paths.specs_dir` is a third case — a path, but neither a read-path nor a write-target: a repo
  whose specs are a root `design.md` legitimately has none, so `validate_paths` never stat's it
  and `aidw doctor` reports its absence (or a missing, non-directory or document-less directory)
  as an advisory `WARN`, never a FAIL.

### 12.2 Stage registry and value overrides (D12/D13)

The stage lists, loops and parallel groups are **data** (`aidw/stage_registry.py`), with the
defaults preserved exactly (stage ids `P1`, `P2`, `I1`–`I9`, `R1`, `R2`, `F1`–`F4`, `A1`) so
existing run artifacts stay readable. A target repo's `workflows:` section overlays them:

- **Core stages** (D13): implement, test, code-review, record, pr, plus Python-owned branch
  setup and the prompt workflow's author stage, and the review publisher and approval stages. A
  core stage may not be removed, reordered, or disabled — each violation is one named error.
- **Repo-optional stages** (D13): traceability (`I3`) and architecture (`I4`). A repo disables
  one with an explicit `enabled: false`; a disabled stage's write-target is not created.
- **Repo-added stages** are allowed, including between core stages. A repo-added stage must
  declare `id`, `agent`, and either `prompt` or a file in `aidw/prompts/`.
- **Stage metadata overrides** (D12, decision N1): a stage entry may set `agent`, `model`,
  `thinking` and `timeout_seconds`, validated on load and honoured by the runner. `model` is a
  **model-only replacement, never a provider switch**. Precedence is per-stage override > global
  agent-config override > toolkit default, for that stage's invocation only; a per-stage override
  is an explicit operator choice recorded in the argv and `state.json`.
- **`parallel_groups`** replaces the one hardcoded safe pair. Every member must exist and must
  not be ordered against another member of the same group.
- **Path-scoped stages** (S1.1/S1.2, decisions Z11/Z12): a stage entry may declare `when_paths`,
  a list of repo-relative path prefixes, and a stage whose registry definition carries
  `when=paths-changed` (`I3`, and `I4`) runs only when the run's change set touches one of
  them. The list is optional and normalised on load (sorted, deduped,
  `verification.normalise_ignore`'s rule — `./docs/x` and `docs/x/` are one prefix). `I3` has no
  registry default, so an **absent or empty** list leaves it **unconditional**. `I4`'s default is
  the literal `docs/architecture`, and a repo-declared list **replaces** it (never merges), so an
  absent key keeps the default and an explicit `[]` is the only empty/effective-unconditional set
  (which `aidw doctor` warns about for `I4`). The token is one of the two the expander cannot
  resolve, so it is carried onto the planned stage exactly as `evidence-green` is, together with
  the registry default: the plan keeps the stage in position and the workflow decides before
  `run_stage`.

### 12.3 Prompt resolution (D14)

Per prompt, per stage, highest precedence first:

1. the stage's explicit `prompt:` path in the target config (target-relative when relative);
2. a same-named file in `<target>/aidw/prompts/` (filename shadowing);
3. the toolkit default `<toolkit>/prompts/*.md`;
4. failure — an unknown stage id or an unresolvable required prompt is an error, never a silent
   skip. A declared-but-missing explicit path does **not** fall through to 2–3.

`aidw prompts list` prints the inventory with each prompt's provenance, and `aidw prompts check`
verifies it: every required prompt resolves, nothing references a foreign prompt tree, and every
script-invoking prompt locates its script through `AIDW_SCRIPTS_DIR`.

### 12.4 Environment and secrets

Environment variables AIDW reads (all optional):

| Variable | Meaning |
|---|---|
| `AIDW_REPO` | Target repo root; used when `--repo` is absent. |
| `AIDW_STATE_DIR` | State-root base, overriding the workspace/`~` tiers (§9.1). |
| `AIDW_GATE_DEFAULT` | `deny` restores the strict gate prompt; `--gate-default` wins. |
| `AIDW_NONINTERACTIVE` | Non-interactive gate handling (unapproved gates fail closed). |
| `AIDW_SCRIPTS_DIR` | Runner-provided absolute path to the toolkit's `prompts/scripts` — how a prompt finds a bundled script. |
| `AIDW_REVIEW_FOLLOWUP_CONFIG` | Runner-provided JSON handoff of `github.markers`/`github.labels` to the bundled scripts (§7.2). |
| `AIDW_PUBLISH_REPORT` | Runner-provided directory the bundled publisher writes its machine-readable publish record to (`<manifest stem>.report.json`); `review` reads it back for the run state (docs/specs/04-workflows.md §8.3, decision Z101). Unset means the publisher writes none. |
| `AIDW_RUN_ID`, `AIDW_STAGE` | Runner-provided run/stage identity for `aidw gate run` inside a stage. |

Secrets/credentials are **never** stored in the toolkit or in the target repo: Pi provider
credentials come from Pi's own auth store or environment (`pi auth`), GitHub from `gh auth`, and
any cloud profile from the environment the operator exports.

`aidw doctor` validates: python and uv, `pi` on PATH and above the enforced Pi floor, `gh`
presence and authentication, `gh`'s sub-issue support (the review-followup scripts read native
`subIssues`/`parent` fields and create children with `--parent`, so an older shadowed `gh` is a
`FAIL`, not a warning), `git` ≥ 2.31, the resolved toolkit/target/workspace/state roots, the
workspace layout guards, the target config and its compatibility, the prompt and agent-config
inventories, the toolkit version, and the optional Archify and `.mcp.json` amenities. A target
repo is optional: the environment checks run before target resolution, so `aidw doctor` outside a
repository still reports them.

### 12.5 Distribution, version, and compatibility (D9/D10)

- The toolkit is installed once: `uv tool install git+…@<tag>` primary, `uvx --from … aidw`
  secondary. Nothing is vendored into a target repo, and the toolkit version is recorded in
  every run's `state.json` (`toolkit_version`, §9.2), so a run can be explained after the fact.
- `aidw --version` (and `aidw version`) prints `aidt {aidw.__version__}` from the package, and
  works outside any repository — it resolves no target.
- Semver the toolkit. A target repo may pin `requires_toolkit: ">=1.2.0"`; the toolkit refuses to
  run when the pin is unsatisfied (`aidw.target_config.check_compatibility`), and `aidw doctor`
  reports the verdict on one named `compat status` line. The refusal names the pin, the toolkit's
  version, and how to fix either side.
- The bump-and-tag procedure — the three lockstep version edits, the annotated tag, verification
  from a clean tool venv, and a target repo's pin/upgrade steps — is `docs/releasing.md` (E8.5).
  This design deliberately does not duplicate it.

---

## 13. Git and GitHub safety

`git.py` enforces:

- `implement` and `fix` must operate on the task branch's worktree, never the base branch; a
  missing worktree is a refusal with the exact `git worktree add` command.
- Worktree creation/removal is Python-owned (`aidw worktree add|list|remove`), never an agent's;
  removal refuses a dirty tree or an unmerged branch unless `--force` is explicit.
- `aidw prompt` requires a clean control worktree on the base branch (§8.1).
  `implement`/`review`/`fix` deliberately run against a tree that may be dirty — the implement
  chain accumulates its change set uncommitted until the PR stage commits it — so their guard is
  the per-worktree run lock (§9.1), not a cleanliness test.
- AIDT never runs `git reset --hard`, `git clean`, `git checkout -- .`, force-push, or merge.
- AIDT preserves unrelated user changes and never broadens `git add` beyond the run's owned paths;
  the documented `git add -A` has exactly **two** owners, and both are executed by the
  `pr-publisher` agent, not by Python: `implement`'s `I6 pr` (the task's whole accumulated change
  set) and `fix`'s `F5 commit-and-push` (§8.4), which publishes a converged fix run's changes only
  when that run closed an issue — a dirty tree with nothing closed is skipped, never committed,
  so unowned dirt is not swept into somebody else's commit.
- A Python commit point may widen its **owned path set** but never its committer: this run's
  single commit carries the reviewed prompt (§8.1), and `aidw preflight`'s carries exactly the
  preflight report, the roadmap phase file and the spec files the report's own `## Coverage`
  dispositions cite (§8.8) — nothing else, and any other dirty path is an exit-3 refusal, so
  AIDW never commits a path it cannot attribute to the report.

`github.py` only:

- reads PR/issue state via `gh` (read-only, structured JSON),
- invokes the bundled `publish_review_followups.py` and `review_followup.py` for writes,
  including the `approve` subcommand that the approval prompt uses,
- serializes the frozen `github.markers`/`github.labels` leaves into the scripts' one
  environment-variable handoff (§7.2), so an agent-invoked script and a Python-invoked script
  cannot disagree about which marker to search for.

It never calls `gh issue create`, `gh pr comment`, or `gh api` with a mutating method directly.
The marker/label freeze and its exact-match semantics are §7.2's contract; renaming a literal is
a migration, not an edit.

---

## 14. CLI reference

```text
aidw --help
aidw --version
aidw version
aidw doctor

# workflows
aidw preflight <phase> <epic> <task> [--resume] [--strict] [--dry-run]
aidw prompt    <phase> <epic> <task> [--resume] [--from <stage>] [--from-prompt <path>]
              [--require-approval] [--yes]
              [--no-fetch] [--allow-incomplete-prereqs] [--max-revisions <n>] [--skip-gates ...]
              [--deny-gates ...] [--gate-default approve|deny] [--strict] [--dry-run]
aidw implement <task-prompt-path> | <phase> <epic> <task>
              [--pr <n>] [--resume] [--from <stage>] [--parallel]
              [--yes] [--skip-gates ...] [--deny-gates ...] [--gate-default approve|deny]
              [--strict] [--dry-run]
aidw review    --pr <n> [--yes] [--strict] [--dry-run] [--force-model]
aidw fix       --pr <n> [--max-iterations N] [--fix-batch N] [--yes] [--skip-gates ...]
              [--deny-gates ...]
              [--gate-default approve|deny] [--strict] [--dry-run] [--force-model]
aidw approve-followups --pr <n> [--yes] [--skip-gates ...] [--deny-gates ...]
              [--gate-default approve|deny] [--strict] [--dry-run]
aidw run       --list [--json]
               | <chain> [--set k=v ...] [--resume] [--from <step-id>] [--dry-run]

# target repo and workspace
aidw worktree  add <branch> [--base <branch>] | list [--json] | remove <branch> [--force]
aidw config    show [--json]

# inspection and primitives
aidw tasks     [--todo] [--phase NN] [--epic X] [--show "<phase> <epic> <task>"] [--next] [--validate]
aidw agents    list | show <id> | validate [--strict]
aidw exec      --agent <id> --prompt <name|path> [--var ...] [--workflow <label>]
               [--label <label>] [--strict] [--dry-run]
aidw runs      summary
               | stats --by model|day|workflow [--metric cost|tokens|duration|all]
               [--since <date>] [--until <date>] [--repo <slug>] [--json]
               | failures [--reason <r>] [--since <date>] [--until <date>] [--json]
               | sync [--full]
               | list [--json] | show <run-id> [--json] | resume <run-id>
               `stats`'s `--repo <slug>` is `runs`'s own redeclared option — a repo slug,
               not a path — and `list`/`show`/`resume`/`failures`/`sync` refuse it with the
               exit-2 usage error naming the global placement; `--reason` takes one taxonomy
               reason and is that same exit-2 usage error otherwise, and `sync` is text-only
               (docs/specs/run-observability.md §6.2, §17 Z109)
aidw dashboard [serve [--host 127.0.0.1|0.0.0.0] [--port 8000]]
               no action opens the TUI and requires the `tui` extra; `serve` is the HTTP
               view, and any other action is the exit-2 usage error naming the expected set
               (docs/specs/run-observability.md §6.3, §6.4)
aidw prompts   list | check
aidw gate      run <key> -- <command> [args...] | list
               run a whole-repo verification gate once per tree; a later stage of the
               same run cites the recorded outcome instead of re-running it (E4.8)
               [--run <run-id>] [--stage <name>] [--base <branch>] [--force]
               [--ignore <prefix>...] [--tail <lines>] [--timeout <seconds>] [--json]
               `run` appends its outcome to `<run_dir>/state.json` under the per-run lock
               `<run_dir>/state.json.lock` (§9.2); `list` reads that file without a lock

# global
--repo <path>   select the TARGET repo (never the toolkit); default cwd, then $AIDW_REPO
--verbose       stream the Pi transcript to the TTY
--retry-transient / --no-retry-transient   retry once on a transient Pi invocation error, or once in a
                                           fresh session when an attempt produced no final message
                                           (default on; off disables both retries)
--progress / --no-progress                 show '.' progress while Pi works
                                           (default: on when stderr is an interactive terminal)
```

The `aidw run` surface is the chain layer's, specified in `docs/specs/chain-contract.md` §11: `--list`
(text, or one JSON object with `--json`) prints every configured chain with its declared inputs,
in declaration order, and `<chain>` takes typed `--set k=v` inputs — the chain name aside,
positional arguments are not accepted — plus `--resume` and `--from <step-id>`, which are
chain-level (a **step id**) and are never forwarded into a workflow, where `--from` names a stage.
§8.6 holds the three invariants the layer preserves.

Every subcommand's `--help` ends with a **Global options** block mirroring `# global` above, and
a global option passed *after* the subcommand — `aidw exec --repo <dir> …` — is a usage error
(exit 2) whose message names the corrected placement (`aidw --repo <dir> exec …`) instead of
Click's bare `No such option`. The global options themselves live on the app callback
(`aidw/cli.py:_main`) and are unchanged. `aidw implement` also accepts the **id form**
`aidw implement <phase> <epic> <task>`: it derives the canonical
`docs/task-prompts/<phase>-<task>-prompt.md` through the same helper `aidw prompt` uses for its
`default_rel` (`aidw.workflows.prompt.canonical_prompt_rel`) and resolves it worktree-first, so
the plan is identical to the path form's; `epic` is accepted for parity with `prompt`/`run` and
is never part of the path, and the single-path form is unchanged. `aidw exec --dry-run` renders
its planned stage `[planned]` (the record's own `state.PLANNED`) rather than `[succeeded]`, while
every workflow keeps its `[succeeded] (planned)` plan line. `aidw runs --help` documents the
run-id grammar `<utc-stamp>-<label>-<workflow>` (§2), and `--resume` prints the adopted run id
**and** the rule that selected it — *the most recent `<workflow>` run for branch `<branch>`* — so
an `implement` adoption is distinguishable from a sibling `exec`/`review` run for the same branch.
`aidw runs resume <run-id>` remains a hint: resuming is the workflow's own `--resume`.

`gate run` is the second writer of `state.json` (H0.1, §9.2): it reloads the run inside the
`<run_dir>/state.json.lock` critical section and appends the outcome, so a stage record the
workflow wrote while the gate command was executing survives it, and the workflow's next
`save()` merges what the subprocess recorded instead of overwriting it. That is what makes
`gate list` and `runs show` report outcomes after the run process has exited, and what lets
`record` and `pr` cite a `test` outcome in one uninterrupted chain. The cite-or-run rule itself
is unchanged.

Exit codes: `0` success/approved, `1` stage or gate failure, `2` usage/config error,
`3` workflow blocked (needs human), `4` preflight/safety refusal. A missing **opt-in extra** is
exit `1` as well — `aidw dashboard` without `tui` prints one stderr line naming the extra and
its install command — because the argv was valid and an unusable environment is not a usage
error (docs/specs/run-observability.md §9, §17 Z112(d)).

---

