"""Tests for review-finding extraction (docs/specs/04-workflows.md §8.3, Phase 5).

04-X5.1 adds the manifest's review identity (docs/specs/04-workflows.md §8.4,
docs/specs/08-decisions.md §17 Z98/Z99): :func:`aidw.findings.to_manifest` writes a required
top-level ``reviewId`` beside the findings, each finding's ``id`` stays the bare ``F{n}``, and
the scoped ``<reviewId>:<id>`` is composed by the publisher, never stored here. The identity's
shape is duplicated in the bundled ``logic.py`` (the scripts cannot import ``aidw``), and the
test below keeps the two homes equal — the same drift guard ``tests/test_target_config.py``
applies to the D5 marker literals.
"""

from __future__ import annotations

import importlib
import random
import sys
from pathlib import Path

from aidw import findings

#: A run id as ``aidw.state.new_run_id`` builds it, and the ``fix`` re-review form that adds the
#: loop iteration (Z98(2)).
RUN_ID = "20261208T105852Z-04-X5.1-review"
REVIEW_ID_ITER = "20261208T105852Z-pr-276-fix:iter2"

#: The bundled scripts are standalone (their own ``tests/conftest.py`` puts this directory on
#: ``sys.path``), so the pattern is loaded by module name rather than imported as a package.
SCRIPT_DIR = Path(__file__).resolve().parents[1] / "prompts" / "scripts" / "review-followup"

#: The exact per-finding manifest keys. Unchanged by X5.1: the scope is never stored per entry.
_ENTRY_KEYS = (
    "id",
    "priority",
    "confidence",
    "title",
    "whatFound",
    "whyItMatters",
    "triggerAndEffect",
    "where",
    "suggestedFix",
)

REVIEW = """\
## Code review findings

### Finding: loop misses the tail

Priority: Should fix
Confidence: 4
What I found: The loop stops one element early.
Why it matters: Callers lose the final record.
Trigger and effect: With three items, the third is never processed.
Where: packages/shared/src/list.ts:42
Suggested fix: Iterate with a `<`-bound to the array length.

Priority: Could fix
Confidence: 3
What I found: A helper is duplicated in two modules.
Why it matters: The copies can drift apart.
Trigger and effect: None observable today.
Where: packages/shared/src/util.ts:10
Suggested fix: Extract one helper.

## Verdict

**Request changes** — the first finding is real.
"""

APPROVED = """\
No findings.

## Verdict

**Approve** — the change is correct.
"""

#: The reviewer sometimes bolds the whole label line (``**Priority: Should fix**``)
#: and the label with the colon (``**What I found:** ...``). Both must parse.
BOLD_REVIEW = """\
## Findings

**Priority: Should fix**
**Confidence: 5**

**What I found:** The importer enumeration omits a real fourth importer.
**Why it matters:** Literal compliance produces a non-building PR.
**Trigger and effect:** Any implementation that trusts the list.
**Where:** `services/player-api/src/handlers/__tests__/ws-message.test.ts:19,781`
**Suggested fix:** Add the missing importer to the list and the deliverables.

**Priority: Could fix**
**Confidence: 3**

**What I found:** The annotations contradict the import strategy.
**Why it matters:** Minor diff noise.
**Trigger and effect:** The implementer picks either strategy.
**Where:** docs/task-prompts/03-E4.1-prompt.md, Deliverables.
**Suggested fix:** Pick one strategy and align the annotations.

## Verdict

Request changes — one should-fix item remains.
"""


def test_parse_two_findings() -> None:
    parsed, problems = findings.parse_review_findings(REVIEW)
    assert problems == []
    assert [f.priority for f in parsed] == ["should-fix", "could-fix"]
    assert [f.confidence for f in parsed] == [4, 3]
    assert parsed[0].where == "packages/shared/src/list.ts:42"


def test_to_manifest_carries_the_review_id_beside_bare_finding_ids() -> None:
    """The manifest shape Z99(1)/(2) fixes: one top-level identity, bare per-finding ids.

    Hand-calculated: two findings under the re-review identity keep ``F1``/``F2`` and the
    identity is written once, at the top level — the publisher composes ``<reviewId>:<id>``.
    """
    parsed, _ = findings.parse_review_findings(REVIEW)
    manifest = findings.to_manifest(parsed, review_id=REVIEW_ID_ITER)

    assert list(manifest) == ["reviewId", "findings"]
    assert manifest["reviewId"] == "20261208T105852Z-pr-276-fix:iter2"
    assert [f["id"] for f in manifest["findings"]] == ["F1", "F2"]
    # No entry carries the identity, fused or otherwise: the scope is composed downstream.
    assert all(REVIEW_ID_ITER not in entry["id"] for entry in manifest["findings"])
    assert all(set(entry) == set(_ENTRY_KEYS) for entry in manifest["findings"])


