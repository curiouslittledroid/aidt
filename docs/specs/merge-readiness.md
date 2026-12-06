# Merge readiness — the assessment contract

**Status.** **Planned. Nothing in this document is implemented.** It is the design of record
for the merge-readiness assessment (`aidw assess`), written before the code so the vocabulary,
the decision rule and the authority rules are settled once rather than negotiated per task.
Implementation is Phase 08, tracked in `docs/tasks/`. `docs/specs/04-workflows.md` §8.7 is the normative
summary and §17 **Z39** is the decision row that records this document; where this document
and `design.md` disagree, `design.md` wins and this document is the bug.

**Agreed (2026-12-03).** The contract was reviewed and accepted before any task was authored.
The choices it fixes are therefore decisions, not drafts: the three-outcome vocabulary and its
fail direction (§3), the measured/judged split (§4, §5), the digest budget and truncation order
(§5.3), the `min`-based confidence and its conflict factor (§6.3), the tree-identity citation
rule (§7), the standalone workflow and its single stage (§8), the corpus and the advisory-first
rollout (§11). A task that needs one changed amends this document in the same PR and records
the new decision in `docs/specs/08-decisions.md` §17 — it does not re-decide it locally, because every one of
them is load-bearing for another.

**What it is not.** Not a review. `aidw review` (§8.3) answers *is this change correct?* and
produces findings. An assessment answers *may this change merge without a human looking at
it?* and produces a decision record. Review findings are one of its inputs.

---

## 1. Scope

| In scope | Out of scope |
|---|---|
| One PR authored by an AIDT run, assessed after `review` has run | Human-authored PRs (their evidence inputs do not exist — decision A1) |
| A deterministic digest, measured signals, typed judgements, one aggregated outcome | A merge. AIDT never merges (`docs/specs/01-overview.md` §1.2); a repo-owned `script` step does |
| A record that a delivery pipeline or a chain reaches **before** it merges | Judging code quality, re-litigating review, or repairing findings |
| Calibration machinery (a recorded corpus and a documented re-tune) | Self-tuning thresholds at run time (decision A7) |

**Decision A1 — AIDT-authored only.** Half the inputs (`build-results.md`, the task prompt's
acceptance criteria, `artifacts/findings.json`, tree-keyed gate outcomes) exist only inside an
AIDT run. An assessment of a human PR would silently degrade to "diff shape + a guess", which
is exactly the shape that produces an unjustified `ready`. Machine authorship is established
the same way `fix`'s `I7` does it: the newest `implement` run recorded for the PR-head branch,
falling back to reversing `repo.branch_pattern`. When neither yields exactly one task, the
preflight **refuses at exit 2**, naming the branch — never "assess it anyway with less".

---

## 2. Vocabulary

These names are fixed. A later task that needs a different name amends this section in the
same PR rather than inventing a synonym.

| Term | Meaning | Owner |
|---|---|---|
| **assessment** | One evaluation of one PR's change set: signals in, one outcome out. | `aidw/assessment.py` |
| **signal** | One named fact or judgement about the change set: `id`, `kind` (`measured`/`judged`), `value`, and provenance. | measure / judge phase |
| **measure** | A signal computed deterministically in Python from git and recorded run state. | `V1`'s `measure` phase |
| **judge** | A typed judgement returned by a decision model. Probabilities only, never prose. | `V2`'s `judge` phase |
| **explain** | Free prose describing an already-decided assessment. Never an input to the decision. | stage `V1 explain-assessment` |
| **veto** | A measured condition that makes `ready` unreachable whatever the confidence. | decide phase |
| **confidence** | `[0, 1]`. The weakest essential judgement, discounted by measured/judged conflicts. Deterministic. | decide phase |
| **outcome** | Exactly one of `ready`, `needs_human`, `blocked`. | decide phase |
| **digest** | The deterministic, byte-capped projection of the change set that the judge sees. | measure phase |

Note on naming: the numbers above (`V1`, `V2`) are the *stage ids and Python-phase names of
the future `assess` workflow*; they are not stage ids of any registered workflow today. The
`explain` phase is the only Pi-invoked stage, so the planned stage inventory has exactly one
row (`docs/specs/workflow-stages.md` §"Planned workflows").

---

## 3. The three outcomes

| Outcome | Means | Who acts |
|---|---|---|
| `ready` | Every veto is clear, the evidence is complete, and the confidence clears the configured threshold. Unattended merge is *permitted*. | The chain / pipeline may merge |
| `needs_human` | Nothing is broken, but the evidence does not justify merging unattended: low confidence, an unclassified change, capped evidence, or an unavailable judge. | A human decides |
| `blocked` | Deterministic evidence says this must not merge unattended *and* something must be fixed first. | A human fixes, then re-assesses |

