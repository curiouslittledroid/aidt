"""Prompt workflow: prompt and agent-context rendering, the gate block, and
``aidw/conventions.md`` injection.

Split out of ``tests/test_prompt_workflow.py`` by area in 06-M1.2 (docs/specs/07-quality.md §15,
Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from aidw import state
from aidw.paths import TargetRepo, toolkit_root
from aidw.prompts import PromptError, render_prompt_file
from aidw.workflows import prompt as prompt_workflow

from prompt_workflow_harness import (
    AGENTS_EVIDENCE_FIXTURE,
    RUN_LABEL,
    TASK_REVIEW_CHANGES,
    _evidence_path,
    _evidence_repo,
    _fake_stages,
    _roots,
    _runs_root,
)


def test_l13_rendered_author_prompt_and_agent_context_state_the_contract() -> None:
    """The blocked contract is in the rendered prompt and the author's context file."""
    rendered = render_prompt_file(
        toolkit_root() / "prompts" / "task-prompt.md", ["03", "E4", "E4.1"]
    )
    assert "blocked: <reason>" in rendered
    assert "a cited spec section is missing or contradicts the roadmap entry" in rendered
    assert "or, when blocked, `blocked: <reason>`" in rendered
    # EXTRACTION.md §3.2: AIDT owns branch setup, so the author neither branches nor
    # commits; the feasibility check runs before writing the prompt file.
    assert "AIDT owns branch setup" in rendered
    assert "creates the task branch and its worktree" in rendered
    assert "Feasibility check before writing the prompt file" in rendered
    assert "before creating or switching" not in rendered
    assert "create or switch" not in rendered
    assert rendered.index("AIDT owns branch setup") < rendered.index(
        "Feasibility check before writing the prompt file"
    )

    author_md = (toolkit_root() / "agents" / "task-author" / "AGENTS.md").read_text(
        encoding="utf-8"
    )
    assert "blocked: <reason>" in author_md
    assert "stop and report" in author_md
    # E7.4 / EXTRACTION.md §4.3: the same §3.2 fact in the agent context file — AIDT creates
    # the branch, so the author never branches and never writes on the base branch. The old
    # "the prompt creates the branch" wording is what E7.4 removes.
    assert "AIDT owns branch setup" in author_md
    assert "never write on the base branch" in author_md.lower()
    assert "the prompt creates" not in author_md


def test_l21_rendered_reviewer_prompt_states_dependency_and_blocked_rules() -> None:
    """The rendered reviewer prompt carries L2.1's three rules, product-neutrally."""
    rendered = render_prompt_file(
        toolkit_root() / "prompts" / "task-review.md",
        ["docs/implementation-results/03-E4.1/03-E4.1-prompt.md"],
    )

    rules = {
        "dependency branch": "state the revision you verified",
        "blocked not a prescription": "depends on another task's unmerged implementation",
        "suggested fix direction": "A `Suggested fix` is a direction, not a decision",
    }
    for label, phrase in rules.items():
        assert phrase in rendered, label

    # Neutrality is asserted on the added rule lines only: the pre-existing Scope
    # bullet already names `Design 21`, and bucket (i) ships as-is (EXTRACTION.md §4.2).
    added_lines = [
        line
        for line in rendered.splitlines()
        if any(phrase in line for phrase in rules.values())
    ]
    assert added_lines, "the rule phrases must be locatable as whole lines"
    for line in added_lines:
        assert "pnpm" not in line
        assert "Design 21" not in line
        assert "docs/implementation-results/03-E4.1" not in line
        assert "origin/00-E1.5" not in line

    # Format unchanged: the finding labels, priorities and verdict tokens are byte-stable.
    assert "Priority: Must fix / Should fix / Could fix" in rendered
    assert "Confidence: 0 to 5" in rendered
    for label in (
        "What I found:",
        "Why it matters:",
        "Trigger and effect:",
        "Where:",
        "Suggested fix:",
    ):
        assert label in rendered
    assert set(re.findall(r"^Priority: (.+)$", rendered, re.MULTILINE)) == {
        "Must fix / Should fix / Could fix"
    }
    assert "Priority: Blocked" not in rendered
    # M3: the verdict is a declaration line, not a token inside a sentence or a span —
    # `parse_verdict`'s first pass (§18) reads exactly this shape.
    assert "\nVerdict: Approve\n" in rendered


