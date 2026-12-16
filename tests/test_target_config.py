"""Contract tests for the target-repo config loader (EXTRACTION.md §3.4, task E3.1).

These tests are the executable specification of :mod:`aidw.target_config`:

- a full §3.4-shaped config loads with zero issues and every field populated;
- a ``schema_version: 1``-only config and a *missing* config file both load cleanly
  (E3.1 proves they load); E3.4 below proves resolution produces the Mythical Forge
  layout from them;
- unknown keys at every object level, wrong types, out-of-set ``enabled`` values and
  missing required keys each fail with the offending field path;
- YAML → dataclass → dict → YAML is lossless (the declared config is reproduced, no
  defaults injected) and pure (no file writes, no input mutation, no shared containers);
- ``docs/specs/aidw-config.schema.json`` agrees field-for-field with the dataclasses.

E3.2 adds the second half of the module — layered resolution with provenance:
:func:`aidw.target_config.resolve_config` merges the toolkit defaults under a declared
config and under per-invocation overrides, and the tests below pin the precedence
(override > config > default > *unset*), the flat dotted-path addressing, the
declared-ness-not-value-equality rule, and the resolver's purity (no input mutation, no
I/O, no shared containers), plus a seeded property run over generated configs.

E3.4 seeds the defaults: the eight §3.4 ``repo:``/``paths:`` values (D17/R7) are pinned
one by one, a ``schema_version: 1``-only config resolves all eight with
``source == "default"``, a declared ``repo.base_branch`` beats its sibling's default, and
the seeded defaults are never mutated by resolution.

E3.3 adds the compatibility pass, :func:`aidw.target_config.check_compatibility`: the two
independent refusals (§3.11's "newer than understood" ``schema_version`` and an
unsatisfied ``requires_toolkit`` pin), their boundaries (``None`` and older numbers are
*not* refusals), the no-traceback failure paths (an unparseable specifier, an unparseable
toolkit version), the loader's ``path.name`` issue-source convention, purity, and a seeded
property run over both rules together.

07-C7.2 adds the dogfood half: this checkout's own config is loaded through the root
``aidw.config.yaml`` pointer, so the pointer's provenance, the pointer-default
``paths.agent_configs_dir`` leaf (``docs/aidw/agent-configs``, ``source: default``), the
three ``chains:`` the reference config ships, and the absence of a leftover
``aidw/conventions.md`` decoy are contract evidence rather than a fixture's behaviour.

The *loader* deliberately does not merge defaults (E3.4 seeds the values), validate path
existence (E3.7), or own the stage-id vocabulary (E4.1/E4.5); no test here asks it to.
``aidw config show``'s rendering of these values is ``tests/test_cli.py``'s, and the
``max_revisions`` consumer is ``tests/test_prompt_workflow.py``'s.
"""

from __future__ import annotations

import ast
import copy
import dataclasses
import fnmatch
import hashlib
import importlib.util
import inspect
import json
import pathlib
import random
from pathlib import Path
from typing import Any

import pytest
import yaml
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion, Version

from aidw.chain_registry import (
    ARTIFACT_PATH_PATTERN,
    CHAIN_KEYS,
    GATE_NAMES,
    INPUT_TYPES,
    ON_UNMET,
    REQUIRES_KEYS,
    SCRIPT_CWDS,
    SCRIPT_ENV_RESERVED,
    SCRIPT_KEYS,
    STEP_KEYS,
)
from aidw.config import ERROR, Issue, load_all
from aidw.paths import (
    PROVENANCE_ABSENT,
    PROVENANCE_DEFAULT,
    PROVENANCE_POINTER,
    TargetRepo,
    toolkit_root,
)
from aidw.target_config import (
    CONFIG_FILENAME,
    DEFAULT_MAX_REVISIONS,
    SOURCE_CONFIG,
    SOURCE_DEFAULT,
    SOURCE_OVERRIDE,
    SOURCES,
    ConfigDefaults,
    ConfigOverrides,
    ConfigPath,
    LABEL_KEYS,
    GitHubConfig,
    LabelConfig,
    MarkersConfig,
    PathsConfig,
    READ_PATHS,
    RepoConfig,
    ResolvedConfig,
    ResolvedValue,
    SUPPORTED_SCHEMA_VERSION,
    StageConfig,
    TargetConfig,
    TOOLKIT_DEFAULTS,
    WRITE_TARGETS,
    WorkflowConfig,
    agent_configs_override,
    check_compatibility,
    config_identity,
    ensure_write_targets,
    format_issues,
    load_and_resolve,
    load_target_config,
    resolve_config,
    resolve_config_path,
    resolve_workflow_config,
    validate_paths,
)

#: The §3.4 example, with every field E3.1 owns populated. Deliberately declares an
#: explicit ``enabled: true`` as well as an ``enabled: false`` so the round-trip proves
#: both survive (the former equals the default and would be lost without presence
#: tracking).
FULL_CONFIG: dict[str, Any] = {
    "schema_version": 1,
    "requires_toolkit": ">=1.0.0",
    "max_revisions": 3,
    # C1.2's declared heading: the full ``## ``-prefixed line, verbatim, so the round-trip
    # proves the value format the gate reader matches with ``startswith``.
    "gates_heading": "## Verification gates",
    "repo": {
        "base_branch": "main",
        "branch_pattern": "{phase}-{task}",
    },
    "paths": {
        "roadmap_dir": "docs/tasks",
        "roadmap_glob": "[0-9]* - *.md",
        "implementation_results_dir": "docs/implementation-results",
        "build_results_template": "docs/implementation-results/TEMPLATE.md",
        "architecture_dir": "docs/architecture",
        "agent_configs_dir": "aidw/agent-configs",
        "specs_dir": "docs/specs",
    },
    "workflows": {
        "prompt": {
            "stages": [{"id": "author"}, {"id": "review"}],
        },
        "implement": {
            "stages": [
                {"id": "implement"},
                {"id": "test"},
                {"id": "record"},
                {"id": "pr"},
                {
                    "id": "traceability",
                    "enabled": True,
                    "prompt": "aidw/prompts/update-traceability.md",
                    "agent": "implementer",
                    "model": "meta/muse-spark-1.3",
                    "thinking": "high",
                    "timeout_seconds": 1800,
                    # S1.1: sorted, as the loader normalises it, so the round-trip is exact;
                    # `architecture` below declares the explicit empty list that must keep.
                    "when_paths": ["docs/rules-coverage", "docs/traceability"],
                },
                {"id": "architecture", "enabled": False, "when_paths": []},
            ],
            "parallel_groups": [["test", "architecture"]],
        },
    },
    "github": {
        "markers": {
            "parent": "<!-- mythical-forge-review-followups: pr={pr_url} -->",
            "child": "<!-- mythical-forge-review-follow-up: pr={pr_url} finding={finding_id} -->",
            "summary": "<!-- mythical-forge-review-followups-summary: pr={pr_url} -->",
        },
        "labels": {
            "must-fix": {
                "color": "B60205",
                "description": "Blocking review finding",
            },
        },
    },
}

GITHUB_CONFIG_KEYS = {"markers", "labels"}
REPO_CONFIG_KEYS = {"base_branch", "branch_pattern"}
PATHS_CONFIG_KEYS = {
    "roadmap_dir",
    "roadmap_glob",
    "implementation_results_dir",
    "build_results_template",
    "architecture_dir",
    "agent_configs_dir",
    "specs_dir",
}
MARKERS_CONFIG_KEYS = {"parent", "child", "summary"}
STAGE_CONFIG_KEYS = {
    "id",
    "enabled",
    "prompt",
    "agent",
    "model",
    "thinking",
    "timeout_seconds",
    "when_paths",
}
LABEL_CONFIG_KEYS = {"color", "description"}
TOP_LEVEL_CONFIG_KEYS = {
    "schema_version",
    "requires_toolkit",
    "max_revisions",
    # 07-C8.3 (docs/specs/08-decisions.md §17 Z80): the opt-in preflight rung, a resolved boolean
    # (toolkit default `false`) rather than a declared-only lever.
    "require_preflight",
    "gates_heading",
    "repo",
    "paths",
    "workflows",
    "github",
    # C2.2 (docs/specs/08-decisions.md §17 Z36): a recognised top-level key, carried verbatim.
    "chains",
    # 07-C3.4 (docs/specs/08-decisions.md §17 Z47): the declared-only protected-gate lever, a real
    # `TargetConfig` field so the schema-agreement case below stays truthful.
    "allow_unattended_gates",
}

#: Fields ``TargetConfig`` carries for provenance/validation, not as config keys.
NON_SCHEMA_TARGET_FIELDS = {"source_path", "issues"}

SCHEMA_PATH = toolkit_root() / "docs" / "specs" / "aidw-config.schema.json"


def _write_config(tmp_path: Path, config: dict[str, Any]) -> Path:
    path = tmp_path / "aidw" / "config.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return path


def _write_text(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "aidw" / "config.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _load(tmp_path: Path, config: dict[str, Any]) -> TargetConfig:
    return load_target_config(_write_config(tmp_path, config))


def _errors(config: TargetConfig) -> list[str]:
    return [issue.message for issue in config.issues if issue.level == ERROR]


def _dataclass_fields(cls: type) -> set[str]:
    return {f.name for f in dataclasses.fields(cls) if not f.name.startswith("_")}


# ---------------------------------------------------------------------------
# Happy paths
# ---------------------------------------------------------------------------


def test_full_section_3_4_config_loads_with_every_field_populated(tmp_path: Path) -> None:
    path = _write_config(tmp_path, FULL_CONFIG)

    config = load_target_config(path)

    assert config.issues == []
    assert config.schema_version == 1
    assert config.requires_toolkit == ">=1.0.0"
    assert config.max_revisions == 3
    assert config.gates_heading == "## Verification gates"
    assert config.source_path == path

    assert config.repo == RepoConfig(
        base_branch="main", branch_pattern="{phase}-{task}"
    )
    assert config.paths == PathsConfig(
        roadmap_dir="docs/tasks",
        roadmap_glob="[0-9]* - *.md",
        implementation_results_dir="docs/implementation-results",
        build_results_template="docs/implementation-results/TEMPLATE.md",
        architecture_dir="docs/architecture",
        agent_configs_dir="aidw/agent-configs",
        specs_dir="docs/specs",
    )

    assert set(config.workflows) == {"prompt", "implement"}
    assert [stage.id for stage in config.workflows["prompt"].stages] == [
        "author",
        "review",
    ]

    implement = config.workflows["implement"]
    assert [stage.id for stage in implement.stages] == [
        "implement",
        "test",
        "record",
        "pr",
        "traceability",
        "architecture",
    ]
    traceability = implement.stages[4]
    assert traceability.enabled is True
    assert traceability.prompt == "aidw/prompts/update-traceability.md"
    assert traceability.agent == "implementer"
    # E4.6's per-stage metadata overrides round-trip with the rest of the entry.
    assert traceability.model == "meta/muse-spark-1.3"
    assert traceability.thinking == "high"
    assert traceability.timeout_seconds == 1800
    assert implement.stages[5].enabled is False
    assert implement.parallel_groups == [["test", "architecture"]]

    assert config.github is not None
    assert config.github.markers == MarkersConfig(
        parent="<!-- mythical-forge-review-followups: pr={pr_url} -->",
        child="<!-- mythical-forge-review-follow-up: pr={pr_url} finding={finding_id} -->",
        summary="<!-- mythical-forge-review-followups-summary: pr={pr_url} -->",
    )
    assert config.github.labels["must-fix"] == LabelConfig(
        color="B60205", description="Blocking review finding"
    )


def test_schema_version_only_config_loads_without_error(tmp_path: Path) -> None:
    """E3.1 only proves this *loads*; the Mythical Forge layout is E3.4's test."""
    config = _load(tmp_path, {"schema_version": 1})

    assert config.issues == []
    assert config.schema_version == 1
    assert config.repo is None
    assert config.paths is None
    assert config.github is None
    assert config.workflows == {}
    # C1.2: the key defaults to unset, and an absent value injects no ``null``/``""``.
    assert config.gates_heading is None
    assert config.to_dict() == {"schema_version": 1}


def test_missing_config_file_is_valid_defaults_with_no_issues(tmp_path: Path) -> None:
    """§3.4: a target repo with no ``aidw/`` folder gets the toolkit defaults."""
    path = tmp_path / "target" / "aidw" / "config.yaml"
    assert not path.parent.exists()

    config = load_target_config(path)

    assert config.issues == []
    assert config == TargetConfig()
    assert config.to_dict() == {}
    assert config.source_path is None


def test_stage_enabled_defaults_true_and_explicit_values_are_kept(tmp_path: Path) -> None:
    config = _load(
        tmp_path,
        {
            "schema_version": 1,
            "workflows": {
                "implement": {
                    "stages": [
                        {"id": "implement"},
                        {"id": "architecture", "enabled": False},
                    ]
                }
            },
        },
    )

    assert config.issues == []
    assert config.workflows["implement"].stages[0].enabled is True
    assert config.workflows["implement"].stages[1].enabled is False
    dumped = config.to_dict()["workflows"]["implement"]["stages"]
    # The default is not injected; the explicit false is preserved.
    assert "enabled" not in dumped[0]
    assert dumped[1]["enabled"] is False


def test_github_labels_are_an_open_map_of_colour_description_entries(
    tmp_path: Path,
) -> None:
    labels = {
        "review-follow-up": {
            "color": "5319E7",
            "description": "Review-generated task or parent issue",
        },
        "approve-fix": {
            "color": "B8D64A",
            "description": "Human-approved review follow-up fix",
        },
    }

    config = _load(
        tmp_path, {"schema_version": 1, "github": {"labels": labels}}
    )

    assert config.issues == []
    assert config.github is not None
    assert set(config.github.labels) == set(labels)
    assert config.github.labels["approve-fix"] == LabelConfig(
        color="B8D64A", description="Human-approved review follow-up fix"
    )


# ---------------------------------------------------------------------------
# Fail-closed: non-mapping input
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "",  # empty file: yaml.safe_load returns None
        "- a\n- b\n",  # top-level list
        "just a scalar\n",  # top-level scalar
        "null\n",  # explicit null
    ],
    ids=["empty-file", "list", "scalar", "null"],
)
def test_non_mapping_yaml_is_an_error_not_an_attribute_error(
    tmp_path: Path, text: str
) -> None:
    config = load_target_config(_write_text(tmp_path, text))

    assert [issue.level for issue in config.issues] == [ERROR]
    assert "must be a YAML mapping" in config.issues[0].message


def test_unparseable_yaml_is_an_error_not_an_exception(tmp_path: Path) -> None:
    config = load_target_config(_write_text(tmp_path, "schema_version: [unclosed\n"))

    assert [issue.level for issue in config.issues] == [ERROR]
    assert "cannot read/parse config" in config.issues[0].message


def test_non_utf8_bytes_are_an_error_not_an_exception(tmp_path: Path) -> None:
    """Review follow-up #77: non-UTF-8 bytes are a decode error, not an uncaught
    UnicodeDecodeError — UnicodeDecodeError is a ValueError, so the OSError handler
    alone does not cover it.
    """
    path = tmp_path / "aidw" / "config.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"schema_version: 1\nname: caf\xe9\n")

    config = load_target_config(path)

    assert [issue.level for issue in config.issues] == [ERROR]
    assert "cannot read/parse config" in config.issues[0].message


# ---------------------------------------------------------------------------
# Fail-closed: unknown keys at every object level
# ---------------------------------------------------------------------------


UNKNOWN_KEY_CASES = [
    pytest.param({"schema_version": 1, "reop": {}}, "reop", id="top-level"),
    pytest.param(
        {"schema_version": 1, "repo": {"basebranch": "main"}},
        "repo.basebranch",
        id="repo",
    ),
    pytest.param(
        {"schema_version": 1, "paths": {"roadmap_dirs": "docs/tasks"}},
        "paths.roadmap_dirs",
        id="paths",
    ),
    pytest.param(
        {"schema_version": 1, "workflows": {"implement": {"paralel_groups": []}}},
        "workflows.implement.paralel_groups",
        id="workflow",
    ),
    pytest.param(
        {
            "schema_version": 1,
            "workflows": {
                "implement": {"stages": [{"id": "implement", "enabld": False}]}
            },
        },
        "workflows.implement.stages[0].enabld",
        id="stage",
    ),
    pytest.param(
        {"schema_version": 1, "github": {"marker": {}}},
        "github.marker",
        id="github",
    ),
    pytest.param(
        {"schema_version": 1, "github": {"markers": {"body": "x"}}},
        "github.markers.body",
        id="markers",
    ),
    pytest.param(
        {
            "schema_version": 1,
            "github": {
                "labels": {"must-fix": {"colr": "B60205", "description": "d"}}
            },
        },
        "github.labels.must-fix.colr",
        id="label-entry",
    ),
]


@pytest.mark.parametrize(("config_data", "path"), UNKNOWN_KEY_CASES)
def test_unknown_key_is_an_error_naming_the_offending_path(
    tmp_path: Path, config_data: dict[str, Any], path: str
) -> None:
    config = _load(tmp_path, config_data)

    assert any(
        f"unknown key `{path}`" in message for message in _errors(config)
    ), format_issues(config.issues)


STAGE_OVERRIDE_VECTORS = [
    pytest.param("model", "openrouter/deepseek/deepseek-flash-latest", id="model"),
    pytest.param("thinking", "xhigh", id="thinking"),
    pytest.param("timeout_seconds", 1800, id="timeout-seconds"),
]


@pytest.mark.parametrize(("key", "value"), STAGE_OVERRIDE_VECTORS)
def test_stage_override_fields_are_accepted_and_round_trip(
    tmp_path: Path, key: str, value: object
) -> None:
    """E4.6's stage metadata fields are part of the schema and survive a round-trip.

    One hand-calculated vector per field: the loader accepts the value and serialises
    exactly what was declared (an unseen field is never injected, so the entry keeps only
    ``id`` plus the one key the vector names).
    """
    config = _load(
        tmp_path,
        {
            "schema_version": 1,
            "workflows": {
                "implement": {"stages": [{"id": "implement", key: value}]}
            },
        },
    )

    assert config.issues == []
    stage = config.workflows["implement"].stages[0]
    assert getattr(stage, key) == value
    assert config.to_dict()["workflows"]["implement"]["stages"][0] == {
        "id": "implement",
        key: value,
    }


STAGE_OVERRIDE_FAILURE_VECTORS = [
    pytest.param("model", "", "non-empty", id="model-empty"),
    pytest.param("model", 7, "must be a string", id="model-int"),
    pytest.param("thinking", "super", "must be one of", id="thinking-bad-level"),
    pytest.param("thinking", 3, "must be a string", id="thinking-int"),
    pytest.param("timeout_seconds", 0, "positive integer", id="timeout-zero"),
    pytest.param("timeout_seconds", -5, "positive integer", id="timeout-negative"),
    pytest.param("timeout_seconds", True, "must be an integer", id="timeout-bool"),
    pytest.param("timeout_seconds", "600", "must be an integer", id="timeout-str"),
]


@pytest.mark.parametrize(("key", "value", "fragment"), STAGE_OVERRIDE_FAILURE_VECTORS)
def test_stage_override_bad_value_fails_naming_the_field_path(
    tmp_path: Path, key: str, value: object, fragment: str
) -> None:
    """E3.1's contract extended to E4.6's fields: field path, rule, fail closed."""
    config = _load(
        tmp_path,
        {
            "schema_version": 1,
            "workflows": {
                "implement": {"stages": [{"id": "implement", key: value}]}
            },
        },
    )

    errors = _errors(config)
    assert any(
        f"workflows.implement.stages[0].{key}" in message and fragment in message
        for message in errors
    ), format_issues(config.issues)


# ---------------------------------------------------------------------------
# S1.1: the path-scoped stage field ``when_paths``
# ---------------------------------------------------------------------------

WHEN_PATHS_VECTORS = [
    pytest.param(["docs/traceability"], ["docs/traceability"], id="single"),
    pytest.param(
        ["./docs/traceability/", "docs/rules-coverage", "docs/traceability"],
        ["docs/rules-coverage", "docs/traceability"],
        id="normalised-sorted-deduped",
    ),
    pytest.param([], [], id="explicit-empty"),
]


