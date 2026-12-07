# AI Developer Tools (AIDT) — Design

**Status:** Design of record. Sections describe the implemented toolkit unless they say
otherwise; §16 records where the implementation stands.
**Scope:** the `aidt` repository and the `aidw` command it installs. AIDT is a
developer-workflow toolkit: it drives the Pi agent through the SDLC stages of a **target
repo** — any git repository a developer points it at — one workflow at a time.
**Names:** AIDT = AI Developer Tools (the repository, the toolkit). AIDW = AI Developer
Workflows (the importable package and the console command `aidw`). One toolkit, one package,
one command; the two spellings are deliberate and are not normalised.
**Distribution:** installed once from a tag, independently of any checkout. The toolkit is
never vendored into a target repo, and a target repo is not a toolkit checkout (§12.5).
**Companion documents:** `docs/migration/EXTRACTION.md` is the extraction plan of record and
the source of the D/R decisions cited throughout; `README.md` is the operator guide;
`docs/specs/target-repo-config.md`, `docs/specs/roadmap-format.md` and `docs/releasing.md` are shipped
contracts this design cross-links rather than restates; `docs/specs/chain-contract.md` is the chain
layer's contract and `docs/specs/merge-readiness.md` is the **planned** merge-readiness assessment
contract (Phase 08, not implemented — §8.7); `AGENTS.md` carries this repository's own
development conventions.

---

## How to read the design of record

The design is split by section across this folder. The split is mechanical: each file carries
one contiguous run of the numbered sections above, in order. No wording changed in the split
— only citation *paths* did (plus the §17 row that records it). `tests/test_specs_layout.py` pins the result: every section heading
appears exactly once, in order, and every `docs/specs/<file>.md §N` citation in the repository
resolves to a heading that exists.

**Section numbers are the stable citation form.** `§8.1` means what it always meant, wherever
the text sits, and section numbers are unique across the whole set — which is what lets a
citation inside `04-workflows.md` be a bare `§8.1`. From outside this folder, cite the file:
`docs/specs/04-workflows.md §8.1`.

| File | Sections | Contents |
|---|---|---|
| [`01-overview.md`](./01-overview.md) | §1–§3 | Purpose and scope; concepts and terminology; repository layout |
| [`02-architecture.md`](./02-architecture.md) | §4–§5 | Architecture; agent configuration |
| [`03-gates-and-prompts.md`](./03-gates-and-prompts.md) | §6–§7 | Human-in-the-loop gates; prompts and helper scripts |
| [`04-workflows.md`](./04-workflows.md) | §8 | Workflow specifications |
| [`05-run-state.md`](./05-run-state.md) | §9–§11 | Run state, artifacts and resumability; error handling; roadmap task selection |
| [`06-configuration.md`](./06-configuration.md) | §12–§14 | Configuration, environment and secrets; git and GitHub safety; CLI reference |
| [`07-quality.md`](./07-quality.md) | §15–§16 | Testing strategy for AIDT; build state |
| [`08-decisions.md`](./08-decisions.md) | §17 | Resolved decisions (interview log) |
| [`09-risks-and-acceptance.md`](./09-risks-and-acceptance.md) | §18–§19 | Risks and open items; acceptance criteria |

### Sibling contracts

The design cross-links these shipped contracts rather than restating them. They live here too,
so "the specs" is one place:

| Document | Role |
|---|---|
| [`chain-contract.md`](./chain-contract.md) | The chain layer's execution contract (`aidw run`, phase 07). |
| [`target-repo-config.md`](./target-repo-config.md) | The `<target>/aidw/config.yaml` field contract. |
| [`aidw-config.schema.json`](./aidw-config.schema.json) | The machine-readable schema behind that contract. |
| [`workflow-stages.md`](./workflow-stages.md) | Every stage of every workflow: agent, prompt, arguments, condition, context. |
| [`roadmap-format.md`](./roadmap-format.md) | The format contract `aidw/roadmap.py` accepts. |
| [`merge-readiness.md`](./merge-readiness.md) | The **planned** merge-readiness assessment contract (§8.7, phase 08). |
| [`model-evals.md`](./model-evals.md) | The **planned** model-effectiveness eval harness (§15.1, phase 09). |
| [`run-observability.md`](./run-observability.md) | The **planned** run-observability presentation layer (phase 10, §17 Z84). |

Everything else in `docs/` is process rather than specification: `migration/EXTRACTION.md` (the
extraction plan of record and the source of the D/R decisions cited throughout),
`releasing.md` (the release runbook), `onboarding-overview.md`, `prompt-to-fix-stage-gating.md`
(historical), `faq/`, `history/`, `tasks/` (roadmaps) and `implementation-results/`. `README.md`
stays the operator guide and `AGENTS.md` this repository's own development conventions.
