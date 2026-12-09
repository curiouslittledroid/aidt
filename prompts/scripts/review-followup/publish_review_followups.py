#!/usr/bin/env python3
"""Publish a structured code-review finding manifest as GitHub follow-up tasks.

Sibling of ``review_followup.py``; both share :mod:`constants`, :mod:`proc`,
:mod:`gh`, and :mod:`logic`. All GitHub operations intentionally go through the
GitHub CLI. The script is idempotent by stable PR/finding markers and stops on
ambiguous matches rather than guessing which issue to modify.

**A finding's identity includes the review that produced it** (docs/specs/04-workflows.md §8.4,
docs/specs/08-decisions.md §17 Z98/Z99). Every review restarts its ids at ``F1``, so the manifest's
``reviewId`` is scoped onto each finding exactly once — :func:`logic.scoped_finding_id` — and
that composed ``<reviewId>:<id>`` is the marker's ``finding=`` value, the id printed in the
``<scoped id>: <action> #N <url>`` line and the id the parent table keys its rows on. Matching
is then two marker passes: exact on the composed id, then one **legacy** pass for the bare
``F{n}`` marker a pre-scoping publish wrote, which reconciles an *open* child only — a closed
bare-``F{n}`` child never absorbs a later review's finding. The parent table and the PR summary
are rebuilt from the parent's native children, each child's own marker supplying its id, so they
carry every review's rows and cannot drift from GitHub.

**What this publish did is recorded for the caller, not scraped from prose** (04-X5.1;
docs/specs/04-workflows.md §8.3, docs/specs/08-decisions.md §17 Z101). When ``aidw`` sets
:data:`REPORT_ENV_VAR` to a directory, a successful real publish writes
``<manifest stem>.report.json`` there — the parent, the summary comment and one entry per child,
keyed by the scoped id, with the same shape ``aidw/github.py`` reads. ``aidw`` therefore never has
to parse the publisher agent's final message to learn what was published, and an unset variable
means no side channel at all: a standalone publish still writes GitHub state and nothing else.

Run with any Python 3.9+, no install step (``AIDW_SCRIPTS_DIR`` is the toolkit's
absolute ``prompts/scripts`` directory, set by ``aidw`` for every stage):
  python3 "${AIDW_SCRIPTS_DIR:-<toolkit>/prompts/scripts}/review-followup/publish_review_followups.py" \\
    --pr <number-or-url> --input <manifest.json> --dry-run
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

# The frozen pieces stay on ``constants``: the comment-body decision literal, the role
# label names, the priority labels and the publisher's five-name obligation (E6.1 req 4 —
# it is *not* derived from config keys, so a repo-added label is a definition, not a
# publisher obligation). The marker accessors and the label definitions come from ``gh``,
# which owns the ``AIDW_REVIEW_FOLLOWUP_CONFIG`` handoff.
from constants import (
    DECISION_APPROVE_FIX,
    LABEL_DECISION_PENDING,
    LABEL_REVIEW_FOLLOW_UP,
    PRIORITY_LABELS,
    PUBLISHER_LABELS,
)
from gh import (
    LABEL_DEFINITIONS,
    GhIssue,
    PrInfo,
    assert_gh_authenticated,
    child_marker,
    child_marker_value,
    create_issue,
    create_label,
    create_pr_comment,
    edit_issue,
    issue_view,
    label_list,
    labels_of,
    list_comments,
    list_issues,
    parent_marker,
    resolve_pr,
    resolve_repo,
    summary_marker,
    update_issue_comment,
)
from logic import (
    Finding,
    Manifest,
    is_legacy_finding_id,
    parse_manifest,
    parse_publish_args,
    priority_label,
    scoped_finding_id,
)
from proc import UsageError


#: The environment variable ``aidw`` sets when it wants a machine-readable record of this
#: publish (docs/specs/04-workflows.md §8.3, docs/specs/08-decisions.md §17 Z101). It names an
#: existing **directory** — the run directory's ``artifacts/`` — and the publisher writes
#: ``<manifest stem>.report.json`` there. A directory rather than a path because the manifest's
#: own name already distinguishes the paths (``review-manifest`` for a review, ``iter2-review-
#: manifest`` for a loop iteration), so one value serves every publish of a run; and unset rather
#: than a defaulted path because a standalone publish must not leave files beside a user's
#: manifest. ``aidw.paths.PUBLISH_REPORT_ENV_VAR`` is the same literal on the toolkit side.
REPORT_ENV_VAR = "AIDW_PUBLISH_REPORT"

#: The report's own schema marker. ``aidw.read_publish_report`` reads a document carrying this
#: key and ignores one that does not, so a future shape can be added beside it instead of
#: silently misreading an old file.
REPORT_SCHEMA_VERSION = 1


@dataclass
class ChildRecord:
    """One finding as this publish resolved it: the identity it published under and the issue."""

    finding: Finding
    scoped_id: str
    issue: GhIssue
    action: str  # "created" | "updated" | "preserved-open" | "preserved-closed"


@dataclass
class PublishOutcome:
    """What one real publish wrote, in the terms :func:`report_document` records.

    Returned rather than printed-and-forgotten because exactly two callers need it: the CLI,
    which writes the report file when :data:`REPORT_ENV_VAR` names a directory, and the tests
    that pin the report's content against the run state's shape.
    """

    repo: str
    pr: PrInfo
    parent: GhIssue
    summary_comment: dict
    records: list[ChildRecord]


@dataclass
class PublishTarget:
    """One finding's publish identity: the bare id it was reviewed under, scoped exactly once.

    The scope is composed here and nowhere else (:func:`logic.scoped_finding_id`), and it is
    never written back into ``Finding.id`` or the manifest (docs/specs/08-decisions.md §17 Z99(2)):
    fusing it into ``id`` would fail ``logic.py``'s ``^F\\d+$``/sequential check and invite a
    double-scoped marker, and the run id would repeat per finding.
    """

    finding: Finding
    scoped_id: str


def publish_targets(manifest: Manifest) -> list[PublishTarget]:
    """The manifest's findings, each paired with its scoped published id, in review order."""
    return [
        PublishTarget(
            finding=finding,
            scoped_id=scoped_finding_id(manifest.review_id, finding.id),
        )
        for finding in manifest.findings
    ]


