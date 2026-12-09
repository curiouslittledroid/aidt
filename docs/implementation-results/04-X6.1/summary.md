# Implementation Summary — 04-X6.1: A resume hint must name a working path, and `--from` must be able to skip a failed stage

## The problem it was solving

Both stop messages the `implement` workflow already printed told the operator to run
`aidw implement <task-prompt> --resume --from test`. From the state those messages are printed
in, that route did not work. When `I1` (implement-task) had recorded `failed` while its work was
already sitting in the tree, `_should_run` treated the earlier `failed` stage exactly like a fresh
invocation would: it was not `SUCCEEDED`, so it ran again. It re-ran, reported success without
changing anything, and hit `I1`'s Z59 postcondition, which fails a "success" that leaves the
worktree untouched. The operator therefore landed back on the same failure — the loop recorded in
the Z103 decision entry against run `20261208T094931Z-10-OB2.1-implement` — with a hint that named
a command incapable of breaking out of it.

The task prompt puts the choice as it stood before the work: either change the `--from` rule or
reword the two messages. The build results and §17 Z103 record that the preflight settled this as
"change the rule, leave the text alone", because the alternative — keep `_should_run` fail-closed
and invent new wording — would have had no path that actually reaches `I2` from that state to
name. The docs, not the code, were the thing that was wrong about the contract being advertised.

## The core idea

One decision carries the rest: on a **resume**, `--from <stage>` means *start here* — every stage
at a plan position before `from_index` is skipped regardless of what its record says — while a
**fresh** invocation without `--resume` keeps the old fail-closed reading. That is precisely the
chain layer's own rule (`run_chain` already continues past `index < start_index`, spec §8.6 / Z64),
applied one layer down to the stage layer, so the toolkit stops having two contradictory meanings
for the same flag.

Two smaller commitments follow and are recorded as Z103 decisions 2 and 3. Gating the skip on
`resume` rather than on `from_index` alone preserves the safety property that a fresh
`--from test` never silently drops the implementation stage with no recorded failure. And the
skip writes nothing: no `record_stage`, no `save`, no new `state` key, no synthetic `skipped`
record. That second commitment is what keeps the change a decision-only edit — the skipped stage
keeps its historical record, `state.resume` is untouched, and no state-reading test needed
re-baselining.

## What was built, piece by piece

At the centre is `_should_run` in `aidw/workflows/implement.py`. It gains a keyword-only
`resume: bool`. When `resume` is true and `from_index` is not `None`, any position
`index < from_index` returns `False` whatever its recorded status. Everything at or after
`from_index` still forces as before, and a fresh call (no `resume`) falls through to the unchanged
`record.status == SUCCEEDED` skip — which is exactly why a fresh `--from test` still runs a `failed`
`I1`. The function stays pure: it reads `state` and never mutates it, so the pre-existing purity
assertion still holds under the new signature.

The second piece is threading that flag everywhere the decision is made. The build results record
four sites passing `planned.request.resume`: `_execute_stage` (the serial main loop),
`_run_parallel_group` (the `--parallel` path), `_phase_pr` (the `I6` gate phase at
`planned.pr_index`) and `_phase_post_pr` (stages declared after `I6`, at
`planned.pr_index + offset`). This is deliberate over-delivery relative to Z103's own
"What the implementation owes" paragraph, which named only the two main-loop dispatch paths: §9.4
and Z103 state the rule universally ("every earlier stage") and §8.2 names `--resume --from pr` as
a real route, so a `--parallel` resume, or one naming `pr` or a later stage, has to skip the same
earlier stages or it contradicts the contract it implements.

Nothing about the messages moved. `TEST_VERDICT_RESUME_HINT` and `_changed_since`'s postcondition
message are byte-identical, because the rule was what made them false and rewording them would
have documented a bypass instead of correcting the decision — and would have broken the hint-pin
test. The mapper `_from_index` is likewise unchanged; it already re-derives from the run path's
plan names, so the settled change did not need to touch it.

The third piece is the evidence that pins all of this. In `tests/test_implement_workflow_phases.py`,
`test_should_run_honours_from_and_completed_stages` is re-baselined onto the `resume=` keyword, and
`test_should_run_skip_before_from_is_resume_only` states the resume × `--from` × recorded-status
matrix with purity checks on `state.stages` and `state.resume`. A seeded property sweep
(`seed` 7_103, `numRuns` 96) asserts the rule on every resume/`--from` combination, and
`test_every_should_run_call_site_threads_the_resume_flag` walks all four call sites structurally —
the only honest way to pin `_phase_pr` and `_phase_post_pr`, since `_phase_preflight` validates
`--from` against `_plan_stage_names` and `validate_declared_stages` refuses a reordered core stage,
so no `--from` name can presently resolve past `I6`. In `tests/test_implement_workflow_resume.py`,
two end-to-end cases mirror the failure and its fix: `test_resume_from_test_skips_a_failed_i1`
(a failed `I1` prints `[skipped]`, gains no new record, and `I2` runs) and
`test_a_fresh_from_test_still_runs_a_failed_i1` (the fail-closed half). In
`tests/test_implement_workflow_test_verdict.py`, `test_the_resume_hint_names_a_path_should_run_takes`
holds the literal backticked command — `<task-prompt>` placeholder included — next to the
`resume=True` skip and the `resume=False` re-run, so the message and the rule cannot drift apart.

