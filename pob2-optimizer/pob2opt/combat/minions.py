"""Minions summoned by player skills (#330): base life and damage from the client's ally rows, the player's minion modifiers, the
minion's attack through the typed hit and timed models, summon count, duration and spirit reservation.

Opt-in: nothing else imports this module, so no default result changes. The data is a `catalog.minion_stats` snapshot.
Inputs the client does not state stay explicit: the variety a skill summons (`resolve_variety`: the client rules of
`catalog.minion_links`, else declared) and the enemy. The base critical chance is the variety's `AttackCrit`; its own monster mods (Mods, Mods2, Special, Part1, Part2, Endgame) are read. See docs/specs/minions.md.

A minion modifier is a stat the parent has ("minion_damage_+%"). The client's `MinionStats` table names the stat the minion gets
for it and, for some rows, the minion types it is limited to; a stat with a virtual namesake ("virtual_minion_damage_+%") is the
total of the real stat and its contributors, and only the real stat is read here. `FIELDS` lists the parent stats this model
applies; any other parent stat is returned unread by `collect`.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import floor

from ..catalog import monster_resistances
from ..catalog.hit_supports import scale
from . import conversion
from .encounter import Action, Actor, Target, simulate
from .mitigation import Enemy, mitigate
from .modifiers import rnd
from .timing import _TICK_US, resolve
from .typed_hit import CritInput, expected

ELEMENTS = ("fire", "cold", "lightning")
RESISTANCES = ELEMENTS + ("chaos",)
TICK_MS = _TICK_US // 1000  # the server tick (33 ms): a skill duration is a whole number of ticks
UNDAMAGEABLE = "MinionsAreUndamagable"  # the client's skill type of a summon whose minions take no damage
CAPTURED = "monster_no_life_es_scaling_from_rarity"  # a flag of the two skills that capture a rare monster (`rarity`)
UNIT = 10000  # `scale` ranges are in ten thousandths

# parent stat -> (field, via). via "minion": the client's minion stat map (directly or through the virtual namesake) decides
# whether it applies to a minion; via "text": no row of the map, the client's text ("Minions have x% increased Attack and Cast
# Speed") says it applies to every minion; via "companion": a row of the map for skills with the Companion type only; via "skill": it
# applies to the summoning skill (the minion skill types).
FIELDS = {
    "minion_damage_+%": ("damage_inc", "minion"),
    "minion_physical_damage_+%": ("physical_inc", "minion"),
    "minion_maximum_life_+%": ("life_inc", "minion"),
    "zombie_maximum_life_+%": ("life_inc", "minion"),
    "skeleton_maximum_life_+%": ("life_inc", "minion"),
    "spectre_maximum_life_+%": ("life_inc", "minion"),
    "zombie_maximum_life_+": ("life_base", "minion"),
    "spectre_maximum_life_+": ("life_base", "minion"),
    "minion_attack_speed_+%": ("attack_speed_inc", "minion"),
    "minion_attack_and_cast_speed_+%": ("attack_speed_inc", "text"),
    "skeleton_attack_speed_+%": ("attack_speed_inc", "minion"),
    "minion_critical_strike_chance_+%": ("crit_chance_inc", "minion"),
    "minion_critical_strike_multiplier_+": ("crit_bonus_inc", "minion"),
    "minion_elemental_resistance_%": ("resist_elemental", "minion"),
    "minion_fire_damage_resistance_%": ("resist_fire", "minion"),
    "minion_cold_damage_resistance_%": ("resist_cold", "minion"),
    "minion_lightning_damage_resistance_%": ("resist_lightning", "minion"),
    "minion_chaos_resistance_%": ("resist_chaos", "minion"),
    "minion_maximum_all_elemental_resistances_%": ("max_resist_elemental", "minion"),
    "minion_physical_damage_%_to_gain_as_cold": ("PhysicalDamageGainAsCold", "minion"),
    "minion_physical_damage_%_to_gain_as_lightning": ("PhysicalDamageGainAsLightning", "minion"),
    "minions_deal_%_of_physical_damage_as_additional_chaos_damage": ("PhysicalDamageGainAsChaos", "minion"),
    "companion_maximum_life_+%": ("life_inc", "companion"),
    "companion_attack_speed_+%": ("attack_speed_inc", "companion"),
    "companion_elemental_resistance_%": ("resist_elemental", "companion"),
    "companion_chaos_resistance_%": ("resist_chaos", "companion"),
    "minion_skill_gem_level_+": ("gem_levels", "skill"),
    "base_minion_duration_+%": ("duration_inc", "skill"),
    "reservation_efficiency_+%_of_minion_skills": ("reservation_efficiency", "skill"),
    "reservation_efficiency_+%_of_undead_minion_skills": ("reservation_efficiency_undead", "skill"),
}
# Virtual stats of the client's map whose name is not "virtual_" plus the parent stat.
VIRTUAL = {f"minion_{e}_damage_resistance_%": f"virtual_minion_{e}_resistance_%" for e in ELEMENTS}
GAIN = frozenset(f for f, _ in FIELDS.values() if f in conversion.NAMES)
TOTALS = tuple(sorted({f for f, _ in FIELDS.values() if f not in GAIN}))
SKILL_SCOPE = {"gem_levels": "Minion", "duration_inc": "Minion", "reservation_efficiency": "Minion",
               "reservation_efficiency_undead": "CreatesUndeadMinion"}


def claims(data=None):
    """{parent stat id: reader} of the stats this model applies. With `data`, the limit stats of the minion types too (a limit
    stat on gear or a node adds to the limit of its minion type), when a skill of the client makes minions of the type."""
    reader = "combat/minions.py (minion model, opt-in)"
    out = {stat: reader for stat in FIELDS}
    made = {s.minion_type for s in data.skills.values()} if data else ()
    for name, (limit, _) in (data.minion_types.items() if data else ()):
        if limit and name in made:
            out[limit] = out["base_" + limit] = reader
    return out


@dataclass(frozen=True)
class Collected:
    """Sums of the parent's minion modifiers that apply to one minion and skill (whole percent or points)."""
    sums: tuple  # ((field, total), ...)
    unread: tuple  # parent stat ids this model does not apply
    out_of_scope: tuple  # parent stats the client limits to other minion types or skills

    def get(self, field):
        return dict(self.sums).get(field, 0)

    def gains(self):
        return [(f, v) for f, v in self.sums if f in GAIN]


