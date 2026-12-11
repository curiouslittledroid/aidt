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
  ``gate_outcomes.ordinal`` is the outcome's **0-based** position in the record's
  append-ordered list, recomputed on every rescan and never stored back into the record or
  autoincremented: two outcomes that differ only in ``command``/``summary`` are two rows
  instead of one identity collision, which is why the key is ``(repo_slug, run_id,
  ordinal)`` (10-OB2.1a, §5, Z106(a)).

Incremental sync compares each ``state.json`` ``mtime`` against ``meta.last_sync_at``, an
ISO-8601 UTC :func:`aidw.state.utcnow_iso` stamp taken at sync **start**: a file modified
while the sync ran then has a later mtime than the stamp and is re-processed next time
instead of being skipped (Z92(g)). ``full=True`` forces the rescan. Rows whose run directory
is gone are deleted, and a removed whole ``<repo-slug>`` directory takes its ``repos`` row
with it, so the index mirrors the tree at both levels (Z92(h)).

The five views of §7.1 — :func:`summary`, :func:`stats`, :func:`failures`, :func:`active`
and :func:`runs` (the last added by 10-OB4.1's §6.3 table, Z112(a)) — are the module's read
side (10-OB2.2, §7.1, Z105). They are **pure over a caller-owned**
:class:`sqlite3.Connection`: each one only SELECTs, so none of them calls :func:`open_db`
(a write path — it mkdirs, creates the schema and replaces a corrupt file whole), creates
the DB or writes a row (Z105(a)). §9's missing/corrupt-DB rebuild and §4.1's lazy
sync-on-query therefore stay with the commands that own them (OB3.1/OB3.2). Each view
returns one frozen dataclass with a deterministic :meth:`to_dict` form for the future
``--json`` surfaces (Z105(b), the :class:`SyncResult`/:class:`aidw.outcome.Outcome`
precedent), and every returned structure is deterministically ordered (Z105(g)): stat groups
ascend by group key, failure and active rows are newest-first by ``created_at`` with
``(repo_slug, run_id)`` breaking ties.

The read side also carries the three small primitives the CLI views need and must not
implement for themselves (10-OB3.1): :func:`is_stale` (the §4.1 lazy-sync rule as a pure
read), :func:`open_db_readonly` (the read-only open the lock-timeout path needs, because
:func:`open_db` is the write path) and :func:`run_count` (the empty-root rule, which is
"zero indexed runs", not an empty :class:`SummaryView`). §7.1's one-query-path rule is why
they live here: no surface queries the tables itself.

Not this module's job (the phase's later tasks): the ``aidw runs sync`` command and the
CLI views themselves with their lazy-sync wiring (OB3.1 ships ``summary``/``stats``,
OB3.2 extends it to ``failures``/``list``/``show``), the rendered TUI/HTTP surfaces
(OB4.1 ships ``aidw/dashboard.py`` over these five functions, OB5.1 the HTTP view) and
any materialized rollup table (§5 rules those out).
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
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from aidw import state as state_module
from aidw.lock import is_held
from aidw.outcome import INTERRUPTED
from aidw.outcome import RUNNING as RUNNING_OUTCOME
from aidw.outcome import classify_run
from aidw.state import (
    ABORTED,
    BLOCKED,
    FAILED,
    PASSED,
    GateOutcome,
    RunState,
    StageRecord,
)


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
INDEX_SCHEMA_VERSION = "2"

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
    # The run's append-ordered list index, immediately after the run identity so the
    # columns read like the primary key (Z106(b)). ``key``/``tree``/``at`` are ordinary
    # columns now: they order the failures detail, they no longer identify the row.
    ("ordinal", "INTEGER"),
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
    # A multi-command gate group repeats ``(key, tree, at)`` — the ``lint`` gate at stage
    # ``pr`` runs three commands, two of them in the same second — so the identity is the
    # record's list position, which is total for any record ``load`` accepts (§5, Z106(a)).
    "gate_outcomes": ("repo_slug", "run_id", "ordinal"),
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


def _index_tables_exist(conn: sqlite3.Connection) -> bool:
    """Whether any of §5's tables already exists — the "not a fresh DB" half of §9.

    :func:`_stored_schema_version` answers ``None`` for **both** a genuinely fresh DB (no
    tables yet) and the meta-less cache a rolled-back first sync leaves, so the two are told
    apart here rather than by the version alone. A fresh DB must pass untouched; a file whose
    tables already exist without a ``meta.schema_version`` row is §9's second replacement
    trigger (Z106(d)) and is replaced whole by :func:`open_db`.
    """
    placeholders = ", ".join("?" for _ in TABLES)
    row = conn.execute(
        f"SELECT 1 FROM sqlite_master WHERE type = 'table'"
        f" AND name IN ({placeholders}) LIMIT 1",
        list(TABLES),
    ).fetchone()
    return row is not None


def _column_drift(conn: sqlite3.Connection) -> str | None:
    """The first §5 table whose stored **column names** differ from the declared ones.

    §9's third replacement trigger (Z111). The schema check that already existed compares
    ``meta.schema_version`` and table *presence*; this one compares the columns, because
    ``CREATE TABLE IF NOT EXISTS`` restores a missing table and never a renamed, dropped or
    added column — so a hand-edited cache would answer every existing probe and then raise
    ``OperationalError: table runs has no column named cost_usd`` from the INSERT it is
    synced with, a state nothing could heal short of ``rm observability.db``.

    Compared against :data:`_COLUMNS`, the **one** source :func:`_ddl` and
    :func:`_insert_sql` both derive from: a mismatch therefore cannot come from a code
    defect of ours (the DDL and the INSERT cannot disagree with themselves), only from a
    file altered outside the toolkit, which is exactly the damage the delete-safe rule
    (Z92(f)) exists for. Names, not declared types: SQLite is dynamically typed, so a
    retyped column changes no behaviour this code relies on, and an identity change is
    what ``INDEX_SCHEMA_VERSION`` is for.

    An **absent** table is not drift: its presence already has an owner on each path
    (:func:`_index_tables_exist` on the write side, the ``missing table(s)`` probe on the
    read side) and it is the one shape ``CREATE TABLE IF NOT EXISTS`` does heal, so calling
    it column drift would route a partial index through a needless whole-file rebuild and
    change nothing (review follow-up #296 keeps that refusal).
    """
    present = {
        str(row[0])
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    for table in TABLES:
        if table not in present:
            continue
        stored = tuple(
            str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})")
        )
        declared = tuple(name for name, _ in _COLUMNS[table])
        missing = [name for name in declared if name not in stored]
        extra = [name for name in stored if name not in declared]
        if missing or extra:
            parts: list[str] = []
            if missing:
                parts.append(f"missing column(s): {', '.join(missing)}")
            if extra:
                parts.append(f"unexpected column(s): {', '.join(extra)}")
            return f"index table {table!r} {'; '.join(parts)}"
    return None


