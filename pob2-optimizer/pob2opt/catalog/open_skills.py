"""What the hit needs to take weapon bases and skills it used to refuse, read from the client (#391). See docs/specs/open-skills.md.

`display_only`: the implicit mods of weapon bases that have no stat, no granted effect and only the mod family
`DisplayOnlyCharacterSkill`. They print the skill a weapon class gives (Spear Throw, Parry) and change nothing else.
`skills`: the stat ids of every stat set of every gem effect, so a score can say which of them the hit does not read.
`lucky_rolls`: how often a lucky value is rolled, from the keyword text.
"""
from __future__ import annotations

import hashlib

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.open_skills/1"
FAMILY = "DisplayOnlyCharacterSkill"
LUCKY_SHA256 = "0dd0aefb2fe61a04e16d1c7ce8ec6210f2d1de12c09b0271557af8a4975c6eb3"  # the keyword text that says a lucky value is the better of two rolls
_STATS = tuple(f"Stat{n}" for n in range(1, 9))
TABLES = (("Stats", ("Id",)), ("ModFamily", ("Id",)), ("Mods", ("Id", "Families", "GrantedEffectsPerLevel") + _STATS),
          ("BaseItemTypes", ("Id", "Implicit_Mods")), ("WeaponTypes", ("BaseItemType",)), ("ModGrantedSkills", ("Mod",)),
          ("GemEffects", ("GrantedEffect", "AdditionalGrantedEffects")),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets")),
          ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "IgnoredStats")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "FloatStats", "AdditionalStats", "AdditionalFlags")),
          ("KeywordPopups", ("Id", "Definition")))


def display_only(tables):
    """Ids of the display-only weapon implicits. A mod without stats that is not of the family is an error, not a display mod."""
    mods, families = tables["Mods"], tables["ModFamily"]
    granting = {r["Mod"] for r in tables["ModGrantedSkills"]}
    rows = {m for w in tables["WeaponTypes"] for m in tables["BaseItemTypes"][w["BaseItemType"]]["Implicit_Mods"] or ()}
    out = []
    for i in sorted(rows):
        mod = mods[i]
        if any(mod[s] is not None for s in _STATS):
            continue
        if [families[f]["Id"] for f in mod["Families"] or ()] != [FAMILY] or mod["GrantedEffectsPerLevel"] or i in granting:
            raise ValueError(f"weapon implicit {mod['Id']} has no stat and is not display only")
        out.append(mod["Id"])
    return sorted(out)


def skill_sets(tables):
    """{effect id: [[stat set id, [stat ids], [ignored stat ids]], ...]} of every non-support gem effect, primary set first. A later set
    has the stats of the primary set without its ignored ones, and its own."""
    names = [s["Id"] for s in tables["Stats"]]
    sets, effects = tables["GrantedEffectStatSets"], tables["GrantedEffects"]
    stats = {i: set(r["ImplicitStats"] or ()) | set(r["ConstantStats"] or ()) for i, r in enumerate(sets)}
    for r in tables["GrantedEffectStatSetsPerLevel"]:
        stats[r["StatSet"]] |= set(r["FloatStats"] or ()) | set(r["AdditionalStats"] or ()) | set(r["AdditionalFlags"] or ())
    rows = {e for g in tables["GemEffects"] for e in [g["GrantedEffect"], *(g["AdditionalGrantedEffects"] or ())] if e is not None}
    return {effects[e]["Id"]: [[sets[s]["Id"], sorted(names[i] for i in stats[s]), sorted(names[i] for i in sets[s]["IgnoredStats"] or ())]
                               for s in [effects[e]["StatSet"], *(effects[e]["AdditionalStatSets"] or ())] if s is not None]
            for e in sorted(rows) if not effects[e]["IsSupport"]}


def project(tables):
    text = {r["Id"]: r["Definition"] for r in tables["KeywordPopups"]}.get("Lucky")
    if hashlib.sha256((text or "").encode("utf-8")).hexdigest() != LUCKY_SHA256:
        raise ValueError("the Lucky keyword is not the recorded wording")
    return {"display_only": display_only(tables), "lucky_rolls": 2, "skills": skill_sets(tables)}


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {"schema": SCHEMA, "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                                          "files": raw["files"], "bundles": raw["bundles"]}, **project(raw["tables"])}


def load(snapshot, digest):
    """Validate a snapshot against `digest`."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("display_only"), list) or not isinstance(snapshot.get("skills"), dict)
            or type(snapshot.get("lucky_rolls")) is not int or snapshot["lucky_rolls"] < 2):
        raise ValueError("invalid or stale open skills snapshot")
    return snapshot
