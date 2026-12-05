"""Shared helpers and constants for the split fix-workflow test modules.

06-M1.3 (docs/specs/07-quality.md §15, Z23(c)) relocated these out of the monolithic
``tests/test_fix_workflow.py`` once instead of copying them per area: they are plain
functions and classes imported by name — not pytest fixtures (this file defines none),
because they take per-test runtime arguments (``tmp_path``, ``monkeypatch``) and
converting them to fixtures would rewrite every test signature. They are deliberately
not in ``conftest.py``: two ``conftest`` modules are collected under one top-level name,
so the test modules import them from this uniquely named module instead.

This harness is **not** merged with ``tests/implement_workflow_harness.py``: the two
workflows are independent (06-M1.3's roadmap Notes) and their lookalike helpers differ
in body (``_init_repo``, ``_roots``, ``_patch``).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from aidw import git, github
from aidw.config import WARNING, AgentConfig, Issue, SystemPrompt
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.workflows import preflight as preflight_workflow
from aidw.state import (
    FAILED,
    SUCCEEDED,
    StageRecord,
    run_dir,
)
from aidw.workflows import fix as fix_workflow


APPROVE_REVIEW = "No findings.\n\n## Verdict\n\n**Approve** — fixed.\n"


FINDINGS_REVIEW = """\
Priority: Should fix
Confidence: 4
What I found: The fix does not cover the empty case.
Why it matters: Callers still crash on an empty list.
Trigger and effect: Empty input raises.
Where: src/list.ts:1
Suggested fix: Guard the empty case.

## Verdict

