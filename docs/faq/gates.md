# Gates — approval gates, verification gates, and the gate commands in between

> **Written:** 2026-12-02 · **Code as of commit:** `b293472` (`main`)
> **Basis:** implemented code — `aidw/gates.py`, `aidw/verification.py`, `aidw/state.py`,
> `aidw/cli.py`, `aidw/runner.py`, `aidw/prompts.py`, `aidw/doctor.py`,
> `aidw/workflows/{prompt,implement,review,fix,approve}.py`, `prompts/{pr,impliment-task,test,
> fix-next-review-followup,record-implementation-results,code-review}.md` — checked against
> `docs/specs/03-gates-and-prompts.md` §§6, 7.3, `docs/specs/04-workflows.md` §8, `docs/specs/05-run-state.md` §§9.2, 9.3, `docs/specs/08-decisions.md` §17 (`E4.8`, `H0.1`, `H1.1`, `H3.2`, `T1`, `Z1`, `Z7`, `Z11`,
> `Z26`) and `docs/specs/workflow-stages.md` §Gates.
> **Worked example:** `mythical-forge` `aidw/conventions.md` (its `## Gate commands` section),
> which is how a real target repo hands AIDW its gate commands.
> Human-only explainer: where this file and `docs/specs/` disagree, **docs/specs/ wins** — then fix
> this file.

## Short answer

**"Gate" in AIDW means two different things, and they are stored in two different lists in
`state.json` that are never merged.** Everything else that looks like a gate is a stage
condition, a postcondition or a verdict — it fails or withholds a stage instead of asking a human
or recording an outcome.

| # | Kind | Asks | Code | `state.json` | Stops the run? |
|---|---|---|---|---|---|
| 1 | **Human approval gate** (HITL, docs/specs/03-gates-and-prompts.md §6) | a human | `aidw/gates.py` | `gates[]` (`GateRecord`) | yes — exit 3 when denied |
| 2 | **Verification gate** = a gate command (docs/specs/05-run-state.md §9.2, E4.8) | the repo's own command | `aidw/verification.py` | `gate_outcomes[]` (`GateOutcome`) | yes — non-zero exit is a non-zero workflow exit, and a red gate withholds the roadmap tick |
| 3 | *Stage condition* — `when_paths`, `when=evidence-green` (Z11/Z26, H3.2) | the workflow | `aidw/verification.py` + `aidw/workflows/*` | `stages[]` with `status: "skipped"` | no — a skip is a success |
| 4 | *Postcondition / verdict / cost ceiling* | the toolkit | `aidw/runner.py`, `aidw/verdict.py`, `aidw/roadmap.py` | `stages[]` with `status: "failed"` | yes — the stage fails |

The one-line distinction that resolves most confusion:

> A **human gate** records a *decision* (`approved`/`denied`) that a person made.
> A **verification gate** records an *observation* (`passed`/`failed`) that a command made.

