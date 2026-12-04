# Summary — 07-C8.1: One table of load-time refusals per step type, kept honest by a coverage test

**Branch:** `07-C8.1`
**Build results:** [`build-results.md`](build-results.md) — the sole source for every fact and
verification outcome below.
**Spec:** `docs/chain-contract.md` §3.1–§3.3, §5.2, §5.3, §10; `design.md` §8.6, §17 (Z60).

## 1. The problem it was solving

`docs/chain-contract.md` is the execution contract for the chain layer (`design.md` §8.6), and
its §3.1–§3.3 described each step type's load-time refusals partly as rules, partly as trailing
prose. That prose was not a contract. The 07-C5.2 run had already shipped without documenting
one real refusal — the *shape of an artifact name* — because the surrounding sentence only
enumerated artifact *value* rules. The task prompt records that as the motivating failure: an
unwritten rule is a rule that silently goes missing.

There was a second, subtler problem in the prose form itself. Several refusal kinds share one
`Issue.source` — every `_check_token` kind surfaces on `chains.<chain>.steps[i].args` and
`chains.<chain>.steps[i].requires[j]`, every env kind on `…script.env`, the artifact name-shape
and value rules on the same `…script.artifacts.<name>` seat. A prose list that names only the
seat cannot tell those kinds apart, so "documented" could mean almost nothing. What was missing,
then, was not more documentation but documentation with a *machine-checkable* correspondence to
the validator's actual refusal branches.

## 2. The core idea

Give each of §3.1, §3.2, §3.3 and §5.2 exactly one table with the columns
`| rule | seat | exit | pinned by |`, and then *prove* the table against the code: a new AST
test walks `aidw/chain_registry.py`, collects every load-time `Issue(ERROR, <source>, …)` site,
and fails the suite whenever a branch exists without a row or a row exists without a branch.

The decision that made the rest follow was the **match key: seat plus a verbatim message
fragment, never the seat alone** (recorded as Z60 in `design.md` §17). Seat-only matching is
vacuous precisely where it matters, since a single row would then cover every token-kind
refusal on `args`. The fragment restores the distinction: rows that share a seat are told apart
only by their `rule` cell — for instance the artifact name-shape and artifact value refusals on
`…script.artifacts.<name>`.

Two consequences were fixed by the task prompt rather than chosen at implementation time, and
both are recorded in the build results. First, `_check_token` is seat-agnostic — its
`Issue.source` is the bare `source` parameter threaded from `_check_step_tokens`' two call
sites — so its kinds get **one row per caller seat** rather than one row per kind; the exception
is the non-string-token-value kind, whose `args` call site only ever receives values satisfying
`isinstance(value, str) and _looks_like_token(value)`, making that expansion unreachable from
any config. Second, shared step-level sites (`id` empty/duplicate, `_parse_requires`' five
kinds) are documented **once**, in §3.1, and cover all three step types, because coverage
direction (b) maps *validator sites*, not per-type instances — duplicating them per type would
be false precision about a single code path.

The alternative — per-step-type restatements, or a phrase-presence check like
`CHAIN_CONTRACT_REQUIRED` in `tests/test_design_doc.py` — was not taken. A phrase check passes
while the validator drifts, which is the failure this task exists to prevent.

## 3. What was built, piece by piece

**The four tables in `docs/chain-contract.md`.** §3.1 gains 15 rows, §3.2 two, §3.3 twenty and
§5.2 nine — 46 in total. Each `seat` cell is the exact dotted `Issue.source` the validator
prints (byte-identical paths such as `chains.<chain>.steps[i].script.artifacts.<name>`, with
f-string templates normalised to their seat shape), each `exit` is 2, and each `pinned by` cell
names the `tests/test_chain_registry.py` test or the `chain_registry.py` symbol that would fail
if row and validator disagreed. The distribution is not incidental: it is the ownership map the
task prompt prescribes. §3.1 owns the `workflow` step's `id`/`workflow`/`args`/`gates`/`requires`
rules — including the shared `id`/`requires` rows and the shared per-type unknown-key row naming
the five-key allowlist — plus the three per-key `_check_args_keys` kinds, whose prose home is
§4.2/§7.2 but whose refusal seat is this one. §3.2 is deliberately thin: the same shared
unknown-key site naming the `id`/`gate`/`requires` allowlist, and `_parse_gate`'s non-string
checkpoint name — no duplicate `id`/`requires` rows. §3.3 carries the `script` step proper
(`run`/`cwd`/`env`/`artifacts`, including the artifact **name** shape the C5.2 run missed), the
six `<step>.output.<key>` membership rows covering all three producer types, and
`_parse_script`'s two inner-mapping kinds. §5.2 holds the nine token *form* rows.

**The folding of §3.3's trailing prose.** The env allowlist issues, the artifact value and name
shape, and the unknown `<step>.output` key rule were *moved* into the §3.3 table rather than
rewritten: message wording, meaning and exit codes are unchanged, and §10 did not move because
no exit-code wording moved.

**`tests/test_chain_contract_tables.py`.** This is what keeps the tables honest, and it was
built to fail in exactly the two ways that matter. It walks `aidw/chain_registry.py` by AST —
the same technique `tests/test_chain_registry.py`'s import pin already uses — collecting every
load-time `Issue(ERROR, <source>, …)` site, keyed by normalised seat plus a stable fragment of
the message template, with parametric sources expanded through their call sites' concrete seats
so the two `_check_step_tokens` call sites yield one site per (kind, seat). Interpolated holes
in a site's message (`{step_type}` and the allowlist, `_check_args_keys`' `{reason}`) stay one
site whose key uses the template's literal parts, each hole matching any concrete text — which
is why the §3.1 and §3.2 unknown-key rows, and the three `_check_args_keys` rows, can all map to
their single site while their fragments stay mutually distinguishing. It then parses the four
tables' `seat` and `rule` cells and asserts both directions: every row's pair names a real
refusal site (no phantom rows), and every site maps to a row or to the closed, commented
exemption list. Direction (a) is an existence check, not a bijection — two rows may share a
site and one row may cover a site all three step types reach.

