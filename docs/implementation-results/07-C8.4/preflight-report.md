# Preflight report — 07-C8.4

Verdict: READY

- Phase: 07
- Task: C8.4
- Date: 2026-12-06
- Branch: 07-C8.4-preflight
- Supersedes: the first pass of this preflight (commit `118dd7b`), which was written in the
  human-run diagnostic's grammar (`- Verdict:` bullet, `## Decision`). Its findings, premises
  and gate evidence are carried below unchanged; only the report's own shape, verdict and
  decisions were re-expressed in the grammar `aidw/workflows/prompt.py:_preflight_report_gaps`
  validates, and the verdict is `READY` because the three decisions it asked for are settled and
  applied on this branch.
- Decisions: 1 → A, 2 → A, 3 → A (owner, 2026-12-06).

## Summary

The entry is locatable, unticked, has all predecessors ticked and every cited section resolves, so
`aidw prompt`'s own free-check ladder passes. The one instruction at its centre — "`prompts/preflight.md`
is replaced by a copy of the human-hardened `.pi/prompts/task-preflight.md`" — would have deleted
the only prompt in this tree that emits the report grammar the sixth workflow's own validator
(`_preflight_report_gaps`) and its `--resume` re-check require, and would have inherited an
artifact name (`preflight.md`) the shipped rung deliberately refuses (`preflight-report.md`,
Z80(e)). Three further defects were mechanical (an exit-code contradiction, a self-contradicting
ladder module path, an imprecise operator-count claim) and `docs/specs/06-configuration.md` §13
had no home decision for the widened Python-owned path set.

All of it is settled: the three decisions below are accepted and applied on this branch (entry,
§8.8, §13, §17 Z81), so the entry is buildable as it now stands.

## Findings

