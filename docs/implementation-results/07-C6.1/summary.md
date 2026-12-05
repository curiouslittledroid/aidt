# Summary — 07-C6.1: `--resume` and `--from <step-id>` for `aidw run`

**Branch:** `07-C6.1`
**Build results:** `docs/implementation-results/07-C6.1/build-results.md`
**Spec:** `docs/chain-contract.md` §8, §9, §10, §12; `design.md` §9.2, §14, §17 (Z63 preflight, Z64 implementation, Z65 same-second collision)

## 1. The problem it was solving

The chain contract had described resumption for some time, but the engine did not implement it:
`aidw/workflows/chain.py` always minted a fresh record and dispatched every step from the first,
and the CLI had neither flag — `aidw run demo --resume` simply failed with `No such option:
--resume`. An operator whose chain stopped at step three could not continue: the recorded state of
the earlier steps existed, but nothing read it. The 07-C6.1 preflight found that the mechanism
could not be written from the settled spec alone. The chain record carried no branch identity, yet
every worktree of a repository shares a single `<state-root>/<repo-slug>/chains/` directory, so a
chain-name-only match could silently adopt a sibling worktree's run and skip steps that had never
run there. `--from` was ambiguous between "continue this record" and "start another". The
contract's match did not cover the step plan, so a drifted plan would have surfaced as a
`ChainFieldError` traceback instead of a clean refusal. And a chain-run id is stamped to the
second, so two invocations inside one second would have shared a directory and let the second
record overwrite the first. The preflight settled the first three as Z63 and the last as Z65 in
`design.md` §17; this task implements them.

## 2. The core idea

The central decision is that a chain run now records its **branch** — an additive top-level
`branch` key at the same `schema_version` — and that `--resume` adopts only the newest record
whose `chain` **and** `branch` both equal the invocation's. Branch-scoped selection is what makes
resume safe across worktrees, and the additive key is what keeps every pre-existing record
loadable, reading back as `null`. The fail-closed direction was chosen over the literal `==`
reading of "equality including null": a record with `branch: null` never adopts, even when the
invocation's own branch is also `null`, because otherwise a detached invocation could adopt a
sibling detached worktree's run. Everything else follows from that selection — a full adoption
match (chain, branch, inputs in their published form, and the recorded step plan), `--from` alone
starting a new record while `--from` with `--resume` continues the adopted one, and the
workflow-layer `--from <stage>` rule from design §9.4 deliberately *not* being carried over,
since §12 makes `--resume` skipping `succeeded` rows the chain layer's only skip. The second
decision is what makes the promise literally true: the id's second-resolution stamp is
supplemented by a zero-padded numeric suffix claimed with an atomic `mkdir` before the record is
written, so two runs in one second occupy two directories and "the previous record stays on disk"
holds.

## 3. What was built, piece by piece

**Recording the branch (`aidw/state.py`).** `ChainRecord` gained `branch`, mirrored through
`to_dict`, `from_dict` and — crucially — `with_steps`, which rebuilds a record field by field and
would otherwise drop the key on every save. `create_chain_run` gained the matching `branch`
keyword, and `planned_chain_run` mirrors it for signature parity. The value is computed in the
engine: `derive_branch_name` when the chain declares both of the §4.1-reserved `phase` and `task`
inputs, otherwise the invoking worktree's branch, otherwise `None`. A malformed branch pattern
that derives `None` records `None` rather than guessing — branch is provenance, and `null` is the
direction that refuses to adopt.

**Claiming a collision-free run id (`aidw/state.py`).** `_claim_chain_directory` creates the run
directory atomically with a zero-padded numeric suffix, bounded by
`CHAIN_RUN_ID_COLLISION_LIMIT`, before any record is written. This exists because the same-second
collision is not hypothetical: it is exactly the case of `--from` alone being invoked twice in
quick succession, where the two runs must leave two records. Claiming by `mkdir` rather than by
check-then-write is what makes that guarantee hold under concurrency instead of merely in a test.

**Selecting the record (`aidw/state.py`).** `list_chains` and `latest_chain_for_branch` sit beside
the existing `list_runs`/`latest_for_branch` pair. They load each record under `chains_root`, keep
those whose `chain` and `branch` both match, refuse a `null`-branch record outright, and return
the last in directory sort order. Unreadable records are skipped the way `list_runs` skips them;
the lookup never raises. `published_inputs` is the single home for the record's input form, which
matters because `path` inputs arrive as `Path` objects at the CLI but are stored as strings —
comparing the published form is what lets a valid resume match instead of failing on the type it
itself wrote.

**Adoption, matching and dispatch (`aidw/workflows/chain.py`).** The engine gained
`chain_branch`, `branch_label`, `resume_mismatch`, `from_step_index`, `first_not_succeeded`,
`recorded_artifacts` and `legacy_resume_refusal`, plus six new `MESSAGES` rows so the adoption line
and every refusal go through the engine's one message table rather than ad-hoc printing.
`run_chain` accepts `resume` and `from_step`. The adoption match compares the recorded step plan
(id, type, workflow, in order, including count) and the published inputs *before* the dispatch loop
touches the record, so a drifted plan reaches exit 2 rather than `_row`'s traceback. Resume
position is the first row whose status is not `succeeded`; a `skipped` row is not a skip (it never
ran), and an all-`succeeded` record is an exit-0 no-op that still prints the adoption line once.
`--from` alone mints a new record with the earlier rows left `planned` and the previous record
untouched on disk; an unknown step id is refused at exit 2 before anything runs; `--from` with
`--resume` continues the adopted record and forces the named step to re-run, taking precedence over
the first-not-succeeded rule.

