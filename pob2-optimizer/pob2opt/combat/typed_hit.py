"""Scenario-only typed connected hits. Contact counts and explosion inputs are explicit."""
from dataclasses import dataclass, replace
from fractions import Fraction

from ..catalog.hit_supports import scale
from .encounter import Secondary
from .mitigation import Enemy, for_hit, mitigate


@dataclass(frozen=True)
class FollowUp:
    kind: str
    target: str
    delay_us: int = 0
    source: str = ""
    damage_type: str = ""
    amount: int = 0


@dataclass(frozen=True)
class Breakdown:
    ranges: tuple[tuple[str, Fraction, Fraction], ...]
    before: tuple[tuple[str, Fraction], ...]
    after: tuple[tuple[str, Fraction], ...]
    modifiers: tuple[tuple[str, int, str, int], ...]
    offset_ms: int
    implicit_rows: tuple[int, ...]
    secondary: tuple[Secondary, ...]
    hit_pct: int = 100
    base_crit_pct: Fraction = Fraction(0)
    crit_pct: Fraction = Fraction(0)
    crit_multiplier: Fraction = Fraction(1)
    # Typed-hit trace (typed-hit/5 and later). applied: (source, name, kind, value); unapplied adds a reason; refused:
    # (source, stat, reason); partial: (source, refused stats); local: (name, value) weapon block.
    applied: tuple = ()
    unapplied: tuple = ()
    refused: tuple = ()
    partial: tuple = ()
    local: tuple = ()
    conversion: tuple = ()  # typed-hit/5: (mod name, value) of the skill's conversion and gain-as rows
    # typed-hit/5 with a character: (("class", name), ("level", n), ("accuracy", base), ("incomplete", sources)).
    # incomplete lists sources with refused or partial attribute stats: the base accuracy lacks their rows.
    base: tuple = ()
    # typed-hit/7: the conditions supplied that enabled a row, and the rows they enabled (source, name, kind, value, requires).
    conditions: tuple = ()
    enabled: tuple = ()  # values are already times the count
    counts: tuple = ()  # (counted wording, count) of the enabled counted rows
    accuracy: int | None = None  # the accuracy of an attack of a character after its modifiers and the distance factor


@dataclass(frozen=True)
class CritInput:
    """Hit chance and base crit chance in percent, crit multiplier as a factor."""
    hit_pct: int
    base_crit_pct: Fraction
    multiplier: Fraction
    # #388 (`client_hits`): the part of base_crit_pct that is double critical (the critical bonus counts twice), and the chance in percent
    # to deal double damage.
    double_crit_pct: Fraction = Fraction(0)
    double_damage_pct: Fraction = Fraction(0)

    @property
    def average_multiplier(self):
        """The multiplier of a critical hit on average: `multiplier` unless some are double critical."""
        if not self.double_crit_pct or not self.base_crit_pct:
            return self.multiplier
        return self.multiplier + (self.multiplier - 1) * self.double_crit_pct / self.base_crit_pct


def expected(before, enemy, crit, rules):
    """Expected per-type damage before and after mitigation (typed-hit/3).

    A crit is confirmed with a second accuracy check (crit chance x hit chance), mitigates the
    crit and non-crit hits separately, then multiplies the average by hit chance.
    """
    h = Fraction(crit.hit_pct, 100)
    c = crit.base_crit_pct / 100 * h
    plain = mitigate(before, for_hit(enemy, False), rules)
    heavy = mitigate({k: v * crit.multiplier for k, v in before.items()}, for_hit(enemy, True), rules)
    if crit.double_crit_pct or crit.double_damage_pct:
        return _outcomes(before, enemy, crit, rules, h, c)
    weight = 1 - c + c * crit.multiplier
    return ({k: h * weight * v for k, v in before.items()},
            {k: h * ((1 - c) * plain[k] + c * heavy[k]) for k in before}, c * 100)


