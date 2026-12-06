# Preflight — 08-MR1.1

- Verdict: NEEDS A DECISION FIRST
- Phase: 08
- Task: MR1.1
- Date: 2026-12-06T02:09:08Z
- Branch: 08-MR1.1-preflight
- Base commit: 40d2f86
- Focus: —
- Supersedes: — (first preflight for this task)
- Decision: A/A/B/A — rule form A, multi-tag B, missing-signal A, change-set A; recorded as §17 Z79 and applied, so the entry is READY on re-run.

**Why.** The entry is buildable in principle: `aidw/measure.py` and `tests/test_measure.py` do not
exist, no dependency or packaging change is needed, all six signal ids it promises are in the
contract's §4, and the fixture infrastructure its `Tests:` bullet names is real. What is not
buildable is the **taxonomy and the return contract around it**. `docs/specs/merge-readiness.md`
§5.1 mixes four different rule forms (directory prefixes, basename globs, suffix globs, `**`
globs), then says both "all matches are kept" and that `config` applies only when a path is "not
already `dependency`/`infra-ci`" — the exact case MR1.1's own test list requires. §4 also fixes
neither the shape of an unreadable change set nor whether the measured change set is the same
content set the `tree` identity hashes, and MR1.1's stated signature has nowhere for the
repo-extensible table that MR4.3 will feed it. Those are owner decisions, not implementation
details, because MR2.2 and MR4.3 pin the result by drift test. Two further defects are mechanical:
the "three git spawns" claim is arithmetically false, and the "reuse `git.changed_paths`' notion of
the change set" note contradicts the rename-aware read the same Done-when requires.

---

## 1. Findings

