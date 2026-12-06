"""Consistency checks pinning ``docs/specs/target-repo-config.md`` to the loader (E3.6).

The document is the operator contract for ``<target>/aidw/config.yaml``
(EXTRACTION.md §3.4); this module is its executable half. Following
``tests/test_design_doc.py``, the doc is read from the toolkit root and asserted
against the code, so prose drift fails here instead of at a reader's desk:

- the field inventory names **exactly** the keys the loader accepts — every key in
  ``TOP_LEVEL_KEYS``/``REPO_FIELDS``/``PATH_FIELDS``/``WORKFLOW_KEYS``/``STAGE_KEYS``/
  ``GITHUB_KEYS``/``MARKER_FIELDS``/``LABEL_KEYS`` and nothing else — including E4.6's
  three stage metadata fields (``model``/``thinking``/``timeout_seconds``) and the global
  ``paths.agent_configs_dir`` override, each documented with its real value space;
- each documented default equals ``TOOLKIT_DEFAULTS`` / ``DEFAULT_MAX_REVISIONS`` (the
  literals ``tests/test_target_config.py::
  test_every_seeded_default_is_the_section_3_4_mythical_forge_value`` pins), with the
  genuinely unset fields (``schema_version``, ``requires_toolkit``, ``github.*``,
  ``workflows.*``) marked ``unset`` rather than presented as defaulting;
- the three fenced ```yaml examples are extracted **from the doc** — the doc↔code drift
  guard is that a reader's copy-paste target is what gets loaded — and each loads through
  ``load_target_config`` with zero ``ERROR`` issues and resolves through ``resolve_config``
  to the values the prose claims; they are pairwise distinct and Minimal is
  ``schema_version``-only, so a Typical that merely duplicates Minimal fails;
- both precedence layers are pinned: the four-step prompt order and the
  ``override > config > default`` value order, so an edit that flattens or swaps them fails;
- resolving the examples is pure: ``TOOLKIT_DEFAULTS`` is not mutated and no resolved
  container aliases the declared config or the defaults;
- since E9.2 the two ``repo:`` leaves' **two equal-valued homes** are stated as shipped — the
  resolved ``TOOLKIT_DEFAULTS`` leaves plus ``aidw.paths.TargetRepo``'s frozen dataclass
  defaults, test-pinned equal — with the workflows named as reading the dataclass and **no**
  forward-looking "rewire"/"until then" promise. Asserted by semantic presence and proved
  non-vacuous by doctoring the paragraph out and the banned phrases back in;
- the E6.4 freeze narrative lives in the ``github:`` section, *before* its default tables, and
  states the semantics a config editor must know: the exact-match lookup symbol
  (``find_parent_issues``, in the bundled script rather than ``aidw/github.py``), both rename
  failure modes (orphaned parent/child pairings, duplicate issue and label creation), the
  strict-``==`` comment-body comparison, the not-config scope boundary, and the
  ``test_baseline_verbatim_golden.py`` guard with §9's out-of-scope migration. It is asserted
  by *semantic presence* (symbols and the roadmap's own words), not by a pinned sentence, so
  wording edits stay free while silently dropping the warning fails. The narrative must also
  not re-type the frozen literals: they belong in the drift-checked tables and the Full
  example, so a hand-copied variant in prose (the D5 violation the freeze prevents) fails.

Deliberately *not* tested here: path existence (E3.7), the enforced stage-id vocabulary
(E4.1/E4.5), and anything the loader does not accept — the doc states those contracts but
does not implement them.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from aidw.config import ERROR
from aidw.paths import TargetRepo, toolkit_root
from aidw.stage_registry import DEFAULTS, UnknownWorkflowError, get_workflow
from aidw.target_config import (
    DEFAULT_MAX_REVISIONS,
    GITHUB_KEYS,
    LABEL_KEYS,
    MARKER_FIELDS,
    PATH_FIELDS,
    REPO_FIELDS,
    SOURCE_CONFIG,
    SOURCE_DEFAULT,
    STAGE_KEYS,
    TOP_LEVEL_KEYS,
    TOOLKIT_DEFAULTS,
    WORKFLOW_KEYS,
    ConfigDefaults,
    format_issues,
    load_target_config,
    resolve_config,
)

DOC_PATH = toolkit_root() / "docs" / "specs" / "target-repo-config.md"

#: Every key the loader accepts, taken from the module's own field-name constants rather
#: than re-typed, so a new key the doc forgets (or a stale key the doc keeps) fails here.
DOCUMENTED_KEYS: frozenset[str] = frozenset(
    key
    for group in (
        TOP_LEVEL_KEYS,
        REPO_FIELDS,
        PATH_FIELDS,
        WORKFLOW_KEYS,
        STAGE_KEYS,
        GITHUB_KEYS,
        MARKER_FIELDS,
        LABEL_KEYS,
    )
    for key in group
)

#: E4.6's three stage metadata fields: accepted by ``STAGE_KEYS``, documented as
#: configurable, and validated (the tests below prove the doc's claims).
STAGE_METADATA_KEYS = ("model", "thinking", "timeout_seconds")

#: The expected ``Default`` cell for every documented key, given as a hand-checked vector.
#: Value-bearing keys are derived from ``TOOLKIT_DEFAULTS``/``DEFAULT_MAX_REVISIONS`` — the
#: point is that the *doc* states what the code resolves — while ``unset``/``required``
#: record the absence of a default (see the doc's "Unset, not defaulted" section).
EXPECTED_DEFAULTS: dict[str, str] = {
    # Top level. `schema_version` is required in a file but has no toolkit default, which
    # is exactly the distinction the doc must not blur.
    "schema_version": "unset",
    "requires_toolkit": "unset",
    "max_revisions": f"`{DEFAULT_MAX_REVISIONS}`",
    # 07-C8.3: a resolved boolean whose toolkit default is `false` — the opposite of the
    # declared-only levers below, which document `unset`.
    "require_preflight": "`false`",
    # C1.2's heading pointer has no toolkit default: unset means the two built-in
    # headings only, and the doc must not present it as defaulting to one of them.
    "gates_heading": "unset",
    "repo": "unset",
    "paths": "unset",
    "workflows": "unset",
    "github": "unset",
    # C2.2: the `chains:` block has no toolkit default and is never resolved, so its
    # documented default is `unset` — not a seed and not a shape.
    "chains": "unset",
    # 07-C3.4: the protected-gate lever is declared-only too — absent means "not
    # licensed", so its documented default is `unset`, never `false`.
    "allow_unattended_gates": "unset",
    # repo:
    "base_branch": f"`{TOOLKIT_DEFAULTS.repo.base_branch}`",
    "branch_pattern": f"`{TOOLKIT_DEFAULTS.repo.branch_pattern}`",
    # paths: derived from the seeded defaults; E4.6's `agent_configs_dir` is seeded with
    # nothing, so it is the one path field whose documented default is `unset`.
    **{
        name: f"`{getattr(TOOLKIT_DEFAULTS.paths, name)}`"
        for name in PATH_FIELDS
        if getattr(TOOLKIT_DEFAULTS.paths, name) is not None
    },
    "agent_configs_dir": "unset",
    # G1.3's optional spec directory is the second path field with no default.
    "specs_dir": "unset",
    # workflows: / stage entry
    "stages": "unset",
    "parallel_groups": "unset",
    "id": "required",
    "enabled": "`true`",
    "prompt": "unset",
    "agent": "unset",
    "model": "unset",
    "thinking": "unset",
    "timeout_seconds": "unset",
    # S1.1's path-scoped stage field: optional, and its absence means "unconditional".
    "when_paths": "unset",
    # github: markers / labels. The two containers stay "unset" (a mapping key has no value
    # of its own; its leaves resolve individually), the three marker leaves carry the frozen
    # D5 templates (E6.1), and a label entry's two fields are required.
    "markers": "unset",
    "labels": "unset",
    "parent": f"`{TOOLKIT_DEFAULTS.github.markers.parent}`",
    "child": f"`{TOOLKIT_DEFAULTS.github.markers.child}`",
    "summary": f"`{TOOLKIT_DEFAULTS.github.markers.summary}`",
    "color": "required",
    "description": "required",
}

#: The twelve ``github.labels`` leaves a ``schema_version``-only config resolves from the
#: seeded defaults (E6.1): six names, two fields each.
MINIMAL_LABEL_PATHS = frozenset(
    f"github.labels.{name}.{key}"
    for name in (
        "approve-fix",
        "could-fix",
        "decision-pending",
        "must-fix",
        "review-follow-up",
        "should-fix",
    )
    for key in ("color", "description")
)

MINIMAL_PATHS = frozenset(
    {
        "schema_version",
        "requires_toolkit",
        "max_revisions",
        "require_preflight",
        "repo.base_branch",
        "repo.branch_pattern",
        "paths.roadmap_dir",
        "paths.roadmap_glob",
        "paths.task_prompts_dir",
        "paths.implementation_results_dir",
        "paths.build_results_template",
        "paths.architecture_dir",
        "paths.agent_configs_dir",
        "paths.specs_dir",
        "github.markers.parent",
        "github.markers.child",
        "github.markers.summary",
        *MINIMAL_LABEL_PATHS,
    }
)

FULL_PATHS = frozenset(
    {
        "schema_version",
        "requires_toolkit",
        "max_revisions",
        "require_preflight",
        "repo.base_branch",
        "repo.branch_pattern",
        "paths.roadmap_dir",
        "paths.roadmap_glob",
        "paths.task_prompts_dir",
        "paths.implementation_results_dir",
        "paths.build_results_template",
        "paths.architecture_dir",
        "paths.agent_configs_dir",
        "paths.specs_dir",
        "github.markers.parent",
        "github.markers.child",
        "github.markers.summary",
        "github.labels.review-follow-up.color",
        "github.labels.review-follow-up.description",
        "github.labels.must-fix.color",
        "github.labels.must-fix.description",
        "github.labels.should-fix.color",
        "github.labels.should-fix.description",
        "github.labels.could-fix.color",
        "github.labels.could-fix.description",
        "github.labels.decision-pending.color",
        "github.labels.decision-pending.description",
        "github.labels.approve-fix.color",
        "github.labels.approve-fix.description",
        "workflows.prompt.stages",
        "workflows.implement.stages",
        "workflows.implement.parallel_groups",
    }
)

_YAML_FENCE = re.compile(r"```yaml\n(.*?)```", re.DOTALL)
_FIELD_ROW = re.compile(r"^\|\s*`([a-z_]+)`\s*\|(.+)\|\s*$")


# ---------------------------------------------------------------------------
# Doc reading helpers
# ---------------------------------------------------------------------------


def _doc() -> str:
    return DOC_PATH.read_text(encoding="utf-8")


def _section(doc: str, prefix: str, *, level: int) -> str:
    """The block headed by ``prefix``, up to the next heading of ``level`` or shallower.

    ``level=2`` keeps a ``##`` section's ``###``/``####`` subsections; ``level=3`` stops at
    the next ``#``/``##``/``###`` heading. Raises rather than returning ``""`` when the
    heading is missing, so a renamed section is a loud failure.
    """
    lines = doc.splitlines()
    start = next(
        (index for index, line in enumerate(lines) if line.startswith(prefix)), None
    )
    assert start is not None, f"missing heading {prefix!r} in {DOC_PATH.name}"
    stop = re.compile(rf"^#{{1,{level}}} ")
    for index in range(start + 1, len(lines)):
        if stop.match(lines[index]):
            return "\n".join(lines[start:index])
    return "\n".join(lines[start:])


def _field_rows(section: str) -> dict[str, list[str]]:
    """Every ``| `key` | type | default | effect |`` row, keyed by the key.

    Only rows whose first cell is a bare backticked key count as *documented fields*, which
    is what lets the rejected stage fields appear in prose without counting as accepted.
    """
    rows: dict[str, list[str]] = {}
    for line in section.splitlines():
        match = _FIELD_ROW.match(line)
        if match is None:
            continue
        key = match.group(1)
        cells = [cell.strip() for cell in match.group(2).split("|")]
        assert len(cells) == 3, f"row for {key!r} must have type/default/effect columns"
        assert key not in rows, f"duplicate field row for {key!r}"
        rows[key] = cells
    return rows


def _inventory_rows() -> dict[str, list[str]]:
    return _field_rows(_section(_doc(), "## Field inventory", level=2))


def _example(name: str) -> str:
    """The single ```yaml block under ``### <name>``."""
    section = _section(_doc(), f"### {name}", level=3)
    blocks = _YAML_FENCE.findall(section)
    assert len(blocks) == 1, (
        f"expected exactly one ```yaml block under '### {name}', found {len(blocks)}"
    )
    return blocks[0]


