# Preflight — 07-C7.2

- Verdict: NEEDS A DECISION FIRST
- Phase: 07
- Task: C7.2
- Date: 2026-12-05T19:10:00Z
- Branch: 07-C7.2-preflight
- Base commit: b960599
- Focus: —
- Supersedes: —
- Decision: Q1 → A (`docs/aidw/agent-configs/` placeholder) and Q2 → A (`conventions.md` moves to `docs/aidw/conventions.md`) — owner accepted both recommendations; the amendment texts and the entry correction are applied on this branch, which clears the verdict to READY WITH NOTES

## 1. Verdict

**NEEDS A DECISION FIRST.** The entry is legible to AIDW and every named prerequisite is
ticked, but its Done-when cannot be satisfied by the two files it names: the `aidw_dir`
pointer makes `paths.agent_configs_dir` resolve to `docs/aidw/agent-configs/` as a *set
read-path*, which must exist, so `aidw doctor` — and therefore CI and "five gates green" —
FAILs on the tree the entry describes (`docs/target-repo-config.md:69,88`,
`aidw/target_config.py:2006-2012`, `aidw/doctor.py:402-447`,
`tests/test_doctor.py:2407-2426`). The same pointer relocates this repo's conventions file,
so leaving it at `aidw/conventions.md` silently disables the five-prompt conventions
channel that W1.1/Z13 added for `I3`/`I7` (`aidw/prompts.py:266-320`,
`tests/test_conventions_injection.py:1424-1466`). Both halves are pointer rules the specs
already state; what the specs do **not** fix is how this repo supplies them, and the entry's
`Deliverable:` names neither. Two owner choices are put in §10; the rest of the findings are
mechanical.

## 2. Findings

