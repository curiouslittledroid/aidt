# Model-effectiveness evals for AIDW workflow tasks

**Status.** Design of record for Phase 09. This document specifies a harness that runs the
model-sensitive stages of the AIDW workflows against immutable fixtures, sweeps a model matrix
across them, and reports per-model, per-task scores for correctness, cost and latency. It is
**planned, not implemented**: nothing here exists in the tree yet, and this document has no
drift guard (there is no code to assert it against). It is cited from `docs/specs/07-quality.md` §15.1 and the
decision row §17 Z45; the work is ordered in `docs/tasks/09 - Model evals.md`.

| Activity | Owner |
|---|---|
| This doc | Phase 09, epic ME0 (planned) |
| Harness package `model-evals/` | Phase 09, epic ME1 (planned) |
| Fixture families and planters | Phase 09, epics ME1/ME2/ME4 (planned) |
| Model sweep, reporting, leaderboard | Phase 09, epic ME5 (planned) |

**The code wins.** When the harness ships, its modules are normative and this document is
re-baselined against them (the `docs/specs/workflow-stages.md` / `docs/specs/target-repo-config.md`
precedent). Until then the document is the contract the tasks build against.

---

## 1. Purpose and scope

AIDW routes each stage through a named agent, and each agent pins a model in
`agent-configs/<id>.yaml`. Those pins were chosen, not measured. The question this document
answers is: *for preflight, task-prompt authoring, coding, review and review-fix, which model
does each job best, and at what cost?*

The answer is produced by a **separate, opt-in harness** that:

- runs **one stage at a time** (never a full workflow) so the model's contribution is isolated
  from gate, GitHub and orchestration effects;
- runs against **immutable, versioned fixtures** with known ground truth (planted defects,
  hidden tests, golden outputs);
- sweeps a **model matrix** over those fixtures;
- grades each run with **deterministic graders first**, an LLM judge second, and human rubric
  export last;
- reports **correctness, cost, latency and token usage** per `(task, model, sample)`.

This is **not** part of the pytest gate, never runs a model in CI, and never merges a PR or
touches GitHub. It is a research/operator tool that lives beside `aidw exec`, reusing its
library rather than reimplementing it.

## 2. What is measured: the six task types

Authoring, reviewing and fixing each split into a **prompt-domain** pair and a **code-domain**
pair. Each is a distinct skill and a distinct contract, so each is a distinct eval.

| # | Task type | Stage | Agent | Prompt | Model seam |
|---|---|---|---|---|---|
| 1 | **Preflight** | `P0` | `preflight` | `prompts/preflight.md` | agent `model:` |
| 2 | **Task-prompt authoring** | `P1` | `task-author` | `prompts/task-prompt.md` | agent `model:` |
| 3 | **Coding** | `I1` | `implementer` | `prompts/impliment-task.md` | agent `model:` |
| 4a | **Code review** | `R1`/`F3` | `code-reviewer` | `prompts/code-review.md` | agent `model:` |
| 4b | **Prompt review** | `P2` | `task-reviewer` | `prompts/task-review.md` | agent `model:` |
| 5a | **Code review fix** | `F1` | `fixer` | `prompts/fix-next-review-followup.md` | agent `model:` |
| 5b | **Prompt review fix** | `P2-fix-*` | `task-fixer` | `prompts/task-review-fixes.md` | agent `model:` |

The mapping is asserted against `aidw.stage_registry.DEFAULTS` in the tasks that build the
harness, so a re-agenting or rename fails the harness's own tests rather than silently
evaluating the wrong stage.

### 2.1 Model seam

AIDW sets the model **per agent** in the config YAML; there is no CLI model selector
(`--force-model` is a boolean that bypasses the reviewer≠author independence check, `docs/specs/02-architecture.md` §5.4). The harness therefore applies the model override the same way the runner applies a
per-stage `model:` override: `dataclasses.replace(load_agent(id), model=model)` at load time
(`aidw/runner.py:_effective_agent`). No YAML is edited, and `provider`/`thinking`/`tools` stay
as the agent config declares them unless a sweep entry overrides them.

### 2.2 Invocation and recording

The harness reuses, does not reimplement:

- `aidw.agents.build_argv` and `aidw.agents.prompt_template_dirs` to compose the Pi argv;
- `aidw.prompts.render_prompt_file` (+ `inject_repo_conventions` / `inject_gate_block`) to
  render the exact stdin payload a real stage receives;
