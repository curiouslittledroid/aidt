"""Prompt workflow: resumability — ``--resume``, ``--from``, ``--from-prompt``,
blocked-run continuation, its dry-run plans, and the CLI/grammar properties.

Split out of ``tests/test_prompt_workflow.py`` by area in 06-M1.2 (docs/specs/07-quality.md §15,
Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import hashlib
import random
from pathlib import Path

import pytest

from aidw import git, state
from aidw import stage_registry
from aidw.cli import app
from aidw.workflows import prompt as prompt_workflow

from prompt_workflow_harness import (
    TASK_REVIEW_CHANGES,
    TASK_REVIEW_UNPARSEABLE,
    _blocked_author_stages,
    _blocked_run,
    _explode_after_preflight_stages,
    _explode_create,
    _explode_stage,
    _fake_stages,
    _only_run,
    _patch_prompt_repo,
    _roots,
    _run_prompt,
    _runs_root,
    _task_worktree,
    runner,
)


# --------------------------------------------------------------------------- #
# Resumability (H1.2, docs/specs/04-workflows.md §8.1, docs/specs/05-run-state.md §§9.3, 9.4, docs/specs/06-configuration.md §14)
# --------------------------------------------------------------------------- #

#: Run label for a *seeded* record. ``new_run_id`` stamps whole seconds, so seeding a run
#: and then minting a fresh one with the same label in the same test would collide on the
#: run directory; a distinct label keeps the two run ids distinct.
SEED_LABEL = "pytest-seed"


def _state_text(tmp_path: Path, run_id: str) -> str:
    directory = state.run_dir(_runs_root(tmp_path), run_id)
    return (directory / "state.json").read_text(encoding="utf-8")


def _fail_stages(fake, names: set[str]):
    """Wrap a fake ``run_stage`` so the named stages come back ``failed``.

    The fake already wrote the stage's ``.out.txt`` and recorded it, so a resumed run has
    exactly what a real failed stage leaves behind: a record with a status that is not
    ``succeeded`` and recorded text the rebuild can re-parse.
    """

    def wrapped(spec, **kwargs):
        record = fake(spec, **kwargs)
        if spec.name in names:
            record.status = state.FAILED
            record.error = "injected failure"
        return record

    return wrapped


def _explode_locate(*args: object, **kwargs: object) -> object:
    raise AssertionError("a resumed/declined run must not reach the worktree locate")


def _explode_lock(*args: object, **kwargs: object) -> object:
    raise AssertionError("this refusal must precede the worktree lock")


#: A run that fails at a *review* stage after round 1's fixes: the shape the roadmap's
#: "a run that failed at `task-review-2`" describes.
FAIL_AT_REVIEW_2 = {"task-review-2"}


def test_resume_continues_at_the_failed_review_with_one_run_id(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.2 req 1/4: resume at `task-review-2`, never re-author, never mint a second run.

    Also the resume-over-a-dirty-tree case: a failed run leaves uncommitted prompt edits in
    its own worktree, and a resume proceeds in exactly that tree (req 2's exemption).
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(
        prompt_workflow, "run_stage", _fail_stages(fake1, FAIL_AT_REVIEW_2)
    )

    assert _run_prompt(tmp_path) == 1

    failed = _only_run(tmp_path)
    run_id = failed.run_id
    assert failed.status == state.FAILED
    assert failed.resume == {"next_stage": "task-review-2"}
    recorded = [stage.name for stage in failed.stages]
    assert recorded[:2] == ["task-prompt", "task-review-1"]
    worktree = _task_worktree(tmp_path)
    assert not git.is_clean(worktree)  # the failed run's own partial edits

    seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path, resume=True, approve_all=True)

    assert code == 0
    names = [name for name, _variables, _extra in seen2]
    assert names[0] == "task-review-2"
    assert "task-prompt" not in names
    assert "task-review-1" not in names
    assert not any(name.startswith("task-review-fixes-1") for name in names)

    resumed = _only_run(tmp_path)  # one run directory: no `create_run` fired
    assert resumed.run_id == run_id
    assert resumed.status == state.SUCCEEDED
    # H1.2 req 3: a successful run clears the resume key.
    assert resumed.resume == {"next_stage": None}
    assert [stage.name for stage in resumed.stages].count("task-review-2") == 1
    review = resumed.stage("task-review-2")
    assert review is not None and review.status == state.SUCCEEDED
    # The skipped round is reported rather than silently dropped.
    assert "task-review-1 [skipped]" in capsys.readouterr().out


def test_resume_does_not_reask_an_already_approved_gate(
    tmp_path: Path, monkeypatch
) -> None:
    """Design §9.4: a recorded approval survives a failed stage and is not re-asked."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(
        prompt_workflow, "run_stage", _fail_stages(fake1, FAIL_AT_REVIEW_2)
    )
    assert _run_prompt(tmp_path, require_approval=True) == 1

    failed = _only_run(tmp_path)
    failed.record_gate(
        state.GateRecord(
            name=prompt_workflow.GATE,
            decision="approved",
            mechanism="human",
            at=state.utcnow_iso(),
        )
    )
    state.save(state.run_dir(_runs_root(tmp_path), failed.run_id), failed)

    _seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)

    def fail_if_reasked(*args, **kwargs):
        raise AssertionError("an already-approved gate must not be re-asked")

    monkeypatch.setattr(prompt_workflow, "decide", fail_if_reasked)
    assert (
        _run_prompt(
            tmp_path,
            resume=True,
            approve_all=True,
            require_approval=True,
        )
        == 0
    )

    resumed = _only_run(tmp_path)
    assert any(
        gate.name == prompt_workflow.GATE
        and gate.decision == "approved"
        and gate.mechanism == "human"
        for gate in resumed.gates
    )


def test_resume_rebuilds_the_prior_rounds_fix_batch_from_its_review_text(
    tmp_path: Path, monkeypatch
) -> None:
    """H1.2 req 4: the batch is re-parsed from the recorded review, never inferred from names.

    ``TASK_REVIEW_CHANGES`` has two blocking findings plus one could-fix finding, so round
    1 planned ``task-review-fixes-1-1``/``-1-2``/``-1-3``. Failing at ``-1-2`` leaves ``-1-1``
    succeeded; the resume must replan the same remaining stages with the same partitions,
    which only a real ``FixBatch`` rebuilt from the review text can produce.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(
        prompt_workflow, "run_stage", _fail_stages(fake1, {"task-review-fixes-1-2"})
    )

    assert _run_prompt(tmp_path) == 1

    failed = _only_run(tmp_path)
    assert failed.resume == {"next_stage": "task-review-fixes-1-2"}
    assert [
        stage.name for stage in failed.stages if stage.name.startswith("task-review-fixes")
    ] == ["task-review-fixes-1-1", "task-review-fixes-1-2"]

    seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)

    assert _run_prompt(tmp_path, resume=True, approve_all=True) == 0

    assert [name for name, _variables, _extra in seen2] == [
        "task-review-fixes-1-2",
        "task-review-fixes-1-3",
        "task-review-reconcile-1",
        "task-review-2",
    ]
    extras = {name: extra for name, _variables, extra in seen2}
    # The rebuilt partition is the recorded review's: the second blocking finding, then the
    # combined could-fix block the stage names alone cannot distinguish.
    assert "The prompt is silent on matrix coverage" in extras["task-review-fixes-1-2"]
    assert "The annotations contradict the import strategy" not in extras[
        "task-review-fixes-1-2"
    ]
    assert "Non-blocking (could-fix) review finding" in extras["task-review-fixes-1-3"]
    assert _only_run(tmp_path).run_id == failed.run_id


def test_resume_rebuilds_the_unparseable_fallback_batch(
    tmp_path: Path, monkeypatch
) -> None:
    """H1.2 req 4: a review that never parsed is replanned as its single fallback stage."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_UNPARSEABLE, approve_review=2)
    monkeypatch.setattr(
        prompt_workflow, "run_stage", _fail_stages(fake1, {"task-review-fixes-1"})
    )

    assert _run_prompt(tmp_path) == 1
    assert _only_run(tmp_path).resume == {"next_stage": "task-review-fixes-1"}

    seen2, fake2 = _fake_stages(TASK_REVIEW_UNPARSEABLE, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)

    assert _run_prompt(tmp_path, resume=True, approve_all=True) == 0

    names = [name for name, _variables, _extra in seen2]
    assert names[0] == "task-review-fixes-1"
    assert not any(name.startswith("task-review-fixes-1-") for name in names)
    extras = {name: extra for name, _variables, extra in seen2}
    # The fallback carries the whole recorded review verbatim.
    assert "## Review findings to address" in extras["task-review-fixes-1"]
    assert "Something is wrong" in extras["task-review-fixes-1"]


