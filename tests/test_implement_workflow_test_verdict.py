"""Implement workflow: the test-stage verdict parser (Q1.1).

`parse_test_verdict`'s accepted and rejected declarations, its purity, its seeded
property, and the prompt text it reads.

Split out of ``tests/test_implement_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import random
from pathlib import Path

from aidw.log import NullLogger
from aidw.paths import ToolkitPaths
from aidw.state import (
    BLOCKED,
    FAILED,
    RunState,
    StageRecord,
    create_run,
    load,
    run_dir,
    save,
)
from aidw.workflows import implement as implement_workflow

from implement_workflow_harness import (
    DEFAULT_ORDER,
    TEST_VERDICT_PROPERTY_RUNS,
    TEST_VERDICT_PROPERTY_SEED,
    _FAIL_REPORT,
    _PASS_REPORT,
    _Recorder,
    _TEST_VERDICT_PROSE,
    _VerdictStages,
    _located_layout,
    _patch,
    _roots,
    _runs_root,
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


def test_the_resume_hint_names_a_path_should_run_takes() -> None:
    """X6.1 / Z103: the hint's text and ``_should_run`` are pinned together (§8.2).

    The message keeps its byte-identical text — the literal backticked command it names is
    asserted whole, `<task-prompt>` placeholder included, so a reword fails here — and that
    command is a route `_should_run` really takes: on a resume `--from test` starts at I2,
    so the `failed` I1 before it is skipped. Without `--resume` the same `--from` re-runs I1,
    the fail-closed half the message must not promise away (Z103 decisions 1–2).
    """
    assert (
        "`aidw implement <task-prompt> --resume --from test`"
        in implement_workflow.TEST_VERDICT_RESUME_HINT
    )

    state = RunState(
        run_id="20260101T000000Z-03-E4.1-implement",
        workflow="implement",
        created_at="2026-01-01T00:00:00Z",
        repo_root="/repo",
    )
    state.record_stage(
        StageRecord(
            name=implement_workflow.IMPLEMENT_STAGE_NAME,
            agent="implementer",
            model="m",
            status=FAILED,
        )
    )
    # I1 is plan position 0; `--from test` is position 1 (the registry order this run uses).
    assert not implement_workflow._should_run(
        state, 1, 0, implement_workflow.IMPLEMENT_STAGE_NAME, resume=True
    )
    assert implement_workflow._should_run(
        state, 1, 0, implement_workflow.IMPLEMENT_STAGE_NAME, resume=False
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


# --------------------------------------------------------------------------- #
# 07-C8 / §17 Z59: the verdict records the tree it describes
# --------------------------------------------------------------------------- #


def _run_with_a_recorded_fail(
    tmp_path: Path, monkeypatch
) -> tuple[Path, Path, Path]:
    """Run the fixture once with a `Fail` verdict; return ``(control, prompt, runs_dir)``.

    The recorded tree is the workflow's own value — never hand-computed — so a scope change
    between the writer and the reader shows up here as a spurious re-test rather than as a
    pair of tests that agree with each other and disagree with the code.
    """
    control, _worktree, prompt = _located_layout(tmp_path)
    _patch(monkeypatch)
    monkeypatch.setattr(implement_workflow, "run_stage", _VerdictStages(_FAIL_REPORT))
    assert (
        implement_workflow.run(
            task_prompt_path=prompt, **_roots(control), approve_all=True
        )
        == 3
    )
    return control, prompt, _runs_root(control)


def test_a_fail_verdict_records_the_tree_it_describes(
    tmp_path: Path, monkeypatch
) -> None:
    """Z59: the verdict is evidence about a tree, so the tree is recorded beside it."""
    _control, _prompt, runs_dir = _run_with_a_recorded_fail(tmp_path, monkeypatch)

    state = implement_workflow.list_runs(runs_dir)[-1]

    assert state.status == BLOCKED
    assert state.pr[implement_workflow.TEST_VERDICT_KEY] == "Fail"
    tree = state.pr[implement_workflow.TEST_VERDICT_TREE_KEY]
    assert isinstance(tree, str) and len(tree) == 64


def test_a_stale_fail_verdict_re_runs_the_tester(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Z59: a `Fail` about a tree that no longer exists re-runs I2 instead of repeating.

    The C5.2 case exactly: I2 stopped on the missing §17 row and I3 then wrote it, so the
    resume re-stated a verdict whose subject was gone and withheld I6 from a green tree. One
    tester run is cheaper than an operator round-trip, and the re-test converges because the
    new verdict records the new tree.
    """
    control, prompt, runs_dir = _run_with_a_recorded_fail(tmp_path, monkeypatch)
    state = implement_workflow.list_runs(runs_dir)[-1]
    state.pr[implement_workflow.TEST_VERDICT_TREE_KEY] = "0" * 64
    save(run_dir(runs_dir, state.run_id), state)

    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)
    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), resume=True, approve_all=True
    )

    assert code == 0
    assert "test" in recorder.names
    out = capsys.readouterr().out
    assert "re-test: the recorded `Fail` describes a tree that has since changed" in out
    resumed = implement_workflow.list_runs(runs_dir)[-1]
    assert resumed.pr[implement_workflow.TEST_VERDICT_KEY] == "Pass"
    # The re-test's `Pass` clears the stale `Fail`'s criteria and identity, so the next
    # resume compares against a verdict that still describes the tree.
    assert implement_workflow.TEST_VERDICT_TREE_KEY not in resumed.pr
    assert implement_workflow.TEST_FAILING_CRITERIA_KEY not in resumed.pr


