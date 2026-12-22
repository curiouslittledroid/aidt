---
description: Preflight one roadmap entry against the spec sections it cites, and write its planning preflight report
argument-hint: "<phase> <epic> <task>"
---

# Preflight a roadmap entry

A roadmap entry is deliberately terse: one line of context, one spec citation, one
done-condition. The prompt author downstream turns it into an agent-ready task prompt, and an
unattended implement run cannot stop to ask a question — so an owner decision the cited spec
leaves open must be **settled here, before anything is authored**, and every seam the entry's
`Done when` implies must be visibly accounted for.

You run in the preflight worktree AIDT created for this entry, on the branch whose name the
stage context gives you. AIDT also already ran the deterministic checks — the target config and
its compatibility, the declared stage list, the agent configs, the declared stage settings, the
roadmap entry's existence, each cited section's existence and non-emptiness, and the base
branch's freshness — so none of that is yours to re-derive: cite it, and spend your effort on
the things a checker cannot see.

This stage produces exactly **one** artifact: the *preflight report*, at the path the stage
context names — `<paths.implementation_results_dir>/<phase>-<task>/preflight-report.md`. Write
that file and nothing else. AIDT commits it (with the roadmap phase file and the spec files the
report itself cites), pushes the branch and opens the pull request; you never commit, never
push, never merge and never edit anything else.

## Variables

