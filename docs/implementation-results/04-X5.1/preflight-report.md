# Preflight report — 04-X5.1

Verdict: READY 

- Phase: 04
- Task: X5.1
- Branch: 04-X5.1-preflight
- Base commit: 28a0eda
- Focus: —

## Findings

- **Owner decision required (decision 1).** The entry's own open decision — (a) the marker
  gains the review run id, (b) the manifest gains a review identity and the id is scoped by
  it, or (c) a repeated finding is a reopen — is exactly the category the verdict rules name
  as owner-only: (a) changes the frozen D5 marker grammar (a config surface written into live
  GitHub issues), (b) changes the content of a recorded artifact (the findings manifest, and
  the run-state `child_issues` key shape), and (c) reverses the "preserve decided children"
  contract. The cited spec is silent on all three, so no reading of the evidence lets the
  preflight settle it unilaterally. The entry itself flags it: "Open decision to settle in
  this task's preflight".
- **Deliverable is script-side only; the `aidw/` half that writes the identity is missing.**
  Every option that creates a distinct child per review requires the manifest (or the marker
  value) to carry a review identity, and the manifest is *written* by `aidw`, not by the
  scripts. `aidw/findings.py:to_manifest_entry` forms the id (`:219` `"id": f"F{index}"`),
  called from `aidw/workflows/review.py:117` and `aidw/workflows/fix.py:2212`; none of these
  is in the entry's `Deliverable`. Under (b) the id ceases to be bare `F1..Fn`, which also
  breaks `aidw/github.py:parse_publish_output` (keys run-state `child_issues` on
  `_CHILD_LINE` regex `^(F\d+):`, `aidw/github.py:65-66,414-418`) and its pin
  `tests/test_github.py:test_parse_publish_output` — neither file is in the entry's
  `Deliverable`/`Tests`. The author must add them (or narrow the mechanism) before the task
  is executable.
- **Option (a) contradicts the frozen contract the `Done when` itself restates.** §7.2
  (`docs/specs/03-gates-and-prompts.md:75-96`) freezes the three marker templates (D5), and
  `tests/test_baseline_verbatim_golden.py:83,88` pins the child marker's
  `("pr_url", "finding_id")` args byte-identical to the `baseline-verbatim` tag. Changing the
  child-marker grammar makes that golden red and requires the one-time marker migration that
  §7.2/EXTRACTION.md §9 explicitly declare out of scope. The entry's `Notes` say only "a
  grammar change moves the drift test and the resolved-config handoff with it" — it omits the
  D5 golden and the migration, which is the real cost of (a).
- **Option (c) reverses a documented contract.** `prompts/review-findings-to-github.md:109`
  instructs "preserve human decisions rather than reopening or rewriting decided children",
  and `logic.py:close_plan` refuses to reopen a closed child. Reopening the closed child is a
  deliberate reversal of both, not a gap.
- **The `fix`-loop variant of the incident is not in the `Tests` bullet.** The observed PR
  #276 re-review was F3→F4 inside `aidw fix`; the corresponding suite
  `tests/test_fix_workflow_*.py` (e.g. `test_fix_workflow_revision_loop.py`) exists but is
  unlisted, while `tests/test_review_workflow*.py` is listed. Non-blocking — the script-level
  tests (`test_matching_semantics.py`, `test_publish_logic.py`) carry the core assertion —
  but the author should add the F4 fix-loop case.
- **No gate-impact line is named, and none is needed.** The scope edits an existing bundled
  script and existing prompts; it adds no stage id, `when=` token, prompt file, agent id,
  config key, JSON-schema node, gate outcome or exit code, and
  `aidw/inventory.py:62,73-74,90-92` already lists the prompt and both scripts. The `Done
  when` omits `uv run aidw doctor`, matching the sibling X5.2/X6.1 entries' narrower bar.

## Premises verified