def test_resume_acquires_the_same_worktree_keyed_lock(
    tmp_path: Path, monkeypatch
) -> None:
    """H1.2 req 7: the resume takes the lock keyed on the reused worktree's path."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(
        prompt_workflow, "run_stage", _fail_stages(fake1, FAIL_AT_REVIEW_2)
    )
    assert _run_prompt(tmp_path) == 1

    keys: list[Path] = []
    real_acquire = prompt_workflow.lock.acquire

    def recording_acquire(state_root, worktree):
        keys.append(worktree)
        return real_acquire(state_root, worktree)

    monkeypatch.setattr(prompt_workflow.lock, "acquire", recording_acquire)
    _seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)

    assert _run_prompt(tmp_path, resume=True, approve_all=True) == 0
    assert keys == [_task_worktree(tmp_path)]


# --------------------------------------------------------------------------- #
# Fresh re-run worktree rules (H1.2 req 2)
# --------------------------------------------------------------------------- #


def test_a_fresh_rerun_refuses_a_dirty_reused_worktree(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.2 req 2: a fresh re-run neither reuses nor discards a dirty task worktree."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(
        prompt_workflow, "run_stage", _fail_stages(fake1, FAIL_AT_REVIEW_2)
    )
    assert _run_prompt(tmp_path) == 1
    worktree = _task_worktree(tmp_path)
    dirty = git.status_short(worktree)
    assert dirty != ""

    monkeypatch.setattr(
        prompt_workflow, "run_stage", _explode_after_preflight_stages()
    )
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path)

    assert code == 4
    err = capsys.readouterr().err
    remove_command, branch_command = prompt_workflow.worktree_clear_commands(
        _roots(tmp_path)["workspace"], "03-E4.1", "main"
    )
    assert remove_command in err
    assert branch_command in err
    assert "aidw worktree remove 03-E4.1 --force" in err
    assert "branch -D 03-E4.1" in err
    # No second run, and nothing was discarded (docs/specs/06-configuration.md §13).
    assert len(state.list_runs(_runs_root(tmp_path))) == 1
    assert worktree.is_dir()
    assert git.status_short(worktree) == dirty


def test_a_fresh_rerun_refuses_a_leftover_branch(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.2 req 2: worktree removed but the branch alive — exit 4 with both clear commands."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(
        prompt_workflow, "run_stage", _fail_stages(fake1, FAIL_AT_REVIEW_2)
    )
    assert _run_prompt(tmp_path) == 1
    worktree = _task_worktree(tmp_path)
    assert git.remove_worktree(tmp_path, worktree, force=True)
    assert git.worktree_for_branch(tmp_path, "03-E4.1") is None

    monkeypatch.setattr(
        prompt_workflow, "run_stage", _explode_after_preflight_stages()
    )
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path)

    assert code == 4
    err = capsys.readouterr().err
    assert "branch-setup refused" in err
    assert "aidw worktree remove 03-E4.1 --force" in err
    assert "branch -D 03-E4.1" in err
    assert len(state.list_runs(_runs_root(tmp_path))) == 1


def test_resume_refuses_when_its_worktree_is_missing(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.2 req 2: a resume never recreates the failed run's missing worktree."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(
        prompt_workflow, "run_stage", _fail_stages(fake, FAIL_AT_REVIEW_2)
    )
    assert _run_prompt(tmp_path) == 1
    failed = _only_run(tmp_path)
    before = _state_text(tmp_path, failed.run_id)
    worktree = _task_worktree(tmp_path)
    assert git.remove_worktree(tmp_path, worktree, force=True)
    assert git.worktree_for_branch(tmp_path, "03-E4.1") is None

    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path, resume=True, approve_all=True)

    assert code == 4
    err = capsys.readouterr().err
    assert failed.run_id in err
    assert "has no worktree" in err
    assert _state_text(tmp_path, failed.run_id) == before
    assert len(state.list_runs(_runs_root(tmp_path))) == 1


# --------------------------------------------------------------------------- #
# The stale `running` record (H1.2 req 1)
# --------------------------------------------------------------------------- #


def test_a_stale_running_record_refuses_a_fresh_run_but_resume_takes_it_over(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A crashed run releases its lock and keeps a `running` record: one run id, ever."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    worktree = git.add_worktree(tmp_path, "03-E4.1")
    assert worktree is not None
    runs_dir = _runs_root(tmp_path)
    crashed = state.create_run(
        runs_dir, worktree, "prompt", label=SEED_LABEL, branch="03-E4.1"
    )
    directory = state.run_dir(runs_dir, crashed.run_id)
    crashed.record_stage(
        state.StageRecord(
            name="task-prompt",
            agent="task-author",
            model="test-model",
            status=state.FAILED,
            error="the process died between stages",
        )
    )
    state.save(directory, crashed)
    assert state.list_runs(runs_dir)[-1].status == state.RUNNING

    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path)

    assert code == 4
    err = capsys.readouterr().err
    assert "still marked running" in err
    assert crashed.run_id in err
    assert len(state.list_runs(runs_dir)) == 1

    code = _run_prompt(tmp_path, resume=True, approve_all=True)

    assert code == 0
    # The in-flight stage's record is not `succeeded`, so it re-runs — no `next_stage` was
    # ever stamped, which is exactly what a crash leaves behind.
    assert [name for name, _variables, _extra in seen][0] == "task-prompt"
    resumed = _only_run(tmp_path)
    assert resumed.run_id == crashed.run_id
    assert resumed.status == state.SUCCEEDED


def test_a_declined_resume_leaves_no_side_effect(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.2 req 1: answering no exits 4 before the locate, the lock and any write."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(
        prompt_workflow, "run_stage", _fail_stages(fake1, FAIL_AT_REVIEW_2)
    )
    assert _run_prompt(tmp_path) == 1
    failed = _only_run(tmp_path)
    before = _state_text(tmp_path, failed.run_id)

    monkeypatch.setattr(prompt_workflow, "_confirm_resume", lambda assume_yes: False)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)
    monkeypatch.setattr(git, "worktree_for_branch", _explode_locate)
    monkeypatch.setattr(prompt_workflow.lock, "acquire", _explode_lock)

    code = _run_prompt(tmp_path, resume=True)

    assert code == 4
    out = capsys.readouterr()
    assert "resume declined." in out.err
    # The completed-stages print happens before the question, then nothing else does.
    assert "completed stages:" in out.out
    # X3.2 req 5: the adoption line names the run **and** the rule that selected it, so an
    # operator can tell a `prompt` adoption from an `implement`/`exec` run for the branch.
    assert state.resume_line(failed.run_id, "prompt", "03-E4.1") in out.out
    assert "the most recent `prompt` run for branch `03-E4.1`" in out.out
    assert _state_text(tmp_path, failed.run_id) == before
    assert len(state.list_runs(_runs_root(tmp_path))) == 1


def test_resume_without_a_matching_run_is_a_usage_error(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _patch_prompt_repo(tmp_path, monkeypatch)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = _run_prompt(tmp_path, resume=True)

    assert code == 2
    assert "no prompt run to resume for `03-E4.1`" in capsys.readouterr().err
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert len(git.worktrees(tmp_path)) == 1


# --------------------------------------------------------------------------- #
# `--from` (H1.2 req 5)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "name",
    [
        "bogus",
        "task-prompt-fixes-1",
        "task-review-5",  # out of budget under the default 3
        "task-review-0",
        "task-review-fixes-3-1",  # round 3 has no fix batch at budget 3
        "task-review-reconcile-3",
        "task-review-fixes-1-0",  # a finding index starts at 1
        "task-review-fixes-1-2-extra",
    ],
)
def test_an_unknown_or_out_of_budget_from_stage_is_a_usage_error(
    tmp_path: Path, monkeypatch, capsys, name: str
) -> None:
    """H1.2 req 5: the grammar is the loop's, bounded by the resolved ``max_revisions``."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path, from_stage=name, dry_run=True)

    assert code == 2
    err = capsys.readouterr().err
    assert f"unknown stage `{name}`" in err
    assert "max_revisions=3" in err
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert len(git.worktrees(tmp_path)) == 1


@pytest.mark.parametrize(
    ("name", "max_revisions", "valid"),
    [
        ("task-prompt", 1, True),
        ("task-review-1", 1, True),
        ("task-review-3", 3, True),
        ("task-review-4", 3, False),
        ("task-review-fixes-1", 3, True),
        ("task-review-fixes-1-42", 3, True),  # a finding index is not budgeted
        ("task-review-fixes-2-1", 3, True),
        ("task-review-fixes-3-1", 3, False),  # the terminal round has no fix batch
        ("task-review-reconcile-2", 3, True),
        ("task-review-reconcile-3", 3, False),
        ("task-review-1", 0, False),  # a zero budget accepts nothing
        ("task-review-fixes-1", 1, False),
        ("task-prompt", 0, True),
        ("impliment-task", 3, False),
    ],
)
def test_is_from_stage_is_the_loops_bounded_grammar(
    name: str, max_revisions: int, valid: bool
) -> None:
    """H1.2 req 5's predicate, pinned directly (pure, no run state, no I/O)."""
    assert prompt_workflow.is_from_stage(name, max_revisions) is valid


