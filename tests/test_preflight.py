"""The shared workflow preflight ladder (docs/specs/04-workflows.md §8, docs/specs/06-configuration.md §12.1; 06-M1.4, §17 Z23(b)).

The executable specification of :mod:`aidw.workflows.preflight`: its four refusal rungs
and their code order, the refusal contract the caller owns (exit 2 + already-formatted
stderr, never a print from the helper), re-entrancy for the two workflows that split the
ladder (``prompt``'s stale-base ordering, ``implement``'s E4.4 groups check), and purity —
the same arguments and stub layout produce an identical result twice with nothing written
beside them.

The stub layout is built here rather than reusing the toolkit checkout: a stubbed toolkit
(``agent-configs/`` + ``prompts/``) and a stubbed target repo (``aidw/config.yaml`` plus an
optional overriding ``aidw/agent-configs/``) are exactly the two arguments the helper is
allowed to read, so a test can prove it reads nothing else. ``hypothesis`` is not a
dependency (AGENTS.md "Tests"), so the property sweep at the end is a seeded, pinned
sample with no shrinking.
"""

from __future__ import annotations

import random
from pathlib import Path

import pytest
import yaml

from aidw import stage_registry
from aidw.workflows.preflight import (
    RUNG_AGENTS,
    RUNG_CONFIG,
    RUNG_DECLARED,
    RUNG_STAGE_LIST,
    PreflightResult,
    run_preflight,
)

#: Every stub agent the toolkit defines and the model it carries. The default models are
#: all distinct, so the default layout is warning-free; a test that needs a warning builds
#: its own coinciding pair.
_DEFAULT_AGENTS = {
    "implementer": "vendor/implementer",
    "tester": "vendor/tester",
    "reviewer": "vendor/reviewer",
}

#: The prompt files a declared ``implement`` stage list needs, from the registry (the same
#: names ``plan_stages`` resolves), so the declared-stage rung is about settings and not
#: about a missing stub asset.
_IMPLEMENT_PROMPTS = tuple(
    item.prompt_file for item in stage_registry.get_workflow("implement").stages
)


def _write_agent(directory: Path, agent_id: str, model: str) -> None:
    """A minimal valid agent config: no path fields, so no toolkit assets are needed."""
    directory.mkdir(parents=True, exist_ok=True)
    config = {
        "id": agent_id,
        "description": f"{agent_id} fixture",
        "provider": "openrouter",
        "model": model,
        "thinking": "low",
        "tools": ["read"],
    }
    (directory / f"{agent_id}.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")


def _layout(
    tmp_path: Path,
    config: str = "schema_version: 1\n",
    *,
    agents: dict[str, str] | None = None,
    override: dict[str, str] | None = None,
) -> tuple[Path, Path]:
    """A stubbed ``(toolkit_root, repo_root)`` pair with the given config file."""
    toolkit = tmp_path / "toolkit"
    for agent_id, model in (agents or _DEFAULT_AGENTS).items():
        _write_agent(toolkit / "agent-configs", agent_id, model)
    (toolkit / "prompts").mkdir(parents=True)
    for name in _IMPLEMENT_PROMPTS:
        (toolkit / "prompts" / name).write_text(f"# {name}\n", encoding="utf-8")

    repo = tmp_path / "target"
    (repo / "aidw").mkdir(parents=True)
    (repo / "aidw" / "config.yaml").write_text(config, encoding="utf-8")
    for agent_id, model in (override or {}).items():
        _write_agent(repo / "aidw" / "agent-configs", agent_id, model)
    return toolkit, repo


def _call(
    toolkit: Path,
    repo: Path,
    *,
    strict: bool = False,
    stop_after: str | None = None,
    resume: PreflightResult | None = None,
    warnings_hook=None,
) -> PreflightResult:
    return run_preflight(
        "implement",
        toolkit_root=toolkit,
        repo_root=repo,
        toolkit_version="0.0.0-test",
        strict=strict,
        stop_after=stop_after,
        resume=resume,
        warnings_hook=warnings_hook,
    )


