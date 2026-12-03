# Preflight — 07-C3.2

- Verdict: NEEDS A DECISION FIRST *(for `main@1757cc7`; the decision is now recorded on branch `07-C3.2-decisions` at `990afba` — merge it and the entry is READY)*
- Phase: 07
- Task: C3.2
- Date: 2026-12-03T08:46:58Z
- Branch: main
- Base commit: 1757cc7
- Focus: —
- Decision: owner accepted **Option A** (all nine engine-supplied parameters excluded, `dry_run` and `stream` included) and the **`ChainFieldError`** seam rule; written to `docs/chain-contract.md` §4.2, `design.md` §17 `Z42` and the C3.2 entry on branch `07-C3.2-decisions` (commits `990afba` and `89a0579`), not on `main`.

## 1. Verdict

**NEEDS A DECISION FIRST** — as judged against `main@1757cc7`. The entry's core rule is accurate and
already recorded: `docs/chain-contract.md` §4.2 fixes load-time `args:` validation via
`inspect.signature`, `design.md` §17 Z32 records the same decision plus the one-directional rule, and C3.1
shipped the `load_chains(config, *, workflows)` seam this task consumes — so the mechanism, the error shape
and the drift-test requirement are settled. What was *not* settled at that commit was the boundary of the
accepted set: all five `run()` signatures are keyword-only with no `**kwargs` (verified by command), and nine
of their keyword parameters are supplied by the caller that invokes them — `repo`, `aidt`, `workspace`,
`approve_all`, `skip_gates`, `deny_gates`, `gate_default`, `dry_run`, `stream`. Read literally, §4.2
accepted every one, which lets a chain write `approve_all: true` and reach a state §7.3 promises is
impossible, lets a step declare `dry_run: true` and record `succeeded` for a run that did nothing, and lets
`repo:` collide with the engine's own keyword in C4.2 (a `TypeError` mid-chain — the failure Z32 exists to
prevent). The entry already suspected this: it refused an "unknown **or non-accepted**" key, and nothing
enumerated "non-accepted".

### 1.1 Owner decision (2026-12-03) — applied on `07-C3.2-decisions`

- The accepted set is a workflow's `run()` keyword parameters **minus nine caller-supplied parameters**:
  `repo`, `aidt`, `workspace`, `approve_all`, `skip_gates`, `deny_gates`, `gate_default`, `dry_run`,
  `stream`. `dry_run` and `stream` are included, because they belong to the invocation and a declared
  `dry_run` would be a `succeeded` step with no run id that `--resume` skips forever.
- Refused = that set intersected with the workflow's own parameters, so `review` (no `skip_gates`,
  `deny_gates`, `gate_default`) needs no special case.
- A refused key is one `ERROR` `Issue` on `chains.<chain>.steps[i].args.<key>`, naming the step, the key and
  the accepted set, and naming the `gates:` key for one of the four gate parameters.
- A `workflow` name absent from the injected `workflows` mapping **raises `ChainFieldError`** — a caller
  contract violation, never a config `Issue` (C3.1 reserved the hierarchy for exactly this).
