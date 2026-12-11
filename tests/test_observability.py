"""Contract tests for the derived SQLite index and its query views (10-OB2.1, 10-OB2.2).

``sync`` is a function over a fixture state tree, so everything the design claims about the
index is provable from files and rows — no Pi model, no workflow run and no network
(docs/specs/run-observability.md §12, docs/specs/07-quality.md §15). The tests are the
executable form of §4 (storage: one WAL database per state root, one writer, a short
dedicated sync lock), §4.1 (the whole-root walk, §5's five tables, §4.1's eight-column totals
derivation, the mtime-skip/``--full`` boundary, run- and repo-level delete-on-rescan, the ISO
start stamp), §5 (the DDL, ``repos.root``, the JSON-encoded ``gate_outcomes.command`` and the
``(repo_slug, run_id, ordinal)`` identity that lets a multi-command gate group be indexed),
§8 (``is_active`` from the read-only probe) and §9 (corrupt DB, both old-cache triggers, a
run's ``ValueError`` *and* ``IntegrityError`` counting one unreadable run while
``ProgrammingError`` escapes), and of the pinned rules in docs/specs/08-decisions.md §17
Z92 and Z106.

The second half is the four query views (§7, §7.1, Z105): aggregation correctness on a
seeded index with hand-calculated numbers, the seven-UTC-day window at both edges with the
injected ``today``, the reason-carrying failures predicate and its single failing stage/gate,
the inclusive ``since``/``until`` bounds and the ``reason``/``repo`` filters, the
deterministic order, and the purity/immutability contract (SELECT-only over the caller's
connection, no write, frozen containers).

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
from collections.abc import Iterator
from dataclasses import FrozenInstanceError, is_dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from aidw import lock
from aidw import observability as obs
from aidw import state as state_module
from aidw.outcome import OUTCOMES, REASONS
from aidw.state import (
    ABORTED,
    BLOCKED,
    FAILED,
    GATE_FAILED,
    PASSED,
    RUNNING,
    SKIPPED,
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
    key: str = "suite",
    tree: str = "tree-abc123",
    stage: str = "record",
    at: str = "2026-12-08T09:10:00Z",
    exit_code: int = 0,
    summary: str = "412 passed",
) -> GateOutcome:
    """One verification gate whose command carries an argument with a space (Z92(i)).

    ``key``/``tree``/``stage``/``at`` are keyword arguments so a test can build the
    multi-command gate group that repeats ``(key, tree, at)`` (Z106) — the one shape the old
    identity could not index.
    """
    return GateOutcome(
        key=key,
        command=command
        or [
            "uv",
            "run",
            "--frozen",
            "pytest",
            "--ignore",
            "docs/implementation results",
        ],
        tree=tree,
        status=status,
        stage=stage,
        at=at,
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
    """§5's DDL cell for cell: column names, order and primary key (drift pin).

    ``gate_outcomes.ordinal`` sits immediately after ``run_id`` and is part of the key,
    matching §5's amended DDL and ``(repo_slug, run_id, ordinal)`` (Z106(a)/(b)). The pin
    asserts the exact order rather than a set: the ordinal's *position* is what makes the
    columns read like their own primary key, the way ``stages`` does.
    """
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
            "ordinal",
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
        "gate_outcomes": ["repo_slug", "run_id", "ordinal"],
    }

    # The code's own declaration, not only the generated DDL: §5's identity, and the version
    # the old caches are replaced against (Z106). The bump is pinned as "not the identity's
    # predecessor" rather than as a literal: the ordinal changed the DDL, so a cache written
    # under the old key must never be reused, and a future bump must not have to edit this
    # line (the same reason no other assertion restates the version's value).
    assert obs._PRIMARY_KEYS["gate_outcomes"] == ("repo_slug", "run_id", "ordinal")
    assert obs.INDEX_SCHEMA_VERSION != "1"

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


# --------------------------------------------------------------------------- #
# §5 / Z106: the ``gate_outcomes`` identity is the run's 0-based list position
# --------------------------------------------------------------------------- #


def _multi_command_group(
    *, key: str = "lint", stage: str = "pr", at: str = "2026-12-06T07:51:48Z"
) -> list[GateOutcome]:
    """The ``lint`` gate at stage ``pr``: three commands, two recorded in the same second.

    This is exactly the shape that aborted a sync under the old ``(repo_slug, run_id, key,
    tree, at)`` key (Z106): one key, one tree, one ``at``, three different commands. It is
    not lint-specific — the same shape is legal for any multi-command gate group — but it is
    the recorded instance the identity was re-derived from.
    """
    shared = {"key": key, "tree": "tree-c840", "stage": stage, "at": at}
    return [
        _gate(
            PASSED,
            ["uv", "run", "aidw", "doctor"],
            summary="doctor: 3 ok",
            **shared,
        ),
        _gate(
            PASSED,
            ["uv", "run", "aidw", "agents", "validate", "--strict"],
            summary="14 agents valid",
            **shared,
        ),
        _gate(
            PASSED,
            ["uv", "run", "aidw", "prompts", "check"],
            summary="prompts ok",
            **shared,
        ),
    ]


def test_a_multi_command_gate_group_indexes_every_outcome_with_its_ordinal(
    tmp_path: Path,
) -> None:
    """Two outcomes differing only in ``command``/``summary`` are two rows, ordinals 0/1 (§5).

    The identity is the outcome's position in the run's append-ordered list, so the sync
    completes instead of hitting ``IntegrityError`` on the second row, and the rest of the
    tree is indexed exactly as before (Z106(a), §12's index bullet).
    """
    base = _base(tmp_path)
    outcomes = _multi_command_group()
    _write_run(base, BASE_SLUG, RUN_ID, _record(gate_outcomes=outcomes))
    _write_run(base, OTHER_SLUG, OTHER_RUN_ID, _record(run_id=OTHER_RUN_ID))

    result = obs.sync(base)

    assert result == obs.SyncResult(synced=2)
    rows = sorted(
        _read(base, "gate_outcomes", "WHERE run_id = ?", (RUN_ID,)),
        key=lambda row: row["ordinal"],
    )
    assert [row["ordinal"] for row in rows] == [0, 1, 2]
    # The ordinal is the list position, so the command at ordinal N is list entry N.
    assert [json.loads(row["command"]) for row in rows] == [
        list(outcome.command) for outcome in outcomes
    ]
    assert [row["summary"] for row in rows] == [outcome.summary for outcome in outcomes]
    # The repeated columns are ordinary columns now, not the identity.
    assert {(row["key"], row["tree"], row["at"]) for row in rows} == {
        ("lint", "tree-c840", "2026-12-06T07:51:48Z")
    }
    # The other repo's run is untouched by the group's shape.
    assert [
        row["run_id"]
        for row in _read(base, "gate_outcomes", "WHERE repo_slug = ?", (OTHER_SLUG,))
    ] == [OTHER_RUN_ID]


def test_a_two_row_gate_group_indexes_both_with_ordinals_zero_and_one(
    tmp_path: Path,
) -> None:
    """The minimal motivating case, pinned on its own: same ``(key, tree, at)``, ordinals 0/1."""
    base = _base(tmp_path)
    shared = {"key": "lint", "tree": "tree-c840", "stage": "pr", "at": "2026-12-06T07:51:48Z"}
    first = _gate(
        PASSED,
        ["uv", "run", "aidw", "agents", "validate", "--strict"],
        summary="14 agents valid",
        **shared,
    )
    second = _gate(
        PASSED,
        ["uv", "run", "aidw", "prompts", "check"],
        summary="prompts ok",
        **shared,
    )
    _write_run(base, BASE_SLUG, RUN_ID, _record(gate_outcomes=[first, second]))

    result = obs.sync(base)

    assert (result.synced, result.unreadable) == (1, 0)
    rows = sorted(_read(base, "gate_outcomes"), key=lambda row: row["ordinal"])
    assert [(row["ordinal"], json.loads(row["command"])) for row in rows] == [
        (0, first.command),
        (1, second.command),
    ]


def test_the_failures_detail_breaks_a_gate_tie_on_the_smallest_ordinal(
    tmp_path: Path,
) -> None:
    """A ``(key, tree, at)`` tie resolves to the row recorded first (§7.1, Z106(c)).

    Two runs carry the same red gate pair in opposite list order, and the two rows differ
    only in ``status``, so the single detail each run names is a function of position: the
    smallest ordinal wins, never the sorter's whim and never a status precedence §7 does not
    state. The old key made this tie unrepresentable, so the SQL had nothing to break it on.
    """
    base = _base(tmp_path)
    first_run = "20261208T120000Z-tie-first-implement"
    second_run = "20261208T130000Z-tie-second-implement"
    shared = {"key": "lint", "tree": "tree-c840", "stage": "pr", "at": "2026-12-06T07:51:48Z"}
    failed = _gate(
        GATE_FAILED,
        ["uv", "run", "aidw", "doctor"],
        exit_code=1,
        summary="1 failed",
        **shared,
    )
    skipped = _gate(
        SKIPPED,
        ["uv", "run", "aidw", "prompts", "check"],
        summary="not run",
        **shared,
    )
    _write_run(
        base,
        BASE_SLUG,
        first_run,
        _record(
            run_id=first_run,
            created_at="2026-12-08T12:00:00Z",
            status=BLOCKED,
            gate_outcomes=[failed, skipped],
        ),
    )
    _write_run(
        base,
        BASE_SLUG,
        second_run,
        _record(
            run_id=second_run,
            created_at="2026-12-08T13:00:00Z",
            status=BLOCKED,
            gate_outcomes=[skipped, failed],
        ),
    )

    obs.sync(base)

    conn = _connect(base)
    try:
        view = obs.failures(conn)
    finally:
        conn.close()
    details = {
        (run.repo_slug, run.run_id): run.detail for group in view.groups for run in group.runs
    }
    assert {
        key: (detail.source, detail.name, detail.status)
        for key, detail in details.items()
    } == {
        (BASE_SLUG, first_run): (obs.DETAIL_GATE, "lint", GATE_FAILED),
        (BASE_SLUG, second_run): (obs.DETAIL_GATE, "lint", SKIPPED),
    }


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


#: §5's **pre-10-OB2.1a** ``gate_outcomes`` DDL — keyed on ``(repo_slug, run_id, key, tree,
#: at)``, with no ``ordinal`` column. Written out by hand rather than derived from the code
#: under test, so the test states the old shape instead of asking the new code what it was.
_V1_GATE_OUTCOMES_DDL = (
    "CREATE TABLE IF NOT EXISTS gate_outcomes ("
    " repo_slug TEXT, run_id TEXT, key TEXT, command TEXT, tree TEXT, status TEXT,"
    " stage TEXT, at TEXT, exit_code INTEGER, duration_seconds REAL, summary TEXT,"
    " PRIMARY KEY (repo_slug, run_id, key, tree, at))"
)


def _write_old_cache(base: Path, *, schema_version: str | None) -> None:
    """Lay down a cache in the previous identity's shape, as the two §9 states leave it.

    ``schema_version`` writes the stored ``meta`` row — a cache from an older toolkit. ``None``
    leaves ``meta`` empty, which is what a failed first build leaves when its rows roll back
    after ``_create_schema`` committed the DDL (Z106(d)). The ``scratch`` table is the
    sentinel: only a whole-file replacement removes it, an in-place repair would keep it.
    """
    base.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(base / obs.DB_FILENAME))
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        for statement in obs.SCHEMA_STATEMENTS:
            # The other four tables are not what the trigger is about; the identity under test
            # is the v1 ``gate_outcomes`` DDL hand-written below.
            if "gate_outcomes" not in statement:
                conn.execute(statement)
        conn.execute(_V1_GATE_OUTCOMES_DDL)
        conn.execute("CREATE TABLE scratch (a TEXT)")
        conn.execute("INSERT INTO scratch VALUES ('kept only if the file was repaired')")
        if schema_version is not None:
            conn.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?)",
                (obs.META_SCHEMA_VERSION, schema_version),
            )
        conn.commit()
    finally:
        conn.close()


def _table_names(base: Path) -> set[str]:
    conn = _connect(base)
    try:
        return {
            str(row[0])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    finally:
        conn.close()


def test_a_versioned_old_cache_rebuilds_whole_with_the_ordinal_identity(
    tmp_path: Path,
) -> None:
    """§9's first trigger, against the real old cache: a stored version of ``"1"``.

    No migration and no ``ALTER TABLE``: the file a previous toolkit wrote is replaced whole
    and rebuilt with ``ordinal`` in the key, so an old cache rebuilds itself on open.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    _write_old_cache(base, schema_version="1")

    result = obs.sync(base)

    assert (result.synced, result.unreadable) == (1, 0)
    assert _meta(base)[obs.META_SCHEMA_VERSION] == obs.INDEX_SCHEMA_VERSION
    assert [row["ordinal"] for row in _read(base, "gate_outcomes")] == [0]
    assert "scratch" not in _table_names(base)  # the file was recreated, never repaired


def test_a_cache_with_tables_but_no_schema_version_row_is_replaced_whole(
    tmp_path: Path,
) -> None:
    """§9's second trigger: the DDL committed and the ``meta`` rows rolled back (Z106(d)).

    Without the trigger this file is unusable in a way ``_stored_schema_version`` cannot see
    — it answers ``None`` exactly as a fresh DB does — so every later sync would raise
    ``OperationalError: no such column: ordinal`` until a human deleted it.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    _write_old_cache(base, schema_version=None)

    result = obs.sync(base)

    assert (result.synced, result.unreadable) == (1, 0)
    assert _meta(base)[obs.META_SCHEMA_VERSION] == obs.INDEX_SCHEMA_VERSION
    assert _one(base, "gate_outcomes")["ordinal"] == 0
    assert "scratch" not in _table_names(base)  # replaced whole, not repaired in place


@pytest.mark.parametrize("missing_table", obs.TABLES)
def test_readonly_open_rejects_any_missing_index_table(
    tmp_path: Path, missing_table: str
) -> None:
    """§9/Z107(e): the lock-timeout reader refuses every partial index, not just ``stages``.

    The CLI regression exercises a renderer-visible missing ``stages`` table. This direct
    contract test covers the full ``open_db_readonly`` probe: a peer can leave any one of
    the five index tables absent, and the reader must refuse the partial cache before a
    view-specific query turns it into an uncaught SQLite error.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    obs.sync(base)

    conn = sqlite3.connect(obs.db_path(base))
    try:
        conn.execute(f"DROP TABLE {missing_table}")
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(obs.IndexUnavailable, match=f"missing table\\(s\\): {missing_table}"):
        obs.open_db_readonly(base)


def _rename_runs_column(base: Path) -> None:
    """Drift the old probes could not see: the tables and the version stay current."""
    conn = sqlite3.connect(obs.db_path(base))
    try:
        conn.execute("ALTER TABLE runs RENAME COLUMN cost_usd TO cost_usd_moved")
        conn.commit()
    finally:
        conn.close()


def _column_names_of(base: Path, table: str) -> list[str]:
    """The stored column order of one index table, read without the code under test."""
    conn = _connect(base)
    try:
        return [str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})")]
    finally:
        conn.close()