def _load_example(tmp_path: Path, text: str):
    path = tmp_path / "aidw" / "config.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    declared = load_target_config(path)
    errors = [issue.message for issue in declared.issues if issue.level == ERROR]
    assert errors == [], format_issues(declared.issues)
    return declared


def _resolve_example(tmp_path: Path, text: str):
    return resolve_config(_load_example(tmp_path, text))


def _values(resolved) -> dict[str, object]:
    return {path: entry.value for path, entry in resolved.items()}


# ---------------------------------------------------------------------------
# The document's shape: it is the contract, not a placeholder
# ---------------------------------------------------------------------------


def test_doc_is_not_the_placeholder():
    """E3.6's Done-when: the placeholder body is gone, the schema pointer is kept."""
    doc = _doc()

    assert "**Placeholder.**" not in doc
    assert "This document is written in task E3.6" not in doc
    # The machine-readable counterpart stays referenced.
    assert "docs/specs/aidw-config.schema.json" in doc


def _github_section() -> str:
    """The ``### `github:` `` block: the freeze narrative and the pinned default tables."""
    return _section(_doc(), "### `github:`", level=3)


def _prose(section: str) -> str:
    """The section's non-table lines, so a literal in a drift-checked table is not prose."""
    return "\n".join(
        line for line in section.splitlines() if not line.lstrip().startswith("|")
    )


