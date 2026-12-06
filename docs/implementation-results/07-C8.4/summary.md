# Implementation Summary — 07-C8.4: Give the preflight its own command, branch and PR

## 1. The problem it was solving

The preflight report is the settled evidence a human produces and commits behind a pull
request before a task runs. Before this change that work had no command of its own: a human
ran the `.pi/prompts/task-preflight.md` diagnostic, while `aidw prompt` only *read* the
resulting report through the `require_preflight` rung that shipped with C8.3. That left the
producer outside the toolkit — a Pi prompt under `.pi/`, which AIDT never reads as a source of
truth — and it named `preflight.md`, a basename that collides with the sixteen historical
reports and so cannot resolve uniquely through a roadmap `<NAME>.md` token. There was also no
workflow that carried the report onto the base branch on its own `<phase>-<task>-preflight`
branch, the way this repository has always practised it.

That mattered because C8.2's in-run `P0` stage had been the alternative, and the owner's settled
decision (Z81) replaced it with a branch-and-PR workflow: the report should reach the base
branch as a reviewable artefact, not as a stage buried inside a task run. The task also had to
implement a spec rather than invent one — §8.8, §13 and Z81 already landed on the base branch
through this task's own preflight PR.

## 2. The core idea

The central decision was to make `preflight` a *sixth workflow* with its own command, its own
branch and its own PR, and to let that merged PR *be* the approval — no gate, no approval
record. Everything else followed from taking that shape. Because the workflow now needs the
`preflight` module name, the existing shared ladder had to move rather than be copied. Because
both `prompt` and the new workflow run the same base-branch fetch-and-refuse, that helper and
the roadmap/citation readers had to be extracted to one shared home. And because there is no
gate to catch a bad commit, the commit set had to be defined by an *owned path set* instead.

The alternatives the recorded material names make the choice visible. The ladder could have
been copied — rejected, because two modules named `preflight` is exactly the drift the
one-owner rule (Z23(b)) exists to prevent. A gate could have been added on the report —
rejected, because it would ask the same human the same question twice and still have to wait for
a merge. A chain step could have been added — rejected, because a chain holds no step that waits
for a merge, so a `workflow: preflight` step could only produce a guaranteed exit 2 at the next
step.

## 3. What was built, piece by piece

**The module split that made room for the workflow.** The whole of the old
`aidw/workflows/preflight.py` — the four-rung ladder (`run_preflight`, `PreflightResult`, the
`RUNG_*` constants, `_RUNG_ORDER`, `WarningsHook`, `_stages_path`, `_is_declared`) — moved
unchanged to `aidw/workflows/ladder.py`, with all thirteen importers (five `aidw/` modules and
eight `tests/` modules) moved in the same change and no re-export shim left behind. The move
matters beyond naming: it keeps one definition of the ladder, so the new workflow refuses on a
broken config, an invalid declared stage list or a failing agent check exactly as the five
existing workflows do, with no behavioural drift between them.

**A shared reader module for the facts both workflows read.** The roadmap and citation readers —
`_cited_specs`, `_citation_tokens`, `_done_when_block`, `preflight_report_rel`,
`_declared_preflight_verdict`, `_preflight_report_gaps`, the `PREFLIGHT_*` report constants
(except `PREFLIGHT_PRODUCER`), `COVERAGE_BREAK`, `_coverage_*`, `_report_decisions`,
`_spec_feasibility_gaps`, `_refuse_spec_gaps`, the `_LocatedDoc`/`_CitedSpec` locators and
their transitive helpers — now live in `aidw/workflows/citations.py`, together with `REMOTE`,
`EXIT_REFUSED = 4` and the single shared `_verify_base_branch`. The direction is one-way:
`prompt` imports from `citations` and re-exports the names its staying code and its tests still
name, never the reverse. That is what makes the two workflows' fetch refusals impossible to
drift apart — one definition, two importers. `_requires_preflight`, `_preflight_report_rung` and
the rung's own refusals stayed in `prompt`, because they are the rung, not shared readers.

