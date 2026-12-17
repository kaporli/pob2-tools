"""Synthetic per-target contact, Decay ledger and manual consumption.

Inputs are synthetic parameters and reviewed links, never real rules (#155
is unresolved). Time is integer milliseconds, amounts are exact Fractions.
Declared conventions: a hit lands before a pop in the same ms; a stack with
expiry <= t is expired at t; rounding applies once to each stored magnitude
while direct and consumed amounts stay unrounded; one projectile contacts a
target at most once; no chain handling. Projectiles are not hits: a hit needs
contact and an accuracy pass. Bounds come from the sure/possible geometry and
the accuracy roll inputs (roll None means uncertain). Stored amounts only add,
so the hit floor and ceiling bracket the damage floor and ceiling.
"""
from __future__ import annotations

import math
from .rules import Register
from dataclasses import dataclass
from fractions import Fraction

ROUNDING = ("none", "floor", "ceil", "half_up")
_ZERO = Fraction(0)


class ContactError(ValueError):
    """Invalid synthetic input."""


def _q(x, where, lo=None, hi=None):
    if isinstance(x, (bool, float)):
        raise ContactError(f"{where}: use int, str or Fraction")
    try:
        v = Fraction(x)
    except (TypeError, ValueError, ZeroDivisionError) as exc:
        raise ContactError(f"{where}: not a rational") from exc
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise ContactError(f"{where}: out of range")
    return v


def _ms(x, where):
    if type(x) is not int or x < 0:
        raise ContactError(f"{where}: non-negative integer ms required")
    return x


@dataclass(frozen=True, slots=True)
class Params:
    levels: tuple          # ((level, base magnitude), ...) synthetic
    level: int
    duration_ms: int
    increased: Fraction = _ZERO
    curse: Fraction = _ZERO
    wither: Fraction = _ZERO
    rounding: str = "floor"
    step: Fraction = Fraction(1)
    consume_ratio: Fraction = Fraction(1)
    mitigation: Fraction = _ZERO
    bonus_rule: Register | None = None   # sourced link; None blocks hit bonus on storage

    def __post_init__(self):
        s = object.__setattr__
        table = tuple((k, _q(b, "base", 0)) for k, b in self.levels)
        if (type(self.level) is not int or any(type(k) is not int or k < 1 for k, _ in table)
                or len(dict(table)) != len(table)):
            raise ContactError("invalid or duplicate level")
        s(self, "levels", table)
        if self.level not in dict(self.levels):
            raise ContactError("level: not in the level table")
        if not _ms(self.duration_ms, "duration_ms"):
            raise ContactError("positive duration required")
        for k, lo, hi in (("increased", -1, None), ("curse", -1, None),
                          ("wither", -1, None), ("consume_ratio", 0, 1),
                          ("mitigation", 0, 1), ("step", 0, None)):
            s(self, k, _q(getattr(self, k), k, lo, hi))
        if self.step == 0 or self.rounding not in ROUNDING:
            raise ContactError("rounding: declare a mode and a positive step")
        if self.bonus_rule is not None:
            reg = self.bonus_rule
            if (not isinstance(reg, Register) or not reg.is_supported("application")
                    or reg.require("application")["observations"][0]["value"]
                    != '{"hit_bonus_applies_to_decay":true}'):
                raise ContactError("expected an explicit application rule")

    def _round(self, m):
        if self.rounding == "none":
            return m
        q = m / self.step
        n = {"floor": math.floor, "ceil": math.ceil,
             "half_up": lambda v: math.floor(v + Fraction(1, 2))}[self.rounding](q)
        return n * self.step

    def magnitude(self, hit_bonus=_ZERO):
        m = dict(self.levels)[self.level] * (1 + self.increased) \
            * (1 + self.curse) * (1 + self.wither)
        if self.bonus_rule is not None:      # guard: hit-only bonus needs a sourced rule
            m *= 1 + hit_bonus
        return self._round(m)


