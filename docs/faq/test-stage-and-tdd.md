# The test stage and TDD — does `/test` just write passing tests, and can a repo do tests-first?

> **Written:** 2026-12-03 · **Code as of commit:** `9c7c50a` (`main`)
> **Basis:** `prompts/test.md`, `prompts/impliment-task.md`, `agents/tester/AGENTS.md`,
> `agent-configs/{implementer,tester}.yaml`, `aidw/stage_registry.py`, `aidw/workflows/implement.py`
> — checked against `docs/specs/02-architecture.md` §5.4, `docs/specs/04-workflows.md` §§8.2, 8.6, `docs/specs/06-configuration.md` §12.1, `docs/specs/08-decisions.md` §17 (`D12`/`D13`, `Q1.1`/`Z10`, `Z28`) and
> `docs/specs/chain-contract.md` §3, §5, §12, plus `docs/tasks/07 - Configurable chains.md`.
> Human-only explainer: where this file and `docs/specs/` disagree, **docs/specs/ wins** — then
> fix this file.

## Short answer

**No, `/test` is not designed to write tests that always pass** — it runs a *different model*
than the implementer, is read-only with respect to implementation code, and a `Fail` verdict
mechanically blocks the PR. **And literal TDD (tests first, watch them go red, then implement)
is not the shipped shape** — but a target repo *can* set up red → green → independent-proof TDD
today, using a **repo-added stage** placed before the core `implement` stage in the workflow's
stage list. The new configurable-chains phase (07) does **not** add a "write failing tests"
step type; it makes the whole TDD-shaped workflow a composable, resumable unit.

---

## 1. What `/test` is for, and why it is not "make it pass"

`/test` (`I2` in `aidw implement`, `docs/specs/04-workflows.md` §8.2) is the *independent proof* stage: it runs
after `/impliment-task` and before `/update-traceability`. Its independence is structural, not
an instruction it could choose to ignore:

| Guard | Where | Why it blocks always-pass tests |
|---|---|---|
| **A different model authors the tests** | `agent-configs/implementer.yaml` (`deepseek-flash-latest`) vs `agent-configs/tester.yaml` (`gpt-5.6-luna`); `tester.model != implementer.model` is the §5.4 invariant | The tester's `AGENTS.md` states it: *"a different model authored the code, so your tests do not share its blind spots."* |
| **Read-only w.r.t. implementation code** | `prompts/test.md` "Not owned" | A real defect is reported `Fail`, never silently fixed — fixing the code would make the proof test its own fix. |
| **Assertions must fail when behaviour breaks** | `prompts/test.md` Boundaries | "Do not weaken assertions to make a change pass"; never weaken/skip/delete an existing assertion. |
| **Criteria are anchored, not rewritten** | `prompts/test.md` Process step 1 | Criteria come from the task prompt's `Done when`/`Tests`/`AC-n`/`INV-n` IDs, wording preserved — never rewritten to match the code. |
| **Honest verdict accounting** | `prompts/test.md` Return | `Unverified`, `out-of-scope` and `pre-existing` sit in a separate `Scope:` line and can never be laundered into a `Pass`. |
| **The verdict is mechanically enforced** | `docs/specs/04-workflows.md` §8.2, decision `Q1.1`/`Z10` | The workflow parses the bare `Test verdict: Pass/Fail` line; `Fail` on any in-scope criterion sets `BLOCKED`, exit 3, and `I6 pr` never runs. |

So the failure mode the design worries about — a test-writer that rubber-stamps its own
implementation — is addressed at the agent level, the prompt level, and the workflow level.

## 2. The honest caveat

The tester **writes tests against already-implemented code**, so the guards are *risk
mitigation, not a guarantee*. A post-hoc test can still encode the implementation's actual
(buggy) behaviour as if it were the spec. The design pushes hard against this — different
model, hand-calculated spec examples, property/metamorphic tests with pinned `seed`, criteria
anchored to the task prompt rather than the code — but an LLM test-writer is not formally
immune to overfitting. It is "independently proven," not "proven by an oracle."

## 3. Is literal TDD shipped? No

- The order is fixed: `I1 impliment-task` → `I2 test` (the workflow is I1 → I2 → I5 → I8 →
  I9 → I7 → I6). `I2`'s scope says explicitly it "runs after `/impliment-task`."
- The implementer prompt writes contract/property tests **as it writes the code** — "these
  tests are the executable specification of the module" — and runs a package-scoped smoke
  check *after*. That is *spec-first / test-alongside*, not *test-first*.
- There is no orchestrated "author failing tests from the spec, run them red, then implement
  against them" pass anywhere in the shipped stage registry.

What TDD actually wants — **tests not written by the same agent that wrote the code** — the
design already delivers via the I1/I2 model separation, just with tests coming *after* rather
than *before*.

## 4. Can a target repo set up TDD? Yes — a repo-added stage, not a chain step

The lever is `workflows.<name>.stages` in the target repo's config
(`docs/specs/target-repo-config.md` "`workflows:`"), which already ships. A declared list **replaces**
the toolkit's list wholesale, and a stage whose `id` is neither core nor repo-optional is a
**repo-added stage**, accepted in any position (`aidw/stage_registry.py:1162`).

