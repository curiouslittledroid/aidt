"""The one ``workflows=`` mapping the chain layer injects (07-C3.3, docs/specs/08-decisions.md §17 Z44 (d)).

:func:`aidw.chain_registry.load_chains` validates every ``workflow`` step's ``args:`` keys
against that workflow's real ``run()`` signature (``docs/specs/chain-contract.md`` §4.2), so it
needs a name → module mapping. It cannot build one itself: ``chain_registry`` may import no
workflow module (the workflows import the config/runner layer, so that direction cycles),
and its import set is pinned by test. The mapping therefore lives here — one neutral module
with no ``aidw`` import beyond the five workflow modules themselves — and every consumer
(``aidw/cli.py`` now; ``aidw/doctor.py`` and the C4.2 engine later) imports it instead of
rebuilding it. The other trapped home is ``aidw/cli.py``: ``doctor`` cannot import ``cli``
(``cli`` imports ``doctor``), so a mapping defined there would be duplicated by C3.4.

The five keys are exactly :data:`aidw.stage_registry.DEFAULTS`' keys — the registry names a
chain declares (``approve``, never the command spelling ``approve-followups``). The mapping
is a read-only view, so a consumer cannot swap a module out from under another.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Any, Mapping

from aidw.workflows import approve as approve_workflow
from aidw.workflows import fix as fix_workflow
from aidw.workflows import implement as implement_workflow
from aidw.workflows import prompt as prompt_workflow
from aidw.workflows import review as review_workflow

#: The five registry names → their workflow module (``DEFAULTS``' keys).
WORKFLOWS: Mapping[str, Any] = MappingProxyType(
    {
        "prompt": prompt_workflow,
        "implement": implement_workflow,
        "review": review_workflow,
        "fix": fix_workflow,
        "approve": approve_workflow,
    }
)