They are separate because they answer different questions ("may this proceed?" vs "did this
command pass on this content?"), and `aidw/state.py:GateOutcome`'s own docstring says so.

---

## 1. Kind 1 — human approval gates

### 1.1 What happens

A workflow reaches a decision point, calls `aidw.gates.decide(gate_name, summary, …)`, gets a
`GateOutcome(name, approved, mechanism, detail)`, and — approved or not — records it:

```python
# aidw/workflows/prompt.py:_record_review_outcome (the pattern every workflow uses)
state.record_gate(
    GateRecord(name=GATE, decision=decision, mechanism=mechanism,
               at=utcnow_iso(), detail=summary)
)
```

Denied means "do not proceed": the workflow prints `gate <name> denied (<mechanism>); stopping.`
and returns exit **3** (`EXIT_BLOCKED`; `docs/specs/06-configuration.md` §14 — not `EXIT_REFUSED`, which is 4 and means
a preflight refusal). The run state stays resumable; the gate record is the evidence of *why* it
stopped and *how* the answer was reached.

### 1.2 The switches, and their precedence

`aidw.gates.decide` resolves in this order — earlier wins, so an explicit refusal cannot be
overridden by a blunter approval:

| Order | Switch | Result | Recorded `mechanism` |
|---|---|---|---|
| 1 | `--deny-gates <name>` (repeatable) | **denied** | `--deny-gates <name>` |
| 2 | `--yes` | approved | `--yes` |
| 3 | `--skip-gates <name>` (repeatable) | approved | `--skip-gates <name>` |
| 4 | non-interactive session | **denied** (fails closed) | `noninteractive` |
| 5 | interactive, human types `n` | denied | `human-denied` |
| 6 | interactive, human types `y` | approved | `human` |
| 7 | interactive, human presses Enter | the resolved default | `human-default` |

Two deliberate details:

- **A non-interactive session never auto-approves on the default.** The default only decides what
  *Enter* means for a person at a terminal. A scripted run must still say `--yes` or
  `--skip-gates`. Non-interactive means `AIDW_NONINTERACTIVE=1` **or** stdin is not a TTY.
- **`human` vs `human-default` is kept apart on purpose**, so an audit can tell consent from
  convenience. An empty answer with a deny default records `human-denied`, not `human-default`.

### 1.3 What Enter means (the default)

The interactive default is **approve**: the prompt reads `[Y/n]`. Two ways to restore the strict
old shape, in precedence order:

```bash
aidw implement <prompt> --gate-default deny     # this invocation; prompt reads [y/N]
AIDW_GATE_DEFAULT=deny aidw implement <prompt>  # this shell
```

An unrecognised `AIDW_GATE_DEFAULT` value is ignored **with a warning** rather than silently
flipping the default. `--gate-default` is a CLI enum (`GateDefault`), so a bad value is rejected by
Click before the run; `resolve_gate_default` raises `ValueError` only for a programmatic caller.

### 1.4 The gates that exist

| Gate | Workflow | Where it sits | Asked by default? |
|---|---|---|---|
| `approve-task-prompt` | `prompt` | after the review loop converges on `Approve`, before the commit | **no** — only with `--require-approval` |
| `approve-implementation-pr` | `implement` | after `I7` (roadmap tick) / the record stage, **before** `I6` commits, pushes and opens the PR | yes |
| `approve-followups` | `fix`, `approve-followups` | at entry (and after any round that published new children), before the approval stage | yes |
| `approve-fix-pr` | `fix` | after a fix batch + re-review, when the re-review approves | yes |
| *(none)* | `review` | review publishes and stops — decision E2 makes it deliberately ungated | — |

`confirm-review-publish` appears in docs/specs/03-gates-and-prompts.md §6's table but is **not used by default and not
implemented in any workflow**; review publishing is ungated by decision `E2`, and made safe by a
bash-only publisher agent, an idempotent bundled script, `--dry-run`, `decision-pending` children
and a read-only publish postcondition instead.

### 1.5 Gates that are recorded without a human

Some `gate` rows exist to explain a run that ended **without** `decide()` asking anyone. The
`prompt` workflow writes an `approve-task-prompt` row in every case, so a run's `gates[]` always
says what happened to that gate — including the two synthetic approvals below.

| Mechanism | Meaning |
|---|---|
| `optional (default)` | the gate is off (`--require-approval` absent), so the run records the auto-decision rather than a silent nothing |
| `already approved` | this run's state already holds an `approved` row for the gate (a resumed/continued run), so it is not asked twice |
| `review-loop` | the loop's terminal review did **not** approve (`Request changes`, `Blocked`, …) — the run blocks, and this is the marker `--resume` reads to offer a fix-cycle continuation |
| `spec-gap` | a blocking finding was classified `Kind: spec-gap`: only the cited spec can settle it, so the loop stops (exit 3, `G1.1`) |
| `unclassified` | a blocking finding carried no usable `Kind:`, so its actionability is unknown — checked **first**, and never treated as actionable |

A `spec-gap` (or `unclassified`) row is deliberately **not** `review-loop`: the fix-cycle
continuation keys on that mechanism, and a spec-gap has no terminal review whose findings a fix
batch could drive.

### 1.6 Reading and steering them

```bash
aidw runs show <run-id>                       # "gate <name>: approved (<mechanism>)" per gate
aidw prompt 04 B B4.1 --yes                   # approve all gates in this run
aidw fix --pr 42 --skip-gates approve-fix-pr  # skip one gate
aidw fix --pr 42 --deny-gates approve-followups
```

`aidw run` takes no gate flags at all: a chain's gate policy is **configuration**, one `gates:`
entry per step. The reference `prompt-to-fix` chain declares the one policy a chain may act on
without the repo-wide lever (contract §7.3, docs/specs/04-workflows.md §8.6 I1):

```yaml
# <target>/aidw/config.yaml — only this gate may be approved by config
chains:
  prompt-to-fix:
    steps:
      - id: fix
        workflow: fix
        gates:
          approve-followups: approve
```

That `gates: {approve-followups: approve}` policy auto-approves exactly one gate —
`approve-followups` — so the unattended cycle works. The three protected gates
(`approve-task-prompt`, `approve-implementation-pr`, `approve-fix-pr`) keep their human
semantics, and `aidw fix --pr 42 --deny-gates approve-followups` still refuses this approval on
the workflow command, because deny is checked first.

---

## 2. Kind 2 — verification gates (the gate commands)

This is the kind `mythical-forge`'s conventions file is about, and the kind people mean when they
say "record a gate instead of paying for it twice".

### 2.1 The shape

```bash
aidw gate run <key> -- <the repo's own command> [args...]
aidw gate run suite -- uv run --frozen pytest
aidw gate run suite -- pnpm -r test
```

`<key>` is a short name the repo chooses (`suite`, `lint`, `build`, `smoke`, `srd`, `matrix`,
`synth`, `docs` in mythical-forge). The command comes **after `--`**, so Click stops option
parsing and the gate's own flags pass through untouched.

Gate options (`--ignore`, `--force`, `--stage`, `--base`, `--timeout`, `--run`, `--json`) must sit
**before** the `--`. The prompts' `SCOPE="--ignore …"` idiom works because the shell expands it
into separate argv words before AIDW ever sees them.

Why the key exists: the outcome is recorded **per key per content tree**, and a later stage of the
same run asks for the same key and gets the recorded answer instead of running it again. Keys are
what make citation possible at all — this is why mythical-forge fixes them.

### 2.2 What a run produces

`aidw gate run` runs the command in the repo root, echoes the last `--tail` (default 40) non-blank
lines of its output, then prints **one** citation line:

```text
passed: gate 'suite' passed for tree 1f3c9a7b2d40 at 2026-12-02T01:22:31Z by stage 'record' (2405 passed in 391.20s) [scope excludes: docs/implementation-results, ...]
reused: gate 'suite' passed for tree 1f3c9a7b2d40 at 2026-12-02T01:22:31Z by stage 'record' (2405 passed in 391.20s) [scope excludes: ...]
```

`reused:` means the command **did not run** — this run already observed a passing result for this
key, this content and this declared scope. `--json` gives one object (`GateResult.to_dict()`:
`key`, `command`, `status`, `exit_code`, `reused`, `tree`, `stage`, `at`, `summary`,
`duration_seconds`, `note`, `ignored`). The exit code is the command's own, so a red gate stays red.

### 2.3 The tree identity — "content, not commit history"

`aidw.verification.tree_identity` hashes:

- every path whose content differs from the base branch, plus every untracked non-ignored path,
  read from the **working tree**;
- file **content**, plus the execution bit and a symlink's target (git tracks both);
- **not** `HEAD`. Committing the tree you just verified must not invalidate its own verification —
  which is exactly what `I6`/`F5` do.

Consequences, all intended:

| Change | Identity | Effect |
|---|---|---|
| one-character edit, new untracked file, chmod, deletion | changes | gate re-runs |
| `git add`, a commit, a rebase onto identical content | unchanged | gate is cited |
| a rebuild of `.venv`/`node_modules` (gitignored) | unchanged | **not** detected — `--force` exists for this |
| unresolvable base branch, or > 5000 changed paths / > 256 MiB | `None` | the gate runs and is **not recorded** |

The run's own state root is always excluded, so AIDW's logs can never make a tree "different"
(§9.2's `exclude`). Over budget or unresolvable base is "cannot prove", never "skip".

### 2.4 Declared scope: `--ignore`

Without help, a whole-tree identity is almost never reusable in a real chain: the record stage
writes `build-results.md` **after** it gates, so the tree `pr` delivers is never byte-identical to
the tree `test` gated, and the suite is bought again at every stage.

`--ignore <repo-relative-prefix>` (repeatable) is the stage **declaring** which paths its command
cannot read:

```bash
SCOPE="--ignore docs/implementation-results --ignore docs/architecture \
       --ignore docs/tasks"
aidw gate run lint $SCOPE -- pnpm -r lint
```

Rules:

- It is a **declaration by the stage that ran the gate**, stored in the outcome (`ignored`) and
  part of what must match before anything is cited. Nothing is inferred.
- The same `--ignore` set must be passed by **every** stage that runs that key, or the outcomes do
  not line up.
- `normalise_ignore` canonicalises (`docs/x/`, `./docs/x` → `docs/x`; sorted; deduped) and rejects
  `.`, `..`, absolute paths and an empty prefix — ignoring the whole repository would make every
  tree identical and turn the gate into a permanent no-op.
- Ignore the documents **other stages write**. Never source, tests, config or lockfiles: those must
  always re-run the gate. (`--ignore docs` would silently disable the gate; the loader does not
  know your intent, so this is a review rule, not a runtime one — it fails only when someone
  notices a green citation for a tree that should have been re-tested.)

The same three resolved write-targets — `paths.implementation_results_dir`, `architecture_dir`,
`roadmap_dir` — are what the toolkit's own prompts tell the agent to pass, read
from `aidw config show` and never retyped from another repo's defaults. (The task prompt is
not a fourth: it lives inside `implementation_results_dir`, so that one prefix covers it.)

### 2.5 Cite-or-run: the exact reuse rule

`aidw.verification.run_gate` cites only when **all five** hold:

1. there is a run to record into (`--run`, `$AIDW_RUN_ID`, or the branch's newest run),
2. the tree identity is known,
3. the newest `gate_outcomes` row with that `key` **and** that `tree` is `passed`,
4. that row's `command` is the same argv list,
5. that row's `ignored` scope is the same tuple.

Anything else runs the command. Specifically: a **failed** previous outcome is never cited (it is
still recorded, so `aidw gate list` shows the failure), a different command under the same key is a
different gate, an outcome from an **earlier run** is not evidence about this one, and `--force`
runs regardless.

"No run to record into" and "unresolvable base" both degrade to *run and print a `note:`* — there
is no code path that turns "unknown" into "skip".

### 2.6 Two writers, one file, one lock

`state.json` is written by two kinds of process, and neither may drop the other's rows (decision
`T1`, H0.1):

| Writer | What it writes | How |
|---|---|---|
| the workflow (`aidw.state.save`) | the whole state | reload **inside** the lock, merge the `gate_outcomes` already on disk, publish atomically |
| each `aidw gate run` subprocess (`aidw.state.append_gate_outcomes`) | outcomes only | reload inside the lock, append, publish atomically |

Both hold `<run_dir>/state.json.lock` (`fcntl.flock(LOCK_EX|LOCK_NB)`, fresh descriptor per
acquire, file never unlinked) around the whole read-modify-write, with a bounded retry and a
`StateLockTimeout` rather than a hang. Publication is a temp file in the run directory, fsynced,
then `os.replace`d, so lock-free readers never see a torn file. Only byte-identical rows collapse:
two processes that both executed a command are two pieces of evidence.

This matters in practice: while a gate command runs for ten minutes, the workflow may finish a
stage and save state. Without the merge, that gate outcome (or that stage record) would vanish.

### 2.7 Inspecting

```bash
aidw gate list                       # this branch's run: every recorded outcome + its origin
aidw gate list --run <run-id> --json # machine-readable
aidw gate run <key> --force -- <cmd> # re-run even though this tree passed
aidw gate run <key> --stage record --base main --timeout 3600 -- <cmd>
```

`describe()` prints, per row: `gate <key>: <status> (tree <12 chars>, stage <stage>, <timestamp>,
<duration>s[, scope excludes …])`, then `summary:` and `command:`. `aidw runs show` prints the same
block plus every human gate.

### 2.8 Where the recorded outcome is consumed

- **`I6` / `pr`** cites the outcomes instead of re-buying the suite.
- **`I5` / `record-implementation-results`** derives every row of `build-results.md` from one
  invocation.
- **`I7` / `update-roadmap`** is withheld unless the run's own evidence is green: `when=
  evidence-green` (H3.2 + Z7) means the tree has an identity, **at least one** recorded outcome is
  for exactly that tree, and **every** such outcome `passed` — and, separately, the recorded
  `build-results.md` does not name the task's Done-when and deny it. Zero rows is never green:
  cite-or-run, never assume.
- **`fix`** applies its own three-part convergence rule (`select` returned nothing available,
  every `iter{N}-test` succeeded, latest verdict `Approve`) before its tick; only `implement`'s
  half reads `gate_outcomes`.

Note what AIDW does **not** do: it never checks that you ran the *right* gates. There is no
coverage check, no "you touched `infra/` so `synth` must exist" rule, and a run whose only recorded
gate is `smoke` passes the evidence-green test. Which keys exist, and when, is the repo's contract
— the `When` column of mythical-forge's table — carried in prompt text, not enforced in Python.

---

## 3. How gate commands reach the agent

The gate commands are **not** an AIDW config key and not a Python list. AIDW reads them out of the
**target repo's** conventions files, in a fixed order, under a recognised heading.

### 3.1 The channel

| Step | Rule |
|---|---|
| Sources (decision `D16`) | `<target>/AGENTS.md` first, then `<target>/aidw/conventions.md`. Fixed pair — not a `paths.*` entry |
| Heading | `## Gates` or `## Gate commands`, matched by `startswith` (so `## Gates — run exactly these` matches), plus the target's optional `gates_heading` |
| Section | from the heading to the next `## ` line, **verbatim** |
| Join | the sources' sections joined in D16 order |
| Miss | `None`, never an error: absent file, unreadable/non-UTF-8 file, no recognised heading |

`gates_heading` is the escape hatch for a repo whose heading is non-standard — the value is the
**full heading line including its `## ` prefix**:

```yaml
# <target>/aidw/config.yaml
gates_heading: "## Verification gates"
```

`aidw doctor` reports the mistake for you: the `gates heading` check WARNs (never fails) for each
`## ` heading containing "gate" that neither the built-in set nor `gates_heading` recognises, naming
the source file and the heading, and offering both fixes.

### 3.2 The two consumers

| Consumer | Function | On a miss |
|---|---|---|
| Stage-prompt injection | `aidw.prompts.inject_gate_block` | prompt is **byte-identical** to before |
| Evidence bundle (`P2`) | `aidw.workflows.prompt._gate_block` | explicit `unavailable` note |

Both call one resolver, `aidw.prompts.resolved_gate_block`, so they cannot disagree.

The injection lands on **exactly five prompts**, keyed by the *resolved* prompt file's basename (so a
repo shadow keeps working) — `GATE_PROMPTS`:

