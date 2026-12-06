"""Consistency checks pinning ``docs/specs/workflow-stages.md`` to the stage registry.

The document is the operator's index into every stage of every workflow — what it runs, with
which agent, prompt, variables, condition and context. Its executable half is this module,
following ``tests/test_target_repo_config_doc.py``: the doc is read from the toolkit root and
asserted against ``aidw.stage_registry``, so a registry edit the doc does not follow fails the
suite instead of misleading a reader.

Pinned here, table by table:

- the documented workflow set is exactly ``stage_registry.DEFAULTS`` — a sixth workflow, or a
  renamed one, fails;
- each workflow's **stage inventory** rows match its definition **in order** (static, then loop
  head/body/tail, then post-loop) on every field the doc claims: id, runtime-name template,
  agent, prompt file, positional variables, ``when=`` condition and the context block kind;
- the id vocabulary is exactly ``STAGE_IDS`` plus the loop-internal labels (never the
  illustrative semantic ids of §3.4), each with its core / repo-optional / loop-internal
  classification — derived with ``validate_stage_list``'s own rule, so the two cannot disagree —
  and the workflows it appears in;
- the condition and context tables name exactly the tokens the registry can emit, so a new
  ``when=`` or a new ``extra=``/``brief=`` cannot be added silently;
- the gates table matches each workflow module's gate constants, so a renamed gate fails here
  rather than in an operator's transcript;
- every prompt file the tables name is in ``inventory.REQUIRED_PROMPTS``, so a prompt rename
  cannot leave a stale reference in the reference document;
- ``README.md``'s ``aidw implement`` stage block lists exactly the registry's ``implement``
  static chain in order — it had drifted by two stages (``I8``, ``I7``) before this test, and
  the same check is what keeps X1.2's ``I9`` in its run position (between ``I8`` and ``I7``);
- the chain section's **step-type** table is exactly ``chain_registry.STEP_TYPES`` in declared
  order, each row pointing at its contract §3.x refusal table instead of reprinting it, and its
  **token-family** table is exactly ``chain.RESOLVERS``' three keys with the ``builtin`` row
  naming all five ``chain_registry.BUILTIN_TOKENS`` and deferring each token's ``Unmet when``
  to contract §5.4 — both under a seeded drop/rename sweep, so neither passes vacuously.

Deliberately *not* tested: the prose ("what each stage does"), which is semantic and belongs to
``design.md`` §8 and the prompt files; the ASCII flow blocks, which are notation rather than
data; and the behaviour of any stage — the workflows' own tests own that.
"""

from __future__ import annotations

import random
import re
from collections.abc import Sequence
from pathlib import Path

import pytest

from aidw.findings import MANIFEST_EXTRA
from aidw.inventory import REQUIRED_PROMPTS
from aidw.paths import toolkit_root
from aidw.stage_registry import (
    BRIEF_DELTA,
    BRIEF_RECONCILE,
    DEFAULTS,
    FIX_TEST_CONTEXT_EXTRA,
    PROMPT_FIX_BLOCKING,
    PROMPT_FIX_COULD_FIX,
    PROMPT_FIX_FALLBACK,
    PROMPT_RECONCILE,
    REPO_OPTIONAL_IDS,
    STAGE_IDS,
    TEST_CONTEXT_EXTRA,
    WHEN_BLOCKING,
    WHEN_COULD_FIX,
    WHEN_EVIDENCE_GREEN,
    WHEN_FINDINGS,
    WHEN_PATHS_CHANGED,
    WHEN_UNPARSEABLE,
    StageDefinition,
    get_workflow,
    stages_by_id,
)

DOC_PATH = toolkit_root() / "docs" / "specs" / "workflow-stages.md"

#: The loop-internal labels: ids the expansion emits that are not ``STAGE_IDS`` members
#: (§3.5 keeps the flat vocabulary closed; ``P2``'s fix/reconcile stages are loop labels).
LOOP_LABELS = frozenset(
    {PROMPT_FIX_BLOCKING, PROMPT_FIX_COULD_FIX, PROMPT_FIX_FALLBACK, PROMPT_RECONCILE}
)

