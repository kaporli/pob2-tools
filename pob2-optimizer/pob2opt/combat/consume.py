"""Consuming Freeze and Shock with hits (#344).

Client rules:
* `Consume` popup: consuming a debuff makes the enemy immune to it for 1 second; a debuff that can be consumed several times goes, and the
  immunity starts, with the last of them. Only one Consumption benefit can occur at once;
* `BuffCustomConsumptions`: a Freeze is consumed 1, 1, 2, 3 times (Normal, Magic, Rare, Unique) before it is removed. `freeze_consumptions_+`
  and its Rare and Unique forms add to that. Shock has no row: one consumption removes it;
* `DestructiveDamageEffects`: the damage stat a consuming hit gets. For Shock it is the skill's value for each 5 percent of the Shock
  (factor 0.2 of the row).
Engine choices: every landing hit of a consuming skill consumes; the hit that applies the debuff does not consume it. Most consuming skills
cannot apply the debuff themselves, so the Freeze or Shock of another skill is declared (`Scenario.supplied`). A declared
`Scenario.consumed` replaces the hits: they then consume nothing of that ailment.
"""
from __future__ import annotations

import math
from fractions import Fraction
from functools import lru_cache

_ZERO = Fraction(0)
PHASES, CYCLES = 64, 128   # `supplied_share`: starts of the other skill between two of its debuffs, debuffs followed from each


def freeze_uses(duration, interval, count):
    """(consuming hits of one Freeze, whether they remove it): hits at `interval` after the Freeze, before it ends, at most `count`."""
    if interval <= 0:
        return 0, False
    inside = max(-(-duration // interval) - 1, 0)
    return min(inside, count), inside >= count


def shock_cycle(chance, interval, immune, duration):
    """Hits that apply a Shock with `chance` and consume it with the next one: (share of hits that consume, share of time shocked). A cycle is
    the hits lost to the immunity, the expected hits until one shocks, and the consuming hit, which is the first of the next cycle."""
    if chance <= 0 or interval <= 0 or duration <= interval:
        return _ZERO, _ZERO
    first = max(-(-immune // interval), 1)
    share = 1 / (first + 1 / chance)
    return share, share


@lru_cache(maxsize=256)
def supplied_share(per_second, count, interval, immune, duration, refreshes=False):
    """Share of landing hits that consume a debuff another skill applies `per_second` times a second, each good for `count` hits within
    `duration`. The one the last use removes leaves the enemy immune, and what is applied until the immunity ends is lost: the immunity costs
    the hits that land in it, not its length on top of the interval. refreshes: a new debuff renews one that is still there (Shock).
    With room for each debuff's hits and immunity before the next one it is exact. Else the debuffs and hits are followed one by one, both at a
    steady rate, averaged over their phase (within 2 percent of a long simulation in the tests)."""
    if per_second <= 0 or count <= 0 or interval <= 0:
        return _ZERO
    period = 1 / Fraction(per_second)
    if period >= count * interval + immune and count * interval <= duration:
        return count * interval / period
    half = period / (2 * PHASES)
    unit = math.lcm(*(Fraction(x).denominator for x in (half, interval, immune, duration)))
    half, interval, immune, duration = (int(x * unit) for x in (half, interval, immune, duration))
    period, total = half * 2 * PHASES, _ZERO
    kept = refreshes and period < duration
    for phase in range(half, period, 2 * half):
        free = used = start = 0
        for n in range(CYCLES + 1):
            at = phase + period * max(-((phase - free) // period), 0)   # the first one once it can apply
            hit = at // interval + 1
            if n == 0:
                start = hit
            if n == CYCLES:
                break
            uses = count if kept else min(count, max((at + duration - 1) // interval + 1 - hit, 0))
            used += uses
            free = (hit + uses - 1) * interval + immune if uses == count else at + duration
        total += Fraction(used, hit - start)
    return (total / PHASES).limit_denominator(10 ** 6)


def bonus(share, percent):
    """Average damage multiplier when `share` of the hits deal `percent` more."""
    return 1 + share * Fraction(percent) / 100
