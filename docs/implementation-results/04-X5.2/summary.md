# Implementation Summary — 04-X5.2: A rejected fix iteration must not strand its child in `Status: in progress`

## The problem it was solving

The `aidw fix` loop posts `start` before it begins work on a child, which stamps that child with
the exact `Status: in progress` comment. If the batch then fails — `F2 test` or `F3 code-review`
comes back with findings — the whole batch is failed, so no `closed_issues` entry is recorded and
nothing in the batch is closed. The children stay `OPEN` carrying that marker, which is exactly the
condition `select` treats as unavailable. The result, as the task prompt and the build results both
state it, is a strand: a fresh `aidw fix --pr <n>` converges with `iterations: 0` and nothing to
fix, and the child is never offered again. The only recovery that existed was a hand-run `gh api`
delete that no code path performed and nothing documented as official.

That mattered because the failure was invisible and unattended. The loop had correctly refused to
close work it had not finished, but the price of that correctness was a child that the tooling could
no longer reach — an operator had to know the comment body, find the comment id, and issue the REST
call by hand before the next run would see the finding. The task existed to make that recovery a
supported subcommand rather than folklore, without changing the loop's behaviour at all.

## The core idea

The central decision, settled before implementation as Z102 in `docs/specs/08-decisions.md` §17, is
that the recovery is a **new operator-run subcommand** — `review_followup.py unstart --pr <n>
--issue <m>` — and not a loop behaviour and not a marker change. The loop is deliberately not
taught to clear anything: clearing the marker mid-run would re-expose the just-rejected child to the
*same* run's next `select` in native order, turning a rejected round into a re-fix loop until
`--max-iterations` runs out. Moving the marker instead would orphan every marker already sitting on
an open PR. Both alternatives were rejected for those reasons and both are recorded as such.

Once the recovery is a single named subcommand, the rest follows mechanically. It selects by
`--issue` alone, because the stranded child is in flight rather than first-available and the
existing selection helpers would return `EXIT_NONE_AVAILABLE` or demand an override — so it mirrors
`cmd_close`, the subcommand that already exists for the `--issue`-alone case, and not `cmd_start`.
The delete is keyed on the numeric comment `id` that `list_comments` returned, never on a
re-derived body guess, while the match that decides *which* comment is the marker stays strict `==`
against the frozen body literal. That keeps the §7.2 contract and `constants.STATUS_IN_PROGRESS`
byte-identical, and it means a prose comment that merely mentions the status is never deleted.

## What was built, piece by piece

The rule lives in `logic.py` because it is pure. `IssueComment` and `UnstartPlan` are records;
`parse_comments` is the fail-closed parser that turns GitHub's comment JSON into the former, and
`unstart_plan` is the pure function over the latter that decides, for one child, which comment to
delete. It returns one of `UNSTART_ACTION_DELETE` or `UNSTART_ACTION_NOOP`, matched in
`list_comments` order and compared with strict `==` on the frozen body. `COMMANDS` gains `unstart`
so the script's own dispatch table and its help text know the verb. Putting the decision here rather
than in the command is what makes the rule testable without a network, and it is what the revision
loop test later re-uses as the real clearing mechanism.

The one missing primitive was a comment delete. `gh.py` had `list_comments`, `add_comment` and
`update_issue_comment` and nothing else, and `gh issue comment` has no `--delete` flag. So `gh.py`
gains `delete_comment`, running `gh api --method DELETE repos/{repo}/issues/comments/{comment_id}`
through `proc.run` as an argument array — shell-free, and the same call the README's manual fallback
documents. It takes the numeric id rather than a body, so the delete can never hit a comment the
plan did not choose.

`review_followup.py:cmd_unstart` is the command proper, and it is deliberately a near-copy of
`cmd_close`: `--issue` is required and is the only selector, the child is resolved with
`find_child`, `assert_processable` gates the run, and the output names the child (number, title,
url) and the comment it cleared. Three behaviours carry the honesty of the thing. A child with no
exact marker is an idempotent no-op that says so and exits 0, because an error there would turn a
blind recovery attempt into a refusal. `--dry-run` prints a `wouldDelete` plan and writes nothing,
honouring the flag every subcommand already parses. And after the delete the issue is re-read, with
exit 1 if the exact comment survives — the O1 precedent that an `gh` exit 0 is not evidence the
write happened, mirroring `apply_close`'s post-close verification. There is no `--all` form: one
invocation touches one named child.

The documentation follows the code rather than leading it. The script's `README.md` gains the
`unstart` usage line beside the other subcommands, its one-named-child / idempotent-no-op /
`--issue`-alone semantics, and the hand-run `gh api --method DELETE
repos/{owner}/{repo}/issues/comments/<comment_id>` fallback as the last resort that `unstart` makes
official; the module and test table rows were updated to match. On the design side, §17 Z102 gains
an implementation note appended to its existing row — what shipped, the four prompt-fixed readings,
and the evidence — because the decision is now implemented rather than re-decided, so no row is
renumbered or folded. §8.4, Z102's text and `docs/specs/workflow-stages.md` were not edited: `F1`'s
agent, prompt, arguments, condition and context are unchanged, so there was nothing for the stage
tables to restate.

