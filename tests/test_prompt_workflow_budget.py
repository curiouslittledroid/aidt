"""Prompt workflow: the L4.3 revision budget and the L5.1–L5.3 author-prompt
rubric, gate reconciliation and conciseness checks.

Split out of ``tests/test_prompt_workflow.py`` by area in 06-M1.2 (docs/specs/07-quality.md §15,
Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from aidw import git, state
from aidw.cli import app
from aidw.paths import toolkit_root
from aidw.prompts import PromptError, render_prompt_file
from aidw.workflows import prompt as prompt_workflow

from prompt_workflow_harness import (
    RUN_LABEL,
    TASK_REVIEW_BLOCKED_DEPENDENCY,
    TASK_REVIEW_CHANGES,
    _fake_stages,
    _patch_prompt_repo,
    _roots,
    _run_git,
    _run_log,
    _runs_root,
    _task_worktree,
    runner,
)


# ---------------------------------------------------------------------------
# L4.3 — configurable revision budget (docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §12)
# ---------------------------------------------------------------------------


def test_l43_budget_two_ends_at_review_two(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """`run(max_revisions=2)` runs one fix batch + reconcile, then the review-2 terminal:
    `code == 3`, no round-2 fixes/reconcile/round-3, and `max_revisions=2` in the summary."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        max_revisions=2,
    )

    assert code == 3
    names = [name for name, _, _ in seen]
    assert names == [
        "task-prompt",
        "task-review-1",
        "task-review-fixes-1-1",
        "task-review-fixes-1-2",
        "task-review-fixes-1-3",
        "task-review-reconcile-1",
        "task-review-2",
    ]
    assert not any(name.startswith("task-review-fixes-2") for name in names)
    assert "task-review-reconcile-2" not in names
    assert "task-review-3" not in names

    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    for token in ("max_revisions=2", "rounds=2", "revisions=1", "approved=no"):
        assert token in gate.detail
    assert "max_revisions=2" in _run_log(tmp_path, latest.run_id)
    # The effective value is visible on stdout as well as in the gate detail/run.log.
    assert "max_revisions=2" in capsys.readouterr().out


def test_l43_config_max_revisions_beats_the_default(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A target config declaring `max_revisions: 2` is the effective budget (docs/specs/06-configuration.md §12).

    The config is the *target repo's* file at `<target>/aidw/config.yaml` (§3.4), read
    through the loader and merged by `resolve_config` — not the toolkit's.
    """
    _patch_prompt_repo(
        tmp_path, monkeypatch, config_text="schema_version: 1\nmax_revisions: 2\n"
    )
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
    )

    assert code == 3
    names = [name for name, _, _ in seen]
    assert names == [
        "task-prompt",
        "task-review-1",
        "task-review-fixes-1-1",
        "task-review-fixes-1-2",
        "task-review-fixes-1-3",
        "task-review-reconcile-1",
        "task-review-2",
    ]
    assert "task-review-3" not in names

    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    for token in ("max_revisions=2", "rounds=2", "revisions=1"):
        assert token in gate.detail
    assert "max_revisions=2" in capsys.readouterr().out


def test_l43_cli_flag_beats_config_max_revisions(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """`--max-revisions 1` beats a config declaring 2: one review, no fix batch (H8)."""
    _patch_prompt_repo(
        tmp_path, monkeypatch, config_text="schema_version: 1\nmax_revisions: 2\n"
    )
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        max_revisions=1,
    )

    assert code == 3
    assert [name for name, _, _ in seen] == ["task-prompt", "task-review-1"]

    latest = state.list_runs(_runs_root(tmp_path))[-1]
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    for token in ("max_revisions=1", "rounds=1", "revisions=0"):
        assert token in gate.detail
    assert "max_revisions=1" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("config_text", "expected"),
    [
        pytest.param("{{ not yaml: [", "cannot read/parse config", id="unparseable"),
        pytest.param(
            "schema_version: 1\nreop:\n  base_branch: main\n",
            "unknown key `reop`",
            id="unknown-key",
        ),
        pytest.param("schema_version: one\n", "must be an integer", id="wrong-type"),
    ],
)
def test_l43_broken_config_refuses_instead_of_defaulting(
    tmp_path: Path, monkeypatch, capsys, config_text: str, expected: str
) -> None:
    """A config with ERROR issues refuses with exit 2, before any run state (E3.2/Req 5).

    A silent `DEFAULT_MAX_REVISIONS` fallback would pass every earlier `max_revisions`
    test, so the assertion that matters is the refusal plus the absence of the run
    record, branch and worktree.
    """
    _patch_prompt_repo(tmp_path, monkeypatch, config_text=config_text)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
    )

    assert code == 2
    err = capsys.readouterr().err
    assert expected in err
    assert "error: config.yaml:" in err
    # Nothing was created: no stage ran, no run record, no branch and no worktree.
    assert seen == []
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert not (_runs_root(tmp_path)).exists()
    assert git.worktree_for_branch(tmp_path, "03-E4.1") is None
    assert not (tmp_path.parent / f"{tmp_path.name}-ws" / "03-E4.1").exists()


def test_l43_broken_config_refuses_on_a_dry_run_too(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The refusal is independent of `--dry-run`: a plan must not hide a broken config."""
    _patch_prompt_repo(tmp_path, monkeypatch, config_text="{{ not yaml: [")
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        dry_run=True,
    )

    assert code == 2
    assert "cannot read/parse config" in capsys.readouterr().err
    assert seen == []
    assert state.list_runs(_runs_root(tmp_path)) == []


