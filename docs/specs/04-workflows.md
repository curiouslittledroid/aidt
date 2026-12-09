## 8. Workflow specifications

Notation: `→` runs a stage, `◇` is a gate, `⟳` is a bounded loop, `∥` is a parallel pair (v1 runs
these serially by default; the design allows `--parallel`).

Every workflow's stage list is the **registry default** overlaid by the target's
`workflows.<name>` config (§12.2): a repo may override a stage's agent/model/thinking/timeout,
disable a repo-optional stage, and add stages; it may not reorder or remove a core stage.

### 8.1 `aidw prompt <phase> <epic> <task>`

```
preflight (control worktree on the base branch, clean tree; refuse on an unticked
           predecessor in the same phase file; refuse on a cited spec section that is
           missing, unlocatable or empty; when `require_preflight` is true, read and act on
           the entry's committed preflight-report.md; fetch and refuse when the base branch
           is behind origin)
  → create the task worktree for the derived branch (Python-owned branch setup)
  → P1 task-prompt        (agent task-author)      writes <implementation_results_dir>/<branch>/<branch>-prompt.md
  → P2 task-review-1..N   (agent task-reviewer)    read-only verdict
  ⟳  if Request changes: P2a task-prompt-fixes (agent task-fixer; one stage per finding)
                          then task-review-reconcile-N (agent task-fixer; one per batch)
                          then P2 again — fixes run only for the first max_revisions-1
                          rounds; the max_revisions-th review is review-only
                          (default 3, `--max-revisions`; a residual Request changes exits 3)
  ◇  approve-task-prompt        (optional; off unless --require-approval)
  → commit the reviewed prompt in the task worktree
```

- Branch setup is a Python stage, never an agent's `git checkout -b`: the branch and worktree
  name come from `repo.branch_pattern`, the worktree is located at the workspace root and created
  only when none exists, and every later stage of the run is re-resolved into it (EXTRACTION.md
  §§3.2, 3.4). A malformed pattern is a usage error (exit 2); a git refusal is a preflight
  refusal (exit 4); both happen before any stage or run state.
- A located worktree is **reused**, not re-created (`git.add_worktree` returns `None` for an
  already-checked-out branch, so calling it unconditionally refused every re-run): a resume
  continues in the failed run's own tree, whose partial prompt edits are the state it continues
  from, while a fresh re-run reuses the tree only when it is clean. A dirty reused tree, or a
  leftover branch with no worktree, is a preflight refusal (exit 4) that prints the same two
  copy-pasteable commands — `aidw worktree remove <branch> --force` and
  `git -C <base-worktree> branch -D <branch>` — because docs/specs/06-configuration.md §13 makes the discard an explicit
  operator action, never something AIDT performs. Both sit at branch setup: after the L1.1/L1.2
  preflights, before the run lock, the run record and any stage.
- The preflight fetches `origin` and refuses (exit 4) when the local base branch is behind or
  diverged from `origin/<base>`; `--no-fetch` skips the fetch and the comparison.
- Before that fetch, the preflight refuses (exit 4) when an earlier task in the target's own
  roadmap phase file (the configured `paths.roadmap_dir`) is still unticked, naming every
  incomplete predecessor in roadmap order. `--allow-incomplete-prereqs` proceeds with a warning
  instead. `--dry-run` reports the incomplete predecessors and never refuses.
- Before `P1`, and before the fetch, the preflight refuses (exit 3) when a spec section the
  entry cites is missing, cannot be located uniquely, or is empty: it enumerates both citation
  channels (roadmap-format.md §8) through the same enumerator the `P2` evidence bundle uses, so
  the bundle and the preflight cannot disagree about what is cited; it compares a cited section
  number to a heading number canonically (dotted-integer tuples with leading zeros ignored, so
  `Design 09` matches `## 9`, never an exact string), and treats a section as non-empty only
  when at least one non-blank, non-heading line follows its heading before the next heading of
  equal-or-higher level — a bare `<NAME>.md` ref asks only that the file locate uniquely.
  A document citation has **two forms** (G1.4, roadmap-format.md §8.2): a backticked code span
  whose text contains a `/` and ends in `.md` names exactly that repo-relative path, one
  non-overlapping token whose closing backtick both ends it and starts the section window — so
  the span never also yields its last space-delimited segment or an inner `Design N` token, and
  a `§N` after it is checked inside that file — while a token with no `/` keeps the
  unique-basename search. That search now enumerates what git keeps (tracked plus
  untracked-but-not-ignored, in one spawn per preflight rather than one per token) instead of
  walking the disk, so a gitignored build cache holding a second copy of a cited filename
  cannot turn a correct citation into an ambiguity, while `.git`, `.venv` and `node_modules`
  stay pruned by filtering that list, so even a tracked file under one of them stays pruned; a
  document that is both untracked and ignored is unlocatable, which is the correct reading of
  "a citation names something the repo has". A path token that is absolute, carries a `..`
  component (which can escape the target root, so it is refused rather than normalised) or
  names no file is a gap naming the path, never a fallback to a basename search. The two
  unlocatable causes are reported **distinctly**, because their repairs differ: absent names
  the token and the root searched, ambiguous names the token and every candidate path it
  matched, sorted and repo-relative — and the `P2` bundle renders the same two strings from
  the same enumerator, so bundle and preflight cannot disagree.
  With the optional `paths.specs_dir` declared (G1.3), `Design N` names a *document*: it
  resolves to the one file sitting directly in that directory whose filename carries the
  `Design <number> - ` prefix (a flat scan, no recursion), with the numbers compared
  canonically as dotted integers (`Design 04` ≡ `Design 4 - …`; `Design 20` never matches
  `Design 20.1 - …`), and zero or several candidates is a gap naming the resolved directory
  and the reason — never a fallback to a root `design.md`. Each `§M` token in the citation's
  own window (the text after its token up to the next citation token of either channel) is
  one `(document, section)` pair, enumerated and checked once, and a bare citation asks
  only that the resolved document exist and be non-empty. A trailing capital letter
  (`§5.3A`) is a sub-part label checked against its parent `5.3` only, never reported as a
  lettered-form gap: it is a deeper numbered heading in one spec and a plain list label in
  another, so no deterministic rule spans both. With `specs_dir` unset the channel keeps its
  original meaning byte-identically — a root `design.md` and the citation's own number.
  Every gap is named on stderr with its citation and reason; when the cause is that no
  `paths.specs_dir` is declared and no root `design.md` exists, the refusal appends a
  **remedy line** naming `paths.specs_dir` as the fix, and only for that cause; before `P1`,
  before any run directory, branch, worktree or prompt file exists and before the network
  fetch, because the check is
  local, in-memory and spends no Pi invocation. `--dry-run` reports the gaps as a note beside
  the incomplete-predecessor note and never refuses, then plans normally. Prerequisites-ticked
  is the existing L1.2 gate above, and the check is deliberately non-semantic: the author's own
  feasibility step stays the semantic backstop for a cited section that *contradicts* the
  roadmap, a prerequisite whose work is not merged, or an acceptance condition that needs an
  invented contract.
