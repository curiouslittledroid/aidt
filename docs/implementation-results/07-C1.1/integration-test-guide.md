# Integration Test Guide — C1.1: Write the chain contract and shrink design §8.6 to a pointer

**Branch:** `07-C1.1`
**Build results:** `docs/implementation-results/07-C1.1/build-results.md`
**Task prompt:** `docs/task-prompts/07-C1.1-prompt.md`

## 1. What this guide covers

This is a **hand-run** procedure for the change on branch `07-C1.1`. The change is documentation
and drift-test work only: it adds the chain contract at `docs/chain-contract.md`, shrinks
`design.md` §8.6 to a pointer plus the three invariants I1/I2/H3.3, rewrites §14's `aidw run`
usage line to the future config-driven shape, appends nine `design.md` §17 rows (`Z28`–`Z36`),
withdraws `docs/target-repo-config.md`'s "add its own workflow" promise, and re-baselines
`tests/test_design_doc.py` and `tests/test_target_repo_config_doc.py`
(`build-results.md` "Files Changed"; task prompt Requirements 1–7). Nothing in it adds
production code: no `aidw/*.py` edit, no `chains.example.yaml`, no CLI change, and the three
hardcoded chains in `aidw/workflows/run.py` stay until C7.1 (build results "Scope" and
"Non-Goals"). The guide therefore walks three surfaces the diff actually touches — the repo's
existing verification tooling, the two drift-checked documents read as a human reviewer, and the
**unchanged** `aidw run` CLI surface as a regression check — and no browser or cloud-provider
surface, because no changed file touches one.

**Nothing in this document has been executed by the toolkit.** Every outcome quoted as
"recorded" is copied from `docs/implementation-results/07-C1.1/build-results.md`; the commands
are instructions for you to run in your own environment. The build results record no
`unverified` row — every gate row it lists is a pass.

## 2. Scenarios

### A. Repo tooling (existing, local, no external account)

#### A1. The recorded five-gate chain

*Traces to:* `build-results.md` "Top-level verification" rows (install, test, doctor,
agents-validate, prompts-check); `AGENTS.md` "Gates".

1. **Prerequisites.** A checkout of `07-C1.1` with `uv` installed and network access for the
   first dependency sync. No cloud account, no Pi credentials (no gate invokes a model), no
   environment variables. Run every command from the repository root.
2. **Commands** — in this order, one at a time:
   ```bash
   uv sync --frozen
   uv run --frozen pytest
   uv run aidw doctor
   uv run aidw agents validate --strict
   uv run aidw prompts check
   ```
   These are the commands the build results record. If you want the suite keyed to the current
   tree instead of re-running it inside a later stage (optional), use instead of the bare pytest
   line:
   ```bash
   aidw gate run suite -- uv run --frozen pytest
   ```
   The build results ran every gate with the scope
   `--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`;
   add only the prefixes a command genuinely cannot read, never source, tests, config or
   lockfiles (`AGENTS.md`).
3. **Expected observable result.** Recorded on tree `b2a36a67c42c` on 2026-12-01:
   - `uv sync --frozen` → `Checked 19 packages`
   - full suite → `2731 passed in 55.81s`
   - `uv run aidw doctor` → `25 checks: 0 failed, 2 warning(s)`
   - `uv run aidw agents validate --strict` → `11 agent config(s): 0 error(s), 0 warning(s)`
   - `uv run aidw prompts check` → `resolved repo prompts: 0 error(s), 0 warning(s)`
   - every command exits `0`.

   Your tree includes this guide and the delivery commit, so the tree id — and therefore
   whether `aidw gate run` reuses or re-runs — will differ. The two recorded `doctor` warnings
   are named in the build results as the existing `git` warning (`branch 07-C1.1, dirty working
   tree`) and the missing optional `.mcp.json`; neither is a failure.
4. **How to tell pass from fail.** Pass = every command exits `0`, pytest prints no
   `FAILED`/`ERROR` line, and the `doctor` summary reports `0 failed`. Fail = any non-zero exit,
   any pytest failure, a `doctor` line whose `failed` count is greater than `0`, or an
   `--strict` ERROR from `agents validate` or `prompts check`. A different `warning(s)` count in
   `doctor` is not automatically a failure — read the named check before deciding.
