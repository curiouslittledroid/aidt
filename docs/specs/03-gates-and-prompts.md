## 6. Human-in-the-loop gates

Every gate is skippable. `--yes` approves all gates in a run; `--skip-gates <name,...>` skips
specific gates; `--deny-gates <name,...>` refuses specific gates and is checked before both, so
an explicit refusal cannot be overridden by a blunter approval. Every decision and skip is
written to `state.json` with timestamp and mechanism (`human`, `human-default`, `human-denied`,
`--yes`, `--skip-gates`, `--deny-gates`, `noninteractive`).

**The interactive default is approve**: Enter at a prompt approves, and the marker reads
`[Y/n]`. `--gate-default deny` (or `AIDW_GATE_DEFAULT=deny`) restores the strict `[y/N]` prompt;
the CLI flag wins over the environment variable. `human` means the human typed `y`,
`human-default` means Enter accepted an approve default — the distinction is kept so an audit
can tell consent from convenience.

| Gate | Workflow | Default behaviour | Skip flag |
|---|---|---|---|
| `approve-task-prompt` | `prompt` | Optional. After the review loop returns `Approve`, show the verdict + prompt path and ask to proceed. Not required by default; enable with `--require-approval`. | `--require-approval`, `--yes`, `--skip-gates approve-task-prompt` |
| `approve-implementation-pr` | `implement` | After the record stage, show gate results and ask before the PR stage commits, pushes, and opens the PR. | `--yes`, `--skip-gates approve-implementation-pr` |
| `confirm-review-publish` | `review` | **Not used by default** (see below). | n/a |
| `approve-followups` | `fix`, `approve-followups` | At entry, list the PR's open child issues with their GitHub state and ask which to approve; runs the approval stage. | `--yes`, `--skip-gates approve-followups` |
| `approve-fix-pr` | `fix` | After each fix + re-review, before the fix is considered done (i.e. before moving to the next issue). | `--yes`, `--skip-gates approve-fix-pr` |

**Review publishing is deliberately ungated (decision E2).** `aidw review` runs the code review
and, when findings exist, immediately publishes the parent + child issues **without** a human
confirmation prompt inside the run. Human review happens **on GitHub** between `aidw review` and
`aidw fix`. To make this safe:

- `review-publisher` runs with `--tools bash` only; all writes go through
  `publish_review_followups.py`, which is idempotent and validates the manifest.
- `aidw review --dry-run` renders the manifest, prints exactly what would be created, and
  performs no writes.
- Children are created `decision-pending`; no code is written until `aidw fix` approves them.
- The publish stage carries a read-only postcondition (`github.verify_published`), so an agent
  that exits 0 without publishing fails the stage (§8.3, §10).

Gate UI: `gates.py` prints a compact summary to the TTY and reads a line from stdin. In
non-interactive/CI contexts (`--yes`, `AIDW_NONINTERACTIVE=1`, or no TTY), unapproved gates fail
closed with a clear message unless an explicit flag approves them. The approve default is
**not** an auto-approval: it only decides what Enter means for a human at a terminal, so a
scripted run still needs `--yes` or `--skip-gates`.

---

## 7. Prompts and helper scripts

### 7.1 Defaults and overrides

`prompts/` in the toolkit is AIDT's **own** source of truth for the default prompts. It holds
every prompt and every helper script the workflows invoke, including the review-followup Python
tools; it is edited freely as the workflows evolve, and the toolkit never mirrors or compares it
against any other prompt directory.

The library is **14 prompts**: six generic, five neutralised against repo-specific tooling, and the
three (S1) that the *default* chains invoke — `task-prompt.md` (`P1`), `update-traceability.md`
(`I3`) and `update-architecture.md` (`I4`) — which were rewritten product-free at cutover because a
target repo with no `aidw/` folder must still run. Product-specific prompts are not part of this
library at all: the repo that owns them ships them under its own `aidw/prompts/`, shadowing by
filename. §17 S1 records the split; `docs/migration/prompt-classification.md` is the inventory.

