# Integration Test Guide — C7.1a: Ship `chains.example.yaml` as runnable config

**Branch:** `07-C7.1a`
**Build results:** `docs/implementation-results/07-C7.1a/build-results.md` (the evidence this
guide is built from; read it before starting)
**Task prompt:** `docs/task-prompts/07-C7.1a-prompt.md`

---

## 1. What this guide covers

This is a **hand-run** procedure for a person verifying, in their own environment, the change
recorded in the build results: a new repo-root `chains.example.yaml` that ships as a complete
`schema_version: 2` target config declaring the three historical chains (`task-to-pr`,
`review-and-fix`, `prompt-to-fix`), the fourth force-include entry in `pyproject.toml` that puts
that file at the wheel root, the re-baselined payload invariants in `tests/test_packaging.py`, the
new contract suite `tests/test_chains_example.py`, and the two `design.md` edits (§3's tree and
opening sentence, §17's appended `Z68` row). The scenarios walk three surface kinds: the repo's
own tooling (the verification commands and the packaging build), the `aidw run` CLI surface (which
is the only way a human can see the example load, list and plan), and one external action (a real
chain run that spends model tokens and touches GitHub). There is no browser UI surface in this
change — no route, screen or page is touched by any changed file — so no browser section exists.

**Nothing in this document has been executed by the toolkit.** Every command below is an
instruction for you to run; the results the build results already recorded are cited, never
re-derived here. Every command is confirmable in the tree, the build results or the task prompt
except where a step says **unconfirmed** with its reason.

Two facts about `paths.*` you need before the first step: this repo resolves
`paths.implementation_results_dir` to the default `docs/implementation-results` and
`paths.task_prompts_dir` to the default `docs/task-prompts` (both from
`aidw/target_config.py`'s defaults; this repo declares no `aidw/config.yaml`). The targets that
matter for the scenarios are `paths.implementation_results_dir` (where the build results live) and
`paths.task_prompts_dir` (where the task prompt lives).

**Follow-up on this branch (design §17 Z69).** Running this guide found scenario B2 failing: the
example's three chain ids were shadowed by the legacy `aidw run` dispatch, so the file was
listable (`--list` reads the config directly) but not dispatchable (`aidw run task-to-pr --set …`
exited 2, and every configured-chain path for those names was unreachable). The fix is the rule
the scenarios below now assume — **a declared chain wins over the same-named legacy dispatch** —
and it adds `aidw/cli.py`, `docs/chain-contract.md` §11, one `design.md` §17 row and five test
cases to this branch's change set. A1's counts therefore record both the build's number and the
post-Z69 number; B2 carries the failure it found and the result that replaces it.

---

## 2. Scenarios

### A. Repository tooling

#### A1. The verification gate the build results record

**Prerequisites**

- A checkout of branch `07-C7.1a` with a clean `uv` environment: `uv` installed, no network
  restriction on the local lockfile install (the install itself is `--frozen`, so it resolves
  from `uv.lock` only).
- Nothing else: these commands need no model credentials, no GitHub token and no cloud account.
- Run them from the repository root (the toolkit root). The commands are `AGENTS.md`'s five
  gates, and pytest is the only verification this repo configures — the build results mark lint
  `n/a` for that reason, so do not expect a lint command to exist.

**Command(s) or steps**

```bash
uv sync --frozen
uv run --frozen pytest
uv run --frozen aidw doctor
uv run --frozen aidw agents validate --strict
uv run --frozen aidw prompts check
```

Then the task-scoped selection the build results recorded as the `smoke` gate, to see the three
files this change touches or must keep green, serially:

```bash
uv run --frozen pytest tests/test_chains_example.py tests/test_packaging.py tests/test_design_doc.py -n0
```

**Expected observable result**

- `uv sync --frozen`: exit 0, no resolution change, `uv.lock` unmodified afterwards.
- `uv run --frozen pytest`: the full suite passes — 3331 at the build (the new file
  contributes 11 cases and `tests/test_packaging.py` 24 tests), **3336** on a tree that also
  carries the Z69 follow-up (its five dispatch cases). The exact total is not the check; no
  `failed`/`error` line is.
- `uv run --frozen aidw doctor`: prints `26 checks: 0 failed, 2 warning(s)` and exits 0. The two
  warnings are expected on this branch and are not a failure: `git` (branch `07-C7.1a`, dirty
  working tree) and `mcp config` (missing `.mcp.json`).
- `uv run --frozen aidw agents validate --strict`: `12 agent config(s): 0 error(s), 0 warning(s)`,
  exit 0.
- `uv run --frozen aidw prompts check`: `resolved repo prompts: 0 error(s), 0 warning(s)`, exit 0.
- The scoped run: 103 passed at the build, **104** with Z69 (the example suite's twelfth case,
  `test_the_shipped_ids_are_dispatchable_by_name`), exit 0.

**How to tell pass from fail**

A pass is every command exiting 0 with the counts above. A failure is any non-zero exit, any
`failed`, `error` or `FAIL` line, or a passing suite that *skips* `tests/test_chains_example.py`
and `tests/test_packaging.py::test_wheel_ships_the_chains_example_at_the_wheel_root` — a skip is
not a pass. `aidw doctor` is a pass at exit 0 with exactly those two warnings; a third warning or
any `FAIL` is not.

**Cost, permission or destructive warning**

None. These run locally and read the tree. They must not modify `uv.lock` (a modified lockfile is
itself a failure of `uv sync --frozen`).

#### A2. The packaging payload: the example lands at the wheel root, `docs/` stays out

**Prerequisites**

- Scenario A1's `uv sync --frozen` already run (build backend `hatchling` comes from the locked
  dev group).
- A writable temporary output directory *outside* the repo, e.g. `mktemp -d`.
- A zip and tar reader on your machine. `unzip`/`tar` are generic tools, not repo commands; if
  `unzip` is absent, Python's standard library form `python -m zipfile -l <wheel>` lists the same
  members.

**Command(s) or steps**

```bash
OUT=$(mktemp -d)
uv build --out-dir "$OUT"
ls "$OUT"
unzip -l "$OUT"/*.whl | grep -n "chains.example.yaml"
unzip -l "$OUT"/*.whl | grep -c "^"          # member count sanity
unzip -l "$OUT"/*.whl | grep -n "^.*docs/"   # must print nothing
unzip -l "$OUT"/*.whl | grep -n "/chains.example.yaml"  # nested copy: must print nothing
tar -tzf "$OUT"/*.tar.gz | grep -n "chains.example.yaml"
```

Then the byte comparison of the wheel's member against your checkout, which is what the build
results and
`tests/test_packaging.py::test_wheel_ships_the_chains_example_at_the_wheel_root` assert:

```bash
python - "$OUT" <<'PY'
import sys, zipfile, pathlib
out = next(pathlib.Path(sys.argv[1]).glob("*.whl"))
with zipfile.ZipFile(out) as z:
    member = z.read("chains.example.yaml")
print(member == pathlib.Path("chains.example.yaml").read_bytes())
PY
```

**Expected observable result**

- `uv build` exits 0 and writes exactly one `aidt-<version>-py3-none-any.whl` and one
  `aidt-<version>.tar.gz` (the build results record `aidt-1.7.0` for both).
- The wheel contains `chains.example.yaml` as a **top-level member** (exactly that name, no
  directory prefix), and contains **no** `*/chains.example.yaml` nested copy.
- The wheel contains no `docs/` member at all.
- The sdist lists `chains.example.yaml` relative to its single top-level `aidt-<version>/`
  directory.
- The Python comparison prints `True`.
- The build results record 103 wheel members for this change; the exact count is not the check,
  the member names are.

**How to tell pass from fail**

A pass is exit 0 plus `chains.example.yaml` appearing **at the wheel root only**, zero `docs/`
members, presence in the sdist, and `True` from the byte comparison. A failure is any of: the
member missing, the member nested under a directory, a second copy under a directory, any `docs/`
member, a non-identical byte comparison, or a build that fails.

**Cost, permission or destructive warning**

None beyond disk space in the temp directory. Two things not to do: do not build into the repo
(the build-purity invariant, `tests/test_packaging.py::test_build_is_location_independent_and_writes_nothing_to_the_tree`,
asserts a build does not rewrite the tracked tree), and do not `pip install` the wheel over a
working environment — unpack it if you want to inspect the installed layout.

### B. Custom CLI (`aidw run`)

All three scenarios run against a **scratch target repository**, never this repo: the example is
reference config, and copying it into this repo's own `aidw/config.yaml` would make the toolkit
repo a target (that dogfood config is task C7.2's, not this one's).

#### B1. `aidw run --list` sees the three chains in declaration order

**Prerequisites**

- Scenario A1's environment (`uv sync --frozen` done).
- A scratch target directory, a git repository with at least one commit (branch derivation for
  the built-in tokens reads git; `--list` itself does not, but the same target is reused in B2
  and there it does):

```bash
SCRATCH=$(mktemp -d)/target
mkdir -p "$SCRATCH/aidw"
git init -q "$SCRATCH"
git -C "$SCRATCH" commit -q --allow-empty -m "scratch target"
cp chains.example.yaml "$SCRATCH/aidw/config.yaml"
```

- `$SCRATCH` must exist before the command runs: `--repo` is validated with `exists=True`, so a
  non-existent path is refused by Typer rather than by the chain layer.
- No model credentials, no GitHub token.

**Command(s) or steps**

```bash
uv run --frozen aidw --repo "$SCRATCH" run --list
uv run --frozen aidw --repo "$SCRATCH" run --list --json
```

Note the option order: `--repo` is a **global** option and must precede the `run` subcommand
(confirmed by `aidw/cli.py`'s callback and by `tests/test_chain_gate_policy.py`, which invokes
`["--repo", <target>, "run", <chain>]`).

**Expected observable result**

Text form (`aidw/cli.py::_print_chain_list` prints one line per chain, then one line per declared
input as `<name>  <type>  <required|optional>`):

```text
task-to-pr
  phase  string  required
  epic  string  required
  task  string  required
review-and-fix
  phase  string  required
  task  string  required
prompt-to-fix
  phase  string  required
  epic  string  required
  task  string  required
```

Exit 0. `--json` prints one object, `{"chains": [...]}`, with the same per-chain input entries in
the same order, each entry carrying `name`, `type`, `required` and no `default`; exit 0.

**How to tell pass from fail**

The discriminating checks, in order: (1) exit 0 for both forms; (2) the chain order is exactly
`task-to-pr`, `review-and-fix`, `prompt-to-fix` — declaration order, never alphabetical (note
`prompt-to-fix` last, not second); (3) `review-and-fix` lists **only** `phase` and `task`, with no
`epic` and no `pr`; (4) `task-to-pr` and `prompt-to-fix` list all three of `phase`/`epic`/`task`,
all `required`; (5) the text and JSON forms agree on names and order. Any reordering, an extra
`pr` or `epic` input on `review-and-fix`, or a mismatch between the two forms is a fail.

**Cost, permission or destructive warning**

None. `--list` writes nothing: it loads the config and prints.

#### B2. `--dry-run` prints the plan for each chain and writes no chain record

**Prerequisites**

- Scenario B1's `$SCRATCH` with `chains.example.yaml` copied to `$SCRATCH/aidw/config.yaml`.
- Keep the same shell so `$SCRATCH` is still set.

**Command(s) or steps**

```bash
uv run --frozen aidw --repo "$SCRATCH" run task-to-pr --set phase=07 --set epic=C7 --set task=C7.1a --dry-run
uv run --frozen aidw --repo "$SCRATCH" run review-and-fix --set phase=07 --set task=C7.1a --dry-run
uv run --frozen aidw --repo "$SCRATCH" run prompt-to-fix --set phase=07 --set epic=C7 --set task=C7.1a --dry-run
```

**Expected observable result**

One `chain:  plan  <step>  <type>  <workflow>  args: ...` line per `workflow` step, in declared
order (`docs/chain-contract.md` §13's plan row; `docs/chain-contract.md` §11). Exit 0 for each
invocation, and no chain record created anywhere.

- `task-to-pr`: two lines, `prompt` then `implement`. The `prompt` row's args are the three
  `--set` values (`phase=…, epic=…, task=…`); the `implement` row's `task_prompt_path` is the
  `task_prompt` built-in, which resolves inside a task worktree — a scratch target has none, so
  it renders the literal `unknown (dry-run)` rather than failing the plan.
- `review-and-fix`: two lines, `review` then `fix`. Both rows carry `pr='unknown (dry-run)'`
  because `pr_number` is read from run state and the scratch target has no recorded PR (this is
  the cost the build results state openly: the chain can only review a PR a recorded `implement`
  run opened on the derived branch).
- `prompt-to-fix`: four lines, `prompt`, `implement`, `review`, `fix`.
- No file is written under the state root, and no `runs/` directory appears in `$SCRATCH`.

**Why these three names dispatch at all (design §17 Z69).** A chain the target **declares** wins
over the transitional legacy dispatch of the same name: it runs through the chain engine with
`--set` inputs, a chain record and `--resume`/`--from`, and the positional form and the ten legacy
flags are refused exactly as for any other configured chain. The legacy form is reached only for
a legacy name the target does not declare. **Recorded finding:** the first run of this scenario
(07-C7.1a, before Z69) failed — all three invocations exited 2 with
``chain `<name>` is one of the legacy chains and takes no `--set` inputs`` — so the expected
result above is the post-Z69 behaviour, not what the build's tree did.

**How to tell pass from fail**

Pass = exit 0, the exact step sequence above per chain (this is the composition the whole change
is about), and no chain record on disk. Fail = a non-zero exit, the legacy refusal
(`… takes no `--set` inputs`, which means the declared chain was shadowed again), a
missing/extra/reordered step line, a chain not found at exit 2, or a chain record directory
appearing after a `--dry-run`.
Do not fail a run merely because a built-in rendered `unknown (dry-run)`: under `--dry-run` an
unresolvable token is a plan value, not an error (`aidw/workflows/chain.py`, §11).

**Cost, permission or destructive warning**

None. A plan spawns nothing, makes no `gh` call and writes no record.

#### B3. A `chains:` block without `schema_version: 2` is refused with one error, exit 2

**Prerequisites**

- Scenario B1's `$SCRATCH`, plus a second copy of the example you may edit freely. Never edit the
  tracked `chains.example.yaml` in this repo.

```bash
# write a scratch copy of the example without its schema_version line
grep -v '^schema_version:' chains.example.yaml > "$SCRATCH/aidw/config.yaml"
grep -c '^schema_version:' "$SCRATCH/aidw/config.yaml"   # expect 0
```

**Command(s) or steps**

```bash
uv run --frozen aidw --repo "$SCRATCH" run --list
```

**Expected observable result**

Exit code 2, nothing on stdout, and **one** error on stderr naming `schema_version`, formatted
through `format_issues` with the `error:` prefix. No chain record is created.

**How to tell pass from fail**

Pass = exit 2 **and** exactly one error line naming `schema_version` (the single-error property is
§2.2's, pinned by
`tests/test_chains_example.py::test_a_chains_block_without_schema_version_2_is_refused` for both
the absent and `schema_version: 1` cases). Fail = exit 0, a traceback, more than one error, or an
error that does not name the key.

**Cost, permission or destructive warning**

None. Restore the unmodified copy (`cp chains.example.yaml "$SCRATCH/aidw/config.yaml"`) before
reuse; see Teardown.

#### B4. `approve` on a protected gate is refused at load, exit 2

**Prerequisites**

- Scenario B1's `$SCRATCH`, with the unmodified example copied in.
- This scenario asserts the trap the task prompt names: the example must never approve a
  protected gate. You are deliberately breaking a scratch copy to prove the loader refuses it.

```bash
cp chains.example.yaml "$SCRATCH/aidw/config.yaml"
# change review-and-fix's `approve-fix-pr: ask` to `approve` in the scratch copy only
sed -i.bak 's/approve-fix-pr: ask/approve-fix-pr: approve/' "$SCRATCH/aidw/config.yaml"
grep -n 'approve-fix-pr' "$SCRATCH/aidw/config.yaml"
```

(`sed -i.bak` writes a `.bak` backup and works with both BSD and GNU `sed`. This is a
scratch-file edit, not a repo command.)

**Command(s) or steps**

```bash
uv run --frozen aidw --repo "$SCRATCH" run --list
```

**Expected observable result**

Exit 2, no stdout, and stderr carrying an `error:` line whose path names the offending node —
`chains.review-and-fix.steps[<index>].gates` — plus the gate name `` `approve-fix-pr` `` and the
lever that would license it, `` `allow_unattended_gates: true` ``. The exact index digit is not
the check; the node path shape is (`aidw/chain_registry.py`'s protected-gate rule, pinned by
`tests/test_chain_gate_policy.py::test_an_unlicensed_protected_approval_is_exit_2_with_no_chain_record`).
No chain record is created.

**How to tell pass from fail**

Pass = exit 2 with that error shape and no record. Fail = exit 0 (the rule stopped being enforced
— the most serious outcome here, because it would mean a chain can auto-approve a protected gate),
a traceback, or an error that does not name the gate and the lever.

**Cost, permission or destructive warning**

None. It is a scratch-config edit; the tracked example is untouched. Do not "fix" this by adding
`allow_unattended_gates: true` to anything tracked in this repo.

### C. External actions

#### C1. A real chain run — model spend, GitHub, and real side effects

This is the only scenario that leaves the machine. It is also the only scenario that can prove
"runnable", as opposed to "loads and plans": the build results explicitly record that `load_chains`
green is **not** runnable green (§4.2 validates `args:` key membership, never required-ness), which
is exactly why the new suite asserts every step's `args` mapping. Run this only if you want the
end-to-end proof.

**Prerequisites**

- A scratch target repository (not this one) that is a real git repo with a remote you are
  willing to have a branch and a PR appear on.
- The unmodified `chains.example.yaml` copied to `<target>/aidw/config.yaml`.
- The target's task prompt for the phase/task you pass, at
  `<paths.task_prompts_dir>/<phase>-<task>*.md` inside the task worktree — the `task_prompt`
  built-in is read from there, and its absence is exit 4 (`aidw/discovery.py::task_prompt`).
- Credentials: whatever Pi needs to reach a model (`aidw doctor` will tell you what is missing),
  and an authenticated `gh` for anything that opens or reads a PR.
- A clean working tree in the target, and enough time for a real multi-step run.

**Command(s) or steps**

```bash
uv run --frozen aidw --repo <target> run --list          # confirm the three chains load
uv run --frozen aidw --repo <target> run task-to-pr \
  --set phase=<phase> --set epic=<epic> --set task=<task> --dry-run
# only if the plan looks right and you accept the cost:
uv run --frozen aidw --repo <target> run task-to-pr \
  --set phase=<phase> --set epic=<epic> --set task=<task>
```

To see the graceful-end half of decision I2 without a full cycle would need a chain that has a
`fix` step and a review that published nothing; the closest safe option is to run `prompt-to-fix`
on the same target and watch the `fix` step, but that is a four-step run and costs more than
`task-to-pr`. Do not attempt `review-and-fix` on a target with no recorded implement run — the
build results state the bound plainly: it reviews only a PR a recorded `implement` run opened on
the derived branch.

**Expected observable result**

- `--list` as in B1.
- `--dry-run` as in B2 (built-ins that need run state or a worktree may still render
  `unknown (dry-run)`), exit 0, nothing written.
- The real run: the chain engine dispatches `prompt`, then `implement`, printing one outcome
  line per step; a completed chain ends on its last outcome row (`chain complete.` is printed
  only after a graceful `on_unmet: end` end, §13). A chain record appears at
  `<state root>/<repo-slug>/chains/<chain-run-id>/chain.json` carrying per-step status, exit
  code, produced run id and resolved args (`docs/chain-contract.md` §1, §8). Any step's non-zero
  exit is passed through unchanged and printed as
  ``chain `<chain>` stopped: step `<id>` (`<workflow>`) exited <code>.`` on stderr.

**How to tell pass from fail**

Pass = the run reaches its final step and the record at
`<state root>/<repo-slug>/chains/<chain-run-id>/chain.json` shows each step `succeeded` with the
workflow run id it produced; and, for a chain that stops early, the stop line names the chain, the
step and the code, and the record's row for that step is `failed`/`planned` as §10 requires —
never a second record. Fail = a step dispatched with missing required arguments (a `TypeError`
from a signature mismatch — precisely the failure mode `load_chains` green does not catch), an
exit code outside §10's closed set, a traceback, or a stop that is silent.

**Cost, permission or destructive warning**

**Real spend and real writes.** This run consumes model tokens for every workflow step and may
open a branch, a worktree and a pull request on the target's remote; `prompt-to-fix`'s
`approve-followups: approve` means the fix loop starts without asking you again. Use a throwaway
target and remote, never a production repository. It also writes a chain record and run state
under the state root, which you must clean up (see Teardown). Do not run it against this repo.

---

## 3. Teardown

Per scenario, so the environment returns to the state the guide found it in:

- **A1** — nothing to undo. Confirm `git status` shows no `uv.lock` change and no new files
  from the gate commands.
- **A2** — delete the temp build directory (`rm -rf "$OUT"`). Do not leave a built wheel behind
  inside the repo; the build-purity invariant asserts a build writes nothing to the tracked tree.
- **B1/B2/B4** — `rm -rf "$(dirname "$SCRATCH")"` (the `mktemp -d` parent) removes the scratch
  target, its `aidw/config.yaml` copy and any `sed -i.bak` backup. No chain record is created by
  `--list` or `--dry-run`, so there is nothing else to remove for these; verify with
  `ls "$SCRATCH/runs"` before deleting if you want to confirm that.
- **B3** — if you reuse the scratch target for a later scenario, restore the unmodified copy with
  `cp chains.example.yaml "$SCRATCH/aidw/config.yaml"`. Otherwise the scratch removal above
  covers it.
- **C1** — the only scenario that creates persistent state:
  - stop any running chain, then delete the chain record and run state for the target under its
    state root (`<state root>/<repo-slug>/chains/` and the corresponding `runs/` tree);
  - delete the task branch and task worktree the run created on the target
    (`git worktree remove`, `git branch -D`), and close or delete the pull request the run
    opened, if you do not want it;
  - remove the scratch target directory;
  - unset any environment variables you exported for the scratch target (e.g. `AIDW_REPO`,
    `SCRATCH`, `OUT`) in that shell, and drop any provider credentials you only exported for this
    run.
- **This repository** — every scenario wrote its scratch state outside the repo. Confirm with
  `git status` that the only entries are this bundle's own untracked files under
  `docs/implementation-results/07-C7.1a/` (build results, summary, this guide) and the task's
  change set. If `chains.example.yaml` itself appears modified, a scenario edited the tracked
  file by mistake — restore it with `git checkout -- chains.example.yaml` and re-run A1.

---

## 4. Could not be exercised in this environment

Everything in section 2 can be run from a normal developer machine with the repository checked
out, with the exceptions and qualifications below. Some of what is listed is not impossible but
needs credentials or spend, and is called out as such rather than as covered:

- **The real end-to-end chain run (C1).** Not exercisable without model credentials and an
  authenticated `gh`, and it commits real spend and real writes: token cost for every workflow
  step, a branch, a worktree, and possibly a pull request on a remote. Environment that would
  exercise it: a throwaway target repository with a disposable remote, Pi reachable with a model
  configured, and `gh auth status` green. This guide therefore cannot confirm that a real
  dispatch of the example's steps succeeds — the build results do not record one either; they
  record the loader pair returning zero issues and the plan/composition being pinned by tests.
  The Z69 follow-up adds the dispatch half: `tests/test_chains_example.py`
  `::test_the_shipped_ids_are_dispatchable_by_name` copies the shipped file to a target's
  `aidw/config.yaml` and plans all four `prompt-to-fix` steps through the real CLI, so what stays
  unconfirmed is the run that spends tokens and writes a branch and a PR.
- **`chain complete.` after a graceful I2 end, against the example specifically.** Exercising it
  honestly requires a `fix`-bearing chain whose review published no follow-ups, i.e. a prior
  recorded `implement` run and a real review — so it needs C1's credentials and spend. The
  underlying engine behaviour is covered by `tests/test_chain_contract.py`'s exit-code rows, not
  by anything this guide can observe for free.
- **The installed-wheel layout beyond member inspection.** A2 confirms the member exists at the
  wheel root and matches the checkout byte for byte. It does *not* install the wheel into a real
  site-packages and re-run `aidw doctor` from it — doing so would mean modifying your Python
  environment. Environment that would exercise it: a disposable virtualenv, `pip install` of the
  built wheel, then `aidw doctor` reporting the `toolkit root` check `OK` from the installed
  location.
- **Nothing in this change requires a cloud provider (AWS or otherwise), a browser, or a
  deployed stack**, so no scenario for those exists; if a later reader expects one, its absence
  is correct for this task, not an omission.
- **Recorded statuses this guide carries unchanged.** Recorded as `n/a` rather than
  unverified: the lint gate (this repo configures none — `AGENTS.md` names pytest as the only
  verification, so no lint command was invented). Recorded as a deviation, not a verified run:
  the full-suite gate was **cited rather than re-run** during recording (`reused: gate 'suite'
  passed for tree 60f2ecb7917f …`), so a fresh full-suite pass is yours to observe in A1 and is
  not something this guide claims to have seen. Recorded as not-yet-existing: the pull request —
  `/pr` owns delivery, so nothing in this guide may be checked against a PR. No row in the build
  results is marked `unverified`.
