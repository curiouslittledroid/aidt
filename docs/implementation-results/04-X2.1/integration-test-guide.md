# Integration Test Guide — X2.1

**Branch:** `04-X2.1`
**Change under test:** one stated contract for the per-finding delta verdict label
(`Verdict on this finding:`) across the delta brief, `prompts/task-review.md` and
`aidw/findings.py`, plus the M2 (fail-closed) stop naming how many blocking findings carry no
parsed verdict.
**Results directory:** `paths.implementation_results_dir` (this repo's default:
`docs/implementation-results`), at `<branch>/integration-test-guide.md`.

## 1. What this guide covers

This is a **hand-run procedure** for a human verifying the X2.1 change on branch `04-X2.1`. It
walks three surface kinds the change actually touches: the repo's own tooling (the frozen
environment, the test suite and the configuration/prompt gates), the custom CLI and library
surfaces (`DELTA_BRIEF_INSTRUCTION`, the rendered `task-review` prompt, the findings parser and
the M2 stop), and the live `aidw prompt` workflow that exercises the delta brief and M2 with a
real Pi model. Every command below is for the reader to run in their own environment; **nothing
in this guide has been executed by the toolkit**, no gate was run to write it, and no outcome
stated here is an observed result except where it is explicitly cited from
`<implementation_results_dir>/<branch>/build-results.md`. The change set is the ten files listed
by `git diff --name-only` (`aidw/findings.py`, `aidw/stage_registry.py`,
`aidw/workflows/prompt.py`, `prompts/task-review.md`, `design.md`, `docs/workflow-stages.md` and
four test modules); no browser UI and no cloud-provider surface is present.

## 2. Scenarios

### 2.1 The repo's existing tooling (offline, deterministic)

#### Scenario A1 — Frozen install and the full test suite

**Prerequisites**

- `uv` on `PATH` (or invoked by full path, e.g. `~/.local/bin/uv`).
- The toolkit repo checked out at `/Users/phil/software-projects/aidt-workspace/04-X2.1` on
  branch `04-X2.1`, with the X2.1 working-tree changes present (`git status` shows the ten
  modified files and the untracked results directory).
- No Pi model or network model access is needed: the suite fakes the Pi argv/plan.

**Commands / steps**

```bash
cd /Users/phil/software-projects/aidt-workspace/04-X2.1
uv sync --frozen
uv run --frozen pytest
```

**Expected observable result**

- `uv sync --frozen` exits 0; on the tree the build results recorded, it printed
  `Checked 19 packages in 1ms`.
- `uv run --frozen pytest` exits 0 and prints a pytest summary whose passed count equals the
  number of collected tests, with no `failed` and no `error` entries. The build results record
  **2577 passed** for the tree identified as `1e155a8eb6fa`; a tree that has moved since may
  collect a different number, so read the counts rather than comparing to 2577 blindly.
- `pyproject.toml` sets `addopts = "-q -n auto"`, so the run is quiet and parallel; that is the
  normal shape, not a truncated run.

**How to tell pass from fail**

- Pass: exit status 0 **and** a summary line containing only `passed`/`skipped`/`xfailed`
  outcomes, with `0 failed` if a `failed` field appears at all.
- Fail: any non-zero exit, any line containing `failed`/`error`, or a summary that reports
  `deselected`/`no tests ran` (a collection failure hides as an empty run).
- Do not accept "the changed tests passed" as the whole check: the drift pins
  (`tests/test_design_doc.py`, `tests/test_workflow_stages_doc.py`) and the untouched
  workflow tests run in the same invocation and are part of the evidence.

**Cost, permission or destructive warning**

- None: local CPU only, no credentials, no cloud calls, no charge. It writes the managed
  `.venv` and pytest's local cache; no repository-tracked file should change (confirm with
  `git status` afterwards).

#### Scenario A2 — The configuration, agent and prompt gates

**Prerequisites**

- Scenario A1's environment (the synced `.venv`).
- Run from the toolkit repo root, on `04-X2.1`. The change modifies `prompts/task-review.md`
  and `docs/workflow-stages.md`, which these commands and the drift pin police.

