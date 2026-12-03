# Summary — C3.3: `aidw run --list` and typed `--set` input parsing

**Branch:** `07-C3.3` · **Spec:** `design.md` §14, `design.md` §17 (row Z44, with the Z46 row
this change adds), `docs/chain-contract.md` §2.1, §4.1, §10, §11,
`docs/tasks/07 - Configurable chains.md` (the C3.3 entry)

## 1. The problem it was solving

The task sits in the middle of Epic C3, the epic that makes chains configurable rather than
hardcoded. C3.1 gave the target config a validated `chains:` block and a `ChainInput` type;
C3.2 taught the loader to resolve a workflow step's `args:` against the real `run()`
signature. What neither changed was the command a person actually types. `aidw run` still
knew exactly three chain names — `task-to-pr`, `prompt-to-fix`, `review-and-fix` — each
taking the positional `phase epic task` form and dispatching straight to
`aidw/workflows/run.py`. A target repo's own `chains:` declaration was therefore something
the validator knew about and the CLI did not: there was no way to discover which chains a
repo declares, and no way to invoke one. The declared inputs had no entry channel either, so
a chain's typed inputs (`string`, `int`, `bool`, `path`, required or defaulted) were, from
the operator's side, inert configuration.

That gap mattered for two reasons the recorded material makes explicit. First, an
unreachable `chains:` block is config that silently does nothing — the failure mode the
whole phase exists to avoid. Second, without a single typed input channel, every later
consumer (the C4.1 chain record, the C4.2 engine) would have had to invent its own value
parsing, and the contract's refusal rules in §4.1 could not be enforced anywhere. The
contract text was already in place; what was missing was the CLI surface that reads it,
binds it, and refuses against it before anything runs.

## 2. The core idea

The central decision is that the new surface is **config-driven and additive, and it refuses
rather than half-runs**. `aidw run` grows two things and keeps everything it already had: a
`--list [--json]` form that enumerates the declared `chains:` block in *declaration order*,
and a repeatable `--set k=v` as the single input channel for a non-legacy `<chain>`. The
three legacy names keep their `phase epic task` positional dispatch untouched under
`LEGACY_CHAINS`; only a name that is not legacy enters the config-chain path.

Three consequences follow directly from that choice. Because `--list` and `--list --json` are
one payload rendered two ways — exactly
`{"chains": [{"name", "inputs": [{"name", "type", "required"}]}]}`, with `default` printed
by neither form — the two forms cannot drift apart about content or order, and re-sorting is
excluded by construction: the output follows the mapping the operator reads. Because the
engine does not exist yet (C4.2 owns it), a config-chain invocation whose inputs resolve
successfully **refuses at exit 2 with a message naming C4.2 and runs nothing**; exit 0 there
would have been a silent no-op claiming a chain ran when no step was dispatched, which is
precisely what §10's temporary exit-code row exists to prevent. And a resolved invocation
yields the chain's **complete** input set, not just what the caller typed: an unsupplied input
takes its declared `default`, and a defaulted `path` goes through the same resolution and
must-exist rule as a supplied one, so the two cannot disagree about what the engine will
eventually receive.

The other decision that shaped the layout is where the pieces may live. `chain_registry` has
its AST import set pinned *by equality*, so coercion stays pure there (`string` identity,
`int` via `int()`, `bool` accepting exactly the six spellings `true`/`false`/`yes`/`no`/`1`/`0`,
`path` passing its string through) and gains no `pathlib`/`os`. Resolving a `path` against the
control worktree, the must-exist check and default-filling are the CLI's, because only
`cli._roots()` resolves that root. And the `workflows=` mapping — the five registry names to
their workflow modules — could live neither in `chain_registry` (which may not import a
workflow module) nor in `cli` (which `doctor` cannot import, since `cli` imports `doctor`), so
it moved into one new neutral module both can share.

## 3. What was built, piece by piece

**One neutral home for the wiring.** `aidw/chain_wiring.py` is new and small on purpose: it
holds the single five-module `workflows=` mapping, as a `MappingProxyType`, that `cli` imports
today and `doctor` and the engine will import later. Its existence is not stylistic — the two
obvious homes are both barred by existing import rules, and rebuilding the mapping at each
call site would let the three consumers disagree about which module backs which workflow name.