The one constraint that matters: **core stages cannot be reordered, removed, or disabled**
(`docs/specs/` `D12`/`D13`; `stage_registry.py`). The core subsequence must stay in registry order
— for `implement`, `impliment-task` → `test` → `record-implementation-results` →
`summarize-implementation-results` → `write-integration-test-guide` → `update-roadmap` → `pr`
(`I3 update-traceability` and `I4 update-architecture` are the only repo-optional ids). But a
repo-added stage can be interleaved *anywhere*, including **before** `impliment-task`.

So a TDD-shaped `implement` workflow (`<aidw_dir>/config.yaml`, `schema_version: 2`):

```yaml
workflows:
  implement:
    stages:
      - id: tdd-author-failing-tests      # repo-added — runs FIRST
        prompt: prompts/tdd-author-failing-tests.md
        agent: tdd-test-author
        model: openrouter/openai/gpt-5.6-luna   # distinct from the implementer's model
      - id: impliment-task                # core I1 — code + its contract tests
      - id: test                          # core I2 — independent proof
      - id: record-implementation-results # core I5
      - id: summarize-implementation-results  # core I8
      - id: write-integration-test-guide  # core I9
      - id: update-roadmap                # core I7
      - id: pr                            # core I6
```

The `tdd-author-failing-tests` stage is backed by two files the repo ships in its relocated aidw
directory (config discovery: `docs/specs/chain-contract.md` §2.1):

- `prompts/tdd-author-failing-tests.md` — "write the acceptance tests from the task prompt's
  `Done when`/`Tests`/`AC-n`/`INV-n` IDs, run the narrowest test command, and report them
  **red**."
- `agent-configs/tdd-test-author.yaml` — a full agent config (with `write`, `edit`, `bash`
  tools) so the stage can both write and run the tests to prove the red.

The existing workflow then does the rest for free: `impliment-task` makes them green (its prompt
already runs a package-scoped smoke check), and `test` independently re-proves against the same
criteria with its `Test verdict:` enforcement. If you want the tests-first author to be a
*different* model from the implementer (the property TDD is after), give `tdd-test-author` a
model distinct from `implementer`'s — the §5.4 independence check applies to the loaded agent
dict, and the per-stage `model:` override is an explicit operator choice.

## 5. What phase 07 (configurable chains) changes — and doesn't

`docs/specs/chain-contract.md` gives a repo exactly three step types (§3):

- a **`workflow` step** runs one of the five fixed workflows *in its entirety* — there is no
  "run one stage" or "run an arbitrary prompt" step;
- a **`script` step** is an out-of-process executable, explicitly a "setup/extension hook"
  (§3.3) and — per §12 — "never consulted for verification";
- a **`gate` step** is a human approval checkpoint.

None of these can author tests first. `chain-contract.md` §3.4 is explicit: *"a new workflow is
a toolkit change … `workflows:` in the config can override their stages and may not author a
sixth."* So the extensibility for "do something before implementing" is **stage-level, not
step-level**, exactly as in §4.

What the chain layer *does* add is the **outer loop**: compose the now-TDD-shaped `implement`
workflow into a resumable chain —

```yaml
chains:
  tdd-task-to-pr:
    inputs:
      task_prompt_path: {type: path}
    steps:
      - id: build
        workflow: implement
        args: {task_prompt_path: "$input.task_prompt_path"}
      - id: review
        workflow: review
      - id: fix
        workflow: fix
```

— with `--set` typed inputs, `gate` checkpoints, and preconditions like the `task_worktree`
built-in. A `script` step *could* run the test suite, but as a setup hook, not as a recorded
verification gate: per §12, verification gates stay inside workflows (`aidw gate run`), so the
"is it red?" evidence belongs in the TDD stage's own prompt, not in a `script` step.

**Status note:** as of this commit the chain engine is not yet built — `docs/tasks/07 -
Configurable chains.md` marks C2.1/C2.2/C3.1/C3.2 done, C3.3 onward open. The
repo-added-stage mechanism in §4 is already-shipped behaviour and works without any of that.

## 6. What the toolkit enforces vs. what it trusts

- **Enforced:** stage *ordering* (core order is validated, `validate_stage_list`), that a
  repo-added stage's `agent` and `prompt` resolve (otherwise preflight refuses), the §5.4
  independence invariant, and the `Test verdict:` gate that blocks `I6` on `Fail`.
- **Trusted:** that the red is real. Nothing mechanically checks "the tests actually failed
  before `impliment-task` ran" — exactly as nothing checks `/test`'s verdict is honest beyond
  parsing the declaration. "Red" is an evidence claim the TDD stage's prompt reports, on the
  same trust model as the rest of the agent-driven stages. Want it recorded as a gate? Have the
  TDD stage run `aidw gate run` *inside* the workflow, where verification gates live (§12) —
  not in a `script` step.

## Bottom line

- `/test` is not designed to produce always-passing tests; it is an independently-modelled,
  read-only proof stage whose `Fail` blocks the PR.
- Literal TDD is not shipped, but a target repo can build **red (repo-added stage) → green
  (`impliment-task`) → independent proof (`test`)** today via `workflows.implement.stages`.
- Phase 07 does not add a "tests first" primitive; it turns the whole workflow into a
  composable, resumable unit a TDD-shaped stage list slots into.
