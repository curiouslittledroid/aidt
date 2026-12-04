# Preflight — 07-C5.2

- Verdict: NEEDS A DECISION FIRST
- Phase: 07
- Task: C5.2
- Date: 2026-12-04T09:00:00Z
- Branch: 07-C5.2-preflight
- Base commit: ad5aca9
- Focus: — (none given)
- Decision: Q1 **A** — a `script` step's declared artifacts are recorded on its `chain.json` row (additive, `null` until the step runs)
- Decision: Q2 **A** — an artifact value is a relative path inside `cwd`; an absolute value or a `..` component is refused at load (exit 2)
- Clears the verdict: both decisions are recorded in `design.md` §17 Z57 and `docs/chain-contract.md` §3.3, and the entry carries them — the entry is then **READY**

## 1. Verdict

**NEEDS A DECISION FIRST.** The entry is *almost* accurate: its Done-when is a faithful
restatement of `docs/chain-contract.md` §3.3, the config surface it needs is already shipped
(`aidw/chain_registry.py` validates `run`/`cwd`/`env`/`artifacts` today, and I loaded a
script-step chain with zero issues), and the engine gap it names is real and reachable
(`DISPATCHABLE_STEP_TYPES = ("workflow", "gate")`, `TOKEN_FAMILY_OWNER = {"step": "07-C5.2"}`).
What blocks it is two rules the specs do not fix and C5.2 must write: whether a script step's
declared `artifacts:` are **recorded on the chain record row** (contract §3.3's `Record`
paragraph says they are part of the record; contract §8 and `design.md` §17 Z50 enumerate the
row without them — the additive-key clause of §8 arguably dissolves this, which is exactly the
kind of reading this preflight must not take unilaterally), and what makes a declared artifact
value **legal** (the key is described as `<relpath>` and "resolved against `cwd`", but nothing
says whether an absolute path or a `..` escape is refused at load or accepted). Separately, the
entry carries a wrong citation (`Design 13` is *Git and GitHub safety*), invalid example syntax
in its `Notes`, three missing deliverables and six missing test re-baselines — all mechanical,
all listed below.

## 2. Findings

