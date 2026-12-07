"""Prompt workflow: the evidence bundle and the per-fix-stage prompt snapshots.

Split out of ``tests/test_prompt_workflow.py`` by area in 06-M1.2 (docs/specs/07-quality.md §15,
Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from aidw import git, state
from aidw.paths import TargetRepo
from aidw.roadmap import RoadmapTask
from aidw.workflows import prompt as prompt_workflow

from prompt_workflow_harness import (
    AGENTS_EVIDENCE_FIXTURE,
    EXTRACTION_EVIDENCE_FIXTURE,
    ROADMAP_EVIDENCE,
    RUN_LABEL,
    TASK_REVIEW_BOLD,
    TASK_REVIEW_CHANGES,
    TASK_REVIEW_UNPARSEABLE,
    _evidence_path,
    _evidence_repo,
    _extra_for,
    _fake_stages,
    _make_control_repo,
    _patch_prompt_repo,
    _roots,
    _runs_root,
    _task_worktree,
)


# ---------------------------------------------------------------------------
# L2.4 — hand the agents an evidence bundle (docs/specs/04-workflows.md §8.1; EXTRACTION.md §3.8 / D16)
# ---------------------------------------------------------------------------


def test_l24_every_review_and_fix_stage_has_its_own_evidence_file(
    tmp_path: Path, monkeypatch
) -> None:
    """Each review/fix stage writes and points at its own *absolute* evidence file."""
    _evidence_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        allow_incomplete_prereqs=True,
    )

    assert code == 0
    run_id = state.list_runs(_runs_root(tmp_path))[-1].run_id
    names = [name for name, _, _ in seen]
    assert names == [
        "task-prompt",
        "task-review-1",
        "task-review-fixes-1-1",
        "task-review-fixes-1-2",
        "task-review-fixes-1-3",
        "task-review-reconcile-1",
        "task-review-2",
    ]
    for name in names[1:]:  # every review and fix stage, not the author
        evidence = _evidence_path(tmp_path, run_id, name)
        assert evidence.is_file(), name
        pointer = evidence.resolve()
        assert pointer.is_absolute()
        extra = _extra_for(seen, name)
        assert f"`{pointer}`" in extra, name
        # The pointer is prepended, never a replacement for the stage's own content.
        assert extra.startswith("## Evidence bundle"), name


def test_l24_fallback_whole_review_fix_also_has_its_own_evidence(
    tmp_path: Path, monkeypatch
) -> None:
    """The unparseable-review fallback fix is the easiest ``extra`` site to miss."""
    _evidence_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_UNPARSEABLE, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        allow_incomplete_prereqs=True,
    )

    assert code == 0
    run_id = state.list_runs(_runs_root(tmp_path))[-1].run_id
    evidence = _evidence_path(tmp_path, run_id, "task-review-fixes-1")
    assert evidence.is_file()
    extra = _extra_for(seen, "task-review-fixes-1")
    assert f"`{evidence.resolve()}`" in extra
    assert "## Review findings to address" in extra
    assert extra.index("## Evidence bundle") < extra.index(
        "## Review findings to address"
    )


def test_l24_bundle_contains_the_six_elements(tmp_path: Path, monkeypatch) -> None:
    """One bundle carries all six elements, including the full multi-line Done when."""
    _evidence_repo(tmp_path, monkeypatch)
    # Capture the base revision before the run: the reviewed-prompt commit at the end
    # advances `main`, but the bundle records the revision the stage started from.
    base_sha = git.rev_parse(tmp_path, "main")
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        allow_incomplete_prereqs=True,
    )

    assert code == 0
    run_id = state.list_runs(_runs_root(tmp_path))[-1].run_id
    bundle = _evidence_path(tmp_path, run_id, "task-review-1").read_text(
        encoding="utf-8"
    )

    # 1. prompt path (repo-relative).
    assert "docs/implementation-results/03-E4.1/03-E4.1-prompt.md" in bundle
    # 2. roadmap entry + full Done when (a late continuation line must survive; a
    #    first-line-only read of `RoadmapTask.done_when` would truncate it).
    assert "E4.1 — Implement Total Defense" in bundle
    assert "03 - Test Phase.md:13" in bundle
    assert (
        "including a later continuation line that a first-line-only parser would drop."
        in bundle
    )
    # 3. cited spec sections: `entry.citations` plus the non-`Design` doc ref.
    assert "design.md §8.1" in bundle
    assert "docs/migration/EXTRACTION.md §3.8" in bundle
    # 4. every predecessor's tick state, not just the unticked subset.
    assert "- [x] E3.1 — An earlier ticked task" in bundle
    assert "- [ ] E3.2 — An earlier unticked task" in bundle
    # 5. gate commands from the target repo root's AGENTS.md, bounded by `## Tests`.
    assert "uv run --frozen pytest" in bundle
    assert "uv run aidw prompts check" in bundle
    assert "target-repo-only gate --check" in bundle
    assert "This heading ends the gate section" not in bundle
    # 6. base-branch revisions: the local sha and the explicit absent remote note.
    assert base_sha and base_sha in bundle
    assert "origin/main: absent/unverifiable" in bundle


def test_l24_evidence_bundle_re_reads_the_configured_roadmap_dir(
    tmp_path: Path, monkeypatch
) -> None:
    """E5.2/D15: the bundle's re-read follows `paths.roadmap_dir` + `paths.roadmap_glob`.

    The roadmap directory has two readers (roadmap-format.md §6), and this test exists for
    the second one: rewiring only the `load_tasks` call would leave the Done-when/spec
    re-read on a fixed path, so here it would degrade to `unavailable` while the listing
    still worked. The repo has no `docs/tasks` at all, and the configured glob is not the
    default, so neither a hardcoded directory nor an ignored glob can pass.
    """
    _make_control_repo(
        tmp_path,
        files={
            "plans/03 - Test Phase.md": ROADMAP_EVIDENCE,
            "aidw/config.yaml": (
                "schema_version: 1\n"
                "paths:\n"
                "  roadmap_dir: plans\n"
                '  roadmap_glob: "0[0-9] - *.md"\n'
            ),
            "docs/migration/EXTRACTION.md": EXTRACTION_EVIDENCE_FIXTURE,
            "AGENTS.md": AGENTS_EVIDENCE_FIXTURE,
        },
    )
    _seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        allow_incomplete_prereqs=True,
    )

    assert code == 0
    run_id = state.list_runs(_runs_root(tmp_path))[-1].run_id
    bundle = _evidence_path(tmp_path, run_id, "task-review-1").read_text(
        encoding="utf-8"
    )
    # The entry was parsed from the configured directory and glob...
    assert "03 - Test Phase.md:13" in bundle
    # ...and the same configured directory is what the re-read used: the full multi-line
    # Done when survives, which only the real file can supply.
    roadmap_section = bundle.split("## Roadmap entry", 1)[1].split(
        "## Cited spec sections", 1
    )[0]
    assert "unavailable" not in roadmap_section
    assert (
        "including a later continuation line that a first-line-only parser would drop."
        in roadmap_section
    )
    # A second consumer left on the default directory would read nothing at all.
    assert not (tmp_path / "docs" / "tasks").exists()


def test_l24_dry_run_writes_no_evidence_bundle(tmp_path: Path, monkeypatch) -> None:
    """W1.2: the dry-run path writes no run directory or evidence bundle."""
    _evidence_repo(tmp_path, monkeypatch)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, dry_run=True
    )

    assert code == 0
    assert not _runs_root(tmp_path).exists()


def test_l24_unwritable_bundle_degrades_without_a_dangling_pointer(
    tmp_path: Path, monkeypatch
) -> None:
    """A writer failure is a warn-and-continue: normal exit, no path pointer."""
    _evidence_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    monkeypatch.setattr(
        prompt_workflow, "_write_evidence_bundle", lambda **kwargs: None
    )

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        allow_incomplete_prereqs=True,
    )

    assert code == 0
    for name, _, extra in seen[1:]:
        assert ".evidence.md" not in extra, name
        assert extra.startswith("## Evidence bundle"), name
        assert "could not be written" in extra, name


def test_l24_unreadable_prompt_is_explicitly_unavailable(
    tmp_path: Path, monkeypatch
) -> None:
    """A prompt path the writer cannot read must not look like usable evidence."""
    _evidence_repo(tmp_path, monkeypatch)
    repo = TargetRepo.resolve(tmp_path)
    entries = prompt_workflow.load_tasks(tmp_path / "docs" / "tasks", "[0-9]* - *.md")
    entry = next(candidate for candidate in entries if candidate.task == "E4.1")
    directory = tmp_path / "state" / "run"

    path = prompt_workflow._write_evidence_bundle(
        stage="task-review-1",
        directory=directory,
        repo=repo,
        entry=entry,
        entries=entries,
        rel="docs/task-prompts/missing-prompt.md",
        roadmap_dir="docs/tasks",
    )

    assert path is not None
    bundle = path.read_text(encoding="utf-8")
    prompt_section = bundle.split("## Task prompt", 1)[1].split(
        "## Roadmap entry", 1
    )[0]
    assert "unavailable" in prompt_section


def test_l24_writer_failure_returns_none_and_warns(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The writer itself never raises; it warns on stderr and returns ``None``."""
    _evidence_repo(tmp_path, monkeypatch)
    repo = TargetRepo.resolve(tmp_path)
    directory = tmp_path / "state" / "run"
    directory.mkdir(parents=True)
    # A file where the `stages/` directory must be makes the mkdir fail.
    (directory / "stages").write_text("blocked", encoding="utf-8")
    entries = prompt_workflow.load_tasks(tmp_path / "docs" / "tasks", "[0-9]* - *.md")
    entry = next(candidate for candidate in entries if candidate.task == "E4.1")

    path = prompt_workflow._write_evidence_bundle(
        stage="task-review-1",
        directory=directory,
        repo=repo,
        entry=entry,
        entries=entries,
        rel="docs/implementation-results/03-E4.1/03-E4.1-prompt.md",
        roadmap_dir="docs/tasks",
    )

    assert path is None
    err = capsys.readouterr().err
    assert "could not write the evidence bundle" in err
    assert "task-review-1" in err


