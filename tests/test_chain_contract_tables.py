"""Coverage contract for the chain contract's per-step-type load-time refusal tables (07-C8.1).

``docs/specs/chain-contract.md`` §3.1, §3.2, §3.3 and §5.2 each carry exactly one
``| rule | seat | exit | pinned by |`` table: the load-time refusals that step type owns, keyed
by the ``Issue.source`` seat :mod:`aidw.chain_registry` prints and by a verbatim fragment of the
message that tells same-seat rows apart (docs/specs/04-workflows.md §8.6, docs/specs/08-decisions.md §17; contract §3.1–§3.3, §5.2, §10). This
module is the executable pin for both directions of that claim, so a validator branch added
without a row fails the suite:

(a) every documented row's ``(seat, rule)`` pair names a refusal the validator really emits —
    no phantom rows, no hand-paraphrased seats;
(b) every ``Issue(ERROR, …)`` refusal site in the validator maps to a row, or to one of the
    closed, commented entries in :data:`EXEMPT_SITES` for a refusal no table owns under the
    task's ownership map (chain-level, input-level, the steps list, the step structure,
    ``_step_type``'s two branches, and the one call-site-guarded expansion below).

**The seat key.** The validator builds each ``Issue.source`` from an f-string, so the walker
below resolves those f-strings the way the contract prints them
(``chains.<chain>.steps[i].script.artifacts.<name>``): a chain name is ``<chain>``, a step
index ``i``, a ``requires`` index ``j``, an interpolated key ``<key>``/``<name>``. A *bare
parameter* seat — ``_check_token``'s ``source`` — is expanded through its call sites'
concrete seats, which is what makes a dual-seat kind one row per caller seat rather than one
per kind.

**The match key is seat plus fragment**, never the seat alone: one seat may carry many
refusals (every ``_check_token`` kind sits on ``…args`` and ``…requires[j]``, every
``_check_script_env`` kind on ``…env``), so a seat-only match would let one row stand in for
all of them. A site's message is a *template* — its interpolated holes match any concrete
text — so a row's fragment may name the interpolation (``{step_type}``, the allowlist,
``{reason}``) as well as the stable literal parts; :func:`_fits` implements exactly that
window rule and requires the fragment to quote a stretch of stable text
(:data:`STABLE_QUOTE`), so text drawn only from an interpolation cannot identify a site.

**Non-vacuity is pinned, not assumed.** :func:`test_dropping_the_rows_that_own_a_site_uncover_it`
is a seeded sweep over the real sites; the two multi-row clusters (the shared per-type
unknown-key site and the ``_check_args_keys`` reason site) get their own tests, so removing
*any* row — including one whose seat another row shares — fails this module.
"""

from __future__ import annotations

import ast
import random
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from aidw.chain_registry import ENGINE_SUPPLIED, GATE_PARAMETERS, STEP_KEYS
from aidw.paths import toolkit_root

MODULE_REL = Path("aidw") / "chain_registry.py"
CONTRACT_REL = "docs/specs/chain-contract.md"

#: The one table header each of the four sections carries, cell for cell.
TABLE_HEADER: tuple[str, ...] = ("rule", "seat", "exit", "pinned by")

#: The four owning sections and the heading that ends each one's block. §3.1–§3.3 are the step
#: types' tables (docs/specs/04-workflows.md §8.6, contract §3); §5.2 is the token form rules' table.
SECTIONS: tuple[tuple[str, str, str], ...] = (
    ("3.1", "### 3.1 `workflow` step", "### 3.2 `gate` step"),
    ("3.2", "### 3.2 `gate` step", "### 3.3 `script` step"),
    ("3.3", "### 3.3 `script` step", "### 3.4 What a step type is not"),
    ("5.2", "### 5.2 Resolution rules", "### 5.3"),
)

#: The seat placeholder the walker substitutes for an interpolated variable, in the contract's
#: own spelling. A chain name, a step index, a `requires` index, a key, an artifact/env name and
#: the second step-type discriminator are the six interpolations the validator's seats carry.
_PLACEHOLDERS: dict[str, str] = {
    "chain": "<chain>",
    "index": "i",
    "position": "j",
    "key": "<key>",
    "name": "<name>",
    "extra": "<extra>",
}

