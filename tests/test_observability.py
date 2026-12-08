"""Contract tests for the derived SQLite index (10-OB2.1).

``sync`` is a function over a fixture state tree, so everything the design claims about the
index is provable from files and rows — no Pi model, no workflow run and no network
(docs/specs/run-observability.md §12, docs/specs/07-quality.md §15). The tests are the
executable form of §4 (storage: one WAL database per state root, one writer, a short
dedicated sync lock), §4.1 (the whole-root walk, §5's five tables, §4.1's eight-column totals
derivation, the mtime-skip/``--full`` boundary, run- and repo-level delete-on-rescan, the ISO
start stamp), §5 (the DDL, ``repos.root``, the JSON-encoded ``gate_outcomes.command``), §8
(``is_active`` from the read-only probe) and §9 (corrupt DB, unreadable run), and of the nine
pinned rules in docs/specs/08-decisions.md §17 Z92.

The tree is built the way §9.1 lays it out — ``<base>/<repo-slug>/runs/<run-id>/state.json``
— with the real :meth:`aidw.state.RunState.to_dict` bytes, so the parse path under test is
the one a workflow publishes.
"""

from __future__ import annotations

import fcntl
import json
import os
import random
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from aidw import lock
from aidw import observability as obs
from aidw.outcome import OUTCOMES, REASONS
from aidw.state import (
    ABORTED,
    BLOCKED,
    FAILED,
    GATE_FAILED,
    PASSED,
    RUNNING,
    SUCCEEDED,
    GateOutcome,
    RunState,
    StageRecord,
)

BASE_SLUG = "acme-aidt"
OTHER_SLUG = "acme-other"
RUN_ID = "20261208T090000Z-10-OB2.1-implement"
OTHER_RUN_ID = "20261208T100000Z-10-OB2.1-review"

#: Read by the mtime-skip tests; the writer's own format (``aidw.state.utcnow_iso``).
STAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


# --------------------------------------------------------------------------- #
# The fixture state tree (§9.1) and row helpers
# --------------------------------------------------------------------------- #


def _base(tmp_path: Path) -> Path:
    """The whole-root base ``sync`` takes: ``WorkspacePaths.state_root.parent`` (Z92(b))."""
    return tmp_path / "state"


def _write_run(base: Path, slug: str, run_id: str, record: RunState) -> Path:
    """Write ``<base>/<slug>/runs/<run_id>/state.json`` with the record's own bytes."""
    directory = base / slug / "runs" / run_id
    directory.mkdir(parents=True, exist_ok=True)
    _state_json(directory).write_text(
        json.dumps(record.to_dict(), indent=2), encoding="utf-8"
    )
    return directory


def _state_json(run_directory: Path) -> Path:
    return run_directory / "state.json"


def _rewrite(run_directory: Path, record: RunState, *, mtime: float) -> Path:
    """Rewrite a run's ``state.json`` and pin its mtime to ``mtime`` (epoch seconds)."""
    path = _state_json(run_directory)
    path.write_text(json.dumps(record.to_dict(), indent=2), encoding="utf-8")
    os.utime(path, (mtime, mtime))
    return path