@pytest.mark.parametrize(
    "agents_md",
    [
        None,  # missing AGENTS.md
        "# AGENTS.md\n\n## Tests\n\nNo gate section here.\n",  # missing `## Gates`
    ],
)
def test_l24_missing_gate_source_notes_the_section_unavailable(
    tmp_path: Path, monkeypatch, agents_md
) -> None:
    """A missing file or gate section degrades the section, never the run."""
    _evidence_repo(tmp_path, monkeypatch, agents_md=agents_md)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        allow_incomplete_prereqs=True,
    )

    assert code == 0
    run_id = state.list_runs(_runs_root(tmp_path))[-1].run_id
    bundle = _evidence_path(tmp_path, run_id, "task-review-1").read_text(
        encoding="utf-8"
    )
    gate_section = bundle.split("## Gate commands", 1)[1].split("## Base-branch", 1)[0]
    assert "unavailable" in gate_section
    # The rest of the bundle is still present and usable.
    assert "docs/implementation-results/03-E4.1/03-E4.1-prompt.md" in bundle
    assert "design.md §8.1" in bundle
# ---------------------------------------------------------------------------
# L3.3 — snapshot the prompt at every fix stage (docs/specs/05-run-state.md §9.1)
# ---------------------------------------------------------------------------


def _snapshot_path(repo: Path, run_id: str, stage: str) -> Path:
    return _runs_root(repo) / run_id / "stages" / f"{stage}.prompt.md"