| # | Class | Finding | Evidence |
|---|---|---|---|
| F1 | Premise false / Owner decision | The pointer sets `paths.agent_configs_dir` (source `default`) to `<aidw_dir>/agent-configs/`, and that directory is a **read-path that must exist**. `aidw.config.yaml` + `docs/aidw/config.yaml` alone therefore FAIL `aidw doctor`'s `target config` line, refuse `aidw prompt` at its `validate_paths` rung (exit 2) and refuse implement/review/fix/approve through `load_all`. CI runs `uv run --frozen aidw doctor`, so "Five gates green" is unachievable as written. Two legal remedies exist (create the relocated dir vs declare `paths.agent_configs_dir`) — Q1. | `docs/target-repo-config.md:69` ("`<aidw_dir>/agent-configs/` the default for `paths.agent_configs_dir`"); `docs/target-repo-config.md:88` ("that directory must exist, exactly as a declared one must"); `design.md:2380` (Z35), `design.md:2382` (Z37 (c)); `aidw/target_config.py:2006-2012` (`READ_PATHS`), `:2073-2101` (`validate_paths`); `aidw/doctor.py:419-447`; `tests/test_doctor.py:2407-2426` (FAIL, `source: default`, `run_doctor(...) == 1`); `aidw/workflows/prompt.py:3319`; `.github/workflows/ci.yml` (Doctor step) |
| F2 | Owner decision (silent regression) | The pointer relocates **all four** convention members, `conventions.md` included. Left where it is, this repo's `aidw/conventions.md` becomes a decoy: `read_conventions_sources` reads `<aidw_dir>/conventions.md` and nothing else, so the five-prompt injection degrades to root `AGENTS.md` only. Lost: the traceability-artefact table and the roadmap byte-exclusive rule — exactly the channel W1.1/Z13 added so `I3` can protect `I7`. The entry's Done-when and `Deliverable:` never mention it. Decision: move the file, or accept the loss — Q2. | `aidw/prompts.py:266-320` (`read_conventions_sources`, `candidate = aidw_dir / Path(relative).name`), `:114-130` (`CONVENTIONS_PROMPTS`); `aidw/runner.py:826`; `tests/test_conventions_injection.py:1424-1466` ("A decoy at the pre-pointer location must not be read"); `docs/target-repo-config.md:69,90-96`; `design.md:2382` (Z37 (d)); `aidw/conventions.md:3-5` ("AIDT reads this file from the **target repo root**") |
| F3 | Stale task text (a doc the task invalidates) | `README.md:463-465` states "This repository has no `aidw/config.yaml` of its own until C7.2, so `aidw run --list` here prints `no chains configured`". After C7.2 that is false and `--list` prints three chains. The entry's `Deliverable:`/`Tests:` omit `README.md`, and a correction must keep `tests/test_readme_doc.py` green: plain `aidw` outside `## Development` (`_command_position_violations`) and `_DUAL_ROLE_PHRASES`' literal "`aidw/config.yaml`". | `README.md:463-465`; `design.md:2419` (Z72 records the sentence); `tests/test_readme_doc.py:78` |
| F4 | Citation exists but is silent (stale spec) | `Design 12.1` is cited for the layout, but §12.1's body never mentions the pointer: its tree is `<target>/aidw/{config.yaml,conventions.md,prompts/}` and says `config.yaml` is "required if the folder exists" — the exact layout the pointer exists to avoid in this repo. The rule is in §17 Z35/Z37 and `docs/target-repo-config.md:55-113`, not in the cited section. An implementer reading only §12.1 would put the config inside the package. Proposed amendment in §6. | `design.md:1914-1924`; `design.md:2380,2382`; `docs/target-repo-config.md:55-69` |
| F5 | Doc drift upstream (optional) | `docs/chain-contract.md` §2.1 says the pointer moves "config, prompt overrides and the agent-config override directory" — it omits `conventions.md`, which Z37 (d) and `docs/target-repo-config.md:69` say moves. C7.2 can build without fixing this, but the omission is why the entry misses F2. | `docs/chain-contract.md:53-66`; `docs/target-repo-config.md:69`; `design.md:2382` |
| F6 | Missing `Gate impact:` line (H10) | The entry has no `Gate impact:` line although it adds tracked files that design §3's tree must name, re-baselines a drift-checked suite (`tests/test_packaging.py`) and makes this repo the first real pointer repo. Every sibling entry (C7.1a/b/c) carries one. | `docs/tasks/07 - Configurable chains.md:251-255`; `AGENTS.md:21`; `design.md:126-166` (§3 tree names `chains.example.yaml` but not a pointer file) |
| F7 | Roadmap/spec drift | The Done-when has no "§17 gains the implementation row", unlike C7.1a/b/c, and `aidw/conventions.md` requires one appended row per resolved decision. Next free id is `Z73` (`Z72` is the highest present); a future number must not be hardcoded in the entry. | `docs/tasks/07 - Configurable chains.md:234,240,246,251-255`; `aidw/conventions.md` "Traceability artefacts" row 1; `design.md:2419` |
| F8 | Ambiguous premise | "any toolkit-repo overrides" is the only place the entry could absorb F1/F2, but it names neither and does not say what an override would be for. The one forced member is the `agent-configs` read-path; naming it removes the guesswork. Also worth stating: `paths.specs_dir` must stay **undeclared** here, or `Design N` citation resolution moves off the root `design.md`. | `docs/tasks/07 - Configurable chains.md:252`; `aidw doctor` output line "specs dir  `paths.specs_dir` unset; `Design N` resolves against the root design.md" |

## 3. Premises verified (recorded so the next run does not redo them)

