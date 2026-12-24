"""Which of its own effects a minion uses, and which the minion score reads (#330). `minion_reach` (the coverage claims) and
`evaluation.minion_score` both ask this module, so a claim follows what the score does.

The client names an AI file per monster but does not ship the files (`scripts/minion_ai_files.py`), so the choice between effects is a model
choice (docs/specs/minion-score.md):
* the default effect is the first of the monster's list without a cooldown that the score reads and no command triggers;
* an attack of its own with a cooldown is used at the rate that gives the most dps, at most once per cooldown;
* an effect that an action sets off (`catalog.minion_triggers`) is used like that action, with its time and its cooldown. An effect without an animation and
  without such an action is not used, whatever its list says;
* a monster that deals damage only as it dies uses that once a life (`last`); one whose only damage nothing in the client sets off needs a declared rate (`asked`);
* the drain around a monster (`AURA`) is always there;
* a spell of its own with a cooldown is used the same way; a monster with nothing but cooldowns waits between them;
* a monster with the client's NoAi file does nothing on its own: it only follows commands. The Fire Djinn also strikes when the player
  uses a damaging skill (client text of the summon skill).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..catalog.minion_effects import spell_part
from ..catalog.minion_skills import LAST, animation_ms

COMMANDABLE, OFFSET, ANIMATION = "is_commandable_skill", "command_minion_skill_index_offset", "action_attack_or_cast_time_uses_animation_length"
# Used once per use of a damaging skill of the player, at most once per cooldown (client text of SummonFireDjinnPlayer).
WITH_PLAYER = frozenset({"FlameSliceFireDjinn"})
PART = "a part of another effect, and the client does not say how often it goes off"
DIES = "the minion dies with it"
TOGETHER = "set off by the same action as another effect: one of them hits per use"
GUESSED = frozenset({"projectile", "only"})  # ties (`catalog.minion_triggers.LINKS`) the client does not state
AURA = "_damage_taken_per_minute"  # the end of the stat of a drain around the monster
USES_UP = {**{k: DIES for k in (
    "GSPlayerHellHoundSuicideExplode", "GSBaronWolfSummonDeathExplodeMinion")},
    "GSBoneOfferingExplosionMinion": "it goes off when the shield of Bone Offering absorbs a hit (evaluation.offering_score)",
    "DestructiveLinkSkeletonBombadierMinion": "it kills another minion"}
# Stats that change an attack's use time by the distance or the stance, which the score does not have.
AREA = frozenset({"ApplyTangmazuSwarmAuraPlayer"})  # damage over time around the minion (`combat.minion_kinds`)
GOES_OFF = frozenset({"BeetleSwarmExplode", "CorpseBeetleExplode"})  # the minion explodes when it gets there: a cast speed changes nothing
OWN_TIME = frozenset({"skill_added_attack_time_by_distance_ms", "bear_skills_additional_base_attack_time_when_performing_from_standing_stance"})
# Stats of an effect's level that are no damage of their own.
CAST_TIMED = "cast_time_overrides_attack_duration"  # an attack that lasts its cast time
HARMLESS = frozenset({"number_of_chains", "apply_X_armour_break_on_hit"})
NO_DAMAGE = "it deals no damage"
OTHER = "another effect without a cooldown, and the client does not say how the monster chooses: the first is used"


def deals_damage(data, model, effect):
    """Whether the client gives the effect damage: an attack, a base spell damage or another damage stat at its level."""
    e = data.effects[effect]
    if "base_deal_no_damage" in e.implicit:
        return False
    return "Attack" in e.types or effect in model["effects"]["spells"] or any("_damage" in s and "damage_recouped" not in s for s in e.level_stats)


def tie(model, effect, variety):
    """The `catalog.minion_skills.SetOff` of an effect that an action of the monster sets off, else None."""
    return model["effects"].get("set_off", {}).get((variety, effect))


def times(model, effect, variety=None):
    """The timing row of the effect, or of the action that sets it off; None without one."""
    by = tie(model, effect, variety)
    return by.timing if by else model["timing"].get(effect)


def is_aura(data, model, effect):
    return effect in model["effects"].get("chosen", ()) and any(s.endswith(AURA) for s in data.effects[effect].level_stats)


def lasting(data, model, effect):
    """Milliseconds the damage over time of a chosen monster's effect lasts after a use, 0 without one that is read."""
    return model["effects"].get("over_time", {}).get(effect, {}).get("duration_ms", 0) if effect in model["effects"].get("chosen", ()) else 0


