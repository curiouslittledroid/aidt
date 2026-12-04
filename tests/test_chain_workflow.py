"""Contract tests for the chain engine (07-C4.2; design §8.6, §14; contract §3.1/§5.2/§8/§10).

These tests are the executable specification of :mod:`aidw.workflows.chain`, one section per
requirement the task states:

- **ordering and binding** — the steps run in declared order, one at a time, and each
  ``run()`` receives exactly the resolved ``args:`` plus the engine-supplied subset its own
  signature accepts (contract §4.2, Req 1/Req 3);
- **stop-on-nonzero** — the first non-zero step exit is returned **unchanged** and no later
  step is dispatched (§3.1, §10);
- **the two refusals** — a ``script`` step is exit 2 with **no** chain record (§10's
  temporary row, narrowed to ``script`` by 07-C5.1), and an unresolvable token is exit 4
  naming step, token and why (§5.2) — the two are different contracts and are never
  collapsed; the ``gate`` step's own contract is ``tests/test_chain_gate_step.py``'s;
- **the record** — created before the first step, each row ``planned``→``running``→
  ``succeeded``/``failed`` with its exit code, resolved args and observed ``run_id`` (§8);
- **``--dry-run``** — the ordered plan, printed, with no record and no directory (§11);
- **the lock property** — through the seams a fake can expose: strict serial dispatch and the
  engine never calling :func:`aidw.lock.acquire` (design §8.6), never a bare "no two locks"
  assertion (a faked workflow never reaches a real ``lock.acquire`` — that lives inside each
  workflow's own ``run()``).

The five workflows' real signatures are pinned by a **hand-calculated** table
(:data:`EXPECTED_ENGINE_KEYWORDS`), never derived live from ``inspect.signature`` on both
sides: an intersection computed from the same source twice would move together and pass
silently. ``review`` is the workflow that proves the intersection matters — it declares no
``skip_gates``/``deny_gates``/``gate_default``, so a fake with the real shape raises
``TypeError`` if the engine passes the full engine-supplied set.
"""

from __future__ import annotations

import random
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any, Callable, Mapping

import pytest

from aidw import gates, lock, state
from aidw.chain_registry import (
    ENGINE_SUPPLIED,
    STEP_TYPES,
    ChainDefinition,
    ChainFieldError,
    StepDefinition,
    load_chains,
)
from aidw.chain_wiring import WORKFLOWS
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.target_config import TargetConfig
from aidw.workflows import chain

#: What one dispatch receives from the engine, per workflow, hand-calculated from the five
#: real ``run()`` signatures (contract §4.2: ``ENGINE_SUPPLIED`` minus the names a workflow
#: does not declare). ``review`` is the one that differs; the other four declare all nine.
_ALL_NINE = frozenset(
    {
        "repo",
        "aidt",
        "workspace",
        "approve_all",
        "skip_gates",
        "deny_gates",
        "gate_default",
        "dry_run",
        "stream",
    }
)
EXPECTED_ENGINE_KEYWORDS: dict[str, frozenset[str]] = {
    "prompt": _ALL_NINE,
    "implement": _ALL_NINE,
    # review.run: pr, repo, aidt, workspace, approve_all, strict, dry_run, force_model, stream.
    "review": frozenset({"repo", "aidt", "workspace", "approve_all", "dry_run", "stream"}),
    "fix": _ALL_NINE,
    "approve": _ALL_NINE,
}


# --------------------------------------------------------------------------- #
# Fixtures and helpers — a fake workflow module per dispatch, and no git spawn
# --------------------------------------------------------------------------- #


def _paths(tmp_path: Path) -> tuple[TargetRepo, ToolkitPaths, WorkspacePaths]:
    """The three roots the engine passes through, built without a repository.

    These tests never need git: the engine only forwards the typed objects to a workflow's
    ``run()``, and the chain record lives under the state root. ``state_root`` is
    ``<state base>/<repo slug>`` exactly as :meth:`WorkspacePaths.resolve` builds it, so
    ``<state root>/<repo-slug>/chains`` is contract §8's path.
    """
    target = tmp_path / "target"
    workspace = WorkspacePaths(
        workspace_root=tmp_path,
        state_root=tmp_path / "state" / "owner-repo",
        repo_slug="owner-repo",
    )
    repo = TargetRepo(root=target, git_dir=target / ".git", common_dir=target / ".git")
    return repo, ToolkitPaths.resolve(), workspace


