## 15. Testing strategy for AIDT

- `pytest` is the only verification: `AGENTS.md` configures no linter, formatter or
  type-checker, and none is added inside an unrelated task. `pyproject.toml` sets
  `testpaths = ["tests", "prompts/scripts/review-followup/tests"]` — the second path covers the
  bundled script tests, which must stay stdlib-only so the scripts remain copy-portable. `addopts
  = "-q -n auto"`; `-n0` forces a serial run. CI (`.github/workflows/ci.yml`) runs
  `uv sync --frozen`, `uv run --frozen pytest` and `uv run --frozen aidw doctor` (D21).
- `uv sync --frozen` makes a stale `uv.lock` a failure rather than a silent update. The suite is
  dominated by `git` process spawns in temporary repos (~300 per run), so repository fixtures
  reuse an identity and avoid per-repo `git config`; a new spawn on a hot path is measured, not
  assumed.
- Unit coverage, per module:
  - `prompts.py`: frontmatter stripping, `$n` substitution, no-op on `$runner`/`$pr`,
    convention injection, missing-argument errors.
  - `config.py`: schema validation, allowlist rendering, independence warnings, strict failures,
    the target override directory's shadow-by-id semantics.
  - `target_config.py`: loader fail-closed behavior, layered resolution with provenance,
    compatibility refusals, read-path vs write-target classification, `config_identity`.
  - `agents.py`: exact argv construction for every flag combination (golden tests).
  - `stage_registry.py`: default plan expansion, loop bounds, parallel-group validation, and the
    overlay rules of §12.2.
  - `runner.py`: `resolve_prompt`'s four-level precedence.
  - `state.py`: write/read round-trip, resume selection, schema-version guard, additive fields.
  - `lock.py`, `layout.py`, `paths.py`: lock keying, workspace layout guards, root resolution.
  - `roadmap.py`: checkbox parsing against fixture markdown, and the format contract parsed out
    of `docs/specs/roadmap-format.md` so doc and parser cannot drift.
  - `inventory.py`: required prompts/scripts present; foreign-tree sentinel; `AIDW_SCRIPTS_DIR`.
  - `github.py`: argument construction for the bundled scripts (execution mocked) and the
    `github.*` config handoff.
  - `verdict.py`, `findings.py`: the fail-closed parsers behind §8.3 and §10.
  - `verification.py`: content-tree identity and gate-outcome reuse/citation.
  - `tests/test_baseline_verbatim_golden.py`: the D5 freeze (§7.2), against the
    `baseline-verbatim` tag.
- A `--dry-run` for every workflow that performs no writes and prints the planned argv/actions is
  the primary integration seam; tests assert the dry-run plan. `fixtures/target-repo/` is the
  fixture target repo those tests point at: the override mechanism, the stage model and the
  roadmap format are only proven by running the real workflows against a repo that is not this
  one.
- **No test invokes a real Pi model.** The argv/plan is faked and asserted.

### 15.1 Model-effectiveness evaluation harness (planned)

Model pins in `agent-configs/` are chosen, not measured. A separate, opt-in harness
(`model-evals/`) will run the model-sensitive stages one at a time against immutable fixtures,
sweep a model matrix, and grade each run with deterministic graders first — reusing
`aidw/verdict.py`, `aidw/findings.py`, git scope checks and hidden tests — a held-out LLM judge
second, and human rubric export last. It is deliberately **outside** the pytest gate and CI: it
is the one component that *does* invoke real Pi models, so it never shares `tests/`'s
fake-argv/plan seam, and this section's no-real-model rule is scoped to the test suite, not to
this tool. The design of record is `docs/specs/model-evals.md`; the work is ordered in
`docs/tasks/09 - Model evals.md`; the decision — including the Python-first/TypeScript-second
coding-fixture split — is §17 Z45.

---

## 16. Build state

The phased build plan this document carried through v1 completed with the extraction tasks E0–E8
and is now historical; it is not repeated here. What replaces it is the current state, because
that is what a reader of this document needs:

| Capability | State | Evidence |
|---|---|---|
| Two roots, workspace/state root, worktree model | Implemented | `aidw/paths.py`, `aidw/layout.py`, `aidw worktree`, §1.1 |
| Target config: loader, provenance, compatibility, path rules | Implemented | `aidw/target_config.py`, `docs/specs/aidw-config.schema.json`, §12.1 |
| Config-driven stages, prompt resolution, per-stage overrides | Implemented | `aidw/stage_registry.py`, `aidw/runner.py`, §12.2–§12.3 |
| All six workflows, the chains, gates, resume | Implemented | `aidw/workflows/`, §8 |
| Run state under the state root, per-worktree lock, gate reuse | Implemented | `aidw/state.py`, `aidw/lock.py`, `aidw/verification.py`, §9 |
| Frozen GitHub contracts as per-repo config with frozen defaults | Implemented and guarded | `aidw/github.py`, `tests/test_baseline_verbatim_golden.py`, §7.2 |
| Packaging, console script, tag releases, pins | Implemented | `pyproject.toml`, `docs/releasing.md`, §12.5 |
| Documentation | In progress | this rewrite (E9.1); the contract docs and README follow (E9.2, E9.4) |
| Merge-readiness assessment (`aidw assess`) | Planned — nothing implemented | `docs/specs/merge-readiness.md`, §8.7, §17 Z39; Phase 08 in `docs/tasks/` |
| Model-effectiveness evals (`model-evals/`) | Planned — nothing implemented | `docs/specs/model-evals.md`, §15.1, §17 Z45; Phase 09 in `docs/tasks/` |
| Run observability (presentation layer) | In progress — taxonomy, derived index, CLI views and the `aidw dashboard` TUI implemented (Phase 10 OB1–OB4); HTTP view pending | `docs/specs/run-observability.md`, §17 Z84; Phase 10 in `docs/tasks/` |

Remaining roadmap work — E9.2 (contract-doc finish), E9.3 (move `EXTRACTION.md` to
`docs/history/`), E9.4 (README rewrite) — is tracked in this repo's own roadmap (`docs/tasks/`).
The product-side cutover (MF.1–MF.6) belongs to that product repo's roadmap and is not restated
here.

---

