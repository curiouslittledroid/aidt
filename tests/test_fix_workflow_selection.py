"""Fix workflow: issue selection and the fix batch.

The dry-run's child listing, the empty selection, the batch width and its
`select --limit` argv, the iteration directory, and the select-shape refusals.

Split out of ``tests/test_fix_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from aidw import github
from aidw.state import (
    PLANNED_RUN_DIR_TEXT,
    FAILED,
    run_dir,
)
from aidw.workflows import fix as fix_workflow

from fix_workflow_harness import (
    BATCH_PROPERTY_RUNS,
    BATCH_PROPERTY_SEED,
    FINDINGS_REVIEW,
    _FakeStages,
    _batch_run,
    _fix_layout,
    _patch,
    _roots,
    _runs_root,
    _select_batch,
    _select_none,
    _select_ok,
    _select_seq,
    _shape_selection,
    _state_of,
)


def test_dry_run_lists_child_and_plans(tmp_path: Path, monkeypatch, capsys) -> None:
    control, worktree = _fix_layout(tmp_path)
    _patch(monkeypatch, select_impl=_select_seq([_select_ok()]))
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), dry_run=True)

    assert code == 0
    out = capsys.readouterr().out
    assert "child:  #101 Fix the loop" in out
    # 05-B1.1: the preview echoes the batch's `select --limit` argv and the bound.
    assert "--limit 3" in out
    assert "loop: bounded by --max-iterations=10 (iterations; up to --fix-batch=3 fixes each)" in out
    assert "iter1-fix-next-review-followup" in out
    assert "review-findings-to-github" in out
    # The PR-head worktree is located and planned against (E2.6 req 3/req 6).
    assert f"worktree (planned): {worktree}" in out
    assert stages.names[0] == "round1-approve-review-followups"
    assert stages.repo_roots and all(root == worktree for root in stages.repo_roots)
    # W1.2 (c3): the paths F1 and F4 render are *named*, never fabricated — one
    # placeholder root in place of the run directory, and the field shapes are unchanged.
    # 05-B1.1: F1's `$2` is the iteration's **directory**, one body file per issue inside it.
    fixup = next(
        spec for spec in stages.specs if spec.name.endswith("fix-next-review-followup")
    )
    assert fixup.variables[1] == f"{PLANNED_RUN_DIR_TEXT}/artifacts/iter1"
    # 05-B1.1: the third variable is the run's width, so the dry-run plan states it too.
    assert fixup.variables[2] == str(fix_workflow.DEFAULT_FIX_BATCH)
    manifest = f"{PLANNED_RUN_DIR_TEXT}/artifacts/iter1-review-manifest.json"
    assert any(manifest in spec.extra for spec in stages.specs)
    # `<run dir>` is relative, so a stray write would land in the working tree, not `runs/`.
    assert not Path(PLANNED_RUN_DIR_TEXT).exists()
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []


def test_no_available_child_is_success(tmp_path: Path, monkeypatch) -> None:
    control, worktree = _fix_layout(tmp_path)
    _patch(monkeypatch, select_impl=_select_seq([_select_none()]))
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 0
    assert stages.names == ["round1-approve-review-followups"]
    assert stages.repo_roots == [worktree]
    # The approve step must not succeed on the agent's exit code alone (docs/specs/05-run-state.md §10).
    assert callable(stages.specs[0].verify)


def test_a_three_child_batch_is_one_iteration_with_one_f1_f2_and_f3(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 3: the batch runs **one** F1, **one** F2 and **one** F3 — never three of each."""
    code, stages, control = _batch_run(tmp_path, monkeypatch, (101, 102, 103))

    assert code == 0
    assert [
        name for name in stages.names if name.startswith("iter1")
    ] == [
        "iter1-fix-next-review-followup",
        "iter1-test",
        "iter1-code-review",
    ]
    # The loop asked for the batch with `--limit`, the approval round never did.
    assert stages.select_calls == [None, 3, 3]
    # One `closed_issues` entry per batch **issue**, each with its own body file.
    state = _state_of(control)
    recorded = state.pr["closed_issues"]
    assert [entry["number"] for entry in recorded] == [101, 102, 103]
    bodies = [entry["closing_body"] for entry in recorded]
    assert len(set(bodies)) == 3
    assert [Path(body).name for body in bodies] == [
        "closing-body-101.md",
        "closing-body-102.md",
        "closing-body-103.md",
    ]
    assert all(Path(body).is_absolute() for body in bodies)
    # The close is still one call per entry, after the single push.
    assert [call["issue"] for call in stages.closes] == [101, 102, 103]
    assert [call["body_file"] for call in stages.closes] == bodies
    push_at = stages.events.index(
        ("push", {101: "OPEN", 102: "OPEN", 103: "OPEN"})
    )
    assert all(
        stages.events.index(("close", number)) > push_at
        for number in (101, 102, 103)
    )
    assert stages.issues == {101: "CLOSED", 102: "CLOSED", 103: "CLOSED"}