def test_l22_rendered_reviewer_prompt_requires_verified_revision() -> None:
    """L2.2: `Where:` carries the file/symbol and the revision/command it was verified at."""
    prompt_path = toolkit_root() / "prompts" / "task-review.md"
    rendered = render_prompt_file(
        prompt_path, ["docs/implementation-results/03-E4.1/03-E4.1-prompt.md"]
    )

    where_lines = [line for line in rendered.splitlines() if line.startswith("Where:")]
    assert len(where_lines) == 1, "the `Where:` finding label must appear once"
    added_line = where_lines[0]

    for phrase in (
        "name the file or symbol the finding was verified against",
        "the revision or command used to verify it",
        "nothing could be verified",
    ):
        assert phrase in added_line, phrase

    # Neutrality is asserted on the added line only: the pre-existing Scope bullet
    # already names `Design 21`, and bucket (i) ships as-is (EXTRACTION.md §4.2).
    for forbidden in ("pnpm", "Design 21", "docs/implementation-results/03-E4.1", "origin/00-E1.5"):
        assert forbidden not in added_line, forbidden
    assert not re.search(r"\b0[0-9]-E[0-9]", added_line), "no product task-id example"

    # Format unchanged apart from G1.1's required `Kind:` label: the eight finding labels and
    # the three verdict tokens are byte-stable, so `aidw/findings.py:_LABELS` and
    # `aidw/verdict.py` still parse.
    format_block = rendered.split("```text", 1)[1].split("```", 1)[0]
    assert [
        f"{line.split(':', 1)[0]}:"
        for line in format_block.splitlines()
        if ":" in line
    ] == [
        "Priority:",
        "Confidence:",
        "Kind:",
        "What I found:",
        "Why it matters:",
        "Trigger and effect:",
        "Where:",
        "Suggested fix:",
    ]
    assert "Revision:" not in format_block
    assert "Evidence:" not in format_block
    assert "Priority: Must fix / Should fix / Could fix" in rendered
    assert "Confidence: 0 to 5" in rendered
    for token in ("`Approve`", "`Request changes`", "`Blocked`"):
        assert token in rendered, token
    # M3: the tokens are still byte-stable, and the prompt now fixes the line that
    # `parse_verdict`'s declaration pass reads instead of leaving the shape to the model.
    assert "\nVerdict: Approve\n" in rendered

    # Rendering contract: the prompt references exactly `$1`.
    with pytest.raises(PromptError):
        render_prompt_file(prompt_path, [])


