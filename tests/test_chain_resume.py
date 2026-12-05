"""Contract tests for `aidw run --resume` / `--from <step-id>` (07-C6.1).

These tests are the executable specification of the chain layer's resume surface —
``docs/chain-contract.md`` §8 (the record's additive ``branch`` key and attempt history), §9
(record selection, ``--from`` and the record, the plan as part of the match), §10 (the exit
codes those refusals raise) and §12 (the memoization boundary: ``--resume`` skipping
``succeeded`` rows is the chain layer's **only** skip) — implementing design §17 Z63 and
recorded by Z64.

Nothing here invokes a real Pi model (`AGENTS.md`): every workflow is a fake that records its
keywords, and the chains under test declare ``phase``/``task`` so the run branch is derived
from ``repo.branch_pattern`` instead of costing a ``git`` process.

The sections, in requirement order:

1. **branch recording** — the derived branch, the worktree fallback, the detached ``null``,
   and a malformed pattern recording ``null`` rather than guessing;
2. **selection** — the newest record for the chain *and* branch, never a sibling's, and a
   ``null``-branch record never adopting (not even for a ``null``-branch invocation);
3. **resume position** — the first row that is not ``succeeded``, attempt archival,
   ``skipped`` rows re-run, the all-``succeeded`` no-op;
4. **``--from``** — a new record alone, an adopted record with ``--resume``, an unknown id;
5. **fail-closed refusals** — no record, a drifted plan, a mismatched ``path`` input;
6. **dry-run composition** — no adoption, no record, an unknown ``--from`` still refused;
7. **artifact seeding** — a skipped ``succeeded`` ``script`` step still feeds a later token,
   and a vanished recorded path is §6's exit 4;
8. **never forwarded** — neither flag reaches a workflow's ``run()``;
9. **legacy** — one message, exit 2, nothing dispatched;
10. a seeded property run and the §17 Z64 row.
"""

from __future__ import annotations

import json
import random
import subprocess
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any, Mapping

import pytest
from typer.testing import CliRunner

from aidw import state
from aidw.chain_registry import ChainDefinition, ChainInput, StepDefinition
from aidw.cli import app
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths, toolkit_root
from aidw.workflows import chain

CHAIN = "deliver"

#: §4.1's two reserved inputs. Declaring both makes the run branch
#: ``derive_branch_name(repo.branch_pattern, phase, task)`` — no ``git`` spawn, so a test's
#: process discipline is never disturbed by the engine's own provenance lookup.
RESERVED_INPUTS: dict[str, ChainInput] = {
    "phase": ChainInput(name="phase", type="string"),
    "task": ChainInput(name="task", type="string"),
}

#: ``{phase}-{task}`` under ``TargetRepo``'s default pattern — the branch every
#: ``RESERVED_INPUTS`` invocation in this module derives.
BRANCH = "07-C6.1"


# --------------------------------------------------------------------------- #
# Fixtures and helpers — no git, no Pi, no network
# --------------------------------------------------------------------------- #


def _paths(
    tmp_path: Path, *, branch_pattern: str = "{phase}-{task}"
) -> tuple[TargetRepo, ToolkitPaths, WorkspacePaths]:
    """The three roots the engine forwards, built without a repository.

    ``state_root`` is ``<state base>/<repo slug>`` exactly as :meth:`WorkspacePaths.resolve`
    builds it, so ``<state root>/<repo-slug>/chains`` is contract §8's path.
    """
    target = tmp_path / "target"
    target.mkdir(exist_ok=True)
    workspace = WorkspacePaths(
        workspace_root=tmp_path,
        state_root=tmp_path / "state" / "owner-repo",
        repo_slug="owner-repo",
    )
    repo = TargetRepo(
        root=target,
        git_dir=target / ".git",
        common_dir=target / ".git",
        branch_pattern=branch_pattern,
    )
    return repo, ToolkitPaths.resolve(), workspace


def _chains_root(paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths]) -> Path:
    return paths[2].state_root / "chains"


def _step(step_id: str, workflow: str = "implement", **args: Any) -> StepDefinition:
    return StepDefinition(
        id=step_id,
        type="workflow",
        workflow=workflow,
        args=MappingProxyType(dict(args)),
    )


def _script_step(step_id: str, *, run: list[str] | None = None) -> StepDefinition:
    return StepDefinition(
        id=step_id,
        type="script",
        script=MappingProxyType({"run": run or ["true"], "cwd": "control_worktree"}),
    )


def _definition(
    *steps: StepDefinition, name: str = CHAIN, inputs: Mapping[str, Any] | None = None
) -> ChainDefinition:
    declared = RESERVED_INPUTS if inputs is None else inputs
    return ChainDefinition(
        name=name, inputs=MappingProxyType(dict(declared)), steps=tuple(steps)
    )


def _fake(
    calls: list[dict[str, Any]],
    *,
    codes: Mapping[str, int] | None = None,
) -> dict[str, SimpleNamespace]:
    """All five workflows as fakes that record their keywords and return a per-name code.

    ``**kwargs`` is deliberate here: it is what makes "``--resume``/``--from`` are never
    forwarded" provable — a forwarded flag would show up in the captured keywords instead of
    raising ``TypeError`` (which is the shape ``tests/test_chain_workflow.py`` pins).
    """
    codes = codes or {}

    def make(workflow: str) -> SimpleNamespace:
        def run(
            *,
            repo: Any,
            aidt: Any,
            workspace: Any,
            dry_run: bool = False,
            stream: bool = False,
            **kwargs: Any,
        ) -> int:
            calls.append(
                {
                    "workflow": workflow,
                    "repo": repo,
                    "aidt": aidt,
                    "workspace": workspace,
                    "dry_run": dry_run,
                    "stream": stream,
                    "args": dict(kwargs),
                    "keywords": set(kwargs),
                }
            )
            return codes.get(workflow, 0)

        return SimpleNamespace(run=run)

    return {name: make(name) for name in ("prompt", "implement", "review", "fix", "approve")}


