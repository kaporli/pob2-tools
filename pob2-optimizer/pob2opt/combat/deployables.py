"""Deployed skills: totems, ballistae and traps (#333, opt-in).

A deployer is an active skill that places a totem (`SummonsTotem`) or throws a trap (`ThrowsTrap`). It deals no damage itself: the
skill its gem registers beside it (the child) does, at the deployer's level, through the existing hit and timed models. This module
plans what the client puts around that hit:

* placement or throw time: the deployer's own timing row (cast time for a totem, weapon attack time for a trap) at a declared speed;
* trap throw cooldown and stored uses: the per-level timing row, with the build's cooldown recovery;
* limits: a totem's `base_number_of_totems_allowed`, a trap's `TrapBaseLimit` (GameConstants), plus the limit stats of the build;
* totem duration (`base_totem_duration`), rounded to a millisecond, and totem life; trap arming time
  (`TrapBaseArmingTimeMs`), expiry (`TrapBaseExpirationDurationMs`, 0 is no expiry) and rearming;
* the damage, crit and speed rows of the build and of the deployable supports, read as client stat ids.

Everything numeric comes from the catalog (`catalog.deployables`). What the client does not state stays a declared scenario input
(`Scenario`): how many totems are placed, how long a trap waits for an enemy, how often a totem is hit. The rules read from the client
executable are listed with their addresses in docs/specs/deployables.md.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from numbers import Real

from ..catalog import deployables as catalog
from . import client_build, effect_duration, rage, skill_timing_mods as tm, support_eligibility
from .timing import resolve

RULE = "deployables/5"
READER = "combat/deployables.py (opt-in deployables model)"

# Client stat ids this model reads and the role of each. The roles are engine vocabulary; the ids and values are the client's.
# Placement speed of a totem (INC, additive with the declared speed percent). A trap throw is an attack and does not take it.
PLACEMENT_SPEED = ("summon_totem_cast_speed_+%",)
# Any skill speed joins it (0x2803ae0). The increases that need a state are left out and named in the plan.
SKILL_SPEED = ("skill_speed_+%",)
SKILL_SPEED_STATE = "skill_speed_+%_"
# Speed of the skill the totem uses, summed with the build's own increases: attacks, casts, ballista attacks (INC).
TOTEM_ATTACK_SPEED = ("totem_skill_attack_speed_+%",)
TOTEM_CAST_SPEED = ("totem_skill_cast_speed_+%",)
BALLISTA_ATTACK_SPEED = ("ballista_attack_speed_+%",)
# The same, once per totem kept up.
ATTACK_SPEED_PER_TOTEM = ("totems_attack_speed_+%_per_active_totem",)
CAST_SPEED_PER_TOTEM = ("totems_spells_cast_speed_+%_per_active_totem",)
# Multipliers of that speed: the Tactician notable and the supports of the two meta totems.
TOTEM_SPEED_MORE = ("ascendency_tactician_totem_skill_speed_+%_final",)
SPELL_TOTEM_MORE = ("support_spell_totem_cast_speed_+%_final",)
GRENADE_BALLISTA_MORE = ("support_grenade_ballista_attack_speed_+%_final",)
# Escalating Totems: skill speed per second a totem has existed, up to a cap.
AGE_SPEED = "totem_skill_skill_speed_+%_per_second_of_totem_current_lifetime_up_to_cap"
AGE_SPEED_CAP = "totem_skill_skill_speed_+%_from_totem_current_lifetime_cap"
TOTEM_DURATION = ("totem_duration_+%",)
TRAP_DURATION = ("trap_duration_+%",)
# Limits: added to the deployer's own (totems) or to `TrapBaseLimit` (traps). `number_of_totems_allowed_is_1` sets a totem limit.
TOTEM_LIMIT = ("number_of_additional_totems_allowed",)
BALLISTA_LIMIT = ("additional_ballista_totems_allowed",)
TRAP_LIMIT = ("base_number_of_traps_allowed", "number_of_additional_traps_allowed")
TOTEM_LIMIT_SET = ("number_of_totems_allowed_is_1",)
# Limits of the kind of totem (melee attacking, any attacking), and what every limited skill has: more for every skill, for its damage type
# or kind, and the doubling.
MELEE_TOTEM_LIMIT = ("additional_melee_attacking_totems_allowed",)
ATTACKING_TOTEM_LIMIT = ("additional_attacking_totems_allowed",)
ANY_LIMIT = "base_limit_+"
TYPE_LIMITS = {"elemental_skill_limit_+": ("Fire", "Cold", "Lightning"), "fire_skill_limit_+": ("Fire",), "cold_skill_limit_+": ("Cold",),
               "lightning_skill_limit_+": ("Lightning",), "hazard_skill_limit_+": ("Hazard",), "storm_skill_limit_+": ("Storm",),
               "support_storm_skill_limit_+": ("Storm",), "plant_skill_limit_+": ("Plant",)}
DOUBLE_LIMIT = ("skill_has_double_limit",)
ANCESTRAL_BOND = ("keystone_ancestral_bond",)  # doubles the totem limit
FULL_FORMATION = ("when_placing_a_ballista_totem_place_totems_equal_to_your_max_totem_count",)
TOTEM_ACTIVE_SPEED = "attack_speed_+%_while_totem_active"  # applied by the hit model from a worn mod or a node
DURATION_FINALS = ("support_reduced_duration_skill_effect_duration_+%_final", "support_more_duration_skill_effect_duration_+%_final",
                   "support_limit_skill_effect_duration_+%_final")
# A totem that breaks into smaller ones is refused: how long the pieces stand is not traced.
# A totem with a socketed skill: what one placement costs and gives (Spell Totem, Ancestral Warrior Totem), the fixed limit and the pause
# between spirit warriors of the latter, the cooldown of Mortar Cannon.
CHARGES_ANY = "active_skill_requires_X_power_or_endurance_charges"
CHARGES_ENDURANCE = "active_skill_requires_X_endurance_charges"
CHARGE_DURATION = "spell_totem_totem_duration_+%_final_per_endurance_charge_consumed"
CHARGE_LIFE = "spell_totem_maximum_life_+%_final_per_endurance_charge_consumed"
CHARGE_DAMAGE = "spell_totem_damage_+%_final_per_power_charge_consumed"
FIXED_LIMIT = "non_modifiable_totem_limit"
IDLE = "ancestral_warrior_totem_total_use_time_%_as_idle_after_animation"
ADDS_COOLDOWN = "skill_base_cooldown_is_added_to_mortar_cannon"
GRENADE_COOLDOWN = ("grenade_skill_cooldown_speed_+%",)
# Izaro's Prototype: a totem whose pulse sets off every trap near it. Until then nothing else sets them off (0x1ed2320), and a trap a pulse sets
# off always rearms (100 points of rearm chance come with it). The time between pulses: 0x27952e0.
DETONATOR = "skill_summons_charge_detonator"
PULSE_EVERY = "base_cooldown_modifiable_repeat_interval_ms"
PULSE_DAMAGE = "izaros_prototype_triggered_hazards_damage_+%_final"
SPLINTERS = "support_splinter_totem_X_times"
TRAP_COOLDOWN = ("placing_traps_cooldown_recovery_+%",)
TRAP_USES = ("trap_skill_added_cooldown_count",)
ADDED_USES = ("base_added_cooldown_count",)  # of every skill: Multi Trap takes one away
EXTRA_TRAPS = ("base_number_of_additional_traps_to_attempt_to_throw",)
# Gem levels added to the deployer and the skill it deploys.
TOTEM_LEVEL = ("totem_skill_gem_level_+",)
TRAP_LEVEL = ("trap_skill_gem_level_+", "hazard_skill_gem_level_+")
# Damage: INC rows of the build, MORE rows of the supports. Each applies to the deployed skill's hit.
DAMAGE_INC = {"totem_damage_+%": ("totem", "ballista"), "ballista_damage_+%": ("ballista",), "trap_damage_+%": ("trap",),
              "hazard_damage_+%": ("trap",)}
# The same increase once per count: 10 Devotion of the build, a curse on the character, a Rage (`Scenario.counts`).
DAMAGE_PER = {"totem_damage_+%_per_10_devotion": ("devotion", 10), "totem_damage_+%_per_active_curse_on_self": ("curses_on_self", 1),
              "totem_damage_+%_per_rage": ("rage", 1)}
DEVOTION, RAGE_EFFECT, NO_RAGE_EFFECT = "base_devotion", "rage_effect_+%", "keystone_druidic_rage"
DAMAGE_MORE = {"support_trap_damage_+%_final": ("trap",), "support_clustertrap_damage_+%_final": ("trap",),
               "support_multithrow_damage_+%_final": ("trap",), "support_grenade_ballista_damage_+%_final": ("ballista",)}
# Greatwood: more damage per allied totem near the supported one, up to a number of totems.
NEAR_DAMAGE = "damage_+%_final_per_totem_in_radius_from_support_greatwood"
NEAR_CAP = "support_greatwood_maximum_number_of_active_totems_in_radius_for_effects"
# Crit: (row name, kind) as the client words the stat.
CRIT = {"trap_critical_strike_chance_+%": ("CritChance", "INC", ("trap",)),
        "hazard_critical_strike_chance_+%": ("CritChance", "INC", ("trap",)),
        "trap_critical_strike_multiplier_+": ("CritMultiplier", "BASE", ("trap",)),
        "hazard_critical_strike_multiplier_+": ("CritMultiplier", "INC", ("trap",)),
        "ballista_critical_damage_+%": ("CritMultiplier", "INC", ("ballista",))}
# Trap rearming and arming: the chance a trap rearms after it goes off (percent, "surpassing": over 100 counts for the next one), the
# time it takes (ms; the trap tool's implicit), a trap the player sets off by hand, the seconds after creation in which a hazard
# cannot trigger (Controlled Hazard) and the modifiers of the arming time.
REARM_CHANCE = ("trap_rearm_surpassing_%_chance", "hazard_rearm_surpassing_%_chance")
REARM_TIME = ("trap_implicit_trap_rearm_time_override_ms",)
MANUAL_TRIGGER = ("traps_can_be_manually_triggered",)
NO_TRIGGER_SECONDS = ("hazards_cant_trigger_x_seconds_after_creation",)
ARMING_TIME = ("trap_arming_duration_+%", "skill_detonation_time_+%")
# Without a stated rearm time a trap rearms for as long as its model plays the non destructive detonation: 233 ms, but 1500 ms for the
# models of the Medallion and the Refined Trap (docs/evidence/DEPLOYABLES/trap-rearm.json). Traps with legs have a model of their own.
LEGS = ("traps_have_legs",)
REARM_ANIMATION_MS = 233
REARM_ANIMATION_OTHER_MS = {f"Metadata/Items/Weapons/TwoHandWeapons/Traps/{b}": 1500
                            for b in ("FourTrap11", "FourTrap13", "FourTrap13Endgame")}
# The client counts in ticks of 1/30 s. The traps of one player go off at least a tick after they are set off and 6 ticks apart.
CLIENT_TICK_US = Fraction(10 ** 6, 30)
TRAP_SPACING_US = 6 * CLIENT_TICK_US
TRAP_IMPLICIT = (REARM_CHANCE[0], *REARM_TIME, TRAP_LIMIT[0])  # worn trap tool implicits read here; the hit model skips them
# Life of a totem and what it takes from a hit: only read into the score when the scenario says how often a totem is hit.
TOTEM_LIFE = ("totem_life_+%",)
TOTEM_LIFE_MORE = ("support_totem_life_+%_final", "support_greatwood_maximum_life_+%_final")
TOTEM_RESIST = ("totem_elemental_resistance_%",)
TOTEM_CHAOS_RESIST = ("totem_chaos_resistance_%",)
TOTEM_RESIST_MAX = ("totem_maximum_all_elemental_resistances_%",)
TOTEM_PHYS_REDUCTION = ("totem_additional_physical_damage_reduction_%",)
TOTEM_REGEN = ("totems_regenerate_%_life_per_minute",)
# The condition that holds for the build while a totem is kept up, in the client's words.
TOTEM_CONDITION = "while you have a Totem"
# Stat ids on the deployer and its supports that carry no number the model uses: they name the kind or the owner of a skill, or the
# skill deals no damage itself. Read as flags by `catalog.deployables`, so a deployer is recognised by its types and these.
KIND_FLAGS = ("is_hazard", "base_deal_no_damage", "base_skill_summons_ballista_totems", "base_skill_summons_melee_attacking_totems",
              "skill_used_by_totem", "skill_used_by_melee_totem", "base_skill_is_ballistified", "supported_by_spell_totem",
              "skill_disabled_unless_cloned", ADDS_COOLDOWN)
LOOKS = "muzzle_flash"  # in the id of the stats that only choose an animation
# What the coverage map may claim. The deployers `score_deployed` scores (docs/evidence/DEPLOYABLES/README.md). The four from Spell Totem on
# take the socketed skill as an input. The unused bow totem is not among them: it needs a crossbow and no skill it takes scores with one.
SCORED_DEPLOYERS = ("DarkEffigyPlayer", "FlameEffigyPlayer", "ShockwaveTotemPlayer", "SiegeBallistaPlayer", "ArtilleryBallistaPlayer",
                      "ShrapnelTrapThrowPlayer", "FireTrapThrowPlayer", "ClusterTrapThrowPlayer", "FreezingTrapThrowPlayer",
                      "ElectrocutionTrapThrowPlayer", "ConcussiveTrapThrowPlayer", "NullTrapThrowPlayer",
                      "SummonMetaTotemSpellTotemPlayer", "AncestralWarriorTotemPlayer", "MetaMortarCannonPlayer",
                      "IzarosPrototypePlayer")
# A claim: (kind of skill, what else keeps it partial or "", what the scenario must declare or ""). A stat of a kind counts as modeled only
# when every skill of that kind in the client is scored: `claims` counts them. A ballista is a totem.
TOTEMS, BALLISTAE, TRAPS = ("totem", "ballista"), ("ballista",), ("trap",)
_HAZARD = "read for traps only: no scoring path has the other hazards"
_LIMIT = "read for the limit of totems and traps, not for the other skills with a limit"
_DURATION = "read for the duration of a totem, not for the other skills with a duration"
# Splintering Totem is refused, so what its support says is read only on other supports.
REFUSED_SUPPORTS = {SPLINTERS: "the scorer refuses a totem with this support: how long the pieces stand is not traced"}
HITS, WAIT, NEAR = "how often a totem is hit", "how long a trap waits for an enemy", "how many totems stand near the supported one"
CHARGES, RAGE, CURSES = "the charges per second (or the charge sources snapshot)", "the Rage of the character", "the curses on the character"
# scripts/check_deployables_claims.py scores each stat with and without it: without a declared input it changes the dps under the default
# scenario, with one it does so only when the input is given.
MOD_CLAIMS = {
    **dict.fromkeys((*TOTEM_ATTACK_SPEED, *TOTEM_CAST_SPEED, *ATTACK_SPEED_PER_TOTEM, *CAST_SPEED_PER_TOTEM, *TOTEM_SPEED_MORE,
                     *TOTEM_LIMIT, *TOTEM_LEVEL, *PLACEMENT_SPEED, *TOTEM_DURATION, *MELEE_TOTEM_LIMIT, *ATTACKING_TOTEM_LIMIT,
                     "totem_damage_+%", "totem_damage_+%_per_10_devotion"), (TOTEMS, "", "")),
    "totem_damage_+%_per_rage": (TOTEMS, "", RAGE), "totem_damage_+%_per_active_curse_on_self": (TOTEMS, "", CURSES),
    **dict.fromkeys(TOTEM_LIFE + TOTEM_RESIST + TOTEM_RESIST_MAX + TOTEM_PHYS_REDUCTION + TOTEM_REGEN, (TOTEMS, "", HITS)),
    **dict.fromkeys((*BALLISTA_ATTACK_SPEED, *BALLISTA_LIMIT, *FULL_FORMATION, "ballista_damage_+%", "ballista_critical_damage_+%"),
                    (BALLISTAE, "", "")),
    **dict.fromkeys((*TRAP_COOLDOWN, TRAP_LEVEL[0], REARM_CHANCE[0], "trap_damage_+%", "trap_critical_strike_chance_+%",
                     "trap_critical_strike_multiplier_+"), (TRAPS, "", "")),
    **dict.fromkeys((TRAP_LIMIT[0], *REARM_TIME, ARMING_TIME[0]), (TRAPS, "", "")),
    **dict.fromkeys(TRAP_USES, (TRAPS, "reported: stored uses do not change the steady rate", "")),
    **dict.fromkeys(("hazard_damage_+%", "hazard_critical_strike_chance_+%", "hazard_critical_strike_multiplier_+", REARM_CHANCE[1],
                     TRAP_LEVEL[1]), (TRAPS, _HAZARD, "")),
    **dict.fromkeys((ANY_LIMIT, "elemental_skill_limit_+"), (TOTEMS + TRAPS, _LIMIT, "")),
    TOTEM_ACTIVE_SPEED: (TOTEMS, "read for the skill of a totem only, not for the character's own attacks", ""),
}
SUPPORT_CLAIMS = {
    **dict.fromkeys((*TOTEM_ATTACK_SPEED, *TOTEM_CAST_SPEED, AGE_SPEED, AGE_SPEED_CAP, *TOTEM_DURATION, *PLACEMENT_SPEED,
                     *TOTEM_LIMIT_SET), (TOTEMS, "", "")),
    **dict.fromkeys(TOTEM_LIFE_MORE, (TOTEMS, "", HITS)), **dict.fromkeys((NEAR_DAMAGE, NEAR_CAP), (TOTEMS, "", NEAR)),
    **dict.fromkeys(("support_trap_damage_+%_final", "support_clustertrap_damage_+%_final", "support_multithrow_damage_+%_final"), (TRAPS, "", "")),
    **dict.fromkeys((NO_TRIGGER_SECONDS[0], "skill_detonation_time_+%"), (TRAPS, "", WAIT)),
    REARM_CHANCE[1]: (TRAPS, _HAZARD, ""),
    EXTRA_TRAPS[0]: (TRAPS, "every trap thrown spends a cooldown use: changes the score only when the throw time binds", ""),
    **dict.fromkeys((ANY_LIMIT, DOUBLE_LIMIT[0]), (TOTEMS + TRAPS, _LIMIT, "")),
    **dict.fromkeys(DURATION_FINALS, (TOTEMS + TRAPS, _DURATION, "")),
}
# The stats that name the kind of skill gem in a totem.
NAMES_GEM = {**dict.fromkeys((*TOTEM_ATTACK_SPEED, *ATTACK_SPEED_PER_TOTEM, *BALLISTA_ATTACK_SPEED), "Attack"),
             **dict.fromkeys((*TOTEM_CAST_SPEED, *CAST_SPEED_PER_TOTEM), "Spell")}
# A deployer's own stats.
DEPLOYER_CLAIMS = {**dict.fromkeys(("base_number_of_totems_allowed", "base_totem_duration"), ""),
                   # the fixed limit and the pause are Ancestral Warrior Totem's, which stands only with charges
                   **dict.fromkeys((FIXED_LIMIT, IDLE, CHARGES_ANY, CHARGES_ENDURANCE, CHARGE_DURATION, CHARGE_DAMAGE), CHARGES), **dict.fromkeys((*TOTEM_RESIST, *TOTEM_CHAOS_RESIST, CHARGE_LIFE), HITS)}


def _claim(kinds, why, needs, of_kind, inside=None, names_gem=""):
    """(status, reader, reason) of a claim. of_kind: {kind: [(deployer, whether it is scored)]} of the client. inside: {deployer: {"Attack" or
    "Spell": {"admitted", "scored"}}} of the socketed skills. A refused gem inside is the hit model's gap, so it leaves the claim of a totem stat
    alone, but a stat that names that kind of gem (`names_gem`) is partial."""
    all_ = [x for k in kinds for x in of_kind.get(k, ())]
    refused = sorted(d for d, scored in all_ if not scored)
    if refused:
        why = "; ".join(x for x in (why, f"scored with {len(all_) - len(refused)} of {len(all_)} such skills, not with {', '.join(refused)}") if x)
    if why or not all_:
        return "partial", READER, why or "the client has no such skill"
    note = "" if kinds == TRAPS else gems_inside(inside, [d for d, _ in all_])
    if names_gem:
        gaps = [d for d, by in (inside or {}).items() if d in dict(all_) and by.get(names_gem, {"scored": 0, "admitted": 0})["scored"] < by.get(
            names_gem, {"admitted": 0})["admitted"]]
        if inside is None or gaps:
            return "partial", READER, f"names the {names_gem} skills in a totem: {gems_inside(inside, gaps, names_gem)}"
    return ("modeled_declared", READER, "; ".join(x for x in ("scenario input declared: " + needs, note) if x)) if needs else ("modeled", READER, note)


def gems_inside(inside, deployers, kind=None):
    """"socketed skills scored: <totem> n of m, ..." of the totems that take a socketed skill, from the survey (`inside`)."""
    if inside is None:
        return "socketed skills not counted for this client"
    rows = [(d, inside[d][kind] if kind else {k: sum(v[k] for v in inside[d].values()) for k in ("scored", "admitted")}) for d in sorted(deployers)
            if d in inside and (kind is None or kind in inside[d])]
    return "socketed skills scored: " + ", ".join(f"{d} {n['scored']} of {n['admitted']}" for d, n in rows) if rows else ""


def claims(info):
    """What the coverage map may count: {"deployers", "children"} (sets of effect ids) and "stats" (a deployer's own), "mod_stats" and
    "support_stats", {stat: (status, reader, reason)}, and "refused_supports" {the stat that marks such a support: reason}. `info` is {"deployers": [...], "kinds": {deployer: "totem", "ballista" or "trap"},
    "scored": {deployer: the child the score reads}, "unused": [deployers whose gem the client marks unused, not counted], "inside": see `_claim`};
    only the scored child of these deployers counts. None gives no claims."""
    if not info:
        return {"deployers": set(), "children": set(), "stats": {}, "mod_stats": {}, "support_stats": {}, "refused_supports": {}}
    if "unused" not in info:
        raise ValueError("the collection predates catalog.deployables/3 (no list of unused gems): collect again")
    unused, inside = set(info["unused"]), info.get("inside")
    deployers = set(SCORED_DEPLOYERS) & set(info["deployers"]) - unused
    of_kind = {}
    for d in sorted(set(info["deployers"]) - unused):
        of_kind.setdefault(info["kinds"][d], []).append((d, d in deployers))
    return {"deployers": deployers, "children": {info["scored"][d] for d in deployers if info["scored"].get(d)},
            "stats": {s: _claim(TOTEMS, "", needs, of_kind, inside) for s, needs in DEPLOYER_CLAIMS.items()},
            "mod_stats": {s: _claim(*c, of_kind, inside, NAMES_GEM.get(s, "")) for s, c in MOD_CLAIMS.items()},
            "support_stats": {s: _claim(*c, of_kind, inside, NAMES_GEM.get(s, "")) for s, c in SUPPORT_CLAIMS.items()}, "refused_supports": REFUSED_SUPPORTS}


@dataclass(frozen=True)
class Scenario:
    """What the client does not state. totems: how many totems are placed (None: as many as the limit allows).
    wait_us: how long a thrown trap waits for an enemy to arrive after it is armed (and again after each rearm).
    hits_per_second: how often the enemy's hit lands on one totem (0: totems are not hit and last their duration).
    totems_near: allied totems near a totem supported by Greatwood.
    counts: what the duration terms per a count need (`combat.curses.COUNTS`), {"strength": 150, ...}, and "rage" and "curses_on_self" for
    the totem damage per Rage and per curse; a term without its count is unread.
    charges_per_s: {"power": x, "endurance": y}, the charges the character has to spend on totems that cost charges. None: what the charge model
    finds in the build when the scorer has the charge sources snapshot, else none."""

    totems: int | None = None
    wait_us: int = 0
    hits_per_second: float = 0
    totems_near: int = 0
    counts: dict | None = None
    charges_per_s: dict | None = None

    def __post_init__(self):
        for kind, x in (self.charges_per_s or {}).items():
            if kind not in ("power", "endurance") or isinstance(x, bool) or not isinstance(x, Real) or not 0 <= x < math.inf:
                raise ValueError("charges_per_s: {power|endurance: a rate of 0 or more per second}")


@dataclass(frozen=True)
class Socketed:
    """The skill gem in a totem that uses a socketed skill: a client effect id, its gem level and its stat set part. For Izaro's Prototype: the
    trap skill whose traps it sets off, with the supports in the trap's own gem ((effect id, level), ...)."""

    skill: str
    level: int
    part: int = 1
    supports: tuple = ()


@dataclass(frozen=True)
class Plan:
    deployer: str
    kind: str
    level: int
    child: str | None
    place_us: int  # placement (totem) or throw (trap) time at the declared speed
    cooldown_us: int  # trap throw cooldown after recovery, 0 for a totem
    stored_uses: int
    limit: int  # totems placed at once, or traps alive at once
    duration_us: int  # totem duration, 0 when the deployed skill does not expire
    arming_us: int  # trap arming time plus the seconds a hazard cannot trigger, 0 for a totem
    rearm_pct: int  # chance a trap rearms after it goes off, percent; over 100 carries over
    rearm_us: int  # time a trap takes to rearm
    manual: bool  # the player sets the trap off: no wait for an enemy
    throws: int  # traps thrown by one throw, or totems placed by one placement
    life: int | None  # life of one totem
    guard: dict | None  # what one totem takes from a hit: resistances, maximum, physical reduction, regeneration percent per minute
    per_totem: tuple  # (source, stat id, value): speed increases that count once per totem kept up
    age_speed: tuple | None  # (percent per second, cap): speed a totem gains with age
    near: tuple | None  # (source, percent, cap): more damage per allied totem near the supported one
    rows: tuple  # the damage, crit and speed rows for the deployed hit
    charges: tuple = ()  # (("power", n), ("endurance", n)): the charges one placement consumes
    idle_pct: int = 0  # pause of the totem after each use, percent of the use time
    child_recovery_pct: int = 100  # cooldown recovery of a socketed skill with a cooldown
    applied: tuple = ()  # (source, stat id, value, role) the model read
    unapplied: tuple = ()  # (source, stat id, why)
    rearmed_at_once: bool = False  # from build 27615557 on a rearmed trap waits for no other trap


def _half_away(x):
    """Round a Fraction half away from zero (the client's conversion of a duration or a life total)."""
    q = int(abs(x) + Fraction(1, 2))
    return q if x >= 0 else -q


def _stats(stats, names):
    return [(src, st, v) for src, st, v in stats if st in names]


def _row(source, stat, kind, value, name="Damage"):
    return {"source": source, "stat": stat, "name": name, "kind": kind, "value": int(value), "damage_types": None,
            "tags_required": (), "keywords_required": (), "requires": ()}


def support_stats(snapshot, supports):
    """[(source, stat id, value)] of the deployable supports, the level's stats over the constants (a stat without a number is 1); a
    support that is not one is left out. supports: ((effect id, level), ...)."""
    out = []
    table = snapshot["supports"]
    for eid, level in supports:
        entry = table.get(eid)
        if entry is None:
            continue
        stats = {**{s: 1 for s in entry["implicit"]}, **entry["constants"]}
        stats.update(entry["levels"].get(str(level), {}).get("stats", {}))
        out += [(f"support:{eid}", st, v) for st, v in sorted(stats.items())]
    return out


def _admits(entry, types):
    """Whether the client type lists of a support admit a skill of these types."""
    return ((not entry["allowed"] or support_eligibility.matches(entry["allowed"], types))
            and not (entry["excluded"] and support_eligibility.matches(entry["excluded"], types)))


def meta_support(snapshot, effect):
    """The support a deployer puts on the skill socketed in it, or None for a deployer with a skill of its own."""
    children = snapshot["deployers"][effect]["children"]
    if any(not c["support"] for c in children):
        return None
    return next((c["effect"] for c in children if c["effect"] in snapshot["supports"]), None)


def refused_socketed(snapshot, effect, skill, types, classes=None):
    """[reason] when the client does not admit the socketed skill, whose client types are `types`: the type lists, and the weapon restriction of
    the totem's support against the item classes of the skill's own weapon requirement (`classes`; None: it has no requirement, and the client then
    does not look, 0x2b634f0)."""
    entry = snapshot["supports"][meta_support(snapshot, effect)]
    if not types:
        return [f"{skill} is not a skill in the client"]
    if not _admits(entry, set(types)):
        return [f"{effect} does not take {skill}: the client's skill types do not admit it"]
    if entry["weapons"] and classes is not None and not classes & set(entry["weapons"]):
        return [f"{effect} does not take {skill}: it takes skills for {' or '.join(entry['weapons'])}"]
    return []


def socketed_types(snapshot, effect, types):
    return frozenset(types) | set(snapshot["supports"][meta_support(snapshot, effect)]["added"])


def charge_mixes(snapshot, effect, stats=()):
    """[(("power", n), ("endurance", n))]: the ways to pay one placement. () for a deployer that costs no charges. With Ancestral Bond the
    client asks no charges of Spell Totem (0x1c1a6b0), so it consumes none and gets no bonus."""
    own = snapshot["deployers"][effect]["constants"]
    if own.get(CHARGES_ENDURANCE):
        return [(("power", 0), ("endurance", own[CHARGES_ENDURANCE]))]
    n = own.get(CHARGES_ANY, 0)
    if not n or any(st == ANCESTRAL_BOND[0] and v for _, st, v in stats):
        return [()]
    return [(("power", n - e), ("endurance", e)) for e in range(n + 1)]


def batches_per_s(n, gains_per_s, more_pct, duration_s, maximum, regular=False):
    """Charges per second a character can spend `n` at a time, from none. A gain gives one charge and `more_pct` percent of another; all are lost
    when no gain comes for `duration_s`. regular: the gains come at even times, else at random. The mean time to n solves the chain
    E(k) = wait + P(next gain in time) x E(k + gained) + P(not) x E(0)."""
    if n <= 0 or gains_per_s <= 0 or maximum < n or duration_s <= 0:
        return 0.0
    if regular:
        in_time = 1.0 if 1 / gains_per_s <= duration_s else 0.0
        wait = 1 / gains_per_s
    else:
        in_time = -math.expm1(-gains_per_s * duration_s)
        wait = in_time / gains_per_s
    extra = max(more_pct, 0) / 100
    whole = int(extra)
    part = extra - whole
    steps = [(0.0, 0.0)] * (n + whole + 2)  # (a, b) of E(k) = a + b x E(0)

    def after(k):
        return tuple((1 - part) * x + part * y for x, y in zip(steps[min(k + 1 + whole, n)], steps[min(k + 2 + whole, n)]))
    for k in range(n - 1, 0, -1):
        a, b = after(k)
        steps[k] = (wait + in_time * a, in_time * b + 1 - in_time)
    a, b = after(0)
    return n * (1 - b) / (1 / gains_per_s + a)


def refused_supports(snapshot, effect, supports, types=()):
    """[reason] for the deployable supports whose client type lists admit neither the deployer nor the skill it deploys. types: the client
    types of a socketed skill."""
    d = snapshot["deployers"][effect]
    kinds = [set(d["types"])] + [set(c["types"]) for c in d["children"] if not c["support"]] + ([set(types)] if types else [])
    out = []
    for eid, _ in supports:
        entry = snapshot["supports"][eid]
        fits = any(_admits(entry, k) for k in kinds)
        if not fits:
            out.append(f"{eid} does not support {effect}: the client's skill types do not admit it")
        elif SPLINTERS in entry["constants"]:
            out.append(f"{eid}: the totems a splintering totem breaks into are not modelled")
    return out


def _limit(base, d, effect, take, extra=(), doubled=()):
    """The client's limit of a totem or trap skill: base, the kind's own points and the points for every skill of a type, doubled."""
    types = set(d["types"])
    names = tuple(extra) + (ANY_LIMIT, *(s for s, kinds in TYPE_LIMITS.items() if types & set(kinds)))
    n = base + sum(take(names, "limit"))
    for name in (DOUBLE_LIMIT, *doubled):
        if any(take(name, "doubled limit")):
            n *= 2
    return max(n, 0)


def skill_speed(stats):
    """(increased skill speed of placing a totem or a banner, [(source, stat, why)] of the skill speed left out)."""
    left = [(src, st, "needs a state the placement model does not decide") for src, st, v in stats
            if v and (st.startswith(SKILL_SPEED_STATE) or st == "mark_use_speed_+%")]
    return sum(v for _, st, v in stats if st in SKILL_SPEED), left


def damage_counts(stats, counts=None):
    """{"devotion", "rage", "curses_on_self": how many count} for `DAMAGE_PER`; a count nobody states is missing. Rage counts as the client's
    per Rage effects do (`rage.effective`), and not at all with Druidic Rage."""
    counts = counts or {}
    out = {"devotion": sum(v for _, st, v in stats if st == DEVOTION), **{k: counts[k] for k in ("rage", "curses_on_self") if k in counts}}
    if "rage" in out:
        effect, final, whole = (sum(v for _, st, v in stats if st == name) for name in (RAGE_EFFECT, rage.EFFECT_FINAL, rage.EFFECT_WHOLE))
        out["rage"] = 0 if any(st == NO_RAGE_EFFECT and v for _, st, v in stats) else rage.effective(out["rage"], effect, final, whole)
    return out


def level_bonus(snapshot, effect, stats):
    """(gem levels the build adds to a deployer, the stats that add them)."""
    names = TRAP_LEVEL if snapshot["deployers"][effect]["kind"] == "trap" else TOTEM_LEVEL
    got = _stats(stats, names)
    return sum(v for _, _, v in got), tuple((src, st, v, "gem level") for src, st, v in got)


def totem_life(snapshot, d, level, increased=0, more=()):
    """Life of one totem: the ally life of the totem level of this gem level, times the life percent of the totem's monster (cut to a
    whole number), times the increases, times the supports' multipliers, rounded half away from zero."""
    totem = d.get("totem")
    if totem is None:
        return None
    base = snapshot["ally_life"][str(snapshot["totem_level"][str(level)])] * totem["life_pct"] // 100
    x = Fraction(base) * (100 + increased) / 100
    for v in more:
        x *= Fraction(100 + v, 100)
    return max(0, _half_away(x))


def plan(snapshot, effect, level, timing_row, weapon_us, stats=(), supports=(), speed_pct=100, recovery_pct=100, weapon=None, counts=None,
         socketed=None, charges=()):
    """The plan of one deployer at a level. timing_row: the deployer's timing row at this level (`TimedReplay.timing_row`);
    weapon_us: the worn weapon's attack time (a trap throw is an attack); stats: [(source, stat id, value)] of the build's nodes and
    items; supports: ((effect id, level), ...). speed_pct: the declared placement or throw speed as a whole percent. weapon: the base id of
    the worn trap, whose model sets the rearm time. counts: `Scenario.counts`. socketed: {"skill", "types", "cooldown_us"} of the skill in a
    totem that uses a socketed one. charges: one of `charge_mixes`."""
    d = snapshot["deployers"].get(effect)
    if d is None:
        raise ValueError(f"{effect} is not a deployer in the snapshot")
    if type(level) is not int or str(level) not in d["levels"]:
        raise ValueError(f"{effect}: no level {level}")
    kind = "ballista" if catalog.BALLISTA_FLAG in d["implicit"] else d["kind"]
    paid = dict(charges)
    if socketed is None:
        child = catalog.scored_child(d)
        child_attack = any(c["effect"] == child and "Attack" in c["types"] for c in d["children"] if not c["support"])
    else:
        child, child_attack = socketed["skill"], "Attack" in socketed["types"]
        supports = (*supports, (meta_support(snapshot, effect), 1))
    sup = support_stats(snapshot, supports)
    # a support that admits only the deployed skill does not change the limit or the duration of its deployer
    child_only = {f"support:{e}" for e, _ in supports
                  if e in snapshot["supports"] and not _admits(snapshot["supports"][e], set(d["types"]))}
    own_stats = (*effect_duration.STATS, ANY_LIMIT, *TYPE_LIMITS, *DOUBLE_LIMIT)
    allstats = list(stats) + [r for r in sup if not (r[0] in child_only and r[1] in own_stats)]
    applied, unapplied, rows = [], [], []

    def take(names, role):
        got = []
        for src, st, v in _stats(allstats, names):
            got.append(v)
            applied.append((src, st, v, role))
        return got

    def skip(names, why):
        unapplied.extend((src, st, why) for src, st, _ in _stats(allstats, names))

    attack = "Attack" in d["types"]
    game, new = snapshot["game"], client_build.is_new(snapshot.get("sources"))
    life = guard = age = near = None
    per_totem = ()
    idle, child_recovery = 0, 100
    if kind == "trap":
        mods = tm.read(allstats, frozenset(d["types"]), attack)
        recovery = recovery_pct + mods["recovery_increase"] + sum(take(TRAP_COOLDOWN, "trap cooldown recovery"))
        if recovery <= 0:
            raise ValueError("trap cooldown recovery must leave a positive percent")
        applied += [(src, st, v, "cooldown") for src, st, v in mods["consumed"] if tm.VOCAB[st] in tm.SCORED_KINDS]
        added = mods["uses_added"] + sum(take(TRAP_USES + ADDED_USES, "stored uses"))
        duration, cooldown, stored = resolve(timing_row, "attack" if attack else "cast", weapon_us if attack else 0, speed_pct,
                                             recovery)
        stored = client_build.stored_uses(stored + added, new) if cooldown else stored
        skip(PLACEMENT_SPEED + TOTEM_DURATION, "applies to totems, not a trap")
        limit = _limit(int(game["TrapBaseLimit"]), d, effect, take, TRAP_LIMIT)
        slower = sum(take(ARMING_TIME, "arming time"))
        arming = _half_away(Fraction(int(game["TrapBaseArmingTimeMs"]) * max(100 + slower, 0), 100)) * 1000
        model = None if any(take(LEGS, "model of the trap")) else weapon
        rearm_us = (sum(take(REARM_TIME, "rearm time")) or REARM_ANIMATION_OTHER_MS.get(model, REARM_ANIMATION_MS)) * 1000
        expiry = int(game["TrapBaseExpirationDurationMs"]) * 1000
        dur_inc = sum(take(TRAP_DURATION, "trap duration")) if expiry else 0
        if not expiry:
            skip(TRAP_DURATION, "the client gives traps no expiry")
        dur = expiry * (100 + dur_inc) // 100 if expiry else 0
        throws = 1 + sum(take(EXTRA_TRAPS, "additional traps per throw"))
        hold = sum(take(NO_TRIGGER_SECONDS, "seconds a hazard cannot trigger after creation")) * 10 ** 6
        arming = max(arming + hold, int(CLIENT_TICK_US))
        rearm_pct = max(0, sum(take(REARM_CHANCE, "rearm chance")))
        manual = bool(take(MANUAL_TRIGGER, "manual trigger"))
    else:
        inc = sum(take(PLACEMENT_SPEED + SKILL_SPEED, "placement speed"))
        unapplied += skill_speed([r for r in allstats if r[0] not in child_only])[1]
        if socketed is not None and socketed["cooldown_us"]:
            meta = snapshot["supports"][meta_support(snapshot, effect)]
            if ADDS_COOLDOWN in meta["implicit"]:
                timing_row = {**timing_row, "cooldown_us": timing_row["cooldown_us"] + socketed["cooldown_us"]}
            grenade = GRENADE_COOLDOWN if "Grenade" in socketed["types"] else ()
            faster = sum(take(grenade, "cooldown recovery"))
            mine = [r for r in allstats if r[0] not in child_only]
            declared = recovery_pct - 100 + faster
            recovery_pct = tm.recovery_pct(tm.read(mine, frozenset(d["types"]), attack)) + declared
            mods = tm.read(allstats, frozenset(socketed["types"]), child_attack)
            child_recovery = tm.recovery_pct(mods) + declared
            if min(recovery_pct, child_recovery) <= 0:
                raise ValueError("cooldown recovery must leave a positive percent")
            applied += [(src, st, v, "cooldown recovery") for src, st, v in mods["consumed"] if tm.VOCAB[st] == "recovery"]
        duration, cooldown, stored = resolve(timing_row, "attack" if attack else "cast", weapon_us if attack else 0,
                                             speed_pct + inc, recovery_pct)
        idle = d["constants"].get(IDLE, 0)
        own = d["levels"][str(level)]["stats"]  # the limit and the resistances the skill gives its totem at this level
        base = d["constants"].get("base_number_of_totems_allowed", own.get("base_number_of_totems_allowed", d["constants"].get(FIXED_LIMIT)))
        if base is None:
            raise ValueError(f"{effect}: the client states no totem limit")
        melee = "base_skill_summons_melee_attacking_totems" in d["implicit"]
        more = TOTEM_LIMIT + (BALLISTA_LIMIT if kind == "ballista" else ()) + (MELEE_TOTEM_LIMIT if melee else ())
        more += ATTACKING_TOTEM_LIMIT if melee or kind == "ballista" else ()
        for names in (BALLISTA_LIMIT, MELEE_TOTEM_LIMIT, ATTACKING_TOTEM_LIMIT):
            if not set(names) & set(more):
                skip(names, f"applies to another kind of totem, not to this {kind}")
        if FIXED_LIMIT in d["constants"]:
            limit = int(d["constants"][FIXED_LIMIT])
            skip((*more, ANY_LIMIT, *TYPE_LIMITS, *DOUBLE_LIMIT, *ANCESTRAL_BOND, *TOTEM_LIMIT_SET), "the client fixes the limit of this totem")
        else:
            limit = _limit(int(base), d, effect, take, more, (ANCESTRAL_BOND,))
            if take(TOTEM_LIMIT_SET, "totem limit set to 1"):
                limit = 1
        arming, rearm_pct, rearm_us, manual, throws = 0, 0, 0, False, 1
        if kind == "ballista" and any(take(FULL_FORMATION, "ballistae placed at once")):
            throws = max(limit, 1)
        base_dur = d["constants"].get("base_totem_duration")
        if base_dur is None:
            raise ValueError(f"{effect}: the client states no totem duration")
        dur_inc = sum(take(TOTEM_DURATION, "totem duration"))
        added, inc, final, used = effect_duration.terms(allstats, d["types"], counts)
        applied += [(src, st, v, "totem duration") for src, st, v in used]
        unapplied += effect_duration.unread(allstats, d["types"], counts)
        longer = d["constants"].get(CHARGE_DURATION, 0) * paid.get("endurance", 0)
        dur = effect_duration.milliseconds(int(base_dur), added, dur_inc + inc, final, longer) * 1000
        life = totem_life(snapshot, d, level, sum(take(TOTEM_LIFE, "totem life")),
                          (*take(TOTEM_LIFE_MORE, "totem life (more)"), d["constants"].get(CHARGE_LIFE, 0) * paid.get("endurance", 0)))
        harder = d["constants"].get(CHARGE_DAMAGE, 0) * paid.get("power", 0)
        if harder:
            rows.append(_row("deployed:charges", CHARGE_DAMAGE, "MORE", harder))
        guard = {"elemental": own.get(TOTEM_RESIST[0], 0) + sum(take(TOTEM_RESIST, "totem resistance")),
                 "chaos": own.get(TOTEM_CHAOS_RESIST[0], 0) + sum(take(TOTEM_CHAOS_RESIST, "totem resistance")),
                 "maximum": sum(take(TOTEM_RESIST_MAX, "totem maximum resistance")),
                 "physical": sum(take(TOTEM_PHYS_REDUCTION, "totem physical reduction")),
                 "regen": sum(take(TOTEM_REGEN, "totem regeneration"))}
        have = damage_counts(allstats, counts)
        for src, st, v in _stats(allstats, tuple(DAMAGE_PER)):
            name, per = DAMAGE_PER[st]
            if name not in have:
                unapplied.append((src, st, f"needs the count {name!r} (Scenario.counts)"))
            elif v * (have[name] // per):
                rows.append(_row(src, st, "INC", v * (have[name] // per)))
                applied.append((src, st, v, f"damage per {name}"))
        # the speed of the skill a totem uses: increases join the build's own, multipliers follow
        mine, other = (TOTEM_ATTACK_SPEED, TOTEM_CAST_SPEED) if child_attack else (TOTEM_CAST_SPEED, TOTEM_ATTACK_SPEED)
        skip(other, f"the totem's skill is {'an attack' if child_attack else 'a spell'}")
        if kind == "ballista" and child_attack:
            mine += BALLISTA_ATTACK_SPEED
        else:
            skip(BALLISTA_ATTACK_SPEED, "applies to ballista attacks")
        for src, st, v in _stats(allstats, mine):
            rows.append(_row(src, st, "INC", v, "Speed"))
        take(mine, "totem skill speed")
        for src, st, v in _stats(allstats, TOTEM_SPEED_MORE + SPELL_TOTEM_MORE + GRENADE_BALLISTA_MORE):
            rows.append(_row("deployed:" + src, st, "MORE", v, "Speed"))
        take(TOTEM_SPEED_MORE + SPELL_TOTEM_MORE + GRENADE_BALLISTA_MORE, "totem skill speed (more)")
        mine, other = ((ATTACK_SPEED_PER_TOTEM, CAST_SPEED_PER_TOTEM) if child_attack
                       else (CAST_SPEED_PER_TOTEM, ATTACK_SPEED_PER_TOTEM))
        skip(other, f"the totem's skill is {'an attack' if child_attack else 'a spell'}")
        per_totem = tuple(_stats(allstats, mine))
        take(mine, "totem skill speed per totem")
        grow, cap = take((AGE_SPEED,), "totem skill speed per second"), take((AGE_SPEED_CAP,), "cap of that speed")
        if grow and cap and grow[0] > 0:
            age = (grow[0], cap[0])
        pct, most = take((NEAR_DAMAGE,), "damage per totem near"), take((NEAR_CAP,), "cap of those totems")
        if pct and most:
            near = (next(src for src, st, _ in sup if st == NEAR_DAMAGE), pct[0], most[0])
    # damage and crit rows
    for src, st, v in _stats(allstats, tuple(DAMAGE_INC) + tuple(DAMAGE_MORE) + tuple(CRIT)):
        name, rkind, kinds = CRIT.get(st) or ("Damage", "INC" if st in DAMAGE_INC else "MORE", DAMAGE_INC.get(st) or DAMAGE_MORE[st])
        if kind not in kinds:
            unapplied.append((src, st, f"applies to {'/'.join(kinds)} skills, not a {kind}"))
            continue
        rows.append(_row(src, st, rkind, v, name))
        applied.append((src, st, v, "crit" if st in CRIT else "damage"))
    seen = {(src, st) for src, st, *_ in applied + unapplied}
    unapplied += [(src, st, "support stat the deployables model does not read") for src, st, _ in sup
                  if (src, st) not in seen and st not in KIND_FLAGS and LOOKS not in st]
    return Plan(effect, kind, level, child, duration, cooldown, stored, limit, dur, arming, rearm_pct, rearm_us, manual,
                throws, life, guard, per_totem, age, near, tuple(rows), tuple(charges), idle, child_recovery, tuple(applied), tuple(unapplied), kind == "trap" and new)


def lifetime_us(plan_, scenario=Scenario(), hit=(), maximum=75):
    """How long one totem stands: its duration, or less when it dies first. hit: ((damage type, amount), ...), the expected damage of one
    enemy hit. Each type is lowered by the totem's resistance (at most `maximum` plus the build's points) or physical reduction, and the
    totem loses that `hits_per_second` times a second less its regeneration."""
    if not scenario.hits_per_second or plan_.life is None:
        return Fraction(plan_.duration_us)
    g = plan_.guard
    taken = Fraction(0)
    for kind, amount in hit:
        cut = {"physical": min(g["physical"], 100), "chaos": min(g["chaos"], maximum)}.get(kind, min(g["elemental"], maximum + g["maximum"]))
        taken += Fraction(amount).limit_denominator(10 ** 6) * (100 - cut) / 100
    loss = taken * Fraction(scenario.hits_per_second).limit_denominator(10 ** 6) - Fraction(plan_.life * g["regen"], 6000)
    if loss <= 0:
        return Fraction(plan_.duration_us)
    return min(Fraction(plan_.duration_us), plan_.life * 10 ** 6 / loss)


def deployed(plan_, scenario=Scenario(), hit=(), maximum=75):
    """The deployed count the plan sustains and, for a trap, its trigger rate per second (Fractions).

    Totem: one placement takes `place_us`, is ready once per `cooldown_us` and costs its charges, and a totem stands `lifetime_us`. So at
    most the lifetime over the longest of these can be kept up; the limit and the scenario's `totems` cap that.

    Trap: a trap goes off once, and once more each time it rearms. The client rolls the rearm chance after each trigger and takes 100
    points off it when the trap rearms, so a chance R (which may pass 100) gives R / 100 further triggers per trap on average. The first
    trigger holds a slot of the limit for the arming time and the wait for an enemy; a trap that does not rearm gives its slot back when it
    is set off. Each further trigger holds it for a tick, the rearm time, the arming time again and the wait. At the limit a new trap
    removes the oldest one, so the player is free to replace a trap that has gone off by a new one, which is the faster use of a slot: traps are
    thrown as often as the cooldown, the throw time and the slots allow, and rearmed traps use the slots that are left. The traps of one
    player go off at least `TRAP_SPACING_US` apart. `manual` traps need no wait. Every trap thrown spends one cooldown use.

    From build 27615557 on (0x1ee2e50) only the first trigger of a trap waits for the player's other traps: a trap that has rearmed goes off at once and
    leaves the queue alone, so its trigger holds its slot a tick less and the spacing caps the traps thrown, not the triggers."""
    if plan_.kind != "trap":
        want = plan_.limit if scenario.totems is None else scenario.totems
        if type(want) is not int or want < 0 or want > plan_.limit:
            raise ValueError(f"totems: 0 to {plan_.limit}")
        life = lifetime_us(plan_, scenario, hit, maximum)
        every, why = max((Fraction(plan_.place_us), "duration"), (Fraction(plan_.cooldown_us), "cooldown"))
        for charge, n in plan_.charges:
            have = Fraction((scenario.charges_per_s or {}).get(charge, 0)).limit_denominator(10 ** 6)
            if n and not have:
                return {"totems": Fraction(0), "lifetime_us": life, "limited_by": "charges", "charges_per_s": {c: Fraction(0) for c, _ in plan_.charges}}
            if n and n * 10 ** 6 / have > every:
                every, why = n * 10 ** 6 / have, "charges"
        keep = life * plan_.throws / every
        up = min(Fraction(want), keep)
        out = {"totems": up, "lifetime_us": life, "limited_by": why if keep < want else "limit"}
        if plan_.charges:  # what keeping them up spends
            out["charges_per_s"] = {c: n * up * 10 ** 6 / life / plan_.throws for c, n in plan_.charges}
        return out
    wait = 0 if plan_.manual else scenario.wait_us
    throw_rate = min(Fraction(10 ** 6 * plan_.throws, plan_.place_us),
                     Fraction(10 ** 6, plan_.cooldown_us) if plan_.cooldown_us else Fraction(10 ** 6 * plan_.throws, plan_.place_us))
    slots = Fraction(plan_.limit)
    first = Fraction(plan_.arming_us + wait, 10 ** 6)
    spaced = 10 ** 6 / TRAP_SPACING_US
    again = ((Fraction(0) if plan_.rearmed_at_once else CLIENT_TICK_US) + plan_.rearm_us) / 10 ** 6 + first
    chance = Fraction(plan_.rearm_pct, 100)
    thrown = min(throw_rate, slots / first, *([spaced] if plan_.rearmed_at_once else []))
    rearmed = min(thrown * chance, (slots - thrown * first) / again)
    rate = thrown + rearmed if plan_.rearmed_at_once else min(thrown + rearmed, spaced)
    limited = ("trap spacing" if rate < thrown + rearmed or plan_.rearmed_at_once and thrown == spaced < throw_rate else
               "limit" if thrown < throw_rate or rearmed < thrown * chance else "throw rate")
    return {"traps": thrown * first + rearmed * again, "rate": rate, "throw_rate": throw_rate, "thrown": thrown,
            "triggers_per_trap": (thrown + rearmed) / thrown if thrown else 1 + chance, "limited_by": limited}


def pulses(snapshot, effect, level, stats=(), recovery_pct=100):
    """(seconds between two pulses, damage percent of what a pulse sets off) of a detonator totem. recovery_pct: the declared cooldown recovery."""
    d = snapshot["deployers"][effect]
    child = next(c for c in d["children"] if not c["support"])
    own = {**child["constants"], **child["levels"][str(level)]["stats"]}
    recovery = tm.recovery_pct(tm.read(list(stats), frozenset(child["types"]), False)) + recovery_pct - 100
    if recovery <= 0:
        raise ValueError("cooldown recovery must leave a positive percent")
    return Fraction(_half_away(Fraction(own[PULSE_EVERY] * 100, recovery)), 1000), own.get(PULSE_DAMAGE, 0)


def pulsed(trap, every_s, totems):
    """Triggers per second when `totems` detonators stand over a full limit of traps (`trap`: the trap's `Plan`). The pulses of several
    totems are evenly spaced, and a trap that is not armed yet when one comes waits for the next. A totem that would only pulse out of step
    with the rearming is placed in step with another, so one more totem never sets off fewer traps. The traps a pulse sets off are spaced in every
    build; from 27615557 on they have a queue of their own."""
    again = (CLIENT_TICK_US + trap.rearm_us + trap.arming_us) / 10 ** 6

    def rate(n):
        gap = Fraction(every_s) / n
        return 1 / (gap * -(-again // gap))

    whole = int(totems)
    best = [Fraction(0)]
    for n in range(1, whole + 2):
        best.append(max(best[-1], rate(n)))
    per_trap = best[whole] + (best[whole + 1] - best[whole]) * (Fraction(totems) - whole)
    return min(per_trap * trap.limit, 10 ** 6 / TRAP_SPACING_US)


def standing_rows(plan_, out, scenario=Scenario()):
    """The rows that depend on what is deployed (`out` of `deployed`): the speed per totem kept up (whole totems), the average of the
    speed a totem gains with age over its lifetime (cut to a whole percent), and Greatwood's damage per totem near."""
    if plan_.kind == "trap":
        return ()
    rows = [_row(src, st, "INC", v * int(out["totems"]), "Speed") for src, st, v in plan_.per_totem]
    if plan_.age_speed:
        grow, cap = plan_.age_speed
        seconds = out["lifetime_us"] / 10 ** 6
        # the client cuts percent x age to a whole number: point v is there from the age v / grow on
        mean = sum(1 - Fraction(v, grow) / seconds for v in range(1, min(cap, int(grow * seconds)) + 1))
        rows.append(_row("deployed:age", AGE_SPEED, "INC", int(mean), "Speed"))
    if plan_.near and scenario.totems_near:
        src, pct, most = plan_.near
        rows.append(_row(src, NEAR_DAMAGE, "MORE", pct * min(scenario.totems_near, most)))
    return tuple(r for r in rows if r["value"])
