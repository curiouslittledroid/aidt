"""The shared workflow preflight ladder: one refusal order for all five workflows.

Design §8 gives every workflow a ``preflight (...)`` line, and §12.1 fixes the contract
behind the four config refusals it shares: a validation ``ERROR`` or a
``check_compatibility`` refusal, an invalid declared stage list, an agent config that does
not load, and a declared-stage setting that does not resolve are each stderr + **exit 2**
before any run state, in ``--dry-run`` included. Before 06-M1.4 that ladder was inlined in
all five orchestrators (`prompt`, `implement`, `review`, `fix`, `approve`); it now lives
once here (docs/specs/08-decisions.md §17 Z23(b)) so the five can never drift apart.

The ladder's rungs, **in code order** (not the roadmap's shorthand arrow):

1. :func:`aidw.target_config.resolve_workflow_config` — config ``ERROR``s and the
   version/compatibility refusal, then :func:`aidw.target_config.ConfigOverrides`
   (``aidw prompt``'s ``--max-revisions``, docs/specs/06-configuration.md §12/H8) applied to the resolution;
2. :func:`aidw.stage_registry.validate_stage_list` — only when the
   ``workflows.<workflow>.stages`` entry is **declared** (``source == "config"``), because
   an undeclared list plans the registry defaults unchanged while an explicit ``stages: []``
   must report every core stage removed;
3. :func:`aidw.config.load_all` — with E4.6's global override derived from the just-resolved
   config (:func:`aidw.target_config.agent_configs_override`, a pure path derivation), and
   split into ``ERROR``/``WARNING`` before the ``errors or (strict and warnings)`` refusal;
4. :func:`aidw.runner.declared_stage_issues` — again only for a declared list, and **after**
   ``load_all`` because it needs the agents dict.

:func:`run_preflight` is pure apart from reading the two roots it is given: it never
prints, never exits and never writes run state. The caller owns the refusal contract —
``print(result.refusal[1], file=sys.stderr); return result.refusal[0]`` — and reuses the
returned ``resolved_config``/``stages_entry``/``agents`` for the rest of its body, so no
workflow resolves the config twice. Workflow-specific checks stay in their workflows: the
prompt workflow's ``validate_paths``, base-branch/predecessor/spec-gap/fetch block and
implement's ``validate_parallel_groups`` are not part of the ladder.

Two workflows cannot run the ladder as one call without reordering their refusals, so the
helper is re-enterable: ``stop_after=<rung>`` returns the prefix, and
``resume=<previous result>`` continues after the rung that result stopped at, carrying its
``resolved_config``/``stages_entry``/``agents`` instead of re-resolving them. ``prompt``
splits around its stale-base refusal (a stale base must still be exit 4 *before* a bad agent
config's exit 2, and before any run directory), and ``implement`` splits around its E4.4
``validate_parallel_groups`` check, which needs the resolved config and sits between the
config refusal and the stage-list rung.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from aidw import stage_registry
from aidw.config import ERROR, WARNING, AgentConfig, Issue, format_issues, load_all
from aidw.runner import declared_stage_issues
from aidw.target_config import (
    SOURCE_CONFIG,
    ConfigOverrides,
    ResolvedConfig,
    ResolvedValue,
    agent_configs_override,
    resolve_workflow_config,
)

#: The ladder's rungs, in the order the code runs them (docs/specs/04-workflows.md §8, docs/specs/06-configuration.md §12.1). The names are
#: the ``stop_after``/``resume`` vocabulary; never reorder them.
RUNG_CONFIG = "config"
RUNG_STAGE_LIST = "stage-list"
RUNG_AGENTS = "agents"
RUNG_DECLARED = "declared"

_RUNG_ORDER: tuple[str, ...] = (
    RUNG_CONFIG,
    RUNG_STAGE_LIST,
    RUNG_AGENTS,
    RUNG_DECLARED,
)

#: The workflows' workflow-specific warning adjustment, applied between ``load_all`` and
#: the ``errors or (strict and warnings)`` check: ``(warnings, agents) -> warnings``. Each
#: workflow builds the callable at its call site, closing over that site's ``--force-model``
#: flag, so the ladder stays here and the fix/review filters stay where they are owned.
WarningsHook = Callable[[list[Issue], Mapping[str, AgentConfig]], list[Issue]]


@dataclass(frozen=True)
class PreflightResult:
    """What a (possibly partial) preflight run produced, and whether it refused.

    ``refusal`` is ``(exit_code, stderr_text)`` with the text already formatted through
    :func:`aidw.config.format_issues`, or ``None`` when every rung this call ran passed.
    The caller prints and returns it; this module never does either.

    ``ran_through`` is the last rung this call **executed** (one of :data:`RUNG_CONFIG`,
    :data:`RUNG_STAGE_LIST`, :data:`RUNG_AGENTS`, :data:`RUNG_DECLARED`; it is the refusing
    rung on a refusal). A later call passes the result as ``resume`` to continue after it —
    which is also how the earlier rungs' ``resolved_config``/``stages_entry``/``agents`` are
    reused instead of re-resolved.

    ``agents`` is the dict :func:`aidw.config.load_all` returned (empty until the agents
    rung has run) and is never re-read by this module.
    """

    resolved_config: ResolvedConfig | None = None
    stages_entry: ResolvedValue | None = None
    agents: Mapping[str, AgentConfig] = field(default_factory=dict)
    refusal: tuple[int, str] | None = None
    ran_through: str = ""

    def refused(self) -> bool:
        """True when the caller must print ``refusal[1]`` and return ``refusal[0]``."""
        return self.refusal is not None


def _stages_path(workflow: str) -> str:
    """The resolved dotted path of a workflow's declared stage list (§12.2)."""
    return f"workflows.{workflow}.stages"


