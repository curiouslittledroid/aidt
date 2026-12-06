# Preflight — 07-C8.4

- Verdict: NEEDS A DECISION FIRST
- Phase: 07
- Task: C8.4
- Date: 2026-12-06T08:48:50Z
- Branch: 07-C8.4-preflight
- Base commit: c283017
- Focus: —
- Supersedes: —
- Decision: all three recommendations accepted (A / A / A) by the owner on 2026-12-06 — see `## Decision`; the verdict above still describes the tree this pass judged, and it clears once this branch is merged and the entry is re-preflighted

## 1. Verdict

**NEEDS A DECISION FIRST** — the entry is locatable, unticked, has all three of its predecessors
ticked and every cited section resolves, so `aidw prompt`'s own preflight passes. But the one
instruction at the centre of C8.4 — "`prompts/preflight.md` is replaced by a copy of the
human-hardened `.pi/prompts/task-preflight.md`" — would delete the only prompt in this tree that
emits the report grammar the C8.4 workflow's own validator (`_preflight_report_gaps`) and its
`--resume` re-check require, and would inherit an artifact name (`preflight.md`) that the shipped
rung deliberately refuses (`preflight-report.md`, Z80(e)). Two shipped artefacts disagree about
the report's shape and name; C8.4's text adopts the one the checker rejects. Three further defects
are mechanical (an exit-code contradiction, a self-contradicting ladder module path, an imprecise
operator-count claim), and `docs/specs/06-configuration.md` §13 has no home decision for the
widened Python-owned path set.

## 2. Findings

