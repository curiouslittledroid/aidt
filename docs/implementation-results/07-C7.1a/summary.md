# Implementation Summary — C7.1a: Ship `chains.example.yaml` as runnable config

**Branch:** `07-C7.1a`
**Build results:** `docs/implementation-results/07-C7.1a/build-results.md`
**Task prompt:** `docs/task-prompts/07-C7.1a-prompt.md`

## 1. The problem it was solving

The toolkit can describe multi-step work as declarative chains (`schema_version: 2` configs with
ordered `prompt`/`implement`/`review`/`fix` steps, built-in tokens, `requires`/`on_unmet` and gate
policies), but it shipped no complete example of one. The three historical compositions —
`task-to-pr`, `review-and-fix`, `prompt-to-fix` — existed only as prose: operators reading
`docs/chain-contract.md` had to assemble a config from the spec's rules and hope it loaded. That
mattered because the very next step of this group of tasks (C7.1b) removes the legacy
`aidw run` path; without a copy-paste target file, an operator would lose the legacy surface and
have nothing trustworthy to migrate *to*. The task's purpose, as the build results state it, was to
make the shipped example "a complete, validator-clean `schema_version: 2` target config ... so an
operator migrating off `aidw run` has a copy-paste target instead of a prose description of one."

## 2. The core idea

The central decision was to treat the example as **reference-only config, not behaviour**: one new
repo-root file that nothing in `aidw/` ever reads, but which must nevertheless pass the *real*
loader pair (`load_target_config`, then `load_chains(config, workflows=chain_wiring.WORKFLOWS)`)
with zero issues. Everything else followed from that framing. Because the file is a reference, its
correctness has to be pinned by tests rather than by an engine path — hence a dedicated contract
suite that asserts the whole composition against one enumerated table and proves the table
non-vacuous by mutating the file. And because it is *shipped* reference, packaging had to carry it,
which is where the second-order decisions came from.

Where the recorded material names a choice between options, it is the packaging shape: a new
`ROOT_FILES` constant was preferred over adding a fourth `RUNTIME_ASSET_DIRS` key, specifically so
`ASSET_PREFIXES` stays dirs-only — a file key would have produced the match-nothing prefix
`chains.example.yaml/` and silently narrowed every assertion built on it. The build results record
that one `_is_bundled(rel)` predicate now backs the completeness check, the wheel/sdist equality and
the seeded property's `bundled` test.

## 3. What was built, piece by piece

At the centre is **`chains.example.yaml`** itself: a whole file (top-level `schema_version: 2`, not
a `chains:` fragment) declaring exactly three chains in the order `task-to-pr`, `review-and-fix`,
`prompt-to-fix`. `task-to-pr` runs `prompt` → `implement` with string inputs `phase`/`epic`/`task`,
the `prompt` step forwarding them as `$input.*` and `implement` taking the §5.4 built-in
`task_prompt` as a bare name. `review-and-fix` runs `review` → `fix`, declares only `phase`/`task`
(no `epic`, because review and fix never take it), and binds both steps with `args: {pr:
pr_number}` — the branch-derived built-in. That last point is the load-bearing one: `pr` is never a
declared input and `--pr` is one of the refused legacy flags, so the file cannot express "review an
arbitrary PR". The build results state the cost openly rather than hiding it: this chain reviews
only a PR that a recorded `implement` run opened on the derived branch. `prompt-to-fix` chains all
four steps with the same inputs as `task-to-pr`.

The gate policies are deliberately asymmetric and are the part a reviewer is most likely to
"tidy". `review-and-fix`'s `fix` carries `gates: {approve-fix-pr: ask}` and **no** policy for
`approve-followups`; `prompt-to-fix`'s `fix` carries `approve-followups: approve` and **no**
policy for `approve-fix-pr`. Swapping them would reproduce invariant I1 in the wrong chain —
auto-approving where a human decision is the point. The `ask` is written out even though §7.2 makes
it a deliberate no-op (it compiles into neither `skip_gates` nor `deny_gates`) so that a reviewer
does not strike it as dead config. Similarly, both `fix` steps carry
`requires: [{token: review_followups, on_unmet: end}]`, which is I2's mechanism: `on_unmet: fail`
is the default, so the explicit `end` is what makes a review that published nothing terminate the
chain at exit 0. The file never sets `approve` on a protected gate and never declares
`allow_unattended_gates` — §7.3 makes the former a load-time refusal — which is also why
`prompt-to-fix` loads unlicensed with zero issues.

The **contract suite, `tests/test_chains_example.py`**, exists because a reference file with no
runtime consumer has no natural failure mode. It loads the shipped file through the real loader so
§2.2's gate actually runs rather than being bypassed by `yaml.safe_load`, asserts zero issues,
`allow_unattended_gates is None` and the declaration order, and then compares the whole thing to a
single enumerated table covering per-step `args`, input names/types/required-ness,
`requires`/`on_unmet` and `gates`. It also proves itself non-vacuous: a reordered chain, three
re-gated variants and a chain that drops I2's `requires` each change the table while still loading
with zero issues, so a passing table means something. Two further tests record the file's
reference-only contract — nothing in `aidw/` reads it, loading is pure, and the loaded models are
read-only — and a seeded property run (seed `6825`, 32 runs) checks that every sampled single
mutation either changes the table or is refused at load.

