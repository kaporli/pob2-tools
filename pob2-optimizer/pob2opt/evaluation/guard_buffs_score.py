"""The buffers against hits of `Build.buffs` in the scores (#351): the axes of `score_held_buffs` for the skills of `combat.guard_buffs.SKILL_READ`,
and the Sorcery Ward barrier, which every survival timeline of the recovery model has. See docs/specs/granted-buffs.md."""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from ..combat import guard_buffs as gb, held_buffs as hb, incoming, sustain

NO_WEAR = "the build wears no Armour, which is the most this skill gives"


def aegis(scorer, build, d, raw):
    """(what the barrier takes, seconds until it is whole again, the damage types) of the build's Sorcery Ward, or None. d: the defence totals; raw:
    the build's stats."""
    b = next((b for b in build.buffs if b.effect == gb.AEGIS), None)
    if b is None or getattr(scorer, "held_buffs", None) is None:
        return None
    s = scorer.held_buffs["skills"][gb.AEGIS]["levels"].get(str(b.level), {"stats": {}})["stats"]
    if any(n not in s for n in gb.AEGIS_READ):
        raise ValueError(f"{gb.AEGIS} level {b.level}: the client states no {[n for n in gb.AEGIS_READ if n not in s]}")
    percent, cap, delay = (s[n] for n in gb.AEGIS_READ)
    value = gb.aegis_value(percent, d["Armour"], d["Evasion"], cap, hb.total(raw, gb.AEGIS_STRENGTH), hb.total(raw, gb.AEGIS_FLAT))
    return float(value * (1 if b.uptime is None else b.uptime)), delay / 1000, gb.EVERY if hb.total(raw, gb.AEGIS_EVERY) else gb.ELEMENTS


def _hit(m, armour=0):
    """(damage per type a landing hit does, per type it is prevented, landing hits per second) of the enemy on the build; armour: added to it."""
    pools, hit = m.probe["pools"], m.probe["enemy_hit"]
    if armour:
        pools = replace(pools, armour=pools.armour + armour)
    met = incoming.taken_per_hit(pools, hit, rules=m.scorer.rules)
    share = Fraction(str(round(met.damage_chance, 9))) / 100
    rate = hb.exact(hit.hit_rate or 0) * (1 - Fraction(str(round(met.evade_chance, 9))) / 100)
    return {k: hb.exact(v) * share for k, v in met.taken.items()}, {k: hb.exact(v) for k, v in sustain.prevented(pools, hit, met).items()}, rate


def _guard(effect, kind, amount, seconds, wait, use, **report):
    """The axis of a Guard the player gives itself: `kind` and `wait` as in `Build.extra_guard`. It costs the damage of a use each `wait` seconds, the
    most often it can come."""
    report = {"guard": amount, "duration_s": seconds, kind + "_s": wait, "use_s": use, **report}
    if not amount:
        return hb.Axis(effect, report={**report, "left_out": "it gives no Guard"})
    return hb.Axis(effect, guard=((kind, float(wait), float(amount), float(seconds)),), use_share=min(use / wait, Fraction(1)), defensive=True, report=report)


def among(axes):
    """The first axis with the others as its choices; one that gives nothing is none."""
    first, *rest = axes
    first.choices = tuple(x for x in rest if x.defensive)
    return first


