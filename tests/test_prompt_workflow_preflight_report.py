"""The planning preflight's report — its checker and the ladder rung that reads it.

The entry's own acceptance yardstick is the C5.2 preflight that "settled two seams and missed
two": an owner decision nobody enumerated became a prompt clause an unattended implement run
stopped on. 07-C8.3 makes the report **committed evidence a human produces**, and `aidw prompt`
only reads it, so two things make that yardstick hold:

* the report has a **mechanical** shape — a bare ``Verdict:`` line in a closed three-value
  vocabulary, numbered decisions with four required fields, and a coverage section that
  reproduces the entry's ``Done when`` block verbatim behind one disposition per fragment —
  validated by :func:`aidw.workflows.prompt._preflight_report_gaps`, which is pure and Pi-free;
* the free-check ladder's last rung (:func:`aidw.workflows.prompt._phase_base`, gated on the
  resolved ``require_preflight``) acts on a verdict only after that check passes: absent or
  unreadable is exit 2 naming the path and its human-run producer, a defect is exit 3,
  ``NEEDS A DECISION FIRST`` is exit 2 and ``BLOCKED`` exit 3, and every one of those lands
  before any branch, run record or prompt file exists. ``READY`` continues to the author. The
  rung writes, moves, commits and invokes nothing.

The section split mirrors the code: the checker's contract first (hand-calculated examples,
fail-closed shapes, purity, and the seeded property sweep), then the rung's behaviour over the
harness's fake-stage seam and the retired-surface sweep, then the shipped prompt/agent hygiene
(the prompt and agent are retained byte-identical and unreferenced until 07-C8.4 re-renders
them). Nothing here invokes Pi.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from pathlib import Path

import pytest

from aidw import git, inventory, state
from aidw import runner as runner_mod
from aidw.config import READ_ONLY_AGENTS, load_all
from aidw.paths import toolkit_root
from aidw.prompts import render_prompt_file
from aidw.workflows import prompt as prompt_workflow
from aidw.workflows import citations

from prompt_workflow_harness import (
    ROADMAP_FIXTURE,
    RUN_LABEL,
    TASK_REVIEW_CHANGES,
    _explode_stage,
    _fake_stages,
    _make_control_repo,
    _patch_prompt_repo,
    _roots,
    _run_git,
    _runs_root,
    _task_worktree,
)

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
    return citations._preflight_report_gaps(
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
    assert citations._declared_preflight_verdict(report) == ("READY", [])


def test_every_verdict_value_is_read_and_nothing_else_is() -> None:
    """The three prompt-fixed values parse; a fourth value is a defect, not a guess."""
    for value in citations.PREFLIGHT_VERDICTS:
        verdict, defects = citations._declared_preflight_verdict(
            _report(verdict=value)
        )
        assert (verdict, defects) == (value, []), value

    report = _report(verdict="LGTM")
    verdict, defects = citations._declared_preflight_verdict(report)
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

    verdict, defects = citations._declared_preflight_verdict(report)
    assert verdict is None
    assert any(reason in defect for defect in defects), defects


def test_a_bold_verdict_and_a_trailing_full_stop_still_parse() -> None:
    """Emphasis is decoration and a full stop is punctuation — neither is part of the value."""
    verdict, defects = citations._declared_preflight_verdict(
        _report(verdict="**NEEDS A DECISION FIRST**.")
    )

    assert (verdict, defects) == ("NEEDS A DECISION FIRST", [])


def test_two_contradictory_verdict_lines_are_a_defect() -> None:
    """A report the workflow had to interpret is refused, never last-one-wins."""
    report = _report() + "\nVerdict: BLOCKED\n"

    verdict, defects = citations._declared_preflight_verdict(report)
    assert verdict is None
    assert any("contradictory `Verdict:` lines" in defect for defect in defects)


@pytest.mark.parametrize(
    "field", citations.PREFLIGHT_DECISION_FIELDS, ids=lambda name: name.lower()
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


def test_a_wrapped_field_value_is_read_whole() -> None:
    """A field is markdown prose: an indented continuation belongs to it.

    The producer wraps at ~90 columns, so a long ``Options:`` puts the `` | `` on the second
    physical line. Reading only the first line called that "one option" — a false defect in
    a well-formed report — so the value is folded back together.
    """
    report = _report(
        decisions=_decision(
            Options=(
                "the declared amount, because the spec names it | a fixed constant\n"
                "  that the spec never names"
            )
        ),
        coverage=_coverage(("decision 1", FIXTURE_BLOCK)),
    )

    assert _gaps(report) == []


def test_a_wrapped_single_option_is_still_one_option() -> None:
    """Folding must not turn one wrapped option into two: the `` | `` is still required."""
    report = _report(
        decisions=_decision(Options="the declared amount\n  and nothing else"),
        coverage=_coverage(("decision 1", FIXTURE_BLOCK)),
    )

    gaps = _gaps(report)
    assert any("names one option" in gap for gap in gaps), gaps


def test_a_fold_does_not_leak_past_a_section_heading() -> None:
    """A field's value ends at the next heading, so the fold cannot swallow coverage."""
    report = _report(
        decisions=_decision(Costs="A — one field to thread"),
        coverage=_coverage(("decision 1", FIXTURE_BLOCK)),
    )

    assert _gaps(report) == []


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
            ("entry", f"  and the second clause.{citations.COVERAGE_BREAK}"),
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
    flat = citations.COVERAGE_BREAK.join(lines)
    per_line = [fragment + citations.COVERAGE_BREAK for fragment in lines[:-1]]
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
# The rung: the committed report as the ladder's last check (requirements 1–4)
# --------------------------------------------------------------------------- #

