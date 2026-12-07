"""Shared helpers and constants for the split implement-workflow test modules.

06-M1.3 (docs/specs/07-quality.md §15, Z23(c)) relocated these out of the monolithic
``tests/test_implement_workflow.py`` once instead of copying them per area: they are
plain functions and classes imported by name — not pytest fixtures (this file defines
none), because they take per-test runtime arguments (``tmp_path``, ``monkeypatch``) and
converting them to fixtures would rewrite every test signature. They are deliberately
not in ``conftest.py``: two ``conftest`` modules are collected under one top-level name,
so the test modules import them from this uniquely named module instead.

This harness is **not** merged with ``tests/fix_workflow_harness.py``: the two workflows
are independent (06-M1.3's roadmap Notes) and their lookalike helpers differ in body
(``_init_repo``, ``_roots``, ``_patch``).
"""

from __future__ import annotations

import random
import subprocess
import threading
import time
from pathlib import Path

from aidw import git, roadmap, verification
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.state import (
    FAILED,
    SKIP_REASON_KEY,
    SKIPPED,
    SUCCEEDED,
    GateOutcome as EvidenceOutcome,
    StageRecord,
    append_gate_outcomes,
    run_dir,
    save,
)
from aidw.workflows import implement as implement_workflow
from aidw.workflows import ladder as ladder_workflow


def _git_run(directory: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=directory,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _init_repo(path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)


def _make_bare_with_control(tmp_path: Path) -> tuple[Path, Path]:
    """Bare repo plus the ``main`` control worktree (the §3.2 bootstrap layout)."""
    seed = tmp_path / "seed"
    seed.mkdir()
    _git_run(seed, "init", "-q", "-b", "main")
    (seed / "f.txt").write_text("x\n", encoding="utf-8")
    _git_run(seed, "add", ".")
    _git_run(seed, "commit", "-qm", "init")
    bare = tmp_path / "bare.git"
    _git_run(tmp_path, "clone", "--bare", "-q", str(seed), str(bare))
    control = tmp_path / "main"
    _git_run(bare, "worktree", "add", "-q", str(control), "main")
    return bare, control


#: The roadmap file every fixture layout carries (H3.1: I7 resolves its entry from the
#: configured ``paths.roadmap_dir``/``paths.roadmap_glob``, so a layout without one is a
#: refusal, not a run).
ROADMAP_REL = "docs/tasks/03 - Fixture.md"


def _roadmap_text(task: str = "E4.1", *, checked: bool = False) -> str:
    """A three-entry roadmap whose middle entry is ``task`` (hand-calculated fixture)."""
    box = "x" if checked else " "
    return (
        "# Phase 03: Fixture phase\n"
        "\n"
        "## Epic E4: Fixture epic\n"
        "\n"
        f"- [{box}] **{task}. A fixture task** <details>\n"
        "  Done when: the fixture task's checks pass.\n"
        "\n"
        "## Epic E9: Another epic\n"
        "\n"
        "- [ ] **E9.9. A neighbour task** <details>\n"
        "  Done when: a neighbour changes for another task.\n"
    )


def _write_roadmap(
    root: Path, task: str = "E4.1", *, checked: bool = False
) -> Path:
    path = root / ROADMAP_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_roadmap_text(task, checked=checked), encoding="utf-8")
    return path


def _task_from_prompt_name(name: str) -> str:
    parsed = implement_workflow.parse_task_id(Path(name))
    assert parsed is not None
    return parsed[1]


def _write_prompt(
    control: Path, name: str = "03-E4.1-prompt.md", branch: str = "03-E4.1"
) -> Path:
    """Write the task prompt into the control worktree **uncommitted** (the real layout).

    The prompt's home is the task's own implementation-results directory (04-X4.1), keyed on
    the branch ``repo.branch_pattern`` derives.
    """
    prompt = control / "docs" / "implementation-results" / branch / name
    prompt.parent.mkdir(parents=True, exist_ok=True)
    prompt.write_text("# Implement E4.1\n", encoding="utf-8")
    _write_roadmap(control, _task_from_prompt_name(name))
    return prompt