- The ladder's **last rung** is the planning preflight report (07-C8.3, §17 Z80) — **not** a
  stage: the preflight is settled evidence a human produces and commits in its own PR, and
  `aidw prompt` only reads it. Gated on the resolved top-level `require_preflight`
  (`false` by default, so a repo that says nothing keeps the pre-07-C8.3 behaviour), it runs
  after the unticked-predecessor and cited-spec-gap refusals and **before** the L1.1 fetch —
  beside the other local checks, so an entry they refuse spends neither the network nor a Pi
  invocation — and it is skipped on a takeover (a resume never re-runs a run-scoped check).
  It reads `<implementation_results_dir>/<phase>-<task>/preflight-report.md` from the
  **control** worktree only (the preflight's own PR is merged to the base branch before the
  task runs, so a copy in the task worktree does not satisfy it), validates it with
  `aidw/workflows/prompt.py:_preflight_report_gaps` against the entry's **current** `Done
  when` block and the labels its cited specs enumerate, and then acts on the verdict. The
  report: (a) states its verdict on a **bare** `Verdict:` line, exactly one of `READY`,
  `NEEDS A DECISION FIRST` or `BLOCKED`, read mechanically under M3's declaration rule
  (**not** through `aidw.verdict.parse_verdict`, whose vocabulary is §18's) and never
  last-one-wins: two contradictory declarations are a defect; (b) enumerates every seam the
  entry's `Done when` implies while the cited spec leaves it undefined, each as a numbered
  `### <n>.` decision carrying `Options:` (two or more, ` | `-separated), a
  `Recommended default:`, the `path:Symbol` `Pin:` it changes and each option's `Costs:` —
  a field's value is prose, so an indented continuation line is folded into it and a wrapped
  `Options:` still lists every alternative;
  and (c) ends with a `## Coverage` section reproducing the entry's `Done when` block
  fragment by fragment, in order, behind exactly one disposition — `decision <n>` (the
  decision must exist and be complete), `cited <label>` (one of the labels the shared
  `_cited_specs` enumerator produced) or `entry`. A fragment is one coverage line, so a line
  that opens two seams is split where they divide and a fragment that ends a block line ends
  with the marker `⏎` (the block's own newline); concatenated and read that way the fragments
  must equal the block byte for byte, so a dropped, reordered, overlapping or reworded
  fragment is one defect naming the divergence offset. `_preflight_report_gaps` is the pure,
  Pi-free checker that validates all of that — the Z19
  `_spec_feasibility_gaps`/`_refuse_spec_gaps` precedent — and it deliberately never judges
  whether a `cited`/`entry` disposition is *true*: that stays the operator's read of the named
  report, while a silently dropped seam becomes impossible. The **four codes** are not
  interchangeable. Absent or unreadable (an `OSError`) is **exit 2**, naming the report path
  and its human-run producer (`pi -p` over the `task-preflight.md` diagnostic; C8.4 replaces
  that producer with `aidw preflight`). Any structural defect is **exit 3**, naming the report and
  every defect (a malformed report has no trustworthy verdict, and exit 2 owns the
  needs-decision signal); a `READY` verdict whose coverage is incomplete is one of those
  defects. A well-formed `NEEDS A DECISION FIRST` is **exit 2** — matching the code `aidw
  implement` uses for a prompt that still carries Z59's `## Open decisions (blocking)` — and
  `BLOCKED` is **exit 3**, mirroring the author's own `blocked:` report. All four land before
  branch setup, the run lock, `create_run` and the prompt file. The rung writes nothing,
  moves nothing, commits nothing and invokes no Pi: the report is not this run's artifact, so
  the run's single commit point commits the reviewed prompt alone (§13), and a stale report is
  repaired or replaced in the report's own PR before a re-run. `--dry-run` prints one note when
  `require_preflight` is true, plans normally, never refuses and writes nothing (Z14). Rejected:
  running the preflight as a stage of this workflow (it is the human's evidence, and an in-run
  agent cannot answer an owner decision), exempting the report from the clean-control-tree rule
  (§13 states it) and gitignoring it (`implementation_results_dir` holds committed, reviewable
  evidence).
- `P1` receives `$1=phase`, `$2=epic`, `$3=task`. The prompt itself creates no branch and
  commits nothing — AIDT owns both (EXTRACTION.md §3.2). Before writing, the author checks
  feasibility — the roadmap entry and the spec sections it cites, and whether what the task
  depends on exists. It also reads the entry's **committed preflight report**
  (`<implementation_results_dir>/<phase>-<task>/preflight-report.md`, the same artifact the
  ladder validated): each settled decision is cited into `Requirements` as the decision it is,
  and the prompt carries **no** `## Open decisions (blocking)` entry — the preflight settled
  them, so an open seam is a planning-time `NEEDS A DECISION FIRST` (or a `blocked:` report
  naming it), never an "ask" clause an unattended run would stop on. The author also enforces the **sizing rule** the entry's own
  `Deliverable` pins to `prompts/task-prompt.md`: an entry that bundles a temporary-surface
  retirement, or more than two doc/schema/test re-baselines beside its behaviour change, is
  never authored as one prompt and never rides a `READY` note — it is a `blocked:` report
  naming the split into one entry per deliverable class, which is a roadmap edit outside this
  workflow (§17 Z13), so only a re-authored entry unblocks a re-run. When authoring cannot
  proceed it reports `blocked: <reason>` as the first
  line and changes nothing; the run is then `blocked` (exit 3) with the reason in the run log
  and on stderr. AIDT reports, never repairs, what the blocked run can see it left behind:
  an uncommitted change under the task-prompts directory, and a branch that appeared during the run
  (probed before and after the author stage, so a pre-existing branch is never blamed on the
  run). The author stage itself stays `succeeded` — it exited 0 with a valid report; it is the
  run that is blocked.
- Immediately after the author, the workflow measures the produced prompt against the
  conciseness budget (80–120 lines, <15KB; ~150 lines for larger tasks): it always prints a
  `budget:` count, warns naming the offending requirement, and refuses under `--strict` before
  the review loop (H11).
- `P2` receives `$1=<task-prompt-file>` and a pointer to its own evidence bundle
  (`<run_dir>/stages/<stage>.evidence.md`: prompt path, roadmap entry, cited headings,
  prerequisite tick state, gate commands, base revisions); a missing bundle degrades to the
  earlier behaviour, never an error (H3). The gate-commands element is each conventions
  source's section under `## Gates`/`## Gate commands` — prefix-matched, so a suffixed
  canonical heading still counts — or under the target's configured `gates_heading`, joined
  in D16 order; with no source, no recognised heading, or only an unrecognised gates-like
  heading it degrades to `unavailable`, which is a normal state and never fails the run
  (C1.2). `aidw doctor`'s advisory `gates heading` WARN is the diagnosis: for each `## `
  gates-like heading neither convention recognises it names the source file and the heading
  and offers the two fixes (rename to `## Gates`/`## Gate commands`, or declare
  `gates_heading`); a bare, suffixed or declared heading is silent, and it is a WARN, never a
  FAIL, so a repo that only degrades still exits 0. Rounds after the first also receive a delta brief —
  the previous review plus the prompt diff since it (H2). On any round after the first the
  reviewer must re-read the previously flagged material in full — the task prompt, the cited
  spec section, the flagged repository file — before resolving a previous finding; a grep or
  diff-only re-read of that section is never sufficient to approve.
- The per-finding verdict is **one stated contract with one label** (X2.1, §17 Z25). The delta
  brief asks for it on its own line, as
  `Verdict on this finding: <resolved|not resolved|newly contradicted>`, every word of the label
  literal because AIDT reads the line mechanically;
  `prompts/task-review.md`'s "Keep the labels plain" paragraph requires the same plain line on
  any round after the first (never on round 1, where no previous finding exists to resolve); and
  `aidw/findings.py` reads exactly a **closed alias list** on `_LABELS`: `Verdict on this
  finding` (canonical, unchanged), `Resolution verdict`, `Finding verdict`. Bare `verdict` is
  deliberately **not** an alias: it is §18's whole-review declaration line (`Verdict: Approve` /
  `Request changes` / `Blocked`, M3), which `aidw/verdict.py:parse_verdict` reads from the
  **same** review text, and `_collect_blocks` keeps the last finding current across the
  `## New findings`/`## Verdict` headings — so a bare-`verdict` alias would write the
  declaration's value into that finding's `resolution`, `normalise_resolution` would return
  `""`, and an already-parsed `resolved` would be clobbered back to blocking, firing M2. Bare
  `resolution` is not an alias either: it is plausible prose. `findings._finding_text_block`
  keeps re-emitting the **canonical** spelling, so a shrunk delta brief shows the reviewer the
  label the brief asks for, never an alias.
- `P2` classifies every finding with a required bare `Kind:` line, whose only values are
  `spec-gap` and `prompt-gap`. A `spec-gap` is a defect only the cited spec or roadmap can
  close: the prompt cannot be fixed without changing its source of truth. A `prompt-gap` is
  fixable by editing the prompt. A missing, empty or unrecognised `Kind:` fails closed — the
  run is `BLOCKED` (exit 3), the offending findings are printed, no fix stage or reconcile is
  planned, the prompt stays uncommitted, and the `approve-task-prompt` gate is recorded
  `denied` with mechanism `unclassified`. That is a distinct check from the field-level
  `problems` fallback (unknown priority, out-of-range confidence, empty required field), which
  still reworks with the whole review; classification is checked first and before every
  verdict branch, so a review whose classification cannot be trusted is never acted on even
  in part. A `spec-gap` finding short-circuits the same way, with mechanism `spec-gap`, before
  any fix stage, reconcile or approve path, and it wins over an `Approve` or `Blocked`
  verdict **on the round that raises it**; a `prompt-gap` finding flows through the existing
  priority-keyed loop unchanged.
  Both mechanisms are deliberately **not** `review-loop`, so §9.4's `--resume` refuses the
  block instead of offering a fix cycle: a spec-gap is settled by changing the spec or the
  roadmap, and an unclassifiable review has nothing a fixer may take. `Kind:` is parsed
  optionally in `aidw/findings.py` — §8.3's code-review findings carry none and keep parsing
  clean — and `_finding_text_block` re-emits it when present, so neither a fix stage nor the
  delta brief's shrink drops the classification. It is not part of the published findings
  manifest (`to_manifest_entry`), whose shape is unchanged.

  **Once a `spec-gap` denial is recorded, a later round may clear it (Z89).** The block is
  settled by changing the cited spec or roadmap, so the `--from-prompt` continuation's
  re-review is the verification: a `Kind: spec-gap` finding that carries `Verdict on this
  finding: resolved` is not a stop **when the run's latest `approve-task-prompt` record is
  the `spec-gap` denial** — the round that raises a gap can never clear it, an unresolved or
  newly-contradicted gap still stops in every round, and a finding with no usable `Kind:` is
  never cleared by any verdict. This carve-out is required, not convenience: the delta brief
  re-presents the previous finding in the reviewer's own block form with its `Kind:`, so
  without it a compliant re-assessment re-fires the stop and `--from-prompt` dead-ends — the
  operator can fix the spec and never get the run past exit 3.
- `P2a` uses the `task-review-fixes` prompt; it receives `$1=<task-prompt-file>` and, per
  finding, that finding re-rendered in the reviewer's own block format. AIDW runs one fix stage
  per **blocking** (`must-fix`/`should-fix`) finding so progress is reported per change, and
  batches every non-blocking `could-fix` finding into a single stage so those cost one
  invocation instead of one each. When the review does not parse into findings — or any block
  is malformed — it falls back to a single stage carrying the whole review text. Every fix
  stage's input prompt is snapshotted to `<run_dir>/stages/<stage>.prompt.md` first (H5).
