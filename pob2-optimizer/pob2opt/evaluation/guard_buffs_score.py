"""The buffers against hits of `Build.buffs` in the scores (#351): the axes of `score_held_buffs` for the skills of `combat.guard_buffs.SKILL_READ`,
and the Sorcery Ward barrier, which every survival timeline of the recovery model has. See docs/specs/granted-buffs.md."""
from __future__ import annotations

import math
from fractions import Fraction

from ..combat import granted_buffs, guard_buffs as gb, held_buffs as hb, incoming, sustain
from ..combat.player_line import Stacks, Use, ready_at

NO_WEAR = "the build wears no Armour, which is the most this skill gives"


def aegis(scorer, build, d, raw):
    """(what the barrier takes, seconds until it is whole again, the damage types) of the build's Sorcery Ward, or None. d: the defence totals; raw:
    the build's stats."""
    b = next((b for b in build.buffs if b.effect == gb.AEGIS), None)
    if b is None or getattr(scorer, "held_buffs", None) is None:
        return None
    s = granted_buffs.own_stats(scorer.held_buffs, gb.AEGIS, b.level, b.quality)
    if any(n not in s for n in gb.AEGIS_READ):
        raise ValueError(f"{gb.AEGIS} level {b.level}: the client states no {[n for n in gb.AEGIS_READ if n not in s]}")
    percent, cap, delay = (s[n] for n in gb.AEGIS_READ)
    value = gb.aegis_value(percent, d["Armour"], d["Evasion"], cap, hb.total(raw, gb.AEGIS_STRENGTH), hb.total(raw, gb.AEGIS_FLAT))
    return float(value * (1 if b.uptime is None else b.uptime)), delay / 1000, gb.EVERY if hb.total(raw, gb.AEGIS_EVERY) else gb.ELEMENTS


def _prevented(m):
    """Physical damage per second the build prevents from the enemy's hits."""
    pools, hit = m.probe["pools"], m.probe["enemy_hit"]
    met = incoming.taken_per_hit(pools, hit, rules=m.scorer.rules)
    return hb.exact(sustain.prevented(pools, hit, met).get("physical", 0)) * hb.exact(hit.hit_rate or 0) * (1 - Fraction(str(round(met.evade_chance, 9))) / 100)


def among(axes):
    """The first axis with the others as its choices; one that gives nothing is none."""
    useful = [x for x in axes if x.defensive]
    if not useful:
        return axes[0]
    useful[0].choices = tuple(useful[1:])
    return useful[0]