def _layout(tmp_path: Path) -> tuple[Path, Path]:
    """Control root plus the prompt uncommitted there (no task worktree. E2.6)."""
    _bare, control = _make_bare_with_control(tmp_path)
    return control, _write_prompt(control)


def _make_task_worktree(
    control: Path,
    branch: str = "03-E4.1",
    name: str = "03-E4.1-prompt.md",
    base_branch: str = "main",
) -> tuple[Path, Path]:
    """Pre-create the task worktree and commit the prompt inside it (the E2.5 layout).

    This is what ``aidw prompt`` leaves behind: the branch's worktree is created, the
    task prompt is committed there — in the task's own implementation-results directory,
    beside the preflight report and the record stage's artefacts (04-X4.1) — and the
    control root stays on the base branch.
    """
    worktree = git.add_worktree(control, branch, base_branch=base_branch)
    assert worktree is not None
    prompt = worktree / "docs" / "implementation-results" / branch / name
    prompt.parent.mkdir(parents=True, exist_ok=True)
    prompt.write_text("# Implement E4.1\n", encoding="utf-8")
    # The roadmap is committed with the prompt: a real ``aidw prompt`` run commits the
    # authored prompt in the task worktree, and I7 ticks the entry in that tree.
    _write_roadmap(worktree, _task_from_prompt_name(name))
    _git_run(worktree, "add", ".")
    _git_run(worktree, "commit", "-qm", "task prompt")
    return worktree, prompt


def _located_layout(
    tmp_path: Path,
    branch: str = "03-E4.1",
    name: str = "03-E4.1-prompt.md",
    base_branch: str = "main",
) -> tuple[Path, Path, Path]:
    """Control root plus a ready task worktree/prompt (the E2.5/E2.6 happy path)."""
    _bare, control = _make_bare_with_control(tmp_path)
    worktree, prompt = _make_task_worktree(control, branch, name, base_branch)
    return control, worktree, prompt


def _roots(control: Path) -> dict:
    target = TargetRepo.resolve(control)
    return {
        "repo": target,
        "aidt": ToolkitPaths.resolve(),
        "workspace": WorkspacePaths.resolve(
            target, state_dir_override=control.parent / "aidt-state"
        ),
    }


def _runs_root(control: Path) -> Path:
    """Where E1.4 writes run state: the per-repo state root, never the toolkit."""
    return _roots(control)["workspace"].state_root / "runs"


def _stage_out_text(name: str) -> str:
    """The final message a fake stage leaves in its ``out.txt``.

    Q1.1 re-baseline: I2's message now carries the verdict block ``implement`` parses, so the
    baseline fake emits a *passing* one. ``Test verdict: Pass`` is hand-written here (not
    imported from the workflow) so a changed token fails this fake loudly; ``pr`` keeps the
    URL ``_record_pr`` parses and every other stage keeps the ``ok`` transcript.
    """
    if name == "pr":
        return "https://github.com/o/r/pull/42\n"
    if name == implement_workflow.TEST_STAGE_NAME:
        return "Test verdict: Pass\n"
    return "ok\n"