**Request changes**
"""


def _git_run(directory: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=directory,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _init_repo(path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    (path / "aidt").mkdir()


def _make_bare_with_control(tmp_path: Path) -> tuple[Path, Path]:
    """Bare repo plus the ``main`` control worktree (the §3.2 bootstrap layout)."""
    seed = tmp_path / "seed"
    seed.mkdir()
    _git_run(seed, "init", "-q", "-b", "main")
    (seed / "f.txt").write_text("x\n", encoding="utf-8")
    _git_run(seed, "add", ".")
    _git_run(seed, "commit", "-qm", "init")
    bare = tmp_path / "bare.git"
    _git_run(tmp_path, "clone", "--bare", "-q", str(seed), str(bare))
    control = tmp_path / "main"
    _git_run(bare, "worktree", "add", "-q", str(control), "main")
    return bare, control


def _control_only(tmp_path: Path) -> Path:
    """Control root with **no** PR-head worktree (the missing-worktree layout, E2.6)."""
    _bare, control = _make_bare_with_control(tmp_path)
    return control


def _fix_layout(tmp_path: Path, branch: str = "03-E4.1") -> tuple[Path, Path]:
    """Control root plus the PR-head worktree created with real git (E2.6)."""
    _bare, control = _make_bare_with_control(tmp_path)
    worktree = git.add_worktree(control, branch)
    assert worktree is not None
    return control, worktree


def _roots(repo: Path) -> dict:
    target = TargetRepo.resolve(repo)
    return {
        "repo": target,
        "aidt": ToolkitPaths.resolve(),
        "workspace": WorkspacePaths.resolve(
            target, state_dir_override=repo.parent / f"{repo.name}-state"
        ),
    }


def _runs_root(repo: Path) -> Path:
    return _roots(repo)["workspace"].state_root / "runs"


def _child(number: int, title: str = "Fix the loop") -> dict:
    return {"number": number, "title": title, "priority": "must-fix"}


def _select_ok(number: int = 101, title: str = "Fix the loop") -> github.ScriptResult:
    """A batch payload (05-B1.1: ``selected`` is an array); the fake narrows it per call."""
    payload = {
        "selected": [_child(number, title)],
        "childrenInspected": 1,
        "totalChildren": 1,
        "skipped": [],
    }
    return github.ScriptResult([], 0, json.dumps(payload), "")


def _select_batch(
    numbers: tuple[int, ...] = (101, 102, 103), *, title: str = "Fix the loop"
) -> github.ScriptResult:
    """A batch-shaped ``select --limit`` payload (05-B1.1): ``selected`` is an array."""
    payload = {
        "selected": [_child(number, f"{title} #{number}") for number in numbers],
        "childrenInspected": len(numbers),
        "totalChildren": len(numbers),
        "skipped": [],
    }
    return github.ScriptResult([], 0, json.dumps(payload), "")


def _select_none() -> github.ScriptResult:
    payload = {
        "selected": [],
        "childrenInspected": 1,
        "totalChildren": 1,
        "skipped": [{"number": 101, "reason": "STATUS_FIXED", "title": "Fix the loop"}],
    }
    return github.ScriptResult([], github.EXIT_NONE_AVAILABLE, json.dumps(payload), "")


def _shape_selection(
    result: github.ScriptResult, limit: int | None
) -> github.ScriptResult:
    """Model ``select``'s **flag-keyed** shape (05-B1.1, docs/specs/04-workflows.md §8.4).

    ``--limit`` passed → ``selected`` is an array of up to ``limit`` children, exit 0 (3 when
    empty); absent → today's single object and the fixture's own exit code. Every ``fix``
    loop and dry-run call passes a limit, so a fixture written as a batch exercises the real
    array contract, while the approval round (which never passes one) keeps its object read.
    """
    payload = json.loads(result.stdout) if result.stdout else {}
    if not isinstance(payload, dict):  # pragma: no cover - every fixture is a payload
        return result
    selected = payload.get("selected")
    if limit is None:
        if isinstance(selected, list):
            payload["selected"] = selected[0] if selected else None
        return github.ScriptResult(
            result.argv, result.exit_code, json.dumps(payload), result.stderr
        )
    batch = [selected] if isinstance(selected, dict) else list(selected or [])
    batch = batch[:limit]
    payload["selected"] = batch
    payload["childrenInspected"] = len(payload.get("skipped") or []) + len(batch)
    return github.ScriptResult(
        result.argv,
        github.EXIT_OK if batch else github.EXIT_NONE_AVAILABLE,
        json.dumps(payload),
        result.stderr,
    )


def _select_seq(items: list[github.ScriptResult]):
    """The fake ``select``; records the ``limit`` each call was made with (05-B1.1)."""
    queue = list(items)

    def _next(aidt, repo, pr, timeout=github.DEFAULT_TIMEOUT, *, limit=None, **_kwargs):
        _next.calls.append(limit)
        result = queue.pop(0) if queue else _select_none()
        return _shape_selection(result, limit)

    _next.calls = []
    return _next


class _FakeStages:
    """The fake ``run_stage``: writes each stage's ``.out.txt`` and a succeeded record.

    ``failing`` names the stages that must come back ``failed`` (H3.3's red ``iter{N}-test``
    case), so the workflow's own stop path runs exactly as a real red stage's would.

    Since 05-P1.1 the fake also models the two writes the workflow *verifies*: an ``F1``
    stage leaves a real edit in the PR-head worktree (a real fixer edits the repo, so an
    untouched tree would be D3's fourth case, and the commit case would have nothing to
    commit), and ``F5 commit-and-push`` performs a real ``git add -A`` + ``git commit`` plus
    a real ``git update-ref`` for the remote-tracking ref a successful ``git push`` moves — no
    network, no fake git. ``push=False``, ``commit=False``, ``leave_dirty=True`` and
    ``discard=True`` model the failure modes without inventing a signal the workflow does
    not read.

    Since 05-P1.2 it also models the **deferred close**, which is *not* an agent stage: the
    workflow runs the bundled ``review_followup.py close`` itself, so :meth:`close_script` is
    installed as the fake ``github.run_script``. ``F1`` writes one closing comment body per
    batch issue into the ``{closing_bodies}`` directory it was given, ``events`` records the
    push and the close in one timeline (so a test can prove the order), and ``issues`` is the
    fake GitHub state the close flips — ``OPEN`` when the push happened, ``CLOSED`` only
    afterwards.
    """

    def __init__(
        self,
        review_text: str = APPROVE_REVIEW,
        *,
        failing: tuple[str, ...] = (),
        push: bool = True,
        commit: bool = True,
        leave_dirty: bool = False,
        discard: bool = False,
        write_closing_body: bool = True,
        close_exit_code: int = 0,
        issues: dict[int, str] | None = None,
        batch: tuple[int, ...] = (101,),
    ) -> None:
        self.names: list[str] = []
        self.specs: list = []
        self.repo_roots: list[Path] = []
        self.review_text = review_text
        self.failing = failing
        self.push = push
        self.commit = commit
        self.leave_dirty = leave_dirty
        self.discard = discard
        self.write_closing_body = write_closing_body
        self.close_exit_code = close_exit_code
        self.issues: dict[int, str] = dict(issues or {})
        #: The issue numbers the fake fixer is told to fix in each iteration, so it can write
        #: one closing body per child (05-B1.1). A batch test sets the batch it selects.
        self.batch = tuple(batch)
        #: One ordered timeline of what the run did: ``("stage", name)``, ``("push", state)``
        #: and ``("close", issue)``. The state snapshot at push time is *copied*, so the
        #: assertion "the issue was still OPEN before the push" cannot pass by accident.
        self.events: list[tuple[str, object]] = []
        #: Every ``close`` call the workflow made, in order.
        self.closes: list[dict] = []

    @staticmethod
    def _apply_fix_edit(spec, repo_root: Path) -> None:
        """Play the fixer's part: leave an uncommitted edit in the PR-head worktree."""
        path = repo_root / "fix-edits" / f"{spec.name}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixed", encoding="utf-8")

    def _write_closing_body(self, spec) -> None:
        """Play the fixer's other part: one body per batch issue in ``{closing_bodies}``.

        Since 05-B1.1 ``$2`` is the iteration's directory and the fixer names each file after
        its issue, which is the path the deferred close passes back as ``--body-file``.
        """
        if not self.write_closing_body or len(spec.variables) < 2:
            return
        directory = Path(spec.variables[1])
        directory.mkdir(parents=True, exist_ok=True)
        for number in self.batch:
            (directory / f"closing-body-{number}.md").write_text(
                f"Implemented #{number} on the current PR branch.\n", encoding="utf-8"
            )

    def close_script(self, argv: list[str], repo_root: Path) -> github.ScriptResult:
        """Model ``review_followup.py close`` as the workflow invokes it (P1.2 req 2/3).

        The one guard modelled here is the body check, because it is what the workflow
        depends on: a missing or empty ``--body-file`` must fail the close before any close
        action. The real script's label/state guards and its ``EXIT_VERIFY_FAILED`` are
        covered by ``prompts/scripts/review-followup/tests``.
        """
        command = argv[2]
        issue = int(argv[argv.index("--issue") + 1])
        body_file = (
            argv[argv.index("--body-file") + 1] if "--body-file" in argv else ""
        )
        self.closes.append(
            {
                "command": command,
                "issue": issue,
                "body_file": body_file,
                "argv": list(argv),
                "repo_root": repo_root,
            }
        )
        self.events.append(("close", issue))
        if self.close_exit_code:
            return github.ScriptResult(
                list(argv), self.close_exit_code, "", "error: close refused"
            )
        path = Path(body_file) if body_file else None
        if path is None or not path.is_file() or not path.read_text(encoding="utf-8").strip():
            return github.ScriptResult(
                list(argv),
                github.EXIT_ERROR,
                "",
                f"error: --body-file not usable: {body_file or '(missing)'}",
            )
        self.issues[issue] = "CLOSED"
        return github.ScriptResult(list(argv), github.EXIT_OK, "{}", "")

    def _apply_commit(self, repo_root: Path) -> None:
        """Play ``F5``'s part: commit the change set and move ``origin/<branch>`` to it."""
        if self.discard:
            # The PR #158 review finding's failure mode: the change set is stashed away
            # instead of committed, so `HEAD`, `origin/<branch>` and a clean tree all still
            # describe the *pre-existing* SHAs and only a HEAD-movement proof can tell.
            _git_run(repo_root, "stash", "push", "--include-untracked", "--quiet")
            branch = git.current_branch(repo_root)
            _git_run(repo_root, "update-ref", f"refs/remotes/origin/{branch}", "HEAD")
            return
        if self.commit:
            _git_run(repo_root, "add", "-A")
            _git_run(repo_root, "commit", "-qm", "fix: land the accumulated change set")
        if self.push:
            branch = git.current_branch(repo_root)
            _git_run(repo_root, "update-ref", f"refs/remotes/origin/{branch}", "HEAD")
            # The snapshot the deferred close is ordered against (P1.2 req 1/req 3): every
            # recorded issue is still open at the moment the push landed.
            self.events.append(("push", dict(self.issues)))
        if self.leave_dirty:
            (repo_root / "left-behind.txt").write_text("dirty", encoding="utf-8")

    @staticmethod
    def _apply_tick(spec) -> None:
        """Play the recorder agent's part: flip the checkbox ``I7``'s variables name.

        The workflow re-reads the file and requires exactly the target line to flip, so a
        fake stage that wrote nothing would (correctly) fail the postcondition.
        """
        roadmap_file = Path(spec.variables[0])
        lines = roadmap_file.read_text(encoding="utf-8").splitlines(keepends=True)
        for index, line in enumerate(lines):
            if f"**{spec.variables[1]}." in line and "- [ ]" in line:
                lines[index] = line.replace("- [ ]", "- [x]", 1)
                break
        roadmap_file.write_text("".join(lines), encoding="utf-8")

    def __call__(self, spec, **kwargs):
        self.names.append(spec.name)
        self.specs.append(spec)
        self.repo_roots.append(kwargs["repo_root"])
        self.events.append(("stage", spec.name))
        if not kwargs.get("dry_run"):
            if spec.name == "update-roadmap":
                self._apply_tick(spec)
            elif spec.name == "commit-and-push" and spec.name not in self.failing:
                self._apply_commit(kwargs["repo_root"])
            elif spec.name.endswith("fix-next-review-followup"):
                self._apply_fix_edit(spec, kwargs["repo_root"])
                self._write_closing_body(spec)
        if kwargs.get("dry_run"):
            return StageRecord(
                name=spec.name,
                agent=spec.agent_id,
                model="test/model",
                status=SUCCEEDED,
            )
        directory = run_dir(kwargs["runs_root"], kwargs["state"].run_id)
        stages = directory / "stages"
        stages.mkdir(parents=True, exist_ok=True)
        out = stages / f"{spec.name}.out.txt"
        out.write_text(
            self.review_text if spec.name.endswith("code-review") else "ok\n",
            encoding="utf-8",
        )
        failed = spec.name in self.failing
        record = StageRecord(
            name=spec.name,
            agent=spec.agent_id,
            model="test/model",
            status=FAILED if failed else SUCCEEDED,
            error="the re-test failed" if failed else None,
            # The empty code-review case below models H1.1's double-truncation result.
            stop_reason="length" if spec.name.endswith("code-review") and not self.review_text else None,
            attempts=2 if spec.name.endswith("code-review") and not self.review_text else None,
            artifacts={"out": str(out)},
        )
        kwargs["state"].record_stage(record)
        return record


