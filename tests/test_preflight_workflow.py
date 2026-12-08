"""``aidw preflight`` — the sixth workflow's executable specification (07-C8.4, §8.8).

What this module proves, one behaviour path per case:

- the shared ladder is **reused**, not copied: a broken config and an invalid declared stage
  list refuse exactly as they do for the five, through ``aidw.workflows.ladder.run_preflight``;
- the base-branch fetch is the **one** shared ``citations._verify_base_branch``, so ``preflight``
  and ``prompt`` cannot spell a stale base differently;
- the branch/worktree lifecycle: a fresh run creates ``<branch>-preflight``, a second run
  reuses a clean one, and a dirty one or a leftover branch refuses exit 4 printing §8.1's two
  recovery commands;
- the stage's write set: the fake ``execute``/``run_stage`` captures the argv-shaped spec, and
  afterwards only the report exists in the worktree;
- the commit set: the report, the roadmap phase file and the cited spec files in one commit; an
  unrelated dirty path is refused exit 3; a report citing a spec outside the enumeration is a
  report defect;
- the PR: exactly one ``gh pr create`` naming the derived head and base, never a merge, and a
  ``gh`` failure fails the run with the commit already made;
- ``--resume``: a counted fake proves zero Pi invocations, a ``READY`` report publishes, a
  non-``READY`` one leaves the worktree dirty and the run ``blocked`` at 3, and a ``READY``
  report whose ``## Decision`` answers miss/duplicate/misreference/malform a decision is refused
  — while the **initial** run commits an agent-written ``READY`` report with no answers check;
- the prompt home and chain surface: no ``.pi/`` reference under ``prompts/``, the diagnostic is
  gone, ``REQUIRED_PROMPTS`` names ``preflight``, the producer is re-pointed, ``workflow:
  preflight`` is refused at load naming the reason, and ``WORKFLOWS`` is five keys against
  ``DEFAULTS``' six;
- a seeded property over the ``## Decision`` answer checker (the repo's no-hypothesis policy: a
  pinned seed and a fixed run count).

No test invokes a real Pi model: ``run_stage`` is faked, and the ``gh``/push seams are recorded
fakes. Git is real, because the commit set and the worktree lifecycle are what is under test.
"""

from __future__ import annotations

import random
import subprocess
from pathlib import Path

import pytest

from aidw import git, github, state
from aidw import runner as runner_mod
from aidw.config import load_all as real_load_all
from aidw.paths import TargetRepo, ToolkitPaths, WorkspacePaths
from aidw.pi import PiResult, Usage
from aidw.state import BLOCKED, FAILED, SUCCEEDED, StageRecord
from aidw.workflows import citations, ladder
from aidw.workflows import preflight as preflight_workflow
from aidw.workflows import prompt as prompt_workflow

PHASE = "07"
EPIC = "C8"
TASK = "C8.4"
BRANCH = f"{PHASE}-{TASK}-preflight"
REPORT_REL = f"docs/implementation-results/{PHASE}-{TASK}/preflight-report.md"
ROADMAP_REL = "docs/tasks/07 - Test phase.md"
SPEC_REL = "docs/specs/04-workflows.md"

PHASE_FILE = f"""# Phase 07 — A test phase

Intro prose.

## Epic C8 — The contract

- [ ] **{TASK}. Implement the preflight workflow** (`{SPEC_REL}` §8.1)
  The headline continues here.
  - Done when: the thing exists
    and the second clause.
  - Deliverable: `aidw/workflows/preflight.py`
  - Tests: none
  - Notes: cites `{SPEC_REL}` §8.
"""

SPEC_FILE = """# Workflow specifications

## 8. Workflows

Intro prose.

### 8.1 `aidw preflight`

The rule the fragment cites.
"""

CONFIG = "schema_version: 1\n"


# --------------------------------------------------------------------------- #
# A real bare + control worktree target, so git is exercised for real
# --------------------------------------------------------------------------- #


def _git(directory: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=directory,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _repo(tmp_path: Path) -> Path:
    """A bare repo plus a ``main`` control worktree carrying the roadmap and the spec."""
    seed = tmp_path / "seed"
    seed.mkdir()
    _git(seed, "init", "-q", "-b", "main")
    (seed / "docs" / "tasks").mkdir(parents=True)
    (seed / "docs" / "specs").mkdir(parents=True)
    (seed / "docs" / "implementation-results").mkdir(parents=True)
    (seed / "docs" / "task-prompts").mkdir(parents=True)
    (seed / "aidw").mkdir()
    (seed / ROADMAP_REL).write_text(PHASE_FILE, encoding="utf-8")
    (seed / SPEC_REL).write_text(SPEC_FILE, encoding="utf-8")
    (seed / "aidw" / "config.yaml").write_text(CONFIG, encoding="utf-8")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "init")
    bare = tmp_path / "bare.git"
    _git(tmp_path, "clone", "--bare", "-q", str(seed), str(bare))
    control = tmp_path / "main"
    _git(bare, "worktree", "add", "-q", str(control), "main")
    # `main` is the base branch. The fetch/push/`gh` seams are faked by `_patch`, so no
    # network or credential is needed; git stays real for the commit set and the worktree.
    return control


