"""The axes of `score_held_buffs` for the skills of `combat.ramped_buffs.SKILL_READ` (#351). See docs/specs/granted-buffs.md."""
from __future__ import annotations

import math
from fractions import Fraction

from ..combat import held_buffs as hb, ramped_buffs as rb
from .guard_buffs_score import among, seconds_from

LIFE_REGEN, MANA_REGEN = "base_life_regeneration_rate_per_minute", "base_mana_regeneration_rate_per_minute"


def _ward(m):
    """(maximum Runic Ward, regenerated per second) of the build."""
    from ..combat import ward
    sc, b = m.scorer, m.build
    if sc.conditions is None:
        raise ValueError("Leylines need the condition keywords, which hold the Runic Ward rules")
    got = ward.pool(m.raw, b.items, sc.armour, m.probe["totals"]["Life"], sc.conditions, sc._ward_cost(b), float(m.probe["rate"]), level=b.level,
                    item_defences=m.probe.get("items"))
    m.consumed += [r for r in m.raw if r[1] in ward.READ and r[2]]
    return Fraction(got["maximum"]), max(hb.exact(got["regen_per_s"]) - hb.exact(got["spend_per_s"]), Fraction(0))


def _demon(m, effect, skill, lv, v, src):
    if not m.spell:
        return hb.Axis(effect, report={"left_out": "a skill that is not a Spell ends the form"})
    speed, more, loss, waits = v
    stated = [r for r in m.raw if r[1] in (rb.FLAMES_MAX, rb.FLAMES_FREE) and r[2]]
    m.consumed += stated
    most = hb.total(stated, rb.FLAMES_MAX) or m.snap["rules"]["demonflame"]["maximum"]  # the notable that grants the skill states what its text does
    most = max(int(m.enemy.window_s), 1) if hb.total(stated, rb.FLAMES_FREE) else max(most, 0)
    pools, recovery = m.probe["pools"], m.community.survival.get("recovery") or {}
    gain = max(hb.exact(recovery.get("life_per_s") or 0), Fraction(0))
    wait, use = m.cooldown_s(lv, skill["types"]), m.use_s(skill)
    times = rb.demon_times(max(int(pools.life) - 1, 0), gain, Fraction(loss, 60), most, wait, use, m.enemy.window_s, m.mag(speed), m.mag(more), bool(waits))
    if not times:
        return hb.Axis(effect, report={"uptime": Fraction(0), "left_out": "the Life it takes is more than what it gives is worth"})

    def one(held, cycle):
        taken, mean = rb.flames(held, most)
        whole = math.floor(mean * m.mag(more))
        part = mean * m.mag(more) - whole
        states = [(p * held / cycle, [hb.row(src, rb.SKILL_READ[effect][0], "Speed", "INC", m.mag(speed), ("Spell",)),
                                      hb.row(src, rb.SKILL_READ[effect][1], "Damage", "MORE", x, ("Spell",))], [])
                  for p, x in ((1 - part, whole), (part, whole + 1)) if p]
        drain = Fraction(loss, 60) * taken / cycle
        return hb.Axis(effect, states, use_share=use / cycle, optional=True, defensive=True, life_per_s=-drain,
                       report={"uptime": held / cycle, "held_s": held, "every_s": cycle, "mean_demonflames": mean, "life_lost_per_s": drain, "use_s": use,
                               "assumes": rb.DEMON_WHY})
    return among([one(*x) for x in times])


def axis(m, effect, skill, lv, v):
    """The `Axis` of one skill; v: its stats in the order of `SKILL_READ`."""
    src, names = f"buff:{effect}", rb.SKILL_READ[effect]
    if effect == "DemonFormPlayer":
        return _demon(m, effect, skill, lv, v, src)
    if effect == "LeylinesPlayer":
        more, drain, respawn = v
        ward, regen = _ward(m)
        if ward <= 0:
            return hb.Axis(effect, report={"left_out": "the build has no Runic Ward to spend"})
        share, seconds = rb.ley_share(ward, regen, hb.exact(drain) / 60, Fraction(respawn, 1000))
        up = share * hb.exact(m.scenario.on_path)
        return hb.Axis(effect, [(up, [hb.row(src, names[0], "Damage", "MORE", m.mag(more))], [])] if up else [],
                       report={"uptime": up, "on_one_s": seconds, "ward": ward, "ward_regen_per_s": regen, "assumes": "a Leyline where the player stands (on_path)"})
    if effect == "OakswornFlamePlayer":
        gain, life, respawn = v
        up = Fraction(life, life + respawn) * hb.exact(m.scenario.on_path)
        return hb.Axis(effect, [(up, [], [("DamageGainAsFire", m.mag(gain))])] if up else [],
                       report={"uptime": up, "assumes": "the player walks on a path when it is back (on_path)"})
    if effect == "JaggedEdgePlayer":
        low, high, most, ms = v
        event, _ = m.event("impale_extracted")
        if "Melee" not in m.tags or not m.attack:
            return hb.Axis(effect, report={"left_out": "the skill is not a Melee Attack"})
        if event is None or not event.rate:
            return hb.Axis(effect, report={"left_out": "declare the Impales extracted per second (Scenario.events 'impale_extracted')"})
        seconds = m.lasts(effect, ms, "jagged_edge", skill["types"])
        shards = min(event.rate * seconds, Fraction(most))
        states = [(p, [hb.row(src, names[0], "PhysicalMin", "BASE", m.mag(low * n), ("Attack",)), hb.row(src, names[1], "PhysicalMax", "BASE", m.mag(high * n), ("Attack",))], [])
                  for p, n in hb.bracket(shards)]
        return hb.Axis(effect, states, report={"mean_shards": shards, "duration_s": seconds})
    if effect == "BastionOfLightPlayer":
        regen, buildup, ms = v
        seconds = m.lasts(effect, ms, "bastion_of_light_buff", skill["types"])
        up = rb.bastion_share(buildup, seconds, hb.exact(m.scenario.stationary))
        return hb.Axis(effect, stats=((src, LIFE_REGEN, float(regen * m.self_effect * up)),) if up else (), report={"uptime": up, "duration_s": seconds, "assumes": "the player stands still (stationary)"})
    life, mana, most, ms = v  # Feast of Flesh
    event, _ = m.event("corpse")
    if event is None or not event.rate:
        return hb.Axis(effect, report={"left_out": "declare the corpses per second (Scenario.events 'corpse')"})
    seconds, use = m.lasts(effect, ms, "feast_of_flesh_regeneration", skill["types"]), m.use_s(skill)
    out = []
    for period in seconds_from(max(seconds, use), m.enemy.window_s):  # the recovery of one use runs out before the next
        corpses = min(event.rate * period, Fraction(most))
        per_minute = 60 * corpses / period
        out.append(hb.Axis(effect, use_share=min(use / period, Fraction(1)), defensive=True,
                           stats=((src, LIFE_REGEN, float(life * per_minute)), (src, MANA_REGEN, float(mana * per_minute))),
                           report={"corpses_per_use": corpses, "every_s": period, "use_s": use}))
    return among(out)