def test_l31_rendered_fixer_prompt_and_agent_context_state_verify_and_pushback() -> None:
    """L3.1: the fixer verifies the finding, may push back, and never guesses an ambiguity."""
    prompt_path = toolkit_root() / "prompts" / "task-review-fixes.md"
    rendered = render_prompt_file(
        prompt_path, ["docs/implementation-results/03-E4.1/03-E4.1-prompt.md"]
    )

    assert "Fix the issues as you suggest" not in rendered
    phrases = (
        "verify the finding against the repository and the cited sources",
        "make the correction the evidence supports and report the disagreement",
        "state the options and stop",
        "`Blocked` escalation",
    )
    for phrase in phrases:
        assert phrase in rendered, phrase

    # Verification must precede the edit instruction, rather than merely appearing
    # somewhere in the prompt.
    assert rendered.index("Your first act is verification") < rendered.index(
        "Before making any edit"
    )
    normalized = " ".join(rendered.split())
    for source in (
        "the prompt under revision",
        "its roadmap entry",
        "the spec sections it cites",
        "the files the finding names",
    ):
        assert source in normalized, source

    # Neutrality is asserted on the added lines only: bucket (i) ships as-is
    # (EXTRACTION.md §4.2), so a whole-file absence check would over-reach.
    added_lines = [
        line for line in rendered.splitlines() if any(p in line for p in phrases)
    ]
    assert added_lines, "the L3.1 phrases must be locatable as whole lines"
    for line in added_lines:
        assert "pnpm" not in line
        assert "Design 21" not in line
        assert "docs/implementation-results/03-E4.1" not in line
        assert not re.search(r"\b0[0-9]-E[0-9]", line), "no product task-id example"

    fixer_md = (toolkit_root() / "agents" / "task-fixer" / "AGENTS.md").read_text(
        encoding="utf-8"
    )
    assert "Fix the issues as you suggest" not in fixer_md
    assert "verify the finding against the repository and the cited sources" in fixer_md
    assert (
        "make the correction the evidence supports and report the disagreement"
        in fixer_md
    )
    assert "state the options and stop" in fixer_md
    assert "`Blocked` escalation" in fixer_md
    output = fixer_md.split("## Output", 1)[1]
    assert "For every finding whose suggested fix was wrong or contradicted the sources" in output
    assert "which finding, what the reviewer prescribed, what the evidence shows, and what you changed" in output
    # The smallest-edit rule is qualified by correctness and verification, not a
    # bare tiniest-diff mandate (L3.2 appends the consistency sweep later).
    assert "Prefer the smallest edit that satisfies the finding." not in fixer_md
    assert "smallest *correct* edit" in fixer_md
    assert "*verified* finding" in fixer_md

    # Rendering contract: the prompt references exactly `$1`.
    with pytest.raises(PromptError):
        render_prompt_file(prompt_path, [])


#: The exact six prompt-format sections L3.2's sweep must cover, in roadmap
#: order. ``Deliverables`` and the spec-citations preamble are deliberately
#: absent: L3.2 names six, and a seventh would be a roadmap deviation.
L32_SWEPT_SECTIONS = (
    "`Requirements`",
    "`Traps / prior review findings`",
    "`Explicit non-goals`",
    "`Tests`",
    "`Done when`",
    "the closing prompt-fixed/ambiguity list",
)
L32_SECTION_LIST = (
    "`Requirements`, `Traps / prior review findings`, `Explicit non-goals`, "
    "`Tests`, `Done when`, and the closing prompt-fixed/ambiguity list"
)


def test_l32_fixer_sweeps_the_document_and_names_the_six_sections() -> None:
    """L3.2: the fixer ends by sweeping the prompt and names exactly six sections."""
    prompt_path = toolkit_root() / "prompts" / "task-review-fixes.md"
    rendered = render_prompt_file(
        prompt_path, ["docs/implementation-results/03-E4.1/03-E4.1-prompt.md"]
    )

    # The sweep is appended after L3.1's verify-then-fix text: verification stays
    # the first act and the edit still precedes the sweep, which is the last act.
    assert "re-read the whole prompt" in rendered
    assert "repair what the edit made stale" in rendered
    assert rendered.index("Your first act is verification") < rendered.index(
        "Before making any edit"
    )
    assert rendered.index("Before making any edit") < rendered.index(
        "re-read the whole prompt"
    )

    # L3.1's verify-then-fix and push-back text is unchanged.
    for phrase in (
        "verify the finding against the repository and the cited sources",
        "state the options and stop",
        "`Blocked` escalation",
    ):
        assert phrase in rendered, phrase
    assert "Fix the issues as you suggest" not in rendered

    # Both files list the same six sections and only those six.
    fixer_md = (toolkit_root() / "agents" / "task-fixer" / "AGENTS.md").read_text(
        encoding="utf-8"
    )
    for section in L32_SWEPT_SECTIONS:
        assert section in rendered, section
        assert section in fixer_md, section
    # Match the complete comma-separated list, not merely six substrings: this
    # makes an added seventh swept section fail even if it is not Deliverables.
    assert " ".join(rendered.split()).count(L32_SECTION_LIST) == 1
    assert " ".join(fixer_md.split()).count(L32_SECTION_LIST) == 2
    assert "Deliverables" not in rendered
    assert "Deliverables" not in fixer_md

    # The report contract travels in `## Output`, never a new finding field.
    output = fixer_md.split("## Output", 1)[1]
    assert "re-checked in the sweep" in output
    assert "changed because of the sweep" in output

    # Neutrality is asserted on the added block only: bucket (i) ships as-is
    # (EXTRACTION.md §4.2), so a whole-file absence check would over-reach.
    sweep_start = rendered.index(
        "After the edit, end the stage with a consistency sweep"
    )
    sweep_end = rendered.index("the finding did not name.", sweep_start)
    added_lines = rendered[sweep_start:sweep_end].splitlines()
    assert added_lines, "the L3.2 sweep text must be locatable"
    for line in added_lines:
        assert "pnpm" not in line
        assert "Design 21" not in line
        assert "docs/implementation-results/03-E4.1" not in line
        assert not re.search(r"\b0[0-9]-E[0-9]", line), "no product task-id example"

    # Rendering contract: the prompt still references exactly `$1`.
    with pytest.raises(PromptError):
        render_prompt_file(prompt_path, [])