#: The documented label for each context block the registry can attach, by identity of the
#: constant the definition carries. ``P2``'s brief is listed although round 1 suppresses it:
#: the *declaration* is what the table records, and the prose states the round-1 exception.
CONTEXT_LABELS: dict[str, str] = {
    TEST_CONTEXT_EXTRA: "stage context",
    FIX_TEST_CONTEXT_EXTRA: "stage context",
    MANIFEST_EXTRA: "manifest pointer",
}
BRIEF_LABELS: dict[str, str] = {
    BRIEF_DELTA: "delta brief",
    BRIEF_RECONCILE: "reconcile brief",
}
NONE = "—"


# --------------------------------------------------------------------------- #
# Reading the document
# --------------------------------------------------------------------------- #


def _doc() -> str:
    return DOC_PATH.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """The lines under ``heading`` up to the next heading of any level."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.strip() == heading:
            break
    else:  # pragma: no cover - a missing heading is the failure, named
        pytest.fail(f"docs/specs/workflow-stages.md has no heading {heading!r}")
    body: list[str] = []
    for line in lines[index + 1 :]:
        if line.startswith("#"):
            break
        body.append(line)
    return "\n".join(body)


def _table(section: str) -> list[list[str]]:
    """The first markdown table in ``section`` as rows of raw cells (header included)."""
    rows: list[list[str]] = []
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            if rows:
                break
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        # The ``|---|---|`` separator carries no data; ``-``/``:``/space only.
        if all(cell and set(cell) <= set("-: ") for cell in cells):
            continue
        rows.append(cells)
    if not rows:  # pragma: no cover - a missing table is the failure, named
        pytest.fail("expected a markdown table in this section of docs/specs/workflow-stages.md")
    return rows


def _plain(cell: str) -> str:
    """A cell's value with its markdown code ticks and padding removed."""
    return cell.replace("`", "").strip()


def _rows(section: str) -> list[list[str]]:
    """A section's first table as data rows, its header row dropped."""
    return _table(section)[1:]


# --------------------------------------------------------------------------- #
# The registry's side of each table
# --------------------------------------------------------------------------- #


def _definitions(workflow: str) -> list[StageDefinition]:
    """Every stage of ``workflow`` in plan order: static, loop head/body/tail, post-loop."""
    definition = get_workflow(workflow)
    found = list(definition.stages)
    if definition.loop is not None:
        found.extend(definition.loop.head)
        found.extend(definition.loop.body)
        found.extend(definition.loop.tail)
    found.extend(definition.post_loop)
    return found


def _context_label(stage: StageDefinition) -> str:
    """The documented context label for a stage's ``extra``/``brief``, or ``—``."""
    if stage.brief:
        assert not stage.extra, f"{stage.id} carries both extra and brief"
        label = BRIEF_LABELS.get(stage.brief)
        assert label is not None, (
            f"{stage.id} carries a brief this document does not label: {stage.brief!r}"
        )
        return label
    if stage.extra:
        label = CONTEXT_LABELS.get(stage.extra)
        assert label is not None, (
            f"{stage.id} carries an extra this document does not label: {stage.extra!r}"
        )
        return label
    return NONE


def _expected_rows(workflow: str) -> list[list[str]]:
    return [
        [
            stage.id,
            stage.name,
            stage.agent,
            stage.prompt_file,
            ", ".join(stage.variables) or NONE,
            stage.when or NONE,
            _context_label(stage),
        ]
        for stage in _definitions(workflow)
    ]


def _kind_of(workflow: str, stage_id: str) -> str:
    """A stage's kind, derived exactly as ``validate_stage_list`` classifies it."""
    definition = get_workflow(workflow)
    static_ids = {item.id for item in definition.stages}
    post_loop_ids = {item.id for item in definition.post_loop}
    loop_ids = set(stages_by_id(workflow)) - static_ids - post_loop_ids
    if stage_id in loop_ids:
        return "loop-internal"
    if stage_id in REPO_OPTIONAL_IDS:
        return "repo-optional"
    return "core"


