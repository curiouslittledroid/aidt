# Phase 08: Merge readiness assessments

`aidw review` answers *is this change correct?* It does not answer the question the toolkit
needs next: *may this change merge without a human looking at it?* Today that answer is a human
reading a PR, which caps every unattended workflow at "wait for someone" and is the blocker on
queueing several task runs and letting each one hand off to the next by merging itself.

This phase adds a **merge-readiness assessment**: a standalone `aidw assess --pr <n>` workflow
that reads a completed review, measures what git can prove, asks a decision model the questions
git cannot answer, aggregates the two into one of three outcomes with a confidence, and records
the result as a citation-carrying artifact. It never merges. What it enables is a chain that
reaches a merge step a human authorised in config, which is the queueing behaviour this phase
exists for.

The design of record is [`merge-readiness.md`](../specs/merge-readiness.md); the normative summary is
`docs/specs/04-workflows.md` §8.7 and the decision row is §17 Z39. Read both before the first task — this file
orders the work, it does not restate the contract.

Three properties shape every task below, and none may be re-decided inside one of them:

- **Deterministic decision, probabilistic input.** The outcome is a pure function of measured
  signals, typed answers and a config policy. The model supplies probabilities, never the
  outcome, and a measured veto outranks any confidence.
- **Measured before judged.** Anything git can prove is measured in Python and is what the
  judge's claims are checked against; a disagreement between the two lowers confidence rather
  than being resolved in the judge's favour.
- **Keyed to content.** An assessment names the `verification` tree identity it was made
  against, so a re-push invalidates it. There is no cache and no `--resume`.

Ordering below is the suggested implementation order; the roadmap has no dependency graph, so
prerequisites are named in each entry's `Notes`.