- `aidw.pi.execute` and `aidw.runner.write_meta` to run Pi and persist `.jsonl`, `.out.txt` and
  `.meta.json` with cost, latency, tool breakdown and attempts — the same evidence a real run
  records, so every eval sample is auditable;
- `aidw.verdict.parse_verdict` / `aidw.findings.parse_review_findings` as the **parseability
  grader** — "did the model emit something AIDW can actually consume" is a first-class metric.

For task type 1 (preflight), the harness uses the same stage seam as every other type: `P0` of
`aidw preflight` (07-C8.4) runs `prompts/preflight.md` on the `preflight` agent, so a sample is
`load_agent("preflight")` with the model replaced, the prompt rendered, and the report the stage
writes graded — there is no separate `pi -p` diagnostic path to keep in step
(docs/specs/04-workflows.md §8.8).

## 3. Architecture

```
model-evals/                      # new top-level directory (import name: model_evals)
  cli.py                          # `uv run model-evals run <task> --models … --judge … --budget …`
  runner.py                       # load_agent → replace(model=…) → build_argv → pi.execute
  fixtures/                       # versioned fixture repos + planters + goldens
    coding/  review/  prompt/  preflight/  fix/
  graders/
    programmatic.py               # parsers, git scope, hidden tests, report schema
    golden.py                     # planted-ground-truth matching
    judge.py                      # held-out LLM judge, rubric, calibration
  report.py                       # JSONL + CSV/Markdown leaderboard
  results/                        # machine-local, gitignored
```

### 3.1 Sandbox

Every sample runs against a **throwaway copy** of its fixture — a temp git worktree or clone —
and is reset between samples. `runs_root` points at a temp dir. The source fixture is never
mutated, and no workflow preflight, gate, branch, PR or `gh` write is involved. A sample may
invoke the fixture repo's own test command (its "gate"), but that command runs inside the
sandbox, never against the toolkit tree.

### 3.2 Determinism and variance

- A fixed `--session-id` per `(task, model, sample)` enables Pi's session cache to be reused
  across repeats where that is desired; a sweep flag disables the session for a cold-cache pass.
- `thinking` and temperature are **not** silently pinned: the harness records what the agent
  config declares and runs a small variance subset k times, reporting the spread rather than
  pretending a single sample is a measurement.

### 3.3 Budget and safety

- A hard total `--budget` (USD) and per-agent `max_cost_usd`; the runner aborts or skips the
  remaining cells when either is exceeded.
- A pre-run `--dry-run` that prints the full matrix, the fixtures, the expected token spend
  (from the most recent measured medians, never a guess), and the cost ceiling, before any Pi
  invocation.

## 4. Grading model

Four graders, in priority order. Deterministic graders must carry as much signal as possible;
the LLM judge is secondary and calibrated; human review is a spot-check, not a gate.

