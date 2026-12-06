# Preflight report — 07-C8.3

Verdict: READY

## Findings

- none — every cited section resolves and is non-empty; the Notes' `Z79` reference is the existing 08-MR1.1 row, so the §17 row this entry names is the next free id `Z80` (a computed fact, not a defect).

## Not checked

- I did not run the gates (`uv sync --frozen`, pytest, `aidw doctor`, `aidw agents validate --strict`, `aidw prompts check`); this stage is read-only and must not write run state.
- I did not invoke `aidw prompt` to reproduce the "exits 1 in its first stage" session-id claim: that would invoke Pi / write run state, which this stage must not do. The claim is supported by reading `_invoke_preflight_stage` (it mints `new_run_id` only after `planned_run`, and `PLANNED_RUN_ID` is `"<planned>"`).
- I did not enumerate the sixteen historical `docs/implementation-results/*/preflight.md` reports; the report-name split (`preflight.md` historical vs `preflight-report.md` new) is verified from the code and the entry's own Notes.

## Decisions

### 1. The command named in the absent-refusal message

- Options: A) name the future `aidw preflight <phase> <epic> <task>` | B) name the current human-run diagnostic (`pi -p` over `task-preflight.md`, the `docs/specs/model-evals.md` spelling) | C) name neither — report path plus a neutral "run the preflight for this entry"
- Recommended default: B — at C8.3's own merge the diagnostic is the only real producer, and the entry says C8.3 does not depend on C8.4; C8.4 then re-points the string to its command.
- Pin: `aidw/workflows/prompt.py:_phase_base`
- Costs: A — names a command that does not exist until C8.4, so the message is a lie for one task but durable afterwards; B — truthful now, but C8.4 must update the string and the `.pi/prompts/task-preflight.md` it names is deleted by C8.4; C — never wrong, but names no copy-pasteable command, which weakens the "names the command that produces it" requirement.

### 2. The repair instruction in the surviving NEEDS/BLOCKED refusals

- Options: A) keep the pinned substring "remove the stale report" and replace the now-false "then re-run `aidw prompt`" tail with a repair naming the report's own PR (and, after C8.4, the preflight command) | B) keep C8.2's message byte-for-byte, leaving "re-run `aidw prompt`" in place
- Recommended default: A — `aidw prompt` no longer regenerates the report, so "re-run `aidw prompt`" would tell the operator a regeneration that cannot happen; keeping "remove the stale report" preserves the four pinned substrings the Notes say must survive.
- Pin: `aidw/workflows/prompt.py:_refuse_needs_decision`
- Costs: A — the operator loses C8.2's exact wording but gains a truthful repair path; B — no message edit, but the repair instruction is a false promise and the operator follows a command that cannot regenerate the report.

### 3. The rung's `--dry-run` behaviour

- Options: A) note-and-never-refuse — print a `[dry-run]` note when `require_preflight` is true, never refuse, matching the predecessor/spec-gap notes | B) refuse in a dry run too (exit 2 on absent, exit 3 on defect/BLOCKED)
- Recommended default: A — Z14/Z19 make a dry run never refuse, and the sibling checks in `_phase_base` all note; the rung stays zero-Pi and writes nothing.
- Pin: `aidw/workflows/prompt.py:_phase_base`
- Costs: A — a dry-run plan may carry one extra note line, so tests pinning byte-identical dry-run output must be re-baselined for the `require_preflight`-true case; B — changes a dry run's exit code from 0 to 2/3, contradicting the dry-run-never-refuses contract and the sibling checks.

### 4. The rung's resume (takeover) gating

- Options: A) run the rung only inside `if not continuation.takeover:` — a resume does not re-check, like the predecessor/spec-gap/fetch checks | B) run the rung on every invocation — a resume re-checks the committed report
- Recommended default: A — the entry seats the rung "with the unticked-predecessor and cited-spec-gap refusals", both of which sit inside that guard (H1.2's run-scoped rule).
- Pin: `aidw/workflows/prompt.py:_phase_base`
- Costs: A — a resumed run trusts the report the fresh run already checked; B — a resume can refuse mid-resume on a report it already accepted, which the sibling checks deliberately never do.

### 5. An unreadable (present-but-`OSError`) report file

- Options: A) treat as absent — exit 2 | B) treat as a structural defect — exit 3
- Recommended default: A — "absent" means "no usable report present in the control worktree", and an unreadable file has no content to check, so it is not a structural defect in the report (which is what exit 3 names).
- Pin: `aidw/workflows/prompt.py:_phase_base`
- Costs: A — a permission-denied report reads as "not produced yet" (exit 2, the recoverable direction); B — conflates a filesystem fault with a report-content defect, sending the operator to repair report bytes that cannot be read.

## Coverage

- entry :: `aidw prompt` runs no preflight at all — `aidw/stage_registry.py`'s prompt inventory is `P1` plus the review loop, and `aidw/workflows/prompt.py` neither writes, moves nor commits a preflight report, so `_phase_preflight_stage`, `_invoke_preflight_stage`, `_adopt_preflight_report`, `_preflight_report_context`, `_PREFLIGHT_TMP_PREFIX` and `_Preflight.ready_report_rel` are deleted and no code path can derive Pi's `--session-id` from `aidw.state.PLANNED_RUN_ID` (`<planned>`) — the string Pi refuses at startup ("Session id must be … start and end with an alphanumeric character"), which is why every real `aidw prompt` run on this tree exits 1 in its first stage; and standing in its place is one **local, zero-Pi rung** in the free-check ladder (
- decision 4 :: `_phase_base`, evaluated with the unticked-predecessor and cited-spec-gap refusals and before the `origin` fetch
- entry :: ): when the resolved config's `require_preflight` is true, 
- decision 5 :: the entry's report must be present in the control worktree, 
- entry :: must pass `_preflight_report_gaps` (structure, and `Done when` coverage **against the entry as it stands today**, so a roadmap edit that invalidates the report is caught for free) and must declare `READY` — 
- decision 1 :: absent exits 2 naming the report path and the command that produces it, 
- entry :: any structural defect exits 3 naming every defect, 
- decision 2 :: `NEEDS A DECISION FIRST` exits 2, `BLOCKED` exits 3; 
- decision 3 :: the rung creates no branch, worktree, run record or report and invokes no Pi, 
- entry :: and a report that exists only in the task worktree does not satisfy it, because the preflight's own PR is merged to the base branch before the task runs; the four codes are C8.2's, unchanged; 
- entry :: and the check is **opt-in by config** — `require_preflight` is a top-level boolean in `aidw/target_config.py` (declared in `TOP_LEVEL_KEYS` and resolved onto `ResolvedConfig`, so it reaches `config_hash` and `aidw config show`), defaulting to `false` because a target with no roadmap must keep working, documented in `docs/specs/target-repo-config.md`'s field inventory with the toolkit default in its `Default` cell on `max_revisions`' precedent, listed in `docs/specs/aidw-config.schema.json`, and set to `true` in this repository's own `docs/aidw/config.yaml` so its chains keep the protection C8.2 intended; 
- entry :: and `docs/specs/04-workflows.md` §8.1's flow diagram and its `P0` paragraph are replaced by the rung (the diagram starts at the ladder, `P1` follows it), `docs/specs/workflow-stages.md`'s prompt table loses its `P0` row with `tests/test_workflow_stages_doc.py` green, `docs/specs/06-configuration.md` §12 carries `require_preflight` beside `max_revisions`, and `docs/specs/08-decisions.md` §17 gains the implementation row on the next free `Z` recording the placement reversal, the report name (new runs only; the sixteen historical reports are never renamed) and the opt-in default.
