"""`P0` — the roadmap-entry preflight and its report (07-C8.2, docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z61).

The entry's own acceptance yardstick is the C5.2 preflight that "settled two seams and missed
two": an owner decision nobody enumerated became a prompt clause an unattended implement run
stopped on. Two things make that impossible:

* the report has a **mechanical** shape — a bare ``Verdict:`` line in a closed three-value
  vocabulary, numbered decisions with four required fields, and a coverage section that
  reproduces the entry's ``Done when`` block verbatim behind one disposition per fragment —
  validated by :func:`aidw.workflows.prompt._preflight_report_gaps`, which is pure and Pi-free;
* the workflow acts on a verdict only after that check passes, refuses ``NEEDS A DECISION
  FIRST`` at exit 2 and ``BLOCKED`` at exit 3 before any branch, run record or prompt file
  exists, and moves a ``READY`` report into the task worktree to be committed with the prompt.

The section split mirrors the workflow: the checker's contract first (hand-calculated examples,
fail-closed shapes, purity, and the seeded property sweep), then the workflow's behaviour over
the harness's fake-stage seam, then the shipped prompt/agent hygiene. Nothing here invokes Pi.
"""

from __future__ import annotations

import random
import re
from pathlib import Path

import pytest

from aidw import git, inventory, state
from aidw.config import READ_ONLY_AGENTS, load_all
from aidw.paths import toolkit_root
from aidw.prompts import render_prompt_file
from aidw.workflows import prompt as prompt_workflow

from prompt_workflow_harness import (
    RUN_LABEL,
    TASK_REVIEW_CHANGES,
    _explode_stage,
    _fake_stages,
    _patch_prompt_repo,
    _roots,
    _runs_root,
    _task_worktree,
)

#: The report path the ``P0`` stage context names, absolutely (``_preflight_report_context``).
_REPORT_PATH_RE = re.compile(r"- Report to write: `([^`]+)`")

#: ``ROADMAP_FIXTURE``'s full ``Done when`` block, as ``_done_when_block`` reads it. Hand-copied
#: on purpose: the checker's oracle is the entry text, never this module's own helper.
FIXTURE_BLOCK = "  - Done when: applyTotalDefense returns the fixed effect."

#: The report path, relative to the repo root, for the fixture entry (``03-E4.1``).
FIXTURE_REPORT_REL = "docs/implementation-results/03-E4.1/preflight-report.md"


# --------------------------------------------------------------------------- #
# Report builders — one hand-calculated shape per behaviour path
# --------------------------------------------------------------------------- #


def _decision(number: int = 1, **fields: str) -> str:
    """One numbered decision, with the four required fields (overridable per test)."""
    values = {
        "Options": "the declared amount | a fixed constant",
        "Recommended default": "the declared amount, because the spec names it",
        "Pin": "`src/defense.py:applyTotalDefense`",
        "Costs": "declared — one field to thread; constant — invents a value",
        **fields,
    }
    lines = [f"### {number}. What the fixed effect is", ""]
    lines += [f"- {name}: {value}" for name, value in values.items() if value is not None]
    return "\n".join(lines)


def _coverage(*entries: tuple[str, str]) -> str:
    return "\n".join(f"- {tag} :: {fragment}" for tag, fragment in entries)


def _report(
    *,
    verdict: str = "READY",
    decisions: str = "",
    coverage: str = "",
    block: str = FIXTURE_BLOCK,
) -> str:
    """A well-formed report skeleton: ``Verdict:``, optional decisions, then coverage."""
    parts = [f"# Preflight report — 03-E4.1", "", f"Verdict: {verdict}", ""]
    if decisions:
        parts += ["## Decisions", "", decisions, ""]
    body = coverage or _coverage(("entry", block))
    return "\n".join([*parts, "## Coverage", "", body, ""])


def _gaps(report: str, *, block: str = FIXTURE_BLOCK, cited: list[str] | None = None) -> list[str]:
    return prompt_workflow._preflight_report_gaps(
        report, done_block=block, cited_labels=cited or ["Design 09"]
    )


# --------------------------------------------------------------------------- #
# The checker's contract (requirement 3)
# --------------------------------------------------------------------------- #


def test_a_complete_report_passes() -> None:
    """The hand-calculated clean case: one decision, full coverage, `READY`."""
    report = _report(
        decisions=_decision(),
        coverage=_coverage(("decision 1", FIXTURE_BLOCK)),
    )

    assert _gaps(report) == []
    assert prompt_workflow._declared_preflight_verdict(report) == ("READY", [])