@dataclass(frozen=True, slots=True)
class Projectile:
    pid: int
    instance: str
    source: str
    target: str
    t: int
    accuracy: Fraction
    roll: Fraction | None
    direct: Fraction
    hit_bonus: Fraction = _ZERO

    def __post_init__(self):
        s = object.__setattr__
        _ms(self.t, "t")
        if not all(isinstance(k, str) and k.strip() for k in (self.instance, self.source, self.target)):
            raise ContactError("missing event identity")
        s(self, "accuracy", _q(self.accuracy, "accuracy", 0, 1))
        if self.roll is not None:
            s(self, "roll", _q(self.roll, "roll", 0))
            if self.roll >= 1:
                raise ContactError("roll: expected [0, 1)")
        s(self, "direct", _q(self.direct, "direct", 0))
        s(self, "hit_bonus", _q(self.hit_bonus, "hit_bonus", -1))


@dataclass(frozen=True, slots=True)
class Pop:
    t: int
    instance: str
    source: str
    target: str

    def __post_init__(self):
        _ms(self.t, "t")
        if not all(isinstance(k, str) and k.strip() for k in (self.instance, self.source, self.target)):
            raise ContactError("missing event identity")


@dataclass(frozen=True, slots=True)
class Contact:
    pid: int
    sure: bool
    possible: bool
    lo: bool    # hit is certain
    hi: bool    # hit is possible


@dataclass(frozen=True, slots=True)
class Stack:
    owner: str
    target: str
    applied: int
    expiry: int
    magnitude: Fraction
    instance: str


@dataclass(frozen=True, slots=True)
class Step:
    time: int
    instance: str
    source: str
    owner: str
    target: str
    kind: str       # hit miss no_contact expire pop pop_empty
    before: Fraction  # owner's stored Decay on target
    after: Fraction
    direct: Fraction
    consumed: Fraction
    post_mitigation: Fraction


@dataclass(frozen=True, slots=True)
class Result:
    steps: tuple
    projectiles: int
    hits: int
    direct: Fraction
    consumed: Fraction
    post_mitigation: Fraction
    ledger: tuple   # stacks still stored at the last event
    diagnostic_only: bool = True


@dataclass(frozen=True, slots=True)
class Bounds:
    lo: Result
    hi: Result


def contacts(projectiles, geometry, sharpened):
    """Per-projectile contact bounds. geometry[(sharpened, pid)] = (sure, possible)."""
    if type(sharpened) is not bool:
        raise ContactError("sharpened: bool required")
    projectiles = tuple(projectiles)
    if len({p.pid for p in projectiles}) != len(projectiles):
        raise ContactError("duplicate projectile id")
    out = []
    for p in projectiles:
        try:
            sure, poss = geometry[(sharpened, p.pid)]
        except KeyError:
            raise ContactError(f"no geometry for projectile {p.pid}") from None
        if type(sure) is not bool or type(poss) is not bool:
            raise ContactError("boolean contact flags required")
        if sure and not poss:
            raise ContactError(f"projectile {p.pid}: sure contact must be possible")
        known = p.roll is not None
        lo = sure and (p.roll < p.accuracy if known else p.accuracy == 1)
        hi = poss and (p.roll < p.accuracy if known else p.accuracy > 0)
        out.append(Contact(p.pid, bool(sure), bool(poss), bool(lo), bool(hi)))
    return tuple(out)


