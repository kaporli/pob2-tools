"""Stun, pin and crowd control by the client's own functions (#345, opt-in): immobilisation buildup, the final buildup multipliers, which
damage pins, attribute and recent-event stun thresholds, Pacify and Culling Strike. The rules of `ClientScorer.score_stun` whenever the scorer has the
action stats snapshot (`from_client` loads it with the stun hash). Blind, Maim and Intimidate are the debuff model's (#378). See docs/specs/action-rules.md.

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
  The share of the maximum Energy Shield is taken of the maximum Mana with `keystone_add_mana_to_thresholds_instead_of_energy_shield` (0x27df7b0).
* The life share a Culling Strike kills at (0x2718da0 to 0x2719070): the popup's share times (100 + threshold increases) / 100, rounded half away
  from zero, at most 100.

Popups: a Pinned enemy cannot evade, a Pacified enemy cannot deal damage, "recently" is a number of seconds (`catalog.action_stats` rules).

**Model choices.** The enemy's Evasion is its average over the share of time it is Pinned, and that enemy is scored again; the landing rate that
sets the share is the one before it. "Recently" shares come from the model's own rates and enter the threshold as their average: the stun
rate is the lowest one the threshold it causes gives back (`recent`). A Culling Strike multiplies the dps by 1 / (1 - share). Full life, Rage and
shapeshifting are declared, and so is `pins` of a `stun.Scenario` (physical damage pins).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, fields, replace
from fractions import Fraction

from . import incoming, skill_kinds, stun
from .action_timing import rounded

READER = "crowd control rules (opt-in, score_stun)"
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
CANNOT = {"cannot_pin": "pin", "cannot_stun": "heavy", "cannot_heavy_stun": "heavy", "cannot_daze": "daze"}
CULL, CULL_THRESHOLD, CULL_RARE = ("kill_enemy_on_hit_if_under_10%_life", "base_culling_strike_threshold_+%",
                                   "culling_strike_threshold_+%_vs_rare_or_unique_monsters")
CULL_VS_RARE = "culling_strike_vs_rare_or_unique_enemy"
PACIFY = "enemies_you_pin_are_pacified"
MANA_THRESHOLD = "keystone_add_mana_to_thresholds_instead_of_energy_shield"
PER_ATTRIBUTE = {"stun_threshold_+_per_strength": "Strength", "stun_threshold_+_per_dexterity": "Dexterity"}
NOT_RECENT, RECENT = "stun_threshold_+%_when_not_stunned_recently", "stun_threshold_+%_if_stunned_recently"
PER_STUN, PER_HIT = "stun_threshold_+%_per_number_of_times_stunned_recently", "stun_threshold_+%_for_each_time_hit_recently_up_to_100%"
PER_RAGE, FULL_LIFE, CHANNELLING = "stun_threshold_+%_per_rage", "stun_threshold_+%_when_on_full_life", "stun_threshold_+%_while_channelling"
SHAPESHIFTED = {"stun_threshold_+%_while_shapeshifted": "threshold", "hit_damage_stun_multiplier_+%_while_shapeshifted": "stun"}
THRESHOLD = (NOT_RECENT, RECENT, PER_STUN, PER_HIT, PER_RAGE, FULL_LIFE, CHANNELLING, *PER_ATTRIBUTE)
NO_STUN = {"skill_cannot_be_stunned": None, "cannot_be_light_stunned_while_channelling": "Channel"}
STEPS, HALVINGS, TOLERANCE = 32, 40, Fraction(1, 10 ** 6)  # the search of `recent`
ATTRIBUTE_KEYS = {"Strength": ("Str", "Strength"), "Dexterity": ("Dex", "Dexterity")}


@dataclass(frozen=True)
class Scenario(stun.Scenario):
    """`stun.Scenario` with the inputs of the client's functions. The build's own stats state which damage pins (`pins` declares physical damage
    beside them). rage: current
    Rage (declared). conditions: "full_life" and "shapeshifted" are read here ("channelling" follows from the skill)."""

    rage: int = 0


def of(scenario):
    """The scenario as a `Scenario` of this module (a `stun.Scenario` declares no Rage)."""
    return scenario if isinstance(scenario, Scenario) else Scenario(**{f.name: getattr(scenario, f.name) for f in fields(stun.Scenario)})


def _finals(values):
    out = Fraction(1)
    for v in values:
        out *= max(Fraction(100 + v, 100), Fraction(0))
    return out


def read(rows, tags, attack, scenario):
    """The crowd control numbers of raw rows [(source, stat, value)]. used: {row: part}; skipped: rows with a reason."""
    out = {"immobilise": 0, "immobilise_finals": [], "stun_finals": [], "pin_finals": [], "pin_duration_finals": [], "cannot": set(),
           "pin_types": {"physical"} if scenario.pins else set(), "pin_instead": False,
           "cull": False, "cull_inc": 0, "pacify": False, "threshold": {s: 0 for s in THRESHOLD}, "shape_stun": 0, "shape_threshold": 0,
           "no_stun": False, "mana_threshold": False, "used": {}, "skipped": []}

    def meets(source, need):
        if need is None:
            return None
        if need == "weapon":
            return None if attack and source.startswith("item:Weapon") else "weapon stat: needs an attack with the worn weapon"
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
            if (kind == "projectile" and "Projectile" not in tags) or (kind == "spell" and "Spell" not in tags):
                why = f"needs a {kind}"
            elif value:
                out["pin_types"] |= set(TYPES) if kind in ("all", "projectile", "spell") else {kind}
                part = "pin"
        elif stat in CANNOT:
            if value:
                out["cannot"].add(CANNOT[stat])
                part = "cannot"
        elif stat in (CULL, CULL_VS_RARE):
            if stat == CULL_VS_RARE and scenario.rarity not in ("rare", "unique"):
                why = "the enemy is not rare or unique"
            else:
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
        elif stat == MANA_THRESHOLD:
            out["mana_threshold"], part = out["mana_threshold"] or bool(value), "taken"
        elif stat in NO_STUN:
            why = meets(source, NO_STUN[stat])
            if why is None and value:
                out["no_stun"], part = True, "taken"
        if why:
            out["skipped"].append((*row, why))
        elif part:
            out["used"][row] = part
    return out


def cull_share(rules, rarity, increase):
    """The share of life (a fraction) a Culling Strike kills at."""
    return Fraction(min(100, max(0, rounded(Fraction(rules["cull_" + rarity + "_pct"] * max(0, 100 + increase), 100)))), 100)


def recent(solve, got, hits_per_s, window):
    """(threshold increase, result) with the shares of the "recently" stats. solve(increase) gives the `stun.taken` result.

    The increase depends on the stun rate s and the rate on the increase: the answer is the lowest s with rate(increase(s)) = s, found from 0
    upwards by steps and halving. The rate drops to 0 where the chance falls under the client's minimum, so it can jump over s: the stuns
    then come and go around that threshold, and the result is the average of both sides that gives s."""
    t = got["threshold"]
    per_hit = min(Fraction(100), stun._sig(t[PER_HIT] * hits_per_s * window)) if t[PER_HIT] > 0 else Fraction(0)

    def at(rate):
        u = Fraction(1 - math.exp(-float(rate * window)))
        inc = stun._sig(per_hit + t[NOT_RECENT] * (1 - u) + t[RECENT] * u + t[PER_STUN] * rate * window)
        return inc, solve(inc)

    low, below = Fraction(0), at(Fraction(0))
    if not (t[NOT_RECENT] or t[RECENT] or t[PER_STUN]) or not below[1]["stuns_per_s"]:
        return below
    top = max(Fraction(hits_per_s), below[1]["stuns_per_s"])
    for k in range(1, STEPS + 1):
        high = top * k / STEPS
        above = at(high)
        if above[1]["stuns_per_s"] <= high:
            break
        low, below = high, above
    for _ in range(HALVINGS):
        mid = stun._sig((low + high) / 2)
        if not low < mid < high:
            break
        got_mid = at(mid)
        if got_mid[1]["stuns_per_s"] <= mid:
            high, above = mid, got_mid
        else:
            low, below = mid, got_mid
    a, b = below[1]["stuns_per_s"], above[1]["stuns_per_s"]
    if a - b <= TOLERANCE * top:
        return above
    w = (high - b) / (a - b)  # the share of time on the side with stuns
    mixed = {k: w * v + (1 - w) * above[1][k] if isinstance(v, (int, Fraction)) and not isinstance(v, bool) else v for k, v in below[1].items()}
    return w * below[0] + (1 - w) * above[0], mixed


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


def suffered(snapshot, got, inp, rage, survival, totals, damage, hit_rate, evade_pct, melee, window, extra=0):
    """(increase of the "recently" stats, the `stun.taken` result) of the enemy's hits on the player. got: `read`; inp: `stun.read_stats` without
    THRESHOLD; survival: {"life", "energy_shield"}; damage: {type: damage of a landing hit}; extra: more percent of Stun Threshold (#372)."""
    flat = sum((got["threshold"][s] * Fraction(next((totals[k] for k in ATTRIBUTE_KEYS[a] if k in totals), 0))
                for s, a in PER_ATTRIBUTE.items()), Fraction(0))
    fixed = (got["threshold"][FULL_LIFE] + got["threshold"][CHANNELLING] + got["threshold"][PER_RAGE] * rage + got["shape_threshold"] + extra)
    still = inp.cannot_light_stun or got["no_stun"]

    def solve(increase):
        return stun.taken(snapshot, _copy(inp, threshold_inc=inp.threshold_inc + fixed + increase, threshold_add=inp.threshold_add + flat,
                                          cannot_light_stun=still), survival["life"], survival["energy_shield"], damage,
                          hit_rate, evade_pct, melee, totals.get("Mana", 0) if got["mana_threshold"] else None)
    return recent(solve, got, Fraction(hit_rate) * (1 - Fraction(evade_pct) / 100), window)


def score(scorer, build, enemy, scenario):
    """`ClientScorer.score_stun` by the client's functions: a `StunScore` with the rule suffix `+stun+control`."""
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
    rows = list(scorer.raw_stats(build)) + scorer._action_rows(build, scenario.stats) + [tuple(r) for r in scenario.stats]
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
        # 1. the share of time the enemy is Pinned, from the landing rate of the community score
        land = Fraction(rate) * Fraction(hit_pct, 100)
        hit, crit = stun.hit_averages(probe["ailment_hit"][0], crit_mult, enemy.enemy, scorer.rules)
        pinned = pin(snap, inp, got, scenario, hit, crit, crit_p, land, melee) if got["pin_types"] else None
        pin_up = pinned["downtime"] if pinned else Fraction(0)
        # 2. the enemy with its average Evasion: it evades nothing while it is Pinned
        after, base, probe2 = enemy, community, probe
        if pin_up:
            after, probe2 = replace(enemy, enemy=replace(enemy.enemy, evasion=int(enemy.enemy.evasion * (1 - pin_up)))), {}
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
        # 4. what the player takes
        pools = probe2["pools"]
        ehit = probe2["enemy_hit"]
        landing = incoming.taken_per_hit(pools, ehit, rules=scorer.rules)
        enemy_melee = scenario.enemy_melee if scenario.enemy_melee is not None else getattr(ehit, "source", "") == "strike"
        extra, taken = suffered(snap, got, inp, scenario.rage, base.survival, probe2.get("totals", {}), landing.taken, ehit.hit_rate,
                                landing.evade_chance, enemy_melee, window)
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
    dps = stun.tidy(weighted["dps"] * (1 - stunned) / (1 - cull))
    dealt["culling_share"] = cull
    live = {"buildup": heavy > 0 or pinned is not None, "stun final": heavy > 0 or (got["pin_instead"] and pinned is not None), "pin": pinned is not None,
            "taken": True, "cannot": True, "cull": got["cull"]}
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


NOT_MODELLED = ("Blind, Maim and Intimidate: read by the debuff model (#378), not here", "Knockback: no damage or defence number depends on it", "player Heavy Stun (shield raise, parry, sprint): not modelled",
                "enemy Light Stun: not modelled", "a pinned enemy still hits (the client text stops its movement and evasion only)",
                "stun triggers and effects on a stunned, pinned or blinded enemy other than hit rows with a simple condition: not read")

WEAPON_STAT, FINALS = (LOCAL_DOUBLE,), (*STUN_FINALS, *PIN_FINALS, *PIN_DURATION_FINALS)
# Read for every build: the number or the rule flag changes the dps or the survival. What the enemy is (its rarity) is a scenario input.
MODELED = (IMMOBILISE, IMMOBILISE_FINAL, CULL, CULL_VS_RARE, CULL_THRESHOLD, CULL_RARE, *PER_ATTRIBUTE, NOT_RECENT, RECENT, PER_STUN, PER_HIT, CHANNELLING,
           "hit_damage_pin_multiplier_+%", "pin_duration_+%", PIN_INSTEAD, *PIN_FLAGS, *CANNOT, PACIFY, MANA_THRESHOLD, *NO_STUN, *WEAPON_STAT)
# The kind of skill a stat of `score_stun` names, the first model's stats too. A weapon class is a choice of weapon, not a kind of skill.
KIND = {"all_projectile_damage_can_pin": "Projectile", "all_spell_damage_can_pin": "spell", CHANNELLING: "Channel",
        "cannot_be_light_stunned_while_channelling": "Channel", "melee_hit_damage_stun_multiplier_+%": "Melee",
        "projectile_hit_damage_stun_multiplier_+%": "Projectile", "projectile_damage_+%_against_heavy_stunned_enemies": "Projectile"}
# States and choices of the player the model does not derive: scenario inputs.
DECLARED = {PER_RAGE: "needs a declared amount of Rage", FULL_LIFE: "applies only when the scenario declares full life",
            **{s: "applies only when the scenario declares shapeshifting" for s in SHAPESHIFTED}}


def claims(kinds):
    """{stat id: (status, reader, reason)} of the mod and passive stats (the coverage map imports it). `kinds`: `skill_kinds.counts`."""
    out = {}
    for s in dict.fromkeys((*MODELED, *DECLARED, *KIND)):
        got = skill_kinds.claim(KIND.get(s), kinds, *(("modeled_declared", DECLARED[s]) if s in DECLARED else ("modeled", "")))
        if got:
            out[s] = (got[0], READER if s in MODELED or s in DECLARED else stun.READER, got[1])
    return out


def skill_claims(kinds):
    """{stat id: (reader, reason)} of the stats a skill or a support carries, no reason: modeled. Only those the action snapshot holds."""
    from ..catalog.action_stats import STATS
    from ..catalog.stun import VOCAB
    named = claims(kinds)
    return {s: named[s][1:] if s in KIND else (READER, "") for s in (*VOCAB, *FINALS, *MODELED) if s in STATS and (s not in KIND or s in named)}
