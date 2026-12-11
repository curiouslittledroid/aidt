# FAQ — where do I find that?

> **What this is.** A human-only index for *this* repo: "I know we wrote it down somewhere,
> where?" Plus the short answers and copy-paste commands that keep getting re-derived. It is
> **not** a spec, not a convention, and not part of the documentation stack below.
>
> **Rules of engagement.**
> - If this file disagrees with `docs/specs/`, `AGENTS.md`, or a shipped contract under `docs/`,
>   **they win** — and then fix this file.
> - Agents should not read this as task input. It is a map for the human, not a source of
>   truth. Stage prompts come from `prompts/`, never from here.
> - Keep entries short: a question, a one-line answer, a link, and the command. Anything
>   longer belongs in [`docs/faq/`](docs/faq/).
> - When you learn something, add it here rather than remembering it.

**Contents**

1. [Start here](#1-start-here)
2. [What lives where (document map)](#2-what-lives-where-document-map)
3. [Two names, two roots](#3-two-names-two-roots)
4. [Commonly confused](#4-commonly-confused)
5. [Deep-dive documents (`docs/faq/`)](#5-deep-dive-documents-docsfaq)
6. [Gate and dev commands](#6-gate-and-dev-commands)
7. [Adding to this doc](#7-adding-to-this-doc)

---

## 1. Start here

| If you want to… | Read |
|---|---|
| Understand what this project *is* | [`README.md`](README.md) §top, then [`docs/specs/`](docs/specs/) §1 |
| Change the toolkit | [`AGENTS.md`](AGENTS.md) — conventions, gates, style, "never do" list |
| Know the authoritative design of a behaviour | [`docs/specs/`](docs/specs/) — and its §17 resolved-decisions log for *why* |
| Get oriented in the codebase | [`docs/onboarding-overview.md`](docs/onboarding-overview.md) |
| Know what a stage actually does | [`docs/specs/workflow-stages.md`](docs/specs/workflow-stages.md) — pinned to `aidw/stage_registry.py` |
| Configure a target repo | [`docs/specs/target-repo-config.md`](docs/specs/target-repo-config.md) |
| Cut a release / pin a version | [`docs/releasing.md`](docs/releasing.md) |
| Know which prompt or prompt-class a file is in | [`docs/migration/prompt-classification.md`](docs/migration/prompt-classification.md) |
| Know what a past task actually built | [`docs/implementation-results/`](docs/implementation-results/) — per task id |

---

## 2. What lives where (document map)

| Folder / file | What it is | When I go there |
|---|---|---|
| `docs/specs/` | **Authoritative** design. §17 is the resolved-decisions log (`D2`, `Z15`, …) | Any "how is this supposed to work / why is it like this" question |
| `README.md` | Operator guide: install, workspace bootstrap, workflow walkthroughs, troubleshooting | Running `aidw` against a repo |
| `AGENTS.md` | How to develop *this* toolkit: gates, tests, style, non-negotiables | Before opening a PR here |
| `EXPLICIT-RESOURCES.md` | **Planned, not implemented** future state for skills/extensions/tools/MCP | Only to see where explicit resources are going — do not implement from it |
| `prompts/` | Every prompt AIDT runs. AIDT **never** reads `.pi/prompts/` | Changing stage behaviour |
| `agent-configs/` + `agents/<id>/AGENTS.md` | Agent YAMLs and the agents' shipped hard-rule context files | Changing an agent's model, tools or rules |
| `aidw/` | The toolkit's Python code (CLI, runner, workflows, gates) | Changing the toolkit |
| `scripts/` | Release tooling (`release.py`) | Cutting a tag |
| `docs/specs/workflow-stages.md` | Every stage of every workflow: agent, prompt, variables, conditions, loops, gates | Tracing one run |
| `docs/specs/target-repo-config.md` | The `<target>/aidw/config.yaml` contract, field by field | Writing a target repo's config |
| `docs/specs/aidw-config.schema.json` | The machine-readable form of that contract | Validating an editor setup |
| `docs/specs/roadmap-format.md` | The roadmap format AIDT owns, with the canonical example | Writing or parsing a roadmap |
| `docs/specs/run-observability.md` | The outcome/reason taxonomy, the derived `observability.db` index, the `runs` query + CLI views and the dashboard | Asking where a run count, cost or failure reason comes from, or changing a view |
| `docs/releasing.md` | Tag-based release process and the two install forms | Shipping a version |
| `docs/prompt-to-fix-stage-gating.md` | **Historical** (pre-07-C7.1b): what each stage of the retired hardcoded `prompt → … → fix` chain checked; `docs/specs/chain-contract.md` is the live contract | Understanding a run from before the chain layer |
| `docs/onboarding-overview.md` | Generated architecture tour (knowledge graph) | First week on the repo |
| `docs/migration/` | The extraction plan of record (historical) and prompt classification | Provenance questions; "which bucket is this prompt" |
| `docs/implementation-results/` | Per-task `build-results.md` written by the record stage (`TEMPLATE.md` is required) | Proving a task's gates really ran |
| `docs/task-prompts/` | Expanded, agent-ready prompts per task id | Starting a task run |
| `docs/tasks/` | Roadmaps (extraction, explicit resources, prompt-loop integrity) | Choosing what is next |
| `docs/history/` | The original `aidw` prompts and their answered questions | Archaeology only |
| `docs/faq/` | Long-form explainers that would swamp this file | The question needs the whole story — list in §5 |
| `fixtures/` | Target-repo fixtures the tests build against | Writing a test that needs a repo |
| `tests/` | The only verification (pytest). `--dry-run` is the integration seam | Before every commit |
| `.github/workflows/ci.yml` | Frozen-install CI: pytest + `aidw doctor` | Breaking CI |

---

## 3. Two names, two roots

| Question | Answer |
|---|---|
| Repository or package? | Repository is **`aidt`**, package and CLI are **`aidw`**. Both names are deliberate — don't normalise them. |
| What are the "two roots"? | **Toolkit root** = this checkout (code, `prompts/`, `agent-configs/`). **Target repo root** = the working tree a workflow operates on (`--repo`, else git from the cwd). Never resolve one from the other's assumption (docs/specs/01-overview.md §1.1). |
| Why does `aidw/` mean two things? | Here it is Python code. Inside a *target* repo, `aidw/` is **configuration** (`config.yaml`, optional `conventions.md`, optional prompt overrides). |
| What is `agents/<id>/AGENTS.md`? | An **agent context file** shipped to Pi for target-repo work (`agents_md:` in `agent-configs/<id>.yaml`). It is not `AGENTS.md` at the root and not about developing `aidt`. |
| Where does run state live? | The state root, never a working tree — `runs/`, locks and caches. `state.json` records every stage, gate, skip and cost (docs/specs/05-run-state.md §9, docs/specs/01-overview.md §3.3). |

---

## 4. Commonly confused

**"When a stage runs, does the step's `AGENTS.md` get appended to the target repo's
`AGENTS.md`, or overwrite it?"**
Neither — no file is written. The agent's file travels as `--append-system-prompt <contents>`,
the target's `AGENTS.md` is loaded by Pi itself as project context at `cwd` = target root, and
the conventions/gate text is appended to the **prompt piped on stdin**.
Full story, including the order of the appends and the `append_agents_md` marker:
**[`docs/faq/agents-md-context-injection.md`](docs/faq/agents-md-context-injection.md)**.

| Symptom | First thing to check |
|---|---|
| An agent ignores a repo rule | Is the rule in the root `AGENTS.md`/`aidw/conventions.md` (Pi/injection channel) or does it need to be an agent hard rule in `agents/<id>/AGENTS.md`? — see the deep dive |
| `AGENTS.md` seems missing from a prompt | `no_context_files: true` on that agent turns off Pi's discovery |
| Gate commands look absent | `aidw doctor` → `gates heading` warning; then `docs/specs/target-repo-config.md`'s `gates_heading` |
| A prompt edit had no effect | Is the repo shadowing it at `<target>/aidw/prompts/`? Resolution precedence is docs/specs/06-configuration.md §12.3 |
| An agent used a tool its `tools:` list never granted | MCP tools are **not** gated by `tools:` — see the MCP deep dive. `codemode` can be added by Pi itself |
| `aidw agents show` disagrees with the model a run actually used | `aidw agents`/`aidw exec` deliberately ignore `paths.agent_configs_dir` — see the target-repo overrides deep dive |
| A repo config value had no effect | Is it a value (`config.yaml`), a prompt file (`aidw/prompts/`), or an agent shadow (`aidw/agent-configs/`)? The three layers are independent — see the target-repo overrides deep dive |
| `mcp_config:` set but the stage died with `Unknown option: --mcp-config` | That flag belongs to a Pi extension (e.g. `pi-mcp-adapter`), not stock Pi — see the MCP deep dive |
| A stage ran that had nothing to do | Check the stage's `when=`/`when_paths` in `docs/specs/workflow-stages.md` |
| A dry run created no run directory | By design — `--dry-run` creates no run state at all (docs/specs/08-decisions.md §17 Z14) |
| `aidw runs summary`/`stats`/`failures` report nothing while `runs list` shows runs | The three views read the **derived index**, not `state.json`. `aidw runs sync` rebuilds it; `runs list`/`show` need no index at all |
| I deleted `<state root>/observability.db` — did I lose run history? | No. It is a cache (`state.json` is the source of truth), it is always safe to delete, and `aidw runs sync` recreates it whole (docs/specs/run-observability.md §4) |
| `runs stats --repo <path>` is a usage error | `stats`'s `--repo` is a **repo slug**, not a path, and only `stats` takes it; the global `--repo <path>` goes before the subcommand |
| `aidw dashboard` exits 1 with one line naming the `tui` extra | The TUI is opt-in: `pip install "aidt[tui]"` (or install the `aidt[tui] @ git+…` tool form in `README.md` §Install) |

---

## 5. Deep-dive documents (`docs/faq/`)

Longer answers that would swamp this file. Each carries its own **Written · Code as of
commit** stamp — read the stamp before trusting a claim.

- [AGENTS.md files — what reaches the agent, and what never does](docs/faq/agents-md-context-injection.md)
  — the three different inputs that all look like "the agent's `AGENTS.md`", how each one
  arrives (argv, Pi's own context discovery, prompt text on stdin), the exact assembly order of
  the rendered prompt, the `append_agents_md` marker, the resolved gate-command block, and how
  to prove it on a repo without running a stage.
- [MCP servers and the `tools:` allowlist — who is actually gated?](docs/faq/mcp-servers-and-tool-allowlists.md)
  — why `tools: [read, bash, write, edit]` does **not** remove MCP tools (Pi 1.0.4 changed
  that), what a server's `exposure` does to reach, why Pi activates `codemode` behind your
  back, where `mcp.json` files come from, why `mcp_config:` / `--mcp-config` is not Pi's own
  flag, and what actually blocks MCP.
- [Gates — approval gates, verification gates, and the gate commands in between](docs/faq/gates.md)
  — the two kinds of gate that really exist (`gates[]` human decisions vs `gate_outcomes[]`
  command observations), the switches that decide a human gate (`--yes`, `--skip-gates`,
  `--deny-gates`, `--gate-default`, `AIDW_GATE_DEFAULT`) and every `mechanism` recorded in
  `state.json`, how `aidw gate run <key> -- <command>` decides to cite instead of re-run (content
  tree, `--ignore` scope, the two-writer `state.json` lock), the stages people call "gated" that
  are not gates, and `mythical-forge`'s `## Gate commands` file as the worked example of a target
  repo's contract.
- [What can a target repo override? — the complete surface](docs/faq/target-repo-overrides.md)
  — the three layers that actually exist (the `aidw_dir` pointer, `config.yaml` values, and the
  files beside it in `prompts/`, `conventions.md`, `agent-configs/`), the three separate
  precedence ladders (values, prompts, agents), and what a target repo can **never** override
  (the shipped `agents/**` context files, the workflow bodies, core stage order, the bundled
  scripts). Includes why `repo:` is mostly display, why `aidw agents show` ignores your override
  directory, why an override YAML silently drops that agent's hard rules, and the commands that
  show what a repo really resolves.
- [The test stage and TDD — does `/test` just write passing tests, and can a repo do tests-first?](docs/faq/test-stage-and-tdd.md)
  — why `/test` runs a different model than the implementer and is read-only with respect to
  implementation code, why a `Fail` verdict blocks the PR (`Q1.1`/`Z10`), why literal TDD is not
  the shipped shape, and how a target repo sets up red → green → independent-proof TDD via a
  repo-added stage in `workflows.implement.stages` (not a chain step type).

---

## 6. Gate and dev commands

This repository's gates, and only these (`AGENTS.md`):

```bash
uv sync --frozen
uv run --frozen pytest
uv run aidw doctor
uv run aidw agents validate --strict
uv run aidw prompts check
```

Record a gate instead of paying for it twice — a gate is keyed to the content it verified, so
later stages of the same run cite it:

```bash
aidw gate run suite -- uv run --frozen pytest
```

Cheap sanity checks while editing the toolkit:

```bash
uv run aidw --version                 # works anywhere, no target repo
uv run aidw agents list               # agent ids, models, tool allowlists
uv run aidw agents show implementer   # one agent's resolved config, incl. agents_md path
uv run aidw implement <task> --dry-run   # full stage plan, zero writes, no Pi model call
uv run aidw runs summary              # today's outcomes, cost and recent failures, all repos
pi mcp list                           # which MCP servers Pi would connect, and their tools
```

Remember: CI is frozen, so a dependency change means editing `pyproject.toml` **and**
re-syncing `uv.lock` in the same commit.

---

## 7. Adding to this doc

- A one-question lookup → add a row to §4 (and, if it has a command, to §6).
- An answer that needs the whole story → a new file under `docs/faq/`, carrying a
  `**Written:** … · **Code as of commit:** …` stamp, then one bullet in §5 and a pointer from
  the relevant root doc.
- Cite what you verified: `docs/specs/<file>.md` §N, a decision id in §17, a file path and line. Never
  cite this file as authority — it is a map.
- If a doc moves, fix the links here in the same change; a stale map is worse than no map.