Finally, `docs/specs/08-decisions.md` §17 Z103 gains an appended "Implemented" paragraph rather than
a re-decision: what shipped, the four threaded sites, the unchanged hint text, the `when=`
interaction (a named stage is always `index >= from_index`, so `_withhold_stage`/`_forced_by_from`
still evaluate and force it, and an earlier skipped stage never reaches its `when=` evaluator), and
the two choices the prompt left to the implementer — the whole-literal hint pin and the structural
pin of the `pr`/post-PR sites. The preflight-authored contract text in §9.4, §8.2 and Z103 was
cited, not edited.

## What it deliberately did not do

The build results and the task prompt agree on the boundary, and each omission has a reason rather
than being an oversight:

- **No adjacent `--from` work.** X6.1 is the last task in epic X6; there is no X6.2 to hand
  anything to, so the change stops at the resume-only stage-layer skip.
- **`aidw prompt --resume --from <stage>` is untouched.** It is a different namespace with the
  prompt loop's own stage-name grammar (§9.4), not the `implement` stage layer.
- **`aidw/cli.py`'s `--from` help text ("Re-run from this stage onward.") is not edited.** It stays
  accurate for the fresh-invocation reading, and rewriting it was not needed to make the rule true.
- **The chain layer was not touched.** `run_chain`'s `if index < start_index: continue` already
  implements skip-before (Z64); this task only brought the stage layer into line with it.
- **No re-edit of §9.4, §8.2 or §17 Z103's settled contract text.** The preflight (`e07bdd8`)
  committed it; this task cites and implements it.
- **No new `state` key and no `skipped` `StageRecord`** (Z103 decision 3). Both would be a
  schema-shape change that diverges from the chain layer's append-never-rewrite precedent and
  re-baselines state-reading tests.
- **No reword of `TEST_VERDICT_RESUME_HINT` or the postcondition message** (Z103 decision 1).
- **No commit, push or PR from this stage** — the build results record that at recording time
  `git log main..HEAD` carried only the task prompt (`d7fdd7f`), that the code/test/§17 changes
  were working-tree modifications, and that `gh pr view 04-X6.1` returned nothing; delivery is
  `/pr`'s job.

## Verification

Every outcome below is the one the build results record for the working tree of `04-X6.1`, tree id
`03fbe5f15575`, all of it run through this run's `aidw gate run` with the scope
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks`. Nothing was
copied from an earlier document or an earlier run, and nothing was re-run for this summary.

The install gate passed — `uv sync --frozen` reported 19 packages checked, with `uv.lock`
untouched. There is no lint row to pass: the build results mark lint **not applicable** because
this repository configures no linter, formatter or type-checker (`AGENTS.md`; spec 07 §15, pytest
is the only verification). The build gate passed, producing `aidt-2.1.3.tar.gz` and
`aidt-2.1.3-py3-none-any.whl` into a temporary directory. The suite gate passed in a single
invocation: **3609 passed in 61.95s**, and the build results explicitly note that the three named
task test files and the fail-closed Z59 postcondition test all ran inside that one run rather than
in a manufactured subset. `aidw doctor` passed with 26 checks, 0 failed and 2 warnings — a dirty
working tree on branch `04-X6.1` and a missing `.mcp.json`, warnings only. `aidw agents validate
--strict` passed with 12 agent configs and no errors or warnings, `aidw prompts check` passed with
no errors or warnings on the resolved repo prompts, and `git diff --check` exited `0` with no
output.

The four task-specific gates are all recorded as covered by that full suite: the `_should_run`
decision matrix and its purity checks, the two end-to-end resume cases, the hint pin (whose
`TEST_VERDICT_RESUME_HINT` is unmodified in `git diff`, so its text is byte-identical), and the Z59
postcondition staying fail-closed with its test unmodified. No task-specific invocation was run
separately, by design.

Two honesty notes the build results carry forward. The `/test` stage's earlier counts (`38 passed`
for the three named files, then `160 passed` for the `test_implement_workflow_*` family) were
recorded against tree `3d6b4ce7fbd6`, which `/update-traceability` then changed outside this gate's
`--ignore` scope; those numbers are **not** outcomes of tree `03fbe5f15575`, and the build results
decline to cite them as such. And the `pr`/post-PR call sites are verified **structurally**, not
end to end, for the `--from`-validation reason given above — recorded as Z103's prompt-fixed
choice (ii). No gate in this build results document fails or stands unverified.
