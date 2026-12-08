"""The derived, delete-safe SQLite index over the recorded run state (10-OB2.1).

``sync`` walks ``<state root>/<repo-slug>/runs/*/state.json`` and upserts rows into one
SQLite database at ``<state root>/observability.db`` (docs/specs/run-observability.md §4,
§4.1, §5). It is a **cache over ``state.json``**, never a second write path: the JSON stays
what ``load``, ``find_run``, ``resume`` and the gates read, nothing else writes the DB, and
deleting the file is always safe because ``sync`` rebuilds it (Z84(b)). Nothing here changes
a ``state.json`` byte, so ``aidw.state.SCHEMA_VERSION`` stays 1.

Three rules keep the cache from becoming a second truth:

* **The state root is the whole-root base**, the directory that holds ``observability.db``
  and the ``<repo-slug>/`` children — ``WorkspacePaths.state_root.parent`` in the codebase,
  whose own ``state_root`` is the *per-repo* ``<base>/<repo-slug>`` (``aidw/paths.py``). The
  parameter is documented against that opposite `name`, because passing the per-repo path
  would silently walk one repo while claiming to walk every slug (Z92(b)).
* **One writer, one lock.** Only ``sync`` writes, under a short ``fcntl.flock(LOCK_EX|
  LOCK_NB)`` on ``<state root>/observability.db.lock`` — colocated with the DB, deliberately
  *not* a ``<state root>/locks/<name>.lock`` worktree key, which would leak a whole-root lock
  into the per-worktree namespace of docs/specs/05-run-state.md §9.1 (Z92(d)). The DB is
  opened in WAL mode so a reader proceeds while a writer is active.
* **Derived, never read back.** ``outcome``/``reason`` come from
  :func:`aidw.outcome.classify_run`, ``is_active`` from the read-only
  :func:`aidw.lock.is_held` probe (never ``acquire``, which *takes* the lock — Z92(c)), and
  §4.1's eight ``runs`` totals columns are computed here rather than left NULL (Z92(a)).

Incremental sync compares each ``state.json`` ``mtime`` against ``meta.last_sync_at``, an
ISO-8601 UTC :func:`aidw.state.utcnow_iso` stamp taken at sync **start**: a file modified
while the sync ran then has a later mtime than the stamp and is re-processed next time
instead of being skipped (Z92(g)). ``full=True`` forces the rescan. Rows whose run directory
is gone are deleted, and a removed whole ``<repo-slug>`` directory takes its ``repos`` row
with it, so the index mirrors the tree at both levels (Z92(h)).

Not this module's job (the phase's later tasks): the query/aggregation API (OB2.2), the
``aidw runs sync`` command and lazy sync-on-query (OB3.2), the CLI/TUI/HTTP views
(OB3.1/OB4.1/OB5.1) and any materialized rollup table (§5 rules those out).
"""

from __future__ import annotations

import fcntl
import json
import math
import os
import sqlite3
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aidw import state as state_module
from aidw.lock import is_held
from aidw.outcome import RUNNING as RUNNING_OUTCOME
from aidw.outcome import classify_run
from aidw.state import GateOutcome, RunState, StageRecord

# --------------------------------------------------------------------------- #
# The paths (docs/specs/run-observability.md §4, Z92(b)/Z92(d))
# --------------------------------------------------------------------------- #

#: The one database for a whole state root (§4). Beside it live the ``<repo-slug>/``
#: children, so ``sync``'s argument is the directory *containing* this file.
DB_FILENAME = "observability.db"

#: The sync lock, colocated with the DB (Z92(d)). Never ``<state root>/locks/<name>.lock``:
#: that namespace is worktree-keyed and per-repo (docs/specs/05-run-state.md §9.1), while a
#: sync is whole-root and must not look like a run holding a worktree.
DB_LOCK_FILENAME = "observability.db.lock"

#: The index's own schema version, stored as a ``meta`` row (§5's DDL comment). It is not
#: ``aidw.state.SCHEMA_VERSION``: the index and the run record move independently, because
#: the index is a rebuildable cache and the record is the evidence.
INDEX_SCHEMA_VERSION = "1"

#: §5's three ``meta`` keys: the index schema version, the walked state root, and the
#: ISO-8601 UTC start stamp the mtime skip reads (Z92(g)).
META_SCHEMA_VERSION = "schema_version"
META_STATE_ROOT = "state_root"
META_LAST_SYNC_AT = "last_sync_at"

#: The format :func:`aidw.state.utcnow_iso` writes and the format the skip parses. Pinned
#: here rather than via ``datetime.fromisoformat`` so a value the writer could not have
#: produced fails closed to "no stamp" instead of being reinterpreted.
SYNC_STAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

