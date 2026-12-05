# AGENTS.md files — what reaches the agent, and what never does

> **Written:** 2026-11-28 · **Code as of commit:** `f0acfcf` (`main`)
> **Basis:** implemented code (`aidw/agents.py`, `aidw/prompts.py`, `aidw/runner.py`,
> `aidw/config.py`) checked against docs/specs/02-architecture.md §5.5, docs/specs/03-gates-and-prompts.md §7.3, docs/specs/08-decisions.md §17 Z15/Z17.
> Human-only explainer: where this file and the design disagree, **docs/specs/ wins** — then
> fix this file.

## Short answer

**Neither appended nor overwritten — no `AGENTS.md` file is ever written.**

That is the question people actually ask when a stage's agent does not behave like the
repo's `AGENTS.md` says it should, so it is worth stating precisely: the files are
**read-only inputs**, and the merge happens **inside one Pi invocation's prompt**, not on
disk. Three different inputs arrive by three different mechanisms:

| # | What | How it arrives | Written to disk? |
|---|---|---|---|
| 1 | The **step's** agent context file (`agents/<id>/AGENTS.md`) | AIDW passes its **contents** as `--append-system-prompt` | No — argv only |
| 2 | The **target repo's** root `AGENTS.md` | **Pi** discovers it as a project context file at `cwd` = target root | No — Pi reads it |
| 3 | Repo conventions + resolved gate commands | AIDW **appends text to the prompt** it pipes on stdin | Only as `<run dir>/prompts/<stage>.rendered.md` |

Nothing concatenates into `AGENTS.md`, nothing replaces it, and no stage edits it. If you
were looking for "does AIDW merge the agent file into the repo file", the answer is that it
never touches either — see §3 for the one mechanism that *is* text concatenation.

Naming note: the files are `AGENTS.md` (plural). "`AGENT.md`" does not exist and is not read.

---

## 1. The step's agent context file → `--append-system-prompt`

Each stage resolves an agent (`aidw/stage_registry.py` → `agent-configs/<id>.yaml`). That
config's `agents_md:` points at the agent's own context file, e.g.
`agent-configs/implementer.yaml` → `agents/implementer/AGENTS.md`.

It is **read at config-load time**, not at invocation time:

```python
# aidw/config.py:273-281
if agents_md_raw:
    agents_md = _resolve(str(agents_md_raw), toolkit_root)
    if not agents_md.is_file():
        issues.append(Issue(ERROR, source, f"agents_md not found: {agents_md}"))
    else:
        agents_md_content = agents_md.read_text(encoding="utf-8")
```

and then handed to Pi as **literal text**, in every system-prompt mode:

```python
# aidw/agents.py:118-126
# System prompt: override replaces Pi's default; append adds to it.
if agent.system_prompt.mode == "override" and agent.system_prompt.content:
    argv += ["--system-prompt", agent.system_prompt.content]
elif agent.system_prompt.mode == "append" and agent.system_prompt.content:
    argv += ["--append-system-prompt", agent.system_prompt.content]

# Per-agent context file is always appended, in every mode.
if agent.agents_md_content:
    argv += ["--append-system-prompt", agent.agents_md_content]
```

Four consequences that are easy to get wrong:

- **Contents, not a path.** AIDW never relies on Pi's path-vs-literal detection (docs/specs/02-architecture.md §5.5;
  verified against Pi 0.85.x, the floor `aidw doctor` enforces). Multi-line text is fine.
- **Always appended.** `system_prompt.mode: override` replaces *Pi's* default prompt; the
  agent's `agents_md` is still appended afterwards, in `override`, `append` and `none` alike.
- **Per-invocation.** The argv is rebuilt for every stage, so one step's agent file can never
  leak into the next step's context.
- **Fail-fast at load.** A missing `agents_md:` path is a config `ERROR`, so
  `aidw agents validate --strict` catches a broken path before any run pays for a Pi call.

The shipped `agents/*/AGENTS.md` files are the agents' *hard rules* — that is why a prompt
alone is not treated as enough to change agent behaviour (docs/specs/08-decisions.md §17 Z9/Z20). When a rule must
hold for an agent, it goes in `agents/<id>/AGENTS.md`, not in the stage prompt.

---

## 2. The target repo's root `AGENTS.md` → Pi's own project context

