"""Weapon bases and skills the hit takes only when asked (#391, opt-in, rule suffix `+open`). See docs/specs/open-skills.md.

A base is opened when each of its implicit stats is read, or does not change the hits of a use. Three kinds of stat are skipped:
those the default hit skips too (`implicits._NEUTRAL`, no row, as by default), those of `BASE_STATS` (a `refused` row of the score, which
counts as unread) and the hidden damage stats of the base, which the hit reads. A stat that changes a hit or adds hits and is not read
keeps the base refused, such as the ancestral boost of Strikes and the repeated Final Strike. What the hit does not read of the skill
itself is listed in `Score.gaps`.
"""
from __future__ import annotations

from ..catalog import implicits, no_damage
from ..catalog.damage_levels import _STAT
from ..catalog.skill_conversions import AREA_STAT, STAT_MAP

SUFFIX = "+open"
LUCKY = {"physical_damage_is_lucky": "physical"}  # its text covers all physical hit damage, not the weapon's alone
# Implicit stats of spear and one-handed sword bases that leave the hits as they are: {stat: what is left out}.
BASE_STATS = {
    "base_damage_%_deflected": "defence: damage prevented when you deflect",
    "leech_%_blood_loss_of_target_on_kill": "recovery on a killing blow",
    "base_item_found_rarity_+%": "item rarity",
    "local_readied_stance_movement_speed_penalty_+%_final": "movement speed while readied",
}
# Basic attacks for a weapon with something in the other hand. The client tables ask for the one weapon class only: they do not say what the
# other hand must hold, nor which hand hits.
UNSETTLED = frozenset({"MeleeSpearOffHandPlayer", "MeleeSwordShieldPlayer"})
READ = frozenset(_STAT) | frozenset(STAT_MAP) | {AREA_STAT, no_damage.FLAG}


class Open:
    """The loaded `catalog.open_skills` snapshot as the hit and the scorer use it."""

    def __init__(self, snapshot):
        self.display = frozenset(snapshot["display_only"])
        self.neutral = frozenset(BASE_STATS) | frozenset(LUCKY)
        self.rolls = snapshot["lucky_rolls"]
        self.skills = snapshot["skills"]

    @staticmethod
    def _stats(worn, mods):
        return sorted({(w["base_id"], x["stat_id"]) for w in worn for row in w["implicit_rows"] for x in mods[row]["stats"]})

    def lucky(self, worn, mods):
        """{damage type: rolls} of the worn weapons. The stat is not local: it holds for spells and for the other hand too."""
        return {LUCKY[s]: self.rolls for _, s in self._stats(worn, mods) if s in LUCKY}

    def base_rows(self, worn, mods):
        """(applied rows, refused rows) of the worn weapon bases. The hidden base damage stats belong to the attack of their own
        weapon, which reads them: they are no rows."""
        applied, refused = [], []
        for base, stat in self._stats(worn, mods):
            source = "base:" + base
            if stat in LUCKY:
                applied.append((source, stat, "FLAG", 1))
            elif stat not in implicits._CONVERSIONS and stat not in implicits._ADDED and stat not in implicits._NEUTRAL:
                refused.append((source, stat, BASE_STATS.get(stat, "a base stat the hit does not read")))
        return applied, refused

    def stats(self, skill, part):
        """The stat ids that hold for one stat set of the skill: the primary set's without the ignored ones, and the set's own."""
        sets = self.skills.get(skill) or ()
        if not 1 <= part <= len(sets):
            return frozenset()
        own = sets[part - 1]
        return frozenset(own[1]) | (frozenset(sets[0][1]) - frozenset(own[2]))

    @staticmethod
    def check(skill):
        if skill in UNSETTLED:
            raise ValueError("the client tables do not say which weapons this attack needs and hits with")

    def gaps(self, skill, part):
        """The skill's own stats the hit does not read, for the scored stat set."""
        sets = self.skills.get(skill)
        if not sets or not 1 <= part <= len(sets):
            return {"skill": skill, "part": part, "set": None, "unread": [], "note": "no such stat set in the snapshot"}
        return {"skill": skill, "part": part, "set": sets[part - 1][0], "unread": sorted(self.stats(skill, part) - READ)}
