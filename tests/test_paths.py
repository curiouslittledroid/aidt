"""Tests for toolkit-root and target-repository path resolution (E0.4/E1.4).

The toolkit root resolves from the installed package location; the target repository
root resolves from git. The two are independent: the toolkit is installed outside any
product checkout (see ``docs/migration/EXTRACTION.md`` §3.1). Run state no longer lives
under the toolkit root (E1.4 / §3.10), so the old ``aidt_root``/``runs_dir`` aliases and
their names are gone.
"""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from aidw import paths
from aidw.paths import repo_root, toolkit_root


def test_toolkit_root_holds_the_shipped_assets() -> None:
    root = toolkit_root()
    assert root.is_dir()
    assert (root / "aidw").is_dir()
    assert (root / "prompts").is_dir()
    assert (root / "agent-configs").is_dir()
    assert (root / "agents").is_dir()
    assert (root / "pyproject.toml").is_file()


def test_toolkit_root_is_the_package_parent() -> None:
    package_file = Path(paths.__file__).resolve()
    assert toolkit_root() == package_file.parent.parent


def test_toolkit_root_matches_repo_root_in_this_checkout() -> None:
    """The toolkit repo's own root *is* the toolkit root: no ``aidt/`` wrapper (§5.2)."""
    assert toolkit_root() == repo_root()
    assert not (repo_root() / "aidt").exists()


def test_toolkit_root_is_independent_of_cwd(monkeypatch, tmp_path: Path) -> None:
    expected = toolkit_root()
    monkeypatch.chdir(tmp_path)
    assert toolkit_root() == expected


def test_repo_root_from_explicit_start() -> None:
    assert repo_root(Path(__file__).parent) == repo_root()


