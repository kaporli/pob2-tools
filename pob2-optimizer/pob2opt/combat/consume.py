"""Consuming Freeze and Shock with hits (#344).

Client rules:
* `Consume` popup: consuming a debuff makes the enemy immune to it for 1 second; a debuff that can be consumed several times goes, and the
  immunity starts, with the last of them. Only one Consumption benefit can occur at once;
* `BuffCustomConsumptions`: a Freeze is consumed 1, 1, 2, 3 times (Normal, Magic, Rare, Unique) before it is removed. `freeze_consumptions_+`
  and its Rare and Unique forms add to that. Shock has no row: one consumption removes it;
* `DestructiveDamageEffects`: the damage stat a consuming hit gets. For Shock it is the skill's value for each 5 percent of the Shock
  (factor 0.2 of the row).
Engine choices: every landing hit of a consuming skill consumes; the hit that applies the debuff does not consume it. Most consuming skills
cannot apply the debuff themselves, so the Freeze or Shock of another skill is declared (`Scenario.supplied`).
"""
from __future__ import annotations

from fractions import Fraction

_ZERO = Fraction(0)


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


def supplied_share(per_second, uses, interval, immune):
    """Share of landing hits that consume a debuff another skill applies `per_second` times a second, each good for `uses` hits. After the last
    use the enemy is immune, so there are at most 1 / (uses x interval + immune) a second."""
    if per_second <= 0 or uses <= 0 or interval <= 0:
        return _ZERO
    return min(per_second, 1 / (uses * interval + immune)) * uses * interval


def bonus(share, percent):
    """Average damage multiplier when `share` of the hits deal `percent` more."""
    return 1 + share * Fraction(percent) / 100
