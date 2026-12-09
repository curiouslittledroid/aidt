"""Tests for the ``aidw review`` workflow (docs/specs/04-workflows.md §8.3, Phase 5, decision K1).

Since K1 the PR head is authoritative and its **worktree** is located. The real-run tests
therefore build the §3.2 layout from the shared ``worktree_repo`` fixture (E2.9): a control
worktree on ``main`` plus a sibling task worktree. Reviewing a worktree PR from the control
root is exactly the case that used to refuse with ``current branch `main` is not the PR
head``.
"""

from __future__ import annotations

import ast
import inspect
import json
import threading
from pathlib import Path

import pytest

from aidw import git, github, lock
from aidw.config import Issue, WARNING
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.state import (
    PLANNED_RUN_DIR_TEXT,
    FAILED,
    SUCCEEDED,
    StageRecord,
    run_dir,
)
from aidw.workflows import ladder as ladder_workflow
from aidw.workflows import review as review_workflow

#: ``worktree_repo`` checks the task branch out in ``<workspace>/task`` (§3.2).
BRANCH = "task"

FINDINGS_REVIEW = """\
Priority: Must fix
Confidence: 5
What I found: The handler trusts an unvalidated header.
Why it matters: A caller can spoof the tenant.
Trigger and effect: Any request may act as another sandbox.
Where: services/player-api/src/handler.ts:12
Suggested fix: Validate against the session sandbox.

## Verdict

**Request changes**
"""

BLOCKED_REVIEW = FINDINGS_REVIEW.replace("**Request changes**", "**Blocked**")
APPROVED_REVIEW = "No findings.\n\n## Verdict\n\n**Approve** — looks correct.\n"
AMBIGUOUS_REVIEW = FINDINGS_REVIEW.split("## Verdict", 1)[0]
NO_FINDINGS_REQUEST_CHANGES = "## Verdict\n\n**Request changes**\n"


def _roots(repo: Path) -> dict:
    target = TargetRepo.resolve(repo)
    return {
        "repo": target,
        "aidt": ToolkitPaths.resolve(),
        "workspace": WorkspacePaths.resolve(
            target, state_dir_override=repo.parent / f"{repo.name}-state"
        ),
    }


def _runs_root(repo: Path) -> Path:
    return _roots(repo)["workspace"].state_root / "runs"


class _FakeStages:
    """Fake ``run_stage`` that writes stage outputs instead of invoking Pi.

    ``honour_verify`` mirrors :func:`aidw.runner.run_stage`'s postcondition contract
    (docs/specs/05-run-state.md §10): a stage can exit 0, have its declared ``verify`` re-read external state,
    and still fail. Tests that assert on the postcondition need that, since the default
    fake replaces ``run_stage`` wholesale and the check would never run.
    """

    def __init__(
        self,
        review_text: str,
        *,
        honour_verify: bool = False,
        fail_name: str | None = None,
        publish_report: dict | None = None,
    ) -> None:
        self.names: list[str] = []
        self.repo_roots: list[Path] = []
        self.specs: list = []
        self.review_text = review_text
        self.honour_verify = honour_verify
        self.fail_name = fail_name
        #: When set, the publish stage also writes this document where ``run_stage`` tells the
        #: publisher to (`AIDW_PUBLISH_REPORT` → `<run dir>/artifacts/<stem>.report.json`), which
        #: is the Z101 primary source. ``None`` models an older checkout's publisher: no report,
        #: so the workflow falls back to the transcript.
        self.publish_report = publish_report
        #: The publish stage's final message. ``None`` keeps the default plain-line text; tests
        #: that need the shape a real agent produced (a Markdown table) set it.
        self.publish_transcript: str | None = None

    def __call__(self, spec, **kwargs):
        self.names.append(spec.name)
        self.specs.append(spec)
        self.repo_roots.append(kwargs["repo_root"])
        if kwargs.get("dry_run"):
            return StageRecord(
                name=spec.name,
                agent=spec.agent_id,
                model="test/model",
                status=SUCCEEDED,
            )
        directory = run_dir(kwargs["runs_root"], kwargs["state"].run_id)
        stages = directory / "stages"
        stages.mkdir(parents=True, exist_ok=True)
        out = stages / f"{spec.name}.out.txt"
        if spec.name == "code-review":
            out.write_text(self.review_text, encoding="utf-8")
        else:
            out.write_text(
                self.publish_transcript
                if self.publish_transcript is not None
                else (
                    "F1: created #101 https://github.com/o/r/issues/101\n"
                    "Parent issue: https://github.com/o/r/issues/100\n"
                    "Summary comment: https://github.com/o/r/pull/7#issuecomment-1\n"
                ),
                encoding="utf-8",
            )
            if self.publish_report is not None:
                report = directory / "artifacts" / "review-manifest.report.json"
                report.parent.mkdir(parents=True, exist_ok=True)
                report.write_text(json.dumps(self.publish_report), encoding="utf-8")
        status, error = SUCCEEDED, None
        if spec.name == self.fail_name:
            status, error = FAILED, "test failure"
        elif self.honour_verify and spec.verify is not None:
            verification = spec.verify()
            if verification:
                status = FAILED
                error = f"postcondition not met: {verification}"
        record = StageRecord(
            name=spec.name,
            agent=spec.agent_id,
            model="test/model",
            status=status,
            error=error,
            # The empty review case below models H1.1's double-truncation result.
            stop_reason="length" if spec.name == "code-review" and not self.review_text else None,
            attempts=2 if spec.name == "code-review" and not self.review_text else None,
            artifacts={"out": str(out)},
        )
        kwargs["state"].record_stage(record)
        return record


