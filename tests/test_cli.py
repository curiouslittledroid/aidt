"""Phase 0 tests for the AIDW CLI surface, plus E1.4 run-location tests.

The `runs` sections are the run-observability surfaces: 10-OB3.1's `summary`/`stats` text
views, `--json` shape, per-action option validity and §4.1/§9 lazy sync
(docs/specs/run-observability.md §6.2, §7, §7.1, §9, §11 AC-1/AC-2/AC-5, §17 Z107), then
10-OB3.2's `failures`/`sync` plus the `list`/`show` `--json` surfaces (§6.2, §7.1, §9, AC-3,
AC-9, AC-10, §17 Z109), and 10-OB4.1's `dashboard` command: the flat action surface, the
empty expected action set, and the guarded `tui` extra (§6.3, §9, AC-11, §17 Z112(d)/(g)).
"""

from __future__ import annotations

import ast
import dataclasses
import fcntl
import json
import os
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from typer.testing import CliRunner

from aidw import __version__, github, inventory, lock, outcome as outcome_mod, report
from aidw import observability as obs
from aidw.config import ERROR, Issue
from aidw import state as state_mod
from aidw.chain_registry import ChainDefinition, ChainFieldError, ChainInput
from aidw.cli import (
    EXIT_REFUSED,
    EXIT_STAGE_FAILURE,
    EXIT_USAGE,
    _resolve_chain_inputs,
    app,
    misplaced_global_option,
    task_prompt_argument,
)
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths, toolkit_root
from aidw.target_config import RepoConfig, TargetConfig, resolve_config
from aidw.workflows import (
    approve as approve_workflow,
    chain as chain_workflow,
    fix as fix_workflow,
    implement as implement_workflow,
    prompt as prompt_workflow,
    review as review_workflow,
)

runner = CliRunner()

#: ANSI styling escapes. Typer paints its rich error panel — and forces the console into
#: terminal mode — as soon as it sees `GITHUB_ACTIONS`, `FORCE_COLOR` or `PY_COLORS`
#: (`typer/rich_utils.py`), so the same usage error is bare on a laptop and painted in CI.
#: Painted, it splits an option spelling across escapes (`\x1b[1m-\x1b[0m\x1b[1m-pr`), so a
#: test reading CLI text strips styling first and then means the same thing in both.
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def _plain(text: str) -> str:
    """``text`` without ANSI styling, so an assertion reads the message, not its paint."""
    return _ANSI_ESCAPE.sub("", text)

ROADMAP_FIXTURE = """# Phase 3: Test Phase

## Epic E4: Defensive Combat

- [ ] **E4.1. Implement Total Defense** per Design 09..
  - Done when: applyTotalDefense returns the fixed effect.
"""


def _init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)


def _init_repo_with_task(path: Path) -> Path:
    """A tmp git repo carrying the roadmap task ``03 E4 E4.1`` and the read-paths.

    The four §3.4 read-paths ``aidw prompt``'s preflight validates (E3.7) must exist, or
    the dry-run scenario this fixture backs refuses at that preflight instead of planning
    stages: ``docs/tasks/`` (the roadmap), ``docs/task-prompts/``,
    ``docs/implementation-results/`` and its ``TEMPLATE.md``.
    """
    _init_repo(path)
    tasks = path / "docs" / "tasks"
    tasks.mkdir(parents=True)
    (tasks / "03 - Test Phase.md").write_text(ROADMAP_FIXTURE, encoding="utf-8")
    (path / "docs" / "task-prompts").mkdir(parents=True)
    results = path / "docs" / "implementation-results"
    results.mkdir(parents=True)
    (results / "TEMPLATE.md").write_text("# Build results template\n", encoding="utf-8")
    return path


def _runs_root(repo: Path) -> Path:
    """The per-repo state-root runs directory E1.4 writes to (never the toolkit)."""
    return WorkspacePaths.resolve(TargetRepo.resolve(repo)).state_root / "runs"


def _spy_run_stage(monkeypatch, module) -> list[tuple[Path, Path, Path]]:
    """Wrap a workflow module's ``run_stage``: ``(repo_root, toolkit_root, runs_root)``."""
    real = module.run_stage
    calls: list[tuple[Path, Path, Path]] = []

    def spy(spec, **kwargs):
        calls.append(
            (kwargs["repo_root"], kwargs["toolkit_root"], kwargs["runs_root"])
        )
        return real(spec, **kwargs)

    monkeypatch.setattr(module, "run_stage", spy)
    return calls


def _assert_two_roots(calls: list[tuple[Path, Path, Path]], target: Path) -> None:
    """Every planned stage reads the target tree, the toolkit assets and the target state."""
    assert calls, "no stages were planned"
    assert toolkit_root().resolve() != target.resolve()
    for repo_root, toolkit, runs_root in calls:
        assert repo_root == target.resolve()
        assert toolkit == toolkit_root()
        # W1.2: a dry run writes no run state, so the planned `runs_root` — not a written
        # directory — is what proves the state root is the *target's*.
        assert runs_root == _runs_root(target)


def _assert_no_run_state(target: Path) -> None:
    """W1.2: a dry run creates no run — under the target or under the toolkit."""
    runs = _runs_root(target)
    assert not runs.exists() or list(runs.iterdir()) == []
    assert not (toolkit_root() / "runs").exists()


def test_version_command() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == f"aidt {__version__}"


def test_version_flag_prints_the_toolkit_version() -> None:
    """E8.3: the eager top-level flag uses the `version` subcommand's text."""
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == f"aidt {__version__}"
    # Not click/typer's default `<prog>, version <v>` rendering.
    assert "version " not in result.stdout.replace(f"aidt {__version__}", "")


def test_version_flag_agrees_with_the_version_command() -> None:
    """One format and one source (`aidw.__version__`), asserted in one place."""
    flag = runner.invoke(app, ["--version"])
    command = runner.invoke(app, ["version"])

    assert (flag.exit_code, flag.stdout) == (command.exit_code, command.stdout)


def test_version_flag_needs_no_target_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The roadmap's "without a target repo" predicate: `/tmp`, no git repo at all.

    A `--version` routed through `_roots()` fails here with `RepoNotFoundError`
    (exit 4), which is the regression this pins.
    """
    monkeypatch.chdir(tmp_path)
    assert not (tmp_path / ".git").exists()

    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == f"aidt {__version__}"
    assert "not a git repository" not in result.output
    assert "Traceback" not in result.output


def test_version_flag_resolves_no_target_repo(monkeypatch: pytest.MonkeyPatch) -> None:
    """E8.3: `--version` is eager and must not call the single target-resolution site.

    Patching `TargetRepo.resolve` (the only place a target is resolved from cwd) proves
    the flag exits before any target work rather than merely succeeding in a repo.
    """

    def _explode(*_args: object, **_kwargs: object) -> TargetRepo:
        raise AssertionError("--version must not resolve a target repo")

    monkeypatch.setattr(TargetRepo, "resolve", staticmethod(_explode))

    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == f"aidt {__version__}"


def test_help_lists_workflow_groups() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in (
        "prompt",
        "implement",
        "review",
        "fix",
        "approve-followups",
        "tasks",
        "agents",
    ):
        assert command in result.stdout


def test_run_chain_rejects_unknown_name(tmp_path: Path) -> None:
    """Re-baselined by 07-C3.3: the refusal is config-driven, not the legacy three only."""
    target = _init_chain_repo(tmp_path)

    result = runner.invoke(app, ["--repo", str(target), "run", "unknown-chain"])

    assert result.exit_code == 2
    assert "Traceback" not in result.output
    assert "unknown chain `unknown-chain`" in result.stderr
    # The configured chains are named, and nothing else: since 07-C7.1b a name is either
    # declared in `chains:` or unknown, so no other name can be suggested as a way to run.
    assert "`zulu`" in result.stderr
    assert "configured chains are `zulu`, `alpha`" in result.stderr
    _assert_no_chain_record(target)


#: Typer's highlighter splits a long option into several styled spans, so on a colour run
#: (GitHub Actions sets `GITHUB_ACTIONS`, which forces Typer's terminal on) the raw help
#: text contains `-` / `-allow` / `-incomplete-prereqs` separated by ANSI escapes rather
#: than the contiguous option name. Below ~80 columns Rich also truncates the option
#: column with `…`. Both are properties of the renderer, not of the CLI, so help-text
#: assertions compare plain text at a pinned width (PR #152: this test only ever failed
#: in CI, where the identical output is coloured).
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _plain_help(args: list[str], *, width: int = 120) -> str:
    """`--help` for `args` as plain text at a fixed console width."""
    result = runner.invoke(app, [*args, "--help"], env={"COLUMNS": str(width)})

    assert result.exit_code == 0, result.output
    return _ANSI.sub("", result.stdout)


# --------------------------------------------------------------------------- #
# 07-C3.3: `aidw run --list` and typed `--set` inputs (contract §4.1, §11)
# --------------------------------------------------------------------------- #
#
# This repo declares no `chains:` (and no `aidw.config.yaml`) until C7.2, so every case
# below builds its own target. `zulu` is declared **first** and `alpha` second, so a
# sorted listing fails the declaration-order assertion; `zulu` declares all four input
# types (two required, two defaulted) and `alpha` none.

CHAINS_CONFIG = """\
schema_version: 2
chains:
  zulu:
    inputs:
      phase:
        type: string
      revisions:
        type: int
        default: 2
      unattended:
        type: bool
        default: false
      prompt_file:
        type: path
    steps:
      - id: author
        workflow: implement
        args:
          task_prompt_path: $input.prompt_file
  alpha:
    steps:
      - id: review
        workflow: review
        args:
          pr: 7
"""

#: An invalid `chains:` block: one unknown chain key, so `load_chains` reports one issue on
#: the dotted path `chains.broken` — the §10 "invalid chain definition" refusal.
BROKEN_CHAINS_CONFIG = """\
schema_version: 2
chains:
  broken:
    inputs:
      phase:
        type: string
    nonsense: true
"""

#: A config declaring chains whose ids are the transitional legacy names (docs/specs/08-decisions.md §17 Z69):
#: `task-to-pr` in the shipped reference config's shape, and a `review-and-fix` whose one step
#: binds a literal `pr` so it loads with no built-in token.
DECLARED_LEGACY_CHAINS_CONFIG = """\
schema_version: 2
chains:
  task-to-pr:
    inputs:
      phase:
        type: string
      epic:
        type: string
      task:
        type: string
    steps:
      - id: prompt
        workflow: prompt
        args:
          phase: $input.phase
          epic: $input.epic
          task: $input.task
      - id: implement
        workflow: implement
        args:
          task_prompt_path: task_prompt
  review-and-fix:
    inputs:
      phase:
        type: string
      task:
        type: string
    steps:
      - id: review
        workflow: review
        args:
          pr: 7
"""

#: A pointer repo's `<aidw_dir>/config.yaml`: one chain the default location does not have.
POINTER_CHAINS_CONFIG = """\
schema_version: 2
chains:
  moved:
    inputs:
      phase:
        type: string
"""

#: What `<target>/aidw/config.yaml` would declare in the pointer repo. It must never be read
#: while the pointer resolves (§2.1: a bad/absent pointer file has no fallback).
SHADOW_CHAINS_CONFIG = """\
schema_version: 2
chains:
  shadow:
    steps: []
"""


def _init_chain_repo(path: Path, config: str = CHAINS_CONFIG) -> Path:
    """A tmp target repo whose `<target>/aidw/config.yaml` declares ``config``."""
    _init_repo(path)
    aidw_dir = path / "aidw"
    aidw_dir.mkdir()
    (aidw_dir / "config.yaml").write_text(config, encoding="utf-8")
    return path


def _init_pointer_chain_repo(path: Path) -> Path:
    """A tmp target whose `aidw.config.yaml` moves the whole convention to `docs/aidw`.

    The default location's ``aidw/config.yaml`` is written too, with a chain the pointer
    file does not declare: a listing or an invocation that reads it is the silent fallback
    §2.1 forbids.
    """
    _init_repo(path)
    moved = path / "docs" / "aidw"
    moved.mkdir(parents=True)
    (moved / "config.yaml").write_text(POINTER_CHAINS_CONFIG, encoding="utf-8")
    (path / "aidw.config.yaml").write_text("aidw_dir: docs/aidw\n", encoding="utf-8")
    shadow = path / "aidw"
    shadow.mkdir()
    (shadow / "config.yaml").write_text(SHADOW_CHAINS_CONFIG, encoding="utf-8")
    return path


def _input_line(text: str, name: str) -> str:
    """The one listing line whose first token is ``name`` (§11 fixes content, not layout)."""
    matches = [line for line in text.splitlines() if line.split()[:1] == [name]]
    assert len(matches) == 1, text
    return matches[0]


def _assert_no_chain_record(target: Path) -> None:
    """No chain record directory exists under the target's state root (§8, §10)."""
    state_root = WorkspacePaths.resolve(TargetRepo.resolve(target)).state_root
    assert list(state_root.rglob("chains")) == []


def _chain_record(target: Path) -> dict:
    """The one published chain record of ``target``, as the engine wrote it (§8)."""
    state_root = WorkspacePaths.resolve(TargetRepo.resolve(target)).state_root
    paths = sorted((state_root / "chains").glob("*/chain.json"))
    assert len(paths) == 1, [str(path) for path in paths]
    return json.loads(paths[0].read_text(encoding="utf-8"))


def _fake_chain_workflows(
    monkeypatch: pytest.MonkeyPatch,
    calls: list[dict] | None = None,
    *,
    code: int = 0,
) -> list[dict]:
    """Replace the engine's five workflow modules with fakes (no real Pi model, ever).

    The fake's parameters mirror what the chains in this file declare (``zulu`` passes
    ``task_prompt_path``, ``alpha`` a literal ``pr``) plus the engine-supplied names, and it
    is **explicit** — never ``**kwargs`` — so an ``args:`` key the loader would refuse is
    refused here too and a dispatch that passed an unsupported keyword raises ``TypeError``.
    """
    from types import MappingProxyType, SimpleNamespace

    calls = [] if calls is None else calls

    def run(
        *,
        repo,
        aidt,
        workspace,
        task_prompt_path=None,
        pr=None,
        strict=False,
        approve_all=False,
        skip_gates=None,
        deny_gates=None,
        gate_default=None,
        dry_run=False,
        stream=False,
    ) -> int:
        calls.append(
            {
                "repo": repo,
                "aidt": aidt,
                "workspace": workspace,
                "task_prompt_path": task_prompt_path,
                "pr": pr,
                "strict": strict,
                "approve_all": approve_all,
                "skip_gates": skip_gates,
                "deny_gates": deny_gates,
                "gate_default": gate_default,
                "dry_run": dry_run,
                "stream": stream,
            }
        )
        return code

    monkeypatch.setattr(
        chain_workflow,
        "WORKFLOWS",
        MappingProxyType({name: SimpleNamespace(run=run) for name in _CHAIN_WORKFLOW_NAMES}),
    )
    return calls


#: The five registry names a chain may declare (``docs/specs/chain-contract.md`` §1).
_CHAIN_WORKFLOW_NAMES: tuple[str, ...] = (
    "prompt",
    "implement",
    "review",
    "fix",
    "approve",
)


def test_run_list_prints_declaration_order_types_and_requiredness(tmp_path: Path) -> None:
    """Requirement 1/§11: declaration order, every input's name, type and required-ness."""
    target = _init_chain_repo(tmp_path)

    result = runner.invoke(app, ["--repo", str(target), "run", "--list"])

    assert result.exit_code == 0, result.output
    text = result.stdout
    # Declaration order — never alphabetical (`alpha` is declared second) and never sorted.
    assert text.index("zulu") < text.index("alpha")
    phase = _input_line(text, "phase")
    assert "string" in phase and "required" in phase
    revisions = _input_line(text, "revisions")
    assert "int" in revisions and "optional" in revisions
    unattended = _input_line(text, "unattended")
    assert "bool" in unattended and "optional" in unattended
    prompt_file = _input_line(text, "prompt_file")
    assert "path" in prompt_file and "required" in prompt_file
    # Neither form prints `default` (§11), and no legacy name is a configured chain.
    assert "default" not in text
    for legacy in ("task-to-pr", "prompt-to-fix", "review-and-fix"):
        assert legacy not in text


def test_run_list_json_is_the_one_fixed_shape(tmp_path: Path) -> None:
    """Requirement 2/Z44 (b): one object, same content and order as the text form."""
    target = _init_chain_repo(tmp_path)

    text = runner.invoke(app, ["--repo", str(target), "run", "--list"])
    result = runner.invoke(app, ["--repo", str(target), "run", "--list", "--json"])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert list(payload) == ["chains"]
    assert payload["chains"] == [
        {
            "name": "zulu",
            "inputs": [
                {"name": "phase", "type": "string", "required": True},
                {"name": "revisions", "type": "int", "required": False},
                {"name": "unattended", "type": "bool", "required": False},
                {"name": "prompt_file", "type": "path", "required": True},
            ],
        },
        {"name": "alpha", "inputs": []},
    ]
    assert "default" not in json.dumps(payload)
    # The same order as the text form: each chain's name line, in the order it is printed.
    listed_names = [
        line.split()[0]
        for line in text.stdout.splitlines()
        if line.split()[:1] in (["zulu"], ["alpha"])
    ]
    assert [chain["name"] for chain in payload["chains"]] == listed_names


def test_run_list_with_no_declared_chains_is_a_normal_empty_state(tmp_path: Path) -> None:
    """An absent `chains:` is the normal state, not a refusal (C3.4's contract)."""
    _init_repo(tmp_path)

    text = runner.invoke(app, ["--repo", str(tmp_path), "run", "--list"])
    as_json = runner.invoke(app, ["--repo", str(tmp_path), "run", "--list", "--json"])

    assert text.exit_code == 0
    assert "no chains configured" in text.stdout
    assert as_json.exit_code == 0
    assert json.loads(as_json.stdout) == {"chains": []}


def test_run_list_reads_the_pointer_config_and_never_falls_back(tmp_path: Path) -> None:
    """§2.1: the `aidw_dir` pointer moves `config.yaml`, so the pointed-to file is read."""
    target = _init_pointer_chain_repo(tmp_path)

    result = runner.invoke(app, ["--repo", str(target), "run", "--list"])

    assert result.exit_code == 0, result.output
    assert "moved" in result.stdout
    assert "shadow" not in result.stdout


def test_a_chain_invocation_reads_the_pointer_config_and_never_falls_back(
    tmp_path: Path,
) -> None:
    """Both commands share `resolve_config_path`, so `<chain>` follows the pointer too."""
    target = _init_pointer_chain_repo(tmp_path)

    # `shadow` is declared only at the default location: naming it must be unknown.
    shadowed = runner.invoke(app, ["--repo", str(target), "run", "shadow"])
    assert shadowed.exit_code == 2
    assert "unknown chain" in shadowed.stderr
    assert "`moved`" in shadowed.stderr

    # A refusal against the pointed-to chain's inputs: `phase` is declared only there.
    missing = runner.invoke(app, ["--repo", str(target), "run", "moved"])
    assert missing.exit_code == 2
    assert "chain `moved`" in missing.stderr
    assert "`phase`" in missing.stderr and "required" in missing.stderr
    _assert_no_chain_record(target)


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["run", "--json"], "--json requires --list"),
        (["run", "--list", "zulu"], "--list takes no <chain>"),
        (["run", "--list", "--set", "phase=07"], "--list takes no `--set`"),
    ],
)
def test_the_two_invocation_forms_are_exclusive(
    argv: list[str], message: str, tmp_path: Path
) -> None:
    """Requirement 3: §11's two forms cannot be mixed; both refusals are exit 2."""
    target = _init_chain_repo(tmp_path)

    result = runner.invoke(app, ["--repo", str(target), *argv])

    assert result.exit_code == 2
    assert message in result.stderr
    _assert_no_chain_record(target)


def test_a_configured_chain_refuses_inputs_carried_positionally(tmp_path: Path) -> None:
    """Requirement 3/§4.1: `--set` is the only input channel for a configured chain.

    Since 07-C7.1b there is no second positional to carry a value in, so `<chain>` is the
    only one accepted and Click refuses the extra argument itself — the value is still never
    read as an input, which is the property §4.1 requires.
    """
    target = _init_chain_repo(tmp_path)

    result = runner.invoke(app, ["--repo", str(target), "run", "zulu", "07"])

    assert result.exit_code == 2
    assert "unexpected extra argument" in result.stderr
    assert "(07)" in result.stderr  # the value that must never become an input
    _assert_no_chain_record(target)


#: Every `--set` refusal path with its four named things: (argv, chain, input, value, type).
#: The missing-required row has no value (the value is absent) and no argv beyond the chain.
SET_REFUSALS: tuple[
    tuple[tuple[str, ...], str, str, str | None, str | None], ...
] = (
    (("--set", "nope=1"), "zulu", "nope", "1", None),
    (("--set", "revisions=x"), "zulu", "revisions", "x", "int"),
    (("--set", "revisions=3.5"), "zulu", "revisions", "3.5", "int"),
    (("--set", "unattended=TRUE"), "zulu", "unattended", "TRUE", "bool"),
    (("--set", "unattended=on"), "zulu", "unattended", "on", "bool"),
    # Missing required: the first one is reported, and the value is absent by definition.
    ((), "zulu", "phase", None, "string"),
    (("--set", "phase=07"), "zulu", "prompt_file", None, "path"),
    (("--set", "prompt_file=missing.md"), "zulu", "prompt_file", "missing.md", "path"),
)


@pytest.mark.parametrize(
    ("argv", "chain", "input_name", "value", "expected_type"), SET_REFUSALS
)
def test_every_set_refusal_exits_2_naming_chain_input_value_and_type(
    argv: tuple[str, ...],
    chain: str,
    input_name: str,
    value: str | None,
    expected_type: str | None,
    tmp_path: Path,
) -> None:
    """Requirement 4: one exit-2 refusal per path, naming all four things, before a record."""
    target = _init_chain_repo(tmp_path)

    result = runner.invoke(app, ["--repo", str(target), "run", chain, *argv])

    assert result.exit_code == 2
    assert f"chain `{chain}`" in result.stderr
    assert f"`{input_name}`" in result.stderr
    if value is not None:
        assert repr(value) in result.stderr
    if expected_type is not None:
        assert f"`{expected_type}`" in result.stderr
    _assert_no_chain_record(target)


def test_a_set_without_a_value_is_a_usage_error(tmp_path: Path) -> None:
    """`--set` is `k=v`: no separator means no input, not an empty one."""
    target = _init_chain_repo(tmp_path)

    result = runner.invoke(app, ["--repo", str(target), "run", "zulu", "--set", "phase"])

    assert result.exit_code == 2
    assert "name=value" in result.stderr
    _assert_no_chain_record(target)