# ---------------------------------------------------------------------------
# E6.4: the freeze narrative a config editor reads before declaring `github:`
# ---------------------------------------------------------------------------


def test_freeze_narrative_precedes_the_marker_and_label_tables():
    """The warning is read first: it sits in the section intro, above the defaults."""
    section = _github_section()

    assert "find_parent_issues" in section
    assert section.index("find_parent_issues") < section.index("#### `github.markers`")
    assert section.index("orphan") < section.index("#### `github.markers`")


def test_freeze_narrative_cites_the_exact_match_lookup_by_symbol():
    """§3.9: parent lookup is an exact match in the *bundled script*, not `aidw/github.py`."""
    section = _github_section()

    assert "find_parent_issues" in section
    assert "prompts/scripts/review-followup/gh.py" in section
    assert "exact string match" in section


def test_freeze_narrative_states_both_rename_failure_modes():
    """E6.4: a renamed marker orphans parents and duplicates issues; a label duplicates too."""
    section = _github_section()

    assert "orphan" in section
    assert "duplicate issue" in section
    assert "parent/child" in section
    # The label path creates, never updates (E6.2), so a rename duplicates rather than edits.
    assert "duplicate label" in section
    assert "never updates an existing label" in section
    # The comment bodies are frozen by strict equality, not by config.
    assert "has_exact_comment" in section
    assert "strict `==`" in section


def test_freeze_narrative_states_why_they_are_config_with_frozen_defaults():
    """D5 + §3.9 + D17: both halves, with the defaults seeded at the loader's literal."""
    section = _github_section()

    assert "config-with-frozen-defaults" in section
    assert "D5" in section
    assert "§3.9" in section
    assert "D17" in section
    assert "TOOLKIT_DEFAULTS.github" in section
    assert "aidw/target_config.py" in section


def test_freeze_narrative_states_the_not_config_scope_boundary():
    """§3.4 has no field for comment bodies or role labels: they are not presented as config."""
    section = _github_section()
    flat = " ".join(section.split())

    assert "**not** config" in flat
    assert "§3.4 has no field" in flat
    assert "prompts/scripts/review-followup/constants.py" in flat
    assert "role-name constants" in flat
    assert "comment bodies" in flat
    # No invented keys: the narrative says plainly there is nothing to declare.
    assert "no field for them" in flat


def test_freeze_narrative_names_the_guard_and_the_out_of_scope_migration():
    """E6.3's golden pins the defaults; §9 makes a live-issue migration out of scope."""
    section = _github_section()

    assert "tests/test_baseline_verbatim_golden.py" in section
    assert "baseline-verbatim" in section
    assert "E6.3" in section
    assert "one-time marker/label" in section
    assert "out of scope" in section
    assert "§9" in section


def test_freeze_narrative_does_not_retype_the_frozen_literals():
    """Requirement 4/D5: prose points at the drift-checked tables, it never copies them."""
    prose = _prose(_github_section())
    markers = TOOLKIT_DEFAULTS.github.markers

    for template in (markers.parent, markers.child, markers.summary):
        assert template is not None
        assert template not in prose, f"re-typed marker template in prose: {template!r}"
    for name, label in TOOLKIT_DEFAULTS.github.labels.items():
        assert label.color not in prose, f"re-typed colour for {name!r} in prose"
        assert label.description not in prose, (
            f"re-typed description for {name!r} in prose"
        )


