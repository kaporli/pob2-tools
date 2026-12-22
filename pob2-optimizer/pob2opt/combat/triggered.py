"""Triggered skills outside the Energy gems (#329, opt-in): the event that triggers a skill, its chance, its cooldown and stored uses,
and the hits one trigger gives. Read by `evaluation.triggered_score`. See docs/specs/triggered-skills.md.

Client facts: the trigger stats and their values, the cooldown and stored uses, the tick, duration and limit stats
(`catalog.triggered_effects`), and which event a stat names (its client text, or its id and the description of the skill when it has no
text; the source of each row is in the spec). **Model choices**:

1. Events are the uptime model's streams: a skill's uses, hits and crits are trials at the use rate, kills, enemy hits and declared
   events are Poisson. A trigger chance thins the stream.
2. Cooldown: a use comes back one cooldown after the previous one came back (serial recharge, as the replay does), and an event with no
   use left is lost. With one use the wait after a trigger is the cooldown plus the time to the next successful event. With several
   uses the loss is solved over the recharge backlog (`held`).
3. A target state ("Ignited", "Frozen") holds at an event with the probability of its uptime, independent of the event.
4. An effect that hits every N ms while it lasts hits a target that stays in it: floor(duration / N) hits per trigger, all of them on
   the target. A limit on how many can exist caps the triggers that deal damage at limit / duration.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from fractions import Fraction

from . import curses
from .triggers import TICK_US, TRIGGERED_WORDS

RECENT_WORDS = "if you've Triggered a Skill Recently"
READER = "triggered skill model (opt-in, score_triggered)"


@dataclass(frozen=True)
class Rule:
    """event: a name of `EVENTS` or of a declared event. percent: the stat's value is the chance in percent (else a stat above 0 is
    certain). needs: client skill types the skill that causes the event must have (all of them). state: a state the target must be in.
    rarity: the enemy rarities the trigger works on (() for all). other: the support that grants the skill supports a skill other than
    the scored source (a Curse, a Plant, a gas cloud), so the event is declared."""

    event: str
    percent: bool = False
    needs: tuple = ()
    state: str | None = None
    rarity: tuple = ()
    other: bool = False


# Events the scored source skill, the enemy profile and the stun, elemental and ailment models give.
DERIVED = ("use", "hit", "crit", "melee_crit", "heavy_stun", "pin", "hit_taken", "lightning_taken", "interval",
           "poison", "bleed", "shock")
STATES = ("ignited", "bleeding", "shocked", "frozen", "pinned")
# A kill rate is declared or derived from the dps; the rest are player actions the build does not state.
DECLARED = ("kill", "life_flask", "mana_flask", "parry", "power_charge_spent", "frenzy_charge_spent", "endurance_charge_spent", "drench",
            "ignite_consumed", "hazard", "trap", "leap", "units_travelled", "ms_moving", "stag_wisp", "armour_break", "pin_consumed", "ailment_consumed", "dismember",
            "projectile_end", "grounding_rod_struck", "footstep", "stealth", "elemental_ground_boost", "frenzy_charge_gained",
            "endurance_charge_gained", "curse_removed", "gas_cloud", "plant_overgrown", "witchtoad", "cursed_ground_held")

RULES = {
    # the triggered skill's own stats
    "triggered_on_critical_strike_%": Rule("crit", True),
    "chance_to_trigger_carried_spectral_bell_shockwave_on_crit_%": Rule("crit", True),
    "chance_to_be_trigger_elemental_expression_%": Rule("melee_crit", True),
    "is_triggered_elemental_storm": Rule("crit", needs=("Spell",)),
    "triggered_on_spell_cast_%": Rule("use", True, ("Spell",)),
    "weaponmaster_trigger_buried_blade_on_slam": Rule("use", needs=("Slam",)),
    "trigger_on_hit_vs_frozen_enemy_%": Rule("hit", True, state="frozen"),
    "triggered_on_poison": Rule("poison"),
    "trigger_on_heavy_stun_%": Rule("heavy_stun", True),
    "trigger_anchor_drop_%": Rule("heavy_stun", True, rarity=("rare", "unique")),
    "weaponmaster_trigger_sand_disk_on_heavy_stun_%_chance": Rule("heavy_stun", True),
    "triggered_on_pin": Rule("pin"),
    "trigger_eternal_screams_on_applying_pin_chance_%": Rule("pin", True),
    "cast_when_hit_%": Rule("hit_taken", True),
    "cast_on_damage_taken_%": Rule("lightning_taken", True),
    "attack_trigger_on_kill_%": Rule("kill", True, ("Attack",)),
    "trigger_toad_spawn_chance_%": Rule("kill", True),
    "triggered_on_killing_shocked_enemy_%_with_enemy_location_as_origin": Rule("kill", True, state="shocked"),
    "triggered_on_using_life_flask": Rule("life_flask"),
    "trigger_geyser_chance_%": Rule("mana_flask", True),
    "%_chance_to_trigger_skill_on_parry": Rule("parry", True),
    "triggered_moonbeam_on_hit_from_power_charge_spent": Rule("power_charge_spent"),
    "triggered_buried_blade_on_hit_from_frenzy_charge_spent": Rule("frenzy_charge_spent"),
    "triggered_crater_on_slam_landing_from_endurance_charge_spent": Rule("endurance_charge_spent"),
    "triggered_on_drench": Rule("drench"),
    "triggered_elemental_discharge_on_consume_ignite": Rule("ignite_consumed"),
    "skill_is_triggered_when_your_hazard_triggers": Rule("hazard"),
    "skill_is_triggered_after_trap_from_same_weapon_set": Rule("trap"),
    "skill_is_triggered_before_trap_from_same_weapon_set": Rule("trap"),
    "skill_triggered_on_hit_while_have_vivid_stag_wisps": Rule("stag_wisp"),
    # stats of the item modifier or passive that grants the skill
    "local_%_chance_to_trigger_molten_shower_on_hit_with_this_weapon_per_25_strength": Rule("hit", True, ("Attack",)),
    "unique_kaoms_roots_trigger_mountains_wake_every_X_ms_while_moving": Rule("ms_moving"),
    "unique_trigger_thunderous_impact_on_landing": Rule("leap"),
    # stats of the support that grants the skill; the event is of the skill it supports
    "support_%_chance_to_trigger_forward_sword_on_attack_hit": Rule("hit", True, ("Attack",)),
    "support_trigger_blood_nova_on_attack_hit": Rule("hit", needs=("Attack",)),
    "support_trigger_buried_blade_on_hit_%": Rule("hit", True),
    "support_trigger_mana_flare_on_crit": Rule("crit"),
    "support_trigger_brambleslam_on_slam": Rule("use", needs=("Slam",)),
    "support_crater_trigger_fissure_on_landing": Rule("use"),
    "support_trigger_pummel_on_heavy_stun": Rule("heavy_stun"),
    "support_bone_spire_trigger_on_hit": Rule("pin_consumed"),
    "support_fan_the_flames_trigger_explosion_on_hit_vs_ignited_enemies": Rule("hit", state="ignited"),
    "support_volcanic_eruption_%_chance_to_trigger_vs_ignited_enemies": Rule("hit", True, state="ignited"),
    "support_%_chance_to_trigger_deadly_current_on_shock_or_electrocute": Rule("shock", True),
    "support_%_chance_trigger_flesh_chunks_on_applying_bleed": Rule("bleed", True),
    "support_lundaras_gale_base_repeat_interval_ms": Rule("interval"),
    "support_armour_explosion": Rule("armour_break"),
    "support_trigger_empowered_fire_explosion_on_kill": Rule("kill", needs=("Melee",), other=True),
    "grounding_shocks_chance_%_to_create_orb_on_shocking_enemy": Rule("shock", True),
    "base_number_of_runic_aftershocks_allowed": Rule("use", needs=("Slam",)),
    "consume_enemy_fully_broken_armour_to_trigger_armour_implosion": Rule("armour_break"),
    "consume_ignite_freeze_shock_on_hit_to_trigger_elemental_discharge": Rule("ailment_consumed", needs=("Spell",)),
    "support_%_chance_trigger_flesh_chunks_on_slice": Rule("dismember", True, ("Attack",)),
    "trigger_caltrops_at_end_of_projectile_flight": Rule("projectile_end", needs=("Spear", "RangedAttack")),
    "grounding_rod_create_rod_on_electrocuting_enemy": Rule("grounding_rod_struck", needs=("Attack",)),
    "support_catalysing_elements_triggers_elemental_discharge": Rule("elemental_ground_boost", other=True),
    "support_on_frenzy_charge_gain_next_X_attacks_trigger_empowered_moonbeam_on_use": Rule("frenzy_charge_gained", other=True),
    "support_on_endurance_charge_gain_next_X_attacks_trigger_seviras_wrath_beam_on_use": Rule("endurance_charge_gained", other=True),
    "trigger_doom_blast_when_target_is_killed": Rule("kill", other=True),
    "trigger_doom_blast_when_curse_is_removed": Rule("curse_removed", other=True),
    "poison_clouds_trigger_cloud_of_vipers": Rule("gas_cloud", other=True),
    "support_explosive_growth_trigger_explosion_on_plant_growth": Rule("plant_overgrown", other=True),
    "support_trigger_destructive_escape_on_entering_stealth": Rule("stealth", other=True),
    "spawn_doedre_toads_on_cursed_ground": Rule("witchtoad", other=True),
    "trigger_from_hayhoxis_binding_after_x_ms": Rule("cursed_ground_held", other=True),
    "support_stomping_ground": Rule("footstep", other=True),
    "dangerous_resolve_explosion_cooldown_ms": Rule("hit_taken", needs=("Channel",)),
}
# The value counts the later uses of a skill that each trigger once, per event.
COUNTS = ("support_on_frenzy_charge_gain_next_X_attacks_trigger_empowered_moonbeam_on_use",
          "support_on_endurance_charge_gain_next_X_attacks_trigger_seviras_wrath_beam_on_use")
# A modifier that switches the trigger on without being the one that grants the skill (both are on the same item).
LINKED = {"TriggeredThunderousImpactPlayer": "unique_trigger_thunderous_impact_on_landing"}
# Stages a trigger spends (support stats): the time that gives one, and the most that are held.
STAGES = {"dangerous_resolve_explosion_cooldown_ms": ("gain_dangerous_resolve_stack_per_X_ms_channeling", "maximum_dangerous_resolve_stacks")}
# 1% final damage per this much Armour (a stat of the triggered skill).
FINAL_PER_ARMOUR = "dangerous_resolve_attack_damage_+1%_final_per_X_armour"
# Flags on a mod or passive that switch a trigger on; the triggered skill's own stat gives the event. Without the flag there is no trigger.
SWITCHES = {
    "ElementalStormPlayer": "trigger_elemental_storm_on_crit",
    "ElementalExpressionTriggeredPlayer": "trigger_wild_strike_on_attack_crit",
    "AnchorDropPlayer": "trigger_anchor_drop_on_heavy_stunning_rare_or_unique_enemy",
    "EternalScreamsPlayer": "trigger_eternal_screams_on_applying_pin",
    "TriggeredElementalDischargeOnConsumeIgnitePlayer": "trigger_elemental_discharge_on_consume_ignite",
    "TriggeredMoonbeamFromPowerChargePlayer": "spend_power_charge_to_trigger_moonbeam_on_hit",
    "TriggeredBuriedBladeFromFrenzyChargePlayer": "spend_frenzy_charge_to_trigger_buried_blade_on_hit",
    "TriggeredCraterFromEnduranceChargePlayer": "spend_endurance_charge_to_trigger_crater_on_slam_landing",
}
PER_STRENGTH = {"local_%_chance_to_trigger_molten_shower_on_hit_with_this_weapon_per_25_strength": 25}
# A least time between two triggers that is not the skill's cooldown (support stats; the value is in milliseconds).
MIN_INTERVAL = {"support_trigger_buried_blade_on_hit_%": "support_trigger_buried_blade_on_hit_base_minimum_interval_ms",
                "dangerous_resolve_explosion_cooldown_ms": "dangerous_resolve_explosion_cooldown_ms"}
RECOVERY_SCALES_INTERVAL = {"support_lundaras_gale_base_repeat_interval_ms":
                            "support_lundaras_gale_cooldown_recovery_modifiers_also_apply_to_repeat_interval"}
RECOVERY_SCALES_FLOOR = ("support_trigger_buried_blade_on_hit_base_minimum_interval_ms",)
DAMAGE_THRESHOLD = "cast_on_damage_taken_threshold"
ONLY_LIGHTNING = "cast_on_damage_taken_only_tracks_lightning"
DURATION, SECONDARY_DURATION = "base_skill_effect_duration", "base_secondary_skill_effect_duration"
# Stats that make one trigger hit repeatedly: the time between hits and the stat that says how long it lasts ("pin": while Pinned).
TICKS = {"tornado_base_damage_interval_ms": DURATION, "solar_orb_base_pulse_frequency_ms": DURATION,
         "sand_disk_hit_frequency_ms": DURATION, "grounding_shocks_pulse_delay_ms": DURATION, "active_skill_damage_tick_interval_ms": "pin"}
# How many can exist. Read only for a skill that deals its damage over or at the end of its duration: a skill that hits as it appears (a
# blade pillar) has dealt its hit before a later one replaces it.
LIMITS = ("number_of_tornados_allowed", "geyser_base_limit", "base_number_of_runic_aftershocks_allowed")
# Trigger stats that only name the event: a value above 0 makes the trigger certain, and no number is read.
ON_OFF = frozenset(s for s, r in RULES.items() if not r.percent and r.event not in ("interval", "ms_moving")
                   and s not in (*COUNTS, *MIN_INTERVAL, *LIMITS))
ONE_PER_TARGET = ("grounding_shocks_pulse_delay_ms",)  # the skill's description: at most one on a target
FINAL_DAMAGE = "active_skill_damage_+%_final"
FINAL_VS_UNIQUE = "active_skill_damage_+%_final_vs_unique_enemies"
RECOVERY_QUALITY = "base_cooldown_speed_+%"
ALWAYS_HIT = "global_always_hit"
NO_DAMAGE = "base_deal_no_damage"
# Base damage equal to a percent of what is left of a pool, which the trigger consumes (client text).
POOL_DAMAGE = {"support_blood_nova_%_of_current_life_consumed": ("Life", "physical"),
               "support_mana_flare_%_of_current_mana_consumed": ("Mana", "fire")}
_WEAPON_DAMAGE = re.compile(r"^main_hand_weapon_(minimum|maximum)_(physical|fire|cold|lightning|chaos)_damage$")
# Later stat sets that hold the damage. "element": by the highest elemental type of the hit that triggered it (client text);
# "attribute": by the share of Strength, Intelligence and Dexterity (client text); a number: that stat set.
PARTS = {"ElementalStormPlayer": ("element", {"fire": 2, "lightning": 3, "cold": 4}),
         "ElementalExpressionTriggeredPlayer": ("attribute", {"Strength": 2, "Intelligence": 3, "Dexterity": 4}),
         "ValakosChargePlayer": ("part", 2)}

# Triggered skills with no delivery here, and why. They are refused by `score_triggered`.
SURGE = ("a Surge: it rides the projectiles of a later attack and needs the charges or reloads that fill it, whose supply and use are "
         "not modelled")
MONSTER_LIFE = "its damage is a share of the life of a corpse or minion, which the build does not state"
CLOUD = "a gas cloud: its explosion needs a Detonator skill and its poison is no hit"
THORNS = "it deals Thorns damage"
DOT = "it leaves damage over time and deals no hit"
POOL = "its base damage is a share of an amount the build does not state: "
NO_BASE = "a non-weapon attack whose stat sets and support give no base damage"
SURFACE = "its damage is that of the element of the Ground Surface that boosts the supported skill, which is not declared here"
SPELL_MULTIPLIER = "its spell damage multiplier is not 100%, which the hit model refuses"
UNUSED = "the client marks its support as unused"
REFUSED = {
    "AmazonTriggerElementalSurgePlayer": SURGE, "ChaosSpearTriggerChaosSurgePlayer": SURGE, "GeminiSurgePlayer": SURGE,
    "CorpsewadeCorpseCloudPlayer": MONSTER_LIFE, "TriggeredCausticCloudPlayer": MONSTER_LIFE,
    "ReleaseToxinsPlayer": CLOUD,
    "EngulfedInDarknessFromHitWithChaosSkillsPlayer": "it leaves a Darkness remnant and deals no hit of its own",
    "RedQueenVisagePlayer": NO_BASE,
    "ByrnabasTornadoColdPlayer": "triggered by the primary skill of its own gem at a rate the client does not state",
    "ByrnabasTornadoLightningPlayer": "triggered by the primary skill of its own gem at a rate the client does not state",
    "TriggeredFieryDeathPlayer": MONSTER_LIFE, "TriggeredBoneShrapnelPlayer": MONSTER_LIFE, "TriggeredFrozenVortexPlayer": MONSTER_LIFE,
    "TriggeredSplinterExplosionHardyTotems": POOL + "the Life of a Totem",
    "TriggeredHaemocrystalsPlayer": POOL + "the Bleeding damage left on the target",
    "TriggeredBloodMoonCrystalPlayer": POOL + "the Bleeding damage left on the target",
    "PlagueBurstPlayer": POOL + "the Plague stored on the target",
    "TriggeredBattershoutExplosionPlayer": POOL + "the Armour broken",
    "TriggeredSupportSplinteringIceIceFragmentAttackPlayer": "triggered by the Life an Ice Crystal loses, which the build does not state",
    "TriggeredSupportSplinteringIceIceFragmentSpellPlayer": "triggered by the Life an Ice Crystal loses, which the build does not state",
    "TriggeredBurningRunesPlayer": DOT, "TriggeredChargedMarkPlayer": DOT, "TriggeredCreepingChillPlayer": DOT,
    "TriggeredDecayingHexPlayer": DOT, "TriggeredWastingHexPlayer": DOT, "TriggeredHoarfrostPlayer": DOT,
    "TriggeredQuillburstPlayer": THORNS,
    "TriggeredRuneforgedBladesPlayer": "its projectiles cannot hit the target they come from",
    "TriggeredShockingRiftPlayer": "it needs several Shocked enemies near the target and its last pulse has no resolved damage",
    "TriggeredShockingRiftAttackPlayer": "it needs several Shocked enemies near the target and its last pulse has no resolved damage",
    "TriggeredVolatileShadesExplosionPlayer": "its damage is that of the shades, which are not scored",
    "SupportTriggeredSavageSnare": UNUSED, "TriggeredDreamersKnellPlayer": UNUSED, "TriggeredTitanicArrowsPlayer": UNUSED,
    "TriggeredAtzirisCallPlayer": UNUSED, "TriggeredSupportTotemicAegisPlayer": UNUSED, "TriggeredViridisFangPlayer": UNUSED,
    "TriggeredSupportFromTheGraveIceFragmentPlayer": UNUSED, "TriggeredManaFlareTwoPlayer": UNUSED, "TriggeredManaFlareTwoAttackPlayer": UNUSED,
    "IceFragmentsPlayer": "triggered by the primary skill of its own gem, at a rate the gem states",
    "BallisticFleshChunkPlayer": "the client gives it no trigger",
    "TriggeredSupportFrozenSpiteIceFragmentPlayer": SPELL_MULTIPLIER, "TriggeredFanTheFlamesSpellPlayer": SPELL_MULTIPLIER,
    "TriggeredFanTheFlamesSpellPlayerTwo": SPELL_MULTIPLIER,
    "TriggeredDeadlyCurrentAttackPlayer": NO_BASE, "TriggeredExplosiveGrowthAttackPlayer": NO_BASE,
    "TriggeredExplosiveGrowthAttackPlayerTwo": NO_BASE, "TriggeredCatalysingDischargeAttackPlayer": SURFACE,
    "TriggeredLundarasGalePlayer": "the damage it gains from an Elemental Ground Surface has no reader in the hit model",
}
NO_HIT = "it has no hit of its own"


@dataclass(frozen=True)
class Stream:
    """events: per second. trials, p: the trial structure (attempts per second and the chance of each), None for a Poisson stream."""

    events: Fraction
    basis: str
    trials: Fraction | None = None
    p: Fraction | None = None

    def thinned(self, chance, why):
        """The stream with each event kept with probability `chance`."""
        chance = Fraction(chance)
        return Stream(self.events * chance, self.basis + why, self.trials, None if self.p is None else self.p * chance)


@dataclass(frozen=True)
class Plan:
    effect: str
    level: int
    stat: str  # the trigger stat
    origin: str  # "skill", "build" (the granting modifier or passive) or the support's effect id
    value: int
    rule: Rule
    chance: Fraction  # 0..1, or the triggers per event of `COUNTS`
    cooldown_us: int
    uses: int
    interval_us: int | None  # of an "interval" or "ms_moving" event
    threshold: int | None  # damage taken per trigger
    stage: tuple | None = None  # (milliseconds per stage gained, most stages held): each trigger spends one

    def as_dict(self):
        return {"effect": self.effect, "level": self.level, "stat": self.stat, "origin": self.origin, "value": self.value,
                "event": self.rule.event, "needs": list(self.rule.needs), "target_state": self.rule.state, "chance": str(self.chance),
                "cooldown_us": self.cooldown_us, "stored_uses": self.uses, "interval_us": self.interval_us, "threshold": self.threshold,
                "stage": self.stage and list(self.stage)}


def stat_value(parts, stat, level):
    """The value of a stat of a skill or support at a level over its stat sets (`parts`): a constant, 1 for an implicit flag, the row of
    the level, else None."""
    for p in parts:
        if stat in p["constants"]:
            return p["constants"][stat]
        if stat in p["implicit"]:
            return 1
        if stat in p["levels"]:
            return p["levels"][stat].get(str(level))
    return None


def quality_value(entry, stat, quality):
    """What `quality` percent gives of a quality stat: the client's permille value x quality / 1000, rounded down."""
    return entry["quality"].get(stat, 0) * quality // 1000