@pytest.mark.parametrize("word", ["true", "false", "yes", "no", "1", "0"])
def test_every_declared_bool_word_parses(
    word: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Requirement 5: all six words are accepted and reach the engine (re-baselined by C4.2).

    The pre-C4.2 build refused every parsed invocation at exit 2 naming the missing engine,
    so this asserted the refusal. The engine exists now: the same argv must run the chain,
    which is the only way the six accepted spellings are proven end to end — a word `bool`
    rejects is still a refusal, and it names the input rather than C4.2.
    """
    target = _init_chain_repo(tmp_path)
    (target / "task.md").write_text("x", encoding="utf-8")
    calls = _fake_chain_workflows(monkeypatch)

    result = runner.invoke(
        app,
        [
            "--repo",
            str(target),
            "run",
            "zulu",
            "--set",
            "phase=07",
            "--set",
            "prompt_file=task.md",
            "--set",
            f"unattended={word}",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "does not parse" not in result.stderr
    assert len(calls) == 1
    assert _chain_record(target)["steps"][0]["status"] == "succeeded"


def test_a_valid_set_invocation_runs_the_chain_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Requirement 6 (re-baselined by C4.2): a parsed invocation reaches the engine and runs.

    A `path` value may legitimately contain `=`, so `--set` splits on the first one only and
    a relative path resolves against the control worktree (`repo.root`). The chain's
    `<state root>/<repo-slug>/chains/<id>/chain.json` is created, the resolved inputs are
    recorded, and the step's exit code is the chain's.
    """
    target = _init_chain_repo(tmp_path)
    (target / "notes=1.md").write_text("x", encoding="utf-8")
    calls = _fake_chain_workflows(monkeypatch)

    result = runner.invoke(
        app,
        [
            "--repo",
            str(target),
            "run",
            "zulu",
            "--set",
            "phase=07",
            "--set",
            "revisions=3",
            "--set",
            "unattended=yes",
            "--set",
            "prompt_file=notes=1.md",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "nothing was run" not in result.stderr
    assert len(calls) == 1
    assert calls[0]["task_prompt_path"] == (target / "notes=1.md").resolve()
    record = _chain_record(target)
    assert record["chain"] == "zulu"
    assert record["inputs"] == {
        "phase": "07",
        "revisions": 3,
        "unattended": True,
        "prompt_file": str((target / "notes=1.md").resolve()),
    }
    assert record["steps"][0]["args"] == {
        "task_prompt_path": str((target / "notes=1.md").resolve())
    }
    assert "author" in result.stdout and "implement" in result.stdout


def test_set_parsing_applies_defaults_and_resolves_default_paths(tmp_path: Path) -> None:
    """A parsed invocation carries omitted defaults forward to the future C4.2 engine.

    This is the caller-visible contract documented by `_resolve_chain_inputs`: defaults are
    values, not merely listing metadata, and a default `path` follows the same control-
    worktree resolution and must-exist rule as a supplied `--set` value.
    """
    default_path = tmp_path / "default.txt"
    default_path.write_text("x", encoding="utf-8")
    definition = ChainDefinition(
        name="defaults",
        inputs={
            "name": ChainInput(name="name", type="string"),
            "count": ChainInput(name="count", type="int", default=2, required=False),
            "enabled": ChainInput(
                name="enabled", type="bool", default=False, required=False
            ),
            "where": ChainInput(
                name="where", type="path", default="default.txt", required=False
            ),
        },
    )

    resolved = _resolve_chain_inputs(definition, ["name=demo"], tmp_path)

    assert resolved == {
        "name": "demo",
        "count": 2,
        "enabled": False,
        "where": default_path,
    }


def test_a_declared_default_path_that_does_not_exist_is_the_exit_2_refusal(
    tmp_path: Path,
) -> None:
    """A default `path` follows the supplied value's must-exist rule (§4.1, reqs 4–5).

    The refusal names the **declaration** as whose value failed: an absent default is the
    config's to fix, not a value the operator typed, and a default naming a missing file
    would otherwise reach C4.2's engine unchecked while every `--set` value was refused.
    """
    definition = ChainDefinition(
        name="defaults",
        inputs={
            "where": ChainInput(
                name="where", type="path", default="missing.txt", required=False
            ),
        },
    )

    with pytest.raises(ChainFieldError) as excinfo:
        _resolve_chain_inputs(definition, [], tmp_path)

    message = str(excinfo.value)
    assert "chain `defaults`" in message
    assert "declared default for input `where`" in message
    assert "which does not exist" in message
    assert str(tmp_path / "missing.txt") in message


def test_a_path_input_accepts_an_absolute_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Requirement 5 (re-baselined by C4.2): absolute-wins, and the run reaches the engine."""
    target = _init_chain_repo(tmp_path / "target")
    outside = tmp_path / "outside.md"
    outside.write_text("x", encoding="utf-8")
    calls = _fake_chain_workflows(monkeypatch)

    result = runner.invoke(
        app,
        [
            "--repo",
            str(target),
            "run",
            "zulu",
            "--set",
            "phase=07",
            "--set",
            f"prompt_file={outside}",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "does not exist" not in result.stderr
    assert len(calls) == 1
    assert calls[0]["task_prompt_path"] == outside.resolve()


#: The ten options `aidw run` declared for the three legacy chains and no longer does
#: (07-C7.1b Req 1). Each belonged to a workflow orchestrator, never to a chain.
RETIRED_RUN_OPTIONS: tuple[str, ...] = (
    "--pr",
    "--yes",
    "--skip-gates",
    "--deny-gates",
    "--gate-default",
    "--strict",
    "--parallel",
    "--force-model",
    "--max-iterations",
    "--allow-incomplete-prereqs",
)


@pytest.mark.parametrize("flag", RETIRED_RUN_OPTIONS)
def test_a_retired_chain_option_is_an_unknown_option(
    flag: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """07-C7.1b Req 1: the ten legacy-only options are gone, refused by the CLI itself.

    The protection did not move, only its author: `--deny-gates approve-followups` on
    `aidw run` is still exit 2 **before** any chain is loaded, so a flag can never be
    silently ignored — which is the failure C5.3's refusal existed to prevent. Chain
    authority comes from a step's declared `gates:` policy (§7.2) and inputs from `--set`
    only (§4.1, §11), so there is nothing for a workflow flag to describe.
    """
    target = _init_chain_repo(tmp_path)
    calls = _fake_chain_workflows(monkeypatch)

    result = runner.invoke(app, ["--repo", str(target), "run", "zulu", flag])

    assert result.exit_code == 2, result.output
    assert f"No such option: {flag}" in _plain(result.stderr)
    assert calls == []
    _assert_no_chain_record(target)


def test_a_failing_step_code_is_the_cli_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Req 1/§10: the CLI exits with the chain's code, which is the step's, unchanged."""
    target = _init_chain_repo(tmp_path)
    (target / "task.md").write_text("x", encoding="utf-8")
    calls = _fake_chain_workflows(monkeypatch, code=5)

    result = runner.invoke(
        app,
        [
            "--repo",
            str(target),
            "run",
            "zulu",
            "--set",
            "phase=07",
            "--set",
            "prompt_file=task.md",
        ],
    )

    assert result.exit_code == 5, result.output
    assert len(calls) == 1
    assert _chain_record(target)["steps"][0]["exit_code"] == 5
    assert _chain_record(target)["steps"][0]["status"] == "failed"


def test_a_configured_chain_dry_run_prints_the_plan_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§11: `--dry-run` exits 0 after printing the plan, with no record and no directory."""
    target = _init_chain_repo(tmp_path)
    (target / "task.md").write_text("x", encoding="utf-8")
    calls = _fake_chain_workflows(monkeypatch)

    result = runner.invoke(
        app,
        [
            "--repo",
            str(target),
            "run",
            "zulu",
            "--set",
            "phase=07",
            "--set",
            "prompt_file=task.md",
            "--dry-run",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "author" in result.stdout and "implement" in result.stdout
    assert str((target / "task.md").resolve()) in result.stdout
    assert calls == []
    _assert_no_chain_record(target)


@pytest.mark.parametrize(
    "argv",
    [
        ["run", "--list"],
        ["run", "--list", "--json"],
        ["run", "broken", "--set", "phase=07"],
    ],
)
def test_an_invalid_chains_block_refuses_both_forms_before_any_record(
    argv: list[str], tmp_path: Path
) -> None:
    """Requirement 4/§10: an invalid chain definition is one exit-2 refusal, dotted path named."""
    target = _init_chain_repo(tmp_path, BROKEN_CHAINS_CONFIG)

    result = runner.invoke(app, ["--repo", str(target), *argv])

    assert result.exit_code == 2
    assert "chains.broken" in result.stderr
    assert "nonsense" in result.stderr
    _assert_no_chain_record(target)


def test_a_v1_config_declaring_chains_refuses_through_the_loader(tmp_path: Path) -> None:
    """Requirement 4: the `chains:`-requires-`schema_version: 2` gate stays the loader's."""
    target = _init_chain_repo(
        tmp_path, "schema_version: 1\nchains:\n  old:\n    steps: []\n"
    )

    result = runner.invoke(app, ["--repo", str(target), "run", "--list"])

    assert result.exit_code == 2
    assert "`chains`" in result.stderr
    assert "schema_version" in result.stderr
    _assert_no_chain_record(target)


def test_a_declared_chain_shadows_the_same_named_legacy_dispatch(tmp_path: Path) -> None:
    """Z69: a declared `task-to-pr` runs through the chain engine, taking `--set` inputs.

    Before this rule the three ids were shadowed by the legacy dispatch whatever the
    target declared, so `--list` advertised a chain `run` could never dispatch and
    `--set` — the only input channel §4.1/§11 give a configured chain — was refused. The
    reference config ships exactly these ids, which is what makes this load-bearing.
    """
    target = _init_chain_repo(tmp_path, DECLARED_LEGACY_CHAINS_CONFIG)

    result = runner.invoke(
        app,
        [
            "--repo",
            str(target),
            "run",
            "task-to-pr",
            "--set",
            "phase=07",
            "--set",
            "epic=C7",
            "--set",
            "task=C7.1a",
            "--dry-run",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "takes no `--set`" not in result.stderr
    rows = [line for line in result.stdout.splitlines() if line.startswith("chain:")]
    # The declared composition, in declaration order (§11's plan row).
    assert [row.split()[2] for row in rows] == ["prompt", "implement"]
    assert "phase='07'" in rows[0] and "epic='C7'" in rows[0] and "task='C7.1a'" in rows[0]
    _assert_no_chain_record(target)


def test_a_broken_config_refuses_a_formerly_legacy_name_too(tmp_path: Path) -> None:
    """Z69: the config is read before anything is dispatched, so a refusal is one for all.

    A name that used to reach a hardcoded chain is an ordinary declared name now, so a
    broken `chains:` block refuses it at exit 2 rather than falling back to anything — the
    bypass `docs/specs/chain-contract.md` §10 forbids.
    """
    target = _init_chain_repo(tmp_path, BROKEN_CHAINS_CONFIG)

    result = runner.invoke(app, ["--repo", str(target), "run", "task-to-pr"])

    assert result.exit_code == 2, result.output
    assert "chains.broken" in result.stderr
    assert "nonsense" in result.stderr
    _assert_no_chain_record(target)


def _run_options() -> list[str]:
    """`aidw run --help`'s own **Options** block, one option name per row, in order.

    `--help` itself and the `Global options` epilog every subcommand appends
    (`aidw/cli.py:_command`) are always there, so they are not part of the block this
    reads: the assertion using it is about the options `aidw run` itself declares.
    """
    help_text = _plain_help(["run"], width=200)
    start = help_text.index("─ Options ─")
    end = help_text.index("Global options", start)
    return re.findall(r"^\W*(--[a-z-]+)", help_text[start:end], re.M)


def test_run_help_advertises_the_list_and_set_forms() -> None:
    """§11's surface is discoverable in `--help`'s own Options block.

    Since 07-C7.1b that block is the **whole** `aidw run` surface: the ten legacy-only
    options and the three positionals are gone, so the six kept options are all of it
    (`--help` and the `Global options` epilog are excluded by `_run_options_block`).
    """
    options = [option for option in _run_options() if option != "--help"]

    assert options == [
        "--list",
        "--json",
        "--set",
        "--resume",
        "--from",
        "--dry-run",
    ]


def test_run_help_advertises_the_chain_resume_and_from_options() -> None:
    """C6.1/§9: the chain layer's `--resume`/`--from <step-id>` are declared on `run`.

    `--from` is named for a **chain step id** in its help text, not a workflow stage name:
    the two namespaces are the whole reason the CLI parameter is `from_step`.
    """
    help_text = _plain_help(["run"], width=200)

    for token in ("--resume", "--from"):
        assert token in help_text, token
    assert "step id" in help_text
    assert "stage name" in help_text


def test_a_configured_chain_forwards_resume_and_from_to_the_chain_layer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C6.1 Req 3/Req 4: both flags reach the engine, which refuses them before dispatch.

    `--resume` with no matching record and an unknown `--from` step id are the two §10 exit-2
    refusals the CLI must surface unchanged: nothing is dispatched and no chain record exists
    afterwards, so neither can leave half-run state behind.
    """
    target = _init_chain_repo(tmp_path)
    (target / "task.md").write_text("x", encoding="utf-8")
    calls = _fake_chain_workflows(monkeypatch)
    base = [
        "--repo",
        str(target),
        "run",
        "zulu",
        "--set",
        "phase=07",
        "--set",
        "prompt_file=task.md",
    ]

    resumed = runner.invoke(app, [*base, "--resume"])
    assert resumed.exit_code == 2, resumed.output
    assert "no chain record to resume" in resumed.stderr
    _assert_no_chain_record(target)

    refused = runner.invoke(app, [*base, "--from", "nope"])
    assert refused.exit_code == 2, refused.output
    assert "`--from nope`" in refused.stderr
    assert calls == []
    _assert_no_chain_record(target)


# --------------------------------------------------------------------------- #
# 07-C7.1b: one `aidw run` surface — no hardcoded chain survives in `aidw/`
# --------------------------------------------------------------------------- #

#: The three hardcoded chains 07-C7.1b retired. They remain valid *declared* chain ids
#: (`chains.example.yaml` uses them), so the sweep is about the toolkit naming them as a
#: dispatch, never about the strings existing anywhere in the repository.
RETIRED_CHAIN_NAMES: tuple[str, ...] = ("task-to-pr", "review-and-fix", "prompt-to-fix")


def _modules_naming(
    root: Path, names: Sequence[str] = RETIRED_CHAIN_NAMES
) -> list[tuple[str, str]]:
    """Every ``*.py`` under ``root`` that names one of ``names``: ``(module, name)`` pairs.

    The shape `tests/test_chains_example.py`'s reference test already uses —
    ``Path.rglob("*.py")`` — and that is what puts three neighbours out of scope by
    construction rather than by an exclusion list: a `__pycache__` entry is a ``.pyc``, the
    `aidw/aidw` entry point is an extensionless shim, and `aidw/conventions.md` is not Python
    at all.
    """
    return sorted(
        (path.relative_to(root).as_posix(), name)
        for path in root.rglob("*.py")
        for name in names
        if name in path.read_text(encoding="utf-8")
    )


def test_no_aidw_module_names_a_retired_chain() -> None:
    """Requirement 3: the retirement is total, proven over the real package tree.

    `docs/specs/chain-contract.md` §11 makes `<chain>` a *declared* name, so the toolkit cannot
    name a chain it does not ship: a docstring that says `aidw run <one of the three>` is
    the same stale claim as a dispatch branch, and this is the sweep that keeps the next one
    from being written. `tests/` is deliberately not swept — the retired names are legal
    fixture data there.
    """
    assert _modules_naming(toolkit_root() / "aidw") == []


def test_the_retired_chain_sweep_catches_a_module_that_names_one(tmp_path: Path) -> None:
    """Requirement 3's fail side: the sweep must go red on a module that names one.

    A synthetic package proves the assertion is not vacuous — one module per retired name,
    each named the way the deleted `run.py` did — while the three neighbours the sweep
    excludes are present *with* a retired name in them, so an over-broad ``rglob`` pattern
    (`*`, `**/*`, ``*.pyc``) fails here instead of passing silently.
    """
    package = tmp_path / "aidw"
    (package / "workflows").mkdir(parents=True)
    (package / "cli.py").write_text("CHAIN = 'declared'\n", encoding="utf-8")
    for name in RETIRED_CHAIN_NAMES:
        (package / "workflows" / f"{name.replace('-', '_')}.py").write_text(
            f'"""Runs `aidw run {name}`."""\n', encoding="utf-8"
        )
    # The three neighbours, each carrying a retired name and each out of scope:
    (package / "__pycache__").mkdir()
    (package / "__pycache__" / "task_to_pr.cpython-312.pyc").write_text(
        "task-to-pr", encoding="utf-8"
    )
    (package / "aidw").write_text("#!/usr/bin/env python\n# task-to-pr\n", encoding="utf-8")
    (package / "conventions.md").write_text("run prompt-to-fix\n", encoding="utf-8")

    assert _modules_naming(package) == [
        ("workflows/prompt_to_fix.py", "prompt-to-fix"),
        ("workflows/review_and_fix.py", "review-and-fix"),
        ("workflows/task_to_pr.py", "task-to-pr"),
    ]


@pytest.mark.parametrize("name", RETIRED_CHAIN_NAMES)
def test_each_retired_chain_name_is_now_an_unknown_chain(name: str, tmp_path: Path) -> None:
    """Requirement 1's `Done when`: `aidw run <retired name>` is the plain unknown-chain exit 2.

    One case per retired name, because the failure this closes is a *name-specific* dispatch
    branch: the same argv must reach the configured-chain path (docs/specs/08-decisions.md §17 Z69's outcome) and
    be refused there for being undeclared, with `--dry-run` changing nothing about that.
    """
    target = _init_chain_repo(tmp_path)

    result = runner.invoke(app, ["--repo", str(target), "run", name, "--dry-run"])

    assert result.exit_code == 2, result.output
    assert f"unknown chain `{name}`" in result.stderr
    assert "requires" not in result.stderr
    _assert_no_chain_record(target)


def test_doctor_runs(fake_external_clis: None) -> None:  # noqa: ARG001
    result = runner.invoke(app, ["doctor"])
    # Unknown environment issues are warnings; doctor fails only on FAIL checks.
    assert result.exit_code in (0, 1)
    assert "AIDT doctor" in result.stdout


def test_runs_list_and_show_resolve_the_state_root(tmp_path: Path) -> None:
    """E1.4: ``runs`` reads the state root, not ``<toolkit>/runs``."""
    _init_repo(tmp_path)
    runs_root = _runs_root(tmp_path)
    created = state_mod.create_run(
        runs_root, tmp_path, "implement", label="03-E4.1", branch="03-E4.1"
    )
    created.record_stage(
        state_mod.StageRecord(
            name="impliment-task",
            agent="implementer",
            model="openrouter/z-ai/glm-5.3",
            status="succeeded",
            duration_seconds=10.0,
            generation_seconds=4.0,
            tool_seconds=6.0,
            output_tokens_per_second=42.5,
        )
    )
    state_mod.save(runs_root / created.run_id, created)

    listed = runner.invoke(app, ["--repo", str(tmp_path), "runs", "list"])
    assert listed.exit_code == 0
    assert created.run_id in listed.stdout
    assert not (toolkit_root() / "runs" / created.run_id).exists()

    shown = runner.invoke(app, ["--repo", str(tmp_path), "runs", "show", created.run_id])
    assert shown.exit_code == 0
    assert f"run:      {created.run_id}" in shown.stdout
    assert "workflow: implement" in shown.stdout
    assert "42.5 out-tok/s" in shown.stdout
    assert "timing: ai=4s tools=6s" in shown.stdout


def test_runs_show_recovers_tool_time_from_an_old_stage_log(tmp_path: Path) -> None:
    """A record written before ``tool_seconds`` existed still shows a tools figure."""
    _init_repo(tmp_path)
    runs_root = _runs_root(tmp_path)
    created = state_mod.create_run(
        runs_root, tmp_path, "implement", label="03-E4.2", branch="03-E4.2"
    )
    created.record_stage(
        state_mod.StageRecord(
            name="test",
            agent="tester",
            model="openrouter/openai/gpt-5.6-luna",
            status="succeeded",
            duration_seconds=100.0,
            generation_seconds=10.0,
            log="stages/test.jsonl",
        )
    )
    state_mod.save(runs_root / created.run_id, created)
    stages = runs_root / created.run_id / "stages"
    stages.mkdir(parents=True)
    (stages / "test.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "type": "tool_execution_end",
                        "toolCallId": "a",
                        "toolName": "read",
                        "durationMs": 42000,
                    }
                ),
                json.dumps(
                    {
                        "type": "tool_execution_end",
                        "toolCallId": "b",
                        "toolName": "bash",
                        "durationMs": 8000,
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    shown = runner.invoke(app, ["--repo", str(tmp_path), "runs", "show", created.run_id])
    assert shown.exit_code == 0
    assert "timing: ai=50s tools=50s" in shown.stdout
    assert "tools:  read=42s bash=8s" in shown.stdout


# --------------------------------------------------------------------------- #
# `runs list`/`show` use the §3 taxonomy (10-OB1.2, run-observability §3.3, §11 AC-6, Z88)
# --------------------------------------------------------------------------- #


#: §3.3's literal rendering, §3.1/§3.2's outcome→reason mapping: what `runs list`/`show`
#: must print for each recorded status. The two reason-less outcomes are bare and the two
#: equal-word reasons keep their parenthetical (Z88(a)).
TAXONOMY_CASES = (
    (state_mod.SUCCEEDED, None, "succeeded"),
    (state_mod.FAILED, "gate-red", "failed (gate-red)"),
    (state_mod.ABORTED, "aborted", "aborted (aborted)"),
    (state_mod.RUNNING, "interrupted", "interrupted (interrupted)"),
)


def _record_status(
    runs_root: Path, repo: Path, workflow: str, *, status: str, red_gate: bool = False
) -> state_mod.RunState:
    """Create a run and record ``status`` (and, for one case, a red gate outcome)."""
    created = state_mod.create_run(
        runs_root, repo, workflow, label=f"10-OB1.2-{workflow}", branch="10-OB1.2"
    )
    if red_gate:
        created.gate_outcomes.append(
            state_mod.GateOutcome(
                key="suite",
                command=["uv", "run", "--frozen", "pytest"],
                tree="tree-abc",
                status=state_mod.GATE_FAILED,
                stage="record",
                at="2027-01-06T09:00:00Z",
                exit_code=1,
            )
        )
    created.status = status
    state_mod.save(runs_root / created.run_id, created)
    return created


@pytest.mark.parametrize(("status", "reason", "rendered"), TAXONOMY_CASES)
def test_runs_list_and_show_print_the_outcome_taxonomy(
    tmp_path: Path, status: str, reason: str | None, rendered: str
) -> None:
    """AC-6: both commands print ``outcome (reason)`` in place of the bare status word.

    ``reason`` is asserted through the rendering itself: a ``failed`` record with a red gate
    outcome is ``gate-red`` by §3.2, ``aborted`` carries its own word as the reason, and a
    ``running`` record with no live lock is the interruption (§3.1) — never a bare
    ``running`` for a process that is gone.
    """
    _init_repo(tmp_path)
    runs_root = _runs_root(tmp_path)
    created = _record_status(
        runs_root, tmp_path, "implement", status=status, red_gate=reason == "gate-red"
    )

    listed = runner.invoke(app, ["--repo", str(tmp_path), "runs", "list"])
    assert listed.exit_code == 0, listed.output
    # The rendering is one column value: `outcome (reason)` is the field, not two words.
    assert f"{created.run_id}  implement  {rendered}  10-OB1.2" in listed.stdout
    # Where the taxonomy differs from the stored word, the bare word is gone.
    if rendered != status:
        assert f"  {status}  " not in listed.stdout

    shown = runner.invoke(app, ["--repo", str(tmp_path), "runs", "show", created.run_id])
    assert shown.exit_code == 0, shown.output
    assert f"status:   {rendered}" in shown.stdout


def test_runs_list_and_show_tell_a_live_running_run_from_an_interrupted_one(
    tmp_path: Path,
) -> None:
    """§3.3/Z88(b): ``lock_held`` comes from the read-only probe, so both halves read right.

    A literal ``always False`` probe would mislabel the live run as ``interrupted`` and a
    literal ``always True`` one would mislabel the dead run as ``running`` (§8); only the
    real flock tells them apart.
    """
    _init_repo(tmp_path)
    runs_root = _runs_root(tmp_path)
    created = _record_status(runs_root, tmp_path, "implement", status=state_mod.RUNNING)
    state_root = runs_root.parent

    with lock.acquire(state_root, tmp_path):
        live = runner.invoke(app, ["--repo", str(tmp_path), "runs", "list"])
        assert live.exit_code == 0, live.output
        assert f"{created.run_id}  implement  running" in live.stdout
        live_show = runner.invoke(
            app, ["--repo", str(tmp_path), "runs", "show", created.run_id]
        )
        assert "status:   running" in live_show.stdout

    # The lock is released: the workflow that wrote this record is gone (§3.1).
    dead = runner.invoke(app, ["--repo", str(tmp_path), "runs", "list"])
    assert dead.exit_code == 0, dead.output
    assert f"{created.run_id}  implement  interrupted (interrupted)" in dead.stdout
    dead_show = runner.invoke(app, ["--repo", str(tmp_path), "runs", "show", created.run_id])
    assert "status:   interrupted (interrupted)" in dead_show.stdout


def _tree_bytes(root: Path) -> dict[str, bytes]:
    """Every file's bytes under ``root`` — the write detector for a read-only command."""
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def test_runs_list_and_show_write_nothing(tmp_path: Path) -> None:
    """§2/§6.5: naming a run is read-only — no ``state.json`` byte and no lock file moves."""
    _init_repo(tmp_path)
    runs_root = _runs_root(tmp_path)
    live = _record_status(runs_root, tmp_path, "implement", status=state_mod.RUNNING)
    _record_status(runs_root, tmp_path, "review", status=state_mod.FAILED, red_gate=True)
    state_root = runs_root.parent
    before = _tree_bytes(state_root)

    assert runner.invoke(app, ["--repo", str(tmp_path), "runs", "list"]).exit_code == 0
    shown = runner.invoke(app, ["--repo", str(tmp_path), "runs", "show", live.run_id])
    assert shown.exit_code == 0

    assert _tree_bytes(state_root) == before
    # A probed record's lock file is never created by the probe (O_CREAT would be a write).
    assert not lock.lock_path(state_root, tmp_path).exists()


def test_exec_dry_run_creates_no_run_and_prints_no_rendered_path(tmp_path: Path) -> None:
    """W1.2: ``exec --dry-run`` is a plan, not a run-store write."""
    _init_repo(tmp_path)
    result = runner.invoke(
        app,
        [
            "--repo",
            str(tmp_path),
            "exec",
            "--agent",
            "code-reviewer",
            "--prompt",
            "code-review",
            "--workflow",
            "stage",
            "--label",
            "cli-test",
            "--dry-run",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "aidt/runs" not in result.stdout
    assert "rendered:" not in result.stdout
    # W1.2 (c2): no run id is minted, so no `run:` line is printed either.
    assert "run:" not in result.stdout
    runs_root = _runs_root(tmp_path)
    assert not runs_root.exists() or list(runs_root.iterdir()) == []
    # `<run dir>` is relative, so a stray write would land in the working tree.
    assert not Path(state_mod.PLANNED_RUN_DIR_TEXT).exists()


def test_exec_dry_run_help_advertises_no_writes() -> None:
    result = runner.invoke(app, ["exec", "--help"])

    assert result.exit_code == 0, result.output
    assert "Plan only; no writes." in result.stdout


def test_exec_real_run_still_prints_rendered_path(
    tmp_path: Path, monkeypatch
) -> None:
    """The no-write dry-run branch must not remove the real-run echo."""
    _init_repo(tmp_path)

    def fake_run_stage(spec, **_kwargs):
        return state_mod.StageRecord(
            name=spec.name,
            agent=spec.agent_id,
            model="test/model",
            status=state_mod.SUCCEEDED,
            rendered_prompt="prompts/code-review.rendered.md",
        )

    monkeypatch.setattr("aidw.cli.run_stage", fake_run_stage)
    result = runner.invoke(
        app,
        [
            "--repo",
            str(tmp_path),
            "exec",
            "--agent",
            "code-reviewer",
            "--prompt",
            "code-review",
            "--workflow",
            "stage",
            "--label",
            "cli-real",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "rendered: runs/" in result.stdout


# --------------------------------------------------------------------------- #
# Target selection: --repo > $AIDW_REPO > cwd (EXTRACTION.md §3.3/D19)
# --------------------------------------------------------------------------- #


def test_aidw_repo_selects_the_target(tmp_path: Path, monkeypatch) -> None:
    target = _init_repo_with_task(tmp_path / "target")
    created = state_mod.create_run(
        _runs_root(target), target, "implement", label="03-E4.1", branch="03-E4.1"
    )
    monkeypatch.setenv("AIDW_REPO", str(target))

    result = runner.invoke(app, ["runs", "list"])

    assert result.exit_code == 0, result.output
    assert created.run_id in result.stdout
    assert not (toolkit_root() / "runs" / created.run_id).exists()


def test_repo_flag_beats_aidw_repo(tmp_path: Path, monkeypatch) -> None:
    flag_repo = _init_repo_with_task(tmp_path / "flag")
    env_repo = _init_repo_with_task(tmp_path / "env")
    in_flag = state_mod.create_run(
        _runs_root(flag_repo), flag_repo, "implement", label="flag", branch="flag"
    )
    in_env = state_mod.create_run(
        _runs_root(env_repo), env_repo, "implement", label="env", branch="env"
    )
    monkeypatch.setenv("AIDW_REPO", str(env_repo))

    result = runner.invoke(app, ["--repo", str(flag_repo), "runs", "list"])

    assert result.exit_code == 0, result.output
    assert in_flag.run_id in result.stdout
    assert in_env.run_id not in result.stdout


def test_bad_aidw_repo_refuses_without_touching_cwd(tmp_path: Path, monkeypatch) -> None:
    cwd_repo = _init_repo_with_task(tmp_path / "cwd")
    bad = tmp_path / "not-a-repo"
    bad.mkdir()
    monkeypatch.chdir(cwd_repo)
    monkeypatch.setenv("AIDW_REPO", str(bad))

    result = runner.invoke(
        app, ["exec", "--agent", "code-reviewer", "--prompt", "code-review", "--dry-run"]
    )

    assert result.exit_code == EXIT_REFUSED
    assert str(bad.resolve()) in result.stderr
    assert "Traceback" not in result.output
    assert not _runs_root(cwd_repo).exists()
    assert not (cwd_repo / ".aidw" / "state").exists()


def test_bare_aidw_repo_refuses_with_bare_message(tmp_path: Path, monkeypatch) -> None:
    bare = tmp_path / "bare.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    monkeypatch.setenv("AIDW_REPO", str(bare))

    result = runner.invoke(app, ["runs", "list"])

    assert result.exit_code == EXIT_REFUSED
    assert "bare repository" in result.stderr
    assert str(bare.resolve()) in result.stderr
    assert "Traceback" not in result.output


def test_non_repo_flag_refuses(tmp_path: Path) -> None:
    bad = tmp_path / "not-a-repo"
    bad.mkdir()

    result = runner.invoke(app, ["--repo", str(bad), "runs", "list"])

    assert result.exit_code == EXIT_REFUSED
    assert str(bad.resolve()) in result.stderr
    assert "Traceback" not in result.output


def test_bare_repo_flag_refuses(tmp_path: Path) -> None:
    bare = tmp_path / "bare.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)

    result = runner.invoke(app, ["--repo", str(bare), "runs", "list"])

    assert result.exit_code == EXIT_REFUSED
    assert "bare repository" in result.stderr
    assert str(bare.resolve()) in result.stderr
    assert "Traceback" not in result.output


def test_whitespace_only_aidw_repo_is_unset(tmp_path: Path, monkeypatch) -> None:
    """An empty/whitespace ``AIDW_REPO`` must fall through, never become ``Path("")``."""
    cwd_repo = _init_repo_with_task(tmp_path / "cwd")
    flag_repo = _init_repo_with_task(tmp_path / "flag")
    in_cwd = state_mod.create_run(
        _runs_root(cwd_repo), cwd_repo, "implement", label="cwd", branch="cwd"
    )
    in_flag = state_mod.create_run(
        _runs_root(flag_repo), flag_repo, "implement", label="flag", branch="flag"
    )
    monkeypatch.chdir(cwd_repo)
    monkeypatch.setenv("AIDW_REPO", "   ")

    # With --repo: the flag wins over the unset env value.
    flagged = runner.invoke(app, ["--repo", str(flag_repo), "runs", "list"])
    assert flagged.exit_code == 0, flagged.output
    assert in_flag.run_id in flagged.stdout
    assert in_cwd.run_id not in flagged.stdout

    # Without --repo: the unset env value falls through to cwd.
    monkeypatch.setenv("AIDW_REPO", "")
    from_cwd = runner.invoke(app, ["runs", "list"])
    assert from_cwd.exit_code == 0, from_cwd.output
    assert in_cwd.run_id in from_cwd.stdout


def test_roots_resolves_to_typed_roots(tmp_path: Path, monkeypatch) -> None:
    target_dir = _init_repo_with_task(tmp_path / "target")
    monkeypatch.chdir(target_dir)
    from aidw import cli

    monkeypatch.setattr(cli, "_state", {"repo": None, "verbose": False})
    target, aidt, workspace = cli._roots()

    assert isinstance(target, TargetRepo)
    assert isinstance(aidt, ToolkitPaths)
    assert isinstance(workspace, WorkspacePaths)
    assert target == TargetRepo.resolve(target_dir)
    assert aidt == ToolkitPaths.resolve()
    assert workspace == WorkspacePaths.resolve(target)


def test_roots_resolves_target_and_workspace_once(tmp_path: Path, monkeypatch) -> None:
    target_dir = _init_repo_with_task(tmp_path / "target")
    monkeypatch.chdir(target_dir)
    monkeypatch.delenv("AIDW_REPO", raising=False)
    from aidw import cli

    target_resolve = cli.TargetRepo.resolve
    workspace_resolve = cli.WorkspacePaths.resolve
    target_calls: list[tuple[tuple, dict]] = []
    workspace_calls: list[tuple[tuple, dict]] = []

    def spy_target(cls, *args, **kwargs):
        target_calls.append((args, kwargs))
        return target_resolve(*args, **kwargs)

    def spy_workspace(cls, *args, **kwargs):
        workspace_calls.append((args, kwargs))
        return workspace_resolve(*args, **kwargs)

    monkeypatch.setattr(cli.TargetRepo, "resolve", classmethod(spy_target))
    monkeypatch.setattr(cli.WorkspacePaths, "resolve", classmethod(spy_workspace))
    monkeypatch.setattr(cli, "_state", {"repo": None, "verbose": False})

    target, _aidt, workspace = cli._roots()

    assert len(target_calls) == 1
    assert len(workspace_calls) == 1
    assert target_calls[0][1] == {"explicit": None}
    assert workspace_calls[0][0] == (target,)
    expected_workspace = workspace_resolve(target)
    assert workspace.workspace_root == expected_workspace.workspace_root
    assert workspace.state_root == expected_workspace.state_root


# --------------------------------------------------------------------------- #
# Two roots: target-side state, toolkit-side prompts (target != toolkit root)
# --------------------------------------------------------------------------- #


def test_prompt_dry_run_reads_target_and_uses_toolkit_prompts(
    tmp_path: Path, monkeypatch
) -> None:
    target = _init_repo_with_task(tmp_path / "target")
    calls = _spy_run_stage(monkeypatch, prompt_workflow)

    result = runner.invoke(
        app, ["--repo", str(target), "prompt", "03", "E4", "E4.1", "--dry-run"]
    )

    assert result.exit_code == 0, result.output
    _assert_two_roots(calls, target)
    _assert_no_run_state(target)


def test_implement_dry_run_reads_target_and_uses_toolkit_prompts(
    tmp_path: Path, monkeypatch
) -> None:
    target = _init_repo_with_task(tmp_path / "target")
    prompt = target / "docs" / "task-prompts" / "03-E4.1-prompt.md"
    # ``_init_repo_with_task`` already creates the directory (E3.7's read-path), so this
    # must not be an exclusive ``mkdir``.
    prompt.parent.mkdir(parents=True, exist_ok=True)
    prompt.write_text("# Implement E4.1\n", encoding="utf-8")
    calls = _spy_run_stage(monkeypatch, implement_workflow)

    result = runner.invoke(
        app, ["--repo", str(target), "implement", str(prompt), "--dry-run"]
    )

    assert result.exit_code == 0, result.output
    _assert_two_roots(calls, target)
    _assert_no_run_state(target)


def test_review_dry_run_reads_target_and_uses_toolkit_prompts(
    tmp_path: Path, monkeypatch
) -> None:
    target = _init_repo_with_task(tmp_path / "target")
    # `review` reads the PR head in dry-run too (K1), so keep the plan off the network.
    monkeypatch.setattr(github, "gh_available", lambda: False)
    calls = _spy_run_stage(monkeypatch, review_workflow)

    result = runner.invoke(app, ["--repo", str(target), "review", "--pr", "7", "--dry-run"])

    assert result.exit_code == 0, result.output
    _assert_two_roots(calls, target)
    _assert_no_run_state(target)


def test_fix_dry_run_reads_target_and_uses_toolkit_prompts(
    tmp_path: Path, monkeypatch
) -> None:
    target = _init_repo_with_task(tmp_path / "target")
    monkeypatch.setattr(github, "gh_available", lambda: False)
    calls = _spy_run_stage(monkeypatch, fix_workflow)

    result = runner.invoke(app, ["--repo", str(target), "fix", "--pr", "7", "--dry-run"])

    assert result.exit_code == 0, result.output
    _assert_two_roots(calls, target)
    _assert_no_run_state(target)


def test_approve_dry_run_reads_target_and_uses_toolkit_prompts(
    tmp_path: Path, monkeypatch
) -> None:
    target = _init_repo_with_task(tmp_path / "target")
    monkeypatch.setattr(github, "gh_available", lambda: False)
    calls = _spy_run_stage(monkeypatch, approve_workflow)

    result = runner.invoke(
        app, ["--repo", str(target), "approve-followups", "--pr", "7", "--dry-run"]
    )

    assert result.exit_code == 0, result.output
    _assert_two_roots(calls, target)
    _assert_no_run_state(target)


def test_exec_resolves_prompts_from_toolkit_and_state_from_target(
    tmp_path: Path, monkeypatch
) -> None:
    target = _init_repo_with_task(tmp_path / "target")
    from aidw import cli

    real_resolve = cli.resolve_prompt
    resolved: list[Path] = []

    # E4.2: the resolver's contract is (toolkit_root, target_root, name, explicit_path).
    def spy_resolve(
        root: Path, target: Path, name: str, explicit_path: str | None = None
    ) -> Path:
        resolved.append(root)
        return real_resolve(root, target, name, explicit_path)

    monkeypatch.setattr(cli, "resolve_prompt", spy_resolve)
    calls = _spy_run_stage(monkeypatch, cli)

    result = runner.invoke(
        app,
        [
            "--repo",
            str(target),
            "exec",
            "--agent",
            "code-reviewer",
            "--prompt",
            "code-review",
            "--dry-run",
        ],
    )

    assert result.exit_code == 0, result.output
    assert resolved == [toolkit_root()]
    _assert_two_roots(calls, target)
    _assert_no_run_state(target)


# --------------------------------------------------------------------------- #
# `config show` — six values with provenance (EXTRACTION.md §3.3/§3.4)
# --------------------------------------------------------------------------- #

CONFIG_KEYS = {
    "toolkit_root",
    "version",
    "target_root",
    "workspace_root",
    "state_root",
    "config_file",
    # E3.2: the resolved §3.4 config, one flat dotted-path mapping of ``{value, source}``.
    "config",
}

#: The six E1.6 root entries, kept intact by E3.2.
CONFIG_ROOT_KEYS = CONFIG_KEYS - {"config"}

#: The six ``github.labels`` names in the resolver's walk order: ``resolve_config`` visits
#: an open map in sorted name order, and ``config show`` prints the leaves in resolution
#: order, so the leaf tuple below is the real output order (asserted line-by-line).
CONFIG_LABEL_NAMES = (
    "approve-fix",
    "could-fix",
    "decision-pending",
    "must-fix",
    "review-follow-up",
    "should-fix",
)

#: Every §3.4 leaf resolved by ``resolve_config`` for a repo with no config file:
#: ``max_revisions`` (E3.2), the eight ``repo:``/``paths:`` values (E3.4), E4.6's unset
#: override directory, and E6.1's frozen ``github.markers``/``github.labels`` values. Only
#: the declared-only leaves are *unset* now.
CONFIG_LEAF_PATHS = (
    "schema_version",
    "requires_toolkit",
    "max_revisions",
    # 07-C8.3 (docs/specs/08-decisions.md §17 Z80): a resolved boolean, so it is a leaf of
    # `aidw config show` and of `config_hash` like `max_revisions`.
    "require_preflight",
    "repo.base_branch",
    "repo.branch_pattern",
    "paths.roadmap_dir",
    "paths.roadmap_glob",
    "paths.implementation_results_dir",
    "paths.build_results_template",
    "paths.architecture_dir",
    "paths.agent_configs_dir",
    "paths.specs_dir",
    "github.markers.parent",
    "github.markers.child",
    "github.markers.summary",
    *(
        f"github.labels.{name}.{key}"
        for name in CONFIG_LABEL_NAMES
        for key in ("color", "description")
    ),
)

#: E3.4's eight §3.4 defaults (D17/R7) and E6.1's frozen D5 GitHub literals, spelled out
#: literally (never read from the module) so a changed default fails here, at the operator's
#: debug surface, and not only in the resolver's own tests.
CONFIG_DEFAULT_LEAVES = {
    "repo.base_branch": "main",
    "repo.branch_pattern": "{phase}-{task}",
    "paths.roadmap_dir": "docs/tasks",
    "paths.roadmap_glob": "[0-9]* - *.md",
    "paths.implementation_results_dir": "docs/implementation-results",
    "paths.build_results_template": "docs/implementation-results/TEMPLATE.md",
    "paths.architecture_dir": "docs/architecture",
    "github.markers.parent": "<!-- mythical-forge-review-followups: pr={pr_url} -->",
    "github.markers.child": (
        "<!-- mythical-forge-review-follow-up: pr={pr_url} finding={finding_id} -->"
    ),
    "github.markers.summary": (
        "<!-- mythical-forge-review-followups-summary: pr={pr_url} -->"
    ),
    "github.labels.approve-fix.color": "B8D64A",
    "github.labels.approve-fix.description": "Human-approved review follow-up fix",
    "github.labels.could-fix.color": "FBCA04",
    "github.labels.could-fix.description": (
        "Limited review improvement or simplification"
    ),
    "github.labels.decision-pending.color": "EDEDED",
    "github.labels.decision-pending.description": (
        "Human decision required before implementation"
    ),
    "github.labels.must-fix.color": "B60205",
    "github.labels.must-fix.description": "Blocking review finding",
    "github.labels.review-follow-up.color": "5319E7",
    "github.labels.review-follow-up.description": (
        "Review-generated task or parent issue"
    ),
    "github.labels.should-fix.color": "D93F0B",
    "github.labels.should-fix.description": (
        "Non-blocking but recommended finding"
    ),
}

#: The leaves with **no** toolkit default: ``schema_version``/``requires_toolkit`` are
#: declared-only (E3.1/E3.3) and E4.6's override directory has none on purpose. In a
#: no-config repo they are the only leaves ``config show`` prints as ``unset``.
CONFIG_UNSET_LEAVES = (
    "schema_version",
    "requires_toolkit",
    # E4.6: the global agent-config override dir is unset, not defaulted.
    "paths.agent_configs_dir",
    # G1.3: the optional spec directory is unset, not defaulted.
    "paths.specs_dir",
)


def _config_lines(stdout: str) -> list[str]:
    """The non-empty human-mode lines, each ``label: value (source)``."""
    return [line for line in stdout.splitlines() if line.strip()]


def _line_source(line: str) -> str:
    """Extract the trailing ``(source)`` from a human-mode line."""
    _head, sep, tail = line.rpartition(" (")
    assert sep, f"line has no source suffix: {line!r}"
    assert tail.endswith(")"), line
    return tail[:-1]


def _expected_state(repo: Path) -> Path:
    return WorkspacePaths.resolve(TargetRepo.resolve(repo)).state_root


def _config_show_json(*args: str):
    return runner.invoke(app, [*args, "config", "show", "--json"])


def test_config_show_resolves_target_and_workspace_once(
    tmp_path: Path, monkeypatch
) -> None:
    """The command consumes the three roots threaded by ``_roots``."""
    from aidw import cli

    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)

    real_target_resolve = cli.TargetRepo.resolve
    real_workspace_resolve = cli.WorkspacePaths.resolve
    target_calls = 0
    workspace_calls = 0

    def target_resolve(cls, *args, **kwargs):
        nonlocal target_calls
        target_calls += 1
        return real_target_resolve(*args, **kwargs)

    def workspace_resolve(cls, *args, **kwargs):
        nonlocal workspace_calls
        workspace_calls += 1
        return real_workspace_resolve(*args, **kwargs)

    monkeypatch.setattr(cli.TargetRepo, "resolve", classmethod(target_resolve))
    monkeypatch.setattr(cli.WorkspacePaths, "resolve", classmethod(workspace_resolve))

    result = _config_show_json()

    assert result.exit_code == 0, result.output
    assert target_calls == 1
    assert workspace_calls == 1


def test_config_show_human_single_checkout(tmp_path: Path, monkeypatch) -> None:
    """The six root lines, then one line per resolved leaf (dotted path, source)."""
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)

    result = runner.invoke(app, ["config", "show"])

    assert result.exit_code == 0, result.output
    lines = _config_lines(result.stdout)
    # Six root entries + one line per §3.4 leaf; no YAML nesting, no per-stage entries.
    assert len(lines) == 6 + len(CONFIG_LEAF_PATHS)
    root_lines, leaf_lines = lines[:6], lines[6:]
    # Exactly the six pinned root source strings, no display-label wording pinned.
    assert sorted(_line_source(line) for line in root_lines) == [
        "cwd",
        "defaults",
        "package",
        "package",
        "workspace",
        "workspace",
    ]
    assert f"{ToolkitPaths.resolve().root} (package)" in result.stdout
    assert f"{__version__} (package)" in result.stdout
    assert f"{tmp_path.resolve()} (cwd)" in result.stdout
    assert f"{tmp_path.resolve()} (workspace)" in result.stdout
    assert f"{_expected_state(tmp_path)} (workspace)" in result.stdout

    defaults_line = [
        line for line in root_lines if _line_source(line) == "defaults"
    ]
    assert len(defaults_line) == 1
    assert "none" in defaults_line[0]

    # The leaf section is the same order and the same set as the JSON section.
    assert [line.split(":", 1)[0] for line in leaf_lines] == list(CONFIG_LEAF_PATHS)
    by_path = {line.split(":", 1)[0]: line for line in leaf_lines}
    assert by_path["max_revisions"] == "max_revisions: 3 (default)"
    # 07-C8.3: a resolved boolean with a toolkit default — `false`, not `unset`.
    assert by_path["require_preflight"] == "require_preflight: False (default)"
    # E3.4: a no-config repo reports the Mythical Forge layout as ``default``.
    for path, value in CONFIG_DEFAULT_LEAVES.items():
        assert by_path[path] == f"{path}: {value} (default)", path
    # Only the declared-only leaves print ``unset`` with no source.
    for path in CONFIG_UNSET_LEAVES:
        assert by_path[path] == f"{path}: unset", path
    assert set(CONFIG_DEFAULT_LEAVES) | set(CONFIG_UNSET_LEAVES) | {
        "max_revisions",
        "require_preflight",
    } == set(CONFIG_LEAF_PATHS)


def test_config_show_json_single_checkout(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)

    result = _config_show_json()

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert set(payload) == CONFIG_KEYS
    for key in CONFIG_ROOT_KEYS:
        assert set(payload[key]) == {"value", "source"}
    # The ``config`` section is the flat dotted-path dump, not a nested §3.4 shape.
    assert list(payload["config"]) == list(CONFIG_LEAF_PATHS)
    assert payload["config"]["max_revisions"] == {"value": 3, "source": "default"}
    # 07-C8.3: the opt-in rung's toolkit default, resolved rather than unset.
    assert payload["config"]["require_preflight"] == {
        "value": False,
        "source": "default",
    }
    # E3.4: the eight §3.4 leaves resolve as ``default`` with the Mythical Forge values.
    for path, value in CONFIG_DEFAULT_LEAVES.items():
        assert payload["config"][path] == {"value": value, "source": "default"}, path
    for path in CONFIG_UNSET_LEAVES:
        # Unset: value null and *no* ``source`` key at all.
        assert payload["config"][path] == {"value": None}, path

    assert payload["toolkit_root"] == {
        "value": str(ToolkitPaths.resolve().root),
        "source": "package",
    }
    assert payload["version"] == {"value": __version__, "source": "package"}
    assert payload["target_root"] == {
        "value": str(tmp_path.resolve()),
        "source": "cwd",
    }
    assert payload["workspace_root"] == {
        "value": str(tmp_path.resolve()),
        "source": "workspace",
    }
    assert payload["state_root"] == {
        "value": str(_expected_state(tmp_path)),
        "source": "workspace",
    }
    assert payload["config_file"] == {"value": None, "source": "defaults"}


def test_config_show_detects_the_target_config_file(tmp_path: Path, monkeypatch) -> None:
    """A regular ``<target>/aidw/config.yaml`` becomes a resolved path, not parsed."""
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)
    config_path = tmp_path / "aidw" / "config.yaml"
    config_path.parent.mkdir()
    config_path.write_text("schema_version: 1\n", encoding="utf-8")

    result = _config_show_json()

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["config_file"] == {
        "value": str(config_path.resolve()),
        "source": "target repo",
    }


def test_config_show_dumps_a_declared_config_by_dotted_path(
    tmp_path: Path, monkeypatch
) -> None:
    """The ``config`` section is one flat mapping: ``config`` provenance per declared leaf,
    a whole-list entry at ``workflows.<name>.stages``, and ``unset`` elsewhere."""
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)
    config_path = tmp_path / "aidw" / "config.yaml"
    config_path.parent.mkdir()
    config_path.write_text(
        "schema_version: 1\n"
        "repo:\n"
        "  base_branch: trunk\n"
        "workflows:\n"
        "  prompt:\n"
        "    stages:\n"
        "      - id: author\n"
        "      - id: review\n"
        "github:\n"
        "  labels:\n"
        "    must-fix: {color: \"B60205\", description: Blocking}\n",
        encoding="utf-8",
    )

    result = _config_show_json()

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["config_file"] == {
        "value": str(config_path.resolve()),
        "source": "target repo",
    }
    config = payload["config"]
    assert config["schema_version"] == {"value": 1, "source": "config"}
    assert config["repo.base_branch"] == {"value": "trunk", "source": "config"}
    # A list carries provenance only at its own path: no ``stages[0]``-style entries.
    assert config["workflows.prompt.stages"] == {
        "value": [{"id": "author"}, {"id": "review"}],
        "source": "config",
    }
    assert not any(path.startswith("workflows.prompt.stages[") for path in config)
    assert "workflows.prompt.parallel_groups" not in config
    assert config["github.labels.must-fix.color"] == {
        "value": "B60205",
        "source": "config",
    }
    # E3.4: an undeclared sibling resolves its own §3.4 default, independently.
    assert config["paths.roadmap_dir"] == {"value": "docs/tasks", "source": "default"}
    assert config["repo.branch_pattern"] == {
        "value": "{phase}-{task}",
        "source": "default",
    }
    # ...and the E3.2 budget still resolves as ``default``, E6.1's markers resolve their
    # frozen defaults, while the declared-only pin stays unset.
    assert config["max_revisions"] == {"value": 3, "source": "default"}
    assert config["requires_toolkit"] == {"value": None}
    assert config["github.markers.parent"] == {
        "value": "<!-- mythical-forge-review-followups: pr={pr_url} -->",
        "source": "default",
    }
    # The declared label's fields are ``config``; every other label (and the three markers)
    # resolve the seeded defaults, per leaf.
    assert config["github.labels.must-fix.description"] == {
        "value": "Blocking",
        "source": "config",
    }
    assert config["github.labels.should-fix.color"] == {
        "value": "D93F0B",
        "source": "default",
    }


def test_config_show_human_renders_declared_and_unset_leaves(
    tmp_path: Path, monkeypatch
) -> None:
    """Human mode appends ``dotted-path: value (source)`` lines, with list values as JSON."""
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)
    config_path = tmp_path / "aidw" / "config.yaml"
    config_path.parent.mkdir()
    config_path.write_text(
        "schema_version: 1\n"
        "repo:\n"
        "  base_branch: trunk\n"
        "workflows:\n"
        "  prompt:\n"
        "    stages:\n"
        "      - id: author\n",
        encoding="utf-8",
    )

    result = runner.invoke(app, ["config", "show"])

    assert result.exit_code == 0, result.output
    lines = _config_lines(result.stdout)
    assert "repo.base_branch: trunk (config)" in lines
    assert 'workflows.prompt.stages: [{"id": "author"}] (config)' in lines
    assert "max_revisions: 3 (default)" in lines
    # E3.4: the undeclared base-branch sibling and the ``paths:`` block are defaults.
    assert "repo.branch_pattern: {phase}-{task} (default)" in lines
    assert "paths.roadmap_dir: docs/tasks (default)" in lines
    assert (
        "paths.build_results_template: "
        "docs/implementation-results/TEMPLATE.md (default)" in lines
    )
    # The still-unseeded leaves (E3.3's optional pin, E4.6's override dir) print ``unset``.
    assert "requires_toolkit: unset" in lines
    assert "paths.agent_configs_dir: unset" in lines
    # E6.1: the frozen D5 markers/labels now resolve ``default`` and render inline.
    assert (
        "github.markers.parent: <!-- mythical-forge-review-followups: pr={pr_url} --> "
        "(default)" in lines
    )
    assert "github.labels.must-fix.color: B60205 (default)" in lines
    assert (
        "github.labels.approve-fix.description: Human-approved review follow-up fix "
        "(default)" in lines
    )
    assert f"config file: {config_path.resolve()} (target repo)" in lines


def test_config_show_override_provenance_is_not_reachable_here(
    tmp_path: Path, monkeypatch
) -> None:
    """``config show`` takes no override flag (§3.3): no leaf reports ``override``."""
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)

    result = _config_show_json()

    assert result.exit_code == 0, result.output
    sources = {
        entry.get("source") for entry in json.loads(result.stdout)["config"].values()
    }
    assert sources == {"default", None}


def test_config_show_does_not_refuse_an_incompatible_config(
    tmp_path: Path, monkeypatch
) -> None:
    """Requirement 5 / E3.3: ``config show`` stays display-only, even when incompatible.

    The refusal belongs to the workflow preflight (§3.11 "refuses to run"); this command
    is the inspection aid that shows *why* a workflow refuses, so it exits 0 and reports
    the resolved ``schema_version``/``requires_toolkit`` with ``config`` provenance. A
    compatibility check wrongly added here fails this test.
    """
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)
    config_path = tmp_path / "aidw" / "config.yaml"
    config_path.parent.mkdir()
    config_path.write_text(
        'schema_version: 2\nrequires_toolkit: ">=99.0.0"\n', encoding="utf-8"
    )

    result = _config_show_json()

    assert result.exit_code == 0, result.output
    # The single-checkout state-root warning is unrelated; no compatibility refusal.
    assert "error: config.yaml:" not in result.stderr
    config = json.loads(result.stdout)["config"]
    assert config["schema_version"] == {"value": 2, "source": "config"}
    assert config["requires_toolkit"] == {"value": ">=99.0.0", "source": "config"}


def test_config_show_refuses_v1_chains_at_the_loader_boundary(
    tmp_path: Path, monkeypatch
) -> None:
    """C2.2: ``config show`` surfaces the loader gate, not an unknown-key fallback."""
    _target_cwd(tmp_path, monkeypatch)
    _init_repo(tmp_path)
    _write_target_config(tmp_path, "schema_version: 1\nchains:\n")

    result = _config_show_json()

    assert result.exit_code == EXIT_STAGE_FAILURE
    assert result.stdout == ""
    assert "chains" in result.stderr
    assert "1" in result.stderr and "2" in result.stderr
    assert "unknown key `chains`" not in result.stderr


def test_config_show_config_file_directory_fails_closed(tmp_path: Path, monkeypatch) -> None:
    """E3.2 flips E1.6's ``none``: a directory passes ``exists()`` but cannot be read.

    The loader's ``read_text`` raises ``OSError``, which is an ERROR issue — a broken
    config is refused, never silently resolved to defaults.
    """
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)
    (tmp_path / "aidw" / "config.yaml").mkdir(parents=True)

    result = _config_show_json()

    assert result.exit_code == EXIT_STAGE_FAILURE
    assert result.stdout == ""  # all-or-nothing: no resolved output at all
    assert "cannot read/parse config" in result.stderr


def test_config_show_unparseable_yaml_fails_closed(tmp_path: Path, monkeypatch) -> None:
    """E3.2 flips E1.6's "detect but never parse": a broken YAML file refuses."""
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)
    config_path = tmp_path / "aidw" / "config.yaml"
    config_path.parent.mkdir()
    config_path.write_text("{{ not yaml: [", encoding="utf-8")

    result = _config_show_json()

    assert result.exit_code == EXIT_STAGE_FAILURE
    assert result.stdout == ""
    assert "cannot read/parse config" in result.stderr


def test_config_show_unknown_key_fails_closed_human_keeps_root_lines(
    tmp_path: Path, monkeypatch
) -> None:
    """A validated-but-invalid config refuses; human mode keeps the two E1.6 lines."""
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)
    config_path = tmp_path / "aidw" / "config.yaml"
    config_path.parent.mkdir()
    config_path.write_text("schema_version: 1\nreop:\n  base_branch: main\n", encoding="utf-8")

    result = runner.invoke(app, ["config", "show"])

    assert result.exit_code == EXIT_STAGE_FAILURE
    assert "unknown key `reop`" in result.stderr
    # The two no-repo root lines precede the refusal; nothing else is printed.
    assert result.stdout.splitlines() == [
        f"toolkit root: {ToolkitPaths.resolve().root} (package)",
        f"version: {__version__} (package)",
    ]


