"""04-X4.1: the task prompt lives in the task's own implementation-results directory.

``aidw prompt`` used to own a directory of its own (``docs/task-prompts``, configured by
``paths.task_prompts_dir``). Since 04-X4.1 (``docs/specs/08-decisions.md`` §17 Z83) the
prompt is the fifth artefact in ``<paths.implementation_results_dir>/<branch>/``, beside
``preflight-report.md``, ``build-results.md``, ``summary.md`` and
``integration-test-guide.md``, keyed on the branch ``repo.branch_pattern`` derives. The
location is **derived, never configured**, so this module pins the three things that can
silently break:

* the derivation itself (one helper, following a reconfigured results directory),
* the directory AIDT creates before the author stage — a repo with ``require_preflight:
  false`` has no preflight run, so nothing else creates it, and an agent that had to
  ``mkdir`` its own output could invent a second location, and
* the removal of the key: a config that still declares ``paths.task_prompts_dir`` is
  refused as an unknown key, never silently ignored (the loader is fail-closed).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from aidw import target_config
from aidw.target_config import RepoConfig, TargetConfig, resolve_config
from aidw.workflows import prompt as prompt_workflow

from prompt_workflow_harness import (
    RUN_LABEL,
    TASK_REVIEW_CHANGES,
    _fake_stages,
    _patch_prompt_repo,
    _roots,
    _task_worktree,
)


def _config(*, results: str | None = None, branch_pattern: str | None = None):
    """The toolkit-default resolved config, with either leaf overridden when asked."""
    declared = TargetConfig(schema_version=1)
    if results is not None:
        declared = dataclasses.replace(
            declared, paths=target_config.PathsConfig(implementation_results_dir=results)
        )
    if branch_pattern is not None:
        declared = dataclasses.replace(
            declared, repo=RepoConfig(branch_pattern=branch_pattern)
        )
    return resolve_config(declared)


# --------------------------------------------------------------------------- #
# The derivation: one pure rule, config-derived, branch-keyed
# --------------------------------------------------------------------------- #


def test_the_prompt_path_is_the_results_directory_plus_the_branch() -> None:
    """Z83: ``<implementation_results_dir>/<branch>/<branch>-prompt.md`` — and nothing else."""
    assert (
        prompt_workflow.canonical_prompt_rel(_config(), "03-E4.1")
        == "docs/implementation-results/03-E4.1/03-E4.1-prompt.md"
    )
    # The filename grammar ``implement.parse_task_id`` parses is unchanged: only the
    # directory moved.
    assert prompt_workflow.canonical_prompt_rel(_config(), "03-E4.1").endswith(
        "03-E4.1-prompt.md"
    )


def test_the_prompt_path_follows_a_reconfigured_results_directory() -> None:
    """A relocated ``implementation_results_dir`` relocates the prompt: no literal survives."""
    rel = prompt_workflow.canonical_prompt_rel(_config(results="build/out"), "03-E4.1")

    assert rel == "build/out/03-E4.1/03-E4.1-prompt.md"
    assert "docs/implementation-results" not in rel


def test_the_prompt_sits_beside_the_preflight_report_and_shares_its_key() -> None:
    """The directory is the one ``citations.preflight_report_rel`` already writes into.

    Both artefacts key on the branch (``entry.key`` is ``<phase>-<task>`` at the default
    pattern), which is what makes the prompt a sibling of the report rather than a second
    per-task directory.
    """
    from aidw.workflows.citations import preflight_report_rel

    config = _config()
    prompt_dir = prompt_workflow.prompt_dir_rel(
        prompt_workflow.canonical_prompt_rel(config, "03-E4.1")
    )

    assert prompt_dir == "docs/implementation-results/03-E4.1"
    assert prompt_dir in preflight_report_rel(config, _entry())


def _entry():
    """A roadmap entry whose ``key`` is the branch the prompt is keyed on."""
    from aidw.roadmap import RoadmapTask

    return RoadmapTask(
        phase="03",
        epic="E4",
        task="E4.1",
        title="Implement Total Defense",
        done=False,
        file="03 - Test Phase.md",
        line=3,
    )


def test_prompt_dir_rel_is_the_directory_part_of_the_one_derivation() -> None:
    """No second rule: the directory comes from the prompt path, never from the config."""
    assert (
        prompt_workflow.prompt_dir_rel(
            "docs/implementation-results/03-E4.1/03-E4.1-prompt.md"
        )
        == "docs/implementation-results/03-E4.1"
    )
    assert prompt_workflow.prompt_dir_rel("p.md") == ""


# --------------------------------------------------------------------------- #
# The directory: AIDT creates it before the author stage
# --------------------------------------------------------------------------- #


def _dir_probe(states: list[bool]):
    """A fake ``run_stage`` that records whether the prompt's directory existed."""
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)

    def probe(spec, **kwargs):
        if spec.name == "task-prompt" and not kwargs.get("dry_run"):
            repo = kwargs["repo_root"]
            states.append(
                (repo / "docs" / "implementation-results" / "03-E4.1").is_dir()
            )
        return fake(spec, **kwargs)

    return seen, probe