def seconds_from(least, window_s):
    """The seconds between two uses the player can choose from, not under `least`: tenths up to two seconds, halves up to five, whole ones up to the
    fight in steps that grow to a tenth of the time. The grid is the same for every build, so a shorter `least` takes no choice away."""
    grid = [*(Fraction(n, 10) for n in range(1, 20)), *(Fraction(n, 2) for n in range(4, 10))]
    n = 5
    while n <= window_s:
        grid.append(Fraction(n))
        n += max(n // 10, 1)
    return [x for x in grid if x >= least and x <= window_s]


def _times(every, window_s):
    """How often the player can use a buff in the fight: a last use that costs more than it gives is left out."""
    return range(math.ceil(window_s / every), 0, -1)


def _guard(m, effect, amount, seconds, gathers, use, spell, **report):
    """The axes of a Guard the player gives itself `gathers` seconds after the last one is gone, by the number of uses."""
    report = {"guard": amount, "duration_s": seconds, "after_s": gathers, "use_s": use, **report}
    if not amount:
        return [hb.Axis(effect, report={**report, "left_out": "it gives no Guard"})]
    return [hb.Axis(effect, uses=(Use(effect, float(use), hold_s=float(seconds), gathers_s=float(gathers), times=n, guard=(float(amount), float(seconds)), pays=m.pays, ends_form=not spell),),
                    defensive=True, report=dict(report)) for n in _times(max(gathers, Fraction(1, 10)), m.enemy.window_s)]


def axis(m, effect, skill, v):
    """The `Axis` of one skill of `combat.guard_buffs.SKILL_READ`; v: its stats in that order."""
    life, window = int(m.probe["totals"]["Life"]), m.enemy.window_s
    if effect == "EncaseInJadePlayer":
        used = [r for r in m.raw if r[1] in (gb.JADE_EVERY, gb.JADE_MAX) and r[2]]
        every = [r[2] for r in used if r[1] == gb.JADE_EVERY]
        most = min(hb.total(m.raw, gb.JADE_MAX), m.snap["rules"]["jade_maximum"])
        if not every or most <= 0:
            return hb.Axis(effect, report={"left_out": f"the build has no source of Jade ({gb.JADE_EVERY}, {gb.JADE_MAX})"})
        if len(every) > 1:
            raise ValueError("Encase in Jade: more than one source of Jade is not covered yet")
        m.consumed += used
        seconds, use, each = m.holds_s(effect, v[1], "guard_flask_damage_absorption", skill["types"]), m.use_s(skill), Fraction(every[0], 1000)
        out = []
        for n in range(most, 0, -1):
            for x in _guard(m, effect, gb.jade_guard(life, v[0], n), seconds, max(n * each, use), use, "Spell" in skill["types"], jade=n):
                x.counts = (("Jade", int(gb.mean_jade(n, each, seconds))),)
                out.append(x)
        return among(out)
    if effect == "StoneWardPlayer":
        active = m.snap["skills"]["StoneWardActivePlayer"]
        ms = next(iter(active["levels"].values()))["stats"][gb.STONE_DURATION]
        seconds, use, got = m.holds_s(effect, ms, "guard_flask_damage_absorption", active["types"]), m.use_s(active), _prevented(m)
        return among([x for t in reversed(seconds_from(max(use, Fraction(1)), window))
                      for x in _guard(m, effect, int(gb.stored(got, v[0], v[1], t)), seconds, t, use, "Spell" in active["types"], prevented_per_s=got)])
    if effect == "CloakOfDarknessPlayer":
        event, _ = m.event("darkness_consumed")
        if event is None or not event.rate:
            return hb.Axis(effect, report={"left_out": "declare the Darkness consumed per second (Scenario.events 'darkness_consumed')"})
        seconds, most = m.holds_s(effect, v[1], "guard_flask_damage_absorption", skill["types"]), m.scenario.darkness
        every, amount = most / event.rate, v[0] * most
        report = {"guard": amount, "duration_s": seconds, "every_s": every, "darkness": most, "assumes": f"each use consumes {most} Darkness"}
        if not amount:
            return hb.Axis(effect, report={**report, "left_out": "it gives no Guard"})
        return hb.Axis(effect, uses=(Use(effect, first_s=float(every), every_s=float(every), hold_s=float(seconds), guard=(float(amount), float(seconds))),), report=report)
    if effect == "BarkskinPlayer":
        worn = sum(x["Armour"] for x in (m.probe.get("items") or {}).values())
        if not worn:
            return hb.Axis(effect, report={"left_out": NO_WEAR})
        seconds = m.holds_s(effect, v[1], "barkskin_buildup", skill["types"])
        scale = m.armour_per_base(worn)
        return hb.Axis(effect, uses=(Stacks(float(v[0]), float(seconds), float(worn), scale),),
                       report={"percent": v[0], "duration_s": seconds, "maximum": worn, "armour_per_base": scale})
    if m.probe["totals"]["EnergyShield"] <= 0:  # Self Sacrifice
        return hb.Axis(effect, report={"left_out": "the build has no Energy Shield"})
    lost, back, use = Fraction(life * v[0], 100), Fraction(v[2], 1000), m.use_s(skill)
    flow = (("energy_shield", float(lost * v[1] / 100 / back), 0.0, float(back)),) if back else ()
    return among([hb.Axis(effect, uses=(Use(effect, float(use), first_s=float(first), every_s=float(t), hold_s=float(back), times=n, flows=flow, takes=(("life", float(lost)),), pays=m.pays, ends_form="Spell" not in skill["types"]),), defensive=True,
                          report={"life_lost_per_use": lost, "energy_shield_per_use": lost * v[1] / 100, "every_s": t, "use_s": use})
                  for t in seconds_from(max(back, use), window) for first in ready_at(use, Fraction(skill["cast_ms"], 1000)) for n in _times(t, window)])