# ── Issue bodies ──────────────────────────────────────────────────────────


def parent_body(pr: PrInfo, rows: str | None = None) -> str:
    return f"""{parent_marker(pr.url)}

## Source

Review findings from [PR #{pr.number}]({pr.url}).

## Purpose

This issue groups the actionable findings from the completed review. Each finding is a child issue and must receive an explicit human decision before implementation.

## Human decision gate

- `Decision: approve-fix` — an agent may implement the child task.
- `Decision: accepted-risk` — do not implement; record the rationale and close the child issue when appropriate.
- `Decision: not-a-bug` — the finding is rejected with evidence; close the child issue.

Agents must not implement a child issue while it has the `decision-pending` label. The human decision must be recorded in an issue comment and reflected by removing `decision-pending` and adding the appropriate workflow label or closing the issue.

## Child issues

{rows or "The child issue list is added after all children are created."}
"""


def child_body(pr: PrInfo, parent: GhIssue, target: PublishTarget) -> str:
    finding = target.finding
    priority_text = {
        "must-fix": "Must fix",
        "should-fix": "Should fix",
    }.get(finding.priority, "Could fix")
    return f"""{child_marker(pr.url, target.scoped_id)}

## Source

Found during review of [PR #{pr.number}]({pr.url}).
Parent task: [Review follow-ups for PR #{pr.number}]({parent.url})

## Priority

{priority_text}

**Review confidence:** {finding.confidence}

## What I found

{finding.whatFound}

## Why it matters

{finding.whyItMatters}

## Trigger and effect

{finding.triggerAndEffect}

## Where

{finding.where}

## Suggested fix

{finding.suggestedFix}

## Acceptance criteria

- [ ] The defect described above is corrected without expanding scope.
- [ ] A focused regression test covers the trigger and expected result.
- [ ] Relevant repository checks pass and their real results are reported.
- [ ] Any remaining limitation is documented in the issue before closure.

## Agent workflow

Do not start implementation while this issue has `decision-pending`.
A human must comment one of:

- `{DECISION_APPROVE_FIX}`
- `Decision: accepted-risk` plus rationale
- `Decision: not-a-bug` plus evidence

For approved work, comment `Status: in progress`, implement only this issue, run the acceptance checks, and report the files changed and commands/results before requesting review.
"""