def test_toolkit_defaults_cross_references_the_freeze_narrative():
    """The seeded `github.*` bullets point back at the warning, not at a bare literal."""
    section = _section(_doc(), "## Toolkit defaults", level=2)

    assert "`github:` section" in section
    assert "orphaned parent/child" in section


def test_doc_states_the_tracked_layout_and_the_no_folder_case():
    """§3.4: `config.yaml` required if the folder exists; *no* folder is valid."""
    doc = _doc()

    assert "config.yaml" in doc
    assert "required if the folder exists" in doc
    assert "conventions.md" in doc
    assert "aidw/prompts/" in doc
    assert "no `aidw/` folder" in doc
    assert "pure defaults" in doc


def test_doc_states_the_read_path_contract_and_the_write_target_exemption():
    """§3.4 + E3.7 + E4.6: every read-path, `architecture_dir` as write-target."""
    doc = _doc()

    for field in (
        "paths.build_results_template",
        "paths.roadmap_dir",
        "paths.task_prompts_dir",
        "paths.implementation_results_dir",
        "paths.agent_configs_dir",
    ):
        assert field in doc
    # G1.3: specs_dir is the explicit third class — a path, but neither.
    assert "paths.specs_dir" in doc
    assert "Neither a read-path nor a write-target" in doc
    assert "write-target" in doc
    assert "paths.architecture_dir" in doc
    # The contract is stated here; the enforcement is E3.7's.
    assert "E3.7" in doc


# ---------------------------------------------------------------------------
# Field inventory: exactly the loader's keys, with the defaults it resolves
# ---------------------------------------------------------------------------


def test_field_inventory_documents_exactly_the_loader_keys():
    """Every accepted key is documented, and no rejected one is documented as a field."""
    rows = _inventory_rows()

    missing = DOCUMENTED_KEYS - set(rows)
    assert not missing, f"undocumented keys: {sorted(missing)}"
    extra = set(rows) - DOCUMENTED_KEYS
    assert not extra, f"documented keys the loader rejects: {sorted(extra)}"
    # The expectation table covers every key too, so a new key needs a default decision.
    assert set(EXPECTED_DEFAULTS) == DOCUMENTED_KEYS


def test_documented_defaults_are_the_toolkit_defaults():
    """The doc's stated defaults equal `TOOLKIT_DEFAULTS` + `DEFAULT_MAX_REVISIONS`."""
    rows = _inventory_rows()

    for key, expected in EXPECTED_DEFAULTS.items():
        assert rows[key][1] == expected, (
            f"{key}: doc says default {rows[key][1]!r}, code resolves {expected!r}"
        )


# ---------------------------------------------------------------------------
# 07-C2.2: schema version 2 and the `chains:` gate
# ---------------------------------------------------------------------------


def test_c22_schema_version_row_documents_v2_and_the_legibility_rationale() -> None:
    """C2.2 req 5: the version table states `2` and *why* the bump exists.

    The value is pinned as a literal (not re-derived from
    ``SUPPORTED_SCHEMA_VERSION``): a later bump must edit the doc deliberately rather
    than have the drift test follow the code silently.
    """
    effect = _inventory_rows()["schema_version"][2]

    assert "`2`" in effect
    assert "chains:" in effect
    # The rationale: legibility, not safety.
    assert "legibility" in effect
    assert "not a safety gate" in effect
    assert "docs/specs/chain-contract.md" in effect


def test_c22_chains_row_documents_type_default_and_the_v2_requirement() -> None:
    """C2.2 req 5: a `chains` row with type `mapping`, default `unset`, gated on v2."""
    type_cell, default_cell, effect_cell = _inventory_rows()["chains"]

    assert type_cell == "mapping"
    assert default_cell == EXPECTED_DEFAULTS["chains"] == "unset"
    assert "schema_version: 2" in effect_cell
    assert "chains" in DOCUMENTED_KEYS
    # The block's shape belongs to C3.1 and the contract, not to this document.
    assert "docs/specs/chain-contract.md" in effect_cell
    assert "C3.1" in effect_cell


# ---------------------------------------------------------------------------
# 07-C3.4: `allow_unattended_gates`, the declared-only protected-gate lever
# ---------------------------------------------------------------------------


def test_c34_allow_unattended_gates_row_documents_type_default_and_its_consumers() -> None:
    """Z47 req 3: one boolean row, default `unset`, naming both consumers and the gate.

    The row is the operator-facing half of the lever, so it has to state all three things a
    reader needs: that `aidw doctor` warns (the accepted cost of widening the boundary),
    that C5.3's loader refuses a protected-gate `approve` without it, and that it is gated
    on `schema_version: 2` like `chains:` — the three claims docs/specs/08-decisions.md §17 Z34/Z47 and
    `docs/specs/chain-contract.md` §7.3 make.
    """
    type_cell, default_cell, effect_cell = _inventory_rows()["allow_unattended_gates"]

    assert type_cell == "boolean"
    assert default_cell == EXPECTED_DEFAULTS["allow_unattended_gates"] == "unset"
    # The doctor WARN, named with its consumer.
    assert "aidw doctor" in effect_cell
    assert "WARN" in effect_cell
    # C5.3's load-time refusal of a protected-gate `approve` without the flag.
    assert "C5.3" in effect_cell
    assert "refused at load" in effect_cell
    # The version gate it shares with `chains:`.
    assert "schema_version: 2" in effect_cell
    # Declared-only: the resolution/`config_hash` promise is stated, not implied.
    assert "config_hash" in effect_cell
    # The three protected gates are named, and `approve-followups` is not protected.
    assert "approve-implementation-pr" in effect_cell
    assert "protected" in effect_cell


