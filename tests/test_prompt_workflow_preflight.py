"""Prompt workflow: the control and run preflights and their refusal messages.

Base branch and origin fetch, incomplete prerequisites, compatibility and
read-path refusals, the author's blocked report, and the stage-config checks.
Split out of ``tests/test_prompt_workflow.py`` by area in 06-M1.2 (docs/specs/07-quality.md §15,
Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import shutil
import re
import subprocess
from pathlib import Path

import pytest

from aidw import __version__, git, state
from aidw.cli import app
from aidw import runner as runner_mod
from aidw.config import ERROR, Issue
from aidw.pi import PiResult, Usage
from aidw.workflows import ladder as ladder_workflow
from aidw.workflows import prompt as prompt_workflow

from prompt_workflow_harness import (
    RUN_LABEL,
    TASK_REVIEW_CHANGES,
    _blocked_author_stages,
    _break_origin,
    _explode_stage,
    _fake_stages,
    _origin_and_clone,
    _patch_prompt_repo,
    _roots,
    _run_git,
    _run_log,
    _runs_root,
    _task_worktree,
    runner,
)


def test_prompt_workflow_unknown_task(tmp_path: Path, monkeypatch) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    code = prompt_workflow.run(
        phase="99",
        epic="Z",
        task="Z9",
        **_roots(tmp_path),
        label=RUN_LABEL,
        dry_run=True,
    )
    assert code == 2


def test_prompt_workflow_requires_base_branch_for_real_run(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """R4: the control guard compares against ``repo.base_branch``, not literal main."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path, base_branch="trunk"),
        label=RUN_LABEL,
        dry_run=False,
    )
    assert code == 4
    assert "must run on the base branch `trunk`" in capsys.readouterr().err
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert not _task_worktree(tmp_path).exists()


def test_prompt_workflow_requires_clean_tree(tmp_path: Path, monkeypatch) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    monkeypatch.setattr(git, "current_branch", lambda repo: "main")
    monkeypatch.setattr(git, "is_clean", lambda repo: False)
    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        dry_run=False,
    )
    assert code == 4
    assert state.list_runs(_runs_root(tmp_path)) == []


# ---------------------------------------------------------------------------
# L1.1 — fetch and require the base branch to be current (docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §13)
# ---------------------------------------------------------------------------


def _advance_origin(tmp_path: Path, origin: Path, name: str) -> str:
    """Push a new commit to ``origin/main`` from a throwaway clone; return its sha."""
    pusher = tmp_path / f"pusher-{name}"
    _run_git(["clone", "-q", str(origin), str(pusher)], tmp_path)
    (pusher / f"{name}.txt").write_text(f"{name}\n", encoding="utf-8")
    _run_git(["add", f"{name}.txt"], pusher)
    _run_git(["commit", "-qm", f"advance {name}"], pusher)
    _run_git(["push", "-q", "origin", "main"], pusher)
    return git.rev_parse(pusher, "HEAD") or ""


def _local_commit(clone: Path, name: str) -> str:
    """Commit a local-only change on ``main`` in the clone; return its sha."""
    (clone / f"{name}.txt").write_text(f"{name}\n", encoding="utf-8")
    _run_git(["add", f"{name}.txt"], clone)
    _run_git(["commit", "-qm", f"local {name}"], clone)
    return git.rev_parse(clone, "HEAD") or ""


def _approve_first_review():
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    return seen, fake


def test_fetch_is_noninteractive_and_bounded(tmp_path: Path, monkeypatch) -> None:
    """The spawn reaches subprocess with ``GIT_TERMINAL_PROMPT=0`` and the timeout."""
    captured: dict = {}

    class _Result:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return _Result()

    monkeypatch.setattr(git.subprocess, "run", fake_run)
    ok, reason = git.fetch(tmp_path, timeout=7)

    assert ok is True and reason == ""
    assert captured["cmd"] == ["git", "fetch", "origin"]
    assert captured["kwargs"]["timeout"] == 7
    assert captured["kwargs"]["env"]["GIT_TERMINAL_PROMPT"] == "0"


def test_fetch_default_timeout_is_thirty_seconds(tmp_path: Path, monkeypatch) -> None:
    captured: dict = {}

    class _Result:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(cmd, **kwargs):
        captured["kwargs"] = kwargs
        return _Result()

    monkeypatch.setattr(git.subprocess, "run", fake_run)
    assert git.fetch(tmp_path) == (True, "")
    assert captured["kwargs"]["timeout"] == 30


