"""Darkness, Glory and Eclipse constants from the client (#311).

Reads the stat sets of the Chayula skills and supports named in EFFECTS (constant stats and the per-level additional stats),
the cast time and cooldown of each effect level, the one number the client only gives in a skill description (the Darkness an
Engulf remnant grants), and checks that every stat id the model reads exists in the Stats table. Nothing here is a game rule
the client lacks: base Maximum Darkness, natural Darkness decay and the rate of Engulf triggers are not in these tables, so the
model takes them as declared inputs (`combat.darkness`). See docs/specs/darkness.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.darkness/1"
EFFECTS = ("EclipsePlayer", "SupportConcealPlayer", "EngulfedInDarknessFromHitWithChaosSkillsPlayer", "ShroudPlayer",
           "MeleeDaggerDaggerPlayer", "WhirlingBladesPlayer")
# Stat ids the Darkness model reads from the build's nodes and items; each must exist in the client Stats table.
READ_STATS = ("maximum_darkness", "darkness_gained_+%", "chance_to_retain_40%_of_glory_on_use_%", "glory_generation_+%",
              "gain_X_darkness_on_hit_with_chaos_skills", "gain_X_darkness_on_crit", "base_darkness_regeneration_per_minute",
              "has_no_inherent_darkness_decay", "you_count_as_low_life", "ambushing_skill_damage_+%",
              "trigger_engulfed_in_darkness_on_hit_with_chaos_skills")
# GameConstants rows (Value / Divisor): base Maximum Darkness, decay delay (ms) and loss per minute, and Darkness per Remnant. The Darkness
# per Impale and the cap on that source are read once, by `catalog.impale` (`combat.impale.eclipse_cap`), not here.
GAME = ("BaseMaximumDarkness", "BaseDarknessDecayDelayMs", "BaseDarknessLossPerMinute", "BaseDarknessFromRemnants")
# The stat sets that give an Ambushing skill more or less damage (constant stats of a skill, read from every granted effect).
AMBUSH_EFFECT_STATS = ("active_skill_damage_+%_final_when_ambushing", "active_skill_damage_+%_final_while_dual_wielding_when_ambushing")
ENGULF_TEXT = "engulfed_in_darkness"  # ActiveSkills row whose description gives the remnant's Darkness
REMNANT = re.compile(r"grants (\d+) \[Darkness\] when collected")
TABLES = (("Stats", ("Id",)), ("GrantedEffects", ("Id", "StatSet", "CastTime")),
          ("GrantedEffectStatSets", ("Id", "ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "AdditionalStats", "AdditionalStatsValues")),
          ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "Cooldown")),
          ("ActiveSkills", ("Id", "Description")), ("GameConstants", ("Id", "Value", "Divisor")),
)


def build(tables):
    stats = [r["Id"] for r in tables["Stats"]]
    missing = [s for s in READ_STATS if s not in set(stats)]
    if missing:
        raise ValueError(f"stat ids not in the client: {missing}")
    effects = {r["Id"]: (i, r) for i, r in enumerate(tables["GrantedEffects"])}
    sets = tables["GrantedEffectStatSets"]
    out = {}
    for name in EFFECTS:
        if name not in effects:
            raise ValueError(f"effect {name} not found in GrantedEffects")
        index, row = effects[name]
        stat_set = sets[row["StatSet"]]
        levels, cooldown = {}, {}
        for r in tables["GrantedEffectStatSetsPerLevel"]:
            if r["StatSet"] == row["StatSet"] and r["AdditionalStats"]:
                levels[str(r["GemLevel"])] = {stats[s]: v for s, v in zip(r["AdditionalStats"], r["AdditionalStatsValues"])}
        for r in tables["GrantedEffectsPerLevel"]:
            if r["GrantedEffect"] == index and r["Cooldown"]:
                cooldown[str(r["Level"])] = r["Cooldown"]
        out[name] = {"constants": {stats[s]: v for s, v in zip(stat_set["ConstantStats"], stat_set["ConstantStatsValues"])},
                     "levels": levels, "cast_time_ms": row["CastTime"], "cooldown_ms": cooldown}
    texts = [r["Description"] for r in tables["ActiveSkills"] if r["Id"] == ENGULF_TEXT]
    found = REMNANT.search(texts[0] or "") if texts else None
    if not found:
        raise ValueError("the Engulf in Darkness description no longer states the remnant's Darkness")
    rows = {r["Id"]: r for r in tables["GameConstants"]}
    absent = [g for g in GAME if g not in rows]
    if absent:
        raise ValueError(f"GameConstants rows not in the client: {absent}")
    game = {g: rows[g]["Value"] / rows[g]["Divisor"] for g in GAME}
    ambush = {}
    for r in tables["GrantedEffects"]:
        const = {stats[a]: v for a, v in zip(sets[r["StatSet"]]["ConstantStats"], sets[r["StatSet"]]["ConstantStatsValues"])}
        own = {k: const[k] for k in AMBUSH_EFFECT_STATS if k in const}
        if own:
            ambush[r["Id"]] = own
    if game["BaseDarknessFromRemnants"] != int(found[1]):
        raise ValueError("the remnant text and GameConstants disagree")
    return {"schema": SCHEMA, "effects": out, "remnant_darkness": int(found[1]), "game": game, "ambush_damage": ambush, "read_stats": list(READ_STATS)}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {**build(raw["tables"]), "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                                                "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("effects"), dict)):
        raise ValueError("invalid or stale darkness snapshot")
    return snapshot


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    print(snap["sources"]["steam_build"], len(snap["effects"]), content_hash(snap))


if __name__ == "__main__":
    main()