**Fail-closed direction (decision A2).** `blocked` is produced **only** by a veto — a
deterministic fact, never an opinion and never a low probability. Uncertainty is never
escalated into an accusation of defect: it lands in `needs_human`. Three rules follow and none
may be relaxed:

- absent evidence is never `ready` (the same rule `I7`'s green-evidence condition uses);
- a veto is never outvoted by confidence (a veto is not a weighted signal);
- a judge failure, refusal or unparseable answer is `needs_human` with a named reason — never
  `blocked`, because AIDT must not claim a defect it has not measured.

AIDT's exit code is `0` for all three: an assessment *completed*. The outcome is data for the
consumer to branch on, not a stop of AIDT's own work (contrast `review`, which also has no
gate). Exit codes are in §8.

---

## 4. Measured signals (the `measure` phase)

All of these are computed in Python with no model call. The git reads use the same discipline
as `aidw.verification`: three read-only `git` spawns for the tree identity (`rev-parse`, the
`--name-only` diff and `ls-files --others`), plus the two diff reads in the `change` row below —
five read-only `git` spawns per assessment, no network.

| Id | Value | Source | Why it earns its place |
|---|---|---|---|
| `tree` | `verification` tree identity of the change set (`sha256:…`), or `None` | `aidw.verification.tree_identity` | The citation key. §7. |
| `change` | `{added, modified, deleted, renamed, files}`, with per-file `additions`/`deletions` | `git diff --numstat --find-renames <base>...HEAD` + `--name-status -M` | The shape of everything else |
| `churn` | `additions`, `deletions`, `net`, `max_file_delta` | from `change` | Cheap size signal; feeds `max_files_for_ready` |
| `purity` | `true` iff no pre-existing line was modified or deleted (new files and pure insertions only) | from `change`, minus renames | The only *measured* claim about "additive", and the one the judge is checked against |
| `deleted_existing` | count of removed lines in files that existed at the base commit, renames excluded | from `change` | Deleting working code is the highest-risk axis a diff can show |
| `classes` | set of path-derived tags from the closed taxonomy (§5.1) | path rules | Makes "touches infra / migrations / deps" a fact, not a judgement |
| `tests_touched` | `{bool, additions, deletions}` for test-path files | `classes` | Feeds the conflict check against the judge's `test_adequacy` |
| `complexity` | per language: `{files_analyzed, capability, max_cc_after, new_functions_over(n), delta}` | `aidw/complexity.py` (new) | §4.1 |
| `gates` | for this exact `tree`: `{count, all_passed, failing: [key]}` from `state.gate_outcomes` | `aidw/verification` | Reuses evidence the run already paid for |
| `review` | `{verdict, findings_total, must_fix, should_fix, could_fix}` | `artifacts/findings.json` + `verdict.parse_verdict` | Review is the expensive judge; its verdict is cited, not re-derived |
| `capped` | `true` iff the digest had to be truncated to fit `max_state_bytes` | measure phase | A soft veto: a digest that does not fit is not evidence of a small change |

### 4.1 Complexity delta

Cyclomatic complexity is measurable, so it is measured — a model asked to estimate it would be
strictly worse than `ast`. Capability is explicit per language rather than assumed:

| Language | Files | Method | `capability` |
|---|---|---|---|
| Python | `*.py` | `ast`: McCabe per function (`1 +` `If/For/While/Try-handler/With-if/IfExp/BoolOp/assert`), matched before/after by qualified name within the file | `precise` |
| TypeScript / JavaScript | `*.ts`, `*.tsx`, `*.js`, `*.jsx` | decision-point delta over changed hunks: count `if|else if|for|while|do|case|catch|&&|\|\||\?\?|\?` added vs removed, line-scoped | `estimate` |
| anything else | — | not analysed | `unsupported` |

**Decision A3 — no new parser dependency.** The TypeScript path is an explicitly labelled
`estimate`, line-scoped rather than per-function, because the alternatives are worse: a
tree-sitter dependency adds native wheels to a toolkit installed from a tag, and a subprocess
to `npx`-anything makes `aidw doctor` environment-dependent. `estimate` lowers the confidence
ceiling (§6.3) rather than pretending to precision, and `unsupported` is recorded as
`unsupported` — never as zero. A repo that needs precise numbers for another language gets it
by adding an analyzer, not by a config flag that silently degrades.

