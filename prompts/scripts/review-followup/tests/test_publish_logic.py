"""Unit tests for the publisher: manifest validation, CLI parsing, and the two matching passes.

Run with: uv run pytest prompts/scripts/review-followup/tests

04-X5.1 (docs/specs/04-workflows.md §8.4, docs/specs/08-decisions.md §17 Z98/Z99) makes a
published finding's identity include the review that produced it: the manifest gains a required
top-level ``reviewId``, each finding's ``id`` stays the bare ``F{n}``, and the publisher composes
``<reviewId>:<id>`` exactly once. This module is the executable specification of that change on
the *publisher* side:

- the manifest refuses a missing/empty/malformed identity and a fused ``id`` (fail closed), and
  accepts both identities the two write sites pass (a run id, and ``<run id>:iter<N>``);
- the composition is hand-calculated once (``…-fix:iter2`` + ``F3`` →
  ``…-fix:iter2:F3``) and the printed line, the child marker and the parent-table row all read
  that one value;
- matching is two marker passes — exact scoped first, then one **legacy** pass that reconciles an
  *open* bare-``F{n}`` child only, so a re-review's finding becomes its own child instead of being
  absorbed by a closed one (PR #276);
- ``preserved-closed`` survives only for re-publishing the same scoped identity;
- the parent table and the PR summary are rebuilt from the parent's native children, each child's
  own marker supplying its id, so both carry every review's rows and a legacy child keeps its
  bare ``F{n}`` row.

The publish passes are exercised against an in-memory GitHub (:class:`FakeRepo`): the interesting
rules are about which issue a marker matches, which a write may touch, and what the rebuilt table
says — none of which a pure-function test can prove. Nothing here shells out to ``gh``.
"""

from __future__ import annotations

import copy
import json
import random
import re
from dataclasses import replace
from pathlib import Path

import pytest

import constants
import gh
import logic
import publish_review_followups
from logic import PublishArgs, parse_manifest, parse_publish_args, validate_manifest
from proc import UsageError

SCRIPT_DIR = Path(__file__).resolve().parents[1]

#: Canonical browser URLs, as `gh pr view --json url` returns them.
PR_URL = "https://github.com/mythical-forge/aidt/pull/276"

#: A single `review` run's identity, and the `fix` re-review form a loop iteration adds
#: (docs/specs/04-workflows.md §8.4, Z98(2)).
REVIEW_ID = "20261208T105852Z-pr-276-review"
REVIEW_ID_ITER = "20261208T105852Z-pr-276-fix:iter2"


def finding(**overrides: object) -> dict:
    values: dict[str, object] = {
        "id": "F1",
        "priority": "must-fix",
        "confidence": 4,
        "title": "Short imperative title",
        "whatFound": "The defect.",
        "whyItMatters": "The impact.",
        "triggerAndEffect": "When X, Y happens.",
        "where": "path/to/file.ts:10-20",
        "suggestedFix": "Do the right thing.",
    }
    values.update(overrides)
    return values


def manifest_obj(
    findings: list[dict] | None = None, *, review_id: str = REVIEW_ID
) -> dict:
    """A whole manifest object: the identity and the findings, the only two allowed keys."""
    return {
        "reviewId": review_id,
        "findings": [finding()] if findings is None else list(findings),
    }


# ── validateManifest ──────────────────────────────────────────────────────


def test_accepts_a_well_formed_manifest() -> None:
    manifest = validate_manifest(
        manifest_obj(
            [finding(), finding(id="F2", priority="could-fix")],
            review_id=REVIEW_ID_ITER,
        )
    )
    assert len(manifest.findings) == 2
    assert manifest.findings[1].priority == "could-fix"
    # The identity is carried once, at the top level, and never per finding (Z99(1)).
    assert manifest.review_id == "20261208T105852Z-pr-276-fix:iter2"
    assert [f.id for f in manifest.findings] == ["F1", "F2"]


def test_trims_string_fields() -> None:
    manifest = validate_manifest(manifest_obj([finding(title="  spaced  ")]))
    assert manifest.findings[0].title == "spaced"


def test_rejects_a_non_object_manifest() -> None:
    with pytest.raises(UsageError, match="must be a JSON object"):
        validate_manifest([])


def test_rejects_unexpected_top_level_keys() -> None:
    with pytest.raises(UsageError, match="unexpected key"):
        validate_manifest({**manifest_obj(), "extra": True})


def test_requires_the_review_id() -> None:
    """Z99(1): ``reviewId`` is **required**, so a manifest without one is refused."""
    with pytest.raises(UsageError, match="reviewId"):
        validate_manifest({"findings": [finding()]})


