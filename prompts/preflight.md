---
description: Preflight one roadmap entry against the spec sections it cites, and write its preflight report
argument-hint: "<phase> <epic> <task>"
---

# Preflight a roadmap entry

A roadmap entry is deliberately terse: one line of context, one spec citation, one
done-condition. The prompt author downstream turns it into an agent-ready task prompt, and an
unattended implement run cannot stop to ask a question — so an owner decision the cited spec
leaves open must be **settled here, before anything is authored**, and every seam the entry's
`Done when` implies must be visibly accounted for.

This stage produces one artifact: `<paths.implementation_results_dir>/<phase>-<task>/preflight-report.md`
— the *preflight report*. Its path is supplied to you in the stage context AIDW appends; write
the report there and nowhere else. The file name is `preflight-report.md`, never `preflight.md`:
a `<NAME>.md` token in a roadmap entry resolves by unique basename, so the artifact must not
collide with any other `preflight.md` in the tree.

## Variables

phase: $1
epic: $2
task: $3

## Instructions

AIDT owns branch setup: this stage runs in the control worktree, on the base branch, **before**
the task branch or its worktree exists and before any run record is written. Do not create,
switch or reset a branch, and do not write anywhere except the report path you are given.

- Read the roadmap entry the stage context quotes (the task line and its full `Done when`
  block), and read **every** spec section the context enumerates, in full. Then read the
  repository material a decision turns on. You are the only reader the entry gets before the
  prompt is written: the cited-spec check AIDW already ran proves a section exists and is
  non-empty, never that it settles what the entry needs.
- Enumerate **every seam** the entry's `Done when` implies while the cited spec leaves it
  undefined. A seam is anything the implementer could resolve two defensible ways: a default
  value, a precedence between two failure paths, a field or key name the spec never fixes, a
  shape a recorded artifact must carry, what happens on the empty or absent case, whether a
  temporary surface is retired. Not a seam: anything the cited spec or the entry itself
  already settles, and anything the entry's own wording pins.
- Record each seam as a **numbered decision** in the report, carrying all four fields:
  the **options** (two or more, each a real alternative), the **recommended default** and why,
  the `path:Symbol` **pin** it changes in this repository, and each option's **cost**.
- Then write the **coverage** section: the entry's `Done when` block reproduced fragment by
  fragment, in order, each fragment tagged with exactly one disposition — `decision <n>` when
  it opens a seam (decision `<n>` must exist in the report), `cited <label>` when a spec the
  entry itself cites settles it (`<label>` must be one of the labels the stage context
  enumerates), or `entry` when its own wording settles it. Together the tagged fragments must
  reproduce the block exactly: nothing may be dropped, reordered, reworded or duplicated. The
  one thing that may vary is the block's own `Done when:` label, which you may reproduce or
  omit — it is a field name, not entry text. A
  seam with no decision — or a fragment with no disposition — is the failure this stage exists
  to prevent.
- Decide the **verdict** and state it on its own line as `Verdict: <value>`, using exactly one
  of these three values:
  - `READY` — every seam is settled by a decision the report carries, so a prompt can be
    authored without the owner answering anything.
  - `NEEDS A DECISION FIRST` — at least one decision can only be taken by the owner: it changes
    the config surface, an exit code, a schema shape or the content of a recorded artifact.
    The report still enumerates every seam; AIDW refuses to author until the owner answers.
  - `BLOCKED` — the entry contradicts its cited spec, depends on work that is not there, or
    cannot be made executable without inventing a contract. Only a human can unblock it.
- A report that AIDW cannot read mechanically, or whose coverage does not reproduce the entry's
  `Done when` block, is refused — so keep the report's shape exact. Judge nothing about the
  entry's *shape*: bundling a temporary-surface retirement, or more than two doc/schema/test
  re-baselines beside its behaviour change, is the author stage's `blocked:` report, never a
  verdict here.
- Never repair what you find. The roadmap entry, the spec and the repository are read-only for
  this stage: a defect is reported (in the report, in `## Findings`), never edited — the
  roadmap is another stage's file and the spec is the owner's.
- Do not spend the report on things you did not check. If a premise could not be verified —
  no credentials, no network, no real invocation — say so in `## Not checked`.

## Report format

The report is markdown. AIDW reads exactly two things mechanically: the `Verdict:` line and
the coverage lines. Everything else is for the owner and the prompt author.

```text
# Preflight report — <phase>-<task>

Verdict: <READY | NEEDS A DECISION FIRST | BLOCKED>

## Findings

- <a defect, a wrong citation, a stale claim, or "none">

## Not checked

- <what you could not verify, or "nothing">

## Decisions

### 1. <the seam, in one line>

- Options: <option A> | <option B>
- Recommended default: <option A, and the one-clause reason>
- Pin: `<repo-relative path>:<Symbol>`
- Costs: A — <what choosing it costs>; B — <what choosing it costs>

## Coverage

- entry :: <the first fragment of the Done when block, verbatim>⏎
- decision 1 :: <the next fragment, which opens the seam>
- cited <label> :: <a fragment a cited spec settles, verbatim>
```

`## Coverage` is always the **last** section: the checker reads nothing after it.

A fragment is the next piece of the block: because a `Done when` line can open two seams, a
line may be split anywhere, and **a fragment that ends a line ends with `⏎`** (the marker for
the block's own line break). The last fragment carries no marker. Everything else is copied
byte for byte, leading spaces included.

Rules the checker enforces, so a report cannot silently drop a seam:

- the `Verdict:` value is exactly one of the three, on a bare line — never a heading, never in
  backticks, never inside a sentence;
- every `### <n>.` decision carries all four fields, each non-empty, and its `Pin` holds one
  backticked `path:Symbol`;
- the `## Coverage` section is the report's **last** section, and each of its lines is
  `- <disposition> :: <fragment>` with the disposition written exactly as `decision <n>`,
  `cited <label>` or `entry`, and the fragment copied byte-for-byte after one space;
- every `decision <n>` names a decision the report carries, and every `cited <label>` names a
  spec label the stage context enumerates;
- the fragments, concatenated in order with every `⏎` read as a line break, are exactly the
  entry's `Done when` block — no gap, no overlap, no rewording.

## Boundaries

- The verdict describes the **entry**, not your own effort: `READY` with an untouched coverage
  line is worse than `NEEDS A DECISION FIRST` with the seam named.
- An empty `## Decisions` section is legal only when the coverage tags every line `cited` or
  `entry` — say so in `## Findings` in one line.
- Do not re-derive the entry's citations yourself: the stage context enumerates them, resolved
  against the repository.
- This stage writes one file. It commits nothing, opens nothing, and never edits the roadmap.

## Blocked bash commands

A bash result that reads `Blocked bash command with unapproved operations` is a hard deny: the
operation was refused, not interrupted, so it is not retryable.

- Do not retry the command.
- Do not retry a cosmetic variant of it either. Reordering, re-quoting, splitting it, using
  alternative syntax, or renaming it are the same denied operation.
- Report it as a blocker naming the denied command, then stop. The block is a signal to surface,
  not a puzzle to work around.