- `impliment-task.md` (sic — the shipped filename)
- `test.md`
- `fix-next-review-followup.md`
- `record-implementation-results.md`
- `code-review.md`

…under one header naming the channel:

```text
## Resolved gate commands (AGENTS.md + aidw/conventions.md)
```

`task-prompt.md` and `update-traceability.md` deliberately do **not** get the block. They are not
stages that record gate outcomes. The prompts keep their own `aidw gate run <key> $SCOPE -- …`
wrappers and their key/scope guidance, because a repo's gate section is a bare command list — the
repo says *what* to run, the prompt says *how to record it*.

A separate, older channel also exists: `CONVENTIONS_PROMPTS` receives the **whole** conventions
file as `## Repo conventions (<source>)` — `task-prompt.md`, `impliment-task.md`, `test.md`,
`record-implementation-results.md` and `update-traceability.md` (Z13 made it five). By default it
carries only `aidw/conventions.md`: the root `AGENTS.md` is already Pi project context, and is added
back only for a prompt with `append_agents_md: true` in its frontmatter (C1.1). The focused
resolved-gate block is the authoritative gate list; a prompt may receive both, and the focused block
wins on gates. See [`agents-md-context-injection.md`](agents-md-context-injection.md) for that
channel in full.

---

## 4. Kind 3 — stage conditions (gates that do not exist)