def _is_declared(entry: ResolvedValue | None) -> bool:
    """True when a ``workflows.<w>.stages`` entry came from the config file.

    Declared-ness, never value emptiness or truthiness, is load-bearing (E4.5a): an
    undeclared list is absent from the resolved config and the registry defaults plan
    unchanged, while an explicit ``stages: []`` carries ``source == "config"`` and reports
    every core stage removed.
    """
    return entry is not None and entry.source == SOURCE_CONFIG


def run_preflight(
    workflow: str,
    *,
    toolkit_root: Path,
    repo_root: Path,
    toolkit_version: str,
    strict: bool = False,
    overrides: ConfigOverrides | None = None,
    warnings_hook: WarningsHook | None = None,
    stop_after: str | None = None,
    resume: PreflightResult | None = None,
) -> PreflightResult:
    """Run the shared preflight ladder for ``workflow`` (docs/specs/04-workflows.md §8, docs/specs/06-configuration.md §12.1; 06-M1.4).

    Refusals keep their code order, and each one is ``(2, format_issues(...))``: the two
    config refusals from :func:`aidw.target_config.resolve_workflow_config`, then a
    declared stage list's :func:`aidw.stage_registry.validate_stage_list` errors, then
    :func:`aidw.config.load_all`'s ``ERROR``s (or any ``WARNING`` under ``strict``, after
    ``warnings_hook``), then a declared list's
    :func:`aidw.runner.declared_stage_issues`. Nothing is printed, exited or written here.

    ``toolkit_root``/``repo_root`` are the only filesystem inputs: the agents and prompts
    load from them and E4.6's override is derived from ``repo_root`` and the resolved
    ``paths.agent_configs_dir`` (``None`` when unset, which is the toolkit defaults). The
    worktree-side ``load_all`` reloads stay in the workflows: they re-derive the override
    against the located worktree root, not ``repo_root``.

    ``overrides`` is the per-invocation resolve override (``aidw prompt``'s
    ``--max-revisions``, docs/specs/06-configuration.md §12/H8); the other four workflows pass none.

    ``stop_after`` runs the ladder up to and including the named rung and returns.
    ``resume`` continues from the rung after ``previous.ran_through``, reusing its resolved
    config, stage-list entry and agents. A refused result cannot be resumed: that would be
    a caller bug, so it fails closed with ``ValueError`` instead of silently continuing
    past a refusal the operator never saw.
    """
    if stop_after is not None and stop_after not in _RUNG_ORDER:
        raise ValueError(
            f"unknown preflight rung {stop_after!r}; expected one of {_RUNG_ORDER}"
        )
    if resume is not None:
        if resume.refusal is not None:
            raise ValueError("cannot resume a refused preflight")
        if resume.ran_through not in _RUNG_ORDER:
            raise ValueError(
                f"cannot resume a preflight that stopped at {resume.ran_through!r}"
            )
        start = _RUNG_ORDER.index(resume.ran_through) + 1
        resolved = resume.resolved_config
        stages_entry = resume.stages_entry
        agents: Mapping[str, AgentConfig] = dict(resume.agents)
    else:
        start = 0
        resolved = None
        stages_entry = None
        agents = {}

    stop = len(_RUNG_ORDER)
    if stop_after is not None:
        stop = _RUNG_ORDER.index(stop_after) + 1

    ran_through = resume.ran_through if resume is not None else ""

    for rung in _RUNG_ORDER[start:stop]:
        if rung == RUNG_CONFIG:
            resolved, issues = resolve_workflow_config(
                repo_root,
                toolkit_version=toolkit_version,
                overrides=overrides,
            )
            if issues:
                return PreflightResult(
                    resolved, stages_entry, agents, (2, format_issues(issues)), rung
                )
            stages_entry = resolved.get(_stages_path(workflow))
        elif rung == RUNG_STAGE_LIST:
            if resolved is None:  # pragma: no cover - defensive: resume without a config
                raise ValueError("the stage-list rung needs a resolved config")
            if _is_declared(stages_entry):
                stage_issues = stage_registry.validate_stage_list(
                    workflow, stages_entry.value or []
                )
                if stage_issues:
                    return PreflightResult(
                        resolved,
                        stages_entry,
                        agents,
                        (2, format_issues(stage_issues)),
                        rung,
                    )
        elif rung == RUNG_AGENTS:
            if resolved is None:  # pragma: no cover - defensive: resume without a config
                raise ValueError("the agents rung needs a resolved config")
            loaded, issues = load_all(
                toolkit_root,
                repo_root,
                override_dir=agent_configs_override(resolved, repo_root),
            )
            agents = loaded
            errors = [issue for issue in issues if issue.level == ERROR]
            warnings = [issue for issue in issues if issue.level == WARNING]
            if warnings_hook is not None:
                warnings = list(warnings_hook(warnings, agents))
            if errors or (strict and warnings):
                refusal = format_issues(errors + (warnings if strict else []))
                return PreflightResult(resolved, stages_entry, agents, (2, refusal), rung)
        elif rung == RUNG_DECLARED:
            if _is_declared(stages_entry):
                declaration_issues = declared_stage_issues(
                    workflow,
                    stages_entry.value or [],
                    toolkit_root=toolkit_root,
                    target_root=repo_root,
                    agents=agents,
                )
                if declaration_issues:
                    return PreflightResult(
                        resolved,
                        stages_entry,
                        agents,
                        (2, format_issues(declaration_issues)),
                        rung,
                    )
        ran_through = rung

    return PreflightResult(resolved, stages_entry, agents, None, ran_through)