#: The confidence line :func:`child_body` renders. Read back from the child's own body when the
#: table is rebuilt from native children, so a row is derived from GitHub state and not from this
#: run's in-memory findings.
_CONFIDENCE_LINE = re.compile(r"^\*\*Review confidence:\*\*\s*(\d+)\s*$", re.MULTILINE)


@dataclass
class PublishedRow:
    """One row of the parent table and the PR summary: a native child and the id its marker says.

    Built from the parent's native children alone (docs/specs/04-workflows.md §8.4,
    docs/specs/08-decisions.md §17 Z98(5)): ``scoped_id`` is the child's own marker value, so the
    rows are the union of every published child — one per finding per review, a legacy child
    keeping its bare ``F{n}`` row — and the id is never re-derived from this run's manifest.
    """

    scoped_id: str
    issue: GhIssue

    def render(self) -> str:
        issue = self.issue
        pending = LABEL_DECISION_PENDING in labels_of(issue)
        decision = "Pending" if pending else "Existing decision preserved"
        if issue.state == "CLOSED":
            status = "Preserved closed"
        elif pending:
            status = "Awaiting human decision"
        else:
            status = "Existing decision preserved"
        return (
            f"| {self.scoped_id} | [#{issue.number} — {issue.title}]({issue.url}) | "
            f"{priority_label(issue.labels) or '—'} | {child_confidence(issue.body)} | "
            f"{decision} | {status} |"
        )


def child_confidence(body: str) -> str:
    """The confidence :func:`child_body` recorded, or ``—`` when the child carries none.

    Legacy children were written by the same body template, but a hand-edited issue may not carry
    the line at all: an em dash keeps the table honest rather than inventing a number.
    """
    match = _CONFIDENCE_LINE.search(body)
    return match.group(1) if match else "—"


def published_rows(repo: str, parent: GhIssue, pr: PrInfo) -> list[PublishedRow]:
    """The parent's native children, each with the finding id its **own marker** carries.

    Native order (``parent.sub_issue_numbers``) is the row order, so the table and the summary
    follow GitHub's own ordering rather than a listing this module happens to read first. A
    native child whose body carries no child marker cannot be a published finding: it is refused
    here, because dropping it would make the table disagree with GitHub and guessing its id would
    put a wrong row in front of a human.

    The marker value is also required to be one of the two known shapes — a legacy bare ``F{n}``
    or a scoped id containing the colon (docs/specs/08-decisions.md §17 Z98(3)). A third shape is a
    corruption this module must not render as if it were an identity.
    """
    rows: list[PublishedRow] = []
    for number in parent.sub_issue_numbers:
        issue = issue_view(repo, number)
        scoped_id = child_marker_value(pr.url, issue.body)
        if not scoped_id:
            raise UsageError(
                f"Native child #{number} of parent #{parent.number} carries no review-finding "
                "marker; refusing to build a parent table that would drop it."
            )
        if not is_legacy_finding_id(scoped_id) and ":" not in scoped_id:
            raise UsageError(
                f"Native child #{number} of parent #{parent.number} carries the marker value "
                f'{scoped_id!r}, which is neither a scoped review id nor a legacy bare F id.'
            )
        rows.append(PublishedRow(scoped_id=scoped_id, issue=issue))
    return rows


def summary_body(pr: PrInfo, parent: GhIssue, rows: list[PublishedRow]) -> str:
    table = "\n".join(row.render() for row in rows)
    return f"""{summary_marker(pr.url)}

## Review follow-up tasks

The completed review produced the following task issues. Each issue is a child of [#{parent.number}]({parent.url}) and starts with `decision-pending` unless it was a previously decided closed child preserved during reconciliation.

| Finding | Task | Priority | Confidence | Human decision | Status |
|---|---|---:|---:|---|---|
{table}

### Decision protocol

A human should comment on each open pending child issue with `{DECISION_APPROVE_FIX}`, `Decision: accepted-risk`, or `Decision: not-a-bug`. Agents may implement only issues explicitly approved with `{DECISION_APPROVE_FIX}`.
"""


