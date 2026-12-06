# What can a target repo override? — the complete surface

> **Written:** 2026-12-07 · **Code as of commit:** `b7a119a` (`main`)
> **Basis:** [`docs/specs/target-repo-config.md`](../specs/target-repo-config.md) (the field-by-field
> contract), [`docs/specs/chain-contract.md`](../specs/chain-contract.md) §2.1 (config discovery),
> `aidw/target_config.py`, `aidw/config.py`, `aidw/paths.py`, `aidw/prompts.py`,
> `aidw/stage_registry.py`, `aidw/doctor.py`, `docs/specs/08-decisions.md` §17 (`Z35`, `Z37`,
> `Z73`, `Z74`, `Z80`). Human-only explainer — where this file and `docs/specs/` disagree,
> **`docs/specs/` wins**, then fix this file.

## Short answer

A target repo overrides in **three layers**, and nothing else:

| Layer | What it is | Overrides |
|---|---|---|
| **1. Discovery** | `<target>/aidw.config.yaml` — one key, `aidw_dir:` | *where* the convention lives (moves all four members together) |
| **2. Values** | `<aidw_dir>/config.yaml` | *what AIDT does*: behaviour, stage list, GitHub strings, your layout |
| **3. Files** | `<aidw_dir>/prompts/`, `conventions.md`, `agent-configs/` | *content*, shadowed by **filename** or by **`id`** |

Plus one ordinary repo file AIDT reads but does not own: `<target>/AGENTS.md`.

What it can **never** override: the shipped agent context files (`agents/**`), the five workflow
bodies, the presence/order of core stages, or the bundled scripts. §6 lists each with the reason.

---

## 1. The layers, and why they are separate

```text
<target>/
├── aidw.config.yaml          # layer 1: discovery only — not a config key, not read by the loader
├── aidw/                     # or <aidw_dir> when the pointer names one
│   ├── config.yaml           # layer 2: the only file the loader validates
│   ├── prompts/              # layer 3: prompt overrides by filename
│   ├── conventions.md        # layer 3: repo stack rules, injected into 5 prompts
│   └── agent-configs/        # layer 3: agent config overrides by id
├── AGENTS.md                 # Pi loads it as project context; AIDT reads its gate headings
└── …
```

The layers answer different questions and are resolved by different code. Mixing them up is the
usual source of "my config did nothing": a value in `config.yaml` can never select a prompt file,
and a file in `prompts/` is never a config key
([`target-repo-config.md`](../specs/target-repo-config.md) "Override precedence").

---

## 2. Layer 1 — discovery: the `aidw_dir` pointer

`<target>/aidw.config.yaml` is optional and accepts exactly **one** key
([`target-repo-config.md`](../specs/target-repo-config.md) "The `aidw.config.yaml` pointer"):

```yaml
aidw_dir: docs/aidw
```

It relocates the **whole convention**, never one member — `<aidw_dir>/config.yaml`,
`<aidw_dir>/prompts/`, `<aidw_dir>/conventions.md`, `<aidw_dir>/agent-configs/`. Resolved by
`aidw/paths.py:resolve_aidw_dir`; composed into a config path only by
`aidw/target_config.py:resolve_config_path`.

**Q: is there a fallback if the pointer is wrong?**

No. Fail-closed, with no fallback to `<target>/aidw/`
([§17 `Z35`](../specs/08-decisions.md)). Each of these is an error naming **both** the pointer
file and the missing path:

- the named directory does not exist, or is not a directory;
- it exists but holds no `config.yaml`;
- the pointer is unreadable or not UTF-8, is not a YAML mapping, carries an unknown key,
  declares no `aidw_dir`, or declares a non-string/empty one.

**Q: how do I know which one it picked?**

`aidw doctor` prints the resolved config path with its provenance — `pointer`, `default` or
`absent` (`aidw/paths.py:PROVENANCES`). `absent` means "no config file at all", which is a valid
repo: it gets the toolkit's pure defaults.

**Q: why does this repo use a pointer?**

Because its Python package *is* `aidw/`, so `aidw/config.yaml` would ship inside the wheel. Its
pointer is `aidw_dir: docs/aidw` ([§17 `Z73`/`Z74`](../specs/08-decisions.md)).

---

## 3. Layer 2 — values: `<aidw_dir>/config.yaml`

`config.yaml` is **required if the directory exists**; a repo with no `aidw/` folder is valid and
gets the defaults. The loader is fail-closed: **unknown keys are errors at every object level**
(`aidw/target_config.py`), so a typo fails loudly instead of silently doing nothing.

### 3.1 Top-level keys