def _run(
    definition: ChainDefinition,
    inputs: Mapping[str, Any],
    paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths],
    *,
    workflows: Mapping[str, Any] | None = None,
    **kwargs: Any,
) -> int:
    repo, aidt, workspace = paths
    return chain.run_chain(
        definition,
        inputs,
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        workflows={} if workflows is None else workflows,
        **kwargs,
    )


def _inputs(phase: str = "07", task: str = "C6.1") -> dict[str, Any]:
    return {"phase": phase, "task": task}


def _publish(
    paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths],
    run_id: str,
    *,
    branch: str | None,
    steps: list[state.ChainStepRow],
    inputs: Mapping[str, Any] | None = None,
    chain_name: str = CHAIN,
) -> state.ChainRecord:
    """Publish one record under a chosen id, so selection order is deterministic.

    ``create_chain_run`` mints ``<utc-stamp>-<chain>-chain`` (design §17 Z49 (b)), so two
    records created in the same second would share a directory; a selection test needs ids
    that differ.
    """
    record = state.ChainRecord(
        chain=chain_name,
        chain_run_id=run_id,
        inputs=state.published_inputs(_inputs() if inputs is None else inputs),
        branch=branch,
        steps=steps,
    )
    state.save_chain(state.chain_dir(_chains_root(paths), run_id), record)
    return record


def _records(
    paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths],
) -> list[state.ChainRecord]:
    root = _chains_root(paths)
    if not root.is_dir():
        return []
    return [
        state.load_chain(directory)
        for directory in sorted(root.iterdir())
        if (directory / "chain.json").is_file()
    ]


def _tree(root: Path) -> dict[str, bytes]:
    if not root.is_dir():
        return {}
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _row(
    step_id: str,
    type_: str = "workflow",
    workflow: str | None = "implement",
    *,
    status: str = state.PLANNED,
    **fields: Any,
) -> state.ChainStepRow:
    return state.ChainStepRow(
        id=step_id, type=type_, workflow=workflow, status=status, **fields
    )


# --------------------------------------------------------------------------- #
# 1. Branch recording (contract §9; design §17 Z63 (a))
# --------------------------------------------------------------------------- #


def test_a_chain_declaring_phase_and_task_records_the_derived_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§9: the branch is ``derive_branch_name(pattern, phase, task)``, not the worktree's.

    ``--set phase=07 --set task=C6.1`` under the default ``{phase}-{task}`` is hand-calculated
    to ``"07-C6.1"``. The worktree fallback is made to explode: a chain declaring both
    reserved inputs must never consult it (and must never pay its ``git`` process).
    """

    def forbidden(_root: Path) -> str | None:
        raise AssertionError("a declined-branch chain must not read the worktree branch")

    monkeypatch.setattr(chain.git, "current_branch", forbidden)
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    definition = _definition(_step("a"))

    assert _run(definition, _inputs(), paths, workflows=_fake(calls)) == 0

    record = _records(paths)[0]
    assert record.branch == BRANCH
    payload = json.loads(
        (state.chain_dir(_chains_root(paths), record.chain_run_id) / "chain.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["branch"] == BRANCH
    # And it round-trips through `load_chain` / `with_steps` so a save cannot drop it.
    assert state.load_chain(
        state.chain_dir(_chains_root(paths), record.chain_run_id)
    ).with_steps(record.steps).branch == BRANCH


def test_a_chain_declaring_neither_records_the_worktree_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§9's second rule: no reserved inputs ⇒ the invoking worktree's branch."""
    monkeypatch.setattr(chain.git, "current_branch", lambda _root: "42-feature")
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    definition = _definition(_step("a"), inputs={})

    assert _run(definition, {}, paths, workflows=_fake(calls)) == 0
    assert _records(paths)[0].branch == "42-feature"


def test_a_detached_invocation_records_a_null_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§9's third rule: detached ⇒ ``null``, the fail-closed value that never adopts."""
    monkeypatch.setattr(chain.git, "current_branch", lambda _root: None)
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []

    assert _run(_definition(_step("a"), inputs={}), {}, paths, workflows=_fake(calls)) == 0
    assert _records(paths)[0].branch is None


def test_a_malformed_branch_pattern_records_null_rather_than_guessing(tmp_path: Path) -> None:
    """``derive_branch_name`` → ``None`` records ``None``: provenance, never a guess (§9)."""
    paths = _paths(tmp_path, branch_pattern="oops-{")
    calls: list[dict[str, Any]] = []

    assert _run(_definition(_step("a")), _inputs(), paths, workflows=_fake(calls)) == 0
    assert _records(paths)[0].branch is None


# --------------------------------------------------------------------------- #
# 2. Selection: the newest record for chain **and** branch (contract §9, Z63 (a))
# --------------------------------------------------------------------------- #


def test_resume_adopts_the_newest_record_for_its_chain_and_branch(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Three records: ``A`` newest overall, but ``B``'s newest is what ``B`` adopts.

    Hand-calculated: the adopted record's ``a`` already succeeded, so only ``b`` is
    dispatched — whereas adopting either ``A`` record (whose ``a`` failed) would dispatch
    ``a`` first. ``A`` sorting last is what makes a chain-only match visible.
    """
    paths = _paths(tmp_path)
    _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch="07-AAAA",
        steps=[_row("a", status=state.FAILED, exit_code=1), _row("b")],
    )
    b_record = _publish(
        paths,
        "20260102T000000Z-deliver-chain",
        branch="07-C6.2",
        inputs=_inputs(task="C6.2"),
        steps=[
            _row("a", status=state.SUCCEEDED, exit_code=0),
            _row("b", "workflow", "prompt", status=state.PLANNED),
        ],
    )
    _publish(
        paths,
        "20260103T000000Z-deliver-chain",
        branch="07-AAAA",
        steps=[_row("a", status=state.FAILED, exit_code=1), _row("b")],
    )
    calls: list[dict[str, Any]] = []
    definition = _definition(_step("a"), _step("b", "prompt"))

    code = _run(
        definition, _inputs(task="C6.2"), paths, workflows=_fake(calls), resume=True
    )

    assert code == 0
    assert [call["workflow"] for call in calls] == ["prompt"]  # only `b`
    # The adoption line names the adopted run id and the rule that selected it, once.
    adoption = [line for line in capsys.readouterr().out.splitlines() if "resume" in line]
    assert len(adoption) == 1 and b_record.chain_run_id in adoption[0]


def test_a_record_with_no_branch_never_adopts_even_for_a_null_branch_invocation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§9's fail-closed clause: ``None == None`` never adopts. Exit 2, nothing dispatched.

    A detached invocation with only a ``null``-branch record is exactly the hazard Z63 (a)
    rejects a literal ``==`` for: it would adopt a sibling detached run and skip the steps
    that never ran here.
    """
    monkeypatch.setattr(chain.git, "current_branch", lambda _root: None)
    paths = _paths(tmp_path)
    _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=None,
        steps=[_row("a", status=state.SUCCEEDED, exit_code=0)],
    )
    calls: list[dict[str, Any]] = []

    code = _run(
        _definition(_step("a"), inputs={}),
        {},
        paths,
        workflows=_fake(calls),
        resume=True,
    )

    assert code == chain.EXIT_USAGE
    assert calls == []
    assert len(_records(paths)) == 1  # no new record


