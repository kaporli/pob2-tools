"""The axes of the skills of `combat.standing_buffs` for `score_held_buffs`, and Withering Presence for `score_dot` (#351, opt-in)."""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from ..combat import aura_effects, held_buffs as hb, incoming, standing_buffs as sb

OUTSIDE = "the enemy stands outside the Presence (Build.distance)"


def near(scorer, build, raw, used=None):
    """Whether the enemy stands in the build's Presence. The rows that set the radius go to `used` when a distance is declared."""
    if build.distance is None:
        return True
    if scorer.auras is None:
        raise ValueError("Build.distance with a buff of the Presence needs the auras snapshot, which holds the Presence radius")
    tribute = dict(build.spirit_inputs).get("tribute", 0)
    if used is not None:
        used += [r for r in raw if r[2] and (r[1] in aura_effects.MOD_PRESENCE or r[1] == aura_effects.PRESENCE_PER_TRIBUTE and tribute)]
    return sb.in_presence(hb.exact(build.distance), hb.exact(aura_effects.presence(scorer.auras, raw, tribute)["metres"]))


def withering(scorer, build, raw):
    """(Withered stacks held by the build's Withering Presence, [(effect, stat)] read). Two sources of the aura count once: the larger."""
    best, read = Fraction(0), []
    skills = [b for b in build.buffs if b.effect in sb.WITHERING]
    if not skills or not near(scorer, build, raw):
        return best, read
    for b in skills:
        skill, stats = scorer.buffs["skills"][b.effect], {}
        for part in skill["sets"]:
            stats.update(part["constants"])
            stats.update(part["levels"].get(str(b.level), {}))
        if not stats.get(sb.DURATION) or not stats.get(sb.WITHER_EVERY):
            raise ValueError(f"{b.effect} level {b.level}: the client states no Withered interval or duration")
        lasts = hb.debuff_s(stats[sb.DURATION], raw, skill["types"], dict(build.spirit_inputs))
        got = lasts / Fraction(stats[sb.WITHER_EVERY], 1000)
        read += [(b.effect, sb.DURATION), (b.effect, sb.WITHER_EVERY)]
        best = max(best, got)
    return best, read


def armed(m, rows):
    """(Evasion, pools, enemy hit) of the build with the defence rows of its other held buffs, which Ghost Dance reads."""
    if not rows:
        return int(m.community.survival["evasion"]), m.probe["pools"], m.probe["enemy_hit"]
    seen = {}
    got = m.scorer._score(replace(m.build, extra_defence_rows=tuple(m.build.extra_defence_rows) + tuple(rows)), m.enemy, seen)
    if got.status != "scored":
        raise ValueError("the defences were not scored: " + "; ".join(got.reasons))
    return int(got.survival["evasion"]), seen["pools"], seen["enemy_hit"]


def axis(m, effect, skill, lv, v, defence=()):
    """The `Axis` of one skill of `combat.standing_buffs.SKILL_READ`; v: its stats in that order; defence: the rows of the other axes."""
    rules, src = m.snap["rules"], f"buff:{effect}"
    if effect in (sb.MALICE, sb.SACRIFICE) and not near(m.scorer, m.build, m.raw, m.consumed):
        return hb.Axis(effect, report={"left_out": OUTSIDE})
    if effect == sb.MALICE:
        weak = rules["critical_weakness"]
        lasts = hb.debuff_s(v[0], m.raw, skill["types"], m.counts, m.consumed)
        stacks = sb.held(lasts, Fraction(v[1], 1000), weak["stacks"])
        return hb.Axis(effect, crit_points=stacks * weak["percent"], report={"uptime": 1, "mean_stacks": stacks, "duration_s": lasts})
    if effect == sb.REMNANTS:
        rate = sb.remnants_per_s(Fraction(v[0], 1000), m.hits_per_s) * hb.exact(m.scenario.remnants)
        return hb.Axis(effect, life_per_s=rate * v[1], report={"remnants_per_s": rate, "life": v[1], "life_per_s": rate * v[1]})
    if effect == sb.GHOST:
        every = m.repeat_s(v[0], skill["types"], v[2])
        evasion, pools, ehit = armed(m, defence)
        landing = incoming.taken_per_hit(pools, ehit, rules=m.scorer.rules)
        taken = hb.exact(ehit.hit_rate * (1 - landing.evade_chance / 100))
        up = sb.shroud_uptime(every, taken, rules["recently_s"])
        per_s = evasion * Fraction(m.mag(v[1]), 6000) * up
        return hb.Axis(effect, energy_shield_per_s=per_s, report={"every_s": every, "uptime": up, "evasion": evasion, "energy_shield_per_s": per_s})
    if effect == sb.PLATING:
        event, why = m.event("armour_broken")
        lasts = m.lasts(effect, v[0], "scavenged_plating_stack", skill["types"])
        stacks = sb.plating(rules["plating_stacks"][m.build.rarity.lower()], lasts, None if event is None or not event.rate else 1 / event.rate, v[2])
        value = hb.scaled(stacks * v[1], m.self_effect)
        return hb.Axis(effect, defence=[hb.row(src, sb.SKILL_READ[effect][1], "Armour", "MORE", value)] if value else [],
                       report={"mean_stacks": stacks, "more_armour": value, **({} if stacks else {"left_out": why or "it never happens"})})
    most = int(m.probe["totals"]["Life"])
    life, base_ms = sb.sacrifice(most, v[1], v[0], v[2])
    lasts, use = m.lasts(effect, base_ms, "blood_sacrament", skill["types"]), m.use_s(skill)
    uptime, share = hb.use_cycle(lasts, Fraction(0), use)
    if not uptime:
        return hb.Axis(effect, optional=True, report={"uptime": uptime, "left_out": "it has no duration"})
    rate, loss = Fraction(most * v[3], 100), -life / max(lasts, use)
    return hb.Axis(effect, [(uptime, [], [])], [], share, True, life_per_s=loss, blood_per_s=rate,
                   report={"uptime": uptime, "duration_s": lasts, "use_s": use, "life_sacrificed": life, "life_per_s": loss,
                           "corrupted_blood_per_s": rate, "not_counted": sb.BLOOD_LIMITS})
