"""Triggered skills outside the Energy gems, read from the client (#329): what triggers them, how often they can, what they carry.

Per granted effect of the client type `Triggered` that a gem row carries (an item, a passive or a support grants it) or that a
support's gem row adds: its types, cast time, cooldown and stored uses by level, the constant, implicit and per-level stats of each
of its stat sets, its quality stats, and what grants it (item modifiers and passives with their stats, supports with theirs and the skill types
they allow). Also kept: the client's own list of trigger stats (`TriggerStats`) and the English text of every trigger stat and
granting stat (`text`). Nothing here is a game value written by hand. The rules are in `combat.triggered`. See
docs/specs/triggered-skills.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.triggered_effects/1"
CSDS = ("Data/StatDescriptions/skill_stat_descriptions.csd", "Data/StatDescriptions/stat_descriptions.csd",
        "Data/StatDescriptions/gem_stat_descriptions.csd")
TRIGGERED = "Triggered"
# Spell damage by level is read by the hit model from its own snapshot; it is not copied here.
_SPELL_DAMAGE = re.compile(r"^(spell|secondary)_(minimum|maximum)_base_\w+_damage$")
TABLES = (("Stats", ("Id",)), ("TriggerStats", ("Stat",)),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets", "ActiveSkill", "CastTime", "AllowedActiveSkillTypes",
                              "ExcludedActiveSkillTypes")),
          ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "FloatStats", "BaseResolvedValues", "AdditionalStats",
                                             "AdditionalStatsValues")),
          ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "Cooldown", "StoredUses")),
          ("GrantedEffectQualityStats", ("GrantedEffect", "Stats", "StatsValuesPermille")),
          ("ActiveSkillType", ("Id",)), ("ActiveSkills", ("Id", "ActiveSkillTypes")),
          ("GemEffects", ("Id", "GrantedEffect", "AdditionalGrantedEffects")), ("SkillGems", ("GemEffects",)),
          ("ModGrantedSkills", ("Mod", "Skill")),
          ("Mods", ("Id",) + tuple(f"Stat{n}" for n in range(1, 9)) + tuple(f"Stat{n}Value" for n in range(1, 9))),
          ("PassiveSkills", ("Id", "PassiveSkillGraphId", "GrantedSkill", "Stats", "Stat1Value", "Stat2Value", "Stat3Value", "Stat4Value")))


def english(csd_text, wanted):
    """{stat id: first English line that is not the table line} of the stats in `wanted`."""
    out = {}
    for block in re.split(r"^description[^\n]*\n", csd_text.replace("\r", ""), flags=re.M)[1:]:
        lines = block.split("\n")
        ids = lines[0].split()[1:]
        hit = [s for s in ids if s in wanted and s not in out]
        if not hit:
            continue
        for ln in lines[1:]:
            if ln.strip().startswith("lang "):
                break
            quoted = re.search(r'"(.*)"', ln)
            if quoted and "table_only" not in ln:
                out.update({s: quoted[1] for s in hit})
                break
    return out


def _part(row, names, levels):
    """One stat set: {"set", "constants", "implicit", "levels"}; a level stat with one value over all levels is a constant."""
    const = {names[s]: v for s, v in zip(row["ConstantStats"], row["ConstantStatsValues"])}
    out = {}
    for stat, by in levels.items():
        if _SPELL_DAMAGE.match(stat):
            continue
        out[stat] = by
    return {"set": row["Id"], "constants": const, "implicit": sorted(names[s] for s in row["ImplicitStats"]), "levels": out}


def project(tables, keep=None):
    """(effects, supports, trigger stat ids) of a read. keep(id, types, ids on its gem rows): the effects to take, also those a gem only
    adds (`catalog.event_effects`). By default those of the client type Triggered that a gem row leads with or a support adds."""
    names = [r["Id"] for r in tables["Stats"]]
    kinds = [r["Id"] for r in tables["ActiveSkillType"]]
    effects, actives, sets = tables["GrantedEffects"], tables["ActiveSkills"], tables["GrantedEffectStatSets"]
    primary, carried, added_by = {}, {}, {}  # effect row -> gem effect rows; and the support effect rows that add it
    for g, row in enumerate(tables["GemEffects"]):
        main = row["GrantedEffect"]
        if type(main) is not int:
            continue
        primary.setdefault(main, []).append(g)
        for x in row["AdditionalGrantedEffects"]:
            carried.setdefault(x, []).append(main)
            if effects[main]["IsSupport"]:
                added_by.setdefault(x, []).append(main)

    def types(e):
        ref = e["ActiveSkill"]
        return {kinds[t] for t in actives[ref]["ActiveSkillTypes"]} if type(ref) is int and 0 <= ref < len(actives) else set()
    if keep is None:
        rows = [i for i, e in enumerate(effects) if not e["IsSupport"] and (i in primary or i in added_by) and TRIGGERED in types(e)]
    else:
        mates = {}
        for row in tables["GemEffects"]:
            on = [x for x in (row["GrantedEffect"], *row["AdditionalGrantedEffects"]) if type(x) is int]
            for x in on:
                mates.setdefault(x, set()).update(effects[y]["Id"] for y in on)
        rows = [i for i in sorted(mates) if not effects[i]["IsSupport"] and keep(effects[i]["Id"], types(effects[i]), mates[i])]
    support_rows = sorted({s for i in rows for s in added_by.get(i, ())})
    need = {s for i in rows for s in [effects[i]["StatSet"], *effects[i]["AdditionalStatSets"]]} | {effects[i]["StatSet"] for i in support_rows}
    levels = {}
    for r in tables["GrantedEffectStatSetsPerLevel"]:
        if r["StatSet"] in need:
            for ids, vals in ((r["FloatStats"], r["BaseResolvedValues"]), (r["AdditionalStats"], r["AdditionalStatsValues"])):
                for s, v in zip(ids, vals):
                    levels.setdefault(r["StatSet"], {}).setdefault(names[s], {})[str(r["GemLevel"])] = v
    wanted = set(rows)
    cooldowns, have_levels = {}, {}
    for r in tables["GrantedEffectsPerLevel"]:
        if r["GrantedEffect"] in wanted:
            have_levels.setdefault(r["GrantedEffect"], []).append(r["Level"])
            if r["Cooldown"] or r["StoredUses"]:
                cooldowns.setdefault(r["GrantedEffect"], {})[str(r["Level"])] = [r["Cooldown"], r["StoredUses"]]
    quality = {}
    for r in tables["GrantedEffectQualityStats"]:
        if r["GrantedEffect"] in wanted:
            quality[r["GrantedEffect"]] = {names[s]: v for s, v in zip(r["Stats"], r["StatsValuesPermille"])}
    gem_of = {}
    for i, g in enumerate(tables["SkillGems"]):
        for x in g["GemEffects"] or []:
            gem_of.setdefault(x, []).append(i)
    grants = {}  # skill gem row -> grants
    for r in tables["ModGrantedSkills"]:
        m = tables["Mods"][r["Mod"]]
        stats = {names[m[f"Stat{n}"]]: m[f"Stat{n}Value"] for n in range(1, 9) if m[f"Stat{n}"] is not None}
        grants.setdefault(r["Skill"], []).append({"kind": "mod", "id": m["Id"], "stats": stats})
    for r in tables["PassiveSkills"]:
        if r["GrantedSkill"] is not None:
            stats = {names[s]: r[f"Stat{n}Value"] for n, s in enumerate(r["Stats"][:4], 1)}
            grants.setdefault(r["GrantedSkill"], []).append({"kind": "node", "id": r["PassiveSkillGraphId"], "stats": stats})
    ids = [e["Id"] for e in effects]
    out = {}
    for i in rows:
        e = effects[i]
        given = [g for fx in primary.get(i, ()) for gem in gem_of.get(fx, ()) for g in grants.get(gem, ())]
        given += [{"kind": "support", "id": ids[s], "stats": {}} for s in sorted(added_by.get(i, ()))]
        out[ids[i]] = {"types": sorted(types(e)), "cast_ms": e["CastTime"], "levels": sorted(have_levels.get(i, ())),
                       "cooldown": cooldowns.get(i, {}), "quality": quality.get(i, {}), "grants": given,
                       "parts": [_part(sets[s], names, levels.get(s, {})) for s in [e["StatSet"], *e["AdditionalStatSets"]]]}
    supports = {}
    for i in support_rows:
        e = effects[i]
        supports[ids[i]] = {**_part(sets[e["StatSet"]], names, levels.get(e["StatSet"], {})),
                            "allowed": [kinds[t] for t in e["AllowedActiveSkillTypes"]],
                            "excluded": [kinds[t] for t in e["ExcludedActiveSkillTypes"]]}
    return dict(sorted(out.items())), supports, sorted({names[r["Stat"]] for r in tables["TriggerStats"]})


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, CSDS, TABLES)
    effects, supports, triggers = project(raw["tables"])
    wanted = set(triggers) | {s for e in effects.values() for g in e["grants"] for s in g["stats"]}
    wanted |= {s for x in supports.values() for s in [*x["constants"], *x["implicit"], *x["levels"]]}
    wanted |= {s for e in effects.values() for p in e["parts"] for s in [*p["constants"], *p["implicit"], *p["levels"]]
               if "trigger" in s or "interval" in s or "frequency" in s or "cast_" in s}
    text = {}
    for path in CSDS:
        if raw["contents"].get(path) is None:
            raise ValueError(f"{path} not found in the client")
        text = {**english(raw["contents"][path], wanted), **text}
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest, "files": raw["files"], "bundles": raw["bundles"]},
            "trigger_stats": triggers, "text": dict(sorted(text.items())), "supports": supports, "effects": effects}


def load(snapshot, digest):
    """Validate a snapshot against `digest`."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("effects"), dict)):
        raise ValueError("invalid or stale triggered effects snapshot")
    return snapshot


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="write the snapshot here (keep it out of the repository: client content)")
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snap, sort_keys=True), encoding="utf-8")
    print(snap["sources"]["steam_build"], len(snap["effects"]), content_hash(snap))


if __name__ == "__main__":
    main()