def test_every_verdict_value_is_read_and_nothing_else_is() -> None:
    """The three prompt-fixed values parse; a fourth value is a defect, not a guess."""
    for value in prompt_workflow.PREFLIGHT_VERDICTS:
        verdict, defects = prompt_workflow._declared_preflight_verdict(
            _report(verdict=value)
        )
        assert (verdict, defects) == (value, []), value

    report = _report(verdict="LGTM")
    verdict, defects = prompt_workflow._declared_preflight_verdict(report)
    assert verdict is None
    assert any("`Verdict: LGTM` is not one of" in defect for defect in defects)


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        ("## Verdict: READY", "no bare `Verdict:` line"),
        ("The verdict is `Verdict: READY` here", "no bare `Verdict:` line"),
        (
            "**Verdict: READY** is what I would say if the spec settled it",
            "is not one of",
        ),
    ],
    ids=["heading", "code-span", "sentence"],
)
def test_a_verdict_is_a_bare_line_never_a_heading_code_span_or_sentence(
    line: str, reason: str
) -> None:
    """M3's declaration rule (docs/specs/09-risks-and-acceptance.md §18) applied to this vocabulary, per shape.

    A heading and a code span are not declarations at all; a sentence that starts with the
    label is an attempt whose value is prose, so it is reported as a value outside the closed
    vocabulary rather than silently accepted.
    """
    report = _report().replace("Verdict: READY", line)

    verdict, defects = prompt_workflow._declared_preflight_verdict(report)
    assert verdict is None
    assert any(reason in defect for defect in defects), defects


def test_a_bold_verdict_and_a_trailing_full_stop_still_parse() -> None:
    """Emphasis is decoration and a full stop is punctuation — neither is part of the value."""
    verdict, defects = prompt_workflow._declared_preflight_verdict(
        _report(verdict="**NEEDS A DECISION FIRST**.")
    )

    assert (verdict, defects) == ("NEEDS A DECISION FIRST", [])


def test_two_contradictory_verdict_lines_are_a_defect() -> None:
    """A report the workflow had to interpret is refused, never last-one-wins."""
    report = _report() + "\nVerdict: BLOCKED\n"

    verdict, defects = prompt_workflow._declared_preflight_verdict(report)
    assert verdict is None
    assert any("contradictory `Verdict:` lines" in defect for defect in defects)


@pytest.mark.parametrize(
    "field", prompt_workflow.PREFLIGHT_DECISION_FIELDS, ids=lambda name: name.lower()
)
def test_a_decision_missing_one_field_is_a_defect(field: str) -> None:
    """All four fields are required — the seam, its options, its pin and its costs."""
    report = _report(
        decisions=_decision(**{field: None}),
        coverage=_coverage(("decision 1", FIXTURE_BLOCK)),
    )

    gaps = _gaps(report)
    assert any(f"decision 1 has no `{field}:` field" in gap for gap in gaps), field


def test_a_pin_without_a_backticked_path_and_symbol_is_a_defect() -> None:
    """The pin names the code the decision changes, so it must be a `path:Symbol` span."""
    report = _report(
        decisions=_decision(Pin="somewhere in the defense module"),
        coverage=_coverage(("decision 1", FIXTURE_BLOCK)),
    )

    gaps = _gaps(report)
    assert any("carries no backticked `path:Symbol`" in gap for gap in gaps)


def test_one_option_is_not_a_decision() -> None:
    """``the options`` is plural: a single alternative is a directive, not a decision."""
    report = _report(
        decisions=_decision(Options="the declared amount"),
        coverage=_coverage(("decision 1", FIXTURE_BLOCK)),
    )

    gaps = _gaps(report)
    assert any("names one option" in gap for gap in gaps)


def test_an_unknown_decision_reference_is_a_defect() -> None:
    """A coverage line may only cite a decision the report actually carries."""
    report = _report(coverage=_coverage(("decision 2", FIXTURE_BLOCK)))

    gaps = _gaps(report)
    assert any("`decision 2` names a decision the report does not carry" in gap for gap in gaps)


def test_a_cited_label_must_be_one_the_entry_cites() -> None:
    """``cited <label>`` is checked against the shared enumerator's labels, both ways."""
    report = _report(coverage=_coverage(("cited Design 09", FIXTURE_BLOCK)))
    assert _gaps(report) == []

    report = _report(coverage=_coverage(("cited Design 17", FIXTURE_BLOCK)))
    gaps = _gaps(report)
    assert any(
        "`cited Design 17` names a spec the entry does not cite" in gap for gap in gaps
    )


