# Integration Test Guide — 05-Y1.1: A shipped prompt cites the design of record neutrally

## 1. What this guide covers

This is a hand-run procedure for branch `05-Y1.1`, which settles how a shipped prompt cites
this repository's design of record — `the AIDT decision log (Zxx)`, with no path and no section
number — and applies that one form to the nine `design §` sites in `prompts/task-prompt.md`,
`prompts/task-review.md` and `prompts/test.md`. It walks the surfaces the change actually
touches: the repository's own verification gates and the two test suites the change adds to or
leans on (A), the three prompt templates and the text they render at each stage's arity (B), and
the two documents that state the convention and the decision — `docs/specs/03-gates-and-prompts.md`
§7.1 and `docs/specs/08-decisions.md` §17 Z77 (C). The change touches no browser flow, no
deployed stack and no cloud account, so this guide has no scenario of those kinds; §2 says so
where it matters and §4 records why.

It is an **instruction document only**: nothing in it has been executed by the toolkit as part
of writing it. Every outcome stated below is either a step you run yourself or a fact the build
results already record. The build results for this branch live under the repo's configured
`paths.implementation_results_dir`, at `docs/implementation-results/05-Y1.1/build-results.md`,
and no row in it was re-run to write this guide.

One state fact matters before you start: the build results record a deviation — `main..HEAD`
carries only the task-prompt commit, and **the six implementation, test and spec changes are in
the working tree, uncommitted**. A checkout without those working-tree changes will fail the
grep and render checks below for the old reason (`design §` present), not because the change is
broken.

---

## 2. Scenarios

### A. The repository's existing tooling

#### A1. The repo gates: prompts check, doctor, agents validate

**Prerequisites**

- A checkout of this repository at branch `05-Y1.1` **with the uncommitted change set applied**
  (`git status --short` shows the six modified files: `docs/specs/03-gates-and-prompts.md`,
  `docs/specs/08-decisions.md`, `prompts/task-prompt.md`, `prompts/task-review.md`,
  `prompts/test.md`, `tests/test_prompt_neutrality.py`).
- `uv` installed. No credentials, no network access beyond dependency resolution for the sync,
  and no Pi configuration are needed.

**Command(s) or steps**

Run from the repository root, in order:

```bash
uv sync --frozen
uv run --frozen aidw prompts check
uv run --frozen aidw doctor
uv run --frozen aidw agents validate --strict
```

**Expected observable result**

The build results record these four rows as passing on tree `2c796ed75d88`:

- `uv sync --frozen` → exit 0, reporting the resolved package count.
- `aidw prompts check` → exit 0, ending with `resolved repo prompts: 0 error(s), 0 warning(s)`.
- `aidw doctor` → exit 0 with `26 checks: 0 failed, 2 warning(s)`; the recorded warnings are a
  dirty working tree on `05-Y1.1` and a missing `.mcp.json`.
- `aidw agents validate --strict` → exit 0 with
  `12 agent config(s): 0 error(s), 0 warning(s)`.

**How to tell pass from fail**

Pass is every command exiting 0 with the summary lines above reading `0 error(s)` / `0 failed`
and the same check and agent-config counts. Fail is any non-zero exit, an error count above 0,
a changed check or agent-config count, or a `prompts check` line naming one of the three edited
prompts as an issue. The two recorded `doctor` warnings are expected on a dirty tree and are not
a failure — read the counts, not the presence of warnings.

**Cost, permission or destructive warning**

None. These commands read the checkout and write nothing outside their own caches and run state.

#### A2. The focused guard suites the task's `Done when` names

**Prerequisites**

- The checkout and synced environment from A1.
- No Pi model is invoked; the suites render prompts in-process.

**Command(s) or steps**

```bash
uv run --frozen pytest tests/test_prompt_neutrality.py tests/test_prompt_workflow_rendering.py -p no:cacheprovider
```

**Expected observable result**

The build results record this selection as `78 passed in 1.49s` — the new rendered-convention
cases green and the render-arity suite green unedited. To watch only the two cases this task
adds, the recorded test names are
`test_every_design_reference_renders_as_the_settled_decision_log_form` (three parametrised
cases) and `test_the_decision_log_guard_rejects_the_old_form_a_section_and_a_stray_id`.

