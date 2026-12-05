"""Contract tests for ``aidw/specs.py`` — G1.3's numbered spec-document filename rule.

``spec_document_number`` moved here from ``aidw/workflows/prompt.py`` (M1.1, docs/specs/02-architecture.md §4, docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z23) so that ``aidw doctor`` no longer reaches into a workflow for its only shared
symbol. These tests pin the pure predicate itself — its exact accepted shape, its
case-sensitivity, the `` - `` separator requirement, totality over arbitrary input and its
determinism — plus the layering contract the move exists to establish:

- **one copy**: ``aidw.doctor`` and ``aidw.workflows.prompt`` both hold *the same object*
  imported from here, so a second glob can never disagree with the resolver;
- **one direction**: ``aidw/specs.py`` imports nothing from ``aidw.workflows``, and no
  ``aidw`` module imports a symbol from ``aidw.workflows.prompt`` — the roadmap Notes'
  ``grep -r "from aidw.workflows.prompt" aidw/`` returning nothing.

The pinned property sweep (``SPECS_PROPERTY_SEED`` / ``SPECS_PROPERTY_NUM_RUNS``) replaces
``hypothesis``, which the repo does not depend on (AGENTS.md "Tests"): a seeded ``random``
generator plus a fixed run count, no shrinking, fully reproducible.
"""

from __future__ import annotations

import ast
import inspect
import random
from pathlib import Path

from aidw import doctor, specs
from aidw.specs import _SPEC_DOCUMENT_RE, spec_document_number
from aidw.workflows import prompt as prompt_workflow

#: Pinned seed and run count (AGENTS.md "Tests": pytest only, no ``hypothesis``, so a
#: reproducible sample is the generator and there is no shrinking).
SPECS_PROPERTY_SEED = 20261201
SPECS_PROPERTY_NUM_RUNS = 60

#: The repo root, for the layering scan: ``tests/`` and ``aidw/`` are siblings.
REPO_ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Hand-calculated contract cases (docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z22)
# ---------------------------------------------------------------------------


def test_the_public_signature_is_unchanged() -> None:
    """The move preserves the callable contract from ``aidw.workflows.prompt``."""
    signature = inspect.signature(spec_document_number)
    assert list(signature.parameters) == ["name"]
    assert signature.parameters["name"].annotation == "str"
    assert signature.return_annotation == "str | None"


def test_the_task_prompt_examples_are_the_rule() -> None:
    """The four cases the task prompt states, each computed by hand from ``_SPEC_DOCUMENT_RE``."""
    assert spec_document_number("Design 4 - Story.md") == "4"
    assert spec_document_number("Design 20.1 - Sub.md") == "20.1"
    assert spec_document_number("Design draft.md") is None
    # Case-sensitive, because the citation token it must agree with is: a lowercase
    # ``design 4 - ...`` is not a ``Design N`` document and is never resolved.
    assert spec_document_number("design 4 - Lowercase.md") is None


def test_the_separator_and_the_anchors_are_part_of_the_rule() -> None:
    """``Design <number> - `` is literal: a missing separator or a prefixed string fails closed."""
    # No `` - `` after the number: not the documented filename shape.
    assert spec_document_number("Design 4.md") is None
    assert spec_document_number("Design 4 Story.md") is None
    # Anchored at the start: a directory prefix or prose before ``Design`` cannot match.
    assert spec_document_number("specs/Design 4 - Story.md") is None
    assert spec_document_number("see Design 4 - Story.md") is None
    # A number must be the whole dotted token: junk glued to it is not a number.
    assert spec_document_number("Design 4A - Story.md") is None
    assert spec_document_number("Design - 4 - Story.md") is None
    # A lettered sub-part label is a *section* rule, not a filename rule (Z22 decision).
    assert spec_document_number("Design 5.3A - Lettered.md") is None
    # An empty name is ``None``, never an exception: the rule fails closed.
    assert spec_document_number("") is None


def test_the_returned_number_is_the_matched_text_verbatim() -> None:
    """The predicate reports the number as written — no padding, stripping or canonicalising.

    Canonicalisation belongs to the resolver (``_canonical_number`` in the prompt workflow);
    this predicate is the filename rule only, so ``Design 04`` reports ``"04"``.
    """
    assert spec_document_number("Design 04 - Padded.md") == "04"
    assert spec_document_number("Design 0 - Zero.md") == "0"


