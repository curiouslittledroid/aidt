# Summary — X2.1: One stated contract for the delta verdict label, and a diagnosable M2 stop

## 1. The problem it was solving

The `P2` review loop asks a reviewer to restate each previous finding with a verdict, and it
parses that verdict back out to decide whether the finding is cleared. The difficulty was that
the label being *asked for* and the label being *accepted* had drifted apart. The delta brief
described the three values a round-after-the-first reviewer should choose from, but the parser
recognised only one exact label spelling, `Verdict on this finding`. Nothing told the reviewer
which label the parser was reading for.

A live run — the `20261128T110942Z-04-B2.1-prompt` failure — closed that gap the hard way. Its
review was written as `Resolution verdict: resolved`, the natural reading of a brief that named
the values but not the label. The parser did not recognise it, so two genuinely resolved
findings were read as unparsed, stayed blocking, and the review tripped M2's fail-closed rule:
an `Approve` that still carries `must-fix`/`should-fix` findings was treated as a
contradiction. The operator's output could not distinguish "the reviewer contradicted itself"
from "the reviewer agreed and the parser read nothing", which is why the mistake cost roughly
eleven minutes and about $0.53 to rediscover. So the change had two obligations that belong
together: make the label one contract shared by the brief, the review prompt and the parser,
and make the M2 stop state how many blocking findings carried no parsed verdict.

## 2. The core idea

The central decision was to widen the recognised verdict labels into a **closed alias list**
rather than loosening parsing generally. The canonical spelling, `Verdict on this finding`,
stays as it was, and exactly two aliases join it on `_LABELS`: `Resolution verdict` and
`Finding verdict`. That set is deliberately closed, so a reviewer writing arbitrary prose cannot
accidentally create a third reading of the field.

The decision that keeps the fix honest is what is *excluded*: bare `verdict` and bare
`resolution` are not aliases. `verdict` belongs to a different contract — §18's whole-review
declaration line (`Verdict: Approve`), which `aidw/verdict.py:parse_verdict` reads from the same
review text. `_collect_blocks` opens a block on `Priority:` and keeps the last finding current
across the `## New findings` and `## Verdict` headings, so accepting bare `verdict` would write
the declaration's text into the preceding finding's `resolution`, `normalise_resolution` would
return an empty string, and a correctly parsed `resolved` would be clobbered back to blocking —
re-firing exactly the M1-style stop the task set out to remove. Bare `resolution`, meanwhile, is
plausible ordinary prose. The other repair the roadmap considered — changing `_collect_blocks`
so it stops absorbing the declaration line — was explicitly *not* taken, because it would change
round-1 and round-2 parsing far beyond the scope of this task (roadmap decision (a)). The
block-boundary behaviour is therefore untouched.

## 3. What was built, piece by piece

The change starts in `aidw/findings.py`, which now holds the contract rather than merely
consuming it. `RESOLUTION_LABEL` remains the canonical spelling, and a `RESOLUTION_LABELS` tuple
of the closed aliases is spread into `_LABELS`, so all three spellings parse while the
canonical one stays the named constant. That file also gains a small pure helper,
`unparsed_resolution_count(findings)`, which counts findings whose `resolution` is empty in
whatever list it is handed — the M2 caller passes the `blocking` list, but the helper itself
knows nothing about that context. `_finding_text_block` continues to re-emit the verdict under
the **canonical** label, never an alias: what a shrunk brief shows the reviewer has to be the
spelling the brief actually asks for, so that parse → render → parse keeps clearing the same
finding. The module and function docstrings now record that contract and cite Z25.

On the asking side, `aidw/stage_registry.py`'s `DELTA_BRIEF_INSTRUCTION` gains the literal
own-line instruction to state the verdict as `Verdict on this finding:
<resolved|not resolved|newly contradicted>` and the clause that the label must be exactly that;
the rest of the instruction is unchanged. `prompts/task-review.md`'s "Keep the labels plain"
paragraph names the same label as the fourth plain label, scoped to any round *after the first*
— round 1 has no previous finding, so it must never be asked for that line. With these two edits
the contract has one home on each side of the boundary: the brief, the review prompt, and the
parser now name the same spelling.

Diagnosability lives in `aidw/workflows/prompt.py`. The M2 stop's `logger.error` and stderr line
now append how many of the blocking findings carry no parsed resolution, while keeping the
existing message substrings intact ("approved but reported N blocking finding(s)" and the
`findings_summary(blocking)` breakdown). `_loop_summary` and `_record_review_outcome` carry an
optional `unparsed_resolutions` diagnosis of the form `unparsed_resolutions=N`, emitted on the
M2 exit only, so every other exit's summary stays byte-identical. Importantly, nothing about
what M2 *decides* changed — the routing is exactly as before; only what it can tell the operator
improved.

The narrative documentation followed the behaviour. `design.md` §8.1 now states the single
literal-label contract on both sides, records the closed alias list and the reasoning for
excluding bare `verdict` and bare `resolution`, and describes M2's diagnosability; §17 gains row
**Z25** for this task. The id is Z25 rather than the roadmap entry's stale "Z23" because Z23 is
06-M1's orchestrator-decomposition row and Z24 is the MCP docs-correction row, and
`aidw/conventions.md` forbids reusing or renumbering an id — the same append-the-next-free-id
treatment Z18 and Z20 record. The roadmap entry itself was left untouched. `docs/workflow-stages.md`
was updated in step, because its `P2` and `P2-reconcile` tables are drift-checked against
`aidw/stage_registry.py`; the build results note that this file was not in the task prompt's
deliverables list but had to move with the behaviour change.