#: Four functions name their interpolations differently from the default above: `_parse_chain`'s
#: `name` is the chain's (so `chains.<chain>`), `_parse_requires`' `index` is the second-level
#: index (`requires[j]`, contract §6), `_check_args_keys`' `name` is an `args:` key
#: (`args.<key>`) and `_check_script_artifacts`' `key` is an artifact name
#: (`script.artifacts.<name>`, contract §3.3).
_FUNCTION_PLACEHOLDERS: dict[str, dict[str, str]] = {
    "_parse_chain": {"name": "<chain>"},
    "_parse_requires": {"index": "j"},
    "_check_args_keys": {"name": "<key>"},
    "_check_script_artifacts": {"key": "<name>"},
}

#: The marker a message template uses for an interpolated hole.
_HOLE = "\x00"

#: The seats no table owns under requirement 1's ownership map, closed and never exemplary:
#: exactly the fourteen refusals listed here, each keyed by the same seat-plus-fragment pair a
#: row would use, each with a one-line pointer to where its rule is still documented in prose.
#: A site a table owns must not appear here (asserted below), and a validator site this list
#: does not own must have a row — the two sets partition :func:`_refusal_sites`.
EXEMPT_SITES: tuple[tuple[str, str], ...] = (
    # `chains:` itself is `docs/specs/target-repo-config.md`'s block shape, not a step type's (§2.2).
    ("chains", "must be a mapping of chain name to definition"),
    # The `chains:` mapping's key type is the same block contract (§2.2, `chains:`).
    ("chains", "a chain name must be a string"),
    # A chain is `inputs`/`steps` (§3 intro, §4.1) — no step type's table owns the chain map.
    ("chains.<chain>", "must be a mapping with `inputs`/`steps`"),
    # Unknown chain keys: §4.1's "every other key is refused at every level" (chain level).
    ("chains.<chain>", "unknown key `"),
    # Typed inputs are §4.1's, and none of the three step types owns an `inputs:` block.
    ("chains.<chain>.inputs", "must be a mapping of input name to"),
    ("chains.<chain>.inputs.<name>", "must be a mapping with `type` and an optional"),
    ("chains.<chain>.inputs.<name>", "unknown key `"),
    ("chains.<chain>.inputs.<name>", "type` must be one of"),
    ("chains.<chain>.inputs.<name>", ".default` must be a"),
    # The steps list and a step entry's mapping shape are §3's intro, not a per-type rule.
    ("chains.<chain>.steps", "must be a list of steps, got"),
    ("chains.<chain>.steps[i]", "must be a mapping, got"),
    # `_step_type`'s two branches of §3's "each step declares exactly one of" rule (§3 intro).
    ("chains.<chain>.steps[i]", "declares none of"),
    ("chains.<chain>.steps[i].<extra>", "declares more than one step type"),
    # The one call-site-guarded expansion: `_check_step_tokens` passes only values satisfying
    # `isinstance(value, str) and _looks_like_token(value)`, so a non-string `args` value is a
    # plain literal and never inspected (`test_an_args_literal_is_not_treated_as_a_token`);
    # "a workflow argument may be a plain literal" is §5.2's rule, and the `args`-seat rows
    # that *are* reachable on this seat are §5.2's own (form) and §3.3's (membership).
    ("chains.<chain>.steps[i].args", "must be a token string, got"),
)

#: Seeded property sweep: pytest only, no ``hypothesis`` (AGENTS.md "Tests"), so the sample is
#: the seed and there is no shrinking. ``numRuns`` is the pinned sample count.
CHAIN_CONTRACT_TABLE_PROPERTY_SEED = 20261209
CHAIN_CONTRACT_TABLE_PROPERTY_RUNS = 24


# --------------------------------------------------------------------------- #
# The validator's refusal sites, read from its AST
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class RefusalSite:
    """One ``Issue(ERROR, …)`` call site: its normalised seat and its message template."""

    seat: str
    message: str
    emitters: tuple[str, ...]