5. **Cost, permission or destructive warning.** No spend and no cloud credentials. The first
   `uv sync --frozen` downloads dependencies (network). The full suite is recorded at ~56s.
   `aidw gate run` writes a gate outcome into an existing run's `state.json` when one exists for
   the current branch (machine-local under `runs/`, gitignored) and otherwise records nothing.

#### A2. The two re-baselined drift-check files

*Traces to:* changed files `tests/test_design_doc.py`,
   `tests/test_target_repo_config_doc.py`; `build-results.md` "Task-specific verification gates"
   row `uv run --frozen pytest tests/test_design_doc.py tests/test_target_repo_config_doc.py`.

1. **Prerequisites.** As A1 (checkout, `uv`, `uv sync --frozen` already run), and
   `docs/chain-contract.md` present at the repository root-relative path it is recorded at. No
   credentials.
2. **Commands** — the recorded task-scoped run first:
   ```bash
   uv run --frozen pytest tests/test_design_doc.py tests/test_target_repo_config_doc.py
   ```
   Optionally, to watch the new cases specifically (serial, so the output is readable; `-n0`
   overrides the default `-q -n auto` in `pyproject.toml`):
   ```bash
   uv run --frozen pytest -n0 tests/test_design_doc.py \
     -k "section_86 or section_14 or chain_contract or contract_section"
   uv run --frozen pytest -n0 tests/test_target_repo_config_doc.py \
     -k "workflows_row or repo_declared_workflow"
   ```
   The `-k` substrings above are the test names added by this change and visible in the changed
   test files (`test_section_86_is_a_pointer_to_the_chain_contract`,
   `test_section_86_keeps_the_i1_i2_and_h33_invariants`,
   `test_section_14_documents_the_config_driven_run_surface`,
   `test_the_chain_contract_document_covers_every_required_item`,
   `test_each_chain_step_type_has_execution_record_and_failure_contract`,
   `test_each_c1_1_decision_has_exactly_one_row_naming_its_contract_section`,
   `test_every_cited_contract_section_resolves_to_a_heading`,
   `test_the_workflows_row_withdraws_the_repo_added_workflow_promise`,
   `test_a_repo_declared_workflow_name_has_no_entry_point`).
3. **Expected observable result.** The recorded task-scoped run reports
   `98 passed in 0.77s` and exits `0` (gate `task-tests`, tree `b2a36a67c42c`). The `-k`
   selections are not recorded in the build results, so no count is claimed for them — they must
   simply collect at least one test each and pass.
4. **How to tell pass from fail.** Pass = exit `0`, no `FAILED`/`ERROR` line. Fail = an
   assertion in `test_design_doc.py` naming a §8.6/§14 phrase or a §17 row means the document
   drifted from the contract; an assertion in `test_target_repo_config_doc.py` means the
   `workflows` row still promises a repo-added workflow or the row's type/default cells moved. A
   `-k` selection that collects **no** tests is a failure of the selection, not a pass — check
   the summary line for `no tests ran`.
5. **Cost, permission or destructive warning.** None. Local-only; writes nothing outside
   `.pytest_cache`/`__pycache__`.

#### A3. Whitespace and change-set scope

*Traces to:* `build-results.md` "Top-level verification" row `git diff --check` and the
   `No production changes` row in "Task-specific verification gates"; task prompt requirement 7
   and the `git status --porcelain` sentence in "Done when".

1. **Prerequisites.** As A1, on branch `07-C1.1`, with `main` present locally (the build results
   diff against `main`).
2. **Commands** — read-only:
   ```bash
   git branch --show-current
   git diff --check
   git diff --name-only main
   git status --porcelain --untracked-files=all
   ```
