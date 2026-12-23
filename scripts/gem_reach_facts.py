"""What the client says of each gem that `check_gem_levels.py` counts: whether a player can get it, which stat sets deal damage and
whether its rows differ between levels (#373). `facts(tables, granted)` is pure; `read(install, tools)` reads the tables."""
from __future__ import annotations

from pob2opt.chayula.client import read_files

NO_DAMAGE = "base_deal_no_damage"
MARK = "[DNT"  # the client's own mark on the names of items it does not use
PLAYTEST = "Playtest"  # in the id of the level progression only the playtest gems use
TABLES = (
    ("Stats", ("Id",)), ("BaseItemTypes", ("Id", "Name")), ("ItemExperienceTypes", ("Id",)),
    ("SkillGems", ("BaseItemType", "ItemExperienceType", "CraftingTypes", "GemEffects")), ("GemEffects", ("GrantedEffect",)),
    ("GrantedEffects", ("Id", "StatSet", "AdditionalStatSets")), ("GrantedEffectStatSets", ("ImplicitStats",)),
    ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "BaseMultiplier", "BaseResolvedValues", "AdditionalStatsValues", "FloatStats",
                                       "AdditionalStats", "AdditionalFlags", "SpellCritChance", "AttackCritChance")),
)


def facts(tables, granted, caps):
    """{effect id: {"out": why a player cannot get it or "", "parts": stat sets that deal damage (1 is the first), "flat": why no level
    changes it or ""}}. granted: effect ids an item, a node or a mod grants; caps: {effect id: highest level}. A gem is out when no
    uncut gem makes it (no crafting type), nothing grants it, and the client marks its item unused or gives it the playtest progression."""
    names = [r["Id"] for r in tables["Stats"]]
    rows = {}
    for r in tables["GrantedEffectStatSetsPerLevel"]:
        rows.setdefault(r["StatSet"], []).append((r["GemLevel"], {k: v for k, v in r.items() if k not in ("StatSet", "GemLevel")}))
    out = {}
    for gem in tables["SkillGems"]:
        item, exp = tables["BaseItemTypes"][gem["BaseItemType"]]["Name"], tables["ItemExperienceTypes"][gem["ItemExperienceType"]]["Id"]
        for ref in gem["GemEffects"]:
            row = tables["GemEffects"][ref]["GrantedEffect"]
            if row is None:
                continue
            effect = tables["GrantedEffects"][row]
            eid = effect["Id"]
            if eid in out or eid not in caps:
                continue
            why = "the client marks its item unused" if MARK in item else "a playtest gem" if PLAYTEST in exp else ""
            sets = [effect["StatSet"], *effect["AdditionalStatSets"]]
            parts = [i for i, s in enumerate(sets, 1)
                     if s is not None and NO_DAMAGE not in {names[x] for x in tables["GrantedEffectStatSets"][s]["ImplicitStats"]}]
            usable = [[v for n, v in rows.get(s, ()) if n <= caps[eid]] for s in sets]
            flat = ("one level" if caps[eid] == 1 else
                    "equal rows at every level" if all(v == lv[0] for lv in usable if lv for v in lv) else "")
            out[eid] = {"out": why if why and not gem["CraftingTypes"] and eid not in granted else "", "parts": parts, "flat": flat}
    return out


def read(install, tools, granted, caps):
    return facts(read_files(install, tools, (), TABLES)[3]["tables"], granted, caps)
