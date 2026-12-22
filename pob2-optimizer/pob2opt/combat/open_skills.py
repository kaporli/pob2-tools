"""Weapon bases and skills the hit takes only when asked (#391, opt-in, rule suffix `+open`). See docs/specs/open-skills.md.

A base is opened when each of its implicit stats is read, or is known not to change the damage of one hit. Every stat that is
skipped is listed in the score's `refused` rows, and counts as unread there. What the hit does not read of the skill itself is
listed in `Score.gaps`. A stat that changes the hit and is not read keeps the base refused.
"""
from __future__ import annotations

from ..catalog import implicits
from ..catalog.damage_levels import _STAT
from ..catalog.skill_conversions import AREA_STAT, STAT_MAP

SUFFIX = "+open"
LUCKY = {"physical_damage_is_lucky": "physical"}  # its text covers all physical hit damage, not the weapon's alone
# Implicit stats of spear and one-handed sword bases that leave the damage of one hit as it is: {stat: what is left out}.
BASE_STATS = {
    "base_damage_%_deflected": "defence: damage prevented when you deflect",
    "leech_%_blood_loss_of_target_on_kill": "recovery on a killing blow",
    "repeat_last_step_of_combo_attack": "the Final Strike can be done twice: the order of the steps, not the hit of one step",
    "local_weapon_implicit_strikes_are_ancestral_boosted_once_every_x_ms":
        "a boosted Strike is echoed by two ancestral spirits: extra hits, so the score of a Strike is too low",
    "base_item_found_rarity_+%": "item rarity",
    "local_readied_stance_movement_speed_penalty_+%_final": "movement speed while readied",
}
NO_DAMAGE = "base_deal_no_damage"  # client: deal_no_damage, 0x2703bc0
ALWAYS_HIT = frozenset({"global_always_hit", "base_skill_cannot_be_avoided_by_dodge_roll_or_evaded_or_blocked"})  # 0x275ce60: hit chance 100
READ = frozenset(_STAT) | frozenset(STAT_MAP) | {AREA_STAT, NO_DAMAGE} | ALWAYS_HIT


def partial_claims():
    """{stat id: (reader, reason)} of the skill stats read for the coverage map. They count only for a stat set the hit scores."""
    return {s: ("combat.open_skills", "read as a hit chance of 100, only for a stat set the hit model scores") for s in sorted(ALWAYS_HIT)}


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
            elif stat not in implicits._CONVERSIONS and stat not in implicits._ADDED:
                refused.append((source, stat, BASE_STATS.get(stat, "a base stat the hit does not read")))
        return applied, refused

    def stats(self, skill, part):
        """The stat ids that hold for one stat set of the skill: the primary set's without the ignored ones, and the set's own."""
        sets = self.skills.get(skill) or ()
        if not 1 <= part <= len(sets):
            return frozenset()
        own = sets[part - 1]
        return frozenset(own[1]) | (frozenset(sets[0][1]) - frozenset(own[2]))

    def always_hits(self, skill, part):
        return bool(self.stats(skill, part) & ALWAYS_HIT)

    def check(self, skill, part):
        """Refuse a stat set the client says deals no damage (the default takes the weapon damage of such a set)."""
        if NO_DAMAGE in self.stats(skill, part):
            raise ValueError("the stat set deals no damage")

    def gaps(self, skill, part):
        """The skill's own stats the hit does not read, for the scored stat set."""
        sets = self.skills.get(skill)
        if not sets or not 1 <= part <= len(sets):
            return {"skill": skill, "part": part, "set": None, "unread": [], "note": "no such stat set in the snapshot"}
        return {"skill": skill, "part": part, "set": sets[part - 1][0], "unread": sorted(self.stats(skill, part) - READ)}
