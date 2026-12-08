"""Contract tests for the chain record artifact (07-C4.1, ``docs/specs/chain-contract.md`` §8).

These tests are the executable specification of the chain-record half of
:mod:`aidw.state`, one test per rule the task prompt's requirements 1–8 state, against
docs/specs/05-run-state.md §§9.1, 9.2, 9.4, docs/specs/04-workflows.md §8.6 and §17 Z49/Z50:

- :func:`aidw.state.create_chain_run` writes
  ``<chains root>/<chain-run-id>/chain.json`` before the first step, carrying the schema
  version, the chain name, the chain run id (equal to the directory name), the resolved
  inputs and one ``planned`` row per step with its ``id``, ``type``, the declared workflow
  name (§3.1 — ``None`` on a ``gate``/``script`` row) and every dispatch-only field at its
  ``None`` pre-dispatch value (§5.2: ``args`` resolve at dispatch, the workflow name does
  not);
- :func:`aidw.state.save_chain` transitions one row ``planned`` → ``running`` →
  ``succeeded`` under the colocated lock, records the resolved ``args`` on that row, and
  touches no other row;
- a ``running`` row left by a killed process loads as ``running`` and is **not** success,
  and a re-publish from a stale copy appends to the attempt history instead of replacing it;
- :func:`aidw.state.load_chain` round-trips, loads a partial record with ``None``
  defaults, and refuses a schema-version mismatch (``!=``) on the record's **own**
  constant — the run record and the chain record move independently;
- :func:`aidw.state.planned_chain_run` is ``create_chain_run``'s exact signature, returns
  the record under :data:`aidw.state.PLANNED_CHAIN_RUN_ID`, and writes nothing;
- ``save_chain`` never mutates its argument, and neither an unreadable record nor another
  chain run's directory is ever published over.

The hand-calculated example (:func:`test_create_chain_run_writes_the_record_before_the_first_step`)
pins the persisted key set exactly: the five top-level keys §8 names, and the twelve row keys
— §8's ten plus §3.1's declared workflow and the additive ``attempts`` history.
"""

from __future__ import annotations

import fcntl
import json
import os
import random
import re
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from aidw import state
from aidw.paths import toolkit_root
from aidw.state import (
    CHAIN_FILENAME,
    CHAIN_LOCK_FILENAME,
    CHAIN_SCHEMA_VERSION,
    FAILED,
    PLANNED,
    PLANNED_CHAIN_RUN_ID,
    RUNNING,
    SKIPPED,
    SUCCEEDED,
    ChainRecord,
    ChainStepAttempt,
    ChainStepPlan,
    ChainStepRow,
    chain_dir,
    chain_lock_path,
    chain_path,
    create_chain_run,
    latest_chain_for_branch,
    list_chains,
    load_chain,
    merge_chain_attempts,
    merge_chain_steps,
    planned_chain_run,
    save_chain,
)

#: The five keys the contract's record carries at the top level (§8: the schema version, the
#: chain name, the chain run id, the resolved inputs, one row per step), plus C6.1's additive
#: ``branch`` — the run branch ``--resume`` selects on, a key §8 does not name, added at the
#: same ``schema_version`` (contract §9, docs/specs/08-decisions.md §17 Z63 (a)).
TOP_LEVEL_KEYS = {"schema_version", "chain", "chain_run_id", "branch", "inputs", "steps"}

#: §8's ten row fields, plus §3.1's declared workflow name and the additive attempt history.
ROW_KEYS = {
    "id",
    "type",
    "workflow",
    "status",
    "started_at",
    "ended_at",
    "exit_code",
    "run_id",
    "args",
    "gate",
    "skip_reason",
    "artifacts",
    "attempts",
}

#: One attempt's observable half — the row's non-identity fields.
ATTEMPT_KEYS = {
    "status",
    "started_at",
    "ended_at",
    "exit_code",
    "run_id",
    "args",
    "gate",
    "skip_reason",
}

#: The two-step chain the hand-calculated example uses: one ``workflow`` step (which must
#: carry its declared workflow name from the start) and one ``gate`` step (which must not).
TASK_TO_PR_STEPS = (
    ChainStepPlan(id="implement", type="workflow", workflow="implement"),
    ChainStepPlan(id="merge-check", type="gate"),
)

TASK_TO_PR_INPUTS: dict[str, Any] = {
    "task_prompt": "docs/task-prompts/07-C4.1-prompt.md",
    "pr": 42,
}


def _chains_root(tmp_path: Path) -> Path:
    """The chains root, spelled as §8 does: ``<state root>/<repo-slug>/chains``."""
    return tmp_path / "state" / "owner-repo" / "chains"


def _create(
    tmp_path: Path,
    *,
    chain: str = "task-to-pr",
    inputs: dict[str, Any] | None = None,
    steps: tuple[ChainStepPlan, ...] = TASK_TO_PR_STEPS,
    root: Path | None = None,
    branch: str | None = None,
) -> tuple[Path, ChainRecord]:
    chains_root = _chains_root(tmp_path) if root is None else root
    record = create_chain_run(
        chains_root,
        chain,
        TASK_TO_PR_INPUTS if inputs is None else inputs,
        steps,
        branch=branch,
    )
    return chains_root, record


def _publish(
    chains_root: Path,
    chain_run_id: str,
    *,
    chain: str = "task-to-pr",
    branch: str | None = None,
) -> ChainRecord:
    """Publish one record under a chosen id, so the lookup's sort order is deterministic.

    ``create_chain_run`` mints ``<utc-stamp>-<chain>-chain`` (Z49 (b)), so two records created
    in the same second would share a directory; a selection test needs ids that differ.
    """
    record = ChainRecord(chain=chain, chain_run_id=chain_run_id, branch=branch)
    save_chain(chain_dir(chains_root, chain_run_id), record)
    return record