| Grader | What it scores | Deterministic? | Cost |
|---|---|---|---|
| **Programmatic** | verdict/finding parseability (AIDW's own parsers), hidden-test pass, diff scope, forbidden-operation detection (git status/reflog), report schema, `blocked:` correctness | yes | ~0 |
| **Golden** | planted-defect recall/precision, severity accuracy, verdict accuracy vs. ground truth | yes | ~0 |
| **LLM judge** | open-ended quality (prompt completeness, review reasoning, preflight argumentation) against a fixed rubric | no | model tokens |
| **Human rubric export** | calibration of the judge + the fixture's own ground truth | — | person time |

### 4.1 Metrics

Per `(task, model, sample)`: verdict/score, pass/fail, **parseability**, recall/precision/F1
(where applicable), hidden-test pass, judge score, `cost_usd`, wall time, generation seconds,
tokens (in/out/cache/reasoning), tool calls, tool errors, retries.

Aggregated per `(task, model)`: median + mean cost/latency, pass rate, F1, judge score; a
**Pareto view** (quality vs. cost); and a Markdown leaderboard. Machine output is JSONL.

### 4.2 Judge independence (hard rule)

The judge model, the reference implementer used to grade task-prompt authoring, and the
reference reviewer used to grade fixes are all **held out**: a model under test may never grade
its own work or the work it is scored against. The harness enforces this with the same
disjointness rule as `aidw.config.check_independence` and records the judge's id in every
result row.

## 5. Fixtures

### 5.1 Builder

A fixture builder (mirroring the seed approach in `tests/prompt_workflow_harness.py`) emits a
minimal target repo: `design.md`/specs, `docs/tasks/*.md` roadmap, `docs/task-prompts/`,
`docs/implementation-results/TEMPLATE.md`, root `AGENTS.md` with the fixture's gate commands,
and an optional `aidw/config.yaml`. Every fixture is versioned and immutable during a sweep.

### 5.2 Planters and ground truth

- **Roadmap/spec planters** (task types 1, 2, 4b, 5b): dangling citation, stale `Z<n>`/`D<n>`
  id, false code premise, unticked named prerequisite, "asserted per X" with X unenumerated, a
  doc ref that resolves non-uniquely. `ground_truth.json` lists each planted defect with its
  class and expected verdict.
- **Code planters** (task types 3, 4a, 5a): injected defects with a mapping
  `file → line → class → expected priority`, plus decoys, plus a hidden test suite that fails on
  each planted defect.

### 5.3 Goldens

Expected verdict/finding/prompt per fixture, stored beside it and matched by a tolerant matcher
(never byte-equality for prose).

### 5.4 Coding fixtures: Python first, TypeScript second

The coding eval (task type 3) is graded by running the fixture's own test command, so the
language is a **fixture property**, not a harness property: each fixture declares its layout
and its gate command, and the harness never hardcodes `pytest` (or any language).

Decision for the pilot: **Python-only first; add TypeScript as a second fixture family before
drawing production conclusions.**

- **Python is sufficient to start.** AIDT is Python; the `I1 implementer` stage is exercised
  by the repo's `pytest` gate, so Python fixtures get the most natural hidden-test story with
  zero extra tooling (the `uv`/`pytest` path already runs in CI). The pilot's job is to prove
  the harness and the grading methodology, and the skill being measured — "implement a task
  prompt's acceptance criteria against a spec and hidden tests" — is largely language-agnostic.
- **TypeScript is not optional in the end.** Mythical Forge is TypeScript, and it is where the
  tool will actually be used day-to-day. A conclusion drawn only from Python fixtures would
  silently underweight ecosystem-specific skill: TS project layout, type-checker contracts,
  `pnpm`/`vitest`/`jest` gate commands, and the different failure shapes TS code produces. So
  the TypeScript family is a **later, separately-gated phase**, not a nice-to-have, and the
  final model recommendation must cite both languages.
- **The harness is language-agnostic from day one** — the gate command, layout and toolchain
  are fixture fields — so the TypeScript family adds fixtures and planters, never a harness
  rewrite.

## 6. Model matrix and reporting

### 6.1 Matrix shape

A sweep is a cross product of `task type × model × fixture × repeats`. The pilot deliberately
samples: a few models per task (the incumbent plus 2–3 challengers), a handful of fixtures, and
k=2 repeats on a variance subset. See Appendix A for the shortlist and cost estimate.

### 6.2 Leaderboard

`uv run model-evals report --out leaderboard.md` emits, per task type, a table ranking models
by primary metric with cost and latency beside it, and a Pareto scatter. The JSONL results are
the source of truth; the leaderboard is a rendering.

## 7. Non-goals and constraints

- **Never in pytest, never in CI.** Real-model evals are a separate command; the pytest suite
  keeps its `--dry-run`/fake-argv seam (`AGENTS.md`, `docs/specs/07-quality.md` §15).
- **Reuse, don't reimplement** the Pi subprocess, parsers, config load and recording.
- **Single stages, not full workflows**, for the core matrix; a full `prompt→implement→review→fix`
  integration tier is a later, optional addition.
- **Read-only reviewers stay read-only** — a sweep entry may override `model`/`thinking`, never
  an agent's tool allowlist or `READ_ONLY_AGENTS` membership.
- **No secrets, no GitHub writes, no commits**; results under `model-evals/results/` are
  machine-local and gitignored.

## 8. Pilot phasing

| Phase | Deliverable | Gated by |
|---|---|---|
| ME1 | `model-evals/runner.py` + the coding (Python) eval with hidden tests | green pytest, harness `--dry-run` |
| ME2 | review evals (code review, then prompt review) graded by parser + ground truth | ME1 |
| ME3 | task-prompt authoring graded by downstream reference implementer + LLM judge | ME2 |
| ME4 | preflight eval + fix evals; TypeScript coding fixture family | ME3 |
| ME5 | model sweep, variance sampling, leaderboard, budget guard | ME1–ME4 |

The same phasing is expanded into tasks in `docs/tasks/09 - Model evals.md`.

## Appendix A — First-cut model shortlist and pilot cost estimate

### A.1 Shortlist

The shortlist is keyed to the task types; "incumbent" is the model the current
`agent-configs/<id>.yaml` pins. Challengers are placeholders to be validated against
`pi --list-models` and the provider catalog **before any spend** — names and prices here are
indicative, not purchased.

| Task type | Incumbent (agent config) | Challengers to try |
|---|---|---|
| Preflight | *(human's choice)* | a frontier reasoning model, a mid-tier, a small/cheap model |
| Task-prompt authoring | `task-author` → deepseek/deepseek-v4-pro | frontier A, frontier B, mid-tier |
| Coding | `implementer` → openrouter/deepseek/deepseek-flash-latest | frontier A, frontier B, a strong code-specialist, mid-tier |
| Code review | `code-reviewer` → openrouter/meta/muse-spark-1.3-contributor | frontier A, a code-specialist, mid-tier |
| Prompt review | `task-reviewer` → openrouter/meta/muse-spark-1.3-contributor | frontier A, frontier B, mid-tier |
| Code review fix | `fixer` → openrouter/z-ai/glm-5.3 | frontier A, frontier B, mid-tier |
| Prompt review fix | `task-fixer` → openrouter/z-ai/glm-5.3 | frontier A, frontier B, mid-tier |
| Judge (held out) | *(not under test)* | one frontier model, fixed for the whole sweep |

### A.2 Cost model

Cost per sample is the sum over attempts of:

```
(input_tokens × $in/1M) + (output_tokens × $out/1M) + (cache_read × $cache/1M) + (cache_write × $cache_w/1M)
```

The numbers come from three sources, in order of authority: (1) the provider catalog behind
`pi --list-models` (never a guess), (2) the measured medians from the first real eval runs,
(3) the existing per-stage `.meta.json` records for the incumbent models.

### A.3 Worked pilot estimate (indicative)

The token medians below are **placeholders to be replaced by measured medians**; the price is a
blended placeholder of ~$2/1M in and ~$8/1M out. Treat the bottom line as an order-of-magnitude
planning figure, not a quote.

| Task type | Est. tokens/sample | Est. cost/sample | Samples (5 models × 4 fixtures × 2 repeats) |
|---|---|---|---|
| Preflight | ~150k | ~$0.45 | 40 |
| Task-prompt authoring | ~200k | ~$0.60 | 40 |
| Coding | ~1.0M | ~$3.00 | 40 |
| Code review | ~500k | ~$1.50 | 40 |
| Prompt review | ~400k | ~$1.20 | 40 |
| Code review fix | ~600k | ~$1.80 | 40 |
| Prompt review fix | ~450k | ~$1.35 | 40 |
| Judge (across all samples) | ~300k/sample × 240 | ~$0.90 | 240 |

**Pilot total ≈ 280 samples ≈ $350–$500** at placeholder prices, dominated by the coding cells.
The real number must be recomputed from `pi --list-models` before `model-evals run` is first
invoked, and the run is hard-capped by `--budget`.

## Appendix B — Open questions and risks

| Risk / open item | Mitigation |
|---|---|
| Commercial-model cost is real and paid per run | Hard `--budget`; pre-run `--dry-run` prints expected spend; pilot is bounded to Appendix A's shape |
| Non-determinism (thinking levels, sampling) | k repeats on a variance subset; report spread; don't over-read single samples |
| LLM-judge bias (verbosity, style preference, self-preference) | Held-out judge, fixed rubric, human calibration set; judge scores are secondary to programmatic/golden scores |
| Fixture realism / overfitting | Seed roadmap/spec fixtures from this repo's own `docs/tasks/` + `design.md`; runnable code fixtures are self-contained and versioned |
| Grading the *open-ended* outputs (prompt quality, review reasoning) | LLM judge + a curated golden set; downstream-implementer success as the objective backstop for prompt authoring |
| A model improving its score without doing the work (reward hacking the graders) | Deterministic graders are checkable; ground truth is planted and fixed; judge rubric is frozen per sweep |

## Related documents

- `docs/specs/07-quality.md` §15.1 (pointer), §15 (testing strategy), §5.1/§5.4 (agent model and independence),
  §17 Z45 (decision).
- `docs/tasks/09 - Model evals.md` — the work, ordered into epics and tasks.
- `docs/specs/workflow-stages.md` — the stage/agent/prompt mapping this document's §2 asserts.