**Commands / steps**

```bash
cd /Users/phil/software-projects/aidt-workspace/04-X2.1
uv run --frozen aidw doctor
uv run --frozen aidw agents validate --strict
uv run --frozen aidw prompts check
```

**Expected observable result**

- `aidw doctor`: exit 0 with a summary of the form `24 checks: 0 failed, 2 warning(s)`. The
  build results record exactly that shape, with the two warnings being a dirty working tree on
  `04-X2.1` and a missing `.mcp.json`.
- `aidw agents validate --strict`: exit 0, `11 agent config(s): 0 error(s), 0 warning(s)`.
- `aidw prompts check`: exit 0, `resolved repo prompts: 0 error(s), 0 warning(s)`, and the
  resolved `task-review` prompt pointing at this repo's `prompts/task-review.md` (the toolkit
  default — this repo has no `aidw/prompts/` override tree).

**How to tell pass from fail**

- Pass: all three exit 0; `doctor` reports `0 failed`; `agents validate` and `prompts check`
  report `0 error(s)` and `0 warning(s)` under `--strict`.
- Fail: any non-zero exit, any `FAIL`/`error(s)` count above zero, any `warning(s)` from
  `agents validate --strict`, or a `task-review` prompt resolved from an unexpected origin
  (e.g. a shadowing target file) — that last one means the reviewed prompt is not the one this
  change edited.

**Cost, permission or destructive warning**

- None: read-only local checks, no credentials, no charge. `doctor` may write nothing; the
  other two only print.

#### Scenario A3 — Whitespace check on the diff

**Prerequisites**

- The X2.1 working tree on branch `04-X2.1`, with the changes present.

**Commands / steps**

```bash
cd /Users/phil/software-projects/aidt-workspace/04-X2.1
git diff --check
```

**Expected observable result**

- Exit 0 and **no output**. The build results record this exact outcome for the change set.

**How to tell pass from fail**

- Pass: empty stdout, exit 0.
- Fail: any line naming a file and "whitespace error" (trailing whitespace or space-before-tab),
  or a non-zero exit.

**Cost, permission or destructive warning**

- None: read-only git, no charge.

#### Scenario A4 — The change's own tests, run serially and by name

**Prerequisites**

- Scenario A1's environment. This scenario narrows the suite to the modules the change touches;
  it does not replace A1.

**Commands / steps**

```bash
cd /Users/phil/software-projects/aidt-workspace/04-X2.1
uv run --frozen pytest tests/test_findings.py tests/test_stage_registry.py \
  tests/test_prompt_workflow.py tests/test_design_doc.py tests/test_workflow_stages_doc.py -n0
```

Then, to watch only the X2.1 cases in the workflow module:

```bash
uv run --frozen pytest tests/test_prompt_workflow.py -k x21 -n0
```

`-n0` is the documented serial override for the suite's default `-n auto` (comment beside
`testpaths`/`addopts` in `pyproject.toml`); the added `-q` in `addopts` is why output is terse.

**Expected observable result**

- Both invocations exit 0. The `-k x21` selection matches cases present in the changed
  `tests/test_prompt_workflow.py`: the alias-continues case
  (`test_x21_resolution_verdict_alias_continues_the_loop`), the rendered-label case
  (`test_x21_rendered_reviewer_prompt_names_the_verdict_label_for_later_rounds`) and the four
  fail-closed variants (`test_x21_fail_closed_variants_still_stop`, parametrised
  `not-resolved`, `newly-contradicted`, `absent`, `unrecognised-value`).
- Each case drives the workflow with a faked `run_stage`; no Pi model is invoked, so no spend
  occurs.

**How to tell pass from fail**

- Pass: exit 0, and the `-k x21` line reports a non-zero number of passed tests (a `no tests
  ran` result means the selection matched nothing and proves nothing).
- Fail: any failure in the selection, or a zero-test selection.
- The discriminating assertions to look for in a failure report are the ones this change owns:
  the alias case expects the loop to continue (exit 0, gate `approved`), while each fail-closed
  variant expects exit 3, gate `denied` with mechanism `review-loop`, and
  `unparsed_resolutions=` present in the gate detail.

