# Build Results — 07-C6.1: Add `--resume` and `--from <step-id>` to `aidw run`

**Branch:** `07-C6.1`
**Date:** 2026-12-05
**Spec:** `docs/chain-contract.md` §8 (The chain record), §9 (`--resume` and `--from <step-id>`), §10 (Exit codes), §12 (The memoization boundary); `design.md` §9.2, §14, §17 (Z63 preflight, Z64 implementation, Z65 same-second collision)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** gives the chain layer its own `--resume` and `--from <step-id>` so an operator can continue a failed chain run — re-running only what did not succeed and appending the attempt — instead of re-dispatching every step from the top, without touching the three legacy chains or any workflow's `run()` signature.

| Decision | Why it matters |
|----------|---------------|
| The chain record gains an additive top-level `branch` key at the same `schema_version` | The record carried no branch identity and every worktree of a repository shares one `<state-root>/<repo-slug>/chains/`, so a chain-name-only resume could adopt a sibling worktree's run |
| `latest_chain_for_branch` refuses a `branch: null` record even when the invocation's branch is `null` | Fail-closed direction of §9: plain `==` would let `None == None` adopt a detached sibling run |
| The resume match covers the recorded step plan (ids, types, workflows, in order, including count) and the inputs in their published form | A drifted plan would otherwise reach `_row`'s `ChainFieldError` as a traceback instead of exit 2; a `path` input is a `Path` at the CLI and a string in `chain.json` |
| `--from` alone mints a new record; `--from` with `--resume` continues the adopted record and forces the named step to re-run | Keeps the chain-layer `--from` (step id) distinct from the workflow-layer `--from` (stage name), and keeps §12's "only `--resume` skips a step" as the chain layer's only skip |
| A chain run id is made collision-free by a zero-padded numeric suffix, claimed by an atomic `mkdir` before the record is written (Z65) | Two invocations inside one UTC second (the id's stamp is second-resolution) would otherwise share a directory and publish the second record over the first, making §9's "the previous record stays on disk" false |
| The engine appends via the existing `ChainStepRow.archive_attempt()` + `save_chain`'s `merge_chain_steps` | Append, never replace: the failed attempt stays visible and the lossless merge is not reimplemented |
| A resume seeds `ChainContext.artifacts` from the adopted record's rows | Without it every later `<step>.output.<key>` is exit 4 even though the step succeeded; `Path.exists()` keeps §6's re-evaluation |
| Neither flag is ever forwarded into a workflow (`dispatch_keywords`/`engine_supplied` did not grow them) | A resumed or `--from`-started step begins a fresh workflow run; stage-level recovery inside a step stays the workflow's own `--resume`/`--from <stage>` |

**Where it fits in the roadmap:** phase 07 (chains), task C6.1. It implements the mechanisms the 07-C6.1 preflight settled in `design.md` §17 Z63 (record selection, `--from`/record, plan-match) on top of C4.1's attempt history (Z50) and C1.1's `docs/chain-contract.md` §9, and it sits beside the C5.3 gate-policy engine. The I2 review's same-second id collision, flagged in Z64 as a known gap, is closed by Z65 in this same change. C6.2 (pinning every operator-visible message and the dry-run plan byte-for-byte) and C7.1 (deleting `aidw/workflows/run.py` and the three legacy chains) build on it; this task deliberately only *refuses* the flags on legacy chains.

**Scope:** `aidw/state.py` (the additive `branch` key, `list_chains`/`latest_chain_for_branch`, `published_inputs`, `_claim_chain_directory` with `CHAIN_RUN_ID_COLLISION_LIMIT`), `aidw/workflows/chain.py` (branch computation, the adoption/match/pre-dispatch logic, six new `MESSAGES` rows, the artifact seeding, the legacy refusal), `aidw/cli.py` (`--resume`/`--from` options named `resume`/`from_step`, the legacy refusal seat beside the `--set` refusal), `design.md` §17 (the Z64 and Z65 rows) and the added/re-baselined tests. It stops short of pinning the new message wording (C6.2), of any change to a workflow `run()` signature, of a new step type or memoization, and of removing the legacy chains (C7.1). `docs/chain-contract.md` needed no correction — Z63 had already amended §9/§10.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `tests/test_chain_resume.py` | Created | The behaviour suite: branch recording, newest-record selection, resume position, `--from` alone and with `--resume`, the fail-closed refusals, dry-run composition, artifact seeding, flag non-forwarding, the legacy refusal, the same-second id collision and a seeded property test |
| `docs/task-prompts/07-C6.1-prompt.md` | Created | The task prompt (the branch's only commit so far) |
| `aidw/state.py` | Modified | Additive `ChainRecord.branch` (mirrored in `to_dict`/`from_dict`/`with_steps`), the `branch` keyword on `create_chain_run`/`planned_chain_run`, `list_chains`/`latest_chain_for_branch`, `published_inputs` as the one home of the record's input form, and `_claim_chain_directory` (atomic, suffixed id claim, Z65) |
| `aidw/workflows/chain.py` | Modified | `chain_branch`, `branch_label`, `resume_mismatch`, `from_step_index`, `first_not_succeeded`, `recorded_artifacts`, `legacy_resume_refusal`, six new `MESSAGES` rows, and the `resume`/`from_step` keywords on `run_chain` |
| `aidw/cli.py` | Modified | The `--resume` / `--from` options (parameter named `from_step`), their forwarding into `run_chain`, and the legacy-chain refusal in the pre-dispatch `--set`-refusal seat |
| `design.md` | Modified | Two new §17 rows — Z64 (the implementation and every choice the spec left open) and Z65 (the same-second chain-run id collision and its zero-padded suffix claim) |
| `tests/test_chain_state.py` | Modified | Re-baselined for the additive `branch` key, its round trip through `with_steps`, the newest-record lookup, and the Z65 collision/suffix behaviour |
| `tests/test_cli.py` | Modified | Re-baselined for the new run options and their forwarding to the chain layer |
| `tests/test_chain_script_step.py` | Modified | One autouse fixture injecting the worktree-branch fallback, because those tests patch `subprocess.run` itself |

The stage outputs under `docs/implementation-results/07-C6.1/` (`preflight.md`, `build-results.md`, `summary.md`, `integration-test-guide.md`) are written by this workflow's own stages and are not part of the implementation change set.

---

## Verification Results

Every row is one invocation in this recording run against content id `28bb4c8fb60f`, with the scope
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`
(the four configured write-targets of this workflow's stages; no source, test, config or lockfile is
ignored).

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ gate `install` passed for tree `28bb4c8fb60f` at 2026-12-05T06:19:27Z, stage `record-implementation-results` — `Checked 19 packages in 0.52ms` |
| Build | `uv build --out-dir $(mktemp -d)` | ✅ gate `build` passed for tree `28bb4c8fb60f` at 2026-12-05T06:19:29Z, stage `record-implementation-results` — sdist and wheel built (`aidt-1.7.0.tar.gz`, `aidt-1.7.0-py3-none-any.whl`) |
| Test | `uv run --frozen pytest` | ✅ gate `suite` passed for tree `28bb4c8fb60f` — **reused** from this run's own record at 2026-12-05T06:15:51Z by stage `test`, `3306 passed in 77.25s (0:01:17)`; content outside the declared scope is unchanged, so the suite was not bought twice |
| Doctor | `uv run --frozen aidw doctor` | ✅ gate `doctor` passed for tree `28bb4c8fb60f` at 2026-12-05T06:19:33Z, stage `record-implementation-results` — `26 checks: 0 failed, 2 warning(s)` (the two warnings are pre-existing; the recorded summary does not enumerate them) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ gate `agents-validate` passed for tree `28bb4c8fb60f` at 2026-12-05T06:19:34Z — `12 agent config(s): 0 error(s), 0 warning(s)` |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ gate `prompts-check` passed for tree `28bb4c8fb60f` at 2026-12-05T06:19:34Z — `resolved repo prompts: 0 error(s), 0 warning(s)` |
| Lint | — | **unverified** (no linter, formatter or type-checker is configured in this repository — `AGENTS.md` "Gates — run exactly these, and only these", `design.md` §15 — so there is no lint command to run) |
| Whitespace | `git diff --check` | ✅ no output, exit 0 |

### `uv run --frozen pytest` (full suite)

One invocation, cited with its origin; no suite, module or file was re-run to obtain a row.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3306 | ✅ Pass — `3306 passed in 77.25s (0:01:17)` (gate `suite`, tree `28bb4c8fb60f`, stage `test`, 2026-12-05T06:15:51Z) |

### Task-specific verification gates

Every row below cites a gate this run already recorded for the same tree and the same scope.

| Gate | Status |
|------|--------|
| `tests/test_chain_resume.py` + `tests/test_chain_state.py` + `tests/test_cli.py` — the task's behaviour, state and CLI suites | ✅ gate `smoke` passed — `226 passed in 12.51s` (tree `28bb4c8fb60f`, stage `test`, 2026-12-05T06:14:31Z) |
| Same three suites, re-read by the traceability stage's evidence gate | ✅ gate `traceability-evidence` passed — `226 passed in 3.23s` (tree `28bb4c8fb60f`, stage `update-traceability`, 2026-12-05T06:18:49Z) |
| `tests/test_chain_resume.py::test_from_alone_preserves_the_previous_record_when_ids_share_a_second` — the same-second id collision Z64 flagged (2 records expected, 1 observed) | ✅ gate `smoke` passed — `1 passed in 0.36s` (tree `28bb4c8fb60f`, stage `test`, 2026-12-05T06:14:08Z), closed by Z65 |
| `tests/test_chain_resume.py::test_the_cli_end_to_end_fail_resume_and_from_pair` — fail, then `--resume`, then `--from <later-step>`, through the CLI | ✅ gate `e2e` passed — `1 passed in 0.26s` (tree `28bb4c8fb60f`, stage `test`, 2026-12-05T06:15:56Z) |
| `tests/test_design_doc.py` — the `never forwarded into a workflow` and §14 usage pins | ✅ gate `design` passed — `68 passed in 0.09s` (tree `28bb4c8fb60f`, stage `test`, 2026-12-05T06:16:06Z) |
| `tests/test_design_doc.py` + `tests/test_workflow_stages_doc.py` + `tests/test_target_repo_config_doc.py` — the traceability drift checks | ✅ gate `traceability` passed — `130 passed in 0.91s` (tree `28bb4c8fb60f`, stage `update-traceability`, 2026-12-05T06:18:42Z) |
| A live, Pi-backed `aidw run <chain>` end-to-end pair against a real model | **unverified** (no Pi model invocation is permitted in this repo's tests and none was made here; the CLI pair above runs with only the Pi-invoking module faked) |

---

## Deviations observed during recording

- **The suite is green, and the earlier red is closed rather than re-recorded.** An earlier recording pass on the previous tree (`2e87f186ec9a`) recorded gate `suite` failing on `tests/test_chain_resume.py::test_from_alone_preserves_the_previous_record_when_ids_share_a_second` (`1 failed, 3304 passed`). Between then and this pass the collision gap was closed by `design.md` §17 Z65 (`_claim_chain_directory` in `aidw/state.py`), the test now passes, and the full suite is green on this tree. That earlier failing number is not carried into any row here.
- **The `suite` row is a reuse, not a fresh run.** `aidw gate run suite` printed `reused: gate 'suite' passed for tree 28bb4c8fb60f at 2026-12-05T06:15:51Z by stage 'test' (3306 passed in 77.25s (0:01:17))`. This stage writes its results document after gating and only inside the declared scope, so the content the `test` stage verified is the content delivered — the reuse is this run's own observation of the same tree, with its origin named in the row.
- **No lint gate exists to run.** `pr.md`'s `lint` key has no command in this repository's conventions (`AGENTS.md` names no linter), so that row is marked unverified instead of being pointed at an invented command.
- **No live model run.** Every test in this repository fakes the Pi invocation by design (`AGENTS.md` "Tests"), so the end-to-end row is marked unverified rather than claiming a real chain execution.

---

## Non-Goals (NOT implemented)

- ❌ C6.2 — pinning every operator-visible message and the dry-run plan byte-for-byte. The new lines all live in `MESSAGES` with chosen wording; none of them is pinned (task prompt, explicit non-goals)
- ❌ C7.1 — deleting `aidw/workflows/run.py` and the three legacy chains. The legacy refusal here neither deletes nor re-dispatches them (task prompt, explicit non-goals)
- ❌ No change to any workflow's `run()` signature, no new step type, no memoization, and no widening of stage-level `--resume`/`--from` inside `prompt`/`implement` (task prompt, explicit non-goals)
- ❌ No correction to `docs/chain-contract.md` — Z63 had already amended §9/§10, so the document was left untouched (task prompt, `Docs` clause)
- ❌ No commit, push or pull request from this stage — `/pr` owns delivery, so the pull-request line above stays the not-yet-opened note until then
