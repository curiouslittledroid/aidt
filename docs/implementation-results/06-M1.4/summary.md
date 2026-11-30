# Summary — M1.4: Extract the shared workflow preflight into one helper

**Branch:** `06-M1.4`
**Build results:** `docs/implementation-results/06-M1.4/build-results.md`
**Spec:** design.md §8 (workflow specifications and the exit-code contract), design.md §12.1 (the
resolved target config), design.md §17 Z23(b) (the authorising decision)

## The problem it was solving

All five workflow orchestrators — `prompt`, `implement`, `review`, `fix` and `approve` — opened
their run with the same four-step refusal ladder: resolve the workflow config and refuse on its
issues, validate the stage list, load agents and refuse on errors or on warnings under
strict, then report declared-stage issues. That ladder was copy-pasted into each workflow, which
made the exit-code contract of design.md §8 a matter of five independent transcriptions rather
than one rule. Each copy could drift on its own: a change to `check_compatibility`, to the
strict-warning severity split, or to the `stages_entry.source == SOURCE_CONFIG` gate would have to
be landed five times, and any site it missed would silently return a different exit code or
different stderr bytes for the same broken repo.

Phase 06 decomposes those orchestrators, and M1.5–M1.9 replace each `run()` body with named phase
functions. That work needs the ladder to exist once, as a callable, so a phase function can call
it instead of reproducing it. So this task removes the duplication before the decomposition
starts, with the explicit constraint that the observable refusal contract does not move: same exit
codes, same stderr bytes, same order in which each workflow fires its refusals.

## The core idea

Extract the ladder as a **pure function returning a refusal instead of performing one**. The new
`aidw/workflows/preflight.py` exposes one function, `run_preflight`, and one dataclass,
`PreflightResult`, which carries the resolved config, the `workflows.<w>.stages` entry, the loaded
agents, a `refusal: tuple[int, str] | None` of exit code plus already-`format_issues`-formatted
stderr text, and the last rung run. The helper never prints, never exits and never writes run
state; the caller owns the three lines ``print(refusal[1], file=sys.stderr); return refusal[0]``,
which keeps each workflow's refusal contract visible at its own call site, as Z23(b) requires.

Everything else in the design follows from two consequences of that decision. First, because the
ladder does not complete in one go everywhere, the helper is **re-enterable** through
`stop_after`/`resume`, so a workflow can run a prefix, do its own check, and resume the remainder
without the refusals reordering. Second, because two workflows adjust warnings between the agent
load and the strict check, the helper accepts a `warnings_hook: (warnings, agents) -> warnings`
applied exactly at that seam — which keeps the ladder whole while leaving the workflow-specific
warning behaviour in the workflow. The alternative, a helper that owns printing and exiting, was
not taken: it would have had to encode prompt's split, implement's interleave and fix's rotation
append inside the shared module, which is the duplication this task exists to remove, wearing a
different name.

## What was built, piece by piece

**The helper module.** `aidw/workflows/preflight.py` now holds the four shared checks in the
code's actual order, which is not the roadmap shorthand: `resolve_workflow_config` and the
`config_issues` early return; `validate_stage_list`, gated on the stages entry having
`source == SOURCE_CONFIG`; `load_all` with the `ERROR`/`WARNING` split and the errors-or-strict
early return; then `declared_stage_issues`, behind the same `SOURCE_CONFIG` gate and after
`load_all` because it reads the agents dict. Its docstring cites design §8, §12.1 and Z23(b).

Three details inside the ladder are load-bearing rather than mechanical. The `load_all` rung
passes `override_dir=agent_configs_override(resolved_config, repo_root)`, so E4.6's declared
`paths.agent_configs_dir` continues to shadow toolkit agents by id, with unset still passing
`None`; dropping it would silently revert that feature. The config rung is parameterised by
`overrides=ConfigOverrides(...)`, because `aidw prompt`'s `--max-revisions` flag (design §12/H8)
must still reach `resolve_workflow_config` — a uniform resolve shape would drop the flag and
change the revision-loop plan. And the stage-list gate stays on `source`, not on emptiness or
truthiness, because an undeclared list must keep planning the registry defaults while an explicit
`stages: []` must report every core stage as removed.

**The five call sites.** All five workflows stopped inlining the ladder and now call the helper,
reusing its `resolved_config`, `stages_entry` and `agents` for the rest of their bodies rather
than resolving twice. `review.py` and `approve.py` each call it once and keep their gh/PR checks.
`fix.py` passes a `warnings_hook` that composes `_filter_force_model` first and then appends the
reviewer-rotation warning, which is exactly the order the existing code needed: the rotation
warning's text matches the filter's own predicate, and `--force-model` deliberately does not
override it, so filtering after appending would swallow it. `review.py` passes its `force_model`
filter through the same hook; prompt, implement and approve pass none, which is why an ordinary
strict run still sees every warning.