def test_to_manifest_shape() -> None:
    parsed, _ = findings.parse_review_findings(REVIEW)
    manifest = findings.to_manifest(parsed, review_id=RUN_ID)
    assert [f["id"] for f in manifest["findings"]] == ["F1", "F2"]
    assert manifest["findings"][0]["title"] == "The loop stops one element early"
    assert set(manifest["findings"][0]) == set(_ENTRY_KEYS)


def test_to_manifest_fails_closed_on_an_identity_the_publisher_would_refuse() -> None:
    """A run can never write a manifest the publisher cannot publish.

    Missing, empty, whitespace-bearing, colon-fused (``:iter<N>`` is the only colon allowed) and
    a double-scoped value are all refused rather than written and rejected one stage later.
    """
    parsed, _ = findings.parse_review_findings(REVIEW)
    for bad in (
        "",
        " lead",
        "x:y",
        "with space",
        "20261208T105852Z-pr-276-fix:iter2:F3",
        "-leading-dash",
        ":iter2",
    ):
        try:
            findings.to_manifest(parsed, review_id=bad)
        except ValueError as error:
            assert "review identity" in str(error)
        else:  # pragma: no cover - the assertion is the contract
            raise AssertionError(f"{bad!r} must be refused")
    # Positive control: both shapes the write sites pass are accepted.
    for good in (RUN_ID, REVIEW_ID_ITER):
        assert findings.to_manifest(parsed, review_id=good)["reviewId"] == good


def test_the_review_id_pattern_has_one_shape_on_both_sides() -> None:
    """The two homes of the identity pattern cannot drift.

    ``aidw`` cannot import the copy-portable scripts and the scripts cannot import ``aidw``, so
    the pattern is written twice; this guard fails on editing one without the other, exactly as
    ``tests/test_target_config.py`` does for the frozen marker templates.
    """
    if str(SCRIPT_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPT_DIR))
    logic = importlib.import_module("logic")

    assert logic.REVIEW_ID_RE.pattern == findings.REVIEW_ID_RE.pattern
    # Non-vacuous in both directions: the same accepted and refused samples.
    for value in (RUN_ID, REVIEW_ID_ITER, "x"):
        assert bool(findings.REVIEW_ID_RE.match(value)) is bool(
            logic.REVIEW_ID_RE.match(value)
        )
    for value in ("", "x:y", "with space", "20261208T105852Z-x:iter2:F3"):
        assert findings.REVIEW_ID_RE.match(value) is None
        assert logic.REVIEW_ID_RE.match(value) is None


def test_approve_has_no_findings() -> None:
    parsed, problems = findings.parse_review_findings(APPROVED)
    assert parsed == []
    assert problems == []


FENCED_REVIEW = """\
## Findings

```text
Priority: Should fix
Confidence: 4
What I found: The closing fence must not be absorbed.
Why it matters: The value would carry stray markdown.
Trigger and effect: Any fenced finding block.
Where: packages/shared/src/list.ts:42
Suggested fix: Iterate with a `<`-bound to the array length.
```

## Verdict

Request changes
"""


def test_a_closing_fence_is_not_absorbed_into_the_last_field() -> None:
    parsed, problems = findings.parse_review_findings(FENCED_REVIEW)
    assert problems == []
    assert parsed[0].suggested_fix == "Iterate with a `<`-bound to the array length."
    assert "```" not in parsed[0].suggested_fix


def test_partition_findings_splits_on_blocking_priority() -> None:
    parsed, _ = findings.parse_review_findings(REVIEW)
    blocking, non_blocking = findings.partition_findings(parsed)
    assert [f.priority for f in blocking] == ["should-fix"]
    assert [f.priority for f in non_blocking] == ["could-fix"]


def test_render_could_fix_block_carries_every_finding_in_one_stage() -> None:
    parsed, _ = findings.parse_review_findings(REVIEW)
    _, non_blocking = findings.partition_findings(parsed)
    block = findings.render_could_fix_block(non_blocking)
    assert block.startswith("## Non-blocking (could-fix) review finding to address together")
    assert "The review raised 1 non-blocking finding." in block
    assert "Suggested fix: Extract one helper." in block
    assert block.count("```text") == 1


