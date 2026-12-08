"""Fix workflow: the revision loop.

The truncated-attempt refusal, a clean iteration, published findings and their
second approval, the gate denial before the approver, and the iteration bound.

Split out of ``tests/test_fix_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import json
from pathlib import Path

from aidw.workflows import fix as fix_workflow

from fix_workflow_harness import (
    APPROVE_REVIEW,
    FINDINGS_REVIEW,
    PR_HEAD_SHA,
    _FakeStages,
    _fix_layout,
    _gates,
    _patch,
    _roots,
    _runs_root,
    _select_none,
    _select_ok,
    _select_seq,
)


def test_empty_code_review_names_both_truncated_attempts(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    control, _worktree = _fix_layout(tmp_path)
    _patch(
        monkeypatch,
        select_impl=_select_seq([_select_ok(), _select_ok(), _select_none()]),
    )
    monkeypatch.setattr(fix_workflow, "run_stage", _FakeStages(""))

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 1

    captured = capsys.readouterr()
    stderr = captured.err
    assert "iter1-code-review: both attempts produced no final message" in stderr
    assert "final stop_reason: length" in stderr
    assert "both attempts were truncated" in stderr


def test_clean_iteration_closes_child(tmp_path: Path, monkeypatch, capsys) -> None:
    control, worktree = _fix_layout(tmp_path)
    _patch(
        monkeypatch,
        select_impl=_select_seq([_select_ok(), _select_ok(), _select_none()]),
    )
    stages = _FakeStages(APPROVE_REVIEW)
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 0
    # 10-OB1.2 (docs/specs/run-observability.md §3.3, Z88(c)): the additive final status
    # line, bare for `succeeded`; `fix workflow complete` still prints unchanged before it.
    captured = capsys.readouterr()
    assert captured.out.splitlines()[-1] == "status: succeeded"
    assert sum(line.startswith("status: ") for line in captured.out.splitlines()) == 1
    # The iteration, then the post-loop half: the tick (skipped — this branch maps to no
    # roadmap entry) and, since 05-P1.1, the commit stage that publishes the fix edit.
    assert stages.names == [
        "round1-approve-review-followups",
        "iter1-fix-next-review-followup",
        "iter1-test",
        "iter1-code-review",
        "commit-and-push",
    ]
    assert all(root == worktree for root in stages.repo_roots)
    assert fix_workflow.list_runs(_runs_root(control))[-1].pr[PR_HEAD_SHA]
    state = next(_runs_root(control).iterdir())
    payload = json.loads((state / "artifacts" / "fix.json").read_text(encoding="utf-8"))
    assert payload["iterations"] == 1
    assert payload["closed_issues"][0]["number"] == 101


def test_findings_trigger_publish_and_second_approval(tmp_path: Path, monkeypatch) -> None:
    control, _worktree = _fix_layout(tmp_path)
    _patch(
        monkeypatch,
        select_impl=_select_seq([_select_ok(), _select_ok(), _select_ok(), _select_none()]),
    )
    stages = _FakeStages(FINDINGS_REVIEW)
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 0
    assert "iter1-review-findings-to-github" in stages.names
    assert "round2-approve-review-followups" in stages.names
    gate_names = [g.name for g in _gates(control)]
    assert gate_names == ["approve-followups", "approve-followups"]


def test_the_re_review_manifest_carries_run_id_and_iteration(
    tmp_path: Path, monkeypatch
) -> None:
    """The `fix` write site's identity is ``<run id>:iter<N>``, never the run id alone.

    04-X5.1 (docs/specs/04-workflows.md §8.4, docs/specs/08-decisions.md §17 Z98(2)): one `fix` run
    re-reviews once per iteration, so a run id alone would collide inside the run — the exact
    defect PR #276 hit, where iteration 2's findings matched iteration 1's closed children.
    ``batch.prefix`` is already ``iter{N}``; the identity appends it to the run id, and every
    finding's ``id`` stays the bare ``F{n}``.
    """
    control, _worktree = _fix_layout(tmp_path)
    _patch(
        monkeypatch,
        select_impl=_select_seq([_select_ok(), _select_ok(), _select_ok(), _select_none()]),
    )
    stages = _FakeStages(FINDINGS_REVIEW)
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 0

    directory = next(_runs_root(control).iterdir())
    run_id = json.loads((directory / "state.json").read_text(encoding="utf-8"))["run_id"]
    manifest = json.loads(
        (directory / "artifacts" / "iter1-review-manifest.json").read_text(
            encoding="utf-8"
        )
    )

    assert manifest["reviewId"] == f"{run_id}:iter1"
    assert manifest["reviewId"].endswith(":iter1")
    assert [entry["id"] for entry in manifest["findings"]] == ["F1"]
    # The evidence artifact beside it keeps bare ids and gains no identity (Z99(2)).
    evidence = json.loads(
        (directory / "artifacts" / "iter1-findings.json").read_text(encoding="utf-8")
    )
    assert "reviewId" not in evidence


def test_gate_denied_stops_before_approver(tmp_path: Path, monkeypatch) -> None:
    control, _worktree = _fix_layout(tmp_path)
    _patch(monkeypatch, select_impl=_select_seq([_select_ok()]))
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    # No --yes and a non-interactive session: the gate fails closed.
    code = fix_workflow.run(pr=7, **_roots(control))

    assert code == 3
    assert stages.names == []


def test_max_iterations_bounds_the_loop(tmp_path: Path, monkeypatch) -> None:
    control, _worktree = _fix_layout(tmp_path)
    _patch(monkeypatch, select_impl=_select_seq([_select_ok(), _select_ok()]))
    stages = _FakeStages(APPROVE_REVIEW)
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(
        pr=7, **_roots(control), approve_all=True, max_iterations=1
    )

    assert code == 3
    assert "iter1-code-review" in stages.names
    assert "iter2-fix-next-review-followup" not in stages.names
