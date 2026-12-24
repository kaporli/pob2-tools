"""Which hand an attack hits with and what that hand gives (#391, standard mode). See docs/specs/weapon-needs.md.

The client judges each hand on its own (0x229cab0, joined in 0x229c250). A requirement row allows the item classes it lists, `Unarmed` being an empty main
hand. Without a row an attack may be used with an attack weapon or an empty main hand (`NO_ROW`); a skill of the type `USE_GLOBAL` asks for nothing.

The base of a hand is one of these, never two together:

* its own range, where the stat set states one (`catalog.weapon_needs`). An attack that is not triggered and has one asks for an empty main hand or a
  shield, or is of the type NonWeaponAttack;
* the worn weapon's;
* for an empty main hand the class's unarmed damage and time (`Characters`), unless the skill `replaces` them.

A shield attack adds rate x rating / step of the worn shield, each term cut to a whole number (0x26787e0, 0x26799a0, 0x267ab70, 0x267b0d0).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

READER = "combat/weapon_needs.py (own weapon stats)"
_OWN = re.compile(r"(main|off)_hand_(weapon_(minimum|maximum)_\w+_damage|weapon_critical_strike_chance|base_weapon_attack_duration_ms|(minimum|maximum)_added_\w+_damage_per_\d+_shield_\w+)")

# Requirement rows whose classes are all weapons the hit has rules for: the worn weapon decides, without this module.
SIMPLE = frozenset({"Bow", "Quarterstaff", "One Hand Mace", "Two Hand Mace", "Any Mace", "One Hand Sword", "Two Hand Sword", "Any Sword", "One Hand Axe",
                    "Two Hand Axe", "Any Axe", "Dagger", "Claw", "DaggerClaw", "Spear", "SpearBow", "Flail", "Any Melee Weapon", "Any SwordAxe",
                    "Any MaceSwordAxe", "Any MaceSwordAxeStaff"})
UNARMED, NOTHING = "Unarmed", None
CASTERS = frozenset({"Wand", "Staff", "Sceptre"})  # weapons no attack uses
USE_GLOBAL, NON_WEAPON = "UseGlobalStats", "NonWeaponAttack"
# The attack weapons of the byte table at 0x342f038, without the thrown axes: no base of theirs can be worn in the main hand.
NO_ROW = frozenset({UNARMED, "Dagger", "One Hand Sword", "One Hand Axe", "One Hand Mace", "Bow", "Two Hand Sword", "Two Hand Axe", "Two Hand Mace", "Claw",
                    "FishingRod", "Warstaff", "Spear", "Crossbow", "Flail", "TrapTool", "Talisman"})
SHIELDS = frozenset({"TowerShield", "Buckler", "Targe", "CrestShield"})  # 0x342f0b8
THROWN = frozenset({"Thrown Shield", "Thrown One Hand Axe", "Thrown Two Hand Axe"})  # held only while a skill has thrown the item
# With a Talisman a skill without a form can be used only with one of these types or stats (0x229c250, 0x27c4930).
WITHOUT_FORM = frozenset({"UsableWhileShapeshifted", "Persistent", "Instant", "usable_while_shapeshifted", "usable_with_talisman", "skill_is_always_instant",
                          "skill_number_of_triggers", "skill_is_persistent"})
FORMLESS = "incompatible weapon class: a skill without a form cannot be used with a Talisman"
OFF_NOT_WEAPON = "RequiresOffHandNotWeapon"  # disabled with an attack weapon in the off hand
RATINGS = {"armour": ("Armour",), "evasion": ("Evasion",), "armour_and_evasion": ("Armour", "Evasion")}
EMPTY_HAND = frozenset({"keystone_hollow_palm_technique", "local_unique_facebreaker_minimum_base_damage"})  # they give an empty hand another base
# Keystones and an item with which the client lets a hand use a skill it could not (0x229cab0). No rule reads what the hand then gives.
LIFT_EMPTY = {"keystone_hollow_palm_technique": "Warstaff", "unique_facebreaker_can_use_mace_attacks_with_both_hands_empty_using_facebreaker_base_damage": "One Hand Mace"}
LIFT_WEAPON = {"keystone_feral": "Talisman"}  # {stat: the class the requirement row has to list}
LIFT_GRENADE = "keystone_trarthan_rebellion_technique"
NO_PER_RATING = "cannot_add_physical_damage_per_armour_and_evasion_rating"
# Own range of a triggered skill that says neither "not based on your weapon" nor carries one of the two types: that the worn weapon does not join it is
# an assumption.
ASSUMED = {"TriggeredTrailOfCaltropsPlayer": "its own damage range is taken in place of the worn weapon's; the client data does not say that the weapon's is left out"}
# What the number of an attack this module opens leaves out: {skill: (what, how the count of hits errs with it)}.
_FLASK = "each use spends charges of the Mana Flask, which are not counted"
OPEN = {
    **dict.fromkeys(("BleedingConcoctionPlayer", "FulminatingConcoctionPlayer", "ShatteringConcoctionPlayer"), (_FLASK, "high")),
    "AcidicConcoctionPlayer": (_FLASK + ", nor are the cloud and its blast", "unknown"),
    "ExplosiveConcoctionPlayer": (_FLASK + ", nor are the smaller flasks", "unknown"),
    "NightfallSoaringMidnightPlayer": ("the shield's way back and the cooldown that catching it skips are not counted", "unknown"),
    "RighteousDescentPlayer": ("the uses a Fragment of Divinity gives without a cooldown are not counted, and a leap is timed as a plain attack", "unknown"),
    "ShieldThrowPlayer": ("that the shield has to return before the next throw is not counted, nor are the hits of its way back", "unknown"),
}
# Attacks whose text names a weapon that the client data asks for nowhere: {skill: class}. Without it the number rests on the assumption that the skill can be used.
NAMED = {"RighteousDescentPlayer": "Spear"}
# What a use of an attack this module opens needs, from its text, its type or its other skill. No rule reads it.
_PROXY, _PUSTULE = "an object of another skill uses it, and how often is not traced", "it detonates once after its delay, or sooner with Poison: how often is not traced"
_FORM = "it belongs to a form that no Talisman gives"
STATES = {
    **dict.fromkeys(("BrinerotLivingLightningZapPlayer", "LivingLightningZapAttack", "LivingLightningZapAttackTwo", "NightmareStrikePlayer"), _PROXY),
    **dict.fromkeys(("CloneSiegeOfSandsDashPlayer", "CloneSiegeOfTimeDashPlayer"), "Sand Mirages use it, not the player: how often is not traced"),
    **dict.fromkeys(("ToxicDomainPustulePlayer", "TriggeredPoisonSporesPustulePlayer"), _PUSTULE),
    **dict.fromkeys(("PrimalAvatarQuadrillaSlamPlayer", "TreeWhipPlayer"), _FORM),
    "ChargedArcBoltsPlayer": "the projectiles of another skill release it, and how often is not traced",
    "DestructiveLinkSkeletonBombadierMinion": "a Minion uses it on command",
    "MistRavenCompanionSwoopPlayer": "a Companion uses it, not the player",
    "NightfallEmbraceTheFallPlayer": "it can be used only while the shield of Soaring Midnight is in flight",
    "ShadowExtractionBackstabPlayer": "it is a step of another skill, and when it comes is not traced",
    "ShieldWallPlayer": "its segments explode only when a slam, a warcry, Shield Charge or an enemy shatters them",
}
# Attacks that a trap or a totem sets off in the deployables model, which has no rule for when these hit.
DEPLOYED = {"EngulfedInDarknessPlayer": "it explodes when its target dies, is Immobilised or loses the Debuff, and how often is not traced"}
EMPTY_ONLY = frozenset({"MeleeUnarmedPlayer"})  # its text: an unarmed strike. With a weapon worn the basic attack is another skill
ONE_OF_PAIR = "the hits with a pair of weapons of which only one can use the attack are not traced"
BLOCKS_WHILE = frozenset({"ResonatingShieldPlayer", "ShieldChargePlayer"})  # they block while they channel: their hits are no answer to an enemy's hit


@dataclass(frozen=True)
class Source:
    """What an attack hits with when it is not the worn weapon. base: ((type, low, high), ...). us: the attack time the level's own is added to.
    crit_raw: the critical chance when the stat set has none of its own."""

    hand: str
    base: tuple
    us: int
    crit_raw: int | None


@dataclass(frozen=True)
class Hands:
    """The item classes of the two hands. shield: the worn shield's own {"Armour", "Evasion"}, None when no skill asks for it."""

    main: str | None
    off: str | None = NOTHING
    shield: dict | None = None


