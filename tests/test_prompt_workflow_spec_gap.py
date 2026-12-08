"""Prompt workflow: the G1.1 ``Kind:`` classification and spec-gap stop.

Split out of ``tests/test_prompt_workflow.py`` by area in 06-M1.2 (docs/specs/07-quality.md §15,
Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

from pathlib import Path

import pytest

from aidw import git, state
from aidw.paths import toolkit_root
from aidw.prompts import render_prompt_file
from aidw.workflows import prompt as prompt_workflow

from prompt_workflow_harness import (
    RUN_LABEL,
    TASK_REVIEW_BLOCKED_DEPENDENCY,
    TASK_REVIEW_CHANGES,
    _blocked_run,
    _explode_create,
    _fake_stages,
    _only_run,
    _patch_prompt_repo,
    _roots,
    _run_prompt,
    _runs_root,
    _task_worktree,
)


# --------------------------------------------------------------------------- #
# G1.1: the prompt review's `Kind:` classification (docs/specs/04-workflows.md §8.1, row Z18)
# --------------------------------------------------------------------------- #

#: A prompt-review finding whose defect only the cited spec or roadmap can close (G1.1):
#: editing the prompt cannot make the requirement true, so no fix batch may take it.
TASK_REVIEW_SPEC_GAP = """\
## Findings

```text
Priority: Must fix
Confidence: 5
Kind: spec-gap
What I found: The prompt requires a field the cited spec never defines.
Why it matters: The implementer would have to invent a schema decision.
Trigger and effect: Any implementation follows the invented field.
Where: docs/implementation-results/03-E4.1/03-E4.1-prompt.md, requirement 4; the cited spec section.
Suggested fix: Add the field to the spec first; the prompt cannot settle it.
```

## Verdict