def test_l43_unreadable_directory_config_refuses_before_dry_run(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A directory at ``aidw/config.yaml`` is a loader error, not a missing config.

    This covers the ``Path.exists()``/``read_text()`` edge explicitly: prompt planning must
    refuse the unreadable config before it can fall back to the default budget or create
    any run state, including when the invocation is a dry run (E3.2 Requirement 5).
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    (tmp_path / "aidw" / "config.yaml").mkdir(parents=True)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        dry_run=True,
    )

    assert code == 2
    assert "cannot read/parse config" in capsys.readouterr().err
    assert seen == []
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert git.worktree_for_branch(tmp_path, "03-E4.1") is None
def test_l43_budget_four_runs_four_reviews(
    tmp_path: Path, monkeypatch
) -> None:
    """`run(max_revisions=4)` approving at review-4 runs three fix batches + four reviews,
    succeeds, and reports `max_revisions=4`, `revisions=3`, `rounds=4` (Req 1)."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=4)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        max_revisions=4,
    )

    assert code == 0
    names = [name for name, _, _ in seen]
    assert names[-1] == "task-review-4"
    # Three fix batches (rounds 1-3), each with its reconcile, then the approving review-4.
    for round_n in (1, 2, 3):
        assert f"task-review-fixes-{round_n}-1" in names
        assert f"task-review-reconcile-{round_n}" in names
    assert not any(name.startswith("task-review-fixes-4") for name in names)
    assert "task-review-5" not in names

    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.SUCCEEDED
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "approved"
    for token in (
        "verdict=Approve",
        "max_revisions=4",
        "revisions=3",
        "rounds=4",
        "approved=yes",
    ):
        assert token in gate.detail
    assert "max_revisions=4" in _run_log(tmp_path, latest.run_id)


def test_l43_budget_one_is_review_only_from_the_start(
    tmp_path: Path, monkeypatch
) -> None:
    """`run(max_revisions=1)` makes review-1 terminal: `code == 3`, no fix/reconcile stage
    at all (the `- 1` bound holds at the floor)."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        max_revisions=1,
    )

    assert code == 3
    names = [name for name, _, _ in seen]
    assert names == ["task-prompt", "task-review-1"]
    assert not any(name.startswith("task-review-fixes") for name in names)
    assert not any(name.startswith("task-review-reconcile") for name in names)
    assert "task-review-2" not in names

    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    for token in ("max_revisions=1", "rounds=1", "revisions=0"):
        assert token in gate.detail
    assert "max_revisions=1" in _run_log(tmp_path, latest.run_id)


