# Build Results — G1.4: Resolve a citation that names a path, and report an absent file apart from an ambiguous one

**Branch:** `05-G1.4`
**Date:** 2026-12-05
**Spec:** `docs/specs/04-workflows.md` §8.1 (the cited-spec preflight's gap rule); `docs/specs/roadmap-format.md` §8.2 (the `<NAME>.md` doc-ref channel); `docs/specs/06-configuration.md` §14 (exit 3 / the `aidw prompt` CLI surface); `docs/specs/08-decisions.md` §17 (row Z76)
**Pull request:** [#250](https://github.com/curiouslittledroid/aidt/pull/250)

## Summary

**Purpose:** Let a roadmap entry cite a document by its **path**, so a correct citation of a
spec whose filename contains spaces resolves to that file instead of to its last
space-delimited segment, and split the single "could not locate the cited file uniquely"
message into a distinct **absent** and **ambiguous** report so a missing file no longer reads
as a duplicate one.

| Decision | Why it matters |
|----------|---------------|
| `_DOC_PATH_TOKEN_RE` (a backticked span whose text contains a `/` and ends in `.md`) joins the merged `_CITATION_TOKEN_RE` **first**, with a capture group for the path sans backticks | One non-overlapping match, so the span cannot also emit its basename tail (`Contract.md`) or an inner design token (`Design 04`); the match span includes the closing backtick, so the label/locate input is the exact repo-relative path and the citation's `§N` window starts after the span. |
| Path refusal precedence: absolute and `..` are checked **before** existence, and none of the three falls back to a basename search | An out-of-root path is refused even when it exists on disk, and an absent spaced path cannot degrade into an "ambiguous" tail lookup — the exact confusion this task removes. A `..` component is refused, not normalised, because the form's contract is an *exact* repo-relative path. |
| Basename search enumerates `git ls-files --cached --others --exclude-standard -z`, one spawn per `_cited_specs` call, hoisted out of the per-token loop | A gitignored build cache holding a second copy of a cited filename can no longer make a correct citation ambiguous; `.git`/`.venv`/`node_modules` stay pruned by filtering that list (not by gitignore), so a *tracked* file under one of them stays pruned as the entry's `Done when` requires; and the git-spawn budget is paid once, not per token. |
| One documented trade-off: a document that is untracked **and** ignored stays unlocatable | That is the correct reading of "a citation names something the repo has"; a fallback to `os.walk` would re-admit the gitignored copies the enumeration exists to exclude. A plain directory with no git dir walks (the pure fixtures); a *present* git dir whose `ls-files` fails yields a gap, never a silent walk. |
| `_CitedSpec` gains `cause` (`absent`/`ambiguous`) and `candidates`; `_unlocated_message` renders both, shared by `_spec_feasibility_gaps` and `_render_cited_specs` | The preflight refusal and the `P2` evidence bundle must print identical bytes; today they spelled the same collapse two different ways. The absent wording covers a bad path as well as a missing file, so the two-cause split does not grow a third string. |
| Candidates are listed repo-relative, sorted, inside backticks | The repair for an ambiguity is "say which one", so every candidate must be named in a stable order. |

**Where it fits in the roadmap:** The closing task of Epic G1 ("Prompt review depth") in
`docs/tasks/05 - Pipeline efficiency.md`, after G1.1 (finding classification), G1.2 (the
preflight it repairs) and G1.3 (`paths.specs_dir`, the specs mode that shipped the
`05-G1.3` result). It is the defect G1.3's verification surfaced on Mythical Forge (6 of 299
entries failing on spaced full-path citations); the author's measurement is not restated here
as current. Epic B1 ("Batch fixes") and Epic Y1.1 remain untouched, and the `§`-window
narrowing is deliberately left to its own task.

**Scope:** The path-aware token rule and the non-overlapping scan, the path branch and the
git-aware enumeration in `_locate_doc`, the two distinct messages carried out through
`_CitedSpec`, and the docs/decision records for them. It deliberately stops short of the
`§`-window narrowing (out of scope by decision — it would reintroduce the bug Z22 fixed), of
Y1.1 (design references in the shipped prompts), of any roadmap rewording, and of any new
config key: the paths are right and the fix is the checker.

---

## Files Changed

| File | Action | Description |
|------|--------|-------------|
| `aidw/workflows/prompt.py` | Modified | `_DOC_PATH_TOKEN_RE` merged first into `_CITATION_TOKEN_RE` (capture group = path sans backticks, span includes the closing backtick); `_locate_doc(root, token, kept)` gained the path branch (absolute/`..`/missing refused in that order, no basename fallback) and takes the git-kept list; `_git_kept_paths`/`_walked_paths`/`_is_pruned` hoist the single `git ls-files` spawn; `_CitedSpec` carries `cause` and `candidates`, and `_unlocated_message` renders the absent/ambiguous strings for both `_spec_feasibility_gaps` and `_render_cited_specs`. |
| `docs/specs/roadmap-format.md` | Modified | §8.2 states the two token forms, the one-token/one-window rule, the git-kept enumeration and its untracked-and-ignored trade-off, and both distinct failure messages, with a spaced-path example. |
| `docs/specs/04-workflows.md` | Modified | §8.1 states the path form, the git enumeration (one spawn per preflight), the path refusal precedence and the two distinct messages shared with the `P2` bundle. |
| `docs/specs/08-decisions.md` | Modified | §17 row **Z76** records the task, the touched files, the prompt-fixed refusal precedence, the message wordings, and that `06-configuration.md` §14 was verified and needs no change. |
| `tests/test_prompt_workflow_cited_specs.py` | Modified | Path-span resolution (spaced path, `Design <number> -` prefix yielding one citation, `§N` checked in the resolved file), absolute/`..` refusals not rescued by a same-basename file, the two distinct messages, the git-backed fixture (tracked copy vs gitignored cache copy, untracked+ignored sole copy, pruned directories, a present git dir that cannot answer), the purity snapshot on the git fixture, and the seeded resolution property; the ambiguity-message pins re-baselined. |
| `tests/test_prompt_workflow_evidence.py` | Modified | The `P2` bundle renders the same absent and ambiguous strings the preflight emits, from the same enumerator. |
| `tests/test_roadmap_format.py` | Modified | §8.2 pin for the backticked path form and both messages. |
| `tests/test_design_doc.py` | Modified | The §17 row pin by task id and wording (never a `Z` number), plus the §8.1 statement pins. |

---

## Verification Results

### Top-level verification

| Step | Command | Result |
|------|---------|--------|
| Install | `uv sync --frozen` | ✅ `Checked 19 packages in 1ms` |
| Build | — (no build command) | ➖ not a repo gate: `AGENTS.md` declares no build command, `docs/aidw/conventions.md` adds none, and CI runs only `uv sync --frozen`, `pytest` and `doctor` |
| Lint | — (no lint command) | ➖ not a repo gate, for the same reason (`pytest` is the only verification, `docs/specs/07-quality.md` §15) |
| Test | `uv run --frozen pytest` (via `aidw gate run suite` with the scope below) | ✅ **3329 passed in 64.35s** — cited from this run's recorded gate for tree `c51b70468777` |
| Doctor | `uv run --frozen aidw doctor` | ✅ exit 0 — `26 checks: 0 failed, 2 warning(s)` (warnings: dirty working tree on `05-G1.4`; missing `.mcp.json`) |
| Agents validate | `uv run --frozen aidw agents validate --strict` | ✅ exit 0 — `12 agent config(s): 0 error(s), 0 warning(s)` |
| Prompts check | `uv run --frozen aidw prompts check` | ✅ exit 0 — `resolved repo prompts: 0 error(s), 0 warning(s)` |
| Whitespace | `git diff --check` | ✅ exit 0 — no output |

The suite row is cited, not re-run:
`reused: gate 'suite' passed for tree c51b70468777 at 2026-12-05T21:44:42Z by stage
'impliment-task' (3329 passed in 64.35s (0:01:04)) [scope excludes: docs/architecture,
docs/implementation-results, docs/task-prompts, docs/tasks]`. The scope is the four configured
write-targets this workflow's stages write (`docs/implementation-results`,
`docs/architecture`, `docs/tasks`, `docs/task-prompts`); the tree differs from the one gated at
that time only inside it, so the recorded outcome is this run's own observation. The doctor,
agents-validate, prompts-check and whitespace rows were run directly in this stage and their
exit codes were observed.

