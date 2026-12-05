# Build Results — 07-C7.1b: Delete the hardcoded chains and the legacy chain surface

**Branch:** `07-C7.1b`
**Date:** 2026-12-05
**Spec:** Design §§3, 8.6, 14, 17
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** retire the three hardcoded chains (`task-to-pr`, `review-and-fix`,
`prompt-to-fix`) and every surface that existed only to dispatch them, so `aidw run <chain>`
has exactly one meaning — a name the target repo declares under `chains:` — and any other name
is the ordinary exit-2 unknown-chain refusal.

| Decision | Why it matters |
|----------|---------------|
| The `aidw/` name sweep lives in `tests/test_cli.py` and walks `(toolkit_root()/"aidw").rglob("*.py")` | The shape `tests/test_chains_example.py` already uses puts `__pycache__` (`.pyc`), the extensionless `aidw/aidw` shim and `aidw/conventions.md` out of scope by construction, so the sweep needs no exclusion list. Tests are deliberately not swept: the retired names are legal fixture data there (`chains.example.yaml`'s ids must stay declarable). |
| `resolved_task_prompt` is deleted, not merely un-attributed | Its only callers were inside `run.py`, which kept its own private copies, so it was already dead. `aidw/discovery.py`'s "four helpers" docstring therefore becomes three; the other three rehomed helpers stay live through `task_prompt`/`recorded_pr_number`/`review_followups`. |
| `LEGACY_FLAG_DEFAULTS`, `legacy_flag_refusal`, `legacy_resume_refusal`, the two `MESSAGES` rows and `_format_flags` are deleted with the dispatch | C5.2's precedent: a refusal nobody can reach is dead code. The ten retired options are still refused, now by the CLI's own exit-2 usage error (`No such option: --deny-gates`), so an operator can never believe a protection is active. |
| `design.md` §8.6's closing paragraph is edited, never deleted | `tests/test_design_doc.py` pins `chain holds no` and `worktree lock` inside it; both phrases stay verbatim and only the stale "until C7.1b deletes `run.py`" promise goes. The I1 `--deny-gates approve-followups` sentence two paragraphs above is untouched. |
| `docs/prompt-to-fix-stage-gating.md` is marked historical, not deleted | Its per-workflow guard walkthroughs are still true; only its chain glue was `run.py`. A banner names `docs/chain-contract.md`/`docs/workflow-stages.md` as the live documents and `FAQ.md`'s row is relabelled to match. |

**Where it fits in the roadmap:** phase 07 ("Configurable chains"), the retirement step of the
C7.1 split. It depends on C7.1a (the reference `chains.example.yaml` must exist before the
legacy path goes, so an operator has a migration target) and on the engine built through C2.1–C5.3.
C7.1c (configuration-first documentation: `README.md`, `docs/workflow-stages.md`,
`docs/faq/gates.md`) and C7.2 (dogfooding this repo's own `aidw.config.yaml`) both depend on it,
because after it every reference describes the shipped engine rather than the removed chains.
Design §17 gains this task's implementation row as the next free id, Z71, appended without
renumbering Z69/Z70.

**Scope:** the retirement only — delete `aidw/workflows/run.py`, drop `aidw/cli.py`'s legacy
import/`LEGACY_CHAINS`/three dispatch branches/ten legacy-only options/three positionals, remove
`aidw/workflows/chain.py`'s now-unreachable legacy surface, add the `aidw/` name sweep, rewrite
every surviving `run.py` attribution in `aidw/` source, retire the chain contract's four legacy
passages, mark the legacy-only FAQ document historical, and update `design.md` §§3, 8.6, 17. It
deliberately stops short of C7.1c's documentation rewrite, C7.2's config, any change to the five
workflow signatures, any stage, gate, config key, schema node, prompt or agent id, and any change
to `uv.lock`.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/workflows/run.py` | Deleted | The three hardcoded chains, their dispatch and their private helper copies (469 lines). |
| `tests/test_run_workflow.py` | Deleted | Tests of the retired chains (840 lines); the assertions still true are the table `tests/test_chains_example.py` asserts, not re-created here. |
| `tests/test_cli.py` | Modified | Loses the legacy-option and positional cases; gains the `aidw/` name sweep, its self-test, one unknown-chain case per retired name, the ten-case unknown-option test and the six-option `--help` assertion; the unknown-name, broken-config and help cases are re-baselined. |
| `aidw/cli.py` | Modified | Removes the `run` import, `LEGACY_CHAINS`, the three dispatch branches, the ten legacy-only options and the three positionals; rewrites the chain-name help/docstrings; keeps `--dry-run`. |
| `aidw/workflows/chain.py` | Modified | Drops `LEGACY_FLAG_DEFAULTS`, `legacy_flag_refusal`, `legacy_resume_refusal`, the `legacy_flag`/`legacy_resume` `MESSAGES` rows and `_format_flags`. |
| `aidw/workflows/review.py` | Modified | The two docstrings that named the retired chains are rewritten. |
| `aidw/workflows/fix.py` | Modified | The two `run.py:find_pr_number` attributions point at the helper rehomed in `aidw/discovery.py`. |
| `aidw/discovery.py` | Modified | Docstring's "four inline helpers … `run.py` stays byte-identical" promise becomes three helpers; `resolved_task_prompt` deleted with the surface that was its only caller; the `:93`/`:112` attributions rewritten. |
| `design.md` | Modified | §3's workflows listing drops `run.py`; §8.6's closing paragraph says no chain ships (both pinned phrases kept verbatim); §17 gains the appended Z71 row. |
| `docs/chain-contract.md` | Modified | Status paragraph, §10 row 2, §11's third bullet and §13's closing prose lose their legacy-chain references. |
| `docs/faq/test-stage-and-tdd.md` | Modified | Drops the "`run.py` is deleted only in C7.1" status clause. |
| `docs/prompt-to-fix-stage-gating.md` | Modified | Marked **historical** with a banner naming the live documents; the chain-glue prose reads as past tense. |
| `FAQ.md` | Modified | The table row linking `docs/prompt-to-fix-stage-gating.md` is relabelled historical. |
| `tests/test_chain_contract.py` | Modified | `REST_OF_THE_TABLE` loses exactly `legacy_flag` and `legacy_resume` from both sides; the §10 exit-code row drops "or either flag on a legacy chain". |
| `tests/test_chain_workflow.py` | Modified | The two legacy-flag tests are deleted with the surface; the nine-keyword docstring clause is reworded. |
| `tests/test_chain_resume.py` | Modified | The two legacy resume-refusal tests are deleted and the §17 phrase list loses `legacy_resume_refusal`; `_init_repo` moves with the last section that uses it. |
| `tests/test_chain_gate_policy.py` | Modified | Docstring attribution reworded; no assertion moved. |
| `tests/test_specs.py` | Modified | Docstring attribution reworded; no assertion moved. |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages in 0.46ms`) |
| Build | — (no build command in this repo's gate list) | n/a — `AGENTS.md` "Gates — run exactly these, and only these" declares no lint and no build command; nothing was invented for these rows |
| Test | `uv run --frozen pytest` | ✅ Pass (`3301 passed in 62.78s (0:01:02)`) — cited from `aidw gate run`, see the note below |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`26 checks: 0 failed, 2 warning(s)`) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass (`12 agent config(s): 0 error(s), 0 warning(s)`) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`) |
| Whitespace | `git diff --check` | ✅ Pass (no output, exit 0) |

Every row above was recorded through `aidw gate run <key> -- <command>` with the same
`--ignore` scope (`docs/implementation-results`, `docs/architecture`, `docs/tasks`,
`docs/task-prompts`) against tree `40f4f33befb1`:

| Gate key | Outcome line |
|---|---|
| `install` | `passed: gate 'install' passed for tree 40f4f33befb1 at 2026-12-05T09:45:17Z by stage 'record-implementation-results'` |
| `suite` | `reused: gate 'suite' passed for tree 40f4f33befb1 at 2026-12-05T09:44:41Z by stage 'update-traceability' (3301 passed in 62.78s (0:01:02)) [scope excludes: docs/architecture, docs/implementation-results, docs/task-prompts, docs/tasks]` |
| `doctor` | `passed: gate 'doctor' passed for tree 40f4f33befb1 at 2026-12-05T09:45:23Z by stage 'record-implementation-results'` |
| `agents-validate` | `passed: gate 'agents-validate' passed for tree 40f4f33befb1 at 2026-12-05T09:45:24Z by stage 'record-implementation-results'` |
| `prompts-check` | `passed: gate 'prompts-check' passed for tree 40f4f33befb1 at 2026-12-05T09:45:24Z by stage 'record-implementation-results'` |

The suite row is a **citation, not a copy**: `aidw gate run suite` was asked again from this
stage against the same tree and the same declared scope and returned `reused` without re-running,
which is this run's own recorded observation that tree `40f4f33befb1` passed the full suite.
Every other row was executed by this stage.

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3301 | ✅ Pass (`3301 passed in 62.78s (0:01:02)`) |

No subset row is reported: the suite was run exactly once, and no per-selection count was
derived from it, so a per-file number here would have come from a second run this stage must not
buy.

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `grep -rn "run\.py\|task-to-pr\|review-and-fix\|prompt-to-fix" aidw/ --include="*.py"` | ✅ Pass — no matches (exit 1) |
| `aidw run task-to-pr --dry-run` | ✅ Pass — exit 2, `unknown chain `task-to-pr`; configured chains are none` |
| `aidw run review-and-fix --dry-run` | ✅ Pass — exit 2, `unknown chain `review-and-fix`; configured chains are none` |
| `aidw run prompt-to-fix --dry-run` | ✅ Pass — exit 2, `unknown chain `prompt-to-fix`; configured chains are none` |
| `aidw run --help` Options block | ✅ Pass — exactly `--list`, `--json`, `--set`, `--resume`, `--from`, `--dry-run` (plus `--help` itself; `Global options` are the shared epilog) |
| `aidw/workflows/run.py` and `tests/test_run_workflow.py` absent | ✅ Pass — `ls` reports both missing |
| `aidw/` name sweep present and green | ✅ Pass — `tests/test_cli.py::test_no_aidw_module_names_a_retired_chain` and `::test_the_retired_chain_sweep_catches_a_module_that_names_one` pass inside the full suite |
| `tests/test_design_doc.py` unchanged and green | ✅ Pass — the file is not in the change set; the suite that contains it is the 3301-pass run above |

---

## Deviations observed during recording

- **`aidw run --list` in this repo prints `no chains configured`**, not the three
  `chains.example.yaml` chains. This is expected, not a regression: `chains.example.yaml` is
  copy-paste reference and nothing in `aidw/` reads it, and this repository has no
  `aidw.config.yaml` until C7.2. The "the example's three chains stay listable and dispatchable"
  claim is proved where it belongs — `tests/test_chains_example.py`, which copies the shipped
  file into a target's config — and that suite is part of the 3301-pass run.
- **The template's `Build` and lint rows have no command in this repo.** `AGENTS.md` names
  install, pytest, `doctor`, `agents validate --strict` and `prompts check` and nothing else, so
  those two rows are reported as not applicable rather than filled with a command the repository
  does not define.
- **The full suite was not re-run by this stage.** The gate for the identical tree was already
  recorded by the `update-traceability` stage, and `aidw gate run suite` returned `reused`; the
  row cites that outcome with its origin rather than paying for the suite a second time.

---

## Non-Goals (NOT implemented)

- ❌ C7.1c's configuration-first documentation — `README.md`, `docs/workflow-stages.md`,
  `docs/faq/gates.md` are untouched (task prompt "Explicit non-goals").
- ❌ C7.2's dogfood config — no `aidw.config.yaml` and no `docs/aidw/config.yaml` created (task
  prompt "Explicit non-goals").
- ❌ No change to `prompts/`, `agent-configs/`, `agents/`, `aidw/conventions.md`,
  `aidw/target_config.py`, `docs/schema/` or `docs/target-repo-config.md` (task prompt
  "Explicit non-goals").
- ❌ `uv.lock`, `pyproject.toml` and `chains.example.yaml` unchanged (Design §17 Z71 gate
  impact).
- ❌ No roadmap edit and no checkbox ticked — `update-roadmap` (I7) owns `docs/tasks/*.md`
  byte-exclusively.
- ❌ No change to the five workflow signatures, to any stage, `when=` token, config key, schema
  node, prompt, agent id or CI gate (Design §8.6 "Nothing about stages moves").
- ❌ No commit, push or pull request — the `/pr` stage owns delivery.

---

## Human Reviewer Checklist

- [ ] `design.md` §8.6's closing paragraph still contains `chain holds no` and `worktree lock`
      verbatim, and the I1 `--deny-gates approve-followups` sentence is untouched.
- [ ] `tests/test_chain_contract.py`'s `REST_OF_THE_TABLE` lost exactly `legacy_flag` and
      `legacy_resume`, with the fourteen enumerated §13 rows unrenumbered.
- [ ] `docs/chain-contract.md` Status, §10 row 2, §11 and §13 carry no legacy-chain or `run.py`
      reference, and `tests/test_design_doc.py` is absent from the change set.