#: How long ``sync`` waits for a peer's sync before failing closed, and how often it retries
#: (the :mod:`aidw.state` write-lock precedent: a live peer must be waited for, a wedged one
#: must not hang a view for ever). ``LOCK_NB`` is still used — the ceiling only bounds the
#: retry loop.
SYNC_LOCK_TIMEOUT_SECONDS = 30.0
SYNC_LOCK_POLL_SECONDS = 0.01

# --------------------------------------------------------------------------- #
# §5's five-table DDL — one source for the CREATE and the INSERT column order
# --------------------------------------------------------------------------- #

_META = (("key", "TEXT"), ("value", "TEXT"))
_REPOS = (("slug", "TEXT"), ("root", "TEXT"))
_RUNS = (
    ("repo_slug", "TEXT"),
    ("run_id", "TEXT"),
    ("workflow", "TEXT"),
    ("created_at", "TEXT"),
    ("status", "TEXT"),
    ("outcome", "TEXT"),
    ("reason", "TEXT"),
    ("is_active", "INTEGER"),
    ("branch", "TEXT"),
    ("base", "TEXT"),
    ("task_phase", "TEXT"),
    ("task_epic", "TEXT"),
    ("task_task", "TEXT"),
    ("pr_number", "INTEGER"),
    ("toolkit_version", "TEXT"),
    ("config_hash", "TEXT"),
    ("cost_usd", "REAL"),
    ("input_tokens", "INTEGER"),
    ("output_tokens", "INTEGER"),
    ("total_tokens", "INTEGER"),
    ("cache_read", "INTEGER"),
    ("duration_seconds", "REAL"),
    ("started_at", "TEXT"),
    ("ended_at", "TEXT"),
)
_STAGES = (
    ("repo_slug", "TEXT"),
    ("run_id", "TEXT"),
    ("name", "TEXT"),
    ("agent", "TEXT"),
    ("model", "TEXT"),
    ("status", "TEXT"),
    ("exit_code", "INTEGER"),
    ("stop_reason", "TEXT"),
    ("attempts", "INTEGER"),
    ("started_at", "TEXT"),
    ("ended_at", "TEXT"),
    ("duration_seconds", "REAL"),
    ("cost_usd", "REAL"),
    ("input_tokens", "INTEGER"),
    ("output_tokens", "INTEGER"),
    ("total_tokens", "INTEGER"),
    ("cache_read", "INTEGER"),
    ("cache_write", "INTEGER"),
    ("reasoning", "INTEGER"),
    ("tool_seconds", "REAL"),
    ("generation_seconds", "REAL"),
    ("error", "TEXT"),
)
_GATE_OUTCOMES = (
    ("repo_slug", "TEXT"),
    ("run_id", "TEXT"),
    ("key", "TEXT"),
    ("command", "TEXT"),
    ("tree", "TEXT"),
    ("status", "TEXT"),
    ("stage", "TEXT"),
    ("at", "TEXT"),
    ("exit_code", "INTEGER"),
    ("duration_seconds", "REAL"),
    ("summary", "TEXT"),
)

#: The five tables of §5, in creation order. ``meta`` and ``repos`` are the two the
#: task's ``Done when`` used to omit; both are required (the skip reads ``meta``).
TABLES: tuple[str, ...] = ("meta", "repos", "runs", "stages", "gate_outcomes")

#: §4.1's eight derived ``runs`` totals columns (Z92(a)) — the set that must be populated
#: from the record rather than left NULL, because OB2.2's token/cost/duration aggregations
#: read them. ``started_at``/``ended_at`` stay ``None`` for a run with no stages, exactly as
#: empty as the record is; nothing here invents a value.
RUN_TOTALS_COLUMNS: tuple[str, ...] = (
    "cost_usd",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "cache_read",
    "duration_seconds",
    "started_at",
    "ended_at",
)

_PRIMARY_KEYS: dict[str, tuple[str, ...]] = {
    "meta": ("key",),
    "repos": ("slug",),
    "runs": ("repo_slug", "run_id"),
    "stages": ("repo_slug", "run_id", "name"),
    "gate_outcomes": ("repo_slug", "run_id", "key", "tree", "at"),
}

_COLUMNS: dict[str, tuple[tuple[str, str], ...]] = {
    "meta": _META,
    "repos": _REPOS,
    "runs": _RUNS,
    "stages": _STAGES,
    "gate_outcomes": _GATE_OUTCOMES,
}


def _ddl(table: str) -> str:
    """§5's ``CREATE TABLE`` text for ``table``, generated from the one column source."""
    body = ",\n    ".join(f"{name} {sql_type}" for name, sql_type in _COLUMNS[table])
    keys = ", ".join(_PRIMARY_KEYS[table])
    return (
        f"CREATE TABLE IF NOT EXISTS {table} (\n"
        f"    {body},\n"
        f"    PRIMARY KEY ({keys})\n"
        ")"
    )