@pytest.mark.parametrize(("declared", "expected"), WHEN_PATHS_VECTORS)
def test_stage_when_paths_is_normalised_and_round_trips(
    tmp_path: Path, declared: list[str], expected: list[str]
) -> None:
    """S1.1 req 3: the path set loads canonically and serialises as it resolved.

    One hand-calculated vector per behaviour: a single prefix, `normalise_ignore`'s folding
    of `./`/a trailing slash and its sort+dedup, and the **explicit empty list**, which is a
    real declaration and must survive rather than being dropped as absent.
    """
    config = _load(
        tmp_path,
        {
            "schema_version": 1,
            "workflows": {
                "implement": {
                    "stages": [{"id": "implement", "when_paths": declared}]
                }
            },
        },
    )

    assert config.issues == []
    stage = config.workflows["implement"].stages[0]
    assert stage.when_paths == expected
    assert config.to_dict()["workflows"]["implement"]["stages"][0] == {
        "id": "implement",
        "when_paths": expected,
    }


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("docs/x", id="string"),
        pytest.param({"x": "docs/x"}, id="mapping"),
        pytest.param(7, id="integer"),
        pytest.param(None, id="null"),
    ],
)
def test_stage_when_paths_wrong_type_is_one_error_and_the_field_is_dropped(
    tmp_path: Path, value: object
) -> None:
    """S1.1 req 3: a non-list is **one** `ERROR` naming the field, and the field is gone."""
    config = _load(
        tmp_path,
        {
            "schema_version": 1,
            "workflows": {
                "implement": {"stages": [{"id": "implement", "when_paths": value}]}
            },
        },
    )

    errors = _errors(config)
    assert len(errors) == 1, format_issues(config.issues)
    assert "workflows.implement.stages[0].when_paths" in errors[0]
    assert "must be a list of repo-relative path prefixes" in errors[0]
    stage = config.workflows["implement"].stages[0]
    assert stage.when_paths is None
    # ``None`` is "not declared", never ``null`` in the file.
    assert config.to_dict()["workflows"]["implement"]["stages"] == [
        {"id": "implement"}
    ]


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(7, id="non-string"),
        pytest.param(True, id="bool"),
        pytest.param("/docs/x", id="absolute"),
        pytest.param(".", id="dot"),
        pytest.param("..", id="dot-dot"),
        pytest.param("", id="empty"),
        pytest.param("   ", id="blank"),
    ],
)
def test_a_bad_when_paths_entry_is_one_named_error_and_parsing_continues(
    tmp_path: Path, bad: object
) -> None:
    """S1.1 req 3: each bad entry is one `ERROR` naming its **entry** path, then dropped.

    The valid sibling survives, so a single typo neither hides the rest of the list nor
    silently changes what the stage is gated on.
    """
    config = _load(
        tmp_path,
        {
            "schema_version": 1,
            "workflows": {
                "implement": {
                    "stages": [
                        {"id": "implement", "when_paths": [bad, "docs/keep"]}
                    ]
                }
            },
        },
    )

    errors = _errors(config)
    assert len(errors) == 1, format_issues(config.issues)
    assert "workflows.implement.stages[0].when_paths[0]" in errors[0]
    stage = config.workflows["implement"].stages[0]
    assert stage.when_paths == ["docs/keep"]
    assert config.to_dict()["workflows"]["implement"]["stages"][0] == {
        "id": "implement",
        "when_paths": ["docs/keep"],
    }


def test_each_bad_when_paths_entry_is_reported_independently(tmp_path: Path) -> None:
    """S1.1 req 3: two bad entries are two `ERROR`s, one per dotted entry path.

    Per-entry reporting is the `_parse_parallel_groups` discipline: the operator fixes every
    bad prefix in one pass instead of one per run.
    """
    config = _load(
        tmp_path,
        {
            "schema_version": 1,
            "workflows": {
                "implement": {
                    "stages": [
                        {
                            "id": "implement",
                            "when_paths": ["/absolute", 7, "docs/keep"],
                        }
                    ]
                }
            },
        },
    )

    errors = _errors(config)
    assert len(errors) == 2, format_issues(config.issues)
    assert "workflows.implement.stages[0].when_paths[0]" in errors[0]
    assert "workflows.implement.stages[0].when_paths[1]" in errors[1]
    assert config.workflows["implement"].stages[0].when_paths == ["docs/keep"]


def test_absent_stage_overrides_are_never_serialised_as_null(tmp_path: Path) -> None:
    """Round-trip via the declared keys: a 2-field entry stays 2 fields."""
    declared = {"id": "implement", "agent": "implementer"}
    config = _load(
        tmp_path,
        {
            "schema_version": 1,
            "workflows": {"implement": {"stages": [declared]}},
        },
    )

    assert config.issues == []
    stage = config.workflows["implement"].stages[0]
    assert (stage.model, stage.thinking, stage.timeout_seconds) == (None, None, None)
    assert config.to_dict()["workflows"]["implement"]["stages"] == [declared]


# ---------------------------------------------------------------------------
# Fail-closed: wrong types
# ---------------------------------------------------------------------------


WRONG_TYPE_CASES = [
    pytest.param({"schema_version": "1"}, "schema_version", id="schema-version-str"),
    pytest.param({"schema_version": True}, "schema_version", id="schema-version-bool"),
    pytest.param(
        {"schema_version": 1, "requires_toolkit": 1},
        "requires_toolkit",
        id="requires-toolkit-int",
    ),
    pytest.param(
        {"schema_version": 1, "max_revisions": "3"},
        "max_revisions",
        id="max-revisions-str",
    ),
    pytest.param(
        {"schema_version": 1, "gates_heading": 7},
        "gates_heading",
        id="gates-heading-int",
    ),
    pytest.param(
        {"schema_version": 1, "repo": {"base_branch": 7}},
        "repo.base_branch",
        id="repo-base-branch-int",
    ),
    pytest.param(
        {"schema_version": 1, "paths": {"roadmap_dir": ["docs/tasks"]}},
        "paths.roadmap_dir",
        id="paths-roadmap-dir-list",
    ),
    pytest.param(
        {
            "schema_version": 1,
            "workflows": {
                "implement": {"stages": [{"id": "x", "enabled": "yes"}]}
            },
        },
        "workflows.implement.stages[0].enabled",
        id="stage-enabled-str",
    ),
    pytest.param(
        {"schema_version": 1, "workflows": {"implement": {"stages": "nope"}}},
        "workflows.implement.stages",
        id="stages-not-a-list",
    ),
    pytest.param(
        {
            "schema_version": 1,
            "workflows": {"implement": {"parallel_groups": "test"}},
        },
        "workflows.implement.parallel_groups",
        id="parallel-groups-not-a-list",
    ),
    pytest.param(
        {
            "schema_version": 1,
            "workflows": {"implement": {"parallel_groups": [["test", 3]]}},
        },
        "workflows.implement.parallel_groups[0][1]",
        id="parallel-group-member-not-a-string",
    ),
    pytest.param(
        {
            "schema_version": 1,
            "github": {"labels": {"must-fix": {"color": 5, "description": "d"}}},
        },
        "github.labels.must-fix.color",
        id="label-colour-int",
    ),
    pytest.param(
        {"schema_version": 1, "repo": "main"},
        "repo",
        id="repo-not-a-mapping",
    ),
    pytest.param(
        {"schema_version": 1, "repo": None},
        "repo",
        id="repo-null",
    ),
    pytest.param(
        {"schema_version": 1, "paths": None},
        "paths",
        id="paths-null",
    ),
    pytest.param(
        {"schema_version": 1, "workflows": None},
        "workflows",
        id="workflows-null",
    ),
    pytest.param(
        {"schema_version": 1, "github": None},
        "github",
        id="github-null",
    ),
    pytest.param(
        {
            "schema_version": 1,
            "workflows": {"implement": {"stages": [None]}},
        },
        "workflows.implement.stages[0]",
        id="stage-entry-null",
    ),
]


@pytest.mark.parametrize(("config_data", "path"), WRONG_TYPE_CASES)
def test_wrong_type_is_an_error_naming_the_offending_path(
    tmp_path: Path, config_data: dict[str, Any], path: str
) -> None:
    config = _load(tmp_path, config_data)

    messages = _errors(config)
    assert any(f"`{path}`" in message and "must be" in message for message in messages), (
        format_issues(config.issues)
    )


# ---------------------------------------------------------------------------
# Fail-closed: degenerate roadmap_glob (review follow-up for PR #97, finding F1)
# ---------------------------------------------------------------------------

#: The two shapes ``Path.glob`` refuses (Python 3.13+): an empty pattern raises
#: ``ValueError: Unacceptable pattern: ''`` and an absolute one ``NotImplementedError:
#: Non-relative patterns are unsupported`` — both reached it unguarded pre-fix.
DEGENERATE_GLOB_CASES = [
    pytest.param("", "must be a non-empty glob pattern", id="empty"),
    pytest.param("/etc/*.md", "must be a relative glob pattern", id="absolute"),
]


@pytest.mark.parametrize(("glob", "expected"), DEGENERATE_GLOB_CASES)
def test_degenerate_roadmap_glob_is_an_error_naming_the_field(
    tmp_path: Path, glob: str, expected: str
) -> None:
    """A declared empty or absolute ``roadmap_glob`` fails closed at load time.

    Both otherwise reach ``tasks_dir.glob`` unguarded and traceback ``aidw tasks`` and
    the prompt workflow; the loader's wrong-type contract (§3.4) is the shape kept.
    """
    config = _load(
        tmp_path, {"schema_version": 1, "paths": {"roadmap_glob": glob}}
    )

    messages = _errors(config)
    assert any(
        "`paths.roadmap_glob`" in message and expected in message
        for message in messages
    ), format_issues(config.issues)
    # Exactly one issue for the one bad value: the loader does not double-report.
    assert len(messages) == 1, format_issues(config.issues)


def test_valid_declared_roadmap_glob_loads_without_error(tmp_path: Path) -> None:
    """A declared, relative, non-empty glob is exactly what the loader must accept.

    The control for the degenerate cases: ``_read_str`` accepts any string, so the
    refusal above must be the value's shape, not the key's presence.
    """
    config = _load(
        tmp_path,
        {"schema_version": 1, "paths": {"roadmap_glob": "0[0-9] - *.md"}},
    )

    assert _errors(config) == [], format_issues(config.issues)
    assert config.paths is not None
    assert config.paths.roadmap_glob == "0[0-9] - *.md"


# ---------------------------------------------------------------------------
# Fail-closed: missing required keys
# ---------------------------------------------------------------------------


MISSING_REQUIRED_CASES = [
    pytest.param({"repo": {}}, "schema_version", id="schema-version"),
    pytest.param(
        {
            "schema_version": 1,
            "workflows": {"implement": {"stages": [{"enabled": False}]}},
        },
        "workflows.implement.stages[0].id",
        id="stage-id",
    ),
    pytest.param(
        {
            "schema_version": 1,
            "github": {"labels": {"must-fix": {"description": "d"}}},
        },
        "github.labels.must-fix.color",
        id="label-colour",
    ),
    pytest.param(
        {
            "schema_version": 1,
            "github": {"labels": {"must-fix": {"color": "B60205"}}},
        },
        "github.labels.must-fix.description",
        id="label-description",
    ),
]


@pytest.mark.parametrize(("config_data", "path"), MISSING_REQUIRED_CASES)
def test_missing_required_key_is_an_error_naming_the_path(
    tmp_path: Path, config_data: dict[str, Any], path: str
) -> None:
    config = _load(tmp_path, config_data)

    assert any(
        f"missing required key `{path}`" in message for message in _errors(config)
    ), format_issues(config.issues)


# ---------------------------------------------------------------------------
# Round-trip: lossless and pure
# ---------------------------------------------------------------------------


def test_full_config_round_trip_is_exact_and_lossless(tmp_path: Path) -> None:
    path = _write_config(tmp_path, FULL_CONFIG)
    config = load_target_config(path)

    dumped = config.to_dict()

    # The declared config is reproduced exactly: no defaults injected, no values lost
    # (including the explicit ``enabled: true`` that equals the default).
    assert dumped == FULL_CONFIG

    # Reloading the same file is identical, and a different path compares equal because
    # ``source_path`` is provenance rather than config.
    assert load_target_config(path) == config
    assert load_target_config(_write_config(tmp_path / "again", dumped)) == config


def test_gates_heading_round_trips_verbatim_with_its_markdown_prefix(tmp_path: Path) -> None:
    """C1.2: the value is the full ``## ``-prefixed heading line, kept exactly as written.

    The gate reader matches it with ``startswith``, so a stripped title or a prefixed bare
    title would both stop working; the loader is therefore a verbatim carrier.
    """
    declared = {"schema_version": 1, "gates_heading": "## Verification gates"}

    config = _load(tmp_path, declared)

    assert config.issues == []
    assert config.gates_heading == "## Verification gates"
    assert config.to_dict() == declared
    assert load_target_config(_write_config(tmp_path / "again", config.to_dict())) == config


def test_empty_gates_heading_is_one_error_naming_the_field_and_dropped(
    tmp_path: Path,
) -> None:
    """C1.2: ``""`` is one ERROR, and the value is dropped (``startswith("")`` matches all)."""
    config = _load(tmp_path, {"schema_version": 1, "gates_heading": ""})

    errors = _errors(config)
    assert len(errors) == 1, format_issues(config.issues)
    assert "gates_heading" in errors[0]
    assert "non-empty" in errors[0]
    assert config.gates_heading is None
    assert "gates_heading" not in config.to_dict()


ROUND_TRIP_CASES = [
    pytest.param({"schema_version": 1}, id="minimal"),
    pytest.param(
        {"schema_version": 1, "gates_heading": "## Verification gates"},
        id="declared-gates-heading",
    ),
    pytest.param(
        {"schema_version": 1, "repo": {}},
        id="empty-repo-container",
    ),
    pytest.param(
        {
            "schema_version": 1,
            "repo": {"base_branch": "main"},
            "paths": {"roadmap_dir": "docs/tasks"},
        },
        id="partial-repo-and-paths",
    ),
    pytest.param(
        {"schema_version": 1, "workflows": {"implement": {"stages": []}}},
        id="explicit-empty-stages",
    ),
    pytest.param(
        {
            "schema_version": 1,
            "workflows": {
                "implement": {"stages": [], "parallel_groups": []}
            },
        },
        id="explicit-empty-stages-and-groups",
    ),
    pytest.param(
        {"schema_version": 1, "github": {"labels": {}, "markers": {}}},
        id="explicit-empty-github-containers",
    ),
    pytest.param(
        {
            "schema_version": 1,
            "workflows": {"implement": {"stages": [{"id": "x", "enabled": True}]}},
        },
        id="explicit-enabled-true",
    ),
    pytest.param(
        {
            "schema_version": 1,
            "workflows": {
                "custom": {
                    "stages": [
                        {
                            "id": "repo-stage",
                            "prompt": "aidw/prompts/repo-stage.md",
                            "agent": "implementer",
                        }
                    ]
                }
            },
        },
        id="repo-added-workflow-and-stage",
    ),
]


@pytest.mark.parametrize("config_data", ROUND_TRIP_CASES)
def test_round_trip_preserves_the_declared_config(
    tmp_path: Path, config_data: dict[str, Any]
) -> None:
    config = _load(tmp_path, config_data)
    assert config.issues == []

    dumped = config.to_dict()

    assert dumped == config_data
    assert load_target_config(_write_config(tmp_path / "again", dumped)) == config


def test_loader_and_serializer_are_pure(tmp_path: Path) -> None:
    """No file writes, no mutation of the declared data, no shared containers."""
    path = _write_config(tmp_path, FULL_CONFIG)
    before_bytes = path.read_bytes()
    before_tree = {item for item in tmp_path.rglob("*")}
    expected = copy.deepcopy(FULL_CONFIG)

    config = load_target_config(path)

    assert path.read_bytes() == before_bytes
    assert {item for item in tmp_path.rglob("*")} == before_tree
    assert FULL_CONFIG == expected

    first = config.to_dict()
    second = config.to_dict()
    assert first == second == expected
    assert first is not second

    # ``to_dict`` returns fresh nested containers; mutating them cannot corrupt the
    # loaded config or the next dump.
    first["workflows"]["implement"]["stages"].clear()
    first["github"]["labels"].clear()
    assert config.to_dict() == expected


def test_issues_reuse_the_agent_config_issue_type_and_formatter(tmp_path: Path) -> None:
    config = _load(tmp_path, {"schema_version": 1, "reop": {}})

    rendered = format_issues(config.issues)

    assert config.issues[0].level == ERROR
    assert config.issues[0].source == "config.yaml"
    assert "error: config.yaml: unknown key `reop`" in rendered


# ---------------------------------------------------------------------------
# JSON Schema agreement
# ---------------------------------------------------------------------------


