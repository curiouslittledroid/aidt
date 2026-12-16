## 9. Run state, artifacts, and resumability

### 9.1 Layout

Run state lives in the **state root**, keyed by repo slug, never in a working tree
(EXTRACTION.md §3.10, D18, R8). The run directory is
`<state root>/<repo-slug>/runs/<run-id>/`, with a branch lock at `locks/<branch>.lock`:

```text
<state root>/<repo-slug>/
├── runs/
│   └── <utc-stamp>-<task-or-pr>-<workflow>/
│       ├── state.json
│       ├── run.log
│       ├── stages/
│       │   ├── impliment-task.jsonl      # raw pi --mode json stream
│       │   ├── impliment-task.out.txt    # final assistant message (human-readable)
│       │   ├── impliment-task.meta.json  # argv, model, prompt source, session id, duration, exit, usage
│       │   ├── task-review-1.evidence.md # per-review/fix evidence bundle (H3)
│       │   └── task-review-fixes-1-1.prompt.md  # fix-stage input snapshot (H5)
│       ├── artifacts/
│       │   ├── task-prompt.path
│       │   ├── findings.json
│       │   └── review-manifest.json
│       └── prompts/
│           └── impliment-task.rendered.md
└── locks/
    └── <branch>.lock                     # one run per branch/worktree
```

- `state root` = `$AIDW_STATE_DIR` if set, else `<workspace root>/.aidw/state`, else
  `~/.aidw/state`; `<repo-slug>` is `owner-name` from `origin` when available, else the
  workspace-root basename, so a shared fallback state root cannot collide between repos.
- In the supported bare + sibling-worktree layout the state root is outside every working tree,
  so `git worktree remove` can never delete a run. AIDT **warns** when the state root falls
  inside a working tree (the single-checkout case), and **fails** when the workspace root is
  itself a registered worktree of the same repository — that layout would register the state
  root inside a prunable tree (`aidw/layout.py`).
- `locks/` holds exactly one lock per **resolved worktree path** (`aidw/lock.py`). The key is
  the worktree path, not the branch: EXTRACTION.md §3.10's `<branch>.lock` is shorthand that is
  only valid under the one-branch-one-worktree fact, and a detached-HEAD worktree has no branch
  at all. The lock is taken immediately before the run record is created and released on every
  exit path; a live peer in the same worktree is refused with exit 4 and writes no run state.
  A `--dry-run` takes the same lock — so a peer is refused with exit 4 there too (§19 item 8) —
  and then creates no run at all (§9.4).
- Three different serializations exist and must not be conflated: this lock is **one run per
  worktree**, held for the whole workflow and cross-process; `runner._STATE_LOCK` serializes
  `state.json` writes between concurrent *stages inside one run* (`--parallel`) and is
  in-process only; and `<run_dir>/state.json.lock` (§9.2) serializes the read-modify-write of
  one run's file between the workflow process and every `aidw gate run` subprocess it spawns.
  A worktree-keyed lock in that third position would refuse every gate subprocess, because the
  workflow holds the worktree lock for its whole lifetime.

### 9.2 `state.json` (schema)