def _patch_load_all(monkeypatch, fake) -> None:
    """Install a fake ``load_all`` for both trees ``fix`` loads agents from.

    Since 06-M1.4 the control-root rung lives in ``aidw.workflows.preflight``, while the
    PR-head worktree reload stays in the workflow: a fake that must answer both (the
    usual case, so ``calls`` records ``[control, worktree]`` in order) is installed on
    both modules. A test that only exercises the worktree reload can patch one.
    """
    for module in (preflight_workflow, fix_workflow):
        monkeypatch.setattr(module, "load_all", fake)


def _patch(monkeypatch, *, branch="03-E4.1", select_impl=None, view=None, gh=True):
    # The real agent dict's shape matters since H3.3: a skipped post-loop stage is recorded
    # through `record_skipped`, which resolves the `recorder` agent's qualified model.
    _patch_load_all(monkeypatch, lambda aidt, repo, **_kwargs: (_AGENTS, []))
    monkeypatch.setattr(github, "gh_available", lambda: gh)
    monkeypatch.setattr(
        github,
        "pr_view",
        lambda repo, pr: view
        if view is not None
        else {"number": pr, "url": f"https://github.com/o/r/pull/{pr}",
              "baseRefName": "main", "headRefName": branch},
    )
    monkeypatch.setattr(github, "select_followups", select_impl or _select_seq([]))

    def _run_script(argv, repo, timeout=600, *, config=None):
        """Route the bundled ``close`` call to the fake stage object (05-P1.2).

        ``_patch`` runs before a test constructs its ``_FakeStages``, so this resolves the
        fake lazily from the ``run_stage`` seam the test installs — one object then owns the
        whole timeline (stage, push, close). Without it the workflow would spawn the real
        script, which is neither network-free nor what these tests are proving.
        """
        close = getattr(fix_workflow.run_stage, "close_script", None)
        if close is None:  # pragma: no cover - every close test installs a fake
            return github.ScriptResult(list(argv), github.EXIT_OK, "{}", "")
        return close(list(argv), repo)

    monkeypatch.setattr(github, "run_script", _run_script)