| Group | Keys | What they change |
|---|---|---|
| **What AIDT does** | `max_revisions`, `require_preflight`, `chains`, `allow_unattended_gates`, `workflows:` | behaviour, stage list, gate approvals |
| **GitHub strings** | `github.markers`, `github.labels` | the text written into live issues |
| **Your layout** | `paths:` (8 leaves), `gates_heading`, `repo:` | where your repo keeps things |
| **Compatibility** | `schema_version`, `requires_toolkit` | whether the file may run at all |

- `max_revisions:` — the `prompt` loop's author→review→fix budget. Default `3`.
  `aidw prompt --max-revisions` overrides it per invocation.
- `require_preflight:` — whether `aidw prompt` demands a committed planning preflight report at
  `<paths.implementation_results_dir>/<phase>-<task>/preflight-report.md`. Default `false`,
  resolved (not unset), so it reaches `config show` and `config_hash` ([§17 `Z80`](../specs/08-decisions.md)).
- `chains:` and `allow_unattended_gates:` — declared-only, **require `schema_version: 2`**, have no
  toolkit default and are never resolved, so they never appear in `config show` or `config_hash`.
- `gates_heading:` — one extra heading line (with its `## ` prefix) that introduces your gate
  commands, beside the built-in `## Gates` / `## Gate commands`. Read from `<target>/AGENTS.md`
  and `<aidw_dir>/conventions.md` by `aidw/prompts.py:resolved_gate_block`.
- `github.markers` (3 templates) and `github.labels` (open map) — the strings **already written
  into live GitHub issues**, so the defaults are today's literals and a config that omits the block
  resolves them byte-identically.

### 3.2 `paths:` — eight leaves

| Leaf | Default | Kind |
|---|---|---|
| `roadmap_dir` | `docs/tasks` | read-path |
| `roadmap_glob` | `[0-9]* - *.md` | a pattern, never validated as a path |
| `task_prompts_dir` | `docs/task-prompts` | read-path |
| `implementation_results_dir` | `docs/implementation-results` | read-path |
| `build_results_template` | `docs/implementation-results/TEMPLATE.md` | read-path |
| `architecture_dir` | `docs/architecture` | **write-target** — may be absent, created on demand |
| `agent_configs_dir` | **unset** | read-path *when named* (see §3.5) |
| `specs_dir` | **unset** | neither — absence is valid; `aidw doctor` WARNs, never FAILs |

**A read-path must exist.** `aidw.target_config.validate_paths` fails a missing one for a value
named by the config **or by a toolkit default** (`READ_PATHS` in `aidw/target_config.py`), naming
the field, the resolved path and its provenance — so a repo lacking the Mythical Forge layout
fails legibly instead of letting an agent improvise. A **write-target** is the opposite: only an
*enabled* stage that writes there is obliged to create it (`WRITE_TARGETS`; `architecture_dir` only).

### 3.3 `workflows:` — the stage list and per-stage overrides

An **open map** keyed by workflow name. A name with no workflow entry point loads as an inert
key — nothing runs it, because the workflows are code; new *behaviour* is a `script` step of a
chain instead.

| Workflow key | `stages` | `parallel_groups` |
|---|---|---|
| `prompt`, `implement`, `review`, `fix`, `approve` | the ordered stage list | groups that may run concurrently |

Per stage entry: `id` (required), `enabled`, `prompt`, `agent`, `model`, `thinking`,
`timeout_seconds`, `when_paths`.

- A declared `stages` list **replaces** the toolkit's list wholesale — never merged element-wise,
  so an omitted stage is not inherited.
- **Core stages cannot be removed, disabled or reordered.** The only repo-optional ids are
  `I3` (update-traceability) and `I4` (update-architecture) — `REPO_OPTIONAL_IDS` in
  `aidw/stage_registry.py`; the rules are enforced by `validate_stage_list`.
- A stage whose registry entry carries `when=paths-changed` is gated on its `when_paths`
  prefixes; a withheld stage is recorded `skipped` and the run still succeeds.
- `model` / `thinking` / `timeout_seconds` apply to **that stage's invocation only**, and never
  change the agent's `provider` — a provider change goes through `agent:` or
  `paths.agent_configs_dir`.

### 3.4 A new agent, and a shadowed one

`paths.agent_configs_dir` names a directory of `*.yaml`. Semantics
(`aidw/config.py:load_all`):

- **shadow by `id`** — a file replaces the toolkit agent with the same `id`;
- **additive** — an id the toolkit does not define loads as an extra agent, and is a legal
  `agent:` target for any stage, including a repo-added one;
- **empty directory** = the toolkit defaults;
- **named-but-missing** = an `ERROR` (a read-path that must exist).

