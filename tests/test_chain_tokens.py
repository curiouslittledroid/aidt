"""Contract tests for the five built-in chain tokens (07-C4.3; contract §4.1/§5.4/§6/§10/§11).

These tests are the executable specification of the ``builtin`` token family — the one family
07-C4.3 registers in :data:`aidw.workflows.chain.RESOLVERS` — and of the ``requires:`` /
``on_unmet`` evaluation that consumes it. One section per requirement:

- **the five values** (§5.4) — each token's resolved value against a real §3.2 worktree
  layout and real run state, including the hand-calculated branch derivation;
- **each unmet case** — an absent worktree (with the copy-pasteable ``git worktree add``),
  an absent prompt, a failed ``gh``, a PR head with no local worktree, no recorded PR at all,
  a malformed ``branch_pattern``, and a chain that declares neither ``phase`` nor ``task``:
  every one is exit 4 through :class:`aidw.workflows.chain.UnresolvableToken`, never a
  ``KeyError`` and never exit 2;
- **the boolean rule** (§6) — ``review_followups: false`` is unmet, a ``bool`` ``$input``
  resolving ``false`` is unmet, and an ``int`` ``0`` or an empty ``string`` is a value;
- **``--dry-run``** (§11) — every absent built-in, and ``pr_worktree`` always, render
  ``unknown (dry-run)`` with **no** ``gh`` call, and a plan with ``requires:`` (even a
  recorded ``followups_published: false``) prints in full and exits 0;
- **the closed exit-code set** (§10) — ``on_unmet: fail`` returns 4 with no dispatch and the
  row still ``planned``; ``on_unmet: end`` returns 0 with the "nothing to do" message on
  **stderr** and ``chain complete.`` as the whole stdout side (contract §13, 07-C6.2).

The seeded property run at the end compares the engine against the test's **own** model of
the repo state, so the engine and the oracle cannot drift together silently.
"""

from __future__ import annotations

import os
import random
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any, Mapping

import pytest
from typer.testing import CliRunner

from aidw import discovery, github, git, state
from aidw.cli import app
from aidw.chain_registry import (
    BUILTIN_TOKENS,
    ChainDefinition,
    ChainInput,
    StepDefinition,
)
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.workflows import chain
from aidw.workflows import implement as implement_workflow

#: The branch §4.1's reserved inputs format to under ``repo.branch_pattern``'s default.
PHASE = "07"
TASK = "C4.3"
BRANCH = f"{PHASE}-{TASK}"

#: A second task branch created **without** a prompt, for the `task_prompt` unmet case.
PROMPTLESS_TASK = "C4.4"

#: A task id with no worktree at all, for the `task_worktree` unmet case.
ABSENT_TASK = "Z9.9"

BUILTINS = ("task_worktree", "pr_worktree", "pr_number", "task_prompt", "review_followups")

#: The resolved ``paths.implementation_results_dir`` the fixture context carries — where
#: ``task_prompt`` looks for ``<branch>/<branch>-prompt.md`` (04-X4.1).
RESULTS_DIR = "docs/implementation-results"


# --------------------------------------------------------------------------- #
# The fixture world: a real §3.2 layout, real run state, a faked `gh`
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class World:
    """One temporary workspace: control + task worktrees, the prompt, and the three roots."""

    repo: TargetRepo
    aidt: ToolkitPaths
    workspace: WorkspacePaths
    control: Path
    worktree: Path
    prompt: Path
    promptless: Path

    def context(
        self, inputs: Mapping[str, Any] | None = None, *, dry_run: bool = False
    ) -> chain.ChainContext:
        """The frozen context the engine builds for one chain (Z53 (a))."""
        return chain.ChainContext(
            repo=self.repo,
            aidt=self.aidt,
            workspace=self.workspace,
            inputs=MappingProxyType(
                dict(inputs if inputs is not None else {"phase": PHASE, "task": TASK})
            ),
            dry_run=dry_run,
            implementation_results_dir=RESULTS_DIR,
        )

    @property
    def runs_root(self) -> Path:
        return discovery.runs_root(self.workspace)

    def record_implement(self, *, branch: str = BRANCH, number: Any, label: str) -> None:
        """An ``implement`` run whose state carries the ``pr.number`` ``/pr`` recorded."""
        state.create_run(
            self.runs_root,
            self.control,
            discovery.IMPLEMENT_WORKFLOW,
            label=label,
            pr={"number": number},
            branch=branch,
        )

    def record_review(
        self, *, number: Any, published: bool | None, label: str
    ) -> None:
        """A ``review`` run's state; ``published=None`` writes no I2 marker at all."""
        pr: dict[str, Any] = {} if number is None else {"number": number}
        if published is not None:
            pr[discovery.PR_FOLLOWUPS] = published
        state.create_run(
            self.runs_root,
            self.control,
            discovery.REVIEW_WORKFLOW,
            label=label,
            pr=pr,
        )