def test_no_matching_record_refuses_at_exit_2_and_writes_nothing(tmp_path: Path) -> None:
    """§9/§10: ``--resume`` with nothing to adopt is exit 2 before any record exists."""
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []

    code = _run(
        _definition(_step("a")), _inputs(), paths, workflows=_fake(calls), resume=True
    )

    assert code == chain.EXIT_USAGE
    assert calls == []
    assert _records(paths) == []
    assert not _chains_root(paths).exists()


# --------------------------------------------------------------------------- #
# 3. Resume position: the first row that is not `succeeded` (§9, §12)
# --------------------------------------------------------------------------- #


def test_resume_reruns_the_first_row_that_is_not_succeeded(tmp_path: Path) -> None:
    """``[a: succeeded, b: failed, c: planned]`` resumes at ``b``; ``a`` is untouched.

    The failed attempt is archived (not replaced) — §8's "a resumed chain **appends**" — and
    its sibling rows are byte-identical before and after, so a record shows what the failed
    attempt actually ran with.
    """
    paths = _paths(tmp_path)
    record = _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=[
            _row("a", status=state.SUCCEEDED, started_at="T0", ended_at="T1", exit_code=0),
            _row(
                "b",
                "workflow",
                "prompt",
                status=state.FAILED,
                started_at="T2",
                ended_at="T3",
                exit_code=1,
                args={"pr": 7},
            ),
            _row("c", status=state.PLANNED),
        ],
    )
    before = record.to_dict()["steps"]
    calls: list[dict[str, Any]] = []
    codes = {"prompt": 0, "implement": 0}
    definition = _definition(_step("a"), _step("b", "prompt"), _step("c"))

    code = _run(definition, _inputs(), paths, workflows=_fake(calls, codes=codes), resume=True)

    assert code == 0
    assert [call["workflow"] for call in calls] == ["prompt", "implement"]  # b, c

    reloaded = state.load_chain(state.chain_dir(_chains_root(paths), record.chain_run_id))
    a, b, c = reloaded.steps
    assert a.to_dict() == before[0]  # untouched: still succeeded, same timing and exit
    assert [attempt.status for attempt in b.attempts] == [state.FAILED]
    assert b.attempts[0].exit_code == 1 and b.attempts[0].args == {"pr": 7}
    assert b.attempts[0].ended_at == "T3"
    assert b.status == state.SUCCEEDED and b.exit_code == 0  # the re-run's own observation
    assert c.status == state.SUCCEEDED
    # One record, continued in the same run id — never a second one.
    assert len(_records(paths)) == 1