def _committed_paths(repo: Path) -> list[str]:
    """The paths in ``HEAD`` — the run's single reviewed-prompt commit."""
    result = subprocess.run(
        ["git", "show", "--name-only", "--format=", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return [line for line in result.stdout.splitlines() if line.strip()]


def test_l33_every_fix_stage_gets_a_snapshot_in_stage_order(
    tmp_path: Path, monkeypatch
) -> None:
    """A two-fix-stage run leaves both snapshots under ``stages/``, in stage order."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_BOLD, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    names = [name for name, _, _ in seen]
    assert names == [
        "task-prompt",
        "task-review-1",
        "task-review-fixes-1-1",
        "task-review-fixes-1-2",
        "task-review-reconcile-1",
        "task-review-2",
    ]
    run_id = state.list_runs(_runs_root(tmp_path))[-1].run_id
    snapshots = sorted((_runs_root(tmp_path) / run_id / "stages").glob("*.prompt.md"))
    assert [path.name for path in snapshots] == [
        "task-review-fixes-1-1.prompt.md",
        "task-review-fixes-1-2.prompt.md",
    ]


def test_l33_snapshot_is_the_input_to_its_fix_stage(tmp_path: Path, monkeypatch) -> None:
    """snapshot(i) carries earlier fix mutations but not its own (capture-before-run)."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_BOLD, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    run_id = state.list_runs(_runs_root(tmp_path))[-1].run_id
    first = _snapshot_path(tmp_path, run_id, "task-review-fixes-1-1").read_text(
        encoding="utf-8"
    )
    second = _snapshot_path(tmp_path, run_id, "task-review-fixes-1-2").read_text(
        encoding="utf-8"
    )
    # Stage 1-1's input is the authored prompt, before any fix marker.
    assert first == "prompt body\n"
    assert "<!-- fix round 1 -->" not in first
    # Stage 1-2's input is the prompt after stage 1-1's mutation — the fake fixer
    # appends its marker inside the stage, so capture-before-run is observable.
    assert second == "prompt body\n<!-- fix round 1 -->\n"
    # The consecutive-snapshot delta is exactly the immediately preceding stage's change.
    assert second[len(first):] == "<!-- fix round 1 -->\n"


def test_l33_fallback_whole_review_fix_also_gets_a_snapshot(
    tmp_path: Path, monkeypatch
) -> None:
    """The unparseable-review fallback fix is the second snapshot call site (L3.3)."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_UNPARSEABLE, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    assert [name for name, _, _ in seen] == [
        "task-prompt",
        "task-review-1",
        "task-review-fixes-1",
        "task-review-reconcile-1",
        "task-review-2",
    ]
    run_id = state.list_runs(_runs_root(tmp_path))[-1].run_id
    snapshot = _snapshot_path(tmp_path, run_id, "task-review-fixes-1")
    assert snapshot.is_file()
    # Captured before the fallback fix stage's own marker.
    assert snapshot.read_text(encoding="utf-8") == "prompt body\n"


def test_l33_snapshots_are_not_tracked_and_not_committed(
    tmp_path: Path, monkeypatch
) -> None:
    """The snapshots stay run-dir artifacts: untracked, absent from the single commit."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_BOLD, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    run_id = state.list_runs(_runs_root(tmp_path))[-1].run_id
    snapshot = _snapshot_path(tmp_path, run_id, "task-review-fixes-1-1")
    worktree = _task_worktree(tmp_path)
    assert snapshot.is_file()
    assert not snapshot.is_relative_to(worktree)
    # The reviewed-prompt commit is a single, path-scoped commit on the task branch: no
    # snapshot, no per-stage commits. `.prompt.md` never appears in it (the owned prompt
    # is `03-E4.1-prompt.md`, which ends in `-prompt.md`), and since 07-C8.3 the prompt is
    # the only path it owns — the preflight report is committed evidence from its own PR.
    committed = _committed_paths(worktree)
    assert committed == ["docs/implementation-results/03-E4.1/03-E4.1-prompt.md"]
    assert all(not path.endswith(".prompt.md") for path in committed)
    # Snapshots are plain run-directory artifacts, not a new state-schema field.
    state_json = (_runs_root(tmp_path) / run_id / "state.json").read_text(
        encoding="utf-8"
    )
    assert ".prompt.md" not in state_json


def test_l33_snapshot_write_failure_is_warn_only(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A raising snapshot writer must not stop the fix stages or the run (L3.3)."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_BOLD, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    def exploding_writer(**kwargs: object) -> Path:
        raise OSError("read-only run directory")

    monkeypatch.setattr(prompt_workflow, "_write_prompt_snapshot", exploding_writer)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(tmp_path), label=RUN_LABEL, approve_all=True
    )

    assert code == 0
    names = [name for name, _, _ in seen]
    assert "task-review-fixes-1-1" in names
    assert "task-review-fixes-1-2" in names
    assert "task-review-2" in names
    err = capsys.readouterr().err
    assert "could not write the prompt snapshot" in err
    assert "read-only run directory" in err


def test_l33_unreadable_prompt_skips_the_snapshot_with_a_warning(
    tmp_path: Path, capsys
) -> None:
    """A missing prompt file warns and returns ``None`` instead of raising (L3.3)."""
    directory = tmp_path / "run"

    result = prompt_workflow._write_prompt_snapshot(
        stage="task-review-fixes-1-1",
        directory=directory,
        prompt_path=tmp_path / "docs" / "missing-prompt.md",
    )

    assert result is None
    assert not (directory / "stages").exists()
    err = capsys.readouterr().err
    assert "could not read the prompt" in err
    assert "task-review-fixes-1-1" in err


def test_l33_snapshot_writer_copies_the_prompt_verbatim(tmp_path: Path) -> None:
    """The snapshot is the prompt bytes, and the source is not mutated (purity)."""
    prompt = tmp_path / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md"
    prompt.parent.mkdir(parents=True)
    body = "prompt body\n\nsecond line\n"
    prompt.write_text(body, encoding="utf-8")

    destination = prompt_workflow._write_prompt_snapshot(
        stage="task-review-fixes-1-1",
        directory=tmp_path / "run",
        prompt_path=prompt,
    )

    assert destination == (tmp_path / "run" / "stages" / "task-review-fixes-1-1.prompt.md").resolve()
    assert destination.read_text(encoding="utf-8") == body
    # Read-only: the writer never rewrites the source prompt.
    assert prompt.read_text(encoding="utf-8") == body


# ---------------------------------------------------------------------------
# G1.4 — the bundle's cited-specs section shares the preflight's two messages
#        (docs/specs/04-workflows.md §8.1, roadmap-format.md §8.2; docs/specs/08-decisions.md §17 Z76)
# ---------------------------------------------------------------------------


def test_g14_the_bundle_renders_the_same_absent_and_ambiguous_messages(
    tmp_path: Path,
) -> None:
    """One wording per cause, byte-identical across the bundle and the preflight.

    Both readers enumerate through ``_cited_specs``, so the two must not spell the same
    failure differently — the old split (``unavailable — could not locate the file uniquely``
    beside ``could not locate the cited file uniquely``) is what made an absent citation read
    as a duplicate. One fixture carries both causes, on a real git repo, so the bundle's
    section is read from the git-aware enumeration as well.
    """
    entry_line = (
        "- [ ] **E4.1. Both causes** (EXTRACTION.md §3.1, "
        "`docs/specs/Missing Thing.md` §2)"
    )
    _make_control_repo(
        tmp_path,
        files={
            "docs/tasks/03 - Test Phase.md": (
                "# Phase 3: Test Phase\n\n## Epic E4: Defensive Combat\n\n"
                f"{entry_line}\n"
                "  - Done when: the effect is fixed.\n"
            ),
            "docs/archive/EXTRACTION.md": "# A\n\n## 3.1 Section\n\nProse.\n",
            "docs/migration/EXTRACTION.md": "# B\n\n## 3.1 Section\n\nProse.\n",
        },
    )
    repo = TargetRepo.resolve(tmp_path)
    entry = RoadmapTask(
        phase="03",
        epic="E4",
        task="E4.1",
        title="Both causes",
        done=False,
        file="03 - Test Phase.md",
        line=5,
        citations=[],
    )

    absent = f"no such file under the repository root {tmp_path}"
    ambiguous = (
        "ambiguous under the repository root "
        f"{tmp_path}: `docs/archive/EXTRACTION.md`, `docs/migration/EXTRACTION.md`"
    )
    gaps = prompt_workflow._spec_feasibility_gaps(repo, entry, entry_line, "")
    assert gaps == [
        f"EXTRACTION.md → {ambiguous}",
        f"docs/specs/Missing Thing.md → {absent}",
    ]

    bundle = prompt_workflow._render_evidence_bundle(
        stage="task-review-1",
        repo=repo,
        entry=entry,
        entries=[entry],
        rel="docs/implementation-results/03-E4.1/03-E4.1-prompt.md",
        roadmap_dir="docs/tasks",
    )
    section = bundle.split("## Cited spec sections", 1)[1].split(
        "## Prerequisites", 1
    )[0]
    lines = [line for line in section.splitlines() if line.strip()]
    assert lines == [f"- {gap}" for gap in gaps]