def test_a_dropped_seam_is_the_defect_this_checker_exists_for() -> None:
    """The C5.2 yardstick: a report that omits a fragment of the block is caught.

    The fixture entry's block is two fragments of one line — the settled half and the seam.
    Dropping the seam's fragment (and so the decision that would have covered it) must be a
    defect, not a shorter report that still reads as complete.
    """
    entry_block = (
        "- Done when: the loader refuses an absolute artifact path at exit 2. "
        "The four reserved environment names carry the documented values."
    )
    complete = _report(
        block=entry_block,
        decisions=_decision(),
        coverage=_coverage(
            ("entry", "- Done when: the loader refuses an absolute artifact path at exit 2."),
            (
                "decision 1",
                " The four reserved environment names carry the documented values.",
            ),
        ),
    )
    assert _gaps(complete, block=entry_block) == []

    # The report that "settled two seams and missed this one": same verdict, same decision,
    # coverage that stops after the first fragment.
    omitted = _report(
        block=entry_block,
        decisions=_decision(),
        coverage=_coverage(
            ("decision 1", "- Done when: the loader refuses an absolute artifact path at exit 2.")
        ),
    )
    gaps = _gaps(omitted, block=entry_block)
    assert any("do not reproduce the entry's `Done when` block" in gap for gap in gaps)
    assert any("a `READY` verdict is only honoured on a report with no defects" in gap for gap in gaps)


def test_a_reworded_or_reordered_fragment_is_a_defect() -> None:
    """Verbatim means verbatim: neither a paraphrase nor a swap reproduces the block."""
    paraphrased = _report(
        coverage=_coverage(("entry", FIXTURE_BLOCK.replace("fixed effect", "fixed value")))
    )
    assert any(
        "do not reproduce" in gap for gap in _gaps(paraphrased)
    )

    two_lines = "- Done when: first settled clause.\n  and the second clause."
    swapped = _report(
        block=two_lines,
        coverage=_coverage(
            ("entry", f"  and the second clause.{prompt_workflow.COVERAGE_BREAK}"),
            ("entry", "- Done when: first settled clause."),
        ),
    )
    assert any("diverge at character 0" in gap for gap in _gaps(swapped, block=two_lines))


def test_the_coverage_block_may_omit_its_done_when_label() -> None:
    """The field label is not coverage: the block's *content* alone is a complete rebuild.

    The block is quoted with the roadmap's own label (``  - Done when: ``), and the first real
    report (07-C8.3, the entry that replaces this stage) reproduced the content byte for byte
    while dropping that label — a fifteen-character technicality that refused a correct report
    after a ten-minute preflight. Both spellings are the same coverage, and the check stays
    deterministic about it.
    """
    content_only = "applyTotalDefense returns the fixed effect."

    assert _gaps(_report(coverage=_coverage(("entry", content_only)))) == []
    assert _gaps(_report(coverage=_coverage(("entry", FIXTURE_BLOCK)))) == []


def test_omitting_the_label_does_not_weaken_verbatim_coverage() -> None:
    """Neither form relaxes the check: dropped or reworded content is still one defect."""
    truncated = _report(
        coverage=_coverage(("entry", "applyTotalDefense returns the fixed."))
    )
    assert any(
        "do not reproduce the entry's `Done when` block" in gap
        for gap in _gaps(truncated)
    )

    two_lines = "- Done when: first settled clause.\n  and the second clause."
    dropped = _report(block=two_lines, coverage=_coverage(("entry", "first settled clause.")))
    assert any("do not reproduce" in gap for gap in _gaps(dropped, block=two_lines))


def test_the_coverage_section_must_exist_be_last_and_carry_entries() -> None:
    """A report cannot end with prose the checker does not read, or with an empty section."""
    missing = _report().replace("## Coverage", "## Notes")
    assert any("no `## Coverage` section" in gap for gap in _gaps(missing))

    trailing = _report() + "\n## Narrative\n\nAnything I want to add.\n"
    assert any("must be the report's last section" in gap for gap in _gaps(trailing))

    empty = _report(coverage=" ")
    assert any("carries no coverage entries" in gap for gap in _gaps(empty))

    stray = _report(coverage=f"- entry :: {FIXTURE_BLOCK}\njust prose\n")
    assert any("is not a coverage entry" in gap for gap in _gaps(stray))