@pytest.mark.parametrize(
    "review_id",
    [
        "",
        "20261208T105852Z pr-276",
        "20261208T105852Z-pr-276:iter",
        "20261208T105852Z-pr-276:iter2:F1",
        "-leading-dash",
        ":iter2",
        "with space",
        "20261208T105852Z-pr-276:iter2 ",
    ],
)
def test_rejects_a_malformed_review_id(review_id: str) -> None:
    """No whitespace, and a colon only as the identity's own ``:iter<N>`` suffix."""
    with pytest.raises(UsageError, match="reviewId"):
        validate_manifest(manifest_obj(review_id=review_id))


@pytest.mark.parametrize("review_id", [None, 2, ["x"], {"id": "x"}])
def test_rejects_a_non_string_review_id(review_id: object) -> None:
    with pytest.raises(UsageError, match="reviewId"):
        validate_manifest({"reviewId": review_id, "findings": [finding()]})


def test_rejects_a_fused_or_scoped_finding_id() -> None:
    """``id`` stays the bare ``F{n}``: the scope is composed by the publisher, never stored."""
    for fused in ("F1:F1", f"{REVIEW_ID}:F1", "F1-iter2"):
        with pytest.raises(UsageError, match="F1, F2"):
            validate_manifest(manifest_obj([finding(id=fused)]))


def test_rejects_an_empty_findings_array() -> None:
    with pytest.raises(UsageError, match="non-empty"):
        validate_manifest({"reviewId": REVIEW_ID, "findings": []})


def test_rejects_an_unexpected_finding_key() -> None:
    with pytest.raises(UsageError, match="unexpected key"):
        validate_manifest(manifest_obj([finding(oops=1)]))


def test_rejects_a_missing_finding_key() -> None:
    without_title = finding()
    del without_title["title"]
    with pytest.raises(UsageError, match="missing required key"):
        validate_manifest(manifest_obj([without_title]))


def test_rejects_a_malformed_finding_id() -> None:
    with pytest.raises(UsageError, match="F1, F2"):
        validate_manifest(manifest_obj([finding(id="finding-1")]))


def test_rejects_an_unknown_priority() -> None:
    with pytest.raises(UsageError, match="priority must be one of"):
        validate_manifest(manifest_obj([finding(priority="urgent")]))


def test_rejects_a_non_integer_confidence() -> None:
    with pytest.raises(UsageError, match="integer from 0 to 5"):
        validate_manifest(manifest_obj([finding(confidence=2.5)]))


def test_rejects_a_boolean_confidence() -> None:
    with pytest.raises(UsageError, match="integer from 0 to 5"):
        validate_manifest(manifest_obj([finding(confidence=True)]))


def test_rejects_an_out_of_range_confidence() -> None:
    with pytest.raises(UsageError, match="integer from 0 to 5"):
        validate_manifest(manifest_obj([finding(confidence=6)]))


def test_rejects_an_empty_string_field() -> None:
    with pytest.raises(UsageError, match="non-empty string"):
        validate_manifest(manifest_obj([finding(whatFound="   ")]))


def test_requires_sequential_finding_ids_in_review_order() -> None:
    with pytest.raises(UsageError, match="sequential"):
        validate_manifest(manifest_obj([finding(id="F2"), finding(id="F3")]))


# ── The composed id (docs/specs/04-workflows.md §8.4, Z99(2)) ─────────────


def test_the_scoped_id_is_the_identity_then_the_bare_id() -> None:
    """Hand-calculated from the spec's example: ``…-fix:iter2`` + ``F3``.

    One composition site, so nothing can double-scope it into
    ``<identity>:<identity>:F3``.
    """
    assert (
        logic.scoped_finding_id("20261208T105852Z-pr-276-fix:iter2", "F3")
        == "20261208T105852Z-pr-276-fix:iter2:F3"
    )
    assert logic.scoped_finding_id(REVIEW_ID, "F1") == (
        "20261208T105852Z-pr-276-review:F1"
    )
    # Composing twice is not idempotent — which is exactly why it happens once.
    assert logic.scoped_finding_id(
        logic.scoped_finding_id(REVIEW_ID, "F1"), "F1"
    ) == f"{REVIEW_ID}:F1:F1"


def test_the_marker_value_text_selects_the_matching_pass() -> None:
    """A bare ``F{n}`` value is legacy; a value containing a colon is scoped (Z98(3))."""
    for legacy in ("F1", "F12", "F1000"):
        assert logic.is_legacy_finding_id(legacy) is True
    for scoped in (
        f"{REVIEW_ID}:F1",
        "20261208T105852Z-pr-276-fix:iter2:F3",
        "F1:F1",
        "",
        "GI1",
        "1",
    ):
        assert logic.is_legacy_finding_id(scoped) is False


# ── parseManifest ─────────────────────────────────────────────────────────


def test_parses_valid_json() -> None:
    manifest = parse_manifest(json.dumps(manifest_obj()))
    assert len(manifest.findings) == 1
    assert manifest.review_id == REVIEW_ID


def test_reports_invalid_json() -> None:
    with pytest.raises(UsageError, match="not valid JSON"):
        parse_manifest("{ not json")