def _load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _resolve_ref(schema: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in node:
        target: Any = schema
        for part in node["$ref"].lstrip("#/").split("/"):
            target = target[part]
        node = target
    return node


def _schema_node(schema: dict[str, Any], path: str) -> dict[str, Any]:
    """Navigate ``prop/nested/*`` (open map) and ``prop/items[]`` (array) steps."""
    node = schema
    for part in [step for step in path.split("/") if step]:
        if part == "*":
            node = _resolve_ref(schema, node["additionalProperties"])
        elif part.endswith("[]"):
            node = _resolve_ref(schema, node["properties"][part[:-2]]["items"])
        else:
            node = _resolve_ref(schema, node["properties"][part])
    return node


SCHEMA_AGREEMENT_CASES = [
    pytest.param("", TargetConfig, ["schema_version"], NON_SCHEMA_TARGET_FIELDS, id="top"),
    pytest.param("repo", RepoConfig, [], set(), id="repo"),
    pytest.param("paths", PathsConfig, [], set(), id="paths"),
    pytest.param("workflows/*", WorkflowConfig, [], set(), id="workflow"),
    pytest.param(
        "workflows/*/stages[]", StageConfig, ["id"], set(), id="stage"
    ),
    pytest.param("github", GitHubConfig, [], set(), id="github"),
    pytest.param("github/markers", MarkersConfig, [], set(), id="markers"),
    pytest.param(
        "github/labels/*",
        LabelConfig,
        ["color", "description"],
        set(),
        id="label",
    ),
]


@pytest.mark.parametrize(
    ("path", "cls", "required", "excluded"), SCHEMA_AGREEMENT_CASES
)
def test_json_schema_properties_agree_with_dataclass_fields(
    path: str, cls: type, required: list[str], excluded: set[str]
) -> None:
    schema = _load_schema()
    node = _schema_node(schema, path)

    assert node["type"] == "object"
    assert node["additionalProperties"] is False
    assert set(node["properties"]) == _dataclass_fields(cls) - excluded
    assert node.get("required", []) == required


def test_json_schema_rejects_unknown_keys_at_every_fixed_object_level() -> None:
    schema = _load_schema()

    fixed_objects = [
        "",
        "repo",
        "paths",
        "github",
        "github/markers",
        "workflows/*",
        "workflows/*/stages[]",
        "github/labels/*",
    ]
    for path in fixed_objects:
        node = _schema_node(schema, path)
        assert node["additionalProperties"] is False, path

    # Open maps: workflow names and label names are repo-defined (D12, D5).
    assert "$ref" in _schema_node(schema, "workflows")["additionalProperties"]
    assert "$ref" in _schema_node(schema, "github/labels")["additionalProperties"]


def test_json_schema_carries_the_boolean_enum_mechanism() -> None:
    """§3.4 fixes no enum beyond ``enabled``; the schema still proves the mechanism."""
    schema = _load_schema()
    stage = _schema_node(schema, "workflows/*/stages[]")
    enabled = stage["properties"]["enabled"]

    assert enabled["type"] == "boolean"
    assert enabled["enum"] == [True, False]


def test_json_schema_describes_when_paths_as_an_array_of_strings() -> None:
    """S1.1: the machine-readable shape matches the loader's one list-valued stage field."""
    stage = _schema_node(_load_schema(), "workflows/*/stages[]")

    assert stage["additionalProperties"] is False
    node = stage["properties"]["when_paths"]
    assert node["type"] == "array"
    assert node["items"] == {"type": "string"}
    # The empty list is a declaration, so no `minItems` is imposed on it.
    assert "minItems" not in node


@pytest.mark.parametrize(
    ("cls", "expected"),
    [
        (TargetConfig, TOP_LEVEL_CONFIG_KEYS),
        (GitHubConfig, GITHUB_CONFIG_KEYS),
        (RepoConfig, REPO_CONFIG_KEYS),
        (PathsConfig, PATHS_CONFIG_KEYS),
        (MarkersConfig, MARKERS_CONFIG_KEYS),
        (StageConfig, STAGE_CONFIG_KEYS),
        (LabelConfig, LABEL_CONFIG_KEYS),
        (WorkflowConfig, {"stages", "parallel_groups"}),
    ],
)
def test_dataclass_field_names_are_the_fixed_section_3_4_names(
    cls: type, expected: set[str]
) -> None:
    assert _dataclass_fields(cls) - NON_SCHEMA_TARGET_FIELDS == expected


# ---------------------------------------------------------------------------
# Layered resolution with provenance (E3.2, EXTRACTION.md §3.3/§3.4, docs/specs/06-configuration.md §12/H8)
# ---------------------------------------------------------------------------

#: Pinned seed and run count for the seeded property test below. This repo's dev
#: dependencies are pytest only (``pyproject.toml``; no hypothesis), so the provenance
#: invariants are exercised over a reproducible, seeded sample rather than a shrinking
#: generator. Same seed + same count => same cases, on every machine.
PROPERTY_SEED = 3211
PROPERTY_RUNS = 64


def _resolve_loaded(
    tmp_path: Path, config: dict[str, Any] | None = None, **kwargs: Any
) -> ResolvedConfig:
    declared = TargetConfig() if config is None else _load(tmp_path, config)
    assert declared.issues == [], format_issues(declared.issues)
    return resolve_config(declared, **kwargs)


def test_every_seeded_default_is_the_section_3_4_mythical_forge_value() -> None:
    """Requirement 4/E3.4: each of the eight §3.4 defaults is asserted by name.

    Eight separate assertions rather than a loop over a shared dict: a dropped, renamed
    or mistyped default must fail loudly under its own name instead of vanishing into a
    parametrisation. These are D17/R7's strings — Mythical Forge's current layout — not
    neutral placeholders, so ``00 - Extraction.md`` (the real roadmap filenames) must
    match ``roadmap_glob`` character-for-character: ``[0-9]* - *.md``.
    """
    # ``repo:`` — EXTRACTION.md §3.4.
    assert TOOLKIT_DEFAULTS.repo.base_branch == "main"
    assert TOOLKIT_DEFAULTS.repo.branch_pattern == "{phase}-{task}"
    # ``paths:`` — EXTRACTION.md §3.4.
    assert TOOLKIT_DEFAULTS.paths.roadmap_dir == "docs/tasks"
    assert TOOLKIT_DEFAULTS.paths.roadmap_glob == "[0-9]* - *.md"
    assert (
        TOOLKIT_DEFAULTS.paths.implementation_results_dir
        == "docs/implementation-results"
    )
    assert (
        TOOLKIT_DEFAULTS.paths.build_results_template
        == "docs/implementation-results/TEMPLATE.md"
    )
    assert TOOLKIT_DEFAULTS.paths.architecture_dir == "docs/architecture"


def test_seeded_defaults_are_the_budget_the_layout_and_the_frozen_github_contracts() -> None:
    """Requirement 1/2: nothing else is seeded — no ``schema_version``, no stages."""
    assert DEFAULT_MAX_REVISIONS == 3
    assert TOOLKIT_DEFAULTS.max_revisions == DEFAULT_MAX_REVISIONS
    # E3.1/E3.3 own the version fields: a missing config file has no resolved version,
    # and ``requires_toolkit`` is an optional pin, never a default.
    assert TOOLKIT_DEFAULTS.schema_version is None
    assert TOOLKIT_DEFAULTS.requires_toolkit is None
    # E6.1 seeds the frozen D5 github values; they are pinned by name below.
    assert set(TOOLKIT_DEFAULTS.github.labels) == FROZEN_LABEL_NAMES
    # E4.1 owns the stage-list defaults.
    assert dict(TOOLKIT_DEFAULTS.workflows) == {}
    assert {f.name for f in dataclasses.fields(ConfigDefaults)} >= {
        "repo",
        "paths",
        "github",
        "workflows",
    }


#: The six ``github.labels`` names, spelled out rather than derived from the module, so a
#: dropped or renamed label fails here. Sorted, which is also the order ``resolve_config``
#: walks them (open maps are visited in sorted name order).
FROZEN_LABEL_NAMES = {
    "approve-fix",
    "could-fix",
    "decision-pending",
    "must-fix",
    "review-follow-up",
    "should-fix",
}


def test_seeded_markers_are_the_three_frozen_d5_templates() -> None:
    """E6.1 req 1: the markers are templates, byte-identical to today's literals (D5).

    Each asserted by name — never through a shared dict — because these three strings are
    already persisted in live GitHub issues: renaming one orphans every existing
    parent/child and makes the next publish create duplicates (§3.9).
    """
    markers = TOOLKIT_DEFAULTS.github.markers

    assert markers is not None
    assert markers.parent == "<!-- mythical-forge-review-followups: pr={pr_url} -->"
    assert markers.child == (
        "<!-- mythical-forge-review-follow-up: pr={pr_url} finding={finding_id} -->"
    )
    assert markers.summary == (
        "<!-- mythical-forge-review-followups-summary: pr={pr_url} -->"
    )


def test_seeded_labels_are_the_six_frozen_d5_definitions() -> None:
    """E6.1 req 1: names, colours and descriptions are ``constants.LABEL_DEFINITIONS``.

    One assertion per label, so a changed colour or description names the label it broke.
    """
    labels = TOOLKIT_DEFAULTS.github.labels

    assert labels["review-follow-up"] == LabelConfig(
        color="5319E7", description="Review-generated task or parent issue"
    )
    assert labels["must-fix"] == LabelConfig(
        color="B60205", description="Blocking review finding"
    )
    assert labels["should-fix"] == LabelConfig(
        color="D93F0B", description="Non-blocking but recommended finding"
    )
    assert labels["could-fix"] == LabelConfig(
        color="FBCA04", description="Limited review improvement or simplification"
    )
    assert labels["decision-pending"] == LabelConfig(
        color="EDEDED", description="Human decision required before implementation"
    )
    assert labels["approve-fix"] == LabelConfig(
        color="B8D64A", description="Human-approved review follow-up fix"
    )


def test_schema_version_only_config_resolves_every_github_leaf_from_the_defaults() -> None:
    """E6.1 Done-when: a ``schema_version: 1``-only config resolves the frozen values.

    Built in code, so the vector proves resolution itself supplies ``default`` provenance
    for all three markers and all twelve label leaves — and that no leaf is left unset.
    """
    resolved = resolve_config(TargetConfig(schema_version=1))

    for name, template in (
        ("parent", TOOLKIT_DEFAULTS.github.markers.parent),
        ("child", TOOLKIT_DEFAULTS.github.markers.child),
        ("summary", TOOLKIT_DEFAULTS.github.markers.summary),
    ):
        assert resolved[f"github.markers.{name}"] == ResolvedValue(
            template, SOURCE_DEFAULT
        ), name

    for name in sorted(FROZEN_LABEL_NAMES):
        definition = TOOLKIT_DEFAULTS.github.labels[name]
        assert resolved[f"github.labels.{name}.color"] == ResolvedValue(
            definition.color, SOURCE_DEFAULT
        ), name
        assert resolved[f"github.labels.{name}.description"] == ResolvedValue(
            definition.description, SOURCE_DEFAULT
        ), name

    assert {path for path, entry in resolved.items() if entry == ResolvedValue()} == {
        "requires_toolkit",
        "paths.agent_configs_dir",
        "paths.specs_dir",
    }


def test_default_roadmap_glob_matches_the_real_roadmap_filenames() -> None:
    """The ``roadmap_glob`` trap: ``[0-9]* - *.md`` is space-dash-space, and exact.

    The real phase filenames (``00 - Extraction.md``, ``03.1 - Target-repo config.md``)
    only match the seeded glob because the separators are spaces; a ``[0-9]*-*.md``
    typo would match nothing and E5.2's parser would silently find no roadmap. The
    near-misses are pinned as *not* matching for the same reason.
    """
    pattern = TOOLKIT_DEFAULTS.paths.roadmap_glob

    assert fnmatch.fnmatch("00 - Extraction.md", pattern)
    assert fnmatch.fnmatch("03.1 - Target-repo config.md", pattern)
    assert not fnmatch.fnmatch("00-Extraction.md", pattern)
    assert not fnmatch.fnmatch("Extraction.md", pattern)
    # Prefix pinned: the roadmap's own parser only accepts two-digit (optionally dotted)
    # ids (``aidw/roadmap.py:_FILENAME_RE``), so a glob leading with ``*`` is wrong.
    assert not fnmatch.fnmatch("extraction - notes.md", pattern)


def test_toolkit_defaults_equal_a_freshly_built_defaults_structure() -> None:
    """``TOOLKIT_DEFAULTS`` is immutable in practice: resolution never mutates it."""
    assert TOOLKIT_DEFAULTS == ConfigDefaults()
    assert TOOLKIT_DEFAULTS.repo == RepoConfig(
        base_branch="main", branch_pattern="{phase}-{task}"
    )
    assert TOOLKIT_DEFAULTS.paths == PathsConfig(
        roadmap_dir="docs/tasks",
        roadmap_glob="[0-9]* - *.md",
        implementation_results_dir="docs/implementation-results",
        build_results_template="docs/implementation-results/TEMPLATE.md",
        architecture_dir="docs/architecture",
    )


def _imported_names(source: str, module: str) -> set[str]:
    """Every name an ``import``/``from ... import`` statement takes **from** ``module``."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and (node.module or "") == module:
            names.update(alias.name for alias in node.names)
    return names


def test_the_two_repo_defaults_match_the_target_repo_dataclass() -> None:
    """Trap/second source of truth: ``TargetRepo``'s literals must stay equal.

    E3.4 seeds config defaults that duplicate ``aidw.paths.TargetRepo``'s frozen
    ``base_branch``/``branch_pattern`` defaults instead of collapsing them into one shared
    constant — the ``repo:`` defaults must never be *taken from* ``TargetRepo``, and
    rewiring ``TargetRepo`` to the resolved config is E4/E5's. This test is what keeps the
    two homes from drifting until then.

    07-C2.1 re-baselines the import half of this pin **deliberately**: the module now takes
    exactly one leaf from ``aidw.paths``, ``resolve_aidw_dir``, because
    ``resolve_config_path`` must compose ``<aidw_dir>/config.yaml`` from the same pointer
    decision every other consumer reads (docs/specs/08-decisions.md §17 Z35) and a second copy of that
    resolution would let doctor and the workflows disagree. ``aidw.paths`` imports no
    ``aidw`` module, so the direction is still a leaf. The rule this test exists for is
    unchanged and is now pinned more precisely: no default value comes from ``aidw.paths``.
    """
    from aidw import target_config

    # The whole ``aidw.paths`` surface this module is allowed to know: the pointer
    # resolution and its provenance vocabulary. No ``TargetRepo``/``ToolkitPaths``.
    assert _imported_names(inspect.getsource(target_config), "aidw.paths") == {
        "AIDW_DIR_KEY",
        "PROVENANCE_ABSENT",
        "PROVENANCE_DEFAULT",
        "PROVENANCE_POINTER",
        "AidwDir",
        "resolve_aidw_dir",
    }
    assert TargetRepo.base_branch == TOOLKIT_DEFAULTS.repo.base_branch
    assert TargetRepo.branch_pattern == TOOLKIT_DEFAULTS.repo.branch_pattern


#: The scripts are **not** importable as a package: they are copied into other repositories
#: and loaded by path (their own ``tests/conftest.py`` puts the directory on ``sys.path``).
#: Loading ``constants.py`` by path here is what lets the two homes be compared without
#: ``target_config`` importing anything from ``prompts/``.
REVIEW_FOLLOWUP_CONSTANTS = (
    toolkit_root() / "prompts" / "scripts" / "review-followup" / "constants.py"
)


def _frozen_script_constants():
    spec = importlib.util.spec_from_file_location(
        "review_followup_constants_for_two_home_test", REVIEW_FOLLOWUP_CONSTANTS
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_script_frozen_literals_match_the_seeded_config_defaults() -> None:
    """E6.1 req 2: the two homes of the D5 literals cannot drift.

    The wheel ships only the ``aidw`` package, so ``aidw/target_config.py`` must not import
    ``prompts/scripts/review-followup/constants.py`` — and the scripts are copied into other
    repositories without ``aidw``, so neither import direction is available. The literals
    therefore live in both places, and *this* test is what keeps them equal: editing one
    without the other fails here rather than publishing a marker nobody searches for.

    Deliberately a drift guard, not the authoritative freeze: E6.3's
    ``baseline-verbatim`` golden is the byte-identity proof for a Mythical-Forge-shaped
    config.
    """
    constants = _frozen_script_constants()

    assert constants.PARENT_MARKER_TEMPLATE == TOOLKIT_DEFAULTS.github.markers.parent
    assert constants.CHILD_MARKER_TEMPLATE == TOOLKIT_DEFAULTS.github.markers.child
    assert constants.SUMMARY_MARKER_TEMPLATE == TOOLKIT_DEFAULTS.github.markers.summary

    assert set(constants.LABEL_DEFINITIONS) == set(TOOLKIT_DEFAULTS.github.labels)
    for name, definition in constants.LABEL_DEFINITIONS.items():
        seeded = TOOLKIT_DEFAULTS.github.labels[name]
        assert definition["color"] == seeded.color, name
        assert definition["description"] == seeded.description, name

    # The accessors render the frozen templates (keyed ``.format``), so the literal above is
    # what the scripts actually emit when no config is present.
    assert constants.parent_marker("U") == constants.PARENT_MARKER_TEMPLATE.format(
        pr_url="U"
    )
    assert constants.child_marker("U", "F1") == constants.CHILD_MARKER_TEMPLATE.format(
        pr_url="U", finding_id="F1"
    )
    assert constants.summary_marker("U") == constants.SUMMARY_MARKER_TEMPLATE.format(
        pr_url="U"
    )


def test_neither_home_imports_the_other_or_reads_configuration() -> None:
    """Req 2/4: the layering holds, and the frozen fallback stays a fallback."""
    from aidw import target_config

    imported_by_target_config = _imported_modules(inspect.getsource(target_config))
    assert not any(
        "prompts" in module or "review" in module or "constants" in module
        for module in imported_by_target_config
    )
    # ``constants.py`` imports nothing but ``__future__`` — no env parsing, no config, no
    # aidw: it stays the frozen standalone fallback.
    assert _imported_modules(
        REVIEW_FOLLOWUP_CONSTANTS.read_text(encoding="utf-8")
    ) == {"__future__"}
    # And it does not *read* the handoff variable: that parsing is ``gh.py``'s (req 3).
    # The name may appear in a comment explaining the arrangement; ``os.environ``/
    # ``getenv`` may not appear at all.
    constants_source = REVIEW_FOLLOWUP_CONSTANTS.read_text(encoding="utf-8")
    assert "os.environ" not in constants_source
    assert "getenv" not in constants_source
    assert "json" not in _imported_modules(constants_source)


def test_undeclared_max_revisions_resolves_to_the_default(tmp_path: Path) -> None:
    resolved = _resolve_loaded(tmp_path, {"schema_version": 1})

    assert resolved["max_revisions"] == ResolvedValue(3, SOURCE_DEFAULT)


def test_declared_max_revisions_beats_the_default(tmp_path: Path) -> None:
    resolved = _resolve_loaded(tmp_path, {"schema_version": 1, "max_revisions": 5})

    assert resolved["max_revisions"] == ResolvedValue(5, SOURCE_CONFIG)


def test_override_beats_declared_and_default(tmp_path: Path) -> None:
    """The only override surface today is ``--max-revisions`` (docs/specs/06-configuration.md §12/H8)."""
    resolved = _resolve_loaded(
        tmp_path,
        {"schema_version": 1, "max_revisions": 5},
        overrides=ConfigOverrides(max_revisions=7),
    )

    assert resolved["max_revisions"] == ResolvedValue(7, SOURCE_OVERRIDE)

    no_config = _resolve_loaded(
        tmp_path / "again", None, overrides=ConfigOverrides(max_revisions=7)
    )
    assert no_config["max_revisions"] == ResolvedValue(7, SOURCE_OVERRIDE)


def test_explicit_value_equal_to_the_default_still_reports_config(
    tmp_path: Path,
) -> None:
    """Requirement 3: declared-ness, not value equality, decides ``config``.

    A ``value == default ? "default" : "config"`` implementation mislabels this config;
    the loader's ``_declared`` tracking is what makes the explicit ``3`` observable.
    """
    declared = _load(tmp_path, {"schema_version": 1, "max_revisions": 3})
    assert "max_revisions" in declared._declared

    resolved = resolve_config(declared)

    assert resolved["max_revisions"] == ResolvedValue(3, SOURCE_CONFIG)


def test_partial_config_resolves_defaults_and_leaves_only_unseeded_leaves_unset(
    tmp_path: Path,
) -> None:
    """Requirement 5/E3.4: a declared leaf wins; its siblings fall back to the defaults."""
    resolved = _resolve_loaded(
        tmp_path, {"schema_version": 1, "repo": {"base_branch": "trunk"}}
    )

    assert resolved["repo.base_branch"] == ResolvedValue("trunk", SOURCE_CONFIG)
    assert resolved["schema_version"] == ResolvedValue(1, SOURCE_CONFIG)
    # The undeclared sibling is a separate leaf and keeps the §3.4 default.
    assert resolved["repo.branch_pattern"] == ResolvedValue(
        "{phase}-{task}", SOURCE_DEFAULT
    )
    # After E3.4/E4.6/E6.1 the only unseeded leaves are ``requires_toolkit`` and E4.6's
    # override directory (no default on purpose); the markers resolve the frozen defaults.
    assert {
        path
        for path, entry in resolved.items()
        if entry == ResolvedValue()
    } == {
        "requires_toolkit",
        "paths.agent_configs_dir",
        "paths.specs_dir",
    }
    assert resolved["github.markers.parent"] == ResolvedValue(
        TOOLKIT_DEFAULTS.github.markers.parent, SOURCE_DEFAULT
    )


#: The eight §3.4 ``repo:``/``paths:`` leaves and D17's Mythical Forge values, spelled
#: out literally (never imported from the module) so a changed default fails here.
MYTHICAL_FORGE_LAYOUT = (
    ("repo.base_branch", "main"),
    ("repo.branch_pattern", "{phase}-{task}"),
    ("paths.roadmap_dir", "docs/tasks"),
    ("paths.roadmap_glob", "[0-9]* - *.md"),
    ("paths.implementation_results_dir", "docs/implementation-results"),
    ("paths.build_results_template", "docs/implementation-results/TEMPLATE.md"),
    ("paths.architecture_dir", "docs/architecture"),
)


def test_specs_dir_is_unset_by_default_and_resolves_config_provenance(
    tmp_path: Path,
) -> None:
    """G1.3: the optional spec directory is unset, not defaulted, and round-trips."""
    assert resolve_config(TargetConfig())["paths.specs_dir"] == ResolvedValue()

    resolved = _resolve_loaded(
        tmp_path,
        {"schema_version": 1, "paths": {"specs_dir": "docs/specs"}},
    )

    assert resolved["paths.specs_dir"] == ResolvedValue("docs/specs", SOURCE_CONFIG)
    declared = load_target_config(
        _write_config(
            tmp_path, {"schema_version": 1, "paths": {"specs_dir": "docs/specs"}}
        )
    )
    assert declared.paths == PathsConfig(specs_dir="docs/specs")


def test_schema_version_only_config_resolves_the_mythical_forge_layout() -> None:
    """The roadmap's Done-when: ``schema_version: 1`` alone produces the MF layout.

    Built in code rather than loaded, so the vector proves resolution itself injects no
    ``config`` provenance and invents no ``github``/``workflows`` entries.
    """
    resolved = resolve_config(TargetConfig(schema_version=1))

    for path, value in MYTHICAL_FORGE_LAYOUT:
        assert resolved[path] == ResolvedValue(value, SOURCE_DEFAULT), path
        assert resolved[path].is_set is True

    # Every other leaf is the E3.2 budget, E4.6's unset override dir, E6.1's frozen D5
    # github values, or still unseeded (E4.1's stage lists).
    assert set(resolved) == {
        "schema_version",
        "requires_toolkit",
        "max_revisions",
        # 07-C8.3: the toolkit default `false`, resolved like every other seeded leaf.
        "require_preflight",
        * (path for path, _ in MYTHICAL_FORGE_LAYOUT),
        "paths.agent_configs_dir",
        "paths.specs_dir",
        "github.markers.parent",
        "github.markers.child",
        "github.markers.summary",
        *(f"github.labels.{name}.{key}" for name in FROZEN_LABEL_NAMES for key in LABEL_KEYS),
    }
    assert not any(path.startswith("workflows.") for path in resolved)
    assert resolved["max_revisions"] == ResolvedValue(3, SOURCE_DEFAULT)
    # The seeded github leaves all resolve ``default`` — none is left unset.
    for path in resolved:
        if path.startswith("github."):
            assert resolved[path].source == SOURCE_DEFAULT, path
            assert resolved[path].is_set is True, path


def test_schema_version_only_config_file_through_the_loader_resolves_the_layout(
    tmp_path: Path,
) -> None:
    """The same Done-when through the real loader: a near-empty file is all it takes."""
    resolved = _resolve_loaded(tmp_path, {"schema_version": 1})

    for path, value in MYTHICAL_FORGE_LAYOUT:
        assert resolved[path] == ResolvedValue(value, SOURCE_DEFAULT), path


def test_declared_base_branch_beats_the_default_but_not_its_sibling(
    tmp_path: Path,
) -> None:
    """Precedence vector: ``config`` > ``default``, decided per leaf."""
    resolved = _resolve_loaded(
        tmp_path, {"schema_version": 1, "repo": {"base_branch": "trunk"}}
    )

    assert resolved["repo.base_branch"] == ResolvedValue("trunk", SOURCE_CONFIG)
    assert resolved["repo.branch_pattern"] == ResolvedValue(
        "{phase}-{task}", SOURCE_DEFAULT
    )


def test_declared_value_equal_to_a_default_is_still_config(tmp_path: Path) -> None:
    """Declared-ness, not value equality: ``main`` declared is ``config``, not ``default``."""
    resolved = _resolve_loaded(
        tmp_path, {"schema_version": 1, "repo": {"base_branch": "main"}}
    )

    assert resolved["repo.base_branch"] == ResolvedValue("main", SOURCE_CONFIG)
    assert resolved["repo.branch_pattern"] == ResolvedValue(
        "{phase}-{task}", SOURCE_DEFAULT
    )


def test_defaults_resolution_is_pure_and_does_not_touch_toolkit_defaults() -> None:
    """Requirement 4: resolving twice is fresh, alias-free, and mutates nothing."""
    declared = TargetConfig(schema_version=1)
    before = copy.deepcopy(declared)
    defaults_before = TOOLKIT_DEFAULTS

    first = resolve_config(declared)
    second = resolve_config(declared)

    assert first.to_dict() == second.to_dict()
    assert first is not second
    assert first.entries is not second.entries
    # Every entry is a fresh ``ResolvedValue``, not a shared one.
    for path in first:
        assert first[path] is not second[path], path
    # The defaults structure is never mutated, so a later resolution is unaffected.
    assert TOOLKIT_DEFAULTS == defaults_before == ConfigDefaults()
    assert declared == before
    first.entries.clear()
    assert len(resolve_config(declared)) == len(second)
    assert resolve_config(declared).to_dict() == second.to_dict()
    assert TOOLKIT_DEFAULTS.paths.roadmap_dir == "docs/tasks"


def test_declared_markers_and_labels_carry_config_provenance(tmp_path: Path) -> None:
    resolved = _resolve_loaded(
        tmp_path,
        {
            "schema_version": 1,
            "github": {
                "markers": {"parent": "<!-- p -->"},
                "labels": {"must-fix": {"color": "B60205", "description": "Blocking"}},
            },
        },
    )

    assert resolved["github.markers.parent"] == ResolvedValue("<!-- p -->", SOURCE_CONFIG)
    # The declared marker beats its two defaults; the undeclared siblings keep theirs.
    assert resolved["github.markers.child"] == ResolvedValue(
        TOOLKIT_DEFAULTS.github.markers.child, SOURCE_DEFAULT
    )
    assert resolved["github.markers.summary"] == ResolvedValue(
        TOOLKIT_DEFAULTS.github.markers.summary, SOURCE_DEFAULT
    )
    assert resolved["github.labels.must-fix.color"] == ResolvedValue(
        "B60205", SOURCE_CONFIG
    )
    assert resolved["github.labels.must-fix.description"] == ResolvedValue(
        "Blocking", SOURCE_CONFIG
    )
    # Precedence is per leaf: the declared label's siblings resolve the seeded defaults, and
    # a label the config never mentioned resolves both of its fields from the toolkit.
    assert resolved["github.labels.could-fix.color"] == ResolvedValue(
        TOOLKIT_DEFAULTS.github.labels["could-fix"].color, SOURCE_DEFAULT
    )
    assert resolved["github.labels.could-fix.description"] == ResolvedValue(
        TOOLKIT_DEFAULTS.github.labels["could-fix"].description, SOURCE_DEFAULT
    )
    assert resolved["github.labels.review-follow-up.color"] == ResolvedValue(
        "5319E7", SOURCE_DEFAULT
    )


def test_workflow_stages_are_one_whole_list_entry(tmp_path: Path) -> None:
    """Requirement 1: the list's own path carries provenance; elements carry none."""
    resolved = _resolve_loaded(
        tmp_path,
        {
            "schema_version": 1,
            "workflows": {
                "prompt": {
                    "stages": [{"id": "author"}, {"id": "review"}],
                    "parallel_groups": [["review", "record"]],
                }
            },
        },
    )

    assert resolved["workflows.prompt.stages"] == ResolvedValue(
        [{"id": "author"}, {"id": "review"}], SOURCE_CONFIG
    )
    assert resolved["workflows.prompt.parallel_groups"] == ResolvedValue(
        [["review", "record"]], SOURCE_CONFIG
    )
    # No per-element and no per-stage-subfield entries: addressing is one path per list.
    assert not any("stages[" in path or "parallel_groups[" in path for path in resolved)
    assert "workflows.prompt.stages.id" not in resolved
    assert "workflows.prompt.stages.0.enabled" not in resolved
    # An undeclared sibling list is absent rather than an ``unset`` entry.
    undeclared = _resolve_loaded(
        tmp_path / "sibling",
        {"schema_version": 1, "workflows": {"prompt": {"stages": [{"id": "x"}]}}},
    )
    assert "workflows.prompt.stages" in undeclared
    assert "workflows.prompt.parallel_groups" not in undeclared


def test_declared_empty_lists_stay_config_rather_than_unset(tmp_path: Path) -> None:
    """An explicit ``stages: []`` is the config declaring an empty list (§3.5 disable-all)."""
    resolved = _resolve_loaded(
        tmp_path,
        {"schema_version": 1, "workflows": {"implement": {"stages": []}}},
    )

    assert resolved["workflows.implement.stages"] == ResolvedValue([], SOURCE_CONFIG)
    assert "workflows.implement.parallel_groups" not in resolved


def test_two_declared_workflows_all_resolve(tmp_path: Path) -> None:
    """A config with two or more workflows resolves without crashing.

    Regression test for the PR #68 review follow-up (finding F1): the resolver
    loop shadowed the ``declared`` TargetConfig parameter with a per-key
    boolean, so the second workflow's iteration raised ``AttributeError`` —
    the normative EXTRACTION.md §3.4 example declares both ``prompt`` and
    ``implement`` and could not resolve at all.
    """
    resolved = _resolve_loaded(
        tmp_path,
        {
            "schema_version": 1,
            "workflows": {
                "prompt": {"stages": [{"id": "author"}, {"id": "review"}]},
                "implement": {
                    "stages": [{"id": "implement"}, {"id": "test"}],
                    "parallel_groups": [["test", "architecture"]],
                },
            },
        },
    )

    assert resolved["workflows.prompt.stages"] == ResolvedValue(
        [{"id": "author"}, {"id": "review"}], SOURCE_CONFIG
    )
    assert resolved["workflows.implement.stages"] == ResolvedValue(
        [{"id": "implement"}, {"id": "test"}], SOURCE_CONFIG
    )
    assert resolved["workflows.implement.parallel_groups"] == ResolvedValue(
        [["test", "architecture"]], SOURCE_CONFIG
    )
    # The open-map rule holds for every workflow: an undeclared sibling list
    # stays absent rather than contributing an ``unset`` entry.
    assert "workflows.prompt.parallel_groups" not in resolved


def test_resolver_is_pure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No mutation of the input, no I/O, no aliased containers, stable across calls."""
    config_data = {
        "schema_version": 1,
        "max_revisions": 2,
        "repo": {"base_branch": "trunk", "branch_pattern": "{task}"},
        "workflows": {"prompt": {"stages": [{"id": "author"}]}},
        "github": {"labels": {"must-fix": {"color": "B60205", "description": "d"}}},
    }
    declared = _load(tmp_path, config_data)
    before_dict = copy.deepcopy(declared.to_dict())
    before_stages = copy.deepcopy(declared.workflows["prompt"].stages)

    def _no_io(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("resolve_config must not touch the filesystem")

    monkeypatch.setattr(pathlib.Path, "read_text", _no_io)
    monkeypatch.setattr(pathlib.Path, "write_text", _no_io)
    monkeypatch.setattr(pathlib.Path, "open", _no_io)
    first = resolve_config(declared, overrides=ConfigOverrides(max_revisions=9))
    second = resolve_config(declared, overrides=ConfigOverrides(max_revisions=9))

    assert first.to_dict() == second.to_dict()
    assert first is not second
    assert declared.to_dict() == before_dict
    assert declared.workflows["prompt"].stages == before_stages

    # Mutating a resolved container cannot corrupt the config or a later resolution.
    expected = copy.deepcopy(first.to_dict())
    first["workflows.prompt.stages"].value.clear()
    assert (
        resolve_config(declared, overrides=ConfigOverrides(max_revisions=9)).to_dict()
        == expected
    )
    assert declared.to_dict() == before_dict


def test_resolved_lists_are_fresh_containers(tmp_path: Path) -> None:
    declared = _load(
        tmp_path,
        {
            "schema_version": 1,
            "workflows": {"prompt": {"stages": [{"id": "author"}]}},
        },
    )

    first = resolve_config(declared)
    second = resolve_config(declared)

    first_value = first["workflows.prompt.stages"].value
    second_value = second["workflows.prompt.stages"].value
    assert first_value == second_value
    assert first_value is not second_value
    assert first_value is not declared.workflows["prompt"].stages
    assert first_value[0] is not declared.workflows["prompt"].stages[0]


def _imported_modules(source: str) -> set[str]:
    """Every module named by an ``import``/``from ... import`` statement in ``source``."""
    imported: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    return imported


def test_default_max_revisions_has_a_single_home() -> None:
    """Requirement 2: ``aidw/target_config.py`` defines it; ``prompt.py`` imports it.

    A second definition would let docs/specs/06-configuration.md §12's "default stays 3" drift, and the reverse
    import (``target_config -> workflows.prompt``) would be a cycle back into this module.
    """
    from aidw import target_config
    from aidw.workflows import prompt as prompt_workflow

    assert prompt_workflow.DEFAULT_MAX_REVISIONS is DEFAULT_MAX_REVISIONS
    assert "DEFAULT_MAX_REVISIONS =" not in inspect.getsource(prompt_workflow)
    assert not any(
        module.startswith("aidw.workflows")
        for module in _imported_modules(inspect.getsource(target_config))
    )


def _random_config(rng: random.Random) -> dict[str, Any]:
    """A random but loader-valid §3.4 config, for the seeded property run."""
    config: dict[str, Any] = {"schema_version": 1}
    if rng.random() < 0.6:
        config["max_revisions"] = rng.choice([1, 2, 3, 5, 9])
    if rng.random() < 0.5:
        config["repo"] = {
            "base_branch": rng.choice(["main", "trunk"]),
            "branch_pattern": rng.choice(["{phase}-{task}", "{task}"]),
        }
    if rng.random() < 0.5:
        config["paths"] = {
            "roadmap_dir": rng.choice(["docs/tasks", "tasks"]),
            "architecture_dir": "docs/architecture",
        }
    if rng.random() < 0.4:
        stage: dict[str, Any] = {
            "id": rng.choice(["author", "review", "implement"])
        }
        if rng.random() < 0.5:
            # S1.1: declared in non-canonical spellings so the sweep proves the loader's
            # normalisation (sorted, deduped, `./x`/`x/` folded) is idempotent.
            stage["when_paths"] = rng.sample(
                ["docs/x", "./docs/x", "docs/x/", "src/rules", "docs/y/z"],
                rng.randint(0, 3),
            )
        config["workflows"] = {
            rng.choice(["prompt", "implement"]): {"stages": [stage]}
        }
    if rng.random() < 0.4:
        config["github"] = {
            "labels": {
                rng.choice(["must-fix", "should-fix"]): {
                    "color": "B60205",
                    "description": "d",
                }
            }
        }
    return config


def test_provenance_precedence_property(tmp_path: Path) -> None:
    """Seeded property run over the three-source precedence (seed/numRuns pinned above).

    Invariants, for every generated config: an override always wins; a declared value is
    always ``config`` (even when it equals the default) and an absent one always
    ``default``; unset means ``value is None``; no resolved label is outside
    :data:`SOURCES`; resolution is idempotent and alias-free.
    """
    rng = random.Random(PROPERTY_SEED)

    for index in range(PROPERTY_RUNS):
        config_data = _random_config(rng)
        declared = _load(tmp_path / f"run-{index}", config_data)
        assert declared.issues == [], format_issues(declared.issues)
        declared_before = copy.deepcopy(declared.to_dict())

        plain = resolve_config(declared)
        overridden = resolve_config(
            declared, overrides=ConfigOverrides(max_revisions=11)
        )

        # Override dominance, independent of what the config declared.
        assert overridden["max_revisions"] == ResolvedValue(11, SOURCE_OVERRIDE)
        if "max_revisions" in config_data:
            assert plain["max_revisions"] == ResolvedValue(
                config_data["max_revisions"], SOURCE_CONFIG
            )
        else:
            assert plain["max_revisions"] == ResolvedValue(
                DEFAULT_MAX_REVISIONS, SOURCE_DEFAULT
            )

        # E3.4: the §3.4 ``repo:``/``paths:`` leaves always resolve — ``config`` when the
        # file declared them, ``default`` otherwise — and never fall back to *unset*.
        assert plain["repo.base_branch"].source == (
            SOURCE_CONFIG if "repo" in config_data else SOURCE_DEFAULT
        )
        assert plain["paths.roadmap_dir"].source == (
            SOURCE_CONFIG if "paths" in config_data else SOURCE_DEFAULT
        )

        for path, entry in plain.items():
            if entry.source is None:
                assert entry.value is None, path
                assert not entry.is_set
            else:
                assert entry.source in SOURCES, path
                assert entry.is_set
                # ``to_dict`` keeps the same two-key shape for every resolved leaf.
                assert set(entry.to_dict()) == {"value", "source"}

        # Idempotent and alias-free: mutating a result's containers changes nothing.
        expected = copy.deepcopy(plain.to_dict())
        for entry in plain.values():
            if isinstance(entry.value, list):
                entry.value.clear()
        assert resolve_config(declared).to_dict() == expected
        assert declared.to_dict() == declared_before


# --------------------------------------------------------------------------- #
# Version and compatibility refusal (E3.3, EXTRACTION.md §3.11, D10)
# --------------------------------------------------------------------------- #
#
# Hand-calculated vectors, one per behaviour path, plus a seeded property run. The check
# has exactly two independent refusals, so the interesting cases are the *combination*
# (both violated: two issues, never just the first), the boundaries (``None`` and ``0`` are
# not "newer"), and the failure paths that must not become tracebacks (an unparseable
# specifier, an unparseable toolkit version).

#: Pinned seed and run count for the seeded property test below (same convention as the
#: E3.2 property run: pytest only, no hypothesis, so a fixed sample and no shrinking).
COMPAT_PROPERTY_SEED = 3311
COMPAT_PROPERTY_RUNS = 64

#: The toolkit version the hand-calculated vectors use. Deliberately *not*
#: ``aidw.__version__``: the check must use the version it is handed, and pinning a
#: literal here is what makes a hardcoded ``"0.1.0"`` inside the module fail.
TOOLKIT_VERSION = "0.1.0"


def _compat(
    declaration: dict[str, Any] | None = None,
    *,
    toolkit_version: str = TOOLKIT_VERSION,
    tmp_path: Path | None = None,
) -> list[Any]:
    """Load ``declaration`` (through the real loader when a path is given) and check it."""
    if tmp_path is not None:
        declared = TargetConfig() if declaration is None else _load(tmp_path, declaration)
    else:
        declared = TargetConfig(**(declaration or {}))
    return check_compatibility(declared, toolkit_version=toolkit_version)


def _messages(issues: list[Any]) -> list[str]:
    return [issue.message for issue in issues]


def test_supported_schema_version_is_two() -> None:
    """C2.2: the toolkit understands schema version 2 (the `chains:` block's version)."""
    assert SUPPORTED_SCHEMA_VERSION == 2


def test_current_schema_version_with_no_pin_is_compatible(tmp_path: Path) -> None:
    """Requirement 2's happy path: ``schema_version: 1`` and no ``requires_toolkit``."""
    issues = _compat({"schema_version": 1}, tmp_path=tmp_path)

    assert issues == []


def test_satisfied_requires_toolkit_is_compatible(tmp_path: Path) -> None:
    """A pin the toolkit's own version satisfies is not a refusal (§3.4's ``>=1.0.0``)."""
    assert _compat(
        {"schema_version": 1, "requires_toolkit": ">=0.1.0"},
        toolkit_version="0.1.0",
        tmp_path=tmp_path,
    ) == []
    # PEP 440 semantics, not string semantics: "0.10.0" < "0.9.0" lexicographically.
    assert _compat(
        {"schema_version": 1, "requires_toolkit": ">=0.10.0"},
        toolkit_version="0.9.0",
    ) != []
    assert _compat(
        {"schema_version": 1, "requires_toolkit": ">=0.9.0"},
        toolkit_version="0.10.0",
    ) == []


def test_newer_schema_version_refuses_naming_field_value_and_supported(
    tmp_path: Path,
) -> None:
    """Refusal 1: a newer ``schema_version`` names the field, the value and the ceiling."""
    # C2.2: 3 is the first refused value now that ``SUPPORTED_SCHEMA_VERSION`` is 2.
    issues = _compat({"schema_version": 3}, tmp_path=tmp_path)

    assert len(issues) == 1
    issue = issues[0]
    assert issue.level == ERROR
    assert issue.source == "config.yaml"
    for token in ("schema_version", "3", str(SUPPORTED_SCHEMA_VERSION)):
        assert token in issue.message
    # Actionable remedy, both directions (§3.11 "refuses to run ... clear, actionable").
    assert "upgrade `aidt`" in issue.message
    assert "lower the config's `schema_version`" in issue.message
    assert "error: config.yaml:" in format_issues(issues)


def test_unsatisfied_requires_toolkit_refuses_naming_field_specifier_and_version(
    tmp_path: Path,
) -> None:
    """Refusal 2: an unsatisfied pin names the field, the pin and the toolkit version."""
    issues = _compat(
        {"schema_version": 1, "requires_toolkit": ">=1.0.0"}, tmp_path=tmp_path
    )

    assert len(issues) == 1
    issue = issues[0]
    assert issue.level == ERROR
    assert issue.source == "config.yaml"
    for token in ("requires_toolkit", ">=1.0.0", TOOLKIT_VERSION):
        assert token in issue.message
    assert "upgrade `aidt`" in issue.message
    assert "relax the pin" in issue.message


def test_upper_bound_pin_also_refuses() -> None:
    """The comparator is a PEP 440 specifier, not a "minimum version" special case."""
    issues = _compat(
        {"schema_version": 1, "requires_toolkit": "<=0.0.5"},
        toolkit_version="0.1.0",
    )

    assert len(issues) == 1
    assert "requires_toolkit" in issues[0].message
    assert "<=0.0.5" in issues[0].message


def test_both_refusals_are_independent_issues(tmp_path: Path) -> None:
    """Requirement 1: a config violating both reports two issues, not just the first."""
    issues = _compat(
        {"schema_version": 3, "requires_toolkit": ">=1.0.0"}, tmp_path=tmp_path
    )

    assert len(issues) == 2
    assert all(issue.level == ERROR for issue in issues)
    assert {issue.source for issue in issues} == {"config.yaml"}
    messages = _messages(issues)
    assert "schema_version" in messages[0]
    assert "requires_toolkit" in messages[1]


def test_invalid_requires_toolkit_specifier_is_an_issue_not_an_exception() -> None:
    """Requirement 3: ``SpecifierSet``'s ``InvalidSpecifier`` becomes an ERROR issue."""
    issues = _compat(
        {"schema_version": 1, "requires_toolkit": "banana"}, toolkit_version="0.1.0"
    )

    assert len(issues) == 1
    assert issues[0].level == ERROR
    for token in ("requires_toolkit", "banana", "not a valid version specifier"):
        assert token in issues[0].message


def test_invalid_toolkit_version_is_an_issue_not_an_exception() -> None:
    """A malformed toolkit version is the toolkit's bug, so it also fails closed."""
    issues = _compat(
        {"schema_version": 1, "requires_toolkit": ">=1.0.0"},
        toolkit_version="not-a-version",
    )

    assert len(issues) == 1
    assert issues[0].level == ERROR
    for token in ("requires_toolkit", "not-a-version"):
        assert token in issues[0].message


def test_missing_config_is_compatible() -> None:
    """§3.4: no ``aidw/`` folder is the valid defaults-only case, never a refusal."""
    assert check_compatibility(TargetConfig(), toolkit_version=TOOLKIT_VERSION) == []


def test_missing_config_file_loads_and_is_compatible(tmp_path: Path) -> None:
    """The same case through the real loader: no file => no issues, no refusal."""
    path = tmp_path / "target" / "aidw" / "config.yaml"
    declared = load_target_config(path)

    assert declared.source_path is None
    assert check_compatibility(declared, toolkit_version=TOOLKIT_VERSION) == []


@pytest.mark.parametrize("schema_version", [0, -1, SUPPORTED_SCHEMA_VERSION])
def test_older_or_current_schema_version_is_not_a_refusal(schema_version: int) -> None:
    """The boundary is ``>``, not ``state.py:load``'s ``!=``: older is not "newer"."""
    assert (
        check_compatibility(
            TargetConfig(schema_version=schema_version),
            toolkit_version=TOOLKIT_VERSION,
        )
        == []
    )


def test_compatibility_issue_source_follows_the_loader_name_convention() -> None:
    """The source is the config file's name, and the fallback when none was loaded."""
    # A code-built config (no ``source_path``) still names ``config.yaml``, the loader's
    # ``path.name`` for the canonical location.
    issues = check_compatibility(
        TargetConfig(schema_version=3), toolkit_version=TOOLKIT_VERSION
    )

    assert issues[0].source == CONFIG_FILENAME == "config.yaml"


def test_compatibility_issue_source_uses_the_declared_source_path(tmp_path: Path) -> None:
    # C2.2: 3, not 2, is the refused-newer value now that schema version 2 is supported.
    declared = _load(tmp_path, {"schema_version": 3})

    issues = check_compatibility(declared, toolkit_version=TOOLKIT_VERSION)

    assert declared.source_path is not None
    assert issues[0].source == declared.source_path.name


def test_check_compatibility_is_pure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No I/O, no input mutation, a fresh list, and stable across calls."""
    declared = _load(
        tmp_path,
        {
            "schema_version": 3,
            "requires_toolkit": ">=1.0.0",
            "repo": {"base_branch": "trunk"},
        },
    )
    before = copy.deepcopy(declared)
    before_dict = copy.deepcopy(declared.to_dict())

    def _no_io(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("check_compatibility must not touch the filesystem")

    monkeypatch.setattr(pathlib.Path, "read_text", _no_io)
    monkeypatch.setattr(pathlib.Path, "write_text", _no_io)
    monkeypatch.setattr(pathlib.Path, "open", _no_io)

    first = check_compatibility(declared, toolkit_version=TOOLKIT_VERSION)
    second = check_compatibility(declared, toolkit_version=TOOLKIT_VERSION)

    assert first == second
    assert first is not second
    assert declared == before
    assert declared.to_dict() == before_dict
    # The caller owns the list: mutating it cannot change a later result.
    first.clear()
    assert len(check_compatibility(declared, toolkit_version=TOOLKIT_VERSION)) == 2


def test_compatibility_check_is_imported_by_the_workflow_not_reverse() -> None:
    """Requirement 4 / trap: the workflow preflight imports the check, never the reverse.

    Since E4.3 the compatibility check runs inside
    :func:`aidw.target_config.resolve_workflow_config` — the one seam all five workflows use
    so their two config refusals cannot drift — and since 06-M1.4 that seam is reached once,
    through :func:`aidw.workflows.ladder.run_preflight`, which is what ``prompt.py``
    wires in. The direction is unchanged: a workflow imports ``target_config``, never the
    other way round.
    """
    from aidw import target_config
    from aidw.workflows import ladder as ladder_workflow
    from aidw.workflows import prompt as prompt_workflow

    assert (
        ladder_workflow.resolve_workflow_config
        is target_config.resolve_workflow_config
    )
    assert prompt_workflow.run_preflight is ladder_workflow.run_preflight
    assert not any(
        module.startswith("aidw.workflows")
        for module in _imported_modules(inspect.getsource(target_config))
    )


def _random_compat_case(rng: random.Random) -> tuple[dict[str, Any], str]:
    """A random (declaration, toolkit_version) pair, valid or intentionally broken."""
    declaration: dict[str, Any] = {}
    schema_version = rng.choice([None, -1, 0, 1, 2, 3, 99])
    if schema_version is not None:
        declaration["schema_version"] = schema_version
    requires_toolkit = rng.choice(
        [None, "", ">=1.0.0", "<=0.0.5", ">=0.1.0", "==0.1.0", "~=0.1", "!=0.1.0", "banana"]
    )
    if requires_toolkit is not None:
        declaration["requires_toolkit"] = requires_toolkit
    toolkit_version = rng.choice(
        ["0.1.0", "0.2.0", "1.0.0", "1.0.0rc1", "2.5.0", "not-a-version"]
    )
    return declaration, toolkit_version


def test_compatibility_refusal_property() -> None:
    """Seeded property run (seed/numRuns pinned above) over both independent refusals.

    Invariants for every generated case: no exception; the result is a fresh list holding
    only ERROR issues; there is exactly one issue per violated rule, in
    ``schema_version``-then-``requires_toolkit`` order, and none otherwise; each message
    names its own field; and the input config is not mutated.
    """
    rng = random.Random(COMPAT_PROPERTY_SEED)

    for _ in range(COMPAT_PROPERTY_RUNS):
        declaration, toolkit_version = _random_compat_case(rng)
        declared = TargetConfig(**declaration)
        before = copy.deepcopy(declared)

        issues = check_compatibility(declared, toolkit_version=toolkit_version)

        schema_refused = (
            declared.schema_version is not None
            and declared.schema_version > SUPPORTED_SCHEMA_VERSION
        )
        requires_refused = False
        if declared.requires_toolkit is not None:
            try:
                requirement = SpecifierSet(declared.requires_toolkit)
                version = Version(toolkit_version)
            except (InvalidSpecifier, InvalidVersion):
                requires_refused = True
            else:
                requires_refused = version not in requirement

        assert len(issues) == int(schema_refused) + int(requires_refused)
        assert all(issue.level == ERROR for issue in issues)
        assert all(issue.source == CONFIG_FILENAME for issue in issues)
        if schema_refused:
            assert "schema_version" in issues[0].message
        if requires_refused:
            assert "requires_toolkit" in issues[-1].message
        assert declared == before
        assert issues is not check_compatibility(
            declared, toolkit_version=toolkit_version
        )


# --------------------------------------------------------------------------- #
# C2.2: schema version 2 and the `chains:` gate (docs/specs/08-decisions.md §17 Z36, contract §2.2)
# --------------------------------------------------------------------------- #
#
# The gate has three edges, each pinned below by a hand-calculated vector: below the
# supported version (one loader ERROR naming the key and both versions), at it (loads),
# and above it (the pre-existing `>` compatibility refusal only, never doubled with a
# chains error). Declared-ness is **key presence**, so a bare `chains:` is a declaration
# of YAML `null` and round-trips as `"chains": None`.

CHAINS_VALUE: dict[str, Any] = {"task-to-pr": {"steps": [{"id": "implement"}]}}


def _chains_errors(config: TargetConfig) -> list[Issue]:
    return [
        issue
        for issue in config.issues
        if issue.level == ERROR and "`chains`" in issue.message
    ]


def test_v1_declaring_chains_is_refused_with_one_error_naming_key_and_versions(
    tmp_path: Path,
) -> None:
    """C2.2 req 3: a v1 file declaring `chains:` yields exactly one loader ERROR."""
    config = _load(tmp_path, {"schema_version": 1, "chains": CHAINS_VALUE})

    errors = [issue for issue in config.issues if issue.level == ERROR]
    assert len(errors) == 1
    message = errors[0].message
    for token in ("chains", "1", str(SUPPORTED_SCHEMA_VERSION)):
        assert token in message
    assert errors[0].source == "config.yaml"
    assert all(isinstance(issue, Issue) for issue in config.issues)
    assert "error: config.yaml:" in format_issues(errors)
    # The D10 verdict is a different question and does not also refuse it: the version is
    # older, not newer (E8.3's split keeps `compat status` OK for this file).
    assert check_compatibility(config, toolkit_version=TOOLKIT_VERSION) == []
    # The declared value is carried, not shape-validated: C3.1 owns the block shape.
    assert config.chains == CHAINS_VALUE


def test_v1_without_chains_loads_and_resolves_exactly_as_before(tmp_path: Path) -> None:
    """C2.2 Done-when: a v1 file *without* `chains:` is untouched by the bump."""
    config = _load(tmp_path, {"schema_version": 1})

    assert config.issues == []
    assert config.chains is None
    assert config.to_dict() == {"schema_version": 1}
    assert check_compatibility(config, toolkit_version=TOOLKIT_VERSION) == []
    # Byte-identical resolution: a code-built v1 config resolves the same leaves.
    assert (
        resolve_config(config).to_dict()
        == resolve_config(TargetConfig(schema_version=1)).to_dict()
    )


def test_v1_bare_chains_counts_as_declared_and_is_refused(tmp_path: Path) -> None:
    """C2.2 req 2/3: a bare `chains:` is YAML null and still declares the key."""
    path = _write_text(tmp_path, "schema_version: 1\nchains:\n")

    config = load_target_config(path)

    assert config.chains is None
    errors = [issue for issue in config.issues if issue.level == ERROR]
    assert len(errors) == 1
    for token in ("chains", "1", str(SUPPORTED_SCHEMA_VERSION)):
        assert token in errors[0].message


def test_v2_declaring_chains_loads_and_round_trips_the_value_verbatim(
    tmp_path: Path,
) -> None:
    """C2.2 req 2: v2 + `chains:` loads clean and survives the YAML round-trip."""
    declaration = {"schema_version": 2, "chains": CHAINS_VALUE}

    config = _load(tmp_path, declaration)

    assert config.issues == []
    assert config.chains == CHAINS_VALUE
    assert config.to_dict() == declaration
    # A reload of the dumped data is byte-identical: the block is carried, never
    # re-encoded (E3.1's lossless round-trip).
    reloaded = _load(tmp_path / "round-trip", config.to_dict())
    assert reloaded.issues == []
    assert reloaded.to_dict() == declaration
    # `to_dict` returns a fresh container: mutating it cannot corrupt the loaded config.
    dumped = config.to_dict()
    dumped["chains"]["task-to-pr"]["steps"].clear()
    assert config.chains == CHAINS_VALUE


def test_v2_bare_chains_round_trips_as_null(tmp_path: Path) -> None:
    """C2.2 req 2: declared-ness is key presence, so `chains:` emits `"chains": None`."""
    path = _write_text(tmp_path, "schema_version: 2\nchains:\n")

    config = load_target_config(path)

    assert config.issues == []
    assert config.chains is None
    assert config.to_dict() == {"schema_version": 2, "chains": None}
    reloaded = _load(tmp_path / "round-trip", config.to_dict())
    assert reloaded.issues == []
    assert reloaded.to_dict() == {"schema_version": 2, "chains": None}


def test_v2_without_chains_loads_and_carries_no_chains(tmp_path: Path) -> None:
    """The other v2 happy path: no declaration, no injected `chains` key."""
    config = _load(tmp_path, {"schema_version": 2})

    assert config.issues == []
    assert config.chains is None
    assert config.to_dict() == {"schema_version": 2}
    assert check_compatibility(config, toolkit_version=TOOLKIT_VERSION) == []


@pytest.mark.parametrize(
    "declaration",
    [
        pytest.param({"schema_version": 3}, id="v3"),
        pytest.param(
            {"schema_version": 3, "chains": CHAINS_VALUE}, id="v3-with-chains"
        ),
    ],
)
def test_v3_is_refused_only_by_the_greater_than_compatibility_check(
    tmp_path: Path, declaration: dict[str, Any]
) -> None:
    """C2.2 req 3 boundary: `< 2`, not `!= 2` — v3 + chains is never doubled."""
    config = _load(tmp_path, declaration)

    # The loader's chains gate does not fire above the supported version.
    assert config.issues == []
    assert config.to_dict() == declaration
    issues = check_compatibility(config, toolkit_version=TOOLKIT_VERSION)
    assert len(issues) == 1
    assert "is newer than this toolkit understands" in issues[0].message
    assert "`chains`" not in issues[0].message


def test_configless_and_code_built_configs_carry_no_chains_and_are_compatible(
    tmp_path: Path,
) -> None:
    """§3.4: no config file / `TargetConfig()` is the valid defaults case, no issues."""
    declared = load_target_config(tmp_path / "target" / "aidw" / "config.yaml")

    assert declared.issues == []
    assert declared.chains is None
    assert declared.to_dict() == {}
    assert check_compatibility(TargetConfig(), toolkit_version=TOOLKIT_VERSION) == []


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(7, id="int"),
        pytest.param("nope", id="str"),
        pytest.param([1], id="list"),
    ],
)
def test_v2_carries_the_chain_block_verbatim_without_shape_validation(
    tmp_path: Path, value: Any
) -> None:
    """C2.2 req 2: no shape validation — C3.1 owns the block, so any value loads at v2."""
    config = _load(tmp_path, {"schema_version": 2, "chains": value})

    assert config.issues == []
    assert config.chains == value
    assert config.to_dict() == {"schema_version": 2, "chains": value}


def test_declared_chains_never_reaches_the_resolved_config_or_config_hash(
    tmp_path: Path,
) -> None:
    """C2.2 trap: `chains` is declared-only, so resolution and `config_hash` do not move."""
    plain = _load(tmp_path / "plain", {"schema_version": 2})
    with_chains = _load(
        tmp_path / "with-chains", {"schema_version": 2, "chains": CHAINS_VALUE}
    )

    assert resolve_config(with_chains).to_dict() == resolve_config(plain).to_dict()
    assert config_identity(resolve_config(with_chains)) == config_identity(
        resolve_config(plain)
    )
    assert all(not path.startswith("chains") for path in resolve_config(with_chains))


def test_the_chains_gate_refusal_is_an_issue_not_an_exception_and_is_stable(
    tmp_path: Path,
) -> None:
    """Fail-closed/purity: the gate returns ERROR issues and never raises or drifts."""
    path = _write_text(tmp_path, "schema_version: 1\nchains: {}\n")

    first = load_target_config(path)
    second = load_target_config(path)

    assert [issue.message for issue in first.issues] == [
        issue.message for issue in second.issues
    ]
    assert all(isinstance(issue, Issue) for issue in first.issues)
    assert all(issue.level == ERROR for issue in first.issues)


#: Pinned seed and run count for C2.2's seeded property run (pytest only, no
#: `hypothesis`: a fixed, reproducible sample with no shrinking — the repo's convention).
CHAINS_PROPERTY_SEED = 2262
CHAINS_PROPERTY_RUNS = 48

#: Chain block samples, `None` included: the null case is a declaration, and the
#: wrong-typed samples prove the loader validates no shape (C3.1's).
_CHAINS_BLOCK_SAMPLES: tuple[Any, ...] = (
    None,
    {},
    {"task-to-pr": {"steps": []}},
    7,
    ["a"],
)


def _random_chains_case(rng: random.Random) -> dict[str, Any]:
    """One generated declaration: an optional version and an optional `chains:` key."""
    declaration: dict[str, Any] = {}
    schema_version = rng.choice([None, -1, 0, 1, 2, 3, 99])
    if schema_version is not None:
        declaration["schema_version"] = schema_version
    if rng.random() < 0.5:
        declaration["chains"] = copy.deepcopy(rng.choice(_CHAINS_BLOCK_SAMPLES))
    return declaration


def test_chains_schema_version_gate_property(tmp_path: Path) -> None:
    """Seeded property run (seed/numRuns pinned above) over generated configs.

    Invariants for every sample: the loader's chains gate fires **exactly** when `chains`
    is declared *and* the declared version is below ``SUPPORTED_SCHEMA_VERSION`` (a
    missing version keeps only its own missing-key refusal); the compatibility refusal
    fires exactly when the version is above it; the two never fire together for one
    version; a declared block round-trips verbatim while an absent key is never injected;
    the input is unmutated; and a second load agrees with the first.
    """
    rng = random.Random(CHAINS_PROPERTY_SEED)

    for index in range(CHAINS_PROPERTY_RUNS):
        declaration = _random_chains_case(rng)
        before = copy.deepcopy(declaration)
        case_dir = tmp_path / f"case-{index}"

        declared = _load(case_dir, declaration)

        version = declaration.get("schema_version")
        version_is_int = isinstance(version, int) and not isinstance(version, bool)
        expects_gate = (
            "chains" in declaration
            and version_is_int
            and version < SUPPORTED_SCHEMA_VERSION
        )
        chain_errors = _chains_errors(declared)
        assert len(chain_errors) == int(expects_gate), declaration

        compat = check_compatibility(declared, toolkit_version=TOOLKIT_VERSION)
        expects_compat = version_is_int and version > SUPPORTED_SCHEMA_VERSION
        assert len(compat) == int(expects_compat), declaration
        # Disjoint: one declared version can never produce both refusals.
        assert not (chain_errors and compat), declaration

        dumped = declared.to_dict()
        assert ("chains" in dumped) is ("chains" in declaration)
        if "chains" in declaration:
            assert dumped["chains"] == declaration["chains"]

        assert declaration == before
        again = _load(case_dir / "again", declaration)
        assert _messages(again.issues) == _messages(declared.issues)


def test_json_schema_chains_property_is_permissive_until_c3_1() -> None:
    """C3.1 re-baselines C2.2's permissive `chains` node to the tightened block shape.

    The name records the handoff the pin was written for (Z38: the loader carries the
    declared value verbatim, so C2.2 could only describe `chains` as an open object).
    07-C3.1 owns the block shape in :mod:`aidw.chain_registry` and this test now asserts
    the *fixed* node against that module's own closed sets — so the machine-readable
    contract and the validator cannot drift apart.

    The one open map left in the block is the chain **name** itself (repo-defined); every
    object below it is `additionalProperties: false`, including the chain, its inputs, a
    precondition entry, the `script` mapping and each of the three step types.
    """
    schema = _load_schema()
    top = _schema_node(schema, "")

    assert "chains" in top["properties"]
    node = top["properties"]["chains"]
    assert node["type"] == "object"
    assert node["additionalProperties"] == {"$ref": "#/$defs/chain"}
    # The map is keyed by chain name; it declares no fixed keys of its own.
    assert "properties" not in node
    # C3.1's own handover is stated in the node, with the contract it implements.
    assert "C3.1" in node["description"]
    assert "docs/specs/chain-contract.md" in node["description"]
    # The top-level fixed object is unchanged by the tightening.
    assert top["additionalProperties"] is False

    # The chain: exactly `inputs` and `steps` (contract §3, §4.1).
    chain = _schema_node(schema, "chains/*")
    assert chain["type"] == "object"
    assert chain["additionalProperties"] is False
    assert set(chain["properties"]) == set(CHAIN_KEYS)

    # Inputs: `type` required from the closed four, `default` type-checked against it.
    chain_input = _schema_node(schema, "chains/*/inputs/*")
    assert chain_input["type"] == "object"
    assert chain_input["additionalProperties"] is False
    assert chain_input["required"] == ["type"]
    assert set(chain_input["properties"]) == {"type", "default"}
    assert chain_input["properties"]["type"]["enum"] == list(INPUT_TYPES)
    assert {
        branch["if"]["properties"]["type"]["const"]: branch["then"]["properties"][
            "default"
        ]["type"]
        for branch in chain_input["allOf"]
    } == {"string": "string", "int": "integer", "bool": "boolean", "path": "string"}

    # Steps: `oneOf` the three hardcoded types, each closed to its own allowlist.
    steps = _schema_node(schema, "chains/*/steps[]")
    assert [ref["$ref"] for ref in steps["oneOf"]] == [
        "#/$defs/workflowStep",
        "#/$defs/gateStep",
        "#/$defs/scriptStep",
    ]
    for step_type, def_name in (
        ("workflow", "workflowStep"),
        ("gate", "gateStep"),
        ("script", "scriptStep"),
    ):
        step = _resolve_ref(schema, {"$ref": f"#/$defs/{def_name}"})
        assert step["type"] == "object"
        assert step["additionalProperties"] is False, step_type
        assert set(step["properties"]) == set(STEP_KEYS[step_type]), step_type
        assert set(step["required"]) == {"id", step_type}, step_type

    workflow_step = _resolve_ref(schema, {"$ref": "#/$defs/workflowStep"})
    assert workflow_step["properties"]["gates"]["propertyNames"]["enum"] == list(
        GATE_NAMES
    )
    # §7.1: a `gate` step's name is the chain's own free-form checkpoint, never an enum.
    gate_step = _resolve_ref(schema, {"$ref": "#/$defs/gateStep"})
    assert "enum" not in gate_step["properties"]["gate"]

    # The script step's inner mapping (§3.3).
    script = _resolve_ref(schema, {"$ref": "#/$defs/script"})
    assert script["type"] == "object"
    assert script["additionalProperties"] is False
    assert set(script["properties"]) == set(SCRIPT_KEYS)
    assert script["required"] == ["run", "cwd"]
    assert script["properties"]["run"]["items"] == {"type": "string"}
    assert script["properties"]["run"]["minItems"] == 1
    assert script["properties"]["cwd"]["enum"] == list(SCRIPT_CWDS)
    env = script["properties"]["env"]
    assert env["additionalProperties"] == {"type": "string"}
    assert env["propertyNames"]["not"]["enum"] == list(SCRIPT_ENV_RESERVED)
    # C5.2 owns the fail-closed artifact shape: non-empty relative paths with no `..`
    # component, matching the loader's exact Z57 (b) pattern. Both sides pin the same
    # constant, so the validator and the machine-readable contract cannot drift.
    artifacts = script["properties"]["artifacts"]
    assert artifacts["type"] == "object"
    assert artifacts["additionalProperties"] == {
        "type": "string",
        "minLength": 1,
        "pattern": ARTIFACT_PATH_PATTERN,
    }

    # Preconditions (§6): one required `token`, an optional closed `on_unmet`.
    requires = _resolve_ref(schema, {"$ref": "#/$defs/requires"})
    assert requires["type"] == "array"
    entry = requires["items"]
    assert entry["additionalProperties"] is False
    assert set(entry["properties"]) == set(REQUIRES_KEYS)
    assert entry["required"] == ["token"]
    assert entry["properties"]["on_unmet"]["enum"] == list(ON_UNMET)


# --------------------------------------------------------------------------- #
# 07-C3.4: `allow_unattended_gates`, the second v2-only top-level key
# (docs/specs/08-decisions.md §17 Z47, docs/specs/chain-contract.md §7.3)
# --------------------------------------------------------------------------- #
#
# The same three gate edges as C2.2's `chains:` — below / at / above
# `SUPPORTED_SCHEMA_VERSION` — plus the value contract the flag has and `chains:` does not
# need: it carries a **boolean**, so a string, an int and a bare key (YAML null) are each
# one wrong-type ERROR, the stored value is `None` on refusal (`False` must keep meaning
# "declared false", because C5.3 reads this field to decide whether a protected-gate
# `approve` is licensed), and `to_dict` re-emits the key only when a bool was stored.

FLAG = "allow_unattended_gates"


def _flag_errors(config: TargetConfig) -> list[Issue]:
    return [
        issue
        for issue in config.issues
        if issue.level == ERROR and f"`{FLAG}`" in issue.message
    ]


def test_v1_declaring_the_flag_is_refused_with_one_error_naming_key_and_versions(
    tmp_path: Path,
) -> None:
    """Z47: the flag reuses the `chains:` v2 gate — one error, key and both versions."""
    config = _load(tmp_path, {"schema_version": 1, FLAG: True})

    errors = [issue for issue in config.issues if issue.level == ERROR]
    assert len(errors) == 1
    message = errors[0].message
    for token in (FLAG, "1", str(SUPPORTED_SCHEMA_VERSION)):
        assert token in message
    assert errors[0].source == CONFIG_FILENAME
    assert "error: config.yaml:" in format_issues(errors)
    # Declared-only carries the value even when the version refuses it (C2.2's shape).
    assert config.allow_unattended_gates is True
    # The D10 verdict is a different question: the version is older, not newer.
    assert check_compatibility(config, toolkit_version=TOOLKIT_VERSION) == []


def test_v2_declaring_the_flag_round_trips_the_bool(tmp_path: Path) -> None:
    """Z47: v2 accepts `true` and `false`; each survives `to_dict` and a reload."""
    for value in (True, False):
        declaration = {"schema_version": 2, FLAG: value}

        config = _load(tmp_path / str(value), declaration)

        assert config.issues == []
        assert config.allow_unattended_gates is value
        assert config.to_dict() == declaration
        reloaded = _load(tmp_path / f"{value}-again", config.to_dict())
        assert reloaded.issues == []
        assert reloaded.to_dict() == declaration


def test_v2_without_the_flag_is_declared_only_and_absent(tmp_path: Path) -> None:
    """Z47: absent is `None`, and `to_dict` never injects a default."""
    config = _load(tmp_path, {"schema_version": 2})

    assert config.issues == []
    assert config.allow_unattended_gates is None
    assert config.to_dict() == {"schema_version": 2}


def test_v3_with_the_flag_is_refused_only_by_the_greater_than_check(
    tmp_path: Path,
) -> None:
    """Z47 boundary: `< 2`, not `!= 2` — a v3 file is the D10 refusal alone."""
    declaration = {"schema_version": 3, FLAG: True}

    config = _load(tmp_path, declaration)

    assert config.issues == []
    assert config.to_dict() == declaration
    issues = check_compatibility(config, toolkit_version=TOOLKIT_VERSION)
    assert len(issues) == 1
    assert "is newer than this toolkit understands" in issues[0].message
    assert FLAG not in issues[0].message


@pytest.mark.parametrize(
    ("text", "type_name"),
    [
        pytest.param("schema_version: 2\nallow_unattended_gates: 'yes'\n", "str", id="str"),
        pytest.param("schema_version: 2\nallow_unattended_gates: 1\n", "int", id="int-1"),
        pytest.param("schema_version: 2\nallow_unattended_gates: 0\n", "int", id="int-0"),
        # A bare key parses to YAML `null`: unlike `chains:`, this key stores a bool, so
        # the `_read_bool` precedent refuses it rather than treating it as absent.
        pytest.param("schema_version: 2\nallow_unattended_gates:\n", "null", id="null"),
    ],
)
def test_a_non_boolean_flag_is_one_error_storing_none_and_emitting_nothing(
    tmp_path: Path, text: str, type_name: str
) -> None:
    """Z47 req 1: the standard wrong-type contract, refused *and* not re-emitted."""
    config = load_target_config(_write_text(tmp_path, text))

    errors = [issue for issue in config.issues if issue.level == ERROR]
    assert len(errors) == 1
    assert errors[0].message == f"`{FLAG}` must be a boolean, got {type_name}"
    assert errors[0].source == CONFIG_FILENAME
    # Refused and declared-false are different states: a stored `False` would license
    # nothing but would tell C5.3 the repo declared it, so refusal stores `None`.
    assert config.allow_unattended_gates is None
    assert config.to_dict() == {"schema_version": 2}
    assert FLAG not in config.to_dict()


def test_declared_flag_never_reaches_the_resolved_config_or_config_hash(
    tmp_path: Path,
) -> None:
    """Z47: declared-only, so resolution and `config_hash` do not move."""
    plain = _load(tmp_path / "plain", {"schema_version": 2})
    with_flag = _load(tmp_path / "with-flag", {"schema_version": 2, FLAG: True})

    assert resolve_config(with_flag).to_dict() == resolve_config(plain).to_dict()
    assert config_identity(resolve_config(with_flag)) == config_identity(
        resolve_config(plain)
    )
    assert all(not path.startswith(FLAG) for path in resolve_config(with_flag))


def test_the_flag_version_gate_refusal_is_an_issue_not_an_exception_and_is_stable(
    tmp_path: Path,
) -> None:
    """Fail-closed/purity: ERROR issues, never a raise, and a second load agrees."""
    path = _write_text(tmp_path, "schema_version: 1\nallow_unattended_gates: true\n")

    first = load_target_config(path)
    second = load_target_config(path)

    assert [issue.message for issue in first.issues] == [
        issue.message for issue in second.issues
    ]
    assert all(isinstance(issue, Issue) for issue in first.issues)
    assert all(issue.level == ERROR for issue in first.issues)


#: Pinned seed and run count for 07-C3.4's seeded property run (pytest only, no
#: `hypothesis` — the repo's convention: a fixed, reproducible sample, no shrinking).
FLAG_PROPERTY_SEED = 4734
FLAG_PROPERTY_RUNS = 48

#: Declared-value samples: the four accepted/rejected shapes plus "absent".
_FLAG_VALUE_SAMPLES: tuple[Any, ...] = (True, False, "true", 1, 0, None)


def _random_flag_case(rng: random.Random) -> dict[str, Any]:
    """One generated declaration: an optional version and an optional flag value."""
    declaration: dict[str, Any] = {}
    schema_version = rng.choice([None, -1, 0, 1, 2, 3, 99])
    if schema_version is not None:
        declaration["schema_version"] = schema_version
    if rng.random() < 0.6:
        declaration[FLAG] = rng.choice(_FLAG_VALUE_SAMPLES)
    return declaration


def test_allow_unattended_gates_gate_property(tmp_path: Path) -> None:
    """Seeded property run (seed/numRuns pinned above) over generated declarations.

    Invariants for every sample: the version-gate refusal fires exactly when the flag is
    declared and the declared version is below ``SUPPORTED_SCHEMA_VERSION``; the
    wrong-type refusal fires exactly when it is declared and not a ``bool``; the stored
    field is the declared bool when one was declared and ``None`` otherwise (absent *and*
    refused collapse to ``None``); ``to_dict`` carries the key exactly when a bool was
    stored; the compatibility refusal fires exactly when the version is above the
    supported one and never repeats the flag's own message; the input is unmutated; and a
    second load agrees with the first.
    """
    rng = random.Random(FLAG_PROPERTY_SEED)

    for index in range(FLAG_PROPERTY_RUNS):
        declaration = _random_flag_case(rng)
        before = copy.deepcopy(declaration)
        case_dir = tmp_path / f"case-{index}"

        declared = _load(case_dir, declaration)

        version = declaration.get("schema_version")
        version_is_int = isinstance(version, int) and not isinstance(version, bool)
        value = declaration.get(FLAG, "absent")
        declared_flag = FLAG in declaration
        value_is_bool = isinstance(value, bool)

        expects_version_gate = (
            declared_flag
            and version_is_int
            and version < SUPPORTED_SCHEMA_VERSION
        )
        expects_type_gate = declared_flag and not value_is_bool
        messages = _messages(_flag_errors(declared))
        version_messages = [m for m in messages if "requires `schema_version`" in m]
        type_messages = [m for m in messages if "must be a boolean" in m]
        assert len(version_messages) == int(expects_version_gate), declaration
        assert len(type_messages) == int(expects_type_gate), declaration

        assert declared.allow_unattended_gates is (
            value if declared_flag and value_is_bool else None
        )
        dumped = declared.to_dict()
        assert (FLAG in dumped) is (declared_flag and value_is_bool)
        if FLAG in dumped:
            assert dumped[FLAG] is value

        compat = check_compatibility(declared, toolkit_version=TOOLKIT_VERSION)
        expects_compat = version_is_int and version > SUPPORTED_SCHEMA_VERSION
        assert len(compat) == int(expects_compat), declaration
        assert all(FLAG not in issue.message for issue in compat)

        assert declaration == before
        again = _load(case_dir / "again", declaration)
        assert _messages(again.issues) == _messages(declared.issues)


# --------------------------------------------------------------------------- #
# Path classification, read-path validation and write-target creation (E3.7,
# EXTRACTION.md §3.4 "Configured read-paths must exist", D17/R7)
# --------------------------------------------------------------------------- #
#
# The classification is the whole point: a read-path must exist when a *config or a
# default* names it (so a config-less repo is validated against the Mythical Forge
# defaults too), a write-target may be absent and is created only for an enabled stage,
# and ``roadmap_glob`` is a pattern that is never stat'd. Hand-calculated vectors below,
# one per behaviour path, plus a seeded property run over arbitrary
# present/absent combinations.

PATH_PROPERTY_SEED = 3711
PATH_PROPERTY_RUNS = 64

#: ``paths:`` fields that are neither read-paths nor write-targets (a pattern).
PATTERN_FIELDS = ("roadmap_glob",)

#: A field-specific nonexistent value per read-path, so an error message that named the
#: wrong field would be caught by the parametrised vector rather than only by its count.
MISSING_READ_PATH_VALUES = {
    "build_results_template": "docs/implementation-results/MISSING.md",
    "roadmap_dir": "docs/missing-roadmap",
    "implementation_results_dir": "docs/missing-results",
    "agent_configs_dir": "aidw/missing-agent-configs",
}

#: The read-paths whose *toolkit default* is a real value. ``agent_configs_dir`` has no
#: default (unset = use the toolkit's own ``agent-configs/``), so the present/absent
#: property generator only covers the defaulted ones; the declared case is the vector above.
DEFAULTED_READ_PATHS = tuple(
    field for field in READ_PATHS if getattr(TOOLKIT_DEFAULTS.paths, field) is not None
)


def _make_read_paths_exist(root: Path) -> None:
    """Create every §3.4 read-path under ``root`` (the D17 layout)."""
    for rel in (
        "docs/tasks",
        "docs/implementation-results",
    ):
        (root / rel).mkdir(parents=True, exist_ok=True)
    (root / "docs" / "implementation-results" / "TEMPLATE.md").write_text(
        "# t\n", encoding="utf-8"
    )


def _resolved_for(tmp_path: Path, config: dict[str, Any] | None = None) -> ResolvedConfig:
    """Resolve a declared config (or a config-less one) without touching a real tree."""
    declared = (
        _load(tmp_path, config) if config is not None else TargetConfig()
    )
    assert declared.issues == [], format_issues(declared.issues)
    return resolve_config(declared)


def test_path_classification_is_the_roadmap_read_paths_and_the_architecture_write_target() -> (
    None
):
    """E3.7's classification plus E4.6's override dir: five read-paths, one write-target.

    ``agent_configs_dir`` is a read-path but has **no default**, so it is only validated
    when a repo names it (an unset leaf is skipped, never stat'd).
    """
    assert READ_PATHS == (
        "build_results_template",
        "roadmap_dir",
        "implementation_results_dir",
        "agent_configs_dir",
    )
    assert DEFAULTED_READ_PATHS == (
        "build_results_template",
        "roadmap_dir",
        "implementation_results_dir",
    )
    assert getattr(TOOLKIT_DEFAULTS.paths, "agent_configs_dir") is None
    assert WRITE_TARGETS == {"architecture_dir": "architecture"}
    # Every classified field is a real §3.4 path field, and the two sets are disjoint.
    assert set(READ_PATHS) | set(WRITE_TARGETS) <= PATHS_CONFIG_KEYS
    assert not set(READ_PATHS) & set(WRITE_TARGETS)
    # ``roadmap_glob`` is a glob pattern, not a path: validating it would stat a pattern.
    for field in PATTERN_FIELDS:
        assert field not in READ_PATHS
        assert field not in WRITE_TARGETS
    # G1.3's optional spec directory is the opposite case (a path, but legitimately
    # absent): in neither mapping, so `validate_paths`/`ensure_write_targets` skip it.
    assert "specs_dir" in PATHS_CONFIG_KEYS
    assert "specs_dir" not in READ_PATHS
    assert "specs_dir" not in WRITE_TARGETS
    assert getattr(TOOLKIT_DEFAULTS.paths, "specs_dir") is None


def test_declared_read_path_that_does_not_exist_is_one_error_naming_field_and_path(
    tmp_path: Path,
) -> None:
    """§3.4: a nonexistent read-path is an ERROR naming the field *and* the path."""
    root = tmp_path / "target"
    _make_read_paths_exist(root)
    present = {"schema_version": 1, "paths": {"roadmap_dir": "docs/tasks"}}

    for field, value in MISSING_READ_PATH_VALUES.items():
        corrupted = {"schema_version": 1, "paths": {field: value}}
        issues = validate_paths(_resolved_for(tmp_path, corrupted), root)
        assert len(issues) == 1, (field, format_issues(issues))
        issue = issues[0]
        assert issue.level == ERROR
        assert f"`paths.{field}`" in issue.message
        assert str(root / value) in issue.message
        assert issue.source == CONFIG_FILENAME
        # The provenance is named too, so the operator knows the *config* named it.
        assert "source: config" in issue.message

    # A valid ``paths:`` override (= the default here) produces nothing.
    assert validate_paths(_resolved_for(tmp_path, present), root) == []


def test_default_sourced_read_paths_are_validated_not_skipped(tmp_path: Path) -> None:
    """D17/R7: a config-less repo is validated against the defaults, fail closed.

    ``docs/implementation-results/TEMPLATE.md`` and the two directories are created and
    only ``docs/tasks`` is missing, so exactly one issue arises — for the default-sourced
    ``paths.roadmap_dir``.
    """
    root = tmp_path / "target"
    _make_read_paths_exist(root)
    (root / "docs" / "tasks").rmdir()

    # No config file at all: ``source_path is None`` and no loader issues.
    declared = load_target_config(root / "aidw" / "config.yaml")
    assert declared.source_path is None
    assert declared.issues == []
    resolved = resolve_config(declared)
    assert resolved["paths.roadmap_dir"].source == SOURCE_DEFAULT

    issues = validate_paths(resolved, root)

    assert len(issues) == 1, format_issues(issues)
    assert "`paths.roadmap_dir`" in issues[0].message
    assert str(root / "docs" / "tasks") in issues[0].message
    assert "source: default" in issues[0].message


def test_every_read_path_resolves_with_no_issues_when_present(tmp_path: Path) -> None:
    """All four present (the toolkit's own layout) → no issues, no error."""
    root = tmp_path / "target"
    _make_read_paths_exist(root)

    assert validate_paths(resolve_config(TargetConfig()), root) == []


def test_roadmap_glob_is_a_pattern_and_is_never_existence_checked(tmp_path: Path) -> None:
    """A glob that matches nothing is not a missing path (``[0-9]* - *.md``)."""
    root = tmp_path / "target"
    _make_read_paths_exist(root)
    config = {
        "schema_version": 1,
        "paths": {"roadmap_glob": "nowhere/[0-9]* - *.md", "roadmap_dir": "docs/tasks"},
    }

    assert validate_paths(_resolved_for(tmp_path, config), root) == []


def test_absent_write_target_is_not_a_read_path_issue(tmp_path: Path) -> None:
    """``architecture_dir`` is an output: absent means nothing to validate."""
    root = tmp_path / "target"
    _make_read_paths_exist(root)
    assert not (root / "docs" / "architecture").exists()
    resolved = resolve_config(TargetConfig())
    assert resolved["paths.architecture_dir"].is_set

    assert validate_paths(resolved, root) == []


def test_validate_paths_skips_unset_leaves_defensively(tmp_path: Path) -> None:
    """An unset leaf is never stat'd: there is no path to check, so no issue."""
    resolved = ResolvedConfig(
        {
            "paths.roadmap_dir": ResolvedValue(),
            "paths.implementation_results_dir": ResolvedValue(None, None),
        }
    )

    assert validate_paths(resolved, tmp_path) == []


def test_agent_configs_dir_is_unset_by_default_and_resolves_when_declared(
    tmp_path: Path,
) -> None:
    """E4.6: the override dir has no default; when named it is a config read-path."""
    default_entry = resolve_config(TargetConfig())["paths.agent_configs_dir"]
    assert default_entry.value is None
    assert default_entry.source is None  # unset, not defaulted

    resolved = _resolve_loaded(
        tmp_path,
        {"schema_version": 1, "paths": {"agent_configs_dir": "aidw/agent-configs"}},
    )
    entry = resolved["paths.agent_configs_dir"]
    assert entry.value == "aidw/agent-configs"
    assert entry.source == SOURCE_CONFIG


def test_agent_configs_override_resolves_against_the_target_root(tmp_path: Path) -> None:
    """Req 2: `_target_path` semantics — relative joins the root, absolute wins."""
    root = tmp_path / "target"
    resolved = _resolve_loaded(
        tmp_path,
        {"schema_version": 1, "paths": {"agent_configs_dir": "aidw/agent-configs"}},
    )
    assert agent_configs_override(resolved, root) == root / "aidw" / "agent-configs"

    outside = tmp_path / "shared-agent-configs"
    absolute = _resolve_loaded(
        tmp_path / "absolute",
        {"schema_version": 1, "paths": {"agent_configs_dir": str(outside)}},
    )
    assert agent_configs_override(absolute, root) == outside
    # Unset resolves to None, which is what makes `load_all` use the toolkit defaults.
    assert agent_configs_override(resolve_config(TargetConfig()), root) is None


def test_absolute_read_path_override_wins_over_the_target_root(tmp_path: Path) -> None:
    """§3.4 allows an absolute override; ``target_root / value`` gives it to us free."""
    root = tmp_path / "target"
    _make_read_paths_exist(root)
    outside = tmp_path / "shared-results"
    outside.mkdir()
    present = {
        "schema_version": 1,
        "paths": {"implementation_results_dir": str(outside)},
    }
    absent = {
        "schema_version": 1,
        "paths": {"implementation_results_dir": str(tmp_path / "gone")},
    }

    assert validate_paths(_resolved_for(tmp_path, present), root) == []
    issues = validate_paths(_resolved_for(tmp_path, absent), root)
    assert len(issues) == 1
    assert str(tmp_path / "gone") in issues[0].message


def test_validate_paths_is_pure_and_writes_nothing(tmp_path: Path) -> None:
    """Read-only: the check stats, it never creates, repairs or mutates its input."""
    root = tmp_path / "target"
    _make_read_paths_exist(root)
    (root / "docs" / "tasks").rmdir()
    resolved = resolve_config(TargetConfig())
    resolved_before = copy.deepcopy(resolved.to_dict())
    before = sorted(p.relative_to(root) for p in root.rglob("*"))

    first = validate_paths(resolved, root)
    second = validate_paths(resolved, root)

    assert len(first) == 1
    assert first is not second
    assert sorted(p.relative_to(root) for p in root.rglob("*")) == before
    assert not (root / "docs" / "tasks").exists()
    assert not (root / "docs" / "architecture").exists()
    assert resolved.to_dict() == resolved_before


def test_enabled_write_target_is_created_on_demand(tmp_path: Path) -> None:
    """§3.4: an enabled stage's write-target is created, not required to pre-exist."""
    root = tmp_path / "target"
    root.mkdir()
    declared = TargetConfig()
    resolved = resolve_config(declared)
    target = root / "docs" / "architecture"
    assert not target.exists()

    issues = ensure_write_targets(declared, resolved, root)

    assert issues == []
    assert target.is_dir()


def test_write_target_uses_the_resolved_default_when_the_config_is_silent(
    tmp_path: Path,
) -> None:
    """Every ``PathsConfig`` field is ``str | None``: enablement comes from ``declared``,
    the path from ``resolved`` (the trap the task prompt names)."""
    root = tmp_path / "target"
    root.mkdir()
    declared = load_target_config(root / "aidw" / "config.yaml")
    assert declared.paths is None
    assert declared.workflows == {}

    assert ensure_write_targets(declared, resolve_config(declared), root) == []

    assert (root / "docs" / "architecture").is_dir()


def test_disabled_stage_skips_its_write_target_entirely(tmp_path: Path) -> None:
    """A disabled stage's output directory is neither created nor reported."""
    root = tmp_path / "target"
    root.mkdir()
    declared = TargetConfig(
        workflows={
            "implement": WorkflowConfig(
                stages=[StageConfig(id="architecture", enabled=False)]
            )
        }
    )

    issues = ensure_write_targets(declared, resolve_config(declared), root)

    assert issues == []
    assert not (root / "docs" / "architecture").exists()


def test_enabled_write_target_uses_the_configured_resolved_path(
    tmp_path: Path,
) -> None:
    """The output location comes from ``resolved``, not from the default path."""
    root = tmp_path / "target"
    root.mkdir()
    declared = _load(
        root,
        {"schema_version": 1, "paths": {"architecture_dir": "out/architecture"}},
    )
    assert declared.issues == []

    issues = ensure_write_targets(declared, resolve_config(declared), root)

    assert issues == []
    assert (root / "out" / "architecture").is_dir()
    assert not (root / "docs" / "architecture").exists()


def test_write_target_does_not_swallow_non_oserror(tmp_path: Path, monkeypatch) -> None:
    """Only filesystem ``OSError`` failures become issues; programming errors escape."""
    root = tmp_path / "target"
    root.mkdir()
    declared = TargetConfig()

    def explode(*_args, **_kwargs):
        raise RuntimeError("unexpected mkdir failure")

    monkeypatch.setattr(Path, "mkdir", explode)

    with pytest.raises(RuntimeError, match="unexpected mkdir failure"):
        ensure_write_targets(declared, resolve_config(declared), root)


def test_write_target_is_created_when_its_stage_is_enabled_explicitly(
    tmp_path: Path,
) -> None:
    """``enabled: true`` and no ``enabled`` at all are both enabled (E4.1's chain)."""
    root = tmp_path / "target"
    root.mkdir()
    for stages in ([StageConfig(id="architecture", enabled=True)], [StageConfig(id="architecture")]):
        declared = TargetConfig(workflows={"implement": WorkflowConfig(stages=stages)})
        issues = ensure_write_targets(declared, resolve_config(declared), root)
        assert issues == []
        assert (root / "docs" / "architecture").is_dir()
        (root / "docs" / "architecture").rmdir()


def test_impossible_creation_fails_naming_the_stage_and_the_path(tmp_path: Path) -> None:
    """A parent that is a file is an ``OSError``: report it, never crash or skip."""
    root = tmp_path / "target"
    root.mkdir()
    blocker = root / "docs"
    blocker.write_text("not a directory", encoding="utf-8")
    resolved = resolve_config(TargetConfig())

    issues = ensure_write_targets(TargetConfig(), resolved, root)

    assert len(issues) == 1, format_issues(issues)
    issue = issues[0]
    assert issue.level == ERROR
    assert "architecture" in issue.message
    assert "`paths.architecture_dir`" in issue.message
    assert str(blocker / "architecture") in issue.message
    # The blocker is untouched: nothing is invented around it.
    assert blocker.read_text(encoding="utf-8") == "not a directory"


def test_write_target_path_that_is_a_file_is_an_error_naming_the_stage(
    tmp_path: Path,
) -> None:
    """"absent *or not a directory*": an existing file is not a usable write-target."""
    root = tmp_path / "target"
    (root / "docs").mkdir(parents=True)
    target = root / "docs" / "architecture"
    target.write_text("a file, not a directory", encoding="utf-8")
    resolved = resolve_config(TargetConfig())

    issues = ensure_write_targets(TargetConfig(), resolved, root)

    assert len(issues) == 1, format_issues(issues)
    assert "architecture" in issues[0].message
    assert str(target) in issues[0].message
    assert target.read_text(encoding="utf-8") == "a file, not a directory"


def test_ensure_write_targets_is_idempotent_and_only_creates_the_target(
    tmp_path: Path,
) -> None:
    """A second call is a no-op, and no other ``paths:`` entry is created."""
    root = tmp_path / "target"
    root.mkdir()
    declared = TargetConfig()
    resolved = resolve_config(declared)
    target = root / "docs" / "architecture"

    assert ensure_write_targets(declared, resolved, root) == []
    first = sorted(p.relative_to(root) for p in root.rglob("*"))
    assert ensure_write_targets(declared, resolved, root) == []

    assert sorted(p.relative_to(root) for p in root.rglob("*")) == first
    assert target.is_dir()
    for name in ("tasks", "implementation-results"):
        assert not (root / "docs" / name).exists()


def _random_path_case(rng: random.Random) -> dict[str, bool]:
    """Which of the four read-paths exist, plus whether architecture is disabled.

    ``build_results_template``'s default lives *inside* ``implementation_results_dir``, so
    a present template implies a present directory; without that constraint the generated
    "absent directory" case would be contradicted by the file just written into it.
    """
    case = {field: rng.random() < 0.5 for field in DEFAULTED_READ_PATHS}
    case["architecture_disabled"] = rng.random() < 0.5
    if case["build_results_template"]:
        case["implementation_results_dir"] = True
    return case


def test_read_path_validation_property(tmp_path: Path) -> None:
    """Seeded property run (seed/numRuns pinned above) over present/absent combinations.

    Invariants: exactly one issue per absent read-path and none for a present one; each
    message names its own field and its own resolved path; ``roadmap_glob`` never
    contributes; ``validate_paths`` writes nothing; a disabled architecture stage never
    creates its directory while an enabled one always does.
    """
    rng = random.Random(PATH_PROPERTY_SEED)

    for index in range(PATH_PROPERTY_RUNS):
        case = _random_path_case(rng)
        root = tmp_path / f"run-{index}"
        root.mkdir()
        present = [field for field in DEFAULTED_READ_PATHS if case[field]]
        absent = [field for field in DEFAULTED_READ_PATHS if not case[field]]
        # ``build_results_template`` lives under ``implementation_results_dir``: create the
        # directories only for the fields generated as present, then the template itself.
        for field in present:
            if field != "build_results_template":
                (root / str(getattr(TOOLKIT_DEFAULTS.paths, field))).mkdir(parents=True)
        if case["build_results_template"]:
            template = root / str(TOOLKIT_DEFAULTS.paths.build_results_template)
            template.parent.mkdir(parents=True, exist_ok=True)
            template.write_text("# t\n", encoding="utf-8")
        declared = TargetConfig(
            workflows={
                "implement": WorkflowConfig(
                    stages=[
                        StageConfig(id="architecture", enabled=not case["architecture_disabled"])
                    ]
                )
            }
        )
        resolved = resolve_config(declared)
        before = sorted(p.relative_to(root) for p in root.rglob("*"))

        issues = validate_paths(resolved, root)

        assert len(issues) == len(absent), (index, absent, format_issues(issues))
        for field, issue in zip(absent, issues, strict=True):
            assert f"`paths.{field}`" in issue.message, (field, issue.message)
            assert str(root / str(getattr(TOOLKIT_DEFAULTS.paths, field))) in issue.message
            assert issue.level == ERROR
        assert sorted(p.relative_to(root) for p in root.rglob("*")) == before

        write_issues = ensure_write_targets(declared, resolved, root)

        assert write_issues == []
        assert (root / "docs" / "architecture").is_dir() is not case["architecture_disabled"]


# --------------------------------------------------------------------------- #
# Config identity for state.json (E8.2, EXTRACTION.md §3.11, D9/D10)
# --------------------------------------------------------------------------- #
#
# :func:`config_identity` is the one place the two values E8.2 records in every run's
# ``state.json`` are computed, so the five workflows cannot drift. The vectors below are
# hand-calculated: the hash is recomputed from the documented canonicalisation
# (``json.dumps(resolved.to_dict(), sort_keys=True)``), not copied from the helper's
# output, and the metamorphic cases prove it tracks *the resolved* config — a declared
# value that equals its default must fingerprint differently, because provenance is part
# of the identity.

#: Pinned seed and run count for the seeded property test below (same convention as the
#: E3.2/E3.3 property runs: pytest only, no hypothesis, so a fixed sample and no
#: shrinking).
IDENTITY_PROPERTY_SEED = 3821
IDENTITY_PROPERTY_RUNS = 64


def _expected_hash(resolved: ResolvedConfig) -> str:
    """The hand-computed fingerprint of Requirement 1/3's canonicalisation."""
    payload = json.dumps(resolved.to_dict(), sort_keys=True)
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def test_config_identity_hashes_the_resolved_config_as_documented(tmp_path: Path) -> None:
    """Requirement 1/3: ``sha256:<hex>`` over ``json.dumps(to_dict(), sort_keys=True)``.

    The payload is the same object ``aidw config show --json`` prints
    (``{"config": resolved.to_dict()}``), which is what makes the recorded fingerprint
    reproducible from an operator-visible command.
    """
    resolved = _resolve_loaded(tmp_path, {"schema_version": 1, "max_revisions": 4})

    _, config_hash = config_identity(resolved)

    assert config_hash == _expected_hash(resolved)
    assert config_hash.startswith("sha256:")
    assert len(config_hash) == len("sha256:") + 64
    int(config_hash.removeprefix("sha256:"), 16)
    # Sanity check on the hand calculation itself: the payload really is the flat
    # ``path -> {value, source}`` dump, not the resolved *values* alone.
    assert '"max_revisions"' in json.dumps(resolved.to_dict(), sort_keys=True)


def test_config_identity_schema_version_is_the_config_schema_not_the_state_schema(
    tmp_path: Path,
) -> None:
    """Requirement 1: ``schema_version: 1`` in the config resolves to ``config_schema_version == 1``.

    The key name is prompt-fixed: ``state.json``'s bare ``schema_version`` is the *state*
    schema (``aidw.state.SCHEMA_VERSION``), and ``aidw.state.load`` refuses a mismatch, so
    the config's version cannot reuse it.
    """
    resolved = _resolve_loaded(tmp_path, {"schema_version": 1})

    config_schema_version, _ = config_identity(resolved)

    assert config_schema_version == 1
    assert config_schema_version == resolved["schema_version"].value


def test_config_identity_schema_version_is_none_for_a_config_less_repo(
    tmp_path: Path,
) -> None:
    """Requirement 1: a repo with no ``aidw/`` folder has no resolved config version.

    §3.4 requires ``schema_version`` *in* a config file and it has no toolkit default, so
    the leaf stays unset — ``None``, never a fabricated ``0``.
    """
    declared = load_target_config(tmp_path / "aidw" / "config.yaml")
    assert declared.issues == [], format_issues(declared.issues)
    resolved = resolve_config(declared)
    assert not resolved["schema_version"].is_set

    config_schema_version, config_hash = config_identity(resolved)

    assert config_schema_version is None
    assert config_hash == _expected_hash(resolved)


def test_config_identity_is_deterministic_across_two_resolutions(
    tmp_path: Path,
) -> None:
    """Requirement: two ``resolve_config`` calls on one fixture fingerprint identically."""
    declared = _load(tmp_path, {"schema_version": 1, "paths": {"roadmap_dir": "tasks"}})

    first = config_identity(resolve_config(declared))
    second = config_identity(resolve_config(declared))

    assert first == second


def test_config_identity_changes_when_one_resolved_leaf_changes(
    tmp_path: Path,
) -> None:
    """A different resolved config is a different identity (one leaf is enough)."""
    baseline = config_identity(_resolve_loaded(tmp_path / "a", {"schema_version": 1}))[1]
    changed = config_identity(
        _resolve_loaded(tmp_path / "b", {"schema_version": 1, "max_revisions": 5})
    )[1]

    assert baseline != changed


def test_config_identity_separates_a_declared_default_from_the_default(
    tmp_path: Path,
) -> None:
    """Provenance is part of the identity: ``max_revisions: 3`` is not the default ``3``.

    ``resolve_config`` records ``source`` per leaf, so a declared value equal to the
    toolkit default fingerprints differently from the same value it never declared. That
    is deliberate (§3.11 leaves the canonicalisation open; E8.2 pins ``to_dict()``): the
    fingerprint answers "which resolved config produced this run", and those two are not
    the same resolved config.
    """
    silent = _resolve_loaded(tmp_path / "silent", {"schema_version": 1})
    declared = _resolve_loaded(
        tmp_path / "declared",
        {"schema_version": 1, "max_revisions": DEFAULT_MAX_REVISIONS},
    )

    # Same value, different provenance — this is the whole point, so pin both halves.
    assert silent["max_revisions"].value == declared["max_revisions"].value
    assert silent["max_revisions"].source == SOURCE_DEFAULT
    assert declared["max_revisions"].source == SOURCE_CONFIG
    assert config_identity(silent)[1] != config_identity(declared)[1]


def test_config_identity_is_pure_and_never_mutates_the_resolved_config(
    tmp_path: Path,
) -> None:
    """No input mutation and no I/O: two calls leave the resolved config untouched."""
    resolved = _resolve_loaded(
        tmp_path,
        {
            "schema_version": 1,
            "max_revisions": 2,
            "workflows": {"implement": {"stages": [{"id": "implement"}]}},
        },
    )
    before = copy.deepcopy(resolved.to_dict())
    listing = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))

    config_identity(resolved)
    config_identity(resolved)

    assert resolved.to_dict() == before
    # ``to_dict`` builds fresh dicts per call, so the identity pass observed no writes.
    assert sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == listing


def test_config_identity_is_computed_from_the_resolved_config_not_the_declaration(
    tmp_path: Path,
) -> None:
    """A raw-text or declared-only hash would stop meaning "the resolved config".

    Two configs that differ only in a YAML comment/whitespace resolve identically, so
    they fingerprint identically; a declared leaf that resolves to a different value
    does not.
    """
    first = _write_text(
        tmp_path / "first",
        "schema_version: 1\nmax_revisions: 2  # the budget\n",
    )
    second = _write_text(
        tmp_path / "second",
        "# leading comment\nschema_version:   1\n\nmax_revisions: 2\n",
    )
    other = _write_text(tmp_path / "other", "schema_version: 1\nmax_revisions: 3\n")

    def _identity(path: Path) -> tuple[int | None, str]:
        declared = load_target_config(path)
        assert declared.issues == [], format_issues(declared.issues)
        return config_identity(resolve_config(declared))

    assert _identity(first) == _identity(second)
    assert _identity(first) != _identity(other)


def _random_identity_config(rng: random.Random) -> dict[str, Any]:
    """A random loader-valid config for the seeded identity property run.

    Deliberately overrides a *declared* leaf in most cases, because the interesting
    property is that the fingerprint tracks resolved values *and* their provenance.
    """
    config: dict[str, Any] = {"schema_version": 1}
    if rng.random() < 0.7:
        config["max_revisions"] = rng.choice([1, 2, 3, 5, 9])
    if rng.random() < 0.5:
        config["repo"] = {
            "base_branch": rng.choice(["main", "trunk"]),
            "branch_pattern": rng.choice(["{phase}-{task}", "{task}"]),
        }
    if rng.random() < 0.5:
        config["paths"] = {"roadmap_dir": rng.choice(["docs/tasks", "tasks"])}
    if rng.random() < 0.4:
        config["workflows"] = {
            rng.choice(["prompt", "implement"]): {
                "stages": [{"id": rng.choice(["author", "review", "implement"])}]
            }
        }
    return config


def test_config_identity_property(tmp_path: Path) -> None:
    """Seeded property run over the identity invariants (seed/numRuns pinned above).

    For every generated config: the hash has the documented shape and equals the
    hand-computed canonicalisation of the *current* resolved dump; the schema version is
    ``resolved["schema_version"].value`` exactly when that leaf is set and ``None`` when
    it is not; the identity is deterministic per resolved config; and changing one
    resolved leaf's value changes the identity (metamorphic — a constant hash would pass
    everything else).
    """
    rng = random.Random(IDENTITY_PROPERTY_SEED)

    for index in range(IDENTITY_PROPERTY_RUNS):
        config_data = _random_identity_config(rng)
        declared = _load(tmp_path / f"run-{index}", config_data)
        assert declared.issues == [], format_issues(declared.issues)
        resolved = resolve_config(declared)
        before = copy.deepcopy(resolved.to_dict())

        config_schema_version, config_hash = config_identity(resolved)

        assert config_hash == _expected_hash(resolved)
        assert config_hash.startswith("sha256:")
        assert len(config_hash) == len("sha256:") + 64
        int(config_hash.removeprefix("sha256:"), 16)
        assert config_schema_version == resolved["schema_version"].value
        assert config_schema_version == 1  # the fixtures always declare schema_version: 1
        # Deterministic for one resolved config, and pure.
        assert (config_schema_version, config_hash) == config_identity(resolved)
        assert resolved.to_dict() == before

        # Metamorphic: one different resolved value must change the fingerprint.
        bumped = resolve_config(
            _load(tmp_path / f"run-{index}-bumped", {**config_data, "max_revisions": 7})
        )
        assert config_identity(bumped)[1] != config_hash


def test_unset_schema_leaf_yields_none_even_in_a_resolved_config(
    tmp_path: Path,
) -> None:
    """Requirement 1's ``is_set`` guard, isolated from the loader.

    A hand-built :class:`ResolvedConfig` whose ``schema_version`` entry exists but never
    resolved (``value is None``, ``source is None``) must give ``None``, not the entry's
    ``None`` value smeared into a truthy-looking key.
    """
    resolved = resolve_config(TargetConfig())
    assert resolved["schema_version"] == ResolvedValue(None, None)

    config_schema_version, _ = config_identity(resolved)

    assert config_schema_version is None


# ---------------------------------------------------------------------------
# 07-C2.1: config discovery through the optional `aidw_dir` pointer
# (docs/specs/06-configuration.md §12.1, docs/specs/08-decisions.md §17 Z35, docs/specs/chain-contract.md §2.1)
# ---------------------------------------------------------------------------

#: Pinned seed/numRuns for the seeded property sweep at the end of this section.
POINTER_PROPERTY_SEED = 20261209
POINTER_PROPERTY_RUNS = 40


def _pointer_target(tmp_path: Path, aidw_dir: str = "docs/aidw") -> Path:
    """A target root with `aidw_dir: <aidw_dir>` in ``aidw.config.yaml`` and that dir."""
    target = tmp_path / "target"
    (target / "docs" / "aidw").mkdir(parents=True, exist_ok=True)
    (target / "aidw.config.yaml").write_text(
        f"aidw_dir: {aidw_dir}\n", encoding="utf-8"
    )
    return target


def _write_relocated_config(target: Path, text: str = "schema_version: 1\n") -> Path:
    path = target / "docs" / "aidw" / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_pointer_relocates_the_config_file_and_names_its_provenance(
    tmp_path: Path,
) -> None:
    """Hand-calculated case: `<dir>/config.yaml` is loaded, with `pointer` provenance."""
    target = _pointer_target(tmp_path)
    relocated = _write_relocated_config(
        target, "schema_version: 1\nmax_revisions: 5\n"
    )
    # A decoy at the default location must not be read.
    decoy = target / "aidw" / "config.yaml"
    decoy.parent.mkdir(parents=True)
    decoy.write_text("schema_version: 1\nmax_revisions: 9\n", encoding="utf-8")

    config_path = resolve_config_path(target)

    assert isinstance(config_path, ConfigPath)
    assert config_path.provenance == PROVENANCE_POINTER
    assert config_path.path == relocated.resolve()
    assert config_path.issues == ()
    assert config_path.ok is True
    assert config_path.aidw_dir.path == (target / "docs" / "aidw").resolve()

    resolved, issues = load_and_resolve(target)

    assert issues == []
    assert resolved is not None
    assert resolved["max_revisions"].value == 5
    assert resolved["max_revisions"].source == SOURCE_CONFIG


def test_no_pointer_reads_the_default_location_and_reports_default_provenance(
    tmp_path: Path,
) -> None:
    """The pre-pointer layout: `<target>/aidw/config.yaml`, provenance `default`."""
    target = tmp_path / "target"
    config = target / "aidw" / "config.yaml"
    config.parent.mkdir(parents=True)
    config.write_text("schema_version: 1\nmax_revisions: 5\n", encoding="utf-8")

    config_path = resolve_config_path(target)

    assert config_path.provenance == PROVENANCE_DEFAULT
    assert config_path.path == config
    assert config_path.aidw_dir.pointer is None
    resolved, issues = load_and_resolve(target)
    assert issues == []
    assert resolved is not None and resolved["max_revisions"].value == 5


def test_neither_pointer_nor_aidw_resolves_byte_identically(tmp_path: Path) -> None:
    """Requirement 7: the config-less repo keeps its exact `ResolvedConfig` and hash."""
    target = tmp_path / "target"
    target.mkdir()

    config_path = resolve_config_path(target)
    resolved, issues = load_and_resolve(target)
    baseline = resolve_config(TargetConfig())

    assert config_path.provenance == PROVENANCE_ABSENT
    assert config_path.issues == ()
    assert issues == []
    assert resolved is not None
    # Byte-identical: same leaves, same values, same provenance, same fingerprint.
    assert resolved.to_dict() == baseline.to_dict()
    assert config_identity(resolved) == config_identity(baseline)
    # And no pointer/provenance leaf was added to ResolvedConfig.
    assert set(resolved.to_dict()) == set(baseline.to_dict())


def test_the_pointer_defaults_agent_configs_dir_to_the_relocated_directory(
    tmp_path: Path,
) -> None:
    """Requirement 5: a resolved `source == "default"` leaf, not a second code path."""
    target = _pointer_target(tmp_path)
    _write_relocated_config(target)
    relocated = target / "docs" / "aidw" / "agent-configs"
    relocated.mkdir()

    resolved, issues = load_and_resolve(target)

    assert issues == []
    entry = resolved["paths.agent_configs_dir"]
    assert entry.value == "docs/aidw/agent-configs"
    assert entry.source == SOURCE_DEFAULT
    # Both consumers see it with no signature change: the pure derivation and the
    # read-path check.
    assert agent_configs_override(resolved, target) == relocated
    _make_read_paths_exist(target)
    assert validate_paths(resolved, target) == []


def test_agent_configs_dir_stays_unset_without_a_pointer(tmp_path: Path) -> None:
    """N1: the pointer default must not leak into the no-pointer resolution."""
    target = tmp_path / "target"
    (target / "aidw").mkdir(parents=True)
    (target / "aidw" / "config.yaml").write_text("schema_version: 1\n", encoding="utf-8")

    resolved, issues = load_and_resolve(target)

    assert issues == []
    entry = resolved["paths.agent_configs_dir"]
    assert entry.value is None
    assert entry.source is None
    assert agent_configs_override(resolved, target) is None


def test_a_declared_agent_configs_dir_beats_the_pointer_default(tmp_path: Path) -> None:
    """`config` beats `default`: the injected default is never installed over a value."""
    target = _pointer_target(tmp_path)
    _write_relocated_config(
        target,
        "schema_version: 1\npaths:\n  agent_configs_dir: shared/agents\n",
    )

    resolved, issues = load_and_resolve(target)

    assert issues == []
    entry = resolved["paths.agent_configs_dir"]
    assert entry.value == "shared/agents"
    assert entry.source == SOURCE_CONFIG


def test_a_missing_pointer_agent_configs_dir_is_the_ordinary_read_path_error(
    tmp_path: Path,
) -> None:
    """Requirement 5: a missing `<dir>/agent-configs/` fails; it never degrades."""
    target = _pointer_target(tmp_path)
    _write_relocated_config(target)
    _make_read_paths_exist(target)
    missing = target / "docs" / "aidw" / "agent-configs"
    assert not missing.exists()

    resolved, issues = load_and_resolve(target)

    assert issues == []
    # The prompt workflow's check (`validate_paths`) names the field, the path and the
    # provenance — a *set* read-path, exactly like a declared-but-missing directory.
    path_issues = validate_paths(resolved, target)
    assert len(path_issues) == 1, path_issues
    assert path_issues[0].level == ERROR
    assert "`paths.agent_configs_dir`" in path_issues[0].message
    assert str(missing) in path_issues[0].message
    assert "source: default" in path_issues[0].message

    # ... and implement/review/fix/approve refuse through `load_all`, which is why the
    # leaf must be resolved (an unset leaf would let both consumers skip it silently).
    override = agent_configs_override(resolved, target)
    assert override is not None
    _agents, load_issues = load_all(toolkit_root(), target, override_dir=override)
    assert [issue for issue in load_issues if issue.level == ERROR], load_issues
    assert str(missing) in format_issues(load_issues)


def test_an_empty_pointer_agent_configs_dir_equals_the_toolkit_defaults(
    tmp_path: Path,
) -> None:
    """Empty is the documented "toolkit defaults" case — creating the dir is the remedy."""
    target = _pointer_target(tmp_path)
    _write_relocated_config(target)
    (target / "docs" / "aidw" / "agent-configs").mkdir()

    resolved, issues = load_and_resolve(target)
    override = agent_configs_override(resolved, target)
    assert override is not None
    agents, load_issues = load_all(toolkit_root(), target, override_dir=override)
    toolkit_only, _ = load_all(toolkit_root(), target)

    assert issues == []
    assert [issue for issue in load_issues if issue.level == ERROR] == []
    assert set(agents) == set(toolkit_only)


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("aidw_dir: missing/dir\n", id="missing-directory"),
        pytest.param("aidw_dir: docs/aidw\n", id="missing-config-file"),
        pytest.param("aidw_dir: 7\n", id="non-string"),
        pytest.param("bogus: 1\n", id="unknown-key"),
        pytest.param("- not a mapping\n", id="non-mapping"),
    ],
)
def test_a_bad_pointer_refuses_discovery_and_never_falls_back(
    tmp_path: Path, text: str
) -> None:
    """Requirement 3: every bad pointer is `(None, issues)`, exit-2 shaped, no fallback."""
    target = tmp_path / "target"
    target.mkdir()
    (target / "aidw").mkdir()
    (target / "aidw" / "config.yaml").write_text(
        "schema_version: 1\n", encoding="utf-8"
    )
    (target / "aidw.config.yaml").write_text(text, encoding="utf-8")

    config_path = resolve_config_path(target)
    resolved, issues = load_and_resolve(target, toolkit_version="1.7.0")

    assert config_path.provenance == PROVENANCE_POINTER
    assert config_path.issues, "a bad pointer must be a discovery refusal"
    assert resolved is None
    assert issues == list(config_path.issues)
    assert all(issue.level == ERROR for issue in issues)
    # The refusal names the pointer file (the file the operator edits) and the issue
    # source is that file, so a reader never looks at the default location instead.
    assert all(issue.source == "aidw.config.yaml" for issue in issues)
    assert str(target / "aidw.config.yaml") in format_issues(issues)
    # The decoy at the default location was not read: refusing is not falling back.
    assert resolved is None


