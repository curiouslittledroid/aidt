# Task 04-X5.2 — intent and purpose

**One-line summary:** Close a silent-failure gap in the `fix` loop where a rejected fix
iteration leaves its child issue permanently stuck behind a `Status: in progress` marker that
nothing — except a human manually deleting GitHub comments — can clear.

## Context: Epic X5 — "Review follow-up backlog integrity"

The epic (`docs/tasks/04 - Enhancements.md`, Epic X5) is about a specific contract:

> review → publishes child issues → `fix` loop consumes them

The concern is states of that backlog that "silently stop describing the PR" — both discovered
while delivering 10-OB2.1 on PR #276. Crucially, **neither state is loud**: the run exits 0 and
prints `succeeded`. X5.1 (already done, ticked) fixed the first of these (a re-review's finding
being absorbed by an already-closed child). **X5.2 fixes the second.**

## The concrete defect X5.2 addresses

From the task text:

1. Iteration 1 of run `20261208T105852Z-pr-276-fix` fixed issue #278; iteration 2 fixed #279.
2. Both re-reviews returned **"Request changes"**, so the loop recorded no `closed_issues`
   entry, closed neither child, and both children kept the exact `Status: in progress` comment
   that the `start` command posts.
3. That state itself is **correct, fail-closed behaviour** (decision Z20). The problem is the
   *next* run:
   - `logic.availability` refuses any child carrying the marker (it's "in flight"), and
   - `resolve_target`'s in-flight exception is scoped to the run that started the child.
4. Result: a fresh `aidw fix --pr 276` **exits 0** with `iterations: 0`,
   `latest_verdict: null`, and all post-loop stages skipped ("no re-review verdict is
   recorded"). The only recovery was a human deleting the two `Status: in progress` comments by
   hand (`gh api -X DELETE`).

So the backlog is effectively dead: the tool reports success while there is no selectable child
left.

## What the task must do

Z20 already names `start --issue` as the intended recovery path — but it is not actually
*reachable* from a new run. The task is therefore:

> **Either make that recovery reachable from a new run, or amend Z20 with the mechanism that
> replaces it** — while **not** introducing the auto-close / auto-reopen behaviour Z20
> explicitly rules out.

There are four open candidate mechanisms, to be settled in the task's own preflight report:

| Option | Idea | Cost |
|---|---|---|
| (a) | New `review_followup.py` subcommand (`unstart`/`reopen`) the loop calls when a round is rejected | Smallest |
| (b) | Run-scoped identity in the marker (only the posting run treats it as in-flight) | Moves the frozen §7.2 marker contract |
| (c) | Treat `STATUS_IN_PROGRESS` as unavailable only for *this* record's own child | Smallest |
| (d) | Replace the marker with a label | Moves the frozen §7.2 marker contract |

The task notes (a) and (c) are smallest; (b) and (d) would break the byte-identical marker
contract in `docs/specs/03-gates-and-prompts.md` §7.2.

## Purpose / "Done when"

The acceptance criteria:

- A run that strands a child after a `Request changes` re-review can be followed by **one
  documented** `aidw fix --pr <n>` that selects that child again — **without the operator
  touching GitHub** — *or* by one documented command that clears the marker and says so in its
  output.
- The fail-closed ordering is preserved (nothing closes before the push; nothing is auto-closed
  or auto-reopened).
- `uv run --frozen pytest` green.

The manual `gh api -X DELETE` repair stays possible and must be documented in the script's
README as the fallback, not the only path.

## Why it's ordered after X5.1

`aidw prompt` refuses to author an entry while an earlier entry in the file is unticked (a
gate/ordering rule), and the publisher's identity (fixed in X5.1) determines whether a child
exists to recover at all.
