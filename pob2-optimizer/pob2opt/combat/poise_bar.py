"""The buildup bars of Freeze and Electrocute with the threshold modifier they share (#344).

Client rules (executable, build 27491293; RVAs in docs/specs/elemental-ailments.md):
* one hit adds points to a bar; at the bar's maximum the state is applied and the bar is set to 0;
* the trigger also stores a modifier: `FreezeThresholdModifier` (500) percent for `FreezeModifierDuration` (14) seconds,
  `ElectrocuteThresholdModifier` (500) percent for `ElectrocuteModifierDuration` (15) seconds. The points of a later hit are divided by
  1 + the sum of the stored modifiers / 100;
* the modifiers sit in one list per target. Every bar reads the whole list, so a Freeze also slows Electrocute and the reverse.
  They add up, and each runs out on its own timer, which starts at the trigger (it runs while the state is held);
* a bar does not build while its own state is held: Freeze while the target is frozen, Electrocute while it is electrocuted. Freeze is
  evaluated before Electrocute;
* a hit adds whole points: they are rounded after the division, so a bar of few points moves in steps;
* a hit that triggers "Primed" enemies applies the state at 40, 50, 60 or 70 percent of the bar (`Bar.full`), checked after its own points;
* a bar that got no buildup for `poise_decay_delay_ms` loses `poise_decay_%_per_second` of its maximum a second.

Engine choices: the bars are followed hit by hit, with whole hits: a hit lands or not, crits or not, freezes outright or not. The time
between hits is constant, except the hit after a trigger, which comes half to one and a half intervals later: the hits have no fixed phase
to the end of a state or of a modifier, so the result is the average over that phase. The random numbers are fixed lists of equally
spaced values in a fixed random order, so a result repeats exactly and every chance has its exact share. The result is the average of the
steady state, not of the opening.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache

HITS, TRIGGERS = 40000, 4000   # a run ends at the first of the two
_ZERO = Fraction(0)
_DRAWS = 4096


def _draws(seed):
    values = [(i + 0.5) / _DRAWS for i in range(_DRAWS)]
    random.Random(seed).shuffle(values)
    return values


_KIND, _OUTRIGHT, _PHASE = _draws(1), _draws(2), _draws(3)


@dataclass(frozen=True)
class Bar:
    """One bar. hits: ((chance per event, percent of the bar it builds without modifiers, chance that it applies the state outright), ...) for
    each kind of event that can happen; what is left of the chance builds nothing. Bars that run together list the same kinds in the same
    order. held: seconds the state lasts; modifier: percent stored at the trigger, for modifier_s seconds; immune: seconds after the state
    in which the bar does not build; decay: percent of the bar lost a second after `delay` seconds without buildup; full: percent of the
    bar at which a hit applies the state; points: the bar's maximum in points, 0 for no rounding."""

    name: str
    held: Fraction
    modifier: Fraction
    modifier_s: Fraction
    hits: tuple = ()
    immune: Fraction = _ZERO
    decay: Fraction = _ZERO
    delay: Fraction = _ZERO
    full: Fraction = Fraction(100)
    points: int = 0

    def average(self, interval):
        """(share of events that build, their average percent, their chance to apply the state, percent lost between two of them)."""
        live = [h for h in self.hits if h[0] > 0 and (h[1] > 0 or h[2] > 0)]
        land = sum((h[0] for h in live), _ZERO)
        if not land:
            return _ZERO, _ZERO, _ZERO, _ZERO
        return (land, sum((w * g for w, g, _ in live), _ZERO) / land, sum((w * c for w, _, c in live), _ZERO) / land,
                self.decay * max(interval / land - self.delay, _ZERO))

    def first(self, interval):
        """Seconds until average hits fill the empty bar without modifiers, or None."""
        land, gain, chance, lost = self.average(interval)
        if not land:
            return None
        hits = 1 if gain >= self.full else 1 - (gain - self.full) // (gain - lost) if gain > lost else None
        if chance:   # the expected hit of the first success, or the hit that fills the bar when none came before it
            miss = _ZERO if hits is None else Fraction(str(round(float(1 - chance) ** hits, 12)))
            hits = (1 - miss) / chance
        return None if hits is None else hits * interval / land


