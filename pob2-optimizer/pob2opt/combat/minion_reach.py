"""How many of the minion kinds a stat reaches are scored with it (#330): the coverage status of the minion stats.

A kind is a skill with the client's CreatesMinion type that a player can get (`left_out` names the others). A stat is `modeled` (or `modeled_declared`) when every kind it reaches gets the number the
stat moves, and `partial` with the count while one does not. Everything is computed from the snapshots, so a stat moves up by itself when the
last kind it reaches is scored.

* A stat of a minion's life, defences or recovery needs the kind's survival: its monster is known, or it is one of those the client allows
  and the score reads the own stats of every one of them (`minion_own.refusal`). One monster it refuses leaves the kind unscored. It moves
  the score through the kind's dps while attacked, so without a scored dps the kind is report-only. It does not reach a kind whose minions take no damage in the client.
* A reservation stat reaches the kinds whose skill reserves Spirit; the score has the cost of each.
* Every other stat (damage, speed, crit, limit, count, duration, revive, gem level) moves the score through the kind's dps: its monster is known
  and `minion_effects.uses` finds an effect the score reads, one of its own or a command. A minion the client gives no
  damage at all is not reached by damage, speed and critical stats.
* A kind whose monster the player chooses counts when every monster of it does: one that deals no damage is fine; one with a damaging effect of the stat's sort that
  the score does not read (`minion_effects.left_out`), or a spell, for which the minion damage factor is not proven, is not, and one without any scored damage counts for no stat.
  The reason says for how many monsters it is scored and why not for the others.
* A kind that uses the player's gems follows the rule of the totems (docs/specs/deployables.md): one scored gem for damage, every gem of the sort for speed and cooldowns. The
  reason names how many gems the hit model scores.
* A stat that only reaches kinds whose monster, gems or command are declared is `modeled_declared` at most.
* The spike of an offering (`combat.offerings`): its life, duration and gem level move the score through its buff, and damage stats through the explosion of Bone Offering.
* Clerics (`evaluation.cleric_score`) deal no damage: their life, cast speed, cooldown, count and revive speed move the score through the minions they heal and revive.
* A kind the stat reaches in the client but whose number no value a build can have changes is neither scored nor missing (`Reach.held`, with the reason): it is left out of both counts.
* An attack speed needs an attack among the effects used, a cast speed a spell, a cooldown an effect with one.
"""
from __future__ import annotations

from collections import Counter

from ..catalog.minion_skills import USERS
from . import minion_effects as me
from . import minion_mods as mm
from . import minion_kinds, minion_own, minions, offerings

SURVIVAL = frozenset({"life_inc", "life_base", "life_final", "es_from_life", "evasion_inc", "evasion_flat", "reduction", "taken_as_lightning", "taken_final",
                      "regen_pct_minute", "regen_minute", "regen_yours_minute", "regen_yours_second", "recovery_inc", "recoup", "cannot_die",
                      "damage_share", *minion_own.SKILL_STATS.values()})
SPIRIT = frozenset({"reservation_efficiency", "reservation_efficiency_undead"})
HIT_FIELDS = frozenset({"damage_inc", "physical_inc", "crit_chance_inc", "crit_bonus_inc", "attack_speed_inc", "cast_speed_inc", "elemental_gain_chaos",
                        "damage_final", "physical_final", "unholy_might", "passed"})  # need a minion that deals damage
