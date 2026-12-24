"""Buff skills that hand a stat to a model the engine has (#351). See docs/specs/granted-buffs.md.

Each skill of `GRANTS` is on as long as it is reserved, and gives the character (or, for an aura on enemies, the enemies in the Presence) the
stats of its buff. The rows join the build's stats (`ClientScorer.raw_stats`), so the models of recoup, Rage, flasks, cooldowns, block, flat
damage taken and the enemy's thresholds read them like those of an item.

Client rules (executable 27491293): what an Aura grants is the skill's value times (100 + aura magnitude) / 100, half away from zero (0x2819ae0,
0x2819e00, 0x2819f90, 0x281a120 for the character, 0x281a2b0 and 0x281a440 for the enemies). The enemy's threshold factors multiply (0x27e07b0 stun, 0x2643970
ailments), and the ailment factor also scales the Freeze and Electrocute thresholds (0x27e8830, 0x27e8bf0).
"""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from . import aura_effects
from .curses import half_away

AURA, BUFF, ENEMY, COST = "aura", "buff", "enemy", "cost"
ENEMY_STUN = "stun_threshold_+%_final_from_overwhelming_presence"
ENEMY_AILMENT = "ailment_threshold_+%_final_from_overwhelming_presence"
ENEMY_FREEZE = "freeze_threshold_+%_final_from_aura"
MANA_DRAIN = "mana_degeneration_per_minute"
# {effect: ((stat of the skill, stat its buff grants, who and how), ...)}: the client's own buff rows (OngoingBuffVariations, BuffDefinitions).
GRANTS = {
    "WarmthPlayer": (("base_skill_buff_damage_taken_goes_to_life_%_to_apply", "damage_taken_goes_to_life_over_4_seconds_%", AURA),
                     ("base_skill_buff_damage_taken_goes_to_mana_%_to_apply", "damage_taken_goes_to_mana_%", AURA),
                     ("base_skill_buff_recoup_speed_%_to_apply", "recoup_speed_+%", AURA)),
    "TransiencePlayer": (("base_skill_aura_buff_cooldown_recovery_speed_+%_to_apply", "base_cooldown_speed_+%", AURA),),
    "AlchemistsBoonPlayer": (("skill_alchemists_boon_generate_x_charges_for_any_flask_per_minute", "generate_x_charges_for_any_flask_per_minute", BUFF),),
    "EternalRagePlayer": (("ceaseless_rage_base_rage_regeneration_per_minute", "base_rage_regeneration_per_minute", BUFF),),
    "BerserkPlayer": (("skill_base_rage_effect_+%_to_apply", "rage_effect_+%", BUFF),),
    "MagmaBarrierPlayer": (("skill_igneous_shield_grants_block_chance_+%", "block_chance_+%", BUFF),),
    "SirensScalesPlayer": (("skill_physical_damage_taken_+", "physical_damage_taken_+", BUFF),
                           ("skill_cold_damage_taken_+", "cold_damage_taken_+", BUFF),
                           ("skill_mana_degeneration_per_minute", MANA_DRAIN, COST)),
    "OverwhelmingPresencePlayer": (("skill_overwhelming_pressure_aura_enemy_stun_threshold_+%_final", ENEMY_STUN, ENEMY),
                                   ("skill_overwhelming_pressure_aura_enemy_ailment_threshold_+%_final", ENEMY_AILMENT, ENEMY)),
    "HeartOfIcePlayer": (("enemies_in_presence_freeze_threshold_+%_final", ENEMY_FREEZE, ENEMY),),
}
SOURCE = "buff:"
FLOORED, FLOOR = (ENEMY_STUN, ENEMY_AILMENT), -90  # 0x281a2b0, 0x281a440: the least of each value; Heart of Ice's has no reader, so no floor is known
RAGE_LOSS = "skill_base_life_loss_%_per_minute_per_rage_while_not_losing_rage_to_apply"  # read by `combat.dot_taken`


def own_stats(snapshot, effect, level, quality=0):
    """{stat: value} of a skill at its level, with what the gem's quality adds: trunc(permille x quality / 1000)."""
    row = snapshot["skills"][effect]["levels"].get(str(level))
    if row is None:
        raise ValueError(f"{effect} has no level {level}")
    out = dict(row["stats"])
    for stat, permille in snapshot["skills"][effect]["quality"] if quality else ():
        out[stat] = out.get(stat, 0) + int(Fraction(permille * quality, 1000))
    return out


def grants(snapshot, effect, level, magnitude=Fraction(1), on_self=Fraction(1), in_presence=True, quality=0):
    """[(source, stat, value)] the buff of `effect` grants. magnitude: of an aura; on_self: the effect of buffs on the character, which reaches
    neither the enemies nor a cost."""
    stats, out = own_stats(snapshot, effect, level, quality), []
    for own, given, kind in GRANTS[effect]:
        if own not in stats:
            raise ValueError(f"{effect} level {level}: the client states no {own}")
        if kind == ENEMY and not in_presence:
            continue
        factor = {AURA: magnitude * on_self, BUFF: on_self, ENEMY: magnitude, COST: Fraction(1)}[kind]
        value = half_away(Fraction(str(stats[own])) * factor)
        if given in FLOORED:
            value = max(value, FLOOR)
        if value:
            out.append((SOURCE + effect, given, value))
    return out