def _patch_load_all(monkeypatch, fake) -> None:
    """Install a fake ``load_all`` for both trees ``review`` loads agents from.

    Since 06-M1.4 the control-root rung lives in ``aidw.workflows.ladder``, while the
    PR-head worktree reload stays in the workflow: a fake that must answer both is
    installed on both modules.
    """
    for module in (ladder_workflow, review_workflow):
        monkeypatch.setattr(module, "load_all", fake)


def _patch(
    monkeypatch,
    *,
    branch=BRANCH,
    view: dict | None = None,
    gh: bool = True,
    agents: dict | None = None,
):
    _patch_load_all(
        monkeypatch, lambda aidt, repo, **_kwargs: (agents or {}, [])
    )
    monkeypatch.setattr(github, "gh_available", lambda: gh)
    monkeypatch.setattr(
        github,
        "pr_view",
        lambda repo, pr: view
        if view is not None
        else {"number": pr, "url": f"https://github.com/o/r/pull/{pr}",
              "baseRefName": "main", "headRefName": branch},
    )


def _no_run_state(repo: Path) -> None:
    runs_root = _runs_root(repo)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []


def test_review_driver_contract_and_phase_shape() -> None:
    """Z23(a): the public seam and the six named phase budgets are preserved."""
    signature = inspect.signature(review_workflow.run)
    assert str(signature) == (
        "(*, pr: 'int', repo: 'TargetRepo', aidt: 'ToolkitPaths', "
        "workspace: 'WorkspacePaths', approve_all: 'bool' = False, "
        "strict: 'bool' = False, dry_run: 'bool' = False, "
        "force_model: 'bool' = False, stream: 'bool' = False) -> 'int'"
    )
    assert list(signature.parameters) == [
        "pr",
        "repo",
        "aidt",
        "workspace",
        "approve_all",
        "strict",
        "dry_run",
        "force_model",
        "stream",
    ]
    assert [
        parameter.kind for parameter in signature.parameters.values()
    ] == [inspect.Parameter.KEYWORD_ONLY] * 9
    assert signature.parameters["approve_all"].default is False
    assert signature.return_annotation == "int"
    assert (review_workflow.R1, review_workflow.R2) == (
        "code-review",
        "review-findings-to-github",
    )
    assert review_workflow.MANIFEST_REL == "artifacts/review-manifest.json"
    assert review_workflow.PR_FOLLOWUPS == "followups_published"

    source = ast.parse(Path(review_workflow.__file__).read_text(encoding="utf-8"))
    functions = {
        node.name: node
        for node in ast.walk(source)
        if isinstance(node, ast.FunctionDef)
    }
    phases = (
        "_phase_preflight",
        "_phase_lock",
        "_phase_plan",
        "_phase_dry_run",
        "_phase_review",
        "_phase_publish",
    )
    assert all(ast.get_docstring(functions[name]) for name in phases)
    # Re-baselined 60 -> 65 by 10-OB1.2: docs/specs/run-observability.md §3.3 (Z88(c)) puts
    # the run's final `status:` line at the driver's one exit edge, so this `finally` reports
    # it for the success return and every phase `_Stop` alike.
    assert functions["run"].end_lineno - functions["run"].lineno + 1 <= 65
    assert all(
        functions[name].end_lineno - functions[name].lineno + 1 <= 80
        for name in phases
    )

    # The monkeypatch seams are module globals, not qualified runner/config accesses.
    assert "run_stage" in review_workflow.__dict__
    assert "load_all" in review_workflow.__dict__


def test_force_model_filters_author_warning_at_both_preflight_rungs(
    worktree_repo, monkeypatch
) -> None:
    """E4.6: --force-model must affect control-root and PR-head reload warnings."""
    _patch(monkeypatch)
    calls: list[Path] = []

    def _load_all(aidt, repo, **_kwargs):
        calls.append(repo)
        return {}, [Issue(WARNING, "agents", "reviewer != author")]

    _patch_load_all(monkeypatch, _load_all)
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    assert (
        review_workflow.run(
            pr=7, **_roots(worktree_repo.control), strict=True
        )
        == 2
    )
    assert calls == [worktree_repo.control]
    calls.clear()

    assert (
        review_workflow.run(
            pr=7,
            **_roots(worktree_repo.control),
            strict=True,
            force_model=True,
        )
        == 0
    )
    assert calls == [worktree_repo.control, worktree_repo.task]
    assert stages.names == ["code-review"]


