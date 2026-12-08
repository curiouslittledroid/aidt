"""Consistency checks pinning cross-references inside ``design.md``.

Implements the regression cover for review follow-up PR #40 finding F1 (issue #42):
§17 row H1 must not contradict the blocked-run semantics that §8.1 specifies and
``aidw/workflows/prompt.py::_report_blocked_leftovers`` implements (report, never
repair — docs/specs/06-configuration.md §13).
"""

from __future__ import annotations

import random
import re
from typing import NamedTuple

from aidw.paths import toolkit_root
from aidw.stage_registry import DEFAULTS


#: The design of record, split by section under ``docs/specs/``. The split is contiguous and
#: ordered, so reassembling ``index.md``'s preamble plus the numbered files reproduces the
#: document these assertions were written against — only citation *paths* changed.
SPECS_DIR = toolkit_root() / "docs" / "specs"
_INDEX_NAV_HEADING = "## How to read the design of record"


def _design_md() -> str:
    """The design of record as one string, reassembled from ``docs/specs/``."""
    index = (SPECS_DIR / "index.md").read_text(encoding="utf-8")
    preamble = index[: index.index(_INDEX_NAV_HEADING)]
    sections = [
        path.read_text(encoding="utf-8")
        for path in sorted(SPECS_DIR.glob("[0-9][0-9]-*.md"))
    ]
    return preamble + "".join(sections)


def _section_17_h1_row(design: str) -> str:
    """Return the single §17 ``| H1 | ... |`` decision row."""
    rows = [line for line in design.splitlines() if line.startswith("| H1 |")]
    assert len(rows) == 1, f"expected exactly one §17 H1 row, found {len(rows)}"
    return rows[0]


def test_blocked_run_row_h1_matches_report_never_repair() -> None:
    """§17 H1 must agree with §8.1: a blocked run reports leftovers, never removes them.

    The trigger (issue #42): H1 claimed a blocked prompt run ends with "no branch left
    behind", contradicting §8.1's "reports, never repairs" paragraph and docs/specs/06-configuration.md §13's
    never-delete-a-branch / never-discard-work invariant — an implementer reading only
    §17 could build branch deletion on top of it.
    """
    design = _design_md()

    h1 = _section_17_h1_row(design)

    # The contradictory claim that a blocked run cleans up after itself.
    assert "no branch left behind" not in h1
    # H1 must instead state the §8.1/§13 semantics: leftovers are reported, not removed.
    assert "reported, never removed" in h1
    # The rest of the original row is untouched by the fix.
    assert "exit 3" in h1
    assert "the author stage itself stays `succeeded`" in h1


def test_section_81_blocked_run_reports_leftovers() -> None:
    """§8.1 keeps the authoritative blocked-run wording H1 must not contradict.

    Pins the §8.1 sentence the H1 rewording was aligned with, so a future edit to
    either side that reintroduces the contradiction fails loudly here.
    """
    design = _design_md()

    # §8.1's blocked-run paragraph, somewhere under the `aidw prompt` heading.
    assert "reports," in design and "never repairs" in design
    assert "an uncommitted change under" in design
    assert "branch that appeared during the run" in design


def _section_82_block(design: str) -> str:
    """The §8.2 ``aidw implement`` block: its heading up to the §8.3 heading."""
    start = design.index("### 8.2 `aidw implement <task-prompt-path> [--pr <n>]`")
    end = design.index("### 8.3 ", start)
    return design[start:end]


def test_section_82_withholds_i6_on_an_in_scope_test_fail() -> None:
    """Q1.1: the I2 verdict gate is design, not an implementation detail.

    The gate's whole point is that a `Fail` lives in I2's *message* while the stage stays
    `SUCCEEDED`, so §8.2 must say so, name the tokens and the recorded state, and state the
    resume rule — otherwise the next reader "fixes" the block away as a dead end.
    """
    # Whitespace-flattened: the bullets are hard-wrapped, and the pinned sentences span lines.
    block = " ".join(_section_82_block(_design_md()).split())

    assert "**`I2`'s verdict withholds `I6`**" in block
    assert "Test verdict: Pass" in block
    assert "Test verdict: Fail" in block
    assert "Failing in-scope criteria:" in block
    assert "_parse_test_verdict" in block
    assert 'state.pr["test_verdict"] = "Fail"' in block
    assert 'state.pr["test_failing_criteria"]' in block
    assert "BLOCKED" in block and "exit 3" in block
    # The Resume rule sentence: repeat-stop is correct, `--from test` re-tests.
    assert "**Resume rule:**" in block
    assert "repeats the stop identically while the verdict is unchanged" in block
    assert "which is correct, not stuck" in block
    assert "`--from test`" in block
    assert "overrides §9.4's completed-stages-never-rerun rule" in block


def test_section_17_has_one_z10_row_recording_the_test_verdict_gate() -> None:
    """Q1.1: one §17 row records the gate, its fail-closed stop and its prompt-fixed choices."""
    design = _design_md()
    section = _section(design, "## 17. Resolved decisions", "## 18. Risks")

    rows = [line for line in section.splitlines() if line.startswith("| Z10 |")]
    assert len(rows) == 1, f"expected exactly one §17 Z10 row, found {len(rows)}"
    z10 = rows[0]
    # The behaviour the code implements: Fail → BLOCKED/exit 3, I6 withheld, criteria named.
    assert "Fail" in z10
    assert "BLOCKED" in z10 and "exit 3" in z10
    assert "I6" in z10 and "withholds" in z10
    assert "criteria" in z10
    assert "test_verdict" in z10
    # The prompt-fixed decisions travel with the row (Z2/Z9's precedent).
    assert "Prompt-fixed decisions" in z10
    for decision in ("(a)", "(b)", "(c)", "(d)"):
        assert decision in z10, decision


def test_section_82_documents_the_path_scoped_condition_on_i3() -> None:
    """S1.1: §8.2 states the token, the carry rule, the change set and the skip shape.

    Without the paragraph the next reader would find `I3` skipping with no design behind
    it — and would be free to "fix" the condition away, or to give the toolkit a default
    path set, which is exactly the product literal the decision forbids.
    """
    block = " ".join(_section_82_block(_design_md()).split())

    assert "**`when=WHEN_PATHS_CHANGED`**" in block
    assert "`when_paths`" in block
    assert "carried, never expanded away" in block
    assert "`_expand_static`" in block
    assert "`git.changed_paths`" in block and "`BASE_DEFAULT`" in block
    assert "`git.untracked_paths`" in block
    assert "`verification.normalise_ignore`" in block
    assert "`runner.record_skipped`" in block
    assert "`SKIP_REASON_KEY`" in block
    # The empty-default rule and the fail-closed direction are both stated.
    assert "absent or empty" in block and "**unconditional**" in block
    assert "Cannot prove" in block and "**runs** the stage" in block
    # The skip is a cost control, not a gate verdict.
    assert "cost-control skip, not a gate verdict" in block
    assert "no `state.status`/`state.resume` write" in block


def test_section_12_2_documents_the_token_and_the_stage_key() -> None:
    """S1.1: the registry/override section names both halves a repo has to know."""
    section = _section(
        _design_md(), "### 12.2 Stage registry", "### 12.3 Prompt resolution"
    )

    assert "`when=paths-changed`" in section
    assert "`when_paths`" in section
    assert "`verification.normalise_ignore`" in section
    assert "absent or empty" in section and "unconditional" in section
    # The token is one of the two the expander cannot resolve.
    assert "`evidence-green`" in section


def test_section_17_has_one_z11_row_recording_the_path_scoped_condition() -> None:
    """S1.1: one §17 row records the token, `I3`, its fail-closed edges and its choices."""
    design = _design_md()
    section = _section(design, "## 17. Resolved decisions", "## 18. Risks")

    rows = [line for line in section.splitlines() if line.startswith("| Z11 |")]
    assert len(rows) == 1, f"expected exactly one §17 Z11 row, found {len(rows)}"
    z11 = rows[0]
    assert "WHEN_PATHS_CHANGED" in z11 and "paths-changed" in z11
    assert "`I3`" in z11 and "`when_paths`" in z11
    # The principles it must not violate, and the follow-up task it must not do.
    assert "product literal" in z11
    assert "unconditional" in z11
    assert "S1.2" in z11
    assert "record_skipped" in z11
    assert "BASE_DEFAULT" in z11
    # The prompt-fixed decisions travel with the row (Z1/Z9's precedent).
    assert "Prompt-fixed decisions" in z11
    for decision in ("(a)", "(b)", "(c)", "(d)", "(e)"):
        assert decision in z11, decision
    # The touched set is named, so a later reader can find the contract tests.
    for path in (
        "aidw/stage_registry.py",
        "aidw/runner.py",
        "aidw/target_config.py",
        "aidw/workflows/implement.py",
        "docs/specs/workflow-stages.md",
        "tests/test_implement_workflow.py",
    ):
        assert path in z11, path


def test_s1_2_design_sections_and_next_free_decision_row_are_recorded() -> None:
    """S1.2: design records I4's contract without hardcoding a future Z number."""
    design = _design_md()
    block = " ".join(_section_82_block(design).split())
    assert "I4" in block and "WHEN_PATHS_CHANGED" in block
    assert "docs/architecture" in block
    assert "doctor" in block

    section = _section(design, "### 12.2 Stage registry", "### 12.3 Prompt resolution")
    assert "I4" in section and "paths-changed" in section

    decisions = _section(design, "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line) and "S1.2" in line and "I4" in line
    ]
    assert len(rows) == 1, f"expected exactly one S1.2 decision row, found {len(rows)}"


def _section_73_block(design: str) -> str:
    """The §7.3 ``Prompt rendering`` block: its heading up to the §7.4 heading."""
    start = design.index("### 7.3 Prompt rendering")
    end = design.index("### 7.4 ", start)
    return design[start:end]


def test_c1_1_section_7_3_drops_the_agents_md_append_and_keeps_conventions() -> None:
    """C1.1: §7.3 step 4 states the new default and the marker that restores the old one.

    The design is what the next reader builds from: leaving step 4 saying the root
    ``AGENTS.md`` is appended would keep the duplication C1.1 removes, and omitting the
    marker would strand a repo whose agents set ``no_context_files: true`` (§5.5) with no
    ``AGENTS.md`` at all.
    """
    # Whitespace-flattened: the step is hard-wrapped, and the pinned sentences span lines.
    block = " ".join(_section_73_block(_design_md()).split())

    # The kept half: the source Pi does not provide, appended where a prompt takes it.
    assert "`aidw/conventions.md`" in block
    # The dropped half, with its reason (§5.5) and the opt-in that restores it.
    assert "The root `AGENTS.md` is **not** appended" in block
    assert "project context at `cwd` = target root (§5.5)" in block
    assert "`append_agents_md: true`" in block
    assert "`no_context_files: true`" in block
    assert "resolved prompt path" in block
    assert "YAML boolean `true`" in block
    # The read channel is explicitly left alone, because `_gate_block` depends on it.
    assert "read_conventions_sources" in block
    assert "`CONVENTIONS_SOURCES`" in block
    assert "`aidw/workflows/prompt.py:_gate_block`" in block
    # The pre-C1.1 claim that step 4 appends both sources is gone.
    assert "root `AGENTS.md` plus optional" not in block
    assert "`AGENTS.md` plus optional `<target>/aidw/conventions.md`" not in block


