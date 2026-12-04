# Integration Test Guide — C8.1: One table of load-time refusals per step type, kept honest by a coverage test

**Branch:** `07-C8.1`
**Source of truth for what was built:** `docs/implementation-results/07-C8.1/build-results.md`
**Changes exercised:** `docs/chain-contract.md` (§3.1, §3.2, §3.3 and §5.2 each gain one
`| rule | seat | exit | pinned by |` table; §3.3's trailing prose refusals folded into rows),
`design.md` §17 (one added row, Z60) and the new `tests/test_chain_contract_tables.py`.

This is a **hand-run procedure**. Nothing in this document has been executed by the toolkit
while writing it, and no expected result below is a claim that a command was observed: each is
stated as an expectation for a human to check in their own checkout. Read-only `git` and file
inspection were used to write it; no test, gate, browser, cloud or deployed-stack command was
run.

---

## 1. What this guide covers

This procedure exercises the `07-C8.1` change on branch `07-C8.1`: the four new load-time
refusal tables in `docs/chain-contract.md` (15 rows in §3.1, 2 in §3.2, 20 in §3.3, 9 in §5.2 —
46 rows over the validator's refusal sites), the folding of §3.3's trailing-prose refusals into
its table, the Z60 implementation row in `design.md` §17, and the new AST-walking coverage test
`tests/test_chain_contract_tables.py` that reds the suite when `aidw/chain_registry.py` emits an
`Issue(ERROR, …)` site with no row and no closed exemption. It walks **one surface kind**: the
repository's existing tooling (the pytest suite, the `uv`/`aidw` gate commands, and read-only
inspection of the Markdown tables). It states explicitly why there is no custom CLI/TUI, browser
or external-action surface to walk. There is no runtime fixture and no target repo: the change
is documentation plus a test, `aidw/chain_registry.py` has zero diff, and nothing here executes
a chain.

All commands are run from the **toolkit checkout** (this repository) so `uv run` resolves the
project environment.

---

## 2. Scenarios

### 2.1 The repository's existing tooling

#### Scenario T1 — The new coverage module passes and asserts its own non-vacuity pins

1. **Prerequisites.** The toolkit checkout on branch `07-C8.1`, with `tests/test_chain_contract_tables.py`
   present in the working tree (the build results record it as a new, untracked file). `uv` on
   `PATH`. No target repo, cloud account, browser or network beyond what `uv sync --frozen`
   already needed. The file imports `aidw.chain_registry` and `aidw.paths.toolkit_root` and reads
   `aidw/chain_registry.py` plus `docs/chain-contract.md` from the toolkit root, so both files
   must be present — they are, in this branch's working tree.
2. **Command(s) or steps.**
   ```bash
   cd <aidt checkout>
   uv sync --frozen
   uv run --frozen pytest tests/test_chain_contract_tables.py -v
   ```
   `-v` is this guide's addition so the individual test names below are visible; the module's
   tests are confirmable in the changed file.
3. **Expected observable result.** A pytest summary with exit status `0` and no `failed`/`error`
   entries, listing the module's tests as passed, including at least these names that exist in
   the changed file: `test_each_of_the_four_sections_carries_exactly_one_refusal_table`,
   `test_every_documented_row_maps_to_a_real_refusal_site`,
   `test_every_refusal_site_maps_to_a_row_or_a_closed_exemption`,
   `test_the_exemption_list_is_closed_and_owns_nothing_a_table_owns`,
   `test_the_artifact_seat_rows_are_told_apart_by_the_rule_cell`,
   `test_the_guarded_non_string_kind_is_exempt_on_args_and_rowed_on_requires`,
   `test_the_dual_seat_token_kinds_carry_the_same_rows_on_both_seats`,
   `test_the_shared_unknown_key_site_has_one_row_per_allowlist`,
   `test_the_args_key_site_has_one_row_per_reason_branch`,
   `test_dropping_the_rows_that_own_a_site_uncover_it`.
   The build results record this module only as part of the full suite (`3166 passed`, gate
   `suite`, tree `f0326e44e8b2`, **cited not re-run**), so no per-module count is recorded there;
   do not expect this hand run's count to equal any number the build results state.
4. **How to tell pass from fail.** Pass = exit `0` and every listed test reported passed. Fail =
   any non-zero exit, or any `FAILED`/`ERROR` line. The assertions name the offending site:
   direction (a) fails on a documented row with no real refusal site (a phantom row or a
   paraphrased `seat`), direction (b) on a validator site with no row and no exemption, and
   `_exempt_sites` fails with `exemption … matches N sites, not one` if an exemption entry no
   longer identifies exactly one site. A uniform "all passed" printout with the module skipped
   or deselected would also be a fail — check that the collected count is non-zero.
5. **Cost, permission or destructive warning.** `none` — read-only test execution: the module
   reads `aidw/chain_registry.py` and `docs/chain-contract.md` and writes nothing. The seeded
   sweep uses `random.Random(20261209)` over 24 samples, so it is deterministic and needs no
   `hypothesis`.

#### Scenario T2 — The neighbouring pins still pass, with `tests/test_chain_registry.py` unmodified

1. **Prerequisites.** Scenario T1's `uv sync --frozen` completed. A git checkout with the branch's
   history available so the zero-diff claim is checkable.
2. **Command(s) or steps.**
   ```bash
   cd <aidt checkout>
   git diff --stat aidw/chain_registry.py tests/test_chain_registry.py docs/schema/aidw-config.schema.json
   uv run --frozen pytest tests/test_chain_registry.py tests/test_design_doc.py
   ```
   The first command is the command-level check the task prompt requires (zero diff to the
   validator and its spec, and to the schema). The specific pins the change relies on are
   confirmable in those files: `tests/test_design_doc.py::test_section_3_intro_names_the_script_step_as_the_only_cwd_declaring_type`
   (the §3.1/§3.2 blocks must still contain no backticked `cwd`),
   `tests/test_chain_registry.py::test_the_per_type_step_allowlist_is_the_contracts` and
   `::test_script_cwd_is_required_and_one_of_three_and_only_a_script_declares_it`.
3. **Expected observable result.** `git diff --stat` prints **nothing** and exits `0` for all
   three paths (the build results record this as verified: `aidw/chain_registry.py` is
   byte-identical to `main`), and the pytest run reports exit `0` with no failures. The build
   results record both modules only inside the full-suite run (cited, not re-run), not per-test;
   this hand run is the observable per-module result.
4. **How to tell pass from fail.** Pass = empty `git diff --stat` output and a clean pytest
   summary. Fail = any diff line (the change would have reached the validator, its spec or the
   schema — an explicit non-goal), or any `FAILED`/`ERROR`, in particular a failure of the
   `cwd`-absence pin (a §3.1 or §3.2 row or paragraph naming the `cwd` key) or of the
   per-type-allowlist pin.
5. **Cost, permission or destructive warning.** `none` — one read-only `git` command and a
   read-only test run.

#### Scenario T3 — The four tables carry the recorded row distribution and the folded rules

1. **Prerequisites.** The branch's working tree. No `uv` environment needed: this is read-only
   inspection of `docs/chain-contract.md` and `aidw/chain_registry.py` with standard text tools.
2. **Command(s) or steps.** From the toolkit checkout:
   ```bash
   awk '/^### 3\.1 /{s="3.1"} /^### 3\.2 /{s="3.2"} /^### 3\.3 /{s="3.3"} /^### 3\.4 /{s=""} \
        /^### 5\.2 /{s="5.2"} /^### 5\.3 /{s=""} \
        /^\| (must|is|names|for a|the four|a |declares|has|re-declares|`args` key)/{if(s!="") c[s]++} \
        END{for(k in c) print k, c[k]}' docs/chain-contract.md | sort
   grep -n 'must be name-shaped' docs/chain-contract.md
   grep -n 'must be a token string, got' docs/chain-contract.md
   grep -n '_is_name' aidw/chain_registry.py
   ```
   The `awk`/`grep` commands are ad-hoc read-only inspection, not `aidw` subcommands; they were
   inspected against this tree while writing the guide. Row-count verification is also asserted
   inside Scenario T1 by `test_each_of_the_four_sections_carries_exactly_one_refusal_table`, so
   this scenario is the human-readable cross-check, not a second gate.
3. **Expected observable result.**
   - `awk` output exactly: `3.1 15`, `3.2 2`, `3.3 20`, `5.2 9` (46 rows; the build results
     record the same distribution).
   - The name-shape `grep` finds the §3.3 row on seat
     `chains.<chain>.steps[i].script.artifacts.<name>` whose `pinned by` cell names
     `_check_script_artifacts` (`_is_name`) — the rule the 07-C5.2 run shipped late.
   - The `must be a token string, got` `grep` finds exactly the §5.2 row on the
     `chains.<chain>.steps[i].requires[j]` seat and **no** `…args` row (the non-string-token-value
     kind is exempt on `args`, because the `args` call site passes only
     `isinstance(value, str) and _looks_like_token(value)` values).
   - The `_is_name` `grep` finds the validator helper plus the §3.3 name-shape refusal text at
     `aidw/chain_registry.py` (the `must be name-shaped — the artifact name is the key` message),
     confirming the row's fragment is verbatim rather than paraphrased.
4. **How to tell pass from fail.** Pass = the four counts, one name-shape row, one `token string`
   row on the `requires[j]` seat only, and a matching `_is_name` message in the validator. Fail =
   any other count (a missing or duplicated table, or a moved row), a name-shape rule with no
   row, a `token string` row on the `args` seat, or a row fragment that does not appear in the
   validator's message.
5. **Cost, permission or destructive warning.** `none` — read-only text inspection of two files.

#### Scenario T4 — The repository's five gates, plus whitespace

1. **Prerequisites.** The toolkit checkout on `07-C8.1`; `uv` on `PATH`; the machine state a
   normal developer environment has (git, and whatever `aidw doctor` probes). No network is
   required beyond `uv sync --frozen`'s existing needs. This is the full gate list
   `AGENTS.md` fixes — run exactly these and no others.
2. **Command(s) or steps.**
   ```bash
   cd <aidt checkout>
   uv sync --frozen
   uv run --frozen pytest
   uv run --frozen aidw doctor
   uv run --frozen aidw agents validate --strict
   uv run --frozen aidw prompts check
   git diff --check
   ```
   `git diff --check` is the whitespace row the build results record; it is a `git` check, not a
   sixth `aidw` gate.
3. **Expected observable result.** All commands exit `0`, and the recorded shapes are: the suite
   summary with no failures (the build results record `3166 passed in 49.98s` for tree
   `f0326e44e8b2`, **cited from gate `suite`, not re-run**), `aidw doctor` with
   `26 checks: 0 failed, 2 warning(s)`, `aidw agents validate --strict` with
   `11 agent config(s): 0 error(s), 0 warning(s)`, `aidw prompts check` with
   `resolved repo prompts: 0 error(s), 0 warning(s)`, and `git diff --check` printing nothing.
   The two standing doctor warnings on this machine are pre-existing and unrelated to this
   change; the build results do not name them.
4. **How to tell pass from fail.** Pass = the five `aidw`/`uv` commands exit `0` with the
   recorded summary shapes, and `git diff --check` is silent. Fail = any non-zero exit, a
   failure/error count above zero, a new doctor FAIL, or whitespace output. A doctor WARN is not
   by itself a failure; a doctor `fail` status or a changed warning count against the recorded
   `2` is. Do not read a changed **test count** as a failure by itself — the build results' count
   belongs to tree `f0326e44e8b2` and your checkout may legitimately collect a different number.
5. **Cost, permission or destructive warning.** `none` for the commands themselves, with two
   honest caveats: `uv sync --frozen` refuses a stale `uv.lock` rather than updating it (a
   failure there is a lockfile defect, not a fix to apply ad hoc), and `aidw doctor`'s probes
   may invoke `gh`/`pi` read-only and may leave machine-local run state under the toolkit's
   `runs/` tree, which is never committed. Do not edit `uv.lock` to make the sync pass.

#### Scenario T5 — Non-vacuity by hand: dropping a row reds the suite (reversible)

1. **Prerequisites.** Scenario T1 passing, and a scratch copy of the contract file. **The
   branch's change is uncommitted in the working tree** (build results: `design.md` and
   `docs/chain-contract.md` modified, the test file untracked), so the restore procedure below
   must be a file copy — never `git checkout --`, which would revert the whole branch
   change.