#: E7.3/D16: the *second* gate channel. ``AGENTS.md`` keeps its own ``## Gates`` section
#: (the AGENTS.md-only fixture above, unchanged); this file carries the commands R14 sends
#: to ``aidw/conventions.md``, plus a trailing ``## Tests`` heading that must also bound
#: the extracted section.
CONVENTIONS_EVIDENCE_FIXTURE = """# Repo conventions

Intro prose.

## Gates

```bash
conventions-repo-only gate --strict
```

## Tests

This heading ends the conventions gate section and must not be copied.
"""

#: C1.2: the alias heading. ``## Gate commands`` is the second recognised heading, so a repo
#: that publishes its gates under that name must supply the commands instead of degrading.
GATE_COMMANDS_EVIDENCE_FIXTURE = """# Repo conventions

Intro prose.

## Gate commands

```bash
gate-commands-repo-only gate --check
```

## Tests

This heading ends the gate-commands section and must not be copied.
"""

#: C1.2: a target-declared heading. The value is the **full** ``## ``-prefixed line; a bare
#: title is a different string and must not match.
CONFIGURED_GATES_HEADING = "## Verification gates"

CONFIGURED_HEADING_FIXTURE = """# Repo conventions

Intro prose.

## Verification gates

```bash
declared-heading gate --check
```

## Tests

This heading ends the declared gate section and must not be copied.
"""

# ---------------------------------------------------------------------------
# E7.3/D16 — the gate list's second channel: ``aidw/conventions.md``
# ---------------------------------------------------------------------------


def test_e73_gate_list_includes_conventions_md_commands_after_agents_md(
    tmp_path: Path, monkeypatch
) -> None:
    """R14: gate commands travel in ``conventions.md``, so the bundle must carry them.

    Both sources are present: the section must contain both gate lists, AGENTS.md's
    first (D16 order), each bounded by its own next ``## `` heading. The AGENTS.md-only
    six-element assertions elsewhere stay unchanged — this fixture only adds the second
    file.
    """
    _evidence_repo(
        tmp_path, monkeypatch, conventions_md=CONVENTIONS_EVIDENCE_FIXTURE
    )
    _seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        allow_incomplete_prereqs=True,
    )

    assert code == 0
    run_id = state.list_runs(_runs_root(tmp_path))[-1].run_id
    bundle = _evidence_path(tmp_path, run_id, "task-review-1").read_text(
        encoding="utf-8"
    )
    gate_section = bundle.split("## Gate commands", 1)[1].split("## Base-branch", 1)[0]
    # The AGENTS.md channel is still read exactly as before...
    assert "target-repo-only gate --check" in gate_section
    assert "uv run --frozen pytest" in gate_section
    # ...and the conventions.md channel now contributes too.
    assert "conventions-repo-only gate --strict" in gate_section
    # D16 order: AGENTS.md, then aidw/conventions.md.
    assert gate_section.index("target-repo-only") < gate_section.index(
        "conventions-repo-only"
    )
    # Each source's section is bounded by its own next `## ` heading.
    assert "This heading ends the gate section" not in gate_section
    assert "This heading ends the conventions gate section" not in gate_section


