"""Contract tests for ``aidw doctor``.

Three halves: the environment checks (``pi``/``gh``/``git``/``toolkit`` versions,
dependencies) with faked binaries; the E2.8 target-layout checks (``git version``,
``repo root``/``target repo``, ``workspace root``, ``state root``, ``control worktree``)
against *real* temporary repositories — a bare repo, the supported bare +
sibling-worktree layout, a single-checkout plain clone and the §3.2
clone-of-a-worktree trap; and the E3.5 ``target config`` plus E8.3 ``compat status``
checks against ``<target>/aidw/config.yaml`` (valid, missing, malformed and
incompatible).

E8.3 splits the D10 verdict out of ``target config``: ``compat status`` is the only
check that calls ``check_compatibility``, so an incompatible config is exactly one
FAIL. The seeded sweep at the bottom pins that split over generated configs. 07-C3.4
adds one more target-side line, ``chains``: the C3.1 validator's shape FAILs and one WARN
per approving (chain, protected gate), both pinned in their own section below.

The repo fixtures are deliberately local: E2.9's ``worktree_repo`` fixture covers only
the bare + ``main`` + ``task`` layout, while these tests add the bare-only, trap and
single-checkout layouts, so each is exercised against actual ``git worktree list``
output rather than a stubbed guard.
"""

from __future__ import annotations

import os
import random
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from aidw import __version__, doctor, git
from aidw.cli import app
from aidw.config import ERROR
from aidw.doctor import (
    FAIL,
    NO_TARGET_CONFIG,
    OK,
    WARN,
    _check_architecture_trigger,
    _check_compat,
    _check_dependencies,
    _check_gates_heading,
    _check_gh_version,
    _check_git_version,
    _check_pi,
    _check_path_scope_write_target,
    _check_python,
    _check_specs_dir,
    _check_target_config,
    _check_toolkit_version,
    _missing_gh_capabilities,
    _parse_gh_version,
    _parse_git_version,
    _parse_pi_version,
    collect_checks,
    run_doctor,
)
from aidw.paths import TargetRepo, WorkspacePaths
# M1.1 (docs/specs/02-architecture.md §4, docs/specs/08-decisions.md §17 Z23): the shared filename rule, imported from the non-workflow module
# the doctor now shares with the prompt workflow — never from ``aidw.workflows.prompt``.
from aidw.specs import spec_document_number
from aidw.target_config import (
    SUPPORTED_SCHEMA_VERSION,
    check_compatibility,
    format_issues,
    load_target_config,
    resolve_config,
)

runner = CliRunner()

FAKE_ORIGIN = "https://github.com/acme/widget.git"
GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "t@example.com",
}

#: The E2.8 checks, in report order.
NEW_CHECKS = ("git version", "repo root", "workspace root", "state root", "control worktree")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's real target/state overrides out of these tests."""
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)


def _named(checks: list[doctor.Check], name: str) -> doctor.Check:
    """The single check called ``name`` (doctor check names are unique)."""
    matches = [check for check in checks if check.name == name]
    assert len(matches) == 1, [check.name for check in checks]
    return matches[0]


# ---------------------------------------------------------------------------
# git fixtures: four real layouts (mirrors tests/test_layout.py)
# ---------------------------------------------------------------------------


def _git_run(directory: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=directory,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, **GIT_IDENTITY},
    )


#: The §3.4 ``paths:`` read-paths every fixture repo carries (E3.7). The defaults are
#: Mythical Forge's layout (D17/R7), so ``target config`` validates them in a config-less
#: repo too: a fixture without them is a FAIL, not a convenience. ``TEMPLATE.md``
#: satisfies both ``implementation_results_dir`` and ``build_results_template``; the two
#: ``.gitkeep`` files exist because git tracks no empty directory, so a placeholder is what
#: makes ``docs/tasks/``/``docs/task-prompts/`` exist in a clone and its worktrees.
_READ_PATH_FILES = {
    "docs/tasks/.gitkeep": "",
    "docs/task-prompts/.gitkeep": "",
    "docs/implementation-results/TEMPLATE.md": "# Build results template\n",
}


def _init_committed_repo(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    _git_run(directory, "init", "-q", "-b", "main")
    (directory / "f.txt").write_text("x", encoding="utf-8")
    # Committed (not just written), so every bare clone and worktree built from this seed
    # inherits the read-paths (E3.7).
    for rel, text in _READ_PATH_FILES.items():
        path = directory / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git_run(directory, "add", ".")
    _git_run(directory, "commit", "-qm", "init")


def _make_bare(tmp_path: Path, *, remote: str | None = FAKE_ORIGIN) -> Path:
    """A bare clone of a committed seed at ``tmp_path/bare.git``."""
    seed = tmp_path / "seed"
    _init_committed_repo(seed)
    bare = tmp_path / "bare.git"
    _git_run(tmp_path, "clone", "--bare", "-q", str(seed), str(bare))
    if remote is not None:
        _git_run(bare, "remote", "set-url", "origin", remote)
    return bare


def _make_supported(
    tmp_path: Path, *, task_worktree: bool = False, remote: str | None = FAKE_ORIGIN
) -> tuple[Path, Path]:
    """The §3.2 supported layout: bare repo plus sibling control/task worktrees."""
    bare = _make_bare(tmp_path, remote=remote)
    control = tmp_path / "main"
    _git_run(bare, "worktree", "add", "-q", str(control), "main")
    if task_worktree:
        _git_run(bare, "worktree", "add", "-q", "-b", "task", str(tmp_path / "task"), "main")
    return bare, control


def _write_target_config(repo: Path, text: str | bytes) -> Path:
    """Write ``<repo>/aidw/config.yaml`` verbatim and return its path.

    ``bytes`` are written raw so the non-UTF-8 vector (review follow-up #77) can put
    undecodable bytes in the file the way an editor saving latin-1 would.
    """
    path = repo / "aidw" / "config.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def _make_plain_clone(tmp_path: Path, name: str = "plain") -> Path:
    """A single-checkout plain clone (``common_dir == <root>/.git``)."""
    repo = tmp_path / name
    _init_committed_repo(repo)
    _git_run(repo, "remote", "add", "origin", FAKE_ORIGIN)
    return repo


def _make_trap(tmp_path: Path, *, remote: str | None = FAKE_ORIGIN) -> tuple[Path, Path]:
    """The §3.2 rejected layout: a plain clone with a linked worktree hanging off it."""
    seed = tmp_path / "seed"
    _init_committed_repo(seed)
    clone = tmp_path / "main"
    _git_run(tmp_path, "clone", "-q", str(seed), str(clone))
    if remote is None:
        _git_run(clone, "remote", "remove", "origin")
    else:
        _git_run(clone, "remote", "set-url", "origin", remote)
    child = tmp_path / "child"
    _git_run(clone, "worktree", "add", "-q", "-b", "child", str(child), "main")
    return clone, child

#: ``gh --help`` excerpts for a build that has sub-issue support, and one that predates it.
_CURRENT_GH_HELP = {
    "issue view --help": (
        "JSON FIELDS\n  assignees, body, number, parent, state, subIssues,\n"
        "  subIssuesSummary, title, url\n"
    ),
    "issue create --help": (
        "FLAGS\n  -t, --title string\n      --parent number   Add the new issue as a sub-issue\n"
    ),
}
_OLD_GH_HELP = {
    "issue view --help": "JSON FIELDS\n  assignees, author, body, number, state, title\n",
    "issue create --help": "FLAGS\n  -t, --title string\n",
}


def _install_gh(
    monkeypatch: pytest.MonkeyPatch,
    *,
    version: str | None = "gh version 2.97.0 (2026-07-31)",
    help_output: dict[str, str] | None = None,
    path: str | None = "/usr/local/bin/gh",
    version_exit: int = 0,
) -> list[list[str]]:
    """Stand in for ``gh``; returns the list of argv arrays the checks invoked."""
    monkeypatch.setattr(doctor.shutil, "which", lambda _name: path)
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], cwd: object = None) -> tuple[int, str]:
        assert cmd[0] == "gh", f"unexpected command: {cmd}"
        calls.append(cmd)
        if cmd[1] == "--version":
            return version_exit, version or ""
        if help_output is None:
            return 1, "gh: help unavailable"
        return 0, help_output.get(" ".join(cmd[1:]), "")

    monkeypatch.setattr(doctor, "_run", fake_run)
    return calls


def _install_pi(
    monkeypatch: pytest.MonkeyPatch,
    *,
    version: str | None = "1.2.0",
    path: str | None = "/usr/local/bin/pi",
    version_exit: int = 0,
) -> list[list[str]]:
    """Stand in for ``pi``; returns the list of argv arrays the checks invoked."""
    monkeypatch.setattr(doctor.shutil, "which", lambda _name: path)
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], cwd: object = None) -> tuple[int, str]:
        assert cmd[0] == "pi", f"unexpected command: {cmd}"
        calls.append(cmd)
        return version_exit, version or ""

    monkeypatch.setattr(doctor, "_run", fake_run)
    return calls


def test_python_check_ok() -> None:
    check = _check_python()
    assert check.status == OK


def test_dependencies_importable() -> None:
    check = _check_dependencies()
    assert check.status == OK


def test_collect_checks_returns_results(fake_external_clis: None) -> None:  # noqa: ARG001
    checks = collect_checks()
    assert checks
    # Findings must be within the known status vocabulary.
    for check in checks:
        assert check.status in (OK, "WARN", FAIL)


def test_parse_pi_version() -> None:
    assert _parse_pi_version("0.74.2") == (0, 74, 2)
    assert _parse_pi_version("1.2.0 (node v24.18.0)") == (1, 2, 0)
    assert _parse_pi_version("pi 0.85.0") == (0, 85, 0)
    assert _parse_pi_version("pi: command not found") is None


