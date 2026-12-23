"""When a death in a recovery timeline counts, so that a timeline with no recovery answers as `incoming.survival` (#351).

`incoming.survival` counts a fraction of the hit that kills (its overkill share is taken off) and searches in batches, which is not exact
when chaos damage, a Mana share or a gain on block makes the hits unequal. The timelines of `leech`, `flasks` and `sustain` land whole hits.
So a timeline places a death the overkill share of one interval before the killing hit, and a scorer that knows the counted time to death
compares like with like: recovery adds the seconds it moves the timeline's own death, on top of the counted time."""
from __future__ import annotations

import math
from dataclasses import dataclass

HITS_MAX = 200_000
_SAME = 1e-9


@dataclass(frozen=True)
class Window:
    """seconds: how long the fight lasts. plain: the timeline's death with no recovery; counted: the death `incoming.survival` counts."""

    seconds: float
    plain: float = 0.0
    counted: float = 0.0

    @property
    def shift(self):
        """Seconds the timeline's clock is ahead of the counted time."""
        shift = self.plain - self.counted
        return 0.0 if abs(shift) <= _SAME * max(self.counted, 1.0) else shift

    @property
    def end(self):
        """The end of the fight on the timeline's clock."""
        return max(self.seconds + self.shift, 0.0)

    def shown(self, at):
        """A second of the timeline on the counted clock, at most the end of the fight."""
        return min(max(at - self.shift, 0.0), self.seconds)

    def dies(self, at):
        """Whether a death at `at` on the timeline's clock falls in the fight."""
        gained = at - self.plain
        return (0.0 if abs(gained) <= _SAME * max(self.plain, 1.0) and self.plain else gained) < self.seconds - self.counted


def of(window):
    return window if isinstance(window, Window) else Window(window)


def death(landed, interval, overkill, taken):
    """The second of a death: the killing hit lands at `landed`, and the part of it no pool could take comes off the interval before it."""
    total = sum(taken.values())
    return landed - interval * overkill / total if total else landed


def plain_death(pools, hit, rules, reserve=0.0):
    """The timeline's death with no recovery, or None. reserve: a pool behind Life that takes what would be fatal and is not refilled."""
    from . import incoming
    inc = incoming.taken_per_hit(pools, hit, rules=rules)
    taken = {k: v * inc.damage_chance / 100 for k, v in inc.taken.items()}
    taken = {k: v for k, v in taken.items() if v > 0}
    if not taken or not hit.hit_rate or inc.evade_chance >= 100:
        return None
    gain = tuple(g * inc.block_chance / 100 for g in incoming._opt(pools, "block_gain", (0, 0, 0)))
    dt = 1 / (hit.hit_rate * (1 - inc.evade_chance / 100))
    life, es, t = float(pools.life), float(pools.energy_shield), 0.0
    mana = [float(pools.mana)] if pools.mana_share else None
    for _ in range(HITS_MAX):
        t += dt
        total, es, overkill = incoming._reduce(life + reserve, es, dict(taken), mana, incoming._opt(pools, "bypass", ()))
        if total <= 0:
            return death(t, dt, overkill, taken)
        life, reserve = (max(total - reserve, 0.0), min(reserve, total)) if reserve else (total, 0.0)
        if any(gain):
            life, es = min(pools.life, life + gain[0]), min(pools.energy_shield, es + gain[2])
            if mana is not None:
                mana[0] = min(pools.mana, mana[0] + gain[1])
    return None


def aligned(pools, hit, rules, seconds, counted, reserve=0.0):
    """The `Window` of a fight of `seconds` whose death without recovery `incoming.survival` counts at `counted` seconds."""
    if math.isinf(counted):
        return Window(seconds)
    plain = plain_death(pools, hit, rules, reserve)
    return Window(seconds) if plain is None else Window(seconds, plain, counted)