#: The five ``CREATE TABLE IF NOT EXISTS`` statements, in :data:`TABLES` order.
SCHEMA_STATEMENTS: tuple[str, ...] = tuple(_ddl(table) for table in TABLES)


def _column_names(table: str) -> str:
    return ", ".join(name for name, _ in _COLUMNS[table])


def _placeholders(table: str) -> str:
    return ", ".join("?" for _ in _COLUMNS[table])


def _insert_sql(table: str) -> str:
    return f"INSERT INTO {table} ({_column_names(table)}) VALUES ({_placeholders(table)})"


# --------------------------------------------------------------------------- #
# Paths and the short sync lock (§4, Z92(d))
# --------------------------------------------------------------------------- #


def db_path(state_root: Path) -> Path:
    """``<state root>/observability.db`` — the argument is the whole-root base."""
    return Path(state_root) / DB_FILENAME


def db_lock_path(state_root: Path) -> Path:
    """``<state root>/observability.db.lock`` — the sync lock, beside the DB (Z92(d))."""
    return Path(state_root) / DB_LOCK_FILENAME


class SyncLockTimeout(RuntimeError):
    """A peer held the sync lock past :data:`SYNC_LOCK_TIMEOUT_SECONDS`.

    Fail closed rather than run a second, unguarded rebuild: two concurrent writers on one
    DB is exactly what the flock exists to prevent.
    """


@contextmanager
def _sync_lock(state_root: Path, *, timeout: float) -> Iterator[None]:
    """Hold ``<state root>/observability.db.lock`` for one whole sync.

    ``fcntl.flock(LOCK_EX | LOCK_NB)`` on a descriptor opened **fresh per acquire**, with
    the lock file **never unlinked**, following :mod:`aidw.lock` and
    :func:`aidw.state.state_write_lock`: ``flock`` is per open file description, so a cached
    fd would let two threads of one process both "acquire", and unlinking would race a
    second acquirer onto a new inode while this one still holds the old one.
    """
    state_root = Path(state_root)
    state_root.mkdir(parents=True, exist_ok=True)
    path = db_lock_path(state_root)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o644)
    try:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise SyncLockTimeout(
                        f"another sync held {path} for more than {timeout:g}s"
                    ) from None
                time.sleep(SYNC_LOCK_POLL_SECONDS)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


# --------------------------------------------------------------------------- #
# Opening, validating and (when needed) replacing the DB (§4, §9, Z92(f))
# --------------------------------------------------------------------------- #


def _discard_db(path: Path) -> None:
    """Unlink the DB **as a whole file**, with its WAL/journal siblings (Z92(f)).

    Never a table-by-table ``DROP``: an in-place rebuild that fails midway leaves a
    half-schema behind, while the JSON is the source of truth and a deleted file simply
    rebuilds. A missing file is not an error — that is the fresh-install case (§9).
    """
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            Path(f"{path}{suffix}").unlink()
        except FileNotFoundError:
            continue


def _stored_schema_version(conn: sqlite3.Connection) -> str | None:
    """The ``meta.schema_version`` value, or ``None`` for a DB with no ``meta`` table yet."""
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meta'"
    ).fetchone()
    if exists is None:
        return None
    row = conn.execute(
        "SELECT value FROM meta WHERE key = ?", (META_SCHEMA_VERSION,)
    ).fetchone()
    return None if row is None else str(row[0])


def _create_schema(conn: sqlite3.Connection) -> None:
    with conn:
        for statement in SCHEMA_STATEMENTS:
            conn.execute(statement)