# --------------------------------------------------------------------------- #
# H1.1: a double-truncated review fails with attempt evidence
# --------------------------------------------------------------------------- #


def test_empty_review_names_both_truncated_attempts(
    worktree_repo, monkeypatch, capsys
) -> None:
    _patch(monkeypatch)
    monkeypatch.setattr(review_workflow, "run_stage", _FakeStages(""))

    assert review_workflow.run(pr=7, **_roots(worktree_repo.control)) == 1

    stderr = capsys.readouterr().err
    assert "code-review: both attempts produced no final message" in stderr
    assert "final stop_reason: length" in stderr
    assert "both attempts were truncated" in stderr


# --------------------------------------------------------------------------- #
# PR-head worktree resolution (K1)
# --------------------------------------------------------------------------- #


def test_review_runs_from_a_control_root_checked_out_on_main(
    worktree_repo, monkeypatch, capsys
) -> None:
    """The K1 regression: the control root is on ``main``, the PR head is not.

    ``aidw run prompt-to-fix`` reviews straight after ``implement``, which worked in the
    task worktree; the chain hands ``review`` the control-root ``TargetRepo``, so the
    ``git.current_branch(repo.root) == headRefName`` preflight could never pass and the
    chain stopped with ``chain stopped: `review` exited 4`` on every worktree run.
    """
    _patch(monkeypatch)
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    assert git.current_branch(worktree_repo.control) == "main"

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control))

    assert code == 0
    out = capsys.readouterr().out
    assert f"branch: {BRANCH}" in out
    # Every stage reads the PR-head worktree, never the control root.
    assert stages.repo_roots == [worktree_repo.task]
    state = json.loads(
        (next(_runs_root(worktree_repo.control).iterdir()) / "state.json").read_text(
            encoding="utf-8"
        )
    )
    assert state["repo_root"] == str(worktree_repo.task)
    assert state["git"]["branch"] == BRANCH


def test_a_pr_head_checked_out_here_still_reviews_in_place(
    worktree_repo, monkeypatch
) -> None:
    """A PR whose head *is* the invoking worktree's branch is unchanged (no relocation)."""
    _patch(monkeypatch, branch="main")
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    assert review_workflow.run(pr=7, **_roots(worktree_repo.control)) == 0
    assert stages.repo_roots == [worktree_repo.control]


def test_missing_pr_head_worktree_is_refused_with_the_command(
    worktree_repo, monkeypatch, capsys
) -> None:
    _patch(monkeypatch, branch="03-E4.1")  # the PR head is known but not checked out
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control))

    assert code == 4
    assert stages.names == []
    _no_run_state(worktree_repo.control)
    err = capsys.readouterr().err
    assert "no worktree for `03-E4.1`" in err
    assert (
        f"git -C {worktree_repo.workspace / 'main'} worktree add -b 03-E4.1 "
        f"{worktree_repo.workspace / '03-E4.1'} main"
    ) in err


def test_missing_pr_head_worktree_dry_run_plans_the_command(
    worktree_repo, monkeypatch, capsys
) -> None:
    _patch(monkeypatch, branch="03-E4.1")
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control), dry_run=True)

    assert code == 0
    out = capsys.readouterr().out
    planned = worktree_repo.workspace / "03-E4.1"
    assert f"worktree (planned): {planned}" in out
    assert (
        f"branch-setup (planned): git -C {worktree_repo.workspace / 'main'} worktree "
        f"add -b 03-E4.1 {planned} main"
    ) in out
    assert "branch: 03-E4.1" in out
    # No worktree to plan in: the plan falls back to the invoking worktree, still exit 0.
    assert stages.repo_roots and all(
        root == worktree_repo.control for root in stages.repo_roots
    )


def test_dry_run_unanswerable_pr_read_is_branch_unknown(
    worktree_repo, monkeypatch, capsys
) -> None:
    _patch(monkeypatch, gh=False)
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control), dry_run=True)

    assert code == 0
    out = capsys.readouterr().out
    assert "branch: unknown (`gh` not found)" in out
    assert stages.repo_roots and all(
        root == worktree_repo.control for root in stages.repo_roots
    )


def test_a_config_error_in_the_worktree_is_a_usage_error(
    worktree_repo, monkeypatch
) -> None:
    """The reloaded worktree config can fail where the control root did not."""
    from aidw.config import ERROR, Issue

    _patch(monkeypatch)
    calls: list[Path] = []

    def _load_all(aidt, repo, **_kwargs):
        calls.append(repo)
        if repo == worktree_repo.task:
            return {}, [Issue(ERROR, "config", "bad config in the PR worktree")]
        return {}, []

    _patch_load_all(monkeypatch, _load_all)
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    assert review_workflow.run(pr=7, **_roots(worktree_repo.control)) == 2
    assert calls == [worktree_repo.control, worktree_repo.task]
    assert stages.names == []
    _no_run_state(worktree_repo.control)