def test_bold_label_lines_still_parse() -> None:
    """Regression: a reviewer that bolds the whole label line must not break parsing."""
    parsed, problems = findings.parse_review_findings(BOLD_REVIEW)
    assert problems == []
    assert [f.priority for f in parsed] == ["should-fix", "could-fix"]
    assert [f.confidence for f in parsed] == [5, 3]
    assert parsed[0].what_found == "The importer enumeration omits a real fourth importer."
    assert parsed[0].where == "`services/player-api/src/handlers/__tests__/ws-message.test.ts:19,781`"
    assert findings.findings_summary(parsed) == "2 findings (1 should-fix, 1 could-fix)"


def test_unknown_priority_fails_closed() -> None:
    text = "Priority: Critical\nConfidence: 5\nWhat I found: x\n"
    parsed, problems = findings.parse_review_findings(text)
    assert len(parsed) == 1
    assert any("unknown priority" in p for p in problems)


def test_invalid_confidence_fails_closed() -> None:
    text = (
        "Priority: Must fix\nConfidence: 9\nWhat I found: x\nWhy it matters: y\n"
        "Trigger and effect: z\nWhere: a:1\nSuggested fix: b\n"
    )
    _, problems = findings.parse_review_findings(text)
    assert any("invalid confidence" in p for p in problems)


def test_missing_field_fails_closed() -> None:
    text = "Priority: Must fix\nConfidence: 3\nWhat I found: x\n"
    _, problems = findings.parse_review_findings(text)
    assert any("missing whyItMatters" in p for p in problems)


def test_findings_summary_counts_by_priority() -> None:
    parsed, problems = findings.parse_review_findings(REVIEW)
    assert problems == []
    assert findings.findings_summary(parsed) == "2 findings (1 should-fix, 1 could-fix)"


def test_findings_summary_uses_the_singular() -> None:
    parsed, _ = findings.parse_review_findings(
        "Priority: Must fix\nConfidence: 5\nWhat I found: x\nWhy it matters: y\n"
        "Trigger and effect: z\nWhere: a:1\nSuggested fix: b\n"
    )
    assert findings.findings_summary(parsed) == "1 finding (1 must-fix)"


def test_findings_summary_without_findings() -> None:
    assert findings.findings_summary([]) == "no machine-readable findings"


def test_findings_summary_names_an_unparseable_priority() -> None:
    parsed, _ = findings.parse_review_findings(
        "Priority: Critical\nConfidence: 3\nWhat I found: x\nWhy it matters: y\n"
        "Trigger and effect: z\nWhere: a:1\nSuggested fix: b\n"
    )
    assert findings.findings_summary(parsed) == "1 finding (1 unparseable priority)"


def test_finding_title_is_derived_from_what_i_found() -> None:
    parsed, _ = findings.parse_review_findings(REVIEW)
    assert findings.finding_title(parsed[0]) == "The loop stops one element early"


def test_render_finding_block_reemits_the_reviewer_format() -> None:
    parsed, _ = findings.parse_review_findings(REVIEW)
    block = findings.render_finding_block(parsed[0], index=1, total=2)
    assert block.startswith("## Review finding 1 of 2 to address")
    assert "Fix exactly this finding" in block
    assert "Priority: should-fix" in block
    assert "Confidence: 4" in block
    assert "What I found: The loop stops one element early." in block
    assert "Where: packages/shared/src/list.ts:42" in block
    assert "Suggested fix: Iterate with a `<`-bound to the array length." in block


# ── Later-round per-finding verdicts (M4) ───────────────────────────────────────────
#
# The delta brief requires a `Verdict on this finding:` line per previous finding from
# round 2 on. Those blocks are verdicts on *earlier* findings, so a `resolved` one must not
# count as blocking — otherwise an approving review that resolved everything reads as
# "Approve with N blocking findings" and M2 blocks the run. Observed on PR #282 / 04-A1.3
# (2026-11-16): the review said "Approve — prior findings resolved, no new defects" and the
# run was still blocked with `findings=2/2`.

#: The shape that blocked the run: two previous findings, both resolved, both still
#: carrying their original blocking priority.
RESOLVED_ROUND = """\
## Previous-review findings — per-finding verdicts

Priority: Must fix
Confidence: 5
What I found: The Done when required a live 201 without A1.4's endpoints.
Why it matters: The implementer would chase an impossible green.
Trigger and effect: Every run of this task.
Where: Previous prompt Done when.
Suggested fix: Condition it on A1.4.
Verdict on this finding: resolved. The current prompt conditions the `201` on A1.4.

Priority: Should fix
Confidence: 5
What I found: Design 11 §3 was cited as a REST placement rule.
Why it matters: The authority chain did not match the source text.
Trigger and effect: A reader trusting the citation.
Where: Previous prompt header citation block.
Suggested fix: Correct the citation.
Verdict on this finding: resolved. The header now attributes placement to A1.2.

## New findings

No new findings.

Verdict: Approve — prior findings resolved, no new defects.
"""


