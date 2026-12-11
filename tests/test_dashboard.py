"""Contract and property tests for the `aidw dashboard` TUI (10-OB4.1).

Design of record: ``docs/specs/run-observability.md`` §6.3 (the view), §7.1 (the five query
functions), §9 (the lifecycle and its two notes), §11 AC-11, §12 (the component-level test
approach) and the decision row that settles every seam — ``docs/specs/08-decisions.md`` §17
**Z112**.

§12's TUI bullet is what shapes this file: the tests are **component-level** — the filter
layer, the three renderers and the detail panel are functions and plain objects over a fixture
state tree, so no terminal automation and no Pi model is involved. The one path that cannot
be produced by an environment where the extra exists — a missing ``textual`` — is the import
guard monkeypatched, never an uninstalled extra (Z112(c)), and the frozen gate still executes
everything here because ``textual`` is mirrored into the dev group.

What is pinned, in the order the module implements it:

* packaging — the ``tui`` extra is the only new optional dependency and it is literal, with
  the ``dev`` group mirror that keeps the unchanged frozen gate executing these tests (AC-8,
  Z112(c));
* the in-memory filter layer — repo/workflow/outcome/model/day select rows from **one** fetched
  view, ``model`` matching through the row's own ``models`` join result, with a deterministic
  order and no re-query (Z112(a)/(b));
* the rendered parts — the summary header and both cost panels are the CLI's own report
  helpers over the fetched ``summary``/``stats`` views, and the table's outcome cell is §3.3's
  one formatter (AC-11);
* the details panel — the selected row's **own** ``state.json`` through the renderer
  ``aidw runs show`` uses, byte-identical to that command's output, including a record written
  before ``tool_seconds`` existed (the Pi-log recovery) and a row from another repo (Z112(e));
* the lifecycle — sync-on-open, a peer's lock meaning a stale read with §9's note in the
  in-app status area, a skipped damaged run named the same way, and the refresh key re-running
  that path with no timer (Z112(f));
* the missing-extra refusal — exit 1, one stderr line naming the ``tui`` extra and its install
  command (Z112(d), §14's exit-code paragraph), with exit 2 still reserved for an unknown
  action.
"""

from __future__ import annotations

import asyncio
import fcntl
import os
import random
import subprocess
import tomllib
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from textual.widgets import DataTable, Input, Static
from typer.testing import CliRunner

import aidw
from aidw import cli, dashboard, report
from aidw import observability as obs
from aidw import state as state_mod
from aidw.cli import app
from aidw.outcome import Outcome
from aidw.paths import TargetRepo, WorkspacePaths

runner = CliRunner()

PROJECT_ROOT = Path(aidw.__file__).resolve().parent.parent

#: Two exactly-representable stage costs, so every number below is hand-checkable.
OPUS = "anthropic/claude-opus-4.5"
HAIKU = "anthropic/claude-haiku-4.5"


# --------------------------------------------------------------------------- #
# The fixture state tree (docs/specs/run-observability.md §9.1)
# --------------------------------------------------------------------------- #


def _repo(path: Path) -> Path:
    """A tmp git repository — ``TargetRepo.resolve`` needs one, the state tree does not."""
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    return path


def _workspace(repo: Path) -> WorkspacePaths:
    """The workspace the CLI itself would resolve for ``repo`` (same code path)."""
    return WorkspacePaths.resolve(TargetRepo.resolve(repo))


def _state_base(repo: Path) -> Path:
    """The whole-root base: ``WorkspacePaths.state_root.parent`` (Z92(b))."""
    return _workspace(repo).state_root.parent


def _utc_day(offset: int = 0) -> str:
    return (datetime.now(timezone.utc).date() + timedelta(days=offset)).isoformat()


def _stage(
    name: str,
    *,
    model: str = OPUS,
    cost: float = 0.125,
    tokens: int = 100,
    duration: float = 10.0,
    day: str | None = None,
    log: str | None = None,
) -> state_mod.StageRecord:
    """One stage with hand-set usage, so the totals and panels are checkable by eye."""
    stamp = day or _utc_day(0)
    return state_mod.StageRecord(
        name=name,
        agent="implementer",
        model=model,
        status=state_mod.SUCCEEDED,
        exit_code=0,
        stop_reason="stop",
        attempts=1,
        started_at=f"{stamp}T09:00:00Z",
        ended_at=f"{stamp}T09:00:10Z",
        duration_seconds=duration,
        generation_seconds=duration / 2,
        log=log,
        usage={
            "input_tokens": tokens,
            "output_tokens": 0,
            "cost_usd": cost,
            "total_tokens": tokens,
        },
    )


def _red_gate() -> state_mod.GateOutcome:
    """A non-``passed`` gate outcome — §3.2's rank-1 ``gate-red``."""
    return state_mod.GateOutcome(
        key="suite",
        command=["uv", "run", "--frozen", "pytest"],
        tree="tree-ob41",
        status=state_mod.GATE_FAILED,
        stage="record",
        at="2026-12-08T09:30:00Z",
        exit_code=1,
    )


def _seed_run(
    repo: Path,
    *,
    label: str,
    workflow: str,
    created_at: str,
    stages: tuple[state_mod.StageRecord, ...] = (),
    status: str = state_mod.SUCCEEDED,
    gate_outcomes: tuple[state_mod.GateOutcome, ...] = (),
) -> state_mod.RunState:
    """Publish one run the way a workflow does — the real writers, the real bytes."""
    runs_root = _workspace(repo).state_root / "runs"
    record = state_mod.create_run(runs_root, repo, workflow, label=label, branch=label)
    record = replace(
        record,
        created_at=created_at,
        status=status,
        stages=list(stages),
        gate_outcomes=list(gate_outcomes),
    )
    state_mod.save(runs_root / record.run_id, record)
    return record