- X5.1 is unticked (`[ ]`, `docs/tasks/04 - Enhancements.md:358`); every earlier phase-04
  entry is ticked (X1.1 `:29`, X1.2 `:51`, X2.1 `:111`, X3.1 `:216`, X3.2 `:249`, X4.1 `:295`).
  No prerequisite is named as satisfied while unticked.
- The task-line premise holds: `docs/specs/workflow-stages.md:418` — F4 "publishes the
  re-review's findings as new child issues, ungated, from the manifest …"; §8.4
  (`docs/specs/04-workflows.md:585`) — F4 "creates new children; ungated". The current code
  does not: the entry's diagnosis is accurate.
- The child marker is keyed on `(pr_url, finding_id)` alone —
  `prompts/scripts/review-followup/gh.py:65-68` (`_MARKER_ARGS["child"] = ("pr_url",
  "finding_id")`) and `:98-101` (`child_marker(pr_url, finding_id)`).
- Every review restarts ids at `F1`: `aidw/findings.py:219` (`"id": f"F{index}"` with
  `enumerate(..., start=1)`), `aidw/workflows/review.py:117`, `aidw/workflows/fix.py:2212`;
  the script-side `validate_manifest` enforces `^F\d+$` and sequential `F1..Fn`
  (`prompts/scripts/review-followup/logic.py:531,555-560`).
- `reconcile_child` answers a `CLOSED` match with `preserved-closed` and writes nothing —
  `publish_review_followups.py:546-552` returns the unchanged `issue` tuple.
- The parent table is keyed on the bare finding id and requires exactly one row per id —
  `publish_review_followups.py:373-393` (`child_row` renders `| {finding.id} |` at `:152`,
  the check `exact_count(updated.body, f"| {record.finding.id} |") != 1` at `:386`).
- The parent table and summary are regenerated from the *current* manifest only —
  `publish_review_followups.py:475-529` builds `records` from `manifest.findings` and passes
  them to `update_parent_table`/`update_summary` (`:394`); nothing accumulates the earlier
  review's rows, so "both findings exactly once" is unrepresentable today.
- The marker grammar is frozen config (D5): `docs/specs/03-gates-and-prompts.md:75-96`; the
  child default `<!-- mythical-forge-review-follow-up: pr={pr_url} finding={finding_id} -->`
  at `docs/specs/target-repo-config.md:277`; the golden
  `tests/test_baseline_verbatim_golden.py:83,88,288`.
- The `AIDW_REVIEW_FOLLOWUP_CONFIG` handoff exists as one contract:
  `prompts/scripts/review-followup/gh.py:52` (`CONFIG_ENV_VAR`), `aidw/paths.py:415`,
  `aidw/github.py:serialize_github_config`; its tests are
  `prompts/scripts/review-followup/tests/test_github_config.py`.
- The `Done when`-named tests exist: `tests/test_target_repo_config_doc.py` (pins the marker
  leaves at `:154-158,193-195`), `prompts/scripts/review-followup/tests/test_github_config.py`,
  `test_matching_semantics.py`, `test_publish_logic.py`, `test_close.py`,
  `tests/test_review_workflow.py`, and the `tests/test_fix_workflow_*.py` family.
- The `Done when` gates are real subcommands: `aidw/cli.py:1501` (`agents`), `:2007`
  (`prompts`); `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` already cover the prompt and both scripts
  (`aidw/inventory.py:62,73-74,90-92`), so no inventory entry is owed.
- Z92 (`docs/specs/08-decisions.md:176`) is the precedent the entry cites for settling an
  open mechanism in preflight; it exists and records a READY preflight that enumerated seams.

## Not checked

- AIDT's deterministic checks (target config + compatibility, declared stage list, agent
  configs, declared stage settings, roadmap entry existence, cited-section existence and
  non-emptiness, base-branch freshness) were run by AIDT before this stage; I cite rather
  than re-run them.
