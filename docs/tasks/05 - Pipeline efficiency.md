# Phase 05: Pipeline efficiency

Corrections and cost-control for the workflow chains, derived from a transcript-level audit of
Mythical Forge's last ten AIDW runs (implement / review / fix). Each task is a deliberate,
self-contained improvement, authorable through the toolkit itself. Ordering below is the
suggested implementation order; the roadmap has no dependency graph, so prerequisites are
named in each entry's `Notes`.

```bash
uv run aidw tasks --phase 05
uv run aidw prompt 05 P1 P1.1     # then implement, test, review, PR
```

Parser guard (run after any edit to this file — a missing period after the task id silently
collapses every id and breaks `aidw prompt`):

```bash
uv run python -c 'import pathlib; from aidw.roadmap import load_tasks; t=load_tasks(pathlib.Path("docs/tasks"), "[0-9]* - *.md"); assert t, "no tasks parsed"; bad=[x.task for x in t if "." not in x.task]; assert not bad, f"MISPARSE: {bad}"; print(f"{len(t)} tasks, none collapsed")'
```

The gates every task must keep green (from the repo AGENTS.md, quoted not re-defined):

```bash
uv sync --frozen
uv run --frozen pytest
uv run aidw doctor
uv run aidw agents validate --strict
uv run aidw prompts check
```

## Epic P1: Fix-loop delivery (commit, push, issue integrity)

The `fix` workflow deliberately never commits (docs/specs/04-workflows.md §8.4, docs/specs/06-configuration.md §13), so its fixes and the
shared `I7` roadmap tick stay uncommitted in the PR-head worktree and never reach the PR —
while its stages close the follow-up issues as `Status: fixed`. On PR #300 this left one fix
commit unpushed, two fixes uncommitted, and all three follow-up issues closed. This epic makes
`fix` land its work and keeps "issue closed" truthful.

- [x] **P1.1. Add a commit-and-push stage to `aidw fix`** (docs/specs/04-workflows.md §8.4, docs/specs/06-configuration.md §13, docs/specs/08-decisions.md §17)
  - Done when: a `fix` run whose loop closed at least one issue ends with a new core stage that commits the accumulated change set (the fixes plus the `I7` roadmap tick) and pushes it to the PR head branch; the run records the pushed head SHA in `state.pr`; a stage that cannot commit or push fails the run (exit non-zero) with a message naming the PR and branch instead of succeeding silently; `--dry-run` plans the stage exactly once, after `I7`, and evaluates no evidence; the §8.4 sentence "The edit stays uncommitted: no stage of `fix` commits (§13)" and the §13 clause it cites are reversed, recorded as decision Z9; and the five gates above are green.
  - Deliverable: a new retained core stage id (e.g. `F5 commit-and-push`) in `aidw/stage_registry.py` and `aidw/workflows/fix.py` (emitted from the `post_loop` half, after `I7`); a prompt `prompts/fix-commit.md` plus its `REQUIRED_PROMPTS` entry in `aidw/inventory.py`; docs/specs/04-workflows.md §8.4, docs/specs/06-configuration.md §13, docs/specs/08-decisions.md §17 (row Z9); `docs/specs/workflow-stages.md`; the `aidw fix` block in `README.md`; and the tests below.
  - Tests: `tests/test_fix_workflow.py`, `tests/test_stage_registry.py`, `tests/test_plan_stages.py`, `tests/test_inventory.py`, `tests/test_design_doc.py`, `tests/test_workflow_stages_doc.py`.
  - Notes: Model the stage on `implement`'s `I6 pr`, which is the only stage that commits there. The stage must resolve the PR-head branch from the located worktree (decision K1), push that branch, and treat "nothing to commit and no issue closed" as a successful no-op rather than a failure. The Z9 row also records P1.2's close-after-push ordering — one reversal, one decision row.

