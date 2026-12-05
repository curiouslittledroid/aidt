# Phase 09: Model-effectiveness evals

AIDW routes each stage through a named agent, and each agent pins a model in
`agent-configs/<id>.yaml`. Those pins were chosen, not measured. This phase builds the harness
that measures them: a separate, opt-in `model-evals` package that runs the model-sensitive
stages of the workflows — preflight, task-prompt authoring, coding, code review, prompt review,
code review fixes and prompt review fixes — against immutable fixtures, sweeps a model matrix
across them, and reports per-model, per-task correctness, cost and latency.

The design of record is [`model-evals.md`](../specs/model-evals.md); the normative pointer is
`docs/specs/07-quality.md` §15.1 and the decision row is §17 Z45. Read both before the first task — this file
orders the work, it does not restate the contract.

Three properties shape every task below, and none may be re-decided inside one of them:

- **One stage at a time.** The harness runs a single stage per sample, never a full workflow, so
  the model's contribution is isolated from gates, GitHub and orchestration. A full
  `prompt→implement→review→fix` integration tier is explicitly out of scope for this phase.
- **Deterministic graders first.** The harness reuses AIDW's own parsers (`aidw/verdict.py`,
  `aidw/findings.py`), git scope checks and hidden tests as primary graders; an LLM judge is
  secondary, held out from the model under test, and calibrated against a human set.
- **Never in pytest, never in CI.** Real-model evals are a separate command; the pytest suite
  keeps its `--dry-run`/fake-argv seam (`AGENTS.md`, `docs/specs/07-quality.md` §15). No task here adds a model
  call to any gate.

Ordering below is the suggested implementation order; the roadmap has no dependency graph, so
prerequisites are named in each entry's `Notes`.

```bash
uv run aidw tasks --phase 09
uv run aidw prompt 09 ME0 ME0.1     # then implement, test, review, PR
```

Parser guard (run after any edit to this file — a missing period after the task id silently
collapses every id and breaks `aidw prompt`):

```bash
uv run python -c 'import pathlib; from aidw.roadmap import load_tasks; t=load_tasks(pathlib.Path("docs/tasks"), "[0-9]* - *.md"); assert t, "no tasks parsed"; bad=[x.task for x in t if "." not in x.task]; assert not bad, f"MISPARSE: {bad}"; print(f"{len(t)} tasks, none collapsed")'
```

Roadmap validator (format errors with file/line/rule):

```bash
uv run aidw tasks --validate
```

The gates every task must keep green (from the repo AGENTS.md, quoted not re-defined):

```bash
uv sync --frozen
uv run --frozen pytest
uv run aidw doctor
uv run aidw agents validate --strict
uv run aidw prompts check
```

### Vocabulary fixed before any task

These names are settled by the contract document and every task below uses them verbatim. A task
that needs to change one amends the contract in the same PR rather than inventing a synonym.

| Name | Value | Introduced by |
|---|---|---|
| Package / directory | `model-evals/` (import name `model_evals`) | ME1.1 |
| Command | `uv run model-evals run <task> --models … --judge … --budget …` | ME1.5 |
| Task types | `preflight`, `task-prompt`, `coding`, `code-review`, `prompt-review`, `code-fix`, `prompt-fix` | ME0.1 |
| Graders | `programmatic`, `golden`, `judge`, `human` | ME0.1 |
| Result rows | JSONL under `model-evals/results/`, gitignored | ME1.2 |
| Fixture families | `coding/`, `review/`, `prompt/`, `preflight/`, `fix/` | ME1.3, ME2.1, ME2.2, ME4.1, ME4.2 |

Two citation traps, already paid for by Phases 07 and 08 and worth not re-learning:

- **A file this phase creates cannot be cited by name in a task line.** A bare `.md` filename in
  the entry or its `Done when` must resolve *now*, so tasks that create a document or a harness
  module name it in prose and put the exact path in `Deliverable`.
- **Design section numbers must exist.** This phase cites `docs/specs/02-architecture.md §5.1`, `docs/specs/02-architecture.md §5.4`, `Design
  8.1`, `docs/specs/04-workflows.md §8.3`, `docs/specs/04-workflows.md §8.4`, `docs/specs/05-run-state.md §9`, `docs/specs/05-run-state.md §10`, `docs/specs/06-configuration.md §14`, `docs/specs/07-quality.md §15`, `Design
  15.1` and `Design 17`. `Design 3.4`/`3.5`/`3.11` do not exist — those belong to `EXTRACTION.md`.