class _Recorder:
    """Fake ``run_stage`` that records stages and returns canned statuses."""

    def __init__(self, fail: set[str] | None = None) -> None:
        self.names: list[str] = []
        self.specs = []
        self.repo_roots: list[Path] = []
        self.fail = fail or set()

    @staticmethod
    def _flip_roadmap(spec) -> None:
        """Do what the I7 agent is told to: flip ``$2``'s checkbox in ``$1`` (H3.1)."""
        path = Path(spec.variables[0])
        checkbox_id = spec.variables[1]
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        for index, line in enumerate(lines):
            match = roadmap.TASK_RE.match(line)
            if match and match.group(2) == checkbox_id:
                lines[index] = line[: match.start(1)] + "x" + line[match.end(1) :]
                break
        path.write_text("".join(lines), encoding="utf-8")

    def __call__(self, spec, **kwargs):
        self.names.append(spec.name)
        self.specs.append(spec)
        self.repo_roots.append(kwargs["repo_root"])
        if spec.name == "update-roadmap" and not kwargs.get("dry_run"):
            # The workflow re-reads the file after the stage; a fake stage that did not
            # edit it would (correctly) fail the postcondition.
            self._flip_roadmap(spec)
        if kwargs.get("dry_run"):
            return StageRecord(
                name=spec.name,
                agent=spec.agent_id,
                model="test/model",
                status=SUCCEEDED,
            )
        directory = run_dir(kwargs["runs_root"], kwargs["state"].run_id)
        stages = directory / "stages"
        stages.mkdir(parents=True, exist_ok=True)
        out = stages / f"{spec.name}.out.txt"
        out.write_text(_stage_out_text(spec.name), encoding="utf-8")
        status = FAILED if spec.name in self.fail else SUCCEEDED
        record = StageRecord(
            name=spec.name,
            agent=spec.agent_id,
            model="test/model",
            status=status,
            artifacts={"out": str(out)},
            error="boom" if status == FAILED else None,
        )
        kwargs["state"].record_stage(record)
        return record


class _FakeAgent:
    """The two fields a stage's agent resolution reads.

    ``run_stage`` is faked in this module, but H3.2's withheld tick resolves the agent it
    *would* have run through the same rule (``aidw.runner.stage_agent``), and
    ``StageRecord.model`` is required — so the faked ``load_all`` has to hand back
    something with ``id`` and ``qualified_model`` rather than a bare ``object()``.
    """

    def __init__(self, agent_id: str, model: str = "test/model") -> None:
        self.id = agent_id
        self.qualified_model = model


#: Every agent id the registry's implement chain names, so a real-run stage (and the
#: skipped tick) always resolves.
_AGENTS: dict[str, _FakeAgent] = {
    agent_id: _FakeAgent(agent_id)
    for agent_id in ("implementer", "tester", "recorder", "pr-publisher")
}


def _patch_load_all(monkeypatch, fake) -> None:
    """Install a fake ``load_all`` for both trees ``implement`` loads agents from.

    Since 06-M1.4 the control-root rung lives in ``aidw.workflows.ladder``, while the
    located worktree's reload stays in the workflow: a fake that must answer both (so its
    ``calls`` list records ``[control, worktree]`` in order) is installed on both modules.
    """
    for module in (ladder_workflow, implement_workflow):
        monkeypatch.setattr(module, "load_all", fake)


def _patch(monkeypatch) -> None:
    _patch_load_all(monkeypatch, lambda aidt, repo, **_kwargs: (dict(_AGENTS), []))


def _write_config(control: Path, body: str) -> None:
    """Write the target config the preflight reads (``<target>/aidw/config.yaml``, §3.4)."""
    config = control / "aidw" / "config.yaml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(body, encoding="utf-8")


def _declare_i4_unconditional(control: Path) -> None:
    """S1.2 re-baseline: keep ``I4`` unconditional in fixtures that do not touch docs/architecture.

    ``I4`` now carries ``when=paths-changed`` with the ``docs/architecture`` registry default,
    so an unrelated change set (these fixtures change only the prompt and roadmap) skips it.
    A test about another stage, a parallel group or a resume path still wants ``I4`` in the
    chain; an explicit ``when_paths: []`` replaces the default and says so.
    """
    _write_config(control, _declared_implement_stages())


#: The three resolved document write-targets, hand-written from H3.2 req 3's prompt-fixed
#: scope rather than read from the workflow: the fake evidence has to carry the *canonical*
#: scope, so a workflow that resolved a different one matches nothing and the test fails
#: instead of agreeing with itself. 04-X4.1 dropped ``docs/task-prompts``: the task prompt
#: lives inside ``docs/implementation-results`` now, which the scope already ignores.
EVIDENCE_IGNORE = (
    "docs/implementation-results",
    "docs/architecture",
    "docs/tasks",
)