def test_c1_1_decision_row_records_the_agents_md_append_split() -> None:
    """C1.1: one §17 row records the split, its marker lever and its prompt-fixed choices.

    Matched by task id + wording, never by a hardcoded ``Z`` number: the roadmap's stale
    "recorded as Z12" collides with S1.2's row, and ``aidw/conventions.md`` forbids reusing
    or renumbering an id, so the row takes the next free id and this pin must not pin it.
    """
    design = _design_md()
    decisions = _section(design, "## 17. Resolved decisions", "## 18. Risks")

    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "C1.1" in line
        and "append_agents_md" in line
    ]
    assert len(rows) == 1, f"expected exactly one C1.1 decision row, found {len(rows)}"
    row = rows[0]
    # The behaviour the code implements: AGENTS.md dropped, conventions.md kept, marker opt-in.
    assert "AGENTS.md" in row and "`aidw/conventions.md`" in row
    assert "`append_agents_md: true`" in row
    assert "§7.3" in row and "§5.5" in row
    assert "appends_target_agents_md" in row
    assert "include_agents_md" in row
    # The read channel it must not move is named, so C1.2 cannot quietly lose its source.
    assert "read_conventions_sources" in row
    assert "CONVENTIONS_SOURCES" in row
    assert "_gate_block" in row
    # The prompt-fixed decisions travel with the row (Z2/Z9/Z11's precedent).
    assert "Prompt-fixed decisions" in row
    for decision in ("(a)", "(b)", "(c)", "(d)", "(e)"):
        assert decision in row, decision
    # No §17 id is reused: every Z id appears exactly once (``aidw/conventions.md``).
    ids = re.findall(r"^\| (Z\d+) \|", decisions, re.M)
    duplicates = sorted({identifier for identifier in ids if ids.count(identifier) > 1})
    assert duplicates == [], f"reused §17 decision ids: {duplicates}"
    # And C1.1 is not S1.2's Z12 row.
    assert not row.startswith("| Z12 |")
    # The touched set is named, so a later reader can find the contract tests.
    for path in (
        "aidw/prompts.py",
        "design.md",
        "tests/test_conventions_injection.py",
        "tests/test_design_doc.py",
    ):
        assert path in row, path


def _section_81_block(design: str) -> str:
    """The §8.1 ``aidw prompt`` block: its heading up to the §8.2 heading."""
    start = design.index("### 8.1 `aidw prompt <phase> <epic> <task>`")
    end = design.index("### 8.2 ", start)
    return design[start:end]


def test_c1_2_sections_and_decision_row_record_the_gate_heading_contract() -> None:
    """C1.2: §7.3, §8.1 and one §17 row state the two headings, the declaration and the WARN.

    The row is matched by task id + wording, never by a hardcoded ``Z`` number
    (``aidw/conventions.md`` forbids reusing or renumbering an id). C1.1's injection claims
    must survive: C1.2 changes only the read channel.
    """
    design = _design_md()

    block73 = " ".join(_section_73_block(design).split())
    assert "`## Gate commands`" in block73
    assert "`gates_heading`" in block73
    # The prefix rule, not exact equality, so the suffixed canonical heading still matches.
    assert "`startswith`" in block73
    assert "GATES_HEADINGS" in block73
    assert "is_gates_like_heading" in block73
    assert "is_recognised_gates_heading" in block73
    # C1.1's split is not undone by this task.
    assert "The root `AGENTS.md` is **not** appended" in block73
    assert "`append_agents_md: true`" in block73

    block81 = " ".join(_section_81_block(design).split())
    assert "`## Gate commands`" in block81
    assert "`gates_heading`" in block81
    assert "`gates heading`" in block81
    assert "WARN" in block81 and "never a FAIL" in block81

    decisions = _section(design, "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "C1.2" in line
        and "gates_heading" in line
        and "is_recognised_gates_heading" in line
    ]
    assert len(rows) == 1, f"expected exactly one C1.2 decision row, found {len(rows)}"
    row = rows[0]
    assert "§7.3" in row and "§8.1" in row
    for decision in ("(a)", "(b)", "(c)"):
        assert decision in row, decision
    assert "Prompt-fixed decisions" in row
    # The touched set is named, so a later reader can find the contract tests.
    for path in (
        "aidw/prompts.py",
        "aidw/workflows/prompt.py",
        "aidw/doctor.py",
        "aidw/target_config.py",
        "docs/specs/target-repo-config.md",
        "docs/specs/aidw-config.schema.json",
        "tests/test_prompt_workflow.py",
        "tests/test_doctor.py",
        "tests/test_target_config.py",
        "tests/test_design_doc.py",
    ):
        assert path in row, path
    assert not row.startswith("| Z15 |")


def test_c1_3_section_7_3_and_decision_row_record_the_gate_block_injection() -> None:
    """C1.3: §7.3 gets the injection step and one §17 row records the prompt-fixed choices.

    Matched by task id + wording, never by a ``Z`` number (``aidw/conventions.md`` forbids
    reusing or renumbering an id; the next free id was ``Z17``). C1.1's and C1.2's claims
    must survive: C1.3 adds a *consumer* of the resolved block, not a second resolution.
    """
    design = _design_md()

    # Whitespace-flattened: the steps are hard-wrapped, and the pinned sentences span lines.
    block73 = " ".join(_section_73_block(design).split())
    assert "resolved gate commands" in block73
    assert "`aidw/prompts.py:GATE_PROMPTS`" in block73
    assert "`## Resolved gate commands" in block73
    # The shared resolution and its single-consumer wrapper are both named.
    assert "`aidw/prompts.py:resolved_gate_block`" in block73
    assert "`aidw/workflows/prompt.py:_gate_block`" in block73
    # The five prompts are named so a reader can check the set without reading the code.
    for basename in (
        "`impliment-task.md`",
        "`test.md`",
        "`fix-next-review-followup.md`",
        "`record-implementation-results.md`",
        "`code-review.md`",
    ):
        assert basename in block73, basename
    # The two hard guarantees: the wrapper idiom stays, no-resolution is byte-identity.
    assert "`aidw gate run <key> $SCOPE -- <command>`" in block73
    assert "byte-identically" in block73
    assert "never injects an `unavailable` note" in block73
    # C1.1's split is not undone by this task.
    assert "The root `AGENTS.md` is **not** appended" in block73
    assert "`append_agents_md: true`" in block73

    decisions = _section(design, "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "C1.3" in line
        and "GATE_PROMPTS" in line
        and "resolved_gate_block" in line
    ]
    assert len(rows) == 1, f"expected exactly one C1.3 decision row, found {len(rows)}"
    row = rows[0]
    for cited in ("docs/specs/03-gates-and-prompts.md §7.3", "docs/specs/04-workflows.md §8.2"):
        assert cited in row, cited
    assert "`inject_gate_block" in row
    assert "Prompt-fixed decisions" in row
    for decision in ("(a)", "(b)", "(c)", "(d)", "(e)", "(f)"):
        assert decision in row, decision
    # The duplication corner is decided, not left silent: the focused block is authoritative.
    assert "authoritative" in row
    # The code-review re-classification is named with its new class, not as a weaker guard.
    assert "byte-frozen" in row and "class (v)" in row
    # The touched set is named, so a later reader can find the contract tests.
    for path in (
        "aidw/prompts.py",
        "aidw/workflows/prompt.py",
        "aidw/runner.py",
        "prompts/code-review.md",
        "docs/migration/prompt-classification.md",
        "tests/test_conventions_injection.py",
        "tests/test_prompt_classification.py",
    ):
        assert path in row, path
    assert not row.startswith("| Z16 |")


def _section_83_block(design: str) -> str:
    """The §8.3 ``aidw review`` block: its heading up to the §8.4 heading."""
    start = design.index("### 8.3 `aidw review --pr <n>`")
    end = design.index("### 8.4 ", start)
    return design[start:end]


def test_section_83_review_locates_the_pr_head_worktree() -> None:
    """§8.3 and §17 K1 must state the PR-head-worktree preflight, not the old cwd test.

    The trigger: the pre-E2.6 ``current branch is the PR head`` preflight shipped in
    ``review.py`` while ``implement``/``fix`` resolved worktrees, so ``aidw run
    prompt-to-fix`` exited 4 on the review stage of every worktree run. Decision K1
    replaces it; this pins the design wording to the behaviour so the cwd-driven claim
    cannot quietly return to one side only.
    """
    design = _design_md()

    block = _section_83_block(design)
    assert "the PR head's worktree is located" in block
    assert "current branch is the PR head" not in block
    assert "`git.worktree_for_branch`" in block

    rows = [line for line in design.splitlines() if line.startswith("| K1 |")]
    assert len(rows) == 1, f"expected exactly one §17 K1 row, found {len(rows)}"
    k1 = rows[0]
    assert "exit 4" in k1
    assert "prompt-to-fix" in k1
    assert "PR-head worktree" in k1


# --------------------------------------------------------------------------- #
# The chain contract (07-C1.1): the design's pointer, its invariants, and the
# decision rows that must cite the contract's own sections
# --------------------------------------------------------------------------- #

#: The chain contract document, relative to the toolkit root. It is *named* in the design and
#: here, never added as a ``Located at:`` doc ref in a task prompt the preflight scans — that
#: is what the C1.1 roadmap entry's citation trap (a) is about.
CHAIN_CONTRACT_REL = "docs/specs/chain-contract.md"


class _ChainDecision(NamedTuple):
    """One C1.1 decision: the topic, the phrase that identifies its row, its contract section."""

    topic: str
    evidence: str
    section: str


#: One entry per decision the C1.1 Notes enumerate (~nine; the count is deliberately the
#: contract's own topics, not a floor). ``evidence`` is the phrase that must appear in exactly
#: one ``07-C1.1`` row; ``section`` is the contract-document heading that row must name. Rows
#: are matched by **task id + evidence**, never by a hardcoded ``Z`` number
#: (``aidw/conventions.md`` forbids reusing or renumbering an id).
CHAIN_DECISIONS: tuple[_ChainDecision, ...] = (
    _ChainDecision("step types and their hardcoding", "three hardcoded step types", "§3 Step types"),
    _ChainDecision("chain record and resume semantics", "chain.json", "§8 The chain record"),
    _ChainDecision(
        "typed inputs and `--set`", "`--set` is their only channel", "§4 Chain inputs and `--set`"
    ),
    _ChainDecision("tokens and the no-expressions rule", "never an expression", "§5 Tokens"),
    _ChainDecision(
        "`args:` against the workflow signature",
        "inspect.signature",
        "§4.2 `args:` are validated against the workflow signature",
    ),
    _ChainDecision(
        "precondition `on_unmet`", "on_unmet", "§6 Preconditions and `on_unmet`"
    ),
    _ChainDecision(
        "per-step gate policy and the protected gate",
        "allow_unattended_gates",
        "§7.2 Per-step gate policy",
    ),
    _ChainDecision(
        "config discovery via the pointer", "aidw.config.yaml", "§2.1 Config discovery"
    ),
    _ChainDecision(
        "schema v2 and its `chains:` gate",
        "SUPPORTED_SCHEMA_VERSION",
        "§2.2 Schema version and the `chains:` gate",
    ),
)

#: The contract's own required content (the C1.1 ``Done when`` list), as phrases the document
#: must carry. The contract is the deliverable, so its content is asserted, not assumed.
CHAIN_CONTRACT_REQUIRED: tuple[tuple[str, str], ...] = (
    ("the three step types are hardcoded", "Step types are hardcoded in AIDT"),
    ("`workflow` step", "`workflow` step"),
    ("`gate` step", "`gate` step"),
    ("`script` step", "`script` step"),
    ("`script` is never memoized", "never memoized"),
    ("token: chain inputs", "$input.<name>"),
    ("token: earlier step output", "<step>.output.<key>"),
    ("token: a built-in", "task_worktree"),
    ("tokens are never expressions", "Never an expression"),
    ("exit: a step's non-zero is passed through", "Passed through unchanged"),
    ("exit: unmet precondition is 4", "`on_unmet: fail`"),
    ("exit: a denied gate step is 3", "a denied `gate` step"),
    ("exit: `on_unmet: end` is 0", "`on_unmet` is `end`"),
    ("exit: usage/config is 2", "**2**"),
    ("`--resume`/`--from` are never forwarded", "never forwarded into a workflow"),
    ("the gate-authority rule", "allow_unattended_gates: true"),
    ("verification gates stay inside workflows", "Verification gates remain inside workflows"),
    ("the chain-record path", "chains/<chain-run-id>/chain.json"),
)

#: Seeded property sweep over the decision rows: pinned ``seed`` + ``numRuns`` (pytest only, no
#: ``hypothesis`` — AGENTS.md "Tests" — so the sample *is* the seed and there is no shrinking).
#: ``numRuns = CHAIN_CONTRACT_NUM_RUNS = len(CHAIN_DECISIONS) * len(_CHAIN_ROW_MUTATIONS)``.
CHAIN_CONTRACT_PROPERTY_SEED = 20261207
_CHAIN_ROW_MUTATIONS = ("contract-filename", "task-id")
CHAIN_CONTRACT_NUM_RUNS = len(CHAIN_DECISIONS) * len(_CHAIN_ROW_MUTATIONS)


