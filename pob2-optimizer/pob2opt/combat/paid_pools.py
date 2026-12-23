"""The Life and Energy Shield a skill pays, taken from the pools between the enemy's hits (#353, opt-in: `ClientScorer(mana=True, leech=)`).
Spec: docs/specs/skill-timing.md.

The amounts come from `combat.skill_timing_mods` (one cost for the report, the pace and the survival). **Model choices**:
* The character keeps using the skill at the rate of the score, or at the paced rate of `score_mana`.
* A cost never kills: a net loss stops at 1 Life and at 0 Energy Shield. The next hit then kills.
* Losing Energy Shield restarts its recharge delay whatever took it (0x21ed6b0, 0x21ed780), so the recharge runs only for the part of each use
  interval left after the delay, and never under a cost per minute. The client uses the same function for each pool that recharges: Life paid
  does the same to Life Recharge.
* The recovery is reported before the cost; only the timeline gets the net rates.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from . import skill_timing_mods as tm

READER = "cost of a skill (opt-in, ClientScorer(mana=True, leech=))"
WHY = "changes the survival of a skill that pays Life or Energy Shield, only with both the mana and the leech options on"
# Cost stats of the Life or Energy Shield paid.
STATS = (*tm.CONVERT, *tm.GAIN_LIFE, *tm.GAIN_ES, *tm.LIFE_FINAL, *tm.LIFE_INCREASE, *tm.LIFE_EFFICIENCY, *tm.ALL_EFFICIENCY, tm.BASE_LIFE)


@dataclass(frozen=True)
class Paid:
    """Per second: Life and Energy Shield paid; life_uses, shield_uses: uses that pay some of the pool, infinite for a cost per minute."""

    life: float = 0.0
    energy_shield: float = 0.0
    life_uses: float = 0.0
    shield_uses: float = 0.0

    def flow(self, rates, recharge, delay_s):
        """(rates, recharge) of a timeline after the cost. `rates` is not changed."""
        return ({**rates, "life": rates["life"] - self.life, "energy_shield": rates["energy_shield"] - self.energy_shield},
                recharge * _left(self.shield_uses, delay_s))

    def plan(self, p):
        """The `combat.sustain.Plan` after the cost."""
        return replace(p, life=p.life - self.life, energy_shield=p.energy_shield - self.energy_shield,
                       recharge=p.recharge * _left(self.shield_uses, p.delay_s), life_recharge=p.life_recharge * _left(self.life_uses, p.delay_s))


def _left(uses_per_s, delay_s):
    """The share of the time a recharge runs when `uses_per_s` uses restart its delay."""
    return 1.0 if not uses_per_s else max(0.0, 1 - float(delay_s) * uses_per_s) if uses_per_s != float("inf") else 0.0


def of(report, uses_per_s, pace=1):
    """`Paid` of a `combat.mana_model` report at `pace` (0 to 1) of the full use rate, None when the skill pays neither pool."""
    pace, uses = float(pace), float(uses_per_s)
    life, shield = report["life_cost_per_second"] * pace, report["energy_shield_cost_per_second"] * pace
    if not life and not shield:
        return None

    def every(pool, amount):
        return 0.0 if not amount else float("inf") if report[pool + "_drain_per_minute"] else uses * pace
    return Paid(life, shield, every("life", life), every("energy_shield", shield))


def sustain(paid, rates, recharge, delay_s):
    """{"life_sustain", "energy_shield_sustain"}: the recovery per second against what the skill pays, for the pools it pays from. The recharge
    counts by the part of each use interval left after its delay."""
    out = {}
    for pool, cost, extra in () if paid is None else (("life", paid.life, 0.0),
                                                      ("energy_shield", paid.energy_shield, recharge * _left(paid.shield_uses, delay_s))):
        if cost:
            gain = rates[pool] + extra
            out[pool + "_sustain"] = {"gain_per_s": gain, "cost_per_s": cost, "ratio": gain / cost, "sustains": gain >= cost}
    return out


def claims():
    """{stat id: (reader, reason)}: partial, they need both options."""
    return {s: (READER, WHY) for s in STATS}
