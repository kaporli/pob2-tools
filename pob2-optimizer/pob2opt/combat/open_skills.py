"""Weapon bases and skills the hit takes only when asked (#391, opt-in, rule suffix `+open`). See docs/specs/open-skills.md.

A base is opened when each of its implicit stats is read, or does not change the hits of a use. Three kinds of stat are skipped:
those the default hit skips too (`implicits._NEUTRAL`, no row, as by default), those of `BASE_STATS` (a `refused` row of the score, which
counts as unread) and the hidden damage stats of the base, which the hit reads. A stat that changes a hit or adds hits and is not read
keeps the base refused, such as the ancestral boost of Strikes and the repeated Final Strike. What the hit does not read of the skill
itself is listed in `Score.gaps`.

A skill the default refuses is opened by group (`Open.reasons`): the client lists no cost, a shared cooldown group, a Talisman or Crossbow,
Frenzy Charges, or a stat that only looks like a damage conversion. A grenade is thrown with the worn crossbow, has its own stored uses and needs no bolt: its
one hit is the blast. A combo is scored as its whole chain of steps (`Open.steps`, `evaluation.combo_score`). With the snapshot every skill must pass `Open.settled`, also one the
default takes: a condition for its use that nothing declares, or hits and a use time the client tables leave open, refuse it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction

from ..catalog import implicits, no_damage, open_skills as catalog
from ..catalog.damage_levels import _STAT
from ..catalog.skill_conversions import AREA_STAT, STAT_MAP
from . import curses, repeats as repeats_module, resources, weapon_needs
from .charges import MAXIMUM_NOTE

SUFFIX = "+open"
LUCKY = {"physical_damage_is_lucky": "physical"}  # its text covers all physical hit damage, not the weapon's alone
# Implicit stats of spear, one-handed sword, crossbow and Talisman bases that leave the hits as they are: {stat: what is left out}.
BASE_STATS = {
    "base_damage_%_deflected": "defence: damage prevented when you deflect",
    "leech_%_blood_loss_of_target_on_kill": "recovery on a killing blow",
    "base_item_found_rarity_+%": "item rarity",
    "local_readied_stance_movement_speed_penalty_+%_final": "movement speed while readied",
    "movement_speed_penalty_+%_while_performing_action": "movement speed while attacking",
    "projectile_speed_+%_with_crossbow_skills": "projectile speed",
    "crossbow_bolt_additional_number_of_targets_to_pierce": "more targets for one bolt",
    "additional_ballista_totems_allowed": "the limit of ballistae",
    "minion_damage_+%": "damage of minions",
    "maximum_rage": "maximum Rage",
    "warcry_grant_X_rage_per_5_power": "Rage from warcries",
    "mark_effect_+%": "effect of marks",
    "ignite_chance_+%": "chance to ignite",
    "local_blackfire_implicit_ignite_duration_+%_final": "duration of ignite",
    "shock_effect_+%": "effect of shock",
}
BOLTS = "base_number_of_crossbow_bolts"  # on a crossbow base: more bolts per reload
# Basic attacks for a weapon with something in the other hand. The client tables ask for the one weapon class only: they do not say what the
# other hand must hold. Which hand hits comes from `weapon_needs` in the standard mode: the one whose class the row names.
UNSETTLED = frozenset({"MeleeSpearOffHandPlayer", "MeleeSwordShieldPlayer"})
# Requirements the default hit does not take: a Talisman attack hits with the Talisman, a crossbow shot with the crossbow.
WEAPONS = frozenset({"Talisman", "Crossbow"})
PAIR_OR_TWO_HANDS = "Dual or Two Hand Swords"  # taken for a skill of `Open.repeats`: a two-handed sword, or a sword in each hand
MARTIAL = "Any Martial Weapon"  # a list of weapon classes like the ones the default takes; the worn weapon must be one of them
# Skills that consume Power Charges but need none, and whose charges do not change the scored hit (their text): Wyvern Rend consumes one if it
# can, for a buff, those of Falling Thunder only fire projectiles, and one turns Oil Barrage into the barrage of its third stat set.
OPTIONAL_CHARGES = frozenset({"WyvernRendPlayer", "FallingThunderPlayer", "OilBarragePlayer"})
NO_COST = "missing payment components"
OWN_GROUP = 66  # the cooldown group of a skill that shares its cooldown with no other
FRENZY, FRENZY_COUNT = "SkillConsumesFrenzyChargesOnUse", "per Frenzy Charge"
FREE_CHARGES = "charges={} are the caller's assumption; the primary hit is scored, what the charges add to it is not"
NO_HIT = "display_statset_no_hit_damage"
CONDITION = "HasUsageCondition"  # the client type of a skill that can be used only in a state (Glory, Combo, charges, ...)
CORPSE = "TargetsDestructibleCorpses"
HITS_WITHOUT_CORPSE = frozenset({"UnearthPlayer"})  # its text: the spikes hit enemies, corpses only add Minions
# Client types of a skill that name what a use needs. No input declares these, so the use is refused.
NEEDS = {
    CORPSE: "it needs a corpse",
    "RequiresReadiedStance": "it needs Ready Stance",
    "ActiveBlock": "it hits only in answer to an enemy's hit",
}
TWO_WEAPONS = "DualWieldOnly"
TOTEM = "UsedByTotem"
# Rows that change how long an object lasts, or how many last at once (0x27fa350, 0x27629c0), and need what no input declares or are not counted.
_LEFT_DURATION = frozenset(s for s, (at, *_) in curses.PER.items() if at in "BV") | {s for s in curses.NOT_READ if s.startswith("skill_effect_duration")}
LIMITS = frozenset({"base_limit_+", "maximum_number_of_orbs_+", "skill_has_double_limit", "support_storm_skill_limit_+",
                    *(k + "_skill_limit_+" for k in ("elemental", "fire", "cold", "lightning", "orb", "storm"))})  # of the sum 0x275d7c0
# What else the text of a skill says its hit needs. No type or stat of the client says it: others with the same ones hit without it.
_CULL, _LATER = "it hits only an enemy that can be culled", "it hits only once the enemy took enough damage"
STATES = {"LightningWarpPlayer": _CULL, "VileDisruptionPlayer": _CULL, "PowerSiphonPlayer": _CULL,
          "SnapPlayer": "it hits only an enemy with an Ailment it consumes", "HexblastPlayer": "it hits only a cursed enemy",
          "BladeVortexPlayer": "it needs Impales on enemies", "MagneticSalvoPlayer": "it needs arrows or bolts of other skills",
          "AbyssalPactPlayer": "it needs a Minion", "BunkerbusterPlayer": "it needs a reviving Minion", "KnifeInTheDarkPlayer": "it needs a Shade",
          "LivingBombPlayer": _LATER, "AbyssalLivingBomb": _LATER}
# The scored hit itself comes again while the use lasts. One hit per use is no lower bound: Orb of Storms and Thunderstorm allow one object at a
# time, which a cast replaces before its next hit is due. `catalog.PULSES` are the ones whose hits are known (`Open.pulses`).
REPEATS = re.compile(r"_(hit|bolt|pulse)_(interval|frequency)_ms$")
# Stats of a stat set that leave its hits or its use time open: {stat, or its start with a trailing *: why}.
OPEN_ENDS = {
    "action_attack_or_cast_time_uses_animation_length": "its use time is the length of an animation",
    "statset_index_for_*": "the steps of its combo use different stat sets, and how many steps it has is not known",
    "is_ice_crystal_explosion": "its crystals explode only when they are damaged or pushed",
    "crossbow_skill_has_no_ammo": "it can be fired only while another skill lasts",
    "damage_per_bloodstone_lance_+%_final": "it needs Bloodstone Lances on the enemy",
    "shield_charge_base_movement_speed": "it lasts as long as it travels, and how often it hits is not traced",
    "active_skill_requires_X_glory": "it needs Glory for each use",
    "eviscerate_number_of_flickers_per_frenzy_charges_consumed": "the hits its charges add are not traced",
}
# Stat sets after the first that one use certainly gives: {(skill, stat set): Frenzy Charges it needs}. The tables do not say when others hit.
# Rolling Slam: its first set deals no damage, the second is the first of the two slams of each use.
# The sets that detonate after a delay come with each use (`evaluation.blast_score`), the third of Explosive Spear with a Frenzy Charge.
LATER_SETS = {("SpearThrowPlayer", 2): 1, ("RollingSlamPlayer", 2): 0, ("ExplosiveSpearPlayer", 3): 1,
              **{(skill, part): 0 for skill, (_, part) in catalog.FUSES.items() if part > 1}}
OWN_SPEED = "supplementary_stat_container_attack_speed_+%_final"  # one more final multiplier of the attack speed, without a condition (0x270e500)
# Stats the conversion catalog refuses by their name although the hit needs none of them.
NOT_DAMAGE = frozenset({  # what they convert is no hit damage
    "active_skill_consume_enemy_fully_broken_armour_to_gain_hit_damage_stun_multiplier_+%", "exploit_debuff_attack_damage_to_convert_to_magnitude_%"})
NOT_COUNTED = {  # extra damage in a state: the hit without it is scored, and the stat is an unread unit
    "twister_gain_%_elemental_damage_of_corresponding_type": "extra elemental damage after it passes elemental ground",
    "wyvern_devour_base_all_damage_%_to_gain_as_lightning": "extra Lightning damage while it has the buff a Power Charge gives",
    "sulphite_grenade_spire_mined_buff_non_skill_base_all_damage_%_to_gain_as_lightning": "extra Lightning damage of the buff its blast grants",
    "electrocuting_arrow_%_damage_gained_as_extra_lightning_on_debuffed_target": "extra Lightning damage to a target that has its debuff",
}
READER = "combat/open_skills.py (opt-in +open)"
NEED_FRENZY = "active_skill_requires_X_frenzy_charges"
# What the reading of a use stat leaves out, for the coverage map.
CHOICES = {
    "skill_added_attack_time_by_distance_ms": "a leap is timed at its longest distance",
    "bear_skills_additional_base_attack_time_when_performing_from_default_stance": "the slower stance is taken",
    "bear_skills_additional_base_attack_time_when_performing_from_standing_stance": "the slower stance is taken",
    "skill_minimum_use_time_ms": "not applied when a totem uses the skill",
    NEED_FRENZY: "it decides whether the skill can be used, the score does not change with it"}
LINKS2 = "the shot also needs the links2 snapshots"  # the effect is an additional one of its gem (`gem_links2`), which another opt-in loads
READ = frozenset(_STAT) | frozenset(STAT_MAP) | {AREA_STAT, no_damage.FLAG} | (catalog.USE_STATS - {catalog.DURATION, catalog.FUSE, catalog.DUAL_DAMAGE})


def _round(x):
    """To the nearest whole number, a half away from zero, as the client does."""
    return int(x + Fraction(1, 2)) if x >= 0 else -int(-x + Fraction(1, 2))


def later_set(part, primary_bp):
    """The part row of an attack's later stat set with the client's multiplier (0x21cb160): the client adds the set's value to that of the
    primary set, and takes the primary's away again when the set's own flag (`UseSetAttackMulti`) says so. A set without the flag and
    without a value has the primary's."""
    if part["use_set_attack_multi"] or part["status"] not in ("ok", "no damage evidence"):
        return part
    return {**part, "status": "ok", "multiplier_bp": part["multiplier_bp"] + primary_bp - 10000}