# ---------------------------------------------------------------------------
# 07-C1.1: the withdrawn `workflows:` promise
# ---------------------------------------------------------------------------


def test_the_workflows_row_withdraws_the_repo_added_workflow_promise() -> None:
    """07-C1.1: the doc no longer promises that `workflows:` lets a repo add a workflow.

    The loader's open map accepts *any* name, but nothing runs a name with no workflow entry
    point — the five workflows are code — so the honest answer is a `script` step of a chain
    (docs/specs/04-workflows.md §8.6, `docs/specs/chain-contract.md`). The row's type and default cells stay the
    loader's; only the promise and the fix change.
    """
    doc = _doc()
    rows = _inventory_rows()

    # The withdrawn promise, in the doc and therefore in the row.
    assert "add its own workflow" not in doc
    assert "add its own workflow" not in " ".join(rows["workflows"])
    # The cells the loader resolves are unchanged.
    assert rows["workflows"][0] == "mapping, open"
    assert rows["workflows"][1] == EXPECTED_DEFAULTS["workflows"] == "unset"
    # The replacement names the step type that is the real escape hatch, and the contract.
    assert "`script` step" in rows["workflows"][2]
    assert "docs/specs/chain-contract.md" in rows["workflows"][2]


def test_a_repo_declared_workflow_name_has_no_entry_point(tmp_path: Path) -> None:
    """07-C1.1: the withdrawal is honest — an unknown `workflows:` name loads, and runs nothing.

    This is why "add its own workflow" was never true: the open map accepts the key, so the
    loader issues no error, and there is no entry point for the name, so nothing can run it.
    A repo that needs new behaviour declares a `script` step instead.
    """
    path = tmp_path / "aidw" / "config.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "schema_version: 1\n"
        "workflows:\n"
        "  my-own-workflow:\n"
        "    stages:\n"
        "      - id: implement\n",
        encoding="utf-8",
    )

    declared = load_target_config(path)

    # The open map accepts it: no ERROR, and it is declared.
    assert [issue for issue in declared.issues if issue.level == ERROR] == []
    assert "my-own-workflow" in declared.workflows
    # Nothing can run it: the registry's workflow set is closed, and only these six names —
    # the five chain-dispatchable workflows plus 07-C8.4's registry-only `preflight`.
    assert set(DEFAULTS) == {
        "prompt",
        "implement",
        "review",
        "fix",
        "approve",
        "preflight",
    }
    with pytest.raises(UnknownWorkflowError):
        get_workflow("my-own-workflow")


def test_stage_metadata_fields_are_documented_as_configurable():
    """E4.6: `model`/`thinking`/`timeout_seconds` are stage fields, not rejected keys."""
    doc = _doc()
    rows = _inventory_rows()

    assert set(STAGE_METADATA_KEYS) <= set(rows)
    assert set(STAGE_METADATA_KEYS) <= set(STAGE_KEYS)
    # The value spaces are stated, so an operator can write a valid entry from the doc.
    assert "off" in doc and "xhigh" in doc and "max" in doc
    assert "positive integer" in doc
    # The pre-E4.6 "not stage fields" claim is gone.
    assert "not** stage fields" not in doc


def test_when_paths_is_documented_as_a_stage_field_and_loads(tmp_path: Path) -> None:
    """S1.1: the path set the doc documents is one the loader accepts and normalises.

    Proves the doc's claim rather than restating it: a declared `./docs/x/` loads, comes
    back canonical, and survives `to_dict` as the normalised list.
    """
    rows = _inventory_rows()
    assert "when_paths" in rows
    assert "when_paths" in STAGE_KEYS
    assert rows["when_paths"][0] == "list of strings"
    assert "paths-changed" in rows["when_paths"][2]

    path = tmp_path / "aidw" / "config.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "schema_version: 1\n"
        "workflows:\n"
        "  implement:\n"
        "    stages:\n"
        "      - id: update-traceability\n"
        "        when_paths:\n"
        "          - ./docs/traceability/\n"
        "          - docs/rules-coverage\n",
        encoding="utf-8",
    )

    declared = load_target_config(path)

    assert [issue for issue in declared.issues if issue.level == ERROR] == []
    stage = declared.workflows["implement"].stages[0]
    assert stage.when_paths == ["docs/rules-coverage", "docs/traceability"]
    assert declared.to_dict()["workflows"]["implement"]["stages"][0] == {
        "id": "update-traceability",
        "when_paths": ["docs/rules-coverage", "docs/traceability"],
    }


def test_when_paths_documentation_covers_i4_default_and_repo_override_rules() -> None:
    """S1.2: config docs explain I4's literal default and override obligations."""
    doc = _doc()
    rows = _inventory_rows()

    assert "when_paths" in rows
    assert "I4" in rows["when_paths"][2]
    assert "docs/architecture" in doc
    assert "re-list" in doc or "relist" in doc
    assert "custom" in doc and "architecture_dir" in doc


@pytest.mark.parametrize(
    ("key", "value"),
    [
        pytest.param("model", "meta/muse-spark-1.3", id="model"),
        pytest.param("thinking", "xhigh", id="thinking"),
        pytest.param("timeout_seconds", 1800, id="timeout-seconds"),
    ],
)
def test_loader_accepts_the_stage_fields_the_doc_documents(
    tmp_path: Path, key: str, value: object
):
    """Proves the doc's claim instead of restating it: each key loads and round-trips."""
    path = tmp_path / "aidw" / "config.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "schema_version: 1\n"
        "workflows:\n"
        "  implement:\n"
        "    stages:\n"
        f"      - id: implement\n"
        f"        {key}: {value}\n",
        encoding="utf-8",
    )

    declared = load_target_config(path)

    assert [issue for issue in declared.issues if issue.level == ERROR] == []
    stage = declared.workflows["implement"].stages[0]
    assert getattr(stage, key) == value
    assert declared.to_dict()["workflows"]["implement"]["stages"][0] == {
        "id": "implement",
        key: value,
    }


