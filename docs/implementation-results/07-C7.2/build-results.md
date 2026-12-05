# Build Results — C7.2: Dogfood: this repository runs its own chains from config

**Branch:** `07-C7.2`
**Date:** 2026-12-05
**Spec:** `design.md` §12.1 ("The resolved target config"), §3.2 ("`aidw/` means two things"), §17 (Z35, Z36, Z73; new row Z74); `docs/target-repo-config.md` ("The `aidw.config.yaml` pointer")
**Pull request:** not yet opened — the /pr stage records it here once the PR exists

## Summary

**Purpose:** Make this repository its own first target — running the three reference chains from a
declared config placed behind the root `aidw_dir` pointer, so the chains are real behaviour here
without the config shipping inside the `aidw` Python package.

| Decision | Why it matters |
|----------|---------------|
| Root `aidw.config.yaml` declares exactly `aidw_dir: docs/aidw` and nothing else | The pointer's whole-convention rule: one key, no fallback, so `aidw/` stays pure package content and `docs/aidw/config.yaml` cannot reach the wheel (design §3.2, §12.1, `docs/target-repo-config.md`) |
| `docs/aidw/config.yaml` carries `schema_version: 2` plus the three `chains:` and **no** `paths:` block | `chains:` is gated on v2 (design §17 Z36); an undeclared `paths.specs_dir` is what keeps `Design N` resolving against the root `design.md` |
| `docs/aidw/agent-configs/.gitkeep` is a tracked deliverable | The pointer makes `paths.agent_configs_dir` a *set* read-path at `source: default`; a missing one fails `validate_paths` and `aidw doctor`, which would redden CI's doctor gate (design §17 Z73) |
| `aidw/conventions.md` was `git mv`-ed to `docs/aidw/conventions.md` with its header sentence rewritten | `aidw/prompts.py:read_conventions_sources` resolves `<aidw_dir>/conventions.md`; a decoy left at the old path is read by nothing and would silently degrade the five-prompt injection to root `AGENTS.md` alone (design §17 Z73) |
| The config's chains are compared to `chains.example.yaml` by parsed document, not by bytes | The reference's inline comments are prose; its composition is the contract. A prose edit to either file must not be a false red |
| `aidw run --list`'s real output replaces the "until C7.2 … `no chains configured`" README sentence | The stale sentence would be false in this checkout; the tutorial now shows the three chains instead of an empty state |

**Where it fits in the roadmap:** Phase 07 ("Configurable chains"), epic C7, entry C7.2 — the last
task of the epic; there is no C7.3. It depends on C2.1 (the `aidw_dir` pointer and its
whole-convention rule), C7.1a (the delete-hardcoded-chains decision), C7.1b and C7.1c (the
config-first chain reference the guide now teaches). C7.2's preflight fixed the entry's scope as
design §17 Z73; this branch appends the implementation row Z74. Phase 08 (merge readiness) is a
separate phase and is not touched here.

**Scope:** Five tracked artefacts (the pointer, the relocated config, the `agent-configs/`
placeholder, the moved conventions file, and the README tutorial update), plus three test suites
and `design.md` §3's tree and §17. It deliberately stops short of any `aidw/` code change, any new
chain, any engine/CLI/loader change, and any edit to `chains.example.yaml`,
`docs/chain-contract.md` §2.1/§3/§5, `docs/target-repo-config.md` or the roadmap.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw.config.yaml` | Created | The repo's own pointer: one key, `aidw_dir: docs/aidw`, no fallback |
| `docs/aidw/config.yaml` | Created | `schema_version: 2` plus the three example chains (`task-to-pr`, `review-and-fix`, `prompt-to-fix`) and no `paths:` block |
| `docs/aidw/agent-configs/.gitkeep` | Created | Tracks the empty directory the pointer's `paths.agent_configs_dir` default resolves to |
| `docs/aidw/conventions.md` | Renamed | Moved from `aidw/conventions.md` by `git mv`; header sentence now names its relocated path, the `aidw_dir: docs/aidw` pointer and the D16 order after root `AGENTS.md` |
| `aidw/conventions.md` | Deleted | The pre-pointer location is gone, so `read_conventions_sources` cannot be decoyed |
| `tests/test_target_config.py` | Modified | Three dogfood cases: pointer provenance + default `agent_configs_dir` leaf with zero issues; the config equals `schema_version: 2` + the example's `chains:` and no other key; the relocated conventions file exists with no decoy at `aidw/conventions.md` |
| `tests/test_doctor.py` | Modified | `test_c72_this_repos_target_config_is_the_relocated_pointer_config` — `_check_target_config(repo_root)` is OK, naming `docs/aidw/config.yaml (pointer)` and `schema version 2 (config)`, with no read-path FAIL |
| `tests/test_packaging.py` | Modified | `test_the_repo_config_and_its_pointer_are_dev_time_payload` — the four tracked paths ride the sdist and neither config file reaches the wheel; `FORCE_INCLUDED` unchanged |
| `README.md` | Modified | Deletes the "no `aidw/config.yaml` of its own until C7.2 / `no chains configured`" sentence; shows the three chains `aidw run --list` prints here (plain `aidw`, dual-role note untouched) |
| `design.md` | Modified | §3's tree names the new tracked files and `docs/aidw/` members; §17 gains the Z74 implementation row (§12.1 verified, not edited) |
| `docs/task-prompts/07-C7.2-prompt.md` | Created | The derived task prompt for this task (committed before implementation) |

---

## Verification Results

### Top-level verification

Gate outcomes were recorded through `aidw gate run` against tree `06ac09baf209…` with the scope
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks
--ignore docs/task-prompts`.

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ Pass (`Checked 19 packages`, exit 0) |
| Build | `uv build --out-dir <tmp>` | ✅ Pass (sdist `aidt-1.7.0.tar.gz` + wheel `aidt-1.7.0-py3-none-any.whl` built; gate `build`, tree `06ac09baf209`, stage `record-implementation-results`, 2026-12-05T19:56:54Z) |
| Test | `uv run --frozen pytest` | ✅ Pass (`3309 passed in 63.73s (0:01:03)`; **reused** gate `suite`, tree `06ac09baf209`, stage `update-traceability`, 2026-12-05T19:55:45Z — same tree, same scope) |
| Doctor | `uv run --frozen aidw doctor` | ✅ Pass (`26 checks: 0 failed, 2 warning(s)`, exit 0; gate `doctor`, tree `06ac09baf209`, stage `record-implementation-results`, 2026-12-05T19:56:43Z) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ Pass (`12 agent config(s): 0 error(s), 0 warning(s)`; gate `agents-validate`, same tree, 2026-12-05T19:56:49Z) |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ Pass (`resolved repo prompts: 0 error(s), 0 warning(s)`; gate `prompts-check`, same tree, 2026-12-05T19:56:49Z) |
| Whitespace | `git diff --check` | ✅ Pass (no output, exit 0) |