def test_two_resumes_in_a_row_preserve_both_attempts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§8's append-on-resume, twice: attempt 1 and attempt 2 both stay visible.

    ``utcnow_iso`` is stepped so the two attempts differ in a recorded field — two
    *identical* observations collapse by design (``merge_chain_attempts``), and this test is
    about two real dispatches, not the same one seen twice.
    """
    counter = {"n": 0}

    def stepping_stamp() -> str:
        counter["n"] += 1
        return f"2026-12-05T10:00:{counter['n']:02d}Z"

    monkeypatch.setattr(state, "utcnow_iso", stepping_stamp)
    paths = _paths(tmp_path)
    record = _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=[
            _row(
                "b",
                status=state.FAILED,
                started_at="2026-12-05T09:00:00Z",
                ended_at="2026-12-05T09:01:00Z",
                exit_code=1,
            )
        ],
    )
    calls: list[dict[str, Any]] = []
    fakes = _fake(calls, codes={"implement": 1})
    definition = _definition(_step("b"))

    assert _run(definition, _inputs(), paths, workflows=fakes, resume=True) == 1
    assert _run(definition, _inputs(), paths, workflows=fakes, resume=True) == 1

    reloaded = state.load_chain(state.chain_dir(_chains_root(paths), record.chain_run_id))
    attempts = reloaded.steps[0].attempts
    assert [attempt.started_at for attempt in attempts] == [
        "2026-12-05T09:00:00Z",
        "2026-12-05T10:00:01Z",
    ]
    assert all(attempt.exit_code == 1 and attempt.status == state.FAILED for attempt in attempts)
    # The second resume's own observation: started 10:00:03, ended 10:00:04.
    assert reloaded.steps[0].started_at == "2026-12-05T10:00:03Z"
    assert len(_records(paths)) == 1


def test_a_skipped_row_resumes_too(tmp_path: Path) -> None:
    """§9/§12: only ``succeeded`` may be skipped — a ``skipped`` row is re-run.

    A ``skipped`` row never ran (it records no artifacts and no exit), so treating it as done
    would silently drop a step the record says did not happen. Only the §12
    memoization boundary's one skip — ``--resume`` skipping ``succeeded`` rows — may skip.
    """
    paths = _paths(tmp_path)
    _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=[
            _row("a", status=state.SUCCEEDED, exit_code=0),
            _row(
                "b",
                "workflow",
                "review",
                status=state.SKIPPED,
                skip_reason="nothing published",
            ),
        ],
    )
    calls: list[dict[str, Any]] = []

    code = _run(
        _definition(_step("a"), _step("b", "review")),
        _inputs(),
        paths,
        workflows=_fake(calls),
        resume=True,
    )

    assert code == 0
    assert [call["workflow"] for call in calls] == ["review"]  # `b` re-ran, `a` skipped


def test_an_all_succeeded_record_is_an_exit_0_no_op(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """§10: every row ``succeeded`` ⇒ exit 0, the adoption line once, nothing re-dispatched.

    "Nothing re-dispatched" includes *skipped* rows: no step line is printed for a row that
    was already done, and the record on disk is byte-identical afterwards.
    """
    paths = _paths(tmp_path)
    record = _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=[_row("a", status=state.SUCCEEDED, exit_code=0)],
    )
    before = _tree(_chains_root(paths))
    calls: list[dict[str, Any]] = []

    code = _run(
        _definition(_step("a")), _inputs(), paths, workflows=_fake(calls), resume=True
    )

    assert code == 0
    assert calls == []
    assert _tree(_chains_root(paths)) == before
    out = capsys.readouterr().out
    adoption = [line for line in out.splitlines() if "resume" in line]
    assert len(adoption) == 1 and record.chain_run_id in adoption[0]
    assert "chain:  a" not in out  # no step line: nothing was re-run


# --------------------------------------------------------------------------- #
# 4. `--from`: a step id (contract §9, Z63 (b))
# --------------------------------------------------------------------------- #


def test_from_alone_starts_a_new_record_with_the_earlier_steps_planned(
    tmp_path: Path,
) -> None:
    """Hand-calculated two-step case: ``--from b`` mints a **new** record, ``a`` stays planned.

    The previous record is not adopted and not continued: it stays on disk exactly as it was
    (same id, same rows), which is what makes ``--from`` distinguishable from ``--resume``.
    """
    paths = _paths(tmp_path)
    previous = _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=[
            _row("a", status=state.FAILED, exit_code=1),
            _row("b", "workflow", "prompt", status=state.PLANNED),
        ],
    )
    previous_bytes = _tree(_chains_root(paths))
    calls: list[dict[str, Any]] = []
    definition = _definition(_step("a"), _step("b", "prompt"))

    code = _run(
        definition, _inputs(), paths, workflows=_fake(calls), from_step="b"
    )

    assert code == 0
    assert [call["workflow"] for call in calls] == ["prompt"]  # only `b`
    records = _records(paths)
    assert len(records) == 2
    newest = records[-1]
    assert newest.chain_run_id != previous.chain_run_id
    assert newest.branch == BRANCH
    a, b = newest.steps
    assert a.status == state.PLANNED and a.exit_code is None
    assert b.status == state.SUCCEEDED
    assert previous_bytes[str(Path(previous.chain_run_id, "chain.json"))] == (
        state.chain_path(state.chain_dir(_chains_root(paths), previous.chain_run_id))
    ).read_bytes()


def test_from_alone_preserves_the_previous_record_when_ids_share_a_second(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§9: a new ``--from`` record must not replace a prior record on an id collision.

    Chain ids currently contain only a UTC-second stamp. Two valid invocations can therefore
    mint the same id; the ``--from`` contract still requires the previous record to remain on
    disk and the new invocation to get its own record.
    """
    monkeypatch.setattr(state, "_stamp", lambda: "20260101T000000Z")
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    definition = _definition(_step("a"))

    assert _run(
        definition,
        _inputs(),
        paths,
        workflows=_fake(calls, codes={"implement": 1}),
    ) == 1
    first = _records(paths)
    assert len(first) == 1
    first_id = first[0].chain_run_id

    assert _run(
        definition,
        _inputs(),
        paths,
        workflows=_fake(calls),
        from_step="a",
    ) == 0

    records = _records(paths)
    assert len(records) == 2
    assert first_id in {record.chain_run_id for record in records}


def test_an_unknown_from_step_refuses_at_exit_2_before_anything_runs(tmp_path: Path) -> None:
    """§9/§10: an unknown step id is exit 2 **before any step runs**, and no record exists."""
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []

    code = _run(
        _definition(_step("a")), _inputs(), paths, workflows=_fake(calls), from_step="nope"
    )

    assert code == chain.EXIT_USAGE
    assert calls == []
    assert not _chains_root(paths).exists()


def test_from_with_resume_continues_the_adopted_record_at_the_named_step(
    tmp_path: Path,
) -> None:
    """Hand-calculated: ``[a: succeeded, b: succeeded, c: failed]`` + ``--from a --resume``.

    The named step re-runs from its beginning (taking precedence over first-not-succeeded),
    a later ``succeeded`` row is skipped per §12 (``b``), and a later non-``succeeded`` row
    runs (``c``). The run stays in the **adopted** run id — no second record.
    """
    paths = _paths(tmp_path)
    log = tmp_path / "b.log"
    log.write_text("ok", encoding="utf-8")
    record = _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=[
            _row("a", status=state.SUCCEEDED, started_at="T0", exit_code=0),
            _row(
                "b",
                "script",
                None,
                status=state.SUCCEEDED,
                exit_code=0,
                artifacts={"log": str(log)},
            ),
            _row("c", "workflow", "review", status=state.FAILED, exit_code=1),
        ],
    )
    calls: list[dict[str, Any]] = []
    definition = _definition(_step("a"), _script_step("b"), _step("c", "review"))

    code = _run(
        definition,
        _inputs(),
        paths,
        workflows=_fake(calls),
        resume=True,
        from_step="a",
    )

    assert code == 0
    # `a` re-ran (implement), `b` was skipped (script step, never spawned), `c` re-ran.
    assert [call["workflow"] for call in calls] == ["implement", "review"]
    reloaded = state.load_chain(state.chain_dir(_chains_root(paths), record.chain_run_id))
    a, b, c = reloaded.steps
    assert a.status == state.SUCCEEDED
    assert [attempt.status for attempt in a.attempts] == [state.SUCCEEDED]
    assert b.status == state.SUCCEEDED and b.artifacts == {"log": str(log)}
    assert c.status == state.SUCCEEDED
    assert len(_records(paths)) == 1