def _outcomes(before, enemy, crit, rules, h, c):
    """`expected` with double critical hits and double damage: every outcome is mitigated on its own (armour depends on the hit's size)."""
    twice = crit.double_crit_pct / 100 * h
    kinds = ((1 - c, Fraction(1), False), (c - twice, crit.multiplier, True), (twice, 2 * crit.multiplier - 1, True))
    double = crit.double_damage_pct / 100
    raw, after = {k: Fraction(0) for k in before}, {k: Fraction(0) for k in before}
    for chance, factor, critical in kinds:
        for share, size in ((1 - double, 1), (double, 2)):
            weight = chance * share
            if not weight:
                continue
            hit = {k: v * factor * size for k, v in before.items()}
            left = mitigate(hit, for_hit(enemy, critical), rules)
            for k in before:
                raw[k] += h * weight * hit[k]
                after[k] += h * weight * left[k]
    return raw, after, c * 100


def resolve_hit(req, ranges, tags, supports, meta, implicit_rows, crit=None, *, increased=(), more=(),
                character=None, scope=None, rules, lucky=None, whole=None):
    if not isinstance(req.enemy, Enemy) or not isinstance(req.followups, tuple):
        raise ValueError("unresolved enemy or secondary hit plan")
    if meta["prohibited"] and req.supports:
        raise ValueError("active effect cannot be supported")
    scaled = scale(ranges, tags, req.supports, supports, increased=increased, more=more, scope=scope)
    if whole is not None:  # #388, opt-in: `client_hits.whole`, the minimum and maximum of each type as the client keeps them
        scaled = whole(scaled)
    trace = []
    for eid, level in req.supports:
        entry = supports[eid, level]
        # The support's rows are in the character trace (source support:<id>).
        if entry.get("cannot_crit"):
            trace.append((eid, level, "global_cannot_crit", "FLAG", 1))
            if crit is not None:
                crit = replace(crit, base_crit_pct=Fraction(0), double_crit_pct=Fraction(0))
    trace = tuple(trace)
    before = {name: (lo + hi) / 20000 for name, (lo, hi) in scaled.items()}
    for name, rolls in (lucky or {}).items():  # #391, opt-in: the mean of the best of n even rolls is n / (n + 1) of the way up
        if name in scaled:
            lo, hi = scaled[name]
            before[name] = (lo + (hi - lo) * Fraction(rolls, rolls + 1)) / 10000
    after = mitigate(before, for_hit(req.enemy, False), rules)
    effective = Fraction(0)
    if crit is not None:
        before, after, effective = expected(before, req.enemy, crit, rules)
    amount = int(sum(after.values()))
    plan = []
    for item in req.followups:
        if (not isinstance(item, FollowUp) or type(item.delay_us) is not int or item.delay_us < 0
                or type(item.amount) is not int or not isinstance(item.target, str) or not item.target):
            raise ValueError("invalid secondary hit")
        if item.kind == "contact":
            if item.source != "" or item.damage_type != "" or item.amount:
                raise ValueError("repeated contact must inherit the primary hit")
            value, owner = amount, req.skill
            raw = int(sum(before.values()))
        elif item.kind in ("on_hit", "on_kill"):
            if (not isinstance(item.source, str) or not item.source.strip() or item.source == req.skill
                    or not isinstance(item.damage_type, str) or item.amount <= 0):
                raise ValueError("unresolved explosion source or damage")
            # A separate source has its own hit, never the active gem's supports.
            value = int(sum(mitigate({item.damage_type: item.amount}, req.enemy, rules).values()))
            owner, raw = item.source, item.amount
        else:
            raise ValueError("unresolved secondary trigger")
        plan.append(Secondary(item.kind, item.target, value, item.delay_us, owner, raw))
    return Breakdown(tuple((k, lo / 10000, hi / 10000) for k, (lo, hi) in sorted(scaled.items())),
                     tuple(sorted(before.items())), tuple(sorted(after.items())), trace,
                     meta["offset_ms"], tuple(implicit_rows), tuple(plan),
                     *((crit.hit_pct, crit.base_crit_pct, effective, crit.average_multiplier) if crit else ()),
                     **(character or {}))
