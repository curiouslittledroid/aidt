# Summary — X3.1: A path-scoped stage must be reachable by the change set that needs it

## 1. The problem it was solving

`aidw implement` carries two path-scoped stages, `I3` and `I4 update-architecture`, and both
gate themselves with `when=WHEN_PATHS_CHANGED`: they run only if some changed path matches a
declared `when_paths` prefix. `I4`'s registry default is `when_paths=("docs/architecture",)`,
which is the stage's **own write target**. The trigger could therefore fire only once the
architecture documents had already moved — the exact opposite of the case that needs it. For a
change set that *requires* those documents regenerated (a new Lambda, a new table, a new route)
the stage self-skipped.

The second half of the defect was that the operator had no override. `withhold_stage` evaluated
`paths_changed_reason` independently of the `--from` index, so `--from update-architecture` did
not rescue the stage either: an explicit instruction naming the stage was discarded by a path
heuristic that could not see what the operator knew.

The build results record this as a live failure, not a theory. In the `mythical-forge`
`04-B4.1` runs, `I4` twice recorded `skipped — no changed path matches the declared when_paths
(docs/architecture)`, `I2 test` then failed its in-scope criterion, and `I6 pr` was withheld —
twice. Both sides believed the other owned the regeneration, and no stage could make the gate
green.

## 2. The core idea

The central decision was that **an explicit `--from <stage>` wins over that stage's own
`when=WHEN_PATHS_CHANGED` token**: the operator naming a stage is evidence the path heuristic
cannot have. Everything else follows from two constraints placed on that idea immediately.

First, the override is **per-stage and narrowly scoped**. Only the named stage is forced; every
other path-scoped stage still withholds per its own `when_paths`. And it overrides
`WHEN_PATHS_CHANGED` only — never `WHEN_EVIDENCE_GREEN`, so `--from update-roadmap` still
withholds `I7` on red gates and H3.2's fail-closed tick stays non-forcible.

Second, the rule was made **pure and moved into `aidw/verification.py`**, as
`withhold_paths_reason(changed, declared, *, forced=False)`. The roadmap's test list puts the
unit test in `tests/test_verification.py`, and the matcher belongs beside the `_excluded` /
`normalise_ignore` logic it reuses. The workflow keeps `paths_changed_reason` as a thin wrapper,
so existing callers and tests are untouched. Because `forced` returns "run" before the change
set is inspected, a forced stage also pays none of the three read-only `git` spawns that
`change_set_paths` performs — a cost the repository's own guidance about git-dominated suite
runtime made worth designing around.

Rather than widen `I4`'s self-defeating default — which would have been a product literal — the
change makes the existing default **reachable** (`--from`) and **diagnosable** (`aidw doctor`).

## 3. What was built, piece by piece

The rule itself lives in `aidw/verification.py`, which gains `withhold_paths_reason` and
`declared_path_prefixes`, and whose module docstring now names the path-scoped-stage job. This
is where the forced-vs-withhold decision is decided, purely: no I/O, no input mutation.

The wiring lives in `aidw/workflows/implement.py`. `paths_changed_reason` and
`_declared_prefixes` became thin wrappers over the pure rule; the new `forced_by_from(entry,
index)` answers "did `--from` name *this* stage?"; `withhold_paths_stage(entry, *, forced=...)`
short-circuits to "run" for a forced stage without calling `change_set_paths`; and
`withhold_stage(entry, index)` plus **both** dispatch sites — the serial `execute` path and the
`--parallel` member filter — thread the plan index through. The index matters: it is the
re-derived plan index from `from_index` (E4.5b) with the registry name as fallback, because a
repo-added stage declared before the named one shifts every later position, and forcing by a
registry-name index would force the wrong stage. A non-forced skip keeps S1.1/S1.2's shape
exactly: `skipped`, `error` unset, the reason in `SKIP_REASON_KEY` naming the prefixes, and no
`state.status`/`state.resume` write.

Diagnosability lives in `aidw/doctor.py`. A new advisory check, `_check_path_scope_write_target`
(with `_path_scoped_write_target`), WARNs under `path-scoped trigger` when a path-scoped stage
**declares** a non-empty `when_paths` set whose every prefix lies inside that stage's own
resolved write target. It reads the declared set only, so an absent `when_paths` key — the
toolkit default — stays silent, and an explicit `[]` is already WARNed by
`_check_architecture_trigger`, so nothing is double-warned. "Inside" is keyed on the resolved
`paths.architecture_dir`, not the literal default, so a repo with a custom `architecture_dir` is
judged against where it actually writes. The write target is associated with the stage through
the registry rather than by assuming a stage id equals a `WRITE_TARGETS` short name
(`architecture_dir` maps to `"architecture"`, not to `I4`). The check is read-only, fails
nothing, and changes no exit code.