| # | Class | Finding | Evidence |
|---|---|---|---|
| F1 | Owner decision — two artefacts disagree | The rung requires `<implementation_results_dir>/<phase>-<task>/preflight-report.md` and validates it with `_preflight_report_gaps` (`Verdict:`, `### <n>.` decisions with `Options:`/`Recommended default:`/`Pin:`/`Costs:`, `## Coverage` last, byte-exact fragment coverage). The producer the rung names — `.pi/prompts/task-preflight.md` — writes `preflight.md` and carries **none** of that grammar. A report produced exactly as that diagnostic instructs is refused absent (exit 2) by name and defective (exit 3) by grammar. C8.4's "replaced by a copy" therefore drops the grammar. | `aidw/workflows/prompt.py:1269` (`PREFLIGHT_REPORT_NAME`), `:1286` (`PREFLIGHT_DECISION_FIELDS`), `:1303` (`_COVERAGE_HEADING`), `:1557` (`_preflight_report_gaps`); `.pi/prompts/task-preflight.md:2,36,316,352,365,373,419,448` (`preflight.md`); `grep -c "## Coverage" .pi/prompts/task-preflight.md` → `0`; `prompts/preflight.md:98-123` carries the grammar; dry-run line 4 (§4) names the diagnostic as producer |
| F2 | Mechanical (exit-code contradiction) | Done-when says "exit codes 0/1/2/3"; the Tests row two lines later requires "a dirty one is refused at **exit 4**". Exit 4 is the branch-setup refusal in every existing workflow and is what §8.1 specifies. | `docs/tasks/07 - Configurable chains.md:298` vs `:300`; `docs/specs/04-workflows.md:34,39`; `docs/specs/05-run-state.md:400-402` |
| F3 | Mechanical (self-contradicting module path) | Done-when names the shared ladder as `aidw.workflows.preflight.run_preflight`; the Deliverable in the same entry moves `run_preflight` to `aidw/workflows/ladder.py`, because `aidw/workflows/preflight.py` becomes the new workflow. Both cannot hold. | `docs/tasks/07 - Configurable chains.md:298` ("its ladder is the shared one (`aidw.workflows.preflight.run_preflight`…") vs `:299` ("moves unchanged to `aidw/workflows/ladder.py`") |
| F4 | Incomplete scope (Deliverable) | Deliverable omits `aidw/workflows/prompt.py`, which this task must change for four separate reasons: it imports the ladder (`run_preflight`, `RUNG_CONFIG`); `PREFLIGHT_PRODUCER` names `.pi/prompts/task-preflight.md`, which C8.4 deletes and whose own comment says C8.4 re-points it; the roadmap/citation readers to be "extracted from `prompt`" live there; and §8.1 already states "C8.4 replaces that producer with `aidw preflight`". | `aidw/workflows/prompt.py:1276-1278` (comment: "C8.4 adds `aidw preflight` and re-points this one literal"), `:893` (`_cited_specs`), `:1324` (`preflight_report_rel`), `:3690`, `:3702`; `docs/specs/04-workflows.md:132` |
| F5 | False premise (doc count) | "the spec prose that counts the operators (`01-overview.md` §1, `07-quality.md`, `09-risks-and-acceptance.md` §19) moved from five to six" — `01-overview.md` contains **no** occurrence of "five"; §1's change is a new table row for `aidw preflight`, not a count edit. | `grep -c five docs/specs/01-overview.md` → `0`; `docs/specs/01-overview.md:11-20` (the workflow-group table); `docs/specs/07-quality.md:68`; `docs/specs/09-risks-and-acceptance.md:55` |
| F6 | Trap (unswept "five") | `09-risks-and-acceptance.md` has a **second** "**five**" that is about `CONVENTIONS_PROMPTS`, not workflows. A global five→six sweep makes it false. | `docs/specs/09-risks-and-acceptance.md:21` |
| F7 | Missing gate-impact item | A sixth `DEFAULTS` key fails an existing pinned assertion the entry never names: `assert set(DEFAULTS) == {"prompt","implement","review","fix","approve"}`, whose comment reads "the registry's workflow set is the five, and only the five". | `tests/test_target_repo_config_doc.py:626`; also `tests/test_workflow_stages_doc.py:273-280`, `tests/test_chain_registry.py:1296,2194` (both named by the entry) |
| F8 | Incomplete doc scope | `docs/specs/model-evals.md` names `.pi/prompts/task-preflight.md` in **two** places; the entry names only the "no AIDW stage" prose. The task-type table row dangles after C8.4 deletes the file. | `docs/specs/model-evals.md:52` (table row: `.pi/prompts/task-preflight.md`, `bare pi -p`) vs `:85` (the line the entry names) |
| F9 | Stale Deliverable text | Deliverable lists "`docs/specs/04-workflows.md` (§8.1's `P0` reference and the new §8.8)" — but §8.1 has no `P0` reference left; C8.3 removed it. | `grep -n P0 docs/specs/04-workflows.md` → no matches |
| F10 | Imprecise premise | "`docs/specs/06-configuration.md` §13's one-commit rule" — §13 states no one-commit rule. What it states is the owned-path rule ("never broadens `git add` beyond the run's owned paths", two `git add -A` owners), and the single commit point lives in §8.1. The Deliverable lists §13 as a change while the Done-when says the rule is "kept". | `docs/specs/06-configuration.md:169-190`; `docs/specs/04-workflows.md:141` |
| F11 | Overstatement | "its five importers are updated" is right for `aidw/` (approve, fix, implement, prompt, review) but 8 further modules under `tests/` import `aidw.workflows.preflight` by module object, including the module's own executable spec. The move is 13 files, and the symbol list omits `RUNG_AGENTS`, `RUNG_DECLARED`, `_RUNG_ORDER`, `_stages_path`, `_is_declared` — the move is the whole module. | `grep -rln "aidw.workflows.preflight\|import preflight as" aidw/ tests/` → 13 files; `aidw/workflows/preflight.py:64-74` |
| F12 | Trap (stage-id vocabulary) | Re-adding `P0` (C8.3 removed it from `STAGE_IDS`) also needs the `### The stage ids` table's `Workflows` column row and `STAGE_IDS` itself; the entry names only "its own stage inventory". | `aidw/stage_registry.py:143-165`; `docs/specs/workflow-stages.md:42-68`; `aidw/stage_registry.py:48-50` |
| F13 | Contract nuance (Gate impact) | A sixth registry name does **not** make `chain-contract.md` §3.1's `workflow`-step row false (the step still dispatches five); it needs disambiguating wording at most. Four further "five workflows" phrases in the same document stay true and must not be swept. | `docs/specs/chain-contract.md:28,98,261,296,309`; `docs/specs/workflow-stages.md:610` |