# ---------------------------------------------------------------------------
# Precedence: two layers, both pinned
# ---------------------------------------------------------------------------


def test_value_precedence_order_is_documented():
    """`override > config > default` (then unset), with docs/specs/06-configuration.md §12's flag named."""
    section = _section(_doc(), "### Value resolution", level=3)

    assert "override > config > default > unset" in section
    assert "--max-revisions" in section


def test_prompt_precedence_order_is_documented():
    """The four prompt steps, in order: explicit path → shadow → toolkit → error."""
    section = _section(_doc(), "### Prompt resolution", level=3)

    anchors = [
        "an explicit `prompt:` path",
        "`<target>/aidw/prompts/`",
        "the **toolkit default** prompt",
        "never a silent skip",
    ]
    positions = [section.index(anchor) for anchor in anchors]
    assert positions == sorted(positions), f"prompt precedence out of order: {positions}"
    assert len(set(positions)) == len(anchors)


# ---------------------------------------------------------------------------
# E9.2: the `repo:` leaves' two homes, stated as shipped
# ---------------------------------------------------------------------------

#: Forward-looking phrasing E9.2 reconciled away. The `repo:` consumers read
#: `aidw.paths.TargetRepo`'s dataclass defaults, so a note promising a later wiring of the
#: resolved leaves misdescribes the shipped code.
STALE_WIRING_PHRASES = ("rewire", "until then")

#: The workflows that take their base branch and branch/worktree pattern from the `TargetRepo`
#: dataclass they were handed (EXTRACTION.md §3.4/§3.12).
REPO_LEAF_CONSUMERS = ("implement", "fix", "review", "prompt", "run")


def _assert_repo_dual_home_is_stated(text: str) -> None:
    """The shipped reality: two equal-valued homes, the dataclass as what consumers read."""
    section = _section(text, "## Override precedence", level=2)

    for stale in STALE_WIRING_PHRASES:
        assert stale not in text, f"stale forward-looking phrasing {stale!r} in the doc"

    # Both homes, for both leaves, by symbol, and the test that pins them equal.
    assert "`aidw.paths.TargetRepo`" in section
    assert "TOOLKIT_DEFAULTS" in section
    assert "dataclass defaults" in section
    assert "tests/test_target_config.py" in section
    for leaf in ("repo.base_branch", "repo.branch_pattern"):
        assert leaf in section, f"leaf {leaf!r} not named in the dual-home note"

    # The readers are the workflows, and the resolved leaves have no production reader.
    for workflow in REPO_LEAF_CONSUMERS:
        assert workflow in section, f"consumer {workflow!r} not named in the dual-home note"
    assert "no production code reads the resolved `repo.*` leaves" in section


def test_the_repo_leaves_dual_home_is_stated_as_shipped():
    """E9.2: no `rewire`/`until then`; the `TargetRepo` defaults are the consumers' home."""
    _assert_repo_dual_home_is_stated(_doc())


def test_the_field_inventory_drops_the_forward_looking_effect_note():
    """The Field-inventory intro still names the effect consumer, without a future promise."""
    intro = _section(_doc(), "## Field inventory", level=2)
    section = intro.split("### Top level", 1)[0]

    assert "Effect** names the consumer that reads the field" in section
    for stale in STALE_WIRING_PHRASES:
        assert stale not in section
    assert "`aidw.paths.TargetRepo`" in section


def test_the_documented_two_homes_are_equal_in_the_code():
    """Proves the doc's "equal-valued" claim against the two real homes."""
    assert TargetRepo.base_branch == TOOLKIT_DEFAULTS.repo.base_branch
    assert TargetRepo.branch_pattern == TOOLKIT_DEFAULTS.repo.branch_pattern


def test_the_dual_home_pin_is_not_vacuous():
    """Deleting the shipped-reality statement, or re-adding a promise, fails the pin.

    Metamorphic and deterministic: the doc's current bytes are edited in memory only. The
    paragraph is removed (not replaced) to prove the pin is not satisfied by an empty doc,
    and each stale phrase is re-inserted at the heading to prove the ban is live.
    """
    doc = _doc()
    _assert_repo_dual_home_is_stated(doc)

    section = _section(doc, "## Override precedence", level=2)
    start = section.index("`repo.base_branch` and `repo.branch_pattern` have")
    end = section.index("\n\n", start)
    assert end > start
    doctored = doc.replace(section[start:end], "", 1)
    assert doctored != doc
    with pytest.raises(AssertionError):
        _assert_repo_dual_home_is_stated(doctored)

    for stale in STALE_WIRING_PHRASES:
        doctored = doc.replace("## Override precedence", f"## Override precedence ({stale})", 1)
        assert doctored != doc
        with pytest.raises(AssertionError):
            _assert_repo_dual_home_is_stated(doctored)


# ---------------------------------------------------------------------------
# Worked examples: extracted from the doc, loaded, resolved
# ---------------------------------------------------------------------------


def test_doc_has_exactly_three_yaml_examples():
    """Every ```yaml fence is a worked example the tests below load (no stray snippets)."""
    doc = _doc()

    assert len(_YAML_FENCE.findall(doc)) == 3
    for name in ("Minimal", "Typical", "Full"):
        assert _example(name).strip()


