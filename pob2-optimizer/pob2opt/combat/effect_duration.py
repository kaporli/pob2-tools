"""The skill effect duration terms every skill duration shares (#333): totems, traps and banners add them to their own stats.

The client sums its increases in `virtual_skill_effect_duration_+%` (0x27313e0, at least -99), its multipliers in
`virtual_skill_effect_duration_pluspercent_final` (0x2732510) and its added milliseconds in `virtual_additional_skill_effect_duration`
(0x2732b30). The arithmetic and the stat lists are the ones `combat.curses` reads for curses (#368), without the terms only a curse has.
"""
from __future__ import annotations

from . import curses

INC = tuple(s for s in curses.SKILL_INC if s != "curse_skill_effect_duration_+%")
CHAOS = curses.CHAOS_DURATION
FINAL = curses.SKILL_FINAL
BANNER = "banner_duration_+%"
PER = tuple(s for s, (where, *_) in curses.PER.items() if where in ("V", "B"))
# Read by the client for a state or a kind the model does not decide: reported as unread, never dropped in silence.
NOT_READ = {**{s: why for s, why in curses.NOT_READ.items() if s not in ("hex_skill_duration_+%", "totemified_skill_effect_duration_+%")},
            "totemified_skill_effect_duration_+%": "read for a skill a totem uses, not for the totem"}
STATS = (*INC, CHAOS, *FINAL, *PER, *NOT_READ)


def terms(rows, types=(), counts=None, extra=()):
    """(added ms, increased percent, final percent, rows read) of [(source, stat, value)] for a skill with these client types. counts: the
    player's attributes, tribute and charges (`curses.COUNTS`); a term whose count is missing is left to `unread`. extra: the increases of
    the skill's own kind."""
    counts = counts or {}
    added, used = curses.per_count(rows, "B", counts)
    inc, got = curses.total(rows, (*INC, *extra, *((CHAOS,) if "Chaos" in types else ())))
    used += got
    more, got = curses.per_count(rows, "V", counts)
    used += got
    final = curses.product(rows, FINAL, used)
    return added, max(inc + more, curses.V_FLOOR), final, used


def unread(rows, types=(), counts=None):
    """[(source, stat, why)] of the duration rows `terms` did not read."""
    out = []
    for source, stat, value in rows:
        why = NOT_READ.get(stat)
        if stat in PER and curses.PER[stat][1] not in (counts or {}):
            why = f"needs the count {curses.PER[stat][1]!r} (Scenario.counts)"
        elif stat == CHAOS and "Chaos" not in types:
            why = "read for Chaos skills only"
        if why and value:
            out.append((source, stat, why))
    return out


def milliseconds(base, added, increased, *finals):
    """(base + added) x (100 + increased) / 100 x each (100 + final) / 100 in single precision, rounded half away from zero."""
    x = curses.f32(base + added) * curses.factor(increased)
    for f in finals:
        x = curses.f32(x) * curses.factor(f)
    return curses.half_away(x)