**Pure coercion, and a reserved error that finally has a raiser.** `aidw/chain_registry.py`
gains `coerce_input(raw, declared_type)` together with the `BOOL_INPUT_VALUES` table that pins
the six accepted boolean spellings. The function is deliberately I/O-free so the module's
import set stays exactly what the AST test asserts. `bool` matching is exact and never
case-folded, because §4.1 names *exactly* six spellings — accepting `TRUE` would be a superset
that someone would later have to keep in sync. The same module documents `UnknownChainError`
(the hierarchy Z41 reserved) and now carries its first raise site: a `<chain>` that is neither
legacy nor declared goes through it. `ChainFieldError`'s second raise site is documented
alongside, so the module's error surface reads as one story rather than two unrelated
additions.

**The CLI surface, and every refusal through one renderer.** `aidw/cli.py` is where most of
the change lands. The `run` parser gains `--list`, `--json` and repeatable `--set`, and the
`<chain>` positional becomes optional; the legacy options (`--pr`, `--yes`, `--skip-gates`,
`--deny-gates`, `--gate-default`, `--strict`, `--dry-run`, `--parallel`, `--force-model`,
`--max-iterations`, `--allow-incomplete-prereqs`) stay exactly as they were, because
`tests/test_run_workflow.py` still exercises them. Discovery goes through
`resolve_config_path(target.root)` and `load_target_config` rather than composing
`<target>/aidw/config.yaml` inline, so an `aidw.config.yaml` `aidw_dir:` pointer moves the
whole convention including `config.yaml`, with no fallback — a pointer issue set and an invalid
`chains:` block are the same exit-2 refusal, before any chain record exists. The helpers
`_configured_chains`, `_configured_chain`, `_chain_listing`, `_print_chain_list`,
`_declared_inputs_text` and `_resolve_chain_inputs` split the work along the line the task
fixed: listing, resolution and formatting in the CLI, pure coercion in the registry. Binding
is one path for supplied and defaulted values alike — `_resolve_chain_path` is shared by
both — which is what keeps a typed `--set` and a declared default from being validated by two
different rules. Every refusal — unknown input name, a value that does not parse as its
declared type, a missing required input, a non-existent `path` (supplied or defaulted), an
unknown chain, a usage error such as `--list` with `<chain>` or `--json` without `--list` —
renders through the existing `aidw.config.format_issues` and exits 2, naming the chain, the
input, the absent value and the expected type so the reader can fix the line rather than guess
it.

**The decisions recorded where decisions belong.** `design.md` §17 gains row Z46, which
records the implementation's choices — declaration order over sorting, one JSON shape for both
forms, the temporary exit-2 refusal, the neutral `chain_wiring` module, the untouched legacy
positional form, exact-match booleans, and the complete-binding/default-filling rule — so the
next task inherits the reasoning, not just the code.

**Tests that pin the contract, not the layout.** `tests/test_chain_registry.py` adds the
per-type coercion table, the exact `bool` word set, purity and determinism checks, a seeded
property test, an int metamorphic test, the undeclared-type caller-bug case and the
shared-mapping pin. `tests/test_cli.py` adds 19 tests covering text and JSON `--list` in
declaration order with the legacy names absent, the empty state, the pointer repo asserted
against the pointed-to file for both `--list` and a `<chain>` invocation, the exclusivity
rules, positional-input refusal, `--set` without `=`, every `--set` refusal path together with
the accepted side (every declared `bool` word, an absolute `path`), declared defaults applied
with a default `path` resolved and a non-existent default `path` refused, the invalid
`chains:` block for both forms, a v1 config through the loader, the untouched legacy positional
form, the help surface and the C4.2 refusal. `test_run_chain_rejects_unknown_name` was
re-baselined to the config-driven refusal, since it pinned the old three-name-only message.
Deliberately no byte-golden exists for the text `--list` layout: §11 fixes content and order,
not whitespace.

## 4. What it deliberately did not do

- **No engine.** C4.2 owns executing a chain. Here inputs are parsed, coerced and defaulted and
  then the invocation refuses at exit 2 naming C4.2; no step is dispatched or executed.
- **No chain record.** C4.1 owns the artifact. Every refusal here fires before a chain record
  directory exists, which is why the refusal tests assert the absence rather than the content.
- **No `aidw doctor` chain validation and no unattended-gate warning.** C3.4 owns those; the
  neutral `chain_wiring` module exists partly so that task can reuse it rather than duplicate it.