@pytest.fixture
def state_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path, Path, dict[str, state_mod.RunState]]:
    """Two repos in one state root, four runs across five days.

    ``alpha``: ``a1`` (today, ``implement``, succeeded, opus 0.125 + haiku 0.0625) and ``a2``
    (three days ago, ``prompt``, ``failed`` through a red gate). ``beta``: ``b1`` (two days
    ago, ``review``, succeeded, opus 0.25) and ``b2`` (five days ago, ``fix``, aborted, no
    stages). The runs are seeded through ``create_run``/``save``, so the index is built from
    the bytes a workflow publishes. Newest first, that is ``a1, b1, a2, b2``.
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    alpha = _repo(tmp_path / "alpha")
    beta = _repo(tmp_path / "beta")
    today, two, three, five = _utc_day(0), _utc_day(-2), _utc_day(-3), _utc_day(-5)
    runs = {
        "a1": _seed_run(
            alpha,
            label="10-OB4.1-a1",
            workflow="implement",
            created_at=f"{today}T09:00:00Z",
            stages=(
                _stage("impliment-task", model=OPUS, cost=0.125, tokens=100, day=today),
                _stage(
                    "test",
                    model=HAIKU,
                    cost=0.0625,
                    tokens=20,
                    duration=5.0,
                    day=today,
                ),
            ),
        ),
        "a2": _seed_run(
            alpha,
            label="10-OB4.1-a2",
            workflow="prompt",
            created_at=f"{three}T09:00:00Z",
            status=state_mod.FAILED,
            gate_outcomes=(_red_gate(),),
        ),
        "b1": _seed_run(
            beta,
            label="10-OB4.1-b1",
            workflow="review",
            created_at=f"{two}T12:00:00Z",
            stages=(_stage("task-reviewer", model=OPUS, cost=0.25, tokens=300, duration=30.0, day=two),),
        ),
        "b2": _seed_run(
            beta,
            label="10-OB4.1-b2",
            workflow="fix",
            created_at=f"{five}T09:00:00Z",
            status=state_mod.ABORTED,
        ),
    }
    return _state_base(alpha), alpha, beta, runs


def _row(
    *,
    repo_slug: str = "acme-aidt",
    run_id: str = "20261214T090000Z-10-OB4.1-implement",
    workflow: str = "implement",
    created_at: str = "2026-12-14T09:00:00Z",
    outcome: str = "succeeded",
    reason: str | None = None,
    cost_usd: float = 0.0,
    models: tuple[str, ...] = (),
) -> obs.RunRow:
    """One hand-built table row — the filter layer's unit under test needs no index."""
    return obs.RunRow(
        repo_slug=repo_slug,
        run_id=run_id,
        workflow=workflow,
        created_at=created_at,
        outcome=outcome,
        reason=reason,
        cost_usd=cost_usd,
        models=models,
    )


# --------------------------------------------------------------------------- #
# Packaging (AC-8, Z112(c)) — the one build-wiring edge this task adds
# --------------------------------------------------------------------------- #


def _pyproject() -> dict[str, Any]:
    with (PROJECT_ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)


def test_the_tui_extra_is_the_only_new_optional_dependency() -> None:
    """AC-8/Z112(c): ``tui = ["textual"]`` literal, mirrored into ``dev``, nothing harder.

    The literal entry is the point — decision 3 pins it with **no version bound** — and the
    dev mirror is what lets the unchanged ``uv sync --frozen`` gate execute these tests
    instead of skipping them (a ``pytest.importorskip`` would pass vacuously).
    """
    project = _pyproject()

    assert project["project"]["optional-dependencies"]["tui"] == ["textual"]
    assert "textual" in project["dependency-groups"]["dev"]
    # AC-8: no new *hard* dependency — the core install is unchanged.
    hard = project["project"]["dependencies"]
    assert not any(str(entry).split(">")[0].split("=")[0] == "textual" for entry in hard)
    assert len(project["project"]["optional-dependencies"]) == 2  # rich + tui


# --------------------------------------------------------------------------- #
# The in-memory filter layer (§6.3, Z112(a)/(b))
# --------------------------------------------------------------------------- #


def test_parse_filters_maps_the_five_dimensions_and_the_sort() -> None:
    """The filter input is ``key=value`` over exactly §6.3's five dimensions (+ sort)."""
    filters = dashboard.parse_filters(
        "repo=acme-aidt workflow=implement outcome=failed model=openai/gpt-5 "
        "day=2026-12-08 sort=cost order=asc"
    )

    assert filters.repo == "acme-aidt"
    assert filters.workflow == "implement"
    assert filters.outcome == "failed"
    assert filters.model == "openai/gpt-5"
    assert filters.day == "2026-12-08"
    assert filters.sort == dashboard.SORT_COST
    assert filters.descending is False
    # No text is the unfiltered default: newest-first, sorted by the run's own order.
    assert dashboard.parse_filters("") == dashboard.DashboardFilters()
    assert dashboard.parse_filters("   ") == dashboard.DashboardFilters()


@pytest.mark.parametrize(
    ("text", "needle"),
    (
        ("repo", "key=value"),
        ("nonsense=1", "unknown filter"),
        ("sort=duration", "unknown sort"),
        ("order=sideways", "unknown order"),
    ),
)
def test_parse_filters_fails_loudly_instead_of_matching_nothing(
    text: str, needle: str
) -> None:
    """A typo is a visible refusal (the CLI's ``--by``/``--metric`` precedent), never silence."""
    with pytest.raises(ValueError, match=needle):
        dashboard.parse_filters(text)


def test_filter_rows_matches_through_the_rows_own_models() -> None:
    """Z112(a)/(b): ``model`` is tuple membership on the row, not a second query.

    A row with two models matches either, a row with none matches no model name, and the
    result is still whole rows from the one view.
    """
    rows = (
        _row(run_id="r1", models=(HAIKU, OPUS)),
        _row(run_id="r2", models=(OPUS,)),
        _row(run_id="r3", models=()),
    )

    view = obs.RunsView(runs=rows)

    matched = dashboard.filter_rows(view, dashboard.DashboardFilters(model=OPUS))
    assert [row.run_id for row in matched] == ["r1", "r2"]
    assert dashboard.filter_rows(
        view, dashboard.DashboardFilters(model=HAIKU)
    ) == (rows[0],)
    assert dashboard.filter_rows(
        view, dashboard.DashboardFilters(model="no-such-model")
    ) == ()
    # Every other dimension is plain equality on the row's own fields.
    assert dashboard.filter_rows(
        view, dashboard.DashboardFilters(day="2026-12-14")
    ) == rows
    assert dashboard.filter_rows(
        view, dashboard.DashboardFilters(workflow="review")
    ) == ()
    assert dashboard.filter_rows(
        view, dashboard.DashboardFilters(outcome="succeeded", repo="acme-aidt")
    ) == rows