- The live GitHub state the incident describes (PR #276, children #278/#279, the open PRs
  #263/#252/#254) — no `gh` network read was performed; the incident is accepted as reported
  context, and the code-level mechanism reproduces it without the network.
- The full test suite and the gate commands — running them is a non-goal for this report.
- No real model and no workflow was invoked (per the preflight rule).

## Decisions

### 1. The finding-identity mechanism (the entry's open (a)/(b)/(c))

- Options: A — the marker grammar gains a review-id placeholder (frozen D5 grammar changes)
  | B — the manifest gains a review identity field and the finding id is scoped by it (marker
  grammar stays byte-identical) | C — a repeated finding reopens the closed child (one child
  per finding)
- Recommended default: B, because it creates one distinct child per review while keeping the
  frozen D5 marker grammar byte-identical, so `test_baseline_verbatim_golden.py` stays green
  and no live-issue marker migration (§7.2/EXTRACTION §9, out of scope) is owed
- Pin: `prompts/scripts/review-followup/publish_review_followups.py:reconcile_child`
- Costs: A — changes the frozen child-marker grammar, breaks the D5 golden, orphans every
  existing child marker and needs the §7.2 migration that is explicitly out of scope; B —
  changes the manifest schema (script `validate_manifest` + `aidw/findings.py` writer) and
  the run-state `child_issues` key, and needs decision 3's legacy handling; C — reverses the
  "preserve decided children" prompt contract, needs decision 4's "same finding" definition,
  and adds a `reopened` action token that `_CHILD_LINE` (`aidw/github.py:66`) must learn

### 2. The review identity value (for A/B)

- Options: A — the workflow run id (`state.run_id`, e.g. `20261208T105852Z-pr-276-fix`) | B —
  the loop iteration number (`iter{N}`) | C — run id plus iteration (iteration for `fix`
  re-reviews; run id alone for a single `review` run)
- Recommended default: C, because one `fix` run re-reviews once per iteration, so run id
  alone collides within a run and iteration alone collides across runs
- Pin: `aidw/findings.py:to_manifest_entry`
- Costs: A — two iterations of one run publish colliding identities; B — two runs' iteration
  1 collide; C — a composite value must be threaded through the manifest writer, the script
  validator and the marker value

### 3. Legacy markers already on open PRs (the entry's "the design must also say…")

- Options: A — a legacy read path: a scoped-id miss falls back to the old bare-`F{id}` marker
  and reconciles that child | B — earlier reviews are left as they are: a later review never
  matches an old child and always creates a new one
- Recommended default: A, because B reproduces duplicate children for still-open findings on
  exactly the PRs the entry names (#263/#252/#254)
- Pin: `prompts/scripts/review-followup/publish_review_followups.py:publish`
- Costs: A — a second matching pass for the legacy grammar and the ambiguity it can
  introduce; B — duplicate children for open findings on PRs that already carry the old
  marker

### 4. What "the same finding" means (only if decision 1 = C)

- Options: A — same `finding_id` (F1 == F1 regardless of content) | B — same code location or
  trigger text | C — a human-marked equivalence
- Recommended default: A, because it is the only criterion the publisher can read from the
  manifest; but it reopens the closed child even when the code it described has changed,
  which is the failure the entry flags
- Pin: `prompts/scripts/review-followup/publish_review_followups.py:reconcile_child`
- Costs: A — reopens a child whose described code changed (stale); B/C — need data the
  manifest does not carry (a diff or a human input), and the entry's `Notes` already reject
  title matching

### 5. How the parent table and summary show both reviews' findings exactly once

- Options: A — rebuild the table/summary from the parent's native children (each child's
  marker supplies its review-scoped id), so the rows are the union of every published child |
  B — parse the rows already in the parent body and merge the current review's rows beside
  them | C — keep only the current review's rows
- Recommended default: A, because the children are the source of truth the publisher already
  verifies (`final_parent.sub_issue_numbers`) and rebuilding from them cannot drift from
  GitHub state
- Pin: `prompts/scripts/review-followup/publish_review_followups.py:update_parent_table`
- Costs: A — must read each child's marker/body back to recover its finding row, and decide
  the legacy row's identity (decision 3); B — parsing the markdown table back is fragile and
  duplicates the children as a second source; C — fails "both findings exactly once" outright

## Decision

- decision 1 :: B — manifest review identity with a scoped id, the only option that creates a distinct child per review without breaking the frozen D5 marker grammar
- decision 2 :: C — run id plus iteration, so two iterations of one fix run and two runs' iteration 1 cannot collide
- decision 3 :: A — a legacy read path for the old bare-`F{id}` marker, so open PRs (#263/#252/#254) do not get duplicate children
- decision 4 :: A — same `finding_id`, the only criterion the manifest carries, accepted only if the owner overrides decision 1 to C
- decision 5 :: A — rebuild the table and summary from the parent's native children, the source of truth the publisher already verifies

## Applied

- **Decision 1 (B)** — the finding-identity rule is stated once, in `docs/specs/04-workflows.md`
  §8.4: the manifest carries the review identity, each published finding id is scoped by it, the
  marker templates and the `AIDW_REVIEW_FOLLOWUP_CONFIG` handoff are byte-identical, a scoped-id
  miss falls back to the open bare-`F{n}` child, and the parent table and PR summary are rebuilt
  from the parent's native children. §8.3's manifest and `child_issues` bullets now defer to it,
  as do `docs/specs/workflow-stages.md`'s `R1` and `F4` bullets. Recorded as
  `docs/specs/08-decisions.md` §17 **Z98** (the next free id).
- **Decision 2 (C)** — the identity is the run id plus the loop iteration for a `fix` re-review
  (`<run id>:iter<N>`) and the run id alone for a single `review`; §8.4 gives the worked value
  (`20261208T105852Z-pr-276-fix:iter2:F3`).
- **Decision 3 (A)** — the legacy read path is §8.4's one fallback pass: an **open** bare-`F{n}`
  child is reconciled so a still-open finding is not duplicated, a **closed** one never matches.
- **Decision 4 (A)** — moot and recorded as such: it was offered only for decision 1 = C, so Z98
  states that nothing in this mechanism compares two reviews' findings.
- **Decision 5 (A)** — §8.4 states that the parent table and the PR summary are rebuilt from the
  parent's native children, so the rows are the union of every published child.
- **`docs/tasks/04 - Enhancements.md` X5.1** — the open decision paragraph is replaced by the
  settlement (not left alive beside it); `Deliverable` gains the writing half the report found
  missing (`aidw/findings.py`, `aidw/workflows/review.py`, `aidw/workflows/fix.py`,
  `aidw/github.py`) and names `docs/specs/03-gates-and-prompts.md` §7.2 and
  `docs/specs/target-repo-config.md`'s `github:` inventory as must-stay-byte-identical;
  `Done when` now requires the legacy pass and the summary beside the table and no longer offers
  the reopen; `Tests` gains the `tests/test_fix_workflow_*.py` F4 case, `tests/test_findings.py`
  and `tests/test_github.py`; `Notes` records the `baseline-verbatim` golden and the
  out-of-scope migration that the rejected grammar change would have moved.
- **Not edited, because the chosen mechanism leaves them identical**:
  `docs/specs/03-gates-and-prompts.md` §7.2 (D5's frozen templates),
  `docs/specs/target-repo-config.md`'s `github.markers` table, and every prompt or script — those
  are the implementation's, not this report's.

## Coverage

- entry ::   - Done when: publishing a second review of one PR whose earlier `F1` child is closed⏎
- decision 1 ::     produces a distinct, selectable child, and a scoped-id miss still reconciles the open⏎
- decision 3 ::     legacy bare-`F{n}` child instead of duplicating it; the parent table and the PR summary⏎
- decision 5 ::     show both reviews' findings exactly once; the marker templates and the⏎
- entry ::     `AIDW_REVIEW_FOLLOWUP_CONFIG` handoff remain one contract, so⏎
- entry ::     `tests/test_target_repo_config_doc.py` and the script's config tests are green;⏎
- entry ::     `uv run aidw agents validate --strict` and `uv run aidw prompts check` are green; and⏎
- entry ::     `uv run --frozen pytest` is green.