#: Every gate the E6.1 shape recorded: four green, one red `suite`.
EVIDENCE_KEYS = ("build", "doctor", "agents", "prompts", "suite")


def _evidence_tree(
    worktree: Path,
    *,
    exclude: tuple[Path, ...] = (),
    ignore: tuple[str, ...] = EVIDENCE_IGNORE,
) -> str:
    """The tree the gate CLI would have recorded for this fixture (H3.2).

    Computed with ``aidw.verification.tree_identity``'s **default** base, which is what
    every ``aidw gate run`` resolves when the prompts pass no ``--base``, and with the
    hand-written :data:`EVIDENCE_IGNORE` scope — never the workflow's own helper, so a
    workflow that resolved a different base or scope matches nothing and the test fails.
    ``ignore`` widens for a fixture that relocated one of the four document dirs (the
    prompts' scope is the *resolved* paths, so a custom ``roadmap_dir`` is declared too).
    """
    tree = verification.tree_identity(worktree, exclude=exclude, ignore=ignore)
    assert tree is not None, "the fixture's change set has no identity"
    return tree


def _record_evidence(
    state,
    directory: Path,
    *,
    tree: str,
    keys: tuple[str, ...] = EVIDENCE_KEYS,
    failing: set[str] | frozenset[str] = frozenset(),
    stage: str = "record-implementation-results",
) -> None:
    """Append a hand-calculated outcome set through the CLI's writer, then merge it.

    ``aidw gate run`` appends to ``state.json`` from a subprocess (H0.1); the workflow's own
    ``save`` is what folds those rows into the in-memory state a later stage reads. Both
    halves are exercised here through the public writers rather than by poking the list, so
    a fake cannot pass through a path a real run never takes.
    """
    append_gate_outcomes(
        directory,
        [
            EvidenceOutcome(
                key=key,
                command=["uv", "run", "--frozen", "pytest"],
                tree=tree,
                status=FAILED if key in failing else "passed",
                stage=stage,
                at="2026-11-10T00:00:00Z",
                exit_code=1 if key in failing else 0,
                summary="1 failed" if key in failing else "1 passed",
            )
            for key in keys
        ],
    )
    save(directory, state)


class _GateEvidenceStages(_Recorder):
    """A fake ``run_stage`` that leaves the run's gate evidence behind, as real agents do.

    H3.2's condition is a read of the run's recorded ``gate_outcomes``; in a live run they
    arrive through ``aidw gate run`` subprocesses appending to ``state.json`` (H0.1). This
    fake appends through the same public writer at the ``record-implementation-results``
    stage — the sync point where the run's gates have been recorded — and computes the tree
    the way the gate CLI does.
    """

    def __init__(
        self,
        *,
        failing: set[str] | None = None,
        keys: tuple[str, ...] = EVIDENCE_KEYS,
        tree: str | None = None,
    ) -> None:
        super().__init__()
        self.failing = failing or set()
        self.keys = keys
        self.tree = tree

    def __call__(self, spec, **kwargs):
        record = super().__call__(spec, **kwargs)
        if spec.name != "record-implementation-results":
            return record
        state = kwargs["state"]
        tree = self.tree or _evidence_tree(
            Path(kwargs["repo_root"]),
            exclude=(Path(kwargs["runs_root"]).parent,),
        )
        _record_evidence(
            state,
            run_dir(kwargs["runs_root"], state.run_id),
            tree=tree,
            keys=self.keys,
            failing=self.failing,
        )
        return record


class _VerdictStages(_GateEvidenceStages):
    """A fake chain whose I2 final message is whatever the scenario wrote (Q1.1).

    ``test_out`` is the exact text I2 leaves in its ``out.txt`` (the tester's final message,
    which is where the verdict lives — the stage itself exits 0 whether it passes or fails).
    ``None`` removes the file *after* the stage recorded the artifact: the resumed/lost-out
    case the gate must fail closed on. Gate evidence and the roadmap flip are unchanged.
    """

    def __init__(self, test_out: str | None, **kwargs) -> None:
        super().__init__(**kwargs)
        self.test_out = test_out

    def __call__(self, spec, **kwargs):
        record = super().__call__(spec, **kwargs)
        if spec.name == implement_workflow.TEST_STAGE_NAME:
            out = Path(record.artifacts["out"])
            if self.test_out is None:
                out.unlink()
            else:
                out.write_text(self.test_out, encoding="utf-8")
        return record