def _connect(base: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(base / obs.DB_FILENAME)
    conn.row_factory = sqlite3.Row
    return conn


def _read(
    base: Path, table: str, where: str = "", params: tuple[Any, ...] = ()
) -> list[dict[str, Any]]:
    conn = _connect(base)
    try:
        rows = conn.execute(f"SELECT * FROM {table} {where}", params).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def _one(
    base: Path, table: str, where: str = "", params: tuple[Any, ...] = ()
) -> dict[str, Any]:
    rows = _read(base, table, where, params)
    assert len(rows) == 1, rows
    return rows[0]


def _meta(base: Path) -> dict[str, str]:
    return {row["key"]: row["value"] for row in _read(base, "meta")}


def _stamp_epoch(value: str) -> float:
    parsed = datetime.strptime(value, STAMP_FORMAT)
    return parsed.replace(tzinfo=timezone.utc).timestamp()


def _snapshot(base: Path) -> dict[str, bytes]:
    """Every file under the tree *except* the two artefacts sync may write (§4).

    ``observability.db`` covers its ``-wal``/``-shm`` siblings and
    ``observability.db.lock`` too, because both names start with the DB filename — the DB
    and its lock file are the only writes the design allows ``sync`` to make.
    """
    snapshot: dict[str, bytes] = {}
    for path in sorted(base.rglob("*")):
        if not path.is_file() or path.name.startswith(obs.DB_FILENAME):
            continue
        snapshot[path.relative_to(base).as_posix()] = path.read_bytes()
    return snapshot


# --------------------------------------------------------------------------- #
# Record builders — §9.2's fields, hand-set so every assertion is checkable
# --------------------------------------------------------------------------- #


def _stage_a() -> StageRecord:
    """Stage A of the task prompt's hand-calculated totals example."""
    return StageRecord(
        name="impliment-task",
        agent="implementer",
        model="anthropic/claude-opus-4.5",
        status=SUCCEEDED,
        exit_code=0,
        stop_reason="stop",
        attempts=1,
        started_at="2026-12-08T09:00:00Z",
        ended_at="2026-12-08T09:00:10Z",
        duration_seconds=10.0,
        usage={
            "input_tokens": 10,
            "output_tokens": 2,
            "cost_usd": 0.10,
            "total_tokens": 12,
            "cache_read": 100,
        },
        tool_seconds=8.0,
        generation_seconds=2.0,
    )


def _stage_b() -> StageRecord:
    """Stage B of the same example — five minutes later, so the span is not the sum."""
    return StageRecord(
        name="test",
        agent="implementer",
        model="anthropic/claude-opus-4.5",
        status=SUCCEEDED,
        exit_code=0,
        stop_reason="stop",
        attempts=1,
        started_at="2026-12-08T09:05:00Z",
        ended_at="2026-12-08T09:05:05Z",
        duration_seconds=5.0,
        usage={
            "input_tokens": 5,
            "output_tokens": 1,
            "cost_usd": 0.05,
            "total_tokens": 6,
            "cache_read": 50,
        },
    )


def _gate(
    status: str = PASSED,
    command: list[str] | None = None,
    *,
    exit_code: int = 0,
    summary: str = "412 passed",
) -> GateOutcome:
    """One verification gate whose command carries an argument with a space (Z92(i))."""
    return GateOutcome(
        key="suite",
        command=command
        or [
            "uv",
            "run",
            "--frozen",
            "pytest",
            "--ignore",
            "docs/implementation results",
        ],
        tree="tree-abc123",
        status=status,
        stage="record",
        at="2026-12-08T09:10:00Z",
        exit_code=exit_code,
        duration_seconds=391.2,
        summary=summary,
        ignored=["docs/implementation-results"],
    )


def _record(**overrides: Any) -> RunState:
    values: dict[str, Any] = {
        "run_id": RUN_ID,
        "workflow": "implement",
        "created_at": "2026-12-08T09:00:00Z",
        "repo_root": "/home/me/aidt-workspace/10-OB2.1",
        "status": SUCCEEDED,
        "toolkit_version": "2.1.3",
        "config_hash": "sha256:9f2c",
        "git": {"branch": "10-OB2.1", "base": "main"},
        "task": {
            "phase": "10",
            "epic": "OB2",
            "task": "OB2.1",
            "prompt_path": "docs/implementation-results/10-OB2.1/10-OB2.1-prompt.md",
        },
        "pr": {"number": 123, "url": "https://github.com/example/aidt/pull/123"},
        "stages": [_stage_a(), _stage_b()],
        "gate_outcomes": [_gate()],
    }
    values.update(overrides)
    return RunState(**values)


# --------------------------------------------------------------------------- #
# §4 / §5: the DB, its mode and its five tables
# --------------------------------------------------------------------------- #


def test_sync_creates_the_five_tables_and_opens_the_db_in_wal_mode(tmp_path: Path) -> None:
    """One database per state root, WAL mode, §5's five tables (§4)."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    obs.sync(base)

    conn = _connect(base)
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        conn.close()

    assert obs.DB_FILENAME == "observability.db"
    assert set(obs.TABLES) == {"meta", "repos", "runs", "stages", "gate_outcomes"}
    assert set(obs.TABLES) <= tables
    assert journal == "wal"


def test_sync_on_a_missing_state_root_creates_an_empty_index(tmp_path: Path) -> None:
    """§9: a fresh install has no state root, and there is still no state where sync fails."""
    base = _base(tmp_path)
    assert not base.exists()

    result = obs.sync(base)

    assert result == obs.SyncResult()
    assert _read(base, "repos") == []
    assert _read(base, "runs") == []
    assert _meta(base)[obs.META_STATE_ROOT] == str(base)


def test_columns_and_primary_keys_are_the_spec_ddl(tmp_path: Path) -> None:
    """§5's DDL cell for cell: column names, order and primary key (drift pin)."""
    base = _base(tmp_path)
    obs.sync(base)

    expected = {
        "meta": ["key", "value"],
        "repos": ["slug", "root"],
        "runs": [
            "repo_slug",
            "run_id",
            "workflow",
            "created_at",
            "status",
            "outcome",
            "reason",
            "is_active",
            "branch",
            "base",
            "task_phase",
            "task_epic",
            "task_task",
            "pr_number",
            "toolkit_version",
            "config_hash",
            "cost_usd",
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "cache_read",
            "duration_seconds",
            "started_at",
            "ended_at",
        ],
        "stages": [
            "repo_slug",
            "run_id",
            "name",
            "agent",
            "model",
            "status",
            "exit_code",
            "stop_reason",
            "attempts",
            "started_at",
            "ended_at",
            "duration_seconds",
            "cost_usd",
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "cache_read",
            "cache_write",
            "reasoning",
            "tool_seconds",
            "generation_seconds",
            "error",
        ],
        "gate_outcomes": [
            "repo_slug",
            "run_id",
            "key",
            "command",
            "tree",
            "status",
            "stage",
            "at",
            "exit_code",
            "duration_seconds",
            "summary",
        ],
    }
    expected_keys = {
        "meta": ["key"],
        "repos": ["slug"],
        "runs": ["repo_slug", "run_id"],
        "stages": ["repo_slug", "run_id", "name"],
        "gate_outcomes": ["repo_slug", "run_id", "key", "tree", "at"],
    }

    conn = _connect(base)
    try:
        for table, columns in expected.items():
            info = conn.execute(f"PRAGMA table_info({table})").fetchall()
            assert [row["name"] for row in info] == columns, table
            keys = [row["name"] for row in sorted(info, key=lambda r: r["pk"]) if row["pk"]]
            assert keys == expected_keys[table], table
    finally:
        conn.close()


def test_sync_writes_the_three_meta_rows(tmp_path: Path) -> None:
    """§5's ``meta`` comment: schema version, the walked state root and ``last_sync_at``."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    obs.sync(base)

    meta = _meta(base)
    assert meta[obs.META_SCHEMA_VERSION] == obs.INDEX_SCHEMA_VERSION
    assert meta[obs.META_STATE_ROOT] == str(base)
    # ISO-8601 UTC in the repo's own timestamp form (Z92(g)) — not an epoch number.
    stamp = meta[obs.META_LAST_SYNC_AT]
    assert datetime.strptime(stamp, STAMP_FORMAT) is not None
    assert stamp.endswith("Z")


def test_sync_walks_every_repo_slug_under_the_whole_root_base(tmp_path: Path) -> None:
    """The argument is the base, so one call indexes several repos (Z92(b))."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    _write_run(base, OTHER_SLUG, OTHER_RUN_ID, _record(run_id=OTHER_RUN_ID))

    result = obs.sync(base)

    assert result.synced == 2
    repos = {row["slug"]: row["root"] for row in _read(base, "repos")}
    assert repos == {
        # §5 / Z92(e): the repo's *state directory*, never a run's recorded repo_root.
        BASE_SLUG: str(base / BASE_SLUG),
        OTHER_SLUG: str(base / OTHER_SLUG),
    }
    assert {
        (row["repo_slug"], row["run_id"]) for row in _read(base, "runs")
    } == {(BASE_SLUG, RUN_ID), (OTHER_SLUG, OTHER_RUN_ID)}


def test_runs_row_carries_every_recorded_field(tmp_path: Path) -> None:
    """One row per run, every §5 column from the record (positional inserts must align)."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    obs.sync(base)

    assert _one(base, "runs") == {
        "repo_slug": BASE_SLUG,
        "run_id": RUN_ID,
        "workflow": "implement",
        "created_at": "2026-12-08T09:00:00Z",
        "status": SUCCEEDED,
        "outcome": "succeeded",
        "reason": None,
        "is_active": 0,
        "branch": "10-OB2.1",
        "base": "main",
        "task_phase": "10",
        "task_epic": "OB2",
        "task_task": "OB2.1",
        "pr_number": 123,
        "toolkit_version": "2.1.3",
        "config_hash": "sha256:9f2c",
        "cost_usd": pytest.approx(0.15),
        "input_tokens": 15,
        "output_tokens": 3,
        "total_tokens": 18,
        "cache_read": 150,
        "duration_seconds": pytest.approx(15.0),
        "started_at": "2026-12-08T09:00:00Z",
        "ended_at": "2026-12-08T09:05:05Z",
    }


# --------------------------------------------------------------------------- #
# §4.1 / Z92(a): the eight totals columns, hand-calculated
# --------------------------------------------------------------------------- #


def test_runs_totals_are_the_eight_pinned_columns(tmp_path: Path) -> None:
    """The prompt's worked example, cell for cell.

    Stage A contributes {input 10, output 2, cost 0.10, total 12, cache_read 100} and 10.0 s;
    stage B {input 5, output 1, cost 0.05, total 6, cache_read 50} and 5.0 s. The run
    therefore records input 15, output 3, cost 0.15, total 18, cache_read 150, duration 15.0,
    started at A's start and ended at B's end.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    obs.sync(base)

    row = _one(base, "runs")
    for column in obs.RUN_TOTALS_COLUMNS:
        assert row[column] is not None, column
    assert (row["input_tokens"], row["output_tokens"]) == (15, 3)
    assert row["cost_usd"] == pytest.approx(0.15)
    assert (row["total_tokens"], row["cache_read"]) == (18, 150)
    assert row["duration_seconds"] == pytest.approx(15.0)
    assert row["started_at"] == "2026-12-08T09:00:00Z"
    assert row["ended_at"] == "2026-12-08T09:05:05Z"


def test_duration_seconds_is_the_sum_of_stage_durations_not_the_span(
    tmp_path: Path,
) -> None:
    """Z92(a): the span counts idle time; the sum is the work the run actually spent."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    obs.sync(base)

    row = _one(base, "runs")
    span = _stamp_epoch(row["ended_at"]) - _stamp_epoch(row["started_at"])
    assert span == pytest.approx(305.0)  # 09:00:00 → 09:05:05
    assert row["duration_seconds"] == pytest.approx(15.0)  # 10.0 + 5.0, not 305


def test_a_run_with_no_stages_records_no_timestamps(tmp_path: Path) -> None:
    """§4.1: nothing invents a value — an empty record stays as empty as it is."""
    base = _base(tmp_path)
    _write_run(
        base,
        BASE_SLUG,
        RUN_ID,
        _record(stages=[], gate_outcomes=[], status=FAILED),
    )

    obs.sync(base)

    row = _one(base, "runs")
    assert (row["cost_usd"], row["input_tokens"], row["output_tokens"]) == (0.0, 0, 0)
    assert (row["total_tokens"], row["cache_read"]) == (0, 0)
    assert row["duration_seconds"] == pytest.approx(0.0)
    assert (row["started_at"], row["ended_at"]) == (None, None)


# --------------------------------------------------------------------------- #
# §5: stages and gate outcomes
# --------------------------------------------------------------------------- #


def test_stages_rows_carry_the_usage_counters_and_recorded_model(tmp_path: Path) -> None:
    """§5: ``stage.model`` is the recorded qualified model; counters come from ``usage``."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    obs.sync(base)

    stages = {
        row["name"]: row
        for row in _read(base, "stages", "WHERE repo_slug = ? AND run_id = ?", (BASE_SLUG, RUN_ID))
    }
    assert set(stages) == {"impliment-task", "test"}
    first = stages["impliment-task"]
    assert first["model"] == "anthropic/claude-opus-4.5"
    assert first["agent"] == "implementer"
    assert (first["exit_code"], first["stop_reason"], first["attempts"]) == (0, "stop", 1)
    assert (first["input_tokens"], first["output_tokens"]) == (10, 2)
    assert (first["total_tokens"], first["cache_read"]) == (12, 100)
    # A counter the record does not carry is 0, not NULL: the usage block was recorded.
    assert (first["cache_write"], first["reasoning"]) == (0, 0)
    assert first["cost_usd"] == pytest.approx(0.10)
    assert first["duration_seconds"] == pytest.approx(10.0)
    assert (first["tool_seconds"], first["generation_seconds"]) == (8.0, 2.0)


def test_a_stage_with_no_usage_keeps_its_counters_null(tmp_path: Path) -> None:
    """A stage that recorded no ``usage`` has no counters — ``None``, not a fiction."""
    base = _base(tmp_path)
    stage = StageRecord(name="author", agent="prompt-author", model="openai/gpt-5")
    _write_run(base, BASE_SLUG, RUN_ID, _record(stages=[stage], gate_outcomes=[]))

    obs.sync(base)

    row = _one(base, "stages")
    assert row["input_tokens"] is None
    assert row["total_tokens"] is None
    assert row["cost_usd"] is None


def test_gate_outcomes_command_is_json_encoded_losslessly(tmp_path: Path) -> None:
    """Z92(i): a ``list[str]`` round-trips through the one TEXT column, spaces included."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    obs.sync(base)

    row = _one(base, "gate_outcomes")
    assert (row["key"], row["tree"], row["status"], row["stage"]) == (
        "suite",
        "tree-abc123",
        PASSED,
        "record",
    )
    assert row["at"] == "2026-12-08T09:10:00Z"
    assert (row["exit_code"], row["summary"]) == (0, "412 passed")
    assert row["duration_seconds"] == pytest.approx(391.2)
    assert json.loads(row["command"]) == _gate().command
    assert "docs/implementation results" in json.loads(row["command"])


def test_a_failing_gate_classifies_the_run_gate_red(tmp_path: Path) -> None:
    """``outcome``/``reason`` are derived from ``classify_run``, never read back (§5)."""
    base = _base(tmp_path)
    failure = _gate(
        status=GATE_FAILED,
        command=["uv", "run", "--frozen", "pytest"],
        exit_code=1,
        summary="1 failed",
    )
    _write_run(base, BASE_SLUG, RUN_ID, _record(status=BLOCKED, gate_outcomes=[failure]))

    obs.sync(base)

    row = _one(base, "runs")
    assert (row["status"], row["outcome"], row["reason"]) == (BLOCKED, "blocked", "gate-red")


# --------------------------------------------------------------------------- #
# §4.1 / Z92(g): the mtime skip, the start stamp and --full
# --------------------------------------------------------------------------- #


def test_mtime_skip_honours_the_start_stamp_and_full(tmp_path: Path) -> None:
    """Untouched (mtime ≤ ``last_sync_at``) is skipped; bumped or ``--full`` is re-processed."""
    base = _base(tmp_path)
    run_directory = _write_run(
        base, BASE_SLUG, RUN_ID, _record(stages=[], gate_outcomes=[])
    )

    first = obs.sync(base)
    assert (first.synced, first.skipped) == (1, 0)
    epoch = _stamp_epoch(_meta(base)[obs.META_LAST_SYNC_AT])
    assert _one(base, "runs")["workflow"] == "implement"

    # Same file, different bytes, mtime at/before the stored start stamp: not re-read.
    _rewrite(
        run_directory,
        _record(workflow="review", stages=[], gate_outcomes=[]),
        mtime=epoch - 60,
    )
    second = obs.sync(base)
    assert (second.synced, second.skipped) == (0, 1)
    assert _one(base, "runs")["workflow"] == "implement"

    # mtime past the stamp: the change is picked up.
    _rewrite(
        run_directory,
        _record(workflow="review", stages=[], gate_outcomes=[]),
        mtime=epoch + 60,
    )
    third = obs.sync(base)
    assert (third.synced, third.skipped) == (1, 0)
    assert _one(base, "runs")["workflow"] == "review"

    # An old mtime is still re-read when --full is given.
    _rewrite(
        run_directory,
        _record(workflow="fix", stages=[], gate_outcomes=[]),
        mtime=epoch - 60,
    )
    fourth = obs.sync(base, full=True)
    assert (fourth.synced, fourth.skipped) == (1, 0)
    assert _one(base, "runs")["workflow"] == "fix"


def test_a_run_appearing_after_a_sync_is_indexed_even_with_an_old_mtime(
    tmp_path: Path,
) -> None:
    """The index mirrors the tree: a restored/copied run must not be skipped for ever."""
    base = _base(tmp_path)
    first = _write_run(base, BASE_SLUG, RUN_ID, _record(stages=[], gate_outcomes=[]))
    obs.sync(base)
    epoch = _stamp_epoch(_meta(base)[obs.META_LAST_SYNC_AT])
    # The already-indexed run's mtime is at/before the stamp, so only the new one is read.
    os.utime(_state_json(first), (epoch - 60, epoch - 60))

    late = _write_run(base, BASE_SLUG, OTHER_RUN_ID, _record(run_id=OTHER_RUN_ID))
    os.utime(_state_json(late), (epoch - 3600, epoch - 3600))

    result = obs.sync(base)

    assert (result.synced, result.skipped) == (1, 1)
    assert {
        row["run_id"] for row in _read(base, "runs")
    } == {RUN_ID, OTHER_RUN_ID}


# --------------------------------------------------------------------------- #
# §4.1 / Z92(h): delete-on-rescan at run and repo level
# --------------------------------------------------------------------------- #


def test_removing_a_run_directory_drops_its_rows(tmp_path: Path) -> None:
    """A run deleted from the tree takes its ``runs``/``stages``/``gate_outcomes`` rows."""
    base = _base(tmp_path)
    keep = _write_run(base, BASE_SLUG, RUN_ID, _record())
    gone = _write_run(base, BASE_SLUG, OTHER_RUN_ID, _record(run_id=OTHER_RUN_ID))
    obs.sync(base)
    assert len(_read(base, "runs")) == 2
    assert len(_read(base, "stages")) == 4
    assert len(_read(base, "gate_outcomes")) == 2

    _state_json(gone).unlink()
    gone.rmdir()

    result = obs.sync(base, full=True)

    assert result.removed_runs == 1
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]
    assert {
        row["run_id"] for row in _read(base, "stages")
    } == {RUN_ID}
    assert {
        row["run_id"] for row in _read(base, "gate_outcomes")
    } == {RUN_ID}
    assert _state_json(keep).is_file()


def test_removing_a_repo_directory_drops_its_repos_row_and_runs(tmp_path: Path) -> None:
    """A removed whole ``<repo-slug>`` takes the ``repos`` row with its rows (Z92(h))."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    _write_run(base, OTHER_SLUG, OTHER_RUN_ID, _record(run_id=OTHER_RUN_ID))
    obs.sync(base)
    assert {row["slug"] for row in _read(base, "repos")} == {BASE_SLUG, OTHER_SLUG}

    shutil.rmtree(base / OTHER_SLUG)

    result = obs.sync(base, full=True)

    assert result.removed_repos == 1
    assert [row["slug"] for row in _read(base, "repos")] == [BASE_SLUG]
    assert {row["repo_slug"] for row in _read(base, "runs")} == {BASE_SLUG}
    assert {row["repo_slug"] for row in _read(base, "stages")} == {BASE_SLUG}
    assert {row["repo_slug"] for row in _read(base, "gate_outcomes")} == {BASE_SLUG}


# --------------------------------------------------------------------------- #
# §4 / §9 / Z92(f): corrupt DB = whole-file replacement + schema recreation
# --------------------------------------------------------------------------- #


def test_a_non_sqlite_file_at_the_db_path_is_replaced_whole(tmp_path: Path) -> None:
    """The file is deleted, not repaired: the garbage bytes are gone and a resync fills it."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    base.mkdir(parents=True, exist_ok=True)
    garbage = b"not-a-sqlite-database" * 512
    (base / obs.DB_FILENAME).write_bytes(garbage)

    result = obs.sync(base)

    assert result.synced == 1
    contents = (base / obs.DB_FILENAME).read_bytes()
    assert contents.startswith(b"SQLite format 3\x00")
    assert b"not-a-sqlite-database" not in contents
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]


def test_a_db_failing_quick_check_is_replaced_whole(tmp_path: Path) -> None:
    """The second §4 trigger: a DB that opens but fails ``PRAGMA quick_check``.

    The replacement is whole-file, which the test proves by a table the old file carried
    and the rebuilt one must not: an in-place repair would keep it.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    conn = obs.open_db(base)
    conn.execute("CREATE TABLE scratch (a TEXT)")
    conn.executemany("INSERT INTO scratch VALUES (?)", [("x" * 400,)] * 300)
    conn.commit()
    conn.close()
    db = base / obs.DB_FILENAME
    raw = bytearray(db.read_bytes())
    assert len(raw) > 8192
    for index in range(4096, 8192):  # clobber page 2, keep page 1's valid header
        raw[index] = 0xFF
    db.write_bytes(bytes(raw))

    result = obs.sync(base)

    assert result.synced == 1
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]
    conn = _connect(base)
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    finally:
        conn.close()
    assert "scratch" not in tables  # the file was recreated, never repaired in place