AIDW does not deliver this file at all. **Pi does**, because the stage subprocess runs with
`cwd` set to the stage agent's working directory — which defaults to `.` resolved against the
**target repo root**, not the toolkit root:

```python
# aidw/config.py:290-293 — `cwd` is relative to the repository root, default "."
cwd_raw = str(raw.get("cwd", "."))
cwd = _resolve(cwd_raw, repo_root)
```

```python
# aidw/runner.py:882-888
result: PiResult = execute(
    argv,
    rendered,
    env=env,
    cwd=agent.cwd,
    ...
)
```

With repository context files enabled (Pi's default), Pi discovers the target's `AGENTS.md` at
that `cwd` and puts it in the agent's context itself (docs/specs/02-architecture.md §5.5). Therefore:

- The target repo's `AGENTS.md` **loads** even though no AIDW code passes it — there is
  nothing to find in `aidw/` for it, which is exactly why people suspect it is being dropped.
- `no_context_files: true` on an agent is the **only** way to suppress it; it adds
  `--no-context-files` to the argv (`aidw/agents.py:145-146`). No shipped
  `agent-configs/*.yaml` sets it.
- An agent whose `cwd` is a subdirectory gets Pi's context discovery from *that* directory,
  so a target `AGENTS.md` at the worktree root still applies, but one only reachable above
  the agent's `cwd` depends on Pi's walk-up behaviour, not on AIDW.
- AIDW does still **read** the target's `AGENTS.md` — read-only, for the gate block in §3.3 —
  and never writes it.

---

## 3. The prompt-text appends: repo conventions and resolved gate commands

This is the one mechanism that *is* text concatenation, and the one most easily confused with
"appending `AGENTS.md`". It builds a single string in `aidw/runner.py:run_stage` and pipes it
to Pi on stdin; no file it touches belongs to either repo's `AGENTS.md`.

```python
# aidw/runner.py:756-788 (comments elided)
rendered = render_prompt_file(spec.prompt, spec.variables)
if spec.extra:
    rendered = f"{rendered}\n\n{spec.extra}"
rendered = inject_repo_conventions(rendered, spec.prompt, repo_root)
rendered = inject_gate_block(rendered, spec.prompt, repo_root)
rendered_path = directory / "prompts" / f"{spec.name}.rendered.md"
if not dry_run:
    rendered_path.parent.mkdir(parents=True, exist_ok=True)
    rendered_path.write_text(rendered, encoding="utf-8")
```

That string is then both **written** to `<run dir>/prompts/<stage>.rendered.md` and **piped on
stdin** to `pi -p` (docs/specs/03-gates-and-prompts.md §7.3; `pi -p` treats a piped stdin as the prompt). The two are
byte-identical on purpose, so the `.rendered.md` file is an honest record of what the agent
was told. A `--dry-run` writes no `.rendered.md` at all (docs/specs/08-decisions.md §17 Z14), so a plan shows the
stage list, never the injected text.

### 3.1 The assembly order (this order is the contract)

Every stage goes through the same pipeline; each step only fires for the prompts it owns:

| # | Step | Applies to | Adds |
|---|---|---|---|
| 1 | Prompt body | every stage | `prompts/<file>.md` with YAML frontmatter stripped and `$1`..`$n` substituted from `spec.variables` |
| 2 | Stage `extra` | stages that carry one | the stage's own extra text (e.g. `review`'s manifest path) |
| 3 | Repo conventions | the **5** basenames in `CONVENTIONS_PROMPTS` | `## Repo conventions (aidw/conventions.md)` + that file, whole |
| 4 | Resolved gate commands | the **5** basenames in `GATE_PROMPTS` | `## Resolved gate commands (AGENTS.md + aidw/conventions.md)` + each source's gate section, verbatim |

So the agent reads: prompt body → stage extra → repo conventions → resolved gate commands.

### 3.2 The two sets are different, and keyed by *resolved basename*

Both sets are keyed on the **resolved prompt file's basename** (`spec.prompt` after
resolution), never on the stage id. That is what makes two awkward cases work: `test.md` runs
under two stage names (`test` in `implement`, `iter{n}-test` in `fix`), and a repo that shadows
a toolkit prompt at `<target>/aidw/prompts/` keeps the same basename, so a shadowed prompt is
still injected.