def _workflows_by_id() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for workflow in DEFAULTS:
        for stage in _definitions(workflow):
            found.setdefault(stage.id, set()).add(workflow)
    return found


def _kinds_by_id() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for workflow in DEFAULTS:
        for stage in _definitions(workflow):
            found.setdefault(stage.id, set()).add(_kind_of(workflow, stage.id))
    return found


# --------------------------------------------------------------------------- #
# The document's side
# --------------------------------------------------------------------------- #


def _inventory_section(workflow: str) -> str:
    return _section(_doc(), f"### `{workflow}` — stage inventory")


def _documented_inventory(workflow: str) -> list[list[str]]:
    table = _table(_inventory_section(workflow))
    assert [cell.lower() for cell in table[0]] == [
        "id",
        "runtime name",
        "agent",
        "prompt",
        "variables",
        "runs when",
        "context",
    ], f"unexpected `{workflow}` inventory header: {table[0]}"
    rows = table[1:]
    for row in rows:
        assert len(row) == 7, (
            f"`{workflow}` inventory row for {row[0]} must have 7 columns, got {len(row)}: {row}"
        )
    return [[_plain(cell) for cell in row] for row in rows]


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #


def test_document_exists_and_names_its_drift_guard() -> None:
    """The reference is shipped and says what keeps it true."""
    assert DOC_PATH.is_file()
    doc = _doc()
    assert "tests/test_workflow_stages_doc.py" in doc
    assert "docs/specs/target-repo-config.md" in doc or "target-repo-config.md" in doc


def test_workflow_set_is_the_registry() -> None:
    """One ``### `<workflow>` — stage inventory`` section per registered workflow, no more."""
    doc = _doc()
    documented = set(
        re.findall(r"^### `([A-Za-z0-9_-]+)` — stage inventory$", doc, re.MULTILINE)
    )
    assert documented == set(DEFAULTS), (
        "documented workflow inventories differ from stage_registry.DEFAULTS: "
        f"missing={set(DEFAULTS) - documented}, extra={documented - set(DEFAULTS)}"
    )


@pytest.mark.parametrize("workflow", sorted(DEFAULTS))
def test_stage_inventory_matches_the_registry(workflow: str) -> None:
    """Every field the tables claim, for every stage, in plan order."""
    documented = _documented_inventory(workflow)
    expected = _expected_rows(workflow)
    assert documented == expected, (
        f"`{workflow}` stage inventory drifted from aidw/stage_registry.py\n"
        f"documented: {documented}\nexpected:   {expected}"
    )


def test_id_vocabulary_is_closed_and_classified() -> None:
    """The id table is exactly the flat vocabulary plus the loop labels, correctly classified."""
    rows = _rows(_section(_doc(), "### The stage ids"))
    documented = {_plain(row[0]) for row in rows}
    assert documented == set(STAGE_IDS) | LOOP_LABELS, (
        "documented stage ids differ from STAGE_IDS plus the loop-internal labels: "
        f"missing={set(STAGE_IDS) | LOOP_LABELS - documented}, "
        f"extra={documented - (set(STAGE_IDS) | LOOP_LABELS)}"
    )

    for row in rows:
        stage_id = _plain(row[0])
        kind = _plain(row[1])
        workflows = {part.strip() for part in _plain(row[2]).split(",") if part.strip()}
        assert workflows == _workflows_by_id()[stage_id], (
            f"stage `{stage_id}` is documented for {sorted(workflows)} but the registry runs "
            f"it in {sorted(_workflows_by_id()[stage_id])}"
        )
        assert {kind} == _kinds_by_id()[stage_id], (
            f"stage `{stage_id}` is documented as {kind} but classified "
            f"{sorted(_kinds_by_id()[stage_id])} by validate_stage_list's rule"
        )


def test_every_stage_id_is_one_kind_in_every_workflow() -> None:
    """A shared id (``I7``, ``A1``) must not change kind between workflows."""
    for stage_id, kinds in _kinds_by_id().items():
        assert len(kinds) == 1, (
            f"stage `{stage_id}` is {sorted(kinds)} in different workflows; the id table can "
            "only document one kind, so the registry must not disagree with itself"
        )