#: The target config that turns the rung on — 07-C8.3's opt-in top-level key.
_PREFLIGHT_ON = "schema_version: 1\nrequire_preflight: true\n"

#: The same key declared **off**: a declaration, not an absence, and a different provenance.
_PREFLIGHT_OFF = "schema_version: 1\nrequire_preflight: false\n"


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


def _rung_repo(
    tmp_path: Path,
    *,
    report: str | None = None,
    config_text: str = _PREFLIGHT_ON,
    roadmap: str = ROADMAP_FIXTURE,
) -> None:
    """A committed control repo whose config opts in, optionally carrying the report.

    The report goes into the **seed** commit, so it is committed on the base branch: the rung
    reads committed evidence, and the dirty-control-tree refusal precedes it.
    """
    files = {
        "docs/tasks/03 - Test Phase.md": roadmap,
        "aidw/config.yaml": config_text,
    }
    if report is not None:
        files[FIXTURE_REPORT_REL] = report
    _make_control_repo(tmp_path, files=files)


def _no_pi(monkeypatch) -> None:
    """Fail the test if anything reaches Pi: the rung is Python-only."""

    def explode(*args: object, **kwargs: object) -> object:
        raise AssertionError("the rung must never invoke Pi")

    monkeypatch.setattr(runner_mod, "execute", explode)


def _assert_nothing_exists(tmp_path: Path) -> None:
    """A refusal leaves no branch, worktree, run record or prompt file behind."""
    assert state.list_runs(_runs_root(tmp_path)) == []
    assert git.worktree_for_branch(tmp_path, "03-E4.1") is None
    assert not _task_worktree(tmp_path).exists()
    assert not (tmp_path / "docs" / "implementation-results" / "03-E4.1" / "03-E4.1-prompt.md").exists()


def _commit_removal(repo: Path, rel: str) -> None:
    """Delete ``rel`` and commit the deletion, so a real run still sees a clean tree."""
    (repo / rel).unlink()
    _run_git(["add", "-A"], repo)
    _run_git(["commit", "-qm", "drop report"], repo)


def test_an_absent_report_refuses_exit_2_naming_path_and_producer(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Requirement 2: the ladder's last rung is a read, and nothing exists yet."""
    _rung_repo(tmp_path)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)
    _no_pi(monkeypatch)

    assert _run(tmp_path) == 2

    err = capsys.readouterr().err
    assert "absent or unreadable" in err
    assert FIXTURE_REPORT_REL in err
    # 07-C8.4 re-pointed the producer: the message names the shipped command that writes
    # the report now, never the `.pi/` diagnostic this task deleted.
    assert "aidw preflight" in err
    assert "task-preflight.md" not in err
    assert "pi -p" not in err
    # The rung writes nothing.
    assert not (tmp_path / FIXTURE_REPORT_REL).exists()
    _assert_nothing_exists(tmp_path)


def test_an_unreadable_report_maps_to_the_absent_refusal(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """An `OSError` is "no usable report at all" (exit 2), never a structural defect (3).

    A directory in the report's place is the committed, chmod-free way to make the read
    fail: git tracks the file inside it, so the control tree stays clean and the rung really
    reaches ``read_text``.
    """
    _rung_repo(tmp_path, report=None)
    (tmp_path / FIXTURE_REPORT_REL / "inside.txt").parent.mkdir(parents=True)
    (tmp_path / FIXTURE_REPORT_REL / "inside.txt").write_text("x\n", encoding="utf-8")
    _run_git(["add", "-A"], tmp_path)
    _run_git(["commit", "-qm", "report path is a directory"], tmp_path)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)
    _no_pi(monkeypatch)

    assert _run(tmp_path) == 2

    err = capsys.readouterr().err
    assert "absent or unreadable" in err
    assert FIXTURE_REPORT_REL in err
    _assert_nothing_exists(tmp_path)


