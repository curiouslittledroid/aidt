# Implementation Summary — C7.1b: Delete the hardcoded chains and the legacy chain surface

**Branch:** `07-C7.1b`
**Build results:** `<paths.implementation_results_dir>/07-C7.1b/build-results.md`
**Task prompt:** `<paths.task_prompts_dir>/07-C7.1b-prompt.md`

## 1. The problem it was solving

`aidw run` carried two meanings at once. Three chains — `task-to-pr`, `review-and-fix`,
`prompt-to-fix` — were hardcoded in `aidw/workflows/run.py` and dispatched by name from
`aidw/cli.py`, while the engine built through C2.1–C5.3 resolved a chain name from the target
repo's `chains:` config. So the same command could mean a legacy composition or a declared
chain depending on whether the name happened to be one of the three, and a whole second surface
— ten legacy-only options, three positional arguments, legacy flag/resume refusals and their
`MESSAGES` rows — existed solely to serve that dispatch. That mattered because the shipped
declarative engine was supposed to be the one way to run a chain: as long as the legacy path
survived, `aidw run task-to-pr` was neither an honest declared-chain invocation nor an honest
unknown-name refusal, and an operator could not tell which machinery answered them.

C7.1a had already given operators a migration target by shipping `chains.example.yaml` as
runnable reference config. This task is the retirement step that makes the reference the only
path, so that `aidw run <chain>` has exactly one meaning — a name the target repo declares under
`chains:` — and any other name is the ordinary exit-2 unknown-chain refusal.

## 2. The core idea

The decision that carried the rest of the work was to **delete the legacy path rather than keep
it behind a compatibility shim**. No deprecation branch, no alias that rewrites a retired name
into a declared one: `aidw/workflows/run.py` goes, and everything that existed only to reach it
goes with it. From that single choice the other recorded decisions follow naturally.

Deleting the dispatch made un-reachable refusals into dead code, so
`LEGACY_FLAG_DEFAULTS`, `legacy_flag_refusal`, `legacy_resume_refusal`, the two `MESSAGES` rows
and `_format_flags` were removed on C5.2's precedent — a refusal nobody can reach is dead code.
The ten retired options are still refused, now by the CLI's own exit-2 usage error
(`No such option: --deny-gates`), so an operator can never believe a protection is active. The
build results record the same reasoning for `resolved_task_prompt`: its only callers were inside
`run.py`, which kept private copies, so it was already dead and was deleted rather than merely
un-attributed.

The second half of the idea is that **the absence has to be enforced, not just observed**. A
one-off grep proves today's tree clean and nothing about tomorrow's, so the task adds a test
sweep in `tests/test_cli.py` that walks `(toolkit_root()/"aidw").rglob("*.py")` and fails if any
module names one of the three retired chains. The shape follows the sweep
`tests/test_chains_example.py` already uses, which puts `__pycache__`, the extensionless
`aidw/aidw` shim and `aidw/conventions.md` out of scope by construction, so the sweep needs no
exclusion list. Tests are deliberately not swept, because the retired names are legal fixture
data there — `chains.example.yaml`'s ids must stay declarable. That sweep is what forced the
surviving `run.py` attributions and the `aidw/cli.py` chain-name help/docstrings to be rewritten
rather than left as stale prose.

Where the recorded material names a choice between options it is the documentation shape: the
legacy-only FAQ document was **marked historical rather than deleted**, because its per-workflow
guard walkthroughs are still true and only its chain glue was `run.py`; a banner names
`docs/chain-contract.md` and `docs/workflow-stages.md` as the live documents and `FAQ.md`'s row
is relabelled to match. The same preference for editing over removing applies to `design.md`
§8.6, whose closing paragraph is edited, never deleted, because `tests/test_design_doc.py` pins
`chain holds no` and `worktree lock` inside it.

## 3. What was built, piece by piece

**The deletion itself.** `aidw/workflows/run.py` is gone — 469 lines carrying the three chains,
their dispatch and their private helper copies. With it went `tests/test_run_workflow.py` (840
lines of tests for the retired chains); the build results are explicit that the assertions still
true today are the table `tests/test_chains_example.py` asserts, not re-created here. In
`aidw/cli.py` the `run` import, `LEGACY_CHAINS`, the three dispatch branches, the ten legacy-only
options and the three positionals are removed, while `--dry-run` stays. After that the chain name
is a plain lookup against the target's declared chains, and an undeclared name falls through to
the same exit-2 refusal as any other.

**The dead surface around it.** `aidw/workflows/chain.py` drops the two legacy refusals, the
`legacy_flag`/`legacy_resume` `MESSAGES` rows and `_format_flags`; `aidw/discovery.py` loses
`resolved_task_prompt` and its "four inline helpers … `run.py` stays byte-identical" docstring
promise becomes three helpers, the other three rehomed helpers staying live through
`task_prompt`/`recorded_pr_number`/`review_followups`. Every surviving `run.py` attribution in
`aidw/` source was rewritten — `aidw/workflows/review.py`'s two chain-naming docstrings to the
engine, `aidw/workflows/fix.py`'s two `run.py:find_pr_number` attributions to the helper rehomed
in `aidw/discovery.py`, and the `:93`/`:112` attributions in `aidw/discovery.py`.

