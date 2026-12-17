"""Availability index of local skill-support links (#151).

Pure and typed: no scoring, no global socket reservation. Every declared
catalog pair is accounted for exactly once per active instance and support
copy, as a link, an exclusion or an unresolved entry.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Iterable, Mapping, Optional

PATCH_UNKNOWN = "patch_unknown"
GRANT_MISSING = "grant_missing"
GRANTOR_UNAVAILABLE = "grantor_unavailable"
CATALOG_INCOMPATIBLE = "catalog_incompatible"
INCOMPATIBLE_TAG = "incompatible_tag"
LEVEL_TOO_LOW = "level_too_low"
TIER_EXCEEDED = "tier_exceeded"
TOO_FEW_SOCKETS = "too_few_sockets"
PATCH_RESTRICTED = "patch_restricted"
NO_ACTIVE_INSTANCE = "no_active_instance"
ABSENT_FROM_IMPORT = "absent_from_import"

LINK, EXCLUDED, UNRESOLVED = "link", "excluded", "unresolved"
EFFECT_PRESENT, EFFECT_ZERO, EFFECT_MISSING = "present", "zero", "missing"


@dataclass(frozen=True)
class Grant:
    """Something that grants a skill. ``via`` is the granting skill instance, if any."""
    grant_id: str
    source: str = "item"
    via: Optional[str] = None


@dataclass(frozen=True)
class Skill:
    """One active or triggered skill instance. Names may repeat; instance_id may not."""
    instance_id: str
    skill_id: str
    name: str = ""
    level: int = 1
    tags: frozenset = frozenset()
    sockets: int = 0
    tier_limit: Optional[int] = None
    grant_id: Optional[str] = None
    patches_blocked: frozenset = frozenset()


@dataclass(frozen=True)
class Support:
    """One support gem copy in stock. ``effect`` None means the effect is missing."""
    instance_id: str
    support_id: str
    name: str = ""
    level: int = 1
    min_skill_level: int = 0
    tier: int = 1
    socket_cost: int = 1
    excluded_tags: frozenset = frozenset()
    effect: Optional[Mapping[str, float]] = None
    imported: bool = True
    patches_blocked: frozenset = frozenset()


@dataclass(frozen=True)
class CatalogPair:
    """A declared catalog pair; ``compatible`` is the catalog's supportedBy answer."""
    active_skill_id: str
    support_id: str
    compatible: bool = True


def pairs_from_coverage(coverage: Mapping, support_effect_ids: Iterable[str]):
    """Adapt catalog.supports.skill_coverage using exact granted effect IDs.

    Declare only support effects from that same complete export. An engine
    error is not evidence that the effect is incompatible.
    """
    if coverage["issues"]:
        raise ValueError("unresolved catalog coverage")
    active = coverage["granted_skill_entity_id"]
    allowed = set(coverage["supported_by_effect_ids"])
    ids = set(support_effect_ids)
    _check_ids(active, *allowed, *ids)
    return tuple(CatalogPair(active, sid, sid in allowed) for sid in sorted(ids))


@dataclass(frozen=True)
class Entry:
    status: str
    pair_id: str
    active_skill_id: str
    support_id: str
    active_instance_id: Optional[str] = None
    support_instance_id: Optional[str] = None
    required_skill_id: Optional[str] = None
    granting_skill_id: Optional[str] = None
    effect_state: Optional[str] = None
    reasons: tuple = ()
    imported: Optional[bool] = None
    granting_instance_id: Optional[str] = None
    socket_cost: int = 1


@dataclass(frozen=True)
class AvailabilityIndex:
    entries: tuple
    # Active availability is independent of whether any support can link.
    # Include zero-socket grantors and unsupported actives in the audit.
    active: tuple = ()

    def _of(self, status: str) -> tuple:
        return tuple(e for e in self.entries if e.status == status)

    @property
    def links(self) -> tuple:
        return self._of(LINK)

    @property
    def excluded(self) -> tuple:
        return self._of(EXCLUDED)

    @property
    def unresolved(self) -> tuple:
        return self._of(UNRESOLVED)


def effect_state(effect: Optional[Mapping[str, float]]) -> str:
    """Missing (None) is distinct from a known effect that is empty or all zero."""
    if effect is None:
        return EFFECT_MISSING
    return EFFECT_ZERO if not any(effect.values()) else EFFECT_PRESENT


def _ancestry(skill, skills, grants):
    seen = set()
    blocked = set()
    while True:
        seen.add(skill.instance_id)
        blocked.update(skill.patches_blocked)
        if skill.grant_id is None:
            return None, blocked
        grant = grants.get(skill.grant_id)
        if grant is None:
            return (GRANT_MISSING if len(seen) == 1 else GRANTOR_UNAVAILABLE), blocked
        if grant.via is None:
            return None, blocked
        if grant.via in seen or grant.via not in skills:
            return GRANTOR_UNAVAILABLE, blocked
        skill = skills[grant.via]


def _check_ids(*ids):
    if any(not isinstance(i, str) or not i.strip() for i in ids):
        raise ValueError("expected nonempty identifier")