def _chain_contract() -> str:
    path = toolkit_root() / CHAIN_CONTRACT_REL
    assert path.is_file(), f"{CHAIN_CONTRACT_REL} is missing"
    return path.read_text(encoding="utf-8")


def _section_86_block(design: str) -> str:
    """The §8.6 chain-layer block: its heading up to the §9 separator."""
    start = design.index("### 8.6 `aidw run` (the chain layer)")
    end = design.index("\n---\n", start)
    return design[start:end]


def _section_14_block(design: str) -> str:
    """The §14 CLI reference block, up to §15."""
    start = design.index("## 14. CLI reference")
    end = design.index("## 15. Testing strategy", start)
    return design[start:end]


def _c1_1_rows(design: str) -> list[str]:
    """Every §17 decision row that cites this task, phase-qualified."""
    decisions = _section(design, "## 17. Resolved decisions", "## 18. Risks")
    return [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line) and "07-C1.1" in line
    ]


def _rows_for(rows: list[str], decision: _ChainDecision) -> list[str]:
    """The rows that record one decision: the contract filename, the task id and its evidence.

    Matching on all three is what keeps the lookup off a ``Z`` number *and* off a bare ``C1.1``
    — the phase-01 conventions task legitimately uses the same unqualified task id (§17 Z15).
    """
    return [
        row
        for row in rows
        if CHAIN_CONTRACT_REL in row and "07-C1.1" in row and decision.evidence in row
    ]


def test_section_86_is_a_pointer_to_the_chain_contract() -> None:
    """07-C1.1: §8.6 points at the contract and no longer walks through the hardcoded chains.

    The old block was the walkthrough the phase inverts (`task-to-pr`/`review-and-fix`/
    `prompt-to-fix`, the `followups_published` read and the `chain complete.` line). Shrinking
    it is only honest if the replacement names the document that *is* the contract, so the
    pointer and the removal are pinned together.
    """
    block = " ".join(_section_86_block(_design_md()).split())

    # The pointer, and the two documents' split of ownership.
    assert CHAIN_CONTRACT_REL in block
    assert "docs/specs/target-repo-config.md" in block
    # The old hardcoded-chain prose is gone, not merely shortened.
    assert "followups_published" not in block
    assert "chain complete." not in block
    assert "runs `prompt` then `implement`" not in block
    assert "`aidw run prompt-to-fix <phase> <epic> <task>" not in block
    # The chain layer still adds no bookkeeping of its own.
    assert "chain holds no" in block and "worktree lock" in block


def test_section_86_keeps_the_i1_i2_and_h33_invariants() -> None:
    """07-C1.1: the three invariants survive the shrink, hand-checked from I1/I2/H3.3.

    Each was bought with a live failure, so shrinking §8.6 must not lose the constraint a
    later chain definition could otherwise re-decide: exactly one gate approved per chain
    (`approve-followups`), a nothing-published review ending the chain at exit 0, and exactly
    one roadmap tick per cycle.
    """
    block = " ".join(_section_86_block(_design_md()).split())

    # I1: exactly one approvable gate, named, with the widening lever and the deny precedence.
    assert "I1" in block and "exactly one gate a chain approves" in block
    assert "`approve-followups`" in block
    assert "--deny-gates approve-followups" in block
    assert "allow_unattended_gates: true" in block
    # I2: the graceful end, at exit 0.
    assert "I2" in block and "ends the chain at exit 0" in block
    # H3.3: the once-per-cycle tick, as the H3.1 `already` no-op rather than a second claim.
    assert "H3.3" in block and "exactly one roadmap tick per cycle" in block
    assert "`already` no-op" in block
    assert 'state.pr["roadmap_ticked"]' in block


def test_section_17_i2_row_keeps_the_graceful_end() -> None:
    """The §17 I2 row half of the pre-C1.1 §8.6 test stays valid: the marker is recorded.

    §8.6 no longer restates the mechanism (that is the contract's job), so the recorded state
    key and the failure it closes are pinned where the decision itself lives.
    """
    design = _design_md()

    rows = [line for line in design.splitlines() if line.startswith("| I2 |")]
    assert len(rows) == 1, f"expected exactly one §17 I2 row, found {len(rows)}"
    i2 = rows[0]
    assert "exit 0" in i2
    assert "followups_published" in i2
    assert "No review-follow-up parent issue found" in i2


def test_section_14_documents_the_config_driven_run_surface() -> None:
    """07-C1.1: §14's `aidw run` line is the phase exit criteria's surface, not the old one.

    The three hardcoded chain names were the CLI; the config-driven shape is `--list`, `<chain>`
    with typed `--set` inputs, and the chain-level `--resume`/`--from <step-id>`/`--dry-run`.
    """
    section = _section_14_block(_design_md())

    assert "aidw run       --list [--json]" in section
    assert "| <chain> [--set k=v ...] [--resume] [--from <step-id>] [--dry-run]" in section
    # The superseded surface is gone from the CLI reference.
    for retired in ("task-to-pr <phase> <epic> <task>", "review-and-fix --pr <n>"):
        assert retired not in section, retired
    # The exit-code list is untouched: it still reconciles with the contract's table.
    assert "Exit codes: `0` success/approved, `1` stage or gate failure, `2` usage/config error," in section
    assert "`3` workflow blocked (needs human), `4` preflight/safety refusal." in section


def test_the_chain_contract_document_covers_every_required_item() -> None:
    """07-C1.1's `Done when`: the contract states every item requirement 1 enumerates.

    The document is the deliverable, so its content is an executable contract too: a phrase
    list (three step types, the token families, the exit-code paths, the resume rule, the
    gate-authority rule, the memoization boundary) that a rewrite cannot quietly drop.
    """
    contract = _chain_contract()

    assert contract.lstrip().startswith("# Chain contract (`aidw run`)")
    missing = [
        item for item, phrase in CHAIN_CONTRACT_REQUIRED if phrase not in contract
    ]
    assert missing == [], f"{CHAIN_CONTRACT_REL} no longer states: {missing}"


def test_section_3_intro_names_the_script_step_as_the_only_cwd_declaring_type() -> None:
    """PR #199 review follow-up (issue #201): §3's intro names the one `cwd` consumer.

    The intro claimed "the two step types that run something out-of-process declare a
    `cwd`", but only the `script` step (§3.3) declares one — the `workflow` step runs its
    orchestrator in-process and the `gate` step calls `gates.decide` in-process. A C3.1
    validator built from the intro would allow or require `cwd` on a `gate` or `workflow`
    step whose execution path never reads it.
    """
    contract = _chain_contract()
    start = contract.index("## 3. Step types")
    end = contract.index("### 3.1", start)
    intro = " ".join(contract[start:end].split())

    # The corrected intro: `script` is the only step type that runs something out-of-process.
    assert "two step types" not in intro
    assert "only the step type that runs something out-of-process" in intro
    assert "`script`" in intro and "`cwd`" in intro
    # The two in-process step types are named as declaring no `cwd`, so a validator
    # implementer cannot read a second consumer into the intro.
    assert "in-process" in intro

    # The execution sections agree: §3.1 and §3.2 declare no `cwd` field.
    for begin_heading, stop_heading in (
        ("### 3.1 `workflow` step", "### 3.2 `gate` step"),
        ("### 3.2 `gate` step", "### 3.3 `script` step"),
    ):
        begin = contract.index(begin_heading)
        block = contract[begin : contract.index(stop_heading, begin)]
        assert "`cwd`" not in block, begin_heading


def test_step_type_row_lists_the_registry_key_not_the_command_spelling() -> None:
    """PR #199 review follow-up (issue #202): the step-types row lists chain-declared keys.

    The row listed the fifth workflow as `approve-followups` (the command spelling) while the
    contract's §3.1 fixes `approve` as the key a chain declares and `stage_registry.DEFAULTS`
    resolves — a reader following the row would author `workflow: approve-followups` and
    fail at load with `UnknownWorkflowError`.
    """
    design = _design_md()
    decision = next(
        d for d in CHAIN_DECISIONS if d.topic == "step types and their hardcoding"
    )
    row = _rows_for(_c1_1_rows(design), decision)[0]

    # The row names the chain-declared key, with the command only as the parenthetical.
    assert "one of `prompt`, `implement`, `review`, `fix`, `approve`" in row
    assert "`aidw approve-followups` command" in row
    assert "one of `prompt`, `implement`, `review`, `fix`, `approve-followups`" not in row
    # Cross-reference: every key the row lists resolves via `get_workflow`; the command
    # spelling is not one of them.
    for key in ("prompt", "implement", "review", "fix", "approve"):
        assert key in DEFAULTS, key
    assert "approve-followups" not in DEFAULTS


def test_chain_contract_vocabulary_uses_the_registry_key_for_approve() -> None:
    """PR #199 review follow-up (issue #202): the contract's vocabulary is executable.

    The design row is not enough: an operator copies the workflow name from the contract's
    vocabulary table.  The command is ``approve-followups``, but the registry key a chain
    declares is ``approve``; keeping those spellings distinct prevents a later validator from
    rejecting the documented fifth workflow.
    """
    contract = _chain_contract()
    start = contract.index("| **`workflow` step**")
    end = contract.index("\n\n", start)
    workflow_row = contract[start:end]

    assert "registry names `prompt`, `implement`, `review`, `fix`, `approve`" in workflow_row
    assert "the `aidw approve-followups` command" in workflow_row
    assert "registry names `prompt`, `implement`, `review`, `fix`, `approve-followups`" not in workflow_row
    assert all(name in DEFAULTS for name in ("prompt", "implement", "review", "fix", "approve"))
    assert "approve-followups" not in DEFAULTS


def test_the_contract_fixes_the_requires_entry_and_script_env_spellings() -> None:
    """07-C3.1 (docs/specs/08-decisions.md §17 Z40): the two config spellings the validator must read.

    The contract fixed the vocabulary and the issue paths but not how a ``requires:`` entry
    is written or where a ``script`` step's declared environment lives. Both are public
    config a repo types, so an implementer that guessed would ship a second spelling and a
    validator that refuses the documented one. Pinned as phrases, whitespace-flattened, so a
    rewrite cannot drop either.
    """
    contract = " ".join(_chain_contract().split())

    # `requires:` entries are mappings with one `token:` and an optional `on_unmet:`.
    assert "a list of mappings, and each entry declares exactly one token" in contract
    assert "under `token:`" in contract
    assert "`token:` is its only token key" in contract
    assert "declares no `token:`" in contract

    # The script step's declared pairs: `env:`, literal strings, never a token.
    assert "The declared pairs live under `env:`" in contract
    assert "a declared env value is **never a token**" in contract
    assert "`chains.<chain>.steps[i].env`" in contract


def test_the_contract_places_token_shape_validation_at_load_time() -> None:
    """07-C3.1 (docs/specs/08-decisions.md §17 Z40): shape is exit 2 at load; an absent value is exit 4 at run.

    §5.2's four shape rules (three forms, atomic, earlier-steps-only, never an expression)
    are worthless if the engine is what discovers a malformed token, because by then earlier
    steps have produced runs and worktrees. The seat is the validator, and the two codes are
    the contract's own.
    """
    contract = _chain_contract()
    start = contract.index("### 5.2 Resolution rules")
    end = contract.index("### 5.3", start)
    block = " ".join(contract[start:end].split())

    assert "load-time rules, not resolution rules" in block
    assert "refused at **exit 2**" in block
    assert "exit 4 is a well-formed token whose value is absent" in block


def test_z40_row_records_the_chain_schema_spellings() -> None:
    """07-C3.1: one §17 row records the spellings, matched by task id + evidence.

    Not by the ``Z`` number: ``aidw/conventions.md`` forbids reusing or renumbering an id,
    and the row is looked up the way every other decision row is (task id + the contract
    filename), so a renumber cannot silently detach the decision from its evidence.

    C3.1 adds a second row for the same task (``Z41``, the implementation), so the lookup
    is narrowed to the *spellings* row by its own evidence ("a declared env value is never
    a token", contract §3.3/§6) rather than by a row count that the implementation row
    legitimately broke.
    """
    design = _design_md()
    decisions = _section(design, "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "07-C3.1" in line
        and CHAIN_CONTRACT_REL in line
        and "never a token" in line
    ]
    assert len(rows) == 1, f"expected exactly one 07-C3.1 spellings row, found {len(rows)}"
    row = rows[0]
    assert "`token:`" in row
    assert "`env:`" in row
    assert "never a token" in row
    assert "load-time" in row