def test_a_structurally_defective_report_refuses_exit_3(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A report the checker cannot trust is exit 3 — never the exit-2 decision signal."""
    _rung_repo(
        tmp_path,
        report=_report(coverage=_coverage(("entry", "not the entry's Done when block"))),
    )
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)
    _no_pi(monkeypatch)

    assert _run(tmp_path) == 3

    err = capsys.readouterr().err
    assert "cannot be acted on" in err
    assert "do not reproduce the entry's `Done when` block" in err
    _assert_nothing_exists(tmp_path)


def test_needs_a_decision_first_refuses_exit_2_before_anything_exists(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Requirement 2/4: the well-formed decision verdict keeps 07-C8.2's exit 2."""
    _rung_repo(
        tmp_path,
        report=_report(
            verdict="NEEDS A DECISION FIRST",
            decisions=_decision(),
            coverage=_coverage(("decision 1", FIXTURE_BLOCK)),
        ),
    )
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)
    _no_pi(monkeypatch)

    assert _run(tmp_path) == 2

    err = capsys.readouterr().err
    assert FIXTURE_REPORT_REL in err
    assert "NEEDS A DECISION FIRST" in err
    # The pinned repair instruction survives; the false "re-run `aidw prompt`" does not.
    assert "remove the stale report" in err
    assert "re-run `aidw prompt`" not in err
    # The repair names the report's own PR, which is where the answer is committed.
    assert "report's own PR" in err
    _assert_nothing_exists(tmp_path)


def test_blocked_refuses_exit_3(tmp_path: Path, monkeypatch, capsys) -> None:
    """`BLOCKED` mirrors the author's own ``blocked:`` report: exit 3, needs human."""
    _rung_repo(tmp_path, report=_report(verdict="BLOCKED"))
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)
    _no_pi(monkeypatch)

    assert _run(tmp_path) == 3

    err = capsys.readouterr().err
    assert "BLOCKED" in err and FIXTURE_REPORT_REL in err
    assert "remove the stale report" in err
    assert "re-run `aidw prompt`" not in err
    _assert_nothing_exists(tmp_path)


