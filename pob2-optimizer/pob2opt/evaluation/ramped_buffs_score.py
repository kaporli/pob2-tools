"""The axes of `score_held_buffs` for the skills of `combat.ramped_buffs.SKILL_READ` (#351). See docs/specs/granted-buffs.md."""
from __future__ import annotations

from fractions import Fraction

from ..combat import held_buffs as hb, ramped_buffs as rb
from ..combat.player_line import Use, ready_at
from .guard_buffs_score import _times, among, seconds_from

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
    wait, use, names = m.cooldown_s(lv, skill["types"]), m.use_s(skill), rb.SKILL_READ[effect]
    haste, each = hb.row(src, names[0], "Speed", "INC", m.mag(speed), ("Spell",)), m.mag(more)

    held_rows = [(haste, *((hb.row(src, names[1], "Damage", "MORE", n * each, ("Spell",)),) if n else ())) for n in range(most + 1)]

    def one(held, every, times, first):
        ends = [*range(min(held, most + 1)), held]  # a second per step of the ramp, then what is left of the form
        spans = [(a, b, rb.flames(a, most)) for a, b in zip(ends, ends[1:])]
        return hb.Axis(
            effect, defensive=True, report={"held_s": held, "every_s": every or None, "cooldown_s": wait, "use_s": use},
            uses=(Use(effect, float(use), first_s=float(first), every_s=float(every), hold_s=float(held), rest_s=float(wait) if waits else 0.0, times=times, ends_at_one=True, pays=m.pays,
                      flows=tuple(("life", -loss / 60 * n, float(a), float(b)) for a, b, n in spans if n)),),
            phases=tuple((a, b, held_rows[n], ()) for a, b, n in spans))
    return among([one(*x, first) for x in rb.demon_plans(wait, use, m.enemy.window_s, bool(waits)) for first in ready_at(use, Fraction(skill["cast_ms"], 1000))])


def axis(m, effect, skill, lv, v):
    """The `Axis` of one skill; v: its stats in the order of `SKILL_READ`."""
    src, names = f"buff:{effect}", rb.SKILL_READ[effect]
    if effect == "DemonFormPlayer":
        return _demon(m, effect, skill, lv, v, src)
    window = m.enemy.window_s
    if effect == "LeylinesPlayer":
        more, drain, respawn = v
        ward, regen = _ward(m)
        if ward <= 0:
            return hb.Axis(effect, report={"left_out": "the build has no Runic Ward to spend"})
        spans = rb.ley_spans(ward, regen, hb.exact(drain) / 60, Fraction(respawn, 1000), window)
        return hb.Axis(effect, cycle=tuple((a, b, (hb.row(src, names[0], "Damage", "MORE", m.mag(more)),), ()) for a, b in spans), cycle_chance=hb.exact(m.scenario.on_path),
                       report={"ward": ward, "ward_regen_per_s": regen, "assumes": "a Leyline where the player stands (on_path)"})
    if effect == "OakswornFlamePlayer":
        gain, life, respawn = v
        share = rb.path_share(life, respawn)
        return hb.Axis(effect, cycle=((Fraction(0), window, (), (("DamageGainAsFire", m.mag(gain)),)),), cycle_chance=share * hb.exact(m.scenario.on_path),
                       report={"lifetime_s": Fraction(life, 1000), "respawn_s": Fraction(respawn, 1000), "assumes": "the player walks on a path when it is back (on_path)"})
    if effect == "JaggedEdgePlayer":
        low, high, most, ms = v
        event, _ = m.event("impale_extracted")
        if "Melee" not in m.tags or not m.attack:
            return hb.Axis(effect, report={"left_out": "the skill is not a Melee Attack"})
        if event is None or not event.rate:
            return hb.Axis(effect, report={"left_out": "declare the Impales extracted per second (Scenario.events 'impale_extracted')"})
        seconds = m.holds_s(effect, ms, "jagged_edge", skill["types"])
        return hb.Axis(effect, cycle=tuple((a, b, (hb.row(src, names[0], "PhysicalMin", "BASE", m.mag(low * n), ("Attack",)),
                                                   hb.row(src, names[1], "PhysicalMax", "BASE", m.mag(high * n), ("Attack",))), ())
                                           for a, b, n in rb.shard_spans(event.rate, seconds, most, window)),
                       report={"most_shards": min(int(event.rate * seconds), most), "duration_s": seconds})
    if effect == "BastionOfLightPlayer":
        regen, buildup, ms = v
        seconds, every = m.holds_s(effect, ms, "bastion_of_light_buff", skill["types"]), rb.bastion_every(buildup, hb.exact(m.scenario.stationary))
        report = {"duration_s": seconds, "every_s": every, "assumes": "the player stands still (stationary)"}
        if every is None or not seconds:
            return hb.Axis(effect, report={**report, "left_out": "it never charges"})
        flows = tuple((res, per_s, 0.0, float(min(seconds, every))) for res, per_s in m.regained(life=regen * m.self_effect))
        return hb.Axis(effect, uses=(Use(effect, first_s=float(every), every_s=float(every), hold_s=float(min(seconds, every)), flows=flows),), report=report)
    life, mana, most, ms = v  # Feast of Flesh
    event, _ = m.event("corpse")
    if event is None or not event.rate:
        return hb.Axis(effect, report={"left_out": "declare the corpses per second (Scenario.events 'corpse')"})
    seconds, use = m.holds_s(effect, ms, "feast_of_flesh_regeneration", skill["types"]), m.use_s(skill)
    out, whole = [], m.regained(life=Fraction(60 * life), mana=Fraction(60 * mana))  # a corpse a second
    for period in seconds_from(max(use, Fraction(1)), window):  # the recovery of the last use runs on beside the next one
        corpses = min(event.rate * period, Fraction(most))
        flows = tuple((res, per_s * float(corpses / seconds), 0.0, float(seconds)) for res, per_s in whole) if seconds else ()
        out += [hb.Axis(effect, uses=(Use(effect, float(use), first_s=float(max(period - use, 0)), every_s=float(period), hold_s=float(seconds), times=n, flows=flows, pays=m.pays, ends_form="Spell" not in skill["types"]),),
                        defensive=True, report={"corpses_per_use": corpses, "every_s": period, "duration_s": seconds, "use_s": use}) for n in _times(period, window)]
    return among(out)
