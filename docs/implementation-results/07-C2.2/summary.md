# Summary — C2.2: Raise the target-config schema to version 2 and gate `chains:` on it

## 1. The problem it was solving

The configurable-chain layer of phase 07 needs a target config to be able to declare `chains:`
without the toolkit being forked or guessing what the file means. Before this task, `chains` was
not a recognised top-level key at all: it was still an "unknown key", so any file that declared
it was rejected with the wrong error, and there was no version boundary that said when the
declaration became legal. `SUPPORTED_SCHEMA_VERSION` was still `1`, so the reference
documentation and the schema had no way to distinguish a v1 file, which cannot carry chains,
from a v2 file, which can.

The ordering mattered as much as the rule itself. Several consumers read a target config through
the loader (`aidw tasks`, `aidw config show`, the workflow preflight, doctor's `target config`),
while the compatibility verdict only runs when a toolkit version is supplied. A chains rule
placed in the wrong one of those two places would have been enforceable from some commands and
silently ignored by others, leaving a v1 file with `chains:` accepted from the inspection
commands. The task existed to close that gap and to pin the version boundary in one place.

## 2. The core idea

The central decision was to put the gate in the **loader**, beside `_flag_unknown`, rather than
in `check_compatibility`. Every consumer goes through the loader, so a rule there refuses
uniformly, while `check_compatibility` stays the pure D10 verdict that E8.3 requires to live in
exactly one check. The boundary was chosen as `< SUPPORTED_SCHEMA_VERSION`, never `!=`, so that
a `schema_version: 3` file declaring `chains:` is refused by the existing greater-than
comparison alone and never doubled with a second chains error.

Everything else followed from that placement. `chains` had to become a real top-level key and a
`TargetConfig` field so that a v2 file could load and round-trip, and declared-ness had to be
defined as **key presence in `raw`, not value**, because a bare `chains:` parses to YAML `null`
and is still a declaration — both gated at v1 and preserved on reload at v2. `chains` is carried
verbatim and deliberately kept out of `ConfigDefaults`, `resolve_config` and `ResolvedConfig`, so
it is gated rather than resolved and the config hash does not move.

## 3. What was built, piece by piece

The core of the change is in `aidw/target_config.py`. `SUPPORTED_SCHEMA_VERSION` becomes `2`,
and `check_compatibility` is left untouched: it still refuses only versions greater than the
constant, with its existing message. `chains` joins `TOP_LEVEL_KEYS` and the `TargetConfig`
dataclass as `Any | None`, carried without shape validation, and `to_dict` emits it whenever the
`_declared` presence pattern says it was declared — the same pattern `workflows` uses — so a
declared `chains:` survives a reload, including as `"chains": None`. A new pure loader rule,
`_check_chains_schema_version`, fires on key presence when `schema_version` is declared and
below `2`, returning exactly one `Issue` naming the key, the declared version and the required
one. It is an `Issue`, never a raise, so the refusal stays fail-closed and documented.

`aidw/doctor.py` needed no logic change because the loader errors already flow onto the
`target config` line. Its `_check_target_config` docstring now names the chains gate explicitly
and states the division of labour: `target config` FAILs on the loader error while `_check_compat`
keeps reporting OK for the same file. That keeps the two checks distinct, which is what the
existing "exactly one check" doctor test guards.

The documentation and schema were moved in step with the code. `docs/target-repo-config.md`
documents `SUPPORTED_SCHEMA_VERSION` as `2`, explains that the chains gate exists for legibility
rather than safety (unknown keys were already errors at every level), and adds a `chains` row
with type `mapping`, default `unset`, and the v2 requirement; the container note marks `chains`
as the declared-only exception. `docs/schema/aidw-config.schema.json` gains a deliberately
permissive top-level `chains` property (`type: object`, no `additionalProperties: false`, no
fixed keys), because the schema-agreement test derives its expected property set from
`_dataclass_fields(TargetConfig)` and a field without a property would make a v2 chains file
schema-invalid. Tightening the block shape is left to C3.1. `design.md` gains one appended §17
row, Z38, recording the prompt-fixed loader placement and `< 2` boundary plus the
round-trip/declared-ness rules.

The tests follow the same three threads. `tests/test_target_config.py` adds the v1+chains
refusal cases (including bare `chains:`), the unchanged v1-without-chains path, v2 load and
round-trip (including the null case), v3 refused by the `>` comparison only, the guarantee that
`chains` never reaches `ResolvedConfig` or `config_hash`, the purity of the refusal, and the
permissive-schema case; the version pins are re-baselined from `2` to `3` where `2` had meant
"newer". `tests/test_doctor.py` adds the v1+chains `target config`-FAIL/`compat status`-OK case,
the v2-both-OK case and the v3-compat-FAIL case, with its evaluation-count and both-errors
fixtures re-baselined. `tests/test_target_repo_config_doc.py` pins the new `chains` default and
both rows. Two further files moved mechanically or to prove the boundary from the CLI:
`tests/test_cli.py` proves `aidw config show` and `aidw tasks` refuse at the loader with the
gate's message rather than "unknown key", and `tests/test_prompt_workflow_preflight.py` moved its
`schema_version: 2`-as-refused fixtures to `3`.

## 4. What it deliberately did not do

The task deliberately stopped short of the next layer of work. There is no
`aidw/chain_registry.py`, no validation of the `chains:` block shape, and no import of
`stage_registry` into the config layer — that is C3.1, which currently owns the shape and is the
reason the schema property is permissive rather than fixed. None of C3.2–C7.x exists either: no
signature resolution, no chain engine, no gate or script step execution, no resume/`from`, and no
deletion of `aidw/workflows/run.py`.

`aidw.config.yaml` dogfooding in this repository (C7.2) was left out, so this repo still has no
target config and doctor reports it absent. `docs/chain-contract.md` was not amended, because it
already states the rule and this task implements it. No new checker, status vocabulary,
prompt/agent id, CLI surface or CI gate was added. Finally, delivery was not performed: no
commit, push or pull request — the `/pr` stage owns that.

## 5. Verification

The build results record the repository's gates as passing, and the full suite as a cited gate
rather than a fresh run. `uv sync --frozen` reported `Checked 19 packages`, `uv build` produced
the sdist and wheel, and the full `uv run --frozen pytest` gate is recorded as `2820 passed in
49.97s` for tree `4d286915c5b9`, reused from the `update-traceability` stage with an identical
`--ignore` scope rather than paid for twice. `uv run --frozen aidw doctor` reported `25 checks: 0
failed, 2 warning(s)`, the warnings being the dirty working tree and the absent `.mcp.json`, both
pre-existing. `aidw agents validate --strict` reported `11 agent config(s): 0 error(s), 0
warning(s)`, `aidw prompts check` reported no errors or warnings, and `git diff --check` exited 0
with no output.

The task-scoped run of `tests/test_target_config.py tests/test_doctor.py
tests/test_target_repo_config_doc.py` recorded `378 passed in 5.87s` under its own gate, and the
build results mark each task-specific check as covered by that run.

Two outcomes are recorded honestly rather than rounded. Lint is **unverified**: this repository
configures no linter, formatter or type-checker, and `AGENTS.md` forbids adding one inside an
unrelated task, so there is no command to run. And the task-specific check "`git status
--porcelain` shows changes only under the Deliverables paths" is **unverified as stated**: as the
build results' deviations section explains, `tests/test_cli.py` and
`tests/test_prompt_workflow_preflight.py` are also modified — the former was not named in the
prompt's deliverables and gained two CLI refusal cases, the latter was named in the prompt's
traps and had its pins moved from `2` to `3`. Both changes are recorded in the design §17 Z38
file list, and no source, config or document outside the deliverable list was touched. Per-file
counts inside the full suite are not reported: the suite outcome is a gate citation, and no
second run was made to manufacture a breakdown.