# ── Validation ────────────────────────────────────────────────────────────


def exact_count(text: str, value: str) -> int:
    """Count non-overlapping occurrences of an exact string."""
    if not value:
        return 0
    count = 0
    offset = 0
    while True:
        index = text.find(value, offset)
        if index < 0:
            return count
        count += 1
        offset = index + len(value)


def validate_parent(issue: GhIssue, pr: PrInfo, must_be_open: bool) -> None:
    marker = parent_marker(pr.url)
    if exact_count(issue.body, marker) != 1:
        raise UsageError(f"Parent #{issue.number} has an invalid or duplicated parent marker.")
    if pr.url not in issue.body:
        raise UsageError(f"Parent #{issue.number} does not link to {pr.url}.")
    if LABEL_REVIEW_FOLLOW_UP not in labels_of(issue):
        raise UsageError(f"Parent #{issue.number} is missing {LABEL_REVIEW_FOLLOW_UP}.")
    if LABEL_DECISION_PENDING in labels_of(issue):
        raise UsageError(f"Parent #{issue.number} must not have {LABEL_DECISION_PENDING}.")
    if must_be_open and issue.state != "OPEN":
        raise UsageError(f"New parent #{issue.number} is not open.")


CHILD_SECTIONS = (
    "## Source",
    "## Priority",
    "## What I found",
    "## Why it matters",
    "## Trigger and effect",
    "## Where",
    "## Suggested fix",
    "## Acceptance criteria",
    "## Agent workflow",
)


def validate_child(
    issue: GhIssue, pr: PrInfo, parent: GhIssue, target: PublishTarget
) -> None:
    finding = target.finding
    marker = child_marker(pr.url, target.scoped_id)
    if exact_count(issue.body, marker) != 1:
        raise UsageError(
            f"Child #{issue.number} has an invalid or duplicated {target.scoped_id} marker."
        )
    if pr.url not in issue.body or parent.url not in issue.body:
        raise UsageError(f"Child #{issue.number} is missing the PR or parent link.")
    for section in CHILD_SECTIONS:
        if section not in issue.body:
            raise UsageError(f"Child #{issue.number} is missing {section}.")
    if issue.state != "OPEN":
        raise UsageError(f"New or updated child #{issue.number} is not open.")
    labels = labels_of(issue)
    priority_labels = [label for label in PRIORITY_LABELS if label in labels]
    if (
        LABEL_REVIEW_FOLLOW_UP not in labels
        or LABEL_DECISION_PENDING not in labels
        or len(priority_labels) != 1
        or priority_labels[0] != finding.priority
    ):
        raise UsageError(
            f"Child #{issue.number} has incorrect labels: {', '.join(sorted(labels))}"
        )
    if issue.parent != parent.number:
        raise UsageError(
            f"Child #{issue.number} is not a native sub-issue of parent #{parent.number}."
        )


# ── Reconciliation helpers ────────────────────────────────────────────────


def ensure_labels(repo: str, dry_run: bool) -> None:
    existing = {str(label.get("name")) for label in label_list(repo)}
    for name in PUBLISHER_LABELS:
        if name in existing:
            continue
        if dry_run:
            print(f"[dry-run] would create missing label: {name}")
            continue
        definition = LABEL_DEFINITIONS.get(name)
        if not definition:
            raise UsageError(f"No label definition for {name}.")
        create_label(repo, name, definition["color"], definition["description"])
        verified = {str(label.get("name")) for label in label_list(repo)}
        if name not in verified:
            raise UsageError(f"Label {name} was created but could not be verified.")
        existing.add(name)


