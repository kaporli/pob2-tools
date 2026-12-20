"""Base-cost model for primary effects with one explicit flat Mana component.

A binding authorizes a synthetic payment only. Skill eligibility, modifiers,
damage and timing remain outside this model.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import islice
from types import MappingProxyType

from ..domain.identity import content_hash
from .encounter import Action, Result, simulate
from .periodic import UnsupportedEffect
from .events import DEFAULT_MAX_EVENTS, EventLimitExceeded

RULE = "base-flat-mana/1"
SCHEMA = "catalog.skill_costs/1"
SCHEMAS = (SCHEMA, "catalog.skill_costs/2")  # /2 (#313) adds the additional effects of gems


@dataclass(frozen=True)
class Binding:
    effect_id: str
    level: int
    level_row: int
    amount: int
    rate_per_minute: int | None = None


@dataclass(frozen=True)
class Replay:
    status: str
    gaps: tuple[str, ...]
    result: Result | None
    bindings: tuple[Binding, ...]
    snapshot_hash: str | None = None
    rule: str = RULE


def _isint(v, low):
    return type(v) is int and v >= low


def _index(snapshot, expected_hash, *, allow_rate=False):
    if not isinstance(snapshot, dict):
        raise ValueError("snapshot is not a mapping")
    if content_hash(snapshot) != expected_hash:
        raise ValueError("snapshot hash does not match expected hash")
    if snapshot.get("schema") not in SCHEMAS:
        raise ValueError("unsupported snapshot schema %r" % (snapshot.get("schema"),))
    levels, links = snapshot.get("levels"), snapshot.get("links")
    if not isinstance(levels, list) or not levels:
        raise ValueError("snapshot has no level rows")
    if not isinstance(links, list):
        raise ValueError("snapshot links are not a list")
    if snapshot.get("levels_sha256") != content_hash(levels):
        raise ValueError("levels_sha256 does not match levels")
    primary, owners = {}, {}
    for link in links:
        if not isinstance(link, dict):
            raise ValueError("invalid catalog link")
        eid, ref, support = link.get("effect_id"), link.get("effect_row"), link.get("support")
        if not isinstance(eid, str) or not eid or not _isint(ref, 0) or type(support) is not bool:
            raise ValueError("invalid primary effect")
        if primary.setdefault(eid, (ref, support)) != (ref, support) or owners.setdefault(ref, eid) != eid:
            raise ValueError("conflicting primary links")
    index, seen = {}, set()
    for i, row in enumerate(levels):
        if not isinstance(row, dict):
            raise ValueError("invalid level row")
        eid, level = row.get("effect_id"), row.get("level")
        ref, source = row.get("effect_row"), row.get("level_row")
        if (not _isint(ref, 0) or not _isint(source, 0) or not _isint(level, 1)
                or not isinstance(eid, str) or owners.get(ref) != eid):
            raise ValueError(f"unresolved level row {i}")
        key = (eid, level)
        if key in index or source in seen:
            raise ValueError("duplicate catalog level or source row")
        seen.add(source)
        comps = row.get("components")
        if primary[eid][1]:
            index[key] = "support effect"
        elif not isinstance(comps, list) or not comps:
            index[key] = "missing payment components"
        else:
            amounts = {}
            units = {"Mana": 1, "ManaPerMinute": 60} if allow_rate else {"Mana": 1}
            for component in comps:
                if not isinstance(component, dict):
                    index[key] = "invalid cost component"
                    break
                name = component.get("type_id")
                if (not isinstance(name, str) or name not in units or name in amounts
                        or not _isint(component.get("type_row"), 0)
                        or not _isint(component.get("divisor"), 1)
                        or component["divisor"] != units[name]
                        or not _isint(component.get("amount"), 0)):
                    index[key] = "unsupported cost type, unit or amount"
                    break
                amounts[name] = component["amount"]
            else:
                index[key] = Binding(eid, level, source, amounts.get("Mana", 0),
                                     amounts.get("ManaPerMinute"))
    return MappingProxyType(index)


def _bind(index, reqs):
    actions, bindings = [], []
    for n, req in enumerate(reqs):
        if not isinstance(req, (tuple, list)) or len(req) != 2:
            raise ValueError("request %d is not an (Action, level) pair" % n)
        action, level = req
        if not isinstance(action, Action):
            raise ValueError("request %d: not an Action" % n)
        if not _isint(level, 1):
            raise ValueError("request %d: invalid level %r" % (n, level))
        if (not _isint(action.cost, 0) or action.cost != 0
                or not _isint(action.mana_per_minute, 0) or action.mana_per_minute):
            raise ValueError("request %d: cost override %r not allowed" % (n, action.cost))
        binding = index.get((action.skill, level), "missing level")
        if isinstance(binding, str):
            raise ValueError(f"request {n}: {action.skill!r} level {level}: {binding}")
        actions.append(replace(action, cost=binding.amount))
        bindings.append(binding)
    return actions, tuple(bindings)


class CatalogReplay:
    """Validate a pinned snapshot once for repeated independent encounters."""

    def __init__(self, snapshot, expected_hash):
        self._index = _index(snapshot, expected_hash)
        self._hash = expected_hash

    def run(self, actor, targets, requests, limit_us, *, max_events=DEFAULT_MAX_EVENTS) -> Replay:
        if not _isint(max_events, 1):
            raise ValueError("invalid max_events: %r" % (max_events,))
        reqs = list(islice(requests, max_events + 1))
        if len(reqs) > max_events:
            raise EventLimitExceeded("request count exceeds event budget")
        try:
            actions, bindings = _bind(self._index, reqs)
        except (ValueError, TypeError) as exc:
            return Replay("unsupported", (str(exc),), None, ())
        try:
            result = simulate(actor, targets, actions, limit_us, max_events=max_events)
        except UnsupportedEffect as exc:
            return Replay("unsupported", (str(exc),), None, ())
        return Replay("modeled", (), result, bindings, self._hash)


def replay(snapshot, expected_hash, actor, targets, requests, limit_us, *,
           max_events=DEFAULT_MAX_EVENTS) -> Replay:
    """Bind the whole script before applying any payment or damage."""
    try:
        catalog = CatalogReplay(snapshot, expected_hash)
    except (ValueError, TypeError) as exc:
        return Replay("unsupported", (str(exc),), None, ())
    return catalog.run(actor, targets, requests, limit_us, max_events=max_events)
