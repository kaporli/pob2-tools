"""The hits of a minion that uses the player's gems (#330): Hydra, Demon Magus, Dead Ringer, Spirit Vessel, Chayula's clone, the Squire and the mercenary companion.

The gem is scored by the ordinary hit model with a `Build` that is the minion: no passives and no class bonus of the player, the gem with the supports in it, and
the minion's own increases, multipliers, gains, added damage, critical and speed modifiers (`combat.minion_mods`) as extra rows. What an attack hits with:

* Spirit Vessel: the monster's own damage, attack time and critical chance (0x28297a0), so added attack damage counts times its damage percent (0x282a8f0);
* Chayula's clone: its file switches the monster damage off and gives it the Hollow Palm: the damage of FlatPhysicalDamageValues at the gem's level (0x28297a0 asks for it
  before the monster damage), the attack time and critical chance its file states;
* Squire, mercenary companion: the weapon in `Scenario.worn`; their file switches the monster damage off as well.

Which gems a minion takes: the type lists and the weapon list of the hidden support in the summon gem (`catalog.minion_skills.USERS`). The minion always hits (`global_always_hit`).
Model choices are in docs/specs/minion-score.md (choices 31 to 34).
"""
from __future__ import annotations

from contextlib import nullcontext
from fractions import Fraction
from math import floor

from ..combat import conversion, minion_mods, minions
from ..combat.deployables import Socketed, _admits
from ..combat.modifiers import rnd
from ..combat.weapon_needs import Source
from . import client_score

PER_SOCKET = "damage_+%_final_per_skill_socketed_into_minion_gem"
PER_USED = "dynamic_minion_skills_used_in_8_seconds_damage_+%_final"  # per different skill used in the last 8 seconds (0x27a6910)
SUPPORTED = "meta_demon_caster_supported_skills_damage_+%_final"
CAST_SPEED = "meta_demon_cast_speed_multiplier_+%"
HYDRA = "hydra_targets_ignited_enemies"
WINDOW_US = 8_000_000
WORN = frozenset({"SquireCompanionPlayer", "SummonMercenaryCompanionPlayer"})  # they hit with the equipment the player gives them
PALM = "ChayulaClonePlayer"
OWN_STATS = "disable_default_attacker_monster_stats"
NO_REQUIREMENT = ("minion", "global_item_attribute_requirements_+%", -100)


def refused(skills, summon, gem, types, classes=None):
    """Why the client does not let the minion of `summon` use a gem of these client types, "" when it does. classes: the item classes the gem's weapon requirement
    allows, None without one."""
    user = skills.users[summon]
    if not types:
        return f"{gem} is not a skill in the client"
    if not _admits(user, set(types)):
        return f"{summon} does not take {gem}: the client's skill types do not admit it"
    if user["weapons"] and classes is not None and not classes & set(user["weapons"]):
        return f"{summon} does not take {gem}: it takes skills for {' or '.join(user['weapons'])}"
    return ""


def _source(skills, data, summon, variety, level, gem_level):
    """The `Source` of the minion's attacks, None when it hits with a worn weapon."""
    if summon in WORN:
        return None
    v = data.variety(variety)
    if summon == PALM:
        own, rows = dict(v.mods), {r[0]: r[1:] for r in skills.hollow_palm}
        low, high = rows[min(gem_level, max(rows))]
        return Source("Weapon 1", (("physical", low, high),), own["unarmed_base_attack_duration_ms"] * 1000, own["unarmed_base_critical_strike_chance"])
    low, high = minions.base_hit(data, variety, level)
    return Source("Weapon 1", (("physical", low, high),), v.attack_speed * 1000, int(v.attack_crit * 10000))


def _row(stat, name, kind, value, types=None):
    return {"source": "minion", "stat": stat, "name": name, "kind": kind, "value": value, "damage_types": types, "tags_required": (), "keywords_required": (),
            "requires": ()}


def actor(skills, data, summon, variety, level, m, socket, tags, pools, scenario, facts, mores, speed_pct):
    """The `Build` of the minion with one gem. pools: (increases, multipliers) as `typed` pairs; speed_pct: its attack or cast speed in percent of the gem's."""
    attack = "Attack" in tags
    rows = [_row("minion critical hit chance", "CritChance", "INC", m.get("crit_chance_inc")), _row("minion critical damage bonus", "CritMultiplier", "INC", m.get("crit_bonus_inc"))]
    source = _source(skills, data, summon, variety, level, socket.level) if attack else None
    if attack:
        v = data.variety(variety)
        for t, (low, high) in minion_mods.added(m, facts, Fraction(100 if dict(v.mods).get(OWN_STATS) else v.damage_multiplier, 100)).items():
            rows += [_row("minion added damage", f"{t.capitalize()}{end}", "BASE", int(rnd(x))) for end, x in (("Min", low), ("Max", high))]
    gains = tuple((f, v) for f, v in sorted(m.sums.items()) if f in conversion.NAMES and v)
    if m.get("elemental_gain_chaos"):
        gains += tuple((f"{e.capitalize()}DamageGainAsChaos", m.get("elemental_gain_chaos")) for e in minion_mods.ELEMENTS)
    if m.get("unholy_might"):
        gains += (("DamageGainAsChaos", m.get("unholy_might_gain")),)
    if m.get("convert_physical_cold"):
        gains += (("PhysicalDamageConvertToCold", m.get("convert_physical_cold")),)
    return client_score.Build("Witch", level, socket.skill, socket.level, rewards=None, supports=tuple(socket.supports), part=socket.part, items=tuple(scenario.worn),
                              extra_increased=pools[0], extra_more=pools[1] + tuple((x, None) for x in mores if x), extra_rows=tuple(r for r in rows if r["value"]),
                              extra_gain=gains, speed_pct=speed_pct, always_hit=True, attacker=source, extra_stats=(NO_REQUIREMENT,))