def marker_matches(issues: list[dict], marker: str) -> list[dict]:
    """The non-PR issues among ``issues`` whose body carries the exact marker, in listing order.

    A literal substring test, never a regex: the marker's URL dots are regex metacharacters and a
    ``re.search`` "for flexibility" matches a near-miss body and orphans a real parent
    (docs/specs/03-gates-and-prompts.md §7.2, D5).
    """
    found = []
    for issue in issues:
        if issue.get("pull_request") or not isinstance(issue.get("body"), str):
            continue
        if marker not in issue["body"]:
            continue
        found.append(
            {
                "number": int(issue["number"]),
                "title": str(issue["title"]),
                "state": str(issue["state"]),
                "url": str(issue["html_url"]),
                "body": str(issue["body"]),
            }
        )
    return found


def find_marked_issues(repo: str, marker: str) -> list[dict]:
    """Find non-PR issues whose body contains an exact marker."""
    return marker_matches(list_issues(repo), marker)


def find_published_child(
    issues: list[dict], pr: PrInfo, target: PublishTarget
) -> dict | None:
    """The child this publish identity already owns, or ``None`` when it owns none.

    Two marker passes (docs/specs/04-workflows.md §8.4, docs/specs/08-decisions.md §17 Z98(3)):

    1. **exact on the composed scoped id** — the child a previous publish of *this* review
       produced, closed or not;
    2. on a miss, one **legacy** pass for the bare ``F{n}`` marker that pre-scoping publishes
       wrote, which matches an **open** child only. A still-open finding is therefore not
       duplicated, while a *closed* bare-``F{n}`` child never matches — reconciling it is
       exactly the absorption Z98(1) forbids (PR #276's two findings onto #278/#279), and is why
       ``preserved-closed`` survives only for re-publishing the same scoped identity.

    Duplicate matches fail closed in both passes: two children carrying one identity is an
    ambiguity no publish may resolve by guessing. The legacy pass reads the marker, never the
    parent table — a title match is a second source of truth §8.4 forbids and the entry itself
    rejects.
    """
    scoped = marker_matches(issues, child_marker(pr.url, target.scoped_id))
    if len(scoped) > 1:
        raise UsageError(
            f"Found multiple child issues for {target.scoped_id}: "
            f"{', '.join(str(issue['number']) for issue in scoped)}"
        )
    if scoped:
        return scoped[0]

    legacy = [
        issue
        for issue in marker_matches(issues, child_marker(pr.url, target.finding.id))
        if str(issue["state"]).upper() == "OPEN"
    ]
    if len(legacy) > 1:
        raise UsageError(
            f"Found multiple open legacy children for {target.finding.id}: "
            f"{', '.join(str(issue['number']) for issue in legacy)}"
        )
    return legacy[0] if legacy else None


def create_parent(repo: str, pr: PrInfo) -> GhIssue:
    issue = create_issue(
        repo,
        title=f"Review follow-ups: PR #{pr.number} — {pr.title}",
        body=parent_body(pr),
        labels=[LABEL_REVIEW_FOLLOW_UP],
    )
    validate_parent(issue, pr, True)
    return issue


def create_child(
    repo: str, pr: PrInfo, parent: GhIssue, target: PublishTarget
) -> GhIssue:
    finding = target.finding
    issue = create_issue(
        repo,
        title=finding.title,
        body=child_body(pr, parent, target),
        labels=[LABEL_REVIEW_FOLLOW_UP, finding.priority, LABEL_DECISION_PENDING],
        parent_number=parent.number,
    )
    validate_child(issue, pr, parent, target)
    return issue


def reconcile_pending_child(
    repo: str, pr: PrInfo, parent: GhIssue, target: PublishTarget, issue: GhIssue
) -> GhIssue:
    """Rewrite an open child that still awaits a human decision, under its scoped identity.

    Only an undecided child is rewritten: a legacy child reconciled by the fallback pass keeps
    its `decision-pending` gate and simply gains the scoped marker, so the finding is not
    duplicated and the human still decides it. A child that already carries a decision is
    preserved untouched by :func:`reconcile_child`.
    """
    finding = target.finding
    remove_labels = [
        label
        for label in PRIORITY_LABELS
        if label != finding.priority and label in labels_of(issue)
    ]
    edit_issue(
        repo,
        issue.number,
        title=finding.title,
        body=child_body(pr, parent, target),
        add_labels=[LABEL_REVIEW_FOLLOW_UP, finding.priority, LABEL_DECISION_PENDING],
        remove_labels=remove_labels,
    )
    updated = issue_view(repo, issue.number)
    validate_child(updated, pr, parent, target)
    return updated