## 3. Premises verified

| Claim | Verdict | Evidence |
|---|---|---|
| One entry matches `C8.4`, unticked | ✓ | `uv run aidw tasks --phase 07` → `[ ] 07 C8 C8.4 …`; `docs/tasks/07 - Configurable chains.md:297` |
| Parser not collapsed | ✓ | run of the guard: `205 tasks, none collapsed` |
| Roadmap format valid | ✓ | `uv run aidw tasks --validate` → no output |
| All predecessors ticked (C1.1 … C8.3) | ✓ | `aidw tasks --phase 07` shows every earlier row `[x]`; dry run line 2 |
| Every cited section exists and is non-empty | ✓ | dry run line 3; read §8.1 (`docs/specs/04-workflows.md:10`), §13 (`docs/specs/06-configuration.md:169`), §9 (`docs/specs/05-run-state.md:1`), §3.1 (`docs/specs/chain-contract.md:20-40`), `docs/specs/workflow-stages.md`, `docs/specs/08-decisions.md` §17 |
| `§8.7` exists, so `§8.8` is the next free subsection | ✓ | `docs/specs/04-workflows.md:807` (`### 8.7 aidw assess — planned, not implemented`) |
| §8.1 carries no `P0` after C8.3 | ✓ | `grep -n P0 docs/specs/04-workflows.md` → none |
| `git.add_worktree` exists and returns `None` for an already-checked-out branch | ✓ | `aidw/git.py:319` `def add_worktree(repo, branch, *, base_branch="main") -> Path \| None` |
| The shared ladder symbols exist as named | ✓ | `aidw/workflows/preflight.py:64` `RUNG_CONFIG`, `:65` `RUNG_STAGE_LIST`, `:80` `WarningsHook`, `:83` `PreflightResult`, `:128` `run_preflight` |
| `_preflight_report_gaps`, `_requires_preflight`, `_preflight_report_rung` exist | ✓ | `aidw/workflows/prompt.py:1557`, `:3690`, `:3702` |
| `_cited_specs` is the single enumerator the coverage labels come from | ✓ | `aidw/workflows/prompt.py:893-927`, `:1598` (`cited_labels`) |
| The report's run id is minted, not `<planned>` | ✓ | `aidw/state.py:114` `new_run_id(label, workflow)` |
| `require_preflight: true` in this repo's own config | ✓ | `docs/aidw/config.yaml:19`; dry-run line 4 |
| `chain_wiring.WORKFLOWS` is a 5-key map; `DEFAULTS` has 5 keys | ✓ | `aidw/chain_wiring.py:30-37`; `aidw/stage_registry.py:919-927` |
| Branch name is the task branch suffixed `-preflight`, derived from `branch_pattern` | ✓ | `docs/specs/target-repo-config.md:159,327` (`{phase}-{task}`); `git worktree list` shows `07-C8.4-preflight` and `08-MR1.1-preflight` |
| `REQUIRED_PROMPTS` already names `preflight.md` | ✓ | `aidw/inventory.py:48` |
| A copy under `prompts/` must not name `.pi/` | ✓ | `aidw/inventory.py:82` `FOREIGN_PREFIX = ".pi/prompts"`, enforced at `:247-250` |
| Next free §17 row is `Z81`; the entry hardcodes no `Z` | ✓ | max existing row `Z80` (`docs/specs/08-decisions.md:164`); entry text contains no `Z<n>` |
| No `preflight` command exists yet | ✓ | `uv run aidw --help` Commands block: `prompt`, `implement`, `review`, `fix`, `approve-followups`, `run`, … no `preflight` |
| `07-quality.md` and §19 carry real "five" counts | ✓ | `docs/specs/07-quality.md:68`; `docs/specs/09-risks-and-acceptance.md:55` |
| `tests/test_workflow_stages_doc.py` requires one inventory heading per `DEFAULTS` key | ✓ | `tests/test_workflow_stages_doc.py:273-280` |
| Owner settled "the PR is the approval, not a gate" | ✓ | entry Notes: "owner-settled 2026-12-06" |

