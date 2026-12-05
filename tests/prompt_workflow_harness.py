"""Shared helpers and fixtures for the split prompt-workflow test modules.

06-M1.2 (docs/specs/07-quality.md §15, Z23(c)) relocated these out of the monolithic
``tests/test_prompt_workflow.py`` once instead of copying them per area: they take
per-test runtime arguments (``tmp_path``, ``monkeypatch``) and return tuples, so they
are plain functions imported by name — not pytest fixtures, and deliberately not in
``conftest.py`` (two ``conftest`` modules are collected under one top-level name).

:data:`RUN_LABEL` must stay ``"pytest"``: it is the same label the session
``_clean_test_runs`` fixture in ``conftest.py`` deletes (``TEST_RUN_LABEL``).
"""

from __future__ import annotations

import dataclasses
import re
import subprocess
from pathlib import Path

from typer.testing import CliRunner

from aidw import git, state
from aidw.paths import ToolkitPaths, TargetRepo, WorkspacePaths
from aidw.workflows import prompt as prompt_workflow


#: Test-only run label. It keeps test-created runs identifiable and lets the session
#: fixture in ``conftest.py`` delete any that slip past the isolated ``runs_root``.
RUN_LABEL = "pytest"

#: Isolated run-state root, a per-test sibling so it lives outside every worktree
#: (EXTRACTION.md §3.1).
_STATE_DIR_SUFFIX = "-state"

#: The §3.4 read-paths ``aidw prompt``'s preflight validates (E3.7), as ``path -> text``.
#: Every committed fixture repo in this module carries them: the defaults name them (D17),
#: so a repo without them refuses at the preflight rather than planning stages.
#:
#: ``design.md`` is not a validated read-path but the file the fixtures' ``Design N``
#: citations name (G1.2): the cited-spec preflight refuses when a cited section is missing,
#: so this seed keeps ``Design 09`` (``ROADMAP_FIXTURE`` and its siblings) and ``Design 8.1``
#: (``ROADMAP_EVIDENCE``) resolvable against non-empty headings — a section with prose, never
#: a bare heading. ``Design 09`` matches ``## 9`` canonically, not as a string
#: (roadmap-format.md §8.1 accepts the zero-padded form), which is the comparison the check
#: pins. A test that needs a gap overrides this file rather than stripping a citation.
READ_PATH_FILES = {
    "docs/task-prompts/.gitkeep": "",
    "docs/implementation-results/TEMPLATE.md": "# Build results template\n",
    "design.md": (
        "# Design\n"
        "\n"
        "## 8. Workflow specifications\n"
        "\n"
        "### 8.1 Cited spec sections\n"
        "\n"
        "A fixture section with prose, so a `Design 8.1` citation is non-empty.\n"
        "\n"
        "## 9. Test fixture\n"
        "\n"
        "A fixture section with prose, so a `Design 09` citation is non-empty.\n"
    ),
}

TASK_REVIEW_CHANGES = """\
## What I verified

The prompt's assumptions hold.

## Findings

```text
Priority: Should fix
Confidence: 4
Kind: prompt-gap
What I found: The deliverable leaves a stale path reference.
Why it matters: A reviewer lands on a missing file.
Trigger and effect: After the rename the pointer is dead.
Where: docs/task-prompts/03-E4.1-prompt.md, Deliverables.
Suggested fix: Add the path update to the deliverables.
```

```text
Priority: Should fix
Confidence: 4
Kind: prompt-gap
What I found: The prompt is silent on matrix coverage.
Why it matters: A convention-mandated check is skipped silently.
Trigger and effect: The implementer omits the matrix review.
Where: docs/task-prompts/03-E4.1-prompt.md, requirement 7.
Suggested fix: Add one line recording the out-of-scope decision.
```

```text
Priority: Could fix
Confidence: 3
Kind: prompt-gap
What I found: The annotations contradict the import strategy.
Why it matters: Minor compile churn or diff noise.
Trigger and effect: The implementer picks either strategy.
Where: docs/task-prompts/03-E4.1-prompt.md, Deliverables vs requirement 4.
Suggested fix: Pick one consumer-import strategy and align them.
```

## Verdict

Request changes — two should-fix items remain.
"""

TASK_REVIEW_UNPARSEABLE = """\
Priority: Urgent
Confidence: 4
Kind: prompt-gap
What I found: Something is wrong.
Why it matters: It matters.
Trigger and effect: Always.
Where: docs/task-prompts/03-E4.1-prompt.md.
Suggested fix: Fix it.

## Verdict

Request changes
"""