def test_e73_conventions_md_alone_supplies_the_gate_list(
    tmp_path: Path, monkeypatch
) -> None:
    """A repo that publishes its gates only in ``conventions.md`` still gets a usable list.

    No AGENTS.md at all, so a ``_gate_block`` that read only ``AGENTS.md`` would degrade to
    ``unavailable`` here. Asserted on the section renderer directly: the workflow-level
    proof above already covers the bundle wiring, and this needs no git fixture.
    """
    _evidence_repo(
        tmp_path,
        monkeypatch,
        agents_md=None,
        conventions_md=CONVENTIONS_EVIDENCE_FIXTURE,
    )
    repo = TargetRepo.resolve(tmp_path)

    block = prompt_workflow._gate_block(repo)

    assert block.startswith("## Gates")
    assert "conventions-repo-only gate --strict" in block
    assert "unavailable" not in block
    assert "This heading ends the conventions gate section" not in block


def test_e73_non_utf8_conventions_source_is_ignored_by_the_gate_block(
    tmp_path: Path,
) -> None:
    """A malformed optional source must not crash the evidence-bundle reader.

    The valid AGENTS.md gate list remains usable while the shared reader skips the
    undecodable ``aidw/conventions.md`` source, matching the injection channel's
    fail-closed behavior.
    """
    target = tmp_path / "target"
    (target / "aidw").mkdir(parents=True)
    (target / "AGENTS.md").write_text(AGENTS_EVIDENCE_FIXTURE, encoding="utf-8")
    (target / "aidw" / "conventions.md").write_bytes(b"\xff invalid utf8")
    repo = TargetRepo(root=target, git_dir=target / ".git", common_dir=target / ".git")

    block = prompt_workflow._gate_block(repo)

    assert "target-repo-only gate --check" in block
    assert "unavailable" not in block
    assert "conventions-repo-only" not in block


def test_e73_no_source_still_degrades_the_gate_block(tmp_path: Path) -> None:
    """Neither file: the unavailable note survives the second channel (L2.4 requirement 4).

    Built as a bare :class:`TargetRepo` over a plain directory — ``_gate_block`` reads only
    ``repo.root``, and a real git repo would buy process spawns for nothing.
    """
    plain = tmp_path / "plain"
    plain.mkdir()
    repo = TargetRepo(root=plain, git_dir=plain / ".git", common_dir=plain / ".git")

    assert prompt_workflow._gate_block(repo) == prompt_workflow._EVIDENCE_UNAVAILABLE


# ---------------------------------------------------------------------------
# C1.2 — two recognised gate headings, a declared one, and the diagnose-not-fail rule
# ---------------------------------------------------------------------------


def test_c12_gate_commands_heading_supplies_the_bundle_gate_commands(
    tmp_path: Path, monkeypatch
) -> None:
    """A ``## Gate commands`` conventions source contributes its commands, not ``unavailable``.

    The pre-C1.2 reader recognised only ``## Gates``, so this repo's list vanished from the
    evidence bundle. Asserted through a real run's rendered bundle, because that is the
    element the reviewer receives.
    """
    _evidence_repo(
        tmp_path,
        monkeypatch,
        agents_md=None,
        conventions_md=GATE_COMMANDS_EVIDENCE_FIXTURE,
    )
    _seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        allow_incomplete_prereqs=True,
    )

    assert code == 0
    run_id = state.list_runs(_runs_root(tmp_path))[-1].run_id
    bundle = _evidence_path(tmp_path, run_id, "task-review-1").read_text(
        encoding="utf-8"
    )
    gate_section = bundle.split("## Gate commands", 1)[1].split("## Base-branch", 1)[0]
    assert "gate-commands-repo-only gate --check" in gate_section
    assert "unavailable" not in gate_section
    assert "This heading ends the gate-commands section" not in gate_section


