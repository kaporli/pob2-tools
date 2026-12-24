"""Which action of a monster sets off an effect that the monster does not use itself (#330). Part of the `catalog.minion_skills` snapshot.

Many monster skills are two rows of GrantedEffects: an action without damage (a projectile, an animation) and the effect that deals it (the impact). The
second has no animation and no cooldown. The client's data ties them in these ways, the first that holds is taken (`LINKS`):

* id: the action carries `generic_skill_trigger_skills_with_id` with the number of the effect's `generic_skill_trigger_id`.
* row: the action is a geometry trigger, and its GeometryTrigger row names the effect.
* projectile: the effect counts as a projectile, and the monster has one projectile action that deals no damage itself (or several with the same times).
* only: no action of the monster deals damage itself, and those without a cooldown take the same time. So whichever it uses, one of its effects goes off as
  often. Where some of the actions have the client's Hit type, only they and the effects with that type count. With more than one action the effects have to
  be the same hit; an effect that covers the ground is then left out, as any of the actions can leave it.

The first two are the client's own statement. The last two are read from what the monster has, so the score names them. Which effect belongs to which action
is on the server: no function reads the trigger ids. An action that deals damage itself is never tied: its hit and the effect's can be the same one.
"""
from __future__ import annotations

LINKS = ("id", "row", "projectile", "only")
TABLE = ("GeometryTrigger", ("_col0", "GrantedEffect"))
SETS_OFF, SET_OFF = "generic_skill_trigger_skills_with_id", "generic_skill_trigger_id"
PROJECTILE, COMMAND, HIT = "base_is_projectile", "is_commandable_skill", "Hit"
ANIMATION = "action_attack_or_cast_time_uses_animation_length"
TRIGGER, GROUND, CAST_TIMED = "geometry_trigger", "monster_cast_ground_effect", "cast_time_overrides_attack_duration"
# Attack skills the client builds others from: without an animation of its own such a row is set off by another. The rest (a swing, a charge) is used as it is.
BLOCKS = frozenset({"geometry_attack", "effect_driven_attack", "monster_projectile_weapon"})
CHARGES = frozenset({"melee", "table_charge", "shield_charge", "drive_by_charge"})


class Rows:
    """The raw effects by their GrantedEffects row."""

    def __init__(self, t, stats, timing):
        """timing: {effect row: its first GrantedEffectsPerLevel row}."""
        self.t, self.stats, self.timing, self._seen, self._levels = t, stats, timing, {}, {}
        self.names = {r["_col0"]: r["GrantedEffect"] for r in t["GeometryTrigger"]}

    def of(self, e):
        """(kind, implicit stats, constants, skill types)."""
        if e not in self._seen:
            g = self.t["GrantedEffects"][e]
            s, a = self.t["GrantedEffectStatSets"][g["StatSet"]], g["ActiveSkill"]
            skill = None if a is None else self.t["ActiveSkills"][a]
            self._seen[e] = ("" if a is None else skill["Id"], {self.stats[i] for i in s["ImplicitStats"]},
                             {self.stats[i]: v for i, v in zip(s["ConstantStats"], s["ConstantStatsValues"])},
                             set() if a is None else {self.t["ActiveSkillType"][x]["Id"] for x in skill["ActiveSkillTypes"]})
        return self._seen[e]

    def animated(self, e):
        """Whether the monster can use the effect itself: it has an animation, or it is a swing or a charge."""
        return self.t["GrantedEffects"][e]["Animation"] is not None or self.of(e)[0] in CHARGES

    def cooldown(self, e):
        return self.timing[e]["Cooldown"] if e in self.timing else 0

    def named(self, e):
        """The effect a geometry trigger names, None for any other."""
        return self.names.get(self.t["GrantedEffects"][e]["SkillID"]) if self.of(e)[0] == TRIGGER else None

    def damage(self, e):
        """What the damage of an effect is made of: its values at every level, constants and marks."""
        if not self._levels:
            for r in self.t["GrantedEffectStatSetsPerLevel"]:
                self._levels.setdefault(r["StatSet"], []).append((r["ActorLevel"], r["SpellCritChance"], r["BaseMultiplier"], *map(tuple, (r["FloatStats"], r["FloatStatsValues"]))))
        n = self.t["GrantedEffects"][e]["StatSet"]
        s, (kind, implicit, constants, _) = self.t["GrantedEffectStatSets"][n], self.of(e)
        return (kind, frozenset(implicit), frozenset(constants.items()), s["BaseEffectiveness"], s["IncrementalEffectiveness"], s["DamageIncrementalEffectiveness"],
                tuple(self._levels.get(n, ())))

    def time(self, e):
        """What one use takes: the animation it plays, its cast time, or the monster's attack time."""
        g, (_, implicit, _, types) = self.t["GrantedEffects"][e], self.of(e)
        if "Spell" not in types and CAST_TIMED not in implicit:
            return "attack"
        return ("animation", g["Animation"]) if ANIMATION in implicit else ("cast", g["CastTime"])


def ties(rows, listed, damaging, skip=()):
    """[(effect, action, link)] of a monster's effects. listed: its GrantedEffects rows in order; damaging: the rows that deal damage; skip: effects that go off
    as the monster dies."""
    listed = [e for e in listed if COMMAND not in rows.of(e)[1]]
    parts = [e for e in listed if e in damaging and e not in skip and not rows.animated(e) and not rows.cooldown(e)]
    uses = [e for e in listed if rows.animated(e)]
    alone = not uses  # nothing has an animation: what sets others off is what the monster does
    own = lambda e: rows.animated(e) or alone  # noqa: E731
    found, taken = {}, set()
    number = {e: rows.of(e)[2].get(SET_OFF) for e in listed}
    for e in listed:
        n, name = rows.of(e)[2].get(SETS_OFF), rows.named(e)
        hits = [(p, "id") for p in listed if n is not None and number[p] == n and p != e] + [(p, "row") for p in listed if p == name]
        if hits:
            taken.add(e)
        for p, link in hits:
            if p in parts and own(e) and e not in damaging and (p not in found or LINKS.index(link) < LINKS.index(found[p][1])):
                found[p] = (e, link)
    named = {p for e in listed for n in [rows.of(e)[2].get(SETS_OFF)] for p in listed if p != e and (n is not None and number[p] == n or p == rows.named(e))}
    left = [p for p in parts if p not in named]
    flying = [e for e in listed if PROJECTILE in rows.of(e)[1] and e not in damaging and e not in taken and e not in named]
    if flying and len({(rows.time(e), rows.cooldown(e)) for e in flying}) == 1:
        found.update({p: (flying[0], "projectile") for p in left if PROJECTILE in rows.of(p)[1]})
    usable = [e for e in listed if rows.animated(e) or e in flying or alone and rows.of(e)[0] == TRIGGER]
    if usable and not any(e in damaging for e in usable):
        single = len(usable) == 1
        hitting = [e for e in usable if HIT in rows.of(e)[3]]
        if hitting:
            usable, left = hitting, [p for p in left if HIT in rows.of(p)[3] and (single or not rows.of(p)[0].startswith(GROUND))]
        ready = [e for e in usable if not rows.cooldown(e)] or usable
        same = single or len({rows.damage(p) for p in left}) == 1
        if same and len({rows.time(e) for e in ready}) == 1 and (rows.cooldown(ready[0]) == 0 or len(ready) == 1):
            found.update({p: (ready[0], "only") for p in left if p not in found})
    return [(p, *found[p]) for p in parts if p in found]