def _declared_stages(*, first_agent: str | None = None) -> str:
    """The full core ``implement`` list in registry order, optionally with a bad agent."""
    lines = ["schema_version: 1", "workflows:", "  implement:", "    stages:"]
    for index, item in enumerate(stage_registry.get_workflow("implement").stages):
        lines.append(f"      - id: {item.id}")
        if index == 0 and first_agent is not None:
            lines.append(f"        agent: {first_agent}")
    return "\n".join(lines) + "\n"


def _tree(root: Path) -> list[str]:
    """Every path under ``root``, so "wrote nothing" is a checkable snapshot."""
    return sorted(str(path.relative_to(root)) for path in root.rglob("*"))


# --------------------------------------------------------------------------- #
# One hand-calculated example per behaviour path (docs/specs/04-workflows.md §8, docs/specs/06-configuration.md §12.1)
# --------------------------------------------------------------------------- #


def test_a_clean_ladder_returns_the_resolved_config_without_refusing(tmp_path: Path) -> None:
    toolkit, repo = _layout(tmp_path)

    result = _call(toolkit, repo)

    assert result.refusal is None
    assert result.refused() is False
    assert result.ran_through == RUNG_DECLARED
    assert result.resolved_config is not None
    assert result.resolved_config["schema_version"].value == 1
    # An undeclared stage list resolves to no entry, which plans the registry defaults.
    assert result.stages_entry is None
    assert set(result.agents) == set(_DEFAULT_AGENTS)


def test_a_config_error_refuses_at_the_first_rung(tmp_path: Path) -> None:
    """A validation ERROR is exit 2 with ``format_issues`` text, before anything loads."""
    toolkit, repo = _layout(tmp_path, "schema_version: 1\nunexpected_key: true\n")

    result = _call(toolkit, repo)

    assert result.refusal is not None
    assert result.refusal[0] == 2
    assert "unknown key" in result.refusal[1]
    assert result.ran_through == RUNG_CONFIG
    assert result.agents == {}


def test_an_incompatible_toolkit_pin_refuses_at_the_first_rung(tmp_path: Path) -> None:
    toolkit, repo = _layout(
        tmp_path, 'schema_version: 1\nrequires_toolkit: ">=99.0.0"\n'
    )

    result = _call(toolkit, repo)

    assert result.refusal is not None
    assert result.refusal[0] == 2
    assert "requires_toolkit" in result.refusal[1]
    assert result.ran_through == RUNG_CONFIG


def test_a_declared_stage_list_violation_refuses_at_the_second_rung(tmp_path: Path) -> None:
    toolkit, repo = _layout(
        tmp_path, "schema_version: 1\nworkflows:\n  implement:\n    stages: []\n"
    )

    result = _call(toolkit, repo)

    assert result.refusal is not None
    assert result.refusal[0] == 2
    assert "workflows.implement.stages" in result.refusal[1]
    assert "core stage" in result.refusal[1]
    assert result.ran_through == RUNG_STAGE_LIST
    assert result.agents == {}


def test_an_agent_load_error_refuses_at_the_third_rung(tmp_path: Path) -> None:
    """E4.6: a named-but-missing override directory is an ``load_all`` ERROR, exit 2."""
    toolkit, repo = _layout(
        tmp_path,
        "schema_version: 1\npaths:\n  agent_configs_dir: aidw/missing-agent-configs\n",
    )

    result = _call(toolkit, repo)

    assert result.refusal is not None
    assert result.refusal[0] == 2
    assert "agent-configs directory not found" in result.refusal[1]
    assert str(repo / "aidw" / "missing-agent-configs") in result.refusal[1]
    assert result.ran_through == RUNG_AGENTS


def test_a_declared_stage_setting_refuses_at_the_last_rung(tmp_path: Path) -> None:
    """E4.5b runs after ``load_all`` because it checks the declared agent against them."""
    toolkit, repo = _layout(tmp_path, _declared_stages(first_agent="nobody"))

    result = _call(toolkit, repo)

    assert result.refusal is not None
    assert result.refusal[0] == 2
    assert "unknown agent `nobody`" in result.refusal[1]
    assert result.ran_through == RUNG_DECLARED
    assert "nobody" not in result.agents