def _declared_columns(table: str) -> list[str]:
    return [name for name, _ in obs._COLUMNS[table]]


def test_a_cache_with_a_renamed_column_is_rebuilt_whole(tmp_path: Path) -> None:
    """§9's third trigger (Z111): a column the DDL names and the file lost is drift.

    The state Z110(g) could only contain: tables present, ``meta.schema_version`` current,
    one column renamed by a hand edit. ``CREATE TABLE IF NOT EXISTS`` is a no-op for it, so
    before Z111 every sync died on ``table runs has no column named cost_usd`` and the only
    recovery was deleting the file by hand. The column set is now part of what opening
    validates, which makes the delete-safe whole-file replacement apply — proven by
    ``scratch``, the table an in-place repair would keep.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    obs.sync(base)
    conn = sqlite3.connect(obs.db_path(base))
    try:
        conn.execute("CREATE TABLE scratch (a TEXT)")
        conn.commit()
    finally:
        conn.close()
    _rename_runs_column(base)

    result = obs.sync(base, full=True)

    assert (result.synced, result.unreadable) == (1, 0)
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]
    assert _one(base, "runs")["cost_usd"] == _record().totals()["cost_usd"]
    assert "scratch" not in _table_names(base)  # replaced whole, never repaired in place


def test_a_cache_with_an_unexpected_column_is_drift_too(tmp_path: Path) -> None:
    """A column the file added is not the declared schema either: the file is foreign."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    obs.sync(base)
    conn = sqlite3.connect(obs.db_path(base))
    try:
        conn.execute("ALTER TABLE stages ADD COLUMN hand_edit TEXT")
        conn.commit()
    finally:
        conn.close()

    result = obs.sync(base, full=True)

    assert result.synced == 1
    assert _column_names_of(base, "stages") == _declared_columns("stages")