def test_from_with_resume_re_runs_a_succeeded_stage_in_the_same_run(
    tmp_path: Path, monkeypatch
) -> None:
    """H1.2 req 5: `--from` overrides `next_stage` and re-runs even succeeded records."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(
        prompt_workflow, "run_stage", _fail_stages(fake1, {"task-review-fixes-1-2"})
    )
    assert _run_prompt(tmp_path) == 1
    failed = _only_run(tmp_path)
    assert failed.resume == {"next_stage": "task-review-fixes-1-2"}

    seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)

    code = _run_prompt(
        tmp_path, resume=True, from_stage="task-review-1", approve_all=True
    )

    assert code == 0
    names = [name for name, _variables, _extra in seen2]
    assert names[0] == "task-review-1"
    assert "task-prompt" not in names
    # Recorded `succeeded` and still forced by the explicit override.
    assert "task-review-fixes-1-1" in names
    assert _only_run(tmp_path).run_id == failed.run_id


def test_from_without_resume_starts_a_fresh_run(tmp_path: Path, monkeypatch) -> None:
    """H1.2 req 5: `--from` alone is a fresh run — new run id, fresh-re-run worktree rules."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    worktree = git.add_worktree(tmp_path, "03-E4.1")
    assert worktree is not None
    runs_dir = _runs_root(tmp_path)
    seeded = state.create_run(
        runs_dir, worktree, "prompt", label=SEED_LABEL, branch="03-E4.1"
    )
    seeded.status = state.FAILED
    state.save(state.run_dir(runs_dir, seeded.run_id), seeded)

    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = _run_prompt(tmp_path, from_stage="task-review-1", approve_all=True)

    assert code == 0
    run_ids = {run.run_id for run in state.list_runs(runs_dir)}
    assert len(run_ids) == 2
    assert seeded.run_id in run_ids
    # The named review stage is absent from a fresh plan, so the author is planned afresh.
    assert [name for name, _variables, _extra in seen][0] == "task-prompt"


# --------------------------------------------------------------------------- #
# Blocked runs: the scoped exit-3 refusal (H1.2 req 6, H1.3 req 1)
# --------------------------------------------------------------------------- #


def _refuse_every_side_effect(monkeypatch) -> None:
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)
    monkeypatch.setattr(git, "worktree_for_branch", _explode_locate)
    monkeypatch.setattr(prompt_workflow.lock, "acquire", _explode_lock)