def test_config_show_broken_config_symlink_uses_defaults(
    tmp_path: Path, monkeypatch
) -> None:
    """A broken config symlink is invisible to the loader's ``exists()``: absent.

    Same outcome E1.6's ``is_file()`` detection gave (``null``/``defaults``, exit 0); only
    the mechanism changed, so no fail-closed refusal applies here.
    """
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)
    config_path = tmp_path / "aidw" / "config.yaml"
    config_path.parent.mkdir()
    config_path.symlink_to(tmp_path / "missing-config.yaml")

    result = _config_show_json()

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["config_file"] == {
        "value": None,
        "source": "defaults",
    }


def test_config_show_target_provenance(tmp_path: Path, monkeypatch) -> None:
    """``--repo`` > ``$AIDW_REPO`` > cwd, labelled with the actual winner."""
    flag_repo = tmp_path / "flag"
    env_repo = tmp_path / "env"
    cwd_repo = tmp_path / "cwd"
    _init_repo(flag_repo)
    _init_repo(env_repo)
    _init_repo(cwd_repo)
    monkeypatch.chdir(cwd_repo)
    monkeypatch.setenv("AIDW_REPO", str(env_repo))

    flagged = _config_show_json("--repo", str(flag_repo))
    assert flagged.exit_code == 0, flagged.output
    assert json.loads(flagged.stdout)["target_root"] == {
        "value": str(flag_repo.resolve()),
        "source": "--repo",
    }

    env_only = _config_show_json()
    assert env_only.exit_code == 0, env_only.output
    assert json.loads(env_only.stdout)["target_root"] == {
        "value": str(env_repo.resolve()),
        "source": "AIDW_REPO",
    }

    monkeypatch.delenv("AIDW_REPO")
    from_cwd = _config_show_json()
    assert from_cwd.exit_code == 0, from_cwd.output
    assert json.loads(from_cwd.stdout)["target_root"] == {
        "value": str(cwd_repo.resolve()),
        "source": "cwd",
    }


def test_config_show_whitespace_aidw_repo_falls_to_cwd(
    tmp_path: Path, monkeypatch
) -> None:
    """A blank ``AIDW_REPO`` is normalised to unset by the shared helper."""
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)
    monkeypatch.setenv("AIDW_REPO", "   ")

    result = _config_show_json()

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["target_root"] == {
        "value": str(tmp_path.resolve()),
        "source": "cwd",
    }