**Decision A4 — the taxonomy is fixed; path rules are extensible.** The class vocabulary is
closed in the toolkit (a repo may not rename or remove a class — the `findings.PRIORITY_MAP`
precedent), but a repo may *add* path prefixes to a class, because only the repo knows where
its migrations live.

---

## 5. Judged signals (the `judge` phase)

One decision-model request. All questions are asked in a single `questions` map, so the whole
judgement costs one round trip and one input-token bill.

### 5.1 The taxonomy

Closed set, spelled once in code:

| Class | Path rules (toolkit defaults) |
|---|---|
| `additive` | *not path-derived* — from `purity` and the judge |
| `bugfix` | *not path-derived* — from the judge |
| `refactor` | *not path-derived* — from the judge |
| `docs` | `docs/`, `*.md`, `*.rst` |
| `test-only` | `tests/`, `test_*`, `*_test.py`, `*.test.*`, `*.spec.*`, `__tests__/` |
| `infra-ci` | `.github/`, `Dockerfile*`, `docker-compose*`, `terraform/`, `*.tf`, `k8s/`, `helm/`, `charts/` |
| `db-migration` | `migrations/`, `**/migrations/`, `*.sql`, `alembic/`, `prisma/schema.prisma` |
| `dependency` | lockfiles (`uv.lock`, `poetry.lock`, `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`), `pyproject.toml`, `package.json` |
| `config` | `*.yaml`, `*.yml`, `*.toml`, `*.ini`, `.env*` (not already `dependency`/`infra-ci`) |
| `api-contract` | `openapi*.y*ml`, `**/routes/**`, `**/api/**`, `*.proto` |

A path may carry more than one tag; rules are evaluated in table order and all matches are
kept — with one exception: `config` applies only when no other class matched, so a lockfile is
`dependency` (not also `config`) and a file under `.github/` is `infra-ci` (not also `config`).
Unmatched paths are `source`, which is a fallback tag and **not** a member of the closed class
set: `change_class` (§5.2) offers the ten classes above and nothing else, and
`assess.merge.allowed_classes` draws from those ten.

**Rule matching (decision Z79).** A rule is either a repo-relative *prefix* (`docs/`, `tests/`)
or a *glob* over the repo-relative path (`*.md`, `test_*`, `**/migrations/`, `openapi*.y*ml`);
the table above is the complete toolkit default set and is evaluated as written. A repo may
only **add prefix rules** through `assess.classes` (§12): a configured glob is an `ERROR`,
because a repo-declared path set is prefixes (`when_paths`, Z11/Z12) and a glob that silently
never matches is the failure Z12(a) records. A prefix matches by
`path == prefix or path.startswith(prefix + "/")`, the rule `verification._excluded` applies;
a glob is matched against the whole repo-relative path, with `*` confined to one path segment
and `**` crossing segments.

### 5.2 The questions

| Id | Primitive | Criteria | Essential? |
|---|---|---|---|
| `change_class` | `choice` | the ten classes above | no |
| `additive` | `noul` | `false`: "it modifies or removes pre-existing behaviour"; `true`: "it only adds new files or new code paths" | **yes** |
| `removes_behaviour` | `noul` | whether working, reachable behaviour is removed rather than moved | **yes** |
| `contract_change` | `noul` | whether a public interface, wire format, schema or CLI surface changes | **yes** |
| `migration_destructive` | `noul` | whether a database change loses or rewrites existing data (asked **only** when `classes` contains `db-migration`) | conditional |
| `test_adequacy` | `noul` | whether the change's tests plausibly exercise the behaviour it changes | **yes** |
| `reversible` | `noul` | whether a `git revert` would restore the previous behaviour without manual steps or data loss | no |
| `risk_tier` | `score` | `0` local/no behaviour change · `1` contained source change · `2` shared/foundational code · `3` data or schema semantics · `4` auth, payments, secrets or destructive data | no |
| `human_review_needed` | `noul` | whether a reviewer should look before this merges unattended | **yes** |

**Essential** questions are the ones that decide whether *unattended* merging is defensible;
they determine `confidence` (§6). Conditional questions are omitted from the request when
their precondition holds — sending `migration_destructive` for a docs-only PR buys a
meaningless probability that would then have to be explained away.

