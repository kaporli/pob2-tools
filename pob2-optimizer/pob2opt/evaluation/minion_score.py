"""The score of a build's minions (#330, opt-in): `ClientScorer.score_minions(build, enemy, scenario)`.

`build` is scored as always when its skill is a hit the engine scores (the player's own part); `scenario.skill` is the skill that makes the
minions. One minion is resolved with the parent's modifiers (`combat.minion_mods`), then:

* dps: the player's hit plus what every minion does (`Plan`: its attack or spell, its own cooldown attacks, the player's commands), the
  strongest ignite, bleed and poison of their hits, with the shock and electrocution of those hits on the target;
* survival: hits and seconds one minion lasts against `enemy.hit` with its recovery;
* dps_attacked: the same dps while the enemy hits the minions one after the other, with the client's shared revive timer (reviving
  minions) or one loss per kill (the others);
* player: the player's time to death with the share of a hit a companion takes, and with shades that enemies cannot tell from the player.

The variety of the minion is the one the client's art row names for the skill, or the declared one. A monster that is
chosen (spectres, tamed beasts) has to be declared; undeclared, the factors, times, limits and the player's part are still scored and the rest is None. Model choices: docs/specs/minion-score.md.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field, replace
from fractions import Fraction
from math import ceil, floor, inf

from ..catalog import jewels, monster_resistances
from ..catalog.hit_supports import scale
from ..catalog.minion_effects import spell_base
from ..catalog.minion_monsters import KEPT
from ..catalog.minion_skills import NO_GROUP, animation_ms
from ..combat import (ailments, client_build, coins, conversion, curses, elemental, incoming, leech, minion_effects, minion_kinds, minion_mods, minion_own, minions, modifiers, offerings,
                      spirit, stun)
from ..combat.defences import defences
from ..combat.minion_mods import COMPANION_NEAR, PRESENCE, final_percent
from ..combat.modifiers import rnd
from ..combat.timing import _TICK_US
from ..combat.typed_hit import CritInput, expected
from ..domain.identity import content_hash
from . import minion_gem_score

SUFFIX = "+minions"
UNIQUE_BEASTS = "tame_beast_can_target_unique_beasts"
LONG_S = 600.0  # a minion that lasts this long against the enemy's hits is reported as not dying
UNIT = minions.UNIT
EFFECT_MORE = ("active_skill_damage_+%_final", "active_skill_projectile_damage_+%_final")  # multipliers a monster's effect states for its own damage


@dataclass(frozen=True)
class Scenario:
    """skill, gem_level: the summon skill and the level it is used at before `minion_skill_gem_level_+`. variety: the monster variety of
    the minion, declared unless the client links it. count: minions active, at most the limit (default: the client's limit, else the number a
    use summons); 0: none, so only the player is scored. supports: effect ids supporting the summon skill, each once. conditions, counts: `combat.minion_mods` CONDITIONS and COUNTS.
    commands: the command skills the player uses; each makes one minion use the effect the client's index names, at the rate up to its
    cooldown that gives the most dps (never included), and its use time is taken from the player's dps. command, command_skill: one command
    by its effect, its skill or both; without the skill its use time is not counted. force_command: at every cooldown instead. A minion
    without an AI uses the command of its own gem when none is named. enemy_level: the monster level, for ignite, shock, freeze and stun.
    shades: ((skill id, gem level, support ids) | None). stats: ((source, stat id, value), ...) stats that are on no node or item.
    kept_mods: the modifiers a tamed beast or bound undead kept from the rare monster it was (ids of `Monsters.kept_mods`, at most four).
    equipment: ((stat id, value), ...) totals of the gear and socketed gems of a companion that has some; only stats of `combat.minion_own.READS`.
    sockets: the gems of a minion that uses the player's (`combat.deployables.Socketed`), worn: the weapons of the Squire and the mercenary companion, as `Build.items`
    (`evaluation.minion_gem_score`; the survival reads `equipment` only). counts "ravens": the flock of Spiralling Conspiracy; "corpses_per_minute": what Corpse Beetles find.
    Offerings in `Build.buffs` (`evaluation.offering_score`) are each used at the rate that gives the most (never included). force_offerings:
    a new one as soon as the spike is gone (Bone Offering: or sooner). other_skeletons: they impale Skeletons of another skill; else one of these minions, when they are
    reviving Skeletons. offerings_hit: the enemy's hits also reach every spike, so the spikes can be destroyed. The offerings decide when two
    different ones are active, so that condition cannot be declared with them. clerics: the `Scenario` of Skeletal Clerics that heal and revive these
    minions (`evaluation.cleric_score`)."""

    skill: str
    gem_level: int
    variety: str | None = None
    count: int | None = None
    supports: tuple = ()
    conditions: frozenset = frozenset()
    counts: dict = field(default_factory=dict)
    command: str | None = None
    command_skill: str | None = None
    commands: tuple = ()
    force_command: bool = False
    enemy_level: int | None = None
    shades: tuple | None = None
    stats: tuple = ()
    kept_mods: tuple = ()
    equipment: tuple = ()
    sockets: tuple = ()
    worn: tuple = ()
    other_skeletons: bool = False
    force_offerings: bool = False
    offerings_hit: bool = False
    clerics: Scenario | None = None


@dataclass(frozen=True)
class MinionScore:
    status: str  # "scored" or "refused"
    reasons: tuple = ()
    dps: Fraction | None = None  # the player's part plus the minions'
    player_dps: Fraction | None = None  # None when the build's own skill is not scored (its reasons are in `notes`)
    minion_dps: Fraction | None = None
    dps_attacked: Fraction | None = None  # while the enemy's hits go to the minions
    minion: dict | None = None  # one minion: level, pools, hit, speed, survival, revive time
    count: int | None = None
    limit: int | None = None
    duration_s: Fraction | None = None
    damage_per_summon: Fraction | None = None  # one timed minion's damage over its duration
    revive_s: Fraction | None = None  # one minion's revive time (None: the skill does not revive its minions)
    spirit: int | None = None  # Spirit one use reserves, after reservation efficiency (the Spirit model checks the pool)
    factors: dict | None = None  # the modifiers alone: damage, life, attack speed, valid for any variety
    ailments: dict | None = None
    effects: dict | None = None  # shock, freeze and stun of the minions' hits on the enemy
    command: dict | None = None
    player: dict | None = None  # the player's time to death with companions and shades
    shades: dict | None = None
    consumed: tuple = ()
    skipped: tuple = ()
    notes: tuple = ()
    rule: str = ""
    digest: str = ""
    offerings: dict | None = None  # the uses of the build's offerings; left out of `as_dict` without any
    clerics: dict | None = None  # what `Scenario.clerics` do; left out of `as_dict` without them

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction):
                return str(x)
            if isinstance(x, float):
                return None if x == inf else float(f"{x:.10g}")
            if isinstance(x, dict):
                return {str(k): plain(v) for k, v in sorted(x.items(), key=lambda kv: str(kv[0]))}
            if isinstance(x, (list, tuple, set, frozenset)):
                return [plain(v) for v in (sorted(x) if isinstance(x, (set, frozenset)) else x)]
            return x
        return {k: plain(getattr(self, k)) for k in self.__dataclass_fields__
                if k != "digest" and (k not in ("offerings", "clerics") or getattr(self, k) is not None)}


@dataclass
class Held:
    """What a state of the offerings changes in one score (`evaluation.offering_score`). sums: added to the minion's own increases; spell_inc:
    increased damage of the player's spell; free: the share of the player's time that is left; minions: the average number of minions
    there (None: the count); conditions: more declared states. seen: filled with what the survival of the minion came from. reserved: {summon skill:
    Spirit} of other minions of the scenario."""

    sums: dict = field(default_factory=dict)
    spell_inc: int = 0
    free: Fraction = Fraction(1)
    minions: Fraction | None = None
    conditions: frozenset = frozenset()
    seen: dict = field(default_factory=dict)
    reserved: dict = field(default_factory=dict)


# One minion ----------------------------------------------------------------------------------------------------------------------------------

def _damage_mores(m):
    """Final damage multipliers (whole percent factors) of the minion's hits. The finals of the summon skill and its supports are rounded
    together (0x27c5690); the others multiply on their own."""
    group = final_percent(m.lists.get("group", ()))
    return ([group - 100] if group != 100 else []) + list(m.lists.get("damage_final", ()))


def _conversions(data, skill, m):
    rows = minions.skill_conversions(data, skill.id)
    cold = m.get("convert_physical_cold")
    if cold:  # conversion of the skill comes first; the rest converts what is left
        used = sum(v for name, v in rows if name.startswith("SkillPhysical"))
        cold = min(cold, max(100 - used, 0))
        rows = rows + ([("SkillPhysicalDamageConvertToCold", cold)] if cold else [])
    gains = [(f, v) for f, v in sorted(m.sums.items()) if f in conversion.NAMES and v]
    extra = m.get("elemental_gain_chaos")
    if extra:
        gains += [(f"{e.capitalize()}DamageGainAsChaos", extra) for e in minion_mods.ELEMENTS]
    return rows + gains


def _effect_rows(model, effect):
    """The timing row of a minion's own effect."""
    t = model["timing"].get(effect)
    if t is None:
        raise ValueError(f"{effect}: no timing row for the effect of a player summoned variety")
    return t


def _pools(m, popups, commanded=False):
    """(increases, multipliers) of the minion's hits as `hit_supports.scale` takes them."""
    inc = [m.get("damage_inc") + (m.get("puppet_stacks") * m.get("puppet_damage") if commanded else 0), (m.get("physical_inc"), ("physical",))]
    more = [(x, None) for x in _damage_mores(m) + list(m.lists.get("command_final" if commanded else "basic_final", ()))]
    more += [(x, ("physical",)) for x in m.lists.get("physical_final", ())]
    if m.get("gigantic"):
        more.append((popups["Gigantic"]["more_damage"], None))
    return inc, more


def _speed(m, popups, spell):
    """The minion's cast or attack speed in percent, without what its monster and the effect add."""
    return Fraction(100 + m.get("cast_speed_inc" if spell else "attack_speed_inc") + (popups["Onslaught"]["skill_speed"] if m.get("onslaught") else 0)
                    + popups["SoulEater"]["skill_speed_per_soul"] * m.get("souls") + m.get("puppet_stacks") * m.get("puppet_speed"))