def test_a_bad_pointer_names_both_the_pointer_and_the_missing_path(
    tmp_path: Path,
) -> None:
    """The missing-path cases: both paths in the one message, on every consumer seam."""
    target = _pointer_target(tmp_path)
    # Named directory exists, its config file does not.
    resolved, issues = load_and_resolve(target)
    message = format_issues(issues)
    assert resolved is None
    assert str(target / "aidw.config.yaml") in message
    assert str(target / "docs" / "aidw" / "config.yaml") in message

    # Named directory does not exist at all.
    missing_dir = tmp_path / "gone"
    (target / "aidw.config.yaml").write_text(
        f"aidw_dir: {missing_dir}\n", encoding="utf-8"
    )
    resolved, issues = load_and_resolve(target)
    message = format_issues(issues)
    assert resolved is None
    assert str(target / "aidw.config.yaml") in message
    assert str(missing_dir) in message


def test_the_workflow_seam_delegates_to_the_primitive(tmp_path: Path) -> None:
    """Requirement 2: `resolve_workflow_config` survives, unchanged, as the workflows' seam."""
    from aidw import target_config
    from aidw.workflows import ladder as ladder_workflow

    target = _pointer_target(tmp_path)
    _write_relocated_config(target, "schema_version: 1\nmax_revisions: 7\n")

    assert (
        ladder_workflow.resolve_workflow_config
        is target_config.resolve_workflow_config
    )
    from_seam, seam_issues = resolve_workflow_config(target, toolkit_version="1.7.0")
    from_primitive, primitive_issues = load_and_resolve(
        target, toolkit_version="1.7.0"
    )

    assert seam_issues == primitive_issues == []
    assert from_seam is not None and from_primitive is not None
    assert from_seam.to_dict() == from_primitive.to_dict()