| # | Finding | Class | Evidence |
|---|---|---|---|
| F1 | The taxonomy's **rule form is undefined**. §5.1 mixes repo-relative directory prefixes (`docs/`, `tests/`, `k8s/`, `alembic/`), basename globs (`test_*`, `*_test.py`, `Dockerfile*`, `.env*`), suffix globs (`*.md`, `*.rst`), and `**` globs (`**/migrations/`, `**/routes/**`, `**/api/**`). MR1.1 calls the repo-extensible part a "prefix table", §12 and decision A4 say a repo may add "path prefixes", and the only matcher the toolkit owns is the prefix rule `path == prefix or path.startswith(prefix + "/")` (`verification._excluded`). No document says what matcher implements the table, whether `*` crosses `/`, whether `*.md` is basename-only, or how a repo prefix is combined with a toolkit glob. | Owner decision / spec silence | `docs/specs/merge-readiness.md:146-160` (rules), `:564`, `:569-570` (prefix-only extension); `docs/specs/08-decisions.md:118` Z39(d); `aidw/verification.py:199-200` (the only matcher); `aidw/git.py`/`aidw/*.py` contain no glob matcher (`grep -rn "fnmatch\|PurePath.match" aidw/` → nothing) |
| F2 | **Two settled clauses in §5.1 contradict each other.** `config`'s row says `*.yaml`, `*.yml`, `*.toml`, `*.ini`, `.env*` — "(not already `dependency`/`infra-ci`)". The paragraph immediately below says "A path may carry more than one tag; rules are evaluated in table order and **all matches are kept**." `pyproject.toml` is both `dependency` (`:155`) and `*.toml`, and `.github/workflows/ci.yaml` is both `infra-ci` (`:153`) and `*.yaml`. MR1.1's test list requires "a multi-tag path", so its expected tag set is exactly this undecided case. | Owner decision (contract self-contradiction) | `docs/specs/merge-readiness.md:156` vs `:159-160`; entry `docs/tasks/08 - Merge readiness.md:108` ("a path matching several rules keeps every tag") and `:110` ("including a multi-tag path") |
| F3 | **"the same three read-only `git` spawns `aidw.verification` already pays and no more" is false.** `verification.tree_identity` already pays three: `git rev-parse` and `git diff --no-renames --name-only` via `git.changed_paths`, plus `git ls-files --others` via `git.untracked_paths`. MR1.1 adds a `--numstat` read and a `--name-status` read, so a measurement that also produces the `tree` signal MR1.3 requires costs **five** read-only spawns, not three. The contract repeats the same arithmetic as if it covered the measurement. Nothing in the tree asserts three; a prompt that carries "no more than three" will either fail or push the implementer to reimplement the identity. | False premise (entry + contract §4) | `aidw/verification.py:128` (`changed_paths`), `:131` (`untracked_paths`); `aidw/git.py:144` (`rev_parse`), `:146` (`diff --no-renames --name-only`), `:154` (`ls-files`); `docs/specs/merge-readiness.md:94-95`, `:100` |
| F4 | **`measure`'s change set and the `tree` identity are two different reads, and the entry says they must be one.** §4 fixes `change`'s source as `git diff --numstat --find-renames <base>...HEAD` (merge-base, committed tree only), while `tree_identity` diffs `<base>` against the **working tree** and additionally hashes untracked non-ignored paths. The Notes then tell the implementer to "reuse `git.changed_paths`' base resolution rather than inventing a second notion of 'the change set'" — but `changed_paths` is deliberately `--no-renames` and untracked-blind (its docstring says a rename reports both paths), so it cannot be this change set at all. The reusable part is only `git.rev_parse`'s base check. A3 says the assessment is keyed to the `tree` identity, so the two notions must be reconciled or the digest describes content the citation does not name. | Owner decision + stale task text | `docs/specs/merge-readiness.md:100` vs `aidw/verification.py:8-11`, `:128-136`; `aidw/git.py:139-149`, `:152-155`; `docs/specs/04-workflows.md:834-838` (A3); entry `:111` |
| F5 | **"missing signals" has no defined shape.** §4 defines `None` only for `tree`. It does not say whether an unreadable change set makes `change`/`churn`/`purity`/`deleted_existing`/`tests_touched` `None`, omits them, or carries a `missing: [ids]` list — yet `decide` must be total over it, and two rules read those fields directly: `too_large` reads `change.files` and `destructive_untested` reads `tests_touched.additions`. `judge_unparseable` is defined as "an answer is missing", not "a measured signal is missing". | Owner decision / spec silence | `docs/specs/merge-readiness.md:99`, `:100-105`, `:243` (`tree_unknown`), `:247`, `:263`; entry `:108` |
| F6 | **The repo-extensible table has no seam in the stated signature.** MR1.1's Done-when fixes `measure_change(base, change_set)`, which accepts no rules; §12's `assess.classes` (MR4.3) must add prefixes to a class, so something must carry the repo's rules into the classifier. MR4.3 also forbids `aidw/target_config.py` importing a workflow module or `aidw/judge.py`, which means the taxonomy constants must live in a module the config layer may import and the measure phase must not import the config layer (a cycle). As written, MR1.1 would ship the default table with no injection point and MR4.3 would have to change MR1.1's signature. | Ordering / half-idiom (trap) | entry `:108` (signature), `:109` (constants + default rules); entry `:195`, `:197` (MR4.3 `assess.classes` and its no-import rule); `docs/specs/merge-readiness.md:563-570` |
| F7 | **`source` is an output tag but not a class, and MR2.2 will pin whichever constant MR1.1 exports.** §5.1's table has ten classes; `source` is a fallback for unmatched paths and appears in the artifact examples' `classes` arrays. §5.2 fixes `change_class`'s criteria as "the ten classes above". MR2.2 requires "`change_class`'s criteria are exactly the closed taxonomy from MR1.1, asserted equal to it". If MR1.1 exports one constant that includes the `source` fallback, MR2.2's choice set becomes eleven and contradicts §5.2 — silently, through an equality assertion, not a failing doc test. | Drift trap | `docs/specs/merge-readiness.md:144-160` (ten rows + fallback), `:166` ("the ten classes above"), `:196`, `:421`; entry `:109` ("the taxonomy constants"), `:145` (MR2.2 equality) |
| F8 | **The artifact has no slot for `tests_touched`.** §9.1's `signals.measured` example lists `change`, `churn`, `purity`, `deleted_existing`, `complexity`, `gates`, `review` — omitting `tests_touched` and `capped`, both §4 signal ids. MR3.2's Done-when requires "exactly the contract's §9.1 keys", so a signal MR1.1 is told to return has nowhere to land when the artifact is written. | Spec gap (later task, carriable) | `docs/specs/merge-readiness.md:99-109` vs `:424-426`; entry `:105` (MR1.1 returns `tests_touched`), `:168` (MR3.2 "exactly §9.1 keys") |