# ── parsePublishArgs ──────────────────────────────────────────────────────


def test_parses_a_full_invocation() -> None:
    assert parse_publish_args(
        ["--pr", "174", "--input", "manifest.json", "--repo", "o/r", "--dry-run"]
    ) == PublishArgs(pr="174", input="manifest.json", repo="o/r", dry_run=True)


def test_omits_pr_to_resolve_the_current_branch() -> None:
    assert parse_publish_args(["--input", "manifest.json"]) == PublishArgs(
        input="manifest.json"
    )


def test_tolerates_a_leading_double_dash() -> None:
    assert parse_publish_args(["--", "--input", "manifest.json"]).input == "manifest.json"


def test_rejects_a_missing_input() -> None:
    with pytest.raises(UsageError, match="Usage:"):
        parse_publish_args(["--pr", "174"])


def test_rejects_a_flag_missing_its_value() -> None:
    with pytest.raises(UsageError, match="requires a value"):
        parse_publish_args(["--input"])


def test_rejects_an_unknown_argument() -> None:
    with pytest.raises(UsageError, match="Unknown argument"):
        parse_publish_args(["--input", "m.json", "--yes"])


# ── Property: compose, render, read back, never cross-match (Z98(3), Z99(2)) ──

#: Explicit ``seed`` + ``numRuns`` on the property below, so a failing case is reproducible from
#: this file alone (no hypothesis dependency is added for one module's property; the RNG is seeded
#: and the run count pinned instead — the same shape ``test_matching_semantics.py`` uses).
PROPERTY_SEED = 20261208
PROPERTY_RUNS = 64

#: The alphabet a review identity may use, plus the ``:iter<N>`` suffix a `fix` re-review adds.
_IDENT_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"


def test_property_scoping_round_trips_and_never_cross_matches() -> None:
    """Property: ``<reviewId>:<id>`` is read back exactly, and no two identities share a marker.

    Seeded (``PROPERTY_SEED``) over ``PROPERTY_RUNS`` generated pairs of review identities. Three
    relations hold in both directions in every iteration, so neither half can pass vacuously:

    1. compose → render → read back is the identity (``gh.child_marker_value`` finds exactly the
       composed id the publisher wrote, on the *effective* template);
    2. a bare ``F{n}`` marker is never a substring of a scoped marker and vice versa — so the
       legacy pass cannot match a scoped child, and the scoped pass cannot match a legacy one;
    3. two reviews' markers for the same finding differ, which is the whole point: PR #276's two
       ``F1`` findings became two children, not one absorbed one.
    """
    rng = random.Random(PROPERTY_SEED)
    for _ in range(PROPERTY_RUNS):
        run_id = "20261208T105852Z-" + "".join(
            rng.choice(_IDENT_CHARS) for _ in range(rng.randint(1, 24))
        )
        run_id = run_id.rstrip("-_.") or "run"
        review_id = run_id + (f":iter{rng.randint(1, 12)}" if rng.random() < 0.5 else "")
        other_review = run_id + ":iter99"
        finding_id = f"F{rng.randint(1, 40)}"

        assert logic.REVIEW_ID_RE.match(review_id) is not None
        scoped = logic.scoped_finding_id(review_id, finding_id)
        assert scoped == f"{review_id}:{finding_id}"
        assert logic.is_legacy_finding_id(finding_id) is True
        assert logic.is_legacy_finding_id(scoped) is False

        marker = child_marker(PR_URL, scoped)
        body = f"{marker}\n\n## Source\n\n{PASTED_PROSE}\n"
        assert gh.child_marker_value(PR_URL, body) == scoped
        # 2. The two passes' search strings cannot see each other's children.
        assert child_marker(PR_URL, finding_id) not in marker
        assert marker not in child_marker(PR_URL, finding_id)
        # 3. A different review's identity composes a different marker for the same finding.
        assert child_marker(PR_URL, logic.scoped_finding_id(other_review, finding_id)) != marker
        assert gh.child_marker_value(
            PR_URL, f"{child_marker(PR_URL, logic.scoped_finding_id(other_review, finding_id))}\n"
        ) == logic.scoped_finding_id(other_review, finding_id)
        # And `F1` vs `F10` cannot confuse the two: the trailing marker text disambiguates.
        assert (
            gh.child_marker_value(PR_URL, child_marker(PR_URL, scoped + "0")) == scoped + "0"
        )
        assert child_marker(PR_URL, scoped) not in child_marker(PR_URL, scoped + "0")


#: Prose after the marker, as every published child body carries.
PASTED_PROSE = "Found during review of the pull request; see the parent task."


# ── The publish passes, against an in-memory GitHub ───────────────────────


def pr_info() -> gh.PrInfo:
    return gh.PrInfo(
        number=276,
        title="A PR",
        url=PR_URL,
        state="OPEN",
        headRefName="04-X5.1",
        baseRefName="main",
    )