#: The bold-label shape a real reviewer produced (see PR #214's regression test).
TASK_REVIEW_BOLD = """\
## Findings

**Priority: Should fix**
**Confidence: 5**
**Kind: prompt-gap**

**What I found:** The importer enumeration omits a real fourth importer.
**Why it matters:** Literal compliance produces a non-building PR.
**Trigger and effect:** Any implementation that trusts the list.
**Where:** docs/task-prompts/03-E4.1-prompt.md, Context.
**Suggested fix:** Add the missing importer.

**Priority: Could fix**
**Confidence:** 3
**Kind:** prompt-gap

**What I found:** The annotations contradict the import strategy.
**Why it matters:** Minor diff noise.
**Trigger and effect:** The implementer picks either strategy.
**Where:** docs/task-prompts/03-E4.1-prompt.md, Deliverables.
**Suggested fix:** Pick one strategy.

## Verdict

Request changes — one should-fix item remains.
"""

#: A `Blocked` verdict reporting a dependency-branch conflict (L2.1). It carries a
#: parseable finding block on purpose: the short-circuit must hold with findings too.
TASK_REVIEW_BLOCKED_DEPENDENCY = """\
## What I verified

The prompt depends on a task whose implementation is not on the base branch.

## Findings

```text
Priority: Could fix
Confidence: 4
Kind: prompt-gap
What I found: The dependency's shape is unmerged and the roadmap summary disagrees with it.
Why it matters: Prescribing one shape would settle the conflict without authority.
Trigger and effect: The implementer follows a prescription the dependency branch does not support.
Where: the dependency branch, inspected at its current revision.
Suggested fix: Do not prescribe a shape; the owner must decide which authority governs.
```

## Verdict

Blocked — the dependency branch is the authority and a human must settle the conflict.
"""

ROADMAP_FIXTURE = """# Phase 3: Test Phase

## Epic E4: Defensive Combat

- [ ] **E4.1. Implement Total Defense** per Design 09..
  - Done when: applyTotalDefense returns the fixed effect.
"""

#: Target ``E4.1`` has two earlier tasks, a multi-line ``Done when`` (whose late
#: continuation line only a full-block reader keeps) and two cited sources.
ROADMAP_EVIDENCE = """# Phase 3: Test Phase

## Epic E3: Earlier Epic

- [x] **E3.1. An earlier ticked task** per Design 09..
  - Done when: it is ticked.

- [ ] **E3.2. An earlier unticked task** per Design 09..
  - Done when: it is unticked.

## Epic E4: Defensive Combat

- [ ] **E4.1. Implement Total Defense** (Design 8.1, EXTRACTION.md D16).
  - Done when: the writer emits the six elements of the bundle,
    including a later continuation line that a first-line-only parser would drop.
  - Tests: the evidence assertions below.
"""

AGENTS_EVIDENCE_FIXTURE = """# AGENTS.md

Intro prose.

## Gates — run exactly these, and only these

```bash
uv sync --frozen
uv run --frozen pytest
uv run aidw doctor
uv run aidw agents validate --strict
uv run aidw prompts check
target-repo-only gate --check
```

CI runs the frozen commands.

## Tests

This heading ends the gate section and must not be copied.
"""

EXTRACTION_EVIDENCE_FIXTURE = """# Extraction

## 3.8 Task-prompt format and repo conventions (D16)

The conventions channel.
"""

