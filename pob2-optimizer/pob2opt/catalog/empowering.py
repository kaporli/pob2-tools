"""Skills that Empower other skills, read from the client (#329): their stats, times and quality, and the rule texts beside them.

Per granted effect of the client type `EmpowersOtherSkill` that a gem row carries: its types, use time, cooldown and stored uses by
level, the stats of each stat set (constant, implicit, per level) and its quality stats. Also kept: the Power of a monster by rarity
and the time a Repeat adds, parsed from the client's keyword texts, and the final aftershock damage of the skills that state one.
Nothing here is a game value written by hand. The rules are in `combat.empower`. See docs/specs/empowering.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from . import triggered_effects as te
from .trigger_skills import monster_power

SCHEMA = "catalog.empowering/1"
EMPOWERS = "EmpowersOtherSkill"
AFTERSHOCK = "active_skill_aftershock_damage_+%_final"
_REPEAT = re.compile(r"take (\d+)% longer to perform for each time they \[?(?:Repeat\|)?Repeat\]?")
_AFTERSHOCK = re.compile(r"If not otherwise specified, the \[?(?:Aftershock\|)?Aftershock\]? will deal the same damage as the initial impact")
_KEEP = ("GrantedEffects", "GrantedEffectStatSets", "GrantedEffectStatSetsPerLevel", "GrantedEffectsPerLevel", "GrantedEffectQualityStats",
         "GemEffects", "Stats", "ActiveSkills", "ActiveSkillType")
TABLES = tuple(t for t in te.TABLES if t[0] in _KEEP) + (("KeywordPopups", ("Id", "Definition")),)


def project(tables):
    """The snapshot body of a read."""
    names = [r["Id"] for r in tables["Stats"]]
    kinds = [r["Id"] for r in tables["ActiveSkillType"]]
    effects, actives, sets = tables["GrantedEffects"], tables["ActiveSkills"], tables["GrantedEffectStatSets"]
    carried = {x for g in tables["GemEffects"] for x in [g["GrantedEffect"], *g["AdditionalGrantedEffects"]] if type(x) is int}

    def types(e):
        ref = e["ActiveSkill"]
        return sorted({kinds[t] for t in actives[ref]["ActiveSkillTypes"]}) if type(ref) is int and 0 <= ref < len(actives) else []
    rows = [i for i, e in enumerate(effects) if i in carried and not e["IsSupport"] and EMPOWERS in types(e)]
    wanted = set(rows)
    need = {s for i in rows for s in [effects[i]["StatSet"], *effects[i]["AdditionalStatSets"]]}
    levels, cooldowns, have, quality = {}, {}, {}, {}
    for r in tables["GrantedEffectStatSetsPerLevel"]:
        if r["StatSet"] in need:
            for ids, vals in ((r["FloatStats"], r["BaseResolvedValues"]), (r["AdditionalStats"], r["AdditionalStatsValues"])):
                for s, v in zip(ids, vals):
                    levels.setdefault(r["StatSet"], {}).setdefault(names[s], {})[str(r["GemLevel"])] = v
    for r in tables["GrantedEffectsPerLevel"]:
        if r["GrantedEffect"] in wanted:
            have.setdefault(r["GrantedEffect"], []).append(r["Level"])
            if r["Cooldown"] or r["StoredUses"]:
                cooldowns.setdefault(r["GrantedEffect"], {})[str(r["Level"])] = [r["Cooldown"], r["StoredUses"]]
    for r in tables["GrantedEffectQualityStats"]:
        if r["GrantedEffect"] in wanted:
            quality[r["GrantedEffect"]] = {names[s]: v for s, v in zip(r["Stats"], r["StatsValuesPermille"])}
    out = {}
    for i in rows:
        e = effects[i]
        out[e["Id"]] = {"types": types(e), "cast_ms": e["CastTime"], "levels": sorted(have.get(i, ())), "cooldown": cooldowns.get(i, {}),
                        "quality": quality.get(i, {}),
                        "parts": [te._part(sets[s], names, levels.get(s, {})) for s in [e["StatSet"], *e["AdditionalStatSets"]]]}
    index = names.index(AFTERSHOCK)
    shock = {s: v for s, r in enumerate(sets) for k, v in zip(r["ConstantStats"], r["ConstantStatsValues"]) if k == index}
    texts = {r["Id"]: r["Definition"].replace("\r", "") for r in tables["KeywordPopups"] if r["Id"] in ("Power", "Repeat", "Aftershock")}
    repeat = _REPEAT.search(texts["Repeat"])
    if not repeat or not _AFTERSHOCK.search(texts["Aftershock"]):
        raise ValueError("the client text of Repeat or Aftershock changed")
    return {"effects": dict(sorted(out.items())), "power": monster_power(texts["Power"]), "repeat_time_percent": int(repeat[1]),
            "aftershock_final": {e["Id"]: shock[e["StatSet"]] for e in effects if not e["IsSupport"] and e["StatSet"] in shock}}


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest, "files": raw["files"], "bundles": raw["bundles"]},
            **project(raw["tables"])}


def load(snapshot, digest):
    """Validate a snapshot against `digest`."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("effects"), dict)):
        raise ValueError("invalid or stale empowering snapshot")
    return snapshot
