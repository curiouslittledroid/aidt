## 4. Architecture

```
        ┌──────────────────────────── aidw CLI (Typer) ────────────────────────────┐
        │ prompt | implement | review | fix | approve-followups | run | tasks      │
        │ worktree | agents | exec | runs | gate | prompts | config | doctor       │
        └───────────────┬──────────────────────────────────────────────────────────┘
                        │
             ┌──────────▼──────────┐   resolves the three roots once:
             │ paths.py            │   ToolkitPaths · TargetRepo · WorkspacePaths
             └──────────┬──────────┘
                        │
             ┌──────────▼──────────┐   config-driven plan (target overlay applied)
             │ stage_registry.py   │   workflow definitions, stage ids, loops
             └──────────┬──────────┘
                        │
   ┌────────────────────▼─────────────────┐
   │ Workflow modules                     │  prompt/implement/review/fix/approve/run
   └──┬───────┬────────┬─────────┬────────┘
      │       │        │         │
 ┌────▼───┐ ┌─▼─────┐ ┌▼───────┐ ┌▼────────────┐
 │state.py│ │gates.py│ │lock.py │ │verification.py│  run state, HITL, one-run-per-worktree lock,
 │        │ │ HITL   │ │        │ │ E4.8 gate reuse│  content-tree gate outcomes
 └────────┘ └────────┘ └────────┘ └──────────────┘
                        │
             ┌──────────▼──────────────────────┐
             │ runner.py · stage_registry.py   │  plan → render → run → record
             │ config.py · agents.py · prompts.py │  agent configs, Pi argv, prompt rendering
             └──────────┬──────────────────────┘
                        │
             ┌──────────▼─────────┐    ┌──────────────────────────────────┐
             │       pi.py        │───▶│ pi (subprocess, --mode json)      │
             │  invoke/capture    │    └──────────────────────────────────┘
             └──────────┬─────────┘
                        │
   ┌────────────────────▼──────────────────┐   ┌────────────────────────────────────┐
   │ git.py · github.py · findings.py      │──▶│ bundled review-followup scripts     │
   │ verdict.py · cost.py · report.py      │   │ + read-only `gh` reads              │
   └───────────────────────────────────────┘   └────────────────────────────────────┘
```

Module map (`aidw/`):

| Module | Job |
|---|---|
| `paths.py` | `ToolkitPaths`, `TargetRepo`, `WorkspacePaths`; state-root and slug resolution; runner-provided environment variable names. |
| `layout.py` | The workspace-layout guards: bare target, clone-of-a-worktree, state root inside a working tree (§9.1). |
| `config.py` | Agent-config loading, validation, target override directory. |
| `target_config.py` | Target-config loading, layered resolution with provenance, compatibility, path classification, config identity. |
| `stage_registry.py` | The default workflows as data: stage ids, loop descriptors, parallel groups, plan expansion. |
| `prompts.py` | Prompt rendering, frontmatter stripping, repo-convention injection. |
| `agents.py` | Agent → Pi argv rendering. |
| `pi.py` | Pi subprocess invocation, JSONL capture, result parsing. |
| `runner.py` | The stage primitive (plan → resolve prompt → run → record) and `--dry-run` plans. |
| `state.py` | Run state read/write, resume, stage/gate/gate-outcome bookkeeping. |
| `lock.py` | One-run-per-worktree cross-process lock in the state root. |
| `git.py` | Git safety checks, branch/worktree primitives, PR helpers. |
| `github.py` | Read-only `gh` wrappers around the bundled Python scripts, plus the frozen-contract config handoff (§7.2). |
| `gates.py` | Human-in-the-loop prompts and skip recording. |
| `roadmap.py` | Roadmap parsing against the configured directory and glob (§11). |
| `verdict.py` | Deterministic `Approve` / `Request changes` / `Blocked` parsing. |
| `findings.py` | Strict findings-manifest parsing and rendering. |
| `inventory.py` | Toolkit-default and target-resolved prompt/script inventory checks. |
| `verification.py` | Content-tree identity and gate-outcome citation (`aidw gate`). |
| `cost.py`, `report.py`, `log.py`, `progress.py` | Pricing-gap check, stage reporting, run log, live progress. |
| `doctor.py` | Environment, root, layout, config, compatibility and inventory checks (§12.4). |
| `cli.py` | Typer app, target selection, exit codes (§14). |

**Data flow of one stage**

1. The workflow resolves the target config, then the stage definition, agent and prompt from
   the registry plus the target's overlay (§12.1–§12.3).
2. `runner.resolve_prompt` resolves the prompt file: explicit stage path, then the target's
   `aidw/prompts/` shadow, then the toolkit default, then an error (§12.3).
3. `prompts.py` loads it, strips YAML frontmatter, substitutes `$1..$n`, and appends the target
   repo's conventions where the prompt takes them.
4. `config.py`/`agents.py` build the Pi argv (`--provider`, `--model`, `--thinking`, `--tools`,
   system-prompt flags, `--session-id` when sharing) with `cwd` = the target worktree.