def _connect(path: Path) -> sqlite3.Connection:
    """Open ``path`` in WAL mode, validate it, and ensure the schema exists.

    Raises :class:`sqlite3.DatabaseError` for the two conditions §4 calls corruption — an
    error while opening the file (sqlite's own "file is not a database") and a failing
    ``PRAGMA quick_check`` — and also for a DB written by an incompatible *index* schema
    version, which is the same situation from the cache's point of view: unusable and
    rebuildable. :func:`open_db` answers all three by replacing the file.
    """
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("PRAGMA journal_mode=WAL").fetchone()
        check = conn.execute("PRAGMA quick_check").fetchone()
        if check is None or check[0] != "ok":
            raise sqlite3.DatabaseError(f"{path.name} failed PRAGMA quick_check")
        stored = _stored_schema_version(conn)
        if stored is not None and stored != INDEX_SCHEMA_VERSION:
            raise sqlite3.DatabaseError(
                f"{path.name} was written by index schema {stored!r}, "
                f"expected {INDEX_SCHEMA_VERSION!r}"
            )
        _create_schema(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def open_db(state_root: Path) -> sqlite3.Connection:
    """Open (creating, or replacing a corrupt) ``<state root>/observability.db``.

    The one entry point both the writer and the future readers use. A corrupt file is
    deleted whole and recreated rather than repaired (Z92(f)): one of the two triggers §4
    names is a :class:`sqlite3.DatabaseError` (which covers sqlite's "file is not a
    database" on open), the other a failing ``PRAGMA quick_check``. The retry is a single
    one — a replacement that still fails raises, because a DB that cannot be created is a
    real error, not corruption.
    """
    path = db_path(state_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        return _connect(path)
    except sqlite3.DatabaseError:
        _discard_db(path)
        return _connect(path)


# --------------------------------------------------------------------------- #
# The sync result (not a query API: "what this sync did")
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class SyncResult:
    """What one :func:`sync` did — counts, not an aggregation.

    ``synced`` runs were read and (re)written, ``skipped`` were left untouched by the mtime
    rule, ``unreadable`` could not be parsed and were skipped the way
    :func:`aidw.state.list_runs` skips them (§9), and ``removed_runs``/``removed_repos``
    were deleted because their directory is gone (Z92(h)). Returned rather than printed so a
    caller (the ``aidw runs sync`` command, OB3.2) reports what happened without re-reading
    the DB.
    """

    synced: int = 0
    skipped: int = 0
    unreadable: int = 0
    removed_runs: int = 0
    removed_repos: int = 0


# --------------------------------------------------------------------------- #
# The walk and the upserts (§4.1, §5)
# --------------------------------------------------------------------------- #


def _mapping(value: Any) -> Mapping[str, Any]:
    """A JSON object field as a mapping; anything else reads as absent.

    ``RunState.git``/``task``/``pr`` are dicts on every record a writer publishes, but a
    truncated or hand-edited ``state.json`` can carry ``null``. Sync fails closed to "no
    value" for that column instead of raising on a lookup (§9).
    """
    return value if isinstance(value, Mapping) else {}


def _stamp_seconds(value: str | None) -> float | None:
    """A stored ``last_sync_at`` as epoch seconds, or ``None`` when it is not one.

    Fail-open direction: an absent or unparseable stamp means "rescan everything", which is
    a slow sync, never a skipped change.
    """
    if not value:
        return None
    try:
        parsed = datetime.strptime(value, SYNC_STAMP_FORMAT)
    except (TypeError, ValueError):
        return None
    return parsed.replace(tzinfo=timezone.utc).timestamp()


def _meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return None if row is None else str(row[0])


def _set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value)
    )


def _has_run(conn: sqlite3.Connection, slug: str, run_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM runs WHERE repo_slug = ? AND run_id = ?", (slug, run_id)
    ).fetchone()
    return row is not None


def _delete_run(conn: sqlite3.Connection, slug: str, run_id: str) -> None:
    """Drop one run's rows from all three run tables.

    Delete-then-insert rather than ``INSERT OR REPLACE``: a stage or gate outcome removed
    from the record must disappear too, and a ``runs`` replace would leave the old children
    behind. ``sync`` is the only writer, so there is no concurrent row to lose.
    """
    for table in ("runs", "stages", "gate_outcomes"):
        conn.execute(
            f"DELETE FROM {table} WHERE repo_slug = ? AND run_id = ?", (slug, run_id)
        )


def _delete_repo(conn: sqlite3.Connection, slug: str) -> None:
    for table in ("runs", "stages", "gate_outcomes"):
        conn.execute(f"DELETE FROM {table} WHERE repo_slug = ?", (slug,))
    conn.execute("DELETE FROM repos WHERE slug = ?", (slug,))


def _float(value: Any, *, where: str) -> float:
    """One derived number, refused as ``ValueError`` whatever ``float()`` would raise.

    Z95: a record ``load`` accepted can still be damaged in a scalar
    (``duration_seconds: "abc"``), and the derivation must refuse it with the one class
    the per-run guard in :func:`_walk_repo` skips — never the ``TypeError``/``ValueError``
    mix ``float()`` itself raises, and never a silent ``or 0`` that invents a number.
    Z96: a number that is not *finite* is refused here too — ``json`` parses ``1e999``
    as ``inf``, which ``float()`` takes, and the ``int(inf)`` out of
    :func:`_usage_counter` would raise the ``OverflowError`` no skip set contains —
    so :meth:`RunState.totals` and this boundary refuse it as the same ``ValueError``.
    ``OverflowError`` is caught explicitly: ``float(10**1000)`` — a valid JSON integer —
    raises it, and the earlier ``except (TypeError, ValueError)`` let that case abort the
    whole sync (PR #276 re-review).
    """
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"malformed run record: {where}") from error
    if not math.isfinite(number):
        raise ValueError(f"malformed run record: {where} is not a finite number")
    return number