def collect(data, parent_stats, minion_type=None, skill_types=(), names=()):
    """Sum the parent's stats ((stat id, value) pairs) for a minion of `minion_type` (a client MinionType id, or None)
    summoned by a skill with `skill_types`. names: the skill's own stats; a limit stat among them is its limit also when its minion type has none. The client's stat map decides which stats reach the minion."""
    scopes = {}
    for parent, _, types, _ in data.stat_map:
        scopes.setdefault(parent, []).append(types)
    limits = {k: limit for limit, _ in data.minion_types.values() if limit for k in (limit, "base_" + limit)}
    totals, unread, out = {}, [], []
    for stat, value in parent_stats:
        entry = FIELDS.get(stat) or (("limit:" + limits[stat], "limit") if stat in limits else None)
        if entry is None:
            unread.append(stat)
            continue
        if type(value) is not int:
            raise ValueError(f"{stat}: expected an integer value")
        field, via = entry
        if via == "limit":  # adds to the limit of the minion type that names the stat
            if data.minion_types.get(minion_type, (None,))[0] != field[len("limit:"):] and not {field[len("limit:"):], "base_" + field[len("limit:"):]} & set(names):
                out.append(stat)
                continue
            totals[field] = totals.get(field, 0) + value
            continue
        if via == "minion":
            rows = scopes.get(stat) or scopes.get(VIRTUAL.get(stat, "virtual_" + stat))
            if rows is None:
                raise ValueError(f"{stat}: the client's minion stat map has no row for it")
            if not any(not types or minion_type in types for types in rows):
                out.append(stat)
                continue
        elif via == "companion":
            if stat not in scopes:
                raise ValueError(f"{stat}: the client's minion stat map has no row for it")
            if "Companion" not in skill_types:
                out.append(stat)
                continue
        elif via == "skill" and SKILL_SCOPE[field] not in skill_types:
            out.append(stat)
            continue
        totals[field] = totals.get(field, 0) + value
    return Collected(tuple(sorted(totals.items())), tuple(unread), tuple(out))


def resolve_variety(data, links, skill_id, **given):
    """The variety a skill creates (`catalog.minion_links.Links.resolve`: `declared`, `character_class`, `monster`) as a Link. It must be a
    player summoned variety of the minion snapshot, the only ones this model has the numbers for."""
    link = links.resolve(skill_id, **given)
    if link.variety not in data.varieties:
        raise ValueError(f"{skill_id}: {link.variety} is not a player summoned variety of the minion snapshot")
    return link


