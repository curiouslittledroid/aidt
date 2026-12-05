# Implementation Summary — G1.4: Path citations and the absent/ambiguous split

## The problem it was solving

`aidw prompt` runs a cited-spec preflight: every document a roadmap entry cites must resolve to a
real file, or the workflow refuses with exit 3 before any Pi invocation. That check only ever
understood a bare basename. When an entry cited a document by its full repo-relative path — as
soon as that filename contained spaces, e.g. a spec named `… Intent Parser Output Contract.md` —
the scanner found no single "name" to look for and fell back to the last space-delimited segment
(`Contract.md`), which matched nothing. A structurally correct citation was reported as
unlocatable. The task prompt records this as the defect the previous task's verification surfaced
on Mythical Forge: 6 of 299 entries failing on exactly these spaced full-path citations.

The same checker had a second, quieter problem. Every way of not-resolving a citation collapsed
into one message, `could not locate the cited file uniquely`. A file that does not exist and a
filename that matches two files therefore read as the same error, so the person fixing the entry
could not tell whether to create a document, correct a path, or disambiguate between candidates.
Worse, the two consumers of that verdict — the preflight's own gap list and the `P2` evidence
bundle — already spelled the collapsed case two different ways, so the refusal and the report
disagreed about the same failure.

Both mattered because the checker's message vocabulary is the only repair instruction an author
gets, and because a checker that rejects correct citations pushes authors toward rewording entries
to dodge the check instead of fixing the reference.

## The core idea

The central decision was to make a **backticked span whose text contains a `/` and ends in `.md`
one citation token that resolves to that exact repo-relative path**, and to add it to the merged
citation scan *first*. Because the scan alternates, making the path form the first alternative
gives one non-overlapping match for the whole span: the span can no longer also emit its basename
tail (`Contract.md`) or an inner design token (`Design 04`, which a path like
`docs/specs/Design 04 - Story Manager.md` would otherwise yield from the design channel). The
match span includes the closing backtick and a capture group holds the path without backticks, so
the label and the lookup input are the exact path while the trailing `` §N `` window still starts
after the span.

Everything else follows from taking the path at face value and refusing to guess. The path branch
checks absolute, then `..`, then existence — in that order, fixed by the task prompt rather than
inferred — and never falls back to a basename search, since a fallback is precisely what would turn
an absent spaced path back into a confusing tail lookup. The basename branch, which still serves
tokens with no `/`, was changed to enumerate what git keeps (tracked plus untracked-but-not-ignored)
instead of walking the directory tree, so a gitignored cache copy holding a second copy of a cited
filename can no longer manufacture an ambiguity.

The one trade-off accepted explicitly: a document that is both untracked *and* ignored stays
unlocatable. That is recorded as the correct reading of "a citation names something the repo has" —
the alternative, a walk fallback, would re-admit the very gitignored copies the enumeration exists
to exclude.

## What was built, piece by piece

**The citation scan (`aidw/workflows/prompt.py`).** A new `_DOC_PATH_TOKEN_RE` is merged ahead of
the existing alternatives in the citation token pattern, carrying the capture group for the
backtick-free path. This is the piece that makes a spaced path first-class, and the ordering is what
prevents double-citation. The `§N`-after-the-token window rule was deliberately left unchanged and
applies to the path token as it did to the basename form.

**Path resolution and the git-aware enumeration.** `_locate_doc` gained a path branch implementing
the refusal precedence above, and now takes the precomputed git-kept file list instead of searching
for itself. `_git_kept_paths`, `_walked_paths` and `_is_pruned` exist so the single
`git ls-files --cached --others --exclude-standard -z` spawn happens once per `_cited_specs` call and
is hoisted out of the per-token loop — this respects the repository's stated git-spawn budget, which
matters because the test suite already spends most of its runtime on process spawns. The
`.git`/`.venv`/`node_modules` pruning is now a filter applied to the git list rather than something
delegated to gitignore, so a *tracked* file under one of those directories stays pruned. A plain
directory with no git dir still walks (the pure fixtures depend on it), while a *present* git dir
whose `ls-files` fails produces a gap rather than a silent walk — the task prompt listed the silent
fallback as a trap, and this avoids it.

**Carrying the cause out of the locator.** `_CitedSpec` gained `cause` (`absent` or `ambiguous`) and
a `candidates` list, and `_unlocated_message` renders both strings from those fields. This is what
lets `_spec_feasibility_gaps` (the preflight refusal) and `_render_cited_specs` (the `P2` evidence
bundle) print identical bytes, where before they collapsed the same case two different ways. The
absent wording deliberately covers a refused path as well as a missing file, so the two-cause split
does not grow a third string; candidates are listed repo-relative, sorted and backticked, because
the repair action for an ambiguity is "say which one" and that needs a stable order.