def test_blocked_resume_names_the_authors_recorded_block(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The author's `blocked:` line is the block's own recorded reason."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _blocked_author_stages("blocked: cited Design 09 §5.2 is absent\n")
    blocked = _blocked_run(tmp_path, monkeypatch, fake)
    before = _state_text(tmp_path, blocked.run_id)

    _refuse_every_side_effect(monkeypatch)

    code = _run_prompt(tmp_path, resume=True)

    assert code == 3
    err = capsys.readouterr().err
    assert blocked.run_id in err
    assert "cited Design 09 §5.2 is absent" in err
    assert _state_text(tmp_path, blocked.run_id) == before


def test_blocked_resume_names_a_gate_denial_mechanism(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """`review-loop` marks the loop's own shapes; any other mechanism is a gate decision."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    assert (
        _run_prompt(
            tmp_path,
            require_approval=True,
            deny_gates=[prompt_workflow.GATE],
        )
        == 3
    )
    blocked = _only_run(tmp_path)
    assert blocked.status == state.BLOCKED and blocked.resume == {}
    before = _state_text(tmp_path, blocked.run_id)

    _refuse_every_side_effect(monkeypatch)

    code = _run_prompt(tmp_path, resume=True)

    assert code == 3
    err = capsys.readouterr().err
    assert blocked.run_id in err
    assert "denied by a human decision" in err
    assert "--deny-gates" in err
    assert _state_text(tmp_path, blocked.run_id) == before


# --------------------------------------------------------------------------- #
# `--dry-run` composition (H1.2 req 8)
# --------------------------------------------------------------------------- #

#: The planned stage lines every dry run prints (the author via ``print_stage``, the first
#: review via the explicit planned line).
_PLANNED_AUTHOR = "stage:  task-prompt [succeeded]"
_PLANNED_REVIEW = "stage:  task-review-1 [succeeded] (planned)"


def test_a_plain_dry_run_plans_the_author_and_first_review(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The unchanged baseline the composed dry run below is compared against."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    assert _run_prompt(tmp_path, dry_run=True) == 0

    out = capsys.readouterr().out
    assert _PLANNED_AUTHOR in out and _PLANNED_REVIEW in out
    assert "branch-setup (planned)" in out


def test_dry_run_with_resume_plans_the_fresh_baseline_without_minting_a_run(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.2 req 8: a dry run is always the fresh plan — no takeover, no locate, no confirm."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(
        prompt_workflow, "run_stage", _fail_stages(fake1, FAIL_AT_REVIEW_2)
    )
    assert _run_prompt(tmp_path) == 1
    failed = _only_run(tmp_path)

    monkeypatch.setattr(git, "worktree_for_branch", _explode_locate)
    monkeypatch.setattr(prompt_workflow, "_confirm_resume", _explode_lock)
    _seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)

    code = _run_prompt(tmp_path, dry_run=True, resume=True, label="pytest-fresh")

    assert code == 0
    out = capsys.readouterr().out
    assert _PLANNED_AUTHOR in out and _PLANNED_REVIEW in out
    assert "branch-setup (planned)" in out
    assert "completed stages:" not in out
    assert f"resume: {failed.run_id}" not in out
    run_ids = {run.run_id for run in state.list_runs(_runs_root(tmp_path))}
    assert run_ids == {failed.run_id}


def test_dry_run_with_resume_over_a_review_loop_block_plans_fresh(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.2 req 8 + H1.3 req 7: a forward-path block is no dry-run refusal, no takeover.

    A terminal-`Request changes` run is a continuation candidate now, so the dry run plans
    the fresh baseline exactly as over a failed run — it never takes the blocked run over,
    never prints its completed stages, copies nothing and leaves its record untouched. The
    takeover-gated half of the route (the locate) is unreachable, so it is an assertion here
    rather than a refused call.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake)
    before = _state_text(tmp_path, blocked.run_id)

    monkeypatch.setattr(git, "worktree_for_branch", _explode_locate)
    monkeypatch.setattr(prompt_workflow, "_confirm_resume", _explode_lock)
    _seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)

    code = _run_prompt(tmp_path, dry_run=True, resume=True, label="pytest-fresh")

    assert code == 0
    out = capsys.readouterr().out
    assert _PLANNED_AUTHOR in out and _PLANNED_REVIEW in out
    assert "completed stages:" not in out
    assert f"resume: {blocked.run_id}" not in out
    run_ids = {run.run_id for run in state.list_runs(_runs_root(tmp_path))}
    assert run_ids == {blocked.run_id}
    blocked_after = next(
        run
        for run in state.list_runs(_runs_root(tmp_path))
        if run.run_id == blocked.run_id
    )
    assert blocked_after.status == state.BLOCKED
    assert _state_text(tmp_path, blocked.run_id) == before


def test_dry_run_with_resume_over_an_author_blocked_run_still_refuses(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.3 req 7: the scoped-out refusal is not dry-run-gated and mints nothing."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _blocked_author_stages("blocked: cited Design 09 §5.2 is absent\n")
    blocked = _blocked_run(tmp_path, monkeypatch, fake)
    before = _state_text(tmp_path, blocked.run_id)

    _refuse_every_side_effect(monkeypatch)

    code = _run_prompt(tmp_path, dry_run=True, resume=True)

    assert code == 3
    err = capsys.readouterr().err
    assert blocked.run_id in err
    assert "blocked, not failed" in err
    assert "cited Design 09 §5.2 is absent" in err
    assert len(state.list_runs(_runs_root(tmp_path))) == 1
    assert _state_text(tmp_path, blocked.run_id) == before


def test_dry_run_with_resume_over_a_human_gate_denial_still_refuses(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.3 req 1/7: the review already approved, so a fix cycle is no forward path."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    assert (
        _run_prompt(
            tmp_path,
            require_approval=True,
            deny_gates=[prompt_workflow.GATE],
        )
        == 3
    )
    blocked = _only_run(tmp_path)
    before = _state_text(tmp_path, blocked.run_id)

    _refuse_every_side_effect(monkeypatch)

    code = _run_prompt(tmp_path, dry_run=True, resume=True)

    assert code == 3
    err = capsys.readouterr().err
    assert blocked.run_id in err and "denied by a human decision" in err
    assert _state_text(tmp_path, blocked.run_id) == before


def test_dry_run_over_a_running_record_still_plans_fresh(
    tmp_path: Path, monkeypatch
) -> None:
    """H1.2 req 8: the still-running guard is not dry-run-gated for a *fresh* run."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    runs_dir = _runs_root(tmp_path)
    running = state.create_run(
        runs_dir, tmp_path, "prompt", label=SEED_LABEL, branch="03-E4.1"
    )
    assert running.status == state.RUNNING
    _seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    assert _run_prompt(tmp_path, dry_run=True) == 4
    code = _run_prompt(tmp_path, dry_run=True, resume=True)

    assert code == 0
    run_ids = {run.run_id for run in state.list_runs(runs_dir)}
    assert run_ids == {running.run_id}


def test_dry_run_validates_from_without_minting_a_run(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.2 req 8: `--from` is still validated under `--dry-run`, before any run record."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path, dry_run=True, from_stage="bogus")

    assert code == 2
    assert "unknown stage `bogus`" in capsys.readouterr().err
    assert state.list_runs(_runs_root(tmp_path)) == []


def test_dry_run_from_prompt_plans_fresh_and_copies_nothing(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.3 req 7: `--dry-run --from-prompt` plans the fresh baseline, copying nothing.

    The copy and the locate are takeover-gated, so a dry run neither writes the supplied
    content onto the canonical path nor records its provenance on the blocked run.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake)
    prompt = _blocked_prompt_path(tmp_path)
    before_bytes = prompt.read_bytes()
    supplied = _supplied_prompt(tmp_path)

    monkeypatch.setattr(git, "worktree_for_branch", _explode_locate)
    monkeypatch.setattr(prompt_workflow, "_confirm_resume", _explode_lock)
    _seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)

    code = _run_prompt(
        tmp_path, dry_run=True, from_prompt=supplied, label="pytest-fresh"
    )

    assert code == 0
    out = capsys.readouterr().out
    assert _PLANNED_AUTHOR in out and _PLANNED_REVIEW in out
    assert "completed stages:" not in out
    assert prompt.read_bytes() == before_bytes
    run_ids = {run.run_id for run in state.list_runs(_runs_root(tmp_path))}
    assert run_ids == {blocked.run_id}
    blocked_after = next(
        run
        for run in state.list_runs(_runs_root(tmp_path))
        if run.run_id == blocked.run_id
    )
    assert "from_prompt" not in blocked_after.task


def test_dry_run_from_prompt_with_a_missing_file_is_a_usage_error(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.3 req 7: the missing-file check is not suppressed, and precedes any run record."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _refuse_every_side_effect(monkeypatch)

    code = _run_prompt(
        tmp_path, dry_run=True, from_prompt=tmp_path / "no-such-prompt.md"
    )

    assert code == 2
    assert "no such file" in capsys.readouterr().err
    assert state.list_runs(_runs_root(tmp_path)) == []


# --------------------------------------------------------------------------- #
# Blocked-run continuation (H1.3, docs/specs/04-workflows.md §8.1, docs/specs/05-run-state.md §§9.2, 9.3, 9.4)
# --------------------------------------------------------------------------- #

#: The canonical prompt path inside the task worktree (what the author writes, the route
#: copies `--from-prompt` content onto, and `_commit_reviewed_prompt` commits).
PROMPT_REL = "docs/task-prompts/03-E4.1-prompt.md"

#: The `P0` preflight report, committed with the prompt since 07-C8.2 (requirement 1).
PREFLIGHT_REPORT_REL = "docs/implementation-results/03-E4.1/preflight-report.md"


def _blocked_prompt_path(tmp_path: Path) -> Path:
    return _task_worktree(tmp_path) / PROMPT_REL


#: Repo-relative path of the operator-supplied prompt inside the task worktree.
SUPPLIED_PROMPT_REL = "supplied-prompt.md"


def _supplied_prompt_path(tmp_path: Path) -> Path:
    """The resolved path the workflow records for `_supplied_prompt` (X3.2 req 3)."""
    return (_task_worktree(tmp_path) / SUPPLIED_PROMPT_REL).resolve()


def _supplied_prompt(tmp_path: Path, text: str = "supplied prompt body\n") -> Path:
    """An operator-supplied prompt inside the task worktree, passed **repo-relative**.

    X3.2 req 3: `--from-prompt` resolves worktree-first, so a relative path is
    repo-relative inside the task worktree (`workspace_root / branch`) — never the cwd and
    never the control root. That is the shape an operator uses, and the one the copy and
    its recorded provenance go through; the old fixture wrote the file outside the
    repository, which the rule now refuses as a usage error (exit 2).
    """
    worktree = _task_worktree(tmp_path)
    worktree.mkdir(parents=True, exist_ok=True)
    (worktree / SUPPLIED_PROMPT_REL).write_text(text, encoding="utf-8")
    return Path(SUPPLIED_PROMPT_REL)


def _clear_prompt_path(tmp_path: Path) -> Path:
    """Clear a blocked run's own uncommitted prompt file, as an operator would.

    The blocked run never commits (a block records no commit), so the file the author wrote
    is untracked and dirty; `--from-prompt` refuses to copy over it (docs/specs/06-configuration.md §13), which is
    why the "clean path" leg starts here.
    """
    prompt = _blocked_prompt_path(tmp_path)
    if prompt.exists():
        prompt.unlink()
    return prompt


def test_resume_continues_a_terminal_request_changes_block_with_one_extra_review(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.3 req 1/2/3/6: the same loop, the same run id, one added terminal review.

    The blocked run recorded three reviews and two fix batches (the third review was
    review-only). The continuation runs under `effective_max_revisions = 3 + 1 = 4`, so the
    walk replays the recorded rounds, appends round 3's `FixBatch` — which the original run
    never planned, because the terminal break skipped it — and its reconcile, then runs
    `task-review-4`, which is terminal (L4.1).
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake1)
    run_id = blocked.run_id
    recorded = [stage.name for stage in blocked.stages]
    assert recorded[-1] == "task-review-3"

    seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=4)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path, resume=True, approve_all=True)

    assert code == 0
    ran = [name for name, _variables, _extra in seen2]
    assert ran == [
        "task-review-fixes-3-1",
        "task-review-fixes-3-2",
        "task-review-fixes-3-3",
        "task-review-reconcile-3",
        "task-review-4",
    ]
    assert "task-prompt" not in ran
    out = capsys.readouterr().out
    assert "stage:  task-prompt [skipped]" in out
    for skipped in ("task-review-1", "task-review-2", "task-review-3"):
        assert f"stage:  {skipped} [skipped]" in out

    continued = _only_run(tmp_path)  # one run id: no `create_run` fired
    assert continued.run_id == run_id
    assert continued.status == state.SUCCEEDED
    assert continued.resume == {"next_stage": None}
    assert continued.task["effective_max_revisions"] == 4
    stage_names = [stage.name for stage in continued.stages]
    # The prior records are kept in order and the continuation's stages are appended after
    # them; the last stage is the added review, never a fix or a reconcile (L4.1).
    assert stage_names[: len(recorded)] == recorded
    assert stage_names[len(recorded) :] == ran
    assert stage_names[-1] == "task-review-4"
    # The reviewed prompt is committed on the task branch, once, at the same commit point a
    # fresh run uses — with the preflight report the first attempt wrote (07-C8.2 req 1), so a
    # resumed run does not end with its evidence uncommitted.
    worktree = _task_worktree(tmp_path)
    assert git.changed_files(worktree, "main") == [PREFLIGHT_REPORT_REL, PROMPT_REL]
    # H1.3 req 6: two gate records, distinguishable by their detail.
    gates = continued.gates
    assert len(gates) == 2
    assert gates[0].decision == "denied" and gates[0].mechanism == "review-loop"
    assert "max_revisions=3" in gates[0].detail
    assert gates[1].decision == "approved"
    assert gates[1].mechanism == "optional (default)"
    assert "max_revisions=4" in gates[1].detail
    assert "rounds=4" in gates[1].detail


def test_a_second_resume_on_a_reblocked_run_gets_one_more_round(
    tmp_path: Path, monkeypatch
) -> None:
    """H1.3 req 2: the budget guard checks the effective budget, not the resolved one.

    The first continuation re-blocks at `task-review-4`, leaving three recorded fix rounds
    while the resolved `max_revisions` is 3 — the shape H1.2's guard refuses as exit 2 when
    it is left on the resolved value. Scoped to the continuation's effective budget
    (4 + 1 = 5) it proceeds: round 4's fix batch and reconcile, then `task-review-5`.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake1)

    _seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)
    assert _run_prompt(tmp_path, resume=True, approve_all=True) == 3

    reblocked = _only_run(tmp_path)
    assert reblocked.run_id == blocked.run_id
    assert reblocked.status == state.BLOCKED
    assert reblocked.task["effective_max_revisions"] == 4
    assert prompt_workflow._recorded_fix_rounds(reblocked) == 3
    assert prompt_workflow.effective_max_revisions(reblocked) == 5

    seen3, fake3 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=5)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake3)

    code = _run_prompt(tmp_path, resume=True, approve_all=True)

    assert code == 0
    assert [name for name, _variables, _extra in seen3] == [
        "task-review-fixes-4-1",
        "task-review-fixes-4-2",
        "task-review-fixes-4-3",
        "task-review-reconcile-4",
        "task-review-5",
    ]
    again = _only_run(tmp_path)
    assert again.run_id == blocked.run_id
    assert again.task["effective_max_revisions"] == 5
    assert [stage.name for stage in again.stages][-1] == "task-review-5"


def test_a_continuation_that_still_requests_changes_blocks_with_a_review_last(
    tmp_path: Path, monkeypatch
) -> None:
    """H1.3 req 3: a residual `Request changes` on the added review fails closed."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake1)

    _seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)

    code = _run_prompt(tmp_path, resume=True, approve_all=True)

    assert code == 3
    continued = _only_run(tmp_path)
    assert continued.run_id == blocked.run_id
    assert continued.status == state.BLOCKED
    assert continued.resume == {}
    assert continued.task["effective_max_revisions"] == 4
    # L4.1 in the continuation: the last stage is a review; no fix ran after it.
    assert [stage.name for stage in continued.stages][-1] == "task-review-4"
    # Nothing was committed: the reviewed prompt is still uncommitted in the worktree.
    assert git.status_short(_task_worktree(tmp_path), paths=[PROMPT_REL]) != ""
    # Both gates are `review-loop` denials; the continuation's reports the extended budget.
    assert [gate.mechanism for gate in continued.gates] == ["review-loop", "review-loop"]
    assert "max_revisions=3" in continued.gates[0].detail
    assert "max_revisions=4" in continued.gates[1].detail


