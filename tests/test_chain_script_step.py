"""Independent contract tests for the 07-C5.2 ``script`` chain step.

These tests intentionally exercise the loader and chain engine through their public seams:
argv, cwd discovery, the child-environment allowlist, recorded artifacts, output-token
resolution, failure propagation, and dry-run behaviour.  They are the proof suite for
``docs/specs/chain-contract.md`` §§3.3, 5.2–5.3, 8, 10 and 12 (docs/specs/08-decisions.md §17 Z57, and Z58 for the
implementation row the traceability stage records).
"""

from __future__ import annotations

import json
import random
import re
import subprocess
import sys
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any

import pytest
from typer.testing import CliRunner

from aidw import state
from aidw.chain_registry import (
    ARTIFACT_PATH_PATTERN,
    SCRIPT_ENV_RESERVED,
    StepDefinition,
    load_chains,
)
from aidw.cli import app
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.workflows import chain


@pytest.fixture(autouse=True)
def _run_branch_without_git(monkeypatch: pytest.MonkeyPatch) -> None:
    """C6.1's run-branch fallback must not be mistaken for a step's spawn.

    The engine records the chain run's branch (contract §9): ``derive_branch_name`` when the
    chain declares ``phase``/``task``, else ``git.current_branch``, which costs one
    ``subprocess.run``. These tests patch ``subprocess.run`` itself — to capture a script's
    argv/cwd/env and to assert a dry run spawns nothing — so that fallback would be captured
    by their fakes or refused by them. Injected here (the chains below declare no
    ``phase``/``task``); the fallback itself is pinned by ``tests/test_chain_resume.py``.
    """
    monkeypatch.setattr(chain.git, "current_branch", lambda *_args, **_kwargs: "probe")


def _paths(tmp_path: Path) -> tuple[TargetRepo, ToolkitPaths, WorkspacePaths]:
    target = tmp_path / "target"
    target.mkdir()
    return (
        TargetRepo(root=target, git_dir=target / ".git", common_dir=target / ".git"),
        ToolkitPaths.resolve(),
        WorkspacePaths(
            workspace_root=tmp_path,
            state_root=tmp_path / "state" / "repo",
            repo_slug="repo",
        ),
    )


def _script(
    step_id: str = "setup",
    *,
    run: list[str] | None = None,
    cwd: str = "control_worktree",
    env: dict[str, str] | None = None,
    artifacts: dict[str, str] | None = None,
) -> StepDefinition:
    return StepDefinition(
        id=step_id,
        type="script",
        script=MappingProxyType(
            {
                "run": run or ["codegraph", "init"],
                "cwd": cwd,
                "env": env or {},
                "artifacts": artifacts or {},
            }
        ),
    )


def _run(
    definition: Any,
    paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths],
    *,
    inputs: dict[str, Any] | None = None,
    **kwargs: Any,
) -> int:
    repo, aidt, workspace = paths
    return chain.run_chain(
        definition,
        inputs or {},
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        workflows=kwargs.pop("workflows", {}),
        **kwargs,
    )


def _config(chains: dict[str, Any]) -> SimpleNamespace:
    return SimpleNamespace(chains=chains)


def _script_config(
    *, artifacts: Any = None, script: Any | None = None, second: Any | None = None
) -> dict[str, Any]:
    first = {
        "id": "setup",
        "script": script
        if script is not None
        else {
            "run": ["codegraph", "init"],
            "cwd": "control_worktree",
            "artifacts": {} if artifacts is None else artifacts,
        },
    }
    steps: list[Any] = [first]
    if second is not None:
        steps.append(second)
    return {"demo": {"steps": steps}}


def test_loader_rejects_non_mapping_script_and_enforces_artifact_paths() -> None:
    """AC-3: artifacts are load-time relative paths, and ``script`` is a mapping."""
    for bad in ("/tmp/out", "../out", "nested/../../out", "nested/../out", ""):
        chains = _script_config(artifacts={"log": bad})
        loaded, issues = load_chains(_config(chains), workflows={})
        assert loaded is None
        assert any(
            issue.source == "chains.demo.steps[0].script.artifacts.log"
            for issue in issues
        ), bad

    loaded, issues = load_chains(
        _config(_script_config(artifacts={"log": "nested/out.log"})), workflows={}
    )
    assert issues == []
    assert loaded is not None
    assert loaded["demo"].steps[0].script["artifacts"] == {"log": "nested/out.log"}

    loaded, issues = load_chains(
        _config(_script_config(script=["codegraph", "init"])), workflows={}
    )
    assert loaded is None
    assert any(issue.source == "chains.demo.steps[0].script" for issue in issues)