**Cost, permission or destructive warning**

- None: local CPU and temporary directories only; the tests fake Pi and clean up their temporary
  repos. No credentials, no charge, no repository writes.

### 2.2 Custom CLI commands and library probes (offline, deterministic)

These probes call the changed modules directly. They are `python` invocations against the
synced environment, not the workflow, so they create no run, branch, worktree or state.

#### Scenario B1 — The delta brief asks for the literal label

**Prerequisites**

- Scenario A1's environment (`uv` available, dependencies synced).
- Run from the toolkit repo root; `aidw.stage_registry` is importable from the managed
  environment.

**Commands / steps**

```bash
cd /Users/phil/software-projects/aidt-workspace/04-X2.1
uv run --frozen python -c "from aidw.stage_registry import DELTA_BRIEF_INSTRUCTION; print(DELTA_BRIEF_INSTRUCTION)"
```

**Expected observable result**

- The printed instruction contains the literal sentence requiring
  `Verdict on this finding: <resolved|not resolved|newly contradicted>` on its own line, and
  the clause that "the label must be exactly `Verdict on this finding`", while keeping the
  pre-existing text about stating a per-finding resolution verdict of exactly `resolved`,
  `not resolved` or `newly contradicted` before any new finding.

**How to tell pass from fail**

- Pass: the exact canonical label string appears inside the printed instruction, together with
  the three value tokens.
- Fail: the canonical label is absent, the instruction asks for an alias (for example
  `Resolution verdict:`) instead of the canonical label, or the rest of the instruction has
  been replaced rather than extended.
- Do not judge on the word "label" alone: the check is the exact spelling
  `Verdict on this finding`.

**Cost, permission or destructive warning**

- None: a pure constant import and print; no I/O beyond stdout, no charge.

#### Scenario B2 — The rendered review prompt names the fourth plain label, scoped after round 1

**Prerequisites**

- Scenario A1's environment.
- Run from the toolkit repo root, where `prompts/task-review.md` exists.

**Commands / steps**

```bash
cd /Users/phil/software-projects/aidt-workspace/04-X2.1
uv run --frozen python -c "
from pathlib import Path
from aidw.prompts import render_prompt_file
text = render_prompt_file(Path('prompts/task-review.md'), ['docs/task-prompts/example-prompt.md'])
print(text)
"
```

The single argument is the value substituted for the prompt's `$1` (`task-prompt-file`, declared
in `prompts/task-review.md`'s Variables section); any path string renders, and no file at that
path is read by `render_prompt_file`.

**Expected observable result**

- The "Keep the labels plain" paragraph names the label as "the fourth plain label", says
  "On any round after the first", and says "Round 1 has no previous finding, so it never
  carries that line", quoting the plain line as
  ``Verdict on this finding: <resolved|not resolved|newly contradicted>`` with no bold or
  backticks around the label.
- The finding-format code block earlier in the prompt still has exactly its pre-existing labels
  (`Priority`, `Confidence`, `What I found`, `Why it matters`, `Trigger and effect`, `Where`,
  `Suggested fix`, `Kind`); the verdict label is **not** added to that block.

**How to tell pass from fail**

- Pass: all four phrases present — "fourth plain label", "On any round after the first",
  "Round 1 has no previous finding", and the exact label line — **and** the verdict label absent
  from the ```text finding-format block.
- Fail: the label is presented as a round-1 requirement (no scoping sentence), the label is
  bolded or backticked in the required line, or the label has been inserted into the
  finding-format block (that would change the round-1 contract and the parser's label set).
- A prompt that merely mentions "verdict" without the exact canonical label fails.

**Cost, permission or destructive warning**

- None: reads one file in this repo and prints it; no charge, no writes.

#### Scenario B3 — The parser accepts the closed alias list and counts unparsed verdicts

**Prerequisites**

- Scenario A1's environment.
- Run from the toolkit repo root. The probe reads no repository file; the review text is typed
  into the heredoc.

**Commands / steps**

```bash
cd /Users/phil/software-projects/aidt-workspace/04-X2.1
uv run --frozen python - <<'PY'
from aidw.findings import (
    RESOLUTION_LABEL,
    parse_review_findings,
    partition_findings,
    unparsed_resolution_count,
)