| # | Class | Finding | Evidence |
|---|---|---|---|
| F1 | Owner decision — two artefacts disagree (settled: decision 1) | The rung requires `<implementation_results_dir>/<phase>-<task>/preflight-report.md` and validates it with `_preflight_report_gaps` (`Verdict:`, `### <n>.` decisions with `Options:`/`Recommended default:`/`Pin:`/`Costs:`, `## Coverage` last, byte-exact fragment coverage). The producer the rung names — `.pi/prompts/task-preflight.md` — writes `preflight.md` and carries **none** of that grammar. A report produced exactly as that diagnostic instructs is refused absent (exit 2) by name and defective (exit 3) by grammar. C8.4's original "replaced by a copy" therefore dropped the grammar. | `aidw/workflows/prompt.py` `PREFLIGHT_REPORT_NAME`, `PREFLIGHT_DECISION_FIELDS`, `_COVERAGE_HEADING`, `_preflight_report_gaps`; `grep -c "## Coverage" .pi/prompts/task-preflight.md` → `0`; `prompts/preflight.md` carries the grammar |
| F2 | Mechanical — exit-code contradiction | Done-when said "exit codes 0/1/2/3"; the Tests row required "a dirty one is refused at **exit 4**". Exit 4 is the branch-setup refusal in every existing workflow and is what §8.1 specifies. | `docs/specs/04-workflows.md` §8.1's branch-setup bullet; `docs/specs/05-run-state.md` §9's refusal table |
| F3 | Mechanical — self-contradicting module path (settled: decision 2) | Done-when named the shared ladder as `aidw.workflows.preflight.run_preflight` while the Deliverable moved `run_preflight` to `aidw/workflows/ladder.py`, because `aidw/workflows/preflight.py` becomes the new workflow. Both cannot hold. | `aidw/workflows/preflight.py` (the module), `aidw/workflows/{prompt,implement,review,fix,approve}.py` (its importers) |
| F4 | Incomplete scope — Deliverable | The Deliverable omitted `aidw/workflows/prompt.py`, which this task must change for four separate reasons: it imports the ladder; `PREFLIGHT_PRODUCER` names `.pi/prompts/task-preflight.md`, which C8.4 deletes and whose own comment says C8.4 re-points it; the roadmap/citation readers to be "extracted from `prompt`" live there; and §8.1 already states that C8.4 replaces that producer with `aidw preflight`. | `aidw/workflows/prompt.py` `PREFLIGHT_PRODUCER`, `_cited_specs`, `preflight_report_rel`, `_requires_preflight`, `_preflight_report_rung`; `docs/specs/04-workflows.md` §8.1 |
| F5 | False premise — doc count | "the spec prose that counts the operators (`01-overview.md` §1, `07-quality.md`, `09-risks-and-acceptance.md` §19) moved from five to six" — `01-overview.md` contains **no** occurrence of "five"; §1's change is a new table row for `aidw preflight`, not a count edit. | `grep -c five docs/specs/01-overview.md` → `0`; `docs/specs/07-quality.md`; `docs/specs/09-risks-and-acceptance.md` §19 |
| F6 | Trap — unswept "five" | `09-risks-and-acceptance.md` has a **second** "five" about `CONVENTIONS_PROMPTS`, not workflows. A global five→six sweep makes it false. | `docs/specs/09-risks-and-acceptance.md` §18 |
| F7 | Missing gate-impact item | A sixth `DEFAULTS` key fails an existing pinned assertion the entry never named: `assert set(DEFAULTS) == {"prompt","implement","review","fix","approve"}`, commented "the registry's workflow set is the five, and only the five". | `tests/test_target_repo_config_doc.py`; also `tests/test_workflow_stages_doc.py`, `tests/test_chain_registry.py` (both named by the entry) |
| F8 | Incomplete doc scope | `docs/specs/model-evals.md` names `.pi/prompts/task-preflight.md` in **two** places; the entry named only the "no AIDW stage" prose. The task-type table row dangles once C8.4 deletes the file. | `docs/specs/model-evals.md` (task-type table row and the harness paragraph) |
| F9 | Stale Deliverable text | The Deliverable listed "§8.1's `P0` reference and the new §8.8" — §8.1 has no `P0` reference left; C8.3 removed it. | `grep -n P0 docs/specs/04-workflows.md` → no matches |
| F10 | Imprecise premise (settled: decision 3) | "§13's one-commit rule" — §13 states no one-commit rule. What it states is the **owned-path** rule ("never broadens `git add` beyond the run's owned paths"), and the single commit point lives in §8.1. | `docs/specs/06-configuration.md` §13; `docs/specs/04-workflows.md` §8.1 |
| F11 | Overstatement | "its five importers" was right for `aidw/` but eight further modules under `tests/` import `aidw.workflows.preflight` by module object, including the module's own executable spec; the symbol list also omitted `RUNG_AGENTS`, `RUNG_DECLARED`, `_RUNG_ORDER`, `_stages_path`, `_is_declared` — the move is the whole module. | `grep -rln "aidw.workflows.preflight\|import preflight as" aidw/ tests/` → 13 files |
| F12 | Trap — stage-id vocabulary | Re-adding `P0` (which C8.3 removed from `STAGE_IDS`) also needs the stage-ids table's `Workflows` column row and `STAGE_IDS` itself; the entry named only "its own stage inventory". | `aidw/stage_registry.py` (`STAGE_IDS`); `docs/specs/workflow-stages.md` §"The stage ids" |
| F13 | Contract nuance — Gate impact | A sixth registry name does **not** falsify `chain-contract.md` §3.1's `workflow`-step row (the step still dispatches five); it needs disambiguating wording at most. Four further "five workflows" phrases in the same document stay true and must not be swept. | `docs/specs/chain-contract.md` §3.1 (and its four sibling phrases); `docs/specs/workflow-stages.md` (the chain section) |

## Premises verified