def test_loader_rejects_artifact_names_that_cannot_form_atomic_output_tokens() -> None:
    """§3.3/§5.2: every artifact name must be a valid token-name component."""
    for name in ("has space", "has$marker", "has<angle>"):
        loaded, issues = load_chains(
            _config(_script_config(artifacts={name: "out.log"})), workflows={}
        )
        assert loaded is None, name
        assert any(
            issue.source == f"chains.demo.steps[0].script.artifacts.{name}"
            for issue in issues
        ), name


def test_loader_rejects_undeclared_script_output_key_at_exit_2() -> None:
    """AC-6: a producer's undeclared artifact is an unknown key, not an absent value."""
    def workflow_run(*, pr: Any = None) -> int:
        return 0

    chains = _script_config(
        artifacts={"log": "out.log"},
        second={
            "id": "consume",
            "workflow": "review",
            "args": {"pr": "setup.output.missing"},
        },
    )
    loaded, issues = load_chains(
        _config(chains), workflows={"review": SimpleNamespace(run=workflow_run)}
    )
    assert loaded is None
    assert any(
        "setup.output.missing" in issue.message and "unknown" in issue.message
        for issue in issues
    )


def test_script_step_runs_argv_directly_and_uses_the_declared_cwd_and_allowlist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-1/AC-2: no shell, declared cwd, and exactly the environment allowlist."""
    paths = _paths(tmp_path)
    repo, _, _ = paths
    captured: dict[str, Any] = {}

    def fake_run(argv: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured.update(argv=argv, **kwargs)
        assert isinstance(argv, list)
        assert kwargs.get("shell", False) is False
        return subprocess.CompletedProcess(argv, 0, stdout="out\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("AIDW_PARENT_SECRET", "must-not-leak")
    definition = chain.ChainDefinition(
        name="demo",
        steps=(
            _script(
                run=["codegraph", "init", "--name", "a value"],
                env={"SCRIPT_MODE": "literal"},
            ),
        ),
    )

    assert _run(definition, paths) == 0
    assert captured["argv"] == ["codegraph", "init", "--name", "a value"]
    assert captured["cwd"] == repo.root
    assert set(captured["env"]) == set(SCRIPT_ENV_RESERVED) | {"SCRIPT_MODE"}
    assert captured["env"]["SCRIPT_MODE"] == "literal"
    assert "AIDW_PARENT_SECRET" not in captured["env"]
    # Reserved values must be toolkit-owned, not copied from the operator's process.
    assert all(captured["env"][name] != "must-not-leak" for name in SCRIPT_ENV_RESERVED)


def test_script_cwd_tokens_use_their_discovery_seams_and_pr_costs_one_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-1/AC-7: control, task and PR worktrees resolve without a process cwd fallback."""
    paths = _paths(tmp_path)
    repo, _, _ = paths
    seen: list[Path] = []
    task_root = tmp_path / "task-worktree"
    pr_root = tmp_path / "pr-worktree"
    calls = {"task": 0, "pr": 0}

    monkeypatch.setattr(
        chain.discovery,
        "task_worktree",
        lambda *_args: calls.__setitem__("task", calls["task"] + 1) or task_root,
    )
    monkeypatch.setattr(
        chain.discovery,
        "pr_worktree",
        lambda *_args: calls.__setitem__("pr", calls["pr"] + 1) or pr_root,
    )

    def fake_run(argv: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append(kwargs["cwd"])
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    for index, cwd in enumerate(("control_worktree", "task_worktree", "pr_worktree")):
        definition = chain.ChainDefinition(
            name=f"demo-{index}", steps=(_script(cwd=cwd),)
        )
        assert _run(definition, paths) == 0

    assert seen == [repo.root, task_root, pr_root]
    assert calls == {"task": 1, "pr": 1}


def test_missing_script_cwd_is_exit_4_without_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """AC-7: a declared worktree that DiscoveryError cannot resolve is unmet."""
    paths = _paths(tmp_path)
    monkeypatch.setattr(
        chain.discovery,
        "task_worktree",
        lambda *_args: (_ for _ in ()).throw(
            chain.discovery.DiscoveryError("no task worktree")
        ),
    )
    assert _run(
        chain.ChainDefinition(name="demo", steps=(_script(cwd="task_worktree"),)),
        paths,
    ) == chain.EXIT_REFUSED
    assert "no task worktree" in capsys.readouterr().err


def test_failed_pr_discovery_is_exit_4_without_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """AC-7: a failed PR-worktree discovery is a closed exit-4 refusal."""
    paths = _paths(tmp_path)
    monkeypatch.setattr(
        chain.discovery,
        "pr_worktree",
        lambda *_args: (_ for _ in ()).throw(
            chain.discovery.DiscoveryError("gh pr view failed")
        ),
    )
    assert _run(
        chain.ChainDefinition(name="demo", steps=(_script(cwd="pr_worktree"),)),
        paths,
    ) == chain.EXIT_REFUSED
    assert "gh pr view failed" in capsys.readouterr().err


def test_script_failure_records_failed_row_and_passes_exit_code_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-1/AC-4: a non-zero child stops the chain and preserves row provenance."""
    paths = _paths(tmp_path)
    repo, _, workspace = paths
    observed: list[str] = []

    def fake_run(argv: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        record_dir = next((workspace.state_root / "chains").iterdir())
        observed.append(state.load_chain(record_dir).steps[0].status)
        return subprocess.CompletedProcess(argv, 37, stdout="captured out", stderr="captured err")

    monkeypatch.setattr(subprocess, "run", fake_run)
    definition = chain.ChainDefinition(
        name="demo",
        steps=(_script(artifacts={"log": "out.log"}),),
    )
    assert _run(definition, paths) == 37
    assert observed == [state.RUNNING]
    record_dir = next((workspace.state_root / "chains").iterdir())
    row = state.load_chain(record_dir).steps[0]
    assert row.status == state.FAILED
    assert row.exit_code == 37
    assert row.artifacts == {"log": str(repo.root / "out.log")}
    captured_files = [
        path
        for path in record_dir.iterdir()
        if path.name not in {"chain.json", "chain.json.lock"}
    ]
    assert any(path.read_text(encoding="utf-8") == "captured out" for path in captured_files)
    assert any(path.read_text(encoding="utf-8") == "captured err" for path in captured_files)


def test_artifact_is_recorded_and_passed_as_a_path_to_a_later_workflow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-4/AC-5 and Done-when example: setup output feeds the next step."""
    paths = _paths(tmp_path)
    repo, _, workspace = paths
    workflow_args: list[Any] = []

    def fake_run(argv: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        output = kwargs["cwd"] / "out.log"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("ready", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, stdout="setup out", stderr="")

    def workflow_run(*, pr: Any = None) -> int:
        workflow_args.append(pr)
        return 0

    monkeypatch.setattr(subprocess, "run", fake_run)
    definition = chain.ChainDefinition(
        name="demo",
        steps=(
            _script(artifacts={"log": "out.log"}),
            StepDefinition(
                id="consume",
                type="workflow",
                workflow="review",
                args=MappingProxyType({"pr": "setup.output.log"}),
                # `requires:` reads the same recorded path, so a met precondition and a
                # resolved argument are proven against one artifact.
                requires=(MappingProxyType({"token": "setup.output.log"}),),
            ),
        ),
    )
    assert _run(
        definition,
        paths,
        workflows={"review": SimpleNamespace(run=workflow_run)},
    ) == 0
    assert workflow_args == [repo.root / "out.log"]
    assert isinstance(workflow_args[0], Path)
    record_dir = next((workspace.state_root / "chains").iterdir())
    assert state.load_chain(record_dir).steps[0].artifacts == {
        "log": str(repo.root / "out.log")
    }


def test_missing_declared_artifact_is_unmet_and_never_becomes_an_empty_argument(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-6: a missing output is exit 4 through ``requires:`` and skips its consumer."""
    paths = _paths(tmp_path)
    workflow_calls: list[Any] = []

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda argv, **kwargs: subprocess.CompletedProcess(
            argv, 0, stdout="", stderr=""
        ),
    )

    def workflow_run(*, pr: Any = None) -> int:
        workflow_calls.append(pr)
        return 0

    consumer = StepDefinition(
        id="consume",
        type="workflow",
        workflow="review",
        args=MappingProxyType({"pr": "setup.output.log"}),
        requires=(MappingProxyType({"token": "setup.output.log"}),),
    )
    definition = chain.ChainDefinition(
        name="demo", steps=(_script(artifacts={"log": "out.log"}), consumer)
    )
    assert _run(
        definition,
        paths,
        workflows={"review": SimpleNamespace(run=workflow_run)},
    ) == chain.EXIT_REFUSED
    assert workflow_calls == []


def test_a_missing_artifact_in_args_is_exit_4_not_a_silent_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-6/§3.3: the ``args:`` half of "missing afterwards is unmet" — no empty argument."""
    paths = _paths(tmp_path)
    workflow_calls: list[Any] = []
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda argv, **_kwargs: subprocess.CompletedProcess(
            argv, 0, stdout="", stderr=""
        ),
    )

    def workflow_run(*, pr: Any = None) -> int:
        workflow_calls.append(pr)
        return 0

    consumer = StepDefinition(
        id="consume",
        type="workflow",
        workflow="review",
        args=MappingProxyType({"pr": "setup.output.log"}),
    )
    definition = chain.ChainDefinition(
        name="demo", steps=(_script(artifacts={"log": "out.log"}), consumer)
    )
    assert _run(
        definition,
        paths,
        workflows={"review": SimpleNamespace(run=workflow_run)},
    ) == chain.EXIT_REFUSED
    assert workflow_calls == []
    # The row was recorded with the declared path (provenance) and the consumer never ran.
    rows = state.load_chain(next((paths[2].state_root / "chains").iterdir())).steps
    assert rows[1].status == state.PLANNED


def test_dry_run_prints_script_plan_without_spawning_or_writing_a_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """AC-7: argv/cwd/env are visible, while subprocess and record creation are absent."""
    paths = _paths(tmp_path)
    monkeypatch.setattr(subprocess, "run", lambda *_args, **_kwargs: pytest.fail("spawned"))
    definition = chain.ChainDefinition(
        name="demo",
        steps=(_script(run=["codegraph", "init"], env={"MODE": "plan"}),),
    )
    assert _run(definition, paths, dry_run=True) == 0
    output = capsys.readouterr().out
    assert "codegraph" in output and "init" in output
    assert str(paths[0].root) in output
    assert "MODE" in output and "plan" in output
    assert not (paths[2].state_root / "chains").exists()


def test_pr_worktree_dry_run_never_calls_discovery_and_prints_unknown_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """AC-7: ``pr_worktree`` is the network-dependent dry-run unknown."""
    paths = _paths(tmp_path)
    monkeypatch.setattr(
        chain.discovery,
        "pr_worktree",
        lambda *_args: pytest.fail("gh/discovery called during dry-run"),
    )
    assert _run(
        chain.ChainDefinition(
            name="demo", steps=(_script(cwd="pr_worktree"),)
        ),
        paths,
        dry_run=True,
    ) == 0
    assert "unknown (dry-run)" in capsys.readouterr().out


def test_real_aidw_run_records_a_script_artifact_and_dry_run_is_spawn_free(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Done when: the CLI runs a script, records its output, then plans without rerunning."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    config_dir = repo / "aidw"
    config_dir.mkdir()
    command = [
        sys.executable,
        "-c",
        "from pathlib import Path; Path('out.log').write_text('ready')",
    ]
    import yaml

    (config_dir / "config.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": 2,
                "chains": {
                    "demo": {
                        "steps": [
                            {
                                "id": "setup",
                                "script": {
                                    "run": command,
                                    "cwd": "control_worktree",
                                    "artifacts": {"log": "out.log"},
                                },
                            }
                        ]
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    state_root = tmp_path / "state"
    monkeypatch.chdir(repo)
    monkeypatch.setenv("AIDW_STATE_DIR", str(state_root))
    runner = CliRunner()

    first = runner.invoke(app, ["run", "demo"])
    assert first.exit_code == 0, first.stdout
    assert (repo / "out.log").read_text(encoding="utf-8") == "ready"
    records = list(state_root.rglob("chain.json"))
    assert len(records) == 1
    record = state.load_chain(records[0].parent)
    assert record.steps[0].artifacts == {"log": str(repo / "out.log")}

    second = runner.invoke(app, ["run", "demo", "--dry-run"])
    assert second.exit_code == 0, second.stdout
    assert "unknown (dry-run)" not in second.stdout
    assert len(list(state_root.rglob("chain.json"))) == 1


def test_script_runs_again_when_the_chain_runs_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§12: script steps are never memoized or consulted as a cache."""
    paths = _paths(tmp_path)
    calls: list[list[str]] = []

    def fake_run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    definition = chain.ChainDefinition(name="demo", steps=(_script(),))
    assert _run(definition, paths) == 0
    assert _run(definition, paths) == 0
    assert calls == [["codegraph", "init"], ["codegraph", "init"]]


def test_design_records_the_z58_implementation_row() -> None:
    """The implementation deliverable includes one 07-C5.2 row in docs/specs/08-decisions.md §17."""
    section = Path("docs/specs/08-decisions.md").read_text(encoding="utf-8")
    rows = [line for line in section.splitlines() if line.startswith("| Z58 |")]
    assert len(rows) == 1
    assert "07-C5.2" in rows[0]
    assert "ChainStepRow" in rows[0]
    assert "AIDW_REPO_ROOT" in rows[0]


def test_schema_matches_the_fail_closed_contract() -> None:
    """AC-3, Z58 (1): the JSON schema carries the loader's rule, node for node."""
    schema = json.loads(
        Path("docs/specs/aidw-config.schema.json").read_text(encoding="utf-8")
    )
    script = schema["$defs"]["script"]
    # Z58 (1): `cwd` is required, in the same change as the artifacts node.
    assert script["required"] == ["run", "cwd"]
    artifacts = script["properties"]["artifacts"]
    item = artifacts["additionalProperties"]
    assert artifacts["type"] == "object"
    # One spelling of Z57 (b)'s pattern: the schema and the loader pin the same constant.
    assert item == {
        "type": "string",
        "minLength": 1,
        "pattern": ARTIFACT_PATH_PATTERN,
    }


# --------------------------------------------------------------------------- #
# `cwd` requiredness (docs/specs/08-decisions.md §17 Z58 (1))
# --------------------------------------------------------------------------- #


def test_an_undeclared_cwd_is_refused_at_load_and_never_dispatched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Z58 (1): ``cwd`` is required — one exit-2 issue, never a default, never a dispatch."""
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: pytest.fail("spawned"))

    loaded, issues = load_chains(
        _config(_script_config(script={"run": ["codegraph", "init"]})), workflows={}
    )

    assert loaded is None
    assert [issue.source for issue in issues] == ["chains.demo.steps[0].cwd"]
    assert "required" in issues[0].message
    # The shape the author would have to fix is named, so the message is actionable.
    assert "control_worktree" in issues[0].message


def test_a_declared_cwd_that_cannot_be_resolved_stays_exit_4(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Z58 (1)'s second half: *declared* but unresolvable is the exit-4 case, not a load error."""
    paths = _paths(tmp_path)
    monkeypatch.setattr(
        chain.discovery,
        "task_worktree",
        lambda *_args: (_ for _ in ()).throw(
            chain.discovery.DiscoveryError("no task worktree")
        ),
    )
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: pytest.fail("spawned"))

    definition = chain.ChainDefinition(name="demo", steps=(_script(cwd="task_worktree"),))
    assert _run(definition, paths) == chain.EXIT_REFUSED
    # The step never ran, so its row stays `planned` — no fabricated attempt.
    rows = state.load_chain(next((paths[2].state_root / "chains").iterdir())).steps
    assert rows[0].status == state.PLANNED
    assert rows[0].artifacts is None


# --------------------------------------------------------------------------- #
# The four reserved environment names and their settled values (Z58 (2))
# --------------------------------------------------------------------------- #


def test_the_reserved_env_names_carry_the_settled_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Z58 (2): one value per name, asserted per name — and never the operator's value."""
    repo, aidt, _ = _paths(tmp_path)
    # A real resolution, so `AIDW_STATE_DIR` is the pre-slug base the name documents.
    workspace = WorkspacePaths.resolve(repo, state_dir_override=tmp_path / "state")
    captured: dict[str, Any] = {}

    def fake_run(argv: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured.update(kwargs)
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    for name in SCRIPT_ENV_RESERVED:
        monkeypatch.setenv(name, "operator-value")

    definition = chain.ChainDefinition(name="demo", steps=(_script(),))
    assert chain.run_chain(
        definition,
        {},
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        workflows={},
    ) == 0

    env = captured["env"]
    assert set(env) == set(SCRIPT_ENV_RESERVED)
    # One declaration of the four names and their order, pinned against the loader's allowlist.
    assert chain.SCRIPT_ENV_NAMES == tuple(SCRIPT_ENV_RESERVED)
    assert tuple(env) == chain.SCRIPT_ENV_NAMES
    record_dir = next((workspace.state_root / "chains").iterdir())
    record = state.load_chain(record_dir)
    assert env["AIDW_REPO_ROOT"] == str(repo.root)
    assert env["AIDW_STATE_DIR"] == str(workspace.state_root.parent)
    assert env["AIDW_STATE_DIR"] != str(workspace.state_root)
    assert env["AIDW_SCRIPTS_DIR"] == str(aidt.scripts_dir)
    assert env["AIDW_RUN_ID"] == record.chain_run_id
    # Never the operator's environment: all four were set in the parent process.
    assert all(env[name] != "operator-value" for name in SCRIPT_ENV_RESERVED)
    # The base round-trips: a nested `aidw` resolves the same per-repo state root.
    assert (
        WorkspacePaths.resolve(
            repo, state_dir_override=Path(env["AIDW_STATE_DIR"])
        ).state_root
        == workspace.state_root
    )


def test_a_script_that_cannot_be_started_is_exit_4_with_a_failed_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """§10's closed table: an unlaunchable executable is a refusal, never a traceback."""
    paths = _paths(tmp_path)

    def explode(*_args: Any, **_kwargs: Any) -> Any:
        raise FileNotFoundError("no such executable: codegraph")

    monkeypatch.setattr(subprocess, "run", explode)
    definition = chain.ChainDefinition(name="demo", steps=(_script(),))

    assert _run(definition, paths) == chain.EXIT_REFUSED
    stderr = capsys.readouterr().err
    assert "cannot start" in stderr and "codegraph" in stderr
    record_dir = next((paths[2].state_root / "chains").iterdir())
    row = state.load_chain(record_dir).steps[0]
    assert (row.status, row.exit_code) == (state.FAILED, chain.EXIT_REFUSED)
    # The reason is captured beside the record, so the failure is diagnosable after the fact.
    assert "no such executable" in (
        record_dir / "setup.stderr.txt"
    ).read_text(encoding="utf-8")


def test_stream_filenames_of_ids_that_differ_only_by_a_separator_never_collide() -> None:
    """Review follow-up #229: distinct valid step ids must map to distinct stream files.

    A step id only has to be a non-empty string, so ``a/b`` and ``a_b`` can be ids of two
    steps of one chain. ``_stream_filename`` percent-encodes the separators (and ``%``
    itself, first) instead of flattening them to ``_``, so the mapping id → filename is
    injective and no step can overwrite another's captured stdout/stderr. Every produced
    filename stays free of path separators, so a capture can never escape the record
    directory (§3.3).
    """
    slash = chain._stream_filename("a/b", chain.SCRIPT_STDOUT_SUFFIX)
    flat = chain._stream_filename("a_b", chain.SCRIPT_STDOUT_SUFFIX)
    backslash = chain._stream_filename("a\\b", chain.SCRIPT_STDOUT_SUFFIX)
    escaped = chain._stream_filename("a%2Fb", chain.SCRIPT_STDOUT_SUFFIX)

    assert slash == "a%2Fb.stdout.txt"
    assert len({slash, flat, backslash, escaped}) == 4
    for name in (slash, flat, backslash, escaped):
        assert "/" not in name and "\\" not in name
        assert Path(name).name == name


def test_two_script_steps_whose_ids_collide_when_flattened_keep_separate_streams(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review follow-up #229, end to end: ``a/b`` then ``a_b`` leave four intact files.

    The loader accepts both ids (a step id needs only be a non-empty string, §4), and the
    chain engine must not let the second step's capture clobber the first's: each step's
    stdout and stderr land in files named after its own id, with both steps' diagnostics
    readable beside ``chain.json`` afterwards.
    """
    chains = {
        "demo": {
            "steps": [
                {
                    "id": "a/b",
                    "script": {
                        "run": ["codegraph", "init"],
                        "cwd": "control_worktree",
                        "artifacts": {},
                    },
                },
                {
                    "id": "a_b",
                    "script": {
                        "run": ["codegraph", "probe"],
                        "cwd": "control_worktree",
                        "artifacts": {},
                    },
                },
            ]
        }
    }
    loaded, issues = load_chains(_config(chains), workflows={})
    assert issues == []
    assert loaded is not None

    def fake_run(
        argv: Any, **_kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        out = "from-a-slash-id" if argv[1] == "init" else "from-a-flat-id"
        return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    paths = _paths(tmp_path)
    assert _run(loaded["demo"], paths) == 0

    record_dir = next((paths[2].state_root / "chains").iterdir())
    assert sorted(p.name for p in record_dir.glob("*.stdout.txt")) == [
        "a%2Fb.stdout.txt",
        "a_b.stdout.txt",
    ]
    # The second step's capture no longer overwrites the first's (the #229 trigger).
    assert (record_dir / "a%2Fb.stdout.txt").read_text(encoding="utf-8") == (
        "from-a-slash-id"
    )
    assert (record_dir / "a_b.stdout.txt").read_text(encoding="utf-8") == (
        "from-a-flat-id"
    )


def test_separator_collision_protection_covers_both_captured_streams(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The collision fix applies equally to stdout and stderr capture files."""
    definition = chain.ChainDefinition(
        name="demo",
        steps=(
            _script(step_id="a/b", run=["tool", "slash"]),
            _script(step_id="a_b", run=["tool", "flat"]),
        ),
    )

    def fake_run(
        argv: Any, **_kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        label = argv[1]
        return subprocess.CompletedProcess(
            argv, 0, stdout=f"stdout-{label}", stderr=f"stderr-{label}"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    paths = _paths(tmp_path)
    assert _run(definition, paths) == 0

    record_dir = next((paths[2].state_root / "chains").iterdir())
    for stream, suffix in (("stdout", ".stdout.txt"), ("stderr", ".stderr.txt")):
        assert (record_dir / f"a%2Fb{suffix}").read_text(encoding="utf-8") == (
            f"{stream}-slash"
        )
        assert (record_dir / f"a_b{suffix}").read_text(encoding="utf-8") == (
            f"{stream}-flat"
        )


def test_an_undeclared_environment_name_never_reaches_the_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§3.3: the child env is an allowlist — a parent variable is absent, not inherited."""
    paths = _paths(tmp_path)
    captured: dict[str, Any] = {}

    def fake_run(argv: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured.update(kwargs)
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("AIDW_PARENT_SECRET", "must-not-leak")
    monkeypatch.setenv("PATH", "/usr/bin:/bin")

    assert _run(chain.ChainDefinition(name="demo", steps=(_script(),)), paths) == 0

    assert set(captured["env"]) == set(SCRIPT_ENV_RESERVED)
    assert "must-not-leak" not in captured["env"].values()
    assert "AIDW_PARENT_SECRET" not in captured["env"]


# --------------------------------------------------------------------------- #
# The seeded property: the loader's artifact rule **is** Z57 (b)'s pattern
# --------------------------------------------------------------------------- #

#: ``seed``/``numRuns`` pinned, as every seeded sweep in this suite does (docs/specs/07-quality.md §15): the
#: alphabet is the characters the pattern's rule turns on — ``/``, ``.`` and, since review
#: follow-up #230, the newline the pattern's ``.`` excludes plus two control characters it
#: does match — with plain path characters for bulk.
SCRIPT_ARTIFACT_PROPERTY_SEED = 20261218
SCRIPT_ARTIFACT_PROPERTY_RUNS = 24
_ARTIFACT_ALPHABET = "/.abc-\n\r\t"


def test_an_artifact_value_with_a_newline_is_refused_on_both_sides() -> None:
    """Review follow-up #230: the loader's predicate agrees with the pinned pattern on ``\n``.

    ``a\nb`` used to pass :func:`_is_artifact_path` (non-empty, not absolute, no ``..``
    component) while failing :data:`ARTIFACT_PATH_PATTERN`, whose ``.`` cannot match a
    newline — a value the loader accepted but the machine-readable contract (and the schema
    node pinned to the same string) rejects. The predicate now refuses it too, exactly one
    exit-2 issue on the artifact's seat, and the agreement is asserted against the compiled
    pattern itself rather than a second spelling of the rule.
    """
    pattern = re.compile(ARTIFACT_PATH_PATTERN)
    for value in ("a\nb", "\n", "a\n", "a\nb/c"):
        assert pattern.fullmatch(value) is None, value
        loaded, issues = load_chains(
            _config(_script_config(artifacts={"log": value})), workflows={}
        )
        assert loaded is None, value
        assert [issue.source for issue in issues] == [
            "chains.demo.steps[0].script.artifacts.log"
        ], value

    # The other control characters stay agreed in the accepting direction: the pattern's
    # ``.`` matches them, and so does the predicate. #230's pin covers both directions.
    for value in ("a\rb", "a\tb"):
        assert pattern.fullmatch(value) is not None, value
        loaded, issues = load_chains(
            _config(_script_config(artifacts={"log": value})), workflows={}
        )
        assert issues == [], value
        assert loaded is not None


def test_script_artifact_path_property(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Seeded property run (``seed``/``numRuns`` pinned above) over generated artifact values.

    Two invariants per sample. **Load:** the loader accepts a value exactly when Z57 (b)'s
    pattern matches it — ``chain_registry`` may not import :mod:`re` (its AST import set is
    pinned), so this is the proof that :func:`_is_artifact_path` is the pattern's structural
    equivalent rather than a second rule; a refused value yields exactly one issue on
    ``chains.demo.steps[0].script.artifacts.log``. **Record:** an accepted value is resolved
    once against the resolved ``cwd`` and recorded on the row as exactly
    ``{name: str(cwd / relpath)}``, with the definition's declared mapping unmutated.
    """
    pattern = re.compile(ARTIFACT_PATH_PATTERN)
    rng = random.Random(SCRIPT_ARTIFACT_PROPERTY_SEED)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda argv, **_kwargs: subprocess.CompletedProcess(
            argv, 0, stdout="", stderr=""
        ),
    )

    for case in range(SCRIPT_ARTIFACT_PROPERTY_RUNS):
        value = "".join(
            rng.choice(_ARTIFACT_ALPHABET) for _ in range(rng.randint(0, 6))
        )
        loaded, issues = load_chains(
            _config(_script_config(artifacts={"log": value})), workflows={}
        )
        accepted = pattern.fullmatch(value) is not None
        assert (issues == []) is accepted, value
        if not accepted:
            assert [issue.source for issue in issues] == [
                "chains.demo.steps[0].script.artifacts.log"
            ], value
            continue

        assert loaded is not None
        step = loaded["demo"].steps[0]
        assert step.script["artifacts"] == {"log": value}

        case_dir = tmp_path / f"case-{case}"
        case_dir.mkdir()
        paths = _paths(case_dir)
        repo, _, workspace = paths
        assert _run(loaded["demo"], paths) == 0
        record = state.load_chain(next((workspace.state_root / "chains").iterdir()))
        assert record.steps[0].artifacts == {"log": str(repo.root / value)}, value
        # Purity: the loaded definition's declared map still holds the declared value.
        assert step.script["artifacts"] == {"log": value}