def _roots(control: Path) -> dict:
    target = TargetRepo.resolve(control)
    return {
        "repo": target,
        "aidt": ToolkitPaths.resolve(),
        "workspace": WorkspacePaths.resolve(
            target, state_dir_override=control.parent / "state"
        ),
    }


def _runs(control: Path) -> list[state.RunState]:
    return state.list_runs(_roots(control)["workspace"].state_root / "runs")


def _latest(control: Path) -> state.RunState:
    return _runs(control)[-1]


# --------------------------------------------------------------------------- #
# The report fixtures
# --------------------------------------------------------------------------- #

#: The default coverage: two fragments that rebuild the block's *content* (the `Done when:`
#: label may be omitted), the second settled by the one cited spec.
DEFAULT_COVERAGE = (
    f"- entry :: the thing exists⏎\n"
    f"- cited {SPEC_REL} ::     and the second clause."
)

DECISION_BLOCK = """## Decisions

### 1. Which thing

- Options: the first thing | the second thing
- Recommended default: the first thing, because the entry names it
- Pin: `aidw/workflows/preflight.py:run`
- Costs: first — one file changes; second — two files change
"""

ANSWER_LINE = "- decision 1 :: the first thing — the entry names it"


def _report(
    verdict: str = "READY",
    *,
    decisions: bool = True,
    answers: str | None = ANSWER_LINE,
    coverage: str = DEFAULT_COVERAGE,
) -> str:
    parts = [
        f"# Preflight report — {PHASE}-{TASK}",
        "",
        f"Verdict: {verdict}",
        "",
        "## Findings",
        "",
        "- none",
        "",
        "## Not checked",
        "",
        "- nothing",
        "",
    ]
    if decisions:
        parts.append(DECISION_BLOCK)
    if answers is not None:
        parts.append("## Decision\n")
        parts.append(answers + "\n")
    parts.append("## Coverage\n")
    parts.append(coverage + "\n")
    return "\n".join(parts)


# --------------------------------------------------------------------------- #
# The seams: a fake stage, a fake `gh`, a fake push
# --------------------------------------------------------------------------- #


class _Stage:
    """A fake ``run_stage``: writes the report (and any extra files) into the worktree.

    ``calls`` is the count of real invocations; a ``--resume`` run must leave it at zero.
    ``specs`` captures the expanded :class:`~aidw.runner.StageSpec`, which is where the argv,
    the prompt variables and the stage context are observable without running Pi.
    """

    def __init__(
        self,
        report: str | None = None,
        *,
        extra: dict[str, str] | None = None,
        status: str = SUCCEEDED,
    ) -> None:
        self.report = report
        self.extra = dict(extra or {})
        self.status = status
        self.calls = 0
        self.specs: list = []

    def __call__(self, spec, **kwargs):
        self.specs.append(spec)
        if kwargs.get("dry_run"):
            return StageRecord(
                name=spec.name,
                agent=spec.agent_id,
                model="test/model",
                status=SUCCEEDED,
            )
        self.calls += 1
        root = Path(kwargs["repo_root"])
        if self.report is not None:
            destination = root / REPORT_REL
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(self.report, encoding="utf-8")
        for rel, text in self.extra.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        record = StageRecord(
            name=spec.name,
            agent=spec.agent_id,
            model="test/model",
            status=self.status,
        )
        if self.status == SUCCEEDED:
            kwargs["state"].record_stage(record)
        return record


class _Gh:
    """A fake ``gh``: ``pr create`` is recorded, ``pr view`` answers ``existing``."""

    def __init__(self) -> None:
        self.created: list[list[str]] = []
        self.existing: dict | None = None
        self.failure = False

    def run(self, argv, repo, **kwargs):
        self.created.append(list(argv))
        if argv[:3] == [github.GH, "pr", "create"]:
            if self.failure:
                return 1, "", "gh: could not create the pull request"
            return 0, "https://github.test/o/r/pull/7\n", ""
        return 0, "", ""

    def view(self, repo, pr):
        return self.existing


def _patch(
    monkeypatch,
    *,
    stage: _Stage,
    gh: _Gh | None = None,
    pushes: list[list[str]] | None = None,
) -> tuple[_Gh, list[list[str]]]:
    """Patch every seam that would touch the network, a model or the real agents."""
    gh = gh or _Gh()
    pushes = pushes if pushes is not None else []

    monkeypatch.setattr(ladder, "load_all", lambda *a, **k: ({}, []))
    monkeypatch.setattr(preflight_workflow, "load_all", lambda *a, **k: ({}, []))
    monkeypatch.setattr(preflight_workflow, "run_stage", stage)
    monkeypatch.setattr(preflight_workflow.github, "pr_view", gh.view)
    monkeypatch.setattr(preflight_workflow.github, "_run", gh.run)

    # The base branch is current unless a case overrides these.
    monkeypatch.setattr(git, "fetch", lambda repo, remote="origin", **k: (True, ""))
    monkeypatch.setattr(git, "rev_parse", lambda repo, rev: "same-sha")

    real = git._git_out

    def _git_out(repo, args, **kwargs):
        if args and args[0] == "push":
            pushes.append(list(args))
            return 0, "", ""
        return real(repo, args, **kwargs)

    monkeypatch.setattr(git, "_git_out", _git_out)
    return gh, pushes


def _run(control: Path, **flags) -> int:
    return preflight_workflow.run(
        phase=PHASE,
        epic=EPIC,
        task=TASK,
        **_roots(control),
        **flags,
    )