@dataclass(frozen=True)
class TableRow:
    """One documented row of one of the four tables."""

    section: str
    rule: str
    seat: str
    exit_code: str
    pinned_by: str


def _module_source() -> str:
    return (toolkit_root() / MODULE_REL).read_text(encoding="utf-8")


def _contract() -> str:
    return (toolkit_root() / CONTRACT_REL).read_text(encoding="utf-8")


def _render(node: ast.AST, env: dict[str, str], function: str) -> str:
    """Resolve a seat expression the way the contract prints it (f-string aware)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        table = dict(_PLACEHOLDERS)
        table.update(_FUNCTION_PLACEHOLDERS.get(function, {}))
        assert node.id in table, f"unmapped seat interpolation `{node.id}` in {function}"
        return table[node.id]
    assert isinstance(node, ast.JoinedStr), ast.dump(node)
    rendered: list[str] = []
    for part in node.values:
        if isinstance(part, ast.Constant):
            rendered.append(str(part.value))
        else:
            rendered.append(_render(part.value, env, function))
    return "".join(rendered)


def _template(node: ast.AST) -> str:
    """The message with every interpolated value replaced by :data:`_HOLE`."""
    assert isinstance(node, (ast.Constant, ast.JoinedStr)), ast.dump(node)
    if isinstance(node, ast.Constant):
        return str(node.value)
    template: list[str] = []
    for part in node.values:
        template.append(str(part.value) if isinstance(part, ast.Constant) else _HOLE)
    return "".join(template)


def _parameters(function: ast.FunctionDef) -> list[str]:
    return [argument.arg for argument in function.args.args + function.args.kwonlyargs]


def _assigns_source(function: ast.FunctionDef) -> bool:
    return any(
        isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id == "source"
        for node in ast.walk(function)
    )


def _refusal_sites() -> tuple[RefusalSite, ...]:
    """Every load-time ``Issue(ERROR, …)`` site, keyed by its normalised seat and template.

    Two things make this a *site* walk rather than a phrase check: the AST is read (a table-only
    rewrite cannot pass while the validator drifts), and a seat built from a bare ``source``
    parameter is expanded through its callers' concrete seats — which is how one
    ``_check_token`` branch becomes one site per caller seat. The walk starts at every
    module-level function that owns its seat, and every parametric one must be reached through
    a call site, so a refusal moved into an uncalled helper is still collected.
    """
    tree = ast.parse(_module_source())
    functions = {
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef)
    }
    parametric = {
        name
        for name, function in functions.items()
        if "source" in _parameters(function) and not _assigns_source(function)
    }
    found: dict[tuple[str, str], set[str]] = defaultdict(set)
    expanded: set[str] = set()
    walked: set[tuple[str, tuple[tuple[str, str], ...]]] = set()

    def walk(name: str, inherited: dict[str, str], trail: tuple[str, ...]) -> None:
        key = (name, tuple(sorted(inherited.items())))
        if key in walked:
            return
        walked.add(key)
        function = functions[name]
        env = dict(inherited)
        assignments = [
            node
            for node in ast.walk(function)
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        ]
        # `source`/`path` are resolved in definition order, and `path` is built from `source`;
        # two passes are enough for every current chain, four keeps the order honest.
        for _ in range(4):
            for node in assignments:
                try:
                    env[node.targets[0].id] = _render(
                        node.value, env, name
                    )
                except AssertionError:
                    continue

        for node in ast.walk(function):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
                continue
            callee = node.func.id
            if callee in parametric and callee != name:
                arguments = _parameters(functions[callee])
                position = arguments.index("source")
                value: ast.AST | None = None
                if position < len(node.args):
                    value = node.args[position]
                else:
                    for keyword in node.keywords:
                        if keyword.arg == "source":
                            value = keyword.value
                assert value is not None, ast.dump(node)
                expanded.add(callee)
                walk(
                    callee,
                    {"source": _render(value, env, name)},
                    trail + (callee,),
                )
                continue
            if not (
                callee == "Issue"
                and len(node.args) >= 3
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id == "ERROR"
            ):
                continue
            found[(_render(node.args[1], env, name), _template(node.args[2]))].add(
                " -> ".join(trail)
            )

    for name, function in functions.items():
        if name in parametric:
            continue
        walk(name, {}, (name,))
    assert parametric <= expanded, f"unreached parametric seat functions: {parametric - expanded}"
    return tuple(
        RefusalSite(seat=seat, message=message, emitters=tuple(sorted(emitters)))
        for (seat, message), emitters in sorted(found.items())
    )


# --------------------------------------------------------------------------- #
# The documented tables
# --------------------------------------------------------------------------- #


def _documented_rows() -> tuple[TableRow, ...]:
    """Parse the four ``| rule | seat | exit | pinned by |`` tables out of the contract."""
    contract = _contract()
    rows: list[TableRow] = []
    for section, heading, stop in SECTIONS:
        begin = contract.index(heading)
        block = contract[begin : contract.index(stop, begin)]
        lines = [line.strip() for line in block.splitlines()]
        headers = [
            index
            for index, line in enumerate(lines)
            if tuple(cell.strip() for cell in line.strip("|").split("|")) == TABLE_HEADER
        ]
        assert len(headers) == 1, f"{section} carries {len(headers)} refusal tables, not one"
        index = headers[0] + 2  # skip the header and its `|---|---|---|---|` separator
        while index < len(lines) and lines[index].startswith("|"):
            cells = [cell.strip() for cell in lines[index].strip("|").split("|")]
            assert len(cells) == len(TABLE_HEADER), (section, lines[index])
            rows.append(
                TableRow(
                    section=section,
                    rule=cells[0],
                    seat=cells[1].strip("`"),
                    exit_code=cells[2],
                    pinned_by=cells[3],
                )
            )
            index += 1
    return tuple(rows)


def _segments(template: str) -> list[tuple[str, str]]:
    """The template as alternating literal/hole segments (``hole`` segments carry '')."""
    parts = template.split(_HOLE)
    segments: list[tuple[str, str]] = []
    for index, literal in enumerate(parts):
        if literal:
            segments.append(("literal", literal))
        if index < len(parts) - 1:
            segments.append(("hole", ""))
    return segments


#: The shortest stretch of a message's **stable** (non-interpolated) text a `rule` cell must
#: quote inside the window it aligns with. A hole matches any text, so a fragment made only of
#: interpolated content (or anchored on one stray character) would fit every site on a seat —
#: `{reason}` in `_check_args_keys` is arbitrary, so the rule has to be anchored in a phrase.
STABLE_QUOTE = 4


def _fits(template: str, fragment: str) -> bool:
    """Whether ``fragment`` can be a window of a message the ``template`` generates.

    The template's interpolated holes match any concrete text; literal text must match exactly
    and in order, without skipping an interior literal run. A window may start and end inside a
    hole or mid-literal (a row quotes a phrase, not the whole message), and it must cover at
    least :data:`STABLE_QUOTE` contiguous literal characters — otherwise a fragment of pure
    interpolation text would identify any site on the seat.
    """
    if not fragment:
        return False
    segments = _segments(template)
    stable = STABLE_QUOTE

    @lru_cache(maxsize=None)
    def consume(index: int, offset: int, position: int, streak: int, best: int) -> bool:
        if position == len(fragment):
            return best >= stable
        if index >= len(segments):
            return False
        kind, text = segments[index]
        if kind == "hole":
            # Interpolated content is arbitrary, so it both absorbs any fragment text and
            # breaks the contiguous stable run the fragment has to quote.
            return any(
                consume(index + 1, 0, position + skipped, 0, min(best, stable))
                for skipped in range(len(fragment) - position + 1)
            )
        if offset == len(text):
            return consume(index + 1, 0, position, 0, min(best, stable))
        if text[offset] == fragment[position]:
            grown = streak + 1
            return consume(
                index, offset + 1, position + 1, grown, min(max(best, grown), stable)
            )
        return False

    # A window may start inside a hole or mid-literal: the fragment is a phrase, not the
    # whole message, so no prefix of the message has to be present.
    starts = [
        (index, 0) for index, (kind, _) in enumerate(segments) if kind == "hole"
    ]
    starts += [
        (index, offset)
        for index, (kind, text) in enumerate(segments)
        if kind == "literal"
        for offset in range(len(text))
        if text[offset] == fragment[0]
    ]
    return any(consume(index, offset, 0, 0, 0) for index, offset in starts)


def _matches(row: TableRow, site: RefusalSite) -> bool:
    """The seat-plus-fragment key: the seat must be exact and the fragment must fit."""
    return row.seat == site.seat and _fits(site.message, row.rule)


def _quotes_literal(template: str, fragment: str) -> bool:
    """Whether ``fragment`` is verbatim text of **one** literal run of the template."""
    return any(fragment in literal for literal in template.split(_HOLE))


def _exempt_sites(sites: tuple[RefusalSite, ...]) -> frozenset[RefusalSite]:
    """Resolve each closed exemption entry to the one site it identifies.

    The key is the same seat-plus-fragment pair a row uses, matched strictly against the
    message's stable literal text: an exemption exists to pin a site no table owns, so it may
    not borrow an interpolated name (which is how several rows deliberately share a site) —
    that would let one entry's prose fit a sibling site on the same seat.
    """
    resolved: set[RefusalSite] = set()
    for seat, fragment in EXEMPT_SITES:
        matched = [
            site
            for site in sites
            if site.seat == seat and _quotes_literal(site.message, fragment)
        ]
        assert len(matched) == 1, (
            f"exemption {seat} + {fragment!r} matches {len(matched)} sites, not one"
        )
        resolved.add(matched[0])
    return frozenset(resolved)


def _uncovered(
    sites: tuple[RefusalSite, ...],
    rows: tuple[TableRow, ...],
    exempt: frozenset[RefusalSite],
) -> tuple[RefusalSite, ...]:
    """Sites with no row for their seat-plus-fragment pair and no exemption entry."""
    return tuple(
        site
        for site in sites
        if site not in exempt and not any(_matches(row, site) for row in rows)
    )


def _sites_on(sites: tuple[RefusalSite, ...], seat: str) -> tuple[RefusalSite, ...]:
    return tuple(site for site in sites if site.seat == seat)


def _rows_on(
    rows: tuple[TableRow, ...], seat: str, section: str | None = None
) -> tuple[TableRow, ...]:
    return tuple(
        row
        for row in rows
        if row.seat == seat and (section is None or row.section == section)
    )


# --------------------------------------------------------------------------- #
# The tables' shape
# --------------------------------------------------------------------------- #


def test_each_of_the_four_sections_carries_exactly_one_refusal_table() -> None:
    """Requirement 1: one table per owned section, one row per load-time refusal.

    The four owning sections are §3.1–§3.3 and §5.2; every row states exit 2 (§10 is the sole
    authority for exit codes, so a row may never invent one) and names the pin that keeps it
    honest — the validator symbol or the test that would fail if the row and the validator
    disagreed.
    """
    rows = _documented_rows()
    assert {row.section for row in rows} == {section for section, _, _ in SECTIONS}
    # 18 workflow rows (C5.3 adds the two `gates` value/authority rows; 07-C8.4 adds the
    # `preflight` not-chain-dispatchable row), 2 gate rows, 20 script rows and 9 token-form
    # rows: requirement 1's map.
    assert len(rows) == 49, [(row.section, row.seat) for row in rows]
    for row in rows:
        assert row.exit_code == "2", row
        assert row.seat and row.seat.startswith("chains"), row
        assert row.rule and row.pinned_by, row
    counts = {
        section: len([row for row in rows if row.section == section])
        for section, _, _ in SECTIONS
    }
    assert counts == {"3.1": 18, "3.2": 2, "3.3": 20, "5.2": 9}, counts


def test_the_row_cells_are_distinct_within_a_seat() -> None:
    """Requirement 2: a seat may repeat, but never with the same distinguishing fragment."""
    rows = _documented_rows()
    seen: defaultdict[tuple[str, str], list[str]] = defaultdict(list)
    for row in rows:
        seen[(row.seat, row.rule)].append(row.section)
    duplicates = {key: sections for key, sections in seen.items() if len(sections) > 1}
    assert duplicates == {}


# --------------------------------------------------------------------------- #
# Direction (a): every documented row names a real refusal
# --------------------------------------------------------------------------- #


def test_every_documented_row_maps_to_a_real_refusal_site() -> None:
    """Requirement 3 direction (a): no phantom rows and no hand-paraphrased seats.

    Existence, never a bijection: several rows may share one site (the shared per-type
    unknown-key site, the three `_check_args_keys` kinds) and one row may cover a site all
    three step types reach, which is why the shared `id`/`requires` rows live only in §3.1.
    """
    rows = _documented_rows()
    sites = _refusal_sites()
    phantom = [
        (row.section, row.seat, row.rule)
        for row in rows
        if not any(_matches(row, site) for site in sites)
    ]
    assert phantom == []


def test_the_artifact_seat_rows_are_told_apart_by_the_rule_cell() -> None:
    """Requirement 3's hand-check: one seat, two rows, distinguished only by `rule`.

    `_check_script_artifacts` reports an artifact's **name** shape and its **value** on the
    same dotted seat, so the seat alone cannot tell them apart — the C5.2 run shipped without
    the name check exactly because the value rules were enumerated and the name rule was not.
    """
    rows = _documented_rows()
    sites = _sites_on(_refusal_sites(), "chains.<chain>.steps[i].script.artifacts.<name>")
    assert len(sites) == 2, [site.message for site in sites]
    seat_rows = _rows_on(rows, "chains.<chain>.steps[i].script.artifacts.<name>")
    assert len(seat_rows) == 2, [row.rule for row in seat_rows]
    for row in seat_rows:
        assert len([site for site in sites if _fits(site.message, row.rule)]) == 1, row
    assert any("name-shaped" in row.rule for row in seat_rows)
    assert any("relative path" in row.rule for row in seat_rows)


def test_the_unknown_output_key_rows_sit_on_both_consuming_seats() -> None:
    """§3.3: the `<step>.output.<key>` membership refusals are rows, on both seats.

    The unknown-`<step>.output` key rule is the other half of the C5.2 lesson: a token naming
    an undeclared artifact (or any output of a `workflow`/`gate` step) is refused at load, and
    because `_check_token` is seat-agnostic both `args` and `requires[j]` carry a row.
    """
    rows = _documented_rows()
    assert _rows_on(rows, "chains.<chain>.steps[i].args", "3.3")
    assert _rows_on(rows, "chains.<chain>.steps[i].requires[j]", "3.3")
    for fragment in (
        "names unknown artifact",
        "names the output of `workflow` step",
        "names the output of `gate` step",
    ):
        on_args = [
            row
            for row in _rows_on(rows, "chains.<chain>.steps[i].args")
            if fragment in row.rule
        ]
        on_requires = [
            row
            for row in _rows_on(rows, "chains.<chain>.steps[i].requires[j]")
            if fragment in row.rule
        ]
        assert len(on_args) == 1 and on_args[0].section == "3.3", (fragment, on_args)
        assert len(on_requires) == 1 and on_requires[0].section == "3.3", (fragment, on_requires)


# --------------------------------------------------------------------------- #
# Direction (b): every validator refusal has a row or a closed exemption
# --------------------------------------------------------------------------- #


def test_every_refusal_site_maps_to_a_row_or_a_closed_exemption() -> None:
    """Requirement 3 direction (b): a branch added without a row fails the suite.

    Sites are expanded through the call sites, so a dual-seat `_check_token` kind is two sites
    and needs two rows; the one key a call-site guard makes unreachable (a non-string token
    value on the `args` seat) is an exemption entry, never a row.
    """
    sites = _refusal_sites()
    exempt = _exempt_sites(sites)
    missing = _uncovered(sites, _documented_rows(), exempt)
    assert missing == (), [f"{site.seat} :: {site.message!r}" for site in missing]


def test_the_exemption_list_is_closed_and_owns_nothing_a_table_owns() -> None:
    """Requirement 3: the exemption's membership is closed, never exemplary.

    Exactly the fourteen sites no table owns under requirement 1's map: the chain-level seats,
    the input-level seats, the steps-list seat, the step-structure seat, `_step_type`'s two
    branches and the one guarded-away expansion. A site a table owns may not appear here, and
    every entry must be a site the map assigns to no table.
    """
    sites = _refusal_sites()
    exempt = _exempt_sites(sites)
    rows = _documented_rows()
    assert len(EXEMPT_SITES) == 14
    assert len(set(EXEMPT_SITES)) == 14, "an exemption entry is not unique"
    assert len(exempt) == 14
    owned = [site for site in exempt if any(_matches(row, site) for row in rows)]
    assert owned == [], [f"{site.seat} :: {site.message!r}" for site in owned]


def test_the_walker_and_the_parser_are_deterministic_and_read_only() -> None:
    """Purity: both sides are read from disk, never written, and repeat identically.

    The seeded sweep samples :func:`_refusal_sites` by index, so a nondeterministic order
    would make the pin depend on `ast.walk`'s incidental ordering; the contract is a tracked
    document this module only reads.
    """
    before = (_module_source(), _contract())
    assert _refusal_sites() == _refusal_sites()
    assert _documented_rows() == _documented_rows()
    assert (_module_source(), _contract()) == before


def test_the_guarded_non_string_kind_is_exempt_on_args_and_rowed_on_requires() -> None:
    """Requirement 1's `prompt-fixed:` rule: one row per caller seat, minus the guarded key.

    The `args` call site passes only values satisfying
    `isinstance(value, str) and _looks_like_token(value)`, so a non-string `args` value is a
    plain literal and the non-string-token-value kind can never surface on that seat — its sole
    row is the `requires[j]` one.
    """
    sites = _refusal_sites()
    exempt = _exempt_sites(sites)
    rows = _documented_rows()
    guarded = [
        site
        for site in sites
        if site.seat == "chains.<chain>.steps[i].args"
        and "must be a token string" in site.message
    ]
    assert len(guarded) == 1
    assert guarded[0] in exempt
    reachable = [
        site
        for site in sites
        if site.seat == "chains.<chain>.steps[i].requires[j]"
        and "must be a token string" in site.message
    ]
    assert len(reachable) == 1
    assert [row for row in rows if _matches(row, reachable[0])]


def test_the_dual_seat_token_kinds_carry_the_same_rows_on_both_seats() -> None:
    """Requirement 1: `_check_token` kinds surface on both caller seats, one row per seat.

    Matching is per site, so a dual-seat kind is two rows whose seat is the only difference.
    Every form kind and every membership kind therefore carries the same fragment set on
    `…args` as on `…requires[j]`; the one guarded kind has no `args` site to compare (its
    exemption entry carries that reasoning instead).
    """
    sites = _refusal_sites()
    rows = _documented_rows()
    exempt = _exempt_sites(sites)
    seats_by_message: defaultdict[str, set[str]] = defaultdict(set)
    for site in sites:
        seats_by_message[site.message].add(site.seat)
    # Only the two `_check_token` caller seats are a dual-seat kind; the `chains.<chain>` /
    # `chains.<chain>.inputs.<name>` pair shares a message template but is two exempted sites.
    caller_seats = {
        "chains.<chain>.steps[i].args",
        "chains.<chain>.steps[i].requires[j]",
    }
    dual = {
        message: seats
        for message, seats in seats_by_message.items()
        if seats == caller_seats
    }
    assert len(dual) == 8, sorted(dual)
    for message, seats in dual.items():
        sets: dict[str, frozenset[str]] = {}
        for seat in seats:
            site = next(
                found
                for found in sites
                if found.seat == seat and found.message == message
            )
            fragments = frozenset(
                row.rule
                for row in rows
                if row.seat == seat and _fits(message, row.rule)
            )
            if site in exempt:
                assert fragments == frozenset(), (seat, fragments)
                continue
            sets[seat] = fragments
        assert len(set(sets.values())) == 1, (message, sets)
        assert all(sets.values()), (message, sets)


# --------------------------------------------------------------------------- #
# The multi-row clusters: one row per closed kind
# --------------------------------------------------------------------------- #


def _unknown_key_fragment(step_type: str) -> str:
    """The per-type unknown-key row, derived from `STEP_KEYS` so it cannot be paraphrased."""
    allowlist = ", ".join(f"`{key}`" for key in STEP_KEYS[step_type])
    return f"for a `{step_type}` step; a `{step_type}` step declares only {allowlist}"


def test_the_shared_unknown_key_site_has_one_row_per_allowlist() -> None:
    """Requirement 1: the per-type unknown-key refusal is one site, two rows (§3.1, §3.2).

    The site's message interpolates `{step_type}` and the allowlist, so one site serves both
    rows; each row names its own allowlist, derived here from `STEP_KEYS` so a drifted row
    fails. §3.3 deliberately has no third row — the roadmap's script list omits the step-level
    keys, and requirement 1's map places the shared site in the first two tables only.
    """
    rows = _rows_on(_documented_rows(), "chains.<chain>.steps[i].<key>")
    assert {(row.section, row.rule) for row in rows} == {
        (section, _unknown_key_fragment(step_type))
        for section, step_type in (("3.1", "workflow"), ("3.2", "gate"))
    }


def test_the_args_key_site_has_one_row_per_reason_branch() -> None:
    """Requirement 1: `_check_args_keys`' three kinds all map to its one site.

    The site's message interpolates the whole `{reason}`, so the three rows are distinguished
    only by naming a concrete interpolation: a gate parameter, another engine-supplied name,
    and a keyword the workflow does not declare. The counts are pinned by removing any one row
    from the set (`test_dropping_the_rows_that_own_a_site_uncover_it` covers single-row sites;
    this cluster's site would otherwise stay covered).
    """
    rows = _rows_on(_documented_rows(), "chains.<chain>.steps[i].args.<key>")
    assert len(rows) == 3, [row.rule for row in rows]
    gate_parameter = [
        row
        for row in rows
        if "gate parameters" in row.rule
        and any(f"`{name}`" in row.rule for name in GATE_PARAMETERS)
    ]
    engine_supplied = [
        row
        for row in rows
        if "engine-supplied" in row.rule
        and any(
            f"`{name}`" in row.rule for name in ENGINE_SUPPLIED - GATE_PARAMETERS
        )
    ]
    unknown_keyword = [
        row for row in rows if "declares no such keyword parameter" in row.rule
    ]
    assert len(gate_parameter) == len(engine_supplied) == len(unknown_keyword) == 1
    assert {id(row) for row in gate_parameter + engine_supplied + unknown_keyword} == {
        id(row) for row in rows
    }


# --------------------------------------------------------------------------- #
# Non-vacuity: dropping the rows that own a site uncovers it
# --------------------------------------------------------------------------- #


def test_dropping_the_rows_that_own_a_site_uncover_it() -> None:
    """Seeded sweep (``seed``, ``numRuns`` pinned): coverage is sensitive at every site.

    For a sampled site, the union of the four tables plus the closed exemptions must own it,
    and dropping *all* rows that fit it must leave it uncovered. A table that merely listed
    plausible seats would pass direction (a) and fail this half.
    """
    sites = _refusal_sites()
    rows = _documented_rows()
    exempt = _exempt_sites(sites)
    rng = random.Random(CHAIN_CONTRACT_TABLE_PROPERTY_SEED)
    assert len(sites) >= CHAIN_CONTRACT_TABLE_PROPERTY_RUNS
    for _ in range(CHAIN_CONTRACT_TABLE_PROPERTY_RUNS):
        site = rng.choice(sites)
        owners = tuple(row for row in rows if _matches(row, site))
        if site in exempt:
            assert owners == (), site
            assert site in _uncovered(sites, rows, exempt - {site}), site
            continue
        assert owners, site
        remaining = tuple(row for row in rows if row not in owners)
        assert site in _uncovered(sites, remaining, exempt), site