These are commonly called "gating a stage", and they are **not** gates. They withhold a stage
before any agent runs, and they record a `skipped` stage with `error` unset — a **success**, with
no `state.status` and no `state.resume` write, because a stage the run does not need is not a
failure.

| Condition | Token | Input | Rule |
|---|---|---|---|
| `when_paths` (Z11/S1.1–S1.2) | `when=paths-changed` | a repo-declared prefix list per stage | runs unless the change set is known **and** touches none of the declared prefixes |
| evidence green (H3.2) | `when=evidence-green` | `state.gate_outcomes` + the tree | runs only if some recorded outcome exists for this tree and every one passed |
| findings/blocking/could-fix/unparseable | `when=findings` etc. | the review loop's parsed verdict | expander-level, decided at plan time |

Three rules worth memorising:

1. **`--from <stage>` forces the named path-scoped stage** (Z26) — `when_paths` only, never
   evidence-green. Naming a stage is evidence the path heuristic cannot have: `I4`'s default trigger
   is `docs/architecture`, its own write target, so a change set that *needs* the documents
   regenerated can never match it.
2. **"Cannot prove" runs the stage.** A `None` change set (unresolvable base) never skips.
3. **An empty declaration means unconditional** — the toolkit default, today's behaviour.

Read the reason from `stages[]`: `artifacts[SKIP_REASON_KEY]` names the declared prefixes, or the
failing gate keys plus the tree id; `run.log` carries one line, and the stage block prints a
`skipped:` line.