- Rejected: accepting every keyword literally (voids §8.6 I1, and leaves C4.2 a duplicate-keyword
  collision to resolve by precedence), and a per-workflow whitelist (breaks §4.2's one-directional rule).

Result: `main` is unchanged, so the verdict above still describes the tree a reader of `main` sees; the
branch carries the amendment and the corrected entry, and the four targeted suites below pass on it.

## 2. Findings

| # | Class | Finding | Status |
|---|---|---|---|
| F1 | **Owner decision** | The accepted set read literally from §4.2 includes nine caller-supplied parameters (`approve_all` bypasses §7.3; `dry_run` silently no-ops a step; `repo`/`aidt`/`workspace` collide with C4.2's own keywords) | **Resolved** — excluded, §4.2 + Z42 |
| F2 | **Owner decision** | "Non-accepted" was undefined; no spec enumerated the distinction the Done-when assumed (failure mode 7) | **Resolved** — nine names enumerated in the entry and §4.2 |
| F3 | **Stale/incorrect citation** | `Design 12.2` is silent (0 occurrences of "args" in `design.md:1885-1917`); `EXTRACTION.md §3.5` is the stage inventory and says nothing about signatures; the rule lives in `docs/chain-contract.md` §4.2 (was uncited) and `design.md:2281` | **Resolved** — headline now cites `Design 8.6, Design 17, docs/chain-contract.md §4.2` |
| F4 | **Trap — shared fixture breaks** | `VALID_CHAINS` declares `args: {phase, pr, dry_run, iterations}` for `workflow: implement`; `phase`/`iterations` are not `implement.run()` keywords. `_load()` passes `workflows={}`, and two tests assert that an inert mapping changes nothing and that four non-`implement` keys are issue-free — ~43 tests rest on that fixture | **Carried into the entry's `Tests:` row** (five named re-baselines, including the AST import-set test that `inspect` breaks); the implementation still has to do it |
| F5 | **Spec silence** | A chain naming a workflow absent from the injected mapping was undefined (fail closed, skip, or raise?) | **Resolved** — `ChainFieldError`, stated in the entry; recorded in Z42 (internal seam, deliberately not in the repo-facing §4.2) |
| F6 | **Missing Gate impact line (H10)** | Scope touches the chain checker and re-baselines a drift-relevant fixture, but the entry named no "Gate impact:" line | **Resolved** — the `Notes:` line now states that no document/schema/prompt/inventory/CI item moves and names what does (§4.2 paragraph, Z42, the fixture) |
| F7 | **Note — Issue `source`** | §4.2 fixes the message, not the dotted path; C3.1's convention implies `chains.<n>.steps[i].args.<key>` | **Carried** — now explicit in the entry |
| F8 | **Note — "exit 2" unattestable here** | `load_chains` has no production caller yet; exit 2 arrives with C3.4/C4.2. Assertable now: exactly one `ERROR` `Issue` on the right path | **Carried** — the entry says `ERROR` `Issue`, not "exit 2" |
| F9 | **Operational trap — this report dirties the control tree** | `git.is_clean` counts untracked files (`aidw/git.py:177-186`), so writing `preflight.md` makes a real `aidw prompt 07 C3 C3.2` refuse at exit 4 until the file is committed, ignored or moved. The new output is its own blocker. | **Open — owner's choice**; see §4.1 |

## 3. Premises verified

| # | Premise (from the entry or its Done-when) | Held? | Evidence |
|---|---|---|---|
| P1 | The entry is unticked and is the next entry after a ticked C3.1 | ✔ | `aidw tasks --phase 07`; `docs/tasks/07 - Configurable chains.md:132` |
| P2 | The roadmap file parses without id collapse; no format errors | ✔ | `182 tasks, none collapsed`; `aidw tasks --validate` prints nothing (before and after the edit) |
| P3 | A `workflows` seam already exists on `load_chains` and is deliberately unused | ✔ | `aidw/chain_registry.py:319-331`, `:50-52`; `tests/test_chain_registry.py:384-405` |
| P4 | `StepDefinition.args` exists as a read-only mapping; keys were unvalidated, values validated as tokens | ✔ | `aidw/chain_registry.py:204-206`, `:644-668`, `:917-941` |
| P5 | All five `run()` are keyword-only with no `*args`/`**kwargs`, so "keyword parameters" is a finite, well-defined set | ✔ | command in §4.1 |
| P6 | The config layer must not import a workflow module; the rule is executable | ✔ | `aidw/chain_registry.py:22-32`; `tests/test_chain_registry.py:1235-1257` |
| P7 | Tests may import the workflows (function-local pattern), so a pinned accepted-key table is derivable | ✔ | `tests/test_chain_registry.py:918-931` |
| P8 | Z32 already recorded this task's decision, so no new row was owed *for the core rule* — the boundary is what needed one | ✔ | `design.md:2281` (pre-edit: "The engine task (C3.2) implements it; this row fixes the decision and its error shape") |
| P9 | The next free §17 row was `Z42` | ✔ | last row was `Z41` at `design.md:2290`; `Z42` absent before the edit, present now |
| P10 | `docs/chain-contract.md` §4.2 exists and its heading is pinned — the amendment appends, never rewords | ✔ | `docs/chain-contract.md:183`; `tests/test_design_doc.py:492-494` |
| P11 | `Design 12.2` resolves, so AIDW's scan was satisfied — F3 is relevance, not resolution | ✔ | `design.md:1885-1917` |
| P12 | `EXTRACTION.md §3.5` exists and lists exactly the five workflows | ✔ | `docs/migration/EXTRACTION.md:306-330` |
| P13 | No prompt, agent config, inventory, `when=` token, stage id or CI gate is touched; no new dependency, so `uv.lock` stays | ✔ | `AGENTS.md:24-28`; no `docs/task-prompts/07-C3.2-prompt.md` |
| P14 | `tests/test_plan_stages.py` is untouched by the seam ("if the seam touches it") | ✔ | `grep -c "chain_registry\|load_chains" tests/test_plan_stages.py` → 0 |
| P15 | No existing test pinned an arbitrary `args` key as accepted *by design* (only the fixture-driven cases break) | ✔ | `tests/test_chain_registry.py:995-1006` is the only such pin and it is fixture-driven |
| P16 | The new citations resolve: `docs/chain-contract.md` is a recognised citation token and `§4.2` is in its window | ✔ | token dump in §4.1; `aidw prompt … --dry-run` reports "no cited-spec-section problems" on the edited entry |

## 4. What AIDW's own preflight said

`uv run aidw prompt 07 C3 C3.2 --dry-run --no-fetch` on a clean `main` — real output, verbatim:

```text
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C3.2`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
branch-setup (planned): worktree add -b 07-C3.2 /Users/phil/software-projects/aidt-workspace/07-C3.2 main
task:   Resolve `args:` against the real workflow signature
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

No refusal: exit-code class 4 (predecessor/base), 3 (cited spec) and 2 (config/agent/stage list) are all
clear. `--no-fetch` was kept deliberately — the freshness of `origin/main` is not a questioned premise.

Environment (before this run, `git status --short` was empty):

- branch `main`, base commit `1757cc7` — the base branch a real run requires;
- no dirty paths at that moment, so a real run would not have refused at exit 4;
- `git worktree list` → only `bare.git` (bare) and this `main` checkout: no leftover `07-C3.2` worktree, so
  the planned `worktree add -b 07-C3.2 …` creates rather than reuses;
- remote branches `origin/07-C3.1` and `origin/07-C3.1-preflight` exist; no `07-C3.2` branch anywhere;
- `docs/task-prompts/07-C3.2-prompt.md` does not exist → no derived prompt to reuse or regenerate;
- `docs/implementation-results/07-C3.2/` existed and was empty → this file supersedes nothing.

### 4.1 The same command after this report was written (F9), and the verification of the edits

```text
[dry-run] a real run requires a clean working tree.
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C3.2`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
branch-setup (planned): worktree add -b 07-C3.2 /Users/phil/software-projects/aidt-workspace/07-C3.2 main
```

Writing `preflight.md` is enough to make a real run refuse — `git.is_clean` counts untracked files
(`aidw/git.py:177-186`). Disposition is the owner's: commit this file (e.g. onto `07-C3.2-decisions`),
ignore it, or move it out of the tree before the real run.

Verification of the applied edits, on branch `07-C3.2-decisions`:

```text
$ uv run aidw tasks --show "07 C3 C3.2"
File:      07 - Configurable chains.md:132
Specs:     Design 17, Design 8.6          # display omits the document channel; see the token dump
$ uv run aidw tasks --validate             # (no output)
$ uv run python -c '… _citation_tokens(headline + Done when + fields) …'
(69, 79, 'design', 'Design 8.6')
(81, 90, 'design', 'Design 17')
(97, 114, 'document', 'chain-contract.md')      # window carries §4.2
(1196, 1213, 'document', 'chain-contract.md')
(1254, 1263, 'document', 'design.md')
(3437, 3458, 'document', 'target-repo-config.md')
(3538, 3555, 'document', 'chain-contract.md')
(3625, 3634, 'document', 'design.md')
$ uv run --frozen pytest tests/test_design_doc.py tests/test_roadmap.py tests/test_roadmap_format.py tests/test_chain_registry.py -q
196 passed in 21.4s
$ git log -1 --format='%h %s'
990afba docs(07): record the C3.2 args: accepted-set decision
```

Five-signature command behind P5 (real output):

```text
prompt: 21 params, kinds={'KEYWORD_ONLY'}   VAR_KEYWORD present: False
implement: 15 params …   review: 9 …   fix: 14 …   approve: 11 …   (all KEYWORD_ONLY)
VALID_CHAINS[0].args keys not in implement.run(): ['iterations', 'phase']
engine-owned-looking params accepted by every workflow: ['aidt', 'approve_all', 'deny_gates', 'dry_run', 'gate_default', 'repo', 'skip_gates', 'stream', 'workspace']
```

## 5. Entry text as applied (branch `07-C3.2-decisions`, commits `990afba`, `89a0579`)

This is no longer a proposal: the four field lines below are what the branch carries, so the printed route
to future changes is the same one — `aidw run`'s `update-roadmap` stage, or the owner's own edit; `I7` owns
`docs/tasks/*.md`, and once the tick happens its postcondition is a byte-exact checkbox flip (Z13).

```markdown
- [ ] **C3.2. Resolve `args:` against the real workflow signature** (Design 8.6, Design 17, docs/chain-contract.md §4.2)
  - Done when: every `args:` key on a `workflow` step is validated at load against that workflow's `run()` keyword parameters (via `inspect.signature`) **minus the engine-supplied set** — `repo`, `aidt`, `workspace`, `approve_all`, `skip_gates`, `deny_gates`, `gate_default`, `dry_run`, `stream` — and a key that is unknown, or known but engine-supplied, is one `ERROR` `Issue` on `chains.<chain>.steps[i].args.<key>` naming the step, the key, the accepted set and, for a refused gate parameter, the `gates:` key that owns it; a change to any workflow's `run()` signature that a chain still satisfies keeps loading, and one it breaks fails a test rather than raising `TypeError` mid-chain; the accepted-key table is derivable in tests without importing a workflow module into the config layer; a `workflow` name absent from the injected `workflows` mapping raises `ChainFieldError` rather than producing a config `Issue`. Five gates green.
  - Deliverable: `aidw/chain_registry.py` (signature extraction + validation, with the workflow modules injected by the caller), `docs/chain-contract.md` §4.2 (the engine-supplied exclusion), `design.md` §17 (the row recording it), and the tests below.
  - Tests: `tests/test_chain_registry.py` (unknown arg refused; each engine-supplied arg refused, with the `gates:` pointer where one exists; every workflow's accepted-key set pinned against its real `run()` signature; a synthetic signature change fails; a missing `workflows` entry raises `ChainFieldError`; and the re-baselines the current fixture needs — `VALID_CHAINS` to signature-valid `args:`, `_load` to a real injected mapping, `test_the_workflows_seam_is_accepted_and_deliberately_unused` to the now-used seam, and `test_an_args_literal_is_not_treated_as_a_token` to keys `implement.run()` accepts, and `test_the_module_imports_only_config_and_stage_registry` to admit `inspect` to its AST import set), `tests/test_plan_stages.py` only if the seam turns out to touch it (today it does not).
  - Notes: This is the drift-sensitive part: the validation is a *feature* (a workflow signature change is caught at load time instead of mid-chain) but it couples the schema to five signatures, so pin the accepted-key sets in a test that fails loudly. Keep the extraction in one function so a workflow adding a parameter is a one-line test update. The excluded set is **derived, not curated** — the contract already assigns those values elsewhere: the three roots are resolved by the engine and no token form can produce a `TargetRepo`/`ToolkitPaths`/`WorkspacePaths` (§5.1), the four gate parameters are compiled from a step's `gates:` policy (§7.2, §7.3), and `dry_run`/`stream` belong to the invocation (`--dry-run` on the chain, the global `--verbose`); a key that could set one would either collide with the engine's own keyword or reach a gate outcome §7.3 and §8.6 I1 promise is impossible. Refused = that set intersected with the workflow's own parameters, so a workflow that lacks a name (`review` has no `skip_gates`) needs no special case, and a signature that *grows* a caller-supplied parameter fails the pin test instead of silently exposing it. The missing-mapping case is a caller bug, not config: `ChainFieldError`, never an `Issue`. Gate impact (H10): no prompt, agent id, `when=` token, stage id or CI gate moves; `docs/schema/aidw-config.schema.json`'s `args` node stays an unenumerable object and `docs/target-repo-config.md`'s `chains` row never claimed `args` keys; this PR adds one paragraph to `docs/chain-contract.md` §4.2 (its heading is pinned by `tests/test_design_doc.py`) and the `design.md` §17 row, and re-baselines `tests/test_chain_registry.py`'s shared fixture.
```

## 6. Amendment as applied

`docs/chain-contract.md` §4.2 — one appended paragraph, heading untouched (`tests/test_design_doc.py:492-494`
pins it):

```markdown
**Engine-supplied parameters are not settable from a chain.** Nine of the five workflows' keyword
parameters are assigned by the caller, never by config, and an `args:` key naming one of them is the same
exit-2 issue as an unknown key, on `chains.<chain>.steps[i].args.<key>`, naming the step, the key and the
accepted set. The three roots — `repo`, `aidt`, `workspace` — are resolved by the engine and can never be
written in config: §5.1's token vocabulary yields a `string`, `int`, `bool` or `path`, never a
`TargetRepo`, `ToolkitPaths` or `WorkspacePaths`. The four gate parameters — `approve_all`, `skip_gates`,
`deny_gates`, `gate_default` — are compiled from the step's `gates:` policy (§7.2), which is the only
channel that may widen what a chain approves (§7.3). The two mode and display flags — `dry_run` and
`stream` — belong to the invocation: `--dry-run` on the chain (§11) and the global `--verbose` that
streams the transcript. A step that could declare its own `dry_run` would be recorded `succeeded` for a
run that never happened, with no run id to tell it apart from a real success, and a later `--resume`
would skip it forever. A workflow that does not accept one of these names has nothing to refuse, so the
rule is the excluded set intersected with that workflow's own parameters, pinned in a test against all
five signatures: a workflow that grows a caller-supplied parameter fails that test rather than silently
exposing it to config.
```

`design.md` §17 — new row `Z42`, appended after `Z41` (never folded into Z32; `aidw/conventions.md`), cited
as `(07-C3.2; design §§8.6, 12.2; docs/chain-contract.md §4.2 …)`, recording the nine names, the derivation,
the three readings that were not survivable, the two rejected options, the `ChainFieldError` seam rule, and
the fact that it is contract text until C3.2 implements it (so it records no runtime evidence).

Note for the next reader: `Z42` was free only as of `1757cc7`; re-check before writing another row.

## 7. What the prompt must carry

- **The accepted set is decided and enumerated** — nine names, refused as `ERROR` `Issue`s on
  `…args.<key>`, with the `gates:` pointer for the four gate parameters. Do not re-open it.
- **`tests/test_chain_registry.py` re-baselines**: `VALID_CHAINS` (`phase`/`iterations` are not `implement`
  keywords), `_load` (`workflows={}`), the seam test (asserts the seam is inert), the literal test (asserts four
  non-`implement` keys are issue-free) and `test_the_module_imports_only_config_and_stage_registry`, whose
  AST import-set equality assertion fails the moment `inspect` is imported. "Add tests" is not enough here.
- **A missing `workflows` mapping entry raises `ChainFieldError`** — not an `Issue`, not a silent skip. The
  mapping's completeness is C3.4's/C4.2's to assert where they build it.
- **Dotted `source`** `chains.<chain>.steps[i].args.<key>` (not `…args`), so `format_issues` output is
  uniform with `_parse_args`' value errors.
- **Message content**: step id, key, the accepted set (a 21-key list for `prompt` is fine — do not
  truncate), and the `gates:` pointer for an engine-supplied gate parameter.
- **One extraction function** (Z32/§4.2), so a signature change is a one-line test update; pin all five
  accepted-key sets in one table test with the workflow modules imported **inside** the test function
  (`tests/test_chain_registry.py:918` is the pattern).
- **Do not** import a workflow module into `aidw/chain_registry.py`; keep the AST import-set test green.
- **Do not** widen any `run()` signature, define a second spelling for step/token/precondition, or reword
  `docs/chain-contract.md` §4.2's heading.
- **"Five gates green"** = exactly the five commands in `AGENTS.md:24-28`; `pytest` is the only
  verification, no test may invoke Pi, and no `*-pytest-*` state may be left under `runs/`.
- **Non-goals**: `--set` coercion (C3.3), resolution/exit-4 (C4.2), `gates:` values (C5.3) — this task
  validates `args:` keys only.
- **Provenance**: `docs/task-prompts/07-C3.2-prompt.md` does not exist, so the prompt is generated fresh.

## 8. What I did not check

- No full `pytest` run, no `uv sync --frozen`, no `uv run aidw doctor`, no `uv run aidw agents validate
  --strict`, no `uv run aidw prompts check` — only the four suites named in §4.1, run because this pass
  edited `design.md`, `docs/chain-contract.md` and a roadmap entry.
- No real Pi invocation, no `aidw <workflow>` run without `--dry-run`, no `aidw exec`.
- No `gh` read: GitHub state and the `origin/07-C3.1*` branches are reported from `git branch -a` only.
- `origin/main`'s freshness was not verified (`--no-fetch` was deliberate).
- How C4.2 and C5.3 will actually pass `repo`/`approve_all` — F1's collision argument reads the future call
  shape (§7.2's "compiled at the call site"), not shipped code.
- C3.4's `aidw doctor` wiring, beyond confirming that no production caller of `load_chains` exists today.
- Whether the branch is merged, and whether `preflight.md` is kept (F9) — both owner decisions.
- Deployed/browser behaviour: none applies to this task. No focus argument was given, so nothing was
  excluded by one.