def test_condition_table_names_exactly_the_declarable_tokens() -> None:
    """A new ``when=`` token must be documented before it can ship."""
    rows = _rows(_section(_doc(), "### Conditions"))
    documented = {_plain(row[0]) for row in rows}
    expected = {
        WHEN_FINDINGS,
        WHEN_BLOCKING,
        WHEN_COULD_FIX,
        WHEN_UNPARSEABLE,
        WHEN_EVIDENCE_GREEN,
        WHEN_PATHS_CHANGED,
    }
    assert documented == expected, (
        f"condition tokens drifted: missing={expected - documented}, "
        f"extra={documented - expected}"
    )


def test_i4_documents_the_paths_changed_condition_and_default() -> None:
    """S1.2: the operator index exposes I4's carried condition and default prefix."""
    rows = _documented_inventory("implement")
    i4 = next(row for row in rows if row[0] == "I4")
    assert i4[5] == "paths-changed"

    implement = _section(_doc(), "## `aidw implement` — implement a task prompt and open the PR")
    assert "I4" in implement
    assert "docs/architecture" in implement
    assert "doctor" in implement


def test_context_table_names_exactly_the_context_blocks() -> None:
    """The labels the prose uses and the kinds the registry attaches are the same set."""
    rows = _rows(_section(_doc(), "### Context blocks"))
    documented = {_plain(row[0]) for row in rows}
    used = set(CONTEXT_LABELS.values()) | set(BRIEF_LABELS.values())
    assert documented == used, (
        f"context blocks drifted: missing={used - documented}, extra={documented - used}"
    )


def test_gates_table_matches_the_workflow_constants() -> None:
    """Renaming a gate in a workflow module without the reference fails here."""
    from aidw.workflows import approve as approve_workflow
    from aidw.workflows import fix as fix_workflow
    from aidw.workflows import implement as implement_workflow
    from aidw.workflows import prompt as prompt_workflow

    expected = {
        "prompt": {prompt_workflow.GATE},
        "implement": {implement_workflow.GATE},
        "review": set(),
        "fix": {fix_workflow.GATE_FOLLOWUPS, fix_workflow.GATE_FIX_PR},
        "approve": {approve_workflow.GATE},
        # 07-C8.4: the merged preflight PR is the approval, so the workflow records no gate.
        "preflight": set(),
    }

    rows = _rows(_section(_doc(), "## Gates"))
    documented: dict[str, set[str]] = {}
    for row in rows:
        workflow = _plain(row[0])
        assert workflow in DEFAULTS, f"gates table names unknown workflow `{workflow}`"
        cell = row[1]
        documented[workflow] = (
            set() if _plain(cell).lower() == "none" else set(re.findall(r"`([^`]+)`", cell))
        )

    assert documented == expected, (
        "gates table drifted from the workflow modules' gate constants\n"
        f"documented: {documented}\nexpected:   {expected}"
    )


def test_documented_prompt_files_are_shipped_and_required() -> None:
    """Every prompt file the tables name is in the toolkit's required inventory."""
    named: set[str] = set()
    for workflow in DEFAULTS:
        rows = _table(_inventory_section(workflow))
        for row in rows:
            for cell in row:
                named.update(re.findall(r"[\w-]+\.md", cell))
    assert named, "no prompt files found in the inventory tables"
    unknown = named - set(REQUIRED_PROMPTS)
    assert not unknown, (
        f"docs/specs/workflow-stages.md names prompts missing from REQUIRED_PROMPTS: {sorted(unknown)}"
    )