**Decision A5 — questions, not prose.** Jev returns typed answers and probabilities and
explicitly returns no reasoning. A prose answer would have to be parsed, and a parse is a
failure mode (`findings.py`'s strictness exists because of exactly that). Typed answers need
no parser: a `noul` is a float in `[0, 1]`, a `choice` is one of a closed set, a `score` is a
position on a declared scale.

### 5.3 The digest

The `state` sent to the judge is a **deterministic JSON object**, not a rendered prompt:

```json
{
  "schema": 1,
  "pr": {"number": 412, "title": "…", "body_excerpt": "…"},
  "change": {"files": 14, "additions": 320, "deletions": 88, "purity": false, …},
  "classes": ["source", "db-migration"],
  "complexity": {"python": {"capability": "precise", "max_cc_after": 11, "delta": 2}, "typescript": {...}},
  "gates": {"all_passed": true, "count": 3, "failing": []},
  "review": {"verdict": "Approve", "must_fix": 0, "should_fix": 1, "could_fix": 2},
  "files": [{"path": "src/api/orders.ts", "status": "M", "additions": 40, "deletions": 6, "class": "source"}],
  "hunks": {"src/api/orders.ts": "@@ -10,7 +10,31 @@ …"},
  "task": {"prompt_excerpt": "acceptance criteria …"}
}
```

Rules, in order of precedence:

1. **Byte budget.** Target ≤ `assess.judge.max_state_bytes` (default `24000`). TypeSafe's
   documentation says a request over ~32 000 bytes of text runs in long-context mode, which it
   calls slower and less accurate; the default keeps a third of that as headroom.
2. **Never truncated:** `change`, `classes`, `complexity`, `gates`, `review`, `task`. These are
   the cheap, high-signal fields and they fit.
3. **Truncation order:** `files` first (lowest-signal first: `docs`, then `test-only`, then
   largest first within a class), then `hunks` (largest first), then `body_excerpt` (to a
   floor of 500 bytes). The order is fixed so the digest is reproducible.
4. **Determinism:** keys in the order above, lists sorted by `path`, every float rounded to 3
   decimal places, no timestamps, no run ids, no absolute paths. `digest_sha256` is recorded
   so two assessments of the same change can be compared byte-wise.
5. **`capped`.** If anything above the floor was dropped, `capped: true` is set and is a soft
   veto (§6.2): the assessment cannot be `ready`.
6. **Capability before size.** A file count above `assess.merge.max_files_for_ready`
   (default `40`) is a soft veto regardless of budget: a 200-file change is not a
   confidence problem, it is a change no unattended merge should cover.

**Decision A6 — the judge never sees the raw diff.** The digest is built from measured facts
plus capped hunks because (a) the 32 KB line is a real accuracy cliff, (b) a full diff makes
the request cost proportional to the change rather than to the decision, and (c) measured
facts are reproducible while "which 40 KB of diff we happened to include" is not.

---

## 6. The decision rule (the `decide` phase)

Deterministic Python over `(measured, judged, policy)`. Pure, total, no I/O, no clock —
the same shape as `verification.withhold_paths_reason` and `verdict.parse_verdict`.

### 6.1 Vetoes

A veto is a **measured** fact. Precedence: any veto makes the outcome `blocked`.

| Veto | Fires when | Reason code |
|---|---|---|
| `tree_unknown` | `measured.tree` is `None` (base unresolvable, change set unhashable) | `tree_unknown` |
| `tree_mismatch` | the PR head's tree is not the tree the recorded gates ran against | `tree_mismatch` |
| `gate_red` | any recorded `GateOutcome` for this tree is not `passed`, or none exists | `gate_red: <keys>` |
| `review_not_approve` | the newest recorded review verdict is not `Approve` | `review_not_approve` |
| `destructive_untested` | `deleted_existing > assess.merge.max_deleted_lines` (default 50) **and** `tests_touched.additions == 0` | `destructive_untested` |
| `migration_undeclared` | `classes` contains `db-migration` and the judge returned no `migration_destructive` answer | `migration_undeclared` |

`gate_red` deserves its rationale written down: "no recorded gate outcome for this tree" is a
veto, not a missing signal, because the caller is about to merge unattended and the only
evidence that would justify it is absent. That is `I7`'s "no evidence is never green" rule
applied to a higher-stakes decision.

### 6.2 Soft vetoes

A soft veto is not `blocked` — it is `needs_human`, because nothing has been measured to be
*wrong*:

| Soft veto | Fires when | Reason code |
|---|---|---|
| `evidence_capped` | `measured.capped` | `evidence_capped` |
| `too_large` | `change.files > max_files_for_ready` | `too_large` |
| `judge_unavailable` | the judge call failed, was refused, timed out, or exceeded `max_cost_usd` | `judge_unavailable` |
| `judge_unparseable` | an answer is missing, out of range, or not of the declared type | `judge_unparseable` |
| `class_not_allowed` | the judged dominant class is not in `merge.allowed_classes` | `class_not_allowed: <class>` |
| `risk_tier_exceeded` | `judged.risk_tier > merge.max_risk_tier` | `risk_tier_exceeded` |
| `low_confidence` | `confidence < merge.min_confidence` | `low_confidence` |
| `docs_only_uncovered` | `classes == {docs}` **and** the review verdict is absent (a docs-only change still needs a verdict before it merges unattended) | `uncovered_change` |

### 6.3 Confidence

```
confidence = min(essential_probabilities) * conflict_factor
```

- **Essential probabilities** are the `noul` answers in §5.2's "Essential?" column, each
  oriented so that **1.0 is the safe direction** (`additive`, `test_adequacy` are used as
  returned; `removes_behaviour`, `contract_change`, `human_review_needed` are inverted). A
  missing essential answer makes the assessment `judge_unparseable` — it does not fall back to
  `0.5`.
- **`min`, not a product or a mean (decision A8).** The weakest essential judgement is the one
  that decides whether an unattended merge is defensible; averaging lets three confident
  answers paper over one uncertain one, which is the failure this whole document exists to
  prevent. It is the same rule `partition_findings` applies to a single blocking finding:
  one unresolved item is unresolved.
- **`conflict_factor`** is 1.0 when the measured facts agree with the judge's four checkable
  claims and is reduced when they do not:

  | Conflict | Measured says | Judged says | Factor |
  |---|---|---|---|
  | `purity` | `true` | `additive = false` | ×0.5 |
  | `deleted_existing` | `> 0` | `removes_behaviour = false` | ×0.5 |
  | `tests_touched.additions` | `0` | `test_adequacy > 0.8` | ×0.5 |
  | `classes` | `⊆ {docs}` | `contract_change > 0.5` | ×0.5 |

  Factors multiply and are floored at `0.25`. The rationale: disagreement between what git can
  prove and what the model asserts means *at least one of them is wrong*, and the assessment
  must not spend that uncertainty on a merge.

`confidence` is rounded to 3 decimals and recorded with the factor breakdown, so a surprising
`needs_human` is diagnosable without re-running anything.

### 6.4 Outcome

```python
if any(veto):                      outcome = "blocked"
elif any(soft_veto):               outcome = "needs_human"
elif confidence >= min_confidence: outcome = "ready"
else:                              outcome = "needs_human"
```

**Defaults (advisory phase, decision A9):** `min_confidence = 0.90`, `max_risk_tier = 1`,
`max_deleted_lines = 50`, `max_files_for_ready = 40`,
`allowed_classes = [additive, bugfix, refactor, docs, test-only]`. `infra-ci`,
`db-migration`, `dependency`, `config` and `api-contract` are deliberately **not** allowed by
default: each is a change class whose blast radius is not visible in a diff.

Monotonicity is a testable property and is asserted: adding a veto never moves an outcome
toward `ready`; raising any essential probability never lowers `confidence`; the function is
total over any `(measured, judged, policy)` triple and never raises.

---

## 7. Evidence citation: the tree identity

An assessment is keyed to the same content hash `aidw.verification` already computes for gate
outcomes, and it **cites** rather than re-derives:

- `assessment.tree` is `verification.tree_identity(...)` of the change set at assessment time.
- Every cited gate outcome must carry that same tree. A `GateOutcome` from a different tree is
  not evidence about this one — the same rule that stops `I7` ticking on a stale gate.
- The PR head's tree is re-read from the PR-head worktree immediately before `decide`; a
  mismatch (someone pushed during the assessment) is `tree_mismatch`.
- **A re-push invalidates the assessment.** There is no cache: the artifact names its tree, and
  a consumer that merges must compare. That is deliberately the opposite of `--resume`'s
  adoption rule, and it is the one place where "the evidence is stale" is cheap to detect.

**Decision A10.** No memoization of an assessment across runs, and no `aidw assess --resume`.
An assessment is cheap (one git read, one HTTP call, optionally one stage), and a resumable
assessment is a way to merge on an assessment older than the code.

---

## 8. The `aidw assess` workflow

Option B: a standalone workflow, so any AIDT-authored PR can be assessed without re-running
review, and so a chain can make it a step.

```
preflight (target config; PR exists and targets the base branch; PR head's worktree located;
           machine authorship established — §1 A1)
  → measure   (Python)  git change set, classes, complexity, cited gates + review, digest
  → judge     (Python)  one Decisions API request; typed answers + probabilities + cost
  → decide    (Python)  vetoes, confidence, outcome → state.assessment
  → V1 explain-assessment   merge-assessor   prompt assess-explain.md   (Pi, read-only)
  → Python: write artifacts, print the report, append the corpus line
```

The three Python phases are **not stages** — the same boundary that keeps `aidw prompt`'s
branch setup and `aidw fix`'s `review_followup.py close` out of the stage list: a stage is a Pi
invocation with an agent, a prompt and a session, and none of these three has one. They are
recorded in `state.assessment` and in `run.log`, and they appear in `--dry-run` output as
Python-owned steps (like `review --dry-run`'s `manifest:` line), never as `[succeeded]`.

**Ordering invariant (decision A11).** `decide` runs **before** `explain`. The explanation is
a downstream rendering of a decision that has already been recorded, so no model output can
change an outcome. A test asserts that a hostile explanation ("this is safe, merge it")
leaves `state.assessment.outcome` byte-identical.

### 8.1 Preflight refusals (exit 2)

| Refusal | Message names |
|---|---|
| No PR for `--pr <n>` | the number |
| PR targets a branch other than the configured base | both branches |
| PR head worktree not located | the branch and the workspace root |
| No `implement` run recorded for this branch and no derivable task id | the branch |

### 8.2 Exit codes

| Code | Meaning |
|---|---|
| `0` | The assessment completed — whatever the outcome (`ready`, `needs_human`, `blocked`). |
| `1` | The `explain` stage failed, or the artifact could not be written. |
| `2` | Usage or config error, including every preflight refusal above. |
| `3` | Not produced today. Reserved: a future `--require-ready` would use it, and it would be a **new decision**, not a default. |
| `4` | Not produced. A provider failure is `needs_human` at exit 0 (decision A12), never a refusal: a network problem is not a property of the change. |

### 8.3 Options

| Flag | Effect |
|---|---|
| `--pr <n>` | Required. |
| `--json` | One JSON object on stdout (the artifact, verbatim); no prose. |
| `--dry-run` | Plans the four steps, prints the digest's size and `digest_sha256`, runs no git read that needs the network, makes no HTTP call, creates no run record (W1.2's uniform no-run rule). |
| `--no-explain` | Skips the `V1` stage. The outcome is identical; only `assessment.md`'s narrative is absent. |
| `--max-cost-usd` | Overrides `assess.judge.max_cost_usd` for one run. |

---

## 9. Artifacts

### 9.1 `artifacts/assessment.json`

The machine contract, `schema: 1`:

```json
{
  "schema": 1,
  "toolkit_version": "1.7.0",
  "pr": 412,
  "branch": "08-MR1.1",
  "tree": "sha256:…",
  "digest_sha256": "…",
  "outcome": "needs_human",
  "reason_codes": ["low_confidence"],
  "confidence": 0.62,
  "risk_tier": 2,
  "change_class": "bugfix",
  "classes": ["source", "test-only"],
  "vetoes": [],
  "soft_vetoes": ["low_confidence"],
  "signals": {
    "measured": {"change": {}, "churn": {}, "purity": false, "deleted_existing": 12,
                 "complexity": {}, "gates": {}, "review": {}},
    "judged": {"answers": {}, "model": "typesafe/jev-1.14", "cost_usd": 0.000041,
               "input_tokens": 5210, "confidence_factor": 1.0}
  },
  "thresholds": {"min_confidence": 0.9, "max_risk_tier": 1, "max_files_for_ready": 40},
  "assessed_at": "2026-12-01T10:11:12Z"
}
```

Rules: `signals.judged.answers` carries the model's typed answers verbatim (a `noul` float, a
`choice` string, a `score` position) so a re-tune can be computed offline; `thresholds` are
copied into the artifact because a decision without its policy in the same file is not
reviewable; `outcome` is a closed vocabulary of three; the file is never edited after it is
written.

