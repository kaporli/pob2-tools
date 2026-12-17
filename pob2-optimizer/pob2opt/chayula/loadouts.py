"""Exhaustive canonical tiny-world loadouts over a links.AvailabilityIndex (#152).

No scoring. Every combination of declared group options is screened, then
every exact-copy / uncut assignment is enumerated. Illegal worlds are returned
with reasons. Worlds whose only problems are stock, socket or Spirit shortfalls
carry them as repairable deficits for joint repair.

Uncut stock requires an explicitly checked candidate link. Callers must
supply the hypothetical cut gem to build_index in a separate uncut_index.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from itertools import product
from typing import Iterable, Mapping, Optional
from fractions import Fraction

from .links import ABSENT_FROM_IMPORT, EFFECT_PRESENT, LINK, AvailabilityIndex

UNCUT, MISSING = "<uncut>", "<missing>"


@dataclass(frozen=True)
class LocalSkill:
    """Externally supplied available skill and its grant metadata."""
    instance_id: str
    skill_id: str
    sockets: int = 0
    spirit: float = 0.0
    granting_instance_id: Optional[str] = None


@dataclass(frozen=True)
class Option:
    """One declared choice for a group. ``active_instance_id`` None leaves it empty."""
    active_instance_id: Optional[str]
    support_ids: tuple = ()
    spirit: Optional[float] = None  # None: use the skill's own Spirit
    cost: float = 0.0
    label: str = ""


@dataclass(frozen=True)
class Group:
    group_id: str
    options: tuple
    optional: bool = False


@dataclass(frozen=True)
class Restrictions:
    banned_supports: frozenset = frozenset()
    banned_skills: frozenset = frozenset()
    max_per_support: Mapping = field(default_factory=dict)
    max_per_skill: Mapping = field(default_factory=dict)


@dataclass(frozen=True)
class GroupPlan:
    group_id: Optional[str]  # None: implicit grantor group
    active_instance_id: str
    support_ids: tuple
    copies: tuple  # instance id, UNCUT or MISSING, aligned with support_ids
    sockets: int
    sockets_used: int
    spirit: float
    cost: float
    mode: str
    exclusions: tuple  # (support_id, support_instance_id, reasons)


@dataclass(frozen=True)
class World:
    key: tuple
    groups: tuple
    grant_chains: tuple  # (instance_id, grantors nearest first)
    deficits: tuple  # (kind, id, amount)
    spirit: float
    cost: float

    def effective_links(self, index, uncut_index=None):
        """Project assigned links with observed nonzero effects for evaluation.

        Deficit worlds are proposals for repair. Never evaluate them directly.
        A known effect still requires combat-specific activation checks.
        """
        if self.deficits:
            raise ValueError("unrepaired loadout")
        stock = {(e.active_instance_id, e.support_id, e.support_instance_id): e
                 for e in index.links}
        cuts = {(e.active_instance_id, e.support_id): e
                for e in uncut_index.links} if uncut_index else {}
        for plan in self.groups:
            for sid, copy in zip(plan.support_ids, plan.copies):
                key = plan.active_instance_id, sid
                entry = cuts[key] if copy == UNCUT else stock[(*key, copy)]
                if entry.effect_state == EFFECT_PRESENT:
                    yield entry


@dataclass(frozen=True)
class Result:
    worlds: tuple
    rejected: tuple  # (key, reasons)


EMPTY = Option(None)


def _chain(iid, skills):
    out, cur = [], skills[iid].granting_instance_id
    while cur is not None:
        if cur not in skills:
            return tuple(out), f"grant_missing:{cur}"
        if cur == iid or cur in out:
            return tuple(out), f"grant_cycle:{cur}"
        out.append(cur)
        cur = skills[cur].granting_instance_id
    return tuple(out), None


def _limits(counts, banned, maxima, kind):
    why = []
    for k, n in sorted(counts.items()):
        if k in banned:
            why.append(f"banned_{kind}:{k}")
        if n > maxima.get(k, n):
            why.append(f"{kind}_limit:{k}")
    return why


def _screen(picked, skills, pairs, required, rs, unavailable, cuts):
    """Return (reasons, candidates, active ids, grant chains) for one option choice."""
    why, cands, chains = [], {}, {}
    ids = [o.active_instance_id for _, o in picked]
    if len(set(ids)) != len(ids):
        why.append("duplicate_active_instance")
    why += [f"unknown_instance:{i}" for i in sorted(set(ids) | set(required)) if i not in skills]
    if why:
        return why, cands, set(), chains
    active = set(ids)
    for i in ids:
        chain, err = _chain(i, skills)
        active.update(chain)
        if err:
            why.append(err)
    for i in sorted(active):
        chains[i] = _chain(i, skills)[0]
        if i in unavailable:
            why.append(f"unavailable_active:{i}:{unavailable[i]}")
    why += [f"required_missing:{r}" for r in sorted(set(required) - active)]
    why += _limits(Counter(skills[i].skill_id for i in active), rs.banned_skills,
                   rs.max_per_skill, "skill")
    why += _limits(Counter(s for _, o in picked for s in o.support_ids),
                   rs.banned_supports, rs.max_per_support, "support")
    for _, o in picked:
        act = o.active_instance_id
        if len(set(o.support_ids)) != len(o.support_ids):
            why.append(f"duplicate_support:{act}")
        for s in sorted(set(o.support_ids)):
            es = pairs.get((act, s), [])
            copies = tuple(sorted(e.support_instance_id for e in es if e.status == LINK))
            can_cut = (act, s) in cuts
            ok = bool(copies) or can_cut or any(e.reasons == (ABSENT_FROM_IMPORT,) for e in es)
            if not ok:
                reasons = sorted({r for e in es for r in e.reasons}) or ["not_in_index"]
                why.append(f"unavailable:{act}:{s}:{','.join(reasons)}")
            cands[(act, s)] = (copies, can_cut)
    return why, cands, active, chains


def _assign(demands, cands, uncut, total):
    """Yield every exact-copy / uncut / missing assignment, aligned with demands."""
    def go(i, used, left, acc):
        if i == len(demands):
            yield tuple(acc)
            return
        key = demands[i]
        copies, ok = cands[key]
        free = [c for c in copies if c not in used]
        can_cut = ok and left.get(key[1], 0) > 0 and acc.count(UNCUT) < total
        for c in free:
            yield from go(i + 1, used | {c}, left, acc + [c])
        if can_cut:
            yield from go(i + 1, used, {**left, key[1]: left[key[1]] - 1}, acc + [UNCUT])
        if not free and not can_cut:
            yield from go(i + 1, used, left, acc + [MISSING])
    yield from go(0, frozenset(), dict(uncut), [])


def _world(picked, active, chains, skills, pairs, demands, assign, socket_costs, cut_cost,
           spirit_limit):
    got = dict(zip(demands, assign))
    plans, deficits = [], Counter()
    explicit = set()
    for g, o in picked:
        act, sk = o.active_instance_id, skills[o.active_instance_id]
        explicit.add(act)
        sups = tuple(sorted(o.support_ids))
        copies = tuple(got[(act, s)] for s in sups)
        used = sum(socket_costs.get((act, s, copy), 1) for s, copy in zip(sups, copies))
        if used > sk.sockets:
            deficits[("sockets", act)] += used - sk.sockets
        for s, c in zip(sups, copies):
            if c == MISSING:
                deficits[("support_stock", s)] += 1
        cost = _amount(o.cost) + sum(_amount(cut_cost.get(s, 0)) for s, c in zip(sups, copies) if c == UNCUT)
        excl = tuple(sorted((s, e.support_instance_id or "", e.reasons) for s in sups
                            for e in pairs.get((act, s), []) if e.status != LINK))
        plans.append(GroupPlan(g.group_id, act, sups, copies, sk.sockets, used,
                               _amount(sk.spirit if o.spirit is None else o.spirit), cost, o.label, excl))
    for i in sorted(active - explicit):
        plans.append(GroupPlan(None, i, (), (), skills[i].sockets, 0, _amount(skills[i].spirit), 0, "", ()))
    spirit = sum(p.spirit for p in plans)
    if spirit > spirit_limit:
        deficits[("spirit", "")] = spirit - spirit_limit
    plans.sort(key=lambda p: p.active_instance_id)
    key = tuple((p.active_instance_id, p.mode, tuple(zip(p.support_ids, p.copies)),
                 p.spirit, p.cost) for p in plans)
    return World(key, tuple(plans), tuple((i, c) for i, c in sorted(chains.items()) if c),
                 tuple((k, i, n) for (k, i), n in sorted(deficits.items())), spirit,
                 sum(p.cost for p in plans))


def _amount(value):
    if isinstance(value, bool):
        raise ValueError("invalid cost")
    result = Fraction(str(value))
    if result < 0:
        raise ValueError("negative cost")
    return result


def enumerate_loadouts(index: AvailabilityIndex, groups: Iterable[Group],
                       skills: Iterable[LocalSkill], *, required: Iterable[str] = (),
                       uncut: Optional[Mapping[str, int]] = None,
                       cut_cost: Optional[Mapping[str, float]] = None,
                       uncut_index: Optional[AvailabilityIndex] = None,
                       uncut_total: Optional[int] = None,
                       restrictions: Restrictions = Restrictions(),
                       spirit_limit: float = math.inf,
                       allow_deficits: bool = True) -> Result:
    """Return all unique canonical worlds, plus every rejected choice with reasons."""
    groups, skill_list = sorted(groups, key=lambda g: g.group_id), list(skills)
    smap = {s.instance_id: s for s in skill_list}
    if len(smap) != len(skill_list) or len({g.group_id for g in groups}) != len(groups):
        raise ValueError("duplicate instance or group id")
    if any(not g.group_id or not (g.options or g.optional) for g in groups):
        raise ValueError("empty group identifier or mandatory domain")
    required = frozenset(required)
    uncut, cut_cost, socket_costs = uncut or {}, cut_cost or {}, {}
    total = sum(uncut.values()) if uncut_total is None else uncut_total
    for limit in [total, *uncut.values(), *restrictions.max_per_support.values(),
                  *restrictions.max_per_skill.values()]:
        if type(limit) is not int or limit < 0:
            raise ValueError("invalid inventory or limit")
    if spirit_limit != math.inf:
        spirit_limit = _amount(spirit_limit)
    access = {sk.instance_id: (sk, via, reason) for sk, via, reason in index.active}
    unavailable = {}
    for iid, local in smap.items():
        if iid not in access:
            raise ValueError("skill missing from index")
        sk, via, reason = access[iid]
        if (sk.skill_id, via, sk.sockets) != (local.skill_id, local.granting_instance_id, local.sockets):
            raise ValueError("inconsistent active metadata")
        if reason:
            unavailable[iid] = reason
    cuts = set()
    if uncut_index is not None:
        if index.active != uncut_index.active:
            raise ValueError("inconsistent uncut skill access")
        for e in uncut_index.links:
            key = e.active_instance_id, e.support_id
            if key in cuts:
                raise ValueError("ambiguous uncut template")
            cuts.add(key)
            socket_costs[(*key, UNCUT)] = e.socket_cost
    pairs: dict = {}
    for e in index.entries:
        if e.support_instance_id in (MISSING, UNCUT):
            raise ValueError("reserved support copy ID")
        pairs.setdefault((e.active_instance_id, e.support_id), []).append(e)
        socket_costs[e.active_instance_id, e.support_id, e.support_instance_id] = e.socket_cost
    choices = [tuple(g.options) + ((EMPTY,) if g.optional else ()) for g in groups]
    worlds: dict = {}
    rejected: dict = {}
    for combo in product(*choices):
        if any(o.active_instance_id is None and (not g.optional or o != EMPTY)
               for g, o in zip(groups, combo)):
            raise ValueError("invalid empty group")
        picked = [(g, o) for g, o in zip(groups, combo) if o.active_instance_id is not None]
        why, cands, active, chains = _screen(picked, smap, pairs, required, restrictions, unavailable, cuts)
        if why:
            key = tuple(sorted((o.active_instance_id, tuple(sorted(o.support_ids)))
                               for _, o in picked))
            rejected.setdefault(("invalid", key), tuple(sorted(why)))
            continue
        demands = [(o.active_instance_id, s) for _, o in picked for s in sorted(o.support_ids)]
        for assign in _assign(demands, cands, uncut, total):
            w = _world(picked, active, chains, smap, pairs, demands, assign, socket_costs,
                       cut_cost, spirit_limit)
            if w.deficits and not allow_deficits:
                rejected.setdefault(("deficit", w.key), tuple(f"deficit:{k}:{i}" for k, i, _ in w.deficits))
            else:
                worlds.setdefault(w.key, w)
    return Result(tuple(worlds[k] for k in sorted(worlds)),
                  tuple(sorted(rejected.items())))