**The closed exemption list.** Exactly fourteen sites, each with a one-line comment naming
where its rule is still documented in prose: four chain-level sites, five `_parse_inputs` kinds,
the steps-list seat, the `steps[i]` structure seat, `_step_type`'s two branches of the
"exactly one step type" rule, and the one call-site-guarded `args` expansion of the
non-string-token-value kind. It is closed rather than exemplary on purpose: an exemplary list
would silently absorb every new site, and "no config seat" in the roadmap is read here as "no
seat in these four tables". The non-vacuity property test (seeded,
`CHAIN_CONTRACT_TABLE_PROPERTY_SEED = 20261209`, 24 runs) drops the rows that own a site and
confirms the suite reds.

**One design row in `design.md`.** §17 gains Z60 — the table schema, the seat-plus-fragment match
key including the interpolated-hole rule, the shared-site placement rule, the
one-row-per-caller-seat rule for `_check_token`, the closed-exemption reading and the touched
files — appended after Z59 with Z57–Z59 untouched.

The pieces hold each other in place: the tables state the contract, the AST test proves the
tables match the code, the exemption list makes "no row" a closed, auditable statement rather
than an omission, and Z60 records why the key is seat plus fragment so the next reader cannot
simplify it back to a vacuous seat-only match.

## 4. What it deliberately did not do

**No validator change at all.** No refusal, message, exit code or `Issue.source` was added,
removed or renamed: `aidw/chain_registry.py` has zero diff and `tests/test_chain_registry.py`
passes unmodified. The prompt's non-vacuity mutations (remove a sole-row row, remove a
shared-seat row, add an unmapped `Issue(ERROR, …)`) were observed and reverted during
implementation; they are not in the delivered change.

**C8.2 is untouched.** The preflight verdict and `aidw implement`'s prompt-stage refusal are a
separate task. The prompt-format half (`## Open decisions (blocking)`) already shipped on
07-C8 (Z59) and is neither re-implemented nor extended here.

**No schema, `docs/target-repo-config.md`, CI-gate or new-step-type change.** The tables mirror
the validator, not the schema, so `docs/schema/aidw-config.schema.json` was left alone.

**No roadmap edit.** `docs/tasks/07 - Configurable chains.md` belongs to the `update-roadmap`
stage.

**No commit, push or pull request.** Delivery is the `/pr` stage's; the build results record that
the implementation was still uncommitted in the working tree at recording time.

**§10 did not move.** It remains the sole authority for exit codes, which is why every row can
assert 2 without restating the table.

## 5. Verification

All outcomes below are as the build results record them for tree `f0326e44e8b2`, under the
workflow's declared scope `--ignore docs/implementation-results --ignore docs/architecture
--ignore docs/tasks --ignore docs/task-prompts`.

The install gate passed (`uv sync --frozen`, `Checked 19 packages in 0.48ms`). The full test
suite passed — `uv run --frozen pytest`, `3166 passed in 49.98s` — and it was **cited, not
re-run**: `aidw gate run suite` reported `reused: gate 'suite' passed …` for the same tree,
command and scope from stage `update-traceability` at 2026-12-04T21:43:36Z. Because of that
citation the run carries no per-file test counts, so the new coverage test's result is known
only as part of the one green full-suite invocation. The remaining three repository gates passed:
`aidw doctor` (`26 checks: 0 failed, 2 warning(s)` — passing, with two warnings the build
results do not name), `aidw agents validate --strict` (`11 agent config(s): 0 error(s),
0 warning(s)`) and `aidw prompts check` (`resolved repo prompts: 0 error(s), 0 warning(s)`).
`git diff --check` exited 0 with no output.

Two gate rows are **unverified**, each for the reason the build results give, and neither is a
pass: **Build** (`uv build`) is unverified because this repo's gate list in `AGENTS.md` names no
build command, so there is nothing to run; **Lint** is unverified because the repo configures no
linter, formatter or type-checker, and `AGENTS.md` states pytest is the only verification and
none is to be added.

The task-specific proofs are recorded as covered by named tests in
`tests/test_chain_contract_tables.py`: one table per section with the 15/2/20/9 distribution,
coverage direction (a), coverage direction (b), the closed exemption list owning nothing a table
owns, determinism and read-only behaviour of the walker and parser, the artifact-seat rows being
told apart by their `rule` cell, the unknown-`<step>.output`-key rows sitting on both consuming
seats, the non-string-token kind being exempt on `args` and rowed on `requires[j]`, the shared
unknown-key and `_check_args_keys` sites each getting one row per allowlist or per reason
branch, and the seeded non-vacuity property. Unchanged-input claims are recorded as verified by
command rather than by assertion: `git diff --stat aidw/chain_registry.py
tests/test_chain_registry.py docs/schema/aidw-config.schema.json` printed nothing, and
`git diff design.md` showed one added line at the end of the Z block, leaving Z57–Z59 untouched.

One recorded inconsistency, named rather than smoothed over: the build results' pytest section
describes "the re-baselined `tests/test_design_doc.py`" as being inside the full-suite
invocation, while the Files Changed table lists only the three deliverables and no edit to that
file. The build results do not record any re-baselining of
`tests/test_design_doc.py`; its pins are recorded as still green, and that is all this summary
claims.
