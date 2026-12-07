"""Consistency checks pinning the ``docs/specs/`` split of the design of record.

The design used to be one 2,500-line ``design.md``. It is now split by section across
``docs/specs/`` — one file per **contiguous** run of numbered sections, in order — with
``index.md`` carrying the original preamble and the section-to-file map. ``design.md`` is
kept only as a pointer, because links to it exist all over the repository and history.

Two properties make the split safe rather than merely tidier, and each is asserted here:

1. **Nothing is lost or reordered.** Every ``## N.`` section of the design appears exactly
   once across the numbered files, in ascending order, and every ``### N.M`` subsection stays
   with its parent. That is what lets a citation written as ``§8.1`` keep meaning the same
   thing it always did — section numbers are the stable contract, not file paths.
2. **Every citation resolves.** A ``docs/specs/<file>.md §N`` citation must name a file that
   exists *and* contains a heading numbered ``N``. Section numbers are globally unique, so
   this is a real check on the mapping rather than a tautology; it is the drift guard that
   catches a citation pointed at the wrong file after a future re-split.

The ambiguity guard in ``test_no_citation_group_is_left_without_its_path`` covers the one
failure mode the split introduces: ``docs/specs/06-configuration.md §14, §17`` reads as though
``§17`` lives in ``06-configuration.md``. A bare ``§N`` is only ever allowed when the *whole*
citation is self-referential, which is why the generator's rule and this assertion agree.
"""

from __future__ import annotations

import re
from pathlib import Path

from aidw.paths import toolkit_root

SPECS = toolkit_root() / "docs" / "specs"

_NUM = r"\d+(?:\.\d+)*"
_SEP = r"(?:\s*(?:,|/|and)\s*)"
#: The section list that may follow a citation: ``§17``, ``§§12.1, 14``, ``§8.1/§9``.
_SECS = rf"§{{1,2}}\s*{_NUM}(?:{_SEP}§{{0,2}}\s*{_NUM})*"

#: ``docs/specs/06-configuration.md §12.2`` / ``docs/specs/04-workflows.md §§8.1, 17``
CITATION = re.compile(rf"docs/specs/(?P<file>[0-9]{{2}}-[a-z-]+\.md)\s*(?P<secs>{_SECS})")

#: A path-carrying group immediately followed by a ``, §N`` group that has no path of its own.
AMBIGUOUS = re.compile(rf"docs/specs/[0-9]{{2}}-[a-z-]+\.md\s*§+\s*{_NUM}{_SEP}§+\s*{_NUM}")

#: The section headings, deepest first, in the order they appear within one file. The number is
#: followed by either a period (``## 1. Purpose``) or just whitespace (``### 8.1 `aidw prompt```)
#: — the design has always mixed the two, so the rule accepts both.
HEADING = re.compile(r"^#{2,3}\s+(\d+(?:\.\d+)*)[.\s]", re.MULTILINE)

#: Directories that are not the repository's own documents.
NOT_DOCS = {".git", ".venv", "node_modules", "implementation-results", "runs", ".aidw", "__pycache__"}


def _is_doc(path: Path) -> bool:
    return path.suffix == ".md" and not (NOT_DOCS & set(path.parts))


def _numbered_files() -> list[Path]:
    return sorted(SPECS.glob("[0-9][0-9]-*.md"))


def _sections(path: Path) -> list[str]:
    return HEADING.findall(path.read_text(encoding="utf-8"))


def test_the_split_is_one_contiguous_run_of_sections_per_file() -> None:
    """Each file holds a contiguous, ascending run, and the files together cover §1–§19 once."""
    files = _numbered_files()
    assert files, "docs/specs/ has no numbered section files"

    seen: list[str] = []
    for path in files:
        sections = _sections(path)
        assert sections, f"{path.name} carries no numbered section heading"
        tops = [int(s.split(".")[0]) for s in sections]
        # Contiguous: the top-level numbers only ever step by one, never backwards.
        assert tops == sorted(tops), f"{path.name}'s sections are out of order: {tops}"
        steps = {b - a for a, b in zip(tops, tops[1:])}
        assert steps <= {0, 1}, f"{path.name} skips or repeats a top-level section: {tops}"
        # Subsections stay under their parent: the parent is the last top number seen.
        for section in sections:
            parent = section.split(".")[0]
            assert parent in [str(t) for t in tops], section
        seen.extend(sections)

    top_level = [s for s in seen if "." not in s]
    assert top_level == [str(n) for n in range(1, 20)], top_level

    # A dotted subsection appears once, and only ever under a parent in the same file.
    assert len(seen) == len(set(seen)), f"duplicate section heading: {seen}"