def minion_level(data, gem_level):
    """Minion level of a gem level (the client's scaling table)."""
    if gem_level not in data.gem_levels:
        raise ValueError(f"gem level {gem_level} is outside the client's minion scaling table")
    return data.gem_levels[gem_level]


@dataclass(frozen=True)
class Defences:
    level: int
    life: int
    energy_shield: int
    armour: int
    evasion: int
    resistances: tuple  # ((element, percent), ...)


def _level_row(data, level):
    if level not in data.levels:
        raise ValueError(f"no minion stats for level {level}")
    return data.levels[level]


def base_pool(data, variety_id, level):
    """(life, Energy Shield) before modifiers: the level's ally life times the variety's life percent, rounded down; the type's share of it
    is Energy Shield instead of life."""
    v = data.variety(variety_id)
    return data.base.pool(_level_row(data, level).ally_life * v.life_multiplier // 100, v.es_from_life)


def rarity(skill):
    """The rarity whose resistances the skill's minion has (`catalog.monster_resistances`): rare for a tamed beast and a bound undead,
    the skills whose text captures a rare monster and which alone carry `CAPTURED`; normal for every other minion, a choice: the client
    states no rarity for a summoned monster."""
    return "rare" if CAPTURED in skill.implicit else "normal"


def defences(data, variety_id, level, rules, collected=None, *, rarity="normal"):
    """Life, armour, evasion and resistances of a minion. Armour and evasion: `data.base` (the type's ratio adds to the
    level's value). Life: `base_pool`, plus flat life, times the increased life; the result is rounded down. `rarity`: whose
    resistances it has (`rarity(skill)`)."""
    v, c = data.variety(variety_id), collected or Collected((), (), ())
    base, shield = base_pool(data, variety_id, level)
    base += c.get("life_base")
    life = floor(Fraction(base * (100 + c.get("life_inc")), 100))
    cap = rules.monster_max_resist  # Monster.ot base_maximum_all_resistances_%
    res = []
    for name, cells in v.resistances:
        extra = (c.get("resist_elemental") if name in ELEMENTS else 0) + c.get(f"resist_{name}")
        res.append((name, min(monster_resistances.percent(cells, rarity, level) + extra, cap + (c.get("max_resist_elemental") if name in ELEMENTS else 0))))
    return Defences(level, life, shield, data.base.armour(level, v.armour), data.base.evasion(level, v.evasion), tuple(res))


def attack_effect(data, variety_id):
    """The variety's basic attack effect (a weapon hit at its full damage), or None: effects with stats of their own are not
    modeled here."""
    v = data.variety(variety_id)
    found = [data.effects[e] for e in v.effects if e in data.effects and data.effects[e].basic_attack]
    return found[0] if found else None


def base_hit(data, variety_id, level):
    """(min, max) of the minion's weapon hit before modifiers: the level's minion damage (times the attack time in seconds unless the
    type's base damage ignores attack speed), times the variety's damage percent, minus and plus the type's damage spread. Every step is
    rounded down, the spread too (0x28297a0, 0x2829c60)."""
    v, row = data.variety(variety_id), _level_row(data, level)
    seconds = 1 if v.ignores_attack_speed else Fraction(v.attack_speed, 1000)
    damage = floor(row.minion_damage * seconds) * v.damage_multiplier // 100
    spread = damage * v.damage_spread // 100
    return damage - spread, damage + spread


@dataclass(frozen=True)
class MinionHit:
    ranges: tuple  # ((type, min, max), ...) after modifiers, ends rounded half up
    before: tuple  # ((type, expected damage per hit before the enemy), ...)
    after: tuple  # ((type, expected damage per hit after the enemy), ...)
    crit_pct: Fraction
    crit_multiplier: Fraction
    speed_pct: Fraction
    attack_us: int

    @property
    def per_hit(self):
        return sum(v for _, v in self.after)

    @property
    def per_second(self):
        return self.per_hit * 1_000_000 / self.attack_us


def crit_multiplier(rules, data, collected):
    """Damage factor of a critical hit: 1 plus the bonus, which is the monster bonus (Monster.ot) plus the minion intrinsic bonus,
    increased by the parent's minion critical damage bonus."""
    bonus = rules.monster_crit_bonus + data.intrinsic.get("base_critical_hit_damage_bonus", 0)
    return 1 + Fraction(bonus * (100 + collected.get("crit_bonus_inc")), 10000)


def hit(data, variety_id, level, collected, enemy, rules, *, skill_conversions=(), more_damage=(), speed_pct=None):
    """One basic attack of a minion against `enemy`, through the typed hit model (`catalog.hit_supports.scale`, then the crit and
    mitigation of `combat.typed_hit.expected`). A minion's attack always hits when the client says so (`global_always_hit`).
    The attack's base critical chance is the variety's `AttackCrit`. skill_conversions: ((conversion row name, percent), ...)
    of the summoning skill (see `skill_conversions`). more_damage: its damage multipliers (see `skill_more`)."""
    if not isinstance(enemy, Enemy):
        raise TypeError("enemy must be an Enemy")
    c = collected
    effect = attack_effect(data, variety_id)
    if effect is None:
        raise ValueError(f"{variety_id}: no basic attack effect (the model scores a weapon hit at its full damage)")
    lo, hi = base_hit(data, variety_id, level)
    base = conversion.apply({"physical": (lo * UNIT, hi * UNIT)}, list(skill_conversions) + c.gains())
    inc = (c.get("damage_inc"), (c.get("physical_inc"), ("physical",)))
    scaled = scale(base, {"Attack", "Hit"}, (), {}, increased=inc, more=tuple((v, None) for v in more_damage))
    ranges = {t: (rnd(a / UNIT), rnd(b / UNIT)) for t, (a, b) in scaled.items()}
    before = {t: (a + b) / 2 for t, (a, b) in ranges.items()}
    if not data.intrinsic.get("global_always_hit", 0):
        raise ValueError("the client does not say minion attacks always hit: the accuracy model is not read here")
    crit = CritInput(100, data.variety(variety_id).attack_crit * (100 + c.get("crit_chance_inc")), crit_multiplier(rules, data, c))
    bef, aft, effective = expected(before, enemy, crit, rules)
    v = data.variety(variety_id)
    speed = (Fraction((100 + c.get("attack_speed_inc")) * (100 + _own(v, "active_skill_attack_speed_+%_final")), 100)
             if speed_pct is None else speed_pct)
    row = {"cast_us": 0, "attack_time_raw": 0, "attack_speed_multiplier_raw": 0, "cooldown_us": 0, "stored_uses": 0,
           "cooldown_paused_while_active": False, "cooldown_group_raw": 66, "cooldown_bypass_raw": 5}
    if Fraction(speed).denominator == 1:
        duration_us = resolve(row, "attack", weapon_us=v.attack_speed * 1000, speed_pct=int(speed))[0]
    else:  # the same ceiling as timing.resolve for a speed that is not a whole percent
        duration_us = -(-Fraction(v.attack_speed * 1000 * 100) // Fraction(speed))
    return MinionHit(tuple(sorted((t, a, b) for t, (a, b) in ranges.items())), tuple(sorted(bef.items())), tuple(sorted(aft.items())),
                     effective, crit.multiplier, speed, duration_us)


def _own(variety, stat):
    """A value the variety's own monster mods give (0 when it has none); a ranged value takes its minimum."""
    v = dict(variety.mods).get(stat, 0)
    return v[0] if isinstance(v, tuple) else v


def skill_conversions(data, skill_id):
    """Conversion rows of a minion skill from its constants ("minion_skill_physical_damage_%_to_convert_to_fire")."""
    out = []
    for stat, value in data.skill(skill_id).constants:
        if stat.startswith("minion_skill_") and "_damage_%_to_convert_to_" in stat:
            src, dst = stat[len("minion_skill_"):].split("_damage_%_to_convert_to_")
            out.append((f"Skill{src.capitalize()}DamageConvertTo{dst.capitalize()}", value))
    return out


SKILL_MORE = ("active_skill_minion_damage_+%_final", "active_skill_hidden_minion_damage_+%_final")


def skill_more(data, skill_id, gem_level):
    """The summoning skill's more multipliers of its minions' damage (whole percent), from its constants and the stats of its level."""
    s = data.skill(skill_id)
    stats = {**dict(s.constants), **dict(dict(s.level_stats).get(gem_level, ()))}
    return [stats[k] for k in SKILL_MORE if k in stats]


def skill_claims(data):
    """{stat id: reader} of the stats of a minion skill this model reads: the summon count, the duration, the limit stat of the
    skill's minion type, the damage multipliers and the physical conversions. The resummon and no-hit flags are reported by `summon`
    but no score reads them, so they are not claimed."""
    reader = "combat/minions.py (minion model, opt-in)"
    out = {k: reader for k in ("skill_desired_amount_override", "skill_desired_initial_amount", "base_skill_effect_duration") + SKILL_MORE}
    for limit, _ in data.minion_types.values():
        if limit:
            out[limit] = out["base_" + limit] = reader
    for s in data.skills.values():
        for stat, _ in s.constants:
            if stat.startswith("minion_skill_") and "_damage_%_to_convert_to_" in stat:
                out[stat] = reader
    return out


def timed(hit_, count, limit_us, *, target_life=10**9):
    """Replay one minion's attacks with the timed encounter model for `limit_us` microseconds: an attack every attack time, each
    taking the hit's whole damage (rounded down). `count` identical minions act independently on a target that does not die, so
    their total is the replay times `count`. Returns (the encounter result, total damage, total damage in the first 120 s)."""
    if type(count) is not int or count < 1:
        raise ValueError("count must be a positive integer")
    damage = floor(hit_.per_hit)
    actions = tuple(Action(n * hit_.attack_us, "minion", "enemy", damage, hit_.attack_us) for n in range(limit_us // hit_.attack_us))
    result = simulate(Actor(mana=0), (Target("enemy", target_life),), actions, limit_us)
    return result, count * result.effective, count * result.scored


def damage_taken(defs, incoming, rules):
    """Expected damage a minion takes from `incoming` ({type: damage}) after its armour and resistances (the mitigation model)."""
    enemy = Enemy(armour=defs.armour, resistances=tuple((n, v) for n, v in defs.resistances))
    return mitigate({t: Fraction(v) for t, v in incoming.items()}, enemy, rules)


@dataclass(frozen=True)
class Summon:
    resummons: bool  # the skill brings its minions back after they die
    no_hit_damage: bool  # the summon skill deals no hit damage of its own: only its minions do
    initial: int  # minions summoned per use
    limit: int | None  # the client's limit stat of the minion type, as the skill sets it
    duration_us: int | None
    spirit: int | None  # spirit reserved at the gem level (after reservation efficiency)


def _const(skill, name):
    return dict(skill.constants).get(name)


UNLIMITED_COMPANIONS = 100


def companion_limit(rows, new):
    """Companions the character can have at once, its packs apart. rows: [(source, stat, value)] of the build. Old client: 0x27b2d80. New client
    (0x27c7300): the Packleader Buff lifts the limit too. A pack counts as one companion in the old client and is not counted in the new one."""
    have = {st for _, st, v in rows if v}
    if "can_have_unlimited_companions" in have or new and "you_have_packleader_buff" in have:
        return UNLIMITED_COMPANIONS
    return 2 if have & {"can_have_2_companions", "keystone_2_companions"} else 1


def summon(data, skill_id, gem_level, collected=None):
    """Count, limit, duration and spirit reservation of a minion skill at a gem level. `gem_level` is the level the skill is used at,
    the parent's minion skill levels included: the stats of a level and the reservation come from it, as does the minion level."""
    s = data.skill(skill_id)
    c = collected or Collected((), (), ())
    levels = dict(s.level_stats).get(gem_level, ())
    stats = {**dict(s.constants), **dict(levels)}
    initial = stats.get("skill_desired_amount_override", stats.get("skill_desired_initial_amount", 1))
    limit = None
    names = {k: stat for stat, _ in data.minion_types.values() if stat for k in (stat, "base_" + stat)}
    named = next((k for k in stats if k in names), None)  # the skill's limit stat (a skill may have no minion type row)
    if named is not None:
        limit = stats[named] + c.get("limit:" + names[named])
    ms = stats.get("base_skill_effect_duration")
    duration = None
    if ms is not None:
        ticks = -(-Fraction(ms * max(100 + c.get("duration_inc"), 0), 100) // TICK_MS)
        duration = int(ticks) * TICK_MS * 1000
    spirit = None
    if 1 <= gem_level <= len(s.reservation):
        eff = c.get("reservation_efficiency") + (c.get("reservation_efficiency_undead") if "CreatesUndeadMinion" in s.types else 0)
        spirit = -(-s.reservation[gem_level - 1] * 100 // (100 + eff))
    return Summon("is_resummoning_minion" in s.implicit, bool({"base_deal_no_damage", "display_statset_no_hit_damage"} & set(s.implicit)), int(initial), limit if limit is None else int(limit), duration, spirit)
