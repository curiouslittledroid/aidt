# Integration Test Guide — G1.4: Path citations, and absent apart from ambiguous

**Branch:** `05-G1.4`
**Build results:** `docs/implementation-results/05-G1.4/build-results.md` (this repo's `paths.implementation_results_dir`)
**Task prompt:** `docs/task-prompts/05-G1.4-prompt.md` (this repo's `paths.task_prompts_dir`)
**Design decision:** `docs/specs/08-decisions.md` §17 row `Z76`; `docs/specs/04-workflows.md` §8.1; `docs/specs/roadmap-format.md` §8.2

## 1. What this guide covers

This procedure exercises the G1.4 change on branch `05-G1.4`: `aidw prompt`'s cited-spec
preflight now resolves a document citation written as a backticked, repo-relative **path**
(one non-overlapping token, its `§N` window starting after the closing backtick) as well as a
bare basename, refuses an absolute / `..` / nonexistent path rather than falling back to a
basename search, enumerates what git keeps for the basename form (so a gitignored cache copy
cannot create an ambiguity, while `.git`/`.venv`/`node_modules` stay pruned), and reports the
two unresolved causes **distinctly** — absent (`no such file under the repository root <root>`)
and ambiguous (`ambiguous under the repository root <root>: <candidates>`) — from the single
`_CitedSpec` both the preflight and the `P2` evidence bundle read. It walks the repository's
own tests, the `aidw prompt` CLI (dry-run notes and the exit-3 refusal), the two renderers the
preflight and the bundle share, and the task prompt's Mythical Forge verification seam.

**This is a hand-run procedure. Nothing in this document has been executed by the toolkit.**
Every outcome marked *recorded* is quoted from the build results; every step is a command or an
edit **you** run in your own environment. No browser UI and no cloud-provider surface is
touched by this change, so this guide contains no scenario for either. The change set is
uncommitted on the branch (a deviation the build results record), and every scenario therefore
runs against a **scratch copy of the working tree** — never the checkout you care about.

## 2. Scenarios

### Shared setup (used by every scenario below)

Copy the working tree under test, uncommitted changes included, and install its dependencies:

```bash
SCRATCH=/tmp/aidt-g14-hand
rsync -a \
  --exclude '.venv' --exclude 'runs' --exclude '.pytest_cache' \
  --exclude '__pycache__' --exclude '.aidw' \
  "$(git rev-parse --show-toplevel)/" "$SCRATCH/"
cd "$SCRATCH"
uv sync --frozen
```

The copy carries the repository's real `.git` and remotes. **Do not push, and do not run
`git clean` or `git reset --hard` in it** (`AGENTS.md` "Never"); every branch edit below is
local to the copy, which teardown deletes.

### 2.1 Existing repository tooling

#### Scenario T1 — The G1.4 test cases (the primary automated seam)

1. **Prerequisites**
   - `uv sync --frozen` succeeded in the checkout under test (the build results record
     `Checked 19 packages in 1ms`).
   - No credentials, network, browser, cloud account or spend is needed: `pytest` is the only
     configured verification (`AGENTS.md` §Tests, `docs/specs/07-quality.md` §15).
2. **Command(s) or steps**
   ```bash
   cd "$(git rev-parse --show-toplevel)"
   uv run --frozen pytest -n0 tests/test_prompt_workflow_cited_specs.py tests/test_prompt_workflow_evidence.py
   ```
   This is the exact focused selection the task prompt's `Done when` names.
3. **Expected observable result**
   - Exit 0; no `FAILED` line.
   - The build results record `63 passed` in 21.43s for this exact selection (cited there from
     the run's recorded `smoke` gate, not re-run). Your timing will differ; the count should
     not.
4. **How to tell pass from fail**
   - **Pass:** exit 0 and a summary whose failing count is zero.
   - **Fail:** any `FAILED` line. The discriminating cases are the `test_g14_*` tests: a
     spaced path resolving to its own file, one `Design <number> -` span yielding one
     citation, the `..`/absolute refusals, the two distinct messages, the gitignored-copy
     cases, and the bundle/preflight message parity.
5. **Cost, permission or destructive warning**
   - `none` — CPU only; the suite is designed never to invoke a real Pi model.

#### Scenario T2 — The documentation pins for §8.1, §8.2 and the §17 row

1. **Prerequisites** — same as T1.
2. **Command(s) or steps**
   ```bash
   cd "$(git rev-parse --show-toplevel)"
   uv run --frozen pytest -n0 tests/test_roadmap_format.py tests/test_design_doc.py
   ```
3. **Expected observable result**
   - Exit 0 with no `FAILED` line. The build results record only the full suite (3329 passed)
     and the focused selection above, so **no test count is recorded for this narrower
     selection** — do not compare a count here.
4. **How to tell pass from fail**
   - **Pass:** exit 0.
   - **Fail:** a failure naming `test_g14_*` — those tests pin the §8.2 path form and both
     messages, and the single fresh §17 row matched by task id and wording (never by `Z`
     number).
5. **Cost, permission or destructive warning**
   - `none`.

#### Scenario T3 — The collapsed message string is gone from the module

1. **Prerequisites** — none beyond a checkout of the branch.
2. **Command(s) or steps**
   ```bash
   cd "$(git rev-parse --show-toplevel)"
   grep -c "could not locate the cited file uniquely" aidw/workflows/prompt.py
   echo "exit=$?"
   ```
3. **Expected observable result**
   - `0` and `exit=1` (no match). The build results record exactly this check as
     read-only-verified in the recording stage.
4. **How to tell pass from fail**
   - **Pass:** printed count `0`, grep exit 1.
   - **Fail:** any non-zero count, or grep exit 0.
5. **Cost, permission or destructive warning**
   - `none` — read-only.

### 2.2 Custom CLI commands (`aidw prompt`)

Every CLI scenario below edits the **scratch copy's** roadmap and fixture files only. The
edit each scenario asks for is always to the same place: the parenthesised citation detail at
the end of the line that begins `- [ ] **G1.4.` in `docs/tasks/05 - Pipeline efficiency.md`.
Its current detail is:

```text
  (docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §14, docs/specs/08-decisions.md §17)
```

Open the file in your editor (`$EDITOR "docs/tasks/05 - Pipeline efficiency.md"`), replace
that parenthesised detail with the citation each scenario gives, save, run the scenario, then
restore with `git checkout -- "docs/tasks/05 - Pipeline efficiency.md"` inside the scratch
copy before the next scenario.

#### Scenario C1 — Baseline: the branch's own path citations still pass

1. **Prerequisites** — shared setup done; no roadmap edit.
2. **Command(s) or steps**
   ```bash
   cd "$SCRATCH"
   uv run --frozen aidw prompt 05 G1 G1.4 --dry-run --no-fetch
   ```
3. **Expected observable result**
   - Exit 0.
   - The dry-run notes include
     ``[dry-run] no cited-spec-section problems for `G1.4`.`` and
     ``[dry-run] no incomplete predecessors in `05 - Pipeline efficiency.md`.``, then the
     planned stage list.
   - Because the copy is a dirty working tree on the branch, expect the two advisory notes
     `[dry-run] a real run requires the base branch \`main\` (currently \`05-G1.4\`).` and
     `[dry-run] a real run requires a clean working tree.` — they are expected here and are
     not failures.
4. **How to tell pass from fail**
   - **Pass:** the `no cited-spec-section problems` line, not the `have problems:` variant.
   - **Fail:** `[dry-run] cited spec sections for \`G1.4\` have problems:` followed by any gap
     line — that is a regression on citations that worked before this change.
5. **Cost, permission or destructive warning**
   - `none` — `--dry-run` plans no stages, invokes no model, writes no run state and fetches
     nothing (`--no-fetch`).

#### Scenario C2 — A spaced path citation resolves to its own file

1. **Prerequisites** — shared setup; `§2` must exist and be non-empty in the fixture.
2. **Command(s) or steps**
   ```bash
   cd "$SCRATCH"
   printf '# Hand Run Contract\n\n## 2. Contract\n\nProse.\n' > "docs/specs/Hand Run Contract.md"
   ```
   Edit the `G1.4` task line's citation detail to:
   ```text
   (`docs/specs/Hand Run Contract.md` §2)
   ```
   Then:
   ```bash
   uv run --frozen aidw prompt 05 G1 G1.4 --dry-run --no-fetch
   ```
3. **Expected observable result**
   - Exit 0 and ``[dry-run] no cited-spec-section problems for `G1.4`.``
4. **How to tell pass from fail**
   - **Pass:** no gap for the citation at all.
   - **Fail:** a gap naming `Contract.md` (the span's last space-delimited segment) or any
     `no such file under the repository root` line for the citation — the defect this task
     removes. A gap naming `Hand Run Contract.md` with a *section* complaint would instead
     mean the fixture's heading is wrong, not that resolution failed.
5. **Cost, permission or destructive warning**
   - `none` — dry run; the fixture file is created only inside the scratch copy.

#### Scenario C3 — A `Design <number> - ` path is exactly one citation

1. **Prerequisites** — shared setup; C2 not required.
2. **Command(s) or steps**
   ```bash
   cd "$SCRATCH"
   printf '# Hand Run Story\n\n## 2. Contract\n\nProse.\n' > "docs/specs/Design 04 - Story Manager.md"
   ```
   Edit the `G1.4` citation detail to:
   ```text
   (`docs/specs/Design 04 - Story Manager.md` §2)
   ```
   Then:
   ```bash
   uv run --frozen aidw prompt 05 G1 G1.4 --dry-run --no-fetch
   ```
3. **Expected observable result**
   - Exit 0 and ``[dry-run] no cited-spec-section problems for `G1.4`.``
4. **How to tell pass from fail**
   - **Pass:** no gap.
   - **Fail:** a `Manager.md` gap (the span's tail segment), or a design-channel gap such as
     `Design 04 → design.md: no heading numbered §2` — the inner `Design 04` token leaking out
     of the span. The root `design.md` in this repository is a pointer with no numbered
     headings, so a leaked `Design 04` token is visible as a gap.
5. **Cost, permission or destructive warning**
   - `none`.

#### Scenario C4 — An absent path is reported as absent, naming the root

1. **Prerequisites** — shared setup.
2. **Command(s) or steps**
   Edit the `G1.4` citation detail to:
   ```text
   (`docs/specs/Hand Run Missing.md` §2)
   ```
   Then:
   ```bash
   cd "$SCRATCH"
   uv run --frozen aidw prompt 05 G1 G1.4 --dry-run --no-fetch
   ```
3. **Expected observable result**
   - Exit 0 (dry run reports, never refuses).
   - `[dry-run] cited spec sections for \`G1.4\` have problems:`, then one two-space-indented
     gap line:
     ```text
       docs/specs/Hand Run Missing.md → no such file under the repository root /tmp/aidt-g14-hand
     ```
     (the root printed is the resolved scratch path).
4. **How to tell pass from fail**
   - **Pass:** exactly one gap for that token, carrying `no such file under the repository
     root` and the scratch root.
   - **Fail:** the old strings `could not locate the cited file uniquely` /
     `could not locate the file uniquely`, or an `ambiguous ...` message — an absent file must
     not read as a duplicate.
5. **Cost, permission or destructive warning**
   - `none`.

#### Scenario C5 — An ambiguous basename lists its candidates, sorted

1. **Prerequisites** — shared setup; the scratch copy's root `README.md` is tracked.
2. **Command(s) or steps**
   ```bash
   cd "$SCRATCH"
   printf '# Second readme\n' > docs/README.md
   ```
   Leave `docs/README.md` **untracked and not ignored** (do not add an ignore rule for it).
   Edit the `G1.4` citation detail to the bare basename in backticks:
   ```text
   (`README.md`)
   ```
   Then:
   ```bash
   uv run --frozen aidw prompt 05 G1 G1.4 --dry-run --no-fetch
   ```
3. **Expected observable result**
   - `[dry-run] cited spec sections for \`G1.4\` have problems:`, then one gap line:
     ```text
       README.md → ambiguous under the repository root /tmp/aidt-g14-hand: `README.md`, `docs/README.md`
     ```
     (candidates repo-relative and sorted; a gitignored `.pytest_cache/README.md`, if present,
     must **not** appear).
4. **How to tell pass from fail**
   - **Pass:** one gap naming both candidates, in that sorted order, and neither old string.
   - **Fail:** an absent message (the basename search did not see the untracked-not-ignored
     copy), a third candidate from an ignored directory, or unsorted output.
5. **Cost, permission or destructive warning**
   - `none`.

#### Scenario C6 — The basename search enumerates what git keeps

1. **Prerequisites** — shared setup; `runs/` is gitignored by the repository's `.gitignore`.
2. **Command(s) or steps**
   ```bash
   cd "$SCRATCH"
   mkdir -p runs/hand-run
   printf '# ignored cache copy\n\n## 1. Contract\n\nProse.\n' > runs/hand-run/04-workflows.md
   printf '# ignored only copy\n' > runs/hand-run/only-copy.md
   ```
   Edit the `G1.4` citation detail to:
   ```text
   (04-workflows.md, only-copy.md)
   ```
   Then:
   ```bash
   uv run --frozen aidw prompt 05 G1 G1.4 --dry-run --no-fetch
   ```
3. **Expected observable result**
   - Exactly one gap, for `only-copy.md` only:
     ```text
       only-copy.md → no such file under the repository root /tmp/aidt-g14-hand
     ```
   - No gap for `04-workflows.md`: its tracked copy under `docs/specs/` is the unique
     git-kept match even though `runs/hand-run/04-workflows.md` sits on disk.
4. **How to tell pass from fail**
   - **Pass:** the `04-workflows.md` token produces no gap, and the ignored-only token is
     absent.
   - **Fail:** an `ambiguous` gap for `04-workflows.md` (the ignored copy counted, i.e. a disk
     walk), or no gap at all for `only-copy.md` (an ignored file resolved, which this change
     explicitly refuses).
5. **Cost, permission or destructive warning**
   - `none` — both fixture files live inside the ignored `runs/` tree of the scratch copy.

#### Scenario C7 — Path refusals: absolute, `..`, and no basename fallback

1. **Prerequisites** — shared setup. The three fixture files below exist so each refusal is
   distinguishable from a plain "file missing".
2. **Command(s) or steps**
   ```bash
   cd "$SCRATCH"
   printf '# Absolute\n\n## 2. Contract\n\nProse.\n' > /tmp/aidt-g14-hand-absolute.md
   printf '# Parent\n\n## 2. Contract\n\nProse.\n' > "docs/Hand Run Parent.md"
   ```
   Edit the `G1.4` citation detail to these three citations in one detail:
   ```text
   (`/tmp/aidt-g14-hand-absolute.md` §2, `docs/specs/../Hand Run Parent.md` §2, `docs/specs/Hand Run roadmap-format.md`)
   ```
   Then:
   ```bash
   uv run --frozen aidw prompt 05 G1 G1.4 --dry-run --no-fetch
   ```
3. **Expected observable result**
   - Three gap lines, in citation order:
     ```text
       /tmp/aidt-g14-hand-absolute.md → no such file under the repository root /tmp/aidt-g14-hand
       docs/specs/../Hand Run Parent.md → no such file under the repository root /tmp/aidt-g14-hand
       docs/specs/Hand Run roadmap-format.md → no such file under the repository root /tmp/aidt-g14-hand
     ```
   - No line resolving `docs/Hand Run Parent.md` (the `..` form is refused, not normalised),
     and no line resolving `docs/specs/roadmap-format.md` (the existing file whose basename is
     the third token's tail).
4. **How to tell pass from fail**
   - **Pass:** all three tokens are absent, each naming its own path; the two files that would
     resolve under normalisation or a basename fallback produce no resolution.
   - **Fail:** any of the three tokens resolving, or a gap rewriting the token to a different
     path.
5. **Cost, permission or destructive warning**
   - **Destructive:** the `/tmp/aidt-g14-hand-absolute.md` fixture must be deleted in teardown.
     Nothing outside `/tmp` is written.

#### Scenario C8 — The same gaps refuse exit 3 without a run or a model call

1. **Prerequisites**
   - A **fresh** scratch copy from the shared setup (do not reuse the fixture files from C2–C7).
   - Inside the fresh copy: commit the working tree and make it the scratch `main`, because a
     real run requires the base branch checked out and a clean tree:
     ```bash
     cd "$SCRATCH"
     git add -A
     git commit -qm "scratch: G1.4 working tree"
     git checkout -B main
     ```
   - All predecessors of `G1.4` in its phase file are already ticked, so the earlier refusal
     (unticked predecessor, exit 4) does not fire.
2. **Command(s) or steps**
   Edit the `G1.4` citation detail to:
   ```text
   (`docs/specs/Hand Run Missing.md` §2)
   ```
   Commit the edit so the tree is clean again:
   ```bash
   git add -A
   git commit -qm "scratch: absent citation"
   ```
   Then:
   ```bash
   uv run --frozen aidw prompt 05 G1 G1.4 --no-fetch
   echo "exit=$?"
   ```
3. **Expected observable result**
   - `exit=3` and, on stderr:
     ```text
       refusing: cannot author `G1.4` in `docs/tasks/05 - Pipeline efficiency.md`; a cited spec section is missing, not uniquely locatable, or empty:
         docs/specs/Hand Run Missing.md → no such file under the repository root /tmp/aidt-g14-hand
       Repair the cited spec or the roadmap entry — this check is deterministic and never guesses — then re-run `aidw prompt`.
     ```
   - No run was created and no branch/worktree/prompt was written:
     ```bash
     find "$SCRATCH/.aidw" -name state.json 2>/dev/null | wc -l
     ```
     stays at the same number as before the command (0 in a fresh copy).
4. **How to tell pass from fail**
   - **Pass:** exit 3 with the gap named, and no new `state.json` / run directory.
   - **Fail:** exit 4 (a branch/dirty-tree refusal means the prerequisites were not met, not
     that the gap check works), exit 0, or a run directory appearing — the preflight must
     refuse before `create_run` and before any paid stage.
5. **Cost, permission or destructive warning**
   - `none` for the correct outcome: the refusal precedes the network fetch (`--no-fetch`
     anyway) and every Pi stage. **Destructive within the copy only:** `git checkout -B main`
     resets the copy's own `main`; never run it in the checkout you care about.

#### Scenario C9 — The preflight and the `P2` bundle render the same message

1. **Prerequisites** — shared setup. This calls the two pure functions directly; it invokes no
   model, writes nothing and needs no run.
2. **Command(s) or steps**
   ```bash
   cd "$SCRATCH"
   uv run --frozen python - <<'PY'
   from pathlib import Path
   from aidw.paths import TargetRepo
   from aidw.roadmap import RoadmapTask
   from aidw.workflows import prompt as pw

   root = Path.cwd().resolve()
   repo = TargetRepo.resolve(root)
   entry = RoadmapTask(
       phase="05", epic="G1", task="G1.4", title="Hand run", done=False,
       file="05 - Pipeline efficiency.md", line=1, citations=[],
   )
   line = "- [ ] **G1.4. Hand run** (`docs/specs/Hand Run Missing.md` §2)"
   print("PREFLIGHT GAPS:")
   for gap in pw._spec_feasibility_gaps(repo, entry, line, ""):
       print("  " + gap)
   print("BUNDLE SECTION:")
   print(pw._render_cited_specs(repo, entry, line, ""))
   PY
   ```
   The two callables are the ones `aidw prompt`'s preflight and the `P2` evidence bundle use
   (`_spec_feasibility_gaps`, `_render_cited_specs` in `aidw/workflows/prompt.py`).
3. **Expected observable result**
   - `PREFLIGHT GAPS:` followed by
     `  docs/specs/Hand Run Missing.md → no such file under the repository root /tmp/aidt-g14-hand`
     and `BUNDLE SECTION:` followed by
     `- docs/specs/Hand Run Missing.md → no such file under the repository root /tmp/aidt-g14-hand`.
   - The message after `→` is byte-identical in both.
4. **How to tell pass from fail**
   - **Pass:** the two suffixes are identical, both naming the token and the root.
   - **Fail:** different wording in the two outputs, or either old collapsed string — the
     defect this task removes. This check reads the renderers; it does not prove the
     on-disk bundle file (see §4).
5. **Cost, permission or destructive warning**
   - `none` — the preflight is documented as pure, local and Pi-free; this step writes nothing.

#### Scenario C10 — The task prompt's Mythical Forge seam

1. **Prerequisites**
   - A separate checkout of the Mythical Forge target repository, on branch
     `docs/aidt-g1.3-spec-citations` (the branch the task prompt and the roadmap entry name),
     with `paths.specs_dir: docs/specs` declared in its config — the G1.4 entry's `Notes`
     measure the defect "with `paths.specs_dir` declared".
   - The `aidw` under test must be this branch's code, not an installed release.
   - The build results mark this seam **unverified**: no target repo was touched or read by
     the recording stage.
2. **Command(s) or steps**
   ```bash
   cd <mythical-forge-checkout>
   aidw prompt 03 D D1 --dry-run
   aidw prompt 05.5 D D2 --dry-run
   ```
   `--dry-run` is the safe seam the roadmap entry names; add `--no-fetch` if the checkout is
   offline. A full 299-entry sweep is asked for by the entry, but **no sweep command is
   recorded in this tree, the build results or the task prompt — unconfirmed**, so it is not
   given here.
3. **Expected observable result**
   - Both invocations exit 0 and print no cited-spec problems for their entries.
   - This is what the task prompt predicts; the build results record no run of it, so treat
     the outcome as unverified until you observe it.
4. **How to tell pass from fail**
   - **Pass:** `no cited-spec-section problems` for each entry, with the four full-path
     citations (whose filenames contain spaces) resolving.
   - **Fail:** any gap naming a tail segment (`Contract.md`, `Loop.md`) — the defect this
     change fixes — or any newly appearing gap on an entry that passed before.
5. **Cost, permission or destructive warning**
   - `none` for `--dry-run` (no model, no writes). Permission: you need read access to that
     target checkout and its declared specs directory. Do not reword that repository's
     roadmap to make a check pass (the entry's explicit non-goal).

### 2.3 Browser UI flows and cloud-provider actions

None. No changed file, build-results row or task-prompt statement names a browser screen,
route, deployed stack, AWS account, role, bucket or other cloud resource, so this change has
no scenario of either kind.

## 3. Teardown

1. **Delete the scratch copy** (all scenarios ran there; its `.aidw` state, worktrees,
   branches and fixture files live inside it):
   ```bash
   rm -rf /tmp/aidt-g14-hand
   ```
   **Destructive warning:** only delete the directory you created with the shared-setup
   `SCRATCH=` value. Never delete the real checkout, its `runs/` tree, or anything under the
   repository's own state root.
2. **Delete the absolute-path fixture** created by C7:
   ```bash
   rm -f /tmp/aidt-g14-hand-absolute.md
   ```
3. **Environment variables.** No scenario exports any. If you exported `SCRATCH` or
   `AIDW_STATE_DIR` for an experiment, unset them (`unset SCRATCH AIDW_STATE_DIR`); nothing in
   this guide requires `AIDW_STATE_DIR`.
4. **Branches and worktrees.** C8's `git checkout -B main` and any `git branch -D` touched the
   scratch copy only. No real branch, worktree or commit is created by any scenario, so no
   cleanup is needed in the real checkout — confirm with
   `git -C <real-root> status --short` and `git -C <real-root> worktree list`.
5. **Fixture files.** `docs/specs/Hand Run Contract.md`, `docs/specs/Design 04 - Story
   Manager.md`, `docs/README.md`, `docs/Hand Run Parent.md` and `runs/hand-run/*` exist only
   in the scratch copy and disappear with it. If you accidentally created any of them in the
   real checkout, remove only those files after reading `git status`; do not use
   `git clean` or `git reset --hard` (`AGENTS.md` "Never").
6. **Roadmap edits.** Each scenario is restored with
   `git checkout -- "docs/tasks/05 - Pipeline efficiency.md"` inside the scratch copy, and the
   copy is then deleted. If you edited the real roadmap by mistake, restore only that file
   after confirming with `git diff` that its only change is your citation edit.
7. **Cloud and browser state.** Nothing to undo: no scenario creates a cloud resource, a
   deployed stack, a browser session, a PR, an issue or a comment.

## 4. Could not be exercised in this environment

- **The Mythical Forge seam (C10) — recorded `unverified`.** The build results mark it
  ❌ **unverified** because it "requires the Mythical Forge checkout on its
  `docs/aidt-g1.3-spec-citations` branch; no target repo was touched or read by this stage".
  The environment that would exercise it is that checkout, with `paths.specs_dir` declared.
- **The 299-entry sweep.** The roadmap entry asks for a sweep of every entry, but no sweep
  command exists anywhere this guide may read (changed files, build results, task prompt) —
  **unconfirmed**, so none is given. Only a maintainer of that target repo could supply one.
- **The on-disk `P2` evidence bundle file.** The bundle is `stages/<stage>.evidence.md` under
  a run directory, written during a real `aidw prompt` run. Its *absent/ambiguous* rendering
  cannot be reached through the CLI by hand at all: the preflight refuses exit 3 before any
  review stage exists, so an unresolved citation never survives into a written bundle. C9
  proves the two renderers agree by calling them directly; the written-file path is covered
  only by `tests/test_prompt_workflow_evidence.py::test_g14_the_bundle_renders_the_same_absent_and_ambiguous_messages`
  (recorded as passing in the 63-test focused gate).
- **A real Pi-backed run.** A full `aidw prompt` run (and therefore a written bundle for a
  *resolved* spaced path) needs Pi credentials, network access and spend, plus a workspace in
  the bare-plus-worktrees layout the toolkit requires. The build results record no real run of
  this change. It is exercisable only in an environment with Pi configured and a budget
  approved; this guide does not instruct it.
- **The non-git enumeration branch (`kept is None`, the pruned `os.walk`).** It is reachable
  only when the target root has no git directory, and the CLI's target resolution requires a
  git working tree (`README.md` target-repo section; `TargetRepo.resolve`), so no hand-run
  command can select it. It is covered by the plain-directory fixtures in
  `tests/test_prompt_workflow_cited_specs.py`.
- **A present git directory that cannot answer `ls-files`.** That fail-closed path (`[]`, never
  a silent walk) needs a corrupted or partial checkout; deliberately damaging git is not a
  hand-run step. It is covered by
  `tests/test_prompt_workflow_cited_specs.py::test_g14_a_present_git_dir_that_cannot_answer_fails_closed`.
- **Browser and cloud surfaces.** There are none in this change (see §2.3), so nothing is
  missing there; no credentials, quota or spend apply to any scenario except the optional real
  Pi-backed run above.
- **The full gate set and the 3329-test suite.** Not re-run by this guide: the build results
  record them as passing for tree `c51b70468777` (`3329 passed` in 64.35s, doctor, agents
  validate, prompts check and `git diff --check` all exit 0). They are repeated here only if
  you choose to, via `AGENTS.md`'s gate list.
