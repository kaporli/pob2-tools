"""How many of the minion kinds a stat reaches are scored with it (#330): the coverage status of the minion stats.

A kind is a player summon skill that makes a minion. A stat is `modeled` (or `modeled_declared`) when every kind it reaches gets the number the
stat moves, and `partial` with the count while one does not. Everything is computed from the snapshots, so a stat moves up by itself when the
last kind it reaches is scored.

* A stat of a minion's life, defences or recovery needs the kind's survival: its monster is known.
* A reservation stat needs the Spirit cost, which every kind has.
* Every other stat (damage, speed, crit, limit, count, duration, revive, gem level) moves the score through the kind's dps: its monster is known
  and has a weapon attack the score reads.
"""
from __future__ import annotations

from . import minion_mods as mm
from . import minions

SURVIVAL = frozenset({"life_inc", "life_base", "life_final", "es_from_life", "evasion_inc", "evasion_flat", "reduction", "taken_as_lightning", "taken_final",
                      "regen_pct_minute", "regen_minute", "regen_yours_minute", "regen_yours_second", "recovery_inc", "recoup", "cannot_die",
                      "damage_share"})
SPIRIT = frozenset({"reservation_efficiency", "reservation_efficiency_undead"})
COMMAND = "scored for commands that are weapon attacks; a command that casts or has its own base damage is refused"
NAMED = 4  # up to this many missing kinds are named in the reason


def _survival(field):
    return field in SURVIVAL or field.startswith(("resist_", "max_resist_"))


def _stats(skill):
    return set(dict(skill.constants)) | set(skill.implicit) | {k for _, row in skill.level_stats for k, _ in row}


class Reach:
    """data: `catalog.minion_stats.Data`; summons: the ids of the player summon skills (`catalog.minion_links`, `summon`)."""

    def __init__(self, data, summons):
        self.data = data
        self.kinds = tuple(s for s in (data.skill(i) for i in sorted(summons)) if {"Minion", "CreatesMinion", "Companion"} & set(s.types))
        self.map = {}
        for parent, targets, types, only in data.stat_map:
            self.map.setdefault(parent, []).append((targets, types, only))

    def has_life(self, skill):
        return self.data.variety_of(skill.id) is not None

    def has_dps(self, skill):
        variety = self.data.variety_of(skill.id)
        return variety is not None and minions.attack_effect(self.data, variety) is not None

    def _attacks(self, skill):
        """Whether an attack stat reaches the kind: an unknown monster may attack; one whose effects all cast does not."""
        variety = self.data.variety_of(skill.id)
        return variety is None or any("Attack" in self.data.effects[e].types for e in self.data.variety(variety).effects)

    def _field(self, stat):
        """(field, scope) of a stat of the minion models; None for one that is not about minion kinds (the player's own, shades)."""
        if stat in mm.READS:
            r = mm.READS[stat]
            return None if r.scope == "shade" else (r.field, r.scope)
        if stat in mm.PASSED:
            return "passed", "map"
        if stat in minions.FIELDS:
            field, scope = minions.FIELDS[stat]
            return field, "any" if scope == "text" else scope if scope in ("skill", "companion") else "map"
        if any(limit and stat in (limit, "base_" + limit) for limit, _ in self.data.minion_types.values()):
            return "limit", "limit"
        return None

    def of(self, stat):
        """(scored kinds, kinds the stat reaches), or None for a stat that is not about minion kinds."""
        found = self._field(stat)
        if found is None:
            return None
        field, scope = found

        def reaches(s):
            has = _stats(s)
            if scope == "limit":
                named = self.data.minion_types.get(s.minion_type, (None,))[0]
                return bool({stat, "base_" + stat, stat.removeprefix("base_")} & (has | {named}))
            if scope == "skill":
                if minions.SKILL_SCOPE[field] not in s.types:
                    return False
            elif not mm._applies(scope, stat, self.data, self.map, s.minion_type, s):
                return False
            if field == "revive_speed":
                return "is_resummoning_minion" in has
            if field == "duration_inc":
                return "base_skill_effect_duration" in has
            if field == "temporary_limit":
                return any(k in has or "base_" + k in has for k in mm.TEMPORARY_LIMITS)
            if field.startswith("added_") or (field == "attack_speed_inc" and "cast_speed" not in stat):
                return self._attacks(s)
            return True

        kinds = [s for s in self.kinds if reaches(s)]
        scored = kinds if field in SPIRIT else [s for s in kinds if (self.has_life(s) if _survival(field) else self.has_dps(s))]
        return tuple(s.id for s in scored), tuple(s.id for s in kinds)

    def reason(self, scored, kinds):
        left = [k for k in kinds if k not in scored]
        if len(left) <= NAMED:
            return f"scored for {len(scored)} of {len(kinds)} minion kinds (not {', '.join(left)})"
        unknown = sum(self.data.variety_of(k) is None for k in left)
        parts = [f"{unknown} have no known monster"] * bool(unknown) + [f"{len(left) - unknown} no weapon attack the score reads"] * (len(left) > unknown)
        return f"scored for {len(scored)} of {len(kinds)} minion kinds ({', '.join(parts)})"

    def status(self, stat, status="modeled", why=""):
        """(status, reason) of a stat whose model claims `status`: partial while a kind it reaches is not scored."""
        if status not in ("modeled", "modeled_declared"):
            return status, why
        if mm.READS.get(stat, mm.Read("")).field == "command_cdr":
            return "partial", COMMAND
        found = self.of(stat)
        if found is None or found[1] and len(found[0]) == len(found[1]):
            return status, why
        text = self.reason(*found) if found[1] else "no player summon skill makes this kind of minion"
        return "partial", text + (f"; {why}" if why else "")

    def skill_status(self, skill_id, stat, status="modeled", why=""):
        """The same for a stat of one skill: it reaches that skill's own minion only."""
        skill = self.data.skills.get(skill_id)
        field = mm.SKILL.get(stat, ("",))[0]
        if skill is None or status not in ("modeled", "modeled_declared") or field.startswith("shade"):
            return status, why
        if not {"Minion", "CreatesMinion", "Companion"} & set(skill.types) and "skill_shade_base_maximum_life" in _stats(skill) \
                and stat == "base_skill_effect_duration":
            return "modeled_declared", "the shades of Scenario.shades last this long"
        if self.has_life(skill) if _survival(field) else self.has_dps(skill):
            return status, why
        return "partial", "read, but the minion of this skill has " + ("no weapon attack the score reads" if self.has_life(skill) else "no known monster")
