"""What the client says of each gem that `check_gem_levels.py` counts: whether a player can get it, which stat sets deal damage and
whether its rows differ between levels (#373). `facts(tables, granted)` is pure; `read(install, tools)` reads the tables."""
from __future__ import annotations

from pob2opt.chayula.client import read_files

NO_DAMAGE = "base_deal_no_damage"
MARK = "[DNT"  # the client's own mark on the names of items it does not use
PLAYTEST = "Playtest"  # in the id of the level progression only the playtest gems use
TABLES = (
    ("Stats", ("Id",)), ("BaseItemTypes", ("Id", "Name")), ("ItemExperienceTypes", ("Id",)),
    ("SkillGems", ("BaseItemType", "ItemExperienceType", "CraftingTypes", "GemEffects")), ("GemEffects", ("GrantedEffect", "AdditionalGrantedEffects")),
    ("GrantedEffects", ("Id", "StatSet", "AdditionalStatSets")), ("GrantedEffectStatSets", ("ImplicitStats",)),
    ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "BaseMultiplier", "BaseResolvedValues", "AdditionalStatsValues", "FloatStats",
                                       "AdditionalStats", "AdditionalFlags", "SpellCritChance", "AttackCritChance")),
)


def facts(tables, granted, caps):
    """{effect id: {"out": why a player cannot get it or "", "parts": stat sets that deal damage (1 is the first), "flat": why no level
    changes it or ""}}. granted: effect ids an item, a node or a mod grants; caps: {effect id: highest level}. A gem is out when no
    uncut gem makes it (no crafting type) and the client marks its item unused or gives it the playtest progression. An effect is out when
    nothing grants it and every gem that holds it, as its main or as an additional effect, is out."""
    names = [r["Id"] for r in tables["Stats"]]
    rows = {}
    for r in tables["GrantedEffectStatSetsPerLevel"]:
        rows.setdefault(r["StatSet"], []).append((r["GemLevel"], {k: v for k, v in r.items() if k not in ("StatSet", "GemLevel")}))
    held = {}  # effect -> why each gem that holds it is out, "" for one that is not
    for gem in tables["SkillGems"]:
        item, exp = tables["BaseItemTypes"][gem["BaseItemType"]]["Name"], tables["ItemExperienceTypes"][gem["ItemExperienceType"]]["Id"]
        why = "the client marks its item unused" if MARK in item else "a playtest gem" if PLAYTEST in exp else ""
        for ref in gem["GemEffects"]:
            holds = tables["GemEffects"][ref]
            for row in [holds["GrantedEffect"], *(holds.get("AdditionalGrantedEffects") or ())]:
                if row is not None and tables["GrantedEffects"][row]["Id"] in caps:
                    held.setdefault(row, []).append("" if gem["CraftingTypes"] else why)
    out = {}
    for row, whys in held.items():
        effect = tables["GrantedEffects"][row]
        eid = effect["Id"]
        sets = [effect["StatSet"], *effect["AdditionalStatSets"]]
        parts = [i for i, s in enumerate(sets, 1)
                 if s is not None and NO_DAMAGE not in {names[x] for x in tables["GrantedEffectStatSets"][s]["ImplicitStats"]}]
        usable = [[v for n, v in rows.get(s, ()) if n <= caps[eid]] for s in sets]
        flat = ("one level" if caps[eid] == 1 else
                "equal rows at every level" if all(v == lv[0] for lv in usable if lv for v in lv) else "")
        out[eid] = {"out": "" if eid in granted or "" in whys else whys[0], "parts": parts, "flat": flat}
    return out


def read(install, tools, granted, caps):
    return facts(read_files(install, tools, (), TABLES)[3]["tables"], granted, caps)