def test_fetch_timeout_counts_as_failure(tmp_path: Path, monkeypatch) -> None:
    def fake_run(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout"))

    monkeypatch.setattr(git.subprocess, "run", fake_run)
    ok, reason = git.fetch(tmp_path, timeout=1)

    assert ok is False
    assert "timed out" in reason


def test_is_ancestor_is_tristate(tmp_path: Path) -> None:
    _run_git(["init", "-q", "-b", "main", str(tmp_path)], tmp_path)
    (tmp_path / "a.txt").write_text("a\n", encoding="utf-8")
    _run_git(["add", "a.txt"], tmp_path)
    _run_git(["commit", "-qm", "a"], tmp_path)
    parent = git.rev_parse(tmp_path, "HEAD")
    (tmp_path / "b.txt").write_text("b\n", encoding="utf-8")
    _run_git(["add", "b.txt"], tmp_path)
    _run_git(["commit", "-qm", "b"], tmp_path)
    child = git.rev_parse(tmp_path, "HEAD")

    assert git.is_ancestor(tmp_path, parent or "", child or "") is True
    assert git.is_ancestor(tmp_path, child or "", parent or "") is False
    assert git.is_ancestor(tmp_path, "0" * 40, child or "") is None


def test_preflight_equal_base_proceeds_silently(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _origin, clone = _origin_and_clone(tmp_path)
    _seen, fake = _approve_first_review()
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(clone), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    captured = capsys.readouterr()
    err = captured.err
    assert err == ""
    # 10-OB1.2 (docs/specs/run-observability.md §3.3, Z88(c)): the additive final status
    # line, bare because a converged run's outcome carries no reason.
    assert captured.out.splitlines()[-1] == "status: succeeded"
    assert sum(line.startswith("status: ") for line in captured.out.splitlines()) == 1


def test_preflight_behind_refuses_before_writing(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    origin, clone = _origin_and_clone(tmp_path)
    remote_sha = _advance_origin(tmp_path, origin, "upstream")
    local_sha = git.rev_parse(clone, "main") or ""
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(clone), label=RUN_LABEL
    )

    assert code == 4
    err = capsys.readouterr().err
    assert local_sha in err and remote_sha in err
    assert "behind" in err
    assert "git pull --ff-only" in err
    # A refusal leaves no run directory, no ``{phase}-{task}`` branch and no prompt file.
    assert state.list_runs(_runs_root(clone)) == []
    assert git.current_branch(clone) == "main"
    assert git.rev_parse(clone, "03-E4.1") is None
    assert not (clone / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md").exists()


def test_preflight_diverged_refuses_without_a_destructive_command(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    origin, clone = _origin_and_clone(tmp_path)
    remote_sha = _advance_origin(tmp_path, origin, "upstream")
    local_sha = _local_commit(clone, "local")
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(clone), label=RUN_LABEL
    )

    assert code == 4
    err = capsys.readouterr().err
    assert local_sha in err and remote_sha in err
    assert "diverged" in err
    assert "reset" not in err.lower()
    assert "force" not in err.lower()
    assert state.list_runs(_runs_root(clone)) == []


def test_preflight_ahead_warns_and_proceeds(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _origin, clone = _origin_and_clone(tmp_path)
    _local_commit(clone, "local")
    _seen, fake = _approve_first_review()
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(clone), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    assert "ahead" in capsys.readouterr().err


def test_preflight_without_origin_warns_and_proceeds(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _approve_first_review()
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    err = capsys.readouterr().err
    assert "cannot verify" in err


def test_preflight_stale_cache_still_refuses_when_fetch_fails(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A failed fetch does not decide the verdict: the cached ref still refuses."""
    origin, clone = _origin_and_clone(tmp_path)
    _advance_origin(tmp_path, origin, "upstream")
    _run_git(["fetch", "origin"], clone)  # cache origin/main ahead of the local branch
    _break_origin(clone)
    remote_sha = git.rev_parse(clone, "origin/main") or ""
    local_sha = git.rev_parse(clone, "main") or ""
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(clone), label=RUN_LABEL
    )

    assert code == 4
    err = capsys.readouterr().err
    assert "could not fetch" in err
    assert local_sha in err and remote_sha in err
    assert "git pull --ff-only" in err
    assert state.list_runs(_runs_root(clone)) == []


def test_a_stale_base_refuses_before_a_bad_agent_config(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """06-M1.4: prompt's ladder is two sites, so its refusal order is unchanged.

    The ``load_all``/declared-stage remainder runs *after* the base-branch/predecessor/
    spec-gap/fetch block. A stale base is exit 4 and must still win over a bad agent
    config's exit 2, leaving no run directory (the old single-site order).
    """
    origin, clone = _origin_and_clone(tmp_path)
    _advance_origin(tmp_path, origin, "upstream")
    monkeypatch.setattr(
        ladder_workflow,
        "load_all",
        lambda *_args, **_kwargs: (
            {},
            [Issue(ERROR, "task-author.yaml", "bad agent config")],
        ),
    )
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(clone), label=RUN_LABEL
    )

    assert code == 4
    err = capsys.readouterr().err
    assert "is behind" in err
    assert "bad agent config" not in err
    assert state.list_runs(_runs_root(clone)) == []


def test_preflight_fetch_warning_redacts_credentials(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _origin, clone = _origin_and_clone(tmp_path)
    _break_origin(clone)
    _seen, fake = _approve_first_review()
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(clone), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    err = capsys.readouterr().err
    assert "could not fetch" in err
    assert "token" not in err
    assert "user:token@" not in err
    assert "127.0.0.1" in err  # the host survives; only the userinfo is removed


def test_no_fetch_warns_and_skips_the_stale_check(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    origin, clone = _origin_and_clone(tmp_path)
    _advance_origin(tmp_path, origin, "upstream")
    _seen, fake = _approve_first_review()
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    monkeypatch.setattr(git, "fetch", lambda *args, **kwargs: (_ for _ in ()).throw(
        AssertionError("--no-fetch must not fetch")
    ))
    monkeypatch.setattr(git, "rev_parse", lambda *args, **kwargs: (_ for _ in ()).throw(
        AssertionError("--no-fetch must not compare revisions")
    ))

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(clone),
        label=RUN_LABEL,
        approve_all=True,
        no_fetch=True,
    )

    assert code == 0
    assert "--no-fetch" in capsys.readouterr().err


def test_dry_run_never_fetches_with_an_unreachable_origin(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _origin, clone = _origin_and_clone(tmp_path)
    _break_origin(clone)
    calls: list[tuple] = []
    comparisons: list[tuple] = []

    def spy_fetch(*args, **kwargs):
        calls.append(args)
        return True, ""

    def spy_rev_parse(*args, **kwargs):
        comparisons.append(args)
        return None

    monkeypatch.setattr(git, "fetch", spy_fetch)
    monkeypatch.setattr(git, "rev_parse", spy_rev_parse)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(clone), label=RUN_LABEL, dry_run=True
    )

    assert code == 0
    assert calls == []
    assert comparisons == []
    assert "[dry-run] a real run will fetch and verify the base branch" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# L1.2 — refuse to author when earlier tasks in the same phase file are unticked
#        (docs/specs/04-workflows.md §8.1, docs/specs/05-run-state.md §11)
# ---------------------------------------------------------------------------

#: Target ``E4.1`` has an earlier unticked ``E3.1`` in the same phase file.
ROADMAP_INCOMPLETE_PREDECESSOR = """# Phase 3: Test Phase

## Epic E3: Earlier Epic

- [ ] **E3.1. An earlier unticked task** per Design 09..
  - Done when: whatever the task requires.

## Epic E4: Defensive Combat

- [ ] **E4.1. Implement Total Defense** per Design 09..
  - Done when: applyTotalDefense returns the fixed effect.
"""

#: The same shape with the earlier task ticked: the ``[x]`` state must satisfy the gate.
ROADMAP_COMPLETE_PREDECESSORS = """# Phase 3: Test Phase

## Epic E3: Earlier Epic

- [x] **E3.1. An earlier ticked task** per Design 09..
  - Done when: whatever the task requires.

## Epic E4: Defensive Combat

- [ ] **E4.1. Implement Total Defense** per Design 09..
  - Done when: applyTotalDefense returns the fixed effect.
"""

#: An earlier line inside a later-sorting epic (E9) must still block E4.1: line order is
#: the authority, never epic-id order.
ROADMAP_EARLIER_LINE_LATER_EPIC = """# Phase 3: Test Phase

## Epic E9: Later Epic

- [ ] **E9.1. A later-sorting epic on an earlier line** per Design 09..
  - Done when: whatever the task requires.

## Epic E4: Defensive Combat

- [ ] **E4.1. Implement Total Defense** per Design 09..
  - Done when: applyTotalDefense returns the fixed effect.
"""

#: A later, unticked sibling (E4.2) must not block an earlier target (E4.1).
ROADMAP_LATER_UNTICKED_SIBLING = """# Phase 3: Test Phase

## Epic E4: Defensive Combat

- [ ] **E4.1. Implement Total Defense** per Design 09..
  - Done when: applyTotalDefense returns the fixed effect.

- [ ] **E4.2. Implement Parry** per Design 09..
  - Done when: applyParry returns the fixed effect.
"""

#: An unticked task in a different phase file must not block phase 03's runs.
OTHER_PHASE_FIXTURE = """# Phase 4: Another Phase

## Epic E4: Defensive Combat

- [ ] **E4.1. An unticked task in another phase file** per Design 09..
  - Done when: it stays out of scope.
"""

#: Multiple predecessors prove that the refusal is an ordered list, not a count or sample.
ROADMAP_MULTIPLE_INCOMPLETE_PREDECESSORS = """# Phase 3: Test Phase

## Epic E3: Earlier Epic

- [ ] **E3.1. First incomplete predecessor** per Design 09..
  - Done when: whatever the task requires.

- [ ] **E3.2. Second incomplete predecessor** per Design 09..
  - Done when: whatever the task requires.

## Epic E4: Defensive Combat

- [ ] **E4.1. Implement Total Defense** per Design 09..
  - Done when: applyTotalDefense returns the fixed effect.
"""


def test_l12_incomplete_predecessor_refuses_without_writing(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """An unticked earlier task refuses with 4 and names file, target and predecessor."""
    _patch_prompt_repo(tmp_path, monkeypatch, roadmap=ROADMAP_INCOMPLETE_PREDECESSOR)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL
    )

    assert code == 4
    err = capsys.readouterr().err
    assert "03 - Test Phase.md" in err
    assert "E4.1" in err
    assert "E3.1 — An earlier unticked task" in err
    assert "Tick each predecessor once its work is merged" in err
    assert "or re-run with `--allow-incomplete-prereqs`" in err
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert git.current_branch(tmp_path) == "main"
    assert not (tmp_path / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md").exists()


def test_l12_refusal_names_all_predecessors_in_roadmap_order(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _patch_prompt_repo(
        tmp_path, monkeypatch, roadmap=ROADMAP_MULTIPLE_INCOMPLETE_PREDECESSORS
    )
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL
    )

    assert code == 4
    err = capsys.readouterr().err
    first = err.index("E3.1 — First incomplete predecessor")
    second = err.index("E3.2 — Second incomplete predecessor")
    assert first < second
    assert "incomplete predecessor(s)" not in err
    assert state.list_runs(_runs_root(tmp_path)) == []


def test_l12_all_predecessors_ticked_proceeds(
    tmp_path: Path, monkeypatch
) -> None:
    """The gate reads ``[x]`` state, not the mere presence of earlier tasks."""
    _patch_prompt_repo(tmp_path, monkeypatch, roadmap=ROADMAP_COMPLETE_PREDECESSORS)
    seen, fake = _approve_first_review()
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    assert seen[0][0] == "task-prompt"
    assert state.list_runs(_runs_root(tmp_path))


def test_l12_later_unticked_sibling_does_not_block(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch, roadmap=ROADMAP_LATER_UNTICKED_SIBLING)
    seen, fake = _approve_first_review()
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    assert "E4.2" not in capsys.readouterr().err


def test_l12_line_order_beats_epic_order(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """An earlier line in a later-sorting epic still blocks."""
    _patch_prompt_repo(tmp_path, monkeypatch, roadmap=ROADMAP_EARLIER_LINE_LATER_EPIC)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL
    )

    assert code == 4
    assert "E9.1 — A later-sorting epic on an earlier line" in capsys.readouterr().err


def test_l12_other_phase_file_does_not_block(
    tmp_path: Path, monkeypatch
) -> None:
    """Unticked entries in another phase file are out of scope (the ``file`` filter)."""
    _patch_prompt_repo(
        tmp_path,
        monkeypatch,
        extra_files={"04 - Another Phase.md": OTHER_PHASE_FIXTURE},
    )
    seen, fake = _approve_first_review()
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0


def test_l12_allow_incomplete_prereqs_warns_and_proceeds(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _patch_prompt_repo(
        tmp_path, monkeypatch, roadmap=ROADMAP_MULTIPLE_INCOMPLETE_PREDECESSORS
    )
    seen, fake = _approve_first_review()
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
    err = capsys.readouterr().err
    assert "E3.1 — First incomplete predecessor" in err
    assert "E3.2 — Second incomplete predecessor" in err
    assert "--allow-incomplete-prereqs" in err


def test_l12_dry_run_reports_incomplete_predecessors(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Dry-run reports and never refuses; it writes nothing."""
    _patch_prompt_repo(tmp_path, monkeypatch, roadmap=ROADMAP_INCOMPLETE_PREDECESSOR)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, dry_run=True
    )

    assert code == 0
    out = capsys.readouterr().out
    assert "[dry-run] incomplete predecessors for `E4.1`" in out
    assert "E3.1 — An earlier unticked task" in out
    assert (tmp_path / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md").exists() is False


def test_l12_dry_run_states_when_there_are_none(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch, roadmap=ROADMAP_COMPLETE_PREDECESSORS)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, dry_run=True
    )

    assert code == 0
    assert (
        "[dry-run] no incomplete predecessors in `03 - Test Phase.md`."
        in capsys.readouterr().out
    )


def test_l12_refusal_precedes_the_origin_fetch(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The purely local ordering refusal must not spend a network fetch first."""
    _origin, clone = _origin_and_clone(tmp_path, roadmap=ROADMAP_INCOMPLETE_PREDECESSOR)
    _break_origin(clone)
    fetch_calls: list[tuple] = []

    def spy_fetch(*args, **kwargs):
        fetch_calls.append(args)
        return False, "boom"

    monkeypatch.setattr(git, "fetch", spy_fetch)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(clone), label=RUN_LABEL
    )

    assert code == 4
    assert fetch_calls == []
    assert "E3.1 — An earlier unticked task" in capsys.readouterr().err


def test_l12_cli_flag_is_forwarded_to_prompt_workflow(
    tmp_path: Path, monkeypatch
) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch, roadmap=ROADMAP_INCOMPLETE_PREDECESSOR)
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
            "--allow-incomplete-prereqs",
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured["allow_incomplete_prereqs"] is True


def test_l12_wrong_branch_refusal_precedes_the_prerequisite_check(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """On the wrong branch and out of order, the branch refusal is reported first."""
    _patch_prompt_repo(tmp_path, monkeypatch, roadmap=ROADMAP_INCOMPLETE_PREDECESSOR)
    monkeypatch.setattr(git, "current_branch", lambda repo: "feature-branch")

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL
    )

    assert code == 4
    err = capsys.readouterr().err
    assert "must run on the base branch `main`" in err
    assert "earlier tasks in the same file are incomplete" not in err


# ---------------------------------------------------------------------------
# L1.3 — the author's blocked channel (docs/specs/04-workflows.md §8.1, docs/specs/05-run-state.md §10, docs/specs/06-configuration.md §13; EXTRACTION.md §3.8)
# ---------------------------------------------------------------------------


def test_l13_blocked_report_ends_the_run_without_authoring(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _blocked_author_stages("blocked: cited Design 09 §5.2 is absent\n")
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL
    )

    assert code == 3
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    assert seen == ["task-prompt"]  # no review stage, no fix loop
    # The author stage exited 0 with a valid report, so its own record stays succeeded;
    # it is the run that is blocked.
    author = latest.stage("task-prompt")
    assert author is not None and author.status == state.SUCCEEDED

    assert "Design 09 §5.2 is absent" in _run_log(tmp_path, latest.run_id)
    captured = capsys.readouterr()
    err = captured.err
    assert "Design 09 §5.2 is absent" in err
    # docs/specs/run-observability.md §3.3 (Z88(c)): the author reported the block itself,
    # so §3.2 classifies it `author-blocked` (the run is blocked, the stage succeeded).
    assert captured.out.splitlines()[-1] == "status: blocked (author-blocked)"
    assert sum(line.startswith("status: ") for line in captured.out.splitlines()) == 1

    worktree = _task_worktree(tmp_path)
    # The worktree Python created is reported unconditionally and kept; nothing was
    # committed or written under the author's directory.
    assert "blocked run left the task worktree" in err
    assert str(worktree) in err and "branch `03-E4.1`" in err
    assert git.status_short(worktree, paths=["docs/implementation-results/03-E4.1"]) == ""
    assert not (worktree / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md").exists()
    assert worktree.is_dir()
    assert git.current_branch(tmp_path) == "main"


def test_l13_blocked_detection_precedes_path_resolution(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A leftover file must not be resolved as the prompt when the report is blocked."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _blocked_author_stages(
        "blocked: prerequisite branch is missing\n", write_prompt=True
    )
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL
    )

    assert code == 3
    assert seen == ["task-prompt"]
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    # The file the author left in the worktree is not committed and not removed.
    worktree = _task_worktree(tmp_path)
    leftover = worktree / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md"
    assert leftover.exists()
    assert git.status_short(worktree, paths=["docs/implementation-results/03-E4.1"]).startswith("??")


def test_l13_leftover_prompt_is_reported_not_removed(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _blocked_author_stages("blocked: no reason\n", write_prompt=True)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL
    )

    assert code == 3
    err = capsys.readouterr().err
    worktree = _task_worktree(tmp_path)
    assert "docs/implementation-results/03-E4.1/03-E4.1-prompt.md" in err
    assert "neither committed nor removed" in err
    assert (worktree / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md").exists()


def test_l13_blocked_run_reports_created_worktree_unconditionally(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The Python-created worktree is named on every blocked run and never deleted (L1.3)."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _blocked_author_stages("blocked: prerequisite missing\n")
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL
    )

    assert code == 3
    worktree = _task_worktree(tmp_path)
    err = capsys.readouterr().err
    assert f"task worktree `{worktree}`" in err
    assert "branch `03-E4.1`" in err
    assert "does not delete it" in err
    assert worktree.is_dir()
    assert git.rev_parse(tmp_path, "03-E4.1") is not None


@pytest.mark.parametrize(
    ("output", "reason"),
    [
        ("blocked: missing spec section\n", "missing spec section"),
        ("\n  blocked: leading blank line\n", "leading blank line"),
        ("BLOCKED: upper case marker\n", "upper case marker"),
        ("blocked: first line\nsecond line\n", "second line"),
    ],
)
def test_l13_marker_parsing_reaches_the_log(
    tmp_path: Path, monkeypatch, capsys, output: str, reason: str
) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _blocked_author_stages(output)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL
    )

    assert code == 3
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    log = _run_log(tmp_path, latest.run_id)
    assert reason in log
    assert reason in capsys.readouterr().err


def test_l13_empty_reason_is_still_blocked(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _blocked_author_stages("blocked:\n")
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL
    )

    assert code == 3
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.BLOCKED
    assert "no reason" in capsys.readouterr().err


def test_l13_empty_author_output_keeps_the_not_found_failure(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """No output is not a blocked report: it stays today's exit-1 failure."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _blocked_author_stages("")
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL
    )

    assert code == 1
    latest = state.list_runs(_runs_root(tmp_path))[-1]
    assert latest.status == state.FAILED
    assert latest.resume == {"next_stage": "task-prompt"}
    assert "generated task prompt not found" in capsys.readouterr().err
# --------------------------------------------------------------------------- #
# E3.3 — version and compatibility refusal (D10, EXTRACTION.md §3.11)
# --------------------------------------------------------------------------- #
#
# The refusal belongs at the E3.2 config-refusal site: stderr + exit 2, before
# `load_tasks`/`derive_branch_name`, any run record, branch or worktree, and regardless of
# `--dry-run`. `EXIT_REFUSED` (4) would split the two config refusals into different
# codes; requirement 5 keeps `config show` display-only (pinned in `tests/test_cli.py`).

#: A `requires_toolkit` floor no release can satisfy: one major above the running toolkit.
#: It used to be the literal `">=1.0.0"`, which silently became **satisfiable** when the
#: project version reached 1.0.0 — the version bump turned this refusal case into a
#: no-op and reddened `main` (2026-11-08). Derived from `__version__` so the case stays
#: unsatisfiable across bumps instead of needing a second edit.
_UNSATISFIABLE_TOOLKIT = f">={int(__version__.split('.', 1)[0]) + 1}.0.0"


@pytest.mark.parametrize(
    ("config_text", "expected_tokens"),
    [
        # 07-C2.2 raised the supported version to 2, so 3 is the refused-newer value.
        pytest.param(
            "schema_version: 3\n",
            ("schema_version", "3", "2"),
            id="newer-schema-version",
        ),
        pytest.param(
            f'schema_version: 1\nrequires_toolkit: "{_UNSATISFIABLE_TOOLKIT}"\n',
            ("requires_toolkit", _UNSATISFIABLE_TOOLKIT, __version__),
            id="unsatisfied-requires-toolkit",
        ),
        pytest.param(
            'schema_version: 1\nrequires_toolkit: "banana"\n',
            ("requires_toolkit", "banana"),
            id="invalid-requires-toolkit",
        ),
    ],
)
@pytest.mark.parametrize("dry_run", [False, True])
def test_e33_incompatible_config_refuses_before_any_state(
    tmp_path: Path,
    monkeypatch,
    capsys,
    config_text: str,
    expected_tokens: tuple[str, ...],
    dry_run: bool,
) -> None:
    """Both refusals exit 2 with the issues on stderr, before tasks/branch/run state.

    The toolkit version in the message is ``aidw.__version__`` (passed in, not
    hardcoded), and the refusal must hold for a real run *and* a plan: a `--dry-run` that
    silently planned an incompatible config would hide the incompatibility until the
    first real run.
    """
    _patch_prompt_repo(tmp_path, monkeypatch, config_text=config_text)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    def _must_not_run(*_args, **_kwargs):
        raise AssertionError(
            "an incompatible config must refuse before load_tasks/derive_branch_name"
        )

    monkeypatch.setattr(prompt_workflow, "load_tasks", _must_not_run)
    monkeypatch.setattr(prompt_workflow, "derive_branch_name", _must_not_run)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        max_revisions=1,
        dry_run=dry_run,
    )

    assert code == 2
    err = capsys.readouterr().err
    assert "error: config.yaml:" in err
    for token in expected_tokens:
        assert token in err
    # Nothing was created: no stage ran, no run record, no branch and no worktree.
    assert seen == []
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert not _runs_root(tmp_path).exists()
    assert git.worktree_for_branch(tmp_path, "03-E4.1") is None
    assert not _task_worktree(tmp_path).exists()


@pytest.mark.parametrize(
    ("glob", "expected"),
    [
        pytest.param("", "must be a non-empty glob pattern", id="empty"),
        pytest.param("/etc/*.md", "must be a relative glob pattern", id="absolute"),
    ],
)
@pytest.mark.parametrize("dry_run", [False, True])
def test_degenerate_roadmap_glob_refuses_before_load_tasks(
    tmp_path: Path,
    monkeypatch,
    capsys,
    glob: str,
    expected: str,
    dry_run: bool,
) -> None:
    """A degenerate ``paths.roadmap_glob`` refuses (stderr + exit 2) before ``load_tasks``.

    Review follow-up for PR #97, finding F1: pre-fix the value reached
    ``tasks_dir.glob`` unguarded, so the run escaped the single-refusal-site design
    (E3.3's config refusal) with a traceback instead of the documented stderr + 2.
    """
    _patch_prompt_repo(
        tmp_path,
        monkeypatch,
        config_text=(
            "schema_version: 1\npaths:\n"
            f"  roadmap_glob: \"{glob}\"\n"
        ),
    )
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    def _must_not_run(*_args, **_kwargs):
        raise AssertionError(
            "a degenerate roadmap_glob must refuse before load_tasks/derive_branch_name"
        )

    monkeypatch.setattr(prompt_workflow, "load_tasks", _must_not_run)
    monkeypatch.setattr(prompt_workflow, "derive_branch_name", _must_not_run)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        max_revisions=1,
        dry_run=dry_run,
    )

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    err = captured.err
    assert "error: config.yaml:" in err
    assert "paths.roadmap_glob" in err
    assert expected in err
    # Nothing was created: no stage ran, no run record, no branch and no worktree.
    assert seen == []
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert not _runs_root(tmp_path).exists()
    assert git.worktree_for_branch(tmp_path, "03-E4.1") is None
    assert not _task_worktree(tmp_path).exists()


def test_e33_both_refusals_are_reported(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A config that is both newer and pins an unsatisfied version reports both issues."""
    _patch_prompt_repo(
        tmp_path,
        monkeypatch,
        config_text=(
            f'schema_version: 3\nrequires_toolkit: "{_UNSATISFIABLE_TOOLKIT}"\n'
        ),
    )
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        max_revisions=1,
    )

    assert code == 2
    err = capsys.readouterr().err
    assert err.count("error: config.yaml:") == 2
    assert "schema_version" in err
    assert "requires_toolkit" in err
    assert seen == []
    assert state.list_runs(_runs_root(tmp_path)) == []


def test_e33_satisfied_pin_still_proceeds(tmp_path: Path, monkeypatch) -> None:
    """The happy path: a compatible pin must not refuse (or the refusal is unconditional)."""
    _patch_prompt_repo(
        tmp_path,
        monkeypatch,
        config_text=f'schema_version: 1\nrequires_toolkit: ">={__version__}"\n',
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

    assert code == 3  # the fake review requests changes; compatibility did not refuse
    assert [name for name, _, _ in seen] == ["task-prompt", "task-review-1"]
    assert state.list_runs(_runs_root(tmp_path)) != []


# --------------------------------------------------------------------------- #
# E3.7 path preflight: EXTRACTION.md §3.4 "Configured read-paths must exist"
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("dry_run", [False, True])
def test_e37_missing_configured_read_path_refuses_before_any_state(
    tmp_path: Path, monkeypatch, capsys, dry_run: bool
) -> None:
    """A config naming a nonexistent read-path refuses (exit 2) before load_tasks.

    Same site and contract as the two config refusals above: stderr via
    :func:`format_issues`, exit 2, no run record, no branch and no worktree — and for a
    plan as well as a real run, so ``--dry-run`` cannot hide a missing directory.
    """
    _patch_prompt_repo(
        tmp_path,
        monkeypatch,
        config_text=(
            "schema_version: 1\npaths:\n  implementation_results_dir: docs/no-results\n"
        ),
    )
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    def _must_not_run(*_args, **_kwargs):
        raise AssertionError(
            "a missing read-path must refuse before load_tasks/derive_branch_name"
        )

    monkeypatch.setattr(prompt_workflow, "load_tasks", _must_not_run)
    monkeypatch.setattr(prompt_workflow, "derive_branch_name", _must_not_run)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        dry_run=dry_run,
    )

    assert code == 2
    err = capsys.readouterr().err
    assert "error: config.yaml:" in err
    # §3.4: the message names the field *and* the path, so the operator knows what to
    # create or override.
    assert "`paths.implementation_results_dir`" in err
    assert str(tmp_path / "docs" / "no-results") in err
    assert "source: config" in err
    assert seen == []
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert not _runs_root(tmp_path).exists()
    assert git.worktree_for_branch(tmp_path, "03-E4.1") is None
    assert not _task_worktree(tmp_path).exists()


def test_e37_missing_default_read_path_refuses_in_a_configless_repo(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """D17/R7: the defaults are validated too, and before the dirty-tree preflight.

    The fixture commits ``docs/implementation-results/TEMPLATE.md`` (so the default
    read-paths exist); removing the whole directory leaves the tree dirty *and* the paths
    missing. The path refusal is exit 2 and the dirty-tree refusal is exit 4, so the exit
    code also pins the ordering.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    shutil.rmtree(tmp_path / "docs" / "implementation-results")
    assert not (tmp_path / "aidw" / "config.yaml").exists()
    assert git.is_clean(tmp_path) is False
    # No model may be reached: the refusal precedes every stage (and the branch setup).
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL
    )

    assert code == 2
    err = capsys.readouterr().err
    assert "`paths.implementation_results_dir`" in err
    assert str(tmp_path / "docs" / "implementation-results") in err
    assert "source: default" in err


def test_e37_complete_repo_passes_the_path_preflight(
    tmp_path: Path, monkeypatch
) -> None:
    """The positive control: the fixture's four read-paths are enough to proceed."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL,
        approve_all=True,
    )

    assert code == 0
    assert [name for name, _, _ in seen][0] == "task-prompt"
# ---------------------------------------------------------------------------
# L6.1 — pin the E1.6 shape: an unticked predecessor plus a stale base (docs/specs/07-quality.md §15)
# ---------------------------------------------------------------------------


def _e16_stale_base_with_unticked_predecessor(
    tmp_path: Path,
) -> tuple[Path, Path, str]:
    """The E1.6 shape: a base provably behind ``origin`` *and* an unticked predecessor.

    E1.6 was authored on a stale local ``main`` while its predecessor was still unticked
    (phase 02 evidence, docs/specs/04-workflows.md §8.1). Each condition alone already refuses (L1.1, L1.2);
    this named fixture puts both live at once so the refusal *precedence* is pinned: the
    purely local ordering refusal must win before the network fetch is spent. Returns the
    bare ``origin``, the clone, and the sha ``origin/main`` was advanced to.
    """
    origin, clone = _origin_and_clone(
        tmp_path, roadmap=ROADMAP_INCOMPLETE_PREDECESSOR
    )
    remote_sha = _advance_origin(tmp_path, origin, "upstream")
    return origin, clone, remote_sha


def test_l61_e16_fixture_ordering_refusal_precedes_the_fetch(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The combined E1.6 fixture refuses on ordering, before any fetch, and runs nothing.

    ``ROADMAP_INCOMPLETE_PREDECESSOR`` has a single predecessor, so the multi-entry
    roadmap order stays pinned by ``test_l12_refusal_names_all_predecessors_in_roadmap_order``;
    here the point is that the *local* refusal fires while ``origin/main`` is ahead.
    """
    _origin, clone, remote_sha = _e16_stale_base_with_unticked_predecessor(tmp_path)
    local_sha = git.rev_parse(clone, "main") or ""
    # Both refusal conditions are genuinely live: the remote moved past the local base,
    # and the clone's ``origin/main`` is still stale — no fetch has happened yet.
    assert remote_sha and remote_sha != local_sha
    assert git.rev_parse(clone, "origin/main") == local_sha

    fetch_calls: list[tuple] = []

    def spy_fetch(*args, **kwargs):
        fetch_calls.append(args)
        return False, "boom"

    monkeypatch.setattr(git, "fetch", spy_fetch)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(clone), label=RUN_LABEL
    )

    assert code == 4
    # The ordering refusal short-circuits the network: no fetch, no comparison, no stage.
    assert fetch_calls == []
    err = capsys.readouterr().err
    assert "earlier tasks in the same file are incomplete" in err
    assert "E3.1 — An earlier unticked task" in err
    assert "Tick each predecessor once its work is merged" in err
    assert "re-run with `--allow-incomplete-prereqs`" in err
    # It is the ordering refusal, not the behind-origin one that a fetch would find.
    assert "is behind" not in err
    assert "git pull --ff-only" not in err
    # A refusal before ``create_run`` leaves no run directory, branch or prompt behind.
    assert state.list_runs(_runs_root(clone)) == []
    assert git.current_branch(clone) == "main"
    assert git.rev_parse(clone, "03-E4.1") is None
    assert not (clone / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md").exists()
# --------------------------------------------------------------------------- #
# core vs repo-optional preflight (E4.5a, D12/D13, EXTRACTION.md §3.5)
# --------------------------------------------------------------------------- #


def test_a_disabled_core_stage_is_refused_before_any_side_effect(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """D12/D13: P1 (the author) is core for the prompt workflow."""
    _patch_prompt_repo(
        tmp_path,
        monkeypatch,
        config_text=(
            "schema_version: 1\n"
            "workflows:\n"
            "  prompt:\n"
            "    stages:\n"
            "      - id: P1\n"
            "        enabled: false\n"
        ),
    )

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        dry_run=True,
    )

    assert code == 2
    err = capsys.readouterr().err
    assert "workflows.prompt.stages" in err
    assert "P1" in err
    assert "core stage cannot be disabled" in err
    # Before any run record or worktree, `--dry-run` included.
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert not _task_worktree(tmp_path).exists()


# --------------------------------------------------------------------------- #
# repo-added stages in a name-keyed workflow (E4.5b req 2/req 5)
# --------------------------------------------------------------------------- #

#: The declared `prompt:` of a repo-added prompt stage, relative to the target root.
REPO_ADDED_PROMPT = "aidw/prompts/repo-added.md"

#: `P1` (the one static stage, since 07-C8.3 removed `P0`) plus a repo-added one, which
#: `prompt`'s name-keyed consumer never runs: E4.5b's non-goal, warned about rather than
#: silently dropped. A prompt-stage declaration must name the core `P1`.
_CONFIG_WITH_REPO_ADDED = (
    "schema_version: 1\n"
    "workflows:\n"
    "  prompt:\n"
    "    stages:\n"
    "      - id: P1\n"
    "      - id: repo-added-review\n"
    "        agent: task-reviewer\n"
    "        prompt: aidw/prompts/repo-added.md\n"
)


def _write_repo_added_prompt(root: Path, text: str = "# repo-added stage\n") -> None:
    path = root / REPO_ADDED_PROMPT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _run_prompt_dry(tmp_path: Path) -> int:
    return prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        dry_run=True,
    )


def test_a_repo_added_stage_is_accepted_warned_about_and_never_run(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 2/req 5: accepted, warned about by id, and never executed (non-goal)."""
    _patch_prompt_repo(tmp_path, monkeypatch, config_text=_CONFIG_WITH_REPO_ADDED)
    _write_repo_added_prompt(tmp_path)

    code = _run_prompt_dry(tmp_path)

    assert code == 0
    captured = capsys.readouterr()
    assert "workflow `prompt` stage `repo-added-review`" in captured.err
    assert "repo-added" in captured.err
    # The name-keyed consumer plans the registry's stages only: the entry never executes.
    # W1.2: a dry run records no run, so the printed plan is the evidence — the author and
    # the first review are planned, and the repo-added id appears only in the warning.
    assert "stage:  task-prompt" in captured.out
    assert "stage:  task-review-1" in captured.out
    assert "repo-added-review" not in captured.out
    assert not _runs_root(tmp_path).exists()


def test_a_repo_added_stage_with_a_missing_prompt_is_refused(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 5: exit 2 via ``format_issues``, before any run record or worktree."""
    _patch_prompt_repo(tmp_path, monkeypatch, config_text=_CONFIG_WITH_REPO_ADDED)

    code = _run_prompt_dry(tmp_path)

    assert code == 2
    err = capsys.readouterr().err
    assert "error: workflows.prompt.stages: " in err
    assert "`repo-added-review`" in err
    assert "prompt does not resolve" in err
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert not _task_worktree(tmp_path).exists()


def test_a_repo_added_stage_with_an_unknown_agent_is_refused(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Req 4/req 5: an unknown declared ``agent`` refuses here, not in ``run_stage``."""
    _patch_prompt_repo(
        tmp_path,
        monkeypatch,
        config_text=_CONFIG_WITH_REPO_ADDED.replace("agent: task-reviewer", "agent: nobody"),
    )
    _write_repo_added_prompt(tmp_path)

    code = _run_prompt_dry(tmp_path)

    assert code == 2
    err = capsys.readouterr().err
    assert "`repo-added-review`" in err
    assert "unknown agent `nobody`" in err
    assert state.list_runs(_runs_root(tmp_path)) == []


def test_a_real_run_starts_at_task_prompt_with_a_pi_valid_session_id(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Since 07-C8.3 the first stage of a real run is `task-prompt`, and its id is minted.

    07-C8.2 ran `P0` before `create_run`, building its stage from ``state.planned_run``, whose
    id is the dry-run placeholder ``<planned>`` — which Pi refuses for ``--session-id``
    (alphanumerics plus ``-``, ``_`` and ``.``, alphanumeric at both ends), so every real
    ``aidw prompt`` run on that tree exited 1 in its first stage. With the stage gone nothing
    can put the placeholder on a real argv: the run's first stage is the author, under the
    id ``run_stage`` mints, and no invocation is attempted before ``create_run``.
    """

    _origin, clone = _origin_and_clone(tmp_path)
    captured: dict[str, list[str]] = {}

    def fake_execute(argv, prompt, **_kwargs):
        captured["argv"] = list(argv)
        return PiResult(
            exit_code=1,
            session_id=None,
            final_message="",
            usage=Usage(),
            duration_seconds=0.0,
            event_count=0,
            tool_calls=0,
            tool_errors=0,
            stop_reason=None,
            stderr="stop after argv capture",
            timed_out=False,
            attempts=1,
            jsonl_path="",
            out_path=None,
        )

    monkeypatch.setattr(runner_mod, "execute", fake_execute)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(clone),
        label=RUN_LABEL,
        approve_all=True,
    )

    assert code == 1
    failed = capsys.readouterr()
    assert "task-prompt stage failed" in failed.err
    # docs/specs/run-observability.md §3.3 (Z88(c)): a failed stage on the author's exit 1,
    # so §3.2's `stage-error` rank applies to the terminal state.
    assert failed.out.splitlines()[-1] == "status: failed (stage-error)"
    assert sum(line.startswith("status: ") for line in failed.out.splitlines()) == 1
    argv = captured["argv"]
    session = argv[argv.index("--session-id") + 1]
    # `session_id` is `aidw-<run id>-<agent>-<stage>`: this is the author, first.
    assert re.fullmatch(
        r"aidw-\d{8}T\d{6}Z-[A-Za-z0-9._-]+-prompt-task-author-task-prompt", session
    )
    assert "<planned>" not in session
    # The record proves the first (and only) stage was the author, with no preflight stage.
    latest = state.list_runs(_runs_root(clone))[-1]
    assert latest.stage("task-prompt") is not None
    assert latest.stage("preflight") is None