**How to tell pass from fail**

Pass is exit 0 and a green count equal to the recorded run. Fail is any failure in
`tests/test_prompt_neutrality.py` (a site changed, lost an id, regained `design §`, or a section
number or path beside a site) or in `tests/test_prompt_workflow_rendering.py` (render arity
moved, which the change must not do). A failure count that differs from the recorded run
without a failure is also a difference worth reporting.

**Cost, permission or destructive warning**

None. Local only; the suite's git spawns use the checkout's temporary repos.

#### A3. The full suite

**Prerequisites**

- As A2. The suite spawns many temporary git repositories and takes roughly a minute.

**Command(s) or steps**

```bash
uv run --frozen pytest
```

**Expected observable result**

The build results cite this run's recorded gate for tree `2c796ed75d88`: **`3333 passed in
58.32s`**, reusing the gate rather than re-running it. That gate's scope excluded the four
configured write-target directories this workflow's stages write
(`docs/implementation-results`, `docs/architecture`, `docs/tasks`, `docs/task-prompts`); the
recorded tree differs from the gated one only inside that scope.

**How to tell pass from fail**

Pass is exit 0 and no failures. Fail is any failure, an error, or a collected count materially
below the recorded 3333 (a smaller count means tests went missing, not that they passed).

**Cost, permission or destructive warning**

None beyond local CPU and disk churn in temporary directories.

### B. Shipped prompt templates and their rendered text

#### B1. No `design §` reference survives in the three prompts

**Prerequisites**

- The checkout from A1, with the change set applied. No environment or credentials.

**Command(s) or steps**

```bash
grep -rn "design §" prompts/task-prompt.md prompts/task-review.md prompts/test.md
```

**Expected observable result**

No output, exit code 1 (grep's "no match") — the build results record this exact check as
verified for the nine sites. The other design-document mentions the task deliberately left
alone (`EXTRACTION.md §…` with D16, the bare `§3.3`, the `design.md` §17-row example) do not
match this pattern and should not appear either, since the pattern is `design §`.

**How to tell pass from fail**

Pass is exit 1 with no output. Fail is any matched line — that is a reintroduced dangling form
at one of the nine sites (or, per the task's scope note, a new one).

**Cost, permission or destructive warning**

None. Read-only grep.

#### B2. Each prompt renders its nine sites in the settled form

**Prerequisites**

- The checkout from A1 with dependencies synced (`uv sync --frozen`).
- No Pi invocation and no network: this calls the toolkit's own renderer in-process.

**Command(s) or steps**

The renderer the change is asserted against is `aidw.prompts.render_prompt_file`
(`aidw/prompts.py`, signature `render_prompt_file(path, variables=())`). Render each prompt at
the arity its stage passes — `task-prompt.md` at `("03", "E4", "E4.1")` (stage `P1`:
`{phase}`, `{epic}`, `{task}`), `task-review.md` at one variable (the task-prompt path, stage
`P2`), `test.md` at none (stage `I2`/`iter{iteration}-test`) — exactly as the added test's
`DECISION_LOG_ARITY` map does:

```bash
uv run --frozen python - <<'PY'
from pathlib import Path
from aidw.prompts import render_prompt_file

for name, variables, expected in (
    ("task-prompt.md", ("03", "E4", "E4.1"), 6),
    ("task-review.md", ("docs/task-prompts/03-E4.1-prompt.md",), 2),
    ("test.md", (), 1),
):
    rendered = render_prompt_file(Path("prompts") / name, variables)
    sites = [line.strip() for line in rendered.splitlines() if "AIDT decision log" in line]
    print(f"{name}: {len(sites)} site line(s) with 'AIDT decision log', expected {expected}")
    print(f"  'design §' absent: {'design §' not in rendered}")
