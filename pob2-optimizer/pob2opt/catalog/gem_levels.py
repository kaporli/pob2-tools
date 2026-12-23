"""Gem levels, gem quality and supports of the client's skill gems (#373).

What the snapshot holds, and where the client keeps it:
* a gem's effect, tags, type and colour: `SkillGems`, `GemEffects` (`GemTags`). The tags decide which "+N to Level of all ... Skills"
  stats reach the gem (not `ActiveSkillTypes`);
* the stats of a tag: three `Stats` columns of `GemTags`. The pinned schema names them after another game version. By content and
  by the code that reads them they are, in file order, the level of spells with the tag, the level of every skill with the tag, and
  the level a support gives a supported skill with the tag;
* the stat of one gem ("+N to Level of all Despair Skills"): `SkillGems.GlobalSkillLevelStat`;
* the gems a unique jewel's two part line names by number: `SkillGemsForUniqueStat`;
* the levels a gem has: natural maximum (`ItemExperiencePerLevel`) and cap (the last level of the unbroken run of
  `GrantedEffectsPerLevel` levels that starts at the natural maximum);
* effects that copy the level of the gem they are socketed with: the unnamed column 37 of `GrantedEffects` (above 1);
* quality: `GrantedEffectQualityStats` (stat, permille per point, the stat sets it applies to, and an alternate list one Gemling node
  switches on);
* supports: family, lineage, and for those with level stats the skill types they fit and their `supported_*_gem_level_+` and `supported_active_skill_gem_quality_%` stats.
The rules that use them are in `combat.gem_levels`. See docs/specs/gem-levels.md."""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from .granted_skills import requirements

SCHEMA = "catalog.gem_levels/1"
PINNED_HASH = "7f210b9de7f3402b5a4e3870db0040e77b1e09c563556d9ad9ea1a51ad6b6081"  # Steam build 27491293
GEM_TYPES = ("active", "support", "meta")  # the order of the client's GemTypes enum
COLOURS = {1: "red", 2: "green", 3: "blue", 4: "white"}
SINGLE_COLUMN = "_col8"  # SupportGems: one copy over the character (offset 0x5d, read by the socketing check 0x213dc10)
RUNEFORGED = "runeforged"  # base item tag of the supports with a limit by character level (tag hash 0x424e9f87 in 0x213dc10)
PARENT_COLUMN = "_col37"  # GrantedEffects: the level scale of an effect that copies its parent gem's level
INSIDE_COLUMN = "_col14"  # GemEffects: how many skill gems a meta gem takes, below zero for no limit of its own
SUPPORT_STAT = re.compile(r"^supported_.*skill_gem_(level_\+.*|quality_%)$")
# `GemTags` columns by what they hold (see the module text), schema name first.
TAG_COLUMNS = (("LocalLevelStat", "spell"), ("LocalQualityStat", "all"), ("GlobalSpellLevelStat", "supported"))
TABLES = (
    ("Stats", ("Id",)), ("GemTags", ("Id",) + tuple(c for c, _ in TAG_COLUMNS)),
    ("SkillGems", ("BaseItemType", "GemType", "GemColour", "GlobalSkillLevelStat", "ItemExperienceType", "MinLevelReq", "GemEffects")),
    ("GemEffects", ("Id", "GrantedEffect", "AdditionalGrantedEffects", "GemTags", INSIDE_COLUMN)),
    ("ActiveSkillType", ("Id",)),
    ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets", "AllowedActiveSkillTypes", "ExcludedActiveSkillTypes",
                        PARENT_COLUMN)),
    ("GrantedEffectsPerLevel", ("GrantedEffect", "Level")),
    ("GrantedEffectStatSets", ("ConstantStats", "ConstantStatsValues", "ImplicitStats")),
    ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "FloatStats", "AdditionalStats", "AdditionalStatsValues")),
    ("GrantedEffectQualityStats", ("GrantedEffect", "Stats", "StatsValuesPermille", "ApplyToStatSets", "AltStats", "AltStatValuesPermille",
                                   "AltApplyToStatSets")),
    ("SkillGemsForUniqueStat", ("Index", "SkillGems")),
    ("SupportGems", ("SkillGem", "Family", "IsLineage", SINGLE_COLUMN)), ("SupportGemFamily", ("Id",)),
    ("BaseItemTypes", ("Tags",)), ("Tags", ("Id",)), ("KalguuranSupportGemLimitPerLevel", ("Level", "SupportCount")),
    ("ItemExperiencePerLevel", ("ItemExperienceType", "ItemCurrentLevel", "Level")),
)


def _pairs(ids, stats, values, what):
    if len(stats) != len(values):
        raise ValueError(f"{what}: stats and values differ in length")
    return [[ids[s], v] for s, v in zip(stats, values)]


def cap_of(levels, natural):
    """The last level of the unbroken run of levels that starts at the natural maximum (one below it when the effect has no such level)."""
    cap = natural
    while cap in levels:
        cap += 1
    return cap - 1


