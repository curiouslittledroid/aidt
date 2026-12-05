"""Prompt workflow: the review/fix revision loop — verdicts, delta briefs, the
terminal review, reconcile, and the recorded per-round outcome.

Split out of ``tests/test_prompt_workflow.py`` by area in 06-M1.2 (docs/specs/07-quality.md §15,
Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from aidw import git, state
from aidw import stage_registry
from aidw.paths import ToolkitPaths, toolkit_root
from aidw.prompts import render_prompt_file
from aidw.workflows import prompt as prompt_workflow

from prompt_workflow_harness import (
    RUN_LABEL,
    TASK_REVIEW_BLOCKED_DEPENDENCY,
    TASK_REVIEW_BOLD,
    TASK_REVIEW_CHANGES,
    TASK_REVIEW_UNPARSEABLE,
    _extra_for,
    _fake_stages,
    _init_repo,
    _patch_prompt_repo,
    _roots,
    _run_log,
    _runs_root,
    _task_worktree,
    _write_ready_preflight_report,
)


TASK_REVIEW_MULTI_COULD = """\
## Findings

```text
Priority: Must fix
Confidence: 5
Kind: prompt-gap
What I found: The survey function name is wrong.
Why it matters: Callers cannot compile.
Trigger and effect: Any implementation.
Where: docs/task-prompts/03-E4.1-prompt.md, requirement 2.
Suggested fix: Use the real exported name.
```

```text
Priority: Could fix
Confidence: 3
Kind: prompt-gap
What I found: The prose is repetitive.
Why it matters: Slightly harder to read.
Trigger and effect: None.
Where: docs/task-prompts/03-E4.1-prompt.md, Context.
Suggested fix: Tighten the paragraph.
```

```text
Priority: Could fix
Confidence: 3
Kind: prompt-gap
What I found: The example path is stale.
Why it matters: Minor confusion.
Trigger and effect: None.
Where: docs/task-prompts/03-E4.1-prompt.md, Examples.
Suggested fix: Point at the current directory.
```

## Verdict

Request changes — one must-fix item.
"""


def test_approval_gate_defaults_to_not_required(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Without --require-approval the gate is auto-approved and recorded."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=False
    )

    assert code == 0
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "approved"
    assert gate.mechanism == "optional (default)"
    # L4.2: approve on review 1 records the full summary (one round, no fix batch).
    # The fake's approving round carries no findings block, so ``len(findings)`` is 0.
    for token in (
        "verdict=Approve",
        "rounds=1",
        "revisions=0",
        "findings=0",
        "fixes=0",
        "approved=yes",
        "fixes_after_last_review=no",
    ):
        assert token in gate.detail
    captured = capsys.readouterr()
    assert "gate approve-task-prompt denied" not in captured.err
    # The per-round count line reaches stdout, not only run.log.
    assert "round 1: findings=0 fixes=0" in captured.out
    assert "verdict=Approve" in _run_log(tmp_path, latest.run_id)


def test_approval_gate_can_be_required(
    tmp_path: Path, monkeypatch
) -> None:
    """--require-approval pauses; a non-interactive session fails closed."""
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
        approve_all=False,
        require_approval=True,
    )

    assert code == 3
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"


def test_review_fix_loop_fixes_blocking_individually_and_batches_could_fix(
    tmp_path: Path, monkeypatch, capsys
) -> None:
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
    fixes = [item for item in seen if item[0].startswith("task-review-fixes")]
    assert all(vars_ == ["docs/task-prompts/03-E4.1-prompt.md"] for _, vars_, _ in fixes)
    assert "Review finding 1 of 3 to address" in fixes[0][2]
    assert "Review finding 2 of 3 to address" in fixes[1][2]
    assert "Suggested fix: Add one line recording the out-of-scope decision." in fixes[1][2]
    # The non-blocking could-fix finding is batched into a single stage of its own.
    # L2.4 prepends the evidence pointer, so the combined block follows it.
    assert "## Non-blocking (could-fix) review finding to address together" in fixes[2][2]
    assert fixes[2][2].index("## Evidence bundle") < fixes[2][2].index(
        "## Non-blocking (could-fix) review finding to address together"
    )
    assert "Suggested fix: Pick one consumer-import strategy and align them." in fixes[2][2]
    assert "Add the path update to the deliverables." not in fixes[2][2]
    # Every author, review, fix, and reconcile stage must stay in the created worktree;
    # `P0` (07-C8.2) runs in the control worktree, before that worktree exists.
    worktree = _task_worktree(tmp_path)
    assert fake.repo_roots[0] == tmp_path
    assert all(root == worktree for root in fake.repo_roots[1:])

    out = capsys.readouterr().out
    assert "verdict: Request changes — 3 findings (2 should-fix, 1 could-fix)" in out
    assert "fix 1.1/3: The deliverable leaves a stale path reference [should-fix]" in out
    assert "fix 1.2/3: The prompt is silent on matrix coverage [should-fix]" in out
    assert "fix 1.3/3: 1 could-fix finding combined" in out
    assert "stages/task-review-1.out.txt" in out


def test_multiple_could_fix_findings_share_one_stage(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_MULTI_COULD)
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
        "task-review-reconcile-1",
        "task-review-2",
    ]
    combined = seen[3][2]
    assert "The review raised 2 non-blocking findings." in combined
    assert "Tighten the paragraph." in combined
    assert "Point at the current directory." in combined
    assert "Use the real exported name." not in combined
    out = capsys.readouterr().out
    assert "fix 1.1/2: The survey function name is wrong [must-fix]" in out
    assert "fix 1.2/2: 2 could-fix findings combined" in out


def test_could_fix_only_review_still_runs_one_combined_stage(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    only_could = "\n".join(
        [line for line in TASK_REVIEW_MULTI_COULD.splitlines() if "Must fix" not in line]
    ).replace("one must-fix item.", "two could-fix items.")
    seen, fake = _fake_stages(only_could)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    assert [name for name, _, _ in seen] == [
        "task-prompt",
        "task-review-1",
        "task-review-fixes-1-1",
        "task-review-reconcile-1",
        "task-review-2",
    ]
    out = capsys.readouterr().out
    assert "fix 1.1/1: 2 could-fix findings combined" in out


def test_review_fix_loop_falls_back_to_one_combined_stage(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_UNPARSEABLE)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    assert [name for name, _, _ in seen] == [
        "task-prompt",
        "task-review-1",
        "task-review-fixes-1",
        "task-review-reconcile-1",
        "task-review-2",
    ]
    combined = seen[2][2]
    # L2.4 prepends the evidence pointer, so the whole-review block follows it.
    assert "## Review findings to address" in combined
    assert combined.index("## Evidence bundle") < combined.index(
        "## Review findings to address"
    )
    out = capsys.readouterr().out
    assert "did not parse cleanly" in out


def test_bold_review_drives_per_finding_fixes(tmp_path: Path, monkeypatch, capsys) -> None:
    """Regression: bold label lines must not silently fall back to one combined stage."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_BOLD)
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
        "task-review-reconcile-1",
        "task-review-2",
    ]
    out = capsys.readouterr().out
    assert "verdict: Request changes — 2 findings (1 should-fix, 1 could-fix)" in out
    assert "did not parse cleanly" not in out
    assert "fix 1.1/2: The importer enumeration" in out
    assert "fix 1.2/2: 1 could-fix finding combined" in out


