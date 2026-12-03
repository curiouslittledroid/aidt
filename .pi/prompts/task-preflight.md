---
description: Preflight one roadmap task before `aidw prompt` renders its prompt — verify its citations, premises and prerequisites against this repository, return a readiness verdict with the blockers named, save the report to docs/implementation-results/<phase>-<task>/preflight.md, and then ask the owner whatever decision the verdict could not make itself
argument-hint: "<phase> <task> [focus]"
---

# Preflight a roadmap task

Diagnose one roadmap task **before** `aidw prompt` authors its prompt. This answers the question
`aidw prompt`'s own preflight cannot: *is this task actually buildable from the specs as they
stand today, and is the roadmap entry still true?*

`aidw prompt` already refuses on unticked predecessors (exit 4), a stale base (exit 4) and a
cited spec section that is missing, unlocatable or empty (exit 3) — design §8.1. Those checks
prove the *entry is legible to AIDW*, never that it is *correct*. This pass verifies the entry's
factual claims against the tree, and its Done-when against the roadmap position.

**This is not an AIDW stage.** `prompts/` is AIDT's product prompt library; `.pi/prompts/` is
for human-run diagnostics, and this file is the second kind. It must never be added to
`REQUIRED_PROMPTS` (`aidw/inventory.py`), and nothing under `prompts/` may reference it —
`inventory.FOREIGN_PREFIX` fails `aidw prompts check` on that.

**Hard rules.**

- **Diagnose, do not fix.** Do not implement, do not author the prompt, do not record
  implementation results, and **do not edit the roadmap entry** — `docs/tasks/*.md` is byte-
  exclusively owned by `update-roadmap` (`I7`), design §17 Z13 and `aidw/conventions.md`. When a
  finding needs one, propose the exact text and stop. Asking the owner to settle a decision (§10) is
  in scope and is not fixing: the answer is recorded in the report, never applied to the roadmap.
- **Never assert a state from memory.** Every claim carries `path:line`, a spec quote, or a
  command you actually ran. "The tests pass" is not evidence; the command and its output are.
- **Record what held, not only what broke.** The premises you checked and found correct are half
  the deliverable — they are what lets the next reader trust the verdict.
- **Preserve unrelated work.** `git status --short` first. Never stash, reset `--hard`, `git
  clean`, force-push, merge, or commit. This repo never merges a PR; the delivery pipeline does.
- **Read-only outside the repo's tracked files.** `gh` only for reads. Run state (`runs/`,
  `.aidw/`) is machine-local and never committed. Exactly **one** write is this prompt's own:
  the preflight report at `docs/implementation-results/<phase>-<task>/preflight.md` (§9, which §10
  may update in place). Every other path is read-only, and one write means one file — creating its
  directory is the only other filesystem mutation permitted — **unless** the owner answers a §10
  question by asking for the changes to be made: then, and only then, the amendment texts the
  report proposed may be written to a branch and committed there (never to `main`, never pushed,
  never merged), and nothing else.
- **Never invoke a real Pi model.** No `aidw <workflow>` run without `--dry-run`, no
  `aidw exec`, no plain `pi`. A preflight that spends tokens has already failed its own rule.

## Variables

- `$1` — the phase: `07`, `7`, or `Phase 7`. Normalise to the zero-padded two-digit form the
  roadmap filename and `aidw prompt` require (`07`). Missing ⇒ stop and ask; do not pick a phase.
- `$2` — the task id: `C2.1`, `E5.4`, `E2`. Missing ⇒ stop and ask. The epic is derived from the
  id (`C2.1` → `C2`, `E2` → `E`) per `docs/roadmap-format.md` §5 (`derive_epic`); do not ask for
  a third positional.
- `$3`+ — optional focus: a specific worry to chase (`"the pointer's fallback"`), or `--deep` to
  run the code-premise pass exhaustively rather than only where the task text makes a claim.

If `aidw tasks --phase <phase>` shows more than one entry matching `$2`, stop and show the
candidates. If the entry is already `[x]`, this is **not** a preflight — stop and say so.