def test_name_keyed_workflows_are_the_documented_ones() -> None:
    """`prompt`/`fix` plan a repo-added stage but never run it; the doc must say which."""
    from aidw.runner import _NAME_KEYED_WORKFLOWS

    section = _section(_doc(), "## Declaring stages in a target repo")
    lines = section.splitlines()
    start = next(
        (i for i, line in enumerate(lines) if line.startswith("- **Repo-added stages run in")),
        None,
    )
    assert start is not None, "the repo-added-stage caveat is missing"

    bullet: list[str] = [lines[start]]
    for line in lines[start + 1 :]:
        if line.startswith("- ") or not line.strip():
            break
        bullet.append(line)
    text = " ".join(bullet)
    runs, _, stops = text.partition("not in")

    walkers = set(DEFAULTS) - _NAME_KEYED_WORKFLOWS
    for workflow in sorted(walkers):
        assert f"`{workflow}`" in runs, (
            f"`{workflow}` walks the plan and runs a repo-added stage, but the doc does not "
            "list it on the running side of the caveat"
        )
    for workflow in sorted(_NAME_KEYED_WORKFLOWS):
        assert f"`{workflow}`" in stops, (
            f"`{workflow}` is name-keyed and never runs a repo-added stage, but the doc does "
            "not list it on the not-running side of the caveat"
        )


def test_default_parallel_pair_is_documented() -> None:
    """``implement``'s default ``parallel_groups`` is the safe pair the doc claims."""
    pair = get_workflow("implement").parallel_groups
    assert pair, "implement must still declare its default parallel pair"
    doc = _doc()
    for group in pair:
        for member in group:
            assert member in doc, f"default parallel member `{member}` is undocumented"


def test_fix_inventory_names_the_commit_stage_after_the_tick() -> None:
    """05-P1.1: the doc leads with `F5` right after `I7`, and no longer says nothing commits.

    The table-order check above already fails when the row is missing or moved; this pins
    the two claims a reader acts on — the commit stage's position in the inventory, and the
    reversed "no stage of `fix` commits" sentence — so the operator guide cannot keep
    telling them their fixes stay uncommitted.
    """
    rows = _documented_inventory("fix")
    ids = [row[0] for row in rows]
    assert ids[-2:] == ["I7", "F5"], ids

    section = _section(_doc(), "### `fix` — stage inventory")
    assert "No stage of `fix` commits" not in section
    assert "F5" in section and "commit-and-push" in section
    # The paragraph after the table states the boundary, not the old one.
    body = _doc()[_doc().index("### `fix` — stage inventory") :]
    assert "`F5` is the only stage of `fix` that commits" in body
    assert "stays uncommitted" not in body.split("## `aidw approve-followups`")[0]


# --------------------------------------------------------------------------- #
# The chain section (07-C7.1c): step types and token families are the definitions'
# --------------------------------------------------------------------------- #

CHAIN_HEADING = "## Chains (`aidw run`)"

STEP_TYPE_HEADER = ["step type", "execution model", "load-time refusals"]
TOKEN_FAMILY_HEADER = ["token family", "form", "resolved from"]

#: The contract section each step type's load-time refusal table lives in (§3.1–§3.3). The
#: chain section **points** at these and never reprints them: the tables themselves are pinned
#: in both directions by ``tests/test_chain_contract_tables.py``.
STEP_TYPE_REFUSAL_ANCHOR: dict[str, str] = {
    "workflow": "./chain-contract.md#31-workflow-step",
    "gate": "./chain-contract.md#32-gate-step",
    "script": "./chain-contract.md#33-script-step",
}

#: Seeded drop/rename sweep for the two chain tables (AGENTS.md "Tests": pytest only, no
#: ``hypothesis``), the shape of ``tests/test_chain_contract_tables.py``'s dropped-row case.
CHAIN_DOC_PROPERTY_SEED = 20270103
CHAIN_DOC_PROPERTY_RUNS = 24

#: The contract's refusal tables are seat-keyed; a seat or that header in the chain section is
#: a reprint, which is what this section must never become (contract §3.1–§3.3 own them).
REFUSAL_TABLE_HEADER = "| rule | seat | exit | pinned by |"
REFUSAL_TABLE_SEAT = "chains.<chain>.steps[i]"


def _chain_section(doc: str) -> str:
    """The ``## Chains`` section **including** its ``###`` subsections, up to the next ``##``."""
    lines = doc.splitlines()
    for index, line in enumerate(lines):
        if line.strip() == CHAIN_HEADING:
            break
    else:  # pragma: no cover - a missing heading is the failure, named
        pytest.fail(f"docs/specs/workflow-stages.md has no heading {CHAIN_HEADING!r}")
    body: list[str] = []
    for line in lines[index + 1 :]:
        if line.startswith("## "):
            break
        body.append(line)
    return "\n".join(body)