def granted(snapshot, effect, nodes, items, support=None):
    """How the build comes by a triggered skill: the grant row, or None."""
    mods = {m["mod_id"] for it in items for m in it.get("mods", ())}
    for g in snapshot["effects"][effect]["grants"]:
        if (g["kind"] == "node" and g["id"] in nodes) or (g["kind"] == "mod" and g["id"] in mods) or (g["kind"] == "support" and g["id"] == support):
            return g
    return None


def _entry(snapshot, effect, level):
    entry = snapshot["effects"].get(effect)
    if entry is None:
        raise ValueError(f"{effect}: not a triggered skill of the client")
    if effect in REFUSED:
        raise ValueError(f"{effect}: {REFUSED[effect]}")
    if "Hit" not in entry["types"]:
        raise ValueError(f"{effect}: {NO_HIT}")
    if level not in entry["levels"]:
        raise ValueError(f"{effect}: no gem level {level}")
    return entry


def plan(snapshot, effect, level, *, quality=0, stats=(), support=None, support_level=1, strength=0, recovery_increase=0, uses_added=0):
    """The `Plan` of a triggered skill. stats: raw (source, stat id, value) of the build. support: the effect id of the support that
    grants it. The skill's own trigger stat comes first, then a stat of the modifier or passive that grants it, then the support's."""
    entry = _entry(snapshot, effect, level)
    summed = {}
    for _, stat, value in stats:
        summed[stat] = summed.get(stat, 0) + value
    found = []
    for stat in RULES:
        value = stat_value(entry["parts"], stat, level)
        if value is not None:
            found.append((stat, value, "skill", entry["parts"], level))
    if not found:
        given = {s for g in entry["grants"] for s in g["stats"]} | {LINKED.get(effect)}
        found = [(s, summed[s], "build", (), None) for s in RULES if s in given and s in summed]
    if not found and support is not None:
        sup = snapshot["supports"].get(support)
        if sup is None or not any(g["kind"] == "support" and g["id"] == support for g in entry["grants"]):
            raise ValueError(f"{support}: does not grant {effect}")
        found = [(s, v, support, (sup,), support_level) for s in RULES for v in [stat_value((sup,), s, support_level)] if v is not None]
    if not found:
        raise ValueError(f"{effect}: no trigger the model reads (the granting modifier, passive or support is missing, or its stat has no rule)")
    if len(found) > 1:
        raise ValueError(f"{effect}: several triggers ({', '.join(f[0] for f in found)}), how they combine is not modelled")
    stat, value, origin, parts, at = found[0]
    rule = RULES[stat]
    if effect in SWITCHES and not summed.get(SWITCHES[effect]):
        raise ValueError(f"{effect}: the build has no {SWITCHES[effect]}")
    if stat in PER_STRENGTH:
        value *= strength // PER_STRENGTH[stat]
    timed = rule.event in ("interval", "ms_moving")
    chance = Fraction(min(max(value, 0), 100), 100) if rule.percent else Fraction(max(value, 0)) if stat in COUNTS else Fraction(1 if value > 0 else 0)
    recovery = 100 + recovery_increase + quality_value(entry, RECOVERY_QUALITY, quality)
    if recovery <= 0:
        raise ValueError("cooldown recovery must stay above zero")
    ms, uses = entry["cooldown"].get(str(level), (0, 0))
    if ms:
        cooldown = _tick(ms, recovery)
        uses = max(uses, 1) + uses_added
    else:
        cooldown, uses = 0, 1
    floor = MIN_INTERVAL.get(stat)
    if floor:
        least = stat_value(parts, floor, at)
        if not least:
            raise ValueError(f"{effect}: no {floor}")
        if cooldown:
            raise ValueError(f"{effect}: a cooldown and a least time between triggers, how they combine is not modelled")
        # Cooldown recovery shortens the buried blade's interval (executable, function RVA 0x2795500), not held to the server tick.
        # Deadly Resolve's least time has no such function: it stays as stated.
        cooldown, uses = (_whole_ms(least, recovery) if floor in RECOVERY_SCALES_FLOOR else least) * 1000, 1
    stage = None
    if stat in STAGES:
        stage = tuple(stat_value(parts, s, at) for s in STAGES[stat])
        if not all(stage):
            raise ValueError(f"{effect}: no {STAGES[stat]}")
    interval = None
    if timed:
        if value <= 0:
            raise ValueError(f"{effect}: no time between triggers")
        interval = value * 1000
        if RECOVERY_SCALES_INTERVAL.get(stat) and stat_value(parts, RECOVERY_SCALES_INTERVAL[stat], at):
            interval = _whole_ms(value, recovery) * 1000
    threshold = None
    if rule.event == "lightning_taken":
        threshold = stat_value(entry["parts"], DAMAGE_THRESHOLD, level)
        if not threshold or not stat_value(entry["parts"], ONLY_LIGHTNING, level):
            raise ValueError(f"{effect}: no threshold of Lightning damage taken")
    return Plan(effect, level, stat, origin, value, rule, chance, cooldown, uses, interval, threshold, stage)