def _fake(
    calls: list[dict[str, Any]],
    *,
    code: int = 0,
    review_shaped: bool = False,
    during: Callable[[WorkspacePaths], None] | None = None,
) -> SimpleNamespace:
    """A workflow module whose ``run()`` records its keywords and returns ``code``.

    ``review_shaped`` reproduces ``review.run()``'s accepted **engine** names: no
    ``skip_gates``/``deny_gates``/``gate_default``. The parameters are explicit (never
    ``**kwargs``), so a dispatch that passed one of those would raise ``TypeError`` — which is
    exactly the mid-chain failure Req 3 exists to prevent.
    """
    if review_shaped:

        def run(
            *,
            repo: Any,
            aidt: Any,
            workspace: Any,
            pr: int | None = None,
            approve_all: bool = False,
            dry_run: bool = False,
            stream: bool = False,
        ) -> int:
            calls.append(
                {
                    "repo": repo,
                    "aidt": aidt,
                    "workspace": workspace,
                    "pr": pr,
                    "approve_all": approve_all,
                    "dry_run": dry_run,
                    "stream": stream,
                }
            )
            if during is not None:
                during(workspace)
            return code

        return SimpleNamespace(run=run)

    def run(
        *,
        repo: Any,
        aidt: Any,
        workspace: Any,
        pr: int | None = None,
        strict: bool = False,
        approve_all: bool = False,
        skip_gates: Any = None,
        deny_gates: Any = None,
        gate_default: Any = None,
        dry_run: bool = False,
        stream: bool = False,
    ) -> int:
        calls.append(
            {
                "repo": repo,
                "aidt": aidt,
                "workspace": workspace,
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
        if during is not None:
            during(workspace)
        return code

    return SimpleNamespace(run=run)


def _fakes(
    calls: list[dict[str, Any]],
    *,
    codes: Mapping[str, int] | None = None,
    during: Callable[[WorkspacePaths], None] | None = None,
) -> dict[str, SimpleNamespace]:
    """All five workflows as fakes, so a chain may name any of them (``review``-shaped)."""
    codes = codes or {}
    return {
        name: _fake(
            calls,
            code=codes.get(name, 0),
            review_shaped=name == "review",
            during=during,
        )
        for name in WORKFLOWS
    }


def _step(step_id: str, workflow: str = "implement", **args: Any) -> StepDefinition:
    """One ``workflow`` step of a chain, exactly the model :func:`load_chains` returns."""
    return StepDefinition(
        id=step_id,
        type="workflow",
        workflow=workflow,
        args=MappingProxyType(dict(args)),
    )


def _definition(*steps: StepDefinition, name: str = "deliver") -> ChainDefinition:
    return ChainDefinition(name=name, steps=tuple(steps))


def _run(
    definition: ChainDefinition,
    inputs: Mapping[str, Any],
    paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths],
    workflows: Mapping[str, Any],
    **kwargs: Any,
) -> int:
    repo, aidt, workspace = paths
    return chain.run_chain(
        definition,
        inputs,
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        workflows=workflows,
        **kwargs,
    )


def _context(
    paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths],
    inputs: Mapping[str, Any] | None = None,
    *,
    dry_run: bool = False,
) -> chain.ChainContext:
    """The frozen resolver context the engine builds for one chain (Z53 (a))."""
    repo, aidt, workspace = paths
    return chain.ChainContext(
        repo=repo,
        aidt=aidt,
        workspace=workspace,
        inputs=MappingProxyType(dict(inputs or {})),
        dry_run=dry_run,
    )


def _chains_root(paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths]) -> Path:
    return paths[2].state_root / "chains"


def _records(
    paths: tuple[TargetRepo, ToolkitPaths, WorkspacePaths],
) -> list[state.ChainRecord]:
    """Every published chain record under the chains root, oldest first."""
    root = _chains_root(paths)
    if not root.is_dir():
        return []
    return [
        state.load_chain(directory)
        for directory in sorted(root.iterdir())
        if (directory / "chain.json").is_file()
    ]


def _tree(root: Path) -> dict[str, bytes]:
    """Every file under ``root`` with its bytes — the byte-identity check a dry run needs."""
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


# --------------------------------------------------------------------------- #
# Req 1: declared order, one at a time, and stop-on-nonzero
# --------------------------------------------------------------------------- #