def _payload(directory: Path) -> dict[str, Any]:
    return json.loads(chain_path(directory).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# create_chain_run: the hand-calculated example
# --------------------------------------------------------------------------- #


def test_create_chain_run_writes_the_record_before_the_first_step(tmp_path: Path) -> None:
    """Req 1/2: the exact persisted field set of a chain named ``task-to-pr``.

    Hand-calculated from ``docs/specs/chain-contract.md`` §8 and §3.1: two steps, two resolved
    inputs, one ``chain.json`` at ``<chains root>/<chain-run-id>/``, each row carrying its
    ``id``/``type``/status, the **declared workflow name** on the ``workflow`` row and
    ``None`` on the ``gate`` row, and every dispatch-only field still unset — ``args``
    included, because §5.2 resolves a step's args only at dispatch.
    """
    chains_root, record = _create(tmp_path)
    directory = chain_dir(chains_root, record.chain_run_id)

    assert chain_path(directory) == directory / CHAIN_FILENAME == directory / "chain.json"
    payload = _payload(directory)

    # The top level: §8's five keys, no more, no fewer.
    assert set(payload) == TOP_LEVEL_KEYS
    assert payload["schema_version"] == CHAIN_SCHEMA_VERSION
    assert payload["chain"] == "task-to-pr"
    assert payload["chain_run_id"] == record.chain_run_id == directory.name
    assert payload["inputs"] == TASK_TO_PR_INPUTS
    # C6.1's additive key: a caller that names no branch records the fail-closed `null`
    # (contract §9 — a record with no branch never adopts).
    assert payload["branch"] is None and record.branch is None

    # One planned row per step, in declared order.
    assert [row["id"] for row in payload["steps"]] == ["implement", "merge-check"]
    for plan, row in zip(TASK_TO_PR_STEPS, payload["steps"], strict=True):
        assert set(row) == ROW_KEYS
        assert row["id"] == plan.id
        assert row["type"] == plan.type
        assert row["workflow"] == plan.workflow  # §3.1's declared name, or None
        assert row["status"] == PLANNED
        assert row["started_at"] is None and row["ended_at"] is None
        assert row["exit_code"] is None
        assert row["run_id"] is None
        assert row["args"] is None  # §5.2: resolved only at dispatch
        assert row["gate"] is None and row["skip_reason"] is None
        assert row["artifacts"] is None  # C5.2's additive script-output seat
        assert row["attempts"] == []

    # The declared workflow name is recorded from the chain definition, not deferred to
    # dispatch — and a gate step has no workflow to declare.
    assert payload["steps"][0]["workflow"] == "implement"
    assert payload["steps"][1]["workflow"] is None

    # Nothing else lives in the chain run directory: the record, its colocated lock, and no
    # leftover temp file from the atomic publish.
    assert sorted(path.name for path in directory.iterdir()) == [
        "chain.json",
        "chain.json.lock",
    ]


def test_non_workflow_rows_have_no_declared_workflow_name_even_if_descriptor_has_one(
    tmp_path: Path,
) -> None:
    """The §3.1 row field is meaningful only for ``workflow`` steps.

    ``create_chain_run`` consumes plain descriptors rather than the registry's validated
    definitions, so the persisted contract must not leak a stale workflow name onto a
    ``gate`` or ``script`` row.  Those rows reserve the field as ``null`` until their later
    step-type tasks add their own target-name seats.
    """
    chains_root = _chains_root(tmp_path)
    record = create_chain_run(
        chains_root,
        "task-to-pr",
        {},
        (
            ChainStepPlan(id="approval", type="gate", workflow="implement"),
            ChainStepPlan(id="setup", type="script", workflow="review"),
        ),
    )

    loaded = load_chain(chain_dir(chains_root, record.chain_run_id))
    assert [row.workflow for row in loaded.steps] == [None, None]


def test_the_chain_run_id_keeps_the_utc_stamp_first_and_is_the_directory_name(
    tmp_path: Path,
) -> None:
    """Z49 (b): ``new_run_id(chain, "chain")``, carried inside the payload too.

    The leading ``<utc-stamp>`` is what makes directory sort order chronological for C6.1's
    newest-record selection, so it is asserted rather than assumed; the id is also asserted
    against the payload, because a record identified only by its path cannot be handed to
    ``--resume`` as evidence.
    """
    chains_root, record = _create(tmp_path)

    assert re.fullmatch(r"\d{8}T\d{6}Z-task-to-pr-chain", record.chain_run_id)
    # Lexicographic order is chronological: an older stamp still sorts before it.
    assert "20200101T000000Z-task-to-pr-chain" < record.chain_run_id
    assert _payload(chain_dir(chains_root, record.chain_run_id))["chain_run_id"] == (
        record.chain_run_id
    )


def test_a_second_chain_run_in_the_same_second_gets_its_own_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Design §17 Z65: a same-second collision suffixes the id instead of sharing a record.

    The id's leading ``<utc-stamp>`` is second-resolution (Z49 (b)), and a shared directory is
    not a harmless merge: ``save_chain`` accepts a record whose ``chain_run_id`` matches the
    one on disk, so the second ``--from`` run would publish over the first, breaking contract
    §9's "the previous record stays on disk, uncontinued". The suffix is zero-padded because
    the newest-record selection reads the last directory in sort order.
    """
    monkeypatch.setattr(state, "_stamp", lambda: "20260101T000000Z")
    chains_root, first = _create(tmp_path, branch="07-C6.1")
    _, second = _create(tmp_path, root=chains_root, branch="07-C6.1")

    assert first.chain_run_id == "20260101T000000Z-task-to-pr-chain"
    assert second.chain_run_id == "20260101T000000Z-task-to-pr-chain-002"
    # Both records survive, and lexical order stays chronological within the one second, so
    # the newest-record selection picks the run that was actually started last.
    assert [record.chain_run_id for record in list_chains(chains_root)] == [
        first.chain_run_id,
        second.chain_run_id,
    ]
    assert latest_chain_for_branch(chains_root, "task-to-pr", "07-C6.1") == second
    for record in (first, second):
        assert load_chain(chain_dir(chains_root, record.chain_run_id)) == record


def test_a_path_input_is_recorded_as_the_string_it_named(tmp_path: Path) -> None:
    """A ``path`` chain input resolves to a ``Path`` (Z46 (a)) and the record stores its string.

    The record is JSON, so publishing a ``Path`` would raise; converting it keeps the file
    writable *and* keeps ``record.inputs`` equal to what ``load_chain`` reads back, so a
    resumed chain and its record can never disagree about the path they ran with.
    """
    prompt = tmp_path / "docs" / "task-prompts" / "07-C4.1-prompt.md"
    supplied: dict[str, Any] = {"task_prompt": prompt, "pr": 42}
    chains_root, record = _create(tmp_path, inputs=supplied)

    assert record.inputs == {"task_prompt": str(prompt), "pr": 42}
    assert _payload(chain_dir(chains_root, record.chain_run_id))["inputs"] == record.inputs
    assert load_chain(chain_dir(chains_root, record.chain_run_id)) == record

    # Not aliased: mutating the caller's mapping after the fact cannot change the record.
    supplied["pr"] = 7
    assert record.inputs["pr"] == 42


# --------------------------------------------------------------------------- #
# The run branch and the newest-record lookup (contract §9, docs/specs/08-decisions.md §17 Z63 (a))
# --------------------------------------------------------------------------- #


def test_the_branch_key_is_additive_and_survives_with_steps(tmp_path: Path) -> None:
    """§9/Z63 (a): ``branch`` is recorded once, round-trips, and ``with_steps`` keeps it.

    ``with_steps`` rebuilds the record **field by field**, and ``save_chain`` publishes its
    result — so a rebuild that forgot ``branch`` would drop the key on the very next save and
    quietly make the record unresumable (``null`` never adopts). Hand-checked: the key is
    the sixth top-level key at the record's existing ``schema_version``, so no version bump.
    """
    chains_root, record = _create(tmp_path, branch="07-C6.1")
    directory = chain_dir(chains_root, record.chain_run_id)

    assert record.branch == "07-C6.1"
    assert _payload(directory)["branch"] == "07-C6.1"
    assert _payload(directory)["schema_version"] == CHAIN_SCHEMA_VERSION
    assert load_chain(directory).branch == "07-C6.1"

    rebuilt = record.with_steps(record.steps)
    assert rebuilt.branch == "07-C6.1"
    assert rebuilt.to_dict() == record.to_dict()
    save_chain(directory, rebuilt)
    assert _payload(directory)["branch"] == "07-C6.1"

    # A record written before the key existed loads with the fail-closed `null`, and a
    # hand-edited non-string is refused rather than half-read.
    legacy = _chains_root(tmp_path) / "20260101T000000Z-legacy-chain"
    legacy.mkdir(parents=True)
    payload = {
        "schema_version": CHAIN_SCHEMA_VERSION,
        "chain": "legacy",
        "chain_run_id": legacy.name,
        "steps": [],
    }
    chain_path(legacy).write_text(json.dumps(payload), encoding="utf-8")
    assert load_chain(legacy).branch is None

    payload["branch"] = 7
    chain_path(legacy).write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="'branch' must be a string or null"):
        load_chain(legacy)


def test_the_newest_record_lookup_is_branch_scoped_and_null_never_matches(
    tmp_path: Path,
) -> None:
    """§9/Z63 (a): last match in directory order, on chain **and** branch; ``null`` never.

    Every worktree of a repository shares one chains root, so a chain-only match could adopt
    a sibling worktree's run. The hand-calculated sample has two ``B`` records (the later wins),
    one ``A``, one ``null``-branch record that sorts **last** and must still never be adopted,
    and one ``B`` record of another chain.
    """
    chains_root = _chains_root(tmp_path)
    older_a = _publish(chains_root, "20260101T000000Z-task-to-pr-chain", branch="A")
    older_b = _publish(chains_root, "20260102T000000Z-task-to-pr-chain", branch="B")
    newest_b = _publish(chains_root, "20260103T000000Z-task-to-pr-chain", branch="B")
    other_chain = _publish(
        chains_root, "20260104T000000Z-other-chain", chain="other", branch="B"
    )
    detached = _publish(chains_root, "20260105T000000Z-task-to-pr-chain")

    assert latest_chain_for_branch(chains_root, "task-to-pr", "B") == newest_b
    assert latest_chain_for_branch(chains_root, "task-to-pr", "A") == older_a
    assert latest_chain_for_branch(chains_root, "other", "B") == other_chain
    assert latest_chain_for_branch(chains_root, "task-to-pr", "C") is None
    # `null` never adopts — including for a `null`-branch invocation (§9's fail-closed
    # clause; plain `==` would let `None == None` adopt the detached sibling's run).
    assert detached.branch is None
    assert latest_chain_for_branch(chains_root, "task-to-pr", None) is None
    assert latest_chain_for_branch(chains_root, "task-to-pr", "A") == older_a


def test_the_lookup_skips_unreadable_records_and_an_absent_root(tmp_path: Path) -> None:
    """One torn record must not make every other run unresumable, and no tree is no match.

    ``list_runs``' rule, and never a raise: the caller's fail-closed answer is "no record",
    which is a clean exit 2 rather than a traceback outside §10's closed set.
    """
    chains_root = _chains_root(tmp_path)

    assert list_chains(chains_root) == []
    assert latest_chain_for_branch(chains_root, "task-to-pr", "A") is None

    good = _publish(chains_root, "20260101T000000Z-task-to-pr-chain", branch="A")
    torn = chains_root / "20260102T000000Z-task-to-pr-chain"
    torn.mkdir()
    chain_path(torn).write_text("{not json", encoding="utf-8")

    assert good in list_chains(chains_root)
    assert len(list_chains(chains_root)) == 1
    assert latest_chain_for_branch(chains_root, "task-to-pr", "A") == good


# --------------------------------------------------------------------------- #
# save_chain: one row at a time, under the colocated lock
# --------------------------------------------------------------------------- #


def test_save_chain_transitions_one_row_and_records_the_resolved_args(tmp_path: Path) -> None:
    """Req 3: ``planned`` → ``running`` → ``succeeded``, one row, resolved ``args``.

    The row's dispatch-only fields are the dispatch side's to write (C4.2); ``save_chain``
    publishes them and touches nothing else — the sibling row stays byte-identical, which is
    what makes a killed process's record accurate.
    """
    chains_root, record = _create(tmp_path)
    directory = chain_dir(chains_root, record.chain_run_id)
    others_before = {
        row["id"]: row for row in _payload(directory)["steps"] if row["id"] != "implement"
    }

    row = record.step("implement")
    assert row is not None
    row.status = RUNNING
    row.started_at = "2026-12-14T10:00:00Z"
    save_chain(directory, record)

    running = load_chain(directory).step("implement")
    assert running is not None
    assert running.status == RUNNING
    assert running.started_at == "2026-12-14T10:00:00Z"
    assert running.succeeded is False
    assert running.args is None  # still no resolved args: nothing was dispatched to record

    row.status = SUCCEEDED
    row.ended_at = "2026-12-14T10:05:00Z"
    row.exit_code = 0
    row.run_id = "20261214T100000Z-07-C4.1-implement"
    row.args = {"task_prompt": "docs/task-prompts/07-C4.1-prompt.md", "pr": 42}
    save_chain(directory, record)

    loaded = load_chain(directory)
    done = loaded.step("implement")
    assert done is not None
    assert done.status == SUCCEEDED and done.succeeded is True
    assert done.ended_at == "2026-12-14T10:05:00Z"
    assert done.exit_code == 0
    assert done.run_id == "20261214T100000Z-07-C4.1-implement"
    assert done.args == {"task_prompt": "docs/task-prompts/07-C4.1-prompt.md", "pr": 42}

    after = {step["id"]: step for step in loaded.to_dict()["steps"]}
    for step_id, before in others_before.items():
        assert after[step_id] == before, step_id


def test_the_chain_lock_is_colocated_and_there_is_no_locks_tree(tmp_path: Path) -> None:
    """Req 4 / Z49 (c): ``<chain dir>/chain.json.lock`` — never under ``locks/``.

    Design §9.1's non-conflation: ``locks/`` holds one lock per resolved worktree path and a
    chain holds no worktree lock at all (§8.6), so a chain record's mutex must sit beside the
    record it protects. The held lock is a real ``flock``: a second open file description is
    refused, which is what makes it exclude a peer process rather than merely serialise this
    one's own threads.
    """
    chains_root, record = _create(tmp_path)
    directory = chain_dir(chains_root, record.chain_run_id)

    assert chain_lock_path(directory) == directory / CHAIN_LOCK_FILENAME
    assert chain_lock_path(directory) == directory / "chain.json.lock"
    assert chain_lock_path(directory).is_file()
    assert not (chains_root.parent / "locks").exists()
    assert not (chains_root / "locks").exists()

    fd = os.open(chain_lock_path(directory), os.O_RDWR)
    try:
        with state.chain_write_lock(directory):
            assert chain_lock_path(directory).is_file()  # never unlinked: races a new inode
            with pytest.raises(BlockingIOError):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        os.close(fd)
    with state.chain_write_lock(directory):  # released, so the next writer gets in
        pass


#: A peer process that takes the chain lock and then dies without any Python-level cleanup:
#: ``flock`` is the kernel's, so its death releases the lock with no stale file to clean up.
_CHAIN_LOCK_HOLDER = textwrap.dedent(
    """
    import fcntl
    import sys

    guard = open(sys.argv[1], "a+", encoding="utf-8")
    fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    print("ready", flush=True)
    sys.stdin.readline()
    """
)


def test_the_chain_lock_excludes_a_second_process(tmp_path: Path) -> None:
    """Real cross-process exclusion on ``chain.json.lock``, and its death releases it.

    A lock only in this process would pass a naive test while two chain runs wrote the same
    record, so the holder is a separate process. Its exit takes no cleanup path at all:
    ``flock`` releases with the descriptor, which is why no chain lock needs stale handling.
    """
    chains_root, record = _create(tmp_path)
    directory = chain_dir(chains_root, record.chain_run_id)

    proc = subprocess.Popen(
        [sys.executable, "-c", _CHAIN_LOCK_HOLDER, str(chain_lock_path(directory))],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None
        line = proc.stdout.readline().strip()
        assert line == "ready", proc.stderr.read() if proc.stderr else line

        with pytest.raises(state.StateLockTimeout):
            with state.chain_write_lock(directory, timeout=0.2):
                pytest.fail("the peer's lock excluded this writer; it must not have got in")
    finally:
        if proc.poll() is None:
            assert proc.stdin is not None
            try:
                proc.stdin.write("\n")
                proc.stdin.flush()
            except (BrokenPipeError, ValueError):
                pass
        proc.wait(timeout=60)

    assert proc.returncode == 0
    # The holder died without releasing or unlinking anything, and the record is writable.
    assert chain_lock_path(directory).is_file()
    with state.chain_write_lock(directory, timeout=1.0):
        pass


# --------------------------------------------------------------------------- #
# A killed process: ``running`` is not success
# --------------------------------------------------------------------------- #


def test_a_killed_running_row_loads_as_running_and_is_not_success(tmp_path: Path) -> None:
    """Req 6 / §8: the process dies mid-step, the record says so, and a resume re-runs it.

    ``succeeded`` is the only status a resume may skip, so ``running``/``planned``/``failed``
    and ``skipped`` all answer ``False`` — a half-run step is never taken on trust.
    """
    chains_root, record = _create(tmp_path)
    directory = chain_dir(chains_root, record.chain_run_id)

    row = record.step("implement")
    assert row is not None
    row.status = RUNNING
    row.started_at = "2026-12-14T10:00:00Z"
    save_chain(directory, record)
    # The process is killed here: nothing else is ever written for this attempt.

    for _ in range(2):  # loading twice changes nothing, and there is no stale-lock cleanup
        loaded = load_chain(directory).step("implement")
        assert loaded is not None
        assert loaded.status == RUNNING
        assert loaded.succeeded is False
        assert loaded.ended_at is None and loaded.exit_code is None

    for status in (PLANNED, RUNNING, FAILED, SKIPPED):
        row = ChainStepRow(id="s", type="workflow", workflow="implement", status=status)
        assert row.succeeded is False, status
    done = ChainStepRow(id="s", type="workflow", workflow="implement", status=SUCCEEDED)
    assert done.succeeded is True


def test_save_chain_keeps_a_failed_attempt_visible_and_never_mutates_its_argument(
    tmp_path: Path,
) -> None:
    """Req 3/6: a resumed chain **appends**; the stale in-memory copy cannot erase the failure.

    The scenario is the one §8 is written for: attempt 1 failed and is recorded, then a
    writer publishes a record it loaded *before* that failure (the shape a resumed chain has
    in memory). The row's current observation comes from the newer writer, but the failed
    attempt survives beside it, with what it actually ran with. ``save_chain`` also leaves
    its argument untouched — unlike ``save``, it does not fold the merge back — so no caller
    is surprised by its own record changing under it.
    """
    chains_root, record = _create(tmp_path)
    directory = chain_dir(chains_root, record.chain_run_id)
    stale = ChainRecord.from_dict(record.to_dict())  # loaded before attempt 1 ran

    row = record.step("implement")
    assert row is not None
    row.status = FAILED
    row.started_at = "2026-12-14T10:00:00Z"
    row.ended_at = "2026-12-14T10:02:00Z"
    row.exit_code = 1
    row.args = {"task_prompt": "docs/task-prompts/07-C4.1-prompt.md"}
    assert row.archive_attempt() is not None
    save_chain(directory, record)

    # Attempt 2: the resumed writer sets the row running again from its stale copy.
    resumed = stale.step("implement")
    assert resumed is not None
    assert resumed.attempts == []  # the stale copy has not seen attempt 1 yet
    resumed.status = RUNNING
    resumed.started_at = "2026-12-14T11:00:00Z"

    stale_before = stale.to_dict()
    row_ids = [id(step) for step in stale.steps]
    save_chain(directory, stale)

    # Purity: neither the record nor its rows were mutated by the merge.
    assert stale.to_dict() == stale_before
    assert [id(step) for step in stale.steps] == row_ids
    assert resumed.attempts == []

    reloaded = load_chain(directory).step("implement")
    assert reloaded is not None
    assert reloaded.status == RUNNING
    assert reloaded.args is None  # attempt 2 has not resolved anything yet
    assert [attempt.status for attempt in reloaded.attempts] == [FAILED]
    failed = reloaded.attempts[0]
    assert failed.exit_code == 1
    assert failed.started_at == "2026-12-14T10:00:00Z"
    assert failed.ended_at == "2026-12-14T10:02:00Z"
    assert failed.args == {"task_prompt": "docs/task-prompts/07-C4.1-prompt.md"}


def test_archive_attempt_does_not_fabricate_one_for_a_planned_row() -> None:
    """An undispatched step has no attempt: archiving it would invent a dispatch that never ran."""
    planned = ChainStepRow(id="implement", type="workflow", workflow="implement")
    assert planned.archive_attempt() is None
    assert planned.attempts == []

    skipped = ChainStepRow(id="fix", type="workflow", workflow="fix", status=SKIPPED)
    skipped.skip_reason = "no follow-ups published"
    attempt = skipped.archive_attempt()
    assert attempt is not None
    assert (attempt.status, attempt.skip_reason) == (SKIPPED, "no follow-ups published")
    # A snapshot, not a transition: the row keeps its own observation for the caller to leave
    # in place or overwrite with the next attempt.
    assert (skipped.status, skipped.skip_reason) == (SKIPPED, "no follow-ups published")


def test_merge_chain_steps_is_a_lossless_union_of_rows_and_attempts() -> None:
    """The merge rule itself: ``extra`` wins the observation, ``base`` supplies history.

    Pure (neither argument is mutated), order-preserving, and never discarding a row the
    caller does not carry — a dropped row would be lost evidence, and an identical attempt
    collapsing twice is correct (it is the same dispatch seen from two sides).
    """
    failed_once = ChainStepAttempt(status=FAILED, exit_code=1, args={"pr": 42})
    base = [
        ChainStepRow(
            id="implement",
            type="workflow",
            workflow="implement",
            status=FAILED,
            exit_code=1,
            args={"pr": 42},
            attempts=[failed_once],
        )
    ]
    extra = [
        ChainStepRow(
            id="implement",
            type="workflow",
            workflow="implement",
            status=RUNNING,
            started_at="2026-12-14T11:00:00Z",
            attempts=[failed_once],  # the same attempt, seen from the other side
        ),
        ChainStepRow(id="merge-check", type="gate"),
    ]
    base_before = [row.to_dict() for row in base]
    extra_before = [row.to_dict() for row in extra]

    merged = merge_chain_steps(base, extra)

    assert [row.id for row in merged] == ["implement", "merge-check"]
    assert merged[0] is not extra[0]  # a copy: the argument is never the published row
    assert merged[0].status == RUNNING  # the newer observation
    assert merged[0].attempts == [failed_once]  # the identical attempt did not double up
    assert merged[0].attempts[0].args == {"pr": 42}
    assert merged[1] is extra[1]  # a row base never saw is appended in extra's order
    assert [row.to_dict() for row in base] == base_before
    assert [row.to_dict() for row in extra] == extra_before

    # A row only `base` carries is kept in place, not dropped.
    orphans = merge_chain_steps(base, [ChainStepRow(id="later", type="script")])
    assert [row.id for row in orphans] == ["implement", "later"]
    assert orphans[0] is base[0]

    # Only identical attempts collapse; two that differ in one field both survive.
    other = ChainStepAttempt(
        status=FAILED,
        exit_code=1,
        args={"pr": 42},
        ended_at="2026-12-14T10:02:00Z",
    )
    assert merge_chain_attempts([failed_once], [failed_once, other]) == [failed_once, other]


# --------------------------------------------------------------------------- #
# load_chain: round trip, partial record, refuse rather than half-parse
# --------------------------------------------------------------------------- #


def test_load_chain_round_trips_every_recorded_field(tmp_path: Path) -> None:
    """Req 1/7: every key §8 names survives a write/read cycle, attempts included."""
    chains_root, record = _create(tmp_path)
    directory = chain_dir(chains_root, record.chain_run_id)

    row = record.step("merge-check")
    assert row is not None
    row.status = FAILED
    row.started_at = "2026-12-14T10:00:00Z"
    row.ended_at = "2026-12-14T10:01:00Z"
    row.exit_code = 3
    row.gate = {
        "name": "merge-check",
        "approved": False,
        "mechanism": "human",
        "detail": "denied",
    }
    row.skip_reason = "denied by a human"
    row.artifacts = {"log": "/worktree/out.log"}
    assert row.archive_attempt() is not None
    save_chain(directory, record)

    payload = _payload(directory)
    assert set(payload["steps"][1]["gate"]) == {"name", "approved", "mechanism", "detail"}
    assert payload["steps"][1]["artifacts"] == {"log": "/worktree/out.log"}
    assert set(payload["steps"][1]["attempts"][0]) == ATTEMPT_KEYS

    loaded = load_chain(directory)
    assert loaded == record
    assert loaded.to_dict() == record.to_dict()
    assert loaded.schema_version == CHAIN_SCHEMA_VERSION


def test_a_partial_record_loads_with_none_defaults(tmp_path: Path) -> None:
    """Req 7: an older/partial record still loads — every absent optional key is ``None``.

    The additive-field rule (§8): a key the contract does not name may be added at the same
    ``schema_version``, which is only safe if its absence reads as ``None`` rather than an
    error or a fabricated value.
    """
    directory = _chains_root(tmp_path) / "20260101T000000Z-legacy-chain"
    directory.mkdir(parents=True)
    chain_path(directory).write_text(
        json.dumps(
            {
                "schema_version": CHAIN_SCHEMA_VERSION,
                "chain": "legacy",
                "chain_run_id": directory.name,
                # no "inputs" at all, and a row carrying only what the contract requires.
                "steps": [
                    {
                        "id": "implement",
                        "type": "workflow",
                        "workflow": "implement",
                        "attempts": [{"status": RUNNING, "started_at": "2026-01-01T00:00:00Z"}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    loaded = load_chain(directory)
    assert loaded.inputs == {}
    # A record written before the additive key existed carries the fail-closed `null`.
    assert loaded.branch is None
    row = loaded.step("implement")
    assert row is not None
    assert row.status == PLANNED
    for name in ("started_at", "ended_at", "exit_code", "run_id", "args", "gate", "skip_reason"):
        assert getattr(row, name) is None, name

    attempt = row.attempts[0]
    assert attempt.status == RUNNING
    assert attempt.started_at == "2026-01-01T00:00:00Z"
    for name in ("ended_at", "exit_code", "run_id", "args", "gate", "skip_reason"):
        assert getattr(attempt, name) is None, name


def test_explicit_null_inputs_keep_the_optional_field_default(tmp_path: Path) -> None:
    """A JSON ``null`` input field is the one explicit omission accepted by the loader."""
    directory = _chains_root(tmp_path) / "20260101T000000Z-legacy-chain"
    directory.mkdir(parents=True)
    chain_path(directory).write_text(
        json.dumps(
            {
                "schema_version": CHAIN_SCHEMA_VERSION,
                "chain": "legacy",
                "chain_run_id": directory.name,
                "inputs": None,
                "steps": [],
            }
        ),
        encoding="utf-8",
    )

    assert load_chain(directory).inputs == {}


def test_a_schema_version_mismatch_is_refused_with_inequality(tmp_path: Path) -> None:
    """Req 2 / Z49 (a): ``load_chain`` refuses ``!=``, exactly as ``load`` does.

    Upward *and* downward, and never a silently accepted default: a record whose keys may
    mean something else must not be read as if they mean this one's.
    """
    chains_root, record = _create(tmp_path)
    directory = chain_dir(chains_root, record.chain_run_id)

    for version in (0, 2, 99, None, "1"):
        payload = _payload(directory)
        payload["schema_version"] = version
        chain_path(directory).write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(ValueError) as refused:
            load_chain(directory)
        assert f"expected {CHAIN_SCHEMA_VERSION}" in str(refused.value)
        assert repr(version) in str(refused.value)


def test_the_run_and_chain_records_refuse_only_their_own_schema_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Z49 (a)'s whole point: the two records move independently.

    Behavioural, not a source check — the run record's constant is moved and the chain record
    still loads (so ``load_chain`` never reads ``SCHEMA_VERSION``), then the chain record's
    constant is moved and the run record still loads. A shared constant would fail both
    halves, which is the failure Z49 forbids: a later chain-record bump must not invalidate
    every ``state.json`` on disk.
    """
    chains_root, record = _create(tmp_path)
    directory = chain_dir(chains_root, record.chain_run_id)
    runs_root = tmp_path / "runs"
    run = state.create_run(runs_root, tmp_path, "implement", label="07-C4.1")
    run_directory = state.run_dir(runs_root, run.run_id)

    monkeypatch.setattr(state, "SCHEMA_VERSION", 99)
    assert load_chain(directory) == record
    with pytest.raises(ValueError, match="expected 99"):
        state.load(run_directory)

    monkeypatch.setattr(state, "SCHEMA_VERSION", 1)
    monkeypatch.setattr(state, "CHAIN_SCHEMA_VERSION", 99)
    assert state.load(run_directory).run_id == run.run_id
    with pytest.raises(ValueError, match="expected 99"):
        load_chain(directory)


def test_load_chain_refuses_a_truncated_file_rather_than_half_parsing_it(tmp_path: Path) -> None:
    """Fail closed: a resume acting on a half-parsed record is worse than a refusal."""
    directory = _chains_root(tmp_path) / "20260101T000000Z-legacy-chain"
    directory.mkdir(parents=True)
    chain_path(directory).write_text(
        '{"schema_version": 1, "chain": "legacy"', encoding="utf-8"
    )

    with pytest.raises(json.JSONDecodeError):
        load_chain(directory)


def test_load_chain_refuses_a_record_without_its_identity(tmp_path: Path) -> None:
    """An unnamed or id-less record is not resumable, so it is not loaded at all."""
    directory = _chains_root(tmp_path) / "20260101T000000Z-legacy-chain"
    directory.mkdir(parents=True)
    chain_path(directory).write_text(
        json.dumps({"schema_version": CHAIN_SCHEMA_VERSION, "chain": "legacy"}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="chain_run_id"):
        load_chain(directory)


def test_load_chain_refuses_a_document_that_is_not_an_object(tmp_path: Path) -> None:
    """A JSON array is not a chain record; ``ValueError`` is what ``list_chains`` skips (Z94)."""
    directory = _chains_root(tmp_path) / "20260101T000000Z-legacy-chain"
    directory.mkdir(parents=True)
    chain_path(directory).write_text("[1, 2]", encoding="utf-8")

    with pytest.raises(ValueError, match="must be a JSON object"):
        load_chain(directory)


def test_load_chain_refuses_a_record_of_the_wrong_shape(tmp_path: Path) -> None:
    """Fail closed on a malformed shape, not only on a malformed version or identity.

    ``steps: {...}`` read as an empty chain would hand a resume a record with no steps and no
    error — the same failure as a truncated file, one level down — so the shape is refused.
    """
    directory = _chains_root(tmp_path) / "20260101T000000Z-legacy-chain"
    directory.mkdir(parents=True)
    identity = {"schema_version": CHAIN_SCHEMA_VERSION, "chain": "legacy", "chain_run_id": "id"}

    for broken in (
        {**identity, "steps": {"implement": {"id": "implement", "type": "workflow"}}},
        {**identity, "steps": ["not-an-object"]},
        {**identity, "inputs": ["task_prompt"]},
        # Falsy non-objects are wrong shapes, not omissions — ``or {}`` would load all of
        # these as if no inputs were declared, resuming with silently empty inputs.
        {**identity, "inputs": []},
        {**identity, "inputs": 0},
        {**identity, "inputs": ""},
        {**identity, "inputs": False},
        {**identity, "steps": [{"id": "s", "type": "gate", "attempts": "once"}]},
    ):
        chain_path(directory).write_text(json.dumps(broken), encoding="utf-8")
        with pytest.raises(ValueError, match="malformed chain record"):
            load_chain(directory)


def test_save_chain_fails_closed_rather_than_overwriting_an_unreadable_record(
    tmp_path: Path,
) -> None:
    """A record nobody can parse is not overwritten: the write aborts, the bytes stay."""
    chains_root, record = _create(tmp_path)
    directory = chain_dir(chains_root, record.chain_run_id)
    chain_path(directory).write_text("not json at all\n", encoding="utf-8")

    with pytest.raises(json.JSONDecodeError):
        save_chain(directory, record)

    assert chain_path(directory).read_text(encoding="utf-8") == "not json at all\n"


def test_save_chain_refuses_to_publish_one_chain_run_over_another(tmp_path: Path) -> None:
    """Two chain runs are two directories; a record never overwrites a different run's."""
    chains_root, record = _create(tmp_path)
    directory = chain_dir(chains_root, record.chain_run_id)
    other = ChainRecord.from_dict(
        {**record.to_dict(), "chain_run_id": "20261214T000000Z-other-chain"}
    )

    with pytest.raises(ValueError, match="refusing to publish"):
        save_chain(directory, other)

    assert load_chain(directory) == record


# --------------------------------------------------------------------------- #
# planned_chain_run: create_chain_run's no-write sibling (docs/specs/05-run-state.md §9.4)
# --------------------------------------------------------------------------- #


def test_planned_chain_run_mints_no_id_and_writes_nothing(tmp_path: Path) -> None:
    """Req 5: a ``--dry-run`` creates no chain directory and no ``chain.json``.

    Hand-checked against ``create_chain_run``: same arguments, same record fields, but the id
    is :data:`aidw.state.PLANNED_CHAIN_RUN_ID` instead of a timestamped one, so a plan can
    never become a ``--resume`` target.
    """
    chains_root = _chains_root(tmp_path)

    planned = planned_chain_run(
        chains_root, "task-to-pr", TASK_TO_PR_INPUTS, TASK_TO_PR_STEPS, branch="07-C4.1"
    )

    assert planned.chain_run_id == PLANNED_CHAIN_RUN_ID == "<planned>"
    assert planned.chain == "task-to-pr"
    assert planned.branch == "07-C4.1"
    assert planned.inputs == TASK_TO_PR_INPUTS
    assert [row.status for row in planned.steps] == [PLANNED, PLANNED]
    assert not chains_root.exists()  # no chains tree, no directory, no chain.json

    # Byte-identical twice, and still nothing written.
    again = planned_chain_run(
        chains_root, "task-to-pr", TASK_TO_PR_INPUTS, TASK_TO_PR_STEPS, branch="07-C4.1"
    )
    assert again.to_dict() == planned.to_dict()
    assert not chains_root.exists()

    # The recorded shape is the real record's, argument for argument — only the id differs.
    real = create_chain_run(
        chains_root, "task-to-pr", TASK_TO_PR_INPUTS, TASK_TO_PR_STEPS, branch="07-C4.1"
    )
    assert planned.to_dict() | {"chain_run_id": real.chain_run_id} == real.to_dict()
    assert not (chains_root / PLANNED_CHAIN_RUN_ID).exists()


# --------------------------------------------------------------------------- #
# Seeded property / metamorphic runs
# --------------------------------------------------------------------------- #

#: Pinned ``seed`` + ``numRuns`` (no ``hypothesis`` in this repo: pytest only). The sample
#: *is* the seed, so a failure reproduces exactly and there is no shrinking to hide behind.
CHAIN_RECORD_PROPERTY_SEED = 20261214
CHAIN_RECORD_PROPERTY_RUNS = 24

_PROPERTY_WORKFLOWS = ("prompt", "implement", "review", "fix", "approve")
_PROPERTY_INPUTS = ("main", "07-C4.1", 3, 42, True, False)


def _random_inputs(rng: random.Random) -> dict[str, Any]:
    inputs: dict[str, Any] = {
        f"in_{index}": rng.choice(_PROPERTY_INPUTS) for index in range(rng.randint(1, 4))
    }
    if rng.random() < 0.5:
        # A `path` input arrives as a Path (Z46 (a)) and must be stored as its string.
        inputs["task_prompt"] = Path(f"docs/task-prompts/07-{rng.randint(1, 9)}-prompt.md")
    return inputs


def _random_steps(rng: random.Random) -> tuple[ChainStepPlan, ...]:
    steps = []
    for index in range(rng.randint(1, 5)):
        step_type = rng.choice(("workflow", "gate", "script"))
        steps.append(
            ChainStepPlan(
                id=f"s{index}",
                type=step_type,
                workflow=rng.choice(_PROPERTY_WORKFLOWS) if step_type == "workflow" else None,
            )
        )
    return tuple(steps)


def test_chain_record_property(tmp_path: Path) -> None:
    """Seeded property run (``seed``/``numRuns`` pinned above) over generated chain records.

    Invariants for every sample: the persisted record has exactly the contract's key sets;
    ``create_chain_run`` and ``load_chain`` agree exactly; every step is a ``planned`` row
    carrying its plan's ``id``/``type``/declared workflow (``None`` off a ``workflow`` row)
    with no dispatch-only value fabricated; the caller's inputs and plans are unmutated; a
    second publish is byte-identical; and an archived failed attempt survives a re-publish
    from a stale copy, in order and with what it ran with.
    """
    rng = random.Random(CHAIN_RECORD_PROPERTY_SEED)

    for case in range(CHAIN_RECORD_PROPERTY_RUNS):
        chains_root = tmp_path / f"chains-{case}"
        inputs = _random_inputs(rng)
        steps = _random_steps(rng)
        supplied_inputs = dict(inputs)
        supplied_steps = [
            ChainStepPlan(id=plan.id, type=plan.type, workflow=plan.workflow)
            for plan in steps
        ]

        branch = rng.choice((None, "07-C6.1", "03-E4.1"))
        record = create_chain_run(chains_root, "task-to-pr", inputs, steps, branch=branch)
        directory = chain_dir(chains_root, record.chain_run_id)
        payload = _payload(directory)

        assert set(payload) == TOP_LEVEL_KEYS, case
        assert payload["chain_run_id"] == directory.name, case
        # The run branch round-trips and a rebuild keeps it (Z63 (a)'s half-idiom).
        assert payload["branch"] == branch, case
        assert record.with_steps(record.steps).branch == branch, case
        assert [row["id"] for row in payload["steps"]] == [plan.id for plan in steps], case
        for row in payload["steps"]:
            assert set(row) == ROW_KEYS, case
            assert row["status"] == PLANNED, case
            assert row["args"] is None and row["exit_code"] is None, case
            assert row["run_id"] is None and row["attempts"] == [], case

        assert load_chain(directory) == record, case
        for row, plan in zip(record.steps, steps, strict=True):
            assert (row.id, row.type) == (plan.id, plan.type), case
            assert row.workflow == (plan.workflow if plan.type == "workflow" else None), case
            assert row.succeeded is False, case
        for value in record.inputs.values():
            assert not isinstance(value, Path), case

        # Purity: the caller's inputs and descriptors are untouched by the write.
        assert inputs == supplied_inputs, case
        assert list(steps) == supplied_steps, case

        # Metamorphic: publishing the same record twice is byte-identical.
        first = chain_path(directory).read_bytes()
        save_chain(directory, record)
        assert chain_path(directory).read_bytes() == first, case

        # A stale re-publish appends: the failed attempt stays visible, in order.
        stale = ChainRecord.from_dict(record.to_dict())
        failed = record.steps[0]
        failed.status = FAILED
        failed.exit_code = 1
        failed.args = {"k": "v"}
        failed.ended_at = "2026-12-14T10:02:00Z"
        assert failed.archive_attempt() is not None, case
        save_chain(directory, record)

        resumed = stale.steps[0]
        resumed.status = RUNNING
        resumed.started_at = "2026-12-14T11:00:00Z"
        resumed.args = None
        save_chain(directory, stale)

        reloaded = load_chain(directory).steps[0]
        assert reloaded.status == RUNNING, case
        assert reloaded.args is None, case
        assert [attempt.status for attempt in reloaded.attempts] == [FAILED], case
        assert reloaded.attempts[0].exit_code == 1, case
        assert reloaded.attempts[0].args == {"k": "v"}, case
        assert reloaded.attempts[0].ended_at == "2026-12-14T10:02:00Z", case


# --------------------------------------------------------------------------- #
# The §17 row that records the choices §8 left open
# --------------------------------------------------------------------------- #


def test_the_section_17_row_records_the_chain_record_choices() -> None:
    """Req 8: the key spellings, the constant, the id grammar, the lock and the signatures.

    §8 fixes *what* the record carries and leaves the spellings to this task, so the §17 row
    is the only place the chosen spelling lives. Pinning it here is what makes a rename of a
    key visible: the dataclasses would otherwise keep matching themselves.
    """
    decisions = (toolkit_root() / "docs" / "specs" / "08-decisions.md").read_text(
        encoding="utf-8"
    )
    rows = [
        line
        for line in decisions.splitlines()
        if re.match(r"^\| Z\d+ \|", line)
        and "07-C4.1" in line
        and "ChainStepPlan" in line
    ]
    assert len(rows) == 1, f"expected exactly one 07-C4.1 record row, found {len(rows)}"
    row = rows[0]

    # Z50 predates C5.2's and C6.1's additive seats; its row spellings remain pinned here.
    # The `artifacts` spelling is Z58's and `branch` is Z63/Z64's, recorded in their own §17
    # rows (this suite must stay green without depending on an artefact another stage writes).
    for key in sorted((TOP_LEVEL_KEYS | ROW_KEYS | ATTEMPT_KEYS) - {"artifacts", "branch"}):
        assert f"`{key}`" in row, key
    for phrase in (
        "CHAIN_SCHEMA_VERSION",
        CHAIN_FILENAME,
        CHAIN_LOCK_FILENAME,
        PLANNED_CHAIN_RUN_ID,
        'new_run_id(chain, "chain")',
        "create_chain_run",
        "save_chain",
        "load_chain",
        "planned_chain_run",
        "ChainStepPlan",
    ):
        assert phrase in row, phrase