def test_a_resolved_finding_keeps_its_priority_but_stops_blocking() -> None:
    """The block still parses (the record keeps it); only its blocking status changes."""
    parsed, problems = findings.parse_review_findings(RESOLVED_ROUND)

    assert problems == []
    assert [f.priority for f in parsed] == ["must-fix", "should-fix"]
    assert [f.resolution for f in parsed] == [
        findings.RESOLVED,
        findings.RESOLVED,
    ]
    blocking, non_blocking = findings.partition_findings(parsed)
    # Both are resolved, so neither needs a fix stage, and neither is fed to the
    # could-fix batch (which would ask an agent to fix something already closed).
    assert blocking == []
    assert non_blocking == []
    # The record keeps them: the manifest still publishes all findings.
    assert len(findings.to_manifest(parsed, review_id=RUN_ID)["findings"]) == 2


def test_the_verdict_does_not_bleed_into_the_preceding_field() -> None:
    """`Verdict on this finding` is its own field, not appended to `Where`."""
    parsed, _ = findings.parse_review_findings(RESOLVED_ROUND)

    assert parsed[0].where == "Previous prompt Done when."
    assert "resolved" not in parsed[0].where


def test_an_unresolved_verdict_still_blocks() -> None:
    """`not resolved` and `newly contradicted` are live findings."""
    for verdict, expected in (
        ("not resolved. The prompt still owes A1.4.", findings.NOT_RESOLVED),
        ("newly contradicted. The fix broke the trap.", findings.NEWLY_CONTRADICTED),
    ):
        text = RESOLVED_ROUND.replace(
            "Verdict on this finding: resolved. The current prompt conditions the `201` on A1.4.",
            f"Verdict on this finding: {verdict}",
        )
        parsed, problems = findings.parse_review_findings(text)

        assert problems == [], verdict
        assert parsed[0].resolution == expected, verdict
        blocking, _ = findings.partition_findings(parsed)
        assert [f.what_found for f in blocking] == [
            "The Done when required a live 201 without A1.4's endpoints."
        ], verdict


def test_an_absent_verdict_still_blocks() -> None:
    """Round 1 has no verdict line; nothing about that changes."""
    parsed, problems = findings.parse_review_findings(REVIEW)

    assert problems == []
    assert [f.resolution for f in parsed] == ["", ""]
    blocking, _ = findings.partition_findings(parsed)
    assert len(blocking) == 1  # the should-fix one


def test_an_unrecognised_verdict_fails_closed_as_blocking() -> None:
    """A wording the parser does not know keeps the finding blocking, without a problem."""
    text = RESOLVED_ROUND.replace(
        "Verdict on this finding: resolved. The current prompt conditions the `201` on A1.4.",
        "Verdict on this finding: partially addressed, see above.",
    )
    parsed, problems = findings.parse_review_findings(text)

    assert problems == []
    assert parsed[0].resolution == ""
    blocking, non_blocking = findings.partition_findings(parsed)
    # The unrecognised one blocks; the other is resolved, so it needs no stage.
    assert [f.what_found for f in blocking] == [
        "The Done when required a live 201 without A1.4's endpoints."
    ]
    assert non_blocking == []


def test_a_resolved_could_fix_is_still_non_blocking() -> None:
    """Priority decides non-blocking; the verdict only ever clears a blocking one."""
    text = REVIEW.replace(
        "Suggested fix: Extract one helper.",
        "Suggested fix: Extract one helper.\nVerdict on this finding: not resolved.",
    )
    parsed, problems = findings.parse_review_findings(text)

    assert problems == []
    blocking, non_blocking = findings.partition_findings(parsed)
    assert len(blocking) == 1
    assert [f.priority for f in non_blocking] == ["could-fix"]


def test_re_render_keeps_the_verdict_so_a_shrink_cannot_clear_it() -> None:
    """`render_previous_review` shrinks the previous review; the verdict must survive it."""
    parsed, _ = findings.parse_review_findings(RESOLVED_ROUND)

    rendered = findings._finding_text_block(parsed[0])

    assert "Verdict on this finding: resolved" in rendered
    reparsed, _ = findings.parse_review_findings(rendered)
    assert reparsed[0].resolution == findings.RESOLVED