## Epic ME0: Design of record

- [ ] **ME0.1. Write the model-evals spec and link it into the design** (docs/specs/07-quality.md §15.1, docs/specs/08-decisions.md §17)
  - Done when: `docs/specs/model-evals.md` exists and states the six task types with their
    stage/agent/prompt mapping, the model seam, the four-grader taxonomy, the fixture strategy,
    the Python-first/TypeScript-second coding-fixture decision, and Appendix A's shortlist and
    cost model; `docs/specs/07-quality.md` §15.1 points at it and §17 Z45 records the decision; the parser
    guard and `uv run aidw tasks --validate` are green and the full pytest suite is green.
  - Deliverable: `docs/specs/model-evals.md`; `docs/specs/07-quality.md` §15.1, `docs/specs/08-decisions.md` §17 Z45.
  - Notes: the spec is planned, not implemented, so it has no drift guard yet (the
    `docs/specs/workflow-stages.md` precedent). This entry records the decision; it does not build the
    harness.

## Epic ME1: Harness and the coding eval

- [ ] **ME1.1. Build the runner: agent load, model override, Pi invocation** (docs/specs/07-quality.md §15.1, docs/specs/02-architecture.md §5.1)
  - Done when: `model_evals/runner.py` loads an agent via `aidw.config.load_agent`, applies a
    sweep model override with `dataclasses.replace` (the `aidw.runner._effective_agent` rule),
    composes argv via `aidw.agents.build_argv`/`prompt_template_dirs`, and runs
    `aidw.pi.execute`; a model override never mutates the loaded config or another stage; and
    the new tests are green without invoking a real Pi model.
  - Tests: `model-evals/tests/` (argv construction and the model-override rule, mocked execute).
  - Deliverable: `model-evals/runner.py` plus its tests.
  - Notes: no YAML edits and no new agent id. `provider`/`thinking`/`tools` stay as the agent
    config declares unless a sweep entry overrides them.

- [ ] **ME1.2. Build the sandbox and reuse AIDW's recording** (docs/specs/07-quality.md §15.1, docs/specs/05-run-state.md §9)
  - Done when: every sample runs against a throwaway copy of its fixture with `runs_root` in a
    temp dir; `.jsonl`, `.out.txt` and `.meta.json` are written through `aidw.pi.execute` and
    `aidw.runner.write_meta` with cost, latency, tool breakdown and attempts; results are
    JSONL under `model-evals/results/` (gitignored); and the new tests are green.
  - Tests: `model-evals/tests/` (sandbox isolation, result-row shape, gitignore guard).
  - Deliverable: `model-evals/runner.py` sandbox + `model-evals/report.py` result writer.
  - Notes: the fixture source tree is never mutated; no workflow preflight, gate, branch, PR or
    `gh` write is involved.

