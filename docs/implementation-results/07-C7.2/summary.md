# Summary — C7.2: Dogfood: this repository runs its own chains from config

## The problem it was solving

`aidt` ships three reference chain compositions in `chains.example.yaml`, but this repository
never ran any of them. Its `aidw run --list` printed `no chains configured` — a state the
operator guide documented as lasting "until C7.2" — so the config-first chain behaviour the epic
built was reference material here rather than behaviour. The chains were unexercised in the one
repository guaranteed to be present.

The obvious fix — put a `config.yaml` inside `aidw/` — is exactly what this repository cannot do,
because `aidw/` here is the Python package (design §3.2). A config at `aidw/config.yaml` would
ship inside the wheel. The pointer (`aidw_dir`) exists to relocate the whole convention, but
using it here turns two previously unexercised rules into hard requirements. The pointer makes
`paths.agent_configs_dir` a *set* read-path whose default is `<aidw_dir>/agent-configs/`, and a
missing read-path fails `validate_paths` and `aidw doctor` — which CI runs. And the pointer
relocates `conventions.md` too, so leaving the file at `aidw/conventions.md` would have turned it
into a decoy `read_conventions_sources` never reads, silently degrading the five-prompt
conventions injection to root `AGENTS.md` alone. Neither consequence was in the roadmap entry's
deliverables; both are what this task had to settle.

## The core idea

Make this repository its own first target by adopting the pointer in full, rather than
half-adopting it. A root `aidw.config.yaml` declaring exactly `aidw_dir: docs/aidw` and nothing
else, with the relocated target config under `docs/aidw/`. That single decision — the pointer's
whole-convention rule, one key, no fallback — is what forces everything else to follow: the config
lands outside the wheel because `docs/` is dev-time payload; the `agent-configs/` placeholder
becomes a tracked deliverable rather than a convenience; the conventions file must move rather than
be copied; and `paths.specs_dir` must stay undeclared so `Design N` keeps resolving against the
root `design.md`. The alternative remedies for the two pointer consequences (declaring
`paths.agent_configs_dir` explicitly, or accepting the conventions loss) were rejected in favour
of supplying both members at their relocated locations, which is what the specs already say the
pointer does.

## What was built, piece by piece

The pointer itself is the smallest artefact and the load-bearing one: `aidw.config.yaml` at the
repository root carrying one key, `aidw_dir: docs/aidw`. It exists so that `aidw/` stays pure
package content and `docs/aidw/config.yaml` cannot reach the wheel.

The relocated config, `docs/aidw/config.yaml`, is this repository's actual chain behaviour: it
declares `schema_version: 2` — mandatory for a `chains:` block — and the three compositions
`chains.example.yaml` ships (`task-to-pr`, `review-and-fix`, `prompt-to-fix`), with the same step
ids, types, workflows, args, `requires`/`on_unmet` and gate policy. It deliberately carries **no**
`paths:` block at all. The absence is the point in two directions: no override means this
repository keeps the toolkit defaults, and an undeclared `paths.specs_dir` is precisely what keeps
`Design N` citation resolution against the root `design.md`. The config is a copy of the example
in composition only — the example's "nothing reads this" commentary was not reproduced, because
here it would be false.

`docs/aidw/agent-configs/.gitkeep` exists because the pointer makes that directory a default set
read-path that must exist. Git does not track empty directories, so the placeholder is the
deliverable; without it `validate_paths` and `aidw doctor` fail and CI's doctor gate reddens. The
directory is intentionally empty, meaning toolkit defaults, and the task explicitly avoided
declaring `paths.agent_configs_dir` or pointing it at the shipped `agent-configs/`.

The conventions file moved: `aidw/conventions.md` → `docs/aidw/conventions.md`, via `git mv` so
the old path is genuinely gone, with its header sentence rewritten to name its relocated path, the
`aidw_dir: docs/aidw` pointer, and the D16 order after root `AGENTS.md`. This is the piece that
keeps the five-prompt conventions channel alive — the traceability-artefact table and roadmap
rule reach `I3` only through this file, and a leftover file at the old path would have been read
by nothing.

The operator guide follows the behaviour: the "no `aidw/config.yaml` of its own until C7.2 / prints
`no chains configured`" sentence is deleted, and the tutorial now shows the three chains
`aidw run --list` prints here. The edit respects the guide's existing pins (plain `aidw` outside
`## Development`, the dual-role note's literal `aidw/config.yaml`).

`design.md` records the change rather than describing it twice: §3's tree names the new tracked
files and the `docs/aidw/` members, and §17 gains the implementation row Z74. §12.1 already stated
the pointer layout and was verified, not re-edited.