SPIKE = frozenset({"duration_inc", "gem_levels", "offering_effect", "offering_safe"})  # besides the survival
BUILDUP = frozenset({"minion_hit_damage_stun_multiplier_+%", "minion_hit_damage_immobilisation_multiplier_+%"})  # the explosion of Bone Offering slows nobody in the score
ACTING = frozenset({"onslaught", "puppet_max", "puppet_effect"})  # the speed of whatever the minion does
COUNTS = frozenset({"skill_desired_amount_override", "skill_desired_initial_amount"})  # and the limit stats
CLERICS = "SummonSkeletalClericsPlayer"
CHOICE = "Scenario.variety names the monster, which the player chooses"
GEMS = "Scenario.sockets names the gems of the minion, which the player chooses"
FLOCK = "Scenario.counts names the ravens in the flock"
FACTOR = "a spell, and whether the game scales it as a minion's is not proven"
CAST = "an attack that a spell sets off: attack speed does not change it"
TIED = "an effect whose action the client does not state"
ASKED = "nothing in the client says how often its effect goes off: Scenario.counts does"
DYING = "it deals damage only as it dies, once a life"
ASSUMED = frozenset({FACTOR, TIED, ASKED, DYING})  # reasons of an effect that has a number, which rests on an assumption or a declared rate
COOLDOWN = "an effect with a cooldown is used when it adds dps"
COMMAND = "Scenario.commands names the command the minion follows"
CORPSES = "Scenario.counts names the corpses the beetles come from"
NOUN = {"attack": "the attacks", "spell": "the spells", "skill": "the attacks and spells", "physical": "the physical damage", "poison": "the physical and chaos damage", "cooldown": "the cooldowns"}
# Why no value a build can have changes a kind's number (`Reach.held`); scripts/check_minion_moves.py checks that none does.
WAITS = "its commands wait for their cooldown, not for their use time"
SPENT = "its minions go after their casts, before their duration ends"
ALWAYS = "every hit of it poisons already"
NAMED = 4  # up to this many missing kinds are named in the reason


def _survival(field):
    return field in SURVIVAL or field.startswith(("resist_", "max_resist_"))


def _stats(skill):
    return set(dict(skill.constants)) | set(skill.implicit) | {k for _, row in skill.level_stats for k, _ in row}