Resolution is per prompt, per stage (D4/D14, §12.3): a target repo may **shadow any prompt by
filename** under `<target>/aidw/prompts/`, or point a stage at an explicit path, and only what
it does not override falls back to the toolkit default. `prompts/scripts/` stays toolkit-side
in every case: the helper scripts are GitHub bookkeeping, not repo-specific, and a target repo
has no scripts tree to shadow them with.

A shipped prompt cites the design of record as **`the AIDT decision log (Zxx)`** — the surviving
decision ids comma-separated where a site carries two, with **no path and no section number**
(settled in §17 Z77). The form is neutral prose naming the log, because a prompt is rendered into
a *target* repo: a path into this repository's document set would dangle there or, where the
target has its own `docs/specs/`, resolve into the target's own documents, while the ids name the
rows in `docs/specs/08-decisions.md` §17 that carry the maintainer trail. `prompts/test.md`,
`prompts/task-prompt.md` and `prompts/task-review.md` carry the form today, and
`tests/test_prompt_neutrality.py` asserts it on the **rendered** text (§7.3), never the template.

### 7.2 Frozen GitHub contracts (D5)

Some strings in this tree are **already written into live GitHub issues** in Mythical Forge, the
product repo where AIDT was first used: the three review-followup **marker templates** (parent,
child, summary), the six **label** names with their exact colours and descriptions, and the
three exact-match **comment bodies** (`Status: in progress`, `Status: fixed`, `Decision: approve-fix`)
in `prompts/scripts/review-followup/constants.py`.

The freeze is the contract (EXTRACTION.md §3.9):

- The marker templates and label definitions are **per-repo configuration**
  (`github.markers.*`, `github.labels.*`, §12.1) whose **defaults are today's literals**. A repo
  that pins those literals in its `aidw/config.yaml` sees not one character of any existing
  issue change; a repo that has never run the workflows gets those defaults.
- They are therefore **not** toolkit brand constants. They are one repo's historical values,
  preserved as defaults so the migration is a no-op.
- Parent lookup is an **exact string match** (`find_parent_issues` in the bundled `aidw/github.py`), and
  the comment bodies are compared with **strict `==`** (the bundled `logic.py`). No whitespace
  normalisation, no case folding, anywhere in that path.
- Renaming a marker or label orphans every existing parent/child and causes duplicate issue
  creation on the next publish. Changing them for a repo that already has issues is a one-time
  marker/label migration across open issues and is explicitly out of scope (EXTRACTION.md §9).

The freeze is guarded by tests, not by convention: `tests/test_baseline_verbatim_golden.py`
loads `prompts/scripts/review-followup/constants.py` **as of the `baseline-verbatim` tag** and
asserts the resolved marker templates, every label colour/description and the exact-match
comment bodies are byte-identical — both through `resolve_config` and through
`TOOLKIT_DEFAULTS.github`. It fails loudly (never skips) when the tag is missing, which is why
CI checks out full history.

The values themselves, the label table and the worked config example live in
`docs/specs/target-repo-config.md` (`github:` section) and in
`docs/specs/aidw-config.schema.json`; this design does not restate them.

Prompt/script compatibility is a contract in the same sense: the exact strings the
review-followup scripts rely on are declared in `constants.py` and must be changed together with
the prompts that document them.

### 7.3 Prompt rendering (decision D2)

`prompts.py`:

1. Reads the prompt file (UTF-8).
2. Strips a leading YAML frontmatter block (`---` … `---`) — it is Pi template metadata, not
   message content.
3. Replaces positional tokens `$1`…`$n` with the stage's variables. Only `$` followed by digits
   is substituted, so shell references such as `$runner` and `$pr` inside prompts are untouched.