def _at(value, level):
    """The value of a stat at a gem level; None when the client states none for it."""
    if value["levels"]:
        return None if str(level) not in value["levels"] else value["base"] + value["levels"][str(level)]
    return value["base"] or None


def per_rating(rate, points, step):
    """What a shield's rating adds: cut to a whole number after the multiplication."""
    return rate * points // step


def lifted(stats, tags, allowed, main):
    """Why a hand the requirement row does not allow is no proof that the client forbids the skill, "" when it is. stats: what the character's items and
    passives state. main: the class in the main hand."""
    table = LIFT_EMPTY if main == UNARMED else LIFT_WEAPON if main in NO_ROW else {}
    names = [s for s, kind in table.items() if s in stats and kind in allowed]
    names += [LIFT_GRENADE] if LIFT_GRENADE in stats and "Grenade" in tags and main in NO_ROW - {UNARMED} else []
    return f"what a hand gives a skill with {', '.join(names)} is not modelled" if names else ""


def claims(skills):
    """{effect id: {stat: (status, reader, reason)}} of the own weapon stats of the attacks in `OPEN`. Partial: their number leaves something out. skills:
    {effect id: its stats}."""
    return {s: {stat: ("partial", READER, OPEN[s][0]) for stat in stats if _OWN.fullmatch(stat)} for s, stats in skills.items() if s in OPEN}