def test_strict_only_turns_warnings_into_a_refusal(tmp_path: Path) -> None:
    """The three-way ``errors or (strict and warnings)`` rule, hand-calculated."""
    agents = {"implementer": "vendor/same", "tester": "vendor/same"}
    toolkit, repo = _layout(tmp_path, agents=agents)

    lenient = _call(toolkit, repo)
    strict = _call(toolkit, repo, strict=True)

    assert lenient.refusal is None
    assert strict.refusal is not None
    assert strict.refusal[0] == 2
    assert "reviewer != author" in strict.refusal[1]
    assert strict.ran_through == RUNG_AGENTS


def test_the_warnings_hook_runs_between_load_all_and_the_strict_check(
    tmp_path: Path,
) -> None:
    """``--force-model``'s filter reaches the ladder through the hook, not the helper."""
    agents = {"task-author": "vendor/same", "task-reviewer": "vendor/same"}
    toolkit, repo = _layout(tmp_path, agents=agents)
    seen: dict[str, object] = {}

    def _hook(warnings, loaded):
        seen["agents"] = set(loaded)
        return [w for w in warnings if "reviewer != author" not in w.message]

    unfiltered = _call(toolkit, repo, strict=True)
    filtered = _call(toolkit, repo, strict=True, warnings_hook=_hook)

    assert seen["agents"] == set(agents)
    assert unfiltered.refusal is not None
    assert "reviewer != author" in unfiltered.refusal[1]
    # The hook ran before the strict check, so the identical layout now passes it.
    assert filtered.refusal is None


def test_the_warnings_hook_sees_the_loaded_agents_and_can_keep_a_warning(
    tmp_path: Path,
) -> None:
    """A hook that returns the list unchanged cannot hide a ``--strict`` refusal."""
    agents = {"implementer": "vendor/same", "tester": "vendor/same"}
    toolkit, repo = _layout(tmp_path, agents=agents)

    result = _call(toolkit, repo, strict=True, warnings_hook=lambda warnings, loaded: warnings)

    assert result.refusal is not None
    assert "reviewer != author" in result.refusal[1]
    assert result.ran_through == RUNG_AGENTS


# --------------------------------------------------------------------------- #
# Refusal order: the earliest failing rung wins, never a later one (docs/specs/04-workflows.md §8)
# --------------------------------------------------------------------------- #


def test_a_config_error_beats_a_bad_stage_list_and_a_missing_agent_dir(
    tmp_path: Path,
) -> None:
    toolkit, repo = _layout(
        tmp_path,
        "schema_version: 1\n"
        "unexpected_key: true\n"
        "paths:\n"
        "  agent_configs_dir: aidw/missing\n"
        "workflows:\n"
        "  implement:\n"
        "    stages: []\n",
    )

    result = _call(toolkit, repo)

    assert result.refusal is not None
    assert "unknown key" in result.refusal[1]
    assert result.ran_through == RUNG_CONFIG


def test_a_bad_stage_list_beats_a_missing_agent_dir(tmp_path: Path) -> None:
    toolkit, repo = _layout(
        tmp_path,
        "schema_version: 1\n"
        "paths:\n"
        "  agent_configs_dir: aidw/missing\n"
        "workflows:\n"
        "  implement:\n"
        "    stages: []\n",
    )

    result = _call(toolkit, repo)

    assert result.refusal is not None
    assert "core stage" in result.refusal[1]
    assert result.ran_through == RUNG_STAGE_LIST


def test_an_agent_load_error_beats_a_declared_stage_setting(tmp_path: Path) -> None:
    """``declared_stage_issues`` runs after ``load_all``, so load_all's refusal is first."""
    toolkit, repo = _layout(
        tmp_path,
        _declared_stages(first_agent="nobody").replace(
            "schema_version: 1\n",
            "schema_version: 1\npaths:\n  agent_configs_dir: aidw/missing\n",
        ),
    )

    result = _call(toolkit, repo)

    assert result.refusal is not None
    assert "agent-configs directory not found" in result.refusal[1]
    assert result.ran_through == RUNG_AGENTS