def _independence_warning() -> Issue:
    # ``check_independence`` emits this from inside ``load_all`` for every root alike:
    # the models come from the toolkit agent configs, not the repo (issue #58).
    return Issue(
        WARNING,
        "code-reviewer",
        "model matches `implementer` (test/model); "
        "the workflow requires reviewer != author",
    )


def _gates(repo: Path):
    from aidw import state as state_mod

    run = state_mod.list_runs(_runs_root(repo))[-1]
    return run.gates


# --------------------------------------------------------------------------- #
# One run per worktree (E2.7, EXTRACTION.md §3.2/§3.10)
# --------------------------------------------------------------------------- #


def _two_pr_head_worktrees(
    tmp_path: Path,
) -> tuple[Path, Path, Path, dict[int, str]]:
    """Control root plus two PR-head worktrees, and a pr -> head-branch map."""
    _bare, control = _make_bare_with_control(tmp_path)
    first = git.add_worktree(control, "03-E4.1")
    second = git.add_worktree(control, "03-E4.2")
    assert first is not None and second is not None
    return control, first, second, {7: "03-E4.1", 8: "03-E4.2"}


# --------------------------------------------------------------------------- #
# repo-added stages in a name-keyed workflow (E4.5b req 2/req 5)
# --------------------------------------------------------------------------- #

