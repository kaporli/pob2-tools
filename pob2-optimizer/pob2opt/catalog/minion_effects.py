"""Client data of the effects minions use besides their weapon attack (#330): the base damage of their spells, the command skills with the
summon skill of the same gem, and the varieties without an AI. Part of the `catalog.minion_model` snapshot.

Sources:
* GrantedEffectStatSets BaseEffectiveness, IncrementalEffectiveness, DamageIncrementalEffectiveness and GrantedEffectStatSetsPerLevel of
  the effect's first stat set; GameConstants SkillDamage*. The rule is client function 0x2b493b0, its row choice 0x2b48c00.
* SkillGems.GemEffects, GemEffects: a command skill and the summon skill it belongs to come from one gem.
* MonsterVarieties.AISFile: the file NoAi.ais marks a monster that does nothing on its own. The other AI files are named by the table but
  are not among the client's files (`scripts/minion_ai_files.py`), so how a monster chooses between its effects is not known.
"""
from __future__ import annotations

from fractions import Fraction
from math import floor

NO_AI = "/noai.ais"
CONSTANTS = ("SkillDamageBaseEffectiveness", "SkillDamageIncrementalEffectiveness")
EXPONENTIAL, DAMAGE = 3, "DamageValue"
SET_COLUMNS = ("BaseEffectiveness", "IncrementalEffectiveness", "DamageIncrementalEffectiveness")
LEVEL_COLUMNS = ("StatSet", "GemLevel", "ActorLevel", "SpellCritChance", "FloatStats", "FloatStatsValues", "StatInterpolations",
                 "InterpolationBases")
TABLES = (("GrantedEffectStatSetsPerLevel", LEVEL_COLUMNS), ("EffectivenessCostConstants", ("Id",)),
          ("SkillGems", ("GemEffects",)), ("GemEffects", ("GrantedEffect", "AdditionalGrantedEffects")))


def spell_part(stat):
    """("min" or "max", damage type) of a base spell damage stat, else None."""
    head, _, tail = stat.partition("_base_")
    if head not in ("spell_minimum", "spell_maximum") or not tail.endswith("_damage"):
        return None
    return head[6:9], tail[:-len("_damage")]


def _number(x):
    """A client float as the decimal it was written as (six places)."""
    return str(Fraction(str(round(x, 6))))


def capture(t, stats, wanted, varieties):
    """{"constants", "spells", "commands", "no_ai"} for the effect rows `wanted` (GrantedEffects) and the monster rows `varieties`."""
    effects, sets = t["GrantedEffects"], t["GrantedEffectStatSets"]
    constants = {r["Id"]: str(Fraction(r["Value"], r["Divisor"])) for r in t["GameConstants"] if r["Id"] in CONSTANTS}
    if sorted(constants) != sorted(CONSTANTS):
        raise ValueError("GameConstants lacks one of " + ", ".join(CONSTANTS))
    levels = {}
    for r in t["GrantedEffectStatSetsPerLevel"]:
        levels.setdefault(r["StatSet"], []).append(r)
    bases = [r["Id"] for r in t["EffectivenessCostConstants"]]
    spells = {}
    for e in sorted(wanted):
        rows = []
        for r in sorted(levels.get(effects[e]["StatSet"], ()), key=lambda r: (r["ActorLevel"], r["GemLevel"])):
            row = {}
            for i, stat in enumerate(r["FloatStats"]):
                part = spell_part(stats[stat])
                if part is None:
                    continue
                if r["StatInterpolations"][i] != EXPONENTIAL or bases[r["InterpolationBases"][i]] != DAMAGE:
                    raise ValueError(f"{effects[e]['Id']}: base spell damage that does not scale by the damage effectiveness")
                row.setdefault(part[1], {})[part[0]] = _number(r["FloatStatsValues"][i])
            if row:
                rows.append({"level": int(r["ActorLevel"]), "crit": r["SpellCritChance"], "damage": row})
        if rows:
            spells[effects[e]["Id"]] = {"effectiveness": [_number(sets[effects[e]["StatSet"]][c]) for c in SET_COLUMNS], "rows": rows}
    kinds = [r["Id"] for r in t["ActiveSkillType"]]

    def types(e):
        a = effects[e]["ActiveSkill"]
        return set() if a is None else {kinds[x] for x in t["ActiveSkills"][a]["ActiveSkillTypes"]}

    commands = {}
    for gem in t["SkillGems"]:
        found = [e for g in gem["GemEffects"] for e in [t["GemEffects"][g]["GrantedEffect"], *t["GemEffects"][g]["AdditionalGrantedEffects"]]
                 if e is not None]
        summons = {effects[e]["Id"] for e in found if "CreatesMinion" in types(e)}
        for e in found:
            if "CommandsMinions" in types(e):
                commands.setdefault(effects[e]["Id"], set()).update(summons)
    no_ai = sorted(r["Id"] for r in varieties if ("/" + (r["AISFile"] or "")).lower().endswith(NO_AI))
    return {"constants": constants, "spells": spells, "commands": {k: sorted(v) for k, v in sorted(commands.items())}, "no_ai": no_ai}


def scaled(value, effectiveness, constants, level):
    """A damage value of an effect at `level`: value x (base constant + incremental constant x (level - 1)) x effectiveness x (1 + incremental x
    (level - 1)) x (1 + damage incremental)^(level - 1), rounded half away from zero; a result from -0.5 to 1 is 1."""
    n, (base, inc, dmg) = level - 1, effectiveness
    v = value * (constants[0] + constants[1] * n) * base * (1 + inc * n) * (1 + dmg) ** n
    return 1 if -0.5 <= v <= 1 else int(floor(abs(v) + Fraction(1, 2))) * (1 if v > 0 else -1)


def spell_base(model, effect, level):
    """({type: (min, max)}, critical chance percent) of a spell before modifiers for a minion of `level`; None when the effect has no base
    spell damage. The row is the last one the level reaches."""
    e = model["effects"]["spells"].get(effect)
    if e is None:
        return None
    row = max((r for r in e["rows"] if r["level"] <= level), key=lambda r: r["level"], default=e["rows"][0])
    constants, rates = [Fraction(model["effects"]["constants"][k]) for k in CONSTANTS], [Fraction(x) for x in e["effectiveness"]]

    def value(x):
        return scaled(Fraction(x), rates, constants, level)
    return {t: (value(d["min"]), value(d["max"])) for t, d in row["damage"].items()}, Fraction(row["crit"], 100)