5. `pi.py` runs Pi non-interactively with the rendered message on stdin, tees stdout to
   `<run-dir>/stages/<stage>.jsonl`, and captures the final assistant message.
6. The workflow parses the result (verdict, artifact paths), runs the stage's postcondition if
   it declares one, and writes the stage and gate records to `state.json`.
7. Cross-agent handoffs are written as files under `<run-dir>/artifacts/` and passed on as
   variables or as absolute paths (§8.3, decision O1).

---

## 5. Agent configuration

### 5.1 Schema

One YAML file per agent under the **toolkit's** `agent-configs/`. Validated on load by
`config.py` (PyYAML + explicit checks; no pydantic).

```yaml
# agent-configs/implementer.yaml
id: implementer                       # required, unique, must match filename stem
description: Implements a task prompt as code plus module contract/property tests.

provider: openrouter                  # required; passed to pi --provider
model: <provider/model-slug>          # required; passed to pi --model
thinking: medium                      # off|minimal|low|medium|high|xhigh|max

system_prompt:                        # optional
  mode: append                        # append | override | none   (default: append)
  file: agents/implementer/SYSTEM.md  # required when mode != none; toolkit-relative

agents_md: agents/implementer/AGENTS.md  # optional context file; toolkit-relative

tools:                                # allowlist; deny-by-default
  - read
  - bash
  - write
  - edit

skills: []                            # -> repeated --skill <path>          (toolkit-relative)
extensions: []                        # -> repeated --extension <path>      (toolkit-relative)
prompt_templates:                     # -> repeated --prompt-template <path> (toolkit-relative)
  - prompts
mcp_config: ../.mcp.json              # optional -> --mcp-config <path> (toolkit-relative; an
                                      # extension-registered flag, not Pi's own — §17 Z24)
cwd: .                                # relative to the TARGET repo root; default the target root
env: {}                               # extra environment variables for the subprocess
session: shared                       # fresh | shared  (see §5.3)
timeout_seconds: 3600                 # required
max_cost_usd: null                    # optional ceiling; run aborts when exceeded (best-effort)
output: json                          # json | text  (default json)
```

Path resolution is the two-root rule of §3.1 in miniature: **`cwd` is target-relative**;
`agents_md`, `system_prompt.file`, `mcp_config`, `skills`, `extensions` and `prompt_templates`
are **toolkit-relative**; absolute paths are used as-is.

**A target repo may override agent configs globally** (D12, decision N1): the resolved
`paths.agent_configs_dir` (default: unset — deliberately not defaulted) names a directory of
`*.yaml` files, loaded **after** the toolkit's and shadowing **by id**. Un-overridden toolkit
ids still load, a brand-new id is additive and is a legal `agent:` target, an empty directory
equals the toolkit defaults, and a named-but-missing directory is an error (exit 2). Precedence
is **per-stage override > global override directory > toolkit default**, for that stage's
invocation only.

### 5.2 Tool allowlist semantics (deny-by-default)

- `tools` is the **only** tool field. There is no deny list.
- Passed to Pi as `--tools <comma-separated>`.
- An empty or omitted `tools` list means the agent gets **no** built-in, extension, or custom
  tools: the wrapper passes `--no-tools`.
- A reviewer that must not mutate the tree simply omits `write`/`edit`; that is the
  enforcement mechanism over Pi's **built-in and extension** tools, not a prompt instruction.
  MCP reach is a server-side matter and is not covered by it (§17 Z24).
- **`tools` does not gate MCP tools** (§17 Z24). Pi keeps MCP tools when a `--tools` allowlist
  is passed — since Pi 1.0.4 an MCP tool is removed from the selection only when an allowlist
  entry begins `mcp__` — and an MCP tool's reach is set by its server's `exposure`
  (`codemode` by default, `deferred`, `direct`, `hidden`), with Pi auto-activating
  `codemode`/`tool_search` for a connected server of that exposure. A stage can therefore call
  every tool of a configured server without naming one in `tools`. Only an **empty** `tools`
  (`--no-tools`) removes MCP tools; `--exclude-tools 'mcp__*'` and `--no-mcp` would too, but
  AIDW passes neither and has no config key for them.
- **`mcp_config` is not what makes a server reachable, and `--mcp-config` is not Pi's flag.** A
  stock Pi rejects `--mcp-config` as an unknown option (verified on 1.5.2); only a
  user-installed extension that registers it (e.g. `pi-mcp-adapter`) accepts it. Servers reach
  a stage from `~/.pi/agent/mcp.json` and `<target>/.pi/mcp.json`, the latter loaded because
  `build_argv` passes `--approve`, which is Pi's project-trust override. No baseline agent sets
  `mcp_config`.
- Adding an extension/MCP tool name produces a validation **warning** (it is not a known
  built-in), not an error.

Baseline agent tool sets:

| Agent | tools | Rationale |
|---|---|---|
| `task-author` | read, bash, write, edit | writes the task prompt |
| `task-reviewer` | read, bash | read-only review |
| `task-fixer` | read, bash, write, edit | revises a task prompt from review findings |
| `implementer` | read, bash, write, edit | code + contract tests + traceability + architecture docs |
| `tester` | read, bash, write, edit | writes missing tests |
| `recorder` | read, bash, write | runs the gate and writes `build-results.md` |
| `pr-publisher` | read, bash, write, edit | commits/pushes/opens PR; `edit` for doc fixups |
| `code-reviewer` | read, bash | read-only |
| `review-publisher` | bash | delegates to the bundled Python script |
| `review-approver` | bash | delegates to the bundled Python script |
| `fixer` | read, bash, write, edit | implements one approved finding |

### 5.3 Session policy

- `session: fresh` (default for reviewers, recorder, PR publisher, publisher/approver): every
  stage invocation gets a new Pi session id (`--session-id aidw-<run_id>-<agent>-<stage>`),
  giving a clean context. Pi prints a benign ``No project session found with id ...; creating a
  new session`` warning when a session id is new; AIDW treats it as expected, not an error.
- `session: shared` (default for `implementer`): all stages assigned to that agent in one run
  reuse a single session id (`--session-id aidw-<run_id>-<agent>`), so `/impliment-task`,
  `/update-traceability`, and `/update-architecture` share naming and format context — the
  implementation stages need each other's decisions (the traceability stage cites the test
  names the test stage added; the architecture stage keeps the design decisions consistent).
- Reviewer independence is a **model** property, not a session property; a fresh session alone
  is never sufficient (§5.4).

### 5.4 Model routing and validation

The role table maps stages onto agent configs. A target repo may override the *agent* of a
stage (§12.2), but the independence rules below still apply to the effective set.

| Stage | Agent | Role |
|---|---|---|
| P1 task-prompt | `task-author` | authoring |
| P2 task-review | `task-reviewer` | **reviewer ≠ `task-author` and ≠ `task-fixer` model** |
| P2 fixes / reconcile | `task-fixer` | authoring |
| I1 impliment-task | `implementer` | authoring |
| I2 test | `tester` | **reviewer ≠ `implementer` model** |
| I3 update-traceability | `implementer` | authoring (shared session) |
| I4 update-architecture | `implementer` | authoring (shared session) |
| I5 record-implementation-results | `recorder` | cheap/mechanical |
| I8 summarize-implementation-results | `recorder` | cheap/mechanical |
| I9 write-integration-test-guide | `recorder` | cheap/mechanical |
| I7 update-roadmap | `recorder` | cheap/mechanical |
| I6 pr | `pr-publisher` | cheap/mechanical |
| R1 code-review | `code-reviewer` | **reviewer ≠ `implementer` model** |
| R2 review-findings-to-github | `review-publisher` | cheap/mechanical |
| A1 approve-review-followups | `review-approver` | cheap/mechanical |
| F1 fix-next-review-followup | `fixer` | authoring |
| F2/F3 re-review | `tester`, `code-reviewer` | reviewers (rotate models when a second reviewer exists) |

`config.py` validation rules:

1. `id` matches filename; all referenced files exist (respecting the two-root resolution of
   §5.1).
2. Required fields present; `thinking`, `session`, `output` in range.
3. **Independence check:** `task-reviewer.model != task-author.model`,
   `task-reviewer.model != task-fixer.model`, `tester.model != implementer.model`,
   `code-reviewer.model != implementer.model`, and `tester.model != code-reviewer.model`.
   Default: emit a **warning**. With `--strict`, fail.
4. Reviewer agents (`task-reviewer`, `code-reviewer`) must not have `write` or `edit` in
   `tools`; warn, or fail with `--strict`.
5. Every workflow's required agent ids resolve.

Independence is checked at the workflow level too: before running a code review on a fix
branch, AIDT refuses to reuse an agent whose model equals the model that authored the diff,
with an explicit `--force-model` escape hatch that is recorded in state.

### 5.5 System prompt and context files

- Pi's `--append-system-prompt` and `--system-prompt` accept literal text (verified against Pi
  0.85.x, the floor `aidw doctor` enforces). AIDW reads `agents_md` / `system_prompt.file` and
  passes their **contents**, so behaviour does not depend on Pi's path-vs-literal detection.
  Multi-line literal text is supported.
- `agents_md` is always appended (`--append-system-prompt`), in every `system_prompt.mode`.
- `system_prompt.mode: override` replaces Pi's default prompt via `--system-prompt`; `append`
  adds to it; `none` (or an omitted `system_prompt`) adds nothing.
- Repository context files remain enabled by default, so the **target** repo's `AGENTS.md`
  still loads at `cwd` = target root. Set `no_context_files: true` on an agent to disable
  discovery.
- The shipped agent context files (`agents/*/AGENTS.md`) instruct the agent that a `Blocked bash
  command with unapproved operations` tool result is a hard deny and is not retryable: the agent
  does not retry the command or a cosmetic variant of it (reordering, re-quoting,
  splitting, alternative syntax, a rename) and reports it as a blocker naming the denied
  command. The guidance lives in the agent files themselves because prompt text alone does not
  reliably override an agent file's hard rules (§17 Z9/Z20), and
  `tests/test_agent_guidance_neutrality.py` sweeps the whole glob for it.

---