#: The declared `prompt:` of a repo-added fix stage, relative to the target root.
REPO_ADDED_PROMPT = "aidw/prompts/repo-added.md"


#: A1, the post-loop I7 and F5 (a declared `fix` list must carry every core id — H3.3
#: req 2, 05-P1.1 req 1) and a repo-added one, which `fix`'s name-keyed consumer never runs:
#: E4.5b's non-goal, warned about rather than silently dropped.
_CONFIG_WITH_REPO_ADDED = (
    "schema_version: 1\n"
    "workflows:\n"
    "  fix:\n"
    "    stages:\n"
    "      - id: A1\n"
    "      - id: I7\n"
    "      - id: F5\n"
    "      - id: repo-added-review\n"
    "        agent: code-reviewer\n"
    "        prompt: aidw/prompts/repo-added.md\n"
)


def _agent(agent_id: str, model: str) -> AgentConfig:
    """A minimal agent config for the faked ``load_all`` — an id, a provider, a model.

    Every stage id ``fix`` can reach is present, including the shared tick's ``recorder``:
    :func:`aidw.runner.record_skipped` resolves the agent it *would* have run so the skip
    names its model, and a missing id there is a ``ValueError`` by design (H3.2 req 4).
    """
    return AgentConfig(
        id=agent_id,
        description="",
        provider="test",
        model=model,
        thinking="off",
        system_prompt=SystemPrompt(),
        agents_md=None,
        agents_md_content=None,
        tools=[],
        skills=[],
        extensions=[],
        prompt_templates=[],
        mcp_config=None,
        cwd=Path("/"),
        env={},
        session="fresh",
        timeout_seconds=60,
        max_cost_usd=None,
        output="text",
        no_context_files=False,
        source_path=Path("/agents") / f"{agent_id}.yaml",
    )


