"""The roadmap and citation readers, and the planning preflight's report checker.

Design sections: ``docs/specs/04-workflows.md`` §8.1 (the free-check ladder and the
report grammar) and §8.8 (the sixth workflow that reads the same grammar), the decision
``docs/specs/08-decisions.md`` §17 Z81(b) (one owner per reader, in two modules), and
``docs/specs/roadmap-format.md`` §8 (the two citation channels).

07-C8.4 gave the planning preflight a command of its own, and both that workflow and
``aidw prompt`` read the same roadmap entry, the same cited-spec enumeration and the same
report grammar. Those readers live here — **one definition, two importers** — so the two
workflows cannot drift on what an entry cites, what a section gap is, or what makes a
report complete (Z23(b)). Nothing here is a second copy of a reader that stayed in
``prompt``: the evidence *bundle* renderers stay with the bundle (``_render_cited_specs``,
``_render_evidence_bundle``), the request-level refusals stay with their rung
(``_refuse_preflight_gaps``, ``_refuse_needs_decision``, ``_refuse_preflight_blocked``),
and ``PREFLIGHT_PRODUCER`` stays in ``prompt`` because the rung's own refusals print it.

The import direction is ``prompt`` → ``citations``, never the reverse
(``tests/test_specs.py`` pins that no ``aidw`` module imports a symbol from the prompt
workflow): this module imports only leaf modules plus ``aidw.roadmap`` and ``aidw.specs``.

:func:`_verify_base_branch` lives here for the same one-owner reason. §8.1's L1.1
fetch-and-refuse is run by both workflows, so a second copy would let the two fetch
refusals drift; it is deliberately **not** in :mod:`aidw.workflows.ladder`, whose stated
purity is "pure apart from reading the two roots it is given", and it takes its own
:data:`EXIT_REFUSED` rather than importing the prompt workflow's.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from aidw import git
from aidw.paths import TargetRepo
from aidw.roadmap import DONE_RE, TASK_RE, RoadmapTask
from aidw.specs import spec_document_number
from aidw.target_config import ResolvedConfig

#: Remote the base-branch preflight fetches (L1.1, docs/specs/04-workflows.md §8.1). Full
#: ``git fetch origin`` keeps ``refs/remotes/origin/<base>`` current; a partial refspec would
#: not. Re-exported by ``aidw.workflows.prompt``, which renders it in the evidence bundle.
REMOTE = "origin"

#: Note for a bundle section whose source could not be read. It is a normal degraded
#: state, never an error: the agent is told the evidence is missing rather than the run
#: being marked failed (L2.4, requirement 4).
_EVIDENCE_UNAVAILABLE = "unavailable — could not be read"

#: A field bullet inside a roadmap task entry (``  - Tests:``). The full ``Done when:``
#: block ends at the next field bullet, because that bullet introduces a different field.
_FIELD_BULLET_RE = re.compile(r"^  - [A-Za-z][\w ]*:")

#: A markdown filename token inside a task's citation detail (``EXTRACTION.md``).
_DOC_TOKEN_RE = re.compile(r"[A-Za-z0-9_.\-]+\.md")

#: A backticked code span naming a document by repo-relative **path** (G1.4): its text
#: contains a ``/`` and ends in ``.md``. Group 1 is the path *without* the backticks — what
#: ``_locate_doc`` receives and the label renders — while the match span includes the
#: closing backtick, so the merged scan can never also emit the span's last space-delimited
#: segment (``Manager.md``) or an inner ``Design N`` token, and the section window starts
#: after the span (roadmap-format.md §8.2). Spans whose text carries no ``/`` are not path
#: tokens: they fall through to the basename rule, byte-identically to before.
_DOC_PATH_TOKEN_RE = re.compile(r"`(?=[^`\n]*/)([^`\n]*?\.md)`")

#: The version-control and dependency directories a document search never descends into
#: (G1.4). Filtered from the git enumeration as well as from the non-git walk, so a
#: *tracked* file under one of them stays pruned instead of becoming searchable merely
#: because git tracks it (roadmap-format.md §8.2: the directories pruned today stay pruned).
_PRUNED_DIRS = frozenset({".git", ".venv", "node_modules"})

#: A section marker (``§3.8``) and a decision id (``D16``) inside a citation window.
_SECTION_RE = re.compile(r"§\s*(\d+(?:\.\d+)?)")
_DECISION_RE = re.compile(r"\bD\d+\b")

#: A ``Design N`` citation token inside a task's citation text. The same shape
#: ``aidw.roadmap.CITATION_RE`` collects; here it is one half of the merged citation-token
#: scan whose windows the preflight and the evidence bundle share (G1.3 req 3).
_DESIGN_TOKEN_RE = re.compile(r"Design\s+\d+(?:\.\d+)?")

#: One citation token of **either** channel (``Design N``, a backticked path span, or a
#: bare ``<NAME>.md``) in a task's citation text. Windows are measured on one merged scan,
#: never on two separate scans, so a ``§`` following a ``Design N`` belongs to that
#: citation and not to the next file's window (G1.3 req 3). The path alternative comes
#: first so a backticked span is one non-overlapping match covering its own inner tokens
#: (G1.4 req 1); only group 1 (the path text) is ever set, by that alternative alone.
_CITATION_TOKEN_RE = re.compile(
    rf"{_DOC_PATH_TOKEN_RE.pattern}|{_DESIGN_TOKEN_RE.pattern}|{_DOC_TOKEN_RE.pattern}"
)

#: A markdown heading's numbering (``### 3.8 Task-prompt format ...``).
_HEADING_NUMBER_RE = re.compile(r"^#+\s+(\d+(?:\.\d+)?)\b")


def _roadmap_lines(
    repo: TargetRepo, entry: RoadmapTask, *, roadmap_dir: str
) -> list[str] | None:
    """Re-read the entry's own roadmap file, or ``None`` when it cannot be read.

    ``roadmap_dir`` is the resolved ``paths.roadmap_dir`` (D15/D17): the second consumer
    of the roadmap directory (roadmap-format.md §6, "two readers"), so it must follow the
    same configured location the entry was parsed from rather than a fixed path. It is
    joined against ``repo`` — the tree the stage runs in — and an absolute value wins.
    """
    try:
        return (
            (repo.root / roadmap_dir / entry.file)
            .read_text(encoding="utf-8")
            .splitlines()
        )
    except OSError:
        return None


def _done_when_block(lines: list[str], task_index: int) -> str:
    """The full ``Done when:`` block for the task at ``task_index`` (L2.4).

    ``RoadmapTask.done_when`` is filled from the first physical line only, so a
    multi-line ``Done when:`` (L2.4's own is four lines) truncates to a fragment. This
    re-reads the entry's line and keeps every continuation line up to the first blank
    line, the next ``  - <Word>:`` field bullet, the next task line, or a heading.
    """
    index = task_index
    while index < len(lines):
        if index > task_index and (
            lines[index].startswith("#") or TASK_RE.match(lines[index])
        ):
            return _EVIDENCE_UNAVAILABLE
        if DONE_RE.match(lines[index]):
            break
        index += 1
    if index >= len(lines):
        return _EVIDENCE_UNAVAILABLE

    block = [lines[index].rstrip()]
    index += 1
    while index < len(lines):
        line = lines[index]
        if (
            not line.strip()
            or line.startswith("#")
            or TASK_RE.match(line)
            or _FIELD_BULLET_RE.match(line)
        ):
            break
        block.append(line.rstrip())
        index += 1
    return "\n".join(block)


def _task_citation_inputs(
    repo: TargetRepo, entry: RoadmapTask, *, roadmap_dir: str
) -> tuple[str, str]:
    """The entry's own line and full ``Done when:`` block (L2.4; G1.2 shares them).

    One reader for the two consumers that must agree about what an entry cites: the
    ``P2`` evidence bundle (``_render_evidence_bundle``) and the cited-spec preflight
    (:func:`_spec_feasibility_gaps`). Both start from the same ``_roadmap_lines`` re-read
    of ``entry.file`` and the same ``entry.line - 1`` index, so a citation the bundle shows
    is a citation the preflight checked.
    """
    lines = _roadmap_lines(repo, entry, roadmap_dir=roadmap_dir)
    index = entry.line - 1
    if lines is None:
        return "", _EVIDENCE_UNAVAILABLE
    done_block = _done_when_block(lines, index)
    task_line = lines[index] if index < len(lines) else ""
    return task_line, done_block


@dataclass(frozen=True)
class _LocatedDoc:
    """The outcome of resolving one document citation token (G1.4).

    ``path`` is the located file; ``candidates`` is non-empty **only** for the ambiguous
    cause and holds every matching path repo-relative and sorted, which is exactly what the
    ambiguity message prints. Neither is set for the absent cause: a token that names no
    file, or names a path that is absolute, escapes the root through ``..``, or is not a
    file at all. The enumerator carries that cause onto :class:`_CitedSpec`, so the preflight
    and the ``P2`` bundle report the two outcomes distinctly from one reading.
    """

    path: Path | None = None
    candidates: tuple[str, ...] = ()


def _is_pruned(relative: str) -> bool:
    """Whether a repo-relative path sits **under** one of :data:`_PRUNED_DIRS`.

    Only directories are pruned, so the check drops the last component: a file whose own
    name is ``.venv`` stays a candidate.
    """
    return any(part in _PRUNED_DIRS for part in Path(relative).parts[:-1])


def _walked_paths(root: Path) -> list[str]:
    """Every file under ``root``, repo-relative, skipping :data:`_PRUNED_DIRS` (G1.4).

    The enumeration of last resort: it answers only for a tree that is not a git working
    tree at all (the plain-directory unit fixtures, and a target an operator pointed at
    without git). The exclusion list is the one the walk always applied, kept in one place
    so both enumerations answer one question with one rule.
    """
    paths: list[str] = []
    for directory, children, files in os.walk(root):
        children[:] = [child for child in children if child not in _PRUNED_DIRS]
        for name in files:
            paths.append((Path(directory) / name).relative_to(root).as_posix())
    return paths


def _git_kept_paths(repo: TargetRepo) -> list[str] | None:
    """Every repo-relative path git keeps under ``repo.root``, or ``None`` outside git.

    One spawn per preflight, hoisted out of the per-token loop (G1.4 req 4; AGENTS.md's
    git-spawn budget): ``--cached`` contributes tracked files and
    ``--others --exclude-standard`` untracked-but-not-ignored ones in one invocation, so a
    gitignored build cache holding a second copy of a cited filename is not a candidate while
    an untracked copy still is. ``-z`` keeps a path containing spaces intact — the whole
    point of the path citation form. :data:`_PRUNED_DIRS` is filtered here rather than left
    to gitignore: a tracked file under one of them must stay pruned. The spawn reuses
    :func:`aidw.git._git_out` (the module's one git-spawn seam, already used by
    :func:`_no_index_diff`) so a missing git reports an exit code instead of raising.

    ``None`` means "not a git working tree" — ``repo.git_dir`` does not exist, which is the
    plain directory the pure unit fixtures build; there "what git keeps" has no answer and
    the caller walks with the same pruning. A *present* git directory that cannot answer
    yields ``[]`` instead, so a broken checkout makes a basename token unlocatable (a gap)
    rather than silently re-admitting the gitignored copies this enumeration exists to
    exclude. That is deliberately not a silent walk fallback.
    """
    if not repo.git_dir.exists():
        return None
    code, out, _error = git._git_out(
        repo.root, ["ls-files", "--cached", "--others", "--exclude-standard", "-z"]
    )
    if code != 0:
        return []
    return [path for path in out.split("\0") if path and not _is_pruned(path)]


def _locate_doc(root: Path, token: str, kept: list[str] | None) -> _LocatedDoc:
    """Resolve one document citation token against ``root`` (roadmap-format.md §8.2).

    Two forms, never a fallback from one to the other:

    * A token containing a ``/`` names **one** repo-relative path (G1.4). It is refused —
      never retried as a basename search — when it is absolute, carries a ``..`` component
      (which can escape the root, so the exact-path form refuses it rather than normalising
      it) or is not a file. The escape is checked before existence, so a path outside the
      root stays refused even when it happens to exist on disk. Existence for this form is
      ``is_file()``: unlike the basename search there is nothing to disambiguate, and the
      token is an explicit statement about the tree.
    * A token with no ``/`` keeps the unique-basename search, but over ``kept`` — what git
      keeps — so a gitignored cache copy cannot turn a correct citation into an ambiguity.
      ``kept is None`` is a tree that is not a git working tree, where the walk with the same
      pruned directories is the only enumeration available.

    Several matches are the ambiguous cause, carrying every candidate sorted; none are the
    absent cause. The caller renders both distinctly, so an absent citation never reads as a
    duplicate.
    """
    if "/" in token:
        named = Path(token)
        if named.is_absolute() or ".." in named.parts:
            return _LocatedDoc()
        path = root / named
        return _LocatedDoc(path=path) if path.is_file() else _LocatedDoc()

    paths = _walked_paths(root) if kept is None else kept
    matches = tuple(sorted(path for path in paths if Path(path).name == token))
    if len(matches) == 1:
        return _LocatedDoc(path=root / matches[0])
    return _LocatedDoc(candidates=matches) if matches else _LocatedDoc()


def _decision_section(text: str, decision: str) -> str | None:
    """The section number of the heading naming ``decision`` (``D16`` → ``§3.8``)."""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("#"):
            continue
        if not re.search(rf"\b{re.escape(decision)}\b", stripped):
            continue
        match = _HEADING_NUMBER_RE.match(stripped)
        if match:
            return f"§{match.group(1)}"
    return None


#: The two, deliberately distinct ways a document citation fails to resolve (G1.4 req 5;
#: roadmap-format.md §8.2). The old single string made a correct spaced-path citation look
#: like a duplicate and cost a diagnosis round (the task entry's ``Notes``), so the cause
#: travels on :class:`_CitedSpec` and both consumers print the same two messages from it.
_CAUSE_ABSENT = "absent"
_CAUSE_AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class _CitedSpec:
    """One cited spec reference, after both citation channels are enumerated (G1.2/G1.3).

    ``path`` is the file the citation names — ``repo.root / "design.md"`` for the
    ``Design N`` channel when no ``paths.specs_dir`` is declared (that file need not
    exist; the checker reports it), the one resolved spec document when it is, and the
    located file for a ``<NAME>.md`` token — or ``None`` when the reference could not be
    resolved. ``relative`` is the path the evidence bundle prints (repo-relative where
    possible), and ``section`` is the cited (or decision-resolved) section number exactly
    as the citation writes it, so the bundle prints it verbatim while
    :func:`_spec_feasibility_gaps` compares it canonically; ``decision`` is set when the
    section came from a ``D<nn>`` id rather than a literal ``§N``.

    G1.3 adds two document-level states: ``problem`` carries a reason the *document*
    itself could not be resolved (zero or several candidate files, the resolved directory
    named by ``relative``), and ``document_level`` marks a bare ``Design N`` in
    specs-directory mode, whose claim is only that the resolved document exists and holds
    content — never that it carries a ``## N`` heading (the document *is* ``N``).

    G1.4 adds the ``<NAME>.md`` channel's two unresolved causes: ``cause`` is
    :data:`_CAUSE_ABSENT` or :data:`_CAUSE_AMBIGUOUS`, and ``candidates`` carries the
    ambiguous cause's every match, repo-relative and sorted. Both consumers render them
    through :func:`_unlocated_message`, so the preflight and the ``P2`` bundle cannot spell
    the same failure differently.
    """

    label: str
    relative: str
    path: Path | None
    section: str | None = None
    decision: str | None = None
    problem: str | None = None
    document_level: bool = False
    cause: str | None = None
    candidates: tuple[str, ...] = ()


def _display_path(root: Path, path: Path) -> str:
    """``path`` relative to ``root`` when it lies inside it, else its absolute spelling."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _unlocated_message(cited: _CitedSpec, root: Path) -> str:
    """The one wording both consumers print for an unresolved document citation (G1.4).

    Rendered from the same :class:`_CitedSpec` fields the enumerator filled (``cause`` +
    ``candidates``), so the ``P2`` bundle and the preflight cannot spell one failure two
    ways — the defect that made an *absent* citation read as an *ambiguous* one. The two
    causes stay distinct because their repairs are: absent names the root searched,
    ambiguous names every candidate path, sorted and repo-relative. The citation token itself
    is the ``{label} →`` prefix both consumers already print.
    """
    if cited.cause == _CAUSE_AMBIGUOUS:
        return (
            f"ambiguous under the repository root {root}: "
            + ", ".join(f"`{candidate}`" for candidate in cited.candidates)
        )
    return f"no such file under the repository root {root}"


def _spec_document_matches(specs_root: Path, number: str) -> list[Path]:
    """Every numbered spec document **directly** in ``specs_root`` (flat scan, G1.3).

    No recursion on purpose: a nested ``Design N`` document is not one of the directory's
    own documents, and walking into subdirectories would silently change the zero/one/many
    result the gap rule depends on. The number comparison reuses :func:`_canonical_number`,
    so a zero-padded citation and an unpadded filename are the same document while a parent
    number never matches a sub-numbered filename. An unreadable/absent directory yields no
    candidates (the caller reports the gap naming the directory); sorted output keeps the
    ambiguity message and the scan deterministic.
    """
    target = _canonical_number(number)
    try:
        children = sorted(specs_root.iterdir())
    except OSError:
        return []
    matches: list[Path] = []
    for child in children:
        if not child.is_file():
            continue
        carried = spec_document_number(child.name)
        if carried is None or _canonical_number(carried) != target:
            continue
        matches.append(child)
    return matches


def _citation_tokens(blob: str) -> list[tuple[int, int, str, str]]:
    """Every citation token in ``blob``, in one pass, as ``(start, end, kind, text)``.

    ``kind`` is ``"design"`` for a ``Design N`` token and ``"document"`` for either
    document form — a bare ``<NAME>.md`` or a backticked path span (G1.4). Both kinds are
    one scan so the window boundaries include the other channel: a ``§`` after ``Design 11``
    and before the next ``.md`` token belongs to the ``Design`` citation (G1.3 req 3).

    A path span is **one** token whose ``end`` is after its closing backtick, so the span
    can never also yield a basename-tail token (``Manager.md``) or an inner ``Design N``
    one, and the window after it starts where the span ends — the token ``text`` is the path
    without the backticks, while the consumed span keeps them (G1.4 req 1; the label and the
    ``_locate_doc`` input are the path, the window boundary is the closing backtick).
    """
    tokens: list[tuple[int, int, str, str]] = []
    for match in _CITATION_TOKEN_RE.finditer(blob):
        if match.group(1) is not None:
            tokens.append((match.start(), match.end(), "document", match.group(1)))
            continue
        text = match.group(0)
        kind = "design" if _DESIGN_TOKEN_RE.fullmatch(text) else "document"
        tokens.append((match.start(), match.end(), kind, text))
    return tokens


def _citation_window(
    blob: str, tokens: list[tuple[int, int, str, str]], position: int
) -> str:
    """The text after token ``position`` up to the next token of either channel."""
    _start, end, _kind, _text = tokens[position]
    window_end = tokens[position + 1][0] if position + 1 < len(tokens) else len(blob)
    return blob[end:window_end]


def _design_windows(
    blob: str, tokens: list[tuple[int, int, str, str]], label: str
) -> list[str]:
    """Every window after a ``Design N`` token spelling ``label`` (possibly none).

    One window per **occurrence**, never only the first, because ``RoadmapTask.citations``
    is the de-duplicated enumerated channel (roadmap-format.md §8): a `Done when` block that
    cites one design twice with two sections — ``(Design 11 §5.3; Design 11 §5)`` — collapses
    to a single ``Design 11`` label, so stopping at the first token silently drops ``§5`` and
    reports no gap for a section that does not exist. Iterating the tokens keeps both
    windows; :func:`_specs_mode_citations` still dedups on the ``(document, section)`` pair,
    so the same pair cited twice is checked and rendered once (roadmap-format.md §8.1: "a
    repeated citation is not checked twice while `§5.3` and `§5` together are two pairs").

    A citation whose token is not literally in the citation text (a caller passing a
    citation explicitly) has no window; that keeps the enumeration byte-identical while
    still letting the merged scan supply the boundaries for the tokens that are there.
    """
    key = " ".join(label.split())
    return [
        _citation_window(blob, tokens, position)
        for position, (_start, _end, kind, text) in enumerate(tokens)
        if kind == "design" and " ".join(text.split()) == key
    ]


def _specs_mode_citations(
    *,
    repo: TargetRepo,
    entry: RoadmapTask,
    blob: str,
    tokens: list[tuple[int, int, str, str]],
    specs_dir: str,
    pairs: set[tuple[object, ...]],
) -> list[_CitedSpec]:
    """The ``Design N`` channel resolved against ``paths.specs_dir`` (G1.3 reqs 2/3).

    One entry per ``(document, section)`` pair: the document comes from the flat scan and
    the sections from the ``§M`` tokens in **that occurrence's** window, so a citation whose
    token is written twice is two windows and each carries its own claim — ``(Design 11
    §5.3; Design 11 §5)`` checks both sections, and an occurrence with no ``§`` token is
    document-level (exists + non-empty) even when a sibling occurrence names a section.
    ``pairs`` is shared across citations, so the same pair cited twice is checked (and
    rendered) once — dedupe is on the pair, never on the token spelling or on the
    occurrence. Zero or several candidates is a gap naming the resolved directory and the
    reason; there is deliberately no fallback to a root ``design.md``.
    """
    specs_root = repo.root / specs_dir
    specs_display = _display_path(repo.root, specs_root)
    cited: list[_CitedSpec] = []
    for citation in entry.citations:
        number = citation.split(maxsplit=1)[-1]
        # A citation passed without its token in the text (a caller handing one in
        # explicitly) opens no window; one empty window keeps the document-level claim.
        windows = _design_windows(blob, tokens, citation) or [""]
        matches = _spec_document_matches(specs_root, number)
        if len(matches) != 1:
            key: tuple[object, ...] = ("gap", specs_display, _canonical_number(number))
            if key in pairs:
                continue
            pairs.add(key)
            problem = (
                f"no spec document numbered {number}"
                if not matches
                else (
                    f"{len(matches)} spec documents numbered {number}: "
                    + ", ".join(path.name for path in matches)
                )
            )
            cited.append(
                _CitedSpec(
                    label=citation,
                    relative=specs_display,
                    path=None,
                    problem=problem,
                )
            )
            continue
        document = matches[0]
        display = _display_path(repo.root, document)
        for window in windows:
            sections = [match.group(1) for match in _SECTION_RE.finditer(window)]
            if not sections:
                key = ("document", display)
                if key in pairs:
                    continue
                pairs.add(key)
                cited.append(
                    _CitedSpec(
                        label=citation,
                        relative=display,
                        path=document,
                        document_level=True,
                    )
                )
                continue
            for section in sections:
                key = ("section", display, _canonical_number(section))
                if key in pairs:
                    continue
                pairs.add(key)
                cited.append(
                    _CitedSpec(
                        label=citation,
                        relative=display,
                        path=document,
                        section=section,
                    )
                )
    return cited


def _cited_specs(
    repo: TargetRepo,
    entry: RoadmapTask,
    task_line: str,
    done_block: str,
    *,
    specs_dir: str | None = None,
) -> list[_CitedSpec]:
    """Enumerate every cited spec reference, in citation order (roadmap-format.md §8).

    The single enumerator the evidence bundle and the cited-spec preflight share (G1.2,
    extended by G1.3), so they cannot drift on what is cited. ``{task_line}\\n{done_block}``
    is scanned **once** for the tokens of both channels, and each citation's window is the
    text after its token up to the next token of either channel.

    - ``Design N`` comes from ``RoadmapTask.citations``. With ``specs_dir`` declared it
      resolves to the one flat ``Design <number> - <title>.md`` document and each ``§M``
      in its window is a ``(document, section)`` pair (G1.3); with ``specs_dir`` unset the
      channel is byte-identical to G1.2 — the document is a root ``design.md`` and the
      section is the citation's own number.
    - ``<NAME>.md`` tokens recovered from the blob resolve in one of two forms (G1.4): a
      backticked span whose text contains a ``/`` names exactly that repo-relative path,
      while a token with no ``/`` keeps the unique-basename search — now over what git
      keeps, enumerated **once** for the whole call, so a gitignored cache copy cannot make
      a citation ambiguous. The section is a ``§N`` taken verbatim from the token's window
      or, failing that, a ``D<nn>`` id mapped to the section of the file's heading that
      names it. An unresolved token carries its cause (``absent`` or ``ambiguous``) and the
      sorted candidates onto :class:`_CitedSpec`, so both consumers print the same two
      messages (:func:`_unlocated_message`).

    The bare ``design.md`` token is skipped because the ``Design N`` channel already covers
    that file (roadmap-format.md §8.2), and a repeated ``<NAME>.md`` token is enumerated
    once, so neither a duplicated reference nor the two channels covering one file can
    report the same citation twice.
    """
    blob = f"{task_line}\n{done_block}"
    tokens = _citation_tokens(blob)

    cited: list[_CitedSpec] = []
    if specs_dir is not None:
        cited.extend(
            _specs_mode_citations(
                repo=repo,
                entry=entry,
                blob=blob,
                tokens=tokens,
                specs_dir=specs_dir,
                pairs=set(),
            )
        )
    else:
        cited.extend(
            _CitedSpec(
                label=citation,
                relative="design.md",
                path=repo.root / "design.md",
                section=citation.split(maxsplit=1)[-1],
            )
            for citation in entry.citations
        )

    seen: set[str] = set()
    document_tokens = [
        (position, token)
        for position, (_start, _end, kind, token) in enumerate(tokens)
        if kind == "document" and token != "design.md"
    ]
    # One git enumeration per call, never one per token (G1.4 req 4; AGENTS.md's git-spawn
    # budget). No document token means no spawn at all: a `Design N`-only entry is unchanged.
    kept = _git_kept_paths(repo) if document_tokens else None
    for position, token in document_tokens:
        if token in seen:
            continue
        seen.add(token)
        window = _citation_window(blob, tokens, position)
        located = _locate_doc(repo.root, token, kept)
        if located.path is None:
            cited.append(
                _CitedSpec(
                    label=token,
                    relative=token,
                    path=None,
                    cause=(
                        _CAUSE_AMBIGUOUS if located.candidates else _CAUSE_ABSENT
                    ),
                    candidates=located.candidates,
                )
            )
            continue
        path = located.path
        relative = path.relative_to(repo.root).as_posix()
        section_match = _SECTION_RE.search(window)
        section: str | None = None
        decision: str | None = None
        if section_match:
            section = section_match.group(1)
        else:
            decision_match = _DECISION_RE.search(window)
            if decision_match:
                decision = decision_match.group(0)
                try:
                    resolved = _decision_section(
                        path.read_text(encoding="utf-8"), decision
                    )
                except OSError:
                    resolved = None
                # ``_decision_section`` returns ``§N``; the number is what is compared.
                section = resolved[1:] if resolved else None
        cited.append(
            _CitedSpec(
                label=token,
                relative=relative,
                path=path,
                section=section,
                decision=decision,
            )
        )
    return cited


def _document_has_content(lines: list[str]) -> bool:
    """Whether a document holds at least one non-blank, non-heading line (G1.3 req 3).

    The document-level analogue of :func:`_section_state`: a file carrying only a title
    and headings documents nothing, exactly as a heading with no body does. It counts
    hash-prefixed prose (``#not a heading``) as content because :func:`_heading_level`
    does.
    """
    return any(_heading_level(line) is None and line.strip() for line in lines)

def _heading_level(line: str) -> int | None:
    """The ``#`` count of an ATX heading line, or ``None`` when it is not one.

    The boundary is :data:`_HEADING_NUMBER_RE`'s — the ``#`` run must be followed by
    whitespace or the end of the line — so ``#not a heading`` and ``#hashtag`` stay body
    prose, as CommonMark's ATX rule has it. Section emptiness depends on it (G1.2 req 2),
    and a laxer test here reported a section whose body is hash-prefixed text as empty.
    """
    stripped = line.strip()
    if not stripped.startswith("#"):
        return None
    hashes = len(stripped) - len(stripped.lstrip("#"))
    if len(stripped) > hashes and not stripped[hashes].isspace():
        return None
    return hashes


def _canonical_number(number: str) -> tuple[int, ...]:
    """A dotted section number as an integer tuple, so leading zeros never matter.

    ``CITATION_RE`` accepts zero-padded citations (roadmap-format.md §8.1), so ``Design 09``
    and ``## 9`` are the same section: compare ``(9,) == (9,)``, never the strings. G1.3's
    spec-document resolver reuses it for the filename's number, so ``Design 04`` and
    ``Design 4 - …`` are one document while ``(20,) != (20, 1)`` keeps a parent citation
    from matching a sub-numbered document. The canonical form lives in these comparisons
    only — the evidence bundle keeps printing the cited number verbatim (G1.2 req 2).
    """
    return tuple(int(part) for part in number.split("."))


def _section_state(lines: list[str], number: str) -> bool | None:
    """Whether the section numbered ``number`` exists, and whether it has content.

    ``None`` — no heading is numbered ``number`` (compared canonically). ``True`` — the
    heading is followed, before the next heading of equal-or-higher level, by at least one
    non-blank, non-heading line. ``False`` — the heading exists but its body holds only
    blank lines and deeper subheadings, so it is an empty section (G1.2 requirement 2).

    "Non-empty" is deliberately not "any text anywhere after the heading": a title
    immediately followed by the next equal-level heading, or by subheadings with no prose,
    documents nothing.
    """
    target = _canonical_number(number)
    for index, line in enumerate(lines):
        level = _heading_level(line)
        if level is None:
            continue
        match = _HEADING_NUMBER_RE.match(line.strip())
        if match is None or _canonical_number(match.group(1)) != target:
            continue
        for body in lines[index + 1 :]:
            body_level = _heading_level(body)
            if body_level is not None and body_level <= level:
                return False
            if body_level is None and body.strip():
                return True
        return False
    return None


def _spec_feasibility_gaps(
    repo: TargetRepo,
    entry: RoadmapTask,
    task_line: str,
    done_block: str,
    *,
    specs_dir: str | None = None,
    cited: Sequence[_CitedSpec] | None = None,
) -> list[str]:
    """Every cited-spec problem for ``entry``, one gap string per problem (G1.2/G1.3).

    A pure, deterministic, Pi-free preflight for ``aidw prompt`` (docs/specs/04-workflows.md §8.1): it walks
    :func:`_cited_specs` in citation order and reports, per cited reference, a file that
    is absent or ambiguous (two distinct messages since G1.4, naming the root searched and
    the sorted candidates respectively), a ``D<nn>`` id no numbered heading names, a cited
    section number no heading carries, and a section with no content. A bare ``<NAME>.md``
    ref asks only that the file locate uniquely; a backticked path ref asks that the exact
    repo-relative path be a file.

    With ``paths.specs_dir`` declared (G1.3) the ``Design N`` channel is document-mode: zero
    or several candidate documents is a gap naming the resolved directory and the reason,
    each ``§M`` in the citation's window is checked as a section of *that* document, and a
    bare citation is a document-level claim (exists and holds content). Every gap names the
    resolved path and its reason.

    It never judges *whether* the section contradicts the roadmap or whether a
    prerequisite's work exists — that is the author's ``blocked:`` job (docs/specs/04-workflows.md §8.1).

    ``cited`` lets a caller pass the enumeration it already paid for — 07-C8.3's rung reads the
    same ``Done when`` block, cited labels and gaps from one :func:`_cited_specs` call, so the
    ladder adds no second ``git ls-files`` spawn. ``None`` (every earlier caller) enumerates here.
    """
    gaps: list[str] = []
    enumeration = (
        list(cited)
        if cited is not None
        else _cited_specs(repo, entry, task_line, done_block, specs_dir=specs_dir)
    )
    for reference in enumeration:
        if reference.problem is not None:
            gaps.append(f"{reference.label} → {reference.relative}: {reference.problem}")
            continue
        if reference.path is None:
            gaps.append(
                f"{reference.label} → {_unlocated_message(reference, repo.root)}"
            )
            continue
        if not reference.path.is_file():
            gaps.append(f"{reference.label} → {reference.relative}: file not found")
            continue
        if reference.decision is not None and reference.section is None:
            gaps.append(
                f"{reference.label} → {reference.relative}: no numbered heading names "
                f"`{reference.decision}`"
            )
            continue
        if reference.section is None:
            if not reference.document_level:
                # A bare ``<NAME>.md``: located uniquely is all it claims.
                continue
            try:
                document = reference.path.read_text(encoding="utf-8").splitlines()
            except OSError:
                gaps.append(
                    f"{reference.label} → {reference.relative}: could not read the file"
                )
                continue
            if not _document_has_content(document):
                gaps.append(
                    f"{reference.label} → {reference.relative}: the document is empty"
                )
            continue
        try:
            lines = reference.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            gaps.append(
                f"{reference.label} → {reference.relative}: could not read the file"
            )
            continue
        state = _section_state(lines, reference.section)
        if state is None:
            gaps.append(
                f"{reference.label} → {reference.relative}: no heading numbered "
                f"§{reference.section}"
            )
        elif not state:
            gaps.append(
                f"{reference.label} → {reference.relative}: §{reference.section} is empty"
            )
    return gaps


def _refuse_spec_gaps(
    entry: RoadmapTask,
    gaps: list[str],
    *,
    repo: TargetRepo,
    specs_dir: str | None,
) -> None:
    """Exit-3 refusal naming the entry and every cited-spec gap (G1.2/G1.3, docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §14).

    Exit 3 is "workflow blocked (needs human)": a missing, unlocatable or empty cited
    section is a spec/roadmap defect only a human can fix, exactly the condition the
    author's ``blocked:`` line reports later and more expensively.

    When the cause is the whole channel — no ``paths.specs_dir`` declared and no root
    ``design.md`` to resolve ``Design N`` against — the refusal appends a remedy line
    naming the config key as the fix (G1.3 req 5). It is appended for that one cause only:
    a section gap inside a present document, or a doc-ref gap, already names its own
    repair and would be misdirected by "declare a specs directory".
    """
    print(
        f"refusing: cannot author `{entry.task}` in `{entry.file}`; a cited spec section "
        "is missing, not uniquely locatable, or empty:",
        file=sys.stderr,
    )
    for gap in gaps:
        print(f"  {gap}", file=sys.stderr)
    print(
        "Repair the cited spec or the roadmap entry — this check is deterministic and "
        "never guesses — then re-run `aidw prompt`.",
        file=sys.stderr,
    )
    if specs_dir is None and not (repo.root / "design.md").is_file():
        print(
            "Remedy: declare `paths.specs_dir` in `aidw/config.yaml`, naming the directory "
            "that holds the numbered spec documents (`Design <number> - <title>.md`), or "
            "commit the root `design.md` the `Design N` channel resolves against.",
            file=sys.stderr,
        )

# ---------------------------------------------------------------------------
# The planning preflight's report — verdict vocabulary and completeness checker
# (07-C8.3, docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z80): the report
# is committed evidence the free-check ladder *reads*; nothing in this module writes it.
# ---------------------------------------------------------------------------

#: The planning preflight's report file name (07-C8.3 keeps it for **new** runs; the sixteen
#: historical ``preflight.md`` reports are never renamed). Deliberately
#: **not** ``preflight.md``: a ``<NAME>.md`` token inside a roadmap entry resolves by unique
#: basename (roadmap-format.md §8.2, docs/specs/08-decisions.md §17 Z19), and eight
#: ``<implementation_results_dir>/*/preflight.md`` reports already exist in this repo, so an
#: entry spelling its own artifact that way refuses itself at exit 3. The prompt, the
#: workflow and `prompts/task-prompt.md` share this one literal; entries describe the
#: artifact by directory, never by a repeated file name.
PREFLIGHT_REPORT_NAME = "preflight-report.md"

#: The report's verdict vocabulary (requirement 2), read mechanically from a **bare**
#: ``Verdict:`` declaration line. ``aidw.verdict.parse_verdict`` is deliberately not reused:
#: its vocabulary is ``Approve``/``Request changes``/``Blocked`` (docs/specs/09-risks-and-acceptance.md §18, M3) and misses
#: two of these three values.
PREFLIGHT_READY = "READY"
PREFLIGHT_NEEDS_DECISION = "NEEDS A DECISION FIRST"
PREFLIGHT_BLOCKED = "BLOCKED"
PREFLIGHT_VERDICTS = (PREFLIGHT_READY, PREFLIGHT_NEEDS_DECISION, PREFLIGHT_BLOCKED)

#: The four fields every numbered decision must carry (requirement 3).
PREFLIGHT_DECISION_FIELDS = ("Options", "Recommended default", "Pin", "Costs")

#: A coverage fragment's line-break marker. A ``Done when`` block is prose, so its line
#: boundaries carry no meaning of their own; the marker is what lets a line be split into
#: the fragments its seams actually divide on (a line may open two seams) while still
#: reproducing the block byte for byte. It never occurs in a roadmap ``Done when`` block.
COVERAGE_BREAK = "⏎"

#: The entry's own ``Done when`` field label (``  - Done when: ``, tolerating the bold and the
#: bare spellings ``roadmap-format.md`` §7 accepts). The block is quoted with it because that is
#: how the roadmap writes it, but a label is not entry text: a coverage section that reproduces
#: the field's **content** verbatim and omits the label is complete, so both spellings are
#: accepted (docs/specs/04-workflows.md §8.1).
_DONE_WHEN_LABEL_RE = re.compile(r"^\s*(?:-\s*)?\**Done when:?\**\s*", re.IGNORECASE)

#: The report's coverage heading — the last ``##`` section, so a report cannot append a
#: narrative section after the one thing the checker reads.
_COVERAGE_HEADING = "## Coverage"

#: ``Verdict: READY`` on a line of its own. M3's rule (docs/specs/09-risks-and-acceptance.md §18) applied to this
#: vocabulary: only markdown emphasis may surround the label and the value, so a heading, a
#: code span or a sentence that merely mentions the word is never a declaration.
_VERDICT_LABEL = "Verdict:"

#: ``### 3. <title>`` — one numbered decision.
_DECISION_HEADING_RE = re.compile(r"^###[ \t]+(?P<number>\d+)\.[ \t]*(?P<title>\S.*)$")

#: ``- Options: a | b`` — one of a decision's four fields.
_DECISION_FIELD_RE = re.compile(
    r"^[ \t]*[-*][ \t]*(?P<field>"
    + "|".join(re.escape(field) for field in PREFLIGHT_DECISION_FIELDS)
    + r"):[ \t]*(?P<value>.*)$"
)

#: The ``path:Symbol`` pin a decision must carry, as a backticked code span.
_PIN_RE = re.compile(r"`(?P<pin>[^`\s:]+:[A-Za-z_][\w.]*)`")


def preflight_report_rel(config: ResolvedConfig, entry: RoadmapTask) -> str:
    """The preflight report's repo-relative path for ``entry`` (requirement 1).

    ``<paths.implementation_results_dir>/<phase>-<task>/preflight-report.md`` — the
    ``entry.key`` form the shipped implementation-results trees use, so the report sits
    beside the build results the same task later writes. It takes the **resolved** config
    (never a default literal) for the same reason every other consumer does, and it is
    repo-relative because the rung reads it from the **control** worktree: the preflight's
    own PR is merged to the base branch before this task runs, so a copy in the task
    worktree alone does not satisfy it (07-C8.3).
    """
    directory = str(config["paths.implementation_results_dir"].value)
    return (Path(directory) / entry.key / PREFLIGHT_REPORT_NAME).as_posix()


def _declared_preflight_verdict(report: str) -> tuple[str | None, list[str]]:
    """The report's declared verdict plus every defect in the declaration (requirement 2).

    A **bare** line: a markdown heading (``## Verdict: READY``), a code span and a sentence
    that mentions the word are all rejected, and a trailing full stop is tolerated because
    it is punctuation around the value, not part of it. Several declarations are legal only
    when they agree, so a report that states two verdicts is a defect rather than
    last-one-wins — the workflow must never act on a report it had to interpret.
    """
    declared: list[tuple[int, str]] = []
    for number, line in enumerate(report.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "`" in stripped:
            continue
        candidate = stripped.lstrip("*_ ")
        if not candidate.startswith(_VERDICT_LABEL):
            continue
        # Markdown emphasis is decoration (`**NEEDS A DECISION FIRST**.`) and a trailing full
        # stop is punctuation around the value, never part of it; anything else after the
        # label is prose, which leaves the value outside the closed vocabulary below.
        value = (
            candidate[len(_VERDICT_LABEL) :]
            .translate({ord(mark): None for mark in "*_`"})
            .strip()
            .rstrip(".")
            .strip()
        )
        declared.append((number, value))
    if not declared:
        return None, [
            "no bare `Verdict:` line: state exactly one of "
            + ", ".join(PREFLIGHT_VERDICTS)
            + " on a line of its own"
        ]
    values = {value for _number, value in declared}
    defects: list[str] = []
    for number, value in declared:
        if value not in PREFLIGHT_VERDICTS:
            defects.append(
                f"line {number}: `Verdict: {value}` is not one of "
                + ", ".join(PREFLIGHT_VERDICTS)
            )
    if len(values) > 1:
        defects.append(
            "contradictory `Verdict:` lines ("
            + "; ".join(f"line {number}: {value}" for number, value in declared)
            + "): a report states one verdict"
        )
    unique = sorted(values)
    verdict = unique[0] if len(unique) == 1 else None
    if verdict is not None and verdict not in PREFLIGHT_VERDICTS:
        verdict = None
    return verdict, defects


def _report_decisions(
    lines: list[str],
) -> tuple[dict[int, dict[str, str]], list[str]]:
    """Every numbered decision's fields, plus the defects in how they are declared.

    A decision is a ``### <n>. <title>`` heading followed by its four fields. The heading
    form (rather than a list item) keeps the numbering out of the way of the coverage
    dispositions that reference it, and a duplicate number is a defect because
    ``decision <n>`` would then be ambiguous.

    A field's value is markdown prose, so it may wrap: an **indented** continuation line
    belongs to the field above it and is folded in with one space, exactly as a reader sees
    it. Without that, a wrapped ``Options:`` whose `` | `` fell on the second line would be
    refused as "one option", which is a false defect in a well-formed report (the C8.4
    producer wraps at ~90 columns). A blank line, a heading or an unindented line ends the
    value, so the fold can never leak into a following section.
    """
    decisions: dict[int, dict[str, str]] = {}
    defects: list[str] = []
    current: dict[str, str] | None = None
    current_number: int | None = None
    current_field: str | None = None
    for number, line in enumerate(lines, 1):
        heading = _DECISION_HEADING_RE.match(line)
        if heading is not None:
            index = int(heading.group("number"))
            if index in decisions:
                defects.append(f"decision {index} is declared twice (line {number})")
            current = {}
            current_number = index
            decisions[index] = current
            current_field = None
            continue
        field = _DECISION_FIELD_RE.match(line)
        if field is not None:
            name = field.group("field")
            if current is None:
                defects.append(
                    f"line {number}: `{name}:` appears outside any decision heading"
                )
                current_field = None
                continue
            if name in current:
                defects.append(f"decision {current_number} repeats its `{name}:` field")
            current[name] = field.group("value").strip()
            current_field = name
            continue
        if (
            current is not None
            and current_field is not None
            and line[:1].isspace()
            and line.strip()
        ):
            current[current_field] = f"{current[current_field]} {line.strip()}".strip()
            continue
        current_field = None
    return decisions, defects


def _coverage_entry(line: str) -> tuple[str, str] | None:
    """One ``- <disposition> :: <fragment>`` coverage line as ``(tag, fragment)``.

    The separator is exactly ``\" :: \"``: the tag never contains it and the fragment is
    everything after it, byte for byte — a fragment that itself contains ``::`` is still
    reproduced exactly, because only the first separator is consumed, and the line is **not**
    right-stripped, because a fragment that ends a line mid-sentence keeps the space before
    the next fragment's first word.
    """
    if not line.startswith(("- ", "* ")):
        return None
    tag, separator, fragment = line[2:].partition(" :: ")
    if not separator:
        return None
    tag = tag.strip()
    if tag == "entry":
        return "entry", fragment
    decision = re.fullmatch(r"decision[ \t]+(\d+)", tag)
    if decision is not None:
        return f"decision {int(decision.group(1))}", fragment
    cited = re.fullmatch(r"cited[ \t]+(.+)", tag)
    if cited is not None:
        return f"cited {' '.join(cited.group(1).split())}", fragment
    return None


def _coverage_fragments(
    report_lines: list[str],
) -> tuple[list[tuple[str, str]] | None, list[str]]:
    """The ``## Coverage`` section's entries, plus every defect in the section itself.

    ``None`` (with a defect) means the report has no usable coverage section at all: the
    heading is missing, appears twice, or is not the report's last ``##`` section. A blank
    line inside the section is formatting; any other line that is not a coverage entry is a
    defect, because it is either a dropped fragment or prose the checker cannot attribute.
    """
    headings = [
        number
        for number, line in enumerate(report_lines)
        if line.strip().startswith("## ")
    ]
    coverage = [
        number
        for number in headings
        if report_lines[number].strip().rstrip(":").lower()
        == _COVERAGE_HEADING.rstrip(":").lower()
    ]
    if not coverage:
        return None, [f"no `{_COVERAGE_HEADING}` section: the report must end with one"]
    defects: list[str] = []
    if len(coverage) > 1:
        defects.append(f"`{_COVERAGE_HEADING}` appears {len(coverage)} times")
    start = coverage[-1]
    trailing = [number for number in headings if number > start]
    if trailing:
        defects.append(
            f"`{_COVERAGE_HEADING}` must be the report's last section; line "
            f"{trailing[0] + 1} starts another"
        )
    entries: list[tuple[str, str]] = []
    for number in range(start + 1, len(report_lines)):
        line = report_lines[number]
        if not line.strip():
            continue
        entry = _coverage_entry(line)
        if entry is None:
            defects.append(
                f"line {number + 1} is not a coverage entry: expected "
                "`- decision <n> :: <fragment>`, `- cited <label> :: <fragment>` or "
                "`- entry :: <fragment>`"
            )
            continue
        entries.append(entry)
    if not entries:
        defects.append(f"`{_COVERAGE_HEADING}` carries no coverage entries")
    return entries, defects


def _coverage_forms(block: str) -> tuple[str, ...]:
    """The reconstructions of ``block`` a coverage section may produce (requirement 3).

    The entry's block is quoted with its own field label (``  - Done when: ``), and the
    fragments may reproduce it — or reproduce the field's **content** and omit the label,
    which is a markdown field name rather than entry text. Both are complete; they differ
    only in that fixed prefix, so nothing a dropped, reordered, overlapping or reworded
    fragment would change becomes acceptable (docs/specs/04-workflows.md §8.1).
    """
    label = _DONE_WHEN_LABEL_RE.match(block)
    if label is not None and label.end() < len(block):
        return (block, block[label.end() :])
    return (block,)


def _coverage_mismatch(reconstructed: str, block: str) -> str | None:
    """The first divergence between the rebuilt block and the entry's own block, or ``None``.

    One defect naming the offset and the two texts beside it is more useful than a
    line-by-line diff: a dropped fragment, a reordered fragment, an overlapping fragment and
    a reworded fragment all surface as one precise offset. The offset is measured against
    whichever accepted form the report came closest to, so a report that omitted the field
    label is still diagnosed at the character it really diverged at.
    """
    forms = _coverage_forms(block)

    def shared_prefix(form: str) -> int:
        limit = min(len(reconstructed), len(form))
        return next(
            (index for index in range(limit) if reconstructed[index] != form[index]), limit
        )

    if reconstructed in forms:
        return None
    nearest = max(forms, key=shared_prefix)
    offset = shared_prefix(nearest)
    window = 60
    return (
        f"the coverage fragments do not reproduce the entry's `Done when` block: they "
        f"diverge at character {offset} — the report has "
        f"{reconstructed[offset : offset + window]!r}, the entry has "
        f"{nearest[offset : offset + window]!r} "
        f"(report {len(reconstructed)} chars, entry {len(nearest)} chars)"
    )


def _preflight_report_gaps(
    report: str,
    *,
    done_block: str,
    cited_labels: Sequence[str],
) -> list[str]:
    """Every defect that stops the workflow acting on a preflight report (requirement 3).

    Pure, deterministic and Pi-free: it validates the report's **shape and its coverage**,
    and never judges whether a ``cited``/``entry`` disposition is *true* — that stays the
    operator's read of the named report. What it makes impossible is a *silently dropped*
    seam: every line of the entry's ``Done when`` block must appear, verbatim and in order,
    behind exactly one disposition, and every ``decision <n>`` it names must exist with all
    four fields. A ``READY`` verdict whose coverage is incomplete is one of these defects,
    never a silent pass.

    ``done_block`` is :func:`_done_when_block`'s output — the same text the stage's context
    and the ``P2`` evidence bundle carry, and the one thing a report may restate without the
    block's ``Done when:`` field label (:func:`_coverage_forms`) — and ``cited_labels`` is the labels
    :func:`_cited_specs` enumerated, so the two readers cannot disagree about what an entry
    cites (G1.2's rule, extended here).

    The caller prints every returned defect and refuses exit 3 (needs human: a report is
    repaired by a human or regenerated by a re-run, never guessed at), which is the same
    shape as :func:`_refuse_spec_gaps` (Z19).
    """
    report_lines = report.splitlines()
    defects: list[str] = []

    verdict, verdict_defects = _declared_preflight_verdict(report)
    defects.extend(verdict_defects)

    decisions, decision_defects = _report_decisions(report_lines)
    defects.extend(decision_defects)

    entries, coverage_defects = _coverage_fragments(report_lines)
    defects.extend(coverage_defects)

    if entries is not None:
        labels = {" ".join(label.split()) for label in cited_labels}
        fragments: list[str] = []
        for tag, fragment in entries:
            fragments.append(fragment)
            if tag == "entry":
                continue
            if tag.startswith("decision "):
                index = int(tag.split()[1])
                if index not in decisions:
                    defects.append(
                        f"`{tag}` names a decision the report does not carry"
                    )
                continue
            label = tag[len("cited ") :]
            if label not in labels:
                defects.append(
                    f"`cited {label}` names a spec the entry does not cite "
                    f"(cited: {', '.join(sorted(labels)) or 'none'})"
                )
        reconstructed = "".join(fragments).replace(COVERAGE_BREAK, "\n")
        mismatch = _coverage_mismatch(reconstructed, done_block)
        if mismatch is not None:
            defects.append(mismatch)

    for index in sorted(decisions):
        fields = decisions[index]
        for name in PREFLIGHT_DECISION_FIELDS:
            if not fields.get(name):
                defects.append(f"decision {index} has no `{name}:` field")
        options = fields.get("Options")
        if options and "|" not in options:
            defects.append(
                f"decision {index} names one option: separate the options with ` | `"
            )
        pin = fields.get("Pin")
        if pin and _PIN_RE.search(pin) is None:
            defects.append(
                f"decision {index}'s `Pin:` carries no backticked `path:Symbol`"
            )

    # A `READY` verdict is never accepted on coverage it does not have: the coverage
    # defects above already refuse it, and this line keeps the rule stated where the
    # verdict is read.
    if verdict == PREFLIGHT_READY and defects:
        defects.append(
            "a `READY` verdict is only honoured on a report with no defects"
        )
    return defects

# ---------------------------------------------------------------------------
# The base-branch fetch-and-refuse (L1.1, docs/specs/04-workflows.md §§8.1, 8.8)
# ---------------------------------------------------------------------------

#: Exit code for a preflight/safety refusal (docs/specs/06-configuration.md §14). Owned here
#: rather than imported back from ``prompt``: the direction ``citations`` → ``prompt`` is
#: banned (Z81(b)), and the ``chain.py``/``cli.py`` precedent is a local literal per module.
EXIT_REFUSED = 4

def _verify_base_branch(repo: TargetRepo, *, no_fetch: bool) -> int | None:
    """Fetch and require the base branch to be current (L1.1, docs/specs/04-workflows.md §8.1).

    Returns :data:`EXIT_REFUSED` when the base branch is provably stale or diverged, else
    ``None``. The fetch outcome is reported as a warning but never decides the verdict on
    its own: the comparison against ``origin/<base>`` (last known refs after a failed
    fetch) is what refuses, so an offline run still catches a stale base. Every message is
    operator-facing on stderr and carries no credential (docs/specs/06-configuration.md §13).
    """
    base = repo.base_branch
    remote_ref = f"{REMOTE}/{base}"

    if no_fetch:
        print(
            f"warning: --no-fetch: base branch `{base}` was not verified against "
            f"`{remote_ref}`.",
            file=sys.stderr,
        )
        return None

    fetched, reason = git.fetch(repo.root, REMOTE)
    if not fetched:
        detail = f" ({reason})" if reason else ""
        print(
            f"warning: could not fetch `{REMOTE}`{detail}; comparing `{base}` against "
            f"the last known `{remote_ref}`.",
            file=sys.stderr,
        )

    local = git.rev_parse(repo.root, base)
    remote = git.rev_parse(repo.root, remote_ref)
    if local is None or remote is None:
        print(
            f"warning: cannot verify base branch `{base}` against `{remote_ref}` "
            f"(no such remote-tracking ref); continuing.",
            file=sys.stderr,
        )
        return None

    if local == remote:
        return None

    behind = git.is_ancestor(repo.root, local, remote)
    if behind is True:
        print(
            f"refusing: base branch `{base}` is behind `{remote_ref}`.\n"
            f"  local  {base}  {local}\n"
            f"  remote {remote_ref}  {remote}\n"
            "Run `git pull --ff-only` in the base worktree, then retry.",
            file=sys.stderr,
        )
        return EXIT_REFUSED

    ahead = git.is_ancestor(repo.root, remote, local)
    if ahead is True:
        print(
            f"warning: base branch `{base}` is ahead of `{remote_ref}` "
            f"(unpushed commits); continuing.",
            file=sys.stderr,
        )
        return None

    if behind is False and ahead is False:
        print(
            f"refusing: base branch `{base}` has diverged from `{remote_ref}`.\n"
            f"  local  {base}  {local}\n"
            f"  remote {remote_ref}  {remote}\n"
            "Reconcile the base branch with its remote before authoring.",
            file=sys.stderr,
        )
        return EXIT_REFUSED

    # ``is_ancestor`` answered ``None`` (git could not decide): warn, never pass as current.
    print(
        f"warning: could not verify whether base branch `{base}` is current with "
        f"`{remote_ref}`; continuing.",
        file=sys.stderr,
    )
    return None
