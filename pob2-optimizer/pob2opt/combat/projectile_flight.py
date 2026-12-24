"""Projectile flight by the client's own order (#361, opt-in): split, pierce, fork, chain, return, and independent shotgun projectiles.
The rules of `ClientScorer.score_delivery` for a contact use of a projectile skill whenever the scorer has the action stats snapshot (`from_client` loads
it with the delivery hash); an area use and declared paths or chain ranges keep `combat.delivery`.
See docs/specs/action-rules.md.

Executable rules (static analysis, build 27491293, RVAs, no code kept):
* Hit record. A projectile holds a record with two sorted lists of target ids (0x1d01c80): one for the way out and one for the
  return. Without `projectiles_can_shotgun` the projectiles of a use share one record, so a target takes one hit of the use on the way
  out and one on the return. With it each projectile gets its own record and a fork or split child a copy of its parent's (getter
  0x1d0d5b0, vtable slot 0x9a0, read at 0x1d078b6, 0x1d098c7 and 0x1d0a5c5): the projectiles are independent, each with its own
  pierce, fork and chain budget.
* Order on a hit: split (0x1cfb159; once per projectile), pierce (0x1cfcb40), fork (0x1d04b70), chain (0x1d04fa0, 0x1d04d20), return
  (0x1d05240). The first that applies is taken. At the end of its travel a projectile only returns.
* The pierce, fork and chain rolls of a use are made once and copied to every projectile (0x1cf3390, copy 0x1cf23f0). The extra projectile when
  forking is rolled at each fork (0x1d022c0): 3 projectiles instead of 2.
* Pierce (0x1cfcb40): the chance not to pierce is rolled at each hit first, then `returning_projectiles_always_pierce` on the way
  back, always pierce, the chance against a target within 3 metres, then the number of targets left to pierce.
* Return (0x1d05240): never with `projectiles_cannot_return`; else with `projectiles_return`, `attack_projectiles_return` (attacks),
  `attack_projectiles_return_after_piercing_X_times` (attacks, targets pierced so far at least X), or the roll of `projectile_return_%_chance`.
  A projectile returns once. The target it ended on is entered in the return list, so the way back does not hit it.
* Terrain chain: `projectile_chance_to_chain_1_extra_time_from_terrain_%` is rolled per projectile (0x1d01640).

**Model choices.** Targets are met primary first, then by distance from the primary (name breaks a tie): the ceiling of the skill, no
geometry of the paths. Split children aim at different unhit targets within the client's split range of the target hit, and a child
without one is lost. A projectile flies over the targets its siblings already hit. The way back crosses the targets of the way out, hit or flown over,
in reverse. `Scenario.connecting` states how many projectiles
of a use meet the layout; the others meet terrain when `misses_meet_terrain`, and one that chains from it then meets the layout.
"""
from __future__ import annotations

from dataclasses import dataclass, fields, replace
from fractions import Fraction
from math import comb, hypot

from . import delivery, geometry, projectile_count

READER = "projectile flight (opt-in, score_delivery)"
SPLIT, RETURN, AFTER = "projectile_number_to_split", "projectile_return_%_chance", "attack_projectiles_return_after_piercing_X_times"
NOT_PIERCE, NEAR = "projectile_chance_to_not_pierce_%", "projectile_chance_to_piece_vs_enemies_within_3m_distance_of_player"
TERRAIN = "projectile_chance_to_chain_1_extra_time_from_terrain_%"
SUMS = (SPLIT, RETURN, NOT_PIERCE, NEAR, TERRAIN)
FLAGS = ("projectiles_cannot_split", "projectiles_return", "attack_projectiles_return", "projectiles_cannot_return",
         "returning_projectiles_always_pierce", "modifiers_to_number_of_projectiles_instead_apply_to_splitting")
STATS = SUMS + (AFTER,) + FLAGS[:-1]
NEAR_UNITS = 30  # 3 metres, 10 units per metre (the client's unit of the geometry model)
MAX_PROJECTILES = 40