def reconcile_parent_labels(repo: str, parent: GhIssue) -> GhIssue:
    labels = labels_of(parent)
    add_labels = None if LABEL_REVIEW_FOLLOW_UP in labels else [LABEL_REVIEW_FOLLOW_UP]
    remove_labels = (
        [LABEL_DECISION_PENDING] if LABEL_DECISION_PENDING in labels else None
    )
    if not add_labels and not remove_labels:
        return parent
    edit_issue(repo, parent.number, add_labels=add_labels, remove_labels=remove_labels)
    return issue_view(repo, parent.number)


def update_parent_table(
    repo: str, parent: GhIssue, pr: PrInfo, rows: list[PublishedRow]
) -> GhIssue:
    """Rewrite the parent table as the union of its native children, keyed on the scoped id.

    The rows come from :func:`published_rows`, never from this run's findings, so an earlier
    review's row survives a re-review and a legacy child keeps its bare ``F{n}`` row
    (docs/specs/04-workflows.md §8.4, docs/specs/08-decisions.md §17 Z98(5)). The postcondition keys on
    the **scoped** id: keying on the bare ``finding.id`` cannot represent two reviews' ``F1`` and
    was the second half of the PR #276 defect.
    """
    table = "\n".join(row.render() for row in rows)
    updated_body = parent_body(
        pr,
        f"| Finding | Issue | Priority | Confidence | Decision | Status |\n"
        f"|---|---|---:|---:|---|---|\n{table}",
    )
    edit_issue(repo, parent.number, body=updated_body)
    updated = issue_view(repo, parent.number)
    validate_parent(updated, pr, False)
    for row in rows:
        if exact_count(updated.body, f"| {row.scoped_id} |") != 1:
            raise UsageError(
                f"Parent #{parent.number} does not contain exactly one row for "
                f"{row.scoped_id}."
            )
    return updated


def update_summary(
    repo: str, pr: PrInfo, parent: GhIssue, rows: list[PublishedRow]
) -> dict:
    """Create or update the single PR summary comment and return the verified comment.

    The comment is returned because the publish record (Z101) reports its URL from the same
    re-read that proves it exists exactly once — never from the value the create call echoed.
    """
    body = summary_body(pr, parent, rows)
    marker = summary_marker(pr.url)
    matches = [
        comment
        for comment in list_comments(repo, pr.number)
        if marker in str(comment.get("body") or "")
    ]
    if len(matches) > 1:
        raise UsageError(
            f"Found multiple summary comments for {pr.url}: "
            f"{', '.join(str(c.get('id')) for c in matches)}"
        )

    if not matches:
        create_pr_comment(repo, pr.number, body)
    else:
        update_issue_comment(repo, int(matches[0]["id"]), body)

    verified = [
        comment
        for comment in list_comments(repo, pr.number)
        if marker in str(comment.get("body") or "")
    ]
    if len(verified) != 1:
        raise UsageError(
            f"Expected exactly one summary comment after publishing, found {len(verified)}."
        )
    final_body = str(verified[0].get("body") or "")
    for row in rows:
        if exact_count(final_body, f"| {row.scoped_id} |") != 1:
            raise UsageError(f"Summary is missing exactly one row for {row.scoped_id}.")
        if exact_count(final_body, row.issue.url) != 1:
            raise UsageError(
                f"Summary does not contain exactly one link for {row.issue.url}."
            )
    if parent.url not in final_body or pr.url not in final_body:
        raise UsageError("Summary is missing the parent or PR link.")

    print(f"Summary comment: {verified[0].get('html_url')}")
    return verified[0]


# ── Commands ──────────────────────────────────────────────────────────────