def test_a_blocked_continuation_releases_its_worktree_lock(
    tmp_path: Path, monkeypatch
) -> None:
    """H1.3 req 7: a re-blocked continuation cannot leave the worktree locked."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake1)

    _seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)

    assert _run_prompt(tmp_path, resume=True, approve_all=True) == 3

    # The continuation exits through the blocked path inside the lock's try/finally. A
    # second owner can acquire the same path only if that invocation released it.
    worktree = _task_worktree(tmp_path)
    acquired = prompt_workflow.lock.acquire(
        _roots(tmp_path)["workspace"].state_root, worktree
    )
    try:
        assert acquired is not None
    finally:
        acquired.release()
    assert _only_run(tmp_path).run_id == blocked.run_id


def test_a_continuation_approval_gate_is_asked_once_and_can_block(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.3 req 3/6: the post-loop gate is re-decided once, and records `decide`'s mechanism.

    A review-loop block's recorded gate is `denied`, so `already_approved` is false and
    `--require-approval` consults the human exactly once after the added review. Design §9.4
    allows re-deciding a *denied* gate (only an approved one is never re-asked). A denial
    here is the continuation's own blocked gate, with the mechanism `decide` returned — never
    `review-loop`, because the review loop did not produce that decision.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake1)

    decisions: list[object] = []
    real_decide = prompt_workflow.decide

    def counting_decide(*args, **kwargs):
        outcome = real_decide(*args, **kwargs)
        decisions.append(outcome)
        return outcome

    monkeypatch.setattr(prompt_workflow, "decide", counting_decide)
    _seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=4)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)

    code = _run_prompt(
        tmp_path,
        resume=True,
        approve_all=True,
        require_approval=True,
        deny_gates=[prompt_workflow.GATE],
    )

    assert code == 3
    assert len(decisions) == 1  # asked once, never skipped by the continuation
    blocked_again = _only_run(tmp_path)
    assert blocked_again.run_id == blocked.run_id
    assert blocked_again.status == state.BLOCKED
    assert blocked_again.resume == {}
    assert git.status_short(_task_worktree(tmp_path), paths=[PROMPT_REL]) != ""
    original, continuation = blocked_again.gates
    assert original.decision == "denied" and original.mechanism == "review-loop"
    assert continuation.decision == "denied"
    assert continuation.mechanism == f"--deny-gates {prompt_workflow.GATE}"
    assert continuation.mechanism != "review-loop"
    assert "max_revisions=4" in continuation.detail
    assert "rounds=4" in continuation.detail

    # H1.3 req 1/3: the run now holds a human-gate denial, so a later `--resume` meets the
    # scoped-out refusal instead of re-opening a loop whose review already approved.
    before = _state_text(tmp_path, blocked.run_id)
    _refuse_every_side_effect(monkeypatch)
    assert _run_prompt(tmp_path, resume=True) == 3
    err = capsys.readouterr().err
    assert "denied by a human decision" in err
    assert _state_text(tmp_path, blocked.run_id) == before


def test_a_continuation_approval_gate_passes_once_with_yes(
    tmp_path: Path, monkeypatch
) -> None:
    """H1.3 req 3: `--yes` approves the continuation's gate, then commits and exits 0."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake1)

    _seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=4)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(
        tmp_path, resume=True, approve_all=True, require_approval=True
    )

    assert code == 0
    continued = _only_run(tmp_path)
    assert continued.run_id == blocked.run_id
    assert continued.status == state.SUCCEEDED
    assert continued.gates[-1].decision == "approved"
    assert continued.gates[-1].mechanism == "--yes"
    assert "max_revisions=4" in continued.gates[-1].detail
    assert git.changed_files(_task_worktree(tmp_path), "main") == [
        PREFLIGHT_REPORT_REL,
        PROMPT_REL,
    ]


def test_a_blocked_verdict_continuation_fixes_reconciles_and_reviews(
    tmp_path: Path, monkeypatch
) -> None:
    """H1.3 req 1/2: a `Blocked`-verdict block is a fix-cycle shape too.

    The recorded `Blocked` verdict already decided the original run; replaying it would
    re-block with no forward path. The continuation therefore replays the round for its
    fix batch only — reconcile, then the added review — and that review's own `Blocked`
    verdict fails closed.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(
        TASK_REVIEW_CHANGES, approve_review=None, blocked_review=1
    )
    blocked = _blocked_run(tmp_path, monkeypatch, fake1)
    assert [stage.name for stage in blocked.stages][-1] == "task-review-1"
    assert prompt_workflow.effective_max_revisions(blocked) == 2

    seen2, fake2 = _fake_stages(
        TASK_REVIEW_CHANGES, approve_review=None, blocked_review=2
    )
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path, resume=True, approve_all=True)

    assert code == 3
    assert [name for name, _variables, _extra in seen2] == [
        "task-review-fixes-1-1",
        "task-review-reconcile-1",
        "task-review-2",
    ]
    continued = _only_run(tmp_path)
    assert continued.run_id == blocked.run_id
    assert continued.status == state.BLOCKED
    assert continued.task["effective_max_revisions"] == 2
    assert [stage.name for stage in continued.stages][-1] == "task-review-2"


def test_from_prompt_applies_control_preflights_but_skips_run_scoped_preflights(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.3 req 4: takeover keeps tree checks but does not repeat fetch or prerequisites."""
    roadmap = """# Phase 3: Test Phase

## Epic E3: Earlier work

- [ ] **E3.1. Incomplete predecessor** per Design 09..
  - Done when: the predecessor remains unticked.

## Epic E4: Defensive Combat

- [ ] **E4.1. Implement Total Defense** per Design 09..
  - Done when: applyTotalDefense returns the fixed effect.
"""
    _patch_prompt_repo(tmp_path, monkeypatch, roadmap=roadmap)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    # The blocking baseline must be faked too: without this the first run reaches real Pi
    # (docs/specs/07-quality.md §15 — no test may invoke a model), and CI has no model credential, so it
    # would exit 1 at the author. G1.2's `READ_PATH_FILES` now commits a `design.md` whose
    # `## 9` section satisfies this fixture's `Design 09` citation, so the cited-spec
    # preflight passes and the run really would reach the author.
    monkeypatch.setattr(prompt_workflow, "run_stage", fake1)
    assert _run_prompt(tmp_path, allow_incomplete_prereqs=True) == 3
    capsys.readouterr()  # discard the initial run's expected predecessor warning
    blocked = _only_run(tmp_path)
    _clear_prompt_path(tmp_path)
    supplied = _supplied_prompt(tmp_path)

    def fail_if_run_scoped_preflight(*args, **kwargs):
        raise AssertionError("a blocked takeover must not repeat the base-branch fetch check")

    monkeypatch.setattr(prompt_workflow, "_verify_base_branch", fail_if_run_scoped_preflight)
    _seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)

    assert _run_prompt(tmp_path, from_prompt=supplied, approve_all=True) == 0
    assert _only_run(tmp_path).run_id == blocked.run_id
    assert "incomplete predecessor" not in capsys.readouterr().err


def test_from_prompt_alone_continues_a_blocked_run_from_review_1(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.3 req 4: `--from-prompt` alone is a takeover that re-reviews new content.

    No `--resume` is needed: the route locates, locks and reuses the same run id. The
    supplied content is copied onto the canonical path (so `rel`, the evidence bundle and
    the commit keep working), its provenance is recorded, the loop starts at
    `task-review-1` under the resolved budget, and the author record is still reused.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake1)
    prompt = _clear_prompt_path(tmp_path)
    supplied = _supplied_prompt(tmp_path, "supplied prompt body\n")
    supplied_bytes = _supplied_prompt_path(tmp_path).read_bytes()

    seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path, from_prompt=supplied, approve_all=True)

    assert code == 0
    assert [name for name, _variables, _extra in seen2] == ["task-review-1"]
    out = capsys.readouterr().out
    assert "stage:  task-prompt [skipped]" in out
    continued = _only_run(tmp_path)
    assert continued.run_id == blocked.run_id
    assert continued.status == state.SUCCEEDED
    # Provenance: the supplied path and a sha256 over the bytes actually written.
    # X3.2 req 3: the record names the *resolved* path (the worktree-first resolution),
    # not the repo-relative argument.
    assert supplied == Path(SUPPLIED_PROMPT_REL)
    assert continued.task["from_prompt"] == {
        "path": str(_supplied_prompt_path(tmp_path)),
        "hash": f"sha256:{hashlib.sha256(supplied_bytes).hexdigest()}",
    }
    # A `--from-prompt` continuation never claims the fix cycle's extension.
    assert "effective_max_revisions" not in continued.task
    # The re-run's review-1 record supersedes the blocked run's (one record, new verdict)
    # and the rounds the new loop never reached keep their records as history.
    assert len([stage for stage in continued.stages if stage.name == "task-review-1"]) == 1
    replayed = continued.stage("task-review-1")
    assert replayed is not None
    assert "Approve" in (prompt_workflow._read_out(replayed) or "")
    assert continued.stage("task-review-2") is not None
    assert continued.stage("task-review-3") is not None
    # The reviewed-and-committed prompt is the supplied content.
    assert prompt.read_bytes() == supplied_bytes
    assert git.changed_files(_task_worktree(tmp_path), "main") == [
        PREFLIGHT_REPORT_REL,
        PROMPT_REL,
    ]
    # H1.3 req 6: the gate reports the resolved budget it ran under and its own round count.
    gate = continued.gates[-1]
    assert gate.decision == "approved"
    assert "max_revisions=3" in gate.detail
    assert "rounds=1" in gate.detail