No **Blocker**: the only predecessor in the phase file, MR0.1, is ticked at
`docs/tasks/08 - Merge readiness.md:95`, and AIDW's own predecessor check agrees. No cited section
is missing. Every premise about the tree that the entry asserts is either verified below or is
F3/F4, both of which are text corrections the task can carry.

## 2. Premises verified (checked, held)

| # | Claim | Evidence |
|---|---|---|
| P1 | The roadmap parses: no id collapsed, format valid | `uv run python -c '…load_tasks…'` → `203 tasks, none collapsed`; `uv run aidw tasks --validate` → no output (exit 0) |
| P2 | The entry is the right one, unchecked, in the right phase file, with MR0.1 as its only predecessor | `uv run aidw tasks --show "08 MR1 MR1.1"` → `File: 08 - Merge readiness.md:107`; `[ ]`; `aidw tasks --phase 08` shows MR0.1 `[x]` at `:95` |
| P3 | No worktree, branch, prompt or results folder for this task already exists | `git branch -a --list "*08-MR1.1*"` → only `08-MR1.1-preflight`; no `/…/08-MR1.1` dir; `ls docs/task-prompts | grep 08` → empty; `ls -d docs/implementation-results/08-*` → none before this run |
| P4 | `aidw/measure.py` does not exist (nothing to modify in place, and no name collision) | `ls aidw/` has no `measure.py`; `grep -rn "measure_change\|aidw.measure"` → no hits outside the roadmap |
| P5 | `docs/specs/04-workflows.md` §8.7 exists, is the normative summary, and owns A1/A2/A3 | `:810` heading; `:812-820` scope; `:822-838` A1/A2/A3 |
| P6 | `docs/specs/07-quality.md` §15 exists and fixes the test discipline the entry cites: pytest only, `GIT_IDENTITY`, `--dry-run` seam, no real model, spawn cost measured | `:1` heading; `:5-9` (testpaths/new spawn measured), `:36-38` (dry-run seam), `:41` (no real Pi model) |
| P7 | `docs/specs/08-decisions.md` §17 exists; Z39 is the phase-08 row; the next free row is **Z79** | `:1` heading; `:118` Z39; `grep -o "^| Z[0-9]*"` max → `Z78` |
| P8 | `docs/specs/merge-readiness.md` exists, is marked planned, and holds §4/§4.1/§5.1/§5.2/§6/§12 | `:3-5` status; headings at `:92`, `:111`, `:142`, `:162`, `:236`, `:539` |
| P9 | §4 contains exactly the six ids the Done-when promises, with those spellings | `:100` `change`, `:101` `churn`, `:102` `purity`, `:103` `deleted_existing`, `:104` `classes`, `:105` `tests_touched` |
| P10 | §4.1's capability matrix exists and matches MR1.2/MR1.1's `precise`/`estimate`/`unsupported` | `:111-135`, especially `:124-128` |
| P11 | `aidw.verification` pays exactly three read-only git spawns | `aidw/verification.py:128` → `aidw/git.py:144` (`rev-parse`), `:146` (`diff --name-only`); `aidw/verification.py:131` → `aidw/git.py:154` (`ls-files --others`) |
| P12 | `git.changed_paths` returns `None` (never `[]`) for an unresolvable base, so the fail-closed direction is implementable | `aidw/git.py:140-145` |
| P13 | `tests/conftest.py:GIT_IDENTITY` exists and is applied to every repo the suite builds; tests must not `git config` per repo | `tests/conftest.py:35-40`; autouse session fixture `:70-79`; discipline stated `:75-97` |
| P14 | A new module needs no packaging change: `packages = ["aidw"]` ships it, and MR1.1 adds no dependency (so `uv.lock` stays untouched) | `pyproject.toml` `[tool.hatch.build.targets.wheel] packages = ["aidw"]`; `dependencies` unchanged (packaging, pyyaml, typer) |
| P15 | MR1.1 touches no stage, `when=` token, config key, prompt, agent or CI gate, so the five gates and their count are unchanged and no "Gate impact" line is owed | Scope of the entry `:107-111` (one new module + one new test module); `AGENTS.md` "Gates — run exactly these"; `docs/specs/workflow-stages.md:648-660` planned section + `:725-729` (outside the drift guard) |
| P16 | The `assess` planned doc section is deliberately unpinned, so MR1.1 must not move it | `docs/specs/workflow-stages.md:648`, `:659`, `:725-729`; MR4.2 owns the move (`docs/tasks/08 - Merge readiness.md:187`) |
| P17 | The entry's own citations resolve to real sections (`04-workflows.md §8.7`, `07-quality.md §15`, `08-decisions.md §17`) | headings above; AIDW's dry run reports "no cited-spec-section problems" |
| P18 | The phase's stated citation traps hold: `Design 3.4`/`3.5`/`3.11` do not exist (they are `EXTRACTION.md`'s), and this entry uses the file channel, not `Design N` | `docs/tasks/08 - Merge readiness.md:84-86`; entry `:107` cites files+sections only |