def test_the_workflow_creates_the_task_results_directory_before_the_author(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Z83: nothing else creates it, so ``_phase_prompt_dir`` must — before any stage."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    states: list[bool] = []
    seen, probe = _dir_probe(states)
    monkeypatch.setattr(prompt_workflow, "run_stage", probe)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL,
        approve_all=True,
    )

    assert code == 0
    # The directory existed when the author ran, and the prompt landed in it.
    assert states == [True]
    worktree = _task_worktree(tmp_path)
    assert (
        worktree / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md"
    ).is_file()


def test_a_dry_run_creates_no_results_directory(tmp_path: Path, monkeypatch, capsys):
    """Z14/W1.2: a plan writes nothing — the created directory is reported, not made."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL,
        dry_run=True,
    )

    out = capsys.readouterr().out
    assert code == 0
    assert (
        "[dry-run] a real run creates the task's results directory "
        "`docs/implementation-results/03-E4.1`." in out
    )
    assert not _task_worktree(tmp_path).exists()


def test_a_results_directory_that_cannot_be_created_refuses_before_any_stage(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """An ``OSError`` is exit 4 naming the path — never an agent improvising a location."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode)

    real_mkdir = Path.mkdir

    def failing_mkdir(self, *args, **kwargs):
        if self.name == "03-E4.1" and self.parent.name == "implementation-results":
            raise OSError("read-only volume")
        return real_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", failing_mkdir)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL
    )

    err = capsys.readouterr().err
    assert code == prompt_workflow.EXIT_REFUSED
    assert "cannot create the task's results directory" in err
    assert "docs/implementation-results/03-E4.1" in err
    assert "cannot create" in err and "read-only volume" in err


def _explode(*_args, **_kwargs):
    raise AssertionError("no stage may run when the results directory cannot be created")


# --------------------------------------------------------------------------- #
# The key removal: fail-closed, not silently ignored
# --------------------------------------------------------------------------- #


def test_the_config_key_is_gone() -> None:
    """Z83: no ``paths.task_prompts_dir`` leaf, default, field or read-path survives."""
    assert "task_prompts_dir" not in target_config.PATH_FIELDS
    assert "task_prompts_dir" not in target_config.READ_PATHS
    assert not hasattr(target_config.TOOLKIT_DEFAULTS.paths, "task_prompts_dir")
    # ``implementation_results_dir`` is what the derived path reads instead, and it is the
    # one the deeper prompt (``task-prompt.md``) must name.
    assert "implementation_results_dir" in target_config.READ_PATHS


def test_a_config_still_declaring_the_key_is_refused(tmp_path: Path) -> None:
    """Removal is fail-closed: an unknown key is an ERROR, never a silent no-op."""
    (tmp_path / "aidw").mkdir()
    (tmp_path / "aidw" / "config.yaml").write_text(
        "schema_version: 1\npaths:\n  task_prompts_dir: docs/task-prompts\n",
        encoding="utf-8",
    )

    declared = target_config.load_target_config(tmp_path / "aidw" / "config.yaml")

    messages = [issue.message for issue in declared.issues]
    assert any("unknown key `paths.task_prompts_dir`" in message for message in messages)
    assert all(issue.level == "error" for issue in declared.issues)


@pytest.mark.parametrize("value", ["docs/task-prompts", "plan/briefs"])
def test_the_refusal_names_the_offending_key_whatever_the_value(tmp_path: Path, value: str) -> None:
    """The value is irrelevant: the key itself is not part of the contract any more."""
    (tmp_path / "aidw").mkdir()
    (tmp_path / "aidw" / "config.yaml").write_text(
        f"schema_version: 1\npaths:\n  task_prompts_dir: {value}\n", encoding="utf-8"
    )

    declared = target_config.load_target_config(tmp_path / "aidw" / "config.yaml")

    assert [issue.message for issue in declared.issues] == [
        "unknown key `paths.task_prompts_dir`"
    ]