| # | Premise (entry / Notes) | Held? | Evidence |
|---|---|---|---|
| P1 | The entry is `[ ]` and is the only `C7.2` in phase 07 | yes | `uv run aidw tasks --phase 07` → `[ ] 07 C7 C7.2 Dogfood: this repository runs its own chains from config`; `uv run aidw tasks --show "07 C7 C7.2"` → `File: 07 - Configurable chains.md:251` |
| P2 | Parser is not collapsed; phase file is format-clean | yes | `202 tasks, none collapsed`; `uv run aidw tasks --validate` → no output |
| P3 | Every earlier entry in the phase file is ticked | yes | `--dry-run` line "no incomplete predecessors"; `aidw tasks --phase 07` shows `[x]` C1.1 … C7.1c, C8.1, C8.2 |
| P4 | Depends on C2.1 and C7.1a — both ticked; C7.1b ticked | yes | `aidw tasks --phase 07`: C2.1, C7.1a, C7.1b all `[x]` |
| P5 | The legacy path this task replaces is gone | yes | `ls aidw/workflows/run.py tests/test_run_workflow.py` → "No such file or directory" (both) |
| P6 | A root pointer file exists with key `aidw_dir`, absolute-path-wins, no fallback | yes | `aidw/paths.py:229` (`AIDW_POINTER_FILENAME`), `:234` (`AIDW_DIR_KEY`), `:302-388` (`resolve_aidw_dir`) |
| P7 | `docs/aidw` is the documented pointer example | yes | `docs/target-repo-config.md:61-64` (`aidw_dir: docs/aidw`); `README`-independent |
| P8 | `chains:` requires `schema_version: 2`, one ERROR per gated key | yes | `aidw/target_config.py:156-157` (`SCHEMA_VERSION_GATED_KEYS`); `docs/chain-contract.md:68-79` (§2.2) |
| P9 | The example declares exactly the three chains, with inputs and gate policy | yes | `chains.example.yaml` (`task-to-pr`, `review-and-fix`, `prompt-to-fix`); `tests/test_chains_example.py` loads it through `load_chains` |
| P10 | `aidw run --list` reads the pointer config and never falls back; empty state today | yes — ran it | `uv run aidw run --list` → `no chains configured`, exit 0; `aidw/cli.py:1172-1176`; `tests/test_cli.py::test_run_list_reads_the_pointer_config_and_never_falls_back` |
| P11 | `aidw doctor` prints the resolved path with `pointer` provenance | yes (mechanism) | `aidw/doctor.py:402-411`; `tests/test_doctor.py:2189-2203` (`"(pointer)"`); current repo: `target config  absent`, exit 0, `26 checks: 0 failed, 1 warning(s)` (the warning is the pre-existing missing `.mcp.json`) |
| P12 | `docs/` is not wheel payload, so `docs/aidw/config.yaml` cannot ship | yes | `pyproject.toml:37-45`; `tests/test_packaging.py:88` (`DEV_TIME_PAYLOAD_PREFIXES` includes `docs/`), `:412` (`test_wheel_carries_no_dev_time_payload`) |
| P13 | `aidw.config.yaml` at the repo root does not ship: wheel content is `packages = ["aidw"]` plus the force-include table | yes (by inspection; not built) | `pyproject.toml:28` (`packages = ["aidw"]`), `:44-48`; `tests/test_packaging.py:310-320` (force-include equality — adding the pointer file there would fail, which is the pin) |
| P14 | The Notes' reason for the pointer is true: `<repo>/aidw/config.yaml` would sit inside the package and ship | yes | `pyproject.toml:28`; a file under `aidw/` is package content |
| P15 | CI's gate list is unchanged by this task (three commands: sync, pytest, doctor) | yes | `.github/workflows/ci.yml` (Sync dependencies / Run tests / Doctor) |
| P16 | "Five gates" is the exact set `AGENTS.md` names | yes | `AGENTS.md:21` "Gates — run exactly these, and only these" (sync, pytest, doctor, agents validate --strict, prompts check) |
| P17 | Today this repo's conventions source is `aidw/conventions.md` | yes — ran it | `uv run python -c "from aidw.prompts import read_conventions_sources; ..."` → `aidw_dir: …/aidw pointer: None`; `sources: ['AGENTS.md', 'aidw/conventions.md']` |
| P18 | A real `aidw prompt` in this repo has a `validate_paths` rung that would refuse | yes | `aidw/workflows/prompt.py:3302,3319` |
| P19 | No derived task prompt exists to reuse, and no `07-C7.2` implementation-results folder exists | yes | `ls docs/task-prompts/07-C7.2-prompt.md docs/implementation-results/07-C7.2` → both absent (before this report) |
| P20 | The wheel's payload predicate and dev-time exclusion are the two places a new tracked file shows up | yes | `tests/test_packaging.py:74-90` (`ASSET_PREFIXES`, `_is_bundled`), `:583` (seeded property) |
| P21 | A real-root doctor test tolerates FAIL, so the suite (not CI's doctor step) would not catch F1 | yes | `tests/test_cli.py:1181-1187` (`exit_code in (0, 1)`); `tests/test_doctor.py` autouse `_stub_external_clis` stubs `pi`/`gh` |

## 4. What AIDW's own preflight said

`uv run aidw prompt 07 C7 C7.2 --dry-run --no-fetch` (exit 0):

```text
[dry-run] a real run requires the base branch `main` (currently `07-C7.2-preflight`).
[dry-run] no incomplete predecessors in `07 - Configurable chains.md`.
[dry-run] no cited-spec-section problems for `C7.2`.
[dry-run] a real run will fetch and verify the base branch against `origin/main`.
stage:  preflight [succeeded] (planned) model=deepseek/deepseek-v4-pro
[dry-run] the preflight writes no report; a real run refuses exit 2 when its verdict is `NEEDS A DECISION FIRST`.
branch-setup (planned): worktree add -b 07-C7.2 /Users/phil/software-projects/aidt-workspace/07-C7.2 main
task:   Dogfood: this repository runs its own chains from config
stage:  task-prompt [succeeded] model=deepseek/deepseek-v4-pro
stage:  task-review-1 [succeeded] (planned) model=openrouter/meta/muse-spark-1.3-contributor
dry-run complete; Pi not invoked
```

AIDW's half is clean: no exit-4 predecessor/base refusal in content terms, no exit-3
cited-spec problem, no exit-2 config/agent/stage refusal. Note the first line is exit 4
territory for a real run and the fourth is only about `origin/main` freshness, which is not a
questioned premise here.

**Environment.** Branch `07-C7.2-preflight`, `git status --short` empty, HEAD `b960599`
(same commit as `main`). `git worktree list` has no `07-C7.2` worktree and
`git branch --list 07-C7.2` shows no such branch, so the planned run would indeed create one
from `main`; but the control tree is **not** the base branch, so a real `aidw prompt` run
would refuse exit 4 on line 1 as it stands. Nineteen other `*-preflight` / task worktrees
exist in the workspace and none of them affects this run's starting point.

## 5. Proposed entry replacement — PROPOSAL, not applied

Only the lines that must change. `Q1`/`Q2` mark the two decision-dependent fragments; the
rest is mechanical. The roadmap is `I7`'s file (`Z13`), so this must be applied either by
`aidw run`'s update-roadmap stage or by the owner's own edit — never by a preflight.

`- [ ] **C7.2. Dogfood: this repository runs its own chains from config** (Design 3.2, Design 12.1, Design 17, docs/target-repo-config.md §The `aidw.config.yaml` pointer)`

```text
  - Done when: this repository has `aidw.config.yaml` at its root declaring `aidw_dir: docs/aidw`
    and `docs/aidw/config.yaml` with `schema_version: 2` carrying this repo's `chains:` (the three
    from the example) [Q1: plus either `docs/aidw/agent-configs/` (a tracked placeholder, so the
    pointer-default `paths.agent_configs_dir` read-path exists) or a declared
    `paths.agent_configs_dir`]; `docs/aidw/conventions.md` is this repo's conventions file [Q2: it
    moves here, or the entry records that the channel degrades to root `AGENTS.md`]; `aidw run
    --list` in this repo lists the three chains with their declared inputs; `aidw doctor` exits 0
    with no FAIL and its `target config` line reads `<repo>/docs/aidw/config.yaml (pointer),
    schema version 2 (config)` (it does not FAIL on a missing pointer-default `agent-configs/`,
    and the `chains` line is OK, not WARN); neither tracked config file appears in the built wheel
    (asserted by the packaging test); `README.md`'s `aidw run` tutorial no longer says this repo
    has no config until C7.2 and shows the three chains `--list` prints here; `design.md` §3's tree
    names the new tracked files and §17 gains the implementation row; and CI's gate list still runs
    unchanged. Five gates green.
  - Deliverable: `aidw.config.yaml` (new, repo root), `docs/aidw/config.yaml` (new),
    [Q1] `docs/aidw/agent-configs/` (placeholder) or the `paths:` declaration,
    [Q2] `docs/aidw/conventions.md` (moved from `aidw/conventions.md`), `README.md`
    (the stale sentence), `tests/test_packaging.py` (both config files are not wheel content),
    `design.md` §§3, 12.1, 17.
  - Tests: `tests/test_packaging.py`, `tests/test_target_config.py` (this repo's own config loads
    and resolves `agent_configs_dir` with `source: default`), `tests/test_doctor.py` (the repo's
    own `target config` line is OK and carries `(pointer)`; `_check_target_config`, not
    `collect_checks`, so no external CLI is involved).
  - Notes: The reason the pointer exists — `<repo>/aidw/config.yaml` would sit inside the `aidw`
    package (`[tool.hatch.build.targets.wheel] packages = ["aidw"]`, `pyproject.toml:28`) and ship
    in the wheel. The pointer is the **whole convention** (Z35): `<aidw_dir>/config.yaml`,
    `<aidw_dir>/conventions.md`, `<aidw_dir>/prompts/` and `<aidw_dir>/agent-configs/` move
    together, and `<aidw_dir>/agent-configs/` becomes `paths.agent_configs_dir`'s *default* — a
    set read-path `validate_paths` and `aidw doctor` both require to exist
    (`docs/target-repo-config.md:69,88`). This task is also the first real exercise of C2.1 in a
    repository with an unusual layout, so any discovery bug shows up here. Do **not** declare
    `paths.specs_dir`: unset is what keeps `Design N` resolving against the root `design.md`.
    Depends on C2.1 and C7.1a (the example whose three chains it copies); C7.1b removed the legacy
    path this task replaces. Gate impact (H10): no stage id, `when=` token, config key, schema
    node, prompt, agent id or CI gate moves and `uv.lock` is untouched; `tests/test_packaging.py`
    gains one assertion (both files absent from the wheel — `docs/` is already excluded by
    `DEV_TIME_PAYLOAD_PREFIXES`) and its force-include equality pin must stay unchanged, and
    `design.md` §3's tree plus a new §17 row move with it; `README.md` is wheel metadata only, so
    `tests/test_packaging.py`'s payload contract does not otherwise move.
```

## 6. Proposed amendment text — PROPOSAL, not applied

**`design.md` §12.1** (the cited section is silent on the pointer, F4). In the tree at
`design.md:1916-1924`, add the pointer above the `aidw/` line:

```text
<target>/
├── aidw.config.yaml         # optional: pointer relocating the whole convention (Z35)
├── aidw/                    # the default; or <aidw_dir>, when the pointer names one
│   ├── config.yaml          # required if the folder exists
│   ├── conventions.md       # optional: repo stack rules injected into prompts
│   └── prompts/             # optional: repo prompt overrides, by filename
```

and one paragraph after the `conventions.md`/traceability paragraph:

> `<target>/aidw` is the default location, never the only one: an optional
> `<target>/aidw.config.yaml` declaring the single key `aidw_dir: <dir>` relocates the whole
> convention — `<dir>/config.yaml`, `<dir>/conventions.md`, `<dir>/prompts/` and
> `<dir>/agent-configs/` — with no fallback to the default location when the pointer is
> malformed or names a missing path (`Z35`, `Z37`; the key's type, refusal wording and
> worked example are `docs/target-repo-config.md`'s). `<dir>/agent-configs/` is then
> `paths.agent_configs_dir`'s *default*, so it must exist exactly as a declared value must.
> This repository uses the pointer because its package **is** `aidw/` (§3.2).

**`design.md` §17** — append one row (never fold into, renumber or reuse; `Z73` is the next
free id today and must not be hardcoded in the roadmap):

```text
| Z73 | **This repository dogfoods its chains through the `aidw_dir` pointer, with the pointer's
  other two members supplied** (07-C7.2; design §§3, 12.1, 17; `docs/target-repo-config.md`
  §The `aidw.config.yaml` pointer; `aidw.config.yaml`, `docs/aidw/config.yaml`,
  `docs/aidw/agent-configs/`, `docs/aidw/conventions.md`, `README.md`, `tests/test_packaging.py`,
  `tests/test_target_config.py`, `tests/test_doctor.py`; `tests/test_packaging.py`,
  `tests/test_target_config.py`, `tests/test_doctor.py`). <the resolution, the two decisions
  §9 records, and the files they chose>. Evidence: <tests/test_doctor.py::…, …> |
```

**`docs/chain-contract.md` §2.1** (optional, F5): in the sentence at `:60-62`, read
"(config, `conventions.md`, prompt overrides and the agent-config override directory)" — the
pointer moves `conventions.md` too (Z37 (d), `docs/target-repo-config.md:69`). Not required for
C7.2 to build; it is the upstream omission that let the entry miss F2.

## 7. What the prompt must carry

- **The pointer is the whole convention.** Name all four members and the two the entry omits:
  `<aidw_dir>/conventions.md` and `<aidw_dir>/agent-configs/`. A task prompt that only creates
  `config.yaml` produces a repo whose doctor FAILs and whose conventions channel is a decoy.
- **`agent_configs_dir` is a read-path.** Its value under a pointer is `source: default` and it
  must exist; `validate_paths` (prompt/review/fix/approve) and `doctor`'s `target config` line
  both enforce it, and CI runs doctor. A non-`.yaml` placeholder (`.gitkeep`, as
  `fixtures/target-repo/.gitkeep` already does) keeps the directory tracked and the loader's
  "empty = toolkit defaults" case intact — `aidw/*` globs `*.yaml` only.
- **Do not declare `paths.specs_dir`.** Unset is what makes `Design N` resolve against the root
  `design.md`; declaring one would re-point every roadmap citation.
- **Do not add either file to the wheel.** `aidw.config.yaml` must stay out of
  `[tool.hatch.build.targets.wheel.force-include]` (`tests/test_packaging.py:310-320` pins the
  table to the four entries) and out of `ROOT_FILES`; `docs/` is already excluded.
- **README is in scope.** Its "until C7.2 / `no chains configured`" sentence (`README.md:463-465`)
  is made false by this task; keep plain `aidw` (not `uv run aidw`) outside `## Development` and
  keep the dual-role note's literal "`aidw/config.yaml`" (`tests/test_readme_doc.py`).
- **Append a §17 row** (next free id, never a hardcoded one) and update `design.md` §3's tree;
  neither is in today's Done-when.
- **Test the repo's own config, not the environment.** Use `_check_target_config` /
  `resolve_config_path` on the repo root; a `collect_checks`-shaped real-root test drags in
  `pi`/`gh` and needs the `fake_external_clis` autouse fixture.
- **Non-goals:** no new config key, no `allow_unattended_gates` (the example's only approval is
  `approve-followups`, which is not protected, so the `chains` line stays OK), no stage/`when=`
  token/prompt/agent change, no `uv.lock` change, no gate added or removed, and the chains stay
  the example's three — no per-input flags.
- **The chain vocabulary is the contract's** (`docs/chain-contract.md` §2.1/§3/§5.4): `step`,
  `chain`, `token`, `precondition`; do not introduce a synonym for "config discovery".

## 8. What I did not check

- No real workflow (`aidw prompt`/`implement`/`review`/`fix`/`approve`/`exec`) was run, and no
  Pi model was invoked; only `--dry-run`.
- I did not build the wheel or sdist: P13 is by inspection of `pyproject.toml` plus the
  existing force-include equality pin. A build now cannot answer "does `aidw.config.yaml`
  ship" without creating the file, which is out of scope.
- I did not run the full suite. I ran `tests/test_doctor.py -k c21` (11 passed) and `aidw
  doctor` / `aidw run --list` once each. I did not verify that no *other* test observes the
  repo's own target config; the candidates I inspected (`tests/test_cli.py::test_doctor_runs`,
  `tests/conftest.py`, the packaging BUILD_SCOPE) tolerate or ignore it, but that is a scan,
  not a run.
- No live GitHub read and no `gh` write; no state under `runs/`/`.aidw/` was created.
- Nothing was implemented, no prompt authored, no checkbox ticked, no build-results recorded,
  no roadmap or spec file edited.

## Questions put to the owner (§10) — answered in `## Decision` below

1. How does this repo satisfy the pointer's `paths.agent_configs_dir` read-path — create
   `docs/aidw/agent-configs/`, or declare `paths.agent_configs_dir`?
2. Does this repo's `aidw/conventions.md` move to `docs/aidw/conventions.md`, or is losing the
   five-prompt conventions injection accepted?

## Decision

- Date: 2026-12-05
- Owner: the repository owner (accepted both recommendations from this report, per the run's
  follow-up instruction to make the proposed and recommended changes)
- Chosen: **Q1 → A** — `docs/aidw/agent-configs/` exists as a tracked directory (a `.gitkeep`
  placeholder), so the pointer-default `paths.agent_configs_dir` set read-path is satisfied and
  the loader still sees the "empty directory = toolkit defaults" case. **Q2 → A** — this repo's
  conventions file moves to `docs/aidw/conventions.md`, keeping the five-prompt conventions
  injection's source.
- Rejected: **Q1 → B** (declare `paths.agent_configs_dir: agent-configs`) — it leaves one of the
  pointer's four members at the default location (the half-relocated shape Z35 argues against),
  points a declared leaf at the toolkit's own shipped asset directory, and makes the config a
  non-verbatim copy of `chains.example.yaml`, which the Done-when copies. **Q2 → B** (leave the
  file) — `aidw/conventions.md` would become a decoy `read_conventions_sources` never reads
  (`tests/test_conventions_injection.py:1424-1466`), silently dropping the traceability-artefact
  table and the roadmap byte-exclusive rule from the five conventions prompts, and making the
  file's own first sentence false.
- Texts applied in this branch: the §5 entry replacement with both Q-fragments resolved to A
  (`docs/tasks/07 - Configurable chains.md`, C7.2's five lines); the §6 amendment in `design.md`
  §12.1 (the pointer line in the tree plus one paragraph) and the appended `§17 Z73` row (the
  next free id at the time of writing — never a number the roadmap hardcodes); and
  `docs/chain-contract.md` §2.1's "whole convention" sentence now names `conventions.md`.
- Applied with one correction discovered while applying it: the §5 Done-when's literal
  "`README.md`'s `aidw run` tutorial" was rejected by the prompt workflow
  ("cited spec sections for `C7.2` have problems: README.md → could not locate the cited file
  uniquely"), because a basename token in `Done when:` must resolve uniquely and this tree has
  `.pytest_cache/README.md` and `prompts/scripts/review-followup/README.md` besides the root one.
  The applied text reads "the operator guide's `aidw run` tutorial", keeps `README.md` in
  `Deliverable:`, and records the trap in `Notes:`; the re-run reports "no cited-spec-section
  problems for `C7.2`". This is failure mode 8 of the preflight itself,
  caught by re-running AIDW's half after the edit rather than by inspection.
- Deliberately **not** applied here: `README.md`'s "until C7.2" sentence, the config files
  themselves, `docs/aidw/agent-configs/`, the conventions move, `design.md` §3's tree and the §17
  *implementation* row. Those are C7.2's own implementation, and the corrected entry now names
  every one of them. Editing the README sentence before the config exists would assert a state
  that is not yet true.
- Verdict: the report's **NEEDS A DECISION FIRST** describes the tree this pass judged and is
  kept; with both decisions recorded here and the amendment plus entry correction merged, the
  entry is **READY WITH NOTES**.
