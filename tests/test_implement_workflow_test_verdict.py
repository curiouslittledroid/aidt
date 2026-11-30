"""Implement workflow: the test-stage verdict parser (Q1.1).

`parse_test_verdict`'s accepted and rejected declarations, its purity, its seeded
property, and the prompt text it reads.

Split out of ``tests/test_implement_workflow.py`` by area in 06-M1.3 (design
§15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import random

from aidw.paths import ToolkitPaths
from aidw.workflows import implement as implement_workflow

from implement_workflow_harness import (
    TEST_VERDICT_PROPERTY_RUNS,
    TEST_VERDICT_PROPERTY_SEED,
    _FAIL_REPORT,
    _PASS_REPORT,
    _TEST_VERDICT_PROSE,
)


def test_parse_test_verdict_reads_a_bare_pass_declaration() -> None:
    """Hand-calculated spec example: a bare `Pass` line proceeds, with no criteria."""
    assert implement_workflow._parse_test_verdict(_PASS_REPORT) == ("Pass", [])


def test_parse_test_verdict_reads_the_failing_criteria_list() -> None:
    """Hand-calculated spec example: `Fail` plus the following criteria line."""
    assert implement_workflow._parse_test_verdict(_FAIL_REPORT) == (
        "Fail",
        ["AC-1", "AC-3"],
    )


def test_parse_test_verdict_fail_without_a_criteria_line_is_still_fail() -> None:
    """A missing criteria line is best-effort naming, never "ambiguous" (req 5)."""
    assert implement_workflow._parse_test_verdict("Test verdict: Fail\n") == ("Fail", [])


def test_parse_test_verdict_ignores_a_declaration_inside_a_fence() -> None:
    """M1: the prompt's own fenced template is never read as the tester's verdict."""
    report = (
        "The template asks for this shape:\n"
        "\n"
        "```text\n"
        "Test verdict: Fail\n"
        "Failing in-scope criteria: AC-1\n"
        "```\n"
        "\n"
        "Test verdict: Pass\n"
    )
    assert implement_workflow._parse_test_verdict(report) == ("Pass", [])
    # A fenced declaration on its own is not a declaration at all (the E4.5b lesson).
    assert (
        implement_workflow._parse_test_verdict("```\nTest verdict: Fail\n```\n") is None
    )


def test_parse_test_verdict_rejects_a_code_span_declaration() -> None:
    """Only a bare line is a declaration (`verdict.py`'s `DECLARATION_RE` differs)."""
    assert implement_workflow._parse_test_verdict("`Test verdict: Fail`\n") is None
    assert (
        implement_workflow._parse_test_verdict(
            "Write `Test verdict: Fail` when a criterion failed.\n"
        )
        is None
    )
    # Nor is a heading a declaration.
    assert implement_workflow._parse_test_verdict("## Test verdict: Fail\n") is None


def test_parse_test_verdict_with_no_declaration_is_none() -> None:
    """No declaration is `None`, which the workflow fails closed on (req 4/5)."""
    assert implement_workflow._parse_test_verdict("") is None
    assert (
        implement_workflow._parse_test_verdict("Criterion: AC-1\nResult: Fail\n")
        is None
    )


def test_the_test_prompt_carries_the_declarations_the_parser_reads() -> None:
    """`prompts/test.md` is the contract that emits the block §8.2 parses (§7.2's rule).

    The prompt's own examples are fed to the parser, so a reformat that stops asking for a
    bare declaration — or ropes it into a fence or a code span — fails here instead of making
    every real run stop `BLOCKED` on a verdict no tester can produce.
    """
    prompt = (ToolkitPaths.resolve().prompts_dir / "test.md").read_text(encoding="utf-8")
    lines = prompt.splitlines()

    # The per-criterion template carries the `Scope:` separation the verdict relies on.
    assert "Scope: in-scope / out-of-scope / pre-existing" in lines

    # Both declaration shapes are bare lines in the prompt, and each parses as itself.
    pass_at = lines.index("Test verdict: Pass")
    assert implement_workflow._parse_test_verdict(
        "\n".join(lines[pass_at - 1 : pass_at + 1])
    ) == ("Pass", [])
    fail_at = lines.index("Test verdict: Fail")
    assert implement_workflow._parse_test_verdict(
        "\n".join(lines[fail_at : fail_at + 2])
    ) == ("Fail", ["AC-1", "AC-3"])


def test_parse_test_verdict_is_pure() -> None:
    """No I/O, no mutation, repeatable: the helper is the executable spec."""
    before = _FAIL_REPORT
    first = implement_workflow._parse_test_verdict(_FAIL_REPORT)
    second = implement_workflow._parse_test_verdict(_FAIL_REPORT)
    assert _FAIL_REPORT == before
    assert first == second == ("Fail", ["AC-1", "AC-3"])
    # The criteria list is a fresh object, so a caller cannot mutate a cached result.
    assert first is not second
    assert first[1] is not second[1]


def test_parse_test_verdict_is_a_seeded_property() -> None:
    """Metamorphic property (seed/runs pinned above): only the bare block decides.

    For every sampled report, the parsed verdict is exactly the one the **bare** declaration
    block planted and the criteria are that block's comma-separated names — a fenced example
    declaring the opposite verdict, an out-of-scope `Result: Fail`, an `Unverified` criterion
    and a code span naming the label never change it. Two calls agree, which is the purity
    half of the property.
    """
    rng = random.Random(TEST_VERDICT_PROPERTY_SEED)

    for _ in range(TEST_VERDICT_PROPERTY_RUNS):
        verdict = rng.choice(["Pass", "Fail"])
        criteria = [f"AC-{rng.randint(1, 12)}" for _ in range(rng.randint(0, 3))]
        prose = [rng.choice(_TEST_VERDICT_PROSE) for _ in range(rng.randint(0, 4))]
        fenced = rng.choice(["Pass", "Fail"])
        report = "\n".join(
            [
                *prose,
                "```text",
                f"Test verdict: {fenced}",
                "Failing in-scope criteria: AC-999",
                "```",
                f"Test verdict: {verdict}",
                *(
                    [f"Failing in-scope criteria: {', '.join(criteria)}"]
                    if criteria
                    else []
                ),
                "",
            ]
        )
        expected = ("Pass", []) if verdict == "Pass" else ("Fail", criteria)
        assert implement_workflow._parse_test_verdict(report) == expected
        assert implement_workflow._parse_test_verdict(report) == expected