def test_config_show_state_provenance_env(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)
    env_dir = tmp_path / "env-state"
    monkeypatch.setenv("AIDW_STATE_DIR", str(env_dir))

    result = _config_show_json()

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["state_root"] == {
        "value": str(_expected_state(tmp_path)),
        "source": "AIDW_STATE_DIR",
    }


def test_config_show_state_provenance_whitespace_env(
    tmp_path: Path, monkeypatch
) -> None:
    """Unlike ``AIDW_REPO``, a whitespace ``AIDW_STATE_DIR`` is *set* (§3.10 bare truthiness)."""
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)
    monkeypatch.setenv("AIDW_STATE_DIR", "   ")

    result = _config_show_json()

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["state_root"]["source"] == "AIDW_STATE_DIR"
    assert Path(payload["state_root"]["value"]).parent == Path("   ").resolve()


def test_config_show_state_provenance_home(tmp_path: Path, monkeypatch) -> None:
    """An unwritable workspace root falls through to the ``home`` tier label."""
    workspace = tmp_path / "ws"
    _init_repo(workspace)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(workspace)

    original_mode = workspace.stat().st_mode
    try:
        workspace.chmod(0o500)
        result = _config_show_json()
    finally:
        workspace.chmod(original_mode)

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["state_root"] == {
        "value": str(home.resolve() / ".aidw" / "state" / workspace.name),
        "source": "home",
    }


def test_config_show_wrong_target_refuses_human(tmp_path: Path, monkeypatch) -> None:
    """Human mode prints toolkit + version first, then refuses with the path."""
    monkeypatch.delenv("AIDW_REPO", raising=False)
    bad = tmp_path / "not-a-repo"
    bad.mkdir()

    result = runner.invoke(app, ["--repo", str(bad), "config", "show"])

    assert result.exit_code == EXIT_REFUSED
    assert str(bad.resolve()) in result.stderr
    assert "Traceback" not in result.output
    assert f"{ToolkitPaths.resolve().root} (package)" in result.stdout
    assert f"{__version__} (package)" in result.stdout


def test_config_show_bare_target_refuses(tmp_path: Path) -> None:
    bare = tmp_path / "bare.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)

    result = runner.invoke(app, ["--repo", str(bare), "config", "show"])

    assert result.exit_code == EXIT_REFUSED
    assert "bare repository" in result.stderr
    assert str(bare.resolve()) in result.stderr


def test_config_show_wrong_target_json_leaves_stdout_empty(tmp_path: Path) -> None:
    """``--json`` is all-or-nothing: no partial JSON, no human lines."""
    bad = tmp_path / "not-a-repo"
    bad.mkdir()

    result = runner.invoke(app, ["--repo", str(bad), "config", "show", "--json"])

    assert result.exit_code == EXIT_REFUSED
    assert result.stdout == ""
    assert str(bad.resolve()) in result.stderr


def test_config_unknown_action_beats_a_bad_target(tmp_path: Path) -> None:
    """Action validation runs before ``_roots()``: usage error wins over refusal."""
    bad = tmp_path / "not-a-repo"
    bad.mkdir()

    result = runner.invoke(app, ["--repo", str(bad), "config", "bogus"])

    assert result.exit_code == EXIT_USAGE
    assert result.stdout == ""
    assert "unknown action" in result.stderr
    assert str(bad.resolve()) not in result.stderr


def test_config_show_writes_no_state_dir(tmp_path: Path, monkeypatch) -> None:
    """Resolution is read-only: it must not create the state root (R8)."""
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    _init_repo(tmp_path)

    result = _config_show_json()

    assert result.exit_code == 0, result.output
    assert not (tmp_path / ".aidw").exists()


# --------------------------------------------------------------------------- #
# E5.2: `aidw tasks` reads the configured roadmap location (D15/D17)
# --------------------------------------------------------------------------- #
#
# The roadmap's directory and filename pattern are target-repo configuration, so `tasks`
# must list whatever `paths.roadmap_dir` + `paths.roadmap_glob` resolve to — with no
# parser change and no `docs/tasks` present — and must fail closed on a broken config
# (E3.2/E3.3: a broken config is never silently resolved to defaults).


def _write_roadmap(path: Path, names: dict[str, str]) -> Path:
    """Write ``{filename: body}`` into ``path`` (created) and return it."""
    path.mkdir(parents=True, exist_ok=True)
    for name, body in names.items():
        (path / name).write_text(body, encoding="utf-8")
    return path


def _write_target_config(repo: Path, text: str) -> Path:
    config_path = repo / "aidw" / "config.yaml"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(text, encoding="utf-8")
    return config_path