# --------------------------------------------------------------------------- #
# E4.6: the override dir is part of the ladder, not an optional argument
# --------------------------------------------------------------------------- #


def test_a_declared_agent_configs_dir_shadows_the_toolkit_agents_by_id(
    tmp_path: Path,
) -> None:
    """Drop ``override_dir`` from the ``load_all`` rung and this test goes red."""
    toolkit, repo = _layout(
        tmp_path,
        "schema_version: 1\npaths:\n  agent_configs_dir: aidw/agent-configs\n",
        override={"implementer": "vendor/override"},
    )

    result = _call(toolkit, repo)

    assert result.refusal is None
    assert result.agents["implementer"].model == "vendor/override"
    assert result.agents["implementer"].source_path.parent == repo / "aidw" / "agent-configs"
    # Un-overridden toolkit ids still load, so shadowing is by id, never wholesale.
    assert result.agents["tester"].model == "vendor/tester"
    assert result.agents["tester"].source_path.parent == toolkit / "agent-configs"


def test_an_unset_agent_configs_dir_loads_the_toolkit_defaults(tmp_path: Path) -> None:
    toolkit, repo = _layout(tmp_path, override={"implementer": "vendor/unused"})

    result = _call(toolkit, repo)

    assert result.refusal is None
    assert result.agents["implementer"].model == "vendor/implementer"


# --------------------------------------------------------------------------- #
# Re-entrancy: prompt's two sites and implement's interleaved groups check
# --------------------------------------------------------------------------- #


def test_the_prefix_then_resume_equals_one_full_call(tmp_path: Path) -> None:
    toolkit, repo = _layout(tmp_path, _declared_stages())

    full = _call(toolkit, repo)
    prefix = _call(toolkit, repo, stop_after=RUNG_CONFIG)
    suffix = _call(toolkit, repo, resume=prefix)

    assert prefix.refusal is None
    assert prefix.ran_through == RUNG_CONFIG
    # The config rung already derives the stage-list entry; the agents rung has not run.
    assert prefix.stages_entry == full.stages_entry
    assert prefix.agents == {}
    assert suffix == full


def test_a_resumed_ladder_reuses_the_prefix_resolution(tmp_path: Path) -> None:
    """No second resolution: breaking the config between the calls cannot matter."""
    toolkit, repo = _layout(tmp_path, _declared_stages())

    prefix = _call(toolkit, repo, stop_after=RUNG_STAGE_LIST)
    assert prefix.refusal is None
    assert prefix.stages_entry is not None
    (repo / "aidw" / "config.yaml").write_text(
        "schema_version: 1\nunexpected_key: true\n", encoding="utf-8"
    )

    suffix = _call(toolkit, repo, resume=prefix)

    assert suffix.refusal is None
    assert suffix.resolved_config == prefix.resolved_config
    assert suffix.stages_entry == prefix.stages_entry
    assert suffix.agents["implementer"].model == "vendor/implementer"


def test_the_split_prefix_can_refuse_and_the_caller_never_resumes_it(
    tmp_path: Path,
) -> None:
    """Implement's config refusal is the prefix's; the groups check never runs."""
    toolkit, repo = _layout(tmp_path, "schema_version: 1\nunexpected_key: true\n")

    prefix = _call(toolkit, repo, stop_after=RUNG_CONFIG)

    assert prefix.refusal is not None
    with pytest.raises(ValueError, match="cannot resume a refused preflight"):
        _call(toolkit, repo, resume=prefix)


def test_an_unknown_rung_fails_closed(tmp_path: Path) -> None:
    toolkit, repo = _layout(tmp_path)

    with pytest.raises(ValueError, match="unknown preflight rung"):
        _call(toolkit, repo, stop_after="agents-ish")


# --------------------------------------------------------------------------- #
# Purity: identical result twice, and nothing written beside the arguments
# --------------------------------------------------------------------------- #