- After each fix batch, one `task-review-reconcile-N` stage runs on the `task-fixer` agent,
  before the next review. It carries the whole review plus the batch's combined diff and
  repairs cross-section contradictions and any finding the batch left unaddressed; one stage
  per batch, never per finding. A round that approves runs none — unless that `Approve` carries
  `must-fix`/`should-fix` findings, which is a contradiction and fails closed (M2). M2's stop is
  **diagnosable without changing what it decides**: the `logger.error`, the stderr line and the
  recorded review outcome (the `_loop_summary` string in the gate `detail`, `run.log` and
  stdout) all name how many of the **blocking** findings carry no parsed `Verdict on this
  finding:` line (`aidw.findings.unparsed_resolution_count`), because that count is the whole
  difference between "the reviewer contradicted itself" (settle it by reading the findings) and
  "the reviewer agreed and the parser read no verdicts" (settle it by continuing the loop). The
  existing message substrings (`approved but reported N blocking finding(s)` and the
  `findings_summary` breakdown) are kept and the count is appended; the outcome carries it as
  `unparsed_resolutions=N`, and **only** on that M2 exit — every other exit's summary is
  byte-identical.
- At most `max_revisions` review rounds run (default 3, overridable per run with
  `--max-revisions <n>`; precedence CLI flag > target config `max_revisions` > 3), and fix
  batches run only for the first `max_revisions - 1` of them. The **last** round is review-only
  — the terminal review — so a review is always the last stage for a non-approving prompt and
  no fix is ever accepted without being reviewed. A residual `Request changes` after the
  terminal review fails closed: the run is `BLOCKED` (exit 3), the last review's findings are
  printed for a human to settle, and the verdict-bearing exit records the
  `approve-task-prompt` gate `denied` with mechanism `review-loop` (H7) — the earlier "no gate
  is recorded" wording was stale phase-02 text, and H1.3's blocked-run continuation keys on
  exactly that record. The old `assumed_ok` / `no further review — accepted` acceptance path
  is gone. A `Blocked` verdict short-circuits earlier with the same exit-3 outcome and its own
  "a human must settle it" message.
- A blocked run's forward path is §9.4's: `--resume` runs **one** further cycle under an
  extended budget — a fix batch for the recorded round's findings, its reconcile, then a
  review that is again terminal — and `--from-prompt <path>` re-runs the loop from
  `task-review-1` over operator-supplied content. Neither re-authors, neither changes the
  loop's shape, and neither is a larger default budget. For a recorded `spec-gap` stop,
  `--from-prompt` is the only route (the mechanism is deliberately not `review-loop`, so
  `--resume` refuses), and its re-review's per-finding `resolved` verdict is what clears the
  recorded gap after the human has changed the cited source (Z89).
- Every verdict-bearing exit records the `approve-task-prompt` gate with a per-round summary —
  rounds run, findings per round, fixes per round, final verdict, and whether any fix ran after
  the last review — in the gate `detail`, `run.log` and stdout (H7).
- Output artifacts: `task_prompt_path`, `branch`, `task_review_verdict`, `task_review_findings`.

### 8.2 `aidw implement <task-prompt-path> [--pr <n>]`

```
preflight (target config + compatibility, declared stage-list validity,
           the task branch's worktree is located, no other run active in it)
  → I1 impliment-task                 (agent implementer, session shared)
  → I2 test                           (agent tester, fresh)
  → I3 update-traceability            (agent implementer, shared)  [repo-optional; after I2]
  → I4 update-architecture            (agent implementer, shared)  [repo-optional]
  → I5 record-implementation-results  (agent recorder, fresh)      SYNC POINT
  → I8 summarize-implementation-results (agent recorder, fresh)   read-only summary
  → I9 write-integration-test-guide   (agent recorder, fresh)      human-run guide, runs nothing
  → I7 update-roadmap                 (agent recorder, fresh)      roadmap tick, verified
  ◇  approve-implementation-pr
  → I6 pr                             (agent pr-publisher, fresh)
  …  any repo-added stages the repo declared, in the declared position
```

- Branch setup is Python-owned here too: `implement` **locates** the task branch's worktree
  (`git.worktree_for_branch`); it never creates a branch. When the worktree is missing it
  prints the exact `git worktree add` command and refuses (exit 4) without creating anything.
  It does not require the invoking worktree to be the task worktree; the located tree is
  re-resolved into the target and every agent cwd.
- The task prompt is checked for an **unanswered owner decision** before any stage runs: a
  prompt that still carries an `## Open decisions (blocking)` section is a refusal (exit 2),
  because that section is how a task prompt declares a decision its author could not settle
  (`prompts/task-prompt.md`) and an unattended run has nobody to answer it. Presence *is* the
  refusal — the owner answers by moving the decision into `Requirements` and deleting the
  section — so the check needs no vocabulary for "answered" (07-C8, §17 Z59).
- The target config is resolved and checked before any stage: `schema_version` newer than the
  toolkit understands, an unsatisfied `requires_toolkit`, an invalid or illegal stage list, and
  a missing configured read-path are each a refusal (exit 2) with named issues — never a silent
  fallback to defaults.
- Ordering: the test stage runs before traceability (traceability cites the test names the test
  stage may add), and architecture runs after implementation and before the record sync point.
- **`I1`'s postcondition** is workflow-side, not stage data (07-C8, §17 Z59): the plan snapshots
  the task worktree's `HEAD` and porcelain status, and a `succeeded` implementation stage that
  leaves both unchanged is recorded `failed`. An agent can exit 0 having done nothing — an
  implementer that stopped to ask a question is exactly that case — and `verify` is the existing
  seam for it (§10). A repo-declared `verify` on the stage is never replaced.
- **Both stop messages name a command `--from` really takes** (04-X6.1, §17 Z103):
  `TEST_VERDICT_RESUME_HINT` and `I1`'s postcondition message both name
  `aidw implement <task-prompt> --resume --from test`, and on a resume `--from` starts at the
  named stage — every earlier stage is skipped whatever its recorded status (§9.4) — so from a
  run whose `I1` is `failed` and whose work is already in the tree that one command reaches
  `I2` without re-running `I1`. The text of the two messages is therefore unchanged: the rule
  was what made them false, not the wording. Without `--resume` an earlier non-`SUCCEEDED` `I1`
  still runs, so naming a stage never silently drops the implementation stage, and the skip
  writes no record (§9.4). The hint's text and `_should_run` are pinned together by a test, so a
  later change to one cannot leave the other promising a bypass it does not have.
- **`--dry-run` creates no run** (W1.2, §9.4): it prints the plan it always printed — every stage
  in its run position with its resolved agent and model, the planned
  `approve-implementation-pr` gate, and the planned worktree/branch-setup command when the task
  worktree is missing — and writes nothing: no run directory, no `state.json`, no `run.log`, no
  `prompts/<stage>.rendered.md`, no stage record, and no run id (the plan prints none, because
  there is no run to name). It still takes the one-run-per-worktree lock (§9.1), so a peer run in
  the worktree is refused (exit 4) exactly as in a real run. A run that never invoked Pi is
  therefore **not resumable**, enforced structurally rather than detected: no such run exists.
- `I3` carries **`when=WHEN_PATHS_CHANGED`** (S1.1, Z11): a **path-scoped** stage condition the
  workflow evaluates itself, in the same place and on the same two dispatch paths as `I7`'s
  evidence check (`execute()` and the `--parallel` member filter), before `run_stage` is
  invoked. The token joins the `when=` vocabulary and is **carried, never expanded away**
  (`_expand_static` still omits only on `when=findings`), so `plan_stages`, `build_plan` and
  `--dry-run` plan `I3` in its run position and a dry run evaluates nothing. For `I3` the
  paths are only the repo's declaration — the optional per-stage `when_paths` list of
  repo-relative prefixes in `workflows.<name>.stages[]` — with no toolkit default, because a
  hardcoded path set would be a product literal (§7.1, Z11): an **absent or empty**
  `when_paths` makes the stage **unconditional**, which is today's behaviour. The stage runs only
  when the change set — `git.changed_paths` against `BASE_DEFAULT` plus `git.untracked_paths`,
  with the run's state root excluded, i.e. the change set `I7`'s evidence already measures —
  touches one declared prefix, where "touches" is `path == prefix or
  path.startswith(prefix + "/")` after `verification.normalise_ignore` canonicalises the
  declaration. A withheld stage is a **cost-control skip, not a gate verdict**: it is recorded
  `skipped` through `runner.record_skipped` (agent and model resolved the same way `run_stage`
  resolves them, `error` unset, the reason in `SKIP_REASON_KEY` naming the declared prefixes),
  with no `state.status`/`state.resume` write, and the run continues. "Cannot prove" **runs**
  the stage: `changed_paths` returning `None` (an unresolvable base) is not "no changes", and
  only a real empty change set skips. `when_paths` is validated fail-closed on load (§12.1): a
  non-list value is one `ERROR` and the field is dropped, and each bad entry (a non-string, an
  absolute path, `.`, `..` or empty) is one `ERROR` naming its own dotted entry path and is
  dropped while parsing continues.
- `I3` maintains the repo's traceability artefacts and **never** edits anything under
  `paths.roadmap_dir` (W1.1, Z13): that tree is `I7`'s alone, and `I7`'s exact-flip
  postcondition (`I7` below, §17 Z13) cannot be reconciled with a second editor, so a repo whose
  only candidate artefact is the roadmap gets **no** `I3` edit and reports "None for
  traceability" — a valid outcome, never a licence to adopt the roadmap. The rule is stated in
  `prompts/update-traceability.md` and declared in the repo's `aidw/conventions.md` (§12.1),
  which reaches `I3` because `update-traceability.md` is one of the five
  `aidw/prompts.py:CONVENTIONS_PROMPTS`.