def _weapon(data, v, variety, level, m, facts, multiplier):
    """Ranges of a weapon attack before conversions, in UNIT: the minion's hit and the added attack damage, times the effect's percent."""
    lo, hi = minions.base_hit(data, variety, level)
    base = {"physical": [Fraction(lo), Fraction(hi)]}
    # a player's minion takes added attack damage times its variety's damage percent (0x282a8f0)
    for t, (a, b) in minion_mods.added(m, facts, Fraction(v.damage_multiplier, 100)).items():
        row = base.setdefault(t, [Fraction(0), Fraction(0)])
        row[0] += a
        row[1] += b
    return {t: (a * UNIT * multiplier / 100, b * UNIT * multiplier / 100) for t, (a, b) in base.items()}


def attack(data, model, variety, level, m, enemy, rules, *, skill, facts, popups, effect=None, triggered=False):
    """One use of an effect of the minion, a weapon attack, a spell with base damage or damage over time: a dict of the hit, its ranges and its time. effect:
    None for the default one (`combat.minion_effects`). triggered: something else sets the effect off, so its rate is the caller's. An effect that an action of
    the monster sets off has the time and the cooldown of that action. area: its damage over time a second, for lasts_s after a use (None: always)."""
    v = data.variety(variety)
    used = minion_effects.uses(data, model, variety)
    if effect is None:
        if used.default is None:
            raise ValueError(f"{variety}: {used.why}")
        effect = used.default
    elif effect not in v.effects or effect not in data.effects:
        raise ValueError(f"{effect} is not an effect of {variety}")
    why = "" if triggered else minion_effects.refusal(data, model, effect, variety)
    if why:
        raise ValueError(f"{effect}: {why}")
    e, timing, by = data.effects[effect], minion_effects.times(model, effect, variety) or _effect_rows(model, effect), minion_effects.tie(model, effect, variety)
    commanded, spell, lasts_ms = effect in used.commands, minion_effects.is_cast(data, model, effect), minion_effects.lasting(data, model, effect)
    over_time = lasts_ms or minion_effects.is_aura(data, model, effect)
    if spell and not minion_effects.is_spell(model, effect):  # damage over time alone
        ranges, base_crit = {}, Fraction(0)
    elif spell:  # its own base damage: neither the variety's damage percent nor added attack damage reaches it (0x266dab0)
        base, base_crit = spell_base(model, effect, level)
        ranges = {t: (Fraction(a * UNIT), Fraction(b * UNIT)) for t, (a, b) in base.items()}
    else:
        ranges, base_crit = _weapon(data, v, variety, level, m, facts, 100 + Fraction(e.base_multiplier, 100)), v.attack_crit * 100
    conv, late = _conversions(data, skill, m), []
    for st, x in e.constants + tuple(v.mods):
        for words, to in (("_damage_%_to_convert_to_", "ConvertTo"), ("_damage_%_to_gain_as_", "GainAs")):
            if words in st:
                src, dst = (k.split("_")[-1].capitalize() for k in st.split(words))
                (late if to == "ConvertTo" and st.startswith("non_skill") else conv).append((f"{'Skill' if to == 'ConvertTo' else ''}{'' if src == 'All' else src}Damage{to}{dst}", x))
    conv = conversion.after_skill(conv, late)  # the monster's own conversion takes what the skill's leaves
    if m.get("unholy_might"):
        conv.append(("DamageGainAsChaos", popups["UnholyMight"]["gain_as_chaos"]))
    ranges = conversion.apply(ranges, conv)
    own = dict(v.mods)
    inc, more = _pools(m, popups, commanded)
    inc += [own.get("damage_+%", 0), (own.get("physical_damage_+%", 0), ("physical",))]
    more += [(x, None) for st in EFFECT_MORE for x in [minion_effects.constant(e, st)] if x] + [
        (own[st], ("physical",)) for st in ("active_skill_physical_damage_+%_final",) if st in own]
    dead = m.get("no_damage") or any(x <= -100 for x, _ in more)
    scaled = {} if dead else scale(ranges, {"Spell" if spell else "Attack", "Hit"}, (), {}, increased=tuple(inc), more=tuple(more))
    ranges = {t: (rnd(Fraction(a) / UNIT), rnd(Fraction(b) / UNIT)) for t, (a, b) in scaled.items()}
    bonus = Fraction((own.get("base_critical_hit_damage_bonus", 0) + minion_effects.constant(e, "base_critical_strike_multiplier_+")) * (100 + m.base.get("crit_bonus_inc")), 10000)
    crit = CritInput(100, Fraction(0) if "global_cannot_crit" in e.implicit else base_crit * max(100 + m.get("crit_chance_inc"), 0) / 100,
                     minions.crit_multiplier(rules, data, m.base) + bonus)
    before, after, crit_pct = expected({t: (a + b) / 2 for t, (a, b) in ranges.items()}, enemy, crit, rules)
    by_cast, timed = (by.spell, by.timed) if by else (spell, spell or minion_effects.CAST_TIMED in e.implicit)
    speed, final = _speed(m, popups, by_cast) + (0 if by_cast else own.get("attack_speed_+%", 0)), by.speed if by else minion_effects.constant(
        e, "active_skill_cast_speed_+%_final" if by_cast else "active_skill_attack_speed_+%_final")
    if by is None:
        speed += minion_effects.constant(e, "skill_speed_+%") + (0 if by_cast else minion_effects.constant(e, "attack_speed_+%"))
    speed = speed * (100 + final) / 100
    if not by_cast:
        speed = speed * (100 + minions._own(v, "active_skill_attack_speed_+%_final")) / 100
    if speed <= 0:
        raise ValueError(f"the minion's {'cast' if by_cast else 'attack'} speed is not positive")
    length = animation_ms(model, variety, effect)
    base_ms = (by.ms if by else length or timing["cast_ms"]) if timed else v.attack_speed or length
    use_us = -(-Fraction((base_ms or 0) * 1000 * 100 * 100) // (speed * (100 + (0 if by_cast else timing["attack_speed_multiplier"]))))
    if not use_us and not timing["cooldown_ms"]:
        raise ValueError(f"{effect}: neither a cooldown nor a use time bounds its use")
    return {"effect": effect, "commanded": commanded, "spell": spell, "ranges": tuple(sorted((t, a, b) for t, (a, b) in ranges.items())),
            "per_hit": sum(after.values(), Fraction(0)), "crit_pct": crit_pct, "crit_multiplier": crit.multiplier, "speed_pct": speed,
            "use_us": int(use_us), "timing": timing, "rows": minion_effects.own_rows(data, effect, variety),
            "area": minion_kinds.area_dps(model, effect, level, enemy, rules, (inc, more)) if over_time and not dead else Fraction(0),
            "lasts_s": Fraction(lasts_ms, 1000) if lasts_ms else None}


def most_uses(data, hit, m):
    """(uses a second at most, cooldown in us) of one minion's effect: its cooldown with the minion's cooldown recovery (for a command, the
    command skills' too), its use time, and the limit on what it leaves behind."""
    cd = Fraction(hit["timing"]["cooldown_ms"] * 1000 * 100, max(100 + m.get("cooldown") + (m.get("command_cdr") if hit["commanded"] else 0), 1))
    if hit["timing"]["stored_uses"] == 1:  # as `timing.resolve`: a single use returns on a server tick
        cd = Fraction(-(-cd // _TICK_US) * _TICK_US)
    slowest = max(cd, Fraction(hit["use_us"]))
    most, held = 10 ** 6 / slowest, None if hit.get("gem") else minion_effects.most_per_second(data, hit["effect"])  # the hit model has a gem's own limits
    return (min(most, Fraction(held[0] * 1000, held[1])) if held else most), cd


def pools(data, variety, level, m, rules, popups, *, facts, resist=None, tankier=0, rarity="normal"):
    """`incoming.Defences` of one minion and its finals. Life: rnd((base + flat) x (100 + increased) / 100 x finals) (0x276d610); its finals
    are rounded together to a whole percent. m: with the monster's own stats (`minion_own.add`). tankier: percent of the increased life that
    lowers the damage taken instead. rarity: whose resistances the monster has (`minions.rarity`)."""
    v = data.variety(variety)
    finals = list(m.lists.get("life_final", ())) + ([popups["Gigantic"]["more_life"]] if m.get("gigantic") else [])
    base, shield = minions.base_pool(data, variety, level)
    base += m.get("life_base")
    life = max(int(rnd(Fraction(base * (100 if tankier else max(100 + m.get("life_inc"), 0)), 100) * final_percent(finals) / 100)), 1)
    if m.get("life_fixed") or m.get("life_is_one"):  # in the client's order (0x26440a0)
        life = max(base, 1) if m.get("life_fixed") else 1
    shield += int(rnd(Fraction(life * m.get("es_from_life"), 100))) + m.get("es_flat")
    armour = data.base.armour(level, v.armour + m.get("armour_ratio")) + m.get("armour_flat")
    evasion = data.base.evasion(level, v.evasion + m.get("evasion_ratio")) + m.get("evasion_flat") * (facts["evasion"] // 10) + m.get("evasion_own")
    evasion = int(rnd(evasion * max(100 + m.get("evasion_inc"), 0) / 100))
    shield, armour, evasion = 0 if m.get("no_es") else shield, 0 if m.get("no_armour") else armour, 0 if m.get("no_evasion") else evasion
    res = []
    for name, cells in v.resistances:
        el = name in minion_mods.ELEMENTS
        cap = rules.monster_max_resist + (m.get("max_resist_elemental") if el else 0) + m.get(f"max_resist_{name}")
        total = monster_resistances.percent(cells, rarity, level) + m.get("resist_all") + m.get(f"resist_{name}") + (m.get("resist_elemental") if el else 0)
        value = min(resist[name] if m.get("resist_yours") and resist else min(total, cap), incoming.MAX_RESIST)
        if value:
            res.append((name, int(value)))
    fields = minion_own.block(m)
    taken = minion_own.taken(m, tankier)
    if m.get("cannot_be_damaged"):
        taken = Fraction(0)
    if taken != 1:
        fields["taken"] = tuple((t, float(taken)) for t in incoming.TYPES)
    if m.get("reduction"):
        fields["reduction"] = min(m.get("reduction"), 100)
    if m.get("taken_as_lightning"):
        fields["taken_as"] = (("physical", (("lightning", min(m.get("taken_as_lightning"), 100)),)),)
    return incoming.mitigated(incoming.Defences(life, shield, armour, evasion, tuple(res)), **fields)


def recovery_rates(p, m, facts):
    """(regeneration a second, its recovery rate factor, self inflicted burn a second) of one minion."""
    recovery = Fraction(0 if m.get("no_recovery") else max(100 + m.get("recovery_inc"), 0), 100)
    regen = (Fraction(p.life * m.get("regen_pct_minute"), 6000) + Fraction(m.get("regen_minute"), 60)
             + Fraction(facts["max_life"] * m.get("regen_yours_minute"), 6000) + Fraction(facts["max_life"] * m.get("regen_yours_second"), 100))
    burn = Fraction(p.life * m.get("burn_pct_minute"), 6000) * Fraction(100 - dict(p.resistances).get("fire", 0), 100)
    return regen, recovery, Fraction(0) if m.get("cannot_be_damaged") else burn


def lasts(p, m, hit, rules, facts):
    """Seconds one minion lasts when every hit of `hit` goes to it, with its regeneration, recoup and self inflicted burn (None: longer
    than LONG_S, or the hit has no rate), and the report."""
    regen, recovery, burn = recovery_rates(p, m, facts)
    one = incoming.taken_per_hit(p, hit, rules=rules)
    rep = {"life": p.life, "energy_shield": p.energy_shield, "armour": p.armour, "evasion": p.evasion, "resistances": p.resistances,
           "taken_per_hit": one.expected, "regeneration_per_s": regen * recovery, "burn_per_s": burn}
    if m.get("cannot_die") or m.get("cannot_be_damaged"):
        return None, {**rep, "hits": inf, "seconds": inf}
    if not hit.hit_rate:
        return None, {**rep, "hits": incoming.survival(p, hit, 1.0, rules=rules).hits, "seconds": None}
    recoup = Fraction(one.expected).limit_denominator(10 ** 6) * Fraction(hit.hit_rate).limit_denominator(10 ** 6) * m.get("recoup") / 100
    rates = {"life": float((regen + recoup) * recovery - burn), "mana": 0.0, "energy_shield": 0.0}
    if one.expected <= 0 and rates["life"] >= 0:
        return None, {**rep, "hits": inf, "seconds": inf}
    if one.expected <= 0:
        died = p.life / -rates["life"]
    else:
        died = leech.survives(p, hit, rules, LONG_S, rates)["died_at_s"]
    return died, {**rep, "hits": inf if died is None else died * hit.hit_rate, "seconds": inf if died is None else died}


def uptime(count, kill_s, revive_s=None, extra_s=0.0, duration_s=None):
    """Average share of `count` minions alive while an enemy kills one every `kill_s` seconds. Reviving minions share the client's timer: the
    nth death since it started adds revive_s / n, and all come back when it ends, which starts the next cycle. The others are lost until the
    skill is used again after `duration_s` (`_again_s`; None: for good, so the share is that of the time until the last dies). extra_s: seconds a minion
    goes on after its life reaches 0."""
    if kill_s is None or count < 1:
        return 1.0
    if revive_s is None:
        if not duration_s:
            return 0.0
        return sum(min((k + 1) * kill_s + extra_s, duration_s) for k in range(count)) / (count * duration_s)
    end, deaths = kill_s + extra_s + revive_s, [kill_s]
    while len(deaths) < count:
        at = kill_s * (len(deaths) + 1)
        if at >= end:
            break
        deaths.append(at)
        end += revive_s / len(deaths)
    alive = sum(min(d + extra_s, end) for d in deaths) + (count - len(deaths)) * end
    return alive / (count * end)


def _again_s(stats, casts_s):
    """Seconds between two uses of a skill whose minions do not come back: its duration without the player's modifiers, or the shorter time its minions
    act (casts_s, None: all the time). Neither a longer nor a shorter duration changes how often the player replaces the ones that died."""
    plain = Fraction(-(-stats["base_skill_effect_duration"] // minions.TICK_MS) * minions.TICK_MS, 1000)
    return plain if casts_s is None else min(plain, casts_s)


# The player ----------------------------------------------------------------------------------------------------------------------------------

def player_life(p, hit, rules, share=0, pool=0, revive_s=None):
    """Seconds until the player dies when `share` percent of each hit is taken from a companion's `pool` of life before the player; a dead
    companion is back after revive_s. None: longer than LONG_S."""
    inc = incoming.taken_per_hit(p, hit, rules=rules)
    chance = (1 - inc.evade_chance / 100) * inc.damage_chance / 100
    if not hit.hit_rate or chance <= 0:
        return None
    dt = 1 / (hit.hit_rate * chance)
    taken = {k: v for k, v in inc.taken.items() if v > 0}
    total = sum(taken.values())
    if not total:
        return None
    life, shield, mana = float(p.life), float(p.energy_shield), [float(p.mana)] if p.mana_share else None
    buffer, back, t = float(pool), None, 0.0
    while t < LONG_S:
        t += dt
        if back is not None and t >= back:
            buffer, back = float(pool), None
        moved = min(total * min(share, 100) / 100, buffer) if buffer > 0 else 0.0
        buffer -= moved
        if pool and buffer <= 0 and back is None and revive_s:
            back = t + revive_s
        life, shield, _ = incoming._reduce(life, shield, {k: v * (1 - moved / total) for k, v in taken.items()}, mana,
                                            incoming._opt(p, "bypass", ()))
        if life <= 0:
            return t
    return None


_DURATION_INC = tuple(k for k in curses.SKILL_INC if not k.startswith("curse_"))


def skill_duration(base_ms, rows, types, facts, counts, increased=0):
    """(milliseconds, rows read, rows skipped) of a skill duration: (base + added) x (100 + increased + V) / 100 x F, rounded, with V the
    skill effect duration (0x27313e0, floored) and F its finals (0x2732510), as `combat.curses` reads them. `increased` is the duration
    stat of the thing the skill makes (minions 0x276aad0, shades 0x272e150), added to V."""
    known = {**facts, **counts}
    extra, used = curses._per(rows, "B", known)
    v, got = curses.total(rows, _DURATION_INC + ((curses.CHAOS_DURATION,) if "Chaos" in types else ()))
    per, more = curses._per(rows, "V", known)
    used = used + got + more
    final = curses._product(rows, curses.SKILL_FINAL, used)
    skipped = [(s, st, x, f"needs the count {curses.PER[st][1]!r}, which the minion score does not take") for s, st, x in rows
               if x and st in curses.PER and curses.PER[st][0] in "VB" and curses.PER[st][1] not in known]
    total = Fraction((base_ms + extra) * max(100 + increased + max(v + per, curses.V_FLOOR), 0), 100) * max(100 + final, 0) / 100
    return int(rnd(total)), used, skipped


def _with_supports(model, rows, supports):
    return rows + [(f"support:{e}", st, v) for e in supports for st, v in sorted(model["supports"].get(e, {}).items())]


def shades(data, model, scenario, rows, p, hit, rules, facts, helmet):
    """The build's shades: limit (0x272e6e0), life (0x272e430), lifetime (0x272e150), and how many of the enemy's hits they take. The client
    text says enemies cannot tell a shade from the player, so each of the player and the living shades is hit equally often."""
    skill_id, level, supports = scenario.shades
    skill = data.skill(skill_id)
    if "CreatesShades" not in skill.types:
        raise ValueError(f"{skill_id} does not create shades")
    stats = {**dict(skill.constants), **dict(dict(skill.level_stats).get(level, ()))}
    m = minion_mods.read(data, model, skill, rows, supports, facts, scenario.conditions, scenario.counts, stats)
    if not m.get("shade_base_life"):
        raise ValueError(f"{skill_id}: no shade life at gem level {level}")
    limit = max(model["constants"]["BaseMaximumNumberOfShadesLimit"] + m.get("shade_limit"), 0)
    life = max(int(rnd(Fraction(m.get("shade_base_life") * max(100 + m.get("shade_life_inc"), 0), 100)
                       * final_percent(m.lists.get("shade_life_final", ())) / 100)), 1)
    base_ms = (stats.get("base_skill_effect_duration") or model["constants"]["BaseShadeLifetimeMs"]) + stats.get("shade_base_idle_lifetime_ms_+", 0)
    lifetime = None
    if not m.get("shade_no_expiry"):
        ms, used, skipped = skill_duration(base_ms, _with_supports(model, rows, supports), skill.types, facts, scenario.counts, m.get("shade_duration_inc"))
        lifetime = Fraction(ms, 1000)
        m = replace(m, consumed=m.consumed + tuple(used), skipped=m.skipped + tuple(skipped))
    shade_res = min(m.get("shade_resist"), rules.monster_max_resist)
    res = tuple((e, shade_res) for e in minion_mods.ELEMENTS) if shade_res else ()
    immune = not helmet and any(st == "shades_cannot_be_damaged_by_enemies_while_no_helmet" and v for _, st, v in rows)
    one = incoming.taken_per_hit(incoming.Defences(life, 0, 0, 0, res), hit, rules=rules).expected
    each = inf if immune or one <= 0 else float(-(-Fraction(life) // Fraction(one).limit_denominator(10 ** 9)))
    return m, {"limit": limit, "life": life, "lifetime_s": lifetime, "hits_each": each}


def with_shades(seconds, hit_rate, rep):
    """The player's time to death with the shades of `rep` made once: until a shade has taken `hits_each` hits or its lifetime ends the
    enemy's hits are spread evenly over the player and the shades."""
    if seconds is None or not rep["limit"] or not hit_rate:
        return seconds
    n = rep["limit"]
    own = seconds * hit_rate  # hits aimed at the player until it dies
    each = min(rep["hits_each"], own)
    extra = n * each / hit_rate
    if rep["lifetime_s"] is not None:
        extra = min(extra, float(rep["lifetime_s"]) * n / (n + 1))
    return seconds + extra


# The score -----------------------------------------------------------------------------------------------------------------------------------

def _facts(scorer, build):
    """(defences() of the build, the facts minion stats scale with)."""
    d = defences(scorer.index, build.class_name, build.level, tuple(build.nodes), tuple(build.items), scorer.passives, scorer.gear,
                 build.resistance_penalty, build.rewards, scorer.weapons, scorer.armour, build.conditions, dict(build.counts), tuple(build.jewels),
                 scorer.replay.jewel_index, scorer.replay.keystone_index, scorer.replay.round3, tuple(build.choices), build.ascendancy,
                 item_quality=scorer.replay.item_quality, defence_stats=bool(getattr(scorer.replay, "defence_stats", False)), rules=scorer.rules,
                 hit_rules=getattr(scorer.replay, "hit_rules", False), extra_rows=coins.life_rows(build.extra_stats))
    a = d["attributes"]
    return d, {"max_life": int(d["Life"]), "strength": int(a["Str"]), "dexterity": int(a["Dex"]), "intelligence": int(a["Int"]),
               "evasion": int(d["Evasion"])}


def _limit(m, named, limit):
    """trunc((base + limit modifiers + temporary minion limit) x (100 + increased limit) / 100); `named` is the client's limit stat."""
    if limit is None or not limit:
        return limit
    if named in minion_mods.TEMPORARY_LIMITS:
        limit += m.get("temporary_limit")
    return max(floor(Fraction(limit * max(100 + m.get("limit_inc"), 0), 100)), 0)


ALLOWED = ("number_of_dead_ringers_allowed", "number_of_meta_demon_caster_allowed", "base_number_of_verisium_octopus_minions_allowed",
           "maximum_hatching_elementals_allowed")  # limits a skill states itself, for minions without a limit stat of their type
PACKS = frozenset(("WolfPackPlayer", "HyenaCacklePlayer", "WerewolfPackPlayer"))  # their companions do not count one by one


def _check_count(scorer, build, d, skill, gem_level, stats, summon, limit, count, declared, notes, rows=(), reserved=None):
    """Refuses a count above what the build can have: the limit, or what the skill allows, and for minions that reserve Spirit what the free
    Spirit pays (without the supports' multipliers). Companions have the client's limit (`minions.companion_limit`). With none of these it is the number one use makes; a timed minion is then not bounded.
    A default count (not `declared`) without the Spirit is scored with a note. reserved: {summon skill: Spirit} of other minions of the scenario, which
    replaces what the build itself reserves for them. Returns the Spirit of the count."""
    if limit is None:
        limit = next((stats[k] for k in ALLOWED if k in stats), None)
    if limit is None and "Companion" in skill.types and skill.id not in PACKS:
        limit = minions.companion_limit(rows, client_build.is_new(scorer.minion_model.get("sources")))
    if limit is not None and count > limit:
        raise ValueError(f"count {count} is above the limit of {limit} active minions")
    if summon.spirit and scorer.spirit is not None:
        rep = scorer._spirit(build, d)
        others = reserved or {}
        free = rep["pool"] - sum(e["reserved"] for e in rep["skills"] if e["effect"] != skill.id and e["effect"] not in others) - sum(others.values())
        need = spirit.reserve_one(scorer.spirit, spirit.Reserve(skill.id, gem_level, minions=count), scorer._buff_raw(build), max_life=d["Life"])[1]
        if count and need > free:
            why = f"count {count} reserves {need} Spirit and the build has {free} free"
            if declared:
                raise ValueError(why)
            notes.append(why)
        return need if count else 0
    elif limit is None and count > summon.initial:
        if summon.spirit:
            notes.append(f"count {count} is not checked: these minions reserve Spirit and the Spirit pool needs the spirit snapshot")
        elif summon.duration_us is not None:
            notes.append(f"count {count} is not checked: the client states no limit for these timed minions")
        else:
            raise ValueError(f"count {count} is above the {summon.initial} one use makes")
    return 0


def _limit_name(data, skill, stats):
    names = {k: stat for stat, _ in data.minion_types.values() if stat for k in (stat, "base_" + stat)}
    return next((names[k] for k in stats if k in names), None)


def score_minions(scorer, build, enemy, scenario):
    """See the module text. A build or scenario the model cannot read is refused with the reason; what a part of the result lacks is in
    `notes`."""
    data, model = scorer.minions, scorer.minion_model
    if any(x is None for x in (data, model, scorer.minion_monsters, scorer.minion_skills, scorer.ailments, scorer.elemental, scorer.stun)):
        raise ValueError("score_minions needs the minions, minion_model, minion_monsters, minion_skills, ailments, elemental and stun snapshots")
    if not isinstance(scenario, Scenario):
        raise TypeError("scenario must be a minion_score.Scenario")
    rule = scorer.rule + SUFFIX
    if build.level_final:  # the level stats of the build and the supports are read here, on `Scenario.gem_level`
        return MinionScore("refused", ("the build comes from score_gems: give the build before it, the minion score adds the gem levels itself",),
                           rule=rule)
    try:
        if scenario.clerics is not None:
            if any(b.effect in offerings.READ for b in build.buffs):
                raise ValueError("Scenario.clerics together with offerings is not modeled")
            from . import cleric_score
            out = cleric_score.score(scorer, build, enemy, scenario, data, model, rule + "+clerics")
        elif any(b.effect in offerings.READ for b in build.buffs):
            from . import offering_score
            out = offering_score.score(scorer, build, enemy, scenario, data, model, rule)
        else:
            out = _score(scorer, build, enemy, scenario, data, model, rule)
    except ValueError as exc:
        return MinionScore("refused", (str(exc),), rule=rule)
    return replace(out, digest=content_hash(out.as_dict()))


def modifiers_of(data, model, skill, rows, supports, facts, scenario, gem_level, conditions=None):
    """(level, `minion_mods.Mods`, the skill's stats) of a minion skill at `gem_level` plus the gem levels the build adds."""
    conditions = scenario.conditions if conditions is None else conditions
    stacks = scenario.counts.get("puppet_master", 0)

    def at(level):
        stats = {**dict(skill.constants), **dict(dict(skill.level_stats).get(level, ())), **{k: 1 for k in skill.implicit}}
        got = minion_mods.read(data, model, skill, rows, supports, facts, conditions, scenario.counts, stats)
        pm = model["popups"]["PuppetMaster"]
        scaled = Fraction(100 + got.get("puppet_effect"), 100)
        got.sums.update(puppet_stacks=min(stacks, pm["maximum_stacks"] + got.get("puppet_max")), souls=min(scenario.counts.get("souls", 0),
                        model["popups"]["SoulEater"]["maximum_souls"]), puppet_damage=floor(pm["command_damage"] * scaled),
                        puppet_speed=floor(pm["minion_speed"] * scaled))
        return got, stats

    level = gem_level + at(gem_level)[0].get("gem_levels")
    return (level, *at(level))


def _score(scorer, build, enemy, scenario, data, model, rule, state=None):
    popups, rules, notes, state = model["popups"], scorer.rules, [], state or Held()
    conditions = scenario.conditions | state.conditions
    skill = data.skill(scenario.skill)
    rows = list(scorer.raw_stats(build)) + [tuple(r) for r in scenario.stats]
    d, facts = _facts(scorer, build)
    gem_level, m, stats = modifiers_of(data, model, skill, rows, scenario.supports, facts, scenario, scenario.gem_level, conditions)
    if minion_own.TOTEM_LIFE in stats:
        m = minion_own.totem_life(m, _with_supports(model, rows, scenario.supports))
    level = _level(data, build, stats, gem_level)
    summon = minions.summon(data, skill.id, gem_level, m.base)
    limit = _limit(m, _limit_name(data, skill, stats), summon.limit)
    count = scenario.count if scenario.count is not None else limit if limit is not None else summon.initial
    if type(count) is not int or count < 0:
        raise ValueError("count must be a whole number")
    state.seen["spirit"] = _check_count(scorer, build, d, skill, gem_level, stats, summon, limit, count, scenario.count is not None, notes, rows, state.reserved)
    for effect in scenario.supports:
        if effect not in model["supports"]:
            notes.append(f"{effect}: no stat of it is read")
    duration, timed = None, ([], [])
    if summon.duration_us is not None and "no_minion_duration" not in stats:
        ms, *timed = skill_duration(stats["base_skill_effect_duration"], _with_supports(model, rows, scenario.supports), skill.types, facts,
                                    scenario.counts, m.get("duration_inc"))
        duration = Fraction(-(-ms // minions.TICK_MS) * minions.TICK_MS, 1000)
        if duration <= 0:
            count = 0
            notes.append("the minions' duration is 0: none is active")
    revive = None
    if summon.resummons:
        ot = model["ot"]
        base_ms = ot["global_companion_resummon_time_ms"] if "Companion" in skill.types else ot["global_resummon_time_ms"]
        revive = Fraction(base_ms, 1000) * 100 / max(100 + m.get("revive_speed"), 1)
    more = Fraction(1)
    for x in _damage_mores(m) + list(m.lists.get("basic_final", ())) + ([popups["Gigantic"]["more_damage"]] if m.get("gigantic") else []):
        more *= Fraction(max(100 + x, 0), 100)
    factors = {"damage": Fraction(max(100 + m.get("damage_inc"), 0), 100) * more, "attack_speed": Fraction(100 + m.get("attack_speed_inc"), 100),
               "life": Fraction(100 if stats.get(minion_own.TANKINESS) else max(100 + m.get("life_inc"), 0), 100) * final_percent(
                   list(m.lists.get("life_final", ())) + ([popups["Gigantic"]["more_life"]] if m.get("gigantic") else [])) / 100}

    # the player's own part: its score with the stats that depend on minions
    tags = _tags(scorer, build)
    probe = {}
    community = scorer._score(build, enemy, probe)
    average = None
    if minion_kinds.EYES in stats and count:
        if scenario.count is None:
            average = _eyes(scorer, build, enemy, scenario, data, model, rule, community, float(duration), limit, notes)
            count = ceil(average)
        else:
            notes.append(f"{count} Foul Eyes are declared, not worked out from the hits that make them")
    counts = {"active_minions": count, **scenario.counts}
    # a stat whose words the build declares is already in that score: counted once
    held = {source for source, name, kind, _ in community.applied if (name, kind) == ("Damage", "INC")}
    applied = {(src, st) for src, st, _ in rows if _scored_source(src) in held and minion_mods.PLAYER_WORDS.get(st) in build.conditions | set(dict(build.counts))}
    inc, p_used, p_skipped, sharing = minion_mods.player_rows(rows, conditions, counts, "Attack" in tags, "Spell" in tags, applied)
    if "minion" in sharing or ("companion" in sharing and "Companion" in skill.types):
        inc += m.get("damage_inc")
    inc += state.spell_inc if "Spell" in tags else 0
    for name, more_ in state.sums.items():  # after the sharing: a buff on the minions is not one of the player's minion modifiers
        m.sums[name] = m.sums.get(name, 0) + more_
    there = Fraction(count) if average is None else average
    there = there if state.minions is None else min(state.minions, there)
    if inc:
        probe = {}
        community = scorer._score(replace(build, extra_increased=tuple(build.extra_increased) + ((inc, None),)), enemy, probe)
    own = community.dps if community.status == "scored" else None  # before the command's use time and the damage the enemy takes
    if own is None:
        notes.append("the player's own skill is not scored: " + "; ".join(community.reasons))

    # the variety: declared, or the one the client names for the skill
    _declared(scorer.minion_monsters, skill, scenario)
    variety = _monster(scorer.minion_monsters, skill, scenario, build, data)
    data, model = scorer.minion_skills.extend(scorer.minion_monsters.extend(data), model)
    pool = hit = died = plan = None
    report, ail, effects, command = None, {}, None, None
    minion_hit = ailment_dps = busy = Fraction(0)
    taken, output = Fraction(1), Fraction(1)
    enemy_hit = enemy.hit
    if variety is None:
        chosen = scorer.minion_monsters.choices(skill)
        notes.append(f"{skill.id}: its monster is one of {len(chosen)} the client allows; declare Scenario.variety" if chosen else
                     f"{skill.id}: the client names no variety for it; declare Scenario.variety for the minions' damage and survival")
    else:
        common = dict(skill=skill, facts=facts, popups=popups)
        resist = {k.lower(): v["capped"] for k, v in d["resistances"].items()}
        mine = _own(scorer.minion_monsters, skill, scenario, variety, m, stats, notes)
        pool = pools(data, variety, level, mine, rules, popups, facts=facts, resist=resist, tankier=stats.get(minion_own.TANKINESS, 0), rarity=minions.rarity(skill))
        notes += _rarity_note(data.variety(variety), skill, level)
        if skill.minion_type == "BeastCompanion" and any(st == UNIQUE_BEASTS for _, st, _ in rows):
            notes.append(f"{UNIQUE_BEASTS}: not read: a unique beast would have the resistances of a unique monster, not of a rare one")
    if not count:
        notes.append("no minion is active: only the player is scored")
        variety = pool = None
    if variety is not None:
        plan = _plan(scorer, enemy, scenario, m, data, model, variety, level, rules, common, there, own, community.rate, notes, state.free, stats, rows, revive)
    if plan is not None:
        hit = plan.default
        ignite = _life_ignite(scorer, m, pool, enemy) if count and pool is not None else None
        plan.ignite = ignite
        if there:
            plan.choose(skill)
        best = plan.at(plan.rates)
        _, minion_hit, ailment_dps, busy, ail, (effects, taken, output) = best
        if plan.commands and count:
            command = plan.report(best[0])
        spells = sorted({h["effect"] for h, r in plan._kinds(plan.rates) if r > 0 and h["spell"] and not h.get("gem")}) if scorer.minion_monsters.choices(skill) else ()
        if spells:
            notes.append(f"{', '.join(spells)}: scored with the monster's own spell damage. The client's code scales no spell as a minion's; if the server does, "
                         f"its hits are {float(spell_factor(data, scorer.minion_skills, level)):.2f} times these at this level")
        if scenario.enemy_level is None and count and (hit or minion_hit):
            notes.append("enemy_level is not declared: ignite, shock, chill, freeze and stun of the minions' hits are left out")
        if enemy_hit.hit_rate and output != 1:
            enemy_hit = replace(enemy_hit, hit_rate=max(float(enemy_hit.hit_rate * output), 1e-9))
    if variety is not None:
        state.seen.update(pool=pool, mine=mine, hit=minion_own.on_minion(mine, enemy_hit), variety=variety, level=level, resist=resist, data=data,
                         tankier=stats.get(minion_own.TANKINESS, 0), rarity=minions.rarity(skill))
        died, survival = lasts(pool, mine, minion_own.on_minion(mine, enemy_hit), rules, facts)
        report = {"variety": variety, "level": level, "survival": survival}
        if hit:
            report.update(effect=hit["effect"], ranges=hit["ranges"], per_hit=hit["per_hit"], crit_pct=hit["crit_pct"],
                          crit_multiplier=hit["crit_multiplier"], attack_s=Fraction(hit["use_us"], 10 ** 6))
        if plan is not None and plan.others():
            report["own_effects"] = plan.others()
        if plan is not None and plan.steady:  # effects used once a minion, whatever its speed
            report["steady_effects"] = [{"effect": h["effect"], "per_hit": h["per_hit"], "uses_per_s": r} for h, r in plan.steady]

    me = probe.get("pools")
    if me is None:
        res = tuple((k.lower(), v["capped"]) for k, v in d["resistances"].items() if v["capped"])
        me = incoming.mitigated(incoming.Defences(int(d["Life"]), int(d["EnergyShield"]), int(d["Armour"]), int(d["Evasion"]), res),
                                **{**(d["mitigation"]["fields"] if "mitigation" in d else {}), **d.get("rolls", {})})
        if d.get("keystones", {}).get("immune"):
            me = incoming.immune(me, tuple(d["keystones"]["immune"]))
    on_me = replace(probe.get("enemy_hit", enemy.hit), hit_rate=enemy_hit.hit_rate)
    alone = player_life(me, replace(on_me, hit_rate=enemy.hit.hit_rate), rules)
    share = m.get("damage_share") if pool is not None and count else 0
    shared = player_life(me, on_me, rules, share, pool.life if share else 0, None if revive is None else float(revive))
    shade_rep = shade_mods = None
    if scenario.shades is not None:
        helmet = any(it["slot"] == "Helmet" for it in build.items)
        shade_mods, shade_rep = shades(data, model, scenario, rows, me, on_me, rules, facts, helmet)
        shared = with_shades(shared, on_me.hit_rate, shade_rep)
    player_dps = None if own is None else own * (state.free - busy)
    player = {"time_to_death_alone": alone, "time_to_death": shared, "companion_share_pct": share, "increased_damage": inc,
              "survives": shared is None or shared >= enemy.window_s, "window_s": enemy.window_s}

    minion_dps = dps = attacked = per_summon = None
    if not count:
        minion_dps, dps = Fraction(0), player_dps or Fraction(0)
        attacked = dps
    if variety is not None:
        extra = Fraction(m.get("last_gasp_ms"), 1000)
        active, casts_s = duration, None
        if plan is not None and plan.kind.casts and hit:  # a minion that goes after so many uses
            casts_s = Fraction(plan.kind.casts * hit["use_us"], 10 ** 6)
            active = min(duration, casts_s)
            notes.append(f"each minion acts {plan.kind.casts} times at most, {float(active):.2f} s of its {float(duration):.2f} s: the dps is that of the time they act")
        again = None if active is None else float(_again_s(stats, casts_s))
        up = minion_kinds.between(there if average else count, lambda n: uptime(n, died, None if revive is None else float(revive), float(extra), again))
        report["uptime_attacked"] = up
        state.seen.update(died=died, up=up, extra=float(extra), again=again)
    if plan is not None:
        minion_dps = minion_hit * taken + ailment_dps
        dps = minion_dps + (player_dps or 0) * taken
        attacked = minion_dps * Fraction(up).limit_denominator(10 ** 9) + (player_dps or 0) * taken
        if duration is not None and count:
            per_summon = minion_dps / (average or count) * active
    elif count and player_dps is not None:
        dps = player_dps
        notes.append("dps is the player's own part only")
    consumed = {tuple(c) for c in list(m.consumed) + timed[0] + p_used + (list(shade_mods.consumed) if shade_mods else [])}
    unused = {c for c in consumed if scenario.shades is None and _shade_stat(c[1])}
    skipped = {tuple(s) for s in list(m.skipped) + timed[1] + p_skipped} | {(*c, "needs Scenario.shades") for c in unused}
    consumed -= unused
    notes += ["each use of a minion's effect hits the target once: area overlap, more projectiles, stages, movement and pathing are not modeled", "the minions always attack the one target in range"]
    return MinionScore("scored", (), dps, player_dps, minion_dps, attacked, report, count, limit, duration, per_summon, revive, summon.spirit,
                       factors, ail or None, effects, command, player, shade_rep, tuple(sorted(consumed, key=str)), tuple(sorted(skipped, key=str)), tuple(notes), rule)


def _eyes(scorer, build, enemy, scenario, data, model, rule, community, duration_s, limit, notes):
    """The average number of Foul Eyes while the target, a rare or unique enemy, is hit by the player, the Lightless Stalker and the Eyes (`minion_kinds.eyes`)."""
    alone = replace(scenario, commands=(), command=None, command_skill=None, force_command=False, shades=None, variety=None)
    stalker = _score(scorer, build, enemy, replace(alone, skill=minion_kinds.STALKER, count=None), data, model, rule)
    eye = _score(scorer, build, enemy, replace(alone, count=1), data, model, rule)
    made = dict(data.skill(minion_kinds.STALKER).constants)
    mine = float(community.rate * community.hit_pct / 100) if community.status == "scored" else 0.0
    others, own = mine + float(stalker.count / stalker.minion["attack_s"]), float(1 / eye.minion["attack_s"])
    power = scenario.counts.get(minion_kinds.POWER, 0)
    n = minion_kinds.eyes(made, duration_s, limit, others, own, power)
    less = minion_kinds.eyes(made, duration_s, limit, others, 0.0, power)
    notes.append(f"{float(n):.1f} Foul Eyes on average, of {limit} at most, on a rare or unique enemy under the Stalker's gaze (assumption): made by the {others:.2f} hits a second of the "
                 f"player and the Stalker, by the Eyes' own hits and by {power} Power killed a minute (count {minion_kinds.POWER!r}). If the game does not count the Eyes' own hits: {float(less):.1f}")
    return Fraction(n).limit_denominator(10 ** 9)


def _plan(scorer, enemy, scenario, m, data, model, variety, level, rules, common, count, own, player_rate, notes, free, stats, rows, revive=None):
    """The `Plan` of the minions, or None with the reason in `notes` when their damage cannot be read."""
    skill, popups, gems = common["skill"], common["popups"], None
    if scenario.worn and skill.id not in minion_gem_score.WORN:
        raise ValueError(f"{skill.id}: its minion wears nothing the player gives it, only {' and '.join(sorted(minion_gem_score.WORN))} do")
    if skill.id in scorer.minion_skills.users:
        inc, more = _pools(m, popups)
        if m.get("unholy_might"):
            m.sums["unholy_might_gain"] = popups["UnholyMight"]["gain_as_chaos"]
        try:
            *gems, said = minion_gem_score.hits(scorer, enemy, scenario, skill, variety, level, m, stats, data, (tuple(x if isinstance(x, tuple) else (x, None) for x in inc),
                                                tuple(more)), lambda spell: _speed(m, popups, spell) + (0 if spell else dict(data.variety(variety).mods).get("attack_speed_+%", 0)),
                                                common["facts"])
        except ValueError as exc:
            notes.append(f"the damage of {skill.id} is not scored: {exc}")
            return None
        notes += said
    elif scenario.sockets:
        raise ValueError(f"{skill.id}: its minion uses no gems of the player")
    why = "" if gems is not None else minion_effects.silent(data, model, variety)
    if why:
        notes.append(f"{variety}: its damage is not scored: {why}")
        return None
    try:
        kind = minion_kinds.of(data, model, skill, level, stats, rows, scenario, enemy, rules, _pools(m, popups), count, scorer.minion_skills.flock_limit)
    except minion_kinds.Refused:
        raise
    except ValueError as exc:
        notes.append(f"the damage of {skill.id} is not scored: {exc}")
        return None
    notes += kind.notes
    if gems is None and kind == minion_kinds.PLAIN:
        try:
            kind = _once(minion_effects.uses(data, model, variety), variety, scenario, count, revive, stats, lambda effect: attack(
                data, model, variety, level, m, enemy.enemy, rules, effect=effect, triggered=True, **common))
        except ValueError as exc:
            notes.append(f"{variety}: its damage is not scored: {exc}")
            return None
        notes += kind.notes
    return Plan(scorer, enemy, scenario, m, data, model, variety, level, rules, common, count, own, player_rate, notes, free, gems, kind)


def _once(used, variety, scenario, count, revive, stats, hit):
    """The `Kind` of a monster without an effect it uses over and over. It deals damage only as it dies: once a life, all of them together, and they come back when
    the timer they share ends (`uptime`: the n-th death adds revive / n), or with the next use of the skill. Or nothing in the client says when its effect goes
    off: the count `effect_uses_per_minute` does."""
    if used.asked:
        rate = scenario.counts.get(minion_kinds.USES)
        if rate is None:
            raise ValueError(f"nothing in the client says how often {used.asked} goes off: declare the count {minion_kinds.USES!r}, the uses of one minion")
        return minion_kinds.Kind(used.asked, Fraction(rate, 60) * count, notes=(f"{used.asked}: used {rate} times a minute by each minion, as declared",))
    if used.last is None or not count:
        return minion_kinds.PLAIN
    use_s = Fraction(hit(used.last)["use_us"], 10 ** 6)
    if revive is not None:
        cycle = use_s + revive * sum(Fraction(1, k + 1) for k in range(int(count)))
        said = f"back after the {float(revive):.2f} s they share"
    elif "base_skill_effect_duration" in stats:
        cycle = _again_s(stats, None)
        said = "gone until the skill is used again, after its duration"
    else:
        raise ValueError(f"it dies with {used.last}, and nothing brings it back")
    return minion_kinds.Kind(used.last, count / cycle, notes=(f"{used.last}: {variety} only deals damage as it dies. Each minion does so as soon as it can (assumption) and is {said}",))


def spell_factor(data, skills, level):
    """The client's minion damage over its monster damage of a level: what a spell of a chosen monster would gain if the game scaled it as an attack."""
    return minions._level_row(data, level).minion_damage / skills.monster_damage[level - 1]


def _level(data, build, stats, gem_level):
    """The minion's level: the client's gem level scaling, or what the skill says instead."""
    if minion_own.LEVEL_OF_PLAYER in stats:
        return max(build.level - 1, 1)  # as 0x547fe0
    return stats.get(minion_own.LEVEL) or minions.minion_level(data, gem_level)


def _monster(monsters, skill, scenario, build, data):
    """The variety of the minion: the declared one, the one the client names for the skill, or the one of the player's class. A skill whose
    monster is chosen or drawn takes only a monster the client allows for it, any other skill only a player summoned variety (`data`: without
    the monsters that are chosen). None when it has to be declared."""
    allowed, variety = monsters.choices(skill), scenario.variety
    if not allowed:
        if variety is not None:
            data.variety(variety)
        return variety or data.variety_of(skill.id)
    if skill.minion_type == "DeadRinger":
        mine = monsters.dead_ringers.get(build.class_name)
        if variety not in (None, mine):
            raise ValueError(f"{variety} is not the monster {skill.id} makes for the class {build.class_name}")
        return mine
    if skill.minion_type == "SpectreMinion":
        variety = monsters.spectre_overrides.get(variety, variety)
    if variety is not None and variety not in allowed:
        raise ValueError(f"{variety} is not a monster {skill.id} can have")
    return variety


def _declared(monsters, skill, scenario):
    """Refuses kept modifiers and equipment the skill's minion cannot have, whether or not its monster is known."""
    kept = scenario.kept_mods
    if kept:
        if not monsters.keeps_mods(skill):
            raise ValueError(f"{skill.id}: its minion keeps no modifiers of a rare monster")
        if len(kept) > KEPT or len(set(kept)) < len(kept):
            raise ValueError(f"kept_mods: at most {KEPT}, each once")
        for name in kept:
            if name not in monsters.kept_mods:
                raise ValueError(f"unknown kept modifier {name!r}")
        if scenario.variety is None:
            raise ValueError("kept_mods need Scenario.variety, the monster that kept them")
    if scenario.equipment:
        if skill.minion_type != "MercenaryCompanion":
            raise ValueError(f"{skill.id}: its minion has no equipment")
        unknown = sorted({st for st, _ in scenario.equipment} - set(minion_own.READS))
        if unknown:
            raise ValueError("equipment: not read: " + ", ".join(unknown))


def _rarity_note(v, skill, level):
    """A note when the resistances of the monster depend on its rarity: which one is read and why."""
    read = minions.rarity(skill)
    rows = [(name, [monster_resistances.percent(cells, r, level) for r in monster_resistances.RARITIES]) for name, cells in v.resistances]
    differ = [f"{name} {'/'.join(map(str, x))}" for name, x in rows if len(set(x)) > 1]
    why = "the skill captures a rare monster" if read == "rare" else "a choice: the client states no rarity for a summoned monster"
    return [f"{v.id}: its resistances differ per rarity ({', '.join(differ)} as {'/'.join(monster_resistances.RARITIES)}); {read} is read, {why}"] if differ else []


def _own(monsters, skill, scenario, variety, m, stats, notes):
    """`m` with the stats the minion has of its own: its monster's, the modifiers it kept, its equipment, and those the skill gives it."""
    own = monsters.own.get(variety)
    why = "it is not in the monster snapshot" if own is None else minion_own.refusal(own)
    if why:
        raise ValueError(f"{variety}: {why}")
    out = list(own) + [(st, stats[st]) for st in ("base_strength", "additional_all_attributes") if st in stats]
    left = {minion_own.LEFT_OUT[st] for st, _ in own if st in minion_own.LEFT_OUT}
    notes += [f"{variety}: not read, so it lasts longer than this: {what}" for what in sorted(left)]
    if variety in monsters.stances:
        notes.append(f"{variety}: scored without a stance; one changes " + ", ".join(monsters.stances[variety]))
    if monsters.keeps_mods(skill) and not scenario.kept_mods:
        notes.append("no kept_mods are declared: the rare monster is scored without the modifiers it kept")
    for name in scenario.kept_mods:
        rest = [st for st, _ in monsters.kept_mods[name] if st not in minion_own.READS]
        out += [(st, v) for st, v in monsters.kept_mods[name] if st in minion_own.READS]
        if rest or not monsters.kept_mods[name]:
            notes.append(f"{name}: not read: " + (", ".join(rest) or "its effect, which is a skill of the monster"))
    out += scenario.equipment
    if minions.UNDAMAGEABLE in skill.types:
        out.append(("base_cannot_be_damaged", 1))
    if not scenario.equipment and skill.minion_type == "MercenaryCompanion":
        notes.append("no equipment is declared: the companion is scored without any")
    return minion_own.add(m, out)


def _scored_source(source):
    """The name the ordinary score gives a `raw_stats` source: only a jewel's differs (jewel:<node>:<mod> is item:Jewel <node>:<mod>)."""
    if not source.startswith("jewel:"):
        return source
    _, node, mod = source.split(":", 2)
    return f"item:{jewels.slot(node)}:{mod}"


def _shade_stat(stat):
    entry = minion_mods.READS.get(stat)
    return (entry is not None and entry.scope == "shade") or minion_mods.SUPPORT.get(stat, ("", ""))[1] == "shade"


def _tags(scorer, build):
    try:
        return scorer.replay.skill_tags(build.skill)
    except (KeyError, ValueError):
        return frozenset()


class Plan:
    """What the minions do. Their time goes to the commands, their own cooldown attacks and the strikes with the player's skill, each at the rate
    that gives the most dps, and the rest to the default effect. A rate is the uses a second of all the minions together."""

    def __init__(self, scorer, enemy, scenario, m, data, model, variety, level, rules, common, count, own, player_rate, notes, free=Fraction(1), gems=None, kind=None):
        """gems: (hits used in turn, hits with a cooldown) of a minion that uses the player's gems; kind: its `minion_kinds.Kind`."""
        self.free = free  # the share of the player's time the commands and its skill have
        self.scorer, self.enemy, self.scenario, self.m, self.count, self.own, self.notes = scorer, enemy, scenario, m, count, own, notes
        self.data, self.model, self.variety, self.ignite, self.player_rate = data, model, variety, None, player_rate
        self.commands, self.alone, self.rates, self._seen = [], [], [], {}
        self._hit = lambda effect=None, triggered=False: attack(data, model, variety, level, m, enemy.enemy, rules, effect=effect, triggered=triggered, **common)
        self.kind, self.steady = kind or minion_kinds.PLAIN, []
        used = minion_effects.uses(data, model, variety)
        self.turn = []  # the hits used in turn all the time
        if gems is not None:
            self.turn = list(gems[0])
            for h in gems[1]:
                self._take(h, False)
        elif self.kind.made is not None:
            self.steady.append((self._hit(self.kind.effect, True), self.kind.made))
        else:
            try:
                self.turn = [self._hit()]
            except ValueError as exc:
                if not used.own and not used.auras:
                    notes.append(str(exc))
            for effect in used.own:
                self._add(effect, False)
            self.steady += [(self._hit(effect), Fraction(1)) for effect in used.auras]
            notes += _said(data, model, variety, [h for h in [*self.turn, *(a["hit"] for a in self.alone), *(h for h, _ in self.steady)]])
        self.default = self.turn[0] if self.turn else None
        rest = [] if gems is not None else minion_effects.left_out(data, model, variety)
        if rest and (self.default or used.own or variety in model["effects"]["no_ai"]):
            notes.append("damage of the minion that is not read: " + "; ".join(rest))
        for effect in used.with_player:
            if own is None or not player_rate:
                notes.append(f"{effect}: used with the player's damaging skill, which is not scored")
            else:
                self._add(effect, True)
        self.rates = [Fraction(0)] * len(self.alone)

    def _add(self, effect, with_player):
        self._take(self._hit(effect), with_player)

    def _take(self, h, with_player):
        most, cd = most_uses(self.data, h, self.m)
        most *= self.count
        if h.get("area") and not h["per_hit"]:  # one at a time deals damage, so more of them add nothing
            most = min(most, 1 / h["lasts_s"])
        self.alone.append({"hit": h, "most": most, "cd": cd, "use_s": Fraction(h["use_us"], 10 ** 6), "cast_s": Fraction(0), "with_player": with_player})

    @property
    def _all(self):
        return self.commands + self.alone

    def _kinds(self, rates):
        """[(hit, uses a second of all the minions)]."""
        out = [(a["hit"], r) for a, r in zip(self._all, rates)] + self.steady
        if self.turn:
            free = self.count - sum((r * a["use_s"] for a, r in zip(self._all, rates)), Fraction(0))
            out += [(h, max(free, 0) * 10 ** 6 / sum(x["use_us"] for x in self.turn)) for h in self.turn]
        return out

    def _effect(self, hit, rate):
        key = hit["effect"], rate
        if key not in self._seen:
            self._seen[key] = _on_enemy(self.scorer, self.enemy, self.scenario, self.m, hit, rate)
        return self._seen[key]

    def at(self, rates):
        """The dps parts with the commands, then the minion's other effects, at `rates` a second."""
        kinds = [(h, r) for h, r in self._kinds(rates) if r > 0]
        hits = sum((h["per_hit"] * r for h, r in kinds), Fraction(0))
        found = _together([self._effect(h, r) for h, r in kinds if h["per_hit"] > 0] or [({}, None, Fraction(1), Fraction(1))])
        got = dict(found[0])
        if self.ignite and self.ignite > got.get("ignite", 0):
            got["ignite"] = self.ignite
        if self.kind.over_time:
            got["area"] = self.kind.area(sum(rates[:len(self.commands)], Fraction(0)))
        for h, r in kinds:
            if h.get("area"):
                got["area"] = got.get("area", 0) + h["area"] * (min(r * h["lasts_s"], 1) if h["lasts_s"] else 1)
        burning = sum(got.values(), Fraction(0))
        busy = min(sum((r * a["cast_s"] for a, r in zip(self._all, rates)), Fraction(0)), self.free)
        return (hits + (self.own or 0) * (self.free - busy)) * found[2] + burning, hits, burning, busy, got, found[1:]

    def _named(self, skill):
        """[(effect, command skill or None)] the scenario names."""
        s, out = self.scenario, []
        for name in ([s.command_skill] if s.command_skill else []) + list(s.commands):
            if name in [n for _, n in out]:
                raise ValueError(f"{name}: a command is named twice")
            effect = minion_effects.command_effect(self.data, self.model, name, self.variety)
            of = minion_effects.summons(self.data, self.model, name)
            if of and skill.id not in of:
                raise ValueError(f"{name} commands the minions of {', '.join(of)}, not those of {skill.id}")
            out.append((effect, name))
        if s.command:
            if s.command_skill and out[0][0] != s.command:
                raise ValueError(f"{s.command_skill} makes the minion use {out[0][0]}, not {s.command}")
            if s.command not in [e for e, _ in out]:
                out.insert(0, (s.command, None))
        return out

    def choose(self, skill):
        """Sets the rates that give the most dps."""
        named = self._named(skill)
        if not named and self.default is None and not self.steady:
            named = list(minion_effects.unasked(self.data, self.model, skill.id, self.variety))
            self.notes += [f"no command is declared: {name}, the command of its own gem, is used" for _, name in named]
        for effect, name in named:
            h = self._hit(effect)
            if not h["commanded"]:
                raise ValueError(f"{effect} is not an effect a command uses")
            most, cd = most_uses(self.data, h, self.m)
            cast_s = Fraction(_effect_rows(self.model, name)["cast_ms"], 1000) if name else Fraction(0)
            if self.kind.supply is not None:  # what the command uses up limits it; one command uses `at_once` minions
                most, cast_s = min(most * self.kind.at_once, self.kind.supply), cast_s / self.kind.at_once
            self.commands.append({"hit": h, "skill": name, "most": most, "cd": cd, "use_s": Fraction(0) if self.kind.at_once > 1 else Fraction(h["use_us"], 10 ** 6),
                                  "with_player": False, "cast_s": cast_s})
        n, s = len(self.commands), self.scenario
        if n and s.force_command:
            self.rates = max((self._best(held) for held in self._forced()), key=lambda x: self.at(x)[0])
            idle = [c["hit"]["effect"] for c, r in zip(self.commands, self.rates) if not r]
            if idle:
                self.notes.append("forced, but not used, as the other commands leave no time of the minions or the player: " + ", ".join(idle))
            return
        self.rates = self._best()
        if n and not any(self.rates[:n]):
            self.notes.append(("the command is" if n == 1 else "the commands are") + " not used: " + (
                "it adds" if n == 1 else "they add") + " no dps" + (
                ", though the scenario declares a state only commands give" if minion_mods.COMMANDED in s.conditions or s.counts.get("puppet_master", 0)
                or s.counts.get("command_skills_used") else ""))

    def _limits(self):
        """[(a share per use of each effect, their sum at most)]: the minions' time, the player's time, and for each effect used with the player's skill
        the uses of that skill in the time the commands leave. Effects of one cooldown group start each other's cooldown (0x22a13f0): a minion uses one of them at a
        time, and the next only when the cooldown of the one before is over."""
        every = self._all
        out = [([a["use_s"] for a in every], Fraction(self.count)), ([a["cast_s"] for a in every], self.free)]
        for i, a in enumerate(every):
            if a["with_player"]:
                out.append(([Fraction(1) if i == j else b["cast_s"] * self.player_rate * self.count for j, b in enumerate(every)],
                            self.player_rate * self.count * self.free))
        groups = [a["hit"]["timing"].get("group", NO_GROUP) if a["hit"]["timing"]["cooldown_ms"] else NO_GROUP for a in every]
        for g in sorted(set(groups) - {NO_GROUP}):
            if groups.count(g) > 1:
                out.append(([a["cd"] / 10 ** 6 if x == g else Fraction(0) for a, x in zip(every, groups)], Fraction(self.count)))
        return out

    def _forced(self):
        """The commands' rates when each is used as often as the ones before it allow, for every order."""
        found, n = set(), len(self.commands)
        for order in itertools.permutations(range(n)):
            rates = [Fraction(0)] * n
            for i in order:
                room = [(total - sum(x * r for x, r in zip(row, rates))) / row[i] for row, total in self._limits()[:2] if row[i]]
                rates[i] = max(min([self.commands[i]["most"], *room]), Fraction(0))
            found.add(tuple(rates))
        return sorted(found)

    def _best(self, held=()):
        """The rates with the most dps, the first len(held) of them fixed. Hits alone make the dps a plane over the rates, so a corner of what the
        limits allow is the best; ailments and debuffs bend it, so the best corners are then improved along lines."""
        held, every = list(held), self._all
        limits = [(row[len(held):], total - sum((x * r for x, r in zip(row, held)), Fraction(0))) for row, total in self._limits()]
        most = [a["most"] for a in every[len(held):]]
        dps = lambda x: self.at(held + list(x))[0]  # noqa: E731
        n = len(self.commands) - len(held)
        corners = sorted(((dps(x), x) for x in _corners(most, limits)), key=lambda c: (-c[0], sum(c[1][:max(n, 0)]), c[1]))
        best = corners[0]
        if any(ail or taken != 1 for ail, _, taken, _ in self._seen.values()) or any(h.get("area") for h, _ in self._kinds(held + list(best[1]))):
            for start in corners[:STARTS]:
                got = _climb(dps, start, most, limits)
                if got[0] > best[0]:
                    best = got
        return held + list(best[1])

    def report(self, total):
        def one(c, r):
            return {"effect": c["hit"]["effect"], "per_hit": c["hit"]["per_hit"], "use_s": c["use_s"], "cooldown_s": c["cd"] / 10 ** 6, "uses_per_s": r,
                    "most_uses_per_s": c["most"]}
        share = min(sum((r * c["cast_s"] for r, c in zip(self.rates, self.commands)), Fraction(0)), Fraction(1))
        rest = {"dps_gain": total - self.at(self._best([Fraction(0)] * len(self.commands)))[0], "player_share": share}
        rows = [one(c, r) for c, r in zip(self.commands, self.rates)]
        return {**rows[0], **rest} if len(rows) == 1 else {"uses": rows, **rest}

    def others(self):
        """The minion's own effects besides the default one and the commands: their rate for one minion."""
        return [{"effect": a["hit"]["effect"], "per_hit": a["hit"]["per_hit"], "use_s": a["use_s"], "uses_per_s": r / self.count}
                for a, r in zip(self.alone, self.rates[len(self.commands):]) if r]


def _said(data, model, variety, hits):
    """The notes on effects that an action sets off or that deal damage over time."""
    out = []
    for h in hits:
        by = minion_effects.tie(model, h["effect"], variety)
        if by and by.link in minion_effects.GUESSED:
            out.append(f"{h['effect']}: goes off once per use of {by.action} (assumption: the client does not state which of the monster's actions sets it off)")
        if h["area"]:
            out.append(f"{h['effect']}: deals damage over time" + (f" for {float(h['lasts_s']):.2f} s after a use" if h["lasts_s"] else " all the time") +
                       "; the target stays in it, and one at a time counts (assumption)" + ("" if h["lasts_s"] else
                       ". The drain grows with the minion's damage modifiers like damage it deals (assumption)"))
    return out


STARTS = 3  # corners that are improved


def _corners(most, limits):
    """The corners of {0 <= x <= most, row . x <= total for each limit}: as many limits are reached as rates lie strictly inside their range."""
    n, out = len(most), set()
    for k in range(min(n, len(limits)) + 1):
        for free in itertools.combinations(range(n), k):
            fixed = [i for i in range(n) if i not in free]
            for ends in itertools.product(*({Fraction(0), Fraction(most[i])} for i in fixed)):
                x = [Fraction(0)] * n
                for i, v in zip(fixed, ends):
                    x[i] = v
                left = [total - sum((a * b for a, b in zip(row, x)), Fraction(0)) for row, total in limits]
                for tight in itertools.combinations(range(len(limits)), k):
                    got = _solve([[limits[t][0][i] for i in free] + [left[t]] for t in tight])
                    if got is None or any(not 0 <= v <= most[i] for i, v in zip(free, got)):
                        continue
                    if all(sum((row[i] * v for i, v in zip(free, got)), Fraction(0)) <= room for (row, _), room in zip(limits, left)):
                        point = list(x)
                        for i, v in zip(free, got):
                            point[i] = v
                        out.add(tuple(point))
    return out


def _solve(rows):
    """The solution of a square system of augmented rows; None when it has not exactly one."""
    rows, n = [list(r) for r in rows], len(rows)
    for i in range(n):
        p = next((j for j in range(i, n) if rows[j][i]), None)
        if p is None:
            return None
        rows[i], rows[p] = rows[p], rows[i]
        rows[i] = [v / rows[i][i] for v in rows[i]]
        for j in range(n):
            if j != i and rows[j][i]:
                rows[j] = [a - rows[j][i] * b for a, b in zip(rows[j], rows[i])]
    return [r[-1] for r in rows]


def _climb(dps, start, most, limits):
    """Improves a point along each rate, and along each pair of rates that trades one limit between them, until no line helps."""
    n, (value, x) = len(most), start
    ways = [[Fraction(i == j) for j in range(n)] for i in range(n)]
    for row, _ in limits:
        ways += [[Fraction(k == i) - (row[i] / row[j] if k == j else 0) for k in range(n)] for i in range(n) for j in range(i) if row[i] and row[j]]
    for _ in range(6):
        before = value
        for way in ways:
            low, high = [], []  # how far the line stays inside
            for at, step, room in [(v, w, m) for v, w, m in zip(x, way, most)] + [
                    (sum((a * b for a, b in zip(row, x)), Fraction(0)), sum((a * b for a, b in zip(row, way)), Fraction(0)), total) for row, total in limits]:
                if step:
                    (high if step > 0 else low).append((room - at) / step)
            for v, w in zip(x, way):
                if w:
                    (low if w > 0 else high).append(-v / w)
            a, b = max(low), min(high)
            if b <= a:
                continue
            on = lambda t: tuple(v + (a + t) * w for v, w in zip(x, way))  # noqa: E731, B023
            t = _best_rate(lambda t: dps(on(t)), b - a)  # noqa: B023
            got = dps(on(t))
            if got > value:
                value, x = got, on(t)
        if value <= before * (1 + Fraction(1, 10 ** 9)):
            break
    return value, x


def _best_rate(dps, most):
    """The rate from 0 to `most` with the highest dps; 0 on a tie. Without an ailment the dps is a line in the rate, so an end is the best;
    with them it bends, so the best of a few points is refined by golden section."""
    points = [most * k / 8 for k in range(9)]
    values = [dps(x) for x in points]
    k = max(range(9), key=lambda i: (values[i], -i))
    low, high = float(points[max(k - 1, 0)]), float(points[min(k + 1, 8)])
    best = (values[k], points[k])
    step = (5 ** 0.5 - 1) / 2
    a, b = high - step * (high - low), low + step * (high - low)
    fa, fb = (dps(Fraction(x).limit_denominator(10 ** 9)) for x in (a, b))
    for _ in range(40):
        if fa >= fb:
            high, b, fb = b, a, fa
            a = high - step * (high - low)
            fa = dps(Fraction(a).limit_denominator(10 ** 9))
        else:
            low, a, fa = a, b, fb
            b = low + step * (high - low)
            fb = dps(Fraction(b).limit_denominator(10 ** 9))
    for f, x in ((fa, a), (fb, b)):
        if f > best[0]:
            best = (f, Fraction(x).limit_denominator(10 ** 9))
    return best[1]


def _together(found):
    """Several kinds of hits on one target: of each ailment and debuff the strongest counts. Buildup of different kinds of hits does not add
    up here, which is a lower bound."""
    if len(found) == 1:
        return found[0]
    out = {}
    for ail, *_ in found:
        for k, v in ail.items():
            out[k] = max(out.get(k, Fraction(0)), v)
    reports = [f[1] for f in found if f[1] is not None]
    if not reports:
        return out, None, Fraction(1), Fraction(1)
    report = {k: (min if k == "enemy_action_speed" else max)(x[k] for x in reports) for k in reports[0]}
    return out, report, max(f[2] for f in found), min(f[3] for f in found)


def _on_enemy(scorer, enemy, scenario, m, hit, rate):
    """Ailment dps, and the shock, chill, freeze, electrocution and heavy stun of one kind of hit of all the minions:
    ({ailment: dps}, report, damage taken multiplier, enemy output factor)."""
    rows, attacks = [tuple(r) for r in m.passed] + hit["rows"], not hit["spell"]
    inp = ailments.HitInput(hit["ranges"], Fraction(hit["crit_multiplier"]), Fraction(hit["crit_pct"]) / 100, Fraction(1), Fraction(rate))
    held = ailments.Scenario(enemy_level=scenario.enemy_level)
    stats = ailments.read_stats(scorer.ailments, rows, attacks, not attacks, frozenset(), attacks)
    out = {}
    for name in ailments.AILMENTS:
        if name == "ignite" and scenario.enemy_level is None:
            continue
        res = ailments.ailment(name, scorer.ailments, stats, inp, held, enemy.enemy, scorer.rules)
        if res["applies"]:
            out[name] = res["dps"]
    if scenario.enemy_level is None:
        return out, None, Fraction(1), Fraction(1)
    states = elemental.Scenario(enemy_level=scenario.enemy_level)
    e = elemental.read_stats(rows)
    plain, heavy = stun.hit_averages(inp.ranges, inp.crit_multiplier, enemy.enemy, scorer.rules)
    shock = elemental.shock(scorer.elemental, e, inp, states, (plain, heavy))
    chill = elemental.chill(scorer.elemental, e, inp, states, (plain, heavy))
    freeze, electrocute, stopped = elemental.buildup(scorer.elemental, e, inp, states, (plain, heavy))
    total = sum((a + b for _, a, b in inp.ranges), Fraction(0))
    light = sum((a + b for t, a, b in inp.ranges if t == "lightning"), Fraction(0))
    eff = elemental.combine(shock, chill, freeze, electrocute, stopped, light / total if total else Fraction(0))
    s_in = stun.read_stats(scorer.stun, rows, attacks, False, None, attacks, frozenset())
    # melee=False: the client's extra buildup of melee hits is stated for players
    dealt = stun.dealt(scorer.stun, s_in, stun.Scenario(enemy_level=scenario.enemy_level), plain, heavy, inp.crit, Fraction(1), inp.rate, False)
    down = Fraction(dealt["heavy_stun"]["downtime"])
    report = {"damage_taken_multiplier": eff["damage_taken_multiplier"], "enemy_action_speed": eff["enemy_action_speed"],
              "immobilised_share": eff["enemy_downtime"], "heavy_stun_share": down}
    return out, report, Fraction(eff["damage_taken_multiplier"]), Fraction(eff["enemy_output_factor"]) * (1 - down)


def _life_ignite(scorer, m, pool, enemy):
    """Ignite "as though dealing Base Fire Damage equal to x% of the minion's maximum Life" (client text): the ignite percent of that damage a
    second, with the minion's ailment magnitude; every minion's is the same, so one applies."""
    if not m.get("ignite_life_pct"):
        return None
    stats = ailments.read_stats(scorer.ailments, [tuple(r) for r in m.passed], True, False, frozenset(), True)
    base = Fraction(pool.life * m.get("ignite_life_pct"), 100)
    percent = Fraction(scorer.ailments["constants"][ailments.PERCENT_CONSTANT["ignite"]], 6000)
    eff, _ = ailments.enemy_multiplier("fire", enemy.enemy, scorer.rules, 0)
    return base * percent * Fraction(100 + stats.magnitude_inc["ignite"], 100) * Fraction(100 + stats.faster["ignite"], 100) * eff
