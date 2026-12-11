"""The `aidw dashboard` interactive TUI over the derived run index (10-OB4.1).

Design of record: ``docs/specs/run-observability.md`` §6.3 (the view), §7.1 (the five query
functions it renders), §9 (the lifecycle and its two notes), §11 AC-11 and §12 (the
component-level test approach); the decision row that settles every seam is §17 **Z112**.

The surface is one screen of five parts, each rendered from a query function and never from a
table of its own (§7.1's one-query-path rule):

* a **summary header** — :func:`aidw.observability.summary` rendered by
  :func:`aidw.report.summary_lines`;
* a **run table** — :func:`aidw.observability.runs`, the fifth view Z112(a) added, filtered
  live by repo/workflow/outcome/model/day;
* a **cost-by-model** and a **cost-by-day** panel — :func:`aidw.observability.stats`;
* a **details panel** — ``enter`` on a selected row renders that run's **own**
  ``<state-root-base>/<repo_slug>/runs/<run-id>/state.json`` through the renderer
  :mod:`aidw.report` shares with ``aidw runs show``, so the TUI and the CLI word a run
  identically, Pi-log recovery included (Z112(e));
* an in-app **status area** — §9's two notes (a lazy sync that skipped damaged runs, a peer
  holding the sync lock) with the CLI's wording, because Textual's alternate screen wipes
  whatever the command printed to stderr before the app started (Z112(f)).

The lifecycle is **sync-on-open plus a manual refresh** (§6.3): the whole view set is fetched
once, and every filter or sort change re-renders from that one fetch in memory (Z112(b) —
§10 bounds the data at a few hundred KB to low MB, so a per-keystroke query buys nothing).
v1 has no background timer; the refresh key re-runs the open path.

Two seams the spec pins only partly, chosen here and flagged in the task's report rather than
guessed silently: §6.3 names no key for the refresh, so ``r`` is the binding, and it pins the
status area's wording but not its placement, so the notes render in a full-width pane between
the filter input and the table. Filtering is expressed as one ``key=value`` input
(``repo``/``workflow``/``outcome``/``model``/``day``) because that is the one control that
carries all five §6.3 dimensions without inventing a modal per dimension.

Two defaults are pinned by the hand-run integration pass of 10-OB4.1 (§17 Z114) rather than by
§6.3, which names neither: the **table holds focus at mount**, because a focused ``Input``
swallows printable keys and the single-letter bindings were unreachable until the operator
tabbed away; and the two empty states are worded apart — ``no runs`` for an index with no
runs at all, ``no runs match these filters`` when the fetched runs are all filtered out.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.widgets import DataTable, Footer, Header, Input, Static

from aidw import observability, report
from aidw import state as state_mod
from aidw.observability import RunRow, RunsView, StatsView, SummaryView
from aidw.outcome import Outcome

#: The table's columns, in the order §6.3's row set reads: when, which repo, which run, what
#: ran, how it ended (through §3.3's one formatter), what it cost and which models it used.
TABLE_COLUMNS: tuple[str, ...] = (
    "created",
    "repo",
    "run",
    "workflow",
    "outcome",
    "cost",
    "models",
)

#: The table's sort keys. `created_at` is the shipped SQL order (§7.1, Z105(g)); `cost` is
#: the one other column an operator asks about, and both re-sort in memory (Z112(b)).
SORT_CREATED = "created_at"
SORT_COST = "cost"
SORT_KEYS: tuple[str, ...] = (SORT_CREATED, SORT_COST)

#: The filter dimensions the input accepts, in the order the placeholder names them
#: (§6.3's "filtered live by repo/workflow/outcome/model/day").
FILTER_KEYS: tuple[str, ...] = ("repo", "workflow", "outcome", "model", "day", "sort", "order")


# --------------------------------------------------------------------------- #
# The in-memory filter layer (§6.3, Z112(b)) — pure functions over one fetched view
# --------------------------------------------------------------------------- #


@dataclasses.dataclass(frozen=True)
class DashboardFilters:
    """The five §6.3 dimensions plus the sort, applied in memory to one fetched view.

    A row is selected when it matches **every** set dimension, so a dimension the operator
    has not typed leaves the row set alone. ``model`` matches through the row's own
    ``models`` tuple, which is §7.1's ``stages``-join semantics carried on the row: a run
    matches a model when any of its stages recorded it (Z112(a)/(b)).
    """

    repo: str | None = None
    workflow: str | None = None
    outcome: str | None = None
    model: str | None = None
    day: str | None = None
    sort: str = SORT_CREATED
    descending: bool = True

    def replace(self, **changes: Any) -> "DashboardFilters":
        """A new filter set — the frozen container, so a change never edits one in place."""
        return dataclasses.replace(self, **changes)

    def cleared(self) -> "DashboardFilters":
        """Every dimension unset, sort untouched — the "clear filters" result."""
        return DashboardFilters(sort=self.sort, descending=self.descending)


def parse_filters(text: str) -> DashboardFilters:
    """Parse the filter input (``repo=acme workflow=implement sort=cost order=asc``).

    Deliberately tiny and total: whitespace-separated ``key=value`` terms over
    :data:`FILTER_KEYS`, an absent key unset. An unknown key, a term with no ``=`` or an
    unknown ``sort``/``order`` value raises :class:`ValueError` naming the expected set —
    the fail-loud precedent the CLI's ``--by``/``--metric``/``--reason`` refusals set
    (Z107(a), Z109(4)) — so a typo is visible in the status area instead of silently
    filtering everything out.

    Pure: text in, frozen filters out — no I/O, no mutation.
    """
    values: dict[str, Any] = {}
    for term in text.split():
        if "=" not in term:
            raise ValueError(
                f"filter term {term!r} is not key=value (expected {' | '.join(FILTER_KEYS)})"
            )
        key, _, value = term.partition("=")
        if key not in FILTER_KEYS:
            raise ValueError(
                f"unknown filter: {key} (expected {' | '.join(FILTER_KEYS)})"
            )
        if key == "sort":
            if value not in SORT_KEYS:
                raise ValueError(
                    f"unknown sort: {value} (expected {' | '.join(SORT_KEYS)})"
                )
            values["sort"] = value
        elif key == "order":
            if value not in ("asc", "desc"):
                raise ValueError(f"unknown order: {value} (expected asc | desc)")
            values["descending"] = value == "desc"
        else:
            values[key] = value or None
    return DashboardFilters(**values)


def matches(row: RunRow, filters: DashboardFilters) -> bool:
    """Whether one row survives every set filter dimension (§6.3's live table).

    Pure predicate over the row the view carries: no query, no lock probe, no I/O. ``model``
    is the tuple membership rule Z112(a) put on the row; ``day`` is the run's ``created_at``
    day, the same UTC derivation §5 uses (never a local-time guess).
    """
    if filters.repo is not None and row.repo_slug != filters.repo:
        return False
    if filters.workflow is not None and row.workflow != filters.workflow:
        return False
    if filters.outcome is not None and row.outcome != filters.outcome:
        return False
    if filters.model is not None and filters.model not in row.models:
        return False
    if filters.day is not None and row.created_at[:10] != filters.day:
        return False
    return True


def sort_rows(
    rows: Iterable[RunRow], *, sort: str = SORT_CREATED, descending: bool = True
) -> tuple[RunRow, ...]:
    """Order ``rows`` by ``sort``, with ``(repo_slug, run_id)`` ascending as the tie-break.

    ``created_at`` is §7.1's order and ``cost`` the one extra column worth sorting on; both
    are in-memory re-sorts of the fetched view, never a re-query (Z105(g), Z112(b)). The
    identity tie-break is applied **before** the primary sort in a second, stable pass, so a
    tie keeps ``(repo_slug, run_id)`` ascending whichever direction the primary runs — the
    exact order :func:`aidw.observability.runs` returns for its default sort.
    """
    if sort not in SORT_KEYS:
        raise ValueError(f"unknown sort: {sort} (expected {' | '.join(SORT_KEYS)})")
    primary = (lambda row: row.created_at) if sort == SORT_CREATED else (lambda row: row.cost_usd)
    ordered = sorted(rows, key=lambda row: (row.repo_slug, row.run_id))
    ordered.sort(key=primary, reverse=descending)
    return tuple(ordered)


def filter_rows(view: RunsView, filters: DashboardFilters) -> tuple[RunRow, ...]:
    """Select and order the table's rows from **one** fetched view (§6.3, Z112(b)).

    Pure: the frozen view in, a tuple of the view's own rows out — nothing is re-queried,
    re-fetched or mutated, which is what makes a filter change a re-render rather than a
    second round trip.
    """
    return sort_rows(
        (row for row in view.runs if matches(row, filters)),
        sort=filters.sort,
        descending=filters.descending,
    )


# --------------------------------------------------------------------------- #
# The rendered text of each part — the report helpers, reused not re-implemented
# --------------------------------------------------------------------------- #


def table_rows(view: RunsView, filters: DashboardFilters) -> list[tuple[str, ...]]:
    """The table's cell tuples for ``view`` under ``filters`` (§6.3, AC-11).

    One row per selected run, through §3.3's one outcome formatter (:func:`aidw.report.
    outcome_line`), so the table words ``aborted (aborted)`` exactly as ``runs list`` does.
    The models cell is the row's own tuple, ascending, or ``-`` when no stage recorded one.
    """
    return [
        (
            row.created_at,
            row.repo_slug,
            row.run_id,
            row.workflow,
            report.outcome_line(Outcome(row.outcome, row.reason)),
            f"${row.cost_usd:.4f}",
            ",".join(row.models) or "-",
        )
        for row in filter_rows(view, filters)
    ]


def summary_header(view: SummaryView) -> str:
    """The header: today's picture, rendered by the CLI's own summary renderer (§6.3)."""
    return "\n".join(report.summary_lines(view))


def cost_by_model(view: StatsView) -> str:
    """The cost-by-model panel — ``stats``' by-model grouping, cost column (§6.3)."""
    return "\n".join(report.stats_lines(view, by="model", metric="cost"))


def cost_by_day(view: StatsView) -> str:
    """The cost-by-day panel — ``stats``' by-day grouping, cost column (§6.3)."""
    return "\n".join(report.stats_lines(view, by="day", metric="cost"))


def detail_lines(base: Path, row: RunRow) -> list[str]:
    """The ``runs show`` rendering of the selected row's **own** ``state.json`` (Z112(e)).

    ``base`` is the whole-root state directory (``WorkspacePaths.state_root.parent``), and
    the path is rebuilt from the row's ``repo_slug`` — never from the cwd's repo, which is
    §6.3's ``<state-root-base>/<repo_slug>/runs/<run-id>/state.json`` rule and the one
    difference from ``runs show``'s path resolution: the table spans every repo in the state
    root, so a row may belong to another one.

    The rendering itself is :func:`aidw.report.show_lines`, the same function ``aidw runs
    show`` echoes, so the two surfaces cannot disagree — including the Pi-log recovery the
    renderer applies before printing (a record written before ``tool_seconds`` existed reads
    the same in both).

    An unreadable record is reported in the panel rather than raised: ``list_runs``/
    ``sync`` skip a damaged run (§9), and a TUI that crashed on one directory would lose the
    whole table. The message names the path so the operator can look at it.
    """
    state_root = Path(base) / row.repo_slug
    run_directory = state_mod.run_dir(state_root / "runs", row.run_id)
    try:
        record = state_mod.load(run_directory)
    except (OSError, ValueError, json.JSONDecodeError):
        return [
            f"run:      {row.run_id}",
            f"detail unavailable: no readable state.json at {run_directory}",
        ]
    return report.show_lines(record, run_directory=run_directory, state_root=state_root)


# --------------------------------------------------------------------------- #
# The open path (§6.3's lifecycle, §9's notes) — the one place that reads the index
# --------------------------------------------------------------------------- #


@dataclasses.dataclass(frozen=True)
class DashboardData:
    """One open's worth of views, plus §9's notes for the in-app status area.

    The three views are fetched **once** per open (§6.3, Z112(b)): ``runs`` unfiltered and
    all-time for the table, ``summary`` and ``stats`` with ``since``/``until`` unset for the
    header and the two panels. ``notes`` carries §9's wording verbatim, in the order the CLI
    prints it, so the status area says the same thing the stderr line would.
    """

    runs: RunsView
    summary: SummaryView
    stats: StatsView
    notes: tuple[str, ...] = ()


def fetch_views(base: Path) -> DashboardData:
    """Fetch the whole view set, mirroring ``aidw/cli.py:_view_connection`` (§9, Z112(f)).

    The lifecycle is the CLI's, because a dashboard reading a wedge-locked or half-synced
    index must behave like the views it renders:

    * **lazy sync when stale** — :func:`aidw.observability.is_stale` is §4.1's mtime rule as
      a pure read, and the sync runs over the whole-root ``base``;
    * **a peer's lock is a warning, not a failure** — :class:`aidw.observability.
      SyncLockTimeout` means read the existing DB and say the numbers may lag (§9);
    * **a skipped damaged run is named** — the per-sync note goes to ``notes`` instead of
      stderr, because the alternate screen would eat it (§9, Z112(f));
    * **the connection is read-only** in every case — ``open_db`` is the write path
      (whole-file replacement) and must not run behind a peer's lock or on a plain read
      (§7.1, Z105(a)).

    An index that cannot be opened or read at all raises :class:`aidw.observability.
    IndexUnavailable` — §9's exit-1 condition — and the command owning this call maps it to
    that exit; the app never renders from a half-read cache.
    """
    notes: list[str] = []
    lagging = False
    try:
        with observability.read_guard(base):
            if observability.is_stale(base):
                result = observability.sync(
                    base, lock_timeout=observability.SYNC_LOCK_TIMEOUT_SECONDS
                )
                if result.unreadable:
                    notes.append(report.index_unreadable_note(result.unreadable))
    except observability.SyncLockTimeout:
        lagging = True
    if lagging:
        notes.append(report.INDEX_LAGGING_NOTE)
    conn = observability.open_db_readonly(base)
    try:
        with observability.read_guard(base):
            return DashboardData(
                runs=observability.runs(conn),
                summary=observability.summary(conn),
                stats=observability.stats(conn),
                notes=tuple(notes),
            )
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# The app state (no Textual) — what the component tests drive directly
# --------------------------------------------------------------------------- #


class DashboardState:
    """The fetched view set plus the live filters — the app's whole mutable state.

    Kept separate from :class:`DashboardApp` so §12's component tests need no terminal: the
    filter layer, the refresh (the open path re-run) and the detail rendering are all plain
    method calls over a plain object.
    """

    def __init__(self, base: Path, *, data: DashboardData | None = None) -> None:
        self.base = Path(base)
        self.data = data
        self.filters = DashboardFilters()
        #: One filter-error slot, replaced per parse (review follow-up PR #305 F1): the input
        #: fires ``Input.Changed`` per keystroke, so appending a note per failure would stack
        #: every intermediate typo. ``None`` means the current text parses.
        self._filter_error: str | None = None

    def refresh(self) -> None:
        """Re-run the open path — the refresh key's whole behaviour (§6.3, Z112(f)).

        The only place this module reads the index more than once per open: a filter or sort
        change never calls it (Z112(b)).
        """
        self.data = fetch_views(self.base)

    def set_filters(self, filters: DashboardFilters) -> None:
        """Adopt a new filter set; the next read of :meth:`rows` re-renders from memory."""
        self.filters = filters

    def set_filters_text(self, text: str) -> None:
        """Apply the filter input's text; :class:`ValueError` is the caller's to surface.

        A parse failure lands in this state's single filter-error slot — the *latest* error,
        replacing the previous one — and a success clears the slot (PR #305 F1), so the
        status area never shows a stale or stacked typo note after the text parses again.
        """
        try:
            self.filters = parse_filters(text)
        except ValueError as error:
            self._filter_error = str(error)
            raise
        self._filter_error = None

    def clear_filter_error(self) -> None:
        """Drop the current filter error — the programmatic clear path (PR #305 #308).

        The escape key's clear abandons the input text wholesale, so a typo it produced is no
        longer applied anywhere and must not outlive it in the status area. Only this path:
        :meth:`set_filters` must keep the slot, or a sort-key change would hide an on-screen
        typo that still parses against the input's own text.
        """
        self._filter_error = None

    def note(self, text: str) -> None:
        """Append a line to the status area's notes (a failed refresh).

        Open-path notes only — a filter typo goes to the single filter-error slot
        :meth:`set_filters_text` keeps, never here (PR #305 F1).
        """
        if self.data is None:
            return
        self.data = dataclasses.replace(self.data, notes=(*self.data.notes, text))

    @property
    def notes(self) -> tuple[str, ...]:
        return () if self.data is None else self.data.notes

    @property
    def rows(self) -> tuple[RunRow, ...]:
        """The table's rows under the current filters — never a new query (§6.3)."""
        if self.data is None:
            return ()
        return filter_rows(self.data.runs, self.filters)

    def status_text(self) -> str:
        """The status area's text: §9's notes then the filter error, one per line."""
        lines = (*self.notes, *((self._filter_error,) if self._filter_error else ()))
        return "\n".join(lines)


# --------------------------------------------------------------------------- #
# The Textual app
# --------------------------------------------------------------------------- #


class DashboardApp(App[None]):
    """The `aidw dashboard` screen (§6.3, AC-11): header, table, two panels, detail, status.

    The widgets only display :class:`DashboardState`; every rule that decides *what* is shown
    lives in the pure functions above, which is what §12's component-level tests drive. The
    app itself adds the two interactions the spec asks for — filtering/sorting without a
    re-query and a manual refresh key — and the ``enter`` detail panel.
    """

    TITLE = "aidw dashboard"
    SUB_TITLE = "runs, cost and failures from the derived index"
    #: §6.3 asks for a manual refresh and names no key, so `r` is the binding (flagged in this
    #: task's report); `s`/`o` re-sort in memory and `escape` clears the filters.
    BINDINGS = [
        Binding("r", "refresh", "Refresh"),
        Binding("s", "cycle_sort", "Sort"),
        Binding("o", "toggle_order", "Order"),
        Binding("escape", "clear_filters", "Clear filters"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, base: Path, *, data: DashboardData | None = None) -> None:
        super().__init__()
        self.state = DashboardState(base, data=data)
        # Nothing is composed until `on_mount` runs, so the reflection step must not touch a
        # widget before then — the flag is what lets `action_refresh` be called headlessly by
        # a component test.
        self._widgets_ready = False
        self._displayed: tuple[RunRow, ...] = ()

    # -- composition -------------------------------------------------------- #

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(id="summary")
        yield Input(placeholder=self.filter_placeholder(), id="filters")
        # §9's notes render here rather than on stderr: the alternate screen would wipe a
        # line the command printed before `run()` (Z112(f)).
        yield Static(id="status")
        yield DataTable(id="runs", cursor_type="row")
        yield Static(id="cost-by-model")
        yield Static(id="cost-by-day")
        yield Static(id="detail")
        yield Footer()

    @staticmethod
    def filter_placeholder() -> str:
        """The filter input's hint, spelled from :data:`FILTER_KEYS` so it cannot drift."""
        return "filter: " + " ".join(f"{key}=…" for key in FILTER_KEYS)

    def on_mount(self) -> None:
        table = self.query_one("#runs", DataTable)
        table.add_columns(*TABLE_COLUMNS)
        self._widgets_ready = True
        self.reflect()
        # The table takes focus, not the filter input (§17 Z114). Textual routes printable keys
        # to a focused `Input`, so an input-first default made `r`/`s`/`o`/`q` type themselves
        # into the filter box — `q` became `filter term 'q' is not key=value …` instead of a
        # quit — until the operator tabbed out. Focus first on the table keeps every binding a
        # single letter (no `r`/`s`/`o`/`q` can be input text there) and one `tab` still
        # reaches the filter.
        table.focus()

    # -- rendering ---------------------------------------------------------- #

    def reflect(self) -> None:
        """Push :class:`DashboardState` into the widgets — no query, no I/O beyond detail.

        One call after mount, one per filter/sort change and one per refresh. Split out (and
        guarded) so a headless component test can call the state transitions without a
        composed screen.
        """
        if not self._widgets_ready or self.state.data is None:
            return
        data = self.state.data
        self.query_one("#summary", Static).update(summary_header(data.summary))
        self.query_one("#status", Static).update(self.state.status_text())
        self.query_one("#cost-by-model", Static).update(cost_by_model(data.stats))
        self.query_one("#cost-by-day", Static).update(cost_by_day(data.stats))
        table = self.query_one("#runs", DataTable)
        table.clear()
        self._displayed = self.state.rows
        for cells in table_rows(data.runs, self.state.filters):
            table.add_row(*cells)
        if not self._displayed:
            # Two different empty states (§17 Z114): a state root with no runs at all cannot be
            # "filtered to nothing", and a filter that matches none of the fetched runs is not
            # an empty index. The integration pass found these branches swapped.
            self.query_one("#detail", Static).update(
                "no runs match these filters" if data.runs.runs else "no runs"
            )
        else:
            self.query_one("#detail", Static).update(
                "select a run and press enter for its details"
            )

    # -- interactions ------------------------------------------------------- #

    def on_input_changed(self, event: Input.Changed) -> None:
        try:
            self.state.set_filters_text(event.value)
        except ValueError:
            # The parse failure is already in the state's single filter-error slot (PR #305
            # F1) — no note per keystroke, and a successful parse clears the slot itself.
            if self._widgets_ready:
                self.query_one("#status", Static).update(self.state.status_text())
            return
        self.reflect()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """``enter`` on a row: render that run's own ``state.json`` (§6.3, Z112(e))."""
        index = event.cursor_row
        if index < 0 or index >= len(self._displayed):
            return
        lines = detail_lines(self.state.base, self._displayed[index])
        self.query_one("#detail", Static).update("\n".join(lines))

    def action_refresh(self) -> None:
        """The manual refresh key: re-run the open path, no background timer (§6.3)."""
        try:
            self.state.refresh()
        except observability.IndexUnavailable as error:
            self.state.note(str(error))
        self.reflect()

    def action_cycle_sort(self) -> None:
        """Cycle the in-memory sort key — a re-render, never a re-query (Z112(b))."""
        current = self.state.filters.sort
        following = SORT_KEYS[(SORT_KEYS.index(current) + 1) % len(SORT_KEYS)]
        self.state.set_filters(self.state.filters.replace(sort=following))
        self.reflect()

    def action_toggle_order(self) -> None:
        """Flip the sort direction in memory (Z112(b))."""
        self.state.set_filters(
            self.state.filters.replace(descending=not self.state.filters.descending)
        )
        self.reflect()

    def action_clear_filters(self) -> None:
        """Clear every filter dimension; the sort is untouched."""
        self.state.set_filters(self.state.filters.cleared())
        # The abandoned text is no longer applied, so its typo must not survive the clear in
        # the status area (PR #305 #308) — and the widget must agree with the state, so its
        # text goes too. `prevent` keeps the assignment from re-firing `Input.Changed`: its
        # `""` parse would build a default filter set and undo the sort this clear keeps.
        self.state.clear_filter_error()
        if self._widgets_ready:
            with self.prevent(Input.Changed):
                self.query_one("#filters", Input).value = ""
        self.reflect()