def test_a_db_written_by_another_index_schema_is_rebuilt(tmp_path: Path) -> None:
    """The ``meta.schema_version`` row is what makes a future index change delete-safe."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    obs.sync(base)
    conn = _connect(base)
    try:
        conn.execute(
            "UPDATE meta SET value = '999' WHERE key = ?", (obs.META_SCHEMA_VERSION,)
        )
        conn.commit()
    finally:
        conn.close()

    obs.sync(base)

    meta = _meta(base)
    assert meta[obs.META_SCHEMA_VERSION] == obs.INDEX_SCHEMA_VERSION
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]


# --------------------------------------------------------------------------- #
# §9: one damaged run never blocks the index (the list_runs contract)
# --------------------------------------------------------------------------- #


def test_one_unreadable_run_does_not_block_the_rest(tmp_path: Path) -> None:
    """Unparseable JSON, a wrong ``schema_version`` and a bare run dir are all skipped."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    broken = base / BASE_SLUG / "runs" / "20261208T093000Z-broken-implement"
    broken.mkdir(parents=True)
    _state_json(broken).write_text("{not json", encoding="utf-8")

    mismatched_directory = base / BASE_SLUG / "runs" / "20261208T094000Z-v2-implement"
    mismatched_directory.mkdir(parents=True)
    payload = _record().to_dict()
    payload["schema_version"] = 2
    _state_json(mismatched_directory).write_text(json.dumps(payload), encoding="utf-8")

    empty = base / BASE_SLUG / "runs" / "20261208T095000Z-empty-implement"
    empty.mkdir(parents=True)

    result = obs.sync(base)

    assert (result.synced, result.unreadable) == (1, 2)
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]
    # Unreadable is not deleted: the evidence is still on disk, just unparseable.
    assert _state_json(broken).read_text(encoding="utf-8") == "{not json"
    # And a resync stays quiet rather than raising.
    assert obs.sync(base, full=True).unreadable == 2


