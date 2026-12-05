# MCP servers and the `tools:` allowlist — who is actually gated?

> **Written:** 2026-11-28 · **Code as of commit:** `f0acfcf` (`main`) · **Pi version measured:**
> 1.5.2
> **Basis:** `aidw/agents.py`, `aidw/config.py`, `docs/specs/02-architecture.md` §§5.1, 5.2, `docs/specs/08-decisions.md` §17 (row `Z24`), 18; Pi's
> own `docs/cli.md`, `docs/mcp.md`, `docs/security.md`, `CHANGELOG.md` (1.0.4) and its core
> allowlist predicate. Human-only explainer — where this file and `docs/specs/` disagree,
> **docs/specs/ wins**, then fix this file.

## Short answer

**No — `tools:` does not gate MCP.** Each agent config's `tools:` list becomes Pi's `--tools`,
and since **Pi 1.0.4** a `--tools` allowlist *keeps* MCP tools: an MCP tool is dropped only when
an allowlist entry begins `mcp__`. So an agent configured `tools: [read, bash, write, edit]` can
still reach every tool of every configured MCP server — through `codemode` (which Pi *adds* to
the active set itself) or `tool_search`.

The only `tools:` shape that actually removes MCP tools is an **empty** list, because AIDW then
passes `--no-tools`.

And the flag AIDW emits for `mcp_config:`, `--mcp-config`, **is not Pi's flag at all** — on a
stock Pi it is an unknown option. Servers normally arrive from Pi's own `mcp.json` files, which
no agent config controls.

---

## 1. What AIDW emits, and nothing else

```python
# aidw/agents.py:128-132 — the only tool-selection flag AIDW emits
# Tool allowlist (deny-by-default). Empty means no tools at all.
if agent.tools:
    argv += ["--tools", ",".join(agent.tools)]
else:
    argv += ["--no-tools"]

# aidw/agents.py:142-143 — emitted only when the agent config sets `mcp_config:`
if agent.mcp_config:
    argv += ["--mcp-config", str(agent.mcp_config)]
```

(The `--skill`, `--extension` and `--prompt-template` lines between them are elided.)

There is no `--no-mcp`, no `--exclude-tools`, and no config key for either. Everything MCP-shaped
is therefore decided by the user's Pi installation and by the servers' own configuration — not by
`agent-configs/*.yaml`.

| `agent-configs/*.yaml` `tools:` | AIDW's argv | MCP tools |
|---|---|---|
| `[read, bash, write, edit]` | `--tools read,bash,write,edit` | **kept** — registered and callable via `codemode`/`tool_search` |
| `[]` (or omitted) | `--no-tools` | **removed** |
| any entry `mcp__radius__*` | `--tools …,mcp__radius__*` | **filtered** to entries that match |
| anything + `mcp_config:` | `… --mcp-config <path>` | unchanged — that flag does not gate anything |

---

## 2. Why `--tools` does not remove them (the actual rule)

Pi 1.5.2's core allowlist predicate, verbatim:

```js
_isAllowedTool(name) {
  return this._excludedTools?.(name)            ? false
       : (!this._allowedTools || this._allowedTools(name)) ? true
       : !this._allowlistFiltersMcp && isMcpToolName(name);
}
// _allowlistFiltersMcp = allowedToolNames.length === 0
//                     || allowedToolNames.some(entry => entry.startsWith("mcp__"))
```

Three things follow, and they are the whole contract:

1. A non-empty allowlist that names no `mcp__` tool **does not filter MCP** — `mcp__*` names fall
   through the last line.
2. An **empty** allowlist (`--no-tools`) sets `_allowlistFiltersMcp`, so MCP tools are refused.
3. **One** `mcp__` entry flips the whole allowlist into MCP-filtering mode, so from then on MCP
   tools must match an entry.

Pi's CLI docs say the same in prose (`docs/cli.md`):

> "`--tools` selects the tools declared to the model. It does not remove MCP tools, whose reach
> is set by their exposure … Once an entry starts with `mcp__`, `--tools` filters MCP tools too."