def test_failed_fix_stage_stops_the_run(tmp_path: Path, monkeypatch) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    from aidw.state import FAILED

    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, fix_status=FAILED)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 1
    assert "task-review-fixes-1-1" in [name for name, _, _ in seen]
    assert "task-review-fixes-1-2" not in [name for name, _, _ in seen]
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.FAILED
    assert latest.resume == {"next_stage": "task-review-fixes-1-1"}
    # A verdict-less failure exit records no gate and writes no summary line (Req 3).
    assert not any(g.name == "approve-task-prompt" for g in latest.gates)
    log = _run_log(tmp_path, latest.run_id)
    assert "approved=" not in log
    assert "fixes_after_last_review" not in log


def test_failed_fix_round_prints_no_predicted_round_line(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A fixing round's stdout line waits for its fix batch (review follow-up #31).

    ``fixes=`` is predicted before the batch runs; printed there it would overstate a
    run that dies mid-batch — ``state.json`` would hold fewer ``task-review-fixes-*``
    stages than the line claims. Recorded after the batch (and its reconcile) instead,
    a FAILED exit prints no round line at all, like every other verdict-less exit.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    from aidw.state import FAILED

    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, fix_status=FAILED)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )
    captured = capsys.readouterr()

    assert code == 1
    # TASK_REVIEW_CHANGES plans three fix stages (2 blocking + 1 combined); the first
    # fails, so the run stops before the second and never reaches the reconcile.
    names = [name for name, _, _ in seen]
    assert "task-review-fixes-1-1" in names
    assert "task-review-fixes-1-2" not in names
    # The predicted count must not reach stdout: no round line on the FAILED path.
    assert "round 1: findings=3 fixes=3" not in captured.out
    assert "round 1:" not in captured.out


TASK_REVIEW_BLOCKED = """\
## Findings

```text
Priority: Must fix
Confidence: 5
Kind: prompt-gap
What I found: A material ambiguity the prompt cannot settle.
Why it matters: An implementer would have to guess a schema decision.
Trigger and effect: Always.
Where: docs/task-prompts/03-E4.1-prompt.md.
Suggested fix: The owner must decide it.
```

## Verdict

Blocked — a human must settle the schema decision.
"""


#: A Blocked verdict without a parseable findings block must not fall through to the
#: single whole-review fallback fixer (L2.1).
TASK_REVIEW_BLOCKED_NO_FINDINGS = """\
## Verdict

Blocked — the dependency implementation is unmerged and requires an owner decision.
"""