### 9.2 `artifacts/assessment.md`

The human rendering: the outcome, the reason codes, a table of measured signals, a table of
judged answers with probabilities, and then `V1`'s narrative. Deterministic apart from the
narrative, so a re-assessment of an unchanged tree differs only there and only because a model
wrote it.

### 9.3 The corpus: `assessments.jsonl`

`<state root>/<repo-slug>/assessments.jsonl` — one line per assessment, appended under the
state lock, machine-local and never committed. It exists so calibration does not require
re-running anything (§11), and it carries the merge outcome the caller later reports.

---

## 10. The auto-approval path

**AIDT still never merges (decision A13).** What the assessment enables is a *chain* that can
reach a merge step unattended, which is the queueing behaviour the phase exists for. The whole
path is existing machinery plus one operand:

```yaml
# <aidw_dir>/config.yaml — spellings are the chain contract's (§3, §5, §6, §7.2)
chains:
  task-queue:
    steps:
      - id: implement
        workflow: implement
        gates: {approve-implementation-pr: approve}
      - id: assess
        workflow: assess
        args: {pr: pr_number}          # a built-in token (§5.4), atomic, not a literal
      - id: merge-check              # the chain's own checkpoint name (§7.1)
        gate: merge-check
        requires: [{token: "assess.output.merge_ready", on_unmet: fail}]
      - id: merge
        script:
          run: [scripts/merge-pr.sh]  # runs in the PR-head worktree; reads the branch there
          cwd: pr_worktree
          env: {MERGE_MODE: squash}   # literal strings only; an env value is never a token
```