def test_structurally_unreadable_state_does_not_block_other_runs(tmp_path: Path) -> None:
    """A valid JSON object with an invalid state shape is unreadable and must be skipped."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    broken = base / BASE_SLUG / "runs" / "20261208T093000Z-wrong-shape-implement"
    broken.mkdir(parents=True)
    _state_json(broken).write_text(
        json.dumps({"schema_version": 1, "stages": {"not": "a list"}}),
        encoding="utf-8",
    )

    result = obs.sync(base)

    assert result.synced == 1
    assert result.unreadable == 1
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]


def test_entry_level_damage_does_not_block_other_runs(tmp_path: Path) -> None:
    """A list of objects whose *entries* are wrong is unreadable too (Z95, §9).

    Z94's containers are satisfied — ``stages`` is a list of objects — but the entry
    itself is malformed, which before Z95 escaped as ``TypeError`` out of
    ``StageRecord(**...)`` (``stages: [{}]``) or loaded and crashed ``totals()`` with
    ``AttributeError`` (``usage: "oops"``). Neither class is in the guard's skip set, so
    one such run aborted the whole sync instead of counting one unreadable run.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    for run_id, stage in (
        (
            "20261208T094000Z-empty-stage-implement",
            {},
        ),
        (
            "20261208T094500Z-string-usage-implement",
            {"name": "impliment-task", "agent": "implementer", "model": "m",
             "usage": "oops"},
        ),
    ):
        damaged = base / BASE_SLUG / "runs" / run_id
        damaged.mkdir(parents=True)
        _state_json(damaged).write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "run_id": run_id,
                    "workflow": "implement",
                    "created_at": "2026-12-08T09:40:00Z",
                    "repo_root": str(tmp_path),
                    "stages": [stage],
                }
            ),
            encoding="utf-8",
        )

    result = obs.sync(base)

    assert result.synced == 1
    assert result.unreadable == 2
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]