def dry_run(repo: str, pr: PrInfo, manifest: Manifest) -> None:
    ensure_labels(repo, True)

    parents = find_marked_issues(repo, parent_marker(pr.url))
    if len(parents) > 1:
        raise UsageError(
            f"Found multiple parent issues for {pr.url}: "
            f"{', '.join(str(issue['number']) for issue in parents)}"
        )
    parent_label = "create" if not parents else f"reuse #{parents[0]['number']}"
    print(f"[dry-run] parent: {parent_label}")

    # The same two passes a real publish runs (:func:`find_published_child`), so the read-only
    # plan cannot disagree with the write: R2's `--dry-run` postcondition re-runs exactly this.
    issues = list_issues(repo)
    for target in publish_targets(manifest):
        match = find_published_child(issues, pr, target)
        if match is None:
            print(
                f'[dry-run] {target.scoped_id}: create child "{target.finding.title}"'
            )
            continue
        verb = (
            "preserve closed"
            if str(match["state"]).upper() == "CLOSED"
            else "reconcile existing"
        )
        print(f"[dry-run] {target.scoped_id}: {verb} #{match['number']}")
    print(f"[dry-run] summary: {'create after children' if not parents else 'create or update'}")


def publish(repo: str, pr: PrInfo, manifest: Manifest) -> PublishOutcome:
    """Publish the manifest and return what was written (never scanned back from stdout)."""
    ensure_labels(repo, False)

    parents = find_marked_issues(repo, parent_marker(pr.url))
    if len(parents) > 1:
        raise UsageError(
            f"Found multiple parent issues for {pr.url}: "
            f"{', '.join(str(issue['number']) for issue in parents)}"
        )

    parent = create_parent(repo, pr) if not parents else issue_view(repo, int(parents[0]["number"]))
    parent = reconcile_parent_labels(repo, parent)
    validate_parent(parent, pr, False)

    # A single listing is enough: each published identity has a unique marker, so a child
    # created earlier in this loop cannot match a later finding.
    existing_issues = list_issues(repo)

    records: list[ChildRecord] = []
    for target in publish_targets(manifest):
        match = find_published_child(existing_issues, pr, target)
        if match is not None:
            issue = issue_view(repo, int(match["number"]))
            if issue.parent != parent.number:
                raise UsageError(
                    f"Existing child #{issue.number} is not a native sub-issue of "
                    f"parent #{parent.number}."
                )
            issue, action = reconcile_child(repo, pr, parent, target, issue)
        else:
            issue = create_child(repo, pr, parent, target)
            action = "created"

        records.append(
            ChildRecord(
                finding=target.finding,
                scoped_id=target.scoped_id,
                issue=issue,
                action=action,
            )
        )
        print(f"{target.scoped_id}: {action} #{issue.number} {issue.url}")

    # The table and the summary are rebuilt from the parent's **native children** (re-read after
    # the loop, so this review's new children are included), each child's own marker supplying
    # its id — the union of every review's rows, never this run's findings alone.
    final_parent = issue_view(repo, parent.number)
    rows = published_rows(repo, final_parent, pr)
    final_parent = update_parent_table(repo, final_parent, pr, rows)
    for record in records:
        if record.issue.number not in final_parent.sub_issue_numbers:
            raise UsageError(
                f"Parent #{final_parent.number} is missing native child "
                f"#{record.issue.number}."
            )

    summary_comment = update_summary(repo, pr, final_parent, rows)
    print(f"Parent issue: {final_parent.url}")

    return PublishOutcome(
        repo=repo,
        pr=pr,
        parent=final_parent,
        summary_comment=summary_comment,
        records=records,
    )


def reconcile_child(
    repo: str, pr: PrInfo, parent: GhIssue, target: PublishTarget, issue: GhIssue
) -> tuple[GhIssue, str]:
    """Decide what to do with an already-existing child of **this** scoped identity.

    ``preserved-closed`` is answered only here, and here only for the same scoped identity: the
    exact pass is the only caller that can reach a closed child (the legacy pass matches open
    children only), so re-publishing the same review's finding leaves its closed child alone while
    a re-review's ``F1`` always gets a child of its own (Z98(1)/(3)). A decided child is never
    reopened or rewritten — that is the publisher prompt's "preserve human decisions" rule.
    """
    if issue.state == "CLOSED":
        return issue, "preserved-closed"
    if LABEL_DECISION_PENDING in labels_of(issue):
        return reconcile_pending_child(repo, pr, parent, target, issue), "updated"
    return issue, "preserved-open"