Three test files carry the proof. In `tests/test_target_config.py`, three dogfood cases assert
pointer provenance with `paths.agent_configs_dir` resolving to `docs/aidw/agent-configs` at
`source: default` and zero loader issues; that the config equals `schema_version: 2` plus the
example's `chains:` and no other key; and that the relocated conventions file exists with no decoy
at `aidw/conventions.md`. In `tests/test_doctor.py`, one case asserts `_check_target_config(repo_root)`
is OK, naming `docs/aidw/config.yaml (pointer)` and `schema version 2 (config)`, with no read-path
FAIL — the assertion that proves the placeholder satisfies the set read-path. In
`tests/test_packaging.py`, one case asserts the four tracked paths ride the sdist while neither
config file reaches the wheel, with `FORCE_INCLUDED` deliberately unchanged. The chains are
compared to the example by parsed document rather than by bytes, so a prose edit to either file is
not a false red — the reference's inline comments are commentary, its composition is the contract.

The task prompt file `docs/task-prompts/07-C7.2-prompt.md` also appears in the change set, having
been committed before implementation; it is the prompt, not the implementation.

## What it deliberately did not do

Phase 08 (merge readiness) is untouched: it is a separate phase, and C7.2 is the last entry of
epic C7 — there is no C7.3.

`chains.example.yaml` stays byte-identical. It is reference config (Z68), so the repository's own
config copies its composition and never edits it.

No new chain beyond the three, and no engine, CLI or loader change: `aidw/` code is untouched, so
this task proves the existing machinery against a real pointer repo rather than extending it.

`docs/chain-contract.md` §2.1/§3/§5 and `docs/target-repo-config.md` are unedited. The contract is
settled by C2.1/C8.1; if the contract's §2.1 wording undersells what the pointer moves, fixing
that is not this task's job.

No roadmap entry edit. `docs/tasks/` is `I7`'s byte-exclusive file (W1.1/Z13); the C7.2 checkbox
flip belongs to the `/update-roadmap` stage, not here.

No commit, push or pull request from this stage — `/pr` owns delivery, and the build results record
the pull request as not yet opened.

## Verification

All recorded gates are green. The build results record them through `aidw gate run` against tree
`06ac09baf209…` with the scope `--ignore docs/implementation-results --ignore docs/architecture
--ignore docs/tasks --ignore docs/task-prompts`. `uv sync --frozen` passed with exit 0. `uv build
--out-dir <tmp>` passed, producing sdist `aidt-1.7.0.tar.gz` and wheel
`aidt-1.7.0-py3-none-any.whl`. `uv run --frozen pytest` passed: `3309 passed in 63.73s (0:01:03)`.
`uv run --frozen aidw doctor` passed with `26 checks: 0 failed, 2 warning(s)` and exit 0. `uv run
--frozen aidw agents validate --strict` passed with `12 agent config(s): 0 error(s), 0
warning(s)`, `uv run --frozen aidw prompts check` passed with `resolved repo prompts: 0 error(s),
0 warning(s)`, and `git diff --check` passed with no output.

The suite count is truthful but worth reading closely: it was not re-executed. The build results
record that requesting gate `suite` for the same tree and the same `--ignore` scope returned
`reused: gate 'suite' passed for tree 06ac09baf209 at 2026-12-05T19:55:45Z by stage
'update-traceability'`, and it is cited with that origin rather than bought again. The four new
and modified test cases are recorded as included in that run and not separately invoked — no
subset was re-run to obtain a count.

Two deviations are recorded and are not failures. First, this repository's gate list has no build
command (`AGENTS.md` names sync, pytest, doctor, `agents validate --strict` and `prompts check`), so
the template's Build row is filled with `uv build --out-dir <tmp>`, which exercises the packaging
assertion against a real sdist and wheel rather than a nominal step. Second, the two doctor warnings
are pre-existing and unrelated to this task: `[ warn ] git — branch 07-C7.2, dirty working tree`,
which is expected because the branch is uncommitted at record time, and `[ warn ] mcp config —
missing …/.mcp.json`, present before this task and already recorded by C7.2's preflight as a
pre-existing warning.

The task-specific gates are recorded as passing: the pointer declares one key with no fallback; the
relocated config is `schema_version: 2` plus the example's `chains:` with no `paths:` block, asserted
by `test_this_repos_chains_are_the_example_chains_and_no_other_key`; `docs/aidw/agent-configs/` is
present and tracked; `ls aidw/conventions.md` reports "No such file or directory" while
`docs/aidw/conventions.md` exists, asserted by
`test_this_repos_conventions_file_is_the_relocated_one_with_no_decoy`; `aidw run --list` prints
`task-to-pr`, `review-and-fix` and `prompt-to-fix` with their declared inputs at exit 0; `aidw
doctor` exits 0 with `[ ok ] chains — 3 chain(s) valid; no protected gate is approved` and
`[ ok ] target config — …/docs/aidw/config.yaml (pointer) — schema version 2 (config)` and no
read-path FAIL; `grep -n 'until C7.2' README.md` returns nothing (exit 1); and `design.md` §3 names
the new files with the Z74 row present at `design.md:2440`.

No row in the build results is `unverified` and no gate failed, so nothing here is carried forward
as outstanding verification. The one open state is delivery itself: the build results record the
pull request as not yet opened.