**The tests that pin the new shape.** Beyond the sweep and its self-test,
`tests/test_cli.py` gains one unknown-chain case per retired name, the ten-case unknown-option
test and the six-option `--help` assertion, and loses the legacy-option and positional cases;
its unknown-name, broken-config and help cases are re-baselined. The name sweep proves itself
non-vacuous by catching a synthetic module that names a retired chain, while the real `aidw/`
tree passes. `tests/test_chain_contract.py`'s closed `REST_OF_THE_TABLE` loses exactly
`legacy_flag` and `legacy_resume` from both sides and the §10 exit-code row drops "or either flag
on a legacy chain"; the fourteen enumerated §13 rows are not renumbered. `tests/test_chain_workflow.py`
and `tests/test_chain_resume.py` lose the two legacy-flag and two legacy resume-refusal tests with
the surface, and `_init_repo` moves with the last section that uses it.

**The documents that told the old story.** `docs/chain-contract.md`'s Status paragraph, §10 row
2, §11's third bullet and §13's closing prose lose their legacy-chain references, so the contract
describes only the engine that actually ships. `docs/faq/test-stage-and-tdd.md` drops its
"`run.py` is deleted only in C7.1" status clause; `docs/prompt-to-fix-stage-gating.md` gains its
historical banner and past-tense chain-glue prose; `FAQ.md`'s row is relabelled to match.
`design.md` carries the traceability: §3's workflows listing drops `run.py`, §8.6's closing
paragraph says no chain ships while keeping both pinned phrases verbatim, and §17 gains this
task's implementation row as the next free id, **Z71**, appended without renumbering Z69/Z70 and
above the untouched I1 `--deny-gates approve-followups` sentence.

## 4. What it deliberately did not do

The change stops at retirement. C7.1c's configuration-first documentation rewrite — `README.md`,
`docs/workflow-stages.md`, `docs/faq/gates.md` — is untouched, and C7.2's dogfooding of this
repository's own `aidw.config.yaml` is untouched too: no config is created here. That is
sequencing, not preference — both tasks depend on this one, and they describe the shipped engine
rather than the removed chains.

Three further boundaries are structural. No change was made to `prompts/`, `agent-configs/`,
`agents/`, `aidw/conventions.md`, `aidw/target_config.py`, `docs/schema/` or
`docs/target-repo-config.md`, because this task removes a caller and never widens a workflow. No
change was made to the five workflow signatures, any stage, `when=` token, config key, schema
node, prompt, agent id or CI gate — Design §8.6's "Nothing about stages moves" — and `uv.lock`,
`pyproject.toml` and `chains.example.yaml` are unchanged, so the frozen-install failure mode does
not arise. And no roadmap edit was made and no checkbox ticked: `update-roadmap` (I7) owns
`docs/tasks/*.md` byte-exclusively. Delivery — commit, push, pull request — belongs to the `/pr`
stage; the build results' PR line still carries the not-yet-opened note.

One thing deliberately left alone is worth naming so it is not mistaken for an oversight:
`test_a_declared_chain_shadows_the_same_named_legacy_dispatch` needed no change. With
`LEGACY_CHAINS` gone the same argv reaches the configured-chain path unchanged, so Z69's outcome
survives the deletion of its dispatch.

## 5. Verification

Every recorded verification row is a pass; nothing in the build results is recorded as failed and
nothing is recorded as `unverified`. `uv sync --frozen` succeeded with the lockfile in sync
(`Checked 19 packages in 0.46ms`), so the frozen-install failure mode that a stale `uv.lock`
would cause does not apply. The full test suite passed: `3301 passed in 62.78s (0:01:02)`. That
row is a **citation, not a copy** — the recording stage asked `aidw gate run suite` again against
the same tree `40f4f33befb1` and the same declared `--ignore` scope and received
`reused: gate 'suite' passed ... by stage 'update-traceability'`, rather than paying for the
suite a second time. `aidw doctor` returned `26 checks: 0 failed, 2 warning(s)` at exit 0,
`aidw agents validate --strict` returned 12 agent configs with zero errors and zero warnings,
`aidw prompts check` returned zero errors and zero warnings, and `git diff --check` was clean.
There is **no build row and no lint row**: `AGENTS.md`'s gate list declares neither, so those
template rows are reported `n/a` with that reason rather than filled with a command borrowed from
another stack.

The task-specific gates all passed too, and they are the ones that speak to this change rather
than to the repo at large. `grep -rn "run\.py\|task-to-pr\|review-and-fix\|prompt-to-fix" aidw/
--include="*.py"` produced no matches (exit 1), and the new sweep's two tests — the real-tree
check and the synthetic-module self-test — pass inside the full suite. `aidw run task-to-pr
--dry-run`, `review-and-fix --dry-run` and `prompt-to-fix --dry-run` each exited 2 with
``unknown chain `<name>`; configured chains are none``, which is the ordinary refusal and not a
special case. `aidw run --help`'s own Options block advertises exactly `--list`, `--json`,
`--set`, `--resume`, `--from` and `--dry-run`, with `--help` and the shared `Global options`
epilog deliberately out of the assertion. Both deleted files are confirmed absent, and
`tests/test_design_doc.py` is not in the change set and is green as part of the 3301-pass run,
which is what proves §8.6's two pinned phrases and the I1 sentence survived the edit.

The build results record three deviations, and honesty requires carrying them rather than
smoothing them. `aidw run --list` in this repository prints `no chains configured`, not the three
example chains — expected, because `chains.example.yaml` is copy-paste reference that nothing in
`aidw/` reads and this repo has no `aidw.config.yaml` until C7.2; the "the example's chains stay
listable and dispatchable" claim is proved in `tests/test_chains_example.py`, inside the
3301-pass run. The `Build` and lint rows have no command in this repository, as above. And the
full suite was not re-run by the recording stage, for the reuse reason given above. Nothing in
the record is ambiguous enough to need a second reading; the one row worth naming explicitly is
the suite row, which is a `reused` outcome attributed to tree `40f4f33befb1` and the
`update-traceability` stage, not a fresh execution by the recording stage.
