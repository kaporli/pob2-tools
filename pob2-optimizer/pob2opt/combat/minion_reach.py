"""How many of the minion kinds a stat reaches are scored with it (#330): the coverage status of the minion stats.

A kind is a skill with the client's CreatesMinion type that a player can get (`left_out` names the others). A stat is `modeled` (or `modeled_declared`) when every kind it reaches gets the number the
stat moves, and `partial` with the count while one does not. Everything is computed from the snapshots, so a stat moves up by itself when the
last kind it reaches is scored.

* A stat of a minion's life, defences or recovery needs the kind's survival: its monster is known, or it is one of those the client allows
  and the score reads the own stats of every one of them (`minion_own.refusal`). One monster it refuses leaves the kind unscored. It moves
  the score through the kind's dps while attacked, so without a scored dps the kind is report-only.
* A stat that only reaches kinds whose monster the player chooses is `modeled_declared` at most: Scenario.variety names the monster.
* A reservation stat needs the Spirit cost, which every kind has.
* Every other stat (damage, speed, crit, limit, count, duration, revive, gem level) moves the score through the kind's dps: its monster is known
  and `minion_effects.uses` finds an effect the score reads, one of its own or the command of its own gem. A minion the client gives no
  damage at all is not reached by damage, speed and critical stats.
* The spike of an offering (`combat.offerings`) deals nothing by itself: its life, duration and gem level move the score through its buff.
* An attack speed needs an attack among the effects used, a cast speed a spell, a cooldown an effect with one.
"""
from __future__ import annotations

from . import minion_effects as me
from . import minion_mods as mm
from . import minion_own, minions, offerings

SURVIVAL = frozenset({"life_inc", "life_base", "life_final", "es_from_life", "evasion_inc", "evasion_flat", "reduction", "taken_as_lightning", "taken_final",
                      "regen_pct_minute", "regen_minute", "regen_yours_minute", "regen_yours_second", "recovery_inc", "recoup", "cannot_die",
                      "damage_share", *minion_own.SKILL_STATS.values()})
SPIRIT = frozenset({"reservation_efficiency", "reservation_efficiency_undead"})
HIT_FIELDS = frozenset({"damage_inc", "physical_inc", "crit_chance_inc", "crit_bonus_inc", "attack_speed_inc", "cast_speed_inc", "elemental_gain_chaos",
                        "damage_final", "physical_final", "unholy_might", "passed"})  # need a minion that deals damage
SPIKE = frozenset({"duration_inc", "gem_levels", "offering_effect", "offering_safe"})  # besides the survival
COUNTS = frozenset({"skill_desired_amount_override", "skill_desired_initial_amount"})  # and the limit stats
CHOICE = "Scenario.variety names the monster, which the player chooses"
NAMED = 4  # up to this many missing kinds are named in the reason


def _survival(field):
    return field in SURVIVAL or field.startswith(("resist_", "max_resist_"))


def _stats(skill):
    return set(dict(skill.constants)) | set(skill.implicit) | {k for _, row in skill.level_stats for k, _ in row}