def test_sync_skips_malformed_gate_and_outcome_entries(tmp_path: Path) -> None:
    """All entry-level record lists use the same fail-closed sync contract (Z95, §9)."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    cases = {
        "20261208T094000Z-empty-gate-implement": {"gates": [{}]},
        "20261208T094500Z-string-command-implement": {
            "gate_outcomes": [
                {
                    "key": "suite",
                    "command": "uv run pytest",
                    "tree": "tree",
                    "status": "passed",
                    "stage": "record",
                    "at": "2026-12-08T09:45:00Z",
                }
            ]
        },
    }
    for run_id, extra in cases.items():
        damaged = base / BASE_SLUG / "runs" / run_id
        damaged.mkdir(parents=True)
        _state_json(damaged).write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "run_id": run_id,
                    "workflow": "implement",
                    "created_at": "2026-12-08T09:40:00Z",
                    "repo_root": str(tmp_path),
                    **extra,
                }
            ),
            encoding="utf-8",
        )

    result = obs.sync(base)

    assert result.synced == 1
    assert result.unreadable == 2
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]


def test_bind_time_damage_is_counted_unreadable(tmp_path: Path) -> None:
    """Every bind-time refusal counts one unreadable run, never a rolled-back sync (Z96, §9).

    Three data-dependent failures the re-review reproduced, each of which aborted the whole
    transaction before Z96: a mixed-type stage timestamp (``min``/``max`` ``TypeError``, now
    refused at the entry boundary), a huge-but-finite counter (``10**30`` passes ``_float``,
    then the ``INTEGER`` bind raised ``OverflowError``), and a value SQLite refuses to bind
    at all (``git.branch`` as an object → ``InterfaceError``).
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    stage = {"name": "impliment-task", "agent": "implementer", "model": "m"}
    cases = {
        "20261208T101000Z-mixed-timestamp-implement": {
            "stages": [{**stage, "started_at": 123}]
        },
        "20261208T101100Z-huge-counter-implement": {
            "stages": [{**stage, "usage": {"total_tokens": 10**30}}]
        },
        "20261208T101200Z-huge-total-implement": {
            "stages": [{**stage, "usage": {"input_tokens": 10**30}}]
        },
        "20261208T101300Z-object-branch-implement": {
            "stages": [stage],
            "git": {"branch": {"nested": 1}},
        },
    }
    for run_id, extra in cases.items():
        damaged = base / BASE_SLUG / "runs" / run_id
        damaged.mkdir(parents=True)
        _state_json(damaged).write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "run_id": run_id,
                    "workflow": "implement",
                    "created_at": "2026-12-08T10:10:00Z",
                    "repo_root": str(tmp_path),
                    **extra,
                }
            ),
            encoding="utf-8",
        )

    result = obs.sync(base)

    assert result.synced == 1
    assert result.unreadable == 4
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]