def test_pi_check_ok_for_supported_pi(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_pi(monkeypatch, version="1.2.0")
    check = _check_pi()
    assert check.status == OK
    assert "1.2.0" in check.detail
    assert "/usr/local/bin/pi" in check.detail


def test_pi_check_ok_at_the_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_pi(monkeypatch, version="pi 0.85.0")
    assert _check_pi().status == OK


def test_pi_check_fails_below_the_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    """The incident this check exists for: a stale ``pi`` shadowing a current one on PATH.

    It answered ``--version`` happily and then died loading extensions, which surfaced as a
    bare ``exit code 1`` with zero tokens in the run record.
    """
    _install_pi(monkeypatch, version="0.74.2", path="/Users/phil/.nvm/versions/node/v22.9.0/bin/pi")
    check = _check_pi()
    assert check.status == FAIL
    assert "0.74.2" in check.detail
    assert "/Users/phil/.nvm/versions/node/v22.9.0/bin/pi" in check.detail
    assert "0.85.0" in check.detail
    assert "which -a pi" in check.detail


def test_pi_check_warns_when_version_unreadable(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unparseable or failing ``--version`` is not proof of an old Pi."""
    _install_pi(monkeypatch, version="", version_exit=1)
    assert _check_pi().status == WARN


def test_pi_check_fails_when_pi_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_pi(monkeypatch, path=None)
    assert _check_pi().status == FAIL


def test_parse_gh_version() -> None:
    assert _parse_gh_version("gh version 2.97.0 (2026-07-31)\nhttps://example") == (2, 97, 0)
    assert _parse_gh_version("gh: command not found") is None


def test_gh_version_check_ok_for_current_gh(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_gh(monkeypatch, help_output=_CURRENT_GH_HELP)
    check = _check_gh_version()
    assert check.status == OK
    assert "2.97.0" in check.detail
    assert "/usr/local/bin/gh" in check.detail


def test_gh_version_check_fails_for_stale_gh(monkeypatch: pytest.MonkeyPatch) -> None:
    """The incident this check exists for: an old ``gh`` shadowing a current one on PATH."""
    _install_gh(
        monkeypatch,
        version="gh version 2.65.0 (2025-01-06)",
        help_output=_OLD_GH_HELP,
        path="/Users/phil/.local/bin/gh",
    )
    check = _check_gh_version()
    assert check.status == FAIL
    assert "2.65.0" in check.detail
    assert "/Users/phil/.local/bin/gh" in check.detail
    assert "2.94.0" in check.detail
    assert "subIssues" in check.detail
    assert "--parent" in check.detail


def test_gh_version_check_fails_when_capability_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """A new version number alone is not enough; the capability probe is authoritative."""
    _install_gh(monkeypatch, help_output=_OLD_GH_HELP)
    check = _check_gh_version()
    assert check.status == FAIL
    assert "lacks" in check.detail


def test_gh_version_check_warns_when_gh_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_gh(monkeypatch, path=None)
    check = _check_gh_version()
    assert check.status == WARN


def test_gh_version_check_warns_when_version_unreadable(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_gh(monkeypatch, version_exit=1, help_output=_CURRENT_GH_HELP)
    check = _check_gh_version()
    assert check.status == WARN


def test_unreadable_probe_is_not_a_missing_capability(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_gh(monkeypatch, help_output=None)
    assert _missing_gh_capabilities() == []


# ---------------------------------------------------------------------------
# git version floor (EXTRACTION.md §3.2 "Minimum git": 2.31)
# ---------------------------------------------------------------------------


def _install_git(
    monkeypatch: pytest.MonkeyPatch,
    *,
    version: str | None = "git version 2.39.5 (Apple Git-154)",
    path: str | None = "/usr/bin/git",
    version_exit: int = 0,
) -> list[list[str]]:
    """Stand in for ``git``; returns the list of argv arrays the check invoked."""
    monkeypatch.setattr(doctor.shutil, "which", lambda _name: path)
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], cwd: object = None) -> tuple[int, str]:
        assert cmd[0] == "git", f"unexpected command: {cmd}"
        calls.append(cmd)
        return version_exit, version or ""

    monkeypatch.setattr(doctor, "_run", fake_run)
    return calls


def test_parse_git_version() -> None:
    assert _parse_git_version("git version 2.39.5 (Apple Git-154)") == (2, 39, 5)
    assert _parse_git_version("git version 2.31.0") == (2, 31, 0)
    assert _parse_git_version("git: command not found") is None


def test_git_version_check_ok_above_the_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_git(monkeypatch, version="git version 2.39.5 (Apple Git-154)")
    check = _check_git_version()
    assert check.status == OK
    assert "2.39.5" in check.detail
    assert "/usr/bin/git" in check.detail


def test_git_version_check_ok_at_the_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_git(monkeypatch, version="git version 2.31.0")
    assert _check_git_version().status == OK


def test_git_version_check_fails_below_the_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    """``--path-format=absolute`` needs git 2.31; older git fails inside every command."""
    _install_git(monkeypatch, version="git version 2.30.9", path="/usr/local/bin/git")
    check = _check_git_version()
    assert check.status == FAIL
    assert "2.30.9" in check.detail
    assert "/usr/local/bin/git" in check.detail
    assert "2.31.0" in check.detail
    assert "--path-format=absolute" in check.detail


def test_git_version_check_fails_when_git_is_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Git is required by every command, so absence is a FAIL — unlike workflow-optional ``gh``."""
    _install_git(monkeypatch, path=None)
    check = _check_git_version()
    assert check.status == FAIL
    assert "required by every command" in check.detail


def test_git_version_check_warns_when_version_unreadable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failing ``--version`` is not proof of an old git, so it stays advisory."""
    _install_git(monkeypatch, version_exit=1)
    check = _check_git_version()
    assert check.status == WARN
    assert "/usr/bin/git" in check.detail


def test_git_version_check_warns_when_version_output_is_unreadable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A successful command with no parseable version is still unreadable."""
    _install_git(monkeypatch, version="git release unknown")
    check = _check_git_version()
    assert check.status == WARN
    assert "unknown version" in check.detail
    assert "/usr/bin/git" in check.detail


def test_git_version_is_checked_outside_a_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_external_clis: None  # noqa: ARG001
) -> None:
    """The floor is an environment check: it reports before the target early-return."""
    monkeypatch.chdir(tmp_path)

    checks = collect_checks()

    assert _named(checks, "git version").status == OK
    # E8.3: the toolkit version is the second environment fact that must survive the
    # repo early return, and is ordered with the git floor before the refusal.
    assert _named(checks, "toolkit version").status == OK
    assert _named(checks, "toolkit version").detail == __version__
    names = [check.name for check in checks]
    assert names.index("git version") < names.index("toolkit version")
    assert names.index("toolkit version") < names.index("repo root")
    assert _named(checks, "repo root").status == FAIL


def test_toolkit_version_check_reports_the_package_version() -> None:
    """E8.3: informational, always OK, and sourced from `aidw.__version__`."""
    check = _check_toolkit_version()

    assert check.name == "toolkit version"
    assert check.status == OK
    assert check.detail == __version__


def test_recorded_git_version_gate_row_matches_doctor_behaviour() -> None:
    """Review follow-up #64: the task's recorded audit must not contradict the code.

    Both unreadable-version cases are ``WARN`` at HEAD (the two tests above), so the
    ``build-results.md`` gate table may not record that case as a ❌ failure. A stale ❌
    in the permanent record misleads the next reader into thinking a gate failed when
    the suite is green — this row pins the record to the behaviour it claims.
    """
    doc = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "implementation-results"
        / "00-E2.8"
        / "build-results.md"
    )
    row = next(
        line
        for line in doc.read_text(encoding="utf-8").splitlines()
        if line.startswith("| git ≥ 2.31 floor")
    )

    assert "✅" in row
    assert "❌" not in row
    assert "version_exit=1" in row
    assert "_check_git_version" in row


# ---------------------------------------------------------------------------
# target-is-not-bare: a named FAIL with the §3.2 bootstrap (requirement 3)
# ---------------------------------------------------------------------------


