# Summary — 07-C6.2: Pin the chain's observable contract: messages, exit codes and dry-run text

**Branch:** `07-C6.2`
**Build results:** `docs/implementation-results/07-C6.2/build-results.md`
**Spec:** `docs/chain-contract.md` §6, §10, §11, §13; `design.md` §8.6 (invariants I1/I2), §17 (Z66 preflight, Z67 implementation)

## 1. The problem it was solving

The chain layer's operator-visible output existed, but only as an accident of how three step
types happened to print. Contract §13 describes exactly one table of lines, one function that
prints them, a stream per line and four rules that make the section a contract rather than a
sample — and the engine did not yet honour it. A `workflow` or `script` step that exited
non-zero printed a `chain:  <step>  (<workflow>)  failed (exit <code>)` row **to stdout**, the
same stream as success lines, carrying no chain name and no trailing period, while every other
chain-layer refusal printed to stderr inside a ``chain `<chain>` step `<step>:` `` prefix. The
`on_unmet: end` branch — decision I2's graceful end — printed its line to stdout, unlike its
`unmet` sibling, and printed no closing `chain complete.` at all. Because those bytes are what
an operator and a downstream reader actually see, the preflight (Z66) fixed the three
corrections up front rather than leaving them to the implementer: no step start line, a stop
line that names the chain and goes to stderr, and `chain complete.` only after the graceful end.
This task implements those corrections and pins the result in tests.

## 2. The core idea

The central decision is that the stop and the closing line are **rows of the same `MESSAGES`
table**, not new formatting paths: `step_failed` is replaced by a `stopped` row with Z66's
literal backtick bytes, and `chain complete.` becomes a `complete` row rather than a bare
`print`. Keeping every line in one table through one `_say` call is what makes §13's
one-table/one-function rule exceptionless, so the §13 drift check and the
`test_the_one_message_point_is_the_only_print_in_the_engine` guard both hold without a carve-out.

Two consequences follow from that core. First, the stream is decided at the call site by
`error=True`: both non-zero call sites (`_run_script_step` and the `workflow` dispatch) and the
`unmet_end` emission pass it, so a stop or a graceful end lands on stderr where every other
refusal prints, while `chain complete.` stays on stdout. Second, the row is deliberately
*renamed* — `step_failed` → `stopped` — because §13 names the row for the event, and the old key
is module-private with no suite pinning it, so no shim was kept. Where Z66 fixed the bytes, this
task records the mechanics it left open in `design.md` §17 Z67 rather than re-deciding them.

## 3. What was built, piece by piece

In the engine (`aidw/workflows/chain.py`), the `MESSAGES` table loses its `step_failed` row and
gains `stopped` with the bytes ``chain `<chain>` stopped: step `<step>` (`<workflow>`) exited
<code>.`` — deliberately the same backtick convention the existing ``chain `<chain>` step
`<step>:` `` refusal prefix uses, so the stop reads as part of the same family and retires
`step_failed` without discarding the `chain stopped:` vocabulary `README.md` teaches for the
three legacy chains. One row covers every dispatched non-zero step: a `script` stop renders
`script` in the workflow slot rather than getting its own message path, and the step's own exit
code is still returned unchanged, preserving §10's pass-through rule. Both call sites —
`_run_script_step`'s non-zero branch and the `workflow` dispatch's — now emit it with
`error=True`, which is what moves the line off stdout.

A second row, `complete`, is `chain complete.`, and it is emitted by one call, `_say("complete")`,
placed immediately after `_say("unmet_end", …)` in the `on_unmet: end` branch and before that
branch's `return EXIT_OK`. The `unmet_end` emission itself gained `error=True`, aligning the
graceful end with its `unmet` sibling on stderr and with §13's stream column. The placement is
the whole point: a chain whose every step succeeded still ends on its last outcome row, because
printing `chain complete.` there would turn decision I2's graceful exit-0 end into a general
success banner and contradict §13's third rule. No start line was added, so a real run still
prints exactly one line per step and Z52's R7 rule stands unamended; the only line naming a
step's id, type *and* workflow remains the `--dry-run` plan row.

