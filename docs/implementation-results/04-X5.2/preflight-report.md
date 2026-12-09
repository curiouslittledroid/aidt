# Preflight report — 04-X5.2

Verdict: READY

- Phase: 04
- Task: X5.2
- Branch: 04-X5.2-preflight
- Base commit: 5557e3b
- Focus: —

## Findings

- **Owner decision required (decision 1).** The entry's own open decision — (a) a new
  `review_followup.py` `unstart` subcommand, (b) run-scoped identity in the marker, (c)
  `STATUS_IN_PROGRESS` unavailable only for *this* record's in-flight child, or (d) a label
  replacing the marker — is the category the verdict rules name as owner-only: (b) and (d)
  change the frozen §7.2 contract (`docs/specs/03-gates-and-prompts.md:79-80` freezes the
  three exact comment bodies and the six label names; `:92` strict `==`; `:101` the golden),
  and (c) changes the availability rule's meaning. The cited spec is silent on all four, so
  no reading of the evidence lets the preflight settle the choice unilaterally.
- **Option (c) is not executable as worded.** "This record's in-flight child" needs a
  discriminator between a child the current run started and a child a previous run stranded,
  but the marker carries no run identity (`prompts/scripts/review-followup/constants.py:45`,
  `STATUS_IN_PROGRESS = "Status: in progress"`) and `select` runs in a subprocess with no
  access to the run state. Its coherent forms either collapse into (b) (run-scoped marker) or
  drop the same-run skip that §8.4's loop depends on (`docs/specs/04-workflows.md:759`). The
  owner must know this before choosing (c).
- **Deliverable omits `gh.py`.** A `unstart` subcommand that clears the marker must delete the
  exact `Status: in progress` comment, and `gh.py` has no comment-delete:
  `list_comments` (`:257`), `add_comment` (`:378`) and `update_issue_comment` (`:472`) are the
  only comment APIs, and `grep -n DELETE prompts/scripts/review-followup/*.py` returns nothing.
  The entry's `Deliverable` lists `review_followup.py`, `logic.py`, `README.md`,
  `aidw/workflows/fix.py`, §8.4, `workflow-stages.md` (`F1`) and a §17 row — not `gh.py`.
- **Deliverable omits `prompts/fix-next-review-followup.md`.** The fixer prompt's "Resuming
  after an interrupted run" section (`:127-129`) is the documented resume story and closes with
  "Only do this when you are resuming the same child in the same working tree; otherwise report
  the stranded child and stop" — exactly the strand this task removes. Any mechanism rewrites
  that section, so the author must add the prompt (and re-run `uv run aidw prompts check`) or
  narrow the mechanism so the section stays true.
- **Option (a) as the entry words it ("the loop calls when a round is rejected") has a
  same-run hazard.** Clearing the marker mid-run re-exposes the just-rejected child to the
  *same* run's next `select` in native order, turning a rejected round into a re-fix loop until
  `--max-iterations`, and breaks §8.4's load-bearing "`Status: in progress` is what keeps the
  just-fixed children out of the next `select`" (`docs/specs/04-workflows.md:759`). Decision 2
  carries this.
- **No gate-impact line is named, and none is needed.** The scope edits an existing bundled
  script, an existing prompt, `aidw/workflows/fix.py` and spec text; it adds no stage id,
  `when=` token, prompt file, agent id, config key, JSON-schema node, gate outcome or exit
  code, and `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` (`aidw/inventory.py`) already list the prompt
  and both scripts. The `Done when` names only `uv run --frozen pytest`, matching the sibling
  entries' narrower bar; the author may add `uv run aidw prompts check` if finding 3's prompt
  edit is taken.

## Premises verified

- X5.2 is unticked (`[ ]`, `docs/tasks/04 - Enhancements.md:421`); every earlier phase-04 entry
  is ticked (X1.1 `:29`, X1.2 `:51`, X2.1 `:111`, X3.1 `:216`, X3.2 `:249`, X4.1 `:295`,
  X5.1 `:358`). The named prerequisite X5.1 is satisfied; none is listed satisfied while
  unticked.
- The incident mechanism holds: `logic.availability` returns `STATUS_IN_PROGRESS` for an open
  child carrying the exact marker (`prompts/scripts/review-followup/logic.py:115-131`), so the
  child is reported in `skipped` and never in `selected`.
- The marker carries no run identity: `constants.py:45` (`STATUS_IN_PROGRESS =
  "Status: in progress"`), and `is_in_flight` (`logic.py:204`) checks only open state plus the
  exact comment, so no code path can tell which run posted it.