- `I4` carries the **same `when=WHEN_PATHS_CHANGED`** token (S1.2, Z12), with a registry-default
  trigger set: `StageDefinition.when_paths` (and its `PlannedStage` twin) defaults to the
  **prefix** `docs/architecture`, which is D17's literal `architecture_dir` default — not the
  repo's resolved `paths.architecture_dir`, and not the roadmap's informal glob
  `docs/architecture/**` (the matcher is prefix-based, so a glob would match nothing). A
  repo-declared `when_paths` **replaces** that default rather than merging with it (the S1.1
  override rule, unchanged): a repo that names diagram inputs should re-list
  `docs/architecture` itself if it wants the output directory watched, and a repo with a custom
  `paths.architecture_dir` must declare its own path set or `I4` skips perpetually. The
  loader's absent-vs-empty distinction survives onto `StageSpec.when_paths`: absent keeps the
  default, while an explicit `when_paths: []` is the one reachable empty set, which makes the
  stage unconditional and makes `aidw doctor` emit a WARN naming `I4 update-architecture` and
  telling the operator to declare `docs/architecture` plus their diagram inputs (a disabled
  `I4`, an absent key, or a non-empty list does not warn). Evaluation adds no matcher: `I4`
  rides `paths_changed_reason`/`withhold_stage` on both dispatch paths, a skip is the same
  `runner.record_skipped` cost-control record as `I3`'s (no `error`, no
  `state.status`/`state.resume` write), and a `None` change set **runs** it.
- **`--from <stage>` wins over that stage's own `when=WHEN_PATHS_CHANGED`** (04-X3.1, §17
  Z26): an operator naming a stage is evidence the path heuristic cannot have, so `I4` runs
  even when the change set matches none of its prefixes, and only the **named** stage is
  forced — every other path-scoped stage still withholds per its own `when_paths`. The
  override is scoped to this token **only**: it never touches `WHEN_EVIDENCE_GREEN`, so
  `--from update-roadmap` still withholds `I7` on red gates (H3.2 stays fail-closed). Both
  dispatch points identify the named stage through the plan index `from_index` re-derives
  from the run-path plan (E4.5b, so a repo-added stage shifting the plan forces the right
  stage), and the forced decision short-circuits before `change_set_paths`, so it pays none
  of those git spawns. The pure decision is
  `verification.withhold_paths_reason(changed, declared, forced=...)`; the workflow keeps
  its `paths_changed_reason` name as a wrapper. This is what makes `I4`'s default
  reachable: its trigger is the stage's own write target, so it fires only once those
  documents and diagrams have *already* moved, and `--from update-architecture` is the path
  for a change set that needs them regenerated. `aidw doctor` reports the same
  self-defeating shape — a **declared** `when_paths` set whose every prefix lies inside the
  stage's own resolved write target — as an advisory WARN that changes no exit code, while
  the toolkit default (an absent key) stays silent because the trigger's registry comment
  and this override are its documented escape hatch.
- `I2` and `I4` touch disjoint file sets (package tests vs the architecture directory). With
  `--parallel`, AIDW runs the target config's `parallel_groups` concurrently in the same working
  tree; run-state writes are serialized by a lock. Without `--parallel` every stage runs
  serially. A group whose members are ordered against each other is a config error.
- `I5` is the mandatory sync point over the fully merged tree; `I6` must see the same tree, so
  the repo's verification gates are run once per tree and cited thereafter (§9.2).
- `I8` is the **read-only summary** of `I5`'s output (X1.1, Z3). It reads
  `<implementation_results_dir>/<branch>/build-results.md` and writes `<branch>/summary.md`
  beside it: it runs no verification gate and re-runs no command (it cites the outcomes `I5`
  recorded), it edits nothing else, and it owns no commit. It is a **core** stage (`I3`/`I4`
  remain the only repo-optional ids), placed immediately after the sync point because there is
  nothing to summarise until `I5` has finished, and before `I7`/`I6` so the summary lands
  uncommitted in the task's own PR. It runs serially between `I5` and `I7` — never in a
  `parallel_group` — and the five-section narrative structure lives in
  `prompts/summarize-implementation-results.md`, with no new config path and no template.
- `I9` is the **integration-test guide** (X1.2, Z6): an instruction document, never an
  execution. It reads `I5`'s `<branch>/build-results.md`, the task prompt in the same
  directory (`<implementation_results_dir>/<branch>/<branch>-prompt.md`) and the branch's
  changed files through read-only `git`, and writes
  `<branch>/integration-test-guide.md` beside them — a step-by-step procedure a human follows
  to integration-test the change by hand across the surfaces it actually touches. Each
  scenario carries prerequisites, the exact commands or steps, the expected observable result,
  how to tell pass from fail, and any cost/permission/destructive warning; the guide closes
  with the teardown and the honest "could not be exercised in this environment" sections. It
  runs no integration test, no verification gate and no command touching a cloud account, a
  browser or a deployed stack, so §1.3's non-goal holds. It is **core** and unconditional like
  `I8` (`I3`/`I4` remain the only repo-optional ids, and it carries no `when=` token), sits
  immediately after `I8` and before `I7` so it lands uncommitted in the task's own PR, runs
  serially — never in a `parallel_group` — and the four-section structure lives in
  `prompts/write-integration-test-guide.md`, with no new config path and no template. The
  prompt file is deliberately **not** `integration-tests.md`: that is a product prompt a
  target repo would shadow by filename (D14), silently swapping this stage's prompt.