def test_from_with_resume_starts_at_the_named_step_even_when_an_earlier_one_failed(
    tmp_path: Path,
) -> None:
    """Hand-calculated two-step case: ``[a: failed, b: succeeded]`` + ``--from b --resume``.

    The named step takes precedence over the first-not-succeeded rule (which would resume at
    ``a``), so ``a`` stays ``failed`` and is **not** re-dispatched while ``b`` — already
    ``succeeded`` — is forced to run again. One record, continued in the adopted run id.
    """
    paths = _paths(tmp_path)
    record = _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=[
            _row("a", status=state.FAILED, started_at="T0", exit_code=1),
            _row("b", "workflow", "prompt", status=state.SUCCEEDED, exit_code=0),
        ],
    )
    calls: list[dict[str, Any]] = []
    definition = _definition(_step("a"), _step("b", "prompt"))

    code = _run(
        definition, _inputs(), paths, workflows=_fake(calls), resume=True, from_step="b"
    )

    assert code == 0
    assert [call["workflow"] for call in calls] == ["prompt"]  # only `b`, forced
    reloaded = state.load_chain(state.chain_dir(_chains_root(paths), record.chain_run_id))
    a, b = reloaded.steps
    assert (a.status, a.exit_code) == (state.FAILED, 1)  # untouched: never dispatched
    assert b.status == state.SUCCEEDED
    assert [attempt.status for attempt in b.attempts] == [state.SUCCEEDED]
    assert len(_records(paths)) == 1


def test_a_resume_never_mutates_the_definition_or_the_inputs(tmp_path: Path) -> None:
    """Purity: resolving and dispatching read the definition and the inputs, never write them.

    A resumed run carries the same loaded :class:`ChainDefinition` and the same resolved
    inputs mapping a fresh run does, so a mutation would leak into the caller's config model
    (and into the next invocation in the same process).
    """
    paths = _paths(tmp_path)
    _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=[
            _row("a", status=state.FAILED, exit_code=1),
            _row("b", "workflow", "prompt", status=state.PLANNED),
        ],
    )
    definition = _definition(_step("a", pr=3), _step("b", "prompt"))
    inputs = _inputs()
    before = (
        [(step.id, step.type, step.workflow, dict(step.args)) for step in definition.steps],
        dict(inputs),
        dict(definition.inputs),
    )

    code = _run(
        definition, inputs, paths, workflows=_fake([]), resume=True, from_step="a"
    )

    assert code == 0
    assert (
        [(step.id, step.type, step.workflow, dict(step.args)) for step in definition.steps],
        dict(inputs),
        dict(definition.inputs),
    ) == before


def test_from_with_resume_refuses_the_same_mismatches_as_a_plain_resume(
    tmp_path: Path,
) -> None:
    """§9: the adoption match (chain, branch, inputs, published plan) still gates ``--from``.

    ``--from`` takes precedence over the *position* rule only; it is still a ``--resume``, so
    a record whose plan drifted is the same exit-2 refusal and nothing is dispatched.
    """
    paths = _paths(tmp_path)
    _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=[_row("a", status=state.PLANNED), _row("drifted", status=state.PLANNED)],
    )
    calls: list[dict[str, Any]] = []

    code = _run(
        _definition(_step("a"), _step("b")),
        _inputs(),
        paths,
        workflows=_fake(calls),
        resume=True,
        from_step="a",
    )

    assert code == chain.EXIT_USAGE
    assert calls == []
    assert len(_records(paths)) == 1


# --------------------------------------------------------------------------- #
# 5. Fail-closed refusals (§9/§10)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "drift, reason",
    [
        ("id", "step plan"),
        ("type", "step plan"),
        ("workflow", "step plan"),
        ("count", "step plan"),
        ("inputs", "inputs"),
        ("chain", "chain"),
    ],
)
def test_a_drifted_record_is_an_exit_2_mismatch_not_a_traceback(
    drift: str, reason: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """§9/Z63 (c): chain, inputs and the published plan are part of the match; exit 2 each.

    A drifted plan must reach exit 2 here, never ``_row``'s ``ChainFieldError`` mid-loop: the
    engine refuses a record it cannot line up row for row. Nothing is dispatched and no
    record is written.
    """
    paths = _paths(tmp_path)
    rows = [_row("a", status=state.SUCCEEDED, exit_code=0), _row("b", status=state.PLANNED)]
    chain_name = CHAIN
    inputs = _inputs()
    if drift == "id":
        rows[1] = _row("renamed", status=state.PLANNED)
    elif drift == "type":
        rows[1] = _row("b", "script", None, status=state.PLANNED)
    elif drift == "workflow":
        rows[1] = _row("b", "workflow", "review", status=state.PLANNED)
    elif drift == "count":
        rows.append(_row("c", status=state.PLANNED))
    elif drift == "inputs":
        inputs = _inputs(task="C6.2")
    else:
        chain_name = "another-chain"
    _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=rows,
        inputs=inputs,
        chain_name=chain_name,
    )
    before = _tree(_chains_root(paths))
    calls: list[dict[str, Any]] = []

    code = _run(
        _definition(_step("a"), _step("b", "prompt")),
        _inputs(),
        paths,
        workflows=_fake(calls),
        resume=True,
    )

    assert code == chain.EXIT_USAGE
    assert calls == []
    assert _tree(_chains_root(paths)) == before
    captured = capsys.readouterr()
    assert "nothing was run" in captured.err
    assert reason in captured.err


def test_a_mismatched_path_input_refuses_at_exit_2(tmp_path: Path) -> None:
    """A ``path`` input is a ``Path`` at the CLI and a string in the record (Z50).

    The comparison is against the published form, so the **same** value resumes (the test
    below), while a different path — even one naming the same kind of file — is the exit-2
    mismatch. A raw ``Path``/string comparison would refuse every valid resume instead.
    """
    paths = _paths(tmp_path)
    prompt = tmp_path / "prompt.md"
    prompt.write_text("x", encoding="utf-8")
    declared = {
        **RESERVED_INPUTS,
        "prompt": ChainInput(name="prompt", type="path"),
    }
    definition = _definition(_step("a"), inputs=declared)
    _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=[_row("a", status=state.FAILED, exit_code=1)],
        inputs={"phase": "07", "task": "C6.1", "prompt": str(prompt)},
    )
    calls: list[dict[str, Any]] = []

    refused = _run(
        definition,
        {**_inputs(), "prompt": tmp_path / "other.md"},
        paths,
        workflows=_fake(calls),
        resume=True,
    )

    assert refused == chain.EXIT_USAGE
    assert calls == []

    # The published form of the same value is a valid resume (the Z50 rule).
    accepted = _run(
        definition, {**_inputs(), "prompt": prompt}, paths, workflows=_fake(calls), resume=True
    )
    assert accepted == 0  # the same published value resumes; the re-run's own code is 0
    assert len(calls) == 1