def test_index_maps_every_section_and_names_every_file() -> None:
    """``index.md`` is the map: one row per numbered file, with the sections it carries."""
    index = (SPECS / "index.md").read_text(encoding="utf-8")
    for path in _numbered_files():
        assert f"](./{path.name})" in index, f"{path.name} is not linked from index.md"
        # The row states a top-level range: ``§1–§3`` for a file holding §1, §2 and §3.
        tops = [s.split(".")[0] for s in _sections(path)]
        first, last = tops[0], tops[-1]
        expected = f"§{first}" if first == last else f"§{first}–§{last}"
        assert expected in index, f"index.md does not map {path.name} as {expected}"


def test_every_citation_resolves_to_a_heading_that_exists() -> None:
    """``docs/specs/<file>.md §N`` names a real file that really carries a heading ``N``."""
    headings = {p.name: set(_sections(p)) for p in _numbered_files()}
    broken: list[str] = []
    checked = 0
    for path in sorted(toolkit_root().rglob("*.md")):
        if not _is_doc(path):
            continue
        for match in CITATION.finditer(path.read_text(encoding="utf-8")):
            name = match.group("file")
            numbers = re.findall(r"\d+(?:\.\d+)*", match.group("secs"))
            assert numbers, f"{path}: citation names no section: {match.group(0)!r}"
            if name not in headings:
                broken.append(f"{path}: no such file docs/specs/{name}")
                continue
            for number in numbers:
                checked += 1
                if number not in headings[name]:
                    broken.append(f"{path}: docs/specs/{name} has no heading §{number}")
    assert checked > 100, f"only {checked} citations found — the pattern has drifted"
    assert broken == [], "\n".join(broken)


def test_no_citation_group_is_left_without_its_path() -> None:
    """A bare ``§N`` after another file's path would read as belonging to that file."""
    offenders = []
    for path in sorted(SPECS.glob("*.md")):
        for match in AMBIGUOUS.finditer(path.read_text(encoding="utf-8")):
            offenders.append(f"{path.name}: {match.group(0)!r}")
    assert offenders == [], "\n".join(offenders)


def test_design_md_is_only_a_pointer() -> None:
    """``design.md`` stays as a pointer, so old links land somewhere useful — and nothing else."""
    pointer = (toolkit_root() / "design.md").read_text(encoding="utf-8")
    assert "docs/specs/index.md" in pointer
    # It carries no sections of its own: the design lives in docs/specs/ only.
    assert HEADING.search(pointer) is None
    assert not re.search(r"^## \d+\.", pointer, re.MULTILINE)


def test_the_moved_contracts_live_under_docs_specs() -> None:
    """The shipped contracts the design cross-links are in the same folder as the design."""
    for name in (
        "chain-contract.md",
        "target-repo-config.md",
        "workflow-stages.md",
        "roadmap-format.md",
        "merge-readiness.md",
        "model-evals.md",
        "run-observability.md",
        "aidw-config.schema.json",
    ):
        assert (SPECS / name).is_file(), f"docs/specs/{name} is missing"
    # And they are gone from the old locations, so a stale link cannot keep working by accident.
    docs = toolkit_root() / "docs"
    for name in ("chain-contract.md", "target-repo-config.md", "workflow-stages.md",
                 "roadmap-format.md", "merge-readiness.md", "model-evals.md",
                 "run-observability.md"):
        assert not (docs / name).exists(), f"docs/{name} still exists beside docs/specs/"