Because the file name must equal the `id` (`aidw/config.py:load_agent`), "shadow by id" and "the
filename names the agent" are the same contract.

**The same name and the same shape, on purpose:** the toolkit's own `agent-configs/` and your
override directory are both flat `<id>.yaml`. That is what makes the override workflow "copy the
toolkit's file into `<aidw_dir>/agent-configs/` and edit it" work.

**Q: what happens to the parts the copied file doesn't mention?**

They are gone. An override is a **whole-file shadow**, not a field merge — §7.2 is the trap that
follows from this.

### 3.5 `agent_configs_dir`'s default, and why this repo needs `.gitkeep`

When a pointer is present, `<aidw_dir>/agent-configs/` becomes this leaf's **default**
(`source: default`, [§17 `Z37`](../specs/08-decisions.md)) — and because it is then a *set*
read-path, the directory **must exist** or `validate_paths` / `aidw doctor` fail. This repository
therefore commits `docs/aidw/agent-configs/.gitkeep`
([`target-repo-config.md`](../specs/target-repo-config.md) "Configured paths must exist").

---

## 4. Layer 3 — files beside the config (none of them is a config key)

| Path | Mechanism | Consumed by |
|---|---|---|
| `<aidw_dir>/prompts/<name>.md` | shadow the toolkit prompt **by filename** (level 2 of the prompt order) | `aidw/runner.py:resolve_prompt` |
| `<aidw_dir>/conventions.md` | repo stack rules injected into `task-prompt`, `implement-task`, `test`, `record-implementation-results`, `update-traceability`; also a source of your gate commands | `aidw/prompts.py:read_conventions_sources` |
| `<aidw_dir>/agent-configs/<id>.yaml` | shadow the toolkit agent config **by `id`** (§3.4) | `aidw/config.py:load_all` |
| `<target>/AGENTS.md` | Pi loads it as project context; AIDT reads its gate headings | Pi, `resolved_gate_block` |

`conventions.md` is optional — an absent one is the normal "no conventions yet" state, and the
channel then degrades to the root `AGENTS.md` alone. It is also where a repo declares its
traceability artefacts, **including "none"**
([`docs/specs/06-configuration.md`](../specs/06-configuration.md) §12.1).

---

## 5. The three precedence ladders

They are independent; do not flatten them into one list.

**Values** — `aidw/target_config.py:resolve_config`:

```text
CLI override (aidw prompt --max-revisions)  >  config.yaml  >  toolkit default  >  unset
```

Declared-ness decides, not value equality: an explicit `max_revisions: 3` resolves as `config`,
not `default`. `aidw config show` prints one line per resolved leaf with its source, and
`--json` emits the same flat dotted-path map as `{"value": …, "source": …}`.

**Prompts** — first match wins
([`target-repo-config.md`](../specs/target-repo-config.md) "Prompt resolution"):

```text
stage prompt: path  >  <aidw_dir>/prompts/<name>.md  >  <toolkit>/prompts/<name>.md  >  error
```

Step 4 is an **error**, never a silent skip or a near-match.

**Agents** ([`target-repo-config.md`](../specs/target-repo-config.md) "Stage entry"):

```text
stage agent / model / thinking / timeout_seconds  >  paths.agent_configs_dir  >  <toolkit>/agent-configs/
```

---

## 6. What a target repo cannot override

| Cannot override | Why / what happens instead |
|---|---|
| **`agents/<id>/AGENTS.md` and `SYSTEM.md`** — the shipped hard rules and system prompt | Toolkit-only. There is no directory channel and no code that looks for a target-side `agents/` tree. The only substitution is an override YAML naming an **absolute** path in `agents_md:` (§7.3). |
| **The five workflow bodies** (`prompt`, `implement`, `review`, `fix`, `approve`) | They are code. A `workflows.<unknown>` key loads as an inert key and runs nothing. |
| **Core stage presence and order** | Only `I3`/`I4` may be disabled; removal, disable or reorder of a core stage is refused by `validate_stage_list`. |
| **Loop stages in a declared `stages` list** | `P2`, the `P2-fix-*`/`P2-reconcile` labels and `F1`–`F4` are generated by `expand()`, not flat list entries. |
| **The bundled scripts** (`prompts/scripts/`) | Always the toolkit's, reached through `AIDW_SCRIPTS_DIR`; nothing in a target repo shadows them. |
| **The toolkit's prompt names** | You may shadow a shipped name or point at a file; a name the toolkit does not ship stays unresolved (error), never a close match. |
| **The toolkit defaults themselves** | They are code. A config can declare a value, but cannot change what the default *is* for every other repo. |

---

## 7. Gotchas worth knowing

### 7.1 `repo:` is largely display