**The documents that make the behaviour checkable against the design.** `docs/specs/roadmap-format.md`
§8.2 now states the two token forms, the one-token/one-window rule, the git-kept enumeration with its
untracked-and-ignored trade-off, and both failure messages, with a spaced-path example.
`docs/specs/04-workflows.md` §8.1 states the path form, the one-spawn-per-preflight enumeration, the
refusal precedence and the two shared messages. `docs/specs/08-decisions.md` §17 gained row **Z76**
recording the task, the touched files, the prompt-fixed precedence and the message wordings.
`docs/specs/06-configuration.md` §14 was confirmed correct as written and carries no diff — its exit-3
table already covers both causes — and the decision row records that confirmation.

**The tests (`tests/`).** `tests/test_prompt_workflow_cited_specs.py` covers path-span resolution
(spaced path resolving with its `§N` checked in the resolved file, the `Design <number> -` prefix
yielding exactly one citation), the absolute and `..` refusals being un-rescued by a same-basename
file, the two distinct messages, a new git-backed fixture (tracked copy versus gitignored cache copy,
an untracked-and-ignored sole copy, pruned directories, a present git dir that cannot answer), the
purity snapshot bound to that fixture, and the seeded resolution property; the old collapsed-string
pin was re-baselined. `tests/test_prompt_workflow_evidence.py` asserts the `P2` bundle renders the
same two strings from the same enumerator. `tests/test_roadmap_format.py` pins §8.2's path form and
both messages, and `tests/test_design_doc.py` pins the §17 row by task id and wording (never by a `Z`
number) plus the §8.1 statements.

## What it deliberately did not do

- **The `§`-window narrowing** — out of scope by decision, because it would reintroduce the bug Z22
  fixed and needs its own task with its own evidence. A `` § `` that prose has moved onto a later
  citation therefore still mis-attributes.
- **Y1.1** (basename ambiguity and design references in the shipped prompts) — `prompts/task-prompt.md`,
  `prompts/task-review.md` and the test prompt are untouched; that work belongs to a separate task.
- **Rewording any roadmap entry** — this repository's or a target's — to dodge the check, and any new
  config key. The paths were already right; the fix belongs in the checker.
- **Any change to `docs/specs/06-configuration.md`** — verify-only, per the task prompt; §14 already
  covers both causes.
- **Any edit to `docs/tasks/*.md`** — the roadmap checkbox is the roadmap-update stage's single edit.
- **No commit, push or pull request** from the recording stage; delivery owns that.
- The related consequence recorded under Deviations: because no config key was added, the config
  schema, `aidw/target_config.py` and `aidw/doctor.py` are untouched and have no entry in the build
  results' file table.

## Verification

Verification was recorded, not repeated, at the stage that owned the gate. `uv sync --frozen`
reported `Checked 19 packages in 1ms`. The full test suite passed — **3329 passed in 64.35s** — and
that row is a cited reuse of the run's recorded gate for tree `c51b70468777` (`reused: gate 'suite'
passed for tree c51b70468777 at 2026-12-05T21:44:42Z by stage 'impliment-task'`), not a second
execution; the gate's scope excluded the four configured write-targets
`docs/implementation-results`, `docs/architecture`, `docs/tasks` and `docs/task-prompts`, and the tree
differed from the gated one only inside that scope. The task's own `Done when` selection
(`tests/test_prompt_workflow_cited_specs.py` and `tests/test_prompt_workflow_evidence.py` under
`-n0`) passed as **63 passed in 21.43s**, likewise cited from the run's recorded `smoke` gate at
2026-12-05T21:46:15Z.

The remaining gates were run directly in the recording stage with their exit codes observed:
`aidw doctor` exited 0 with `26 checks: 0 failed, 2 warning(s)` — the two warnings being a dirty
working tree on `05-G1.4` and a missing `.mcp.json`, neither a failure; `aidw agents validate
--strict` exited 0 with `12 agent config(s): 0 error(s), 0 warning(s)`; `aidw prompts check` exited 0
with `resolved repo prompts: 0 error(s), 0 warning(s)`; and `git diff --check` exited 0 with no
output. Build and lint appear as **not applicable** rather than passed: `AGENTS.md` declares no build
command, `docs/aidw/conventions.md` adds none, and `pytest` is the only verification this repository
configures — so those rows are marked as not repo gates rather than invented.

Three targeted checks were verified read-only inside the recording stage: the old string
`could not locate the cited file uniquely` no longer appears in `aidw/workflows/prompt.py`
(`grep -c` returned 0), `docs/specs/06-configuration.md` carries no diff
(`git diff --stat` printed nothing), and exactly one fresh §17 row (Z76) was added for G1.4.

**One row is unverified and stays unverified.** The target-repo seam — running
`aidw prompt 03 D D1 --dry-run` and `05.5 D D2 --dry-run` against the Mythical Forge checkout and
confirming the 299-entry sweep reports no cited-spec problems — could not be exercised, because it
requires that checkout on its `docs/aidt-g1.3-spec-citations` branch and no target repo was touched
or read by the recording stage. Nothing in this document should be read as evidence that the fix
resolves those real entries.

The build results also record that the whole change set is uncommitted: `main..HEAD` carries only
the task-prompt commit `de7b52a`, so the tree identity `c51b70468777` describes the working tree
relative to `main`, not a commit. Delivery — committing, pushing, and opening the pull request — was
outside this run.