@dataclass(frozen=True)
class Scenario(delivery.Scenario):
    """`combat.delivery.Scenario` for a contact use, plus: connecting: how many projectiles of a use meet the layout (None: all);
    misses_meet_terrain: the others hit terrain within their range."""

    connecting: int | None = None
    misses_meet_terrain: bool = False

    def __post_init__(self):
        super().__post_init__()
        if self.mode == "area":
            raise ValueError("a flight scenario is for contact uses")
        if self.paths is not None or self.chain_range_units is not None:
            raise ValueError("the flight model takes no paths and no chain range (it is a ceiling)")
        if self.connecting is not None and (type(self.connecting) is not int or self.connecting < 0):
            raise ValueError("connecting: a whole number of projectiles")


def of(scenario, types):
    """The scenario as a `Scenario` of this module, None for a use the flight does not cover: an area use, or declared paths."""
    if isinstance(scenario, Scenario):
        return scenario
    if "Projectile" not in types or scenario.mode == "area" or scenario.paths is not None or scenario.chain_range_units is not None:
        return None
    return Scenario(**{f.name: getattr(scenario, f.name) for f in fields(delivery.Scenario)})


@dataclass(frozen=True)
class Budget:
    """What every projectile of a use carries. Chances are Fractions in 0..1."""

    pierce: int = 0
    forks: int = 0
    chains: int = 0
    split: int = 0
    always: bool = False
    fork_extra: Fraction = Fraction(0)
    not_pierce: Fraction = Fraction(0)
    near: Fraction = Fraction(0)
    returns: Fraction = Fraction(0)   # chance to return
    after: int | None = None          # returns after this many targets pierced
    return_always_pierce: bool = False


@dataclass(frozen=True)
class _P:
    """A projectile in flight. path: targets met on the way out, in order; aim: the target a split child aims at."""

    pierce: int
    chains: int
    pierced: int = 0
    forked: int = 0
    split: bool = False
    back: bool = False
    path: tuple = ()
    aim: object = None


def fly(order, near, within, budget, count, shotgun):
    """{target: expected hits} of `count` projectiles on targets met in `order`. near: targets the close-range pierce chance covers;
    within: {target: targets in split range of it}."""
    if count > MAX_PROJECTILES:
        raise ValueError(f"more than {MAX_PROJECTILES} projectiles")
    b, memo = budget, {}

    def add(*parts):
        out = {}
        for p, hits in parts:
            if p:
                for t, v in hits.items():
                    out[t] = out.get(t, Fraction(0)) + p * v
        return out

    def turn(p, out, back, ended):
        """[(probability, projectiles, back)] when the projectile has nothing left on the way out. ended: it stopped on its last target."""
        if p.back:
            return [(Fraction(1), (), back)]
        chance = Fraction(1) if b.after is not None and p.pierced >= b.after else b.returns
        path = p.path[:-1] if ended else p.path
        again = (replace(p, back=True, path=path[::-1], aim=None),)
        return [(1 - chance, (), back), (chance, again, back | {p.path[-1]} if ended and p.path else back)]

    def step(p, out, back):
        """(target hit or None, [(probability, projectiles that fly on, out, back)])."""
        if p.back:
            left = [t for t in p.path if t not in back]
        elif p.aim is not None and p.aim not in out:
            left = [p.aim]
        else:
            left = [t for t in order if t not in out]
        if not p.back and (not left or left[0] != p.aim):  # the targets another projectile of the use already hit are flown over
            p = replace(p, path=p.path + tuple(t for t in (order[:order.index(left[0])] if left else order) if t in out and t not in p.path))
        if not left:
            return None, [(q, more, out, bk) for q, more, bk in turn(p, out, back, False)]
        t = left[0]
        if p.back:
            p, back = replace(p, path=p.path[p.path.index(t) + 1:]), back | {t}
        else:
            p, out = replace(p, path=p.path + (t,), aim=None), out | {t}
        if b.split and not p.split:
            free = [x for x in within.get(t, ()) if x not in out][:b.split]
            return t, [(Fraction(1), tuple(replace(p, split=True, aim=x) for x in free), out, back)]
        stop = [(Fraction(1), p, None)]
        pierced = replace(p, pierced=p.pierced + 1)
        if b.always or (p.back and b.return_always_pierce):
            stop = [(b.not_pierce, p, None), (1 - b.not_pierce, p, pierced)]
        else:
            close = b.near if t in near else Fraction(0)
            free_pierce = (1 - b.not_pierce) * close
            rest = (1 - b.not_pierce) * (1 - close)
            stop = [(b.not_pierce, p, None), (free_pierce, p, pierced),
                    (rest, p, replace(pierced, pierce=p.pierce - 1) if p.pierce > 0 else None)]
        result = []
        for prob, q, on in stop:
            if not prob:
                continue
            if on is not None:
                result.append((prob, (on,), out, back))
            elif q.forked < b.forks:
                child = replace(q, forked=q.forked + 1)
                result += [(prob * (1 - b.fork_extra), (child,) * 2, out, back), (prob * b.fork_extra, (child,) * 3, out, back)]
            elif q.chains > 0:
                result.append((prob, (replace(q, chains=q.chains - 1),), out, back))
            else:
                result += [(prob * r, more, out, bk) for r, more, bk in turn(q, out, back, True)]
        return t, [r for r in result if r[0]]

    def alone(p, out, back):
        """Expected hits of one projectile with its own record (its children copy it)."""
        key = p, out, back
        if key not in memo:
            t, nexts = step(p, out, back)
            parts = [(prob, alone(q, o, k)) for prob, more, o, k in nexts for q in more]
            memo[key] = add((Fraction(1 if t is not None else 0), {t: Fraction(1)}), *parts)
        return memo[key]

    def shared(queue, out, back):
        """Expected hits of the projectiles in `queue`, first in first, on one record."""
        if not queue:
            return {}
        key = queue, out, back
        if key not in memo:
            t, nexts = step(queue[0], out, back)
            parts = [(prob, shared(more + queue[1:], o, k)) for prob, more, o, k in nexts]
            memo[key] = add((Fraction(1 if t is not None else 0), {t: Fraction(1)}), *parts)
        return memo[key]

    first, none = _P(b.pierce, b.chains), frozenset()
    if shotgun:
        return {t: v * count for t, v in alone(first, none, none).items()}
    result = {}
    # Every projectile after the ones that find a target adds nothing: bound the queue by the projectiles that can matter.
    return result if not count else shared((first,) * count, none, none)