## 4. What AIDW's own preflight said

Branch `07-C8.4-preflight`, clean tree (`git status --short` empty), base commit `c283017`.
Worktrees: `main` @ `c283017`, `07-C8.3` @ `5b7d9c4`, `07-C8.4-preflight` @ `c283017`,
`08-MR1.1-preflight` @ `db765b1`, plus the bare repo. **No task worktree or branch `07-C8.4`
exists yet**, so a real run would create one.

`uv run aidw prompt 07 C8 C8.4 --dry-run --no-fetch` (exit 0):

```text
[dry-run] a real run requires the base branch `main` (currently `07-C8.4-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C8.4`.
[dry-run] `require_preflight` is true: a real run requires the committed report `docs/implementation-results/07-C8.4/preflight-report.md` (produced with the human-run `pi -p` over `.pi/prompts/task-preflight.md`), refuses exit 2 when it is absent, and never writes one.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
branch-setup (planned): worktree add -b 07-C8.4 /Users/phil/software-projects/aidt-workspace/07-C8.4 main
task:   Give the preflight its own command, its own branch and its own PR, and let that PR be the approval
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

No refusal: not exit 2, 3 or 4. Line 4 is itself the evidence for F1 — it names
`preflight-report.md` and the `.pi/` diagnostic as the same producer, which is the pair that cannot
both hold. A real run from this branch would refuse exit 4 on the base branch first; the
`require_preflight` line would then refuse exit 2 absent a `preflight-report.md`.

## 5. Proposed entry replacement (proposal only — not applied)

Applied on this branch (see `## Decision`): `docs/tasks/07 - Configurable chains.md:298` (`- Done when:`), four surgical replacements:

- `with its own run record, --dry-run, --resume, worktree lock and exit codes 0/1/2/3` →
  `with its own run record, --dry-run, --resume, worktree lock and exit codes 0/1/2/3/4 (4 carries the branch-setup refusals §8.1 already owns for the five)`
- `its ladder is the shared one (`aidw.workflows.preflight.run_preflight` plus the roadmap and citation readers extracted from `prompt`, never a second copy, Z23(b))` →
  `its ladder is the shared one, and the shared ladder is the whole of the current `aidw/workflows/preflight.py` moved to `aidw/workflows/ladder.py` — `run_preflight`, `PreflightResult`, the four rung constants and `_RUNG_ORDER`, `WarningsHook`, `_stages_path`, `_is_declared` — together with the roadmap and citation readers extracted from `prompt` (`_cited_specs`, `_citation_tokens`, `_done_when_block`, `_declared_preflight_verdict`, `preflight_report_rel`, `_preflight_report_gaps` and the `PREFLIGHT_*` constants), never a second copy (Z23(b));`
- `the spec prose that counts the operators (`01-overview.md` §1, `07-quality.md`, `09-risks-and-acceptance.md` §19) moved from five to six` →
  `§1's workflow-group table gains the `aidw preflight` row (it carries no count), and `07-quality.md`'s and `09-risks-and-acceptance.md` §19 item 10's five-to-six counts move with it, while §18's unrelated "five" (the `CONVENTIONS_PROMPTS` set) is left alone`
- `added to the stage context AIDW appends and to the report-only write rule` (the prompt-copy clause) →
  `added to the stage context AIDW appends, to the report-only write rule, and to the report grammar `_preflight_report_gaps` validates — the bare `Verdict:` line, `### <n>.` decisions carrying `Options:`/`Recommended default:`/`Pin:`/`Costs:`, and `## Coverage` last — writing `preflight-report.md` and never `preflight.md``