The **packaging change** is what makes "shipped example" true. `pyproject.toml` gains the fourth
force-include entry mapping `chains.example.yaml` to the same path, so the file lands at the wheel
*root* while `docs/` stays out of the payload. `tests/test_packaging.py` was re-baselined to match:
`FORCE_INCLUDED` is a four-entry equality, `ROOT_FILES` holds the one root file, `ASSET_PREFIXES`
remains derived from the three dirs, `_is_bundled` is the single predicate used everywhere,
`BUILD_SCOPE` gained the file so `_git_state()` cannot ignore it, and a wheel-root/sdist assertion
was added. The build results note explicitly that the seeded property's `bundled` predicate had to
accept the root file: without it the property would have asserted the shipped
`chains.example.yaml` is *not* bundled and stayed green only because the pinned seed never sampled
it (preflight finding F3).

Finally, **`design.md`** carries the traceability: §3's tree now names the file and its opening
sentence reads three dirs plus one root file instead of "three repo-root sibling directories", and
§17 gains one appended row, **Z68**. No existing row was edited or renumbered, and F1's historical
"three runtime asset dirs" wording was left alone.

## 4. What it deliberately did not do

The task stopped short of the tasks sequenced after it, and the reasons are structural rather than
convenient. C7.1b — deleting `aidw/workflows/run.py` and the legacy chain surface — is a separate
task, and this one leaves `run.py` byte-identical and the `LEGACY_FLAG_DEFAULTS` /
`legacy_flag_refusal` / `legacy_resume_refusal` helpers in `aidw/workflows/chain.py` untouched; the
example has to exist first, so that the legacy path can go only once there is somewhere to migrate.
C7.1c's README rewrite (the `aidw run` section and its legacy-flag/I2 claims) and C7.2's dogfood
config for this repository are likewise later tasks. Beyond sequencing, the change touches no
engine or CLI behaviour at all — nothing in `aidw/` reads the file — introduces no new step type or
token family, and changes no workflow `run()` signature. It also declined to re-baseline
`tests/test_design_doc.py` or `tests/test_workflow_stages_doc.py`; the design-doc suite was expected
to stay green as-is, and it does.

Two things were left out for safety rather than for scope, and the build results list them under
non-goals: any `approve` policy on a protected gate, and any `allow_unattended_gates` lever in the
example. Both would be refused or would defeat §7.3's purpose. Delivery — commit, push, pull
request — belongs to `/pr`; the build results' PR line still carries the not-yet-opened note.

## 5. Verification

The recorded verification is a mix of one freshly run gate, one reused gate, a real packaging build
and the repo's non-test checks. The **full test suite** was not re-run by the recording stage: the
suite gate reported
`reused: gate 'suite' passed for tree 60f2ecb7917f ... by stage 'update-traceability' (3331 passed
in 60.44s)`, the same `--ignore` scope (the four configured write-targets:
`docs/implementation-results`, `docs/architecture`, `docs/tasks`, `docs/task-prompts`), with the
originating `-n0` run recorded as `3331 passed in 333.88s` on tree `ddd5010e4604`. The
**task-specific `smoke` gate did run**: one invocation covering
`tests/test_chains_example.py`, `tests/test_packaging.py` and `tests/test_design_doc.py`,
recorded as `passed: gate 'smoke' passed for tree 60f2ecb7917f ...` with `103 passed in 2.75s` and
zero failures. Its per-file breakdown — 11 cases for the new chain contract suite, 24 packaging
tests, 68 design-doc tests — carries every row of the designated test table as a pass: the §2.2
gate's refusal for absent and `schema_version: 1` files, the enumerated table, all four non-vacuity
mutations, purity/read-only, the seeded property run, the force-include equality, wheel-root and
sdist presence with `docs/` excluded, `_is_bundled` accepting the root file, and `BUILD_SCOPE`
including it.

Elsewhere: `uv sync --frozen` succeeded with the lockfile in sync (`Checked 19 packages in 1ms`,
and `uv.lock` is absent from the change set), so the frozen-install failure mode does not apply.
A real `uv build` produced both `aidt-1.7.0.tar.gz` and `aidt-1.7.0-py3-none-any.whl`, with
`chains.example.yaml` at the wheel root among 103 members, no nested `*/chains.example.yaml` copy,
no `docs/` member, and wheel bytes identical to the checkout's. `aidw doctor` returned
`26 checks: 0 failed, 2 warning(s)` at exit 0, the warnings being the expected in-run pair (a dirty
working tree on branch `07-C7.1a`, and a missing `.mcp.json`); `aidw agents validate --strict`
returned 12 configs with zero errors and zero warnings; `aidw prompts check` returned zero errors
and zero warnings; and `git diff --check` was clean. There is **no lint row**: `AGENTS.md` names
pytest as the only verification, so the template's lint example is marked `n/a` with that reason
rather than filled in with a command borrowed from another stack, and no lint gate was invented or
run.

Nothing in the build results is recorded as failed, and nothing is recorded as `unverified`; the
only non-pass rows are the lint row marked `n/a` for the reason above and the pull-request line,
which is a not-yet-opened note that `/pr` is to replace.