`repo.base_branch` and `repo.branch_pattern` resolve into `aidw config show` with provenance
`config`, but **no production code reads those resolved leaves**: `implement`, `fix`, `review`,
`prompt` and `run` take their base branch and branch/worktree pattern from the resolved
`aidw.paths.TargetRepo`, whose frozen dataclass defaults govern
([`target-repo-config.md`](../specs/target-repo-config.md) "Value resolution"). Read the resolved
leaves for provenance; read `TargetRepo` for behaviour.

### 7.2 `aidw agents` and `aidw exec` ignore the override, on purpose

`aidw agents list|show|validate` (`aidw/cli.py:agents`) and `aidw exec` (`aidw/cli.py:exec_stage`)
call `load_all(aidt.root, repo.root)` with no override directory — they validate the **toolkit's**
configs, not a target's overrides. Every workflow does pass the override
(`agent_configs_override`). Consequence: `aidw agents show implementer` in an overriding repo
prints the *toolkit* model, not the one a stage will actually run.

### 7.3 An override YAML can drop the agent's guidance without saying so

`agents_md:` and `system_prompt.file:` resolve against the **toolkit root**, not the config file's
own directory (`aidw/config.py:_resolve`). So from an override YAML placed in a *target* repo:

| Value you write | Resolves to |
|---|---|
| `agents_md: agents/code-reviewer/AGENTS.md` | the **toolkit's** file — the documented "keep pointing at shared fragments" case |
| `agents_md: aidw/agent-context/x.md` | `<installed-toolkit>/aidw/agent-context/x.md` — silently not your repo |
| `agents_md: /abs/path/to/x.md` | that absolute path (works, but is not portable in a committed config) |
| *omitted* | **no** guidance: the whole-file shadow dropped it |

`fixtures/target-repo/aidw/agent-configs/implementer.yaml` does the last one, which is fine for a
test and a live footgun for an operator.

### 7.4 Lists replace, never merge

`stages`, `parallel_groups`, `when_paths` and `github.labels`-style maps are copy-through. A repo
that declares `when_paths` for `I4` must **re-list** `docs/architecture` if it also wants the
output directory watched; declaring one value does not extend the default.

### 7.5 `specs_dir` is deliberately not a read-path

Absence is the valid case (a repo whose specs are one root `design.md`), so a missing,
non-directory or document-less `specs_dir` — and none declared with no root `design.md` — is an
advisory `aidw doctor` **WARN**, never a `FAIL` and never an exit-code decision
([§17 `Z22`](../specs/08-decisions.md)).

### 7.6 Unknown keys fail loudly; inert workflow names do not

Every object level refuses an unknown key, so a misspelled `paths:` or stage field is an error.
The one soft spot is `workflows.<name>`: an unknown *workflow* name is legal (the map is open) and
simply never runs.

---

## 8. How to see what a repo actually resolves

```bash
aidw doctor                    # resolved config path + provenance (pointer/default/absent), read-paths
aidw config show               # every resolved leaf with config | default | unset
aidw config show --json        # the same as {"value": …, "source": …} per dotted path
aidw implement <task> --dry-run   # the real stage plan: stage ids, prompts, agents; zero writes
```

Two cautions on the inspection commands:

- `aidw agents list|show|validate` shows the **toolkit** configs, not a target's overrides (§7.2).
  To see the effective agent, read the stage's argv/`state.json` from a run, or run `--dry-run`.
- `aidw config show` cannot display `override` provenance: it takes no override flag. The one
  override that exists is `aidw prompt --max-revisions`, applied inside `resolve_config`.

---

## 9. Where each claim lives

| Claim | Source of truth |
|---|---|
| Whole contract, field by field | [`docs/specs/target-repo-config.md`](../specs/target-repo-config.md) |
| Discovery table for both layouts | [`docs/specs/chain-contract.md`](../specs/chain-contract.md) §2.1 |
| The pointer decision and its provenance | [`docs/specs/08-decisions.md`](../specs/08-decisions.md) §17 `Z35`, `Z37` |
| This repo's own pointer setup | [`docs/specs/08-decisions.md`](../specs/08-decisions.md) §17 `Z73`, `Z74` |
| `require_preflight` | [`docs/specs/08-decisions.md`](../specs/08-decisions.md) §17 `Z80` |
| Core vs repo-optional stages | `aidw/stage_registry.py` (`REPO_OPTIONAL_IDS`), [`docs/specs/04-workflows.md`](../specs/04-workflows.md) §8 |
| Every stage of every workflow | [`docs/specs/workflow-stages.md`](../specs/workflow-stages.md) |
| Machine-readable form of the config | [`docs/specs/aidw-config.schema.json`](../specs/aidw-config.schema.json) |