---

## 5. Kind 4 — the checks that fail a stage (also not gates)

`aidw.runner.run_stage` applies three checks to **every** stage before it may be `succeeded`:

1. **Provider failure** — Pi's exit code, timeout, empty final message, transient error (retried
   first). Pi exiting 0 only means the agent finished, not that the work happened.
2. **Cost ceiling** — `usage.cost_usd > agent.max_cost_usd` fails the stage.
3. **Stage postcondition** (`spec.verify`) — after a successful run the stage re-reads external
   state and fails itself if a declared invariant does not hold. Examples: `github.verify_published`
   on the review publish stage; `roadmap.verify_checkbox_flip` on the tick (exactly one
   `- [ ]` → `- [x]`, every other byte identical).

Plus the **verdict parser** (`aidw/verdict.py`): a truncated or ambiguous review fails closed and
never approves. None of these is recorded in `gates[]` or `gate_outcomes[]`; they appear as a failed
`StageRecord` with an `error`, and set `state.resume` so the run stays resumable.

---

## 6. The worked example: mythical-forge

`../../mythical-forge/main/aidw/conventions.md` is what a target repo's gate contract looks like
in practice, and it is worth reading as the reference because it uses **every** AIDW mechanism —
and nothing more.

### 6.1 The file's own framing