#: SQLite's ``INTEGER`` is a signed 64-bit value. A Python ``int`` outside it is refused by
#: the *driver* at bind time with ``OverflowError`` — which is not the ``ValueError`` the
#: per-run guard skips, so before Z96 a huge-but-finite counter (``10**30`` passes
#: :func:`_float`) aborted the whole sync and rolled the transaction back.
SQLITE_INT_MIN = -(2**63)
SQLITE_INT_MAX = 2**63 - 1


def _sqlite_int(value: Any, *, where: str) -> int | None:
    """One value for an ``INTEGER`` column, refused as ``ValueError`` when it cannot bind.

    ``None`` stays ``None`` — "not recorded", which is what a stage with no ``usage`` or no
    ``exit_code`` carries — and anything else must be an ``int`` inside SQLite's signed
    64-bit range. A ``bool`` is refused even though Python counts it as an ``int``: a state
    field holding ``true`` where a count belongs is damage, not the number 1. This is the
    bind-time half of Z94/Z95/Z96's one rule — every data-dependent refusal leaves the
    derivation as the single ``ValueError`` the unchanged per-run guard skips.
    """
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"malformed run record: {where} must be an integer or null")
    if not SQLITE_INT_MIN <= value <= SQLITE_INT_MAX:
        raise ValueError(
            f"malformed run record: {where} is outside SQLite's INTEGER range"
        )
    return value


def _text(value: Any, *, where: str) -> str | None:
    """One value for a ``TEXT`` column, refused as ``ValueError`` when it is not a string.

    The free-form mappings (``git``, ``task``, ``pr``) are only checked to be objects, so
    ``{"branch": {"nested": 1}}`` reaches the bind — where the driver raises
    ``ProgrammingError: Error binding parameter: type 'dict' is not supported``, the one
    class the per-run guard must not catch (it is also what a wrong statement raises).
    Refusing it here keeps the failure data-shaped and the one ``ValueError`` (Z96).
    """
    if value is None or isinstance(value, str):
        return value
    raise ValueError(f"malformed run record: {where} must be a string or null")


def _real(value: Any, *, where: str) -> float | None:
    """One value for a ``REAL`` column, refused as ``ValueError`` when it is not a number.

    Same rule as :func:`_text` for the numeric columns the writer copies through: a string
    ``duration_seconds`` would otherwise bind as TEXT into a ``REAL`` column (SQLite's
    dynamic typing accepts it), so the row would carry a value §4.1's aggregations cannot
    compare and nothing would report it.
    """
    if value is None:
        return None
    return _float(value, where=where)


def _usage_counter(stage: StageRecord, name: str) -> int:
    """One stage ``usage`` counter, ``0`` when the record has no usage at all."""
    usage = stage.usage or {}
    value = usage.get(name, 0)
    if not value:
        return 0
    where = f"stage {stage.name!r} usage {name!r} is not a number"
    counted = _sqlite_int(int(_float(value, where=where)), where=where)
    assert counted is not None  # `_float` already refused a non-number; `0` above is explicit
    return counted


def _stage_cost(record: StageRecord) -> float | None:
    """A stage's cost by :meth:`RunState.totals`'s own rule, so the parts sum to the whole.

    The ``usage`` counter wins; the recorded ``cost_usd`` is the fallback for a record with
    no ``usage`` (an older ``state.json``). ``None`` stays ``None`` rather than becoming a
    fictitious zero.
    """
    usage = record.usage or {}
    if usage:
        value = usage.get("cost_usd", 0.0)
        if not value:
            return 0.0
        return _float(value, where=f"stage {record.name!r} usage 'cost_usd' is not a number")
    return (
        None
        if record.cost_usd is None
        else _float(
            record.cost_usd, where=f"stage {record.name!r} cost_usd is not a number"
        )
    )


def _duration_sum(stages: list[StageRecord]) -> float:
    """§4.1: the **sum** of stage durations — measured work, never the start→end span.

    The span also counts gate decisions, human approvals and idle time the run never spent
    working, so it is not "time this run spent" (Z92(a)). A run with no stages sums to
    ``0.0``: no work was measured.
    """
    return sum(
        _float(
            stage.duration_seconds or 0.0,
            where=f"stage {stage.name!r} duration_seconds is not a number",
        )
        for stage in stages
    )


def _first_stage_start(stages: list[StageRecord]) -> str | None:
    """The earliest recorded stage ``started_at``, or ``None`` when none recorded one.

    The comparison is a string comparison, which is chronological for the ISO-8601 UTC
    ``Z`` stamps ``state.json`` carries (§9.1's ``run_id`` stamp format). Non-strings are
    filtered out rather than compared: ``load`` already refuses one at the entry boundary
    (Z96), and this keeps ``min``/``max`` total for any in-memory record whose mixed types
    would otherwise raise the ``TypeError`` no skip set contains.
    """
    starts = [
        stage.started_at
        for stage in stages
        if isinstance(stage.started_at, str) and stage.started_at
    ]
    return min(starts) if starts else None