class FakeRepo:
    """In-memory GitHub: issues with native sub-issue links, PR comments, recorded writes.

    ``issue_view`` / ``create_issue`` / ``edit_issue`` are the publisher's only write seams, so
    this fake is the whole world a publish can touch; anything reaching ``gh.run`` fails the test.
    """

    def __init__(self) -> None:
        self.issues: dict[int, gh.GhIssue] = {}
        self.native: dict[int, list[int]] = {}
        self.comments: list[dict] = []
        self._next_issue = 100
        self._next_comment = 900

    # -- setup ----------------------------------------------------------
    def add(
        self,
        title: str,
        body: str,
        *,
        state: str = "OPEN",
        labels: tuple[str, ...] = (),
        parent: int | None = None,
    ) -> gh.GhIssue:
        number = self._next_issue
        self._next_issue += 1
        issue = gh.GhIssue(
            number=number,
            title=title,
            url=f"https://github.com/mythical-forge/aidt/issues/{number}",
            state=state,
            body=body,
            labels=list(labels),
            parent=parent,
            sub_issue_numbers=[],
        )
        self.issues[number] = issue
        if parent is not None:
            self.native.setdefault(parent, []).append(number)
        return issue

    def close(self, number: int) -> None:
        """What a human decision does on GitHub: close the child, leave its body alone."""
        self.issues[number] = replace(self.issues[number], state="CLOSED")

    def snapshot(self, number: int) -> gh.GhIssue:
        return copy.deepcopy(self.issues[number])

    # -- the publisher's seams ------------------------------------------
    def list_issues(self, _repo: str) -> list[dict]:
        return [
            {
                "number": issue.number,
                "title": issue.title,
                "html_url": issue.url,
                "state": issue.state.lower(),
                "body": issue.body,
            }
            for issue in self.issues.values()
        ]

    def issue_view(self, _repo: str, number: int) -> gh.GhIssue:
        issue = self.issues[number]
        return replace(
            issue,
            labels=list(issue.labels),
            sub_issue_numbers=list(self.native.get(number, [])),
        )

    def create_issue(
        self,
        _repo: str,
        *,
        title: str,
        body: str,
        labels: list[str],
        parent_number: int | None = None,
    ) -> gh.GhIssue:
        return self.add(title, body, labels=tuple(labels), parent=parent_number)

    def edit_issue(
        self,
        _repo: str,
        number: int,
        *,
        title: str | None = None,
        body: str | None = None,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
    ) -> None:
        issue = self.issues[number]
        labels = list(issue.labels)
        for label in add_labels or []:
            if label not in labels:
                labels.append(label)
        for label in remove_labels or []:
            if label in labels:
                labels.remove(label)
        self.issues[number] = replace(
            issue,
            title=issue.title if title is None else title,
            body=issue.body if body is None else body,
            labels=labels,
        )

    def label_list(self, _repo: str) -> list[dict]:
        return [
            {"name": name, "color": "000000", "description": "seeded"}
            for name in constants.PUBLISHER_LABELS
        ]

    def list_comments(self, _repo: str, _pr: int) -> list[dict]:
        return [dict(comment) for comment in self.comments]

    def create_pr_comment(self, _repo: str, _pr: int, body: str) -> None:
        self._next_comment += 1
        self.comments.append(
            {
                "id": self._next_comment,
                "body": body,
                "html_url": f"{PR_URL}#issuecomment-{self._next_comment}",
            }
        )

    def update_issue_comment(self, _repo: str, comment_id: int, body: str) -> None:
        for comment in self.comments:
            if comment["id"] == comment_id:
                comment["body"] = body
                return
        raise AssertionError(f"no comment {comment_id}")

    @property
    def summary_body(self) -> str:
        marker = gh.summary_marker(PR_URL)
        bodies = [c["body"] for c in self.comments if marker in c["body"]]
        assert len(bodies) == 1, bodies
        return bodies[0]

    def add_parent(self) -> gh.GhIssue:
        """The parent issue an earlier publish left: its marker, its label, no children yet."""
        return self.add(
            "Review follow-ups",
            publish_review_followups.parent_body(pr_info(), None),
            labels=(constants.LABEL_REVIEW_FOLLOW_UP,),
        )

    @property
    def parent(self) -> gh.GhIssue:
        """The one issue carrying the parent marker, as the publisher's own search finds it."""
        marker = gh.parent_marker(PR_URL)
        found = [issue for issue in self.issues.values() if marker in issue.body]
        assert len(found) == 1, [issue.number for issue in found]
        return found[0]

    def children_of(self, parent: int | None = None) -> list[gh.GhIssue]:
        number = self.parent.number if parent is None else parent
        return [self.issues[child] for child in self.native.get(number, [])]


