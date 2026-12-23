"""Slows on the player: action speed and movement speed (#370). Used by `ClientScorer.score_movement`.

Client rules (docs/specs/movement.md lists the functions):
* Slows multiply. Their product is one whole percent, S.
* S is scaled by Slowing Potency P: trunc((100 + P) x S / 100), never below -75. With "unaffected by Slows" P is -100.
* "Action speed cannot be modified below base" floors the action speed at 0.
* Action speed is the rate at which every action plays, and a factor of the movement speed. A slow of movement speed only (Hinder) goes
  into the final multipliers of the movement speed with the same P and the same floor.

A slow is declared with the share of the time it lasts; slows are independent of each other (an engine choice)."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from itertools import product

LOWEST = -75
MAX_SLOWS = 6
KINDS = ("action", "movement")


@dataclass(frozen=True)
class Slow:
    """percent: how much slower, before Slowing Potency (a Chill's magnitude, 30 for Hinder). uptime: the share of the time, 0..1.
    kind: "action" slows everything the player does, "movement" the movement speed only."""

    percent: int
    uptime: float = 1.0
    kind: str = "action"

    def __post_init__(self):
        if type(self.percent) is not int or not 1 <= self.percent <= 100:
            raise ValueError("a slow is a whole percent from 1 to 100")
        if isinstance(self.uptime, bool) or not 0 <= self.uptime <= 1:
            raise ValueError("the uptime of a slow is from 0 to 1")
        if self.kind not in KINDS:
            raise ValueError(f"the kind of a slow is one of {KINDS}")


def share(x):
    return Fraction(x).limit_denominator(10 ** 9)


def potency(got, weights, sprinting=False):
    """{Slowing Potency percent: share of the time}. got: the rows by role. weights: {condition phrase: uptime}."""
    if any(v and (scope == "" or sprinting) for scope, v in got.get("slow_immune", ())):
        return {-100: Fraction(1)}
    always = sum(v for scope, v in got.get("slow_potency", ()) if not scope)
    out = {always: Fraction(1)}
    for scope, v in got.get("slow_potency", ()):
        if scope:
            on, new = share(weights.get(scope, 0)), {}
            for value, part in out.items():
                for total, p in ((value + v, part * on), (value, part * (1 - on))):
                    if p:
                        new[total] = new.get(total, 0) + p
            out = new
    return {max(-100, value): sum(p for v, p in out.items() if max(-100, v) == max(-100, value)) for value in out}


def scaled(percents, potency_pct, final_percent):
    """The change in percent (0 to -75) of slows that hold together. final_percent: the client's product of final multipliers."""
    total = final_percent([(-p, 100) for p in percents])
    return max(LOWEST, int(Fraction((100 + potency_pct) * total, 100)))


def states(slows, kind, potencies, final_percent, floor=False):
    """{change in percent: share of the time} of the slows of a kind."""
    mine = [s for s in slows if s.kind == kind and s.uptime > 0]
    if not mine:
        return {0: Fraction(1)}
    out = {}
    for held in product((True, False), repeat=len(mine)):
        part = Fraction(1)
        for s, on in zip(mine, held):
            part *= share(s.uptime) if on else 1 - share(s.uptime)
        if part:
            for pot, p in potencies.items():
                value = 0 if floor else scaled([s.percent for s, on in zip(mine, held) if on], pot, final_percent)
                out[value] = out.get(value, 0) + part * p
    return out


def mean(found):
    """The average speed factor of `states`."""
    return sum((1 + Fraction(v, 100)) * p for v, p in found.items())