def test_each_chain_step_type_has_execution_record_and_failure_contract() -> None:
    """The C1.1 contract must describe all three observable parts of every step type.

    The broad vocabulary pin above prevents whole requirements disappearing, while these
    section-scoped checks prevent a rewrite from leaving a type name present but dropping its
    execution, record, or failure semantics.
    """
    contract = _chain_contract()
    sections = (
        ("### 3.1 `workflow` step", "### 3.2 `gate` step"),
        ("### 3.2 `gate` step", "### 3.3 `script` step"),
        ("### 3.3 `script` step", "### 3.4 What a step type is not"),
    )
    for start_heading, end_heading in sections:
        start = contract.index(start_heading)
        end = contract.index(end_heading, start)
        block = contract[start:end]
        for label in ("**Execution model.**", "**Record.**", "**Failure semantics.**"):
            assert label in block, (start_heading, label)


def test_each_c1_1_decision_has_exactly_one_row_naming_its_contract_section() -> None:
    """07-C1.1: one §17 row per decision, each naming the document and its own section.

    Matched by task id + the contract filename + the decision's evidence, never by a hardcoded
    ``Z`` number (``aidw/conventions.md`` forbids reusing or renumbering an id, and ``C1.1``
    alone collides with phase 01's §17 Z15).
    """
    design = _design_md()
    rows = _c1_1_rows(design)

    matched: list[str] = []
    for decision in CHAIN_DECISIONS:
        found = _rows_for(rows, decision)
        assert len(found) == 1, (
            f"expected exactly one 07-C1.1 row for {decision.topic!r}, found {len(found)}"
        )
        row = found[0]
        assert decision.section in row, (decision.topic, decision.section)
        assert re.search(rf"{re.escape(CHAIN_CONTRACT_REL)}`? §\d", row), decision.topic
        matched.append(row)

    # One row per decision: no topic shares a row, and no row answers two topics.
    assert len(matched) == len(CHAIN_DECISIONS)
    assert len(set(matched)) == len(CHAIN_DECISIONS)

    # Every row is a distinct §17 id, appended and never reused.
    decisions = _section(design, "## 17. Resolved decisions", "## 18. Risks")
    ids = re.findall(r"^\| (Z\d+) \|", decisions, re.M)
    duplicates = sorted({identifier for identifier in ids if ids.count(identifier) > 1})
    assert duplicates == [], f"reused §17 decision ids: {duplicates}"


def test_every_cited_contract_section_resolves_to_a_heading() -> None:
    """07-C1.1: a row's contract citation is not allowed to dangle.

    Fail-closed cross-reference: each pinned section number must exist as a heading in the
    contract document, so renaming or renumbering a contract section fails here instead of
    leaving §17 pointing at a section that no longer says what the row claims.
    """
    contract = _chain_contract()
    headings = {
        match.group(1): match.group(2).strip()
        for match in re.finditer(r"^#{2,3} (\d+(?:\.\d+)?)\.? (.*)$", contract, re.M)
    }

    for decision in CHAIN_DECISIONS:
        number = re.search(r"§(\d+(?:\.\d+)?)", decision.section)
        assert number, decision.section
        assert number.group(1) in headings, (
            f"{decision.topic}: {CHAIN_CONTRACT_REL} has no section {number.group(1)}"
        )
        # The row's title fragment is the heading's title, so the citation names the section
        # and not merely a number that happens to exist. Backticks are stripped on both sides
        # because a heading titles a config key as ``\`chains:\``` and a row cites it the same.
        title = decision.section.split(" ", 1)[1]
        heading = headings[number.group(1)]
        assert title.replace("`", "") in heading.replace("`", ""), (
            decision.topic,
            title,
            heading,
        )


def test_property_every_lost_contract_citation_is_detected() -> None:
    """Sweep over the decision rows (``seed``, ``numRuns = CHAIN_CONTRACT_NUM_RUNS``).

    For every decision, the shipped rows yield exactly one match; the same rows with the
    contract filename — or the task id — removed yield none. That makes the one-row pin
    non-vacuous in both directions: it is the row's content that satisfies it, not a matcher
    that accepts anything.
    """
    rng = random.Random(CHAIN_CONTRACT_PROPERTY_SEED)
    rows = _c1_1_rows(_design_md())
    assert CHAIN_CONTRACT_NUM_RUNS == len(CHAIN_DECISIONS) * len(_CHAIN_ROW_MUTATIONS)

    for decision in CHAIN_DECISIONS:
        shipped = _rows_for(rows, decision)
        assert len(shipped) == 1, decision.topic
        row = shipped[0]

        # The seed fixes the sweep order, so a failure reproduces exactly; the sample is the
        # seed (no hypothesis), so there is no shrinking to hide behind.
        mutations = list(_CHAIN_ROW_MUTATIONS)
        rng.shuffle(mutations)
        for mutation in mutations:
            if mutation == "contract-filename":
                mutated = row.replace(CHAIN_CONTRACT_REL, "another-document.md")
            else:
                mutated = row.replace("07-C1.1", "some-other-task")
            # The mutation is applied to *this* decision's row only; the rest stay as shipped.
            candidate = [mutated if other is row else other for other in rows]
            assert _rows_for(candidate, decision) == [], (decision.topic, mutation)


def _section_84_block(design: str) -> str:
    """The §8.4 ``aidw fix`` block: its heading up to the §8.5 heading."""
    start = design.index("### 8.4 `aidw fix --pr <n>`")
    end = design.index("### 8.5 ", start)
    return design[start:end]


def test_section_84_fix_publishes_its_own_work() -> None:
    """05-P1.1: the "no stage of `fix` commits" claim is reversed, not left contradicting.

    The reversal is the whole point of the task: `F1` closes each issue as `Status: fixed`,
    so a `fix` run that never committed reported work done that never reached the PR. The
    design must name the new stage, its position and its four-case no-op boundary, and must
    no longer assert that no stage of `fix` commits.
    """
    design = _design_md()

    block = _section_84_block(design)
    assert "→ F5 commit-and-push" in block
    assert "`F5 commit-and-push`" in block
    # The reversed sentence, and the §13 claim it leaned on.
    assert "no stage of `fix` commits" not in block
    assert "The edit stays **uncommitted**" not in block
    # The contract the code implements: convergence-triggered, not green-gated; verified
    # remote head; skipped no-ops; fail-closed fourth case.
    assert "convergence" in block
    assert 'state.pr["head_sha"]' in block
    assert 'state.pr["commit_skip_reason"]' in block
    assert 'git.rev_parse(worktree, "origin/<branch>")' in block
    assert "[A1, I7, F5]" in block


def test_section_13_names_both_owners_of_the_documented_git_add_all() -> None:
    """05-P1.1: the broad `git add -A` has two owners — `I6 pr` and `F5` — both agent-run."""
    design = _design_md()
    section = _section(design, "## 13. Git and GitHub safety", "## 14. CLI reference")

    assert "git add -A" in section
    assert "`I6 pr`" in section
    assert "`F5 commit-and-push`" in section
    assert "`pr-publisher` agent" in section
    assert "not by Python" in section
    # The preserving-unrelated-work rule survives the widening.
    assert "preserves unrelated user changes" in section


def test_section_17_has_one_z9_row_recording_the_reversal() -> None:
    """05-P1.1: one row, not two — the reversal and P1.2's close-after-push ordering."""
    design = _design_md()
    section = _section(design, "## 17. Resolved decisions", "## 18. Risks")

    rows = [line for line in section.splitlines() if line.startswith("| Z9 |")]
    assert len(rows) == 1, f"expected exactly one §17 Z9 row, found {len(rows)}"
    z9 = rows[0]
    assert "F5" in z9 and "commit-and-push" in z9
    assert "reverses" in z9
    assert "P1.2" in z9
    # The prompt-fixed decisions travel with the row (Z2's precedent).
    assert "Prompt-fixed decisions" in z9
    for decision in ("(D1)", "(D2)", "(D3)", "(D4)", "(D5)", "(D6)", "(D7)", "(D8)", "(D9)", "(D10)"):
        assert decision in z9, decision


def test_section_17_z9_row_records_the_close_after_push_as_implemented() -> None:
    """05-P1.2: the close-after-push half is appended to the **same** Z9 row.

    The row exists because one reversal (no stage of `fix` committed) has one close:
    ordering the close behind the new push. A second row would split that decision, so the
    pin is that Z9 alone carries P1.2's prompt-fixed decisions — and that they are recorded
    as implemented, not as a plan.
    """
    section = _section(_design_md(), "## 17. Resolved decisions", "## 18. Risks")

    rows = [line for line in section.splitlines() if line.startswith("| Z9 |")]
    assert len(rows) == 1, f"expected exactly one §17 Z9 row, found {len(rows)}"
    z9 = rows[0]
    assert "P1.2's prompt-fixed decisions" in z9
    for decision in ("(P1.2a)", "(P1.2b)", "(P1.2c)", "(P1.2d)", "(P1.2e)", "(P1.2f)"):
        assert decision in z9, decision
    # The four facts the code implements, named in the row that records them.
    assert "review_followup.py close" in z9
    assert "{closing_body}" in z9
    assert "head_sha" in z9
    assert "no verified push" in z9
    assert "agents/fixer/AGENTS.md" in z9


def test_section_84_documents_the_deferred_close() -> None:
    """05-P1.2: §8.4 says when the close happens, and that F1 no longer does it.

    Without this the design would still read as "F1 closes the issue in-stage" — the exact
    sentence P1.2 removes — and case 4 of D3's table would keep claiming P1.2 fixes it
    "later".
    """
    block = _section_84_block(_design_md())

    assert "The deferred close" in block
    assert "review_followup.py close" in block
    # 05-B1.1 made the body per issue: the rendered variable is the `iter{N}` directory.
    assert "{closing_bodies}" in block
    assert "closing-body-{issue}.md" in block
    # The ordering rule, and the flag that it is no longer a future change.
    assert "only **after** `F5` has pushed" in block
    assert "unrepresentable later" not in block
    # The fixer no longer posts the marker or closes in-stage.
    assert "`F1` no longer posts the marker and no longer closes in-stage" in block


def test_section_18_row_is_no_longer_contradictory() -> None:
    """05-P1.1: the risk row is resolved with the F5 boundary, not left asserting the old rule."""
    design = _design_md()
    risks = _section(design, "## 18. Risks", "## 19. Acceptance criteria")

    rows = [
        line
        for line in risks.splitlines()
        if line.startswith("| The fix-loop prompts leave their changes uncommitted")
    ]
    assert len(rows) == 1, f"expected exactly one §18 risk row, found {len(rows)}"
    row = rows[0]
    assert "Resolved" in row
    assert "F5" in row and "commit-and-push" in row
    # The old claim ("AIDT never commits") must be gone from the row's status/notes.
    assert "AIDT never commits" not in row
    assert "Not AIDT's to fix" not in row


def _section(design: str, heading: str, next_heading: str) -> str:
    """Return one design section, excluding the following section."""
    start = design.index(heading)
    end = design.index(next_heading, start)
    return design[start:end]


def test_header_does_not_couple_the_toolkit_to_a_product_repo() -> None:
    """Historical provenance is allowed; ownership/coupling claims are not."""
    design = _design_md()
    header = design[: design.index("## 1. Purpose and scope")]
    assert not re.search(
        r"(?:toolkit|AIDT).*?(?:lives inside|is part of|belongs to).*?repo",
        header,
        re.IGNORECASE | re.DOTALL,
    )


def test_section_1_names_the_two_roots_workspace_and_state_root() -> None:
    """§1 must make target selection and the four path concepts unambiguous."""
    design = _design_md()
    section = _section(design, "## 1. Purpose and scope", "## 2. Concepts")
    for phrase in (
        "Toolkit root",
        "Target repo root",
        "Workspace root",
        "State root",
        "--repo <path>",
        "$AIDW_REPO",
        "TargetRepo.resolve",
    ):
        assert phrase in section