def test_from_prompt_is_an_author_blocked_runs_forward_path(
    tmp_path: Path, monkeypatch
) -> None:
    """H1.3 req 1/4: the supplied file is the forward path when no gate was recorded.

    An author-`blocked:` run keeps H1.2's exit-3 `--resume` refusal (it holds no terminal
    review whose findings a fix batch could take), so `--from-prompt` is its path. The
    re-run must not re-read the author's old marker and re-block before reviewing the
    supplied content.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _blocked_author_stages("blocked: cited Design 09 §5.2 is absent\n")
    blocked = _blocked_run(tmp_path, monkeypatch, fake)
    assert not _blocked_prompt_path(tmp_path).exists()  # nothing on the canonical path
    supplied = _supplied_prompt(tmp_path, "supplied prompt body\n")

    seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path, from_prompt=supplied, approve_all=True)

    assert code == 0
    assert [name for name, _variables, _extra in seen2] == ["task-review-1"]
    continued = _only_run(tmp_path)
    assert continued.run_id == blocked.run_id
    assert continued.status == state.SUCCEEDED
    assert continued.task["from_prompt"]["path"] == str(_supplied_prompt_path(tmp_path))
    assert _blocked_prompt_path(tmp_path).read_bytes() == (
        _supplied_prompt_path(tmp_path).read_bytes()
    )


def test_from_prompt_takes_precedence_over_the_resume_fix_cycle(
    tmp_path: Path, monkeypatch
) -> None:
    """H1.3 req 4: with both flags the supplied content wins; no fix cycle, no extension."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake1)
    _clear_prompt_path(tmp_path)
    supplied = _supplied_prompt(tmp_path)

    seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path, resume=True, from_prompt=supplied, approve_all=True)

    assert code == 0
    assert [name for name, _variables, _extra in seen2] == ["task-review-1"]
    continued = _only_run(tmp_path)
    assert continued.run_id == blocked.run_id
    assert "from_prompt" in continued.task
    assert "effective_max_revisions" not in continued.task


def test_from_prompt_runs_at_the_resolved_budget_past_a_stale_effective_one(
    tmp_path: Path, monkeypatch
) -> None:
    """H1.3 req 4/6: the guard counts no recorded round, and the gate claims no extension.

    The re-blocked shape records three fix rounds while the resolved `max_revisions` is 3, so
    H1.2's guard would refuse exit 2 — but a `--from-prompt` loop rebuilds none of those
    rounds. It also runs under the resolved budget, so its gate reports `max_revisions=3`,
    never the `effective_max_revisions=4` the earlier fix cycle left on the same run.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake1)

    _seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)
    assert _run_prompt(tmp_path, resume=True, approve_all=True) == 3
    reblocked = _only_run(tmp_path)
    assert reblocked.task["effective_max_revisions"] == 4
    assert prompt_workflow._recorded_fix_rounds(reblocked) == 3

    _clear_prompt_path(tmp_path)
    supplied = _supplied_prompt(tmp_path)
    _seen3, fake3 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake3)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path, from_prompt=supplied, approve_all=True)

    assert code == 0
    continued = _only_run(tmp_path)
    assert continued.run_id == blocked.run_id
    gate = continued.gates[-1]
    assert gate.decision == "approved"
    assert "max_revisions=3" in gate.detail
    assert "max_revisions=4" not in gate.detail
    assert "rounds=1" in gate.detail


def test_from_prompt_refuses_a_dirty_canonical_path(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.3 req 4: the copy is a §13 discard, so a dirty path refuses exit 4 first.

    A blocked run leaves its own uncommitted prompt edits exactly where the copy would go.
    Overwriting them is the operator-work discard AIDT never performs, so the route refuses
    with the run id, the untouched path and the clear commands, and records no stage.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake1)
    prompt = _blocked_prompt_path(tmp_path)
    dirty_bytes = prompt.read_bytes()
    assert git.status_short(_task_worktree(tmp_path), paths=[PROMPT_REL]) != ""
    stages_before = [stage.name for stage in blocked.stages]
    before = _state_text(tmp_path, blocked.run_id)
    supplied = _supplied_prompt(tmp_path)

    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path, from_prompt=supplied, approve_all=True)

    assert code == 4
    err = capsys.readouterr().err
    assert "--from-prompt refused" in err
    assert blocked.run_id in err
    assert PROMPT_REL in err
    assert "left untouched" in err
    assert "aidw worktree remove 03-E4.1 --force" in err
    assert "branch -D 03-E4.1" in err
    assert prompt.read_bytes() == dirty_bytes  # nothing was overwritten
    assert [stage.name for stage in _only_run(tmp_path).stages] == stages_before
    assert _state_text(tmp_path, blocked.run_id) == before


def test_a_blocked_continuation_without_its_worktree_refuses_and_never_re_authors(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.3 req 5: no worktree is exit 4 naming the run, the path and the re-author command.

    Also the purity check for the route: reading the run's records (the block shape, the
    recorded rounds) writes nothing — no `save`, no `create_run` — before the locate.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake1)
    before = _state_text(tmp_path, blocked.run_id)
    worktree = _task_worktree(tmp_path)
    supplied = _supplied_prompt(tmp_path)
    assert git.remove_worktree(tmp_path, worktree, force=True)
    assert git.worktree_for_branch(tmp_path, "03-E4.1") is None

    saves: list[Path] = []
    real_save = prompt_workflow.save

    def recording_save(directory, run_state):
        saves.append(Path(directory))
        return real_save(directory, run_state)

    monkeypatch.setattr(prompt_workflow, "save", recording_save)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = _run_prompt(tmp_path, approve_all=True, resume=True)
    assert code == 4
    err = capsys.readouterr().err
    assert "continuation refused" in err
    assert blocked.run_id in err
    assert str(worktree) in err
    assert "aidw prompt 03 E4 E4.1" in err
    assert "worktree add" not in err  # never offered for a blocked continuation

    # X3.2 req 3 puts the supplied-file check before branch setup, against the resolved
    # worktree-first path — and a removed worktree holds no such file, so `--from-prompt`
    # refuses at the file check instead. That is the same contract (fail closed, before
    # any side effect), but the exit code is the usage error, not the missing-worktree
    # refusal: no path can pass `is_file()` inside a worktree that no longer exists.
    code = _run_prompt(tmp_path, approve_all=True, from_prompt=supplied)
    assert code == 2
    err = capsys.readouterr().err
    assert "no such file" in err
    assert str(_supplied_prompt_path(tmp_path)) in err
    assert "re-authors it" not in err

    assert saves == []  # routing read records only, before the locate
    assert _state_text(tmp_path, blocked.run_id) == before
    assert len(state.list_runs(_runs_root(tmp_path))) == 1


def test_from_prompt_requires_a_blocked_run_and_rejects_from(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.3 req 4: a missing file, a `--from` combination and a non-blocked run are usage."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    real_locate = git.worktree_for_branch
    real_acquire = prompt_workflow.lock.acquire
    real_create = prompt_workflow.create_run
    _refuse_every_side_effect(monkeypatch)

    code = _run_prompt(tmp_path, from_prompt=tmp_path / "no-such-prompt.md")

    assert code == 2
    assert "no such file" in capsys.readouterr().err
    assert state.list_runs(_runs_root(tmp_path)) == []

    # The contradiction is checked before the file, so the path need not exist yet — and
    # must not: X3.2 req 3 materialises the supplied file inside the task worktree, which
    # this fixture has not created before the failed-run leg below.
    supplied = Path(SUPPLIED_PROMPT_REL)
    code = _run_prompt(
        tmp_path, from_prompt=supplied, from_stage="task-review-1"
    )

    assert code == 2
    assert "cannot be combined" in capsys.readouterr().err
    assert state.list_runs(_runs_root(tmp_path)) == []

    # A failed run is `--resume`/`--from`'s shape, never `--from-prompt`'s.
    monkeypatch.setattr(git, "worktree_for_branch", real_locate)
    monkeypatch.setattr(prompt_workflow.lock, "acquire", real_acquire)
    monkeypatch.setattr(prompt_workflow, "create_run", real_create)
    _seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(
        prompt_workflow, "run_stage", _fail_stages(fake, FAIL_AT_REVIEW_2)
    )
    assert _run_prompt(tmp_path) == 1
    failed = _only_run(tmp_path)
    before = _state_text(tmp_path, failed.run_id)

    supplied = _supplied_prompt(tmp_path)
    _refuse_every_side_effect(monkeypatch)
    code = _run_prompt(tmp_path, from_prompt=supplied, approve_all=True)

    assert code == 2
    err = capsys.readouterr().err
    assert failed.run_id in err
    assert "not `blocked`" in err
    assert _state_text(tmp_path, failed.run_id) == before


# --------------------------------------------------------------------------- #
# `--from-prompt` path resolution (X3.2 req 3)
# --------------------------------------------------------------------------- #


def _outer_path(tmp_path: Path, text: str = "outside prompt body\n") -> Path:
    """An absolute prompt file under **neither** the control root nor the worktree."""
    path = tmp_path.parent / f"{tmp_path.name}-outer-prompt.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_from_prompt_resolves_a_relative_path_from_the_task_worktree(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """X3.2 req 3: worktree-first, never cwd and never the control root.

    The supplied file exists **only** at the planned task worktree root
    (`workspace_root / branch`), so the pre-X3.2 cwd-relative check printed
    `no such file` here. The resolved content reaches the canonical path, which is the
    observable proof that the resolver, not the old `is_file()` on the raw argument,
    decided.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake)
    prompt = _clear_prompt_path(tmp_path)
    supplied = _supplied_prompt(tmp_path, "resolved from the worktree\n")

    assert supplied == Path(SUPPLIED_PROMPT_REL)
    assert _supplied_prompt_path(tmp_path).is_file()
    assert not (tmp_path / SUPPLIED_PROMPT_REL).exists()  # nothing under the control root

    _seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)

    code = _run_prompt(tmp_path, from_prompt=supplied, approve_all=True)

    assert code == 0
    err = capsys.readouterr().err
    assert "no such file" not in err
    assert _only_run(tmp_path).run_id == blocked.run_id
    assert prompt.read_text(encoding="utf-8") == "resolved from the worktree\n"