#: The registry's implement order (I1..I9), the serial schedule. X1.1's I8
#: (``summarize-implementation-results``) runs immediately after I5's record stage, and
#: X1.2's I9 (``write-integration-test-guide``) immediately after the summary.
DEFAULT_ORDER = [
    "impliment-task",
    "test",
    "update-traceability",
    "update-architecture",
    "record-implementation-results",
    "summarize-implementation-results",
    "write-integration-test-guide",
    "update-roadmap",
    "pr",
]


# --------------------------------------------------------------------------- #
# Q1.1: the I2 verdict parser (`_parse_test_verdict`, docs/specs/04-workflows.md §8.2, docs/specs/08-decisions.md §17 Z10)
# --------------------------------------------------------------------------- #


#: A whole final message whose only declaration is a bare `Pass` line.
_PASS_REPORT = (
    "Criterion: AC-1\n"
    "Result: Pass\n"
    "Scope: in-scope\n"
    "Evidence: uv run --frozen pytest tests/test_x.py\n"
    "Gap: None\n"
    "\n"
    "Test verdict: Pass\n"
)


#: A whole final message declaring an in-scope failure for two criteria.
_FAIL_REPORT = (
    "Criterion: AC-1\n"
    "Result: Fail\n"
    "Scope: in-scope\n"
    "Evidence: uv run --frozen pytest tests/test_x.py\n"
    "Gap: None\n"
    "\n"
    "Criterion: AC-3\n"
    "Result: Fail\n"
    "Scope: in-scope\n"
    "Evidence: uv run --frozen pytest tests/test_y.py\n"
    "Gap: None\n"
    "\n"
    "Test verdict: Fail\n"
    "Failing in-scope criteria: AC-1, AC-3\n"
)


#: Pinned seed and run count for the seeded property run below (AGENTS.md "Tests": pytest
#: only, no ``hypothesis``, so a reproducible sample is the generator and there is no
#: shrinking).
TEST_VERDICT_PROPERTY_SEED = 51011


TEST_VERDICT_PROPERTY_RUNS = 64


#: Prose a sampler may wrap around the declaration. None of it is a bare declaration line,
#: and it includes the trap the gate exists to avoid: a `Result: Fail` for an out-of-scope or
#: pre-existing criterion, and a code span that names the label.
_TEST_VERDICT_PROSE = (
    "Criterion: AC-1",
    "Result: Fail",
    "Result: Unverified",
    "Scope: in-scope",
    "Scope: out-of-scope",
    "Scope: pre-existing",
    "Evidence: uv run --frozen pytest",
    "Gap: None",
    "The template asks for a `Test verdict: Fail` line on its own.",
)


# --------------------------------------------------------------------------- #
# --parallel
# --------------------------------------------------------------------------- #


class _TrackingStages(_GateEvidenceStages):
    """Recorder that tracks how many stages run at the same time.

    ``slow`` names the stages that park briefly so a group of them overlaps measurably;
    it defaults to the registry's safe pair and is widened by the E4.4 tests that
    configure a different group.
    """

    def __init__(self, slow: set[str] | None = None) -> None:
        super().__init__()
        self._guard = threading.Lock()
        self.active = 0
        self.max_active = 0
        self.slow = {"test", "update-architecture"} if slow is None else slow

    def __call__(self, spec, **kwargs):
        with self._guard:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            if spec.name in self.slow:
                time.sleep(0.05)
            return super().__call__(spec, **kwargs)
        finally:
            with self._guard:
                self.active -= 1