> "AIDT appends this file, verbatim and whole, to `/task-prompt`, `/implement-task`, `/test` and
> `/record-implementation-results`, on top of this repo's root `AGENTS.md`… **It is therefore
> deliberately short**."

That is the `CONVENTIONS_PROMPTS` channel, stated from the repo's side. Three drift notes, all
toolkit-side and none of them the repo's fault: that set is now **five** prompts (Z13 added
`update-traceability.md`); the root `AGENTS.md` is appended only for a prompt carrying
`append_agents_md: true` (C1.1 — it otherwise reaches the agent as Pi project context); and the
gate-commands injection is a **different** five-file set (`GATE_PROMPTS`, which includes
`code-review.md` and `fix-next-review-followup.md` and excludes `task-prompt.md`). A repo reading
only its own conventions file would not learn any of that.

### 6.2 The eight keys

| Key | Command | Scope of the gate | AIDW's role |
|---|---|---|---|
| `smoke` | `pnpm --filter <pkg> test` | package-scoped proof inside a task | record + cite |
| `lint` | `pnpm -r lint` | whole repo | record + cite |
| `build` | `pnpm -r build` | whole repo | record + cite |
| `suite` | `pnpm -r test` | whole repo, unit suites only | record + cite; this is the key the tick's evidence usually rests on |
| `srd` | `pnpm srd:gate` | traceability/coverage claims | record + cite |
| `matrix` | `pnpm srd:matrix-check` | offline completeness; also runs in CI | record + cite |
| `synth` | `pnpm infra:synth:dev` | `infra/` changes; needs dev credentials | record + cite |
| `docs` | `pnpm docs:verify:offline` | generated/diagram documents | record + cite |