def test_ready_proceeds_to_the_author_and_never_takes_the_report(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Requirement 1: `READY` continues, and the report stays out of this run's artifacts."""
    _rung_repo(tmp_path, report=_report())
    seen, fake = _fake_stages("## Verdict\n\n**Approve**\n", approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    _no_pi(monkeypatch)

    assert _run(tmp_path) == 0

    assert [name for name, _, _ in seen] == ["task-prompt", "task-review-1"]
    assert "preflight: docs/implementation-results/03-E4.1/preflight-report.md [READY]" in (
        capsys.readouterr().out
    )
    worktree = _task_worktree(tmp_path)
    # The report is committed evidence on the base branch, so the task worktree inherits it
    # unchanged — and this run still owns only the prompt: the single commit's change set
    # against `main` is the prompt alone, so the report is neither moved nor re-committed.
    assert (tmp_path / FIXTURE_REPORT_REL).is_file()
    assert (worktree / FIXTURE_REPORT_REL).is_file()
    assert git.status_short(tmp_path) == ""
    assert git.status_short(worktree) == ""
    assert git.changed_files(worktree, "main") == [
        "docs/implementation-results/03-E4.1/03-E4.1-prompt.md",
    ]


def test_the_rung_reads_the_control_tree_not_the_task_worktree(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A report present only in the task worktree is refused as absent.

    The preflight's own PR is merged to the base branch before the task runs, so the copy
    that counts is the control worktree's. Committing the report in the task worktree and
    nowhere else is exactly the state the rung must not be satisfied by.
    """
    _rung_repo(tmp_path)
    created = git.add_worktree(tmp_path, "03-E4.1")
    assert created is not None
    worktree = _task_worktree(tmp_path)
    report_path = worktree / FIXTURE_REPORT_REL
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(_report(), encoding="utf-8")
    _run_git(["add", "-A"], worktree)
    _run_git(["commit", "-qm", "report in the task worktree only"], worktree)
    monkeypatch.setattr(prompt_workflow, "run_stage", _explode_stage)
    _no_pi(monkeypatch)

    assert _run(tmp_path) == 2

    err = capsys.readouterr().err
    assert "absent or unreadable" in err
    assert FIXTURE_REPORT_REL in err
    assert report_path.is_file()
    assert not (tmp_path / FIXTURE_REPORT_REL).exists()


@pytest.mark.parametrize(
    ("label", "config_text"),
    [("absent-key", None), ("declared-false", _PREFLIGHT_OFF)],
    ids=["key-absent", "key-explicitly-false"],
)
def test_without_the_key_a_run_proceeds_exactly_as_before(
    tmp_path: Path, monkeypatch, label: str, config_text: str | None
) -> None:
    """The opt-in: an absent key and a declared `false` both keep today's behaviour."""
    if config_text is None:
        _patch_prompt_repo(tmp_path, monkeypatch)
    else:
        _patch_prompt_repo(tmp_path, monkeypatch, config_text=config_text)
    seen, fake = _fake_stages("## Verdict\n\n**Approve**\n", approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    _no_pi(monkeypatch)

    assert _run(tmp_path) == 0

    assert seen[0][0] == "task-prompt"
    # No report was demanded, and none was invented.
    assert not (tmp_path / FIXTURE_REPORT_REL).exists()
    assert not (_task_worktree(tmp_path) / FIXTURE_REPORT_REL).exists()


def test_a_dry_run_notes_the_rung_plans_normally_and_writes_nothing(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Z14/Z19: a dry run reports the requirement as a note and never refuses."""
    _rung_repo(tmp_path)  # the key is on, the report is absent
    _seen, fake = _fake_stages("## Verdict\n\n**Approve**\n", approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", fake)
    _no_pi(monkeypatch)

    code = _run(tmp_path, dry_run=True, no_fetch=True)

    assert code == 0
    out = capsys.readouterr().out
    assert "[dry-run] `require_preflight` is true" in out
    assert FIXTURE_REPORT_REL in out
    # The plan is the fresh baseline, unchanged: author plus first review.
    assert "stage:  task-prompt [succeeded]" in out
    assert "stage:  task-review-1 [succeeded] (planned)" in out
    # No `preflight` **stage** is planned: the rung is Python, so the plan is the two stages.
    assert not [line for line in out.splitlines() if line.startswith("stage:  preflight")]
    # No report, no branch, no worktree, no run directory.
    assert not (tmp_path / FIXTURE_REPORT_REL).exists()
    assert not _runs_root(tmp_path).exists()
    assert git.worktree_for_branch(tmp_path, "03-E4.1") is None
    assert not _task_worktree(tmp_path).exists()


def test_a_takeover_does_not_re_check_the_report(
    tmp_path: Path, monkeypatch
) -> None:
    """A resume never re-runs a run-scoped check: a deleted report must not refuse it."""
    _rung_repo(tmp_path, report=_report())
    _seen, failing = _fake_stages(TASK_REVIEW_CHANGES, approve_review=2)
    monkeypatch.setattr(prompt_workflow, "run_stage", failing)
    # Budget 1: the first review is terminal, so `Request changes` blocks the run (L4.1).
    assert _run(tmp_path, max_revisions=1) == 3
    assert state.list_runs(_runs_root(tmp_path))[-1].status == state.BLOCKED

    # The report is gone from the control tree, committed away, so the tree stays clean.
    _commit_removal(tmp_path, FIXTURE_REPORT_REL)
    _seen, approving = _fake_stages("## Verdict\n\n**Approve**\n", approve_review=1)
    monkeypatch.setattr(prompt_workflow, "run_stage", approving)
    _no_pi(monkeypatch)

    assert _run(tmp_path, resume=True) == 0


# --------------------------------------------------------------------------- #
# The retired surface — no stage, no writer (requirement 1's other half)
# --------------------------------------------------------------------------- #

#: The names 07-C8.2 added with the stage and 07-C8.3 deleted. None may survive under
#: ``aidw/``: a leftover reference is the stale claim this sweep exists to catch.
RETIRED_PREFLIGHT_STAGE_NAMES: tuple[str, ...] = (
    "_phase_preflight_stage",
    "_invoke_preflight_stage",
    "_adopt_preflight_report",
    "_preflight_report_context",
    "_refuse_preflight_not_adopted",
)


def _modules_naming(root: Path, names: Sequence[str]) -> list[tuple[str, str]]:
    """Every ``*.py`` under ``root`` that names one of ``names``, as ``(module, name)``.

    ``tests/test_cli.py``'s retired-chain sweep shape: ``Path.rglob("*.py")`` puts a
    ``__pycache__`` entry, the extensionless launcher and a non-Python file out of scope by
    construction rather than by an exclusion list.
    """
    return sorted(
        (path.relative_to(root).as_posix(), name)
        for path in root.rglob("*.py")
        for name in names
        if name in path.read_text(encoding="utf-8")
    )


def test_no_aidw_module_names_a_retired_preflight_stage_symbol() -> None:
    """Requirement 1: the stage and its whole writer surface are gone from the package."""
    assert _modules_naming(
        toolkit_root() / "aidw", RETIRED_PREFLIGHT_STAGE_NAMES
    ) == []


def test_the_retired_symbol_sweep_catches_a_module_that_names_one(
    tmp_path: Path,
) -> None:
    """The fail side: the sweep goes red on a module that names one (never vacuous)."""
    package = tmp_path / "aidw"
    (package / "workflows").mkdir(parents=True)
    (package / "cli.py").write_text("STAGE = 'prompt'\n", encoding="utf-8")
    (package / "workflows" / "prompt.py").write_text(
        '"""Runs `_invoke_preflight_stage`."""\n', encoding="utf-8"
    )
    # Neighbours the pattern must not reach: a compiled cache, the launcher, non-Python.
    (package / "__pycache__").mkdir()
    (package / "__pycache__" / "prompt.cpython-312.pyc").write_text(
        "_phase_preflight_stage", encoding="utf-8"
    )
    (package / "aidw").write_text("#!/usr/bin/env python\n# _adopt_preflight_report\n", encoding="utf-8")
    (package / "conventions.md").write_text("_preflight_report_context\n", encoding="utf-8")

    assert _modules_naming(package, RETIRED_PREFLIGHT_STAGE_NAMES) == [
        ("workflows/prompt.py", "_invoke_preflight_stage"),
    ]


def test_the_prompt_inventory_is_p1_plus_the_review_loop() -> None:
    """07-C8.3 removed `P0` from `prompt`; 07-C8.4 re-owned it for `aidw preflight`."""
    from aidw import stage_registry

    assert [stage.id for stage in stage_registry.get_workflow("prompt").stages] == ["P1"]
    # 07-C8.4: `P0` is a stage again — the sixth workflow's only core stage, never a prompt
    # stage, so the prompt vocabulary stays `P1` alone.
    assert [stage.id for stage in stage_registry.get_workflow("preflight").stages] == ["P0"]
    assert "P0" in stage_registry.STAGE_IDS
    assert stage_registry.validate_stage_list("prompt", [{"id": "P1"}]) == []


# --------------------------------------------------------------------------- #
# Prompt and agent hygiene (07-C8.3 requirement 8; 07-C8.4 re-rendered the prompt for `P0`)
# --------------------------------------------------------------------------- #

#: The prompt's positional arity — `P0` passes phase/epic/task (07-C8.4).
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
    for value in citations.PREFLIGHT_VERDICTS:
        assert f"`{value}`" in rendered, value
    for field in citations.PREFLIGHT_DECISION_FIELDS:
        assert f"{field}" in rendered, field
    assert f"`{citations.COVERAGE_BREAK}`" in rendered
    assert "decision <n>" in rendered
    assert "cited <label>" in rendered
    assert "`entry`" in rendered


def test_the_preflight_prompt_ships_and_passes_the_inventory_check() -> None:
    """Requirement 8: listed in ``REQUIRED_PROMPTS``, so a rename fails ``prompts check``."""
    assert "preflight.md" in inventory.REQUIRED_PROMPTS
    assert (toolkit_root() / "prompts" / "preflight.md").is_file()
    # `check_defaults` is the whole-tree half of `aidw prompts check`, so an empty issue list
    # is the shipped prompt passing it — `preflight.md` is swept by the same sentinel checks
    # as every other prompt, not carved out.
    assert inventory.check_defaults(toolkit_root()) == []


def test_the_preflight_agent_is_shipped_with_write_tools_and_a_fresh_session() -> None:
    """Requirement 8: ``read`` + ``bash`` + ``write``, deny-by-default, fresh session."""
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
    """The author still reads the committed report and enforces the sizing rule (render-asserted)."""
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


def test_a_declared_prompt_stage_list_names_p1_and_no_retired_p0() -> None:
    """The gate impact: a repo-declared ``prompt`` list is `P1` alone after 07-C8.3.

    `P0` is no longer a stage id, so a declaration that still names it is refused as an
    unknown id — the loud failure a renamed/retired stage should produce.
    """
    from aidw import stage_registry

    assert stage_registry.validate_stage_list("prompt", [{"id": "P1"}]) == []

    # The id is gone from the registry, so no stage lookup can resolve it any more.
    with pytest.raises(stage_registry.UnknownStageError):
        stage_registry.stage("prompt", "P0")