# --------------------------------------------------------------------------- #
# One run per worktree (E2.7, EXTRACTION.md §3.2/§3.10)
# --------------------------------------------------------------------------- #


class _BlockingStages(_Recorder):
    """A fake ``run_stage`` that parks the first run inside its first stage.

    Parking there (not before ``create_run``) is what makes two runs genuinely
    concurrent: the holder owns its worktree lock *and* has already written its run
    directory, which is exactly the double-run the lock must refuse.
    """

    def __init__(self, entered: threading.Event, release: threading.Event) -> None:
        super().__init__()
        self.entered = entered
        self.release_event = release

    def __call__(self, spec, **kwargs):
        self.entered.set()
        assert self.release_event.wait(timeout=60), "the holder was never released"
        return super().__call__(spec, **kwargs)


def _start_run(**kwargs) -> tuple[threading.Thread, dict]:
    """Call ``implement.run`` on a thread; ``outcome['code']`` holds its exit code."""
    outcome: dict = {}

    def target() -> None:
        try:
            outcome["code"] = implement_workflow.run(**kwargs)
        except BaseException as exc:  # pragma: no cover - asserted via ``outcome``
            outcome["error"] = exc

    thread = threading.Thread(target=target, name="aidw-implement-run")
    thread.start()
    return thread, outcome


def _two_task_worktrees(tmp_path: Path) -> tuple[Path, Path, Path, Path, Path]:
    """Control root plus two worktrees, each with its own committed task prompt."""
    _bare, control = _make_bare_with_control(tmp_path)
    first, first_prompt = _make_task_worktree(control, "03-E4.1", "03-E4.1-prompt.md")
    second, second_prompt = _make_task_worktree(control, "03-E4.2", "03-E4.2-prompt.md")
    return control, first, first_prompt, second, second_prompt


# --------------------------------------------------------------------------- #
# core vs repo-optional preflight (E4.5a, D12/D13, EXTRACTION.md §3.5)
# --------------------------------------------------------------------------- #

#: The registry's implement order (R6 ids, §3.5's inventory table), including X1.1's I8 and
#: X1.2's I9.
IMPLEMENT_STAGE_IDS = ("I1", "I2", "I3", "I4", "I5", "I8", "I9", "I7", "I6")


def _declared_implement_stages(disabled: set[str] | None = None) -> str:
    """A declared implement list carrying every id, optionally disabling some of them.

    The full list is not optional: §3.4's declared list **replaces** the toolkit's
    wholesale, so a minimal list would trip E4.5a's removal rule instead of the rule a
    test is about. ``I4`` explicitly clears its S1.2 registry default: these tests are
    not about the path gate and their fixture change set does not touch
    ``docs/architecture``, so leaving the default on would silently remove ``I4`` from the
    chain they assert.
    """
    disabled = disabled or set()
    lines = ["schema_version: 1", "workflows:", "  implement:", "    stages:"]
    for stage_id in IMPLEMENT_STAGE_IDS:
        lines.append(f"      - id: {stage_id}")
        if stage_id == "I4":
            lines.append("        when_paths: []")
        if stage_id in disabled:
            lines.append("        enabled: false")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# repo-added stages in the plan and the schedule (E4.5b req 1/req 8)
# --------------------------------------------------------------------------- #

#: The declared `prompt:` of a repo-added implement stage, relative to the target root.
REPO_ADDED_PROMPT = "aidw/prompts/repo-added.md"


def _declared_stages(entries: list[dict[str, object]]) -> str:
    """``aidw/config.yaml`` declaring ``workflows.implement.stages = entries``."""
    lines = ["schema_version: 1", "workflows:", "  implement:", "    stages:"]
    for entry in entries:
        for index, (key, value) in enumerate(entry.items()):
            prefix = "      - " if index == 0 else "        "
            rendered = (
                ("true" if value else "false") if isinstance(value, bool) else str(value)
            )
            lines.append(f"{prefix}{key}: {rendered}")
    return "\n".join(lines) + "\n"