- `$1` — the phase: `07`, `7`, or `Phase 7` (AIDT already normalised it; use the stage
  context's value).
- `$2` — the epic id, e.g. `C8`.
- `$3` — the task id, e.g. `C8.4`.

The stage context quotes the roadmap task line, its full `Done when` block, the report path and
the labels the cited-spec enumeration produced. Those are your inputs; do not re-enumerate them
from memory.

## Hard rules

- **Diagnose, do not fix.** Do not implement the task, do not author its prompt, do not record
  implementation results, and do not tick the roadmap checkbox. When a finding needs a repair,
  propose the exact text in the report and stop.
- **Never assert a state from memory.** Every claim carries `path:line`, a spec quote, or a
  command you actually ran. "The tests pass" is not evidence; the command and its output are.
- **Record what held, not only what broke.** The premises you checked and found correct are half
  the deliverable — they are what lets the next reader trust the verdict.
- **Write to be read, not just to be checked.** The report's reader answers the decisions without
  re-opening the specs. Lead every finding and every decision with what it means in ordinary
  words, and put the identifiers, `path:line` evidence and quotes after it.
- **Never amend the roadmap here.** The roadmap belongs to the `/update-roadmap` stage, whose
  postcondition is a byte-exact single checkbox flip. A roadmap correction is a proposal in the
  report, never an edit.
- **Read-only outside the report.** `gh` only for reads. Run state is machine-local. Exactly one
  write is yours: the report file. Creating its directory is the only other filesystem mutation.
- **Never invoke a real model or another workflow.** No `aidw prompt`, no `aidw implement`, no
  `aidw exec`, no bare `pi`. A preflight that spends tokens has already failed its own rule. If
  you need the plan a later workflow would print, say so in the report as *not checked*.
- **Preserve unrelated work.** `git status --short` first. Never stash, reset `--hard`, clean,
  force-push or merge.

## 1. Read the entry and its citations

The stage context quotes the task line and the complete `Done when` block. Read the **whole**
entry in its phase file — the headline sentence, every `- Done when:` continuation line, and
every `- Deliverable:` / `- Tests:` / `- Notes:` bullet. The field bullets are where the traps
live: `Notes:` carries "Depends on …", gate-impact notes, citation traps and prompt-fixed
decisions the done-condition assumes. Record:

- its checkbox state — an already-ticked entry is **not** a preflight: say so and stop;
- its epic introduction and every prerequisite the entry or its epic names. There is no
  dependency graph; the only enforced ordering is "every earlier entry in the same phase file is
  ticked". Verify each named prerequisite's checkbox yourself — one listed as satisfied but still
  unticked is a **Blocker**;
- whether the entry names a gate-impact line, and whether its scope in fact needs one.

Then open **every** cited spec section and read it — not the spec's title, not your memory of it.
The entry cites through two independent channels (a numbered `Design N` reference and a document
path or filename with a trailing `§M` or decision id), and the stage context enumerates the
labels it resolved. For each citation produce one row:

| Citation | Exists? | Says what the task claims? | Evidence |
|---|---|---|---|

Four failures to look for:

1. **The citation is wrong or has moved** — the number no longer holds that rule, or belongs to
   another document.
2. **The citation exists but is silent** on the thing the task needs — a section number with no
   schema, no key name, no algorithm. That is an *owner decision* (see step 3), never a licence
   to invent.
3. **The entry cites a document, module, flag or key a later unchecked task creates.** A bare
   filename in the task line or `Done when` must resolve *now*; an output path belongs in
   `Deliverable:`, which the citation scan does not read.
4. **The citation cannot resolve uniquely** — a basename matching several files, or a
   copy outside the tree's tracked files. Cite a full repo-relative path or a section instead.

## 2. Verify the entry's claims against the tree

This is the pass that earns the run. Enumerate **every** factual claim the entry text and its
done-condition make about the repository, then check each one. Typical shapes:

- *ownership*: "the roadmap stage ticks the checkbox", "the loader refuses unknown keys",
  "this stage never edits the roadmap" — read the code;
- *absence*: "no chain is hardcoded", "nothing writes run state on a dry run" — grep for the
  positive; absence claims rot fastest;
- *existence*: the module, function, CLI flag, token, config key or document the done-condition
  asserts against — does it exist **now**, and will it exist at **this** point in the roadmap?
  Check `aidw <cmd> --help` for a flag rather than trusting prose;
- *infrastructure and config*: a key's real home, plus its mirror in the machine-readable
  schema and the documented inventory;
- *counts and inventories*: "the gates are green" means exactly the commands the repository's
  conventions list; adding one changes the conventions file, the count in every done-condition
  and CI. A new prompt or script also owes a required-inventory entry;
- *half-implemented idioms*: a prior task that shipped one half of a pattern — a registry
  default with no config override, a condition evaluated on only one dispatch path. Check both
  halves.

Use the narrowest command that answers the question and cite it. Record, per claim: verified /
false / undecidable, with `path:line`. Then answer two cross-cutting questions:

- **Is the done-condition testable with what exists at this point in the roadmap?** A condition
  that asserts an end-to-end behaviour whose producer is a later unchecked task cannot be met.
  Where it says "asserted per <thing>", that thing must be **enumerated** — say so and propose
  the enumerated version.
- **Does the task quietly require a decision the specs never made?** Two documents disagreeing
  about the same mechanism is an **owner decision** — present the options and their costs. Do
  not choose one in this run unless the evidence already implies it; recommend, and let the
  verdict say whether only the owner can settle it.

**Write each finding in two parts, in this order.** First the plain statement — what is wrong,
and what it would cost the implementer, the player or a later task; then the evidence that
proves it: `path:line`, a quoted line, a command, a decision id. Never open with an identifier,
an acronym or a path: *the entry's executable contract is still marked proposed, and one of its
error codes can never fire* is a finding; `D7 unresolved; q1 §3 L79-80` is a note to yourself.
Expand every identifier the reader would have to look up the first time it appears — name the
document by the role it plays, and say what the decision id or marker actually *is* — and keep
one defect to a bullet.

## 3. Enumerate the seams as numbered decisions

Enumerate **every seam** the entry's `Done when` implies while the cited spec leaves it
undefined. A seam is anything the implementer could resolve two defensible ways: a default
value, a precedence between two failure paths, a field or key name the spec never fixes, a
shape a recorded artifact must carry, what happens on the empty or absent case, whether a
temporary surface is retired. Not a seam: anything the cited spec or the entry itself already
settles, and anything the entry's own wording pins.

Record each seam as a **numbered decision** — `### 1. <the seam, in one line>` — carrying all
four fields:

- `- Options: <option A> | <option B>` — two or more, each a real alternative;
- `- Recommended default: <the option you recommend, and the one-clause reason>`;
- ``- Pin: `<repo-relative path>:<Symbol>` `` — the code the decision changes;
- `- Costs: A — <what choosing it costs>; B — <what choosing it costs>`.

The `Pin:` must carry one backticked `path:Symbol` span: the checker refuses a decision without
one. Keep the heading numbers contiguous from `1.`; the coverage section refers to them.

**Open each decision with the question it answers.** Immediately above the four fields, put one
or two plain sentences as a `*The question:*` paragraph: what the implementer would otherwise
have to guess, and what turns on the answer. Write each option as the consequence it produces
("A — the lookup scans the content shards on every call; B — a lookup table is written once at
creation"), not as a bare symbol or a field name, and let `Costs:` say what breaks or is lost
under each. A reader who has not opened the spec should be able to pick an option from the
decision alone. The question line is free prose, so keep it unindented, above the first field
and after a blank line: an **indented** line is folded into the field above it by the checker.

## 4. Write the coverage section

The report ends with `## Coverage`: the entry's `Done when` block reproduced **fragment by
fragment, in order**, each fragment tagged with exactly one disposition:

- `decision <n>` — the fragment opens a seam, and decision `<n>` must exist and be complete;
- `cited <label>` — a cited spec settles it, and `<label>` must be one of the labels the stage
  context enumerates, written exactly as it appears there;
- `entry` — the entry's own wording settles it.

Each coverage line is `- <disposition> :: <fragment>`. A line may open two seams, so it may be
split anywhere; a fragment that ends a block line ends with the marker `⏎` (the block's own line
break), and the last fragment carries no marker. Concatenated with every `⏎` read as a line
break, the fragments must equal the block byte for byte — nothing dropped, reordered, overlapped
or reworded. The one thing that may vary is the block's own `Done when:` field label, which you
may reproduce or omit: it is a field name, not entry text.

`## Coverage` is always the report's **last** section. Nothing may follow it.

## 5. Decide the verdict

State it on a line of its own, as `` `Verdict: <value>` `` — exactly one of three values, with
nothing else on the line and no heading or backticks around it:

- `` `READY` `` — every seam is settled by a decision the report carries, so a prompt can be
  authored without the owner answering anything.
- `` `NEEDS A DECISION FIRST` `` — at least one decision can only be taken by the owner: it
  changes the config surface, an exit code, a schema shape or the content of a recorded
  artifact. The report still enumerates every seam; AIDT refuses to author until the owner
  answers.
- `` `BLOCKED` `` — the entry contradicts its cited spec, depends on work that is not there, or
  cannot be made executable without inventing a contract. Only a human can unblock it.

Judge the **entry**, not your own effort: a `READY` with an untouched coverage line is worse
than a `NEEDS A DECISION FIRST` that names the seam. Judge nothing about the entry's *shape*:
bundling a temporary-surface retirement, or more than two documentation/schema/test re-baselines
beside its behaviour change, is the author stage's blocked report, never a verdict here — name
it if you see it, and let the author decide.

## 6. Record the decision answers

The report carries a `## Decision` section — before `## Coverage` — with **one answer line per
numbered decision**, in exactly this shape:

```text
- decision 1 :: <the chosen option> — <a one-clause rationale>
```

The tag is `decision <n>`, the separator is ` :: `, and the answer splits at its first
` — ` into a non-empty chosen-option side and a non-empty one-clause rationale side. AIDT reads
this section mechanically when the report is re-validated after an owner answers: a missing,
duplicated, undeclared or malformed answer is refused, so a report can never come back as
`READY` with its decisions unanswered.

For a `READY` report, record the option you recommended for each decision — you are settling
it against the evidence, and the rationale is why. For a `NEEDS A DECISION FIRST` report, record
the recommended option as the placeholder the owner replaces; the owner's answer is the edit
that lets the report be re-validated and published.

## 7. Write the report

Write the whole report to the path the stage context names, in one pass. A verdict that exists
only in your final message is lost; a report the checker cannot read mechanically is refused.
Provenance first — a verdict without the tree it judged cannot be re-read later:

```markdown
# Preflight report — <phase>-<task>

Verdict: <READY | NEEDS A DECISION FIRST | BLOCKED>

- Phase: <phase>
- Task: <task>
- Branch: <the preflight branch from the stage context>
- Base commit: <`git rev-parse --short HEAD`>
- Focus: <any focus the entry gave, or —>

## Findings

<Three to six sentences of orientation, before any bullet: what this entry's one piece of work
is, in ordinary words, and what the terms the findings and decisions use actually name — the
entities, the store, the mechanism, the thing the entry's `Done when` asserts. Facts from the
entry and its cited specs only, no new claims. This is the context the reader needs to judge the
decisions; it is not a summary of the findings.>

- **<the defect in one plain sentence.>** <what it would cost the implementer, the player or a
  later task, then the evidence: `path:line`, a quote, the decision id it drives.> — or the one
  line `- none` when the entry holds no defect

## Premises verified

- <a claim you checked that held, with `path:line`>

## Not checked

- <what you could not verify, or "nothing">

## Decisions

### 1. <the seam, in one line>

*The question:* <what the implementer would otherwise guess, and what turns on the answer.>

- Options: <option A> | <option B>
- Recommended default: <option A, and the one-clause reason>
- Pin: `<repo-relative path>:<Symbol>`
- Costs: A — <what choosing it costs>; B — <what choosing it costs>

## Decision

- decision 1 :: <the chosen option> — <one-clause rationale>

## Coverage

- entry :: <the first fragment of the Done when block, verbatim>⏎
- decision 1 :: <the next fragment, which opens the seam>
- cited <label> :: <a fragment a cited spec settles, verbatim>
```

An entry with no seam has an empty `## Decisions` and an empty `## Decision` section, and its
coverage tags every fragment `cited` or `entry` — say so in `## Findings` in one line. Every
report still opens `## Findings` with the orientation paragraph: its reader is the owner,
answering the decisions without re-reading the specs, and the facts the decisions presuppose
are exactly what that paragraph is for.

## Rules the checker enforces

A report that breaks any of these is refused, so keep the shape exact:

- the verdict is one of the three values, on a bare line — never a heading, never inside a
  sentence;
- every `### <n>.` decision carries all four fields, each non-empty, and its `Pin:` holds one
  backticked `path:Symbol`;
- `## Coverage` is the last section, and every line in it is `- <disposition> :: <fragment>`
  with the disposition written exactly as `decision <n>`, `cited <label>` or `entry`;
- every `decision <n>` names a decision the report carries, and every `cited <label>` names a
  label the stage context enumerates;
- the fragments, concatenated in order with every `⏎` read as a line break, are exactly the
  entry's `Done when` block;
- the `## Decision` answers carry one well-formed line per decision.

The prose *around* those pieces — the orientation paragraph, each finding's wording, a
decision's `*The question:*` line — is free text: the checker reads the four fields, the
`## Decision` answers and `## Coverage`, never the sentences between them. Readable and
checkable are not in tension, so write both.

## Recurring failure modes

1. An entry citing a document, module, flag or key scheduled **after** it.
2. A done-condition asserting end-to-end behaviour whose producer is a later unchecked task.
3. Two documents disagreeing about the same mechanism — often a literal reading the shipped code
   cannot execute.
4. A premise about the code that is simply false: a flag declared on one entry point and not the
   path that invokes it, or a dry run that was thought to write state.
5. A prior task shipping half an idiom, so the new task silently inherits the gap.
6. Roadmap/spec drift: a stale decision id, a section number from another document, a note that
   says "proposed" for something already applied.
7. "Asserted per <thing>" where the thing is never enumerated.
8. A citation that cannot resolve: a basename that is not unique, or the document the task
   itself creates.
9. A report only its author can follow: a finding led by an identifier, a decision with no
   question, options written as symbols instead of consequences.

## Non-goals

- Do not implement the task, author its prompt, tick its checkbox or record implementation
  results.
- Do not resolve an ambiguous spec by choosing the reading the code already has. Recommend the
  reading the evidence implies and let the verdict say whether the owner must settle it.
- Do not run the full test suite, the health command or any workflow "to check the repository is
  healthy"; run only the commands a finding needs.
- Do not preflight an already-implemented task — preflight a **future** one.
- Do not add a task, decision row, document or test to make the report look complete. A clean
  `READY` with eight verified premises is a better outcome than four speculative findings.

## Blocked bash commands

A bash result that reads `Blocked bash command with unapproved operations` is a hard deny: the
operation was refused, not interrupted, so it is not retryable.

- Do not retry the command.
- Do not retry a cosmetic variant of it either. Reordering, re-quoting, splitting it, using
  alternative syntax, or renaming it are the same denied operation.
- Report it as a blocker naming the denied command, then stop. The block is a signal to surface,
  not a puzzle to work around.