# --------------------------------------------------------------------------- #
# Stages, verdicts and publication (docs/specs/04-workflows.md §8.3)
# --------------------------------------------------------------------------- #


def test_dry_run_plans_both_stages(worktree_repo, monkeypatch, capsys) -> None:
    _patch(monkeypatch)
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control), dry_run=True)

    assert code == 0
    assert stages.names == ["code-review", "review-findings-to-github"]
    assert stages.repo_roots == [worktree_repo.task, worktree_repo.task]
    out = capsys.readouterr().out
    assert f"worktree (planned): {worktree_repo.task}" in out
    # W1.2 (c3): the manifest pointer is *named*, never fabricated — one placeholder root,
    # and the same value reaches the publisher argv R2 is planned with.
    planned_manifest = f"{PLANNED_RUN_DIR_TEXT}/artifacts/review-manifest.json"
    assert f"manifest: {planned_manifest}" in out
    assert "publisher argv: " in out and planned_manifest in out
    # 10-OB1.2: no run record exists, so the dry run keeps its own line and gains no
    # `status:` line (W1.2/Z14).
    assert "status:" not in out
    _no_run_state(worktree_repo.control)
    # `<run dir>` is relative, so a stray write would land in the working tree, not `runs/`.
    assert not Path(PLANNED_RUN_DIR_TEXT).exists()


def test_blocked_does_not_publish(worktree_repo, monkeypatch, capsys) -> None:
    _patch(monkeypatch)
    stages = _FakeStages(BLOCKED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control))

    assert code == 3
    # 10-OB1.2 (docs/specs/run-observability.md §3.3, Z88(c)): the additive final status
    # line. A blocked review records no gate and no verdict reason §3.2 names, so the
    # taxonomy's own fallback is the honest answer — never an invented reason.
    captured = capsys.readouterr()
    assert captured.out.splitlines()[-1] == "status: blocked (unknown)"
    assert sum(line.startswith("status: ") for line in captured.out.splitlines()) == 1
    assert "review-findings-to-github" not in stages.names
    directory = next(_runs_root(worktree_repo.control).iterdir())
    recorded = json.loads(
        (directory / "artifacts" / "findings.json").read_text(encoding="utf-8")
    )
    assert recorded["verdict"] == "Blocked"
    assert not (directory / "artifacts" / "review-manifest.json").exists()
    # The evidence artifact keeps its bare ids and gains no review identity
    # (docs/specs/08-decisions.md §17 Z99(2)): the publisher never reads it.
    assert "reviewId" not in recorded


def test_approved_without_findings_stops(worktree_repo, monkeypatch) -> None:
    _patch(monkeypatch)
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control))

    assert code == 0
    assert stages.names == ["code-review"]
    # The chain's graceful-end guard reads this marker (decision I2): an approving review
    # that published nothing is recorded explicitly, never left to be inferred.
    directory = next(_runs_root(worktree_repo.control).iterdir())
    recorded = json.loads((directory / "state.json").read_text(encoding="utf-8"))
    assert recorded["pr"][review_workflow.PR_FOLLOWUPS] is False