2. **Command(s) or steps.**
   ```bash
   cd <aidt checkout>
   cp docs/chain-contract.md /tmp/c81-chain-contract.backup.md
   # delete exactly one table data row, for example the §3.3 name-shape row:
   #   | must be name-shaped — the artifact name is the key of a `<step>.output.<name>` token | ...
   uv run --frozen pytest tests/test_chain_contract_tables.py
   cp /tmp/c81-chain-contract.backup.md docs/chain-contract.md
   ```
   Then repeat once with a shared-seat row instead (for example a row whose seat is
   `chains.<chain>.steps[i].args`, such as `names unknown artifact`, or one of the three
   `_check_args_keys` rows), restoring after each try. The deleted line must be a data row, not
   the header or the `|---|---|---|---|` separator.
3. **Expected observable result.** Each mutation produces a **failing** run — exit status `1` —
   with the assertion naming the now-uncovered refusal site (the artifact name-shape site for the
   sole-row deletion; the shared site for the shared-row deletion). After the restore, the same
   command returns to exit `0`. The build results record exactly these throwaway mutations as
   observed and reverted during implementation, and state they were *not* shipped; this scenario
   reproduces the observation, it does not add a new result.
4. **How to tell pass from fail.** Pass = a failing run for each mutation, then a passing run
   after the restore, and `git diff --stat docs/chain-contract.md` showing the branch's own
   `95 +` change again (not more, not less). Fail = a mutation that the suite accepts (the
   coverage is vacuous at that site), or a restore that leaves the tree different — verify with
   `git diff --stat` and, if in doubt, compare against the backup copy.