def test_the_checker_is_pure_and_spends_no_io(monkeypatch: pytest.MonkeyPatch) -> None:
    """Same input, same answer, and no file read: the checker takes text, never paths.

    ``_preflight_report_gaps`` is the Z19 precedent's shape (``_spec_feasibility_gaps``): a
    deterministic, in-memory check, so it can run before any run record exists and can never
    disagree with itself between two calls.
    """

    def explode(*args: object, **kwargs: object) -> object:
        raise AssertionError("the checker must not touch the filesystem")

    monkeypatch.setattr(Path, "read_text", explode)
    monkeypatch.setattr(Path, "write_text", explode)
    report = _report(decisions=_decision(), coverage=_coverage(("decision 1", FIXTURE_BLOCK)))

    first = _gaps(report)
    second = _gaps(report)
    assert first == second == []


def test_the_checker_never_judges_whether_a_disposition_is_true() -> None:
    """The deliberate non-semantic boundary: an honest ``entry`` tag is the operator's read.

    The checker's job is that no seam can be *silently dropped*. Whether a line really is
    settled by the entry's own wording is a judgement about the entry and the spec, which a
    deterministic pass cannot make — so it stays the operator's read of the named report, and
    this test pins that bound rather than pretending otherwise.
    """
    seam_opening_block = "- Done when: the report's verdict vocabulary is settled by the owner."
    report = _report(
        block=seam_opening_block,
        coverage=_coverage(("entry", seam_opening_block)),
    )

    assert _gaps(report, block=seam_opening_block) == []


# --------------------------------------------------------------------------- #
# The seeded property sweep (AGENTS.md "Tests": pytest only, pinned seed and runs)
# --------------------------------------------------------------------------- #

#: Property seed and run count. The sample is the seed — there is no shrinking — so both are
#: pinned here and asserted below, the `test_inventory.py`/`test_agent_guidance_neutrality.py`
#: convention.
REPORT_PROPERTY_SEED = 20261204
REPORT_PROPERTY_RUNS = 40

#: The words the sweep draws block lines from, so a sampled block can be cut at any offset.
_FRAGMENT_WORDS = ("the", "loader", "refuses", "a", "path", "at", "exit", "2", "and", "cwd")


def _random_block(rng: random.Random) -> str:
    """A random multi-line ``Done when`` block: 1–3 lines of random words."""
    lines = [
        " ".join(rng.choice(_FRAGMENT_WORDS) for _ in range(rng.randint(1, 6)))
        for _ in range(rng.randint(1, 3))
    ]
    return "\n".join(lines)


def _fragmentations(block: str, rng: random.Random) -> list[list[str]]:
    """Two candidate fragmentations of ``block``: per line, and one with a mid-line split.

    Both are legal readings of "split into verbatim fragments ... with no gap or overlap": the
    first cuts at the block's own newlines, the second cuts inside a line and represents the
    newline with :data:`COVERAGE_BREAK`.
    """
    lines = block.split("\n")
    # One line of the encoded form: no real newlines, so every fragment stays one coverage line.
    flat = prompt_workflow.COVERAGE_BREAK.join(lines)
    per_line = [fragment + prompt_workflow.COVERAGE_BREAK for fragment in lines[:-1]]
    per_line.append(lines[-1])
    cut = rng.randint(1, len(flat) - 1)
    return [per_line, [flat[:cut], flat[cut:]]]


def test_property_every_exact_fragmentation_passes_and_every_dropped_character_fails() -> None:
    """Seeded sweep: coverage is exact iff it reproduces the block.

    For each sampled block and fragmentation: the reconstructed report always passes, and
    deleting any one character from any fragment always produces a coverage defect — so a
    silently dropped seam cannot survive as a passing report.
    """
    rng = random.Random(REPORT_PROPERTY_SEED)

    for _case in range(REPORT_PROPERTY_RUNS):
        block = _random_block(rng)
        for fragments in _fragmentations(block, rng):
            report = _report(
                block=block,
                coverage=_coverage(*[("entry", fragment) for fragment in fragments]),
            )
            assert _gaps(report, block=block) == [], (block, fragments)

            victims = [index for index, fragment in enumerate(fragments) if fragment]
            victim = rng.choice(victims)
            damaged = list(fragments)
            damaged[victim] = damaged[victim][1:]
            broken = _report(
                block=block,
                coverage=_coverage(*[("entry", fragment) for fragment in damaged]),
            )
            assert any(
                "do not reproduce" in gap for gap in _gaps(broken, block=block)
            ), (block, damaged)

    # The seed *is* the sample: pinning both keeps a silent shrink from weakening the sweep.
    assert REPORT_PROPERTY_RUNS == 40
    assert REPORT_PROPERTY_SEED == 20261204