def _worktree(control: Path) -> Path:
    found = git.worktree_for_branch(control, BRANCH)
    assert found is not None, f"no worktree for {BRANCH}"
    return found


def _committed_paths(worktree: Path) -> list[str]:
    return [
        line
        for line in _git(worktree, "show", "--name-only", "--pretty=format:").stdout.split(
            "\n"
        )
        if line.strip()
    ]


def _commit_count(worktree: Path) -> int:
    return int(_git(worktree, "rev-list", "--count", "HEAD").stdout.strip())


# --------------------------------------------------------------------------- #
# The ladder is reused, not copied
# --------------------------------------------------------------------------- #


def test_the_ladder_is_the_shared_one_and_refuses_exactly_as_the_five(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """§8.8: a broken config refuses exit 2 through `ladder.run_preflight`, unchanged.

    The identity assertions are the "never a second copy" half (Z23(b)); the exit code and
    the stderr text are the "refuse exactly as the five do" half.
    """
    assert preflight_workflow.run_preflight is ladder.run_preflight
    assert prompt_workflow.run_preflight is ladder.run_preflight

    control = _repo(tmp_path)
    (control / "aidw" / "config.yaml").write_text(
        "schema_version: 1\nnonsense: true\n", encoding="utf-8"
    )
    _git(control, "commit", "-qam", "break the config")
    stage = _Stage(_report())
    _patch(monkeypatch, stage=stage)

    assert _run(control) == 2
    err = capsys.readouterr().err
    assert "nonsense" in err
    # Nothing started: no branch, worktree, run, report or commit.
    assert git.worktree_for_branch(control, BRANCH) is None
    assert _runs(control) == []
    assert not (control / REPORT_REL).exists()


def test_an_invalid_declared_stage_list_refuses_exit_2(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The registry's declared-list rung covers `preflight`, so `P0` is a core stage."""
    control = _repo(tmp_path)
    (control / "aidw" / "config.yaml").write_text(
        "schema_version: 1\nworkflows:\n  preflight:\n    stages: []\n", encoding="utf-8"
    )
    _git(control, "commit", "-qam", "drop the core stage")
    _patch(monkeypatch, stage=_Stage(_report()))

    assert _run(control) == 2
    err = capsys.readouterr().err
    assert "P0" in err
    assert git.worktree_for_branch(control, BRANCH) is None


def test_a_missing_prompt_home_is_exit_2_with_no_run_record(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """§8.8's exit-code bullet: a prompt home that resolves nowhere is a config refusal.

    The plan is built before the run record, so a broken installation leaves no run
    directory, no stage record and no report — only the branch setup git already did.
    """
    control = _repo(tmp_path)
    _patch(monkeypatch, stage=_Stage(_report()))

    def _missing(*args, **kwargs):
        raise FileNotFoundError("prompt not found: no prompt resolves for 'preflight'")

    monkeypatch.setattr(preflight_workflow, "plan_stages", _missing)

    assert _run(control) == 2
    err = capsys.readouterr().err
    assert "prompt not found" in err
    assert _runs(control) == []
    assert not (tmp_path / BRANCH / REPORT_REL).exists()


# --------------------------------------------------------------------------- #
# The base-branch fetch is the one shared helper
# --------------------------------------------------------------------------- #


def test_the_base_branch_fetch_is_the_one_shared_helper(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A stale base refuses exit 4 with §8.1's message, through the one `_verify_base_branch`.

    The identity pin is what makes the two workflows' fetch refusals unable to drift, and
    `tests/test_prompt_workflow_resume.py`'s monkeypatch of the symbol on the prompt module
    keeps working because both modules import the same function object.
    """
    assert (
        preflight_workflow._verify_base_branch
        is citations._verify_base_branch
        is prompt_workflow._verify_base_branch
    )
    control = _repo(tmp_path)
    _patch(monkeypatch, stage=_Stage(_report()))
    monkeypatch.setattr(
        git, "rev_parse", lambda repo, rev: "local" if "/" not in rev else "remote"
    )
    monkeypatch.setattr(git, "is_ancestor", lambda repo, a, b: True)

    assert _run(control) == 4
    err = capsys.readouterr().err
    assert "is behind" in err
    assert git.worktree_for_branch(control, BRANCH) is None
    assert _runs(control) == []


# --------------------------------------------------------------------------- #
# Branch and worktree lifecycle
# --------------------------------------------------------------------------- #


def test_a_fresh_run_creates_the_preflight_branch_and_writes_only_the_report(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The full success path: derived branch, one report write, one commit, one PR, no gate."""
    control = _repo(tmp_path)
    stage = _Stage(_report())
    gh, pushes = _patch(monkeypatch, stage=stage)

    assert _run(control) == 0
    out = capsys.readouterr().out
    # 10-OB1.2 (docs/specs/run-observability.md §3.3, Z88(c)): the additive final status
    # line, beside the `preflight complete` pin below it.
    assert out.splitlines()[-1] == "status: succeeded"
    assert sum(line.startswith("status: ") for line in out.splitlines()) == 1
    worktree = _worktree(control)
    assert worktree.name == BRANCH
    assert (worktree / REPORT_REL).read_text(encoding="utf-8") == _report()
    # The implementation-results directory holds the report and nothing else.
    results = worktree / Path(REPORT_REL).parent
    assert sorted(path.name for path in results.iterdir()) == ["preflight-report.md"]
    # The stage's context names the report, the entry and the cited label — and the prompt
    # variables are the entry's ids, in `P0`'s declared order.
    spec = stage.specs[-1]
    assert spec.name == "preflight"
    assert spec.id == "P0"
    assert spec.variables == [PHASE, EPIC, TASK]
    assert REPORT_REL in spec.extra
    assert "the thing exists" in spec.extra
    assert f"`{SPEC_REL}`" in spec.extra
    # Nothing was written outside the worktree.
    assert not (control / REPORT_REL).exists()
    assert not (control.parent / "state" / REPORT_REL).exists()
    # One commit carrying exactly the report; the phase file and the spec are unchanged.
    assert _committed_paths(worktree) == [REPORT_REL]
    assert _commit_count(worktree) == 2
    # One push and exactly one `gh pr create`, naming the derived head and base, never a merge.
    assert pushes == [["push", "-u", "origin", BRANCH]]
    creates = [argv for argv in gh.created if argv[1:3] == ["pr", "create"]]
    assert len(creates) == 1
    create = creates[0]
    assert create[create.index("--head") + 1] == BRANCH
    assert create[create.index("--base") + 1] == "main"
    mutations = [
        argv for argv in gh.created if argv[1:3] in (["pr", "merge"], ["pr", "edit"])
    ]
    assert mutations == []
    # The run record: the sixth workflow, the preflight branch, no gate.
    run = _latest(control)
    assert run.workflow == "preflight"
    assert run.git["branch"] == BRANCH
    assert run.status == SUCCEEDED
    assert run.gates == []
    assert run.stage("preflight") is not None
    assert "preflight complete" in out


def test_the_real_stage_argv_and_prompt_carry_the_preflight_context(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The one stage is `P0`: a fresh `preflight` agent, the ids as `$1..$3`, the context.

    The fake sits at ``aidw.runner.execute`` — the argv/stdin seam — so what is asserted is
    what a real invocation would receive: the minted session id, the run/stage identity in
    the environment, and a rendered prompt carrying the stage context (report path, task
    line, `Done when` block and the cited labels). The agent's own write of the report is
    simulated, then the normal commit/push/PR path runs.
    """
    control = _repo(tmp_path)
    captured: dict = {}

    def fake_load_all(aidt_root, repo_root, **kwargs):
        agents, _issues = real_load_all(aidt_root, repo_root, **kwargs)
        return agents, []

    def fake_execute(argv, prompt, **kwargs):
        captured["argv"] = list(argv)
        captured["prompt"] = prompt
        captured["env"] = dict(kwargs["env"])
        captured["cwd"] = kwargs["cwd"]
        destination = Path(kwargs["cwd"]) / REPORT_REL
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(_report(), encoding="utf-8")
        return PiResult(
            exit_code=0,
            session_id=None,
            final_message=f"wrote {REPORT_REL}",
            usage=Usage(),
            duration_seconds=0.0,
            event_count=0,
            tool_calls=0,
            tool_errors=0,
            stop_reason="stop",
            stderr="",
            timed_out=False,
            attempts=1,
            jsonl_path="",
            out_path=None,
        )

    gh, _pushes = _patch(monkeypatch, stage=_Stage(_report()))
    monkeypatch.setattr(preflight_workflow, "load_all", fake_load_all)
    monkeypatch.setattr(preflight_workflow, "run_stage", runner_mod.run_stage)
    monkeypatch.setattr(runner_mod, "execute", fake_execute)

    assert _run(control) == 0

    session = captured["argv"][captured["argv"].index("--session-id") + 1]
    assert session.startswith("aidw-") and session.endswith("-preflight-preflight")
    assert captured["env"]["AIDW_STAGE"] == "preflight"
    prompt = captured["prompt"]
    assert "## Preflight inputs" in prompt
    assert REPORT_REL in prompt
    assert "the thing exists" in prompt
    assert "    and the second clause." in prompt
    assert f"- `{SPEC_REL}`" in prompt
    # The report the agent "wrote" is committed on the branch.
    assert _committed_paths(_worktree(control)) == [REPORT_REL]


def test_the_commit_set_is_the_report_the_roadmap_file_and_the_cited_specs(
    tmp_path: Path, monkeypatch
) -> None:
    """The report's `## Coverage` dispositions decide the spec files the one commit carries.

    The agent is simulated editing the roadmap phase file and the cited spec alongside the
    report, and the Python commit carries exactly those three paths — never a fourth.
    """
    control = _repo(tmp_path)
    stage = _Stage(
        _report(),
        extra={
            ROADMAP_REL: PHASE_FILE + "\n<!-- the entry was corrected -->\n",
            SPEC_REL: SPEC_FILE + "\n<!-- the cited rule was clarified -->\n",
        },
    )
    _patch(monkeypatch, stage=stage)

    assert _run(control) == 0
    committed = sorted(_committed_paths(_worktree(control)))
    assert committed == sorted([REPORT_REL, ROADMAP_REL, SPEC_REL])


def test_an_unrelated_dirty_path_is_refused_exit_3_and_commits_nothing(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The owned path set is widened, never the committer (§13)."""
    control = _repo(tmp_path)
    stage = _Stage(_report(), extra={"stray.txt": "unrelated work\n"})
    _patch(monkeypatch, stage=stage)

    assert _run(control) == 3
    captured = capsys.readouterr()
    err = captured.err
    # A non-READY/unowned-path exit records the run `blocked` and names no reason from
    # §3.2's closed set, so the taxonomy's fallback is `unknown` — never an invented one.
    assert captured.out.splitlines()[-1] == "status: blocked (unknown)"
    assert sum(line.startswith("status: ") for line in captured.out.splitlines()) == 1
    assert "stray.txt" in err
    worktree = _worktree(control)
    # The run never commits: HEAD is the base commit, and the report stays uncommitted.
    assert _commit_count(worktree) == 1
    assert (worktree / REPORT_REL).is_file()
    assert _latest(control).status == BLOCKED


def test_a_report_citing_a_spec_outside_the_enumeration_is_refused(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A `cited <label>` the entry does not cite is a report defect (exit 3), not a path to add."""
    control = _repo(tmp_path)
    coverage = (
        f"- entry :: the thing exists⏎\n"
        f"- cited docs/specs/nowhere.md ::     and the second clause."
    )
    _patch(monkeypatch, stage=_Stage(_report(coverage=coverage)))

    assert _run(control) == 3
    err = capsys.readouterr().err
    assert "does not cite" in err
    assert _commit_count(_worktree(control)) == 1


def test_a_git_status_failure_fails_the_run_instead_of_reading_as_clean(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A non-zero `git status` exit is a failed run (exit 1), never an empty dirty set.

    `_dirty_paths` used to return `[]` on the failure, which `_commit` read as "the
    owned paths are clean" — pushing the branch without the report commit and opening
    the PR anyway.  The run fails closed: nothing is committed, pushed or published.
    """
    control = _repo(tmp_path)
    stage = _Stage(_report())
    gh, pushes = _patch(monkeypatch, stage=stage)
    delegate = git._git_out

    def fail_status(repo, args, **kwargs):
        if args[:3] == ["status", "--porcelain", "-z"]:
            return 1, "", "fatal: unable to read the index"
        return delegate(repo, args, **kwargs)

    monkeypatch.setattr(git, "_git_out", fail_status)
    capsys.readouterr()

    assert _run(control) == 1
    captured = capsys.readouterr()
    err = captured.err
    assert "git status failed" in err
    assert "fatal: unable to read the index" in err
    assert captured.out.splitlines()[-1] == "status: failed (unknown)"
    assert sum(line.startswith("status: ") for line in captured.out.splitlines()) == 1
    assert _latest(control).status == FAILED
    # Nothing committed, nothing pushed, no PR opened — a green-looking run that
    # published the wrong content is exactly what this refusal exists to stop.
    assert _commit_count(_worktree(control)) == 1
    assert pushes == []
    assert [argv for argv in gh.created if argv[1:3] == ["pr", "create"]] == []


def test_a_second_run_reuses_a_clean_worktree(
    tmp_path: Path, monkeypatch
) -> None:
    """A located clean worktree is reused, and a found PR is reported, not re-created."""
    control = _repo(tmp_path)
    # Two runs in the same wall-clock second would mint one run id and one run directory;
    # the collision is state.py's timestamp granularity, not this workflow's behaviour, so
    # the fixture makes the ids distinct instead of asserting around it.
    real_id = state.new_run_id
    suffix = iter(range(10))
    monkeypatch.setattr(
        state, "new_run_id", lambda label, workflow: f"{real_id(label, workflow)}-{next(suffix)}"
    )
    gh, _pushes = _patch(monkeypatch, stage=_Stage(_report()))
    assert _run(control) == 0
    worktree = _worktree(control)
    gh.existing = {"number": 7, "url": "https://github.test/o/r/pull/7"}
    gh.created.clear()

    assert _run(control) == 0
    assert _worktree(control) == worktree
    creates = [argv for argv in gh.created if argv[1:3] == ["pr", "create"]]
    assert creates == []
    assert len(_runs(control)) == 2


def test_a_dirty_existing_worktree_refuses_exit_4_with_the_recovery_commands(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """§8.1's two copy-pasteable commands are what a dirty reused tree prints."""
    control = _repo(tmp_path)
    _patch(monkeypatch, stage=_Stage(_report()))
    _git(control, "worktree", "add", "-q", "-b", BRANCH, str(tmp_path / BRANCH), "main")
    (tmp_path / BRANCH / "dirty.txt").write_text("partial work\n", encoding="utf-8")

    assert _run(control) == 4
    err = capsys.readouterr().err
    assert "has uncommitted changes" in err
    assert f"aidw worktree remove {BRANCH} --force" in err
    assert f"branch -D {BRANCH}" in err
    assert _runs(control) == []


def test_a_leftover_branch_with_no_worktree_refuses_exit_4(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A branch git refuses to check out a second time is the same refusal, same commands."""
    control = _repo(tmp_path)
    _patch(monkeypatch, stage=_Stage(_report()))
    _git(control, "branch", BRANCH, "main")

    assert _run(control) == 4
    err = capsys.readouterr().err
    assert f"aidw worktree remove {BRANCH} --force" in err
    assert f"branch -D {BRANCH}" in err
    assert git.worktree_for_branch(control, BRANCH) is None


# --------------------------------------------------------------------------- #
# The PR: created once, never merged, and its failure leaves the commit made
# --------------------------------------------------------------------------- #


def test_a_gh_failure_fails_the_run_with_the_commit_already_made(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """§8.8: the commit stays on the branch, so a re-run finds the work."""
    control = _repo(tmp_path)
    gh, _pushes = _patch(monkeypatch, stage=_Stage(_report()))
    gh.failure = True

    assert _run(control) == 1
    captured = capsys.readouterr()
    err = captured.err
    assert "opening the PR failed" in err
    assert captured.out.splitlines()[-1] == "status: failed (unknown)"
    assert sum(line.startswith("status: ") for line in captured.out.splitlines()) == 1
    worktree = _worktree(control)
    assert _commit_count(worktree) == 2
    assert _committed_paths(worktree) == [REPORT_REL]
    assert _latest(control).status == FAILED


# --------------------------------------------------------------------------- #
# `--dry-run` is the integration seam
# --------------------------------------------------------------------------- #


def test_dry_run_plans_the_worktree_and_the_stage_and_writes_nothing(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Z14: no branch, worktree, run record, report — and no gate line."""
    control = _repo(tmp_path)
    stage = _Stage(_report())
    _patch(monkeypatch, stage=stage)

    assert _run(control, dry_run=True) == 0
    out = capsys.readouterr().out
    assert f"branch-setup (planned): worktree add -b {BRANCH}" in out
    assert "preflight [succeeded] (planned)" in out
    assert "gate" not in out
    # 10-OB1.2: no run record exists, so the plan gains no `status:` line (Z14).
    assert "status:" not in out
    assert git.worktree_for_branch(control, BRANCH) is None
    assert _runs(control) == []
    assert not (_roots(control)["workspace"].state_root / "runs").exists()
    assert not (control / REPORT_REL).exists()
    assert stage.calls == 0


# --------------------------------------------------------------------------- #
# `--resume`: re-validate, never re-invoke Pi
# --------------------------------------------------------------------------- #


def _blocked_run(control: Path, monkeypatch, report: str) -> _Stage:
    stage = _Stage(report)
    _patch(monkeypatch, stage=stage)
    assert _run(control) == 3
    assert _latest(control).status == BLOCKED
    assert _commit_count(_worktree(control)) == 1
    return stage


def test_resume_revalidates_a_ready_report_without_re_invoking_pi(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A non-READY run blocks at 3, the owner edits the report, `--resume` publishes it."""
    control = _repo(tmp_path)
    _blocked_run(control, monkeypatch, _report("NEEDS A DECISION FIRST"))
    worktree = _worktree(control)
    # The blocked run left the report uncommitted — exactly the input to edit.
    assert "??" in _git(worktree, "status", "--porcelain").stdout

    (worktree / REPORT_REL).write_text(_report("READY"), encoding="utf-8")
    explode = _Stage(_report("READY"))
    _patch(monkeypatch, stage=explode)
    capsys.readouterr()

    assert _run(control, resume=True) == 0
    assert explode.calls == 0  # zero Pi invocations
    # The same run id, now succeeded, and the report committed on the same branch.
    assert len(_runs(control)) == 1
    run = _latest(control)
    assert run.status == SUCCEEDED
    assert _committed_paths(worktree) == [REPORT_REL]
    assert "preflight complete" in capsys.readouterr().out


def test_resume_leaves_a_non_ready_report_dirty_and_blocked(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A `BLOCKED` verdict names the roadmap split and never commits."""
    control = _repo(tmp_path)
    _blocked_run(control, monkeypatch, _report("NEEDS A DECISION FIRST"))
    worktree = _worktree(control)
    (worktree / REPORT_REL).write_text(_report("BLOCKED"), encoding="utf-8")
    _patch(monkeypatch, stage=_Stage(_report("BLOCKED")))
    capsys.readouterr()

    assert _run(control, resume=True) == 3
    err = capsys.readouterr().err
    assert REPORT_REL in err
    assert "roadmap" in err and "split" in err
    assert _latest(control).status == BLOCKED
    assert _commit_count(worktree) == 1
    assert "??" in _git(worktree, "status", "--porcelain").stdout


def test_the_initial_run_commits_a_ready_report_without_an_answers_check(
    tmp_path: Path, monkeypatch
) -> None:
    """Completeness is `--resume`'s check alone: the PR review is the human checkpoint."""
    control = _repo(tmp_path)
    _patch(monkeypatch, stage=_Stage(_report("READY", answers=None)))

    assert _run(control) == 0
    assert _committed_paths(_worktree(control)) == [REPORT_REL]


@pytest.mark.parametrize(
    "answers",
    [
        # no answer for the declared decision
        "",
        # a duplicated answer
        f"{ANSWER_LINE}\n{ANSWER_LINE}",
        # an undeclared index
        f"{ANSWER_LINE}\n- decision 2 :: the second thing — also plausible",
        # no ` — ` delimiter
        "- decision 1 :: the first thing",
        # the contract requires the exact `- decision ...` answer spelling
        "* decision 1 :: the first thing — the entry names it",
        # an empty chosen-option side
        "- decision 1 ::  — the entry names it",
        # an empty rationale side
        "- decision 1 :: the first thing — ",
    ],
)
def test_resume_refuses_incomplete_decision_answers(
    tmp_path: Path, monkeypatch, capsys, answers: str
) -> None:
    """Every rod the requirement names — and the two empty sides — is refused at exit 3."""
    control = _repo(tmp_path)
    _blocked_run(control, monkeypatch, _report("NEEDS A DECISION FIRST"))
    worktree = _worktree(control)
    (worktree / REPORT_REL).write_text(
        _report("READY", answers=answers), encoding="utf-8"
    )
    _patch(monkeypatch, stage=_Stage(_report("READY")))
    capsys.readouterr()

    assert _run(control, resume=True) == 3
    err = capsys.readouterr().err
    assert "decision" in err
    assert _latest(control).status == BLOCKED
    assert _commit_count(worktree) == 1


def test_resume_re_reads_roadmap_and_spec_inputs_from_the_preflight_worktree(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """§8.8: resume validates report coverage against edits in its own worktree.

    The report branch is the human's editing surface.  A changed ``Done when`` block
    must be read from that branch on resume, not from the control checkout that was
    used to create the first run.
    """
    control = _repo(tmp_path)
    _blocked_run(control, monkeypatch, _report("NEEDS A DECISION FIRST"))
    worktree = _worktree(control)

    roadmap = worktree / ROADMAP_REL
    changed_phase = PHASE_FILE.replace(
        "- Done when: the thing exists\n    and the second clause.",
        "- Done when: the changed thing exists\n    and the second clause.",
    )
    roadmap.write_text(changed_phase, encoding="utf-8")
    changed_coverage = (
        f"- entry :: the changed thing exists⏎\n"
        f"- cited {SPEC_REL} ::     and the second clause."
    )
    (worktree / REPORT_REL).write_text(
        _report("READY", coverage=changed_coverage), encoding="utf-8"
    )
    stage = _Stage(_report("READY"))
    _patch(monkeypatch, stage=stage)
    capsys.readouterr()

    assert _run(control, resume=True) == 0
    assert stage.calls == 0
    assert _latest(control).status == SUCCEEDED
    assert _committed_paths(worktree) == [REPORT_REL, ROADMAP_REL]


def test_resume_commits_a_spec_that_exists_only_in_the_preflight_worktree(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """§8.8: the commit's owned set enumerates cited specs from the tree it commits in.

    A spec drafted during the preflight exists only on the report branch.  Validation
    re-reads the roadmap entry and its citations from that worktree on `--resume`, so a
    label resolving only there must also resolve for the commit: enumerating against
    the control checkout dropped it from the owned set, and a correct report was
    refused exit 3 as carrying an unattributable path.
    """
    new_spec_rel = "docs/specs/05-decisions.md"
    control = _repo(tmp_path)
    _blocked_run(control, monkeypatch, _report("NEEDS A DECISION FIRST"))
    worktree = _worktree(control)

    # The owner drafts a new spec on the report branch and cites it from the entry —
    # worktree-only edits the control checkout never sees.
    changed_phase = PHASE_FILE.replace(
        f"(`{SPEC_REL}` §8.1)",
        f"(`{SPEC_REL}` §8.1) (`{new_spec_rel}` §2)",
    )
    (worktree / ROADMAP_REL).write_text(changed_phase, encoding="utf-8")
    new_spec = worktree / new_spec_rel
    new_spec.parent.mkdir(parents=True, exist_ok=True)
    new_spec.write_text(
        "# Decisions\n\n## 2. The decision record\n\n"
        "The rule the new citation settles.\n",
        encoding="utf-8",
    )
    coverage = (
        f"- entry :: the thing exists⏎\n"
        f"- cited {new_spec_rel} ::     and the second clause."
    )
    (worktree / REPORT_REL).write_text(
        _report("READY", coverage=coverage), encoding="utf-8"
    )
    stage = _Stage(_report("READY"))
    _patch(monkeypatch, stage=stage)
    capsys.readouterr()

    assert _run(control, resume=True) == 0
    assert stage.calls == 0
    assert _latest(control).status == SUCCEEDED
    assert sorted(_committed_paths(worktree)) == sorted(
        [REPORT_REL, ROADMAP_REL, new_spec_rel]
    )


def test_resume_without_a_recorded_run_is_a_usage_error(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """`--resume` adopts the run being continued; with none there is nothing to re-validate."""
    control = _repo(tmp_path)
    _patch(monkeypatch, stage=_Stage(_report()))

    # The worktree must exist for resume to get as far as the record lookup.
    _git(control, "worktree", "add", "-q", "-b", BRANCH, str(tmp_path / BRANCH), "main")
    (tmp_path / BRANCH / REPORT_REL).parent.mkdir(parents=True)
    (tmp_path / BRANCH / REPORT_REL).write_text(_report(), encoding="utf-8")

    assert _run(control, resume=True) == 2
    assert "no preflight run to resume" in capsys.readouterr().err


# --------------------------------------------------------------------------- #
# The prompt home and the chain surface
# --------------------------------------------------------------------------- #


def test_the_prompt_home_is_prompt_preflight_and_the_diagnostic_is_gone() -> None:
    """No `.pi/` reference under `prompts/`, the diagnostic deleted, the producer re-pointed."""
    from aidw import inventory
    from aidw.paths import toolkit_root

    root = toolkit_root()
    assert "preflight.md" in inventory.REQUIRED_PROMPTS
    assert (root / "prompts" / "preflight.md").is_file()
    assert not (root / ".pi" / "prompts" / "task-preflight.md").exists()
    assert inventory.check_defaults(root) == []
    for path in (root / "prompts").rglob("*"):
        if path.is_file() and path.suffix in (".md", ".py", ".json"):
            assert inventory.FOREIGN_PREFIX not in path.read_text(encoding="utf-8"), path
    assert prompt_workflow.PREFLIGHT_PRODUCER == "`aidw preflight`"


def test_workflow_preflight_is_refused_at_load_naming_the_reason() -> None:
    """§8.8: six registry names, five chain-dispatchable; the sixth is refused with its why."""
    from aidw.chain_registry import NON_CHAIN_WORKFLOWS, load_chains
    from aidw.chain_wiring import WORKFLOWS
    from aidw.stage_registry import DEFAULTS
    from aidw.target_config import TargetConfig

    assert set(DEFAULTS) == {
        "prompt",
        "implement",
        "review",
        "fix",
        "approve",
        "preflight",
    }
    assert set(WORKFLOWS) == set(DEFAULTS) - {"preflight"}
    assert set(NON_CHAIN_WORKFLOWS) == {"preflight"}

    chains, issues = load_chains(
        TargetConfig(
            schema_version=2,
            chains={"deliver": {"steps": [{"id": "plan", "workflow": "preflight"}]}},
            allow_unattended_gates=False,
        ),
        workflows=WORKFLOWS,
    )
    assert chains is None
    assert [issue.source for issue in issues] == ["chains.deliver.steps[0].workflow"]
    message = issues[0].message
    assert "not chain-dispatchable" in message
    assert "waits for a merge" in message


# --------------------------------------------------------------------------- #
# The seeded property: the `## Decision` answers checker
# --------------------------------------------------------------------------- #

#: The repo's property-test policy: pytest only, no hypothesis, a pinned seed and a fixed run
#: count — the shape `tests/test_specs.py` / `tests/test_workflow_stages_doc.py` use.
PREFLIGHT_ANSWERS_PROPERTY_SEED = 20270104
PREFLIGHT_ANSWERS_PROPERTY_RUNS = 24

_WORDS = ("first", "second", "the", "entry", "names", "it", "cheap", "later")


def _phrase(rng: random.Random) -> str:
    """A non-empty phrase with no ` — ` inside it, so the delimiter is unambiguous."""
    return " ".join(rng.choice(_WORDS) for _ in range(rng.randint(1, 3)))


def _answers_report(count: int, lines: list[str]) -> str:
    decisions = "\n\n".join(
        f"### {index}. Seam {index}\n\n"
        "- Options: a | b\n"
        "- Recommended default: a, because b costs more\n"
        f"- Pin: `aidw/workflows/preflight.py:symbol_{index}`\n"
        "- Costs: a — cheap; b — later\n"
        for index in range(1, count + 1)
    )
    return (
        f"# Preflight report — {PHASE}-{TASK}\n\n"
        "Verdict: READY\n\n"
        f"## Decisions\n\n{decisions}\n\n"
        "## Decision\n\n" + "\n".join(lines) + "\n\n"
        "## Coverage\n\n- entry :: the thing exists\n"
    )


def test_decision_answer_checker_property() -> None:
    """Seeded sweep over valid, missing, duplicated and undeclared answers.

    Invariants, for every generated report:

    1. *purity and determinism* — two calls return equal lists and the report is unchanged;
    2. *completeness* — one well-formed line per declared decision is accepted;
    3. *metamorphic* — dropping a decision's line yields exactly one defect naming it,
       duplicating a line yields exactly one duplicate defect, and appending an undeclared
       index yields exactly one undeclared defect (so the check can never pass vacuously).
    """
    rng = random.Random(PREFLIGHT_ANSWERS_PROPERTY_SEED)

    for _run in range(PREFLIGHT_ANSWERS_PROPERTY_RUNS):
        count = rng.randint(1, 4)
        lines = [
            f"- decision {index} :: {_phrase(rng)} — {_phrase(rng)}"
            for index in range(1, count + 1)
        ]
        report = _answers_report(count, lines)

        assert preflight_workflow._decision_answer_gaps(report) == []
        assert preflight_workflow._decision_answer_gaps(
            report
        ) == preflight_workflow._decision_answer_gaps(report)

        # Dropping one answer is exactly one defect naming that decision.
        victim = rng.randrange(len(lines))
        dropped = lines[:victim] + lines[victim + 1 :]
        defects = preflight_workflow._decision_answer_gaps(
            _answers_report(count, dropped)
        )
        assert len(defects) == 1, defects
        assert f"decision {victim + 1}" in defects[0]

        # Duplicating one answer is exactly one duplicate defect.
        doubled = list(lines) + [lines[victim]]
        defects = preflight_workflow._decision_answer_gaps(
            _answers_report(count, doubled)
        )
        assert len(defects) == 1, defects
        assert "answered twice" in defects[0]

        # An undeclared index is exactly one undeclared defect.
        extra = list(lines) + [
            f"- decision {count + 1} :: {_phrase(rng)} — {_phrase(rng)}"
        ]
        defects = preflight_workflow._decision_answer_gaps(
            _answers_report(count, extra)
        )
        assert len(defects) == 1, defects
        assert "does not carry" in defects[0]