def _whole_ms(ms, recovery):
    """An interval after recovery, to the nearest millisecond, half up (executable, functions RVA 0x2795500 and 0x2795720)."""
    return max(int(Fraction(ms * 100, recovery) + Fraction(1, 2)), 1)


def _tick(ms, recovery):
    """A cooldown in microseconds after recovery, rounded up to the server tick (as `combat.timing` and `combat.triggers` do)."""
    return int(-(-Fraction(ms * 1000 * 100) / (Fraction(recovery) * TICK_US) // 1)) * TICK_US


def _poisson_held(rate, cooldown, uses):
    """Triggers per second of a Poisson stream against a serial recharge: the loss queue M/D/1/K with K = `uses`. The number of
    recharges waiting as one ends is a Markov chain; the mean time between two recharges is one cooldown plus the idle wait."""
    rho = float(rate * cooldown)
    if rho == 0:
        return Fraction(0)
    # The chance of at least m events in a cooldown, without a difference of near equal numbers at a low rate.
    p = [math.exp(-rho + j * math.log(rho) - math.lgamma(j + 1)) for j in range(uses + 40)]
    tail = [sum(p[m:]) if rho < 1 else max(1 - sum(p[:m]), 0.0) for m in range(uses + 1)]
    # Unnormalised chain over 0..uses-1 left behind, by the flow across each level: up from the states below, down only by an empty
    # cooldown. Every term is positive, so nothing cancels. Past 1e200 the empty state has no weight left: never idle.
    pi, idle = [1.0], None
    for j in range(uses - 1):
        up = tail[j + 1] + sum(pi[i] * tail[j + 2 - i] for i in range(1, j + 1))
        if p[0] == 0 or up > 1e200 * p[0]:
            idle = 0.0
            break
        pi.append(up / p[0])
    idle = 1 / sum(pi) if idle is None else idle
    return min(Fraction(1 / (float(cooldown) + idle / float(rate))).limit_denominator(10 ** 9), 1 / cooldown, rate)


def _trial_held(trials, p, cooldown, uses):
    """Triggers per second of trials at a fixed rate, each successful with chance p, against a serial recharge."""
    ratio = cooldown * trials  # recharge time in trials
    if ratio <= 1:
        return trials * p
    if uses == 1:  # the first trial at or after the cooldown is number ceil(ratio), then the wait for a success
        return trials / (math.ceil(ratio) - 1 + 1 / p)
    if p == 1:
        return 1 / cooldown
    if ratio > 64:  # so many trials in a recharge that their successes are as good as Poisson, which lose a little more: never under 64 trials
        return max(_poisson_held(trials * p, cooldown, uses), _trial_held(64 / cooldown, p, cooldown, uses))
    # The backlog (time until every use is back) at each trial, on a grid of 1/q trials; a trigger needs backlog <= (uses - 1) cooldowns.
    q = max(1, min(12, int(64 / ratio)))
    step = ratio.limit_denominator(q)
    cell, q = step.numerator, step.denominator
    room, chance = (uses - 1) * cell, float(p)
    dist = [1.0] + [0.0] * (uses * cell)
    busy = 0.0  # the share of the time between two trials in which a use is coming back
    for _ in range(3000):
        new = [0.0] * len(dist)
        busy = 0.0
        for w, mass in enumerate(dist):
            if mass < 1e-15:
                continue
            for after, part in (((w + cell, mass * chance), (w, mass * (1 - chance))) if w <= room else ((w, mass),)):
                new[max(after - q, 0)] += part
                busy += part * min(after, q) / q
        settled = sum(abs(x - y) for x, y in zip(new, dist)) < 1e-10
        # Half of the old distribution is kept: the same stationary state, without the oscillation of a chance near 1.
        dist = [(x + y) / 2 for x, y in zip(new, dist)]
        if settled:
            break
    return min(Fraction(min(busy, 1.0)).limit_denominator(10 ** 9) * trials / step, 1 / cooldown, trials * p)


def held(stream, cooldown_us, uses):
    """Triggers per second of a stream of successful events held to a cooldown of `uses` stored uses (choice 2)."""
    if not cooldown_us or not stream.events:
        return stream.events
    cooldown = Fraction(cooldown_us, 10 ** 6)
    if stream.trials is None:
        return _poisson_held(stream.events, cooldown, uses)
    return _trial_held(stream.trials, stream.p, cooldown, uses)


def triggers(stream, plan):
    """Triggers per second of a plan: its stream held to the cooldown and, for a skill that spends stages, to the stages gained."""
    rate = held(stream, plan.cooldown_us, plan.uses)
    if plan.stage:
        rate = min(rate, held(stream, plan.stage[0] * 1000, plan.stage[1]))
    return rate


def lasting(base, rows, types, counts):
    """The effect duration in milliseconds by the client's calculator (`combat.curses.duration_ms`), without the terms of curses and buffs."""
    curse = {*curses.CURSE_INC, *curses.CURSE_FINAL, curses.NEVER_EXPIRE, curses.CONSUMED, "curse_skill_effect_duration_+%",
             *(s for s, (at, *_) in curses.PER.items() if at == "C")}
    return curses.duration_ms(base, [r for r in rows if r[1] not in curse], types=types, counts=counts)[0]


def hits_per_trigger(entry, level, part=1, *, rows=(), counts=None, pin_s=None, granting=()):
    """(hits one trigger gives a target that stays in it, triggers a second its limit allows or None, basis) (choice 4).
    rows, counts: the build's stats and what they count, for the duration. granting: the stat sets of the support that grants the skill,
    which can hold the limit."""
    chosen = entry["parts"][part - 1]
    parts = (chosen, entry["parts"][0])
    limit = None
    lasts = stat_value(parts, DURATION, level)
    if lasts is not None:
        lasts = Fraction(lasting(lasts, rows, entry["types"], counts))
    held_at_once = None
    for stat in LIMITS:
        n = stat_value(parts, stat, level) or stat_value(granting, stat, level)
        if n and lasts:
            limit, held_at_once = Fraction(n * 1000) / lasts, n
    for stat, by in TICKS.items():
        every = stat_value(parts, stat, level)
        if not every:
            continue
        if by == "pin":
            if pin_s is None:
                raise ValueError("a skill that hits while the target is Pinned needs the stun model")
            total, why = Fraction(pin_s) * 1000, "the Pin"
        elif lasts is None:
            raise ValueError(f"{stat} without a duration")
        else:
            total, why = lasts, "its duration"
        hits = Fraction(total // every)
        if stat in ONE_PER_TARGET:
            limit, held_at_once = Fraction(1000) / total, 1
        if held_at_once and hits:  # those that exist hit once an interval each, so that a longer duration never gives less
            limit = Fraction(held_at_once * 1000) / (every * hits)
        return hits, limit, f"one hit every {every} ms of {why} ({float(total):g} ms)"
    return Fraction(1), limit, "one hit per trigger"


def own_damage(entry, level, part=1, pools=None):
    """The base damage a stat set carries in place of a weapon or spell range ((type, low, high), ...), () for none: its
    `main_hand_weapon_*` range, or a percent of a pool (`pools`: {"Life": n, "Mana": n} at the trigger)."""
    out = {}
    p = entry["parts"][part - 1]
    for stat, (pool, kind) in POOL_DAMAGE.items():
        percent = stat_value((p,), stat, level)
        if percent and pools:
            amount = int(Fraction(pools[pool]) * percent / 100)
            return ((kind, amount, amount),) if amount else ()
    for stat in [*p["constants"], *p["levels"]]:
        m = _WEAPON_DAMAGE.match(stat)
        if m:
            out.setdefault(m[2], {})[m[1]] = stat_value((p,), stat, level)
    return tuple((t, x.get("minimum") or 0, x["maximum"]) for t, x in sorted(out.items()) if x.get("maximum"))


def recent_uptime(rates):
    """The chance that some triggered skill was triggered in the last four seconds, for Poisson triggers (uptime model, choice 4)."""
    total = sum(float(r) for r in rates)
    return Fraction(1 - math.exp(-4 * total)).limit_denominator(10 ** 9) if total else Fraction(0)