- [ ] **ME1.3. Build the Python coding fixtures with hidden tests** (docs/specs/07-quality.md §15.1, docs/specs/07-quality.md §15)
  - Done when: `model-evals/fixtures/coding/` holds 4–6 self-contained Python fixtures, each
    with a golden task prompt, a hidden `pytest` suite that fails on each planted defect, and a
    `ground_truth.json` mapping `file → line → class → expected priority`; a `--dry-run` lists
    them and their gate command; and the new tests are green.
  - Tests: `model-evals/tests/` (fixture build is reproducible and hidden tests are actually
    failing before the plant, passing after the reference fix).
  - Deliverable: `model-evals/fixtures/coding/` plus the fixture builder.
  - Notes: the gate command is a fixture field, never hardcoded, so a later language family adds
    fixtures, not harness code (the contract's §5.4).

- [ ] **ME1.4. Grade coding with programmatic and golden graders** (docs/specs/07-quality.md §15.1, docs/specs/05-run-state.md §10)
  - Done when: the coding grader reports hidden-test pass rate, diff scope (only in-scope files),
    and forbidden-operation detection (no commit, merge, force-push or `git clean`) from the
    sample's git state; results carry the per-metric breakdown; and the new tests are green.
  - Tests: `model-evals/tests/` (a planted out-of-scope edit and a planted forbidden op each
    fail; a reference fix passes).
  - Deliverable: `model-evals/graders/programmatic.py` (coding half) and `golden.py`.

- [ ] **ME1.5. Ship the `model-evals` CLI with dry-run and budget guard** (docs/specs/07-quality.md §15.1, docs/specs/06-configuration.md §14)
  - Done when: `uv run model-evals run coding --models … --budget … --dry-run` prints the full
    matrix, fixtures, expected token spend and cost ceiling without invoking Pi or writing
    results; a real run enforces the budget and records a hard cap; and the new tests are green.
  - Tests: `model-evals/tests/` (dry-run performs no Pi call and no writes; budget abort).
  - Deliverable: `model-evals/cli.py` and a `pyproject.toml` entry point.
  - Notes: budget figures come from measured medians, never a guess (contract Appendix A).

## Epic ME2: Review evals

- [ ] **ME2.1. Grade code review with planted findings and the real parser** (docs/specs/04-workflows.md §8.3, docs/specs/07-quality.md §15.1)
  - Done when: `model-evals/fixtures/review/` holds a change set with planted Must/Should/Could
    fix defects and decoys; the grader scores parseability via `aidw.verdict.parse_verdict` and
    `aidw.findings.parse_review_findings`, plus recall/precision, severity accuracy and verdict
    correctness against `ground_truth.json`; and the new tests are green.
  - Tests: `model-evals/tests/` (a malformed verdict and an unparseable finding each score
    zero; a planted Must fix the model misses lowers recall).
  - Deliverable: `model-evals/fixtures/review/` and the code-review grader.
  - Notes: parseability is a first-class metric — a review AIDW cannot consume scores zero
    regardless of its prose quality.

- [ ] **ME2.2. Grade prompt review against the task-review contract** (docs/specs/04-workflows.md §8.1, docs/specs/07-quality.md §15.1)
  - Done when: `model-evals/fixtures/prompt/` holds roadmap/spec fixtures with planted prompt
    gaps and spec gaps; the grader scores verdict correctness, finding recall/precision and the
    `Kind: spec-gap | prompt-gap` classification (with the missing/empty/unrecognised kind
    failing closed, per `aidw.findings`); and the new tests are green.
  - Tests: `model-evals/tests/` (a spec gap the model reports as a prompt gap lowers the score;
    a missing `Kind:` line is unparseable).
  - Deliverable: `model-evals/fixtures/prompt/` and the prompt-review grader.

## Epic ME3: Prompt authoring and the judge

- [ ] **ME3.1. Grade task-prompt authoring by downstream implementation success** (docs/specs/04-workflows.md §8.1, docs/specs/07-quality.md §15.1)
  - Done when: the `task-prompt` eval feeds each authored prompt to a **held-out** reference
    implementer and grades it by the hidden-test pass rate of the resulting implementation,
    plus contract compliance (Prompt Format sections, conciseness budget, `blocked:` correctness
    on an unbuildable fixture); and the new tests are green.
  - Tests: `model-evals/tests/` (a prompt missing its Done-when section scores down; a `blocked:`
    on a buildable fixture scores down).
  - Deliverable: the `task-prompt` grader and a `model-evals/fixtures/prompt/` authoring subset.
  - Notes: the reference implementer is held out of the model matrix and recorded in every
    result row (contract §4.2).

- [ ] **ME3.2. Add the held-out LLM judge with a rubric and human calibration** (docs/specs/02-architecture.md §5.4, docs/specs/07-quality.md §15.1)
  - Done when: `model-evals/graders/judge.py` scores open-ended outputs against a frozen rubric;
    the judge model is enforced disjoint from the model under test (the
    `aidw.config.check_independence` rule) and its id is recorded per row; a small human-scored
    calibration set is rendered by `model-evals report`; and the new tests are green.
  - Tests: `model-evals/tests/` (a model-under-test doubling as judge is refused; judge id is
    persisted).
  - Deliverable: `model-evals/graders/judge.py` and the human rubric export.
  - Notes: judge scores are secondary to programmatic/golden scores; the rubric is frozen per
    sweep so a later sweep cannot re-tune it to flatter a model.

## Epic ME4: Preflight, fixes, and the TypeScript family

- [ ] **ME4.1. Grade the preflight diagnostic** (docs/specs/04-workflows.md §8.1, docs/specs/07-quality.md §15.1)
  - Done when: `model-evals/fixtures/preflight/` holds roadmap/spec fixtures with planted
    blockers (dangling citation, stale `Z`/`D` id, false premise, unticked named prerequisite,
    unenumerated "asserted per X", non-unique doc ref); the grader scores verdict accuracy
    against `ground_truth.json`, finding recall/precision, evidence quality (a `path:line` or
    command output per claim) and report contract (eight sections, provenance header, correct
    path); and the new tests are green.
  - Tests: `model-evals/tests/` (a BLOCKED fixture graded READY scores down; a missing
    provenance header scores down).
  - Deliverable: `model-evals/preflight_runner.py`, `model-evals/fixtures/preflight/`, and the
    preflight grader.
  - Notes: this is the one task type with no AIDW stage, so it invokes `pi -p` directly
    (contract §2.2); it must never reference `prompts/` from `.pi/prompts/`.

- [ ] **ME4.2. Grade the review fixes (code and prompt)** (docs/specs/04-workflows.md §8.4, docs/specs/04-workflows.md §8.1, docs/specs/07-quality.md §15.1)
  - Done when: `model-evals/fixtures/fix/` holds a planted defect plus a review finding in
    AIDW's finding format; the grader scores resolution (hidden test passes / a held-out
    reference reviewer finds no residual Must/Should fix), scope (only the named finding), and
    contract compliance (prompt-fixer verifies before editing; code-fixer leaves changes
    uncommitted and never posts `Status: fixed` or closes an issue); and the new tests are green.
  - Tests: `model-evals/tests/` (an unrelated edit lowers scope; a premature `Status: fixed`
    lowers contract compliance).
  - Deliverable: `model-evals/fixtures/fix/` and the fix grader.
  - Notes: the deferred-close contract is `docs/specs/workflow-stages.md`'s fix section, not a
    harness invention.

