# Summary — M1.1: Decouple `doctor` from `workflows.prompt`

## 1. The problem it was solving

`aidw doctor` performed a CLI inspection — its advisory `specs dir` check — but reached into
`aidw.workflows.prompt` to borrow the one filename predicate that check needs,
`spec_document_number`. That made a CLI layer depend on a workflow's internals, and the
workflow was the only shared home for a rule that `doctor` and the prompt workflow must agree
on. The task prompt frames M1.1 as the warm-up for the orchestrator-decomposition epic: an
inspection reaching into a workflow is exactly the coupling the later decomposition cannot
afford, so the layering rule had to be established first. The rule itself —
`^Design (\d+(?:\.\d+)?) - `, anchored and case-sensitive — must survive the move unchanged,
because a doctor-local glob that disagrees with the resolver would either pass a directory that
resolves to zero candidates or warn on one that resolves cleanly.

## 2. The core idea

Relocate the predicate rather than rewrite it. `spec_document_number` and its only dependency
`_SPEC_DOCUMENT_RE` moved, byte-identically, out of the prompt workflow into a new non-workflow
module `aidw/specs.py`, and both importers now take the one object from there. The competing
option was an existing shared module such as `aidw/target_config.py`; the build results record
that the predicate is G1.3 spec-resolution rather than config loading, so a dedicated module
keeps `target_config.py` config-only and gives the rule one obvious home. Because the function
body, signature and regex are untouched, the move is import relocation only: `_spec_document_matches`,
`_spec_gaps`, `_cited_specs` and the doctor `specs dir` WARN semantics stay as they were.

## 3. What was built, piece by piece

The new `aidw/specs.py` holds the regex and the predicate with a docstring citing design §8.1
and stating the shared-status rationale — both `doctor` and the prompt workflow import this one
predicate. It imports nothing from `aidw.workflows`, which makes the dependency direction
one-way: workflows may import shared modules, a shared module never imports a workflow.

`aidw/workflows/prompt.py` lost its local `_SPEC_DOCUMENT_RE` and `spec_document_number` and
gained a module-level `from aidw.specs import spec_document_number`. That re-export is
deliberate rather than incidental: `prompt_workflow.spec_document_number` must stay importable
for `tests/test_roadmap_format.py`, and `_spec_document_matches` keeps calling it unchanged.

`aidw/doctor.py` now imports the predicate from `aidw.specs` instead of the workflow.
`_check_specs_dir` keeps calling it unchanged; only the stale references around it were
re-pointed — the import comment above the import and the `_check_specs_dir` docstring, which
now names `aidw.specs.spec_document_number` as the shared owner and records that no CLI
inspection reaches into a workflow.

The tests pin the move in two places. `tests/test_specs.py` is new: it checks the pure predicate
against the task prompt's four cases, the separator and anchoring rules, verbatim return values,
totality/determinism, and a seeded property sweep. It also asserts the layering contract
structurally — that `specs`, `doctor` and `prompt_workflow` hold the same object, that no `aidw`
module performs a symbol-level import from `aidw.workflows.prompt`, and that `aidw/specs.py`
imports nothing from the workflows package. `tests/test_doctor.py` imports
`spec_document_number` from `aidw.specs`, keeps the `doctor.spec_document_number is
spec_document_number` identity assertion, and adds a focused test for that identity plus the
docstring pin. The task prompt file itself was committed on the branch earlier.

## 4. What it deliberately did not do

The task was scoped to import relocation, and the recording preserves several deliberate
omissions. M1.2, splitting `tests/test_prompt_workflow.py` by area, is the next task — no test
file was split or reorganised here. M1.4–M1.9, the preflight extraction and orchestrator
decomposition, are separate tasks — no phase function was extracted and no `run()` body was
touched. No G1.3 resolution behaviour changed: `_spec_document_matches`, `_spec_gaps`,
`_cited_specs` and the doctor WARN semantics are byte-identical, because a logic change would
break the byte-identity guarantee the task relies on. No config key, checker, status
vocabulary, or `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry was added. `design.md` was not
edited — neither §17 nor §4's module map — because the roadmap Notes state this is a
behaviour-preserving layering fix and Z23 already records it. And this stage did not commit,
push or open a pull request; delivery owns that.

## 5. Verification

The build results record the repo's gate as green. `uv sync --frozen` checked 19 packages, and
`uv build --out-dir <tmp>` produced both the sdist and the wheel. The full test suite passed with
`2655 passed in 58.03s` — cited from the reusable gate `suite` for tree `057606c669f5`, recorded
by the `update-traceability` stage. `uv run --frozen aidw doctor` passed with `25 checks: 0
failed, 2 warning(s)`, cited from the reusable gate `doctor` for the same tree, recorded by the
`test` stage. `aidw prompts check` reported `0 error(s), 0 warning(s)`, `aidw agents validate
--strict` reported `11 agent config(s): 0 error(s), 0 warning(s)`, and `git diff --check`
produced no output. The task-specific gates also held: `grep -r "from aidw.workflows.prompt"
aidw/` returned no matches, and `aidw/specs.py` imports nothing from `aidw.workflows` (only its
docstring names the resolver).

One row is honestly unverified: the task's "`aidw doctor` output byte-identical before vs after
for the same target" check could not be confirmed, because the before-state cannot be retrieved
on this branch without reverting the change, which this stage must not do. Behaviour preservation
is instead covered by the unrebaselined doctor and prompt-workflow tests in the full suite. The
build results also note that the suite and doctor gates were reused from earlier stages of the
same run rather than re-run, and that the M1.1 roadmap checkbox was still unticked at recording
time — flipping it belongs to the `update-roadmap` stage.