def test_a_failed_batch_test_records_and_closes_nothing(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 9: a red F2 fails the **whole** batch — no entry, no close, no subset."""
    code, stages, control = _batch_run(
        tmp_path, monkeypatch, (101, 102, 103), failing=("iter1-test",)
    )

    assert code == 1
    assert "iter1-code-review" not in stages.names
    assert stages.closes == []
    assert stages.issues == {101: "OPEN", 102: "OPEN", 103: "OPEN"}
    state = _state_of(control)
    assert "closed_issues" not in state.pr
    directory = _runs_root(control) / state.run_id
    assert not (directory / "artifacts" / "fix.json").exists()
    assert any(
        record.name == "iter1-test" and record.status == FAILED for record in state.stages
    )
    # Fail-closed, not a defect: the children stay OPEN and in progress for the resume path.
    assert "commit-and-push" not in stages.names
    assert "iter1-test" in capsys.readouterr().err


def test_a_batch_failed_before_any_review_closes_nothing_on_a_failed_f3(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 9's other half: a red F3 is the same all-or-nothing batch failure."""
    code, stages, control = _batch_run(
        tmp_path, monkeypatch, (101, 102), failing=("iter1-code-review",)
    )

    assert code == 1
    assert stages.closes == []
    assert stages.issues == {101: "OPEN", 102: "OPEN"}
    assert "closed_issues" not in _state_of(control).pr


def test_a_batch_review_with_findings_still_publishes_new_children(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 3: F3's findings still route to F4 → new children and the approval round."""
    numbers = (101, 102)
    control, _worktree = _fix_layout(tmp_path)
    _patch(
        monkeypatch,
        select_impl=_select_seq([_select_batch(numbers), _select_batch(numbers), _select_none()]),
    )
    stages = _FakeStages(FINDINGS_REVIEW, issues={101: "OPEN", 102: "OPEN"}, batch=numbers)
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True, fix_batch=2)

    assert code == 0
    assert stages.names.count("iter1-fix-next-review-followup") == 1
    assert "iter1-review-findings-to-github" in stages.names
    assert "round2-approve-review-followups" in stages.names
    # Findings mean the re-review was not clean, so nothing was recorded as fixed.
    assert _state_of(control).pr["closed_issues"] == []
    assert stages.closes == []


@pytest.mark.parametrize("fix_batch", [0, -1])
def test_a_non_positive_fix_batch_is_refused_before_any_run(
    tmp_path: Path, monkeypatch, capsys, fix_batch: int
) -> None:
    """Req 1: refused exactly as ``--max-iterations`` is — stderr, exit 2, no run."""
    control, _worktree = _fix_layout(tmp_path)
    _patch(monkeypatch, select_impl=_select_seq([_select_ok()]))
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), fix_batch=fix_batch)

    assert code == 2
    assert "--fix-batch must be positive." in capsys.readouterr().err
    assert stages.names == []
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []


def test_fix_batch_is_the_select_limit_and_bounds_the_fixed_subset(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 3: the flag becomes ``--limit``, so a 2-wide batch fixes 2 of 3 children."""
    control, _worktree = _fix_layout(tmp_path)
    select_impl = _select_seq(
        [_select_batch((101, 102, 103)), _select_batch((101, 102, 103)), _select_none()]
    )
    _patch(monkeypatch, select_impl=select_impl)
    stages = _FakeStages(
        issues={101: "OPEN", 102: "OPEN", 103: "OPEN"}, batch=(101, 102)
    )
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True, fix_batch=2)

    assert code == 0
    assert select_impl.calls == [None, 2, 2]
    assert [entry["number"] for entry in _state_of(control).pr["closed_issues"]] == [
        101,
        102,
    ]
    # The third child was not inspected, so it is neither fixed nor marked in progress.
    assert stages.issues[103] == "OPEN"
    assert 103 not in [call["issue"] for call in stages.closes]


def test_the_iteration_directory_exists_and_is_empty_before_f1(
    tmp_path: Path, monkeypatch
) -> None:
    """Req 5: the workflow — never the agent — creates ``artifacts/iter{N}/`` before F1."""
    numbers = (101, 102)
    control, _worktree = _fix_layout(tmp_path)
    _patch(
        monkeypatch,
        select_impl=_select_seq([_select_batch(numbers), _select_batch(numbers), _select_none()]),
    )
    stages = _FakeStages(issues={101: "OPEN", 102: "OPEN"}, batch=numbers)
    seen: dict = {}

    def _run_stage(spec, **kwargs):
        if spec.name.endswith("fix-next-review-followup"):
            directory = fix_workflow.closing_bodies_dir(
                run_dir(kwargs["runs_root"], kwargs["state"].run_id), 1
            )
            seen["path"] = directory
            seen["existed_empty"] = directory.is_dir() and not any(
                directory.iterdir()
            )
        return stages(spec, **kwargs)

    monkeypatch.setattr(fix_workflow, "run_stage", _run_stage)

    assert fix_workflow.run(pr=7, **_roots(control), approve_all=True, fix_batch=2) == 0

    assert seen["existed_empty"] is True, seen
    assert seen["path"] == (
        _runs_root(control) / _state_of(control).run_id / "artifacts" / "iter1"
    )


def test_a_dry_run_creates_no_iteration_directory(tmp_path: Path, monkeypatch, capsys) -> None:
    """Req 5 + Z14: a plan names the directory and creates nothing."""
    control, _worktree = _fix_layout(tmp_path)
    _patch(
        monkeypatch,
        select_impl=_select_seq([_select_batch((101, 102, 103)), _select_none()]),
    )
    stages = _FakeStages(batch=(101, 102, 103))
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), dry_run=True, fix_batch=3)

    assert code == 0
    out = capsys.readouterr().out
    # The whole batch is previewed, with the argv a real run would use.
    for number in (101, 102, 103):
        assert f"child:  #{number} " in out
    assert "--limit 3" in out
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []
    assert not Path(PLANNED_RUN_DIR_TEXT).exists()


def test_a_select_that_ignores_the_limit_fails_closed(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Reqs 2/3: an object-shaped ``selected`` under ``--limit`` fixes no subset — exit 1.

    ``fix.py`` always passes ``--limit``, so a return value that is not an array means the
    batch contract was not honoured. Falling back to the first child would silently restore
    the one-fix-per-iteration behaviour this task reverses.
    """
    control, _worktree = _fix_layout(tmp_path)

    def _object_only(aidt, repo, pr, timeout=github.DEFAULT_TIMEOUT, *, limit=None, **_kwargs):
        # The approval round's read is fine; the loop's must not be. Every call returns the
        # single-object shape, whatever `--limit` was passed.
        return _shape_selection(_select_ok(), None)

    _patch(monkeypatch, select_impl=_object_only)
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True)

    assert code == 1
    assert "iter1-fix-next-review-followup" not in stages.names
    assert "did not return a batch" in capsys.readouterr().err
    assert _state_of(control).status == FAILED


