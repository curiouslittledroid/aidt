# Build Results — C2.1: Locate the aidw directory through an optional root pointer

**Branch:** `07-C2.1`
**Date:** 2026-12-01
**Spec:** `design.md` §§12.1, 17 (rows Z35, Z37; N1); `docs/chain-contract.md` §2.1; `docs/migration/EXTRACTION.md` §3.4; `docs/tasks/07 - Configurable chains.md` (C2.1)
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Resolve the target repo's `aidw` directory through an optional `<target>/aidw.config.yaml` pointer, so config, prompt overrides, `conventions.md` and the default `agent_configs_dir` all move together behind one fail-closed resolution with no fallback.

| Decision | Why it matters |
|----------|---------------|
| `aidw/paths.py:resolve_aidw_dir` is a leaf beside `TargetRepo.resolve` that imports no `aidw` module, returning an `AidwDir` whose `usable_path()` is `None` once the pointer is refused | It is the one resolution every other consumer reads, and it cannot participate in the `target_config -> runner -> workflows` import cycle. A refused pointer has no usable directory, which is what makes "no fallback" expressible without a second code path. |
| `aidw/target_config.py:resolve_config_path` is the only place `<aidw_dir>/config.yaml` is composed | `resolve_workflow_config`, `resolved_gate_block`, `aidw tasks`, `config show` and doctor's config-reading checks therefore cannot read a different file than the workflows. |
| `load_and_resolve` is the primitive; `resolve_workflow_config` survives unchanged as the workflows' seam delegating to it | The shared preflight's `RUNG_CONFIG` keeps its name, signature and refusal contract, and `check_compatibility` stays on the workflow path only (cli's `tasks`/`config show` still pass no toolkit version). |
| The pointer default for `paths.agent_configs_dir` is materialised as a resolved leaf with `source == "default"` through an additive keyword-only parameter on `resolve_config` | `validate_paths` and `agent_configs_override` both see it without a signature change, a declared value still wins, and with no pointer the leaf stays unset so `ResolvedConfig`/`config_hash` are byte-identical. |
| The aidw dir is threaded into prompt/inventory consumers as an additive keyword-only `aidw_dir=None` | The frozen `(toolkit_root, target_root, name, explicit_path)` contract, `tests/test_runner.py`'s positional calls and `tests/test_cli.py`'s four-argument `exec` spy stay untouched. |
| The conventions channel resolves its second source internally against `resolve_aidw_dir(repo_root).usable_path()`, keeping `CONVENTIONS_SOURCES`' literal pair | `conventions.md` is the one channel with no caller-supplied directory, so it must follow the pointer itself; a bad pointer degrades to "no conventions" without ever reading `<target>/aidw/conventions.md`, and a absent file stays the normal "no conventions yet" state (D16 unchanged). |
| `aidw doctor` renders `pointer` / `default` / `absent` on both target-side lines (`target config`, `compat status`) | A surprising resolution is debuggable and E8.3's invariant holds: the two lines cannot disagree about which file the verdict was made against. A bad pointer is a FAIL, never `absent`. |

**Where it fits in the roadmap:** Second task of Epic C2 (Config location/version) in phase 07 (Configurable chains). It implements the resolution C1.1's design row Z35 and `docs/chain-contract.md` §2.1 fixed, and it is the prerequisite for C2.2 (schema version 2 and the `chains:` gate) and C7.2 (this repo's own `aidw.config.yaml` dogfood). It ships the mechanism, not a chain engine.

