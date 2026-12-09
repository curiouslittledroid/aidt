"""Tests for the GitHub helper layer (docs/specs/06-configuration.md §13, Phase 5)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from aidw import github
from aidw.paths import REVIEW_FOLLOWUP_CONFIG_ENV_VAR


def test_build_publish_argv_with_pr() -> None:
    argv = github.build_publish_argv(
        Path("/aidt/prompts/scripts/review-followup/publish_review_followups.py"),
        42,
        Path("/runs/x/artifacts/review-manifest.json"),
    )
    assert argv[:2] == [
        sys.executable,
        "/aidt/prompts/scripts/review-followup/publish_review_followups.py",
    ]
    assert argv[argv.index("--pr") + 1] == "42"
    assert argv[argv.index("--input") + 1].endswith("review-manifest.json")
    assert "--dry-run" not in argv


def test_build_publish_argv_dry_run_without_pr() -> None:
    argv = github.build_publish_argv(
        Path("/s.py"), None, Path("/m.json"), dry_run=True
    )
    assert "--pr" not in argv
    assert argv[-1] == "--dry-run"


def test_build_followup_argv() -> None:
    argv = github.build_followup_argv(
        Path("/s.py"), "select", 42, allow_branch_mismatch=True
    )
    assert argv == [
        sys.executable,
        "/s.py",
        "select",
        "--pr",
        "42",
        "--allow-branch-mismatch",
    ]


def test_parse_publish_output() -> None:
    stdout = (
        "Repository: o/r\n"
        "PR: #42 https://github.com/o/r/pull/42\n"
        "Findings: 2\n"
        "F1: created #101 https://github.com/o/r/issues/101\n"
        "F2: updated #102 https://github.com/o/r/issues/102\n"
        "Parent issue: https://github.com/o/r/issues/100\n"
        "Summary comment: https://github.com/o/r/pull/42#issuecomment-999\n"
    )
    parsed = github.parse_publish_output(stdout)
    assert parsed["parent_issue"]["number"] == 100
    assert set(parsed["child_issues"]) == {"F1", "F2"}
    assert parsed["child_issues"]["F2"]["action"] == "updated"
    assert parsed["summary_comment"]["url"].endswith("issuecomment-999")


def test_parse_publish_output_keys_children_by_the_scoped_id() -> None:
    """Z99: the composed ``<reviewId>:<id>`` is the key, its colon included.

    Hand-calculated from docs/specs/04-workflows.md §8.4: two reviews of one PR publish two
    ``F1`` children, and the run state must be able to address each — which a bare-id key cannot
    do. A regex anchored on ``^(F\\d+)`` truncated the id at the colon and collapsed both entries.
    """
    stdout = (
        "Findings: 2\n"
        "20261208T105852Z-pr-276-review:F1: created #278 https://github.com/o/r/issues/278\n"
        "20261208T105852Z-pr-276-fix:iter2:F1: created #301 https://github.com/o/r/issues/301\n"
        "20261208T105852Z-pr-276-fix:iter2:F2: preserved-closed #279 https://github.com/o/r/issues/279\n"
        "Parent issue: https://github.com/o/r/issues/100\n"
    )

    children = github.parse_publish_output(stdout)["child_issues"]

    assert set(children) == {
        "20261208T105852Z-pr-276-review:F1",
        "20261208T105852Z-pr-276-fix:iter2:F1",
        "20261208T105852Z-pr-276-fix:iter2:F2",
    }
    assert children["20261208T105852Z-pr-276-fix:iter2:F1"] == {
        "url": "https://github.com/o/r/issues/301",
        "number": 301,
        "action": "created",
    }
    assert children["20261208T105852Z-pr-276-fix:iter2:F2"]["action"] == (
        "preserved-closed"
    )


#: The R2 agent's actual final message, verbatim from run `20261208T225434Z-pr-17-review`
#: (04-X5.1's integration test, defect found in the A2 scenario): the publisher's lines arrive
#: inside a Markdown table and the parent line carries bold. `_PARENT_LINE`/`_CHILD_LINE` were
#: anchored at `^`, so this text parsed to nothing and a publish that created a parent and four
#: children was recorded as having created none.
OBSERVED_TABLE_REPORT = """Publication succeeded and verification passed.

## Result