5. **Cost, permission or destructive warning.** **Destructive and reversible only if done in this
   order.** You are editing a tracked, uncommitted file; a mistyped deletion plus
   `git checkout -- docs/chain-contract.md` destroys the branch's change. Keep the
   `/tmp/c81-chain-contract.backup.md` copy until the scenario is finished, restore by copy, and
   delete the backup in Teardown. Do not commit, and do not run the mutation on a checkout whose
   change you cannot restore.

---

### 2.2 Custom CLI/TUI commands

**No scenario.** The change adds and changes no `aidw` subcommand, flag, route or rendered
screen: `git diff --name-only` on this branch lists only `design.md` and
`docs/chain-contract.md`, with `tests/test_chain_contract_tables.py` untracked, and the build
results record `aidw/chain_registry.py` and the schema with zero diff and no `docs/chain-contract.md`
§11 CLI-surface move. The `aidw doctor`, `aidw agents validate --strict` and `aidw prompts check`
commands in Scenario T4 are the repository's existing **verification gates**, run to prove the
documentation change did not disturb them — not a new or changed CLI surface. A CLI scenario
asserting new behaviour here would be invented, so none is given.

### 2.3 Browser UI flows

**No scenario.** No file in this change touches a browser, a rendered screen, a route or an HTTP
endpoint: the diff is two Markdown documents plus one pytest module, all of which read local
files. There is no server to start and no page to load, so a browser scenario would be invented.