def hits(scorer, enemy, scenario, skill, variety, level, m, stats, data, pools, speed, facts):
    """(hits used in turn, hits with a cooldown, notes) of the gems in `scenario.sockets`, each as `minion_score.attack` gives one. pools: the minion's increases and
    multipliers; speed(spell): its speed in percent."""
    skills, replay, notes = scorer.minion_skills, scorer.replay, []
    if not scenario.sockets:
        raise ValueError(f"{skill.id} uses the player's gems: declare Scenario.sockets")
    names = [s.skill for s in scenario.sockets]
    if not all(isinstance(s, Socketed) for s in scenario.sockets) or len(set(names)) < len(names):
        raise ValueError("Scenario.sockets takes combat.deployables.Socketed values, each skill once")
    if stats.get(HYDRA) and minion_mods.AILING not in scenario.conditions:
        raise ValueError(f"{skill.id} attacks enemies that are shocked, frozen or ignited only: declare the condition {minion_mods.AILING!r}")
    for s in scenario.sockets:
        needs = replay.required_classes(s.skill)
        why = refused(skills, skill.id, s.skill, replay.skill_tags(s.skill), needs and needs[1])
        if why:
            raise ValueError(why)

    def score(socket, mores):
        types = replay.skill_tags(socket.skill)
        spell = "Attack" not in types
        pct = Fraction(speed(spell))
        if spell and stats.get(CAST_SPEED):
            pct = pct * (100 + stats[CAST_SPEED]) / 100
        if pct < 1:
            raise ValueError(f"the minion's {'cast' if spell else 'attack'} speed is not positive")
        build = actor(skills, data, skill.id, variety, level, m, socket, types, pools, scenario, facts, mores, floor(pct))
        added, probe = skills.users[skill.id]["added"], {}
        with replay.deploying(socket.skill, types | set(added)) if added else nullcontext():
            got = scorer._score(build, enemy, probe)
        if got.status != "scored" or "ailment_hit" not in probe:
            raise ValueError(f"socketed {socket.skill}: " + "; ".join(got.reasons or ("it has no hit",)))
        ranges, multiplier, crit_pct, _, rate = probe["ailment_hit"]
        bound, own = probe["bound"], scorer.skill_dot.get((socket.skill, socket.level, socket.part)) if scorer.skill_dot else None
        waits = bound.cooldown_us > bound.duration_us
        return {"effect": socket.skill, "commanded": False, "spell": spell, "ranges": tuple(ranges), "per_hit": got.damage, "crit_pct": Fraction(crit_pct),
                "crit_multiplier": Fraction(multiplier), "speed_pct": pct, "use_us": int(bound.duration_us if waits else 10 ** 6 / got.rate),
                "timing": {"cooldown_ms": Fraction(bound.cooldown_us, 1000) if waits else 0, "stored_uses": 0}, "gem": True, "not_covered": got.not_covered,
                "rows": [(f"skill:{socket.skill}", st, v) for st, v in sorted((own or {"stats": {}})["stats"].items())]}

    n = len(scenario.sockets)
    mores = [stats.get(PER_SOCKET, 0) * n, stats.get(SUPPORTED, 0)]
    found = [score(s, mores) for s in scenario.sockets]
    if stats.get(PER_USED):  # the skills that come round within 8 seconds, all of them used in turn
        turn = sum(h["use_us"] for h in found)
        used = n if turn <= WINDOW_US else 1
        found = [score(s, [*mores, stats[PER_USED] * used]) for s in scenario.sockets]
        notes.append(f"{used} different skills are used within 8 seconds")
    if n > 1:
        notes.append("the socketed skills are used in turn, those with a cooldown at the rate that gives the most dps")
    for h in found:
        if h["not_covered"]:
            notes.append(f"socketed {h['effect']}: " + str(h["not_covered"].get("reason", h["not_covered"])) if isinstance(h["not_covered"], dict) else str(h["not_covered"]))
    return [h for h in found if not h["timing"]["cooldown_ms"]], [h for h in found if h["timing"]["cooldown_ms"]], notes
