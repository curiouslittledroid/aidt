## 1. Purpose and scope

AIDT turns a human-driven, prompt-by-prompt development workflow into scriptable, resumable,
agent-configurable commands. A developer selects a roadmap task, and a wrapper drives one or
more specialised Pi agents through a defined sequence of stages, pausing at human decision
gates and recording every stage, gate and cost.

The workflow groups in scope:

| Group | Command | Stages |
|---|---|---|
| Planning preflight report | `aidw preflight` | P0 preflight, on its own `<phase>-<task>-preflight` branch and PR (no gate: the merged PR is the approval) |
| Task prompt generation + review | `aidw prompt` | author (P1) + bounded review/fix loop (P2, P2 fixes, reconcile) |
| Implementation + PR | `aidw implement` | I1–I9: implement, test, traceability (repo-optional), architecture (repo-optional), record, summarize, integration-test guide, roadmap tick, publish |
| Code review + issue creation | `aidw review` | R1 code review, R2 publish findings as GitHub issues |
| Review-follow-up approval | `aidw approve-followups` | A1 approve, without the fix loop |
| Issue fixing | `aidw fix` | A1 approval + bounded fix/test/re-review loop (F1–F4) |
| Chains | `aidw run` | a target-declared `chains:` block; `chains.example.yaml` is the reference |
| Inspection / primitives | `aidw tasks`, `agents`, `runs`, `prompts`, `config`, `worktree`, `gate`, `doctor`, `exec` | §14 |

The groups were derived from an earlier human-run workflow document that lived in the product
repo AIDT was first used on. That document is **not** part of this toolkit and is not a source
of truth here: the stages, ordering and gates below are AIDT's own design.

### 1.1 Two roots and a state root

AIDT has exactly two roots it operates on plus one it writes state to, and they are never
interchangeable (EXTRACTION.md §3.1):

| Concept | Meaning | Resolved from |
|---|---|---|
| **Toolkit root** | Where the installed toolkit's code, **default** prompts, agent configs, agent context files and `prompts/scripts/` live. Read-only for every workflow. | The installed package location (`aidw.paths.toolkit_root()`, `ToolkitPaths`) — never git, never the target. |
| **Target repo root** | The working tree the workflow operates on: git operations, generated documents, `<target>/aidw/` config, repo prompt overrides. | The working directory by default, then `--repo <path>`, then `$AIDW_REPO` (`TargetRepo.resolve`). |
| **Workspace root** | The folder holding the bare repo and all sibling worktrees. Not itself a git repository. | `dirname(<absolute git-common-dir>)` (`WorkspacePaths.workspace_root`). |
| **State root** | Per-repo run state, run locks and artifact directories. Outside every working tree in the supported layout. | `$AIDW_STATE_DIR`, else `<workspace root>/.aidw/state/<repo-slug>`, else `~/.aidw/state/<repo-slug>` (`WorkspacePaths.state_root`). |

Rules that follow, and that the rest of this document assumes:

- `ToolkitPaths`, `TargetRepo` and `WorkspacePaths` are three **distinct types**, never one
  `root: Path` flag with two meanings. A toolkit-relative path (`agents_md`, a prompt
  template, a bundled script) and a target-relative path (`cwd`, `paths.roadmap_dir`,
  `aidw/prompts/*.md`) must never be swapped (§3.1).
