# Phase 04: Enhancements

Forward-looking, self-contained improvements to `aidt` that are neither extraction (phase 00)
nor recovery work (phases 01–03). Nothing here is a v1 acceptance requirement; each task is a
deliberate improvement, authorable through the toolkit itself. Append new epics to this file
rather than renumbering a released task.

```bash
uv run aidw tasks --phase 04
uv run aidw prompt 04 X1 X1.1     # then implement, test, review, PR
```

Parser guard (run after any edit to this file — a missing period after the task id silently
collapses every id and breaks `aidw prompt`):

```bash
uv run python -c 'import pathlib; from aidw.roadmap import load_tasks; t=load_tasks(pathlib.Path("docs/tasks"), "[0-9]* - *.md"); assert t, "no tasks parsed"; bad=[x.task for x in t if "." not in x.task]; assert not bad, f"MISPARSE: {bad}"; print(f"{len(t)} tasks, none collapsed")'
```

## Epic X1: Narrative implementation summaries

The `record` stage (`I5`) writes a mechanical `build-results.md`: a files-changed table, gate
rows and non-goals. That is the audit artifact, but it is not something a human reads to
understand *why* a change was made or what it actually did. Epic X1 adds `recorder`-owned
stages immediately after `I5` that turn the recorded evidence into fixed, human-facing shapes:
a narrative summary (`X1.1`) and a runbook for exercising the change by hand (`X1.2`). Neither
re-runs anything `I5` recorded.

- [x] **X1.1. Summarise each task's build results in a human-readable summary document**
  Add a `summarize-implementation-results` stage (new retained id `I8`) to the `implement`
  chain, immediately after `record-implementation-results` (`I5`) and before the roadmap tick
  (`I7`) / `pr` (`I6`). It is owned by the `recorder` agent, reads the just-written
  `<implementation_results_dir>/<branch>/build-results.md` plus the task prompt, and writes
  `<implementation_results_dir>/<branch>/summary.md` in a fixed narrative structure — the
  problem it was solving, the core idea, what was built piece by piece, what it deliberately
  did not do, and verification (honest about failures and unverified gates). It re-runs no
  gates and records nothing it did not read from the build results. This reverses docs/specs/01-overview.md §1.3's
  "optional summary prompts … not as a workflow stage" non-goal, scoped to exactly this one
  summary; the reversal is recorded as decision `Z3`.
  - Deliverable: `prompts/summarize-implementation-results.md`; the `I8` stage in
    `aidw/stage_registry.py` (core — `STAGE_IDS` gains `I8`, `REPO_OPTIONAL_IDS` stays
    `{I3, I4}`); a new `agents/recorder/AGENTS.md` section; `REQUIRED_PROMPTS` in
    `aidw/inventory.py`; the docs/specs/ updates (§1.3, §2, §5.4, §8.2, §17 row `Z3`); and the
    tests below.
  - Done when: `uv run --frozen pytest`, `uv run aidw doctor`, `uv run aidw agents validate
    --strict` and `uv run aidw prompts check` are green; `aidw implement <prompt> --dry-run`
    plans `I8 summarize-implementation-results` between `I5` and `I7` on the `recorder` agent;
    the summary prompt names the branch's summary document under `implementation_results_dir`
    as its only
    owned artifact and never instructs re-running a gate.