def test_the_predicate_is_pure_and_deterministic() -> None:
    """No mutation of the (immutable) input, no I/O, and the same input twice gives the same result.

    Purity is asserted structurally: the function takes one ``str`` and returns ``str |
    None``, so it cannot mutate its argument, and a repeated call over a name that names no
    file on disk proves no filesystem lookup is involved.
    """
    name = "Design 7 - Not on disk.md"
    first = spec_document_number(name)
    second = spec_document_number(name)
    assert first == second == "7"
    assert name == "Design 7 - Not on disk.md"  # the argument is unchanged
    # A name that would resolve to a real file is treated exactly like one that would not.
    assert spec_document_number("README.md") is None


# ---------------------------------------------------------------------------
# One copy, one direction (M1.1's layering contract; docs/specs/02-architecture.md §4, docs/specs/08-decisions.md §17 Z23)
# ---------------------------------------------------------------------------


def test_doctor_and_the_prompt_workflow_share_the_one_object() -> None:
    """Both importers hold *the same* function, so no second copy can disagree with it."""
    assert specs.spec_document_number is spec_document_number
    assert doctor.spec_document_number is spec_document_number
    assert prompt_workflow.spec_document_number is spec_document_number
    # The regex moved with the function: no second definition survives in the workflow.
    assert not hasattr(prompt_workflow, "_SPEC_DOCUMENT_RE")


def test_no_aidw_module_imports_a_symbol_from_the_prompt_workflow() -> None:
    """The roadmap Notes' grep: no ``from aidw.workflows.prompt import ...`` anywhere in ``aidw/``.

    ``aidw/cli.py`` imports the *module* to invoke its ``run`` — that is the composition
    seam, not an inspection of its internals — so this pin is the literal symbol-level import
    the move removes, and it must stay absent.
    """
    offenders = [
        path.relative_to(REPO_ROOT).as_posix()
        for path in (REPO_ROOT / "aidw").rglob("*.py")
        if any(
            node.level == 0
            and node.module == "aidw.workflows.prompt"
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, ast.ImportFrom)
        )
    ]
    assert offenders == []


def test_the_shared_module_imports_nothing_from_the_workflows_package() -> None:
    """A shared module never imports a workflow; workflows may import shared modules."""
    source = (REPO_ROOT / "aidw" / "specs.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    imported |= {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    # The docstring names the resolver; only a real import would couple the layers.
    assert not [name for name in imported if name.startswith("aidw.workflows")]


# ---------------------------------------------------------------------------
# Seeded property sweep
# ---------------------------------------------------------------------------


def test_property_the_filename_rule_is_total_and_anchored() -> None:
    """Property (pinned seed + ``numRuns``): total, deterministic, anchored and one-way.

    For every generated candidate:

    1. *totality* — the predicate never raises and returns ``str | None``;
    2. *determinism* — the same candidate twice gives the same answer (purity);
    3. *anchoring* — a returned number is exactly the number the literal
       ``Design <n> - `` prefix carries, and a candidate whose prefix deviates in case, in
       the `` - `` separator or in leading text always fails closed with ``None``;
    4. *round trip* — re-entering the returned number through the canonical template
       reproduces it, so the rule has no hidden normalisation.
    """
    rng = random.Random(SPECS_PROPERTY_SEED)
    titles = ["Story.md", "Sub.md", "a b.md", "x", "", "0 - nested", "5.3A - l.md"]
    deviations = ("lowercase", "no_separator", "leading_text", "lettered_number")

    for _ in range(SPECS_PROPERTY_NUM_RUNS):
        # The rule's dotted number is at most two components (``\d+(?:\.\d+)?``).
        number = ".".join(str(rng.randint(0, 999)) for _ in range(rng.randint(1, 2)))
        title = rng.choice(titles)
        shape = rng.choice(("canonical",) + deviations)

        if shape == "canonical":
            candidate = f"Design {number} - {title}"
            result = spec_document_number(candidate)
            assert result == number
            assert spec_document_number(candidate) == result  # determinism
            assert result is not None
            assert candidate.startswith(f"Design {result} - ")  # anchoring
            # Round trip: the reported number is itself a filename the rule accepts.
            assert spec_document_number(f"Design {result} - {title}") == result
            continue

        if shape == "lowercase":
            candidate = f"design {number} - {title}"
        elif shape == "no_separator":
            candidate = f"Design {number} {title}"
        elif shape == "leading_text":
            candidate = f"{rng.choice(['specs/', 'see ', ' ', '- '])}Design {number} - {title}"
        else:
            candidate = f"Design {number}A - {title}"

        assert spec_document_number(candidate) is None, candidate
        assert spec_document_number(candidate) is None  # still deterministic
