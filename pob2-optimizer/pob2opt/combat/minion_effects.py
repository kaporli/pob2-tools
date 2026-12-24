"""Which of its own effects a minion uses, and which the minion score reads (#330). `minion_reach` (the coverage claims) and
`evaluation.minion_score` both ask this module, so a claim follows what the score does.

The client names an AI file per monster but does not ship the files (`scripts/minion_ai_files.py`), so the choice between effects is a model
choice (docs/specs/minion-score.md):
* the default effect is the first of the monster's list without a cooldown that the score reads and no command triggers;
* an attack of its own with a cooldown is used at the rate that gives the most dps, at most once per cooldown;
* a spell of its own with a cooldown is used the same way; a monster with nothing but cooldowns waits between them;
* a monster with the client's NoAi file does nothing on its own: it only follows commands. The Fire Djinn also strikes when the player
  uses a damaging skill (client text of the summon skill).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..catalog.minion_effects import spell_part
from ..catalog.minion_skills import animation_ms

COMMANDABLE, OFFSET, ANIMATION = "is_commandable_skill", "command_minion_skill_index_offset", "action_attack_or_cast_time_uses_animation_length"
# Used once per use of a damaging skill of the player, at most once per cooldown (client text of SummonFireDjinnPlayer).
WITH_PLAYER = frozenset({"FlameSliceFireDjinn"})
PART = "a part of another effect, and the client does not say how often it goes off"
LAST = re.compile(r"Suicide|OnDeath|DeathExplo|Volatile\w*Explo|PaleCrawlerExplode|ExplodingPigExplode|IceGoblinDeath|SkitterMineDetonate|PirateChestExplode")  # names of effects a chosen monster uses as it dies
USES_UP = {**{k: "the minion dies with it" for k in (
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
        return "the minion dies with it"
    if "ManifestWeapon" in effect or "AnimateWeapon" in effect:
        return "which weapon the manifested weapon copies is not declared"
    if "Channel" in e.types:
        return "a channelled effect: its stages are not modeled"
    if effect in AREA:
        return ""
    others = [s for s in e.level_stats if s not in HARMLESS and spell_part(s) is None]
    if others:
        return "its own base damage is not modeled"
    if effect in model["effects"]["spells"]:
        if effect in model["effects"].get("parts", ()):
            return PART
        return "its cast time is the length of an animation, which the client's files do not give" if ANIMATION in e.implicit and not animation_ms(
            model, variety, effect) else ""
    if "Spell" in e.types or e.base_multiplier is None:
        return "a part of another effect"
    if OWN_TIME & set(dict(e.constants)):
        return "its use time depends on the distance or the stance"
    if variety is not None and not data.variety(variety).attack_speed and not animation_ms(model, variety, effect) and CAST_TIMED not in e.implicit:
        return "its monster has no attack time, and the client's files give no length for its animation"
    return ""


def constant(e, stat):
    """A constant of a `catalog.minion_stats.Effect`, 0 without it."""
    return next((v for k, v in e.constants if k == stat), 0)


def is_spell(model, effect):
    return effect in model["effects"]["spells"]


@dataclass(frozen=True)
class Uses:
    """default: the effect used all the time; own: effects with a cooldown; with_player: effects used with the player's skill; commands:
    commandable effects in the client's order; why: the reason there is no default."""

    default: str | None
    own: tuple
    with_player: tuple
    commands: tuple
    why: str = ""

    @property
    def alone(self):
        """The effects used without a command."""
        return ((self.default,) if self.default else ()) + self.own + self.with_player


def uses(data, model, variety):
    v = data.variety(variety)
    known = [e for e in v.effects if e in data.effects]
    commands = tuple(e for e in known if COMMANDABLE in data.effects[e].implicit)
    rest = [e for e in known if e not in commands]
    read = [e for e in rest if not refusal(data, model, e, variety)]
    cooldown = {e: model["timing"].get(e, {}).get("cooldown_ms", 0) for e in rest}
    if variety in model["effects"]["no_ai"]:
        return Uses(None, (), tuple(e for e in read if e in WITH_PLAYER), commands, "the client gives it no AI: it acts on a command only")
    default = next((e for e in read if not cooldown[e]), None)
    why = ""
    if default is None:
        tried = [f"{e}: {refusal(data, model, e, variety)}" for e in rest if not cooldown[e]]
        why = "it acts on a command only" if commands and not tried else "no effect the score reads (" + ("; ".join(tried) if tried else "the client lists no effect of its own: it uses the player's") + ")"
    return Uses(default, tuple(e for e in read if cooldown[e]), (), commands, why)


def left_out(data, model, variety):
    """["effect: reason"] of the damage a minion deals without a command that the score does not read."""
    known = [e for e in data.variety(variety).effects if e in data.effects and COMMANDABLE not in data.effects[e].implicit]
    out = [(e, refusal(data, model, e, variety)) for e in known]
    if variety not in model["effects"]["no_ai"] and variety not in model["effects"].get("summoned", (variety,)):
        spare = [e for e, why in out if not why and not model["timing"][e]["cooldown_ms"]][1:]
        out = [(e, OTHER if e in spare else why) for e, why in out]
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
