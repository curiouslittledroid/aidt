# Summary — C2.1: Locate the aidw directory through an optional root pointer

## 1. The problem it was solving

A target repo's tracked configuration was pinned to one literal location: `<target>/aidw/`.
`config.yaml`, the prompt-override tree under `aidw/prompts/`, the `conventions.md` channel and
the agent-config override directory were each addressed by composing `root / "aidw" / …` at the
call site — in `target_config.py`, `prompts.py`, `runner.py`, `agents.py`, `inventory.py`,
`cli.py` and six separate places in `doctor.py`. While nothing moved, that was invisible. The
moment the configurable-chain layer of phase 07 needed a repo to declare a chain, it became the
obstacle: a repo had no way to say where its convention lived, and every consumer would have had
to learn a second location independently.

Moving it carried a second hazard: a half-relocated convention. `runner.resolve_prompt` was not
the only consumer of `<target>/aidw/prompts/`, and `conventions.md` is where a repo's gate
commands live (R10/R14) as well as its traceability artefacts. A pointer that moved the config
file but left prompts, conventions or `agent-configs/` behind would reintroduce the
shadow-in-package problem the relocation exists to prevent, and would let `config show`, a gate
heading or a doctor check read a different file than the workflows did.

The task prompt records that a draft had left the resolution mechanism open, and that the choice
mattered because the candidate shapes have different observable consequences: threading the aidw
dir into `validate_paths` would have changed a frozen signature and pulled a non-deliverable
caller into the change, whereas injecting a resolved default leaf through `resolve_config`
leaves both `validate_paths` and `agent_configs_override` untouched.

## 2. The core idea

The change introduces one resolution — `aidw/paths.py:resolve_aidw_dir(target_root)` — and makes
everything else read from it. The aidw directory is either the repo-relative (or absolute,
absolute winning) value of a single-key `<target>/aidw.config.yaml` pointer, or the historical
`<target>/aidw/`. The resolver is a leaf beside `TargetRepo.resolve` that imports no `aidw`
module, so the `target_config -> runner -> workflows` cycle cannot form through it.

The second half of the idea is that the whole convention moves together and not one file of it:
`<dir>/config.yaml`, `<dir>/prompts/`, `<dir>/conventions.md` and `<dir>/agent-configs/` all
follow that resolution, and a bad pointer is one refusal naming both the pointer file and the
missing path — never a silent fall back to `<target>/aidw/`. What makes "no fallback" expressible
without a second code path is that the resolver returns an `AidwDir` whose `usable_path()` is
`None` once the pointer is refused, so a consumer has no directory to fall back to.

Among the competing shapes, the recorded decision was to reach the `agent_configs_dir` default as
a `source == "default"` resolved leaf injected through an additive keyword-only parameter on
`resolve_config`, rather than by threading the aidw dir into `validate_paths`. That keeps the
existing merge labels and both consumers unchanged, and keeps a config-less repo's resolved config
byte-identical so its `config_hash` does not silently move.

## 3. What was built, piece by piece

Resolution starts in `aidw/paths.py`. `AidwDir` and `resolve_aidw_dir(target_root)` read the
pointer from the already-resolved target root, let an absolute `aidw_dir` win, and return a single
error — naming both the pointer file and the missing path — for a missing directory, a missing
`<dir>/config.yaml`, an unknown key, a non-mapping file or a non-string value. A refusal leaves
`usable_path()` `None`. It exists as a leaf deliberately: it is the one resolution every other
piece reads, so it must be importable from anywhere without dragging in the config, runner or
workflow layers.

