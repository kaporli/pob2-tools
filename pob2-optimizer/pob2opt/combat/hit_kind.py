"""Whether a hit is a projectile's, a melee hit or an arrow's, by the stat set that deals it (#361). Standard mode. See docs/specs/hit-kind.md.

The client asks the stats of the hit, not the type of the skill (executable, build 27491293, the same in 27615557):

* `is_projectile` (0x2707980): `base_is_projectile`, or `skill_can_fire_arrows` with a Bow in the main hand; never with `is_not_projectile_override`.
  It gates the projectile damage of a hit (0x26be3b0) and the ailment chances of projectiles (0x277dd80).
* `attack_is_melee` (0x2707ab0): an attack with `attack_is_melee_override`, or one with a melee weapon in the main hand that is no projectile and has no
  `attack_is_not_melee_override`. It gates the melee damage of a hit (0x26c2e00), whatever the skill's types. The table of melee weapons holds every martial class but Bow and Crossbow, the shields and the empty hand.
* `skill_projectiles_are_arrows` (0x275d220): `skill_can_fire_arrows` with a Bow in the main hand. It gates the arrow stats of `combat.delivery`. What says
  "with Bow Attacks" or "with Bow Skills" asks the type of the skill (0x278e750).
* The same two flags gate the ailment (0x2801960, 0x277e940, 0x277f730), pin (0x27804a0) and stun (0x27e1e50, 0x27e23f0) stats of projectile and melee hits.

A further stat set takes the stats of the first one that it does not ignore. An effect that is not in the open skills snapshot keeps its types.
"""
from __future__ import annotations

from . import projectile_count

PROJECTILE, ARROWS, NOT_PROJECTILE = "base_is_projectile", "skill_can_fire_arrows", "is_not_projectile_override"
MELEE, NOT_MELEE = "attack_is_melee_override", "attack_is_not_melee_override"
READ = (PROJECTILE, ARROWS, NOT_PROJECTILE, MELEE, NOT_MELEE)
READER = "kind of the hit (standard mode)"
BOW = "Bow"
RANGED = frozenset({BOW, "Crossbow", "Wand", "Staff", "Sceptre", "Focus", "Quiver", "TrapTool"})  # the classes the client's melee table leaves out


def is_projectile(stats, weapon):
    return NOT_PROJECTILE not in stats and (PROJECTILE in stats or fires_arrows(stats, weapon))


def fires_arrows(stats, weapon):
    return ARROWS in stats and weapon == BOW


def is_melee(stats, weapon, attack):
    """weapon: the item class in the main hand, None for an empty one."""
    if not attack:
        return False
    return MELEE in stats or (weapon not in RANGED and NOT_MELEE not in stats and not is_projectile(stats, weapon))


def dual(classes):
    """Whether the weapon classes worn in the two hands are dual wielding: a martial weapon in each."""
    return len(classes) == 2 and not RANGED & set(classes)


def tags(types, stats, weapon):
    """The skill's types with Projectile and Melee as the client sees this hit. stats: the stat ids of the stat set, None for an unknown
    effect."""
    if stats is None:
        return frozenset(types)
    add = {k for k, on in (("Projectile", is_projectile(stats, weapon)), ("Melee", is_melee(stats, weapon, "Attack" in types))) if on}
    return frozenset(types) - {"Projectile", "Melee"} | add


def mode(types, hit, radius):
    """How a use reaches its targets when the caller declares nothing: "contact" for a projectile skill, "area" for any other, and for the blast of a
    projectile skill whose stat set is no projectile. types: of the skill; hit: `tags`; radius: whether the stat set has an area."""
    return "contact" if "Projectile" in types and ("Projectile" in hit or not radius) else "area"


DECLARED = READER + "; changes the score of a declared layout (`score_delivery`) when a build adds a projectile or a target to pierce"
# read, with a part of the rule left out
OPEN = {projectile_count.REPEATS: projectile_count.LEFT_OUT, projectile_count.DOUBLE: projectile_count.TOO_FAST}
# Areas whose client text is a cone in front of the character. Its length is the radius stat; no data read so far gives its angle.
CONES = {("FallingThunderPlayer", 1)}
CONE = "the client hits a cone in front of the character, here a circle of its length around the aim: the number can be too high"


def notes(skill, part, mode):
    """What an area use of the stat set assumes about its shape, for `not_modelled`."""
    return (CONE,) if mode == "area" and (skill, part) in CONES else ()


def claims(proof):
    """{effect id: {stat: (status, reader, reason)}} of the stats of `scripts/check_hit_kind.py`, from its recorded run: modeled where a passive that raises
    projectile or melee damage shows it in the score itself, declared where only a layout does."""
    out = {}
    for stat, skills in proof.items():
        for skill, (_, probe, *_) in skills.items():
            row = ("partial", READER, OPEN[stat]) if stat in OPEN else ("modeled" if probe.endswith(" damage") else "modeled_declared",
                                                                         READER if probe.endswith(" damage") else DECLARED, "")
            out.setdefault(skill, {})[stat] = row
    return out