def _target_cwd(tmp_path: Path, monkeypatch) -> None:
    """Make ``tmp_path`` the resolved target with no leftover env override."""
    monkeypatch.delenv("AIDW_REPO", raising=False)
    monkeypatch.delenv("AIDW_STATE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)


def test_tasks_reads_the_configured_roadmap_dir_and_glob(
    tmp_path: Path, monkeypatch
) -> None:
    """A non-default ``roadmap_dir`` + ``roadmap_glob`` drive the listing, config only.

    The repo has no ``docs/tasks`` at all, and the configured glob excludes the second
    phase file, so neither a hardcoded directory nor an ignored glob can pass.
    """
    _target_cwd(tmp_path, monkeypatch)
    _init_repo(tmp_path)
    _write_roadmap(
        tmp_path / "plans",
        {
            "03 - Test Phase.md": ROADMAP_FIXTURE,
            "10 - Later Phase.md": (
                "# Phase 10: Later Phase\n\n## Epic E4: Later\n\n"
                "- [ ] **E4.9. Later task** text.\n  - Done when: later.\n"
            ),
        },
    )
    _write_target_config(
        tmp_path,
        "schema_version: 1\n"
        "paths:\n"
        "  roadmap_dir: plans\n"
        '  roadmap_glob: "0[0-9] - *.md"\n',
    )

    result = runner.invoke(app, ["tasks"])

    assert result.exit_code == 0, result.output
    assert "E4.1" in result.stdout
    assert "Implement Total Defense" in result.stdout
    # `0[0-9] - *.md` selects the `03` file only: the glob, not just the directory, is read.
    assert "10 - Later Phase.md" not in result.stdout
    assert "E4.9" not in result.stdout
    assert not (tmp_path / "docs" / "tasks").exists()


def test_tasks_absolute_roadmap_dir_wins(tmp_path: Path, monkeypatch) -> None:
    """``repo.root / value``: an absolute ``roadmap_dir`` wins (pathlib, §3.4's rule)."""
    repo = tmp_path / "repo"
    _init_repo(repo)
    _target_cwd(repo, monkeypatch)
    elsewhere = _write_roadmap(
        tmp_path / "elsewhere", {"07 - Absolute.md": ROADMAP_FIXTURE}
    )
    _write_target_config(
        repo,
        "schema_version: 1\n"
        "paths:\n"
        f"  roadmap_dir: {json.dumps(str(elsewhere))}\n",
    )

    result = runner.invoke(app, ["tasks"])

    assert result.exit_code == 0, result.output
    # The phase comes from the filename in the absolute directory, not from the heading.
    assert "07" in result.stdout
    assert "E4.1" in result.stdout
    # Nothing was read from the repo itself: the absolute dir is the roadmap.
    assert not (repo / "elsewhere").exists()
    assert not (repo / "docs" / "tasks").exists()


def test_tasks_default_roadmap_dir_still_lists_with_no_config(
    tmp_path: Path, monkeypatch
) -> None:
    """The D17 default (``docs/tasks`` + ``[0-9]* - *.md``) needs no config file."""
    _target_cwd(tmp_path, monkeypatch)
    _init_repo(tmp_path)
    _write_roadmap(tmp_path / "docs" / "tasks", {"03 - Test Phase.md": ROADMAP_FIXTURE})

    result = runner.invoke(app, ["tasks"])

    assert result.exit_code == 0, result.output
    assert "Implement Total Defense" in result.stdout
    assert not (tmp_path / "aidw").exists()


def test_tasks_refuses_v1_chains_before_listing_the_roadmap(
    tmp_path: Path, monkeypatch
) -> None:
    """C2.2: ``tasks`` uses the same loader refusal as ``config show`` and workflows."""
    _target_cwd(tmp_path, monkeypatch)
    _init_repo(tmp_path)
    _write_roadmap(tmp_path / "docs" / "tasks", {"03 - Test Phase.md": ROADMAP_FIXTURE})
    _write_target_config(tmp_path, "schema_version: 1\nchains:\n")

    result = runner.invoke(app, ["tasks"])

    assert result.exit_code == EXIT_STAGE_FAILURE
    assert result.stdout == ""
    assert "chains" in result.stderr
    assert "1" in result.stderr and "2" in result.stderr
    assert "Implement Total Defense" not in result.stderr
    assert "unknown key `chains`" not in result.stderr


def test_tasks_malformed_config_fails_closed(tmp_path: Path, monkeypatch) -> None:
    """A broken config refuses (stderr + EXIT_STAGE_FAILURE) instead of listing anything.

    The roadmap itself is present and parseable, so a command that resolved the config
    leniently would print a listing here; it must not.
    """
    _target_cwd(tmp_path, monkeypatch)
    _init_repo(tmp_path)
    _write_roadmap(tmp_path / "docs" / "tasks", {"03 - Test Phase.md": ROADMAP_FIXTURE})
    _write_target_config(tmp_path, "{{ not yaml: [")

    result = runner.invoke(app, ["tasks"])

    assert result.exit_code == EXIT_STAGE_FAILURE
    assert result.stdout == ""
    assert "cannot read/parse config" in result.stderr
    assert "Implement Total Defense" not in result.stderr


@pytest.mark.parametrize(
    ("glob", "expected"),
    [
        pytest.param("", "must be a non-empty glob pattern", id="empty"),
        pytest.param("/etc/*.md", "must be a relative glob pattern", id="absolute"),
    ],
)
def test_tasks_degenerate_roadmap_glob_fails_closed(
    tmp_path: Path, monkeypatch, glob: str, expected: str
) -> None:
    """A degenerate ``paths.roadmap_glob`` refuses like any broken config (PR #97 F1).

    Pre-fix the value reached ``tasks_dir.glob`` unguarded, so the command
    traceback'd (``ValueError``/``NotImplementedError`` on Python 3.13+) instead of
    the documented stderr + ``EXIT_STAGE_FAILURE`` refusal (E3.2/E3.3).
    """
    _target_cwd(tmp_path, monkeypatch)
    _init_repo(tmp_path)
    _write_roadmap(tmp_path / "docs" / "tasks", {"03 - Test Phase.md": ROADMAP_FIXTURE})
    _write_target_config(
        tmp_path,
        "schema_version: 1\npaths:\n  roadmap_dir: docs/tasks\n"
        f"  roadmap_glob: {json.dumps(glob)}\n",
    )

    result = runner.invoke(app, ["tasks"])

    assert result.exit_code == EXIT_STAGE_FAILURE
    # A clean refusal, never the pre-fix crash out of `load_tasks`.
    assert not isinstance(result.exception, (ValueError, NotImplementedError)), (
        result.exception
    )
    assert result.stdout == ""
    assert "paths.roadmap_glob" in result.stderr
    assert expected in result.stderr
    assert "Implement Total Defense" not in result.stderr


def test_tasks_does_not_validate_the_other_read_paths(
    tmp_path: Path, monkeypatch
) -> None:
    """`tasks` needs only the roadmap: it must not run the E3.7 read-path preflight.

    A roadmap-only repo (no task-prompts/results/template) is exactly what an inspection
    command must still be able to list; `validate_paths` here would refuse it.
    """
    _target_cwd(tmp_path, monkeypatch)
    _init_repo(tmp_path)
    _write_roadmap(tmp_path / "docs" / "tasks", {"03 - Test Phase.md": ROADMAP_FIXTURE})

    result = runner.invoke(app, ["tasks"])

    assert result.exit_code == 0, result.output
    assert "E4.1" in result.stdout
    assert not (tmp_path / "docs" / "task-prompts").exists()
    assert not (tmp_path / "docs" / "implementation-results").exists()


# --------------------------------------------------------------------------- #
# E5.3: `aidw tasks --validate` reports malformed entries (roadmap-format.md §10)
# --------------------------------------------------------------------------- #
#
# One malformed entry per rule, with hand-counted lines: `E4.1` (line 3) is before the
# first `## Epic`, `E4.2` is defined twice (lines 8 and 11, so the later one is the issue),
# and `E4.3` (line 14) has no `Done when`. `E4.4` is the clean control under the epic.
MALFORMED_ROADMAP = """# Phase 3: Test Phase

- [ ] **E4.1. Entry outside an epic** text.
  - Done when: outside an epic is reported.

## Epic E4: Defensive Combat

- [ ] **E4.2. Duplicate definition** text.
  - Done when: the duplicate is reported.

- [ ] **E4.2. Duplicate again** text.
  - Done when: the duplicate is reported.

- [ ] **E4.3. No Done when** text.
- [ ] **E4.4. Clean control** text.
  - Done when: the clean entry is quiet.
"""


#: Same task id (`E4.1`) in another phase file — legal, so `--validate` must stay silent.
OTHER_PHASE_ISSUE = """# Phase 7: Zero Phase

## Epic E7: Zero

- [ ] **E7.1. Missing acceptance** text.
  - Notes: no Done when here.
"""


def _init_repo_with_roadmap(path: Path, body: str) -> Path:
    """A temp git repo carrying ``body`` as its only roadmap file (``03 - Test Phase.md``)."""
    _init_repo_with_task(path)
    (path / "docs" / "tasks" / "03 - Test Phase.md").write_text(body, encoding="utf-8")
    return path


def _init_repo_without_roadmap(path: Path) -> Path:
    """A temp git repo with the read-paths but no roadmap directory at all."""
    _init_repo_with_task(path)
    shutil.rmtree(path / "docs" / "tasks")
    return path


def test_tasks_validate_reports_every_issue_on_stdout(
    tmp_path: Path, monkeypatch
) -> None:
    """Every malformation is printed as ``{file}:{line}: {rule} — {message}``, exit 2.

    The report goes to stdout (the `agents validate`/`prompts check` convention) and
    stderr stays empty; an early return after the first issue would fail this vector.
    ``AIDW_STATE_DIR`` is moved out of the tree so the §3.10 layout warning (which every
    in-tree state root gets) does not stand in for validation output on stderr.
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    repo = _init_repo_with_roadmap(tmp_path / "target", MALFORMED_ROADMAP)

    result = runner.invoke(app, ["--repo", str(repo), "tasks", "--validate"])

    assert result.exit_code == EXIT_USAGE, result.output
    assert result.stderr == ""
    lines = result.stdout.splitlines()
    assert len(lines) == 3, result.stdout
    assert lines[0].startswith("03 - Test Phase.md:3: entry outside an epic — "), lines[0]
    assert lines[1].startswith("03 - Test Phase.md:11: duplicate id — "), lines[1]
    # The duplicate names the earlier definition so the reader can go and fix it.
    assert "03 - Test Phase.md:8" in lines[1]
    assert lines[2].startswith("03 - Test Phase.md:14: missing Done when — "), lines[2]
    # The clean control entry (line 15) is not reported.
    assert ":15:" not in result.stdout


def test_tasks_validate_is_silent_and_zero_on_a_clean_roadmap(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    repo = _init_repo_with_roadmap(tmp_path / "target", ROADMAP_FIXTURE)

    result = runner.invoke(app, ["--repo", str(repo), "tasks", "--validate"])

    assert result.exit_code == 0, result.output
    assert result.stdout == ""
    assert result.stderr == ""


def test_tasks_validate_keeps_the_zero_entry_guard(tmp_path: Path) -> None:
    """No roadmap directory is not a clean pass: the existing stderr guard still refuses."""
    repo = _init_repo_without_roadmap(tmp_path / "target")

    result = runner.invoke(app, ["--repo", str(repo), "tasks", "--validate"])

    assert result.exit_code == EXIT_USAGE
    assert result.stdout == ""
    assert "no roadmap tasks found" in result.stderr


def test_tasks_validate_glob_selecting_nothing_keeps_the_zero_entry_guard(
    tmp_path: Path,
) -> None:
    """A glob with no matches is also zero entries — refused, never a silent clean pass."""
    repo = _init_repo_with_roadmap(tmp_path / "target", MALFORMED_ROADMAP)
    _write_target_config(
        repo, "schema_version: 1\npaths:\n  roadmap_glob: \"no-such-*.md\"\n"
    )

    result = runner.invoke(app, ["--repo", str(repo), "tasks", "--validate"])

    assert result.exit_code == EXIT_USAGE
    assert result.stdout == ""
    assert "no roadmap tasks found" in result.stderr


def test_tasks_validate_ignores_filters(tmp_path: Path, monkeypatch) -> None:
    """``--phase`` cannot narrow the report: an issue in another phase is still reported.

    The malformed entry is in the ``00`` file while the filter selects ``03``; a filtered
    validation would print nothing and exit 0, silently missing the issue.
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    repo = _init_repo_with_task(tmp_path / "target")
    _write_roadmap(
        repo / "docs" / "tasks",
        {
            "00 - Zero Phase.md": OTHER_PHASE_ISSUE,
            "03 - Test Phase.md": ROADMAP_FIXTURE,
        },
    )

    result = runner.invoke(
        app, ["--repo", str(repo), "tasks", "--validate", "--phase", "03"]
    )

    assert result.exit_code == EXIT_USAGE, result.output
    assert result.stderr == ""
    assert result.stdout.startswith("00 - Zero Phase.md:5: missing Done when — ")
    assert "03 - Test Phase.md" not in result.stdout


def test_tasks_without_validate_still_lists_a_malformed_roadmap(tmp_path: Path) -> None:
    """``--validate`` is additive: the existing listing path is unchanged (and exit 0)."""
    repo = _init_repo_with_roadmap(tmp_path / "target", MALFORMED_ROADMAP)

    result = runner.invoke(app, ["--repo", str(repo), "tasks"])

    assert result.exit_code == 0, result.output
    assert "E4.1" in result.stdout
    assert "E4.4" in result.stdout
    assert "missing Done when" not in result.stdout


def test_tasks_validate_fails_closed_on_a_broken_config(
    tmp_path: Path, monkeypatch
) -> None:
    """Validation uses the tasks command's config refusal, not silent defaults."""
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    repo = _init_repo_with_roadmap(tmp_path / "target", ROADMAP_FIXTURE)
    _write_target_config(repo, "{{ not yaml: [")

    result = runner.invoke(app, ["--repo", str(repo), "tasks", "--validate"])

    assert result.exit_code == EXIT_STAGE_FAILURE
    assert result.stdout == ""
    assert "cannot read/parse config" in result.stderr
    assert "no roadmap tasks found" not in result.stderr


# --------------------------------------------------------------------------- #
# `prompts check`/`list`: toolkit defaults vs resolved repo prompts (E7.5, §3.6)
# --------------------------------------------------------------------------- #


def _init_prompt_target(path: Path, overrides: dict[str, str] | None = None) -> Path:
    """A temp git repo, optionally carrying ``<path>/aidw/prompts/<rel>`` overrides."""
    _init_repo(path)
    for rel, text in (overrides or {}).items():
        target = path / "aidw" / "prompts" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return path


def test_prompts_check_is_self_hosted_green_and_reports_both_groups(
    tmp_path: Path, monkeypatch
) -> None:
    """From a repo with no ``aidw/prompts/``, every prompt is a toolkit default (§3.6).

    ``prompts check`` shares the ``agents validate``/``prompts check`` stdout report
    convention, so the two group headings and one provenance line per required prompt are
    the contract — plus exit 0, which is what the AGENTS.md gate invokes.
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    repo = _init_prompt_target(tmp_path / "target")

    result = runner.invoke(app, ["--repo", str(repo), "prompts", "check"])

    assert result.exit_code == 0, result.output
    assert result.stderr == ""
    assert result.stdout.startswith("prompts check — toolkit defaults (")
    assert "prompts check — resolved repo prompts (target: " in result.stdout
    assert str(repo.resolve()) in result.stdout
    for name in inventory.REQUIRED_PROMPTS:
        assert f"  {name} -> prompts/{name} (toolkit default)" in result.stdout
    assert "toolkit defaults: 0 error(s), 0 warning(s)" in result.stdout
    assert "resolved repo prompts: 0 error(s), 0 warning(s)" in result.stdout


def test_prompts_check_reports_a_target_shadow_as_a_resolved_repo_prompt(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    repo = _init_prompt_target(
        tmp_path / "target", {"code-review.md": "# repo review\n"}
    )

    result = runner.invoke(app, ["--repo", str(repo), "prompts", "check"])

    assert result.exit_code == 0, result.output
    assert (
        "  code-review.md -> aidw/prompts/code-review.md (repo override)"
        in result.stdout
    )
    # The shadow does not affect the other names' provenance.
    assert "  test.md -> prompts/test.md (toolkit default)" in result.stdout


def test_prompts_check_surfaces_a_foreign_reference_in_a_target_override(
    tmp_path: Path, monkeypatch
) -> None:
    """A target-side sentinel is a target-labelled ERROR and a non-zero exit."""
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    repo = _init_prompt_target(
        tmp_path / "target", {"notes.md": "see .pi/prompts/notes.md\n"}
    )

    result = runner.invoke(app, ["--repo", str(repo), "prompts", "check"])

    assert result.exit_code == EXIT_STAGE_FAILURE, result.output
    assert result.stderr == ""
    assert "aidw/prompts/notes.md" in result.stdout
    assert "target repo" in result.stdout
    # The group counts stay per-group: the defaults half is still clean.
    assert "toolkit defaults: 0 error(s), 0 warning(s)" in result.stdout
    assert "resolved repo prompts: 1 error(s), 0 warning(s)" in result.stdout


def test_prompts_check_reports_both_groups_when_the_target_halves_differ(
    tmp_path: Path, monkeypatch
) -> None:
    """A target-side error does not suppress the resolved provenance report."""
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    repo = _init_prompt_target(
        tmp_path / "target", {"code-review.md": "see .pi/prompts/x.md\n"}
    )

    result = runner.invoke(app, ["--repo", str(repo), "prompts", "check"])

    assert result.exit_code == EXIT_STAGE_FAILURE
    assert "resolved repo prompts" in result.stdout
    for name in inventory.REQUIRED_PROMPTS:
        assert f"  {name} -> " in result.stdout


def test_prompts_check_keeps_a_missing_default_and_target_error_in_separate_groups(
    tmp_path: Path, monkeypatch
) -> None:
    """A missing toolkit default and a target sentinel must both reach stdout."""
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    repo = _init_prompt_target(
        tmp_path / "target", {"code-review.md": "see .pi/prompts/notes.md\n"}
    )

    fake_toolkit = tmp_path / "toolkit"
    shutil.copytree(toolkit_root() / "prompts", fake_toolkit / "prompts")
    (fake_toolkit / "prompts" / "code-review.md").unlink()
    fake_paths = ToolkitPaths(
        root=fake_toolkit,
        prompts_dir=fake_toolkit / "prompts",
        agent_configs_dir=fake_toolkit / "agent-configs",
        agents_dir=fake_toolkit / "agents",
        scripts_dir=fake_toolkit / "prompts" / "scripts",
    )
    monkeypatch.setattr(
        ToolkitPaths, "resolve", classmethod(lambda cls: fake_paths)
    )

    result = runner.invoke(app, ["--repo", str(repo), "prompts", "check"])

    assert result.exit_code == EXIT_STAGE_FAILURE, result.output
    assert "toolkit defaults: 1 error(s), 0 warning(s)" in result.stdout
    assert "error: code-review.md: required prompt/script missing" in result.stdout
    assert "resolved repo prompts: 1 error(s), 0 warning(s)" in result.stdout
    assert "error: aidw/prompts/code-review.md:" in result.stdout


def test_prompts_list_prints_the_toolkit_and_the_target_override_trees(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    repo = _init_prompt_target(
        tmp_path / "target",
        {"code-review.md": "# repo review\n", "repo-only.md": "# repo extra\n"},
    )

    result = runner.invoke(app, ["--repo", str(repo), "prompts", "list"])

    assert result.exit_code == 0, result.output
    assert result.stderr == ""
    assert "toolkit defaults (" in result.stdout
    assert "  scripts/review-followup/review_followup.py" in result.stdout
    assert f"resolved repo prompts (target: {repo.resolve()}):" in result.stdout
    assert "  code-review.md -> aidw/prompts/code-review.md (repo override)" in result.stdout
    assert "  test.md -> prompts/test.md (toolkit default)" in result.stdout
    assert "repo overrides (" in result.stdout
    assert "  aidw/prompts/code-review.md (shadows a required prompt)" in result.stdout
    # A repo-added prompt file is listed too, marked as not shadowing anything.
    assert "  aidw/prompts/repo-only.md\n" in result.stdout


def test_prompts_list_marks_only_the_direct_shadow_child(
    tmp_path: Path, monkeypatch
) -> None:
    """A nested same-basename file never carries the shadow marker.

    `resolve_prompt` searches only the direct child ``<target>/aidw/prompts/<name>``
    (§3.6), so a nested ``extra/code-review.md`` is an ordinary repo-added file —
    printing the marker on it would disagree with what the stage runner runs
    (review follow-up #120).
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    repo = _init_prompt_target(
        tmp_path / "target",
        {
            "code-review.md": "# direct shadow\n",
            "extra/code-review.md": "# nested same-basename file\n",
        },
    )

    result = runner.invoke(app, ["--repo", str(repo), "prompts", "list"])

    assert result.exit_code == 0, result.output
    # The direct child shadows and is marked; the nested same-basename file is not.
    assert "  aidw/prompts/code-review.md (shadows a required prompt)\n" in result.stdout
    assert "  aidw/prompts/extra/code-review.md\n" in result.stdout
    assert "(shadows a required prompt)" not in result.stdout.split(
        "aidw/prompts/extra/code-review.md", 1
    )[1].splitlines()[0]


def test_prompts_list_without_target_overrides_says_so(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    repo = _init_prompt_target(tmp_path / "target")

    result = runner.invoke(app, ["--repo", str(repo), "prompts", "list"])

    assert result.exit_code == 0, result.output
    assert "repo overrides (" in result.stdout
    assert "  none" in result.stdout


def test_prompts_rejects_an_unknown_action_before_resolving_a_target() -> None:
    result = runner.invoke(app, ["prompts", "nonsense"])

    assert result.exit_code == EXIT_USAGE
    assert result.stdout == ""
    assert "unknown action: nonsense" in result.stderr


# --------------------------------------------------------------------------- #
# X3.2: `--help` must not admit the argument shapes that are rejected
# --------------------------------------------------------------------------- #
#
# Five reproducers, each a literal argv list, asserting the *text* the operator reads
# rather than a bare exit code (X3.2 req 1/2/4). The fifth is the id form's plan.

#: Every subcommand the CLI registers. Pinned so a new command cannot ship without the
#: `Global options` footnote (X3.2 req 1).
SUBCOMMANDS = (
    "version",
    "doctor",
    "preflight",
    "prompt",
    "implement",
    "review",
    "fix",
    "approve-followups",
    "run",
    "tasks",
    "worktree",
    "agents",
    "exec",
    "runs",
    "dashboard",
    "gate",
    "prompts",
    "config",
)

#: The four entries of docs/specs/06-configuration.md §14's `# global` block, in its order and spelling.
GLOBAL_OPTION_FORMS = (
    "--repo <path>",
    "--verbose",
    "--retry-transient/--no-retry-transient",
    "--progress/--no-progress",
)


@pytest.mark.parametrize("command", SUBCOMMANDS)
def test_every_subcommand_help_appends_the_global_options_block(command: str) -> None:
    """X3.2 req 1: the footnote mirrors docs/specs/06-configuration.md §14's `# global` block exactly."""
    help_text = _plain_help([command])

    assert "Global options" in help_text
    for form in GLOBAL_OPTION_FORMS:
        assert form in help_text, (command, form)


def test_reproducer_a_global_option_before_the_subcommand_is_accepted(
    tmp_path: Path,
) -> None:
    """Reproducer 1: `aidw --repo <dir> <cmd> …` is the supported placement."""
    target = _init_repo_with_task(tmp_path / "target")

    result = runner.invoke(app, ["--repo", str(target), "tasks", "--todo"])

    assert result.exit_code == 0, result.output
    assert "E4.1" in result.stdout


def test_reproducer_a_global_option_after_the_subcommand_names_the_correct_form(
    tmp_path: Path,
) -> None:
    """Reproducer 2: the error names `aidw --repo <dir> exec …`, not a bare No-such-option."""
    target = _init_repo_with_task(tmp_path / "target")

    result = runner.invoke(
        app,
        [
            "exec",
            "--repo",
            str(target),
            "--agent",
            "code-reviewer",
            "--prompt",
            "code-review",
            "--dry-run",
        ],
    )

    assert result.exit_code == EXIT_USAGE
    # The offending token is named, and the corrected invocation is spelled out.
    assert "No such option: --repo" in result.output
    assert "global option" in result.output
    assert (
        f"aidw --repo {target} exec --agent code-reviewer --prompt code-review "
        "--dry-run"
    ) in result.output
    # Nothing ran: no run state was created under the target.
    _assert_no_run_state(target)


@pytest.mark.parametrize(
    "option",
    [
        "--verbose",
        "--retry-transient",
        "--no-retry-transient",
        "--progress",
        "--no-progress",
    ],
)
def test_reproducer_every_global_spelling_after_the_subcommand_is_diagnosed(
    option: str,
) -> None:
    """X3.2 req 1: the four spellings, including the `--no-` forms, are all recognised."""
    result = runner.invoke(app, ["tasks", option])

    assert result.exit_code == EXIT_USAGE
    assert f"No such option: {option}" in result.output
    assert f"aidw {option} tasks" in result.output


def test_a_global_option_may_still_be_declared_by_a_subcommand_itself() -> None:
    """`exec` redeclares `--retry-transient`, so it is not a misplaced global option.

    A command's own option must never be diagnosed as a misplaced global one — the hint
    would be a false positive on a working invocation (X3.2 req 1).
    """
    result = runner.invoke(app, ["exec", "--retry-transient", "--help"])

    assert result.exit_code == 0, result.output
    assert "global option of design" not in result.output


def test_a_global_looking_token_after_a_passthrough_is_left_to_the_command() -> None:
    """`gate run … -- <command>` forwards its tail verbatim; `--` ends the CLI's parsing."""
    assert (
        misplaced_global_option(
            ["gate", "run", "suite", "--", "pytest", "--repo", "x"], {"gate": {}}
        )
        is None
    )


def test_a_declared_options_value_is_never_read_as_a_misplaced_flag() -> None:
    """`--label --verbose` gives `--label` the value `--verbose`; nothing is misplaced."""
    accepted = {"exec": {"--label": True, "--agent": True}}

    assert (
        misplaced_global_option(
            ["exec", "--label", "--verbose", "--agent", "a"], accepted
        )
        is None
    )
    # The same token in an option position is still diagnosed.
    message = misplaced_global_option(["exec", "--verbose", "--label", "x"], accepted)
    assert message is not None
    assert message.splitlines()[-1].strip() == "aidw --verbose exec --label x"


def test_reproducer_implement_accepts_the_id_form_and_plans_the_same_stages(
    tmp_path: Path,
) -> None:
    """Reproducer 3: `{phase} {epic} {task}` plans exactly what the path form plans.

    Both invocations derive the same canonical path and resolve it worktree-first, so the
    plan is byte-identical — including the `[succeeded] (planned)` line every workflow
    keeps (only `exec` renders `[planned]`, X3.2 req 4).
    """
    target = _init_repo_with_task(tmp_path / "target")
    prompt = target / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md"
    prompt.parent.mkdir(parents=True, exist_ok=True)
    prompt.write_text("# Implement E4.1\n", encoding="utf-8")

    by_id = runner.invoke(
        app, ["--repo", str(target), "implement", "03", "E4", "E4.1", "--dry-run"]
    )
    by_path = runner.invoke(
        app,
        [
            "--repo",
            str(target),
            "implement",
            "docs/implementation-results/03-E4.1/03-E4.1-prompt.md",
            "--dry-run",
        ],
    )

    assert by_id.exit_code == 0, by_id.output
    assert by_id.exit_code == by_path.exit_code
    assert by_id.stdout == by_path.stdout
    assert "docs/implementation-results/03-E4.1/03-E4.1-prompt.md" in by_id.stdout
    assert "[succeeded] (planned)" in by_id.stdout
    _assert_no_run_state(target)


def test_implement_refuses_a_positional_shape_it_cannot_read() -> None:
    """Two positionals are neither form: a usage error before any target resolution."""
    result = runner.invoke(app, ["implement", "03", "E4"])

    assert result.exit_code == EXIT_USAGE
    assert "`{phase} {epic} {task}` id form" in result.output


def test_reproducer_exec_dry_run_renders_the_plan_label(tmp_path: Path) -> None:
    """Reproducer 4: `exec --dry-run` plans — it never claims `[succeeded]`."""
    _init_repo(tmp_path)

    result = runner.invoke(
        app,
        [
            "--repo",
            str(tmp_path),
            "exec",
            "--agent",
            "code-reviewer",
            "--prompt",
            "code-review",
            "--dry-run",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "[planned]" in result.stdout
    assert "[succeeded]" not in result.stdout


def _default_config(branch_pattern: str | None = None):
    """The toolkit's default resolved config, optionally with a different branch pattern.

    ``task_prompt_argument`` derives the id form's path from it (04-X4.1): the prompt's
    directory is ``paths.implementation_results_dir`` plus the branch, so the resolver needs
    the resolved leaves rather than a literal.
    """
    import dataclasses

    declared = TargetConfig(schema_version=1)
    if branch_pattern is not None:
        declared = dataclasses.replace(
            declared, repo=RepoConfig(branch_pattern=branch_pattern)
        )
    return resolve_config(declared)


#: Seeded sweep over the two pure argument rules X3.2 adds (req 1/req 2):
#: `seed = ARGUMENT_RULE_PROPERTY_SEED`, `numRuns = ARGUMENT_RULE_PROPERTY_NUM_RUNS`
#: (pinned, not random per run; no hypothesis dependency).
ARGUMENT_RULE_PROPERTY_SEED = 20261130
ARGUMENT_RULE_PROPERTY_NUM_RUNS = 40


def test_property_the_implement_argument_rule_is_total_and_pure() -> None:
    """Property (pinned seed + numRuns): one path, three ids, nothing else — and no I/O.

    The claim is two-sided: the one-positional form is returned **unchanged** (so every
    existing single-path invocation keeps its argument) and the three-positional form
    always maps to the canonical
    `docs/implementation-results/<phase>-<task>/<phase>-<task>-prompt.md` (04-X4.1: the
    prompt lives in the task's own results directory), while any other count is refused.
    ``epic`` never reaches the path.
    """
    config = _default_config()
    rng = random.Random(ARGUMENT_RULE_PROPERTY_SEED)
    tokens = ["03", "04", "E4", "X3", "E4.1", "X3.2", "docs/p.md", "a/b-c-prompt.md"]

    for _ in range(ARGUMENT_RULE_PROPERTY_NUM_RUNS):
        count = rng.choice((1, 3, 0, 2, 4))
        parts = [rng.choice(tokens) for _ in range(count)]
        snapshot = list(parts)

        resolved = task_prompt_argument(parts, config)

        assert parts == snapshot  # no input mutation
        if count == 1:
            assert resolved == Path(parts[0])
        elif count == 3:
            phase, _epic, task = parts
            assert resolved == Path(
                f"docs/implementation-results/{phase}-{task}/{phase}-{task}-prompt.md"
            )
        else:
            assert resolved is None

    # The id form ignores `epic`, which is parity-only (X3.2 req 2).
    assert task_prompt_argument(["04", "X3", "X3.2"], config) == task_prompt_argument(
        ["04", "zzz", "X3.2"], config
    )
    # The three hand-calculated spec examples.
    assert task_prompt_argument(["04", "X3", "X3.2"], config) == Path(
        "docs/implementation-results/04-X3.2/04-X3.2-prompt.md"
    )
    assert task_prompt_argument(["docs/p.md"], config) == Path("docs/p.md")
    assert task_prompt_argument([], config) is None
    # A malformed branch pattern cannot name the prompt: the id form refuses, and the
    # workflow's own exit-2 refusal is the one that names the pattern.
    assert task_prompt_argument(["04", "X3", "X3.2"], _default_config("{phase}")) is None


def test_property_the_misplacement_rule_is_pure_and_leaves_good_argv_alone() -> None:
    """Property (pinned seed + numRuns): a diagnosable argv is never mutated in place.

    The claim: the rule is a pure function of argv, it fires only for a global option
    *after* the subcommand, and its correction moves that one flag (with its value) in
    front of the subcommand while preserving every other token's order.
    """
    rng = random.Random(ARGUMENT_RULE_PROPERTY_SEED)
    accepted = {"exec": {"--retry-transient": False, "--label": True}}
    global_flags = [
        "--repo",
        "--verbose",
        "--retry-transient",
        "--no-retry-transient",
        "--progress",
        "--no-progress",
    ]

    for _ in range(ARGUMENT_RULE_PROPERTY_NUM_RUNS):
        flag = rng.choice(global_flags)
        tail = [
            rng.choice(("--label", "x", "--dry-run", "value"))
            for _ in range(rng.randint(0, 3))
        ]
        argv = ["exec", flag, *tail]
        snapshot = list(argv)

        message = misplaced_global_option(argv, accepted)

        assert argv == snapshot  # no input mutation
        if flag == "--retry-transient":  # `exec` accepts this one itself
            assert message is None
            continue
        assert message is not None
        corrected = message.splitlines()[-1].split()
        assert corrected[0] == "aidw" and corrected[1] == flag
        assert "exec" in corrected
        # Every other token keeps its order behind the subcommand (a consumed `--repo`
        # value is re-emitted next to its flag, which is still that order).
        assert [token for token in corrected if token in tail] == tail


# --------------------------------------------------------------------------- #
# 10-OB3.1: `aidw runs summary` and `aidw runs stats`
# (docs/specs/run-observability.md §6.2, §7, §7.1, §9, §11 AC-1/AC-2/AC-5, §17 Z107)
# --------------------------------------------------------------------------- #

#: Two exactly-representable stage costs (binary fractions), so every aggregate below is
#: hand-checkable *and* independent of SQLite's summation order: no float noise is asserted
#: away and the JSON comparison is exact.
OPUS = "anthropic/claude-opus-4.5"
HAIKU = "anthropic/claude-haiku-4.5"


def _utc_day(offset: int = 0) -> str:
    """The UTC calendar date ``offset`` days from now — the day `summary` answers for."""
    return (datetime.now(timezone.utc).date() + timedelta(days=offset)).isoformat()


def _view_stage(
    name: str,
    *,
    model: str,
    cost: float,
    tokens: int,
    duration: float,
    day: str,
) -> state_mod.StageRecord:
    """One stage with hand-set usage: ``cost``/``tokens``/``duration`` are the only inputs
    §4.1's derived totals and §7's aggregations read."""
    return state_mod.StageRecord(
        name=name,
        agent="implementer",
        model=model,
        status=state_mod.SUCCEEDED,
        exit_code=0,
        stop_reason="stop",
        attempts=1,
        started_at=f"{day}T09:00:00Z",
        ended_at=f"{day}T09:00:10Z",
        duration_seconds=duration,
        usage={
            "input_tokens": tokens,
            "output_tokens": 0,
            "cost_usd": cost,
            "total_tokens": tokens,
        },
    )


def _red_gate() -> state_mod.GateOutcome:
    """A non-`passed` gate outcome — §3.2's rank-1 `gate-red`."""
    return state_mod.GateOutcome(
        key="suite",
        command=["uv", "run", "--frozen", "pytest"],
        tree="tree-ob31",
        status=state_mod.GATE_FAILED,
        stage="record",
        at="2026-12-08T09:30:00Z",
        exit_code=1,
    )


def _seed_run(
    repo: Path,
    *,
    label: str,
    workflow: str,
    created_at: str,
    stages: Sequence[state_mod.StageRecord] = (),
    status: str = state_mod.SUCCEEDED,
    gates: Sequence[state_mod.GateRecord] = (),
    gate_outcomes: Sequence[state_mod.GateOutcome] = (),
) -> state_mod.RunState:
    """Publish one run the way a workflow does: `<base>/<slug>/runs/<run-id>/state.json`.

    ``create_run``/``save`` are the real writers, so the bytes `sync` parses are the bytes a
    workflow publishes (§9.1's layout, §2's "no new data capture").
    """
    runs_root = _runs_root(repo)
    record = state_mod.create_run(runs_root, repo, workflow, label=label, branch=label)
    record = dataclasses.replace(
        record,
        created_at=created_at,
        status=status,
        stages=list(stages),
        gates=list(gates),
        gate_outcomes=list(gate_outcomes),
    )
    state_mod.save(runs_root / record.run_id, record)
    return record


def _seed_view_tree(
    tmp_path: Path, monkeypatch
) -> tuple[Path, Path, Path, dict[str, state_mod.RunState]]:
    """Two repos in one state root, four runs across three days and two models.

    ``alpha`` has a succeeded ``implement`` run today (opus 0.125 + haiku 0.0625) and a
    ``fix`` run two days ago (haiku 0.0625); ``beta`` has a gate-red ``review`` run today
    (opus 0.25) and an ``implement`` run ten days ago (opus 0.5), outside the seven-day
    recent-failure window. Every number the tests assert is a sum of those five figures.
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    alpha = _view_repo(tmp_path / "alpha")
    beta = _view_repo(tmp_path / "beta")
    today, two_days, ten_days = _utc_day(0), _utc_day(-2), _utc_day(-10)
    runs = {
        "a1": _seed_run(
            alpha,
            label="10-OB3.1-a1",
            workflow="implement",
            created_at=f"{today}T09:00:00Z",
            stages=[
                _view_stage(
                    "impliment-task", model=OPUS, cost=0.125, tokens=100, duration=10.0, day=today
                ),
                _view_stage(
                    "test", model=HAIKU, cost=0.0625, tokens=20, duration=5.0, day=today
                ),
            ],
        ),
        "b1": _seed_run(
            beta,
            label="10-OB3.1-b1",
            workflow="review",
            created_at=f"{today}T10:00:00Z",
            status=state_mod.FAILED,
            stages=[
                _view_stage(
                    "task-reviewer", model=OPUS, cost=0.25, tokens=300, duration=30.0, day=today
                )
            ],
            gate_outcomes=[_red_gate()],
        ),
        "a2": _seed_run(
            alpha,
            label="10-OB3.1-a2",
            workflow="fix",
            created_at=f"{two_days}T09:00:00Z",
            stages=[
                _view_stage("fixer", model=HAIKU, cost=0.0625, tokens=50, duration=7.0, day=two_days)
            ],
        ),
        "b2": _seed_run(
            beta,
            label="10-OB3.1-b2",
            workflow="implement",
            created_at=f"{ten_days}T09:00:00Z",
            stages=[
                _view_stage(
                    "impliment-task", model=OPUS, cost=0.5, tokens=700, duration=70.0, day=ten_days
                )
            ],
        ),
    }
    return tmp_path / "state", alpha, beta, runs


def _view_repo(path: Path) -> Path:
    """``_init_repo`` and hand the path back: ``_init_repo`` returns ``None``."""
    _init_repo(path)
    return path


def _invoke(repo: Path, *argv: str):
    """``aidw --repo <repo> runs <argv...>`` — the one invocation form every case uses."""
    return runner.invoke(app, ["--repo", str(repo), "runs", *argv])


def _last_sync(base: Path) -> str | None:
    """The index's stored ``meta.last_sync_at`` (the stamp the mtime rule compares to)."""
    conn = sqlite3.connect(obs.db_path(base))
    try:
        row = conn.execute(
            "SELECT value FROM meta WHERE key = ?", (obs.META_LAST_SYNC_AT,)
        ).fetchone()
    finally:
        conn.close()
    return None if row is None else str(row[0])


def _state_json_bytes(base: Path) -> dict[Path, bytes]:
    """Every recorded ``state.json`` byte under the base — the AC-5 write detector."""
    return {path: path.read_bytes() for path in sorted(base.glob("*/runs/*/state.json"))}


def test_runs_summary_prints_todays_picture(tmp_path: Path, monkeypatch) -> None:
    """AC-1: today's outcome counts, active runs, the week's failures and today's cost.

    Hand-calculated from the seed: today holds a succeeded ``implement`` (0.1875) and a
    gate-red ``review`` (0.25), so the day's cost is 0.4375; the two-days-ago ``fix`` run
    succeeded and is therefore not a recent failure, and the ten-days-ago run is outside
    Z105(c)'s seven-day window as well as outside today.
    """
    _, alpha, _, runs = _seed_view_tree(tmp_path, monkeypatch)

    result = _invoke(alpha, "summary")

    assert result.exit_code == 0, result.output
    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        f"today {_utc_day(0)}",
        "outcomes: failed=1 succeeded=1",
        "cost: $0.4375",
        "active runs: 0",
        "recent failures: 1",
        f"  beta  {runs['b1'].run_id}  failed (gate-red)",
    ]


def test_runs_summary_lists_a_live_run_as_active_never_as_a_failure(
    tmp_path: Path, monkeypatch
) -> None:
    """AC-4 through the view: `is_active` comes from the held worktree lock (§8).

    The record is ``running``; with the lock held `sync` stores it active, and with the
    lock released a later view sees the interruption instead — the same one fact `runs
    list` reads, never a second reading. That second view's resync is forced by §4.1's
    own mtime rule (the record's mtime bumped past the stored stamp), because the lock's
    release writes no ``state.json`` byte — never by second-truncation luck (review
    follow-up #299).
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    alpha = _view_repo(tmp_path / "alpha")
    today = _utc_day(0)
    state_root = _runs_root(alpha).parent

    with lock.acquire(state_root, alpha):
        live = _seed_run(
            alpha,
            label="10-OB3.1-live",
            workflow="implement",
            created_at=f"{today}T11:00:00Z",
            status=state_mod.RUNNING,
            stages=[_view_stage("x", model=OPUS, cost=0.125, tokens=10, duration=2.0, day=today)],
        )
        active = _invoke(alpha, "summary")

    assert active.exit_code == 0, active.output
    assert "active runs: 1" in active.stdout.splitlines()
    assert f"  alpha  {live.run_id}  implement" in active.stdout
    # A live run carries no reason, so it is never a recent failure (§7's Failures bullet).
    assert "recent failures: 0" in active.stdout.splitlines()
    assert "outcomes: running=1" in active.stdout.splitlines()

    # The lock's release writes no `state.json` byte, so §4.1's mtime rule alone decides
    # whether the second view resyncs — and the stored stamp is second-truncated
    # (`utcnow_iso`), so a seed-then-sync that straddles a UTC-second boundary can leave
    # the index "fresh" with the live `is_active` still cached and the assertion below
    # flaky (review follow-up #299). Bump the record's own mtime just past the stored
    # stamp, so the resync that re-probes the lock is the mtime rule's own decision.
    stored = _last_sync(state_root.parent)
    assert stored is not None
    stamp_epoch = datetime.strptime(stored, obs.SYNC_STAMP_FORMAT).replace(
        tzinfo=timezone.utc
    ).timestamp()
    state_json = state_root / "runs" / live.run_id / "state.json"
    os.utime(state_json, (stamp_epoch + 1, stamp_epoch + 1))

    # The lock is gone: the same record is an interruption, and it is now a failure row.
    gone = _invoke(alpha, "summary")
    assert gone.exit_code == 0, gone.output
    assert "active runs: 0" in gone.stdout.splitlines()
    assert "recent failures: 1" in gone.stdout.splitlines()
    assert f"  alpha  {live.run_id}  interrupted (interrupted)" in gone.stdout


def test_runs_stats_text_renders_the_selected_grouping_and_columns(
    tmp_path: Path, monkeypatch
) -> None:
    """§7/§6.2: `--by` picks the grouping, `--metric` the columns, all hand-calculated.

    The three groupings are §7's: by model summed over ``stages`` (haiku 0.0625+0.0625 =
    0.125, opus 0.125+0.25+0.5 = 0.875), by day and by workflow summed over ``runs``
    (today 0.1875+0.25 = 0.4375, implement 0.1875+0.5 = 0.6875).
    """
    _, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    today, two_days, ten_days = _utc_day(0), _utc_day(-2), _utc_day(-10)
    cases = {
        ("model", "all"): [
            "by model",
            f"  {HAIKU}  cost=$0.1250  tokens=70  duration=12s",
            f"  {OPUS}  cost=$0.8750  tokens=1100  duration=110s",
        ],
        ("model", "cost"): [
            "by model",
            f"  {HAIKU}  cost=$0.1250",
            f"  {OPUS}  cost=$0.8750",
        ],
        ("model", "tokens"): [
            "by model",
            f"  {HAIKU}  tokens=70",
            f"  {OPUS}  tokens=1100",
        ],
        ("model", "duration"): [
            "by model",
            f"  {HAIKU}  duration=12s",
            f"  {OPUS}  duration=110s",
        ],
        ("day", "all"): [
            "by day",
            f"  {ten_days}  cost=$0.5000  tokens=700  duration=70s",
            f"  {two_days}  cost=$0.0625  tokens=50  duration=7s",
            f"  {today}  cost=$0.4375  tokens=420  duration=45s",
        ],
        ("workflow", "all"): [
            "by workflow",
            "  fix  cost=$0.0625  tokens=50  duration=7s",
            "  implement  cost=$0.6875  tokens=820  duration=85s",
            "  review  cost=$0.2500  tokens=300  duration=30s",
        ],
        ("workflow", "cost"): [
            "by workflow",
            "  fix  cost=$0.0625",
            "  implement  cost=$0.6875",
            "  review  cost=$0.2500",
        ],
    }

    for (by, metric), expected in cases.items():
        result = _invoke(alpha, "stats", "--by", by, "--metric", metric)
        assert result.exit_code == 0, (by, metric, result.output)
        assert result.stdout.splitlines() == expected, (by, metric)
        assert result.stderr == "", (by, metric)


def test_runs_stats_filters_by_repo_and_inclusive_day_bounds(
    tmp_path: Path, monkeypatch
) -> None:
    """§7.1's filters: one repo slug, and inclusive UTC calendar-day bounds (Z105(f))."""
    _, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    today, two_days, ten_days = _utc_day(0), _utc_day(-2), _utc_day(-10)

    scoped = _invoke(alpha, "stats", "--by", "workflow", "--repo", "alpha")
    assert scoped.exit_code == 0, scoped.output
    assert scoped.stdout.splitlines() == [
        "by workflow",
        "  fix  cost=$0.0625  tokens=50  duration=7s",
        "  implement  cost=$0.1875  tokens=120  duration=15s",
    ]

    windowed = _invoke(alpha, "stats", "--by", "day", "--since", two_days, "--until", today)
    assert windowed.exit_code == 0, windowed.output
    # `--until today` includes today's whole day and `--since` its own: two groups, not three.
    assert windowed.stdout.splitlines() == [
        "by day",
        f"  {two_days}  cost=$0.0625  tokens=50  duration=7s",
        f"  {today}  cost=$0.4375  tokens=420  duration=45s",
    ]

    until_only = _invoke(alpha, "stats", "--by", "day", "--until", ten_days)
    assert until_only.exit_code == 0, until_only.output
    assert until_only.stdout.splitlines() == [
        "by day",
        f"  {ten_days}  cost=$0.5000  tokens=700  duration=70s",
    ]


def test_runs_stats_json_is_the_full_view_whatever_the_selection(
    tmp_path: Path, monkeypatch
) -> None:
    """AC-2/Z107(c): `--json` is the whole `StatsView.to_dict()`, byte-identical.

    `--by`/`--metric` select the text rendering only, so three invocations differing in
    nothing but those flags emit the same bytes — and one JSON object, with every grouping
    and every metric, that a script can parse without knowing the flag.
    """
    _, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    today, two_days, ten_days = _utc_day(0), _utc_day(-2), _utc_day(-10)

    model = _invoke(alpha, "stats", "--by", "model", "--json")
    day = _invoke(alpha, "stats", "--by", "day", "--metric", "cost", "--json")
    workflow = _invoke(alpha, "stats", "--by", "workflow", "--metric", "duration", "--json")

    assert model.exit_code == 0, model.output
    assert model.stdout == day.stdout == workflow.stdout
    assert model.stderr == ""
    payload = json.loads(model.stdout)
    # Fixed key order, all three groupings, every metric (§7.1, Z105(b)).
    assert list(payload) == ["by_model", "by_day", "by_workflow"]
    assert payload == {
        "by_model": [
            {
                "key": HAIKU,
                "cost_usd": 0.125,
                "total_tokens": 70,
                "duration_seconds": 12.0,
            },
            {
                "key": OPUS,
                "cost_usd": 0.875,
                "total_tokens": 1100,
                "duration_seconds": 110.0,
            },
        ],
        "by_day": [
            {
                "key": ten_days,
                "cost_usd": 0.5,
                "total_tokens": 700,
                "duration_seconds": 70.0,
            },
            {
                "key": two_days,
                "cost_usd": 0.0625,
                "total_tokens": 50,
                "duration_seconds": 7.0,
            },
            {
                "key": today,
                "cost_usd": 0.4375,
                "total_tokens": 420,
                "duration_seconds": 45.0,
            },
        ],
        "by_workflow": [
            {
                "key": "fix",
                "cost_usd": 0.0625,
                "total_tokens": 50,
                "duration_seconds": 7.0,
            },
            {
                "key": "implement",
                "cost_usd": 0.6875,
                "total_tokens": 820,
                "duration_seconds": 85.0,
            },
            {
                "key": "review",
                "cost_usd": 0.25,
                "total_tokens": 300,
                "duration_seconds": 30.0,
            },
        ],
    }


def test_runs_summary_on_an_empty_root_prints_the_literal_no_runs(
    tmp_path: Path, monkeypatch
) -> None:
    """AC-1/Z107(g): the empty root is `runs list`'s own line, exit 0 — and it syncs first.

    §9's missing-DB rule is proven here too: nothing exists before the invocation and the
    index is built from an empty tree, so a fresh install shows data (no data) instead of
    failing.
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    alpha = _view_repo(tmp_path / "alpha")
    base = tmp_path / "state"
    assert not obs.db_path(base).exists()

    summary = _invoke(alpha, "summary")
    assert summary.exit_code == 0, summary.output
    assert summary.stdout == "no runs\n"
    assert summary.stderr == ""
    assert obs.db_path(base).is_file()

    text = _invoke(alpha, "stats", "--by", "model")
    assert text.exit_code == 0, text.output
    assert text.stdout == "no runs\n"

    # `--json` keeps its one shape: the full (here empty) view, never a prose line.
    payload = _invoke(alpha, "stats", "--by", "model", "--json")
    assert payload.exit_code == 0, payload.output
    assert json.loads(payload.stdout) == {"by_model": [], "by_day": [], "by_workflow": []}


def test_runs_summary_on_a_root_with_only_old_runs_prints_the_zero_today_picture(
    tmp_path: Path, monkeypatch
) -> None:
    """Z107(g)/AC-1: "empty root" is zero *indexed runs*, not an empty today-picture.

    A root whose only run is ten days old has nothing today and nothing in the seven-day
    failure window, so every today figure is zero — and it is emphatically not the
    ``no runs`` line.
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    alpha = _view_repo(tmp_path / "alpha")
    old = _utc_day(-10)
    _seed_run(
        alpha,
        label="10-OB3.1-old",
        workflow="implement",
        created_at=f"{old}T09:00:00Z",
        stages=[_view_stage("x", model=OPUS, cost=0.5, tokens=700, duration=70.0, day=old)],
    )

    result = _invoke(alpha, "summary")

    assert result.exit_code == 0, result.output
    assert result.stdout.splitlines() == [
        f"today {_utc_day(0)}",
        "outcomes: none",
        "cost: $0.0000",
        "active runs: 0",
        "recent failures: 0",
    ]
    assert "no runs" not in result.stdout


@pytest.mark.parametrize(
    "action_tail",
    [
        ["list"],
        ["show", "20260101T000000Z-10-OB3.1-implement"],
        ["resume", "x"],
        ["summary"],
        ["failures"],
        ["sync"],
    ],
)
def test_a_repo_flag_on_a_non_stats_action_is_the_global_placement_usage_error(
    tmp_path: Path, monkeypatch, action_tail: list[str]
) -> None:
    """Z107(b): `--repo` is `stats`'s slug filter; every other action still refuses it.

    `runs` declares the spelling itself, so the pre-dispatch guard no longer sees it and
    this command owns the diagnosis. The message is the guard's own — the corrected
    invocation names the global placement — not Click's bare ``No such option``.
    """
    _, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)

    result = _invoke(alpha, *action_tail, "--repo", "alpha")

    assert result.exit_code == EXIT_USAGE, result.output
    assert result.stdout == ""
    assert "No such option: --repo" in result.stderr
    assert "global option of design" in result.stderr
    assert result.stderr.splitlines()[-1].strip() == (
        "aidw --repo <path> runs " + " ".join(action_tail)
    )


def test_the_non_stats_repo_refusal_keeps_the_trailing_flags_the_operator_typed(
    tmp_path: Path, monkeypatch
) -> None:
    """Review follow-up #298: the correction echoes the typed tail, not `runs <action>`.

    `--repo` is `stats`'s slug filter, so the guard exempts it and `runs` owns the
    diagnosis — but the refusal used to rebuild the hint from `["runs", action, run_id]`
    alone, silently dropping every other flag the operator typed from the copyable line.
    The hint now keeps the whole trailing tail, exactly the `command_tokens` shape
    `misplaced_global_option` builds for the guard.
    """
    _, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)

    flagged = _invoke(alpha, "summary", "--repo", "alpha", "--json")
    assert flagged.exit_code == EXIT_USAGE, flagged.output
    assert flagged.stderr.splitlines()[-1].strip() == (
        "aidw --repo <path> runs summary --json"
    )

    # A declared value-taking option after the flag is kept, and its value is not read
    # as a flag — the guard's own walk.
    valued = _invoke(alpha, "summary", "--repo", "alpha", "--by", "model")
    assert valued.exit_code == EXIT_USAGE, valued.output
    assert valued.stderr.splitlines()[-1].strip() == (
        "aidw --repo <path> runs summary --by model"
    )

    # Flags may precede the action and the slug may ride inline; the echo keeps both as
    # typed (an inline `--repo=<slug>` is one token, as in the guard's walk).
    inline = _invoke(alpha, "--metric", "cost", "summary", "--repo=alpha")
    assert inline.exit_code == EXIT_USAGE, inline.output
    assert inline.stderr.splitlines()[-1].strip() == (
        "aidw --repo <path> runs --metric cost summary"
    )


def test_the_global_repo_flag_before_the_subcommand_still_selects_the_target(
    tmp_path: Path, monkeypatch
) -> None:
    """Z107(b) unchanged: `aidw --repo <path> runs …` resolves the target as it always did.

    The bare form still defaults to `list` (Z107(a)). Since Z109(6) `list` refreshes the
    index best-effort before reading, so the DB exists — and its output is still
    ``state.json``'s, byte-identical to the explicit form.
    """
    _, alpha, _, runs = _seed_view_tree(tmp_path, monkeypatch)

    result = _invoke(alpha, "list")
    bare = runner.invoke(app, ["--repo", str(alpha), "runs"])

    assert result.exit_code == 0, result.output
    assert bare.exit_code == 0, bare.output
    assert bare.stdout == result.stdout
    assert runs["a1"].run_id in result.stdout
    assert obs.db_path(tmp_path / "state").is_file()  # the best-effort lazy sync ran


def test_each_view_syncs_lazily_when_the_index_is_missing_or_stale(
    tmp_path: Path, monkeypatch
) -> None:
    """§4.1/Z107(d): missing → sync, fresh → no re-sync, stale → sync before the view.

    The staleness rule is the literal mtime comparison: the stamp is read out of the index
    and the second invocation must leave it alone once every ``state.json`` is older, then
    a run written afterwards must appear — which only a sync can index.
    """
    base, alpha, beta, _ = _seed_view_tree(tmp_path, monkeypatch)
    assert not obs.db_path(base).exists()

    first = _invoke(alpha, "summary")
    assert first.exit_code == 0, first.output
    assert obs.db_path(base).is_file()

    # A fresh index is not re-synced: pin every state.json well before the sync stamp.
    past = time.time() - 3600
    for path in base.glob("*/runs/*/state.json"):
        os.utime(path, (past, past))
    assert obs.is_stale(base) is False
    stamp = _last_sync(base)
    assert stamp is not None

    again = _invoke(alpha, "summary")
    assert again.exit_code == 0, again.output
    assert _last_sync(base) == stamp
    assert again.stdout == first.stdout

    # A run written after the stamp makes the index stale, and the view includes it.
    today = _utc_day(0)
    late = _seed_run(
        beta,
        label="10-OB3.1-late",
        workflow="review",
        created_at=f"{today}T23:00:00Z",
        stages=[_view_stage("late", model=HAIKU, cost=0.0625, tokens=5, duration=1.0, day=today)],
    )
    assert obs.is_stale(base) is True

    stale = _invoke(alpha, "stats", "--by", "workflow", "--json")
    assert stale.exit_code == 0, stale.output
    groups = {group["key"]: group for group in json.loads(stale.stdout)["by_workflow"]}
    assert sorted(groups) == ["fix", "implement", "review"]
    # The lagging run is indexed: the review group is 0.25+0.0625, 300+5, 30+1.
    assert groups["review"] == {
        "key": "review",
        "cost_usd": 0.3125,
        "total_tokens": 305,
        "duration_seconds": 31.0,
    }


def test_a_view_reads_the_existing_index_when_a_peer_holds_the_sync_lock(
    tmp_path: Path, monkeypatch
) -> None:
    """§9/Z107(e): a held sync lock means *read*, with one stderr note — never a rebuild."""
    base, alpha, beta, _ = _seed_view_tree(tmp_path, monkeypatch)
    before = _invoke(alpha, "summary")
    assert before.exit_code == 0, before.output

    today = _utc_day(0)
    _seed_run(
        beta,
        label="10-OB3.1-lagging",
        workflow="review",
        created_at=f"{today}T23:30:00Z",
        stages=[_view_stage("lagging", model=OPUS, cost=0.125, tokens=1, duration=1.0, day=today)],
    )
    assert obs.is_stale(base) is True

    monkeypatch.setattr(obs, "SYNC_LOCK_TIMEOUT_SECONDS", 0.05)
    fd = os.open(obs.db_lock_path(base), os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stalled = _invoke(alpha, "summary")
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)

    assert stalled.exit_code == 0, stalled.output
    # The pre-sync snapshot is read as it is: only the note says the numbers may lag.
    assert stalled.stdout == before.stdout
    assert stalled.stderr.splitlines() == [
        "note: another sync holds the index lock; showing the last synced numbers, "
        "which may lag it"
    ]
    assert obs.is_stale(base) is True  # nothing was rebuilt behind the peer's lock

    # Released: the next view syncs and sees the run the peer had not indexed yet — the
    # review group carries the lagging run's 0.125/1/1s on top of the 0.25/300/30s run.
    recovered = _invoke(alpha, "stats", "--by", "workflow")
    assert recovered.exit_code == 0, recovered.output
    assert recovered.stderr == ""
    assert "  review  cost=$0.3750  tokens=301  duration=31s" in recovered.stdout


def _downgrade_index_to_v1(base: Path) -> None:
    """Rewrite the synced index in the pre-OB2.1a shape: ``gate_outcomes`` without ``ordinal``.

    The old identity keyed a gate outcome on ``(repo_slug, run_id, key, tree, at)`` and the
    old file stamped ``meta.schema_version = '1'`` — the cache every state root synced under
    OB2.1/OB2.2 still holds right after an upgrade. The runs/stages rows are kept as the
    synced file wrote them, so the rewrite is exactly the on-disk state the trigger names.
    """
    conn = sqlite3.connect(obs.db_path(base))
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            "CREATE TABLE gate_outcomes_v1 ("
            " repo_slug TEXT, run_id TEXT, key TEXT, command TEXT, tree TEXT, status TEXT,"
            " stage TEXT, at TEXT, exit_code INTEGER, duration_seconds REAL, summary TEXT,"
            " PRIMARY KEY (repo_slug, run_id, key, tree, at))"
        )
        conn.execute(
            "INSERT INTO gate_outcomes_v1"
            " SELECT repo_slug, run_id, key, command, tree, status, stage, at,"
            " exit_code, duration_seconds, summary FROM gate_outcomes"
        )
        conn.execute("DROP TABLE gate_outcomes")
        conn.execute("ALTER TABLE gate_outcomes_v1 RENAME TO gate_outcomes")
        conn.execute(
            "UPDATE meta SET value = '1' WHERE key = ?", (obs.META_SCHEMA_VERSION,)
        )
        conn.commit()
    finally:
        conn.close()