# --------------------------------------------------------------------------- #
# The workflow: refusals, ordering and the report's lifecycle (requirements 1/3/4)
# --------------------------------------------------------------------------- #


def _reporting_stages(
    body: str,
    *,
    review_body: str = "## Verdict\n\n**Approve**\n",
    approve_review: int | None = 1,
):
    """``_fake_stages`` with a **custom** ``P0`` report body, so the workflow reads ``body``."""
    from aidw.state import SUCCEEDED, StageRecord, run_dir

    seen, inner = _fake_stages(review_body, approve_review=approve_review)

    def fake_run_stage(spec, **kwargs):
        if spec.name != "preflight":
            return inner(spec, **kwargs)
        if not kwargs.get("dry_run"):
            path = Path(_REPORT_PATH_RE.search(spec.extra).group(1))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        inner.preflight.append((spec.name, list(spec.variables), spec.extra))
        if kwargs.get("dry_run"):
            return StageRecord(
                name=spec.name, agent=spec.agent_id, model="test-model", status=SUCCEEDED
            )
        directory = run_dir(kwargs["runs_root"], kwargs["state"].run_id)
        stages = directory / "stages"
        stages.mkdir(parents=True, exist_ok=True)
        out = stages / "preflight.out.txt"
        out.write_text("preflight report written\n", encoding="utf-8")
        return StageRecord(
            name=spec.name,
            agent=spec.agent_id,
            model="test-model",
            status=SUCCEEDED,
            artifacts={"out": str(out)},
        )

    fake_run_stage.preflight = inner.preflight
    return seen, fake_run_stage


def _run(tmp_path: Path, **kwargs) -> int:
    return prompt_workflow.run(
        phase="03",
        epic="E4",
        task="E4.1",
        **_roots(tmp_path),
        label=RUN_LABEL,
        approve_all=True,
        **kwargs,
    )


def test_needs_a_decision_first_refuses_exit_2_before_anything_exists(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Requirement 4: exit 2 naming the report, before branch, run record or prompt file."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    report = _report(
        verdict="NEEDS A DECISION FIRST",
        decisions=_decision(),
        coverage=_coverage(("decision 1", FIXTURE_BLOCK)),
    )
    seen, fake = _reporting_stages(report)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = _run(tmp_path)

    assert code == 2
    err = capsys.readouterr().err
    assert FIXTURE_REPORT_REL in err
    assert "NEEDS A DECISION FIRST" in err
    assert "remove the stale report" in err
    # No stage of the run, no branch, no worktree, no run record, no prompt file.
    assert seen == []
    assert git.worktree_for_branch(tmp_path, "03-E4.1") is None
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert not _task_worktree(tmp_path).exists()
    assert not (tmp_path / "docs" / "task-prompts" / "03-E4.1-prompt.md").exists()
    # The report stays where P0 wrote it, uncommitted, as the operator's decision input.
    assert (tmp_path / FIXTURE_REPORT_REL).is_file()
    assert git.status_short(tmp_path, paths=[FIXTURE_REPORT_REL]) != ""