The documentation side came in two pieces. `aidw/stage_registry.py` gained a comment-only change
on `I4`'s `when_paths` trigger stating what it can and cannot fire on and naming
`--from update-architecture` as the reachable path — the default itself is deliberately
unchanged. `design.md` §8.2's path-gate rule gained the `--from` override and the doctor
self-defeating-shape warning, and §17 gained a new row for this task under **`Z26`**, which
records the prompt-fixed decisions (override scope, pure-decision home, "silent on the toolkit
default", resolved-path-not-literal, the id itself, and the comment-only registry change).

Four test modules hold the proof, described in the Verification section below. Docstrings cite
`Z26` so the decision and the code stay linked.

## 4. What it deliberately did not do

- **It did not touch `aidw/cli.py`.** X3.2 (`--help` must not admit rejected argument shapes) is
  the neighbouring task, and its help text and argument parsing are out of scope here.
- **It did not change `I4`'s default `when_paths`, the `when=` token vocabulary, or the path
  matcher.** The trigger keeps its self-defeating default; the comment documents it and the
  `--from` override plus the doctor WARN make it reachable and diagnosable.
- **It did not let `--from` bypass `I7`'s `WHEN_EVIDENCE_GREEN` gate or any gate verdict.**
  `withhold_tick` is untouched, so the fail-closed tick stays gated by evidence, not by operator
  instruction.
- **It did not edit `docs/workflow-stages.md`, `docs/target-repo-config.md` or
  `docs/schema/`.** No stage structure, config key or token changed, so their drift checks stay
  green with no edits.
- **It added no new surface.** No stage id, `when=` token, config key, `paths.*` key,
  state-schema field, prompt file or agent id; `STAGE_IDS`, `REQUIRED_PROMPTS` and the
  `--dry-run` plan output stay byte-identical. The only observable addition is one advisory
  doctor WARN that fails nothing.
- **It did not flip the roadmap checkbox or open a pull request.** Those belong to the update-
  roadmap and delivery stages.

## 5. Verification

All gate commands are the repository's own, run through `aidw gate run <key>` against the working
tree `56907cdc7780` — the task-prompt commit plus the uncommitted implementation, test and
document changes — on 2026-11-30. The build results record no failure among them.

`uv sync --frozen` passed (`Checked 19 packages in 0.46ms`, gate `install`), and
`uv run --frozen pytest` **passed with `2603 passed in 45.89s`**. That suite result was not
re-run by the recording stage: it is cited from gate `suite` for the same tree and the same
declared scope, recorded by stage `impliment-task` at 2026-11-30T10:13:16Z, and
`aidw gate run suite` printed `reused`. The build results state this explicitly as a deviation,
so the number describes an earlier recording on the identical tree rather than a fresh run.
`uv run --frozen aidw doctor` exited 0 with `25 checks: 0 failed, 2 warning(s)`; both warnings
are pre-existing/environmental — a dirty working tree on `04-X3.1` and a missing `.mcp.json` —
and the new `path-scoped trigger` check reports `ok — no declared when_paths set lies wholly
inside its stage's write target`, so the toolkit repo itself shows no new WARN.
`uv run --frozen aidw agents validate --strict` passed with `11 agent config(s): 0 error(s),
0 warning(s)`; `uv run --frozen aidw prompts check` passed with `43 file(s)` and
`resolved repo prompts: 0 error(s), 0 warning(s)`; `git diff --check` was clean. The configured
template's Build row was satisfied with `uv build --out-dir <tmp>`, which produced
`aidt-1.6.1.tar.gz` and `aidt-1.6.1-py3-none-any.whl`; the build results note that this command
is not in the repository's own gate list and was run because the template asks for it. There is
no lint or type-check row: `AGENTS.md` states pytest is the only verification and no linter,
formatter or type-checker is configured, so none exists to report.

The task-specific checks are all covered by that single full-suite run rather than by separate
selections: the pure decision (forced runs on a non-matching change set, another path-scoped
stage still withholds, purity, plus a property test) in `tests/test_verification.py`; the replayed
`04-B4.1` shape reaching `I4` through `--resume --from update-architecture`, the `--parallel`
path, the no-change-set short-circuit, the `WHEN_EVIDENCE_GREEN` non-override and the plan-shift
case in `tests/test_implement_workflow.py`; the new WARN, its silent cases and a still-zero
`run_doctor` exit in `tests/test_doctor.py`; and the §8.2 override wording plus the `Z26` row in
`tests/test_design_doc.py`.

One row is recorded **unverified**: the end-to-end `aidw implement <prompt> --resume --from
update-architecture` run that would exercise `I4` live on a change set not touching
`docs/architecture`. It is unverified because it requires a real Pi model invocation, which
`AGENTS.md` forbids a test from making and which the record stage does not run. That behaviour is
pinned by the replayed workflow test inside the full-suite run above, not exercised live here.
For the same reason, the per-selection test counts were not re-derived: a second run of the same
suite would buy no new evidence.