- A target repo with no `aidw/` folder is valid: it gets the toolkit's pure defaults.
- Nothing generated is written into a target repo (§3.3).
- `--repo`, `$AIDW_REPO` and cwd select only the **target**. No flag can point the toolkit at
  a checkout, and the toolkit root is resolvable with no repository at all (§14: `aidw
  --version`, `aidw doctor`'s environment checks).

Worktree layout, worktree creation and the per-worktree run lock are the target-side
consequences of this split; §3.2, §8.1, §8.2 and §9.1 state them where the workflows meet them.

### 1.2 What AIDT must never do

- Never let an agent bypass a gate silently: every skipped gate is recorded in `state.json`.
- Never reimplement GitHub logic: all GitHub reads/writes go through the bundled Python
  scripts (`publish_review_followups.py`, `review_followup.py`) or read-only `gh` calls,
  exactly as the prompts specify.
- Never merge a PR, force-push, `git reset --hard`, `git clean`, or discard unrelated user
  changes. AIDT never merges — that is the delivery pipeline's job.
- Never commit secrets. Never write outside the repository except the state root and Pi's own
  session store.

### 1.3 Non-goals

- **Deployed integration tests.** They need a deployed dev stack and post-CI ordering. A stage
  stub exists in the state model, but no workflow invokes it; the bundled product prompt is not
  wired in. `I9 write-integration-test-guide` (§8.2, §17 Z6) writes a human-run **guide** to
  such a test and runs nothing itself, so the non-goal holds: AIDT writes the recipe, a human
  runs it. A target repo may add a deployed-test stage (§12.2).
- **Optional summary prompts, as a class.** The bundled leftovers remain available as ordinary
  prompts and are not workflow stages. The one deliberate exception is `I8
  summarize-implementation-results` (§8.2), the narrative summary the toolkit's own `implement`
  chain produces; reversing this non-goal for it is decision `Z3` (§17) and scopes to exactly
  that summary.
- **Merging PRs.** AIDT never merges (§1.2).
- **Procedural authoring of roadmap tasks.** AIDT selects existing roadmap tasks; it does not
  invent them (§11).
- **A web UI.** CLI only.
- **Cross-*task* parallelism inside one invocation.** `--parallel` means concurrent *stages*
  inside one task (§8.2). Running several tasks at once is several `aidw` invocations in
  separate workspace locations — a property of the workspace, not of a run.

---

## 2. Concepts and terminology

| Term | Meaning |
|---|---|
| **Toolkit** | This repository's installed form: `aidw/` code plus the default `prompts/`, `agent-configs/`, `agents/` trees, resolved through `ToolkitPaths`. |
| **Target repo** | The git working tree a workflow operates on (`TargetRepo`). Owns its `<target>/aidw/config.yaml`, optional `aidw/conventions.md` and optional `aidw/prompts/` overrides. |
| **Workflow** | One of the registry entries: `prompt`, `implement`, `review`, `fix`, `approve`, plus the `run` chains (§8). |
| **Stage** | One Pi invocation with one prompt and one agent. The atomic unit of work, identified by a stable id (`I1`…`I9`, `P1`, `R1`, `R2`, `A1`, loop ids) so existing run artifacts stay readable. |
| **Stage registry** | The config-driven, data-defined default stage lists and loops (`aidw/stage_registry.py`), which a target repo may override per stage, disable (repo-optional stages only) or extend (§12.2). |
| **Agent** | A named configuration (`agent-configs/<id>.yaml`) bundling model, system-prompt mode, context file and tool allowlist. Resolved from the **toolkit**, shadowable by a target directory of the same shape (`paths.agent_configs_dir`, §5.1). Agents are stateless; a session is their memory. |
| **Run** | One execution of a workflow. Identified by `run_id` (`<utc-stamp>-<task-or-pr>-<workflow>`, so sibling runs of one task are distinguishable in a directory listing) and persisted under `<state root>/<repo-slug>/runs/<run-id>/` (§9.1). |
| **Gate** | A human decision point (§6). Every gate is skippable (`--yes`) and every decision or skip is logged. |
| **Verification gate** | A repo command run once per content tree (`aidw gate run <key> -- <command>`) and recorded in `state.json`, so a later stage cites the outcome instead of re-running it (§9.2). Not to be confused with a human gate. |
| **Artifact** | A file a stage produces or consumes for a cross-agent handoff (task-prompt path, findings manifest, PR number). |
| **Session** | A Pi session (JSONL). Authoring-adjacent stages of one agent in one run share a session; independent reviewers always get a fresh session (§5.3). |
| **Author ≠ judge** | The workflow's model-independence rule, enforced by config validation (§5.4). |
| **Provenance** | Where a resolved config value came from: `default`, `config`, or `override` (§12.1). |

---

## 3. Repository layout

The toolkit repo is self-contained (EXTRACTION.md §3.12). Everything the toolkit needs at
runtime is inside the installed package plus three repo-root sibling directories that ship in
the wheel, and one repo-root **file** ships with them — `chains.example.yaml`, the
copy-paste reference config that nothing in `aidw/` reads (§8.6); everything else is
development-time. `ToolkitPaths` resolves the toolkit assets and
`TargetRepo` resolves the target checkout; they are never interchangeable. R8 applies here:
Nothing generated is written inside the **toolkit** repo or inside a **target** repo.

```text
aidt/                          # repo root; holds every AI developer tool
├── aidw/                      # the importable package (CLI: aidw) — see §4
│   ├── aidw                   # executable entry point (thin shim -> cli:main)
│   └── workflows/             # prompt.py, preflight.py, implement.py, review.py, fix.py, approve.py (plus ladder.py, citations.py)
├── prompts/                   # toolkit DEFAULT prompts (+ scripts/review-followup/)
├── agent-configs/             # default agent configs (a target may shadow them, §5.1)
├── agents/                    # default per-agent AGENTS.md / SYSTEM.md fragments
├── chains.example.yaml        # copy-paste `chains:` reference: the three historical chains (§8.6)
├── aidw.config.yaml           # this repo's pointer: `aidw_dir: docs/aidw` (§12.1, §17 Z35/Z73)
├── docs/
│   ├── aidw/                  # this repo's own tracked convention, behind that pointer
│   │   ├── config.yaml        # schema_version: 2 + the three `chains:` (§17 Z36)
│   │   ├── conventions.md     # repo conventions (D16), relocated out of the package (§3.2)
│   │   └── agent-configs/     # pointer default for `paths.agent_configs_dir`; empty = toolkit defaults
│   ├── history/               # aidw-initial-prompt*.md (D24: historical design inputs)
│   ├── schema/
│   │   └── aidw-config.schema.json   # JSON Schema for the target config (§12.1)
│   ├── roadmap-format.md      # the AIDT roadmap contract (§11)
│   ├── target-repo-config.md  # the target-config contract + worked examples (§12.1)
│   ├── releasing.md           # tag releases, install forms, `requires_toolkit` pins (§12.5)
│   ├── migration/EXTRACTION.md# the extraction plan of record (kept as history)
│   ├── tasks/                 # this repo's own roadmap: AIDT dogfoods its SDLC (D21)
│   ├── task-prompts/          # task prompts produced by `aidw prompt`
│   └── implementation-results/ # per-task build-results docs, plus TEMPLATE.md
├── tests/                     # pytest (§15)
├── fixtures/target-repo/      # a fixture target repo used by the interface tests (§15)
├── design.md                  # this document
├── README.md                  # operator guide
├── pyproject.toml             # uv-managed; hatchling build; `aidw` console script
├── uv.lock
└── .github/workflows/ci.yml   # pytest + doctor on every push and PR
```

Machine-local content is ignored, never committed: `.venv/`, `__pycache__/`,
`.pytest_cache/`, the historical `runs/`, and any `.aidw/` state directory a repo resolves
inside its own tree (the single-checkout case, §9.1).

### 3.1 Two distinct path types

The toolkit root, the target repo root and (in the bare + worktrees layout) the workspace root
are three different things, and AIDT models them as three different types on purpose:

| Type | Answers | Never used for |
|---|---|---|
| `ToolkitPaths` (`aidw/paths.py`) | "where is the installed toolkit's `prompts/`, `agent-configs/`, `agents/`, `prompts/scripts/`?" | target documents, git operations, config reads |
| `TargetRepo` | "which working tree am I operating on, and what is its git base/common dir?" | toolkit assets — there is no `aidt/` inside a target repo |
| `WorkspacePaths` | "where is the bare repo's folder, and where does per-repo state live?" | anything inside a working tree |

Two consequences the code enforces, not just documents:

- A **stage's `cwd` is target-relative**, while its `agents_md`, `system_prompt.file`,
  `mcp_config`, `skills`, `extensions` and `prompt_templates` are **toolkit-relative** (§5.1).
  A prompt-invoked helper script therefore locates itself through the runner-provided
  `AIDW_SCRIPTS_DIR` (an absolute toolkit path), never through a path relative to the
  stage's cwd — which would resolve inside the target repo and fail.
- `aidw/worktree` and the workflows translate a branch into a **target** worktree and then
  re-resolve `TargetRepo` against it, so every stage, `github.*` read, the run lock and
  `state.json`'s `repo_root` agree on one tree (EXTRACTION.md §3.2).

### 3.2 `aidw/` means two things

Inside the **toolkit** repo, `aidw/` is *code*: the Python package behind the `aidw` command.
Inside a **target** repo, `aidw/` is *configuration*: `config.yaml`, optional `conventions.md`,
optional `prompts/`. Same word, two roles, by owner decision (D7 in EXTRACTION.md §2). A
design that says "`aidw/` is X" without the dual role misleads implementers, so every rule
below names which one it means.

### 3.3 Nothing generated is written into a target repo

R8, from EXTRACTION.md §3.1/§3.10, is absolute: no `runs/`, no locks, no caches, no toolkit
scratch files are ever created inside a target repo or inside any worktree. Run state and
locks live in the state root, outside every working tree in the supported layout, so `git
worktree remove` can never delete a live run. The single-checkout case is the one exception in
*mechanism* — there the state root necessarily resolves inside the tree
(`<root>/.aidw/state/<repo-slug>`) — and AIDT **warns** about it in `aidw doctor` rather than
pretending otherwise.

---