BLOCK = """Priority: Should fix
Confidence: 4
What I found: The deliverables omit the renamed path.
Why it matters: A reader lands on a missing file.
Trigger and effect: After the rename the pointer is dead.
Where: docs/task-prompts/example-prompt.md, Deliverables.
Suggested fix: Add the path update to the deliverables.
{verdict}
"""

# 1. Each accepted spelling clears the finding; the whole-review declaration line does not
#    change that.
for label in (RESOLUTION_LABEL, "Resolution verdict", "Finding verdict"):
    text = (
        BLOCK.format(verdict=f"{label}: resolved. The path is updated.")
        + "\nVerdict: Approve — both prior findings resolved.\n"
    )
    parsed, problems = parse_review_findings(text)
    blocking, non_blocking = partition_findings(parsed)
    print("accepted:", label, "problems=", problems,
          "resolutions=", [f.resolution for f in parsed],
          "blocking=", len(blocking), "unparsed=", unparsed_resolution_count(blocking))

# 2. An absent verdict line leaves the finding blocking and is counted as unparsed.
parsed, problems = parse_review_findings(BLOCK.format(verdict=""))
blocking, _ = partition_findings(parsed)
print("absent: problems=", problems,
      "resolutions=", [f.resolution for f in parsed],
      "blocking=", len(blocking), "unparsed=", unparsed_resolution_count(blocking))

# 3. Bare `Verdict:` is the whole-review declaration line, not a per-finding alias.
parsed, problems = parse_review_findings(
    BLOCK.format(verdict="Verdict: resolved. This must not clear the finding.")
)
blocking, _ = partition_findings(parsed)
print("bare verdict: problems=", problems,
      "resolutions=", [f.resolution for f in parsed],
      "blocking=", len(blocking), "unparsed=", unparsed_resolution_count(blocking))
PY
```

**Expected observable result**

- Three `accepted:` lines, one per spelling, each with `problems= []`,
  `resolutions= ['resolved']`, `blocking= 0`, `unparsed= 0`. The trailing
  `Verdict: Approve — …` line must not change the resolution.
- One `absent:` line with `problems= []`, `resolutions= ['']`, `blocking= 1`, `unparsed= 1` —
  an absent verdict is not a parse error (Z8's fail-closed rule) and is counted.
- One `bare verdict:` line with `problems= []`, `resolutions= ['']`, `blocking= 1`,
  `unparsed= 1` — the declaration line is not accepted as a per-finding label.

**How to tell pass from fail**

- Pass: every `accepted:` line shows `resolutions= ['resolved']` and `blocking= 0`; both the
  `absent:` and `bare verdict:` lines show `resolutions= ['']` and `unparsed= 1`; no line shows
  a non-empty `problems`.
- Fail: an accepted spelling yields `['']` (the alias is not recognised), a `problems` entry is
  non-empty (a wording quirk must not fail an otherwise valid review), or either fail-closed
  line yields `['resolved']` — the last is the regression this change exists to prevent.
- The discriminator between pass and a plausible-looking failure is the `resolutions=` field,
  not the exit status: this probe prints and exits 0 either way.

**Cost, permission or destructive warning**

- None: pure parsing in memory, no file written (the heredoc is stdin), no charge. If you
  redirect the output to a file, delete that file afterwards.

#### Scenario B4 — Live `aidw prompt` round 2: the delta brief asks for the label

**Prerequisites**

- A **target repo** (not the toolkit checkout) that the toolkit can resolve: a git repo with a
  configured roadmap under `paths.roadmap_dir` and an unchecked task with a reviewable prompt.
- Pi installed and configured with a reachable model provider — a real run invokes the model.
- The control worktree on the target's base branch (`main`) with a **clean** working tree; the
  workflow creates the task branch and its worktree itself.
- Enough review budget for at least two rounds: `max_revisions` defaults to 3, and round 2 is
  the first round that receives the delta brief. A task whose round 1 raises findings is what
  makes round 2 run; a task approved in round 1 never shows the brief.
- Permission to create a branch, a worktree and a commit in the target repo, and to spend on
  model calls.

**Commands / steps**

```bash
# in the target repo's control worktree, on main, clean
aidw tasks --todo
aidw tasks --show "<phase> <epic> <task>"
aidw prompt <phase> <epic> <task> --require-approval
```

Take the run id from the command's own output or from `aidw runs list`, then locate the run
directory from `aidw runs show <run-id>` (the `out:` line names
`…/runs/<run-id>/stages/<stage>.out.txt`; the run directory is its grandparent). Inspect the
round-2 reviewer prompt:

```bash
grep -n "Verdict on this finding" "<run directory>/prompts/task-review-2.rendered.md"
grep -n "resolution verdict" "<run directory>/prompts/task-review-2.rendered.md"
```

`prompts/<stage>.rendered.md` is the documented artifact path under a run directory, and the
delta brief is appended to a later round's prompt by the workflow
(`aidw/workflows/prompt.py` calls `stage_registry.render_delta_brief` for rounds whose registry
brief is the delta brief). The exact run directory and repo slug are machine-specific; take
them from `aidw runs show`, never assume a fixed path.

**Expected observable result**

- Round 1 runs `task-prompt` then `task-review-1`; because round 1 raised findings, a fix batch
  runs and then `task-review-2` runs.
- `prompts/task-review-2.rendered.md` contains the delta brief: the instruction requiring
  `Verdict on this finding: <resolved|not resolved|newly contradicted>` on its own line, a
  `### Previous review` section, and a `### Prompt diff since that review` section.