def read(rows, attack):
    """({stat: sum or flag}, {row: stat}, skipped) of the flight stats in `rows` [(source, stat, value)]."""
    got, used, skipped = {s: 0 for s in SUMS}, {}, []
    got.update({f: False for f in FLAGS}, **{AFTER: None})
    for row in rows:
        _, stat, value = row
        if stat not in STATS and stat not in FLAGS:
            continue
        if stat.startswith("attack_projectiles_return") and not attack:
            skipped.append((*row, "attacks only"))
            continue
        if type(value) is not int:
            skipped.append((*row, "value is not an integer"))
            continue
        if stat in SUMS:
            got[stat] += value
        elif stat == AFTER:
            got[stat] = value if got[stat] is None else min(got[stat], value)
        elif value:
            got[stat] = True
        used[row] = stat
    return got, used, skipped


def _chance(pct):
    return Fraction(min(max(pct, 0), 100), 100)


def evaluate(snapshot, geo_snapshot, effect_id, level, part, supports, rows, types, scenario, split_range_units=60, single=False, count=None):
    """As `combat.delivery.evaluate`, with the flight rules. rows: the build's rows and those of `catalog.action_stats.rows`."""
    types = set(types) | (set() if count is not None else set((geo_snapshot.get("skill_types") or {}).get("active", {}).get(effect_id, ())))
    if "Projectile" not in types:
        raise ValueError("a flight scenario needs a projectile skill")
    rows = [tuple(r) for r in rows]
    geom = geometry.skill_geometry(geo_snapshot, effect_id, level, part=part, supports=tuple(supports), own_area=True)
    flags = set(snapshot["skill_flags"].get(effect_id, {}).get(str(geom.part), ()))
    geo_flags = set((geo_snapshot.get("flags") or {}).get(effect_id, {}).get(str(geom.part), ()))
    inp = delivery.read_stats(snapshot, rows, types, geo_flags, count)
    got, used, skipped = read(rows, "Attack" in types)
    if count is None and got["modifiers_to_number_of_projectiles_instead_apply_to_splitting"]:
        raise ValueError("projectile count modifiers that apply to splitting instead: not modelled")
    extra = _chance(inp.sums["fork_extra_chance"])
    inp.sums["fork_extra_chance"] = 0  # rolled at each fork, not once per use
    shotgun = "projectiles_can_shotgun" in flags
    places = {p.name: p for p in scenario.places}
    primary = scenario.primary or scenario.places[0].name

    def dist(a, b):
        return hypot(a[0] - b[0], a[1] - b[1])

    at = {n: (p.x, p.y) for n, p in places.items()}
    order = tuple(sorted(at, key=lambda n: (n != primary, dist(at[n], at[primary]), n)))
    near = frozenset(n for n in at if dist(at[n], scenario.origin) <= NEAR_UNITS)
    within = {n: tuple(sorted((m for m in at if m != n and dist(at[n], at[m]) <= split_range_units),
                              key=lambda m: (dist(at[n], at[m]), m))) for n in at}
    own = delivery.own_count(geo_snapshot, effect_id, level, geom.part, count)
    split = got[SPLIT] + (0 if own is None else count.instead("split", geom.projectiles - own + inp.sums["projectiles"]))
    outs = delivery.outcomes(geom, inp, flags, "projectiles_cannot_fork" in geo_flags, len(places), single, count or projectile_count.Count(), own)
    always = "always_pierce" in flags or inp.sums["always_pierce"] > 0
    returns = Fraction(0) if got["projectiles_cannot_return"] else (
        Fraction(1) if got["projectiles_return"] or got["attack_projectiles_return"] else _chance(got[RETURN]))
    exp = {"primary": Fraction(0), "total": Fraction(0)}
    terrain = _chance(got[TERRAIN]) if scenario.misses_meet_terrain else Fraction(0)
    for prob, g in outs:
        budget = Budget(g.pierce, g.forks, g.chains, 0 if got["projectiles_cannot_split"] else max(0, split), always, extra,
                        _chance(got[NOT_PIERCE]), _chance(got[NEAR]), returns,
                        None if got["projectiles_cannot_return"] else got[AFTER], got["returning_projectiles_always_pierce"])
        n = g.projectiles if scenario.connecting is None else min(scenario.connecting, g.projectiles)
        missed = g.projectiles - n
        for k in range(missed + 1 if terrain else 1):
            q = comb(missed, k) * terrain ** k * (1 - terrain) ** (missed - k)
            hits = fly(order, near, within, budget, n + k, shotgun)
            exp["primary"] += prob * q * hits.get(primary, 0)
            exp["total"] += prob * q * sum(hits.values(), Fraction(0))
    changes = {SPLIT: not got["projectiles_cannot_split"], RETURN: returns < 1 and not got["projectiles_cannot_return"],
               AFTER: returns < 1 and not got["projectiles_cannot_return"], TERRAIN: bool(scenario.misses_meet_terrain),
               "returning_projectiles_always_pierce": returns > 0 or got[AFTER] is not None}
    consumed = []
    for row, role in inp.feeds.items():
        if role == "area_inc":
            skipped.append((*row, "a contact use: the radius changes nothing"))
        else:
            consumed.append(row)
    for row, stat in used.items():
        if changes.get(stat, True):
            consumed.append(row)
        else:
            skipped.append((*row, "changes nothing in this use"))
    expected = {k: sum((p * getattr(g, k) for p, g in outs), Fraction(0)) for k in ("projectiles", "pierce", "chains", "forks")}
    expected.update(fork_extra_chance=extra, split=Fraction(max(0, split)), returns=returns)
    return {"mode": "contact", "shotgun": shotgun, "always_pierce": always, "radius_units": None, "expected": expected,
            "outcomes": len(outs), "hits": exp, "consumed": tuple(dict.fromkeys(consumed)), "skipped": tuple(inp.skipped + skipped)}


REASON = "read only for contact uses of projectile skills, on a declared layout"
NOT_MODELLED = ("projectile paths: the flight model is a ceiling (targets are met primary first, then by distance)",
                "conditional pierce, fork and chain stats (ignited, frozen, shocked, broken armour, arrows after forking): not read",
                "projectile speed and travel time: not modelled (no base speed is read)")


def partial_claims():
    """{stat id: (reader, reason)}: every flight stat is read only for projectile skills."""
    return {s: (READER, REASON) for s in STATS}


def skill_claims():
    """`partial_claims` for the stats of a skill or a support: only those the action snapshot holds."""
    from ..catalog import action_stats
    return {s: v for s, v in partial_claims().items() if s in action_stats.STATS}