def test_request_changes_publishes_and_records(worktree_repo, monkeypatch, capsys) -> None:
    _patch(monkeypatch)
    stages = _FakeStages(FINDINGS_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control))

    assert code == 0
    # docs/specs/run-observability.md §3.3 (Z88(c)): bare for `succeeded`.
    captured = capsys.readouterr()
    assert captured.out.splitlines()[-1] == "status: succeeded"
    assert sum(line.startswith("status: ") for line in captured.out.splitlines()) == 1
    assert stages.names == ["code-review", "review-findings-to-github"]
    directory = next(_runs_root(worktree_repo.control).iterdir())
    manifest = json.loads(
        (directory / "artifacts" / "review-manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["findings"][0]["priority"] == "must-fix"
    assert manifest["findings"][0]["id"] == "F1"
    recorded = json.loads((directory / "state.json").read_text(encoding="utf-8"))
    # 04-X5.1 (docs/specs/04-workflows.md §8.4, docs/specs/08-decisions.md §17 Z98(2)): one write site, one
    # identity — a single `review` passes the run id, scoped onto the bare `F{n}` by the
    # publisher. The manifest is the only place the identity is written.
    assert manifest["reviewId"] == recorded["run_id"]
    assert recorded["pr"][review_workflow.PR_FOLLOWUPS] is True


def test_the_publish_record_comes_from_the_publishers_report(
    worktree_repo, monkeypatch
) -> None:
    """Z101: the run state reads the publisher's report, not the agent's prose.

    The integration test found the defect this pins: the R2 agent reported the publisher's lines
    inside a Markdown table, the anchored regex matched nothing, and a review that created parent
    #18 and children #19–#22 recorded ``parent_issue: null, child_issues: {}``. Here the transcript
    says nothing usable at all and the report still has to land in both ``state.json`` and
    ``artifacts/review.json``.
    """
    _patch(monkeypatch)
    report = {
        "schema_version": 1,
        "review_id": "20261208T225434Z-pr-7-review",
        "parent_issue": {"number": 100, "url": "https://github.com/o/r/issues/100"},
        "summary_comment": {
            "number": None,
            "url": "https://github.com/o/r/pull/7#issuecomment-1",
        },
        "child_issues": {
            "20261208T225434Z-pr-7-review:F1": {
                "number": 101,
                "url": "https://github.com/o/r/issues/101",
                "action": "created",
            }
        },
    }
    stages = _FakeStages(FINDINGS_REVIEW, publish_report=report)
    # The stage's final message is the table shape a real agent produced.
    stages.publish_transcript = None
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    assert review_workflow.run(pr=7, **_roots(worktree_repo.control)) == 0

    directory = next(_runs_root(worktree_repo.control).iterdir())
    recorded = json.loads((directory / "state.json").read_text(encoding="utf-8"))
    artifact = json.loads(
        (directory / "artifacts" / "review.json").read_text(encoding="utf-8")
    )
    for published in (recorded["pr"], artifact):
        assert published["parent_issue"] == {
            "number": 100,
            "url": "https://github.com/o/r/issues/100",
        }
        assert set(published["child_issues"]) == {"20261208T225434Z-pr-7-review:F1"}
        assert published["summary_comment"]["url"].endswith("issuecomment-1")


def test_a_publish_with_only_a_table_shaped_transcript_still_records_children(
    worktree_repo, monkeypatch
) -> None:
    """The fallback path: an older checkout's publisher writes no report.

    Its lines arrive inside a table, so the run state has to read them there — otherwise the
    same silent empty record returns for every publisher run without the report handoff.
    """
    _patch(monkeypatch)
    stages = _FakeStages(FINDINGS_REVIEW, publish_report=None)
    stages.publish_transcript = (
        "Publication succeeded.\n\n"
        "**Parent issue:** #100 https://github.com/o/r/issues/100\n"
        "| Scoped ID | Line |\n|---|---|\n"
        "| `F1` | `F1: created #101 https://github.com/o/r/issues/101` |\n"
    )
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    assert review_workflow.run(pr=7, **_roots(worktree_repo.control)) == 0

    directory = next(_runs_root(worktree_repo.control).iterdir())
    recorded = json.loads((directory / "state.json").read_text(encoding="utf-8"))
    assert recorded["pr"]["parent_issue"]["number"] == 100
    assert set(recorded["pr"]["child_issues"]) == {"F1"}
    assert not (
        directory / "artifacts" / "review-manifest.report.json"
    ).exists()


def test_the_publisher_is_told_an_absolute_manifest_path(
    worktree_repo, monkeypatch
) -> None:
    """E7.3's PR 110: a run-dir-relative pointer sent the publisher into the target repo.

    The stage runs with the target repo as its cwd, so only an absolute path points at the
    manifest the workflow actually wrote.
    """
    _patch(monkeypatch)
    stages = _FakeStages(FINDINGS_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    assert review_workflow.run(pr=7, **_roots(worktree_repo.control)) == 0

    extra = stages.specs[-1].extra
    assert "relative to the repository root" not in extra
    directory = next(_runs_root(worktree_repo.control).iterdir())
    manifest = directory / "artifacts" / "review-manifest.json"
    assert str(manifest) in extra
    assert manifest.exists()


def test_a_publisher_that_publishes_nothing_fails_the_review(
    worktree_repo, monkeypatch, capsys
) -> None:
    """A silent non-publication must never be recorded as ``followups_published``.

    PR 110's publisher could not find the manifest, stopped, reported the blocker and exited
    0. The review was recorded as having published, so ``aidw fix`` failed one workflow
    later with a confusing "no parent issue" error instead of this stage failing now.
    """
    _patch(monkeypatch)
    monkeypatch.setattr(
        github,
        "verify_published",
        lambda *args, **kwargs: (
            "no review-follow-up parent issue exists for this PR: the publisher stage "
            "reported success without publishing the findings"
        ),
    )
    stages = _FakeStages(FINDINGS_REVIEW, honour_verify=True)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control))

    assert code == 1
    # docs/specs/run-observability.md §3.3 (Z88(c)): R2's postcondition failing is a stage
    # failure, so §3.2 ranks it `stage-error`.
    captured = capsys.readouterr()
    assert captured.out.splitlines()[-1] == "status: failed (stage-error)"
    assert sum(line.startswith("status: ") for line in captured.out.splitlines()) == 1
    directory = next(_runs_root(worktree_repo.control).iterdir())
    recorded = json.loads((directory / "state.json").read_text(encoding="utf-8"))
    assert recorded["status"] == FAILED
    assert review_workflow.PR_FOLLOWUPS not in recorded["pr"]


def test_preflight_rejects_non_main_base(worktree_repo, monkeypatch) -> None:
    _patch(
        monkeypatch,
        view={"number": 7, "url": "u", "baseRefName": "develop", "headRefName": BRANCH},
    )
    monkeypatch.setattr(review_workflow, "run_stage", _FakeStages(APPROVED_REVIEW))
    assert review_workflow.run(pr=7, **_roots(worktree_repo.control)) == 4


def test_preflight_missing_pr(worktree_repo, monkeypatch) -> None:
    _patch(monkeypatch, view=None)
    monkeypatch.setattr(github, "pr_view", lambda repo, pr: None)
    monkeypatch.setattr(review_workflow, "run_stage", _FakeStages(APPROVED_REVIEW))
    assert review_workflow.run(pr=7, **_roots(worktree_repo.control)) == 2


def test_missing_gh_is_refused_before_lock_or_run_state(worktree_repo, monkeypatch) -> None:
    _patch(monkeypatch, gh=False)
    monkeypatch.setattr(review_workflow, "run_stage", _FakeStages(APPROVED_REVIEW))

    assert review_workflow.run(pr=7, **_roots(worktree_repo.control)) == 4
    _no_run_state(worktree_repo.control)


def test_ambiguous_verdict_blocks_without_publishing(worktree_repo, monkeypatch) -> None:
    _patch(monkeypatch)
    stages = _FakeStages(AMBIGUOUS_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    assert review_workflow.run(pr=7, **_roots(worktree_repo.control)) == 3
    assert stages.names == ["code-review"]
    directory = next(_runs_root(worktree_repo.control).iterdir())
    recorded = json.loads((directory / "state.json").read_text(encoding="utf-8"))
    assert recorded["status"] == "blocked"
    assert review_workflow.PR_FOLLOWUPS not in recorded["pr"]


def test_request_changes_without_parsed_findings_blocks(worktree_repo, monkeypatch) -> None:
    _patch(monkeypatch)
    stages = _FakeStages(NO_FINDINGS_REQUEST_CHANGES)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    assert review_workflow.run(pr=7, **_roots(worktree_repo.control)) == 3
    assert stages.names == ["code-review"]
    directory = next(_runs_root(worktree_repo.control).iterdir())
    recorded = json.loads((directory / "state.json").read_text(encoding="utf-8"))
    assert recorded["status"] == "blocked"
    assert review_workflow.PR_FOLLOWUPS not in recorded["pr"]


@pytest.mark.parametrize(
    ("review_text", "fail_name"),
    [(APPROVED_REVIEW, "code-review"), (FINDINGS_REVIEW, "review-findings-to-github")],
)
def test_core_stage_failure_is_failed_without_followup_marker(
    worktree_repo, monkeypatch, review_text: str, fail_name: str
) -> None:
    _patch(monkeypatch)
    stages = _FakeStages(review_text, fail_name=fail_name)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    assert review_workflow.run(pr=7, **_roots(worktree_repo.control)) == 1
    directory = next(_runs_root(worktree_repo.control).iterdir())
    recorded = json.loads((directory / "state.json").read_text(encoding="utf-8"))
    assert recorded["status"] == "failed"
    assert review_workflow.PR_FOLLOWUPS not in recorded["pr"]
    with lock.acquire(_roots(worktree_repo.control)["workspace"].state_root, worktree_repo.task):
        pass


# --------------------------------------------------------------------------- #
# One run per worktree (E2.7, EXTRACTION.md §3.2/§3.10)
# --------------------------------------------------------------------------- #


def test_a_held_worktree_lock_is_refused_before_any_run_state(
    worktree_repo, monkeypatch, capsys
) -> None:
    """``review`` keys on the re-resolved PR-head worktree, not the control root."""
    _patch(monkeypatch)
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)
    roots = _roots(worktree_repo.control)

    with lock.acquire(roots["workspace"].state_root, worktree_repo.task):
        code = review_workflow.run(pr=7, **roots)

    assert code == 4
    assert stages.names == []
    _no_run_state(worktree_repo.control)
    err = capsys.readouterr().err
    assert "another aidw run is already active" in err
    assert str(worktree_repo.task) in err


def test_two_concurrent_review_runs_from_one_worktree_are_refused(
    worktree_repo, monkeypatch, capsys
) -> None:
    """A live review refuses a second one for the same PR-head worktree."""
    _patch(monkeypatch)
    entered, release = threading.Event(), threading.Event()

    class _BlockingStages(_FakeStages):
        def __call__(self, spec, **kwargs):
            entered.set()
            assert release.wait(timeout=60), "the holder was never released"
            return super().__call__(spec, **kwargs)

    monkeypatch.setattr(review_workflow, "run_stage", _BlockingStages(APPROVED_REVIEW))
    roots = _roots(worktree_repo.control)
    outcome: dict = {}

    def hold() -> None:
        try:
            outcome["code"] = review_workflow.run(pr=7, **roots)
        except BaseException as exc:  # pragma: no cover - asserted via ``outcome``
            outcome["error"] = exc

    holder = threading.Thread(target=hold, name="aidw-review-run")
    holder.start()
    assert entered.wait(timeout=60), "the holding run never reached a stage"

    refused = review_workflow.run(pr=7, **roots)

    release.set()
    holder.join(timeout=60)
    assert not holder.is_alive()
    assert "error" not in outcome, outcome.get("error")

    assert refused == 4
    assert outcome["code"] == 0
    assert len(list(_runs_root(worktree_repo.control).iterdir())) == 1
    assert "another aidw run is already active" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("review_text", "expected"),
    [
        (APPROVED_REVIEW, 0),
        (BLOCKED_REVIEW, 3),
        (AMBIGUOUS_REVIEW, 3),
        (NO_FINDINGS_REQUEST_CHANGES, 3),
        ("", 1),
    ],
)
def test_the_lock_is_released_on_every_exit_path(
    worktree_repo, monkeypatch, review_text: str, expected: int
) -> None:
    _patch(monkeypatch)
    monkeypatch.setattr(review_workflow, "run_stage", _FakeStages(review_text))
    roots = _roots(worktree_repo.control)

    assert review_workflow.run(pr=7, **roots) == expected

    with lock.acquire(roots["workspace"].state_root, worktree_repo.task):
        pass