def _create_schema(conn: sqlite3.Connection) -> None:
    with conn:
        for statement in SCHEMA_STATEMENTS:
            conn.execute(statement)


def _connect(path: Path) -> sqlite3.Connection:
    """Open ``path`` in WAL mode, validate it, and ensure the schema exists.

    Raises :class:`sqlite3.DatabaseError` for the two conditions §4 calls corruption — an
    error while opening the file (sqlite's own "file is not a database") and a failing
    ``PRAGMA quick_check`` — and also for the three cache states §9 says rebuild whole,
    because from the cache's point of view they are the same situation: unusable and
    rebuildable — a DB written by an incompatible *index* schema version, a DB whose tables
    exist but whose ``meta`` table carries no ``schema_version`` row at all (Z106(d)), which
    is what a failed first sync leaves when its ``meta`` rows roll back after the DDL
    committed, and a DB one of whose §5 tables has lost, gained or renamed a column the
    declared schema names (Z111), which ``CREATE TABLE IF NOT EXISTS`` cannot heal and no
    INSERT against it accepts.
    :func:`open_db` answers all of them by replacing the file whole; there is no migration
    path (§4, Z92(f)).
    """
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("PRAGMA journal_mode=WAL").fetchone()
        check = conn.execute("PRAGMA quick_check").fetchone()
        if check is None or check[0] != "ok":
            raise sqlite3.DatabaseError(f"{path.name} failed PRAGMA quick_check")
        stored = _stored_schema_version(conn)
        if stored is None:
            # §9's second trigger (Z106(d)). The two ``None`` cases are distinguished by
            # whether the tables exist, never by the version alone: a fresh DB has none and
            # must pass untouched, while an interrupted first build left the DDL committed
            # and only the ``meta`` rows rolled back.
            if _index_tables_exist(conn):
                raise sqlite3.DatabaseError(
                    f"{path.name} has the index tables but no "
                    f"{META_SCHEMA_VERSION!r} row"
                )
        elif stored != INDEX_SCHEMA_VERSION:
            raise sqlite3.DatabaseError(
                f"{path.name} was written by index schema {stored!r}, "
                f"expected {INDEX_SCHEMA_VERSION!r}"
            )
        _create_schema(conn)
        # Checked *after* the DDL: a fresh DB and a missing table are healed by it, while a
        # table that already exists keeps whatever columns the file gave it (Z111).
        drift = _column_drift(conn)
        if drift is not None:
            raise sqlite3.DatabaseError(f"{path.name} {drift}")
    except BaseException:
        conn.close()
        raise
    return conn


class IndexUnavailable(RuntimeError):
    """An existing index that cannot be opened for reading at all (§9, Z107(e)).

    Distinct from :class:`sqlite3.DatabaseError` on purpose: the write path *answers* that
    one by replacing the file whole, while a view may not (it holds no sync lock), so the
    one case a view exits 1 for needs a name the CLI can catch without importing
    :mod:`sqlite3` (docs/specs/run-observability.md §9, §7.1).
    """


def _readonly_connect(path: Path) -> sqlite3.Connection:
    """Open an existing ``path`` through SQLite's ``mode=ro`` URI form.

    The query string is ours and the file name is URI-escaped by :meth:`Path.as_uri`, so a
    state root containing a space still opens. ``mode=ro`` makes the missing-file case an
    error instead of a new empty database: reading must never create one (§9).
    """
    return sqlite3.connect(f"{Path(path).absolute().as_uri()}?mode=ro", uri=True)


def open_db_readonly(state_root: Path) -> sqlite3.Connection:
    """Open an **existing** ``<state root>/observability.db`` for reading only (§9).

    Never :func:`open_db`: that is the write path, whose whole-file replacement (§4,
    Z92(f)) must not run while a peer holds the sync lock — replacing the file under a
    syncing peer is exactly what §4's lock prevents. ``mode=ro`` means nothing is created
    and nothing is repaired here; a file the driver cannot open, whose index tables are
    missing, or whose ``meta.schema_version`` is not the current one is
    :class:`IndexUnavailable`, the one condition §9 exits 1 for (Z107(e)).

    The probe validates the **full read contract**, not one page. ``sqlite3.connect`` is
    lazy and reports "file is not a database" only on the first statement, so without a
    probe a corrupt file would surface as a traceback inside a renderer instead of as
    this refusal — and a probe of ``runs`` alone lets every other defect through: a v1
    cache answers it and then dies on ``no such column: g.ordinal``, a file missing
    ``stages`` answers it and then dies on ``no such table``. The lock-timeout reader path
    (§9, Z107(e)) is the one that lands here with whatever the peer left, so the probe
    checks exactly what the renderers need: every §5 table present, its declared columns
    the ones the file carries (Z111), and the current index schema version (reviews
    #295/#296 — there is no migration, only rebuild or refuse).
    """
    path = db_path(state_root)
    try:
        conn = _readonly_connect(path)
    except (sqlite3.Error, OSError, ValueError) as error:
        raise IndexUnavailable(f"cannot open {path} for reading: {error}") from error
    try:
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        missing = [name for name in TABLES if name not in names]
        if missing:
            raise sqlite3.DatabaseError(f"missing table(s): {', '.join(missing)}")
        stored = _stored_schema_version(conn)
        if stored != INDEX_SCHEMA_VERSION:
            raise sqlite3.DatabaseError(
                f"index schema {stored!r}, expected {INDEX_SCHEMA_VERSION!r}"
            )
        drift = _column_drift(conn)
        if drift is not None:
            raise sqlite3.DatabaseError(drift)
    except sqlite3.Error as error:
        conn.close()
        raise IndexUnavailable(f"cannot read {path}: {error}") from error
    return conn


