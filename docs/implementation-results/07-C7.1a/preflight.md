# Preflight — 07-C7.1a

- Verdict: NEEDS A DECISION FIRST
- Phase: 07
- Task: C7.1a
- Date: 2026-12-05T07:40:43Z
- Branch: 07-C7.1a-preflight
- Base commit: e74d893
- Focus: —
- Decision: A — keep the shipped token mechanism; `review-and-fix` declares `phase`/`task` and binds `pr: pr_number` (owner-settled 2026-12-05, §Decision). Header verdict kept: it describes the tree the pass judged. Clears the verdict: the entry correction in this commit (`docs/tasks/07 - Configurable chains.md:234-237`); no spec amendment was needed, so the entry is READY once this PR lands.

## 1. Verdict — NEEDS A DECISION FIRST

The entry is well-shaped, correctly sized, cites sections that all exist and say what it
claims, and every dependency it names is ticked. AIDW's own preflight has nothing to say
against it (§4). What it does not have is a settled answer to one question its own `Done when:`
raises: **how does `review-and-fix` obtain the PR its `review_followups` precondition is
evaluated against?** The entry implies a `pr` input ("each declaring the inputs its workflows
need"); `docs/chain-contract.md` §5.4 and the shipped `aidw/discovery.py` say no built-in can
read a declared input — `phase` and `task` are "the only input names a built-in reads", the PR
is derived from run state, and §4.1 says a chain declaring neither "simply cannot use a
built-in". Verified by command: a `review-and-fix` shaped like the entry's table (a `pr` input,
no `phase`/`task`) loads with **zero** issues and then fails its own precondition with
`DiscoveryError: the chain declares no phase/task input` (§2 F1).

The two ways out cost differently — correct the entry to the shipped mechanism and accept that
the example's `review-and-fix` reviews only a PR a recorded `implement` run opened on the
derived branch, or amend the token contract so a declared `pr` input is readable (which grows
the task past its own "one deliverable class" sizing claim and re-baselines
`tests/test_chain_tokens.py`). §10 asks; §5 proposes the entry text for the first option.

Second, smaller finding: the `Done when:`'s enumerated table asserts step ids/types/workflows,
`inputs`, `requires` and `gates` — but not the steps' `args`. `load_chains` green is not
runnable green: an example whose `prompt`/`review`/`fix` steps declare `args: {}` loads with
zero issues (verified, F2), so a test written exactly as specified passes on an example that
cannot run. That is a mechanical correction to the entry, not a decision (§5).

## 2. Findings