# --------------------------------------------------------------------------- #
# core vs repo-optional preflight (E4.5a, D12/D13, EXTRACTION.md §3.5)
# --------------------------------------------------------------------------- #


def test_a_disabled_core_publisher_is_refused_before_any_side_effect(
    worktree_repo, monkeypatch, capsys
) -> None:
    """Prompt-fixed: R2 (the review publisher) is core — only I3/I4 are repo-optional."""
    config = worktree_repo.control / "aidw" / "config.yaml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(
        "schema_version: 1\n"
        "workflows:\n"
        "  review:\n"
        "    stages:\n"
        "      - id: R1\n"
        "      - id: R2\n"
        "        enabled: false\n",
        encoding="utf-8",
    )
    _patch(monkeypatch)
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control), dry_run=True)

    assert code == 2
    err = capsys.readouterr().err
    assert "workflows.review.stages" in err
    assert "R2" in err
    assert "core stage cannot be disabled" in err
    assert stages.names == []
    _no_run_state(worktree_repo.control)


# --------------------------------------------------------------------------- #
# repo-added stages (E4.5b req 1/req 6, EXTRACTION.md §3.5)
# --------------------------------------------------------------------------- #

#: The declared `prompt:` of a repo-added review stage, relative to the target root.
REPO_ADDED_PROMPT = "aidw/prompts/repo-added.md"

