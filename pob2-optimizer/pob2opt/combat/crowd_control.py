"""Stun, pin and crowd control by the client's own functions (#345, opt-in): immobilisation buildup, the final buildup multipliers, which
damage pins, attribute and recent-event stun thresholds, Blind, Maim, Intimidate, Pacify and Culling Strike. Used by
`ClientScorer.score_stun` when its scenario is a `crowd_control.Scenario`; a `stun.Scenario` scores as before. See docs/specs/action-rules.md.

Executable rules (static analysis, build 27491293, RVAs, no code kept):
* Heavy Stun buildup per damage type (0x27e2d60 and its siblings to 0x27e49f0): (100 + stun increases + immobilisation increases) times the
  finals, rounded half away from zero. The finals multiply (0x27e23f0); the immobilisation final (0x27f9d00) counts here and for Pin. None with `cannot_stun`, `cannot_heavy_stun` or
  `support_pin_buildup_pin_instead_of_stun` (0x27e2d10). `local_double_hit_damage_stun_build_up` doubles that weapon's (0x27e2a10).
* Pin buildup per type (0x27e90a0 and siblings): (100 + pin increases + immobilisation increases) times the pin finals; the stun increases, the
  stun finals and the physical bonus join only with `support_pin_buildup_pin_instead_of_stun`. Pin duration (0x27ebb60): the increases, then
  the finals.
* Damage that pins (0x27804a0 to 0x2780690): none with `cannot_pin`; every type with `base_all_damage_can_pin`, `all_projectile_damage_can_pin`
  on a projectile or `all_spell_damage_can_pin` on a spell; physical with `base_physical_damage_can_pin` or
  `support_pin_physical_damage_can_pin`; each other type with its own flag.
* Player threshold: the flat amounts add (0x27dfb10; per Strength and per Dexterity times the attribute), the increases add (0x27e0150).
* Blind chance per hit adds the local, the attack and the global chance (0x276ccf0). The Blind effect is `blind_effect_+%` (0x2709280).
* The life share a Culling Strike kills at (0x2718da0 to 0x2719070): the popup's share times (100 + threshold increases) / 100, rounded half away
  from zero, at most 100.

Popups: Blind lowers Accuracy and Evasion ("less"), Maim lowers Evasion ("reduced"), Intimidate raises the damage taken and lowers the damage
dealt, a Pinned enemy cannot evade, a Pacified enemy cannot deal damage, "recently" is a number of seconds (`catalog.action_stats` rules).

**Model choices.** The share of time a state holds is 1 - exp(-chance x landing hits per second x duration), as for Daze. The enemy's Evasion and
Accuracy are their averages over time, and that enemy is scored again. The landing rate that sets these shares is the one before the states.
Intimidate multiplies the dps (no other increased damage taken of the enemy is joined). "Recently" shares come from the model's own rates and
enter the threshold as their average; the stun rate they depend on is solved by iteration from no stun. A Culling Strike multiplies the dps by
1 / (1 - share). Full life, Rage and shapeshifting are declared.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from fractions import Fraction

from . import incoming, stun
from .action_timing import rounded

READER = "crowd control rules (opt-in, score_stun with a crowd_control.Scenario)"
TYPES = stun.TYPES
IMMOBILISE = "hit_damage_immobilisation_multiplier_+%"
IMMOBILISE_FINAL = "ascendancy_tactician_suppressing_fire_hit_damage_immobilisation_multiplier_+%_final"
STUN_FINALS = ("active_skill_hit_damage_stun_multiplier_+%_final", "support_overpower_hit_damage_stun_multiplier_+%_final",
               "support_brink_hit_damage_stun_multiplier_+%_final", "support_fury_hit_damage_stun_multiplier_+%_final")
LOCAL_DOUBLE = "local_double_hit_damage_stun_build_up"
PIN_FINALS = ("active_skill_pins_as_though_dealt_damage_+%_final", "support_pin_pin_buildup_+%_final")
PIN_DURATION_FINALS = ("support_pin_pin_duration_+%_final", "support_pinned_pin_duration_+%_final")
PIN_INSTEAD = "support_pin_buildup_pin_instead_of_stun"
PIN_FLAGS = {"base_all_damage_can_pin": "all", "all_projectile_damage_can_pin": "projectile", "all_spell_damage_can_pin": "spell",
             "base_physical_damage_can_pin": "physical", "support_pin_physical_damage_can_pin": "physical", "base_fire_damage_can_pin": "fire",
             "base_cold_damage_can_pin": "cold", "base_lightning_damage_can_pin": "lightning", "base_chaos_damage_can_pin": "chaos"}
# stat: (kind of hit it needs: None, "attack", "weapon" (an attack with the worn weapon) or "crit", chance or None for a flag that always does)
BLIND = {"global_chance_to_blind_on_hit_%": None, "attacks_chance_to_blind_on_hit_%": "attack", "local_chance_to_blind_on_hit_%": "weapon",
         "%_chance_to_blind_on_critical_strike": "crit"}
MAIM = {"maim_on_hit_%": "attack", "local_maim_on_hit_%": "weapon"}
MAIM_ALWAYS = {"global_maim_on_hit": None, "local_maim_on_hit": "weapon", "local_always_maim_on_crit": "crit weapon"}
INTIMIDATE = {"chance_to_intimidate_on_hit_%": None}
BLIND_EFFECT, INTIMIDATE_EFFECT = "blind_effect_+%", "base_intimidate_effect_+%"
CANNOT = {"cannot_inflict_blind": "blind", "cannot_inflict_maim": "maim", "cannot_pin": "pin", "cannot_stun": "heavy", "cannot_heavy_stun": "heavy",
          "cannot_daze": "daze"}
CULL, CULL_THRESHOLD, CULL_RARE = ("kill_enemy_on_hit_if_under_10%_life", "base_culling_strike_threshold_+%",
                                   "culling_strike_threshold_+%_vs_rare_or_unique_monsters")
PACIFY = "enemies_you_pin_are_pacified"
PER_ATTRIBUTE = {"stun_threshold_+_per_strength": "Strength", "stun_threshold_+_per_dexterity": "Dexterity"}
NOT_RECENT, RECENT = "stun_threshold_+%_when_not_stunned_recently", "stun_threshold_+%_if_stunned_recently"
PER_STUN, PER_HIT = "stun_threshold_+%_per_number_of_times_stunned_recently", "stun_threshold_+%_for_each_time_hit_recently_up_to_100%"
PER_RAGE, FULL_LIFE, CHANNELLING = "stun_threshold_+%_per_rage", "stun_threshold_+%_when_on_full_life", "stun_threshold_+%_while_channelling"
SHAPESHIFTED = {"stun_threshold_+%_while_shapeshifted": "threshold", "hit_damage_stun_multiplier_+%_while_shapeshifted": "stun"}
THRESHOLD = (NOT_RECENT, RECENT, PER_STUN, PER_HIT, PER_RAGE, FULL_LIFE, CHANNELLING, *PER_ATTRIBUTE)
NO_STUN = {"skill_cannot_be_stunned": None, "cannot_be_light_stunned_while_channelling": "Channel"}
ATTRIBUTE_KEYS = {"Strength": ("Str", "Strength"), "Dexterity": ("Dex", "Dexterity")}


@dataclass(frozen=True)
class Scenario(stun.Scenario):
    """`stun.Scenario`, scored with the client's functions. `pins` is ignored: the build's own stats state which damage pins. rage: current
    Rage (declared). conditions: "full_life" and "shapeshifted" are read here ("channelling" follows from the skill)."""

    rage: int = 0


def _finals(values):
    out = Fraction(1)
    for v in values:
        out *= max(Fraction(100 + v, 100), Fraction(0))
    return out


def read(rows, tags, attack, scenario):
    """The crowd control numbers of raw rows [(source, stat, value)]. used: {row: part}; skipped: rows with a reason."""
    melee_weapon = attack
    out = {"immobilise": 0, "immobilise_finals": [], "stun_finals": [], "pin_finals": [], "pin_duration_finals": [], "pin_types": set(), "pin_instead": False,
           "blind": 0, "blind_crit": 0, "maim": 0, "maim_crit": 0, "intimidate": 0, "blind_effect": 0, "intimidate_effect": 0, "cannot": set(),
           "cull": False, "cull_inc": 0, "pacify": False, "threshold": {s: 0 for s in THRESHOLD}, "shape_stun": 0, "shape_threshold": 0,
           "no_stun": False, "used": {}, "skipped": []}

    def meets(source, need):
        if need is None or need == "crit":
            return None
        if need == "attack":
            return None if attack else "attacks only"
        if need in ("weapon", "crit weapon"):
            return None if melee_weapon and source.startswith("item:Weapon") else "weapon stat: needs an attack with the worn weapon"
        return None if need in tags else f"the skill is not of the type {need}"

    for row in rows:
        source, stat, value = row
        part = why = None
        if stat == IMMOBILISE:
            out["immobilise"], part = out["immobilise"] + value, "buildup"
        elif stat == IMMOBILISE_FINAL:
            out["immobilise_finals"].append(value)
            part = "buildup"
        elif stat in STUN_FINALS:
            out["stun_finals"].append(value)
            part = "stun final"
        elif stat == LOCAL_DOUBLE:
            why = meets(source, "weapon")
            if why is None and value:
                out["stun_finals"].append(100)
                part = "stun final"
        elif stat in PIN_FINALS or stat in PIN_DURATION_FINALS:
            out["pin_finals" if stat in PIN_FINALS else "pin_duration_finals"].append(value)
            part = "pin"
        elif stat == PIN_INSTEAD:
            out["pin_instead"], part = bool(value), "pin"
        elif stat in PIN_FLAGS:
            kind = PIN_FLAGS[stat]
            if (kind == "projectile" and "Projectile" not in tags) or (kind == "spell" and attack):
                why = f"needs a {kind}"
            elif value:
                out["pin_types"] |= set(TYPES) if kind in ("all", "projectile", "spell") else {kind}
                part = "pin"
        elif stat in BLIND or stat in MAIM or stat in MAIM_ALWAYS or stat in INTIMIDATE:
            name, need, v = (("blind", BLIND[stat], value) if stat in BLIND else ("maim", MAIM[stat], value) if stat in MAIM
                             else ("maim", MAIM_ALWAYS[stat], 100 if value else 0) if stat in MAIM_ALWAYS else ("intimidate", INTIMIDATE[stat], value))
            why = meets(source, need)
            if why is None:
                out[name + ("_crit" if need and need.startswith("crit") else "")] += v
                part = name
        elif stat == BLIND_EFFECT:
            out["blind_effect"], part = out["blind_effect"] + value, "blind"
        elif stat == INTIMIDATE_EFFECT:
            out["intimidate_effect"], part = out["intimidate_effect"] + value, "intimidate"
        elif stat in CANNOT:
            if value:
                out["cannot"].add(CANNOT[stat])
                part = "cannot"
        elif stat == CULL:
            out["cull"], part = out["cull"] or bool(value), "cull"
        elif stat == CULL_THRESHOLD:
            out["cull_inc"], part = out["cull_inc"] + value, "cull"
        elif stat == CULL_RARE:
            if scenario.rarity in ("rare", "unique"):
                out["cull_inc"], part = out["cull_inc"] + value, "cull"
            else:
                why = "the enemy is not rare or unique"
        elif stat == PACIFY:
            out["pacify"], part = out["pacify"] or bool(value), "pin"
        elif stat in SHAPESHIFTED:
            if "shapeshifted" not in scenario.conditions:
                why = "condition not declared: shapeshifted"
            else:
                key = "shape_" + SHAPESHIFTED[stat]
                out[key], part = out[key] + value, "buildup" if key == "shape_stun" else "taken"
        elif stat in THRESHOLD:
            if stat == FULL_LIFE and "full_life" not in scenario.conditions:
                why = "condition not declared: full_life"
            elif stat == CHANNELLING and "Channel" not in tags:
                why = "the skill is not channelled"
            elif stat == PER_RAGE and not scenario.rage:
                why = "no Rage declared"
            else:
                out["threshold"][stat] += value
                part = "taken"
        elif stat in NO_STUN:
            why = meets(source, NO_STUN[stat])
            if why is None and value:
                out["no_stun"], part = True, "taken"
        if why:
            out["skipped"].append((*row, why))
        elif part:
            out["used"][row] = part
    return out


def share(chance_pct, crit_pct_chance, crit, land, duration):
    """(chance per landing hit, share of time) of a state from its chance on any hit and on a Critical Hit (percent)."""
    p = min(max(Fraction(chance_pct), Fraction(0)), Fraction(100)) / 100
    c = min(max(Fraction(crit_pct_chance), Fraction(0)), Fraction(100)) / 100 * Fraction(crit)
    p = 1 - (1 - p) * (1 - c)
    if not p or not land or duration <= 0:
        return p, Fraction(0)
    return p, stun._sig(1 - math.exp(-float(p * land * duration)))


def cull_share(rules, rarity, increase):
    """The share of life (a fraction) a Culling Strike kills at."""
    return Fraction(min(100, max(0, rounded(Fraction(rules["cull_" + rarity + "_pct"] * max(0, 100 + increase), 100)))), 100)


def recent(solve, got, hits_per_s, window):
    """(threshold increase, result) with the shares of the "recently" stats. solve(increase) gives the `stun.taken` result."""
    t = got["threshold"]
    per_hit = min(Fraction(100), stun._sig(t[PER_HIT] * hits_per_s * window)) if t[PER_HIT] > 0 else Fraction(0)
    u, inc, res = Fraction(0), Fraction(0), None
    moving = t[NOT_RECENT] or t[RECENT] or t[PER_STUN]
    for _ in range(60 if moving else 1):
        inc = per_hit + t[NOT_RECENT] * (1 - u) + t[RECENT] * u
        if t[PER_STUN] and res is not None:
            inc += t[PER_STUN] * res["stuns_per_s"] * window
        inc = stun._sig(inc)
        res = solve(inc)
        u = stun._sig((u + Fraction(1 - math.exp(-float(res["stuns_per_s"] * window)))) / 2)
    return inc, res


def pin(snapshot, inp, got, scenario, hit, crit, crit_p, land, melee):
    """The Pin cycle of the damage types that pin (a `stun.cycle` dict with per_hit and duration_s)."""
    r, c, ot = snapshot["rules"], snapshot["constants"], snapshot["ot"]["monster"]
    poise = stun.poise_threshold(snapshot, scenario.enemy_level, scenario.rarity, scenario.variety)
    more = 1 + Fraction(r["player_physical_more"], 100)
    damage = Fraction(0)
    for t in got["pin_types"]:
        d = (1 - crit_p) * hit.get(t, 0) + crit_p * crit.get(t, 0)
        damage += d * (more if t == "physical" and got["pin_instead"] else 1)
    inc = inp.pin_inc + got["immobilise"] + ((inp.buildup_inc + got["shape_stun"]) if got["pin_instead"] else 0)
    finals = _finals(got["pin_finals"] + got["immobilise_finals"]) * (_finals(got["stun_finals"]) * (more if melee else 1) if got["pin_instead"] else 1)
    pct = rounded(max(100 + inc, 0) * finals)
    per_hit = damage * Fraction(c["PinDamageScale"]).limit_denominator(10 ** 6) / poise * pct
    duration = Fraction(c["PinDuration"]) * max(100 + inp.pin_duration_inc, Fraction(0)) / 100 * _finals(got["pin_duration_finals"])
    out = stun.cycle(per_hit, land, duration, Fraction(c["PinThresholdModifier"]), Fraction(c["PinModifierDuration"]),
                     Fraction(ot["poise_decay_delay_ms"], 1000), Fraction(ot["poise_decay_%_per_second"]), Fraction(0))
    out.update(per_hit=per_hit, duration_s=duration, types=sorted(got["pin_types"]))
    return out


def score(scorer, build, enemy, scenario):
    """`ClientScorer.score_stun` with a `crowd_control.Scenario`: a `StunScore` with the rule suffix `+stun+control`."""
    from ..evaluation import client_score as cs

    snap = scorer.stun
    rule = scorer.rule + "+stun+control"
    probe = {}
    community = scorer._score(build, enemy, probe)

    def refused(*why):
        return cs.StunScore(community, "refused", reasons=tuple(why), rule=rule)

    if community.status != "scored":
        return refused("community score refused", *community.reasons)
    if "ailment_hit" not in probe or "pools" not in probe:
        return refused("stun: a build with several hands is not modelled")
    rows = list(scorer.raw_stats(build)) + scorer._action_rows(build) + [tuple(r) for r in scenario.stats]
    rules = scorer.actions["rules"]
    tags = scorer.replay.skill_tags(build.skill)
    melee, attack = "Melee" in tags, "Attack" in tags
    weapon = next((w for w in scorer.weapons if any(i.get("base_id") == w["base_id"] and i.get("slot") == "Weapon 1" for i in build.items)), None)
    got = read(rows, tags, attack, scenario)
    if got["cannot"] & {"pin"}:
        got["pin_types"] = set()
    # the stats this module reads itself are not passed to the first model
    inp = stun.read_stats(snap, [r for r in rows if r[1] not in THRESHOLD], melee, "Projectile" in tags, weapon["class_id"] if weapon else None,
                          attack, frozenset(scenario.conditions))
    if "daze" in got["cannot"]:
        inp.daze_chance = Fraction(0)
    _, crit_mult, crit_pct, hit_pct, rate = probe["ailment_hit"]
    crit_p = Fraction(crit_pct) / 100
    window = Fraction(rules["recently_s"])
    try:
        # 1. the states a hit inflicts, from the landing rate of the community score
        land = Fraction(rate) * Fraction(hit_pct, 100)
        states = {}
        for name in ("blind", "maim", "intimidate"):
            chance, crit_chance = got[name], got.get(name + "_crit", 0)
            if name in got["cannot"]:
                chance = crit_chance = 0
            p, up = share(chance, crit_chance, crit_p, land, rules[name + "_duration_s"])
            states[name] = {"chance_per_hit": p, "uptime": up}
        if any("Intimidated" == (s[0] if isinstance(s, (tuple, list)) else s) for s in build.enemy_states):
            states["intimidate"]["uptime"] = Fraction(0)  # the build declares the state: the hit model already applies it
        hit, crit = stun.hit_averages(probe["ailment_hit"][0], crit_mult, enemy.enemy, scorer.rules)
        pinned = pin(snap, inp, got, scenario, hit, crit, crit_p, land, melee) if got["pin_types"] else None
        pin_up = pinned["downtime"] if pinned else Fraction(0)
        blind = min(Fraction(1), Fraction(rules["blind_less_pct"], 100) * max(100 + got["blind_effect"], 0) / 100)
        weak = max(100 + got["intimidate_effect"], 0) * Fraction(1, 100)
        states["blind"]["less"] = blind
        # 2. the enemy with the time average of those states
        evasion = (enemy.enemy.evasion * (1 - blind * states["blind"]["uptime"]) * (1 - Fraction(rules["maim_evasion_pct"], 100) * states["maim"]["uptime"])
                   * (1 - pin_up))
        accuracy = enemy.hit.accuracy * (1 - blind * states["blind"]["uptime"])
        dealt_less = Fraction(rules["intimidate_dealt_pct"]) * weak * states["intimidate"]["uptime"]
        after = replace(enemy, enemy=replace(enemy.enemy, evasion=int(evasion)), hit=replace(enemy.hit, accuracy=int(accuracy)))
        probe2 = {}
        base = scorer._score(build, after, probe2)
        if base.status != "scored":
            return refused("control: " + "; ".join(base.reasons))
        ranges, crit_mult, crit_pct, hit_pct, rate = probe2["ailment_hit"]
        # 3. Heavy Stun with the client's folding
        heavy = 0 if got["cannot"] & {"heavy"} or got["pin_instead"] else rounded(
            max(100 + inp.buildup_inc + got["immobilise"] + got["shape_stun"], 0) * _finals(got["stun_finals"] + got["immobilise_finals"]))
        inp2 = _copy(inp, buildup_inc=Fraction(heavy - 100))
        hit, crit = stun.hit_averages(ranges, crit_mult, after.enemy, scorer.rules)
        dealt = stun.dealt(snap, inp2, replace(scenario, pins=False), hit, crit, Fraction(crit_pct) / 100, Fraction(hit_pct, 100), Fraction(rate), melee)
        if pinned:
            dealt["pin"] = pinned
        dealt["states"] = states
        # 4. what the player takes
        pools = probe2["pools"]
        ehit = probe2["enemy_hit"]
        if dealt_less:
            ehit = replace(ehit, reduced_pct=float(100 - (100 - Fraction(ehit.reduced_pct)) * (100 - dealt_less) / 100))
        landing = incoming.taken_per_hit(pools, ehit, rules=scorer.rules)
        enemy_melee = scenario.enemy_melee if scenario.enemy_melee is not None else getattr(ehit, "source", "") == "strike"
        totals = probe2.get("totals", {})
        flat = sum((got["threshold"][s] * Fraction(next((totals[k] for k in ATTRIBUTE_KEYS[a] if k in totals), 0))
                    for s, a in PER_ATTRIBUTE.items()), Fraction(0))
        fixed = (got["threshold"][FULL_LIFE] + got["threshold"][CHANNELLING] + got["threshold"][PER_RAGE] * scenario.rage + got["shape_threshold"])
        still = inp.cannot_light_stun or got["no_stun"]

        def solve(increase):
            return stun.taken(snap, _copy(inp, threshold_inc=inp.threshold_inc + fixed + increase, threshold_add=inp.threshold_add + flat,
                                          cannot_light_stun=still), base.survival["life"], base.survival["energy_shield"], landing.taken,
                              ehit.hit_rate, landing.evade_chance, enemy_melee)
        extra, taken = recent(solve, got, Fraction(ehit.hit_rate) * (1 - Fraction(landing.evade_chance) / 100), window)
    except ValueError as exc:
        return refused(str(exc))
    taken["threshold_increase_recent"] = extra
    down, stunned = dealt["heavy_stun"]["downtime"], taken["stunned_share"]
    quiet = pin_up if got["pacify"] else Fraction(0)
    ehit2 = replace(ehit, hit_rate=ehit.hit_rate * float((1 - down) * (1 - quiet)))
    pools2 = pools
    if getattr(pools, "block", ()):
        pools2 = replace(pools, block=tuple((src, v * float(1 - stunned)) for src, v in pools.block))
    s2 = incoming.survival(pools2, ehit2, enemy.window_s, rules=scorer.rules)
    survival = {"hits": cs._sig(s2.hits), "total_hits": cs._sig(s2.total_hits), "time_to_death": cs._sig(s2.time_to_death),
                "survives": not s2.dies_before, "window_s": enemy.window_s, "enemy_hit_rate": cs._sig(ehit2.hit_rate)}
    weighted = scorer._state_weighting(build, after, base, {"heavy": down, "dazed": dealt["daze"]["uptime"], "pinned": pin_up})
    if weighted["refused"]:
        return refused(*weighted["refused"])
    cull = cull_share(rules, scenario.rarity, got["cull_inc"]) if got["cull"] else Fraction(0)
    if cull >= 1:
        return refused("control: a Culling Strike threshold of the whole life leaves no dps to state")
    taken_more = 1 + Fraction(rules["intimidate_taken_pct"], 100) * weak * states["intimidate"]["uptime"]
    dps = stun.tidy(weighted["dps"] * (1 - stunned) * taken_more / (1 - cull))
    dealt["culling_share"] = cull
    live = {"buildup": heavy > 0 or pinned is not None, "stun final": heavy > 0 or (got["pin_instead"] and pinned is not None), "pin": pinned is not None,
            "taken": True, "cannot": True, "cull": got["cull"], **{n: states[n]["uptime"] > 0 for n in states}}
    applied = ({"heavy"} if heavy else set()) | {"taken"} | ({"pin"} if pinned else set()) | ({"daze"} if dealt["daze"]["chance_per_hit"] else set())
    if got["pin_instead"] and pinned:
        applied.add("heavy")
    consumed, skipped = stun.used(inp, applied)
    for row, part in got["used"].items():
        if live[part]:
            consumed.append(row)
        else:
            skipped.append((*row, f"feeds {part}: it does not happen in this scenario"))
    consumed = list(dict.fromkeys(list(consumed) + weighted["consumed"]))
    names = {**stun.ROW_NAMES, **stun.STATE_ROW_NAMES}
    cov, moved = scorer._coverage_with_ailments(community, consumed, names)
    dealt, taken = stun.tidy(dealt), stun.tidy(taken)
    out = cs.StunScore(community, "scored", dps, community.dps, stun.tidy(down), stun.tidy(stunned), dealt, taken, survival, weighted["states"],
                       tuple(consumed), tuple(skipped + got["skipped"]), moved, cov, cov >= scorer.threshold, NOT_MODELLED, (), rule)
    return replace(out, digest=cs.content_hash(out.as_dict()))


def _copy(inp, **changes):
    out = stun.Inputs()
    out.__dict__.update(inp.__dict__)
    out.__dict__.update(changes)
    return out


NOT_MODELLED = ("Knockback: no damage or defence number depends on it", "player Heavy Stun (shield raise, parry, sprint): not modelled",
                "enemy Light Stun: not modelled", "a pinned enemy still hits (the client text stops its movement and evasion only)",
                "stun triggers and effects on a stunned, pinned or blinded enemy other than hit rows with a simple condition: not read")

# Read as a number for any skill and it changes the dps or the survival, but only with a second opt-in beside the stun model: partial.
EVERY_SKILL = (IMMOBILISE, IMMOBILISE_FINAL, BLIND_EFFECT, "global_chance_to_blind_on_hit_%", "%_chance_to_blind_on_critical_strike", *INTIMIDATE, INTIMIDATE_EFFECT,
           CULL_THRESHOLD, *PER_ATTRIBUTE, NOT_RECENT, RECENT, PER_STUN, PER_HIT, "hit_damage_pin_multiplier_+%", "pin_duration_+%")
SECOND = "a number for every skill, behind a second opt-in: the actions snapshot and a crowd_control.Scenario on top of the stun model"
ATTACK, WEAPON = "read only for attacks", "read only for an attack with the worn weapon"
FLAG = "a rule flag: the model recognises it and reads no number"
PARTIAL = {**{s: SECOND for s in EVERY_SKILL}, "attacks_chance_to_blind_on_hit_%": ATTACK, "maim_on_hit_%": ATTACK, "local_chance_to_blind_on_hit_%": WEAPON, "local_maim_on_hit_%": WEAPON,
           "local_maim_on_hit": WEAPON, "local_always_maim_on_crit": WEAPON, LOCAL_DOUBLE: WEAPON, "global_maim_on_hit": FLAG, CULL: FLAG, PACIFY: FLAG,
           PIN_INSTEAD: FLAG, **{s: FLAG for s in (*PIN_FLAGS, *CANNOT, "skill_cannot_be_stunned")},
           "cannot_be_light_stunned_while_channelling": FLAG, CULL_RARE: "read only against a rare or unique enemy",
           PER_RAGE: "needs a declared amount of Rage", FULL_LIFE: "applies only when the scenario declares the condition",
           CHANNELLING: "read only for channelled skills", **{s: "applies only when the scenario declares the condition" for s in SHAPESHIFTED}}
FINALS = (*STUN_FINALS, *PIN_FINALS, *PIN_DURATION_FINALS)


# Blind, Maim and Intimidate: the model reads them, the debuff model (#378) claims them in the coverage map.
DEBUFFS = frozenset({*BLIND, *MAIM, *MAIM_ALWAYS, *INTIMIDATE, BLIND_EFFECT, INTIMIDATE_EFFECT, "cannot_inflict_blind", "cannot_inflict_maim"})


def partial_claims():
    """{stat id: (reader, reason)} of the mod and passive stats. All partial: the model is a second opt-in of `score_stun`. A stat the first
    stun model already claims as modeled keeps that claim (the coverage map asks it first)."""
    return {s: (READER, why) for s, why in PARTIAL.items() if s not in DEBUFFS}


def skill_claims():
    """{stat id: (reader, reason)} of the stats of a skill or a support: partial, read only for the skill that carries them. Only the
    stats the action snapshot holds: the others reach the model from mods and passives only."""
    from ..catalog.action_stats import STATS
    from ..catalog.stun import VOCAB
    why = "read only for the scored skill that carries it or that the support supports"
    out = {**{s: (READER, why) for s in (*VOCAB, *FINALS)}, **partial_claims()}
    return {s: v for s, v in out.items() if s in STATS}