### `uv run --frozen pytest` (full suite)

Every row is taken from the single full-suite gate identified above; no subset was re-run to
produce a count.

| Test selection | Tests | Result |
|----------------|-------|--------|
| Full suite | 3329 | ✅ Pass (`3329 passed` in 64.35s (0:01:04)) |

### Task-specific verification gates

| Gate | Status |
|------|--------|
| Focused suite from the task's `Done when` — `uv run --frozen pytest -n0 tests/test_prompt_workflow_cited_specs.py tests/test_prompt_workflow_evidence.py` | ✅ Pass — cited from this run's recorded `smoke` gate: `reused: gate 'smoke' passed for tree c51b70468777 at 2026-12-05T21:46:15Z by stage 'test' (63 passed in 21.43s)`, same scope |
| `could not locate the cited file uniquely` no longer appears in `aidw/workflows/prompt.py` | ✅ Verified read-only in this stage: `grep -c` returns `0` (exit 1, no match) |
| `docs/specs/06-configuration.md` §14 is verify-only and carries **no diff** | ✅ Verified read-only: `git diff --stat docs/specs/06-configuration.md` prints nothing; the §17 row records the confirmation |
| §17 row for G1.4 is fresh and unique | ✅ One Z76 row added (`+1` line in `git diff docs/specs/08-decisions.md`), pinned by `tests/test_design_doc.py` by task id and wording rather than a `Z` number, which passed inside the recorded gates above |
| Target-repo seam: Mythical Forge `aidw prompt 03 D D1 --dry-run` / `05.5 D D2 --dry-run` / the 299-entry sweep report no cited-spec problems | ❌ **unverified** — requires the Mythical Forge checkout on its `docs/aidt-g1.3-spec-citations` branch; no target repo was touched or read by this stage |