def patch_repo(monkeypatch, fake: FakeRepo) -> None:
    """Point the publisher at the fake; no other ``gh`` call may happen."""

    def _boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("the publish passes must not shell out")

    monkeypatch.setattr(publish_review_followups, "list_issues", fake.list_issues)
    monkeypatch.setattr(publish_review_followups, "issue_view", fake.issue_view)
    monkeypatch.setattr(publish_review_followups, "create_issue", fake.create_issue)
    monkeypatch.setattr(publish_review_followups, "edit_issue", fake.edit_issue)
    monkeypatch.setattr(publish_review_followups, "label_list", fake.label_list)
    monkeypatch.setattr(publish_review_followups, "list_comments", fake.list_comments)
    monkeypatch.setattr(
        publish_review_followups, "create_pr_comment", fake.create_pr_comment
    )
    monkeypatch.setattr(
        publish_review_followups, "update_issue_comment", fake.update_issue_comment
    )
    monkeypatch.setattr(publish_review_followups, "create_label", _boom)
    monkeypatch.setattr(gh, "run", _boom)
    monkeypatch.setattr(gh, "probe", _boom)


def publish(capsys, fake: FakeRepo, **manifest_kwargs: object) -> str:
    """Run one real publish against the fake and return everything it printed."""
    publish_review_followups.publish(
        "mythical-forge/aidt",
        pr_info(),
        validate_manifest(manifest_obj(**manifest_kwargs)),
    )
    return capsys.readouterr().out


def child_marker(pr_url: str, value: str) -> str:
    return gh.child_marker(pr_url, value)


def test_a_publish_composes_the_identity_once_and_prints_it(
    monkeypatch, capsys
) -> None:
    """Z99(2): the composed id is the marker, the printed id and the table row.

    Hand-calculated: manifest ``reviewId=…-fix:iter2`` with findings ``F1..F3`` renders the
    marker ``finding=20261208T105852Z-pr-276-fix:iter2:F3`` and prints
    ``20261208T105852Z-pr-276-fix:iter2:F3: created #N <url>``.
    """
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)

    out = publish(
        capsys,
        fake,
        review_id=REVIEW_ID_ITER,
        findings=[finding(), finding(id="F2"), finding(id="F3", title="Third")],
    )

    children = fake.children_of()
    third = children[2]
    assert (
        child_marker(PR_URL, "20261208T105852Z-pr-276-fix:iter2:F3") in third.body
    )
    assert (
        f"20261208T105852Z-pr-276-fix:iter2:F3: created #{third.number} {third.url}"
        in out
    )
    # The manifest never stores a scoped id; the marker never carries a bare one.
    assert [issue.title for issue in children] == [
        "Short imperative title",
        "Short imperative title",
        "Third",
    ]
    assert child_marker(PR_URL, "F3") not in third.body
    # The parent table keys its rows on the scoped ids.
    parent = fake.parent
    for number in (1, 2, 3):
        assert parent.body.count(f"| {REVIEW_ID_ITER}:F{number} |") == 1


def test_a_closed_child_of_an_earlier_review_never_absorbs_a_new_finding(
    monkeypatch, capsys
) -> None:
    """The PR #276 defect: two new findings were matched onto closed children #278/#279.

    The earlier review's ``F1`` child is CLOSED and carries its own scoped marker, so the scoped
    pass misses and the bare-``F{n}`` legacy pass skips it (closed never matches). The re-review's
    ``F1`` is therefore **created** as its own child, and the closed one keeps its title,
    priority label and body byte-for-byte.
    """
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)
    publish(capsys, fake, review_id=REVIEW_ID)
    closed = fake.children_of()[0]
    fake.close(closed.number)
    before = fake.snapshot(closed.number)

    out = publish(
        capsys,
        fake,
        review_id=REVIEW_ID_ITER,
        findings=[finding(title="The re-review's finding", priority="should-fix")],
    )

    children = fake.children_of()
    assert len(children) == 2
    new = [child for child in children if child.number != closed.number]
    assert len(new) == 1
    assert child_marker(PR_URL, f"{REVIEW_ID_ITER}:F1") in new[0].body
    assert (
        f"{REVIEW_ID_ITER}:F1: created #{new[0].number} {new[0].url}" in out
    )
    # The closed child is untouched: not reopened, not retitled, its priority not rewritten.
    assert fake.issues[closed.number] == before
    assert before.state == "CLOSED"