### This is a Pi behaviour change, and AIDT's design was written before it

Pi's `CHANGELOG.md` under **1.0.4** (2026-10-05):

> "Fixed `--tools` removing MCP tools, which left `pi --tools codemode` without any MCP servers.
> `--tools` now keeps MCP tools unless an entry starts with `mcp__`."

Before that, `--tools` *was* a strict allowlist over MCP tools — which is exactly what
`docs/specs/02-architecture.md` §5.2, `docs/specs/09-risks-and-acceptance.md` §18 recorded in Phase 1, when AIDW's argv was verified against Pi 0.85.x (a
release that predates MCP support entirely). That statement is now superseded by §17 `Z24`; §18's
row says so and points here.

---

## 3. Registration is not reach: exposure decides

An MCP tool being *allowed* does not mean the model sees it. Each server's `exposure` (set in
`mcp.json`) decides how it is reached:

| Exposure | Declared to the model? | How it is called |
|---|---|---|
| `codemode` (**default**) | No. The server is listed in the prompt's `mcp_servers` section with its description | From a `codemode` script (`searchTools()`, `describeTool()`, `ALL_TOOLS`, then `tools.mcp__server__tool(...)`) — and Pi **auto-activates `codemode`** for such a server |
| `deferred` | No | `tool_search` loads a match into the next model call; Pi auto-activates `tool_search` for such a server |
| `direct` | Yes, like a built-in — but only when the allowlist names or matches it | Directly, and from `codemode` |
| `hidden` | No | Unreachable (registered only) |

The auto-activation is the part that surprises people. The MCP extension's `ensureDiscoveryActive`
adds `codemode`/`tool_search` to the active tool set when an enabled server needs them — it does
*not* ask whether `--tools` listed them:

```js
if (needsCodemode && hasCodemode && autoEnableCodemode && !active.includes(CODEMODE_TOOL_NAME)) {
  activate.push(CODEMODE_TOOL_NAME);
}
```

So a stage invoked as `pi --tools read,bash …` can end up with **three** effective tools:
`read`, `bash`, `codemode` — and `codemode` can call every tool of the configured servers.

Two mitigations exist at the server: `exposure: "hidden"` (or a `toolExposure` map that hides
individual tools) and `enabled: false`. Both are the *user's* `mcp.json`, in the user's home
directory or the target repo — not something AIDW reviews.

---

## 4. Where the servers come from (no agent config involved)

| Source | Read when | Gated by an agent config? |
|---|---|---|
| `~/.pi/agent/mcp.json` | Always, for that user | No |
| `<target>/.pi/mcp.json` | Only under **project trust** | No — but see `--approve` below |
| `mcp_config:` → `--mcp-config <path>` | Only if Pi has an extension that registers the flag | Only in the sense that the flag is in that agent's argv |

### `--approve` is project trust, and AIDW always passes it

`build_argv` hardcodes `-p --approve` (`aidw/agents.py:107`). Pi documents `--approve` as
"Trust project-local files for this run", and `docs/security.md` puts it first in the trust
decision order. Consequences for a stage:

- The target repo's `.pi/mcp.json` servers **do** load on every AIDW stage.
- So do the rest of Pi's trust-protected project resources: `.pi/settings.json`,
  `.pi/extensions`, `.pi/skills`, `.pi/prompts`, `.pi/SYSTEM.md`.
- Therefore "the agent only has the tools in its config" is already untrue for **extensions**
  as well as MCP: a project extension can register a tool, and a user extension can register one
  for every run.

### `mcp_config:` / `--mcp-config` is an extension flag

`--mcp-config` appears nowhere in Pi's documentation, and stock Pi 1.5.2 rejects it:

```
Error: Unknown option: --mcp-config
```

It is registered by a user-installed extension — on the machine where this was measured,
`pi-mcp-adapter`, whose presence is why `pi --help` lists it under **Extension CLI Flags** next
to `--mcp-project-servers`. On a Pi without such an extension, an agent config that sets
`mcp_config:` fails the stage at argv parsing (exit 1, no model call), which is loud — but the
config's *intent* ("these are my agent's servers") is never actually enforced by Pi.