def test_examples_are_pairwise_distinct_and_minimal_is_schema_version_only(
    tmp_path: Path,
):
    minimal = _example("Minimal")
    typical = _example("Typical")
    full = _example("Full")

    assert len({minimal, typical, full}) == 3, "examples must be pairwise distinct"
    # Minimal declares nothing but the schema version — a Typical that duplicates it fails.
    assert _load_example(tmp_path, minimal).to_dict() == {"schema_version": 1}
    assert _load_example(tmp_path, typical).to_dict() != {"schema_version": 1}


def test_minimal_resolves_to_the_mythical_forge_layout(tmp_path: Path):
    """D17/E3.4: `schema_version: 1` alone must produce the full default layout."""
    resolved = _resolve_example(tmp_path, _example("Minimal"))

    assert set(resolved) == MINIMAL_PATHS
    assert _values(resolved) == {
        "schema_version": 1,
        "requires_toolkit": None,
        "max_revisions": 3,
        "require_preflight": False,
        "repo.base_branch": "main",
        "repo.branch_pattern": "{phase}-{task}",
        "paths.roadmap_dir": "docs/tasks",
        "paths.roadmap_glob": "[0-9]* - *.md",
        "paths.task_prompts_dir": "docs/task-prompts",
        "paths.implementation_results_dir": "docs/implementation-results",
        "paths.build_results_template": "docs/implementation-results/TEMPLATE.md",
        "paths.architecture_dir": "docs/architecture",
        "paths.agent_configs_dir": None,
        "paths.specs_dir": None,
        "github.markers.parent": (
            "<!-- mythical-forge-review-followups: pr={pr_url} -->"
        ),
        "github.markers.child": (
            "<!-- mythical-forge-review-follow-up: pr={pr_url} finding={finding_id} -->"
        ),
        "github.markers.summary": (
            "<!-- mythical-forge-review-followups-summary: pr={pr_url} -->"
        ),
        "github.labels.review-follow-up.color": "5319E7",
        "github.labels.review-follow-up.description": (
            "Review-generated task or parent issue"
        ),
        "github.labels.must-fix.color": "B60205",
        "github.labels.must-fix.description": "Blocking review finding",
        "github.labels.should-fix.color": "D93F0B",
        "github.labels.should-fix.description": (
            "Non-blocking but recommended finding"
        ),
        "github.labels.could-fix.color": "FBCA04",
        "github.labels.could-fix.description": (
            "Limited review improvement or simplification"
        ),
        "github.labels.decision-pending.color": "EDEDED",
        "github.labels.decision-pending.description": (
            "Human decision required before implementation"
        ),
        "github.labels.approve-fix.color": "B8D64A",
        "github.labels.approve-fix.description": (
            "Human-approved review follow-up fix"
        ),
    }
    # Provenance: the seeded repo/paths leaves, the budget and the frozen D5 github values
    # come from the defaults; the declared schema version from the file; and only
    # `requires_toolkit`, E4.6's `paths.agent_configs_dir` and G1.3's `paths.specs_dir`
    # (no toolkit default on purpose) are unset.
    for path, entry in resolved.items():
        if path == "schema_version":
            assert entry.source == SOURCE_CONFIG
        elif path in {
            "requires_toolkit",
            "paths.agent_configs_dir",
            "paths.specs_dir",
        }:
            assert entry.source is None, f"{path} must resolve unset"
        else:
            assert entry.source == SOURCE_DEFAULT, f"{path} must resolve from the defaults"


def test_typical_resolves_to_the_same_values_with_configured_provenance(
    tmp_path: Path,
):
    """The D17 example echoes two defaults: same values, `config` provenance for those two."""
    minimal = _resolve_example(tmp_path, _example("Minimal"))
    typical = _resolve_example(tmp_path, _example("Typical"))

    assert _values(typical) == _values(minimal)
    assert set(typical) == set(minimal)
    assert {
        path for path, entry in typical.items() if entry.source == SOURCE_CONFIG
    } == {"schema_version", "repo.base_branch", "paths.roadmap_glob"}


def test_full_example_declares_every_field_and_resolves_from_config(tmp_path: Path):
    """§3.4's own YAML, with `max_revisions` added: every leaf resolves `config`."""
    resolved = _resolve_example(tmp_path, _example("Full"))

    assert set(resolved) == FULL_PATHS
    assert all(entry.source == SOURCE_CONFIG for entry in resolved.values())

    values = _values(resolved)
    assert values["schema_version"] == 1
    assert values["requires_toolkit"] == ">=1.0.0"
    assert values["max_revisions"] == 3
    assert values["require_preflight"] is False
    assert values["repo.base_branch"] == "main"
    assert values["repo.branch_pattern"] == "{phase}-{task}"
    assert values["paths.roadmap_glob"] == "[0-9]* - *.md"
    assert values["paths.build_results_template"] == (
        "docs/implementation-results/TEMPLATE.md"
    )
    assert values["paths.agent_configs_dir"] == "aidw/agent-configs"
    assert values["paths.specs_dir"] == "docs/specs"
    # D5 literals: the marker templates and every label survive verbatim.
    assert values["github.markers.parent"] == (
        "<!-- mythical-forge-review-followups: pr={pr_url} -->"
    )
    assert values["github.markers.child"] == (
        "<!-- mythical-forge-review-follow-up: pr={pr_url} finding={finding_id} -->"
    )
    assert values["github.markers.summary"] == (
        "<!-- mythical-forge-review-followups-summary: pr={pr_url} -->"
    )
    assert values["github.labels.must-fix.color"] == "B60205"
    assert values["github.labels.must-fix.description"] == "Blocking review finding"
    assert values["github.labels.approve-fix.color"] == "B8D64A"
    # The stage model (D12/D13 shape only — the vocabulary is E4.1/E4.5's).
    assert [stage["id"] for stage in values["workflows.prompt.stages"]] == [
        "author",
        "review",
    ]
    implement = values["workflows.implement.stages"]
    assert [stage["id"] for stage in implement] == [
        "implement",
        "test",
        "record",
        "pr",
        "traceability",
        "architecture",
    ]
    traceability = implement[4]
    assert traceability["enabled"] is True
    assert traceability["prompt"] == "aidw/prompts/update-traceability.md"
    assert traceability["agent"] == "implementer"
    assert implement[5]["enabled"] is True
    assert values["workflows.implement.parallel_groups"] == [["test", "architecture"]]