#: Stand-in agent configs: `load_all` is faked, so only the ids matter — a repo-added
#: stage's declared `agent` is *existence*-checked against this dict (E4.5b req 4).
_AGENTS = {"code-reviewer": object(), "review-publisher": object()}


def _declared_review_stages(entries: list[dict[str, object]]) -> str:
    """``aidw/config.yaml`` text declaring ``workflows.review.stages = entries``."""
    lines = ["schema_version: 1", "workflows:", "  review:", "    stages:"]
    for entry in entries:
        for index, (key, value) in enumerate(entry.items()):
            prefix = "      - " if index == 0 else "        "
            rendered = (
                ("true" if value else "false") if isinstance(value, bool) else str(value)
            )
            lines.append(f"{prefix}{key}: {rendered}")
    return "\n".join(lines) + "\n"


def _write_repo_added_prompt(*roots: Path) -> None:
    """Write the repo-added stage's prompt into each root.

    The preflight resolves it against the **control** root (the tree under check) and the
    plan against the located **worktree**, so a real-run test needs it in both — exactly
    as a committed repo prompt file is.
    """
    for root in roots:
        path = root / REPO_ADDED_PROMPT
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# repo-added stage\n", encoding="utf-8")


def _write_stages_config(root: Path, entries: list[dict[str, object]]) -> None:
    config = root / "aidw" / "config.yaml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(_declared_review_stages(entries), encoding="utf-8")


def _repo_added(stage_id: str) -> dict[str, object]:
    return {"id": stage_id, "agent": "code-reviewer", "prompt": REPO_ADDED_PROMPT}


#: R1/R2 in registry order, one repo-added stage before R1, one between R1 and R2, one
#: after R2 — the whole declared order req 6 fixes.
_ENTRIES_AROUND_R1_R2 = [
    _repo_added("review-lint"),
    {"id": "R1"},
    _repo_added("review-notes"),
    {"id": "R2"},
    _repo_added("review-digest"),
]