def test_design_has_no_legacy_root_or_prompt_source_markers() -> None:
    """E9.1 stale-marker sweep: the design must describe the extracted toolkit."""
    design = _design_md()
    forbidden = (
        "Scope: ./aidt",
        "./aidt",
        "aidt/runs/",
        "aidt/prompts/",
        "aidt/tests/",
        "aidt/agent-configs",
        "aidt/aidt.toml",
        "aidt/.env",
        ".pi/prompts/",
        "03 E2 E2.9",
    )
    assert not [marker for marker in forbidden if marker in design]

    non_goals = _section(design, "### 1.3 Non-goals", "## 2. Concepts")
    assert not re.search(r"worktree", non_goals, re.IGNORECASE)


def test_implement_chain_documentation_is_rebased_to_i9() -> None:
    """X1.2: the current design must not advertise the pre-guide chain.

    The implementation contract adds a retained core stage, so the high-level workflow
    inventory, the stage-registry contract, and the acceptance section must all describe
    the same nine-stage chain. Historical task prompts are intentionally out of scope;
    these are the live sections operators use to understand the current toolkit.
    """
    design = _design_md()

    purpose = _section(design, "## 1. Purpose and scope", "### 1.1 Two roots")
    registry = _section(design, "### 12.2 Stage registry", "### 12.3 Prompt resolution")
    acceptance = design[design.index("## 19. Acceptance criteria") :]

    assert "I1–I9" in purpose
    assert "I1–I8" not in purpose
    assert "I1`–`I9" in registry
    assert "I1`–`I8" not in registry
    assert "I1–I9" in acceptance
    assert "I1–I8" not in acceptance


def test_section_3_uses_the_extracted_fixture_layout() -> None:
    """§3 must use the authoritative top-level fixture path from EXTRACTION §3.12."""
    design = _design_md()
    section = _section(design, "## 3. Repository layout", "### 3.1 Two distinct path types")

    for path in (
        "aidw/",
        "prompts/",
        "agent-configs/",
        "agents/",
        "docs/",
        "tests/",
        "fixtures/target-repo/",
        "design.md",
        "README.md",
        "pyproject.toml",
    ):
        assert path in section, f"missing layout entry: {path}"
    assert "tests/fixtures/target-repo/" not in section
    assert "ToolkitPaths" in section and "TargetRepo" in section
    assert "never interchangeable" in section
    assert "R8" in section and "Nothing generated" in section
    assert "inside the **toolkit** repo" in section
    assert "inside a **target** repo" in section


def test_section_91_matches_the_extraction_state_and_lock_layout() -> None:
    """§9.1 must preserve D18's run directory and branch lock contract."""
    design = _design_md()
    section = _section(design, "### 9.1 Layout", "### 9.2 `state.json` (schema)")

    assert "<state root>/<repo-slug>/runs/<run-id>/" in section
    assert "locks/<branch>.lock" in section
    assert "<worktree>-<digest>.lock" not in section
    assert "never in a working tree" in section


def test_section_91_tree_locks_child_is_branch_lock() -> None:
    """Regression (issue #130): the §9.1 tree child of `locks/` is `<branch>.lock`.

    The trigger: the tree rendered the lock as ``└── locks/<branch>.lock`` *under*
    ``└── locks/``, so a reader resolving the literal read
    ``<state root>/<repo-slug>/locks/locks/<branch>.lock`` — one `locks/` level deeper
    than the prose above the tree and EXTRACTION.md §3.10, and a path `aidw/lock.py`
    (`locks_dir()` + `lock_filename()`) never writes.
    """
    design = _design_md()
    section = _section(design, "### 9.1 Layout", "### 9.2 `state.json` (schema)")

    tree_start = section.index("```text\n") + len("```text\n")
    tree = section[tree_start : section.index("\n```", tree_start)]

    # `locks/` is a single level; its child is the lock file itself, not another `locks/`.
    assert "└── locks/\n    └── <branch>.lock" in tree
    assert "locks/<branch>.lock" not in tree


def test_section_92_records_config_identity_fields() -> None:
    """The state example must reconcile D10/P1 identity fields with the schema."""
    design = _design_md()
    section = _section(design, "### 9.2 `state.json` (schema)", "### 9.3 Stage reporting")
    for field in ("toolkit_version", "config_schema_version", "config_hash"):
        assert f'"{field}"' in section


def test_contract_links_are_existing_cross_references() -> None:
    """E9.1 links shipped contracts instead of creating a second schema copy."""
    root = toolkit_root()
    design = _design_md()
    linked = (
        "docs/specs/target-repo-config.md",
        "docs/specs/roadmap-format.md",
        "docs/releasing.md",
        "docs/specs/aidw-config.schema.json",
        "docs/migration/EXTRACTION.md",
        CHAIN_CONTRACT_REL,
    )
    for relative in linked:
        assert relative in design
        assert (root / relative).is_file(), relative

    section = _section(design, "### 12.1 The resolved target config", "### 12.2 Stage registry")
    assert "provenance" in section
    assert "docs/specs/target-repo-config.md" in section
    assert "docs/specs/aidw-config.schema.json" in section
    assert "no loader exists yet" not in section.lower()


def test_section_12_describes_stage_and_prompt_contracts() -> None:
    """D12–D14 stay config-driven and preserve prompt precedence."""
    design = _design_md()
    stages = _section(design, "### 12.2 Stage registry", "### 12.3 Prompt resolution")
    prompts = _section(design, "### 12.3 Prompt resolution", "### 12.4 Environment")
    for phrase in ("Core stages", "Repo-optional stages", "Repo-added stages", "parallel_groups"):
        assert phrase in stages
    for phrase in (
        "explicit `prompt:`",
        "<target>/aidw/prompts/",
        "toolkit default",
        "explicit path does **not** fall through",
    ):
        assert phrase in prompts


def test_section_72_documents_the_frozen_contract_at_the_wrapper_boundary() -> None:
    """D5 must name config defaults, exact matching, and the E6.3 guard."""
    design = _design_md()
    section = _section(design, "### 7.2 Frozen GitHub contracts", "### 7.3 Prompt rendering")
    for phrase in (
        "github.markers",
        "github.labels",
        "defaults are today's literals",
        "exact string match",
        "strict `==`",
        "No whitespace",
        "normalisation",
        "case folding",
        "EXTRACTION.md §3.9",
        "tests/test_baseline_verbatim_golden.py",
        "aidw/github.py",
    ):
        assert phrase in section, f"missing frozen-contract evidence: {phrase}"


def test_section_125_documents_distribution_and_compatibility_boundary() -> None:
    """D9/D10 must point operators to installation, pins, and the release contract."""
    design = _design_md()
    section = _section(design, "### 12.5 Distribution", "## 13. Git and GitHub safety")
    for phrase in (
        "uv tool install",
        "uvx --from",
        "toolkit_version",
        "aidw.target_config.check_compatibility",
        "docs/releasing.md",
    ):
        assert phrase in section


def test_late_sections_are_post_extraction_and_use_current_test_paths() -> None:
    """§15–§19 must not reintroduce the removed self-contained subtree model."""
    design = _design_md()
    testing = _section(design, "## 15. Testing strategy", "## 16. Build state")
    build = _section(design, "## 16. Build state", "## 17. Resolved decisions")
    risks = _section(design, "## 18. Risks", "## 19. Acceptance criteria")
    acceptance = design[design.index("## 19. Acceptance criteria") :]

    assert 'testpaths = ["tests", "prompts/scripts/review-followup/tests"]' in testing
    assert "current state" in build
    assert "aidt/" not in risks and ".pi/prompts/" not in risks
    assert "03 E2 E2.9" not in acceptance
    assert "aidt/tests/" not in acceptance


def test_w12_dry_run_decision_and_acceptance_wording_are_recorded() -> None:
    """W1.2: the design records one uniform no-run rule and its acceptance wording."""
    design = _design_md()
    decisions = _section(design, "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if line.startswith("|") and "05-W1.2" in line and "dry-run" in line
    ]
    assert len(rows) == 1
    assert "not resumable" in rows[0]
    assert "no run" in rows[0]

    acceptance = design[design.index("## 19. Acceptance criteria") :]
    criteria = acceptance.splitlines()
    starts = [
        index
        for index, line in enumerate(criteria)
        if re.match(r"^(?:8|9|10)\. ", line)
    ]
    assert len(starts) == 3
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(criteria)
        assert "no run state" in " ".join(criteria[start:end])


def test_section_17_keeps_rewritten_extraction_decisions_traceable() -> None:
    """D1–D24 and R1–R18 must remain findable in the design-of-record section."""
    design = _design_md()
    section = _section(design, "## 17. Resolved decisions", "## 18. Risks")
    missing = [
        identifier
        for prefix, count in (("D", 24), ("R", 18))
        for identifier in (f"{prefix}{number}" for number in range(1, count + 1))
        if not re.search(rf"(?<![A-Za-z0-9]){identifier}(?![A-Za-z0-9])", section)
    ]
    assert not missing, f"missing extraction decision trail: {missing}"

    rows = {line.split("|", 2)[1].strip(): line for line in section.splitlines() if line.startswith("| ")}
    assert "target repo root" in rows["D4"]
    assert "D19" in rows["D4"]
    assert "D20" in rows["E4"]
    assert "D19" in rows["F6"]

    stale_rows = (
        "| D4 | Pi cwd = Mythical Forge root. |",
        "| E4 | Safety refusals enforced; no worktrees in v1. |",
        "| F3 | aidt/runs/<run-id>/ artifacts, gitignored. |",
        "| F5 | `pytest` locally; not part of the product's pnpm CI. |",
        "| F6 | Auto-detect repo root from any cwd; absolute paths internally. |",
    )
    assert not [row for row in stale_rows if row in section]


def test_g11_section_81_states_the_kind_contract_and_the_two_stops() -> None:
    """G1.1: §8.1 carries the `Kind:` contract, the re-read rule and both fail-closed stops.

    Without it the next reader would find a `spec-gap` blocking a run with no design behind
    it, and would be free to "fix" the loop back to handing spec gaps to the task-fixer.
    """
    block = " ".join(_section_81_block(_design_md()).split())

    assert "`Kind:`" in block
    assert "`spec-gap`" in block and "`prompt-gap`" in block
    assert "only the cited spec or roadmap can close" in block
    assert "fixable by editing the prompt" in block
    # Both stops: exit 3, surfaced findings, prompt uncommitted, and their mechanisms.
    assert "BLOCKED" in block and "exit 3" in block
    assert "mechanism `spec-gap`" in block
    assert "mechanism `unclassified`" in block
    assert "no fix stage or reconcile" in block
    assert "wins over an `Approve` or `Blocked` verdict" in block
    assert "never acted on even in part" in block
    # The parser/enforcement split and the unchanged manifest shape are both stated.
    assert "`to_manifest_entry`" in block
    assert "`_finding_text_block`" in block
    assert "§8.3's code-review findings carry none" in block
    # W1's resume rule is keyed on `review-loop`, so the new mechanisms must not be it.
    assert "**not** `review-loop`" in block
    assert "refuses the block instead of offering a fix cycle" in block
    # G1.1 req 7's re-read rule is design, not only prompt copy.
    assert "re-read the previously flagged material in full" in block
    assert "diff-only re-read" in block


def test_g11_decision_row_records_the_classification_contract() -> None:
    """G1.1: exactly one §17 row records the task, its files and its prompt-fixed choices.

    Matched by task id + wording, never by a ``Z`` number: the roadmap's "recorded as Z13"
    is stale (``Z13`` is 05-S1.2's roadmap-ownership row) and ``aidw/conventions.md`` forbids
    reusing or renumbering an id, so this pin must not pin the number.
    """
    decisions = _section(_design_md(), "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "G1.1" in line
        and "unclassified" in line
        and "spec-gap" in line
    ]
    assert len(rows) == 1, f"expected exactly one G1.1 decision row, found {len(rows)}"
    row = rows[0]
    # The behaviour the code implements, on both sides of the parser/enforcement split.
    assert "`Kind:`" in row
    assert "`prompt-gap`" in row
    assert "`ParsedFinding.kind`" in row
    assert "`KIND_MAP`" in row
    assert "`_finding_text_block`" in row
    assert "`partition_findings`" in row
    assert "`STRING_FIELDS`" in row
    # The stale-id correction and the conventions rule travel with the row.
    assert "Z13" in row
    assert "`aidw/conventions.md`" in row
    assert "`Z18`" in row
    # The prompt-fixed decisions travel with the row (Z2/Z9/Z11's precedent).
    assert "Prompt-fixed decisions" in row
    for decision in ("(a)", "(b)", "(c)", "(d)"):
        assert decision in row, decision
    # The spec sections and the touched set are named, so the contract tests are findable.
    assert "§§8.1, 8.3" in row
    for path in (
        "prompts/task-review.md",
        "agents/task-reviewer/AGENTS.md",
        "aidw/findings.py",
        "aidw/workflows/prompt.py",
        "docs/migration/prompt-classification.md",
        "tests/test_findings.py",
        "tests/test_prompt_workflow.py",
        "tests/test_design_doc.py",
        "tests/test_prompt_classification.py",
    ):
        assert path in row, path
    # No §17 id is reused.
    ids = re.findall(r"^\| (Z\d+) \|", decisions, re.M)
    duplicates = sorted({identifier for identifier in ids if ids.count(identifier) > 1})
    assert duplicates == [], f"reused §17 decision ids: {duplicates}"
    assert not row.startswith("| Z13 |")