class Reach:
    """data: `catalog.minion_stats.Data`; summons: the ids of the player summon skills (`catalog.minion_links`, `summon`); model: the
    `catalog.minion_model` snapshot; monsters: `catalog.minion_monsters.Monsters`; left_out: skills no player can get (docs/evidence/GEM-LEVELS/reach.json)."""

    def __init__(self, data, summons, model, monsters, left_out=()):
        self.data, self.model, self.monsters = data, model, monsters
        self.kinds = tuple(s for s in (data.skill(i) for i in sorted(summons)) if "CreatesMinion" in s.types and s.id not in left_out)
        self.map = {}
        for parent, targets, types, only in data.stat_map:
            self.map.setdefault(parent, []).append((targets, types, only))

    def possible(self, skill):
        """The monsters the skill's minion can be: the one the client names, else those it allows."""
        return self.monsters.choices(skill) or tuple(v for v in (self.data.variety_of(skill.id),) if v is not None)

    def has_life(self, skill):
        """Whether the survival of every monster the minion can be is scored."""
        found = self.possible(skill)
        return bool(found) and all(v in self.monsters.own and not minion_own.refusal(self.monsters.own[v]) for v in found)

    def _chosen(self, skill):
        """Whether the player chooses the monster, so the score needs it declared. A Dead Ringer's follows from the class."""
        return bool(self.monsters.choices(skill)) and skill.minion_type != "DeadRinger"

    def _uses(self, skill):
        variety = self.data.variety_of(skill.id)
        return None if variety is None else me.uses(self.data, self.model, variety)

    def _read(self, effect):
        return not me.refusal(self.data, self.model, effect)

    def _used(self, skill):
        """The effects whose damage the score reads without a declared command: those the minion uses alone, else its own gem's command."""
        uses = self._uses(skill)
        if uses is None:
            return ()
        if uses.default:
            return uses.alone
        return uses.with_player + tuple(e for e, _ in me.unasked(self.data, self.model, skill.id, self.data.variety_of(skill.id)))

    def has_dps(self, skill):
        return bool(self._used(skill))

    def _each(self, skill):
        """Whether every minion adds dps: a kind that only follows commands does not, a command is used by one of them."""
        uses = self._uses(skill)
        return bool(uses.default or uses.with_player)

    def _own(self, skill):
        """The monster's effects; None when it is unknown or uses effects the tables do not list (the player's gems)."""
        variety = self.data.variety_of(skill.id)
        if variety is None:
            return None
        found = [e for e in self.data.variety(variety).effects if e in self.data.effects]
        return found if found or variety in self.model["effects"]["no_ai"] else None

    def _can(self, skill, field):
        """Whether a stat of the field can reach the kind's minion: an unknown monster may do anything."""
        own = self._own(skill)
        if own is None:
            return True
        attacks = [e for e in own if "Attack" in self.data.effects[e].types]
        if field.startswith("added_") or field == "attack_speed_inc":
            return bool(attacks)
        damage = [e for e in own if me.deals_damage(self.data, self.model, e)]
        if field == "cast_speed_inc":
            return any("Spell" in self.data.effects[e].types and e not in attacks and self.model["timing"].get(e, {}).get("cast_ms") for e in own)
        if field == "cooldown":
            return any(self.model["timing"][e]["cooldown_ms"] for e in own if e in self.model["timing"])
        if field == "command_cdr":
            return bool(self._uses(skill).commands)
        return bool(damage)

    def _moves(self, skill, field):
        """Whether the kind's number moves with a stat of the field."""
        if skill.id in offerings.READ and (_survival(field) or field in SPIKE):
            return True
        if _survival(field):
            return self.has_life(skill) and self.has_dps(skill)
        if field in ("limit", "temporary_limit", "limit_inc"):
            return self.has_dps(skill) and self._each(skill)
        if field == "command_cdr":
            uses = self._uses(skill)
            return uses is not None and any(self._read(e) for e in uses.commands)
        used = self._used(skill)
        if field.startswith("added_") or field == "attack_speed_inc":
            return any(not me.is_spell(self.model, e) for e in used)
        if field == "cast_speed_inc":  # a minion that only heals casts faster too, which no number shows
            return any(me.is_spell(self.model, e) for e in used)
        if field == "cooldown":
            return any(self.model["timing"][e]["cooldown_ms"] for e in used)
        return bool(used)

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
            if mm.both_speeds(stat):
                return self._can(s, "attack_speed_inc") or self._can(s, "cast_speed_inc")
            if field in HIT_FIELDS or field.startswith("added_") or field in ("cooldown", "command_cdr") or field in minions.GAIN or "GainAs" in field:
                return self._can(s, field)
            return True

        kinds = [s for s in self.kinds if reaches(s)]
        scored = kinds if field in SPIRIT else [s for s in kinds if self._moves(s, "" if mm.both_speeds(stat) else field)]
        return tuple(s.id for s in scored), tuple(s.id for s in kinds)

    def reason(self, scored, kinds, survival=False):
        left = [k for k in kinds if k not in scored]
        named = f" ({', '.join(left)})" if len(left) <= NAMED else ""
        if survival:
            report = sum(self.has_life(self.data.skill(k)) for k in left)
            if report == len(left):
                return f"report-only for {report} of {len(kinds)} minion kinds{named}: their damage is not scored"
            return (f"scored for {len(scored)} of {len(kinds)} minion kinds{named}: {report} report-only, {len(left) - report} with a survival "
                    "the score does not read")
        if named:
            return f"scored for {len(scored)} of {len(kinds)} minion kinds (not {', '.join(left)})"
        unknown = sum(self.data.variety_of(k) is None for k in left)
        parts = [f"{unknown} have no known monster"] * bool(unknown) + [f"{len(left) - unknown} no effect the score reads"] * (len(left) > unknown)
        return f"scored for {len(scored)} of {len(kinds)} minion kinds ({', '.join(parts)})"

    def status(self, stat, status="modeled", why=""):
        """(status, reason) of a stat whose model claims `status`: partial while a kind it reaches is not scored."""
        if status not in ("modeled", "modeled_declared"):
            return status, why
        found = self.of(stat)
        if found is None:
            return status, why
        if found[1] and len(found[0]) == len(found[1]):
            choice = self._field(stat)[0] not in SPIRIT and all(self._chosen(self.data.skill(k)) for k in found[1])
            return self._declared(status, why) if choice else (status, why)
        text = self.reason(*found, _survival(self._field(stat)[0])) if found[1] else "no player summon skill makes this kind of minion"
        return "partial", text + (f"; {why}" if why else "")

    @staticmethod
    def _declared(status, why):
        return ("modeled_declared", CHOICE) if status == "modeled" else (status, why)

    def skill_status(self, skill_id, stat, status="modeled", why=""):
        """The same for a stat of one skill: it reaches that skill's own minion only."""
        skill = self.data.skills.get(skill_id)
        if stat in mm.COMMAND_SKILL and skill is not None and status == "modeled_declared":
            return self._command_status(skill_id, why)
        field = mm.SKILL.get(stat, ("",))[0]
        if skill is None or status not in ("modeled", "modeled_declared") or field.startswith("shade"):
            return status, why
        if not {"Minion", "CreatesMinion", "Companion"} & set(skill.types) and "skill_shade_base_maximum_life" in _stats(skill) \
                and stat == "base_skill_effect_duration":
            return "modeled_declared", "the shades of Scenario.shades last this long"
        if "CreatesMinion" not in skill.types:
            return "partial", "read for the skills that make minions; this one has another use for it"
        if stat in COUNTS and self.has_dps(skill) and not self._each(skill):
            return "partial", "read, but the minions of this skill only follow commands, and one of them follows each"
        survival = _survival(field)
        if self.has_dps(skill) and (self.has_life(skill) or not survival):
            return self._declared(status, why) if self._chosen(skill) else (status, why)
        if survival and self.has_life(skill):
            return "partial", "report-only: " + ("the level also sets the damage, which is not scored" if field == "level" else
                                                  "the damage of this skill's minion is not scored")
        unknown = not self.possible(skill) if survival else self.data.variety_of(skill.id) is None
        return "partial", "read, but the minion of this skill has " + (
            "no known monster" if unknown else "a survival the score does not read" if survival else "no effect the score reads")

    def _command_status(self, command_skill, why):
        """The index stat of a command skill selects the effect the score reads, unless that effect is refused."""
        for skill_id in me.summons(self.data, self.model, command_skill):
            variety = self.data.variety_of(skill_id)
            if variety is None:
                continue
            try:
                refused = me.refusal(self.data, self.model, me.command_effect(self.data, self.model, command_skill, variety))
            except ValueError as exc:
                refused = str(exc)
            return ("partial", f"selects the effect, which the score refuses: {refused}") if refused else ("modeled_declared", why)
        return "partial", "selects the effect, but no summon skill with a known monster has this command"
