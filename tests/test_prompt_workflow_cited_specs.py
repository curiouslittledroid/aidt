"""Prompt workflow: G1.2/G1.3 cited-spec resolution and its refusals.

Split out of ``tests/test_prompt_workflow.py`` by area in 06-M1.2 (docs/specs/07-quality.md §15,
Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import dataclasses
import random
import re
from pathlib import Path

from aidw import git, state
from aidw.paths import TargetRepo
from aidw.roadmap import RoadmapTask
from aidw.workflows import prompt as prompt_workflow
from aidw.workflows import citations as citation_readers

from prompt_workflow_harness import (
    ROADMAP_FIXTURE,
    RUN_LABEL,
    TASK_REVIEW_CHANGES,
    _blocked_run,
    _break_origin,
    _evidence_repo,
    _explode_create,
    _explode_stage,
    _fake_stages,
    _make_control_repo,
    _only_run,
    _origin_and_clone,
    _patch_prompt_repo,
    _roots,
    _run_git,
    _run_prompt,
    _runs_root,
    _task_worktree,
)


# ---------------------------------------------------------------------------
# G1.2 — refuse before authoring when a cited spec section is unusable
#        (docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z19; roadmap-format.md §§8, 10)
# ---------------------------------------------------------------------------

#: A roadmap whose only citation no fixture heading can satisfy: the committed
#: ``design.md`` carries `## 8.1` and `## 9`, never `## 42.7`.
ROADMAP_MISSING_SPEC = """# Phase 3: Test Phase

## Epic E4: Defensive Combat

- [ ] **E4.1. Implement Total Defense** per Design 42.7..
  - Done when: applyTotalDefense returns the fixed effect.
"""

#: A citation that is present but says nothing: `## 9` is followed only by a deeper
#: subheading title before the next equal-level heading, so its own body holds no prose.
DESIGN_EMPTY_SECTION = """# Design

## 9. Test fixture

### 9.1 A subheading with no prose

## 10. Filled section

Real prose.
"""


def _spec_repo(tmp_path: Path, files: dict[str, str]) -> TargetRepo:
    """A ``TargetRepo`` over plain files (no git), for the pure cited-spec checker."""
    for rel, text in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return TargetRepo(
        root=tmp_path, git_dir=tmp_path / ".git", common_dir=tmp_path / ".git"
    )


def _spec_entry(citations: list[str] | None = None) -> RoadmapTask:
    """The fixture task entry the pure checker is called with."""
    return RoadmapTask(
        phase="03",
        epic="E4",
        task="E4.1",
        title="Implement Total Defense",
        done=False,
        file="03 - Test Phase.md",
        line=4,
        citations=list(citations or []),
    )


def _git_spec_repo(
    tmp_path: Path,
    tracked: dict[str, str],
    ignored: dict[str, str] | None = None,
) -> TargetRepo:
    """A git-backed ``TargetRepo``: ``tracked`` committed, ``ignored`` written but ignored.

    G1.4 requirement 4 enumerates what *git keeps*, so the gitignored-duplicate case cannot
    be proved on :func:`_spec_repo`'s plain files — that helper's repo has no git directory
    and exercises the non-git walk instead, which is the other half of the same rule. The
    ignore rule is a committed ``.gitignore`` naming ``cache/``, and the cache copy is
    written *after* the commit so it can only ever be an ignored untracked file. The
    identity comes from ``tests/conftest.py``'s session environment (AGENTS.md: no per-repo
    ``git config``), and the default branch is harmless — nothing here pushes or checks out.
    """
    _run_git(["init", "-q"], tmp_path)
    (tmp_path / ".gitignore").write_text("cache/\n", encoding="utf-8")
    for rel, text in tracked.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _run_git(["add", "."], tmp_path)
    _run_git(["commit", "-qm", "fixture"], tmp_path)
    for rel, text in (ignored or {}).items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return TargetRepo(
        root=tmp_path, git_dir=tmp_path / ".git", common_dir=tmp_path / ".git"
    )


def _spec_gaps(
    repo: TargetRepo,
    *,
    citations: list[str] | None = None,
    task_line: str = "",
    done_block: str = "",
    specs_dir: str | None = None,
) -> list[str]:
    return citation_readers._spec_feasibility_gaps(
        repo, _spec_entry(citations), task_line, done_block, specs_dir=specs_dir
    )


def _tree_snapshot(root: Path) -> dict[str, bytes]:
    """Every file under ``root`` and its bytes: the purity check's before/after image."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def test_g12_missing_design_md_is_a_gap_and_a_present_section_is_not(
    tmp_path: Path,
) -> None:
    """One gap per problem: the cited file, then the mirror where the section exists."""
    repo = _spec_repo(tmp_path, {})

    assert _spec_gaps(repo, citations=["Design 8.1"]) == [
        "Design 8.1 → design.md: file not found"
    ]

    # The same citation against a present, non-empty section is no gap at all.
    (tmp_path / "design.md").write_text(
        "# Design\n\n## 8.1 Cited sections\n\nThe evidence channel.\n", encoding="utf-8"
    )
    assert _spec_gaps(repo, citations=["Design 8.1"]) == []


def test_g12_a_citation_no_heading_carries_is_a_gap(tmp_path: Path) -> None:
    """A `Design N` whose section is absent names the citation and the missing heading."""
    repo = _spec_repo(
        tmp_path, {"design.md": "# Design\n\n## 9. Test fixture\n\nProse.\n"}
    )

    assert _spec_gaps(repo, citations=["Design 8.1"]) == [
        "Design 8.1 → design.md: no heading numbered §8.1"
    ]


def test_g12_a_heading_with_no_prose_is_an_empty_section(tmp_path: Path) -> None:
    """A heading whose body is only blanks and deeper subheading titles is empty."""
    repo = _spec_repo(tmp_path, {"design.md": DESIGN_EMPTY_SECTION})

    assert _spec_gaps(repo, citations=["Design 9"]) == [
        "Design 9 → design.md: §9 is empty"
    ]
    # The rule is level-independent: the prose-free `### 9.1` is an empty section too,
    # while the next equal-level heading with prose is not.
    assert _spec_gaps(repo, citations=["Design 9.1"]) == [
        "Design 9.1 → design.md: §9.1 is empty"
    ]
    assert _spec_gaps(repo, citations=["Design 10"]) == []

    # A deeper subheading carrying prose is content inside its parent (the body is what
    # lies before the next equal-or-higher heading), so the parent is not empty.
    (tmp_path / "design.md").write_text(
        "# Design\n\n## 9. Test fixture\n\n### 9.1 Subsection\n\nProse.\n",
        encoding="utf-8",
    )
    assert _spec_gaps(repo, citations=["Design 9"]) == []


def test_g12_zero_padded_citations_match_canonically(tmp_path: Path) -> None:
    """`Design 09` matches `## 9` (and `Design 9` matches `## 09`), never exact strings."""
    repo = _spec_repo(
        tmp_path, {"design.md": "# Design\n\n## 9. Test fixture\n\nProse.\n"}
    )
    assert _spec_gaps(repo, citations=["Design 09"]) == []
    assert _spec_gaps(repo, citations=["Design 9"]) == []

    repo = _spec_repo(
        tmp_path, {"design.md": "# Design\n\n## 09. Test fixture\n\nProse.\n"}
    )
    assert _spec_gaps(repo, citations=["Design 9"]) == []
    assert _spec_gaps(repo, citations=["Design 09"]) == []


def test_g12_hash_prefix_without_heading_space_is_section_body(
    tmp_path: Path,
) -> None:
    """Only Markdown ATX headings delimit a section; ``#text`` remains body prose."""
    repo = _spec_repo(
        tmp_path,
        {"design.md": "# Design\n\n## 9. Test fixture\n\n#not a heading\n"},
    )

    assert _spec_gaps(repo, citations=["Design 9"]) == []


