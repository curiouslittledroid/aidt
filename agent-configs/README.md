# `agent-configs/` — the overridable one

One YAML file per agent. The filename must equal the `id` inside it, which is what makes
"shadow by id" and "the filename names the agent" the same rule.

This directory is the **toolkit's default set**. A target repo — the working tree a workflow
operates on — may replace any single agent from it without replacing the rest.

## How a target repo overrides one

Two ways to name the directory; both hold flat `<id>.yaml` files, the same shape as this one:

| Mechanism | Directory |
|---|---|
| `paths.agent_configs_dir:` in the target's `config.yaml` | whatever the repo declares |
| an `aidw.config.yaml` pointer (`aidw_dir: <dir>`) | `<aidw_dir>/agent-configs/` becomes the leaf's **default** |

The semantics (implemented by `load_all` in `aidw/config.py`):

- **shadow by `id`** — a file replaces the toolkit agent with the same id, and only that one;
- **additive** — an id the toolkit does not define loads as an extra agent, and is a legal
  `agent:` target for any stage, including a stage the repo adds;
- **empty directory** — nothing to shadow, nothing to add: the toolkit defaults;
- **named-but-missing directory** — an error. The directory is a read-path, so it must exist.

## Precedence, for one stage's invocation

```text
stage agent / model / thinking / timeout_seconds  >  the repo's override  >  this directory
```

## Two traps

1. **An override is a whole-file shadow, not a field merge.** A copied file that omits
   `agents_md:` leaves that agent with no hard rules at all. Copy the whole file, then edit.
2. **An override may not point at its own neighbours.** `agents_md:` and
   `system_prompt.file:` resolve against the **toolkit root**, so `agents/<id>/AGENTS.md` always
   means the toolkit's context file — see `agents/README.md`. Only an absolute path reaches a
   file in the target repo.

## Not every command reads the override

The workflows do (`agent_configs_override` in `aidw/target_config.py`). `aidw agents list|show|
validate` and `aidw exec` deliberately do not: they validate the toolkit's own configs, so
`aidw agents show <id>` in an overriding repo prints the toolkit model, not the one a stage runs.

## This file is documentation only

Nothing reads this README. The loader globs `*.yaml` in this directory, so a file without that
extension is inert. The contract is `docs/specs/target-repo-config.md` (`paths.agent_configs_dir`,
`paths:`), `docs/specs/02-architecture.md` §5.1, and `docs/specs/08-decisions.md` §17 (rows `Z35`,
`Z37`); the long explainer is `docs/faq/target-repo-overrides.md`. Where this file and those
disagree, they win — then fix this file.