- `start --issue` on an already-in-progress child is an idempotent no-op, not a clear:
  `review_followup.py:332-335` emits `ALREADY_IN_PROGRESS` and returns exit 0. The fixer
  prompt scopes the resume to "the same child in the same working tree"
  (`prompts/fix-next-review-followup.md:129`), so a fresh run never reaches it.
- A fresh run on stranded children converges empty: `_phase_round_select` returns `None` on
  `EXIT_NONE_AVAILABLE` (`aidw/workflows/fix.py:2093-2094`), `_revise_once` returns
  `Continue(converged=True)` (`:2037`), `tick_evidence` withholds the tick when
  `latest_verdict is None` (`:304`), and an empty run records no `closed_issues` so
  `run_closes` closes nothing — the entry's "exit 0, `iterations: 0`, `latest_verdict: null`,
  both post-loop stages skipped" is reproduced by the code.
- Z20 names `start --issue` as the recovery and rules out auto-close/auto-reopen:
  `docs/specs/08-decisions.md:98` ("the existing resume path (`start --issue`) is the recovery,
  and no auto-close or auto-reopen is added").
- The frozen §7.2 contract covers the three comment bodies and the six labels
  (`docs/specs/03-gates-and-prompts.md:79-80,92,101`), so options (b) and (d) move a frozen
  contract and owe the out-of-scope migration the same section declares.
- The fail-closed ordering the `Done when` must leave unchanged is pinned in §8.4: the deferred
  close runs only after `run_commit` proves the push (`docs/specs/04-workflows.md:756-779`),
  `logic.close_plan` refuses to reopen, and `_phase_post_loop` runs closes only after
  `state.pr["head_sha"]` is written (`aidw/workflows/fix.py:2392-2439`).
- The `Done when`-named tests exist: `prompts/scripts/review-followup/tests/test_logic.py`,
  `test_close.py`, the `tests/test_fix_workflow_*.py` family (9 files), and
  `tests/test_design_doc.py`.
- `gh.py` has no comment-delete API (functions `list_comments` `:257`, `add_comment` `:378`,
  `update_issue_comment` `:472`; `grep -n DELETE prompts/scripts/review-followup/*.py` is
  empty); the command registry a new subcommand joins is `logic.py:353`
  (`COMMANDS = ("select", "start", "fixed", "close", "verify", "approve")`).
- The README does not yet document a manual delete fallback (`grep -in "unstart|delete|gh api"
  prompts/scripts/review-followup/README.md` finds only the `gh api --slurp` note at `:15`).

## Not checked

- AIDT's deterministic checks (target config + compatibility, declared stage list, agent
  configs, declared stage settings, roadmap entry existence, cited-section existence and
  non-emptiness, base-branch freshness) were run by AIDT before this stage; I cite rather than
  re-run them.
