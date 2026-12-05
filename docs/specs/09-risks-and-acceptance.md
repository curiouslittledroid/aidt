## 18. Risks and open items

| Risk / open item | Status | Notes |
|---|---|---|
| Merge-readiness thresholds are guesses until they are measured against real merges | **Open (Phase 08, §8.7, Z39)** | `min_confidence`, `max_risk_tier` and `allowed_classes` are shipped as defaults with no evidence behind them, and a threshold that is wrong in the `ready` direction is discovered by a bad merge. Mitigation is structural, not hopeful: the advisory phase makes no chain reference an assessment, every assessment is appended to a machine-local corpus (`assessments.jsonl`) with its thresholds copied in, and a threshold may only move in a reviewed config edit that states the confusion matrix it was derived from. The one cell that must be empty before `min_confidence` is lowered is `ready → merged-and-reverted`. |
| Pi's `--append-system-prompt` may accept literal text rather than a file path | **Resolved (Phase 1)** | Verified: accepts both literal multi-line text and paths. AIDW passes file contents. |
| `--tools` allowlist interaction with MCP/extension tools | **Superseded (2026-11-28, §17 Z24)** | The Phase-1 answer — "`--tools` is a strict allowlist over all tools; `mcp_config` alone exposes nothing, so MCP tool names must be listed" — held on Pi 0.85.x and stopped holding at Pi 1.0.4, which made `--tools` keep MCP tools unless an entry starts with `mcp__`. A server's `exposure` sets their reach, an empty `tools` list (`--no-tools`) is the only allowlist shape that removes them, and `--mcp-config` is an extension-registered flag rather than Pi's own. §17 Z24 records the current contract. |
| `pi -p` with a piped stdin prompt | **Resolved (Phase 1)** | Verified: `pi -p` uses piped stdin as the prompt; AIDW pipes the rendered prompt. |
| Review verdict parsing depends on the model following the `Approve`/`Request changes`/`Blocked` format | **Resolved (Phase 3 live validation)** | Layered parser: an explicit `Verdict: <token>` line, then a line beginning with a token, then the last bare mention; `None` fails closed. Naive last-mention-wins was wrong (`Request changes ... so `Blocked` is not warranted`). **Reopened and re-resolved as M1 (2026-11-04):** every pass now reads prose only (fenced blocks blanked, path/module segments and inline code spans rejected), because the bare-mention fallback read `approve` out of `implement/review/approve/fix/prompt` and returned `Approve` for a review that never emitted a verdict. An `Approve` that contradicts its own blocking findings is refused too (M2). **Narrowed by M3 (2026-11-04):** a capitalised, self-closing code span followed by a separator is a conclusion (`` `Approve` — nothing material remains ``), because M1 read the PR #91 approval as no verdict at all; both reviewer prompts now also require a bare `Verdict: <token>` line, which pass 1 reads. |
| Provider error reported with exit code 0 | **Resolved (Phase 3 live validation)** | `PiResult.provider_error` (from `stopReason`/`errorMessage`) marks the stage failed. |
| Review-fix loop leaves the prompt uncommitted | **Resolved (Phase 3 live validation)** | The workflow commits the owned prompt path after the gate if the rework changed it (`git.py:commit_paths`). |
| The author may name the task-prompt file differently than the assumed convention | **Resolved (Phase 3 live validation)** | The reviewer is pointed at the path the author actually reported, not a hard-coded filename. |
| Findings extraction into `findings.json` depends on the code-review output format | **Resolved (Phase 5)** | Strict labelled-block parser (`findings.py`): unknown priority, out-of-range confidence, or an empty required field records a problem and the workflow fails closed without publishing. `title` is derived from the finding body (the review format has no title). |
| Two reviewer models may not be available in the configured provider set | `--strict` independence checks would always fail | Ship placeholder configs with distinct models; document the minimum viable rule (`/code-review` ≠ `/impliment-task`) and allow `--strict` to be omitted. `aidw fix` additionally warns (strict: fails) when no reviewer model differs from the fixer model. |
| The fix-loop prompts leave their changes uncommitted | **Resolved (05-P1.1, Z9)** | The boundary was wrong where it mattered: `F1` closed each issue as `Status: fixed` while the fix (and the `I7` tick) never left the PR-head worktree. `F5 commit-and-push` (§8.4) now publishes a converged run's change set — but only what the run owns: a dirty tree with nothing closed is a recorded *skip*, and Python never commits or pushes (the `pr-publisher` agent does). A stage that cannot commit or push, a stage that discards the change set instead of committing it (proved by requiring `HEAD` to have moved), a push that did not land and a clean tree with closed issues all fail the run naming the PR and branch, so "issue closed" is never ahead of "fix pushed". 05-P1.2 moved the close behind that push: `F1` no longer posts `Status: fixed` or closes in-stage, and the workflow runs `review_followup.py close` only after `F5`'s push is verified (§8.4). |
| Prompts and helper scripts evolve, but their contract is strings the scripts compare | Prompt/script contract drift (labels, exact comments, markers) | Expected and intentional: the prompts and `constants.py` are edited together, and `aidw prompts check` verifies presence, provenance and self-containment, not semantic agreement. The D5 freeze (§7.2) is the part that must not drift, and it has its own golden test. |
| A target repo's `aidw/prompts/` override can reintroduce environment assumptions | A repo override drifts from the toolkit's neutral default | `aidw prompts check` sweeps the target's own overrides with the same sentinels (§12.3), so a shadowed prompt is checked as strictly as a default. |
| The state root can land inside a working tree in a single-checkout repo | `git worktree remove`/a clean could discard run state | `aidw doctor` and `aidw/layout.py` warn on that layout and refuse the clone-of-a-worktree layout outright (§9.1). |
| A repo with no `.aidw/` in its `.gitignore` can accidentally commit run state in the single-checkout case | Machine-local state leaks into history | Documented requirement: any repo resolving its state root inside its own tree must ignore `.aidw/`. The toolkit warns about the layout but cannot edit a target's `.gitignore`. |
| Pi session storage accumulates under `~/.pi` | Disk growth | Out of scope; note in the README. |
| A repo's repo conventions cannot reach `I3`, so a roadmap-ownership rule cannot be declared by the repo | **Resolved (W1.1)** | The target-repo conventions channel is `AGENTS.md` + `aidw/conventions.md` (`aidw/prompts.py:CONVENTIONS_SOURCES`), injected into every prompt in `CONVENTIONS_PROMPTS` — **five** since W1.1, which added `update-traceability.md` and kept the resolved-basename keying (§17 Z13). A repo's `aidw/conventions.md` can therefore declare its traceability artefacts, including "none", to `I3`. The "never edit `paths.roadmap_dir`" rule still lives in the toolkit prompt, because it is a safety rule of the `I7` postcondition that no repo may switch off; the channel carries the repo's *artefact list*, not permission to re-own the roadmap. Proven by `tests/test_conventions_injection.py` (exact five-prompt set, basename keying, property sweep), `tests/test_prompt_neutrality.py` and `tests/test_implement_workflow.py`'s implement-render case. |
| The toolkit's own suite can rot if CI is weakened | Toolkit regressions | CI has run pytest + doctor since extraction (D21); `.github/workflows/ci.yml` is the guard, and `uv sync --frozen` keeps the lock honest. |