#: Stand-in agent configs: `load_all` is faked, so only the ids and models matter — a
#: repo-added stage's declared `agent` is *existence*-checked against this dict (E4.5b
#: req 4), and the reviewer-rotation check sees distinct models (so it adds no warning).
_AGENTS = {
    agent_id: _agent(agent_id, f"{agent_id}-model")
    for agent_id in (
        "review-approver",
        "fixer",
        "tester",
        "code-reviewer",
        "recorder",
        "pr-publisher",
    )
}


def _write_repo_added_prompt(*roots: Path) -> None:
    """Write the repo-added stage's prompt into each root.

    The preflight resolves it against the **control** root (the tree under check) and the
    plan against the located PR-head **worktree**, so a real-run test needs it in both —
    exactly as a committed repo prompt file is.
    """
    for root in roots:
        path = root / REPO_ADDED_PROMPT
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# repo-added stage\n", encoding="utf-8")


def _write_stages_config(control: Path, text: str) -> None:
    config = control / "aidw" / "config.yaml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(text, encoding="utf-8")


# --------------------------------------------------------------------------- #
# The post-loop roadmap tick (H3.3, docs/specs/04-workflows.md §8.4)
# --------------------------------------------------------------------------- #

#: The roadmap file the default config's ``paths.roadmap_dir``/``paths.roadmap_glob`` read
#: (``docs/tasks`` / ``[0-9]* - *.md``), relative to the PR-head worktree.
ROADMAP_REL = "docs/tasks/03 - Stage resilience.md"


def _roadmap_text(*, task: str = "H3.3", phase: str = "03", done: bool = False) -> str:
    """One phase file holding a single roadmap entry (H3.1's format, docs/specs/05-run-state.md §11)."""
    box = "x" if done else " "
    return (
        f"# Phase {phase}: Stage resilience\n\n"
        "## Epic H3: Ticks\n\n"
        f"- [{box}] **{task}. Give `fix` the same tick** a task description.\n"
        "  - Done when: the box is ticked.\n"
    )


def _write_roadmap(root: Path, text: str | None = None) -> Path:
    """Write the roadmap into ``root`` (the PR-head worktree) and return its path."""
    path = root / ROADMAP_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_roadmap_text() if text is None else text, encoding="utf-8")
    return path


def _state_of(control: Path):
    """The newest recorded run of the layout under ``control``."""
    return fix_workflow.list_runs(_runs_root(control))[-1]


def _tick_records(state) -> list[StageRecord]:
    return [record for record in state.stages if record.name == "update-roadmap"]


def _converging_select():
    """One approved fix, then ``EXIT_NONE_AVAILABLE``: the loop's converged exit.

    Three payloads, because the entry approval round reads ``select`` too (its gate
    summary): the approval's, the iteration's, then the empty one that ends the loop.
    """
    return _select_seq([_select_ok(), _select_ok(), _select_none()])


# --------------------------------------------------------------------------- #
# The post-loop commit-and-push stage (05-P1.1, docs/specs/04-workflows.md §8.4, docs/specs/06-configuration.md §13, docs/specs/08-decisions.md §17 Z9)
# --------------------------------------------------------------------------- #

#: ``state.pr`` key the skip writes (decision D7).
PR_HEAD_SHA = "head_sha"


def _commit_records(state) -> list[StageRecord]:
    return [record for record in state.stages if record.name == "commit-and-push"]