On top of it, `aidw/target_config.py` gained two primitives and one deliberate re-routing.
`resolve_config_path(target_root)` returns the config path plus its provenance and is the only
place `<aidw_dir>/config.yaml` is ever composed, which is what stops the other consumers from
drifting to a different file. `load_and_resolve(target_root, *, toolkit_version=None,
overrides=None)` is the single load-and-resolve entry point: it applies the config-`ERROR` check
and then `resolve_config`, returning `(None, issues)` with exit-2 issues on every refusal rather
than raising anything new. `resolve_workflow_config` survives unchanged in name, signature and
refusal contract as the workflows' seam and delegates to it — which is why the shared preflight's
`RUNG_CONFIG` and `aidw/workflows/preflight.py` needed no edit. `check_compatibility` still runs
only when a toolkit version is passed, so `resolve_workflow_config` passes it while `aidw tasks`
and `aidw config show` still do not. Every former `root / "aidw" / "config.yaml"` in this module,
in `prompts.py:resolved_gate_block`, in `cli.py` and in `doctor.py`'s `_check_*` sites now reads
through `resolve_config_path`, each keeping its own error contract: the gate block keeps its
documented never-fail-on-config degrade, doctor keeps its unioned checks.

Relocating the rest of the convention was done additively, which is what keeps the change from
rippling outward. `runner.resolve_prompt`'s shadow level 2 resolves against `<aidw_dir>/prompts/`
through a new keyword-only `aidw_dir=None`, and the function stays a pure path-existence leaf
that never reads the pointer itself. `agents.prompt_template_dirs`, `inventory.py`'s override
tree, and `cli.py`'s `prompts list` / `prompts check` take the same keyword-only directory, so
`tests/test_runner.py`'s positional calls and `tests/test_cli.py`'s four-argument `exec` spy stay
untouched.

The conventions channel is the one place with no caller-supplied directory, so it follows the
pointer itself: `prompts.read_conventions_sources` resolves its second source against
`resolve_aidw_dir(repo_root).usable_path()` at read time and labels the source by its real
relative path, while `CONVENTIONS_SOURCES` keeps its literal two-source pair. That preserves
D16's single channel — no second read location and no new `paths.*` key — and lets the injection,
the evidence bundle and `resolved_gate_block` all read the relocated file. A bad pointer degrades
to "no conventions" without ever reading `<target>/aidw/conventions.md`, and an absent
`<dir>/conventions.md` remains the normal "no conventions yet" state, unlike the
`agent-configs/` default.

The `paths.agent_configs_dir` default needed the most care, because a default that is not a
*resolved leaf* is invisible to both `validate_paths` and `agent_configs_override`, which skip an
unset leaf. `resolve_config` therefore gained an additive keyword-only parameter carrying a
default value for that path, and `load_and_resolve` passes `<aidw_dir>/agent-configs/` when a
pointer is present. The existing merge labels it `source == "default"`, a declared
`paths.agent_configs_dir` still wins because `config` beats `default`, and with no pointer the
parameter is `None` so the leaf stays unset and the no-pointer resolution stays byte-identical.
The intended consequence is that a missing `<dir>/agent-configs/` fails exactly like a
declared-but-missing directory, while creating an empty one behaves as the toolkit defaults.