def build(tables):
    """The snapshot body from the client tables (pure; `capture` reads them)."""
    ids = [r["Id"] for r in tables["Stats"]]
    effects, gem_effects = tables["GrantedEffects"], tables["GemEffects"]
    tag_ids = [t["Id"] for t in tables["GemTags"]]
    tags = {t["Id"]: {name: ids[t[c]] for c, name in TAG_COLUMNS if t[c] is not None} for t in tables["GemTags"]}
    reqs = requirements(tables["ItemExperiencePerLevel"])
    levels = {}
    for r in tables["GrantedEffectsPerLevel"]:
        levels.setdefault(r["GrantedEffect"], set()).add(r["Level"])
    quality = {}
    for i, r in enumerate(tables["GrantedEffectQualityStats"]):
        w = f"GrantedEffectQualityStats[{i}]"
        if r["GrantedEffect"] in quality:
            raise ValueError(f"{w}: two quality rows for one effect")
        quality[r["GrantedEffect"]] = {
            "stats": _pairs(ids, r["Stats"], r["StatsValuesPermille"], w), "sets": list(r["ApplyToStatSets"]),
            "alt": _pairs(ids, r["AltStats"], r["AltStatValuesPermille"], w), "alt_sets": list(r["AltApplyToStatSets"])}
    families = [f["Id"] for f in tables["SupportGemFamily"]]
    support_gem = {r["SkillGem"]: r for r in tables["SupportGems"]}
    by_set, every = {}, {}
    for i, r in enumerate(tables["GrantedEffectStatSets"]):
        every[i] = set(r["ConstantStats"]) | set(r["ImplicitStats"])
    for r in tables["GrantedEffectStatSetsPerLevel"]:
        every.setdefault(r["StatSet"], set()).update(r["FloatStats"], r["AdditionalStats"])
        for s, v in zip(r["AdditionalStats"], r["AdditionalStatsValues"]):
            if SUPPORT_STAT.match(ids[s]):
                by_set.setdefault(r["StatSet"], {}).setdefault(ids[s], {})[str(r["GemLevel"])] = v
    gems, first = {}, {}
    for gi, g in enumerate(tables["SkillGems"]):
        for ref in g["GemEffects"]:
            ge = gem_effects[ref]
            row = ge["GrantedEffect"]
            if row is None:
                continue
            e, eid = effects[row], effects[row]["Id"]
            first.setdefault(gi, eid)
            if eid in gems:
                continue
            if not 0 <= g["GemType"] < len(GEM_TYPES):
                raise ValueError(f"SkillGems[{gi}]: gem type {g['GemType']}")
            exp = str(g["ItemExperienceType"])
            support = GEM_TYPES[g["GemType"]] == "support"  # the client gives every support gem level 1 as its first, last and cap
            natural = 1 if support else max((int(k) for k in reqs.get(exp, {})), default=1)
            have = levels.get(row, set())
            entry = {"type": GEM_TYPES[g["GemType"]], "colour": COLOURS.get(g["GemColour"], str(g["GemColour"])),
                     "tags": sorted(tag_ids[t] for t in ge["GemTags"]), "exp_type": exp, "min_level_req": g["MinLevelReq"],
                     "natural_max": natural,
                     "cap": 1 if support else min(cap_of(levels.get(x, ()), natural) for x in (row, *ge["AdditionalGrantedEffects"])),
                     "levels": [min(have), max(have)] if have else None,
                     "own_stat": None if g["GlobalSkillLevelStat"] is None else ids[g["GlobalSkillLevelStat"]],
                     "carries": [effects[a]["Id"] for a in ge["AdditionalGrantedEffects"]]}
            if GEM_TYPES[g["GemType"]] == "meta" and ge[INSIDE_COLUMN] >= 0:
                entry["inside"] = ge[INSIDE_COLUMN]
            if e[PARENT_COLUMN] > 1:
                entry["parent_level"] = e[PARENT_COLUMN]
            if row in quality:
                entry["quality"] = quality[row]
            if entry["type"] == "support":
                s = support_gem.get(gi)
                entry["family"] = sorted(families[f] for f in s["Family"]) if s else []
                entry["lineage"] = bool(s and s["IsLineage"])
                if s and s[SINGLE_COLUMN]:
                    entry["single"] = True
                base = g["BaseItemType"]
                if base is not None and RUNEFORGED in {tables["Tags"][t]["Id"] for t in tables["BaseItemTypes"][base]["Tags"]}:
                    entry["runeforged"] = True
                mine, other = {}, False
                for ref2 in [e["StatSet"]] + list(e["AdditionalStatSets"]):
                    st = tables["GrantedEffectStatSets"][ref2]
                    for x, v in zip(st["ConstantStats"], st["ConstantStatsValues"]):
                        if SUPPORT_STAT.match(ids[x]):
                            mine[ids[x]] = {"*": v}
                    mine.update(by_set.get(ref2, {}))
                    other |= any(not SUPPORT_STAT.match(ids[x]) for x in every.get(ref2, ()))
                if mine:
                    entry["level_stats"] = mine
                    entry["only_level_stats"] = not other
                    types = tables["ActiveSkillType"]
                    entry["allowed"] = [types[t]["Id"] for t in e["AllowedActiveSkillTypes"]]
                    entry["excluded"] = [types[t]["Id"] for t in e["ExcludedActiveSkillTypes"]]
            gems[eid] = entry
    # an effect with no gem of its own that copies a parent's level (a triggered skill)
    copies = {e["Id"]: e[PARENT_COLUMN] for e in effects if e[PARENT_COLUMN] > 1}
    jewel = {}
    for r in tables["SkillGemsForUniqueStat"]:
        jewel[str(r["Index"])] = sorted(first[g] for g in r["SkillGems"] if g in first)
    return {"schema": SCHEMA, "tags": tags, "gems": gems, "copies": copies, "jewel_skills": jewel, "requirements": reqs,
            "runeforged_limits": sorted([r["Level"], r["SupportCount"]] for r in tables["KalguuranSupportGemLimitPerLevel"])}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {**build(raw["tables"]), "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                                                "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest=None):
    """Validate a snapshot against `digest` (default the pinned hash)."""
    digest = PINNED_HASH if digest is None else digest
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("gems"), dict)):
        raise ValueError("invalid or stale gem levels snapshot")
    return snapshot


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snap), encoding="utf-8")
    print(snap["sources"]["steam_build"], len(snap["gems"]), "gems", len(snap["copies"]), "copies", content_hash(snap))


if __name__ == "__main__":
    main()