def test_blocked_refuses_exit_3(tmp_path: Path, monkeypatch, capsys) -> None:
    """`BLOCKED` mirrors the author's own ``blocked:`` report: exit 3, needs human."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    report = _report(verdict="BLOCKED")
    _seen, fake = _reporting_stages(report)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = _run(tmp_path)

    assert code == 3
    err = capsys.readouterr().err
    assert "BLOCKED" in err and FIXTURE_REPORT_REL in err
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert (tmp_path / FIXTURE_REPORT_REL).is_file()


def test_a_report_defect_refuses_exit_3_before_the_verdict(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Requirement 3's order: a malformed report is exit 3, never the exit-2 verdict path.

    The report says `NEEDS A DECISION FIRST` *and* omits a fragment; acting on the verdict
    would be acting on a report the workflow could not trust, so the defect wins.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    block = (
        "- Done when: the loader refuses an absolute artifact path at exit 2. "
        "The four reserved names carry the documented values."
    )
    report = _report(
        verdict="NEEDS A DECISION FIRST",
        decisions=_decision(),
        coverage=_coverage(
            ("decision 1", "- Done when: the loader refuses an absolute artifact path at exit 2.")
        ),
    )
    _seen, fake = _reporting_stages(report)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    # The fixture entry's own Done-when is the two-fragment block above.
    monkeypatch.setattr(
        prompt_workflow,
        "_task_citation_inputs",
        lambda repo, entry, *, roadmap_dir: (
            "- [ ] **E4.1. Implement Total Defense** per Design 09..",
            block,
        ),
    )

    code = _run(tmp_path)

    assert code == 3
    err = capsys.readouterr().err
    assert "cannot be acted on" in err
    assert "do not reproduce the entry's `Done when` block" in err
    assert state.list_runs(_runs_root(tmp_path)) == []


@pytest.mark.parametrize(
    "report",
    [
        _report().replace("Verdict: READY", "Verdict:"),
        _report().replace("Verdict: READY", ""),
    ],
    ids=["empty-value", "missing-line"],
)
def test_a_missing_or_malformed_verdict_fails_closed(
    tmp_path: Path, monkeypatch, capsys, report: str
) -> None:
    """A report without a usable ``Verdict:`` never proceeds to the author."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _reporting_stages(report)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = _run(tmp_path)

    assert code == 3
    err = capsys.readouterr().err
    assert "Verdict" in err
    assert seen == []
    assert state.list_runs(_runs_root(tmp_path)) == []


def test_a_missing_report_fails_closed(tmp_path: Path, monkeypatch, capsys) -> None:
    """A preflight stage that writes no report is a defect, never a silent pass."""
    from aidw.state import SUCCEEDED, StageRecord

    _patch_prompt_repo(tmp_path, monkeypatch)

    def silent_stage(spec, **kwargs):
        # The stage reports success and writes nothing: the agent ignored its one artifact.
        return StageRecord(
            name=spec.name,
            agent=spec.agent_id,
            model="test-model",
            status=SUCCEEDED,
        )

    monkeypatch.setattr(prompt_workflow, "run_stage", silent_stage)

    code = _run(tmp_path)

    assert code == 3
    assert "was not written" in capsys.readouterr().err
    assert state.list_runs(_runs_root(tmp_path)) == []


