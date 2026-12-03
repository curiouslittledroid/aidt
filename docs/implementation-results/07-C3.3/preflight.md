# Preflight — 07-C3.3

- Verdict: NEEDS A DECISION FIRST
- Phase: 07
- Task: C3.3
- Date: 2026-12-03T12:05:25Z
- Branch: 07-C3.3-preflight
- Base commit: cc244e8
- Focus: —
- Supersedes: — (no earlier `preflight.md`; the directory did not exist)
- Decision: all four recommendations accepted (1A, 2A, 3A, 4B) — 2026-12-03, recorded below

## 1. Verdict

**NEEDS A DECISION FIRST.** The entry is factually accurate: both citations resolve, every
premise I tested holds, every predecessor is ticked, and AIDW's own `--dry-run` preflight is
clean. What it lacks is a settled answer for the one invocation the task cannot dodge — what a
*valid* `aidw run <chain> --set k=v` does before C4.2 exists — plus two observable output
contracts (`--list` order, `--list --json` shape) that "in a stable order" and "one JSON object"
leave open while a test will pin them permanently. There is no Blocker: nothing is unticked, no
cited section is missing, and no premise is false in a way C3.3 cannot work around.

## 2. Findings

| # | Class | Finding | Evidence |
|---|---|---|---|
| F1 | Stale / imprecise task text (contradiction) | "positional arguments are **not** accepted" cannot be literal. The chain name *is* positional, and the epic that owns the deletion says the old positional form must survive until C7.1. Implemented literally, C3.3 regresses three working commands for four later tasks. | `docs/chain-contract.md:385-388` (`aidw run <chain> [--set k=v ...]`), `:394` (`<chain>` is a declared chain name); `docs/tasks/07 - Configurable chains.md:222` ("Until C7.1 lands, `run.py` and the new engine coexist"); `:228` (C7.1's tests assert "the three names now fail as unknown chains" — i.e. they still work before it); `aidw/cli.py:795-800` (today: `{workflow} [phase] [epic] [task]`) |
| F2 | Behaviour gap (owner decision) | A *valid* config-chain invocation has no defined behaviour at C3.3. `--set` parsing succeeds, then there is no engine (C4.2 unticked) and no chain record (C4.1 unticked), and the contract's exit table has no "not implemented" code. Exit 0 would be a silent no-op — the failure mode the phase exists to avoid. | `docs/chain-contract.md:369-382` (§10 lists every legal code); `aidw tasks --phase 07` shows C4.1 and C4.2 `[ ]` |
| F3 | Spec silence (observable contract) | `--list` "stable order" fixes determinism only, not *which* deterministic order. Declaration order is free (`load_chains` returns an insertion-ordered `dict`); alphabetical is the competing house convention (`agents list` sorts). | `docs/chain-contract.md:391`; `design.md:2279` (Z30); `aidw/chain_registry.py:379-381`; `aidw/cli.py:1181` |
| F4 | Spec silence (observable contract) | `--list --json` is fixed only as "one JSON object" — no key names, no nesting, no statement whether `default` is included. The house has both precedents (array vs object), so precedent does not decide it. | `docs/chain-contract.md:391-392`; `design.md:2279`; `aidw/cli.py:1027-1028` (`worktree list --json` → array); `aidw/cli.py:1504-1505` (`config show --json` → "one JSON object") |
| F5 | Half-implemented idiom inherited from C3.2 | `load_chains(workflows=…)` needs values exposing `.run`, but C3.2 shipped the parameter and no production assembler. C3.3 is the first consumer and must build one; `cli.py` is a trapped home for it, because `cli.py:33` imports `run_doctor`, so `doctor.py` (C3.4's consumer) cannot import from `cli.py`, and `doctor.py` imports no workflow module today. Left alone, C3.4 duplicates it. | `aidw/chain_registry.py:379-393`, `:791` (`_accepted_args(module.run)`); `aidw/cli.py:33`, `:70-74`; `rg 'from aidw.workflows' aidw/doctor.py` → no matches |
| F6 | Terminology drift | Done-when says "before any **run** record exists"; the contract and every decision row say **chain** record, and §1's vocabulary defines "chain record". At C3.3 no chain record exists at all, so the clause is also a forward reference to C4.1. | `docs/tasks/07 - Configurable chains.md:139`; `docs/chain-contract.md:178`, `:21-46` (§1), `:371`; `design.md:2278-2279` (Z29, Z30) |
| F7 | Citation channel incomplete (cosmetic) | The Specs line cites only `Design 14, Design 17`. Both hold, but the document that actually fixes the behaviour is `docs/chain-contract.md` §4.1/§11 (which Z30 itself points at). A reader following only the entry's Specs line never reaches the authority. | `docs/tasks/07 - Configurable chains.md:138`; `docs/chain-contract.md:167-181`, `:383-400`; `design.md:2279` |
| F8 | Transition-state discoverability (note) | `--list` prints only *configured* chains, and this repo has none until C7.2, so at C3.3 `--list` prints nothing while `--help` still advertises three names. The spec settles it with the word "configured"; the consequence is that C3.3's list tests must build a synthetic target config, and isolation from the legacy names is a real acceptance case. | `design.md:2279` ("every configured chain"); `ls aidw.config.yaml` → absent; `docs/tasks/07 - Configurable chains.md` C7.2 |

## 3. Premises verified

These held; the next run need not re-derive them.

| Premise | Verdict | Evidence |
|---|---|---|
| `Design 14` resolves and carries the claim | verified | `design.md:2011` (§14), `:2034-2035` (`aidw run --list [--json]` / `\| <chain> [--set k=v ...] …`), `:2066-2069` (prose). Pinned green: `tests/test_design_doc.py:649-661`; ran `pytest -k section_14` → `2 passed` |
| `Design 17` resolves; the row for this behaviour is Z30 and matches the Done-when | verified | `design.md:2279` — typed inputs, `$input.<name>`, exit-2 refusals named on chain/input/value/type, `bool` set, `path` against control worktree, `--list`/`--json`, "the three chain names that used to sit in `--help`" |
| No incomplete predecessors | verified | `aidw tasks --phase 07`: C1.1, C2.1, C2.2, C3.1, C3.2 all `[x]`; C3.3 is the first `[ ]` |
| Roadmap parses without a collapsed id | verified | parser guard → `182 tasks, none collapsed` |
| Roadmap format valid | verified | `aidw tasks --validate` → no output |
| `--list` / `--set` are absent today (existence claim in the Done-when) | verified | `aidw run --list` → `No such option: --list`, `EXIT=2` |
| Exactly three legacy chain names sit in `--help` | verified | `aidw run --help` → `task-to-pr \| prompt-to-fix \| review-and-fix` |
| `ChainInput` already carries everything `--list` must print | verified | `aidw/chain_registry.py:221-232`: `name`, `type`, `default`, `required` (required ⇔ no `default`) |
| Coercion is explicitly reserved for C3.3 | verified | `aidw/chain_registry.py:46`, `:67`, `:125-126` (`INPUT_TYPES`; "`--set` coercion is C3.3's") |
| `EXIT_USAGE` is 2 and already used by `run` | verified | `aidw/cli.py:80` (`EXIT_USAGE = 2`) |
| `load_chains` exists, is pure, and has the shape the task needs | verified | `aidw/chain_registry.py:379-393` → `(dict[str, ChainDefinition] \| None, list[Issue])` |
| The five-module `workflows=` mapping is assemblable inside a listed deliverable | verified | `aidw/cli.py:70-74` already imports all five (`approve`, `fix`, `implement`, `prompt`, `review`) |
| `path` input → control worktree is unambiguously `repo.root` (no new concept) | verified | `design.md:648`, `:1779`, `:1984` use the term; `docs/tasks/07 - Configurable chains.md:172` fixes the mapping (`repo.root if dry_run else worktree`); `_roots()` supplies it in `run_chain` (`aidw/cli.py:838`) |
| Tests home exists with the right harness | verified | `tests/test_cli.py` (2300 lines, `CliRunner`), `tests/test_chain_registry.py` (56 tests) |
| No real Pi model is needed to test any clause | verified | every clause is `--list` rendering or a pre-execution refusal: pure CLI + config |
| Five gates, exactly | verified | `AGENTS.md` "Gates — run exactly these, and only these": `uv sync --frozen`, `uv run --frozen pytest`, `uv run aidw doctor`, `uv run aidw agents validate --strict`, `uv run aidw prompts check` |
| No prompt/script inventory change, so `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` are untouched | verified | Deliverable names only `aidw/cli.py`, `aidw/chain_registry.py`, tests (`:140`) |
| No new dependency, so `uv.lock` must not move | verified | needed imports are stdlib (`json`) + existing `typer` |
| No "Gate impact:" line is owed (H10) | verified | none of the triggers fires — no checker, status vocabulary, `when=` token, config key, prompt inventory or CI gate moves; `design.md` §14 already carries the line, so no doc re-baseline. (C3.1/C3.2 carried one for parity; C3.3 omits it and that is defensible.) |

## 4. What AIDW's own preflight said

`uv run aidw prompt 07 C3 C3.3 --dry-run --no-fetch` → exit 0, verbatim:

```text
[dry-run] a real run requires the base branch `main` (currently `07-C3.3-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C3.3`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
branch-setup (planned): worktree add -b 07-C3.3 /Users/phil/software-projects/aidt-workspace/07-C3.3 main
task:   Add `aidw run --list` and typed `--set` input parsing
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

Environment (decides whether the *real* run starts, not anything about the task):

- `git status --short` → empty at the start of this run; still empty after it. Nothing to preserve.
- `git branch --show-current` → `07-C3.3-preflight` (not `main`). A real `aidw prompt` refuses from a non-base branch with exit 4 — this dry run only warns. The preflight itself ran from this branch, which is why it is the header's `Branch`.
- `git worktree list` → `bare.git` (bare), `07-C3.2` @ 321b096, `evals` @ 6ab510d [09-ME0.1], `main` @ cc244e8 [07-C3.3-preflight].
- `git branch --list '07-*'` → `07-C3.2`, `07-C3.2-decisions`, `07-C3.3-preflight`. **No `07-C3.3` branch yet**, so the planned `worktree add -b 07-C3.3 …` creates rather than reuses one.
- No `aidw.config.yaml` → toolkit defaults: `paths.roadmap_dir` = `docs/tasks`, `paths.task_prompts_dir` = `docs/task-prompts`, `Design N` = §N of the root `design.md` (no `paths.specs_dir`).

## 5. Proposed entry replacement

**Proposal only — not applied.** `docs/tasks/*.md` is `I7`'s file (Z13); its postcondition is a
byte-exact single checkbox flip. Route it through `aidw run`'s update-roadmap stage, or let the
owner edit it.

Entry is `docs/tasks/07 - Configurable chains.md:138`, Done-when `:139`, Notes `:142`.

Done-when — three clause changes:

```text
- an unknown input name, a value that does not parse as the declared type, or a missing
  required input is a usage error (exit 2) naming the chain, the input, the value and the
  expected type, before any chain record exists;
```

(replaces "before any run record exists" — F6)

```text
- `aidw run <chain> --set k=v` is the only way to supply chain inputs; the chain name is the
  only positional argument accepted; positional arguments are otherwise **not** accepted;
```

(replaces "`aidw run <chain> --set k=v` is the only way to supply chain inputs" + "positional
arguments are **not** accepted" — F1)

Add to the Done-when:

```text
- the three legacy chain names (`task-to-pr`, `prompt-to-fix`, `review-and-fix`) keep their
  existing `phase epic task` positional form until C7.1 removes them, and `--list` covers only
  chains declared in `chains:`; Five gates green.
```

Notes — add one sentence:

```text
- Until C7.1, `run.py`'s hardcoded dispatch and the config-driven surface coexist (epic C7
  intro, `:222`): do not delete the legacy path here, and keep `tests/test_run_workflow.py`
  green — C7.1 owns its deletion.
```

Specs line — cite the authority as well:

```text
Specs:     Design 14, Design 17, docs/chain-contract.md §4.1, §11
```

Optional (parity with C3.1/C3.2, not owed by H10):

```text
  - Gate impact (H10): no stage id, `when=` token, config key, prompt, agent id or CI gate
    moves; `design.md` §14 already carries the usage line (`tests/test_design_doc.py` pins
    it), so no doc re-baseline and `uv.lock` is untouched.
```

## 6. Proposed amendment text

**Offer only — not applied.**

(a) `docs/chain-contract.md:176` (§4.1) — the wording F1 trips on:

> old: ``--set k=v`` is the **only** input channel: positional arguments are not accepted, and there are
> no per-input flags
>
> new: ``--set k=v`` is the **only** input channel: the chain name is the sole positional
> argument accepted, and there are no per-input flags

(b) `docs/chain-contract.md:394` (§11), same correction:

> old: `<chain>` is a declared chain name. Positional arguments are not accepted; `--set` is the only
> input channel (§4.1).
>
> new: `<chain>` is a declared chain name and the only positional argument accepted; `--set` is
> the only input channel (§4.1).

(c) If Q2/Q3 below are settled, the answer is **appended** as a new §17 row — next free id is
**Z44** today (highest present row is Z43) — recording `--list`'s order and the `--json` shape,
referencing `07-C3.3` and `docs/chain-contract.md` §11. Do **not** amend Z30: §17 rows are
append-only, never folded into or renumbered (`aidw/conventions.md`).

(d) A new §17 row is also the natural home for the F2 answer (what a valid invocation does before
C4.2), if the owner wants that recorded rather than left to C4.2.

## 7. What the prompt must carry

Traps, fixed decisions and non-goals for the task prompt's own sections:

1. **Coexistence is the constraint, not the cleanup.** `run.py` and the config-driven surface
   coexist until C7.1 (`:222`). C3.3 must not delete the legacy dispatch, must not break
   `tests/test_run_workflow.py`, and must not make `task-to-pr 07 C3 3` fail. "No positional
   arguments" applies to *inputs*, never to the chain name.
2. **Typer mechanics.** `run_chain`'s `workflow` is a required `typer.Argument`
   (`aidw/cli.py:796-800`); `aidw run --list` cannot parse until it becomes optional, and the
   legacy form must then still exit 2 (not traceback) when `<chain>` is missing.
3. **Two namespaces, one flag name.** `--set` is chain inputs only; do not let it reach a
   workflow's own flags, and do not add per-input flags (that is how `run` grew fourteen
   options, `:142`).
4. **`required` is derived, never declared.** `ChainInput.required` is `True` iff `default` is
   absent (`aidw/chain_registry.py:221-232`). `--list` prints that flag; it must not invent a
   `required:` config key.
5. **`path` means `repo.root`.** The control worktree is the target repo root; "must exist" is
   a real filesystem check at parse time, before any record.
6. **Refusals are one message per case, naming four things** — chain, input, value, expected
   type — and all happen before anything is written. Exit 2, `EXIT_USAGE` (`aidw/cli.py:80`).
7. **`load_chains(workflows=…)` is required** and the mapping must expose `.run`
   (`aidw/chain_registry.py:791`). Assemble it from five modules already imported at
   `aidw/cli.py:70-74` — and do not re-implement signature extraction; C3.2's
   `_accepted_args` is the one seat (`:295-298`).
8. **Do not import workflow modules into `chain_registry`.** Its import set is pinned
   (`tests/test_chain_registry.py:1643`); the mapping is the caller's.
9. **Synthetic config in tests.** This repo has no `aidw.config.yaml` until C7.2, so `--list`
   tests must build a target config in `tmp_path`. Add an isolation case: legacy names must not
   leak into `--list` ("every **configured** chain").
10. **Five gates, no linter, no formatter, no type-checker.** New dependency ⇒
    `pyproject.toml` **and** `uv.lock` in the same change (`--frozen` CI).
11. **No Pi model anywhere in the tests.** `--list` and the refusal paths need none; the engine
    does not exist yet, so nothing here should reach a "run a chain" success path.

## 8. What I did not check

- The **full suite**. I ran exactly one targeted test (`pytest -k section_14` → 2 passed) to
  confirm the §14 pin is green today. No `uv sync`, no `aidw doctor`, no five-gate run.
- Any **real Pi invocation** or non-dry-run workflow — by rule. `--dry-run --no-fetch` only.
- Any **live GitHub read** (`gh`) and any fetch of `origin/main`: `--no-fetch` was used, and
  freshness of the base branch was not a questioned premise.
- **Deployed/installed behaviour** of the wheel.
- A **Typer prototype** for `--list` with an optional argument — the constraint in §7.2 is read
  from the signature, not executed.
- **C3.4/C4.2 internals** beyond what they imply for this task (e.g. how doctor will satisfy
  `Z23` while still needing `inspect.signature` over workflow modules).
- Nothing was excluded by a focus argument — none was supplied.

## Decision

Recorded 2026-12-03T12:15:42Z. Owner: the repository owner, answering §10 in one message
("accept all recommendations, make spec/task updates as appropriate"). All four recommendations
were accepted; none was rejected or modified. The header's verdict line is unchanged because it
describes the tree this pass judged (`cc244e8`); the tree that now carries the decision is the
commit below.

### 1. Valid invocation before C4.2 — **A** (validated, then exit 2 naming C4.2)

`--list` and input validation only; an invocation whose inputs *parse* refuses at exit 2 with one
message naming C4.2, recorded as a **temporary** §10 row that C4.2 deletes.
Rejected **B** (a stub `run_chain` in `aidw/workflows/chain.py`): C4.2 lists that file as *new*, so
B fixes the seam's shape before the engine's needs are known, and §10 says the chain layer never
invents an exit code — A keeps the contract the authority.
Applied: `docs/chain-contract.md` §10, temporary row.

### 2. `--list` order — **A** (declaration order)

The order the `chains:` mapping declares, which `load_chains` returns; never alphabetical, never
re-sorted.
Rejected **B** (sorted by name): `load_chains` already returns an insertion-ordered `dict` in
declaration order (`aidw/chain_registry.py:379-381`), so A is zero new code and follows the config
the operator reads; B would diverge from declaration order for no stated reason.
Applied: `docs/chain-contract.md` §11, `design.md` §14.

### 3. `--list --json` shape — **A**

Exactly `{"chains": [{"name": …, "inputs": [{"name": …, "type": …, "required": …}]}]}` —
the same content *and order* as the text form; neither form prints `default`.
Rejected **B** (name-keyed map): it discards the order decision 2 just fixed and diverges from the
text output that `--json` is specified to echo (`docs/chain-contract.md:391`).
Applied: `docs/chain-contract.md` §11, `design.md` §14.

### 4. Workflows-mapping home — **B** (one neutral module)

Home: **`aidw/chain_wiring.py`**, exported once and imported by `cli`, `doctor` and the engine.
Rejected **A** (a module-level constant in `aidw/cli.py`): `aidw/cli.py:33` imports `run_doctor`, so
`doctor.py` cannot import from `cli.py`, and `doctor.py` imports no workflow module today — the
C3.4 duplication is certain, not hypothetical.
Also considered and rejected as the home: `aidw/workflows/__init__.py` — eagerly importing all five
workflow modules from the package `__init__` re-enters the documented
`target_config → workflows.prompt` cycle at import time (`aidw/target_config.py:1215`).
Applied: the roadmap entry's `Deliverable:`.

### Consequential corrections applied

- `docs/chain-contract.md` §4.1 and §11, and `design.md` §14: "positional arguments are not
  accepted" → the chain name is the sole positional argument; the constraint is on *inputs* (F1).
- Roadmap Done-when: "before any **run** record exists" → "before any **chain** record exists"
  (F6); "in a stable order" → declaration order (decision 2).
- Roadmap Done-when: the three legacy names keep their `phase epic task` form until C7.1, per the
  epic C7 intro (`docs/tasks/07 - Configurable chains.md:222`) (F1).
- Roadmap headline: `docs/chain-contract.md §4.1` added to the citation parenthetical (F7).
- Roadmap Notes: coexistence constraint, the exit-2-before-C4.2 rule, the `chain_wiring` home,
  and the no-config-until-C7.2 test fixture note.
- Roadmap Deliverable: `aidw/chain_wiring.py` added; "no positional arguments" → "the chain name
  as the only positional".
- Roadmap Tests: declaration order, the `--json` shape, and legacy-name isolation added; the
  stale "new `tests/test_chain_registry.py`" qualifier dropped (C3.1 created it, C3.2 extended it).

### Recorded in §17

`design.md` **Z44** (next free after Z43; `tests/test_design_doc.py` pins rows by task id, not by
`Z` number, so the id is claimed rather than hardcoded into the roadmap) records (a)–(d) and cites
`07-C3.3`, `docs/chain-contract.md` §10/§11 and `aidw/chain_wiring.py`.

### Verification actually run after the edits

```text
uv run aidw tasks --validate              → (no output)
parser guard                              → 182 tasks, none collapsed
uv run aidw prompt 07 C3 C3.3 --dry-run   → no cited-spec-section problems for `C3.3`
uv run --frozen pytest tests/test_design_doc.py -q → 68 passed
```

The dry run now also reports `a real run requires a clean working tree.` — that is this branch's
uncommitted (now committed) change, not a task finding.

### What clears the verdict

The spec corrected in this branch and the entry correction below must merge; the entry is then
**READY** — no Blocker was ever present, and the four decisions are now fixed.

Files: `design.md`, `docs/chain-contract.md`, `docs/tasks/07 - Configurable chains.md`.
Commit: see the commit named in the delivering message (this file is never committed).