- [x] **X1.2. Write a human-run integration test guide beside the build results**
  Add a `write-integration-test-guide` stage (new retained id `I9`) to the `implement` chain,
  immediately after `summarize-implementation-results` (`I8`) and before the roadmap tick
  (`I7`) / `pr` (`I6`). It is owned by the `recorder` agent (no new agent id), reads the
  just-written `<implementation_results_dir>/<branch>/build-results.md`, the task prompt and
  the branch's changed files, and writes
  `<implementation_results_dir>/<branch>/integration-test-guide.md`: a step-by-step procedure a
  human follows to integration-test the change by hand, covering the surfaces the change
  actually touches — existing repo tooling, custom CLI/TUI commands, browser UI flows, and
  external actions such as AWS commands. Each scenario carries its prerequisites, the exact
  command(s) or steps, the expected observable result, how to tell pass from fail, and any
  cost/permission/destructive warning; the guide also carries a teardown section and an honest
  "could not be exercised in this environment" section. Every scenario must be traceable to the
  changed files, the build results or the task prompt — no invented flags, subcommands, routes
  or endpoints, and a command it cannot confirm against the tree is reported as unconfirmed
  rather than guessed. It is an **instruction** document, never an execution: the stage runs no
  integration test, no gate, and no command that touches a cloud account, browser or deployed
  stack, so docs/specs/01-overview.md §1.3's "deployed integration tests" non-goal still holds — AIDT writes the
  recipe, a human runs it. The stage is core and unconditional (like `I8`): no new `when=`
  token. The prompt file is `prompts/write-integration-test-guide.md` — deliberately *not*
  `integration-tests.md`, which is a product prompt MF owns
  (`docs/migration/prompt-classification.md`) and would be shadowed by a target repo's own file
  of that name (D14), silently swapping this stage's prompt. The guide's section order and
  per-scenario fields live in the prompt, with no new `paths.*` key and no template. The
  decision is recorded as `Z6`.
  - Deliverable: `prompts/write-integration-test-guide.md`; the `I9` stage in
    `aidw/stage_registry.py` (core — `STAGE_IDS` gains `I9`, `REPO_OPTIONAL_IDS` stays
    `{I3, I4}`, `_IMPLEMENT.stages` gains `I9` between `I8` and `I7`, never in a
    `parallel_group`); a fourth `## Stage` section in `agents/recorder/AGENTS.md`;
    `REQUIRED_PROMPTS` in `aidw/inventory.py`; the `aidw/workflows/implement.py` chain
    documentation; docs/specs/ (§1.3, §2, §5.4, §8.2, §12.2, §17 row `Z6`); the drift-checked
    tables in `docs/specs/workflow-stages.md`; the `aidw implement` block in `README.md`;
    `docs/migration/prompt-classification.md` (class (iv), 16 → 17); the fixture's declared
    implement list; and the tests below.
  - Done when: `uv run --frozen pytest`, `uv run aidw doctor`, `uv run aidw agents validate
    --strict` and `uv run aidw prompts check` are green; `aidw implement
    docs/task-prompts/04-X1.2-prompt.md --dry-run` plans `I9 write-integration-test-guide` on
    the `recorder` agent between `I8` and `I7` and ends `dry-run complete; Pi not invoked`;
    the prompt names the branch's integration-test guide under `implementation_results_dir` as its
    only owned artifact, requires the per-scenario fields and the two closing sections above,
    and forbids executing any test, gate, cloud call or browser flow (allowing only read-only
    `git` and file inspection); and no new agent id, `paths.*` key, template or
    `parallel_groups` member exists, while docs/specs/01-overview.md §1.3 still forbids *running* deployed
    integration tests and now names `I9` as writing the guide and running nothing.
  - Tests: `tests/test_integration_guide_prompt.py` (new); re-baselined
    `tests/test_stage_registry.py` (including its unknown-id probe, which currently uses `I9`),
    `tests/test_plan_stages.py`, `tests/test_implement_workflow.py`, `tests/test_inventory.py`,
    `tests/test_prompt_classification.py`, `tests/test_design_doc.py` and
    `tests/test_workflow_stages_doc.py`.

## Epic X2: Delta-review verdict parsing

A later review round must give a per-finding `resolved` / `not resolved` /
`newly contradicted` verdict on the previous round's findings (H2's delta brief), and M2
fails closed when an `Approve` still carries `must-fix`/`should-fix` findings. Z8 joined
those two rules by teaching `findings.parse_review_findings` to read the verdict from **one
specific label**. That fix assumed the label; it never ensured the reviewer writes it. X2
makes the accepted label and the asked-for label one stated contract, and makes a review
whose verdict lines did not parse say so instead of stopping a run in silence.