def _run_git(args: list[str], cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


#: The two anchors of the ``P0`` stage context (``_preflight_report_context``). The fake
#: reproduces the ``Done when`` block the stage was *told* to cover rather than re-reading the
#: roadmap, so a fixture with a custom ``paths.roadmap_dir`` needs no second reader here.
_DONE_BLOCK_START = "### Done when (verbatim)\n\n"
_DONE_BLOCK_END = "\n\n### Cited spec sections"

#: The report path the ``P0`` stage context names, absolutely.
_PREFLIGHT_REPORT_PATH_RE = re.compile(r"- Report to write: `([^`]+)`")


def _write_ready_preflight_report(spec) -> None:
    """Fake what the ``P0`` agent does: write a ``READY`` report the checker accepts.

    07-C8.2's stage writes ``preflight-report.md`` into the directory its context names; the
    report must carry the entry's ``Done when`` block verbatim behind dispositions or the
    workflow's completeness checker refuses it. The fixture entries open no seam the harness
    needs to model, so every line is tagged ``entry`` and the report carries no decision.
    A test that owns a seam or an omission writes its own report over this one.
    """
    match = _PREFLIGHT_REPORT_PATH_RE.search(spec.extra)
    assert match is not None, spec.extra
    block = spec.extra.split(_DONE_BLOCK_START, 1)[1].split(_DONE_BLOCK_END, 1)[0]
    lines = block.split("\n")
    coverage = "\n".join(
        f"- entry :: {line}"
        + (prompt_workflow.COVERAGE_BREAK if index < len(lines) - 1 else "")
        for index, line in enumerate(lines)
    )
    phase, _epic, task = spec.variables
    body = (
        f"# Preflight report — {phase}-{task}\n\n"
        "Verdict: READY\n\n"
        "## Findings\n\n"
        "- none: every line of the entry is settled by its own wording.\n\n"
        "## Decisions\n\n"
        "(none)\n\n"
        "## Coverage\n\n"
        f"{coverage}\n"
    )
    path = Path(match.group(1))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def _explode_stage(*args: object, **kwargs: object) -> object:
    raise AssertionError("no stage may run when the preflight refuses")


def _explode_after_preflight_stages():
    """A fake that fakes ``P0`` and raises for every later stage.

    07-C8.2 seats the preflight at the end of the ladder — *after* the free checks and the
    L1.1 fetch, *before* branch setup — so a refusal that happens at branch setup (H1.2
    req 2's dirty reused worktree, leftover branch) is a refusal **after** a paid call. The
    "no stage may run" bound those tests assert therefore applies to the run's own stages,
    which is what this fake explodes on.
    """
    from aidw.state import SUCCEEDED, StageRecord

    def fake_run_stage(spec, **kwargs):
        if spec.name != "preflight":
            raise AssertionError("no stage of the run may run when branch setup refuses")
        if not kwargs.get("dry_run"):
            _write_ready_preflight_report(spec)
        return StageRecord(
            name=spec.name,
            agent=spec.agent_id,
            model="test-model",
            status=SUCCEEDED,
        )

    return fake_run_stage

def _init_repo(path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)

def _make_control_repo(
    tmp_path: Path,
    *,
    files: dict[str, str],
    base_branch: str = "main",
) -> Path:
    """Build a real bare repo plus a control worktree at ``tmp_path`` (EXTRACTION.md §3.2).

    The bare repo lives in a unique workspace sibling so branch setup can create
    ``<workspace_root>/<branch>`` outside the control tree. The control worktree is
    ``tmp_path`` itself, keeping the existing tests' repo-relative paths valid. All files
    are committed on ``base_branch`` so a newly created task worktree sees them.
    """
    workspace = tmp_path.parent / f"{tmp_path.name}-ws"
    seed = workspace / "seed"
    seed.mkdir(parents=True)
    _run_git(["init", "-q", "-b", base_branch, str(seed)], workspace)
    # The §3.4 read-paths ``aidw prompt``'s preflight validates (E3.7), committed so the
    # control worktree stays clean and every task worktree inherits them. Without them
    # every prompted run refuses at that preflight; ``TEMPLATE.md`` covers both
    # ``implementation_results_dir`` and ``build_results_template``, and the placeholder
    # file is what makes ``docs/task-prompts/`` exist (git tracks no empty directory).
    for rel, text in READ_PATH_FILES.items():
        files.setdefault(rel, text)
    for rel, text in files.items():
        path = seed / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _run_git(["add", "."], seed)
    _run_git(["commit", "-qm", "init"], seed)
    bare = workspace / "bare.git"
    _run_git(["clone", "--bare", "-q", str(seed), str(bare)], workspace)
    _run_git(["worktree", "add", "-q", str(tmp_path), base_branch], bare)
    return workspace


def _patch_prompt_repo(
    tmp_path: Path,
    monkeypatch,
    *,
    roadmap: str | None = None,
    extra_files: dict[str, str] | None = None,
    base_branch: str = "main",
    config_text: str | None = None,
) -> None:
    """A committed bare+control repo (no origin) carrying the roadmap fixtures.

    ``roadmap`` defaults to :data:`ROADMAP_FIXTURE`; the default cannot be a literal
    default argument because that fixture is defined later in this module. ``extra_files``
    adds further phase files for the ``file``-scope tests. ``config_text`` is written to
    ``aidw/config.yaml`` (E3.2) and committed, so the control worktree stays clean for the
    real-run preflight and :func:`run` reads it from ``repo.root``. The files are committed
    so branch setup really creates a task worktree from ``base_branch``; ``current_branch``
    and ``is_clean`` are left unmocked so preflight reads real git.
    """
    files = {
        "docs/tasks/03 - Test Phase.md": (
            roadmap if roadmap is not None else ROADMAP_FIXTURE
        )
    }
    if config_text is not None:
        files["aidw/config.yaml"] = config_text
    for name, text in (extra_files or {}).items():
        files[f"docs/tasks/{name}"] = text
    _make_control_repo(tmp_path, files=files, base_branch=base_branch)


def _review_index(stage_name: str) -> int | None:
    """N for ``task-review-N``, None for every other stage."""
    match = re.fullmatch(r"task-review-(\d+)", stage_name)
    return int(match.group(1)) if match else None


def _fix_round(stage_name: str) -> int | None:
    """Revision round N for a ``task-review-fixes-N[-M]`` stage, else ``None``.

    The fake fixer uses it to write a round-distinct marker into the prompt, so an
    assertion on a later round's ``extra`` can tell that round's diff from an earlier
    round's (L2.3). Without a mutation a naive per-round diff would be empty.
    """
    match = re.fullmatch(r"task-review-fixes-(\d+)(?:-\d+)?", stage_name)
    return int(match.group(1)) if match else None


def _fake_stages(
    review_body: str,
    *,
    fix_status: str = "succeeded",
    reconcile_status: str = "succeeded",
    approve_review: int | None = 2,
    blocked_review: int | None = None,
    prompt_body: str = "prompt body\n",
    round_bodies: dict[int, str] | None = None,
):
    """A fake ``run_stage`` returning canned review text, approving at ``approve_review``.

    Each fix stage appends a round-distinct marker to the prompt file (once per round), so
    the L2.3 delta-brief tests can prove that a round's diff carries only the immediately
    preceding fix batch's net effect, not every round's changes cumulatively. ``fix_status``
    and ``reconcile_status`` are separate knobs so a failing reconcile stage can be injected
    without special-casing its name in the workflow (L3.4). ``prompt_body`` is the text the
    fake author writes, so the L5.3 budget tests can seed an over-budget fixture.
    ``round_bodies`` overrides the review text for named rounds, so a later round can restate
    the previous review with per-finding verdicts (X2.1) while round 1 still raises findings.

    ``seen`` is **the run's own stage sequence**, so the ``P0`` preflight is not in it: 07-C8.2
    runs ``P0`` before ``create_run``, which means the stage can never appear in
    ``state.stages`` and every fixture run has exactly one preflight ahead of the author. A
    test that needs to see the stage reads ``fake.preflight`` instead, which records the same
    ``(name, variables, extra)`` tuples for it.
    """
    from aidw.state import SUCCEEDED, StageRecord, run_dir

    seen: list[tuple[str, list[str], str]] = []
    preflight: list[tuple[str, list[str], str]] = []
    repo_roots: list[Path] = []

    def fake_run_stage(spec, **kwargs):
        repo = kwargs["repo_root"]
        repo_roots.append(repo)
        state = kwargs["state"]
        is_preflight = spec.name == "preflight"
        if is_preflight and not kwargs.get("dry_run"):
            _write_ready_preflight_report(spec)
        if spec.name == "task-prompt" and not kwargs.get("dry_run"):
            created = repo / "docs" / "task-prompts" / "03-E4.1-prompt.md"
            created.parent.mkdir(parents=True, exist_ok=True)
            created.write_text(prompt_body, encoding="utf-8")

        (preflight if is_preflight else seen).append(
            (spec.name, list(spec.variables), spec.extra)
        )
        index = _review_index(spec.name)
        if index is not None:
            if index == blocked_review:
                body = TASK_REVIEW_BLOCKED_DEPENDENCY
            elif round_bodies is not None and index in round_bodies:
                body = round_bodies[index]
            else:
                body = "## Verdict\n\n**Approve**\n" if index == approve_review else review_body
            # A round-distinct tail so a later round's "previous review" section is
            # attributable to the round it came from (L2.3 delta-brief tests).
            body += f"\n<!-- review round {index} -->\n"
        elif spec.name.startswith("task-review-fixes"):
            body = "fixed\n"
            revision = _fix_round(spec.name)
            if revision is not None:
                prompt_file = repo / "docs" / "task-prompts" / "03-E4.1-prompt.md"
                marker = f"<!-- fix round {revision} -->\n"
                text = prompt_file.read_text(encoding="utf-8")
                if marker not in text:
                    prompt_file.write_text(text + marker, encoding="utf-8")
        else:
            body = "prompt body\n"

        status = SUCCEEDED
        if spec.name.startswith("task-review-fixes") and fix_status != SUCCEEDED:
            status = fix_status
        if spec.name.startswith("task-review-reconcile") and reconcile_status != SUCCEEDED:
            status = reconcile_status
        if kwargs.get("dry_run"):
            return StageRecord(
                name=spec.name,
                agent=spec.agent_id,
                model="test-model",
                status=SUCCEEDED,
            )
        directory = run_dir(kwargs["runs_root"], state.run_id)
        stages = directory / "stages"
        stages.mkdir(parents=True, exist_ok=True)
        out = stages / f"{spec.name}.out.txt"
        out.write_text(body, encoding="utf-8")
        record = StageRecord(
            name=spec.name,
            agent=spec.agent_id,
            model="test-model",
            status=status,
            artifacts={"out": str(out)},
        )
        state.record_stage(record)
        return record

    fake_run_stage.repo_roots = repo_roots
    fake_run_stage.preflight = preflight
    return seen, fake_run_stage

def _roots(
    repo: Path,
    *,
    base_branch: str | None = None,
    branch_pattern: str | None = None,
) -> dict:
    """Typed roots for a direct workflow call, isolated under a per-test state dir.

    ``WorkspacePaths.resolve`` appends the repo slug, so the runs root is
    ``workspace.state_root / "runs"`` — under the override, never at it. The state dir is
    a sibling of ``repo`` so it never dirties the control worktree (docs/specs/06-configuration.md §13).
    """
    target = TargetRepo.resolve(repo)
    if base_branch is not None or branch_pattern is not None:
        overrides = {}
        if base_branch is not None:
            overrides["base_branch"] = base_branch
        if branch_pattern is not None:
            overrides["branch_pattern"] = branch_pattern
        target = dataclasses.replace(target, **overrides)
    return {
        "repo": target,
        "aidt": ToolkitPaths.resolve(),
        "workspace": WorkspacePaths.resolve(
            target, state_dir_override=repo.parent / f"{repo.name}{_STATE_DIR_SUFFIX}"
        ),
    }


def _runs_root(repo: Path) -> Path:
    return _roots(repo)["workspace"].state_root / "runs"


def _task_worktree(repo: Path, branch: str = "03-E4.1") -> Path:
    """The task worktree AIDT creates at ``<workspace_root>/<branch>`` (EXTRACTION.md §3.2)."""
    workspace = git.workspace_root(repo)
    assert workspace is not None, "the fixture must build a real git repository"
    return (workspace / branch).resolve()

def _extra_for(seen: list[tuple[str, list[str], str]], name: str) -> str:
    """The ``extra`` the workflow passed to stage ``name``."""
    return next(extra for stage, _, extra in seen if stage == name)

def _origin_and_clone(
    tmp_path: Path, *, roadmap: str = ROADMAP_FIXTURE
) -> tuple[Path, Path]:
    """Build a bare ``origin`` and a bare+control clone carrying the roadmap fixture.

    The control worktree at ``tmp_path/clone`` is the target repo the workflow drives; its
    bare repo is ``tmp_path/clone.git`` and ``origin/main`` resolves from the first run.
    The real bare+worktree layout lets branch setup create ``tmp_path/03-E4.1`` instead of
    trying to nest a worktree inside the control tree (EXTRACTION.md §3.2).
    """
    seed = tmp_path / "seed"
    seed.mkdir()
    _run_git(["init", "-q", "-b", "main", str(seed)], tmp_path)
    tasks_dir = seed / "docs" / "tasks"
    tasks_dir.mkdir(parents=True)
    (tasks_dir / "03 - Test Phase.md").write_text(roadmap, encoding="utf-8")
    # The rest of the §3.4 read-paths the path preflight validates (E3.7).
    for rel, text in READ_PATH_FILES.items():
        path = seed / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _run_git(["add", "."], seed)
    _run_git(["commit", "-qm", "init"], seed)
    origin = tmp_path / "origin.git"
    _run_git(["clone", "--bare", "-q", str(seed), str(origin)], tmp_path)
    bare_clone = tmp_path / "clone.git"
    _run_git(["clone", "--bare", "-q", str(origin), str(bare_clone)], tmp_path)
    # A bare clone maps refs/heads/* to refs/heads/*, so teach it the normal
    # remote-tracking refspec and populate origin/main for the preflight comparison.
    _run_git(
        ["config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*"],
        bare_clone,
    )
    _run_git(["fetch", "-q", "origin"], bare_clone)
    clone = tmp_path / "clone"
    _run_git(["worktree", "add", "-q", str(clone), "main"], bare_clone)
    return origin, clone

def _break_origin(clone: Path, url: str = "https://user:token@127.0.0.1:1/nope.git") -> None:
    _run_git(["remote", "set-url", "origin", url], clone)

runner = CliRunner()

def _blocked_author_stages(
    output: str,
    *,
    write_prompt: bool = False,
):
    """A fake ``run_stage`` whose author returns ``output`` (usually ``blocked: ...``).

    Kept separate from :func:`_fake_stages` so the shared normal-path fake keeps returning
    a real path: only the blocked cases write the marker.
    """
    from aidw.state import SUCCEEDED, StageRecord, run_dir

    seen: list[str] = []
    preflight: list[str] = []

    def fake_run_stage(spec, **kwargs):
        repo = kwargs["repo_root"]
        state = kwargs["state"]
        directory = run_dir(kwargs["runs_root"], state.run_id)
        stages = directory / "stages"
        stages.mkdir(parents=True, exist_ok=True)
        # `seen` is the run's own stage sequence; the `P0` preflight precedes the run
        # record, so it is recorded separately (see `_fake_stages`).
        (preflight if spec.name == "preflight" else seen).append(spec.name)

        if spec.name == "preflight":
            _write_ready_preflight_report(spec)
        if spec.name == "task-prompt":
            if write_prompt:
                created = repo / "docs" / "task-prompts" / "03-E4.1-prompt.md"
                created.parent.mkdir(parents=True, exist_ok=True)
                created.write_text("prompt body\n", encoding="utf-8")

        out = stages / f"{spec.name}.out.txt"
        out.write_text(output, encoding="utf-8")
        record = StageRecord(
            name=spec.name,
            agent=spec.agent_id,
            model="test-model",
            status=SUCCEEDED,
            artifacts={"out": str(out)},
        )
        state.record_stage(record)
        return record

    fake_run_stage.preflight = preflight
    return seen, fake_run_stage


def _run_log(repo: Path, run_id: str) -> str:
    return (_runs_root(repo) / run_id / "run.log").read_text(encoding="utf-8")

def _evidence_repo(
    tmp_path: Path,
    monkeypatch,
    *,
    agents_md: str | None = AGENTS_EVIDENCE_FIXTURE,
    conventions_md: str | None = None,
) -> Path:
    """A committed bare+control repo (no ``origin``) with the evidence fixtures.

    Committed so the local base branch resolves to a real sha while ``origin/main``
    stays absent — the no-origin fixture the base-branch assertion needs — and so branch
    setup can create a real task worktree from it.

    ``conventions_md`` defaults to ``None`` so the AGENTS.md-only fixture every existing
    assertion uses stays byte-for-byte what it was; only the E7.3 gate-source tests add
    the second channel (D16).
    """
    files = {
        "docs/tasks/03 - Test Phase.md": ROADMAP_EVIDENCE,
        "docs/migration/EXTRACTION.md": EXTRACTION_EVIDENCE_FIXTURE,
    }
    if agents_md is not None:
        files["AGENTS.md"] = agents_md
    if conventions_md is not None:
        files["aidw/conventions.md"] = conventions_md
    _make_control_repo(tmp_path, files=files)
    return tmp_path


def _evidence_path(repo: Path, run_id: str, stage: str) -> Path:
    return _runs_root(repo) / run_id / "stages" / f"{stage}.evidence.md"

def _run_prompt(tmp_path: Path, *, label: str = RUN_LABEL, **kwargs) -> int:
    """Call ``prompt_workflow.run`` for the fixture task with this test's isolated roots."""
    return prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=label, **kwargs
    )

def _only_run(tmp_path: Path) -> state.RunState:
    runs = state.list_runs(_runs_root(tmp_path))
    assert len(runs) == 1, [run.run_id for run in runs]
    return runs[0]

def _explode_create(*args: object, **kwargs: object) -> object:
    raise AssertionError("create_run must not fire on a resume")

def _blocked_run(tmp_path: Path, monkeypatch, fake) -> state.RunState:
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    assert _run_prompt(tmp_path) == 3
    blocked = _only_run(tmp_path)
    assert blocked.status == state.BLOCKED
    assert blocked.resume == {}  # docs/specs/05-run-state.md §9.3: no `next_stage` on a block
    return blocked