The two non-single-call workflows are where the re-entrancy earns its place. `prompt.py` keeps its
two separate sites: the config and stage-list prefix before `validate_paths`, then a resume after
the stale-base / predecessor / spec-gap / fetch block for `load_all` and the declared stages, so a
stale base still refuses with exit 4 before a bad agent config's exit 2 and a stale base still
leaves no run directory. `implement.py` splits its call around the E4.4 `validate_parallel_groups`
check, which needs the resolved config and must therefore sit after the config refusal but before
the stage list: prefix through the config refusal, the groups check, then resume through stage list
→ agents → declared settings.

**The test evidence.** A new `tests/test_preflight.py` is the helper's executable specification —
four refusal rungs in code order, the caller-owned refusal contract, re-entrancy, purity (the same
arguments and stub layout return an identical result twice and write nothing under the toolkit
`runs/` tree), and a stubbed layout whose declared `paths.agent_configs_dir` shadows a toolkit
agent by id, so a dropped `override_dir` fails the suite rather than passing quietly.

Re-routing the call sites moved which module owns the `load_all` call, and the existing fakes were
pointed at the old owner. So `tests/implement_workflow_harness.py` and `tests/fix_workflow_harness.py`
grew a shared `_patch_load_all` that installs the fake on both `aidw.workflows.preflight` and the
workflow, and the affected suites were retargeted through it. Two of them gained new tests that pin
the orders the split calls could have broken: prompt's stale-base-before-bad-agent-config, and
implement's config → parallel-group → stage-list. `tests/test_target_config.py`'s import-direction
assertion now follows the ladder to its new home. No refusal test's exit code or stderr text was
re-baselined, which is what makes the untouched refusal suites the proof that behaviour was
preserved rather than redefined.

## What it deliberately did not do

The helper owns the ladder and nothing else. Path validation and the
base-branch/dirty/predecessor/spec-gap/fetch block stay in `prompt.py`; `validate_parallel_groups`
stays in `implement.py`, interleaved where it was; review, fix and approve keep their gh/PR checks;
and the worktree-side `load_all` reloads stay in their workflows because they re-resolve
`agent_configs_override` against the worktree root rather than `repo_root`. These checks differ per
workflow, and moving them is the job of the later decomposition tasks, not of an extraction whose
whole value is that it changes nothing observable.

No `run()` body was restructured beyond replacing its inlined ladder with a helper call — M1.5
(`approve.run`) and M1.6–M1.9 are separate tasks. No new checker, status vocabulary, config key,
`REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry or CI gate was added, because this task creates no new
inventory or contract surface. And `design.md` is untouched with no new §17 row: Z23(b) already
authorised this extraction, so a second decision row would be redundant.

## Verification

The recording stage ran the repository's declared gates through `aidw gate run <key> -- <command>`
with the same `--ignore` scope as the earlier stages of this run, and every gate was stamped
against tree `8e825b6e5629`. Install (`uv sync --frozen`), build (`uv build`), doctor, prompts check,
agents validate and the whitespace check (`git diff --check`) all passed. Doctor reported
`25 checks: 0 failed, 2 warning(s)`; prompts check reported `0 error(s), 0 warning(s)`; agents
validate reported `11 agent config(s): 0 error(s), 0 warning(s)`.

The test gate passed with `2678 passed in 60.01s`. The build results record that this outcome is
cited from `aidw gate`'s key `suite` for tree `8e825b6e5629` — recorded by the `test` stage, whose
re-ask on the same tree printed `reused: gate 'suite' passed …` — rather than re-run at recording
time, since a second run of identical content would produce a second, unreviewed result for the
same evidence. The new `tests/test_preflight.py` collects 20 tests, and all of them ran inside that
full-suite invocation. Every task-specific gate passed: the helper defines only one function and
one dataclass with no `print`, `sys.exit` or run-state write; grep confirmed none of the five
workflows still inlines `resolve_workflow_config`, `validate_stage_list` or
`declared_stage_issues` (only two docstring mentions remain, in `prompt.py`); the per-workflow
refusal tests pass unrebaselined; prompt's stale-base-before-bad-agent-config and implement's two
ordering tests pass; purity and the E4.6 shadow-by-id case are proven; and `design.md` is not in
the diff.

One row is recorded as **unverified**: lint. This repository configures no linter, formatter or
type-checker — `AGENTS.md` names exactly five gate commands and adds none — so there is no lint
command to run, and the build results record that reason rather than a pass. Two further
deviations are recorded explicitly: the suite is cited from the gate rather than re-run, as
described above, and the absent lint command is the sole `unverified` row.