`aidw doctor` now renders the config path's provenance on both target-side lines — `target
config` and `compat status` — using exactly the tokens `pointer`, `default` and `absent`, with
`absent` replacing the old `none (defaults)` sentinel and the pins that quoted it deliberately
re-baselined. Both lines share one rendering so they cannot disagree about which file a verdict
was made against, and a bad pointer is a FAIL naming the pointer file and the missing path on
both, never rendered as `absent`. `aidw config show` was intentionally left with its own
`config file:` wording — still truthful under a pointer — and only its *read* was re-routed.

Finally, `docs/target-repo-config.md` documents the pointer: its type and default, the refusal
wording, the no-fallback rule, which members relocate, that `conventions.md` follows `aidw_dir`,
and the doctor provenance tokens, with `tests/test_target_repo_config_doc.py` pinning that
wording and pinning that `aidw_dir` is not a `config.yaml` key. `design.md` §17 gained the `Z37`
row recording the implementation and each choice the task left open.

## 4. What it deliberately did not do

This task ships the mechanism, not a chain engine. `schema_version: 2` and the `chains:` gate
(C2.2) were left out, `SUPPORTED_SCHEMA_VERSION` is not bumped and no `chains:` handling was
added, because C2.2 owns that change and this one must not preempt it. For the same reason there
is no chain registry validator (C3.x), no engine, gate/script steps or `--resume`/`--from`
(C4–C6), and no deletion of `aidw/workflows/run.py` or `chains.example.yaml` (C7.1) — the three
hardcoded chains remain in place.

The dogfooding step was left out too: C7.2 creates this repository's own `aidw.config.yaml` and
the `docs/aidw/config.yaml` it would point at. C2.1 ships the pointer, not a pointer for this repo.

Two narrower omissions are deliberate rather than oversights. The no-pointer case does **not**
start defaulting `paths.agent_configs_dir` to `<target>/aidw/agent-configs/`, even though the
chain-contract §2.1 table shows that cell: N1's "unset, not defaulted" contract is what makes a
repo with no such folder never fail the read-path check, and only the pointer case changes the
default. And `aidw/config.py` is untouched — the roadmap's Deliverable note attributed
`agent_configs_override` to it, but the function lives in `target_config.py`, and `load_all`
already consumes the resolved `override_dir` and refuses a missing one.

Delivery itself was also left alone: no commit, push or pull request was made, since the `/pr`
stage owns that.

## 5. Verification

Every gate was run through `aidw gate run` against tree `389dd1f8666c`, with the same scope for
`docs/implementation-results`, `docs/architecture`, `docs/tasks` and `docs/task-prompts`. The
recorded outcome is green. The full suite is recorded as `2797 passed in 51.28s`; the build
results note that it was **cited from the `suite` gate, not re-run** — the gate reported `reused`
for this same tree and scope, recorded at stage `update-traceability`. The task-scoped run of the
six test files (`tests/test_paths.py`, `tests/test_target_config.py`, `tests/test_doctor.py`,
`tests/test_prompt_resolution.py`, `tests/test_conventions_injection.py`,
`tests/test_target_repo_config_doc.py`) passed with `575 passed in 8.43s` under the `smoke` gate,
run once here because the task prompt names it as its own gate.

The other gates passed too. `uv sync --frozen` passed (`Checked 19 packages`), `uv run aidw doctor`
passed with `25 checks: 0 failed, 2 warning(s)`, `uv run aidw agents validate --strict` passed
with `11 agent config(s): 0 error(s), 0 warning(s)`, `uv run aidw prompts check` passed with
`0 error(s), 0 warning(s)`, and `git diff --check` produced no output. The two doctor warnings are
the pre-existing dirty-working-tree `git` warning and the absent optional `.mcp.json`; neither is
a failure and neither is introduced by this task. No lint and no build gate is recorded, because
this repository's `AGENTS.md` gate list configures neither, so those template rows are absent
rather than invented. No row in the build results is marked `unverified`.

Every task-specific row is recorded as passing and covered by those runs: the fail-closed pointer
resolution naming both paths with no fallback (including the conventions-channel bad-pointer
case), the whole convention relocating (config, prompts, `conventions.md`, `agent-configs/`
default), the byte-identical no-pointer resolution, doctor's `pointer`/`default`/`absent`
rendering and FAIL-on-bad-pointer behaviour, and the porcelain check, whose observed change set
is the eight `aidw/*.py` deliverables plus `design.md`, `docs/target-repo-config.md`, the six test
files, `docs/task-prompts/07-C2.1-prompt.md` and `docs/tasks/07 - Configurable chains.md`.

The build results record one piece of history that matters for reading these numbers. This is a
**re-record after a fix**. An earlier recording of this stage observed `1 failed, 2795 passed`
from `tests/test_conventions_injection.py::test_a_bad_pointer_does_not_fallback_to_the_default_conventions_file`,
where the conventions channel still fell back to `<target>/aidw/conventions.md` under a malformed
pointer. The channel now resolves through `resolve_aidw_dir(...).usable_path()`, and that same
test passes in this run (`575 passed`). The build results state the failure is gone, not waived.