| `CONVENTIONS_PROMPTS` (whole `aidw/conventions.md`) | `GATE_PROMPTS` (only the gate section) |
|---|---|
| `task-prompt.md` | — |
| `impliment-task.md` | `impliment-task.md` |
| `test.md` | `test.md` |
| `record-implementation-results.md` | `record-implementation-results.md` |
| `update-traceability.md` | — |
| — | `fix-next-review-followup.md` |
| — | `code-review.md` |

The gate set is deliberately not a subset: `fix-next-review-followup.md` and
`code-review.md` record their own gate outcomes without wanting the whole conventions file,
while `task-prompt.md` and `update-traceability.md` do not record gate outcomes at all.

### 3.3 What each step actually appends

**Repo conventions** (`aidw/prompts.py:inject_repo_conventions`) appends, per source, one
one-line header naming the file, then the file **verbatim and whole**:

```
## Repo conventions (aidw/conventions.md)

<entire aidw/conventions.md>
```

By default the **only** source is `<target>/aidw/conventions.md`. The root `AGENTS.md` is
**not** appended (docs/specs/08-decisions.md §17 Z15): Pi already delivers it as project context (§2 above), so
appending it too put the same file in the prompt twice — measured at 16.9KB of a 28.5KB
rendered `impliment-task` prompt. The escape hatch is a frontmatter marker on the **resolved**
prompt file:

```markdown
---
append_agents_md: true
---
```

Only the YAML boolean `true` restores the `AGENTS.md` append (a quoted `"true"`, `false`, a
nested key or malformed YAML all mean "no"), and the marker never reaches the agent because
frontmatter is stripped in step 1. It exists for a repo whose agents set
`no_context_files: true`, which would otherwise lose `AGENTS.md` from the prompt entirely.

**Resolved gate commands** (`aidw/prompts.py:inject_gate_block`) appends the target's actual
gate commands so the agent stops re-deriving them from prose:

```
## Resolved gate commands (AGENTS.md + aidw/conventions.md)

## Gates — run exactly these, and only these

<the section, verbatim, from each source in D16 order>
```

- Read from **both** sources in order (`CONVENTIONS_SOURCES` = `AGENTS.md`, then
  `aidw/conventions.md`), because that list is the *read* channel even though the *injection*
  channel defaults to one file.
- A source contributes only the section under a recognised heading — `## Gates` or
  `## Gate commands`, matched with `startswith` so a suffixed canonical heading (the toolkit's
  own `## Gates — run exactly these, and only these`) still matches — plus a heading the target
  declares as `gates_heading` in `aidw/config.yaml`, given as the full `## `-prefixed line.
  The section ends at the next `## ` heading, so `## Tests` is never swept in.
- `aidw doctor`'s advisory `gates heading` check warns when a `## ` heading *looks* gates-like
  but is not recognised, so a miss is diagnosed instead of silently resolving to nothing.

### 3.4 Degrade contract: nothing applies → text unchanged, byte for byte

Every no-op path returns the input string untouched, never a note and never an error: a prompt
outside the set, a repo with no conventions file, an opted-in prompt whose repo has no
`AGENTS.md`, an empty source, an unreadable or non-UTF-8 source, a repo with no recognised
gate heading, a missing or malformed `aidw/config.yaml`. The evidence bundle maps "no gate
commands" to an `unavailable — could not be read` element; stage prompts deliberately do not,
because a repo mid-setup must not have every stage fail on a missing conventions file.

### 3.5 The one accepted duplication

Three prompts are in both sets (`impliment-task.md`, `test.md`,
`record-implementation-results.md`). A repo that declares its gates inside
`aidw/conventions.md` therefore sees that section twice in one prompt: once as part of the
whole-file conventions append, once as the focused resolved block.

This is deliberate and is not de-duplicated. The conventions append is contractually a
verbatim whole-file copy (trimming it would make the injected conventions depend on a second
reader), and the focused block is the authoritative "these are the commands, exactly" view —
its header appears once, so the agent can tell which is which.

### 3.6 Why prompt text at all?

Because it is the only channel that reaches all three cases at once:

- `aidw/conventions.md` is an AIDW invention — Pi has no idea the file exists, so it has to be
  carried in the prompt.
- The prompt text reaches a stage that runs with `no_context_files: true`, where Pi's own
  discovery is off.
- The rendered text is recorded per run (`prompts/<stage>.rendered.md`), so an injected
  conventions file is auditable after the fact in a way a Pi-side context load is not.