def test_aggregate_binds_and_classifier_fields_are_validated_too(tmp_path: Path) -> None:
    """Validating each part is not validating the sum — nor the fields read *before* the
    bind (Z97's re-review, F1/F2, §9).

    Two stages of ``2**62`` total tokens each pass ``_usage_counter`` and then overflow the
    ``INTEGER`` bind; two ``1e308`` durations or costs sum to ``inf``; and a non-string
    ``error`` is dereferenced by ``classify_run`` before any column is written. All four
    were whole-sync aborts.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    first = {"name": "a", "agent": "implementer", "model": "m"}
    second = {"name": "b", "agent": "implementer", "model": "m"}
    cases = {
        "20261208T102000Z-summed-tokens-implement": {
            "stages": [
                {**first, "usage": {"total_tokens": 2**62}},
                {**second, "usage": {"total_tokens": 2**62}},
            ]
        },
        "20261208T102100Z-summed-duration-implement": {
            "stages": [
                {**first, "duration_seconds": 1e308},
                {**second, "duration_seconds": 1e308},
            ]
        },
        "20261208T102200Z-summed-cost-implement": {
            "stages": [
                {**first, "usage": {"cost_usd": 1e308}},
                {**second, "usage": {"cost_usd": 1e308}},
            ]
        },
        "20261208T102300Z-dict-error-implement": {
            "stages": [{**first, "status": "failed", "error": {"x": 1}}]
        },
    }
    for run_id, extra in cases.items():
        damaged = base / BASE_SLUG / "runs" / run_id
        damaged.mkdir(parents=True)
        _state_json(damaged).write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "run_id": run_id,
                    "workflow": "implement",
                    "created_at": "2026-12-08T10:20:00Z",
                    "repo_root": str(tmp_path),
                    "status": "failed",
                    **extra,
                }
            ),
            encoding="utf-8",
        )

    result = obs.sync(base)

    assert result.synced == 1
    assert result.unreadable == 4
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]


def test_a_run_whose_derivation_fails_is_counted_unreadable(tmp_path: Path) -> None:
    """Damage `load` accepts but the derivation cannot take skips the run (Z95, §9).

    ``duration_seconds: "not-a-number"`` passes ``from_dict`` (the field is not
    entry-validated) and raises out of ``_duration_sum`` — inside ``_write_run``, which
    before Z95 sat outside the per-run guard and aborted the whole sync with a
    transaction rollback. Now it is the same one unreadable run, with the valid run
    still indexed.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    run_id = "20261208T095000Z-derivation-implement"
    damaged = base / BASE_SLUG / "runs" / run_id
    damaged.mkdir(parents=True)
    _state_json(damaged).write_text(
        json.dumps(
            {
                "schema_version": 1,
                "run_id": run_id,
                "workflow": "implement",
                "created_at": "2026-12-08T09:50:00Z",
                "repo_root": str(tmp_path),
                "stages": [
                    {
                        "name": "impliment-task",
                        "agent": "implementer",
                        "model": "m",
                        "status": "succeeded",
                        "duration_seconds": "not-a-number",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    result = obs.sync(base)

    assert result.synced == 1
    assert result.unreadable == 1
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]


def test_a_usage_derivation_failure_is_counted_unreadable(tmp_path: Path) -> None:
    """A malformed usage scalar must not escape the per-run failure boundary (Z95, §9)."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    run_id = "20261208T095250Z-usage-derivation-implement"
    damaged = base / BASE_SLUG / "runs" / run_id
    damaged.mkdir(parents=True)
    _state_json(damaged).write_text(
        json.dumps(
            {
                "schema_version": 1,
                "run_id": run_id,
                "workflow": "implement",
                "created_at": "2026-12-08T09:52:50Z",
                "repo_root": str(tmp_path),
                "stages": [
                    {
                        "name": "impliment-task",
                        "agent": "implementer",
                        "model": "m",
                        "status": "succeeded",
                        "usage": {"input_tokens": {"not": "a number"}},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    result = obs.sync(base)

    assert result.synced == 1
    assert result.unreadable == 1
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]


def test_a_non_finite_usage_scalar_is_counted_unreadable(tmp_path: Path) -> None:
    """A scalar that parses but no conversion takes skips the run (Z96, §9).

    ``json`` parses ``1e999`` as ``inf`` and ``NaN`` as ``nan``, both of which
    ``float()`` accepts, so the bare conversions leaked classes no skip set contains:
    ``int(inf)`` out of ``RunState.totals()`` — which ``_write_run`` calls before any
    index helper — raised ``OverflowError`` (PR #276 issue #279's trigger), and a
    ``nan`` cost was written through to the index instead of refused. Both are the
    same one unreadable run now.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    cases = {
        "20261208T095750Z-infinite-tokens-implement": {"input_tokens": 1e999},
        "20261208T095800Z-nan-cost-implement": {"cost_usd": float("nan")},
    }
    for run_id, usage in cases.items():
        damaged = base / BASE_SLUG / "runs" / run_id
        damaged.mkdir(parents=True)
        _state_json(damaged).write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "run_id": run_id,
                    "workflow": "implement",
                    "created_at": "2026-12-08T09:57:50Z",
                    "repo_root": str(tmp_path),
                    "stages": [
                        {
                            "name": "impliment-task",
                            "agent": "implementer",
                            "model": "m",
                            "status": "succeeded",
                            "usage": usage,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

    result = obs.sync(base)

    assert result.synced == 1
    assert result.unreadable == 2
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]


def test_index_derivations_reject_non_finite_total_cache_and_duration(
    tmp_path: Path,
) -> None:
    """Every observability scalar conversion fails closed, not just ``RunState.totals`` (Z96).

    The existing non-finite test exercises ``RunState.totals`` first via ``input_tokens`` and
    ``cost_usd``. These cases keep that three-column total valid, then reach the index-only
    derivations for ``total_tokens``, ``cache_read`` and ``duration_seconds``. Before Z96 the
    first two leaked ``OverflowError`` and the last one was written as a SQLite NULL, so this
    independent contract test requires all three damaged runs to be skipped while a valid run
    is still indexed.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    cases = {
        "20261208T100000Z-infinite-total-implement": {
            "usage": {
                "input_tokens": 1,
                "output_tokens": 1,
                "cost_usd": 0.01,
                "total_tokens": float("inf"),
            }
        },
        "20261208T100100Z-nan-cache-implement": {
            "usage": {
                "input_tokens": 1,
                "output_tokens": 1,
                "cost_usd": 0.01,
                "cache_read": float("nan"),
            }
        },
        "20261208T100200Z-infinite-duration-implement": {
            "duration_seconds": float("inf"),
        },
        "20261208T100300Z-huge-total-implement": {
            "usage": {
                "input_tokens": 1,
                "output_tokens": 1,
                "cost_usd": 0.01,
                "total_tokens": 10**1000,
            }
        },
    }
    for run_id, stage_fields in cases.items():
        damaged = base / BASE_SLUG / "runs" / run_id
        damaged.mkdir(parents=True)
        stage = {
            "name": "impliment-task",
            "agent": "implementer",
            "model": "m",
            "status": "succeeded",
            **stage_fields,
        }
        _state_json(damaged).write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "run_id": run_id,
                    "workflow": "implement",
                    "created_at": "2026-12-08T10:00:00Z",
                    "repo_root": str(tmp_path),
                    "stages": [stage],
                }
            ),
            encoding="utf-8",
        )

    result = obs.sync(base)

    assert result.synced == 1
    assert result.unreadable == 4
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]


def test_a_derivation_failure_keeps_the_runs_existing_rows(tmp_path: Path) -> None:
    """The per-run savepoint leaves a run's rows intact when its derivation fails (Z95).

    A run indexed while readable and damaged afterwards keeps its rows exactly as a
    record ``load`` refuses keeps them: without the savepoint, ``_delete_run`` would
    already have run when ``_duration_sum`` raises, leaving a half-written run.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    run_id = "20261208T095500Z-later-damaged-implement"
    record = _record(
        run_id=run_id,
        created_at="2026-12-08T09:55:00Z",
        stages=[StageRecord(name="impliment-task", agent="implementer", model="m",
                            status=SUCCEEDED, duration_seconds=10.0)],
        gate_outcomes=[],
    )
    directory = _write_run(base, BASE_SLUG, run_id, record)
    assert obs.sync(base).synced == 2
    assert sorted(row["run_id"] for row in _read(base, "runs")) == sorted(
        [RUN_ID, run_id]
    )

    damaged = json.loads(_state_json(directory).read_text(encoding="utf-8"))
    damaged["stages"][0]["duration_seconds"] = "not-a-number"
    _state_json(directory).write_text(json.dumps(damaged), encoding="utf-8")

    # ``full=True`` so the timing of the mtime rule is not what the test exercises.
    result = obs.sync(base, full=True)

    assert result.synced == 1
    assert result.unreadable == 1
    assert sorted(row["run_id"] for row in _read(base, "runs")) == sorted(
        [RUN_ID, run_id]
    )
    assert _one(
        base, "stages", "WHERE run_id = ?", (run_id,)
    )["duration_seconds"] == 10.0


# --------------------------------------------------------------------------- #
# §8 / Z92(c): is_active from the read-only probe, never acquire
# --------------------------------------------------------------------------- #


def test_is_active_comes_from_the_read_only_lock_probe(
    tmp_path: Path, worktree_repo: Any
) -> None:
    """A live ``running`` record is active; the same record with no lock is interrupted."""
    base = _base(tmp_path)
    repo_state_dir = base / BASE_SLUG
    worktree = worktree_repo.task
    _write_run(
        base,
        BASE_SLUG,
        RUN_ID,
        _record(status=RUNNING, repo_root=str(worktree), stages=[], gate_outcomes=[]),
    )

    obs.sync(base)

    dead = _one(base, "runs")
    assert (dead["outcome"], dead["reason"], dead["is_active"]) == (
        "interrupted",
        "interrupted",
        0,
    )
    # The probe is read-only: it takes no lock and creates no lock file (§8).
    assert not (repo_state_dir / "locks").exists()

    with lock.acquire(repo_state_dir, worktree):
        obs.sync(base, full=True)
        live = _one(base, "runs")
        # sync observed the live lock and did not take it: the holder still holds it.
        assert lock.is_held(repo_state_dir, worktree) is True
    assert (live["outcome"], live["reason"], live["is_active"]) == ("running", None, 1)

    obs.sync(base, full=True)
    released = _one(base, "runs")
    assert (released["outcome"], released["is_active"]) == ("interrupted", 0)


# --------------------------------------------------------------------------- #
# §4 / Z92(d): a dedicated sync lock, not a worktree lock
# --------------------------------------------------------------------------- #


def test_the_sync_lock_is_a_dedicated_file_and_a_peer_sync_fails_closed(
    tmp_path: Path,
) -> None:
    """``<state root>/observability.db.lock``, never ``<state root>/locks/<name>.lock``."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())

    obs.sync(base)

    assert (base / obs.DB_LOCK_FILENAME).is_file()
    assert obs.DB_LOCK_FILENAME != "observability.db"  # its own file, not the DB
    assert not (base / "locks").exists()
    assert not (base / BASE_SLUG / "locks").exists()

    # A peer holding the lock excludes a second sync, and the wait is bounded.
    fd = os.open(obs.db_lock_path(base), os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(obs.SyncLockTimeout):
            obs.sync(base, lock_timeout=0.0)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)

    # Release reopens the path: the lock is a mutex, not a failure left behind.
    obs.sync(base, lock_timeout=0.0)


# --------------------------------------------------------------------------- #
# §2 / AC-5 / requirement 7: sync writes nothing but the DB and its lock file
# --------------------------------------------------------------------------- #


def test_sync_modifies_no_state_json_byte(tmp_path: Path) -> None:
    """Capture the tree before and after: byte-identical, no file added or removed."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    _write_run(base, OTHER_SLUG, OTHER_RUN_ID, _record(run_id=OTHER_RUN_ID))
    (base / BASE_SLUG / "locks").mkdir(parents=True)
    (base / BASE_SLUG / "locks" / "worktree.lock").write_bytes(b"4242\n")

    before = _snapshot(base)

    obs.sync(base)
    obs.sync(base, full=True)

    assert _snapshot(base) == before
    # The only new entries are the two artefacts §4 allows.
    assert {path.name for path in base.iterdir()} == {
        BASE_SLUG,
        OTHER_SLUG,
        obs.DB_FILENAME,
        obs.DB_LOCK_FILENAME,
    }


# --------------------------------------------------------------------------- #
# Seeded property run
# --------------------------------------------------------------------------- #

#: Pinned ``seed`` + ``numRuns`` (pytest only, no ``hypothesis`` in this repo: AGENTS.md
#: "Tests"). The sample *is* the seed, so a failure reproduces exactly.
SYNC_PROPERTY_SEED = 20261208
SYNC_PROPERTY_RUNS = 12

_PROPERTY_SLUGS = ("acme-aidt", "acme-other", "acme-third")
_PROPERTY_STATUSES = (SUCCEEDED, FAILED, BLOCKED, RUNNING, ABORTED)
_PROPERTY_STAGE_STATUSES = (SUCCEEDED, FAILED, RUNNING)
_PROPERTY_USAGES: tuple[dict[str, Any] | None, ...] = (
    None,
    {},
    {"input_tokens": 10, "output_tokens": 2, "cost_usd": 0.1, "total_tokens": 12,
     "cache_read": 100},
    {"input_tokens": 7, "output_tokens": 5, "cost_usd": 0.02, "total_tokens": 12,
     "cache_read": 0, "cache_write": 9, "reasoning": 3},
    {"input_tokens": 1, "output_tokens": 0, "cost_usd": 0.0, "total_tokens": 1},
)


def _random_stage(rng: random.Random, index: int) -> StageRecord:
    started = f"2026-12-08T{9 + index:02d}:00:00Z"
    ended = f"2026-12-08T{9 + index:02d}:00:0{rng.randint(1, 9)}Z"
    return StageRecord(
        name=f"stage-{index}",
        agent=rng.choice(("implementer", "task-reviewer")),
        model=rng.choice(("anthropic/claude-opus-4.5", "openai/gpt-5")),
        status=rng.choice(_PROPERTY_STAGE_STATUSES),
        exit_code=rng.choice((None, 0, 1)),
        stop_reason=rng.choice((None, "stop", "error")),
        attempts=rng.choice((None, 1, 2)),
        started_at=rng.choice((started, None)),
        ended_at=rng.choice((ended, None)),
        duration_seconds=rng.choice((None, 0.5, 3.25, 10.0)),
        cost_usd=rng.choice((None, 0.01, 0.25)),
        usage=rng.choice(_PROPERTY_USAGES),
        tool_seconds=rng.choice((None, 1.5)),
        generation_seconds=rng.choice((None, 0.75)),
        error=rng.choice((None, "exit code 1", "provider error: 402")),
    )


def _random_state(rng: random.Random, run_id: str) -> RunState:
    stages = [_random_stage(rng, index) for index in range(rng.randint(0, 3))]
    gates = []
    for index in range(rng.randint(0, 2)):
        gates.append(
            GateOutcome(
                key=rng.choice(("suite", "lint", "build")),
                command=rng.choice(
                    (
                        ["uv", "run", "--frozen", "pytest"],
                        ["uv", "run", "--frozen", "pytest", "--ignore", "a b"],
                    )
                ),
                tree=f"tree-{index}",
                status=rng.choice((PASSED, GATE_FAILED)),
                stage=rng.choice(("implement", "record")),
                at=f"2026-12-08T09:0{index}:00Z",
                exit_code=rng.choice((None, 0, 1)),
                duration_seconds=rng.choice((None, 1.0, 42.5)),
                summary=rng.choice(("", "412 passed", "1 failed")),
            )
        )
    return RunState(
        run_id=run_id,
        workflow=rng.choice(("prompt", "implement", "review", "fix", "preflight")),
        created_at="2026-12-08T09:00:00Z",
        repo_root=rng.choice(("/home/me/wt-a", "/home/me/wt-b", "")),
        status=rng.choice(_PROPERTY_STATUSES),
        git={"branch": rng.choice(("10-OB2.1", "main")), "base": "main"},
        task={"phase": "10", "epic": "OB2", "task": "OB2.1"},
        pr=rng.choice(({}, {"number": 7}, {"test_verdict": "Fail"})),
        toolkit_version="2.1.3",
        config_hash="sha256:abc",
        stages=stages,
        gate_outcomes=gates,
    )


def _table_dump(base: Path) -> dict[str, list[dict[str, Any]]]:
    """Every row of every table, with ``meta.last_sync_at`` blanked (it moves per sync)."""
    dump: dict[str, list[dict[str, Any]]] = {}
    for table in obs.TABLES:
        rows = _read(base, table)
        if table == "meta":
            for row in rows:
                if row["key"] == obs.META_LAST_SYNC_AT:
                    row["value"] = "<stamp>"
        dump[table] = rows
    return dump


def test_sync_property(tmp_path: Path) -> None:
    """Seeded property run (pinned ``seed``/``numRuns`` above) over generated trees.

    Invariants for every sample: the index mirrors the tree (one ``repos`` row per slug
    directory, one ``runs`` row per ``state.json``); ``outcome``/``reason`` stay in their
    closed vocabularies and ``is_active`` is 0/1; all eight totals columns equal the
    derivation recomputed from the record; a second full sync is a no-op (idempotent); and
    no ``state.json`` byte changes across either sync.
    """
    rng = random.Random(SYNC_PROPERTY_SEED)

    for case in range(SYNC_PROPERTY_RUNS):
        base = tmp_path / f"case-{case}" / "state"
        slugs = rng.sample(_PROPERTY_SLUGS, rng.randint(1, len(_PROPERTY_SLUGS)))
        written: dict[tuple[str, str], RunState] = {}
        for slug in slugs:
            for run_index in range(rng.randint(0, 3)):
                run_id = f"2026120{run_index + 1}T090000Z-{slug}-{case}"
                record = _random_state(rng, run_id)
                _write_run(base, slug, run_id, record)
                written[(slug, run_id)] = record

        # A slug directory exists only once something was written under it, so the repo
        # rows mirror the directories the tree actually has.
        slugs = [slug for slug in slugs if any(key[0] == slug for key in written)]
        before = _snapshot(base)
        result = obs.sync(base, full=True)
        assert result.synced == len(written), case
        assert _snapshot(base) == before, case

        runs = {(row["repo_slug"], row["run_id"]): row for row in _read(base, "runs")}
        assert set(runs) == set(written), case
        assert {row["slug"] for row in _read(base, "repos")} == set(slugs), case

        for (slug, run_id), record in written.items():
            row = runs[(slug, run_id)]
            stages = record.stages
            totals = record.totals()
            assert row["outcome"] in OUTCOMES, case
            assert row["reason"] is None or row["reason"] in REASONS, case
            assert row["is_active"] in (0, 1), case
            assert row["cost_usd"] == pytest.approx(totals["cost_usd"]), case
            assert row["input_tokens"] == totals["input_tokens"], case
            assert row["output_tokens"] == totals["output_tokens"], case
            assert row["total_tokens"] == sum(
                int((stage.usage or {}).get("total_tokens", 0) or 0) for stage in stages
            ), case
            assert row["cache_read"] == sum(
                int((stage.usage or {}).get("cache_read", 0) or 0) for stage in stages
            ), case
            assert row["duration_seconds"] == pytest.approx(
                sum(float(stage.duration_seconds or 0.0) for stage in stages)
            ), case
            assert (row["is_active"] == 1) == (row["outcome"] == "running"), case

        first = _table_dump(base)
        obs.sync(base, full=True)
        assert _table_dump(base) == first, case
        assert _snapshot(base) == before, case

        # Remove a run and (sometimes) a whole slug: the index must follow the tree.
        for slug, run_id in list(written):
            if rng.random() < 0.4:
                directory = base / slug / "runs" / run_id
                _state_json(directory).unlink()
                directory.rmdir()
                del written[(slug, run_id)]
        removed_slug = rng.random() < 0.3
        if removed_slug:
            slug = rng.choice(slugs)
            shutil.rmtree(base / slug)
            slugs = [name for name in slugs if name != slug]
            written = {key: value for key, value in written.items() if key[0] != slug}

        obs.sync(base, full=True)
        assert {
            (row["repo_slug"], row["run_id"]) for row in _read(base, "runs")
        } == set(written), case
        assert {row["slug"] for row in _read(base, "repos")} == set(slugs), case