- The reviewer's round-2 output either restates each previous finding under the canonical label
  (in which case the loop continues) or restates it under one of the two recognised aliases
  (`Resolution verdict`, `Finding verdict`), which the parser also accepts. Either way the run
  does not take the M2 stop for a finding that was genuinely resolved.

**How to tell pass from fail**

- Pass: the round-2 rendered prompt contains the exact canonical label line and the label
  instruction; the run's output does not report `approved but reported N blocking finding(s)`
  when the reviewer marked every blocking finding `resolved`.
- Fail (contract): the round-2 rendered prompt lacks the canonical label, asks with an alias
  instead, or is a copy of the round-1 prompt with no delta brief at all.
- Fail (behaviour): a round-2 review that restates every blocking finding as
  `Resolution verdict: resolved` still ends in the M2 stop — that is exactly the
  `20261128T110942Z-04-B2.1-prompt` failure the change repairs.
- Inconclusive, not a pass: the run approves in round 1, so no round-2 prompt exists. Re-run the
  scenario on a task whose round 1 raises at least one finding.
- The discriminator is the content of `task-review-2.rendered.md`, not the run's exit code: a
  successful approval can also be a run the brief never had to ask for.

**Cost, permission or destructive warning**

- **Paid and slow.** Every stage is a real Pi model call. The build results cite the failed live
  run at roughly 11 minutes and about $0.53, and this scenario costs at least one review round
  more than a single-round approval.
- **Creates state.** The workflow creates a task branch and worktree in the target repo and, on
  approval, commits the reviewed prompt on that branch. A blocked run leaves the prompt
  uncommitted and the run `BLOCKED`; use `aidw prompt --resume` or settle it deliberately — do
  not delete a blocked run's worktree without deciding what to keep.
- **Credentials.** Model-provider credentials and (for a real target repo) repo write permission
  are required; the guide neither supplies nor names them.
- No cloud-provider (AWS) resource is created by this scenario.

#### Scenario B5 — Live M2 stop: the diagnosis is present and the routing is unchanged

**Prerequisites**

- Everything in B4, plus one condition the workflow cannot be told to produce: a round-2 review
  that declares `Approve` while at least one `must-fix`/`should-fix` finding carries **no
  recognised verdict line** (absent, or an unrecognised label or value). No CLI flag injects
  review text, so this scenario is conditional on such a review occurring.