## 0. Environment first

```bash
git status --short            # uncommitted work: preserve it, never clean it
git branch --show-current     # a real `aidw prompt` run requires the base branch, clean tree
git worktree list             # a leftover task worktree/branch changes the run's starting point
```

Note the branch and any dirty paths; they matter twice — a real run refuses from a non-base or
dirty control tree (exit 4), and a pre-existing `07-C2.1` branch or worktree changes whether the
planned run creates one or reuses one. Report these as **environment**, not as task findings.

This repo has **no** `aidw.config.yaml` yet (C2.1, C7.2), so toolkit defaults apply:
`paths.roadmap_dir` is `docs/tasks`, `paths.task_prompts_dir` is `docs/task-prompts`, and
`Design N` resolves to **§N of the root `design.md`** because no `paths.specs_dir` is declared.
If that has changed since, read the resolved config (`uv run aidw doctor` prints its path and
provenance) before trusting any path below.

## 1. Locate and read the task

```bash
uv run aidw tasks --phase <phase>                       # the phase's entries in file order
uv run aidw tasks --show "<phase> <epic> <task>"        # File: <phase file>:<line>, Done when, Specs
uv run aidw tasks --validate                            # format errors, file:line:rule
```

Parser guard (run it after *reading* the entry — a missing period after an id silently collapses
every id in the file and makes `aidw prompt` exit 2 with "roadmap task not found"):

```bash
uv run python -c 'import pathlib; from aidw.roadmap import load_tasks; t=load_tasks(pathlib.Path("docs/tasks"), "[0-9]* - *.md"); assert t, "no tasks parsed"; bad=[x.task for x in t if "." not in x.task]; assert not bad, f"MISPARSE: {bad}"; print(f"{len(t)} tasks, none collapsed")'
```

Read the **whole** entry in `docs/tasks/<NN> - <Phase>.md` — the headline sentence, every
`- Done when:` continuation line, and every `- Deliverable:` / `- Tests:` / `- Notes:` bullet.
The field bullets are where the traps live: `Notes:` carries "Depends on …", "Gate impact",
citation traps and prompt-fixed decisions the Done-when assumes. Record:

- its checkbox state — already `[x]` is a **stop**, not a preflight; check
  `docs/implementation-results/<phase>-<task>/` and `docs/task-prompts/<phase>-<task>-prompt.md`
  exist before concluding the tick is stale;
- its epic intro prose and any "Depends on …" the entry or its epic names. There is **no
  dependency graph** (design §11, decision F4): the only enforced ordering is "every earlier
  entry in the same phase file is ticked", and every other prerequisite is prose. Verify each
  named prerequisite's checkbox yourself — a prerequisite listed as satisfied but still `[ ]`
  is a **Blocker**;
- whether the entry names a "Gate impact:" line or not, and whether its scope in fact needs one
  (§6).

## 2. Let AIDW's own preflight answer its half

Run the real prompt workflow as a plan — the dry run evaluates the same predecessor and
cited-spec checks a real run refuses on, creates no run state (design §17 Z14) and never invokes
Pi:

```bash
uv run aidw prompt <phase> <epic> <task> --dry-run --no-fetch
```

Clean output reads like:

```text
[dry-run] a real run requires the base branch `main` (currently `<branch>`).
[dry-run] no incomplete predecessors in `<NN> - <Phase>.md`.
[dry-run] no cited-spec-section problems for `<task>`.
```

Cite its real output verbatim. A refusal here is already a Blocker (the codes are 4 =
predecessor/base, 3 = cited spec, 2 = config/agent/stage list); do not re-derive it by hand, and
say which of the three it is. `--no-fetch` keeps it offline; drop it only if the freshness of
`origin/<base>` is itself a questioned premise, and say so.

Then do the part it cannot do: §3–§6.

## 3. Read every cited spec section in full

The entry cites through **two independent channels** (`docs/roadmap-format.md` §8) and both must
be checked:

- `Design N` / `Design N.M` in the entry's detail or first `Done when:` line →
  `design.md` §N (no `paths.specs_dir` here, so this is a *section*, not a document);
- a `<NAME>.md` filename token plus a trailing `§M` or `D<nn>` → the resolved file and section,
  e.g. `EXTRACTION.md §3.4`, `docs/workflow-stages.md`, `docs/chain-contract.md`.

Open each one and read the cited section — not the spec's title, not your memory of it. For each
citation produce one row:

| Citation | Exists? | Says what the task claims? | Evidence |
|---|---|---|---|

Four failures to look for, all of which have happened here:

1. **The citation is wrong or has moved** — the section number no longer holds that rule, or the
   number belongs to another document (`Design 3.4`/`3.5`/`3.11` do not exist: `design.md` §3
   stops at 3.3, and those numbers are `EXTRACTION.md`'s).
2. **The citation exists but is silent** on the thing the task needs — a section number with no
   schema, no key name, no algorithm. That is finding class *Owner decision* (§5), never a
   licence to invent.
3. **The entry cites a document that does not exist yet** — a doc, module, flag or config key
   that a later unchecked task creates. A document the task itself creates cannot be cited at
   all: a bare filename in the task line or `Done when:` must resolve *now*, so the exact output
   path belongs in `Deliverable:`, which the citation scan does not read (C1.1's Notes record
   this trap). Verify every "including X" against the roadmap, never assume it.
4. **The citation cannot resolve uniquely** — `_locate_doc` matches by basename and prunes only
   `.git`, `.venv` and `node_modules`, so several `AGENTS.md` files (root plus `agents/*/`) and
   any stray `README.md` (a copy under `.pytest_cache/` counts) make a doc ref unavailable. Cite
   `design.md` sections or `EXTRACTION.md §N` instead.

## 4. Decision rows, contracts and drift

For every cited section and every `Notes:` claim about a decision:

- **`design.md` §17 is the resolved-decisions log.** Rows D1–D24, R1–R18, A/B/C/E/F/G/H/I/J/K/M/
  S and `Z<n>` are settled and kept; a new decision is **appended as a new row**, never folded
  into, renumbered or reused (`aidw/conventions.md`). A task that records a decision claims the
  **next free `Z` number** — never hardcode a future number in the roadmap (C1.1's Notes), and
  never trust an entry's literal `Z<n>`: `Z13`, `Z14` and `Z20` each record a roadmap entry
  pointing at the wrong row. Grep `design.md` for the id and say what the row *now* means.
- `tests/test_design_doc.py` pins rows **by task id, never by `Z` number**. If the task must add
  or amend one, check what that file already asserts — it will fail before any agent notices.
- Check the live contract documents for the rule the task builds on: `docs/chain-contract.md`
  (C1.1's new contract), `docs/workflow-stages.md`, `docs/target-repo-config.md`,
  `docs/roadmap-format.md`. `design.md` §8.6 is being reduced to a pointer plus I1/I2/H3.3 — an
  entry citing the old §8.6 body after C1.1 is **stale task text**.
- Check `docs/migration/prompt-classification.md` when the task edits a prompt: the byte-frozen
  buckets and class-(v) reclassifications carry `tests/test_prompt_classification.py` pins that a
  task silently breaks (C1.3 and G1.1 both did).
- Check `design.md` §18's open items and `EXPLICIT-RESOURCES.md` — the latter is **planned
  future state, not implemented**, so a task that cites it as current behaviour is stale.
- Check the task's own text for retired ids and superseded wording: a pointer to a `Z`/`R`/`D`
  row, a function or a document that no longer exists is finding class *Stale task text*.

## 5. Verify the task's premises against the code

This is the pass that earns the run. Enumerate **every** factual claim the task text and its
Done-when make about this repository, then check each one. Typical claim shapes here:

- *ownership*: "`I7` ticks the checkbox", "`resolve_prompt` fails closed", "`I3` never edits the
  roadmap", "the loader refuses unknown keys" → read the code;
- *absence*: "no chain is hardcoded", "`aidw/workflows/run.py` is deleted", "nothing writes run
  state on a dry run", "no fallback to the default location" → grep for the positive; absence
  claims rot fastest;
- *existence*: the module, function, CLI flag, token, config key or doc the Done-when asserts
  against — does it exist **now**, and will it exist at **this** point in the roadmap? (C7.2
  asserts an `aidw.config.yaml` that only C7.2 creates; C7.1 deletes `aidw/workflows/run.py`,
  which earlier entries still name.) Check `uv run aidw <cmd> --help` for a flag rather than
  trusting prose.
- *infrastructure and config*: a key's real home — stage fields live in `aidw/target_config.py`
  (`STAGE_KEYS`/`StageConfig`), **not** `aidw/config.py` (agent config) — plus its mirror in
  `docs/schema/aidw-config.schema.json` and `docs/target-repo-config.md`;
- *counts and inventories*: "five gates green" means exactly the five commands in `AGENTS.md`;
  adding one changes `AGENTS.md`, the count in every Done-when, and CI. A new prompt or script
  also owes a `REQUIRED_PROMPTS`/`REQUIRED_SCRIPTS` entry;
- *half-implemented idioms*: a prior task that shipped one half of a pattern — a registry default
  with no config override, a `when=` token evaluated on only one dispatch path (`Z11`/`Z12` had
  to cover both the serial and `--parallel` path), a `when_paths` default with no doctor warning.
  Check both halves.

Use the narrowest command that answers the question and cite it. Record, per claim: verified /
false / undecidable, with `path:line`. Then answer two cross-cutting questions:

- **Is the Done-when testable with what exists at this point in the roadmap?** A Done-when that
  asserts `aidw run --list` works purely from config, before the engine exists, cannot be met.
  Where it says "asserted per <thing>", that thing must be **enumerated** — say so and propose
  the enumerated version.
- **Does the task quietly require a decision the specs never made?** Two documents disagreeing
  about the same mechanism (which store a token reads; who owns a marker; whether a default
  merges or replaces) is finding class *Owner decision* — present the options and their costs.
  Do not choose one in this run.

## 6. Gates and conventions the implementation will hit

Not every row applies; check the ones the task's scope touches and say which you skipped and why.

- **The five gates, exactly** (`AGENTS.md` "Gates — run exactly these, and only these"):
  `uv sync --frozen`, `uv run --frozen pytest`, `uv run aidw doctor`,
  `uv run aidw agents validate --strict`, `uv run aidw prompts check`. No linter, formatter or
  type-checker exists and none may be added inside an unrelated task (design §15). Record a gate
  through the run instead of paying twice: `uv run aidw gate run suite -- uv run --frozen pytest`
  (`--ignore` only for a path the command genuinely cannot read — a document another stage
  writes — never for source, tests, config or lockfiles).
- **A stale lockfile is a build failure.** A new dependency means editing `pyproject.toml` **and**
  re-syncing `uv.lock` in the same change, because CI runs `--frozen`.
- **Tests** (design §15): `pytest` is the only verification; **no test may invoke a real Pi
  model** — fake the argv/plan and assert it; `--dry-run` is the primary integration seam;
  `GIT_IDENTITY` from `tests/conftest.py` instead of per-repo `git config`; do not leave
  `*-pytest-*` state under `runs/`.
- **Gate impact** (H10): a task touching a checker, status vocabulary, `when=` token, config key,
  prompt inventory or CI gate owes a "Gate impact:" line and the matching doc re-baseline. The
  drift-checked suites are `tests/test_workflow_stages_doc.py`,
  `tests/test_target_repo_config_doc.py`, `tests/test_design_doc.py`,
  `tests/test_prompt_classification.py`, `tests/test_prompt_neutrality.py`,
  `tests/test_agent_guidance_neutrality.py`, `tests/test_packaging.py`,
  `tests/test_conventions_injection.py`, and `tests/test_baseline_verbatim_golden.py` (the D5
  freeze, which needs the `baseline-verbatim` tag — full history, never a shallow clone).
- **Prompts and agent configs are the product contract.** Editing one is a behaviour change:
  `aidw prompts check` and `aidw agents validate --strict` must stay green. Tool allowlists are
  deny-by-default, and `task-reviewer`/`code-reviewer` stay read-only (`READ_ONLY_AGENTS`,
  `aidw/config.py`) — never grant a write tool to either.
- **Two roots, one direction each.** The toolkit root resolves from the installed package, the
  target root from git/cwd/`--repo`; neither is derived from the other's cwd. Inside this repo
  `aidw/` is Python; inside a target repo `aidw/` is configuration.
- **The conventions channel.** `aidw/conventions.md` (this repo's own) is injected into five
  prompts (`aidw/prompts.py:CONVENTIONS_PROMPTS`) and declares the traceability artefacts and
  the roadmap-ownership rule. A task that changes that artefact list must update it.
- **Terminology.** Phase 07's vocabulary is settled: C1.1 writes it into
  `docs/chain-contract.md`, and a later task that needs to change a term amends that document in
  the same PR rather than inventing a synonym. A task text introducing a second name for
  `step`/`chain`/`token`/`precondition` is a finding.
- **Existing prompt.** `ls docs/task-prompts/ | grep -i "<phase>-${2}"`. A prompt is a derived
  artifact: if one exists and the entry changed, say whether it is reusable or must be
  regenerated — never edit it here.
- **Layering.** `design.md` is authoritative, `README.md` is the operator guide (some sections
  still read pre-extraction), `EXPLICIT-RESOURCES.md` is planned, `docs/migration/EXTRACTION.md`
  is the plan of record, `docs/schema/` is a placeholder owned by later tasks.

## 7. Verdict

One of four, stated in the first line of the report:

- **READY** — no Blocker, no Owner decision; the entry is accurate and its citations hold.
- **READY WITH NOTES** — buildable now; stale text or traps to carry into the prompt.
- **NEEDS A DECISION FIRST** — the specs do not fix a decision the implementation needs. Name
  the decision, the section of `design.md` (or of `docs/chain-contract.md`) that must state it,
  and the §17 row — next free `Z` — that must record it. Do not settle it here — §10 asks the
  owner and records their answer.
- **BLOCKED** — a prerequisite is unticked, a cited section is missing, or a premise is false in
  a way the task cannot work around.

## 8. Deliver

These eight items are streamed to the screen, in this order; §9 then persists the same report to
the task's implementation-results folder, and §10 asks the decisions the pass could not make.

1. **Verdict**, then a one-paragraph why.
2. **Findings table** (§5's classes), every row with evidence.
3. **Premises verified** — the claims you checked that held, with `path:line`, so the next run
   does not redo them.
4. **What AIDW's own preflight said** — the `--dry-run` lines verbatim, and the environment
   (branch, dirty paths, existing worktree) that will decide whether the real run refuses.
5. **Proposed entry replacement** — only the lines that must change (headline, Done-when, Notes),
   marked as a proposal. Do **not** apply it: the roadmap is `I7`'s file and its postcondition is
   a byte-exact single checkbox flip (Z13). Name the route instead — `aidw run`'s update-roadmap
   stage, or the owner's own edit.
6. **Proposed amendment text** — when a spec or decision row is wrong, the literal replacement and
   where it lands (`design.md` §N, a new §17 row, `docs/chain-contract.md`). Offer, do not apply.
7. **What the prompt must carry** — the traps, prompt-fixed decisions and non-goals this
   preflight discovered, phrased so they can be pasted into the task prompt's own sections.
8. **What I did not check** — the honest list: anything needing a real Pi invocation, a live
   GitHub read, a full suite run, deployed behaviour, and anything the user's focus argument
   excluded.

## 9. Save the report

A verdict that exists only in a scrollback is lost by the next run, so the report you just
streamed is also written to disk — one file, and nothing else:

```text
docs/implementation-results/<phase>-<task>/preflight.md
```

`<phase>` and `<task>` are the **normalised** ids from *Variables*: `07-C3.1`, never `7-C3.1`,
`Phase 7-C3.1` or `07 - C3.1`. This is the same folder `record-implementation-results` uses for
`build-results.md`, under `paths.implementation_results_dir` (the default `docs/implementation-results`
per §0 — resolve it if a config has since changed it). Create the directory when it is missing:

```bash
mkdir -p docs/implementation-results/07-C3.1
```

Then write the body as the report you delivered — the **same** verdict, the same findings and
premises tables, the same verbatim command output, the same proposals. The file *is* the report,
not a summary of it: no "see above", no elided table, no "full output in the chat". A reader
holding only the repository must get what the screen got.

Prepend a provenance header — a verdict without the tree it judged cannot be re-read later —
and take every value from a command, never from memory:

```bash
date -u +%Y-%m-%dT%H:%M:%SZ
git branch --show-current
git rev-parse --short HEAD
```

```markdown
# Preflight — 07-C3.1

- Verdict: <READY | READY WITH NOTES | NEEDS A DECISION FIRST | BLOCKED>
- Phase: 07
- Task: C3.1
- Date: <the `date -u` value>
- Branch: <`git branch --show-current`>
- Base commit: <`git rev-parse --short HEAD`>
- Focus: <`$3` verbatim, or `—` when none was given>
- Supersedes: <only when replacing an earlier preflight.md — see below>
```

Rules for this file:

- **Only a completed report is written.** The stop-and-ask paths — `$1` or `$2` missing, an
  ambiguous `$2` match, an already-ticked entry — end the run before a verdict exists, so they
  write nothing at all. Say *that* in the chat instead of an empty file.
- **Re-running replaces it.** The file is a snapshot of the tree as it is now, so a second
  preflight overwrites it rather than appending a second verdict. When it does replace one, carry
  the old verdict into the new header as `- Supersedes: BLOCKED (2026-12-02) — <what changed>` so
  the earlier judgement is recorded rather than vanishing.
- **No AIDW stage owns it.** `build-results.md` belongs to `record-implementation-results`
  and `docs/tasks/*.md` to `update-roadmap`; nothing in AIDW reads or writes `preflight.md`. Never
  edit either neighbour to mention it, and never add it to a conventions list, an inventory
  (`REQUIRED_PROMPTS`) or a drift-checked document.
- **§10 edits this file in place.** A recorded decision is an added `## Decision` section and one
  `- Decision:` header line in the *same* file — never a second path, a second file or an appendix
  under another directory.
- **Never commit it, and never let it contaminate the report.** §0's `git status --short`
  describes the tree *before* this run; the new untracked path is this prompt's own output, so do
  not list it as an environment finding, and do not stage, commit or push it.

Name the path once in the chat, with the verdict: `saved to
docs/implementation-results/07-C3.1/preflight.md`. If the write fails, say so and paste the
real error — a silent failure leaves the reader believing a file exists.

## 10. Ask the decisions, then record the answers

A report that says **NEEDS A DECISION FIRST** and then stops has done half its job. The owner is the
only one who can settle it, the next run pays for the whole pass again, and the decision is exactly
the kind of thing that gets lost in a scrollback. So once §8 is streamed and §9 is written, ask
**one** message of questions — never a second investigation, never a question the tree already
answers.

**What gets a question, and what does not.**

| Finding | Ask? |
|---|---|
| *Owner decision* — two settled sections disagree, or a term like "non-accepted" is undefined | **Yes**, always; this is what the verdict is named after |
| *Spec silence* on a mechanism the implementation must pick (a missing-mapping case, a precedence rule) | **Yes** |
| *Stale task text*, a wrong citation, a missing `Gate impact:` line | Only when the fix has a genuine choice (which of two citations, which of two homes); a mechanical correction gets no question |
| A trap or fixture re-baseline | Only when including or excluding it changes the verdict, or when the owner's answer decides whether the task is buildable |
| **BLOCKED** — unticked prerequisite, missing cited section, false premise | No question: say what must happen first. There is nothing for the owner to decide |
| Anything the preflight itself settled — `--dry-run` output, a `path:line`, a command | No |

**How to ask.** One numbered list, at most five questions, each of this shape:

```text
1. <the decision, in one sentence> — blocks: <what the task cannot write without it>
   A) <option>  cost: <what it forecloses, what it costs to maintain, who lives with it>
   B) <option>  cost: …
   → recommended: <A|B>, because <the evidence, not a preference>
```

Rules for the questions:

- **Options come from the report**, not from new research. Each carries its real cost, and the
  reading the specs already imply is labelled as such rather than offered as neutral.
- **Give a recommendation** and say what it rests on (`path:line`, a spec quote, a command). An
  owner choosing between unlabelled options is being asked to redo the preflight.
- **One decision per question.** Never split one across two, never ask one whose answer only
  changes wording, and never ask what a `Tests:` row or a fixture already implies.
- **Say what is already settled**, in one line after the list, so the owner knows the list is
  complete.
- **When nothing needs deciding**, say exactly that — "no decision needed; the proposals are
  mechanical" — and stop. A **READY** or **READY WITH NOTES** run always ends here.

**After the owner answers** — in the same run, or when they reply later:

- **Restate the choice in one line**, then record it in `preflight.md` (same file, edited in place):
  a `## Decision` section with the date, the owner, the chosen option, the rejected ones and why,
  and the exact texts to apply. Keep the header's verdict line — it describes the tree the pass
  judged — and add `- Decision: <option> — <one line>` plus what clears the verdict ("merge the
  amendment and the entry correction; the entry is then READY").
- **Do not apply what the answer does not license**, and never apply the roadmap entry: §5's rule
  and `I7`'s ownership do not soften because the owner spoke. When the owner says "make the
  changes" to the spec, the maximum is the amendments the report proposed — a `design.md` §17 row,
  a `docs/chain-contract.md` §N paragraph, the entry text — on a **branch**, committed there, never
  on `main`, never pushed, never merged, with the files and the commit named back to the owner.
- **If the answer is "not yet"**, leave the report as written and say the verdict stands.
- **On a later re-run**, re-derive the decision section from the tree: if the spec now carries the
  rule, say so and record that the earlier decision was applied instead of asking again.

## Recurring failure modes this prompt exists to catch

1. An entry citing a document, module, flag or key scheduled **after** it (ordering mismatch).
2. A Done-when asserting end-to-end behaviour whose producer is a later unchecked task.
3. Two documents disagreeing about the same mechanism — often a literal reading the shipped code
   cannot execute (a config key in `aidw/config.py` that belongs in `aidw/target_config.py`).
4. A premise about the code that is simply false: a flag declared on one entry point and not the
   chain that invokes it (H13), a `--dry-run` that was thought to write state (Z14).
5. A prior task shipping half an idiom, so the new task silently inherits the gap.
6. Roadmap/spec drift: a stale `Z` id, a section number from another document, a note that says
   "proposed" for something already applied.
7. "Asserted per <thing>" where the thing is never enumerated.
8. A citation that cannot resolve: a basename that is not unique (`AGENTS.md`, `README.md`), or
   the document the task itself creates.
9. A Done-when promising "five gates green" for a change that adds a gate or a required prompt.

## Non-goals

- Do not implement the task, author its prompt, tick its checkbox, or record implementation
  results. Writing `preflight.md` (§9) is not recording implementation results: that is
  `build-results.md`, and this prompt never creates, edits or mentions it.
- Do not resolve an ambiguous spec by choosing the reading the code already has — that is the
  failure this preflight exists to prevent. Ask the owner in §10 and record the answer; asking is
  not the same as settling it yourself.
- Do not run the full suite, `uv run aidw doctor` or any workflow for real "to check the repo is
  healthy"; run only the commands a finding needs, and only `--dry-run` for workflows.
- Do not preflight an already-implemented task — preflight a **future** one.
- Do not add a task, decision row, document or test to make the report look complete. A clean
  READY with eight verified premises is a better outcome than four speculative findings.