def _last_stage_end(stages: list[StageRecord]) -> str | None:
    """The latest recorded stage ``ended_at``; ``max`` for the same reason as above."""
    ends = [
        stage.ended_at
        for stage in stages
        if isinstance(stage.ended_at, str) and stage.ended_at
    ]
    return max(ends) if ends else None


def _run_lock_held(record: RunState, repo_state_dir: Path) -> bool:
    """§8's one fact, from the **read-only** probe (Z92(c)).

    ``is_held(<state root>/<repo-slug>, Path(record.repo_root))`` — exactly the call
    ``aidw runs list``/``show`` make, so the index and the per-run views cannot disagree.
    ``acquire`` is never used: it raises for a live run and *takes* the lock for a dead one,
    which would turn a sync into a writer of the state it is recording. Only a ``running``
    record is probed at all, and a record with no usable ``repo_root`` answers ``False``
    (fail closed to ``interrupted``) rather than raising.
    """
    if record.status != state_module.RUNNING:
        return False
    worktree = record.repo_root
    if not isinstance(worktree, str) or not worktree:
        return False
    return is_held(repo_state_dir, Path(worktree))


def _write_run(
    conn: sqlite3.Connection,
    slug: str,
    run_id: str,
    record: RunState,
    *,
    state_root: Path,
) -> None:
    """Replace one run's ``runs``/``stages``/``gate_outcomes`` rows from its record."""
    _delete_run(conn, slug, run_id)

    stages = list(record.stages)
    totals = record.totals()
    git = _mapping(record.git)
    task = _mapping(record.task)
    pr = _mapping(record.pr)

    lock_held = _run_lock_held(record, Path(state_root) / slug)
    outcome = classify_run(record, lock_held=lock_held)
    is_active = 1 if outcome.outcome == RUNNING_OUTCOME else 0

    conn.execute(
        _insert_sql("runs"),
        (
            slug,
            run_id,
            _text(record.workflow, where="'workflow'"),
            _text(record.created_at, where="'created_at'"),
            _text(record.status, where="'status'"),
            outcome.outcome,
            outcome.reason,
            is_active,
            _text(git.get("branch"), where="git 'branch'"),
            _text(git.get("base"), where="git 'base'"),
            _text(task.get("phase"), where="task 'phase'"),
            _text(task.get("epic"), where="task 'epic'"),
            _text(task.get("task"), where="task 'task'"),
            _sqlite_int(pr.get("number"), where="pr 'number'"),
            _text(record.toolkit_version, where="'toolkit_version'"),
            _text(record.config_hash, where="'config_hash'"),
            # Every derived value goes through the same boundary as the per-stage ones:
            # validating each *part* is not validating the *sum*. Two stages of ``2**62``
            # total tokens each pass ``_usage_counter`` and then exceed SQLite's INTEGER at
            # the bind, and two ``1e308`` durations (or costs) sum to ``inf`` (Z97's
            # re-review, finding F2).
            _real(totals["cost_usd"], where="total 'cost_usd'"),
            _sqlite_int(totals["input_tokens"], where="total 'input_tokens'"),
            _sqlite_int(totals["output_tokens"], where="total 'output_tokens'"),
            _sqlite_int(
                sum(_usage_counter(stage, "total_tokens") for stage in stages),
                where="total 'total_tokens'",
            ),
            _sqlite_int(
                sum(_usage_counter(stage, "cache_read") for stage in stages),
                where="total 'cache_read'",
            ),
            _real(_duration_sum(stages), where="total 'duration_seconds'"),
            _first_stage_start(stages),
            _last_stage_end(stages),
        ),
    )

    for stage in stages:
        # ``usage``-absent records keep their numeric counters NULL ("not recorded"); a
        # present ``usage`` supplies 0 for a counter it does not carry.
        counted = bool(stage.usage)
        conn.execute(
            _insert_sql("stages"),
            (
                slug,
                run_id,
                _text(stage.name, where="stage 'name'"),
                _text(stage.agent, where=f"stage {stage.name!r} 'agent'"),
                # §5: the stage's recorded ``qualified_model``, so "usage by model" is a
                # GROUP BY over this column.
                _text(stage.model, where=f"stage {stage.name!r} 'model'"),
                _text(stage.status, where=f"stage {stage.name!r} 'status'"),
                _sqlite_int(stage.exit_code, where=f"stage {stage.name!r} 'exit_code'"),
                _text(stage.stop_reason, where=f"stage {stage.name!r} 'stop_reason'"),
                _sqlite_int(stage.attempts, where=f"stage {stage.name!r} 'attempts'"),
                _text(stage.started_at, where=f"stage {stage.name!r} 'started_at'"),
                _text(stage.ended_at, where=f"stage {stage.name!r} 'ended_at'"),
                _real(stage.duration_seconds, where=f"stage {stage.name!r} 'duration_seconds'"),
                _stage_cost(stage),
                _usage_counter(stage, "input_tokens") if counted else None,
                _usage_counter(stage, "output_tokens") if counted else None,
                _usage_counter(stage, "total_tokens") if counted else None,
                _usage_counter(stage, "cache_read") if counted else None,
                _usage_counter(stage, "cache_write") if counted else None,
                _usage_counter(stage, "reasoning") if counted else None,
                _real(stage.tool_seconds, where=f"stage {stage.name!r} 'tool_seconds'"),
                _real(
                    stage.generation_seconds,
                    where=f"stage {stage.name!r} 'generation_seconds'",
                ),
                _text(stage.error, where=f"stage {stage.name!r} 'error'"),
            ),
        )

    for gate in record.gate_outcomes:
        conn.execute(
            _insert_sql("gate_outcomes"),
            (
                slug,
                run_id,
                gate.key,
                _command_json(gate),
                gate.tree,
                gate.status,
                gate.stage,
                gate.at,
                _sqlite_int(gate.exit_code, where=f"gate outcome {gate.key!r} 'exit_code'"),
                _real(
                    gate.duration_seconds,
                    where=f"gate outcome {gate.key!r} 'duration_seconds'",
                ),
                _text(gate.summary, where=f"gate outcome {gate.key!r} 'summary'"),
            ),
        )