# ── X2.1: the verdict label is one stated contract (docs/specs/04-workflows.md §8.1, docs/specs/08-decisions.md §17 Z25) ─────────────
#
# The delta brief names three *values* and (before X2.1) never the *label*, so the live
# `20261128T110942Z-04-B2.1-prompt` reviewer wrote the natural reading — `Resolution
# verdict: resolved` — and the parser read no verdict at all, leaving M2 to stop an
# approving review. The label is now a **closed alias list** on `_LABELS`, spelled once in
# `RESOLUTION_LABELS`; these pins prove each accepted spelling clears its finding and that
# nothing outside the list is a label.

#: The three accepted spellings (X2.1 decision (a)), with the field value each must yield.
ACCEPTED_VERDICT_LABELS = (
    (findings.RESOLUTION_LABEL, "resolved. The current prompt conditions the `201` on A1.4."),
    ("Resolution verdict", "resolved. The current prompt conditions the `201` on A1.4."),
    ("Finding verdict", "resolved. The current prompt conditions the `201` on A1.4."),
)


def _restated_under(label: str, value: str) -> str:
    """`RESOLVED_ROUND` with its canonical verdict label replaced by ``label``."""
    return RESOLVED_ROUND.replace(
        "Verdict on this finding: resolved. The current prompt conditions the `201` on A1.4.",
        f"{label}: {value}",
    )


def test_every_accepted_verdict_label_clears_its_finding() -> None:
    """Hand-calculated alias table: each of the three spellings resolves its finding.

    `Where`-field separation is asserted per alias too: a recognised label is a field, so
    its value must not bleed into the preceding `Suggested fix` text.
    """
    assert len(ACCEPTED_VERDICT_LABELS) == 3

    for label, value in ACCEPTED_VERDICT_LABELS:
        # The canonical spelling is the fixture's own baseline; the aliases rewrite it.
        text = _restated_under(label, value)

        parsed, problems = findings.parse_review_findings(text)

        assert problems == [], label
        assert parsed[0].resolution == findings.RESOLVED, label
        assert parsed[0].where == "Previous prompt Done when.", label
        assert "resolved" not in parsed[0].suggested_fix, label
        blocking, non_blocking = findings.partition_findings(parsed)
        assert blocking == [], label
        assert non_blocking == [], label


def test_the_whole_review_declaration_line_is_not_a_per_finding_verdict() -> None:
    """The (a) regression: `Verdict: Approve` is M3's declaration, never a finding field.

    `RESOLVED_ROUND` ends with `Verdict: Approve — prior findings resolved, no new
    defects.` Adding bare `verdict` to `_LABELS` writes that declaration into the last
    finding's `resolution` (whose normalised value is ``""``), clobbering a parsed
    `resolved` back to blocking and firing M2 — the exact stop X2.1 exists to remove. The
    closing half of the test reintroduces the alias through ``monkeypatch`` (never by
    editing the module) to prove the guard is live rather than vacuous.
    """
    assert RESOLVED_ROUND.rstrip().endswith(
        "Verdict: Approve — prior findings resolved, no new defects."
    )
    assert "verdict" not in findings._LABELS
    assert "resolution" not in findings._LABELS

    parsed, problems = findings.parse_review_findings(RESOLVED_ROUND)

    assert problems == []
    assert [f.resolution for f in parsed] == [findings.RESOLVED, findings.RESOLVED]
    blocking, _ = findings.partition_findings(parsed)
    assert blocking == []
    # The declaration line is prose, so it never lands in a parsed field.
    assert all("Approve" not in f.what_found for f in parsed)


def test_the_bare_verdict_alias_would_re_block_the_resolved_round(monkeypatch) -> None:
    """Live guard for decision (a): the excluded alias really does break `RESOLVED_ROUND`.

    Non-vacuity for `test_the_whole_review_declaration_line_is_not_a_per_finding_verdict`:
    with `verdict` mapped to the resolution field, `_collect_blocks` keeps the last finding
    current across the `## New findings`/`## Verdict` headings, so the declaration's value is
    appended to that finding's `resolution` and the normaliser reads it as absent.
    """
    monkeypatch.setitem(findings._LABELS, "verdict", "resolution")

    parsed, problems = findings.parse_review_findings(RESOLVED_ROUND)

    assert problems == []
    assert [f.resolution for f in parsed] == [findings.RESOLVED, ""]
    blocking, _ = findings.partition_findings(parsed)
    assert [f.what_found for f in blocking] == [
        "Design 11 §3 was cited as a REST placement rule."
    ]