3. **Expected observable result.** `git diff --check` prints nothing and exits `0`. `git
   diff --name-only main` lists the task's tracked deliverables plus the workflow-authored
   prompt: `design.md`, `docs/target-repo-config.md`, `tests/test_design_doc.py`,
   `tests/test_target_repo_config_doc.py`, `docs/task-prompts/07-C1.1-prompt.md`, and
   `docs/chain-contract.md` once it is committed. The build results record the observed change
   set as exactly `docs/chain-contract.md`, `design.md`, `docs/target-repo-config.md`,
   `docs/task-prompts/07-C1.1-prompt.md`, `tests/test_design_doc.py`,
   `tests/test_target_repo_config_doc.py`. As the tree stands at the time this guide was
   written (read-only inspection), `git status` reports `docs/chain-contract.md` as untracked
   and `docs/implementation-results/07-C1.1/` as untracked — the results directory is a stage
   artifact and the delivery stage owns committing either. No file under `aidw/` appears.
4. **How to tell pass from fail.** Pass = `git diff --check` silent at exit `0` **and** no path
   under `aidw/`, `prompts/`, `agent-configs/` or `scripts/` appears in `git diff --name-only
   main` or in `git status`'s change list. Fail = any whitespace error, or any production path in
   the change set — that would be an unrecorded behaviour change the build results' "no
   production changes" row did not run against this tree. A results document
   (`docs/implementation-results/07-C1.1/*.md`) in the untracked list is expected, not a
   failure.
5. **Cost, permission or destructive warning.** None. All four commands are read-only; none
   writes, stages, commits or fetches.

### B. Documentation surfaces (read as a human reviewer, no command output to trust)

#### B1. `design.md` §8.6 is a pointer, keeps I1/I2/H3.3, and §14 carries the new usage line

*Traces to:* changed file `design.md` (§8.6 and §14 hunks); `build-results.md` "Files Changed"
   and the `design.md` §8.6 / §14 rows; task prompt Requirements 2 and 3.

1. **Prerequisites.** A checkout of `07-C1.1`. No tools beyond a plain text viewer or `grep`.
2. **Steps, in order:**
   ```bash
   grep -n "^### 8.6" design.md
   grep -n "docs/chain-contract.md" design.md
   grep -n "followups_published\|chain complete\.\|runs \`prompt\` then \`implement\`" design.md
   grep -n "^aidw run" design.md
   ```
   Then read the whole §8.6 block (from its `### 8.6` heading to the following `---`) and §14's
   `aidw run` usage line plus the explanatory paragraph beneath the code block.
3. **Expected observable result.** The §8.6 heading reads
   `### 8.6 \`aidw run\` (the chain layer)`. The block names `docs/chain-contract.md` as the
   document holding the execution contract and `docs/target-repo-config.md` as owning the keys,
   and states three labelled invariants: **I1 — exactly one gate a chain approves** (naming
   `approve-followups`, `--deny-gates approve-followups` and `allow_unattended_gates: true`),
   **I2 — a review that published nothing ends the chain at exit 0**, and **H3.3 — exactly one
   roadmap tick per cycle**. §14's usage line reads
   `aidw run       --list [--json]` / `| <chain> [--set k=v ...] [--resume] [--from <step-id>] [--dry-run]`.
   The old chain prose is gone from §8.6: no `followups_published`, no `chain complete.`, no
   `runs \`prompt\` then \`implement\``.
4. **How to tell pass from fail.** Pass = §8.6 contains the pointer and all three of `I1`, `I2`,
   `H3.3` with the phrases above, **and** the `followups_published` / `chain complete.` /
   `runs \`prompt\` then \`implement\`` grep returns either nothing in §8.6 or only hits in other
   sections (an empty result is the clean outcome); **and** §14's `aidw run` block shows the new
   two-line usage with no `task-to-pr <phase> <epic> <task>` and no
   `review-and-fix --pr <n>` left in it. Fail = a surviving old sentence inside §8.6, a missing
   invariant, or §14 still listing the three hardcoded chain shapes. Note that §14's exit-code
   list (`0`/`1`/`2`/`3`/`4`) is expected to be **unchanged** — do not flag it as drift.
5. **Cost, permission or destructive warning.** None. Read-only.