| Claim | Verdict | Evidence |
|---|---|---|
| One entry matches `C8.4`, unticked | ✓ | `uv run aidw tasks --phase 07` → `[ ] 07 C8 C8.4 …` |
| Parser not collapsed | ✓ | the roadmap-format guard: `205 tasks, none collapsed` |
| Roadmap format valid | ✓ | `uv run aidw tasks --validate` → no output |
| All predecessors ticked (C1.1 … C8.3) | ✓ | `aidw tasks --phase 07` shows every earlier row `[x]` |
| Every cited section exists and is non-empty | ✓ | `_cited_specs` enumerates 15 labels, none with a `problem` |
| §8.7 exists, so §8.8 is the next free subsection | ✓ | `docs/specs/04-workflows.md` §8.7 |
| §8.1 carries no `P0` after C8.3 | ✓ | `grep -n P0 docs/specs/04-workflows.md` → none |
| `git.add_worktree` exists and returns `None` for an already-checked-out branch | ✓ | `aidw/git.py:add_worktree` |
| The shared ladder symbols exist as named | ✓ | `aidw/workflows/preflight.py` (`RUNG_CONFIG`, `RUNG_STAGE_LIST`, `WarningsHook`, `PreflightResult`, `run_preflight`) |
| `_preflight_report_gaps`, `_requires_preflight`, `_preflight_report_rung` exist | ✓ | `aidw/workflows/prompt.py` |
| `_cited_specs` is the single enumerator the coverage labels come from | ✓ | `aidw/workflows/prompt.py:cited_labels` |
| The report's run id is minted, not `<planned>` | ✓ | `aidw/state.py:new_run_id` (C8.3's fix) |
| `require_preflight: true` in this repo's own config | ✓ | `docs/aidw/config.yaml` |
| `chain_wiring.WORKFLOWS` is a 5-key map; `DEFAULTS` has 5 keys | ✓ | `aidw/chain_wiring.py`, `aidw/stage_registry.py` |
| Branch name is the task branch suffixed `-preflight`, derived from `branch_pattern` | ✓ | `docs/specs/target-repo-config.md` (`{phase}-{task}`); `git worktree list` |
| `REQUIRED_PROMPTS` already names `preflight.md` | ✓ | `aidw/inventory.py` |
| A copy under `prompts/` must not name `.pi/` | ✓ | `aidw/inventory.py:FOREIGN_PREFIX`, enforced by `prompts check` |
| Next free §17 row is `Z81`; the entry hardcodes no `Z` | ✓ | max existing row `Z80`; the entry contains no `Z<n>` |
| No `preflight` command exists yet | ✓ | `uv run aidw --help` Commands block |
| `07-quality.md` and §19 carry real "five" counts | ✓ | `docs/specs/07-quality.md`, `docs/specs/09-risks-and-acceptance.md` §19 |
| `tests/test_workflow_stages_doc.py` requires one inventory heading per `DEFAULTS` key | ✓ | that module's heading sweep |
| Owner settled "the PR is the approval, not a gate" | ✓ | the entry's Notes: "owner-settled 2026-12-06" |

## What AIDW's own preflight said

On branch `07-C8.4-preflight` (base commit `c283017`, clean tree), `uv run aidw prompt 07 C8 C8.4
--dry-run --no-fetch` exited 0 with no refusal: no incomplete predecessors, no cited-spec problems,
and the rung's line naming `preflight-report.md` and the `.pi/` diagnostic as one producer — which
is finding F1. A real run from that branch would have refused exit 4 on the base branch first, and
the rung would then have refused exit 2 absent a `preflight-report.md`.

This pass's own run is the other half of the evidence: with the entry as it now stands and the
report in place, the rung reads it, checks the coverage below against the entry's current
`Done when` block, and continues.

## What the prompt must carry

- **Non-goal:** do not copy `.pi/prompts/task-preflight.md` literally. Its content is the source;
  its report shape and its artifact name are not. The grammar is `aidw/workflows/prompt.py`'s
  (`PREFLIGHT_DECISION_FIELDS`, `_COVERAGE_HEADING`) and the name is `PREFLIGHT_REPORT_NAME`.
- **Both halves of the move:** the ladder module is renamed so `aidw/workflows/preflight.py` is
  free; the five `aidw/` importers and the eight `tests/` importers move in the same change;
  `tests/test_preflight.py` is the moved module's executable spec.
- **`PREFLIGHT_PRODUCER` must be re-pointed in the same change**, or `aidw prompt`'s exit-2
  message names a file this task deletes.
- **The count sweep is enumerated, not global:** `07-quality.md` and `09-risks-and-acceptance.md`
  §19 move to six; §18's `CONVENTIONS_PROMPTS` "five", `chain-contract.md`'s four phrases and the
  stage reference's chain section keep "five" — the chain `workflow` step still dispatches five.
- **Exit 4 exists** for the dirty/leftover-worktree refusals and for a live peer's lock; the code
  set is 0/1/2/3/4.