def _stages_with_repo_added(position: int) -> list[dict[str, object]]:
    """Every core/optional implement id in registry order, plus ``X9`` after ``position``.

    ``I4`` carries an explicit empty ``when_paths`` (S1.2) so these scheduling tests keep
    it in the chain; ``str([])`` renders ``[]``, which the loader reads as an empty list.
    """
    entries: list[dict[str, object]] = [
        {"id": stage_id, "when_paths": []} if stage_id == "I4" else {"id": stage_id}
        for stage_id in IMPLEMENT_STAGE_IDS
    ]
    entries.insert(
        position, {"id": "X9", "agent": "implementer", "prompt": REPO_ADDED_PROMPT}
    )
    return entries


def _write_repo_added_prompt(*roots: Path) -> None:
    """Write the repo-added stage's prompt into each root.

    The preflight resolves it against the **control** root (that is the tree under check)
    while the plan resolves it against the located **worktree**, so a real-run test needs
    it in both — exactly as a committed repo prompt file is.
    """
    for root in roots:
        path = root / REPO_ADDED_PROMPT
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# repo-added stage\n", encoding="utf-8")


def _patch_with_agents(monkeypatch) -> None:
    """``_patch`` plus the agent configs a repo-added stage's declared ``agent`` needs."""
    _patch(monkeypatch)
    _patch_load_all(monkeypatch, lambda aidt, repo, **_kwargs: (_AGENTS, []))


# --------------------------------------------------------------------------- #
# I7 update-roadmap: the tick stage (H3.1, docs/specs/04-workflows.md §8.2)
# --------------------------------------------------------------------------- #


class _NoTickStages(_GateEvidenceStages):
    """A fake stage that leaves the roadmap untouched — the "already `[x]`" agent."""

    def __call__(self, spec, **kwargs):
        if spec.name == "update-roadmap":
            # Bypass the recorder's tick so the file stays byte-identical.
            self.names.append(spec.name)
            self.specs.append(spec)
            self.repo_roots.append(kwargs["repo_root"])
            directory = run_dir(kwargs["runs_root"], kwargs["state"].run_id)
            stages = directory / "stages"
            stages.mkdir(parents=True, exist_ok=True)
            out = stages / f"{spec.name}.out.txt"
            out.write_text("ok\n", encoding="utf-8")
            record = StageRecord(
                name=spec.name,
                agent=spec.agent_id,
                model="test/model",
                status=SUCCEEDED,
                artifacts={"out": str(out)},
            )
            kwargs["state"].record_stage(record)
            return record
        return super().__call__(spec, **kwargs)


class _NeighbourEditStages(_GateEvidenceStages):
    """A fake stage that flips the checkbox and edits another line too — a failed tick."""

    def __call__(self, spec, **kwargs):
        record = super().__call__(spec, **kwargs)
        if spec.name == "update-roadmap":
            path = Path(spec.variables[0])
            path.write_text(
                path.read_text(encoding="utf-8") + "\n", encoding="utf-8"
            )
        return record


def _stage_record(state, name: str) -> StageRecord:
    record = state.stage(name)
    assert record is not None, name
    return record


# --------------------------------------------------------------------------- #
# H3.2: the tick only behind the run's own green evidence
# --------------------------------------------------------------------------- #


def _tick_log(control: Path, state) -> str:
    return (run_dir(_runs_root(control), state.run_id) / "run.log").read_text(
        encoding="utf-8"
    )


# --------------------------------------------------------------------------- #
# S1.1: I3 is path-scoped (`when=WHEN_PATHS_CHANGED` + the declared `when_paths`)
# --------------------------------------------------------------------------- #

#: Pinned property-test parameters (``hypothesis`` is not a dependency — AGENTS.md §15 —
#: so the sweep is a fixed seed and an explicit run count).
PATH_GATE_PROPERTY_SEED = 8_311


PATH_GATE_PROPERTY_NUM_RUNS = 150


