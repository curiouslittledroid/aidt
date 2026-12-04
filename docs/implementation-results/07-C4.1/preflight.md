# Preflight — 07-C4.1

- Verdict: READY WITH NOTES
- Phase: 07
- Task: C4.1
- Date: 2026-12-04T01:52:34Z
- Branch: 07-C4.1-preflight
- Base commit: 8b6a26d
- Focus: —
- Supersedes: — (first preflight for this entry)
- Decision: apply all proposals (owner, 2026-12-04) — landed in `00666ae`, report committed in `10f9756`, PR #216; the verdict above describes the pre-edit tree and its notes are now carried in the entry.

## 1. Verdict and why

**READY WITH NOTES.** Every premise the entry makes about the code it builds on holds, AIDW's own
preflight is clean, and the entry's field list is a strict subset of what `docs/chain-contract.md`
§8 already fixes — so C4.1 is buildable now, at this point in the roadmap, without inventing a
mechanism. What it carries into the prompt are four traps the entry text does not name: the
record's `schema_version` must not reuse `state.SCHEMA_VERSION` (a later chain-schema bump would
make every existing `state.json` unloadable, `aidw/state.py:672`); `state_write_lock` hardcodes
`state.json.lock` (`:50`, `:340`), so "reusing the same lock convention" needs a decision; the
chain run id has no specified grammar while `latest_for_branch`'s `matches[-1]` (`:701`) depends on
one; and three clauses of the Done-when ("before its first step", "updated after each step",
"`--dry-run` writes no chain record") have **no producer at C4.1 at all** — there is no engine yet,
so `aidw run <chain> --dry-run` refuses at exit 2 naming C4.2 (`aidw/cli.py:1223-1230`) and the
Tests row's "dry-run creates nothing" can only be a state-layer property. Two entry defects are
mechanical: the cited sections `Design 9.1`/`9.2` do not mention the chain record at all (the
authority is `docs/chain-contract.md` §8 and `design.md` §17 Z29), and the Deliverable omits the
§17 row this repo's own `aidw/conventions.md` mandates. No owner decision is outstanding; the
proposals in §5 and §6 are mechanical.

## 2. Findings