def test_g12_section_81_states_the_cited_spec_preflight() -> None:
    """G1.2: §8.1 documents the preflight's position, gap rule, exit code and backstop.

    The preflight is behaviour a later reader can only know from the design: without it,
    the exit-3 refusal would look like a bug beside §14's exit-4 preflight refusals, and
    the canonical (non-string) section comparison would be "simplified" back into a broken
    exact match.
    """
    block = " ".join(_section_81_block(_design_md()).split())

    # The stage diagram's `preflight (...)` line carries it, in execution order.
    assert "refuse on a cited spec section that is missing, unlocatable or empty" in block
    # The bullet: position, gap rule, cost, exit code and the author-side backstop.
    assert "cited spec section" in block
    assert "before `P1`" in block
    assert "exit 3" in block
    assert "non-empty" in block
    assert "semantic backstop" in block
    assert "spends no Pi invocation" in block
    assert "roadmap-format.md §8" in block
    assert "canonically" in block
    assert "leading zeros ignored" in block
    assert "L1.2" in block
    assert "--dry-run" in block and "never refuses" in block


def test_g12_decision_row_records_the_cited_spec_preflight() -> None:
    """G1.2: exactly one §17 row records the task, its files and its prompt-fixed choices.

    Matched by task id + wording, never by a ``Z`` number: ``aidw/conventions.md`` forbids
    reusing or renumbering an id, so this pin must not pin the number.
    """
    decisions = _section(_design_md(), "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "G1.2" in line
        and "spec section" in line
        and "exit 3" in line
    ]
    assert len(rows) == 1, f"expected exactly one G1.2 decision row, found {len(rows)}"
    row = rows[0]
    # The behaviour the code implements, on both sides of the shared enumerator.
    assert "`_spec_feasibility_gaps`" in row
    assert "`_cited_specs`" in row
    assert "`_render_cited_specs`" in row
    assert "`D<nn>`" in row
    assert "empty" in row
    # The prompt-fixed decisions travel with the row (Z2/Z9/Z11's precedent).
    assert "Prompt-fixed decisions" in row
    for decision in ("(a)", "(b)", "(c)", "(d)"):
        assert decision in row, decision
    assert "not 2 or 4" in row
    assert "roadmap-format.md §10" in row
    assert "`not takeover`" in row
    assert "§17 Z14" in row
    # The spec sections and the touched set are named, so the contract tests are findable.
    for cited in (
        "docs/specs/04-workflows.md §8.1",
        "docs/specs/06-configuration.md §14",
        "docs/specs/08-decisions.md §17",
    ):
        assert cited in row, cited
    for path in (
        "aidw/workflows/prompt.py",
        "tests/test_prompt_workflow.py",
        "tests/test_design_doc.py",
    ):
        assert path in row, path
    # The fixture re-baseline travels with the row (no citation was stripped).
    assert "`READ_PATH_FILES`" in row
    # No §17 id is reused, and the appended id is a fresh one.
    ids = re.findall(r"^\| (Z\d+) \|", decisions, re.M)
    duplicates = sorted({identifier for identifier in ids if ids.count(identifier) > 1})
    assert duplicates == [], f"reused §17 decision ids: {duplicates}"


def test_b11_section_84_states_the_bounded_batch_and_not_one_fix_per_iteration() -> None:
    """05-B1.1: §8.4's loop is a bounded batch, with one F2/F3 over the batch.

    The reversed sentences are pinned as *absent*, because leaving them would have the
    design claim a contract the code no longer keeps (and the per-child cost model that
    motivated the task).
    """
    block = " ".join(_section_84_block(_design_md()).split())

    assert "--fix-batch" in block
    assert "One bounded batch of fixes per iteration" in block
    assert "default 3" in block
    assert "`F2`/`F3` run **once** over the batch's combined change set" in block
    assert "never by counting" in block
    assert "one entry per batch **issue**" in block
    # The reversed prose must be gone, including the per-iteration diagram line.
    assert "One fix per iteration" not in block
    assert "per available approved child issue (serial, one at a time)" not in block
    # The deferred-close contract it must NOT change is still stated.
    assert "never a batch and never a re-derived count" in block
    assert "The workflow — never the agent — creates `artifacts/iter{N}/` before `F1`" in block


def test_b11_decision_row_records_the_batch_and_the_stale_z14() -> None:
    """05-B1.1: exactly one §17 row, appended under the next free id.

    Matched by task id + wording, never by a ``Z`` number (``aidw/conventions.md`` forbids
    reusing or renumbering an id), and the row records that the roadmap's "Z14" was stale.
    """
    decisions = _section(_design_md(), "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "05-B1.1" in line
        and "--fix-batch" in line
    ]
    assert len(rows) == 1, f"expected exactly one 05-B1.1 decision row, found {len(rows)}"
    row = rows[0]
    # The behaviour the code implements.
    assert "`select_available(children, limit)`" in row
    assert "`{closing_bodies}`" in row
    assert "`closing-body-{issue}.md`" in row
    assert "one entry per batch issue" in row
    assert "one `close` call per entry" in row
    assert "iterations" in row
    # The prompt-fixed decisions travel with the row (Z2/Z9/Z11's precedent).
    assert "Prompt-fixed decisions" in row
    for decision in ("(a)", "(b)", "(c)", "(d)", "(e)"):
        assert decision in row, decision
    # The stale id is recorded, not reused.
    assert "`Z14`" in row and "stale" in row
    assert "next free id" in row
    # The touched set is named, so the contract tests are findable.
    for path in (
        "aidw/workflows/fix.py",
        "aidw/cli.py",
        "aidw/github.py",
        "aidw/stage_registry.py",
        "prompts/fix-next-review-followup.md",
        "prompts/scripts/review-followup/logic.py",
        "docs/specs/workflow-stages.md",
        "tests/test_fix_workflow.py",
        "prompts/scripts/review-followup/tests/test_logic.py",
    ):
        assert path in row, path


def _section_55_block(design: str) -> str:
    """The §5.5 ``System prompt and context files`` block: its heading up to §6."""
    start = design.index("### 5.5 System prompt and context files")
    end = design.index("## 6. Human-in-the-loop gates", start)
    return design[start:end]


def test_o1_1_section_5_5_states_the_blocked_bash_hard_deny_contract() -> None:
    """05-O1.1: §5.5 states the contract every shipped agent context file now carries.

    The guidance lives in ``agents/*/AGENTS.md`` because prompt text alone does not override
    an agent file's hard rules (§17 Z9/Z20); leaving the contract out of §5.5 would let the
    next reader "tidy" the sections away as stage-prompt business.
    """
    # Whitespace-flattened: the bullet is hard-wrapped, and the pinned sentences span lines.
    block = " ".join(_section_55_block(_design_md()).split())
    lowered = block.lower()

    assert "`agents/*/AGENTS.md`" in block
    # The verbatim tool result, quoted so the agent can match the block it sees.
    assert "Blocked bash command with unapproved operations" in block
    # The three behaviours, not a paraphrase that drops one.
    assert "hard deny" in lowered
    assert "not retryable" in lowered
    assert "does not retry" in lowered
    assert "cosmetic variant" in lowered
    assert "naming the denied command" in lowered
    # Why it lives in the agent files rather than a stage prompt.
    assert "does not reliably override" in lowered
    assert "§17 Z9/Z20" in block
    assert "tests/test_agent_guidance_neutrality.py" in block


def test_o1_1_decision_row_records_the_blocked_bash_guidance() -> None:
    """05-O1.1: exactly one §17 row, matched by task id and wording, never by ``Z`` number.

    The row is appended under the next free id (``aidw/conventions.md`` forbids reusing or
    renumbering an id), so this pin must survive a future renumbering and fail on a second
    row or a dropped prompt-fixed decision.
    """
    decisions = _section(_design_md(), "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "05-O1.1" in line
        and "Blocked bash command with unapproved operations" in line
    ]
    assert len(rows) == 1, f"expected exactly one 05-O1.1 decision row, found {len(rows)}"
    row = rows[0]
    # The behaviour the files and §5.5 implement.
    assert "`agents/*/AGENTS.md`" in row
    assert "hard deny" in row
    assert "cosmetic variant" in row
    assert "naming the denied command" in row
    assert "next free id" in row
    # The prompt-fixed decisions travel with the row (Z2/Z9/Z11's precedent).
    assert "Prompt-fixed decisions" in row
    for decision in ("(a)", "(b)", "(c)", "(d)", "(e)"):
        assert decision in row, decision
    # No §17 id is reused: every Z id appears exactly once (``aidw/conventions.md``).
    ids = re.findall(r"^\| (Z\d+) \|", decisions, re.M)
    duplicates = sorted({identifier for identifier in ids if ids.count(identifier) > 1})
    assert duplicates == [], f"reused §17 decision ids: {duplicates}"
    # The touched set is named, so the contract tests are findable.
    for path in (
        "design.md",
        "tests/test_agent_guidance_neutrality.py",
        "tests/test_design_doc.py",
    ):
        assert path in row, path


def test_g13_section_81_states_the_specs_dir_resolution() -> None:
    """G1.3: §8.1 states the document mode, its canonical comparison and the window rule.

    Without it a later reader would restore the "section `N` of `design.md`" assumption
    and make a repo whose specs are one document per design number unauthorable again.
    """
    block = " ".join(_section_81_block(_design_md()).split())

    assert "`paths.specs_dir`" in block
    assert "flat scan, no recursion" in block
    assert "canonically" in block
    assert "`Design 04` ≡ `Design 4 - …`" in block
    assert "`Design 20` never matches `Design 20.1 - …`" in block
    assert "zero or several candidates" in block
    assert "never a fallback to a root `design.md`" in block
    assert "own window" in block
    assert "`(document, section)` pair" in block
    assert "exist and be non-empty" in block
    assert "`§5.3A`" in block and "parent `5.3` only" in block
    assert "lettered-form gap" in block
    assert "byte-identically" in block
    # The remedy line is design, not only the error's copy.
    assert "remedy line" in block


def test_g13_section_12_1_states_specs_dir_is_neither_a_read_path_nor_a_target() -> None:
    """G1.3: §12.1 classifies the key, so a later reader cannot add it to `READ_PATHS`.

    Adding it there would make `validate_paths` FAIL a legitimately-absent optional
    directory, the opposite of the required advisory WARN.
    """
    design = _design_md()
    block = " ".join(_section(design, "### 12.1", "### 12.2").split())

    assert "`paths.specs_dir`" in block
    assert "neither a read-path nor a write-target" in block
    assert "`validate_paths` never stat's it" in block
    assert "advisory `WARN`, never a FAIL" in block