---

## The assembled picture

For one stage, with `cwd` = target repo root, Pi's effective context is:

```
Pi's own default system prompt
├── --system-prompt <system_prompt.file>          only when mode: override
├── --append-system-prompt <system_prompt.file>   only when mode: append
├── --append-system-prompt <agents/<id>/AGENTS.md contents>   always
├── <target>/AGENTS.md                            Pi's project-context discovery
│                                                 (suppressed by no_context_files: true)
├── skills / extensions / MCP config / tools      argv, per agent config
└── stdin prompt                                  the rendered .rendered.md payload
    ├── prompt body (variables substituted)
    ├── stage extra                                when the stage has one
    ├── ## Repo conventions (…)
    └── ## Resolved gate commands (…)
```

Everything above the stdin prompt arrives through argv or Pi's own discovery; everything from
`stdin prompt` down is one string AIDW composed. No file is modified anywhere in this diagram.

---

## Where to look in the code

| Question | Where |
|---|---|
| Which file is a step's agent context file? | `agent-configs/<id>.yaml` → `agents_md:` |
| How is it passed to Pi? | `aidw/agents.py:build_argv` (`--append-system-prompt`, contents) |
| Is it validated? | `aidw/config.py:_load_agent` (missing file is an `ERROR`) |
| Which directory does Pi run in? | `aidw/config.py` (`cwd`, default `.` = target root) → `aidw/runner.py:run_stage` |
| How is the target `AGENTS.md` suppressed? | `no_context_files: true` → `--no-context-files` |
| What is appended to the prompt, in what order? | `aidw/runner.py:run_stage` (steps 1–4) |
| Which prompts receive conventions / gate commands? | `aidw/prompts.py`: `CONVENTIONS_PROMPTS`, `GATE_PROMPTS` |
| How are sources read? | `aidw/prompts.py`: `CONVENTIONS_SOURCES`, `read_conventions_sources` |
| The `append_agents_md` marker | `aidw/prompts.py:appends_target_agents_md`, `AGENTS_MD_MARKER` |
| Gate-section recognition | `aidw/prompts.py`: `GATES_HEADINGS`, `is_recognised_gates_heading`, `gates_section` |
| Rendered-prompt evidence | `<state root>/<repo-slug>/runs/<run-id>/prompts/<stage>.rendered.md` |
| Prompts and agent configs as product contract | `AGENTS.md`, `docs/specs/02-architecture.md` §5.5, `docs/specs/03-gates-and-prompts.md` §7.3, `docs/specs/08-decisions.md` §17 |

---

## Prove it on a repo

Both injections are pure functions, so you can read what a target would get without running a
stage. From a **toolkit checkout**, pointing at the target repo:

```bash
cd /path/to/aidt

# What the conventions step would append (empty string = nothing, byte-identical pass-through)
uv run --frozen python -c "
from pathlib import Path
print(repr(__import__('aidw.prompts', fromlist=['render_repo_conventions'])
      .render_repo_conventions(Path('/path/to/target'))))
"

# What the gate step would resolve (None = nothing recognised; check `aidw doctor` for a warning)
uv run --frozen python -c "
from pathlib import Path
from aidw.prompts import resolved_gate_block
print(resolved_gate_block(Path('/path/to/target')))
"
```

On this repository (a self-hosted run, where toolkit root and target root coincide) the second
command prints the `## Gates` section of this `AGENTS.md` verbatim, and the first prints a
`## Repo conventions (aidw/conventions.md)` block — the two sources therefore show up through
different mechanisms, which is the whole point of this document.

To see it for real rather than computed: run any workflow and open
`prompts/<stage>.rendered.md` under the run directory; `aidw implement … --dry-run` will not
produce one (§3, Z14).

---

## See also

- [`docs/specs/`](../../docs/specs/) §5.5 (system prompt and context files), §7.3 (prompt rendering
  and injection), §17 Z15 (conventions-only append + marker), Z17 (gate-command inlining).
- [`docs/specs/target-repo-config.md`](../specs/target-repo-config.md) — `gates_heading` and the rest of
  `<target>/aidw/config.yaml`.
- [`docs/specs/workflow-stages.md`](../specs/workflow-stages.md) — per-stage agents, prompts and context.
- [`FAQ.md`](../../FAQ.md) — the root index this document is listed from.