The `When` column ("any task touching `infra/`", "a Done-when naming a generated document") is
**contract text for the agent**. AIDW validates none of it — it enforces nothing about which keys
exist or when they run. If a task touches `infra/` and the implementer skips `synth`, the only
thing that notices is the review.

### 6.3 The `srd` rule is AIDW's argv rule, seen from the repo

mythical-forge writes:

> "**One script, not a `&&` chain on this line**: the chain lives inside `srd:gate` so an agent that
> quotes the command cannot hand a shell-less runner the whole string (which fails as
> `exit 127 command not found: pnpm srd:validate && …` and records a red gate)."

That is exactly `aidw.verification._execute`: the command is an **argv list run without a shell**,
so `a && b` is one executable named `a && b` and dies with `127 command not found`. Two consequences
worth internalising:

- a repo needing a pipeline runs each side as its **own gate** (each gets its own key and its own
  reusable outcome) — or hides the chain in one script, as here;
- quoting in whatever wrote the command down cannot change what runs — a deliberate property, not an
  accident.

`matrix` runs in CI as well (`srd-check-tests`), which is why it earns a key: the same outcome the
repo merges on is cited by `/record` and `/pr` rather than bought three times.

### 6.4 The scope paragraph is AIDW's `--ignore`, seen from the repo

```bash
SCOPE="--ignore docs/implementation-results --ignore docs/architecture \
       --ignore docs/tasks --ignore docs/task-prompts"
aidw gate run lint $SCOPE -- pnpm -r lint
```

Those three are the resolved `paths.implementation_results_dir`, `architecture_dir` and
`roadmap_dir`, and the reasoning in the file is the toolkit's reasoning verbatim:

> "Pass the configured write-targets as `--ignore` prefixes, so the tree a gate certifies matches
> the tree `/pr` delivers — this stage writes its document *after* gating. … Never add another
> prefix: source, tests, config and lockfiles must always re-run the gate. Run each command
> **once** and derive every row of the build-results document from that single invocation."

`docs` vs `synth` deserves its own note, because it is a real cost decision made in the repo's file:
`docs:verify` = `docs:verify:offline` + `docs:synth`, so the `docs` key deliberately uses the
*offline* half and lets the `synth` key own synthesis — one outcome per command, no double-buy of
`cdk synth`.

### 6.5 What AIDW does with the `## Gate commands` section, mechanically

`aidw/conventions.md`'s `## Gate commands` heading is one of the two canonical, recognised
headings, so mythical-forge needs **no `gates_heading`**. Its root `AGENTS.md` has no gate heading,
so the block is that one section, copied verbatim from the heading to the next `## ` (`## Before you
finish`) — table, `When` column, scope paragraph and all — and:

1. appended to the five `GATE_PROMPTS` prompts under `## Resolved gate commands (AGENTS.md +
   aidw/conventions.md)`;
2. placed into the `P2` evidence bundle, or replaced by `unavailable` if the heading ever changes.

So the sentence an agent reads ("take the commands by name from the repo's `aidw/conventions.md`")
is now backed by the actual table in the same prompt. Changing that heading to `## Gate Commands`
(capital C) or `## Verification gates` without declaring `gates_heading` keeps the run working — the
bundle degrades to `unavailable` — but `aidw doctor` prints a `gates heading` WARN naming the file
and the heading. That is the diagnosis-vs-breakage split in one example.

### 6.6 The invocation lines in the same file