Four test modules pin the new contract. `tests/test_findings.py` gains an alias table over all
three spellings, the `RESOLVED_ROUND` regression proving the whole-review declaration line is
not a per-finding verdict, the case where a bare-`verdict` alias *would* re-block a finding,
unrecognised label/value behaviour, `Where`-field separation, coverage of the count helper, and a
property test over labels outside the closed list. `tests/test_prompt_workflow.py` reproduces
the reported review at workflow level — `Resolution verdict: resolved` plus `Verdict: Approve`
now continues the loop — while the four fail-closed variants still stop, and the M2 message is
asserted to name the unparsed count. `tests/test_stage_registry.py` pins the literal label in
`DELTA_BRIEF_INSTRUCTION`, and `tests/test_design_doc.py` pins §8.1's label and a §17 row for
task 04-X2.1 matched by task id rather than by `Z` number.

## 4. What it deliberately did not do

- **It did not change what M2 decides.** Only its message and recorded outcome became
  diagnosable; the stop/continue routing is exactly as before.
- **It did not change `_collect_blocks`' block-boundary behaviour.** The alternative repair —
  stopping the declaration line from being absorbed into the preceding finding — would change
  round-1 and round-2 parsing far beyond this task, and roadmap decision (a) rules it out.
- **It did not touch `aidw/verdict.py`, `parse_verdict`, or M3's declaration parsing.** Those
  belong to the whole-review contract, which this task only had to avoid disturbing.
- **It added no new surface.** No stage id, agent id, `when=` token, `paths.*` key,
  state-schema field, prompt file, or prompt-classification class was introduced;
  `REQUIRED_PROMPTS`, `STAGE_IDS` and the `--dry-run` plan output stay byte-identical. This
  matters because each of those surfaces is a contract of its own, and a verdict-label fix has
  no business touching them.
- **It did not expand into the orchestrator decomposition (06-M1) or a new epic.** X2 has no
  further tasks and X1 is complete, so there was nothing here to start.
- **It did not edit the roadmap entry** `docs/tasks/04 - Enhancements.md`; flipping that
  checkbox belongs to the single `update-roadmap` edit.
- **It did not commit, push, or open a pull request** — delivery is a later stage's job.

## 5. Verification

The build results record one full-suite invocation and four named gates, all taken on the same
working tree, `1e155a8eb6fa`, which is the task-prompt commit plus the uncommitted
implementation, test and document changes. No `--force` was used and no outcome was reused from
an earlier tree.

`uv sync --frozen` completed with exit 0 (`Checked 19 packages in 1ms`). The test gate, run as
`aidw gate run suite` over `uv run --frozen pytest`, **passed with 2577 tests in 57.85s** —
recorded as `passed: gate 'suite' passed for tree 1e155a8eb6fa at 2026-11-29T03:51:37Z by stage
'record-implementation-results'`. `uv run --frozen aidw doctor` exited 0 with `24 checks: 0
failed, 2 warning(s)`; the two warnings are a dirty working tree on `04-X2.1` and a missing
`.mcp.json`, neither of which is a gate failure. `uv run --frozen aidw agents validate --strict`
exited 0 with `11 agent config(s): 0 error(s), 0 warning(s)`. `uv run --frozen aidw prompts check`
exited 0 with `resolved repo prompts: 0 error(s), 0 warning(s)` and 43 prompt files. `git diff
--check` exited 0 with no output. There is no build gate: `AGENTS.md` declares no build command
and CI runs only `uv sync --frozen`, `pytest` and `doctor`, so that row is marked not-applicable
rather than invented.

The task-specific checks are all covered by that same single suite rather than by separate
runs. The traceability drift pins passed inside it, and were also recorded separately on the
same tree as `gate traceability: passed (tree 1e155a8eb6fa, stage update-traceability,
2026-11-29T03:49:58Z, 1.153s, 101 passed in 0.91s)`, cited from the gate store rather than
re-run. The alias table, the `RESOLVED_ROUND` declaration-line regression, the unrecognised
label/value behaviour and the count helper passed within `tests/test_findings.py`; the
`DELTA_BRIEF_INSTRUCTION` label assertions passed within `tests/test_stage_registry.py`; the
workflow-level regression — `Resolution verdict: resolved` plus `Verdict: Approve` continuing
while the four fail-closed variants still stop, with the M2 message naming the unparsed count —
passed within `tests/test_prompt_workflow.py`. The build results record no failure and no
unverified row: the only check not run is the build row, which this repository does not have.
The claim that `aidw/verdict.py`/`parse_verdict`/M3 are untouched and that no new stage id,
`when=` token, `paths.*` key, state field, agent id or prompt-classification class exists is
recorded as established by inspection of the change set (`git diff main...HEAD` plus
`git status`), not by a gate.

No per-module test counts were taken for the four touched test modules, because their tests live
inside the one full-suite invocation and a second run to obtain per-file numbers would be the
re-run the recording stage must not buy.
