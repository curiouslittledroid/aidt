"""GitHub access for AIDW (docs/specs/04-workflows.md §8.3, docs/specs/06-configuration.md §13).

Safety rule: AIDT **reads** GitHub only through ``gh`` (read-only, structured JSON) and
**writes** only through AIDT's bundled Python scripts under
``prompts/scripts/review-followup/``. Python never calls ``gh issue create``,
``gh pr comment``, or a mutating ``gh api`` method directly.

This module is also the toolkit side of the **config handoff** to those scripts (E6.1,
EXTRACTION.md §3.4/§3.9, D5): :func:`serialize_github_config` turns a resolved
:class:`~aidw.target_config.ResolvedConfig`'s ``github.markers.*``/``github.labels.*``
leaves into the JSON one environment variable carries
(:data:`aidw.paths.REVIEW_FOLLOWUP_CONFIG_ENV_VAR`). Both invocation seams use this one
serializer — the stage environment (:func:`aidw.runner.run_stage`, so agent-invoked
scripts inherit it) and aidw's own script runs (:func:`_run`) — because a repository whose
publisher writes one marker while ``select`` searches for another silently finds no parent
issue.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from aidw.paths import REVIEW_FOLLOWUP_CONFIG_ENV_VAR

if TYPE_CHECKING:  # stdlib-only at runtime: the annotation below is never evaluated.
    from aidw.target_config import ResolvedConfig

GH = "gh"

#: The three marker names, in ``constants.py``/``§3.4`` order. A typo here would ask the
#: scripts for a template they do not validate, so the serializer refuses a missing leaf
#: instead of emitting a partial payload.
MARKER_NAMES = ("parent", "child", "summary")

#: The two fields every ``github.labels.<name>`` entry carries (§3.4, D5).
LABEL_FIELDS = ("color", "description")

_MARKERS_PREFIX = "github.markers."
_LABELS_PREFIX = "github.labels."

SCRIPT_DIR = ("prompts", "scripts", "review-followup")
PUBLISH_SCRIPT = "publish_review_followups.py"
FOLLOWUP_SCRIPT = "review_followup.py"

DEFAULT_TIMEOUT = 120

#: ``review_followup.py`` exit codes.
EXIT_OK = 0
EXIT_VERIFY_FAILED = 1
EXIT_ERROR = 2
EXIT_NONE_AVAILABLE = 3
EXIT_CONFLICT = 4

_PR_FIELDS = "number,url,state,isDraft,baseRefName,headRefName,title"

#: A URL as a report may render it: schemed (a bare ``#18`` beside the link is a human
#: reference, not the link), stopping at whitespace and at the punctuation Markdown wraps one in
#: (``|`` for a table cell, a backtick for inline code). Without the trailing-boundary care the
#: capture swallowed the closing pipe and the issue number came out as ``None``.
_URL_TOKEN = r"https?://[^\s`|]+"

#: The same token narrowed to an issue URL, preferred where a line may mention more than one link
#: (``**Parent issue:** #18 — <issue url>``) so the PR or comment link cannot be picked instead.
_ISSUE_URL_TOKEN = _URL_TOKEN + r"/issues/\d+"

#: The parent and summary lines, **not anchored at the line start** and tolerant of the emphasis
#: a model puts around a label (``**Parent issue:** #18 — <url>``, ``**PR summary comment:** <url>``).
#: Anchoring was the Z101 defect's second half: a real publisher agent reported the lines inside a
#: Markdown table, every line began with ``|``, and an anchored pattern matched nothing — so a
#: publish that created a parent and four children was recorded as having created none.
#: Deliberately *not* widened further: the report file (Z101) is the primary source, and this
#: stays the fallback for a publisher run out of an older checkout (Z100(e)).
_PARENT_LINE = re.compile(
    r"\bParent issue:?[\s*]*[^\n]*?(" + _ISSUE_URL_TOKEN + r")", re.IGNORECASE
)
_PARENT_ANY_LINE = re.compile(
    r"\bParent issue:?[\s*]*[^\n]*?(" + _URL_TOKEN + r")", re.IGNORECASE
)
_SUMMARY_LINE = re.compile(
    r"\bsummary comment:?[\s*]*[^\n]*?(" + _URL_TOKEN + r"#issuecomment-\d+)",
    re.IGNORECASE,
)
_SUMMARY_ANY_LINE = re.compile(
    r"\bsummary comment:?[\s*]*[^\n]*?(" + _URL_TOKEN + r")", re.IGNORECASE
)
#: A publisher line: ``<scoped finding id>: <action> #<n> <url>``. The id is the review-scoped
#: ``<reviewId>:<id>`` (docs/specs/04-workflows.md §8.4, docs/specs/08-decisions.md §17 Z99), so its
#: colon belongs to the key: matched here and used verbatim as the run state's `child_issues`
#: key, two reviews' `F1` are two distinct entries and a re-review's child is addressable beside
#: the earlier review's. A bare legacy id still matches, so an older publisher's output parses.
#: Not anchored either, for the same reason: a table cell, a bullet or a quote must not hide a
#: published child. The left boundary keeps the id from being read out of a longer token (a
#: marker's ``finding=<id>`` has ``=`` before it, never this), and ``#<n> <url>`` is required, so
#: prose mentioning an id cannot be mistaken for a publish line.
_CHILD_LINE = re.compile(
    r"(?<![A-Za-z0-9._:/-])([A-Za-z0-9][A-Za-z0-9._:-]*):\s*"
    r"(created|updated|preserved-open|preserved-closed)\s+#(\d+)\s+(" + _URL_TOKEN + r")"
)
#: The publisher's ``--dry-run`` parent verdict: ``create`` when no parent issue exists yet,
#: ``reuse #N`` when the markers find the one a real run would have created. Deliberately
#: matched on the dry-run line rather than on an issue number, because "create" is the only
#: value that proves nothing was published.
_DRY_RUN_PARENT = re.compile(r"^\[dry-run\] parent:\s*(.+)$", re.MULTILINE)
_URL_NUMBER = re.compile(r"/(\d+)/?$")


@dataclass
class ScriptResult:
    argv: list[str]
    exit_code: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


def gh_available() -> bool:
    return shutil.which(GH) is not None


# --------------------------------------------------------------------------- #
# Config handoff (E6.1)
# --------------------------------------------------------------------------- #


def serialize_github_config(config: ResolvedConfig) -> str:
    """Serialize a resolved config's GitHub leaves as the scripts' handoff JSON (E6.1).

    The payload is exactly what ``prompts/scripts/review-followup/gh.py`` parses:

    .. code-block:: json

        {"markers": {"parent": "…", "child": "…", "summary": "…"},
         "labels": {"<name>": {"color": "…", "description": "…"}}}

    Label names are **enumerated from the resolved entries**, never a hardcoded list: a
    repo-added label resolves a leaf like any other, and ``resolve_config`` merges the
    seeded definitions underneath the declared ones, so the payload always carries the
    fully-resolved set (a repo that overrides one colour still sends the other five).

    The parameter is a ``ResolvedConfig``, read through its ``Mapping`` interface (a
    dotted path -> ``ResolvedValue``); the import is ``TYPE_CHECKING``-only so this module
    stays a stdlib-only leaf at runtime.

    A missing/unset marker leaf is a ``ValueError``, not an omission: aidw always resolves
    the three from :data:`~aidw.target_config.TOOLKIT_DEFAULTS`, so a hole means the caller
    passed a hand-built config, and emitting it would make the script fail closed later
    with a much less specific message. Pure: no I/O, no mutation.
    """
    entries = config
    markers: dict[str, str] = {}
    for name in MARKER_NAMES:
        entry = entries.get(_MARKERS_PREFIX + name)
        value = getattr(entry, "value", None)
        if entry is None or value is None:
            raise ValueError(
                f"cannot serialize the review-followup config: `github.markers.{name}` "
                "did not resolve"
            )
        markers[name] = str(value)

    labels: dict[str, dict[str, str]] = {}
    for path in entries:
        if not path.startswith(_LABELS_PREFIX):
            continue
        name, _, key = path[len(_LABELS_PREFIX) :].rpartition(".")
        if not name or key not in LABEL_FIELDS:
            continue
        entry = entries[path]
        value = getattr(entry, "value", None)
        if value is None:
            continue
        labels.setdefault(name, {})[key] = str(value)

    # A label with only one of its two fields would be rejected by the script anyway; do
    # it here, where the message can name the unresolved leaf.
    for name, definition in labels.items():
        missing = [key for key in LABEL_FIELDS if key not in definition]
        if missing:
            raise ValueError(
                f"cannot serialize the review-followup config: "
                f"`github.labels.{name}.{missing[0]}` did not resolve"
            )

    return json.dumps({"markers": markers, "labels": labels})


# --------------------------------------------------------------------------- #
# Process execution
# --------------------------------------------------------------------------- #


def _run(
    argv: list[str],
    repo: Path,
    timeout: int = DEFAULT_TIMEOUT,
    *,
    config: ResolvedConfig | None = None,
) -> tuple[int, str, str]:
    """Run ``argv`` in ``repo``; with ``config``, carry the resolved GitHub handoff.

    ``config=None`` leaves :data:`REVIEW_FOLLOWUP_CONFIG_ENV_VAR` out of the child
    environment entirely — the scripts then use their frozen fallbacks, which is
    byte-identical to the toolkit defaults (E6.1). The read-only ``gh`` helpers
    (:func:`repo_slug`/:func:`pr_view`) never pass it; only the bundled-script callers do.
    """
    env = {
        **os.environ,
    }
    if config is None:
        env.pop(REVIEW_FOLLOWUP_CONFIG_ENV_VAR, None)
    else:
        env[REVIEW_FOLLOWUP_CONFIG_ENV_VAR] = serialize_github_config(config)
    try:
        result = subprocess.run(
            argv,
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
            env=env,
        )
    except FileNotFoundError as exc:
        return 127, "", str(exc)
    except subprocess.TimeoutExpired as exc:
        return 124, "", f"timed out after {timeout}s: {exc}"
    return result.returncode, result.stdout, result.stderr


# --------------------------------------------------------------------------- #
# Read-only helpers
# --------------------------------------------------------------------------- #


def repo_slug(repo: Path) -> str | None:
    """``owner/name`` for the repository, or ``None`` when ``gh`` fails."""
    code, out, _ = _run(
        [GH, "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"], repo
    )
    return out.strip() if code == 0 and out.strip() else None


def pr_view(repo: Path, pr: int) -> dict | None:
    """Structured PR metadata via ``gh pr view`` (read-only)."""
    code, out, _ = _run([GH, "pr", "view", str(pr), "--json", _PR_FIELDS], repo)
    if code != 0:
        return None
    try:
        payload = json.loads(out)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


# --------------------------------------------------------------------------- #
# Bundled scripts
# --------------------------------------------------------------------------- #


def script_path(aidt: Path, name: str) -> Path:
    return aidt.joinpath(*SCRIPT_DIR, name)


def build_publish_argv(
    script: Path, pr: int | None, manifest: Path, *, dry_run: bool = False
) -> list[str]:
    argv = [sys.executable, str(script)]
    if pr is not None:
        argv += ["--pr", str(pr)]
    argv += ["--input", str(manifest)]
    if dry_run:
        argv.append("--dry-run")
    return argv


def build_followup_argv(
    script: Path, command: str, pr: int | None, **flags: str | bool | None
) -> list[str]:
    """Build argv for ``review_followup.py <command>`` (used by ``aidw fix``)."""
    argv = [sys.executable, str(script), command]
    if pr is not None:
        argv += ["--pr", str(pr)]
    for name, value in flags.items():
        flag = "--" + name.replace("_", "-")
        if isinstance(value, bool):
            if value:
                argv.append(flag)
        elif value is not None:
            argv += [flag, str(value)]
    return argv


def run_script(
    argv: list[str],
    repo: Path,
    timeout: int = 600,
    *,
    config: ResolvedConfig | None = None,
) -> ScriptResult:
    code, out, err = _run(argv, repo, timeout, config=config)
    return ScriptResult(argv=argv, exit_code=code, stdout=out, stderr=err)


def select_followups(
    aidt: Path,
    repo: Path,
    pr: int,
    timeout: int = DEFAULT_TIMEOUT,
    *,
    config: ResolvedConfig | None = None,
    limit: int | None = None,
) -> ScriptResult:
    """Read-only ``review_followup.py select`` for the PR's next approved child.

    Exit code ``3`` means there is no available child; the stdout still carries JSON
    (``selected: null`` plus the skipped reasons). ``config`` carries the resolved
    ``github.markers``/``github.labels`` so the search uses the same parent marker the
    publisher writes (E6.1); ``None`` means "do not set the handoff" (toolkit defaults).

    ``limit`` is the batch width (05-B1.1, docs/specs/04-workflows.md §8.4): it becomes ``--limit <n>``, which
    makes ``selected`` a JSON **array** of up to ``n`` children. ``None`` omits the flag
    entirely, so the script keeps its single-object contract — the shape keys on the flag,
    never on the value. ``aidw fix``'s loop and its dry-run preview always pass a limit; the
    approval round never does, because its summary reads one child.
    """
    script = script_path(aidt, FOLLOWUP_SCRIPT)
    argv = build_followup_argv(script, "select", pr, limit=limit)
    return run_script(argv, repo, timeout, config=config)


def verify_approvals(
    aidt: Path,
    repo: Path,
    pr: int,
    timeout: int = DEFAULT_TIMEOUT,
    *,
    config: ResolvedConfig | None = None,
) -> str | None:
    """Read-only postcondition for the approve stage: every open child is approved.

    A zero exit from the approver agent is not evidence that the GitHub writes
    happened — it can stop and report a problem in its final message and still exit 0
    (docs/specs/05-run-state.md §10). This re-reads the state through ``approve --dry-run``, which performs
    no writes, and reports an error when any open child would still be changed.

    Returns ``None`` when the postcondition holds, otherwise a human-readable error.
    """
    script = script_path(aidt, FOLLOWUP_SCRIPT)
    argv = build_followup_argv(script, "approve", pr, dry_run=True)
    result = run_script(argv, repo, timeout, config=config)
    if result.exit_code != 0:
        detail = (result.stderr or result.stdout).strip()[:300]
        return (
            f"could not read approval state (approve --dry-run exit "
            f"{result.exit_code}): {detail}"
        )
    payload = parse_json_output(result.stdout)
    if payload is None:
        return "approve --dry-run returned unparseable output"
    pending = [
        child
        for child in payload.get("children") or []
        if child.get("action") == "would-approve"
    ]
    if pending:
        numbers = ", ".join(f"#{child.get('number')}" for child in pending)
        return f"open children still awaiting approval: {numbers}"
    return None


def verify_published(
    aidt: Path,
    repo: Path,
    pr: int,
    manifest: Path,
    timeout: int = DEFAULT_TIMEOUT,
    *,
    config: ResolvedConfig | None = None,
) -> str | None:
    """Read-only postcondition for the publisher stage: the parent issue now exists.

    A zero exit from the publisher agent is not evidence that the GitHub writes happened
    — it can stop, report a blocker in its final message and still exit 0 (docs/specs/05-run-state.md §10),
    which is exactly how a review that created nothing was recorded as
    ``followups_published`` and then failed ``aidw fix``'s approval stage one workflow
    later. This re-runs the publisher with ``--dry-run`` (no writes) and requires it to
    *find* the parent instead of creating one.

    Returns ``None`` when the postcondition holds, otherwise a human-readable error.
    """
    script = script_path(aidt, PUBLISH_SCRIPT)
    argv = build_publish_argv(script, pr, manifest, dry_run=True)
    result = run_script(argv, repo, timeout, config=config)
    if result.exit_code != 0:
        detail = (result.stderr or result.stdout).strip()[:300]
        return (
            f"could not read publication state (publish --dry-run exit "
            f"{result.exit_code}): {detail}"
        )
    match = _DRY_RUN_PARENT.search(result.stdout)
    if match is None:
        return "publish --dry-run did not report a parent issue"
    if match.group(1).strip() == "create":
        return (
            "no review-follow-up parent issue exists for this PR: the publisher stage "
            "reported success without publishing the findings"
        )
    return None


def parse_json_output(stdout: str) -> dict | None:
    """Parse the JSON that ``review_followup.py`` emits on stdout."""
    try:
        payload = json.loads(stdout)
    except (json.JSONDecodeError, TypeError):
        return None
    return payload if isinstance(payload, dict) else None


def _issue_ref(url: str) -> dict[str, object]:
    number = _URL_NUMBER.search(url)
    return {"url": url, "number": int(number.group(1)) if number else None}


def parse_publish_output(stdout: str) -> dict[str, object]:
    """Extract the parent/child issue references from the publisher's output.

    The publisher prints human-readable lines (``Parent issue: <url>``,
    ``20261208T105852Z-pr-276-fix:iter2:F3: created #12 <url>``); this turns them back into
    structured references so the run state can record what was created. ``child_issues`` is
    keyed by the **scoped** finding id the publisher composed
    (docs/specs/04-workflows.md §8.4, docs/specs/08-decisions.md §17 Z99), so two reviews' ``F1``
    are two entries and a re-review's children are addressable beside an earlier review's.
    """
    result: dict[str, object] = {"parent_issue": None, "child_issues": {}, "summary_comment": None}
    parent = _PARENT_LINE.search(stdout) or _PARENT_ANY_LINE.search(stdout)
    if parent:
        result["parent_issue"] = _issue_ref(parent.group(1))
    summary = _SUMMARY_LINE.search(stdout) or _SUMMARY_ANY_LINE.search(stdout)
    if summary:
        result["summary_comment"] = _issue_ref(summary.group(1))
    children: dict[str, dict[str, object]] = {}
    for match in _CHILD_LINE.finditer(stdout):
        finding_id, action, number, url = match.groups()
        children[finding_id] = {**_issue_ref(url), "action": action, "number": int(number)}
    result["child_issues"] = children
    return result


#: The publisher's machine-readable record, written when ``AIDW_PUBLISH_REPORT`` names the run
#: directory's ``artifacts/`` (Z101). One suffix, derived from the manifest's own stem, so a
#: run's review publish and its loop iterations never overwrite each other.
PUBLISH_REPORT_SUFFIX = ".report.json"


def publish_report_path(directory: Path, manifest: Path) -> Path:
    """The report the publisher was asked to write for ``manifest``, beside the manifest."""
    return directory / f"{manifest.stem}{PUBLISH_REPORT_SUFFIX}"


def read_publish_report(path: Path) -> dict[str, object] | None:
    """Read a publish report, or answer ``None`` when it is absent or unusable.

    Only the three keys :func:`parse_publish_output` also returns are read, so the report and the
    text fallback are interchangeable for the run state. A file that is missing, unparseable,
    not a document, or missing ``parent_issue`` is answered with ``None`` rather than an error:
    the publication has already happened and been verified by then, and the caller's job is to
    record it as well as it can, never to fail a completed publish over its audit trail.
    """
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(document, dict):
        return None
    if not isinstance(document.get("parent_issue"), dict):
        return None
    children = document.get("child_issues")
    summary = document.get("summary_comment")
    return {
        "parent_issue": document["parent_issue"],
        "child_issues": children if isinstance(children, dict) else {},
        "summary_comment": summary if isinstance(summary, dict) else None,
    }


def published_issues(
    directory: Path, manifest: Path, transcript: str
) -> dict[str, object]:
    """What a publish wrote: its own report when present, else the agent's final message.

    The order is the point (Z101). The report is written by the component that performed the
    writes, so it cannot be defeated by how the agent chose to present its summary — a Markdown
    table, a bold label, a paraphrase, or an omission. ``transcript`` is the fallback for a
    publisher run out of an older checkout, which reports nothing and writes no report
    (Z100(e)); it is also what a broken report degrades to, rather than a red stage over an
    audit file.
    """
    report = read_publish_report(publish_report_path(directory, manifest))
    if report is not None:
        return report
    return parse_publish_output(transcript)