def _command_json(gate: GateOutcome) -> str:
    """``GateOutcome.command`` JSON-encoded into its one TEXT column (Z92(i)).

    The field is a ``list[str]``, so a space-join would corrupt any argument containing a
    space (an ``--ignore`` path, say) while JSON round-trips losslessly.
    """
    return json.dumps(list(gate.command))


def _walk_repo(
    conn: sqlite3.Connection,
    slug_dir: Path,
    *,
    last_sync_epoch: float | None,
    full: bool,
    result: SyncResult,
) -> SyncResult:
    """Index one ``<repo-slug>`` directory and delete the runs its tree no longer has."""
    slug = slug_dir.name
    conn.execute(
        "INSERT OR REPLACE INTO repos (slug, root) VALUES (?, ?)",
        (slug, str(slug_dir)),
    )

    present: set[str] = set()
    runs_root = slug_dir / "runs"
    if runs_root.is_dir():
        for run_directory in sorted(runs_root.iterdir()):
            if not run_directory.is_dir():
                continue
            path = state_module.state_path(run_directory)
            if not path.is_file():
                # A run directory with no state.json is not a run: `list_runs` skips it
                # too, and the index mirrors the tree (§9).
                continue
            # The walk's identity is the directory name — `<state root>/<slug>/runs/<run-id>`
            # (§9.1) — which is also the unit the delete pass reasons about.
            run_id = run_directory.name
            present.add(run_id)

            if not full and _skippable(path, last_sync_epoch, conn, slug, run_id):
                result = _bump(result, skipped=1)
                continue
            try:
                record = state_module.load(run_directory)
            except (OSError, ValueError, json.JSONDecodeError):
                # §9: an unreadable or schema-mismatched state.json is skipped exactly as
                # `list_runs` skips it, so one damaged run never blocks the index. Its
                # existing rows are kept — the evidence is still on disk, just unparseable.
                result = _bump(result, unreadable=1)
                continue
            # Derivation runs inside the same guard (Z95): a record `load` accepted can
            # still be damaged one level deeper — a `duration_seconds` no `float()`
            # takes — and that `ValueError` must count one unreadable run, never abort
            # the whole sync and roll the transaction back. The savepoint keeps a
            # half-written run atomic, so its existing rows survive exactly as a record
            # `load` refuses keeps them.
            conn.execute("SAVEPOINT per_run")
            try:
                _write_run(conn, slug, run_id, record, state_root=slug_dir.parent)
            except ValueError:
                # §9 / Z96: one run's data refusals, never a code defect. Every bind value
                # goes through ``_text``/``_real``/``_sqlite_int``/``_float``, which raise
                # this one class for *data* damage — including a value SQLite itself would
                # refuse to bind (it raises ``ProgrammingError``, which is deliberately left
                # to escape so a wrong statement or placeholder count is never mistaken for
                # damaged evidence, Z94's rule).
                conn.execute("ROLLBACK TO per_run")
                result = _bump(result, unreadable=1)
            else:
                result = _bump(result, synced=1)
            finally:
                conn.execute("RELEASE per_run")

    existing = [
        str(row[0])
        for row in conn.execute(
            "SELECT run_id FROM runs WHERE repo_slug = ?", (slug,)
        ).fetchall()
    ]
    for run_id in existing:
        if run_id in present:
            continue
        _delete_run(conn, slug, run_id)
        result = _bump(result, removed_runs=1)
    return result