Pi's own MCP configuration is the two `mcp.json` files above. If you want a stage to use a
specific server set, the reliable lever today is the user-level/project `mcp.json`, not
`mcp_config:`.

---

## 5. What this means for AIDW's own agents

- **`READ_ONLY_AGENTS` is a config-list check.** `aidw/config.py:47` lists `task-reviewer` and
  `code-reviewer`, and `_load_agent` warns when their `tools:` contain `write`/`edit`
  (`READ_ONLY_MARKERS`). Both ship `tools: [read, bash]`. That proves nothing about MCP: an MCP
  write tool is not in `tools:`, and `codemode` is added by Pi. A reviewer's read-only property
  is over Pi's built-in and extension tools.
- **"Deny-by-default" is scoped.** §5.2's claim holds for built-in/extension/custom tool names —
  the allowlist's real purpose — and not for MCP.
- **Per-stage metadata is unaffected.** `model`/`thinking`/`timeout_seconds` overrides do not
  change any of this.
- **`mcp_config:` in a shipped or repo-overridden agent config is a portability risk**, because
  its flag depends on the user's Pi extensions.

---

## 6. What actually blocks MCP

| Lever | Scope | AIDW support today |
|---|---|---|
| `tools: []` → `--no-tools` | That stage, all tools including MCP | Yes — set an empty `tools:` list |
| `--exclude-tools 'mcp__*'` | That run, after all other selection | No flag, no config key |
| `--no-mcp` | That run, built-in MCP off entirely | No flag, no config key |
| `exposure: hidden` / `toolExposure` / `enabled: false` | Server (and individual tools), for everyone | User/target `mcp.json` only |
| Disable built-in MCP: `"extensions": ["-builtin:mcp"]` | That Pi install | User settings only (and an adapter may replace it) |

If a repo or a stage genuinely must not reach MCP, today's only AIDW-side answer is an empty
`tools:` list on that agent — which also removes the built-ins the stage needs, so a planner
change (`no_mcp`, or an automatic `--exclude-tools 'mcp__*'` for `READ_ONLY_AGENTS`) is a real
decision, not a docs edit. §17 `Z24` records it as not-done on purpose.

---

## 7. Check your own machine

```bash
pi --version                       # 1.0.4 is where --tools stopped removing MCP tools
pi mcp list                        # connects every enabled server, prints tools + errors
cat ~/.pi/agent/mcp.json 2>/dev/null     # user-level servers: always read
cat <target>/.pi/mcp.json 2>/dev/null    # project servers: need project trust
jq -r '.extensions // empty' ~/.pi/agent/settings.json   # "-builtin:mcp" = adapter territory
```

Then read one agent's argv instead of guessing:

```bash
cd /path/to/aidt
uv run --frozen python -c "
from pathlib import Path
from aidw.agents import build_argv
from aidw.config import load_all
agents, _ = load_all(Path('.'), Path('/path/to/target'))
print(' '.join(build_argv(agents['task-reviewer'])))
"
```

Two servers configured at default exposure make that argv a stage that *can* call MCP, whatever
`tools:` says.

---

## See also

- [`docs/specs/`](../../docs/specs/) §5.1 (`mcp_config` comment), §5.2 (allowlist semantics), §17
  `Z24` (this contract, with what was measured vs read), §18 (the superseded Phase-1 row).
- [`agents-md-context-injection.md`](agents-md-context-injection.md) — the sibling question about
  what else arrives in a stage's context and where it comes from.
- Pi's own [`docs/mcp.md`](https://github.com/earendil-works/pi/blob/main/docs/mcp.md) (server
  config, exposure) and [`docs/cli.md`](https://github.com/earendil-works/pi/blob/main/docs/cli.md)
  (`--tools`, `--exclude-tools`, `--no-mcp`).
- [`FAQ.md`](../../FAQ.md) — the root index this document is listed from.