def test_g13_decision_row_records_the_specs_dir_resolution() -> None:
    """G1.3: exactly one §17 row records the task, its files and its prompt-fixed choices.

    Matched by task id + wording, never by a ``Z`` number: ``aidw/conventions.md`` forbids
    reusing or renumbering an id, so this pin must not pin the number.
    """
    decisions = _section(_design_md(), "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "05-G1.3" in line
        and "specs_dir" in line
        and "spec_document_number" in line
    ]
    assert len(rows) == 1, f"expected exactly one 05-G1.3 decision row, found {len(rows)}"
    row = rows[0]
    # The config surface and its classification.
    assert "`PathsConfig.specs_dir`" in row
    assert "`PATH_FIELDS`" in row
    assert "**unset, not defaulted**" in row
    assert "`READ_PATHS`" in row and "`WRITE_TARGETS`" in row
    # The resolver and the shared window enumeration.
    assert "`_SPEC_DOCUMENT_RE`" in row
    assert "`_spec_document_matches`" in row
    assert "`_canonical_number`" in row
    assert "`_cited_specs`" in row
    assert "`_citation_tokens`" in row
    # Plural, never `_design_window`: the de-duplicated `citations` list must not make the
    # first token's window the only one checked (a repeated `Design N` is two windows).
    assert "`_design_windows`" in row
    assert "`_document_has_content`" in row
    assert "`_spec_feasibility_gaps`" in row
    assert "`_refuse_spec_gaps`" in row
    assert "`_render_evidence_bundle`" in row
    assert "`_check_specs_dir`" in row
    assert "`_SECTION_RE` is not extended to capture letters" in row
    # The prompt-fixed decisions travel with the row (Z2/Z9/Z11's precedent).
    assert "Prompt-fixed decisions" in row
    for decision in ("(a)", "(b)", "(c)", "(d)"):
        assert decision in row, decision
    assert "existence-only contract" in row
    # The spec sections and the touched set are named, so the contract tests are findable.
    for cited in (
        "docs/specs/04-workflows.md §8.1",
        "docs/specs/05-run-state.md §11",
        "docs/specs/06-configuration.md §§12.1, 14",
        "docs/specs/08-decisions.md §17",
    ):
        assert cited in row, cited
    for path in (
        "aidw/target_config.py",
        "aidw/workflows/prompt.py",
        "aidw/doctor.py",
        "tests/test_prompt_workflow.py",
        "tests/test_doctor.py",
        "tests/test_design_doc.py",
    ):
        assert path in row, path
    # No §17 id is reused: every Z id appears exactly once (``aidw/conventions.md``).
    ids = re.findall(r"^\| (Z\d+) \|", decisions, re.M)
    duplicates = sorted({identifier for identifier in ids if ids.count(identifier) > 1})
    assert duplicates == [], f"reused §17 decision ids: {duplicates}"


def test_x21_section_81_names_the_verdict_label_contract() -> None:
    """X2.1: §8.1 states the one label, the closed alias list and M2's diagnosis.

    The live `20261128T110942Z-04-B2.1-prompt` run cost ~11 minutes and ~$0.53 to rediscover a
    label nobody re-read: the brief named three values, the parser one label, and M2 reported
    priority counts only. Without this paragraph the next reader could re-add a bare-`verdict`
    alias or re-word the label freely, which is the same defect again.
    """
    block = " ".join(_section_81_block(_design_md()).split())

    # One literal label, named on both sides of the contract.
    assert "`Verdict on this finding: <resolved|not resolved|newly contradicted>`" in block
    assert "one stated contract with one label" in block
    assert "closed alias list" in block
    assert "`Resolution verdict`" in block and "`Finding verdict`" in block
    # Bare `verdict` is M3's declaration line, read from the same review text.
    assert "Bare `verdict` is" in block
    assert "`Verdict: Approve`" in block
    assert "`aidw/verdict.py:parse_verdict`" in block
    assert "`_collect_blocks`" in block
    assert "clobbered back to blocking" in block
    # The canonical re-emitter is the shrunk brief's spelling, never an alias.
    assert "keeps re-emitting the **canonical** spelling" in block
    # M2's diagnosability, and the fact that it changes no decision.
    assert "diagnosable without changing what it decides" in block
    assert "`aidw.findings.unparsed_resolution_count`" in block
    assert "`unparsed_resolutions=N`" in block
    assert "**only** on that M2 exit" in block
    assert "`findings_summary` breakdown" in block


def test_x21_decision_row_records_the_verdict_label_contract() -> None:
    """X2.1: exactly one §17 row records the task, its files and its prompt-fixed choices.

    Matched by task id + wording, never by a ``Z`` number: ``aidw/conventions.md`` forbids
    reusing or renumbering an id, so this pin must not pin the number (the row appends the next
    free id, ``Z25``, because the roadmap's "Z23" is 06-M1's row and ``Z24`` is the MCP row).
    """
    decisions = _section(_design_md(), "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "04-X2.1" in line
        and "Verdict on this finding" in line
        and "closed alias list" in line
    ]
    assert len(rows) == 1, f"expected exactly one 04-X2.1 decision row, found {len(rows)}"
    row = rows[0]
    # The parser contract, its one spelling and the aliases it accepts.
    assert "`RESOLUTION_LABEL`" in row
    assert "`findings.RESOLUTION_LABELS`" in row
    assert "`verdict on this finding`" in row
    assert "`resolution verdict`" in row and "`finding verdict`" in row
    assert "no bare `verdict` or bare `resolution`" in row
    assert "`normalise_resolution`" in row
    assert "`_collect_blocks`" in row
    assert "`_finding_text_block`" in row
    # The two message sides and the recorded count.
    assert "`unparsed_resolution_count(findings)`" in row
    assert "`unparsed_resolutions=N`" in row
    assert "byte-identical" in row
    # The stale-id correction and the conventions rule travel with the row.
    assert "`Z25`" in row
    assert "Z23" in row and "Z24" in row
    assert "`aidw/conventions.md`" in row
    # The prompt-fixed decisions travel with the row (Z2/Z9/Z11's precedent).
    assert "Prompt-fixed decisions" in row
    for decision in ("(a)", "(b)", "(c)", "(d)", "(e)"):
        assert decision in row, decision
    # The spec sections and the touched set are named, so the contract tests are findable.
    for cited in (
        "docs/specs/04-workflows.md §8.1",
        "docs/specs/08-decisions.md §17",
        "docs/specs/09-risks-and-acceptance.md §18",
    ):
        assert cited in row, cited
    for path in (
        "aidw/findings.py",
        "aidw/stage_registry.py",
        "prompts/task-review.md",
        "aidw/workflows/prompt.py",
        "tests/test_findings.py",
        "tests/test_prompt_workflow.py",
        "tests/test_stage_registry.py",
        "tests/test_design_doc.py",
    ):
        assert path in row, path
    # No §17 id is reused: every Z id appears exactly once (``aidw/conventions.md``).
    ids = re.findall(r"^\| (Z\d+) \|", decisions, re.M)
    duplicates = sorted({identifier for identifier in ids if ids.count(identifier) > 1})
    assert duplicates == [], f"reused §17 decision ids: {duplicates}"
    assert not row.startswith("| Z23 |") and not row.startswith("| Z24 |")


def test_z24_mcp_allowlist_correction_is_recorded() -> None:
    """The MCP / ``tools`` correction: one §17 row, §5.1 + §5.2 corrected, §18 superseded.

    Matched by the row's unique phrase and never by its ``Z`` number, because
    ``aidw/conventions.md`` forbids reusing or renumbering an id, so a future append must not
    make this pin stale.

    Why the pin exists: §5.2 and §18 claimed ``--tools`` was a strict allowlist over MCP tools.
    That was true of the Pi 0.85.x the argv was verified against and stopped being true at Pi
    1.0.4, which keeps MCP tools unless an allowlist entry starts with ``mcp__``. A reader who
    still believes the old claim will assume ``tools: [read, bash]`` stops a reviewer from
    touching an MCP server. It does not.
    """
    design = _design_md()
    root = toolkit_root()

    decisions = _section(design, "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "out-of-band docs correction" in line
        and "MCP" in line
    ]
    assert len(rows) == 1, f"expected one MCP allowlist correction row, found {len(rows)}"
    row = rows[0]

    # The contract the row records, in the terms the code, Pi's docs and §5.2 use.
    for phrase in (
        "mcp__",
        "`--no-tools`",
        "exposure",
        "`codemode`",
        "`--mcp-config`",
        "Unknown option: --mcp-config",
        "`--approve`",
        "READ_ONLY_AGENTS",
    ):
        assert phrase in row, phrase
    # The Pi release that changed the behaviour is named, so the claim stays checkable.
    assert "1.0.4" in row
    # Measured vs read is split, like every other argv claim in this repo.
    assert "measured" in row and "read, not measured" in row
    # The touched set is named, so the contract tests are findable.
    for path in (
        "design.md",
        "FAQ.md",
        "docs/faq/mcp-servers-and-tool-allowlists.md",
        "tests/test_design_doc.py",
    ):
        assert path in row, path

    # §5.1's `mcp_config` comment no longer implies `--mcp-config` is Pi's own flag.
    schema = " ".join(_section(design, "### 5.1 Schema", "### 5.2 ").split())
    assert "extension-registered flag, not Pi's own" in schema

    # §5.2 states today's contract and no longer makes the stale claim.
    allowlist = " ".join(_section(design, "### 5.2 ", "### 5.3 ").split())
    assert "**`tools` does not gate MCP tools**" in allowlist
    assert "`mcp__`" in allowlist and "**empty** `tools`" in allowlist
    assert "`exposure`" in allowlist and "auto-activating" in allowlist
    assert "`--mcp-config` is not Pi's flag" in allowlist
    assert "mcp_config` alone exposes nothing" not in allowlist

    # §18 keeps the Phase-1 answer as history and says what superseded it.
    risks = _section(design, "## 18. Risks", "## 19. ")
    superseded = [
        line
        for line in risks.splitlines()
        if line.startswith("| `--tools` allowlist interaction")
    ]
    assert len(superseded) == 1, f"expected one §18 row, found {len(superseded)}"
    assert "Superseded" in superseded[0]
    assert "§17 Z24" in superseded[0]
    assert "mcp__" in superseded[0]
    # The original claim survives as the record of what was believed, not as guidance.
    assert "strict allowlist over all tools" in superseded[0]

    # The FAQ document exists and is reachable from the root index.
    faq = root / "docs" / "faq" / "mcp-servers-and-tool-allowlists.md"
    assert faq.is_file(), faq
    assert "docs/faq/mcp-servers-and-tool-allowlists.md" in (root / "FAQ.md").read_text(
        encoding="utf-8"
    )


def test_section_82_documents_the_from_override_over_the_path_gate() -> None:
    """04-X3.1: §8.2 states the override, its scope and the doctor diagnosis.

    Without it the next reader finds a path-scoped stage running on a change set that
    matches nothing it watches and has no design behind it — and is free either to remove
    the override or to widen I4's default into a product literal (§7.1).
    """
    block = " ".join(_section_82_block(_design_md()).split())

    assert "`--from <stage>` wins over that stage's own `when=WHEN_PATHS_CHANGED`" in block
    assert "only the **named** stage is forced" in block
    # The override is scoped to the path token: H3.2's tick stays fail-closed.
    assert "never touches `WHEN_EVIDENCE_GREEN`" in block
    assert "`--from update-roadmap` still withholds `I7` on red gates" in block
    # The plan index (E4.5b) is named, not a registry-name position.
    assert "`from_index`" in block and "E4.5b" in block
    # The pure decision's home and the no-change-set short-circuit.
    assert "verification.withhold_paths_reason" in block
    assert "short-circuits before `change_set_paths`" in block
    # The self-defeating default and both halves of its reachability.
    assert "own write target" in block
    assert "`--from update-architecture`" in block
    assert "`aidw doctor`" in block and "advisory WARN" in block


def test_x31_decision_row_records_the_from_override_and_the_doctor_warning() -> None:
    """04-X3.1: exactly one §17 row records the task, its files and its fixed choices.

    Matched by task id + wording, never by a ``Z`` number: ``aidw/conventions.md`` forbids
    reusing or renumbering an id, so this pin must not pin the number (the row appends the
    next free id, ``Z26``, after 04-X2.1's ``Z25``).
    """
    decisions = _section(_design_md(), "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "04-X3.1" in line
        and "WHEN_PATHS_CHANGED" in line
        and "withhold_paths_reason" in line
    ]
    assert len(rows) == 1, f"expected exactly one 04-X3.1 decision row, found {len(rows)}"
    row = rows[0]
    # The decision: the override, its scope, and the pure rule it lives in.
    assert "`--from <stage>` wins" in row
    assert "`forced_by_from" in row
    assert "`withhold_paths_stage" in row
    assert "`aidw.verification.withhold_paths_reason" in row
    assert "`WHEN_EVIDENCE_GREEN`" in row and "not operator-forcible" in row
    # The doctor diagnosis and the declared-only reading that keeps the default silent.
    assert "`_check_path_scope_write_target`" in row
    assert "`entry.when_paths`" in row
    assert "`WRITE_TARGETS`" in row
    # The prompt-fixed decisions travel with the row (Z2/Z9/Z11/Z25's precedent).
    assert "Prompt-fixed decisions" in row
    for decision in ("(a)", "(b)", "(c)", "(d)", "(e)", "(f)"):
        assert decision in row, decision
    # The spec sections and the touched set are named, so the contract tests are findable.
    for cited in (
        "docs/specs/04-workflows.md §8.2",
        "docs/specs/06-configuration.md §12.2",
        "docs/specs/08-decisions.md §17",
    ):
        assert cited in row, cited
    for path in (
        "aidw/verification.py",
        "aidw/workflows/implement.py",
        "aidw/stage_registry.py",
        "aidw/doctor.py",
        "tests/test_verification.py",
        "tests/test_implement_workflow.py",
        "tests/test_doctor.py",
        "tests/test_design_doc.py",
    ):
        assert path in row, path
    # This task's row is the new one, never a reused old id.
    assert "`Z26`" in row
    assert not row.startswith("| Z25 |")