def refusal(data, model, effect, variety=None):
    """Why the score does not read an effect, or "" when it does. variety: the monster that uses it, for the length of its animation."""
    e = data.effects.get(effect)
    if e is None or effect not in model["timing"]:
        return "no timing row for the effect of a player summoned variety"
    if not deals_damage(data, model, effect):
        return NO_DAMAGE
    if effect in USES_UP:
        return USES_UP[effect]
    if effect in model["effects"].get("chosen", ()) and LAST.search(effect):
        return DIES
    if "ManifestWeapon" in effect or "AnimateWeapon" in effect:
        return "which weapon the manifested weapon copies is not declared"
    if "Channel" in e.types:
        return "a channelled effect: its stages are not modeled"
    if effect in AREA or is_aura(data, model, effect):
        return ""
    lasts, by = lasting(data, model, effect), tie(model, effect, variety)
    others = [s for s in e.level_stats if s not in HARMLESS and spell_part(s) is None and not (lasts and s.endswith("_damage_to_deal_per_minute"))]
    if others:
        return "its own base damage is not modeled"
    if by is None and effect in model["effects"].get("parts", ()):
        return PART
    if by is not None and by.timed:
        return "" if by.ms else "the action that sets it off lasts as long as an animation whose length the client's files do not give"
    if by is None and (lasts and "Attack" not in e.types or effect in model["effects"]["spells"]):
        return "its cast time is the length of an animation, which the client's files do not give" if ANIMATION in e.implicit and not animation_ms(
            model, variety, effect) else ""
    if by is None and ("Spell" in e.types or e.base_multiplier is None):
        return "a part of another effect"
    if OWN_TIME & set(dict(e.constants)):
        return "its use time depends on the distance or the stance"
    if variety is not None and not data.variety(variety).attack_speed and not animation_ms(model, variety, effect) and (by or CAST_TIMED not in e.implicit):
        return "its monster has no attack time, and the client's files give no length for its animation"
    return ""


def constant(e, stat):
    """A constant of a `catalog.minion_stats.Effect`, 0 without it."""
    return next((v for k, v in e.constants if k == stat), 0)


def is_spell(model, effect):
    return effect in model["effects"]["spells"]


def is_cast(data, model, effect):
    """Whether cast speed and not attack speed changes the effect's own use time: a spell, or damage over time without an attack."""
    return is_spell(model, effect) or "Attack" not in data.effects[effect].types and (lasting(data, model, effect) > 0 or is_aura(data, model, effect))


@dataclass(frozen=True)
class Uses:
    """default: the effect used all the time; own: effects with a cooldown; with_player: effects used with the player's skill; commands:
    commandable effects in the client's order; auras: drains that are always there; last: the effect of a monster that only deals damage as it dies; asked: the
    effect of a monster whose only damage nothing in the client sets off; why: the reason there is no default."""

    default: str | None
    own: tuple
    with_player: tuple
    commands: tuple
    why: str = ""
    auras: tuple = ()
    last: str | None = None
    asked: str | None = None

    @property
    def alone(self):
        """The effects used without a command."""
        return ((self.default,) if self.default else ()) + self.own + self.with_player + self.auras + tuple(e for e in (self.last, self.asked) if e)


def uses(data, model, variety):
    v = data.variety(variety)
    known = [e for e in v.effects if e in data.effects]
    commands = tuple(e for e in known if COMMANDABLE in data.effects[e].implicit)
    rest = [e for e in known if e not in commands]
    why_not = {e: refusal(data, model, e, variety) for e in rest}
    auras = tuple(e for e in rest if not why_not[e] and is_aura(data, model, e))
    read = _one_each(model, variety, [e for e in rest if not why_not[e] and e not in auras])
    cooldown = {e: (times(model, e, variety) or {}).get("cooldown_ms", 0) for e in rest}
    if variety in model["effects"]["no_ai"]:
        return Uses(None, (), tuple(e for e in read if e in WITH_PLAYER), commands, "the client gives it no AI: it acts on a command only")
    default = min((e for e in read if not cooldown[e]), key=lambda e: tie(model, e, variety) is not None, default=None)  # one of its own before one that is set off
    why, last, asked = "", None, None
    if default is None:
        tried = [f"{e}: {why_not[e]}" for e in rest if not cooldown[e]]
        why = "it acts on a command only" if commands and not tried else "no effect the score reads (" + ("; ".join(tried) if tried else "the client lists no effect of its own: it uses the player's") + ")"
        if not read and not auras and not commands and variety not in model["effects"].get("summoned", (variety,)):
            last = next((e for e in rest if why_not[e] == DIES), None)
            asked = None if last else next((e for e in rest if why_not[e] == PART), None)
    return Uses(default, tuple(e for e in read if cooldown[e]), (), commands, why, auras, last, asked)


def _one_each(model, variety, effects):
    """The effects without those that the action of an earlier one sets off too."""
    seen, out = set(), []
    for e in effects:
        by = tie(model, e, variety)
        if by is None or by.action not in seen:
            out.append(e)
        seen.add(by and by.action)
    return out


# Own stats that change nothing in the score: who is hit, how the effect flies and looks, and the penalty of a monster against a player's minions.
ELSEWHERE = re.compile(r"projectile|against_minions|^is_|_is_|animation|^global_hit_causes_monster_flee|knockback|visual|stunned|leap|_area_")