def test_a_chain_dispatches_its_steps_in_declared_order(tmp_path: Path) -> None:
    """Req 1/§3.1: the steps run in the order the chain declares them, once each.

    Each step carries a distinct literal, so the shared call log pins both the order and the
    one-dispatch-per-step property (a re-run or a reordering shows up as the wrong list).
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    definition = _definition(
        _step("author", "prompt", pr=1),
        _step("build", "implement", pr=2),
        _step("check", "review", pr=3),
    )

    code = _run(definition, {}, paths, _fakes(calls))

    assert code == chain.EXIT_OK
    assert [call["pr"] for call in calls] == [1, 2, 3]
    record = _records(paths)[0]
    assert record.chain == "deliver"
    assert [row.id for row in record.steps] == ["author", "build", "check"]
    assert [row.workflow for row in record.steps] == ["prompt", "implement", "review"]


def test_steps_are_dispatched_strictly_one_at_a_time(tmp_path: Path) -> None:
    """Design §8.6: the chain is serial — the next dispatch starts after the previous returned.

    A faked workflow never reaches ``lock.acquire`` (that lives inside each real workflow's
    own ``run()``), so the observable half of "the chain holds no worktree lock and two steps
    never overlap" is the dispatch discipline: no step is entered while another is in flight.
    """
    paths = _paths(tmp_path)
    events: list[str] = []

    def enter(_workspace: WorkspacePaths) -> None:
        assert events.count("enter") == events.count("exit"), (
            "a second step was entered while an earlier one had not returned"
        )
        events.append("enter")
        events.append("exit")

    calls: list[dict[str, Any]] = []
    definition = _definition(_step("one"), _step("two"), _step("three"))

    assert _run(definition, {}, paths, _fakes(calls, during=enter)) == 0

    assert events == ["enter", "exit"] * 3


@pytest.mark.parametrize("code", [1, 2, 3, 4, 7])
def test_a_nonzero_step_exit_is_returned_unchanged(code: int, tmp_path: Path) -> None:
    """Req 1/§10: the first non-zero step exit is the chain's own, unrewritten.

    ``1``/``2``/``3``/``4`` keep design §14's meaning and an arbitrary code stays arbitrary:
    the chain layer never maps a step's code onto one of its own, and never continues.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    definition = _definition(
        _step("first", "prompt"), _step("second", "implement"), _step("third", "review", pr=3)
    )

    result = _run(definition, {}, paths, _fakes(calls, codes={"implement": code}))

    assert result == code
    # Exactly the prefix up to and including the failing step: the third never ran.
    assert len(calls) == 2
    rows = _records(paths)[0].steps
    assert [row.status for row in rows] == [
        state.SUCCEEDED,
        state.FAILED,
        state.PLANNED,
    ]
    assert [row.exit_code for row in rows] == [0, code, None]


# --------------------------------------------------------------------------- #
# Req 1/Req 3: argument binding and the dispatched keyword set
# --------------------------------------------------------------------------- #


def test_each_declared_input_type_binds_its_coerced_value(tmp_path: Path) -> None:
    """Req 1/§4.1: all four declared input types reach the workflow with their types.

    The CLI has already coerced and resolved the mapping before this engine call. This seam
    therefore pins the engine's observable contract: ``string`` remains a string, ``int`` and
    ``bool`` are not re-stringified, and ``path`` remains the resolved :class:`Path` object.
    """
    paths = _paths(tmp_path)
    received: dict[str, Any] = {}

    def run(
        *,
        repo: Any,
        aidt: Any,
        workspace: Any,
        text: str,
        count: int,
        enabled: bool,
        source: Path,
        dry_run: bool = False,
        stream: bool = False,
    ) -> int:
        received.update(
            text=text,
            count=count,
            enabled=enabled,
            source=source,
            dry_run=dry_run,
            stream=stream,
        )
        return 0

    definition = _definition(
        _step(
            "build",
            "implement",
            text="$input.text",
            count="$input.count",
            enabled="$input.enabled",
            source="$input.source",
        )
    )
    source = tmp_path / "source.md"
    source.write_text("x", encoding="utf-8")
    inputs = {"text": "hello", "count": 3, "enabled": True, "source": source}

    assert _run(
        definition,
        inputs,
        paths,
        {"implement": SimpleNamespace(run=run)},
    ) == 0

    assert received == {
        "text": "hello",
        "count": 3,
        "enabled": True,
        "source": source,
        "dry_run": False,
        "stream": False,
    }
    assert type(received["text"]) is str
    assert type(received["count"]) is int
    assert type(received["enabled"]) is bool
    assert isinstance(received["source"], Path)