def test_a_scoped_miss_reconciles_an_open_legacy_child_instead_of_duplicating_it(
    monkeypatch, capsys
) -> None:
    """Z98(3): one legacy pass keeps a still-open finding from being published twice.

    A pre-scoping publish wrote the bare ``finding=F1`` marker; the same still-open finding must
    reconcile that child (it still awaits a human decision) rather than create a twin — and it
    gains the scoped marker while doing so.
    """
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)
    parent = fake.add_parent()
    legacy = fake.add(
        "Old title",
        f"{child_marker(PR_URL, 'F1')}\n\n## Source\n\nLegacy body.\n",
        labels=(
            constants.LABEL_REVIEW_FOLLOW_UP,
            "must-fix",
            constants.LABEL_DECISION_PENDING,
        ),
        parent=parent.number,
    )
    assert logic.is_legacy_finding_id("F1") is True

    out = publish(capsys, fake, review_id=REVIEW_ID)

    assert len(fake.children_of(parent.number)) == 1
    assert f"{REVIEW_ID}:F1: updated #{legacy.number} {legacy.url}" in out
    reconciled = fake.issues[legacy.number]
    assert child_marker(PR_URL, f"{REVIEW_ID}:F1") in reconciled.body
    # The legacy bare marker is gone, so a later publish matches the scoped identity alone.
    assert child_marker(PR_URL, "F1") not in reconciled.body
    assert constants.LABEL_DECISION_PENDING in reconciled.labels


def test_an_open_legacy_child_with_a_decision_is_preserved_not_rewritten(
    monkeypatch, capsys
) -> None:
    """``preserved-open``: a decided child is never rewritten ("preserve human decisions")."""
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)
    parent = fake.add_parent()
    legacy = fake.add(
        "Old title",
        f"{child_marker(PR_URL, 'F1')}\n\n## Source\n\nLegacy body.\n",
        labels=(constants.LABEL_REVIEW_FOLLOW_UP, "should-fix", constants.LABEL_APPROVE_FIX),
        parent=parent.number,
    )
    before = fake.snapshot(legacy.number)

    out = publish(capsys, fake, review_id=REVIEW_ID, findings=[finding()])

    assert f"{REVIEW_ID}:F1: preserved-open #{legacy.number} {legacy.url}" in out
    assert fake.issues[legacy.number] == before


def test_a_scoped_miss_with_only_a_closed_legacy_child_creates_a_new_child(
    monkeypatch, capsys
) -> None:
    """The forbidden absorption, as a test: a closed bare-``F{n}`` child never matches."""
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)
    parent = fake.add_parent()
    legacy = fake.add(
        "Old title",
        f"{child_marker(PR_URL, 'F1')}\n\n## Source\n\nLegacy body.\n",
        state="CLOSED",
        labels=(constants.LABEL_REVIEW_FOLLOW_UP, "must-fix", constants.LABEL_APPROVE_FIX),
        parent=parent.number,
    )
    before = fake.snapshot(legacy.number)

    out = publish(capsys, fake, review_id=REVIEW_ID)

    created = fake.children_of(parent.number)[-1]
    assert created.number != legacy.number
    assert f"{REVIEW_ID}:F1: created #{created.number} {created.url}" in out
    assert child_marker(PR_URL, f"{REVIEW_ID}:F1") in created.body
    assert fake.issues[legacy.number] == before


def test_republishing_the_same_scoped_id_against_a_closed_child_preserves_it(
    monkeypatch, capsys
) -> None:
    """``preserved-closed`` survives for the same scoped identity alone (Z98(1)/(3))."""
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)
    publish(capsys, fake, review_id=REVIEW_ID)
    child = fake.children_of()[0]
    fake.close(child.number)
    before = fake.snapshot(child.number)

    out = publish(capsys, fake, review_id=REVIEW_ID)

    assert f"{REVIEW_ID}:F1: preserved-closed #{child.number} {child.url}" in out
    assert len(fake.children_of()) == 1
    assert fake.issues[child.number] == before


def test_duplicate_scoped_markers_fail_closed(monkeypatch, capsys) -> None:
    """Two children carrying one identity is an ambiguity no publish may resolve by guessing."""
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)
    parent = fake.add_parent()
    for _ in range(2):
        fake.add(
            "Duplicate",
            f"{child_marker(PR_URL, f'{REVIEW_ID}:F1')}\n",
            labels=(
                constants.LABEL_REVIEW_FOLLOW_UP,
                "must-fix",
                constants.LABEL_DECISION_PENDING,
            ),
            parent=parent.number,
        )

    with pytest.raises(
        UsageError, match=re.escape(f"multiple child issues for {REVIEW_ID}:F1")
    ):
        publish(capsys, fake, review_id=REVIEW_ID)


def test_duplicate_open_legacy_markers_fail_closed(monkeypatch, capsys) -> None:
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)
    parent = fake.add_parent()
    for _ in range(2):
        fake.add(
            "Duplicate legacy",
            f"{child_marker(PR_URL, 'F1')}\n",
            labels=(
                constants.LABEL_REVIEW_FOLLOW_UP,
                "must-fix",
                constants.LABEL_DECISION_PENDING,
            ),
            parent=parent.number,
        )

    with pytest.raises(UsageError, match="multiple open legacy children for F1"):
        publish(capsys, fake, review_id=REVIEW_ID)


