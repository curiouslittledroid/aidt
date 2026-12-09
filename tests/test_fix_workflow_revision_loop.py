"""Fix workflow: the revision loop.

The truncated-attempt refusal, a clean iteration, published findings and their
second approval, the gate denial before the approver, and the iteration bound.

Split out of ``tests/test_fix_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

from aidw import github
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
    _shape_selection,
)

#: The bundled scripts are standalone (their own ``tests/conftest.py`` puts this directory on
#: ``sys.path``), so ``logic`` is imported by module name — the same seam
#: ``tests/test_findings.py`` uses for the review-id pattern.
SCRIPT_DIR = Path(__file__).resolve().parents[1] / "prompts" / "scripts" / "review-followup"


def _logic():
    """The bundled script's pure rule module, loaded the way the scripts tests load it."""
    if str(SCRIPT_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPT_DIR))
    return importlib.import_module("logic")


def _select_from_markers(state: dict[int, list[tuple[int, str]]]):
    """A fake ``select`` backed by the children's real comment bodies.

    X5.2's strand is a *selection* fact — an open child carrying the exact ``Status: in
    progress`` comment is unavailable (docs/specs/04-workflows.md §8.4) — so the fake cannot be
    a canned sequence: it runs the production rule (:func:`logic.select_first_available` /
    :func:`logic.select_available`) over ``state``, and models the fixer's side of it by
    adding the marker to every child the loop selects (``F1``'s ``start``). ``state`` is the
    one mutable GitHub state both runs and the operator's ``unstart`` act on.
    """
    logic = _logic()
    calls: list[int] = []
    next_id = [900]

    def _next(_aidt, _repo, _pr, timeout=None, *, limit=None, **_kwargs):
        children = [
            logic.ChildIssue(
                number=number,
                title=f"Fix the loop #{number}",
                url=f"https://github.com/o/r/issues/{number}",
                state="OPEN",
                labels=["review-follow-up", "must-fix", "approve-fix"],
                comment_bodies=[body for _id, body in records],
            )
            for number, records in sorted(state.items())
        ]
        if limit is None:
            single = logic.select_first_available(children)
            batch = logic.BatchSelection(
                selected=[single.selected] if single.selected else [],
                skipped=single.skipped,
            )
        else:
            batch = logic.select_available(children, limit)
        payload = {
            "selected": [
                {
                    "number": child.number,
                    "title": child.title,
                    "priority": logic.priority_label(child.labels),
                }
                for child in batch.selected
            ],
            "skipped": [
                {"number": skipped.number, "title": skipped.title, "reason": skipped.reason}
                for skipped in batch.skipped
            ],
            "childrenInspected": len(batch.skipped) + len(batch.selected),
            "totalChildren": len(children),
        }
        result = github.ScriptResult(
            [],
            github.EXIT_OK if batch.selected else github.EXIT_NONE_AVAILABLE,
            json.dumps(payload),
            "",
        )
        # F1's `start` marks what the loop selected; only the loop passes a limit.
        if limit is not None:
            for child in batch.selected:
                next_id[0] += 1
                state[child.number].append((next_id[0], "Status: in progress"))
        calls.append(result.exit_code)
        return _shape_selection(result, limit)

    _next.calls = calls  # type: ignore[attr-defined]
    return _next


def _fix_payload(runs_root: Path, index: int = -1) -> dict:
    """One run's ``fix.json`` (``index`` -1 = the newest run)."""
    directory = sorted(runs_root.iterdir())[index]
    return json.loads((directory / "artifacts" / "fix.json").read_text(encoding="utf-8"))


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


def test_a_rejected_iteration_strands_its_children_and_unstart_re_exposes_them(
    tmp_path: Path, monkeypatch
) -> None:
    """X5.2's pair: a rejected batch strands its child, and ``unstart`` hands it back.

    A failed re-review fails the **whole** batch, so no ``closed_issues`` entry is recorded
    and the child stays ``OPEN`` carrying the exact ``Status: in progress`` comment — which
    is what makes the run's next ``select`` return ``EXIT_NONE_AVAILABLE`` and a later run
    converge with nothing to fix. The recovery is the operator's new
    ``review_followup.py unstart`` (docs/specs/04-workflows.md §8.4, docs/specs/08-decisions.md
    §17 Z102): the loop itself is never taught to clear a marker, because clearing it mid-run
    would re-expose the just-rejected child to the same run's next ``select``.

    Both halves run through the production selection rule over one mutable child state, and
    the operator's step is the real ``logic.unstart_plan``; only the GitHub writes are faked.
    """
    logic = _logic()
    control, _worktree = _fix_layout(tmp_path)
    state: dict[int, list[tuple[int, str]]] = {101: []}
    select = _select_from_markers(state)
    _patch(monkeypatch, select_impl=select)
    stages = _FakeStages(FINDINGS_REVIEW)
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    # ---- 1. a rejected iteration: no close recorded, the child stranded in flight
    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 0

    rejected = _fix_payload(_runs_root(control))
    assert rejected["latest_verdict"] == "Request changes"
    assert rejected["closed_issues"] == []
    assert select.calls[-1] == github.EXIT_NONE_AVAILABLE
    assert "commit-and-push" not in stages.names
    assert state == {101: [(901, "Status: in progress")]}

    stranded = logic.ChildIssue(
        number=101,
        title="Fix the loop #101",
        url="https://github.com/o/r/issues/101",
        state="OPEN",
        labels=["review-follow-up", "must-fix", "approve-fix"],
        comment_bodies=[body for _id, body in state[101]],
    )
    assert logic.availability(stranded).reason == "STATUS_IN_PROGRESS"
    assert logic.select_first_available([stranded]).selected is None

    # ---- 2. the operator runs `unstart`: the exact marker comment is deleted by id
    plan = logic.unstart_plan(
        logic.parse_comments(
            [{"id": comment_id, "body": body} for comment_id, body in state[101]]
        )
    )
    assert plan.action == logic.UNSTART_ACTION_DELETE
    assert plan.comment_ids == [901]
    deleted = set(plan.comment_ids)
    state[101] = [record for record in state[101] if record[0] not in deleted]

    # ---- 3. the next run offers that child again and closes it after the push
    reworked = _FakeStages(APPROVE_REVIEW)
    monkeypatch.setattr(fix_workflow, "run_stage", reworked)

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True) == 0

    recovered = _fix_payload(_runs_root(control))
    assert [entry["number"] for entry in recovered["closed_issues"]] == [101]
    assert [entry["number"] for entry in recovered["closed_issues"]] != [
        entry["number"] for entry in rejected["closed_issues"]
    ]
    assert "iter1-fix-next-review-followup" in reworked.names
    # The marker was re-posted by the second run's own fixer, then closed after the push.
    push_at = next(
        index for index, event in enumerate(reworked.events) if event[0] == "push"
    )
    close_at = reworked.events.index(("close", 101))
    assert push_at < close_at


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
