---
description: Apply a preflight report's decisions to the docs they govern
argument-hint: "[path to preflight-report.md]"
---

Apply the preflight report at ${1:-the newest preflight report under the implementation-results directory} to the documents its decisions govern.

1. Read the whole report: `## Findings`, `## Decisions` (the options and the recommended
   default) and `## Decision` (the answers actually chosen). The answers win. A decision with
   no answer is a question for me — stop and ask, never invent one.
2. Work out which documents each decision actually governs. Usually the design-of-record spec
   in `docs/specs/` (its tables, acceptance criteria, test approach and open questions), the
   decision log (`docs/specs/08-decisions.md` §17 — append a new row under the next free id,
   never reuse or renumber one), and the roadmap/runsheet entry for the task. Read the spec
   that owns the behaviour before editing it, and put each fact in one place.
3. Apply the decisions literally. Close the open question rather than leaving both readings
   alive; extend an existing table instead of adding prose beside it; keep the wording the
   implementation will be judged against unambiguous. If a decision narrows what a task must
   prove, relax that entry's `Done when` (and its `Tests`/`Notes` to match) — and nothing else.
4. If you edit a roadmap entry's `Done when` block, re-sync that report's `## Coverage`
   fragments so they still reconstruct the new block byte for byte, or the preflight rung will
   refuse the report. Verify it with the repo's own checker rather than by eye. Record what you
   applied in a short `## Applied` section placed immediately before `## Coverage`, which stays
   the report's last section.
5. Run the gates the repo's `AGENTS.md` names and report their real outcomes, then commit on
   the task branch and raise the PR, naming the preflight report and the decision row in the
   message.

Do not re-decide a decision locally, and do not tidy unrelated docs while you are in them.