@pytest.fixture
def world(tmp_path: Path, worktree_repo: Any) -> World:
    """The §3.2 layout plus the task worktree the branch derivation must find (E2.9).

    The prompt is written **only** in the task worktree, and a decoy of the same name is
    written into the control worktree: §5.4 says ``task_prompt`` is read inside the task
    worktree, never the control worktree, and the decoy makes that assertion real.
    """
    control = worktree_repo.control
    worktree = worktree_repo.add_task(BRANCH)
    promptless = worktree_repo.add_task(f"{PHASE}-{PROMPTLESS_TASK}")

    prompt = worktree / RESULTS_DIR / BRANCH / f"{BRANCH}-prompt.md"
    prompt.parent.mkdir(parents=True, exist_ok=True)
    prompt.write_text("body\n", encoding="utf-8")

    # The decoy sits at the same repo-relative path in the *control* worktree (04-X4.1: the
    # prompt has no directory of its own, so its home is the task's results directory).
    decoy = control / RESULTS_DIR / BRANCH / f"{BRANCH}-prompt.md"
    decoy.parent.mkdir(parents=True, exist_ok=True)
    decoy.write_text("decoy\n", encoding="utf-8")

    target = TargetRepo.resolve(control)
    return World(
        repo=target,
        aidt=ToolkitPaths.resolve(),
        workspace=WorkspacePaths.resolve(
            target, state_dir_override=tmp_path / "state"
        ),
        control=control,
        worktree=worktree,
        prompt=prompt.resolve(),
        promptless=promptless,
    )


def _fake_pr_view(
    monkeypatch: pytest.MonkeyPatch, payload: dict[str, Any] | None
) -> list[tuple[Path, int]]:
    """Stand in for ``gh pr view`` and record every call (a plan must make none)."""
    calls: list[tuple[Path, int]] = []

    def view(repo: Path, pr: int) -> dict[str, Any] | None:
        calls.append((repo, pr))
        return payload

    monkeypatch.setattr(github, "pr_view", view)
    return calls