class Needs:
    """The loaded `catalog.weapon_needs` snapshot."""

    def __init__(self, snapshot):
        self.skills, self.unarmed_crit = snapshot["skills"], snapshot["unarmed_crit_raw"]
        self.casters = snapshot["casters"]

    def own(self, skill, part=1):
        return self.skills.get(skill, {}).get(str(part), {})

    @staticmethod
    def reads(allowed):
        """Whether each class a requirement row lists is one this module knows: a weapon, an empty hand, a shield."""
        classes = set(allowed)
        return bool(classes) and classes <= NO_ROW | SHIELDS | THROWN | CASTERS

    def hands(self, items, classes, shield=None):
        """`Hands` of the worn items ({"slot", "base_id"}). classes: {base id: class} of the attack weapons. shield: {"class", "Armour", "Evasion"} of the
        worn shield."""
        worn = {i.get("slot"): i.get("base_id") for i in items if i.get("slot") in ("Weapon 1", "Weapon 2")}
        main = classes.get(worn["Weapon 1"]) or self.casters.get(worn["Weapon 1"], "an unknown item") if "Weapon 1" in worn else UNARMED
        off = worn.get("Weapon 2")
        return Hands(main, NOTHING if off is None else classes.get(off) or (shield or {}).get("class", "another off-hand item"), shield)

    def hand(self, skill, part, tags, allowed, hands, hand=None):
        """The slots whose item allows the attack, of the one asked for or of both. Raises when none does: the client disables the skill. allowed:
        the classes of its requirement row, empty without one."""
        if OFF_NOT_WEAPON in tags and hands.off in NO_ROW:
            raise ValueError("incompatible weapon class: the skill cannot be used with a weapon in the off hand")
        if allowed and allowed <= THROWN:
            raise ValueError("what an attack with a thrown axe hits with is not traced")
        if skill in EMPTY_ONLY and hands.main != UNARMED:
            raise ValueError("incompatible weapon class: this basic attack is the one of an empty main hand")
        if USE_GLOBAL in tags and not allowed or self.own(skill, part).get("any_weapon"):
            return ("Weapon 1",)
        ok = [slot for slot, kind in (("Weapon 1", hands.main), ("Weapon 2", hands.off)) if kind is not NOTHING and kind in (allowed or NO_ROW)]
        if not ok:
            raise ValueError("incompatible weapon class: " + (f"the skill needs {' or '.join(sorted(allowed))}" if allowed else
                                                             f"an attack without a weapon requirement needs an attack weapon or an empty main hand, not {hands.main}"))
        if hand is not None and hand not in ok:
            raise ValueError(ONE_OF_PAIR)
        return tuple(ok) if hand is None else (hand,)

    def source(self, skill, level, part, tags, allowed, hands, character, hand=None, stats=frozenset()):
        """The `Source` of an attack, None when it hits with the worn weapon of the hand. character: the class's row of the class base index. stats:
        what the character's items and passives state."""
        ok, own = self.hand(skill, part, tags, allowed, hands, hand), self.own(skill, part)
        if "Attack" not in tags:
            return None  # a spell with a requirement row only asks for the weapon
        ranges = own.get("ranges", {})
        if "off" in ranges or own.get("per_shield"):
            if "Weapon 2" not in ok:
                raise ValueError("incompatible weapon class: the skill hits with a worn shield")
            return Source("Weapon 2", self._shield(own, level, hands.shield, stats), 0, None)
        if "main" in ranges:
            return Source("Weapon 1", self.range(ranges["main"], level), 1000 * own.get("attack_ms", {}).get("main", 0), own.get("crit_raw", {}).get("main"))
        if NON_WEAPON in tags:
            raise ValueError("the client states no base damage of this attack: it is not based on a weapon")
        if ok[0] == "Weapon 1" and hands.main == UNARMED:
            if len(ok) > 1:
                raise ValueError("which hand hits with an empty main hand and a weapon in the off hand is not traced")
            if "main" in own.get("replaces", ()):
                raise ValueError("the client states no base damage of this attack with an empty main hand")
            if character is None:
                raise ValueError("an attack with an empty hand needs the character's class")
            if changed := EMPTY_HAND & stats:
                raise ValueError(f"what {', '.join(sorted(changed))} gives an empty hand is not modelled")
            return Source("Weapon 1", (("physical", character["unarmed_min"], character["unarmed_max"]),), 1000 * character["unarmed_speed"], self.unarmed_crit)
        if ok[0] == "Weapon 1" and hands.main not in NO_ROW:
            raise ValueError(f"what this attack hits with is not traced with {hands.main} in the main hand")
        if ok[0] == "Weapon 2" and hands.off in SHIELDS:
            raise ValueError("the client states no base damage for this attack with a shield")
        return None

    @staticmethod
    def range(types, level):
        out = []
        for kind, pair in sorted(types.items()):
            low, high = (_at(v, level) for v in pair)
            if high is None:
                raise ValueError(f"the client states no damage range of this attack at level {level}")
            out.append((kind, low or 0, high))
        return tuple(out)

    def _shield(self, own, level, shield, stats):
        """The own range and what the worn shield's rating adds, by type."""
        if shield is None:
            raise ValueError("an attack with a shield needs the defences of the worn shield")
        if NO_PER_RATING in stats:
            raise ValueError(f"{NO_PER_RATING} has no rule for an attack with a shield")
        total = {t: [low, high] for t, low, high in (self.range(own["ranges"]["off"], level) if own.get("ranges") else ())}
        for kind, rating, step, *pair in own.get("per_shield", ()):
            points = sum(int(shield[name]) for name in RATINGS[rating])
            held = total.setdefault(kind, [0, 0])
            for i, value in enumerate(pair):
                held[i] += per_rating(_at(value, level) or 0, points, step)
        if not any(high for _, high in total.values()):
            raise ValueError("deals no damage (the worn shield has none of the rating it hits with)")
        return tuple((t, low, high) for t, (low, high) in sorted(total.items()) if high)