- **No `--resume` and no `--from <step-id>`.** C6.1 owns both flags.
- **No deletion of the hardcoded chains, `chains.example.yaml`, or rewrite of
  `docs/workflow-stages.md`'s "Chains (`aidw run`)" section.** C7.1 owns the cutover; until
  then `run.py` and the new engine are meant to coexist, which is exactly why the legacy
  dispatch stays untouched in this change.
- **No widening of any workflow `run()` signature**, and no edit to `docs/chain-contract.md`,
  `design.md` §14 or `docs/target-repo-config.md` — that contract text already describes this
  surface.
- **No byte-golden for the text `--list` layout**, because §11 fixes content and order only; a
  layout golden would pin whitespace the contract never promised.
- **No dependency added** and no change to `uv.lock`.
- **No commit, push or pull request.** Delivery belongs to the `/pr` stage.

## 5. Verification

All current outcomes were recorded against tree `b5d1daf22b18`, with the scope
`--ignore docs/implementation-results --ignore docs/architecture --ignore docs/tasks
--ignore docs/task-prompts`. `uv sync --frozen` passed ("Checked 19 packages in 0.52ms").
The full suite reported `2968 passed in 59.40s` — and the build results are explicit that this
outcome was **reused, not re-run**: `aidw gate run` matched the `suite` gate already recorded
for the same tree by the `update-traceability` stage, so no second expensive run was bought.
The task-scoped suite the task prompt names, `uv run --frozen pytest
tests/test_chain_registry.py tests/test_cli.py`, passed with `254 passed in 2.69s`. `aidw
doctor` reported `25 checks: 0 failed, 2 warning(s)` — a dirty working tree on branch `07-C3.3`
and a missing `.mcp.json`, both environmental. `aidw agents validate --strict` reported 11
agent configs with zero errors and zero warnings, `aidw prompts check` reported zero errors and
zero warnings, and `git diff --check` produced no output at exit 0.

The task-specific gates all pass in the recorded outcome. The `--list` text form prints
declaration order with each input's type and required-ness, the empty state is normal, and the
pointer config is read with no fallback; `--list --json` is exactly the one fixed shape; the
two invocation forms are exclusive and positional inputs are refused; every `--set` refusal
(unknown input, bad `int`, bad `bool`, missing required, non-existent `path`) exits 2 naming
chain, input, value and type; declared defaults are applied with a default `path` resolved
against the control worktree, and a default `path` that does not exist is the same exit-2
refusal; an invalid `chains:` block refuses both forms through `format_issues` on the dotted
path before any chain record, as does a v1 config through the loader; a valid invocation exits
2 naming C4.2 and runs nothing; the three legacy names keep their positional form and take no
`--set`; the unknown-chain test now pins the config-driven refusal; and the help surface
advertises both forms. On the registry side, the per-type coercion table, the exact `bool` word
set, purity and determinism, the seeded property test, the int metamorphic test, the
undeclared-type case, the pinned AST import set and the one shared five-module mapping all
passed. `tests/test_run_workflow.py` and
`tests/test_design_doc.py::test_section_14_documents_the_config_driven_run_surface` passed in
the full-suite run.

**This is the second recording of the branch, and the history matters.** The first recording,
against tree `d22c3b713f1d`, recorded the suite as **failed**:
`tests/test_cli.py::test_set_parsing_applies_defaults_and_resolves_default_paths` showed
`_resolve_chain_inputs` returning only the supplied input, with declared defaults never
applied. The build results state that a later `test` stage fixed this in `aidw/cli.py` — by
sharing `_resolve_chain_path` between supplied and defaulted values and filling unsupplied
inputs in `_resolve_chain_inputs` — added the
`test_a_declared_default_path_that_does_not_exist_is_the_exit_2_refusal` case, and amended the
Z46 row in `design.md` to record it. The failing entry for tree `d22c3b713f1d` remains in
`aidw gate list` as history, and the build results report only the current tree's outcomes.
This summary records that sequence as the build results give it; the recording stage itself
changed no code or tests.

One template row is absent rather than passing, as the build results record under "Deviations
observed during recording". **Lint and build are `unverified`**: this repository configures no
lint, formatter, type-checker or build step — `AGENTS.md` names exactly five gates and
`design.md` §15 makes `pytest` the only verification — so the template's example `uv build`
row (which belongs to another stack) was omitted rather than reported as a gate.