def _counts(minimum, *values):
    if any(type(n) is not int or n < minimum for n in values):
        raise ValueError("invalid level, tier or socket count")


def build_index(skills: Iterable[Skill], grants: Iterable[Grant],
                supports: Iterable[Support], catalog: Iterable[CatalogPair],
                patch: Optional[str] = None) -> AvailabilityIndex:
    skills, supports = list(skills), list(supports)
    by_id = {s.instance_id: s for s in skills}
    if len(by_id) != len(skills):
        raise ValueError("duplicate skill instance_id")
    grants = list(grants)
    grant_map = {g.grant_id: g for g in grants}
    if len(grant_map) != len(grants):
        raise ValueError("duplicate grant")
    if len({s.instance_id for s in supports}) != len(supports):
        raise ValueError("duplicate support instance")
    for grant in grants:
        _check_ids(grant.grant_id, grant.source)
        if grant.via is not None or grant.source == "skill":
            _check_ids(grant.via)
    if patch is not None:
        _check_ids(patch)
    stock: dict[str, list[Support]] = {}
    for sup in supports:
        _check_ids(sup.support_id, sup.instance_id)
        _counts(1, sup.level, sup.tier, sup.socket_cost)
        _counts(0, sup.min_skill_level)
        if sup.effect is not None and any(type(v) not in (int, float) or not math.isfinite(v)
                                          for v in sup.effect.values()):
            raise ValueError("invalid effect")
        stock.setdefault(sup.support_id, []).append(sup)
    instances: dict[str, list[Skill]] = {}
    for s in skills:
        _check_ids(s.instance_id, s.skill_id)
        if s.grant_id is not None:
            _check_ids(s.grant_id)
        _counts(1, s.level)
        _counts(0, s.sockets)
        if s.tier_limit is not None:
            _counts(0, s.tier_limit)
        instances.setdefault(s.skill_id, []).append(s)

    pairs = {}
    for pair in catalog:
        key = pair.active_skill_id, pair.support_id
        _check_ids(*key)
        if type(pair.compatible) is not bool or pairs.setdefault(key, pair) != pair:
            raise ValueError("unknown or conflicting compatibility")
    entries = []
    for key, pair in sorted(pairs.items()):
        acts = sorted(instances.get(pair.active_skill_id, ()), key=lambda s: s.instance_id)
        if not acts:
            entries.append(Entry(UNRESOLVED, json.dumps((*key, None, None)), *key,
                                 reasons=(NO_ACTIVE_INSTANCE,)))
            continue
        copies = sorted(stock.get(pair.support_id, ()), key=lambda s: s.instance_id)
        for act in acts:
            grant_issue, blocked = _ancestry(act, by_id, grant_map)
            for sup in copies or [None]:
                reasons = []
                if grant_issue:
                    reasons.append(grant_issue)
                if not pair.compatible:
                    reasons.append(CATALOG_INCOMPATIBLE)
                if sup is not None:
                    if sup.excluded_tags & act.tags:
                        reasons.append(INCOMPATIBLE_TAG)
                    if act.level < sup.min_skill_level:
                        reasons.append(LEVEL_TOO_LOW)
                    if act.tier_limit is not None and sup.tier > act.tier_limit:
                        reasons.append(TIER_EXCEEDED)
                    if act.sockets < sup.socket_cost:
                        reasons.append(TOO_FEW_SOCKETS)
                restrictions = blocked.union(sup.patches_blocked) if sup else blocked
                if patch in restrictions:
                    reasons.append(PATCH_RESTRICTED)
                status = EXCLUDED if reasons else LINK
                if not sup and pair.compatible:
                    reasons.append(ABSENT_FROM_IMPORT)
                    if status == LINK:
                        status = UNRESOLVED
                if restrictions and patch is None:
                    reasons.append(PATCH_UNKNOWN)
                    if status == LINK:
                        status = UNRESOLVED
                grant = grant_map.get(act.grant_id) if act.grant_id else None
                via = by_id.get(grant.via) if grant and grant.via else None
                sup_id = sup.instance_id if sup else None
                entries.append(Entry(
                    status, json.dumps((*key, act.instance_id, sup_id)),
                    pair.active_skill_id, pair.support_id,
                    active_instance_id=act.instance_id, support_instance_id=sup_id,
                    required_skill_id=act.skill_id,
                    granting_skill_id=via.skill_id if via else None,
                    effect_state=None if reasons or sup is None else effect_state(sup.effect),
                    reasons=tuple(reasons), imported=sup.imported if sup else None,
                    granting_instance_id=grant.via if grant else None,
                    socket_cost=sup.socket_cost if sup else 1))
    active = []
    for skill in sorted(skills, key=lambda x: x.instance_id):
        issue, blocked = _ancestry(skill, by_id, grant_map)
        grant = grant_map.get(skill.grant_id)
        if not issue and blocked and (patch is None or patch in blocked):
            issue = PATCH_UNKNOWN if patch is None else PATCH_RESTRICTED
        active.append((skill, grant.via if grant else None, issue))
    return AvailabilityIndex(tuple(entries), tuple(active))
