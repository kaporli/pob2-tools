"""Rows of the triggered skill model for heralds, Surges, a companion's storms and explosions fed by an amount (#329).

`combat.triggered` joins the tables here into its own (`RULES`, `PARTS`, `TICKS`, `POOL_DAMAGE`); `evaluation.event_score` holds what
needs the scorer. Client facts: the stats, their values and wordings, and the functions named by RVA. **Model choices** (spec:
docs/specs/heralds-and-events.md):

1. The scored target is one of the enemies near the one that dies, so an explosion on a kill hits it. The kills are the input
   (`TriggeredScenario.events`), and which of them are Frozen, Shocked or Bleeding is the uptime of that state.
2. Herald of Thunder: the killing blow readies the next N Attack Hits, and a new kill readies N again, never more (inferred: the client
   shows no stack of it). The bolts strike the target of the hit.
3. An amount the build does not state (Overkill, Blood Loss, Life of the corpse) is declared as the mean over the events that count. For
   Herald of Ash those are the kills whose Overkill reaches the threshold, and their share of all kills is the declared state "overkilled".
4. "Unscalable" damage takes no modifier of the build and does not crit (the second part is inferred); the target's armour and
   resistances apply to it on its own, not on the sum with the rest of the hit.
5. A use takes a Surge per projectile, or up to the limit of the skill, and the client deals them out to its projectiles at random (0x1d07710).
   One projectile of each use lands on the target (inferred), so of n projectiles with k Surges it carries one with k / n. A use never gets
   more than it has. Supply and use are steady: what the limit on stored Surges loses in a burst is not counted.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class Rule:
    """event: a name of `triggered.DERIVED` or of a declared event. percent: the stat's value is the chance in percent (else a stat above
    0 is certain). needs: client skill types the skill that causes the event must have (all of them). state: a state the target must be in.
    rarity: the enemy rarities the trigger works on (() for all). other: the support that grants the skill supports a skill other than
    the scored source (a Curse, a Plant, a gas cloud), so the event is declared. bars: skill types the causing skill must not have.
    also: more states the target must be in."""

    event: str
    percent: bool = False
    needs: tuple = ()
    state: str | None = None
    rarity: tuple = ()
    other: bool = False
    bars: tuple = ()
    also: tuple = ()


NOT_HERALD = ("Herald",)  # the descriptions of Ash, Ice and Thunder: "non-Herald Attack"
ICE, THUNDER = "display_herald_of_ice_behaviour", "herald_of_thunder_storm_max_hits"
PER_UNITS = "trigger_on_X_units_travelled"  # a trigger each time this many units are travelled
PER_LIFE_LOST = "support_frozen_fragments_create_ice_fragment_every_X_life_lost"  # and each time an Ice Crystal lost this much Life
PER_AMOUNT = {PER_UNITS: "units", PER_LIFE_LOST: "Life of Ice Crystals"}
BLOOD, ASH = "display_herald_of_blood_behaviour", "herald_of_ash_overkill_threshold_%"
SURGE = {"chance_to_be_triggered_by_amazon_infusion_%": "charge_spent", "chance_to_be_triggered_by_chaos_spear_%": "charge_spent",
         "chance_to_be_triggered_by_reload_infusion_%": "reload"}  # and the declared event that fills it
DECLARED = ("totem_death", "charge_spent", "reload", "energy_shield_broken", "crystal_life_lost")
# Shares no model gives. Blood Loss: 1 with a declared amount unless `state_uptime` says less. A detonated gas cloud and the share
# of kills whose Overkill reaches the threshold of Herald of Ash: always declared.
STATES = ("poisoned", "blood_loss", "detonated", "overkilled")
PRIMARY_INTERVAL = "base_cooldown_modifiable_repeat_interval_ms"  # of the gem's primary skill, which triggers the scored one
PRIMARY_RECOVERY = "cooldown_recovery_modifiers_also_apply_to_repeat_interval"  # 0x27952e0

RULES = {
    ICE: Rule("kill", needs=("Attack",), state="frozen", bars=NOT_HERALD),
    THUNDER: Rule("kill", needs=("Attack",), state="shocked", bars=NOT_HERALD),
    BLOOD: Rule("kill", state="blood_loss"),
    ASH: Rule("kill", needs=("Attack",), state="overkilled", bars=NOT_HERALD),
    PRIMARY_INTERVAL: Rule("interval"),
    PER_UNITS: Rule("units_travelled"),
    PER_LIFE_LOST: Rule("crystal_life_lost", other=True),
    "triggered_by_frozen_spite_support_%": Rule("kill", True, state="frozen"),
    "triggered_by_soulbreaker_support_%": Rule("energy_shield_broken", True),
    **{stat: Rule("surge", True, needs=("Attack", "Projectile"), bars=("Melee",)) for stat in SURGE},
    "chance_to_trigger_fiery_death_on_ignited_enemy_death_%": Rule("kill", True, state="ignited"),
    "plague_burst_triggered_by_bursting_plague_death": Rule("kill", state="poisoned"),
    "support_hardy_totems_trigger_splinter_explosion_on_death_chance_%": Rule("totem_death", True, other=True),
    "trigger_haemocrystals_on_hit_vs_bleeding_enemy": Rule("hit", state="bleeding"),
    "trigger_blood_moon_crystals_on_hitting_bleeding_frozen_enemy": Rule("hit", state="bleeding", also=("frozen",)),
    "consume_armour_break_to_trigger_battershout_explosion": Rule("armour_break", other=True),
}
# Later stat sets that hold the damage.
PARTS = {name: ("part", 2) for name in (
    "HeraldOfIcePlayer", "UniqueHeraldOfIcePlayer", "HeraldOfThunderPlayer", "UniqueHeraldOfThunderPlayer", "HeraldOfBloodPlayer",
    "UniqueAtziriHeraldPlayer", "HeraldOfAshPlayer", "UniqueHeraldOfAshPlayer", "ReleaseToxinsPlayer", "CorpsewadeCorpseCloudPlayer")}
NEEDS_STATE = {"ReleaseToxinsPlayer": "detonated", "CorpsewadeCorpseCloudPlayer": "detonated"}  # the fire explosion needs a Detonator skill to hit the cloud
# The stat set of a Surge type; a Surge of each type is as frequent as its supply (the client picks at random by count, 0x1d07710).
SURGE_SETS = {
    "AmazonTriggerElementalSurgePlayer": {"gain_X_instilling_cold_when_charge_is_consumed": 1, "gain_X_instilling_fire_when_charge_is_consumed": 2,
                                          "gain_X_instilling_lightning_when_charge_is_consumed": 3},
    "ChaosSpearTriggerChaosSurgePlayer": {"gain_X_instilling_chaos_when_any_charge_is_consumed": 1},
    "GeminiSurgePlayer": {"gain_X_instilling_cold_on_reload": 1, "gain_X_instilling_fire_on_reload": 2}}
ALTERNATE = ("GeminiSurgePlayer",)  # client text: a reload gives one of the two, in turn
KEEP_SURGE = "chance_to_not_consume_instilling_%"
ONE_PROJECTILE = "surge_can_apply_to_X_number_of_projectiles_per_skill_use"
STORM_TICK = "archon_of_chayula_tornado_attack_interval_ms"  # the first hit comes after one interval (0x1e548b0, 0x1e55220)
MONSTER_LIFE = "monster_life"
# Base damage that is a percent of a declared amount and scales as any base damage: {stat: (amount, damage type)}.
SCALED = {"corpse_explosion_monster_life_%": ("corpse_life", "fire"),
          "ice_fragments_%_enemy_maximum_life_dealt_as_secondary_cold_damage": ("corpse_life", "cold"),
          "support_soulbreaker_%_enemy_energy_shield_dealt_as_chaos_damage": ("enemy_energy_shield", "chaos"),
          "base_physical_damage_equal_to_%_of_totem_life": ("totem_life", "physical"),
          "plague_burst_%_stored_value_to_deal_as_physical_damage": ("plague", "physical"),
          "support_battershout_physical_damage_equal_to_%_of_broken_armour": ("armour_broken", "physical")}
# Damage the client text calls unscalable: {stat: (amount, damage type, the value of the whole amount)}.
UNSCALED = {"support_haemocrystals_physical_damage_equal_to_%_of_remaining_bleed_damage": ("bleed_left", "physical", 100),
            "triggered_blood_moon_crystals_physical_damage_equal_to_x_permilliage_of_remaining_bleed_damage": ("bleed_left", "physical", 1000),
            "skill_herald_bleeding_enemies_explode_for_%_blood_loss_as_unscalable_physical_damage": ("blood_loss", "physical", 100)}
ALWAYS_IGNITE = "always_ignite"
IGNITES = "herald_of_ash_%_overkill_damage_as_fire_attack_damage"  # an Ignite "as though dealing" this percent of the Overkill damage
AMOUNTS = tuple(dict.fromkeys([MONSTER_LIFE, "overkill", *(a for a, _ in SCALED.values()), *(a for a, _, _ in UNSCALED.values())]))
GAPS = {  # what a scored skill also does and the score leaves out
    "TriggeredSupportFrozenSpiteIceFragmentPlayer": "a second fragment that hits another enemy",
    "UniqueAtziriHeraldPlayer": "its quality, more damage on a hit the client calls unscalable",
    "HeraldOfBloodPlayer": "the increased damage of Bleeding it gives", "ReleaseToxinsPlayer": "the Poison of its cloud",
    "CorpsewadeCorpseCloudPlayer": "the Necrotic Poison of its cloud (each step is taken to have a corpse to consume)",
    "TriggeredHaemocrystalsPlayer": "more than one crystal hitting the target", "TriggeredBloodMoonCrystalPlayer": "more than one crystal hitting the target",
    "PlagueBurstPlayer": "its cap at a share of the enemy's maximum Life and its growing area"}
CHASE = "archon_of_chayula_chase_enemies_for_ms"
NOT_READ = {"additional_base_critical_strike_chance": "its base chance of a Critical Hit"}  # a skill that has it scores without crits
# Skills whose hit is only the unscalable part: their stat set has no damage of its own.
ONLY_UNSCALED = ("TriggeredHaemocrystalsPlayer", "TriggeredBloodMoonCrystalPlayer", "UniqueAtziriHeraldPlayer")


def next_hits(kills, count, hits):
    """Hits per second that are one of the `count` hits after a kill (choice 2). kills, hits: per second; kills are Poisson, so a hit has
    a kill among the last `count` hits with 1 - exp(-kills x count / hits)."""
    if not kills or not hits or count <= 0:
        return Fraction(0)
    return hits * Fraction(1 - math.exp(-float(kills) * count / float(hits))).limit_denominator(10 ** 9)


def surge_supply(effect, stats, rate):
    """{stat set: Surges per second} from the build's stats and the rate of the event that fills them."""
    out = {}
    for stat, part in SURGE_SETS[effect].items():
        value = sum(v for _, s, v in stats if s == stat)
        if value > 0:
            out[part] = out.get(part, Fraction(0)) + Fraction(value) * rate / (2 if effect in ALTERNATE else 1)
    return out