def _tables(section: str) -> list[list[list[str]]]:
    """Every markdown table in ``section`` as rows of raw cells, each header included."""
    tables: list[list[list[str]]] = []
    rows: list[list[str]] = []
    for line in section.splitlines():
        stripped = line.strip()
        if stripped.startswith("|"):
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if all(cell and set(cell) <= set("-: ") for cell in cells):
                continue
            rows.append(cells)
            continue
        if rows:
            tables.append(rows)
            rows = []
    if rows:
        tables.append(rows)
    return tables


def _table_for(section: str, header: Sequence[str]) -> list[list[str]]:
    """The one table in ``section`` whose header row is ``header``, data rows only."""
    for table in _tables(section):
        if [cell.lower() for cell in table[0]] == [cell.lower() for cell in header]:
            return table[1:]
    pytest.fail(
        "docs/specs/workflow-stages.md's chain section has no table headed "
        f"{list(header)!r}"
    )


def _step_type_violations(section: str, step_types: Sequence[str]) -> list[str]:
    """What the step-type table gets wrong against ``STEP_TYPES`` (pure, no I/O)."""
    rows = _table_for(section, STEP_TYPE_HEADER)
    documented = [_plain(row[0]) for row in rows]
    violations: list[str] = []
    if documented != list(step_types):
        violations.append(
            f"documented step types {documented} != chain_registry.STEP_TYPES {list(step_types)}"
        )
    for row in rows:
        name = _plain(row[0])
        cells = " ".join(row[1:])
        if not _plain(row[1]):
            violations.append(f"`{name}` row carries no execution model")
        anchor = STEP_TYPE_REFUSAL_ANCHOR.get(name)
        if anchor is None or anchor not in cells:
            violations.append(f"`{name}` row does not point at its contract §3.x refusal table")
        if "refusal" not in cells.lower():
            violations.append(f"`{name}` row does not name the refusal table it defers to")
    # Never a reprint: the contract's tables are seat-keyed, and no seat is this document's.
    if REFUSAL_TABLE_HEADER in section or REFUSAL_TABLE_SEAT in section:
        violations.append("the chain section reprints a contract refusal table")
    return violations


def _token_family_violations(
    section: str, families: Sequence[str], builtins: Sequence[str]
) -> list[str]:
    """What the token-family table gets wrong against ``RESOLVERS``/``BUILTIN_TOKENS``."""
    rows = _table_for(section, TOKEN_FAMILY_HEADER)
    documented = [_plain(row[0]) for row in rows]
    violations: list[str] = []
    if documented != list(families):
        violations.append(
            f"documented token families {documented} != chain.RESOLVERS keys {list(families)}"
        )
    for row in rows:
        if not _plain(row[1]) or not _plain(row[2]):
            violations.append(f"`{_plain(row[0])}` row has an empty form or source cell")

    builtin_rows = [row for row in rows if _plain(row[0]) == "builtin"]
    if len(builtin_rows) != 1:
        violations.append(
            f"the token table carries {len(builtin_rows)} `builtin` rows; expected exactly one"
        )
        return violations

    builtin_row = builtin_rows[0]
    named = [
        candidate
        for cell in builtin_row
        for candidate in re.findall(r"`([^`]+)`", cell)
        if candidate in set(builtins)
    ]
    if named != list(builtins):
        violations.append(
            f"the `builtin` row names {named} != BUILTIN_TOKENS {list(builtins)}"
        )
    deferral = " ".join(builtin_row[1:])
    if "Unmet when" not in deferral:
        violations.append("the `builtin` row does not name the contract's `Unmet when` column")
    if "§5.4" not in deferral or "chain-contract.md" not in deferral:
        violations.append("the `builtin` row does not defer `Unmet when` to contract §5.4")
    return violations