def test_a_view_heals_a_v1_index_whose_stamp_is_fresh(
    tmp_path: Path, monkeypatch
) -> None:
    """Review follow-up #294: a v1 cache the mtime rule calls fresh still rebuilds.

    The upgrade state's exact trigger: ``meta.schema_version = '1'`` (no ``ordinal``
    column), a ``last_sync_at`` newer than every ``state.json`` mtime, and a gate-red run
    inside the seven-day window. Without the version check in ``is_stale`` the lazy sync
    is skipped and `summary` dies on ``no such column: g.ordinal`` instead of rendering.
    """
    base, alpha, beta, runs = _seed_view_tree(tmp_path, monkeypatch)
    first = _invoke(alpha, "summary")
    assert first.exit_code == 0, first.output
    stamp = _last_sync(base)
    assert stamp is not None

    # The mtime rule alone must answer "not stale": every state.json is older than the stamp.
    past = time.time() - 3600
    for path in base.glob("*/runs/*/state.json"):
        os.utime(path, (past, past))
    _downgrade_index_to_v1(base)
    assert obs.is_stale(base) is True

    # The view heals itself: the lazy sync replaces the v1 file whole, then renders the
    # same picture — b1's gate-red failure included — instead of raising.
    healed = _invoke(alpha, "summary")
    assert healed.exit_code == 0, healed.output
    assert healed.stdout == first.stdout
    conn = sqlite3.connect(obs.db_path(base))
    try:
        row = conn.execute(
            "SELECT value FROM meta WHERE key = ?", (obs.META_SCHEMA_VERSION,)
        ).fetchone()
    finally:
        conn.close()
    assert row is not None and str(row[0]) == obs.INDEX_SCHEMA_VERSION


def test_a_view_locked_out_of_a_v1_index_exits_one_instead_of_a_traceback(
    tmp_path: Path, monkeypatch
) -> None:
    """Review follow-up #295: the lock-timeout reader path refuses a v1 cache cleanly.

    The upgrade state's locked half: ``meta.schema_version = '1'`` with a fresh stamp, so
    the lazy sync *wants* to run (#294's heal) — and a peer holding the sync lock past the
    bounded wait routes the view to ``open_db_readonly``. The old probe read one page
    (``runs``), let the v1 file through, and `summary` died on ``no such column:
    g.ordinal`` — a traceback where §9 (Z107(e)) demands its one exit-1 refusal.
    """
    base, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    assert _invoke(alpha, "summary").exit_code == 0
    past = time.time() - 3600
    for path in base.glob("*/runs/*/state.json"):
        os.utime(path, (past, past))
    _downgrade_index_to_v1(base)
    assert obs.is_stale(base) is True  # the lazy sync wants to run; the lock reroutes it

    monkeypatch.setattr(obs, "SYNC_LOCK_TIMEOUT_SECONDS", 0.05)
    fd = os.open(obs.db_lock_path(base), os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stalled = _invoke(alpha, "summary")
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)

    # The read-only fallback neither repairs nor replaces the cache while the peer owns the
    # lock; the old schema is still present after the refusal.
    conn = sqlite3.connect(obs.db_path(base))
    try:
        row = conn.execute(
            "SELECT value FROM meta WHERE key = ?", (obs.META_SCHEMA_VERSION,)
        ).fetchone()
    finally:
        conn.close()
    assert row is not None and str(row[0]) == "1"

    # §9's refusal: exit 1, a stderr message naming the file, never a traceback — and
    # never the renderer's ``no such column`` — which the unfixed probe let escape as an
    # uncaught OperationalError with empty stderr.
    assert stalled.exit_code == EXIT_STAGE_FAILURE, stalled.output
    assert stalled.stdout == ""
    assert str(obs.db_path(base)) in stalled.stderr
    assert "index schema '1'" in stalled.stderr
    assert "Traceback" not in stalled.stderr


def test_a_view_exits_one_when_an_index_table_is_missing(
    tmp_path: Path, monkeypatch
) -> None:
    """Review follow-up #296: a partial index is §9's refusal, never a renderer crash.

    The old probe read one page (``runs``), so the docstring's promise — a file whose
    index tables are missing is `IndexUnavailable` — did not hold for any other table:
    a DB missing ``stages`` (an interrupted write, a hand edit, truncation) passed the
    open and `stats` died on ``no such table: stages`` inside the renderer. The stamp is
    fresh, so no lazy sync will repair the file: the read-only open itself must refuse.
    """
    base, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    assert _invoke(alpha, "stats", "--by", "model").exit_code == 0
    past = time.time() - 3600
    for path in base.glob("*/runs/*/state.json"):
        os.utime(path, (past, past))
    assert obs.is_stale(base) is False  # fresh stamp: no lazy sync repairs the file
    conn = sqlite3.connect(obs.db_path(base))
    try:
        conn.execute("DROP TABLE stages")
        conn.commit()
    finally:
        conn.close()

    result = _invoke(alpha, "stats", "--by", "model")

    assert result.exit_code == EXIT_STAGE_FAILURE, result.output
    assert result.stdout == ""
    assert str(obs.db_path(base)) in result.stderr
    assert "missing table(s): stages" in result.stderr
    assert "Traceback" not in result.stderr


def test_a_view_refuses_a_drifted_cache_while_a_peer_holds_the_sync_lock(
    tmp_path: Path, monkeypatch
) -> None:
    """§9/Z107(e) with Z111: drift is *healed* by the lazy sync, refused when it cannot run.

    Z111 turned a renamed column into a recognised rebuild trigger, so a view repairs the
    cache whenever it can take the sync lock (its sibling below). Behind a peer's lock it
    cannot, and the read-only open must still give §9's one form — one stderr line naming
    the file and the drift, exit 1, never a traceback — which is the residue
    ``read_guard`` and this probe exist for. Review follow-ups #295/#296 are the reason the
    probe checks the full read contract rather than one table.
    """
    base, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    assert _invoke(alpha, "stats", "--by", "model").exit_code == 0
    conn = sqlite3.connect(obs.db_path(base))
    try:
        # RENAME rather than DROP: available since SQLite 3.25, and the drift the probe
        # names is the same either way.
        conn.execute("ALTER TABLE runs RENAME COLUMN cost_usd TO cost_usd_moved")
        conn.commit()
    finally:
        conn.close()
    assert obs.is_stale(base) is True  # drift is rebuild-due, so the lazy sync is due too

    monkeypatch.setattr(obs, "SYNC_LOCK_TIMEOUT_SECONDS", 0.05)
    fd = os.open(obs.db_lock_path(base), os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for args in (
            ("summary",),
            ("stats", "--by", "model"),
            ("stats", "--by", "model", "--json"),
            ("failures",),
        ):
            result = _invoke(alpha, *args)
            assert result.exit_code == EXIT_STAGE_FAILURE, (args, result.output)
            assert result.stdout == "", args
            assert str(obs.db_path(base)) in result.stderr, args
            assert "missing column(s): cost_usd" in result.stderr, args
            assert "Traceback" not in result.stderr, args
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)

    # The peer's lock was the only thing standing between the view and the repair: gone, the
    # same command rebuilds the cache whole and answers.
    healed = _invoke(alpha, "stats", "--by", "model")
    assert healed.exit_code == 0, healed.output
    assert healed.stderr == ""


def test_stats_json_also_rebuilds_a_fresh_v1_index(
    tmp_path: Path, monkeypatch
) -> None:
    """The sibling lazy view must take the same version-mismatch rebuild path.

    A summary-only regression test could leave the stats JSON surface exposed to the old
    schema — and `stats` never reads ``g.ordinal``, so identical stdout alone cannot tell a
    rebuild from a stale-schema read (review #297). The output is captured before and after
    the downgrade, and the healed ``meta.schema_version`` is asserted the way the summary
    sibling does, so reverting `is_stale`'s version check fails this test instead of
    letting `stats --json` silently read a v1 file.
    """
    base, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    before = _invoke(alpha, "stats", "--by", "model", "--json")
    assert before.exit_code == 0, before.output
    assert json.loads(before.stdout)["by_model"]

    past = time.time() - 3600
    for path in base.glob("*/runs/*/state.json"):
        os.utime(path, (past, past))
    _downgrade_index_to_v1(base)

    after = _invoke(alpha, "stats", "--by", "workflow", "--metric", "cost", "--json")

    assert after.exit_code == 0, after.output
    assert after.stderr == ""
    assert after.stdout == before.stdout
    # The healing itself: the mtime rule alone answers "not stale" for the fresh stamp, so
    # without `is_stale`'s version check the identical stdout above would hold with the v1
    # file still on disk — the rebuilt cache's schema version is the one fact that fails.
    conn = sqlite3.connect(obs.db_path(base))
    try:
        row = conn.execute(
            "SELECT value FROM meta WHERE key = ?", (obs.META_SCHEMA_VERSION,)
        ).fetchone()
    finally:
        conn.close()
    assert row is not None and str(row[0]) == obs.INDEX_SCHEMA_VERSION


def test_a_view_exits_one_when_the_index_cannot_be_opened_at_all(
    tmp_path: Path, monkeypatch
) -> None:
    """§9/Z107(e)'s one failure: no readable DB and a peer's lock → exit 1, no traceback.

    There is no DB to read *and* no way to build one, so the note is not printed: the view
    never claims numbers that do not exist.
    """
    base, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    assert not obs.db_path(base).exists()

    monkeypatch.setattr(obs, "SYNC_LOCK_TIMEOUT_SECONDS", 0.05)
    fd = os.open(obs.db_lock_path(base), os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = _invoke(alpha, "stats", "--by", "model")
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)

    assert result.exit_code == EXIT_STAGE_FAILURE, result.output
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    assert str(obs.db_path(base)) in result.stderr


def test_a_lazy_sync_that_skips_a_damaged_run_names_it_on_stderr(
    tmp_path: Path, monkeypatch
) -> None:
    """§9/Z107(f): one stderr line names the skipped count; stdout and `--json` are as-is."""
    base, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    damaged = base / "alpha" / "runs" / "20261130T000000Z-10-OB3.1-damaged-implement"
    damaged.mkdir(parents=True)
    (damaged / "state.json").write_text("{not json", encoding="utf-8")

    noted = _invoke(alpha, "stats", "--by", "workflow")
    assert noted.exit_code == 0, noted.output
    assert noted.stderr.splitlines() == [
        "note: 1 run(s) could not be read and are left out of the index"
    ]
    noted_json = _invoke(alpha, "stats", "--by", "workflow", "--json")
    assert noted_json.exit_code == 0, noted_json.output

    # The same tree without the damaged directory renders the identical bytes.
    shutil.rmtree(damaged)
    obs.db_path(base).unlink()
    clean = _invoke(alpha, "stats", "--by", "workflow")
    clean_json = _invoke(alpha, "stats", "--by", "workflow", "--json")
    assert clean.exit_code == 0, clean.output
    assert clean.stderr == ""
    assert clean.stdout == noted.stdout
    assert clean_json.stdout == noted_json.stdout


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (("stats",), "`runs stats` requires --by model | day | workflow"),
        (("stats", "--by", "bogus"), "invalid --by: bogus"),
        (("stats", "--by", "model", "--metric", "bogus"), "invalid --metric: bogus"),
        (
            ("stats", "--by", "model", "--since", "08/12/2026"),
            "since must be an ISO-8601 UTC calendar date (YYYY-MM-DD)",
        ),
        (
            ("stats", "--by", "model", "--until", "2026-13-01"),
            "until must be an ISO-8601 UTC calendar date (YYYY-MM-DD)",
        ),
        (("summary", "--json"), "`runs summary` is text-only"),
        (("sync", "--json"), "`runs sync` is text-only"),
        (("failures", "--reason", "bogus"), "invalid --reason: bogus"),
        (
            ("failures", "--since", "08/12/2026"),
            "since must be an ISO-8601 UTC calendar date (YYYY-MM-DD)",
        ),
        (
            ("failures", "--until", "2026-13-01"),
            "until must be an ISO-8601 UTC calendar date (YYYY-MM-DD)",
        ),
    ],
)
def test_runs_view_usage_errors_exit_two_without_a_traceback(
    tmp_path: Path, monkeypatch, argv: tuple[str, ...], message: str
) -> None:
    """§14's usage error: exit 2, empty stdout, a message — never a traceback (Z107(a)/(h)).

    The options are optional on the shared command (a Typer-required or `Choice`-typed one
    would fail bare `runs`/`list`/`show`/`resume`/`summary` at parse time), so each action's
    validity is decided in the body.
    """
    _, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)

    result = _invoke(alpha, *argv)

    assert result.exit_code == EXIT_USAGE, result.output
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    assert message in result.stderr


def test_deleting_the_index_reproduces_identical_output_and_moves_no_state_byte(
    tmp_path: Path, monkeypatch
) -> None:
    """AC-5: the index is a delete-safe cache, and no view writes a ``state.json`` byte."""
    base, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    recorded = _state_json_bytes(base)

    summary_first = _invoke(alpha, "summary")
    stats_first = _invoke(alpha, "stats", "--by", "day", "--json")
    assert summary_first.exit_code == 0, summary_first.output
    assert stats_first.exit_code == 0, stats_first.output

    for suffix in ("", "-wal", "-shm"):
        Path(f"{obs.db_path(base)}{suffix}").unlink(missing_ok=True)
    assert not obs.db_path(base).exists()

    summary_second = _invoke(alpha, "summary")
    stats_second = _invoke(alpha, "stats", "--by", "day", "--json")
    assert summary_second.exit_code == 0, summary_second.output
    assert stats_second.exit_code == 0, stats_second.output

    assert summary_first.stdout == summary_second.stdout
    assert stats_first.stdout == stats_second.stdout
    assert _state_json_bytes(base) == recorded


# --------------------------------------------------------------------------- #
# Seeded property runs for the two new renderers and the view wiring (pinned
# seed + numRuns; stdlib `random`, no hypothesis in this repo: AGENTS.md "Tests")
# --------------------------------------------------------------------------- #

VIEW_RENDER_PROPERTY_SEED = 20261210
VIEW_RENDER_PROPERTY_RUNS = 40

VIEW_WIRING_PROPERTY_SEED = 20261211
VIEW_WIRING_PROPERTY_RUNS = 4

#: Exactly representable costs, so a generated sum is order-independent (see OPUS/HAIKU).
_PROPERTY_COSTS = (0.0, 0.0625, 0.125, 0.5, 1.0625)


def test_property_stats_lines_render_exactly_the_selected_columns() -> None:
    """Seeded (``seed``/``numRuns`` pinned above) over generated views and selections.

    Invariants for every sample: the text is deterministic and is the header plus one line
    per group in the structure's own order; each line carries exactly the selected columns,
    each with the group's own formatted value (never a rounded or re-derived one); every
    grouping and metric value is rendered when ``all`` is selected; and an unknown selector
    is refused rather than silently printing nothing.
    """
    rng = random.Random(VIEW_RENDER_PROPERTY_SEED)

    for case in range(VIEW_RENDER_PROPERTY_RUNS):

        def groups() -> tuple[obs.StatGroup, ...]:
            return tuple(
                obs.StatGroup(
                    key=f"g{rng.randint(0, 6):02d}",
                    cost_usd=rng.choice(_PROPERTY_COSTS),
                    total_tokens=rng.randint(0, 500),
                    duration_seconds=rng.choice((0.0, 7.0, 12.5)),
                )
                for _ in range(rng.randint(0, 4))
            )

        view = obs.StatsView(by_model=groups(), by_day=groups(), by_workflow=groups())
        by = rng.choice(tuple(report.STATS_GROUPINGS))
        metric = rng.choice((*report.STATS_METRICS, report.STATS_METRIC_ALL))
        selected = (
            report.STATS_METRICS if metric == report.STATS_METRIC_ALL else (metric,)
        )

        lines = report.stats_lines(view, by=by, metric=metric)
        rendered = getattr(view, report.STATS_GROUPINGS[by])

        assert lines == report.stats_lines(view, by=by, metric=metric), case
        assert lines[0] == f"by {by}", case
        if not rendered:
            assert lines == [f"by {by}", "  none"], case
            continue
        assert [line.split()[0] for line in lines[1:]] == [
            group.key for group in rendered
        ], case
        for line, group in zip(lines[1:], rendered):
            cells = {}
            for token in line.split()[1:]:
                name, _, value = token.partition("=")
                cells[name] = value
            expected = {}
            if "cost" in selected:
                expected["cost"] = f"${group.cost_usd:.4f}"
            if "tokens" in selected:
                expected["tokens"] = f"{group.total_tokens}"
            if "duration" in selected:
                expected["duration"] = f"{group.duration_seconds:g}s"
            assert cells == expected, (case, by, metric)

    # The one rule no selection may break: an unknown selector is refused, not ignored.
    empty = obs.StatsView(by_model=(), by_day=(), by_workflow=())
    with pytest.raises(ValueError):
        report.stats_lines(empty, by="model", metric="cost_usd")
    with pytest.raises(ValueError):
        report.stats_lines(empty, by="repo")