def _covered(spans, start, end):
    """Seconds of [start, end) inside at least one of the spans."""
    total, reach = 0.0, start
    for a, b in sorted(spans):
        a, b = max(a, reach), min(b, end)
        if b > a:
            total, reach = total + b - a, b
    return total


def _follow(bars, interval):
    """[(bar index, time)] of the triggers."""
    kinds = []
    for b in bars:
        upto, rows = 0.0, []
        for weight, gain, chance in b.hits:
            upto += float(weight)
            rows.append((upto, float(gain), float(chance)))
        kinds.append(rows)
    rule = [(float(b.held + b.immune), float(b.modifier), float(b.modifier_s), float(b.decay), float(b.delay), float(b.full) - 1e-9, b.points)
            for b in bars]
    count = range(len(bars))
    value, opens, last = [0.0] * len(bars), [0.0] * len(bars), [0.0] * len(bars)
    pool, log, t, phase = [], [], interval, 0
    for hit in range(HITS):
        draw, triggered = _KIND[hit % _DRAWS], False
        for i in count:
            if t < opens[i]:
                continue
            for upto, gain, chance in kinds[i]:
                if draw < upto:
                    break
            else:
                continue
            if not gain and not chance:
                continue
            held, modifier, modifier_s, decay, delay, full, points = rule[i]
            factor = 1.0
            for end, more in pool:
                if end > t:
                    factor += more / 100
            idle = t - last[i] - delay
            had = max(value[i] - decay * idle, 0.0) if idle > 0 else value[i]
            gain /= factor
            if points:
                gain = int(gain * points / 100 + 0.5) * 100 / points
            value[i], last[i] = had + gain, t
            if value[i] >= full or (chance and _OUTRIGHT[(hit + i * 1361) % _DRAWS] < chance):
                value[i], opens[i], triggered = 0.0, t + held, True
                pool = [p for p in pool if p[0] > t] + [(t + modifier_s, modifier)]
                log.append((i, t))
        if triggered:
            if len(log) >= TRIGGERS:
                break
            t += interval * (0.5 + _PHASE[phase % _DRAWS])
            phase += 1
        else:
            t += interval
        soonest = min(opens)
        if t < soonest:   # no bar builds before that: the hits in between change nothing
            t += -((t - soonest) // interval) * interval
    return log


@lru_cache(maxsize=4096)
def _run(bars, interval):
    log = _follow(bars, float(interval)) if interval > 0 and any(b.average(interval)[0] for b in bars) else []
    out = {"bars": {}, "share": _ZERO, "window_s": _ZERO}
    log = log[len(log) // 5:]   # from empty bars to the steady state
    start, end = (log[0][1], log[-1][1]) if log else (0.0, 0.0)

    def exact(x):
        return Fraction(str(round(x, 9)))
    spans = [(i, t, t + float(bars[i].held)) for i, t in log]
    for i, b in enumerate(bars):
        mine = [(a, z) for j, a, z in spans if j == i]
        entry = {"events_per_s": _ZERO, "share": _ZERO, "first_s": b.first(interval) if interval > 0 else None, "events": len(mine)}
        if end > start and mine:
            entry["events_per_s"] = exact(sum(1 for a, _ in mine if a < end) / (end - start))
            entry["share"] = exact(_covered(mine, start, end) / (end - start))
        out["bars"][b.name] = entry
    if end > start:
        out["window_s"] = exact(end - start)
        out["share"] = exact(_covered([(a, z) for _, a, z in spans], start, end) / (end - start))
    return out


def run(bars, interval):
    """The steady state of `bars` (in the client's order of evaluation: freeze, electrocute) under one stream of events, one each `interval`
    seconds. A dict: bars {name: {"events_per_s", "share" (of time the state holds), "first_s" (`Bar.first`), "events"}}, "share" (of
    time at least one state holds), "window_s" (seconds followed). A bar that does not fill within HITS events has no events."""
    return _run(tuple(bars), Fraction(interval))