@contextmanager
def read_guard(state_root: Path) -> Iterator[None]:
    """Translate any SQLite failure raised while a caller reads into §9's refusal.

    :func:`open_db_readonly` refuses every file the *probe* can see is wrong — not a
    database, a §5 table absent, an index schema other than the current one. This answers
    the residue: an error only the query itself can hit, on a file whose tables and version
    are the current ones (a dropped or renamed column left by a hand edit, a truncation
    ``PRAGMA quick_check`` still calls ``ok``). §9 allows exactly one form there — a message
    naming the file and exit 1, never a traceback — and the cause is carried through, so a
    genuine query bug stays diagnosable instead of becoming an unexplained refusal.

    The guard lives here, beside :func:`db_path` and :class:`IndexUnavailable`, so
    ``aidw.cli`` keeps ``sqlite3`` out of its imports: the CLI catches the same
    :class:`IndexUnavailable` it already exits 1 for (Z107(e), Z108(b)).

    :class:`sqlite3.ProgrammingError` is deliberately **not** translated — the same
    exclusion §9's per-run savepoint makes (docs/specs/run-observability.md §9): a wrong
    statement or placeholder count raises it too, and a code defect must never be reported
    as damaged evidence. It keeps its traceback.
    """
    try:
        yield
    except sqlite3.ProgrammingError:
        raise
    except sqlite3.Error as error:
        raise IndexUnavailable(f"cannot read {db_path(state_root)}: {error}") from error


def _newest_state_mtime(state_root: Path) -> float | None:
    """The newest ``state.json`` ``mtime`` under the whole-root base, or ``None``.

    The walk is §4.1's: every immediate child directory is a repo slug and every child of
    its ``runs/`` is a run directory. ``None`` means the tree has no run at all, which is
    never *older* than a sync (an empty root is not stale). A path that cannot be stat'ed
    is skipped: the next sync's own guard decides what it is (§9).
    """
    newest: float | None = None
    if not state_root.is_dir():
        return None
    for slug_dir in state_root.iterdir():
        runs_root = slug_dir / "runs"
        if not runs_root.is_dir():
            continue
        for run_directory in runs_root.iterdir():
            if not run_directory.is_dir():
                continue
            try:
                mtime = state_module.state_path(run_directory).stat().st_mtime
            except OSError:
                continue
            newest = mtime if newest is None else max(newest, mtime)
    return newest


def is_stale(state_root: Path) -> bool:
    """Whether a view must :func:`sync` before reading (§4.1, Z107(d)).

    True when ``<state root>/observability.db`` is missing, its stored
    ``meta.schema_version`` is not the current one (an index an older toolkit wrote must
    rebuild through :func:`open_db`'s whole-file replacement, §9 — there is no migration),
    or its stored ``meta.last_sync_at`` is **older than the newest ``state.json`` mtime** —
    the literal §4.1 rule the lazy sync implements — or one of its §5 tables has drifted
    from the declared columns (Z111), which the mtime rule alone would call fresh and every
    query would then fail on. ``state_root`` is the whole-root base
    (``WorkspacePaths.state_root.parent``), the same argument :func:`sync` takes, so a
    view is never silently scoped to one repo (Z92(b)).

    A pure read: one read-only open plus a directory walk — no ``open_db``, no write, no
    lock, and no ``state.json`` byte touched. Fail-open toward "rebuild": an index that
    cannot be opened or whose stamp cannot be parsed answers ``True``, because syncing is
    then the delete-safe answer (§4, §9) and :func:`open_db` replaces a corrupt file whole.
    """
    base = Path(state_root)
    path = db_path(base)
    if not path.is_file():
        return True
    try:
        conn = _readonly_connect(path)
    except (sqlite3.Error, OSError, ValueError):
        return True
    try:
        # The version check fails open toward rebuild for the same delete-safe reason the
        # stamp check does: a v1 file answers False on the mtime rule alone yet every read
        # against its old identity raises (``no such column: g.ordinal``), so the lazy sync
        # — not the reader — must route it through `open_db`'s whole-file replacement (§9).
        if _stored_schema_version(conn) != INDEX_SCHEMA_VERSION:
            return True
        if _column_drift(conn) is not None:
            return True
        stored = _meta(conn, META_LAST_SYNC_AT)
    except sqlite3.Error:
        return True
    finally:
        conn.close()
    last_sync = _stamp_seconds(stored)
    if last_sync is None:
        return True
    newest = _newest_state_mtime(base)
    return newest is not None and newest > last_sync