def test_dry_run_rejects_object_shaped_select_results(tmp_path: Path, monkeypatch, capsys) -> None:
    """Reqs 2/3: the dry-run preview must not normalize an old single-object result.

    ``--limit`` is always passed by the preview, so the array contract belongs to
    ``cmd_select``. Accepting an object here would make the preview claim a one-child
    batch even though the real loop correctly fails closed on the same malformed result.
    """
    control, _worktree = _fix_layout(tmp_path)

    def _object_only(aidt, repo, pr, timeout=github.DEFAULT_TIMEOUT, *, limit=None, **_kwargs):
        return _shape_selection(_select_ok(), None)

    _patch(monkeypatch, select_impl=_object_only)
    stages = _FakeStages()
    monkeypatch.setattr(fix_workflow, "run_stage", stages)

    code = fix_workflow.run(pr=7, **_roots(control), dry_run=True, fix_batch=3)

    assert code == 1
    assert "iter1-fix-next-review-followup" not in stages.names
    assert "did not return a batch" in capsys.readouterr().err
    runs_root = _runs_root(control)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []


def test_a_batch_records_and_closes_exactly_one_entry_per_issue(tmp_path: Path, monkeypatch) -> None:
    """Property sweep (pinned seed + runs): |closed_issues| == |batch|, bodies all distinct.

    A metamorphic check on the loop's bookkeeping: however wide the batch, one F1 runs and
    every selected issue gets its own entry and its own body — the failure mode this pins is
    "one entry per iteration", which would close only the first child.
    """
    rng = random.Random(BATCH_PROPERTY_SEED)
    base_numbers = (101, 102, 103, 104, 105)

    for case in range(BATCH_PROPERTY_RUNS):
        width = rng.randint(1, len(base_numbers))
        numbers = base_numbers[:width]
        case_dir = tmp_path / f"case-{case}"
        case_dir.mkdir()

        code, _stages, control = _batch_run(case_dir, monkeypatch, numbers)

        assert code == 0, (case, numbers)
        recorded = _state_of(control).pr["closed_issues"]
        assert [entry["number"] for entry in recorded] == list(numbers)
        assert len({entry["closing_body"] for entry in recorded}) == width


def test_the_cli_flag_threads_fix_batch_into_run(monkeypatch) -> None:
    """Req 1: ``aidw fix --fix-batch N`` reaches ``run(fix_batch=...)``, defaulting to 3.

    The workflow's own validation is proved above; this pins the CLI seam, so a renamed or
    unthreaded option fails here instead of silently running with the default width.
    """
    from typer.testing import CliRunner

    from aidw import cli

    seen: list[dict] = []

    def _fake_run(**kwargs):
        seen.append(kwargs)
        return 0

    monkeypatch.setattr(cli.fix_workflow, "run", _fake_run)
    runner = CliRunner()

    explicit = runner.invoke(cli.app, ["fix", "--pr", "7", "--fix-batch", "5"])
    default = runner.invoke(cli.app, ["fix", "--pr", "7"])

    assert explicit.exit_code == 0, explicit.output
    assert default.exit_code == 0, default.output
    assert [call["fix_batch"] for call in seen] == [5, 3]