def test_the_compatibility_refusal_is_only_on_the_workflow_path(tmp_path: Path) -> None:
    """`aidw tasks`/`config show` never ran `check_compatibility`, and still must not."""
    target = _pointer_target(tmp_path)
    _write_relocated_config(
        target, 'schema_version: 1\nrequires_toolkit: ">=99.0.0"\n'
    )

    # No toolkit version passed: the inspection path resolves, as it always did.
    inspected, inspect_issues = load_and_resolve(target)
    assert inspect_issues == []
    assert inspected is not None

    # The workflow seam passes it, so the refusal fires there.
    refused, workflow_issues = resolve_workflow_config(target, toolkit_version="1.7.0")
    assert refused is None
    assert [issue.level for issue in workflow_issues] == [ERROR]
    assert "requires_toolkit" in format_issues(workflow_issues)


def test_resolve_config_path_is_pure_and_spawns_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Discovery reads the pointer and stats one file: nothing written, nothing spawned."""
    import subprocess

    target = _pointer_target(tmp_path)
    _write_relocated_config(target)
    before = sorted(p.relative_to(target).as_posix() for p in target.rglob("*"))
    pointer_before = (target / "aidw.config.yaml").read_bytes()

    def _no_spawn(*_args, **_kwargs):  # noqa: ANN001 - the test's own signature
        raise AssertionError("resolve_config_path must not spawn a process")

    monkeypatch.setattr(subprocess, "run", _no_spawn)

    first = resolve_config_path(target)
    second = resolve_config_path(target)

    assert first == second
    assert sorted(p.relative_to(target).as_posix() for p in target.rglob("*")) == before
    assert (target / "aidw.config.yaml").read_bytes() == pointer_before


def _random_pointer_text(rng: random.Random) -> str | None:
    """A random pointer body (or no pointer at all) across the whole decision space."""
    return rng.choice(
        [
            None,
            "aidw_dir: docs/aidw\n",
            "aidw_dir: ./docs/aidw\n",
            "aidw_dir: missing/dir\n",
            "aidw_dir: 7\n",
            "aidw_dir: ''\n",
            "bogus: true\n",
            "- not a mapping\n",
            "",
        ]
    )


def test_config_discovery_property(tmp_path: Path) -> None:
    """Seeded property sweep (pinned seed + numRuns) over pointer shapes.

    Invariants for every generated shape: no exception; a refusal is ``(None, issues)``
    with only ``ERROR`` issues and a resolved result is ``(resolved, [])``; the
    ``paths.agent_configs_dir`` leaf is ``source == "default"`` exactly when a valid
    pointer was present; and the no-pointer resolution is always byte-identical to
    ``resolve_config(TargetConfig())``.
    """
    rng = random.Random(POINTER_PROPERTY_SEED)
    baseline = resolve_config(TargetConfig()).to_dict()

    for index in range(POINTER_PROPERTY_RUNS):
        target = tmp_path / f"target-{index}"
        (target / "docs" / "aidw").mkdir(parents=True)
        (target / "docs" / "aidw" / "config.yaml").write_text(
            "schema_version: 1\n", encoding="utf-8"
        )
        text = _random_pointer_text(rng)
        if text is not None:
            (target / "aidw.config.yaml").write_text(text, encoding="utf-8")

        resolved, issues = load_and_resolve(target)

        assert (resolved is None) == bool(issues)
        assert all(issue.level == ERROR for issue in issues)
        if resolved is None:
            assert text is not None
            continue
        entry = resolved["paths.agent_configs_dir"]
        if text == "aidw_dir: docs/aidw\n" or text == "aidw_dir: ./docs/aidw\n":
            assert entry.source == SOURCE_DEFAULT
            assert entry.value == "docs/aidw/agent-configs"
        else:
            assert entry.source is None
            assert resolved.to_dict() == baseline


# ---------------------------------------------------------------------------
# 07-C7.2: this repository's own config, behind the `aidw_dir` pointer
# (docs/specs/01-overview.md §3, docs/specs/06-configuration.md §12.1; §17 Z35/Z73)
# ---------------------------------------------------------------------------

#: The target root this repo's own pointer is read from. The suite runs from the checkout,
#: so this is also ``toolkit_root()`` — the same pattern ``tests/test_doctor.py`` uses.
REPO_ROOT = Path(__file__).resolve().parents[1]

#: The directory the root ``aidw.config.yaml`` pointer names.
REPO_AIDW_DIR = REPO_ROOT / "docs" / "aidw"


def test_this_repos_config_loads_through_the_pointer_with_zero_issues() -> None:
    """Hand-calculated: `pointer` provenance, the direct location, and the default leaf.

    Dogfooding C2.1: the repo's tracked config is a real target config, not a fixture. It
    declares no ``paths:`` block, so ``paths.agent_configs_dir`` resolves to the pointer
    default — a **set** read-path (docs/specs/06-configuration.md §12.1, docs/specs/08-decisions.md §17 Z73) the tracked placeholder must
    satisfy. Loading is pure: neither file is rewritten.
    """
    pointer = REPO_ROOT / "aidw.config.yaml"
    config = REPO_AIDW_DIR / "config.yaml"
    before = (pointer.read_bytes(), config.read_bytes())

    config_path = resolve_config_path(REPO_ROOT)

    assert config_path.provenance == PROVENANCE_POINTER
    assert config_path.path == config.resolve()
    assert config_path.issues == ()

    resolved, issues = load_and_resolve(REPO_ROOT)

    assert issues == []
    assert resolved is not None
    assert resolved["schema_version"] == ResolvedValue(2, SOURCE_CONFIG)
    entry = resolved["paths.agent_configs_dir"]
    assert entry.value == "docs/aidw/agent-configs"
    assert entry.source == SOURCE_DEFAULT
    assert validate_paths(resolved, REPO_ROOT) == []
    # The tracked placeholder exists because the pointer makes the leaf a set read-path
    # (Z73): without it this validation — and `aidw doctor` — FAILs.
    assert (REPO_AIDW_DIR / "agent-configs").is_dir()
    assert (pointer.read_bytes(), config.read_bytes()) == before


def test_this_repos_chains_are_the_example_chains_plus_the_codegraph_index_step() -> None:
    """The file is ``schema_version: 2`` + the example's ``chains:`` block + one local step.

    Prompt-fixed content decision: the repo's config is the three compositions verbatim
    under the mandatory v2 header — no ``paths:`` override, and none of the example's
    "copy-paste reference" commentary, which would be false here. The one repo-local delta
    is the ``index`` script step, declared identically in ``task-to-pr`` and
    ``prompt-to-fix`` because both enter ``implement`` from the task worktree ``prompt``
    created (Z78, Z104). The reference file stays the three historical compositions, so the
    delta is asserted here rather than mirrored into ``chains.example.yaml``. Comparing the
    parsed documents (not the bytes) is the contract: the reference's inline comments are
    prose, its composition is what both files must agree on.
    """
    document = yaml.safe_load(
        (REPO_AIDW_DIR / "config.yaml").read_text(encoding="utf-8")
    )
    example = yaml.safe_load(
        (REPO_ROOT / "chains.example.yaml").read_text(encoding="utf-8")
    )

    # 07-C8.3 adds the repo's own `require_preflight: true` opt-in beside the v2 header.
    assert set(document) == {"schema_version", "require_preflight", "chains"}
    assert document["require_preflight"] is True
    assert document["schema_version"] == 2

    chains = copy.deepcopy(document["chains"])
    # Both chains build the index immediately after the step that creates the task
    # worktree, so the step order itself is pinned (Z78's placement rule, Z104).
    assert [step["id"] for step in chains["task-to-pr"]["steps"]] == [
        "prompt",
        "index",
        "implement",
    ]
    assert [step["id"] for step in chains["prompt-to-fix"]["steps"]] == [
        "prompt",
        "index",
        "implement",
        "review",
        "fix",
    ]
    indexes: list[dict[str, object]] = []
    for chain in ("task-to-pr", "prompt-to-fix"):
        steps = chains[chain]["steps"]
        (index,) = [step for step in steps if step["id"] == "index"]
        steps.remove(index)
        indexes.append(index)
    # Two chains, one declared step: a divergent copy in either file is a red here.
    assert indexes[0] == indexes[1]
    # The local step is the whole delta: a `script` step that initialises the index in the
    # worktree `prompt` created. Its declared `PATH` is machine-local and is deliberately
    # not asserted here (the loader validates it as a literal string).
    assert indexes[0]["script"]["run"] == ["codegraph", "init"]
    assert indexes[0]["script"]["cwd"] == "task_worktree"

    assert chains == example["chains"]
    # Declaration order is `aidw run --list`'s order (contract §11).
    assert tuple(document["chains"]) == (
        "task-to-pr",
        "review-and-fix",
        "prompt-to-fix",
    )


def test_this_repos_conventions_file_is_the_relocated_one_with_no_decoy() -> None:
    """Z73's trap, as a fail-closed check: the D16 second source has exactly one home.

    ``aidw/prompts.py:read_conventions_sources`` resolves it against the pointer, so a
    file left at the pre-pointer ``aidw/conventions.md`` would be read by nothing and would
    silently degrade the five-prompt injection to the root ``AGENTS.md`` alone.
    """
    assert (REPO_AIDW_DIR / "conventions.md").is_file()
    assert not (REPO_ROOT / "aidw" / "conventions.md").exists()


# ---------------------------------------------------------------------------
# 07-C8.3: `require_preflight` — the opt-in preflight rung's resolved boolean
# ---------------------------------------------------------------------------

#: The key's one spelling, so a rename fails every assertion below.
PREFLIGHT_KEY = "require_preflight"


def test_require_preflight_defaults_to_false_and_resolves_default(tmp_path: Path) -> None:
    """Default `false`, **resolved** (never `unset`) — a repo that says nothing keeps today."""
    config = _load(tmp_path, {"schema_version": 1})

    assert config.issues == []
    # The loader injects nothing: absent is `None`, and `to_dict` does not add the key.
    assert config.require_preflight is None
    assert config.to_dict() == {"schema_version": 1}

    resolved = resolve_config(config)
    assert resolved[PREFLIGHT_KEY].value is False
    assert resolved[PREFLIGHT_KEY].source == SOURCE_DEFAULT


@pytest.mark.parametrize("value", [True, False], ids=["true", "false"])
def test_require_preflight_resolves_a_declared_bool_as_config(
    tmp_path: Path, value: bool
) -> None:
    """Both declared values survive the round-trip and resolve with `config` provenance."""
    config = _load(tmp_path, {"schema_version": 1, PREFLIGHT_KEY: value})

    assert config.issues == []
    assert config.require_preflight is value
    assert config.to_dict() == {"schema_version": 1, PREFLIGHT_KEY: value}

    resolved = resolve_config(config)
    assert resolved[PREFLIGHT_KEY].value is value
    assert resolved[PREFLIGHT_KEY].source == SOURCE_CONFIG


def test_a_declared_false_fingerprints_apart_from_the_default(tmp_path: Path) -> None:
    """`config_hash` carries provenance, so declared `false` ≠ default `false` (and ≠ true)."""
    default = resolve_config(_load(tmp_path / "default", {"schema_version": 1}))
    declared_false = resolve_config(
        _load(tmp_path / "false", {"schema_version": 1, PREFLIGHT_KEY: False})
    )
    declared_true = resolve_config(
        _load(tmp_path / "true", {"schema_version": 1, PREFLIGHT_KEY: True})
    )

    # Same value, different source: the declared key is a config decision, not a default.
    assert default[PREFLIGHT_KEY].value == declared_false[PREFLIGHT_KEY].value is False
    assert default[PREFLIGHT_KEY].source == SOURCE_DEFAULT
    assert declared_false[PREFLIGHT_KEY].source == SOURCE_CONFIG
    # The leaf reaches `config_hash`, so the three resolution states are three fingerprints.
    identities = {
        config_identity(default),
        config_identity(declared_false),
        config_identity(declared_true),
    }
    assert len(identities) == 3


@pytest.mark.parametrize(
    ("declaration", "type_name"),
    [
        (f"{PREFLIGHT_KEY}: yes-ish", "str"),
        (f"{PREFLIGHT_KEY}: 1", "int"),
        (f"{PREFLIGHT_KEY}:", "null"),
    ],
    ids=["string", "integer", "bare-null"],
)
def test_a_non_boolean_require_preflight_is_one_error_and_drops_the_value(
    tmp_path: Path, declaration: str, type_name: str
) -> None:
    """The neighbouring keys' non-boolean refusal, naming the field and the type."""
    config = load_target_config(
        _write_text(tmp_path, f"schema_version: 1\n{declaration}\n")
    )

    errors = [issue for issue in config.issues if issue.level == ERROR]
    assert len(errors) == 1
    assert errors[0].message == (
        f"`{PREFLIGHT_KEY}` must be a boolean, got {type_name}"
    )
    # A refused value is dropped (declared `false` and refused must stay distinct): the
    # resolved leaf falls back to the toolkit default rather than a half-read flag.
    assert config.require_preflight is None
    assert PREFLIGHT_KEY not in config.to_dict()
    resolved = resolve_config(config)
    assert resolved[PREFLIGHT_KEY].value is False
    assert resolved[PREFLIGHT_KEY].source == SOURCE_DEFAULT