| # | Class | Finding | Evidence | Severity |
|---|---|---|---|---|
| F1 | **Citation gap** (under-cited, not dangling) | The headline cites `Design 9.1, Design 9.2, Design 17`, but §9.1's layout tree has **only** `runs/` and `locks/`, and §9.2 is the `state.json` schema: neither names `chains/`, `chain.json` or a per-step row. The record's authority is `docs/chain-contract.md` §8 (a document C1.1 created and which exists now) plus `design.md` §17 Z29. AIDW's preflight cannot catch this — both cited sections exist and are non-empty, so it reports "no cited-spec-section problems". | `design.md:1388-1407` (tree: `runs/` + `locks/`); `design.md:1433` (§9.2 `state.json`); `docs/chain-contract.md:335-353`; `design.md:2292` (Z29) | Note (mechanical: add the citation) |
| F2 | **Entry's field list omits two required fields** | Contract §8 requires the record to carry **the chain run id** and, per step, **the gate decision or skip reason where a step recorded one**. The Done-when lists the chain name and the resolved inputs but not the id, and no gate/skip column. The gate/skip column is C5.1's and C5.2's to fill (so C4.1 need only leave an additive, `None`-defaulted seat), but the **chain run id** is C6.1's mismatch check input ("the record's chain/inputs do not match the invocation") and must be in the payload from day one. | `docs/chain-contract.md:341`, `:344-345`; `docs/chain-contract.md:359-361` (§9); `docs/tasks/07 - Configurable chains.md:207-210` (C6.1) | Note |
| F3 | **Done-when clauses whose producer is a later task** | Three clauses cannot be exercised at C4.1: "before its first step", "the row is updated after each step", and "`--dry-run` writes no chain record and creates no directory". There is no engine: a declared chain with parsed inputs refuses exit 2 naming C4.2 **for `--dry-run` too**, and no production code calls any chain-state function. The Tests row's "dry-run creates nothing" must therefore be a state-layer property — a `planned_chain_run` analogue of `planned_run` that writes nothing. | `aidw/cli.py:1223-1230`; `aidw/state.py:583-618` (`planned_run`); `design.md:1734-1743` (Z14's dry-run rule and `planned_run`); `grep -n "create_chain\|chains_root\|save_chain\|load_chain" aidw/` → no match | Carry into the prompt (not a defect: §9.4's rule and `planned_run` supply the mechanism) |
| F4 | **Trap: schema-version namespace** | If the chain record reuses `state.SCHEMA_VERSION`, a later chain-record bump (C6.1's attempt history is the obvious candidate) would make **every existing `state.json` unloadable**, because `load` refuses `!=` rather than `>`. The record needs its own constant. | `aidw/state.py:47` (`SCHEMA_VERSION = 1`), `:668-678` (`version != SCHEMA_VERSION` → `ValueError`); `design.md:1510` (the additive-at-the-same-version precedent) | Carry (prompt-fixed decision) |
| F5 | **Trap: which lock file** | "under the state lock" / "reusing the same lock convention" is not nameable in code as written: `state_write_lock(directory)` is generic but `state_lock_path` hardcodes `state.json.lock`. Reused verbatim, `chains/<id>/` gets a `state.json.lock` beside a `chain.json` that does not exist. Either name it deliberately or widen the helper with a keyword default that leaves `save` byte-identical. | `aidw/state.py:50` (`STATE_LOCK_FILENAME`), `:340-348`, `:360-402`; `design.md:1425-1431` (§9.1's three-way non-conflation) | Carry (prompt-fixed decision) |
| F6 | **Spec silence: the chain run id grammar** | `<chain-run-id>` has no specified shape anywhere (contract, Z29 and the phase-07 vocabulary table all use the placeholder only). `new_run_id` already produces the repo's one grammar `<utc-stamp>-<label>-<workflow>`, and `latest_for_branch`'s `matches[-1]` depends on that leading stamp for chronological order — so an id minted any other way silently breaks "the newest record" selection that C6.1's `--resume` will need. | `aidw/state.py:105-122` (`new_run_id`), `:701-703` (`latest_for_branch`); `tests/test_runs.py:135-146` (grammar pinned for `runs`); `docs/chain-contract.md:337` | Carry (prompt-fixed decision) |
| F7 | **Premise partially false: "never committed"** | True in this repo's layout (the state root is outside every worktree) but not by construction: `.gitignore` ignores `runs/` and has no `chains/` or `.aidw/` entry, while the single-checkout fallback resolves the state root **inside** the working tree (`<root>/.aidw/state/<repo_slug>`), where a `chains/` directory would be picked up by `git add -A` and `runs/` would not. | `.gitignore:3-8`; `aidw/paths.py:585-602` (the in-tree fallback documented), `:648-656`; verified `uv run aidw config show` → `state root: /Users/phil/software-projects/aidt-workspace/.aidw/state/curiouslittledroid-aidt (workspace)` | Note (one `.gitignore` line, or state the layout assumption) |
| F8 | **Deliverable omits the §17 row** | `aidw/conventions.md` requires one §17 row per resolved decision and "the rationale for every choice the spec left open"; the sibling C3.2 lists `design.md` §17 in its Deliverable for exactly that. C4.1 leaves at least four choices open (F4, F5, F6, plus the record's JSON key spellings, which no document fixes). Next free id is **Z49** (highest existing row is Z48); `tests/test_design_doc.py` pins rows by task id, never by `Z` number, and only asserts id uniqueness. | `aidw/conventions.md:15`; `design.md:2310` (Z47, the worked example); `docs/tasks/07 - Configurable chains.md:158`; `grep -o "^\| Z[0-9]*" design.md \| tail -1` → `Z48` | Note (mechanical) |
| F9 | **No "Gate impact:" line — and none is owed** | H10's triggers are a checker, status vocabulary, `when=` token, config key, prompt inventory or CI gate. C4.1 moves none: `docs/schema/aidw-config.schema.json` is the *config* schema (the record is state, not config), no stage id or prompt moves, no dependency is added (`aidw/state.py` already imports `json`, `dataclasses`, `pathlib`, `tempfile`, `os`, `fcntl`), and the record's five statuses are Z29's, not new vocabulary. A one-line parity note with C3.1/C3.2 is still worth carrying. | `design.md:2239` (H10); `aidw/state.py:32-45` (imports); `docs/schema/` contains only `aidw-config.schema.json` | Not a defect |

## 3. Premises verified

| Premise (from the entry, its Done-when or its Notes) | Result | Evidence |
|---|---|---|
| The state root is `<state root>/<repo-slug>`, so `chains/` is a sibling of `runs/` | verified | `aidw/paths.py:624` (`state_root: Path`), `:652` (`state_root = (base / repo_slug)`) |
| `runs/` is derived at each call site, so no central helper changes for `chains/` | verified | `aidw/cli.py:1569`, `:1701`, `:1861` (`state_root / "runs"`); `aidw/state.py:326-327` (`run_dir(runs_root, run_id)`) |
| `create_run` / `save` / `load` exist, so "beside `create_run`/`save`/`load`" is literal | verified | `aidw/state.py:553`, `:621`, `:668` |
| "reusing the same lock convention" is feasible: one generic flock helper exists | verified (with F5) | `aidw/state.py:360-402` takes only `directory`; `:50`/`:340` hardcode the filename |
| The publish idiom to mirror is fsync + `os.replace` **in the record's own directory** | verified | `aidw/state.py:404-431`; `:433-450` (`_fsync_directory`) |
| No chain-record code exists yet — the artifact is genuinely new | verified | `grep -rn "create_chain\|chains_root\|save_chain\|load_chain" aidw/ tests/` → no source match |
| No chain engine exists, so `--dry-run` has no chain path to write from | verified | `aidw/cli.py:1223-1230` (`"executing a declared chain needs C4.2 (07-C4.2); nothing was run"`, reached for `--dry-run` too) |
| `tests/test_lock.py` exists and is green; `tests/test_runs.py` is green | verified | `uv run --frozen pytest tests/test_lock.py tests/test_runs.py -q -n0` → `.............                                                              [100%]` (13 tests, 0 failed) |
| `tests/test_chain_state.py` does not exist (the Tests row declares it "new") | verified | `ls tests/test_chain_state.py` → No such file or directory |
| No test pins the exact children of the state root, so `chains/` cannot break one | verified | `tests/test_lock.py:167-190` asserts only `{path.parent for path in paths.values()} == {state_root / "locks"}` |
| `docs/chain-contract.md` §8 and §9 exist with the headings Z29 cites | verified | `docs/chain-contract.md:335` (`## 8. The chain record`), `:355` (`## 9. --resume and --from <step-id>`); `tests/test_design_doc.py:534` pins `chains/<chain-run-id>/chain.json` |
| Z29 is the §17 row that carries the whole record contract | verified | `design.md:2292` |
| The record's status set is already settled (five values) and is not new vocabulary | verified | `docs/chain-contract.md:343`; `aidw/state.py:63-79` (`RUNNING`/`SUCCEEDED`/`FAILED`/`PLANNED`/`SKIPPED` exist; `BLOCKED`/`ABORTED` are the run's own) |
| No config key is involved, so `docs/target-repo-config.md` and the config schema stay put | verified | `docs/schema/` holds only `aidw-config.schema.json`; no `chains:` key change in the Deliverable |
| `uv.lock` is untouched (no new dependency) | verified | `aidw/state.py:32-45` already imports `fcntl`, `json`, `os`, `re`, `tempfile`, `time`, `dataclasses`, `datetime`, `pathlib`, `typing` |
| The two documents the entry must obey agree: contract §8's field list ⊆ Z29's text | verified | `docs/chain-contract.md:341-347` vs `design.md:2292` — identical fields, Z29 adds the resume/append rule |
| The record is machine-local *in this repo's layout* | verified | `uv run aidw config show` → `state root: /Users/phil/software-projects/aidt-workspace/.aidw/state/curiouslittledroid-aidt`, outside every listed worktree |
| No AIDW stage, prompt or inventory reads or writes `preflight.md`; nothing in `prompts/` names it | verified | `grep -rn "preflight" aidw/inventory.py` → unrelated (`REQUIRED_PROMPTS` has no such entry) |

## 4. What AIDW's own preflight said

`uv run aidw prompt 07 C4 C4.1 --dry-run --no-fetch` → exit 0, verbatim:

```text
[dry-run] a real run requires the base branch `main` (currently `07-C4.1-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C4.1`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
branch-setup (planned): worktree add -b 07-C4.1 /Users/phil/software-projects/aidt-workspace/07-C4.1 main
task:   Add the chain record artifact
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

Exit 0, so none of the three refusal classes fires (4 = predecessor/base, 3 = cited spec, 2 =
config/agent/stage list). The `--dry-run` evaluated the same predecessor and cited-spec checks a
real run refuses on, created no run state, and invoked no Pi.

Supporting reads, verbatim outcomes:

- `uv run aidw tasks --validate` → no output, exit 0 (no format errors).
- Parser guard → `198 tasks, none collapsed`.
- `uv run aidw tasks --phase 07` → C1.1, C2.1, C2.2, C3.1, C3.2, C3.3, C3.4 all `[x]`; C4.1 is the
  first `[ ]`. No *earlier* entry in the phase file is unticked, so the enforced ordering rule is
  satisfied. (`docs/tasks/07 - Configurable chains.md:156`)
- No `docs/task-prompts/07-C4.1-prompt.md` and no `docs/implementation-results/07-C4.1/` before this
  run, so the `[ ]` is real — this is a future task, not a stale tick.

### Environment (decides whether a real run starts, not anything about the task)

- `git status --short` → empty at the start of this run; still empty after it (this file is the
  only output and is untracked, deliberately). Nothing to preserve.
- `git branch --show-current` → `07-C4.1-preflight` (not `main`). A real `aidw prompt` refuses from
  a non-base branch with exit 4; the dry run only warns. That is why the header's branch is this one.
- `git worktree list` → `bare.git` (bare) @ —, `07-C4.1-preflight` @ 8b6a26d,
  `main` @ 8b6a26d. No leftover `07-C4.1` worktree.
- `git branch --list '07-*'` → `* 07-C4.1-preflight` only. **No `07-C4.1` branch yet**, so the
  planned `worktree add -b 07-C4.1 …` creates rather than reuses one.
- No `aidw.config.yaml` (and no `aidw/config.yaml`) → toolkit defaults: `paths.roadmap_dir` =
  `docs/tasks`, `paths.task_prompts_dir` = `docs/task-prompts`, and `Design N` = §N of the root
  `design.md` (no `paths.specs_dir`).

## 5. Proposed entry replacement

**Proposal only — not applied.** `docs/tasks/*.md` is `I7`'s file (Z13, `aidw/conventions.md`); its
postcondition is a byte-exact single checkbox flip. Route it through `aidw run`'s update-roadmap
stage, or let the owner edit it.

Entry is `docs/tasks/07 - Configurable chains.md:156`, Done-when `:157`, Deliverable `:158`,
Tests `:159`, Notes `:160`.

**Headline — cite the authority as well** (F1). Current:

```text
- [ ] **C4.1. Add the chain record artifact** (Design 9.1, Design 9.2, Design 17)
```

Proposed:

```text
- [ ] **C4.1. Add the chain record artifact** (Design 9.1, Design 9.2, Design 17, docs/chain-contract.md §8)
```

**Done-when — two clauses** (F2), leaving every other clause byte-identical:

```text
... before its first step, with a schema version, the chain name, the chain run id, the resolved inputs, ...
```

(replaces "the chain name, the resolved inputs"; the id is `docs/chain-contract.md:341`, and the
path's `<chain-run-id>` alone does not put it in the payload)

```text
... and the resolved `args`, with a seat for the gate decision or skip reason a later step type records (additive, `null` until C5.1/C5.2);
```

(appends to the per-step field list; `docs/chain-contract.md:344-345`)

Optional, purely to stop a reader expecting the impossible (F3) — append after "…creates no
directory;":

```text
... ; the record's planned form (`create_chain_run`'s no-write sibling, per `state.planned_run` and design §9.4) writes nothing and creates no directory, and the end-to-end `--dry-run` assertion belongs to C4.2's engine;
```

**Deliverable — add the §17 row** (F8). Current tail: "…and reusing the same lock convention), and
the tests below." Proposed tail:

```text
… and reusing the same lock convention), `design.md` §17 (the row recording the record's schema, its own schema-version constant and the chain run id's grammar), and the tests below.
```

**Notes — append three sentences** (F4, F5, F6, F7):

```text
- The record's `schema_version` is its **own** constant, never `state.SCHEMA_VERSION`: `load` refuses
  `!=` (`aidw/state.py:672`), so a later chain-record bump must not be able to invalidate every
  `state.json`. The lock is `<chain dir>/chain.json.lock` by the `state.json.lock` convention
  (`aidw/state.py:50`), which means either widening `state_write_lock` with a keyword default or
  recording why the name stays. The chain run id reuses `new_run_id` (`aidw/state.py:105`) so the
  leading `<utc-stamp>` keeps `latest_for_branch`-style newest-record selection working for C6.1.
  "Never committed" is the bare+sibling layout's property, not a `.gitignore` guarantee: `runs/` is
  ignored and `chains/` is not (`.gitignore:4`), and the single-checkout fallback puts the state root
  inside the working tree (`aidw/paths.py:585-602`).
```

Optional (parity with C3.1/C3.2, not owed by H10 — F9):

```text
  - Gate impact (H10): no stage id, `when=` token, config key, prompt, agent id or CI gate moves;
    `docs/schema/aidw-config.schema.json` is the config schema and stays untouched, no drift-checked
    document moves, and `uv.lock` is untouched. `tests/test_chain_state.py` is new; no existing suite
    is re-baselined.
```

## 6. Proposed amendment text

No spec is **wrong** here, so nothing must be amended to make the entry buildable. Two offers, both
**proposals only**:

**(a) One optional sentence to `docs/chain-contract.md` §8** (after the three bullets at `:341-347`),
so the record's JSON key spellings have a stated home instead of being inferable only from the code:

```text
The record's JSON key spellings are the implementation's, recorded in `design.md` §17 (07-C4.1)
rather than fixed here: this section fixes *what* the record carries, §17 fixes how it is spelled
and why. A key this section does not name may be added additively (`null` when absent) at the same
`schema_version`; a key it names may not be renamed without a version bump.
```

**(b) A `design.md` §17 row the task owes** (F8), appended as the next free id — **Z49** as of this
tree (`Z48` is the highest existing row). Skeleton, to be completed by the implementation:

```text
| Z49 | **The chain record's schema, its own version and its id grammar** (07-C4.1; design §§9.1, 9.2, 17; `docs/chain-contract.md` §8 The chain record; `aidw/state.py`, `tests/test_chain_state.py`). …records the JSON key spellings, the separate `CHAIN_SCHEMA_VERSION` constant and why it is not `state.SCHEMA_VERSION` (`aidw/state.py:672` refuses `!=`), the lock file name, the `new_run_id`-derived chain run id, and the `planned_chain_run` no-write sibling. **Prompt-fixed decisions**, recorded here because the spec fixed only the shape: … Gate impact (H10): none — no checker, status vocabulary, `when=` token, config key, prompt inventory or CI gate moves. |
```

`tests/test_design_doc.py` pins §17 rows **by task id, never by `Z` number**, and only asserts id
uniqueness, so appending is safe; do not hardcode `Z49` in the roadmap.

## 7. What the prompt must carry

Traps and prompt-fixed decisions discovered above — phrased to paste into the task prompt's own
sections:

1. **The record's authority is `docs/chain-contract.md` §8 and `design.md` §17 Z29, not §9.1/§9.2.**
   §9.1 supplies the state-root path and the three-way lock non-conflation; §9.2 supplies the
   additive-field discipline and the `!=` version refusal. The field list is §8's.
2. **Own schema constant.** `CHAIN_SCHEMA_VERSION` (name it) — never `state.SCHEMA_VERSION`.
   Reason to carry verbatim: `aidw/state.py:672` refuses a mismatch with `!=`, so borrowing the
   constant makes any future chain bump a build failure for every recorded run.
3. **Lock.** `state_write_lock(directory)` is reusable but `state_lock_path` hardcodes
   `state.json.lock` (`aidw/state.py:50`, `:340`). Decide and record: `<chain dir>/chain.json.lock`
   via a keyword-defaulted helper, or `state.json.lock` in the chain directory. Do **not** take the
   worktree lock — the chain holds none (epic C5/`design.md:1346`).
4. **Chain run id.** Mint it with `new_run_id(chain_name, "chain")` (`aidw/state.py:105`) so the
   `<utc-stamp>` prefix keeps directory order chronological; `latest_for_branch`'s `matches[-1]`
   (`:701`) is the precedent C6.1 will copy. Record the chain run id **inside** the payload too
   (`docs/chain-contract.md:341`).
5. **"Before its first step" / "after each step" are C4.2's calls, not this task's.** C4.1 ships the
   create/save/load API and the atomic publish; C4.2 calls it around steps. Say so in the prompt so
   the implementer does not add a half-engine to satisfy the wording.
6. **The dry-run clause is a state-layer property here.** Ship `planned_chain_run` as
   `planned_run`'s (`aidw/state.py:583`) exact analogue — same construction, no directory, no file —
   and test that it writes nothing. The end-to-end `aidw run <chain> --dry-run` assertion cannot be
   written at this point: a valid invocation exits 2 naming C4.2 (`aidw/cli.py:1223-1230`).
7. **"A `running` row left by a killed process is not treated as success"** has no consumer until
   C6.1. Test it as a data property: `load_chain` returns the row with `status == "running"` from a
   partially written record, and no helper in `state.py` maps `running` to a success verdict.
8. **Reserve the two additive seats** the later step types need, without filling them: the per-step
   gate decision / skip reason (`docs/chain-contract.md:344-345`, C5.1/C5.2) and the attempt history
   (`:346-347`, owned by C6.1's Deliverable at `docs/tasks/07 - Configurable chains.md:209`). Fields
   default to `None`; `schema_version` does not move for an additive field.
9. **Non-goals to state explicitly:** no CLI change (`aidw/cli.py` is not a Deliverable), no
   `aidw/chain_registry.py` change, no config key, no `docs/schema/` change, no
   `docs/workflow-stages.md` change (`docs/tasks/07 - Configurable chains.md:126-144` kept
   `design §14`'s CLI surface and Z46 left the "Chains (`aidw run`)" section to C7.1), and no
   dependency (so `uv.lock` stays untouched and the `--frozen` gates cannot break).
10. **Gate impact line** (H10): none of the triggers fires; `tests/test_chain_state.py` is the only
    new file and no existing suite is re-baselined. The five gates are exactly `AGENTS.md`'s list —
    C4.1 adds none, so "five gates green" is accurate as written.
11. **Machine-local claim.** In this repo the state root is outside every worktree, so "never
    committed" holds; if the implementation wants it to hold in the single-checkout fallback too,
    `.gitignore` needs `.aidw/` (today only `runs/` is ignored, `.gitignore:4`) — a Deliverable the
    entry does not list, so it is the owner's call whether to add it.

## 8. What I did not check

- **No real Pi invocation, no workflow, no `aidw exec`.** The only workflow command run was
  `aidw prompt 07 C4 C4.1 --dry-run --no-fetch`; §2's plan output is the whole of AIDW's own
  preflight evidence here.
- **No full suite.** The only pytest run was the targeted
  `uv run --frozen pytest tests/test_lock.py tests/test_runs.py -q -n0` (13 passed) — the two
  suites the Tests row names or leans on. I did not establish that the whole suite is green before
  C4.1 starts, and I did not run `uv sync --frozen`, `uv run --frozen pytest` in full,
  `aidw doctor`, `aidw agents validate --strict` or `aidw prompts check` "for health": none was
  needed by a finding.
- **No live GitHub read** (`gh`), and no network: `--no-fetch` was kept, so the freshness of
  `origin/main` is not part of this judgement. I did not treat it as a questioned premise.
- **No deployed behaviour.** Nothing was executed against a real state root; every chain-record
  path statement is read from code and documents.
- **The record's concrete JSON key spellings, the chain-run-id literal form and the lock filename**
  are left undecided on purpose — they are the implementation's choices, to be recorded in §17 Z49,
  not settled by this pass.
- **C6.1's record-discovery rule** (newest record for the chain, or for the chain *and* the branch)
  is not settled by any document I read: contract §9 says only "there is no chain record to resume"
  and "the record's chain/inputs do not match". It does not block C4.1 (the record carries its own
  name and id, and C6.1's Deliverable already owns `aidw/state.py`'s attempt history), but the
  answer decides whether the record needs a branch field — worth flagging to C6.1's own preflight,
  not deciding here.
- **Nothing was fixed in the first pass.** No source file, test, document or roadmap entry was
  edited by the preflight itself; this file was its only write. §9 records the changes the owner
  then licensed.

## 9. Decision (owner, 2026-12-04)

**Restated:** apply every mechanical proposal in §5 and §6 rather than leave them as offers.

- **Owner:** the task owner, in this run — "Fix all the mechanical proposals. Do it on the
  current branch and commit".
- **Chosen:** apply **all** of §5's entry replacement (F1's citation, F2's two fields, F3's
  planned-sibling clause, F8's `design.md` §17 Deliverable, the F4/F5/F6/F7 Notes carry-forwards,
  F9's `Gate impact (H10):` line) and **both** §6 amendments (the `docs/chain-contract.md` §8
  sentence and the §17 row).
- **Rejected:** leaving them as proposals for the task prompt to carry. Cost that would have kept:
  the next `aidw prompt` run re-derives the same citation gap and field-list gap from scratch — the
  pass this preflight exists to avoid paying twice.
- **Not licensed by the answer, so not done:** no code, no test, no prompt, no `aidw.config.yaml`,
  no `docs/schema/` change; the checkbox is untouched (`I7`, Z13); nothing was staged from any
  other path, pushed or merged.

Applied in commit **`00666ae`** on branch `07-C4.1-preflight` (never `main`, never pushed):

| File | What landed |
|---|---|
| `docs/tasks/07 - Configurable chains.md:156` | `, docs/chain-contract.md §8` added to the citation set (F1) |
| `docs/tasks/07 - Configurable chains.md:157` | "the chain run id"; the additive gate/skip seat; the planned-sibling clause for the dry-run assertion (F2, F3) |
| `docs/tasks/07 - Configurable chains.md:158` | `design.md` §17 added to the Deliverable (F8) |
| `docs/tasks/07 - Configurable chains.md:160-161` | the four carried traps plus a `Gate impact (H10):` line (F4, F5, F6, F7, F9) |
| `docs/chain-contract.md:348-351` | §8 now states where the record's key spellings live and that an unnamed key is additive at the same `schema_version` |
| `design.md:2312` | §17 **Z49** (next free id): the record's own schema-version constant, the `new_run_id` id grammar, the colocated lock — with the JSON spellings and the lock filename left to C4.1's own row, the Z47→Z48 pattern |

Re-verified on the committed tree:

- `uv run aidw tasks --validate` → no output, exit 0.
- Parser guard → `198 tasks, none collapsed`.
- `uv run aidw prompt 07 C4 C4.1 --dry-run --no-fetch` → exit 0 and `[dry-run] no
  cited-spec-section problems for `C4.1`.` — the added `docs/chain-contract.md §8` citation
  resolves. (It also prints `a real run requires a clean working tree`, for the reason below.)
- `uv run --frozen pytest tests/test_design_doc.py tests/test_roadmap.py
  tests/test_roadmap_validate.py tests/test_prompt_workflow_cited_specs.py -q -n0` →
  `72 + 55` = **127 passed**, 0 failed.

**What clears the verdict:** nothing further. The notes the pass named are now in the entry, so
`aidw prompt 07 C4 C4.1` reads a correct citation and a complete field list. The header's verdict
stays **READY WITH NOTES** because that is the judgement of the tree this pass examined.

**The report's own commit.** §9's default is that `preflight.md` is never committed, which would
leave it untracked — and `aidw prompt`'s clean-tree preflight counts untracked paths
(`aidw/git.py:177-184`: "no staged, unstaged, or untracked changes"), refusing a real run at exit
4 from `aidw/workflows/prompt.py:3002`. The owner overrode that default in this run ("commit the
preflight doc and raise a PR"), so the file is tracked in the same commit series as the corrections
(`10f9756`, PR #216) and the worktree is clean for the real run. This matches the repository's
existing practice: every earlier phase-07 preflight (`07-C3.2`, `07-C3.3`, `07-C3.4`) is tracked.
Nothing else about §9 changes: the file is still no AIDW stage's input or output, still not in
`REQUIRED_PROMPTS`, and still not mentioned in any conventions list or drift-checked document.