- The live GitHub state the incident describes (PR #276, children #278/#279) — no `gh` network
  read was performed; the incident is accepted as reported context and the code-level mechanism
  reproduces it without the network.
- The full test suite and the gate commands — running them is a non-goal for this report.
- No real model and no workflow was invoked (per the preflight rule).

## Decisions

### 1. The recovery mechanism (the entry's open (a)/(b)/(c)/(d))

- Options: A — a new `review_followup.py unstart` subcommand that clears the exact
  `Status: in progress` comment | B — run-scoped identity in the marker, so only the run that
  posted it treats it as in flight | C — `STATUS_IN_PROGRESS` makes a child unavailable only
  for *this* record's in-flight child, available otherwise | D — a label replaces the comment
  marker
- Recommended default: A, because it is the only option that neither moves the frozen §7.2
  comment-body/label contract (B/D) nor needs a run identity the marker does not carry (C's
  "this record" has no discriminator at `constants.py:45`)
- Pin: `prompts/scripts/review-followup/logic.py:COMMANDS`
- Costs: A — a new subcommand plus a comment-delete API `gh.py` does not yet have, and the
  same-run hazard of clearing mid-loop (decision 2); B — changes a frozen comment body, orphans
  the live `Status: in progress` markers on open PRs, and owes the §7.2/EXTRACTION §9 migration
  that is explicitly out of scope; C — not executable as worded (no run identity to
  discriminate "this record's" child), and its coherent forms collapse into B or drop the
  same-run skip §8.4's loop depends on; D — changes the frozen six-label set and the
  availability rule, owing the same migration as B

### 2. Who clears the marker (the `Done when`'s "or")

- Options: A — the loop clears the rejected batch's markers automatically when a round is
  rejected (mid-run) | B — the operator runs the documented `unstart` command after the run
  (the `Done when`'s "one documented command") | C — the loop clears the stranded markers
  automatically at convergence/post-loop, so the next run selects them
- Recommended default: B, because the `Done when`'s second alternative is exactly this
  documented command and it avoids the same-run hazard (clearing mid-run re-exposes the
  just-rejected child to the same run's next `select` in native order)
- Pin: `aidw/workflows/fix.py:_phase_round_publish`
- Costs: A — the just-rejected child becomes first-available in the same run's next `select`,
  so a rejected round turns into a re-fix loop until `--max-iterations` and breaks §8.4's
  "keeps the just-fixed child out of the next `select`" invariant; B — the operator runs one
  documented command before `aidw fix` (a CLI step, not a raw GitHub edit); C — the post-loop
  must be taught to read the converged `select`'s `skipped` reasons, which `_phase_round_select`
  currently discards when it returns `None` (`fix.py:2093-2094`)

### 3. The clear command's scope and confirmation

- Options: A — `unstart --pr <n> --issue <m>` clears one named child, is idempotent (a child
  with no marker is a no-op that says so), and prints a confirmation naming the child and the
  cleared comment | B — `unstart --pr <n> --all` clears every open child carrying the exact
  marker, printing one line per child
- Recommended default: A, because it matches the `--issue`-scoped shape every other subcommand
  uses (`close` requires `--issue`, `start`/`fixed` take it) and keeps the operator's blast
  radius to one child; the incident's two children are two invocations
- Pin: `prompts/scripts/review-followup/review_followup.py:cmd_close`
- Costs: A — two stranded children need two invocations (each explicit and safe); B — one
  command clears all, but an operator who meant one child loses the per-child confirmation and
  could clear a marker another run just posted

## Decision

- decision 1 :: A — new `unstart` subcommand, the only option that clears the strand without moving the frozen §7.2 contract or needing a run identity the marker does not carry
- decision 2 :: B — the documented operator command, avoiding the same-run re-selection hazard of clearing mid-loop
- decision 3 :: A — `--issue`-scoped and idempotent, matching the other subcommands and keeping the blast radius to one child

## Applied

- Decision 1 (A — a new `unstart` subcommand): the roadmap entry's open decision is closed onto
  it, with (b), (c) and (d) recorded as rejected and why; `docs/specs/08-decisions.md` §17 gains
  `Z102`, which amends Z20's "`start --issue` is the recovery" clause and leaves the rest of Z20
  standing; `docs/specs/04-workflows.md` §8.4 states the mechanism once, inside the failed-batch
  bullet it recovers from. The entry's `Deliverable` gains `gh.py`, which has no comment-delete
  call today, and narrows `aidw/workflows/fix.py` to the stop/close ordering, because no
  clearing call site is added.
- Decision 2 (B — the operator's documented command): the `Done when`'s "or" is resolved to that
  one command, so the loop is not taught to clear a marker; `Tests` and `Notes` are narrowed to
  match, and `docs/specs/workflow-stages.md` (`F1`) and `prompts/fix-next-review-followup.md`
  are deliberately not edited because neither stage nor prompt moves.
- Decision 3 (A — `--issue`-scoped and idempotent): the `Done when` names the single child, the
  no-op that says so, and the printed confirmation; no `--all` form is introduced.
- Left untouched because no decision governs them: `prompts/scripts/review-followup/README.md`
  and the script's `--help` (the entry's deliverables, not this report's), the frozen §7.2
  comment bodies and labels, and every other roadmap entry and spec section.
- `## Coverage` below is re-synced to the new `Done when` block.

## Coverage

- entry ::   - Done when: a run that leaves a child in progress after a `Request changes` re-review can⏎
- decision 1 ::     be followed by one documented `review_followup.py unstart --pr <n> --issue <m>` that⏎
- decision 3 ::     deletes that child's exact `Status: in progress` comment and names the child and the⏎
- decision 3 ::     cleared comment in its output, is an idempotent no-op that says so on a child with no⏎
- decision 2 ::     marker, and leaves the next `aidw fix --pr <n>` selecting that child again without an⏎
- entry ::     operator touching GitHub; the fail-closed ordering (nothing is closed before the push,⏎
- entry ::     nothing is auto-closed or auto-reopened) is unchanged; and `uv run --frozen pytest` is⏎
- entry ::     green.