Three consequences, each fixed here:

- **`assess` declares four output keys**: `merge_ready` (bool — `outcome == "ready"`),
  `confidence` (float), `risk_tier` (int), `change_class` (string). `docs/specs/chain-contract.md`
  §5.3 leaves `workflow` step output keys explicitly open until the engine defines them; this
  section defines the first four and §5.3 is amended when MR6.1 lands.
- **What the contract does not yet fix, and this example therefore avoids.** Two gaps are real
  and MR6.1 must settle them rather than have them guessed: (1) `workflow`-step output keys
  (§5.3), which is what `assess.output.merge_ready` depends on; (2) whether a token may appear
  as an element of a `script` step's `run:` argv — §5.1 names a workflow argument, a declared
  input and a precondition as destinations, and argv is not among them — which is why the
  reference merge step takes no token at all and reads the branch from its `pr_worktree` cwd.
  A token written into a literal (`"${step}.output.key"`) is refused at load (§5.2's atomic
  rule), so the alternative shapes are not available either.
- **No new gate authority.** `gates: {approve-implementation-pr: approve}` is already refused
  unless the config sets `allow_unattended_gates: true` (§17 Z34), and `aidw doctor` already
  warns on it. The assessment adds *evidence* to that decision; it never becomes a second
  lever. An assessment can therefore never by itself approve a gate — it can only satisfy a
  precondition a human already authorised in config.