- `I7` is the **roadmap tick**: a core stage (`I3`/`I4` remain the only repo-optional ids, D13)
  that flips exactly one roadmap checkbox. `run()` resolves the entry itself — `load_tasks` over
  the resolved `paths.roadmap_dir`/`paths.roadmap_glob`, read from the located **worktree**, not
  the control root (§8.2's locate, decision K1) — and refuses (exit 2, before the stage) unless
  exactly one `(phase, task)` entry matches, so a duplicate can never be ticked by accident. The
  stage receives the entry's own absolute roadmap file and its task id (`H3.1`, distinct from
  I6's branch-form `task_id` `03-H3.1`), so the prompt names no directory (D15/D17). After the
  stage Python re-reads the file and requires exactly the target line to have flipped
  `- [ ]` → `- [x]` with every other byte unchanged; an already-`[x]` entry is a successful
  no-op (`succeeded`, `artifacts.tick: already` and its `run.log` line — never `skipped`, which
  H3.2 reserves for a tick withheld behind red gates), a real flip records `tick: flipped`, and
  any other edit, a vanished entry or a duplicate fails the stage (§10's O1 precedent: an
  agent's exit 0 is not evidence the write happened). The edit stays uncommitted like every
  pre-I6 stage, so I6 commits it and the tick lands in the task's own PR.
- `I7` carries **`when=WHEN_EVIDENCE_GREEN`** (H3.2): a stage condition the **workflow**
  evaluates instead of the agent, **before `run_stage` is ever invoked** and on both dispatch
  paths (the serial loop and a `--parallel` group member). The condition is carried by
  `stage_registry`/`StageSpec.when`, never expanded away, so `plan_stages`, `build_plan` and
  `--dry-run` still plan I7 in its run position and a dry run evaluates no evidence. Green
  iff `verification.tree_identity`'s identity for the tree the tick edits — computed with the
  **default** `base` (`BASE_DEFAULT`, what `aidw gate run` resolves when the prompts pass no
  `--base`) and with the three resolved document write-targets
  (`implementation_results_dir`, `architecture_dir`, `roadmap_dir`) as its
  `--ignore` scope plus the state root as its `exclude` — is not `None`, at least one recorded
  `gate_outcomes` row is for exactly that tree, and **every** such row `passed`. Any other
  verdict withholds the stage: the outcome is a `skipped` stage record naming the failing
  gates (or the absence, with the tree id when one could be computed), `error` unset, one
  `run.log` line, and the roadmap file byte-identical because nothing ran. A skip is a
  success on both paths and leaves `state.status`/`state.resume` untouched — the red gate
  already decided the run — while an already-`[x]` entry under green evidence stays H3.1's
  `succeeded`/`tick: already` no-op. "No evidence" (zero matching rows, or no identity at
  all: an unresolvable base or an over-budget change set) is never green: E4.8 is cite-or-run,
  never assume. Green evidence is **necessary, not sufficient**: the tick is also withheld when
  the task's recorded `<implementation_results_dir>/<phase>-<task>/build-results.md` contains a
  line that names the Done-when and denies it (`aidw.roadmap.find_unmet_conclusion`, Z7 — a
  negation within four words of `met`, markdown emphasis stripped first, padded directory before
  the unpadded form). PR #282 is the case: every gate green *and* a document concluding the
  fixture's contract suite failed, so the tick was a completion claim the run's own recording
  contradicted — and `I7` has no legal repair for it, because its postcondition allows the
  checkbox and nothing else. The verdict withholds, never fails, with
  `roadmap.unmet_conclusion_reason`'s `file:line` as the reason, and `fix` applies the identical
  rule. A missing document is not a contradiction, so a repo that records no build results keeps
  H3.2's behaviour unchanged.
- `I7` is **shared with `fix`** (H3.3): one `StageDefinition` object at module level in
  `aidw.stage_registry` — one id, one prompt, one agent, one name — referenced from
  `implement`'s static `stages` and from `fix`'s `post_loop` half (the `A1` precedent), so the
  two ticks cannot drift. Only the *condition* differs per workflow: `implement` reads its
  recorded gate outcomes (above), `fix` reads its own loop's convergence (§8.4). In
  `implement` the stage stays a static entry, so nothing about its position or its gating
  moves; in `fix` it is emitted from `post_loop` and never from the per-iteration expansion.
- **`I2`'s verdict withholds `I6`** (Q1.1, Z10): the `test` stage exits 0 whether it passes or
  fails — an in-scope `Fail` lives in its final **message**, not in its stage status — so
  `implement` parses the tester's declaration from the recorded `test` `out.txt` after the pre-PR
  stages and **before** the `approve-implementation-pr` gate: a bare `Test verdict: Pass` or
  `Test verdict: Fail` line, and on `Fail` a following
  `Failing in-scope criteria: <comma-separated list>`. The parse follows §8.3's shape
  (`_parse_test_verdict`, fenced code blocks blanked and code-span or heading lines rejected, as
  M1/M3 require); the workflow decides, the agent does not, and the tester's stage still exits 0
  and stays `SUCCEEDED`. A `Fail` for *any* in-scope criterion stops the run with
  `state.status = BLOCKED` and exit 3, records `state.pr["test_verdict"] = "Fail"` plus
  `state.pr["test_failing_criteria"]` (the criteria are best-effort naming — a `Fail` without the
  criteria line is still `Fail`), prints the criteria, and never runs `I6`, so no PR is opened.
  `Pass` proceeds unchanged and records `state.pr["test_verdict"] = "Pass"`. An unparseable
  verdict fails closed the same way, naming the ambiguity: `None`, an out-of-scope `Result: Fail`
  and an `Unverified` criterion never reach this branch or never make the verdict `Fail` —
  `Unverified`, out-of-scope and pre-existing/unrelated criteria stay in the tester's
  per-criterion report (`Scope:`) and only the declaration block is read. `I7` is deliberately
  **not** withheld: the tick runs before this gate (a consequence of the pre-PR position), and
  `I6` is the only committer, so a withheld PR still leaves the tick uncommitted.
  **Resume rule:** the gate reads the recorded stage, not a live run, so a plain `--resume` skips
  the already-`SUCCEEDED` `I2` and re-reads the same recorded verdict — it repeats the stop
  identically while the verdict is unchanged, which is correct, not stuck; re-testing requires
  `--from test` (with `--resume` to stay in the same run), which overrides §9.4's
  completed-stages-never-rerun rule and re-runs `I2` and everything after it.
  The verdict also records the **tree** it describes — `state.pr["test_verdict_tree"]`, the same
  `verification.tree_identity` a gate outcome carries — so a resume can tell an unchanged tree
  from a repaired one: when the tree differs, `I2` re-runs on its own, because a `Fail` about a
  tree that no longer exists is a stale stop rather than a repeat one (07-C8, §17 Z59). A `Pass`
  clears `test_failing_criteria`, so that key is the current decision and never a history.
- `I6` commits the accumulated uncommitted change set, pushes, and opens the PR. AIDT does not
  commit before this stage. The stage's transcript is then re-read for the PR URL: a
  `succeeded` `I6` that records no `pr.number` fails the run (exit 1, `status: failed`, resume
  point `pr`), naming the failure the transcript reports and the `--resume --from pr` route,
  because an agent's exit 0 is not evidence that the commit, push and PR happened (§17 Z90).
- The build results name the task's pull request at the very top of the document, immediately
  above their `## Summary` section, and that number is the one fact the document cannot know when
  it is written: `I5` runs before `I6`, the only stage that opens the PR. So `I5` resolves it
  read-only (`gh pr view <branch>`) and records `#<n>` plus its URL when a PR already exists — a
  re-run, a resume, or `aidw implement --pr <n>` — and records `not yet opened` otherwise, which
  is the normal case. `I6` replaces that one line with the number `gh pr create` printed and
  commits it, so the delivered document names the PR that carries it. The line lives inside
  `implementation_results_dir`, which every gating stage declares in its `--ignore` scope, so
  recording it invalidates no gate outcome and buys no extra gate; and it is never guessed or
  derived from a branch name, task id or run id — a wrong number is worse than an honest
  "not yet opened".
- Output artifacts: `pr_number`, `pr_url`, `build_results_path`, `changed_files` summary.

### 8.3 `aidw review --pr <n>`

```
preflight (PR exists, targets the base branch, the PR head's worktree is located)
  → R1 code-review                    (agent code-reviewer, fresh, read-only)
  if findings:
    → R2 review-findings-to-github    (agent review-publisher, fresh, no gate)   creates parent + children
  else: report Approved and stop
```

- Preflight is PR-head-driven, not cwd-driven (decision K1): `gh pr view` gives the base and
  head, and the **PR head's worktree** is located (`git.worktree_for_branch`) and re-resolved
  into the target, exactly as §8.2 does. The invoking worktree's checked-out branch is never
  consulted, so a review survives being run from the control root while the PR head is checked
  out in a sibling directory — which is the normal case for the §8.6 chain, whose `implement`
  stage works in the task worktree. A known head with no local worktree is a preflight refusal
  (exit 4) that prints the §3.2 `git worktree add` command; under `--dry-run` it is printed as
  planned output and the plan falls back to the invoking worktree. A single checkout locates
  itself and is unchanged.
- `R1` renders the resolved `code-review` prompt (no variables) and parses the verdict
  (`Approve` / `Request changes` / `Blocked`) and the findings block from the final message
  (§18, M1/M3).
- If `Blocked`, the workflow stops and reports — it does not publish.
- `R1` findings are extracted into `<run-dir>/artifacts/findings.json` (stable, **review-local**
  `F1..Fn` ids — every review restarts at `F1`; the review identity rides in the publish
  manifest and the publisher scopes each id once, §8.4; priority, confidence, evidence,
  impact, trigger/effect, location, suggested fix). This is the wrapper-side equivalent of "findings
  from the immediately preceding review in this session" (decision B2), so `R2` does not depend
  on session memory.
- `R2` receives `$1=<pr>`; it invokes the bundled `publish_review_followups.py` with the
  manifest. The pointer is the manifest's **absolute** path in the run directory: `R2`'s agent
  runs with the target repo as its cwd, so a run-relative value names a file that does not
  exist there (decision O1).
- `R2` carries a read-only postcondition (§10): after the agent exits 0, `review` re-runs the
  publisher with `--dry-run` and fails the stage unless it now *finds* the parent issue instead
  of planning to create one. An agent that stops, reports a blocker and exits 0 is not evidence
  that the GitHub writes happened (decision O1, the same rule as the approval stage's).
- Output artifacts: `review_verdict`, `findings` (or none), `parent_issue`, `child_issues`
  (keyed by each child's scoped finding id, §8.4), `summary_comment`.
- The publish record's **source is the publisher, not the agent's prose** (decision Z101): the
  stage environment names the run directory's `artifacts/` in `AIDW_PUBLISH_REPORT`
  (`docs/specs/06-configuration.md` §12.4), the publisher writes
  `<manifest stem>.report.json` there — parent, summary comment and one entry per child keyed by
  the scoped id — and `review` reads that file. Only when no report exists (a publisher run out
  of an older checkout) does `aidw` fall back to matching the publisher's own printed lines in
  `R2`'s final message, which is presentation-dependent and must never be the primary source: it
  silently recorded a real publish as having created nothing when the agent reported the lines in
  a Markdown table. A plan writes no report, and an earlier attempt's report is removed before
  `R2` runs so a resume cannot inherit it.
- Both successful exits write `pr.followups_published` into the run state — `true` only when
  `R2` published a parent issue, `false` for an approving review with nothing to publish — so
  the §8.6 chain can tell them apart by re-reading the state it just wrote instead of asking
  GitHub a second time (decision I2). The failed and blocked exits write nothing; a non-zero
  exit already stops the chain.

### 8.4 `aidw fix --pr <n>`

```
preflight (PR exists, branch exists, its worktree is located, no other run active in it)
  → list open children; show GitHub state
  ◇  approve-followups                 runs the approval stage (agent review-approver)
  ⟳  per bounded batch of available approved child issues (--fix-batch N, default 3):
       → F1 fix-next-review-followup  (agent fixer, fresh)
       → F2 test                      (agent tester, fresh — rotate reviewer model)
       → F3 code-review               (agent code-reviewer, fresh — rotate reviewer model)
       if F3 has findings:
         → F4 review-findings-to-github (creates new children; ungated)
         ◇  approve-followups (show new children; human approves on GitHub)
       else:
         ◇  approve-fix-pr
     repeat until no open approved children remain
  → I7 update-roadmap                 (agent recorder, fresh)  once per run, shared with implement
     if this run's evidence is green
  → F5 commit-and-push                (agent pr-publisher, fresh) once per run, after the loop
     whenever the loop converged
  → review_followup.py close          (Python, not an agent)   per recorded issue, after F5
```

- Entry gate: the human has already reviewed the published issues **on GitHub**. The approval
  stage is the only place AIDT writes `approve-fix`/removes `decision-pending`.
- **One bounded batch of fixes per iteration** (05-B1.1): `select --limit <fix_batch>`
  (default 3) returns up to N available children in native order, `F1` fixes exactly those,
  and `F2`/`F3` run **once** over the batch's combined change set — never once per child.
  The loop still re-derives "available" via `review_followup.py select`, never by counting
  (`len(closed_issues)`, `childrenInspected` and any other arithmetic are not a width
  source). `--max-iterations` bounds **iterations** (batches), not the number of fixes. `F1`
  **records** each fix and writes one closing comment body per issue; it does not mark any
  issue fixed and does not close any (below). A failed `F2`/`F3` fails the **whole batch**:
  no `closed_issues` entry is recorded, so no issue in it is closed — never a subset. Its
  children stay `OPEN` carrying the exact `Status: in progress` comment `start` posted, so —
  like the just-fixed children below — no later run's `select` offers them, and a fresh
  `aidw fix --pr <n>` converges with nothing to fix. That strand is cleared by the operator,
  never by the loop (X5.2, §17 Z102): `review_followup.py unstart --pr <n> --issue <m>`
  deletes that one child's exact marker comment and prints the child and the comment it
  cleared, so the next `select` — and the next `aidw fix --pr <n>` — offers it again; a child
  with no marker is an idempotent no-op that says so, and there is no `--all` form, so one
  invocation touches one child and names it. Three things are load-bearing: the loop is
  **not** taught to clear a marker, because clearing it mid-run would re-expose the
  just-rejected child to the same run's next `select` in native order and turn a rejected
  round into a re-fix loop until `--max-iterations`; the marker grammar, the exact comment
  bodies and the label names stay byte-identical (§7.2), so no marker migration is owed; and
  nothing is auto-closed or auto-reopened (Z20).
- Re-review uses the **fresh reviewer model** rule; if only one reviewer model is configured,
  AIDT warns and (under `--strict`) refuses.
- **A published finding's identity includes the review that produced it** (X5.1, §17
  Z98/Z99). Every
  review restarts its ids at `F1`, so a `(pr_url, F{n})` identity cannot tell a re-review's
  finding from an earlier review's — which is how PR #276's two new findings were matched onto
  the closed children #278/#279, reported `preserved closed` and published nothing. The
  manifest AIDT writes for a publish (`artifacts/iter{N}-review-manifest.json` here,
  `artifacts/review-manifest.json` in §8.3; the `findings.json` beside each is the evidence
  artifact and the publisher never reads it) therefore carries that **review identity** as one
  string in a **required top-level `reviewId`** sibling of `findings` (§17 Z99):
  `{"reviewId": "20261208T105852Z-pr-276-fix:iter2", "findings": [{"id": "F1", …}]}`. It is
  the run id for a single `review`, and the run id plus the loop iteration (`<run id>:iter<N>`)
  for a `fix` re-review, because one `fix` run re-reviews once per iteration while two runs'
  iteration 1 differ only by run id. The publisher accepts it only as a non-empty string
  matching `^[A-Za-z0-9][A-Za-z0-9._-]*(?::iter\d+)?$` — no whitespace and no colon beyond its
  own `:iter<N>` suffix, so a marker value can never be split wrongly. Each finding's `id`
  stays the **bare, review-local `F{n}`** — sequential `F1..Fn` in review order, exactly the
  value the publisher has always validated — so `logic.py`'s `_ID_RE` and sequential check,
  `aidw/findings.py:to_manifest_entry`'s per-entry shape and the prompt's "assign stable IDs in
  review order: `F1`, `F2`" do not change, and no manifest ever stores a scoped value. The
  scoping happens **once**, in the publisher, when it composes `<reviewId>:<id>`: that composed
  value is the child marker's `finding_id` (e.g. `20261208T105852Z-pr-276-fix:iter2:F3`), the id
  the publisher prints in its `<scoped id>: created #N <url>` line, and the id that keys
  `review`'s run state `child_issues` — so two reviews' `F1` are two distinct children. The
  marker **templates** do not move — `finding={finding_id}` is still the frozen D5 grammar
  (§7.2) and the `AIDW_REVIEW_FOLLOWUP_CONFIG` handoff is still one contract — so no marker
  migration is owed. The marker value alone says which pass an existing child belongs to: one
  matching `^F\d+$` is the pre-scoping **legacy** `F{n}`, one containing a colon is a scoped
  id. Matching is exact on the composed scoped id first; on a miss one **legacy** pass
  reconciles the *open* child carrying that bare `F{n}` marker the pre-scoping reviews on PRs
  #263/#252/#254 wrote, so a still-open finding is not duplicated, while a **closed**
  bare-`F{n}` child never matches — that is exactly the absorption this rule forbids, and
  `preserved-closed` survives only for re-publishing the *same* scoped identity. The parent
  table and the PR summary are rebuilt from the parent's native children, each child's own
  marker supplying its scoped id, so their rows are the union of every published child — one
  per finding per review, a legacy child keeping its bare `F{n}` row — and neither can drop an
  earlier review's finding or drift from GitHub. `review`'s run state keys `child_issues` by
  the scoped id its publisher printed, so a re-review's children are addressable beside the
  earlier review's.
- Bounded: `--max-iterations` (default 10) prevents an unbounded review→fix→review loop; it
  bounds **iterations** (batches), so with `--fix-batch 3` a run can fix up to 30 issues. The
  bundled script's exit 3 (no available child) ends the loop successfully.
- **The post-loop roadmap tick** (H3.3): `fix` runs the **same** `I7 update-roadmap` stage
  `implement` runs (§8.2), once per run, **after** the loop converges — `fix` is where a task
  the review found wanting actually finishes, and no earlier stage of the workflow ever
  touched the roadmap, so a closed task stayed unticked and `aidw tasks --next` kept offering
  it. Three things are load-bearing:
  - the stage lives in a new `WorkflowDefinition.post_loop` half and is emitted **only on
    request** (`expand(..., include_post_loop=True)`), because `expand("fix", …)` *is* the
    per-iteration expansion (`fix.py:_planned_iteration` expands one iteration at a time from
    GitHub state). A stage riding that plan would run — and dry-run print — once per
    iteration, so iteration 1's green tests could claim a task done while an approved
    follow-up was still open, and nothing in the chain can untick;
  - the task id comes from the newest `implement` run's recorded `state.task` for the PR-head
    branch — §8.6's re-read-the-run-state trade-off, never a new `gh` query and never the PR
    title — falling back to reversing `repo.branch_pattern`. The reversal is an anchored
    whole-branch match over `string.Formatter().parse`'s literal/field structure that
    **enumerates every viable `(phase, task)` split** and requires exactly one; zero or
    several splits, or zero or several roadmap entries, skips the stage with a reason. It
    never guesses: `03-H3-3` splits several ways and `roadmap.tick_entry`'s count check
    cannot catch a wrong-but-valid pair. The roadmap is read from the located PR-head
    worktree with the resolved `paths.roadmap_dir`/`paths.roadmap_glob` (design K1, §8.2's
    call), and a run whose branch maps to no entry **skips and still succeeds**, because
    `fix` must keep working on PRs that are not AIDT tasks;
  - the condition is `WHEN_EVIDENCE_GREEN` in the **workflow's** hands, evaluated before any
    `run_stage`, and it is `fix`'s own three-part rule — not a copy of `implement`'s
    gate-outcome rule: green iff (a) the loop ended because `select` returned
    `EXIT_NONE_AVAILABLE` (not `--max-iterations`, a denied gate, an ambiguous or `Blocked`
    verdict — those already stop the run with exit 3/1), (b) every `iter{N}-test` record is
    `SUCCEEDED`, and (c) the last re-review verdict is `Approve`. An **empty** run (the first
    `select` already found nothing, so `latest_verdict` is `None`) is not green: a run that
    closed nothing must not claim the task done.

  Non-green records `aidw.runner.record_skipped` — status `skipped`, the reason in
  `artifacts[SKIP_REASON_KEY]`, no `run_stage` — and leaves the roadmap byte-identical. Green
  runs the stage and applies `implement`'s byte-exact postcondition
  (`implement.settle_roadmap_tick`, the one flip rule: `tick: flipped`/`already`, an
  already-`[x]` box is `succeeded`, never `skipped`). The outcome is recorded in
  `state.pr["roadmap_ticked"]` (`true` on a successful tick, flipped or already) and, on a
  skip or a failed postcondition, `false` plus `state.pr["roadmap_tick_skip_reason"]`. A
  stopped loop records the same skip with the stop as its reason before returning, so a
  stopped run says why it ticked nothing. The tick's own edit is then committed by `F5`
  (below): it is part of the change set the run publishes.
- **The post-loop commit** (05-P1.1, Z9): `F5 commit-and-push` (agent `pr-publisher`, prompt
  `prompts/fix-commit.md`, variables `("{pr}",)`) is the one stage of `fix` that **publishes**
  the run's work. Before it, no stage of `fix` committed, so the fixes (and the tick) stayed
  uncommitted in the PR-head worktree while `F1` closed the follow-up issues as
  `Status: fixed` — the work never reached the PR. (That in-stage close is `05-P1.2`'s defect
  to remove; the close now follows this push, below.) `F5` is core (`STAGE_IDS` gains `F5`;
  `REPO_OPTIONAL_IDS` stays `{I3, I4}`), it rides the same `post_loop` half and the same
  `include_post_loop` request as `I7` (after it), and it carries **no `when=` condition**:
  - its trigger is the loop's **convergence**, not the tick's outcome. `fix`'s green rule
    above stays `I7`'s completion claim only; a converged run whose tick was withheld (Z7's
    unmet conclusion, an empty run, an unresolvable roadmap target) still has real fix edits
    that must land, so gating `F5` on `WHEN_EVIDENCE_GREEN` would reproduce the defect the
    stage exists to fix. `F5` runs after `I7` succeeded **or** was recorded as skipped, for
    any skip reason;
  - the agent executes commit and push — `git add -A`, a conventional-commit subject with the
    task id when known, `git push origin <branch>` (no `-u`, no force) — and Python only
    decides *whether* and verifies *what landed*. `<branch>` is the PR head the preflight
    already resolved (§8.3's decision K1), never `git.current_branch` of the control root,
    which is on `main`; `<branch>` equal to `repo.base_branch` is refused **before** any push;
  - the decision is a four-case table over the tree state *before* the stage and this run's
    own accumulated `closed_issues` (never a `gh` query, never a count of
    `Status: fixed` comments): dirty with ≥ 1 closed → commit and push, then verify and
    record `state.pr["head_sha"]`; dirty with 0 closed → **skip** ("this run closed no issue;
    the working-tree changes are not this run's" — unowned dirt is not `F5`'s to publish,
    §13 preserves unrelated user changes); clean with 0 closed → **skip** (the roadmap's
    successful no-op: no empty commit, no push); clean with ≥ 1 closed → **fail closed**
    (issues were recorded as fixed and there is nothing to push, exactly the untruthful
    state this change removes; the close-after-push ordering below makes it
    unrepresentable: a recorded fix implies a dirty tree, because the fixer's edit is not
    committed until `F5` commits it);
  - a **new commit must exist** before "the push landed" means anything: the workflow
    captures `HEAD` before the stage and requires it to have moved afterwards. The tree is
    dirty by construction on this path, so a real `git commit` always moves it, while a stage
    that stashes or cleans the change set instead of committing it leaves the pre-existing
    SHAs in place — and would otherwise satisfy the comparison and the clean-tree check below
    while losing the fixes (the PR #158 review finding);
  - the pushed proof is pinned without a fetch: after the stage the workflow compares
    `git.rev_parse(worktree, "HEAD")` with `git.rev_parse(worktree, "origin/<branch>")` — a
    successful `git push` updates the remote-tracking ref — and an unequal or unresolvable
    pair, a `HEAD` that did not move, a non-`SUCCEEDED` stage record, a tree still dirty
    afterwards, or the fourth case above each fail the run (exit 1) with a message naming the
    PR and the branch, never a silent success (the O1 precedent: an agent's exit 0 is not
    evidence the write happened).
    `state.pr["head_sha"]` is the **verified remote** SHA, written only when that comparison
    holds; a skip writes `state.pr["commit_skip_reason"]` instead. There is no separate
    "committed"/"pushed" flag — `head_sha`'s presence is the boolean;
  - a **stopped** loop never commits and never pushes (decision D4): every stop path returns
    before the post-loop, and the one `stop()` helper records both `I7`'s and `F5`'s skip with
    the same stop reason. A failed `I7` stage (or a failed tick postcondition) keeps its exit
    1 and `F5` is neither planned nor recorded, because committing a half-applied tick is
    worse than leaving the tree for a human.
- **The deferred close** (05-P1.2, Z9's second half): the issue's exact `Status: fixed`
  comment and its close happen only **after** `F5` has pushed a tree containing that fix.
  `F1` no longer posts the marker and no longer closes in-stage: it leaves the issue `OPEN`
  with the exact `Status: in progress` comment `start` posted — which is also what keeps the
  just-fixed child out of the next `select`, so nothing has to be marked fixed "early" to
  make selection work. Three things are load-bearing:
  - **the body survives the deferral**: `F1`'s variables are
    `("{pr}", "{closing_bodies}", "{fix_batch}")` — the **absolute** directory
    `<run_dir>/artifacts/iter{N}`, holding one `closing-body-{issue}.md` per batch issue
    (05-B1.1: a variable batch cannot carry N positional paths, and a per-iteration body
    could not say which fix it describes), and the run's resolved `--fix-batch` width, so
    the agent's own `select --limit` asks for exactly the bound the workflow selected with
    (05-B1.1's amendment: no environment variable carries it, so leaving it implicit let
    `--fix-batch 1`/`2` widen to the prompt's default 3).
    Absolute for the reason `manifest_path` is: `F1` runs with the target repo as its cwd, so
    a relative path would write the bodies into the worktree and pollute the very diff `F5`
    pushes. The workflow — never the agent — creates `artifacts/iter{N}/` before `F1`, and a
    plan creates nothing (§17 Z14). Each `closed_issues` entry records its own issue's path,
    so each close passes it back as `--body-file`;
    composing a generic body in Python instead would silently drop the fixer's verification
    results. `closed_issues` therefore means "fixed, **close-pending**" — the D3 table and
    `state.pr["closed_issues"]`/`fix.json` keep reading it as "≥ 1 fix to publish", never as
    "≥ 1 issue already closed";
  - **the close is Python's, not an agent's**: once `run_commit` has proved the push (`HEAD`
    moved, `HEAD == origin/<branch>`, clean tree, `state.pr["head_sha"]` written), the
    workflow runs the bundled `review_followup.py close --pr <n> --issue <n> --body-file
    <path>` — a new subcommand that posts the exact `Status: fixed` comment if it is absent
    (idempotent) and then closes the issue with that body. It resolves the issue by
    `--issue` **alone**: the just-fixed child is in flight, not first-available, so reusing
    `fixed`'s selection step would refuse every close after the first with `EXIT_CONFLICT`.
    `fixed` keeps its in-stage contract by sharing the same close tail — one rule
    (`logic.close_plan`), so the §7.2 strict-equality marker, the
    `review-follow-up`/`approve-fix` label guard, refuse-to-reopen,
    `closing_body_repeats_status` and the post-close verification (exit 1 on a lost label or
    state) cannot drift between the two commands. A missing, empty or
    `Status: fixed`-prefixed body fails the close before any close action;
  - **it fails closed only where a close is pending**: one `close` call per recorded entry,
    never a batch and never a re-derived count, and a non-zero `close` exit fails the run
    (exit 1) naming the PR, the branch and the issue. A run that recorded no entry keeps
    D3's skip contract (no close, exit 0), and an empty run (`select` returned
    `EXIT_NONE_AVAILABLE` first) has nothing to close. A run that recorded an entry with no
    verified push — a `F5` skip, failure or absence — closes nothing and exits non-zero, so
    "reported fixed" without a push is unrepresentable rather than merely unlikely.
- Declared stage lists cover both halves (H3.3): `validate_stage_list` classifies `fix`'s `I7`
  and `F5` as **core** (removal, disable and reorder rules apply; neither is a loop id), so a
  declared `workflows.fix.stages` list must carry both — `[A1, I7, F5]` is the canonical
  shape, with the post-loop ids after every static core id in registry order, and the
  declared plan renders declared static entries, then the loop unchanged, then declared
  post-loop entries.
- `--dry-run` plans the tick **and** `F5` once each, in the final positions, and evaluates
  **no** evidence: it never withholds on green-ness, never ticks, never inspects the tree,
  never commits or pushes, and never withholds `F5` even where a real run would fail the
  fourth case above. An unresolvable target still shows the tick once, as the skip a real run
  would record. Each stage appears once per run — never per iteration — in `state.json`,
  `run.log` and the dry-run plan.
- Output artifacts: `closed_issues`, `latest_verdict`, `iterations`. Since 05-P1.2 each
  `closed_issues` entry also carries the absolute `closing_body` path the deferred close
  reads; since 05-B1.1 one entry per batch **issue**, so a single iteration can record N.

### 8.5 `aidw approve-followups --pr <n>`

```
preflight (PR exists; `gh` available)
  ◇  approve-followups                 show the open children; human confirms
  →  A1 approve-review-followups       (agent review-approver, fresh)
```

- Extracts the approval step that `aidw fix` performs at its entry, so a human can apply the
  GitHub decision without starting the fix loop.
- The prompt receives `$1=<pr>` and performs every write through the bundled
  `review_followup.py` script (adds `approve-fix`, removes `decision-pending` on open children;
  closed children are untouched). It carries the read-only approval postcondition (§10).
- Preflight only checks that `gh` is available and the PR exists; it does not require a
  particular branch or PR base.
- Output artifacts: the run's `pr` record and the `approve-followups` gate decision.

### 8.6 `aidw run` (the chain layer)

A **chain** is an ordered list of steps declared by the target repo in `<aidw_dir>/config.yaml`
under `chains:`, and a **step** is one whole workflow run, a human approval checkpoint, or a
repo-owned executable. AIDT ships the three step types and no chain at all; a target repo
defines its chains. The execution contract — the three step types with their execution model,
record and failure semantics, the typed token vocabulary, the chain record, the exit-code
table, the `--resume`/`--from <step-id>` rule, the gate-authority rule and the memoization
boundary — is **`docs/specs/chain-contract.md`**. `docs/specs/target-repo-config.md` owns the keys that
document describes; this section owns only the three invariants the chain layer must preserve,
because each was bought with a live failure and none may be re-decided inside a chain
definition.

- **I1 — exactly one gate a chain approves.** A chain may auto-approve `approve-followups` and
  nothing else by default; `approve-implementation-pr`, `approve-fix-pr` and
  `approve-task-prompt` keep normal `--yes`/`--gate-default`/interactive semantics, and a
  `--deny-gates approve-followups` still refuses the auto-approval because `deny` is checked
  before `skip` in §6. Widening that boundary is an explicit, reviewable config line
  (`allow_unattended_gates: true`, which `aidw doctor` warns about), never a chain-local
  decision. `docs/specs/chain-contract.md` §7.3 is the rule; §7.2 is the per-step policy that
  compiles into the workflows' existing sets.
- **I2 — a review that published nothing ends the chain at exit 0.** With no review-follow-up
  parent issue there is nothing to approve and nothing for the fixer to fix, so a chain that
  would run `fix` ends gracefully after that review instead of failing `fix`'s entry
  postcondition (exit 0, with the reason recorded). The end reads the same state `review`
  already records — never a second GitHub query — and an absent record keeps the pre-I2
  behaviour of running `fix`. Ending early also means the `approve-followups` auto-approval is
  never announced or recorded for a step that does not run.
- **H3.3 — exactly one roadmap tick per cycle.** `implement` runs `I7` in its static chain
  behind its own green-evidence condition (§8.2) and `fix` runs the same stage from its
  post-loop half behind its own convergence rule (§8.4), so a cycle whose implementation was
  already ticked ends with `fix`'s tick as H3.1's **`already` no-op** rather than a second
  claim — `already` is `succeeded` and leaves the file byte-identical, and nothing in the chain
  can untick. A cycle that ended before `implement`'s evidence was green leaves the box open for
  `fix` to tick, and one that `fix` stops early (a denied gate, `--max-iterations`, a failed
  stage) records why it ticked nothing rather than claiming completion. The chain layer adds no
  bookkeeping: each workflow owns its own tick outcome (`state.pr["roadmap_ticked"]` in `fix`),
  and exactly-once follows from the postcondition both share.

Nothing about stages moves: the stage registry, `workflows.<name>.stages`, the five workflow
signatures and every gate stay as they are. The chain layer only orders whole runs, so each
step keeps its own preflight, gates, state, resumability and worktree lock, the chain holds no
worktree lock, and a step's non-zero exit stops the chain and is returned unchanged (§14, and
`docs/specs/chain-contract.md` §10). No chain ships with AIDT: since 07-C7.1b retired them, the three
historical compositions (`task-to-pr`, `review-and-fix`, `prompt-to-fix`) exist only as entries
in `chains.example.yaml`, the copy-paste reference config nothing in `aidw/` reads.

### 8.7 `aidw assess` — merge readiness (**planned, not implemented**)

A **merge-readiness assessment** answers a question `review` deliberately does not: *may this
change merge without a human looking at it?* It is not a review, not a gate, and it never
merges. The contract — vocabulary, the three outcomes, the measured-signal inventory, the
digest budget, the judge's typed questions, the aggregation rule, the artifact schema, the
auto-approval chain shape and the rollout plan — is **`docs/specs/merge-readiness.md`**. Nothing is
implemented: the workflow, its one stage, its artifacts and its `assess:` config block are all
Phase 08 (`docs/tasks/`), and no `when=` token, config key, state field or stage id in this
section exists yet. This section owns only the three invariants the implementation must
preserve, because each is cheap to lose and expensive to discover.

- **A1 — an assessment never merges and never approves a gate by itself.** It emits one of
  `ready` / `needs_human` / `blocked` as *data*. What a chain may do with it is satisfy a
  precondition on a repo-owned merge `script` step, and the only lever that lets a chain
  auto-approve a publishing gate stays `allow_unattended_gates: true` (§6, §17 Z34). An
  assessment adds evidence to a decision a human already authorised in config; it never becomes
  a second authority.
- **A2 — the decision is deterministic Python over recorded evidence.** The model supplies
  probabilities, never the outcome: the decision rule is a pure function of measured signals,
  typed answers and a config policy, with a **measured** veto outranking any confidence
  (`min`, never a mean). An unavailable, refusing or unparseable judge yields `needs_human` —
  uncertainty is never escalated into a claim of defect — and absent evidence is never `ready`,
  the same rule §8.2's `I7` applies to the tick.
- **A3 — an assessment is keyed to the `verification` tree identity, and the explanation is
  downstream of the decision.** Every cited gate outcome must carry the assessed tree, so a
  re-push invalidates the assessment rather than inheriting it, and the narrative stage runs
  *after* the outcome is recorded, so no model text can change it. There is no assessment
  cache and no `--resume`.

### 8.8 `aidw preflight <phase> <epic> <task>` (**specified by 07-C8.4; not implemented**)

The planning preflight as a command of its own: it produces the committed report §8.1's
`require_preflight` rung reads, on a branch and behind a PR, so that report's amendments reach
the **base** branch before the task runs.

```text
preflight (shared ladder: config refusals, declared stage list, agent configs, declared
           stages — never a second copy, Z23(b); then the roadmap readers and the
           cited-spec gap check; fetch and refuse when the base branch is behind origin)
  → create the preflight worktree for the derived branch (Python-owned branch setup)
  → P0 preflight       (agent preflight)  writes
                        <implementation_results_dir>/<phase>-<task>/preflight-report.md inside
                        that worktree, and nowhere else
  → commit (Python, one commit): the report, the roadmap phase file, and every spec file the
                                 report's `## Coverage` dispositions cite
  → push the branch and open the PR — never a gate, never a merge
```

- **The branch is the task branch suffixed `-preflight`** — `repo.branch_pattern` formatted from
  the entry's ids and suffixed, derived rather than a second configurable pattern — so the human
  gets a tree to edit in and the task branch is never touched. Branch setup is §8.1's: a clean
  existing worktree is **reused**, a dirty one or a leftover branch with no worktree refuses
  **exit 4** printing §8.1's two copy-pasteable recovery commands. Why it is its own branch: the
  amendments must be on the base branch before `prompt` runs — that is what makes `P1`'s input
  settled, what keeps a task PR about the task, and what lets the next entry's preflight read the
  corrected spec; on the task branch the planning edits and the implementation would be one
  review and would be hidden from every later preflight until that task merged.
- **The ladder is shared, never copied.** `run_preflight` and its four rungs live in
  `aidw/workflows/ladder.py` (moved there unchanged out of `aidw/workflows/preflight.py`, whose
  name this workflow takes) and the roadmap and citation readers live in
  `aidw/workflows/citations.py`; `prompt` and this workflow import both, so a broken config, an
  invalid declared stage list, a load-time agent refusal, a missing spec section and a stale base
  refuse exactly as they do for the five (Z23(b)).
- **The report's contract is §8.1's, unchanged.** `P0` writes the entry's `preflight-report` —
  `<paths.implementation_results_dir>/<phase>-<task>/preflight-report.md`, never `preflight.md`
  (§17 Z80(e)) — and the report must satisfy `_preflight_report_gaps`' grammar: a bare
  `Verdict:` declaration in `READY` / `NEEDS A DECISION FIRST` / `BLOCKED`, numbered `### <n>.`
  decisions each carrying `Options:`, `Recommended default:`, a backticked `Pin:` and `Costs:`,
  and a `## Coverage` section last whose fragments reproduce the entry's `Done when` block byte
  for byte. The workflow and §8.1's rung read that one grammar, so a `READY` report the one
  producer can write is a `READY` report the other can validate. `P0` returns to the stage
  vocabulary as this workflow's only core stage (`STAGE_IDS`, and
  `docs/specs/workflow-stages.md`'s stage-id table) — the id 07-C8.3 retired, re-owned here.
- **Exit codes** are `0` success, `1` a failed stage, `2` a config/agent/stage-list refusal (or a
  missing prompt home), `3` a report that is not `READY` or a commit set that cannot be
  attributed to the report, and `4` the branch-setup refusals above. Every one lands instead of a
  PR; none merges.
- **The run ends at a committed, pushed branch with an open PR and nothing else.** No gate is
  added and no approval is recorded: the human checkpoint is the PR review, and a merge stays the
  delivery pipeline's (§1.2, `docs/specs/08-decisions.md` §17). A `gh` failure fails the run with
  the commit already made, so a re-run finds the work rather than a second copy of it.
- **The commit set is widened, not the committer** (§13): one commit carrying the report, the
  roadmap phase file and each spec file the report's own `## Coverage` dispositions cite; any
  other dirty path is refused **exit 3**, so AIDW never commits a path it cannot attribute to
  the report.
- **`--resume` re-validates and never re-invokes Pi.** After a human or an agent edits the
  report's decision answers and/or the cited spec and roadmap text, `--resume` re-reads the
  report, re-runs `_preflight_report_gaps` and the verdict read, and commits and pushes the same
  branch on `READY`, updating the PR; a verdict that is not `READY` leaves the worktree dirty and
  the run `blocked` at exit 3 naming the report and, for `BLOCKED`, the roadmap split the entry
  needs. A `READY` verdict additionally requires the report's decision answers to carry one entry
  per numbered decision — the `decision <n>` marker, the chosen option and a one-clause rationale
  — so a re-validated `READY` is never a report whose decisions nobody answered.
- **`--dry-run`** plans the stage and the branch-setup command and writes nothing at all (§9.4,
  Z14): no branch, no worktree, no run record, no report.
- **Chains do not dispatch it.** `aidw run` accepts no `workflow: preflight` step: a chain holds no
  step that waits for a merge, so a `preflight` step could only produce a guaranteed exit 2 at the
  next step. `aidw/chain_wiring.py` therefore stays a five-key map — six registry names, five
  chain-dispatchable (`docs/specs/chain-contract.md` §3.1).

---