- **`P0` returns to two vocabularies:** the new workflow's stage inventory *and* `STAGE_IDS` plus
  the stage-ids table's `Workflows` column.
- **Two prompts, one home:** `.pi/prompts/task-preflight.md` is deleted, so both `model-evals.md`
  mentions move, and the README's producer line moves with `PREFLIGHT_PRODUCER`.
- **Chain surface unchanged:** `chain_wiring.WORKFLOWS` stays five keys; the equality pins become
  subset assertions, and the registry/DEFAULTS pin in `tests/test_target_repo_config_doc.py` moves
  to six.
- **Tests:** fake the argv/plan, `--dry-run` is the integration seam, `GIT_IDENTITY` from
  `tests/conftest.py`, no real Pi; a `gh` failure must leave the commit made and the PR uncreated
  (asserted, not assumed).

## What this pass did not check

- No gate was run by the first pass; the gate evidence it did record (all five green on its branch)
  is still valid for that tree. This pass changed only the entry's two citation clauses and added
  this file, so the same five gates were re-run and are green.
- No real Pi invocation, no `aidw <workflow>` without `--dry-run`, no `aidw exec`.
- No `gh` read: the entry's "sixteen reports merged before their task ran" is arithmetic the entry
  makes, not one this pass confirmed against GitHub.
- No `--deep` focus pass: absence claims beyond the premise table are not exhaustive.

## Decisions

### 1. The report contract survives the prompt replacement

- Options: A) the sixth workflow's prompt is a re-expression, not a byte-copy: `prompts/preflight.md` keeps the shipped grammar (bare `Verdict:`, `### <n>.` decisions with `Options:` / `Recommended default:` / `Pin:` / `Costs:`, `## Coverage` last) and the shipped name `preflight-report.md` | B) adopt the diagnostic's eight-item stream and relax `_preflight_report_gaps`
- Recommended default: A, because the checker is read by `aidw prompt`'s rung and by this workflow's own `--resume`, and the grammar is pinned by shipped code and two settled §17 rows.
- Pin: `aidw/workflows/prompt.py:PREFLIGHT_DECISION_FIELDS`
- Costs: A — the copied prompt must be re-expressed rather than copied, and the diagnostic's stream layout is lost; B — it withdraws the "a silently dropped seam is impossible" guarantee Z61 exists for and re-baselines the checker's byte-exactness property.
- Chosen by the owner (2026-12-06): A.

### 2. The readers get their own module

- Options: A) the four-rung ladder moves unchanged to `aidw/workflows/ladder.py` and the roadmap and citation readers move to `aidw/workflows/citations.py`, with `prompt` and the new workflow importing both | B) fold the readers into `ladder.py`
- Recommended default: A, because the ladder's purity is documented and asserted today and `_preflight_report_gaps` is a report checker rather than a config rung.
- Pin: `aidw/workflows/preflight.py:run_preflight`
- Costs: A — a thirteen-file import move (five under `aidw/`, eight under `tests/`) in one change; B — one module with two failure surfaces and a broken purity contract.
- Chosen by the owner (2026-12-06): A.

### 3. §13 states the widened owned path set

- Options: A) one added §13 bullet names Python's `preflight` commit as a third committer class with an enumerated path set and an exit-3 refusal for anything else | B) state the rule workflow-locally in §8.8 only
- Recommended default: A, because §8.1 already points at §13 for the single commit point and §13 is where the `git add -A` owners are counted.
- Pin: `aidw/workflows/prompt.py:_commit_reviewed_prompt`
- Costs: A — one more committer class to keep in step with the two the section already counts; B — the entry's §13 Deliverable line goes dead and "who may commit what" is split across two sections.
- Chosen by the owner (2026-12-06): A.

## Coverage