- **The merge is a repo-owned `script` step**, outside this toolkit. It is not memoized, it is
  not resumable-safe across a re-push (the precondition re-evaluates, §10 of the contract), and
  a rejected merge stops the chain at the script's exit code.

**Queue semantics.** "Once a PR is auto-merged the next task begins" is the chain's
`on_unmet`/exit behaviour plus the task queue the operator runs — not something the assessment
does. A `needs_human` outcome fails the `gate-merge` precondition at exit 4, which leaves the
chain record intact and the next chain run free to start from a *new* task.

---

## 11. Calibration and rollout

**Decision A9 — advisory first, and the advisory phase is not a soft launch.** v1 ships with
the outcome recorded, printed and appended to the corpus, and with **no** chain in the toolkit
referencing it. Thresholds are guesses until they are measured against merges, and a threshold
that is wrong in the `ready` direction is only discovered by a bad merge.

The documented recalibration procedure:

1. Collect `assessments.jsonl` lines joined to the outcome each PR actually had
   (`merged`, `merged-and-reverted`, `human-rejected: <reason>`), reported by the caller —
   not inferred.
2. Report a confusion matrix over `(outcome, actual)` per threshold, with the four
   disagreement cells named. `ready → merged-and-reverted` is the only cell that **must** be
   empty before the threshold is lowered; `needs_human → merged` is the cost of the threshold.
3. Re-tune `min_confidence` / `max_risk_tier` / `allowed_classes` from that matrix, in a PR
   that states the matrix it was derived from.
4. Only then enable a chain that merges unattended, and only with
   `allow_unattended_gates: true` written into that repo's config.

**Decision A7 — no self-tuning.** Nothing writes a threshold from an observed outcome at run
time. A threshold change is a reviewed config edit with its evidence attached, because the
alternative is a system that quietly widens its own authority after a lucky week.

---

## 12. Config surface (planned)

Every key below is **refused today** (unknown keys are errors at every object level). Adding
them is MR4.3's task, and per §17 Z36/Z38 it requires `schema_version: 3` with the same
legibility gate `chains:` got.