def _skippable(
    path: Path,
    last_sync_epoch: float | None,
    conn: sqlite3.Connection,
    slug: str,
    run_id: str,
) -> bool:
    """Whether the mtime rule lets this run be left as it is (§4.1, Z92(g)).

    Two conditions, both required: the ``state.json`` mtime is at or before the stored
    start-stamped ``last_sync_at``, **and** the run already has a row. The second keeps the
    index mirroring the tree when a ``state.json`` appears with an old mtime (a restored or
    copied run) after a sync — otherwise it would be skipped for ever — and it costs one
    primary-key lookup against the JSON parse the skip exists to avoid.
    """
    if last_sync_epoch is None:
        return False
    try:
        mtime = path.stat().st_mtime
    except OSError:
        # Cannot decide without stat: read it, and let `load` decide what it is.
        return False
    return mtime <= last_sync_epoch and _has_run(conn, slug, run_id)


def _bump(result: SyncResult, **increments: int) -> SyncResult:
    """Return a copy of ``result`` with the named counters incremented (frozen dataclass)."""
    values = {field.name: getattr(result, field.name) for field in fields(result)}
    for name, amount in increments.items():
        values[name] += amount
    return SyncResult(**values)


def _delete_missing_repos(conn: sqlite3.Connection, visited: set[str]) -> int:
    """Drop a removed whole ``<repo-slug>`` directory's rows, ``repos`` row included (Z92(h)).

    Without this the ``repos`` table keeps an orphan slug that a future per-repo ``GROUP BY``
    would report; §4.1's "the index mirrors the tree" holds at repo level too.
    """
    removed = 0
    existing = [str(row[0]) for row in conn.execute("SELECT slug FROM repos").fetchall()]
    for slug in existing:
        if slug in visited:
            continue
        _delete_repo(conn, slug)
        removed += 1
    return removed


def _sync(conn: sqlite3.Connection, state_root: Path, *, stamp: str, full: bool) -> SyncResult:
    """The walk, the upserts and the deletes, inside one transaction (§4.1)."""
    last_sync_epoch = None if full else _stamp_seconds(_meta(conn, META_LAST_SYNC_AT))

    result = SyncResult()
    visited: set[str] = set()
    if state_root.is_dir():
        for slug_dir in sorted(state_root.iterdir()):
            # Every immediate child directory of the base *is* a repo slug: §9.1's layout is
            # `<state root>/<repo-slug>/{runs,chains,locks}` and the DB files are the only
            # files at the top level.
            if not slug_dir.is_dir():
                continue
            visited.add(slug_dir.name)
            result = _walk_repo(
                conn,
                slug_dir,
                last_sync_epoch=last_sync_epoch,
                full=full,
                result=result,
            )

    result = _bump(result, removed_repos=_delete_missing_repos(conn, visited))

    _set_meta(conn, META_SCHEMA_VERSION, INDEX_SCHEMA_VERSION)
    _set_meta(conn, META_STATE_ROOT, str(state_root))
    # Stamped at sync **start** (the caller passed it in), so a state.json modified while
    # this sync ran has a later mtime than the stamp and is re-processed next time.
    _set_meta(conn, META_LAST_SYNC_AT, stamp)
    return result


def sync(
    state_root: Path,
    *,
    full: bool = False,
    lock_timeout: float = SYNC_LOCK_TIMEOUT_SECONDS,
) -> SyncResult:
    """Bring ``<state root>/observability.db`` up to date with the recorded state (§4.1).

    ``state_root`` is the **whole-root base** — the directory holding the DB and the
    ``<repo-slug>/`` children (``WorkspacePaths.state_root.parent``), not the per-repo
    ``WorkspacePaths.state_root`` (Z92(b)). Every ``<repo-slug>/runs/*/state.json`` under it
    is read unless its mtime is at or before the stored ``last_sync_at``, in which case it is
    left untouched; ``full=True`` rescans everything. Rows for runs and repos that no longer
    exist are deleted, so the DB mirrors the tree.

    Idempotent and the only writer: it takes the short whole-root sync lock, opens the DB in
    WAL mode (replacing a corrupt file whole), writes only the DB and its lock file, and
    never touches a ``state.json`` byte (§2, AC-5 accessor note, Z92(f)/(g)/(h)).

    ``lock_timeout`` is the bounded wait for a peer's sync; ``0`` fails immediately when one
    is running, which is what a caller that would rather skip a rebuild than queue behind one
    wants (and what the tests use instead of sleeping).
    """
    base = Path(state_root)
    stamp = state_module.utcnow_iso()
    with _sync_lock(base, timeout=lock_timeout):
        conn = open_db(base)
        try:
            with conn:
                return _sync(conn, base, stamp=stamp, full=full)
        finally:
            conn.close()