def test_sort_rows_is_deterministic_and_breaks_ties_on_identity() -> None:
    """Z105(g) over the table: ``created_at`` descending with ``(repo_slug, run_id)`` ascending.

    The two 12-10 runs share a stamp, so the identity term is the only thing that makes the
    order total; the ``cost`` sort is the second in-memory key and keeps the same tie-break.
    """
    rows = (
        _row(repo_slug="acme-b", run_id="20261210T090000Z-b", created_at="2026-12-10T09:00:00Z", cost_usd=0.5),
        _row(repo_slug="acme-a", run_id="20261212T090000Z-a", created_at="2026-12-12T09:00:00Z", cost_usd=0.1),
        _row(repo_slug="acme-a", run_id="20261210T090000Z-a", created_at="2026-12-10T09:00:00Z", cost_usd=0.2),
    )

    newest_first = dashboard.sort_rows(rows)
    assert [(row.repo_slug, row.run_id) for row in newest_first] == [
        ("acme-a", "20261212T090000Z-a"),
        ("acme-a", "20261210T090000Z-a"),
        ("acme-b", "20261210T090000Z-b"),
    ]
    assert dashboard.sort_rows(rows) == newest_first  # equal inputs, byte-equal order

    oldest_first = dashboard.sort_rows(rows, descending=False)
    assert [row.run_id for row in oldest_first] == [
        "20261210T090000Z-a",
        "20261210T090000Z-b",
        "20261212T090000Z-a",
    ]

    by_cost = dashboard.sort_rows(rows, sort=dashboard.SORT_COST)
    assert [row.cost_usd for row in by_cost] == [0.5, 0.2, 0.1]

    with pytest.raises(ValueError, match="unknown sort"):
        dashboard.sort_rows(rows, sort="duration")