```yaml
assess:
  judge:
    provider: openrouter
    model: typesafe/jev-1.14
    api_key_env: OPENROUTER_API_KEY
    timeout_seconds: 60
    max_cost_usd: 0.05
    max_state_bytes: 24000
    retries: 1
  merge:
    min_confidence: 0.90
    max_risk_tier: 1
    max_files_for_ready: 40
    max_deleted_lines: 50
    allowed_classes: [additive, bugfix, refactor, docs, test-only]
  explain:
    enabled: true
  classes:
    db-migration: ["db/migrations/"]     # additive path prefixes only
```

Rules:

- `assess.classes` may **add** prefixes to a class and may not remove a default, rename a
  class, or introduce a class (decision A4).
- `api_key_env` names an environment variable; the key itself is never read from config
  (`docs/specs/06-configuration.md` §12.4). No key present is `judge_unavailable`, not a refusal — a repo may run
  measurably-only.
- A `model` the Decisions endpoint rejects is a config `ERROR` surfaced by the preflight, not a
  mid-run surprise; `aidw doctor` reports the resolved judge model, the byte budget and whether
  the key is present (never its value).

---

## 13. Non-goals

- **Merging.** §1.2. Ever.
- **A fourth meaning of "gate".** This is an assessment whose outcome is data. It is not a
  workflow gate, not a `gate` chain step, and not a verification gate.
- **Re-judging review findings.** Review's verdict and finding counts are cited as measured
  facts. An assessment that disagreed with a `must-fix` finding would be a second reviewer with
  less information.
- **Assessing human PRs.** §1 A1.
- **Self-tuning thresholds.** §11 A7.
- **A plugin surface for analysers.** A new language is a new analyzer module, not a config
  key (decision A3's rationale).

---

## 14. Testing strategy

The house rule from `docs/specs/07-quality.md` §15 applies unchanged: **no test invokes a real model.**

| Area | How it is proven |
|---|---|
| Measurement | Pure functions over recorded `git diff` output; fixture repos built with `tests/conftest.py:GIT_IDENTITY`; no network |
| Complexity | Fixture `.py`/`.ts` sources with known before/after complexity, including a file that fails to parse (`unsupported`, never a raise) |
| Digest | Golden JSON for one representative change set; a property test that truncation is deterministic and never drops a never-truncated field |
| Judge | A `Transport` protocol faked per test: success, 402, 429, timeout, malformed answer, `refusal` answer. The real client is exercised only by an explicitly-marked, skipped-by-default live test |
| Decision | Pure property tests: totality, determinism, monotonicity of vetoes, `confidence ∈ [0,1]`, and the four conflict-factor cells each lowering confidence |
| Workflow | `--dry-run` plan byte-for-byte; exit codes 0/1/2; the preflight refusals; the ordering invariant (a hostile explanation cannot change the outcome) |
| Docs | `docs/specs/workflow-stages.md`'s planned table and this document's headings, pinned by the doc-drift tests once MR4.2 registers the workflow |

---

## 15. Questions this document answers, and where

| Question the phase started from | Answer |
|---|---|
| Who consumes the outcome? | Both: `assessment.json` for a pipeline, `assessment.md` for a human (§9). |
| Binary or a set of signals? | A set of signals **with** an aggregated confidence; the outcome is one of three (§3, §6). |
| AIDT-authored only? | Yes (§1 A1). |
| Fail direction on thin evidence? | `needs_human`, never `ready`; `blocked` only from a measured veto (§3 A2). |
| A path to auto-approval? | A chain precondition on `assess.output.merge_ready`, behind the existing `allow_unattended_gates` lever; AIDT still never merges (§10 A13). |
| Deterministic or model-judged? | Split: measurable facts are measured (§4), intent and risk are judged (§5). |
| Jev specifically? | Yes, for the judged half only, one typed request, probabilities not prose (§5 A5). |
| Where does the confidence come from? | `min` of the essential probabilities × a measured/judged conflict factor (§6.3 A8). |
| Was the contract accepted as written? | Yes, on 2026-12-03, before task authoring — the seven choices the design left open are settled decisions (status paragraph above). |
| Does it need prose? | Yes, and it is a *second* model call, downstream of the decision (§8 A11). |
| Second model channel? | Yes: a direct Decisions API client beside `pi.execute`, with its own cost recording (§5.3, §12). |
| Placement? | Option B — a standalone `aidw assess` workflow, chain-step ready (§8). |
| Rollout? | Advisory only, with a recorded corpus and a documented re-tune (§11 A9). |