def test_g12_a_doc_token_that_cannot_be_located_uniquely_is_a_gap(
    tmp_path: Path,
) -> None:
    """`_locate_doc`'s ambiguity is a named gap, never a crash or a guess."""
    repo = _spec_repo(
        tmp_path,
        {
            "a/EXTRACTION.md": "# A\n\n## 3.1 Section\n\nProse.\n",
            "b/EXTRACTION.md": "# B\n\n## 3.1 Section\n\nProse.\n",
        },
    )
    assert _spec_gaps(repo, task_line="(EXTRACTION.md §3.1)") == [
        "EXTRACTION.md → ambiguous under the repository root "
        f"{tmp_path}: `a/EXTRACTION.md`, `b/EXTRACTION.md`"
    ]

    # A uniquely locatable bare ref asks only that the file locate: no section needed.
    (tmp_path / "b" / "EXTRACTION.md").unlink()
    assert _spec_gaps(repo, task_line="(EXTRACTION.md §3.1)") == []
    assert _spec_gaps(repo, task_line="(EXTRACTION.md)") == []

    # The other cause is a distinct message (G1.4): absent names the root searched.
    (tmp_path / "a" / "EXTRACTION.md").unlink()
    assert _spec_gaps(repo, task_line="(EXTRACTION.md)") == [
        f"EXTRACTION.md → no such file under the repository root {tmp_path}"
    ]


def test_g12_a_doc_section_no_heading_carries_is_a_gap(tmp_path: Path) -> None:
    """A `§N` after a located `<NAME>.md` must name a heading that exists."""
    repo = _spec_repo(
        tmp_path,
        {"docs/migration/EXTRACTION.md": "# Extraction\n\n## 4.9 Other\n\nProse.\n"},
    )

    assert _spec_gaps(repo, task_line="(EXTRACTION.md §3.9)") == [
        "EXTRACTION.md → docs/migration/EXTRACTION.md: no heading numbered §3.9"
    ]


def test_g12_a_decision_id_resolves_to_the_heading_that_names_it(
    tmp_path: Path,
) -> None:
    """`D16` → the section its heading names; unresolvable or empty targets are gaps."""
    repo = _spec_repo(
        tmp_path,
        {
            "docs/migration/EXTRACTION.md": (
                "# Extraction\n\n## 3.8 Task-prompt format (D16)\n\nProse.\n"
            )
        },
    )
    assert _spec_gaps(repo, task_line="**E4.1. Title** (EXTRACTION.md D16)") == []

    repo = _spec_repo(
        tmp_path,
        {"docs/migration/EXTRACTION.md": "# Extraction\n\n## 3.8 Other\n\nProse.\n"},
    )
    assert _spec_gaps(repo, task_line="(EXTRACTION.md D16)") == [
        "EXTRACTION.md → docs/migration/EXTRACTION.md: no numbered heading names `D16`"
    ]

    # Resolved, but its section documents nothing: the same empty-section rule applies.
    repo = _spec_repo(
        tmp_path,
        {
            "docs/migration/EXTRACTION.md": (
                "# Extraction\n\n## 3.8 Roadmap (D16)\n\n### 3.8.1 deeper\n"
            )
        },
    )
    assert _spec_gaps(repo, task_line="(EXTRACTION.md D16)") == [
        "EXTRACTION.md → docs/migration/EXTRACTION.md: §3.8 is empty"
    ]


def test_g12_a_located_but_unreadable_cited_file_fails_closed(
    tmp_path: Path, monkeypatch
) -> None:
    """An unreadable file cannot prove a section exists, so it is a gap, never a pass."""
    repo = _spec_repo(
        tmp_path, {"design.md": "# Design\n\n## 9. Test fixture\n\nProse.\n"}
    )
    real_read_text = Path.read_text

    def failing_read_text(self: Path, *args, **kwargs):
        if self.name == "design.md":
            raise OSError("injected unreadable file")
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", failing_read_text)

    assert _spec_gaps(repo, citations=["Design 9"]) == [
        "Design 9 → design.md: could not read the file"
    ]


def test_g12_gaps_follow_citation_order_and_deduplicate_doc_tokens(
    tmp_path: Path,
) -> None:
    """Both channels are enumerated in citation order; a repeated token is reported once."""
    repo = _spec_repo(
        tmp_path,
        {
            "design.md": "# Design\n\n## 9. Test fixture\n\nProse.\n",
            "docs/migration/EXTRACTION.md": "# Extraction\n\n## 4.9 Other\n\nProse.\n",
        },
    )

    assert _spec_gaps(
        repo,
        citations=["Design 8.1", "Design 9"],
        task_line="(Design 8.1, Design 9, EXTRACTION.md §3.9, EXTRACTION.md §3.9)",
    ) == [
        "Design 8.1 → design.md: no heading numbered §8.1",
        "EXTRACTION.md → docs/migration/EXTRACTION.md: no heading numbered §3.9",
    ]


def test_g12_spec_gap_checker_is_pure(tmp_path: Path) -> None:
    """No input mutation, no write, and the same answer twice (the check is deterministic)."""
    repo = _spec_repo(
        tmp_path,
        {
            "design.md": "# Design\n\n## 9. Test fixture\n\nProse.\n",
            "docs/migration/EXTRACTION.md": "# Extraction\n\n## 4.9 Other\n\nProse.\n",
        },
    )
    entry = _spec_entry(["Design 8.1", "Design 9"])
    task_line = "(Design 8.1, EXTRACTION.md §3.9)"
    before_entry = dataclasses.replace(entry, citations=list(entry.citations))
    before_tree = _tree_snapshot(tmp_path)

    first = citation_readers._spec_feasibility_gaps(repo, entry, task_line, "")
    second = citation_readers._spec_feasibility_gaps(repo, entry, task_line, "")

    assert first == second
    assert first == [
        "Design 8.1 → design.md: no heading numbered §8.1",
        "EXTRACTION.md → docs/migration/EXTRACTION.md: no heading numbered §3.9",
    ]
    assert entry == before_entry
    assert _tree_snapshot(tmp_path) == before_tree


def test_g12_shared_citation_enumeration_preserves_rendering_and_deduplication(
    tmp_path: Path,
) -> None:
    """The checker and evidence bundle see the same refs without normalising their display."""
    repo = _spec_repo(
        tmp_path,
        {
            "design.md": "# Design\n\n## 9. Test fixture\n\nDesign prose.\n",
            "docs/migration/EXTRACTION.md": (
                "# Extraction\n\n### 3.8 Contract (D16)\n\nDoc prose.\n"
            ),
        },
    )
    entry = _spec_entry(["Design 09"])
    task_line = "(design.md, EXTRACTION.md §03.8, EXTRACTION.md §03.8)"

    rendered = prompt_workflow._render_cited_specs(repo, entry, task_line, "")

    # The bare design.md token is skipped and the repeated document token is rendered once;
    # cited numbers remain verbatim in the evidence bundle even though the checker compares
    # them canonically against the unpadded headings.
    assert rendered.splitlines() == [
        "- Design 09 → design.md §09",
        "- EXTRACTION.md → docs/migration/EXTRACTION.md §03.8",
    ]
    assert citation_readers._spec_feasibility_gaps(repo, entry, task_line, "") == []