- entry ::   - Done when: `aidw preflight <phase> <epic> <task>` is a **sixth workflow** — registered in `aidw/stage_registry.py`, 
- cited docs/specs/04-workflows.md :: specified as a new subsection in `docs/specs/04-workflows.md` after §8.7 (appended, never renumbered into §8.1, whose `P0` C8.3 removes) 
- cited docs/specs/workflow-stages.md :: and given its own stage inventory in `docs/specs/workflow-stages.md` — with its own run record, `--dry-run`, `--resume`, worktree lock and exit codes 0/1/2/3/4 (4 carries the branch-setup refusals `docs/specs/04-workflows.md` §8.1 already owns for the five), 
- cited 01-overview.md :: with `01-overview.md` §1's workflow-group table gaining the `aidw preflight` row (that section carries no count) 
- cited 07-quality.md :: while `07-quality.md`'s and `09-risks-and-acceptance.md` §19 item 10's five-to-six counts move with it — §18's unrelated "five", the `CONVENTIONS_PROMPTS` set, is left alone — and the dated decision rows stay history; 
- entry :: it creates **its own branch and worktree** through the Python branch-setup helpers (`git.add_worktree`, located rather than re-created, reused when clean, refused when dirty) — the branch name the repository's existing preflight branches already use, the task branch suffixed `-preflight`, derived rather than a second configurable pattern, so the human gets a tree to edit in and the task branch is never touched; 
- decision 2 :: its ladder is the shared one — the whole of today's `aidw/workflows/preflight.py` moved unchanged to `aidw/workflows/ladder.py`, so this workflow can take that module name without two modules called preflight, and the roadmap and citation readers extracted from `prompt` into `aidw/workflows/citations.py`; 
- entry :: `prompt` and this workflow import both, never a second copy (Z23(b)), and `P0` runs **inside that worktree**, writing the entry's `preflight-report` under its own implementation-results directory and nowhere else; 
- entry :: the run ends at a **committed, pushed branch with an open PR** and nothing else — **no gate is added and no approval is recorded**, because the human checkpoint is the PR review and, once the PR is merged, the report is on the base branch and the entry is settled, and the workflow never merges because a merge stays the delivery pipeline's; 
- decision 3 :: `docs/specs/06-configuration.md` §13's one-commit rule is kept by widening the *owned path set* rather than the committer: one commit carrying the report, the roadmap phase file, and every spec file the report's own `## Coverage` dispositions cite (`_cited_specs`'s enumeration), with any other dirty path refused at exit 3 so AIDW never commits a path it cannot attribute to the report; 
- entry :: `--resume` **re-validates and never re-invokes Pi** — after a human or an agent edits the report's `## Decision` answers and/or the cited spec and roadmap text, `--resume` re-reads the report, re-runs `_preflight_report_gaps` and the verdict read, and when the verdict is `READY` commits and pushes the same branch, updating the PR, while a verdict that is not `READY` leaves the worktree dirty and the run `blocked` at exit 3 naming the report and, for `BLOCKED`, the roadmap split the entry needs; 
- entry :: a `READY` verdict additionally requires the report's `## Decision` section to carry one answer per numbered decision (the `decision <n>` marker, the chosen option, a one-clause rationale), so a re-validated `READY` can never be a report whose decisions nobody answered; 
- decision 1 :: and `prompts/preflight.md` is replaced by a copy of the human-hardened `.pi/prompts/task-preflight.md`, adapted to the stage context AIDW appends, to the report-only write rule, and to the report grammar its own stages are validated by — the bare `Verdict:` line, `### <n>.` decisions carrying `Options:`/`Recommended default:`/`Pin:`/`Costs:`, and `## Coverage` last — writing the report `PREFLIGHT_REPORT_NAME` names and never the historical `preflight` name, while `.pi/prompts/task-preflight.md` is deleted in the same change so the prompt has one home — the copy names no `.pi/` path (the inventory's `FOREIGN_PREFIX` sweep refuses one), keeps the `READY` / `NEEDS A DECISION FIRST` / `BLOCKED` vocabulary and the "exactly one write unless the owner answers" rule, and `REQUIRED_PROMPTS` keeps naming it; 
- entry :: and the chains are deliberately untouched: `prompt-to-fix` and `task-to-pr` still start at `prompt`, which refuses without a merged report, and `aidw run` does **not** accept `workflow: preflight`, because a chain holds no step that waits for a merge and could only produce a guaranteed exit-2 at the next step — `aidw/chain_wiring.py` stays a five-key map whose "the five keys are exactly `DEFAULTS`' keys" invariant becomes "six registry names, five chain-dispatchable", pinned by `tests/test_chain_registry.py` and `tests/test_chain_contract_tables.py`.