---

## Deviations observed during recording

- **The change set is uncommitted.** `main..HEAD` carries only the task-prompt commit
  (`de7b52a docs: add task prompt for 05-G1.4`); all implementation, test and document changes
  are working-tree modifications, so the tree identity `c51b70468777` is the working tree
  relative to `main`, not a commit.
- **No lint or build gate exists in this repository.** `AGENTS.md`'s "Gates — run exactly these,
  and only these" lists `uv sync --frozen`, `uv run --frozen pytest`, `uv run aidw doctor`,
  `uv run aidw agents validate --strict` and `uv run aidw prompts check`;
  `docs/aidw/conventions.md` adds none, so the workflow's generic `lint`/`build` keys have no
  command and those rows are marked not-applicable rather than invented.
- **The `05-G1.3` result's `Files Changed` row for `docs/schema/aidw-config.schema.json` has no
  counterpart here.** This task adds no config key, so the schema, `aidw/target_config.py` and
  `aidw/doctor.py` are untouched and absent from the table above.

---

## Non-Goals (NOT implemented)

- ❌ The `§`-window narrowing (a `§` that prose has moved onto a later citation) — out of scope by
  decision; it reintroduces the bug Z22 fixed and needs its own task with its own evidence
- ❌ Y1.1 (basename-ambiguity / design references in the shipped prompts) — `prompts/task-prompt.md`,
  `prompts/task-review.md` and the test prompt are untouched
- ❌ Rewording any roadmap entry (this repo's or a target's) to dodge the check, and any new config
  key — the paths are right and the fix is the checker (roadmap entry `Notes`, D15)
- ❌ Any change to `docs/specs/06-configuration.md` — verify-only: its §14 exit-3 table already
  covers both causes, and the §17 row records that confirmation
- ❌ Any edit to `docs/tasks/*.md` (the roadmap checkbox is `update-roadmap`'s single edit)
- ❌ No commit, push or pull request opened by this stage (`/pr` owns delivery)