#### B2. `design.md` §17 has nine append-only `07-C1.1` rows, each naming its contract section

*Traces to:* changed file `design.md` (§17 hunk, rows `Z28`–`Z36`); `build-results.md`
   "Summary" decision table and the "Each new `07-C1.1` §17 row names its contract-document
   section" gate row; task prompt Requirements 4 and the task-id-collision trap.

1. **Prerequisites.** As B1. Useful context: Phase 01 already owns a §17 row that mentions
   `C1.1` (`Z15`) and `design.md` §7.3 also mentions `C1.1` — this task's rows must be cited as
   `07-C1.1` (phase-qualified) so they do not collide.
2. **Steps:**
   ```bash
   grep -n "^| Z2[89] \|^| Z3[0-6] " design.md
   grep -c "07-C1.1" design.md
   grep -n "^| Z1[0-9] \|^| Z2[0-7] " design.md | grep "C1.1"
   ```
   Then read each `Z28`–`Z36` row and check it names at least one `docs/chain-contract.md` §N
   section.
3. **Expected observable result.** Nine rows, `Z28` through `Z36`, each citing `07-C1.1`. Each
   names its contract section: `§1 Vocabulary`/`§3 Step types` (Z28), `§8 The chain record`/`§9
   --resume and --from` (Z29), `§4 Chain inputs and --set` (Z30), `§5 Tokens` (Z31), `§4.2
   args:` (Z32), `§6 Preconditions` (Z33), `§7.2`/`§7.3` (Z34), `§2.1` (Z35), `§2.2` (Z36) —
   read the row text rather than trusting these labels. The ids before `Z28` are untouched, and
   no `Z` id is reused or renumbered.