def test_the_helper_is_pure_and_writes_no_run_state(tmp_path: Path) -> None:
    toolkit, repo = _layout(
        tmp_path,
        "schema_version: 1\npaths:\n  agent_configs_dir: aidw/agent-configs\n",
        override={"implementer": "vendor/override"},
    )
    toolkit_before = _tree(toolkit)
    repo_before = _tree(repo)

    first = _call(toolkit, repo)
    second = _call(toolkit, repo)

    assert first == second
    assert first.refusal is None
    # The shadow-by-id override is visible on the returned agents, not lost in a reload.
    assert first.agents["implementer"].model == "vendor/override"
    assert _tree(toolkit) == toolkit_before
    assert _tree(repo) == repo_before
    assert not (toolkit / "runs").exists()


# --------------------------------------------------------------------------- #
# Property / metamorphic sweep (pytest only: no hypothesis; pinned seed + count)
# --------------------------------------------------------------------------- #

#: Pinned property-test parameters (AGENTS.md "Tests": pytest only, no ``hypothesis``).
_PROPERTY_SEED = 20261201
_PROPERTY_RUNS = 16

#: The refusal each injected failure owns, by its rung. The sample draws from these, and
#: the expected verdict is always the earliest failing rung — the ladder's whole contract.
_FAILURES: tuple[tuple[str, str], ...] = (
    ("config-error", RUNG_CONFIG),
    ("incompatible", RUNG_CONFIG),
    ("stage-list", RUNG_STAGE_LIST),
    ("agent-dir", RUNG_AGENTS),
    ("declared-agent", RUNG_DECLARED),
)


def _failure_config(failure: str | None) -> str:
    declared = _declared_stages()
    if failure in ("config-error", "incompatible", "stage-list", "agent-dir"):
        declared = "schema_version: 1\n"
    if failure == "declared-agent":
        declared = _declared_stages(first_agent="nobody")
    if failure == "agent-dir":
        return declared.replace(
            "schema_version: 1\n",
            "schema_version: 1\npaths:\n  agent_configs_dir: aidw/missing\n",
        )
    if failure == "stage-list":
        return "schema_version: 1\nworkflows:\n  implement:\n    stages: []\n"
    if failure == "config-error":
        return "schema_version: 1\nunexpected_key: true\n"
    if failure == "incompatible":
        return 'schema_version: 1\nrequires_toolkit: ">=99.0.0"\n'
    return declared


def _expected_rung(failure: str | None) -> str:
    if failure is None:
        return RUNG_DECLARED
    return dict(_FAILURES)[failure]


def test_property_the_earliest_failing_rung_wins_and_split_calls_agree(
    tmp_path: Path,
) -> None:
    """Seeded sample: the refusal is always the earliest failure, and splitting the ladder
    (``stop_after`` then ``resume``) is metamorphic — the same layout yields the same
    result, whichever rung boundary the caller chooses.
    """
    rng = random.Random(_PROPERTY_SEED)
    splits = (RUNG_CONFIG, RUNG_STAGE_LIST, RUNG_AGENTS)
    cases = 0
    for index in range(_PROPERTY_RUNS):
        failure = rng.choice((None, *[name for name, _rung in _FAILURES]))
        split = rng.choice(splits)
        case_root = tmp_path / f"case-{index}"
        case_root.mkdir()
        toolkit, repo = _layout(case_root, _failure_config(failure))

        full = _call(toolkit, repo)
        expected = _expected_rung(failure)
        assert full.ran_through == expected, (failure, full.refusal)
        if failure is None:
            assert full.refusal is None
        else:
            assert full.refusal is not None and full.refusal[0] == 2
        # Purity: a second identical call is byte-identical.
        assert _call(toolkit, repo) == full

        first = _call(toolkit, repo, stop_after=split)
        split_result = first if first.refusal is not None else _call(
            toolkit, repo, resume=first
        )
        assert split_result == full, (failure, split)
        cases += 1
    assert cases == _PROPERTY_RUNS