def test_no_old_helper_names_survive_under_aidw() -> None:
    """The literal E1.4 gate: ``rg "aidt_root|runs_dir" aidw/`` matches nothing.

    Implemented in Python rather than shelling out to ``rg`` so it runs in any CI
    environment. It covers parameter/local names too, not just the deleted functions.
    """
    aidw_dir = toolkit_root() / "aidw"
    offenders: list[str] = []
    for path in sorted(aidw_dir.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for banned in ("aidt_root", "runs_dir"):
            if banned in text:
                offenders.append(f"{path.relative_to(aidw_dir)}: {banned}")
    assert offenders == []


# ---------------------------------------------------------------------------
# 07-C2.1: the aidw directory through the optional `aidw.config.yaml` pointer
# (docs/specs/06-configuration.md §12.1, docs/specs/08-decisions.md §17 Z35, docs/specs/chain-contract.md §2.1)
# ---------------------------------------------------------------------------

#: Pinned seed/numRuns for the seeded property sweep below (pytest only, no hypothesis).
AIDW_DIR_PROPERTY_SEED = 20261208
AIDW_DIR_PROPERTY_RUNS = 60


def _target(tmp_path: Path) -> Path:
    """A bare directory standing in for a target repo root (no git: nothing spawns)."""
    target = tmp_path / "target"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _pointer(target: Path, text: str) -> Path:
    """Write ``<target>/aidw.config.yaml`` verbatim and return its path."""
    pointer = target / paths.AIDW_POINTER_FILENAME
    pointer.write_text(text, encoding="utf-8")
    return pointer


def test_no_pointer_resolves_the_default_aidw_directory(tmp_path: Path) -> None:
    """Hand-calculated §3.4 case: no pointer means ``<target>/aidw``, and nothing else."""
    target = _target(tmp_path)

    resolved = paths.resolve_aidw_dir(target)

    assert resolved.path == (target / "aidw").resolve()
    assert resolved.pointer is None
    assert resolved.problems == ()
    assert resolved.from_pointer is False


def test_the_pointer_relocates_the_aidw_directory(tmp_path: Path) -> None:
    """A repo-relative ``aidw_dir`` resolves under the target root (absolute wins)."""
    target = _target(tmp_path)
    (target / "docs" / "aidw").mkdir(parents=True)
    pointer = _pointer(target, "aidw_dir: docs/aidw\n")

    resolved = paths.resolve_aidw_dir(target)

    assert resolved.path == (target / "docs" / "aidw").resolve()
    assert resolved.pointer == pointer
    assert resolved.problems == ()
    assert resolved.from_pointer is True


def test_an_absolute_aidw_dir_wins_over_the_target_root(tmp_path: Path) -> None:
    """``_target_path`` semantics: ``target_root / absolute`` is the absolute path."""
    target = _target(tmp_path)
    outside = tmp_path / "shared-aidw"
    outside.mkdir()
    _pointer(target, f"aidw_dir: {outside}\n")

    resolved = paths.resolve_aidw_dir(target)

    assert resolved.path == outside.resolve()
    assert resolved.problems == ()


def test_a_pointer_naming_a_missing_directory_fails_closed_naming_both_paths(
    tmp_path: Path,
) -> None:
    """Requirement 3: one error, the pointer file **and** the missing path, no fallback."""
    target = _target(tmp_path)
    missing = target / "docs" / "aidw"
    pointer = _pointer(target, "aidw_dir: docs/aidw\n")

    resolved = paths.resolve_aidw_dir(target)

    assert resolved.from_pointer is True
    assert resolved.path == missing.resolve()
    assert len(resolved.problems) == 1
    message = resolved.problems[0]
    assert str(pointer) in message
    assert str(missing.resolve()) in message
    # It says what to create, and that the default location is not a fallback.
    assert "config.yaml" in message
    assert "no fallback" in message


def test_a_pointer_naming_a_file_instead_of_a_directory_fails_closed(
    tmp_path: Path,
) -> None:
    """``aidw_dir`` must be a directory; a file is the missing-directory refusal."""
    target = _target(tmp_path)
    (target / "docs").mkdir()
    (target / "docs" / "aidw").write_text("not a dir\n", encoding="utf-8")
    pointer = _pointer(target, "aidw_dir: docs/aidw\n")

    resolved = paths.resolve_aidw_dir(target)

    assert len(resolved.problems) == 1
    assert str(pointer) in resolved.problems[0]
    assert "is not a directory" in resolved.problems[0]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("aidw_dir: docs/aidw\nbogus: 1\n", "unknown key `bogus`", id="unknown-key"),
        pytest.param("aidw_dir: 7\n", "not a non-empty string", id="non-string"),
        pytest.param("aidw_dir: []\n", "not a non-empty string", id="non-string-list"),
        pytest.param("aidw_dir: ''\n", "not a non-empty string", id="empty-string"),
        pytest.param("- aidw_dir\n", "must be a YAML mapping", id="non-mapping-list"),
        pytest.param("", "must be a YAML mapping", id="empty-file"),
        pytest.param("{}", "declares no `aidw_dir`", id="no-key"),
    ],
)
def test_a_malformed_pointer_is_one_refusal_naming_the_pointer(
    tmp_path: Path, text: str, expected: str
) -> None:
    """Requirement 3: every shape failure is one problem, never a traceback or a fallback."""
    target = _target(tmp_path)
    pointer = _pointer(target, text)

    resolved = paths.resolve_aidw_dir(target)

    assert len(resolved.problems) == 1, resolved.problems
    assert expected in resolved.problems[0]
    assert str(pointer) in resolved.problems[0]
    # The path a caller must not use is still the default location, so a refusal can name
    # it — `from_pointer` and the non-empty problems are what forbid using it.
    assert resolved.from_pointer is True
    assert resolved.path == (target / "aidw").resolve()


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(b"aidw_dir: caf\xe9\n", id="non-utf8"),
        pytest.param(b"\xff\xfe\x00", id="binary"),
    ],
)
def test_an_unreadable_pointer_is_a_refusal_not_a_traceback(
    tmp_path: Path, raw: bytes
) -> None:
    """A non-UTF-8 pointer degrades to one refusal (the loader's issue-#77 precedent)."""
    target = _target(tmp_path)
    pointer = target / paths.AIDW_POINTER_FILENAME
    pointer.write_bytes(raw)

    resolved = paths.resolve_aidw_dir(target)

    assert len(resolved.problems) == 1
    assert str(pointer) in resolved.problems[0]