**PR:** #17 \u2014 https://github.com/curiouslittledroid/aidt-itest/pull/17
**Parent issue:** #18 \u2014 https://github.com/curiouslittledroid/aidt-itest/issues/18 ("Review follow-ups")
**PR summary comment:** https://github.com/curiouslittledroid/aidt-itest/pull/17#issuecomment-7533912532

**Review ID:** `20261208T225434Z-pr-17-review`

### Child issues (publisher lines verbatim)

| Scoped ID | Publisher action line | Priority | Conf | Title |
|---|---|---|---|---|
| `20261208T225434Z-pr-17-review:F1` | `20261208T225434Z-pr-17-review:F1: created #19 https://github.com/curiouslittledroid/aidt-itest/issues/19` | must-fix | 5 | SQL built by concatenation |
| `20261208T225434Z-pr-17-review:F2` | `20261208T225434Z-pr-17-review:F2: created #20 https://github.com/curiouslittledroid/aidt-itest/issues/20` | should-fix | 5 | loadall never closes |
"""


def test_parse_publish_output_reads_a_markdown_report() -> None:
    """Z101: a table cell must not hide the publisher's lines.

    The fallback parse is no longer the primary source (the report file is), but it still has to
    survive the presentation a real agent chose — otherwise an older checkout's publisher, which
    writes no report, silently records nothing again.
    """
    parsed = github.parse_publish_output(OBSERVED_TABLE_REPORT)

    assert parsed["parent_issue"] == {
        "url": "https://github.com/curiouslittledroid/aidt-itest/issues/18",
        "number": 18,
    }
    assert parsed["summary_comment"]["url"].endswith("issuecomment-7533912532")
    assert set(parsed["child_issues"]) == {
        "20261208T225434Z-pr-17-review:F1",
        "20261208T225434Z-pr-17-review:F2",
    }
    # The table's first column repeats the id in a cell of its own; it must not become a second
    # entry or steal the action from the real line.
    assert parsed["child_issues"]["20261208T225434Z-pr-17-review:F1"] == {
        "url": "https://github.com/curiouslittledroid/aidt-itest/issues/19",
        "number": 19,
        "action": "created",
    }


def test_a_marker_is_not_mistaken_for_a_publish_line() -> None:
    """The child marker carries the same id; only `<id>: <action> #N <url>` is a publish line."""
    marker = (
        "<!-- mythical-forge-review-follow-up: "
        "pr=https://github.com/o/r/pull/1 finding=20261208T105852Z-pr-1-review:F1 -->\n"
    )
    assert github.parse_publish_output(marker)["child_issues"] == {}


def _report_document(children: dict, parent_number: int = 18) -> dict:
    return {
        "schema_version": 1,
        "review_id": "20261208T225434Z-pr-17-review",
        "repository": "o/r",
        "pr": 17,
        "parent_issue": {
            "number": parent_number,
            "url": f"https://github.com/o/r/issues/{parent_number}",
        },
        "summary_comment": {
            "number": None,
            "url": "https://github.com/o/r/pull/17#issuecomment-2",
        },
        "child_issues": children,
    }


def test_published_issues_prefers_the_publisher_report(tmp_path: Path) -> None:
    """Z101: the report beats a transcript that says nothing usable."""
    directory = tmp_path / "artifacts"
    directory.mkdir()
    manifest = directory / "review-manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    children = {
        "20261208T225434Z-pr-17-review:F1": {
            "number": 19,
            "url": "https://github.com/o/r/issues/19",
            "action": "created",
        }
    }
    github.publish_report_path(directory, manifest).write_text(
        json.dumps(_report_document(children)), encoding="utf-8"
    )

    published = github.published_issues(directory, manifest, "the agent said nothing")

    assert published["parent_issue"]["number"] == 18
    assert published["child_issues"] == children


def test_published_issues_falls_back_to_the_transcript(tmp_path: Path) -> None:
    """No report file (an older checkout's publisher) keeps Z100(e)'s text fallback."""
    directory = tmp_path / "artifacts"
    directory.mkdir()
    manifest = directory / "review-manifest.json"
    transcript = (
        "20261208T225434Z-pr-17-review:F1: created #19 https://github.com/o/r/issues/19\n"
        "Parent issue: https://github.com/o/r/issues/18\n"
    )

    published = github.published_issues(directory, manifest, transcript)

    assert published["parent_issue"]["number"] == 18
    assert list(published["child_issues"]) == ["20261208T225434Z-pr-17-review:F1"]


def test_published_issues_falls_back_when_the_report_is_unusable(tmp_path: Path) -> None:
    """A corrupt report must not fail a publish that already happened and was verified."""
    directory = tmp_path / "artifacts"
    directory.mkdir()
    manifest = directory / "review-manifest.json"
    github.publish_report_path(directory, manifest).write_text(
        "{not json", encoding="utf-8"
    )

    published = github.published_issues(
        directory, manifest, "Parent issue: https://github.com/o/r/issues/18\n"
    )

    assert published["parent_issue"]["number"] == 18


def test_the_report_path_is_named_for_the_manifest(tmp_path: Path) -> None:
    """One directory, one publish per manifest stem: a loop iteration cannot clobber another."""
    directory = tmp_path / "artifacts"
    review = github.publish_report_path(directory, Path("review-manifest.json"))
    iteration = github.publish_report_path(directory, Path("iter2-review-manifest.json"))

    assert review.name == "review-manifest.report.json"
    assert iteration.name == "iter2-review-manifest.report.json"
    assert review != iteration


def test_pr_view_parses_gh_json(monkeypatch) -> None:
    payload = {
        "number": 7,
        "url": "https://github.com/o/r/pull/7",
        "baseRefName": "main",
        "headRefName": "03-E4.1",
    }

    monkeypatch.setattr(
        github, "_run", lambda argv, repo, timeout=github.DEFAULT_TIMEOUT: (0, json.dumps(payload), "")
    )
    assert github.pr_view(Path("/repo"), 7) == payload


def test_pr_view_returns_none_on_failure(monkeypatch) -> None:
    monkeypatch.setattr(
        github, "_run", lambda argv, repo, timeout=github.DEFAULT_TIMEOUT: (1, "", "nope")
    )
    assert github.pr_view(Path("/repo"), 7) is None


def _script_result(stdout: str, exit_code: int = 0, stderr: str = "") -> github.ScriptResult:
    return github.ScriptResult([], exit_code, stdout, stderr)


def _approve_children(*actions: str) -> str:
    return json.dumps(
        {
            "action": "dry-run",
            "children": [
                {"number": 100 + index, "action": action}
                for index, action in enumerate(actions)
            ],
        }
    )


def test_verify_approvals_holds_when_no_open_child_needs_changes(monkeypatch) -> None:
    monkeypatch.setattr(
        github,
        "run_script",
        lambda argv, repo, timeout, **_kwargs: _script_result(
            _approve_children("already-approved", "preserved-closed")
        ),
    )

    assert github.verify_approvals(Path("/aidt"), Path("/repo"), 7) is None


def test_verify_approvals_reports_children_still_pending(monkeypatch) -> None:
    monkeypatch.setattr(
        github,
        "run_script",
        lambda argv, repo, timeout, **_kwargs: _script_result(
            _approve_children("already-approved", "would-approve")
        ),
    )

    error = github.verify_approvals(Path("/aidt"), Path("/repo"), 7)

    assert error is not None and "#101" in error


def test_verify_approvals_reports_a_read_failure(monkeypatch) -> None:
    monkeypatch.setattr(
        github,
        "run_script",
        lambda argv, repo, timeout, **_kwargs: _script_result("", exit_code=2, stderr="gh: not authenticated"),
    )

    error = github.verify_approvals(Path("/aidt"), Path("/repo"), 7)

    assert error is not None
    assert "exit 2" in error
    assert "not authenticated" in error


def test_verify_approvals_rejects_unparseable_output(monkeypatch) -> None:
    monkeypatch.setattr(
        github,
        "run_script",
        lambda argv, repo, timeout, **_kwargs: _script_result("not json"),
    )

    error = github.verify_approvals(Path("/aidt"), Path("/repo"), 7)

    assert error == "approve --dry-run returned unparseable output"


def test_verify_published_holds_when_the_parent_issue_exists(monkeypatch) -> None:
    monkeypatch.setattr(
        github,
        "run_script",
        lambda argv, repo, timeout, **_kwargs: _script_result(
            "[dry-run] parent: reuse #100\n"
        ),
    )

    assert github.verify_published(Path("/aidt"), Path("/repo"), 7, Path("/run/m.json")) is None


def test_verify_published_reports_a_parent_that_was_never_created(monkeypatch) -> None:
    """A publisher that exits 0 having published nothing must fail the stage.

    This is the E7.3 PR 110 failure: the agent could not find the manifest, stopped and
    reported the blocker in its final message, exited 0, and the review recorded
    ``followups_published`` with no parent issue.
    """
    monkeypatch.setattr(
        github,
        "run_script",
        lambda argv, repo, timeout, **_kwargs: _script_result("[dry-run] parent: create\n"),
    )

    error = github.verify_published(Path("/aidt"), Path("/repo"), 7, Path("/run/m.json"))

    assert error is not None
    assert "no review-follow-up parent issue" in error


def test_verify_published_reports_a_read_failure(monkeypatch) -> None:
    monkeypatch.setattr(
        github,
        "run_script",
        lambda argv, repo, timeout, **_kwargs: _script_result(
            "", exit_code=2, stderr="error: no such file: /run/m.json"
        ),
    )

    error = github.verify_published(Path("/aidt"), Path("/repo"), 7, Path("/run/m.json"))

    assert error is not None
    assert "exit 2" in error
    assert "no such file" in error


def test_verify_published_rejects_output_without_a_parent_verdict(monkeypatch) -> None:
    monkeypatch.setattr(
        github,
        "run_script",
        lambda argv, repo, timeout, **_kwargs: _script_result("Stopping.\n"),
    )

    assert (
        github.verify_published(Path("/aidt"), Path("/repo"), 7, Path("/run/m.json"))
        == "publish --dry-run did not report a parent issue"
    )


def test_verify_published_runs_a_read_only_command(monkeypatch) -> None:
    seen: dict = {}

    def _capture(argv, repo, timeout, **_kwargs):
        seen["argv"] = argv
        return _script_result("[dry-run] parent: reuse #100\n")

    monkeypatch.setattr(github, "run_script", _capture)

    manifest = Path("/run/artifacts/review-manifest.json")
    github.verify_published(Path("/aidt"), Path("/repo"), 7, manifest)

    assert "--dry-run" in seen["argv"]
    # The postcondition reads the same manifest the stage was told to publish.
    assert str(manifest) in seen["argv"]


def test_verify_approvals_runs_a_read_only_command(monkeypatch) -> None:
    seen: dict = {}

    def _capture(argv, repo, timeout, **_kwargs):
        seen["argv"] = argv
        return _script_result(_approve_children("already-approved"))

    monkeypatch.setattr(github, "run_script", _capture)

    github.verify_approvals(Path("/aidt"), Path("/repo"), 7)

    assert "approve" in seen["argv"]
    assert "--dry-run" in seen["argv"]
    assert "--pr" in seen["argv"]


# ---------------------------------------------------------------------------
# E6.1: the resolved github.markers/github.labels handoff
# ---------------------------------------------------------------------------
#
# One vector per behaviour: the payload shape and its values, the env reaching the
# subprocess through both callers that run a bundled script, the same callers leaving the
# variable *absent* when no config is threaded, and the read-only helpers never carrying it
# (they are ``gh`` calls, not bundled scripts).


def _resolved_defaults():
    from aidw.target_config import TargetConfig, resolve_config

    return resolve_config(TargetConfig(schema_version=1))


def _resolved_with_override():
    """Defaults merged under a declared marker + label, as a real repo config resolves."""
    from aidw.target_config import (
        GitHubConfig,
        LabelConfig,
        MarkersConfig,
        TargetConfig,
        resolve_config,
    )

    return resolve_config(
        TargetConfig(
            schema_version=1,
            github=GitHubConfig(
                markers=MarkersConfig(parent="<!-- declared: pr={pr_url} -->"),
                labels={
                    "must-fix": LabelConfig(
                        color="111111", description="Declared blocking"
                    )
                },
            ),
        )
    )


def test_serialize_github_config_emits_the_handoff_shape() -> None:
    payload = json.loads(github.serialize_github_config(_resolved_defaults()))

    assert set(payload) == {"markers", "labels"}
    assert payload["markers"] == {
        "parent": "<!-- mythical-forge-review-followups: pr={pr_url} -->",
        "child": (
            "<!-- mythical-forge-review-follow-up: pr={pr_url} "
            "finding={finding_id} -->"
        ),
        "summary": "<!-- mythical-forge-review-followups-summary: pr={pr_url} -->",
    }
    # Labels are enumerated from the resolved entries: the six seeded definitions, each
    # exactly a colour and a description.
    assert set(payload["labels"]) == {
        "review-follow-up",
        "must-fix",
        "should-fix",
        "could-fix",
        "decision-pending",
        "approve-fix",
    }
    assert payload["labels"]["must-fix"] == {
        "color": "B60205",
        "description": "Blocking review finding",
    }
    assert all(set(entry) == {"color", "description"} for entry in payload["labels"].values())


def test_serialize_github_config_carries_declared_overrides_with_the_defaults() -> None:
    payload = json.loads(github.serialize_github_config(_resolved_with_override()))

    assert payload["markers"]["parent"] == "<!-- declared: pr={pr_url} -->"
    # Undeclared siblings still come from the toolkit defaults.
    assert payload["markers"]["child"].startswith("<!-- mythical-forge-review-follow-up:")
    assert payload["labels"]["must-fix"] == {
        "color": "111111",
        "description": "Declared blocking",
    }
    assert payload["labels"]["approve-fix"]["color"] == "B8D64A"


def _capture_subprocess(monkeypatch) -> dict:
    seen: dict = {}
    stdout = _approve_children("already-approved")

    def _fake_run(argv, **kwargs):
        seen["argv"] = argv
        seen["env"] = kwargs.get("env")
        return subprocess.CompletedProcess(argv, 0, stdout, "")

    monkeypatch.setattr(github.subprocess, "run", _fake_run)
    return seen


def test_select_followups_carries_the_handoff_to_the_script(monkeypatch) -> None:
    seen = _capture_subprocess(monkeypatch)
    config = _resolved_with_override()

    github.select_followups(Path("/aidt"), Path("/repo"), 7, config=config)

    assert seen["env"] is not None
    assert seen["env"][REVIEW_FOLLOWUP_CONFIG_ENV_VAR] == github.serialize_github_config(
        config
    )


def test_verify_approvals_carries_the_handoff_to_the_script(monkeypatch) -> None:
    seen = _capture_subprocess(monkeypatch)
    config = _resolved_defaults()

    assert github.verify_approvals(Path("/aidt"), Path("/repo"), 7, config=config) is None
    assert seen["env"][REVIEW_FOLLOWUP_CONFIG_ENV_VAR] == github.serialize_github_config(
        config
    )


def test_script_callers_leave_the_variable_absent_without_a_config(monkeypatch) -> None:
    """``config=None`` is "unset", never an empty payload: the script must fall back."""
    seen = _capture_subprocess(monkeypatch)

    github.select_followups(Path("/aidt"), Path("/repo"), 7)

    # The child gets a copied environment with any inherited handoff removed, so the
    # scripts take their frozen constants fallback rather than a stale or partial handoff.
    assert seen["env"] is not None
    assert REVIEW_FOLLOWUP_CONFIG_ENV_VAR not in seen["env"]


def test_script_callers_remove_a_stale_inherited_handoff_without_a_config(monkeypatch) -> None:
    """``config=None`` must not accidentally reuse a caller's stale repo configuration."""
    monkeypatch.setenv(REVIEW_FOLLOWUP_CONFIG_ENV_VAR, '{"stale": true}')
    seen = _capture_subprocess(monkeypatch)

    github.select_followups(Path("/aidt"), Path("/repo"), 7)

    # ``None`` means the default/frozen path, not "inherit whatever handoff the parent
    # process happened to have". The subprocess environment must explicitly omit it.
    assert seen["env"] is not None
    assert REVIEW_FOLLOWUP_CONFIG_ENV_VAR not in seen["env"]


def test_read_only_gh_helpers_never_carry_the_handoff(monkeypatch) -> None:
    """``repo_slug``/``pr_view`` are ``gh`` reads, not bundled scripts: no env channel."""
    calls: list[tuple] = []

    def _capture(argv, repo, timeout=github.DEFAULT_TIMEOUT, **kwargs):
        calls.append((argv, kwargs))
        return 1, "", ""

    monkeypatch.setattr(github, "_run", _capture)

    github.repo_slug(Path("/repo"))
    github.pr_view(Path("/repo"), 7)

    assert len(calls) == 2
    assert all(kwargs == {} for _argv, kwargs in calls)


def test_argv_builders_carry_no_env_channel() -> None:
    """Req 6(b): the argv builders are argv-only; the env travels through the runner."""
    publish = github.build_publish_argv(Path("/s.py"), 7, Path("/m.json"))
    followup = github.build_followup_argv(Path("/s.py"), "select", 7)

    assert all(isinstance(part, str) for part in publish + followup)
    assert "--input" in publish
    assert followup[2] == "select"
