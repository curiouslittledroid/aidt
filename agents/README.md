# `agents/` — the one a target repo cannot override

One directory per agent id, holding the text that agent is given:

| File | Read by | Arrives at Pi as |
|---|---|---|
| `AGENTS.md` | the agent YAML's `agents_md:` | `--append-system-prompt <contents>` |
| `SYSTEM.md` | the agent YAML's `system_prompt.file:` (mode `append`/`override`) | `--system-prompt`, or appended |

A file's **contents** are passed, not its path, so what ships here is verbatim the text the
agent gets. `AGENTS.md` carries the agent's hard rules — the things an agent must not do
whatever the prompt says (a reviewer that cannot write, a blocked bash command that is never
retried).

## Why there is no override

No `paths.*` key names this directory, and no code looks for a target-side `agents/` tree: every
workflow reads these files from the **installed toolkit**. The asymmetry with the sibling
`agent-configs/` directory is deliberate — that one is per-repo tuning (model, tools, budget),
this one is the shipped contract about what the agent is allowed to do. A repo that could swap
`AGENTS.md` could silently turn a read-only reviewer into a writer.

The context file is also shared by id across every repo, so there is exactly one copy to audit.

## The one escape hatch, and its cost

A target repo's own override YAML may point `agents_md:` or `system_prompt.file:` at a file —
but these paths resolve against the **toolkit root**, not the repository:

| Value in a repo's override YAML | Resolves to |
|---|---|
| `agents/code-reviewer/AGENTS.md` | the toolkit's file (kept on purpose: reuse a shared fragment) |
| `aidw/agent-context/x.md` | `<installed-toolkit>/aidw/agent-context/x.md` — **not** the repo |
| `/abs/path/to/x.md` | that path — works, but is not portable in a committed config |

There is no directory channel, and no relative path that reaches the target repo.

## Where repo-specific rules belong instead

This is the supported split, and it is why the asymmetry costs nothing in practice:

| Rule | Home | Reaches the agent as |
|---|---|---|
| How this repo works: stack, layout, placement, gate commands | `<target>/AGENTS.md` | Pi's own project-context discovery at `cwd` = target root |
| The same, plus traceability artefacts, injected into prompts | `<aidw_dir>/conventions.md` | appended to the prompt on stdin |
| What this *agent* must never do, in every repo | `agents/<id>/AGENTS.md` | `--append-system-prompt`, from here |

Background: `docs/faq/agents-md-context-injection.md` and `docs/specs/02-architecture.md` §5.5.

## This file is documentation only

Nothing reads this README — only the paths named by an agent YAML's `agents_md:` and
`system_prompt.file:` are loaded. The layout is pinned by `aidw/paths.py:ToolkitPaths`
(`agents_dir`), and `aidw doctor` warns when the directory is missing. Where this file and
`docs/specs/` disagree, `docs/specs/` wins — then fix this file.