The tests split along the same seam. `tests/test_logic.py` gains the `unstart_plan` table — exact
marker by id, duplicated marker, no-op without an exact marker, agreement with the existing
availability rule, purity — plus a pinned-seed property run, and the `parse_comments` fail-closed
cases alongside a check that the script parses an `unstart` invocation. A new sibling
`tests/test_unstart.py` covers the command over the same in-memory `FakeGithub` the close suite
uses: delete plus confirmation, duplicate markers, availability restored afterwards, the idempotent
no-op, a prose mention never being deleted, missing `--issue` and missing `--pr`, `--all` refused as
an unknown flag, a non-child refused, `--issue`-alone resolution, `--dry-run` writing nothing, the
shell-free `delete_comment` argv, and a delete that did not survive the re-read exiting 1.
`tests/test_fix_workflow_revision_loop.py` gains the pair that makes the whole story end-to-end: a
rejected batch records no `closed_issues` and its children's next `select` returns
`EXIT_NONE_AVAILABLE`, and after the real `logic.unstart_plan` clears the marker the next run offers
that child again and closes it after the push.

The guardrail held by not changing anything. `aidw/workflows/fix.py` gained no clearing call site
and stays byte-unchanged, as does `constants.py`, so the stop/close ordering — the deferred close
only after `run_commit` proves the push, `_phase_post_loop` only after `head_sha` — and the frozen
literals remain proven by the absence of a diff rather than by an edit.

## What it deliberately did not do

The marker grammar and the label names were not touched. No migration was performed, and the
rejected alternatives — run-scoped marker identity, a label replacing the marker, "unavailable only
for this record's child" — were left unimplemented because they belong to `docs/migration/
EXTRACTION.md` §9 and Z102(1)'s rejected options, not to this task. Nor was any auto-close or
auto-reopen path added: Z20 rules that out and Z102 keeps it ruled out, so the recovery restores
availability and lets the normal loop do the closing.

Loop clearing at rejection, or at convergence and post-loop, was not implemented. That is the
rejected decision-2 option, and nothing taught `_phase_round_publish` or `_phase_post_loop` to clear
markers, for the re-loop reason given above.

No `--all` form was added — one invocation touches one named child, per Z102(3) — and no stage,
`when=` token, config key, JSON-schema node, gate outcome or exit-code change was made, so
`REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` and `docs/specs/workflow-stages.md` needed no edit and
`prompts/fix-next-review-followup.md` was not touched. The `unstart` verb therefore remains an
operator tool, not a workflow stage.

X6.1, the next roadmap entry, was not started: resume hints naming a working path belong to that
task, and this one only had to clear the strand. Delivery was not part of this stage either — no
commit, push or pull request was made, and the build results record that no PR exists yet, which the
`/pr` stage is expected to replace.

One item in the task prompt's deliverables list came out differently and the build results record it
as a deviation rather than an omission: `tests/test_close.py` was not touched, and the sibling
`tests/test_unstart.py` was created instead. The task prompt's Tests section explicitly permitted
either ("`test_close.py` (or a sibling `test_unstart.py` with the same in-memory `FakeGithub`)"), so
the choice is inside the permission even though the Deliverables list named the former.

## Verification

All verification was recorded against one tree, id `7c9b7404c489`, through the configured gate
runner, with scope `--ignore docs/implementation-results --ignore docs/architecture --ignore
docs/tasks`. It is the tree of the working directory taken over commits *and* uncommitted work,
because the build results record the change set as uncommitted: `git log main..HEAD` holds only the
task-prompt commit and every implementation file above is working-tree state.

The full frozen suite passed: `uv run --frozen pytest` recorded **`3603 passed in 58.67s`**. That row
is honestly a *reused* observation rather than a second run — it is gate `suite` for tree
`7c9b7404c489` at stage `update-traceability`, re-confirmed for this stage through
`aidw gate run suite` without re-running. That single invocation is also the evidence for every
task-specific family: the pure `unstart` plan and parser in `test_logic.py`, the new `test_unstart.py`
command suite, the rejected-iteration/recovery pair in `test_fix_workflow_revision_loop.py`, and the
frozen contracts in `tests/test_baseline_verbatim_golden.py` and the script's `test_github_config.py`.
No subset was re-run to manufacture a separate count for its own row.

The other gates passed. `uv sync --frozen` reported `Checked 19 packages in 3ms` with `uv.lock`
untouched; `uv build --out-dir <tmp>` produced `aidt-2.1.3.tar.gz` and `aidt-2.1.3-py3-none-any.whl`;
`uv run --frozen aidw doctor` reported `26 checks: 0 failed, 2 warning(s)`, the warnings being the
`04-X5.2` branch with a dirty working tree and a missing `.mcp.json`; `uv run --frozen aidw agents
validate --strict` reported `12 agent config(s): 0 error(s), 0 warning(s)`; `uv run --frozen aidw
prompts check` reported `resolved repo prompts: 0 error(s), 0 warning(s)`; and `git diff --check`
exited `0` with no output. No lint row is reported as a pass, because this repository configures no
linter, formatter or type-checker — the build results mark that row not applicable, citing
`docs/specs/07-quality.md` §15 and the `AGENTS.md` gate list.

Two qualifications belong here rather than being smoothed away. `uv sync` and `uv build` are not in
this repository's `AGENTS.md` gate list; the build results record that their rows were filled from
the standard install and packaging commands while the five gated commands remain exactly the ones
`AGENTS.md` names. And the build results record no failing row and no `unverified` row for this
tree: nothing failed, and nothing was left unverified. The `/test` stage that would otherwise
contribute separate smoke or purity counts is not cited here, and no earlier tree's numbers are
carried forward — every outcome above is stated for `7c9b7404c489` alone.