---

## 19. Acceptance criteria

AIDT's v1 is complete, and stays complete, when the following hold **from a checkout of this
repository** (the toolkit dogfooding its own SDLC, D21):

1. `uv sync --frozen` succeeds — a stale `uv.lock` is a failure, not an update.
2. `uv run --frozen pytest` is green. `pyproject.toml`'s `testpaths` covers `tests/` and
   `prompts/scripts/review-followup/tests`, and no test invokes a real Pi model.
3. `uv run aidw doctor` exits 0 with a readable report: python/uv, `pi` (above the enforced
   floor), `gh` (authenticated, sub-issue capable), `git` ≥ 2.31, the toolkit/target/workspace/
   state roots, the layout guard, the target config and compatibility, the prompt and
   agent-config inventories, and the toolkit version.
4. `uv run aidw agents validate --strict` and `uv run aidw prompts check` exit 0.
5. `uv run aidw tasks --todo --phase 00` lists this repo's own unchecked extraction tasks, parsed
   from the configured roadmap with the default directory and glob.
6. `uv run aidw config show` prints every resolved value with its provenance and the four roots,
   and `--json` prints the object `config_hash` is computed over.
7. `uv run aidw worktree list` reports the branch ↔ worktree mapping of this workspace, and
   `uv run aidw --version` prints `aidt <version>` from outside any repository.
8. With no other run active in the worktree, `uv run aidw prompt 00 E9 E9.2 --dry-run` prints the
   planned `worktree add` and the stage plan, performs no git or GitHub writes, and creates no
   run state. With a peer run active it refuses (exit 4) naming the lock it could not take
   (§9.1) and creates no run state then either.
9. With no other run active in the task worktree, `uv run aidw implement
   docs/task-prompts/00-E9.1-prompt.md --dry-run` prints stages I1–I9 with agents, prompts and
   models, performs no git or GitHub writes, and creates no run state.
10. `uv run aidw review --pr <n> --dry-run` prints the findings manifest and creates no GitHub
    state; `uv run aidw fix --pr <n> --dry-run` lists available approved children via the bundled
    `review_followup.py select`; `uv run aidw approve-followups --pr <n> --dry-run` prints its
    plan; each of the five workflows and `uv run aidw exec --dry-run` creates no run state.
11. Every stage appends a record to `<state root>/<repo-slug>/runs/<run-id>/state.json`; a failed
    stage can be resumed with `--resume`; a repeated verification gate against an unchanged tree
    is cited as `reused:` rather than re-run.
12. Skips and gate decisions are recorded with mechanism and timestamp, and no stage or gate is
    silently bypassed (§1.2).