```json
{
  "schema_version": 1,
  "totals": { "input_tokens": 193, "output_tokens": 16, "cost_usd": 1.23 },
  "run_id": "20251106T090000Z-00-E9.1-implement",
  "workflow": "implement",
  "created_at": "2025-11-06T09:00:00Z",
  "repo_root": "/home/me/aidt-workspace/00-E9.1",
  "toolkit_version": "0.1.0",
  "config_schema_version": 1,
  "config_hash": "sha256:9f2c…",
  "git": { "branch": "00-E9.1", "base": "main" },
  "task": {
    "phase": "00", "epic": "E9", "task": "E9.1",
    "prompt_path": "docs/task-prompts/00-E9.1-prompt.md"
  },
  "pr": { "number": 42, "url": "https://github.com/…" },
  "strict": false,
  "stages": [
    {
      "name": "impliment-task",
      "agent": "implementer",
      "model": "<provider/model>",
      "session_id": "aidw-20251106T090000Z-00-E9.1-implement-implementer",
      "status": "succeeded",
      "started_at": "...", "ended_at": "...",
      "exit_code": 0,
      "stop_reason": "stop",
      "attempts": 1,
      "duration_seconds": 812.4,
      "generation_seconds": 0.5,
      "tool_seconds": 780.1,
      "tool_breakdown": { "bash": 700.0, "read": 60.1, "edit": 20.0 },
      "output_tokens_per_second": 32.0,
      "cost_usd": 1.23,
      "usage": { "input_tokens": 193, "output_tokens": 16, "cache_read": 50432,
                 "cache_write": 0, "reasoning": 0, "total_tokens": 50641, "cost_usd": 1.23 },
      "log": "stages/impliment-task.jsonl",
      "rendered_prompt": "prompts/impliment-task.rendered.md",
      "artifacts": {}
    }
  ],
  "gates": [
    { "name": "approve-implementation-pr", "decision": "approved",
      "mechanism": "human", "at": "..." }
  ],
  "gate_outcomes": [
    { "key": "suite", "command": ["uv", "run", "--frozen", "pytest"],
      "tree": "<content-tree id>", "status": "passed", "stage": "record",
      "at": "...", "exit_code": 0, "duration_seconds": 391.2,
      "summary": "412 passed", "ignored": ["docs/implementation-results"] }
  ],
  "status": "succeeded",
  "resume": { "next_stage": null }
}
```

