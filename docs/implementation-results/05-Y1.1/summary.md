# Summary — 05-Y1.1: How a shipped prompt cites the design of record

Companion to `build-results.md` in this directory. Everything below is drawn from that document
and from the task prompt at `paths.task_prompts_dir`; the build results remain the authority on
what was verified.

## The problem it was solving

The three shipped prompts that carried design references — `prompts/task-prompt.md`,
`prompts/task-review.md` and `prompts/test.md` — cited "the design of record" as `design §`,
in nine places, pointing implicitly at this repository's `docs/specs/` set. That works only here.
A prompt is rendered into a *target* repo, so the same sentence travels: the path dangles where
the target has no such documents, and where the target has its own `docs/specs/` the citation
resolves into the *target's* design — an agent told to read somebody else's decision record as if
it were ours. The task prompt frames this as a product-contract question rather than copy-editing:
the citation is part of what a prompt ships, and it had never been decided in one place, so each
edit was free to re-invent the form.

## The core idea

Neutralise, rather than repoint or drop. Of the three candidates considered, the settlement —
`docs/specs/08-decisions.md` §17 Z77 — is neutral prose naming the log with no path and no section
number: `the AIDT decision log (Zxx)`, ids comma-separated where a site carries two. The rejected
candidates fail for complementary reasons recorded in that row: a repointed full path
(`docs/specs/<file>.md §N`) dangles in every target repo and resolves into the target's own spec
directory, while a bare id (`Z59` with no log named) loses the maintainer trail, because nothing
tells the agent where `Z59` is recorded. Naming the log keeps the trail; naming no path keeps the
citation portable. That single decision made the rest mechanical: one form, applied identically to
all nine sites, stated once so the next prompt edit follows it instead of re-deciding.

## What was built, piece by piece

The convention sentence in `docs/specs/03-gates-and-prompts.md` §7.1 comes first in importance even
though it changes no behaviour: it states the settled form, the ids-comma-separated rule, the
no-path/no-section-number rule, and — pointedly — that the form is asserted on **rendered** text,
never on the template. Without it the nine edits would be nine isolated choices.

The decision row Z77 in `docs/specs/08-decisions.md` §17 is the maintainer trail behind that
sentence. It records the three candidates, why two were rejected, the settled form, the exact nine
sites and their surviving ids, the gate impact, and why this counts as a product-contract decision
rather than tidying.

The prompt edits themselves are the visible deliverable: six sites in `prompts/task-prompt.md`
(Z59; Z70; Z13; Z59 inside the `Prompt Format` template; Z59 in the `### Done when` guidance;
Z59/Z61 in the ask-if-ambiguous clause), two in `prompts/task-review.md` (Z59 twice) and one in
`prompts/test.md` (Z59). Two details in those edits are deliberate rather than sloppy. The site that
read `design §8.1, §17 Z59/Z61` becomes `the AIDT decision log (Z59, Z61)`: the `§8.1` drops with
the form because Z61's own §17 row already cites it, so the trail survives without the section
number the form forbids. And because the form sits inside existing parentheticals, those sites read
`(… the AIDT decision log (Z59))`; the nested parentheses are the intended bytes, kept as they are
instead of being "cleaned up".

The guard is the reason the change cannot silently rot. `tests/test_prompt_neutrality.py` gains a
module section that renders each of the three prompts at the arity its stage actually passes —
`task-prompt.md` at phase/epic/task, the task reviewer at its prompt-file argument, `test.md` at
none — and asserts the ordered surviving ids per prompt against the hand-calculated nine-site list.
Alongside it sits a `_dropped_or_dangling` guard that collects the ways the form can break:
a reintroduced `design §`, a section number trailing a site, a repo-relative path trailing a site
(the repointed form in disguise), and a decision id sitting outside the form. A second test proves
that guard is live by feeding it each of those shapes, so it is not merely an extractor of today's
tree. Asserting on the render rather than on the template is the point (decision D2, §7.3): a repo
override or the conventions injection changes the bytes the agent reads, and a template grep would
prove the wrong text.

## What it deliberately did not do

The other design-document mentions in these same three files — `EXTRACTION.md §3.2`/`§3.4`/`§3.8`
with D16, the bare `§3.3`, and the `design.md` §17-row example in `task-prompt.md`'s `### Done when`
guidance — are a different citation class, not among the nine `design §` sites. Sweeping them was
out of scope by the task's own notes, and a decision about them is separate work.

No already-generated prompt under `docs/task-prompts/` was regenerated or edited: those files are
the record of past authoring, and only the template change and future renders were in scope.

Nothing in the rendering or inventory machinery moved: `aidw/prompts.py`, `CONVENTIONS_PROMPTS`,
`GATE_PROMPTS` and `aidw/inventory.py` are untouched, no prompt was renamed, added or removed
(`REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` unchanged), and the replacements introduce no `$n` token, so
stage render arity is identical and the render-arity suite passes unedited.

`docs/tasks/*.md` was not edited — the roadmap checkbox belongs to a separate stage.

## Verification

The build results record the repository's gates run under `aidw gate run`: install passed
(`uv sync --frozen`, "Checked 19 packages in 0.47ms"), the full test suite passed with **3333 passed
in 58.32s**, `aidw doctor` passed with 26 checks and 2 warnings (a dirty working tree on `05-Y1.1`,
and a missing `.mcp.json`), `aidw agents validate --strict` passed across 12 agent configs with no
errors or warnings, `aidw prompts check` passed with no errors or warnings, and `git diff --check`
was clean. The build and lint rows are recorded as not-a-repo-gate rather than as passes: `AGENTS.md`
declares no build command and `pytest` is this repo's only verification (`docs/specs/07-quality.md`
§15). The suite row is a *cited* gate — reused for tree `2c796ed75d88` from the traceability stage,
with a scope excluding the four configured stage write-targets — not a suite re-run by the recording
stage; the install, doctor, agents-validate and prompts-check rows were run in that stage.

The task-specific evidence is green: the task's own focused command over
`tests/test_prompt_neutrality.py` and `tests/test_prompt_workflow_rendering.py` passed with 78
tests in 1.49s, `grep -rn "design §"` over the three prompts returns no match, and
`tests/test_conventions_injection.py` needed no change — it is unmodified and passed inside the
recorded full-suite gate. No failure and no `unverified` row appears in the build results.

One caveat is recorded there rather than solved here: the change set is uncommitted. `main..HEAD`
carries only the task-prompt commit, with the six implementation, test and spec changes in the
working tree, and the delivery stage owns committing them.