def test_the_parent_table_and_summary_carry_one_row_per_finding_per_review(
    monkeypatch, capsys
) -> None:
    """Z98(5): the union of the parent's native children, keyed on the scoped id.

    Two reviews of one PR: the first published ``F1``/``F2``, both since decided and closed; the
    second publishes its own ``F1``. Every row appears exactly once, the id of each row is the
    id its own marker carries, and no row is keyed on a bare ``F1``.
    """
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)
    publish(
        capsys,
        fake,
        review_id=REVIEW_ID,
        findings=[finding(), finding(id="F2", priority="should-fix")],
    )
    parent = fake.parent
    for child in fake.children_of(parent.number):
        fake.close(child.number)

    publish(capsys, fake, review_id=REVIEW_ID_ITER, findings=[finding()])

    children = fake.children_of(parent.number)
    assert [child.number for child in children][-1] != children[0].number
    expected_rows = [f"{REVIEW_ID}:F1", f"{REVIEW_ID}:F2", f"{REVIEW_ID_ITER}:F1"]
    table = fake.issues[parent.number].body
    summary = fake.summary_body
    for row in expected_rows:
        assert table.count(f"| {row} |") == 1, row
        assert summary.count(f"| {row} |") == 1, row
    for child in children:
        assert summary.count(child.url) == 1
    # No row is keyed on a bare finding id, and no earlier review's row was dropped.
    assert "| F1 |" not in table and "| F1 |" not in summary
    assert len(children) == 3


def test_a_legacy_child_keeps_its_bare_f_n_row(monkeypatch, capsys) -> None:
    """A child from before scoping is not this review's finding, so its row stays bare."""
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)
    parent = fake.add_parent()
    legacy = fake.add(
        "An old finding",
        f"{child_marker(PR_URL, 'F2')}\n\n## Priority\n\n**Review confidence:** 3\n",
        labels=(
            constants.LABEL_REVIEW_FOLLOW_UP,
            "could-fix",
            constants.LABEL_DECISION_PENDING,
        ),
        parent=parent.number,
    )

    publish(capsys, fake, review_id=REVIEW_ID, findings=[finding()])

    table = fake.issues[parent.number].body
    assert table.count("| F2 |") == 1
    assert table.count(f"| {REVIEW_ID}:F1 |") == 1
    assert legacy.url in table
    # The priority and confidence cells are read back from the issue, not from this run.
    assert "| F2 | [#" in table and "| could-fix | 3 |" in table


def test_a_native_child_without_a_marker_is_refused_not_dropped(
    monkeypatch, capsys
) -> None:
    """Dropping an unidentifiable child would make the table disagree with GitHub."""
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)
    parent = fake.add_parent()
    fake.add(
        "Hand-added sub-issue",
        "No marker here.\n",
        labels=(constants.LABEL_REVIEW_FOLLOW_UP,),
        parent=parent.number,
    )

    with pytest.raises(UsageError, match="carries no review-finding marker"):
        publish(capsys, fake, review_id=REVIEW_ID)


def test_a_marker_value_that_is_neither_scoped_nor_bare_is_refused(
    monkeypatch, capsys
) -> None:
    """Z98(3): only a bare ``F{n}`` and a colon-bearing scoped id are representable rows."""
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)
    parent = fake.add_parent()
    fake.add(
        "Corrupted marker",
        f"{child_marker(PR_URL, 'GI1')}\n",
        labels=(constants.LABEL_REVIEW_FOLLOW_UP,),
        parent=parent.number,
    )

    with pytest.raises(UsageError, match="neither a scoped review id nor a legacy bare F id"):
        publish(capsys, fake, review_id=REVIEW_ID)


# ── The dry run mirrors both passes (Z98/S8.4) ───────────────────────────


def dry_run(capsys, fake: FakeRepo, **manifest_kwargs: object) -> str:
    """Run the publisher's read-only plan against the fake and return its lines."""
    publish_review_followups.dry_run(
        "mythical-forge/aidt",
        pr_info(),
        validate_manifest(manifest_obj(**manifest_kwargs)),
    )
    return capsys.readouterr().out