class Reach:
    """data: `catalog.minion_stats.Data`; summons: the ids of the player summon skills (`catalog.minion_links`, `summon`); model: the
    `catalog.minion_model` snapshot; monsters: `catalog.minion_monsters.Monsters`; left_out: skills no player can get (docs/evidence/GEM-LEVELS/reach.json)."""

    def __init__(self, data, summons, model, monsters, left_out, skills, survey):
        """skills: `catalog.minion_skills.Skills`; survey: the record of scripts/minion_kinds_survey.py, for the gems a minion takes and those the score reads."""
        self.monsters, self.survey, self.skills, self._cache = monsters, survey, skills, {}
        self.data, self.model = skills.extend(monsters.extend(data), model)
        self.natives = data
        self.kinds = tuple(s for s in (data.skill(i) for i in sorted(summons)) if "CreatesMinion" in s.types and s.id not in left_out)
        self.map = {}
        for parent, targets, types, only in data.stat_map:
            self.map.setdefault(parent, []).append((targets, types, only))

    def possible(self, skill):
        """The monsters the skill's minion can be: the one the client names, else those it allows."""
        return self.monsters.choices(skill) or tuple(v for v in (self.natives.variety_of(skill.id),) if v is not None)

    def has_life(self, skill):
        """Whether the survival of every monster the minion can be is scored."""
        found = self.possible(skill)
        return bool(found) and all(v in self.monsters.own and not minion_own.refusal(self.monsters.own[v]) for v in found)

    def undamageable(self, skill):
        """Whether the client lets no hit damage the kind's minions: the summon skill's type or a stat of every monster it can be."""
        found = self.possible(skill)
        return minions.UNDAMAGEABLE in skill.types or bool(found) and all(dict(self.monsters.own.get(v, ())).get("base_cannot_be_damaged") for v in found)

    def _needs(self, skill):
        """What the score of the kind needs declared, "" for none. A Dead Ringer's monster follows from the class."""
        if skill.id in USERS:
            return GEMS
        if self.monsters.choices(skill):
            return CHOICE
        if minion_kinds.KELARI in _stats(skill):
            return CORPSES
        if minion_kinds.FLOCK in _stats(skill):
            return FLOCK
        return COMMAND if self.has_dps(skill) and not self._profile(skill)[2] else ""

    def _monster(self, variety, skill):
        """(what a stat can reach, what the score reads, whether every minion does it without a declared command) of one monster: "damage", "attack", "spell",
        "physical", "poison" (physical or chaos damage), "cooldown", "command" (one with a cooldown)."""
        data, model = self.data, self.model
        used = me.uses(data, model, variety)
        commands = used.commands if self._commands(skill) else ()
        idle = variety in model["effects"]["no_ai"]  # it does what a command or the player's skill sets off, nothing else
        own = [e for e in data.variety(variety).effects if e in data.effects and (e in commands if me.COMMANDABLE in data.effects[e].implicit else not idle or e in used.with_player)]
        attacks = [e for e in own if "Attack" in data.effects[e].types]
        timing = lambda e, k: model["timing"].get(e, {}).get(k)  # noqa: E731
        spells = [e for e in own if "Spell" in data.effects[e].types and e not in attacks and timing(e, "cast_ms") and e not in me.GOES_OFF]
        can = {"damage": any(me.deals_damage(data, model, e) for e in own), "attack": attacks, "spell": spells, "skill": attacks or spells, "cooldown": any(timing(e, "cooldown_ms") for e in own),
               "command": [e for e in commands if timing(e, "cooldown_ms")], **self._damage(own, variety, skill)}
        alone = used.alone + (() if used.default else tuple(e for e, _ in me.unasked(data, model, skill.id, variety)))
        read = alone or tuple(e for e in self._commanded(skill, variety))
        got = {"damage": read, "attack": [e for e in read if not me.is_spell(model, e) and e not in me.AREA], "spell": [e for e in read if me.is_spell(model, e) and e not in me.GOES_OFF],
               "skill": [e for e in read if e not in me.GOES_OFF | me.AREA],
               "cooldown": any(timing(e, "cooldown_ms") for e in read), "command": any(timing(e, "cooldown_ms") and not me.refusal(data, model, e, variety) for e in commands), **self._damage(read, variety, skill)}
        return frozenset(k for k, v in can.items() if v), frozenset(k for k, v in got.items() if v), bool(alone)

    def _damage(self, effects, variety, skill):
        """{"physical", "poison": whether one of the effects deals such damage after the conversions of the skill, the monster and the effect}."""
        data, model, kinds = self.data, self.model, set()
        for e in effects:
            if not me.deals_damage(data, model, e):
                continue
            rows = (*data.effects[e].constants, *(x for x in data.variety(variety).mods if isinstance(x[1], int)))
            if me.is_spell(model, e):
                base = {t for r in model["effects"]["spells"][e]["rows"] for t in r["damage"]}
            elif "Attack" in data.effects[e].types:
                base = {"physical"}
            else:
                base = {t for t in mm.TYPES for st in data.effects[e].level_stats if f"_{t}_damage" in st}
            away = sum(v for st, v in rows if "physical_damage_%_to_convert_to_" in st) + sum(v for f, v in minions.skill_conversions(data, skill.id) if "PhysicalDamageConvertTo" in f)
            kinds |= base - ({"physical"} if away >= 100 else set())
        return {"physical": "physical" in kinds, "poison": bool(kinds & {"physical", "chaos"})}

    def _commands(self, skill):
        """The command skills of the kind's minions."""
        return [k for k, s in self.data.skills.items() if "CommandsMinions" in s.types and skill.id in me.summons(self.data, self.model, k)]

    def _commanded(self, skill, variety):
        """The effects the score reads when a command skill of the minion's kind is declared."""
        for name in self._commands(skill):
            try:
                effect = me.command_effect(self.data, self.model, name, variety)
            except ValueError:
                continue
            if not me.refusal(self.data, self.model, effect, variety):
                yield effect

    def _profile(self, skill):
        """`_monster` of a kind: what a stat can reach and what of it the score reads for every monster or gem it can be."""
        if skill.id not in self._cache:
            self._cache[skill.id] = self._make(skill)
        return self._cache[skill.id]

    def _make(self, skill):
        if skill.id == CLERICS:
            return frozenset({"spell", "skill", "cooldown"}), frozenset({"spell", "skill", "cooldown"}), True
        if skill.id in offerings.READ:
            found = frozenset({"damage", "physical", "poison"} if skill.id == offerings.BONE else ())
            return found, found, True
        if skill.id in USERS:
            kinds = self.survey["gems"].get(skill.id, {"kinds": {}})["kinds"]
            full = {k for k, x in kinds.items() if x["admitted"] == x["scored"]}
            return (frozenset({"damage", "skill", "physical", "poison", "cooldown", *(kinds or ("attack", "spell"))}),
                    frozenset(({"damage", "skill", "physical", "poison"} if any(x["scored"] for x in kinds.values()) else set()) | full | ({"cooldown"} if kinds and full == set(kinds) else set())), True)
        found = {v: self._monster(v, skill) for v in self.possible(skill)}
        if not found:
            return frozenset({"damage", "attack", "spell", "skill", "physical", "poison", "cooldown", "command"}), frozenset(), True
        if not self.monsters.choices(skill):
            return next(iter(found.values()))
        can = frozenset().union(*(self.sorts(skill, v) for v in found))
        return can, frozenset(k for k in can if self.monsters_scored(skill, k)[0] == self.monsters_scored(skill, k)[1]), True

    def sorts(self, skill, variety):
        """{sort: {damaging effect of a monster the player can choose: why the score does not cover it, "" when it does}}."""
        key = skill.id, variety
        if key not in self._cache:
            data, model, out = self.data, self.model, {}
            missing = dict(x.split(": ", 1) for x in me.left_out(data, model, variety))
            used = me.uses(data, model, variety)
            own = used.with_player if variety in model["effects"]["no_ai"] else [
                e for e in data.variety(variety).effects if e in data.effects and me.COMMANDABLE not in data.effects[e].implicit]
            for e in (e for e in own if me.deals_damage(data, model, e)):  # no command skill reaches a chosen monster
                by, spell = me.tie(model, e, variety), me.is_spell(model, e) or "Spell" in data.effects[e].types
                why = missing.get(e) or (ASKED if e == used.asked else DYING if e == used.last else TIED if by and by.link in me.GUESSED else FACTOR if spell else "")
                deals = self._damage((e,), variety, skill)
                for sort, has in {"damage": True, "attack": not spell or by and not by.spell, "spell": spell or by and by.spell, "skill": True, "physical": deals["physical"],
                                  "poison": deals["poison"]}.items():
                    if has:
                        out.setdefault(sort, {})[e] = why or (CAST if sort == "attack" and by and by.spell else "")
                if (me.times(model, e, variety) or {}).get("cooldown_ms"):
                    out.setdefault("cooldown", {})[e] = why or COOLDOWN
            self._cache[key] = out
        return self._cache[key]

    def monsters_scored(self, skill, sort=""):
        """(monsters the score covers, monsters with such damage, {reason: monsters}) of a kind whose monster the player chooses. sort "": any scored damage is enough."""
        n, m, why = 0, 0, Counter()
        for v in self.monsters.choices(skill):
            found = self.sorts(skill, v).get(sort or "damage")
            if found:
                missing = [x for x in found.values() if x and (sort or x not in ASSUMED)]
                ok = not missing or not sort and len(missing) < len(found)
                n, m = n + ok, m + 1
                why.update(() if ok else set(missing))
        return n, m, dict(why.most_common())

    def has_dps(self, skill):
        if self.monsters.choices(skill) and skill.id not in USERS:
            n, m, _ = self.monsters_scored(skill)
            return n == m > 0
        return skill.id == CLERICS or "damage" in self._profile(skill)[1]

    def _each(self, skill):
        """Whether every minion adds dps: a kind that only follows commands does not, a command is used by one of them."""
        if skill.id in USERS or self.monsters.choices(skill) or skill.id == CLERICS:
            return True
        alone = me.uses(self.data, self.model, self.natives.variety_of(skill.id)).alone
        return bool(set(alone) - me.GOES_OFF)

    def _level_matters(self, skill):
        """Whether the level of the summon skill changes anything of its minion: its life, its own damage or a stat. A spell of the player's gem has the gem's level."""
        if skill.id not in USERS or not self.undamageable(skill) or skill.level_stats:
            return True
        levels = list(self.skills.users[skill.id]["levels"].values())
        return any(x != levels[0] for x in levels) or "attack" in self._profile(skill)[0]

    @staticmethod
    def _sort(field, stat=""):
        """Which effects a stat of the field needs."""
        if mm.both_speeds(stat):
            return "skill"
        if field in ("physical_inc", "physical_final") or field.startswith("PhysicalDamage"):
            return "physical"
        if "poison" in stat:
            return "poison"
        if field.startswith("added_") or field == "attack_speed_inc":
            return "attack"
        return {"cast_speed_inc": "spell", "cooldown": "cooldown", "command_cdr": "command", **dict.fromkeys(ACTING, "skill")}.get(field, "damage")

    def _can(self, skill, field, stat=""):
        """Whether a stat of the field can reach the kind's minion."""
        return self._sort(field, stat) in self._profile(skill)[0]

    def _moves(self, skill, field, stat=""):
        """Whether the kind's number moves with a stat of the field."""
        if skill.id in offerings.READ and (_survival(field) or field in SPIKE | {"gigantic"}):
            return True
        if _survival(field):
            return self.has_life(skill) and self.has_dps(skill)
        if field == "limit" and not any(limit and {limit, "base_" + limit} & _stats(skill) for limit, _ in self.data.minion_types.values()):
            return False  # the skill states its limit in a stat of its own
        if field in ("limit", "temporary_limit", "limit_inc"):
            return self.has_dps(skill) and self._each(skill) and skill.id not in offerings.READ  # one spike of each offering
        if field in ("revive_speed", "gem_levels", "duration_inc", "gigantic"):
            return self.has_dps(skill)
        return self._sort(field, stat) in self._profile(skill)[1] and not (skill.id == offerings.BONE and stat in BUILDUP)

    def held(self, skill, field, stat=""):
        """Why no value a build can have of a stat that reaches the kind changes its number, "" when one does."""
        if field == "duration_inc" and minion_kinds.CASTS in _stats(skill):
            return SPENT
        found = self.possible(skill)
        if len(found) != 1 or skill.id in USERS or skill.id in offerings.READ or skill.id == CLERICS:
            return ""
        data, timing = self.data, self.model["timing"]
        used = me.uses(data, self.model, found[0])
        if stat == "minions_chance_to_poison_on_hit_%":
            return ALWAYS if used.alone and all("global_poison_on_hit" in data.effects[e].implicit for e in used.alone) else ""
        if self._sort(field, stat) in ("attack", "spell", "skill") and not used.alone and not field.startswith(("added_", "puppet_")):  # Puppet Master also raises the damage of commands
            read = [timing[e] for e in dict.fromkeys(self._commanded(skill, found[0]))]
            busy = sum(t["cast_ms"] / t["cooldown_ms"] if t["cooldown_ms"] else 1 for t in read)
            return WAITS if read and busy <= 0.5 else ""  # half of their time at most, so twice the cooldown recovery still leaves them waiting
        return ""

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

    def held_kinds(self, stat):
        """{kind: why} the stat reaches without a value that changes the number."""
        found = self._reached(stat)
        field = found and self._field(stat)[0]
        return {s.id: why for s in found or () for why in [self.held(s, field, stat)] if why}

    def of(self, stat):
        """(scored kinds, kinds the stat reaches and can change), or None for a stat that is not about minion kinds."""
        kinds = self._reached(stat)
        if kinds is None:
            return None
        field, held = self._field(stat)[0], self.held_kinds(stat)
        kinds = [s for s in kinds if s.id not in held]
        scored = kinds if field in SPIRIT else [s for s in kinds if self._moves(s, field, stat)]
        return tuple(s.id for s in scored), tuple(s.id for s in kinds)

    def _reached(self, stat):
        """The kinds a stat reaches in the client, None for a stat that is not about minion kinds."""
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
                return "is_resummoning_minion" in has and not self.undamageable(s)
            if field in SPIRIT:
                return any(s.reservation)
            if field == "gem_levels":
                return self._level_matters(s)
            if field == "duration_inc":
                return "base_skill_effect_duration" in has
            if field == "temporary_limit":
                return any(k in has or "base_" + k in has for k in mm.TEMPORARY_LIMITS)
            if _survival(field) and self.undamageable(s):
                return False
            if mm.both_speeds(stat) or field in HIT_FIELDS or field.startswith("added_") or field in ACTING | {"cooldown", "command_cdr"} or field in minions.GAIN or "GainAs" in field:
                return self._can(s, field, stat)
            return True

        return [s for s in self.kinds if reaches(s)]

    def _asks(self, field, stat=""):
        """The sort of damage a stat of the field needs of a monster, "" when any scored damage of it is enough."""
        plain = _survival(field) or field in SPIRIT | {"limit", "temporary_limit", "limit_inc", "revive_speed", "gem_levels", "duration_inc", "gigantic", "level"}
        return "" if plain else self._sort(field, stat)

    def counts(self, kinds, sort=""):
        """How many monsters and gems of the kinds are scored where the player chooses them, "" when none is chosen. sort: what of a monster has to be scored."""
        found, out = [self.data.skill(k) for k in kinds], []
        chosen = [x for s in found if self.monsters.choices(s) and s.id not in USERS for x in [self.monsters_scored(s, sort)] if x[1]]
        gems = [x for s in found if s.id in USERS for x in self.survey["gems"].get(s.id, {"kinds": {}})["kinds"].values()]
        if chosen:
            n, m, why = sum(x[0] for x in chosen), sum(x[1] for x in chosen), sum((Counter(x[2]) for x in chosen), Counter())
            out.append(f"{NOUN.get(sort, 'the damage')} scored for {n} of {m} monsters the player can choose" + (f" ({'; '.join(f'{k}: {w}' for w, k in why.most_common(3))})" if why else ""))
            asked = sum(ASKED in self.sorts(s, v).get("damage", {}).values() for s in found if s.id not in USERS for v in self.monsters.choices(s)) if not sort else 0
            if asked:
                out[-1] += f", for {asked} of them with a declared count of uses"
        if gems:
            out.append(f"{sum(x['scored'] for x in gems)} of {sum(x['admitted'] for x in gems)} gems of the minions that use the player's gems are scored, the hit model refuses the others")
        return "; ".join(out)

    def reason(self, scored, kinds, survival=False, sort=""):
        said = self.counts([k for k in kinds if k not in scored], sort)
        return self._reason(scored, kinds, survival) + (f"; {said}" if said else "")

    def _reason(self, scored, kinds, survival):
        left = [k for k in kinds if k not in scored]
        named = f" ({', '.join(left)})" if len(left) <= NAMED else ""
        if survival:
            report = sum(self.has_life(self.data.skill(k)) for k in left)
            if report == len(left):
                some = any(self.monsters.choices(self.data.skill(k)) for k in left)
                return f"report-only for {report} of {len(kinds)} minion kinds{named}: {'the damage of some of their monsters' if some else 'their damage'} is not scored"
            return (f"scored for {len(scored)} of {len(kinds)} minion kinds{named}: {report} report-only, {len(left) - report} with a survival "
                    "the score does not read")
        if named:
            return f"scored for {len(scored)} of {len(kinds)} minion kinds (not {', '.join(left)})"
        unknown = sum(not self.possible(self.data.skill(k)) for k in left)
        gems = sum(k in USERS and self.has_dps(self.data.skill(k)) for k in left)
        chosen = sum(k not in USERS and bool(self.monsters.choices(self.data.skill(k))) for k in left)
        rest = len(left) - unknown - gems - chosen
        parts = [f"{unknown} have no known monster"] * bool(unknown) + [f"{chosen} have monsters that are not scored"] * bool(chosen) + [f"{gems} use gems of which the hit model refuses some"] * bool(gems) + [f"{rest} no effect the score reads"] * bool(rest)
        return f"scored for {len(scored)} of {len(kinds)} minion kinds ({', '.join(parts)})"

    def status(self, stat, status="modeled", why=""):
        """(status, reason) of a stat whose model claims `status`: partial while a kind it reaches is not scored."""
        if status not in ("modeled", "modeled_declared"):
            return status, why
        found = self.of(stat)
        if found is None:
            return status, why
        sort = self._asks(self._field(stat)[0], stat)
        if found[1] and len(found[0]) == len(found[1]):
            if self._field(stat)[0] in SPIRIT:
                return status, why
            needs = [self._needs(self.data.skill(k)) for k in found[1]]
            said = "; ".join(x for x in (why, self.counts(found[1], sort)) if x)
            return ("modeled_declared", "; ".join(x for x in (*dict.fromkeys(needs), said) if x)) if all(needs) and status == "modeled" else (status, said)
        text = self.reason(*found, _survival(self._field(stat)[0]), sort) if found[1] else "no player summon skill makes this kind of minion"
        return "partial", text + (f"; {why}" if why else "")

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
        if "CreatesMinion" not in skill.types and stat in mm.KIND_STATS:
            return "missing", "the minion model does not read this stat"  # the repeat interval of an aura
        if "CreatesMinion" not in skill.types:
            return "partial", "read for the skills that make minions; this one has another use for it"
        limits = {x for limit, _ in self.data.minion_types.values() if limit for x in (limit, "base_" + limit)}
        if stat in COUNTS | limits and self.has_dps(skill) and not self._each(skill):
            return "partial", "read, but " + ("each minion of this skill goes off once, and its interval says how many do" if minion_kinds.INTERVAL in _stats(skill) else
                                              "the minions of this skill only follow commands, and one of them follows each")
        if stat in COUNTS and limits & _stats(skill) and skill.id != CLERICS:
            return "partial", "read, but the number of active minions is the limit the skill also states"
        if stat == minion_kinds.INTERVAL and not {minion_kinds.SWARM, minion_kinds.KELARI} & _stats(skill):
            return "partial", "read for the beetles; the minions of this skill are scored at their limit"
        survival = _survival(field)
        if self.has_dps(skill) and (self.has_life(skill) or not survival):
            needs, said = self._needs(skill), self.counts((skill_id,))
            if needs and status == "modeled":
                status, why = "modeled_declared", needs
            return status, "; ".join(x for x in (why, said) if x)
        if survival and self.has_life(skill):
            return "partial", "report-only: " + ("the level also sets the damage, which is not scored" if field == "level" else
                                                  "the damage of this skill's minion is not scored")
        if self.monsters.choices(skill):
            return "partial", self.counts((skill_id,))
        unknown = not self.possible(skill)
        return "partial", "read, but the minion of this skill has " + (
            "no known monster" if unknown else "a survival the score does not read" if survival else "no effect the score reads")

    def _command_status(self, command_skill, why):
        """The index stat of a command skill selects the effect the score reads, unless that effect is refused."""
        for skill_id in me.summons(self.data, self.model, command_skill):
            variety = self.natives.variety_of(skill_id)
            if variety is None:
                continue
            try:
                refused = me.refusal(self.data, self.model, me.command_effect(self.data, self.model, command_skill, variety), variety)
            except ValueError as exc:
                refused = str(exc)
            return ("partial", f"selects the effect, which the score refuses: {refused}") if refused else ("modeled_declared", why)
        return "partial", "selects the effect, but no summon skill with a known monster has this command"