PY
```

This snippet is a hand-run composition of the confirmed helper, not a CLI subcommand; the arity
tuples are the ones the added test pins (`DECISION_LOG_ARITY` in
`tests/test_prompt_neutrality.py`) and the stage registry declares.

**Expected observable result**

Three lines, one per prompt, each reporting the site-line count against its expectation —
`task-prompt.md` 6, `task-review.md` 2, `test.md` 1 — and `'design §' absent: True` for all
three. Line wrapping can split a site's parenthetical across lines, so a site-line count lower
than expected with `design §` still absent means the phrase wrapped, not that a site vanished;
confirm by reading the rendered text for the ids listed in B3. The build results record the
equivalent assertion (rendered, at arity, in document order) as passing inside the `78 passed`
selection.

**How to tell pass from fail**

Pass is `'design §' absent: True` for all three prompts **and** the rendered text carrying every
surviving id: `Z59`, `Z70`, `Z13`, `Z59`, `Z59`, `Z59, Z61` in `task-prompt.md` in document
order; `Z59` twice in `task-review.md`; `Z59` once in `test.md`. Fail is a `False` on any prompt,
a missing id, an extra id, or an id outside the `the AIDT decision log (…)` form. A site reduced
to bare "the decision log" is a fail even though it contains no `design §` — the trail is the
point.

**Cost, permission or destructive warning**

None. In-process rendering; no files are written.

#### B3. The form survives a target repo's conventions injection, not just this checkout

**Prerequisites**

- The checkout from A1 plus a scratch target repo (an empty directory initialised as a git
  repository) that the toolkit can resolve as a target. The scratch repo needs no `aidw/`
  directory: an unset `paths.*` keeps every default.
- The build results record `CONVENTIONS_PROMPTS` as untouched, so `task-prompt.md` and
  `test.md` receive a repo's conventions when the repo supplies `aidw/conventions.md` (or the
  pointer-relocated equivalent) — this scenario is what confirms the injected prompt still
  carries the form.

**Command(s) or steps**

The task prompt's trap note states the invariant: an override or a conventions injection can
change the bytes the agent reads, so the assertion must be on rendered text. The command to
observe the resolved defaults from a scratch checkout is the confirmed subcommand (global
`--repo` selects the target):

```bash
uv run --frozen aidw --repo <scratch-repo-path> prompts list
```

Adding a `conventions.md` and rendering the injected prompt is **unconfirmed as a single
command**: no CLI subcommand prints the conventions-injected prompt text — the injection is
applied inside the stage runner before Pi is invoked (`aidw/prompts.py:inject_repo_conventions`,
called by `aidw/runner.py`), and a rendered copy is written only by a real stage run. Confirm
the injection path here only through the `78 passed` selection in A2 (whose neutral-config leg
covers the injected text) and treat the end-to-end injected render as out of scope; see §4.

**Expected observable result**

- `prompts list` exits 0 and lists, under `resolved repo prompts`, `task-prompt.md`,
  `task-review.md` and `test.md`, each as `<name> -> <resolved path> (<label>)`, with all three
  resolving to the toolkit's own `prompts/` files because the scratch repo carries no override.
- A `repo overrides` section reporting `none`.

**How to tell pass from fail**

Pass is exit 0 with all three required prompts resolving to the toolkit defaults and no
override reported. Fail is a non-zero exit, a prompt resolved to an unexpected path, or a
pointer/config error printed instead — that would mean the scratch repo is being read as a
relocated or malformed target, not that the prompt change is wrong.

**Cost, permission or destructive warning**

None. Creates only the scratch repo you made; `prompts list` writes nothing there. The scratch
repo is disposable (see §3).

#### B4. The spec statements the convention rests on

**Prerequisites**

- The checkout from A1. No environment.

**Command(s) or steps**

```bash
grep -n "the AIDT decision log (Zxx)" docs/specs/03-gates-and-prompts.md
grep -c "^| Z77 |" docs/specs/08-decisions.md
```

**Expected observable result**

- The first command prints one line — build results place it at line 66 of
  `docs/specs/03-gates-and-prompts.md`, inside §7.1 — stating that a shipped prompt cites the
  design of record as `the AIDT decision log (Zxx)`, ids comma-separated where a site carries
  two, with no path and no section number, settled in §17 Z77.
- The second prints `1`: exactly one Z77 row exists, and the section's ordered row list gains no
  duplicate.

**How to tell pass from fail**

Pass is one match for the §7.1 sentence and a count of exactly `1` for Z77. Fail is no match
(the convention is unstated and the next prompt edit has nothing to follow), two matches (a
duplicated row or sentence), or a Z77 row that predates this task's content — read the row and
check it names the settlement (neutralise), the settled form, the nine sites and the two
rejected candidates.

**Cost, permission or destructive warning**

None. Read-only grep.

### C. Browser UI flows and external actions

The change touches no browser-rendered surface and no external service: it edits three Markdown
prompt templates, two specification documents and one test module. No scenario is offered for a
browser flow or an external action because no changed file, build-results row or task-prompt
statement points at one.

---

## 3. Teardown

Do these after the scenarios so the environment is back to the state the guide found it:

1. **The scratch target repo (B3).** Delete the directory you created for `aidw --repo`. It was
   never a repository you care about; nothing in it should be kept.
2. **Local caches.** The pytest runs leave `.pytest_cache` and `__pycache__` entries, and
   `uv` leaves `.venv/` in place. These are machine-local and gitignored; remove them only if
   your checkout policy requires it.
3. **This repository's working tree.** The scenarios create no new files here — the change set
   itself is pre-existing and uncommitted, which the build results record as a deviation.
   Confirm `git status --short` names exactly the six modified files and the untracked
   `docs/implementation-results/05-Y1.1/` directory, and nothing else. Do not commit, revert or
   stash the change set: delivery is `/pr`'s.
4. **Environment variables.** No scenario requires one. If you exported `AIDW_REPO`,
   `AIDW_STATE_DIR`, `AIDW_GATE_DEFAULT` or `AIDW_SCRIPTS_DIR` for a scenario, unset it.
5. **This guide and the build results.** Do not edit `build-results.md`, `summary.md` or this
   guide. No scenario asked you to modify them.

---

## 4. Could not be exercised in this environment

- **A real stage run's rendered prompt inside a target repo.** The injection path
  (`inject_repo_conventions` in `aidw/prompts.py`, called from the runner) only produces bytes
  when a stage actually runs, and a stage run invokes a Pi model. No CLI subcommand prints the
  conventions-injected prompt (`prompts list`/`check` report resolution and inventory, not the
  injected text), so B3 is limited to confirming resolution. The build results record the
  underlying assertion — rendered text at the stage's arity — as green inside the `78 passed`
  selection; the end-to-end injected render would need a Pi-configured run with model spend.
- **A repo override of these three prompts.** The same reason applies: a target repo shadowing
  `prompts/task-review.md` replaces the whole file, so the settled form there is the override's
  content, not this change's. Confirming it needs a target repo with its own `aidw/prompts/`
  tree and a real run — not offered as a hand step, because the interesting assertion (`a
  template grep proves the wrong bytes once an override is in play`) is already covered by the
  recorded suite.
- **Build and lint gates.** The build results record both as **not a repo gate** — `AGENTS.md`
  declares no build command and `pytest` is the only configured verification
  (`docs/specs/07-quality.md` §15). There is nothing to run, so neither is unverified evidence
  of a failure; each is recorded as absent, and A1–A3 cover the gates that do exist.
- **Cloud-provider, deployed-stack and browser surfaces.** This change touches none: no
  cloud account, route, endpoint, bucket, role, deployed stack or project-owned browser UI
  appears in the changed files, the build results or the task prompt. There is nothing of that
  kind for a human to exercise, in this or any environment.
- **Delivery.** Committing the uncommitted change set, pushing the branch and opening the pull
  request belong to the `/pr` stage; the build results record the PR as not yet opened. This
  guide deliberately does not cover them.
- **Unverified rows.** The build results contain **no** `unverified` rows; the only
  non-passing rows are the two not-a-repo-gate entries above (build, lint), which are absences
  rather than unresolved verifications. This guide therefore carries no unverified outcome
  forward, and asserts no result the build results do not record.