def test_l43_effective_budget_is_reported_on_approve_exit(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """An approved review reports the effective budget in every summary sink."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        max_revisions=4,
    )

    assert code == 0
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "approved"
    assert "max_revisions=4" in gate.detail
    assert "max_revisions=4" in _run_log(tmp_path, latest.run_id)
    assert "max_revisions=4" in capsys.readouterr().out


def test_l43_effective_budget_is_reported_for_blocked_exit(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A Blocked verdict reports the effective budget in every summary sink."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_BLOCKED_DEPENDENCY, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        max_revisions=4,
    )

    assert code == 3
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    assert "max_revisions=4" in gate.detail
    assert "max_revisions=4" in _run_log(tmp_path, latest.run_id)
    assert "max_revisions=4" in capsys.readouterr().out


def test_l43_effective_budget_is_reported_on_human_gate_denial(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A reviewer-approved result that the human gate denies still reports the budget."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    monkeypatch.setenv("AIDW_NONINTERACTIVE", "1")
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        require_approval=True,
        max_revisions=2,
    )

    assert code == 3
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    assert "verdict=Approve" in gate.detail
    assert "max_revisions=2" in gate.detail
    assert "max_revisions=2" in _run_log(tmp_path, latest.run_id)
    assert "max_revisions=2" in capsys.readouterr().out


def test_l43_cli_flag_is_forwarded_to_prompt_workflow(
    tmp_path: Path, monkeypatch
) -> None:
    """`--max-revisions 5` reaches `prompt_workflow.run(max_revisions=5)`."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    captured: dict[str, object] = {}

    def fake_run(**kwargs):
        captured.update(kwargs)
        return 0

    monkeypatch.setattr(prompt_workflow, "run", fake_run)
    result = runner.invoke(
        app,
        [
            "--repo",
            str(tmp_path),
            "prompt",
            "03",
            "E4",
            "E4.1",
            "--max-revisions",
            "5",
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured["max_revisions"] == 5


@pytest.mark.parametrize("value", ["0", "-1"])
def test_l43_nonpositive_budget_is_a_usage_error_before_any_run(
    tmp_path: Path, monkeypatch, value: str
) -> None:
    """`--max-revisions 0`/negative exits 2 in the CLI and never starts the workflow."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    called: list[dict] = []

    def fake_run(**kwargs):
        called.append(kwargs)
        return 0

    monkeypatch.setattr(prompt_workflow, "run", fake_run)
    result = runner.invoke(
        app,
        [
            "--repo",
            str(tmp_path),
            "prompt",
            "03",
            "E4",
            "E4.1",
            "--max-revisions",
            value,
        ],
    )

    assert result.exit_code == 2, result.output
    assert "must be >= 1" in result.output
    assert called == []
    # No run directory was created and nothing was authored.
    assert not _runs_root(tmp_path).exists()
    assert not (tmp_path / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md").exists()


# ---------------------------------------------------------------------------
# L5.1 — give the author the reviewer's rubric before it submits (docs/specs/04-workflows.md §8.1)
# ---------------------------------------------------------------------------

#: The seven decisions L5.1 requires the author to settle before submitting, each
#: with a stable key phrase the rendered self-check must carry.
L51_DECISIONS = (
    "failure-path precedence when two failures are possible",
    "per-mode output contracts on the failure path",
    "the complete label/key vocabulary",
    "why the enumerated set is complete",
    "exact comparison semantics",
    "where new shared code lives",
    "one proof per requirement",
)

#: The self-check is a compact shadow of the reviewer's nine-step review order, not a
#: transcription of it. The review order plus its sub-bullets is far longer, so this
#: bound fails a copy while leaving room for the intro and the nine checks.
L51_SECTION_LINE_BOUND = 30

#: Package managers, product tokens, product paths and brand/task-id shapes that must
#: never appear in the *added* lines (EXTRACTION.md §3.8 / §4.2 bucket (iii)).
L51_FORBIDDEN_PACKAGE_MANAGERS = re.compile(r"\b(pnpm|npm|yarn|uv)\b")
L51_FORBIDDEN_TOKENS = (
    "Design 21",
    "Zod",
    "fast-check",
    "catalog",
    "vectors",
    "@mythical-forge",
)
L51_FORBIDDEN_PATHS = (
    "docs/implementation-results/03-E4.1",
    "docs/specs/",
    "infra/",
    "apps/",
    "packages/",
)


def _l51_review_order_steps() -> list[str]:
    """The bolded lead of each ordered item in ``task-review.md``'s review order."""
    reviewer = (toolkit_root() / "prompts" / "task-review.md").read_text(
        encoding="utf-8"
    )
    section = reviewer.split("## Review order", 1)[1].split("\n## ", 1)[0]
    # The bolded lead carries a trailing period; drop it so the bare step name is
    # what the self-check lines must name.
    return [
        match.group(1).rstrip(".")
        for match in re.finditer(r"^\d+\.\s+\*\*(.+?)\*\*", section, re.MULTILINE)
    ]


def _l51_self_check_lines(rendered: str) -> list[str]:
    """The ``## Pre-submit self-check`` section, from its heading to the next heading."""
    rest = rendered[rendered.index("## Pre-submit self-check") :]
    end = rest.find("\n## ", 1)
    return (rest if end == -1 else rest[:end]).splitlines()


#: The pointer L5.1 adds to the ask-if-ambiguous clause, located by this phrase.
L51_POINTER_PHRASE = "Before returning the prompt, run the pre-submit"


def test_l51_rendered_author_prompt_carries_the_review_order_self_check() -> None:
    """L5.1: the rendered author prompt carries the compact pre-submit self-check."""
    prompt_path = toolkit_root() / "prompts" / "task-prompt.md"
    rendered = render_prompt_file(prompt_path, ["02", "L5", "L5.1"])
    normalized = " ".join(rendered.split())

    assert "## Pre-submit self-check" in rendered
    # The checklist follows the final subsection of the section-by-section guidance.
    assert rendered.index("## Pre-submit self-check") > rendered.index(
        "### Ask-if-ambiguous clause"
    )
    for phrase in L51_DECISIONS:
        assert phrase in rendered, phrase

    # It walks the reviewer's review order and reuses that clause's `prompt-fixed`
    # contract instead of defining a second label.
    assert "walk the same ground as the reviewer's `## Review order`" in normalized
    assert "`task-review.md`" in rendered
    assert "`prompt-fixed`" in rendered
    assert (
        "the one label that clause already defines; do not invent a second"
        in normalized
    )
    # The pointer from the ask-if-ambiguous clause back to the self-check.
    assert "run the pre-submit self-check below" in rendered

    # L1.3's blocked/feasibility contract still renders (its own test stays green).
    assert "blocked: <reason>" in rendered
    assert "Feasibility check before writing the prompt file" in rendered

    lines = _l51_self_check_lines(rendered)
    # Heading, setup and the nine checks — never a transcription of the review order
    # (nine steps plus their sub-bullets).
    assert len(lines) <= L51_SECTION_LINE_BOUND, len(lines)

    # Each check is exactly one line and names the review-order step it shadows.
    checks = [line for line in lines if re.match(r"^\d+\.\s+\*\*", line)]
    assert len(checks) == 9, checks
    first_check = lines.index(checks[0])
    check_block = lines[first_check:]
    # A wrapped continuation would otherwise be invisible to the numbered-line
    # filter above; every nonblank line in the check block must itself be a check.
    assert all(
        not line.strip() or re.match(r"^\d+\.\s+\*\*", line)
        for line in check_block
    ), check_block
    order_steps = _l51_review_order_steps()
    assert len(order_steps) == 9, order_steps
    for step in order_steps:
        assert any(step in line for line in checks), step

    # No self-check line appears verbatim in the reviewer's review order.
    reviewer = (toolkit_root() / "prompts" / "task-review.md").read_text(
        encoding="utf-8"
    )
    review_order = reviewer.split("## Review order", 1)[1].split("\n## ", 1)[0]
    self_check = {line.strip() for line in lines if line.strip()}
    review_lines = {line.strip() for line in review_order.splitlines() if line.strip()}
    assert not (self_check & review_lines)

    # Neutrality is asserted on the added lines only: the prompt is ~100%
    # product-specific today and stays that way until E7.1 (EXTRACTION.md §3.8).
    pointer_start = rendered.index(L51_POINTER_PHRASE)
    pointer_end = rendered.index("\n", pointer_start)
    added_lines = [rendered[pointer_start:pointer_end], *lines]
    assert added_lines
    for line in added_lines:
        assert not L51_FORBIDDEN_PACKAGE_MANAGERS.search(line), line
        for token in L51_FORBIDDEN_TOKENS:
            assert token not in line, (token, line)
        for path in L51_FORBIDDEN_PATHS:
            assert path not in line, (path, line)
        assert not re.search(r"\b0[0-9]-E[0-9]", line), "no product task-id example"

    # Rendering contract: `$1`/`$2`/`$3`; fewer than three args raises, extras are
    # ignored (aidw/prompts.py raises only when the highest index exceeds the count).
    with pytest.raises(PromptError):
        render_prompt_file(prompt_path, ["02", "L5"])
    assert render_prompt_file(prompt_path, ["02", "L5", "L5.1", "extra"])
# ---------------------------------------------------------------------------
# L5.2 — tell the author to reconcile gates and verifiers (EXTRACTION.md
# §3.4/§3.8, D16; R10/R14)
# ---------------------------------------------------------------------------

#: The injection source L5.2 names — never the commands themselves.
L52_INJECTION_SOURCES = (
    "root `AGENTS.md`",
    "aidw/conventions.md",
)

#: The two neutral obligations the rewrite must keep; they are the reconciliation the
#: roadmap's Done-when demands, so dropping them under-neutralises.
L52_KEPT_OBLIGATIONS = (
    "state the observable effect on existing data",
    "fix the instruction or make the reconciliation an explicit deliverable",
)

#: Product verifier tokens and paths L5.2 removes from the reconciliation section.
#: They remain valid elsewhere in the prompt until E7.1/E7.2 neutralise those lines.
L52_REMOVED_VERIFIER_TOKENS = (
    "srd:matrix-check",
    "srd:check-tests",
    "srd-traceability",
    "--jest-json",
)
L52_REMOVED_GENERIC_VERIFIER_TOKENS = ("srd:", "catalog", "vectors", "matrix")
L52_REMOVED_PRODUCT_PATHS = (
    "services/",
    "packages/",
    "tests/integration/",
    "docs/conventions/",
)
L52_PACKAGE_MANAGERS = re.compile(r"\b(pnpm|npm|yarn|uv)\b")


def _l52_reconciliation_section(rendered: str) -> str:
    """The ``### Gate and verifier reconciliation`` section, heading to heading."""
    start = rendered.index("### Gate and verifier reconciliation")
    end = rendered.index("\n### ", start + 1)
    return rendered[start:end]


def _l52_gate_impact_lines(rendered: str) -> str:
    """The Prompt Format's ``Gate impact:`` clause, from its first line to its last."""
    start = rendered.index("<If this task changes a checker")
    end = rendered.index("stays green.>", start) + len("stays green.>")
    return rendered[start:end]


def test_l52_rendered_author_prompt_reconciles_gates_against_the_repo() -> None:
    """L5.2: the rendered author prompt names the gate source and requires the commands."""
    prompt_path = toolkit_root() / "prompts" / "task-prompt.md"
    rendered = render_prompt_file(prompt_path, ["02", "L5", "L5.2"])
    section = _l52_reconciliation_section(rendered)
    normalized = " ".join(section.split())

    # It requires the reconciliation and names the injection source.
    for source in L52_INJECTION_SOURCES:
        assert source in section, source
    assert "the exact gate commands" in normalized
    assert "from that source" in normalized
    assert "gate list" in normalized
    for obligation in L52_KEPT_OBLIGATIONS:
        assert obligation in normalized, obligation

    # No product command, verifier token, package manager or product path survives
    # in the changed section (the same trap L5.1's added-lines pattern guards: the
    # rest of the prompt still names them until E7.1/E7.2).
    for token in (*L52_REMOVED_VERIFIER_TOKENS, *L52_REMOVED_GENERIC_VERIFIER_TOKENS):
        assert token not in section, token
    for path in L52_REMOVED_PRODUCT_PATHS:
        assert path not in section, path
    assert not L52_PACKAGE_MANAGERS.search(section), section

    # The kept "Gate impact:" line keeps its full trigger set and no command name.
    gate_impact = _l52_gate_impact_lines(rendered)
    assert '"Gate impact:"' in gate_impact
    for trigger in ("checker", "status vocabulary", "catalog reference", "CI gate"):
        assert trigger in gate_impact, trigger
    gate_impact_normalized = " ".join(gate_impact.split())
    assert (
        "naming the checker and the pre-existing entries it affects"
        in gate_impact_normalized
    )
    assert (
        "confirm against the current repo that the gate stays green"
        in gate_impact_normalized
    )
    assert not L52_PACKAGE_MANAGERS.search(gate_impact), gate_impact
    for token in (*L52_REMOVED_VERIFIER_TOKENS, "srd:", "vectors", "matrix"):
        assert token not in gate_impact, token

    # Rendering arity unchanged: three args, fewer raise, extras ignored.
    with pytest.raises(PromptError):
        render_prompt_file(prompt_path, ["02", "L5"])
    assert render_prompt_file(prompt_path, ["02", "L5", "L5.2", "extra"])


# ---------------------------------------------------------------------------
# L5.3 — check the conciseness budget in the workflow (docs/specs/04-workflows.md §8.1,
# prompts/task-prompt.md §Conciseness budget)
# ---------------------------------------------------------------------------

#: One numbered `Requirements:` item padded past the 15000-byte budget, plus a short
#: second item. Requirement 1 is the longest by word count, so the warning must name it.
L53_OVER_BYTES_PAD_WORDS = 4000
L53_OVER_BYTES_PROMPT = (
    "Requirements:\n"
    f"1. alpha {'pad ' * L53_OVER_BYTES_PAD_WORDS}\n"
    "2. short one\n"
)

#: Within the byte budget but over the 150-line budget. The `## Filler` heading ends the
#: `Requirements:` section, so the filler does not inflate a requirement's word count.
L53_OVER_LINES_PROMPT = (
    "Requirements:\n"
    "1. alpha beta gamma\n"
    "2. short one\n"
    "## Filler\n"
    + "\n".join(f"filler line {index}" for index in range(160))
    + "\n"
)

#: Within both budgets.
L53_IN_BUDGET_PROMPT = "Requirements:\n1. alpha beta gamma\n2. short one\n"

#: Over the byte budget with no `Requirements:` section, so attribution degrades to totals.
L53_NO_REQUIREMENTS_PROMPT = "## Context\n" + "x" * 16000 + "\n"

#: The standard task-prompt shape (`prompts/task-prompt.md`): numbered `Requirements:`
#: items with indented continuations, then the trailing sections (Traps / Non-goals /
#: Deliverables / Tests / Done-when) as plain column-0 labels and bullets — no `#`
#: heading ends the list (review follow-up #38, PR #36 finding F1).
L53_TRAILING_SECTIONS_PROMPT = (
    "Task: Check the conciseness budget in the workflow (Design 8.1)\n"
    "\n"
    "Requirements:\n"
    "1. First requirement, short.\n"
    "2. Second requirement with an indented\n"
    "   continuation line.\n"
    "3. Third requirement that is the truly longest one by word count.\n"
    "\n"
    "Traps / prior review findings:\n"
    "- A trap bullet with several words that must not fold into requirement 3.\n"
    "\n"
    "Explicit non-goals — do NOT do these in this task:\n"
    "- Another plain-label trailing section with more words.\n"
    "\n"
    "Deliverables:\n"
    "- aidw/workflows/prompt.py\n"
    "\n"
    "Tests (what to prove, not the literal expects):\n"
    "- tests/test_prompt_workflow.py\n"
    "\n"
    "Done when:\n"
    "- uv run --frozen pytest is green.\n"
)

#: Over the byte budget in the standard task-prompt shape (review follow-up #38, PR #36
#: finding F1): requirement 2 is padded truly longest, and the Traps bullet is padded
#: longer still, so folding the trailing sections into requirement 3 would name the
#: wrong requirement with an inflated word count.
L53_STANDARD_OVER_BYTES_PROMPT = (
    "Task: Pad a prompt over the budget\n"
    "\n"
    "Requirements:\n"
    "1. alpha beta\n"
    f"2. gamma {'pad ' * L53_OVER_BYTES_PAD_WORDS}delta\n"
    "3. short tail item\n"
    "\n"
    "Traps / prior review findings:\n"
    f"- {'trap ' * (L53_OVER_BYTES_PAD_WORDS + 100)}bullet\n"
    "\n"
    "Explicit non-goals — do NOT do these in this task:\n"
    "- non-goal bullet\n"
    "\n"
    "Deliverables:\n"
    "- aidw/workflows/prompt.py\n"
    "\n"
    "Tests (what to prove, not the literal expects):\n"
    "- tests/test_prompt_workflow.py\n"
    "\n"
    "Done when:\n"
    "- uv run --frozen pytest is green.\n"
)

#: Matches the count line the workflow prints on stdout for every produced prompt.
L53_BUDGET_LINE_RE = re.compile(r"budget: \d+ lines / [\d.]+KB")


def _run_l53_case(
    tmp_path: Path,
    monkeypatch,
    *,
    body: str,
    strict: bool = False,
    sibling_prompts: dict[str, str] | None = None,
):
    """Run the prompt workflow with a fake author that writes ``body`` and review 1 approving.

    ``sibling_prompts`` seeds extra files under ``docs/implementation-results/03-E4.1/`` before the run, so a
    test can prove the check reads only the generated path and never scans the directory.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    if sibling_prompts:
        prompts_dir = tmp_path / "docs" / "implementation-results" / "03-E4.1"
        prompts_dir.mkdir(parents=True, exist_ok=True)
        for name, text in sibling_prompts.items():
            (prompts_dir / name).write_text(text, encoding="utf-8")
        # Commit the siblings so the real clean-tree preflight still passes.
        _run_git(["add", "."], tmp_path)
        _run_git(["commit", "-qm", "siblings"], tmp_path)
    seen, fake = _fake_stages(
        "## Verdict\n\n**Approve**\n",
        approve_review=1,
        prompt_body=body,
    )
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        strict=strict,
    )
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    return code, seen, latest


def test_l53_over_byte_budget_warns_by_requirement_and_still_approves(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """L5.3: an over-byte prompt warns naming its longest requirement, then reviews on."""
    code, seen, latest = _run_l53_case(
        tmp_path, monkeypatch, body=L53_OVER_BYTES_PROMPT
    )
    captured = capsys.readouterr()

    assert code == 0
    assert latest.status == state.SUCCEEDED
    # The default check is advisory: the review still ran and approved.
    assert "task-review-1" in [name for name, _, _ in seen]
    # The count line prints for every produced prompt regardless of the outcome.
    assert L53_BUDGET_LINE_RE.search(captured.out), captured.out
    assert captured.out.index("prompt: docs/implementation-results/03-E4.1/03-E4.1-prompt.md") < captured.out.index(
        "budget:"
    )
    # The warning names the offending requirement and its word count, not only the total.
    assert "over the conciseness budget" in captured.err
    assert (
        f"requirement 1 ({1 + L53_OVER_BYTES_PAD_WORDS} words)" in captured.err
    ), captured.err


def test_l53_over_line_budget_warns_by_requirement_and_still_approves(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """L5.3: an over-line prompt trips identically to the byte case."""
    code, seen, latest = _run_l53_case(
        tmp_path, monkeypatch, body=L53_OVER_LINES_PROMPT
    )
    captured = capsys.readouterr()

    assert code == 0
    assert latest.status == state.SUCCEEDED
    assert "task-review-1" in [name for name, _, _ in seen]
    assert L53_BUDGET_LINE_RE.search(captured.out), captured.out
    assert "over the conciseness budget" in captured.err
    assert "requirement 1 (3 words)" in captured.err, captured.err


def test_l53_strict_over_budget_refuses_before_review(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """L5.3 + Req 4: `--strict` refuses (exit 1, FAILED, no gate) before any review."""
    code, seen, latest = _run_l53_case(
        tmp_path, monkeypatch, body=L53_OVER_BYTES_PROMPT, strict=True
    )
    captured = capsys.readouterr()

    assert code == 1
    assert latest.status == state.FAILED
    assert latest.resume == {"next_stage": "task-prompt"}
    # The one-line refusal goes to stderr and names the over-budget prompt and requirement.
    assert "refusing (--strict)" in captured.err
    assert "docs/implementation-results/03-E4.1/03-E4.1-prompt.md" in captured.err
    assert (
        f"requirement 1 ({1 + L53_OVER_BYTES_PAD_WORDS} words)" in captured.err
    ), captured.err
    # No review stage ran: the author is the only stage the fake saw.
    assert [name for name, _, _ in seen] == ["task-prompt"]
    # The author output remains in place after refusal; strict mode does not undo its
    # committed/agent-owned prompt (docs/specs/06-configuration.md §13, L5.3 trap).
    generated = _task_worktree(tmp_path) / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md"
    assert generated.read_text(encoding="utf-8") == L53_OVER_BYTES_PROMPT
    # A verdict-less exit records no gate and no new gate-decision vocabulary (L4.2).
    assert latest.gates == []


def test_l53_in_budget_prompt_prints_count_without_a_warning(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """L5.3: an in-budget prompt prints the count line but no size warning."""
    code, seen, latest = _run_l53_case(
        tmp_path, monkeypatch, body=L53_IN_BUDGET_PROMPT
    )
    captured = capsys.readouterr()

    assert code == 0
    assert latest.status == state.SUCCEEDED
    assert L53_BUDGET_LINE_RE.search(captured.out), captured.out
    assert "budget:" not in captured.err
    assert "over the conciseness budget" not in captured.err


def test_l53_unparseable_requirements_degrades_to_totals_only(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """L5.3 Req 3: a prompt with no parseable `Requirements:` warns on totals, never crashes."""
    code, _seen, latest = _run_l53_case(
        tmp_path, monkeypatch, body=L53_NO_REQUIREMENTS_PROMPT
    )
    captured = capsys.readouterr()

    assert code == 0
    assert latest.status == state.SUCCEEDED
    assert L53_BUDGET_LINE_RE.search(captured.out), captured.out
    assert "over the conciseness budget" in captured.err
    # Totals only: the attribution sentence is absent, not an error.
    assert "longest:" not in captured.err, captured.err
    assert "requirement" not in captured.err, captured.err


def test_l53_check_reads_only_the_generated_prompt(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """L5.3 Req 1 trap: an over-budget sibling under docs/implementation-results/03-E4.1/ must not trip it."""
    code, _seen, latest = _run_l53_case(
        tmp_path,
        monkeypatch,
        body=L53_IN_BUDGET_PROMPT,
        sibling_prompts={"00-OLD-prompt.md": L53_OVER_BYTES_PROMPT},
    )
    captured = capsys.readouterr()

    assert code == 0
    assert latest.status == state.SUCCEEDED
    # The generated prompt is in budget, so the sibling must be ignored entirely.
    assert L53_BUDGET_LINE_RE.search(captured.out), captured.out
    assert "over the conciseness budget" not in captured.err, captured.err


def test_l53_unreadable_prompt_warns_and_never_fails_the_check(
    tmp_path: Path, capsys
) -> None:
    """L5.3 Req 3: a read/measure failure degrades to a warning, not a failed check."""
    path = tmp_path / "prompt.md"
    path.write_bytes(b"\xff\xfe not utf-8")

    reason = prompt_workflow._check_conciseness(
        path, "docs/implementation-results/03-E4.1/00-bad-prompt.md"
    )
    captured = capsys.readouterr()

    assert reason is None
    assert "skipping the check" in captured.err
    assert "budget:" not in captured.out


def test_l53_byte_budget_boundary_is_inclusive(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """L5.3: exactly 15000 UTF-8 bytes is allowed (the trip is strictly greater)."""
    prefix = "Requirements:\n1. "
    body = prefix + ("x" * (15000 - len(prefix.encode("utf-8")) - 1)) + "\n"
    assert len(body.encode("utf-8")) == 15000
    assert len(body.splitlines()) == 2

    code, seen, latest = _run_l53_case(tmp_path, monkeypatch, body=body)
    captured = capsys.readouterr()

    assert code == 0
    assert latest.status == state.SUCCEEDED
    assert "task-review-1" in [name for name, _, _ in seen]
    assert "over the conciseness budget" not in captured.err


def test_l53_line_budget_boundary_is_inclusive(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """L5.3: exactly 150 physical lines is allowed (the trip is strictly greater)."""
    body = "Requirements:\n1. x\n" + ("filler\n" * 148)
    assert len(body.splitlines()) == 150

    code, seen, latest = _run_l53_case(tmp_path, monkeypatch, body=body)
    captured = capsys.readouterr()

    assert code == 0
    assert latest.status == state.SUCCEEDED
    assert "task-review-1" in [name for name, _, _ in seen]
    assert "over the conciseness budget" not in captured.err


def test_l53_strict_over_line_budget_refuses_before_review(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """L5.3: strict mode refuses a line-only over-budget prompt before review."""
    code, seen, latest = _run_l53_case(
        tmp_path, monkeypatch, body=L53_OVER_LINES_PROMPT, strict=True
    )
    captured = capsys.readouterr()

    assert code == 1
    assert latest.status == state.FAILED
    assert "refusing (--strict)" in captured.err
    assert "requirement 1 (3 words)" in captured.err
    assert [name for name, _, _ in seen] == ["task-prompt"]
    assert latest.gates == []


def test_l53_equal_longest_requirements_are_all_named(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """L5.3: attribution names every requirement tied for the longest item."""
    body = "Requirements:\n" + "\n".join(
        [f"{number}. " + (f"word{number} " * 2000) for number in (1, 2)]
    )
    code, _seen, latest = _run_l53_case(tmp_path, monkeypatch, body=body)
    captured = capsys.readouterr()

    assert code == 0
    assert latest.status == state.SUCCEEDED
    assert "requirement 1 (2000 words)" in captured.err
    assert "requirement 2 (2000 words)" in captured.err


def test_l53_trailing_sections_end_the_requirements_list() -> None:
    """L5.3 (review follow-up #38): plain-label trailing sections are not item text.

    The task-prompt format separates Traps / Non-goals / Deliverables / Tests /
    Done-when with column-0 labels and bullets, not `#` headings; folding them into
    the last numbered item inflates its word count and misattributes the warning.
    """
    items = prompt_workflow._requirement_items(L53_TRAILING_SECTIONS_PROMPT)

    assert [number for number, _ in items] == [1, 2, 3]
    # The last item's word count excludes the trailing sections.
    assert items[-1] == (
        3,
        "Third requirement that is the truly longest one by word count.",
    )
    # An indented continuation line still joins its own item.
    assert items[1] == (2, "Second requirement with an indented continuation line.")
    # The longest is the truly longest item, not the last one inflated by the fold.
    assert prompt_workflow._longest_requirements(items) == [(3, 11)]


def test_l53_standard_format_over_budget_names_the_true_longest_requirement(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """L5.3 (review follow-up #38): a standard-format over-budget prompt warns truthfully.

    A prompt in the repo's standard shape (trailing sections after the list) that
    trips the byte budget must name requirement 2, the truly longest item, with its
    own word count — not the last item inflated by the folded Traps/Non-goals text.
    """
    code, _seen, latest = _run_l53_case(
        tmp_path, monkeypatch, body=L53_STANDARD_OVER_BYTES_PROMPT
    )
    captured = capsys.readouterr()

    assert code == 0
    assert latest.status == state.SUCCEEDED
    assert "over the conciseness budget" in captured.err
    assert (
        f"requirement 2 ({2 + L53_OVER_BYTES_PAD_WORDS} words)" in captured.err
    ), captured.err
    # The last item keeps its own word count, so it is never named here.
    assert "requirement 3 (" not in captured.err, captured.err