def test_from_prompt_refuses_a_path_outside_both_roots(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """X3.2 req 3: a path under neither root is a usage error, before every side effect.

    `_refuse_every_side_effect` explodes `git.worktree_for_branch`, so reaching the
    refusal also proves the resolution spent no locate — the rule is a pure derivation
    over `workspace_root / branch`.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _refuse_every_side_effect(monkeypatch)
    worktrees_before = git.worktrees(tmp_path)
    outside = _outer_path(tmp_path)

    code = _run_prompt(tmp_path, from_prompt=outside)

    assert code == 2
    err = capsys.readouterr().err
    assert "must live inside the repository" in err
    assert str(outside) in err
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert not _task_worktree(tmp_path).exists()
    assert git.worktrees(tmp_path) == worktrees_before  # no worktree and no branch


#: Seeded property sweep over the worktree-first resolution rule (X3.2 req 2/req 3):
#: `seed = RESOLVE_PROPERTY_SEED`, `numRuns = RESOLVE_PROPERTY_NUM_RUNS` (pinned, not
#: random per run; no hypothesis dependency). The claim: the rule is total over the four
#: argument shapes, it never returns a path outside the worktree, it performs no I/O, and
#: it mutates neither its arguments nor the roots it is given.
RESOLVE_PROPERTY_SEED = 20261130
RESOLVE_PROPERTY_NUM_RUNS = 60


def test_property_the_worktree_first_resolution_is_total_pure_and_contained(
    tmp_path: Path,
) -> None:
    """Property (pinned seed + numRuns): totality, containment, purity, no mutation."""
    rng = random.Random(RESOLVE_PROPERTY_SEED)
    # Roots that deliberately do **not** exist: any I/O would create them or fail on them.
    control = (tmp_path / "control").resolve()
    worktree = (tmp_path / "worktree").resolve()
    segments = ["a", "b", "docs", "task-prompts", "x.md"]

    def _relative() -> Path:
        return Path(*[rng.choice(segments) for _ in range(rng.randint(1, 3))])

    for _ in range(RESOLVE_PROPERTY_NUM_RUNS):
        shape = rng.choice(("relative", "control", "worktree", "elsewhere"))
        inner = _relative()
        if shape == "relative":
            argument = inner
            expected = ((worktree / inner).resolve(), inner.as_posix())
        elif shape == "control":
            argument = control / inner
            expected = ((worktree / inner).resolve(), inner.as_posix())
        elif shape == "worktree":
            argument = worktree / inner
            expected = ((worktree / inner).resolve(), inner.as_posix())
        else:
            argument = tmp_path / "elsewhere" / inner
            expected = None
        snapshot = (str(argument), str(control), str(worktree))

        resolved = prompt_workflow.resolve_prompt_argument(argument, control, worktree)

        # Purity: no argument was mutated and nothing was written.
        assert (str(argument), str(control), str(worktree)) == snapshot
        assert not control.exists() and not worktree.exists()
        assert resolved == expected, (shape, argument)
        if resolved is None:
            continue
        path, rel = resolved
        # Containment: a resolved argument is a worktree path and nothing else.
        assert path.is_absolute() and not Path(rel).is_absolute()
        assert path == (worktree / rel).resolve()
        assert path.resolve().is_relative_to(worktree)


def test_the_worktree_first_resolution_has_one_rule_for_its_three_shapes(
    tmp_path: Path,
) -> None:
    """Hand-calculated spec example: the three accepted shapes and the refused ones."""
    control = (tmp_path / "control").resolve()
    worktree = (tmp_path / "worktree").resolve()

    # relative → repo-relative inside the worktree, never the control root or the cwd.
    assert prompt_workflow.resolve_prompt_argument(
        Path("p.md"), control, worktree
    ) == ((worktree / "p.md").resolve(), "p.md")
    # absolute under the control root → re-based by its repo-relative subpath.
    assert prompt_workflow.resolve_prompt_argument(
        control / "docs" / "p.md", control, worktree
    ) == ((worktree / "docs" / "p.md").resolve(), "docs/p.md")
    # absolute under the worktree root → resolved as-is.
    assert prompt_workflow.resolve_prompt_argument(
        worktree / "docs" / "p.md", control, worktree
    ) == ((worktree / "docs" / "p.md").resolve(), "docs/p.md")
    # a relative argument that escapes the worktree is refused, not re-based.
    assert (
        prompt_workflow.resolve_prompt_argument(Path("../p.md"), control, worktree)
        is None
    )
    # an absolute argument that resolves out of its root is refused for the same reason.
    assert prompt_workflow.resolve_prompt_argument(worktree / "..", control, worktree) is None
    assert prompt_workflow.resolve_prompt_argument(control / "..", control, worktree) is None
    # absolute under neither root is a usage error.
    assert (
        prompt_workflow.resolve_prompt_argument(
            (tmp_path / "elsewhere" / "p.md").resolve(), control, worktree
        )
        is None
    )


# --------------------------------------------------------------------------- #
# CLI wiring (H1.2 req 1)
# --------------------------------------------------------------------------- #


def test_prompt_cli_forwards_resume_and_from(tmp_path: Path, monkeypatch) -> None:
    """`aidw prompt --resume --from <stage>` reaches the workflow with both flags."""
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
            "--resume",
            "--from",
            "task-review-2",
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured["resume"] is True
    assert captured["from_stage"] == "task-review-2"


def test_prompt_cli_forwards_from_prompt(tmp_path: Path, monkeypatch) -> None:
    """H1.3 req 4: `aidw prompt --from-prompt <path>` reaches the workflow as a Path."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    supplied = _supplied_prompt(tmp_path)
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
            "--from-prompt",
            str(supplied),
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured["from_prompt"] == supplied


def test_runs_resume_hint_names_the_prompt_workflow(tmp_path: Path, monkeypatch) -> None:
    """The `runs resume` hint names every workflow that has a resume path (H1.2 req 1)."""
    _patch_prompt_repo(tmp_path, monkeypatch)

    result = runner.invoke(app, ["--repo", str(tmp_path), "runs", "resume"])

    assert result.exit_code == 2
    output = result.output
    assert "aidw prompt --resume" in output
    assert "aidw implement --resume" in output
    assert "`aidw fix` has no resume" in output


# --------------------------------------------------------------------------- #
# Property sweep: the `--from` grammar is the loop's own expansion (H1.2 req 5)
# --------------------------------------------------------------------------- #

#: Pinned seed and run count (AGENTS.md "Tests": pytest only, no ``hypothesis``, so a
#: reproducible sample is the generator and there is no shrinking).
PROMPT_STAGE_PROPERTY_SEED = 3120
PROMPT_STAGE_PROPERTY_RUNS = 32


def _synthesized_review(blocking: int, could_fix: int, *, unparseable: bool) -> str:
    """A review body with the requested finding counts, in the reviewer's block format."""
    if unparseable:
        return (
            "Priority: terrible\nConfidence: 9\nKind: prompt-gap\nWhat I found: broken\n"
            "\n## Verdict\n\nRequest changes\n"
        )

    def block(priority: str) -> str:
        return (
            "```text\n"
            f"Priority: {priority}\n"
            "Confidence: 4\n"
            "Kind: prompt-gap\n"
            "What I found: something\n"
            "Why it matters: because\n"
            "Trigger and effect: always\n"
            "Where: the prompt\n"
            "Suggested fix: fix it\n"
            "```\n"
        )

    return (
        "\n".join(
            [block("Should fix") for _ in range(blocking)]
            + [block("Could fix") for _ in range(could_fix)]
        )
        + "\n## Verdict\n\nRequest changes\n"
    )


def _synthesized_batch(rng: random.Random) -> stage_registry.FixBatch:
    """A real ``FixBatch`` built the way the loop builds one (parse, then partition)."""
    unparseable = rng.random() < 0.2
    text = _synthesized_review(
        rng.randint(0, 3), rng.randint(0, 2), unparseable=unparseable
    )
    findings, problems = prompt_workflow.parse_review_findings(text)
    blocking, could_fix = prompt_workflow.partition_findings(findings)
    return stage_registry.FixBatch(
        review_text=text,
        blocking=tuple(blocking),
        could_fix=tuple(could_fix),
        unparseable=unparseable or not findings or bool(problems),
    )


def test_from_grammar_matches_the_prompt_loop_expansion_property() -> None:
    """Seeded property run (seed/runs pinned above): the grammar is the loop's own bounds.

    For every sampled budget and round of fix batches, the stages
    :func:`aidw.stage_registry.expand` plans are **all** accepted by
    :func:`aidw.workflows.prompt.is_from_stage` under that budget, in strictly increasing
    :func:`~aidw.workflows.prompt.prompt_stage_position` order, with the round's fix count
    reproducing the parsed partition — so ``--from`` can never accept a name the loop does
    not plan, nor reject one it does. The predicates are also pinned as pure: repeating a
    call returns an equal result and touches nothing.
    """
    rng = random.Random(PROMPT_STAGE_PROPERTY_SEED)

    for case in range(PROMPT_STAGE_PROPERTY_RUNS):
        max_revisions = rng.randint(1, 5)
        batches = tuple(
            _synthesized_batch(rng) for _ in range(rng.randint(0, max_revisions - 1))
        )
        planned = stage_registry.expand(
            "prompt",
            phase="03",
            epic="E4",
            task="E4.1",
            rel=f"docs/task-prompts/{case}-prompt.md",
            max_revisions=max_revisions,
            rounds=batches,
        )
        # The expansion also carries the static `P0` preflight, which 07-C8.2 runs before the
        # run record exists: it has no loop position and is never a `--from` target, so the
        # grammar's contract is asserted over the loop's own stages.
        names = [stage.name for stage in planned if stage.id != "P0"]

        # Every planned name is accepted, and the plan is in canonical position order.
        for name in names:
            assert prompt_workflow.is_from_stage(name, max_revisions) is True
            assert prompt_workflow.prompt_stage_position(name) is not None
        positions = [prompt_workflow.prompt_stage_position(name) for name in names]
        assert positions == sorted(positions)
        assert len(set(names)) == len(names)
        # Repeating the call is the pure, deterministic answer (no state, no I/O).
        assert [prompt_workflow.prompt_stage_position(n) for n in names] == positions
        assert all(
            prompt_workflow.is_from_stage(n, max_revisions) for n in names
        )

        # The plan stops after the round that follows the batches it was given (or at the
        # budget, whichever comes first), and the grammar's budget edge is the loop's: one
        # review past `max_revisions` is never a valid `--from`.
        last_review = min(len(batches) + 1, max_revisions)
        assert f"task-review-{last_review}" in names
        assert all(
            prompt_workflow.prompt_stage_position(name)[0] <= last_review + 1
            for name in names
        )
        assert prompt_workflow.is_from_stage(
            f"task-review-{max_revisions + 1}", max_revisions
        ) is False
        # Fix rounds are bounded by `max_revisions - 1`, and each round's fix stage count
        # is the parsed partition's (one per blocking finding plus one combined stage, or
        # the single unparseable fallback).
        for index, batch in enumerate(batches, start=1):
            expected = (
                1
                if batch.unparseable
                else len(batch.blocking) + (1 if batch.could_fix else 0)
            )
            planned_round = [
                name
                for name in names
                if prompt_workflow.prompt_stage_position(name)[:2] == (index + 1, 1)
            ]
            assert len(planned_round) == expected
        if max_revisions >= 2:
            assert prompt_workflow.is_from_stage(
                f"task-review-fixes-{max_revisions}", max_revisions
            ) is False
            assert prompt_workflow.is_from_stage(
                f"task-review-reconcile-{max_revisions}", max_revisions
            ) is False
        else:
            assert not any(
                prompt_workflow.prompt_stage_position(name)[1] in (1, 2)
                for name in names
            )

        # The rebuilt-batch reconciler is total and agrees with the recorded inventory it
        # is given: a recorded subset of the plan passes, a name outside it does not.
        fixes = [
            name
            for name in names
            if (prompt_workflow.prompt_stage_position(name) or (0, 0, 0))[1] == 1
        ]
        half = rng.randint(0, len(fixes))
        assert prompt_workflow._reconcile_recorded_fixes(fixes[:half], fixes) is None
        if fixes:
            assert (
                prompt_workflow._reconcile_recorded_fixes(
                    [*fixes, "task-review-fixes-9-9"], fixes
                )
                is not None
            )


#: Pinned seed and run count for the H1.3 continuation property (AGENTS.md "Tests": pytest
#: only, no ``hypothesis``, so a reproducible sample is the generator and there is no
#: shrinking).
CONTINUATION_PROPERTY_SEED = 7712
CONTINUATION_PROPERTY_RUNS = 32


def _recorded_run(reviews: int, *, gate: str) -> state.RunState:
    """A recorded run with ``reviews`` review rounds and one ``approve-task-prompt`` gate.

    The stage names are the loop's own: one review per round, and a fix batch plus its
    reconcile for every round but the last (the terminal review runs none). ``gate`` is
    ``"review-loop"``, a human mechanism, or ``"none"`` for no gate at all.
    """
    run = state.RunState(
        run_id="20260101T000000Z-prop-prompt",
        workflow="prompt",
        created_at=state.utcnow_iso(),
        repo_root=".",
    )
    run.record_stage(
        state.StageRecord(
            name="task-prompt",
            agent="task-author",
            model="test-model",
            status=state.SUCCEEDED,
        )
    )
    for index in range(1, reviews + 1):
        run.record_stage(
            state.StageRecord(
                name=f"task-review-{index}",
                agent="task-reviewer",
                model="test-model",
                status=state.SUCCEEDED,
            )
        )
        if index == reviews:
            continue
        run.record_stage(
            state.StageRecord(
                name=f"task-review-fixes-{index}-1",
                agent="task-fixer",
                model="test-model",
                status=state.SUCCEEDED,
            )
        )
        run.record_stage(
            state.StageRecord(
                name=f"task-review-reconcile-{index}",
                agent="task-fixer",
                model="test-model",
                status=state.SUCCEEDED,
            )
        )
    if gate != "none":
        run.record_gate(
            state.GateRecord(
                name=prompt_workflow.GATE,
                decision="denied",
                mechanism=gate,
                at=state.utcnow_iso(),
            )
        )
    return run


def test_continuation_extension_is_exactly_one_review_property() -> None:
    """Seeded property run (seed/runs pinned above): the continuation is one added review.

    For every sampled recorded inventory (1–5 review rounds, a resolved budget of 1–5, and
    a review-loop, human or absent gate), :func:`~aidw.workflows.prompt.effective_max_revisions`
    is the recorded review count + 1 — never the resolved value, never a larger default — and
    the loop's own expansion under that budget replays the recorded rounds' batches and ends
    on `task-review-{N+1}`: a **review**, never a fix or a reconcile (L4.1), with the last
    recorded round's fix batch and reconcile now planned. The extension is per-run, so the
    `--from` grammar under the *resolved* budget still refuses that added review. The two
    predicates are pinned pure (same answer twice, no state touched).
    """
    rng = random.Random(CONTINUATION_PROPERTY_SEED)

    for _ in range(CONTINUATION_PROPERTY_RUNS):
        reviews = rng.randint(1, 5)
        resolved = rng.randint(1, 5)
        gate = rng.choice(["review-loop", "human", "none"])
        run = _recorded_run(reviews, gate=gate)

        effective = prompt_workflow.effective_max_revisions(run)
        assert effective == reviews + 1
        assert prompt_workflow.effective_max_revisions(run) == effective
        assert prompt_workflow.review_loop_block(run) is (gate == "review-loop")

        batches = tuple(_synthesized_batch(rng) for _ in range(reviews))
        names = [
            stage.name
            for stage in stage_registry.expand(
                "prompt",
                phase="03",
                epic="E4",
                task="E4.1",
                rel=f"docs/task-prompts/{reviews}-prompt.md",
                max_revisions=effective,
                rounds=batches,
            )
            # The static `P0` preflight is not part of the loop's grammar (see the
            # `--from` property above).
            if stage.id != "P0"
        ]
        # The added review is last and is a review, never a fix or a reconcile (L4.1).
        assert names[-1] == f"task-review-{reviews + 1}"
        assert prompt_workflow.prompt_stage_position(names[-1])[:2] == (reviews + 2, 0)
        # The last recorded round's batch and reconcile are now reachable.
        assert f"task-review-reconcile-{reviews}" in names
        # The continuation's own plan is grammar-valid under the budget it runs under.
        assert all(prompt_workflow.is_from_stage(name, effective) for name in names)
        if reviews + 1 > resolved:
            assert (
                prompt_workflow.is_from_stage(
                    f"task-review-{reviews + 1}", resolved
                )
                is False
            )


def test_a_recorded_review_that_now_ends_the_run_refuses_to_resume(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """H1.2 req 4: the rebuilt loop may not contradict the recorded stage inventory.

    The failure this closes is a toolkit upgrade between invocations: the recorded round-1
    review re-parses as an *exit* while the run recorded round-1's fix stages and a failed
    `task-review-fixes-1-2`, so a walk that trusts the new verdict would "finish" a run that
    still holds a failed stage. The resume refuses with exit 4 and writes nothing.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(
        prompt_workflow, "run_stage", _fail_stages(fake1, {"task-review-fixes-1-2"})
    )
    assert _run_prompt(tmp_path) == 1
    failed = _only_run(tmp_path)
    before = _state_text(tmp_path, failed.run_id)

    real_verdict = prompt_workflow.parse_verdict

    def drifted_verdict(text: str):
        # Only round 1's recorded review drifts: its fake body carries this marker.
        if "review round 1" in text:
            return prompt_workflow.APPROVE
        return real_verdict(text)

    monkeypatch.setattr(prompt_workflow, "parse_verdict", drifted_verdict)
    seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)

    code = _run_prompt(tmp_path, resume=True, approve_all=True)

    assert code == 4
    err = capsys.readouterr().err
    assert "cannot be rebuilt faithfully" in err
    assert "task-review-fixes-1-1" in err
    assert seen2 == []  # no stage ran, nothing was re-authored
    assert _state_text(tmp_path, failed.run_id) == before