def factor(rows, stat):
    """The product of an enemy's final threshold modifiers `stat` in `rows`, at least 0."""
    out = Fraction(1)
    for _, st, v in rows:
        if st == stat:
            out *= max(Fraction(100 + v, 100), Fraction(0))
    return out


def on_thresholds(rows, scenario):
    """An `elemental.Scenario` with the threshold factors the build's buffs put on the enemy: the ailment one reaches Shock, Chill, Freeze and
    Electrocute, Heart of Ice Freeze alone."""
    ailment, freeze = factor(rows, ENEMY_AILMENT), factor(rows, ENEMY_FREEZE)
    if ailment == 1 and freeze == 1:
        return scenario

    def more(percent):
        return Fraction(100 + percent) * ailment - 100
    return replace(scenario, threshold_more=more(scenario.threshold_more), poise_more=more(scenario.poise_more),
                   freeze_more=Fraction(100 + scenario.freeze_more) * freeze - 100)


def rows(scorer, build, raw):
    """`grants` of every skill of `Build.buffs` that has some. raw: the build's stats without them."""
    snapshot, mine = getattr(scorer, "held_buffs", None), [b for b in build.buffs if b.effect in GRANTS]
    if snapshot is None or scorer.buffs is None or not mine:
        return []
    from ..evaluation.standing_buffs_score import near
    on_self, close = aura_effects.effect_on_self(raw)[0], None
    out = []
    for b in mine:
        if close is None and any(k == ENEMY for _, _, k in GRANTS[b.effect]):
            close = near(scorer, build, raw)
        got = grants(snapshot, b.effect, b.level, magnitude(scorer, b, raw), on_self, close, b.quality)
        out += got if b.uptime in (None, 1) else [(src, st, v * b.uptime) for src, st, v in got]  # the expected value, as `aura_effects`
    return out


def of(scorer, build):
    """`rows` of a build whose stats the caller collects itself."""
    return rows(scorer, build, scorer.raw_stats(replace(build, buffs=()))) if any(b.effect in GRANTS for b in build.buffs) else []


def magnitude(scorer, buff, raw):
    """The magnitude factor of an aura: 1 plus the increases of the build and of its supports, as `combat.buffs.resolve` sums them."""
    from ..catalog import skill_buffs
    from . import buffs
    skill = scorer.buffs["skills"][buff.effect]
    if "Aura" not in skill["types"]:
        return Fraction(1)
    lex = skill_buffs.lexicon()["effect_stats"]
    every = [buffs._levels(skill["sets"], buff.level, buff.effect)]
    every += [buffs._levels(scorer.buffs["supports"][s]["sets"], lv, s) for s, lv in buff.supports if s in scorer.buffs["supports"]]
    if buff.quality:
        plain, own = (own_stats(scorer.held_buffs, buff.effect, buff.level, q) for q in (0, buff.quality))
        every.append({s: v - plain.get(s, 0) for s, v in own.items() if v != plain.get(s, 0)})
    return Fraction(max(100 + buffs.parameters(raw, every, lex["inc"]["Aura"] + lex["inc_by_skill"].get(buff.effect, [])), 0), 100)


def assumed(build):
    """What a score of this build takes for granted: a line for its `not_modelled`."""
    return (EMPTY_POOL,) if any(b.effect == "SirensScalesPlayer" for b in build.buffs) else ()


def mana_drain(stats):
    """Mana per minute the build's buffs drain."""
    return sum(v for source, st, v in stats if st == MANA_DRAIN and source.startswith(SOURCE))


NEAR = "; the enemy stands in the Presence unless Build.distance says otherwise"
EMPTY_POOL = "Siren's Scales is taken to hold when its drain has emptied the Mana; the client does not say what happens then"
READER = "granted buff stats (combat.granted_buffs, standard mode)"
WHERE = {"damage_taken_goes_to_mana_%": "recoup; Mana reaches the survival only while damage is taken from Mana first", "base_cooldown_speed_+%": "cooldowns",
         "generate_x_charges_for_any_flask_per_minute": "flask charges (a build with flasks)", "base_rage_regeneration_per_minute": "Rage (score_uptime)",
         "rage_effect_+%": "Rage (score_uptime)", "block_chance_+%": "block (score_block)", "physical_damage_taken_+": "hits taken (score_hit_taken)",
         "cold_damage_taken_+": "hits taken (score_hit_taken)", MANA_DRAIN: "Mana sustain, and Life where Mana is taken first (score_dot_taken)",
         ENEMY_STUN: "Heavy Stun buildup (score_stun)" + NEAR, ENEMY_AILMENT: "Shock, Chill, Freeze and Electrocute (score_elemental)" + NEAR,
         ENEMY_FREEZE: "Freeze buildup (score_elemental)" + NEAR}


def skill_claims():
    """{effect id: {stat id: (status, reader, reason)}} of the skills' own stats."""
    out = {e: {own: ("modeled", f"{READER}: {WHERE.get(given, 'recoup')}", "") for own, given, _ in rows_} for e, rows_ in GRANTS.items()}
    out["SirensScalesPlayer"] = {own: ("partial", reader, EMPTY_POOL) for own, (_, reader, _) in out["SirensScalesPlayer"].items()}
    out["BerserkPlayer"][RAGE_LOSS] = ("modeled_declared", "damage taken over time (score_dot_taken, standard mode); the Rage held is declared", "")
    return out
