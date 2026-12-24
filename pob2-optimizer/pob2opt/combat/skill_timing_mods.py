"""Cooldown recovery, stored uses, skill effect duration and skill cost of a build (#353). Opt-in: `ClientScorer.score_timing`.

Client data only. A modifier is read by its client stat id from the allocated nodes, the worn items, the jewels and the stats the
caller declares (`Scenario.stats`). The tables below hold only stats whose text carries no condition: a stat that needs a skill type
the scorer cannot score (a grenade, a trap, a warcry, a mark) or a state nothing evaluates is not read. Speed (attack, cast and skill
speed) is read by the hit model of every score and is not repeated here. Skill base durations come from the client skill stat sets
(`catalog.skill_durations`). The rules the client does not state are the engine's model choices:
* Cooldown recovery: the percent is 100 plus the sum of the increases (executable rule below). The use time keeps the engine's
  tick rule (`combat.timing`): the cooldown is rounded up to the tick for a skill with one stored use. More cooldown recovery is a
  support stat and is not read.
* Added uses: added to the client count. A skill of the Instant type does not take them. The steady rate is one use per cooldown
  whatever the count (stored uses only change the opening burst and the tick rounding), as in the encounter replay.
* Skill effect duration: the base milliseconds times (100 + the sum of the increases) / 100, rounded up to the tick. A modifier that
  names a skill type or a state is not read. Reported only: no score number uses it.
* The base cost is the replay's cost (the client level cost, the supports' multiplier floored, Eldritch Battery). The client rounds the
  support multiplier half away from zero (see the executable rules); the replay floors it and is not changed.

Executable rules (static analysis of the client at build 27491293, RVAs of the function starts, no code kept; stats are referenced by
Stats row + 1). The Mana cost of a use is computed at 0x27d17a5, the Life cost at 0x27d2223:
* Mana: B = total_base_mana_cost. B1 = B + trunc((mana_cost_+% + cost_+%) * B / 100), then B1 + trunc(B1 * mana_cost_+%_final / 100),
  then the same with cost_+%_final (every step truncates toward zero). Efficiency divisor D = 100 + combined_cost_efficiency_+% +
  combined_mana_cost_efficiency_+% (the second is the sum at 0x2766900, registered at 0xeae50); a divisor of 0 or less gives the maximum
  cost. X = round half away from zero of B1 * 100 / D in single precision. Then the flat virtual_skill_total_mana_cost_+ is added. The Mana
  paid is max(0, trunc((100 - P) * X / 100)), P = the share converted to Life.
* P: the sum of the conversion stats clamped to 0..100 (0x27ecea6: spells_cost_life_instead_of_mana_% for a spell,
  base_skill_cost_life_instead_of_mana_%, the life-flask and corrupted-gem terms), through scaled_skill_cost_life_instead_of_mana_%
  (0x114500) and skill_gain_life_cost_%_of_mana_cost (0x114620).
* Life (0x27d2223): L0 = total_base_life_cost + round half away (B * skill_gain_life_cost_% / 100), the percent of the BASE Mana cost;
  then the same three truncating steps with life_cost_+%, cost_+% (added), life_cost_+%_final, cost_+%_final; divisor
  100 + combined_cost_efficiency_+% + combined_life_efficiency_+% (0xeaf00); round half away; add virtual_skill_total_life_cost_+; the
  converted share of the flat added Mana cost is added; at least 0.
* Cooldown time (0x2795bf0): the stat virtual_cooldown_speed_+% plus 100, divided by 100 in single precision and floored at 0; a result of 0
  gives 0; otherwise skill_cooldown_time_ms divided by it, rounded half away from zero to a whole millisecond. The base time and the
  modifier are at 0x2795af8. No tick rounding is in these functions: the engine's tick rule is kept (unverified in the client).
* Stored uses (0x2793cc0): max(1, (max(base_cooldown_count, 1 if cooldown_modifier_ms > 0) + virtual_added_cooldown_count) * k), k = 3 with
  support_triple_number_of_cooldown_uses, 2 with support_double_number_of_cooldown_uses, else 1; 0 when there is no cooldown. From build
  27615557 on the floor is 0 (`combat.client_build`).
* The Life share P is 100 with Blood Magic, else the sum of base_skill_cost_life_instead_of_mana_% (every skill) and
  spells_cost_life_instead_of_mana_% (a cast), clamped to 0..100 as a sum (0x27ece80). The Life gain is P plus
  base_skill_gain_life_cost_%_of_mana_cost (0x27ed540): that stat adds a Life cost and leaves the Mana cost. Not read: the corrupted gem
  term and the two life flask terms.
* Energy Shield (0x27d2d00): round half away (B * base_skill_gain_es_cost_%_of_mana_cost / 100), then the three truncating steps with cost_+%
  and cost_+%_final only, and the efficiency of every resource only (0x27ed640 for the percent). The flag that pays spells in Energy Shield
  instead of Mana (0x27ed190) has no mod, passive, skill or support and is not read.
* skill_cost_base_life_equal_to_base_mana adds the base Mana cost to the base Life cost (0x27cf920).
* Costs per minute (Mana 0x27d1bc0, Life 0x27d2750, Energy Shield 0x27d30b0): the same percents and modifiers without the truncating steps,
  rounded half away at the end; the Life or Energy Shield share of the Mana cost is rounded half away before them too. The skills whose attack or cast speed changes that cost are not told apart: speed is not read there.
Not traced: that the Instant type removes added_cooldown_count_if_not_instant. That step stays a model choice.
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from fractions import Fraction

SCHEMA = "timing-mods/1"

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
# applies to every resource the skill costs (0x2767000)
ALL_EFFICIENCY = {"base_attack_skill_cost_efficiency_+%": "attack", "base_skill_cost_efficiency_+%": None}
# percent of the Mana cost paid as Life
CONVERT = {"spells_cost_life_instead_of_mana_%": "spell", "base_skill_cost_life_instead_of_mana_%": None}
GAIN_LIFE = {"base_skill_gain_life_cost_%_of_mana_cost": None}  # percent of the Mana cost also paid as Life
GAIN_ES = {"base_skill_gain_es_cost_%_of_mana_cost": None}  # percent of the Mana cost also paid as Energy Shield
LIFE_FINAL = {"blood_magic_skill_life_cost_+%_final": None}  # a term of life_cost_+%_final (0x27662d0)
BASE_LIFE = "skill_cost_base_life_equal_to_base_mana"
NO_ATTACK_MANA = "attacks_do_not_cost_mana"
DOUBLED = "mana_cost_doubled"  # the Eldritch Battery flag: a final multiplier of the Mana cost (0x2765e00)
BLOOD_MAGIC = "no_mana"  # the keystone flag `combat.mana_model` also reads
DURATION_STATS = ("base_skill_effect_duration", "base_secondary_skill_effect_duration")

VOCAB = {**{s: "recovery" for s in RECOVERY}, **{s: "uses" for s in USES}, **{s: "duration" for s in DURATION},
         **{s: "cost" for s in (*MANA_INCREASE, *LIFE_INCREASE, *MANA_EFFICIENCY, *LIFE_EFFICIENCY, *ALL_EFFICIENCY, *CONVERT,
                                *GAIN_LIFE, *GAIN_ES, *LIFE_FINAL,
                                BASE_LIFE, NO_ATTACK_MANA)}}
# Kinds whose stats change a number the scorer returns (rate, dps) and kinds only reported (or read by the opt-in sustain check).
SCORED_KINDS = ("recovery", "uses")
REPORTED_KINDS = ("duration", "cost")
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
    "base_attack_skill_cost_efficiency_+%": ("text:cost_efficiency_of_attacks",), "base_skill_cost_efficiency_+%": ("text:cost_efficiency",),
    "spells_cost_life_instead_of_mana_%": ("text:percent:spell_mana_cost_converted_to_life_cost",),
    "base_skill_cost_life_instead_of_mana_%": ("ManaCostConvertedToLife",),
    # no lexicon row: listed as unread stats
    "base_skill_gain_life_cost_%_of_mana_cost": (), "base_skill_gain_es_cost_%_of_mana_cost": (), "blood_magic_skill_life_cost_+%_final": (),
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
        return "Spell" in tags and not attack  # a warcry is neither spell nor attack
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
    instant = "Instant" in tags
    skipped = [(a, s, v, "the skill is Instant") for a, s, v in u2] if instant else []
    if instant:
        uses, u2 = 0, []
    dur, u3 = _sum(raw, DURATION, tags, attack)
    mana_inc, u4 = _sum(raw, MANA_INCREASE, tags, attack, True)
    life_inc, u5 = _sum(raw, LIFE_INCREASE, tags, attack, True)
    eff_m, u6 = _sum(raw, MANA_EFFICIENCY, tags, attack)
    eff_l, u7 = _sum(raw, LIFE_EFFICIENCY, tags, attack)
    eff_all, u8 = _sum(raw, ALL_EFFICIENCY, tags, attack)
    conv, u9 = _sum(raw, CONVERT, tags, attack)
    gain_l, u10 = _sum(raw, GAIN_LIFE, tags, attack)
    gain_es, u11 = _sum(raw, GAIN_ES, tags, attack)
    life_final, u12 = _sum(raw, LIFE_FINAL, tags, attack)
    base_life = any(s == BASE_LIFE and v for _, s, v in raw)
    no_mana = attack and any(s == NO_ATTACK_MANA and v for _, s, v in raw)
    used = u1 + u2 + u3 + u4 + u5 + u6 + u7 + u8 + u9 + u10 + u11 + u12
    used += [(a, s, v) for a, s, v in raw if s in (BASE_LIFE, NO_ATTACK_MANA) and v and (s == BASE_LIFE or attack)]
    blood = BLOOD_MAGIC in flags
    return {"recovery_increase": rec, "uses_added": uses, "duration_increase": dur, "mana_increase": mana_inc,
            "life_increase": life_inc, "mana_efficiency": eff_m, "life_efficiency": eff_l, "cost_efficiency": eff_all,
            "converted_pct": 100 if blood else min(100, max(0, conv)),
            "gain_life_pct": gain_l, "gain_es_pct": gain_es, "life_final": life_final, "base_life_cost": base_life, "no_mana_cost": no_mana, "doubled": DOUBLED in flags,
            "blood_magic": blood, "consumed": tuple(sorted(set(used))), "skipped": tuple(skipped)}


def recovery_pct(mods):
    """The cooldown recovery as a whole percent for `combat.timing.resolve` (100 for none)."""
    pct = 100 + mods["recovery_increase"]
    if pct <= 0 or int(pct) != pct:
        raise ValueError("cooldown recovery must leave a positive whole percent")
    return int(pct)


def _f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def _tdiv(n, d):
    """Integer division truncating toward zero (the client's divide by 100)."""
    q = abs(n) // d
    return q if n >= 0 else -q


def _half_away(x):
    """Truncate x + 0.5 (x + -0.5 when negative) as the client does, in single precision."""
    return int(_f32(x + (-0.5 if x < 0 else 0.5)))


def _efficient(value, divisor):
    """round half away from zero of value * 100 / divisor, in single precision. A divisor of 0 or less gives the largest cost."""
    if divisor <= 0:
        raise ValueError("cost efficiency leaves no positive divisor")
    return _half_away(_f32(_f32(_f32(float(value)) * 100.0) / _f32(float(divisor))))


def duration_ms(base, increase):
    """The effective skill effect duration in milliseconds: base x (100 + increase) / 100, rounded half away from zero (0x272e9a0, no tick).
    The added time and the final multipliers are read by `combat.action_timing`."""
    factor = 100 + increase
    if factor < 0:
        raise ValueError("duration increase leaves a negative duration")
    return int(Fraction(base) * factor / 100 + Fraction(1, 2))


def _steps(value, *percents):
    """`value` after each percent in turn, every step truncated toward zero."""
    for pct in percents:
        value += _tdiv(pct * value, 100)
    return value


def cost(paid, mods):
    """The whole amounts of one use, in the order the client computes them (see the module text): {"mana", "life", "energy_shield"}.
    `paid` is the Mana cost of the replay, which holds the doubling of Eldritch Battery: it is taken out and applied after the increases.
    A skill with no Mana cost pays nothing."""
    doubled = mods.get("doubled", False)
    paid = int(paid) // 2 if doubled else int(paid)
    cost_eff = mods["cost_efficiency"]
    share = mods["converted_pct"]
    if not paid:
        return {"mana": 0, "life": 0, "energy_shield": 0}
    mana = 0
    if not mods["no_mana_cost"]:
        b1 = _steps(paid, mods["mana_increase"]) * (2 if doubled else 1)
        mana = max(0, _tdiv((100 - share) * _efficient(b1, 100 + cost_eff + mods["mana_efficiency"]), 100))
    # Life and Energy Shield take their percent of the BASE Mana cost, then their own modifiers
    life = energy_shield = 0
    base = paid if mods["base_life_cost"] else 0
    gain = share + mods.get("gain_life_pct", 0)
    if gain > 0:
        base += _half_away(_f32(float(paid)) * _f32(gain / 100.0))
    if base:
        life = max(0, _efficient(_steps(base, mods["life_increase"], max(-100, mods.get("life_final", 0))),
                                 100 + cost_eff + mods["life_efficiency"]))
    gain = mods.get("gain_es_pct", 0)
    if gain > 0:
        energy_shield = max(0, _efficient(_half_away(_f32(float(paid)) * _f32(gain / 100.0)), 100 + cost_eff))
    return {"mana": mana, "life": life, "energy_shield": energy_shield}


def drain(per_minute, mods):
    """The costs per minute of a skill with a Mana cost per minute, after the same modifiers: {"mana", "life", "energy_shield"}. Speed that
    changes the cost of some channelled skills is not read."""
    doubled = mods.get("doubled", False)
    v = Fraction(per_minute or 0) / (2 if doubled else 1)
    cost_eff = mods["cost_efficiency"]
    share = mods["converted_pct"]

    def final(value, divisor):
        if divisor <= 0:
            raise ValueError("cost efficiency leaves no positive divisor")
        return max(0, math.floor(value * 100 / divisor + Fraction(1, 2)))

    if not v:
        return {"mana": 0, "life": 0, "energy_shield": 0}
    mana = 0
    if not mods["no_mana_cost"] and share < 100:
        mana = final(v * (100 + mods["mana_increase"]) / 100 * (2 if doubled else 1) * (100 - share) / 100,
                     100 + cost_eff + mods["mana_efficiency"])
    base = v if mods["base_life_cost"] else 0
    base += math.floor(v * max(0, share + mods.get("gain_life_pct", 0)) / 100 + Fraction(1, 2))
    life = 0 if not base else final(base * (100 + mods["life_increase"]) / 100 * (100 + max(-100, mods.get("life_final", 0))) / 100,
                                    100 + cost_eff + mods["life_efficiency"])
    es = math.floor(v * max(0, mods.get("gain_es_pct", 0)) / 100 + Fraction(1, 2))
    return {"mana": mana, "life": life, "energy_shield": final(es, 100 + cost_eff) if es else 0}
