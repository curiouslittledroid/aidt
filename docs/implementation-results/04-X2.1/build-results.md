# Build Results — X2.1: Make the delta verdict label one stated contract, and name it when a review's verdicts do not parse

**Branch:** `04-X2.1`
**Date:** 2026-11-29
**Spec:** `design.md` §8.1 (the `P2` review loop, the delta brief, M2's fail-closed rule), §17 (row **Z25**), §18 (M3's whole-review declaration line); roadmap `docs/tasks/04 - Enhancements.md` entry X2.1
**Pull request:** [#184](https://github.com/curiouslittledroid/aidt/pull/184)

## Summary

**Purpose:** Make the per-finding delta verdict one stated contract — one literal label, asked for by
the delta brief and the review prompt and read by the parser — and make the M2 stop say how many
blocking findings carried no parsed verdict, so the live `20261128T110942Z-04-B2.1-prompt` failure
(a review whose verdicts were written as `Resolution verdict: resolved` but read as absent) is
visible in the operator's output instead of only in the parse.

| Decision | Why it matters |
|----------|---------------|
| The recognised set is a **closed alias list** on `_LABELS`: `verdict on this finding` (canonical, unchanged), `resolution verdict`, `finding verdict` | The live run's reviewer wrote the natural reading of a sentence that named the three *values* and never the *label*; recognising the two aliases closes that gap without opening the label set to arbitrary prose. |
| Bare `verdict` and bare `resolution` are **not** aliases | `verdict` is §18's whole-review declaration line (`Verdict: Approve`), read by `aidw/verdict.py:parse_verdict` from the *same* review text; `_collect_blocks` keeps the last finding current across the `## New findings`/`## Verdict` headings, so an alias would write `Approve — …` into that finding's `resolution`, `normalise_resolution` would return `""`, and a parsed `resolved` would be clobbered back to blocking — re-firing M2. `resolution` alone is plausible prose. |
| `_collect_blocks`' block-boundary behaviour is deliberately unchanged | The alternative repair (stop absorbing the declaration line) changes round-1 and round-2 parsing far beyond this task (roadmap decision (a)). |
| `DELTA_BRIEF_INSTRUCTION` states the literal line and the literal label; `prompts/task-review.md` names it as the fourth plain label **on any round after the first** | The contract now has one home on each side of the boundary; round 1 has no previous finding, so it must never be asked for that line. |
| `_finding_text_block` keeps re-emitting the **canonical** `RESOLUTION_LABEL`, never an alias | What a shrunk brief shows the reviewer must be the spelling the brief asks for, so parse → render → parse keeps clearing the finding. |
| New pure helper `unparsed_resolution_count(findings)` counts `resolution == ""` in whatever list it is given; the M2 caller passes `blocking` | That count is the whole difference between "the reviewer contradicted itself" and "the reviewer agreed and the parser read no verdicts" — a distinction the live run cost ~11 minutes and ~$0.53 to rediscover. |
| M2 keeps its existing message substrings and **appends** the unread count; `_loop_summary`/`_record_review_outcome` carry `unparsed_resolutions=N` on the M2 exit **only** | The stop still decides exactly what it decided before; every other exit's summary stays byte-identical, and the existing test pins (`approved but reported 2 blocking finding(s)`, `2 should-fix`) hold. |
| The decision is recorded as **`Z25`**, not the roadmap's stale "Z23" | `Z23` is 06-M1's orchestrator-decomposition row and `Z24` is the MCP docs-correction row; `aidw/conventions.md` forbids reusing or renumbering an id, so the next free id is appended and the roadmap entry is left untouched (the `Z18`/`Z20` treatment of stale ids). |

**Where it fits in the roadmap:** The final task of Epic X2 ("Review verdict contract") in
`docs/tasks/04 - Enhancements.md`. It extends X2's premise — X1 taught the parser to read a verdict
from one specific label; X2 makes the asked-for label and the accepted label the same contract — and
it depends only on materials already in the tree (Z8's per-finding-verdict contract in §17, M2 in
§8.1, M3's declaration line in §18). X2 has no further tasks and X1 is complete; the orchestrator
decomposition (06-M1) is a separate epic and is not started here.

**Scope:** `aidw/findings.py` (the label constants, the closed alias list, the count helper, the
canonical re-emission), `aidw/stage_registry.py` (`DELTA_BRIEF_INSTRUCTION`), `prompts/task-review.md`
(the "Keep the labels plain" paragraph), `aidw/workflows/prompt.py` (M2's message and recorded
outcome), `design.md` (§8.1 and the new §17 row), `docs/workflow-stages.md` (the stage tables' drift
pin), and four test modules. It deliberately stops short of changing what M2 decides, of changing
`_collect_blocks`, `aidw/verdict.py`/`parse_verdict`/M3, and of adding any stage id, agent id,
`when=` token, `paths.*` key, state-schema field, prompt file or prompt-classification class.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `docs/task-prompts/04-X2.1-prompt.md` | Created | The task prompt for this branch (committed as `docs: add task prompt for 04-X2.1`). |
| `aidw/findings.py` | Modified | `RESOLUTION_LABEL` and the closed `RESOLUTION_LABELS` alias tuple spread into `_LABELS`; `unparsed_resolution_count`; `_finding_text_block` re-emits the canonical label; module/function docstrings record the contract and cite Z25. |
| `aidw/stage_registry.py` | Modified | `DELTA_BRIEF_INSTRUCTION` gains the literal own-line `Verdict on this finding: <resolved\|not resolved\|newly contradicted>` sentence and the "label must be exactly" clause; the rest of the instruction is unchanged. |
| `aidw/workflows/prompt.py` | Modified | Imports `RESOLUTION_LABEL`/`unparsed_resolution_count`; M2's `logger.error` and stderr line append how many blocking findings carry no parsed verdict while keeping the existing substrings; `_loop_summary`/`_record_review_outcome` gain the optional M2-only `unparsed_resolutions` diagnosis. |
| `prompts/task-review.md` | Modified | The "Keep the labels plain" paragraph names `Verdict on this finding:` as the fourth plain label on any round after the first (never round 1). |
| `design.md` | Modified | §8.1 states the single literal-label contract on both sides, the closed alias list and why bare `verdict`/`resolution` are excluded, plus M2's diagnosability; §17 gains row **Z25**. |
| `docs/workflow-stages.md` | Modified | `P2`'s round-after-the-first verdict label and `P2-reconcile`'s diagnosable M2 stop, plus the gate `detail`'s `unparsed_resolutions=N`. |
| `tests/test_findings.py` | Modified | Alias table over all three spellings, the whole-review-declaration regression (`RESOLVED_ROUND`), the bare-`verdict` would-re-block case, unrecognised label/value behaviour, `Where` separation, the count helper and the property test over labels outside the closed list. |
| `tests/test_prompt_workflow.py` | Modified | Workflow-level regression: `Resolution verdict: resolved` + `Verdict: Approve` continues the loop; the four fail-closed variants still stop; the M2 message asserts the unparsed count; the rendered later-round prompt names the label. |
| `tests/test_stage_registry.py` | Modified | `DELTA_BRIEF_INSTRUCTION` names the literal label and no alias; the instruction is otherwise unchanged. |
| `tests/test_design_doc.py` | Modified | §8.1 names the literal label; a §17 row for task 04-X2.1 exists, matched by task id (never by `Z` number), and names its files. |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ exit 0 — `Checked 19 packages in 1ms` |
| Build | — (no build command) | ➖ not a repo gate: `AGENTS.md` declares no build command and CI runs only `uv sync --frozen`, `pytest` and `doctor` |
| Test | `uv run --frozen pytest` (via `aidw gate run suite` with the scope below) | ✅ **2577 passed in 57.85s** — `passed: gate 'suite' passed for tree 1e155a8eb6fa at 2026-11-29T03:51:37Z by stage 'record-implementation-results'` |
| Doctor | `uv run --frozen aidw doctor` (via `aidw gate run doctor`) | ✅ exit 0 — `24 checks: 0 failed, 2 warning(s)` (warnings: dirty working tree on `04-X2.1`; missing `.mcp.json`); `passed: gate 'doctor' passed for tree 1e155a8eb6fa at 2026-11-29T03:51:40Z` |
| Agents validate | `uv run --frozen aidw agents validate --strict` (via `aidw gate run agents`) | ✅ exit 0 — `11 agent config(s): 0 error(s), 0 warning(s)`; `passed: gate 'agents' passed for tree 1e155a8eb6fa at 2026-11-29T03:51:40Z` |
| Prompts check | `uv run --frozen aidw prompts check` (via `aidw gate run prompts`) | ✅ exit 0 — `resolved repo prompts: 0 error(s), 0 warning(s)`; `passed: gate 'prompts' passed for tree 1e155a8eb6fa at 2026-11-29T03:51:40Z` |
| Whitespace | `git diff --check` | ✅ exit 0 — no output |

All four recorded gates used the same scope this stage declares, taken from `aidw config show`
(defaults for this repo):
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`.
No `--force` was used and no outcome was reused from an earlier tree: tree `1e155a8eb6fa` is the
working tree as this stage found it (the task-prompt commit plus the uncommitted implementation,
test and document changes).

### `uv run --frozen pytest` (full suite)

Every row is taken from the single full-suite invocation identified above; no subset was re-run.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 2577 | ✅ Pass (`2577 passed` in 57.85s) |

No per-module count was taken for `tests/test_findings.py`, `tests/test_prompt_workflow.py`,
`tests/test_stage_registry.py` or `tests/test_design_doc.py`: their tests are inside this one
invocation, and a second run to obtain per-file numbers would be exactly the re-run this stage
must not buy.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| Traceability drift pins (`tests/test_design_doc.py`, `tests/test_workflow_stages_doc.py`, `tests/test_target_repo_config_doc.py`) | ✅ passed inside the same full-suite gate, and separately recorded on the same tree: `gate traceability: passed (tree 1e155a8eb6fa, stage update-traceability, 2026-11-29T03:49:58Z, 1.153s, 101 passed in 0.91s)` — cited from the gate store, not re-run by this stage |
| `DELTA_BRIEF_INSTRUCTION` names the literal `Verdict on this finding:` label and no bare-`verdict` alias | ✅ passed inside the full-suite gate (`tests/test_stage_registry.py`) |
| Alias table, `RESOLVED_ROUND` declaration-line regression, unrecognised-label/value behaviour and the count helper | ✅ passed inside the full-suite gate (`tests/test_findings.py`) |
| Workflow-level regression: `Resolution verdict: resolved` + `Verdict: Approve` continues, the four fail-closed variants stop, M2 names the unparsed count | ✅ passed inside the full-suite gate (`tests/test_prompt_workflow.py`) |
| `REQUIRED_PROMPTS`, `STAGE_IDS`, plan output byte-identical | ✅ asserted by the existing inventory/stage-registry pins, passed inside the full-suite gate; `aidw prompts check` reports 43 prompt file(s), 0 errors |
| `aidw/verdict.py` / `parse_verdict` / M3 untouched; no new stage id, `when=` token, `paths.*` key, state field, agent id or prompt-classification class | ✅ confirmed by inspection of the change set (`git diff main...HEAD` plus `git status`); no such surface appears in the diff |

---

## Deviations observed during recording

- **The change set is uncommitted.** `main..HEAD` carries only the task-prompt commit
  (`4d4125a docs: add task prompt for 04-X2.1`); all implementation, test and document changes are
  working-tree modifications, so tree identity `1e155a8eb6fa` was computed from the working tree
  relative to `main`. The gate's `--ignore` scope is what keeps the document this stage writes from
  invalidating that identity for later stages.
- **No lint or build gate exists in this repo.** `AGENTS.md`'s "Gates — run exactly these, and only
  these" lists `uv sync --frozen`, `uv run --frozen pytest`, `uv run aidw doctor`,
  `uv run aidw agents validate --strict` and `uv run aidw prompts check`; `aidw/conventions.md` adds
  none, so the workflow's generic `lint`/`build` keys have no command to run and those rows are
  marked not-applicable rather than invented.
- **`docs/workflow-stages.md` is part of the change set although it is not in the task prompt's
  deliverables list.** Its tables are drift-checked against `aidw/stage_registry.py` by
  `tests/test_workflow_stages_doc.py` (itself run through the `traceability` gate on this tree), so
  the `P2`/`P2-reconcile` descriptions had to follow the behaviour change. Recorded here rather
  than treated as an unexplained extra file.

---

## Non-Goals (NOT implemented)

- ❌ Any change to what M2 decides (the stop/continue routing) — only its message and recorded outcome became diagnosable (task prompt)
- ❌ A `_collect_blocks` change to stop absorbing the declaration line — the alternative repair is deliberately not taken (roadmap decision (a))
- ❌ Any change to `aidw/verdict.py` / `parse_verdict` / M3's declaration parsing (task prompt)
- ❌ A new stage id, agent id, config key, state field, prompt file or prompt-classification change; `REQUIRED_PROMPTS`/`STAGE_IDS`/`--dry-run` plan output stay byte-identical (task prompt)
- ❌ Expanding into the orchestrator decomposition (06-M1) or a new epic — X2 has no further tasks and X1 is complete (task prompt)
- ❌ Any edit to the roadmap entry `docs/tasks/04 - Enhancements.md` (the checkbox is `update-roadmap`'s single edit, per `aidw/conventions.md`)
- ❌ No commit, push or pull request opened by this stage (`/pr` owns delivery)
