"""Scenario-only typed connected hits. Contact counts and explosion inputs are explicit."""
from dataclasses import dataclass
from fractions import Fraction

from ..catalog.hit_supports import scale
from .encounter import Secondary
from .mitigation import Enemy, mitigate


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


def resolve_hit(req, ranges, tags, supports, meta, implicit_rows):
    if not isinstance(req.enemy, Enemy) or not isinstance(req.followups, tuple):
        raise ValueError("unresolved enemy or secondary hit plan")
    if meta["prohibited"] and req.supports:
        raise ValueError("active effect cannot be supported")
    scaled = scale(ranges, tags, req.supports, supports)
    trace = tuple((eid, level, supports[eid, level]["stat_id"], supports[eid, level]["percent"])
                  for eid, level in req.supports)
    before = {name: (lo + hi) / 20000 for name, (lo, hi) in scaled.items()}
    after = mitigate(before, req.enemy)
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
            value = int(sum(mitigate({item.damage_type: item.amount}, req.enemy).values()))
            owner, raw = item.source, item.amount
        else:
            raise ValueError("unresolved secondary trigger")
        plan.append(Secondary(item.kind, item.target, value, item.delay_us, owner, raw))
    return Breakdown(tuple((k, lo / 10000, hi / 10000) for k, (lo, hi) in sorted(scaled.items())),
                     tuple(sorted(before.items())), tuple(sorted(after.items())), trace,
                     meta["offset_ms"], tuple(implicit_rows), tuple(plan))