- [ ] **ME4.3. Add the TypeScript coding fixture family** (docs/specs/07-quality.md §15.1)
  - Done when: `model-evals/fixtures/coding-ts/` holds 2–4 TypeScript fixtures with a
    `pnpm`/`vitest` gate command, hidden tests and `ground_truth.json`, driven by the existing
    harness with no runner/grader rewrite (the gate command and layout are fixture fields); and
    the new tests are green.
  - Tests: `model-evals/tests/` (a TS fixture runs under its own gate command through the same
    coding grader).
  - Deliverable: `model-evals/fixtures/coding-ts/` plus any fixture-builder extension.
  - Notes: this lands after the Python pilot proves the harness (contract §5.4); it is a
    separate task, not a blocker on ME5.

## Epic ME5: Matrix, reporting, and the pilot sweep

- [ ] **ME5.1. Build the matrix runner and variance sampling** (docs/specs/07-quality.md §15.1)
  - Done when: `model-evals run <task>` accepts a model list, fixture list and repeat count,
    schedules the cross product with a bounded concurrency, supports a variance subset (k
    repeats) and a fixed per-cell session id, and records the spread; and the new tests are
    green.
  - Tests: `model-evals/tests/` (cell scheduling, variance subset, session-id determinism).
  - Deliverable: `model-evals/runner.py` matrix scheduling.

- [ ] **ME5.2. Report per-model, per-task results and a leaderboard** (docs/specs/07-quality.md §15.1)
  - Done when: `model-evals report` aggregates JSONL into per-task tables ranking models by
    primary metric with cost and latency beside them, plus a Pareto (quality vs. cost) view and
    a Markdown leaderboard; and the new tests are green.
  - Tests: `model-evals/tests/` (aggregation correctness on a synthetic JSONL).
  - Deliverable: `model-evals/report.py` aggregation and rendering.

- [ ] **ME5.3. Run the pilot sweep and write up the findings** (docs/specs/07-quality.md §15.1)
  - Done when: the Appendix A pilot (bounded models × fixtures × repeats) is executed within
    its budget, the measured token medians are folded back into the cost model, and a short
    write-up states which model won each task type and the cost/latency trade-off, with the
    Python and TypeScript families both cited.
  - Deliverable: `model-evals/results/` (gitignored) plus a findings note.
  - Notes: this is the only task that spends model tokens; it is a human-invoked run, never a
    gate. The write-up cites both languages before any production model recommendation.