def surge_rate(supply, keep_pct, uses, projectiles, limit=None):
    """Blasts per second on the target (choice 5). keep_pct: the chance that a use consumes none, rolled once a use. projectiles: those of
    a use. limit: how many of them can take a Surge (None: all)."""
    keep = Fraction(min(max(keep_pct, 0), 100), 100)
    if not uses or not supply:
        return Fraction(0)
    most = Fraction(uses) * (projectiles if limit is None else min(limit, projectiles))
    return (most if keep == 1 else min(Fraction(supply) / (1 - keep), most)) / projectiles


def ash_ready(overkill, monster_life, threshold_pct):
    """Whether the Overkill damage reaches the share of the enemy's maximum Life the herald asks for."""
    return monster_life > 0 and Fraction(overkill) * 100 >= Fraction(monster_life) * threshold_pct


def by_primary(snapshot, entry, level):
    """The trigger row of a skill the primary skill of its own gem triggers every N ms ((stat, value, primary, stat sets, level),), or ()."""
    for name in entry.get("primary", ()):
        for p in snapshot["effects"][name]["parts"]:
            value = p["constants"].get(PRIMARY_INTERVAL) or p["levels"].get(PRIMARY_INTERVAL, {}).get(str(level))
            if value:
                return ((PRIMARY_INTERVAL, value, name, snapshot["effects"][name]["parts"], level),)
    return ()