## 3. What AIDW's own preflight said

Command actually run:

```bash
uv run aidw prompt 08 MR1 MR1.1 --dry-run --no-fetch
```

Output (verbatim; exit 0):

```text
[dry-run] a real run requires the base branch `main` (currently `08-MR1.1-preflight`).
[dry-run] no incomplete predecessors in `08 - Merge readiness.md`.
[dry-run] no cited-spec-section problems for `MR1.1`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
stage:  preflight [succeeded] (planned) model=deepseek/deepseek-v4-pro
[dry-run] the preflight writes no report; a real run refuses exit 2 when its verdict is `NEEDS A DECISION FIRST`.
branch-setup (planned): worktree add -b 08-MR1.1 /Users/phil/software-projects/aidt-workspace/08-MR1.1 main
task:   Change-set facts from git: shape, churn, purity and the class taxonomy
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

`--no-fetch` was kept: this preflight did not question the freshness of `origin/main`, only the
entry. `origin/main` freshness is therefore unverified.

**Environment (this decides whether the real run refuses, and it will):**

- `git status --short` → empty (clean). Re-checked after every command in this pass; still empty.
- `git branch --show-current` → `08-MR1.1-preflight` — **not** the base `main`, so a real
  `aidw prompt` refuses at exit 4 on the base-branch check before doing anything.
- `git worktree list` → `bare.git`, `…/08-MR1.1-preflight` (this worktree, `40d2f86`),
  `…/main` (`40d2f86 [main]`). No `08-MR1.1` worktree and no `08-MR1.1` branch exist, so the
  planned `worktree add -b 08-MR1.1 … main` has a free branch and a free path.
- Resolved config is **not** the "no config yet" case the phase file records: the root
  `aidw.config.yaml` is a pointer (`aidw_dir: docs/aidw`) and `docs/aidw/config.yaml` is
  `schema_version: 2` with `chains:` and **no `paths:` block**. `uv run aidw doctor` reports
  `target config … docs/aidw/config.yaml (pointer) — schema version 2 (config)` and
  ``specs dir  `paths.specs_dir` unset; `Design N` resolves against the root design.md``.
  So `paths.roadmap_dir`/`task_prompts_dir`/`implementation_results_dir` are still the
  defaults, which is why every path above resolves.

## 4. Proposed entry replacement (proposal — do not apply)

The roadmap is `I7`'s file and its postcondition is a byte-exact single checkbox flip (Z13). Route:
`aidw run`'s update-roadmap stage, or the owner's own edit — **not** this preflight. Only the lines
that must change are shown; the headline is unchanged. The bracketed alternatives are pending the
answers in §10.

```markdown
- [ ] **MR1.1. Change-set facts from git: shape, churn, purity and the class taxonomy** (docs/specs/04-workflows.md §8.7, docs/specs/07-quality.md §15, docs/specs/08-decisions.md §17)
  - Done when: `aidw/measure.py` exposes a pure `measure_change(base, change_set)` returning the `change`, `churn`, `purity`, `deleted_existing`, `classes` and `tests_touched` signals of the contract's §4 with exactly those ids; per-file `add`/`delete` counts come from one `--numstat --find-renames` read and file status (added/modified/deleted/renamed) from one `--name-status -M` read, both over the contract's `<base>...HEAD` range, so the measurement adds **two** read-only `git` spawns to the three `aidw.verification.tree_identity` already pays for the `tree` signal — five per assessment, and no more; `purity` is `true` only when no pre-existing line was modified or deleted (renames excluded, because a rename is not a deletion); `classes` is computed from the closed taxonomy's path table, whose rules are [the contract's fixed matcher — see the §17 row], with a repo-extensible prefix table and every unmatched path tagging `source`, and `source` is a fallback tag, not an eleventh class; [a path matching several rules keeps every tag — or the `config` exclusion wins, per the §17 row]; a change set that cannot be read yields [the contract's missing-signal shape — see the §17 row] rather than an exception or a zero. Five gates green.
  - Deliverable: `aidw/measure.py` (new), the taxonomy constants (`CLASSES` = §5.1's ten rows, the path rules, and the `source` fallback) and their default path rules, the pure path classifier with an injectable repo-rules argument, and the tests below.
  - Tests: a new `tests/test_measure.py` — one case per path rule (seven rules: `docs`, `test-only`, `infra-ci`, `db-migration`, `dependency`, `config`, `api-contract`; `additive`/`bugfix`/`refactor` are judge-only and have no path rule), the fallback-to-`source` case, the multi-tag case named explicitly, purity across the four shapes (new file, pure insertion, modification, rename-only), `deleted_existing` excluding renames, `"source" not in CLASSES`, and a fixture repo built with `tests/conftest.py:GIT_IDENTITY`.
  - Notes: Match `aidw/verification.py`'s discipline — pure where it can be, one documented git read where it cannot, and never a silent default. Reuse `git.rev_parse` for the base check (the check `git.changed_paths` performs); do **not** make `git.changed_paths` the change set — it is deliberately `--no-renames` and untracked-blind, and this measurement needs rename detection. Do not add a `git` spawn to a hot path without measuring: the suite is dominated by them.
```

## 5. Proposed amendments (offer, do not apply)

1. **`docs/specs/merge-readiness.md` §4, line 95** — the arithmetic is wrong for the measurement:

   > Replace: `as `aidw.verification`: three read-only `git` spawns per assessment, no network.`
   > With: `as `aidw.verification`: three read-only `git` spawns for the tree identity, plus the two diff reads below — five per assessment, no network.`

2. **`docs/specs/merge-readiness.md` §5.1, after line 160** — the matcher, the precedence rule and
   the status of `source` are not stated. Proposed text (pending §10 Q1/Q2):

   > **Rule matching.** A rule is a repo-relative *prefix* or a *glob* over the repo-relative path;
   > the table above is the complete toolkit default set. A repo may only **add prefix rules**
   > (`assess.classes`); a configured glob is an `ERROR`, because the toolkit's contract for a
   > repo-declared path set is prefixes (`when_paths`, Z11/Z12) and a glob that silently never
   > matches is the failure Z12(a) records. All rules are evaluated and every matching class is
   > kept, **except** that `config` is applied only when no other class matched: a lockfile is
   > `dependency` (not also `config`) and a file under `.github/` is `infra-ci` (not also `config`).
   > `source` is the fallback tag for an unmatched path and is **not** a member of the closed class
   > set: `change_class`'s criteria are the ten classes, and `allowed_classes` draws from those ten.

3. **`docs/specs/08-decisions.md` §17 — new row `Z79`** (next free; `Z78` is the last). It records
   MR1.1's measure-phase choices the contract left open: the rule form and its matcher, the
   multi-tag precedence, `source` as a fallback tag rather than a class, the missing-signal shape,
   and the change-set/identity relation. The row must carry the "Gate impact: none" line — no stage
   id, `when=` token, config key, prompt, agent id or CI gate moves — and must cite
   `docs/specs/merge-readiness.md` §5.1/§4 and `aidw/measure.py`.

4. **`docs/specs/merge-readiness.md` §9.1 — later task (MR3.2), not this one.** The example
   `signals.measured` block must enumerate `tests_touched` and `capped` if MR3.2 is to write
   "exactly the contract's §9.1 keys"; flag it in MR3.2's prompt rather than amending here.

5. **`docs/tasks/08 - Merge readiness.md` `Tests:` bullet** — "one case per taxonomy rule" is not
   enumerable as written (ten classes, three of them judge-only). The replacement above enumerates
   the seven path rules, the fallback and the multi-tag case.

## 6. What the task prompt must carry

- **Spawn arithmetic.** Say plainly: `tree_identity` is three spawns (`verification.py:128`, `:131`
  → `git.py:144`, `:146`, `:154`); the measurement adds two; the assessment total is five. Do not
  write a test asserting three, and do not reimplement the identity to reach it — MR1.3 cites
  `verification.tree_identity` as the `tree` signal, so a second identity definition would break
  the citation rule (A3, contract §7).
- **Base resolution, not change-set reuse.** Call `git.rev_parse` for the fail-closed base check.
  `git.changed_paths` must not be the change set: its docstring (`git.py:139-142`) states renames
  are deliberately reported as delete+add, and it does not see untracked paths.
- **`source` is a tag, not a class.** Export two constants — `CLASSES` (the ten §5.1 rows) and a
  separate fallback constant — assert `"source" not in CLASSES` and `len(CLASSES) == 10`, and tell
  MR2.2 to pin `change_class`'s criteria to `CLASSES`. One constant containing `source` turns
  MR2.2's equality assertion into eleven choices and contradicts §5.2:166.
- **`additive`/`bugfix`/`refactor` have no path rule** (§5.1:148-150) and must not appear in the
  prefix table; the table has seven rows, not ten.
- **The classifier needs an injection point.** `measure_change(base, change_set)` is pure and takes
  no rules; expose a pure classifier that accepts a repo-rules mapping (e.g.
  `classify_paths(paths, rules=None)` or an additive `rules=` keyword) so MR4.3 can inject
  `assess.classes` without `aidw/measure.py` importing `aidw/target_config.py` — MR4.3 forbids the
  config layer importing a workflow module or `judge`, and measure→target_config would cycle.
- **Rename mechanics.** Parse `--name-status -M` for `R<score>\told\tnew` and join it to numstat's
  rename notation (`old => new`, brace-shortened `dir/{a => b}/f`); both reads need `-z`-style
  parsing discipline (paths may contain whitespace; `git._split_nul` is the house pattern). A path
  whose status letter is `R` is excluded from `purity` and `deleted_existing` entirely — including
  a rename that also edits lines, which is the contract's stated choice, not a bug to fix.
- **`purity` is computed from deletions, not from status.** A pure insertion into an existing file
  has status `M` and is still pure; `deletions == 0` is the test. `deleted_existing` counts removed
  lines only in files that existed at the base commit, renames excluded.
- **`tests_touched` is derived from the measured `classes`** (`test-only`), not from a second path
  scan; its shape is `{bool, additions, deletions}` (contract §4:105).
- **Non-goals (do not build these here):** `tree` (MR1.3), `complexity`/`complexity_delta` (MR1.2),
  `build_digest`/`capped` (MR1.4), `decide`/`Assessment` (MR3.1), the `assess:` config key or
  schema bump (MR4.3), the stage or `runs show` registration (MR4.2), any prompt or agent config.
- **Gate impact is none.** No stage id, `when=` token, config key, JSON-schema node, prompt,
  agent id, checker or CI gate moves; `uv.lock` is untouched; `pyproject.toml` is untouched
  (`packages = ["aidw"]` ships the new module). Do not touch `docs/specs/workflow-stages.md` — its
  planned `assess` section is deliberately unpinned and MR4.2 owns the move.
- **Tests and fixtures.** Use a real `git init`/commit repo under `tmp_path`; `GIT_IDENTITY` is
  applied by the autouse session fixture (`conftest.py:70-79`), so no per-repo `git config` and no
  new identity helper. Keep the number of spawns per test small; the suite is git-spawn dominated
  (`07-quality.md:14-19`).

## 7. What I did not check

- **No gate command was run.** `uv sync --frozen`, `pytest`, `aidw agents validate --strict` and
  `aidw prompts check` were **not** executed, so "five gates green" for the current tree is
  unverified by this pass. `uv run aidw doctor` was run once, for provenance (26 checks, 0 failed,
  1 warning: missing `.mcp.json`) — not as a health claim about the task.
- **No real Pi invocation, no `aidw run`, no `aidw exec`.** Only `aidw prompt --dry-run`.
- **`origin/main` freshness** was deliberately not checked (`--no-fetch`); base drift is unverified.
- **The later epics were read for ordering only, not verified:** MR2 (Decisions API), MR3 (decision
  rule/artifacts), MR4 (workflow/config/doctor), MR5 (explanation), MR6 (chain/calibration). Claims
  those tasks make about `PR-1`, `aidw/judge.py`, `state.assessment` and `assess:` are unverified.
- **`docs/specs/merge-readiness.md` §10–§11** were read only in part (the chain shape's opening and
  the tail of the calibration text); §1–§9, §12, §13–§15 were read in full. No finding above
  rests on §11.
- **`docs/specs/aidw-config.schema.json` and `docs/specs/target-repo-config.md`** were not opened —
  MR1.1 adds no config key, so no drift check applies to it.
- **Prompt classification (`docs/migration/prompt-classification.md`)** was not consulted — MR1.1
  edits no prompt.
- **Live GitHub state** (PRs, reviews, branches) was not read; nothing in this entry needs it.
- No focus argument was supplied, so nothing was excluded by one.

---

## Decision

- Date: 2026-12-06
- Owner: the task owner, in the run that produced this report ("I accept the recommendations")
- Recorded: `docs/specs/08-decisions.md` §17 **Z79**

**Chosen.** All four recommendations, as written in §10: Q1 **A** (two rule kinds — prefix and
glob — with repo additions validated as prefixes and a configured glob an `ERROR`); Q2 **B**
(`config` applies only when no other class matched); Q3 **A** (an unreadable change set makes the
derived signals `None`, and `decide` maps that to the existing `tree_unknown` veto); Q4 **A**
(the measured change set is the PR diff `<base>...HEAD`, tracked only, and `tree` stays
`verification.tree_identity`).

**Rejected.** Q1 B/C (prefix-only rules cannot express `**/api/**`; reusing `verification._excluded`
verbatim leaves `*.md`/`test_*`/`.env*`/`*.sql`/`openapi*.y*ml` unimplementable). Q2 A (the
literal all-matches reading makes `config` near-universal and deletes the more specific
parenthetical). Q3 B (a `missing: [ids]` list mapped to `needs_human` reverses `tree_unknown`'s
direction and opens a reason code outside §6.2's closed vocabulary). Q4 B (measuring the working
tree plus untracked paths adds a spawn and reports on files the PR does not contain).

**Why.** F1/F2 are the contract's own gap and self-contradiction; F3/F4 are the spawn arithmetic
and the identity/change-set relation; F5/F6/F7 are the return contract that MR2.2's and MR4.3's
equality pins would otherwise freeze by accident. Each recommendation follows the reading the
contract already implies — §5.1's table as written, §6.1's `tree_unknown` veto, §4's
`<base>...HEAD` — and the repo-extension form is the only place a prior decision constrained the
answer (Z11/Z12, and Z12(a)'s "a glob entry would never match").

**Applied in this change.**

- `docs/specs/merge-readiness.md` §4 — the spawn sentence now reads three for the identity plus
  two for the measurement, five per assessment.
- `docs/specs/merge-readiness.md` §5.1 — the `config`-only-when-unmatched exception, `source` as
  a fallback tag and not a member of the closed class set, and the new **Rule matching (decision
  Z79)** paragraph (prefix or glob; repo additions prefix-only; a configured glob is an `ERROR`).
- `docs/specs/08-decisions.md` §17 — new row **Z79** recording (a)–(e) with their rejected
  alternatives and "Gate impact: none".
- `docs/tasks/08 - Merge readiness.md` — MR1.1's Done-when, Deliverable, Tests and Notes replaced
  with the accepted rule set (`<base>...HEAD`, five spawns, `CLASSES` plus the `source` fallback,
  the `config` exception, `None` missing signals, and the seven path rules enumerated in the test
  list), and MR3.2's Notes now flag §9.1's missing `tests_touched`/`capped` keys.
- This file — the `- Decision:` line above and this section.

**Not changed, deliberately.** `docs/specs/merge-readiness.md` §9.1 was not enumerated: this
report's proposal 4 routes that to MR3.2's own PR, and MR3.2's Notes now carries the flag. No
code, test, prompt or roadmap checkbox was touched: MR1.1 remains `[ ]`.

**What clears the verdict.** Land the amendment (the two contract edits plus Z79) and the entry
correction. The entry is then **READY**: F1–F5 have a stated answer, F6/F7 are carried as
prompt-fixed decisions in the entry's Notes and Deliverable, and F3/F4/F8 are text corrections
that no longer contradict the tree.
