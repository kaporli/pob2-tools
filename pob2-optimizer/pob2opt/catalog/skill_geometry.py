"""Skill area radius and target-count stats read from the client (#82).

Per granted effect (primary stat set): the constant stats of its `GrantedEffectStatSets` row and the additional stats
of each `GrantedEffectStatSetsPerLevel` row, limited to the area and target-count stats below. The unit of the radius
comes from the stat description file `Data/StatDescriptions/meta_gem_stat_descriptions.csd` (`divide_by_ten`: ten
radius units are one metre). `Pathfinding.base_speed` of `Character.ot` is recorded as found; its unit is not stated by
the client files read here and nothing uses it. See docs/specs/scenario-geometry.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.skill_geometry/2"
PINNED_HASH = "97f02ee3c1c2d55c780be56d7eb27b996ee8aab769aa3e9f1690f3bed6912076"  # Steam build 27491293
RADIUS = "active_skill_base_area_of_effect_radius"
STATS = (RADIUS, "active_skill_base_secondary_area_of_effect_radius", "number_of_chains",
         "projectile_base_number_of_targets_to_pierce", "base_number_of_projectiles",
         "number_of_additional_projectiles", "number_of_projectiles_override")
CSD = "Data/StatDescriptions/meta_gem_stat_descriptions.csd"
CHARACTER = "Metadata/Characters/Character.ot"
TABLES = (("Stats", ("Id",)), ("GrantedEffects", ("Id", "StatSet")),
          ("GrantedEffectStatSets", ("ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "AdditionalStats", "AdditionalStatsValues")))


def radius_units_per_metre(csd_text):
    """Divisor the radius stat description applies: 10 when its text uses divide_by_ten."""
    text = csd_text.replace("\r", "")
    at = re.search(r"^\s*\d+ " + RADIUS + r"\b", text, re.M)
    if not at:
        raise ValueError("radius stat description not found")
    block = text[at.start():text.find("lang", at.start())]
    if "divide_by_ten_1dp_if_required" not in block or "metre" not in block:
        raise ValueError("radius stat description does not divide by ten and name metres")
    return 10


def base_speed(ot_text):
    m = re.search(r"^Pathfinding\s*\{\s*base_speed\s*=\s*(\d+)\s*\}", ot_text.replace("\r", ""), re.M)
    if not m:
        raise ValueError("Pathfinding base_speed not found")
    return int(m.group(1))


def _ranges(levels):
    out = []
    for v in sorted(levels):
        if out and v == out[-1][1] + 1:
            out[-1][1] = v
        else:
            out.append([v, v])
    return out


def project(tables):
    stat_ids = [r["Id"] for r in tables["Stats"]]
    index = {n: i for i, n in enumerate(stat_ids)}
    wanted = {index[n]: n for n in STATS}
    sets = tables["GrantedEffectStatSets"]
    per_level = {}
    for row in tables["GrantedEffectStatSetsPerLevel"]:
        key = (row["StatSet"], row["GemLevel"])
        if key in per_level:
            raise ValueError(f"duplicate per-level row {key}")
        per_level[key] = row
    by_set = {}
    for (set_row, level), row in per_level.items():
        stats = {wanted[s]: v for s, v in zip(row["AdditionalStats"], row["AdditionalStatsValues"]) if s in wanted}
        if stats:
            by_set.setdefault(set_row, {})[level] = stats
    effects, seen, conflicts, levels_of = {}, set(), {}, {}
    set_levels = {}
    for set_row, level in per_level:
        set_levels.setdefault(set_row, []).append(level)
    for effect in tables["GrantedEffects"]:
        if effect["Id"] in seen:
            raise ValueError(f"duplicate GrantedEffects Id {effect['Id']}")
        seen.add(effect["Id"])
        row = sets[effect["StatSet"]] if 0 <= effect["StatSet"] < len(sets) else None
        if row is None:
            continue
        levels_of[effect["Id"]] = _ranges(set_levels.get(effect["StatSet"], []))
        const = {wanted[s]: v for s, v in zip(row["ConstantStats"], row["ConstantStatsValues"]) if s in wanted}
        levels = by_set.get(effect["StatSet"], {})
        clash = sorted({n for stats in levels.values() for n in stats if n in const})
        if clash:  # the client files read here do not say whether the two values add or replace
            conflicts[effect["Id"]] = clash
        elif const or levels:
            effects[effect["Id"]] = {"constants": const, "levels": {str(k): levels[k] for k in sorted(levels)}}
    return effects, conflicts, levels_of


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (CSD, CHARACTER), TABLES)
    for path in (CSD, CHARACTER):
        if raw["contents"].get(path) is None:
            raise ValueError(f"{path} not found in the client")
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "radius_units_per_metre": radius_units_per_metre(raw["contents"][CSD]),
            "pathfinding_base_speed": base_speed(raw["contents"][CHARACTER]),
            **dict(zip(("effects", "conflicts", "gem_levels"), project(raw["tables"])))}


def load(snapshot, digest=None):
    """Validate a snapshot against `digest` (default the pinned hash)."""
    digest = PINNED_HASH if digest is None else digest
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA
            or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale skill geometry snapshot")
    return snapshot


def capture_pinned(install, tools, digest=None):
    """Fresh capture, refused when its hash (which covers the Steam build and every source file hash) is not the
    pinned one. A client patch fails here."""
    digest = PINNED_HASH if digest is None else digest
    snapshot = capture(install, tools)
    if content_hash(snapshot) != digest:
        raise SystemExit("stale skill geometry snapshot: " + content_hash(snapshot))
    return snapshot, digest


def stats_at(snapshot, effect_id, level):
    """Constant stats overlaid with the stats of one gem level (the primary stat set). An effect with none of the
    stats gives {}. Refused: an unknown effect id, a gem level the effect lacks, an effect listed under `conflicts`
    (a stat both constant and per level)."""
    if effect_id in snapshot["conflicts"]:
        raise ValueError(f"{effect_id}: stat given as constant and per level, combination rule unknown")
    ranges = snapshot["gem_levels"].get(effect_id)
    if ranges is None:
        raise ValueError(f"unknown granted effect {effect_id!r}")
    if not any(a <= level <= b for a, b in ranges):
        raise ValueError(f"{effect_id}: no gem level {level}")
    effect = snapshot["effects"].get(effect_id)
    if effect is None:
        return {}
    return {**effect["constants"], **effect["levels"].get(str(level), {})}


if __name__ == "__main__":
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
    print(snap["sources"]["steam_build"], content_hash(snap), len(snap["effects"]), "effects")