4. **How to tell pass from fail.** Pass = nine rows in `Z28`–`Z36` contiguous order, every one
   containing `07-C1.1` and a `docs/chain-contract.md` section reference, with no id below `Z28`
   renumbered. Fail = a missing or duplicated id, a row citing bare `C1.1` (which would also
   match Phase 01's `Z15`), a merged row that names no contract section, or an edit to an earlier
   row's id.
5. **Cost, permission or destructive warning.** None. Read-only. Do **not** fix a finding here —
   report it; this procedure changes no document.

#### B3. `docs/chain-contract.md` states the whole fixed vocabulary

*Traces to:* created file `docs/chain-contract.md`; `build-results.md` "Files Changed" row and
   the "Contract-document coverage" gate row; task prompt Requirement 1 and "Done when".

1. **Prerequisites.** As B1. Have the task prompt's Requirement 1 list beside you — it is the
   checklist this scenario tests against.
2. **Steps.** Read the document end to end; then confirm its section headings exist:
   ```bash
   grep -n "^## " docs/chain-contract.md
   ```
   and confirm the load-bearing sentences:
   ```bash
   grep -n "Step types are hardcoded in AIDT" docs/chain-contract.md
   grep -n "never forwarded into a workflow" docs/chain-contract.md
   grep -n "Only \`approve-followups\` is approvable by config" docs/chain-contract.md
   grep -n "A \`script\` step is never memoized" docs/chain-contract.md
   grep -n "chains/<chain-run-id>/chain.json" docs/chain-contract.md
   ```
3. **Expected observable result.** A `# Chain contract (\`aidw run\`)` title; sections covering
   Vocabulary, Where a chain is declared, Step types (one subsection each for `workflow`, `gate`,
   `script`, plus "What a step type is not"), Chain inputs and `--set`, Tokens, Preconditions and
   `on_unmet`, Gates and authority (per-step policy and the protected-gate rule), The chain
   record, `--resume` and `--from <step-id>`, Exit codes (0/0/n≠0/3/4/2), CLI surface, and The
   memoization boundary. Each of the five greps above returns at least one line.
4. **How to tell pass from fail.** Pass = every item of task-prompt Requirement 1 is findable in
   the document **and** the no-expressions rule, the typed/atomic/earlier-steps-only rules, the
   exit-code table, the `--resume`/`--from` rule (verbatim "never forwarded into a workflow"),
   the gate-authority rule (exactly "only `approve-followups` approvable by config unless
   `allow_unattended_gates: true`") and the script-not-memoized boundary are all stated. Fail =
   any of those absent, a **fourth** step type or a new token form/exit code beyond the phase
   file's table (task prompt: "Do not invent vocabulary"), or the gate-authority rule widened
   beyond `approve-followups`.
5. **Cost, permission or destructive warning.** None. Read-only.

#### B4. `docs/target-repo-config.md` withdraws the "add its own workflow" promise honestly

*Traces to:* changed file `docs/target-repo-config.md`; `build-results.md` "Files Changed" row
   and the "`docs/target-repo-config.md` no longer promises a repo-added workflow" gate row; task
   prompt Requirement 6.

1. **Prerequisites.** As B1.
2. **Steps:**
   ```bash
   grep -n "add its own workflow" docs/target-repo-config.md
   grep -n "^| \`workflows\`" docs/target-repo-config.md
   ```
   Then read the `workflows` row in full.
3. **Expected observable result.** The first grep prints nothing (the phrase is withdrawn). The
   row's first two cells are unchanged — type `mapping, open`, default `unset` — and its
   description now says the map only overrides the five coded workflows, names a `script` step of
   a chain as the extensibility answer, and cites `design.md` §8.6 /
   `docs/chain-contract.md`.
4. **How to tell pass from fail.** Pass = the phrase does not appear **and** type/default cells
   are byte-identical to the pre-change row **and** the replacement does not assert chain
   behaviour that is not yet implemented (no "`aidw run --list` shows it", no claim that a chain
   now runs). Fail = the phrase survives anywhere in the document, a cell changed, or the
   replacement describes behaviour C2–C7 have not built.
5. **Cost, permission or destructive warning.** None. Read-only.

### C. Custom CLI surface — regression only (no change was made)

#### C1. `aidw run` still exposes the three hardcoded chains and no `--list`

*Traces to:* `build-results.md` "Non-Goals" (`No CLI behaviour change`, the three hardcoded
   chains remain until C7.1) and "Scope"; task prompt Requirement 7; the unchanged CLI surface
   in `aidw/cli.py` (`run_chain`'s `workflow` argument help string).

1. **Prerequisites.** As A1. No Pi credentials and no model calls — `--help` never runs a
   workflow. A target repo is **not** required for `--help`.
2. **Commands:**
   ```bash
   uv run aidw run --help
   uv run aidw --help
   ```
   Both are the toolkit's existing Typer help output; they are quoted here only because
   `aidw/cli.py` declares them.
3. **Expected observable result.** `aidw run --help` shows the positional `WORKFLOW` argument
   whose help text reads `task-to-pr | prompt-to-fix | review-and-fix`, plus the existing
   `--pr`, `--yes`, `--skip-gates`, `--deny-gates`, `--gate-default`, `--strict`, `--dry-run`,
   `--parallel`, `--force-model`, `--max-iterations` and `--allow-incomplete-prereqs` options.
   There is **no** `--list`, no `--set`, no `--resume` and no `--from` on this subcommand, and
   the top-level `aidw --help` lists the same subcommands as before.
4. **How to tell pass from fail.** Pass = the three chain names are still the argument help and
   none of `--list`, `--set`, `--resume`, `--from` appears. Fail = any of those four appears (a
   production change the build results did not record) or the three chain names are gone (the
   §14 usage line would then describe shipped behaviour while this scenario's evidence says
   otherwise). **`aidw run --list`, `aidw run <chain> --set k=v`, `aidw run <chain> --resume` and
   `aidw run <chain> --from <step-id>` cannot be exercised on this branch: they are the
   config-driven surface `docs/chain-contract.md` §11 specifies for tasks C2–C7, not
   implemented here.** Do not run them expecting success; the expected result today is a usage
   error (exit 2) because the subcommand has no such options.
5. **Cost, permission or destructive warning.** None. `--help` is read-only and invokes no
   model, network call or workflow.

#### C2. A real chain run and a real `aidw prompt` chain run

Not part of this change: no chain behaviour moved, and the build results record no chain run.
If you nonetheless want to confirm the three legacy chains still behave, that is a Pi-backed run
with model spend and PR-writing side effects — see section 4. It is **not** an acceptance check
for C1.1 and this guide does not instruct it.

### D. Browser UI flows and external (cloud-provider) actions

None. No changed file, no `build-results.md` row and no task-prompt statement points at a
browser screen, a route, an HTTP endpoint, a deployed stack, an AWS (or other cloud) command, a
credential scope or a billable resource. This change is four documents plus two test files, and
the build results' "Non-Goals" exclude any production, CLI or deployment change. No scenario is
proposed for these surface kinds, and none is invented here.

## 3. Teardown

The scenarios in section 2 create no branch, worktree, fixture, seed data, deployed resource or
environment variable, and none of them requires credentials, so there is nothing of that kind to
undo.

What they *can* leave behind, and how to clear it:

- `uv sync --frozen` wrote `.venv/` — gitignored, and reusable; remove it only if you want the
  dependency set rebuilt from scratch.
- `pytest` wrote `.pytest_cache/` and `__pycache__/` — both gitignored.
- If you ran the optional `aidw gate run suite -- uv run --frozen pytest`, a gate outcome may
  have been written into an existing run's `state.json` under `runs/` — machine-local and
  gitignored (`AGENTS.md`: run state is never committed). Delete the affected run directory only
  if you created it for this check; never delete a run another stage is citing.
- No roadmap checkbox, document, test file or source file is modified by any scenario. If a
  scenario's read-only check finds a drift, **report it** — do not edit the file to make the
  check pass; that would rewrite another stage's artifact.
- `git status --porcelain` should show no new entries beyond what A3 lists before you started.
  Anything else, in particular a path under `aidw/`, `prompts/`, `agent-configs/` or `scripts/`,
  is an unexpected side effect to investigate rather than clean away.

## 4. Could not be exercised in this environment

- **The config-driven `aidw run` surface itself** (`--list [--json]`, `<chain> [--set k=v ...]`,
  `--resume`, `--from <step-id>`, `--dry-run`, the `chain.json` record, `gate`/`script` steps,
  preconditions, the protected-gate rule and the `allow_unattended_gates` doctor WARN). It is
  design of record only: `docs/chain-contract.md` §2.1/§2.2 and `design.md` §17 rows `Z28`–`Z36`
  describe work that tasks C2.1–C7.1 implement, and the build results' "Non-Goals" state that no
  production code, no `chains.example.yaml` and no CLI change were made. Exercising it needs a
  future build after C7.1 plus a target repo that declares `chains:` and `schema_version: 2` in
  its config. Not a gap in this task — it is this task's explicit scope boundary.
- **A real chain run (`aidw run task-to-pr`, `prompt-to-fix`, `review-and-fix`) or any
  Pi-backed stage.** Requires an installed Pi with model credentials, spends model tokens, and
  the full cycle creates branches, worktrees, commits and pull requests. Unrelated to C1.1, which
  moved none of that code, and out of scope for a documentation check. It needs a disposable
  clone of a target repo and its own credentials.
- **GitHub-side effects** (`gh` reads and writes, publishing review follow-ups, PR approval).
  No changed file touches GitHub logic and no build-results row exercises it. Needs an
  authenticated `gh`, a real PR and the corresponding permissions.
- **A second, non-toolkit target repository.** The withdrawal in `docs/target-repo-config.md` and
  the discovery rules in the contract are written for a *target* repo's `aidw/config.yaml`, and
  every `paths.*` key in the contract is resolved there. This repository is the toolkit, so a
  target repo with its own roadmap, prompts and config is what would confirm a repo-authoring
  experience end to end; it also needs C2.1's pointer resolution, which does not exist yet.
- **Any cloud-provider or browser interaction.** None exists in this change, so there is nothing
  to exercise from any environment.
- **A lint or build gate.** The build results record explicitly that neither is configured
  (the repo's `AGENTS.md` gate list contains neither), so no lint or `uv build` command is part
  of this procedure. If a future revision adds one, this guide would need a scenario for it.