def test_resolving_the_examples_is_pure(tmp_path: Path):
    """No I/O, no aliasing, no mutation of `TOOLKIT_DEFAULTS`; re-resolution is stable."""
    full = _example("Full")

    first = _resolve_example(tmp_path, full)
    second = _resolve_example(tmp_path, full)
    assert first == second
    assert TOOLKIT_DEFAULTS == ConfigDefaults()

    # Mutating a resolved container must not corrupt a later resolution (fresh containers,
    # never an alias of the declared config or the global defaults).
    first["workflows.implement.stages"].value.clear()
    assert _resolve_example(tmp_path, full) == second
    assert TOOLKIT_DEFAULTS == ConfigDefaults()


@pytest.mark.parametrize("name", ["Minimal", "Typical", "Full"])
def test_each_example_loads_with_no_error_issues(tmp_path: Path, name: str):
    """Fail-closed: a fenced example the loader rejects is a broken doc, not a nit."""
    declared = _load_example(tmp_path, _example(name))

    assert [issue for issue in declared.issues if issue.level == ERROR] == []
    assert declared.source_path is not None


# ---------------------------------------------------------------------------
# 07-C2.1: the `aidw.config.yaml` pointer (docs/specs/06-configuration.md §12.1, docs/specs/08-decisions.md §17 Z35,
# docs/specs/chain-contract.md §2.1) — documented here, and not a config key
# ---------------------------------------------------------------------------

POINTER_HEADING = "## The `aidw.config.yaml` pointer"


def _pointer_section() -> str:
    """The pointer's section: its table, its rules, and its refusal wording."""
    return _section(_doc(), POINTER_HEADING, level=2)


def test_the_doc_documents_the_pointer_key_type_default_and_refusal() -> None:
    """Design §17 Z35: type, default and refusal wording are the document's to state."""
    from aidw.paths import AIDW_DIR_KEY, AIDW_POINTER_FILENAME

    section = _pointer_section()
    rows = _field_rows(section)

    assert AIDW_DIR_KEY == "aidw_dir"
    assert f"`{AIDW_DIR_KEY}`" in section
    assert AIDW_POINTER_FILENAME in section
    assert AIDW_DIR_KEY in rows, sorted(rows)
    type_cell, default_cell, effect_cell = rows[AIDW_DIR_KEY]
    # Type: a repo-relative string, absolute wins (the `_target_path` rule).
    assert "string" in type_cell
    assert "repo-relative" in type_cell
    assert "absolute" in type_cell
    # Default: unset — no pointer means the §3.4 `<target>/aidw/` layout.
    assert "unset" in default_cell
    assert "aidw/" in default_cell
    # Effect: the whole convention, not just the config file.
    for member in ("config.yaml", "prompts/", "agent-configs/", "conventions.md"):
        assert member in effect_cell, member


def test_the_pointer_note_states_the_no_fallback_refusal_and_the_provenance_tokens() -> None:
    """The refusal and the doctor vocabulary are stated, not implied."""
    section = _pointer_section()
    flat = " ".join(section.split())

    # Requirement 3 / Z35: one error naming both the pointer file and the missing path.
    assert "no fallback" in flat.lower()
    assert "pointer file" in flat
    assert "missing path" in flat
    # ... and the shape refusals docs/specs/06-configuration.md §12.1 owns.
    assert "unknown key" in flat
    assert "non-string" in flat
    # Requirement 6: doctor's provenance vocabulary.
    for token in ("`pointer`", "`default`", "`absent`"):
        assert token in flat, token


def test_the_pointer_note_states_that_conventions_follow_aidw_dir() -> None:
    """Requirement 4/8: `conventions.md` is part of the relocated convention."""
    section = _pointer_section()
    flat = " ".join(section.split())

    assert "`conventions.md` follows `aidw_dir`" in flat
    # The channel stays the fixed two-source pair, with no `paths.*` key (D16).
    assert "`paths.*` key" in flat
    assert "D16" in flat
    assert "AGENTS.md" in section


def test_the_pointer_default_for_agent_configs_is_documented_against_the_unset_pin() -> None:
    """The pointer *default* is not a `config.yaml` default: the leaf's cell stays unset."""
    rows = _inventory_rows()
    section = _pointer_section()
    flat = " ".join(section.split())

    assert rows["agent_configs_dir"][1] == EXPECTED_DEFAULTS["agent_configs_dir"] == "unset"
    # The pointer's `<aidw_dir>/agent-configs/` default is stated where the pointer is.
    assert "<aidw_dir>/agent-configs/" in flat
    assert "source `default`" in flat
    assert "unset" in flat


def test_the_pointer_key_is_not_a_config_key(tmp_path: Path) -> None:
    """Discovery, not configuration: `aidw_dir` inside `config.yaml` stays an unknown key."""
    from aidw.paths import AIDW_DIR_KEY

    assert AIDW_DIR_KEY not in TOP_LEVEL_KEYS
    assert AIDW_DIR_KEY not in PATH_FIELDS
    assert AIDW_DIR_KEY not in _inventory_rows()

    path = tmp_path / "aidw" / "config.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("schema_version: 1\naidw_dir: docs/aidw\n", encoding="utf-8")

    declared = load_target_config(path)

    errors = [issue.message for issue in declared.issues if issue.level == ERROR]
    assert any(f"unknown key `{AIDW_DIR_KEY}`" in message for message in errors), errors