# ── The publish record (Z101) ────────────────────────────────────────────


def report_path(manifest_path: str) -> Path | None:
    """Where this publish's record goes, or ``None`` when ``aidw`` did not ask for one.

    Keyed on the manifest's **stem**, so a run's review publish and its loop iterations cannot
    overwrite each other's records inside one ``artifacts/`` directory. ``-`` (a manifest on
    stdin) has no stem to keep, so it gets the review manifest's name, which is the only name a
    piped publish could mean.
    """
    directory = os.environ.get(REPORT_ENV_VAR, "").strip()
    if not directory:
        return None
    stem = "review-manifest" if manifest_path == "-" else Path(manifest_path).stem
    return Path(directory) / f"{stem}.report.json"


def report_document(manifest: Manifest, outcome: PublishOutcome) -> dict:
    """The JSON document ``aidw`` reads back, in the shape its run state already uses.

    ``parent_issue``/``summary_comment``/``child_issues`` are the same three keys
    ``aidw.github.parse_publish_output`` returns, so the report replaces that parse rather than
    running beside it, and ``child_issues`` is keyed by the **scoped** id for Z99's reason: two
    reviews' ``F1`` are two entries. A summary comment has no issue number — the text form's
    ``number`` is ``None`` for a ``#issuecomment-`` URL — and it is filled the same way here, so
    the two sources are interchangeable.
    """
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "review_id": manifest.review_id,
        "repository": outcome.repo,
        "pr": outcome.pr.number,
        "parent_issue": {
            "number": outcome.parent.number,
            "url": outcome.parent.url,
        },
        "summary_comment": {
            "number": None,
            "url": str(outcome.summary_comment.get("html_url") or ""),
        },
        "child_issues": {
            record.scoped_id: {
                "number": record.issue.number,
                "url": record.issue.url,
                "action": record.action,
            }
            for record in outcome.records
        },
    }


def write_report(path: Path, document: dict) -> None:
    """Write the record atomically, so a concurrent reader never sees a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{path.name}.tmp")
    partial.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    os.replace(partial, path)


# ── Entry point ───────────────────────────────────────────────────────────


def read_manifest(path: str) -> Manifest:
    content = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    return parse_manifest(content)


def main(argv: list[str]) -> int:
    options = parse_publish_args(argv)

    assert_gh_authenticated()
    repo = resolve_repo(options.repo)
    pr = resolve_pr(options.pr)
    if pr.state.upper() != "OPEN":
        raise UsageError(f"PR #{pr.number} is {pr.state}; only open PRs are supported.")
    if pr.baseRefName != "main":
        raise UsageError(f"PR #{pr.number} targets {pr.baseRefName}, not main.")
    manifest = read_manifest(options.input)

    print(f"Repository: {repo}")
    print(f"PR: #{pr.number} {pr.url}")
    print(f"Findings: {len(manifest.findings)}")

    if options.dry_run:
        # A plan publishes nothing and therefore records nothing: a report file on a dry run
        # would be a fabricated publication record (Z101, the same rule as `[dry-run]` output).
        dry_run(repo, pr, manifest)
        return 0

    outcome = publish(repo, pr, manifest)
    destination = report_path(options.input)
    if destination is not None:
        try:
            write_report(destination, report_document(manifest, outcome))
        except OSError as error:
            # The GitHub writes are done and verified by this point. Failing the publish over an
            # audit file would turn a completed publication into a red stage; the caller then
            # falls back to its text parse, which is exactly what it did before Z101.
            sys.stderr.write(
                f"warning: could not write the publish report to {destination}: {error}\n"
            )
    return 0


def cli(argv: list[str] | None = None) -> int:
    try:
        return main(sys.argv[1:] if argv is None else argv)
    except UsageError as error:
        if error.exit_code == 0:
            sys.stdout.write(f"{error}\n")
        else:
            sys.stderr.write(f"error: {error}\n")
        return error.exit_code
    except Exception as error:  # noqa: BLE001 - mirrors the TS top-level handler
        sys.stderr.write(f"error: {error}\n")
        return 2


if __name__ == "__main__":
    sys.exit(cli())