```bash
uv run aidw tasks --phase 08
uv run aidw prompt 08 MR1 MR1.1     # then implement, test, review, PR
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
| Workflow | `assess`, command `aidw assess --pr <n>` | MR4.1 |
| Outcome tokens | `ready` \| `needs_human` \| `blocked` | MR3.1 |
| Signal kinds | `measured` \| `judged` | MR1.1, MR2.2 |
| Phases (Python) | `measure`, `judge`, `decide` — **not** stages | MR1, MR2, MR3 |
| Stage | `V1` `explain-assessment` — the workflow's only stage | MR4.2, MR5.1 |
| Agent | `merge-assessor` (read-only, fresh session) | MR5.1 |
| Modules | `aidw/measure.py`, `aidw/complexity.py`, `aidw/judge.py`, `aidw/assessment.py` | MR1–MR3 |
| Artifacts | `artifacts/assessment.json` (`schema: 1`), `assessment.md`, `assessments.jsonl` | MR3.2 |
| State | `state.assessment` (one dict per run) | MR3.1 |
| Config block | `assess:` (planned; refused until MR4.3) | MR4.3 |
| Chain outputs | `merge_ready`, `confidence`, `risk_tier`, `change_class` | MR6.1 |

Two citation traps, already paid for by Phase 07 and worth not re-learning:

- **A file this phase creates cannot be cited by name in a task line.** A bare `.md` filename in
  the entry or its `Done when` must resolve *now*, so tasks that create a prompt or a document
  name it in prose and put the exact path in `Deliverable`.
- **Design section numbers must exist.** This phase cites `docs/specs/04-workflows.md §8.7` (added with the
  contract), `docs/specs/03-gates-and-prompts.md §6`, `docs/specs/05-run-state.md §9.2`, `docs/specs/06-configuration.md §12.1`, `docs/specs/06-configuration.md §12.5`, `docs/specs/06-configuration.md §13`, `docs/specs/07-quality.md §15`
  and `Design 17`. `Design 3.4`/`3.5`/`3.11` do not exist — those belong to `EXTRACTION.md`.

## Epic MR0: Design of record

The phase is a contract before it is code. The outcome vocabulary, the aggregation rule and the
authority rules are far cheaper to agree once than to renegotiate eighteen times, and every task
below cites them rather than restating them.

- [x] **MR0.1. Write the merge-readiness contract and record the phase-08 decisions** (docs/specs/04-workflows.md §8.7, docs/specs/08-decisions.md §17)
  - Done when: the contract document exists at the path named in Deliverable and states its scope and the AIDT-authored-only rule; the vocabulary with one owner per term; the three outcomes with their fail-closed direction and exit codes; the measured-signal inventory with the per-language complexity capability matrix; the digest's composition, byte budget and fixed truncation order; the closed taxonomy with its repo-extensible path rules; the judge's questions, their essential subset and the conditional ones; the aggregation rule — the six vetoes, the soft vetoes, the `min`-of-essential-probabilities confidence and the conflict factor; the artifact schema, the corpus and the tree-identity citation rule; the workflow, its single stage and its three Python phases; the auto-approval chain shape with the gate-authority rule; the advisory rollout and the recalibration procedure; and the testing strategy. `docs/specs/04-workflows.md` §8.7 is reduced to the three invariants plus a pointer, §16 records the capability as planned, §17 records the phase's decisions in one row, and §18 records the calibration risk. The workflow reference gains a planned section that the drift guard deliberately does not parse.
  - Deliverable: the contract document under `docs/`; `docs/specs/04-workflows.md` §8.7, `docs/specs/07-quality.md` §16, `docs/specs/08-decisions.md` §17, `docs/specs/09-risks-and-acceptance.md` §18; `docs/specs/workflow-stages.md`; and this roadmap.
  - Tests: none added — the deliverable is documentation, and the existing drift suites are what prove the "gate impact: none" claim in §17's row. MR4.2 and MR4.3 add the pins in the PRs that make those tables true, rather than pinning a table that describes nothing.
  - Notes: Accepted 2026-12-03, before any task was authored, which is why this entry is already `[x]` — its choices are decisions, not drafts, and a later task that needs one changed amends the document and appends a `docs/specs/08-decisions.md` §17 row rather than re-deciding it locally. The contract names no stage id, config key or state field as existing; everything it describes is absent from the tree until the epic that builds it.

## Epic MR1: Measured signals

Everything git can prove, computed in Python with no model call and no network. This epic is
first because the judge is checked against it: an epic that shipped the judge first would have
no way to tell a confident answer from a correct one.

- [ ] **MR1.1. Change-set facts from git: shape, churn, purity and the class taxonomy** (docs/specs/04-workflows.md §8.7, docs/specs/07-quality.md §15, docs/specs/08-decisions.md §17)
  - Done when: `aidw/measure.py` exposes a pure `measure_change(base, change_set)` returning the `change`, `churn`, `purity`, `deleted_existing`, `classes` and `tests_touched` signals of the contract's §4 with exactly those ids; per-file `add`/`delete` counts come from one `--numstat --find-renames` read and file status (added/modified/deleted/renamed) from one `--name-status -M` read, both over the contract's `<base>...HEAD` range, so the measurement adds two read-only `git` spawns to the three `aidw.verification.tree_identity` already pays for the `tree` signal — five per assessment, and no more; `purity` is `true` only when no pre-existing line was modified or deleted (renames excluded, because a rename is not a deletion); `classes` is computed from the closed taxonomy's path table — each rule a repo-relative prefix or a glob over the repo-relative path — with a repo-extensible prefix table and every unmatched path tagging `source`, which is a fallback tag and not an eleventh class; a path matching several rules keeps every tag except `config`, which applies only when no other class matched; a change set that cannot be read makes the derived signals `None` rather than an exception or a zero. Five gates green.
  - Deliverable: `aidw/measure.py` (new), the taxonomy constants (`CLASSES` = the contract's ten classes, the path rules and the `source` fallback), the pure path classifier with an injectable repo-rules argument, and the tests below.
  - Tests: a new `tests/test_measure.py` — one case per path rule (the seven path-derived rules: `docs`, `test-only`, `infra-ci`, `db-migration`, `dependency`, `config`, `api-contract`; `additive`/`bugfix`/`refactor` are judge-only and carry no path rule), the fallback-to-`source` case, the multi-tag case named explicitly, purity across the four shapes (new file, pure insertion, modification, rename-only), `deleted_existing` excluding renames, `"source" not in CLASSES`, and a fixture repo built with `tests/conftest.py:GIT_IDENTITY`.
  - Notes: Match `aidw/verification.py`'s discipline — pure where it can be, one documented git read where it cannot, and never a silent default. Reuse `git.rev_parse` for the base check (the check `git.changed_paths` performs); do **not** make `git.changed_paths` the change set — it is deliberately `--no-renames` and untracked-blind, and this measurement needs rename detection. `docs/specs/merge-readiness.md` §4/§5.1 and §17 Z79 now carry the rule form, the multi-tag exception, the `source` fallback, the missing-signal shape and the `<base>...HEAD` range — implement them, do not re-decide them. Do not add a `git` spawn to a hot path without measuring: the suite is dominated by them.

- [ ] **MR1.2. Cyclomatic complexity delta with an explicit capability matrix** (docs/specs/04-workflows.md §8.7, docs/specs/07-quality.md §15, docs/specs/08-decisions.md §17)
  - Done when: `aidw/complexity.py` exposes `complexity_delta(change_set)` returning the per-language `complexity` signal of the contract's §4.1 with a `capability` of `precise`, `estimate` or `unsupported`; Python is analysed by `ast` — McCabe per function over `If`, `For`, `While`, handler arity on `Try`, the `with`-alias `if`, `IfExp`, `BoolOp` terms and `assert` — matched before/after by qualified dotted name within the file so a moved function is not reported as new, and a function whose complexity crosses `10` is named; TypeScript/JavaScript is an `estimate` computed as the decision-point delta over changed hunks only, and the emitted signal states that it is line-scoped rather than per-function; a file that fails to parse, an extension with no analyzer, and an empty change set each yield `unsupported`/no-signal rather than `0` or an exception; the analyzer table is derived from one module-level mapping so adding a language is one entry and one fixture. Five gates green.
  - Deliverable: `aidw/complexity.py` (new) and the tests below. No new dependency and no subprocess: the capability matrix in the contract's §4.1 is the whole of the decision.
  - Tests: a new `tests/test_complexity.py` — Python fixtures with known before/after complexity (including a new function, a removed function, a renamed function and an unparseable file), a TypeScript fixture proving the estimate counts decisions in added lines only, and a table test over the analyzer mapping so an unanalysed extension is visibly `unsupported`.
  - Notes: The estimate exists because the alternatives are worse for a toolkit installed from a tag: a tree-sitter dependency adds native wheels, and an `npx` subprocess makes `aidw doctor` environment-dependent. Do not "improve" the estimate into a parser — the contract labels it, and confidence already discounts it.

- [ ] **MR1.3. Cite the evidence: tree identity, gate outcomes and the review verdict** (docs/specs/04-workflows.md §8.7, docs/specs/05-run-state.md §9.2, docs/specs/08-decisions.md §17)
  - Done when: the `tree` signal is `aidw.verification`'s change-set identity for the assessed tree, and the `gates` signal is built only from recorded `GateOutcome`s carrying **that** tree — a matching-set with any non-`passed` status reports `all_passed: false` and the failing keys, and an empty match reports `count: 0` so the decision rule can treat "no evidence" as a veto rather than a pass; the `review` signal is the newest recorded review verdict for the PR (`verdict.parse_verdict` on the recorded review text) plus the priority counts read from the manifest `findings.py` already writes, and an unparseable or absent verdict is recorded as `None` rather than guessed; the whole citation is one pure function of `(RunState, AssessmentInputs)` so it can be tested without a run. Five gates green.
  - Deliverable: `aidw/measure.py` (the citation half), reusing `aidw.verification` and `aidw.findings` as-is, and the tests below.
  - Tests: `tests/test_measure.py` — a passed set, a mixed set (failing key named), an empty set (`count: 0`, never `all_passed: true`), an outcome from a different tree (excluded), an absent verdict (`None`), and a manifest with each priority count.
  - Notes: The tree identity is the citation key the whole contract hangs on. Do not add memoization or a cache "for speed": an assessment that survives the code it assessed is the failure mode the identity exists to prevent.

- [ ] **MR1.4. Build the digest: deterministic, byte-capped, with a fixed truncation order** (docs/specs/04-workflows.md §8.7, docs/specs/07-quality.md §15, docs/specs/08-decisions.md §17)
  - Done when: a pure `build_digest(signals, inputs, *, max_bytes)` returns the contract's §5.3 object: keys in the documented order, lists sorted by `path`, floats rounded to 3 places, no timestamps, no run ids and no absolute paths, so two builds of the same change are byte-identical and `digest_sha256` matches; `change`, `classes`, `complexity`, `gates`, `review` and `task` are never truncated; truncation happens in the fixed order (`files` by class then size, then `hunks` by size, then the PR body to a 500-byte floor); any truncation sets `capped: true`; the byte budget is enforced by measuring the encoded JSON, not by counting characters; and a `max_bytes` too small to hold the never-truncated fields is an `ERROR` rather than a silently over-budget request. Five gates green.
  - Deliverable: the digest builder (in `aidw/measure.py` or its own module if it grows past the workflow's phase budget), and the tests below.
  - Tests: `tests/test_measure.py` — a golden digest for one representative change set, a determinism property (two builds equal, key order stable), a truncation-order test (docs dropped before tests, tests before source), the never-truncated invariant, the `capped` flag, and the too-small-budget `ERROR`.
  - Notes: The default budget is `24000` bytes for a reason that must survive into the code as a comment: TypeSafe documents that a request over about 32 000 bytes of text runs in long-context mode, which it calls slower and less accurate. The fixed truncation order is what makes `capped` reproducible; an order chosen per run would make two assessments of one change incomparable.

## Epic MR2: The judge channel

Jev is a decision model, not a chat model: it takes typed questions about a `state` and returns
probabilities, with no prose and no reasoning. That is exactly what this decision needs and it
cannot ride `pi.execute`, so this epic adds the toolkit's second model channel — deliberately
small, injectable and cost-accounted.

- [ ] **MR2.1. A Decisions API client beside `pi.execute`** (docs/specs/04-workflows.md §8.7, docs/specs/06-configuration.md §12.1, docs/specs/08-decisions.md §17)
  - Done when: `aidw/judge.py` exposes a `Judge` that composes one `POST /api/alpha/decisions` request from `{provider, model, state, questions}` and parses the response's `answers`, `model` and `usage` (`cost`, `input_tokens`, `output_tokens`); the HTTP call goes through an injected transport callable, so every test drives the client with a fake and no test reaches the network; the API key is read from the environment variable the config names and never from config or a log line; `timeout_seconds` bounds the call; a `retries: 1` second attempt happens only for a transient failure (429, 502, 503, 504, timeouts), reusing the same classification `aidw/pi.py:is_transient` already encodes rather than a second list; the returned record carries the same shape as `PiResult`'s usage so a caller cannot tell the two channels apart by accident; and a `sdk`/`httpx` dependency is added only if the pyproject lock is re-synced in the same change. Five gates green.
  - Deliverable: `aidw/judge.py` (new: the request builder, the response parser, the transport protocol, the error taxonomy `JudgeUnavailable`/`JudgeRefused`/`JudgeUnparseable`), and the tests below.
  - Tests: a new `tests/test_judge.py` — request body built for one question of each primitive (golden JSON), success, 402, 429 then success (retry), timeout, killed connection, malformed `answers`, and a `refusal` answer, each asserting the raised error type rather than a message string.
  - Notes: This is the toolkit's first model call that is not a Pi subprocess, so it must not grow a second retry policy, a second timeout idiom or a second usage record. The `refusal` answer type is real in the API and is a *refusal to answer*, which maps to `needs_human`, not to a defect.

- [ ] **MR2.2. The question set and its essential subset** (docs/specs/04-workflows.md §8.7, docs/specs/08-decisions.md §17)
  - Done when: the nine questions of the contract's §5.2 exist as one frozen table whose entries carry `id`, `primitive`, `criteria` and `essential`, so the essential subset that drives confidence is derived from the table rather than typed twice; each `noul` declares both criteria in the safe direction and the inversion of `removes_behaviour`, `contract_change` and `human_review_needed` is applied in **one** place with a test that the inversion is not applied twice; `migration_destructive` is omitted from the request unless the measured classes contain `db-migration`, and its absence is what the decision rule's `migration_undeclared` veto detects; `change_class`'s criteria are exactly the closed taxonomy from MR1.1, asserted equal to it so the two cannot drift; `risk_tier`'s `score` criteria are the five ordered descriptions of the contract's §5.2. Five gates green.
  - Deliverable: the question table (in `aidw/judge.py`), and the tests below.
  - Tests: `tests/test_judge.py` — the table's essential set pinned literally, criteria keys match the primitives' required shapes, conditional omission on a docs-only change and inclusion on a migration change, the taxonomy equality assertion, and the single-inversion property.
  - Notes: Criteria text is one sentence per option and is the only prompt-like text in this phase — it lives in the module, not in a prompt file, because a prompt file is a thing a target repo can shadow and these criteria are an API contract.

- [ ] **MR2.3. Failure, refusal and cost handling** (docs/specs/04-workflows.md §8.7, docs/specs/08-decisions.md §17)
  - Done when: every judge failure mode maps to a recorded reason and never to an exception escaping the workflow: an unavailable provider (402, DNS, timeout after the retry) records `judge_unavailable`; a `refusal` answer or a missing/extra/out-of-range answer records `judge_unparseable`; a response whose `usage.cost` exceeds `max_cost_usd` records `judge_cost_exceeded` and is discarded rather than used; all three leave `outcome = needs_human` and the run at exit `0`; the recorded `signals.judged` block carries the model id, `cost_usd`, `input_tokens` and the verbatim answers, and is absent (not zeroed) when the call never succeeded; a cost above `0` with no price is reported the way `aidw/cost.py:is_unpriced` reports it, rather than as a free call. Five gates green.
  - Deliverable: the error mapping and the `signals.judged` record shape (in `aidw/judge.py`), and the tests below.
  - Tests: `tests/test_judge.py` — one case per reason code, the exit-0-and-recorded assertion, an over-budget call, and the unpriced-cost warning.
  - Notes: The failure direction is contract, not taste: a network problem is not a property of the change, so it must not produce `blocked` and must not fail the run. `judge_cost_exceeded` is a fourth reason code the contract lists under soft vetoes; keep the vocabulary closed.

## Epic MR3: The decision rule and its artifacts

The decision is the product: one pure function that no test can satisfy by accident and no model
output can bend. Everything upstream of it is evidence; everything downstream is presentation.

- [ ] **MR3.1. The pure decision function: vetoes, soft vetoes, confidence, outcome** (docs/specs/04-workflows.md §8.7, docs/specs/07-quality.md §15, docs/specs/08-decisions.md §17)
  - Done when: `aidw/assessment.py` exposes a pure, total `decide(measured, judged, policy) -> Assessment` implementing the contract's §6 exactly — the six vetoes, the eight soft vetoes, the `min`-of-essential-probabilities confidence with the four conflict factors multiplied and floored at `0.25`, the four-branch outcome precedence, and `reason_codes` carrying every fired veto or soft veto in a fixed order; no clock, no I/O, no environment, no randomness; a missing essential answer is `judge_unparseable` rather than a `0.5` fallback; `confidence` is rounded to 3 places and its factor breakdown is recorded so a surprising outcome is diagnosable from the artifact alone; the policy object carries the six documented defaults with exactly those values; and `Assessment` serialises to the contract's §9.1 shape with `outcome` from the closed three-token vocabulary. Five gates green.
  - Deliverable: `aidw/assessment.py` (new: `Assessment`, `Policy`, `decide`, the veto and reason-code constants), and the tests below.
  - Tests: a new `tests/test_assessment.py` — one case per veto and per soft veto (16 cases), a property sweep over generated `(measured, judged, policy)` triples asserting totality, determinism, `0 ≤ confidence ≤ 1`, and monotonicity (adding a veto never yields `ready`; raising an essential probability never lowers confidence), the four conflict-factor cells each lowering confidence, the `0.25` floor, and the outcome precedence table.
  - Notes: The `min` is the decision that will be questioned, so the module docstring must carry the reason: averaging lets three confident answers paper over one uncertain one, which is the failure the whole phase exists to prevent, and it is the same rule `partition_findings` applies to a single unresolved blocking finding. Do not "soften" the floor to make an example pass.

- [ ] **MR3.2. The artifact contract and the calibration corpus** (docs/specs/04-workflows.md §8.7, docs/specs/05-run-state.md §9.2, docs/specs/08-decisions.md §17)
  - Done when: `artifacts/assessment.json` is written with `schema: 1` and exactly the contract's §9.1 keys, including the copied `thresholds` and the verbatim judged answers, and is never rewritten after the run; the markdown assessment renders the outcome, the reason codes, a measured-signal table, a judged-answer table with probabilities and the narrative section that is empty until MR5; one line per assessment is appended to `<state root>/<repo-slug>/assessments.jsonl` under the existing state lock, machine-local and outside any working tree; the append is idempotent per `(run_id, digest_sha256)` so a re-run of the same assessment does not double-count it; and the artifact round-trips — loading it back yields the same `Assessment` the decision produced, asserted by a test rather than by inspection. Five gates green.
  - Deliverable: the artifact writer and the corpus appender (in `aidw/assessment.py` or the
    workflow's record phase), and the tests below. The three artifacts, named here because a
    planned output cannot be a citation: `artifacts/assessment.json` (`schema: 1`),
    `assessment.md` (the human-readable rendering) and `<state root>/<repo-slug>/assessments.jsonl`.
  - Tests: `tests/test_assessment.py` — golden `assessment.json`, the round-trip property, the `schema: 1` pin, the idempotent append, and a test that the corpus path resolves under the state root and not under a worktree.
  - Notes: The corpus exists so calibration does not require re-running anything, so its line must be self-sufficient: the thresholds travel with the outcome (`docs/specs/08-decisions.md` §17 Z39's point — a decision without its policy in the same file is not reviewable). Never commit it; run state is machine-local. The contract's §9.1 `signals.measured` example omits `tests_touched` and `capped`, both §4 signal ids; enumerate them when writing the artifact, because this task's Done-when requires exactly the §9.1 keys.

## Epic MR4: The workflow

The three pure pieces above become one run: a preflight, three Python phases, one stage, an
artifact and an exit code. This epic also pays the registration cost the toolkit charges for any
new workflow — registry, docs, config, doctor — which is why it is three tasks and not one.

- [ ] **MR4.1. The `assess` workflow and the `aidw assess` command** (docs/specs/04-workflows.md §8.7, docs/specs/05-run-state.md §10, docs/specs/08-decisions.md §17)
  - Done when: `aidw assess --pr <n>` runs preflight, `measure`, `judge`, `decide`, the explanation stage, then writes artifacts and prints the report; the preflight refuses at exit `2` naming the number for a missing PR, both branches for a PR not targeting the configured base, the branch and workspace root for an unlocated PR-head worktree, and the branch for a PR whose machine authorship cannot be established the way `I7` establishes a task id (newest `implement` run for the branch, else reverse `repo.branch_pattern`, else refuse); `--dry-run` prints the four planned steps, the digest size and `digest_sha256`, makes no HTTP call and writes no run record (W1.2's uniform no-run rule); `--json` prints the artifact verbatim and nothing else; `--no-explain` skips the stage with the outcome unchanged; exit `0` for all three outcomes and exit `1` only for a failed stage or an unwritable artifact; the run lock is keyed on `repo.root` and released on every exit path. Five gates green.
  - Deliverable: `aidw/workflows/assess.py` (new), `aidw/cli.py` (the command), `aidw/runner.py` if the Python-phase seam needs one, and the tests below.
  - Tests: a new `tests/test_assess_workflow.py` — `--dry-run` plan byte-for-byte, one case per preflight refusal, the three outcomes each at exit `0`, `--json` equals the artifact, `--no-explain` leaves `outcome` unchanged, and a faked judge proving no real model is invoked.
  - Notes: The three Python phases are not stages — that boundary is the contract's §8 and the precedent is `aidw prompt`'s branch setup and `aidw fix`'s post-push close. The stage is registered in MR4.2, so until that lands this task may plan a single Python-only workflow; do not invent a stage to make the registry non-empty.

- [ ] **MR4.2. Register the workflow: stage registry, reference table, README, `runs show`** (docs/specs/04-workflows.md §8.7, docs/specs/08-decisions.md §17)
  - Done when: `assess` is a sixth entry in `stage_registry.DEFAULTS` with the single stage `V1` and no gate, so `validate_stage_list`'s classification rules and the `--dry-run` plan render it like every other workflow; the planned section in `docs/specs/workflow-stages.md` moves into a real inventory section whose rows match the registry in order, and its `V1` row disappears from the planned table (the drift guard starts pinning the real one); every `.md` prompt the tables name is in `inventory.REQUIRED_PROMPTS`; the gates table gains the `assess` row with `none`; `aidw runs show` renders the assessment's outcome, confidence and reason codes for a run that has one and prints nothing new for a run that does not; the `README.md` operator section documents `aidw assess` with one worked example. Five gates green.
  - Deliverable: `aidw/stage_registry.py`, `docs/specs/workflow-stages.md`, `README.md`, `aidw/report.py`, and the tests below.
  - Tests: `tests/test_stage_registry.py` (the sixth workflow, the stage's classification, a declared-list refusal for `assess`), `tests/test_workflow_stages_doc.py` (the inventory table now matches — the existing parametrized case covers it once `assess` is in `DEFAULTS`), `tests/test_report.py` or the nearest `runs show` suite.
  - Notes: This is the task that flips the planned documentation into a pinned one, so it must land the registry and the doc table in the same PR — landing either alone breaks the drift guard. Cite `docs/specs/04-workflows.md §8.7` rather than the contract document when the two could disagree.

- [ ] **MR4.3. The `assess:` config block, schema version 3 and the doctor checks** (docs/specs/04-workflows.md §8.7, docs/specs/06-configuration.md §12.1, docs/specs/06-configuration.md §12.5, docs/specs/08-decisions.md §17)
  - Done when: a `schema_version: 3` config may declare `assess:` with the contract's §12 keys, each typed, defaulted and refused on an unknown key with one error on its dotted path; `SUPPORTED_SCHEMA_VERSION` is `3` and a file declaring `assess:` without `schema_version: 3` gets the same legibility refusal `chains:` got (Z36/Z38), while a v2 file without `assess:` loads byte-identically; `assess.classes` may add path prefixes to a class and may not remove, rename or introduce one, each violation one `ERROR` naming the class; `allowed_classes` entries are drawn from the closed taxonomy; a judge `model` the Decisions endpoint would reject is a preflight `ERROR` rather than a mid-run surprise; `aidw doctor` reports the resolved judge model, the byte budget, the confidence threshold and whether the API key is present — never its value — and warns when `explain` is enabled without a read-only agent config; `docs/specs/target-repo-config.md` documents the block with its drift test. Five gates green.
  - Deliverable: `aidw/target_config.py`, `aidw/doctor.py`, `docs/specs/target-repo-config.md`, `docs/specs/aidw-config.schema.json`, and the tests below.
  - Tests: `tests/test_target_config.py`, `tests/test_doctor.py`, `tests/test_target_repo_config_doc.py`, `tests/test_cli.py` (a v2 file declaring `assess:` is refused before any run record).
  - Notes: `aidw/target_config.py` must not import a workflow module or `aidw/judge.py`; the taxonomy constants must therefore live in a module the config layer may import, or be passed in. The version bump is for legibility, exactly as `chains:`'s was.

## Epic MR5: The explanation stage

The decision is deterministic; a human still reads a paragraph. This epic adds the second model
call, and the only way it can go wrong is by influencing the first.

- [ ] **MR5.1. The explanation agent and its prompt** (docs/specs/02-architecture.md §5.4, docs/specs/03-gates-and-prompts.md §7.1, docs/specs/04-workflows.md §8.7, docs/specs/08-decisions.md §17)
  - Done when: an agent config `merge-assessor` exists with a model distinct from the `implementer`'s and the `code-reviewer`'s (so `check_independence` and `agents validate --strict` stay green), a deny-by-default read-only tool list that passes `check_read_only`, a fresh session, and a cost ceiling; the explanation prompt file exists, is listed in `REQUIRED_PROMPTS`, and is re-classified in `docs/migration/prompt-classification.md` as a post-cutover addition (class (iv)) rather than back-dated into an earlier bucket; the prompt's own render is neutral — it names no product, no language and no gate command — and `aidw prompts check` sweeps it with the same sentinels as every other default; the stage receives the decided assessment as context, not as a positional argument, and is told it may not change the outcome or write anything. Five gates green.
  - Deliverable: the agent config under `agent-configs/`, the prompt under `prompts/`, `aidw/inventory.py`, `docs/migration/prompt-classification.md`, and the tests below.
  - Tests: `tests/test_agents.py` (the new agent loads, is read-only, is independent), `tests/test_inventory.py` or `tests/test_prompts.py` (the prompt is required and self-contained), `tests/test_prompt_classification.py` (the new file is class (iv) and not in the byte-frozen set), `tests/test_prompt_neutrality.py`.
  - Notes: The agent id and the prompt filename are named in prose here on purpose: both are created by this task, and a bare filename in this entry would be an unresolvable citation at authoring time. `merge-assessor` is a *new* agent, not `code-reviewer` reused, because its job is to describe a decision rather than to find defects, and reusing the reviewer would let its answer look like a second review.

- [ ] **MR5.2. Prove the explanation cannot change the decision** (docs/specs/04-workflows.md §8.7, docs/specs/07-quality.md §15, docs/specs/08-decisions.md §17)
  - Done when: `decide` completes and `state.assessment` is written **before** the explanation stage runs, asserted by a test that inspects the state file at the moment the stage is invoked; a hostile explanation (a fixture whose message says the change is safe and ought to be merged, and one whose message says it must be blocked) leaves `outcome`, `confidence`, `reason_codes` and `vetoes` byte-identical; the narrative lands only in the markdown assessment's narrative section and in the stage's own record, never in `assessment.json`; a failed or empty explanation stage leaves the assessment complete and the run at exit `1` naming the stage, with the artifacts already written; and `--no-explain` and a failed explanation produce byte-identical `assessment.json`. Five gates green.
  - Deliverable: the ordering in the workflow, the narrative section of the artifact writer, and the tests below.
  - Tests: `tests/test_assess_workflow.py` — the ordering assertion, the two hostile fixtures, the failed-stage case, and the `--no-explain` equivalence.
  - Notes: Two hostile fixtures, one per direction, because a single "merge it" fixture would pass against an implementation that simply ignores all narrative text for the wrong reason. This is the phase's cheapest invariant and its most important one.

## Epic MR6: The unattended path and calibration

The assessment is only worth building if it can eventually let a queue of task runs hand off
without a human, and it is only safe to enable once its thresholds have been measured. Both
halves are this epic, and the order matters: measure first, enable second.

- [ ] **MR6.1. Chain integration: the four output keys, the precondition and the doctor warning** (docs/specs/04-workflows.md §8.6, docs/specs/04-workflows.md §8.7, docs/specs/08-decisions.md §17)
  - Done when: an `assess` workflow step declares and resolves the four output keys `merge_ready` (bool), `confidence` (float), `risk_tier` (int) and `change_class` (string), and the chain contract's §5 records them as the first defined `workflow`-step outputs, so a consumer token like `assess.output.merge_ready` resolves rather than being refused as unknown-but-refused; an unmet `requires` on `merge_ready` stops the chain at exit `4` per the contract's §6, or ends it at exit `0` under `on_unmet: end`, and neither path merges anything; the documented reference chain — `implement` with `gates: {approve-implementation-pr: approve}` → `assess` → a `gate` step requiring `merge_ready` → a repo-owned merge `script` — loads, validates and runs in `--dry-run`; `approve: approve-implementation-pr` in a step is still refused without `allow_unattended_gates: true`, and `aidw doctor` warns about that flag naming the chain and the gate it licenses, unchanged by the assessment; no AIDT code path calls a merge API, force-pushes, or writes to the base branch. Five gates green.
  - Deliverable: `aidw/chain_registry.py` (the output-key resolution), `docs/specs/chain-contract.md` (§5 and the reference chain in §7), `aidw/doctor.py`, and the tests below.
  - Tests: `tests/test_chain_registry.py` (the four keys resolve, a misspelt key is still refused, the precondition's two `on_unmet` paths), `tests/test_doctor.py` (the unchanged warning), and a test asserting no merge/force-push call exists in the engine.
  - Notes: This task adds *evidence* to a decision a human already authorised in config; it must not add a second way to authorise one. If the reference chain cannot be expressed without a new step type, that is a contract change and belongs in its own PR with its own decision row, not here.

- [ ] **MR6.2. The advisory report over the recorded corpus** (docs/specs/04-workflows.md §8.7, docs/specs/05-run-state.md §11, docs/specs/08-decisions.md §17)
  - Done when: `aidw assess report [--since <date>] [--json]` reads `assessments.jsonl` for the repo and prints, per outcome and per threshold, the counts of assessments seen; it accepts a human-supplied outcome per PR (`merged`, `merged-and-reverted`, `human-rejected: <reason>`) and reports the 3×3 confusion matrix between `outcome` and actual, naming the four disagreement cells; `ready → merged-and-reverted` is highlighted as the cell that must be empty before a threshold is lowered, and `needs_human → merged` is labelled the threshold's cost; an assessment with no recorded actual is counted as `unreported` rather than assumed merged; `--json` emits the matrix for a pipeline; the command never writes a threshold and never edits the corpus. Five gates green.
  - Deliverable: `aidw/assessment.py` (or a small `aidw/assess_report.py`), `aidw/cli.py`, and the tests below.
  - Tests: `tests/test_assess_report.py` — a corpus fixture with one line per cell, the `unreported` bucket, `--since` filtering, `--json` shape, and a test asserting no threshold is ever written.
  - Notes: Reporting is read-only on purpose. The moment this command can write a threshold it becomes the self-tuning system the contract forbids (decision A7), and the re-tune must stay a reviewed config edit with its matrix attached.

- [ ] **MR6.3. Calibrate, then enable the unattended path** (docs/specs/03-gates-and-prompts.md §6, docs/specs/04-workflows.md §8.7, docs/specs/08-decisions.md §17)
  - Done when: the contract's §11 recalibration procedure has been executed against at least twenty reported assessments, with the resulting confusion matrix quoted in the PR that changes `min_confidence`, `max_risk_tier` or `allowed_classes`; the changed defaults (or the repo's own `assess.merge` block) are the only thing that moved — no code path changed; the reference chain from MR6.1 is enabled in the repo's own config with `allow_unattended_gates: true`, and `aidw doctor`'s warning names it, which is the accepted cost of the change; the operator documentation states what a `needs_human` outcome now does to a queue (the chain stops at exit `4`, the record stays resumable, the next task can start) and what a `blocked` outcome means for the run (a human fixes, then re-assesses); and `docs/specs/merge-readiness.md`'s §11 records the matrix that justified the change. Five gates green.
  - Deliverable: the config change (this repo's own or the product repo's), `docs/specs/merge-readiness.md` §11, `docs/specs/08-decisions.md` §17 (a new row for the calibration, since a threshold change is a decision), and the README's operator section.
  - Tests: no new test — this task changes configuration and documentation, and the assertion it makes is the doctor output and the chain `--dry-run`; say so in the PR rather than inventing a test that only restates the config.
  - Notes: This is the only task in the phase that can cause a bad merge, so it deliberately depends on the two before it and on evidence that does not exist yet. If the matrix shows no `ready` assessments at all, the honest outcome is to leave the path unenabled and record why — a phase that ends with "still advisory, here is the evidence" is a success, not a stall.