def test_a_verdict_whose_tree_is_unchanged_does_not_re_run_the_tester(
    tmp_path: Path, monkeypatch
) -> None:
    """Z59: the repeat-stop stays exactly as it was — an unchanged tree re-reads the verdict."""
    control, prompt, runs_dir = _run_with_a_recorded_fail(tmp_path, monkeypatch)

    recorder = _Recorder()
    monkeypatch.setattr(implement_workflow, "run_stage", recorder)
    code = implement_workflow.run(
        task_prompt_path=prompt, **_roots(control), resume=True
    )

    assert code == 3
    assert recorder.names == []
    assert implement_workflow.list_runs(runs_dir)[-1].status == BLOCKED


def test_a_pass_clears_the_previous_failing_criteria(
    tmp_path: Path, monkeypatch
) -> None:
    """Z59: `test_failing_criteria` states the current decision, never an earlier `Fail`'s.

    C5.2's own record proves why: run #227 shipped `status: succeeded`,
    `test_verdict: "Pass"` and a stale `test_failing_criteria` listing the two criteria the
    last re-test had cleared — a contradiction in the record the PR cites.
    """
    runs_dir = tmp_path / "runs"
    state = create_run(runs_dir, tmp_path, "implement", label="x", branch="x")
    directory = run_dir(runs_dir, state.run_id)
    state.record_stage(
        StageRecord(name=implement_workflow.TEST_STAGE_NAME, agent="tester", model="m")
    )
    state.pr[implement_workflow.TEST_VERDICT_KEY] = "Fail"
    state.pr[implement_workflow.TEST_FAILING_CRITERIA_KEY] = ["AC-1", "AC-3"]
    monkeypatch.setattr(implement_workflow, "_read_out", lambda _record: _PASS_REPORT)

    called: list[int] = []

    def tree() -> str:
        called.append(1)
        return "abc123"

    stopped = implement_workflow._test_verdict_stop(
        state, directory, NullLogger(), tree=tree
    )

    assert stopped is None
    assert state.pr[implement_workflow.TEST_VERDICT_KEY] == "Pass"
    assert implement_workflow.TEST_FAILING_CRITERIA_KEY not in state.pr
    # A pass states the current decision: the stale criteria *and* the stale identity go.
    assert implement_workflow.TEST_VERDICT_TREE_KEY not in state.pr
    # …and a pass never pays issue #165's change-set git read to learn an identity it drops.
    assert called == []
    assert load(directory).pr[implement_workflow.TEST_VERDICT_KEY] == "Pass"