def reload_ms(base_ms, speed_factor, more=0):
    """The reload time in ms (0x2711b30, 0x2711c30, 0x2711e30): the crossbow's, divided by the attack speed multiplier `speed_factor` (1 is
    none) and the ammunition skill's own `more` percent. The speed is a whole percent of at least -99."""
    speed = max(-99, _round(100 * Fraction(speed_factor) * Fraction(100 + more, 100) - 100))
    return _round(Fraction(base_ms * 100, 100 + speed))


@dataclass(frozen=True)
class FrenzyUse:
    """What one use of a skill that consumes Frenzy Charges does under a `ChargeMethod`: one hit, in the time of one use."""

    method: str
    charge_type: str
    charges: int
    strikes: int
    client_base_maximum: int
    note: str

    def duration_us(self, first_us):
        return first_us

    def as_dict(self):
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


class Open:
    """The loaded `catalog.open_skills` snapshot as the hit and the scorer use it."""

    def __init__(self, snapshot):
        self.display = frozenset(snapshot["display_only"])
        self.neutral = frozenset(BASE_STATS) | frozenset(LUCKY) | {BOLTS}
        self.rolls = snapshot["lucky_rolls"]
        self.skills = snapshot["skills"]
        self.values = snapshot["values"]
        self.ammo = snapshot["ammo"]
        self.reload_ms = snapshot["reload_ms"]
        self.free = frozenset(snapshot["free"])
        self.grenades, self.combos = frozenset(snapshot["grenades"]), snapshot["combos"]
        self.forms, self.talisman_forms = snapshot["forms"], frozenset(snapshot["talisman_forms"])
        # The standard mode (`evaluation.modes`): a skill the default takes keeps its number, what is not settled goes to `Score.gaps`, and
        # `repeats` ({skill: row}, `catalog.repeats`) holds the hits and the time of a use of channels and repeating skills (`combat.repeats`).
        self.keep_default, self.repeats = False, {}
        self.hands = None  # the standard mode: `combat.weapon_needs.Needs`, which hand an attack hits with and what it gives

    @staticmethod
    def _stats(worn, mods):
        return sorted({(w["base_id"], x["stat_id"]) for w in worn for row in w["implicit_rows"] for x in mods[row]["stats"]})

    def lucky(self, worn, mods):
        """{damage type: rolls} of the worn weapons. The stat is not local: it holds for spells and for the other hand too."""
        return {LUCKY[s]: self.rolls for _, s in self._stats(worn, mods) if s in LUCKY}

    @staticmethod
    def base_bolts(worn, mods):
        """The bolts the worn crossbow adds to each reload."""
        return sum(x["min"] for w in worn for row in w["implicit_rows"] for x in mods[row]["stats"] if x["stat_id"] == BOLTS)

    def base_rows(self, worn, mods, skill=None):
        """(applied rows, refused rows) of the worn weapon bases. The hidden base damage stats belong to the attack of their own
        weapon, which reads them: they are no rows."""
        applied, refused = [], []
        for base, stat in self._stats(worn, mods):
            source = "base:" + base
            if stat in LUCKY:
                applied.append((source, stat, "FLAG", 1))
            elif stat == BOLTS and skill in self.ammo:
                applied.append((source, stat, "BASE", self.base_bolts(worn, mods)))
            elif stat not in implicits._CONVERSIONS and stat not in implicits._ADDED and stat not in implicits._NEUTRAL:
                refused.append((source, stat, BASE_STATS.get(stat, "bolts per reload" if stat == BOLTS else "a base stat the hit does not read")))
        return applied, refused

    def stats(self, skill, part):
        """The stat ids that hold for one stat set of the skill: the primary set's without the ignored ones, and the set's own."""
        sets = self.skills.get(skill) or ()
        if not 1 <= part <= len(sets):
            return frozenset()
        own = sets[part - 1]
        return frozenset(own[1]) | (frozenset(sets[0][1]) - frozenset(own[2]))

    def value(self, skill, stat, level, part=1):
        row = self.values.get(skill, {}).get(str(part), {}).get(stat)
        return 0 if row is None else row["base"] + row["levels"].get(str(level), 0)

    def repeat(self, skill, part=1):
        """The `catalog.repeats` row of the skill, None for any other skill and for a later stat set, whose hits and time the row does not hold."""
        return self.repeats.get(skill) if part == 1 else None

    def bolts(self, skill, level):
        """The bolts one reload gives the shot, 0 when the client states none."""
        return self.value(self.ammo[skill], BOLTS, level) if skill in self.ammo else 0

    def weapon(self, skill, requirement):
        """Whether the skill hits with the weapon of a requirement the default does not take."""
        if requirement == PAIR_OR_TWO_HANDS:
            return skill in self.repeats
        return requirement == MARTIAL or requirement in WEAPONS and (requirement != "Talisman" or self.forms.get(skill) in self.talisman_forms) and (
            requirement != "Crossbow" or skill in self.ammo or skill in self.grenades)

    def by_hand(self, skill, restriction, tags):
        """Whether `weapon_needs` decides what an attack hits with, or whether a spell may be used: the requirement row is empty, or names classes no other
        rule here takes."""
        name = restriction["requirement_id"]
        if self.hands is None or name is None and "Attack" not in tags or name in weapon_needs.SIMPLE or name is not None and self.weapon(skill, name):
            return False
        return name is None or self.hands.reads(c["class_id"] for c in restriction["allowed"])

    def with_talisman(self, skill, part, tags, stats=frozenset()):
        """Whether a use of the skill is possible with a Talisman (0x229c250): it has a form, or a type or a stat lifts the need of one. stats: what the
        character's items and passives state."""
        return skill in self.forms or bool(weapon_needs.WITHOUT_FORM & (tags | stats | self.stats(skill, part)))

    @staticmethod
    def check_pair(requirement, two_slots, hand):
        """Raise when a requirement for a pair or a two-handed weapon meets a single one-handed weapon."""
        if requirement == PAIR_OR_TWO_HANDS and hand is None and not two_slots:
            raise ValueError("it needs two weapons (Build.hands) or a two-handed one")

    def steps(self, skill):
        """The stat set of each step of the skill's combo; empty for a skill without one."""
        return tuple(self.combos.get(skill, ()))

    def check(self, skill, part=1):
        if skill in UNSETTLED and self.hands is None:
            raise ValueError("the client tables do not say which weapons this attack needs and hits with")
        if skill in UNSETTLED and part > 1:
            raise ValueError(f"the client tables do not say when stat set {part} hits")
        if NO_HIT in self.stats(skill, part):
            raise ValueError(f"stat set {part} deals no hit damage ({NO_HIT})")

    def loads(self, skill):
        """The shots an ammunition skill loads."""
        return sorted(s for s, a in self.ammo.items() if a == skill)

    def reasons(self, skill, requirement, cost, cooldown_group, tags, conversions, by_hand=False):
        """Why the default refuses the skill, of what is opened here. Empty: the skill is one the default takes."""
        return [name for name, on in (("weapon", by_hand or self.weapon(skill, requirement)), ("no cost", cost == NO_COST and skill in self.free),
                                      ("cooldown group", cooldown_group != OWN_GROUP), ("frenzy", FRENZY in tags),
                                      ("conversion", bool(conversions))) if on]

    def needs(self, skill, level, tags, charges, hand):
        """What a use of the skill needs that the request does not declare."""
        tags = tags - {CORPSE} if skill in HITS_WITHOUT_CORPSE else tags
        states = STATES if self.hands is None else {**STATES, **weapon_needs.STATES}
        tags = tags - {"ActiveBlock"} if self.hands is not None and skill in weapon_needs.BLOCKS_WHILE else tags
        why = [text for tag, text in NEEDS.items() if tag in tags] + ([states[skill]] if skill in states else [])
        if CONDITION in tags and not (charges is not None and self.value(skill, NEED_FRENZY, level)):
            why.append("it can be used only in a state that is not declared (Glory, Combo or charges)")
        if TWO_WEAPONS in tags and hand is None:
            why.append("it needs two weapons (Build.hands)")
        return why

    def settled(self, skill, level, part, tags, charges, hand, opened=True, triggered=False):
        """Raise when `unsettled` gives a reason. With `keep_default` a skill the default takes keeps its number."""
        why = self.unsettled(skill, level, part, tags, charges, hand, opened, triggered)
        if why and (opened or not self.keep_default):
            raise ValueError("skill is not settled: " + "; ".join(why))

    def unsettled(self, skill, level, part, tags, charges, hand, opened=True, triggered=False):
        """Why the score of the skill is not settled: a use needs something that is not declared, or the client data leaves its hits or its time
        open. opened: the default refuses the skill. One the default takes keeps its rules for channels and for two weapons. triggered: the player
        does not use it, so the rows of `repeats` do not hold."""
        stats, primary = self.stats(skill, part), self.stats(skill, 1)
        steps, known = self.steps(skill), None if triggered else self.repeat(skill, part)
        if TOTEM in tags and not repeats_module.by_totem(known):
            known = None
        why = self.needs(skill, level, tags, charges, hand)
        why += [text for key, text in OPEN_ENDS.items() if not (steps and key.startswith("statset_index")) and any(
            s.startswith(key[:-1]) if key.endswith("*") else s == key for s in stats | (primary if key.endswith("*") else frozenset()))]
        if opened and "Channel" in tags and known is None:
            why.append("a channelled skill: the hits and the time of one use are not traced")
        if skill in catalog.PULSES and TOTEM in tags:
            why.append("when a totem uses it again, which replaces its object, is not traced")
        if skill not in catalog.PULSES and known is None:
            why += ["it hits again after an interval while it lasts" for s in stats if REPEATS.search(s)][:1]
        if part > 1 and part not in steps:
            need = LATER_SETS.get((skill, part))
            if need is None:
                why.append(f"the client tables do not say when stat set {part} hits")
            elif need and (charges is None or charges.charges < need):
                why.append(f"stat set {part} needs {need} Frenzy Charge(s) consumed")
        if "crossbow_ammo_skill_passively_reloads_incrementally" in self.stats(self.ammo.get(skill), 1):
            why.append("its ammunition comes back bolt by bolt")
        if (opened or steps) and hand is not None and not (known and self.both_weapons(skill, part)):
            why.append("its hits with two weapons are not traced")
        return sorted(set(why))

    def conversions(self, refused):
        """(still refused, unread rows) of the refused conversion stats of a skill."""
        rest = [(s, why) for s, why in refused if s not in NOT_DAMAGE and s not in NOT_COUNTED]
        return rest, [(s, NOT_COUNTED[s]) for s, _ in refused if s in NOT_COUNTED]

    def own_speed_pct(self, skill, part, level, hand=None):
        """The final attack speed multiplier of a stat set, as a percent. hand: the weapon slot of a use with two weapons."""
        dual = 100 if hand is None else repeats_module.dual_speed_pct(self.repeat(skill, part))
        if OWN_SPEED not in self.stats(skill, part):
            return dual
        own = 100 + (self.value(skill, OWN_SPEED, level, part) or self.value(skill, OWN_SPEED, level))
        return own if dual == 100 else Fraction(own * dual, 100)

    def both_weapons(self, skill, part=1):
        """Whether each hit of the skill's loop is one of each of two weapons (`combat.repeats`)."""
        return repeats_module.both_weapons(self.repeat(skill, part), catalog.BOTH_WEAPONS in self.stats(skill, 1))

    def base_time_us(self, skill, level):
        """(the time that replaces the weapon's or 0, the time added to it) of an attack before speed (0x27110c0, 0x1d85fa0). A leap is timed
        at its longest distance, a Bear skill from the slower of its two stances."""
        def v(stat):
            return self.value(skill, stat, level)
        stance = [v(f"bear_skills_additional_base_attack_time_when_performing_from_{s}_stance") for s in ("default", "standing")]
        return 1000 * v("active_skill_base_attack_time_override"), 1000 * (max(stance) + v("skill_added_attack_time_by_distance_ms"))

    def min_time_us(self, skill, level):
        """The shortest time of a use, after speed (0x2759d80)."""
        return 1000 * self.value(skill, "skill_minimum_use_time_ms", level)

    def reload_us(self, skill, level, base_id, speed_factor, more_bolts=0):
        """The share of one shot in the reload that follows the last bolt."""
        if skill not in self.ammo:
            return 0
        bolts = self.bolts(skill, level)
        if bolts < 1 or base_id not in self.reload_ms:
            raise ValueError("the client states no bolts or no reload time for this shot")
        time = reload_ms(self.reload_ms[base_id], speed_factor, self.value(self.ammo[skill], "active_skill_reload_speed_+%_final", level))
        return -(-1000 * time // (bolts + more_bolts))

    def lasts(self, skill, level, rows, types):
        """(milliseconds the object of a skill of `catalog.PULSES` lasts, duration rows read, duration rows not read), or None. rows: the raw
        (source, stat, value) of the build and its supports, read by the shared duration rule (`combat.curses.skill_duration`)."""
        if skill not in catalog.PULSES:
            return None
        ms, used = resources.effect_duration_ms(self.value(skill, catalog.DURATION, level), rows, types)
        return ms, used, [r for r in rows if r[2] and r not in used and (r[1] in _LEFT_DURATION or r[1] in LIMITS)]

    def pulses(self, skill, level, lasts=None):
        """(hits of one use, microseconds from one use to the next) of a skill of `catalog.PULSES`, or None. Its object hits first after one
        interval and then after each one while it lasts (Solar Orb 0x1eae030, Batwing Brume 0x1f221c0), and no speed changes the interval.
        A use over the limit ends the oldest object, so the player waits with the next use for the last hit that one still has. lasts:
        milliseconds the object lasts, None for the skill's own base."""
        if skill not in catalog.PULSES:
            return None
        interval, most = (self.value(skill, s, level) for s in catalog.PULSES[skill])
        lasts = self.value(skill, catalog.DURATION, level) if lasts is None else lasts
        if interval < 1 or most < 1:
            raise ValueError("the client states no interval or no limit for its hits")
        if lasts < interval:
            raise ValueError("its object ends before its first hit")
        hits = lasts // interval
        return hits, -(-1000 * hits * interval // most)

    def blast_wait_us(self, skill, level, between_ms, tags):
        """Microseconds from one use to the next of a skill whose only hit goes off after a delay (`catalog.FUSES` with stat set 1): a use before a
        place is free removes the oldest, which does not go off (0x1cec6d0, 0x1cecef0). 0 for any other skill and for a totem, which
        does not wait. between_ms: `combat.blasts.between_uses_ms` with the rows of the build, None for the skill's own base."""
        stat, part = catalog.FUSES.get(skill, (None, 0))
        if part != 1 or TOTEM in tags:
            return 0
        most = self.value(skill, stat, level)
        if (between_ms is None and most < 1) or (between_ms is not None and between_ms < 0):
            raise ValueError("no blast can wait: the client states no limit, or the build lowers it to 0")
        return 1000 * (-(-self.value(skill, catalog.FUSE, level) // most) if between_ms is None else between_ms)

    def frenzy(self, skill, level, method, maxima):
        """The `FrenzyUse` of a skill under the caller's `ChargeMethod`."""
        need = self.value(skill, NEED_FRENZY, level)
        if method.charges < need:
            raise ValueError(f"the skill needs {need} Frenzy Charge(s) to be used")
        most, note = maxima["max_frenzy_charges"], FREE_CHARGES.format(method.charges)
        return FrenzyUse(method.method, "Frenzy", method.charges, 1, most, note + (f"; {MAXIMUM_NOTE}" if method.charges > most else ""))

    def gaps(self, skill, part, level=1, lasts=None):
        """The skill's own stats the hit does not read, for the scored stat set. lasts: `Open.lasts` of a skill that places an object; "object"
        then holds its life, its hits, and the rows of the build that decide them or could."""
        sets = self.skills.get(skill)
        if not sets or not 1 <= part <= len(sets):
            return {"skill": skill, "part": part, "set": None, "unread": [], "note": "no such stat set in the snapshot"}
        out = {"skill": skill, "part": part, "set": sets[part - 1][0], "unread": sorted(self.stats(skill, part) - READ - ({catalog.DURATION} if skill in catalog.PULSES else frozenset()))}
        if lasts is not None:
            (ms, used, left), (hits, wait) = lasts, self.pulses(skill, level, lasts[0])
            out["object"] = {"lasts_ms": ms, "hits": hits, "one_use_every_us": wait, "read": [list(r) for r in used], "unread": [list(r) for r in left]}
        return out


def object_lasts(scorer, build):
    """`Open.lasts` of the build's skill, from its raw stats and the duration rows of its supports; None for a skill that places no object."""
    if scorer.open_skills is None or build.skill not in catalog.PULSES:
        return None
    rows = scorer.raw_stats(build) + list(build.support_effects.duration if build.support_effects is not None else ())
    return scorer.open_skills.lasts(build.skill, build.skill_level, rows, scorer.replay.skill_tags(build.skill))


def _scored(row):
    parts = row["before"] if row["after"] == "as before" else row["after"]
    return {int(p) for p, got in parts.items() if "scored" in got}


def _shots(row, census):
    """The rows of the shots an ammunition skill loads that score."""
    return [census[e] for e in row["loads"] if e in census and _scored(census[e])]


def reads(row, stat, census):
    """Whether the score of the skill reads its own use stat: a scored stat set has it, the shot an ammunition skill loads scores, or a step
    of the combo takes its set from it. row: the skill's row of the recorded census."""
    if "loads" in row:
        return bool(_shots(row, census))
    mine, sets = _scored(row), row["use"][stat]
    if stat in catalog.STEP_STATS:  # the last step has its own stat
        return bool(mine) and catalog.STEP_STATS.index(stat) + 2 < len(row.get("steps", ()))
    if stat == catalog.FINAL_STAT:
        return bool(mine) and bool(row.get("steps"))
    return bool(mine if 1 in sets else mine & set(sets))


def claims(census):
    """{effect id: {stat: (status, reader, reason)}} of `catalog.USE_STATS` from the "skills" of the recorded census. The stats are the skill's
    own and apply to it alone, so each skill counts for itself, and one no player can get ("out") does not count. The duration is read for the
    length of a placed object only: not claimed. `combat.blasts` claims the detonation time, its limits and the factor for two weapons."""
    out = {}
    for effect, row in census.items():
        got = {s for s in row.get("use", ()) if s not in (catalog.DURATION, catalog.DUAL_DAMAGE, *catalog.FUSE_STATS) and reads(row, s, census)}
        if not got or "out" in row:
            continue
        second = LINKS2 if all(r["role"] == "additional" for r in (_shots(row, census) if "loads" in row else [row])) else ""
        why = {s: "; ".join(w for w in (CHOICES.get(s, ""), second) if w) for s in sorted(got)}
        out[effect] = {s: ("partial" if w else "modeled", READER, w) for s, w in why.items()}
    return out
