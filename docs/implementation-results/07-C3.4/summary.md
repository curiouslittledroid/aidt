# Summary — C3.4: Validate chains in `aidw doctor` and warn on unattended gates

**Branch:** `07-C3.4` · **Spec:** `design.md` §6, §8.6 (I1), §12.1, §17 (Z34, Z36, Z38, Z44,
Z47, Z48); `docs/chain-contract.md` §2.2, §7.2, §7.3; `docs/target-repo-config.md`

## 1. The problem it was solving

The protected-gate rule already existed on paper. `docs/chain-contract.md` §7.3 and design
§17 Z34 promise that a chain may auto-approve `approve-followups` unconditionally, while the
three gates that can publish or push a PR — `approve-task-prompt`, `approve-implementation-pr`
and `approve-fix-pr` — may be approved only by a repo-wide, reviewable config line,
`allow_unattended_gates: true`. What did not exist was that line, or the warning that is
supposed to make accepting it visible. The loader's `TOP_LEVEL_KEYS` omitted the name and the
schema had no node for it, so a repo writing the key the contract describes had it refused as
an unknown key. Design §17 Z47 records that hole precisely: `aidw doctor` and `aidw run` would
stop before any chain record existed, and 08-MR6.1 already writes the key into a repo config,
so the gap would have surfaced one task later as an apparently unrelated failure.

The second half of the problem was that a repo's declared `chains:` block had no verification
surface of its own. The loader validated it on the way to some other consumer, but `aidw
doctor` did not report it. That meant an operator could not see, in the one command whose job
is to describe the target's health, whether the chains they declared were structurally valid
or whether any of them had quietly widened the human-in-the-loop boundary. The rule §8.6 I1
depends on — that widening is an explicit config line doctor warns about — had no warn site
at all.

Both gaps mattered for the same reason: a rule that exists only in prose cannot fail closed.
Without a real key, the lever was unusable; without a doctor line, a chain could approve a
protected gate and nothing in the toolkit's ordinary diagnostics would say so.

## 2. The core idea

The central decision is to split the contract into a **declared-only lever** and **one shared
predicate**, rather than resolving a default or teaching doctor a separate rule. The key
`allow_unattended_gates` is stored in the declared `TargetConfig` only: it never enters
`ResolvedConfig`, `config_hash` or `aidw config show`, and its documented default is `unset`,
not `false`. That choice follows Z47's attachment of the lever to the declaration and avoids a
much larger consequence — a resolved default would move the config hash for every repo and
would make "absent" indistinguishable from "declared false". The same reasoning produced a new
reader, `_read_declared_bool` returning `bool | None`, because the existing `_read_bool` takes
`default: bool` and cannot keep declared, declared-false and refused apart; C5.3's future
load-time refusal needs those three states distinct.

The other decision is that **which** protected gates a step approves is answered by one pure
function in `aidw/chain_registry.py`, not by doctor-local logic. `approved_protected_gates`
returns gate names, not a boolean, in `GATE_NAMES` order. That shape is what lets both doctor
today and C5.3's loader refusal tomorrow name the exact gate, and having one shared predicate
is what stops the warning and the refusal from drifting into two slightly different readings
of §7.3. It also respects an existing hard constraint: the module's import set is AST-pinned
by equality, so the predicate adds no import at all.

Everything else follows from those two choices: doctor gains one `chains` line rather than
folding validation into `target config` or `compat status`; a bare key is a wrong-type error
because it carries a boolean rather than a block; and `to_dict` re-emits the key only when a
bool was stored, so an accepted config round-trips losslessly while a refused value is never
laundered into `null`.

## 3. What was built, piece by piece

**The loader learns a declared-only boolean.** In `aidw/target_config.py`,
`allow_unattended_gates` joins `TOP_LEVEL_KEYS` and the `TargetConfig` dataclass as
`bool | None`, read by the new `_read_declared_bool`. A non-boolean value — including a bare
`allow_unattended_gates:`, which YAML parses as null — produces the standard
`` `allow_unattended_gates` must be a boolean, got <type> `` ERROR and stores `None`, so a
refused config never carries a half-read flag. The asymmetry with `chains:` is deliberate and
recorded: `chains:` carries a verbatim block and treats a bare key as absent, while this key
carries a bool and therefore treats null as a wrong type, following the `enabled:`/`_read_bool`
precedent. `to_dict` emits the key only when a bool was stored, not by the `chains:` rule of
key presence, because key presence would re-emit a refused value as `null` and break lossless
round-tripping.

**The version gate is generalised, not duplicated.** C2.2's
`_check_chains_schema_version` became `_check_schema_version_gated_keys` over the new
`SCHEMA_VERSION_GATED_KEYS = ("chains", "allow_unattended_gates")`. A v1 file declaring either
key gets exactly one ERROR naming that key and both versions; a v2 file accepts; a v3 file is
refused only by `check_compatibility`'s existing `>` comparison, so the refusal is never
doubled. The boundary remains `< SUPPORTED_SCHEMA_VERSION` rather than `!=`, which is what
keeps that single-refusal behaviour intact.

**The four homes move together.** The key's declaration, the top-level boolean node in
`docs/schema/aidw-config.schema.json`, the field-inventory row in `docs/target-repo-config.md`
(type `boolean`, default `unset`, effect naming doctor's WARN and C5.3's load refusal), and the
`EXPECTED_DEFAULTS` entry stay in lockstep. They are not four independent documents: the
inventory test pins the documentation to exactly the keys the loader accepts, and the schema
test pins the schema properties to the dataclass fields, so a documented-but-unaccepted key
or the reverse is a red gate rather than a wording preference.