**Commands / steps**

If such a run occurs, read the three places the same summary is recorded:

```bash
# the run's stderr/stdout, shown by the workflow itself
# the run log
grep -n "unparsed_resolutions" "<run directory>/run.log"
# the gate record
grep -n "unparsed_resolutions" "<run directory>/state.json"
```

Then confirm the run's outcome:

```bash
aidw runs show <run-id>
```

**Expected observable result**

- The workflow exits 3 and the run status is `BLOCKED`.
- stderr still contains the pre-existing message
  `task review approved but reported N blocking finding(s)` and the
  `findings_summary` breakdown (for example `2 should-fix`), followed by the appended
  `; N carry no recognised Verdict on this finding: line, so their verdicts were never read`.
- The `approve-task-prompt` gate is recorded `denied` with mechanism `review-loop`, and its
  `detail` summary ends with `; unparsed_resolutions=N`. The same summary appears on stdout and
  in `run.log`.
- When verdicts *did* parse but remained blocking (`not resolved` / `newly contradicted`), the
  count is `0`; when they did not parse, the count equals the number of blocking findings with
  no parsed verdict.

**How to tell pass from fail**

- Pass: all four of — exit 3 / `BLOCKED`; both original substrings still present; the appended
  unread-count sentence present; `unparsed_resolutions=N` in the gate detail, `run.log` and
  stdout — with `N` equal to the blocking findings whose verdict lines were absent or
  unrecognised.
- Fail: any original substring was replaced instead of extended; the count is missing from any
  of `run.log`, stdout or the gate detail; the count is non-zero when every blocking finding
  carried a parsed `not resolved`/`newly contradicted` verdict; or the count appears on a
  non-M2 exit (for example an approval), which the change explicitly forbids.
- **Unconfirmed:** this guide cannot tell you how to make a live reviewer omit or mislabel the
  verdict line. Treat a live trigger as opportunistic; the deterministic exercise of this
  scenario is Scenario A4's four `test_x21_fail_closed_variants_still_stop` cases, which assert
  these exact observables with a faked reviewer.

**Cost, permission or destructive warning**

- **Paid and slow**, as B4: real model calls per stage, with the entire round's spend already
  incurred before the stop is visible after the fact.
- **Destructive if handled carelessly.** The stop deliberately leaves the prompt uncommitted and
  the run `BLOCKED`. Do not `aidw worktree remove` without `--force` until you have decided
  whether the run will be resumed; `--force` discards the uncommitted prompt, and the state
  directory is the only record of the review.
- Credentials as B4. No cloud-provider resource is created.

### 2.3 Browser UI flows — none in this change

No scenario is listed: no changed file, build-results row or task-prompt statement names a web
route, page, screen or browser interaction. `git diff --name-only` on this branch is ten files,
all Python, Markdown, prompt text or tests. A browser scenario here would be invented, so it is
omitted rather than marked unconfirmed.

### 2.4 External actions (cloud providers, e.g. AWS) — none in this change

No scenario is listed: nothing in the change set or the task prompt creates, reads, mutates or
tears down a cloud resource, bucket, role, ARN or deployed stack. The only external service a
scenario touches is the Pi model provider in Scenarios B4 and B5, and that is a model call, not
an infrastructure action.

## 3. Teardown

Run this after Scenarios B4/B5; Scenarios A1–A4 and B1–B3 create no branch, worktree, run
record, fixture, seed data or cloud resource.

1. **Find what the live run created** (in the target repo):

   ```bash
   aidw worktree list
   aidw runs list
   ```

   The task branch/worktree is named after the task (the roadmap entry's branch, printed by
   `aidw tasks --show "<phase> <epic> <task>"`). Use the names you see, not a guessed path.

2. **Remove the task worktree** (refuses a dirty tree or an unmerged branch — that refusal is
   the safety check, so read it rather than reaching for `--force` first):

   ```bash
   aidw worktree remove <branch>
   ```

   `--force` overrides both refusals and **discards uncommitted work**; if the run was blocked,
   decide first whether you want to keep the reviewed prompt.