def test_an_unrecognised_verdict_label_still_blocks_without_a_problem() -> None:
    """Z8 preserved: a label outside the closed list is prose, not a parse error.

    The line is appended to the preceding field's text and the finding stays blocking —
    the fail-closed direction — and, like an unrecognised *value*, it adds no ``problems``
    entry, so a wording quirk never fails an otherwise valid review.
    """
    for label in ("Resolution", "Verdict", "Verdict state"):
        text = _restated_under(label, "resolved")
        parsed, problems = findings.parse_review_findings(text)

        assert problems == [], label
        assert parsed[0].resolution == "", label
        # Only the rewritten first finding stays blocking; the second still parses resolved.
        blocking, _ = findings.partition_findings(parsed)
        assert [f.what_found for f in blocking] == [
            "The Done when required a live 201 without A1.4's endpoints."
        ], label


def test_unparsed_resolution_count_counts_absent_verdicts() -> None:
    """The M2 helper: how many findings carry no parsed verdict, and nothing else.

    Hand-calculated: an empty list counts ``0``; the round-1 fixture has no verdict lines
    at all so both findings count; ``RESOLVED_ROUND`` counts ``0``; and a ``could-fix``
    finding with no verdict is counted too — the helper counts the list it is given, and the
    M2 caller is the place that passes ``blocking`` only (pinned in
    ``tests/test_prompt_workflow.py``).
    """
    assert findings.unparsed_resolution_count([]) == 0

    round_one, _ = findings.parse_review_findings(REVIEW)
    assert findings.unparsed_resolution_count(round_one) == 2

    resolved_round, _ = findings.parse_review_findings(RESOLVED_ROUND)
    assert findings.unparsed_resolution_count(resolved_round) == 0

    # A `could-fix` finding with no verdict is counted when it is the list passed in.
    could_fix = round_one[1:]
    assert [f.priority for f in could_fix] == ["could-fix"]
    assert findings.unparsed_resolution_count(could_fix) == 1
    # Purity: the caller's list is untouched, and the count is stable across calls.
    assert could_fix == round_one[1:]
    assert findings.unparsed_resolution_count(could_fix) == 1


#: Pinned seed and run count (AGENTS.md "Tests": pytest only, no ``hypothesis``, so a
#: reproducible sample is the generator and there is no shrinking). The sample enumerates
#: the label space: every accepted spelling and every near-miss the closed list rejects.
VERDICT_LABEL_SEED = 2521
VERDICT_LABEL_CANDIDATES = (
    (findings.RESOLUTION_LABEL, True),
    ("Resolution verdict", True),
    ("Finding verdict", True),
    ("verdict on this finding", True),  # case-insensitive, as `_LABELS` is keyed
    ("RESOLUTION VERDICT", True),
    ("Verdict", False),
    ("verdict", False),
    ("Resolution", False),
    ("resolution", False),
    ("Verdict state", False),
    ("Verdicts on this finding", False),
)
VERDICT_LABEL_NUM_RUNS = len(VERDICT_LABEL_CANDIDATES)


def test_property_every_label_outside_the_closed_alias_list_is_prose() -> None:
    """Seeded property run (seed/runs pinned above): membership in the list is the rule.

    For every candidate spelling, restating a previous finding under that label either
    parses as ``resolved`` (and clears it) or stays blocking with no ``problems`` — never a
    third outcome. Re-rendering a cleared finding always uses the canonical label, so the
    shrink round trip is closed whatever alias the reviewer wrote.
    """
    rng = random.Random(VERDICT_LABEL_SEED)
    order = list(VERDICT_LABEL_CANDIDATES)

    for _ in range(VERDICT_LABEL_NUM_RUNS):
        label, accepted = rng.choice(order)
        text = _restated_under(label, "resolved")

        parsed, problems = findings.parse_review_findings(text)

        assert problems == [], label
        if accepted:
            assert parsed[0].resolution == findings.RESOLVED, label
            blocking, _ = findings.partition_findings(parsed)
            assert blocking == [], label
            # Decision (e): the re-emitter is canonical, never the alias the reviewer wrote.
            rendered = findings._finding_text_block(parsed[0])
            assert f"{findings.RESOLUTION_LABEL}: resolved" in rendered, label
            reparsed, re_problems = findings.parse_review_findings(rendered)
            assert re_problems == [], label
            assert reparsed[0].resolution == findings.RESOLVED, label
        else:
            assert parsed[0].resolution == "", label
            blocking, _ = findings.partition_findings(parsed)
            assert [f.what_found for f in blocking] == [
                "The Done when required a live 201 without A1.4's endpoints."
            ], label


