"""Numbered spec-document filenames for the ``Design N`` citation channel (docs/specs/04-workflows.md §8.1).

G1.3's optional ``paths.specs_dir`` (docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z22) resolves a ``Design N`` citation
to the one file sitting directly in that directory whose filename carries the
``Design <number> - `` prefix. This module owns the **one** filename rule that resolution is
built on, so the resolver (:mod:`aidw.workflows.prompt`) and ``aidw doctor``'s advisory
``specs dir`` check cannot disagree about which files count.

Deliberately a non-workflow module: a workflow may import a shared module, a shared module
never imports a workflow (docs/specs/02-architecture.md §4, docs/specs/08-decisions.md §17 Z23), and ``doctor`` is a CLI inspection whose job
must not depend on a workflow's internals. Nothing here reads a filesystem, a config file or
an environment variable — the rule is a pure predicate over one filename.
"""

from __future__ import annotations

import re

#: A numbered spec document's filename as G1.3's resolver names it: the literal ``Design ``
#: prefix, a dotted number, then `` - `` before the title. Anchored at the start and
#: case-sensitive because the citation token it must agree with is (``Design 04`` ≡
#: ``Design 4 - …``; ``Design 20`` never matches ``Design 20.1 - …``, since the numbers are
#: compared canonically as tuples). This is the **one** filename rule, shared rather than
#: copied: both ``aidw doctor`` (``_check_specs_dir``) and the ``aidw prompt`` workflow
#: (``_spec_document_matches``) import :func:`spec_document_number` from here instead of
#: growing a second regex or glob (G1.3 reqs 2/7).
_SPEC_DOCUMENT_RE = re.compile(r"^Design (\d+(?:\.\d+)?) - ")


def spec_document_number(name: str) -> str | None:
    """The dotted number a spec-document *filename* carries, or ``None`` (G1.3 req 2).

    The shared filename predicate, and the **one** copy of the rule: both ``aidw doctor``
    (``_check_specs_dir``) and the ``aidw prompt`` workflow (``_spec_document_matches``)
    import this instead of matching ``Design *.md`` themselves, because a second glob can
    disagree with the resolver in both directions — OK on a directory that resolves to zero
    candidates, WARN on one that resolves cleanly. Anchored and case-sensitive (the citation
    token is), and `` - `` must follow the number directly, so a lettered filename such as
    ``Design 5.3A - …`` is not a numbered document at all (the section check's letter rule
    is a different rule, for a ``§`` token).
    """
    match = _SPEC_DOCUMENT_RE.match(name)
    return match.group(1) if match else None