- [x] **X2.1. Make the delta verdict label one stated contract, and name it when a review's verdicts do not parse**
  Observed on a live `aidw prompt 04 B B2.1` run in another repo
  (`20261128T110942Z-04-B2.1-prompt`, 2026-11-28): `task-prompt` succeeded,
  `task-review-1` raised two `should-fix` findings, both per-finding fix stages plus the
  reconcile stage ran, and `task-review-2` restated both findings as resolved, reported
  `No new findings` and returned `Verdict: Approve` — then the run stopped `BLOCKED` with
  `approve-task-prompt denied; run BLOCKED: verdict=Approve; revisions=1;
  max_revisions=3; rounds=2; findings=2/2; fixes=2/0` and
  `[ERROR] task review approved but reported 2 blocking finding(s); failing closed.` The
  state summary is byte-identical to the one Z8 records. Same stop, different hole.
  Four links, each defensible alone. (1) `stage_registry.DELTA_BRIEF_INSTRUCTION` asks for
  "a per-finding resolution verdict of exactly `resolved`, `not resolved`, or `newly
  contradicted`" — it names the three **values** and never the **label**. (2)
  `findings._LABELS` recognises exactly one spelling, `verdict on this finding`, matched on
  the whole lowercased label. (3) The reviewer wrote `Resolution verdict: resolved` — the
  natural reading of the sentence it was given — so the line was not a label at all, it was
  appended to the preceding field's text, and `ParsedFinding.resolution` stayed `""`. (4)
  Z8's prompt-fixed decision (b) makes an unrecognised verdict *deliberately* not a
  `problems` entry, and `partition_findings` keeps an unrecognised verdict blocking, so M2
  fired — and its message reports priority counts only (`2 findings (2 should-fix)`), so
  nothing in the operator's output says the verdict lines were never read. The reviewer and
  the state machine agreed on every fact except the one that decides, and the run cost ~11
  minutes and ~$0.53 to rediscover that Z8's residue is a label nobody re-reads.
  - Prompt-fixed decisions. (a) The recognised set becomes a **closed alias list** on
    `_LABELS`: `verdict on this finding` (canonical, unchanged), `resolution verdict`,
    `finding verdict`. Bare `verdict` is **not** an alias, and neither is bare
    `resolution`: `resolution` is a plausible prose or section label and would match lines
    that are not verdicts, and `verdict` is not a per-finding label at all — it is the
    whole-review **declaration** line (`Verdict: Approve` / `Verdict: Request changes` /
    `Verdict: Blocked`, M3, docs/specs/09-risks-and-acceptance.md §18) that `aidw.verdict.parse_verdict` reads from the
    **same** `review_text` `parse_review_findings` is given (`aidw/workflows/prompt.py`
    parses the verdict and the findings from one string). `_collect_blocks` opens a new
    block only on `Priority:` and keeps `current` on the last finding across the blank
    lines and the `## New findings` / `## Verdict` headings, so an alias for bare `verdict`
    writes the declaration's value into that block's `resolution`;
    `normalise_resolution("Approve …")` returns `""`, clobbering an already-parsed
    `resolved` back to blocking and firing M2 — precisely the stop this task exists to
    remove. Reproduced against this tree: with `verdict` added to `_LABELS`,
    `RESOLVED_ROUND` (`tests/test_findings.py`), whose last line is `Verdict: Approve —
    prior findings resolved, no new defects.`, parses its second finding as `""` and
    `partition_findings` returns one blocking finding. Recorded because a bare-`verdict`
    alias reads as harmless leniency and would otherwise be re-added, and because the
    alternative repair — teaching `_collect_blocks` to stop absorbing the declaration
    line — changes round-1 and round-2 parsing far beyond this task and is deliberately
    not taken. (b) Z8's decisions
    are preserved exactly: only `resolved` clears a finding, `not resolved` /
    `newly contradicted` / absent / unrecognised-by-this-list all stay blocking, an
    unrecognised value is still **not** a `problems` entry, round 1 is byte-identical, and a
    `spec-gap` is still never cleared by a resolution verdict. (c) The brief and the review
    prompt state the literal line, so the contract has one home on each side:
    `DELTA_BRIEF_INSTRUCTION` gains the sentence "State it on its own line as `Verdict on
    this finding: <resolved|not resolved|newly contradicted>` — AIDT reads that line
    mechanically, and the label must be exactly `Verdict on this finding`", and
    `prompts/task-review.md`'s "Keep the labels plain" paragraph names `Verdict on this
    finding:` as the fourth plain label **on any round after the first** (it must not appear
    as a round-1 requirement, where no previous finding exists). (d) The M2 stop becomes
    diagnosable without changing what it decides: both messages (the `logger.error` and the
    stderr line) report how many of the blocking findings carry no parsed resolution —
    e.g. `2 blocking finding(s) (2 should-fix); 2 carry no recognised Verdict on this
    finding: line, so their verdicts were never read` — because that distinction is the
    whole difference between "the reviewer contradicted itself" (settle it by reading the
    findings) and "the reviewer agreed and the parser did not" (settle it by continuing the
    loop). The recorded review outcome carries the same count, so `run.log` and
    `state.json` answer the question after the run. (e) `_finding_text_block` already
    re-emits the verdict under the canonical label; that re-emission is what a shrunk brief
    shows the reviewer, so it stays the canonical spelling and gains a test.
  - Deliverable: `aidw/findings.py` (the alias set on `_LABELS`; a pure helper — e.g.
    `unparsed_resolution_count(findings)` and its clause in `findings_summary` or beside it —
    and the docstrings that record the contract, including the Z23 reference);
    `aidw/stage_registry.py` (`DELTA_BRIEF_INSTRUCTION`'s literal sentence);
    `prompts/task-review.md` (the "Keep the labels plain" paragraph);
    `aidw/workflows/prompt.py` (the two M2 messages and the recorded review outcome);
    `docs/specs/` (§8.1's delta/verdict contract and §17 row `Z23`); and the tests below.
  - Done when: `uv run --frozen pytest`, `uv run aidw doctor`, `uv run aidw prompts check`
    and `uv run aidw agents validate --strict` are green; a new workflow-level test
    reproduces the reported review — two previous findings restated under `Resolution
    verdict: resolved` plus `Verdict: Approve` — and the loop **continues** instead of
    taking the M2 stop, while the same review with `not resolved`, `newly contradicted`, no
    verdict line, and an unrecognised **value** all still stop; the rendered delta brief
    contains the literal `Verdict on this finding:` label; the M2 message asserts the
    unparsed-resolution count for exactly that case; and no stage id, `when=` token,
    `paths.*` key, state-schema field, prompt-classification class or new agent id exists —
    `REQUIRED_PROMPTS`, `STAGE_IDS` and the plan output are byte-identical.
  - Tests: `tests/test_findings.py` (extend the delta section around `RESOLVED_ROUND`: an
    alias table driven over all three accepted spellings, each clearing its finding; a pin
    that the whole-review declaration line is not a per-finding verdict — `RESOLVED_ROUND`
    ends `Verdict: Approve — …` and both of its findings must still parse `resolved`, which
    is the regression for (a); a pin that an unrecognised label still blocks **and** adds no
    `problems` entry; the
    `Where`-field separation for each alias; the new count helper, including its behaviour
    with an empty list and with `could-fix` findings);
    `tests/test_prompt_workflow.py` (beside `test_approve_with_blocking_findings_fails_closed`
    at :1201 and its two siblings, the regression above plus the message assertion);
    `tests/test_stage_registry.py` (the brief names the label, and the instruction is
    otherwise unchanged); `tests/test_design_doc.py` (the Z23 row exists and names its
    files).

## Epic X3: Stage reachability and CLI ergonomics

Two findings from a single task run on 2026-11-30 (`mythical-forge` task `04-B4.1`): the implement
chain could not reach the stage that owns the documents its own Done-when required, and five
`aidw` invocations in that session were rejected or silently misdirected for help-text reasons.
Neither is a correctness bug in a stage; both make a correct run unreachable, which is how three
consecutive runs blocked on the same verdict.

- [x] **X3.1. A path-scoped stage must be reachable by the change set that needs it**
  `I4 update-architecture` carries `when=WHEN_PATHS_CHANGED` with the registry default
  `when_paths=("docs/architecture",)` (`aidw/stage_registry.py:660-678`). The stage's own write
  target is inside that prefix, so the trigger can only fire when the documents have *already*
  moved — for a change set that requires them to be regenerated (a new Lambda, a new table, a new
  route), it self-skips. `--from update-architecture` does not rescue it either:
  `withhold_stage` → `paths_changed_reason` is evaluated independently of the `--from` index
  (`aidw/workflows/implement.py:1346-1385`), so an explicit operator instruction is discarded.
  Reproducer: `mythical-forge` `04-B4.1`, runs `20261130T023429Z-04-B4.1-implement` and
  `20261130T030724Z-04-B4.1-arch-fix-implement` — `I4` recorded
  `skipped — no changed path matches the declared when_paths (docs/architecture)`, then `I2 test`
  failed the in-scope criterion `docs:verify` and `I6 pr` was withheld, twice. The implementer had
  explicitly deferred the regeneration to `/update-architecture` ("owned by other prompts"), so
  both sides believed the other owned it and no stage could make the gate green.
  - Deliverable: `aidw/verification.py` / `aidw/workflows/implement.py` (`withhold_stage`): an
    explicit `--from <stage>` **wins** over that stage's own `when=` token — the operator asking
    for a stage is evidence the path heuristic cannot have; `aidw/stage_registry.py` (a comment on
    the `I4` trigger stating what it can and cannot fire on); `aidw/doctor.py` (a new WARN when a
    stage's effective `when_paths` set is *inside* its own write-target list — the general
    self-defeating shape, which also catches a repo that declares `when_paths: ["docs/architecture"]`
    for `I4` itself); `docs/specs/` (§8.2's path-gate rule, §17's row for it); and the tests below.
  - Done when: `uv run --frozen pytest`, `uv run aidw doctor`, `uv run aidw prompts check` and
    `uv run aidw agents validate --strict` are green; `aidw implement <prompt> --resume --from
    update-architecture` runs `I4` on a change set that does not touch `docs/architecture`;
    `aidw doctor` WARNs on a stage whose `when_paths` set lies inside its write targets and stays
    silent for the toolkit default; and the `04-B4.1` shape is a regression test, not a memory.
  - Tests: `tests/test_verification.py` (an explicit `--from` index beats `paths_changed_reason`
    for the same stage, and every *other* path-scoped stage still withholds); a
    `tests/test_implement_workflow.py` case replaying the blocked run's stage list (I4 skipped, I2
    verdict `Fail` on a docs criterion) and asserting the `--from` form reaches I4 and records it
    as `succeeded`; `tests/test_doctor.py` (the new WARN, plus the two silent cases);
    `tests/test_design_doc.py` (§8.2 names the override).

- [x] **X3.2. `--help` must not admit the argument shapes that are rejected**
  Five invocations in one session were wrong for reasons the help text could have prevented, and
  one silently adopted a run the operator did not mean:
  1. `aidw exec --repo <dir> …` → rejected. `--repo` is a **global** option; no subcommand's
     `--help` lists global options, so the only way to learn this is to fail.
  2. `aidw implement 04 B B4.1` → `Got unexpected extra argument(s) (B B4.1)`. `implement` takes
     the task **prompt path** while `prompt` and `run` take `{phase} {epic} {task}` — and
     `implement` already derives phase/task from that filename internally, so the id form is
     nearly free to accept.
  3. `aidw prompt 04 B B4.1 --from-prompt docs/task-prompts/04-B4.1-prompt.md` (run from the base
     branch) → `no such file`. The supplied path resolves against the **control root**, not the
     worktree it is copied into, though the worktree is what the flag is for.
  4. `aidw exec --dry-run` → `stage: update-architecture [succeeded]` for a stage that was never
     run. Actively misleading in a flag whose job is to show what would happen.
  5. `aidw runs resume` → adopts the **most recently created run for the branch**, including one a
     solo `exec` created, so a nine-stage `implement` run was silently superseded by a one-stage
     run and the original blocked run orphaned. Run ids are `<ts>-<label>-<workflow>`; nothing
     says so.
  - Deliverable: `aidw/cli.py` (or the per-command modules): a global-options footnote appended
    to every subcommand's help, an unknown-option hint naming the global form (1), `implement`
    accepting either a prompt path or `{phase} {epic} {task}` — or failing with the derived path
    in the message (2), `_resolve_prompt_argument`-style worktree-first resolution for
    `--from-prompt` (3), a `[planned]` status in `exec --dry-run` (4), and a `--resume` line
    naming the run it adopted and the selection rule, plus the run-id grammar in `aidw runs --help`
    (5); `docs/specs/` (§13's `--from-prompt` contract, the CLI section that describes run ids and
    resume selection).
  - Done when: each of the five commands above either works or fails with a message that names the
    correct form; every `aidw <cmd> --help` output contains a "Global options" block; `aidw exec
    --dry-run` prints no `[succeeded]`; `uv run --frozen pytest`, `uv run aidw doctor` and
    `uv run aidw prompts check` are green.
  - Tests: `tests/test_cli.py` (the five reproucers as literal argv lists, asserting the hint text
    rather than a bare exit code; `--repo` before and after the subcommand; the phase/epic/task
    form of `implement`); `tests/test_stage_registry.py` or `tests/test_prompts.py` (the dry-run
    status label); a `tests/test_runs.py` case asserting `--resume` reports its selection when two
    runs exist for one branch and prefers the same workflow.

## Epic X4: One artefact directory per task

The task prompt is the only artefact of a task run that does not live in that task's own
implementation-results directory. `aidw prompt` writes `docs/task-prompts/<phase>-<task>-prompt.md`
while `preflight-report.md`, `build-results.md`, `summary.md` and `integration-test-guide.md`
all sit in `<implementation_results_dir>/<branch>/`. The split costs a `paths.*` key
(`task_prompts_dir`), a directory every repo must create and every gate must ignore, a second
reader in every stage that needs the prompt, and a chain built-in that guesses the directory
instead of deriving it. Epic X2 collapses the run's whole documentary output into one folder.

- [x] **X4.1. Derive the task prompt's path from `implementation_results_dir` and delete `task_prompts_dir`**
  Move the authored prompt to `<implementation_results_dir>/<branch>/<branch>-prompt.md` — the
  same directory as the preflight report and the record stage's artefacts, keyed on the same
  `<branch>` the branch pattern derives — and delete the `paths.task_prompts_dir` config key.
  The location is derived, never configured: `aidw/workflows/prompt.py` gains one pure
  helper that turns the resolved config plus the branch into the repo-relative prompt path,
  and every reader uses it — the author's `default_rel`, the `--from-prompt` copy
  destination, the blocked-run leftover report, `aidw implement`'s `{phase} {epic} {task}` id
  form, and the chain's `task_prompt` built-in. Because the directory is per-run and derived,
  nothing in the shared ladder creates it: a repo with `require_preflight: false` has no
  `preflight-report.md` directory either, so the `prompt` workflow creates it in the task
  worktree before the author stage and refuses (exit 4, naming the path) when it cannot. The
  directory removal also drops `task_prompts_dir` from the gate-scope ignore list
  (`TICK_EVIDENCE_IGNORE_PATHS` shrinks to three fields: the prompt now rides
  `implementation_results_dir`, which every gate already ignores). The chain built-in needs
  the resolved `implementation_results_dir`, which the chain engine does not have today: it
  rides on `ChainContext`, built by `run_chain` from the value the CLI resolves once per run.
  The decision is recorded as `Z83`.
  - Deliverable: `aidw/workflows/prompt.py` (the derived-path helper, its four callers, the
    new create-the-directory phase, the module docstring); `aidw/discovery.py`
    (`find_task_prompt`/`task_prompt` take the results directory, exit 4 names the derived
    path); `aidw/workflows/chain.py` (`ChainContext.implementation_results_dir`, the
    `task_prompt` resolver); `aidw/cli.py` (`run_chain` resolves the config once;
    `task_prompt_argument` takes the resolved config for the id form; help text);
    `aidw/target_config.py` (`PATH_FIELDS`, `PathsConfig`, `TOOLKIT_DEFAULTS`, `READ_PATHS` lose
    `task_prompts_dir`); `aidw/workflows/implement.py` (`TICK_EVIDENCE_IGNORE_PATHS`); the
    prompts and agent guidance that name `paths.task_prompts_dir` or the four-flag `--ignore`
    scope; `docs/specs/` (§3.4, §6.1, §8.1, §8.2, §8.6, §12.1, §17 row `Z83`,
    `target-repo-config.md`, `aidw-config.schema.json`, `chain-contract.md` §5.4,
    `workflow-stages.md`); `docs/faq/`; this repo's own 134 prompts (`git mv` into their
    task directories); and the tests below.
  - Done when: `uv run --frozen pytest`, `uv run aidw doctor`, `uv run aidw agents validate
    --strict` and `uv run aidw prompts check` are green; `aidw implement 04 X2 X2.1 --dry-run`
    resolves the id form to `docs/implementation-results/04-X4.1/04-X4.1-prompt.md`; a repo
    whose config still declares `task_prompts_dir:` is refused (exit 2, unknown key) rather
    than silently ignored; `aidw config show` lists no `paths.task_prompts_dir` leaf; and the
    chain `task_to_pr`-style composition resolves `task_prompt` to the prompt inside
    `<implementation_results_dir>/<branch>/` in the task worktree.
  - Tests: `tests/test_target_config.py` (`PATH_FIELDS`, `READ_PATHS`,
    `DEFAULTED_READ_PATHS`, `MISSING_READ_PATH_VALUES`, `_make_read_paths_exist`),
    `tests/test_target_repo_config_doc.py`, `tests/test_workflow_stages_doc.py`,
    `tests/test_prompt_neutrality.py`, `tests/test_agent_guidance_neutrality.py`,
    `tests/test_cli.py` (the id-form property and the chain run's config refusal),
    `tests/test_doctor.py`, `tests/test_design_doc.py`, `tests/test_chain_tokens.py` (the
    `task_prompt` built-in inside the task directory, and its absence), `tests/test_chain_*.py`
    (`ChainContext` construction), `tests/test_discovery.py` if present, the
    `test_prompt_workflow_*` family and both harnesses (the prompt's fixture path and the
    created directory).
  - Notes: the prompt's filename stays `<phase>-<task>-prompt.md`, so
    `implement.parse_task_id`'s filename parse is untouched — only its directory moves. The
    prompt lands inside an already-ignored write-target, so no gate re-runs for a prompt-only
    edit and `I7`'s evidence is unchanged; `verification.normalise_ignore` dedupes the
    repeated path exactly as before. Removing the key is fail-closed on purpose: a config
    that still declares it is refused as an unknown key, never silently ignored.

## Epic X5: Review follow-up backlog integrity

The review-follow-up backlog is the contract between a review, the issues it publishes and the
`fix` loop that consumes them. Two states it can reach today silently stop describing the PR,
both discovered while delivering 10-OB2.1 (PR #276): a re-review's finding can be absorbed by a
closed child, and a rejected fix iteration can strand its child behind a marker nothing can
clear. Neither is loud — both runs exit 0 and print `succeeded`.

- [x] **X5.1. A re-review's finding must become its own child issue, never be absorbed by a closed one**
  `docs/specs/workflow-stages.md` says `F4` publishes the re-review's findings "as new child
  issues". On PR #276 it did not: `publish_review_followups.py` matched both new findings onto
  the *previous* review's children #278/#279 — already `CLOSED` — reported
  `preserved closed`, left their old titles and priorities in place and created nothing, so
  `aidw fix` again had no selectable child while two `Must fix` findings existed only in the
  parent's table and the PR summary comment. Three mechanisms collide: the child marker is
  keyed on `(pr_url, finding_id)` alone (`gh.child_marker`), every review restarts its ids at
  `F1`, and `reconcile_child` answers a `CLOSED` match with `preserved-closed` and writes
  nothing — while the parent table is keyed on the bare finding id (`update_parent_table`
  requires exactly one `| F1 |` row), so two reviews' findings cannot be represented there
  either. Required behaviour: a finding's identity includes the review that produced it, so
  publishing a later review's finding never edits — or is hidden by — an earlier finding's
  closed issue, and the parent table and PR summary can carry one row per finding per review.
  Settled in this task's preflight (`docs/implementation-results/04-X5.1/preflight-report.md`,
  verdict READY) and recorded as `docs/specs/08-decisions.md` §17 Z98: **the manifest gains a
  review identity and each published finding id is scoped by it** (`<run id>:iter<N>:F{n}` for a
  `fix` re-review, `<run id>:F{n}` for a single `review`). The manifest shape itself is fixed
  as well (`§17 Z99`): a required top-level `reviewId` sibling of `findings` carries that
  identity, each finding's `id` stays the bare `F{n}`, and the publisher composes
  `<reviewId>:<id>` once when it renders the marker, prints its child line and keys
  `child_issues`. The marker templates stay byte-identical — only the value rendered into
  `finding={finding_id}` changes — so no marker migration is owed. The markers already on open PRs (#263, #252, #254) get the **legacy read
  path**: a scoped-id miss reconciles the *open* bare-`F{n}` child instead of duplicating it,
  while a **closed** bare-`F{n}` child never matches. `docs/specs/04-workflows.md` §8.4 states
  the rule once; the parent table and the PR summary are rebuilt from the parent's native
  children, so they carry one row per finding per review.
  - Deliverable: `prompts/scripts/review-followup/publish_review_followups.py`
    (`reconcile_child`, the scoped and legacy matching passes, the child-derived parent table
    and summary, the `preserved-closed` record), `prompts/scripts/review-followup/gh.py` and
    `constants.py` (the value rendered into `finding={finding_id}`), `logic.py`
    (`Finding`/`parse_manifest` reading the required `reviewId`),
    `aidw/findings.py` (`to_manifest` writes `reviewId`), `aidw/workflows/review.py`
    and `aidw/workflows/fix.py` (its callers), `aidw/github.py` (`parse_publish_output` keys
    `child_issues` on the scoped id), the prompts that document the manifest keys,
    `docs/specs/04-workflows.md` §§8.3, 8.4, `docs/specs/workflow-stages.md` (`R1`, `F4`), the
    implementation's own new row in `docs/specs/08-decisions.md` §17 (Z98/Z99 settle the
    answers), and the tests below; **must stay byte-identical** because the mechanism changes
    the substituted value and never the grammar: `docs/specs/03-gates-and-prompts.md` §7.2 and
    `docs/specs/target-repo-config.md` (the `github:` marker inventory).
  - Done when: publishing a second review of one PR whose earlier `F1` child is closed
    produces a distinct, selectable child, and a scoped-id miss still reconciles the open
    legacy bare-`F{n}` child instead of duplicating it; the parent table and the PR summary
    show both reviews' findings exactly once; the marker templates and the
    `AIDW_REVIEW_FOLLOWUP_CONFIG` handoff remain one contract, so
    `tests/test_target_repo_config_doc.py` and the script's config tests are green;
    `uv run aidw agents validate --strict` and `uv run aidw prompts check` are green; and
    `uv run --frozen pytest` is green.
  - Tests: `prompts/scripts/review-followup/tests/test_matching_semantics.py`,
    `test_publish_logic.py`, `test_github_config.py`, `test_close.py`, plus the
    `tests/test_review_workflow*.py` family, the `tests/test_fix_workflow_*.py` family (the
    incident's F3→F4 re-review was a `fix` iteration, so the loop's own case is required),
    `tests/test_findings.py` (the manifest's review identity), `tests/test_github.py`
    (`child_issues` keyed by the scoped id) and `tests/test_target_repo_config_doc.py`.
  - Notes: the marker bodies are config-driven and documented in two places
    (`docs/specs/target-repo-config.md`), so a grammar change would move the drift test, the
    resolved-config handoff, the `baseline-verbatim` golden and the out-of-scope marker
    migration with it — which is why the settled mechanism keeps all four untouched. Rejected
    in advance: matching on the finding *title* — the re-review's titles legitimately differ
    for the same code, which is what made the absorption invisible on PR #276 — and reopening
    the closed child, which would reverse the "preserve decided children" contract the
    publisher's prompt states.

- [x] **X5.2. A rejected fix iteration must not strand its child in `Status: in progress`**
  Iteration 1 of run `20261208T105852Z-pr-276-fix` fixed #278 and iteration 2 fixed #279; both
  re-reviews returned `Request changes`, so the loop recorded no `closed_issues` entry, closed
  neither child, and both kept the exact `Status: in progress` comment `start` posts. That is
  the loop's fail-closed design (Z20). What Z20 did not anticipate is the *next* run:
  `logic.availability` refuses a child carrying the marker, and `resolve_target`'s in-flight
  exception is scoped to the run that started the child — so a fresh `aidw fix --pr 276`
  exited 0 with `iterations: 0`, `latest_verdict: null` and both post-loop stages skipped
  ("no re-review verdict is recorded (the first `select` already found no available
  follow-up)"). The only recovery was for a human to delete the two comments by hand. Z20
  names `start --issue` as the recovery, so this task must either make that reachable from a
  new run or amend Z20 with the mechanism that replaces it — and it must not introduce the
  auto-close/auto-reopen Z20 rules out.
  Settled in this task's preflight (`docs/implementation-results/04-X5.2/preflight-report.md`,
  verdict READY) and recorded as `docs/specs/08-decisions.md` §17 Z102, which amends Z20's "the
  existing resume path (`start --issue`) is the recovery": the recovery is a new
  `review_followup.py unstart --pr <n> --issue <m>` subcommand that deletes that one child's
  exact `Status: in progress` comment and prints the child and the comment it cleared. The
  **operator** runs it after the run, never the loop: clearing a marker mid-loop would
  re-expose the just-rejected child to the *same* run's next `select` in native order — turning
  a rejected round into a re-fix loop until `--max-iterations` — and would break the invariant
  that `Status: in progress` is what keeps a child out of the next `select`. The command is
  `--issue`-scoped like every other subcommand, is an idempotent no-op that says so on a child
  with no marker, and has no `--all` form. Rejected: run-scoped identity in the marker and a
  label replacing the marker, because both move the frozen §7.2 contract (the three comment
  bodies and the six labels) and owe the out-of-scope marker migration; and "unavailable only
  for *this* record's in-flight child", which is not executable as worded — the marker carries
  no run identity and `select` runs in a subprocess with no run state, so its coherent forms
  either collapse into run-scoped identity or drop the same-run skip §8.4's loop depends on.
  The comment-body and label literals stay byte-identical, and nothing is auto-closed or
  auto-reopened.
  - Deliverable: `prompts/scripts/review-followup/review_followup.py` (the `unstart`
    subcommand), `prompts/scripts/review-followup/logic.py`,
    `prompts/scripts/review-followup/gh.py` (the comment delete `unstart` needs — it has no
    delete call today), `prompts/scripts/review-followup/README.md`,
    `aidw/workflows/fix.py` (the stop/close paths that must stay ordered; the loop gains no
    clearing call site), `docs/specs/04-workflows.md` §8.4, `docs/specs/workflow-stages.md`
    (`F1`), a §17 row that amends Z20, and the tests below.
  - Done when: a run that leaves a child in progress after a `Request changes` re-review can
    be followed by one documented `review_followup.py unstart --pr <n> --issue <m>` that
    deletes that child's exact `Status: in progress` comment and names the child and the
    cleared comment in its output, is an idempotent no-op that says so on a child with no
    marker, and leaves the next `aidw fix --pr <n>` selecting that child again without an
    operator touching GitHub; the fail-closed ordering (nothing is closed before the push,
    nothing is auto-closed or auto-reopened) is unchanged; and `uv run --frozen pytest` is
    green.
  - Tests: `prompts/scripts/review-followup/tests/test_logic.py` (the `unstart` subcommand and
    its idempotent no-op), `test_close.py`, `tests/test_fix_workflow_*.py` (the rejected
    iteration that strands its children, and the run after `unstart` that selects them again),
    and `tests/test_design_doc.py` for the §17 row if it is pinned there.
  - Notes: an operator's hand repair is what unblocked PR #276 — deleting the two comments with
    `gh api -X DELETE` — and it should stay possible, documented in the script's README as the
    manual fallback rather than the only path. `unstart` is that fallback made official, so the
    hand-run delete stays a last resort; it resolves the child by `--issue` alone, which the
    existing `--issue` guard already admits because an open child carrying the exact marker is
    its named in-flight exception. The loop and the marker are unchanged, so `F1`'s arguments
    and `prompts/fix-next-review-followup.md`'s "Resuming after an interrupted run" section
    (same child, same working tree, otherwise report and stop) stay true and are not edited.
    Ordered after X5.1 on purpose: `aidw prompt`
    refuses to author an entry while an earlier entry in this file is unticked, and the
    publisher's identity is what decides whether a child exists to recover at all.

## Epic X6: Resume hints that can actually be taken

A refusal that names a command is a promise. Two messages in the `implement` workflow name a
command that cannot work in the state that printed it, and the state is reachable: the work is
already in the tree, the tree is clean, and the stage the hint names is not the one that
failed.

- [x] **X6.1. A resume hint must name a working path, and `--from` must be able to skip a failed stage**
  Both `TEST_VERDICT_RESUME_HINT` and I1's Z59 postcondition tell the operator to run
  `aidw implement <task-prompt> --resume --from test`. Both are false when I1 is the failed
  stage: `_should_run` forces only the stages at or after the named plan index and otherwise
  re-runs every stage whose record is not `succeeded`, so a `failed`/`running` `impliment-task`
  runs again under every `--from`, reports success without changing the worktree (there is
  nothing to change — the work is in the tree) and fails the postcondition identically.
  Observed on 10-OB2.1: run `20261208T094931Z-10-OB2.1-implement` failed exactly this way, and
  the operator's only way forward was to move the recorded run aside so `--resume` could adopt
  the previous record — a trick nothing documents. Required behaviour: one of the two sides
  changes. Either `--from <stage>` on a resume means "start at this stage", skipping every
  earlier stage whatever its recorded status and recording the override — which is exactly what
  the chain layer already does (`run_chain` continues past `index < start_index`) and what
  §9.4's "forces a stage (and everything after it)" reads as — or the semantics stay fail-closed
  and every hint names a path that exists in that state, which first requires such a path.
  Whichever is chosen, the hint's text and `_should_run` must be pinned together by a test, so
  a future change to one cannot leave the other promising a bypass it does not have.
  - Deliverable: `aidw/workflows/implement.py` (`_should_run`, `_from_index`,
    `TEST_VERDICT_RESUME_HINT`, the Z59 postcondition message),
    `docs/specs/05-run-state.md` §9.4, `docs/specs/04-workflows.md` §8.2, a §17 row, and the
    tests below.
  - Done when: from a run whose I1 is `failed` and whose work is already in the tree, the
    command both hints already print — `aidw implement <task-prompt> --resume --from test` —
    reaches I2, because on a resume `--from <stage>` skips every earlier stage whatever its
    recorded status, and a test asserts that this hint text is a path `_should_run` takes for
    that state; a fresh `--from test` without `--resume` still runs the earlier non-`succeeded`
    I1, and the skip writes no record (the earlier stage keeps its own); the existing
    fail-closed case — a stage that reports success without changing the worktree — still
    fails; and `uv run --frozen pytest` is green.
  - Tests: `tests/test_implement_workflow_resume.py`,
    `tests/test_implement_workflow_test_verdict.py`,
    `tests/test_implement_workflow_phases.py`.
  - Notes: ordered after X5.1/X5.2 because an unticked earlier entry refuses authoring; the
    rule itself is independent of them and may be implemented in any order once this entry is
    reachable. The preflight for this task (verdict READY) put the entry's two-sided seam to the
    owner and settled all three answers as §17 Z103: the chain layer's skip-before reading wins
    (its `--from` is already "skip everything before the named step", Z64), so the workflow layer
    is aligned with it; the skip is **resume-only**, because a fresh `--from` skipping I1 would
    silently drop the implementation stage; and nothing is recorded for the skip, so the
    "recording the override" above is withdrawn rather than owed — neither the chain layer nor
    the existing resume-skip writes a record. `aidw prompt`'s `--from` is a different namespace
    (the loop's stage-name grammar) and is not changed by the rule; `aidw/cli.py`'s `--from` help
    ("Re-run from this stage onward.") stays accurate and is not edited. Rejected in advance:
    making the hint say "resume the previous run" without a way to select one — `--resume` adopts
    the newest record for the branch, which is the failed one.