4. Appends the target repo's `aidw/conventions.md` where the prompt is one that takes it
   (D16; labelled with its source). The root `AGENTS.md` is **not** appended: Pi already
   delivers it as project context at `cwd` = target root (§5.5), so the renderer's copy
   duplicated the same file in every stage that takes conventions. A prompt whose *resolved*
   file declares the frontmatter marker `append_agents_md: true` opts back in — the escape
   hatch for a repo whose agents set `no_context_files: true` and would otherwise lose
   `AGENTS.md` entirely — and then both sources are appended in D16 order (`AGENTS.md` first).
   The marker is read from the resolved prompt path, never from the toolkit default or a
   stage id, and only the YAML boolean `true` counts: absent, `false`, a quoted string, a
   malformed value, a frontmatter-less prompt and a missing file all mean dropped (C1.1, §17).
   The **read** channel is untouched by the injection split: `read_conventions_sources`/
   `CONVENTIONS_SOURCES` still return both sources in D16 order, and the prompt workflow's
   evidence bundle (`aidw/workflows/prompt.py:_gate_block`) reads its gate commands from
   either one. C1.2 extends only what that reader recognises (docs/specs/04-workflows.md §8.1): a gate list may
   open with `## Gates` **or** `## Gate commands`, plus the target's optional top-level
   `gates_heading` — the full `## `-prefixed heading line, matched verbatim by the same
   prefix rule. Recognition is a `startswith` test, never `==`, so a suffixed canonical
   heading such as `## Gates — run exactly these` still matches. The recognised set and both
   pure helpers live once in `aidw/prompts.py` (`GATES_HEADINGS`, `is_gates_like_heading`,
   `is_recognised_gates_heading`); the bundle reader imports the tuple as `_GATES_HEADING`
   and `aidw doctor` imports the same objects, so the two cannot drift.
5. Appends the target repo's **resolved gate commands** where the prompt is one that records
   gate outcomes (C1.3): the five resolved basenames `impliment-task.md`, `test.md`,
   `fix-next-review-followup.md`, `record-implementation-results.md` and `code-review.md`
   (`aidw/prompts.py:GATE_PROMPTS`) receive the block verbatim under one source-labelled header,
   `## Resolved gate commands (AGENTS.md + aidw/conventions.md)`. The block is resolved once,
   by `aidw/prompts.py:resolved_gate_block`, from `read_conventions_sources` in D16 order using
   step 4's heading recognition plus the target's declared `gates_heading` — the *same*
   resolution the evidence bundle uses, because `aidw/workflows/prompt.py:_gate_block` is now a
   thin wrapper that maps its `None` to `unavailable`. It is appended **after** step 4's
   conventions block, and the prompt keeps its own `aidw gate run <key> $SCOPE -- <command>`
   wrappers and key/scope guidance: a repo's gate section is bare commands, so the injection
   supplies the commands, never the wrapper. A prompt outside the five, and a repo that
   resolves no block, both leave the text **byte-identically** unchanged — the renderer never
   injects an `unavailable` note, which is the evidence bundle's degrade, a different consumer.
   Where a prompt is in both this set and `CONVENTIONS_PROMPTS`, the full `aidw/conventions.md`
   append may also contain its gate section; the focused resolved block is the authoritative
   presentation of the commands and its header appears exactly once (Z17).
6. Returns the rendered text, which `pi.py` passes as the final message on stdin to `pi -p`.

The wrapper does **not** rely on Pi's `/` prompt-template expansion: CLI invocation would not
expand it, and rendering in Python keeps the transform testable.

### 7.4 External dependencies

- The Archify skill referenced by `/update-architecture` is machine-local
  (`~/.pi/agent/skills/archify/`). `aidw doctor` checks for it and reports a warning if absent;
  the architecture stage only needs it when a diagram changes.
- A target repo's `.mcp.json` (if any) is passed via `--mcp-config` for agents that list MCP
  tools; the toolkit's own `.mcp.json` is absent and the doctor check warns rather than fails.
- `gh` authentication, `pi` authentication and any cloud profile come from the environment
  (§12.4).

---