def test_property_a_rejected_label_is_reported_once_per_candidate() -> None:
    """The seed is the whole sample, so the sweep cannot silently shrink."""
    assert VERDICT_LABEL_NUM_RUNS == len(VERDICT_LABEL_CANDIDATES) == 11
    assert {value for _, value in VERDICT_LABEL_CANDIDATES} == {True, False}
    assert sum(1 for _, accepted in VERDICT_LABEL_CANDIDATES if accepted) == 5
    assert VERDICT_LABEL_SEED == 2521
    # Every accepted spelling is exactly what `RESOLUTION_LABELS` holds, lowercased.
    accepted = {label.lower() for label, ok in VERDICT_LABEL_CANDIDATES if ok}
    assert {spelling.lower() for spelling in findings.RESOLUTION_LABELS} <= accepted


# ── G1.1: the prompt review's `Kind:` classification (docs/specs/04-workflows.md §8.1) ──────────────────
#
# `Kind:` is prompt-review only. It is parsed here, optionally — §8.3's code-review
# findings carry none and must keep parsing clean — and it is never published in the
# manifest. The prompt workflow's own fail-closed check is where a missing kind stops a
# run; these are the module's contract tests for the parser half.

KIND_REVIEW = """\
## Findings

```text
Priority: Must fix
Confidence: 5
Kind: spec-gap
What I found: The prompt requires a field the cited spec never defines.
Why it matters: The implementer would invent a schema decision.
Trigger and effect: Any implementation follows the invented field.
Where: docs/task-prompts/03-E4.1-prompt.md, requirement 4.
Suggested fix: Change the spec first; the prompt cannot settle it.
```

```text
Priority: Could fix
Confidence: 3
Kind: prompt-gap
What I found: A stale path in the deliverables.
Why it matters: Minor confusion.
Trigger and effect: None observable today.
Where: docs/task-prompts/03-E4.1-prompt.md, Deliverables.
Suggested fix: Point at the current path.
```

## Verdict

Request changes
"""


def test_kind_parses_into_the_two_canonical_tokens() -> None:
    """`Kind: spec-gap` / `Kind: prompt-gap` land in `ParsedFinding.kind`."""
    parsed, problems = findings.parse_review_findings(KIND_REVIEW)

    assert problems == []
    assert [finding.kind for finding in parsed] == [
        findings.SPEC_GAP,
        findings.PROMPT_GAP,
    ]
    # The classification never changes the priority partition the loop keys on.
    blocking, non_blocking = findings.partition_findings(parsed)
    assert [finding.priority for finding in blocking] == ["must-fix"]
    assert [finding.priority for finding in non_blocking] == ["could-fix"]


def test_the_space_form_and_a_bolded_label_both_parse() -> None:
    """Same tolerance as `Priority:`: `_clean_scalar`, so a space or emphasis parses."""
    for line, expected in (
        ("Kind: spec-gap", findings.SPEC_GAP),
        ("Kind: spec gap", findings.SPEC_GAP),
        ("Kind: prompt gap", findings.PROMPT_GAP),
        ("Kind: PROMPT-GAP", findings.PROMPT_GAP),
        ("Kind: `spec-gap`", findings.SPEC_GAP),
        ("**Kind: prompt-gap**", findings.PROMPT_GAP),
        ("**Kind:** spec-gap", findings.SPEC_GAP),
    ):
        text = KIND_REVIEW.replace("Kind: spec-gap\n", f"{line}\n", 1)
        parsed, problems = findings.parse_review_findings(text)

        assert problems == [], line
        assert parsed[0].kind == expected, line


def test_an_absent_kind_parses_clean_for_code_review_compatibility() -> None:
    """§8.3's code-review findings have no `Kind:`; parsing must not fail closed on that."""
    parsed, problems = findings.parse_review_findings(REVIEW)

    assert problems == []
    assert [finding.kind for finding in parsed] == ["", ""]
    # An unrecognised or empty value is equally not a problem at parse level: the prompt
    # workflow's classification check is the enforcement point (G1.1 req 2/3).
    for line in ("Kind: nope", "Kind:"):
        text = KIND_REVIEW.replace("Kind: spec-gap\n", f"{line}\n", 1)
        parsed, problems = findings.parse_review_findings(text)
        assert problems == [], line
        assert parsed[0].kind == "", line