def alike(data, model, a, b, variety):
    """Whether two effects are the same hit at the same rate for the score, so that the choice between them changes nothing."""
    def key(x):
        e, row, by = data.effects[x], times(model, x, variety), tie(model, x, variety)
        plain = lambda stats: frozenset(s for s in stats if not ELSEWHERE.search(s if isinstance(s, str) else s[0]))  # noqa: E731
        spell = is_cast(data, model, x)
        time = (by.spell, by.timed, by.ms, by.speed) if by else (spell, spell or CAST_TIMED in e.implicit, animation_ms(model, variety, x) or row["cast_ms"] if spell or CAST_TIMED in e.implicit else 0, 0)
        return (e.types, plain(e.implicit), plain(e.constants), e.base_multiplier, e.level_stats, model["effects"]["spells"].get(x), model["effects"].get("over_time", {}).get(x),
                time, row["attack_speed_multiplier"], row["cooldown_ms"])
    return key(a) == key(b)


def left_out(data, model, variety):
    """["effect: reason"] of the damage a minion deals without a command that the score does not read."""
    known = [e for e in data.variety(variety).effects if e in data.effects and COMMANDABLE not in data.effects[e].implicit]
    out = [(e, refusal(data, model, e, variety)) for e in known]
    if variety not in model["effects"]["no_ai"] and variety not in model["effects"].get("summoned", (variety,)):
        used, one = uses(data, model, variety), _one_each(model, variety, [e for e, why in out if not why])
        more = lambda e: TOGETHER if e not in one else "" if used.default and alike(data, model, e, used.default, variety) else OTHER  # noqa: E731
        out = [(e, "" if e in used.alone else why or more(e)) for e, why in out]
    return [f"{e}: {why}" for e, why in out if why not in ("", NO_DAMAGE)]


def command_effect(data, model, command_skill, variety):
    """The effect of the variety a command skill makes the minion use: the n-th commandable one, n the skill's index stat (0x1c7daa0)."""
    skill = data.skill(command_skill)
    if "CommandsMinions" not in skill.types:
        raise ValueError(f"{command_skill} is not a command skill")
    found, n = uses(data, model, variety).commands, dict(skill.constants).get(OFFSET, 0)
    if n >= len(found):
        raise ValueError(f"{command_skill}: {variety} has no commandable effect with index {n}")
    return found[n]


def summons(data, model, command_skill):
    """The summon skills a command skill belongs to: those of the same gem, and those of the same minion type."""
    kind = data.skill(command_skill).minion_type
    out = set(model["effects"]["commands"].get(command_skill, ()))
    if kind is not None:
        out |= {s.id for s in data.skills.values() if s.minion_type == kind and "CreatesMinion" in s.types}
    return tuple(sorted(out))


def gem_commands(data, model, skill_id):
    """The command skills that come with the summon skill's own gem."""
    return tuple(k for k, v in model["effects"]["commands"].items() if skill_id in v)


def unasked(data, model, skill_id, variety):
    """[(effect, command skill)] the score uses when no command is named: those of the summon's own gem, for a monster that does nothing on its own
    and has no other damage the score cannot read."""
    if variety not in model["effects"]["no_ai"] and uses(data, model, variety).alone or left_out(data, model, variety):
        return ()
    found = [(command_effect(data, model, c, variety), c) for c in gem_commands(data, model, skill_id)]
    return tuple((e, c) for e, c in found if not refusal(data, model, e, variety))


def most_per_second(data, effect):
    """The limit a skill that leaves things behind has: as many as are allowed per time until they go off. None without one."""
    c = dict(data.effects[effect].constants)
    allowed, ms = c.get("living_bomb_base_number_of_bombs_allowed"), c.get("base_skill_detonation_time")
    return None if not allowed or not ms else (allowed, ms)


def own_rows(data, effect, variety=None):
    """The effect's own stats and those of the monster's hits as rows for the ailment, elemental and stun models."""
    e = data.effects[effect]
    rows = [(f"effect:{effect}", s, v) for s, v in e.constants] + [(f"effect:{effect}", s, 1) for s in e.implicit]
    rows += [(f"monster:{variety}", s, v) for s, v in (data.variety(variety).mods if variety else ()) if isinstance(v, int)]
    names = {"global_poison_on_hit": ("base_chance_to_poison_on_hit_%", 100)}
    if "Attack" in e.types:
        names["bleed_on_hit_with_attacks_%"] = ("base_chance_to_inflict_bleeding_%", None)
        names["attacks_inflict_bleeding_on_hit"] = ("base_chance_to_inflict_bleeding_%", 100)
    return [(src, *((names[s][0], names[s][1] or v) if s in names else (s, v))) for src, s, v in rows]


def silent(data, model, variety):
    """Why a monster's damage is not scored although the client gives it some, or "" (`left_out` names each effect). A monster without a damaging
    effect, or without an AI and a command, deals none: that is the client's answer, not a gap."""
    used, rest = uses(data, model, variety), left_out(data, model, variety)
    return "; ".join(rest) if rest and not used.alone and variety not in model["effects"]["no_ai"] else ""