- [x] **P1.2. Close a follow-up issue only after its fix is pushed** (docs/specs/04-workflows.md §8.4, docs/specs/03-gates-and-prompts.md §7.2)
  - Done when: in a `fix` run, an issue's `Status: fixed` comment and close happen only after the P1.1 commit stage has pushed a tree containing that fix; when the push fails or the commit stage is absent, the issue stays open (or is reopened) and the run fails instead of reporting it fixed; `prompts/fix-next-review-followup.md` no longer instructs the fixer to close the issue in-stage, deferring the close to the commit stage; `review_followup.py` supports that deferred close; docs/specs/04-workflows.md §8.4 is updated; and the five gates above are green.
  - Deliverable: `prompts/fix-next-review-followup.md` (rework its section 7 "Mark the issue fixed and close it"), `prompts/scripts/review-followup/review_followup.py` (deferred-close support: the `close` subcommand and one close tail shared with `fixed`) with its pure guards in `prompts/scripts/review-followup/logic.py` (`COMMANDS`, `close_plan`) and the command list in the script `README.md`, `aidw/workflows/fix.py` (the post-push close loop), `aidw/stage_registry.py` (F1's `{closing_body}` variable), `agents/fixer/AGENTS.md` (the in-stage close removed at its source), docs/specs/04-workflows.md §8.4, docs/specs/08-decisions.md §17 (row Z9, created by P1.1), `docs/specs/workflow-stages.md`, and the tests below.
  - Tests: `tests/test_fix_workflow.py` (the close-after-push ordering and its fail-closed paths), the `prompts/scripts/review-followup/tests` suite (`test_logic.py` for `close_plan`, the new `test_close.py` for the `close` command), the re-baselined pins `tests/test_design_doc.py`, `tests/test_plan_stages.py`, `tests/test_stage_registry.py` and `tests/test_prompt_neutrality.py`, and the `docs/specs/workflow-stages.md` drift check `tests/test_workflow_stages_doc.py`.
  - Notes: Depends on P1.1. Recorded under Z9 (P1.1), not a new decision: close-after-push is the commit stage's postcondition, not a separate reversal. Preserve the exact-marker semantics: `Status: in progress` / `Status: fixed` are availability checks that match the literal string, so the close must still post the same marker, just later. Keep one issue closed per fix so a batch failure cannot strand an issue half-closed.

## Epic Q1: Tester feedback (failures stop the run)

The `test` stage (I2) reports an in-scope `Fail` against acceptance criteria, but `implement`
still runs `I6 pr` and opens the PR; the reviewer then re-finds the same defects and the fix
loop re-fixes them (one defect was found independently by the tester, the reviewer and the
fixer in one task). This epic makes an in-scope tester `Fail` stop the run before the PR.

- [x] **Q1.1. Withhold the PR when the tester's in-scope verdict is `Fail`** (docs/specs/04-workflows.md §8.2)
  - Done when: `implement` does not run `I6 pr` (and opens no PR) when the `I2 test` stage's final message reports `Fail` for any in-scope acceptance criterion, and the run records a stop naming the failing criteria; `Unverified` criteria, out-of-scope criteria and pre-existing failures the tester already separated do not stop the run; the workflow (not the agent) parses the verdict and decides, the way §8.3 parses `R1`'s verdict; docs/specs/04-workflows.md §8.2 is updated and the decision recorded as Z10; and the five gates above are green.
  - Deliverable: `aidw/workflows/implement.py` (a verdict gate before `I6`), a machine-parseable verdict block in `prompts/test.md`, docs/specs/04-workflows.md §8.2, docs/specs/08-decisions.md §17 (row Z10), and the tests below.
  - Tests: `tests/test_implement_workflow.py`, `tests/test_design_doc.py`.
  - Notes: The tester prompt already separates "real defect" from "pre-existing / unrelated" (docs/specs/04-workflows.md §8.2's I2 description); the gate must key on the in-scope criteria only, so an unrelated flaky failure (observed: a Jest `SIGSEGV` in an untouched package) does not withhold a legitimate PR. Reuse the §8.3 verdict-parse pattern rather than inventing a new one.

## Epic S1: Stage cost control (skip documentation stages when nothing changed)

`I3 update-traceability` and `I4 update-architecture` are repo-optional but, when present, run
unconditionally. In the audited runs they consumed 22.6% and 26.4% of an implement run's cost
for a single roadmap checkbox and prose edits respectively. This epic adds a path-scoped stage
condition beside the existing `WHEN_EVIDENCE_GREEN`, so a repo can skip them cheaply.

- [x] **S1.1. Add a path-scoped stage condition and gate `update-traceability` (I3) on it** (docs/specs/04-workflows.md §8.2, docs/specs/06-configuration.md §12.2)
  - Done when: `aidw/stage_registry.py` gains a `WHEN_PATHS_CHANGED` condition carrying a config-declared path set (default empty, which means the stage always runs as today); the workflow evaluates it before `run_stage` (the same place `WHEN_EVIDENCE_GREEN` is evaluated) and records a `skipped` stage with the reason when the gated tree's change set touches none of the paths; `I3 update-traceability` carries it by default with a repo-overridable path set covering the rules-engine sources, `docs/rules-coverage` and the vector-matrix directories; a repo that declares no set keeps today's unconditional behaviour; docs/specs/04-workflows.md §8.2, docs/specs/06-configuration.md §12.2 are updated and the decision recorded as Z11; and the five gates above are green.
  - Deliverable: `aidw/stage_registry.py` (the condition token and the `I3` default), `aidw/runner.py` and `aidw/workflows/implement.py` (evaluation), an optional key in `aidw/config.py` surfaced through `docs/specs/target-repo-config.md`, docs/specs/04-workflows.md §8.2, docs/specs/06-configuration.md §12.2, docs/specs/08-decisions.md §17 (row Z11), and the tests below.
  - Tests: `tests/test_stage_registry.py`, `tests/test_plan_stages.py`, `tests/test_implement_workflow.py`, `tests/test_design_doc.py`.
  - Notes: The change set is the gated tree identity the `I7` condition already computes. A skip is a success, never a failure, and must leave the roadmap byte-identical — mirror `WHEN_EVIDENCE_GREEN`'s `record_skipped` shape.

- [x] **S1.2. Gate `update-architecture` (I4) on the path condition** (docs/specs/04-workflows.md §8.2, docs/specs/06-configuration.md §12.2)
  - Done when: `I4 update-architecture` skips (records `skipped` with a reason) when the gated tree's change set touches no path in the repo-declared architecture trigger set, and runs otherwise; the trigger set is repo-declared (a config key, defaulting to `docs/architecture/**` plus any diagram-input paths the repo names); when `I4` is enabled but the repo declares no trigger set, `aidw doctor` warns instead of silently running the stage unconditionally; docs/specs/04-workflows.md §8.2, docs/specs/06-configuration.md §12.2 are updated; and the five gates above are green.
  - Deliverable: `aidw/stage_registry.py` (attach the condition to `I4`), the config key and `docs/specs/target-repo-config.md`, `aidw/doctor.py` (the warning), docs/specs/04-workflows.md §8.2, docs/specs/06-configuration.md §12.2, and the tests below.
  - Tests: `tests/test_stage_registry.py`, `tests/test_plan_stages.py`, `tests/test_implement_workflow.py`, `tests/test_doctor.py` (or its equivalent).
  - Notes: Depends on S1.1's condition token. "Did the architecture change?" is repo-defined; do not invent a universal heuristic — require the repo to declare its trigger paths and warn when the set is empty.

## Epic C1: Context and gate-command economy

The rendered prompts duplicate the target `AGENTS.md` that Pi already injects as project
context, and gate commands — deliberately "never inlined" — are re-derived by every stage and
misreported as `unavailable` by the evidence bundle when the target repo uses a non-canonical
heading. This epic removes the duplication and makes gate commands resolve once, correctly.

- [x] **C1.1. Stop appending the target `AGENTS.md` to rendered prompts** (docs/specs/03-gates-and-prompts.md §7.3, docs/specs/02-architecture.md §5.5)
  - Done when: `aidw/prompts.py` no longer appends the root `AGENTS.md` body to the rendered prompt for the prompts that already receive it via Pi's project-instructions channel, while the `aidw/conventions.md` append (which Pi does not provide) is preserved; a config flag or per-prompt marker keeps the old append for a repo that needs it; docs/specs/03-gates-and-prompts.md §7.3 is updated and the decision recorded as Z12; and the five gates above are green.
  - Deliverable: `aidw/prompts.py` (`inject_repo_conventions` split), docs/specs/03-gates-and-prompts.md §7.3, docs/specs/08-decisions.md §17 (row Z12), and the tests below.
  - Tests: `tests/test_prompts.py` (or the rendering test that covers `inject_repo_conventions`), `tests/test_inventory.py`, `tests/test_design_doc.py`.
  - Notes: Observed duplication: the `impliment-task` rendered prompt was 28.5KB of which 16.9KB was `AGENTS.md`, while the system prompt already carried the same file as `project_context` (17KB). Drop the renderer's copy, not Pi's; keep the conventions channel, which the gate block (C1.2/C1.3) still reads from.

- [x] **C1.2. Resolve gate commands from the target's actual gates heading, and diagnose misses** (docs/specs/04-workflows.md §8.1, docs/specs/03-gates-and-prompts.md §7.3)
  - Done when: `_gate_block` recognises the gate section under the heading the target repo actually uses — the canonical `## Gates` plus the common `## Gate commands` alias (or a config-declared heading) — instead of degrading to `unavailable — could not be read`; when a conventions source carries a gates-like heading the parser did not recognise, `aidw doctor` (or the evidence bundle) reports it rather than silently degrading; the evidence bundle for a repo whose conventions use `## Gate commands` renders the gate commands; and the five gates above are green.
  - Deliverable: `aidw/workflows/prompt.py` (`_GATES_HEADING` / `_gates_section`), `aidw/prompts.py`, `aidw/doctor.py`, `docs/specs/target-repo-config.md`, docs/specs/04-workflows.md §8.1, and the tests below.
  - Tests: `tests/test_prompt_workflow.py`, `tests/test_doctor.py`.
  - Notes: Root cause observed in Mythical Forge: `aidw/conventions.md` uses `## Gate commands`, `_GATES_HEADING` is exactly `## Gates`, so every prompt-workflow evidence bundle reported the gate commands unavailable and the prompt reviewer could not verify the prompt's acceptance commands against the repo's real gates.

- [x] **C1.3. Inline the resolved gate commands into the stage prompts that reference them** (docs/specs/03-gates-and-prompts.md §7.3, docs/specs/04-workflows.md §8.2)
  - Done when: the stage prompts that today say "never inlined here — take them from conventions.md" (`prompts/impliment-task.md`, `prompts/test.md`, `prompts/fix-next-review-followup.md`, `prompts/record-implementation-results.md`, `prompts/code-review.md`) instead carry the target repo's resolved gate block — the exact `aidw gate run <key> <scope> -- <command>` lines from the single conventions channel — while a repo with no conventions keeps the pointer behaviour; rendering is covered by tests with no Pi model invoked; and the five gates above are green.
  - Deliverable: `aidw/prompts.py` (inject the gate block into the named prompts), the five prompt files, docs/specs/03-gates-and-prompts.md §7.3, and the tests below.
  - Tests: `tests/test_prompts.py`, `tests/test_inventory.py`, `tests/test_design_doc.py`.
  - Notes: Depends on C1.2's resolved source. This removes the per-stage re-derivation and the key/command/scope drift that defeats gate-outcome reuse (observed: ~74 gate invocations across ten runs with only ~15 reused, and the same key bound to different commands across stages).

## Epic G1: Prompt review depth

The prompt reviewer's findings are often spec gaps, which the task-fixer then papers over in
the prompt, and re-reviews approve on grep-level checks — so a spec-level defect reaches code
review and costs a fix cycle. This epic classifies findings and checks feasibility before the
expensive authoring stage.

- [x] **G1.1. Classify prompt-review findings as `spec-gap` vs `prompt-gap` and short-circuit spec-gaps** (docs/specs/04-workflows.md §8.1)
  - Done when: `prompts/task-review.md` requires every finding to carry a `Kind: spec-gap | prompt-gap` classification; a `spec-gap` finding stops the run `blocked` (exit 3) with the finding surfaced, instead of handing it to the `task-fixer`; `prompt-gap` findings flow through the existing fix/reconcile loop unchanged; the reviewer prompt forbids approving on grep-only re-reads of previously flagged sections (the cited file/section must be re-read in full); docs/specs/04-workflows.md §8.1 is updated and the decision recorded as Z13; and the five gates above are green.
  - Deliverable: `prompts/task-review.md`, `aidw/findings.py` (parse the classification), `aidw/workflows/prompt.py` (the short-circuit), `agents/task-reviewer/AGENTS.md`, docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 (row Z13), and the tests below.
  - Tests: `tests/test_findings.py`, `tests/test_prompt_workflow.py`, `tests/test_design_doc.py`.
  - Notes: The block mechanism already exists in §8.1 (the author reports `blocked:`); this adds it at the review layer so the run fails fast on a spec gap instead of burning the fix/reconcile loop "fixing" prose for a gap only the spec can close. An unclassified finding must fail closed, like §18's other malformed-verdict rules.

- [x] **G1.2. Check task feasibility before the authoring stage** (docs/specs/04-workflows.md §8.1)
  - Done when: the `prompt` workflow runs a cheap Python preflight (no Pi model) before `P1 task-prompt` that verifies the roadmap entry's cited spec sections exist and are non-empty and the task's prerequisites are ticked, and refuses (exit 2 or 3) naming the gaps instead of spending a full authoring run that later reports `blocked:`; the author-side feasibility check inside the `task-prompt` prompt remains as the semantic backstop; docs/specs/04-workflows.md §8.1 is updated; and the five gates above are green.
  - Deliverable: `aidw/workflows/prompt.py` (the preflight), docs/specs/04-workflows.md §8.1, and the tests below.
  - Tests: `tests/test_prompt_workflow.py`, `tests/test_design_doc.py`.
  - Notes: Turns a ~$0.36 blocked authoring run (observed: 04-A2 attempt 1) into a seconds-cost refusal. Scope the check to what is cheap and deterministic — file existence, section headings, tick state — never semantic completeness, which stays the author's job.

- [x] **G1.3. Resolve `Design N` citations against a repo-declared spec directory** (docs/specs/04-workflows.md §8.1, docs/specs/05-run-state.md §11, docs/specs/06-configuration.md §12, docs/specs/08-decisions.md §17)
  - Done when: with a new optional `paths.specs_dir` declared, the `Design N` citation channel resolves `N` to the one spec document numbered `N` sitting directly inside that directory (a flat scan, no recursion), comparing numbers canonically as dotted integers so a zero-padded citation and an unpadded filename are the same document while a parent number never matches a sub-numbered one, and reporting a gap when no candidate or more than one candidate exists instead of assuming a root `design.md`; the section a citation names is a `§M` token inside that citation's own window (the text after it up to the next citation token of **either** channel), every such token is enumerated and each `(document, section)` pair is checked once, and a bare citation asks only that the resolved document exist and be non-empty — the contract a bare filename ref already has; a trailing capital letter on a section number is checked against its parent section only and never fails on the letter, because a lettered sub-part is a deeper numbered heading in one spec and a plain list label in another, so no deterministic rule spans both; with `paths.specs_dir` unset the channel behaves byte-identically to today (the fixed `design.md`, the citation number as the section), so this repo's own `design.md` and every existing fixture pass unrebaselined; every gap names the resolved path and its reason, and the exit-3 refusal appends a remedy line when the cause is that no specs directory is declared and no root `design.md` exists; the `P2` evidence bundle renders the resolved path and every section the preflight checked from the same enumerator, so the bundle and the preflight cannot disagree; `aidw doctor` WARNs and never FAILs when a declared specs directory is missing, is not a directory or holds no numbered spec document, and when none is declared while no root `design.md` exists; docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §12 gain the key and §17 records the decision as Z22; and the five gates above are green.
  - Deliverable: `aidw/target_config.py` (`PathsConfig.specs_dir`, `PATH_FIELDS`), `aidw/workflows/prompt.py` (a spec-document resolver with its filename pattern, the shared citation-window enumeration in `_cited_specs`, the document-mode branch in `_spec_feasibility_gaps`, the rendering in `_render_cited_specs`, and `specs_dir` threaded into `_render_evidence_bundle` and the preflight exactly as `roadmap_dir` already is), `aidw/doctor.py` (the advisory check), `docs/specs/aidw-config.schema.json`, `docs/specs/target-repo-config.md` (the `paths.specs_dir` row and the worked-example layout), `docs/specs/roadmap-format.md` §8.1 (the channel description), docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §12, docs/specs/08-decisions.md §17 (row Z22), and the tests below.
  - Tests: `tests/test_prompt_workflow.py` (specs-mode resolution, the ambiguity gap, window enumeration, the letter suffix, the document-level citation, the unset-key byte-identity, the evidence-bundle rendering), `tests/test_target_config.py`, `tests/test_target_repo_config_doc.py`, `tests/test_doctor.py`, `tests/test_design_doc.py`, `tests/test_roadmap_format.py`.
  - Notes: Observed 2026-11-22 on Mythical Forge at toolkit 1.6.0: `aidw run prompt-to-fix 04 A A5 --yes` refused exit 3 with "Design 04 → design.md: file not found" and "Design 23.3 → design.md: file not found", while `docs/specs/Design 04 - Story Manager.md` and `docs/specs/Design 23.3 - Condition & Effect Language.md` both exist and both carry the cited sections (`## 2.`, `## 4.`, `## 6.1.`). The cause is that G1.2 took two assumptions from **this** repo's layout rather than the target's (Z19's wording is "`Design N` with no `design.md`"): the file is `<root>/design.md`, and `N` is a section number *inside* it. A target whose specs are one document per design number — the normal authored-content layout, and Mythical Forge's — fails both, so no entry can pass. Measured over Mythical Forge's 299 roadmap entries: all 45 distinct `Design N` citations resolve to exactly one `docs/specs` file, but with only the file mapping corrected 235 entries still fail, because a bare `Design 20` is then checked as a `## 20` heading — the citation names the document and the `§` that follows in the citation text names the section. With both rules applied, the same sweep over 447 citation references yields exactly 21 genuinely dangling section references and no file-mapping gap, so the corrected check both unblocks the blocked entry and starts reporting real spec defects (for example `Design 11 §5.3`, cited by 04-A4 and 04-A4.1, where Design 11's §5 has no subsections at all; `Design 22 §14`; `Design 24 §12`). Do **not** paper over the mismatch by adding a stub root `design.md` to the target repo: it would have to carry fabricated `## 4` and `## 23.3` headings, would duplicate the real specs, and would turn the preflight into a no-op. A configurable filename template was considered and rejected — the citation token and the document's filename prefix are one convention (`Design <number> - <title>.md`), and a template would be the second per-repo dialect §1/D15 forbids while still needing this same number-boundary rule. Keep the unset path byte-identical: the `READ_PATH_FILES` fixture in `tests/test_prompt_workflow.py` commits a `design.md` with non-empty `## 8.1` and `## 9` sections and pins ~30 gap strings, so specs-mode coverage is added beside it, not in place of it. Verification needs one target-side change outside this PR: add `paths.specs_dir: docs/specs` to Mythical Forge's `aidw/config.yaml`, then confirm `aidw config show` reports the new leaf with provenance `config` and `aidw prompt 04 A A5 --dry-run` prints no cited-spec note (`--dry-run` reports gaps without refusing, so it is the safe seam). Toolkit 1.5.0 predates Z19 entirely and is the stopgap for a target that is blocked before this lands. When editing this entry, remember the `Done when` block is rescanned for citation tokens: keep concrete design citations and spaced filenames in `Notes`, never in the block.

- [x] **G1.4. Resolve a citation that names a path, and report an absent file apart from an ambiguous one** (docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §14, docs/specs/08-decisions.md §17)
  - Done when: a roadmap entry may cite a document by **path** as well as by bare filename — a backticked code span whose text contains a `/` and ends in the markdown extension is one citation token resolving to exactly that repo-relative path under the target root, instead of to the span's last space-delimited segment (the tail of a filename that itself contains spaces), and the merged token scan emits the span as one non-overlapping match so a span never also yields a basename-tail token; a token with no `/` keeps today's unique-basename search, and the span's closing backtick ends the token, so the section window after it starts there and a `§N` that follows is checked inside that file; a path token that is absolute, escapes the target root through `..`, or names no file is a gap naming the path, never a fallback to a basename search; the basename search enumerates what git keeps — tracked plus untracked-but-not-ignored — so a gitignored build cache holding a second copy of a cited filename cannot turn a correct citation into an ambiguity, while the version-control and dependency directories it prunes today stay pruned; the two unlocatable causes are reported distinctly rather than both as "could not locate the cited file uniquely" — the absent message names the token and the root searched, the ambiguous one names the token and every candidate path it matched, sorted — and the `P2` evidence bundle renders the same two messages from the same enumerator, so bundle and preflight cannot disagree; the preflight stays pure, local and Pi-free, keeps exit 3 for both causes, and needs no new config key; against a target whose correct full-path citations contain spaces every entry that fails today for that reason passes, and no entry that passes today starts failing; the roadmap-format doc states the path form and both failure messages, §17 records the decision, and the five gates are green.
  - Deliverable: `aidw/workflows/prompt.py` (a path-aware citation token rule and a token scan that cannot emit overlapping tokens, `_locate_doc` gaining a path branch and the git-aware enumeration, `_cited_specs`/`_spec_feasibility_gaps` carrying the two distinct reasons, `_render_cited_specs` rendering them), `docs/specs/roadmap-format.md` §8.2 (the path form and the two messages), docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §14, docs/specs/08-decisions.md §17, and the tests below.
  - Tests: `tests/test_prompt_workflow_cited_specs.py` (a spaced path resolves to its own file; no basename-tail token survives beside it; a `§N` after a path token is checked in that document; `..` and absolute path refusals; the absent and ambiguous messages with their candidate lists; a gitignored duplicate does not create an ambiguity; the existing unset-key and bare-basename pins unchanged).
  - Notes: Found while verifying 05-G1.3 against Mythical Forge. With `paths.specs_dir` declared, 6 of 299 roadmap entries still fail the preflight and every one is this defect: four cite the Intent Parser Output Contract spec by full path and two cite the phase-3 phase file by full path, both filenames contain spaces, and the token the scan recovers is the tail segment (`Contract.md`, `Loop.md`) — names that match no file in the repo, so a correct citation is reported as "could not locate the cited file uniquely". Do **not** fix those entries by rewording: the paths are right, and a roadmap forced to avoid spaces in a spec filename is the same second per-repo dialect §1/D15 rejects for the citation format. A space-containing token rule was considered and rejected — the citation text is prose, so "longest run of path-ish characters" has no reliable end, whereas the backticked span is the delimiter the roadmap format already mandates. Also found: `_locate_doc` walks the whole tree including gitignored build caches, so an untracked copy of a filename made an otherwise unique reference ambiguous (measured: a floorplan worksheet cache holding a second `rules-engine-api.md`); enumerate what git keeps instead of what the disk holds, and note the trade-off — a cited document that is both untracked and ignored stays unlocatable, which is the correct reading of "a citation names something the repo has". Rejected: reporting both causes under one message (the single string made a correct citation look like a duplicate and cost a diagnosis round here); scoping ambiguity to candidate count alone (an absent file is the more common defect and its repair is different). **Out of scope by decision:** the `§` window rule. Z22 fixed the window to run to the next token of either channel for the `(docs/specs/05-run-state.md §11 §5.3; docs/specs/05-run-state.md §11 §5)` case, and that same rule mis-attributes a `§` that prose has moved onto a later citation; Mythical Forge had 12 such instances and they were corrected in its roadmap, not here, because narrowing the rule reintroduces the bug Z22 fixed — it needs its own task with its own evidence. Cost note: the git enumeration is one process spawn per preflight; measure it against the suite's git-spawn budget before landing rather than paying it per token. Prerequisite: 05-G1.3 for specs mode — **shipped**, G1.3 is ticked, so this is independent. Verification seam: Mythical Forge on branch `docs/aidt-g1.3-spec-citations` — after this lands, `aidw prompt 03 D D1 --dry-run` and `aidw prompt 05.5 D D2 --dry-run` report no cited-spec problems, and a sweep of all 299 entries reports none either. **Re-verified against the tree at toolkit 1.7.0** (this entry was authored 2026-11-22, before 07-C5–C8 landed, so its claims were re-checked rather than trusted). Still accurate: the token scan is `_DOC_TOKEN_RE` = `[A-Za-z0-9_.\-]+\.md`, and a backticked `docs/specs/Design 04 - Story Manager.md` really does yield only `Manager.md` today (`_CITATION_TOKEN_RE` yields `Design 04` + `Manager.md`), so the tail-segment defect and its repair are unchanged; `_locate_doc` still walks the tree pruning only `.git`, `.venv` and `node_modules`, so `.pytest_cache/README.md` is still counted as a candidate; and both unlocatable causes still collapse into the single string "could not locate the cited file uniquely" (`path is None`), which is why an *absent* citation reads as a *duplicate*. One correction: this entry's `Tests:` file no longer exists — 06-M1.2 split `tests/test_prompt_workflow.py` into eleven modules, and the cases here belong in `test_prompt_workflow_cited_specs.py` (with `test_prompt_workflow_evidence.py` for the bundle side). One addition: the path form now carries a **second** load-bearing case it did not have when authored — this repository's own roadmaps cite their spec by path (`docs/specs/04-workflows.md §8.1`), which works only because those paths contain no spaces; and five of this repo's entries fail today purely because a bare basename is ambiguous (`AGENTS.md` three times, and
`test.md`/`code-review.md` and `README.md` once each), which the path form fixes and Y1.1 does not. The 6-of-299 Mythical Forge measurement is the author's and is not reproducible from this tree; do not restate it as current without re-measuring.

## Epic B1: Batch fixes

`fix` processes exactly one issue per iteration, so N follow-ups cost N full fix+test+review
cycles. This epic batches independent issues per iteration while keeping per-issue
accountability.

- [x] **B1.1. Fix multiple approved follow-ups per iteration** (docs/specs/04-workflows.md §8.4)
  - Done when: `fix` processes a bounded batch of approved child issues per iteration (default 3, overridable via a `--fix-batch <n>` flag), each with its own files-changed accountability, followed by a single `test` and a single `code-review` over the batch; the loop still re-derives availability via `review_followup.py select` and never by counting; the "one fix per iteration" prose in §8.4 and the fixer prompt is updated and the decision recorded as Z14; a finding in the batch re-review still creates new children; and the five gates above are green.
  - Deliverable: `aidw/workflows/fix.py`, `prompts/fix-next-review-followup.md`, `prompts/scripts/review-followup/review_followup.py` (batch select), docs/specs/04-workflows.md §8.4, docs/specs/08-decisions.md §17 (row Z14), and the tests below.
  - Tests: `tests/test_fix_workflow.py`, `tests/test_prompt_workflow.py`, `tests/test_design_doc.py`.
  - Notes: Sequence after P1.1/P1.2 (same files). Keep the one-`Status: fixed`-comment-per-issue marker semantics — batching must not blur which fix closed which issue, and a batch whose test fails must fail the whole batch loudly, not silently close a subset.

## Epic O1: Operator ergonomics

- [x] **O1.1. Teach agents to handle blocked bash commands** (docs/specs/02-architecture.md §5.5)
  - Done when: the bundled agent context files (`agents/*/AGENTS.md`, or the shared context they assemble from) tell agents that a `Blocked bash command with unapproved operations` result is a hard deny — do not retry the command with cosmetic variants, and report it as a blocker naming the denied command — instead of the observed blind-retry loop; the guidance is covered by `aidw agents validate --strict`; and the five gates above are green.
  - Deliverable: the agent context files under `agents/*/AGENTS.md` (or the shared section), docs/specs/02-architecture.md §5.5 if a contract is added, and the tests below.
  - Tests: `tests/test_agent_configs.py` (or the equivalent that exercises `agents validate`), `tests/test_design_doc.py`.
  - Notes: Observed four blocks plus blind retries in a single implement stage. Smallest possible change; pair it with any agent-context edit so the flag ship in the same run.

## Epic W1: Stage and run-store write ownership

A run's writes are only as safe as the stage boundaries around them. Two live failures show the
gaps: a stage rewrote a file another stage owns byte-exclusively, and a preview created a run that
a later `--resume` then adopted. Both are silent — every gate stayed green, and the only symptom
was a missing PR.

- [x] **W1.1. `update-traceability` (I3) must not edit the roadmap** (docs/specs/04-workflows.md §8.2, docs/specs/06-configuration.md §12.1, docs/specs/08-decisions.md §17)
  - Done when: an `implement` run whose change set leaves `I3` no plausible artefact reports "none" and leaves `paths.roadmap_dir` **byte-identical**, so `I7`'s byte-exact tick postcondition stays satisfiable in the same run; a repo can declare its traceability artefacts (including "none") in `aidw/conventions.md` and `I3` reads that declaration; and a test fails if the exclusion or the conventions channel stops reaching `I3`.
  - Deliverable: `prompts/update-traceability.md` (the hard rule), `aidw/prompts.py` (`CONVENTIONS_PROMPTS`, so the target-repo conventions reach `I3`), `aidw/conventions.md` (this repo's declaration, drafted on this branch), docs/specs/06-configuration.md §12.1 and a §17 row, and the tests below.
  - Tests: `tests/test_prompt_workflow.py` (the conventions set and its injection), `tests/test_prompt_neutrality.py`, `tests/test_implement_workflow.py`.
  - Notes: Observed live in `20261119T211427Z-05-S1.2-implement` on 2026-11-19: every gate green (`suite` 2265 passed, `traceability`, `build`, `doctor`, `prompts`, `agents`), then the run failed with "roadmap tick postcondition not met: the `S1.2` tick changed more than the `- [ ]` -> `- [x]` checkbox on line 77". `I7` had edited nothing; `I3` had decided the roadmap entry was the repo's only traceability artefact and rewritten its `Done when`/`Deliverable`/`Tests`/`Notes` as well as ticking it. The two contracts cannot both hold: `aidw/roadmap.py:verify_checkbox_flip` compares the whole line list against a run-start snapshot and allows exactly one substitution, deliberately, because a weaker check passes a reflow or an edited neighbour (the PR #282 defect, H3.1). Do not weaken that postcondition and do not simply capture the snapshot later — the fix is ownership. `CONVENTIONS_PROMPTS` is EXTRACTION.md §3.8's four prompts, so extending it to `update-traceability.md` is a channel decision that must be recorded; and a mechanical `I3` postcondition (the roadmap bytes unchanged) is the stronger alternative to a prompt rule if the stage can already name the file.

- [x] **W1.2. `--dry-run` must not create a run or become a `--resume` target** (docs/specs/04-workflows.md §8.2, docs/specs/05-run-state.md §9)
  - Done when: `aidw implement <task-prompt> --dry-run` and `--dry-run --resume` both leave the runs tree unchanged — no new run directory, no `state.json` — while still printing the plan and the planned gate; no `--resume` can attach to a run that never invoked Pi; and the same holds for every workflow that pairs `--dry-run` with a resume lookup.
  - Deliverable: `aidw/workflows/implement.py` (the dry-run path) and whichever of `prompt.py`/`approve.py`/`review.py`/`fix.py` carry the same `create_run`-before-the-dry-run-split shape, plus the tests below.
  - Tests: `tests/test_implement_workflow.py` (`--dry-run`, with and without `--resume`, asserting the runs tree before and after), `tests/test_prompt_workflow.py` if the prompt workflow shares the fix.
  - Notes: Observed live on 2026-11-19 while verifying task 05-S1.2: a `--dry-run --resume` preview created `20261119T233947Z-05-S1.2-implement` recording all nine stages `succeeded` without invoking Pi. `implement._latest_implement_run` returns the newest implement run for the branch, so the next genuine `--resume` would have attached to that phantom run, skipped every stage as already-succeeded and opened no PR, while the real failed run sat untouched — a silent no-op whose only symptom is a missing PR. Every workflow reaches `create_run` before its dry-run split (each carries the comment that a dry run holds the same worktree lock), so decide the rule once: either a dry run creates no run at all, or it creates one that `--resume` refuses. Also decide whether a run that never invoked Pi may be resumable.

## Epic Y1: Design references in the shipped prompts

Nine references of the form `design §17 Zxx` sit inside three prompts that ship to a target
repo — the task authoring prompt, the task review prompt and the test prompt — added with the
Z59 work as the rationale trail for rules those prompts state. A target repo can resolve none
of them: the design of record is the toolkit's own document set, at a path a target repo does
not have. Repointing them, making them neutral, and dropping them were the three candidates, and
the owner settled it once — neutral prose naming the log with no path — because which one it is
is a product-contract decision rather than copy-editing. The entry's `Notes` below carries the
settlement; the decision row and the stated convention are that entry's own deliverable.

- [ ] **Y1.1. Decide how a shipped prompt cites the design of record, and apply it** (docs/specs/03-gates-and-prompts.md §7.1, docs/specs/03-gates-and-prompts.md §7.3, docs/specs/08-decisions.md §17)
  - Done when: every `design §` reference in `prompts/task-prompt.md` and
    `prompts/task-review.md` and in the test prompt is replaced by the settled form — neutral
    prose naming the decision log with no path — applied identically to all nine rather than
    decided per line; the settled form is stated once, in the convention section named in
    Deliverable, so the next prompt edit follows it instead of re-deciding; the rationale each
    reference carried still gets a maintainer to the decision, the decision id surviving even
    where the path does not; no shipped prompt names a path into the toolkit's own document
    set, or a section number of it, and none tells a target repo to read a path only this
    checkout has; and the five gates above are green.
  - Deliverable: `prompts/task-prompt.md`, `prompts/task-review.md` and the test prompt (the
    nine references), docs/specs/03-gates-and-prompts.md §7.1 (the stated convention),
    docs/specs/08-decisions.md §17 (the row recording the choice), and the tests below.
  - Tests: `tests/test_prompt_neutrality.py` (the convention is asserted on a *rendered* prompt,
    not by grepping the template), `tests/test_prompt_workflow_rendering.py` (render arity is
    unchanged), and `tests/test_conventions_injection.py` if a prompt gains or loses a
    convention channel.
  - Notes: All nine are §17 decision ids — Z59 six times, Z70 once, Z13 once, plus one workflow
    section — so the decision is narrow and the work is what the decision implies. **Settled by
    the owner (2026-12-05): the second candidate — neutral prose naming the log with no path.**
    Each reference becomes `the AIDT decision log (Z59)`, the ids comma-separated where a site
    carries two (`the AIDT decision log (Z59, Z61)`), with no path and no section number because
    a target repo has the log in neither form. The nine sites are six in
    `prompts/task-prompt.md` — one of them inside the `Prompt Format` template, so it renders
    into every generated prompt — two in `prompts/task-review.md`, and one in the test prompt.
    Rejected: the full path, which dangles in every target repo, resolves *into* a target's own
    spec directory when that repo declares one, and puts into nine lines of product contract a
    filename the spec refactor calls an implementation detail; and dropping the reference down
    to a bare id, which loses the maintainer trail this entry's Done-when requires and leaves a
    reader an id it cannot identify. This is a task rather than a drive-by
    edit because AGENTS.md is explicit that editing a prompt is a behaviour change, not
    copy-editing: nine lines of prompt text is nine lines of the product contract, and it does
    not belong inside a documentation refactor. Three constraints found while authoring
    this entry. First, the test prompt may not be cited here by filename: `test.md` is not a unique
    basename in this tree (`prompts/test.md` and the fixture target repo's copy both match), so
    the preflight would refuse this very entry — the same basename-ambiguity class 05-G1.4
    fixes, which is why it is named in prose. Second, do not add a neutrality assertion that
    greps the template: the existing suite renders each prompt at its own arity precisely
    because a template grep proves the wrong text once a repo override or an injection is in
    play. Third, the §-window rule bites a task entry the same way it bites a roadmap
    prose line: a `§N` written after a doc token is attributed to *that* token, so cite a
    section only where it directly follows its own document — this entry's Done-when
    therefore states no section number at all, and names the convention section in
    Deliverable instead (the preflight does not scan that field).