3. **Delete the branch only if you mean to discard its commit.** If the reviewed prompt was
   committed and you do not want it, run `git branch -D <branch>` from the target's control
   worktree. This is irreversible for that branch; the change under review does not require it,
   so leaving the branch in place is the safer teardown.

4. **Delete the run directories you do not want to keep**:

   ```bash
   aidw config show   # prints "state root: <path>"
   ```

   Run directories live at `<state root>/<repo-slug>/runs/<run-id>/` and are machine-local
   (never committed). Deleting one destroys its `state.json`, `run.log`, rendered prompts and
   stage outputs — the only record of what the model actually wrote. Keep them if the run is
   evidence for a failure you are investigating.

5. **Restore the target repo.** Confirm `main` is the checked-out branch in the control
   worktree and that `git status` is clean; if a blocked run left an uncommitted prompt in the
   task worktree, either resume the run or remove the worktree deliberately (step 2), not
   silently.

6. **Local caches and environment.** Scenarios A1–A4 may write the managed `.venv`, pytest's
   cache and `__pycache__`; these are not repository-tracked, so `git status` on this branch
   should still show only the ten modified files and the results directory. The guide sets no
   environment variables, so there is nothing to unset. B3's heredoc writes no file; delete any
   output file you redirected it to.

7. **This guide itself** leaves the tree unchanged: it is a new file under
   `<implementation_results_dir>/<branch>/` and modifies no code, test, spec, roadmap,
   architecture, build-results or summary file.

## 4. Could not be exercised in this environment

- **No browser UI and no cloud-provider surface exists in this change.** Anything claiming to
  exercise one would be fabricated. Should a future surface appear, it would need a browser and
  a paid account respectively — neither is in the change set (`git diff --name-only`).
- **A live round-2 delta brief (Scenario B4) cannot be run from a bare toolkit checkout.** It
  needs a target repo with a roadmap and an unchecked reviewable task, Pi installed with a
  reachable model provider and credentials, a clean `main`, and a spend budget. The environment
  that exercises it is an operator workstation configured for a real target repo; the toolkit
  repo alone has no such task to run.
- **The live M2 stop (Scenario B5) cannot be induced deterministically.** There is no CLI flag
  or documented seam that injects reviewer text into a run, so whether a live review omits or
  mislabels its verdict lines is up to the model. The deterministic exercise is the four
  `test_x21_fail_closed_variants_still_stop` cases in `tests/test_prompt_workflow.py` plus the
  parser pins in `tests/test_findings.py`, run by Scenario A4. A live confirmation requires an
  operator to happen to observe such a review, with the spend B5 warns about.
- **The reported live failure cannot be replayed verbatim.** The
  `20261128T110942Z-04-B2.1-prompt` review text lives in machine-local run state, not in the
  tree; the closest recorded reconstruction is the test fixture `X21_REPORTED_ROUND` in
  `tests/test_prompt_workflow.py`, which Scenario A4 runs. Replaying the original needs the
  original run directory on the machine that produced it.
- **Live model wording is not assertable by hand.** B4 can confirm that the brief *asks* for the
  canonical label, but not that a given reviewer writes it; only repeated live runs would give
  that evidence, at per-run cost.
- **`aidw doctor`'s warnings are environment-specific.** The build results record two warnings
  (dirty working tree on `04-X2.1`, missing `.mcp.json`); your machine may legitimately differ,
  so the pass criterion is `0 failed`, not the exact warning count.
- **No `unverified` row is carried over.** The build results record every gate as passed and
  mark the Build row not-applicable (this repo declares no build command); no row is marked
  `unverified`, so this guide carries no unverified outcome forward. What the build results
  establish by inspection rather than by a gate — that `aidw/verdict.py`, `parse_verdict`, M3
  and the enumerated "no new surface" list are untouched — is likewise not re-verified here;
  Scenario B1/B2/B3 and A4 cover the touched surfaces, and a reviewer inspecting the diff covers
  the untouched ones.