`totals` is derived on every save: it sums the `usage` counters of all recorded stages (with a
stage's `cost_usd` as the fallback when a record has no `usage`), giving the run's combined
input tokens, output tokens, and cost.

**What produced the run** (E8.2, EXTRACTION.md §3.11, D9/D10) is recorded alongside the state
schema:

- `toolkit_version` is always `aidw.__version__` — never a `git`/`uv` shell-out or a
  `pyproject.toml` parse.
- `config_schema_version` is the **config** schema version that resolved, `None` for a repo with
  no `aidw/` folder (a config file must declare it and it has no toolkit default). The bare
  `schema_version` key above is the **state** schema, and `load` refuses a mismatch on it, so
  the two are deliberately named differently.
- `config_hash` is `sha256:<hex>` over `json.dumps(resolved.to_dict(), sort_keys=True)` — the
  same object `aidw config show --json` prints, so an operator can reproduce the fingerprint.
  Hashing the *resolved* mapping (each leaf carries its provenance) is what makes it mean "the
  config this run used": a declared `max_revisions: 3` fingerprints differently from the
  default `3`.
- All three are **additive at the same `SCHEMA_VERSION`** and default to `None`, so a
  `state.json` written before them still loads. `aidw exec` records `toolkit_version` only,
  because it resolves no target config.

`task` is a free-form mapping and grows the same additive way (H1.3, §9.4). Besides the
run's roadmap coordinates it carries the blocked-run continuation's provenance: the stage
records give `phase`/`epic`/`task`/`title`, a `--resume` fix-cycle continuation adds
`effective_max_revisions` (the extended budget it ran the loop under: recorded review count +
1, so the extension is visible rather than inferred from two gate records), and a
`--from-prompt` continuation adds `from_prompt` = `{"path": <the supplied path>, "hash":
"sha256:<hex>"}` over the bytes it copied onto the canonical prompt path — the `config_hash`
convention, reproducible with any sha256 tool. Both are per-run values, not schema fields, and
`SCHEMA_VERSION` does not move: a `state.json` written before them still loads, and a run may
hold both a stale `effective_max_revisions` (from an earlier fix cycle) and a `from_prompt`
entry, which is why each continuation's gate `detail` reports the budget it actually ran
under.

`gate_outcomes` records every `aidw gate run <key> -- <command>` verification result with the
**content-tree identity** it ran against, its origin (`stage`, `at`, `command`), its status,
exit code, duration, a one-line summary and the repo-relative prefixes it declared it cannot
read. A later stage asking for the same key against identical content is handed
`reused: gate 'suite' passed for tree <id> at <time> by stage '<stage>' (<summary>)` instead of
re-running it. The identity deliberately excludes `HEAD` (the PR stage commits the very tree it
gated); anything unprovable — no resolvable base, no run to cite, a different command under the
same key, a differently declared scope, a previous failure — means the gate executes. Human gate
decisions live in `gates`; the two lists are different questions and are never merged.

**Two writers, one file, one lock** (H0.1). `state.json` is written by two kinds of process:
the workflow (`aidw/state.py:save` — the whole state) and each `aidw gate run` subprocess a
stage's agent spawns (`aidw/state.py:append_gate_outcomes` — outcomes only). Both hold the
per-run lock file **`<run_dir>/state.json.lock`** — `fcntl.flock(LOCK_EX|LOCK_NB)`, descriptor
opened fresh per acquire, file never unlinked, colocated with `state.json` and deliberately
*not* under `locks/` (§9.1's non-conflation) — around their whole read-modify-write, and both
publish through a temp file created in the run directory, fsynced, then `os.replace`d. Readers
therefore take no lock at all and never see a half-written file. Neither writer drops the
other's rows: `save` reloads inside the lock and merges the `gate_outcomes` already on disk
into the payload it publishes, and the gate path reloads and appends rather than rewriting the
run, so a stage record written while a gate command was executing survives it. The merge
collapses only byte-identical rows; two outcomes that differ in any field both survive, because
two processes that both ran a command are two pieces of evidence (T1). An unreadable
`state.json` is never overwritten — the write fails closed rather than deleting evidence nobody
could parse.

The same refusal is what the read side offers: :func:`load` raises ``ValueError`` for every
malformed class — a document that is not a JSON object, a missing or non-string
``run_id``/``workflow``/``created_at``/``repo_root``, a ``schema_version`` mismatch, and a list
or mapping field of the wrong shape (``stages: {...}``, ``git: "main"``) — and never an
``AttributeError``/``TypeError`` out of the field walk, because ``list_runs`` and
``observability.sync`` skip exactly the ``ValueError``/``OSError``/``json.JSONDecodeError``
classes and must skip a damaged run rather than abort over it
(docs/specs/run-observability.md §9, docs/specs/08-decisions.md §17 Z94). Z95 extends the
same refusal one level deeper, to the entries inside ``stages``/``gates``/``gate_outcomes``:
an entry missing its required keys (``stages: [{}]``) or carrying a container of the wrong
shape (``usage: "oops"``, a non-list ``command``) is the same ``ValueError``, for the same
reason — ``StageRecord(**...)`` raises ``TypeError`` for the first and ``RunState.totals()``
raises ``AttributeError`` for the second, and neither class is in any skip set. A field that is
**absent** still takes its default: refusing a shape is not a stricter schema version, so
``SCHEMA_VERSION`` does not move and an older record still loads. Z96 refuses the *scalar* the
same way: ``json`` parses ``1e999`` as ``inf``, which ``float()`` takes, so
:func:`RunState.totals` — which the index calls before its own derivations — converts every
usage/cost scalar through one finite-checking helper and refuses a non-finite or
un-convertible value as the same ``ValueError``, never the ``OverflowError`` bare
``int(inf)`` raises.

The per-stage throughput fields are stored, not aggregated: two stages of the same model in one
run stay separate. `generation_seconds` is the time Pi spent generating assistant messages,
measured from the monotonic instant AIDW read each event (Pi timestamps nothing itself); prompt
prefill and every tool call fall outside it, so `output_tokens_per_second` is generation speed
rather than effective wall-clock throughput. `tool_seconds` is the complementary measure: the
sum of Pi's per-call `durationMs` recorded on `tool_execution_end`, or, for a stream that
predates that field, the interval between each `tool_execution_start` and its end; prompt
prefill and assistant generation are excluded. `aidw runs show` prints a `timing:` line per stage
that attributes the whole stage wall time: `tools` is `tool_seconds` and `ai` is the remainder —
model prefill, generation, provider wait and subprocess startup — so the two figures add up to
`duration_seconds` instead of leaving the reader to wonder where the rest went. A `tools:` line
then breaks `tools` down by name (longest first, summed from the same calls, so the parts add up
to the total), showing which tool actually consumed the time. Because the persisted JSONL
carries `durationMs`, the show command recovers both figures for a run recorded before the
fields existed (display-only; the run is not rewritten). Each field is `null` when its window
was not measured; they are additive to the existing schema — `schema_version` does not move — so
runs written before the fields existed still load.

A stage that records token spend at a zero cost is a **pricing gap, not a free run**: Pi
computes cost from the resolved model's price table, so a `models.json` `models` entry that
shadows a catalog model without carrying `cost` (the fix is a `modelOverrides` entry, which
merges instead of replacing) reports `$0.0000` for real tokens and leaves the agent's
`max_cost_usd` ceiling unenforceable. AIDW warns once per such stage — `WARN stage <name>: …` in
`run.log` — and repeats it as a `note:` line in the stage block (§9.3). Local providers
(`ollama`) are exempt, because there zero is the truth.

`stages/<name>.meta.json` carries the same counters — including `generation_seconds` and
`output_tokens_per_second` — plus the prompt provenance — `stage`, `agent`, `prompt_source` (the
prompt file the stage was rendered from: a toolkit `prompts/*.md` file, a target
`aidw/prompts/*.md` override, or an absolute path when `aidw exec` was given one) and
`rendered_prompt` — so "which prompt did this stage actually use?" is answerable from the
stage's own metadata.

It also carries **`attempts_detail`** (H1.1): one entry per Pi attempt that actually ran, each
recording that attempt's own `session_id`, `exit_code`, `stop_reason`, `usage` and
`generation_seconds`/`tool_seconds`. A retry overwrites the stage JSONL and the meta's `argv`
still describes the first attempt, so without this list the first attempt's cost would be
unrecoverable; `attempts` is its length. Usage and timing are captured before a retry fires and
therefore stay the **sum** of the attempts that ran — never summed tokens over one attempt's
generation seconds — so `output_tokens_per_second` remains a true rate on a retried stage.

A stage record also carries **`rendered_chars`** (H2.1): `len(rendered)`, the character count
of the very string written to `prompts/<stage>.rendered.md`, so "how big was this prompt, and
what did it cost in context?" is answerable from one record beside `usage.input_tokens`. It is
recorded for the `prompt` review loop's head stages (`task-review-<n>`) only, and only on the
real-run path: `run_stage` renders and records every stage and also serves `--dry-run`, so an
unscoped write would put a size on author/fix stages and change the dry-run plan. Everywhere
else it keeps its `None` default and serialises as `rendered_chars: null` — **additive at the
same `schema_version`** (the `stop_reason`/`attempts` precedent), so an older `state.json`
still loads. One `run.log` line names the stage and the size.

### 9.3 Stage reporting

Every stage prints a block to stdout when it finishes, derived from the stage record so the live
output and the recorded evidence cannot drift apart:

```text
stage:  task-review-1 [succeeded] model=openrouter/meta/muse-spark-1.3 132.3s cost=$0.0287 32.0 out-tok/s
        usage: total=50.6k in=193 out=16 cache_read=50.4k cache_write=0 reasoning=0 cost=$0.0287
        out:   <state root>/<repo-slug>/runs/<run-id>/stages/task-review-1.out.txt
```

The head line's `out-tok/s` is `usage.output_tokens` divided by `generation_seconds`; it is
omitted for a stage that generated nothing. `aidw runs show` prints the same value from
`state.json`.

An unpriced stage (tokens recorded, cost `$0.0000`) adds a `note:` line so the gap is explained
next to the zero that hides it:

```text
stage:  I2 impliment-task [succeeded] model=openrouter/deepseek/deepseek-flash-latest 248.9s
        usage: total=936.0k in=42.7k out=19.2k cache_read=874.0k cache_write=0 reasoning=12.2k cost=$0.0000
        note:  936.0k tokens with $0.0000 cost — openrouter/deepseek/deepseek-flash-latest has no pricing; check models.json (a "models" entry replaces catalog pricing, a "modelOverrides" entry merges)
        out:   <state root>/<repo-slug>/runs/<run-id>/stages/impliment-task.out.txt
```

A workflow prefixes its own stage id (`stage:  I2 test [succeeded] …`), a failed stage reports
`error:` instead of usage, and `aidw runs show` prints the same fields from `state.json`. Review
stages always point at their `.out.txt`, so the verdict text is one path away. A task-prompt
review that requests changes reports the parsed finding count and a per-finding fix line, for
example `verdict: Request changes — 3 findings (2 should-fix, 1 could-fix)` followed by
`fix 1.1/3: …` for each blocking finding and one `fix 1.3/3: 2 could-fix findings combined` stage
for the rest.

**While a stage runs**, an interactive terminal shows a live progress line on stderr, fed by the
JSON events Pi streams (never by the transcript, which stays on stdout):

```text
▶ task-review-1 (task-reviewer) model=openrouter/meta/muse-spark-1.3
  ..*+.+.+.**
```

`.` is a heartbeat — nothing new for 10s, Pi is still working; `*` is a completed model response;
`+` is a tool call. A dot per response alone would still leave multi-minute silences on the long
review stages, which is why the heartbeat exists. Progress is enabled only when stderr is a
terminal, so CI logs and piped runs stay clean; `--progress` / `--no-progress` overrides that.
Under `--parallel` the two concurrent stages' lines interleave.

`status` ∈ `running | succeeded | failed | blocked | aborted`, and a **stage** record adds
`skipped` (§9.3's next paragraph; a run is never `skipped`). `resume.next_stage` is set when a
stage fails, so `--resume` continues from that stage.

A stage record also carries **`skipped`** (H3.2): the stage was **withheld before Pi was
invoked**, because the workflow's own condition said no — today I7's `WHEN_EVIDENCE_GREEN`.
It is neither `failed` (nothing went wrong) nor a successful no-op (H3.1's `already` tick did
run): the stage block reads `stage:  I7 update-roadmap [skipped]` followed by
`skipped: <reason>` — never `error:`, which would render as a failure — and the reason is
`StageRecord.artifacts["skip_reason"]` (`aidw.state.SKIP_REASON_KEY`), so it is observable
from `state.json` and `run.log` without a transcript. The record still names the stage's
agent and its resolved `model`, because a skip answers "which stage did not run, on which
agent, and why" — `aidw runs show` prints the status and the record like any other, so a
skip is never read as a failure. `skipped` is additive at the same `schema_version` (a
`state.json` written before it never contains it and still loads), and it does not affect
resumability: it is not a success, so a `--resume` re-evaluates the condition instead of
treating the stage as done.

### 9.4 Resumability

- `aidw implement --resume` and `aidw prompt --resume` read the latest run for their own workflow
  and the derived branch, print the completed stages, and ask before continuing (skippable with
  `--yes`). `aidw fix` has no resume in v1.
- Completed stages are never re-run implicitly. `--from <stage>` forces a stage (and everything
  after it) to run again.
- **On a resume, `--from <stage>` starts at that stage** (04-X6.1, §17 Z103): every earlier
  stage is skipped whatever its recorded status, so a `failed` earlier stage does not re-run
  under a `--from` that names a later one. This is the chain layer's rule (§8.6, Z64) applied
  to the stage layer, and it is what makes the `--resume --from test` route a stop message
  names (§8.2) reachable from a failed `I1`. A fresh invocation **without** `--resume` keeps
  the fail-closed reading: only the named stage and every stage after it are forced, and an
  earlier stage whose record is not `SUCCEEDED` still runs — a fresh `--from test` never drops
  the implementation stage. The skip **records nothing**: the earlier stage keeps its own
  historical record, `state.resume` is untouched, and the skip is the `[skipped]` line
  `--resume` already prints, because `_should_run` writes no record for a stage it decides not
  to run. A terminal success leaves no pending stage (`resume.next_stage: null`).
- Gates already approved are not re-asked; a gate can be re-decided with `--gate <name> --yes|--no`.
- `aidw prompt --resume` continues a **failed** run at `state.resume.next_stage` in the same
  worktree and the same run id, appending later stages to the same `state.json`. The loop's
  in-memory state is reconstructed from the recorded stage records — the review index and revision
  count from the stage names, each round's fix batch re-parsed from that round's recorded review
  `.out.txt` — so no author or review stage is re-run to recover them. A fix batch's `FixBatch` is
  therefore always a real re-parse (reconciled against the recorded `task-review-fixes-*` names),
  never inferred from names, and the pre-fix diff baseline, which is not persisted, degrades the
  brief rather than being fabricated.
- `--from` is validated against the prompt loop's stage-name grammar bounded by the resolved
  `max_revisions` before any side effect (exit 2), and it is the explicit override for both
  layers: with `--resume` it takes precedence over `next_stage` in the same run id, without it the
  invocation is a fresh run with a new run id.
- A **blocked** run has no `resume.next_stage` (§9.3), and its forward path is scoped by the
  shape of the block (H1.3). A **review-loop** block — the run's latest `approve-task-prompt`
  gate is `denied` with mechanism `review-loop`, i.e. the terminal `Request changes`, a
  `Blocked` verdict, or M2's approve-with-blocking-findings — continues with `--resume`: the
  same loop, in the same run id and worktree, under an extended budget of
  `state.task.effective_max_revisions` = recorded review count + 1. That value makes the added
  `task-review-{N+1}` the `max_revisions`-th review, so it is terminal and L4.1 holds in the
  continuation: the recorded round's findings get their fix batch and reconcile, the added
  review decides (an `Approve` runs the same post-loop gate block and commit a fresh run does;
  a residual `Request changes`/`Blocked` fails closed, exit 3), and each further `--resume` is
  its own explicit operator decision granting one more round — never a larger default budget.
  The budget is recorded in `state.task` (§9.2) so the extension is visible, and each
  continuation's gate `detail` reports the budget and round count it actually ran under.
  An author-``blocked:`` run (no recorded gate) and a human-gate denial keep the exit-3 refusal
  naming the blocked shape's recorded reason: neither holds a terminal review whose findings
  could drive a fix batch, so `--resume` is no forward path for them and they never silently
  re-author.
- **`--from-prompt <path>`** continues either blocked shape: it copies the supplied content onto
  the canonical `docs/task-prompts/<phase>-<task>-prompt.md` in the run's worktree (so `rel`, the
  evidence bundle and the commit keep working) and records `state.task.from_prompt =
  {"path": <supplied path>, "hash": "sha256:<hex>"}` over those bytes. It applies the
  control-tree preflights (base branch checked out, clean tree) and skips the run-scoped ones,
  exactly as a resume does. The re-run is a **fresh** loop over new content: forced past the
  skip machinery by an internal position bound at `task-review-1` (never by `--from`, which is
  refused alongside it), it runs under the resolved `max_revisions` and supersedes stages by
  name while keeping the records of rounds it never reaches. It is blocked-run-only (exit 2
  on a missing or non-blocked run), it alone is a takeover, and when given with `--resume` it
  takes precedence over the fix cycle. A dirty canonical path refuses exit 4 before the copy
  (§13): a blocked run may have left the very edits it would overwrite. A blocked continuation
  whose worktree no longer exists refuses exit 4 naming the run, the missing worktree and the
  re-author command, never re-authoring silently.
- `--from-prompt <path>` resolves `<path>` **worktree-first**, with the one rule `aidw implement`'s
  prompt argument already applies (§8.2, `aidw.workflows.implement.resolve_prompt_argument`): a
  relative path is a repo-relative subpath inside the run's task worktree (`workspace_root /
  branch`, never the cwd and never the control root); an absolute path under the control root
  re-bases by its repo-relative subpath; an absolute path under the worktree resolves as-is; and
  anything else is a usage error (exit 2, the same contract as a missing file). Resolution and the
  `is_file` check run **before** branch setup and use the **planned** worktree path — a pure
  derivation, so no `worktree_for_branch`, no `add_worktree`, no lock and no `create_run` happen
  for a typo'd path that leaves no worktree, branch or run behind; a `--dry-run` validates
  identically and copies nothing. The recorded `state.task.from_prompt.path` is the *resolved*
  path. §13's dirty-canonical-path refusal is unchanged and still precedes the copy.
- The one-run-per-worktree lock (§9.1) is held across a resume, keyed on the reused worktree path.
  A run-scoped preflight — the base-branch fetch (§8.1) and the roadmap predecessor check — belongs
  to the run being resumed and is not repeated; the worktree identity and the lock are.
- A `--dry-run` **creates no run state**, in every workflow (`implement`/`prompt`/`approve`/
  `review`/`fix`) and in `aidw exec`: no run directory, no `state.json`, no `run.log`, no
  `prompts/<stage>.rendered.md` and no stage record, so the runs tree is byte-identical before and
  after and a later `--resume` can never attach to a run that invoked no Pi. The plan works
  against an in-memory run record (its run id feeds the session names only and is never printed)
  (`aidw.log.NullLogger`) and prints nothing that would name unwritten state: no `run:` line, no
  `rendered:` line (`aidw exec`), and `state.PLANNED_RUN_DIR_TEXT` (`<run dir>`) where a real run's
  directory would appear — `review`'s manifest line and publisher argv, `fix`'s rendered manifest
  and `{closing_body}`. The plan's own run record is `state.planned_run(...)`, which is
  `create_run`'s exact signature with the literal `state.PLANNED_RUN_ID` (`<planned>`) and no
  `save`.
- A `--dry-run` is always the fresh-plan baseline (the author plus `task-review-1`): it never takes
  an existing run over, prints no completed stages, asks nothing and locates no worktree, while
  `--from` and `--from-prompt` are still validated (a missing supplied file is exit 2), while the
  still-running guard and the scoped-out blocked refusals still apply — deliberately not
  gated, so a dry run never plans an author over a blocked run through a route that is no
  forward path for that shape. Over a review-loop block or with `--from-prompt` the dry run
  simply plans the fresh baseline: it never continues the blocked run's id and copies
  nothing.

---

## 10. Error handling

| Condition | Behaviour |
|---|---|
| Pi process exits non-zero | Stage `failed`; state records exit code + tail of stderr; workflow stops (no auto-retry unless `--retry-transient`). |
| Pi exits 0 but reports an in-stream provider error (`stopReason: "error"` or `errorMessage`, e.g. an OpenRouter 402) | Stage `failed` with the provider message; workflow stops. Credit/auth errors are not transient and are not retried. |
| Pi exits 0 but the stage's declared postcondition does not hold (the agent stopped and reported a problem in its final message instead of doing the work) | Stage `failed` with `postcondition not met: …`; the workflow stops. A zero exit only means the agent finished, so a stage whose job is an external change re-reads that state (`StageSpec.verify`, e.g. `github.verify_approvals`, `github.verify_published`) before it can succeed. |
| A stage returns no final message (a review stage included) | One retry in a **fresh session** — the base `--session-id` with a `-retry` suffix — when the attempt exited 0, was not timed out, reported no provider error, and parsed no final text; both attempts are recorded in `stages/<name>.meta.json` (`attempts_detail`) and one `run.log` line names the stage and the first attempt's `stop_reason`, and their usage/timing counters sum onto the stage record. Two such attempts `failed` with a message naming the stage, the final attempt's `stop_reason` and that **both** attempts were truncated; the workflow stops rather than treating it as "ambiguous" and running rework on empty findings. `--no-retry-transient` disables this retry exactly as it disables the transient one, and a provider error (exit 0, `stopReason: "error"`) is never retried. |
| Pi invocation error that looks transient (network/provider 5xx) | With `--retry-transient` (default on for one attempt), retry once after a short backoff; record both attempts. Gate failures are never retried. |
| Stage timeout | `failed`; process group terminated; partial log retained. |
| Cost ceiling exceeded | `failed` with reason `cost_ceiling`; run stops. |
| Gate denied | `blocked`; run stops cleanly, leaving state resumable. |
| The code review returns `Blocked` | `blocked`; findings are still written, publication is not attempted. |
| An `Approve` verdict carrying `must-fix`/`should-fix` findings | `BLOCKED` (exit 3) before any fix stage, a `denied` gate whose `detail` keeps the reviewer's verdict and the per-round counts, the contradiction and findings on stderr, and the prompt left uncommitted (M2). |
| A verdict cannot be parsed | `None` fails closed: `review`/`fix` stop immediately, `prompt` reworks and then ends `BLOCKED` with `verdict=ambiguous` (M1/M3). |
| The task-prompt author reports `blocked: <reason>` | run `blocked` (exit 3); the reason is recorded in the run log and printed to stderr; a branch created during the run and any uncommitted change under the task-prompts directory are reported, never repaired; the author stage itself stays `succeeded`. |
| `review_followup.py` exit 3 (no available child) | Fix loop ends successfully with `closed_issues`. |
| `review_followup.py` exit 1/2/4 | `failed`; wrapper surfaces the script's JSON error and does not work around it. |
| A required prompt or helper script is missing (`aidw prompts check`) | `prompts check` fails; a workflow stage raises `FileNotFoundError` when its prompt file is absent. |
| The target config is invalid, incompatible, or names a missing read-path | `ERROR` issues on stderr and exit 2 before any run record, stage or worktree. |
| The target is a bare repo, or the workspace layout is a clone-of-a-worktree | Refusal with a copy-pasteable bootstrap command; `aidw doctor` reports the same. |
| Another run is active in the same worktree | exit 4 before the run record is created; no state is written. |
| The task branch's worktree for `implement`/`fix`/`review` is missing | preflight refuses (exit 4), printing the exact `git worktree add` command; the *invoking* worktree's branch is never the test (K1, §8.3). |
| Dirty control worktree for `aidw prompt` | preflight refuses: the author must start from a clean base. |

---

## 11. Roadmap task selection

Where the roadmap lives is target-repo configuration (D15/D17): the whole per-repo surface is
`paths.roadmap_dir` plus `paths.roadmap_glob`, documented in `docs/specs/target-repo-config.md`. The
toolkit defaults are `docs/tasks` and `[0-9]* - *.md` (`TOOLKIT_DEFAULTS.paths`) — the layout of
Mythical Forge, the first repo AIDT ran against, kept as the default so that repo's config file
stays close to empty (D17) — and there is **no** per-repo dialect: no configurable regex, heading
syntax or parser variant. The format itself is AIDT's own contract and is documented in
`docs/specs/roadmap-format.md`; this section says only what selection means.

`roadmap.py` parses the files in `<paths.roadmap_dir>` that `<paths.roadmap_glob>` selects:

- Headings `# Phase NN:`, `## Epic X:`, and checkbox items `- [x]` / `- [ ]` with
  `**<ID>. <Title>**` and an indented `- Done when:` line.
- `_FILENAME_RE` stays the phase authority: the glob only pre-selects candidates, and the phase
  always comes from the `<NN> - <Name>.md` filename prefix, never from the `# Phase` heading — a
  name the glob admits but the pattern rejects (`0 - x.md`, `0123 - x.md`) is ignored.
- Produces `{phase, epic, task, title, done, done_when, citations, file, line, epic_title,
  phase_title}`.

Commands:

- `aidw tasks` — list all tasks with `phase/epic/id/status`. It resolves `<target>/aidw/config.yaml`
  for the two `paths.` leaves and **fails closed** on a config the loader rejects (issues on
  stderr, exit 1), so a typo cannot silently list the wrong roadmap; it deliberately does not run
  the read-path preflight, so a roadmap-only repo still lists.
- `aidw tasks --todo` — only unchecked.
- `aidw tasks --phase 03 [--epic E2]` — filter.
- `aidw tasks --show "<phase> <epic> <task>"` — detail including `Done when` and cited specs. The
  argument is one quoted string whose three space-separated parts are all required.
- `aidw tasks --next [--phase 03]` — first unchecked task.
- `aidw tasks --validate` — report malformed entries as `{file}:{line}: {rule} …`, so a roadmap
  edit fails loudly instead of silently dropping a task.

Dependency-graph awareness is deferred (§17 F4): neither `--next` nor the listing enforces
ordering, and the refusal that does exist is `aidw prompt`'s preflight on an unticked
predecessor in the same roadmap phase file (§8.1).

`aidw prompt <phase> <epic> <task>` takes those three positionals only (there is no `--task`
flag) and resolves the entry from the same configured roadmap; the stage evidence bundle
re-reads the entry's own file from that same directory (`docs/specs/roadmap-format.md` §6, "two
readers").

---