def _head(worktree: Path) -> str:
    return _git_run(worktree, "rev-parse", "HEAD").stdout.strip()


def _committed_paths(worktree: Path) -> set[str]:
    """The paths the branch's ``HEAD`` commit added or changed."""
    listing = _git_run(
        worktree, "show", "--name-only", "--pretty=format:", "HEAD"
    ).stdout
    return {line.strip() for line in listing.splitlines() if line.strip()}


# --------------------------------------------------------------------------- #
# The deferred close (05-P1.2, docs/specs/04-workflows.md §8.4, docs/specs/08-decisions.md §17 Z9's close-after-push half)
# --------------------------------------------------------------------------- #

#: Pinned seed and run count for the property run below (AGENTS.md "Tests": pytest only, no
#: ``hypothesis``, so a reproducible sample is the generator and there is no shrinking).


def _closing_bodies(control: Path) -> list[Path]:
    """Every closing-body file this run's iterations wrote, in path order (05-B1.1)."""
    directory = _runs_root(control) / _state_of(control).run_id
    return sorted((directory / "artifacts").glob("iter*/closing-body-*.md"))


# --------------------------------------------------------------------------- #
# D3's rule as a pure unit: the table, its reasons, and its determinism
# --------------------------------------------------------------------------- #

#: Pinned seed and run count for the property run below (AGENTS.md "Tests": pytest only, no
#: ``hypothesis``, so a reproducible sample is the generator and there is no shrinking).
COMMIT_PROPERTY_SEED = 4407


COMMIT_PROPERTY_RUNS = 60


# --------------------------------------------------------------------------- #
# The pure helpers: fix's green rule, the branch reversal, the test-stage shape
# --------------------------------------------------------------------------- #


def _record(name: str, status: str = SUCCEEDED) -> StageRecord:
    return StageRecord(name=name, agent="tester", model="test/model", status=status)


#: Pinned seed and run count for the property run below (AGENTS.md "Tests": pytest only, no
#: ``hypothesis``, so a reproducible sample is the generator and there is no shrinking).
REVERSAL_PROPERTY_SEED = 4331


REVERSAL_PROPERTY_RUNS = 60


#: Patterns the sample draws from: the §3.4 default, a different literal, a different
#: field order, a different separator, and a trailing literal.
REVERSAL_PATTERNS = (
    "{phase}-{task}",
    "{task}-on-{phase}",
    "{phase}/{task}",
    "task-{task}-phase-{phase}",
    "{phase}-{task}-done",
)


#: Ids the sample draws from, including ones containing the default separator.
REVERSAL_PHASES = ("03", "3.1", "00")


REVERSAL_TASKS = ("H3.3", "E4.1", "H3-3", "X", "H3.3.1")


# --------------------------------------------------------------------------- #
# The bounded batch (05-B1.1, docs/specs/04-workflows.md §8.4)
# --------------------------------------------------------------------------- #

#: Pinned seed and run count for the batch property run below (AGENTS.md "Tests": pytest
#: only, so a reproducible sample is the generator and there is no shrinking).
BATCH_PROPERTY_SEED = 20261120


BATCH_PROPERTY_RUNS = 3


def _batch_run(
    tmp_path: Path, monkeypatch, numbers: tuple[int, ...], **kwargs
) -> tuple[int, "_FakeStages", Path]:
    """Run one converging ``fix`` whose single iteration selects ``numbers``."""
    control, _worktree = _fix_layout(tmp_path)
    select_impl = _select_seq(
        [_select_batch(numbers), _select_batch(numbers), _select_none()]
    )
    _patch(monkeypatch, select_impl=select_impl)
    stages = _FakeStages(
        issues={number: "OPEN" for number in numbers}, batch=numbers, **kwargs
    )
    monkeypatch.setattr(fix_workflow, "run_stage", stages)
    code = fix_workflow.run(pr=7, **_roots(control), approve_all=True, fix_batch=len(numbers))
    stages.select_calls = select_impl.calls  # type: ignore[attr-defined]
    return code, stages, control