def test_bare_target_fails_by_name_with_the_bootstrap(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    bare = _make_bare(tmp_path)

    checks = collect_checks(explicit=bare)

    check = _named(checks, "target repo")
    assert check.status == FAIL
    assert "bare repository" in check.detail
    assert f"git -C {bare.resolve()}" in check.detail
    assert "worktree add ../main main" in check.detail
    # A bare dir is not reported as the generic "repo root" refusal.
    assert "repo root" not in [c.name for c in checks]
    # Requirement 7: the toolkit root still reports past the early return.
    assert _named(checks, "toolkit root").status == OK
    assert run_doctor(explicit=bare) == 1


def test_bare_target_is_reachable_through_the_app_level_repo_option(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """``aidw --repo <bare> doctor`` — the app option precedes the subcommand."""
    bare = _make_bare(tmp_path)

    result = runner.invoke(app, ["--repo", str(bare), "doctor"])

    assert result.exit_code == 1, result.output
    assert "target repo" in result.stdout
    assert "bare repository" in result.stdout
    assert "worktree add ../main main" in result.stdout
    # The trap the task prompt warns about: a per-command --repo would be rejected.
    assert "No such option" not in result.output
    assert "Traceback" not in result.output


def test_bare_target_is_reachable_through_aidw_repo_environment(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """``AIDW_REPO`` participates in doctor target selection when no flag is given."""
    bare = _make_bare(tmp_path)

    result = runner.invoke(app, ["doctor"], env={"AIDW_REPO": str(bare)})

    assert result.exit_code == 1, result.output
    assert "target repo" in result.stdout
    assert "bare repository" in result.stdout
    assert "worktree add ../main main" in result.stdout


# ---------------------------------------------------------------------------
# control-worktree: the §3.2 clone-of-a-worktree trap, from both positions
# ---------------------------------------------------------------------------


def test_trap_clone_fails_the_control_worktree_check(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    clone, _child = _make_trap(tmp_path)

    checks = collect_checks(explicit=clone)

    control = _named(checks, "control worktree")
    assert control.status == FAIL
    assert "registered worktree" in control.detail
    assert "git clone --bare" in control.detail
    assert "worktree add ../main main" in control.detail
    # Fail before warn: the trap layout also puts state inside a tree, but a rejected
    # layout must never also report the advisory state-root WARN.
    assert _named(checks, "state root").status == OK
    assert run_doctor(explicit=clone) == 1


def test_trap_linked_child_fails_the_control_worktree_check(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    clone, child = _make_trap(tmp_path)

    checks = collect_checks(explicit=child)

    control = _named(checks, "control worktree")
    assert control.status == FAIL
    assert "registered worktree" in control.detail
    assert str(clone.resolve()) in control.detail
    assert _named(checks, "state root").status == OK
    assert run_doctor(explicit=child) == 1


def test_cli_doctor_from_the_trap_clone_exits_non_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_external_clis: None  # noqa: ARG001
) -> None:
    clone, _child = _make_trap(tmp_path)
    monkeypatch.chdir(clone)

    result = runner.invoke(app, ["doctor"])

    assert result.exit_code == 1, result.output
    assert "registered worktree" in result.stdout
    assert "Traceback" not in result.output


def test_cli_doctor_from_the_trap_linked_child_exits_non_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_external_clis: None  # noqa: ARG001
) -> None:
    _clone, child = _make_trap(tmp_path)
    monkeypatch.chdir(child)

    result = runner.invoke(app, ["doctor"])

    assert result.exit_code == 1, result.output
    assert "registered worktree" in result.stdout


# ---------------------------------------------------------------------------
# state-inside-tree: the §3.10 single-checkout WARN (requirement 6)
# ---------------------------------------------------------------------------


def test_single_checkout_warns_on_the_state_root_and_exits_zero(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    repo = _make_plain_clone(tmp_path)
    workspace = WorkspacePaths.resolve(TargetRepo.resolve(explicit=repo))

    checks = collect_checks(explicit=repo)

    state = _named(checks, "state root")
    assert state.status == WARN
    assert str(workspace.state_root) in state.detail
    assert str(repo.resolve()) in state.detail
    assert _named(checks, "control worktree").status == OK
    assert run_doctor(explicit=repo) == 0


def test_single_checkout_control_worktree_ok_detail_does_not_claim_non_membership(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """Review follow-up #63: in a plain clone the workspace root IS the sole
    registered worktree (the self-entry check_layout's len == 1 gate exempts),
    so the OK detail must echo the guard's outcome instead of asserting
    non-membership.
    """
    repo = _make_plain_clone(tmp_path)
    workspace = WorkspacePaths.resolve(TargetRepo.resolve(explicit=repo))
    # The trigger's ground truth: the workspace root is the one listed worktree.
    listed = [entry.path for entry in git.worktrees(workspace.workspace_root)]
    assert listed == [workspace.workspace_root]

    control = _named(collect_checks(explicit=repo), "control worktree")

    assert control.status == OK
    assert "guard passed" in control.detail
    assert "is not a second registered worktree" in control.detail
    assert "is not a registered worktree" not in control.detail


def test_single_checkout_cli_output_uses_the_accurate_control_worktree_detail(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """The corrected detail is visible in the user-facing doctor report."""
    repo = _make_plain_clone(tmp_path)

    result = runner.invoke(app, ["--repo", str(repo), "doctor"])

    assert result.exit_code == 0, result.output
    assert "control worktree" in result.stdout
    assert "clone-of-a-worktree guard passed" in result.stdout
    assert "is not a second registered worktree" in result.stdout
    assert "is not a registered worktree" not in result.stdout


# ---------------------------------------------------------------------------
# supported bare + sibling worktree: all five new checks OK (requirement 4/5/6)
# ---------------------------------------------------------------------------


def test_supported_layout_reports_the_new_checks_ok_from_each_worktree(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    _bare, control = _make_supported(tmp_path, task_worktree=True)

    for start in (control, tmp_path / "task"):
        checks = collect_checks(explicit=start)

        # All five new checks OK — no WARN among them. Unrelated checks (mcp config,
        # archify, …) legitimately may warn in a temporary repository.
        for name in NEW_CHECKS:
            assert _named(checks, name).status == OK, (start, name)
        # E8.3: a config-less repo is compatible by default (§3.4), so the new verdict
        # check is OK here too — the gate does not go red for the defaults case.
        assert _named(checks, "compat status").status == OK
        assert _named(checks, "workspace root").detail == str(tmp_path.resolve())
        assert run_doctor(explicit=start) == 0


# ---------------------------------------------------------------------------
# target config: EXTRACTION.md §3.4/§3.11, roadmap E3.5
# ---------------------------------------------------------------------------


def test_valid_target_config_reports_the_path_and_resolved_schema_version(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """§3.4: a valid config is ``OK`` and reports its resolved path and version."""
    _bare, control = _make_supported(tmp_path)
    config_path = _write_target_config(
        control, "schema_version: 1\nrepo:\n  base_branch: trunk\n"
    )

    check = _named(collect_checks(explicit=control), "target config")

    assert check.status == OK
    assert str(config_path.resolve()) in check.detail
    assert "schema version 1 (config)" in check.detail
    # A valid config never breaks the gate: the dirty worktree is only a WARN.
    assert run_doctor(explicit=control) == 0


@pytest.mark.parametrize(
    ("config_text", "warns"),
    [
        pytest.param(
            "schema_version: 1\n"
            "workflows:\n"
            "  implement:\n"
            "    stages:\n"
            "      - id: I4\n"
            "        when_paths: []\n",
            True,
            id="enabled-explicit-empty",
        ),
        pytest.param(
            "schema_version: 1\n"
            "workflows:\n"
            "  implement:\n"
            "    stages:\n"
            "      - id: I4\n"
            "        when_paths: [docs/diagrams]\n",
            False,
            id="enabled-non-empty",
        ),
        pytest.param(
            "schema_version: 1\n"
            "workflows:\n"
            "  implement:\n"
            "    stages:\n"
            "      - id: I4\n",
            False,
            id="enabled-absent-default",
        ),
        pytest.param(
            "schema_version: 1\n"
            "workflows:\n"
            "  implement:\n"
            "    stages:\n"
            "      - id: I4\n"
            "        enabled: false\n"
            "        when_paths: []\n",
            False,
            id="disabled-explicit-empty",
        ),
    ],
)
def test_doctor_warns_only_for_enabled_i4_with_an_empty_effective_path_set(
    tmp_path: Path,
    fake_external_clis: None,  # noqa: ARG001
    config_text: str,
    warns: bool,
) -> None:
    """S1.2: the warning is about an enabled, unconditionally-running I4 only."""
    _bare, control = _make_supported(tmp_path)
    if config_text:
        _write_target_config(control, config_text)

    checks = collect_checks(explicit=control)
    i4_warnings = [
        check
        for check in checks
        if check.status == WARN and "I4" in f"{check.name} {check.detail}"
    ]
    assert bool(i4_warnings) is warns
    if warns:
        assert len(i4_warnings) == 1
        detail = i4_warnings[0].detail
        assert "docs/architecture" in detail
        assert "diagram-input" in detail


#: Review follow-up #168 (PR #166): the two OK details for the architecture-trigger
#: check. An *undeclared* ``workflows.implement.stages`` list runs the registry
#: expansion, where I4 is repo-optional with default ``enabled: true``, so the toolkit
#: default ``docs/architecture`` trigger is in force; "not enabled" is only true when a
#: *declared* list omits I4 (whole-list override, §3.4) or disables it.
_I4_DEFAULT_DETAIL = "I4 update-architecture uses the toolkit default docs/architecture"
_I4_NOT_ENABLED_DETAIL = "I4 update-architecture not enabled"


@pytest.mark.parametrize(
    ("config_text", "expected_detail"),
    [
        pytest.param("", _I4_DEFAULT_DETAIL, id="no-config"),
        pytest.param(
            "schema_version: 1\n",
            _I4_DEFAULT_DETAIL,
            id="config-without-workflows",
        ),
        pytest.param(
            "schema_version: 1\nworkflows:\n  implement: {}\n",
            _I4_DEFAULT_DETAIL,
            id="implement-without-stages-key",
        ),
        pytest.param(
            "schema_version: 1\n"
            "workflows:\n"
            "  implement:\n"
            "    parallel_groups:\n"
            "      - [I3, I4]\n",
            _I4_DEFAULT_DETAIL,
            id="parallel-groups-declared-stages-not",
        ),
        pytest.param(
            "schema_version: 1\n"
            "workflows:\n"
            "  implement:\n"
            "    stages:\n"
            "      - id: I1\n"
            "      - id: I2\n"
            "      - id: I5\n"
            "      - id: I8\n"
            "      - id: I9\n"
            "      - id: I7\n"
            "      - id: I6\n",
            _I4_NOT_ENABLED_DETAIL,
            id="declared-list-omits-i4",
        ),
        pytest.param(
            "schema_version: 1\n"
            "workflows:\n"
            "  implement:\n"
            "    stages: []\n",
            _I4_NOT_ENABLED_DETAIL,
            id="declared-empty-list",
        ),
        pytest.param(
            "schema_version: 1\n"
            "workflows:\n"
            "  implement:\n"
            "    stages:\n"
            "      - id: I4\n"
            "        enabled: false\n",
            _I4_NOT_ENABLED_DETAIL,
            id="declared-disabled",
        ),
    ],
)
def test_doctor_architecture_trigger_distinguishes_undeclared_from_disabled(
    tmp_path: Path,
    fake_external_clis: None,  # noqa: ARG001
    config_text: str,
    expected_detail: str,
) -> None:
    """Review follow-up #168 (PR #166): an undeclared stages list is not a disabled I4.

    The declared-list-omits-I4 case keeps only the *core* ids (the repo-optional I3
    omitted too), so the entry list is one a repo could really ship after disabling the
    path-scoped stages wholesale.
    """
    _bare, control = _make_supported(tmp_path)
    if config_text:
        _write_target_config(control, config_text)

    check = _named(collect_checks(explicit=control), "architecture trigger")

    assert check.status == OK
    assert check.detail == expected_detail


# ---------------------------------------------------------------------------
# C1.2 — the advisory ``gates heading`` WARN
# ---------------------------------------------------------------------------


def _gates_heading_check(tmp_path: Path, *, heading: str, source: str = "AGENTS.md") -> doctor.Check:
    """The check over a supported layout whose chosen conventions source carries ``heading``."""
    _bare, control = _make_supported(tmp_path)
    path = control / source
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# Conventions\n\n{heading}\n\ncommands here\n", encoding="utf-8")
    return _check_gates_heading(control)


@pytest.mark.parametrize(
    "heading",
    ["## Gate Commands", "## Verification gates"],
    ids=["capital-c", "verification-gates"],
)
def test_c12_unrecognised_gates_like_heading_is_a_warn_naming_file_and_heading(
    tmp_path: Path, heading: str
) -> None:
    """Both shapes a natural reader writes: reported with the source and the heading."""
    check = _gates_heading_check(tmp_path, heading=heading)

    assert check.status == WARN
    assert "AGENTS.md" in check.detail
    assert heading in check.detail
    # The two fixes are named, so the operator can act on the WARN.
    assert "`## Gates`" in check.detail and "`## Gate commands`" in check.detail
    assert "gates_heading" in check.detail


@pytest.mark.parametrize(
    ("heading", "source", "config_text"),
    [
        ("## Gates", "AGENTS.md", None),
        ("## Gate commands", "aidw/conventions.md", None),
        # The toolkit's own shape: prefix matching, never `==`, keeps this silent.
        ("## Gates — run exactly these", "AGENTS.md", None),
        (
            "## Verification gates",
            "aidw/conventions.md",
            'schema_version: 1\ngates_heading: "## Verification gates"\n',
        ),
    ],
    ids=["bare-gates", "gate-commands", "suffixed-canonical", "declared-heading"],
)
def test_c12_recognised_or_declared_heading_is_silent(
    tmp_path: Path,
    heading: str,
    source: str,
    config_text: str | None,
) -> None:
    """Every recognised route is OK: bare, alias, suffixed canonical, and declared."""
    _bare, control = _make_supported(tmp_path)
    path = control / source
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# Conventions\n\n{heading}\n\ncommands here\n", encoding="utf-8")
    if config_text is not None:
        _write_target_config(control, config_text)

    check = _check_gates_heading(control)

    assert check.status == OK
    assert "unrecognised" not in check.detail


def test_c12_missing_config_and_missing_sources_degrade_to_nothing_to_report(
    tmp_path: Path,
) -> None:
    """A config-less, conventions-less repo is OK, and no crash on an unreadable config."""
    _bare, control = _make_supported(tmp_path)

    check = _check_gates_heading(control)

    assert check.status == OK
    assert not (control / "aidw" / "config.yaml").exists()

    # Unreadable (non-UTF-8) config: the loader degrades, the check still reports a WARN
    # for a heading nothing recognises rather than crashing or staying silent.
    _write_target_config(control, b"schema_version: 1\ngates_heading: caf\xe9\n")
    (control / "AGENTS.md").write_text(
        "# Conventions\n\n## Gate Commands\n\ncommands here\n", encoding="utf-8"
    )

    warn = _check_gates_heading(control)

    assert warn.status == WARN
    assert "## Gate Commands" in warn.detail


def test_c12_gates_heading_warn_never_fails_the_doctor(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """The WARN is advisory: a repo that only degrades still exits 0 (§8.1)."""
    _bare, control = _make_supported(tmp_path)
    (control / "AGENTS.md").write_text(
        "# Conventions\n\n## Gate Commands\n\ncommands here\n", encoding="utf-8"
    )

    checks = collect_checks(explicit=control)
    check = _named(checks, "gates heading")

    assert check.status == WARN
    assert not [item for item in checks if item.status == FAIL], [
        (item.name, item.detail) for item in checks if item.status == FAIL
    ]
    assert run_doctor(explicit=control) == 0


def test_missing_target_config_reports_defaults(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """§3.4: a target repo with no ``aidw/`` folder is valid, not an error."""
    _bare, control = _make_supported(tmp_path)
    config_path = control / "aidw" / "config.yaml"
    assert not config_path.exists()

    check = _named(collect_checks(explicit=control), "target config")

    assert check.status == OK
    # Review follow-up #78 kept, re-baselined once by 07-C2.1: the OK detail renders the
    # sentinel exactly once — the schema-version suffix is dropped when the resolved schema
    # version is unset, instead of doubling it ("absent — schema version absent"). The
    # sentinel is now the `absent` provenance token (docs/specs/08-decisions.md §17 Z35), alone, with no path,
    # because §3.4's config-less repo has no file to name.
    assert check.detail == NO_TARGET_CONFIG == "absent"
    assert check.detail.count("absent") == 1
    assert str(control) not in check.detail
    # The value the check renders comes from an *unset* resolved leaf, not a FAIL.
    declared = load_target_config(config_path)
    assert declared.source_path is None
    assert declared.issues == []
    assert resolve_config(declared)["schema_version"].is_set is False
    assert run_doctor(explicit=control) == 0


COMPAT_STATUS_CASES = [
    pytest.param(None, OK, None, id="config-less"),
    pytest.param("schema_version: 1\n", OK, None, id="supported-schema"),
    pytest.param(
        'schema_version: 1\nrequires_toolkit: ">=99.0.0"\n',
        FAIL,
        "requires_toolkit",
        id="unsatisfied-requires-toolkit",
    ),
    # C2.2: schema version 2 is supported now, so 3 is the refused-newer value.
    pytest.param("schema_version: 3\n", FAIL, "schema_version", id="newer-schema"),
]


@pytest.mark.parametrize(("text", "status", "field_name"), COMPAT_STATUS_CASES)
def test_compat_status_reports_the_d10_verdict(
    tmp_path: Path,
    fake_external_clis: None,  # noqa: ARG001
    text: str | None,
    status: str,
    field_name: str | None,
) -> None:
    """E8.3/D10: `compat status` is the single compatibility verdict.

    The config-less vector is the §3.4 valid defaults case, not a refusal: the check
    must not pre-test the file's existence.
    """
    _bare, control = _make_supported(tmp_path)
    if text is not None:
        _write_target_config(control, text)
    checks = collect_checks(explicit=control)

    compat = _named(checks, "compat status")

    assert compat.status == status, compat.detail
    if field_name is None:
        assert __version__ in compat.detail
    else:
        assert field_name in compat.detail
    # A bare/incompatible config is a non-zero doctor exit; compatible ones stay green.
    assert run_doctor(explicit=control) == (1 if status == FAIL else 0)


def test_collect_checks_evaluates_compatibility_once(
    tmp_path: Path,
    fake_external_clis: None,  # noqa: ARG001
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E8.3: moving the verdict creates one compatibility evaluation, not two."""
    _bare, control = _make_supported(tmp_path)
    # C2.2: 3 (not 2) is incompatible now; the test only counts evaluations.
    _write_target_config(control, "schema_version: 3\n")
    calls: list[tuple[object, str]] = []
    real_check_compatibility = doctor.check_compatibility

    def spy(declared: object, *, toolkit_version: str) -> list[object]:
        calls.append((declared, toolkit_version))
        return real_check_compatibility(declared, toolkit_version=toolkit_version)  # type: ignore[arg-type]

    monkeypatch.setattr(doctor, "check_compatibility", spy)

    checks = collect_checks(explicit=control)

    assert len(calls) == 1
    assert calls[0][1] == __version__
    assert _named(checks, "target config").status == OK
    assert _named(checks, "compat status").status == FAIL


MALFORMED_CONFIG_CASES = [
    pytest.param(
        "schema_version: 1\npaths:\n  foo: bar\n",
        "`paths.foo`",
        id="unknown-key",
    ),
    pytest.param('schema_version: "1"\n', "`schema_version`", id="wrong-type"),
    pytest.param(
        "repo:\n  base_branch: trunk\n",
        "`schema_version`",
        id="missing-schema-version",
    ),
    # Review follow-up #77: byte 0xe9 is invalid UTF-8, so the loader fails at decode
    # time (UnicodeDecodeError, a ValueError) rather than at parse time.
    pytest.param(
        b"schema_version: 1\nname: caf\xe9\n",
        "cannot read/parse config",
        id="non-utf-8",
    ),
]


@pytest.mark.parametrize(("text", "field_path"), MALFORMED_CONFIG_CASES)
def test_malformed_target_config_fails_naming_the_field_path(
    tmp_path: Path,
    fake_external_clis: None,  # noqa: ARG001
    text: str | bytes,
    field_path: str,
) -> None:
    """Fail closed: a malformed config is a FAIL whose detail names the field path."""
    _bare, control = _make_supported(tmp_path)
    _write_target_config(control, text)

    check = _named(collect_checks(explicit=control), "target config")

    assert check.status == FAIL
    assert str((control / "aidw" / "config.yaml").resolve()) in check.detail
    assert field_path in check.detail
    assert run_doctor(explicit=control) == 1


def test_cli_doctor_reports_malformed_target_config_and_exits_non_zero(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """The user-facing command names the config field when validation fails."""
    _bare, control = _make_supported(tmp_path)
    config_path = _write_target_config(control, "schema_version: 1\npaths:\n  foo: bar\n")

    result = runner.invoke(app, ["--repo", str(control), "doctor"])

    assert result.exit_code == 1, result.output
    assert str(config_path.resolve()) in result.stdout
    assert "`paths.foo`" in result.stdout
    assert "Traceback" not in result.output


def test_cli_doctor_reports_non_utf8_target_config_and_exits_non_zero(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """Review follow-up #77: an undecodable config fails closed at the CLI boundary."""
    _bare, control = _make_supported(tmp_path)
    config_path = _write_target_config(control, b"schema_version: 1\nname: caf\xe9\n")

    result = runner.invoke(app, ["--repo", str(control), "doctor"])

    assert result.exit_code == 1, result.output
    assert str(config_path.resolve()) in result.stdout
    assert "cannot read/parse config" in result.stdout
    assert "Traceback" not in result.output


INCOMPATIBLE_CONFIG_CASES = [
    # C2.2: the refused-newer value moves with `SUPPORTED_SCHEMA_VERSION` (now 2).
    pytest.param("schema_version: 3\n", "schema_version", id="newer-schema"),
    pytest.param(
        'schema_version: 1\nrequires_toolkit: ">=99.0.0"\n',
        "requires_toolkit",
        id="unsatisfied-requires-toolkit",
    ),
]


@pytest.mark.parametrize(("text", "field_name"), INCOMPATIBLE_CONFIG_CASES)
def test_incompatible_target_config_fails_naming_the_field(
    tmp_path: Path,
    fake_external_clis: None,  # noqa: ARG001
    text: str,
    field_name: str,
) -> None:
    """§3.11/D10: the compatibility refusal is `compat status`, naming the field.

    E8.3 moved the verdict out of ``target config`` instead of copying it: the same
    config is ``OK`` on that line (it parses, resolves and its read-paths exist).
    """
    _bare, control = _make_supported(tmp_path)
    _write_target_config(control, text)
    checks = collect_checks(explicit=control)

    target = _named(checks, "target config")
    compat = _named(checks, "compat status")

    assert target.status == OK, target.detail
    assert field_name not in target.detail
    assert compat.status == FAIL
    assert field_name in compat.detail
    assert run_doctor(explicit=control) == 1


def test_malformed_and_incompatible_errors_are_both_reported(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """Loader ERRORs stay on `target config`; the D10 verdict is `compat status`.

    E8.3 split what E3.5 unioned: two independent failures, two named checks, each
    surface naming only its own field path — never both on both lines.
    """
    _bare, control = _make_supported(tmp_path)
    # C2.2: 3 is the refused-newer value now that schema version 2 is supported.
    _write_target_config(control, "schema_version: 3\nbogus: true\n")
    checks = collect_checks(explicit=control)

    target = _named(checks, "target config")
    compat = _named(checks, "compat status")

    assert target.status == FAIL
    assert "unknown key `bogus`" in target.detail
    assert "`schema_version` 3 is newer" not in target.detail
    assert compat.status == FAIL
    assert "`schema_version` 3 is newer" in compat.detail
    assert "bogus" not in compat.detail
    assert run_doctor(explicit=control) == 1


# ---------------------------------------------------------------------------
# C2.2: the `chains:` gate is a loader error on `target config`, not a verdict
# ---------------------------------------------------------------------------


def test_c22_v1_with_chains_fails_target_config_while_compat_status_stays_ok(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """Design §17 Z36: doctor reports the mismatch on `target config`, not `compat status`.

    The gate is a *loader* error, so it flows through ``load_and_resolve`` onto the
    `target config` line; the pure D10 verdict is untouched and still says the v1 config is
    compatible (E8.3's exactly-one-check invariant).
    """
    _bare, control = _make_supported(tmp_path)
    _write_target_config(control, "schema_version: 1\nchains:\n")
    checks = collect_checks(explicit=control)

    target = _named(checks, "target config")
    compat = _named(checks, "compat status")

    assert target.status == FAIL, target.detail
    for token in ("chains", "1", str(SUPPORTED_SCHEMA_VERSION)):
        assert token in target.detail
    assert "unknown key" not in target.detail
    assert compat.status == OK, compat.detail
    # The verdict line names the file and the toolkit, never the gate's message.
    assert "`chains` requires" not in compat.detail
    assert run_doctor(explicit=control) == 1


def test_c22_v2_with_chains_passes_both_target_side_lines(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """The v2 happy path: `chains:` is a legal declaration and doctor is green."""
    _bare, control = _make_supported(tmp_path)
    _write_target_config(
        control, "schema_version: 2\nchains:\n  task-to-pr:\n    steps: []\n"
    )
    checks = collect_checks(explicit=control)

    assert _named(checks, "target config").status == OK
    assert "schema version 2 (config)" in _named(checks, "target config").detail
    assert _named(checks, "compat status").status == OK
    assert run_doctor(explicit=control) == 0


def test_c22_v3_fails_compat_status_while_target_config_stays_ok(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """The `>` boundary is unchanged: a too-new version is the D10 verdict only."""
    _bare, control = _make_supported(tmp_path)
    _write_target_config(control, "schema_version: 3\nchains:\n")
    checks = collect_checks(explicit=control)

    target = _named(checks, "target config")
    compat = _named(checks, "compat status")

    assert target.status == OK, target.detail
    assert "chains" not in target.detail
    assert compat.status == FAIL
    assert "is newer than this toolkit understands" in compat.detail
    assert run_doctor(explicit=control) == 1


# ---------------------------------------------------------------------------
# 07-C3.4: the `chains` check — shape FAILs and the protected-gate WARN
# (docs/specs/08-decisions.md §17 Z34/Z47, docs/specs/chain-contract.md §7.3)
# ---------------------------------------------------------------------------
#
# One line named `chains`, separate from `target config`/`compat status`: it validates the
# declared block through `load_chains` (FAIL, each issue's dotted path rendered by
# `format_issues`) and warns once per approving (chain, protected gate). The WARN keeps
# `run_doctor` at exit 0 and a shape refusal keeps it non-zero.
#
# 07-C5.3 makes the loader refuse an unlicensed protected-gate `approve` (§7.3), so the WARN
# cases re-baseline onto a config that **declares the lever** — the licensed approval is the
# only one that reaches the WARN — and the unlicensed file is the new FAIL case below.

#: A v2 chain whose single step approves one protected gate, plus the lever's name.
CHAINS_PROTECTED_CONFIG = (
    "schema_version: 2\n"
    "chains:\n"
    "  release:\n"
    "    steps:\n"
    "      - id: implement\n"
    "        workflow: implement\n"
    "        gates: {approve-implementation-pr: approve}\n"
)

CHAINS_LEVER = "allow_unattended_gates: true"

#: The same file with the repo-wide lever declared: the approval now **loads**, so C3.4's
#: WARN (the accepted cost of widening the boundary) is what the `chains` line reports.
CHAINS_LICENSED_CONFIG = CHAINS_PROTECTED_CONFIG + CHAINS_LEVER + "\n"


@pytest.mark.parametrize(
    ("body", "dotted_path"),
    [
        pytest.param(
            "      - id: implement\n"
            "        workflow: implement\n"
            "        gate: merge-check\n",
            "chains.release.steps[0].gate",
            id="two-step-types",
        ),
        pytest.param(
            "      - id: implement\n        workflow: implement\n        bogus: 1\n",
            "chains.release.steps[0]",
            id="unknown-step-key",
        ),
    ],
)
def test_c34_an_invalid_chains_block_fails_the_chains_line_with_its_dotted_path(
    tmp_path: Path,
    fake_external_clis: None,  # noqa: ARG001
    body: str,
    dotted_path: str,
) -> None:
    """The C3.1 validator's FAIL lands on `chains`, naming the violation's dotted path.

    `target config` stays OK because the loader carries the block verbatim (Z38) — the
    block's shape is this line's job, so the two never report the same violation.
    """
    _bare, control = _make_supported(tmp_path)
    _write_target_config(
        control, f"schema_version: 2\nchains:\n  release:\n    steps:\n{body}"
    )

    checks = collect_checks(explicit=control)
    chains = _named(checks, "chains")

    assert chains.status == FAIL, chains.detail
    # Rendered by `format_issues`: "error: <dotted path>: …", so the path is named.
    assert f"error: {dotted_path}" in chains.detail
    assert _named(checks, "target config").status == OK
    assert run_doctor(explicit=control) == 1


def test_c34_absent_and_empty_chains_are_ok_and_never_warn(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """`load_chains`' `({}, [])` is the normal "no chains declared" state, never a WARN."""
    _bare, control = _make_supported(tmp_path)

    # 1. No config at all (§3.4's valid defaults case).
    absent = _named(collect_checks(explicit=control), "chains")
    assert absent.status == OK, absent.detail
    assert absent.detail == "no chains declared"
    assert run_doctor(explicit=control) == 0

    # 2. A bare `chains:` (YAML null) and 3. an explicit empty mapping.
    for text in ("schema_version: 2\nchains:\n", "schema_version: 2\nchains: {}\n"):
        _write_target_config(control, text)
        chains = _named(collect_checks(explicit=control), "chains")

        assert chains.status == OK, (text, chains.detail)
        assert chains.detail == "no chains declared"
        assert CHAINS_LEVER not in chains.detail
        assert run_doctor(explicit=control) == 0


def test_c34_a_bad_pointer_fails_the_chains_line_with_the_discovery_refusal(
    tmp_path: Path,
) -> None:
    """A config that could not be discovered is a FAIL, never an OK about an unread file.

    The refusal is the same one `target config` renders (`_check_compat`'s bad-pointer
    branch), so all three target-side lines agree about which file they could not read.
    """
    _bare, control = _make_supported(tmp_path)
    missing = control / "docs" / "aidw"
    (control / "aidw.config.yaml").write_text(
        "aidw_dir: docs/aidw\n", encoding="utf-8"
    )
    # A decoy at the default location must not be read or judged.
    _write_target_config(control, CHAINS_PROTECTED_CONFIG)

    checks = collect_checks(explicit=control)
    chains = _named(checks, "chains")
    target = _named(checks, "target config")

    assert chains.status == FAIL
    assert chains.detail == target.detail
    assert str(control / "aidw.config.yaml") in chains.detail
    assert str(missing.resolve()) in chains.detail
    assert run_doctor(explicit=control) == 1


def test_c34_a_protected_gate_approval_warns_naming_chain_gate_and_lever(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """One WARN naming the chain, the gate and the repo-wide lever; exit stays 0.

    Re-baselined by 07-C5.3: the approval only **loads** because the file declares the
    lever, so the WARN is the operator-facing cost of that line — the loader's refusal is
    the unlicensed case below, and the two never report the same file.
    """
    _bare, control = _make_supported(tmp_path)
    _write_target_config(control, CHAINS_LICENSED_CONFIG)

    checks = collect_checks(explicit=control)
    chains = _named(checks, "chains")

    assert chains.status == WARN, chains.detail
    assert "`release`" in chains.detail
    assert "`approve-implementation-pr`" in chains.detail
    assert CHAINS_LEVER in chains.detail
    assert len(chains.detail.splitlines()) == 1
    # The WARN fires on the predicate, never on the flag: the approval loads clean.
    assert _named(checks, "target config").status == OK
    assert _named(checks, "compat status").status == OK
    assert run_doctor(explicit=control) == 0


def test_c53_an_unlicensed_protected_gate_approval_fails_the_chains_line(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """C5.3/§7.3: without the lever the loader refuses, so the line is a **FAIL**, not a WARN.

    Gate impact (`docs/specs/chain-contract.md` §7.3, docs/specs/08-decisions.md §17 Z34/Z48): the `chains` line
    consumes `load_chains`, so after C5.3 an unlicensed protected-gate `approve` is a
    refusal naming the dotted seat, the gate and the lever, and `run_doctor` exits non-zero.
    """
    _bare, control = _make_supported(tmp_path)
    _write_target_config(control, CHAINS_PROTECTED_CONFIG)

    checks = collect_checks(explicit=control)
    chains = _named(checks, "chains")

    assert chains.status == FAIL, chains.detail
    assert "error: chains.release.steps[0].gates" in chains.detail
    assert "`approve-implementation-pr`" in chains.detail
    assert CHAINS_LEVER in chains.detail
    # The block's shape is the loader's verdict alone: `target config` carries no verdict on
    # it (Z38 keeps the block verbatim), so the refusal is not double-reported.
    assert _named(checks, "target config").status == OK
    assert run_doctor(explicit=control) == 1


def test_c34_approve_followups_alone_never_warns(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """Decision I1: `approve-followups` is approvable by config unconditionally."""
    _bare, control = _make_supported(tmp_path)
    _write_target_config(
        control,
        "schema_version: 2\n"
        "chains:\n"
        "  release:\n"
        "    steps:\n"
        "      - id: approve\n"
        "        workflow: approve\n"
        "        gates: {approve-followups: approve}\n",
    )

    chains = _named(collect_checks(explicit=control), "chains")

    assert chains.status == OK, chains.detail
    assert CHAINS_LEVER not in chains.detail
    assert run_doctor(explicit=control) == 0


def test_c34_two_steps_approving_the_same_gate_warn_once(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """The union is taken per chain first: a second step adds no second WARN."""
    _bare, control = _make_supported(tmp_path)
    _write_target_config(
        control,
        "schema_version: 2\n"
        "chains:\n"
        "  release:\n"
        "    steps:\n"
        "      - id: first\n"
        "        workflow: implement\n"
        "        gates: {approve-implementation-pr: approve}\n"
        "      - id: second\n"
        "        workflow: fix\n"
        "        gates: {approve-implementation-pr: approve}\n"
        f"{CHAINS_LEVER}\n",
    )

    chains = _named(collect_checks(explicit=control), "chains")

    assert chains.status == WARN, chains.detail
    assert len(chains.detail.splitlines()) == 1
    assert chains.detail.count("approve-implementation-pr") == 1
    assert run_doctor(explicit=control) == 0


def test_c34_one_step_approving_two_gates_warns_once_per_gate(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """Two protected gates in one step are two WARNs, one per gate, in GATE_NAMES order."""
    _bare, control = _make_supported(tmp_path)
    _write_target_config(
        control,
        "schema_version: 2\n"
        "chains:\n"
        "  release:\n"
        "    steps:\n"
        "      - id: implement\n"
        "        workflow: implement\n"
        "        gates: {approve-fix-pr: approve, approve-implementation-pr: approve}\n"
        f"{CHAINS_LEVER}\n",
    )

    chains = _named(collect_checks(explicit=control), "chains")
    lines = chains.detail.splitlines()

    assert chains.status == WARN, chains.detail
    assert len(lines) == 2
    # `approve-implementation-pr` precedes `approve-fix-pr` in GATE_NAMES.
    assert "`approve-implementation-pr`" in lines[0]
    assert "`approve-fix-pr`" in lines[1]
    assert run_doctor(explicit=control) == 0


def test_c34_the_chains_line_does_not_re_check_the_loader_version_gate(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """Z47/req 7: the loader's v1 refusal stays on `target config`, never here.

    A v1 file's block is still carried and still shaped correctly, so this line validates
    it and reports the licensed WARN; re-reporting the version gate would double the
    loader's refusals. The lever's *value* is carried even under a refusing version
    (declared-only, Z48), which is why the approval is licensed here.
    """
    _bare, control = _make_supported(tmp_path)
    _write_target_config(
        control,
        CHAINS_LICENSED_CONFIG.replace("schema_version: 2", "schema_version: 1"),
    )

    checks = collect_checks(explicit=control)
    target = _named(checks, "target config")
    chains = _named(checks, "chains")

    assert target.status == FAIL
    # Two version refusals, one per declared v2-only key, both on `target config`.
    assert "`chains` requires" in target.detail
    assert "`allow_unattended_gates` requires" in target.detail
    # The shape is valid and the WARN still fires: the version gate is not re-checked and
    # the flag's value never suppresses the predicate.
    assert chains.status == WARN, chains.detail
    assert CHAINS_LEVER in chains.detail
    assert "schema_version" not in chains.detail
    assert run_doctor(explicit=control) == 1


def test_bare_target_does_not_run_the_target_config_check(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """A bare target has no working tree to read ``aidw/config.yaml`` from."""
    bare = _make_bare(tmp_path)

    checks = collect_checks(explicit=bare)

    assert _named(checks, "target repo").status == FAIL
    assert "target config" not in [check.name for check in checks]
    # E8.3: `compat status` is target-side too, so it is skipped with it.
    assert "compat status" not in [check.name for check in checks]


def test_target_config_check_is_read_only_and_leaves_the_config_untouched(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """§3.1: doctor reads the config and writes nothing into the target repo."""
    _bare, control = _make_supported(tmp_path)
    config_path = _write_target_config(control, "schema_version: 1\n")
    before_text = config_path.read_text(encoding="utf-8")
    before_listing = sorted((control / "aidw").iterdir())

    collect_checks(explicit=control)

    assert config_path.read_text(encoding="utf-8") == before_text
    assert sorted((control / "aidw").iterdir()) == before_listing
    assert not (control / "aidw" / "config.yaml.tmp").exists()


def test_configless_repo_never_gains_an_aidw_directory(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """The defaults case must not create the folder it looked for (§3.4)."""
    _bare, control = _make_supported(tmp_path)
    assert not (control / "aidw").exists()

    _named(collect_checks(explicit=control), "target config")

    assert not (control / "aidw").exists()
    assert not (control / "aidw" / "config.yaml").exists()


def test_nonexistent_read_path_fails_naming_the_field_and_the_path(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """E3.7/§3.4: a config naming a missing read-path is a FAIL naming both."""
    _bare, control = _make_supported(tmp_path)
    _write_target_config(
        control,
        "schema_version: 1\npaths:\n  task_prompts_dir: docs/no-prompt-dir\n",
    )
    missing = control / "docs" / "no-prompt-dir"

    check = _named(collect_checks(explicit=control), "target config")

    assert check.status == FAIL
    assert "`paths.task_prompts_dir`" in check.detail
    assert str(missing) in check.detail
    assert "source: config" in check.detail
    # §3.1: doctor is read-only, so it reports the absence instead of creating the dir.
    assert not missing.exists()
    assert run_doctor(explicit=control) == 1


def test_default_read_path_missing_fails_closed_in_a_configless_repo(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """D17/R7: the defaults are validated too, so a repo without them FAILs."""
    _bare, control = _make_supported(tmp_path)
    assert not (control / "aidw" / "config.yaml").exists()
    (control / "docs" / "tasks" / ".gitkeep").unlink()
    (control / "docs" / "tasks").rmdir()

    check = _named(collect_checks(explicit=control), "target config")

    assert check.status == FAIL
    assert "`paths.roadmap_dir`" in check.detail
    assert str(control / "docs" / "tasks") in check.detail
    assert "source: default" in check.detail
    assert run_doctor(explicit=control) == 1


def test_disabled_architecture_write_target_keeps_doctor_green(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """§3.4/roadmap E3.7: an absent write-target for a disabled stage passes."""
    _bare, control = _make_supported(tmp_path)
    assert not (control / "docs" / "architecture").exists()
    _write_target_config(
        control,
        "schema_version: 1\nworkflows:\n  implement:\n    stages:\n"
        "      - id: architecture\n        enabled: false\n",
    )

    check = _named(collect_checks(explicit=control), "target config")

    assert check.status == OK, check.detail
    assert "schema version 1 (config)" in check.detail
    # Read-only: the write-target is a stage's to create, never doctor's.
    assert not (control / "docs" / "architecture").exists()
    assert run_doctor(explicit=control) == 0


def test_target_config_verdict_is_invariant_to_the_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_external_clis: None  # noqa: ARG001
) -> None:
    """Metamorphic: the verdict follows the resolved target, never the cwd."""
    _bare, control = _make_supported(tmp_path)
    # A loader ERROR (E8.3 moved the compatibility verdict to `compat status`).
    _write_target_config(control, "schema_version: 1\nbogus: true\n")

    from_control = _named(collect_checks(explicit=control), "target config")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    from_elsewhere = _named(collect_checks(explicit=control), "target config")

    assert (from_elsewhere.name, from_elsewhere.status, from_elsewhere.detail) == (
        from_control.name,
        from_control.status,
        from_control.detail,
    )


# ---------------------------------------------------------------------------
# Read-only and metamorphic (requirement 7)
# ---------------------------------------------------------------------------


def test_repo_checks_leave_git_state_and_the_state_root_untouched(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    _bare, control = _make_supported(tmp_path, task_worktree=True)
    target = TargetRepo.resolve(start=control)
    workspace = WorkspacePaths.resolve(target)
    before_status = git.status_short(target.root)
    before_worktrees = [
        (wt.path, wt.branch, wt.detached) for wt in git.worktrees(target.root)
    ]
    assert not workspace.state_root.exists()

    collect_checks(explicit=control)

    after_worktrees = [
        (wt.path, wt.branch, wt.detached) for wt in git.worktrees(target.root)
    ]
    assert git.status_short(target.root) == before_status
    assert after_worktrees == before_worktrees
    # §3.1: the checks must not create the state root under the workspace/target.
    assert not workspace.state_root.exists()
    assert not (tmp_path / ".aidw").exists()

    # The single-checkout side of the same check leaves no state directory behind either.
    plain = _make_plain_clone(tmp_path)
    plain_workspace = WorkspacePaths.resolve(TargetRepo.resolve(explicit=plain))
    assert not plain_workspace.state_root.exists()

    collect_checks(explicit=plain)

    assert not plain_workspace.state_root.exists()


def test_verdict_is_invariant_to_the_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_external_clis: None  # noqa: ARG001
) -> None:
    """Metamorphic: the report depends on the resolved target, not on the cwd."""
    _bare, control = _make_supported(tmp_path, task_worktree=True)

    from_control = [(c.name, c.status, c.detail) for c in collect_checks(explicit=control)]

    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    from_elsewhere = [
        (c.name, c.status, c.detail) for c in collect_checks(explicit=control)
    ]
    assert from_elsewhere == from_control


# ---------------------------------------------------------------------------
# E8.3 property sweep: the compat verdict lives on exactly one check
# ---------------------------------------------------------------------------

#: Pinned seed and run count (AGENTS.md "Tests": pytest only, no ``hypothesis``, so the
#: generator below is the reproducible sample and there is no shrinking). The claim it
#: sweeps is the split E8.3 makes: `compat status` FAILs exactly when
#: ``check_compatibility`` returns issues, and `target config` never repeats that verdict.
COMPAT_PROPERTY_SEED = 8301
COMPAT_PROPERTY_RUNS = 120

_SCHEMA_VERSION_SAMPLES: tuple[int | None, ...] = (None, 1, 2, 3)
_REQUIRES_TOOLKIT_SAMPLES: tuple[str | None, ...] = (
    None,
    ">=0.1.0",
    ">=99.0.0",
    f">={__version__}",
    "banana",
)
#: ``bogus`` is a real loader ERROR (unknown key), so a sample can be malformed *and*
#: incompatible: the case where copying instead of moving the verdict would double-report.
_UNKNOWN_KEY_SAMPLES: tuple[str | None, ...] = (None, "bogus")


def _sample_config_text(rng: random.Random) -> str | None:
    """One seeded config text, or ``None`` for the config-less §3.4 defaults case."""
    schema_version = rng.choice(_SCHEMA_VERSION_SAMPLES)
    requires_toolkit = rng.choice(_REQUIRES_TOOLKIT_SAMPLES)
    unknown_key = rng.choice(_UNKNOWN_KEY_SAMPLES)
    lines: list[str] = []
    if schema_version is not None:
        lines.append(f"schema_version: {schema_version}")
    if requires_toolkit is not None:
        lines.append(f'requires_toolkit: "{requires_toolkit}"')
    if unknown_key is not None:
        lines.append(f"{unknown_key}: true")
    return "\n".join(lines) + "\n" if lines else None


def _aidw_listing(repo: Path) -> list[Path]:
    """The configured ``aidw/`` entries, or ``[]`` when the repo has no such folder."""
    aidw_dir = repo / "aidw"
    return sorted(aidw_dir.iterdir()) if aidw_dir.exists() else []


def test_compat_verdict_lives_on_exactly_one_check(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """Seeded property run (seed/numRuns pinned above) over generated target configs.

    For each sample: `compat status` FAILs iff ``check_compatibility`` returns issues and
    renders them through ``format_issues`` verbatim; `target config` never carries those
    compatibility messages (the verdict was moved, not copied). Each call is read-only.
    """
    _bare, control = _make_supported(tmp_path)
    config_path = control / "aidw" / "config.yaml"
    rng = random.Random(COMPAT_PROPERTY_SEED)

    for _ in range(COMPAT_PROPERTY_RUNS):
        text = _sample_config_text(rng)
        if text is None:
            if config_path.exists():
                config_path.unlink()
        else:
            _write_target_config(control, text)
        before_listing = _aidw_listing(control)
        before_text = config_path.read_text(encoding="utf-8") if text is not None else None

        declared = load_target_config(config_path)
        expected = check_compatibility(declared, toolkit_version=__version__)
        compat = _check_compat(control)
        target = _check_target_config(control)

        assert (compat.status == FAIL) is bool(expected), (text, compat.detail)
        if expected:
            rendered = format_issues(expected)
            assert rendered in compat.detail
            assert rendered not in target.detail
        else:
            assert compat.status == OK
            assert __version__ in compat.detail
        # A malformed config is still the loader's FAIL on `target config`; an
        # otherwise-valid one is OK there regardless of the compatibility verdict (the
        # fixture repo carries every §3.4 read-path, so `validate_paths` cannot fail).
        loader_errors = [issue for issue in declared.issues if issue.level == ERROR]
        assert target.status == (FAIL if loader_errors else OK), target.detail
        if loader_errors:
            assert format_issues(loader_errors) in target.detail
        # Read-only (§3.1): the config and its directory are untouched.
        assert _aidw_listing(control) == before_listing
        if before_text is not None:
            assert config_path.read_text(encoding="utf-8") == before_text


# ---------------------------------------------------------------------------
# Documentation contract (review follow-up #125)
# ---------------------------------------------------------------------------


def test_target_config_docstring_keeps_the_version_source_on_compat() -> None:
    """`_check_target_config`'s docstring must not claim a version-passing contract.

    E8.3 moved the D10 verdict to `_check_compat`, so `_check_target_config` no longer
    references `__version__` and cannot claim the version is passed in from it. A
    docstring clause naming `aidw.__version__` here would tell a maintainer the compat
    verdict still lives in this function and invite re-adding the `check_compatibility`
    union — recreating the double report
    `test_collect_checks_evaluates_compatibility_once` pins as removed.
    """
    target_doc = _check_target_config.__doc__ or ""
    assert target_doc, "_check_target_config must keep its docstring"

    # The version-source contract is `_check_compat`'s alone: this function never
    # touches `__version__`, so its docstring must not name it.
    assert "__version__" not in target_doc

    # The `ensure_write_targets` refusal sentence stays: deleting the whole final
    # paragraph would drop the §3.1 read-only guarantee alongside the stale clause.
    assert "``ensure_write_targets`` is deliberately **not** called here" in target_doc

    # The contract itself lives on `_check_compat`, which does pass the version in.
    compat_doc = _check_compat.__doc__ or ""
    assert compat_doc, "_check_compat must keep its docstring"
    assert ":data:`aidw.__version__`" in compat_doc


# ---------------------------------------------------------------------------
# G1.3 — the advisory ``specs dir`` WARN (docs/specs/04-workflows.md §8.1, docs/specs/06-configuration.md §12.1, docs/specs/08-decisions.md §17 Z22)
# ---------------------------------------------------------------------------

_SPECS_CONFIG = "schema_version: 1\npaths:\n  specs_dir: docs/specs\n"


def _specs_control(tmp_path: Path) -> Path:
    """A supported layout (no root ``design.md``) ready for a ``paths.specs_dir`` case."""
    _bare, control = _make_supported(tmp_path)
    return control


def test_g13_declared_but_missing_specs_dir_is_a_warn_naming_the_field(
    tmp_path: Path,
) -> None:
    control = _specs_control(tmp_path)
    _write_target_config(control, _SPECS_CONFIG)

    check = _check_specs_dir(control)

    assert check.status == WARN
    assert "paths.specs_dir" in check.detail
    assert "does not exist" in check.detail
    # Not a read-path: the read-path check must not also fail the same directory.
    assert _check_target_config(control).status == OK


def test_g13_a_declared_specs_dir_that_is_a_file_is_a_warn(tmp_path: Path) -> None:
    control = _specs_control(tmp_path)
    (control / "docs" / "specs").write_text("not a directory\n", encoding="utf-8")
    _write_target_config(control, _SPECS_CONFIG)

    check = _check_specs_dir(control)

    assert check.status == WARN
    assert "is not a directory" in check.detail


def test_m11_the_specs_dir_check_reads_the_shared_predicate_not_a_workflow() -> None:
    """M1.1 (docs/specs/02-architecture.md §4, docs/specs/08-decisions.md §17 Z23): a CLI inspection no longer reaches into a workflow.

    The identity assertion is the proof: ``doctor``'s name and the imported one are one
    object, sourced from the non-workflow ``aidw.specs``. The docstring pin keeps the stale
    pointer at ``aidw.workflows.prompt`` from coming back and misdescribing the owner.
    """
    assert doctor.spec_document_number is spec_document_number
    doc = _check_specs_dir.__doc__ or ""
    assert "aidw.specs.spec_document_number" in doc
    assert "aidw.workflows.prompt" not in doc


def test_g13_a_specs_dir_with_no_numbered_document_is_a_warn(tmp_path: Path) -> None:
    """The shared predicate, not a doctor-local ``Design *.md`` glob.

    ``Design draft.md`` matches a laxer glob but carries no ``Design <number> - `` prefix,
    so a doctor-local rule would report OK while the resolver reports zero candidates.
    """
    control = _specs_control(tmp_path)
    specs = control / "docs" / "specs"
    specs.mkdir(parents=True)
    (specs / "notes.md").write_text("Notes.\n", encoding="utf-8")
    (specs / "Design draft.md").write_text("Draft.\n", encoding="utf-8")
    _write_target_config(control, _SPECS_CONFIG)

    # The doctor's predicate *is* the resolver's, imported rather than copied.
    assert doctor.spec_document_number is spec_document_number
    assert spec_document_number("Design draft.md") is None
    assert spec_document_number("Design 4 - Story.md") == "4"

    check = _check_specs_dir(control)

    assert check.status == WARN
    assert "no numbered spec document" in check.detail


def test_g13_none_declared_and_no_root_design_md_is_a_warn(tmp_path: Path) -> None:
    control = _specs_control(tmp_path)
    assert not (control / "design.md").exists()

    check = _check_specs_dir(control)

    assert check.status == WARN
    assert "paths.specs_dir" in check.detail
    assert "design.md" in check.detail


def test_g13_a_healthy_specs_dir_or_root_design_md_is_silent(tmp_path: Path) -> None:
    control = _specs_control(tmp_path)
    specs = control / "docs" / "specs"
    specs.mkdir(parents=True)
    (specs / "Design 4 - Story.md").write_text("# Story\n\nProse.\n", encoding="utf-8")
    _write_target_config(control, _SPECS_CONFIG)

    declared = _check_specs_dir(control)
    assert declared.status == OK
    assert "1 numbered spec document" in declared.detail

    # Unset is valid when the root ``design.md`` channel resolves.
    _write_target_config(control, "schema_version: 1\n")
    (control / "design.md").write_text("# Design\n\n## 9. X\n\nProse.\n", encoding="utf-8")

    unset = _check_specs_dir(control)
    assert unset.status == OK
    assert "design.md" in unset.detail


def test_g13_specs_dir_warn_never_fails_the_doctor(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """Advisory only: every trigger state exits 0 because none of them is a FAIL."""
    for name, prepare in (
        ("missing", lambda control: _write_target_config(control, _SPECS_CONFIG)),
        ("none-and-no-design", lambda control: None),
    ):
        case = tmp_path / name
        case.mkdir()
        control = _specs_control(case)
        prepare(control)

        checks = collect_checks(explicit=control)

        assert _named(checks, "specs dir").status == WARN, name
        assert not [item for item in checks if item.status == FAIL], [
            (item.name, item.detail) for item in checks if item.status == FAIL
        ]
        assert run_doctor(explicit=control) == 0, name


# ---------------------------------------------------------------------------
# 04-X3.1 — the advisory ``path-scoped trigger`` WARN (docs/specs/04-workflows.md §8.2, docs/specs/08-decisions.md §17 Z26)
#
# A `when=paths-changed` stage whose every declared prefix lies inside the directory it
# writes is self-defeating: the trigger can only fire after the stage has already written
# there. `I4`'s registry default is exactly that shape and is documented rather than
# widened; a repo that *declares* the same set needs to be told. Advisory only: the run
# still works, so a WARN never moves the exit code.
# ---------------------------------------------------------------------------

PATH_SCOPE_CHECK = "path-scoped trigger"


def _path_scope_check(tmp_path: Path, config_text: str) -> doctor.Check:
    """The check over a supported layout whose config is ``config_text`` (empty = none)."""
    _bare, control = _make_supported(tmp_path)
    if config_text:
        _write_target_config(control, config_text)
    return _check_path_scope_write_target(control)


def _i4_stages(when_paths: str | None = None) -> str:
    """A target config declaring ``I4`` with the given literal ``when_paths`` fragment."""
    body = "schema_version: 1\nworkflows:\n  implement:\n    stages:\n      - id: I4"
    if when_paths is not None:
        body += f"\n        when_paths: {when_paths}"
    return body + "\n"


@pytest.mark.parametrize(
    ("config_text", "warns"),
    [
        pytest.param(_i4_stages("[docs/architecture]"), True, id="declared-default"),
        pytest.param(
            "schema_version: 1\npaths:\n  architecture_dir: out/architecture\n"
            "workflows:\n  implement:\n    stages:\n      - id: I4\n"
            "        when_paths: [out/architecture]\n",
            True,
            id="custom-dir-declared-itself",
        ),
        pytest.param(
            "schema_version: 1\npaths:\n  architecture_dir: out/architecture\n"
            "workflows:\n  implement:\n    stages:\n      - id: I4\n"
            "        when_paths: [docs/architecture]\n",
            False,
            id="custom-dir-literal-default-is-not-its-target",
        ),
        pytest.param(_i4_stages("[docs/diagrams]"), False, id="declared-diagram-input"),
        pytest.param(
            _i4_stages("[docs/architecture, docs/diagrams]"),
            False,
            id="one-prefix-outside",
        ),
        pytest.param(_i4_stages(), False, id="absent-keeps-the-default"),
        pytest.param(_i4_stages("[]"), False, id="empty-set-is-not-double-warned"),
        pytest.param(
            "schema_version: 1\nworkflows:\n  implement:\n    stages:\n"
            "      - id: I4\n        enabled: false\n"
            "        when_paths: [docs/architecture]\n",
            False,
            id="disabled-stage",
        ),
        pytest.param(
            "schema_version: 1\nworkflows:\n  implement:\n    stages:\n"
            "      - id: I3\n        when_paths: [docs/architecture]\n",
            False,
            id="path-scoped-stage-with-no-write-target",
        ),
        pytest.param("", False, id="no-config-toolkit-default"),
        pytest.param(
            "schema_version: 1\nworkflows:\n  implement: {}\n",
            False,
            id="undeclared-stage-list",
        ),
    ],
)
def test_the_path_scope_write_target_check_warns_only_for_a_declared_self_defeating_set(
    tmp_path: Path,
    config_text: str,
    warns: bool,
) -> None:
    """Requirement 7: the declared set is what decides, and every silent case stays silent.

    The toolkit default (an absent key) is silent because it equals the registry default the
    ``I4`` trigger's comment documents, and an explicit ``[]`` is already
    ``_check_architecture_trigger``'s WARN — never a second one for the same config.
    "Inside" is keyed on the **resolved** ``paths.architecture_dir``, so a repo whose
    architecture directory lives elsewhere is not flagged for the literal default, and it is
    flagged for its own directory.
    """
    check = _path_scope_check(tmp_path, config_text)

    assert (check.status == WARN) is warns, check.detail
    if not warns:
        assert check.status == OK


def test_the_path_scope_write_target_warn_names_the_stage_target_and_escape_hatch(
    tmp_path: Path,
) -> None:
    """The WARN is actionable: which stage, which set, where it writes, and the override."""
    check = _path_scope_check(tmp_path, _i4_stages("[docs/architecture]"))

    assert check.name == PATH_SCOPE_CHECK
    assert check.status == WARN
    for phrase in (
        "I4 update-architecture",
        "when_paths",
        "docs/architecture",
        "write target",
        "--from update-architecture",
    ):
        assert phrase in check.detail, phrase


def test_the_path_scope_write_target_warn_never_fails_the_doctor(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """Advisory like every other config WARN: it changes no exit code (§3.1/§14)."""
    _bare, control = _make_supported(tmp_path)
    _write_target_config(control, _i4_stages("[docs/architecture]"))

    checks = collect_checks(explicit=control)
    assert _named(checks, PATH_SCOPE_CHECK).status == WARN
    assert not [item for item in checks if item.status == FAIL], [
        (item.name, item.detail) for item in checks if item.status == FAIL
    ]
    assert run_doctor(explicit=control) == 0


def test_the_path_scope_check_degrades_on_a_broken_config(tmp_path: Path) -> None:
    """Fail-open advisories: a config the loader already FAILs on must not crash the check.

    ``_check_target_config`` owns the loader refusal; this check is a WARN-only diagnosis
    layered on top, so an unusable config simply yields nothing to report.
    """
    check = _path_scope_check(tmp_path, "schema_version: 1\nworkflows: [not, a, map]\n")

    assert check.status == OK


# ---------------------------------------------------------------------------
# 07-C2.1: config discovery through the `aidw_dir` pointer, and the provenance line
# (docs/specs/06-configuration.md §12.1, docs/specs/08-decisions.md §17 Z35, docs/specs/chain-contract.md §2.1)
# ---------------------------------------------------------------------------


def _pointer_target(
    tmp_path: Path, *, config_text: str = "schema_version: 1\n"
) -> tuple[Path, Path]:
    """The supported layout, with the target's convention relocated by a pointer.

    ``control/aidw.config.yaml`` declares ``aidw_dir: docs/aidw``; the config, the
    conventions file and the pointer-default ``agent-configs/`` directory live there. The
    §3.4 read-paths are the committed ones ``_make_supported`` already provides, so
    ``target config`` validates cleanly.
    """
    bare, control = _make_supported(tmp_path)
    (control / "aidw.config.yaml").write_text(
        "aidw_dir: docs/aidw\n", encoding="utf-8"
    )
    relocated = control / "docs" / "aidw"
    relocated.mkdir(parents=True, exist_ok=True)
    (relocated / "config.yaml").write_text(config_text, encoding="utf-8")
    # The pointer makes `paths.agent_configs_dir` a *set* read-path (Z35/N1's split), so
    # the directory must exist for `target config` to be OK.
    (relocated / "agent-configs").mkdir()
    return bare, control


def test_c21_target_config_renders_the_pointer_provenance(tmp_path: Path) -> None:
    """`pointer` names `<dir>/config.yaml`, and the schema version is the relocated one."""
    _bare, control = _pointer_target(tmp_path, config_text="schema_version: 1\n")
    # A decoy at the default location must not be read (it declares a newer schema).
    _write_target_config(control, "schema_version: 3\n")

    check = _check_target_config(control)

    assert check.status == OK, check.detail
    assert str((control / "docs" / "aidw" / "config.yaml").resolve()) in check.detail
    assert "(pointer)" in check.detail
    assert "schema version 1 (config)" in check.detail
    assert str(control / "aidw" / "config.yaml") not in check.detail


def test_c21_default_provenance_names_the_default_location(tmp_path: Path) -> None:
    """No pointer: `default` names `<target>/aidw/config.yaml`, on both target-side lines."""
    _bare, control = _make_supported(tmp_path)
    config_path = _write_target_config(control, "schema_version: 1\n")

    target = _named(collect_checks(explicit=control), "target config")
    compat = _named(collect_checks(explicit=control), "compat status")
    expected = f"{config_path.resolve()} (default)"

    assert target.status == OK, target.detail
    assert target.detail.startswith(expected)
    assert compat.status == OK, compat.detail
    assert compat.detail.startswith(expected)
    assert "(pointer)" not in target.detail + compat.detail


def test_c21_absent_provenance_is_the_token_alone_on_both_lines(
    tmp_path: Path,
) -> None:
    """`absent` is rendered as the bare token — no path — by the one shared source."""
    _bare, control = _make_supported(tmp_path)

    checks = collect_checks(explicit=control)
    target = _named(checks, "target config")
    compat = _named(checks, "compat status")

    assert target.status == OK
    assert target.detail == NO_TARGET_CONFIG == "absent"
    assert compat.status == OK
    assert compat.detail == f"absent — toolkit {__version__} is compatible"
    assert str(control) not in target.detail + compat.detail


def test_c21_a_missing_pointer_directory_fails_both_target_side_lines(
    tmp_path: Path,
) -> None:
    """A bad pointer is a FAIL naming the pointer file + missing path, never `absent`."""
    _bare, control = _make_supported(tmp_path)
    missing = control / "docs" / "aidw"
    (control / "aidw.config.yaml").write_text(
        "aidw_dir: docs/aidw\n", encoding="utf-8"
    )
    # A decoy at the default location must not rescue the refusal, and must not be judged.
    _write_target_config(control, "schema_version: 1\n")

    checks = collect_checks(explicit=control)
    target = _named(checks, "target config")
    compat = _named(checks, "compat status")

    assert target.status == FAIL
    assert compat.status == FAIL
    for check in (target, compat):
        assert str(control / "aidw.config.yaml") in check.detail
        assert str(missing.resolve()) in check.detail
        assert check.detail.strip() != "absent"
    # The two lines agree about the file they could not read (E8.3's invariant).
    assert target.detail == compat.detail
    assert run_doctor(explicit=control) == 1


def test_c21_a_pointer_whose_config_is_missing_fails_naming_both_paths(
    tmp_path: Path,
) -> None:
    """The other half of requirement 3: `<dir>` exists, its `config.yaml` does not."""
    _bare, control = _make_supported(tmp_path)
    (control / "aidw.config.yaml").write_text(
        "aidw_dir: docs/aidw\n", encoding="utf-8"
    )
    (control / "docs" / "aidw").mkdir(parents=True)

    target = _named(collect_checks(explicit=control), "target config")

    assert target.status == FAIL
    assert str(control / "aidw.config.yaml") in target.detail
    assert str(control / "docs" / "aidw" / "config.yaml") in target.detail
    assert run_doctor(explicit=control) == 1


def test_c21_gates_heading_reads_the_relocated_config_and_conventions(
    tmp_path: Path,
) -> None:
    """Both halves follow the pointer: `<dir>/config.yaml` and `<dir>/conventions.md`."""
    _bare, control = _pointer_target(
        tmp_path, config_text='schema_version: 1\ngates_heading: "## Gate Commands"\n'
    )
    (control / "docs" / "aidw" / "conventions.md").write_text(
        "# Conventions\n\n## Gate Commands\n\ncommands here\n", encoding="utf-8"
    )

    check = _check_gates_heading(control)

    assert check.status == OK, check.detail
    assert "unrecognised" not in check.detail
    # The relocated conventions file really is the one inspected: drop the declared
    # heading and the same text becomes an unrecognised heading.
    (control / "docs" / "aidw" / "config.yaml").write_text(
        "schema_version: 1\n", encoding="utf-8"
    )

    warn = _check_gates_heading(control)

    assert warn.status == WARN
    assert "docs/aidw/conventions.md" in warn.detail
    assert "## Gate Commands" in warn.detail


def test_c21_architecture_trigger_reads_the_relocated_config(tmp_path: Path) -> None:
    """A declared `I4` stage in `<dir>/config.yaml` drives the architecture verdict."""
    _bare, control = _pointer_target(
        tmp_path,
        config_text=(
            "schema_version: 1\n"
            "workflows:\n"
            "  implement:\n"
            "    stages:\n"
            "      - id: I4\n"
            "        when_paths: []\n"
        ),
    )

    check = _check_architecture_trigger(control)

    assert check.status == WARN
    assert "when_paths: []" in check.detail


def test_c21_path_scoped_trigger_reads_the_relocated_config(tmp_path: Path) -> None:
    """A declared self-defeating `when_paths` in `<dir>/config.yaml` drives the WARN."""
    _bare, control = _pointer_target(
        tmp_path,
        config_text=(
            "schema_version: 1\n"
            "workflows:\n"
            "  implement:\n"
            "    stages:\n"
            "      - id: I4\n"
            "        when_paths: [docs/architecture]\n"
        ),
    )

    check = _check_path_scope_write_target(control)

    assert check.status == WARN
    assert "write target" in check.detail


def test_c21_specs_dir_reads_the_relocated_config(tmp_path: Path) -> None:
    """A declared `paths.specs_dir` in `<dir>/config.yaml` drives the specs verdict."""
    _bare, control = _pointer_target(
        tmp_path, config_text="schema_version: 1\npaths:\n  specs_dir: docs/specs\n"
    )
    specs = control / "docs" / "specs"
    specs.mkdir(parents=True)
    (specs / "Design 04 - Chains.md").write_text(
        "# Design 04\n\ncontent\n", encoding="utf-8"
    )

    check = _check_specs_dir(control)

    assert check.status == OK, check.detail
    assert str(specs.resolve()) in check.detail

    # A declared but missing directory in the relocated config is the WARN, named at the
    # relocated path — proof the default location's config was not the one read.
    (control / "docs" / "aidw" / "config.yaml").write_text(
        "schema_version: 1\npaths:\n  specs_dir: docs/gone\n", encoding="utf-8"
    )

    warn = _check_specs_dir(control)

    assert warn.status == WARN
    assert str(control / "docs" / "gone") in warn.detail


def test_c21_a_pointer_repo_passes_doctor(
    tmp_path: Path, fake_external_clis: None  # noqa: ARG001
) -> None:
    """End to end: the relocated layout is a healthy target, not a tolerated one."""
    _bare, control = _pointer_target(tmp_path)

    checks = collect_checks(explicit=control)

    assert not [item for item in checks if item.status == FAIL], [
        (item.name, item.detail) for item in checks if item.status == FAIL
    ]
    assert run_doctor(explicit=control) == 0


def test_c21_a_missing_pointer_default_agent_configs_dir_fails_the_read_path_check(
    tmp_path: Path,
) -> None:
    """Doctor agrees with `aidw prompt`'s preflight: the pointer default must exist.

    With a pointer, `paths.agent_configs_dir` resolves `source == "default"` to
    `<aidw_dir>/agent-configs/` (docs/specs/08-decisions.md §17 Z35 / N1's split), so its absence is the
    ordinary read-path failure — not the no-pointer "unset, never checked" case.
    """
    _bare, control = _pointer_target(tmp_path)
    missing = control / "docs" / "aidw" / "agent-configs"
    missing.rmdir()

    check = _check_target_config(control)

    assert check.status == FAIL
    assert "`paths.agent_configs_dir`" in check.detail
    assert str(missing) in check.detail
    assert "source: default" in check.detail
    assert run_doctor(explicit=control) == 1


# ---------------------------------------------------------------------------
# 07-C7.2: the checkout's own config is a healthy `pointer` config (dogfood)
# ---------------------------------------------------------------------------


def test_c72_this_repos_target_config_is_the_relocated_pointer_config() -> None:
    """The repo's own `target config` line is OK, naming `docs/aidw/config.yaml (pointer)`.

    Two things only the checkout can prove: the tracked `docs/aidw/config.yaml` is the file
    both target-side lines read (the root `aidw.config.yaml` pointer, docs/specs/06-configuration.md §12.1, docs/specs/08-decisions.md §17
    Z73), and the tracked `docs/aidw/agent-configs/` placeholder satisfies the
    pointer-default **set** read-path — without it this check is an ordinary read-path
    FAIL, which would redden CI's `aidw doctor` gate.
    """
    repo_root = Path(__file__).resolve().parents[1]

    check = _check_target_config(repo_root)

    assert check.status == OK, check.detail
    assert str((repo_root / "docs" / "aidw" / "config.yaml").resolve()) in check.detail
    assert "docs/aidw/config.yaml (pointer)" in check.detail
    assert "schema version 2 (config)" in check.detail
    # No read-path failure: the placeholder is present, so the field is never named.
    assert "`paths.agent_configs_dir`" not in check.detail
    assert str(repo_root / "aidw" / "config.yaml") not in check.detail