def test_the_manifest_shape_never_gains_a_kind_key() -> None:
    """The published manifest is §8.3's contract; a prompt-only classification stays out."""
    parsed, _ = findings.parse_review_findings(KIND_REVIEW)

    manifest = findings.to_manifest(parsed, review_id=RUN_ID)

    assert all("kind" not in entry for entry in manifest["findings"])
    assert all(finding.kind for finding in parsed)
    assert set(manifest["findings"][0]) == set(_ENTRY_KEYS)


def test_the_text_block_re_emits_kind_only_when_present() -> None:
    """The single re-emitter keeps the classification through a fix stage and a shrink."""
    parsed, _ = findings.parse_review_findings(KIND_REVIEW)

    block = findings._finding_text_block(parsed[0])
    assert "Kind: spec-gap" in block
    reparsed, problems = findings.parse_review_findings(block)
    assert problems == []
    assert reparsed[0].kind == findings.SPEC_GAP

    # A code-review finding (no kind) renders byte-identically to the pre-G1.1 format.
    code_review, _ = findings.parse_review_findings(REVIEW)
    plain = findings._finding_text_block(code_review[0])
    assert "Kind:" not in plain
    assert findings.parse_review_findings(plain)[0][0].kind == ""


#: Pinned seed and run count (AGENTS.md "Tests": pytest only, no ``hypothesis``, so a
#: reproducible sample is the generator and there is no shrinking).
KIND_PROPERTY_SEED = 5118
KIND_PROPERTY_RUNS = 24

#: The spellings `_clean_scalar` has to normalise, and the values it must reject.
_KIND_FORMS = [
    ("spec-gap", findings.SPEC_GAP),
    ("spec gap", findings.SPEC_GAP),
    ("SPEC-GAP", findings.SPEC_GAP),
    ("`spec-gap`", findings.SPEC_GAP),
    ("**spec-gap**", findings.SPEC_GAP),
    ("prompt-gap", findings.PROMPT_GAP),
    ("prompt gap", findings.PROMPT_GAP),
    ("`prompt-gap`", findings.PROMPT_GAP),
    ("nope", ""),
    ("", ""),
]
_PRIORITIES = ["Must fix", "Should fix", "Could fix", "could fix"]
_RESOLUTIONS = [None, "resolved", "not resolved", "newly contradicted", "unrecognised"]


def _kind_property_block(
    *, kind_line: str, priority: str, resolution: str | None
) -> str:
    """One synthetic finding block, in the reviewer's own format."""
    lines = ["```text", f"Priority: {priority}", "Confidence: 3"]
    if kind_line:
        lines.append(f"Kind: {kind_line}")
    lines += [
        "What I found: A synthetic finding.",
        "Why it matters: It is the property sweep's subject.",
        "Trigger and effect: Always, by construction.",
        "Where: docs/task-prompts/synthetic-prompt.md.",
        "Suggested fix: None; this block is generated.",
    ]
    if resolution is not None:
        lines.append(f"Verdict on this finding: {resolution}")
    lines.append("```")
    return "\n".join(lines)


def test_kind_round_trips_independently_of_every_other_field() -> None:
    """Seeded property run (seed/runs pinned above): classification is metamorphic.

    For every sampled ``Kind:`` spelling, priority and resolution verdict, parsing yields
    the canonical kind (or ``""`` for an absent/unrecognised one) with **no** problem;
    re-rendering through ``_finding_text_block`` and re-parsing preserves it; the published
    manifest entry never gains a ``kind`` key; and both calls are pure — the input text is
    untouched and a repeated parse returns an equal result.
    """
    rng = random.Random(KIND_PROPERTY_SEED)

    for _ in range(KIND_PROPERTY_RUNS):
        kind_line, expected = rng.choice(_KIND_FORMS)
        priority = rng.choice(_PRIORITIES)
        resolution = rng.choice(_RESOLUTIONS)
        text = _kind_property_block(
            kind_line=kind_line, priority=priority, resolution=resolution
        )
        before = text

        parsed, problems = findings.parse_review_findings(text)

        assert problems == [], (kind_line, priority, resolution)
        assert len(parsed) == 1
        assert parsed[0].kind == expected, (kind_line, priority, resolution)
        assert text == before, "parsing must not mutate its input"
        assert findings.parse_review_findings(text)[0] == parsed
        assert "kind" not in findings.to_manifest(parsed, review_id=RUN_ID)["findings"][0]

        re_rendered = findings._finding_text_block(parsed[0])
        reparsed, re_problems = findings.parse_review_findings(re_rendered)
        assert re_problems == []
        assert reparsed[0].kind == expected
        assert ("Kind:" in re_rendered) is bool(expected)