| # | Class | Finding | Evidence |
|---|---|---|---|
| F1 | Wrong citation | `Specs: Design 13, Design 17` — `design.md` §13 is **Git and GitHub safety** (worktree/branch/`git add` discipline), which says nothing about running a repo-owned executable. The script step's spec is `docs/chain-contract.md` §3.3 (Execution model / Record / Failure semantics) and §12 (the memoization boundary), with the decisions in `design.md` §17. `aidw prompt` cannot catch this: §13 exists and is non-empty, so exit 3 never fires — this is the class of error this pass exists for. | `design.md:1976`; `docs/chain-contract.md:141-166`, `:452-468`; `design.md:2185` |
| F2 | Stale task text | `Notes` gives the motivating case as ``script: [codegraph, init]``. That is **invalid config**: `script:` takes a mapping (`STEP_KEYS["script"] = ("id","script","requires")` whose inner mapping is `("run","cwd","env","artifacts")`), and a list is refused at load. Verified by running the loader: `LIST FORM (Notes' example) -> refused … must be a mapping with run, cwd, env, artifacts, got list`. Settled spelling: `script: {run: [codegraph, init], cwd: task_worktree}`. | `aidw/chain_registry.py:110-120`, `:1002-1020`; run output in §3 P1 |
| F3 | Ambiguous key name | Done-when says "a declared `argv` list"; the settled key is **`run:`**. Substance is right (the value *is* an argv list, never a shell string), but an implementer or prompt author can read `` `argv` list `` as a key name for a key that does not exist. Reword to "its declared `run:` argv list". | `docs/chain-contract.md:143`; `docs/schema/aidw-config.schema.json:221` (`required: ["run"]`); `aidw/chain_registry.py:1034-1047` |
| F4 | Missing deliverable | `docs/schema/aidw-config.schema.json` is not in `Deliverable:`, but its `artifacts` node is an explicit handover to this task: *"Carried verbatim by C3.1: the script artifact contract is C5.2's, so no shape is validated here."* A validator rule with no schema mirror leaves the two drift-checked artefacts disagreeing. | `docs/schema/aidw-config.schema.json:248-250`; `tests/test_target_config.py:2775-2781` |
| F5 | Missing deliverable | `design.md` §17 (the implementation row) is not in `Deliverable:`, though the entry cites `Design 17`. Every sibling appends one — C4.1 (Z50), C4.2 (Z52), C4.3 (Z54), C5.1 (Z56) — and the last row is Z56, so the next free id is **Z57** (Z58 if this preflight records a decision row first). | `design.md:2313-2319`; entry's `Deliverable:` line |
| F6 | Missing deliverable (conditional on Q1) | If artifacts are recorded on the row (the reading §3.3's `Record` paragraph implies), `aidw/state.py` is a deliverable: `ChainStepRow` has no artifact seat (`id, type, workflow, status, started_at, ended_at, exit_code, run_id, args, gate, skip_reason, attempts`). Contract §8 permits the additive key at the same `schema_version`; Z50's enumeration is what C4.1 landed, not a prohibition. | `aidw/state.py:889-913`; `docs/chain-contract.md:157-159`, `:366-390`; `design.md:2313` |
| F7 | Missing re-baselines | The `Tests:` row names only the new suite. Six existing assertions pin the pre-C5.2 world and will fail, not warn: (a) `script` refused at exit 2 with `07-C5.2` in the message; (b) `DISPATCHABLE_STEP_TYPES == ("workflow","gate")` and `dict(STEP_TYPE_OWNER) == {"script":"07-C5.2"}`; (c) the exit-4 case whose reason names `07-C5.2` for the `step` family; (d) `RESOLVERS.keys() == {"input","builtin"}` plus the `step.output.*` dry-run-unknown cases; (e) `artifacts` carried verbatim and shape-blind; (f) the schema's `artifacts` node being `{"description"}` only. | (a)`tests/test_chain_workflow.py:630-663` (b)`:666-676` (c)`:720-756` (d)`:759-790` (e)`tests/test_chain_registry.py:916-931` (f)`tests/test_target_config.py:2775-2781` |
| F8 | Missing `Gate impact:` line (H10) | The entry has none. Its scope moves a checker (`DISPATCHABLE_STEP_TYPES`), a schema node, one contract row (§10) and four test files' pins; every sibling in this phase carries the line (C3.1, C3.2, C3.4, C4.1, C4.2, C4.3, C5.1). | `docs/tasks/07 - Configurable chains.md` C5.2 entry has no such bullet; compare `:203` (C4.1), `:246` (C5.1) |
| F9 | Retirement the entry never names | Landing C5.2 makes five things unreachable and the code itself says so: `STEP_TYPE_OWNER` (only `script`), `undispatchable_step` and its `unsupported` message row, `TOKEN_FAMILY_OWNER` (*"the table stays until 07-C5.2 empties it"*), and §10's temporary row (*"**Temporary** — 07-C5.2 deletes this row"*). With all three families registered, `_no_resolver_reason`'s owner branch is dead too. The entry asks for none of these deletions, so the prompt will inherit dead code and a deleted-row-less contract. | `aidw/workflows/chain.py:81-87`, `:96-98`, `:127-129`, `:330-340`, `:550-575`; `docs/chain-contract.md:423` |
| F10 | Owner decision (Q1) | Are a script step's declared artifacts **recorded** on its `chain.json` row? §3.3's `Record` paragraph says "The step's `chain.json` row **plus** the declared `artifacts:`…, resolved against `cwd`"; §8's list of what a row carries does not name artifacts, and Z50 enumerates the row's fields as C4.1 landed them, with `skip_reason` reserved "for C5.1/C5.2". Two settled sections describe the same mechanism differently. | `docs/chain-contract.md:157-159` vs `:366-390`; `design.md:2313`; `aidw/state.py:889-913` |
| F11 | Owner decision (Q2) | What makes a declared artifact value legal? The key is `<name>: <relpath>` "resolved against `cwd`", and C5.2 owns its shape (schema handover) — but nothing says whether an absolute path, or a relative path escaping `cwd` via `..`, is an exit-2 issue on `chains.<chain>.steps[i].script.artifacts.<name>` or is accepted (`Path.joinpath` semantics: absolute replaces `cwd`, `..` escapes it). This becomes a public load rule with a message C6.2 later pins. | `docs/chain-contract.md:157-159`; `docs/schema/aidw-config.schema.json:248-250`; `aidw/chain_registry.py:1336-1338` |
| F12 | Half-implemented idiom | cwd resolution is a **second** call site for repo-state discovery. C4.3 taught resolvers to render `unknown (dry-run)` and to skip the one `gh`-costing value (`NETWORK_BUILTINS = {"pr_worktree"}`, `ChainContext.dry_run`), but `cwd: pr_worktree` on a script step would reach `discovery.pr_worktree` directly and make a `gh pr view` during `--dry-run`, breaking §11's exit-0 plan. The Done-when's "prints … the cwd" assumes the cwd is always knowable. Nothing says what an *absent* cwd (no worktree, failed `gh`) returns — §10's closed table implies exit 4 (a required value absent), never a traceback. | `aidw/workflows/chain.py:282-305`, `:330-340`; `aidw/discovery.py:205-230`, `:267-290`; `docs/chain-contract.md:413-419` |
| F13 | Two copies of the allowlist | `AIDW_REPO_ROOT` has no constant in `aidw/paths.py` (only `SCRIPTS_DIR`, `RUN_ID`, `STATE_DIR` exist), while `SCRIPT_ENV_RESERVED` hardcodes all four names. The engine must set exactly the four `SCRIPT_ENV_RESERVED` names in the child environment; nothing pins the two sets equal. | `aidw/paths.py:394`, `:413`, `:475` (no repo-root var); `aidw/chain_registry.py:129-135` |

## 3. Premises verified (these held)

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| P1 | The config surface a script step needs **already exists and loads** — `run`, `cwd`, `env`, `artifacts`, and a later step's `requires: setup.output.log` | verified | I ran `load_chains` over `{"demo": {"steps": [{"id":"setup","script":{"run":["codegraph","init"],"cwd":"task_worktree","env":{"CI":"1"},"artifacts":{"log":"init.log"}}}, {"id":"next","workflow":"prompt","requires":[{"token":"setup.output.log"}]}]}}` → `MAPPING FORM -> loaded | issues: []`. Validator at `aidw/chain_registry.py:1002-1064` |
| P2 | The engine refuses `script` at exit 2 with one message naming the step id, its type and `07-C5.2`, before any chain record | verified | `uv run --frozen pytest -n0 tests/test_chain_workflow.py::test_an_undispatchable_step_is_refused_at_exit_2_without_a_record … ` → `5 passed`. Code: `aidw/workflows/chain.py:81-87`, `:550-575`, `:796-810`; message row `:127-129` |
| P3 | The `<step>.output.<key>` family is assigned to C5.2 and resolves as exit 4 today with `07-C5.2` in the reason | verified | `TOKEN_FAMILY_OWNER = {"step": "07-C5.2"}` (`aidw/workflows/chain.py:97`), `RESOLVERS` = `input`+`builtin` only (`:326`), `:229-231`, `:323-340`; `test_a_token_family_without_a_resolver_is_unresolvable_or_unknown` passes |
| P4 | Contract §3.3 already states the entire Done-when — argv list not a shell string, cwd from the three names, the four-name env allowlist plus declared pairs, capture under the chain record dir, artifacts as typed `path` `<step>.output.<name>`, non-zero passed through unchanged, missing artifact unmet, undeclared artifact key exit 2, dry-run prints argv/cwd/env and spawns nothing | verified | `docs/chain-contract.md:143-165` (one paragraph per Done-when clause) |
| P5 | `env:` is already validated at load: reserved names refused, non-string names/values refused, token-looking values refused | verified | `aidw/chain_registry.py:1067-1120`; `tests/test_chain_registry.py:875-906` |
| P6 | `cwd:` is validated to exactly the three names and is refused on non-script steps | verified | `aidw/chain_registry.py:122-127`, `:1049-1057`, `:110-116`; `docs/chain-contract.md:88-94` |
| P7 | `artifacts` is carried verbatim under the dotted path C5.2's messages will use (`chains.<chain>.steps[i].script.artifacts.<name>`) | verified | `aidw/chain_registry.py:1012-1032`, `:1336-1338`; `tests/test_chain_registry.py:916-931` |
| P8 | "Never memoized, never consulted for verification" holds — no cache exists in the engine, and `aidw gate run` keeps its own home with no chain reference | verified | no `memo`/`cache` in `aidw/workflows/chain.py`; `docs/chain-contract.md:452-468`; `aidw/verification.py:369` (and only a docstring mention of a chain at `:26`) |
| P9 | Capturing under "the chain record's directory" is compatible with "a dry run writes nothing": the directory exists only on a real run | verified | `aidw/state.py:1204-1232` (`create_chain_run`), `:1236-1253` (`planned_chain_run` writes nothing and creates no dir) |
| P10 | The four allowlist names are the shipped validator's, and only three have constants | verified | `aidw/chain_registry.py:129-135`; `aidw/paths.py:394`, `:413`, `:475` (`AIDW_REPO_ROOT` has none) |
| P11 | "Five gates green" is the right count, and this task adds no prompt/script so owes no inventory entry | verified | `AGENTS.md:24-28` (exactly five commands); the task adds no file under `prompts/` and no bundled script |
| P12 | `Design 17` is a live section and the next free row is Z57 | verified | `design.md:2185` (section), `:2319` (Z56 is the last row) |
| P13 | A no-shell argv precedent exists (`_execute`), but cannot be reused as-is for separate stdout/stderr capture | verified | `aidw/verification.py:471-500` returns `(code, stdout+stderr)` as one string; the contract wants the two streams captured under the record dir |
| P14 | There is no derived prompt to reuse — only `07-C5.1-prompt.md` exists | verified | `ls docs/task-prompts/ \| grep -i "07-C5"` → `07-C5.1-prompt.md` |
| P15 | Every predecessor is ticked, including C5.1 whose §10 narrowing this task builds on; `Depends on C4.2` holds | verified | `uv run aidw tasks --phase 07` (all C1.1…C5.1 `[x]`); the dry run reports "no incomplete predecessors" |
| P16 | The roadmap parses cleanly and validates | verified | `198 tasks, none collapsed`; `uv run aidw tasks --validate` printed no issues |

## 4. What AIDW's own preflight said

```text
$ uv run aidw prompt 07 C5 C5.2 --dry-run --no-fetch
[dry-run] a real run requires the base branch `main` (currently `07-C5.2-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C5.2`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
branch-setup (planned): worktree add -b 07-C5.2 /Users/phil/software-projects/aidt-workspace/07-C5.2 main
task:   Add the `script` step type
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

Exit 0. Its half is clean: no predecessor problem, no base problem, no cited-spec-section
problem (F1 passes its check precisely because §13 exists and is non-empty).

**Environment** (this decides whether a real run refuses):

| Item | Value | Consequence |
|---|---|---|
| Branch | `07-C5.2-preflight` | not the base branch — a real `aidw prompt` refuses from here (exit 4) |
| Dirty paths | none (`git status --short` empty) | clean, so the tree itself is not the obstacle |
| Existing `07-C5.2` worktree/branch | none | the real run will **create** `07-C5.2` via `worktree add -b 07-C5.2 … main`, not reuse one |
| Base commit | `ad5aca9` (also `main`'s HEAD) | base is current at this commit; `--no-fetch` means `origin/main` freshness was **not** verified |
| Other worktrees | `07-C4.3`, `07-C4.3-preflight`, `07-C5.1`, `07-C5.1-preflight`, `main`, `bare.git` | none named `07-C5.2`; no interference |

## 5. Proposed entry replacement (proposal only — not applied)

`docs/tasks/07 - Configurable chains.md` is `I7`'s file and its postcondition is a byte-exact
single checkbox flip. Route: `aidw run`'s `update-roadmap` stage, or the owner's own edit. Only
the lines that must change:

**`Specs:` line**

```text
- Specs:     docs/chain-contract.md §3.3, §12, Design 17
```

**`Done when:` ** — two wording fixes only (the rest of the sentence holds against §3.3):

```text
a `script` step runs its declared `run:` argv list (never a shell string) through
`subprocess` with `cwd` resolved from `control_worktree`/`task_worktree`/`pr_worktree`,
… (unchanged) … `--dry-run` prints the argv, the cwd (or `unknown (dry-run)` when resolving
it would cost a `gh` call) and the env additions without spawning anything; …
```

**`Deliverable:` line** — add four items and name the retirement:

```text
- Deliverable: `aidw/workflows/chain.py` (the script dispatch, the `step` family in
  `RESOLVERS`, and the retirement of `DISPATCHABLE_STEP_TYPES`/`STEP_TYPE_OWNER`/
  `undispatchable_step`/`TOKEN_FAMILY_OWNER` plus the `unsupported` message row once every
  type and family is reachable), `aidw/chain_registry.py` (the script artifact contract C3.1
  carried verbatim: the `artifacts:` shape and the `<step>.output.<name>` key membership),
  `docs/schema/aidw-config.schema.json` (the `artifacts` node C3.1 left shape-blind),
  `docs/chain-contract.md` (§3.3 already states the contract — amend only if a correction is
  found — and **delete** §10's temporary `script` row), `design.md` §17 (the implementation
  row, next free `Z`), `aidw/state.py` (only if the record carries the artifacts — see the
  decision recorded below), and the tests below.
```

**`Tests:` line** — add the six re-baselines:

```text
- Tests: new `tests/test_chain_script_step.py` (argv without a shell, cwd per token, the child
  env is exactly the four allowlist names plus declared pairs, an undeclared key absent from
  the child env, artifacts exposed as `path` tokens, non-zero stops the chain unchanged, a
  missing artifact unmet, an undeclared artifact key exit 2, dry-run spawns nothing — asserted
  by a sentinel that fails if executed — and stdout/stderr captured), plus re-baselined
  `tests/test_chain_workflow.py` (the `script` exit-2 refusal, the owner table and
  `DISPATCHABLE_STEP_TYPES`, the exit-4 case, `RESOLVERS.keys()`, the dry-run unknown cases),
  `tests/test_chain_registry.py` (the `artifacts` carried-verbatim case), and
  `tests/test_target_config.py` (the `artifacts` schema node).
```

**`Notes:`** — add these clauses (and fix the example):

```text
  - Notes: The motivating case is `script: {run: [codegraph, init], cwd: task_worktree}` —
    always the mapping form; `script: [codegraph, init]` is refused at load. …
    Once every step type dispatches and all three token families resolve, `STEP_TYPE_OWNER`,
    `undispatchable_step`, `TOKEN_FAMILY_OWNER` and the `unsupported` message row are dead and
    §10's temporary row is deleted (it says so itself); delete them and re-baseline their pins
    rather than leaving unreachable code.
    `cwd: pr_worktree` costs one `gh pr view`, so it obeys the same `--dry-run` rule C4.3 gave
    the resolvers (`unknown (dry-run)`, no `gh` call), and an absent worktree or a failed `gh`
    is exit 4 through `DiscoveryError`, never a traceback — §10's table is closed.
    The child environment is exactly `SCRIPT_ENV_RESERVED`'s four names plus the step's
    declared pairs; pin that set equality, and note that `AIDW_REPO_ROOT` has no `paths.py`
    constant yet (the other three do).
    The captured stream filenames are not fixed by the contract: choose them in
    `aidw/workflows/chain.py` and do not let C6.2's message table own them.
    Depends on C4.2 and C5.1 (the §10 narrowing). Gate impact (H10): … (see §6).
```

## 6. Proposed amendment text (offer, not applied)

**`design.md` §17 — the new row (next free `Z57`, or `Z58` if this preflight records a
decision).** Skeleton, to be completed by the implementation:

> | Z57 | **A `script` step runs its declared `run:` argv list out-of-process under an
> allowlisted environment, and its declared artifacts are the first `<step>.output` keys**
> (07-C5.2; design §§13, 17; `docs/chain-contract.md` §3.3 `script` step, §5.3
> `<step>.output.<key>`, §12 The memoization boundary; `aidw/workflows/chain.py`,
> `aidw/chain_registry.py`; `tests/test_chain_script_step.py`). … records the artifact value
> rule chosen in Q2, the record-vs-exposure answer from Q1, the stream capture filenames, and
> the retirement of `STEP_TYPE_OWNER`/`TOKEN_FAMILY_OWNER`/`undispatchable_step`/§10's
> temporary row. |

**`docs/chain-contract.md` §3.3, `Record` paragraph — only if Q1 answers "not recorded"**
(current text at `:157-159`):

```text
**Record.** The step's `chain.json` row (status, exit code, the declared `run:`, the resolved
`cwd` and the declared `env:` names) plus the captured output files under the chain run
directory. The declared `artifacts: {<name>: <relpath>}` are **not** stored: they resolve
deterministically from the declaration and `cwd`, and later steps read them as typed `path`
tokens (`<step>.output.<name>`).
```

**`docs/chain-contract.md` §3.3, `Record` paragraph — only if Q1 answers "recorded"** (keep
the current sentence and make the seat explicit):

```text
**Record.** The step's `chain.json` row — status, exit code, the declared `run:`, the resolved
`cwd`, the declared `env:` names and the additive `artifacts` map (`{<name>: <resolved path>}`,
`null` until the step runs, at the row's existing `schema_version` per §8) — plus the captured
output files under the chain run directory. The declared artifacts resolve against `cwd` and
are exposed to later steps as typed `path` tokens (`<step>.output.<name>`).
```

**`docs/schema/aidw-config.schema.json`, the `artifacts` node (`:248-250`) — under Q2 option A:**

```json
"artifacts": {
  "type": "object",
  "description": "Declared `{<name>: <relpath>}` artifacts, resolved against the step's `cwd` and exposed to later steps as `<step>.output.<name>` (contract §3.3, §5.3). A value must be a relative path inside `cwd`: an absolute path and a `..` component are refused at load.",
  "propertyNames": { "pattern": "^[A-Za-z_][A-Za-z0-9_]*$" },
  "additionalProperties": {
    "type": "string",
    "minLength": 1,
    "pattern": "^(?!/)(?!.*(^|/)\\.\\.(/|$)).+$"
  }
}
```

Under Q2 option B the node stays `{"description": …}` and the description says the value is
resolved with `Path.joinpath` semantics (absolute replaces `cwd`).

**Gate impact line for the entry (H10):** no stage id, `when=` token, prompt, agent id or CI
gate moves and `uv.lock` is untouched; `docs/schema/aidw-config.schema.json`'s `artifacts` node
tightens (re-baselining `tests/test_target_config.py`), `docs/chain-contract.md` §10 loses its
temporary row (no pinned phrase lives on it — `tests/test_design_doc.py:520-521` pins §3.3's
`script` step and `never memoized`, not §10), `tests/test_chain_registry.py:916` and four
assertions in `tests/test_chain_workflow.py` are re-baselined, and
`tests/test_chain_script_step.py` is new.

## 7. What the prompt must carry

- **The key is `run:`, the step key is `script:` and it holds a mapping** — the motivating
  case is `script: {run: [codegraph, init], cwd: task_worktree}`. Never the list form.
- **Own the `step` resolver family, not just the artifacts.** The Done-when's "exposed as typed
  `path` tokens" means registering `RESOLVERS["step"]` with the `(step_id, key)` form the
  binder already hands resolvers (`aidw/workflows/chain.py:229-231`, `:326`). A step whose
  declared `artifacts` lack the named key is exit 4 (unmet) per contract §3.3; a token naming a
  `workflow`/`gate` step's output is already refused at load (`chain_registry.py:1317-1331`).
- **Retire the temporary surface** — `STEP_TYPE_OWNER`, `undispatchable_step` plus the
  `unsupported` message row, `TOKEN_FAMILY_OWNER`, and `docs/chain-contract.md` §10's
  temporary row. The code and the contract both say C5.2 does this; nobody else will.
- **Do not lose the exit-4 testability.** After this task no token family lacks a resolver, so
  `_no_resolver_reason`'s owner branch is unreachable: delete it (or keep it as a documented
  defence) and re-aim the two tests that used the `step` family as the unregistered example.
- **Dry run must not call `gh`.** `cwd: pr_worktree` goes through `discovery.pr_worktree`; route
  it through the same `dry_run` guard the resolvers use and print `unknown (dry-run)`.
- **Closed exit table.** Absent cwd, failed `gh`, a missing artifact after the step → exit 4
  (unmet), never a new code and never a traceback; a non-zero step exit is returned unchanged.
- **Environment is an allowlist, not an inheritance.** Build the child `env` from
  `SCRIPT_ENV_RESERVED`'s four names plus the declared pairs only; a test should assert set
  equality against `chain_registry.SCRIPT_ENV_RESERVED` so the two copies cannot drift, and
  note `AIDW_REPO_ROOT` needs a constant decision (three siblings live in `aidw/paths.py`).
- **Capture streams separately.** `verification._execute` is the no-shell precedent but returns
  one combined string; do not reuse it as-is.
- **Naming for later stages.** Messages join the one `MESSAGES` table (C6.2 pins the bytes);
  capture filenames live in `chain.py`, not in the message table.
- **Non-goals:** memoization (contract §12), a verification step type (§3.4), a `timeout:` or
  `shell:` key (the step's key set is closed to `run`/`cwd`/`env`/`artifacts`), a `summary:`
  key, and any change to `aidw/chain_registry.py`'s import set (purity pin).

## 8. What I did not check

- **No real Pi invocation** (rule) — `--dry-run --no-fetch` only, so `origin/main` freshness was
  not verified.
- **No live GitHub read.** No `gh` call was made; the `pr_worktree` cwd path and the
  failed-`gh` → exit-4 behaviour are read from `aidw/discovery.py`, not executed.
- **No full suite.** Only five node ids were run (listed in P2/P3). The other 190-odd tests,
  `aidw doctor`, `agents validate`, `prompts check` and `uv sync --frozen` were **not** run —
  this is a diagnosis, not a gate.
- **No `--deep` pass**: code premises were checked only where the entry, its Done-when or its
  Notes make a claim. `docs/merge-readiness.md` §10's worked `script`-step example was seen in
  passing (`tests/test_chain_registry.py:933-956`) and not audited.
- **Subsequent tasks** (C5.3, C6.1, C6.2, C7.1) were read only for their claims *about* C5.2;
  their own correctness is out of scope. In particular I did not verify that C6.1's `--from`
  semantics work with artifact tokens beyond observing that an artifact path is derivable from
  the declaration and `cwd`, with or without a recorded field.
- **Platform behaviour**: no Windows/subprocess-portability question was examined.
- Anything the missing `focus` argument would have narrowed.

## Decision — 2026-12-04

**Owner answer, in one line:** both recommendations accepted — Q1 **A** (artifacts are recorded on the chain row) and Q2 **A** (an artifact value is a relative path inside `cwd`, absolute or `..`-escaping values refused at load).

**Q1 — artifacts are recorded (A).** Chosen over **B, exposure-only** (resolve each artifact from its declaration and `cwd` at dispatch, record nothing). Why A: §3.3's `Record` paragraph named the artifacts as part of the record while §8's row list and Z50's enumeration did not, and §8's own additive-key rule resolves that in the record's favour at the existing `schema_version`; the record is also the chain's provenance, which is why `args` is recorded at all (Z50), and a resumed chain should show the paths a skipped step produced without recomputing them. Cost accepted: `aidw/state.py`'s `ChainStepRow` and `tests/test_chain_state.py` enter 07-C5.2's scope (added to `Deliverable:` and `Tests:`).

**Q2 — a relative path inside `cwd` (A).** Chosen over **B, `Path.joinpath` semantics** (an absolute value silently replaces `cwd`, `..` escapes it). Why A: the key is described as `<name>: <relpath>` and "resolved against `cwd`", §5.1/§5.3 type an artifact's output token as a `path`, and "under `cwd`" is the only reading that keeps `<step>.output.<name>` inside the tree whose execution declared it — the no-secrets/two-roots discipline of design §1.2 and §3.3. Cost accepted: one load-time rule and its exit-2 message on `chains.<chain>.steps[i].script.artifacts.<name>`, which C6.2 later pins.

**Applied by this run (branch `07-C5.2-preflight`, commit below, never pushed, never merged):**

| File | Change |
|---|---|
| `design.md` | Appended §17 row **Z57** recording both decisions, the rejected options and their costs, and what remains the task's (implementation row → Z58) |
| `docs/chain-contract.md` | §3.3 `Record` paragraph now states the additive `artifacts` seat; a new paragraph states the relative-path rule and its exit-2 seat; the failure-semantics paragraph gains the `pr_worktree` dry-run rule |
| `docs/tasks/07 - Configurable chains.md` | C5.2 entry: `Specs:` → `docs/chain-contract.md §3.3, §12, Design 17`; `run:`/recording/relpath wording in `Done when:`; four deliverables added; six re-baselines added to `Tests:`; `Notes:` corrected (`script:` mapping form, retirement list, env set equality, cwd dry-run, Z57 pointer, `Depends on C4.2 and C5.1`, `Gate impact:`) |
| `docs/implementation-results/07-C5.2/preflight.md` | This header and section |

**Not applied, deliberately:** `docs/schema/aidw-config.schema.json`'s `artifacts` node stays shape-blind. That node mirrors `aidw/chain_registry.py`, which still carries `artifacts` verbatim (`tests/test_chain_registry.py:916` asserts it), so tightening the schema now would make it stricter than the loader — a half-idiom of exactly the kind this preflight flags. The literal node text is recorded in Z57 and in the entry's `Deliverable:` so **C5.2 lands the schema node, the validator rule and the two pinned tests in one change**.

**Roadmap ownership:** the checkbox is **not** ticked — the entry's postcondition is `I7`'s byte-exact single-checkbox flip (`design.md` §17 Z13). This run edited the entry's prose only, under the owner's explicit instruction, on a branch.

**Gates run for this amendment (docs-only change):** `uv run aidw tasks --validate` (clean), the phase file's parser guard (`198 tasks, none collapsed`), `uv run aidw prompt 07 C5 C5.2 --dry-run --no-fetch` (`no cited-spec-section problems for `C5.2``), and `uv run --frozen pytest -q -n0 tests/test_design_doc.py tests/test_roadmap.py tests/test_roadmap_format.py tests/test_roadmap_validate.py` → **130 passed**. The five gates were **not** run: no code, schema, prompt or agent config changed, and this pass does not run the suite to certify health.
