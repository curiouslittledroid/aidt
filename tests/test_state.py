"""Tests for run state, persistence, and resumability metadata."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from aidw import state
from aidw.state import (
    PLANNED,
    GateRecord,
    RunState,
    StageRecord,
    create_run,
    find_run,
    latest_for_branch,
    list_runs,
    load,
    new_run_id,
    planned_run,
    sanitize_label,
    save,
    session_id,
)


def test_planned_run_mints_no_id_and_writes_nothing(tmp_path: Path) -> None:
    """W1.2 (c1/c2): a plan's record is the literal id, and nothing is published.

    Hand-checked against ``create_run``: same arguments, same record fields, but the run id
    is :data:`state.PLANNED_RUN_ID` instead of a timestamped one, no ``state.json`` is
    written, and the planned stage's session id is therefore deterministic — the reason a
    dry run prints byte-identical output twice. ``create_run`` itself is unchanged: it still
    mints an id and still publishes.
    """
    planned = planned_run(
        tmp_path,
        tmp_path,
        "implement",
        label="03-E4.1",
        task={"phase": "03", "task": "E4.1"},
        branch="03-E4.1",
    )

    assert planned.run_id == state.PLANNED_RUN_ID == "<planned>"
    assert planned.workflow == "implement"
    assert planned.task == {"phase": "03", "task": "E4.1"}
    assert planned.git == {"branch": "03-E4.1"}
    assert list(tmp_path.iterdir()) == []  # no run directory, no state.json
    assert session_id(planned.run_id, "implementer", "impliment-task", shared=False) == (
        "aidw-<planned>-implementer-impliment-task"
    )
    # Two plans are byte-identical in the fields the dry-run plan prints.
    again = planned_run(tmp_path, tmp_path, "implement", label="03-E4.1")
    assert again.run_id == planned.run_id
    assert list(tmp_path.iterdir()) == []

    real = create_run(tmp_path, tmp_path, "implement", label="03-E4.1")
    assert real.run_id != planned.run_id
    assert (tmp_path / real.run_id / "state.json").is_file()


def test_sanitize_label() -> None:
    assert sanitize_label("03-E2.9") == "03-E2.9"
    assert sanitize_label("docs/task prompts/x") == "docs-task-prompts-x"
    assert sanitize_label("///") == "run"


def test_new_run_id_has_label_then_workflow_suffix() -> None:
    run_id = new_run_id("03-E2.9", "implement")
    assert run_id.endswith("-03-E2.9-implement")
    assert "T" in run_id


def test_new_run_id_distinguishes_workflows_for_one_label() -> None:
    ids = {new_run_id("03-E2.9", w) for w in ("prompt", "implement", "review", "fix")}
    # The stamp may collide within the same second; the workflow segment is what differs.
    assert {run_id.rsplit("-", 1)[-1] for run_id in ids} == {
        "prompt",
        "implement",
        "review",
        "fix",
    }
    assert all(run_id.split("-", 1)[1].startswith("03-E2.9-") for run_id in ids)


def test_new_run_id_sanitizes_both_segments() -> None:
    run_id = new_run_id("03/E2.9", "approve followups")
    assert run_id.endswith("-03-E2.9-approve-followups")


def test_new_run_id_does_not_repeat_a_workflow_already_in_the_label() -> None:
    # Guards the "workflow appears exactly once, at the end" invariant.
    assert new_run_id("pr-42-fix", "fix").endswith("-pr-42-fix")
    assert new_run_id("implement", "implement").endswith("-implement")
    # A label that merely contains the name keeps its own suffix.
    assert new_run_id("pr-42-fixups", "fix").endswith("-pr-42-fixups-fix")


def test_create_run_puts_workflow_in_the_directory_name(tmp_path: Path) -> None:
    run = create_run(tmp_path, tmp_path, "implement", label="03-E2.9", branch="03-E2.9")
    assert run.run_id.endswith("-03-E2.9-implement")
    assert (tmp_path / run.run_id / "state.json").is_file()


def test_create_save_load_round_trip(tmp_path: Path) -> None:
    run = create_run(tmp_path, tmp_path, "implement", label="t", branch="03-E2.9")
    run.record_stage(StageRecord(name="impliment-task", agent="implementer", model="m"))
    run.record_gate(GateRecord(name="g", decision="approved", mechanism="--yes", at="now"))
    save(tmp_path / run.run_id, run)

    loaded = load(tmp_path / run.run_id)
    assert loaded.run_id == run.run_id
    assert loaded.workflow == "implement"
    assert loaded.stages[0].name == "impliment-task"
    assert loaded.gates[0].decision == "approved"
    assert loaded.git["branch"] == "03-E2.9"


def test_record_stage_replaces_existing(tmp_path: Path) -> None:
    run = create_run(tmp_path, tmp_path, "stage", label="t")
    run.record_stage(StageRecord(name="s", agent="a", model="m", status=PLANNED))
    run.record_stage(StageRecord(name="s", agent="a", model="m", status="succeeded"))
    assert len(run.stages) == 1
    assert run.stages[0].status == "succeeded"


def test_list_find_latest(tmp_path: Path) -> None:
    first = create_run(tmp_path, tmp_path, "stage", label="one", branch="b")
    second = create_run(tmp_path, tmp_path, "stage", label="two", branch="b")
    found = list_runs(tmp_path)
    assert {r.run_id for r in found} == {first.run_id, second.run_id}
    assert find_run(tmp_path, first.run_id) is not None
    assert find_run(tmp_path, "missing") is None
    assert latest_for_branch(tmp_path, "b") is not None


def test_schema_version_guard(tmp_path: Path) -> None:
    directory = tmp_path / "run"
    directory.mkdir()
    (directory / "state.json").write_text(
        json.dumps({"schema_version": 999, "run_id": "x"}), encoding="utf-8"
    )
    with pytest.raises(ValueError):
        load(directory)


def test_load_refuses_a_document_that_is_not_an_object(tmp_path: Path) -> None:
    """A JSON array is not a run record, and ``ValueError`` is the class callers skip (Z94)."""
    directory = tmp_path / "run"
    directory.mkdir()
    (directory / "state.json").write_text("[]", encoding="utf-8")

    with pytest.raises(ValueError, match="must be a JSON object"):
        load(directory)


def test_load_refuses_a_record_without_its_identity(tmp_path: Path) -> None:
    """Fail closed: an unnamed or root-less record cannot be listed, classified or resumed."""
    directory = tmp_path / "run"
    directory.mkdir()
    (directory / "state.json").write_text(
        json.dumps({"schema_version": state.SCHEMA_VERSION, "run_id": "x"}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="incomplete run record"):
        load(directory)


def test_load_refuses_a_record_of_the_wrong_shape(tmp_path: Path) -> None:
    """A shape defect is refused as ``ValueError``, never as an ``AttributeError`` crash.

    ``list_runs`` and ``observability.sync`` skip a record only when ``load`` *refuses* it, so a
    wrong shape that parsed as JSON but escaped as ``AttributeError``/``TypeError`` would abort
    the whole walk instead of skipping one damaged run (docs/specs/run-observability.md §9, Z93's
    open edge, closed by Z94). Z95 extends the same refusal one level deeper, to the entries
    inside ``stages``/``gates``/``gate_outcomes``: ``stages: [{}]`` raised ``TypeError`` out of
    ``StageRecord(**...)`` and ``usage: "oops"`` loaded only to crash ``RunState.totals()``
    with ``AttributeError``.
    """
    directory = tmp_path / "run"
    directory.mkdir()
    identity = {
        "schema_version": state.SCHEMA_VERSION,
        "run_id": "20260101T000000Z-x-implement",
        "workflow": "implement",
        "created_at": "2026-01-01T00:00:00Z",
        "repo_root": str(tmp_path),
    }

    for broken in (
        {**identity, "stages": {"not": "a list"}},
        {**identity, "stages": ["not-an-object"]},
        {**identity, "gates": "once"},
        {**identity, "gate_outcomes": [1]},
        {**identity, "git": "main"},
        {**identity, "task": []},
        {**identity, "pr": 0},
        {**identity, "resume": False},
        {**identity, "workflow": None},
        # Entry-level damage (Z95): the containers are right, the entries are not.
        {**identity, "stages": [{}]},
        {**identity, "stages": [{"agent": "a", "model": "m"}]},
        {
            **identity,
            "stages": [
                {"name": "s", "agent": "a", "model": "m", "usage": "oops"}
            ],
        },
        # Z96: a timestamp that is not a string made the index's `min`/`max` raise the
        # `TypeError` no skip set contains — a *missing* one is still the additive default.
        {
            **identity,
            "stages": [
                {"name": "s", "agent": "a", "model": "m", "started_at": 123}
            ],
        },
        {
            **identity,
            "stages": [
                {"name": "s", "agent": "a", "model": "m", "ended_at": ["t"]}
            ],
        },
        # Z97's re-review F1: ``error``/``stop_reason`` are dereferenced by the classifier
        # (``(stage.error or "").startswith(...)``) before any bind, so a non-string there
        # aborted ``classify_run`` with ``AttributeError``.
        {
            **identity,
            "stages": [
                {"name": "s", "agent": "a", "model": "m", "error": {"x": 1}}
            ],
        },
        {
            **identity,
            "stages": [{"name": "s", "agent": "a", "model": "m", "stop_reason": 7}],
        },
        {**identity, "gates": [{}]},
        {**identity, "gate_outcomes": [{}]},
        {
            **identity,
            "gate_outcomes": [
                {
                    "key": "suite",
                    "command": "uv run pytest",
                    "tree": "t",
                    "status": "passed",
                    "stage": "record",
                    "at": "2026-01-01T00:00:00Z",
                }
            ],
        },
    ):
        (directory / "state.json").write_text(json.dumps(broken), encoding="utf-8")
        with pytest.raises(ValueError, match="malformed run record|incomplete run record"):
            load(directory)


def test_list_runs_skips_a_record_of_the_wrong_shape(tmp_path: Path) -> None:
    """One damaged run directory must not make every other run unlistable (§9)."""
    runs_root = tmp_path / "runs"
    good = create_run(runs_root, tmp_path, "implement", label="10-OB2.1")
    save(state.run_dir(runs_root, good.run_id), good)

    broken = state.run_dir(runs_root, "20260101T000000Z-broken-implement")
    broken.mkdir(parents=True)
    (broken / "state.json").write_text(
        json.dumps({"schema_version": state.SCHEMA_VERSION, "stages": {"not": "a list"}}),
        encoding="utf-8",
    )

    assert [record.run_id for record in list_runs(runs_root)] == [good.run_id]


def test_list_runs_skips_entry_level_damage(tmp_path: Path) -> None:
    """Entry-level shape damage follows the same skip contract as container damage (Z95)."""
    runs_root = tmp_path / "runs"
    good = create_run(runs_root, tmp_path, "implement", label="10-OB2.1")
    save(state.run_dir(runs_root, good.run_id), good)

    broken = state.run_dir(runs_root, "20260101T000000Z-entry-broken-implement")
    broken.mkdir(parents=True)
    (broken / "state.json").write_text(
        json.dumps(
            {
                "schema_version": state.SCHEMA_VERSION,
                "run_id": broken.name,
                "workflow": "implement",
                "created_at": "2026-01-01T00:00:00Z",
                "repo_root": str(tmp_path),
                "stages": [{}],
            }
        ),
        encoding="utf-8",
    )

    assert [record.run_id for record in list_runs(runs_root)] == [good.run_id]


def test_session_id_shared_vs_fresh() -> None:
    shared = session_id("run1", "implementer", "impliment-task", shared=True)
    fresh = session_id("run1", "code-reviewer", "code-review", shared=False)
    assert shared == "aidw-run1-implementer"
    assert fresh == "aidw-run1-code-reviewer-code-review"


def test_totals_sum_all_stage_usage(tmp_path: Path) -> None:
    run = create_run(tmp_path, tmp_path, "prompt", label="t")
    run.record_stage(
        StageRecord(
            name="task-prompt",
            agent="task-author",
            model="m",
            usage={"input_tokens": 100, "output_tokens": 10, "cost_usd": 0.25},
        )
    )
    run.record_stage(
        StageRecord(
            name="task-review-1",
            agent="task-reviewer",
            model="m",
            usage={"input_tokens": 50, "output_tokens": 5, "cost_usd": 0.75},
        )
    )
    run.record_stage(StageRecord(name="planned", agent="a", model="m", status=PLANNED))

    assert run.totals() == {"input_tokens": 150, "output_tokens": 15, "cost_usd": 1.0}


def test_totals_fall_back_to_stage_cost(tmp_path: Path) -> None:
    run = create_run(tmp_path, tmp_path, "stage", label="t")
    run.record_stage(StageRecord(name="old", agent="a", model="m", cost_usd=0.5))
    assert run.totals() == {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.5}


def test_totals_refuse_a_damaged_usage_scalar(tmp_path: Path) -> None:
    """A scalar `load` accepts must not escape `totals()` as another class (Z96).

    ``1e999`` parses as ``inf``, which ``float()`` takes and the bare ``int()`` refused
    with ``OverflowError`` — and ``nan`` parses and was summed straight into
    ``cost_usd`` — while a non-numeric scalar raised ``TypeError``. None of those
    classes is in any caller's skip set, so every one of them must leave ``totals()``
    as the ``ValueError`` ``list_runs``/``sync`` already skip
    (docs/specs/run-observability.md §9).
    """
    cases = (
        {"input_tokens": 1e999},
        {"input_tokens": float("nan")},
        {"cost_usd": 1e999},
        {"input_tokens": {"not": "a number"}},
        # A valid JSON integer can be too large for float(), which raises OverflowError.
        {"input_tokens": 10**1000},
    )
    for index, usage in enumerate(cases):
        root = tmp_path / f"case-{index}"
        run = create_run(root, root, "stage", label="t")
        run.record_stage(StageRecord(name="s", agent="a", model="m", usage=usage))
        with pytest.raises(ValueError, match="malformed run record"):
            run.totals()

    root = tmp_path / "case-fallback-cost"
    run = create_run(root, root, "stage", label="t")
    run.record_stage(StageRecord(name="s", agent="a", model="m", cost_usd=float("inf")))
    with pytest.raises(ValueError, match="malformed run record"):
        run.totals()


def test_saved_state_has_totals_at_the_top(tmp_path: Path) -> None:
    run = create_run(tmp_path, tmp_path, "stage", label="t")
    run.record_stage(
        StageRecord(
            name="s",
            agent="a",
            model="m",
            usage={"input_tokens": 7, "output_tokens": 3, "cost_usd": 0.01},
        )
    )
    save(tmp_path / run.run_id, run)

    data = json.loads((tmp_path / run.run_id / "state.json").read_text(encoding="utf-8"))
    keys = list(data)
    assert keys.index("totals") == keys.index("schema_version") + 1
    assert data["totals"] == {"input_tokens": 7, "output_tokens": 3, "cost_usd": 0.01}


def test_from_dict_ignores_unknown_fields() -> None:
    data = {"run_id": "x", "workflow": "w", "created_at": "t", "repo_root": "/", "future": 1}
    loaded = RunState.from_dict(data)
    assert loaded.run_id == "x"


def test_stage_throughput_round_trips_without_a_schema_bump(tmp_path: Path) -> None:
    """Output tokens per second is additive: old runs still load at the same version."""
    run = create_run(tmp_path, tmp_path, "stage", label="t")
    run.record_stage(
        StageRecord(
            name="s",
            agent="a",
            model="m",
            generation_seconds=4.0,
            tool_seconds=9.0,
            tool_breakdown={"read": 6.0, "bash": 3.0},
            output_tokens_per_second=25.0,
        )
    )
    save(tmp_path / run.run_id, run)

    loaded = load(tmp_path / run.run_id)
    assert loaded.schema_version == state.SCHEMA_VERSION
    assert loaded.stages[0].generation_seconds == 4.0
    assert loaded.stages[0].tool_seconds == 9.0
    assert loaded.stages[0].tool_breakdown == {"read": 6.0, "bash": 3.0}
    assert loaded.stages[0].output_tokens_per_second == 25.0


def test_old_state_without_throughput_still_loads(tmp_path: Path) -> None:
    """A run written before the fields existed loads with ``None``, not an error."""
    directory = tmp_path / "run"
    directory.mkdir()
    (directory / "state.json").write_text(
        json.dumps(
            {
                "schema_version": state.SCHEMA_VERSION,
                "run_id": "x",
                "workflow": "w",
                "created_at": "t",
                "repo_root": "/",
                "stages": [{"name": "s", "agent": "a", "model": "m"}],
            }
        ),
        encoding="utf-8",
    )
    loaded = load(directory)
    assert loaded.stages[0].generation_seconds is None
    assert loaded.stages[0].tool_seconds is None
    assert loaded.stages[0].tool_breakdown is None
    assert loaded.stages[0].output_tokens_per_second is None
    # H1.1's fields are additive on the same precedent: an older record loads as None.
    assert loaded.stages[0].stop_reason is None
    assert loaded.stages[0].attempts is None
    # H2.1's additive field follows the same old-state contract.
    assert loaded.stages[0].rendered_chars is None


def test_rendered_chars_round_trips_without_a_schema_bump(tmp_path: Path) -> None:
    """H2.1: the review prompt size is additive and survives state persistence."""
    run = create_run(tmp_path, tmp_path, "prompt", label="rendered-chars")
    run.record_stage(
        StageRecord(
            name="task-review-2",
            agent="task-reviewer",
            model="m",
            rendered_chars=12345,
            usage={"input_tokens": 193},
        )
    )
    save(tmp_path / run.run_id, run)

    loaded = load(tmp_path / run.run_id)
    assert loaded.schema_version == state.SCHEMA_VERSION
    assert loaded.stages[0].rendered_chars == 12345
    assert loaded.stages[0].usage == {"input_tokens": 193}


def test_stage_retry_fields_round_trip_without_a_schema_bump(tmp_path: Path) -> None:
    """`stop_reason`/`attempts` (H1.1) are additive at the same ``SCHEMA_VERSION``."""
    run = create_run(tmp_path, tmp_path, "stage", label="t")
    run.record_stage(
        StageRecord(
            name="s",
            agent="a",
            model="m",
            stop_reason="length",
            attempts=2,
        )
    )
    save(tmp_path / run.run_id, run)

    loaded = load(tmp_path / run.run_id)
    assert loaded.schema_version == state.SCHEMA_VERSION
    assert loaded.stages[0].stop_reason == "length"
    assert loaded.stages[0].attempts == 2


# ---------------------------------------------------------------------------
# Run identity: toolkit version, config schema version, config hash (E8.2, §3.11)
# ---------------------------------------------------------------------------
#
# Three additive fields at the existing ``SCHEMA_VERSION`` (the throughput-fields
# precedent, docs/specs/05-run-state.md §9.2): ``None`` by default so a state.json written before them still
# loads, and the *config* schema version is deliberately not named ``schema_version`` —
# that key is the state schema, which ``load`` refuses when it differs.

#: Pinned seed and run count for the seeded round-trip sweep below. This repo has no
#: ``hypothesis`` dependency (AGENTS.md "Tests"), so the property run is a reproducible
#: seeded sample: same seed + same count => same cases on every machine.
IDENTITY_PROPERTY_SEED = 8211
IDENTITY_PROPERTY_RUNS = 32


def test_create_run_records_toolkit_version_and_config_identity(tmp_path: Path) -> None:
    """Requirement 2: ``create_run`` stores all three and ``state.json`` carries them."""
    run = create_run(
        tmp_path,
        tmp_path,
        "prompt",
        label="t",
        toolkit_version="0.1.0",
        config_schema_version=1,
        config_hash="sha256:" + "ab" * 32,
    )

    data = json.loads((tmp_path / run.run_id / "state.json").read_text(encoding="utf-8"))
    assert data["toolkit_version"] == "0.1.0"
    assert data["config_schema_version"] == 1
    assert data["config_hash"] == "sha256:" + "ab" * 32

    loaded = load(tmp_path / run.run_id)
    assert loaded.toolkit_version == "0.1.0"
    assert loaded.config_schema_version == 1
    assert loaded.config_hash == "sha256:" + "ab" * 32
    # Additive: the state schema itself did not move (docs/specs/05-run-state.md §9.2's precedent).
    assert loaded.schema_version == state.SCHEMA_VERSION == 1


def test_create_run_defaults_the_identity_fields_to_none(tmp_path: Path) -> None:
    """Requirement 2/traps: the kwargs stay optional, so the direct-test call sites hold.

    A caller with no resolved config (``aidw exec`` records the version only) must be
    able to say "unknown" rather than invent an identity.
    """
    run = create_run(tmp_path, tmp_path, "stage", label="t")

    assert run.toolkit_version is None
    assert run.config_schema_version is None
    assert run.config_hash is None
    loaded = load(tmp_path / run.run_id)
    assert (
        loaded.toolkit_version,
        loaded.config_schema_version,
        loaded.config_hash,
    ) == (None, None, None)


def test_old_state_without_identity_still_loads(tmp_path: Path) -> None:
    """Requirement 5: a state.json without the three fields loads, with all three ``None``.

    Mirrors :func:`test_old_state_without_throughput_still_loads`: the existing
    ``_filter``/defaults path already handles absent keys, so this is the regression pin,
    not special-casing.
    """
    directory = tmp_path / "run"
    directory.mkdir()
    (directory / "state.json").write_text(
        json.dumps(
            {
                "schema_version": state.SCHEMA_VERSION,
                "run_id": "x",
                "workflow": "w",
                "created_at": "t",
                "repo_root": "/",
                "stages": [{"name": "s", "agent": "a", "model": "m"}],
            }
        ),
        encoding="utf-8",
    )

    loaded = load(directory)

    assert loaded.toolkit_version is None
    assert loaded.config_schema_version is None
    assert loaded.config_hash is None
    assert loaded.schema_version == state.SCHEMA_VERSION


def test_identity_fields_do_not_disturb_the_recorded_totals_block(tmp_path: Path) -> None:
    """Traps: ``totals`` stays immediately after ``schema_version`` in ``to_dict()``.

    ``test_saved_state_has_totals_at_the_top`` pins that for a state without the identity
    fields; this pins it for one that carries them, so the new fields cannot be inserted
    between the two.
    """
    run = create_run(
        tmp_path,
        tmp_path,
        "stage",
        label="t",
        toolkit_version="0.1.0",
        config_schema_version=1,
        config_hash="sha256:" + "cd" * 32,
    )
    save(tmp_path / run.run_id, run)

    keys = list(
        json.loads((tmp_path / run.run_id / "state.json").read_text(encoding="utf-8"))
    )
    assert keys.index("totals") == keys.index("schema_version") + 1
    assert keys.index("toolkit_version") == keys.index("totals") + 1
    assert keys.index("config_schema_version") == keys.index("toolkit_version") + 1
    assert keys.index("config_hash") == keys.index("config_schema_version") + 1


def test_identity_fields_round_trip_property(tmp_path: Path) -> None:
    """Seeded round-trip sweep over the three additive fields (seed/numRuns pinned above).

    Invariants: any combination of ``None`` and a value round-trips through
    ``save``/``load`` unchanged, the state schema stays ``SCHEMA_VERSION``, and dropping
    the three keys from the serialized record yields the same state with all three
    ``None`` (which is exactly what an older ``state.json`` looks like).
    """
    rng = random.Random(IDENTITY_PROPERTY_SEED)
    versions = [None, "0.1.0", "1.4.2", "2.0.0rc1"]
    schemas = [None, 1, 2]

    for index in range(IDENTITY_PROPERTY_RUNS):
        toolkit_version = rng.choice(versions)
        config_schema_version = rng.choice(schemas)
        config_hash = (
            None
            if rng.random() < 0.3
            else "sha256:" + "".join(rng.choice("0123456789abcdef") for _ in range(64))
        )
        run = create_run(
            tmp_path,
            tmp_path,
            "stage",
            label=f"t-{index}",
            toolkit_version=toolkit_version,
            config_schema_version=config_schema_version,
            config_hash=config_hash,
        )
        directory = tmp_path / run.run_id
        save(directory, run)

        loaded = load(directory)

        assert loaded.toolkit_version == toolkit_version
        assert loaded.config_schema_version == config_schema_version
        assert loaded.config_hash == config_hash
        assert loaded.schema_version == state.SCHEMA_VERSION

        # The pre-E8.2 shape of this same run: absent keys, same run, three ``None``s.
        data = json.loads((directory / "state.json").read_text(encoding="utf-8"))
        for key in ("toolkit_version", "config_schema_version", "config_hash"):
            del data[key]
        old = RunState.from_dict(data)
        assert old.run_id == run.run_id
        assert (
            old.toolkit_version,
            old.config_schema_version,
            old.config_hash,
        ) == (None, None, None)