def test_the_pointer_resolution_is_pure_and_spawns_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One file read: nothing is created or mutated, and no process is spawned."""
    target = _target(tmp_path)
    (target / "docs" / "aidw").mkdir(parents=True)
    _pointer(target, "aidw_dir: docs/aidw\n")
    before = sorted(p.relative_to(target).as_posix() for p in target.rglob("*"))

    def _no_spawn(*_args, **_kwargs):  # noqa: ANN001 - the test's own signature
        raise AssertionError("resolve_aidw_dir must not spawn a process")

    monkeypatch.setattr(paths.subprocess, "run", _no_spawn)

    first = paths.resolve_aidw_dir(target)
    second = paths.resolve_aidw_dir(target)

    assert first == second
    after = sorted(p.relative_to(target).as_posix() for p in target.rglob("*"))
    assert after == before


def _random_pointer_text(rng: random.Random) -> str:
    """A random pointer body across the whole accepted/rejected shape space."""
    return rng.choice(
        [
            "",
            "\n",
            "- aidw_dir\n",
            "aidw_dir: docs/aidw\n",
            "aidw_dir: ./docs/../docs/aidw\n",
            "aidw_dir: 7\n",
            "aidw_dir: null\n",
            "aidw_dir: ''\n",
            "aidw_dir: /tmp/absolute-aidw\n",
            "aidw_dir: missing/dir\n",
            "aidw_dir: docs/aidw\nbogus: true\n",
            "aidw_dir: docs/aidw\n" * 2,
            "# only a comment\n",
        ]
    )


def test_aidw_directory_resolution_property(tmp_path: Path) -> None:
    """Seeded property sweep (pinned seed + numRuns) over pointer shapes.

    Invariants for every generated pointer: no exception; the result is an ``AidwDir``
    whose ``path`` is absolute and whose ``problems`` is a tuple of strings; a pointer that
    is absent is the only case with an empty ``problems`` and no ``pointer``; and a
    refusal never silently yields the *usable* default layout while claiming a pointer.
    """
    rng = random.Random(AIDW_DIR_PROPERTY_SEED)

    for index in range(AIDW_DIR_PROPERTY_RUNS):
        target = tmp_path / f"target-{index}"
        target.mkdir()
        (target / "docs" / "aidw").mkdir(parents=True)
        text = _random_pointer_text(rng)
        if text is not None:
            _pointer(target, text)

        resolved = paths.resolve_aidw_dir(target)

        assert isinstance(resolved, paths.AidwDir)
        assert resolved.path.is_absolute()
        assert isinstance(resolved.problems, tuple)
        assert all(isinstance(problem, str) and problem for problem in resolved.problems)
        if text is not None:
            assert resolved.from_pointer is True
            assert resolved.pointer == target / paths.AIDW_POINTER_FILENAME
        else:
            assert resolved.problems == ()
            assert resolved.path == (target / "aidw").resolve()


def test_the_provenance_vocabulary_is_exactly_the_three_tokens() -> None:
    """Requirement 6: `aidw doctor` renders exactly these three tokens, nothing else.

    A rename or a fourth label would change the line every pointer diagnosis is read
    from (docs/specs/08-decisions.md §17 Z35, docs/specs/chain-contract.md §2.1), so it is pinned here — beside the
    resolution that produces it — rather than only in doctor's rendering tests.
    """
    assert paths.PROVENANCES == ("pointer", "default", "absent")
    assert paths.PROVENANCE_POINTER == "pointer"
    assert paths.PROVENANCE_DEFAULT == "default"
    assert paths.PROVENANCE_ABSENT == "absent"