def test_the_loaded_chain_path_binds_every_type(tmp_path: Path) -> None:
    """The hand-calculated two-step example, through the real loader (§4.1, §4.2).

    A chain with one input per declared type and two ``workflow`` steps. The **first** step
    exits non-zero, so its code is the chain's return value and the second step never runs —
    and the one dispatch that did happen received exactly the hand-calculated keyword set:
    the resolved ``path``/``string`` inputs it declares plus the engine's nine.
    """
    paths = _paths(tmp_path)
    spec = tmp_path / "spec.md"
    spec.write_text("x", encoding="utf-8")
    prompt = tmp_path / "07-C4.2-prompt.md"
    prompt.write_text("x", encoding="utf-8")
    calls: list[dict[str, Any]] = []

    def run(
        *,
        repo: Any,
        aidt: Any,
        workspace: Any,
        task_prompt_path: Path | None = None,
        pr: int | None = None,
        strict: bool = False,
        approve_all: bool = False,
        skip_gates: Any = None,
        deny_gates: Any = None,
        gate_default: Any = None,
        dry_run: bool = False,
        stream: bool = False,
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
        return 3

    workflows = {name: SimpleNamespace(run=run) for name in WORKFLOWS}
    chains, issues = load_chains(
        TargetConfig(
            schema_version=2,
            chains={
                "deliver": {
                    "inputs": {
                        "task": {"type": "string"},
                        "count": {"type": "int", "default": 2},
                        "flag": {"type": "bool", "default": False},
                        "spec": {"type": "path", "default": "spec.md"},
                    },
                    "steps": [
                        {
                            "id": "first",
                            "workflow": "implement",
                            "args": {"task_prompt_path": "$input.spec"},
                        },
                        {
                            "id": "second",
                            "workflow": "implement",
                            "args": {
                                "task_prompt_path": "$input.task",
                                "pr": "$input.count",
                                "strict": "$input.flag",
                            },
                        },
                    ],
                }
            },
        ),
        workflows=workflows,
    )
    assert issues == [] and chains is not None
    definition = chains["deliver"]
    inputs = {"task": prompt, "count": 5, "flag": True, "spec": spec}

    assert _run(definition, inputs, paths, workflows) == 3

    assert len(calls) == 1
    assert calls[0] == {
        "repo": paths[0],
        "aidt": paths[1],
        "workspace": paths[2],
        "task_prompt_path": spec,
        "pr": None,
        "strict": False,
        "approve_all": False,
        "skip_gates": None,
        "deny_gates": None,
        "gate_default": None,
        "dry_run": False,
        "stream": False,
    }
    # The resolved `path` input is a Path and the record stores the string it named (Z50).
    assert _records(paths)[0].steps[0].args == {"task_prompt_path": str(spec)}


def test_a_literal_argument_passes_through_unchanged(tmp_path: Path) -> None:
    """§5.2: a value that is not one whole token is a literal, never resolved."""
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []

    definition = _definition(
        _step("review", "review", pr=7),
        _step("build", "implement", strict=False),
    )

    assert _run(definition, {"pr": 11}, paths, _fakes(calls)) == 0

    assert calls[0]["pr"] == 7
    assert calls[1]["strict"] is False


def test_the_engine_supplies_exactly_the_contracts_nine_keywords(
    tmp_path: Path,
) -> None:
    """Req 3/§4.2: :data:`ENGINE_SUPPLIED` by equality, with the gate defaults intact.

    The four gate parameters sit at their **workflow** defaults until C5.3 compiles a step's
    ``gates:`` policy, and the CLI's legacy gate flags never reach them (an operator passing
    one is refused at exit 2 — :func:`chain.legacy_flag_refusal`). A name added to
    ``ENGINE_SUPPLIED`` fails here rather than being silently left out of every dispatch.
    """
    repo, aidt, workspace = _paths(tmp_path)

    supplied = chain.engine_supplied(
        repo=repo, aidt=aidt, workspace=workspace, dry_run=False, stream=True
    )

    assert set(supplied) == ENGINE_SUPPLIED
    assert supplied["repo"] is repo
    assert supplied["aidt"] is aidt
    assert supplied["workspace"] is workspace
    assert supplied["approve_all"] is False
    assert supplied["skip_gates"] is None
    assert supplied["deny_gates"] is None
    assert supplied["gate_default"] is None
    assert supplied["dry_run"] is False and supplied["stream"] is True


@pytest.mark.parametrize("workflow", sorted(EXPECTED_ENGINE_KEYWORDS))
def test_the_dispatched_keywords_are_pinned_per_workflow(
    workflow: str, tmp_path: Path
) -> None:
    """Req 3/§4.2: each real ``run()`` receives its accepted subset of the engine's nine."""
    repo, aidt, workspace = _paths(tmp_path)
    supplied = chain.engine_supplied(
        repo=repo, aidt=aidt, workspace=workspace, dry_run=False, stream=False
    )

    keywords = chain.dispatch_keywords(WORKFLOWS[workflow].run, supplied, {"pr": 4})

    assert set(keywords) == EXPECTED_ENGINE_KEYWORDS[workflow] | {"pr"}
    assert keywords["pr"] == 4


def test_a_review_step_never_receives_the_gate_parameters_it_does_not_declare(
    tmp_path: Path,
) -> None:
    """Req 3: a ``review`` step runs — ``skip_gates``/``deny_gates``/``gate_default`` absent.

    Passing them raises ``TypeError`` mid-chain after earlier steps have already run, which is
    why the intersection is derived from the signature. The fake's parameters are explicit and
    mirror ``review.run()``, so this fails loudly if the engine ever passes the full set.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []

    definition = _definition(_step("author", "prompt"), _step("check", "review", pr=9))

    assert _run(definition, {}, paths, _fakes(calls)) == 0

    assert set(calls[1]) == {
        "repo",
        "aidt",
        "workspace",
        "pr",
        "approve_all",
        "dry_run",
        "stream",
    }
    assert calls[1]["pr"] == 9


# --------------------------------------------------------------------------- #
# Req 5: a step type this build cannot dispatch is refused, never skipped
# --------------------------------------------------------------------------- #


def test_an_undispatchable_step_is_refused_at_exit_2_without_a_record(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Req 5/§10's temporary row: exit 2, one message naming id/type/owner, nothing run.

    Refused rather than skipped: a chain that ran its ``workflow`` prefix and recorded the
    rest ``skipped`` would report exit 0 having done none of what it declares, and exit 4
    would tell an operator with a complete config that their config was missing something.
    The chains root must not exist — no record, no directory, no partially-executed chain.

    Since 07-C5.1 ``script`` is the **only** undispatchable type (``gate`` is a checkpoint
    now), so this is the whole refusal: a ``gate`` row is never refused here.
    """
    step_type, owner = "script", chain.STEP_TYPE_OWNER["script"]
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    definition = _definition(
        _step("first", "prompt"),
        StepDefinition(id="checkpoint", type=step_type),
        _step("last", "implement"),
    )

    assert _run(definition, {}, paths, _fakes(calls)) == chain.EXIT_USAGE

    assert calls == []
    assert not _chains_root(paths).exists()
    stderr = capsys.readouterr().err
    assert "`checkpoint`" in stderr
    assert f"`{step_type}`" in stderr
    assert owner in stderr
    assert "nothing was run" in stderr


def test_the_undispatchable_owner_table_covers_every_undispatchable_type() -> None:
    """Req 5: the owner table and the dispatchable set cannot drift apart (C5.2).

    Re-baselined by 07-C5.1: ``gate`` moved into the dispatchable set and out of the owner
    table, leaving ``script`` alone. Both move together — if ``gate`` stayed in
    ``STEP_TYPE_OWNER`` the unsupported-step refusal would fire before the dry-run branch and
    the checkpoint plan line (§3.2) would be unreachable (design §17 Z55 (d)).
    """
    assert set(chain.STEP_TYPE_OWNER) == set(STEP_TYPES) - set(
        chain.DISPATCHABLE_STEP_TYPES
    )
    assert chain.DISPATCHABLE_STEP_TYPES == ("workflow", "gate")
    assert dict(chain.STEP_TYPE_OWNER) == {"script": "07-C5.2"}


def test_a_gate_step_is_dispatchable_and_a_denial_stops_the_chain(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Req 5/§3.2: ``gate`` is no longer refused — a denied checkpoint is exit 3, one record.

    The chain tree carries **exactly one** record (no retry, no second directory), the gate
    row is ``failed`` with exit 3 and the Z50 four-key mapping, the step after it stays
    ``planned`` and was never dispatched. The other read of this behaviour, with the pre-
    ``decide`` save and the authority arguments, is ``tests/test_chain_gate_step.py``'s.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    decisions: list[tuple[str, str, dict[str, Any]]] = []

    def deny(name: str, summary: str, **authority: Any) -> gates.GateOutcome:
        decisions.append((name, summary, authority))
        return gates.GateOutcome(name, False, gates.HUMAN_DENIED, "typed n")

    definition = _definition(
        _step("first", "prompt", pr=1),
        StepDefinition(id="checkpoint", type="gate", gate="merge-check"),
        _step("last", "implement", pr=2),
    )

    assert _run(definition, {}, paths, _fakes(calls), decide=deny) == chain.EXIT_DENIED

    assert len(decisions) == 1 and decisions[0][0] == "merge-check"
    assert [call["pr"] for call in calls] == [1]  # the third step was never dispatched
    records = _records(paths)
    assert len(records) == 1
    rows = records[0].steps
    assert [row.status for row in rows] == [state.SUCCEEDED, state.FAILED, state.PLANNED]
    assert rows[1].exit_code == chain.EXIT_DENIED
    assert rows[1].gate == {
        "name": "merge-check",
        "approved": False,
        "mechanism": gates.HUMAN_DENIED,
        "detail": "typed n",
    }
    assert "merge-check" in capsys.readouterr().err

# --------------------------------------------------------------------------- #
# Req 6: an unresolvable token is exit 4 (never exit 2, which is the load-time shape)
# --------------------------------------------------------------------------- #


def test_an_unresolvable_token_stops_the_chain_at_exit_4(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Req 6/§5.2/§10: a well-formed token with no registered resolver, naming all three.

    The one family still without a resolver is ``step`` — 07-C4.3 registered ``builtin`` — so
    ``<step>.output.<key>`` is the reachable exit-4 case, and its reason names the task that
    lands it (07-C5.2). A malformed token is exit 2 at load and never reaches here — the two
    contracts are not collapsed. The chain record exists (it is created before the first
    step, §8) and the refused row stays ``planned``: the step was never dispatched, so a
    ``failed`` row would fabricate an attempt that did not happen.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    definition = _definition(
        _step("first", "review", pr=7),
        _step("second", "implement"),
        _step("third", "fix", pr="second.output.summary"),
    )

    assert _run(definition, {}, paths, _fakes(calls)) == chain.EXIT_REFUSED

    assert [call["pr"] for call in calls] == [7, None]
    stderr = capsys.readouterr().err
    assert "`third`" in stderr
    assert "`second.output.summary`" in stderr
    assert "07-C5.2" in stderr
    assert "nothing was run" in stderr
    rows = _records(paths)[0].steps
    assert [row.status for row in rows] == [
        state.SUCCEEDED,
        state.SUCCEEDED,
        state.PLANNED,
    ]
    assert rows[2].exit_code is None


def test_a_token_family_without_a_resolver_is_unresolvable_or_unknown(
    tmp_path: Path,
) -> None:
    """§5.2/§11: exit 4 in a real run, ``unknown (dry-run)`` in a plan (prompt-fixed (c)).

    The two readings are deliberately different: a plan must not refuse for a value it was
    never going to fetch (``--dry-run`` exits 0 after printing), and it must not invent one.
    """
    assert chain.RESOLVERS.keys() == {"input", "builtin"}
    paths = _paths(tmp_path)
    context = _context(paths)
    for token in ("step.output.key", "step.output.other"):
        with pytest.raises(chain.UnresolvableToken) as excinfo:
            chain.resolve_token(token, context)
        assert excinfo.value.token == token
        assert "07-C5.2" in excinfo.value.reason

    # The same absent value is `unknown (dry-run)` on a plan, whichever family reported it:
    # an unregistered family, and a *registered* built-in with no repo state behind it.
    dry = _context(paths, dry_run=True)
    for token in ("step.output.key", "task_worktree"):
        assert chain.resolve_token(token, dry) == "unknown (dry-run)"

    # `$input` resolves from the chain's inputs (the other registered family is `builtin`).
    assert chain.resolve_token("$input.x", _context(paths, {"x": 1})) == 1
    # A literal is not a token and is returned as itself.
    assert chain.resolve_token("main", context) == "main"
    # An undeclared input cannot come from a loaded chain, but it fails closed rather than
    # raising `KeyError` mid-chain.
    with pytest.raises(chain.UnresolvableToken):
        chain.resolve_token("$input.missing", context)


# --------------------------------------------------------------------------- #
# Req 4: the record — created before the first step, updated after each
# --------------------------------------------------------------------------- #


def test_the_record_exists_while_the_first_step_runs(tmp_path: Path) -> None:
    """Req 4/§8: ``create_chain_run`` publishes before the first step; rows go ``running``."""
    paths = _paths(tmp_path)
    observed: list[str] = []

    def inspect_record(workspace: WorkspacePaths) -> None:
        directory = sorted((workspace.state_root / "chains").iterdir())[0]
        observed.append(state.load_chain(directory).steps[0].status)

    calls: list[dict[str, Any]] = []
    definition = _definition(_step("first", "prompt"), _step("second", "implement"))

    assert _run(definition, {}, paths, _fakes(calls, during=inspect_record)) == 0

    # While the first step's `run()` executes, its row is already `running` in the record.
    assert observed[0] == state.RUNNING


def test_the_record_is_written_and_updated_on_a_real_run(tmp_path: Path) -> None:
    """Req 4/§8: exit code, resolved args, timing and the observed ``run_id`` per row."""
    paths = _paths(tmp_path)
    runs_root = paths[2].state_root / "runs"
    calls: list[dict[str, Any]] = []

    def make_run(name: str) -> Callable[[WorkspacePaths], None]:
        def during(workspace: WorkspacePaths) -> None:
            # A real workflow creates its own run; the fake does the same so the engine's
            # observation seam has something to observe.
            state.create_run(
                workspace.state_root / "runs",
                workspace.workspace_root,
                name,
                label=f"t-{name}",
            )

        return during

    workflows = {
        name: _fake(calls, during=make_run(name)) for name in WORKFLOWS
    }
    definition = _definition(_step("first", "prompt"), _step("second", "implement", pr=5))

    assert _run(definition, {}, paths, workflows) == 0

    records = _records(paths)
    assert len(records) == 1
    record = records[0]
    assert record.chain == "deliver"
    assert record.chain_run_id and record.chain_run_id != state.PLANNED_CHAIN_RUN_ID
    assert [row.id for row in record.steps] == ["first", "second"]
    assert [row.workflow for row in record.steps] == ["prompt", "implement"]
    for row in record.steps:
        assert row.status == state.SUCCEEDED
        assert row.exit_code == 0
        assert row.started_at is not None and row.ended_at is not None
        assert row.succeeded is True
    assert record.steps[1].args == {"pr": 5}
    # Each row names the run its own workflow produced — observed, never read back.
    for row in record.steps:
        produced = {
            run.run_id
            for run in state.list_runs(runs_root)
            if run.workflow == row.workflow
        }
        assert len(produced) == 1
        assert row.run_id in produced


def test_a_step_that_produces_no_run_records_no_run_id(tmp_path: Path) -> None:
    """Req 4: no new run ⇒ ``None`` — observed, never guessed or read back from ``run()``.

    ``run()`` returns only an ``int`` and the five signatures are unchanged, so the chain
    observes what appeared in ``runs/``. A workflow that refuses before ``create_run`` leaves
    nothing, and a fabricated id would point at a run that never happened.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []

    assert _run(_definition(_step("only", "review", pr=1)), {}, paths, _fakes(calls)) == 0

    assert _records(paths)[0].steps[0].run_id is None
    assert state.list_runs(paths[2].state_root / "runs") == []


# --------------------------------------------------------------------------- #
# Req 4/§11: the dry run prints the plan and writes nothing
# --------------------------------------------------------------------------- #


def test_the_dry_run_prints_the_ordered_plan_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Req 4/§11: step id, type, workflow and resolved args; no record, no directory.

    The whole state tree is byte-identical afterwards: the chains root does not exist, no run
    directory is created and no dispatch happens — a dry run can never become a ``--resume``
    target (design §9.4).
    """
    paths = _paths(tmp_path)
    prompt = tmp_path / "prompt.md"
    prompt.write_text("x", encoding="utf-8")
    calls: list[dict[str, Any]] = []
    before = _tree(tmp_path)
    definition = _definition(
        _step("author", "prompt"),
        _step("build", "implement", task_prompt_path="$input.prompt"),
    )

    assert _run(definition, {"prompt": prompt}, paths, _fakes(calls), dry_run=True) == 0

    assert calls == []
    assert not _chains_root(paths).exists()
    assert not paths[2].state_root.exists()
    assert _tree(tmp_path) == before
    lines = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("chain:")
    ]
    assert len(lines) == 2
    assert "author" in lines[0] and "workflow" in lines[0] and "prompt" in lines[0]
    assert "build" in lines[1] and "implement" in lines[1]
    assert str(prompt) in lines[1]
    # The plan is the ordered one: `lines` keeps the printed order, so the author's line is
    # the first one and the build's the second (never the reverse).
    assert "author" in lines[0] and "build" not in lines[0]


def test_the_dry_run_renders_an_unregistered_token_as_unknown(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """§11/prompt-fixed (c): an absent built-in renders ``unknown (dry-run)``, never refuses.

    ``pr_worktree`` is the network-dependent built-in (§5.4): a plan must render it
    ``unknown (dry-run)`` without any ``gh`` call, so no run state and no repository are
    needed to reach the case.
    """
    paths = _paths(tmp_path)
    calls: list[dict[str, Any]] = []
    definition = _definition(_step("fix", "fix", pr="pr_worktree"))

    assert _run(definition, {}, paths, _fakes(calls), dry_run=True) == 0

    assert calls == []
    assert not _chains_root(paths).exists()
    assert "unknown (dry-run)" in capsys.readouterr().out


# --------------------------------------------------------------------------- #
# Req 8: the chain holds no worktree lock (design §8.6)
# --------------------------------------------------------------------------- #


def test_the_engine_never_takes_a_worktree_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Design §8.6: the chain acquires no worktree lock; each workflow keeps its own.

    ``aidw.lock.acquire`` is the only way a worktree lock is taken (each real workflow's
    ``run()`` calls it), so patching it to raise proves the **engine** never does — a faked
    workflow never reaches it, which is why this is the seam the property is observable
    through. The chain record's own mutex is ``state.py``'s ``_write_lock``
    (``chain.json.lock``), not this lock, so the record writes survive the patch.
    """
    paths = _paths(tmp_path)
    acquired: list[Any] = []

    def refuse(*args: Any, **kwargs: Any) -> Any:
        acquired.append((args, kwargs))
        raise AssertionError("the chain engine must take no worktree lock")

    monkeypatch.setattr(lock, "acquire", refuse)
    calls: list[dict[str, Any]] = []
    definition = _definition(_step("one", "prompt"), _step("two", "implement"))

    assert _run(definition, {}, paths, _fakes(calls)) == 0

    assert acquired == []
    assert len(calls) == 2
    assert _records(paths)[0].steps[1].status == state.SUCCEEDED


# --------------------------------------------------------------------------- #
# Req 3 (the CLI half) and purity
# --------------------------------------------------------------------------- #


def test_legacy_flags_are_refused_on_a_configured_chain(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Req 3: a non-default legacy flag is exit 2 naming it, and defaults are harmless.

    A configured chain takes gate authority from its declared ``gates:`` policy (§7.2, C5.3)
    and inputs from ``--set`` only (§4.1, §11), so ``--deny-gates``/``--yes`` here would be
    silently dropped — the failure the refusal exists to prevent.
    """
    assert chain.legacy_flag_refusal("deliver", dict(chain.LEGACY_FLAG_DEFAULTS)) is None
    assert chain.legacy_flag_refusal("deliver", {}) is None
    capsys.readouterr()

    assert chain.legacy_flag_refusal("deliver", {"--yes": True}) == chain.EXIT_USAGE
    stderr = capsys.readouterr().err
    assert "chain `deliver`" in stderr
    assert "`--yes`" in stderr
    assert "`gates:`" in stderr and "`--set`" in stderr
    assert "nothing was run" in stderr

    refused = chain.legacy_flag_refusal(
        "deliver", {"--yes": True, "--deny-gates": ["approve-followups"]}
    )
    assert refused == chain.EXIT_USAGE
    both = capsys.readouterr().err
    assert "`--yes`" in both and "`--deny-gates`" in both


def test_the_legacy_flag_table_is_the_surface_a_configured_chain_cannot_use() -> None:
    """Req 3: the ten legacy-only flags, with the defaults a configured chain tolerates."""
    assert [flag for flag, _default in chain.LEGACY_FLAG_DEFAULTS] == [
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
    ]
    defaults = dict(chain.LEGACY_FLAG_DEFAULTS)
    assert defaults["--max-iterations"] == 10
    assert defaults["--pr"] is None and defaults["--gate-default"] is None
    assert defaults["--skip-gates"] == [] and defaults["--deny-gates"] == []


def test_the_engine_does_not_mutate_its_inputs(tmp_path: Path) -> None:
    """Purity: the resolved inputs and the chain definition are read, never written.

    The chain carries a ``gate`` step too (07-C5.1), because the checkpoint reads the step's
    ``requires:`` and ``gate:`` values and must not write either back.
    """
    paths = _paths(tmp_path)
    inputs = {"label": "07-C4.2", "count": 3}
    supplied = dict(inputs)
    calls: list[dict[str, Any]] = []
    gate_step = StepDefinition(
        id="check",
        type="gate",
        gate="ship",
        requires=(MappingProxyType({"token": "$input.count"}),),
    )
    definition = _definition(_step("one", "implement", pr="$input.count"), gate_step)
    declared = dict(definition.steps[0].args)
    required = tuple(gate_step.requires)

    def approve(name: str, summary: str, **_authority: Any) -> gates.GateOutcome:
        return gates.GateOutcome(name, True, gates.HUMAN)

    assert _run(definition, inputs, paths, _fakes(calls), decide=approve) == 0

    assert inputs == supplied
    assert dict(definition.steps[0].args) == declared
    assert gate_step.gate == "ship" and tuple(gate_step.requires) == required


# --------------------------------------------------------------------------- #
# Seeded property run
# --------------------------------------------------------------------------- #

#: Pinned ``seed`` + ``numRuns`` (no ``hypothesis`` in this repo: pytest only, AGENTS.md
#: "Tests"). The sample *is* the seed, so a failure reproduces exactly.
CHAIN_ENGINE_PROPERTY_SEED = 20261215
CHAIN_ENGINE_PROPERTY_RUNS = 24

#: Sampled without replacement, so one fake per workflow suffices: each step names a distinct
#: workflow and its own exit code is the code the chain must stop on (or ignore).
_PROPERTY_WORKFLOWS = ("prompt", "implement", "review", "fix", "approve")
_PROPERTY_CODES = (0, 0, 0, 1, 2, 3, 4, 7)


def test_chain_engine_property(tmp_path: Path) -> None:
    """Seeded property run (``seed``/``numRuns`` pinned above) over generated chains.

    Invariants for every sample: the chain returns its **first** non-zero step code and
    nothing else; exactly the prefix up to and including that step is dispatched, in declared
    order; every dispatched row records its code, its resolved ``args`` and its declared
    workflow; every later row stays ``planned`` with no exit code; and the caller's inputs and
    definitions are unmutated.
    """
    rng = random.Random(CHAIN_ENGINE_PROPERTY_SEED)

    for case in range(CHAIN_ENGINE_PROPERTY_RUNS):
        paths = _paths(tmp_path / f"case-{case}")
        names = rng.sample(_PROPERTY_WORKFLOWS, rng.randint(1, len(_PROPERTY_WORKFLOWS)))
        prs = {name: rng.randint(1, 9) for name in names}
        codes = {name: rng.choice(_PROPERTY_CODES) for name in names}
        steps = tuple(_step(f"s{index}", name, pr=prs[name]) for index, name in enumerate(names))
        definition = _definition(*steps)
        declared = [(step.id, dict(step.args)) for step in steps]

        calls: list[dict[str, Any]] = []
        workflows = _fakes(calls, codes=codes)
        inputs = {"label": "07-C4.2", "count": rng.randint(1, 3)}
        supplied = dict(inputs)

        failing = next(
            (index for index, name in enumerate(names) if codes[name] != 0), None
        )
        expected = 0 if failing is None else codes[names[failing]]
        dispatched = len(names) if failing is None else failing + 1

        result = _run(definition, inputs, paths, workflows)

        assert result == expected, case
        assert len(calls) == dispatched, case
        assert [call["pr"] for call in calls] == [prs[name] for name in names[:dispatched]]

        record = _records(paths)[0]
        assert record.chain == "deliver", case
        assert [row.id for row in record.steps] == [step_id for step_id, _ in declared], case
        assert [row.workflow for row in record.steps] == list(names), case
        for index, row in enumerate(record.steps):
            if index < dispatched:
                assert dict(row.args) == declared[index][1], case
                assert row.exit_code == codes[names[index]], case
                assert row.status == (
                    state.SUCCEEDED if codes[names[index]] == 0 else state.FAILED
                ), case
            else:
                assert row.status == state.PLANNED, case
                assert row.exit_code is None, case
        assert inputs == supplied, case


def test_a_record_row_the_chain_does_not_declare_fails_closed() -> None:
    """A caller bug (a record built from another chain) raises rather than skipping a step."""
    record = state.ChainRecord(chain="deliver", chain_run_id="x")

    with pytest.raises(ChainFieldError):
        chain._row(record, "missing")