def test_ready_proceeds_to_the_author_and_moves_the_report(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Requirement 1's forward path: author runs, control tree clean, report committed."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    report = _report(decisions=_decision(), coverage=_coverage(("decision 1", FIXTURE_BLOCK)))
    seen, fake = _reporting_stages(report)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = _run(tmp_path)

    assert code == 0
    assert [name for name, _, _ in seen] == ["task-prompt", "task-review-1"]
    assert [name for name, _, _ in fake.preflight] == ["preflight"]
    worktree = _task_worktree(tmp_path)
    # The report is in the task worktree, committed with the prompt; the control tree is clean.
    assert (worktree / FIXTURE_REPORT_REL).is_file()
    assert not (tmp_path / FIXTURE_REPORT_REL).is_file()
    assert git.status_short(tmp_path) == ""
    assert git.changed_files(worktree, "main") == [
        FIXTURE_REPORT_REL,
        "docs/task-prompts/03-E4.1-prompt.md",
    ]


def test_a_resumed_run_commits_the_report_its_failed_attempt_wrote(
    tmp_path: Path, monkeypatch
) -> None:
    """A resume never re-runs `P0`, so the report is already in the worktree: commit it."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    report = _report()
    _seen, failing = _reporting_stages(
        report, review_body=TASK_REVIEW_CHANGES, approve_review=2
    )
    monkeypatch.setattr(prompt_workflow, "run_stage", failing)

    # Budget 1: the first review is terminal, so a `Request changes` blocks the run (L4.1).
    assert _run(tmp_path, max_revisions=1) == 3
    assert state.list_runs(_runs_root(tmp_path))[-1].status == state.BLOCKED
    worktree = _task_worktree(tmp_path)
    assert (worktree / FIXTURE_REPORT_REL).is_file()

    _seen, approving = _reporting_stages(report)
    monkeypatch.setattr(prompt_workflow, "run_stage", approving)
    assert _run(tmp_path, resume=True) == 0

    # The resume cleared the report with the prompt, so the branch is coherent.
    assert git.changed_files(worktree, "main") == [
        FIXTURE_REPORT_REL,
        "docs/task-prompts/03-E4.1-prompt.md",
    ]
    assert git.status_short(worktree) == ""


def test_a_report_that_cannot_be_moved_blocks_the_run_before_the_author(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The move is fail-closed: exit 3, no author, no commit, the report left where it is.

    The report's decisions are the author's input and the run's single commit point commits
    the report *with* the prompt (requirement 1). A run that authored anyway would commit a
    prompt built without them and leave the control tree dirty, so the failure has to stop the
    run — recorded as blocked, not just printed — while the report stays readable for the
    operator who has to clear the obstacle.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _reporting_stages(_report())
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    def refuse_move(*args: object, **kwargs: object) -> object:
        raise OSError("no space left on device")

    monkeypatch.setattr(prompt_workflow.shutil, "move", refuse_move)

    assert _run(tmp_path) == 3

    err = capsys.readouterr().err
    assert "could not move the preflight report" in err
    assert FIXTURE_REPORT_REL in err
    # No author, no review: the run stops at the lifecycle step, before `P1` is invoked.
    assert [name for name, _, _ in seen] == []
    # The report never left the control worktree, and nothing was committed anywhere.
    assert (tmp_path / FIXTURE_REPORT_REL).is_file()
    worktree = _task_worktree(tmp_path)
    assert not (worktree / FIXTURE_REPORT_REL).is_file()
    assert git.changed_files(worktree, "main") == []
    assert git.status_short(worktree) == ""
    assert state.list_runs(_runs_root(tmp_path))[-1].status == state.BLOCKED


def test_ready_report_adoption_failure_cannot_finish_without_the_report(
    tmp_path: Path, monkeypatch
) -> None:
    """The READY lifecycle is fail-closed if the report cannot reach the author worktree.

    Requirement 1 says the author reads the report in its task worktree and the report is
    committed with the prompt. Continuing after a failed move would silently produce a prompt
    that was never given its settled decisions and commit only the prompt, so this independent
    contract test must reject that path.
    """
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _reporting_stages(_report())
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    def refuse_move(*args: object, **kwargs: object) -> object:
        raise OSError("no space left on device")

    monkeypatch.setattr(prompt_workflow.shutil, "move", refuse_move)

    assert _run(tmp_path) != 0


def test_the_preflight_runs_after_the_free_checks_and_the_fetch(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Requirement 4: an entry a free check refuses never burns a paid Pi invocation."""
    _patch_prompt_repo(
        tmp_path,
        monkeypatch,
        roadmap="""# Phase 3: Test Phase

## Epic E4: Defensive Combat

- [ ] **E3.1. An earlier unticked task** per Design 09..
  - Done when: it is unticked.

- [ ] **E4.1. Implement Total Defense** per Design 09..
  - Done when: applyTotalDefense returns the fixed effect.
""",
    )
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)

    code = _run(tmp_path)

    assert code == 4
    assert "E3.1" in capsys.readouterr().err
    assert state.list_runs(_runs_root(tmp_path)) == []
    # No preflight report was written either: P0 never ran.
    assert not (tmp_path / FIXTURE_REPORT_REL).is_file()