def test_property_the_views_render_the_shipped_query_functions(
    tmp_path: Path, monkeypatch
) -> None:
    """Seeded (``seed``/``numRuns`` pinned above) over generated trees and selections.

    Invariants for every sample: ``--json`` equals the shipped ``stats`` view's full
    ``to_dict()`` (the CLI projects nothing) and is byte-identical whatever ``--by``/
    ``--metric`` say; the text form names exactly the selected grouping and its groups in
    the structure's order; ``run_count`` equals the runs actually recorded; and neither view
    modifies a ``state.json`` byte (AC-5).
    """
    rng = random.Random(VIEW_WIRING_PROPERTY_SEED)

    for case in range(VIEW_WIRING_PROPERTY_RUNS):
        root = tmp_path / f"case-{case}"
        monkeypatch.setenv("AIDW_STATE_DIR", str(root / "state"))
        repo = _view_repo(root / "repo")
        base = root / "state"
        written = rng.randint(1, 3)
        for index in range(written):
            day = _utc_day(rng.choice((-12, -3, 0, 0, 0)))
            _seed_run(
                repo,
                label=f"prop-{case}-{index}",
                workflow=rng.choice(("implement", "fix", "review")),
                created_at=f"{day}T{index + 9:02d}:00:00Z",
                status=rng.choice((state_mod.SUCCEEDED, state_mod.SUCCEEDED, state_mod.FAILED)),
                stages=[
                    _view_stage(
                        "s",
                        model=rng.choice((OPUS, HAIKU)),
                        cost=rng.choice(_PROPERTY_COSTS),
                        tokens=rng.choice((10, 100)),
                        duration=rng.choice((1.0, 5.0)),
                        day=day,
                    )
                ],
            )

        by = rng.choice(tuple(report.STATS_GROUPINGS))
        metric = rng.choice((*report.STATS_METRICS, report.STATS_METRIC_ALL))
        first = _invoke(repo, "stats", "--by", by, "--metric", metric, "--json")
        other = _invoke(
            repo,
            "stats",
            "--by",
            rng.choice(tuple(report.STATS_GROUPINGS)),
            "--metric",
            rng.choice((*report.STATS_METRICS, report.STATS_METRIC_ALL)),
            "--json",
        )
        assert first.exit_code == 0, (case, first.output)
        assert other.exit_code == 0, (case, other.output)
        assert first.stdout == other.stdout, case

        conn = sqlite3.connect(obs.db_path(base))
        try:
            expected = obs.stats(conn).to_dict()
            assert json.loads(first.stdout) == expected, case
            assert obs.run_count(conn) == written, case
        finally:
            conn.close()

        text = _invoke(repo, "stats", "--by", by, "--metric", metric)
        assert text.exit_code == 0, (case, text.output)
        lines = text.stdout.splitlines()
        assert lines[0] == f"by {by}", case
        if expected[report.STATS_GROUPINGS[by]]:
            assert [line.split()[0] for line in lines[1:]] == [
                group["key"] for group in expected[report.STATS_GROUPINGS[by]]
            ], case

        recorded = _state_json_bytes(base)
        summary = _invoke(repo, "summary")
        assert summary.exit_code == 0, (case, summary.output)
        assert _state_json_bytes(base) == recorded


def test_runs_help_and_unknown_action_name_the_observability_actions(
    tmp_path: Path, monkeypatch
) -> None:
    """Requirement 1: the flat command advertises both actions and diagnoses unknown ones.

    The help is read through :func:`_plain_help`, never raw: Typer forces its rich console
    into terminal mode when it sees ``GITHUB_ACTIONS``/``FORCE_COLOR`` (``rich_utils``), and
    painted output splits an option spelling across escapes
    (``\x1b[1m-\x1b[0m\x1b[1m-by``), so a raw ``"--by" in stdout`` assertion passes on a
    laptop and fails in CI (PR #292's check).
    """
    help_text = _plain_help(["runs"])
    assert "list | show | resume | summary | stats | failures | sync" in help_text
    assert "--by" in help_text
    assert "--metric" in help_text
    assert "--since" in help_text
    assert "--until" in help_text
    assert "--reason" in help_text
    assert "--full" in help_text
    assert "--json" in help_text

    _, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    unknown = _invoke(alpha, "nonsense")
    assert unknown.exit_code == EXIT_USAGE, unknown.output
    assert unknown.stdout == ""
    assert unknown.stderr == (
        "unknown action: nonsense "
        "(expected list | show | resume | summary | stats | failures | sync)\n"
    )


# --------------------------------------------------------------------------- #
# `aidw dashboard` — the flat action surface and the guarded extra
# (10-OB4.1, docs/specs/run-observability.md §6.3, §9, §11 AC-11, §17 Z112(d)/(g))
# --------------------------------------------------------------------------- #


def _missing_textual() -> object:
    """The guard's own failure, constructed the way ``import textual`` raises it."""
    raise ModuleNotFoundError("No module named 'textual'", name="textual")


def test_dashboard_is_a_flat_command_whose_default_is_the_tui() -> None:
    """§6.3/Z112(g): one flat command, an optional action defaulting to the TUI.

    The flat shape is what keeps `GlobalOptionsGroup`'s top-level-only option map and
    :data:`SUBCOMMANDS`' footnote pin valid — a Typer sub-app would be a second command
    shape neither covers — and the bare form is the whole shipped surface, so its action
    set is empty until OB5.1 adds `serve`.
    """
    from aidw import cli as cli_module

    help_text = _plain_help(["dashboard"])

    assert "[action]" in help_text
    assert "--repo" in help_text  # the global footnote still rides every subcommand
    assert cli_module.DASHBOARD_ACTIONS == ()


@pytest.mark.parametrize("action", ["serve", "tui", "http", "open", "nonsense"])
def test_an_unknown_dashboard_action_is_the_exit_two_usage_error(
    tmp_path: Path, action: str
) -> None:
    """Requirements 3: any action this build does not implement is argv misuse, exit 2.

    The expected set is **empty** in this task, so the message names no token at all — not
    `serve` (OB5.1's, and naming it would promise an unimplemented action) and not any
    self-invented synonym. The assertions below are over the whole string, so a message that
    merely added the right words beside a stray token would still fail.
    """
    _init_repo(tmp_path)

    result = runner.invoke(app, ["--repo", str(tmp_path), "dashboard", action])

    assert result.exit_code == EXIT_USAGE, result.output
    assert result.stdout == ""
    message = result.stderr.strip()
    assert message.startswith(f"unknown action: {action}")
    # The *expected set* is the part after the echo of what the operator typed: with no
    # action implemented it may name no token at all, only the bare command's form.
    expected_part = message.split("(expected", 1)[1]
    for token in ("serve", "tui", "http", "open", "list", "summary"):
        assert token not in expected_part.lower(), (token, message)
    assert "no action" in expected_part
    assert "`aidw dashboard`" in expected_part
    assert "Traceback" not in result.stderr


def test_the_core_cli_runs_with_the_tui_import_guarded(
    tmp_path: Path, monkeypatch, fake_external_clis: None
) -> None:  # noqa: ARG001
    """§9/Z112(d): only the dashboard action needs `textual`; the core CLI imports without it.

    The guard is monkeypatched rather than the extra uninstalled (Z112(c), §12): the dev group
    always carries `textual`. With the guard failing, every other command still runs — the
    proof that the import is inside the action and not at module scope — while `dashboard`
    itself is the one stderr line plus exit 1 an unusable environment owes.
    """
    from aidw import cli as cli_module

    _init_repo(tmp_path)
    monkeypatch.setattr(cli_module, "_dashboard_module", _missing_textual)

    version = runner.invoke(app, ["version"])
    assert version.exit_code == 0, version.output
    doctor = runner.invoke(app, ["--repo", str(tmp_path), "runs", "list"])
    assert doctor.exit_code == 0, doctor.output

    guarded = runner.invoke(app, ["--repo", str(tmp_path), "dashboard"])
    assert guarded.exit_code == EXIT_STAGE_FAILURE, guarded.output
    assert guarded.stdout == ""
    lines = [line for line in guarded.stderr.splitlines() if line.strip()]
    # One line names the extra and its install command (a state-root *warning* `_roots()`
    # raises for this single-checkout fixture may precede it, which is unrelated output).
    assert lines[-1] == cli_module.MISSING_TUI_MESSAGE
    assert sum(1 for line in lines if "tui" in line) == 1
    assert "pip install" in lines[-1]
    assert "aidt[tui]" in lines[-1]
    assert "Traceback" not in guarded.stderr


def test_the_tui_guard_matches_only_an_absent_textual_not_a_defect_inside_it() -> None:
    """PR #305 #309: the absent-extra test, exactly — never the error message text.

    The pre-fix guard also accepted ``"textual" in str(error)``, so an ``ImportError``
    *raised from a present* ``textual`` (``from textual.widgets import BadName`` —
    ``ImportError("cannot import name 'Foo' from 'textual.widgets'")``) was reported
    as the missing extra at exit 1 instead of keeping its traceback (Z94). Only the
    ``ModuleNotFoundError`` whose missing name is ``textual`` itself is the environment;
    everything else is a bug in code.
    """
    from aidw import cli as cli_module

    # The absent extra, first-party and deep: both are the environment.
    assert cli_module._is_missing_textual(
        ModuleNotFoundError("No module named 'textual'", name="textual")
    )
    assert cli_module._is_missing_textual(
        ModuleNotFoundError("No module named 'textual.widgets'", name="textual.widgets")
    )

    # A defect inside the present package is not the extra: no translation, keep the
    # traceback. The old `"textual" in str(error)` fallback ate exactly these.
    assert not cli_module._is_missing_textual(
        ImportError(
            "cannot import name 'NoSuchWidget' from 'textual.widgets'",
            name="textual.widgets",
        )
    )
    assert not cli_module._is_missing_textual(
        ImportError("textual blew up", name="textual.widgets")
    )
    assert not cli_module._is_missing_textual(
        ModuleNotFoundError("No module named 'aidw.reports'", name="aidw.reports")
    )


def test_a_defect_inside_textual_keeps_its_traceback_behind_the_dashboard(
    tmp_path: Path, monkeypatch, fake_external_clis: None
) -> None:  # noqa: ARG001
    """PR #305 #309: an internal textual ``ImportError`` raises, never the exit-1 refusal.

    The monkeypatched guard raises the failure ``from textual.widgets import NoSuchWidget``
    produces (Z112(c), §12): the dev group always carries ``textual``, so the real path
    cannot be produced by uninstalling. Pre-fix, ``dashboard`` swallowed it behind
    :data:`MISSING_TUI_MESSAGE` and exit 1 — the exact defect the narrow guard repairs.
    """
    from aidw import cli as cli_module

    _init_repo(tmp_path)

    def _broken_textual() -> object:
        """The guard's own failure, constructed the way a present ``textual`` raises it."""
        raise ImportError(
            "cannot import name 'NoSuchWidget' from 'textual.widgets'",
            name="textual.widgets",
        )

    monkeypatch.setattr(cli_module, "_dashboard_module", _broken_textual)

    guarded = runner.invoke(app, ["--repo", str(tmp_path), "dashboard"])

    assert isinstance(guarded.exception, ImportError), guarded.output
    assert "cannot import name" in str(guarded.exception)
    assert "NoSuchWidget" in str(guarded.exception)
    assert cli_module.MISSING_TUI_MESSAGE not in guarded.stderr


def _module_scope_textual_imports() -> set[str]:
    """Every module under ``aidw/`` that imports ``textual`` at module scope.

    Scanned on the AST rather than by grep so ``import textual.x`` and ``from textual import
    x`` are the same finding, and module scope only: the CLI's guarded import lives inside a
    function, where it costs the core install nothing.
    """
    offenders: set[str] = set()
    for path in sorted(toolkit_root().joinpath("aidw").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            if any(name.split(".")[0] == "textual" for name in names):
                offenders.add(path.name)
    return offenders


def test_only_the_tui_module_imports_textual_at_module_scope() -> None:
    """AC-8/§9: the optional extra is imported in exactly one module — the TUI's."""
    assert _module_scope_textual_imports() == {"dashboard.py"}


def test_a_plain_cli_import_never_loads_the_tui_module() -> None:
    """§9: ``import aidw.cli`` does not drag ``aidw.dashboard`` (nor, therefore, `textual`).

    Checked in a fresh interpreter because this suite imports the TUI itself: the question is
    what a plain ``aidw`` invocation loads.
    """
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, aidw.cli; print('aidw.dashboard' in sys.modules)",
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stdout.strip() == "False"


def test_stats_repo_slug_filter_does_not_change_global_target_resolution(
    tmp_path: Path, monkeypatch
) -> None:
    """Requirement 3: ``runs --repo`` is a stats slug filter, not a target path."""
    _, _, beta, _ = _seed_view_tree(tmp_path, monkeypatch)

    result = _invoke(beta, "stats", "--by", "workflow", "--repo", "alpha")

    assert result.exit_code == 0, result.output
    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        "by workflow",
        "  fix  cost=$0.0625  tokens=50  duration=7s",
        "  implement  cost=$0.1875  tokens=120  duration=15s",
    ]


@pytest.mark.parametrize(
    "action", ["list", "show", "resume", "summary", "sync", "failures", "stats"]
)
def test_shared_runs_view_options_remain_parseable_on_non_stats_actions(
    tmp_path: Path, monkeypatch, action: str
) -> None:
    """Requirement 2/Z108(e): shared options are optional until the action validates them.

    Every option of the flat command is accepted by every action: `--reason`/`--full` are
    read only by `failures`/`sync` (accepted-and-unread elsewhere, the Z108(e) precedent),
    and `--by`/`--metric` are validated only by `stats`. A Typer ``Choice`` on any of them
    would fail the other actions at parse time, which is why each is optional here.
    """
    _, alpha, _, runs = _seed_view_tree(tmp_path, monkeypatch)
    tail = [action]
    if action == "show":
        tail.append(runs["a1"].run_id)
    elif action == "resume":
        tail.append("not-a-real-run")
    if action == "stats":
        tail.extend(["--by", "model", "--metric", "cost"])
    tail.extend(["--since", "2000-01-01", "--until", "2099-12-31"])
    if action != "stats":
        # Accepted-and-unread on the non-owning actions (`summary` ignores them, Z108(e)).
        tail.extend(["--by", "model", "--metric", "cost"])
    if action != "failures":
        tail.extend(["--reason", "gate-red"])
    if action != "sync":
        tail.append("--full")

    result = _invoke(alpha, *tail)

    assert "Missing option" not in result.stderr
    assert "No such option" not in result.stderr
    assert "Traceback" not in result.stderr
    if action == "resume":
        assert result.exit_code == EXIT_USAGE
        assert "wired per-workflow" in result.stderr
    else:
        assert result.exit_code == 0, result.output


# --------------------------------------------------------------------------- #
# 10-OB3.2: `runs failures`/`sync` and the `list`/`show` `--json` surfaces
# (docs/specs/run-observability.md §6.2, §7.1, §9, §11 AC-3/AC-5/AC-9/AC-10, §17 Z109)
# --------------------------------------------------------------------------- #


def _denied_gate(mechanism: str = "human") -> state_mod.GateRecord:
    """A person's denied approval gate — §3.2's `human-denied` signal, which lives in `gates`."""
    return state_mod.GateRecord(
        name="approve-task-prompt",
        decision="denied",
        mechanism=mechanism,
        at="2026-12-08T09:00:00Z",
    )


def _failed_stage(name: str = "reviewer") -> state_mod.StageRecord:
    """A failed stage — §3.2's `stage-error` signal and the failures detail's stage source."""
    return state_mod.StageRecord(
        name=name,
        agent="code-reviewer",
        model=OPUS,
        status=state_mod.FAILED,
        exit_code=1,
        stop_reason="stop",
    )


def _seed_failures_tree(
    tmp_path: Path, monkeypatch
) -> tuple[Path, Path, dict[str, state_mod.RunState]]:
    """One repo with every reason-carrying outcome, two exclusions and three distinct days.

    Hand-calculated from §3.2's predicates: a red gate outcome is `gate-red`, a person's
    denied gate is `human-denied`, an ``aborted`` record carries its own word, a ``running``
    record with no live lock is `interrupted` (§3.1) and a failed run whose stage is failed is
    `stage-error`. The ``succeeded`` run is the "runs present, nothing failed" case, and the
    index supplies a stage/gate detail only where the evidence exists (`gate suite`,
    `stage reviewer`); `human-denied`'s evidence lives in ``gates``/``pr`` and has none.
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    alpha = _view_repo(tmp_path / "alpha")
    today, yesterday, three_days = _utc_day(0), _utc_day(-1), _utc_day(-3)
    runs = {
        "ok": _seed_run(
            alpha,
            label="10-OB3.2-ok",
            workflow="implement",
            created_at=f"{today}T08:00:00Z",
        ),
        "gate": _seed_run(
            alpha,
            label="10-OB3.2-gate",
            workflow="review",
            created_at=f"{today}T09:00:00Z",
            status=state_mod.FAILED,
            gate_outcomes=[_red_gate()],
        ),
        "human": _seed_run(
            alpha,
            label="10-OB3.2-human",
            workflow="implement",
            created_at=f"{yesterday}T09:00:00Z",
            status=state_mod.BLOCKED,
            gates=[_denied_gate()],
        ),
        "abort": _seed_run(
            alpha,
            label="10-OB3.2-abort",
            workflow="fix",
            created_at=f"{yesterday}T10:00:00Z",
            status=state_mod.ABORTED,
        ),
        "dead": _seed_run(
            alpha,
            label="10-OB3.2-dead",
            workflow="implement",
            created_at=f"{three_days}T09:00:00Z",
            status=state_mod.RUNNING,
        ),
        "stage": _seed_run(
            alpha,
            label="10-OB3.2-stage",
            workflow="review",
            created_at=f"{three_days}T10:00:00Z",
            status=state_mod.FAILED,
            stages=[_failed_stage()],
        ),
    }
    return tmp_path / "state", alpha, runs


def _indexed_run_count(base: Path) -> int:
    """How many runs the index holds — the proof that a lazy sync actually ran."""
    conn = sqlite3.connect(obs.db_path(base))
    try:
        return obs.run_count(conn)
    finally:
        conn.close()


def _group_headers(stdout: str) -> list[str]:
    """`failures`' group header lines: every line that is not an indented run row."""
    return [line for line in stdout.splitlines() if not line.startswith("  ")]


def test_runs_failures_groups_the_reason_carrying_runs_with_their_detail(
    tmp_path: Path, monkeypatch
) -> None:
    """AC-3/Z109(1)-(2): one header per reason group, in the view's order, with the detail.

    Hand-calculated from the seed: the groups ascend by reason — ``aborted``, ``gate-red``,
    ``human-denied``, ``interrupted``, ``stage-error`` — the succeeded run is absent entirely,
    and only the two runs whose evidence ``stages``/``gate_outcomes`` index name a failing
    gate or stage. The ``interrupted`` row is a ``running`` record with no live lock (§3.1).
    """
    _, alpha, runs = _seed_failures_tree(tmp_path, monkeypatch)

    result = _invoke(alpha, "failures")

    assert result.exit_code == 0, result.output
    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        "aborted: 1",
        f"  alpha  {runs['abort'].run_id}  fix  aborted (aborted)",
        "gate-red: 1",
        f"  alpha  {runs['gate'].run_id}  review  failed (gate-red)  gate suite",
        "human-denied: 1",
        f"  alpha  {runs['human'].run_id}  implement  blocked (human-denied)",
        "interrupted: 1",
        f"  alpha  {runs['dead'].run_id}  implement  interrupted (interrupted)",
        "stage-error: 1",
        f"  alpha  {runs['stage'].run_id}  review  failed (stage-error)  stage reviewer",
    ]
    assert runs["ok"].run_id not in result.stdout


def test_runs_failures_never_lists_a_live_running_run(
    tmp_path: Path, monkeypatch
) -> None:
    """§8/AC-4: a ``running`` record whose worktree lock is held belongs to active, not here.

    The literal non-``succeeded`` scan this view must not perform would show it with an
    empty reason; calling the shipped ``failures`` query excludes it by construction
    (Z105(d), Z109(1)).
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    alpha = _view_repo(tmp_path / "alpha")
    state_root = _runs_root(alpha).parent

    with lock.acquire(state_root, alpha):
        live = _seed_run(
            alpha,
            label="10-OB3.2-live",
            workflow="implement",
            created_at=f"{_utc_day(0)}T11:00:00Z",
            status=state_mod.RUNNING,
        )
        result = _invoke(alpha, "failures")

    assert result.exit_code == 0, result.output
    assert result.stdout == "no failures\n"
    assert live.run_id not in result.stdout


def test_runs_failures_reason_and_inclusive_day_bounds_select_rows(
    tmp_path: Path, monkeypatch
) -> None:
    """§7.1/Z105(f)/Z109(4): the filters select rows, and both day bounds are inclusive.

    ``--until <yesterday>`` keeps that whole day (the ``aborted`` and ``human-denied`` runs)
    and drops today's ``gate-red``; ``--since <yesterday>`` drops the three-days-ago pair;
    the two bounds together keep exactly yesterday. ``--reason`` selects one reason.
    """
    _, alpha, _ = _seed_failures_tree(tmp_path, monkeypatch)
    yesterday = _utc_day(-1)

    until = _invoke(alpha, "failures", "--until", yesterday)
    since = _invoke(alpha, "failures", "--since", yesterday)
    both = _invoke(alpha, "failures", "--since", yesterday, "--until", yesterday)
    reason = _invoke(alpha, "failures", "--reason", "gate-red")

    for result in (until, since, both, reason):
        assert result.exit_code == 0, result.output
    assert _group_headers(until.stdout) == [
        "aborted: 1",
        "human-denied: 1",
        "interrupted: 1",
        "stage-error: 1",
    ]
    assert _group_headers(since.stdout) == [
        "aborted: 1",
        "gate-red: 1",
        "human-denied: 1",
    ]
    assert _group_headers(both.stdout) == ["aborted: 1", "human-denied: 1"]
    assert _group_headers(reason.stdout) == ["gate-red: 1"]


def test_runs_failures_distinguishes_no_runs_from_no_failures(
    tmp_path: Path, monkeypatch
) -> None:
    """§6.2/Z109(2)/Z108(d): "nothing was recorded" is not "nothing failed".

    The empty-root branch is keyed on ``run_count`` — never on the group list — so a root
    full of successful runs prints ``no failures``. ``--json`` keeps one shape either way:
    the (here empty) filtered view dict, never prose.
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    alpha = _view_repo(tmp_path / "alpha")

    empty = _invoke(alpha, "failures")
    assert empty.exit_code == 0, empty.output
    assert empty.stdout == "no runs\n"
    empty_json = _invoke(alpha, "failures", "--json")
    assert empty_json.exit_code == 0, empty_json.output
    assert json.loads(empty_json.stdout) == {"groups": []}

    _seed_run(
        alpha,
        label="10-OB3.2-clean",
        workflow="implement",
        created_at=f"{_utc_day(0)}T09:00:00Z",
        stages=[_view_stage("test", model=OPUS, cost=0.125, tokens=10, duration=5.0, day=_utc_day(0))],
    )
    clean = _invoke(alpha, "failures")
    assert clean.exit_code == 0, clean.output
    assert clean.stdout == "no failures\n"
    clean_json = _invoke(alpha, "failures", "--json")
    assert json.loads(clean_json.stdout) == {"groups": []}


def test_runs_failures_json_is_the_filtered_view_dict(
    tmp_path: Path, monkeypatch
) -> None:
    """AC-3/Z109(3)/§7.1: the full ``FailuresView`` dict of the **filtered** query.

    A row-selecting filter (``--reason``/``--since``/``--until``) is applied to the JSON
    too — unlike ``stats``'s presentation selectors — and the dict is the shipped
    ``to_dict()`` whole, detail objects included.
    """
    base, alpha, _ = _seed_failures_tree(tmp_path, monkeypatch)

    full = _invoke(alpha, "failures", "--json")
    filtered = _invoke(alpha, "failures", "--reason", "gate-red", "--json")
    assert full.exit_code == 0, full.output
    assert filtered.exit_code == 0, filtered.output

    conn = sqlite3.connect(obs.db_path(base))
    try:
        assert json.loads(full.stdout) == obs.failures(conn).to_dict()
        assert json.loads(filtered.stdout) == obs.failures(conn, reason="gate-red").to_dict()
    finally:
        conn.close()

    payload = json.loads(filtered.stdout)
    assert payload != json.loads(full.stdout)  # the filter selected rows
    assert [group["reason"] for group in payload["groups"]] == ["gate-red"]
    assert payload["groups"][0]["count"] == 1
    assert payload["groups"][0]["runs"][0]["detail"] == {
        "source": obs.DETAIL_GATE,
        "name": "suite",
        "status": state_mod.GATE_FAILED,
    }


def test_runs_failures_accepts_the_reserved_reason_that_matches_nothing(
    tmp_path: Path, monkeypatch
) -> None:
    """Z85(b)/Z109(4): `preflight-refused` is in the vocabulary but no writer records it."""
    _, alpha, _ = _seed_failures_tree(tmp_path, monkeypatch)

    result = _invoke(alpha, "failures", "--reason", "preflight-refused")

    assert result.exit_code == 0, result.output
    assert result.stdout == "no failures\n"


def test_runs_failures_reason_refusal_names_the_whole_vocabulary(
    tmp_path: Path, monkeypatch
) -> None:
    """Z109(4)/Z105(iv): an unknown reason is exit 2 naming the set, never an empty view.

    The expected set is sorted `aidw.outcome.REASONS`, so the message and the validator
    cannot disagree, and the reserved reason is named too.
    """
    _, alpha, _ = _seed_failures_tree(tmp_path, monkeypatch)

    result = _invoke(alpha, "failures", "--reason", "gate_red")

    assert result.exit_code == EXIT_USAGE, result.output
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    assert result.stderr.splitlines() == [
        "invalid --reason: gate_red "
        "(expected aborted | author-blocked | gate-red | human-denied | interrupted | "
        "no-output | preflight-refused | provider-error | review-blocked | stage-error | "
        "test-failed | unknown)"
    ]


def test_runs_sync_prints_one_counts_line_and_exits_zero(
    tmp_path: Path, monkeypatch
) -> None:
    """AC-9/Z109(5): one ``SyncResult`` counts line, exit 0, no stderr.

    Hand-calculated: the first sync indexes the seed's four runs; with every ``state.json``
    older than the stored stamp §4.1's mtime rule skips all four; a deleted run directory
    drops one run's rows; and ``--full`` rescans the remaining three.
    """
    base, alpha, _, runs = _seed_view_tree(tmp_path, monkeypatch)

    first = _invoke(alpha, "sync")
    assert first.exit_code == 0, first.output
    assert first.stdout.splitlines() == [
        "synced=4 skipped=0 unreadable=0 removed_runs=0 removed_repos=0"
    ]
    assert first.stderr == ""

    past = time.time() - 3600
    for path in base.glob("*/runs/*/state.json"):
        os.utime(path, (past, past))
    second = _invoke(alpha, "sync")
    assert second.exit_code == 0, second.output
    assert second.stdout.splitlines() == [
        "synced=0 skipped=4 unreadable=0 removed_runs=0 removed_repos=0"
    ]

    shutil.rmtree(_runs_root(alpha) / runs["a2"].run_id)
    third = _invoke(alpha, "sync")
    assert third.exit_code == 0, third.output
    assert third.stdout.splitlines() == [
        "synced=0 skipped=3 unreadable=0 removed_runs=1 removed_repos=0"
    ]

    forced = _invoke(alpha, "sync", "--full")
    assert forced.exit_code == 0, forced.output
    assert forced.stdout.splitlines() == [
        "synced=3 skipped=0 unreadable=0 removed_runs=0 removed_repos=0"
    ]


def test_runs_sync_exits_zero_with_a_damaged_run_and_names_the_count(
    tmp_path: Path, monkeypatch
) -> None:
    """§9/Z109(5): one damaged directory must not make every explicit sync fail.

    The count rides on stderr (§9's note) while stdout stays the one counts line and the
    exit stays 0 — the delete-safe-cache property that also lets a view proceed.
    """
    base, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    damaged = base / "alpha" / "runs" / "20261130T000000Z-10-OB3.2-damaged-implement"
    damaged.mkdir(parents=True)
    (damaged / "state.json").write_text("{not json", encoding="utf-8")

    result = _invoke(alpha, "sync")

    assert result.exit_code == 0, result.output
    assert result.stdout.splitlines() == [
        "synced=4 skipped=0 unreadable=1 removed_runs=0 removed_repos=0"
    ]
    assert result.stderr.splitlines() == [
        "note: 1 run(s) could not be read and are left out of the index"
    ]


def test_runs_sync_exits_one_when_a_peer_holds_the_lock(
    tmp_path: Path, monkeypatch
) -> None:
    """AC-9/§9/Z109(5): an explicit sync never takes the stale read a view takes.

    Publishing the rebuild is the command's whole job, so a peer holding the lock past the
    bounded wait is exit 1 naming the lock — and nothing is rebuilt.
    """
    base, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    monkeypatch.setattr(obs, "SYNC_LOCK_TIMEOUT_SECONDS", 0.05)

    fd = os.open(obs.db_lock_path(base), os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stalled = _invoke(alpha, "sync")
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)

    assert stalled.exit_code == EXIT_STAGE_FAILURE, stalled.output
    assert stalled.stdout == ""
    assert "Traceback" not in stalled.stderr
    assert str(obs.db_lock_path(base)) in stalled.stderr
    assert "another sync held" in stalled.stderr
    assert not obs.db_path(base).exists()  # nothing was rebuilt behind the peer's lock