### 2.4 External actions (cloud providers, GitHub, deployed stacks)

**No scenario.** The change introduces no cloud-provider command, no bucket, role, ARN or
deployed resource, and no GitHub write. The subject matter is the *contract* for chain
validation; this task executes no chain, workflow, gate or script (the build results list any
validator or behaviour change as an explicit non-goal). `aidw doctor`'s probes in Scenario T4
can reach the machine's own `gh`/`pi` installations read-only, which is why a pre-existing WARN
there is not this change's result — but no scenario here calls a cloud account or a deployed
stack, and writing one would require inventing credentials and a command that do not exist in
the tree.

---

## 3. Teardown

The scenarios create only local, disposable state. Undo all of it; nothing was deployed, no
cloud resource or spend was created, and no branch, commit or pull request is part of this
guide.

1. **The scratch copy from Scenario T5** — delete it once the contract file is restored and
   `git diff --stat docs/chain-contract.md` shows the branch's own `95 +` change:
   ```bash
   rm -f /tmp/c81-chain-contract.backup.md
   ```
2. **The contract file itself** — confirm it is back to the branch's change, not to `main` and
   not carrying a leftover mutation:
   ```bash
   git diff --stat docs/chain-contract.md
   git status --porcelain
   ```
   Expected state: `design.md` modified (`1 +`), `docs/chain-contract.md` modified (`95 +`), and
   `docs/implementation-results/07-C8.1/` plus `tests/test_chain_contract_tables.py` untracked —
   the state the build results describe. If `docs/chain-contract.md` shows 0 lines, the branch
   change was reverted: restore it from your own copy or the branch's reviewable diff, not by
   guessing the tables.