# --------------------------------------------------------------------------- #
# 6. Dry-run composition (Req 9, contract §11)
# --------------------------------------------------------------------------- #


def test_resume_dry_run_adopts_nothing_and_prints_the_plan(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``--resume --dry-run`` performs **no** adoption: the fresh plan at exit 0, nothing written."""
    paths = _paths(tmp_path)
    _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=[
            _row("a", status=state.SUCCEEDED, exit_code=0),
            _row("b", "workflow", "prompt", status=state.FAILED, exit_code=1),
        ],
    )
    before = _tree(_chains_root(paths))
    calls: list[dict[str, Any]] = []

    code = _run(
        _definition(_step("a"), _step("b", "prompt")),
        _inputs(),
        paths,
        workflows=_fake(calls),
        resume=True,
        dry_run=True,
    )

    assert code == 0
    assert calls == []
    assert _tree(_chains_root(paths)) == before  # existing record untouched, none created
    out = capsys.readouterr().out
    assert "chain:  plan  a" in out and "chain:  plan  b" in out
    assert "resume" not in out  # no adoption line: a plan adopts nothing


def test_from_an_unknown_step_dry_run_refuses_before_the_plan(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Unknown ``--from`` id under ``--dry-run`` is still exit 2 — validation is not gated."""
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []

    code = _run(
        _definition(_step("a")),
        _inputs(),
        paths,
        workflows=_fake(calls),
        from_step="nope",
        dry_run=True,
    )

    assert code == chain.EXIT_USAGE
    assert calls == []
    assert not _chains_root(paths).exists()
    captured = capsys.readouterr()
    assert "plan" not in captured.out
    assert "`--from nope`" in captured.err


def test_from_a_known_step_dry_run_prints_the_plan_and_starts_no_record(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A known id under ``--dry-run``: the plan prints, nothing is written or started."""
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []

    code = _run(
        _definition(_step("a"), _step("b", "prompt")),
        _inputs(),
        paths,
        workflows=_fake(calls),
        from_step="b",
        dry_run=True,
    )

    assert code == 0
    assert calls == []
    assert not _chains_root(paths).exists()
    out = capsys.readouterr().out
    assert "chain:  plan  a" in out and "chain:  plan  b" in out


# --------------------------------------------------------------------------- #
# 7. Artifact seeding (contract §6/§9, Z63's middle note)
# --------------------------------------------------------------------------- #


def test_a_skipped_succeeded_script_step_still_seeds_its_recorded_artifacts(
    tmp_path: Path,
) -> None:
    """§6/§9: the recorded artifacts are the only source for a later `<step>.output.<key>`.

    Without the seed, resuming past a ``succeeded`` ``script`` step leaves every later token
    with "has recorded no artifacts in this run" (exit 4) even though the step succeeded. The
    recorded path — not a re-derivation — is what resolves here.
    """
    paths = _paths(tmp_path)
    log = tmp_path / "setup.log"
    log.write_text("ok", encoding="utf-8")
    _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=[
            _row(
                "setup",
                "script",
                None,
                status=state.SUCCEEDED,
                exit_code=0,
                artifacts={"log": str(log)},
            ),
            _row("build", status=state.PLANNED),
        ],
    )
    calls: list[dict[str, Any]] = []
    definition = _definition(
        _script_step("setup"), _step("build", "implement", log="setup.output.log")
    )

    code = _run(definition, _inputs(), paths, workflows=_fake(calls), resume=True)

    assert code == 0
    assert len(calls) == 1 and calls[0]["workflow"] == "implement"
    assert calls[0]["args"]["log"] == log  # the recorded path, not a recomputed one


def test_a_recorded_artifact_that_vanished_is_exit_4(tmp_path: Path) -> None:
    """§6's re-evaluation: a seeded path is still checked with ``Path.exists()``.

    Seeding is not trusting. The recorded path is gone, so the chain stops at exit 4 naming
    it — never a silent path and never a fabricated "it worked before".
    """
    paths = _paths(tmp_path)
    log = tmp_path / "setup.log"
    log.write_text("ok", encoding="utf-8")
    _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=[
            _row(
                "setup",
                "script",
                None,
                status=state.SUCCEEDED,
                exit_code=0,
                artifacts={"log": str(log)},
            ),
            _row("build", status=state.PLANNED),
        ],
    )
    log.unlink()
    calls: list[dict[str, Any]] = []
    definition = _definition(
        _script_step("setup"), _step("build", "implement", log="setup.output.log")
    )

    code = _run(definition, _inputs(), paths, workflows=_fake(calls), resume=True)

    assert code == chain.EXIT_REFUSED
    assert calls == []


# --------------------------------------------------------------------------- #
# 8. The flags are never forwarded into a workflow (contract §9, H13)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("flag", ["resume", "from_step"])
def test_the_resume_flags_are_never_forwarded_into_a_workflow(
    flag: str, tmp_path: Path
) -> None:
    """§9/H13: a resumed or ``--from``-started step begins a **fresh** workflow run.

    The fake's ``run()`` accepts ``**kwargs``, so a forwarded flag would be *captured* rather
    than raising: neither keyword may appear, and no ``from_stage``/``resume`` spelling of the
    stage-level pair may either. Stage-level recovery stays the workflow's own flags.
    """
    paths = _paths(tmp_path)
    _publish(
        paths,
        "20260101T000000Z-deliver-chain",
        branch=BRANCH,
        steps=[_row("a", status=state.FAILED, exit_code=1)],
    )
    calls: list[dict[str, Any]] = []
    kwargs = {"resume": True} if flag == "resume" else {"from_step": "a"}

    code = _run(
        _definition(_step("a")), _inputs(), paths, workflows=_fake(calls), **kwargs
    )

    assert code == 0
    assert len(calls) == 1
    assert calls[0]["keywords"] <= {"pr"}  # nothing engine- or resume-supplied leaked in
    assert not ({"resume", "from_step", "from_stage"} & calls[0]["keywords"])
    assert calls[0]["dry_run"] is False


# --------------------------------------------------------------------------- #
# 9. Legacy chains (contract §9, H13; C7.1 deletes them, not this refusal)
# --------------------------------------------------------------------------- #


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    return path


@pytest.mark.parametrize("argv", [["--resume"], ["--from", "implement"]])
def test_a_legacy_chain_refuses_resume_and_from_at_exit_2(
    argv: list[str], tmp_path: Path
) -> None:
    """§9/§10: a legacy chain has no chain record — one message, exit 2, nothing dispatched.

    The refusal sits in ``aidw/cli.py`` beside the existing ``--set`` one, so it precedes the
    legacy dispatch: C7.1 must delete the dispatch, never this refusal, and nothing is
    forwarded into the workflow the legacy chain would have run.
    """
    target = _init_repo(tmp_path / "target")
    runner = CliRunner()

    result = runner.invoke(
        app, ["--repo", str(target), "run", "task-to-pr", *argv, "07", "C6", "C6.1"]
    )

    assert result.exit_code == 2, result.output
    assert argv[0] in result.stderr  # the flag the operator actually passed
    assert "legacy chain" in result.stderr and "nothing was run" in result.stderr
    state_root = WorkspacePaths.resolve(TargetRepo.resolve(target)).state_root
    assert list(state_root.rglob("chains")) == []


def test_the_legacy_resume_refusal_is_silent_when_neither_flag_is_given() -> None:
    """The same convention as ``legacy_flag_refusal``: no flag, nothing to refuse."""
    assert chain.legacy_resume_refusal("task-to-pr", resume=False, from_step=None) is None
    assert (
        chain.legacy_resume_refusal("task-to-pr", resume=True, from_step=None)
        == chain.EXIT_USAGE
    )
    assert (
        chain.legacy_resume_refusal("task-to-pr", resume=False, from_step="a")
        == chain.EXIT_USAGE
    )


# --------------------------------------------------------------------------- #
# The real CLI pair (Done when): fail, resume, then `--from` a later step
# --------------------------------------------------------------------------- #


CHAINS_CONFIG = """\
schema_version: 2
chains:
  deliver:
    inputs:
      phase:
        type: string
      task:
        type: string
    steps:
      - id: author
        workflow: implement
      - id: check
        workflow: review
      - id: fix
        workflow: fix
"""


def test_the_cli_end_to_end_fail_resume_and_from_pair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Done when: run fails, ``--resume`` re-runs only that step and appends, ``--from`` starts new.

    Hand-calculated over ``author → check → fix``: ``review`` fails once, then succeeds. So
    run 1 = ``[author: succeeded, check: failed, fix: planned]``; the resume dispatches
    ``check`` only (``author`` is skipped, its row untouched) and lands ``[succeeded, succeeded,
    succeeded]`` with the failed attempt still recorded; ``--from fix`` then mints a **new**
    record whose ``author``/``check`` stay ``planned`` and whose ``fix`` ran.
    """
    target = _init_repo(tmp_path / "target")
    (target / "aidw").mkdir()
    (target / "aidw" / "config.yaml").write_text(CHAINS_CONFIG, encoding="utf-8")
    # The dispatches this scenario must produce, in order: author, check (fails), the
    # resumed check (succeeds), fix, then the `--from fix` dispatch.
    codes = [0, 1, 0, 0, 0]
    calls: list[str] = []

    def run(
        *,
        repo: Any,
        aidt: Any,
        workspace: Any,
        dry_run: bool = False,
        stream: bool = False,
        **kwargs: Any,
    ) -> int:
        index = len(calls)
        calls.append(f"call-{index}")
        return codes[index] if index < len(codes) else 0

    monkeypatch.setattr(
        chain,
        "WORKFLOWS",
        MappingProxyType(
            {name: SimpleNamespace(run=run) for name in ("prompt", "implement", "review", "fix", "approve")}
        ),
    )
    # The chain-run id is `<utc-stamp>-<chain>-chain` (design §17 Z49 (b)); invocations inside
    # one second would share a directory, so the stamp is stepped to make "a new record" a real
    # second record rather than a same-id overwrite. One stamp per `create_chain_run`.
    stamps = iter(["20260101T000000Z", "20260102T000000Z", "20260103T000000Z"])
    monkeypatch.setattr(state, "_stamp", lambda: next(stamps))
    runner = CliRunner()
    base = ["--repo", str(target), "run", "deliver", "--set", "phase=07", "--set", "task=C6.1"]

    first = runner.invoke(app, base)
    assert first.exit_code == 1, first.output
    state_root = WorkspacePaths.resolve(TargetRepo.resolve(target)).state_root
    records = sorted((state_root / "chains").glob("*/chain.json"))
    assert len(records) == 1
    record = state.load_chain(records[0].parent)
    assert [row.status for row in record.steps] == [
        state.SUCCEEDED,
        state.FAILED,
        state.PLANNED,
    ]
    assert record.branch == BRANCH
    author_before = record.steps[0].to_dict()

    resumed = runner.invoke(app, [*base, "--resume"])
    assert resumed.exit_code == 0, resumed.output
    record = state.load_chain(records[0].parent)
    assert len(sorted((state_root / "chains").glob("*/chain.json"))) == 1  # same run id
    author, check, fix = record.steps
    assert author.to_dict() == author_before  # skipped, untouched
    assert [attempt.status for attempt in check.attempts] == [state.FAILED]
    assert (check.status, fix.status) == (state.SUCCEEDED, state.SUCCEEDED)
    assert record.chain_run_id in resumed.stdout

    started = runner.invoke(app, [*base, "--from", "fix"])
    assert started.exit_code == 0, started.output
    all_records = sorted((state_root / "chains").glob("*/chain.json"))
    assert len(all_records) == 2
    newest = state.load_chain(all_records[-1].parent)
    assert [row.status for row in newest.steps] == [
        state.PLANNED,
        state.PLANNED,
        state.SUCCEEDED,
    ]


# --------------------------------------------------------------------------- #
# Seeded property / metamorphic run
# --------------------------------------------------------------------------- #

#: Pinned ``seed`` + ``numRuns`` (no ``hypothesis`` in this repo: pytest only). The sample
#: *is* the seed, so a failure reproduces exactly and there is no shrinking to hide behind.
CHAIN_RESUME_PROPERTY_SEED = 20261218
CHAIN_RESUME_PROPERTY_RUNS = 20

_PROPERTY_STATUSES = (
    state.PLANNED,
    state.RUNNING,
    state.SUCCEEDED,
    state.FAILED,
    state.SKIPPED,
)
_PROPERTY_WORKFLOWS = ("prompt", "implement", "review", "fix", "approve")


def _record(
    steps: list[state.ChainStepRow],
    *,
    chain_name: str = CHAIN,
    inputs: Mapping[str, Any] | None = None,
    branch: str | None = BRANCH,
) -> state.ChainRecord:
    return state.ChainRecord(
        chain=chain_name,
        chain_run_id="20260101T000000Z-deliver-chain",
        inputs=state.published_inputs(_inputs() if inputs is None else inputs),
        branch=branch,
        steps=steps,
    )


def test_chain_resume_property() -> None:
    """Seeded property run (``seed``/``numRuns`` pinned above) over generated resume inputs.

    Invariants for every sample: ``first_not_succeeded`` agrees with a hand-scan of the
    statuses (and answers ``None`` exactly when every row is ``succeeded``); the adoption
    match is clean for the identical plan and names a cause for **every** single-field drift;
    ``recorded_artifacts`` maps exactly the rows carrying a map (to ``Path``s) and nothing
    else; a ``null`` branch never matches; and all four helpers are pure — the record, the
    plans and the inputs are byte-identical after being asked.
    """
    rng = random.Random(CHAIN_RESUME_PROPERTY_SEED)

    for case in range(CHAIN_RESUME_PROPERTY_RUNS):
        statuses = [
            rng.choice(_PROPERTY_STATUSES) for _ in range(rng.randint(0, 4))
        ]
        rows: list[state.ChainStepRow] = []
        for index, status in enumerate(statuses):
            artifacts = None
            if rng.random() < 0.4:
                artifacts = {f"out{index}": str(Path("/tmp") / f"s{index}.log")}
            rows.append(
                state.ChainStepRow(
                    id=f"s{index}",
                    type="script" if artifacts is not None else "workflow",
                    workflow=None if artifacts is not None else rng.choice(_PROPERTY_WORKFLOWS),
                    status=status,
                    artifacts=artifacts,
                )
            )
        record = _record(rows)
        plans = [
            state.ChainStepPlan(id=row.id, type=row.type, workflow=row.workflow)
            for row in rows
        ]
        inputs = _inputs()
        snapshot = (record.to_dict(), list(plans), dict(inputs))

        # 1. The resume position is the first non-`succeeded` row, or none at all.
        expected = next(
            (index for index, status in enumerate(statuses) if status != state.SUCCEEDED),
            None,
        )
        assert chain.first_not_succeeded(record) == expected, case

        # 2. The match is clean for the identical plan and names a cause for any drift.
        assert chain.resume_mismatch(record, CHAIN, plans, inputs) is None, case
        if rows:
            for drift in ("id", "type", "workflow", "count"):
                drifted = state.ChainRecord.from_dict(record.to_dict())
                if drift == "id":
                    drifted.steps[0].id = "renamed"
                elif drift == "type":
                    drifted.steps[0].type = (
                        "script" if drifted.steps[0].type != "script" else "gate"
                    )
                elif drift == "workflow":
                    drifted.steps[0].workflow = (
                        "fix" if drifted.steps[0].workflow != "fix" else "review"
                    )
                else:
                    drifted.steps.append(state.ChainStepRow(id="extra", type="gate"))
                assert chain.resume_mismatch(drifted, CHAIN, plans, inputs) is not None, case
        assert chain.resume_mismatch(record, CHAIN, plans, {"phase": "99"}) is not None, case
        assert chain.resume_mismatch(record, "another", plans, inputs) is not None, case

        # 3. Artifact seeding covers exactly the rows carrying a map, typed as `Path`.
        seeded = chain.recorded_artifacts(record)
        assert set(seeded) == {row.id for row in rows if row.artifacts is not None}, case
        for name, path in seeded.items():
            assert all(isinstance(value, Path) for value in path.values()), name

        # 4. A `null`-branch record never matches — not even a `null` branch.
        assert state.latest_chain_for_branch(
            Path("/nonexistent-chains"), CHAIN, None
        ) is None, case

        # 5. Purity: nothing the helpers read was mutated by reading it.
        assert (record.to_dict(), list(plans), dict(inputs)) == snapshot, case


# --------------------------------------------------------------------------- #
# The §17 row that records the resume choices
# --------------------------------------------------------------------------- #


def test_the_section_17_row_records_the_resume_choices() -> None:
    """Req 1–9: the branch key, the selection, ``--from``/record, the match and the skip rule.

    §9 fixes *what* a resume does and leaves the mechanisms to this task, so the §17 Z64 row
    is the only place the chosen spellings live — a rename (``branch``, ``from_step``, the
    lookup, the archive call) is visible here rather than silently matching itself in the
    dataclasses.
    """
    design = (toolkit_root() / "design.md").read_text(encoding="utf-8")
    decisions = design[
        design.index("## 17. Resolved decisions") : design.index("## 18. Risks")
    ]
    rows = [
        line
        for line in decisions.splitlines()
        if line.startswith("| Z64 |") and "07-C6.1" in line
    ]
    assert len(rows) == 1, f"expected exactly one 07-C6.1 implementation row, found {len(rows)}"
    row = rows[0]

    for phrase in (
        "`branch`",
        "latest_chain_for_branch",
        "resume_mismatch",
        "from_step",
        "archive_attempt",
        "recorded_artifacts",
        "legacy_resume_refusal",
        "null",
        "succeeded",
        "tests/test_chain_resume.py",
    ):
        assert phrase in row, phrase