def test_c12_gate_commands_heading_alone_supplies_the_block(tmp_path: Path) -> None:
    """The section renderer alone, so the recognition is proved without a git fixture."""
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "aidw").mkdir()
    (plain / "aidw" / "conventions.md").write_text(
        GATE_COMMANDS_EVIDENCE_FIXTURE, encoding="utf-8"
    )
    repo = TargetRepo(root=plain, git_dir=plain / ".git", common_dir=plain / ".git")

    block = prompt_workflow._gate_block(repo)

    assert block.startswith("## Gate commands")
    assert "gate-commands-repo-only gate --check" in block
    assert "unavailable" not in block


def test_c12_configured_heading_is_a_full_prefixed_line_passed_in() -> None:
    """A configured ``## ``-prefixed line is recognised; the bare title is not.

    The value format is prompt-fixed: the loader stores the full heading line, and the
    matcher applies the same ``startswith`` rule as the built-in headings — so verifying
    that a bare title does *not* match pins the format, not just the happy path.
    """
    block = prompt_workflow._gates_section(
        CONFIGURED_HEADING_FIXTURE, CONFIGURED_GATES_HEADING
    )

    assert block == (
        "## Verification gates\n\n```bash\ndeclared-heading gate --check\n```"
    )
    assert (
        prompt_workflow._gates_section(CONFIGURED_HEADING_FIXTURE, "Verification gates")
        is None
    )


def test_c12_gate_block_loads_the_declared_heading_from_the_target_config(
    tmp_path: Path,
) -> None:
    """The config is read from ``repo.root``, never the toolkit root (AGENTS.md "Two roots").

    The toolkit's own config declares no ``gates_heading``, so a wrong-root load would find
    nothing and leave the section ``unavailable`` here — a self-hosted run would still pass.
    """
    plain = tmp_path / "target"
    (plain / "aidw").mkdir(parents=True)
    (plain / "aidw" / "config.yaml").write_text(
        'schema_version: 1\ngates_heading: "## Verification gates"\n',
        encoding="utf-8",
    )
    (plain / "aidw" / "conventions.md").write_text(
        CONFIGURED_HEADING_FIXTURE, encoding="utf-8"
    )
    repo = TargetRepo(root=plain, git_dir=plain / ".git", common_dir=plain / ".git")

    block = prompt_workflow._gate_block(repo)

    assert block.startswith("## Verification gates")
    assert "declared-heading gate --check" in block
    assert "unavailable" not in block


def test_c12_unrecognised_gates_like_heading_still_degrades(tmp_path: Path) -> None:
    """Case is deliberate: ``## Gate Commands`` (capital C) is not ``## Gate commands``.

    The spec fixes the two literal strings, and the degrade contract (L2.4 requirement 4)
    still holds for a heading nothing recognises — the doctor WARN is the diagnosis, not a
    run failure.
    """
    plain = tmp_path / "plain"
    (plain / "aidw").mkdir(parents=True)
    (plain / "aidw" / "conventions.md").write_text(
        "# Conventions\n\n## Gate Commands\n\ncapital-c gate --check\n",
        encoding="utf-8",
    )
    repo = TargetRepo(root=plain, git_dir=plain / ".git", common_dir=plain / ".git")

    assert prompt_workflow._gate_block(repo) == prompt_workflow._EVIDENCE_UNAVAILABLE


def test_c12_gates_section_is_pure(monkeypatch) -> None:
    """No I/O and no mutation: the function only reads the text it was handed."""
    text = CONFIGURED_HEADING_FIXTURE
    before = str(text)

    def _no_io(*_args, **_kwargs):
        raise AssertionError("`_gates_section` must not perform I/O")

    monkeypatch.setattr(Path, "read_text", _no_io)
    monkeypatch.setattr(Path, "write_text", _no_io)
    monkeypatch.setattr("builtins.open", _no_io)

    block = prompt_workflow._gates_section(text, CONFIGURED_GATES_HEADING)

    assert block is not None and "declared-heading gate --check" in block
    assert text == before