Request changes — the spec must define the field before the prompt can.
"""


def _finding_block(*, priority: str, kind: str | None, what: str) -> str:
    """One reviewer finding block, with a `Kind:` line only when ``kind`` is not None."""
    lines = ["```text", f"Priority: {priority}", "Confidence: 4"]
    if kind is not None:
        lines.append(f"Kind: {kind}")
    lines += [
        f"What I found: {what}",
        "Why it matters: It matters.",
        "Trigger and effect: Always.",
        "Where: docs/implementation-results/03-E4.1/03-E4.1-prompt.md.",
        "Suggested fix: Fix it.",
        "```",
    ]
    return "\n".join(lines)


def _two_finding_review(*kinds: str | None) -> str:
    """A two-finding review whose findings carry the given kinds (``None`` = absent)."""
    blocks = [
        _finding_block(
            priority="Must fix" if index == 0 else "Could fix",
            kind=kind,
            what=f"Finding {index + 1} text.",
        )
        for index, kind in enumerate(kinds)
    ]
    return "## Findings\n\n" + "\n\n".join(blocks) + "\n\n## Verdict\n\nRequest changes\n"


def test_g11_spec_gap_review_stops_before_any_fix(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A `spec-gap` finding ends the run blocked, surfaced, with no fixer or reconcile."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_SPEC_GAP, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 3
    names = [name for name, _, _ in seen]
    assert names == ["task-prompt", "task-review-1"]
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    assert latest.resume == {}
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    assert gate.mechanism == "spec-gap"
    # The finding is surfaced in the reviewer's own block form, classification included.
    err = capsys.readouterr().err
    assert "spec-gap" in err
    assert "Kind: spec-gap" in err
    assert "What I found: The prompt requires a field the cited spec never defines." in err
    # No approve path ran, so the prompt stays uncommitted for a human.
    assert (
        git.status_short(
            _task_worktree(tmp_path), paths=["docs/implementation-results/03-E4.1/03-E4.1-prompt.md"]
        )
        != ""
    )


@pytest.mark.parametrize(
    "kind_line",
    ["", "Kind:", "Kind: nope"],
    ids=["missing", "empty", "unrecognised"],
)
def test_g11_unclassified_review_fails_closed(
    tmp_path: Path, monkeypatch, capsys, kind_line: str
) -> None:
    """A missing or unrecognised `Kind:` stops the run instead of reaching the fixer."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    body = TASK_REVIEW_SPEC_GAP.replace("Kind: spec-gap\n", f"{kind_line}\n" if kind_line else "")
    seen, fake = _fake_stages(body, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 3
    names = [name for name, _, _ in seen]
    assert names == ["task-prompt", "task-review-1"]
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    assert gate.mechanism == "unclassified"
    err = capsys.readouterr().err
    assert "unclassified" in err
    assert "What I found: The prompt requires a field the cited spec never defines." in err
    assert (
        git.status_short(
            _task_worktree(tmp_path), paths=["docs/implementation-results/03-E4.1/03-E4.1-prompt.md"]
        )
        != ""
    )


def test_g11_unclassified_precedes_the_unparseable_fallback(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Classification is checked before malformed priority takes the old fallback path."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    body = TASK_REVIEW_SPEC_GAP.replace("Priority: Must fix", "Priority: Urgent").replace(
        "Kind: spec-gap", "Kind: nope"
    )
    seen, fake = _fake_stages(body, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 3
    assert [name for name, _, _ in seen] == ["task-prompt", "task-review-1"]
    gate = [g for g in state.list_runs(_runs_root(tmp_path))[-1].gates if g.name == "approve-task-prompt"][-1]
    assert gate.mechanism == "unclassified"
    err = capsys.readouterr().err
    assert "unclassified" in err
    assert "What I found: The prompt requires a field the cited spec never defines." in err


def test_g11_an_unclassified_finding_wins_over_a_spec_gap(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Ordering: a review whose classification cannot be trusted stops as unclassified."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    body = _two_finding_review("spec-gap", "nope")
    seen, fake = _fake_stages(body, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 3
    assert [name for name, _, _ in seen] == ["task-prompt", "task-review-1"]
    gate = [g for g in state.list_runs(_runs_root(tmp_path))[-1].gates if g.name == "approve-task-prompt"][-1]
    assert gate.mechanism == "unclassified"
    err = capsys.readouterr().err
    assert "unclassified" in err
    assert "Finding 2 text." in err


def test_g11_resolved_spec_gap_is_never_cleared_by_its_verdict(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A per-finding `resolved` verdict cannot clear a `spec-gap` classification."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    finding = _finding_block(
        priority="Must fix",
        kind="spec-gap",
        what="The prompt requires a field the cited spec never defines.",
    )
    finding = finding.replace(
        "```\n", "Verdict on this finding: resolved\n```\n", 1
    )
    body = f"## Findings\n\n{finding}\n\n## Verdict\n\nApprove\n"
    seen, fake = _fake_stages(body, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 3
    assert [name for name, _, _ in seen] == ["task-prompt", "task-review-1"]
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    assert gate.mechanism == "spec-gap"
    assert "M2" not in capsys.readouterr().err


def test_g11_a_spec_gap_wins_over_an_approve_verdict(
    tmp_path: Path, monkeypatch
) -> None:
    """Classification is checked before M2's approve branch: a spec-gap is not approved."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    body = TASK_REVIEW_CHANGES.replace("Kind: prompt-gap", "Kind: spec-gap")
    seen, fake = _fake_stages(body + "\n**Verdict: Approve**\n", approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 3
    assert [name for name, _, _ in seen] == ["task-prompt", "task-review-1"]
    gate = [g for g in state.list_runs(_runs_root(tmp_path))[-1].gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    assert gate.mechanism == "spec-gap"
    # The M2 branch would also be denied, but with `review-loop`; this proves precedence.
    assert "verdict=Approve" in gate.detail


def test_g11_a_spec_gap_wins_over_a_blocked_verdict(tmp_path: Path, monkeypatch) -> None:
    """A spec-gap is the more actionable stop even when the reviewer said `Blocked`."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    body = TASK_REVIEW_BLOCKED_DEPENDENCY.replace("Kind: prompt-gap", "Kind: spec-gap")
    seen, fake = _fake_stages(body, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=False
    )

    assert code == 3
    assert [name for name, _, _ in seen] == ["task-prompt", "task-review-1"]
    gate = [g for g in state.list_runs(_runs_root(tmp_path))[-1].gates if g.name == "approve-task-prompt"][-1]
    assert gate.mechanism == "spec-gap"
    assert "verdict=Blocked" in gate.detail


@pytest.mark.parametrize("mechanism", ["spec-gap", "unclassified"])
def test_g11_classification_stops_are_not_resume_fix_cycles(mechanism: str) -> None:
    """W1 must refuse both classification stops rather than offering a fixer continuation."""
    run = state.RunState(
        run_id="20260101T000000Z-g11-prompt",
        workflow="prompt",
        created_at=state.utcnow_iso(),
        repo_root=".",
    )
    run.record_gate(
        state.GateRecord(
            name=prompt_workflow.GATE,
            decision="denied",
            mechanism=mechanism,
            at=state.utcnow_iso(),
        )
    )

    assert prompt_workflow.review_loop_block(run) is False
    assert f"mechanism `{mechanism}`" in prompt_workflow.blocked_resume_reason(run)


def test_g11_prompt_gap_findings_keep_the_existing_fix_loop(
    tmp_path: Path, monkeypatch
) -> None:
    """`prompt-gap` findings are fixed exactly as before: no classification stop."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    assert [name for name, _, _ in seen] == [
        "task-prompt",
        "task-review-1",
        "task-review-fixes-1-1",
        "task-review-fixes-1-2",
        "task-review-fixes-1-3",
        "task-review-reconcile-1",
        "task-review-2",
    ]
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "approved"
    assert not any(
        g.decision == "denied" and g.mechanism in ("spec-gap", "unclassified")
        for g in latest.gates
    )


def test_g11_rendered_reviewer_prompt_requires_kind_and_a_full_re_read() -> None:
    """G1.1 req 1/7: the prompt is the contract the reviewer and parser share."""
    rendered = render_prompt_file(
        toolkit_root() / "prompts" / "task-review.md",
        ["docs/implementation-results/03-E4.1/03-E4.1-prompt.md"],
    )

    format_block = rendered.split("```text", 1)[1].split("```", 1)[0]
    labels = [
        f"{line.split(':', 1)[0]}:" for line in format_block.splitlines() if ":" in line
    ]
    assert "Kind:" in labels
    assert labels[labels.index("Confidence:") + 1] == "Kind:"
    assert "Kind: spec-gap / prompt-gap" in rendered
    # Both classes are defined in one line each, in the prompt's own words.
    assert "`spec-gap`: a defect only the cited specification or roadmap can close" in rendered
    assert "`prompt-gap`: a defect the prompt itself can close" in rendered
    assert "A finding without a valid `Kind:` is not a complete review" in rendered
    # "Keep the labels plain" is extended to the new label (no bold, no backticks).
    plain = rendered.split("Keep the labels plain", 1)[1].split("\n\n", 1)[0]
    assert "`Kind:`" in plain
    # Requirement 7: a grep/diff-only re-read of a previously flagged section is not proof.
    assert "re-read the previously flagged material in full" in rendered
    assert "never sufficient to approve" in rendered


def test_g11_task_reviewer_context_mirrors_kind_and_stays_read_only() -> None:
    """G1.1 req 6: the agent context states the requirement without widening its boundary."""
    agent_md = (
        toolkit_root() / "agents" / "task-reviewer" / "AGENTS.md"
    ).read_text(encoding="utf-8")

    assert "`Kind:`" in agent_md
    assert "`spec-gap`" in agent_md and "`prompt-gap`" in agent_md
    assert "not a\n  complete review" in agent_md
    # The read-only boundary is unchanged, not relaxed by the new output requirement.
    assert "Read-only" in agent_md


# --------------------------------------------------------------------------- #
# Z89: settling a recorded spec-gap stop through `--from-prompt`
# --------------------------------------------------------------------------- #

#: The canonical prompt path inside the task worktree — what the author writes, and what a
#: blocked run leaves uncommitted (so a continuation must clear it first).
PROMPT_REL = "docs/implementation-results/03-E4.1/03-E4.1-prompt.md"

#: Repo-relative path of the operator-supplied prompt inside the task worktree (X3.2 req 3).
SUPPLIED_PROMPT_REL = "supplied-prompt.md"


def _round_two_review(verdict: str, *, kind: str | None = "spec-gap") -> str:
    """A round-2 review re-assessing the round-1 finding, as the Z8 protocol requires.

    The delta brief re-emits the previous finding in the reviewer's own block form, ``Kind:``
    included (G1.1), so a compliant re-assessment restates the block and adds its verdict —
    the shape that made the stop re-fire on every continuation before Z89.
    """
    finding = TASK_REVIEW_SPEC_GAP.split("```text\n", 1)[1].split("\n```", 1)[0]
    if kind is None:
        finding = finding.replace("Kind: spec-gap\n", "")
    return (
        "## Previous-review findings — per-finding verdicts\n\n"
        f"```text\n{finding}\nVerdict on this finding: {verdict}\n```\n\n"
        "## New findings\n\nNo new findings.\n\n## Verdict\n\nApprove\n"
    )


def _continue_recorded_spec_gap(
    tmp_path: Path, monkeypatch, review_body: str
) -> tuple[int, list[tuple[str, list[str], str]], state.RunState]:
    """Stop on a spec-gap, then re-review operator-supplied content (H1.3 / Z89)."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, first = _fake_stages(TASK_REVIEW_SPEC_GAP, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, first)
    stop = blocked.gates[-1]
    assert (stop.name, stop.decision, stop.mechanism) == (
        prompt_workflow.GATE,
        "denied",
        "spec-gap",
    )
    # The blocked run never commits, so the canonical path is dirty; `--from-prompt`
    # refuses to copy over it (docs/specs/06-configuration.md §13). Clear it as an
    # operator would, and supply the new content repo-relatively.
    (_task_worktree(tmp_path) / PROMPT_REL).unlink()
    (_task_worktree(tmp_path) / SUPPLIED_PROMPT_REL).write_text(
        "supplied prompt body\n", encoding="utf-8"
    )
    seen, second = _fake_stages(review_body, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", second)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(
        tmp_path, from_prompt=Path(SUPPLIED_PROMPT_REL), approve_all=True
    )
    return code, seen, blocked


def test_z89_a_recorded_spec_gap_stop_lets_a_later_round_clear_it(
    tmp_path: Path, monkeypatch
) -> None:
    """Z89: after the human settles the gap, the re-review's `resolved` verdict approves.

    The trigger is the live dead end: the round-2 delta brief re-presents the spec-gap with
    its `Kind:`, so without the carve-out a compliant `resolved` re-assessment re-fired the
    stop and `--from-prompt` could never complete. `--resume` still refuses this block.
    """
    code, seen, blocked = _continue_recorded_spec_gap(
        tmp_path, monkeypatch, _round_two_review("resolved")
    )

    assert code == 0
    assert [name for name, _variables, _extra in seen] == ["task-review-1"]
    continued = _only_run(tmp_path)
    assert continued.run_id == blocked.run_id
    assert continued.status == state.SUCCEEDED
    assert continued.task["from_prompt"]["path"].endswith(SUPPLIED_PROMPT_REL)
    # The recorded stop stays as history; the continuation's post-loop gate is an approval
    # (the optional gate is off by default, so its auto-decision is the one recorded).
    assert [gate.mechanism for gate in continued.gates if gate.decision == "denied"] == [
        "spec-gap"
    ]
    assert continued.gates[-1].decision == "approved"
    assert continued.gates[-1].mechanism != "spec-gap"


def test_z89_an_unresolved_spec_gap_still_stops_on_a_continuation(
    tmp_path: Path, monkeypatch
) -> None:
    """Only `resolved` clears a recorded spec-gap: `not resolved` keeps the stop."""
    code, seen, _blocked = _continue_recorded_spec_gap(
        tmp_path, monkeypatch, _round_two_review("not resolved")
    )

    assert code == 3
    assert [name for name, _variables, _extra in seen] == ["task-review-1"]
    continued = _only_run(tmp_path)
    assert continued.status == state.BLOCKED
    gate = continued.gates[-1]
    assert (gate.decision, gate.mechanism) == ("denied", "spec-gap")


def test_z89_an_unclassified_finding_is_never_cleared_by_a_continuation(
    tmp_path: Path, monkeypatch
) -> None:
    """Z89 scopes the carve-out to `spec-gap`: an unclassifiable finding still fails closed."""
    code, seen, _blocked = _continue_recorded_spec_gap(
        tmp_path, monkeypatch, _round_two_review("resolved", kind=None)
    )

    assert code == 3
    assert [name for name, _variables, _extra in seen] == ["task-review-1"]
    continued = _only_run(tmp_path)
    assert continued.status == state.BLOCKED
    gate = continued.gates[-1]
    assert (gate.decision, gate.mechanism) == ("denied", "unclassified")