The new suite `tests/test_chain_contract.py` is what turns all of this from behaviour into a
contract. It holds one test per §10 exit-code row (six), each asserting both the returned code
and the exact line(s) on the correct stream — so the stop line's stream, its chain name and the
pass-through of an arbitrary step code are pinned by test rather than by comment. Alongside
those it pins a byte-for-byte `--dry-run` plan golden over a chain with one `workflow`, one
`gate` and one `script` step (writing no record, spawning nothing, exiting 0),
purity/fail-closed checks (dispatching never mutates `definition` or `inputs`, every refusal
leaves the records it contracts for, no refusal ever reaches stdout), a `chain complete.`-only-
after-the-graceful-end test, §13 table reconciliation (every §13 row is a `MESSAGES` row and
`_say` is the only print), and a seeded property run.

`tests/test_chain_tokens.py` had to be re-baselined because its two `on_unmet: end` cases pinned
the old stdout stream: their assertions now pin the end line on stderr — an exact single-line
assertion in the engine test — and `chain complete.` as the whole stdout side. That file is
absent from the task prompt's suite list, a gap the full suite surfaced and which is recorded in
`design.md` §17 Z67 rather than retro-fitted into the prompt. Finally, `design.md` §17 gains row
Z67, recording the implementation and every mechanic Z66 left open: the rename, `complete` as a
table row, the placeholder-pattern drift check that reads §13's cells as notation and scopes the
match to the enumerated rows (with the seven prose-only rows pinned as a closed set), and the
fail-closed statement.

One notable non-change: `docs/chain-contract.md` needed no correction. All fourteen of §13's
enumerated cells match the `MESSAGES` values byte for byte once the cells' `<…>` placeholders
are read as notation (a markdown single-backtick span cannot carry backticks), so no heading
moved and the file is untouched by the change set.

## 4. What it deliberately did not do

The task stops short of C7.1: `aidw/workflows/run.py` is not deleted, `chains.example.yaml` is
not shipped, README's `aidw run` section and its legacy I2 example are not rewritten, and the
three legacy chains' message bytes are untouched — that deletion and documentation rewrite is a
later task, and C7.1's "reproduces the I2 graceful end" means the effect (exit 0 with `fix`
skipped), never those legacy bytes. C7.2 — this repo's own `aidw/config.yaml` dogfood — is also
later. No workflow `run()` signature changed, no new step type, token family or memoization was
added (contract §12's boundary is unchanged), and `tests/test_design_doc.py` was deliberately not
re-baselined: its `chain complete.`-absent-from-§8.6 pin must stay green, and `chain complete.`
was not added to §8.6 prose. Per Z66 (1) no per-step *start* line was added. And no commit, push
or pull request was made from this stage — delivery owns that, which is why the build results
still record the PR as not yet opened.

## 5. Verification

The build results record every gate as passing. `uv sync --frozen` reported the lockfile in sync
(19 packages checked, exit 0, `uv.lock` untouched). The full suite — `uv run --frozen pytest` —
passed 3319 tests in 64.77s, cited from this run's recorded gate (`reused: gate 'suite' passed
for tree 8da477eddbfd … by stage 'update-traceability'`, recorded with the same four
write-target `--ignore` scopes as `prompts/pr.md`) rather than re-run a second time; the
contract and chain suites are included in that single invocation, so no separate count is
claimed for them. `uv run --frozen aidw doctor` exited 0 with 26 checks, 0 failed and 2 warnings
(dirty working tree, absent `.mcp.json` — both expected during a run). `aidw agents validate
--strict` reported 12 agent configs with 0 errors and 0 warnings, `aidw prompts check` reported
0 errors and 0 warnings across 18 workflow prompts, and `git diff --check` exited 0 with no
output. Lint and build are recorded as `n/a` with the reason that this repo declares neither
(`AGENTS.md`: pytest is the only verification), not as unverified rows.

At task level, every named gate passes in that same full-suite run: the six §10 exit-code rows,
the byte-for-byte `--dry-run` golden, the purity/fail-closed pair, the
`chain complete.`-only-after-the-graceful-end test, the two §13 reconciliation tests, and the
seeded property run (seed `20261220`, 24 runs). The existing chain suites needed no re-baseline
except `test_chain_tokens.py`'s two graceful-end cases, and `test_design_doc.py` is untouched and
green. The contract file's unchanged status was verified by `git status`, not by a test.

Two honest limits on that record. The end-to-end pair is marked covered by exit-code rows 2 and
3 rather than exercised as a manual CLI invocation — the recording stage runs no verification
beyond the gates, and the build results say so. And the suite gate is a reuse citation, not a
fresh run on this exact stage; the build results record its origin, tree and scope rather than
smoothing it into a first-hand pass.