**Scope:** Config discovery and the relocation of the whole tracked convention — `aidw/paths.py`, `aidw/target_config.py`, `aidw/runner.py`, `aidw/doctor.py`, `aidw/prompts.py`, `aidw/cli.py`, `aidw/agents.py`, `aidw/inventory.py`, `docs/target-repo-config.md` and their tests, plus the `design.md` §17 row the traceability stage appended. It deliberately stops short of a schema bump, chain code, deleting the hardcoded chains, and creating this repository's own pointer.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/paths.py` | Modified | Adds `AidwDir` and `resolve_aidw_dir(target_root)`: the pointer is read from the resolved target root, an absolute `aidw_dir` wins, and a missing directory/config, unknown key, non-mapping file or non-string value is one returned error naming both the pointer file and the missing path; `usable_path()` exposes no directory for a refusal. |
| `aidw/target_config.py` | Modified | Adds `resolve_config_path`, `load_and_resolve` and the pointer-default `agent_configs_dir` leaf via an additive keyword-only parameter on `resolve_config`; every hardcoded `<repo>/aidw/config.yaml` composition in this module routes through the new resolution. |
| `aidw/runner.py` | Modified | `resolve_prompt`'s shadow level 2 resolves against the relocated `<aidw_dir>/prompts/` through an additive keyword-only `aidw_dir=None`; the function stays a pure Path-existence leaf. |
| `aidw/doctor.py` | Modified | Six config-reading checks read through the single resolution; `target config` and `compat status` share the provenance rendering (`pointer` / `default` / `absent`) and both FAIL on a bad pointer naming the pointer file and the missing path. |
| `aidw/prompts.py` | Modified | The D16 conventions channel resolves its second source against `resolve_aidw_dir`'s usable path at read time (labelling the source by its real relative path) and `resolved_gate_block`'s config half reads through `resolve_config_path`, keeping the documented never-fail-on-config degrade. |
| `aidw/cli.py` | Modified | `tasks`, `config show`, `prompts list` and `prompts check` read the relocated config and prompt-override tree; `config show` keeps its own `config file:` wording. |
| `aidw/agents.py` | Modified | `prompt_template_dirs` takes the relocated prompt-shadow directory through an additive keyword-only parameter. |
| `aidw/inventory.py` | Modified | The prompt/script override tree and the inventory entry that exposes it follow the relocated aidw dir. |
| `docs/target-repo-config.md` | Modified | Documents the `aidw.config.yaml` pointer: type, default, refusal wording, no-fallback rule, the relocated members, `conventions.md` following `aidw_dir`, and the doctor provenance tokens. |
| `design.md` | Modified | Appends the `07-C2.1` resolved-decisions row (`Z37`) recording the implementation and each choice the task left open. |
| `tests/test_target_config.py` | Modified | Pointer discovery, the byte-identical no-pointer resolution, the pointer-default `agent_configs_dir` leaf, the workflow seam and the compatibility-refusal path. |
| `tests/test_doctor.py` | Modified | Provenance rendering per case on both target-side lines, bad-pointer FAILs, and the pointer cases for the gates-heading, architecture-trigger, path-scoped-trigger and specs-dir checks. |
| `tests/test_paths.py` | Modified | Aidw-dir resolution property tests: pointer present/absent, relative vs absolute, and every malformed-pointer refusal naming both paths with no fallback. |
| `tests/test_prompt_resolution.py` | Modified | A pointer shadow wins over the toolkit default, the no-pointer shadow still wins, and the relocated override tree is reported by the plan, the inventory and `prompts list`. |
| `tests/test_conventions_injection.py` | Modified | The channel and `resolved_gate_block` read the relocated `conventions.md` under a pointer, the absent-file degrade stays green, and a bad pointer does not fall back to `<target>/aidw/conventions.md`. |
| `tests/test_target_repo_config_doc.py` | Modified | Pins the pointer section's type/default/refusal wording and that `aidw_dir` is not a `config.yaml` key. |
| `docs/task-prompts/07-C2.1-prompt.md` | Modified | Task prompt authored and committed by the workflow before implementation; the source of this task's scope and non-goals. |
| `docs/tasks/07 - Configurable chains.md` | Modified | Roadmap entry settled by the workflow before implementation (the resolved-leaf mechanism in the Done-when/Deliverable/Notes). The checkbox tick belongs to the roadmap stage. |

---

## Verification Results

All gates were run through `aidw gate run` with the same scope: `--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks --ignore docs/task-prompts`, against tree `389dd1f8666c`.

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass — `Checked 19 packages in 0.49ms` (gate `install`, tree `389dd1f8666c`, stage `record-implementation-results`, 2026-12-01T21:36:44Z) |
| Test | `uv run --frozen pytest` | ✅ Pass — `2797 passed in 51.28s` (cited from gate `suite`, tree `389dd1f8666c`, stage `update-traceability`, 2026-12-01T21:36:16Z; reported `reused` for this same tree and scope, not re-run) |
| Doctor | `uv run aidw doctor` | ✅ Pass — `25 checks: 0 failed, 2 warning(s)` (gate `doctor`, tree `389dd1f8666c`, stage `record-implementation-results`, 2026-12-01T21:36:47Z) |
| Agents validate | `uv run aidw agents validate --strict` | ✅ Pass — `11 agent config(s): 0 error(s), 0 warning(s)` (gate `agents`, tree `389dd1f8666c`, stage `record-implementation-results`, 2026-12-01T21:36:48Z) |
| Prompts check | `uv run aidw prompts check` | ✅ Pass — `resolved repo prompts: 0 error(s), 0 warning(s)` (gate `prompts`, tree `389dd1f8666c`, stage `record-implementation-results`, 2026-12-01T21:36:48Z) |
| Whitespace | `git diff --check` | ✅ Pass — no output, exit 0 |