Two pieces of existing machinery are reused rather than reimplemented, and one is newly
load-bearing. Appending goes through `ChainStepRow.archive_attempt()` and `save_chain`'s
`merge_chain_steps`, so the failed attempt stays visible and the lossless merge is not duplicated —
and `archive_attempt()` correctly returns `None` for a `planned` row with no observation, which is
the honest result rather than a fabricated one. Artifact seeding is the newly load-bearing step:
`ChainContext.artifacts` is filled from the adopted record's non-`None` artifact maps, so a later
`<step>.output.<key>` resolves to the recorded path. Without it, every later output token on a
resume would be exit 4 even though the step had succeeded; `Path.exists()` in the existing
`_resolve_step_token` still re-evaluates, so a vanished path fails rather than resolving silently.

**The CLI (`aidw/cli.py`).** `--resume` and `--from` were added with the `--from` parameter
deliberately named `from_step`, so the split between a chain step id and a workflow stage name is
visible in code. Neither flag is ever forwarded into a workflow — a resumed or `--from`-started
step begins a fresh workflow run, and stage-level recovery remains the workflow's own. On a legacy
chain the flags are refused at exit 2 through one `MESSAGES` row, seated beside the existing
`--set` refusal in the pre-dispatch code, because legacy chains have no chain record and forwarding
is forbidden.

**Tests and documentation.** A new `tests/test_chain_resume.py` carries the behaviour suite,
including the same-second collision case and a seeded property test. `tests/test_chain_state.py`
was re-baselined for the additive `branch` key, its round trip through `with_steps`, the
newest-record lookup and the Z65 collision/suffix behaviour; `tests/test_cli.py` for the new run
options and their forwarding; and `tests/test_chain_script_step.py` needed one autouse fixture
injecting the worktree-branch fallback, because those tests patch `subprocess.run` itself.
`design.md` §17 gained two rows: Z64 records the implementation and every choice the spec left
open, and Z65 records the collision and its suffix claim. `docs/chain-contract.md` needed no
correction — the Z63 preflight had already amended §9 and §10 — so the file was left untouched.

## 4. What it deliberately did not do

- **Pinning the new message bytes (C6.2).** Every new operator-visible line lives in `MESSAGES`
  with chosen wording, but none of it is pinned, and neither is the dry-run plan; byte pinning is
  the next task's job, so this one settles for the wording without freezing it.
- **Deleting the legacy path (C7.1).** `aidw/workflows/run.py` and the three legacy chains remain.
  This task only *refuses* `--resume`/`--from` on them; removal belongs to C7.1.
- **Any change to a workflow's `run()` signature, a new step type, memoization, or widening the
  stage-level `--resume`/`--from` inside `prompt`/`implement`.** These were explicit non-goals; the
  chain-layer flags must not shadow the workflow layer's own recovery.
- **Correcting `docs/chain-contract.md`.** §9 and §10 were already amended by the Z63 preflight and
  the implementation found no correction, so the document was left as it was.
- **Delivery.** No commit, push or pull request was made from the recording stage; `/pr` owns that,
  which is why the build results still carry the "not yet opened" note.
- **A live, Pi-backed chain run.** No model invocation is permitted in this repository's tests and
  none was made; the CLI-level end-to-end pair runs with only the Pi-invoking module faked.

## 5. Verification

Every row in the build results was recorded against content id `28bb4c8fb60f`, with the four
configured write-targets of this workflow's stages ignored and no source, test, config or lockfile
excluded. The gates were green. `uv sync --frozen` passed with 19 packages checked; `uv build`
produced both the sdist and the wheel (`aidt-1.7.0`); `aidw doctor` passed with 26 checks, 0
failed and 2 warnings that the recorded summary notes are pre-existing but does not enumerate;
`aidw agents validate --strict` passed with 12 configs and no errors or warnings; `aidw prompts
check` passed with no errors or warnings; and `git diff --check` was clean.

The test gate passed: the full suite is **3306 passed in 77.25s**, out of 3306 tests. That row is a
*reuse*, not a fresh run — the build results record that it was taken from this run's own gate at
2026-12-05T06:15:51Z by the `test` stage, with the gate reporting that content outside the declared
scope is unchanged, so the suite was not bought twice. The task-specific gates were likewise cited
from gates already recorded for the same tree and scope: the behaviour, state and CLI suites
(`tests/test_chain_resume.py`, `tests/test_chain_state.py`, `tests/test_cli.py`) passed as 226
tests in 12.51s and again as 226 in 3.23s under the traceability stage's evidence gate; the
same-second collision test
`tests/test_chain_resume.py::test_from_alone_preserves_the_previous_record_when_ids_share_a_second`
passed as 1 test in 0.36s; the CLI end-to-end pair
`test_the_cli_end_to_end_fail_resume_and_from_pair` passed as 1 test; `tests/test_design_doc.py`
passed as 68 tests, keeping the `never forwarded into a workflow` and §14 usage pins; and the
three-document traceability drift checks passed as 130 tests.

Two rows are **unverified**, and stay so. There is no lint result: this repository configures no
linter, formatter or type-checker (`AGENTS.md`, `design.md` §15), so there is no command to run
rather than a command that was skipped. And there is no live, Pi-backed `aidw run <chain>` run: no
Pi model invocation is permitted in this repository's tests and none was made here — the CLI pair
above runs with only the Pi-invoking module faked.

The build results also record the history honestly rather than smoothing it. An earlier recording
pass on the previous tree (`2e87f186ec9a`) had gate `suite` failing on the same-second collision
test, `1 failed, 3304 passed`. Between passes the gap was closed by `design.md` §17 Z65
(`_claim_chain_directory` in `aidw/state.py`), the test now passes, and the earlier failing numbers
are explicitly not carried into any row of this document.