def seconds_from(least, window_s):
    """The seconds between two uses the player can choose from: the least, and whole numbers above it up to the fight, in steps of a second that grow
    to a tenth of the time."""
    out, n = [least], int(least) + 1
    while n <= window_s:
        out.append(Fraction(n))
        n += max(n // 10, 1)
    return out


def axis(m, effect, skill, v):
    """The `Axis` of one skill of `combat.guard_buffs.SKILL_READ`; v: its stats in that order."""
    life = int(m.probe["totals"]["Life"])
    if effect == "EncaseInJadePlayer":
        used = [r for r in m.raw if r[1] in (gb.JADE_EVERY, gb.JADE_MAX) and r[2]]
        every = [r[2] for r in used if r[1] == gb.JADE_EVERY]
        most = min(hb.total(m.raw, gb.JADE_MAX), m.snap["rules"]["jade_maximum"])
        if not every or most <= 0:
            return hb.Axis(effect, report={"left_out": f"the build has no source of Jade ({gb.JADE_EVERY}, {gb.JADE_MAX})"})
        if len(every) > 1:
            raise ValueError("Encase in Jade: more than one source of Jade is not covered yet")
        m.consumed += used
        seconds, use, each = m.lasts(effect, v[1], "guard_flask_damage_absorption", skill["types"]), m.use_s(skill), Fraction(every[0], 1000)
        out = []
        for n in range(most, 0, -1):
            x = _guard(effect, "after", gb.jade_guard(life, v[0], n), seconds, max(n * each, use), use, jade=n)
            x.counts = (("Jade", int(gb.mean_jade(n, each, seconds))),)
            out.append(x)
        return among(out)
    if effect == "StoneWardPlayer":
        active = m.snap["skills"]["StoneWardActivePlayer"]
        ms = next(iter(active["levels"].values()))["stats"][gb.STONE_DURATION]
        seconds, use = m.lasts(effect, ms, "guard_flask_damage_absorption", active["types"]), m.use_s(active)
        _, prevented, rate = _hit(m)
        got = prevented.get("physical", Fraction(0)) * rate
        stores = seconds_from(max(use, Fraction(1)), m.enemy.window_s)
        out = [_guard(effect, "after", int(gb.stored(got, v[0], v[1], t)), seconds, t, use, prevented_per_s=got) for t in reversed(stores)]
        return among(out)
    if effect == "CloakOfDarknessPlayer":
        event, _ = m.event("darkness_consumed")
        if event is None or not event.rate:
            return hb.Axis(effect, report={"left_out": "declare the Darkness consumed per second (Scenario.events 'darkness_consumed')"})
        seconds = m.lasts(effect, v[1], "guard_flask_damage_absorption", skill["types"])
        most = m.scenario.darkness
        return _guard(effect, "every", v[0] * most, seconds, most / event.rate, Fraction(0), darkness=most, assumes=f"each use consumes {most} Darkness")
    if effect == "BarkskinPlayer":
        worn = sum(x["Armour"] for x in (m.probe.get("items") or {}).values())
        if not worn:
            return hb.Axis(effect, report={"left_out": NO_WEAR})
        seconds, window = m.lasts(effect, v[1], "barkskin_buildup", skill["types"]), hb.exact(m.enemy.window_s)
        taken, _, rate = _hit(m, worn)  # with the most Armour it can give, so the loss is the least
        shield = Fraction(int(m.probe["pools"].energy_shield))
        recovery = (m.community.survival.get("recovery") or {})
        back = hb.exact(recovery.get("energy_shield_per_s") or 0)
        double = incoming.CHAOS_ES_MULTIPLIER
        per_s = min(sum((x * (double if k == "chaos" else 1) for k, x in taken.items()), Fraction(0)) * rate, shield / window + max(back, 0) if shield else Fraction(0))
        value = int(min(per_s * v[0] / 100 * seconds * gb.stacks_share(seconds, window), worn))
        return hb.Axis(effect, defence=[hb.row(f"buff:{effect}", gb.SKILL_READ[effect][0], "Armour", "BASE", value)] if value else [],
                       report={"mean_armour": value, "energy_shield_lost_per_s": per_s, "maximum": worn})
    lost = Fraction(life * v[0], 100)  # Self Sacrifice
    if m.probe["totals"]["EnergyShield"] <= 0:
        return hb.Axis(effect, report={"left_out": "the build has no Energy Shield"})
    use = m.use_s(skill)
    return among([hb.Axis(effect, life_per_s=-lost / t, energy_shield_per_s=lost * v[1] / 100 / t, use_share=use / t, defensive=True,
                          report={"life_lost_per_use": lost, "every_s": t, "use_s": use})
                  for t in seconds_from(max(Fraction(v[2], 1000), use), m.enemy.window_s)])
