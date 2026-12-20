"""Geometry model pieces for #82 beyond the first PR: area modifiers, chain, pierce and fork paths. Opt-in; used by
`combat.geometry`. Integer arithmetic only. See docs/specs/scenario-geometry.md.

Client facts used here come from `catalog.skill_geometry/3`. Everything the client files do not settle is a model choice
(marked) or a declared input (`Paths`, a declared chain range).
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isqrt

AREA = "AreaOfEffect"
UNREAD = "modifier name not used by the hit"  # the reason a hit gives an in-scope row no consumer reads


def area_rows(breakdown):
    """Area of effect rows that hold for a hit: in scope and with every condition met. The hit model leaves them in
    `unapplied` with the reason `UNREAD` (it does not read the name); a row out of scope (`scope: needs ...`) or with an
    unmet condition keeps its own reason and is excluded. Returns (source, name, kind, value) tuples."""
    rows = [tuple(r[:4]) for r in breakdown.applied if r[1] == AREA]
    rows += [tuple(r[:4]) for r in breakdown.unapplied if r[1] == AREA and r[4] == UNREAD]
    return rows


def area_multiplier(rows):
    """(numerator, denominator) of the area multiplier of `rows` (source, name, kind, value): (100 + sum of INC) / 100
    times (100 + m) / 100 for each MORE (**model choice**: increases add, more multiply, as for damage). Only
    name `AreaOfEffect` rows count. Another kind is refused."""
    inc, num, den = 0, 1, 1
    for src, name, kind, value in (tuple(r[:4]) for r in rows):
        if name != AREA:
            continue
        if type(value) is not int:
            raise ValueError(f"{src}: area modifier value must be an int")
        if kind == "INC":
            inc += value
        elif kind == "MORE":
            num *= 100 + value
            den *= 100
        else:
            raise ValueError(f"{src}: area modifier kind {kind!r} is not INC or MORE")
    return (100 + inc) * num, 100 * den


def scale_radius(radius, rows):
    """Radius after the area modifiers (**model choice**, matched to a reference calculation, not read from the client):
    the area grows with the multiplier, so the radius scales with its square root, truncated to hundredths:
    `floor(radius * floor(100 * sqrt(multiplier)) / 100)`, in integer radius units. None stays None."""
    if radius is None:
        return None
    num, den = area_multiplier(rows)
    if num <= 0:
        raise ValueError("area multiplier is not positive")
    return radius * isqrt(10_000 * num // den) // 100


@dataclass(frozen=True)
class Paths:
    """Declared inputs for the path model of a contact use. The client files read here give no hit box width and no
    range after a fork, so a skill that pierces or forks needs them declared (units are radius units).
    `pierce_half_width_units`: a projectile pierces targets within this distance of its line.
    `fork_range_units`: a forked projectile can reach a target within this distance of the fork point."""

    pierce_half_width_units: int | None = None
    fork_range_units: int | None = None

    def __post_init__(self):
        for name in ("pierce_half_width_units", "fork_range_units"):
            v = getattr(self, name)
            if v is not None and (type(v) is not int or v < 1):
                raise ValueError(f"{name}: expected integer >= 1 or None")


def _d2(p, x, y):
    return (p.x - x) ** 2 + (p.y - y) ** 2


def resolve_paths(places, geom, origin, paths, stacking="refuse"):
    """Targets hit by one contact use, projectile by projectile. `places` are the targetable living targets.

    Rules (**model choices** unless noted; the client gives the counts, not the paths):
    * Projectile k takes the k-th nearest target to `origin` as its first target. All first hits are made before any
      pierce, chain or fork, so a chain cannot take another projectile's first target. With fewer targets than
      projectiles the extra ones go round robin over the targets when `stacking == "stack"`, else the use is refused.
    * Then each projectile in order pierces: up to `pierce` unhit targets within `pierce_half_width_units` of its line,
      beyond the target it hit, nearest first. Then it chains `chains` times: each chain goes to the nearest unhit target
      within the chain range of the last target hit (boundary inclusive), and stops when there is none.
    * Fork at the first hit: `forks` extra projectiles start at that target, each to the nearest unhit target within
      `fork_range_units` of it, and each then pierces and chains with the same budget as the original (so the
      per-projectile ceiling is `(1 + forks)` times that of one projectile). A forked projectile does not fork again.
    * A target already hit is never chosen again. The result never exceeds `geom.contact_cap` distinct targets.
    Returns hit names in order, one per hit (a name repeats only through stacking)."""
    if geom.chains and geom.chain_range_units is None:
        raise ValueError(f"{geom.effect_id}: chains need a chain range (declared or from the client)")
    if geom.pierce and (paths is None or paths.pierce_half_width_units is None):
        raise ValueError(f"{geom.effect_id}: pierce needs Paths.pierce_half_width_units")
    if geom.forks and (paths is None or paths.fork_range_units is None):
        raise ValueError(f"{geom.effect_id}: forks need Paths.fork_range_units")
    order = sorted(range(len(places)), key=lambda i: (_d2(places[i], *origin), i))
    near = [places[i] for i in order]
    if not near:
        return ()
    if geom.projectiles > len(near) and stacking != "stack":
        raise ValueError(f"{geom.effect_id}: {geom.projectiles} projectiles but {len(near)} selectable targets; "
                         "declare stacking='stack' to let several hit one target")
    firsts = [near[k % len(near)] for k in range(geom.projectiles)]
    hits = [p.name for p in firsts]
    seen = {p.name for p in firsts}
    index = {p.name: i for i, p in enumerate(places)}

    def nearest(center, radius, skip=()):
        pick = None
        for p in places:
            if p.name in seen or p.name in skip:
                continue
            d = _d2(p, center.x, center.y)
            if d <= radius * radius and (pick is None or (d, index[p.name]) < (pick[0], index[pick[1].name])):
                pick = (d, p)
        return pick[1] if pick else None

    def walk(start, first):
        """Pierce then chain from `first`, hit from `start` (an (x, y) point)."""
        last = first
        if geom.pierce:
            dx, dy = first.x - start[0], first.y - start[1]
            line = dx * dx + dy * dy
            half = paths.pierce_half_width_units
            ahead = []
            if line:
                for p in places:
                    if p.name in seen:
                        continue
                    tx, ty = p.x - start[0], p.y - start[1]
                    along = dx * tx + dy * ty
                    if along > line and (dx * ty - dy * tx) ** 2 <= half * half * line:
                        ahead.append((along, index[p.name], p))
                ahead.sort(key=lambda a: a[:2])
            for _, _, p in ahead[:geom.pierce]:
                seen.add(p.name)
                hits.append(p.name)
                last = p
        for _ in range(geom.chains):
            nxt = nearest(last, geom.chain_range_units)
            if nxt is None:
                break
            seen.add(nxt.name)
            hits.append(nxt.name)
            last = nxt

    for first in firsts:
        walk(origin, first)
        for _ in range(geom.forks):
            fork = nearest(first, paths.fork_range_units)
            if fork is None:
                break
            seen.add(fork.name)
            hits.append(fork.name)
            walk((first.x, first.y), fork)
    if len(seen) > geom.contact_cap:
        raise AssertionError("path model exceeded the contact cap")
    return tuple(hits)