**The predicate is the shared seam.** `aidw/chain_registry.py` gains
`PROTECTED_GATE_NAMES` — `GATE_NAMES` minus `approve-followups`, in the same order — and
`approved_protected_gates(gates)`, which returns the protected gates set to the literal
`"approve"`. It is pure, reads only the loaded step's `gates`, never consults the flag, and
adds no import. `"ask"`, `"deny"` and anything else leave the set empty because `gates:`
*values* are C5.3's to validate; the predicate only answers which gate names are approved.

**Doctor gains one line, with two jobs.** `aidw/doctor.py` adds `_check_chains`, deliberately
separate from `target config` and `compat status`. It re-reads the declared config through
`resolve_config_path` and `load_target_config` — the `_check_compat` pattern, necessary because
`_check_target_config` discards the declared block and keeps only `ResolvedConfig` — then calls
`load_chains(..., workflows=WORKFLOWS)`. Every returned `Issue` renders through `format_issues`
as a FAIL carrying its dotted path. A bad `aidw.config.yaml` pointer is itself a FAIL with the
discovery refusal, never an OK about a config that was not read. With discovery clean, the
loader and the chain validator still run even when the loader reported ERRORs; those stay on
the `target config` line and are not re-reported, and the `chains:`-requires-v2 gate is
likewise not re-checked. Absent or empty `chains:` renders OK, never WARN.

For the authority half, doctor takes the union of the predicate across each chain's steps and
emits one WARN per (chain, protected gate), naming the chain, the gate and the
`allow_unattended_gates: true` lever. Two steps approving the same gate therefore produce one
WARN; one step approving two gates produces two. The WARN is predicate-driven and never
flag-conditional, because suppressing it when the flag is set would hide exactly the cost the
flag accepts. Status precedence is FAIL, then WARN, then OK; doctor's existing contract is
unchanged, so a WARN exits 0 and a shape failure exits non-zero.

**The decision record closes the loop.** `design.md` gains §17 row Z48, recording the
implementation and the choices the spec left open: per-key version refusals, declared-only
rather than a resolved `false`, the check's name and separateness, the non-flag-conditional
WARN, one finding line each within the single check, and the WARN's pointers back to Z34/Z47
and contract §7.3.

## 4. What it deliberately did not do

The task stops before enforcement, and each omission is a boundary rather than an oversight.
`gates:` *value* validation in `load_chains` and the exit-2 load-time refusal are C5.3's: this
task ships the predicate those will call, but does not consume the flag at load, so at this
task a protected-gate `approve` loads clean and is warned about regardless of the flag's value.
The engine work — C4.x, C5.2, C6.x, step execution, `--resume`/`--from`, `script` steps — is
untouched, because this is a config-and-diagnostics task, not a chain execution one.

`check_compatibility` and its D10 `>` verdict boundary are unchanged, so a v3 file keeps its
single refusal path. `docs/workflow-stages.md`, `uv.lock`, and the three legacy chain names'
dispatch are also untouched: no stage id, `when=` token, prompt, agent id or CI gate moved, and
the legacy `aidw run` behaviour is not this task's to replace. Finally, no commit, push or pull
request was made; delivery belongs to the later `/pr` stage, which is why the build results
record the PR as not yet opened.

## 5. Verification

The build results record all of the repo's gate commands, and the verification is green. The
frozen install succeeded (`Checked 19 packages`), the build produced both the sdist and the
wheel, and the full `uv run --frozen pytest` suite passed with **3004 passed in 49.81s**. That
suite result was not paid for twice: `aidw gate run` reported the gate as reused from the
`update-traceability` stage on tree `711177b4a845`, so the record cites the same run rather
than a second invocation. The four task modules
(`tests/test_doctor.py`, `tests/test_chain_registry.py`, `tests/test_target_config.py`,
`tests/test_target_repo_config_doc.py`) are covered by that one suite run; no separate subset
count was claimed, and the build results say so explicitly.

`uv run --frozen aidw doctor` passed with **26 checks: 0 failed, 2 warnings**, and the new
`chains` line reports `no chains declared` on this repo, which has no config file — an OK, not a
WARN. The two warnings are the dirty worktree and the missing `.mcp.json`, both recorded as
pre-existing. `aidw prompts check` passed with 0 errors and 0 warnings, `aidw agents validate
--strict` passed across 11 agent configs, and `git diff --check` was clean. The traceability
drift suite (the design-doc, target-config-doc and workflow-stages-doc tests) passed with
**130 passed in 0.82s**, cited from the earlier `update-traceability` stage rather than re-run.
The declared-only claim is covered inside the main suite by
`tests/test_target_config.py::test_declared_flag_never_reaches_the_resolved_config_or_config_hash`,
which asserts that the key is absent from both `aidw config show`'s resolved output and
`config_hash`.

One row is honestly **unverified**: the lint row. This repo configures no linter, formatter or
type-checker — both `AGENTS.md` and `design.md` §15 name `pytest` as the only verification — so
there was no command to run and the build results record it with that reason rather than
rounding it to a pass. No other failure or unverified outcome is present in the build results.