The file's "Invoking the toolkit (exact lines)" section is the operator-visible consequence of the
CLI's argument shapes (Z27): `prompt` and `run` take `<phase> <epic> <task>`, `implement` takes the
prompt **path**, `--repo` is a **global** flag so it precedes the subcommand, and a misplaced global
option is now diagnosed before anything runs. Repo convention files are exactly where such shapes
get frozen, which is why the CLI's `--help` and its refusals have to state them.

---

## 7. Cheat sheet

```bash
# --- human gate switches (per workflow) ---
--yes | --skip-gates <name,...> | --deny-gates <name,...> | --gate-default approve|deny
AIDW_NONINTERACTIVE=1 AIDW_GATE_DEFAULT=deny aidw implement <prompt>

# --- verification gates ---
aidw gate run suite  -- uv run --frozen pytest
aidw gate run lint   $SCOPE -- pnpm -r lint
aidw gate run <key>  --force -- <cmd>          # I doubt the recorded outcome
aidw gate run <key>  --stage record --base main --timeout 3600 -- <cmd>
aidw gate list [--run <run-id>] [--json]

# --- what the run recorded ---
aidw runs show <run-id>                  # gate decisions + gate outcomes + skipped stages
jq '.gates, .gate_outcomes' <run>/state.json
```

## 8. Pitfalls

| Symptom | Cause |
|---|---|
| the suite runs again in every stage | no `--ignore`, so `record`'s results document changes the tree; or the stages pass **different** `--ignore` sets; or `record` writes its document *before* gating |
| a gate is never cited | a different `command` argv under the same key; a previously **failed** outcome; no resolvable base; no run (`note: no run to record into`); `AIDW_STATE_DIR` inside the repo and **not** gitignored (the state root is excluded, your own logs are not) |
| the citation disappears after the next stage | you were looking at a `state.json` written before H0.1's merge — an old run, not a new bug |
| `exit 127 command not found: pnpm a && pnpm b` | a `&&` chain in one gate line. There is no shell. Two keys, or one script |
| a green citation for a tree you expected to re-test | `--ignore` was too broad. The runtime cannot tell intent: it only knows what the stage declared |
| `## Gate Commands` produced an empty gate list | unrecognised heading (case matters). Rename, or declare `gates_heading: "## Gate Commands"` |
| the tick is `skipped` although every gate is green | H3.2's other half: `build-results.md` names the Done-when and denies it (Z7); or zero recorded outcomes match the tree's exact identity/scope |
| a gate denied itself in CI | no TTY and no `--yes`/`--skip-gates` — the approve default is not an auto-approval |
| `--skip-gates` did not skip | `--deny-gates` was also passed; deny wins |

## 9. Where the truth lives

| Question | Source |
|---|---|
| Human gates: flags, mechanisms, non-interactive behaviour | `aidw/gates.py` (module docstring), `docs/specs/03-gates-and-prompts.md` §6 |
| Which gate each workflow asks, and when | `docs/specs/04-workflows.md` §8, `docs/specs/workflow-stages.md` §Gates, and each workflow module's `GATE`/`GATE_*` constant |
| Verification gates: identity, scope, reuse | `aidw/verification.py` (module docstring), `docs/specs/05-run-state.md` §9.2 |
| The `gate run`/`gate list` CLI surface | `aidw/cli.py:gate`, `docs/specs/06-configuration.md` §14 |
| `state.json` shapes and the two-writer lock | `aidw/state.py`, `docs/specs/05-run-state.md` §9.2, decision `T1` |
| The gate-commands channel and its heading rules | `aidw/prompts.py` (`GATES_HEADINGS`, `gates_section`, `resolved_gate_block`, `inject_gate_block`), `docs/specs/03-gates-and-prompts.md` §7.3 steps 4–5, `docs/specs/target-repo-config.md` (`gates_heading`) |
| Stage conditions (`when_paths`, evidence green) | `aidw/verification.py:withhold_paths_reason`, decisions `Z11`/`Z26`/`Z7`, `docs/specs/04-workflows.md` §8.2 |
| A real repo's contract | `mythical-forge` `aidw/conventions.md` §"Gate commands" |
| The toolkit's own gates | `AGENTS.md` "Gates — run exactly these, and only these" |