def test_a_dry_run_plans_the_preflight_and_writes_nothing(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Z14: the plan names the stage; no report, no run, no Pi."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    _seen, fake = _reporting_stages(_report())
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    code = _run(tmp_path, dry_run=True, no_fetch=True)

    assert code == 0
    out = capsys.readouterr().out
    assert "stage:  preflight [succeeded] (planned)" in out
    assert "the preflight writes no report" in out
    assert not (tmp_path / FIXTURE_REPORT_REL).exists()
    assert not _runs_root(tmp_path).exists()
    assert not _task_worktree(tmp_path).exists()


def test_the_harness_fake_writes_a_report_the_checker_accepts(
    tmp_path: Path, monkeypatch
) -> None:
    """The shared fake is the fixture every other prompt-workflow module relies on."""
    _patch_prompt_repo(tmp_path, monkeypatch)
    seen, fake = _fake_stages(TASK_REVIEW_CHANGES, approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)

    assert _run(tmp_path) == 0
    assert seen[0][0] == "task-prompt"
    assert [name for name, _, _ in fake.preflight] == ["preflight"]
    entry = next(
        candidate
        for candidate in prompt_workflow.load_tasks(tmp_path / "docs" / "tasks", "*.md")
        if candidate.key == "03-E4.1"
    )
    _task_line, block = prompt_workflow._task_citation_inputs(
        _roots(tmp_path)["repo"], entry, roadmap_dir="docs/tasks"
    )
    report = (_task_worktree(tmp_path) / FIXTURE_REPORT_REL).read_text(encoding="utf-8")
    assert prompt_workflow._preflight_report_gaps(
        report, done_block=block, cited_labels=["Design 09"]
    ) == []


# --------------------------------------------------------------------------- #
# Prompt and agent hygiene (requirement 6, and requirement 5's render assertion)
# --------------------------------------------------------------------------- #

#: The positional arity the ``P0`` stage passes (``aidw/stage_registry.py``).
PREFLIGHT_VARIABLES = ("03", "E4", "E4.1")


def _rendered(name: str, variables: tuple[str, ...] = PREFLIGHT_VARIABLES) -> str:
    return " ".join(
        render_prompt_file(toolkit_root() / "prompts" / name, list(variables)).split()
    )


def test_the_preflight_prompt_states_the_report_contract() -> None:
    """The prompt and the checker share one contract: the values, fields and dispositions."""
    rendered = _rendered("preflight.md")

    assert "implementation_results_dir" in rendered
    assert "preflight-report.md" in rendered
    for value in prompt_workflow.PREFLIGHT_VERDICTS:
        assert f"`{value}`" in rendered, value
    for field in prompt_workflow.PREFLIGHT_DECISION_FIELDS:
        assert f"{field}" in rendered, field
    assert f"`{prompt_workflow.COVERAGE_BREAK}`" in rendered
    assert "decision <n>" in rendered
    assert "cited <label>" in rendered
    assert "`entry`" in rendered


def test_the_preflight_prompt_ships_and_passes_the_inventory_check() -> None:
    """Requirement 6: listed in ``REQUIRED_PROMPTS``, so a rename fails ``prompts check``."""
    assert "preflight.md" in inventory.REQUIRED_PROMPTS
    assert (toolkit_root() / "prompts" / "preflight.md").is_file()
    # `check_defaults` is the whole-tree half of `aidw prompts check`, so an empty issue list
    # is the shipped prompt passing it — `preflight.md` is swept by the same sentinel checks
    # as every other prompt, not carved out.
    assert inventory.check_defaults(toolkit_root()) == []


def test_the_preflight_agent_is_shipped_with_write_tools_and_a_fresh_session() -> None:
    """Requirement 6: ``read`` + ``bash`` + ``write``, deny-by-default, fresh session."""
    agents, issues = load_all(toolkit_root(), toolkit_root())
    agent = agents["preflight"]

    assert [issue for issue in issues if issue.level == "error"] == []
    assert agent.issues == []
    assert agent.tools == ["read", "bash", "write"]
    assert agent.session == "fresh"
    assert "preflight" not in READ_ONLY_AGENTS
    assert agent.agents_md is not None
    assert (toolkit_root() / agent.agents_md).is_file()


def test_the_task_prompt_states_the_preflight_dependency_and_the_sizing_rule() -> None:
    """Requirement 5, render-asserted: the author reads the report and refuses an oversized entry."""
    rendered = _rendered("task-prompt.md", ("02", "L5", "L5.2"))

    assert "preflight-report.md" in rendered
    assert "implementation_results_dir" in rendered
    # The sizing rule, its two triggers and its refusal channel.
    assert "temporary-surface retirement" in rendered
    assert "more than two doc/schema/test re-baselines" in rendered
    assert "`blocked: <reason>`" in rendered
    assert "one entry per deliverable class" in rendered


def test_the_task_prompt_no_longer_routes_an_open_decision_into_ask() -> None:
    """The old "ask, never guess" clause must not keep doing the preflight's job."""
    rendered = _rendered("task-prompt.md", ("02", "L5", "L5.2"))

    # No "ask" channel for a foreseeable open decision, and no place to park one.
    assert "ask, never guess" not in rendered
    assert "stop and ask rather than guessing" not in rendered
    assert "goes in the prompt's `Open decisions (blocking)` section" not in rendered
    # The replacement contract: the preflight settled it, or it is a blocked report.
    assert "must carry **no** `Open decisions (blocking)` entry" in rendered
    assert "never delegated to this clause" in rendered


def test_a_declared_prompt_stage_list_must_now_name_p0() -> None:
    """The documented gate impact: a repo-declared ``prompt`` list includes the new core stage."""
    from aidw import stage_registry

    issues = stage_registry.validate_stage_list("prompt", [{"id": "P1"}])
    messages = " ".join(issue.message for issue in issues)
    assert "`P0`" in messages
    assert "core stage cannot be removed" in messages

    assert (
        stage_registry.validate_stage_list("prompt", [{"id": "P0"}, {"id": "P1"}]) == []
    )