`docs/tasks/07 - Configurable chains.md:299` (`- Deliverable:`): add
`aidw/workflows/ladder.py`, `aidw/workflows/citations.py`, `aidw/workflows/prompt.py`, the four
other workflow modules (import sites only), the `stage_registry.py` note, and
`tests/test_target_repo_config_doc.py`; and delete `§8.1's `P0` reference and` (already gone).

`docs/tasks/07 - Configurable chains.md:300` (`- Tests:`): add the repo-config-doc pin
(`tests/test_target_repo_config_doc.py:626`'s `set(DEFAULTS)` equality, comment rewritten) and
`tests/test_preflight.py`'s import relocation.

Route: `docs/tasks/*.md` is `I7`'s byte-exclusive postcondition (Z13), so the roadmap normally
takes this correction through `aidw run`'s `update-roadmap` stage or the owner's own edit. The
owner directed the edit on 2026-12-06 and it is applied on this branch.

## 6. Proposed amendment text (offer, not applied)

**(a)** `docs/specs/04-workflows.md`, the new §8.8 — must state the report's grammar and name,
not inherit them:

> The workflow's one agent stage writes the entry's `preflight-report` —
> `<paths.implementation_results_dir>/<phase>-<task>/preflight-report.md`, never
> `preflight.md` (Z80(e)) — and the report must satisfy `_preflight_report_gaps`' grammar
> unchanged (§8.1): a bare `Verdict:` declaration in `READY` / `NEEDS A DECISION FIRST` /
> `BLOCKED`, numbered `### <n>.` decisions each carrying `Options:`, `Recommended default:`, a
> backticked `Pin:` and `Costs:`, and a `## Coverage` section last whose fragments reproduce the
> entry's `Done when` block byte for byte. The workflow and `aidw prompt`'s rung read that one
> grammar, so a `READY` report the one producer can write is a `READY` report the other can
> validate.

**(b)** `docs/specs/08-decisions.md` §17, new row `Z81`, recording: the sixth registry name and
the "six registry names, five chain-dispatchable" invariant; the branch-and-PR-is-the-approval
decision; the widened Python-owned path set at the single commit point; `--resume` re-validating
without Pi; and — the decision this preflight could not make — which report grammar survives the
prompt replacement, plus the report name for new runs.

**(c)** `docs/specs/06-configuration.md` §13, one added bullet:

> A Python commit point may widen its owned path set but never its committer: this run's single
> commit carries the reviewed prompt, and `aidw preflight`'s carries exactly the preflight
> report, the roadmap phase file and the spec files the report's own `## Coverage` dispositions
> cite — nothing else, and any other dirty path is an exit-3 refusal so AIDW never commits a path
> it cannot attribute to the report.

## 7. What the prompt must carry

- **Non-goal:** do not copy `.pi/prompts/task-preflight.md` literally. Its content is the source;
  its report shape and its artifact name are not. The report grammar is
  `aidw/workflows/prompt.py`'s (`PREFLIGHT_DECISION_FIELDS`, `_COVERAGE_HEADING`), and the name is
  `PREFLIGHT_REPORT_NAME`.
- **Both halves of the move:** the ladder module is renamed so `aidw/workflows/preflight.py` is
  free; the five `aidw/` importers and the eight `tests/` importers move in the same change;
  `tests/test_preflight.py` is the moved module's executable spec.
- **`PREFLIGHT_PRODUCER` must be re-pointed in the same change**
  (`aidw/workflows/prompt.py:1278`), or `aidw prompt`'s exit-2 message names a file this task
  deletes.
- **The count sweep is enumerated, not global:** `docs/specs/07-quality.md:68` and
  `docs/specs/09-risks-and-acceptance.md:55` move to six; `09-…:21` (CONVENTIONS_PROMPTS),
  `chain-contract.md:28/98/261/296/309` and `workflow-stages.md:610` keep "five" — the chain
  `workflow` step still dispatches five.
- **Exit 4 exists** for the dirty/leftover-worktree refusals and for a live peer's lock; the
  workflow's code set is 0/1/2/3/4.
- **`P0` returns to two vocabularies**, not one: the new workflow's stage inventory *and*
  `STAGE_IDS` plus `docs/specs/workflow-stages.md:42`'s ids table.
- **Two prompts, one home:** `.pi/prompts/task-preflight.md` is deleted, so
  `docs/specs/model-evals.md:52` and `:85` both move, and `README.md:272`'s producer line moves
  with `PREFLIGHT_PRODUCER`.
- **Chain surface unchanged:** `chain_wiring.WORKFLOWS` stays five keys; the two equality pins
  (`tests/test_chain_registry.py:1296,2194`) become subset assertions, and
  `tests/test_target_repo_config_doc.py:626` moves to six.
- **Tests:** fake the argv/plan, `--dry-run` is the integration seam, `GIT_IDENTITY` from
  `tests/conftest.py`, no real Pi; a `gh` failure must leave the commit made and the PR
  uncreated (asserted, not assumed).

## 8. What I did not check

- No gate was run (`uv sync --frozen`, pytest, `aidw doctor`, `aidw agents validate --strict`,
  `aidw prompts check`): no finding needed it, and none may be claimed without the command's
  output.
- No real Pi invocation, no `aidw <workflow>` without `--dry-run`, no `aidw exec`; the rung's
  live behaviour was not re-derived (it would need a report to exist).
- No `gh` read: PR #256 / `db765b1` (the entry's "sixteen reports merged before their task ran")
  is taken from the entry, unverified against GitHub; the local count of `preflight.md` reports
  under `docs/implementation-results/` is 15 plus 07-C8.3's `preflight-report.md` — "sixteen" is
  arithmetic the entry makes, not one I confirmed.
- `--no-fetch` was passed, so origin state is unread and `origin/main` freshness was not a
  questioned premise.
- I did not audit the four other workflows' suites for collateral re-baselines from the ladder
  rename beyond counting the importers, and I did not trace `aidw/doctor.py`'s
  `sorted(stage_registry.DEFAULTS)` loop for a sixth-name effect beyond noting it is read-only.
- No focus argument was supplied, so no `--deep` pass; absence claims beyond those listed in §3
  were not exhaustively swept.

## Decision

Settled by the owner on 2026-12-06, after the three questions §10 asked. All three recommendations
were accepted as written (A / A / A). The verdict line above is unchanged — it describes the tree
this pass judged — and it clears when this branch is merged and the entry is re-preflighted.

### 1. The report contract survives the prompt replacement — **A**

The sixth workflow's prompt is a re-expression, not a byte-copy: `prompts/preflight.md` keeps the
shipped grammar (bare `Verdict:`, `### <n>.` decisions with `Options:` / `Recommended default:` /
`Pin:` / `Costs:`, `## Coverage` last) and the shipped name `preflight-report.md`.

- **Chosen: A**, on the evidence that the checker is read by `aidw prompt`'s rung and by this
  workflow's own `--resume`, and that the grammar is pinned by shipped code and two settled rows
  (`aidw/workflows/prompt.py:1286,1303,1557`; Z61; Z80 "readers kept").
- **Rejected: B** — adopt the diagnostic's eight-item stream and relax `_preflight_report_gaps`.
  It would withdraw the "a silently dropped seam is impossible" guarantee Z61 exists for and
  re-baseline the checker's byte-exactness property.
- **Applied to:** `docs/specs/04-workflows.md` §8.8 (the report-contract bullet) and the entry's
  prompt-copy clause.

### 2. The readers get their own module — **A**

The four-rung ladder moves unchanged to `aidw/workflows/ladder.py`; the roadmap and citation
readers move to `aidw/workflows/citations.py`; `prompt` and the new workflow import both.

- **Chosen: A**, because the ladder's purity is documented and asserted today
  (`aidw/workflows/preflight.py:26-29`), and `_preflight_report_gaps` is a report checker rather
  than a config rung.
- **Rejected: B** — folding the readers into `ladder.py`, which would give one module two failure
  surfaces and break its stated purity contract.
- **Applied to:** `docs/specs/04-workflows.md` §8.8 (the shared-ladder bullet) and the entry's
  ladder clause and Deliverable.

### 3. §13 states the widened owned path set — **A**

One added §13 bullet names Python's `preflight` commit as a third committer class with an
enumerated path set and an exit-3 refusal for anything else.

- **Chosen: A**, because §8.1 already points at §13 for the single commit point
  (`docs/specs/04-workflows.md:141`) and §13 is where the `git add -A` owners are counted
  (`docs/specs/06-configuration.md:180-190`).
- **Rejected: B** — workflow-local only in §8.8, which would leave the entry's Deliverable line for
  §13 dead and split "who may commit what" across two sections.
- **Applied to:** `docs/specs/06-configuration.md` §13 (the new bullet).

### Texts applied on this branch

- `docs/specs/04-workflows.md`: new `### 8.8 aidw preflight <phase> <epic> <task>` after §8.7,
  marked "specified by 07-C8.4; not implemented", carrying the flow, the branch/worktree rule, the
  shared-ladder rule with both module homes, the report contract verbatim as proposed, the exit
  codes 0/1/2/3/4, the commit-set rule, the `--resume` rule, `--dry-run`, and the
  chain-non-dispatchability note.
- `docs/specs/08-decisions.md` §17: new row **Z81** recording the sixth workflow, the PR-as-approval
  decision, the three decisions above, and the gate impact. No existing row was renumbered or
  folded into.
- `docs/specs/06-configuration.md` §13: the added owned-path bullet, as proposed.
- `docs/tasks/07 - Configurable chains.md`: the four Done-when replacements, the Deliverable and
  Tests additions, and the Notes' gate-impact sentence — all as proposed in §5 above.

Nothing else was written: no implementation of C8.4, no tick, no `build-results.md`, no change to
`aidw/` or `prompts/`.

### Gate evidence (all five, run on this branch, 2026-12-06)

| Gate | Command | Result |
|---|---|---|
| sync | `uv sync --frozen` | `Checked 19 packages in 10ms` |
| suite | `uv run --frozen pytest` | `3345 passed in 65.60s (0:01:05)` |
| doctor | `uv run aidw doctor` | exit 0 — `26 checks: 0 failed, 2 warning(s)` (dirty working tree before the commit; missing `.mcp.json`, pre-existing) |
| agents | `uv run aidw agents validate --strict` | `12 agent config(s): 0 error(s), 0 warning(s)` |
| prompts | `uv run aidw prompts check` | `resolved repo prompts: 0 error(s), 0 warning(s)` |

The first suite run after the edits failed **two** drift checks, both caused by the new Z81 row:
`tests/test_design_doc.py::test_design_has_no_legacy_root_or_prompt_source_markers` (the design
must not spell the `.pi/prompts/` path — the row now says "the `task-preflight.md` human
diagnostic", as Z80 and Z45 do) and
`tests/test_specs_layout.py::test_no_citation_group_is_left_without_its_path`
(`docs/specs/04-workflows.md §8.1, §8.8` reads as one citation; the row now cites §8.8 alone and
names §8.1 in its prose). Both are fixed and the suite is green.

## Note on this report's own artifact

This file is `preflight.md`, as the human-run diagnostic prescribes. The rung C8.3 shipped
requires `preflight-report.md` in `_preflight_report_gaps`' grammar, so **this report does not
satisfy that rung** — neither by name nor by grammar (it has no `## Coverage` section and no
numbered decisions). That mismatch is finding F1, and it is why merging this report alone will
not unlock `aidw prompt 07 C8 C8.4`.