def test_a_missing_table_is_not_column_drift(tmp_path: Path) -> None:
    """Only *present* tables are compared, so #296's fresh-stamp refusal still stands.

    A missing table is the one shape ``CREATE TABLE IF NOT EXISTS`` does heal, and it has an
    owner on each path already; calling it drift would route the read side through a rebuild
    it must not attempt and would replace review follow-up #296's ``missing table(s)``
    refusal with a whole-file rebuild.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    obs.sync(base)
    conn = sqlite3.connect(obs.db_path(base))
    try:
        conn.execute("DROP TABLE stages")
        conn.commit()
    finally:
        conn.close()

    conn = _connect(base)
    try:
        assert obs._column_drift(conn) is None
    finally:
        conn.close()
    with pytest.raises(obs.IndexUnavailable, match="missing table\\(s\\): stages"):
        obs.open_db_readonly(base)


def test_readonly_open_rejects_a_renamed_column(tmp_path: Path) -> None:
    """Z111: the read contract includes the columns, so a drifted file is refused unread."""
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    obs.sync(base)
    _rename_runs_column(base)

    with pytest.raises(obs.IndexUnavailable, match="missing column\\(s\\): cost_usd"):
        obs.open_db_readonly(base)


def test_is_stale_notices_a_renamed_column(tmp_path: Path) -> None:
    """Z111, read side: drift is rebuild-due even when the mtime rule calls the file fresh.

    The same trap ``test_is_stale_fails_open_toward_rebuild_on_a_version_mismatch`` covers
    one level up: ``state.json`` older than the stamp, so the mtime rule answers "not
    stale" — yet every query against the file raises. Staleness here means "cannot answer",
    and the answer is the lazy sync's whole-file replacement (Z108(a)'s fail-open rule).
    """
    base = _base(tmp_path)
    run_directory = _write_run(base, BASE_SLUG, RUN_ID, _record())
    obs.sync(base)
    past = datetime.now(timezone.utc).timestamp() - 3600
    os.utime(_state_json(run_directory), (past, past))
    _rename_runs_column(base)

    assert obs.is_stale(base) is True

    # The stale answer is the healing one: the next sync replaces the file whole, so the
    # rows are re-read into the declared columns (a rebuilt file carries no stamp, which is
    # why every run is due again rather than skipped).
    assert obs.sync(base).synced == 1
    assert _column_names_of(base, "runs") == _declared_columns("runs")
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]


def test_read_guard_translates_driver_errors_but_not_a_code_defect(tmp_path: Path) -> None:
    """§9/Z108(b): a damaged index is the refusal; a wrong statement keeps its traceback.

    ``read_guard`` is what turns an error only the query can hit — a cache whose tables and
    schema version are current but which lost a column — into the one exit-1 refusal a view
    is allowed. ``ProgrammingError`` is excluded for the reason §9's per-run savepoint
    excludes it: a wrong statement or placeholder count raises it too, and a code defect
    must never be reported as damaged evidence.
    """
    base = _base(tmp_path)

    with pytest.raises(obs.IndexUnavailable, match="cannot read"):
        with obs.read_guard(base):
            raise sqlite3.OperationalError("no such column: r.cost_usd")

    with pytest.raises(sqlite3.ProgrammingError):
        with obs.read_guard(base):
            raise sqlite3.ProgrammingError("incorrect number of bindings supplied")


def test_is_stale_fails_open_toward_rebuild_on_a_version_mismatch(
    tmp_path: Path,
) -> None:
    """A v1 cache with a fresh stamp is stale anyway (§9's first trigger, read side).

    The upgrade state's exact trap: ``meta.schema_version = '1'`` with a
    ``last_sync_at`` newer than every ``state.json`` mtime, so the mtime rule alone
    answers "not stale" — yet every read against the old identity raises
    ``no such column: g.ordinal``. The version check routes the file through the lazy
    sync's whole-file replacement instead of the reader's traceback.
    """
    base = _base(tmp_path)
    run_directory = _write_run(base, BASE_SLUG, RUN_ID, _record())
    _write_old_cache(base, schema_version="1")
    # Pin the run's state.json before the stamp: the mtime rule alone must say "not stale".
    past = datetime.now(timezone.utc).timestamp() - 3600
    os.utime(_state_json(run_directory), (past, past))
    fresh = datetime.now(timezone.utc).strftime(STAMP_FORMAT)
    conn = sqlite3.connect(base / obs.DB_FILENAME)
    try:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            (obs.META_LAST_SYNC_AT, fresh),
        )
        conn.commit()
    finally:
        conn.close()

    assert obs.is_stale(base) is True

    # The stale answer is the healing one: the next sync replaces the file whole.
    obs.sync(base)
    assert _meta(base)[obs.META_SCHEMA_VERSION] == obs.INDEX_SCHEMA_VERSION


def test_a_fresh_db_is_not_treated_as_an_interrupted_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A genuinely fresh DB (no tables yet) passes untouched — the two ``None``s differ (§9).

    ``_stored_schema_version`` answers ``None`` for the fresh file *and* for the meta-less
    old cache, so the condition is the tables, not the version. An empty file is the fresh
    case exactly: sqlite opens it and creates the schema on demand.
    """
    base = _base(tmp_path)
    discarded: list[Path] = []
    # If the fresh path took the replacement branch, the retry would raise here too — the spy
    # keeps the assertion about *which* path ran, not just that the sync ended.
    monkeypatch.setattr(obs, "_discard_db", lambda path: discarded.append(path))
    base.mkdir(parents=True, exist_ok=True)
    (base / obs.DB_FILENAME).write_bytes(b"")

    result = obs.sync(base)

    assert discarded == []
    assert result == obs.SyncResult()
    assert _meta(base)[obs.META_SCHEMA_VERSION] == obs.INDEX_SCHEMA_VERSION
    assert set(obs.TABLES) <= _table_names(base)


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


def test_a_constraint_violation_is_one_unreadable_run_with_its_rows_intact(
    tmp_path: Path,
) -> None:
    """Z106(b): an ``IntegrityError`` joins the per-run guard, not the aborted transaction.

    Two stages of one name is the class ``load`` cannot refuse: Z95 validates each entry's
    shape, not their uniqueness, so the ``stages`` primary key is the first place it can be
    noticed. One such run must be one ``unreadable`` with its previously indexed rows intact
    (the Z95 savepoint precedent), the other runs still synced, and the transaction intact.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    _write_run(base, OTHER_SLUG, OTHER_RUN_ID, _record(run_id=OTHER_RUN_ID))
    duplicated_id = "20261208T110000Z-duplicate-implement"
    one_stage = StageRecord(
        name="test",
        agent="implementer",
        model="anthropic/claude-opus-4.5",
        status=SUCCEEDED,
        duration_seconds=1.0,
    )
    directory = _write_run(
        base,
        BASE_SLUG,
        duplicated_id,
        _record(
            run_id=duplicated_id,
            created_at="2026-12-08T11:00:00Z",
            stages=[one_stage],
            gate_outcomes=[],
        ),
    )
    assert obs.sync(base).synced == 3
    assert _one(base, "stages", "WHERE run_id = ?", (duplicated_id,))["name"] == "test"

    damaged = json.loads(_state_json(directory).read_text(encoding="utf-8"))
    damaged["stages"].append(dict(damaged["stages"][0]))
    _state_json(directory).write_text(json.dumps(damaged), encoding="utf-8")
    # The premise, asserted rather than assumed: `load` accepts the record.
    assert len(state_module.load(directory).stages) == 2

    # ``full=True`` so the timing of the mtime rule is not what the test exercises.
    result = obs.sync(base, full=True)

    assert (result.synced, result.unreadable) == (2, 1)
    # Every other run is still indexed, in both repos...
    assert {(row["repo_slug"], row["run_id"]) for row in _read(base, "runs")} == {
        (BASE_SLUG, RUN_ID),
        (OTHER_SLUG, OTHER_RUN_ID),
        (BASE_SLUG, duplicated_id),
    }
    assert len(_read(base, "gate_outcomes", "WHERE run_id = ?", (RUN_ID,))) == 1
    # ...and the run the constraint refused kept its earlier rows, never half-written by
    # the ``_delete_run`` the savepoint rolled back.
    assert [
        row["name"]
        for row in _read(base, "stages", "WHERE run_id = ?", (duplicated_id,))
    ] == ["test"]
    assert _one(base, "stages", "WHERE run_id = ?", (duplicated_id,))[
        "duration_seconds"
    ] == 1.0


def test_a_programming_error_still_escapes_the_per_run_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Z94/Z97/Z106: a wrong statement is a code defect, never counted as damaged evidence.

    A wrong placeholder count raises ``sqlite3.ProgrammingError`` — the same class a wrongly
    typed value used to raise before Z97's bind helpers — so this pins the guard's *scope*,
    not only its happy path: were the catch widened to ``DatabaseError``/``Exception``, the
    sync below would quietly report one ``unreadable`` run and this test would fail.
    """
    base = _base(tmp_path)
    _write_run(base, BASE_SLUG, RUN_ID, _record())
    real_insert_sql = obs._insert_sql

    def broken(table: str) -> str:
        if table == "stages":
            # Three columns and three placeholders, so sqlite compiles the statement — the
            # defect is exposed at bind time, where the driver raises ``ProgrammingError``
            # ("Incorrect number of bindings supplied").
            return "INSERT INTO stages (repo_slug, run_id, name) VALUES (?, ?, ?)"
        return real_insert_sql(table)

    monkeypatch.setattr(obs, "_insert_sql", broken)

    with pytest.raises(sqlite3.ProgrammingError):
        obs.sync(base)

    # Nothing was counted and nothing was written: the whole transaction rolled back.
    assert _read(base, "runs") == []
    assert _read(base, "stages") == []
    assert _read(base, "gate_outcomes") == []

    # The failure left no unusable cache behind: the next sync indexes the run normally.
    monkeypatch.undo()
    assert obs.sync(base).synced == 1
    assert [row["run_id"] for row in _read(base, "runs")] == [RUN_ID]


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
    derivation recomputed from the record; every ``gate_outcomes`` row's ``ordinal`` is its
    position in the record's list and the row set is exactly that list (Z106(a)); a second
    full sync is a no-op (idempotent); and no ``state.json`` byte changes across either sync.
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
        gate_rows = _read(base, "gate_outcomes")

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

            # §5 / Z106(a): ``ordinal`` is the record's 0-based list position, recomputed on
            # every rescan — so a repeated ``(key, tree, at)`` indexes every row and the
            # record's order is the index's order.
            own_gates = sorted(
                (
                    gate_row
                    for gate_row in gate_rows
                    if (gate_row["repo_slug"], gate_row["run_id"]) == (slug, run_id)
                ),
                key=lambda gate_row: gate_row["ordinal"],
            )
            assert [gate_row["ordinal"] for gate_row in own_gates] == list(
                range(len(record.gate_outcomes))
            ), case
            assert [
                json.loads(gate_row["command"]) for gate_row in own_gates
            ] == [list(outcome.command) for outcome in record.gate_outcomes], case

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


# --------------------------------------------------------------------------- #
# The four query views (10-OB2.2, docs/specs/run-observability.md §7, §7.1, Z105)
# --------------------------------------------------------------------------- #

#: The injected "today" (§7.1, Z105(c)). Every window assertion is relative to it, so no
#: test stubs the clock: ``summary`` takes ``today`` as a keyword-only argument.
QUERY_TODAY = date(2026, 12, 8)

QUERY_OPUS = "anthropic/claude-opus-4.5"
QUERY_GPT = "openai/gpt-5"
#: A model whose only stage row has NULL counters, for the coalescing pin (§7, Z93).
QUERY_GPT_MINI = "openai/gpt-5-mini"

SUCCEEDED_RUN = "20261208T090000Z-10-OB2.2-implement"
REVIEW_RUN = "20261208T120000Z-10-OB2.2-review"
PROMPT_RUN = "20261202T080000Z-10-OB2.2-prompt"
LIVE_RUN = "20261208T150000Z-10-OB2.2-fix"
DEAD_RUN = "20261208T160000Z-10-OB2.2-fix"
STAGE_ERROR_RUN = "20261207T100000Z-10-OB2.2-implement"
TEST_FAILED_RUN = "20261208T180000Z-10-OB2.2-implement"
TIE_A_RUN = "20261206T090000Z-10-OB2.2-fix"
TIE_B_RUN = "20261206T090000Z-10-OB2.1-fix"
#: ``QUERY_TODAY - 7``: a failure outside the seven-day recent window and inside every
#: ``failures`` view, so the window edges are observable at both ends.
OLD_RUN = "20261201T090000Z-10-OB2.2-fix"

#: Worktree paths for the live/dead ``running`` pair. No git repository is needed: the lock
#: is keyed on the resolved path, so ``lock.acquire``/``is_held`` agree without one.
LIVE_WORKTREE = Path("/workspace/live-task")
DEAD_WORKTREE = Path("/workspace/dead-task")


def _query_stage(
    name: str,
    *,
    model: str = QUERY_OPUS,
    status: str = SUCCEEDED,
    duration: float | None = 10.0,
    total_tokens: int = 12,
    cost: float = 0.10,
    error: str | None = None,
    stop_reason: str | None = "stop",
    usage: bool = True,
    artifacts: dict[str, Any] | None = None,
) -> StageRecord:
    """One stage with hand-set counters, so every aggregate below is checkable by eye."""
    return StageRecord(
        name=name,
        agent="implementer",
        model=model,
        status=status,
        exit_code=0,
        stop_reason=stop_reason,
        attempts=1,
        started_at="2026-12-08T09:00:00Z",
        ended_at="2026-12-08T09:00:10Z",
        duration_seconds=duration,
        usage={"total_tokens": total_tokens, "cost_usd": cost} if usage else None,
        error=error,
        artifacts={} if artifacts is None else artifacts,
    )


def _query_gate(key: str, status: str = GATE_FAILED, *, stage: str = "record") -> GateOutcome:
    """One recorded gate outcome; its key is what ``failures`` names when it is red."""
    return GateOutcome(
        key=key,
        command=["uv", "run", "--frozen", "pytest"],
        tree=f"tree-{key}",
        status=status,
        stage=stage,
        at="2026-12-08T09:10:00Z",
        exit_code=0 if status == PASSED else 1,
        duration_seconds=1.0,
        summary="412 passed" if status == PASSED else "1 failed",
    )


def _seed_query_tree(base: Path) -> None:
    """Seed the index behind every query assertion, then ``sync`` it once.

    Hand-calculated fixtures (``created_at`` day in brackets)::

        repo        run                                   [day]     outcome      cost  tok  dur
        acme-aidt   SUCCEEDED_RUN  implement, OPUS x2      [12-08]   succeeded    0.15   18   15
        acme-aidt   REVIEW_RUN     review, GPT            [12-08]   failed       0.02    4    3
        acme-aidt   PROMPT_RUN     prompt, GPT-mini(NULL) [12-02]   blocked      0      0    0
        acme-aidt   TIE_A_RUN      fix, no stages         [12-06]   aborted      0      0    0
        acme-other  LIVE_RUN       fix, OPUS              [12-08]   running      0.01    3    2
        acme-other  DEAD_RUN       fix, no stages         [12-08]   interrupted  0      0    0
        acme-other  STAGE_ERROR_RUN implement, OPUS x2    [12-07]   failed       0.03   10    5
        acme-other  TEST_FAILED_RUN implement, no stages  [12-08]   blocked      0      0    0
        acme-other  TIE_B_RUN      fix, no stages         [12-06]   aborted      0      0    0
        acme-other  OLD_RUN        fix, no stages         [12-01]   failed       0      0    0

    The interesting properties are all in the *differences*: ``SUCCEEDED_RUN`` carries two
    stages (so a stage-scoped group must not double count the parent run), ``REVIEW_RUN`` has
    two red gates and a failing stage (gate wins, smallest key), ``STAGE_ERROR_RUN`` has two
    failing stages (smallest name), ``TIE_A_RUN``/``TIE_B_RUN`` share a ``created_at`` (the
    ``(repo_slug, run_id)`` tie-break), ``LIVE_RUN``/``DEAD_RUN`` split on the held lock, and
    ``OLD_RUN`` sits exactly one day outside the seven-day window.
    """
    _write_run(
        base,
        BASE_SLUG,
        SUCCEEDED_RUN,
        RunState(
            run_id=SUCCEEDED_RUN,
            workflow="implement",
            created_at="2026-12-08T09:00:00Z",
            repo_root="/workspace/succeeded",
            status=SUCCEEDED,
            stages=[
                _query_stage("impliment-task"),
                _query_stage("test", duration=5.0, total_tokens=6, cost=0.05),
            ],
            gate_outcomes=[_query_gate("suite", PASSED)],
        ),
    )
    _write_run(
        base,
        BASE_SLUG,
        REVIEW_RUN,
        RunState(
            run_id=REVIEW_RUN,
            workflow="review",
            created_at="2026-12-08T12:00:00Z",
            repo_root="/workspace/review",
            status=FAILED,
            stages=[
                _query_stage(
                    "task-review",
                    model=QUERY_GPT,
                    status=FAILED,
                    duration=3.0,
                    total_tokens=4,
                    cost=0.02,
                    error="exit code 1",
                )
            ],
            gate_outcomes=[_query_gate("suite"), _query_gate("build")],
        ),
    )
    _write_run(
        base,
        BASE_SLUG,
        PROMPT_RUN,
        RunState(
            run_id=PROMPT_RUN,
            workflow="prompt",
            created_at="2026-12-02T08:00:00Z",
            repo_root="/workspace/prompt",
            status=BLOCKED,
            # The author reported the block itself: ``author-blocked`` (§3.2), whose signals
            # live in ``gates``/``pr`` — tables §5 does not index — so the detail is None.
            stages=[
                _query_stage(
                    "author",
                    model=QUERY_GPT_MINI,
                    duration=None,
                    usage=False,
                    # A final text was produced, so §3.2's ``no-output`` (exit 0,
                    # succeeded, no ``out`` artifact) does not outrank ``author-blocked``.
                    artifacts={"out": "blocked: the task prompt is ambiguous"},
                )
            ],
        ),
    )
    _write_run(
        base,
        BASE_SLUG,
        TIE_A_RUN,
        RunState(
            run_id=TIE_A_RUN,
            workflow="fix",
            created_at="2026-12-06T09:00:00Z",
            repo_root="/workspace/tie-a",
            status=ABORTED,
        ),
    )
    _write_run(
        base,
        OTHER_SLUG,
        LIVE_RUN,
        RunState(
            run_id=LIVE_RUN,
            workflow="fix",
            created_at="2026-12-08T15:00:00Z",
            repo_root=str(LIVE_WORKTREE),
            status=RUNNING,
            stages=[_query_stage("fix", duration=2.0, total_tokens=3, cost=0.01)],
        ),
    )
    _write_run(
        base,
        OTHER_SLUG,
        DEAD_RUN,
        RunState(
            run_id=DEAD_RUN,
            workflow="fix",
            created_at="2026-12-08T16:00:00Z",
            repo_root=str(DEAD_WORKTREE),
            status=RUNNING,
        ),
    )
    _write_run(
        base,
        OTHER_SLUG,
        STAGE_ERROR_RUN,
        RunState(
            run_id=STAGE_ERROR_RUN,
            workflow="implement",
            created_at="2026-12-07T10:00:00Z",
            repo_root="/workspace/stage-error",
            status=FAILED,
            # No ``stop_reason == "error"`` anywhere: that would be rank-2 ``provider-error``
            # instead of rank-4 ``stage-error`` (§3.2).
            stages=[
                _query_stage(
                    "impliment-task",
                    status=FAILED,
                    duration=4.0,
                    total_tokens=8,
                    cost=0.03,
                    error="boom",
                ),
                _query_stage("test", status=FAILED, duration=1.0, total_tokens=2, cost=0.0),
            ],
        ),
    )
    _write_run(
        base,
        OTHER_SLUG,
        TEST_FAILED_RUN,
        RunState(
            run_id=TEST_FAILED_RUN,
            workflow="implement",
            created_at="2026-12-08T18:00:00Z",
            repo_root="/workspace/test-failed",
            status=BLOCKED,
            # ``test-failed`` (§3.2) reads ``pr.test_verdict`` — not indexed — so no detail.
            pr={"test_verdict": "Fail"},
        ),
    )
    _write_run(
        base,
        OTHER_SLUG,
        TIE_B_RUN,
        RunState(
            run_id=TIE_B_RUN,
            workflow="fix",
            created_at="2026-12-06T09:00:00Z",
            repo_root="/workspace/tie-b",
            status=ABORTED,
        ),
    )
    _write_run(
        base,
        OTHER_SLUG,
        OLD_RUN,
        RunState(
            run_id=OLD_RUN,
            workflow="fix",
            created_at="2026-12-01T09:00:00Z",
            repo_root="/workspace/old",
            status=FAILED,
        ),
    )

    # The live half of §8's live/dead split: `LIVE_RUN`'s worktree lock is held across the
    # sync, so `is_active` is 1; `DEAD_WORKTREE` has no lock file at all.
    with lock.acquire(base / OTHER_SLUG, LIVE_WORKTREE):
        obs.sync(base)


@pytest.fixture
def query_index(tmp_path: Path) -> Iterator[tuple[Path, sqlite3.Connection]]:
    """The seeded index and a **caller-owned** connection, as OB3.1/OB3.2 would open it."""
    base = _base(tmp_path)
    _seed_query_tree(base)
    conn = _connect(base)
    try:
        yield base, conn
    finally:
        conn.close()


def _stats_dict(view: obs.StatsView) -> dict[str, Any]:
    return view.to_dict()


def _group_tuples(groups: tuple[obs.StatGroup, ...]) -> list[tuple[str, float, int, float]]:
    return [
        (group.key, round(group.cost_usd, 6), group.total_tokens, group.duration_seconds)
        for group in groups
    ]


def test_stats_aggregates_cost_tokens_and_duration_by_model_day_and_workflow(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """All three §7 aggregations in the one §7.1 structure, hand-calculated.

    By model: OPUS 0.15+0.01+0.03+0.00 = 0.19 / 18+3+8+2 = 31 tokens / 15+2+4+1 = 22s;
    GPT 0.02/4/3; GPT-mini a NULL row coalesced to 0 (requirement 4). By day: 12-08 runs
    0.18/25/20, 12-07 0.03/10/5, and the stage-free runs 0. By workflow: implement
    (0.15+0.03)/28/20, fix 0.01/3/2, prompt 0, review 0.02/4/3.
    """
    _, conn = query_index

    view = obs.stats(conn)

    assert _group_tuples(view.by_model) == [
        (QUERY_OPUS, 0.19, 31, 22.0),
        (QUERY_GPT, 0.02, 4, 3.0),
        (QUERY_GPT_MINI, 0.0, 0, 0.0),
    ]
    assert _group_tuples(view.by_day) == [
        ("2026-12-01", 0.0, 0, 0.0),
        ("2026-12-02", 0.0, 0, 0.0),
        ("2026-12-06", 0.0, 0, 0.0),
        ("2026-12-07", 0.03, 10, 5.0),
        ("2026-12-08", 0.18, 25, 20.0),
    ]
    assert _group_tuples(view.by_workflow) == [
        ("fix", 0.01, 3, 2.0),
        ("implement", 0.18, 28, 20.0),
        ("prompt", 0.0, 0, 0.0),
        ("review", 0.02, 4, 3.0),
    ]
    # §7.1: one structure carries all three groupings and all three metrics — no ``--by`` or
    # ``--metric`` selection happens in the query.
    assert set(_stats_dict(view)) == {"by_model", "by_day", "by_workflow"}


def test_stats_preserves_the_sql_sum_precision_for_model_costs(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """The model grouping returns ``SUM(stages.cost_usd)`` without inventing rounding.

    The persisted run total is a separately-derived, six-decimal value, but §7's model
    grouping is explicitly stage-scoped.  A sub-microdollar fixture distinguishes the SQL
    sum (five stages × 0.0000003 = 0.0000015) from a presentation rounding to six decimals.
    """
    _, conn = query_index
    conn.execute(
        "UPDATE stages SET cost_usd = ? WHERE model = ?",
        (0.0000003, QUERY_OPUS),
    )
    conn.commit()

    opus = {group.key: group for group in obs.stats(conn).by_model}[QUERY_OPUS]

    assert opus.cost_usd == pytest.approx(0.0000015, abs=1e-15)


def test_stats_groups_ascend_by_key_not_by_magnitude(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """Z105(g): key order, so equal inputs give byte-equal structures.

    ``fix`` (0.01) precedes ``implement`` (0.18) and the NULL model precedes the others by
    name: a magnitude order would move both whenever a number changed.
    """
    _, conn = query_index

    view = obs.stats(conn)

    assert [group.key for group in view.by_workflow] == sorted(
        group.key for group in view.by_workflow
    )
    assert [group.key for group in view.by_model] == sorted(
        group.key for group in view.by_model
    )
    assert [group.key for group in view.by_day] == sorted(
        group.key for group in view.by_day
    )
    costs = {group.key: group.cost_usd for group in view.by_workflow}
    assert costs["fix"] < costs["implement"]


def test_stats_coalesces_an_all_null_sum_to_zero(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """Requirement 4 / Z93: a group whose every counter is NULL sums to 0, not NULL.

    The underlying row is genuinely NULL — asserted against the index — so this pins the
    coalescing instead of a zero that happened to be stored.
    """
    base, conn = query_index

    row = _one(base, "stages", "WHERE model = ?", (QUERY_GPT_MINI,))
    assert (row["cost_usd"], row["total_tokens"], row["duration_seconds"]) == (
        None,
        None,
        None,
    )

    group = {g.key: g for g in obs.stats(conn).by_model}[QUERY_GPT_MINI]
    assert (group.cost_usd, group.total_tokens, group.duration_seconds) == (0.0, 0, 0.0)


def test_stats_since_and_until_are_inclusive_utc_day_bounds(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """Z105(f): both bounds are inclusive calendar dates on the run's ``created_at`` day.

    ``until="2026-12-07"`` must include the run created *on* 12-07 — the off-by-one an
    exclusive/half-open reading produces — and ``since="2026-12-07"`` must drop 12-06.
    """
    _, conn = query_index

    since_only = obs.stats(conn, since="2026-12-07")
    assert [group.key for group in since_only.by_day] == ["2026-12-07", "2026-12-08"]
    assert _group_tuples(since_only.by_workflow) == [
        ("fix", 0.01, 3, 2.0),
        ("implement", 0.18, 28, 20.0),
        ("review", 0.02, 4, 3.0),
    ]

    until_only = obs.stats(conn, until="2026-12-07")
    assert [group.key for group in until_only.by_day] == [
        "2026-12-01",
        "2026-12-02",
        "2026-12-06",
        "2026-12-07",
    ]
    # The 12-07 run (0.03/10/5) is in — and so is the stage-free 12-06 pair.
    assert _group_tuples(until_only.by_workflow) == [
        ("fix", 0.0, 0, 0.0),
        ("implement", 0.03, 10, 5.0),
        ("prompt", 0.0, 0, 0.0),
    ]

    both = obs.stats(conn, since="2026-12-06", until="2026-12-07")
    assert [group.key for group in both.by_day] == ["2026-12-06", "2026-12-07"]

    outside = obs.stats(conn, since="2026-12-09")
    assert outside == obs.StatsView(by_model=(), by_day=(), by_workflow=())


def test_stats_repo_filter_selects_one_slug(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """``repo`` narrows every grouping to one slug (§7.1, Z105(e))."""
    _, conn = query_index

    aidt = obs.stats(conn, repo=BASE_SLUG)
    assert _group_tuples(aidt.by_day) == [
        ("2026-12-02", 0.0, 0, 0.0),
        ("2026-12-06", 0.0, 0, 0.0),
        ("2026-12-08", 0.17, 22, 18.0),
    ]
    assert _group_tuples(aidt.by_workflow) == [
        ("fix", 0.0, 0, 0.0),
        ("implement", 0.15, 18, 15.0),
        ("prompt", 0.0, 0, 0.0),
        ("review", 0.02, 4, 3.0),
    ]

    other = obs.stats(conn, repo=OTHER_SLUG)
    assert _group_tuples(other.by_day) == [
        ("2026-12-01", 0.0, 0, 0.0),
        ("2026-12-06", 0.0, 0, 0.0),
        ("2026-12-07", 0.03, 10, 5.0),
        ("2026-12-08", 0.01, 3, 2.0),
    ]
    assert [group.key for group in other.by_model] == [QUERY_OPUS]

    assert obs.stats(conn, repo="no-such-repo") == obs.StatsView(
        by_model=(), by_day=(), by_workflow=()
    )


def test_stats_and_failures_refuse_a_malformed_day_bound(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """Fail closed on a bound that is not a calendar date (Z105(f)).

    Silently matching nothing would report "no data" for a typo; the parameter name is in
    the message so the caller knows which one.
    """
    _, conn = query_index

    with pytest.raises(ValueError, match="since"):
        obs.stats(conn, since="yesterday")
    with pytest.raises(ValueError, match="until"):
        obs.failures(conn, until="2026-13-01")


def test_failures_are_the_reason_carrying_outcomes_grouped_by_reason(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """Z105(d): ``failed``/``blocked``/``aborted``/``interrupted`` — never ``succeeded``
    or ``running`` — grouped by ``reason``, groups ascending (Z105(g)).
    """
    _, conn = query_index

    groups = obs.failures(conn).groups
    assert [group.reason for group in groups] == [
        "aborted",
        "author-blocked",
        "gate-red",
        "interrupted",
        "stage-error",
        "test-failed",
        "unknown",
    ]
    for group in groups:
        assert group.runs, group.reason
        assert {run.reason for run in group.runs} == {group.reason}
        assert {run.outcome for run in group.runs} <= set(obs.FAILURE_OUTCOMES)

    rows = {run.run_id: run for group in groups for run in group.runs}
    assert set(rows) == {
        TIE_A_RUN,
        TIE_B_RUN,
        PROMPT_RUN,
        REVIEW_RUN,
        DEAD_RUN,
        STAGE_ERROR_RUN,
        TEST_FAILED_RUN,
        OLD_RUN,
    }
    # Both exclusions the entry's trap names: a succeeded run and a *live* running one.
    assert SUCCEEDED_RUN not in rows
    assert LIVE_RUN not in rows
    assert rows[DEAD_RUN].outcome == "interrupted"


def test_failures_names_the_single_failing_gate_or_stage(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """Z105(e)'s single-detail rule, one case per branch.

    A red gate beats a failing stage (``REVIEW_RUN`` has both, and two red gates: the
    smallest key wins); within ``stages`` the smallest name wins (``STAGE_ERROR_RUN`` has
    two failing stages); and the detail is ``None`` when neither table carries a signal.
    """
    _, conn = query_index

    rows = {
        run.run_id: run for group in obs.failures(conn).groups for run in group.runs
    }

    # Gate before stage, smallest gate key ("build" < "suite"), and the gate's own status.
    assert rows[REVIEW_RUN].detail == obs.FailureDetail(
        source=obs.DETAIL_GATE, name="build", status=GATE_FAILED
    )
    # Two failing stages: the smallest name wins; a stage is failing on `error` alone.
    assert rows[STAGE_ERROR_RUN].detail == obs.FailureDetail(
        source=obs.DETAIL_STAGE, name="impliment-task", status=FAILED
    )
    # Reasons whose evidence lives in `gates`/`pr` — tables §5 does not index.
    assert rows[PROMPT_RUN].reason == "author-blocked"
    assert rows[PROMPT_RUN].detail is None
    assert rows[TEST_FAILED_RUN].reason == "test-failed"
    assert rows[TEST_FAILED_RUN].detail is None
    assert rows[DEAD_RUN].detail is None
    assert rows[OLD_RUN].detail is None


def test_failures_reason_since_until_and_repo_filters(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """``reason``/``since``/``until``/``repo`` on ``failures``, with inclusive bounds."""
    _, conn = query_index

    only_gate_red = obs.failures(conn, reason="gate-red").groups
    assert [group.reason for group in only_gate_red] == ["gate-red"]
    assert [run.run_id for run in only_gate_red[0].runs] == [REVIEW_RUN]

    since = obs.failures(conn, since="2026-12-07").groups
    assert {run.run_id for group in since for run in group.runs} == {
        REVIEW_RUN,
        STAGE_ERROR_RUN,
        TEST_FAILED_RUN,
        DEAD_RUN,
    }

    # Inclusive both ways: 12-06 is in with `until`, 12-01 is out.
    until = obs.failures(conn, since="2026-12-01", until="2026-12-06").groups
    assert {run.run_id for group in until for run in group.runs} == {
        OLD_RUN,
        PROMPT_RUN,
        TIE_A_RUN,
        TIE_B_RUN,
    }

    other = obs.failures(conn, repo=OTHER_SLUG).groups
    assert [group.reason for group in other] == [
        "aborted",
        "interrupted",
        "stage-error",
        "test-failed",
        "unknown",
    ]
    assert obs.failures(conn, repo="no-such-repo") == obs.FailuresView(groups=())


def test_active_reads_the_stored_column_across_repos(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """§7's Active runs: every ``is_active`` row, from the stored column (§8, Z92(c)).

    The live ``running`` record is listed; the same status with no held lock is
    ``interrupted`` and must not be. Nothing is re-probed here: the column ``sync`` wrote is
    the answer.
    """
    base, conn = query_index

    rows = obs.active(conn).runs

    assert [(row.repo_slug, row.run_id) for row in rows] == [(OTHER_SLUG, LIVE_RUN)]
    assert rows[0].workflow == "fix"
    assert rows[0].created_at == "2026-12-08T15:00:00Z"
    # The DB itself says the dead run is not active, and the view reads that fact.
    assert _one(base, "runs", "WHERE run_id = ?", (DEAD_RUN,))["is_active"] == 0


def test_active_never_reprobes_the_lock(
    query_index: tuple[Path, sqlite3.Connection], monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-6/Z92(c): ``active`` reads sync's stored fact and leaves freshness to its caller."""
    _, conn = query_index

    def unexpected_probe(*args: Any, **kwargs: Any) -> bool:
        raise AssertionError("active must not probe the worktree lock")

    monkeypatch.setattr(obs, "is_held", unexpected_probe)

    assert [run.run_id for run in obs.active(conn).runs] == [LIVE_RUN]


def test_summary_answers_today_and_the_seven_day_window(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """§7.1's ``summary`` with an injected ``today`` (Z105(c)).

    Today's counts/cost cover 12-08 only (five runs, 0.18, every outcome listed ascending);
    ``STAGE_ERROR_RUN`` (12-07) is outside today but inside the window. The recent window is
    ``[today-6, today]``: the failure created on ``today-6`` is in, the one on ``today-7`` is
    out, uncapped and newest first with ``(repo_slug, run_id)`` breaking the 12-06 tie.
    """
    _, conn = query_index

    view = obs.summary(conn, today=QUERY_TODAY)

    assert view.today == "2026-12-08"
    assert [(count.outcome, count.count) for count in view.outcome_counts] == [
        ("blocked", 1),
        ("failed", 1),
        ("interrupted", 1),
        ("running", 1),
        ("succeeded", 1),
    ]
    assert view.cost_usd_today == pytest.approx(0.18)
    assert [(run.repo_slug, run.run_id) for run in view.active_runs] == [
        (OTHER_SLUG, LIVE_RUN)
    ]
    assert [run.run_id for run in view.recent_failures] == [
        TEST_FAILED_RUN,  # 12-08T18:00
        DEAD_RUN,  # 12-08T16:00
        REVIEW_RUN,  # 12-08T12:00
        STAGE_ERROR_RUN,  # 12-07T10:00
        TIE_A_RUN,  # 12-06T09:00 (acme-aidt before acme-other)
        TIE_B_RUN,
        PROMPT_RUN,  # 12-02T08:00 == today - 6: the last day inside
    ]
    # ``OLD_RUN`` is 12-01 == today - 7: one day outside, so seven days and not eight.
    assert OLD_RUN not in {run.run_id for run in view.recent_failures}
    # The same set of runs ``failures`` answers for the same window — the grouping differs
    # (``summary`` is one flat list, ``failures`` groups by reason), the rows do not.
    window = {
        run
        for group in obs.failures(conn, since="2026-12-02", until="2026-12-08").groups
        for run in group.runs
    }
    assert set(view.recent_failures) == window


def test_summary_defaults_to_the_current_utc_date(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """No injected ``today`` means the current **UTC** date, never the local one."""
    _, conn = query_index

    before = datetime.now(timezone.utc).date().isoformat()
    view = obs.summary(conn)
    after = datetime.now(timezone.utc).date().isoformat()

    assert view.today in {before, after}


def test_an_empty_index_returns_empty_views(
    tmp_path: Path,
) -> None:
    """A fresh install has no runs: every view is empty, and ``summary`` still answers."""
    base = _base(tmp_path)
    obs.sync(base)
    conn = _connect(base)
    try:
        assert obs.stats(conn) == obs.StatsView(by_model=(), by_day=(), by_workflow=())
        assert obs.failures(conn) == obs.FailuresView(groups=())
        assert obs.active(conn) == obs.ActiveView(runs=())
        view = obs.summary(conn, today=QUERY_TODAY)
    finally:
        conn.close()

    assert view == obs.SummaryView(
        today="2026-12-08",
        outcome_counts=(),
        cost_usd_today=0.0,
        active_runs=(),
        recent_failures=(),
    )


def test_every_view_is_deterministic_and_ordered(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """Z105(g): equal inputs return byte-equal structures, in the fixed order.

    The 12-06 pair shares a ``created_at``, so the ``(repo_slug, run_id)`` tie-break is the
    only thing that makes their order total; and the failure rows inside a group are
    newest-first.
    """
    _, conn = query_index

    def dump() -> str:
        return json.dumps(
            {
                "summary": obs.summary(conn, today=QUERY_TODAY).to_dict(),
                "stats": obs.stats(conn).to_dict(),
                "failures": obs.failures(conn).to_dict(),
                "active": obs.active(conn).to_dict(),
                "runs": obs.runs(conn).to_dict(),
            },
            sort_keys=False,
        )

    assert dump() == dump()

    # §7.1's order for `runs` too: ``created_at`` descending, ``(repo_slug, run_id)``
    # ascending — the 12-06 pair is the tie the second term is there for.
    ordered = obs.runs(conn).runs
    assert [row.created_at for row in ordered] == sorted(
        (row.created_at for row in ordered), reverse=True
    )
    ties = [row for row in ordered if row.created_at == "2026-12-06T09:00:00Z"]
    assert [(row.repo_slug, row.run_id) for row in ties] == sorted(
        (row.repo_slug, row.run_id) for row in ties
    )

    groups = {group.reason: group for group in obs.failures(conn).groups}
    assert [run.run_id for run in groups["aborted"].runs] == [TIE_A_RUN, TIE_B_RUN]
    for group in groups.values():
        created = [run.created_at for run in group.runs]
        assert created == sorted(created, reverse=True)


def test_the_views_only_select_and_write_nothing(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """Z105(a) / §12: every function is pure over the caller's connection.

    Three independent proofs around the four calls: an sqlite3 authorizer that permits only
    read actions and records any other request, a whole-tree byte snapshot (every
    ``state.json``, every lock, every non-DB file), and a full dump of all five tables —
    plus the file set, so a call can neither create nor remove a file.
    """
    base, conn = query_index

    # One read on the caller's connection first: opening a WAL database materialises its
    # ``-wal``/``-shm`` siblings on first *access*, which is the connection's doing, not a
    # query's. After that, a function that created a file would still show up below.
    conn.execute("SELECT COUNT(*) FROM runs").fetchone()
    paths_before = sorted(path.relative_to(base).as_posix() for path in base.rglob("*"))
    tree_before = _snapshot(base)
    tables_before = _table_dump(base)
    json_before = {
        key: value for key, value in tree_before.items() if key.endswith("state.json")
    }

    allowed = {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
        sqlite3.SQLITE_TRANSACTION,
    }
    seen: set[int] = set()
    denied: list[tuple[int, str | None, str | None]] = []

    def authorizer(
        action: int,
        arg1: str | None,
        arg2: str | None,
        _dbname: str | None,
        _trigger: str | None,
    ) -> int:
        seen.add(action)
        if action in allowed:
            return sqlite3.SQLITE_OK
        denied.append((action, arg1, arg2))
        return sqlite3.SQLITE_DENY

    conn.set_authorizer(authorizer)
    try:
        obs.summary(conn, today=QUERY_TODAY)
        obs.stats(conn, since="2026-12-01", until="2026-12-08", repo=BASE_SLUG)
        obs.failures(conn, reason="gate-red")
        obs.active(conn)
        obs.failures(conn)
        # `runs` with no filter and with every filter (the `stages` semi-join included).
        obs.runs(conn)
        obs.runs(
            conn,
            repo=OTHER_SLUG,
            workflow="implement",
            outcome="failed",
            model=QUERY_OPUS,
            since="2026-12-06",
            until="2026-12-08",
        )
    finally:
        conn.set_authorizer(None)

    write_actions = {
        sqlite3.SQLITE_INSERT,
        sqlite3.SQLITE_UPDATE,
        sqlite3.SQLITE_DELETE,
        sqlite3.SQLITE_CREATE_TABLE,
        sqlite3.SQLITE_DROP_TABLE,
        sqlite3.SQLITE_ALTER_TABLE,
        sqlite3.SQLITE_PRAGMA,
        sqlite3.SQLITE_ATTACH,
        sqlite3.SQLITE_DETACH,
    }
    assert denied == []
    assert sqlite3.SQLITE_SELECT in seen
    assert sqlite3.SQLITE_READ in seen
    assert seen & write_actions == set()

    assert _snapshot(base) == tree_before
    assert {
        key: value for key, value in _snapshot(base).items() if key.endswith("state.json")
    } == json_before
    assert _table_dump(base) == tables_before
    assert sorted(path.relative_to(base).as_posix() for path in base.rglob("*")) == (
        paths_before
    )


def test_each_query_returns_one_frozen_view_dataclass(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """Z105(b): every query view has one frozen dataclass as its top-level container.

    The decision says the four views share a frozen-dataclass shape; a tuple of rows is not
    an equivalent top-level container even when each row inside it is frozen.
    """
    _, conn = query_index

    for view in (
        obs.summary(conn, today=QUERY_TODAY),
        obs.stats(conn),
        obs.failures(conn),
        obs.active(conn),
        obs.runs(conn),
    ):
        assert is_dataclass(view)
        assert getattr(view, "__dataclass_params__").frozen


def test_the_views_are_frozen_and_their_dict_form_is_deterministic(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """Z105(b): one frozen dataclass per view, primitive/tuple fields, fixed key order.

    A frozen dataclass with a ``list`` field would still be mutable in place, so the
    containers are tuples; assigning to any field raises :class:`FrozenInstanceError`.
    """
    _, conn = query_index

    summary = obs.summary(conn, today=QUERY_TODAY)
    stats = obs.stats(conn)
    groups = obs.failures(conn)
    actives = obs.active(conn)
    rows = obs.runs(conn)

    for value, field in (
        (summary, "today"),
        (groups, "groups"),
        (actives, "runs"),
        (summary.recent_failures[0], "run_id"),
        (summary.outcome_counts[0], "count"),
        (summary.active_runs[0], "repo_slug"),
        (stats, "by_model"),
        (stats.by_model[0], "key"),
        (groups.groups[0], "reason"),
        (rows, "runs"),
        (rows.runs[0], "models"),
        (
            next(
                run.detail
                for group in groups.groups
                for run in group.runs
                if run.detail
            ),
            "name",
        ),
        (actives.runs[0], "run_id"),
    ):
        with pytest.raises(FrozenInstanceError):
            setattr(value, field, "mutated")

    for container in (
        summary.outcome_counts,
        summary.active_runs,
        summary.recent_failures,
        stats.by_model,
        stats.by_day,
        stats.by_workflow,
        groups.groups,
        actives.runs,
        rows.runs,
        rows.runs[0].models,
    ):
        assert isinstance(container, tuple)
    assert all(isinstance(group.runs, tuple) for group in groups.groups)
    # The dict form is JSON-ready: lists, never tuples, and the same key order every call.
    assert json.dumps(summary.to_dict()) == json.dumps(
        obs.summary(conn, today=QUERY_TODAY).to_dict()
    )
    assert list(stats.to_dict()) == ["by_model", "by_day", "by_workflow"]
    assert list(groups.to_dict()) == ["groups"]
    assert list(groups.groups[0].to_dict()) == ["reason", "count", "runs"]
    assert list(actives.to_dict()) == ["runs"]
    assert list(rows.to_dict()) == ["runs"]
    assert list(rows.runs[0].to_dict()) == [
        "repo_slug",
        "run_id",
        "workflow",
        "created_at",
        "outcome",
        "reason",
        "cost_usd",
        "models",
    ]
    # A JSON-ready list, never the row's own tuple (the `to_dict` convention).
    assert isinstance(rows.runs[0].to_dict()["models"], list)


# --------------------------------------------------------------------------- #
# The fifth view: `runs` — one row per run, all-time (10-OB4.1, run-observability §7.1,
# §11 AC-11, §17 Z112(a))
# --------------------------------------------------------------------------- #

#: The seeded index's runs in §7.1's order — ``created_at`` descending with
#: ``(repo_slug, run_id)`` ascending. Hand-calculated from :func:`_seed_query_tree`, and the
#: two 12-06 runs are the tie the second term exists for (``acme-aidt`` < ``acme-other``).
RUNS_ORDER = (
    TEST_FAILED_RUN,
    DEAD_RUN,
    LIVE_RUN,
    REVIEW_RUN,
    SUCCEEDED_RUN,
    STAGE_ERROR_RUN,
    TIE_A_RUN,
    TIE_B_RUN,
    PROMPT_RUN,
    OLD_RUN,
)


def test_runs_lists_one_row_per_run_all_time_newest_first(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """§7.1/§6.3: every run in the state root, once, in Z105(g)'s order.

    Hand-calculated: ``OUT_OF_WINDOW`` (``OLD_RUN``, 12-01) is *outside* ``summary``'s
    seven-day window yet present here — the whole reason Z112(a) added this view — and the
    succeeded run carries its own derived ``outcome``/``reason`` and stored cost.
    """
    _, conn = query_index

    view = obs.runs(conn)

    assert [row.run_id for row in view.runs] == list(RUNS_ORDER)
    assert len({(row.repo_slug, row.run_id) for row in view.runs}) == len(RUNS_ORDER)
    by_run = {row.run_id: row for row in view.runs}
    # §3.3's null rule on the row: a bare outcome carries no reason, a parenthetical one does.
    assert (by_run[SUCCEEDED_RUN].outcome, by_run[SUCCEEDED_RUN].reason) == (
        "succeeded",
        None,
    )
    assert (by_run[LIVE_RUN].outcome, by_run[LIVE_RUN].reason) == ("running", None)
    assert (by_run[TIE_A_RUN].outcome, by_run[TIE_A_RUN].reason) == (
        "aborted",
        "aborted",
    )
    assert (by_run[REVIEW_RUN].outcome, by_run[REVIEW_RUN].reason) == (
        "failed",
        "gate-red",
    )
    # The stored `runs.cost_usd` (§4.1's derivation), not a re-sum of the rows.
    assert by_run[SUCCEEDED_RUN].cost_usd == pytest.approx(0.15)
    assert by_run[DEAD_RUN].cost_usd == 0.0
    assert by_run[OLD_RUN].created_at == "2026-12-01T09:00:00Z"
    assert by_run[OLD_RUN].workflow == "fix"
    assert by_run[OLD_RUN].repo_slug == OTHER_SLUG
    assert by_run[SUCCEEDED_RUN].created_at == "2026-12-08T09:00:00Z"


def test_runs_carries_each_runs_distinct_stage_models_ascending(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """Z112(a): ``models`` is the ``stages`` join's result on the row, sorted ascending.

    Hand-calculated from the seed's stage models: two OPUS stages on ``SUCCEEDED_RUN`` are
    *one* tuple entry, a run with no stages carries the empty tuple (never ``None``), and the
    sorting is by model name so equal inputs give byte-equal rows (Z105(g)).
    """
    _, conn = query_index

    by_run = {row.run_id: row for row in obs.runs(conn).runs}

    assert by_run[SUCCEEDED_RUN].models == (QUERY_OPUS,)
    assert by_run[REVIEW_RUN].models == (QUERY_GPT,)
    assert by_run[PROMPT_RUN].models == (QUERY_GPT_MINI,)
    assert by_run[STAGE_ERROR_RUN].models == (QUERY_OPUS,)
    assert by_run[TIE_A_RUN].models == ()
    assert by_run[OLD_RUN].models == ()
    for row in by_run.values():
        assert list(row.models) == sorted(row.models)
        assert len(set(row.models)) == len(row.models)


def test_runs_filters_select_rows_and_never_reshape(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """§7.1: each filter **selects rows** — no field is dropped, added or rewritten.

    Every expectation is the unfiltered row set narrowed in Python, so a filter that
    reshaped (say, collapsed the model dimension into one row) would fail even with the right
    ids.
    """
    _, conn = query_index
    everything = {row.run_id: row for row in obs.runs(conn).runs}

    only_repo = obs.runs(conn, repo=OTHER_SLUG)
    assert {row.run_id for row in only_repo.runs} == {
        run_id
        for run_id, row in everything.items()
        if row.repo_slug == OTHER_SLUG
    }
    assert all(row.repo_slug == OTHER_SLUG for row in only_repo.runs)

    only_implement = obs.runs(conn, workflow="implement")
    assert {row.run_id for row in only_implement.runs} == {
        run_id
        for run_id, row in everything.items()
        if row.workflow == "implement"
    }

    only_failed = obs.runs(conn, outcome="failed")
    assert {row.run_id for row in only_failed.runs} == {
        REVIEW_RUN,
        STAGE_ERROR_RUN,
        OLD_RUN,
    }

    combined = obs.runs(conn, repo=OTHER_SLUG, workflow="implement", outcome="failed")
    assert [row.run_id for row in combined.runs] == [STAGE_ERROR_RUN]

    # The returned structure is still one sequence of whole rows, in Z105(g)'s order.
    for view in (only_repo, only_implement, only_failed, combined):
        created = [row.created_at for row in view.runs]
        assert created == sorted(created, reverse=True)
        for row in view.runs:
            assert row.to_dict() == everything[row.run_id].to_dict()


def test_runs_model_filter_matches_any_stage_model(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """Z112(a): ``model`` has no ``runs`` column — it is the ``stages`` join, any stage."""
    _, conn = query_index

    opus = obs.runs(conn, model=QUERY_OPUS)
    assert {row.run_id for row in opus.runs} == {
        SUCCEEDED_RUN,
        LIVE_RUN,
        STAGE_ERROR_RUN,
    }
    assert all(QUERY_OPUS in row.models for row in opus.runs)

    gpt = obs.runs(conn, model=QUERY_GPT)
    assert [row.run_id for row in gpt.runs] == [REVIEW_RUN]

    # A run whose only stage has a NULL model is matched by no model name, and no row is
    # invented for it (the `stages` join selects runs, it does not add them).
    assert obs.runs(conn, model="no-such-model").runs == ()
    # `model` composes with the other dimensions without duplicating a run.
    both = obs.runs(conn, model=QUERY_OPUS, repo=OTHER_SLUG)
    assert [row.run_id for row in both.runs] == [LIVE_RUN, STAGE_ERROR_RUN]


def test_runs_since_and_until_are_inclusive_utc_day_bounds(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """Z105(f) on the fifth view: ``since <= day <= until``, both edges included."""
    _, conn = query_index

    one_day = obs.runs(conn, since="2026-12-08", until="2026-12-08")
    assert [row.run_id for row in one_day.runs] == [
        TEST_FAILED_RUN,
        DEAD_RUN,
        LIVE_RUN,
        REVIEW_RUN,
        SUCCEEDED_RUN,
    ]

    # `until` alone includes its whole day (the older edge of the inclusive bound).
    up_to_1206 = obs.runs(conn, until="2026-12-06")
    assert {row.run_id for row in up_to_1206.runs} == {
        TIE_A_RUN,
        TIE_B_RUN,
        PROMPT_RUN,
        OLD_RUN,
    }
    # `since` alone includes the day it names (the newer edge).
    from_1207 = obs.runs(conn, since="2026-12-07")
    assert OLD_RUN not in {row.run_id for row in from_1207.runs}
    assert STAGE_ERROR_RUN in {row.run_id for row in from_1207.runs}


def test_runs_refuses_a_malformed_day_bound(
    query_index: tuple[Path, sqlite3.Connection],
) -> None:
    """Z105(iv) on the fifth view: a typo'd bound refuses instead of matching nothing."""
    _, conn = query_index

    with pytest.raises(ValueError, match="since"):
        obs.runs(conn, since="2026-13-01")
    with pytest.raises(ValueError, match="until"):
        obs.runs(conn, until="yesterday")


def test_runs_reaches_a_succeeded_run_older_than_the_summary_window(
    tmp_path: Path,
) -> None:
    """Z112(a)'s whole reason for a fifth function: a week-old **succeeded** run.

    ``summary``'s picture is today's counts plus the last seven days' failures, ``active``
    holds only live runs and ``failures`` only reason-carrying ones, so a succeeded run from
    outside that window is unreachable through the other four and reachable here — all-time,
    unfiltered. The index still has exactly one run, which is why the empty-root rule
    (``run_count``) is not the thing that hides it.
    """
    base = _base(tmp_path)
    old_succeeded = "20261101T090000Z-10-OB4.1-implement"
    _write_run(
        base,
        BASE_SLUG,
        old_succeeded,
        RunState(
            run_id=old_succeeded,
            workflow="implement",
            created_at="2026-11-01T09:00:00Z",
            repo_root="/workspace/old-succeeded",
            status=SUCCEEDED,
            stages=[_query_stage("impliment-task")],
        ),
    )
    obs.sync(base)
    conn = _connect(base)
    try:
        assert obs.run_count(conn) == 1

        view = obs.runs(conn)
        assert [row.run_id for row in view.runs] == [old_succeeded]
        assert view.runs[0].outcome == "succeeded"
        assert view.runs[0].reason is None

        # Unreachable through the other four: not active, not a failure, not in today's
        # picture, and absent from the seven-day recent-failure window.
        assert obs.active(conn).runs == ()
        assert obs.failures(conn).groups == ()
        summary = obs.summary(conn, today=QUERY_TODAY)
        assert summary.outcome_counts == ()
        assert summary.recent_failures == ()
        assert summary.active_runs == ()
        assert summary.cost_usd_today == 0.0

        # And `stats` cannot list a run either: it only aggregates.
        assert {group.key for group in obs.stats(conn).by_day} == {"2026-11-01"}
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# Seeded property run over generated indexes (query views)
# --------------------------------------------------------------------------- #

#: Pinned ``seed`` + ``numRuns`` (pytest only, no ``hypothesis`` in this repo: AGENTS.md
#: "Tests"). The sample *is* the seed, so a failure reproduces exactly.
QUERY_PROPERTY_SEED = 20261209
QUERY_PROPERTY_RUNS = 12

_PROPERTY_DAYS = (
    "2026-12-01",
    "2026-12-02",
    "2026-12-03",
    "2026-12-05",
    "2026-12-07",
    "2026-12-08",
)


def _property_run_filter(
    rows: list[dict[str, Any]],
    *,
    since: str | None,
    until: str | None,
    repo: str | None,
) -> list[dict[str, Any]]:
    """The spec's filter, recomputed in Python — the oracle for the SQL predicate."""

    def keep(row: dict[str, Any]) -> bool:
        day = str(row["created_at"] or "")[:10]
        if repo is not None and row["repo_slug"] != repo:
            return False
        if since is not None and not day >= since:
            return False
        if until is not None and not day <= until:
            return False
        return True

    return [row for row in rows if keep(row)]


def _property_day(row: dict[str, Any]) -> str:
    return str(row["created_at"] or "")[:10]


def _property_sums(
    rows: list[dict[str, Any]], group_of: Any
) -> dict[str, tuple[float, int, float]]:
    """An independent Python sum per group key — the oracle for the SQL aggregation."""
    sums: dict[str, tuple[float, int, float]] = {}
    for row in rows:
        group = str(group_of(row) or "")
        cost, tokens, duration = sums.get(group, (0.0, 0, 0.0))
        sums[group] = (
            cost + float(row["cost_usd"] or 0.0),
            tokens + int(row["total_tokens"] or 0),
            duration + float(row["duration_seconds"] or 0.0),
        )
    return sums


def _property_models(rows: list[dict[str, Any]]) -> dict[tuple[str, str], list[str]]:
    """The models each run's stages recorded, distinct and ascending — Z112(a)'s join."""
    found: dict[tuple[str, str], set[str]] = {}
    for row in rows:
        if row["model"] is None:
            continue
        key = (str(row["repo_slug"]), str(row["run_id"]))
        found.setdefault(key, set()).add(str(row["model"]))
    return {key: sorted(models) for key, models in found.items()}


def _property_failure_order(
    rows: list[dict[str, Any]],
) -> list[tuple[str, str]]:
    """Z105(g)'s order: ``created_at`` descending, then ``(repo_slug, run_id)`` ascending."""
    ordered = sorted(
        rows,
        key=lambda row: (
            str(row["repo_slug"]),
            str(row["run_id"]),
        ),
    )
    ordered.sort(key=lambda row: str(row["created_at"]), reverse=True)
    return [(str(row["repo_slug"]), str(row["run_id"])) for row in ordered]


def test_views_property(tmp_path: Path) -> None:
    """Seeded property run (pinned ``seed``/``numRuns`` above) over generated indexes.

    Invariants for every sample: the views never raise and never leave their closed
    vocabularies; every stat group ascends by key; each grouping's numbers equal an
    independent Python sum over the indexed rows (unfiltered and for a random
    ``repo``/``since``/``until``); the failure set is exactly the reason-carrying outcomes and
    each row's single detail follows Z105(e)'s rule (gate before stage, then the smallest
    key/name, then the smallest ``ordinal`` on a ``(key, tree, at)`` tie (Z106(c)), ``None``
    when neither table has a signal); the failure rows are in Z105(g)'s order; ``active``
    lists exactly the stored ``is_active`` rows newest first; and
    ``summary``'s counts/cost cover the injected day while its recent failures are exactly
    that window of the failure list. Two consecutive calls are byte-equal.
    """
    rng = random.Random(QUERY_PROPERTY_SEED)

    for case in range(QUERY_PROPERTY_RUNS):
        base = tmp_path / f"case-{case}" / "state"
        repos = rng.sample(_PROPERTY_SLUGS, rng.randint(1, len(_PROPERTY_SLUGS)))
        for slug in repos:
            for index in range(rng.randint(1, 3)):
                day = rng.choice(_PROPERTY_DAYS)
                run_id = f"2026{day[5:7]}{day[8:10]}T{index + 9:02d}0000Z-{case}-{slug}"
                record = _random_state(rng, run_id)
                record = replace(
                    record, created_at=f"{day}T{index + 9:02d}:00:00Z"
                )
                _write_run(base, slug, run_id, record)

        obs.sync(base)
        conn = _connect(base)
        try:
            runs = _read(base, "runs")
            stages = _read(base, "stages")
            gates = _read(base, "gate_outcomes")

            # -- stats: every grouping, unfiltered and randomly filtered ---------------
            view = obs.stats(conn)
            assert view.to_dict() == obs.stats(conn).to_dict(), case
            for groups in (view.by_model, view.by_day, view.by_workflow):
                keys = [group.key for group in groups]
                assert keys == sorted(keys), case

            # By model is stage-scoped (summed over `stages` rows); by day and by workflow
            # are run-scoped (summed over `runs` rows) — so the oracle reads the same rows
            # the query must, without re-deriving a single one.
            for groups, rows, group_of in (
                (view.by_workflow, runs, lambda row: row["workflow"]),
                (view.by_day, runs, _property_day),
                (view.by_model, stages, lambda row: row["model"]),
            ):
                expected = _property_sums(rows, group_of)
                actual = {
                    group.key: (group.cost_usd, group.total_tokens, group.duration_seconds)
                    for group in groups
                }
                assert actual.keys() == expected.keys(), case
                for name, (cost, tokens, duration) in expected.items():
                    assert actual[name][0] == pytest.approx(cost), (case, name)
                    assert actual[name][1] == tokens, (case, name)
                    assert actual[name][2] == pytest.approx(duration), (case, name)

            repo = rng.choice([*repos, None])
            since = rng.choice([*_PROPERTY_DAYS, None])
            until = rng.choice([*_PROPERTY_DAYS, None])
            filtered = obs.stats(conn, since=since, until=until, repo=repo)
            kept_runs = _property_run_filter(runs, since=since, until=until, repo=repo)
            kept = {(row["repo_slug"], row["run_id"]) for row in kept_runs}
            kept_stages = [
                row for row in stages if (row["repo_slug"], row["run_id"]) in kept
            ]
            for groups, rows, group_of in (
                (filtered.by_day, kept_runs, _property_day),
                (filtered.by_workflow, kept_runs, lambda row: row["workflow"]),
                (filtered.by_model, kept_stages, lambda row: row["model"]),
            ):
                assert [group.key for group in groups] == sorted(
                    group.key for group in groups
                ), case
                expected = _property_sums(rows, group_of)
                actual = {
                    group.key: (group.cost_usd, group.total_tokens, group.duration_seconds)
                    for group in groups
                }
                assert actual.keys() == expected.keys(), (case, since, until, repo)
                for name, (cost, tokens, duration) in expected.items():
                    assert actual[name][0] == pytest.approx(cost), (case, name)
                    assert actual[name][1] == tokens, (case, name)
                    assert actual[name][2] == pytest.approx(duration), (case, name)

            # -- failures: the reason-carrying predicate and the single detail ---------
            groups = obs.failures(conn).groups
            flat = [run for group in groups for run in group.runs]
            assert [group.reason for group in groups] == sorted(
                {run.reason for run in flat}
            ), case
            failing_rows = [
                row for row in runs if row["outcome"] in obs.FAILURE_OUTCOMES
            ]
            assert {(run.repo_slug, run.run_id) for run in flat} == {
                (row["repo_slug"], row["run_id"]) for row in failing_rows
            }, case
            # Groups follow the run rows, so the order is asserted per group: Z105(g)'s
            # newest-first with the `(repo_slug, run_id)` tie-break, inside one reason.
            for group in groups:
                assert [(run.repo_slug, run.run_id) for run in group.runs] == (
                    _property_failure_order(
                        [
                            row
                            for row in failing_rows
                            if str(row["reason"] or "") == group.reason
                        ]
                    )
                ), case
            for run in flat:
                assert run.outcome in OUTCOMES, case
                assert run.reason in REASONS, case
                key = (run.repo_slug, run.run_id)
                red_gates = sorted(
                    (
                        row
                        for row in gates
                        if (row["repo_slug"], row["run_id"]) == key
                        and row["status"] != PASSED
                    ),
                    # §7.1 / Z106(c): the total order the SQL itself guarantees — smallest
                    # key, then tree, then ``at``, and a full tie broken by the smallest
                    # ordinal (the row recorded first).
                    key=lambda row: (row["key"], row["tree"], row["at"], row["ordinal"]),
                )
                failing_stages = sorted(
                    (
                        row
                        for row in stages
                        if (row["repo_slug"], row["run_id"]) == key
                        and (
                            row["status"] == FAILED
                            or row["stop_reason"] == "error"
                            or row["error"] is not None
                        )
                    ),
                    key=lambda row: row["name"],
                )
                if red_gates:
                    expected_detail = (
                        obs.DETAIL_GATE,
                        red_gates[0]["key"],
                        red_gates[0]["status"],
                    )
                elif failing_stages:
                    expected_detail = (
                        obs.DETAIL_STAGE,
                        failing_stages[0]["name"],
                        failing_stages[0]["status"],
                    )
                else:
                    expected_detail = None
                actual_detail = (
                    None
                    if run.detail is None
                    else (run.detail.source, run.detail.name, run.detail.status)
                )
                assert actual_detail == expected_detail, (case, key)

            # -- active: the stored column, newest first ------------------------------
            active_rows = [row for row in runs if row["is_active"] == 1]
            assert [(run.repo_slug, run.run_id) for run in obs.active(conn).runs] == (
                _property_failure_order(active_rows)
            ), case

            # -- summary: today's counts/cost and the seven-day window ---------------
            today = rng.choice(_PROPERTY_DAYS)
            summary = obs.summary(conn, today=date.fromisoformat(today))
            assert summary.to_dict() == obs.summary(
                conn, today=date.fromisoformat(today)
            ).to_dict(), case
            today_rows = [
                row for row in runs if str(row["created_at"] or "")[:10] == today
            ]
            counts: dict[str, int] = {}
            for row in today_rows:
                counts[str(row["outcome"])] = counts.get(str(row["outcome"]), 0) + 1
            assert {
                count.outcome: count.count for count in summary.outcome_counts
            } == counts, case
            assert summary.cost_usd_today == pytest.approx(
                sum(float(row["cost_usd"] or 0.0) for row in today_rows)
            ), case
            assert summary.today == today, case

            window_start = (
                date.fromisoformat(today)
                - timedelta(days=obs.RECENT_FAILURE_DAYS - 1)
            ).isoformat()
            window = _property_run_filter(
                failing_rows, since=window_start, until=today, repo=None
            )
            assert [(run.repo_slug, run.run_id) for run in summary.recent_failures] == (
                _property_failure_order(window)
            ), case

            # -- runs: every run, all-time, with its join-derived models ------------
            all_runs = obs.runs(conn)
            assert all_runs.to_dict() == obs.runs(conn).to_dict(), case
            assert [(row.repo_slug, row.run_id) for row in all_runs.runs] == (
                _property_failure_order(runs)
            ), case
            models_by_run = _property_models(stages)
            assert {
                (row.repo_slug, row.run_id): list(row.models)
                for row in all_runs.runs
                if row.models
            } == models_by_run, case
            indexed_runs = {(row["repo_slug"], row["run_id"]): row for row in runs}
            for row in all_runs.runs:
                indexed = indexed_runs[(row.repo_slug, row.run_id)]
                assert row.workflow == indexed["workflow"], case
                assert row.created_at == indexed["created_at"], case
                assert row.outcome == indexed["outcome"], case
                assert row.reason == indexed["reason"], case
                assert row.cost_usd == pytest.approx(
                    float(indexed["cost_usd"] or 0.0)
                ), case

            # Each filter narrows that one row set, `model` through the row's own models.
            workflow_filter = rng.choice(
                [*sorted({str(row["workflow"]) for row in runs}), None]
            )
            outcome_filter = rng.choice(
                [*sorted({str(row["outcome"]) for row in runs}), None]
            )
            model_filter = rng.choice(
                [*sorted({str(value) for value in models_by_run.values() for value in value}), None]
            )
            narrowed = obs.runs(
                conn,
                repo=repo,
                workflow=workflow_filter,
                outcome=outcome_filter,
                model=model_filter,
                since=since,
                until=until,
            )
            oracle = _property_run_filter(runs, since=since, until=until, repo=repo)
            oracle = [
                row
                for row in oracle
                if (workflow_filter is None or row["workflow"] == workflow_filter)
                and (outcome_filter is None or row["outcome"] == outcome_filter)
                and (
                    model_filter is None
                    or model_filter
                    in models_by_run.get((row["repo_slug"], row["run_id"]), [])
                )
            ]
            assert [(row.repo_slug, row.run_id) for row in narrowed.runs] == (
                _property_failure_order(oracle)
            ), (case, repo, workflow_filter, outcome_filter, model_filter)
        finally:
            conn.close()
