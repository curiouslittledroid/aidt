# Summary — C1.1: Write the chain contract and shrink design §8.6 to a pointer

## 1. The problem it was solving

The configurable-chain layer that phase 07 is about to build depends on a shared vocabulary of
step types, tokens, records, exit codes and gate authority. Before this task, that vocabulary
had no single home. `design.md` §8.6 still described the three historical hardcoded chains
(`task-to-pr`, `prompt-to-fix`, `review-and-fix`) and their prose (`followups_published`,
`chain complete.`), while the individual rules a chain must obey were scattered across the
design, the phase file and the target-config reference. A later task could therefore re-spell a
term locally without anything failing, and every subsequent task in C2–C7 would risk building
against a different reading of the same idea.

There was a second, sharper inaccuracy: `docs/target-repo-config.md` told target repos that the
`workflows:` map let a repo "add its own workflow". The registry never allowed that. Leaving the
promise in place would have sent a repo towards a configuration the toolkit cannot validate,
record or resume.

## 2. The core idea

The change settles the vocabulary once, in a dedicated contract document, and then makes the
rest of the design point at it rather than repeat it. `docs/chain-contract.md` becomes the
authoritative execution contract; `design.md` §8.6 is reduced to a pointer plus the three
invariants that were each bought with a live failure (I1, I2, H3.3), so a chain definition
cannot quietly re-decide them. Competing readings are closed off by stating that the three
step types — `workflow`, `gate`, `script` — are hardcoded in AIDT and that a repo cannot declare
a fourth; the only escape hatch is a `script` step. The decisions behind that contract are then
append-only rows in the `design.md` §17 log, which keeps the design's own record of why the
vocabulary is closed instead of leaving it implicit in the new document.

## 3. What was built, piece by piece

The centrepiece is `docs/chain-contract.md`. It fixes the closed vocabulary in one place: the
three step types with their execution models, what each records and how each fails; the chain
record at `<state root>/<repo-slug>/chains/<chain-run-id>/chain.json`; the typed, atomic token
forms and the rule that a token is never an expression; the exit-code table; the
`--resume`/`--from <step-id>` rule, including that a chain step id is never forwarded into a
workflow; the gate-authority rule; and the memoization boundary in which a `script` step is not
memoized while verification gates remain inside workflows. It exists so that C2–C7 implement the
same terms and so that changing a term becomes an amendment to the document rather than a
code-local reinterpretation.

`design.md` was then edited to match rather than duplicate that work. Section 8.6 no longer
walks through the hardcoded chains; it keeps only the three invariants — exactly one gate a
chain approves by default (`approve-followups`), a review that published nothing ending the
chain at exit 0, and exactly one roadmap tick per cycle — beside the pointer to the contract.
Section 14's `aidw run` usage line was moved to the config-driven `--list` / `<chain> --set` /
`--resume` / `--from` / `--dry-run` shape, while the exit-code list was deliberately left
untouched because it already reconciles with the contract's table. Nine append-only §17 rows
(`Z28`–`Z36`) record the decisions, each naming its contract-document section and citing the
task phase-qualified as `07-C1.1`; the qualification matters because an unqualified `C1.1`
already exists in phase 01's `Z15`.

`docs/target-repo-config.md` was corrected to withdraw the repo-added-workflow promise,
keeping the row's type and default cells and pointing new behaviour at a chain's `script` step.
The two drift-checked documents were kept honest by re-baselining their tests:
`tests/test_design_doc.py` now pins the §8.6 pointer and invariants, checks the contract
document's coverage, and matches each §17 row by task id plus the contract document's filename
rather than by a hardcoded Z number; `tests/test_target_repo_config_doc.py` asserts the withdrawn
phrase is gone while the existing defaults and example pins still resolve, and that a
repo-declared workflow name has no entry point.

## 4. What it deliberately did not do

No production behaviour was changed. There is no `aidw/*.py` edit, no CLI change and no
`chains.example.yaml`, and the three hardcoded chains in `aidw/workflows/run.py` remain in place
until C7.1 deletes them.

The tasks that implement the contract were left out on purpose: C2.1 (the `aidw.config.yaml`
pointer) and C2.2 (`schema_version: 2` plus the `chains:` gate) are separate tasks, and the
contract only describes them. C3.1's `aidw/chain_registry.py` validator and the C4/C5/C6 engine,
gate/script-step and resume/from work are likewise not started, so no chain code exists yet.

For the same reason no drift test was written for the contract document against code: there is
no chain code for it to drift from, and the engine tasks own that test. Delivery was also left
alone — no commit, push or pull request was made; the `/pr` stage owns that.

## 5. Verification

The build results record every gate as passing. `uv sync --frozen` passed through the `install`
gate. The full suite was not re-run: the `suite` gate was reused for the same tree
(`b2a36a67c42c`) at stage `update-traceability`, recording `2731 passed in 55.81s`, and the
task-scoped run of `tests/test_design_doc.py tests/test_target_repo_config_doc.py` passed with
`98 passed in 0.77s` under the `task-tests` gate. `uv run aidw doctor` passed with 25 checks,
0 failed and 2 warnings; the two warnings are the existing dirty-working-tree `git` warning and
the absent optional `.mcp.json`, neither introduced by this task. `uv run aidw agents validate
--strict` passed with 11 configs and no errors or warnings, `uv run aidw prompts check` passed
with no errors or warnings, and `git diff --check` reported no whitespace problems.

The task-specific checks are recorded as covered by the task-scoped suite: the contract
document's step-type, token, exit-code, resume/from and gate-authority coverage; the §8.6
pointer and its retained invariants; each new §17 row naming its contract-document section; the
withdrawal of the repo-added-workflow promise; and the absence of production changes, with the
observed change set limited to the five deliverables plus the workflow-authored
`docs/task-prompts/07-C1.1-prompt.md`.

No lint or build gate was run, because the repository's own gate list configures neither; the
template's example `Build` row was deleted rather than invented. There were no failing or
`unverified` rows in the recorded build results.
