"""Fix workflow: the reverse-branch-pattern helpers.

Enumerating every viable split of a branch name, other literals and field
orders, the fail-closed cases and the seeded inverse property.

Split out of ``tests/test_fix_workflow.py`` by area in 06-M1.3 (docs/specs/07-quality.md §15, Z23(c)): relocation only, no test body changed — same collected test count."""

from __future__ import annotations

import random

from aidw.workflows import fix as fix_workflow

from fix_workflow_harness import (
    REVERSAL_PATTERNS,
    REVERSAL_PHASES,
    REVERSAL_PROPERTY_RUNS,
    REVERSAL_PROPERTY_SEED,
    REVERSAL_TASKS,
)


def test_reverse_branch_pattern_enumerates_every_viable_split() -> None:
    """Req 3's prompt-fixed rule, hand-calculated on the default pattern.

    ``03-H3.3`` has exactly one viable split; ``03-H3-3`` has two, and the caller requires
    exactly one — never a single greedy/lazy regex match.
    """
    assert fix_workflow.reverse_branch_pattern("03-H3.3", "{phase}-{task}") == [
        ("03", "H3.3")
    ]
    assert fix_workflow.reverse_branch_pattern("03-H3-3", "{phase}-{task}") == [
        ("03", "H3-3"),
        ("03-H3", "3"),
    ]


def test_reverse_branch_pattern_handles_other_literals_and_field_order() -> None:
    assert fix_workflow.reverse_branch_pattern("H3.3-on-03", "{task}-on-{phase}") == [
        ("03", "H3.3")
    ]
    assert fix_workflow.reverse_branch_pattern(
        "task-H3.3-phase-03", "task-{task}-phase-{phase}"
    ) == [("03", "H3.3")]
    assert fix_workflow.reverse_branch_pattern("03/H3.3", "{phase}/{task}") == [
        ("03", "H3.3")
    ]


def test_reverse_branch_pattern_fails_closed() -> None:
    """Anchored matching and malformed patterns both return no split, never a guess."""
    # Anchored on both ends: the pattern's own literals must match, so a branch with an
    # extra prefix or suffix that the literals cannot absorb is no split at all. (A leading
    # or trailing *field* absorbs anything, which is why these use a literal.)
    assert fix_workflow.reverse_branch_pattern("03-H3.3", "b/{phase}-{task}") == []
    assert fix_workflow.reverse_branch_pattern("03-H3.3", "{phase}-{task}-done") == []
    # An empty capture is not a split (each field is non-empty).
    assert fix_workflow.reverse_branch_pattern("-H3.3", "{phase}-{task}") == []
    assert fix_workflow.reverse_branch_pattern("03-", "{phase}-{task}") == []
    # Malformed patterns: missing a field, a repeated field, a spec, a conversion,
    # unbalanced braces — the same shapes `derive_branch_name` refuses.
    for pattern in (
        "{phase}",
        "{phase}-{epic}",
        "{phase}-{task}-{phase}",
        "{phase:>2}-{task}",
        "{phase!r}-{task}",
        "{phase}-{task",
        "{phase[idx]}-{task}",
    ):
        assert fix_workflow.reverse_branch_pattern("03-H3.3", pattern) == [], pattern


def test_reverse_branch_pattern_is_a_faithful_inverse_property() -> None:
    """Seeded property run (seed/runs pinned above): every split is a real preimage.

    For every sampled ``(pattern, phase, task)``, the branch the pattern *produces* is
    reversed into a list that (1) always contains the generating pair, (2) contains only
    pairs that re-render to exactly that branch — the reversal invents nothing — (3) has no
    duplicates, and (4) has exactly one element whenever neither id can contain the
    separator, which is the case the caller requires before it resolves an entry. Also
    deterministic: a second call returns the same list.
    """
    rng = random.Random(REVERSAL_PROPERTY_SEED)

    for case in range(REVERSAL_PROPERTY_RUNS):
        pattern = rng.choice(REVERSAL_PATTERNS)
        phase = rng.choice(REVERSAL_PHASES)
        task = rng.choice(REVERSAL_TASKS)
        branch = pattern.format(phase=phase, task=task)

        splits = fix_workflow.reverse_branch_pattern(branch, pattern)

        assert (phase, task) in splits, (case, pattern, branch)
        for found_phase, found_task in splits:
            assert found_phase and found_task, (case, pattern, splits)
            assert pattern.format(phase=found_phase, task=found_task) == branch, (
                case,
                pattern,
                branch,
                splits,
            )
        assert len(set(splits)) == len(splits), (case, pattern, splits)
        if not any(char in phase or char in task for char in "-/"):
            assert len(splits) == 1, (case, pattern, branch, splits)
        assert fix_workflow.reverse_branch_pattern(branch, pattern) == splits