def _renamed_column_is_gone(base: Path) -> bool:
    """The repaired index carries ``runs.cost_usd`` and no trace of the hand rename."""
    conn = sqlite3.connect(obs.db_path(base))
    try:
        columns = [str(row[1]) for row in conn.execute("PRAGMA table_info(runs)")]
    finally:
        conn.close()
    return "cost_usd" in columns and "cost_usd_moved" not in columns


def test_runs_sync_rebuilds_a_cache_whose_column_was_renamed(
    tmp_path: Path, monkeypatch
) -> None:
    """§9/Z111: `runs sync` — the operator's recovery path — heals a drifted cache.

    Before Z111 the write path could not see this damage: the tables and
    ``meta.schema_version`` were current, so ``CREATE TABLE IF NOT EXISTS`` was a no-op and
    the rebuild died on ``table runs has no column named cost_usd`` — leaving `rm
    observability.db` as the only exit. The column set is now checked on open against the
    same source the DDL and every INSERT derive from, so the delete-safe whole-file
    replacement a corrupt file gets applies here too, with and without ``--full``.
    """
    base, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    before = _invoke(alpha, "summary")
    assert before.exit_code == 0

    conn = sqlite3.connect(obs.db_path(base))
    try:
        conn.execute("ALTER TABLE runs RENAME COLUMN cost_usd TO cost_usd_moved")
        conn.commit()
    finally:
        conn.close()
    for path in base.glob("*/runs/*/state.json"):
        os.utime(path, (time.time(), time.time()))
    assert obs.is_stale(base) is True  # the rebuild is due, and now it can repair the cache

    for argv in (("sync",), ("sync", "--full")):
        result = _invoke(alpha, *argv)
        assert result.exit_code == 0, (argv, result.output)
        assert result.stdout.startswith("synced="), (argv, result.output)
        assert "unreadable=0" in result.stdout, (argv, result.output)
        assert result.stderr == "", argv
        assert _renamed_column_is_gone(base), (argv, result.output)

    # The repaired index answers with the numbers the pre-damage one printed.
    healed = _invoke(alpha, "summary")
    assert healed.exit_code == 0, healed.output
    assert healed.stdout == before.stdout


def test_runs_list_json_is_the_pinned_row_shape(tmp_path: Path, monkeypatch) -> None:
    """AC-10/Z109(7)+(i): one ``{"runs": [...]}`` object of five-field rows.

    Hand-calculated from the seed: ``reason`` is ``null`` exactly where the text column is a
    bare outcome (``succeeded``), and ``branch`` is ``null`` where the text form prints
    ``-`` for an unrecorded branch. The rows are in ``list_runs`` order — the order the text
    form prints — and an empty root is the empty object, never the ``no runs`` line.
    """
    _, alpha, _, runs = _seed_view_tree(tmp_path, monkeypatch)
    aborted = _seed_run(
        alpha,
        label="10-OB3.2-aborted",
        workflow="fix",
        created_at=f"{_utc_day(0)}T22:00:00Z",
        status=state_mod.ABORTED,
    )
    bare = _seed_run(
        alpha,
        label="10-OB3.2-bare",
        workflow="fix",
        created_at=f"{_utc_day(0)}T23:00:00Z",
    )
    bare.git = {}
    state_mod.save(_runs_root(alpha) / bare.run_id, bare)

    text = _invoke(alpha, "list")
    payload = _invoke(alpha, "list", "--json")

    assert payload.exit_code == 0, payload.output
    assert payload.stderr == ""
    document = json.loads(payload.stdout)
    assert list(document) == ["runs"]
    rows = document["runs"]
    assert all(
        set(row) == {"run_id", "workflow", "outcome", "reason", "branch"} for row in rows
    )
    assert {row["run_id"]: row for row in rows} == {
        runs["a1"].run_id: {
            "run_id": runs["a1"].run_id,
            "workflow": "implement",
            "outcome": "succeeded",
            "reason": None,
            "branch": "10-OB3.1-a1",
        },
        runs["a2"].run_id: {
            "run_id": runs["a2"].run_id,
            "workflow": "fix",
            "outcome": "succeeded",
            "reason": None,
            "branch": "10-OB3.1-a2",
        },
        aborted.run_id: {
            "run_id": aborted.run_id,
            "workflow": "fix",
            "outcome": "aborted",
            "reason": "aborted",
            "branch": "10-OB3.2-aborted",
        },
        bare.run_id: {
            "run_id": bare.run_id,
            "workflow": "fix",
            "outcome": "succeeded",
            "reason": None,
            "branch": None,
        },
    }
    # `list_runs` order: the JSON rows and the text rows are the same sequence.
    assert [row["run_id"] for row in rows] == [
        line.split()[0] for line in text.stdout.splitlines()
    ]
    # The two null rules are the text form's own: `-` for the unrecorded branch, and the
    # parenthetical exactly where `reason` is not null.
    assert any(line.endswith("  -") for line in text.stdout.splitlines())
    assert (
        f"{aborted.run_id}  fix  aborted (aborted)  10-OB3.2-aborted"
        in text.stdout.splitlines()
    )


def test_runs_list_json_on_an_empty_root_is_the_empty_object(
    tmp_path: Path, monkeypatch
) -> None:
    """AC-10/Z109(7): ``{"runs": []}``, never the ``no runs`` prose line."""
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    alpha = _view_repo(tmp_path / "alpha")

    result = _invoke(alpha, "list", "--json")

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {"runs": []}
    assert _invoke(alpha, "list").stdout == "no runs\n"


def test_runs_show_json_is_the_structured_mirror_of_the_text(
    tmp_path: Path, monkeypatch
) -> None:
    """AC-10/Z109(8)+(ii): five top-level fields, the gates trio, ``GateOutcome``'s own set.

    The stage objects are ``dataclasses.asdict`` of the loaded record — the field set is
    ``StageRecord``'s, not an author-picked subset — and ``gate_outcomes`` are the whole
    ``GateOutcome``, ``exit_code`` included even though ``verification.describe`` omits it.
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    alpha = _view_repo(tmp_path / "alpha")
    today = _utc_day(0)
    gates = [
        state_mod.GateRecord(
            name="approve-task-prompt",
            decision="approved",
            mechanism="human",
            at=f"{today}T08:00:00Z",
        )
    ]
    run = _seed_run(
        alpha,
        label="10-OB3.2-show",
        workflow="implement",
        created_at=f"{today}T09:00:00Z",
        status=state_mod.FAILED,
        stages=[
            _view_stage("test", model=OPUS, cost=0.125, tokens=10, duration=5.0, day=today)
        ],
        gates=gates,
        gate_outcomes=[_red_gate()],
    )

    shown = _invoke(alpha, "show", run.run_id)
    payload = _invoke(alpha, "show", run.run_id, "--json")

    assert shown.exit_code == 0, shown.output
    assert payload.exit_code == 0, payload.output
    assert payload.stderr == ""
    data = json.loads(payload.stdout)
    assert list(data) == [
        "run_id",
        "workflow",
        "outcome",
        "reason",
        "branch",
        "stages",
        "gates",
        "gate_outcomes",
    ]
    assert {key: data[key] for key in ("run_id", "workflow", "outcome", "reason", "branch")} == {
        "run_id": run.run_id,
        "workflow": "implement",
        "outcome": "failed",
        "reason": "gate-red",
        "branch": "10-OB3.2-show",
    }
    loaded = state_mod.find_run(_runs_root(alpha), run.run_id)
    assert loaded is not None
    assert data["stages"] == [dataclasses.asdict(stage) for stage in loaded.stages]
    assert set(data["stages"][0]) == {
        field.name for field in dataclasses.fields(state_mod.StageRecord)
    }
    assert data["gates"] == [
        {"name": "approve-task-prompt", "decision": "approved", "mechanism": "human"}
    ]
    assert data["gate_outcomes"] == [
        dataclasses.asdict(outcome) for outcome in loaded.gate_outcomes
    ]
    assert data["gate_outcomes"][0]["exit_code"] == 1
    # The text form is unchanged beside it, and it renders no exit code for the outcome.
    assert f"status:   failed (gate-red)" in shown.stdout
    assert "  gate approve-task-prompt: approved (human)" in shown.stdout
    assert "exit" not in shown.stdout


def test_runs_show_json_serialises_the_post_recovery_stage_fields(
    tmp_path: Path, monkeypatch
) -> None:
    """Trap/Z109(8)/AC-5: the Pi-log recovery runs *before* serialization.

    A record written before ``tool_seconds``/``tool_breakdown`` existed still has Pi's
    per-call ``durationMs`` in its stage log. The JSON stage carries the recovered values the
    text shows, the key inventory stays ``StageRecord``'s, and no ``state.json`` byte moves —
    the recovery is display-only.
    """
    monkeypatch.setenv("AIDW_STATE_DIR", str(tmp_path / "state"))
    alpha = _view_repo(tmp_path / "alpha")
    run = _seed_run(
        alpha,
        label="10-OB3.2-old",
        workflow="implement",
        created_at=f"{_utc_day(0)}T09:00:00Z",
        stages=[
            state_mod.StageRecord(
                name="test",
                agent="tester",
                model=OPUS,
                status=state_mod.SUCCEEDED,
                duration_seconds=100.0,
                generation_seconds=10.0,
                log="stages/test.jsonl",
            )
        ],
    )
    stages = _runs_root(alpha) / run.run_id / "stages"
    stages.mkdir(parents=True)
    (stages / "test.jsonl").write_text(
        "\n".join(
            json.dumps(
                {
                    "type": "tool_execution_end",
                    "toolCallId": call,
                    "toolName": name,
                    "durationMs": millis,
                }
            )
            for call, name, millis in (("a", "read", 42000), ("b", "bash", 8000))
        )
        + "\n",
        encoding="utf-8",
    )
    state_json = _runs_root(alpha) / run.run_id / "state.json"
    recorded = state_json.read_bytes()

    shown = _invoke(alpha, "show", run.run_id)
    payload = _invoke(alpha, "show", run.run_id, "--json")

    assert shown.exit_code == 0, shown.output
    assert payload.exit_code == 0, payload.output
    assert "timing: ai=50s tools=50s" in shown.stdout
    assert "tools:  read=42s bash=8s" in shown.stdout
    (stage,) = json.loads(payload.stdout)["stages"]
    # The stored record has neither field; the JSON carries the recovered ones.
    assert stage["tool_seconds"] == 50.0
    assert stage["tool_breakdown"] == {"read": 42.0, "bash": 8.0}
    assert set(stage) == {
        field.name for field in dataclasses.fields(state_mod.StageRecord)
    }
    assert state_json.read_bytes() == recorded  # display-only (AC-5)


def test_list_show_and_failures_refresh_a_missing_or_stale_index(
    tmp_path: Path, monkeypatch
) -> None:
    """Z109(6)/§4.1: the lazy sync runs before all three, `list`/`show` best-effort.

    The index is the proof: nothing exists before the first invocation, and a run written
    afterwards is indexed by the next ``list``/``show`` — which render ``state.json`` and
    would look identical without it.
    """
    base, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    assert not obs.db_path(base).exists()

    assert _invoke(alpha, "list").exit_code == 0
    assert _indexed_run_count(base) == 4

    shown_run = _seed_run(
        alpha,
        label="10-OB3.2-shown",
        workflow="fix",
        created_at=f"{_utc_day(0)}T22:00:00Z",
    )
    assert _invoke(alpha, "show", shown_run.run_id).exit_code == 0
    assert _indexed_run_count(base) == 5

    listed_run = _seed_run(
        alpha,
        label="10-OB3.2-listed",
        workflow="review",
        created_at=f"{_utc_day(0)}T23:00:00Z",
        status=state_mod.FAILED,
        gate_outcomes=[_red_gate()],
    )
    failure = _invoke(alpha, "failures")
    assert failure.exit_code == 0, failure.output
    assert _indexed_run_count(base) == 6
    # The freshly synced index is what the failures view renders.
    assert f"  alpha  {listed_run.run_id}  review  failed (gate-red)  gate suite" in failure.stdout


def test_deleting_the_index_reproduces_the_new_query_outputs(
    tmp_path: Path, monkeypatch
) -> None:
    """AC-5: the new query surfaces rebuild a deleted cache without changing the tree."""
    base, alpha, _, runs = _seed_view_tree(tmp_path, monkeypatch)
    recorded = _state_json_bytes(base)

    first = {
        "failures": _invoke(alpha, "failures"),
        "list": _invoke(alpha, "list"),
        "show": _invoke(alpha, "show", runs["a1"].run_id),
    }
    assert all(result.exit_code == 0 for result in first.values())

    for suffix in ("", "-wal", "-shm"):
        Path(f"{obs.db_path(base)}{suffix}").unlink(missing_ok=True)
    assert not obs.db_path(base).exists()

    second = {
        "failures": _invoke(alpha, "failures"),
        "list": _invoke(alpha, "list"),
        "show": _invoke(alpha, "show", runs["a1"].run_id),
    }
    assert all(result.exit_code == 0 for result in second.values())
    for action in first:
        assert second[action].stdout == first[action].stdout
        assert second[action].stderr == first[action].stderr
    assert _state_json_bytes(base) == recorded


def test_list_and_show_render_the_tree_even_when_the_index_cannot_be_used(
    tmp_path: Path, monkeypatch
) -> None:
    """AC-5/§9/Z109(6): an unreadable index or a held lock never fails ``list``/``show``.

    The cache is broken where ``open_db_readonly`` would refuse it (a missing table, current
    version) and the lazy sync is due, so the sync is attempted — under a peer's lock it
    times out, and with the lock released it cannot rebuild the damaged cache. Either way
    the two commands render ``state.json`` unchanged, in silence, and move no
    ``state.json`` byte. The index-backed views are the ones that refuse.
    """
    base, alpha, _, runs = _seed_view_tree(tmp_path, monkeypatch)
    recorded = _state_json_bytes(base)
    listed = _invoke(alpha, "list")
    shown = _invoke(alpha, "show", runs["a1"].run_id)
    assert listed.exit_code == 0, listed.output
    assert shown.exit_code == 0, shown.output

    conn = sqlite3.connect(obs.db_path(base))
    try:
        conn.execute("DROP TABLE stages")
        conn.commit()
    finally:
        conn.close()
    # Make the records newer than the stored stamp, so the lazy sync is due and the held
    # lock is what reroutes it (the #299 sub-second trap).
    stored = _last_sync(base)
    assert stored is not None
    stamp_epoch = datetime.strptime(stored, obs.SYNC_STAMP_FORMAT).replace(
        tzinfo=timezone.utc
    ).timestamp()
    for path in base.glob("*/runs/*/state.json"):
        os.utime(path, (stamp_epoch + 1, stamp_epoch + 1))
    assert obs.is_stale(base) is True

    monkeypatch.setattr(obs, "SYNC_LOCK_TIMEOUT_SECONDS", 0.05)
    fd = os.open(obs.db_lock_path(base), os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        locked_list = _invoke(alpha, "list")
        locked_show = _invoke(alpha, "show", runs["a1"].run_id)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)

    assert locked_list.exit_code == 0, locked_list.output
    assert locked_show.exit_code == 0, locked_show.output
    assert locked_list.stdout == listed.stdout
    assert locked_show.stdout == shown.stdout
    assert locked_list.stderr == ""
    assert locked_show.stderr == ""

    # Released: the sync runs for real and still cannot rebuild the damaged cache. The two
    # readers render anyway — that is the difference between them and `summary`/`stats`.
    rebuilt = _invoke(alpha, "list")
    assert rebuilt.exit_code == 0, rebuilt.output
    assert rebuilt.stdout == listed.stdout
    assert "Traceback" not in rebuilt.stderr
    assert _state_json_bytes(base) == recorded


# --------------------------------------------------------------------------- #
# Seeded property runs for the OB3.2 renderer and the list/show/failures surfaces
# (pinned seed + numRuns; stdlib `random`, no hypothesis in this repo: AGENTS.md "Tests")
# --------------------------------------------------------------------------- #

FAILURES_RENDER_PROPERTY_SEED = 20261212
FAILURES_RENDER_PROPERTY_RUNS = 40

OB32_SURFACE_PROPERTY_SEED = 20261213
OB32_SURFACE_PROPERTY_RUNS = 4


def test_property_failures_lines_render_every_group_and_row() -> None:
    """Seeded (``seed``/``numRuns`` pinned above) over generated views.

    Invariants for every sample: the text is deterministic; there is exactly one header per
    group, in the view's own order and carrying the group's own count; exactly one row per
    run, in the group's order, through §3.3's ``outcome_line`` and with the detail's source
    and name appended exactly when the row carries one; the empty view is ``no failures``;
    and the renderer mutates nothing it was handed.
    """
    rng = random.Random(FAILURES_RENDER_PROPERTY_SEED)
    reasons = tuple(sorted(outcome_mod.REASONS))

    for case in range(FAILURES_RENDER_PROPERTY_RUNS):
        groups = tuple(
            obs.FailureGroup(
                reason=rng.choice(reasons),
                runs=tuple(
                    obs.FailureRun(
                        repo_slug=rng.choice(("alpha", "beta")),
                        run_id=f"2026120{day}T000000Z-prop-{index}-{workflow}",
                        workflow=workflow,
                        outcome=rng.choice(
                            ("failed", "blocked", "aborted", "interrupted")
                        ),
                        reason=rng.choice(reasons),
                        created_at=f"2026-12-0{day}T00:00:00Z",
                        detail=rng.choice(
                            (
                                None,
                                obs.FailureDetail(
                                    source=obs.DETAIL_GATE,
                                    name="suite",
                                    status=state_mod.GATE_FAILED,
                                ),
                                obs.FailureDetail(
                                    source=obs.DETAIL_STAGE,
                                    name="test",
                                    status=state_mod.FAILED,
                                ),
                            )
                        ),
                    )
                    for index in range(rng.randint(0, 3))
                    for day in (rng.randint(1, 9),)
                    for workflow in (rng.choice(("implement", "fix", "review")),)
                ),
            )
            for _ in range(rng.randint(0, 3))
        )
        view = obs.FailuresView(groups=groups)
        before = tuple((group.reason, group.runs) for group in view.groups)

        lines = report.failures_lines(view)

        assert lines == report.failures_lines(view), case
        assert tuple((group.reason, group.runs) for group in view.groups) == before, case
        if not groups:
            assert lines == ["no failures"], case
            continue
        assert [line for line in lines if not line.startswith("  ")] == [
            f"{group.reason}: {len(group.runs)}" for group in groups
        ], case
        rows = [line for line in lines if line.startswith("  ")]
        assert len(rows) == sum(len(group.runs) for group in groups), case
        position = 0
        for group in groups:
            for run in group.runs:
                expected = (
                    f"  {run.repo_slug}  {run.run_id}  {run.workflow}  "
                    f"{report.outcome_line(outcome_mod.Outcome(run.outcome, run.reason))}"
                )
                if run.detail is not None:
                    expected += f"  {run.detail.source} {run.detail.name}"
                assert rows[position] == expected, (case, group.reason)
                position += 1


def test_property_the_new_surfaces_agree_with_the_shipped_structures(
    tmp_path: Path, monkeypatch
) -> None:
    """Seeded (``seed``/``numRuns`` pinned above) over generated trees.

    Invariants for every sample: ``list --json`` emits one row per text row, in the same
    order, with ``reason`` null exactly where the text outcome is bare and ``branch`` null
    exactly where the text prints ``-``; ``show --json``'s stages are the shipped record's own
    ``asdict`` and its ``gate_outcomes`` the recorded ones; ``failures --json`` equals the
    shipped query's dict and its text form's headers match that dict's groups; and none of
    the three moves a ``state.json`` byte (AC-5).
    """
    rng = random.Random(OB32_SURFACE_PROPERTY_SEED)

    for case in range(OB32_SURFACE_PROPERTY_RUNS):
        root = tmp_path / f"case-{case}"
        monkeypatch.setenv("AIDW_STATE_DIR", str(root / "state"))
        repo = _view_repo(root / "repo")
        base = root / "state"
        bare_branch = rng.random() < 0.5
        for index in range(rng.randint(1, 3)):
            day = _utc_day(rng.choice((-9, -1, 0)))
            status = rng.choice(
                (state_mod.SUCCEEDED, state_mod.FAILED, state_mod.ABORTED)
            )
            seeded = _seed_run(
                repo,
                label=f"prop-{case}-{index}",
                workflow=rng.choice(("implement", "fix", "review")),
                created_at=f"{day}T{index + 9:02d}:00:00Z",
                status=status,
                stages=[
                    _view_stage(
                        "s",
                        model=rng.choice((OPUS, HAIKU)),
                        cost=rng.choice(_PROPERTY_COSTS),
                        tokens=rng.choice((10, 100)),
                        duration=rng.choice((1.0, 5.0)),
                        day=day,
                    )
                ],
                gates=(
                    [_denied_gate()] if status == state_mod.FAILED and index == 0 else []
                ),
                gate_outcomes=[_red_gate()] if status == state_mod.FAILED else [],
            )
            if index == 0 and bare_branch:
                seeded.git = {}
                state_mod.save(_runs_root(repo) / seeded.run_id, seeded)

        recorded = _state_json_bytes(base)
        text = _invoke(repo, "list")
        payload = _invoke(repo, "list", "--json")
        assert text.exit_code == 0, (case, text.output)
        assert payload.exit_code == 0, (case, payload.output)
        rows = json.loads(payload.stdout)["runs"]
        text_lines = text.stdout.splitlines()
        assert [row["run_id"] for row in rows] == [
            line.split()[0] for line in text_lines
        ], case
        for row, line in zip(rows, text_lines):
            # The row format is `<run id>  <workflow>  <outcome (reason)>  <branch>`, so a
            # two-space split is the four cells (the outcome cell's own spaces are single).
            run_id, workflow, outcome_cell, branch_cell = line.split("  ")
            assert run_id == row["run_id"], (case, line)
            assert workflow == row["workflow"], (case, line)
            assert row["outcome"] == outcome_cell.split(" ")[0], (case, line)
            # `outcome (reason)` is one column: bare exactly when `reason` is null.
            assert (row["reason"] is None) == ("(" not in outcome_cell), (case, line)
            assert (row["branch"] is None) == (branch_cell == "-"), (case, line)

        for row in rows:
            shown = _invoke(repo, "show", row["run_id"], "--json")
            assert shown.exit_code == 0, (case, shown.output)
            data = json.loads(shown.stdout)
            loaded = state_mod.find_run(_runs_root(repo), row["run_id"])
            assert loaded is not None
            assert {key: data[key] for key in row} == row, (case, row["run_id"])
            assert data["stages"] == [
                dataclasses.asdict(stage) for stage in loaded.stages
            ], case
            assert data["gate_outcomes"] == [
                dataclasses.asdict(record) for record in loaded.gate_outcomes
            ], case
            assert data["gates"] == [
                {"name": gate.name, "decision": gate.decision, "mechanism": gate.mechanism}
                for gate in loaded.gates
            ], case

        failure_payload = _invoke(repo, "failures", "--json")
        failure_text = _invoke(repo, "failures")
        assert failure_payload.exit_code == 0, (case, failure_payload.output)
        assert failure_text.exit_code == 0, (case, failure_text.output)
        conn = sqlite3.connect(obs.db_path(base))
        try:
            expected = obs.failures(conn).to_dict()
        finally:
            conn.close()
        assert json.loads(failure_payload.stdout) == expected, case
        if expected["groups"]:
            assert _group_headers(failure_text.stdout) == [
                f"{group['reason']}: {group['count']}" for group in expected["groups"]
            ], case
        else:
            assert failure_text.stdout in ("no failures\n", "no runs\n"), case

        # `--full` rescans every run of an unchanged tree: one counts line, and no
        # `state.json` byte moves (AC-5).
        sync = _invoke(repo, "sync", "--full")
        assert sync.exit_code == 0, (case, sync.output)
        assert sync.stdout.splitlines() == [
            f"synced={len(rows)} skipped=0 unreadable=0 removed_runs=0 removed_repos=0"
        ], case
        assert _state_json_bytes(base) == recorded, case


def test_failures_lines_is_pure_and_performs_no_io(monkeypatch) -> None:
    """§7.1/Z109(2): the renderer is a pure function of the view it is handed.

    Two hand-written groups, a frozen container, and every plausible I/O entry point
    forbidden: the text arrives from the structure alone, and the view a caller passed in
    still compares equal afterwards.
    """
    def forbidden(*args, **kwargs):
        raise AssertionError("failures_lines must not perform I/O")

    monkeypatch.setattr("builtins.open", forbidden)
    monkeypatch.setattr(Path, "open", forbidden)
    monkeypatch.setattr(Path, "read_text", forbidden)

    detail = obs.FailureDetail(source=obs.DETAIL_GATE, name="suite", status=state_mod.GATE_FAILED)
    view = obs.FailuresView(
        groups=(
            obs.FailureGroup(
                reason="gate-red",
                runs=(
                    obs.FailureRun(
                        repo_slug="alpha",
                        run_id="20261211T090000Z-10-OB3.2-a-review",
                        workflow="review",
                        outcome="failed",
                        reason="gate-red",
                        created_at="2026-12-11T09:00:00Z",
                        detail=detail,
                    ),
                ),
            ),
            obs.FailureGroup(
                reason="interrupted",
                runs=(
                    obs.FailureRun(
                        repo_slug="beta",
                        run_id="20261209T090000Z-10-OB3.2-b-implement",
                        workflow="implement",
                        outcome="interrupted",
                        reason="interrupted",
                        created_at="2026-12-09T09:00:00Z",
                        detail=None,
                    ),
                ),
            ),
        )
    )
    before = view.groups

    assert report.failures_lines(view) == [
        "gate-red: 1",
        "  alpha  20261211T090000Z-10-OB3.2-a-review  review  failed (gate-red)"
        "  gate suite",
        "interrupted: 1",
        "  beta  20261209T090000Z-10-OB3.2-b-implement  implement"
        "  interrupted (interrupted)",
    ]
    assert view.groups is before


def test_an_index_backed_view_heals_a_cache_whose_column_was_renamed(
    tmp_path: Path, monkeypatch
) -> None:
    """§9/Z111: the lazy sync repairs a drifted cache instead of exiting 1 until a `rm`.

    This is 10-OB3.2's integration-guide C10 damage, re-baselined: renaming
    ``runs.cost_usd`` used to be invisible to every probe (tables and
    ``meta.schema_version`` current) and unhealable by ``open_db``, so every index-backed
    view exited 1 naming the file until a human deleted it. Z111 adds the column set to
    what the open validates, so §4's delete-safe rule applies to this damage as it does to
    a corrupt file: the view rebuilds whole and prints the numbers it printed before.
    """
    base, alpha, _, _ = _seed_view_tree(tmp_path, monkeypatch)
    before = _invoke(alpha, "summary")
    assert before.exit_code == 0

    conn = sqlite3.connect(obs.db_path(base))
    try:
        conn.execute("ALTER TABLE runs RENAME COLUMN cost_usd TO cost_usd_moved")
        conn.commit()
    finally:
        conn.close()
    for path in base.glob("*/runs/*/state.json"):
        os.utime(path, (time.time(), time.time()))
    assert obs.is_stale(base) is True  # drift is rebuild-due; the repair is now possible

    for argv in (("summary",), ("stats", "--by", "model"), ("failures",)):
        result = _invoke(alpha, *argv)
        assert result.exit_code == 0, (argv, result.output)
        assert result.stderr == "", argv
        assert _renamed_column_is_gone(base), (argv, result.output)

    healed = _invoke(alpha, "summary")
    assert healed.stdout == before.stdout  # same numbers as before the damage

    listed = _invoke(alpha, "list")
    assert listed.exit_code == 0, listed.output
    assert listed.stderr == ""