No **lint** and no **build** gate is configured: this repository's `AGENTS.md` gate list has neither, so those template rows are absent rather than invented.

The two doctor warnings are the existing `git` warning (`branch 07-C2.1, dirty working tree`) and the missing optional `.mcp.json`; neither is a failure and neither is introduced by this task.

### `uv run --frozen pytest` (full suite)

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 2797 | ✅ Pass (`2797 passed in 51.28s`) |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `uv run --frozen pytest tests/test_paths.py tests/test_target_config.py tests/test_doctor.py tests/test_prompt_resolution.py tests/test_conventions_injection.py tests/test_target_repo_config_doc.py` | ✅ Pass — `575 passed in 8.43s` (gate `smoke`, tree `389dd1f8666c`, stage `record-implementation-results`, 2026-12-01T21:36:57Z) |
| Pointer resolution is fail-closed and names both paths, with no fallback | ✅ Pass — covered by the task-scoped run above (`tests/test_paths.py`, including the conventions-channel bad-pointer case) |
| The whole convention relocates (config, prompts, `conventions.md`, `agent-configs/` default) | ✅ Pass — covered by the task-scoped run above |
| No-pointer resolution is byte-identical (`resolved.to_dict()`, `config_hash`) | ✅ Pass — covered by the same run (`tests/test_target_config.py::test_neither_pointer_nor_aidw_resolves_byte_identically`) |
| `aidw doctor` prints `pointer`/`default`/`absent` and FAILs on a bad pointer | ✅ Pass — covered by the same run and by the `doctor` gate |
| `git status --porcelain` shows changes only under the Deliverables paths plus `design.md`, the task prompt and the roadmap entry | ✅ Pass — observed change set is the eight `aidw/*.py` deliverables, `design.md`, `docs/target-repo-config.md`, the six test files, `docs/task-prompts/07-C2.1-prompt.md`, `docs/tasks/07 - Configurable chains.md` |

---

## Deviations observed during recording

- **The full suite was cited, not re-run** — `aidw gate run suite` reported `reused: gate 'suite' passed for tree 389dd1f8666c at 2026-12-01T21:36:16Z by stage 'update-traceability' (2797 passed in 51.28s)` for this same tree and scope. The task-scoped suite was run once here because the task prompt names it as its own gate.
- **This is a re-record after a fix** — an earlier recording of this stage observed `1 failed, 2795 passed` from `tests/test_conventions_injection.py::test_a_bad_pointer_does_not_fallback_to_the_default_conventions_file`, where the conventions channel still fell back to `<target>/aidw/conventions.md` under a malformed pointer. The channel now resolves through `resolve_aidw_dir(...).usable_path()` and the same test passes in this run (`575 passed`); the failure is gone, not waived.
- **`design.md` and the roadmap entry are in the change set but not in the task prompt's Deliverables** — `design.md`'s `Z37` row was appended by the traceability stage and the roadmap entry was settled by the workflow before implementation; neither was touched during recording.
- **No lint or build gate exists** — the template's example `Build`/lint rows were deleted rather than invented.

---

## Non-Goals (NOT implemented)

- ❌ C2.2 (`schema_version: 2` and the `chains:` gate) — `SUPPORTED_SCHEMA_VERSION` is not bumped and no `chains:` handling is added.
- ❌ C3.x (`chain_registry` validator) and C4–C6 (engine, gate/script steps, resume/from) — no chain code.
- ❌ C7.1 (delete `aidw/workflows/run.py`, ship `chains.example.yaml`) — the hardcoded chains remain.
- ❌ C7.2 (dogfood: this repo's own `aidw.config.yaml` and `docs/aidw/config.yaml`) — the mechanism ships, this repo's pointer does not.
- ❌ No `paths.agent_configs_dir` change for the no-pointer case (N1 keeps it `unset`; `EXPECTED_DEFAULTS["agent_configs_dir"] == "unset"` stays green).
- ❌ No commit, push, or pull request — the `/pr` stage owns delivery.