The two doctor warnings are pre-existing and unrelated to this task: `[ warn ] git — branch 07-C7.2,
dirty working tree` (expected: this branch is uncommitted at record time) and
`[ warn ] mcp config — missing …/.mcp.json` (present before this task; recorded by C7.2's preflight
P11 as the pre-existing warning).

### `uv run --frozen pytest` (full suite)

Every row is derived from the single full-gate run cited above; no subset was re-invoked to obtain
a count.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3309 | ✅ Pass (`3309 passed in 63.73s (0:01:03)`) |
| `tests/test_target_config.py` (new C7.2 cases) | 3 | ✅ Pass — included in the full-suite run above, not separately invoked |
| `tests/test_doctor.py::test_c72_this_repos_target_config_is_the_relocated_pointer_config` | 1 | ✅ Pass — included in the full-suite run above, not separately invoked |
| `tests/test_packaging.py::test_the_repo_config_and_its_pointer_are_dev_time_payload` | 1 | ✅ Pass — included in the full-suite run above, not separately invoked |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| `aidw.config.yaml` declares only `aidw_dir: docs/aidw` | ✅ One key, no fallback directory |
| `docs/aidw/config.yaml` is `schema_version: 2` + the example's `chains:` and no `paths:` block | ✅ Asserted by `test_this_repos_chains_are_the_example_chains_and_no_other_key` |
| `docs/aidw/agent-configs/` exists and is tracked | ✅ `.gitkeep` present; asserted by `test_the_repo_config_and_its_pointer_are_dev_time_payload` (sdist entry) |
| `aidw/conventions.md` no longer exists; `docs/aidw/conventions.md` does | ✅ `ls aidw/conventions.md` → "No such file or directory"; asserted by `test_this_repos_conventions_file_is_the_relocated_one_with_no_decoy` |
| `aidw run --list` prints the three chains with their declared inputs | ✅ `task-to-pr`, `review-and-fix`, `prompt-to-fix` (exit 0) |
| `aidw doctor` exits 0 with the `chains` line OK and no read-path FAIL | ✅ `[ ok ] chains — 3 chain(s) valid; no protected gate is approved`; `[ ok ] target config — …/docs/aidw/config.yaml (pointer) — schema version 2 (config)`; exit 0 |
| `grep -n 'until C7.2' README.md` returns nothing | ✅ No match (exit 1) |
| `design.md` §3 names the new files and §17 has the Z74 row | ✅ §3 tree lines added; `Z74` row present at `design.md:2440` |

---

## Deviations observed during recording

- **The full test gate was reused, not re-executed** — requesting gate `suite` for the same tree
  (`06ac09baf209`) and the same `--ignore` scope returned
  `reused: gate 'suite' passed for tree 06ac09baf209 at 2026-12-05T19:55:45Z by stage
  'update-traceability' (3309 passed in 63.73s (0:01:03))`. It is this run's own recorded
  observation of this exact content and is cited with that origin rather than bought again.
- **This repo's gate list has no build command** — `AGENTS.md` names sync, pytest, doctor,
  `agents validate --strict` and `prompts check`. The template's Build row is filled with
  `uv build --out-dir <tmp>`, which exercises the packaging assertion
  (`test_the_repo_config_and_its_pointer_are_dev_time_payload`) against a real sdist and wheel.
- **`docs/task-prompts/07-C7.2-prompt.md` is part of the change set relative to `main`**, though it
  is the prompt rather than the implementation; it was committed on this branch before the
  implementation work and is listed for completeness.
- **`docs/implementation-results/07-C7.2/preflight.md` is not in this change set** — it was
  committed ahead of this branch and is byte-identical to `main`.

---

## Non-Goals (NOT implemented)

- ❌ Phase 08 (merge-readiness, `docs/tasks/08 - Merge readiness.md`) — a separate phase; C7.2
  closes epic C7 and phase 07, and there is no C7.3.
- ❌ `chains.example.yaml` is not edited — it stays byte-identical, because it is reference config
  (design §17 Z68); the repo's own config is a copy in composition only.
- ❌ No new chain beyond the three, and no engine/CLI/loader change — `aidw/` is untouched.
- ❌ No edit to `docs/chain-contract.md` §2.1/§3/§5 or `docs/target-repo-config.md` — the contract
  is settled by C2.1/C8.1.
- ❌ No roadmap entry edit — `docs/tasks/` is `I7`'s byte-exclusive file (W1.1/Z13). The C7.2
  checkbox flip belongs to the `/update-roadmap` stage.
- ❌ No commit, push or pull request from this stage — `/pr` owns delivery.