def _no_gh(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail loudly if anything reaches ``gh`` — the dry-run and no-PR assertions."""

    def view(repo: Path, pr: int) -> dict[str, Any] | None:
        raise AssertionError(f"no `gh pr view` may be made here, got ({repo}, {pr})")

    monkeypatch.setattr(github, "pr_view", view)


#: A workflow fake that records its dispatch and returns 0 — no real Pi, no real workflow.
def _steps(*, requires: tuple[Mapping[str, Any], ...] = ()) -> StepDefinition:
    return StepDefinition(
        id="deliver",
        type="workflow",
        workflow="implement",
        requires=requires,
    )


def _definition(
    *steps: StepDefinition,
    inputs: Mapping[str, ChainInput] | None = None,
    name: str = "deliver",
) -> ChainDefinition:
    return ChainDefinition(
        name=name,
        inputs=MappingProxyType(dict(inputs or {})),
        steps=tuple(steps),
    )


def _declared_inputs() -> dict[str, ChainInput]:
    """The two inputs §4.1 reserves for the built-ins' branch source."""
    return {
        "phase": ChainInput(name="phase", type="string"),
        "task": ChainInput(name="task", type="string"),
    }


def _fake_workflow(calls: list[dict[str, Any]]) -> dict[str, SimpleNamespace]:
    """All five workflows as one recording fake, so a chain may name any of them."""

    def run(**kwargs: Any) -> int:
        calls.append(kwargs)
        return 0

    return {name: SimpleNamespace(run=run) for name in ("prompt", "implement", "review", "fix", "approve")}


def _run_chain(
    world: World,
    definition: ChainDefinition,
    inputs: Mapping[str, Any],
    *,
    dry_run: bool = False,
) -> tuple[int, list[dict[str, Any]]]:
    calls: list[dict[str, Any]] = []
    code = chain.run_chain(
        definition,
        inputs,
        repo=world.repo,
        aidt=world.aidt,
        workspace=world.workspace,
        dry_run=dry_run,
        workflows=_fake_workflow(calls),
    )
    return code, calls


def _records(world: World) -> list[state.ChainRecord]:
    root = world.workspace.state_root / "chains"
    if not root.is_dir():
        return []
    return [
        state.load_chain(directory)
        for directory in sorted(root.iterdir())
        if (directory / "chain.json").is_file()
    ]


def _tree(root: Path) -> dict[str, bytes]:
    """Every file under ``root`` with its bytes — the byte-identity a dry run must keep."""
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


#: §5.4's Type column as the Python type each value must have (Req 1).
_PYTHON_TYPES: dict[str, type] = {"path": Path, "int": int, "bool": bool}


def test_the_builtin_tables_cover_the_contracts_closed_set() -> None:
    """§5.4: one resolver and one type per declared built-in — a name cannot half-land.

    ``BUILTIN_TOKENS`` is the contract's closed set (pinned here against the engine's two
    tables by equality), so adding a built-in without a resolver or without a type fails
    this test instead of resolving as a literal or skipping the boolean rule.
    """
    assert set(chain.BUILTIN_RESOLVERS) == set(BUILTIN_TOKENS)
    assert set(chain.BUILTIN_TOKEN_TYPES) == set(BUILTIN_TOKENS)
    assert [
        name for name in BUILTIN_TOKENS if chain.BUILTIN_TOKEN_TYPES[name] == "bool"
    ] == ["review_followups"]
    assert chain.NETWORK_BUILTINS == {"pr_worktree"}


def test_each_resolved_value_has_its_declared_python_type(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Req 1: the §5.4 Type column is what ``resolve_token`` actually returns.

    Checked with ``type(...) is`` rather than ``isinstance`` for the scalars because ``bool``
    subclasses ``int``: a ``pr_number`` that came back ``True`` would pass an ``int`` check
    and be a wrong value. ``path`` is an ``isinstance`` check because ``Path`` is an alias of
    the concrete class (``PosixPath`` here).
    """
    _fake_pr_view(monkeypatch, {"number": 42, "headRefName": BRANCH})
    world.record_implement(number=42, label=BRANCH)
    world.record_review(number=42, published=False, label="pr-42-nothing")
    context = world.context()

    for token in BUILTIN_TOKENS:
        value = chain.resolve_token(token, context)
        declared = chain.BUILTIN_TOKEN_TYPES[token]
        if declared == "path":
            assert isinstance(value, Path), (token, value)
        else:
            assert type(value) is _PYTHON_TYPES[declared], (token, value)


# --------------------------------------------------------------------------- #
# §5.4: the five values, resolved
# --------------------------------------------------------------------------- #


def test_task_worktree_and_task_prompt_resolve_from_the_task_branch(world: World) -> None:
    """§5.4/§4.1: the branch is ``repo.branch_pattern`` formatted from ``phase``/``task``.

    Hand-calculated: the default pattern is ``{phase}-{task}``, the reserved inputs are
    ``07``/``C4.3``, so the branch is ``07-C4.3`` — and the value is the worktree
    ``git.worktree_for_branch`` reports for it, not a path this code composes. The prompt is
    the one **inside** the task worktree; the control worktree holds a same-named decoy that
    the token must never return.
    """
    context = world.context()

    branch = discovery.branch_name(world.repo, context.inputs)
    assert branch == world.repo.branch_pattern.format(phase=PHASE, task=TASK)
    assert branch == BRANCH
    assert git.worktree_for_branch(world.repo.root, branch) == world.worktree

    assert chain.resolve_token("task_worktree", context) == world.worktree

    # A later matching file wins, and both candidates are searched inside the task worktree.
    newer = world.worktree / RESULTS_DIR / BRANCH / f"{BRANCH}-new.md"
    newer.write_text("newest\n", encoding="utf-8")
    newest_mtime = world.prompt.stat().st_mtime + 1
    os.utime(newer, (newest_mtime, newest_mtime))
    prompt = chain.resolve_token("task_prompt", context)
    assert prompt == newer
    assert prompt.parent.parent.parent.parent == world.worktree
    assert (world.control / RESULTS_DIR / BRANCH / f"{BRANCH}-prompt.md").is_file()


def test_pr_number_reads_the_newest_recorded_implement_run(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§5.4: ``pr_number`` is the newest ``implement`` run's ``pr.number`` — never ``gh``."""
    _no_gh(monkeypatch)
    world.record_implement(number=41, label=f"{BRANCH}-a")
    world.record_implement(number=42, label=f"{BRANCH}-b")

    assert chain.resolve_token("pr_number", world.context()) == 42


def test_pr_worktree_costs_exactly_one_gh_view_and_locates_the_head(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§5.4: one ``gh pr view``, its ``headRefName``, that branch's local worktree."""
    calls = _fake_pr_view(monkeypatch, {"number": 42, "headRefName": BRANCH})
    world.record_implement(number=42, label=BRANCH)

    assert chain.resolve_token("pr_worktree", world.context()) == world.worktree
    assert calls == [(world.repo.root, 42)]


def test_review_followups_resolves_true_for_an_absent_record_of_a_known_pr(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§5.4/§6/I2: ``true`` on absence, ``true`` if any published, ``false`` if all did not."""
    _no_gh(monkeypatch)
    world.record_implement(number=42, label=BRANCH)
    context = world.context()

    # No review run of this PR at all: decision I2's pre-I2 fallback keeps `fix` running.
    assert chain.resolve_token("review_followups", context) is True

    # A review run that recorded no marker is not evidence either way.
    world.record_review(number=42, published=None, label="pr-42-unmarked")
    assert chain.resolve_token("review_followups", context) is True

    world.record_review(number=42, published=False, label="pr-42-nothing")
    assert chain.resolve_token("review_followups", context) is False

    # An earlier round's follow-ups outlive a later "nothing to publish" review.
    world.record_review(number=42, published=True, label="pr-42-published")
    assert chain.resolve_token("review_followups", context) is True


# --------------------------------------------------------------------------- #
# §5.4/§10: every unmet case is exit 4 through `UnresolvableToken`
# --------------------------------------------------------------------------- #


def test_an_absent_worktree_names_the_worktree_add_command(world: World) -> None:
    """§5.4: the same copy-pasteable ``git worktree add`` the chains print today."""
    context = world.context({"phase": PHASE, "task": ABSENT_TASK})
    expected = implement_workflow.worktree_add_command(
        world.workspace, f"{PHASE}-{ABSENT_TASK}", world.repo.base_branch
    )

    with pytest.raises(chain.UnresolvableToken) as excinfo:
        chain.resolve_token("task_worktree", context)

    assert excinfo.value.token == "task_worktree"
    assert f"{PHASE}-{ABSENT_TASK}" in excinfo.value.reason
    assert expected in excinfo.value.reason
    assert expected.startswith("git -C ")


def test_an_absent_prompt_is_unmet_inside_the_task_worktree(world: World) -> None:
    """§5.4: the prompt is read in the task worktree; absent there is exit 4 (not run.py's 2)."""
    context = world.context({"phase": PHASE, "task": PROMPTLESS_TASK})

    with pytest.raises(chain.UnresolvableToken) as excinfo:
        chain.resolve_token("task_prompt", context)

    assert excinfo.value.token == "task_prompt"
    assert f"{PHASE}-{PROMPTLESS_TASK}*.md" in excinfo.value.reason
    assert str(world.promptless) in excinfo.value.reason


def test_no_recorded_pr_makes_all_three_pr_derived_tokens_unmet_without_gh(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§5.4/Req 4: the first run of a chain has no PR yet — unmet, and never ``gh pr view``.

    ``pr_worktree`` short-circuits **before** the network call, and an ``int``-only
    comparison would be wrong in both directions: a review run that recorded no ``number``
    must not match anyone's PR, and ``review_followups`` must not resolve ``True`` for a PR
    that does not exist.
    """
    _no_gh(monkeypatch)
    world.record_review(number=None, published=True, label="pr-unknown")
    context = world.context()

    for token in ("pr_number", "pr_worktree", "review_followups"):
        with pytest.raises(chain.UnresolvableToken) as excinfo:
            chain.resolve_token(token, context)
        assert excinfo.value.token == token
        assert "no `implement` run recorded a PR number" in excinfo.value.reason
        assert BRANCH in excinfo.value.reason


def test_a_failed_gh_call_and_a_head_with_no_local_worktree_are_unmet(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§5.4: a failed ``gh`` and a PR head with no local worktree are the same absent value."""
    world.record_implement(number=42, label=BRANCH)

    _fake_pr_view(monkeypatch, None)
    with pytest.raises(chain.UnresolvableToken) as failed:
        chain.resolve_token("pr_worktree", world.context())
    assert "gh pr view 42" in failed.value.reason

    _fake_pr_view(monkeypatch, {"number": 42, "headRefName": "feature/absent"})
    with pytest.raises(chain.UnresolvableToken) as absent:
        chain.resolve_token("pr_worktree", world.context())
    assert "feature/absent" in absent.value.reason

    _fake_pr_view(monkeypatch, {"number": 42})
    with pytest.raises(chain.UnresolvableToken):
        chain.resolve_token("pr_worktree", world.context())


def test_a_chain_declaring_no_phase_or_task_is_unmet_for_every_builtin(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§4.1: declaring neither reserved input is legal — the built-ins fail closed, no KeyError."""
    _no_gh(monkeypatch)

    for inputs in ({}, {"phase": PHASE}, {"task": TASK}):
        context = world.context(inputs)
        for token in BUILTINS:
            with pytest.raises(chain.UnresolvableToken) as excinfo:
                chain.resolve_token(token, context)
            assert excinfo.value.token == token
            missing = [name for name in ("phase", "task") if name not in inputs]
            for name in missing:
                assert f"`{name}`" in excinfo.value.reason


def test_a_malformed_branch_pattern_is_exit_4_not_a_load_error(world: World) -> None:
    """§10: a well-formed token whose value is **unresolvable** is exit 4, never exit 2.

    ``derive_branch_name`` returns ``None`` for a pattern that cannot reference both
    placeholders; the token reports that as an absent value, because the chain loaded fine.
    """
    broken = replace(world.repo, branch_pattern="{epic}")
    context = chain.ChainContext(
        repo=broken,
        aidt=world.aidt,
        workspace=world.workspace,
        inputs=MappingProxyType({"phase": PHASE, "task": TASK}),
        dry_run=False,
        implementation_results_dir=RESULTS_DIR,
    )

    for token in BUILTINS:
        with pytest.raises(chain.UnresolvableToken) as excinfo:
            chain.resolve_token(token, context)
        assert "branch_pattern" in excinfo.value.reason
        assert "{phase}" in excinfo.value.reason and "{task}" in excinfo.value.reason


# --------------------------------------------------------------------------- #
# §11: `--dry-run` renders `unknown (dry-run)` — no `gh`, no refusal, no short plan
# --------------------------------------------------------------------------- #


def test_every_absent_builtin_renders_unknown_on_a_dry_run(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§5.4/§11: an absent built-in is ``unknown (dry-run)``; ``pr_worktree`` never calls `gh`."""
    _no_gh(monkeypatch)
    context = world.context({"phase": PHASE, "task": ABSENT_TASK}, dry_run=True)

    for token in BUILTINS:
        assert chain.resolve_token(token, context) == chain.UNKNOWN_DRY_RUN

    # Even with a recorded PR and a local worktree, `pr_worktree` stays unknown: a plan
    # makes no `gh` call, so it can never *know* the head branch.
    world.record_implement(number=42, label=BRANCH)
    known = world.context(dry_run=True)
    assert chain.resolve_token("pr_worktree", known) == chain.UNKNOWN_DRY_RUN
    assert chain.resolve_token("pr_number", known) == 42


def test_a_dry_run_prints_every_plan_line_despite_requires(
    world: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """§10/§11: a plan stops for no precondition — not even a recorded ``false``.

    The chain's first step ``requires`` the absent built-ins and a ``review_followups`` that
    resolves ``false`` from recorded state; the second is plain. Every plan line must print,
    nothing may be dispatched, and the run must exit 0 with no refusal on stderr.
    """
    _no_gh(monkeypatch)
    world.record_implement(number=42, label=BRANCH)
    world.record_review(number=42, published=False, label="pr-42-nothing")

    definition = _definition(
        StepDefinition(
            id="build",
            type="workflow",
            workflow="implement",
            args=MappingProxyType({"pr": "pr_worktree", "task_prompt_path": "task_prompt"}),
            requires=(
                {"token": "review_followups"},
                {"token": "pr_worktree", "on_unmet": "end"},
                {"token": "pr_number", "on_unmet": "fail"},
            ),
        ),
        StepDefinition(id="check", type="workflow", workflow="review", args=MappingProxyType({})),
        inputs=_declared_inputs(),
    )

    before = _tree(world.workspace.workspace_root)
    code, calls = _run_chain(
        world,
        definition,
        {"phase": PHASE, "task": TASK},
        dry_run=True,
    )

    assert code == chain.EXIT_OK
    assert calls == []
    assert not (world.workspace.state_root / "chains").exists()
    assert _tree(world.workspace.workspace_root) == before

    captured = capsys.readouterr()
    assert captured.err == ""
    lines = [line for line in captured.out.splitlines() if line.startswith("chain:")]
    assert len(lines) == 2
    assert "build" in lines[0] and "check" in lines[1]
    assert chain.UNKNOWN_DRY_RUN in lines[0]


# --------------------------------------------------------------------------- #
# §5.4: `pr_number` reads run state only, newest first, positives only
# --------------------------------------------------------------------------- #


def test_pr_number_ignores_other_branches_workflows_non_ints_and_zero(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§5.4: only a positive ``int`` recorded by ``implement`` for **this** branch counts."""
    _no_gh(monkeypatch)

    world.record_implement(branch="other-branch", number=7, label="other")
    world.record_implement(branch=BRANCH, number=8, label="a")
    world.record_review(number=9, published=True, label="pr-9")
    world.record_implement(branch=BRANCH, number="10", label="b")
    world.record_implement(branch=BRANCH, number=False, label="c")
    world.record_implement(branch=BRANCH, number=0, label="d")

    assert chain.resolve_token("pr_number", world.context()) == 8

    # With no positive int anywhere, the token is unmet rather than zero.
    empty = World(
        repo=world.repo,
        aidt=world.aidt,
        workspace=WorkspacePaths.resolve(
            world.repo, state_dir_override=world.workspace.workspace_root / "empty-state"
        ),
        control=world.control,
        worktree=world.worktree,
        prompt=world.prompt,
        promptless=world.promptless,
    )
    with pytest.raises(chain.UnresolvableToken):
        chain.resolve_token("pr_number", empty.context())


# --------------------------------------------------------------------------- #
# §6: the boolean rule and the two `on_unmet` outcomes
# --------------------------------------------------------------------------- #


def test_a_false_bool_token_is_unmet_and_a_zero_int_is_a_value(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§6: ``false`` is unmet only for a ``bool`` token; ``0`` and ``""`` are values."""
    _no_gh(monkeypatch)
    world.record_implement(number=42, label=BRANCH)
    world.record_review(number=42, published=False, label="pr-42-nothing")

    declared = {
        **_declared_inputs(),
        "flag": ChainInput(name="flag", type="bool", default=False, required=False),
        "count": ChainInput(name="count", type="int", default=0, required=False),
        "label": ChainInput(name="label", type="string", default="", required=False),
    }
    inputs = {"phase": PHASE, "task": TASK, "flag": False, "count": 0, "label": ""}
    context = world.context(inputs)

    assert chain.resolve_token("review_followups", context) is False
    assert chain.resolve_token("$input.count", context) == 0
    assert chain.resolve_token("$input.label", context) == ""

    def outcome(token: str) -> chain.UnmetPrecondition | None:
        step = _steps(requires=({"token": token},))
        return chain.unmet_precondition(_definition(step, inputs=declared), step, context)

    assert outcome("review_followups") == chain.UnmetPrecondition(
        token="review_followups",
        reason=chain.FALSE_TOKEN_REASON,
        on_unmet=chain.ON_UNMET_FAIL,
    )
    assert outcome("$input.flag") == chain.UnmetPrecondition(
        token="$input.flag",
        reason=chain.FALSE_TOKEN_REASON,
        on_unmet=chain.ON_UNMET_FAIL,
    )
    # Not truthiness-checked: only `bool` participates, so a zero and an empty string are
    # values and their entries are met.
    assert outcome("$input.count") is None
    assert outcome("$input.label") is None
    # A met `path` token is met.
    assert outcome("task_worktree") is None


def test_a_step_declaring_fail_and_end_takes_the_safer_outcome(world: World) -> None:
    """§6: ``requires:`` is a set of requirements, so ``fail`` dominates ``end``.

    Order in the list must not decide whether a chain refuses or silently ends: a chain that
    wrote both outcomes for two unmet entries gets the safety refusal (exit 4).
    """
    context = world.context({"phase": PHASE, "task": ABSENT_TASK})
    declared = _declared_inputs()
    fail_first = _steps(requires=({"token": "task_worktree", "on_unmet": "fail"}, {"token": "task_prompt", "on_unmet": "end"}))
    end_first = _steps(requires=({"token": "task_prompt", "on_unmet": "end"}, {"token": "task_worktree", "on_unmet": "fail"}))

    for step in (fail_first, end_first):
        unmet = chain.unmet_precondition(_definition(step, inputs=declared), step, context)
        assert unmet is not None
        assert unmet.on_unmet == chain.ON_UNMET_FAIL


def test_an_unmet_fail_precondition_is_exit_4_without_a_dispatch(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """§6/§10: exit 4 naming step, token and why — the step never runs, its row stays planned.

    Hand-calculated: inputs ``07``/``C4.3`` whose worktree is absent, so ``task_worktree`` is
    unmet and the message carries §3.2's ``git worktree add`` command for that branch.
    """
    definition = _definition(
        _steps(requires=({"token": "task_worktree"},)),
        inputs=_declared_inputs(),
    )

    code, calls = _run_chain(world, definition, {"phase": PHASE, "task": ABSENT_TASK})

    assert code == chain.EXIT_REFUSED
    assert calls == []
    stderr = capsys.readouterr().err
    assert "`deliver`" in stderr
    assert "`task_worktree`" in stderr
    assert "no worktree" in stderr
    assert "git -C " in stderr and "worktree add" in stderr
    assert "nothing was run" in stderr

    rows = _records(world)[0].steps
    assert [row.status for row in rows] == [state.PLANNED]
    assert rows[0].exit_code is None and rows[0].started_at is None


def test_an_unmet_end_precondition_ends_the_chain_at_exit_0(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """§6/§10: the "nothing to do" outcome is exit 0, not a failure — and no dispatch.

    The condition is decision I2's: a recorded ``followups_published: false`` means the fixer
    has nothing to do, so ``on_unmet: end`` reproduces the legacy chain's graceful end.
    """
    _no_gh(monkeypatch)
    world.record_implement(number=42, label=BRANCH)
    world.record_review(number=42, published=False, label="pr-42-nothing")

    definition = _definition(
        StepDefinition(
            id="fix",
            type="workflow",
            workflow="fix",
            args=MappingProxyType({"pr": "pr_number"}),
            requires=({"token": "review_followups", "on_unmet": "end"},),
        ),
        _steps(),
        inputs=_declared_inputs(),
    )

    code, calls = _run_chain(world, definition, {"phase": PHASE, "task": TASK})

    assert code == chain.EXIT_OK
    assert calls == []
    captured = capsys.readouterr()
    # Contract §13 (07-C6.2): the graceful end's line is refusal-shaped, so it prints on
    # **stderr**; `chain complete.` is the whole stdout side of that exit-0 end and it
    # follows the end line and nothing else.
    assert captured.out == "chain complete.\n"
    assert captured.err.splitlines() == [
        "chain `deliver` step `fix`: precondition `review_followups` is unmet — it resolves "
        "to `false` (§6: a `bool` token is unmet on `false` as well as absence); there is "
        "nothing to do, so the chain ends here (`on_unmet: end`)"
    ]

    rows = _records(world)[0].steps
    assert [row.status for row in rows] == [state.PLANNED, state.PLANNED]
    assert all(row.exit_code is None for row in rows)


def test_the_real_cli_ends_on_unmet_review_followups(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """The user-visible ``aidw run`` path preserves I2's graceful end (Req 6)."""
    monkeypatch.setenv("AIDW_STATE_DIR", str(world.workspace.workspace_root / "state"))
    (world.control / "aidw").mkdir()
    (world.control / "aidw" / "config.yaml").write_text(
        """schema_version: 2
chains:
  deliver:
    inputs:
      phase: {type: string}
      task: {type: string}
    steps:
      - id: fix
        workflow: fix
        args: {pr: pr_number}
        requires:
          - {token: review_followups, on_unmet: end}
""",
        encoding="utf-8",
    )
    world.record_implement(number=42, label=BRANCH)
    world.record_review(number=42, published=False, label="pr-42-nothing")

    result = CliRunner().invoke(
        app,
        [
            "--repo",
            str(world.control),
            "run",
            "deliver",
            "--set",
            f"phase={PHASE}",
            "--set",
            f"task={TASK}",
        ],
    )

    assert result.exit_code == 0, result.stderr
    # §13: the end line goes to stderr and `chain complete.` is the only stdout line.
    assert "`fix`" in result.stderr
    assert "`review_followups`" in result.stderr
    assert "there is nothing to do" in result.stderr
    assert result.stdout == "chain complete.\n"


def test_the_real_cli_reports_a_missing_task_worktree_command(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The user-visible fail path is exit 4 and carries the actionable add command."""
    monkeypatch.setenv("AIDW_STATE_DIR", str(world.workspace.workspace_root / "state"))
    (world.control / "aidw").mkdir()
    (world.control / "aidw" / "config.yaml").write_text(
        """schema_version: 2
chains:
  deliver:
    inputs:
      phase: {type: string}
      task: {type: string}
    steps:
      - id: implement
        workflow: implement
        requires:
          - {token: task_worktree}
""",
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        app,
        [
            "--repo",
            str(world.control),
            "run",
            "deliver",
            "--set",
            f"phase={PHASE}",
            "--set",
            f"task={ABSENT_TASK}",
        ],
    )

    expected = implement_workflow.worktree_add_command(
        world.workspace, f"{PHASE}-{ABSENT_TASK}", world.repo.base_branch
    )
    assert result.exit_code == chain.EXIT_REFUSED, result.stdout
    assert "`implement`" in result.output
    assert "`task_worktree`" in result.output
    assert expected in result.output


def test_a_met_precondition_dispatches_the_step(world: World) -> None:
    """§6: a met ``requires:`` list is not a stop — the step runs and records its attempt."""
    definition = _definition(
        StepDefinition(
            id="deliver",
            type="workflow",
            workflow="implement",
            args=MappingProxyType({"pr": "pr_number"}),
            requires=(
                {"token": "task_worktree"},
                {"token": "$input.phase"},
            ),
        ),
        inputs=_declared_inputs(),
    )
    world.record_implement(number=42, label=BRANCH)

    code, calls = _run_chain(world, definition, {"phase": PHASE, "task": TASK})

    assert code == chain.EXIT_OK
    assert len(calls) == 1
    assert calls[0]["pr"] == 42
    rows = _records(world)[0].steps
    assert [row.status for row in rows] == [state.SUCCEEDED]


def test_evaluating_preconditions_is_pure(world: World) -> None:
    """§5.2/§6: resolution reads the frozen context — inputs and the definition stay put."""
    context = world.context({"phase": PHASE, "task": TASK})
    supplied = dict(context.inputs)
    definition = _definition(
        _steps(requires=({"token": "task_worktree"}, {"token": "task_prompt"})),
        inputs=_declared_inputs(),
    )
    declared = [(step.id, dict(step.requires[0]), dict(step.args)) for step in definition.steps]

    assert chain.unmet_precondition(definition, definition.steps[0], context) is None
    assert dict(context.inputs) == supplied
    assert [
        (step.id, dict(step.requires[0]), dict(step.args)) for step in definition.steps
    ] == declared


# --------------------------------------------------------------------------- #
# Seeded property run
# --------------------------------------------------------------------------- #

#: Pinned ``seed`` + ``numRuns`` (no ``hypothesis`` in this repo: pytest only, AGENTS.md
#: "Tests"). The sample *is* the seed, so a failure reproduces exactly.
TOKEN_PRECONDITION_PROPERTY_SEED = 20261216
TOKEN_PRECONDITION_PROPERTY_RUNS = 16

#: The tokens the property samples. ``pr_worktree`` is excluded because it needs ``gh``; the
#: `requires:` evaluation is the same rule for every token, and §5.4's network case is
#: covered above.
_PROPERTY_TOKENS = ("task_worktree", "task_prompt", "pr_number", "review_followups", "$input.phase")
_PROPERTY_ON_UNMET = (None, "fail", "end")


@dataclass(frozen=True)
class _State:
    """One sampled repo state, described independently of the code under test."""

    has_inputs: bool
    worktree_present: bool
    pr: int | None
    review: bool | None

    def met(self, token: str) -> bool:
        """The test's own model of §5.4/§6 for one token."""
        if not self.has_inputs:
            return False
        if token == "task_worktree":
            return self.worktree_present
        if token == "task_prompt":
            return self.worktree_present
        if token == "pr_number":
            return self.pr is not None
        if token == "review_followups":
            # Absent record ⇒ True (I2's fallback); `false` ⇒ unmet.
            return self.pr is not None and self.review is not False
        return token == "$input.phase"


def test_precondition_property(
    tmp_path: Path, worktree_repo: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Seeded property run (``seed``/``numRuns`` pinned above) over generated chains.

    For every sample, the engine must agree with the test's own model of the state: exactly
    the leading steps whose ``requires:`` are all met are dispatched, in order; the first
    step with an unmet entry stops the chain at exit 4 when any of its unmet entries says
    ``fail`` and at exit 0 otherwise; the stop step's row stays ``planned`` with no exit code;
    the exit code is always in §10's closed set for this build; and the caller's inputs are
    never mutated.
    """
    _no_gh(monkeypatch)
    branch_worktree = worktree_repo.add_task(BRANCH)
    prompt = branch_worktree / RESULTS_DIR / BRANCH / f"{BRANCH}-prompt.md"
    prompt.parent.mkdir(parents=True, exist_ok=True)
    prompt.write_text("body\n", encoding="utf-8")
    target = TargetRepo.resolve(worktree_repo.control)

    rng = random.Random(TOKEN_PRECONDITION_PROPERTY_SEED)
    for case in range(TOKEN_PRECONDITION_PROPERTY_RUNS):
        workspace = WorkspacePaths.resolve(
            target, state_dir_override=tmp_path / f"state-{case}"
        )
        sample = _State(
            has_inputs=rng.random() < 0.75,
            worktree_present=rng.random() < 0.6,
            pr=rng.choice((None, None, rng.randint(1, 9))),
            review=rng.choice((None, False, True)),
        )
        task = TASK if sample.worktree_present else ABSENT_TASK
        if sample.pr is not None:
            state.create_run(
                discovery.runs_root(workspace),
                worktree_repo.control,
                discovery.IMPLEMENT_WORKFLOW,
                label=f"{PHASE}-{task}-implement",
                pr={"number": sample.pr},
                branch=f"{PHASE}-{task}",
            )
        if sample.pr is not None and sample.review is not None:
            state.create_run(
                discovery.runs_root(workspace),
                worktree_repo.control,
                discovery.REVIEW_WORKFLOW,
                label=f"pr-{sample.pr}-review",
                pr={"number": sample.pr, discovery.PR_FOLLOWUPS: sample.review},
            )

        steps = []
        sampled: list[tuple[str, ...]] = []
        for index in range(rng.randint(1, 3)):
            tokens = tuple(
                rng.sample(_PROPERTY_TOKENS, rng.randint(1, len(_PROPERTY_TOKENS)))
            )
            entries = []
            for token in tokens:
                on_unmet = rng.choice(_PROPERTY_ON_UNMET)
                entry = {"token": token}
                if on_unmet is not None:
                    entry["on_unmet"] = on_unmet
                entries.append(entry)
            sampled.append(tokens)
            steps.append(
                StepDefinition(
                    id=f"s{index}",
                    type="workflow",
                    workflow="implement",
                    args=MappingProxyType({"pr": "$input.phase"}),
                    requires=tuple(entries),
                )
            )
        definition = ChainDefinition(
            name="deliver", inputs=MappingProxyType(_declared_inputs()), steps=tuple(steps)
        )
        inputs = {"phase": PHASE, "task": task} if sample.has_inputs else {}
        supplied = dict(inputs)

        # The oracle: the first step with an unmet entry, and the strongest outcome it says.
        stop = None
        for index, tokens in enumerate(sampled):
            unmet = [token for token in tokens if not sample.met(token)]
            if unmet:
                outcomes = {
                    entry.get("on_unmet", "fail")
                    for entry in steps[index].requires
                    if entry["token"] in unmet
                }
                stop = (index, "fail" if "fail" in outcomes else "end")
                break
        expected_code = 0 if stop is None else (chain.EXIT_REFUSED if stop[1] == "fail" else 0)
        dispatched = len(steps) if stop is None else stop[0]

        calls: list[dict[str, Any]] = []
        code = chain.run_chain(
            definition,
            inputs,
            repo=target,
            aidt=ToolkitPaths.resolve(),
            workspace=workspace,
            workflows=_fake_workflow(calls),
        )

        assert code == expected_code, case
        assert code in (chain.EXIT_OK, chain.EXIT_REFUSED), case
        assert len(calls) == dispatched, case
        assert inputs == supplied, case

        rows = state.load_chain(
            sorted((workspace.state_root / "chains").iterdir())[0]
        ).steps
        for index, row in enumerate(rows):
            if index < dispatched:
                assert row.status == state.SUCCEEDED, case
                assert row.exit_code == 0, case
            else:
                assert row.status == state.PLANNED, case
                assert row.exit_code is None, case