#: Pinned seed and run count for the `require_preflight` sweep (pytest only, no `hypothesis`
#: — the repo's convention: a fixed, reproducible sample with no shrinking).
PREFLIGHT_PROPERTY_SEED = 20261206
PREFLIGHT_PROPERTY_RUNS = 32

#: Declared-value samples: the two accepted values, three rejected shapes, and "absent".
_PREFLIGHT_VALUE_SAMPLES: tuple[Any, ...] = (True, False, "true", 0, None)


def _random_preflight_case(rng: random.Random) -> dict[str, Any]:
    """One generated declaration: an optional value for the key."""
    declaration: dict[str, Any] = {"schema_version": 1}
    if rng.random() < 0.7:
        declaration[PREFLIGHT_KEY] = rng.choice(_PREFLIGHT_VALUE_SAMPLES)
    return declaration


def test_require_preflight_property(tmp_path: Path) -> None:
    """Seeded property run (seed/numRuns pinned above) over generated declarations.

    Invariants, per sample: the wrong-type refusal fires exactly when the key is declared and
    not a ``bool``; the stored field is the declared bool and ``None`` otherwise (absent *and*
    refused collapse to ``None``); ``to_dict`` carries the key exactly when a bool was stored;
    the resolved leaf is the declared bool with source ``config``, or the toolkit default
    ``False`` with source ``default``; the three resolution states have three ``config_hash``
    values; the input is unmutated; and a second load agrees with the first.
    """
    rng = random.Random(PREFLIGHT_PROPERTY_SEED)

    # Provenance is part of the identity: the three resolution states are three fingerprints
    # apart, checked once because the value is the same for every sample.
    fingerprints = {
        config_identity(
            resolve_config(
                load_target_config(
                    _write_config(
                        tmp_path / f"state-{sample}",
                        {"schema_version": 1, PREFLIGHT_KEY: sample},
                    )
                )
            )
        )
        for sample in (True, False)
    } | {
        config_identity(
            resolve_config(_load(tmp_path / "state-default", {"schema_version": 1}))
        )
    }
    assert len(fingerprints) == 3

    for index in range(PREFLIGHT_PROPERTY_RUNS):
        declaration = _random_preflight_case(rng)
        before = copy.deepcopy(declaration)
        case_dir = tmp_path / f"case-{index}"

        declared = load_target_config(_write_config(case_dir, declaration))

        declared_key = PREFLIGHT_KEY in declaration
        value = declaration.get(PREFLIGHT_KEY)
        value_is_bool = isinstance(value, bool)
        type_errors = [
            issue
            for issue in declared.issues
            if issue.level == ERROR and f"`{PREFLIGHT_KEY}`" in issue.message
        ]
        assert len(type_errors) == int(declared_key and not value_is_bool), declaration
        if type_errors:
            expected_type = {
                type(None): "null",
                bool: "bool",
                int: "int",
                str: "str",
            }[type(value)]
            assert type_errors[0].message == (
                f"`{PREFLIGHT_KEY}` must be a boolean, got {expected_type}"
            ), declaration

        assert declared.require_preflight is (value if value_is_bool else None)
        dumped = declared.to_dict()
        assert (PREFLIGHT_KEY in dumped) is (declared_key and value_is_bool)

        resolved = resolve_config(declared)
        entry = resolved[PREFLIGHT_KEY]
        assert entry.is_set
        if declared_key and value_is_bool:
            assert entry.value is value
            assert entry.source == SOURCE_CONFIG
        else:
            assert entry.value is False
            assert entry.source == SOURCE_DEFAULT

        assert declaration == before
        again = load_target_config(_write_config(case_dir / "again", declaration))
        assert [(issue.level, issue.message) for issue in again.issues] == [
            (issue.level, issue.message) for issue in declared.issues
        ]