def test_g12_missing_cited_section_refuses_exit_3_before_any_side_effect(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Exit 3 names the citation and its gap, and no fetch/run/branch/prompt ever happens."""
    _origin, clone = _origin_and_clone(tmp_path, roadmap=ROADMAP_MISSING_SPEC)
    _break_origin(clone)
    fetch_calls: list[tuple] = []

    def spy_fetch(*args, **kwargs):
        fetch_calls.append(args)
        return False, "boom"

    monkeypatch.setattr(git, "fetch", spy_fetch)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(clone), label=RUN_LABEL
    )

    assert code == 3
    err = capsys.readouterr().err
    assert "Design 42.7" in err
    assert "no heading numbered §42.7" in err
    # Cheap-failure order: the local check precedes the network fetch, branch and run state.
    assert fetch_calls == []
    assert state.list_runs(_runs_root(clone)) == []
    assert git.worktree_for_branch(clone, "03-E4.1") is None
    assert git.rev_parse(clone, "refs/heads/03-E4.1") is None
    assert not (clone / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md").exists()
    assert not _task_worktree(clone).exists()


def test_g12_empty_cited_section_refuses_exit_3(tmp_path: Path, monkeypatch, capsys) -> None:
    """A present-but-empty section is a gap, not a pass by citation count."""
    _make_control_repo(
        tmp_path,
        files={
            "docs/tasks/03 - Test Phase.md": ROADMAP_FIXTURE,
            "design.md": DESIGN_EMPTY_SECTION,
        },
    )
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = _run_prompt(tmp_path)

    assert code == 3
    err = capsys.readouterr().err
    assert "Design 09" in err and "§09 is empty" in err
    assert state.list_runs(_runs_root(tmp_path)) == []


def test_g12_incomplete_predecessor_wins_over_spec_gap(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """L1.2 remains the first authority when both local preflights would refuse."""
    roadmap = """# Phase 3: Test Phase

## Epic E4: Defensive Combat

- [ ] **E4.0. Earlier task** per Design 41.1..
  - Done when: the earlier task is complete.
- [ ] **E4.1. Target task** per Design 42.7..
  - Done when: the target task is complete.
"""
    _origin, clone = _origin_and_clone(tmp_path, roadmap=roadmap)
    _break_origin(clone)
    fetch_calls: list[tuple] = []
    monkeypatch.setattr(git, "fetch", lambda *args, **kwargs: fetch_calls.append(args))

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(clone), label=RUN_LABEL
    )

    assert code == 4
    err = capsys.readouterr().err
    assert "earlier tasks in the same file are incomplete" in err
    assert "Design 42.7" not in err
    assert fetch_calls == []
    assert state.list_runs(_runs_root(clone)) == []


def test_g12_all_cited_sections_present_and_non_empty_proceeds_to_the_author(
    tmp_path: Path, monkeypatch
) -> None:
    """Both channels resolve against content, so the run reaches P1 — no Pi is invoked."""
    _evidence_repo(tmp_path, monkeypatch)  # cites Design 8.1 and EXTRACTION.md D16
    seen, fake = _fake_stages("## Verdict\n\n**Approve**\n", approve_review=1)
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
    assert seen[0][0] == "task-prompt"


def test_g12_dry_run_reports_the_gaps_and_still_plans(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """`--dry-run` notes every gap, plans normally and writes nothing (no early return)."""
    _patch_prompt_repo(tmp_path, monkeypatch, roadmap=ROADMAP_MISSING_SPEC)

    code = _run_prompt(tmp_path, dry_run=True)

    assert code == 0
    out = capsys.readouterr().out
    assert "[dry-run] cited spec sections for `E4.1` have problems" in out
    assert "Design 42.7 → design.md: no heading numbered §42.7" in out
    # The normal plan still prints: the note is beside the plan, not a return at the split.
    assert "branch-setup (planned): worktree add -b 03-E4.1" in out
    assert "stage:  task-prompt" in out
    assert "dry-run complete; Pi not invoked" in out
    # 10-OB1.2: a plan creates no run record (W1.2/Z14), so it gains no `status:` line —
    # there is no state to classify and nothing was written.
    assert "status:" not in out
    assert not _runs_root(tmp_path).exists()
    assert not _task_worktree(tmp_path).exists()
    assert not (tmp_path / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md").exists()


def test_g12_dry_run_reports_no_problems_when_citations_resolve(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The mirror note: a resolvable citation says so instead of naming a gap."""
    _patch_prompt_repo(tmp_path, monkeypatch)

    code = _run_prompt(tmp_path, dry_run=True)

    assert code == 0
    out = capsys.readouterr().out
    assert "[dry-run] no cited-spec-section problems for `E4.1`." in out
    assert "Design 09" not in out


def test_g12_takeover_does_not_repeat_the_cited_spec_check(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The refusal is run-scoped: a `--resume` continues even though the spec is now gone."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen1, fake1 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=None)
    blocked = _blocked_run(tmp_path, monkeypatch, fake1)

    # Make the citation genuinely dangling *and keep the control tree clean*, so a
    # re-run check would refuse and only the takeover guard can let this resume through.
    _run_git(["rm", "-q", "design.md"], tmp_path)
    _run_git(["commit", "-qm", "drop the cited spec"], tmp_path)
    assert git.is_clean(tmp_path) is True
    target = _roots(tmp_path)["repo"]
    assert citation_readers._spec_feasibility_gaps(
        target, _spec_entry(["Design 09"]), "", ""
    ) == ["Design 09 → design.md: file not found"]

    _seen2, fake2 = _fake_stages(TASK_REVIEW_CHANGES, approve_review=4)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake2)
    monkeypatch.setattr(prompt_workflow, "create_run", _explode_create)

    code = _run_prompt(tmp_path, resume=True, approve_all=True)

    assert code == 0
    err = capsys.readouterr().err
    assert "refusing: cannot author" not in err
    assert _only_run(tmp_path).run_id == blocked.run_id


#: Pinned seed and run count (AGENTS.md "Tests": pytest only, no ``hypothesis``, so a
#: reproducible sample is the generator and there is no shrinking).
SPEC_GAP_PROPERTY_SEED = 5187
SPEC_GAP_PROPERTY_RUNS = 24


def _gap_reason(gap: str) -> str:
    """A gap's reason with its cited section number normalised, for padding comparisons."""
    return re.sub(r"§[\d.]+", "§N", gap.split(" → ", 1)[1])


def _padded_number(rng: random.Random, number: str) -> str:
    """The same dotted number with random leading zeros on one of its parts."""
    parts = number.split(".")
    index = rng.randrange(len(parts))
    return ".".join(
        "0" * rng.randint(1, 2) + part if position == index else part
        for position, part in enumerate(parts)
    )


def test_g12_cited_spec_gap_property(tmp_path: Path) -> None:
    """Seeded property run (seed/runs pinned above): padding never changes a verdict.

    For each sampled fixture the check reports a gap exactly when a cited reference is
    absent, unlocatable or empty — never because a citation is zero-padded (`Design 01` and
    `Design 1` name one section), and never for a bare `<NAME>.md` whose file locates. The
    check is also pinned as pure and deterministic: repeating it returns an equal list and
    leaves the sampled tree byte-identical.
    """
    rng = random.Random(SPEC_GAP_PROPERTY_SEED)

    for case in range(SPEC_GAP_PROPERTY_RUNS):
        case_root = tmp_path / f"case-{case}"
        case_root.mkdir(parents=True)

        empty_design = rng.random() < 0.5
        design_body = (
            "### 1.99 A deeper heading with no prose\n"
            if empty_design
            else "Prose that makes the section non-empty.\n"
        )
        doc_present = rng.random() < 0.8
        empty_doc = rng.random() < 0.5
        doc_body = (
            "#### 3.4.1 A deeper heading with no prose\n"
            if empty_doc
            else "The roadmap contract.\n"
        )
        files = {"design.md": f"# Design\n\n## 1. Cited section\n\n{design_body}"}
        if doc_present:
            files["notes/SPEC.md"] = (
                f"# Spec\n\n### 3.4 Roadmap contract (D16)\n\n{doc_body}"
            )
        if doc_present and rng.random() < 0.5:
            # A second copy makes the token ambiguous even though it is present.
            files["other/SPEC.md"] = "# Spec\n\n### 3.4 Roadmap contract (D16)\n\nProse.\n"
        repo = _spec_repo(case_root, files)

        design_citation = f"Design {_padded_number(rng, '1')}"
        doc_mode = rng.choice(("section", "decision", "bare"))
        doc_section = _padded_number(rng, "3.4")
        doc_ref = {
            "section": f"SPEC.md §{doc_section}",
            "decision": "SPEC.md D16",
            "bare": "SPEC.md",
        }[doc_mode]
        ambiguous = "other/SPEC.md" in files

        expected: list[str] = []
        if empty_design:
            # The gap names the citation verbatim, so a zero-padded `Design 01` reads `§01`.
            expected.append(
                f"{design_citation} → design.md: §{design_citation.split()[-1]} is empty"
            )
        if not doc_present:
            # G1.4 split the old single string: absent and ambiguous are distinct causes.
            expected.append(
                f"SPEC.md → no such file under the repository root {case_root}"
            )
        elif ambiguous:
            expected.append(
                "SPEC.md → ambiguous under the repository root "
                f"{case_root}: `notes/SPEC.md`, `other/SPEC.md`"
            )
        elif doc_mode != "bare" and empty_doc:
            expected.append(f"SPEC.md → notes/SPEC.md: §{doc_section} is empty")

        entry = _spec_entry([design_citation])
        task_line = f"(Design {design_citation.split()[-1]}, {doc_ref})"
        before = _tree_snapshot(case_root)
        gaps = citation_readers._spec_feasibility_gaps(repo, entry, task_line, "")
        assert gaps == expected
        # The unpadded spelling of the same citations reaches the same verdicts; only the
        # citation label differs, which is what the gaps name (padding is never a cause).
        unpadded_doc_ref = {
            "section": "SPEC.md §3.4",
            "decision": "SPEC.md D16",
            "bare": "SPEC.md",
        }[doc_mode]
        unpadded = citation_readers._spec_feasibility_gaps(
            repo, _spec_entry(["Design 1"]), f"(Design 1, {unpadded_doc_ref})", ""
        )
        assert [_gap_reason(gap) for gap in unpadded] == [
            _gap_reason(gap) for gap in gaps
        ]
        # Pure and deterministic: same answer, no write, no input mutation.
        assert citation_readers._spec_feasibility_gaps(repo, entry, task_line, "") == gaps
        assert _tree_snapshot(case_root) == before
        assert entry.citations == [design_citation]


# ---------------------------------------------------------------------------
# G1.3 — resolve `Design N` citations against a repo-declared spec directory
#        (docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z22; roadmap-format.md §8.1; docs/specs/target-repo-config.md)
# ---------------------------------------------------------------------------

#: A synthetic spec directory: the zero-padding pair (`Design 04` ⇒ `Design 4 - …`), a
#: sub-numbered document a parent citation must not match (`Design 20.1`), an ambiguous
#: pair (`Design 7` twice), and two files a doctor-local `Design *.md` glob would wrongly
#: accept (no `Design <number> - ` prefix).
SPECS_MODE_FILES = {
    "docs/specs/Design 4 - Story Manager.md": (
        "# Story Manager\n\n## 5.3 Sub-part\n\nProse.\n"
    ),
    "docs/specs/Design 20.1 - Condition Language.md": (
        "# Condition Language\n\n## 2. Effect\n\nProse.\n"
    ),
    "docs/specs/Design 7 - Alpha.md": "# Alpha\n\n## 1. One\n\nProse.\n",
    "docs/specs/Design 7 - Beta.md": "# Beta\n\n## 1. One\n\nProse.\n",
    "docs/specs/notes.md": "Notes, not a numbered spec document.\n",
    "docs/specs/Design draft.md": "A draft whose number is a word.\n",
}


def test_g13_specs_mode_resolves_a_document_by_its_canonical_number(
    tmp_path: Path,
) -> None:
    """`Design 04` ⇒ `Design 4 - …`; `Design 20` never matches `Design 20.1 - …`."""
    repo = _spec_repo(tmp_path, dict(SPECS_MODE_FILES))

    # Zero padding is not a different document (the filename comparator is canonical).
    assert _spec_gaps(repo, citations=["Design 04"], specs_dir="docs/specs") == []
    assert _spec_gaps(repo, citations=["Design 4"], specs_dir="docs/specs") == []
    # A parent number is not a prefix match on a sub-numbered filename.
    assert _spec_gaps(repo, citations=["Design 20"], specs_dir="docs/specs") == [
        "Design 20 → docs/specs: no spec document numbered 20"
    ]
    assert _spec_gaps(repo, citations=["Design 20.1"], specs_dir="docs/specs") == []
    # A citation nothing carries names the resolved directory and the reason.
    assert _spec_gaps(repo, citations=["Design 99"], specs_dir="docs/specs") == [
        "Design 99 → docs/specs: no spec document numbered 99"
    ]


def test_g13_ambiguous_spec_documents_are_a_gap_naming_every_candidate(
    tmp_path: Path,
) -> None:
    """Two candidates is no more resolvable than zero, and neither falls back to root."""
    repo = _spec_repo(tmp_path, dict(SPECS_MODE_FILES))

    assert _spec_gaps(repo, citations=["Design 7"], specs_dir="docs/specs") == [
        "Design 7 → docs/specs: 2 spec documents numbered 7: "
        "Design 7 - Alpha.md, Design 7 - Beta.md"
    ]


def test_g13_the_spec_scan_is_flat_and_never_recurses(tmp_path: Path) -> None:
    """A nested numbered document is not one of the directory's own documents."""
    repo = _spec_repo(
        tmp_path,
        {
            "docs/specs/nested/Design 8 - Nested.md": "# Nested\n\nProse.\n",
            "docs/specs/Design draft.md": "Not numbered.\n",
        },
    )

    assert _spec_gaps(repo, citations=["Design 8"], specs_dir="docs/specs") == [
        "Design 8 → docs/specs: no spec document numbered 8"
    ]


def test_g13_unset_specs_dir_keeps_the_root_design_md_channel(tmp_path: Path) -> None:
    """Unset is byte-identical: root `design.md`, the citation's own number as the section.

    The same citation checked in specs mode names the spec document instead, so this pair
    proves the two modes read different files rather than one falling back to the other.
    """
    repo = _spec_repo(
        tmp_path,
        {
            "design.md": "# Design\n\n## 9. Test fixture\n\nRoot prose.\n",
            "docs/specs/Design 9 - Other.md": "# Other\n\n## 1. Other\n\nOther prose.\n",
        },
    )

    assert _spec_gaps(repo, citations=["Design 9"]) == []
    # In specs mode the `§9` in the citation's window is checked inside that document;
    # unset mode ignores the window and checks the citation's own number in design.md.
    assert _spec_gaps(
        repo,
        citations=["Design 9"],
        task_line="(Design 9 §9)",
        specs_dir="docs/specs",
    ) == [
        "Design 9 → docs/specs/Design 9 - Other.md: no heading numbered §9"
    ]
    assert _spec_gaps(repo, citations=["Design 9"], task_line="(Design 9 §9)") == []
    # The rendering of the unset channel is unchanged (verbatim cited number).
    assert (
        prompt_workflow._render_cited_specs(repo, _spec_entry(["Design 09"]), "", "")
        == "- Design 09 → design.md §09"
    )


def test_g13_citation_windows_enumerate_every_section_and_dedupe_pairs(
    tmp_path: Path,
) -> None:
    """`§5.3` and `§5` are distinct pairs; the same pair cited twice is checked once."""
    repo = _spec_repo(
        tmp_path,
        {
            "docs/specs/Design 11 - Foo.md": "# Foo\n\n## 5.3 Sub-part\n\nProse.\n",
            "docs/migration/EXTRACTION.md": "# Extraction\n\n## 3.1 Section\n\nProse.\n",
        },
    )

    # Both `§` tokens in the Design citation's window are checked.
    assert _spec_gaps(
        repo,
        citations=["Design 11"],
        task_line="(Design 11 §5.3 and §5, EXTRACTION.md §3.1)",
        specs_dir="docs/specs",
    ) == ["Design 11 → docs/specs/Design 11 - Foo.md: no heading numbered §5"]

    # `Design 11` and `Design 011` resolve to one document and one section: one pair,
    # so one enumerated reference — dedupe is on the pair, never on the token spelling.
    entry = _spec_entry(["Design 11", "Design 011"])
    cited = citation_readers._cited_specs(
        repo,
        entry,
        "(Design 11 §5.3, Design 011 §5.3)",
        "",
        specs_dir="docs/specs",
    )
    assert [
        (item.relative, item.section, item.path is not None) for item in cited
    ] == [("docs/specs/Design 11 - Foo.md", "5.3", True)]


def test_g13_a_section_after_a_design_token_belongs_to_that_citation(
    tmp_path: Path,
) -> None:
    """One merged token scan: the `§` before the next `.md` token is Design's window."""
    repo = _spec_repo(
        tmp_path,
        {
            "docs/specs/Design 11 - Foo.md": "# Foo\n\n## 2. Intro\n\nProse.\n",
            "docs/migration/EXTRACTION.md": (
                "# Extraction\n\n## 5.3 Leaked\n\nProse.\n\n## 3.1 Real\n\nProse.\n"
            ),
        },
    )

    assert _spec_gaps(
        repo,
        citations=["Design 11"],
        task_line="(Design 11 §5.3, EXTRACTION.md §3.1)",
        specs_dir="docs/specs",
    ) == ["Design 11 → docs/specs/Design 11 - Foo.md: no heading numbered §5.3"]


def test_g13_repeated_same_design_token_uses_each_token_window(
    tmp_path: Path,
) -> None:
    """Repeated tokens are distinct windows, but the same pair is checked only once.

    The roadmap parser's ``citations`` list is a set-like summary, so this deliberately
    keeps one ``Design 11`` citation while the source line repeats that token with a second
    section. The merged token scan must not use only the first occurrence's window.
    """
    repo = _spec_repo(
        tmp_path,
        {
            "docs/specs/Design 11 - Foo.md": (
                "# Foo\n\n## 5.3 Sub-part\n\nProse.\n"
            ),
        },
    )

    assert _spec_gaps(
        repo,
        citations=["Design 11"],
        task_line="(Design 11 §5.3; Design 11 §5)",
        specs_dir="docs/specs",
    ) == ["Design 11 → docs/specs/Design 11 - Foo.md: no heading numbered §5"]


def test_g13_a_bare_occurrence_keeps_its_document_claim_beside_a_sectioned_one(
    tmp_path: Path,
) -> None:
    """Per-occurrence claims: the bare token still asks for content, the other for §5.3.

    ``(Design 11; Design 11 §5.3)`` is one de-duplicated citation, two tokens and two
    windows, so neither claim may swallow the other: the bare occurrence checks the
    document, the sectioned one checks its heading, and the two gaps name different
    defects (roadmap-format.md §8.1, "the section comes from a `§M` token inside that
    citation's own window").
    """
    repo = _spec_repo(
        tmp_path,
        {"docs/specs/Design 11 - Foo.md": "# Foo\n\n## 5.3 Sub-part\n"},
    )

    assert _spec_gaps(
        repo,
        citations=["Design 11"],
        task_line="(Design 11; Design 11 §5.3)",
        specs_dir="docs/specs",
    ) == [
        "Design 11 → docs/specs/Design 11 - Foo.md: the document is empty",
        "Design 11 → docs/specs/Design 11 - Foo.md: §5.3 is empty",
    ]


def test_g13_a_trailing_capital_letter_checks_only_its_parent_section(
    tmp_path: Path,
) -> None:
    """`§5.3A` is a sub-part label: `5.3` is checked, never a lettered-form gap."""
    repo = _spec_repo(
        tmp_path,
        {"docs/specs/Design 5 - Foo.md": "# Foo\n\n## 5.3 Sub-part\n\nProse.\n"},
    )

    assert (
        _spec_gaps(
            repo,
            citations=["Design 5"],
            task_line="(Design 5 §5.3A)",
            specs_dir="docs/specs",
        )
        == []
    )
    # The rule is the regex's: extending `_SECTION_RE` to capture the letter would make
    # `group(1)` `5.3A`, which this pin rejects (and `_canonical_number` would choke on).
    assert prompt_workflow._SECTION_RE.search("§5.3A").group(1) == "5.3"


def test_g13_a_bare_citation_checks_the_document_not_a_heading_inside_it(
    tmp_path: Path,
) -> None:
    """A bare `Design N` is a document-level claim: exists and is non-empty."""
    repo = _spec_repo(
        tmp_path,
        {
            # No `## 20` heading anywhere: the document *is* `20`, so this is no gap.
            "docs/specs/Design 20 - Story.md": "# Story\n\nProse, no numbered heading.\n",
            "docs/specs/Design 21 - Empty.md": "",
            "docs/specs/Design 22 - Headings.md": (
                "# Design 22\n\n## 1. One\n\n### 1.1 Two\n"
            ),
        },
    )

    assert _spec_gaps(repo, citations=["Design 20"], specs_dir="docs/specs") == []
    assert _spec_gaps(repo, citations=["Design 21"], specs_dir="docs/specs") == [
        "Design 21 → docs/specs/Design 21 - Empty.md: the document is empty"
    ]
    assert _spec_gaps(repo, citations=["Design 22"], specs_dir="docs/specs") == [
        "Design 22 → docs/specs/Design 22 - Headings.md: the document is empty"
    ]


def test_g13_specs_mode_checker_is_pure_and_deterministic(tmp_path: Path) -> None:
    """No input mutation, no write, and the same answer twice."""
    repo = _spec_repo(tmp_path, dict(SPECS_MODE_FILES))
    entry = _spec_entry(["Design 20", "Design 7"])
    before_entry = dataclasses.replace(entry, citations=list(entry.citations))
    before_tree = _tree_snapshot(tmp_path)

    first = citation_readers._spec_feasibility_gaps(
        repo, entry, "", "", specs_dir="docs/specs"
    )
    second = citation_readers._spec_feasibility_gaps(
        repo, entry, "", "", specs_dir="docs/specs"
    )

    assert first == second
    assert first == [
        "Design 20 → docs/specs: no spec document numbered 20",
        "Design 7 → docs/specs: 2 spec documents numbered 7: "
        "Design 7 - Alpha.md, Design 7 - Beta.md",
    ]
    assert entry == before_entry
    assert _tree_snapshot(tmp_path) == before_tree


#: Pinned seed and run count for the resolver property sweep (AGENTS.md "Tests": pytest
#: only, no ``hypothesis``, so a reproducible sample is the generator and no shrinking).
SPEC_DOCUMENT_PROPERTY_SEED = 6131
SPEC_DOCUMENT_PROPERTY_RUNS = 32


def test_g13_spec_document_resolution_property(tmp_path: Path) -> None:
    """Seeded property run (seed/runs pinned above): only one canonical candidate resolves.

    For each sampled directory the flat resolver returns exactly the files whose filename
    number is canonically equal to the citation's, in sorted order — so zero padding is
    never a difference, a parent number never matches a sub-number, a non-conforming
    filename and a nested document never count, and the preflight's gap appears exactly
    when the candidate count is not one and names the directory and the reason.
    """
    rng = random.Random(SPEC_DOCUMENT_PROPERTY_SEED)
    numbers = ("1", "1.1", "2", "04", "4", "20", "20.1", "007")

    for case in range(SPEC_DOCUMENT_PROPERTY_RUNS):
        case_root = tmp_path / f"case-{case}"
        specs = case_root / "docs" / "specs"
        specs.mkdir(parents=True)
        chosen = [rng.choice(numbers) for _ in range(rng.randint(0, 4))]
        for index, number in enumerate(chosen):
            (specs / f"Design {number} - Doc {index}.md").write_text(
                "# Doc\n\nProse.\n", encoding="utf-8"
            )
        (specs / "notes.md").write_text("Notes.\n", encoding="utf-8")
        (specs / "Design draft.md").write_text("Draft.\n", encoding="utf-8")
        nested = specs / "nested"
        nested.mkdir()
        (nested / "Design 99 - Nested.md").write_text("# Nested\n", encoding="utf-8")

        citation_number = rng.choice([*numbers, "3", "99"])
        canonical = prompt_workflow._canonical_number(citation_number)
        expected = sorted(
            f"Design {number} - Doc {index}.md"
            for index, number in enumerate(chosen)
            if prompt_workflow._canonical_number(number) == canonical
        )
        assert [
            path.name
            for path in prompt_workflow._spec_document_matches(specs, citation_number)
        ] == expected

        repo = TargetRepo(
            root=case_root,
            git_dir=case_root / ".git",
            common_dir=case_root / ".git",
        )
        before = _tree_snapshot(case_root)
        gaps = citation_readers._spec_feasibility_gaps(
            repo,
            _spec_entry([f"Design {citation_number}"]),
            "",
            "",
            specs_dir="docs/specs",
        )
        if len(expected) == 1:
            assert gaps == []
        else:
            assert len(gaps) == 1
            assert gaps[0].startswith(f"Design {citation_number} → docs/specs: ")
            if expected:
                assert gaps[0].endswith(": " + ", ".join(expected))
            else:
                assert gaps[0].endswith(
                    f": no spec document numbered {citation_number}"
                )
        # Pure and deterministic: same answer, no write, no input mutation.
        assert (
            citation_readers._spec_feasibility_gaps(
                repo,
                _spec_entry([f"Design {citation_number}"]),
                "",
                "",
                specs_dir="docs/specs",
            )
            == gaps
        )
        assert _tree_snapshot(case_root) == before


def test_g13_evidence_bundle_renders_the_resolved_path_and_checked_sections(
    tmp_path: Path,
) -> None:
    """The bundle renders exactly what the preflight checked, from the same enumeration."""
    repo = _spec_repo(
        tmp_path,
        {
            "docs/tasks/03 - Test Phase.md": (
                "# Phase 3: Test Phase\n\n## Epic E4: Defensive Combat\n\n"
                "- [ ] **E4.1. Implement Total Defense** (Design 11 §5.3)\n"
                "  - Done when: the effect is fixed.\n"
            ),
            "docs/specs/Design 11 - Foo.md": "# Foo\n\n## 5.3 Sub-part\n\nProse.\n",
        },
    )
    # The evidence bundle re-reads the entry's own line, so point it at the task line
    # (5) rather than the fixture default (4).
    entry = dataclasses.replace(_spec_entry(["Design 11"]), line=5)

    bundle = prompt_workflow._render_evidence_bundle(
        stage="task-review-1",
        repo=repo,
        entry=entry,
        entries=[entry],
        rel="docs/implementation-results/03-E4.1/03-E4.1-prompt.md",
        roadmap_dir="docs/tasks",
        specs_dir="docs/specs",
    )

    section = bundle.split("## Cited spec sections", 1)[1].split("## Prerequisites", 1)[0]
    assert "- Design 11 → docs/specs/Design 11 - Foo.md §5.3" in section


def test_g13_refusal_appends_the_specs_dir_remedy_when_no_channel_can_resolve(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """No `specs_dir` and no root `design.md`: the exit-3 refusal names the fix."""
    _origin, clone = _origin_and_clone(tmp_path, roadmap=ROADMAP_MISSING_SPEC)
    _run_git(["rm", "-q", "design.md"], clone)
    _run_git(["commit", "-qm", "drop the root design.md"], clone)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(clone), label=RUN_LABEL
    )

    assert code == 3
    err = capsys.readouterr().err
    assert "Design 42.7 → design.md: file not found" in err
    assert "Remedy:" in err and "paths.specs_dir" in err


def test_g13_refusal_has_no_remedy_when_design_md_is_present(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A section gap inside a present `design.md` already names its own repair."""
    _origin, clone = _origin_and_clone(tmp_path, roadmap=ROADMAP_MISSING_SPEC)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = prompt_workflow.run(
        phase="03", epic="E4", task="E4.1", **_roots(clone), label=RUN_LABEL
    )

    assert code == 3
    err = capsys.readouterr().err
    assert "no heading numbered §42.7" in err
    assert "Remedy:" not in err


# ---------------------------------------------------------------------------
# G1.4 — cite a document by path, and report absent apart from ambiguous
#        (docs/specs/04-workflows.md §8.1, roadmap-format.md §8.2;
#         docs/specs/08-decisions.md §17 Z76)
# ---------------------------------------------------------------------------

#: A spec whose filename contains spaces — the shape the backticked path form exists for.
SPACED_SPEC_PATH = "docs/specs/Intent Parser Output Contract.md"

SPACED_SPEC_FILES = {
    SPACED_SPEC_PATH: "# Intent Parser Output Contract\n\n## 4.2. Output\n\nProse.\n"
}

#: The citation as a roadmap detail writes it: one backticked span, then its own `§N`.
SPACED_SPEC_CITATION = f"**E4.1. Implement Total Defense** (`{SPACED_SPEC_PATH}` §4.2)"


def test_g14_a_backticked_path_token_resolves_to_its_own_file(tmp_path: Path) -> None:
    """A spaced path is one token resolving to that exact repo-relative path (G1.4 req 1).

    Without the path rule the scan recovers only the span's last space-delimited segment
    (``Contract.md``), which names no file — so a correct citation is reported as
    unlocatable. The span is also one *non-overlapping* match: the closing backtick is part
    of it, so the window after it starts there and ``§4.2`` is checked inside the file.
    """
    repo = _spec_repo(tmp_path, dict(SPACED_SPEC_FILES))

    tokens = citation_readers._citation_tokens(SPACED_SPEC_CITATION)
    document_tokens = [
        (start, end, text) for start, end, kind, text in tokens if kind == "document"
    ]
    assert document_tokens == [
        (
            SPACED_SPEC_CITATION.index("`"),
            SPACED_SPEC_CITATION.index("`", SPACED_SPEC_CITATION.index("`") + 1) + 1,
            SPACED_SPEC_PATH,
        )
    ]
    # The window starts after the closing backtick, so the section belongs to that file.
    position = next(
        index for index, token in enumerate(tokens) if token[2] == "document"
    )
    assert "§4.2" in prompt_workflow._citation_window(
        SPACED_SPEC_CITATION, tokens, position
    )
    # The old basename-only rule would have recovered this tail, and it names nothing.
    assert prompt_workflow._DOC_TOKEN_RE.findall(SPACED_SPEC_CITATION) == ["Contract.md"]
    assert not (tmp_path / "Contract.md").exists()

    assert _spec_gaps(repo, task_line=SPACED_SPEC_CITATION) == []
    # A missing section is exactly one gap naming the *resolved* path.
    assert _spec_gaps(repo, task_line=f"(`{SPACED_SPEC_PATH}` §4.3)") == [
        f"{SPACED_SPEC_PATH} → {SPACED_SPEC_PATH}: no heading numbered §4.3"
    ]

    cited = citation_readers._cited_specs(repo, _spec_entry(), SPACED_SPEC_CITATION, "")
    assert [(item.label, item.relative, item.section, item.cause) for item in cited] == [
        (SPACED_SPEC_PATH, SPACED_SPEC_PATH, "4.2", None)
    ]
    assert prompt_workflow._render_cited_specs(
        repo, _spec_entry(), SPACED_SPEC_CITATION, ""
    ) == (f"- {SPACED_SPEC_PATH} → {SPACED_SPEC_PATH} §4.2")


def test_g14_a_design_numbered_path_span_yields_one_citation(tmp_path: Path) -> None:
    """The span's inner `Design 04` never becomes a second, design-channel token (req 1).

    Filtering only the basename tail would leave `Design 04` live: it would both shorten the
    path token's window (the `§2` would fall into the design token's window) and open a
    design-channel lookup beside the path. One non-overlapping match removes both.
    """
    path = "docs/specs/Design 04 - Story Manager.md"
    citation = f"**E4.1. Implement Total Defense** (`{path}` §2)"
    repo = _spec_repo(tmp_path, {path: "# Story Manager\n\n## 2. Story\n\nProse.\n"})

    tokens = citation_readers._citation_tokens(citation)
    assert [(kind, text) for _start, _end, kind, text in tokens] == [("document", path)]
    # Neither spelling of the inner number opens a design window.
    assert prompt_workflow._design_windows(citation, tokens, "Design 04") == []
    assert prompt_workflow._design_windows(citation, tokens, "Design 4") == []

    cited = citation_readers._cited_specs(
        repo, _spec_entry(), citation, "", specs_dir="docs/specs"
    )
    assert [(item.label, item.relative, item.section) for item in cited] == [
        (path, path, "2")
    ]
    assert _spec_gaps(repo, task_line=citation, specs_dir="docs/specs") == []
    # A missing section is one gap naming the path, not a design-channel gap beside it.
    assert _spec_gaps(
        repo, task_line=f"(`{path}` §9)", specs_dir="docs/specs"
    ) == [f"{path} → {path}: no heading numbered §9"]


def test_g14_absolute_and_parent_path_tokens_are_refused(tmp_path: Path) -> None:
    """A bad path is a gap naming it — never a basename search (G1.4 req 3).

    The escape is checked before existence, so a `..` path that really exists outside the
    root is still refused, and neither refusal is rescued by a same-basename file inside
    the root: a fallback would turn an absent spaced path into an "ambiguous" tail lookup,
    the exact confusion this task removes.
    """
    root = tmp_path / "root"
    repo = _spec_repo(
        root,
        {
            "docs/notes/EXTRACTION.md": "# A\n\n## 3.1 Section\n\nProse.\n",
            "docs/notes/hosts.md": "# Hosts\n\n## 1. One\n\nProse.\n",
        },
    )
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "EXTRACTION.md").write_text(
        "# Outside\n\n## 3.1 Section\n\nProse.\n", encoding="utf-8"
    )
    absent = f"no such file under the repository root {root}"

    # A path that escapes the root through `..`, even though the file exists.
    assert _spec_gaps(repo, task_line="(`../outside/EXTRACTION.md` §3.1)") == [
        f"../outside/EXTRACTION.md → {absent}"
    ]
    # An absolute path, even though it exists and its basename matches one file inside.
    assert _spec_gaps(
        repo, task_line=f"(`{outside / 'EXTRACTION.md'}` §3.1)"
    ) == [f"{outside / 'EXTRACTION.md'} → {absent}"]
    # A repo-relative path whose filename is absent.
    assert _spec_gaps(repo, task_line="(`docs/specs/Missing Thing.md` §1)") == [
        f"docs/specs/Missing Thing.md → {absent}"
    ]
    # No refusal was a basename fallback: the in-root copy the tail would have matched is
    # never what the gap names, and a good path beside them still resolves.
    assert "docs/notes/EXTRACTION.md" not in " ".join(
        _spec_gaps(repo, task_line=f"(`{outside / 'EXTRACTION.md'}` §3.1)")
    )
    assert _spec_gaps(repo, task_line="(`docs/notes/hosts.md` §1)") == []


def test_g14_absent_and_ambiguous_are_distinct_messages(tmp_path: Path) -> None:
    """Two causes, two messages, one rendering each (G1.4 req 5).

    The old single string made an *absent* citation read as an *ambiguous* one; the causes
    are distinguishable because their repairs are. Both consumers print the identical text
    for the same fixture because both read the same ``_CitedSpec`` fields.
    """
    repo = _spec_repo(tmp_path, {})
    absent = _spec_gaps(repo, task_line="(EXTRACTION.md §3.1)")
    assert absent == [
        f"EXTRACTION.md → no such file under the repository root {tmp_path}"
    ]
    assert prompt_workflow._render_cited_specs(
        repo, _spec_entry(), "(EXTRACTION.md §3.1)", ""
    ) == f"- {absent[0]}"

    repo = _spec_repo(
        tmp_path,
        {
            "docs/migration/EXTRACTION.md": "# A\n\n## 3.1 Section\n\nProse.\n",
            "docs/archive/EXTRACTION.md": "# B\n\n## 3.1 Section\n\nProse.\n",
        },
    )
    ambiguous = _spec_gaps(repo, task_line="(EXTRACTION.md §3.1)")
    assert ambiguous == [
        "EXTRACTION.md → ambiguous under the repository root "
        f"{tmp_path}: `docs/archive/EXTRACTION.md`, `docs/migration/EXTRACTION.md`"
    ]
    assert prompt_workflow._render_cited_specs(
        repo, _spec_entry(), "(EXTRACTION.md §3.1)", ""
    ) == f"- {ambiguous[0]}"

    # The causes travel on the shared dataclass, not in two hand-built strings.
    cited = citation_readers._cited_specs(
        repo, _spec_entry(), "(EXTRACTION.md §3.1)", ""
    )
    assert cited[0].cause == "ambiguous"
    assert cited[0].candidates == (
        "docs/archive/EXTRACTION.md",
        "docs/migration/EXTRACTION.md",
    )
    assert ambiguous != absent
    for message in (absent[0], ambiguous[0]):
        assert "could not locate the cited file uniquely" not in message
        assert "could not locate the file uniquely" not in message


def test_g14_a_gitignored_cache_copy_is_not_an_ambiguity(tmp_path: Path) -> None:
    """The basename search enumerates what git keeps, not what the disk holds (req 4).

    A tracked citation plus a gitignored build-cache copy of the same filename is still a
    unique citation; the ignored copy as the *only* copy is absent, which is the correct
    reading of "a citation names something the repo has". The ignored file and `.git` are on
    disk, so the before/after byte snapshot proves the enumeration writes nothing.
    """
    repo = _git_spec_repo(
        tmp_path,
        {"docs/rules-engine-api.md": "# Rules Engine API\n\n## 1. Contract\n\nProse.\n"},
        {"cache/rules-engine-api.md": "# A cached second copy.\n"},
    )
    assert (tmp_path / "cache" / "rules-engine-api.md").is_file()

    before = _tree_snapshot(tmp_path)
    assert _spec_gaps(repo, task_line="(rules-engine-api.md §1)") == []
    assert _spec_gaps(repo, task_line="(rules-engine-api.md §1)") == []
    # Pure and deterministic on a git-backed tree too: no write, no index churn.
    assert _tree_snapshot(tmp_path) == before

    # Drop the tracked copy: only the ignored one remains, so git keeps nothing.
    _run_git(["rm", "-q", "docs/rules-engine-api.md"], tmp_path)
    assert (tmp_path / "cache" / "rules-engine-api.md").is_file()
    assert _spec_gaps(repo, task_line="(rules-engine-api.md)") == [
        f"rules-engine-api.md → no such file under the repository root {tmp_path}"
    ]


def test_g14_the_git_enumeration_keeps_the_pruned_directories_pruned(
    tmp_path: Path,
) -> None:
    """`.git`, `.venv` and `node_modules` stay pruned even for tracked files (req 4).

    Filtering the git list is what makes this hold: gitignore is not consulted for the
    pruning, so a *tracked* file under a dependency directory cannot become searchable just
    because the repo commits it.
    """
    repo = _git_spec_repo(
        tmp_path,
        {
            "node_modules/vendor.md": "# Vendor\n\n## 1. One\n\nProse.\n",
            ".venv/lib/dependency.md": "# Dependency\n\n## 2. Two\n\nProse.\n",
            "docs/real.md": "# Real\n\n## 3. Three\n\nProse.\n",
        },
    )

    for token in ("vendor.md", "dependency.md"):
        assert _spec_gaps(repo, task_line=f"({token} §1)") == [
            f"{token} → no such file under the repository root {tmp_path}"
        ]
    # The same enumeration still finds a file outside the pruned directories, and lists the
    # tracked `.gitignore` too — the pruning is a directory filter, not a filename one.
    assert _spec_gaps(repo, task_line="(real.md §3)") == []
    assert prompt_workflow._git_kept_paths(repo) == [".gitignore", "docs/real.md"]


def test_g14_a_present_git_dir_that_cannot_answer_fails_closed(
    tmp_path: Path, monkeypatch
) -> None:
    """A broken git answer is `[]`, never a walk that re-admits gitignored copies (req 4).

    Only a tree with no git directory at all may fall back to the walk; a working tree whose
    enumeration fails makes every basename token unlocatable instead.
    """
    repo = _git_spec_repo(
        tmp_path, {"docs/rules-engine-api.md": "# Rules API\n\nProse.\n"}
    )
    monkeypatch.setattr(git, "_git_out", lambda *args, **kwargs: (128, "", "boom"))

    assert prompt_workflow._git_kept_paths(repo) == []
    assert _spec_gaps(repo, task_line="(rules-engine-api.md)") == [
        f"rules-engine-api.md → no such file under the repository root {tmp_path}"
    ]

    # A tree with no git directory at all is the one case that walks, with the same pruning.
    plain_root = tmp_path / "plain"
    (plain_root / "docs").mkdir(parents=True)
    (plain_root / "docs" / "a.md").write_text("# A\n\nProse.\n", encoding="utf-8")
    (plain_root / "node_modules").mkdir()
    (plain_root / "node_modules" / "pruned.md").write_text(
        "# Pruned\n", encoding="utf-8"
    )
    plain = TargetRepo(
        root=plain_root, git_dir=plain_root / ".git", common_dir=plain_root / ".git"
    )

    assert prompt_workflow._git_kept_paths(plain) is None
    assert _spec_gaps(plain, task_line="(a.md)") == []
    assert _spec_gaps(plain, task_line="(pruned.md)") == [
        f"pruned.md → no such file under the repository root {plain_root}"
    ]


def test_g14_the_git_enumeration_is_one_spawn_per_preflight(
    tmp_path: Path, monkeypatch
) -> None:
    """The file list is hoisted out of the per-token loop (req 4; AGENTS.md's budget).

    Two document tokens must cost one spawn, not two, and a `Design N`-only entry must cost
    none at all — the enumeration is skipped when there is no document token, so the
    unchanged channel pays nothing for this rule.
    """
    repo = _git_spec_repo(
        tmp_path,
        {"docs/one.md": "# One\n\nProse.\n", "docs/two.md": "# Two\n\nProse.\n"},
    )
    real_git_out = git._git_out
    calls: list[tuple] = []

    def counting(*args, **kwargs):
        calls.append(args)
        return real_git_out(*args, **kwargs)

    monkeypatch.setattr(git, "_git_out", counting)

    assert _spec_gaps(repo, task_line="(one.md two.md)") == []
    assert len(calls) == 1, calls

    calls.clear()
    assert _spec_gaps(repo, citations=["Design 9"]) == [
        "Design 9 → design.md: file not found"
    ]
    assert calls == []


def test_g14_both_unresolved_causes_refuse_exit_3_before_any_side_effect(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Exit 3 for both causes, named on stderr, with no fetch/run/branch/prompt (req 6).

    The preflight stays pure, local and Pi-free: the refusal happens before any paid stage
    and before any run directory, so an absent or ambiguous citation still costs seconds.
    """
    roadmap = """# Phase 3: Test Phase

## Epic E4: Defensive Combat

- [ ] **E4.1. Target task** (`docs/specs/Missing Thing.md` §2, EXTRACTION.md §3.1)
  - Done when: the target task is complete.
"""
    _make_control_repo(
        tmp_path,
        files={
            "docs/tasks/03 - Test Phase.md": roadmap,
            "docs/archive/EXTRACTION.md": "# A\n\n## 3.1 Section\n\nProse.\n",
            "docs/migration/EXTRACTION.md": "# B\n\n## 3.1 Section\n\nProse.\n",
        },
    )
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = _run_prompt(tmp_path)

    assert code == 3
    err = capsys.readouterr().err
    assert (
        "docs/specs/Missing Thing.md → "
        f"no such file under the repository root {tmp_path}" in err
    )
    assert (
        "EXTRACTION.md → ambiguous under the repository root "
        f"{tmp_path}: `docs/archive/EXTRACTION.md`, `docs/migration/EXTRACTION.md`"
        in err
    )
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert not _task_worktree(tmp_path).exists()


#: Pinned seed and run count for the document-citation sweep (AGENTS.md "Tests": pytest
#: only, no ``hypothesis``, so a reproducible sample is the generator and there is no
#: shrinking).
DOC_CITATION_PROPERTY_SEED = 90210
DOC_CITATION_PROPERTY_RUNS = 24


def test_g14_document_citation_resolution_property(tmp_path: Path) -> None:
    """Seeded property run (seed/runs pinned above): each form resolves independently.

    For each sampled tree the check reports a gap exactly when a cited document is absent or
    ambiguous — never for a spaced path whose file and section exist, and never for a bare
    basename that resolves uniquely. The path span always yields exactly one token (no
    basename tail and no `Design` token), the absent message names the token and the root
    searched, the ambiguous one names every candidate sorted, and the check is pure and
    deterministic over the sampled tree.
    """
    rng = random.Random(DOC_CITATION_PROPERTY_SEED)

    for case in range(DOC_CITATION_PROPERTY_RUNS):
        case_root = tmp_path / f"case-{case}"
        case_root.mkdir(parents=True)

        number = rng.randint(1, 9)
        spaced = f"docs/specs/Intent Parser Output Contract {number}.md"
        present = rng.random() < 0.6
        section_there = rng.random() < 0.5
        bare_copies = rng.choice((0, 1, 1, 2))
        files: dict[str, str] = {}
        if present:
            heading = f"## {number}.2 Output" if section_there else "## 1. Other"
            files[spaced] = f"# Spec {number}\n\n{heading}\n\nProse.\n"
        for index in range(bare_copies):
            files[f"docs/copies-{index}/SPEC.md"] = (
                "# Spec\n\n## 3.4 Section\n\nProse.\n"
            )
        repo = _spec_repo(case_root, files)

        bare_ref = "SPEC.md §3.4" if rng.random() < 0.5 else "SPEC.md"
        task_line = f"(`{spaced}` §{number}.2) {bare_ref}"
        candidates = ", ".join(
            f"`docs/copies-{index}/SPEC.md`" for index in range(bare_copies)
        )
        root = str(case_root)

        expected: list[str] = []
        if not present:
            expected.append(f"{spaced} → no such file under the repository root {root}")
        elif not section_there:
            expected.append(f"{spaced} → {spaced}: no heading numbered §{number}.2")
        if bare_copies == 0:
            expected.append(f"SPEC.md → no such file under the repository root {root}")
        elif bare_copies > 1:
            expected.append(
                f"SPEC.md → ambiguous under the repository root {root}: {candidates}"
            )

        tokens = citation_readers._citation_tokens(task_line)
        assert [text for _s, _e, kind, text in tokens if kind == "document"] == [
            spaced,
            "SPEC.md",
        ]
        assert [text for _s, _e, kind, text in tokens if kind == "design"] == []

        before = _tree_snapshot(case_root)
        gaps = citation_readers._spec_feasibility_gaps(repo, _spec_entry(), task_line, "")
        assert gaps == expected
        # Pure and deterministic: same answer, no write, no input mutation.
        assert (
            citation_readers._spec_feasibility_gaps(
                repo, _spec_entry(), task_line, ""
            )
            == gaps
        )
        assert _tree_snapshot(case_root) == before