def test_the_filter_layer_narrows_one_fetched_view_without_a_second_query(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Z112(b): a filter or sort change re-renders; it never re-opens or re-queries.

    Both re-entry points are booby-trapped — ``fetch_views`` (the open path) and
    ``observability.runs`` (the query) — so any layout that re-queried per keystroke would
    fail here rather than silently passing a slower test.
    """
    base, _, _, runs = state_tree
    data = dashboard.fetch_views(base)
    fetched = data.runs

    def explode(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("the filter layer must not re-query or re-open the index")

    monkeypatch.setattr(dashboard, "fetch_views", explode)
    monkeypatch.setattr(dashboard.observability, "runs", explode)

    state = dashboard.DashboardState(base, data=data)

    assert [row.run_id for row in state.rows] == [
        runs["a1"].run_id,
        runs["b1"].run_id,
        runs["a2"].run_id,
        runs["b2"].run_id,
    ]

    state.set_filters_text("workflow=implement")
    assert [row.run_id for row in state.rows] == [runs["a1"].run_id]

    state.set_filters_text(f"model={HAIKU}")
    assert [row.run_id for row in state.rows] == [runs["a1"].run_id]

    state.set_filters_text(f"repo={_workspace(state_tree[2]).repo_slug}")
    assert [row.run_id for row in state.rows] == [runs["b1"].run_id, runs["b2"].run_id]

    state.set_filters_text("")
    state.set_filters(state.filters.replace(descending=False))
    assert [row.run_id for row in state.rows] == [
        runs["b2"].run_id,
        runs["a2"].run_id,
        runs["b1"].run_id,
        runs["a1"].run_id,
    ]

    # The one fetched view is untouched by any of it: same object, same rows, same order.
    assert state.data is data
    assert state.data.runs is fetched
    assert [row.run_id for row in fetched.runs] == [
        runs["a1"].run_id,
        runs["b1"].run_id,
        runs["a2"].run_id,
        runs["b2"].run_id,
    ]


def test_a_filter_typo_lands_in_the_status_area(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
) -> None:
    """A bad filter term is surfaced, not swallowed: the rows keep the last good selection."""
    base, _, _, runs = state_tree
    state = dashboard.DashboardState(base, data=dashboard.fetch_views(base))

    with pytest.raises(ValueError, match="unknown filter"):
        state.set_filters_text("nonsense=1")
    assert len(state.rows) == 4

    # The parse failure itself surfaces: the state's one filter-error slot carries it
    # (PR #305 F1) — the app no longer appends a note per keystroke.
    assert "unknown filter" in state.status_text()
    assert len(state.rows) == 4  # the last good selection still renders


def test_input_changed_replaces_the_visible_filter_error_without_recording_notes(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PR #305 F1: the user-visible handler keeps one current parse error.

    ``Input.Changed`` is the seam that previously appended every intermediate typo to the
    open-path notes.  Mounting the real app and driving that handler proves the status widget
    shows only the latest error, while a valid edit clears it; making ``note`` fail also proves
    filter errors do not enter the persistent open-path note stream.
    """
    base, _, _, _ = state_tree
    application = dashboard.DashboardApp(base, data=dashboard.fetch_views(base))

    def filter_errors_must_not_be_open_path_notes(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("filter parse errors must use the single filter-error slot")

    monkeypatch.setattr(application.state, "note", filter_errors_must_not_be_open_path_notes)

    async def exercise() -> None:
        async with application.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            for text in ("r", "re", "repo", "nonsense=1"):
                application.on_input_changed(SimpleNamespace(value=text))

            status = application.query_one("#status", Static)
            expected = "unknown filter: nonsense (expected " + " | ".join(
                dashboard.FILTER_KEYS
            ) + ")"
            assert status.content == expected
            assert "\n" not in str(status.content)

            application.on_input_changed(
                SimpleNamespace(value=f"repo={_workspace(state_tree[2]).repo_slug}")
            )
            assert status.content == ""

    asyncio.run(exercise())


def test_filter_errors_never_accumulate_and_a_valid_filter_clears_them(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
) -> None:
    """PR #305 F1: one error slot, not one line per keystroke — and a parse clears it.

    Typing a term fires ``Input.Changed`` per keystroke, so the intermediate texts are parsed
    too: every one of them fails, and only the latest error may survive. A later valid text
    (the empty string among them) must clear the slot entirely.
    """
    base, _, _, runs = state_tree
    state = dashboard.DashboardState(base, data=dashboard.fetch_views(base))

    # The keystroke sequence of typing `repo=x`: every bare prefix of the key name fails
    # to parse, and each failure replaces the last one in the single slot.
    for text in ("r", "re", "repo"):
        with pytest.raises(ValueError, match="filter term"):
            state.set_filters_text(text)
    with pytest.raises(ValueError, match="unknown filter"):
        state.set_filters_text("nonsense=1")

    # One slot: the latest error only, never the stacked history.
    assert state.status_text().count("\n") == 0
    assert state.status_text() == "unknown filter: nonsense (expected " + " | ".join(
        dashboard.FILTER_KEYS
    ) + ")"

    # Correcting the text clears the status area: no stale error survives a valid filter.
    state.set_filters_text(f"repo={_workspace(state_tree[2]).repo_slug}")
    assert state.status_text() == ""
    assert len(state.rows) == 2


def test_escape_clears_the_filters_the_input_and_the_stale_typo_together(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
) -> None:
    """PR #305 #308: the clear path drops the typo slot the abandoned text left behind.

    Reproduced headlessly through the real app: typing ``nonsense=1`` puts ``unknown filter…``
    in the status area, and the pre-F2 escape cleared the filters while that stale error
    survived them. The cycled sort is the state a clear must keep — and the cleared
    ``#filters`` input is the widget agreement ``prevent(Input.Changed)`` buys, because its
    ``""`` parse would build a default filter set and undo the sort.
    """
    base, _, _, _ = state_tree
    application = dashboard.DashboardApp(base, data=dashboard.fetch_views(base))

    async def exercise() -> None:
        async with application.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            application.action_cycle_sort()
            assert application.state.filters.sort == dashboard.SORT_COST
            status = application.query_one("#status", Static)
            filters_input = application.query_one("#filters", Input)
            filters_input.focus()
            await pilot.press(*"nonsense=1")
            await pilot.pause()
            assert filters_input.value == "nonsense=1"
            assert "unknown filter" in str(status.content)

            await pilot.press("escape")
            await pilot.pause()

            # The widget, the filter state and the status agree: text, filters and slot all
            # cleared — and the sort the clear is documented to keep is still the cycled one.
            assert filters_input.value == ""
            assert str(status.content) == ""
            assert application.state.status_text() == ""
            assert application.state.filters == dashboard.DashboardFilters(
                sort=dashboard.SORT_COST
            )
            assert len(application.state.rows) == 4

    asyncio.run(exercise())


def test_the_sort_path_keeps_the_typo_slot_only_the_clear_path_drops_it(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
) -> None:
    """PR #305 #308: ``set_filters`` never clears the slot — only the clear path does.

    ``action_cycle_sort``/``action_toggle_order`` go through :meth:`set_filters`, and the
    input's typo is still on screen while they run: clearing the slot there would hide a
    live error, so the clear is reserved to ``action_clear_filters``/``clear_filter_error``.
    """
    base, _, _, _ = state_tree
    state = dashboard.DashboardState(base, data=dashboard.fetch_views(base))
    with pytest.raises(ValueError, match="unknown filter"):
        state.set_filters_text("nonsense=1")

    # A sort change re-renders from memory; the typed text is unchanged, so its error stays.
    state.set_filters(state.filters.replace(sort=dashboard.SORT_COST))
    assert "unknown filter" in state.status_text()

    state.clear_filter_error()
    assert state.status_text() == ""

    # §9's open-path notes and the filter error compose without touching each other.
    state.note(report.INDEX_LAGGING_NOTE)
    with pytest.raises(ValueError, match="unknown filter"):
        state.set_filters_text("nonsense=1")
    assert state.status_text() == "\n".join(
        (report.INDEX_LAGGING_NOTE, state._filter_error)
    )


# --------------------------------------------------------------------------- #
# The three rendered parts (§6.3, AC-11)
# --------------------------------------------------------------------------- #


def test_the_header_table_and_panels_render_the_five_query_functions(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
) -> None:
    """AC-11: header, table and both panels come from the views fetched once, no re-derivation.

    The header and every panel are the CLI's own report helpers over the same structures
    (§6.2's text views), so the TUI cannot word a number differently from the command; the
    table's outcome cell is §3.3's one formatter, which is why the gate-red run reads
    ``failed (gate-red)`` rather than a bare status word.
    """
    base, _, _, runs = state_tree
    data = dashboard.fetch_views(base)

    assert data.summary.today == _utc_day(0)
    assert dashboard.summary_header(data.summary) == "\n".join(
        report.summary_lines(data.summary)
    )
    assert dashboard.cost_by_model(data.stats) == "\n".join(
        report.stats_lines(data.stats, by="model", metric="cost")
    )
    assert dashboard.cost_by_day(data.stats) == "\n".join(
        report.stats_lines(data.stats, by="day", metric="cost")
    )
    # The panels are all-time (§6.3 names no window for them): both days the runs sit on.
    assert _utc_day(0) in dashboard.cost_by_day(data.stats)
    assert _utc_day(-2) in dashboard.cost_by_day(data.stats)

    cells = dashboard.table_rows(data.runs, dashboard.DashboardFilters())
    assert cells[0] == (
        f"{_utc_day(0)}T09:00:00Z",
        _workspace(state_tree[1]).repo_slug,
        runs["a1"].run_id,
        "implement",
        "succeeded",
        "$0.1875",
        f"{HAIKU},{OPUS}",
    )
    assert [row[4] for row in cells] == [
        "succeeded",
        "succeeded",
        "failed (gate-red)",
        "aborted (aborted)",
    ]
    # A dimension the operator did not type leaves the row set alone.
    assert dashboard.table_rows(data.runs, dashboard.DashboardFilters(day=_utc_day(-3)))[0][
        2
    ] == runs["a2"].run_id


def test_the_app_mounts_and_paints_the_fetched_views(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
) -> None:
    """AC-11 on a real (headless) screen: header, panels, status area and the run table.

    §12 asks for component-level coverage rather than terminal automation, so this mounts the
    real widget tree once and asserts what it paints: the header and both panels are the
    report helpers' text, the status area is empty when §9 has nothing to say, the table holds
    one row per fetched run, a filter change re-renders it without a re-query, and ``enter``
    on a row puts that run's ``runs show`` rendering in the detail panel.
    """
    base, alpha, _, runs = state_tree
    data = dashboard.fetch_views(base)
    application = dashboard.DashboardApp(base, data=data)

    async def exercise() -> None:
        async with application.run_test(size=(120, 40)) as pilot:
            await pilot.pause()

            assert application.query_one("#summary", Static).content == (
                dashboard.summary_header(data.summary)
            )
            assert application.query_one("#cost-by-model", Static).content == (
                dashboard.cost_by_model(data.stats)
            )
            assert application.query_one("#cost-by-day", Static).content == (
                dashboard.cost_by_day(data.stats)
            )
            # Nothing to warn about: the index was current when it was fetched.
            assert application.query_one("#status", Static).content == ""

            table = application.query_one("#runs", DataTable)
            assert table.row_count == 4

            # A filter change re-renders from the same fetch (Z112(b)).
            application.state.set_filters_text("workflow=implement")
            application.reflect()
            await pilot.pause()
            assert table.row_count == 1
            application.state.set_filters_text("")
            application.reflect()
            await pilot.pause()
            assert table.row_count == 4

            # `enter` on a row: that run's own `state.json`, in the shared rendering.
            application.on_data_table_row_selected(SimpleNamespace(cursor_row=0))
            detail = application.query_one("#detail", Static).content
            assert detail.splitlines() == dashboard.detail_lines(base, data.runs.runs[0])

    asyncio.run(exercise())


def test_the_table_holds_focus_at_mount_so_the_bindings_reach_the_app(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
) -> None:
    """§17 Z114: the app's single-letter bindings must work before the operator tabs.

    Textual routes printable keys to the focused widget, so an input-first default made
    ``r``/``s``/``o``/``q`` type themselves into the filter box — the 10-OB4.1 integration pass
    saw ``q`` produce ``filter term 'q' is not key=value …`` instead of a quit, and the footer
    show only ``esc Clear filters``. The table holds focus instead; one ``tab`` still reaches
    the filter, which is why the inverse (a focused input swallowing ``s``) is asserted too.
    """
    base, _, _, _ = state_tree
    application = dashboard.DashboardApp(base, data=dashboard.fetch_views(base))

    async def exercise() -> None:
        async with application.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            table = application.query_one("#runs", DataTable)
            filters_input = application.query_one("#filters", Input)
            assert application.focused is table

            # `s`/`o` reach their actions: the sort cycles and flips, the input stays empty.
            await pilot.press("s")
            await pilot.pause()
            assert application.state.filters.sort == dashboard.SORT_COST
            await pilot.press("o")
            await pilot.pause()
            assert application.state.filters.descending is False
            assert filters_input.value == ""

            # …and `tab` moves focus into the filter, where the same key is input text.
            await pilot.press("tab")
            await pilot.pause()
            assert application.focused is filters_input
            await pilot.press("s")
            await pilot.pause()
            assert filters_input.value == "s"

    asyncio.run(exercise())


def test_the_two_empty_states_are_worded_apart(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
    tmp_path: Path,
) -> None:
    """§6.3/§17 Z114: ``no runs`` and ``no runs match these filters`` are not interchangeable.

    A filter that matches none of the fetched runs is not an empty index, and an empty state
    root has nothing to filter. The integration pass found ``reflect`` answering each case with
    the other's sentence, and no test pinned either string — so both directions are asserted
    against the mounted screen here.
    """
    base, _, _, _ = state_tree
    application = dashboard.DashboardApp(base, data=dashboard.fetch_views(base))
    # A base that has never recorded a run: the open path builds an empty index from it.
    empty_base = tmp_path / "empty-state"
    empty = dashboard.DashboardApp(empty_base, data=dashboard.fetch_views(empty_base))

    async def exercise() -> None:
        async with application.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            application.state.set_filters_text("model=no-such-model")
            application.reflect()
            await pilot.pause()
            assert application.query_one("#runs", DataTable).row_count == 0
            assert str(application.query_one("#detail", Static).content) == (
                "no runs match these filters"
            )

        async with empty.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            assert empty.state.data is not None
            assert empty.state.data.runs.runs == ()
            assert empty.query_one("#runs", DataTable).row_count == 0
            assert str(empty.query_one("#detail", Static).content) == "no runs"

    asyncio.run(exercise())


# --------------------------------------------------------------------------- #
# The details panel — the `runs show` rendering (Z112(e), AC-10/AC-11)
# --------------------------------------------------------------------------- #


def _show(repo: Path, run_id: str):
    """``aidw --repo <repo> runs show <run-id>`` — the command the panel must match."""
    return runner.invoke(app, ["--repo", str(repo), "runs", "show", run_id])


def test_the_detail_panel_is_byte_identical_to_runs_show(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
) -> None:
    """AC-11: ``enter`` prints exactly what ``aidw runs show`` prints for that run.

    Both surfaces call the shared renderer, so this compares the *dashboard's* lines with the
    **command's** stdout for the same record — the proof that the panel is one rendering
    rather than a second one that happens to look similar.
    """
    base, alpha, _, runs = state_tree
    data = dashboard.fetch_views(base)
    rows = {row.run_id: row for row in data.runs.runs}

    for key in ("a1", "a2"):
        result = _show(alpha, runs[key].run_id)
        assert result.exit_code == 0, result.output
        lines = dashboard.detail_lines(base, rows[runs[key].run_id])
        assert lines == result.stdout.rstrip("\n").splitlines()


def test_the_detail_panel_recovers_tool_time_before_rendering(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
) -> None:
    """AC-10/AC-11: a record predating ``tool_seconds`` reads the same in both surfaces.

    The recovery (:func:`aidw.report.recovered_stage`) runs *before* the rendering, which is
    why the panel shows the same ``timing``/``tools`` lines the command does instead of
    silently diverging on an older record.
    """
    base, alpha, _, _ = state_tree
    record = _seed_run(
        alpha,
        label="10-OB4.1-legacy",
        workflow="implement",
        created_at=f"{_utc_day(-1)}T09:00:00Z",
        stages=(
            _stage(
                "test",
                model=HAIKU,
                cost=0.01,
                tokens=5,
                duration=100.0,
                day=_utc_day(-1),
                log="stages/test.jsonl",
            ),
        ),
    )
    log = _workspace(alpha).state_root / "runs" / record.run_id / "stages" / "test.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(
        "\n".join(
            [
                '{"type": "tool_execution_end", "toolCallId": "a", "toolName": "read", '
                '"durationMs": 42000}',
                '{"type": "tool_execution_end", "toolCallId": "b", "toolName": "bash", '
                '"durationMs": 8000}',
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    data = dashboard.fetch_views(base)
    row = next(item for item in data.runs.runs if item.run_id == record.run_id)
    lines = dashboard.detail_lines(base, row)

    assert "          timing: ai=50s tools=50s" in lines
    assert "          tools:  read=42s bash=8s" in lines
    shown = _show(alpha, record.run_id)
    assert shown.exit_code == 0, shown.output
    assert lines == shown.stdout.rstrip("\n").splitlines()


def test_the_detail_panel_resolves_the_rows_own_repo(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
) -> None:
    """§6.3's path rule: a row from another repo reads **that** repo's ``state.json``.

    The table spans the whole state root while ``runs show`` reads the current repo's runs
    root, so reusing show's resolution verbatim would fail to find ``beta``'s run here. The
    two runs are given different outcomes so a wrong-repo render is visible rather than an
    equally plausible empty panel.
    """
    base, alpha, beta, runs = state_tree
    beta_slug = _workspace(beta).repo_slug
    alpha_slug = _workspace(alpha).repo_slug
    assert beta_slug != alpha_slug

    data = dashboard.fetch_views(base)
    row = next(item for item in data.runs.runs if item.run_id == runs["b1"].run_id)
    assert row.repo_slug == beta_slug

    lines = dashboard.detail_lines(base, row)
    assert lines[0] == f"run:      {runs['b1'].run_id}"
    assert "status:   succeeded" in lines
    assert "detail unavailable" not in "\n".join(lines)
    # And it is the same rendering that repo's own `runs show` prints.
    shown = _show(beta, runs["b1"].run_id)
    assert lines == shown.stdout.rstrip("\n").splitlines()


def test_the_detail_panel_reports_an_unreadable_record(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
) -> None:
    """§9: one damaged run is skipped, never a crash — the panel names the path instead."""
    base, alpha, _, runs = state_tree
    data = dashboard.fetch_views(base)
    row = next(item for item in data.runs.runs if item.run_id == runs["a1"].run_id)
    state_mod.state_path(_workspace(alpha).state_root / "runs" / runs["a1"].run_id).unlink()

    lines = dashboard.detail_lines(base, row)

    assert lines[0] == f"run:      {runs['a1'].run_id}"
    assert "detail unavailable" in lines[1]
    assert str(_workspace(alpha).state_root) in lines[1]


# --------------------------------------------------------------------------- #
# The lifecycle — sync on open, §9's notes in the status area, a manual refresh
# --------------------------------------------------------------------------- #


def test_the_open_path_syncs_a_missing_or_stale_index(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
) -> None:
    """§4.1/§9: opening the dashboard rebuilds a missing index and indexes a newer run.

    The refresh key re-runs exactly this path (Z112(f)), so the second half drives
    :meth:`DashboardState.refresh` and a run written in between is visible — no snapshot is
    reused across an explicit refresh.
    """
    base, alpha, _, runs = state_tree
    assert not obs.db_path(base).exists()

    state = dashboard.DashboardState(base)
    state.refresh()

    assert obs.db_path(base).is_file()
    assert [row.run_id for row in state.rows][0] == runs["a1"].run_id
    assert len(state.rows) == 4

    late = _seed_run(
        alpha,
        label="10-OB4.1-late",
        workflow="review",
        created_at=f"{_utc_day(0)}T23:00:00Z",
        stages=(_stage("task-reviewer", model=OPUS, cost=0.5, tokens=1, day=_utc_day(0)),),
    )
    assert obs.is_stale(base) is True
    assert late.run_id not in {row.run_id for row in state.rows}  # the old fetch

    state.refresh()

    assert [row.run_id for row in state.rows][0] == late.run_id
    assert len(state.rows) == 5


def test_the_refresh_key_reruns_the_open_path_and_there_is_no_timer(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Z112(f): ``r`` re-runs the open path; v1 has no background timer.

    The binding table is the surface the keypress reaches, and ``action_refresh`` is what the
    keypress runs; a counter around the open path proves the second call is real. The absence
    of a timer is asserted on the module's own source, because "no background refresh" is a
    property of the code, not of a widget count.
    """
    base, _, _, _ = state_tree
    calls: list[Path] = []
    real = dashboard.fetch_views

    def counting(path: Path) -> dashboard.DashboardData:
        calls.append(Path(path))
        return real(path)

    monkeypatch.setattr(dashboard, "fetch_views", counting)

    assert ("r", "refresh") in [(binding.key, binding.action) for binding in dashboard.DashboardApp.BINDINGS]

    application = dashboard.DashboardApp(base, data=real(base))
    assert calls == []
    application.action_refresh()

    assert calls == [base]
    assert application.state.data is not None
    assert dashboard.DashboardApp.BINDINGS  # a manual refresh, not a keyboard-less surface
    source = Path(dashboard.__file__).read_text(encoding="utf-8")
    assert "set_interval" not in source
    assert "Timer(" not in source


def test_the_open_path_reads_the_existing_index_when_a_peer_holds_the_sync_lock(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """§9/Z112(f): a held sync lock means *read*, and the note lands in the status area.

    Nothing is rebuilt behind the peer's lock, the pre-sync snapshot is what renders, and the
    status area carries the CLI's own wording — where the alternate screen cannot wipe it.
    """
    base, alpha, _, _ = state_tree
    before = dashboard.fetch_views(base)

    _seed_run(
        alpha,
        label="10-OB4.1-lagging",
        workflow="review",
        created_at=f"{_utc_day(0)}T23:30:00Z",
        stages=(_stage("task-reviewer", model=OPUS, cost=0.25, tokens=1, day=_utc_day(0)),),
    )
    assert obs.is_stale(base) is True

    monkeypatch.setattr(obs, "SYNC_LOCK_TIMEOUT_SECONDS", 0.05)
    fd = os.open(obs.db_lock_path(base), os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stalled = dashboard.fetch_views(base)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)

    assert stalled.runs == before.runs
    assert stalled.notes == (report.INDEX_LAGGING_NOTE,)
    state = dashboard.DashboardState(base, data=stalled)
    assert state.status_text() == report.INDEX_LAGGING_NOTE
    assert obs.is_stale(base) is True  # nothing was rebuilt behind the peer's lock


def test_the_open_path_names_a_skipped_damaged_run_in_the_status_area(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
) -> None:
    """§9/Z107(f)/Z112(f): a lazy sync that skipped a run says so — in the app, not stderr."""
    base, alpha, _, runs = state_tree
    damaged = _workspace(alpha).state_root / "runs" / runs["a1"].run_id
    state_mod.state_path(damaged).write_text("{not json", encoding="utf-8")

    data = dashboard.fetch_views(base)

    assert data.notes == (report.index_unreadable_note(1),)
    assert "1 run(s) could not be read" in data.notes[0]
    assert runs["a1"].run_id not in {row.run_id for row in data.runs.runs}
    assert len(data.runs.runs) == 3


# --------------------------------------------------------------------------- #
# The missing `textual` extra (§9's missing-extra bullet, §14, Z112(d))
# --------------------------------------------------------------------------- #


def _missing_textual() -> Any:
    raise ModuleNotFoundError("No module named 'textual'", name="textual")


def test_a_missing_textual_extra_is_one_stderr_line_and_exit_one(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Z112(d): valid argv, unusable environment — exit **1**, one line naming the extra.

    The guard is monkeypatched rather than the extra uninstalled (Z112(c)/§12): the dev group
    always carries ``textual``, so an ``importorskip`` would pass vacuously. Exit 2 stays
    reserved for argv misuse, so a script can tell a missing extra from a typo'd flag.
    """
    _, alpha, _, _ = state_tree
    monkeypatch.setattr(cli, "_dashboard_module", _missing_textual)

    result = runner.invoke(app, ["--repo", str(alpha), "dashboard"])

    assert result.exit_code == cli.EXIT_STAGE_FAILURE, result.output
    assert result.stdout == ""
    lines = [line for line in result.stderr.splitlines() if line.strip()]
    assert len(lines) == 1, lines
    assert "tui" in lines[0]
    assert "pip install" in lines[0]
    assert "aidt[tui]" in lines[0]
    assert "Traceback" not in result.stderr


def test_an_unknown_action_stays_the_exit_two_usage_error(
    state_tree: tuple[Path, Path, Path, dict[str, state_mod.RunState]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """§6.3/Z112(g): an unknown action is argv misuse, so exit 2 — the guard never runs."""
    _, alpha, _, _ = state_tree
    monkeypatch.setattr(cli, "_dashboard_module", _missing_textual)

    result = runner.invoke(app, ["--repo", str(alpha), "dashboard", "serve"])

    assert result.exit_code == cli.EXIT_USAGE, result.output
    assert "unknown action: serve" in result.stderr
    assert cli.MISSING_TUI_MESSAGE not in result.stderr


# --------------------------------------------------------------------------- #
# Seeded property runs (pinned seed + numRuns; pytest only, no hypothesis)
# --------------------------------------------------------------------------- #

#: Pinned ``seed`` + ``numRuns`` (AGENTS.md "Tests": the sample *is* the seed, so a failure
#: reproduces exactly).
DASHBOARD_PROPERTY_SEED = 20261214
DASHBOARD_PROPERTY_RUNS = 25
SHOW_PROPERTY_SEED = 20261215
SHOW_PROPERTY_RUNS = 15

_PROPERTY_SLUGS = ("acme-aidt", "acme-other", "acme-third")
_PROPERTY_WORKFLOWS = ("implement", "review", "fix", "prompt")
_PROPERTY_OUTCOMES = (
    ("succeeded", None),
    ("running", None),
    ("failed", "gate-red"),
    ("blocked", "review-blocked"),
    ("aborted", "aborted"),
    ("interrupted", "interrupted"),
)
_PROPERTY_MODELS = (OPUS, HAIKU, "openai/gpt-5")
_PROPERTY_DAYS = (
    "2026-12-01",
    "2026-12-05",
    "2026-12-08",
    "2026-12-10",
    "2026-12-14",
)


def _random_row(rng: random.Random, index: int) -> obs.RunRow:
    day = rng.choice(_PROPERTY_DAYS)
    outcome, reason = rng.choice(_PROPERTY_OUTCOMES)
    models = tuple(
        sorted(rng.sample(_PROPERTY_MODELS, rng.randint(0, len(_PROPERTY_MODELS))))
    )
    return _row(
        repo_slug=rng.choice(_PROPERTY_SLUGS),
        run_id=f"{day.replace('-', '')}T{index + 9:02d}0000Z-10-OB4.1-property",
        workflow=rng.choice(_PROPERTY_WORKFLOWS),
        created_at=f"{day}T{index % 24:02d}:00:00Z",
        outcome=outcome,
        reason=reason,
        cost_usd=round(rng.uniform(0.0, 2.0), 4),
        models=models,
    )


def _property_expected(
    rows: tuple[obs.RunRow, ...], filters: dashboard.DashboardFilters
) -> tuple[obs.RunRow, ...]:
    """The oracle: the spec's selection and order, recomputed in plain Python."""
    selected = [row for row in rows if dashboard.matches(row, filters)]
    identity = sorted(selected, key=lambda row: (row.repo_slug, row.run_id))
    if filters.sort == dashboard.SORT_CREATED:
        primary = lambda row: row.created_at  # noqa: E731 - the oracle's own key
    else:
        primary = lambda row: row.cost_usd  # noqa: E731
    return tuple(sorted(identity, key=primary, reverse=filters.descending))


def test_filter_layer_property() -> None:
    """Seeded property run over the in-memory filter layer (``seed``/``numRuns`` above).

    For every generated view and filter set: the result is a subset of the one fetched view in
    the spec's order and equals the Python oracle; nothing is mutated (rows, view and filters
    are identical afterwards); every row it returns really matches and every row it drops
    really does not; the default sort is §7.1's ``created_at`` order with the
    ``(repo_slug, run_id)`` tie-break; and two calls are byte-equal (Z105(g), Z112(b)).
    """
    rng = random.Random(DASHBOARD_PROPERTY_SEED)

    for case in range(DASHBOARD_PROPERTY_RUNS):
        rows = tuple(_random_row(rng, index) for index in range(rng.randint(0, 12)))
        view = obs.RunsView(runs=rows)
        before = tuple(view.runs)

        filters = dashboard.DashboardFilters(
            repo=rng.choice([*_PROPERTY_SLUGS, None]),
            workflow=rng.choice([*_PROPERTY_WORKFLOWS, None]),
            outcome=rng.choice([outcome for outcome, _ in _PROPERTY_OUTCOMES] + [None]),
            model=rng.choice([*_PROPERTY_MODELS, "no-such-model", None]),
            day=rng.choice([*_PROPERTY_DAYS, None]),
            sort=rng.choice(dashboard.SORT_KEYS),
            descending=rng.choice([True, False]),
        )

        result = dashboard.filter_rows(view, filters)

        assert result == _property_expected(rows, filters), case
        assert dashboard.filter_rows(view, filters) == result, case
        assert set(result) <= set(rows), case
        assert all(dashboard.matches(row, filters) for row in result), case
        assert {id(row) for row in result} <= {id(row) for row in rows}, case
        assert not [row for row in rows if dashboard.matches(row, filters) and row not in result], case
        # Nothing was mutated: the view, its rows and the filters are as they were.
        assert view.runs is before, case
        assert view.runs == before, case
        assert filters == dashboard.DashboardFilters(
            repo=filters.repo,
            workflow=filters.workflow,
            outcome=filters.outcome,
            model=filters.model,
            day=filters.day,
            sort=filters.sort,
            descending=filters.descending,
        ), case

        # The table renders exactly the selected rows, in the same order.
        cells = dashboard.table_rows(view, filters)
        assert [cell[2] for cell in cells] == [row.run_id for row in result], case
        assert [cell[4] for cell in cells] == [
            report.outcome_line(Outcome(row.outcome, row.reason)) for row in result
        ], case


def _random_stage(rng: random.Random, index: int) -> state_mod.StageRecord:
    return state_mod.StageRecord(
        name=f"stage-{index}",
        agent=rng.choice(("implementer", "reviewer", "fixer")),
        model=rng.choice(_PROPERTY_MODELS),
        status=rng.choice(
            (state_mod.SUCCEEDED, state_mod.FAILED, state_mod.SKIPPED)
        ),
        exit_code=rng.choice((0, 1)),
        stop_reason=rng.choice(("stop", "error", None)),
        attempts=rng.choice((1, 2)),
        started_at=f"{rng.choice(_PROPERTY_DAYS)}T09:00:00Z",
        ended_at=f"{rng.choice(_PROPERTY_DAYS)}T09:00:10Z",
        duration_seconds=round(rng.uniform(0.0, 60.0), 3),
        cost_usd=round(rng.uniform(0.0, 1.0), 4),
        tool_seconds=None if rng.random() < 0.5 else round(rng.uniform(0.0, 10.0), 3),
        tool_breakdown={} if rng.random() < 0.5 else {"bash": 1.5},
        usage=None
        if rng.random() < 0.3
        else {
            "input_tokens": rng.randint(0, 1000),
            "output_tokens": rng.randint(0, 500),
            "total_tokens": rng.randint(0, 1500),
            "cost_usd": round(rng.uniform(0.0, 1.0), 4),
        },
        error=None if rng.random() < 0.5 else "boom",
        artifacts={"out": "final.md"} if rng.random() < 0.3 else {},
    )


def test_show_renderer_property(tmp_path: Path) -> None:
    """Seeded property run over the shared ``runs show`` renderer (pinned seed above).

    The renderer is what the detail panel and ``aidw runs show`` both call, so its invariants
    are the AC-10/AC-11 ones: the two forms describe one record (the status line is §3.3's
    rendering of the same classification, ``reason`` is null exactly when the text is bare,
    ``branch`` is null exactly when the text prints ``-``), a stage printed equals a stage in
    the JSON payload, the dict's key order is fixed, nothing mutates the record, and two calls
    are byte-equal. Recovery is exercised by the generated stages that carry a
    ``tool_breakdown``/``tool_seconds`` mixture.
    """
    rng = random.Random(SHOW_PROPERTY_SEED)

    for case in range(SHOW_PROPERTY_RUNS):
        run_id = f"20261214T{case:02d}0000Z-10-OB4.1-property"
        record = state_mod.RunState(
            run_id=run_id,
            workflow=rng.choice(_PROPERTY_WORKFLOWS),
            created_at=f"{rng.choice(_PROPERTY_DAYS)}T09:00:00Z",
            repo_root=str(tmp_path / f"repo-{case}"),
            status=rng.choice(
                (
                    state_mod.SUCCEEDED,
                    state_mod.FAILED,
                    state_mod.RUNNING,
                    state_mod.ABORTED,
                    state_mod.BLOCKED,
                )
            ),
            git={"branch": rng.choice(("10-OB4.1", "", None))},
            stages=[_random_stage(rng, index) for index in range(rng.randint(0, 3))],
        )
        run_directory = tmp_path / f"run-{case}"
        run_directory.mkdir()
        state_mod.save(run_directory, record)
        loaded = state_mod.load(run_directory)
        before = loaded.to_dict()

        lines = report.show_lines(
            loaded, run_directory=run_directory, state_root=tmp_path / "state"
        )
        payload = report.show_dict(
            loaded, run_directory=run_directory, state_root=tmp_path / "state"
        )

        assert loaded.to_dict() == before, case
        assert payload["run_id"] == run_id, case
        assert list(payload) == [
            "run_id",
            "workflow",
            "outcome",
            "reason",
            "branch",
            "stages",
            "gates",
            "gate_outcomes",
        ], case
        assert payload["branch"] == (loaded.git.get("branch") or None), case
        assert f"branch:   {loaded.git.get('branch') or '-'}" in lines, case
        assert f"status:   {report.outcome_line(Outcome(payload["outcome"], payload["reason"]))}" in lines, case
        assert (payload["reason"] is None) == (payload["outcome"] in ("succeeded", "running")), case
        assert len(payload["stages"]) == len(loaded.stages), case
        printed = [line for line in lines if line.startswith("  stage ")]
        assert len(printed) == len(loaded.stages), case
        assert lines == report.show_lines(
            loaded, run_directory=run_directory, state_root=tmp_path / "state"
        ), case
        assert payload == report.show_dict(
            loaded, run_directory=run_directory, state_root=tmp_path / "state"
        ), case