3. **The toolkit checkout's run state** — the scenarios write nothing into the checkout apart
   from the temporary mutation in Scenario T5. `uv sync` may refresh `.venv/` (git-ignored), and
   `aidw doctor` may leave machine-local state under the toolkit's `runs/` tree; neither is
   committed and neither needs cleaning for this change. Do **not** run `git clean`,
   `git reset --hard` or `git checkout --` in this checkout to tidy up — the change is
   uncommitted and those commands would destroy it.
4. **No environment variables** were set by any scenario, so nothing needs `unset`. No fixture
   repo, seed data, service or container was created; if you made a scratch target repo of your
   own for experiments, delete it, but the guide does not require one.

---

## 4. Could not be exercised in this environment

This section is mandatory and is deliberately not empty.

- **The `build` verification row.** The build results mark it **unverified**, with the recorded
  reason: this repo's gate list in `AGENTS.md` names no build command and the package is not
  built as a gate, so there is nothing to run. This guide carries that row as unverified — there
  is no command to reproduce.
- **The `lint` verification row.** The build results mark it **unverified**, with the recorded
  reason: this repo configures no linter, formatter or type-checker, and `AGENTS.md` §Tests says
  pytest is the only verification and none is to be added. This guide carries it as unverified.
- **A re-run of the full suite as a recorded observation.** The build results record
  `3166 passed in 49.98s` for tree `f0326e44e8b2` **cited from gate `suite`** (it printed
  `reused: gate 'suite' passed … by stage 'update-traceability'`), not re-run at recording time.
  Reproducing that reuse depends on the machine-local gate store under the state root, and a
  fresh run here would be a second, unreviewed result rather than the recorded one. Scenario T4
  therefore instructs a human to run the suite and check it is green; it cannot reproduce the
  build results' exact count or gate provenance.
- **Per-file test counts for `tests/test_chain_contract_tables.py`, `tests/test_chain_registry.py`
  and `tests/test_design_doc.py`.** The build results state these are inside the single
  full-suite invocation and that per-file counts are not reported; the specific test names in
  Scenarios T1 and T2 are confirmable in the files but their individual outcomes are not
  separately recorded. Any per-test result you see is from your hand run.
- **The throwaway non-vacuity mutations as shipped evidence.** The build results record them as
  observed and reverted during implementation, never shipped. Scenario T5 lets a human reproduce
  the observation, but the guide cannot present it as a recorded pass, and the tree a human
  leaves behind must show the branch's own diff.
- **A fully green `aidw doctor` run.** Scenario T4 asserts the command's summary shape, not the
  absence of every environment-dependent WARN. A whole-report pass additionally needs the
  supported bare-repo-plus-worktrees layout, authenticated `gh` and `pi` of the versions
  `aidw/doctor.py` checks, and network for its capability probes. The build results record
  `2 warning(s)` for the recording machine and do not name them; a different machine may show a
  different count for reasons unrelated to this change.
- **Any browser or cloud/deployed-stack flow.** Nothing in this change has such a surface
  (§2.3, §2.4). Exercising one would need credentials and an environment this guide must not
  drive, and no such command exists in the tree. If a later task changes the validator's
  refusals, a guide for *that* branch would still need no cloud account — the validator loads
  local YAML — but it would need a target repo fixture of the kind this docs-only change does
  not.