| # | Class | Finding | Evidence |
|---|---|---|---|
| F1 | **Owner decision** — the specs fix the mechanism, the entry's shape cannot use it | `review-and-fix`'s `requires: [review_followups]` resolves through `recorded_pr_number` → `branch_name(repo, inputs)`, which needs the **`phase` and `task` inputs**; no built-in reads a declared `pr`. A chain shaped like the entry's table (`pr` input only, no `phase`/`task`) loads clean and then stops exit 4 on its own precondition. Nothing in the entry says where `review-and-fix` gets its `phase`/`task`/PR, so either the example declares them and binds `pr: pr_number` (the shipped mechanism) or the contract gains a `pr`-input reading (a token-semantics change). | `docs/chain-contract.md:381-403` (§5.4: "`phase` and `task` are the only input names a built-in reads"); `docs/chain-contract.md:283-284` (§4.1: "A chain that declares neither is a legal chain — it simply cannot use a built-in"); `aidw/discovery.py:175-201` (`branch_name` raises on a missing `phase`/`task`), `:246-264` (`recorded_pr_number`), `:295-311` (`review_followups`); command in §3 P6 |
| F2 | **Unverifiable Done-when** — "asserted per <thing>", the thing not enumerated | The table asserts no step's `args`, so "runnable config" (the entry's own headline) is never asserted; `load_chains` validates `args:` **key membership**, never required-ness, and a workflow's missing required keyword raises `TypeError` at dispatch (no `except TypeError` in `aidw/workflows/chain.py`). Verified: the same three chains with `args: {}` on every `prompt` step load with `issues: []`. | entry `docs/tasks/07 - Configurable chains.md:234`; `aidw/chain_registry.py:924-948` (`_parse_args`), `aidw/workflows/chain.py:675-694` (`dispatch_keywords` filters only); command in §3 P7 |
| F3 | **Trap** — re-baseline leaves a false-but-green test | `tests/test_packaging.py`'s seeded property test asserts "the wheel carries it exactly when it lives under one of the three force-included dirs". A force-included root file makes that false; with the pinned seed the new path is **not** sampled, so the test stays green and becomes a landmine that a later added file (or seed change) trips. `bundled = rel.startswith(ASSET_PREFIXES)` is the predicate to re-baseline, not just the equality assertion the entry names. | `tests/test_packaging.py:508-548` (property test, `PACKAGING_PROPERTY_SEED = 8101`, `RUNS = 40`, `SAMPLE = 6`); simulation in §3 P8 |
| F4 | **Trap** — the constant is directory-shaped | `RUNTIME_ASSET_DIRS` is name→dest and `ASSET_PREFIXES = tuple(f"{name}/" …)` is derived from it. Adding a *file* entry naively produces the prefix `chains.example.yaml/`, which matches nothing, silently narrowing `test_wheel_ships_every_tracked_runtime_asset` and `test_wheel_assets_match_the_sdist_assets` while the force-include equality test goes red. The "root-file exception" needs a separate constant, not a fourth key. | `tests/test_packaging.py:47-56` |
| F5 | **Under-stated re-baseline** | `tests/test_packaging.py` claims "three" in five places beyond the invariant comment the entry names — module docstring, section banner, two docstrings, the property-test banner — and `pyproject.toml`'s comment says "Only runtime assets are listed", which is exactly what the new entry is not. `BUILD_SCOPE` omits the new root file, so "a build rewrites nothing" would not observe a rewrite of it. | `tests/test_packaging.py:1-10`, `:274`, `:329`, `:389`, `:508`, `:522`; `pyproject.toml:25-40`; `tests/test_packaging.py:180-183` |
| F6 | **Stale spec text (cross-task, not this entry's)** | `docs/chain-contract.md`'s Status still says the layer "is built by tasks C2.1–C7.1" and "until C7.1 deletes `aidw/workflows/run.py`"; `design.md` §8.6's tail says the same. `C7.1` no longer exists — the split replaced it with C7.1a/b/c. C7.1b's `Done when:` already owns the Status paragraph; nothing here needs to move, and this entry correctly states the chain contract does not move. | `docs/chain-contract.md:3-6`; `design.md:1423-1425`; C7.1b's `Done when:` at `docs/tasks/07 - Configurable chains.md:234`-region (`:51` in the file) |
| F7 | **Note — intentional no-op to record** | `review-and-fix`'s `gates: {approve-fix-pr: ask}` is behaviourally identical to declaring nothing (`ask` compiles into neither `skip_gates` nor `deny_gates`), and the entry requires it deliberately as documentation of the human path. Worth stating so a reviewer does not call it dead config and an implementer does not "simplify" it away. | `aidw/chain_registry.py:201-208` (`GATE_POLICIES`), Z62 ("`ask` → neither"); entry `:237` |
| F8 | **Note — parity bound the entry states but does not enumerate** | `task-to-pr`'s post-`prompt` worktree/task-prompt discovery becomes the `task_prompt` token, so a missing prompt is exit **4** naming the token where the legacy chain printed `chain stopped: no task prompt found` and returned **2**. The entry's bound ("bounded to step order, bindings, preconditions and gate policy") covers it, but the byte/exit difference is worth carrying into the prompt. | `aidw/workflows/run.py:219-232` (legacy exit 2); `docs/chain-contract.md:381-390` (`task_prompt` unmet), `:146-148` (a step whose `args` cannot be resolved stops at exit 4) |

## 3. Premises verified — what held, with evidence

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| P1 | The entry is unticked and unique; `07` has exactly one `C7.1a` | verified | `uv run aidw tasks --phase 07` → `[ ] 07 C7 C7.1a`; `docs/tasks/07 - Configurable chains.md:233` |
| P2 | Every named dependency is ticked (`C3.1`, `C4.2`, `C4.3`, `C5.1`, `C5.2`, `C5.3`) | verified | `uv run aidw tasks --phase 07` → all six `[x]`; predecessor `C6.2` `[x]` |
| P3 | No task prompt and no implementation-results dir exist for this task, and no `07-C7.1a` branch/worktree | verified | `ls docs/task-prompts/ \| grep 07-C7.1` → nothing; `ls docs/implementation-results/07-C7.1a` → No such file (before this report); `git branch --list 07-C7.1a` → nothing; `git worktree list` |
| P4 | `aidw/workflows/run.py` still holds the three legacy chains and stays byte-identical under this entry | verified | `aidw/workflows/run.py:183` `task_to_pr`, `:256` `review_and_fix`, `:317` `prompt_to_fix`; no deliverable names `run.py` |
| P5 | The three legacy compositions match the entry's table (step order, and which chain auto-approves) | verified | `run.py:183-254` (prompt → implement), `:256-315` (review → fix), `:317-462` (prompt → implement → review → fix); only `prompt_to_fix` appends `GATE_FOLLOWUPS` to `skip` (`:448-453`); `review_and_fix` prints the human-action line instead (`:290-299`) and ends early on I2 (`:287-288`) |
| P6 | **False as shaped**: `review-and-fix` cannot resolve `review_followups` from a `pr` input | **false** | `uv run python -c 'from aidw import discovery; discovery.review_followups(None, None, {"pr": 7})'` → `DiscoveryError : the chain declares no phase/task input; a task branch is repo.branch_pattern formatted from the reserved phase and task string inputs (§4.1, §5.4)` |
| P7 | `load_chains` green does not imply runnable (missing `args` load clean) | verified | `load_target_config` + `load_chains(..., workflows=WORKFLOWS)` on the three chains with `args: {}` on every `prompt` step → `issues: []`, `loaded: ['prompt-to-fix', 'review-and-fix', 'task-to-pr']` |
| P8 | The seeded property test would **not** sample a new root file (so F3's landmine stays green) | verified | `random.Random(8101).sample(<sorted tracked non-aidw paths + "chains.example.yaml">, 6)` × 40 → new file never sampled (560 candidates); so the predicate becomes false but unobserved |
| P9 | A root file **can** be force-included to the wheel root, byte-identical | verified | throwaway hatchling project in `/tmp` (same `force-include` shape) built with the repo's venv: wheel members `['pkg/__init__.py', 'chains.example.yaml', 'prompts/a.md']`, `z.read("chains.example.yaml") == b'chains: {}\n'`; scratch dir removed |
| P10 | The three chains as the entry describes them **do** load with zero issues through the shipped validator and the real five-module mapping, unlicensed | verified | `load_target_config(Path(".../chains.example.yaml"))` + `load_chains(cfg, workflows=WORKFLOWS)` on the §5 proposal → `target-config issues: []`, `chain issues: []`, `loaded: ['prompt-to-fix','review-and-fix','task-to-pr']`; `allow-followups: approve` needs no lever (`PROTECTED_GATE_NAMES` excludes it) |
| P11 | The `Done when:`'s assertion targets all exist on the loaded model | verified | `StepDefinition(id, type, workflow, args, gates, requires)` `aidw/chain_registry.py:311-337`; `ChainInput(name, type, default, required)` `:296-308`; `ChainDefinition(name, inputs, steps)` `:337-345` |
| P12 | `load_chains(config, *, workflows)` is loadable from a test exactly as the entry says, and `WORKFLOWS` is the five-module mapping | verified | `aidw/chain_registry.py:559-561`; `aidw/chain_wiring.py:30-38`; the existing helper `tests/test_chain_registry.py:232-243` |
| P13 | A `schema_version: 2` file carrying only `chains:` is a valid whole target config | verified | `load_target_config` on the candidate → `issues: []`; `SUPPORTED_SCHEMA_VERSION = 2` `aidw/target_config.py:1169`; `TOP_LEVEL_KEYS` includes `chains` `:129-152` |
| P14 | `schema_version: 2` is **not** re-checked by `load_chains`, so the test must assert it through the loader | verified | `aidw/chain_registry.py:564-567` ("the `chains:`-requires-`schema_version: 2` gate is *not* re-checked") |
| P15 | `pyproject.toml` has exactly three force-include entries today; `docs/` is dev-time payload | verified | `pyproject.toml:37-40`; `tests/test_packaging.py:55-59` (`DEV_TIME_PAYLOAD_PREFIXES` includes `"docs/"`), `:278-283` |
| P16 | `design.md` §3's opening sentence is the one the entry says must change, and no test pins its wording | verified | `design.md:128-130`; `tests/test_design_doc.py:1153-1175` asserts *presence* of path entries only; `grep -rn sibling tests/` → no pin on that sentence |
| P17 | Adding a line to §3's tree does **not** break `tests/test_readme_doc.py` (the README Layout block is a presence check, not equality) | verified | `tests/test_readme_doc.py:94-107`, `:292-300` (`if entry not in section`) — the earlier 07-C7.1 preflight implied otherwise; it does not hold |
| P18 | `design.md` §8.6 is already the reduced pointer + I1/I2/H3.3, so citing `Design 8.6` is current | verified | `design.md:1380-1426`; `tests/test_design_doc.py` §8.6 pins (I1 phrase, `chain complete.` absent) |
| P19 | §8.6 itself commissions the file and names it | verified | `design.md:1423-1425` ("they exist only as entries in `chains.example.yaml` and in this repo's own config") |
| P20 | The next free §17 row is `Z68` (max today is `Z67`), and the entry correctly does not hardcode a number | verified | `grep -o 'Z[0-9]\+' design.md \| sort -uV \| tail -3` → `Z65 Z66 Z67`; `tests/test_design_doc.py` pins rows by task id, not by `Z` |
| P21 | The example breaks no other inventory: it is not read by `aidw/`, not a prompt/script, not ignored by git | verified | `grep -rn chains.example aidw/` → nothing; `git check-ignore -v chains.example.yaml` → exit 1 (not ignored) |
| P22 | `aidw doctor`'s toolkit-root check is unaffected by one extra root file | verified | `aidw/doctor.py:960-1000` checks only `prompts`, `scripts`, `agent-configs`, `agents` |
| P23 | The entry does not trip the C8.2 sizing rule (one test re-baseline, one document) | verified | `prompts/task-prompt.md:56-59`; deliverables are 1 new test + 1 re-baselined file + `design.md` + `pyproject.toml` |
| P24 | `tests/test_workflow_stages_doc.py` is genuinely unchanged by this entry | verified | it matches only `### <workflow> — stage inventory` headings; `grep -c chains tests/test_workflow_stages_doc.py` → 0 (and `docs/workflow-stages.md` does not move here) |

## 4. What AIDW's own preflight said, and the environment

`uv run aidw prompt 07 C7 C7.1a --dry-run --no-fetch` — verbatim:

```text
[dry-run] a real run requires the base branch `main` (currently `07-C7.1a-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C7.1a`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
stage:  preflight [succeeded] (planned) model=deepseek/deepseek-v4-pro
[dry-run] the preflight writes no report; a real run refuses exit 2 when its verdict is `NEEDS A DECISION FIRST`.
branch-setup (planned): worktree add -b 07-C7.1a /Users/phil/software-projects/aidt-workspace/07-C7.1a main
task:   Ship `chains.example.yaml` as runnable config
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

Read as the three checks it is: no exit 4 (base branch and predecessors), no exit 3 (cited spec
sections), no exit 2 (config/agent/stage list). `uv run aidw tasks --validate` printed nothing
(no format errors) and the parser guard reported `202 tasks, none collapsed`.

`--no-fetch` was kept: the freshness of `origin/main` is not a questioned premise here (the
task creates one untracked file and changes no dependency).

The second `[dry-run]` line under the preflight stage is AIDW's own `P0`: a real run of *that*
workflow would refuse at exit 2 if its report said `NEEDS A DECISION FIRST`. This report is a
manual preflight, not a `P0` run, so it neither writes AIDW's `preflight-report.md` nor gates a
workflow; it writes only this file.

Environment, which decides whether a real run would refuse:

| Fact | Value |
|---|---|
| Branch | `07-C7.1a-preflight`, clean (`git status --short` empty) |
| Base commit | `e74d893` — identical to `main`'s head (`git rev-parse --short main` → `e74d893`) |
| Base branch for a real run | `main` (the dry run says so; this worktree is not it) |
| Existing `07-C7.1a` branch | none (`git branch --list 07-C7.1a` → nothing) |
| Existing `07-C7.1a` worktree | none (`git worktree list` shows only `07-C7.1a-preflight`), so `branch-setup` would create one |
| Other task worktrees present | `07-C4.3`, `07-C5.1`, `07-C5.2`, `07-C5.3`, `07-C6.1`, `07-C6.2`, `07-C8.1`, `07-C8.2` (plus their `-preflight` twins), `07-C7.1-preflight`, `main`, `spec-refactor`, `bare.git` |
| Uncommitted work | none — nothing to preserve, nothing to clean |

A real `aidw prompt` would therefore refuse at exit 4 from *this* worktree (not on `main`) —
environment, not a task finding — and would start from `main`'s `e74d893`.

## 5. Proposed entry replacement — a proposal, not an edit

Only the lines that must change. The roadmap is `I7`'s file (a byte-exact single checkbox flip,
Z13); the route is `aidw run`'s update-roadmap stage or the owner's own edit — never this report.

The text below is the **recommended (A)** resolution of F1: keep the shipped token mechanism and
declare what it needs. If §10 answers (B), the `review-and-fix` row changes instead to a `pr`
input and F1's amendment in §6 lands with it.

`Deliverable:` — no change needed (it already names all five paths).

`Done when:` — replace the `review-and-fix` clause and add the per-step `args` assertion. The
rest of the line stands as written:

```text
`review-and-fix` = `review` → `fix` with `inputs: {phase: string, task: string}` (both
required), both steps bound `args: {pr: pr_number}` — `pr_number` is §5.4's branch-derived
built-in, so this chain carries no `pr` input and reviews the PR a recorded `implement` run
opened on the branch — the fix step carrying `requires: [review_followups]`, `on_unmet: end`
and `gates: {approve-fix-pr: ask}` and no policy for `approve-followups`;
```

and, for the `prompt-to-fix` clause, make the PR binding explicit:

```text
`prompt-to-fix` = `prompt` → `implement` (`task_prompt_path: task_prompt`) → `review` → `fix`
(both bound `args: {pr: pr_number}`) with the same `requires`/`on_unmet` and
`gates: {approve-followups: approve}` and no policy for `approve-fix-pr`;
```

and extend the enumerated table sentence:

```text
… and asserts, per chain, the ordered `[(step id, type, workflow)]` list, **each step's `args`
mapping**, the `inputs` names/types/required-ness, each step's `requires` with its `on_unmet`,
and each step's `gates` mapping against one enumerated table in that test …
```

`Tests:` — replace "the force-include set and the wheel member" with the enumerated set:

```text
re-baselined `tests/test_packaging.py` (the force-include equality, `RUNTIME_ASSET_DIRS` →
a dirs-plus-root-file pair with `ASSET_PREFIXES` derived from the dirs only, the seeded
property test's `bundled` predicate, and the module/section docstrings that say "three"),
`tests/test_workflow_stages_doc.py` unchanged
```

`Notes:` — one clause to add beside the sizing sentence (everything else stands):

```text
`review-and-fix` has no `pr` input because no built-in reads one: `review_followups` derives
the PR from run state (`pr_number`, §5.4), so the chain needs `phase`/`task` and only reviews a
PR a recorded `implement` run opened on that branch — `--pr` is one of the refused legacy flags
already listed below. The example's `review-and-fix` therefore does not reproduce
`aidw run review-and-fix --pr <n>` on an arbitrary PR; that bound belongs in C7.1c's README
tutorial, stated, not implied.
```

## 6. Proposed amendment text — offer only, applied by nobody

**If §10 answers (A)** — no spec change is needed. `docs/chain-contract.md` §4.1/§5.4/§6 already
state the mechanism, and the entry correction in §5 is the whole change. Record the implementation
as one new row at the end of `design.md` §17 (next free number today is **`Z68`**), in the shape
the neighbours use:

```text
| Z68 | **`chains.example.yaml` ships the three historical compositions as copy-paste config, and no token reads a declared `pr` input** (07-C7.1a; design §§3, 8.6, 17; `docs/chain-contract.md` §§2.2, 3, 4.1, 5.4; `chains.example.yaml`, `pyproject.toml`, `design.md`; `tests/test_chains_example.py`, `tests/test_packaging.py`). …`review-and-fix` declares `phase`/`task` and binds `pr: pr_number` because §5.4 makes `phase` and `task` the only input names a built-in reads and §4.1 says a chain declaring neither cannot use one — the alternative, a `review_followups` that reads a declared `pr`, was rejected as a change to a shipped token table, a new engine branch and a `tests/test_chain_tokens.py` re-baseline for a chain example. Cost: `review-and-fix` reviews only a PR a recorded `implement` run opened on the derived branch. … |
```

**If §10 answers (B)** — the amendment is a token-semantics change, so it needs three texts, not
one:

1. `docs/chain-contract.md` §5.4, replacing the last paragraph's first sentence:

```text
A built-in resolves against the chain's declared `pr` input when it declares one (an `int`,
§4.1), and against the derived task branch otherwise; the branch is
`derive_branch_name(repo.branch_pattern, phase=<input>, task=<input>)` — the same formatter
`prompt` and `implement` use — so `phase`, `task` and `pr` are the input names a built-in reads.
```

2. `docs/chain-contract.md` §4.1, replacing "Two input names are reserved by the built-in token
vocabulary (§5.4): `phase` and `task`" with the three-name sentence.

3. A `Z68` row recording the change, its rejection of the branch-only reading, and the
re-baselined `tests/test_chain_tokens.py` cases.

Do **not** apply either without the owner's answer, and never apply the roadmap entry at all.

## 7. What the prompt must carry

- **Prompt-fixed: `review-and-fix`'s inputs and PR binding** (under answer A): `inputs:
  {phase: string, task: string}` (both required, no defaults), both steps `args: {pr:
  pr_number}`. Do not introduce a `pr` input — no built-in reads it, and the chain would then
  fail its own precondition at exit 4 (§3 P6).
- **Prompt-fixed: `prompt-to-fix`'s review/fix steps bind `args: {pr: pr_number}`.** The
  legacy chain discovered the PR after `implement`; `pr_number` is the config spelling (§5.4:
  "the newest `implement` run's recorded `pr.number` for the branch").
- **Prompt-fixed: `task-to-pr`'s `prompt` step binds `args: {phase: $input.phase, epic:
  $input.epic, task: $input.task}`** — `prompt.run()`'s three required configurable parameters.
  `phase`/`task` are additionally what the `task_prompt` built-in formats.
- **Trap — `load_chains` green is not runnable green.** Nothing validates a workflow's required
  `args` at load; the test must assert each step's `args` mapping, otherwise a chain with
  `args: {}` passes (verified: `issues: []`).
- **Trap — `gates: {approve-fix-pr: ask}` is a deliberate no-op**, identical in effect to
  omitting the key. Keep it (the entry requires it as documentation of the human path); say so
  in the test's comment so a reviewer does not strike it.
- **Trap — `RUNTIME_ASSET_DIRS` is directory-shaped.** `ASSET_PREFIXES` is derived from its
  keys, so a fourth *file* key yields a `chains.example.yaml/` prefix. Split the constant (dirs
  + root file), derive the prefixes from the dirs, and update the seeded property test's
  `bundled` predicate — the entry's Tests row understates this as "the force-include set and the
  wheel member".
- **Trap — five more "three"s in `tests/test_packaging.py`** (module docstring, section banner,
  two test docstrings, property banner) and `pyproject.toml`'s "Only runtime assets are listed"
  comment. The wheel payload contract is being widened from "runtime assets" to "runtime assets
  plus one reference file"; say that in the docstrings and the §3 sentence rather than silently
  adding a fourth key.
- **Trap — the file must be **git-tracked** for the sdist/wheel completeness tests to see it,
  and `BUILD_SCOPE` does not include it, so "a build rewrites nothing" would not notice a
  rewrite. Adding it to `BUILD_SCOPE` is cheap and within the same file.
- **Non-goals:** no engine, CLI, schema, stage, prompt, agent-config or `aidw/` change; no
  `aidw.config.yaml` (C7.2); no README rewrite and no `docs/workflow-stages.md` rewrite
  (C7.1c); no deletion of `aidw/workflows/run.py` or `tests/test_run_workflow.py` (C7.1b);
  `uv.lock` untouched; `docs/chain-contract.md` untouched.
- **Verification seam:** `load_target_config` → `load_chains(..., workflows=WORKFLOWS)` on the
  shipped file (proved working, §3 P10), plus the wheel member from the existing
  `tests/test_packaging.py` `distribution` fixture — do not build a second wheel in the new
  test file.

## 8. What I did not check

- No full suite (`uv run --frozen pytest`) and no gate was recorded: this pass ran only the
  commands a finding needed. Nothing here claims "five gates green" for the eventual change.
- No real `aidw <workflow>` run, no `aidw exec`, no `pi` invocation — only `--dry-run`.
- No `gh` read and no network call; `--no-fetch` was deliberate.
- Hatchling's single-file force-include was proved in a throwaway `/tmp` project, not in this
  repo (proving it here would mean editing `pyproject.toml`, which is the task's change). The
  scratch directory was removed; nothing under the repo was touched beyond this file and its
  directory.
- The property-test landmine (F3) was proved by re-running the pinned seed over the *current*
  tracked file list plus the hypothetical new path; the exact outcome for the real commit cannot
  be observed until the file exists.
- `design.md` §17's remaining drift pins and `tests/test_baseline_verbatim_golden.py` (the D5
  freeze, which needs full history and the `baseline-verbatim` tag) were not run.
- Whether C7.1c's README tutorial will state the `review-and-fix` bound the way §7 asks was not
  checked — C7.1c is a later entry and its text is not this task's.

## Decision

- Date: 2026-12-05T07:44:49Z
- Owner: the repository owner, answering this report's §10 question in the same run
- Question: how does the example's `review-and-fix` obtain the PR its `review_followups`
  precondition is evaluated against, given that no built-in token reads a declared `pr` input?
- Chosen: **A** — declare `inputs: {phase: string, task: string}` and bind both steps
  `args: {pr: pr_number}`; the chain carries no `pr` input and reviews the PR a recorded
  `implement` run opened on the derived branch. No `design.md`, `docs/chain-contract.md` or
  `aidw/` change: §4.1 and §5.4 already state the mechanism, so option A is an entry
  correction, not an amendment.
- Rejected: **B** — amend `docs/chain-contract.md` §5.4/§4.1 (and `aidw/discovery.py`) so
  `review_followups`/`pr_number` read a declared `pr` input when the chain declares one. It
  would keep `aidw run review-and-fix --pr <n>` parity on an arbitrary PR, but it changes a
  shipped, tested token table, needs a new §17 row and a `tests/test_chain_tokens.py`
  re-baseline, and takes the task past its own "one deliverable class / exactly one test
  re-baseline" sizing claim (`prompts/task-prompt.md:56-59`) — which is what C8.2's split of
  this epic existed to avoid. Cost accepted with A: the example's `review-and-fix` is not a
  standalone reviewer of an arbitrary PR; that bound is stated in the entry and assigned to
  C7.1c's README tutorial.

### Texts applied in this change

Files: `docs/tasks/07 - Configurable chains.md` (lines 234, 236, 237) and this report. The
`Done when:` table now reads (unchanged parts elided):

```text
… asserts, per chain, the ordered `[(step id, type, workflow)]` list, each step's `args`
mapping, the `inputs` names/types/required-ness, each step's `requires` with its `on_unmet`,
and each step's `gates` mapping against one enumerated table in that test …
`task-to-pr` = `prompt` (`args: {phase: $input.phase, epic: $input.epic, task:
$input.task}`) → `implement` with `args: {task_prompt_path: task_prompt}`; `review-and-fix` =
`review` → `fix`, the chain declaring `inputs: {phase: string, task: string}` (both required)
and both steps bound `args: {pr: pr_number}` — `pr_number` is §5.4's branch-derived built-in,
so the chain carries no `pr` input and reviews the PR a recorded `implement` run opened on the
branch — with the fix step carrying `requires: [review_followups]`, `on_unmet: end` and
`gates: {approve-fix-pr: ask}` and no policy for `approve-followups`; `prompt-to-fix` =
`prompt` (`args: {phase: $input.phase, epic: $input.epic, task: $input.task}`) → `implement`
(`task_prompt_path: task_prompt`) → `review` → `fix` (both bound `args: {pr: pr_number}`) with
the same `requires`/`on_unmet` and `gates: {approve-followups: approve}` and no policy for
`approve-fix-pr`; …
```

The `Tests:` row's re-baseline is enumerated (force-include equality, `RUNTIME_ASSET_DIRS`
split into dirs plus the root file with `ASSET_PREFIXES` derived from the dirs only, the seeded
property test's `bundled` predicate, `BUILD_SCOPE`, and the docstrings that say "three"), and
`Notes:` gains the paragraph stating why `review-and-fix` has no `pr` input and what bound the
example therefore accepts.

Verification of the applied text: `uv run aidw tasks --validate` → no output (exit 0); the
parser guard → `202 tasks, none collapsed`; `uv run --frozen pytest tests/test_roadmap.py
tests/test_roadmap_validate.py tests/test_roadmap_format.py -q` → 62 passed.

### What this decision does not license

The checkbox (`- [ ]` → `- [x]`) is `I7`'s byte-exclusive job (Z13) and stays unticked. No
`design.md` row, `docs/chain-contract.md` paragraph, `aidw/` change, `chains.example.yaml` or
`tests/test_chains_example.py` is created here — those are C7.1a's implementation. The D5
freeze (`tests/test_baseline_verbatim_golden.py`) was not run.