def _drop_first_column_row(section: str, name: str) -> str:
    """``section`` with the table row whose first cell is ``name`` removed (the mutation)."""
    lines = section.splitlines()
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        if _plain(stripped.strip("|").split("|")[0]) == name:
            return "\n".join(lines[:index] + lines[index + 1 :])
    pytest.fail(f"docs/specs/workflow-stages.md's chain section has no row for `{name}`")


def test_chain_step_type_table_is_step_types_in_declared_order() -> None:
    """One row per step type, in ``STEP_TYPES`` order, pointing at §3.x — never a reprint."""
    from aidw.chain_registry import STEP_TYPES

    section = _chain_section(_doc())
    violations = _step_type_violations(section, STEP_TYPES)
    assert not violations, (
        "docs/specs/workflow-stages.md's chain step-type table drifted from "
        f"aidw/chain_registry.py:STEP_TYPES: {violations}"
    )


def test_chain_token_family_table_is_the_resolver_registration() -> None:
    """Three rows, one per ``RESOLVERS`` family, the `builtin` one naming all five tokens."""
    from aidw.chain_registry import BUILTIN_TOKENS
    from aidw.workflows.chain import RESOLVERS

    section = _chain_section(_doc())
    violations = _token_family_violations(section, tuple(RESOLVERS), BUILTIN_TOKENS)
    assert not violations, (
        "docs/specs/workflow-stages.md's chain token-family table drifted from "
        f"aidw/workflows/chain.py:RESOLVERS or BUILTIN_TOKENS: {violations}"
    )


def test_the_chain_tables_are_not_vacuous_under_a_seeded_drop_or_rename() -> None:
    """Seeded sweep (``seed``, ``numRuns`` pinned): both checks are sensitive at every row.

    For a sampled table and row, dropping the documented row *and* renaming the definition it
    documents must each report a violation. A table that merely listed plausible names would
    pass the equality checks above and fail here. The checkers are also pure: they take the
    section text and the definitions, answer the same way twice and mutate neither.
    """
    from aidw.chain_registry import BUILTIN_TOKENS, STEP_TYPES
    from aidw.workflows.chain import RESOLVERS

    section = _chain_section(_doc())
    step_types = tuple(STEP_TYPES)
    families = tuple(RESOLVERS)
    assert _step_type_violations(section, step_types) == []
    assert _token_family_violations(section, families, BUILTIN_TOKENS) == []
    assert _step_type_violations(section, step_types) == []
    assert step_types == tuple(STEP_TYPES) and families == tuple(RESOLVERS)

    rng = random.Random(CHAIN_DOC_PROPERTY_SEED)
    for _ in range(CHAIN_DOC_PROPERTY_RUNS):
        if rng.random() < 0.5:
            index = rng.randrange(len(step_types))
            dropped = _drop_first_column_row(section, step_types[index])
            assert _step_type_violations(dropped, step_types), ("dropped", index)
            renamed = list(step_types)
            renamed[index] = renamed[index] + "-renamed"
            assert _step_type_violations(section, renamed), ("renamed", index)
            continue
        index = rng.randrange(len(families))
        dropped = _drop_first_column_row(section, families[index])
        assert _token_family_violations(dropped, families, BUILTIN_TOKENS), ("dropped", index)
        renamed = list(families)
        renamed[index] = renamed[index] + "-renamed"
        assert _token_family_violations(section, renamed, BUILTIN_TOKENS), ("renamed", index)


def test_readme_implement_block_lists_the_registry_chain() -> None:
    """the operator guide's ``aidw implement`` block matches the static chain, in order."""
    readme = (toolkit_root() / "README.md").read_text(encoding="utf-8")
    block = re.search(
        r"```text\n(.*?)```",
        readme[readme.index("### `aidw implement`") :],
        re.DOTALL,
    )
    assert block is not None, "README has no rendered `aidw implement` stage block"

    listed = [
        (match.group(1), match.group(2))
        for match in re.finditer(r"^([A-Z]\d+)\s+(\S+)", block.group(1), re.MULTILINE)
    ]
    expected = [(stage.id, stage.name) for stage in get_workflow("implement").stages]
    assert listed == expected, (
        "README's `aidw implement` block drifted from the registry's static chain\n"
        f"listed:   {listed}\nexpected: {expected}"
    )