def test_third_review_is_terminal_and_residual_request_changes_fails_closed(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The default `max_revisions` (3) runs three review rounds; the third is review-only,
    so a residual `Request changes` fails closed with review-3's findings and no round-3 fixes."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 3
    names = [name for name, _, _ in seen]
    # Two fix batches (rounds 1 and 2) + two reconciles, then the terminal review-3:
    # no `task-review-fixes-3-*`, no `task-review-reconcile-3`, no review-4.
    assert names == [
        "task-prompt",
        "task-review-1",
        "task-review-fixes-1-1",
        "task-review-fixes-1-2",
        "task-review-fixes-1-3",
        "task-review-reconcile-1",
        "task-review-2",
        "task-review-fixes-2-1",
        "task-review-fixes-2-2",
        "task-review-fixes-2-3",
        "task-review-reconcile-2",
        "task-review-3",
    ]
    assert not any(name.startswith("task-review-fixes-3") for name in names)
    assert "task-review-reconcile-3" not in names
    assert "task-review-4" not in names
    # The two keeps: review-1's batch sits before review-2, review-2's before review-3.
    assert names.index("task-review-fixes-1-3") < names.index(
        "task-review-reconcile-1"
    ) < names.index("task-review-2")
    assert names.index("task-review-fixes-2-3") < names.index(
        "task-review-reconcile-2"
    ) < names.index("task-review-3")

    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    # L4.2 reverses L4.1's "no gate record": the terminal `Request changes` records
    # `approve-task-prompt` with `decision=denied` and the full per-round summary, so the
    # verdict is readable from state.json without opening any stage `.out.txt`.
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    for token in (
        "verdict=Request changes",
        "rounds=3",
        "revisions=2",
        "max_revisions=3",
        "findings=3/3/3",
        "fixes=3/3/0",
        "approved=no",
        "fixes_after_last_review=no",
    ):
        assert token in gate.detail
    log = _run_log(tmp_path, latest.run_id)
    assert "findings=3/3/3" in log
    assert "fixes=3/3/0" in log
    assert "run BLOCKED" in log

    captured = capsys.readouterr()
    # Per-round counts reach stdout, not only run.log.
    assert "round 1: findings=3 fixes=3" in captured.out
    assert "round 3: findings=3 fixes=0" in captured.out
    # The terminal review itself, rather than an earlier round, is the residual evidence
    # shown to the human; the old unreviewed-acceptance line is gone.
    assert "The deliverable leaves a stale path reference." in captured.err
    assert "<!-- review round 3 -->" in captured.err
    assert "revision budget spent" not in captured.out
    # Fixes from rounds 1 and 2 remain as uncommitted human-review material, but no
    # round-3 fix was applied before the fail-closed return (docs/specs/04-workflows.md §8.1, G2).
    worktree = _task_worktree(tmp_path)
    prompt_path = worktree / "docs" / "task-prompts" / "03-E4.1-prompt.md"
    prompt = prompt_path.read_text(encoding="utf-8")
    assert "<!-- fix round 1 -->" in prompt
    assert "<!-- fix round 2 -->" in prompt
    assert "<!-- fix round 3 -->" not in prompt
    assert git.status_short(worktree, paths=["docs/task-prompts/03-E4.1-prompt.md"]) != ""


def test_approve_on_the_terminal_review_succeeds(
    tmp_path: Path, monkeypatch
) -> None:
    """`Approve` on review-3 (after two fix batches) still succeeds, review-3 last."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=3)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    names = [name for name, _, _ in seen]
    assert names[-1] == "task-review-3"
    assert not any(name.startswith("task-review-fixes-3") for name in names)
    assert "task-review-4" not in names

    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.SUCCEEDED
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "approved"
    assert "verdict=Approve" in gate.detail
    # ``revisions`` counts fix batches, so a 3-review success reports 2.
    assert "revisions=2" in gate.detail
    assert "assumed_ok" not in gate.detail
    # Rounds 1-2 fix the three-finding review; the approving review-3 body carries no
    # findings block, so its count is 0 (Req 1: 0 only when nothing parsed).
    for token in (
        "rounds=3",
        "findings=3/3/0",
        "fixes=3/3/0",
        "approved=yes",
        "fixes_after_last_review=no",
    ):
        assert token in gate.detail
    assert "verdict=Approve" in _run_log(tmp_path, latest.run_id)


def test_approve_with_blocking_findings_fails_closed(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """M2: `Approve` contradicting its own must-fix findings is not an approval.

    E4.5b regression (2026-11-04): the loop broke on `Approve` before partitioning, so a
    `Must fix` finding was dropped, no fix stage ran, the gate was approved, and the
    reviewed prompt was committed.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    body = TASK_REVIEW_CHANGES + "\n**Verdict: Approve**\n"
    seen, fake = _fake_stages(body, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 3
    # The contradiction stops the loop before any rework or second review.
    assert [name for name, _, _ in seen] == ["task-prompt", "task-review-1"]
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    assert "verdict=Approve" in gate.detail
    assert "fixes=0" in gate.detail
    # The findings are handed to the human, not silently dropped.
    captured = capsys.readouterr()
    assert "approved but reported 2 blocking finding(s)" in captured.err
    assert "2 should-fix" in captured.err
    assert "The deliverable leaves a stale path reference." in captured.err
    # X2.1: the same stop names how many blocking findings carry no parsed verdict — here
    # both, because this review states no per-finding verdict line at all. The diagnosis is
    # appended, never a replacement: the base message and breakdown above are unchanged.
    assert (
        "2 carry no recognised Verdict on this finding: line, so their verdicts were never "
        "read" in captured.err
    )
    assert "unparsed_resolutions=2" in gate.detail
    assert "unparsed_resolutions=0" not in gate.detail
    # The same M2-only diagnosis reaches stdout and the persisted run log through the
    # shared `_loop_summary`, not just the stderr message and gate detail.
    assert "approve-task-prompt: " in captured.out
    assert "unparsed_resolutions=2" in captured.out
    assert "unparsed_resolutions=2" in _run_log(tmp_path, latest.run_id)
    # An unsettled review must not leave the prompt committed.
    worktree = _task_worktree(tmp_path)
    assert git.status_short(worktree, paths=["docs/task-prompts/03-E4.1-prompt.md"]) != ""


# ── X2.1: the resolution-verdict label and M2's diagnosis (docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z25) ──────
#
# The live `20261128T110942Z-04-B2.1-prompt` run restated both previous findings, reported
# `No new findings` and returned `Verdict: Approve` — and the run still stopped BLOCKED with
# `approved but reported 2 blocking finding(s)`, because the reviewer wrote the natural
# `Resolution verdict: resolved` and the parser recognised only `Verdict on this finding`.
# These are the workflow-level regressions: that review now approves, and every verdict that
# genuinely keeps a finding blocking still stops.

#: Round 2 restates round 1's two blocking findings under ``{first}``/``{second}`` verdict
#: lines, carries no new finding, and declares `Approve` (M3's declaration line). `Kind:` stays
#: present so the classification stop cannot pre-empt the branch under test (G1.1).
X21_ROUND_TWO_TEMPLATE = """\
## Previous-review findings — per-finding verdicts

Priority: Should fix
Confidence: 4
Kind: prompt-gap
What I found: The deliverable leaves a stale path reference.
Why it matters: A reviewer lands on a missing file.
Trigger and effect: After the rename the pointer is dead.
Where: docs/task-prompts/03-E4.1-prompt.md, Deliverables.
Suggested fix: Add the path update to the deliverables.
{first}

Priority: Should fix
Confidence: 4
Kind: prompt-gap
What I found: The prompt is silent on matrix coverage.
Why it matters: A convention-mandated check is skipped silently.
Trigger and effect: The implementer omits the matrix review.
Where: docs/task-prompts/03-E4.1-prompt.md, requirement 7.
Suggested fix: Add one line recording the out-of-scope decision.
{second}

## New findings

No new findings.

Verdict: Approve — both prior findings resolved, no new defects.
"""


def _x21_round_two(verdict_line: str) -> str:
    """Round 2 with both previous findings restated under the same verdict line."""
    return X21_ROUND_TWO_TEMPLATE.format(first=verdict_line, second=verdict_line)


#: The reported review: `Resolution verdict: resolved` + `Verdict: Approve` must continue.
X21_REPORTED_ROUND = _x21_round_two(
    "Resolution verdict: resolved. The deliverables now carry the renamed path."
)

#: Every verdict that keeps the findings blocking, with the parsed-resolution count M2 must
#: report. `not resolved` / `newly contradicted` parse, so nothing was unread (0); an absent
#: line and an unrecognised value both leave `resolution == ""` (2).
X21_STOPPING_ROUNDS = (
    (
        "not-resolved",
        _x21_round_two("Resolution verdict: not resolved. The path reference is still stale."),
        0,
    ),
    (
        "newly-contradicted",
        _x21_round_two(
            "Resolution verdict: newly contradicted. The fix broke the citation."
        ),
        0,
    ),
    ("absent", _x21_round_two(""), 2),
    (
        "unrecognised-value",
        _x21_round_two("Resolution verdict: partially addressed, see above."),
        2,
    ),
)

X21_ROUND_ONE_STAGES = [
    "task-prompt",
    "task-review-1",
    "task-review-fixes-1-1",
    "task-review-fixes-1-2",
    "task-review-fixes-1-3",
    "task-review-reconcile-1",
]


def _run_x21_round_two(tmp_path: Path, monkeypatch, body: str):
    """Run the prompt workflow with ``body`` as round 2's review, returning (seen, code)."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(
        TASK_REVIEW_CHANGES, approve_review=None, round_bodies={2: body}
    )
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )
    return seen, code


def test_x21_resolution_verdict_alias_continues_the_loop(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The reported review now approves: no M2 stop, no extra fix batch, prompt committed."""
    seen, code = _run_x21_round_two(tmp_path, monkeypatch, X21_REPORTED_ROUND)

    assert code == 0
    assert [name for name, _, _ in seen] == [*X21_ROUND_ONE_STAGES, "task-review-2"]
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "approved"
    assert "verdict=Approve" in gate.detail
    # Round 1 raised three findings, round 2 restated two: the counts are recorded, and M2's
    # diagnosis is absent because this exit is an approval (every other exit is unchanged).
    assert "findings=3/2" in gate.detail
    assert "unparsed_resolutions" not in gate.detail
    assert "approved but reported" not in capsys.readouterr().err
    # M2's stop is not what ended the run, so the prompt was committed, not stranded.
    worktree = _task_worktree(tmp_path)
    assert git.status_short(worktree, paths=["docs/task-prompts/03-E4.1-prompt.md"]) == ""


def test_x21_rendered_reviewer_prompt_names_the_verdict_label_for_later_rounds() -> None:
    """X2.1 req 3: the plain-label paragraph names the fourth label, scoped after round 1.

    The label must not read as a round-1 requirement — round 1 has no previous finding to
    resolve — and the finding-format block keeps exactly its eight pre-existing labels, so the
    ``_LABELS`` contract and the block ``test_g11_rendered_reviewer_prompt_requires_kind...``
    pins cannot drift apart.
    """
    rendered = render_prompt_file(
        toolkit_root() / "prompts" / "task-review.md",
        ["docs/task-prompts/03-E4.1-prompt.md"],
    )
    plain = " ".join(rendered.split("Keep the labels plain", 1)[1].split("\n\n", 1)[0].split())

    assert "`Verdict on this finding: <resolved|not resolved|newly contradicted>`" in plain
    assert "fourth plain label" in plain
    assert "On any round after the first" in plain
    assert "Round 1 has no previous finding" in plain
    # The format block is unchanged: the verdict label is not one of its finding fields.
    format_block = rendered.split("```text", 1)[1].split("```", 1)[0]
    labels = [
        f"{line.split(':', 1)[0]}:" for line in format_block.splitlines() if ":" in line
    ]
    assert "Verdict on this finding:" not in labels


@pytest.mark.parametrize(
    ("variant", "body", "unparsed"), X21_STOPPING_ROUNDS, ids=[row[0] for row in X21_STOPPING_ROUNDS]
)
def test_x21_fail_closed_variants_still_stop(
    tmp_path: Path, monkeypatch, capsys, variant: str, body: str, unparsed: int
) -> None:
    """Z8 preserved end to end: only `resolved` clears a finding, and M2 says why it stopped."""
    seen, code = _run_x21_round_two(tmp_path, monkeypatch, body)

    assert code == 3, variant
    # The loop reached round 2 and stopped there — before any round-2 fix stage.
    assert [name for name, _, _ in seen] == [*X21_ROUND_ONE_STAGES, "task-review-2"], variant
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED, variant
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied", variant
    assert gate.mechanism == "review-loop", variant
    captured = capsys.readouterr()
    assert "approved but reported 2 blocking finding(s)" in captured.err, variant
    assert "2 should-fix" in captured.err, variant
    assert (
        f"{unparsed} carry no recognised Verdict on this finding: line, so their verdicts "
        "were never read" in captured.err
    ), variant
    assert f"unparsed_resolutions={unparsed}" in gate.detail, variant


def test_ambiguous_verdict_still_reworks_and_never_approves(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """M2 keeps L4.2's ambiguous-round behaviour: rework, then fail closed at the end.

    Only the *contradiction* (``Approve`` plus blocking findings) stops the loop early.
    A verdict-less review is still reworked and still cannot approve.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    body = TASK_REVIEW_CHANGES.replace(
        "## Verdict\n\nRequest changes — two should-fix items remain.\n", ""
    )
    seen, fake = _fake_stages(body, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 3
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    assert "verdict=ambiguous" in gate.detail
    assert "approved=no" in gate.detail
    assert "verdict: ambiguous" in capsys.readouterr().out


def test_approve_with_only_could_fix_findings_is_still_an_approval(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """M2 must not turn non-blocking nits into a stop: only blocking findings contradict."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    only_could = "\n".join(
        [line for line in TASK_REVIEW_MULTI_COULD.splitlines() if "Must fix" not in line]
    )
    seen, fake = _fake_stages(only_could + "\n**Verdict: Approve**\n", approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    assert [name for name, _, _ in seen] == ["task-prompt", "task-review-1"]
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "approved"
    assert "verdict=Approve" in gate.detail
    assert "fixes=0" in gate.detail


#: The delta-brief diff prefix (``_DIFF_TMP_PREFIX``) is the only temp directory these
#: assertions are about. 07-C8.2's `P0` stage creates and removes its own throwaway run root
#: through the same ``mkdtemp`` seam, so the recorder filters on the prefix rather than
#: counting every call.
_DIFF_TMP_PREFIX = prompt_workflow._DIFF_TMP_PREFIX


def _record_temp_dirs(monkeypatch) -> list[Path]:
    """Record every delta-brief temp directory, to assert its cleanup (L2.3)."""
    created: list[Path] = []
    real_mkdtemp = prompt_workflow.mkdtemp

    def recording_mkdtemp(*args, **kwargs):
        path = Path(real_mkdtemp(*args, **kwargs))
        if path.name.startswith(_DIFF_TMP_PREFIX):
            created.append(path)
        return path

    monkeypatch.setattr(prompt_workflow, "mkdtemp", recording_mkdtemp)
    return created


def test_first_review_round_is_unprimed(tmp_path: Path, monkeypatch) -> None:
    """Round 1 stays findings-unprimed; it still receives its evidence pointer (L2.4).

    L2.3's "unprimed" guarantee is about *prior findings*, not the gathered context the
    reviewer already reads through its Scope step, so the evidence pointer is allowed.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    assert [name for name, _, _ in seen] == ["task-prompt", "task-review-1"]
    _, variables, extra = next(item for item in seen if item[0] == "task-review-1")
    assert variables == ["docs/task-prompts/03-E4.1-prompt.md"]
    # No prior-findings priming on the first round.
    assert "## Delta brief" not in extra
    assert "### Previous review" not in extra
    assert "### Prompt diff" not in extra
    run_id = state.list_runs(_runs_root(tmp_path))[-1].run_id
    evidence = _runs_root(tmp_path) / run_id / "stages" / "task-review-1.evidence.md"
    assert extra == prompt_workflow._evidence_pointer(evidence.resolve())
    assert str(evidence) in extra


def test_second_round_gets_delta_brief_with_previous_review_and_diff(
    tmp_path: Path, monkeypatch
) -> None:
    """Round 2 receives the resolution instruction, round 1's review, and a real diff."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    extra = _extra_for(seen, "task-review-2")
    for token in ("`resolved`", "`not resolved`", "`newly contradicted`"):
        assert token in extra
    # H2.1: the previous review is re-emitted as the reviewer's structured blocks, which
    # is the smaller representation, so its *non-finding* prose (headings, verdict, and
    # this fixture's round marker) is not carried. Every finding is, and only then does
    # the diff follow.
    assert "The deliverable leaves a stale path reference." in extra
    assert stage_registry.DELTA_BRIEF_FINDINGS_LEAD in extra
    assert "<!-- review round 1 -->" not in extra
    assert "Fix exactly this finding" not in extra
    assert extra.index("## Delta brief") < extra.index("### Previous review")
    assert extra.index("### Previous review") < extra.index("### Prompt diff")
    # A genuine unified diff for the fix round-1 marker, under stable header paths and
    # with no random temp path in the brief.
    assert "diff --git a/baseline/03-E4.1-prompt.md b/current/03-E4.1-prompt.md" in extra
    assert "--- a/baseline/03-E4.1-prompt.md" in extra
    assert "+++ b/current/03-E4.1-prompt.md" in extra
    assert "@@" in extra
    assert "+<!-- fix round 1 -->" in extra
    assert "aidw-prompt-diff-" not in extra
    # No random temp path **in the brief**. Scoped to the diff section because ``extra``
    # also begins with the L2.4 evidence pointer, whose path is absolute under the state
    # root by design (`_evidence_pointer`): on Linux that is `/tmp/pytest-of-runner/...`,
    # which is the pointer, not the diff's `mkdtemp` directory.
    assert "/tmp/" not in extra[extra.index("### Prompt diff") :]


def test_over_budget_fix_diff_is_explicitly_elided_in_the_next_review(
    tmp_path: Path, monkeypatch
) -> None:
    """H2.1: the real prompt-loop wiring names an over-budget diff instead of shortening it."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    over = "diff --git a/baseline/prompt.md b/current/prompt.md\n" + "+" * 8000
    monkeypatch.setattr(prompt_workflow, "_brief_diff", lambda **_kwargs: over)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    extra = _extra_for(seen, "task-review-2")
    note = stage_registry.DELTA_BRIEF_DIFF_ELIDED.format(size=len(over))
    assert note in extra
    assert "elided" in extra and "for size" in extra
    assert str(stage_registry.DELTA_BRIEF_DIFF_BUDGET_CHARS) in extra
    assert over not in extra
    assert "diff --git" not in extra
    # The explicit replacement is materially smaller than carrying the same diff through.
    assert len(extra) < len(extra.replace(note, over))


def test_third_round_diff_reflects_only_the_previous_fix_batch(
    tmp_path: Path, monkeypatch
) -> None:
    """The baseline is captured per round, so round 3's diff is not cumulative."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=3)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    extra = _extra_for(seen, "task-review-3")
    # Round attribution is proven by the diff, not by the review text: since H2.1 a
    # parseable review renders as its structured finding blocks, and this fixture's two
    # rounds produce identical findings, so the round-markers (non-finding prose) are not
    # carried into the brief at all. The fix-batch diff below is round 2's net effect.
    assert "<!-- review round 2 -->" not in extra
    assert "<!-- review round 1 -->" not in extra
    assert stage_registry.DELTA_BRIEF_FINDINGS_LEAD in extra
    # Only the round-2 marker is an addition; round 1's marker is at most context.
    assert "+<!-- fix round 2 -->" in extra
    assert "+<!-- fix round 1 -->" not in extra
    assert "diff --git a/baseline/03-E4.1-prompt.md b/current/03-E4.1-prompt.md" in extra
    assert "aidw-prompt-diff-" not in extra


def test_delta_brief_temp_directories_are_removed(
    tmp_path: Path, monkeypatch
) -> None:
    """Every round's diff temp directory is removed, including on the success path."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=3)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    created = _record_temp_dirs(monkeypatch)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    # Two reconcile diffs (after each of the two fix batches) plus the two review delta
    # briefs (rounds 2 and 3); the terminal review-3 has no fix batch to reconcile.
    assert len(created) == 4
    assert all(not path.exists() for path in created)


def test_delta_brief_preserves_previous_review_verbatim(
    tmp_path: Path, monkeypatch
) -> None:
    """The delta brief carries the previous review — through the *smaller* rendering.

    Re-baselined by H2.1 (the name is L2.3's old promise): the previous review is carried
    byte-for-byte only when it does not parse into findings, or when its structured blocks
    are not strictly smaller. When the parse is clean and the blocks win, the brief carries
    the reviewer's own blocks instead — every finding survives, and the per-finding
    resolution instruction is still there to be answered. Since E4.3 the wording is the
    registry's (``render_delta_brief``); this workflow only produces the diff it embeds, so
    the two are exercised together here.
    """
    baseline = "prompt\n"
    current = "prompt\n<!-- fix round 1 -->\n"
    diff = prompt_workflow._prompt_diff(
        baseline, current, name="03-E4.1-prompt.md"
    )

    # The old promise, which still holds for a review that does not parse into findings:
    # the prose is carried with its meaningful trailing whitespace intact.
    previous_review = "Review text with trailing spaces  \n"
    brief = stage_registry.render_delta_brief(
        previous_review=previous_review, diff=diff
    )

    assert previous_review in brief
    assert "+<!-- fix round 1 -->" in brief
    assert "### Previous review" in brief
    assert "### Prompt diff since that review" in brief

    # H2.1's substitute: a parseable, verbose review renders as one block per finding.
    brief = stage_registry.render_delta_brief(
        previous_review=TASK_REVIEW_CHANGES, diff=diff
    )
    assert stage_registry.DELTA_BRIEF_FINDINGS_LEAD in brief
    assert TASK_REVIEW_CHANGES not in brief
    for title in (
        "The deliverable leaves a stale path reference.",
        "The prompt is silent on matrix coverage.",
        "The annotations contradict the import strategy.",
    ):
        assert title in brief
    for token in ("`resolved`", "`not resolved`", "`newly contradicted`"):
        assert token in brief
    # The reviewer's voice, not the fixer's, and the diff still follows the review.
    assert "Fix exactly this finding" not in brief
    assert brief.index("### Previous review") < brief.index("### Prompt diff")


def test_unparseable_previous_review_still_primes_the_next_round(
    tmp_path: Path, monkeypatch
) -> None:
    """A fallback whole-review fix still supplies a delta brief on round 2."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_UNPARSEABLE, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    extra = _extra_for(seen, "task-review-2")
    assert "## Delta brief" in extra
    assert "Something is wrong." in extra
    assert "`resolved`" in extra
    assert "+<!-- fix round 1 -->" in extra


def test_failed_prompt_diff_degrades_brief_without_failing_the_run(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A non-0/1 git diff exit warns and degrades the brief; the loop still finishes."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    created = _record_temp_dirs(monkeypatch)

    def failing_diff(directory: Path, name: str) -> tuple[int, str, str]:
        return 2, "", "fatal: could not read object\n"

    monkeypatch.setattr(prompt_workflow, "_no_index_diff", failing_diff)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    extra = _extra_for(seen, "task-review-2")
    for token in ("`resolved`", "`not resolved`", "`newly contradicted`"):
        assert token in extra
    assert "The deliverable leaves a stale path reference." in extra
    assert "unavailable" in extra
    assert "diff --git" not in extra
    # Both degraded diffs (the round-1 reconcile and the round-2 delta brief) still
    # clean up their temp directory.
    assert len(created) == 2
    assert all(not path.exists() for path in created)
    err = capsys.readouterr().err
    assert "warning:" in err
    assert "prompt diff" in err
    assert "fatal: could not read object" in err


def test_a_blocked_final_review_still_fails_closed(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A Blocked verdict always needs a human: no fix stage, no commit, exit 3."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_BLOCKED, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=False
    )

    assert code == 3
    names = [name for name, _, _ in seen]
    assert names == ["task-prompt", "task-review-1"]
    assert not any(name.startswith("task-review-fixes") for name in names)
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    # L4.2: a Blocked verdict also records the gate, so the outcome is visible from
    # state.json (decision=denied; the verdict travels in the summary).
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    for token in (
        "verdict=Blocked",
        "rounds=1",
        "revisions=0",
        "findings=1",
        "fixes=0",
        "approved=no",
        "fixes_after_last_review=no",
    ):
        assert token in gate.detail
    assert "run BLOCKED" in _run_log(tmp_path, latest.run_id)
    captured = capsys.readouterr()
    assert "A material ambiguity the prompt cannot settle." in captured.err
    assert "revision budget spent" not in captured.out


def test_blocked_terminal_review_keeps_human_escalation_path(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A Blocked verdict on review 3 wins over the terminal Request-changes branch."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(
        TASK_REVIEW_CHANGES, approve_review=None, blocked_review=3
    )
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 3
    names = [name for name, _, _ in seen]
    assert names[-1] == "task-review-3"
    assert not any(name.startswith("task-review-fixes-3") for name in names)
    assert "task-review-reconcile-3" not in names
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    for token in (
        "verdict=Blocked",
        "rounds=3",
        "revisions=2",
        "findings=3/3/1",
        "fixes=3/3/0",
        "approved=no",
        "fixes_after_last_review=no",
    ):
        assert token in gate.detail
    assert "run BLOCKED" in _run_log(tmp_path, latest.run_id)
    captured = capsys.readouterr()
    assert "a human must settle it" in captured.err
    assert "the dependency branch is the authority" in captured.err
    assert "task review did not approve within the revision budget" not in captured.err
    # The prompt a blocked run leaves *uncommitted for a human* lives in the task
    # worktree (where the author writes), never in the control tree. Reading the control
    # root made this assertion pass for the wrong reason: with no ``docs/task-prompts/``
    # there, git printed "warning: could not open directory ..." and the non-empty string
    # satisfied ``!= ""`` (found while E3.7 committed the read-path placeholders).
    assert (
        git.status_short(
            _task_worktree(tmp_path), paths=["docs/task-prompts/03-E4.1-prompt.md"]
        )
        != ""
    )


def test_blocked_dependency_verdict_short_circuits_before_any_fix(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A dependency-branch conflict reported as Blocked ends the run with no fix round."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_BLOCKED_DEPENDENCY, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=False
    )

    assert code == 3
    names = [name for name, _, _ in seen]
    assert names == ["task-prompt", "task-review-1"]
    assert not any(name.startswith("task-review-fixes") for name in names)
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    assert "the dependency branch is the authority" in capsys.readouterr().err
    # Fail closed at the git level too: the prompt is still uncommitted.
    assert (
        git.status_short(_task_worktree(tmp_path), paths=["docs/task-prompts/03-E4.1-prompt.md"]) != ""
    )


def test_blocked_verdict_overrides_approve_all(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """approve_all must not carry a Blocked verdict past the short-circuit to commit."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_BLOCKED_DEPENDENCY, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 3
    names = [name for name, _, _ in seen]
    assert not any(name.startswith("task-review-fixes") for name in names)
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    assert "the dependency branch is the authority" in capsys.readouterr().err
    assert (
        git.status_short(_task_worktree(tmp_path), paths=["docs/task-prompts/03-E4.1-prompt.md"]) != ""
    )


def test_blocked_without_findings_does_not_run_fallback_fix(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Blocked short-circuits before the no-findings fallback fixer as well."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_BLOCKED_NO_FINDINGS, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=False
    )

    assert code == 3
    assert [name for name, _, _ in seen] == ["task-prompt", "task-review-1"]
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    assert "requires an owner decision" in capsys.readouterr().err
    assert (
        git.status_short(_task_worktree(tmp_path), paths=["docs/task-prompts/03-E4.1-prompt.md"]) != ""
    )

def test_commit_reviewed_prompt_commits_changes(tmp_path: Path) -> None:
    """_commit_reviewed_prompt commits the prompt and leaves the tree clean.

    The helper is repo-agnostic (it takes the repo it commits in), so a plain fixture
    repo is the right unit-test seam; the cleanliness assertions must read that same
    repo, not a task-worktree path that never exists here (#55).
    """
    _init_repo(tmp_path)
    rel = "docs/task-prompts/03-E4.1-prompt.md"
    # Both status assertions read this one target: retargeting the cleanliness check to a
    # nonexistent path made `status_short` swallow the git failure and return "" (issue
    # #55), so the check passed whether the tree was clean or dirty. The guard below
    # fails first if the target cannot observe the dirty prompt, keeping the final
    # assertion non-vacuous.
    status_target = tmp_path
    prompt = tmp_path / "docs" / "task-prompts" / "03-E4.1-prompt.md"
    prompt.parent.mkdir(parents=True)
    prompt.write_text("initial\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=tmp_path, check=True)

    assert prompt_workflow._commit_reviewed_prompt(tmp_path, rel, "03", "E4.1")

    prompt.write_text("revised\n", encoding="utf-8")
    assert git.status_short(status_target, paths=[rel]) != ""  # non-vacuity guard (#55)
    assert prompt_workflow._commit_reviewed_prompt(tmp_path, rel, "03", "E4.1")
    assert git.status_short(status_target, paths=[rel]) == ""


def test_commit_reviewed_prompt_noop_when_clean(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    assert prompt_workflow._commit_reviewed_prompt(
        tmp_path, "docs/task-prompts/03-E4.1-prompt.md", "03", "E4.1"
    )


def test_review_uses_resolved_path_and_commits(tmp_path: Path, monkeypatch) -> None:
    """The reviewer is pointed at the path the author created, resolved against the worktree."""
    _patch_prompt_repo(tmp_path, monkeypatch)

    from aidw.state import SUCCEEDED, StageRecord, run_dir

    captured: list[list[str]] = []
    repo_roots: list[Path] = []

    def fake_run_stage(spec, **kwargs):
        repo = kwargs["repo_root"]
        repo_roots.append(repo)
        state = kwargs["state"]
        directory = run_dir(kwargs["runs_root"], state.run_id)
        stages = directory / "stages"
        stages.mkdir(parents=True, exist_ok=True)

        if spec.name == "preflight":
            # 07-C8.2: the workflow refuses exit 3 without a passing report, so the fake
            # preflight writes the READY report its own context names.
            _write_ready_preflight_report(spec)
            out = stages / "preflight.out.txt"
            out.write_text("preflight report written\n", encoding="utf-8")
        elif spec.name == "task-prompt":
            # Author creates a non-canonical filename; workflow must trust the report.
            created = repo / "docs" / "task-prompts" / "03-E4.1.md"
            created.parent.mkdir(parents=True, exist_ok=True)
            created.write_text("prompt body\n", encoding="utf-8")
            out = stages / "task-prompt.out.txt"
            out.write_text("docs/task-prompts/03-E4.1.md\n", encoding="utf-8")
        else:
            captured.append(list(spec.variables))
            out = stages / f"{spec.name}.out.txt"
            out.write_text("...\n## Verdict\n\n**Approve**\n", encoding="utf-8")

        record = StageRecord(
            name=spec.name,
            agent=spec.agent_id,
            model="test",
            status=SUCCEEDED,
            artifacts={"out": str(out)},
        )
        state.record_stage(record)
        return record

    monkeypatch.setattr(prompt_workflow, "run_stage", fake_run_stage)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
    )

    assert code == 0
    worktree = _task_worktree(tmp_path)
    assert captured == [["docs/task-prompts/03-E4.1.md"]]
    # `P0` runs in the control worktree; the run's stages run in the task worktree.
    assert repo_roots[0] == tmp_path
    assert all(root == worktree for root in repo_roots[1:])
    assert git.status_short(worktree, paths=["docs/task-prompts/03-E4.1.md"]) == ""
    # The single commit carries the non-canonical prompt the author reported plus the
    # READY preflight report (07-C8.2 req 1).
    assert git.changed_files(worktree, "main") == [
        "docs/implementation-results/03-E4.1/preflight-report.md",
        "docs/task-prompts/03-E4.1.md",
    ]

# ---------------------------------------------------------------------------
# L3.4 — reconcile after each fix batch (docs/specs/04-workflows.md §8.1)
# ---------------------------------------------------------------------------


def test_l34_approve_runs_no_reconcile(tmp_path: Path, monkeypatch) -> None:
    """An approving first review has no fix batch, so it must add no reconcile stage."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    names = [name for name, _, _ in seen]
    assert names == ["task-prompt", "task-review-1"]
    assert not any(name.startswith("task-review-reconcile") for name in names)


def test_l34_blocked_runs_no_reconcile(tmp_path: Path, monkeypatch) -> None:
    """A Blocked verdict short-circuits before any fix or reconcile stage (req 6)."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_BLOCKED, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=False
    )

    assert code == 3
    names = [name for name, _, _ in seen]
    assert names == ["task-prompt", "task-review-1"]
    assert not any(name.startswith("task-review-reconcile") for name in names)


def test_l34_reconcile_extra_carries_instruction_review_diff_and_pointer(
    tmp_path: Path, monkeypatch
) -> None:
    """Reconcile ``extra`` = instruction + whole review + batch diff, pointer prepended."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES)
    reconcile_specs = []

    def record_reconcile_spec(spec, **kwargs):
        if spec.name == "task-review-reconcile-1":
            reconcile_specs.append(spec)
        return fake(spec, **kwargs)

    monkeypatch.setattr(prompt_workflow, "run_stage", record_reconcile_spec)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    names = [name for name, _, _ in seen]
    assert names.index("task-review-fixes-1-3") < names.index(
        "task-review-reconcile-1"
    ) < names.index("task-review-2")
    extra = _extra_for(seen, "task-review-reconcile-1")
    # The evidence pointer is prepended, exactly as every review and fix stage (L2.4).
    assert extra.startswith("## Evidence bundle"), extra
    # A reconcile-specific instruction, never the reviewer's delta brief (L3.4 trap).
    assert stage_registry.RECONCILE_INSTRUCTION in extra
    assert "## Reconcile the fix batch" in extra
    assert "## Delta brief" not in extra
    # The *whole* review is passed verbatim, including its trailing round marker, not one
    # finding's block.
    assert (TASK_REVIEW_CHANGES + "\n<!-- review round 1 -->\n") in extra
    for title in (
        "The deliverable leaves a stale path reference.",
        "The prompt is silent on matrix coverage.",
        "The annotations contradict the import strategy.",
    ):
        assert title in extra
    assert "<!-- review round 1 -->" in extra
    # The combined diff is the whole batch's net effect: baseline (authored prompt)
    # against current (after every fix stage), with the round marker as an addition.
    assert "### Full review" in extra
    assert "### Combined diff for this fix batch" in extra
    assert "diff --git a/baseline/03-E4.1-prompt.md b/current/03-E4.1-prompt.md" in extra
    assert "+<!-- fix round 1 -->" in extra
    assert "aidw-prompt-diff-" not in extra
    # Ordering: instruction, then the review, then the diff.
    assert extra.index("## Reconcile the fix batch") < extra.index("### Full review")
    assert extra.index("### Full review") < extra.index(
        "### Combined diff for this fix batch"
    )
    # The stage reuses the task-fixer agent and the existing fix prompt.
    assert len(reconcile_specs) == 1
    assert reconcile_specs[0].agent_id == "task-fixer"
    assert reconcile_specs[0].prompt == (
        ToolkitPaths.resolve().prompts_dir / "task-review-fixes.md"
    )
    run_id = state.list_runs(_runs_root(tmp_path))[-1].run_id
    reconcile = next(
        s
        for s in state.list_runs(_runs_root(tmp_path))[-1].stages
        if s.name == "task-review-reconcile-1"
    )
    assert reconcile.agent == "task-fixer"
    # L3.3's snapshot writer is scoped to ``task-review-fixes-*``; reconcile gets none.
    assert not (
        _runs_root(tmp_path) / run_id / "stages" / "task-review-reconcile-1.prompt.md"
    ).exists()


def test_l34_reconcile_failure_stops_the_run(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A reconcile stage that does not succeed fails the run, like a fix-stage failure."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    from aidw.state import FAILED

    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, reconcile_status=FAILED)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 1
    names = [name for name, _, _ in seen]
    # The whole fix batch ran before the reconcile; nothing followed the failure.
    assert "task-review-fixes-1-3" in names
    assert "task-review-reconcile-1" in names
    assert "task-review-2" not in names
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.FAILED
    # L4.2 review follow-up #31: a round line is emitted only after reconcile succeeds;
    # the failed reconcile must not leave a predicted fixes count in stdout.
    captured = capsys.readouterr()
    assert "round 1:" not in captured.out


def test_l34_render_reconcile_is_pure_and_degrades_when_unreadable(
    tmp_path: Path,
) -> None:
    """``render_reconcile`` never mutates its inputs and degrades, not raises (req 3).

    E4.3 moved the wording to the registry; ``_brief_diff`` keeps the workflow-side half
    (produce the diff, or ``None`` when a snapshot cannot be read).
    """
    baseline = "prompt\n"
    current = "prompt\n<!-- fix round 1 -->\n"
    review = "Review text with trailing spaces  \n"

    diff = prompt_workflow._brief_diff(
        index=1,
        baseline=baseline,
        current=current,
        rel="docs/task-prompts/03-E4.1-prompt.md",
        verb="reconcile",
        brief_name="reconcile brief",
    )
    brief = stage_registry.render_reconcile(review=review, diff=diff)

    assert stage_registry.RECONCILE_INSTRUCTION in brief
    assert review in brief
    assert "+<!-- fix round 1 -->" in brief
    # Purity: the caller's strings are untouched.
    assert baseline == "prompt\n"
    assert current == "prompt\n<!-- fix round 1 -->\n"
    # An unreadable prompt degrades to the explicit unavailable note, never an empty diff.
    assert (
        prompt_workflow._brief_diff(
            index=1,
            baseline=None,
            current=None,
            rel="docs/task-prompts/03-E4.1-prompt.md",
            verb="reconcile",
            brief_name="reconcile brief",
        )
        is None
    )
    degraded = stage_registry.render_reconcile(review=review, diff=None)
    assert stage_registry.DIFF_UNAVAILABLE in degraded
    assert review in degraded
    assert "diff --git" not in degraded


# ---------------------------------------------------------------------------
# L4.2 — record what was accepted and what it cost (docs/specs/05-run-state.md §§9.2, 9.3)
# ---------------------------------------------------------------------------


def test_l42_loop_summary_renders_ambiguous_and_derives_fixes_after() -> None:
    """`_loop_summary` is pure, renders `verdict=ambiguous`, and derives
    `fixes_after_last_review` from the last round (never a hardcoded constant)."""
    rounds = [(1, 3, 3), (2, 3, 0)]

    summary = prompt_workflow._loop_summary(
        verdict=None, revisions=1, max_revisions=3, rounds=rounds
    )

    assert summary == (
        "verdict=ambiguous; revisions=1; max_revisions=3; rounds=2; findings=3/3; "
        "fixes=3/0; approved=no; fixes_after_last_review=no"
    )
    # Purity: the caller's list is untouched.
    assert rounds == [(1, 3, 3), (2, 3, 0)]
    # A last round that ran fixes would be flagged — the field is derived, not fixed.
    assert "fixes_after_last_review=yes" in prompt_workflow._loop_summary(
        verdict="Approve", revisions=1, max_revisions=3, rounds=[(1, 3, 3)]
    )
    # Approve on round 1: one round, no fix batch, reviewer approved.
    assert "rounds=1; findings=3; fixes=0; approved=yes" in prompt_workflow._loop_summary(
        verdict="Approve", revisions=0, max_revisions=3, rounds=[(1, 3, 0)]
    )


def test_l42_partial_parse_fallback_keeps_findings_count(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A malformed block among clean ones still counts as a finding, and the round runs
    one whole-review fallback stage (Req 1: 2 clean + 1 malformed records findings=3,
    fixes=1)."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    partial = TASK_REVIEW_CHANGES.replace("Priority: Could fix", "Priority: Eventually")
    assert partial.count("Priority: Eventually") == 1
    seen, fake = _fake_stages(partial, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    names = [name for name, _, _ in seen]
    # The malformed priority forces the whole-review fallback: one stage, not three.
    assert names == [
        "task-prompt",
        "task-review-1",
        "task-review-fixes-1",
        "task-review-reconcile-1",
        "task-review-2",
    ]
    captured = capsys.readouterr()
    assert "round 1: findings=3 fixes=1" in captured.out


def test_l42_human_denial_keeps_reviewer_verdict_and_denied_decision(
    tmp_path: Path, monkeypatch
) -> None:
    """`approved=yes` (the reviewer approved) sits beside `decision=denied` (the human
    refused): each keeps its own field (Req 2)."""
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
        approve_all=False,
        require_approval=True,
    )

    assert code == 3
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    assert "verdict=Approve" in gate.detail
    assert "approved=yes" in gate.detail
    assert "fixes_after_last_review=no" in gate.detail


def test_l42_run_log_carries_the_per_round_summary_and_blocked_line(
    tmp_path: Path, monkeypatch
) -> None:
    """The terminal `Request changes` run logs the summary and says BLOCKED (Req 4)."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 3
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    log = _run_log(tmp_path, latest.run_id)
    assert "approve-task-prompt denied; run BLOCKED" in log
    for token in ("rounds=3", "findings=3/3/3", "fixes=3/3/0", "approved=no"):
        assert token in log


def test_l42_terminal_round_without_a_verdict_records_ambiguous(
    tmp_path: Path, monkeypatch
) -> None:
    """A terminal round that parsed no verdict renders `verdict=ambiguous` (Req 2)."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    no_verdict = TASK_REVIEW_CHANGES.split("## Verdict")[0]
    seen, fake = _fake_stages(no_verdict, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 3
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    gate = [g for g in latest.gates if g.name == "approve-task-prompt"][-1]
    assert gate.decision == "denied"
    assert "verdict=ambiguous" in gate.detail
    assert "rounds=3" in gate.detail
    assert "findings=3/3/3" in gate.detail
    assert "fixes=3/3/0" in gate.detail
    assert "approved=no" in gate.detail
    assert "fixes_after_last_review=no" in gate.detail


def test_l42_empty_review_exit_stays_gate_less(
    tmp_path: Path, monkeypatch
) -> None:
    """An empty review message is a verdict-less failure: no gate, no summary (Req 3)."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    from aidw.state import SUCCEEDED, StageRecord, run_dir

    def fake_run_stage(spec, **kwargs):
        repo = kwargs["repo_root"]
        state = kwargs["state"]
        directory = run_dir(kwargs["runs_root"], state.run_id)
        stages = directory / "stages"
        stages.mkdir(parents=True, exist_ok=True)
        if spec.name == "preflight":
            # 07-C8.2: a READY report, or the workflow refuses exit 3 before the author.
            _write_ready_preflight_report(spec)
        if spec.name == "task-prompt":
            created = repo / "docs" / "task-prompts" / "03-E4.1-prompt.md"
            created.parent.mkdir(parents=True, exist_ok=True)
            created.write_text("prompt body\n", encoding="utf-8")
        out = stages / f"{spec.name}.out.txt"
        # The author's report resolves the prompt path; only the review is empty.
        body = "prompt body\n" if spec.name in ("task-prompt", "preflight") else "   \n"
        out.write_text(body, encoding="utf-8")
        record = StageRecord(
            name=spec.name,
            agent=spec.agent_id,
            model="test-model",
            status=SUCCEEDED,
            # Model the real H1.1 result: both clean attempts were truncated and the
            # final attempt reported ``length``. The workflow must not collapse this
            # evidence back to the old bare message.
            stop_reason="length" if spec.name != "task-prompt" else None,
            attempts=2 if spec.name != "task-prompt" else 1,
            artifacts={"out": str(out)},
        )
        state.record_stage(record)
        return record

    monkeypatch.setattr(prompt_workflow, "run_stage", fake_run_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 1
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.FAILED
    assert latest.resume == {"next_stage": "task-review-1"}
    assert not any(g.name == "approve-task-prompt" for g in latest.gates)
    log = _run_log(tmp_path, latest.run_id)
    assert "task-review-1: both attempts produced no final message" in log
    assert "final stop_reason: length" in log
    assert "both attempts were truncated" in log
    assert "approved=" not in log
    assert "fixes_after_last_review" not in log