def test_the_dry_run_mirrors_the_scoped_and_legacy_passes(
    monkeypatch, capsys
) -> None:
    """The read-only plan cannot disagree with the write: R2's postcondition re-runs it.

    Three findings in one world: one already published under this identity (closed), one whose
    only match is an open legacy child, one with no match at all.
    """
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)
    parent = fake.add_parent()
    scoped = fake.add(
        "Published under this identity",
        f"{child_marker(PR_URL, f'{REVIEW_ID}:F1')}\n",
        state="CLOSED",
        labels=(constants.LABEL_REVIEW_FOLLOW_UP, "must-fix"),
        parent=parent.number,
    )
    legacy = fake.add(
        "Open legacy child",
        f"{child_marker(PR_URL, 'F2')}\n",
        labels=(constants.LABEL_REVIEW_FOLLOW_UP, "must-fix", constants.LABEL_DECISION_PENDING),
        parent=parent.number,
    )
    before = {
        number: fake.snapshot(number)
        for number in (parent.number, scoped.number, legacy.number)
    }

    out = dry_run(
        capsys,
        fake,
        review_id=REVIEW_ID,
        findings=[finding(), finding(id="F2"), finding(id="F3", title="Brand new")],
    )

    assert f"[dry-run] parent: reuse #{parent.number}" in out
    assert f"[dry-run] {REVIEW_ID}:F1: preserve closed #{scoped.number}" in out
    assert f"[dry-run] {REVIEW_ID}:F2: reconcile existing #{legacy.number}" in out
    assert f'[dry-run] {REVIEW_ID}:F3: create child "Brand new"' in out
    assert fake.issues[parent.number] == before[parent.number]
    assert fake.issues[scoped.number] == before[scoped.number]
    assert fake.issues[legacy.number] == before[legacy.number]
    assert fake.comments == []


# ── The publish record (Z101) ─────────────────────────────────────────────


def test_a_real_publish_writes_the_report_aidw_asked_for(
    monkeypatch, capsys, tmp_path
) -> None:
    """Z101: the record comes from the publisher, not from how an agent retells it.

    ``AIDW_PUBLISH_REPORT`` names the run directory's ``artifacts/``; the file is named for the
    manifest's stem and carries the same three keys ``aidw.github.parse_publish_output`` returns,
    with ``child_issues`` keyed by the scoped id (so two reviews' ``F1`` stay two entries).
    """
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)
    monkeypatch.setenv(publish_review_followups.REPORT_ENV_VAR, str(tmp_path))
    patch_context(monkeypatch)
    manifest_path = str(tmp_path / "review-manifest.json")
    Path(manifest_path).write_text(json.dumps(manifest_obj()), encoding="utf-8")

    code = publish_review_followups.main(["--pr", "276", "--input", manifest_path])

    assert code == 0
    destination = publish_review_followups.report_path(manifest_path)
    assert destination is not None
    assert destination.name == "review-manifest.report.json"
    document = json.loads(destination.read_text(encoding="utf-8"))
    assert document["schema_version"] == publish_review_followups.REPORT_SCHEMA_VERSION
    assert document["review_id"] == REVIEW_ID
    assert document["parent_issue"]["number"] == fake.parent.number
    child = fake.children_of()[0]
    assert document["child_issues"] == {
        f"{REVIEW_ID}:F1": {
            "number": child.number,
            "url": child.url,
            "action": "created",
        }
    }
    assert document["summary_comment"]["url"] == (
        f"{PR_URL}#issuecomment-{fake.comments[0]['id']}"
    )
    # Written in place, not left beside a partial file.
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "review-manifest.json",
        destination.name,
    ]


def patch_context(monkeypatch) -> None:
    """Stub the four ``gh`` reads ``main`` makes before it reads the manifest."""
    monkeypatch.setattr(publish_review_followups, "assert_gh_authenticated", lambda: None)
    monkeypatch.setattr(
        publish_review_followups, "resolve_repo", lambda _repo: "mythical-forge/aidt"
    )
    monkeypatch.setattr(publish_review_followups, "resolve_pr", lambda _pr: pr_info())


def test_the_report_path_is_named_for_the_manifest_so_iterations_do_not_collide(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.setenv(publish_review_followups.REPORT_ENV_VAR, str(tmp_path))

    review = publish_review_followups.report_path(str(tmp_path / "review-manifest.json"))
    iteration = publish_review_followups.report_path(
        str(tmp_path / "iter1-review-manifest.json")
    )

    assert review == tmp_path / "review-manifest.report.json"
    assert iteration == tmp_path / "iter1-review-manifest.report.json"


def test_no_report_is_written_without_the_handoff(monkeypatch, tmp_path) -> None:
    """A standalone publish writes GitHub state and nothing else."""
    monkeypatch.delenv(publish_review_followups.REPORT_ENV_VAR, raising=False)

    assert publish_review_followups.report_path(str(tmp_path / "review-manifest.json")) is None
    assert list(tmp_path.iterdir()) == []


def test_a_dry_run_records_nothing(monkeypatch, capsys, tmp_path) -> None:
    """Z101: a plan is not a publication, so it gets no report and no report directory."""
    fake = FakeRepo()
    patch_repo(monkeypatch, fake)
    monkeypatch.setenv(
        publish_review_followups.REPORT_ENV_VAR, str(tmp_path / "artifacts")
    )
    patch_context(monkeypatch)
    manifest_path = tmp_path / "review-manifest.json"
    manifest_path.write_text(json.dumps(manifest_obj()), encoding="utf-8")

    code = publish_review_followups.main(
        ["--pr", "276", "--input", str(manifest_path), "--dry-run"]
    )

    assert code == 0
    assert not (tmp_path / "artifacts").exists()
