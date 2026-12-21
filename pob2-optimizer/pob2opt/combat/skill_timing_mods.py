"""Cooldown recovery, stored uses, skill effect duration and skill cost of a build (#353). Opt-in: `ClientScorer.score_timing`.

Client data only. A modifier is read by its client stat id from the allocated nodes, the worn items, the jewels and the stats the
caller declares (`Scenario.stats`). The tables below hold only stats whose text carries no condition: a stat that needs a skill type
the scorer cannot score (a grenade, a trap, a warcry, a mark) or a state nothing evaluates is not read. Speed (attack, cast and skill
speed) is read by the hit model of every score and is not repeated here. Skill base durations come from the client skill stat sets
(`catalog.skill_durations`). The rules the client does not state are the engine's model choices:
* Cooldown recovery: the percent is 100 plus the sum of the increases. The base cooldown is divided by it and, for a skill with one
  stored use, rounded up to the client tick (`combat.timing`). More cooldown recovery is a support stat and is not read.
* Stored uses: each added use is added to the client count. The steady rate is one use per cooldown whatever the count (stored uses
  only change the opening burst and the tick rounding), as in the encounter replay.
* Skill effect duration: the base milliseconds times (100 + the sum of the increases) / 100, rounded up to the tick. A modifier that
  names a skill type or a state is not read.
* Cost: Mana cost x (1 + the sum of the cost increases), divided by (1 + the sum of the efficiencies of that resource), once, with no
  rounding between. A share of the cost converted to Life (Blood Magic, or the spell conversion stat) moves that share to Life, where
  the Life cost increases and efficiencies apply. A Mana part is rounded down when a share is converted and to the nearest whole
  number (half up) otherwise, a Life part to the nearest whole number (half up). The client does not state the rounding.
* The conversion that adds a Life cost equal to the base Mana cost leaves the Mana cost as it is.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from .timing import _TICK_US

SCHEMA = "timing-mods/1"
TICK_MS = _TICK_US // 1000

# stat id: required skill property (None: every skill; "attack" or "spell": the kind; or a client skill type)
RECOVERY = {"base_cooldown_speed_+%": None, "base_spell_cooldown_speed_+%": "spell"}
USES = {"added_cooldown_count_if_not_instant": None}
DURATION = {"skill_effect_duration_+%": None}
# stat id: (sign of the value in the increase, required property). base_mana_cost_-% states a reduction, so its value is negated.
MANA_INCREASE = {"base_mana_cost_-%": (-1, None), "attack_mana_cost_+%": (1, "attack"), "movement_skills_mana_cost_+%": (1, "Movement")}
LIFE_INCREASE = {"base_life_cost_+%": (1, None)}
MANA_EFFICIENCY = {"base_mana_cost_efficiency_+%": None, "base_spell_mana_cost_efficiency_+%": "spell",
                   "base_mana_cost_efficiency_+%_of_channelling_skills": "Channel"}
LIFE_EFFICIENCY = {"base_life_cost_efficiency_+%": None}
ALL_EFFICIENCY = {"base_attack_skill_cost_efficiency_+%": "attack"}  # applies to every resource the skill costs
CONVERT = {"spells_cost_life_instead_of_mana_%": "spell"}  # percent of the Mana cost paid as Life
BASE_LIFE = "skill_cost_base_life_equal_to_base_mana"
NO_ATTACK_MANA = "attacks_do_not_cost_mana"
BLOOD_MAGIC = "no_mana"  # the keystone flag `combat.mana_model` also reads
DURATION_STATS = ("base_skill_effect_duration", "base_secondary_skill_effect_duration")

VOCAB = {**{s: "recovery" for s in RECOVERY}, **{s: "uses" for s in USES}, **{s: "duration" for s in DURATION},
         **{s: "cost" for s in (*MANA_INCREASE, *LIFE_INCREASE, *MANA_EFFICIENCY, *LIFE_EFFICIENCY, *ALL_EFFICIENCY, *CONVERT,
                                BASE_LIFE, NO_ATTACK_MANA)}}
# lexicon row names a stat gives, for the coverage count of the hit rows it leaves unapplied (none: the stat is listed unread)
ROW_NAMES = {
    "base_cooldown_speed_+%": ("CooldownRecovery",), "base_spell_cooldown_speed_+%": ("CooldownRecovery",),
    "added_cooldown_count_if_not_instant": (),  # no lexicon row: the hit model lists it as an unread stat
    "skill_effect_duration_+%": ("Duration",),
    "base_mana_cost_-%": ("text:mana_cost_of_skills", "text:mana_cost"), "attack_mana_cost_+%": ("text:mana_cost_of_attacks",),
    "movement_skills_mana_cost_+%": ("text:movement_skill_mana_cost",), "base_life_cost_+%": ("LifeCost", "text:life_cost"),
    "base_mana_cost_efficiency_+%": ("ManaCostEfficiency",), "base_spell_mana_cost_efficiency_+%": ("SpellManaCostEfficiency",),
    "base_mana_cost_efficiency_+%_of_channelling_skills": ("text:mana_cost_efficiency_of_channelling_skills",),
    "base_life_cost_efficiency_+%": ("text:life_cost_efficiency",),
    "base_attack_skill_cost_efficiency_+%": ("text:cost_efficiency_of_attacks",),
    "spells_cost_life_instead_of_mana_%": ("text:percent:spell_mana_cost_converted_to_life_cost",),
    BASE_LIFE: (BASE_LIFE,), NO_ATTACK_MANA: (NO_ATTACK_MANA,),
}


@dataclass(frozen=True)
class Scenario:
    stats: tuple = ()  # declared (source, stat id, value) rows, added to the nodes, items and jewels of the build


def _applies(need, tags, attack):
    if need is None:
        return True
    if need == "attack":
        return attack
    if need == "spell":
        return not attack
    return need in tags


def _sum(raw, table, tags, attack, sign=False):
    total, used = 0, []
    for source, stat, value in raw:
        if stat in table:
            entry = table[stat]
            need = entry[1] if sign else entry
            if _applies(need, tags, attack):
                total += value * (entry[0] if sign else 1)
                used.append((source, stat, value))
    return total, used


def read(raw, tags, attack, flags=()):
    """The modifiers of a skill (its client types `tags`, an Attack when `attack` else a cast) from the raw stat rows."""
    flags = frozenset(flags)
    rec, u1 = _sum(raw, RECOVERY, tags, attack)
    uses, u2 = _sum(raw, USES, tags, attack)
    dur, u3 = _sum(raw, DURATION, tags, attack)
    mana_inc, u4 = _sum(raw, MANA_INCREASE, tags, attack, True)
    life_inc, u5 = _sum(raw, LIFE_INCREASE, tags, attack, True)
    eff_m, u6 = _sum(raw, MANA_EFFICIENCY, tags, attack)
    eff_l, u7 = _sum(raw, LIFE_EFFICIENCY, tags, attack)
    eff_all, u8 = _sum(raw, ALL_EFFICIENCY, tags, attack)
    conv, u9 = _sum(raw, CONVERT, tags, attack)
    base_life = any(s == BASE_LIFE and v for _, s, v in raw)
    no_mana = attack and any(s == NO_ATTACK_MANA and v for _, s, v in raw)
    used = u1 + u2 + u3 + u4 + u5 + u6 + u7 + u8 + u9
    used += [(a, s, v) for a, s, v in raw if s in (BASE_LIFE, NO_ATTACK_MANA) and v and (s == BASE_LIFE or attack)]
    blood = BLOOD_MAGIC in flags
    return {"recovery_increase": rec, "uses_added": uses, "duration_increase": dur, "mana_increase": mana_inc,
            "life_increase": life_inc, "mana_efficiency": eff_m + eff_all, "life_efficiency": eff_l + eff_all,
            "converted_pct": 100 if blood else min(100, max(0, conv)), "base_life_cost": base_life, "no_mana_cost": no_mana,
            "blood_magic": blood, "consumed": tuple(sorted(set(used)))}


def recovery_pct(mods):
    """The cooldown recovery as a whole percent for `combat.timing.resolve` (100 for none)."""
    pct = 100 + mods["recovery_increase"]
    if pct <= 0 or int(pct) != pct:
        raise ValueError("cooldown recovery must leave a positive whole percent")
    return int(pct)


def _half_up(x):
    return math.floor(Fraction(x) + Fraction(1, 2))


def duration_ms(base, increase):
    """The effective skill effect duration in milliseconds: base x (100 + increase) / 100, rounded up to the tick."""
    factor = 100 + increase
    if factor < 0:
        raise ValueError("duration increase leaves a negative duration")
    ms = Fraction(base) * factor / 100
    return int(-(-ms // TICK_MS) * TICK_MS) if ms else 0


def cost(paid, mods):
    """The whole amounts of one use: {"mana", "life", "mana_raw", "life_raw"}. `paid` is the Mana cost of the replay (the client
    level cost with the supports' cost multipliers). A skill with no Mana cost pays no Mana, and no Life unless a Life cost is added."""
    if mods["no_mana_cost"] or not paid:
        mana_total = Fraction(0)
    else:
        mana_total = max(Fraction(paid) * (100 + mods["mana_increase"]) / 100, Fraction(0))
    share = Fraction(mods["converted_pct"], 100)
    life_factor = Fraction(100 + mods["life_increase"]) / Fraction(100 + mods["life_efficiency"])
    mana_raw = mana_total * (1 - share) * 100 / (100 + mods["mana_efficiency"])
    life_raw = mana_total * share * life_factor
    if mods["base_life_cost"]:
        life_raw += Fraction(paid) * life_factor
    mana = math.floor(mana_raw) if share else _half_up(mana_raw)
    return {"mana": mana, "life": _half_up(life_raw), "mana_raw": mana_raw, "life_raw": life_raw}