**The workflow itself.** `aidw/workflows/preflight.py` is new and does the visible work: run the
shared ladder, read the roadmap entry and the cited-spec gaps, fetch and refuse a stale base
through the shared helper, then create or reuse the `<phase>-<task>-preflight` worktree via
`aidw/git.py:add_worktree`. A clean existing worktree is reused; a dirty one or a leftover
branch refuses at exit 4 with the two recovery commands §8.1 already prints. Inside that
worktree the one core stage `P0` writes
`<implementation_results_dir>/<phase>-<task>/preflight-report.md` and nothing else. The flag
surface is exactly `--dry-run`, `--resume` and `--strict`; `--strict` joined for parity with the
five, whose ladder refusal is `errors or (strict and warnings)`. Deliberately absent are
`--no-fetch` (this workflow's fetch-and-refuse is unconditional), `--allow-incomplete-prereqs`
(this flow has no unticked-predecessor rung), the gate and loop flags, `--pr` and
`--parallel`/`--force-model`.

**The commit, push and PR.** One Python commit carries exactly the report, the roadmap phase
file and every spec file the report's own `## Coverage` dispositions cite — the owned path set
widens, the committer does not. Any other dirty path is an exit-3 refusal, so AIDW never commits
a path it cannot attribute to the report (§13). Push follows, then a single `gh pr create`
naming the derived head and base; a `gh` failure fails the run with the commit already made, and
nothing ever merges.

**`--resume` and the answer check.** `--resume` re-validates and never re-invokes Pi. It
re-reads the report, re-runs `_preflight_report_gaps` and the verdict read, and on `READY`
commits, pushes and updates the PR; a non-`READY` verdict leaves the worktree dirty and the run
`blocked` at exit 3 naming the report (and, for `BLOCKED`, the roadmap split). On top of the
verdict, `--resume` requires the report's `## Decision` section to carry one
`- decision <n> :: <chosen option> — <one-clause rationale>` line per index `_report_decisions`
declares; a missing, duplicated, undeclared-index or delimiter-less entry, or an empty option or
rationale side, is a refusal at 3. That check lives only in re-validation, which is why the
initial run can commit an agent-written `READY` report while an edited one can never be
re-validated with nobody having answered it.

**Registration, CLI and the chain boundary.** `aidw/stage_registry.py` gains the `preflight`
`WorkflowDefinition` (one core stage `P0`, runtime name and agent `preflight`, prompt
`preflight.md`, variables phase/epic/task, no loop, no post-loop, no gate), and `"P0"` returns to
`STAGE_IDS`. `aidw/cli.py` exposes the subcommand and its flags on top of the unchanged
app-callback globals. `aidw/chain_registry.py` gains `NON_CHAIN_WORKFLOWS` plus a load-time
refusal (exit 2) for a `workflow: preflight` step, so the registry names six workflows while
`aidw run` stays five-wide; `aidw/chain_wiring.py` changed only its invariant comment.

**The prompt and the retired diagnostic.** `PREFLIGHT_PRODUCER` now reads `aidw preflight`
instead of naming the `.pi/` diagnostic this change deletes, in the same change that deletes
`.pi/prompts/task-preflight.md` — otherwise `aidw prompt`'s exit-2 message would name a file that
no longer exists. `prompts/preflight.md` was rewritten from the diagnostic's *content* into the
grammar `_preflight_report_gaps` validates: bare `Verdict:`, `### <n>.` decisions carrying
`Options:`/`Recommended default:`/`Pin:`/`Costs:`, `## Coverage` last, the `⏎` fragment marker,
and the answer line `--resume` accepts — writing `preflight-report.md`, never `preflight.md`, and
naming no `.pi/` path.

**The forced documentation and test sweeps.** A sixth registry name falsifies every "five
workflows" count in the specs, so §1's workflow-group table gained a row, `07-quality.md` and
§19 item 10 moved five→six, and `chain-contract.md`'s enumerations were disambiguated to "five
chain-dispatchable" — while the lines that describe the five *signatures* and the
`CONVENTIONS_PROMPTS` "five" correctly stayed. §14's usage block gained the `aidw preflight` line
and the README gained the command plus a re-pointed producer sentence. Pins that asserted a
five-name registry were re-baselined to subset, the refusal-table row count moved 48→49 (§3.1
17→18), and the reader reference points in the reader tests moved to `citations.`.

## 4. What it deliberately did not do

- **No gate and no approval record.** No `approve-preflight-report` gate, no protected-gate
  entry, no `gates:` key on the workflow — the merged preflight PR is the approval, an
  owner-settled decision recorded as Z81.
- **No chain step.** `aidw run` does not accept `workflow: preflight`; `chain_wiring` stays a
  five-key map. A chain holds no step that waits for a merge, so such a step could only fail at
  the next step anyway.
- **No `aidw assess` or merge-readiness work.** That belongs to Phase 08, and C8.3's
  `require_preflight` key and rung stay exactly as shipped — this task satisfies that rung, it
  does not re-open it.
- **No traceability or roadmap artefacts from this stage.** The `docs/specs/08-decisions.md` §17
  implementation row (Z82) and the roadmap checkbox belong to the `update-traceability` and
  `update-roadmap` stages; the build results record that both landed in their own stages.
- **No renaming or migration of the sixteen historical `preflight.md` reports.** They keep their
  name (Z80(e)); only new reports use `preflight-report.md`, whose basename resolves uniquely.
- **No commit, push or PR from the recording stage.** Delivery is the `/pr` stage's job.

Two omissions are worth naming so they are not mistaken for oversight. First, a **deviation**
recorded in the build results: `aidw/chain_registry.py` changed even though the requirement text
said `chain_wiring` stays the only chain file. The exit-2 load refusal the same requirement asks
for needs a refusal site, and it landed there as `NON_CHAIN_WORKFLOWS` plus a `_parse_workflow`
issue — which in turn forced the `chain-contract.md` refusal-table row and the test re-baselines;
Z82 records each as forced rather than chosen. Second, `docs/specs/04-workflows.md` is *not*
modified by this branch: §8.8 landed on the base branch through this task's own preflight PR, so
only the Gate-impact sweeps are in this change set.

## 5. Verification

The run is green at tree `86c5fb0851b3`, with one honest exception. The full suite passed —
`3376 passed in 55.01s` — but that row is a *reused* gate outcome, not a fresh invocation: the
recorded line is `gate 'suite' passed for tree 86c5fb0851b3 at 2026-12-06T20:22:14Z by stage
'update-traceability'` for the same command and ignore scope, which `aidw gate run suite`
re-confirmed for this stage without re-running. The build results name that origin in the row, so
the summary cites it the same way. The six-file task gate did run here and passed: `268 passed in
3.67s` through gate `smoke`, covering `tests/test_preflight_workflow.py` plus the five contract
suites, and the full-suite and smoke rows are consistent about the same tree.

The remaining top-level gates passed as recorded. `uv sync --frozen` reported `Checked 19
packages in 1ms` with `uv.lock` untouched. `uv run --frozen aidw doctor` gave `26 checks: 0
failed, 2 warning(s)` — the warnings being a dirty working tree and a missing `.mcp.json`.
`aidw agents validate --strict` gave 12 configs with 0 errors and 0 warnings, `aidw prompts check`
gave 0 errors and 0 warnings, and `git diff --check` exited 0 with no output. Lint and build are
recorded as `➖` not applicable, not as passes: this repo configures no linter, formatter or
type-checker, and `uv build` is not one of its gate commands.

Three further checks passed. `aidw run --list` exited 0 and still lists only `task-to-pr`,
`review-and-fix` and `prompt-to-fix`, with no `preflight` chain. A chain declaring `workflow:
preflight` is refused at load with exit 2 naming the reason, observed through the green
`test_workflow_preflight_is_refused_at_load_naming_the_reason` and the chain suites inside the
suite and smoke runs — the build results note that no standalone CLI command exercises it without
a scratch target config, so it is not separately reproduced. And the prompt home is clean: `grep
-rn '\.pi/' prompts/` returns nothing, `.pi/prompts/task-preflight.md` is absent,
`aidw/inventory.py` still lists `preflight.md`, and `aidw prompts check` is green.

One task-prompt gate is **unverified**, and it is recorded that way rather than rounded to a pass:
`aidw preflight 08 MR1 MR1.1 --dry-run`. Its plan output was correct — `[dry-run] no
cited-spec-section problems for 'MR1.1'`, `[dry-run] a real run will fetch and verify the base
branch against 'origin/main'`, `branch-setup (planned): worktree add -b 08-MR1.1-preflight …
main` — no gate line appeared, and nothing was written: no report under
`docs/implementation-results/08-MR1.1/` (which still holds only the historical `preflight.md`),
and no new branch or worktree, since `08-MR1.1-preflight` predates this run from PR #256. But the
process exited **4**, refusing on the one-run-per-worktree lock
`…/locks/07-C8.4-88fced59….lock` held by this very recording run (`aidw/lock.py`, §19 item 8).
Exit 0 could not be observed from inside a run that holds that lock, so the build results do not
claim it — and the cause is that lock, not a planning defect; it was not worked around, because
the recording stage does not touch run state or worktrees.

Finally, the build results record that they supersede an earlier recording on a different tree
(`99c82d070bb0`) whose suite was red with two `test_preflight_workflow.py` failures. That earlier
content no longer exists: the implementation changed afterwards and the later stages recorded
`3376 passed` on tree `86c5fb0851b3`, which this run re-gated rather than carrying the stale
failure forward. This summary therefore describes the current tree only, and asserts nothing
about how or when that earlier failure was resolved beyond what the build results state.