def open_db(state_root: Path) -> sqlite3.Connection:
    """Open (creating, or replacing a corrupt) ``<state root>/observability.db``.

    The one entry point both the writer and the future readers use. A corrupt or unusable
    file is deleted whole and recreated rather than repaired (Z92(f)): one of the two
    corruption triggers §4 names is a :class:`sqlite3.DatabaseError` (which covers sqlite's
    "file is not a database" on open), the other a failing ``PRAGMA quick_check``, and §9
    adds the three cache states that rebuild whole for the same delete-safe reason — an
    incompatible stored ``meta.schema_version``, the meta-less table set an interrupted
    first sync leaves (Z106(d)), and a table whose columns drifted from the declared ones
    (Z111). The retry is a single one — a replacement that still fails raises, because a DB
    that cannot be created is a real error, not corruption.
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

    # ``ordinal`` is the outcome's **0-based** position in the record's append-ordered list,
    # recomputed here on every rescan (``_delete_run`` above already dropped the old rows) —
    # never read back from the DB and never autoincremented (§5, Z106(a)). ``enumerate``'s
    # default is the list index, so no offset constant exists to drift (§5's "0-based").
    for ordinal, gate in enumerate(record.gate_outcomes):
        conn.execute(
            _insert_sql("gate_outcomes"),
            (
                slug,
                run_id,
                ordinal,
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
            except (ValueError, sqlite3.IntegrityError):
                # §9 / Z96: one run's data refusals, never a code defect. Every bind value
                # goes through ``_text``/``_real``/``_sqlite_int``/``_float``, which raise
                # the one ``ValueError`` class for *data* damage.
                #
                # Z106(b): ``sqlite3.IntegrityError`` joins it — a constraint the record
                # violates but ``load`` cannot refuse, most visibly two stages of one name,
                # which Z95's entry validation accepts because it validates each entry's
                # shape rather than their uniqueness. It is a constraint/data class that
                # boundary validation cannot prevent every instance of, so one such run is
                # one ``unreadable`` with its rows intact instead of an aborted sync.
                # ``sqlite3.ProgrammingError`` (and every other class) is deliberately left
                # to escape: a wrong statement or placeholder count raises exactly it, and a
                # code defect must never be reported as damaged evidence (Z94/Z97).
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


# --------------------------------------------------------------------------- #
# The five query views (§7, §7.1, Z105, Z112(a)) — pure over a caller-owned connection
# --------------------------------------------------------------------------- #

#: §7.1's "recent failures" window: the last seven UTC calendar days **counting today**, so
#: ``today - 6 <= day <= today``. A *count* of days, not an offset: Z105(c) says seven, and
#: an offset of seven would be eight days.
RECENT_FAILURE_DAYS = 7

#: §3.2's reason-carrying outcomes (Z105(d)). Every other outcome either succeeded or is
#: live: ``succeeded`` has no reason and ``running`` has none either, so a literal
#: "non-``succeeded``" filter would drag a live run into the failures view with an empty
#: reason.
FAILURE_OUTCOMES: tuple[str, ...] = (FAILED, BLOCKED, ABORTED, INTERRUPTED)

#: Which indexed table a :class:`FailureDetail` came from. A *name*, not a boolean, because
#: the row has to say whether the key is a gate or a stage.
DETAIL_GATE = "gate"
DETAIL_STAGE = "stage"


@dataclass(frozen=True)
class ActiveRun:
    """One live run — a ``runs`` row with ``is_active`` (§7's Active runs, §7.1).

    ``is_active`` is the *stored* column, written by ``sync`` from the read-only
    :func:`aidw.lock.is_held` probe (Z92(c)): a view never re-probes the lock, and freshness
    is the query command's lazy sync (OB3.2), not this function's job.
    """

    repo_slug: str
    run_id: str
    workflow: str
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        """The deterministic ``--json`` form (§7.1, Z105(b)) — fixed key order, no sets."""
        return {
            "repo_slug": self.repo_slug,
            "run_id": self.run_id,
            "workflow": self.workflow,
            "created_at": self.created_at,
        }


@dataclass(frozen=True)
class ActiveView:
    """§7's Active runs in one frozen container (§7.1, Z105(b)).

    One top-level dataclass, not the bare row tuple: Z105(b) fixes a container *per view*,
    so wrapping the rows here is what makes ``active`` answer the same shape as
    :class:`SummaryView` and :class:`StatsView`. ``runs`` is a tuple for the same reason
    :class:`FailureGroup.runs` is — a list field on a frozen dataclass stays mutable in
    place.
    """

    runs: tuple[ActiveRun, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"runs": [run.to_dict() for run in self.runs]}


@dataclass(frozen=True)
class RunRow:
    """One run in the state root — a ``runs`` row plus the models its stages recorded.

    The field list follows the :class:`ActiveRun` precedent — the identity every run row
    carries (``repo_slug``, ``run_id``, ``workflow``, ``created_at``) — plus what §6.3's
    table filters and displays: the derived ``outcome``/``reason`` (§3.3, so a row words a
    run exactly as ``runs list`` does), the run's stored ``cost_usd``, and ``models``.

    ``models`` is the ``stages`` join's result carried **on the row** rather than a new
    ``runs`` column (§5's ``_COLUMNS`` is the DDL's single source, so a column would be a
    cache-rebuild event): the run's distinct recorded stage models, sorted ascending so
    equal inputs give a byte-equal structure (Z105(g)). It is what §6.3's in-memory model
    filter matches against — a row matches a model when that model is among its ``models``
    — which is the same answer :func:`runs`'s SQL join gives (Z112(a)/(b)).
    """

    repo_slug: str
    run_id: str
    workflow: str
    created_at: str
    outcome: str
    #: ``None`` exactly when §3.3 prints a bare outcome (``succeeded``/``running``), the
    #: same null rule ``list --json``/``show --json`` pin (Z109(7)).
    reason: str | None
    cost_usd: float
    models: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """The deterministic ``--json`` form (§7.1, Z105(b)) — fixed key order, no sets."""
        return {
            "repo_slug": self.repo_slug,
            "run_id": self.run_id,
            "workflow": self.workflow,
            "created_at": self.created_at,
            "outcome": self.outcome,
            "reason": self.reason,
            "cost_usd": self.cost_usd,
            "models": list(self.models),
        }


@dataclass(frozen=True)
class RunsView:
    """One row per run in the state root — the row set §6.3's table renders (§7.1).

    ``runs`` is a tuple for the :class:`ActiveView` reason: a list field on a frozen
    dataclass stays mutable in place (Z105(b)). The rows are newest-first by ``created_at``
    with ``(repo_slug, run_id)`` breaking ties (Z105(g)).
    """

    runs: tuple[RunRow, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"runs": [run.to_dict() for run in self.runs]}


@dataclass(frozen=True)
class FailureDetail:
    """The single failing stage/gate a run row names (§7's Failures bullet, Z105(e)).

    One detail, not a list: §7, §7.1, Z105(e) and AC-3 are singular throughout. ``source``
    says which table it came from and ``name`` is the gate key or the stage name.
    """

    source: str
    name: str
    status: str

    def to_dict(self) -> dict[str, Any]:
        return {"source": self.source, "name": self.name, "status": self.status}


@dataclass(frozen=True)
class FailureRun:
    """One run that carries a failure reason, with the failing stage/gate named if any."""

    repo_slug: str
    run_id: str
    workflow: str
    outcome: str
    reason: str
    created_at: str
    #: ``None`` when neither ``stages`` nor ``gate_outcomes`` carries a signal — legitimate
    #: for the reasons whose evidence §5 does not index (§3.2's ``author-blocked``,
    #: ``test-failed``, ``human-denied`` and ``review-blocked`` live in ``gates``/``pr``).
    detail: FailureDetail | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "repo_slug": self.repo_slug,
            "run_id": self.run_id,
            "workflow": self.workflow,
            "outcome": self.outcome,
            "reason": self.reason,
            "created_at": self.created_at,
            "detail": None if self.detail is None else self.detail.to_dict(),
        }


@dataclass(frozen=True)
class FailureGroup:
    """One reason and the runs that carried it (§7's "grouped by ``reason``").

    ``runs`` is a tuple, not a list: a list field on a frozen dataclass is still mutable in
    place, which is exactly what Z105(b)'s "cannot be edited in place" forbids. The order
    inside a group is newest-first by ``created_at`` (§7.1's ordering bullet).
    """

    reason: str
    runs: tuple[FailureRun, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "reason": self.reason,
            "count": len(self.runs),
            "runs": [run.to_dict() for run in self.runs],
        }


@dataclass(frozen=True)
class FailuresView:
    """§7's Failures view in one frozen container (§7.1, Z105(b)).

    The grouping the spec asks for is not the top-level shape: Z105(b) fixes one dataclass
    per view, so the reason groups live in ``groups`` rather than being the return value.
    """

    groups: tuple[FailureGroup, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"groups": [group.to_dict() for group in self.groups]}


@dataclass(frozen=True)
class StatGroup:
    """One group of the By model / By day / By workflow aggregations (§7)."""

    key: str
    cost_usd: float
    total_tokens: int
    duration_seconds: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "cost_usd": self.cost_usd,
            "total_tokens": self.total_tokens,
            "duration_seconds": self.duration_seconds,
        }


@dataclass(frozen=True)
class StatsView:
    """All three §7 aggregations in one structure (§7.1, Z105(e)).

    ``--by`` selection is presentation: §7.1's Filters column gives ``stats`` only
    ``since``/``until``/``repo``, and §7 says ``--metric`` merely selects which metric to
    print, so the function always returns every grouping and every metric.
    """

    by_model: tuple[StatGroup, ...]
    by_day: tuple[StatGroup, ...]
    by_workflow: tuple[StatGroup, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "by_model": [group.to_dict() for group in self.by_model],
            "by_day": [group.to_dict() for group in self.by_day],
            "by_workflow": [group.to_dict() for group in self.by_workflow],
        }


@dataclass(frozen=True)
class OutcomeCount:
    """One outcome word and how many of today's runs ended with it (§7's ``summary``)."""

    outcome: str
    count: int

    def to_dict(self) -> dict[str, Any]:
        return {"outcome": self.outcome, "count": self.count}


@dataclass(frozen=True)
class SummaryView:
    """Today's picture (§7.1): counts, cost, live runs and the week's failures."""

    #: The UTC day the view answers for, ISO-8601 — the window edges are in the structure so
    #: a caller can print them without re-deriving (and without a local-time guess).
    today: str
    outcome_counts: tuple[OutcomeCount, ...]
    cost_usd_today: float
    active_runs: tuple[ActiveRun, ...]
    recent_failures: tuple[FailureRun, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "today": self.today,
            "outcome_counts": [count.to_dict() for count in self.outcome_counts],
            "cost_usd_today": self.cost_usd_today,
            "active_runs": [run.to_dict() for run in self.active_runs],
            "recent_failures": [run.to_dict() for run in self.recent_failures],
        }


def _day(value: str | None, *, parameter: str) -> str | None:
    """One ``since``/``until`` argument as a normalized ISO UTC calendar date (Z105(f)).

    Dates, not timestamps: §6.2's placeholders are ``<date>``, §5 derives every day from
    ``runs.created_at`` and a bound is inclusive at both ends. Normalizing through
    :meth:`datetime.date.fromisoformat` + :meth:`~datetime.date.isoformat` makes the SQL
    string comparison against ``date(created_at)`` sound and refuses a malformed bound
    loudly instead of silently matching nothing.
    """
    if value is None:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError) as error:
        raise ValueError(
            f"{parameter} must be an ISO-8601 UTC calendar date (YYYY-MM-DD)"
        ) from error


def _run_filter(
    *,
    since: str | None,
    until: str | None,
    repo: str | None,
    alias: str = "r",
) -> tuple[str, list[Any]]:
    """The SQL predicate shared by every view's filters (§7.1, Z105(e)/(f)).

    ``alias`` is this module's own table alias (``r``), never caller data. The day bounds
    compare ``date(created_at)`` — §5's UTC day derivation — so ``until`` includes its whole
    day and a run is bucketed by the run's stamp, never by ``stages.started_at``.
    """
    clauses: list[str] = []
    params: list[Any] = []
    if since is not None:
        clauses.append(f"date({alias}.created_at) >= ?")
        params.append(since)
    if until is not None:
        clauses.append(f"date({alias}.created_at) <= ?")
        params.append(until)
    if repo is not None:
        clauses.append(f"{alias}.repo_slug = ?")
        params.append(repo)
    return (" AND ".join(clauses) if clauses else "1 = 1"), params


def run_count(conn: sqlite3.Connection) -> int:
    """How many runs the index holds — the empty-root rule (§6.2, Z107(g), AC-1).

    "Empty root" is **zero indexed runs**, not an empty :class:`SummaryView`: a root whose
    runs are all older than seven days has an empty today-picture and is not empty, so the
    literal ``no runs`` line must not stand in for that picture. A view's command asks this
    before rendering; putting it here rather than in the CLI keeps §7.1's one-query-path
    rule (no surface queries the tables itself).

    Pure over ``conn``: one SELECT, no ``open_db`` and no write (Z105(a)).
    """
    row = conn.execute("SELECT COUNT(*) FROM runs").fetchone()
    return 0 if row is None else int(row[0] or 0)


def _stat_groups(
    conn: sqlite3.Connection, sql: str, params: list[Any]
) -> tuple[StatGroup, ...]:
    """Run one ``GROUP BY`` statement and normalize its four columns.

    ``SUM`` over a group whose every counter is NULL coalesces to ``0`` — Z93's empty-sum
    precedent ("the sum of an empty list, no work measured"), never a NULL a renderer has to
    special-case. The SQL already coalesces; the Python side only converts the driver's
    numbers and never re-rounds them. Requirement 4 and §7 pin the ``SUM`` itself, and the
    stage-scoped model grouping is where a stored-value precision assumption breaks: five
    ``0.0000003`` stage rows sum to ``0.0000015``, which six-decimal rounding turned into
    ``0.000002`` (Z105(iii)). Rounding is a renderer's job, and a group's float noise is not
    (g)'s concern because (g) fixes *ordering*, not arithmetic.
    """
    rows = conn.execute(sql, params).fetchall()
    return tuple(
        StatGroup(
            key=str(row[0] or ""),
            cost_usd=float(row[1] or 0.0),
            total_tokens=int(row[2] or 0),
            duration_seconds=float(row[3] or 0.0),
        )
        for row in rows
    )


def stats(
    conn: sqlite3.Connection,
    *,
    since: str | None = None,
    until: str | None = None,
    repo: str | None = None,
) -> StatsView:
    """The By model / By day / By workflow aggregations (§7's bullets, §7.1).

    Reads ``cost_usd``, ``total_tokens`` and ``duration_seconds`` per §4.1's derived columns,
    never re-deriving a span: ``duration_seconds`` is the sum of stage durations (Z92(a)).

    * **By model** is stage-scoped: its groups are summed over ``stages`` rows, and it joins
      ``runs`` only to take each stage's day and repo from its parent run — bucketing a stage
      group by ``stages.started_at`` would misplace a run that crosses midnight (§5).
    * **By day** and **by workflow** are run-scoped and read ``runs`` directly.

    ``since``/``until`` are inclusive UTC calendar dates on the run's ``created_at`` day
    (Z105(f)); ``repo`` selects one slug. Groups ascend by group key (model name, ISO day,
    workflow) whichever way their numbers move, so equal inputs give byte-equal structures
    (Z105(g)).

    Pure over ``conn``: SELECT only, no ``open_db``, no write (Z105(a)).
    """
    since_day = _day(since, parameter="since")
    until_day = _day(until, parameter="until")
    where, params = _run_filter(since=since_day, until=until_day, repo=repo)

    by_model = _stat_groups(
        conn,
        "SELECT COALESCE(s.model, '') AS group_key,"
        " COALESCE(SUM(s.cost_usd), 0),"
        " COALESCE(SUM(s.total_tokens), 0),"
        " COALESCE(SUM(s.duration_seconds), 0)"
        " FROM stages AS s"
        " JOIN runs AS r ON r.repo_slug = s.repo_slug AND r.run_id = s.run_id"
        f" WHERE {where}"
        " GROUP BY group_key"
        " ORDER BY group_key ASC",
        params,
    )
    by_day = _stat_groups(
        conn,
        "SELECT date(r.created_at) AS group_key,"
        " COALESCE(SUM(r.cost_usd), 0),"
        " COALESCE(SUM(r.total_tokens), 0),"
        " COALESCE(SUM(r.duration_seconds), 0)"
        " FROM runs AS r"
        f" WHERE {where}"
        " GROUP BY group_key"
        " ORDER BY group_key ASC",
        params,
    )
    by_workflow = _stat_groups(
        conn,
        "SELECT COALESCE(r.workflow, '') AS group_key,"
        " COALESCE(SUM(r.cost_usd), 0),"
        " COALESCE(SUM(r.total_tokens), 0),"
        " COALESCE(SUM(r.duration_seconds), 0)"
        " FROM runs AS r"
        f" WHERE {where}"
        " GROUP BY group_key"
        " ORDER BY group_key ASC",
        params,
    )
    return StatsView(by_model=by_model, by_day=by_day, by_workflow=by_workflow)


def _failure_where(
    *,
    reason: str | None,
    since: str | None,
    until: str | None,
    repo: str | None,
) -> tuple[str, list[Any]]:
    """The one predicate the run rows and both detail queries are filtered by.

    Sharing it is what keeps a detail row from naming a run the run query did not return:
    the outcome set (Z105(d)) is part of the shared predicate, not bolted on afterwards.
    """
    placeholders = ", ".join("?" for _ in FAILURE_OUTCOMES)
    where, params = _run_filter(since=since, until=until, repo=repo)
    clause = f"r.outcome IN ({placeholders}) AND ({where})"
    params = list(FAILURE_OUTCOMES) + params
    if reason is not None:
        clause += " AND r.reason = ?"
        params.append(reason)
    return clause, params


def _gate_details(
    conn: sqlite3.Connection, where: str, params: list[Any]
) -> dict[tuple[str, str], FailureDetail]:
    """The failing gate per run: a ``gate_outcomes`` row whose ``status`` is not ``passed``.

    A red gate beats a failing stage (§3.2's rank-1 ``gate-red`` rationale: "the gate verdict
    is the more actionable fact", Z105(e)). When a run has several, the smallest key wins,
    then the smallest ``tree``, then the smallest ``at``, and a ``(key, tree, at)`` tie breaks
    on the smallest ``ordinal`` — the row recorded first (Z106(c)). ``ordinal`` is the final
    term because it is the only column that identifies the row: the identity is
    ``(repo_slug, run_id, ordinal)``, so ``key``/``tree``/``at`` are ordinary columns and a
    multi-command gate group legitimately repeats them (§5). The order is total, so which of
    two identical-looking red gates is named is guaranteed by the SQL rather than left to
    whatever order the sorter emitted.
    """
    rows = conn.execute(
        "SELECT g.repo_slug, g.run_id, g.key, g.status"
        " FROM gate_outcomes AS g"
        " JOIN runs AS r ON r.repo_slug = g.repo_slug AND r.run_id = g.run_id"
        f" WHERE {where} AND g.status <> ?"
        " ORDER BY g.key ASC, g.tree ASC, g.at ASC, g.ordinal ASC",
        [*params, PASSED],
    ).fetchall()
    found: dict[tuple[str, str], FailureDetail] = {}
    for repo_slug, run_id, key, status in rows:
        # Ordered, so the first row for a run is its smallest gate key.
        found.setdefault(
            (str(repo_slug), str(run_id)),
            FailureDetail(source=DETAIL_GATE, name=str(key), status=str(status)),
        )
    return found


def _stage_details(
    conn: sqlite3.Connection, where: str, params: list[Any]
) -> dict[tuple[str, str], FailureDetail]:
    """The failing stage per run, by the spec's own predicate (Z105(e)).

    A stage is failing when ``status == "failed"``, when ``stop_reason == "error"`` or when it
    carries a non-null ``error`` — §3.2's stage-level signals, so a stage that recorded an
    error without flipping its status is still named. The smallest stage name wins, and
    ``(repo_slug, run_id, name)`` is the primary key, so one name has one row.
    """
    rows = conn.execute(
        "SELECT s.repo_slug, s.run_id, s.name, s.status"
        " FROM stages AS s"
        " JOIN runs AS r ON r.repo_slug = s.repo_slug AND r.run_id = s.run_id"
        f" WHERE {where} AND (s.status = ? OR s.stop_reason = ? OR s.error IS NOT NULL)"
        " ORDER BY s.name ASC",
        [*params, FAILED, "error"],
    ).fetchall()
    found: dict[tuple[str, str], FailureDetail] = {}
    for repo_slug, run_id, name, status in rows:
        found.setdefault(
            (str(repo_slug), str(run_id)),
            FailureDetail(source=DETAIL_STAGE, name=str(name), status=str(status)),
        )
    return found


def _failure_runs(
    conn: sqlite3.Connection,
    *,
    reason: str | None = None,
    since: str | None = None,
    until: str | None = None,
    repo: str | None = None,
) -> tuple[FailureRun, ...]:
    """The failure rows, newest-first, each with its single failing stage/gate (Z105(e)).

    The order is §7.1's: ``created_at`` descending, ``(repo_slug, run_id)`` ascending to break
    a tie — so the sort is total and equal inputs give byte-equal tuples (Z105(g)).
    """
    where, params = _failure_where(reason=reason, since=since, until=until, repo=repo)
    rows = conn.execute(
        "SELECT r.repo_slug, r.run_id, r.workflow, r.outcome,"
        " COALESCE(r.reason, ''), r.created_at"
        " FROM runs AS r"
        f" WHERE {where}"
        " ORDER BY r.created_at DESC, r.repo_slug ASC, r.run_id ASC",
        params,
    ).fetchall()
    if not rows:
        return ()
    gates = _gate_details(conn, where, params)
    stages = _stage_details(conn, where, params)

    found: list[FailureRun] = []
    for repo_slug, run_id, workflow, outcome, reason_word, created_at in rows:
        key = (str(repo_slug), str(run_id))
        detail = gates.get(key)
        if detail is None:
            detail = stages.get(key)
        found.append(
            FailureRun(
                repo_slug=key[0],
                run_id=key[1],
                workflow=str(workflow or ""),
                outcome=str(outcome or ""),
                reason=str(reason_word or ""),
                created_at=str(created_at or ""),
                detail=detail,
            )
        )
    return tuple(found)


def failures(
    conn: sqlite3.Connection,
    *,
    reason: str | None = None,
    since: str | None = None,
    until: str | None = None,
    repo: str | None = None,
) -> FailuresView:
    """§7's Failures bullet: the reason-carrying runs, grouped by reason (§7.1).

    The predicate is Z105(d)'s — ``failed``/``blocked``/``aborted``/``interrupted``, never
    ``succeeded`` and never ``running`` — so every row carries a taxonomy reason (§3.2).
    Each row names its one failing stage/gate (gate before stage, then the smallest key/name
    — see :func:`_gate_details` / :func:`_stage_details`), or nothing when neither table has
    a signal.

    ``reason``/``since``/``until``/``repo`` are this function's filters (§7.1, Z105(e)), with
    the day bounds inclusive and UTC (§7.1, Z105(f)). Groups ascend by reason — a stable
    order, not a severity order (Z105(g)) — and rows inside a group are newest first. The
    groups sit inside one frozen :class:`FailuresView`, the view's single top-level
    container (Z105(b)).

    Pure over ``conn``: SELECT only (Z105(a)).
    """
    rows = _failure_runs(
        conn,
        reason=reason,
        since=_day(since, parameter="since"),
        until=_day(until, parameter="until"),
        repo=repo,
    )
    grouped: dict[str, list[FailureRun]] = {}
    for row in rows:
        grouped.setdefault(row.reason, []).append(row)
    return FailuresView(
        groups=tuple(
            FailureGroup(reason=word, runs=tuple(grouped[word]))
            for word in sorted(grouped)
        )
    )


def active(conn: sqlite3.Connection) -> ActiveView:
    """§7's Active runs: every ``is_active`` row across every repo, newest first (§7.1).

    The stored column is read as it stands: ``is_active`` is ``sync``'s derivation from the
    read-only lock probe (Z92(c)), so a view never probes a lock and a *stale* answer is the
    caller's lazy sync to fix (OB3.2). Rows are newest-first by ``created_at`` with
    ``(repo_slug, run_id)`` breaking ties (Z105(g)) and the rows sitting inside one frozen
    :class:`ActiveView` (Z105(b)).

    Pure over ``conn``: SELECT only (Z105(a)).
    """
    rows = conn.execute(
        "SELECT r.repo_slug, r.run_id, r.workflow, r.created_at"
        " FROM runs AS r"
        " WHERE r.is_active = 1"
        " ORDER BY r.created_at DESC, r.repo_slug ASC, r.run_id ASC"
    ).fetchall()
    return ActiveView(
        runs=tuple(
            ActiveRun(
                repo_slug=str(repo_slug),
                run_id=str(run_id),
                workflow=str(workflow or ""),
                created_at=str(created_at or ""),
            )
            for repo_slug, run_id, workflow, created_at in rows
        )
    )


def _runs_where(
    *,
    repo: str | None,
    workflow: str | None,
    outcome: str | None,
    model: str | None,
    since: str | None,
    until: str | None,
) -> tuple[str, list[Any]]:
    """``runs``' own predicate, shared by the row query and its ``models`` join (Z112(a)).

    The identity/day/repo clauses are :func:`_run_filter`'s; ``workflow`` and ``outcome``
    are plain column equality because §5 indexes both. ``model`` is the one dimension with
    no ``runs`` column, so it is a correlated semi-join against ``stages``: a run matches
    when **any** of its stages recorded that model — the same answer an ``INNER JOIN`` +
    ``DISTINCT`` gives, without the duplicated run rows to de-duplicate in Python.
    """
    where, params = _run_filter(since=since, until=until, repo=repo)
    clauses = [where]
    if workflow is not None:
        clauses.append("r.workflow = ?")
        params.append(workflow)
    if outcome is not None:
        clauses.append("r.outcome = ?")
        params.append(outcome)
    if model is not None:
        clauses.append(
            "EXISTS (SELECT 1 FROM stages AS sm"
            " WHERE sm.repo_slug = r.repo_slug AND sm.run_id = r.run_id"
            " AND sm.model = ?)"
        )
        params.append(model)
    return " AND ".join(clauses), params


def _run_models(
    conn: sqlite3.Connection, where: str, params: list[Any]
) -> dict[tuple[str, str], tuple[str, ...]]:
    """The distinct stage models per selected run, ascending — the ``stages`` join result.

    ``where`` is :func:`_runs_where`'s predicate, so the join can only return models for
    rows the row query kept: a model can never name a run the view dropped. A NULL model is
    absent from the tuple ("not recorded", §5's ``usage``-absent precedent) while a recorded
    empty string is kept literally, because the ``model`` filter compares stored strings.
    """
    rows = conn.execute(
        "SELECT r.repo_slug, r.run_id, s.model"
        " FROM stages AS s"
        " JOIN runs AS r ON r.repo_slug = s.repo_slug AND r.run_id = s.run_id"
        f" WHERE {where} AND s.model IS NOT NULL"
        " GROUP BY r.repo_slug, r.run_id, s.model"
        " ORDER BY s.model ASC",
        params,
    ).fetchall()
    found: dict[tuple[str, str], list[str]] = {}
    for repo_slug, run_id, model in rows:
        found.setdefault((str(repo_slug), str(run_id)), []).append(str(model))
    return {key: tuple(sorted(models)) for key, models in found.items()}


def runs(
    conn: sqlite3.Connection,
    *,
    repo: str | None = None,
    workflow: str | None = None,
    outcome: str | None = None,
    model: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> RunsView:
    """One row per run in the state root — §6.3's table in §7.1's fifth view (Z112(a)).

    The fifth query function exists because the other four cannot answer "every run":
    :func:`active` returns only ``is_active`` rows, :func:`failures` only reason-carrying
    ones and :func:`summary` only counts plus a seven-day window, so a succeeded run older
    than a week is unreachable through them.

    Every filter **selects rows** and never reshapes the answer (§7.1): ``repo``,
    ``workflow`` and ``outcome`` are column equalities, ``model`` is the ``stages`` join (a
    run matches when any stage recorded that model), and ``since``/``until`` are inclusive
    UTC calendar-date bounds on the run's ``created_at`` day (Z105(f)). Rows are newest-first
    by ``created_at`` with ``(repo_slug, run_id)`` breaking ties (Z105(g)), and each carries
    its own distinct stage models so a caller can filter by model without re-querying
    (Z112(b)).

    Pure over ``conn``: SELECT only, no ``open_db``, no mkdir, no write (Z105(a), §7.1).
    """
    where, params = _runs_where(
        repo=repo,
        workflow=workflow,
        outcome=outcome,
        model=model,
        since=_day(since, parameter="since"),
        until=_day(until, parameter="until"),
    )
    rows = conn.execute(
        "SELECT r.repo_slug, r.run_id, r.workflow, r.created_at,"
        " COALESCE(r.outcome, ''), r.reason, COALESCE(r.cost_usd, 0.0)"
        " FROM runs AS r"
        f" WHERE {where}"
        " ORDER BY r.created_at DESC, r.repo_slug ASC, r.run_id ASC",
        params,
    ).fetchall()
    models = _run_models(conn, where, params) if rows else {}
    return RunsView(
        runs=tuple(
            RunRow(
                repo_slug=str(repo_slug),
                run_id=str(run_id),
                workflow=str(workflow or ""),
                created_at=str(created_at or ""),
                outcome=str(outcome_word or ""),
                reason=None if reason is None else str(reason),
                cost_usd=float(cost or 0.0),
                models=models.get((str(repo_slug), str(run_id)), ()),
            )
            for repo_slug, run_id, workflow, created_at, outcome_word, reason, cost in rows
        )
    )


def summary(conn: sqlite3.Connection, *, today: date | None = None) -> SummaryView:
    """Today's outcome counts, cost, live runs and the week's failures (§7.1).

    "Today" is a **UTC** calendar day (§5), selected with SQLite's ``date(created_at)`` so
    the comparison is the same day derivation the ``since``/``until`` bounds use (Z105(f)),
    never a raw string comparison or the local ``date.today()``.

    ``today`` is a keyword-only :class:`datetime.date`, defaulting to the current UTC date
    (``datetime.now(timezone.utc).date()``) and injected by a caller/test that wants the
    window edges without stubbing the clock. ``None`` is the default rather than a literal,
    because a literal default is evaluated once at import and would freeze the day.

    "Recent failures" are Z105(c)'s last seven UTC calendar days — the inclusive window
    ``today - 6 <= day <= today``, uncapped and newest first. ``active_runs`` is
    :func:`active`'s answer (all repos), and ``cost_usd_today`` sums the stored
    ``runs.cost_usd`` for today, coalescing an all-NULL day to ``0.0`` and rounding to six
    decimals — the precision those stored values already carry, unlike :func:`stats`'s
    stage-scoped sum, which is returned as SQL summed it (Z105(iii)).

    Pure over ``conn``: SELECT only (Z105(a)).
    """
    day = datetime.now(timezone.utc).date() if today is None else today
    today_iso = day.isoformat()
    window_start = (day - timedelta(days=RECENT_FAILURE_DAYS - 1)).isoformat()

    counts = conn.execute(
        "SELECT COALESCE(r.outcome, '') AS outcome, COUNT(*)"
        " FROM runs AS r"
        " WHERE date(r.created_at) = ?"
        " GROUP BY outcome"
        " ORDER BY outcome ASC",
        (today_iso,),
    ).fetchall()
    cost = conn.execute(
        "SELECT COALESCE(SUM(r.cost_usd), 0) FROM runs AS r"
        " WHERE date(r.created_at) = ?",
        (today_iso,),
    ).fetchone()

    # `_failure_runs` already sorts newest-first with the `(repo_slug, run_id)` tie-break, so
    # flattening the window keeps exactly the order §7.1 fixes for "the failure lists".
    recent = _failure_runs(conn, since=window_start, until=today_iso)

    return SummaryView(
        today=today_iso,
        outcome_counts=tuple(
            OutcomeCount(outcome=str(word or ""), count=int(number))
            for word, number in counts
        ),
        cost_usd_today=round(float((cost[0] if cost is not None else 0.0) or 0.0), 6),
        active_runs=active(conn).runs,
        recent_failures=recent,
    )