def _random_path(rng: random.Random) -> str:
    """A plausible repo-relative path from the sweep's alphabet (the seed's generator)."""
    return "/".join(
        rng.choice(["docs", "src", "rules", "a.py", "b.md", "tests"])
        for _ in range(rng.randint(1, 3))
    )


def _declared_implement_stages_with_when_paths(
    when_paths: list[str], parallel_group: list[str] | None = None
) -> str:
    """The full declared implement list, with I3 declaring ``when_paths`` (S1.1).

    A declared list replaces the toolkit's wholesale (§3.4), so every id is named; only I3
    carries the path set. ``I4`` explicitly clears its S1.2 ``docs/architecture`` default so
    these S1.1 tests keep it in the chain they assert. ``parallel_group`` optionally declares
    one concurrency group.
    """
    lines = ["schema_version: 1", "workflows:", "  implement:", "    stages:"]
    for stage_id in IMPLEMENT_STAGE_IDS:
        lines.append(f"      - id: {stage_id}")
        if stage_id == "I3":
            lines.append("        when_paths:")
            for path in when_paths:
                lines.append(f'          - "{path}"')
        if stage_id == "I4":
            lines.append("        when_paths: []")
    if parallel_group is not None:
        lines.append("    parallel_groups:")
        lines.append("      - [" + ", ".join(parallel_group) + "]")
    return "\n".join(lines) + "\n"


def _declared_implement_stages_with_i4_when_paths(
    when_paths: list[str], parallel_group: list[str] | None = None
) -> str:
    """The full implement declaration with S1.2's I4 path set."""
    lines = ["schema_version: 1", "workflows:", "  implement:", "    stages:"]
    for stage_id in IMPLEMENT_STAGE_IDS:
        lines.append(f"      - id: {stage_id}")
        if stage_id == "I4":
            if when_paths:
                lines.append("        when_paths:")
                lines.extend(f'          - "{path}"' for path in when_paths)
            else:
                lines.append("        when_paths: []")
    if parallel_group is not None:
        lines.append("    parallel_groups:")
        lines.append("      - [" + ", ".join(parallel_group) + "]")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# The repo-conventions channel reaches I3 (W1.1, Z13)
# --------------------------------------------------------------------------- #

#: A marker that exists only in this fixture's ``aidw/conventions.md``, so seeing it in the
#: rendered ``I3`` prompt proves the *target* repo's declaration travelled the channel.
I3_CONVENTIONS_SENTINEL = "W1.1-FIXTURE-SENTINEL-FROM-TARGET-CONVENTIONS-MD"


# --------------------------------------------------------------------------- #
# 04-X3.1: `--from <stage>` wins over that stage's own `when=paths-changed` (Z26)
#
# The reachability defect (`mythical-forge` 04-B4.1): I4's registry-default trigger is the
# directory the stage writes, so a change set that *needs* those documents regenerated
# matches nothing it watches — and the operator's explicit `--from update-architecture` was
# discarded because the path condition was evaluated independently of the `--from` index.
# The replay below is the blocked run's stage list, not a memory of it.
# --------------------------------------------------------------------------- #

#: The 04-B4.1 shape: I2 fails an in-scope **docs** criterion — the gate a deferred
#: regeneration leaves red — while the change set touches nothing under `docs/architecture`.
_B41_FAIL_REPORT = (
    "Criterion: docs:verify\n"
    "Result: Fail\n"
    "Scope: in-scope\n"
    "Evidence: uv run --frozen pytest tests/test_docs.py\n"
    "Gap: docs/architecture was never regenerated\n"
    "\n"
    "Test verdict: Fail\n"
    "Failing in-scope criteria: docs:verify\n"
)


def _assert_path_stage_withheld(state, name: str, reason_needle: str) -> None:
    """The S1.1 skip shape, unchanged by Z26: a cost control, never a failure."""
    record = _stage_record(state, name)
    assert record.status == SKIPPED
    assert record.error is None
    assert reason_needle in record.artifacts[SKIP_REASON_KEY]
    assert "no changed path matches the declared when_paths" in record.artifacts[
        SKIP_REASON_KEY
    ]