def test_a_repo_added_stage_is_planned_in_declared_order_in_the_dry_run(
    worktree_repo, monkeypatch, capsys
) -> None:
    """Req 6: the dry run walks the full plan — no ``too many values to unpack``."""
    _write_stages_config(worktree_repo.control, _ENTRIES_AROUND_R1_R2)
    _write_repo_added_prompt(worktree_repo.control, worktree_repo.task)
    _patch(monkeypatch, agents=_AGENTS)
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control), dry_run=True)

    assert code == 0
    assert stages.names == [
        "review-lint",
        "code-review",
        "review-notes",
        "review-findings-to-github",
        "review-digest",
    ]
    out = capsys.readouterr().out
    assert "review-lint [succeeded] (planned)" in out
    # R2 keeps its §8.3 suffix; a repo-added stage never gets one.
    assert "review-findings-to-github [succeeded] (planned)" in out
    assert "(runs only when R1 reports findings)" in out
    assert "review-digest [succeeded] (planned)" in out


def test_repo_added_stages_run_in_declared_order_on_the_findings_path(
    worktree_repo, monkeypatch
) -> None:
    """Req 6: before R1, between R1 and R2 (after the verdict/artifacts), then after R2."""
    _write_stages_config(worktree_repo.control, _ENTRIES_AROUND_R1_R2)
    _write_repo_added_prompt(worktree_repo.control, worktree_repo.task)
    _patch(monkeypatch, agents=_AGENTS)
    stages = _FakeStages(FINDINGS_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control))

    assert code == 0
    assert stages.names == [
        "review-lint",
        "code-review",
        "review-notes",
        "review-findings-to-github",
        "review-digest",
    ]
    # R2 published, and the trailing stage did not disturb the recorded state.
    directory = next(_runs_root(worktree_repo.control).iterdir())
    recorded = json.loads((directory / "state.json").read_text(encoding="utf-8"))
    assert recorded["pr"][review_workflow.PR_FOLLOWUPS] is True
    assert recorded["status"] == "succeeded"


def test_an_approving_review_stops_before_every_later_repo_added_stage(
    worktree_repo, monkeypatch
) -> None:
    """Req 6: §8.3's else-stop — nothing declared after R1 runs on the Approve path."""
    _write_stages_config(worktree_repo.control, _ENTRIES_AROUND_R1_R2)
    _write_repo_added_prompt(worktree_repo.control, worktree_repo.task)
    _patch(monkeypatch, agents=_AGENTS)
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control))

    assert code == 0
    # Only what is declared before R1 runs; the between/after stages never do.
    assert stages.names == ["review-lint", "code-review"]


def test_a_blocked_review_stops_before_every_later_repo_added_stage(
    worktree_repo, monkeypatch
) -> None:
    """Req 6: a Blocked verdict keeps its exit 3 and stops before R2's neighbours."""
    _write_stages_config(worktree_repo.control, _ENTRIES_AROUND_R1_R2)
    _write_repo_added_prompt(worktree_repo.control, worktree_repo.task)
    _patch(monkeypatch, agents=_AGENTS)
    stages = _FakeStages(BLOCKED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control))

    assert code == 3
    assert stages.names == ["review-lint", "code-review"]


def test_a_repo_added_stage_with_a_missing_prompt_is_refused(
    worktree_repo, monkeypatch, capsys
) -> None:
    """Req 5: the preflight refuses exit 2 with ``format_issues`` text, no traceback."""
    _write_stages_config(worktree_repo.control, _ENTRIES_AROUND_R1_R2)
    _patch(monkeypatch, agents=_AGENTS)
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control), dry_run=True)

    assert code == 2
    err = capsys.readouterr().err
    assert "workflows.review.stages" in err
    assert "`review-lint`" in err
    assert "prompt does not resolve" in err
    assert stages.names == []
    _no_run_state(worktree_repo.control)


def test_a_repo_added_stage_with_an_unknown_agent_is_refused(
    worktree_repo, monkeypatch, capsys
) -> None:
    """Req 4/req 5: an unknown declared ``agent`` refuses here, not in ``run_stage``."""
    entries = [dict(entry) for entry in _ENTRIES_AROUND_R1_R2]
    entries[0]["agent"] = "no-such-agent"
    _write_stages_config(worktree_repo.control, entries)
    _write_repo_added_prompt(worktree_repo.control, worktree_repo.task)
    _patch(monkeypatch, agents=_AGENTS)
    stages = _FakeStages(APPROVED_REVIEW)
    monkeypatch.setattr(review_workflow, "run_stage", stages)

    code = review_workflow.run(pr=7, **_roots(worktree_repo.control), dry_run=True)

    assert code == 2
    err = capsys.readouterr().err
    assert "unknown agent `no-such-agent`" in err
    assert stages.names == []