def resolve(params, projectiles, geometry, sharpened, pops=(), scenario="hi"):
    """Run one scenario: 'lo' keeps only certain hits, 'hi' every possible hit."""
    if scenario not in ("lo", "hi"):
        raise ContactError("scenario must be lo or hi")
    projectiles = tuple(projectiles)
    cons = {c.pid: c for c in contacts(projectiles, geometry, sharpened)}
    ev = sorted([(p.t, 0, i, p) for i, p in enumerate(projectiles)]
                + [(o.t, 1, i, o) for i, o in enumerate(pops)],
                key=lambda e: e[:3])
    stacks, steps, tot, mit = [], [], [_ZERO, _ZERO, _ZERO], 1 - params.mitigation

    def avail(target, owner):
        return sum((s.magnitude for s in stacks
                    if s.target == target and s.owner == owner), _ZERO)

    def emit(t, inst, src, own, tgt, kind, before, after, d=_ZERO, c=_ZERO):
        steps.append(Step(t, inst, src, own, tgt, kind, before, after, d, c,
                          (d + c) * mit))
        tot[0] += d
        tot[1] += c
        tot[2] += (d + c) * mit

    hits = 0
    for t, rank, _, o in ev:
        for s in sorted((s for s in stacks if s.expiry <= t), key=lambda s: s.expiry):
            before = avail(s.target, s.owner)
            stacks.remove(s)
            emit(s.expiry, s.instance, s.owner, s.owner, s.target, "expire",
                 before, avail(s.target, s.owner))
        if rank == 0:
            c = cons[o.pid]
            contact, hit = (c.possible, c.hi) if scenario == "hi" else (c.sure, c.lo)
            before = avail(o.target, o.source)
            if not hit:
                emit(t, o.instance, o.source, o.source, o.target,
                     "miss" if contact else "no_contact", before, before)
                continue
            hits += 1
            mag = params.magnitude(o.hit_bonus)
            if mag > 0:
                stacks.append(Stack(o.source, o.target, t, t + params.duration_ms,
                                    mag, o.instance))
            emit(t, o.instance, o.source, o.source, o.target, "hit", before,
                 avail(o.target, o.source), d=o.direct * (1 + o.hit_bonus))
            continue
        owners = sorted({s.owner for s in stacks if s.target == o.target and s.owner == o.source})
        if not owners:
            emit(t, o.instance, o.source, o.source, o.target, "pop_empty", _ZERO, _ZERO)
        for ow in owners:
            before = avail(o.target, ow)
            stacks[:] = [s for s in stacks if not (s.target == o.target and s.owner == ow)]
            emit(t, o.instance, o.source, ow, o.target, "pop", before, _ZERO,
                 c=before * params.consume_ratio)
    return Result(tuple(steps), len(projectiles), hits, tot[0], tot[1], tot[2],
                  tuple(stacks))


def bounds(params, projectiles, geometry, sharpened, pops=()):
    projectiles, pops = tuple(projectiles), tuple(pops)
    return Bounds(resolve(params, projectiles, geometry, sharpened, pops, "lo"),
                  resolve(params, projectiles, geometry, sharpened, pops, "hi"))


def volley(template, *, start_ms, interval_ms, count):
    """Emit a synthetic attack series with distinct projectile IDs."""
    from dataclasses import replace
    _ms(start_ms, "start")
    if not _ms(interval_ms, "interval") or type(count) is not int or count < 0:
        raise ContactError("invalid attack series")
    return tuple(replace(template, pid=template.pid + i, t=start_ms + i * interval_ms)
                 for i in range(count))


def segment_contact(start, end, center, radius, uncertainty=0):
    """Point-to-segment contact with a bounded lateral position error.

    Distances share a single unit. Touching the boundary counts as contact.
    The band is conservative for an arbitrary displacement of the target.
    """
    def point(v):
        x, y = v
        return _q(x, "x"), _q(y, "y")

    r = _q(radius, "radius", 0)
    margin = _q(uncertainty, "uncertainty", 0)
    ax, ay = point(start)
    bx, by = point(end)
    x, y = point(center)
    dx, dy = bx - ax, by - ay
    norm = dx * dx + dy * dy
    t = min(1, max(0, ((x - ax) * dx + (y - ay) * dy) / norm)) if norm else 0
    d2 = (ax + t * dx - x) ** 2 + (ay + t * dy - y) ** 2
    return r >= margin and d2 <= (r - margin) ** 2, d2 <= (r + margin) ** 2