def test_x32_section_94_states_the_worktree_first_from_prompt_rule() -> None:
    """04-X3.2: §9.4 states the resolution rule and its validate-before-create order.

    Without it the next reader finds a path that "must exist" but no statement of which
    root resolves it, and is free either to put the check back after branch setup (which
    leaves a stray worktree and branch on a typo) or to resolve against the cwd again.
    """
    block = " ".join(_section(_design_md(), "### 9.4 ", "## 10. ").split())

    assert "`--from-prompt <path>` resolves `<path>` **worktree-first**" in block
    assert "resolve_prompt_argument" in block
    # The three shapes and the refusal.
    assert "repo-relative subpath inside the run's task worktree" in block
    assert "re-bases by its repo-relative subpath" in block
    assert "resolves as-is" in block
    assert "usage error (exit 2" in block
    # Ordering and purity: the planned path, before branch setup, with no locate.
    assert "**planned** worktree path" in block
    assert "no `add_worktree`, no lock and no `create_run`" in block
    assert "a `--dry-run` validates" in block
    # The recorded provenance is the resolved path, and §13's refusal still comes first.
    assert "*resolved*" in block
    assert "dirty-canonical-path refusal is unchanged" in block


def test_x32_section_14_documents_the_help_block_the_id_form_and_the_run_id_grammar() -> None:
    """04-X3.2: §14 states all four CLI contracts the task fixed."""
    block = " ".join(_section(_design_md(), "## 14. CLI reference", "## 15. ").split())

    # Requirement 1: the footnote and the misplaced-option diagnosis.
    assert "**Global options** block" in block
    assert "`aidw --repo <dir> exec …`" in block
    assert "`aidw --repo <dir> exec …`" in block and "No such option" in block
    assert "`aidw/cli.py:_main`" in block
    # Requirement 2: the id form, its shared derivation and the parity-only epic.
    assert "aidw implement <phase> <epic> <task>" in block
    assert "`aidw.workflows.prompt.canonical_prompt_rel`" in block
    assert "`epic` is accepted for parity" in block
    assert "single-path form is unchanged" in block
    # Requirement 4: the exec-scoped `[planned]` label.
    assert "`aidw exec --dry-run`" in block and "`[planned]`" in block
    assert "`[succeeded] (planned)`" in block
    # Requirement 5: the run-id grammar and the adoption line.
    assert "`<utc-stamp>-<label>-<workflow>`" in block
    assert "the most recent `<workflow>` run for branch `<branch>`" in block
    assert "`aidw runs resume <run-id>` remains a hint" in block
    # The usage block carries the id form next to the path form.
    assert "aidw implement <task-prompt-path> | <phase> <epic> <task>" in block


def test_x32_decision_row_records_the_cli_and_resume_transparency_decisions() -> None:
    """04-X3.2: exactly one §17 row records the task, its files and its fixed choices.

    Matched by task id + wording, never by a ``Z`` number: ``aidw/conventions.md`` forbids
    reusing or renumbering an id, so this pin must not pin the number (the row appends the
    next free id, ``Z27``, after 04-X3.1's ``Z26``).
    """
    decisions = _section(_design_md(), "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "04-X3.2" in line
        and "misplaced_global_option" in line
        and "resume_line" in line
    ]
    assert len(rows) == 1, f"expected exactly one 04-X3.2 decision row, found {len(rows)}"
    row = rows[0]
    # Requirement 1: one table, one renderer, a pre-dispatch argv rule.
    assert "`aidw/cli.py:GLOBAL_OPTIONS`" in row
    assert "`render_global_options()`" in row
    assert "`GlobalOptionsGroup`" in row
    assert "`gate run … -- <command>`" in row
    assert "`exec --retry-transient`" in row
    # Requirement 2: the CLI-layer derivation, shared with `prompt`'s `default_rel`.
    assert "`task_prompt_argument(args)`" in row
    assert "`aidw.workflows.prompt.canonical_prompt_rel`" in row
    # Requirement 3: the shared pure resolver against the planned worktree path.
    assert "`implement.resolve_prompt_argument`" in row
    assert "**planned** worktree path" in row
    # Requirement 4: exec-scoped, Z14 preserved.
    assert "`dataclasses.replace(status=state.PLANNED)`" in row
    assert "Z14" in row
    # Requirement 5: transparency, never a selection change.
    assert "`state.resume_line" in row
    assert "_latest_implement_run" in row and "latest_for_branch" in row
    # The prompt-fixed decisions travel with the row.
    assert "Prompt-fixed decisions" in row
    for decision in ("(a)", "(b)", "(c)", "(d)", "(e)", "(f)"):
        assert decision in row, decision
    # The spec sections and the touched set are named, so the contract tests are findable.
    for cited in (
        "docs/specs/01-overview.md §2",
        "docs/specs/05-run-state.md §9.4",
        "docs/specs/06-configuration.md §14",
        "docs/specs/08-decisions.md §17",
    ):
        assert cited in row, cited
    for path in (
        "aidw/cli.py",
        "aidw/workflows/prompt.py",
        "aidw/workflows/implement.py",
        "aidw/state.py",
        "tests/test_cli.py",
        "tests/test_runs.py",
        "tests/test_prompt_workflow.py",
        "tests/test_design_doc.py",
    ):
        assert path in row, path
    # This task's row is the new one, never a reused old id.
    assert "`Z27`" in row
    assert not row.startswith("| Z26 |")


def test_g14_section_81_states_the_path_form_and_both_messages() -> None:
    """G1.4: §8.1 states the path citation, the git enumeration and the distinct messages.

    Without it a later reader would keep the single "could not locate" string (so an absent
    citation reads as a duplicate) and keep walking the disk for a basename (so a gitignored
    cache copy makes a correct citation ambiguous).
    """
    block = " ".join(_section_81_block(_design_md()).split())

    assert "backticked code span" in block
    assert "contains a `/`" in block
    assert "non-overlapping token" in block
    assert "inner `Design N` token" in block
    assert "unique-basename search" in block
    assert "what git keeps" in block
    assert "one spawn per preflight" in block
    assert "gitignored build cache" in block
    assert "`.git`, `.venv` and `node_modules`" in block
    assert "both untracked and ignored is unlocatable" in block
    assert "`..`" in block
    assert "never a fallback to a basename search" in block
    assert "reported **distinctly**" in block
    assert "absent names the token and the root searched" in block
    assert "sorted and repo-relative" in block
    assert "same two strings" in block


def test_g14_decision_row_records_the_path_form() -> None:
    """G1.4: exactly one §17 row records the task, its files and its prompt-fixed choices.

    Matched by task id + wording, never by a ``Z`` number: ``docs/aidw/conventions.md``
    forbids reusing or renumbering an id, so this pin must not pin the number.
    """
    decisions = _section(_design_md(), "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "05-G1.4" in line
        and "`_DOC_PATH_TOKEN_RE`" in line
        and "absent" in line
        and "ambiguous" in line
    ]
    assert len(rows) == 1, f"expected exactly one 05-G1.4 decision row, found {len(rows)}"
    row = rows[0]
    # The token rule, the path branch and the cause-carrying dataclass.
    assert "`_CITATION_TOKEN_RE`" in row
    assert "one non-overlapping match" in row
    assert "`Design 04`" in row
    assert "`_locate_doc`" in row
    assert "`_CitedSpec`" in row
    assert "`_unlocated_message(cited, root)`" in row
    # Both consumers render the same bytes from the same fields.
    assert "`_spec_feasibility_gaps`" in row
    assert "`_render_cited_specs`" in row
    assert "`_cited_specs`" in row
    assert "`cause`" in row and "`candidates`" in row
    # The git enumeration and its one-spawn hoist.
    assert "`git ls-files --cached" in row
    assert "hoisted out of the" in row
    assert "filtering that list rather than by" in row
    # The prompt-fixed refusal precedence (requirement 3) travels with the row.
    assert "**before** existence" in row
    assert "refused rather than normalised" in row
    # The §14 confirmation is recorded instead of a wording change.
    assert "docs/specs/06-configuration.md §14" in row
    assert "needs no wording change" in row
    # The prompt-fixed decisions travel with the row (Z2/Z9/Z11's precedent).
    assert "Prompt-fixed decisions" in row
    for decision in ("(a)", "(b)", "(c)", "(d)"):
        assert decision in row, decision
    # The spec sections and the touched set are named, so the contract tests are findable.
    for cited in (
        "docs/specs/04-workflows.md §8.1",
        "docs/specs/08-decisions.md §17",
        "`docs/specs/roadmap-format.md` §8.2",
    ):
        assert cited in row, cited
    for path in (
        "aidw/workflows/prompt.py",
        "tests/test_prompt_workflow_cited_specs.py",
        "tests/test_prompt_workflow_evidence.py",
        "tests/test_roadmap_format.py",
        "tests/test_design_doc.py",
    ):
        assert path in row, path
    # No §17 id is reused: every Z id appears exactly once (``docs/aidw/conventions.md``).
    ids = re.findall(r"^\| (Z\d+) \|", decisions, re.M)
    duplicates = sorted({identifier for identifier in ids if ids.count(identifier) > 1})
    assert duplicates == [], f"reused §17 decision ids: {duplicates}"


def test_z89_section_81_states_the_recorded_spec_gap_carve_out() -> None:
    """Z89: §8.1 scopes the spec-gap stop to its round and says how a recorded one clears.

    Without it the document keeps the dead end Z89 removes: the pin below would pass while
    the text said a spec-gap always wins, and an implementer would restore the re-firing
    stop as "the design".
    """
    block = " ".join(_section_81_block(_design_md()).split())

    assert "on the round that raises it" in block
    assert "a later round may clear it (Z89)" in block
    assert "the run's latest `approve-task-prompt` record is the `spec-gap` denial" in block
    assert "can never clear it" in block
    assert "unresolved or newly-contradicted gap still stops" in block
    assert "never cleared by any verdict" in block
    assert "`--from-prompt` dead-ends" in block
    # The `--resume` rule the mechanisms key on is untouched.
    assert "Both mechanisms are deliberately **not** `review-loop`" in block
    assert "refuses" in block


def test_z89_decision_row_records_the_carve_out() -> None:
    """Z89: one §17 row records the dead end, the gate-recorded rule and the deferred fix.

    Matched by the row's wording, never by its ``Z`` number (``aidw/conventions.md`` forbids
    reusing or renumbering an id), so a future append cannot silently detach it.
    """
    decisions = _section(_design_md(), "## 17. Resolved decisions", "## 18. Risks")
    rows = [
        line
        for line in decisions.splitlines()
        if line.startswith("| Z")
        and "a later round's `resolved` verdict" in line
    ]
    assert len(rows) == 1, f"expected exactly one Z89 row, found {len(rows)}"
    row = rows[0]

    assert "`_recorded_spec_gap_stop`" in row
    assert "`test_g11_resolved_spec_gap_is_never_cleared_by_its_verdict`" in row
    assert "test_z89_a_recorded_spec_gap_stop_lets_a_later_round_clear_it" in row
    assert "Deliberately deferred" in row
    assert "docs/specs/04-workflows.md" in row
    ids = re.findall(r"^\| (Z\d+) \|", decisions, re.M)
    assert len(ids) == len(set(ids)), f"reused §17 decision ids: {ids}"
