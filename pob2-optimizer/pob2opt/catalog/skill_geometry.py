"""Skill area radius and target-count stats read from the client (#82).

Per granted effect (primary stat set): the constant stats of its `GrantedEffectStatSets` row and the additional stats
of each `GrantedEffectStatSetsPerLevel` row, limited to the area and target-count stats below. The unit of the radius
comes from the stat description file `Data/StatDescriptions/meta_gem_stat_descriptions.csd` (`divide_by_ten`: ten
radius units are one metre). `Pathfinding.base_speed` of `Character.ot` is recorded as found; its unit is not stated by
the client files read here and nothing uses it. See docs/specs/scenario-geometry.md.

Schema `/3` adds, per effect: the fork, chain distance, tertiary radius and skill-side area stats, the flag stats
(`FLAGS`, from `ImplicitStats`) per stat set, and the additional stat sets (parts 2 and up, `AdditionalStatSets`).
Part 1 of a `/3` snapshot holds the `/2` values (more stats may appear). `/2` snapshots still load with their own pin.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.skill_geometry/2"
SCHEMA_3 = "catalog.skill_geometry/3"
PINNED_HASH = "97f02ee3c1c2d55c780be56d7eb27b996ee8aab769aa3e9f1690f3bed6912076"  # Steam build 27491293, schema /2
PINNED_HASH_3 = "d0eb5a9b77e971a73fab339e9dba00557aa23b78a16fc6fc59419c391a40319d"  # Steam build 27491293, schema /3
RADIUS = "active_skill_base_area_of_effect_radius"
STATS = (RADIUS, "active_skill_base_secondary_area_of_effect_radius", "number_of_chains",
         "projectile_base_number_of_targets_to_pierce", "base_number_of_projectiles",
         "number_of_additional_projectiles", "number_of_projectiles_override")
# /3: tertiary radius, forks, chain distance (skill values) and the skill's own area stats.
STATS_3 = STATS + ("active_skill_base_tertiary_area_of_effect_radius", "number_of_additional_forks_base",
                   "arc_chain_distance", "exsanguinate_base_chain_distance", "chaining_range_+%",
                   "active_skill_area_of_effect_radius_+%_final", "active_skill_area_of_effect_+%_final",
                   "base_skill_area_of_effect_+%", "active_skill_base_radius_+",
                   "chance_to_fork_extra_projectile_%")
FLAGS = ("projectiles_fork", "projectiles_cannot_fork", "base_projectiles_cannot_chain", "skill_cannot_chain_from_enemies",
         "projectile_randomly_fork_chain_or_pierce")
# The skill's own area stats: present means the modified radius is not computed (see combat.geometry_model).
OWN_AREA = ("active_skill_area_of_effect_radius_+%_final", "active_skill_area_of_effect_+%_final",
            "base_skill_area_of_effect_+%", "active_skill_base_radius_+")
CSD = "Data/StatDescriptions/meta_gem_stat_descriptions.csd"
CHARACTER = "Metadata/Characters/Character.ot"
TABLES = (("Stats", ("Id",)), ("GrantedEffects", ("Id", "StatSet")),
          ("GrantedEffectStatSets", ("ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "AdditionalStats", "AdditionalStatsValues")))
TABLES_3 = (("Stats", ("Id",)), ("GrantedEffects", ("Id", "StatSet", "AdditionalStatSets")),
            ("GrantedEffectStatSets", ("ImplicitStats", "ConstantStats", "ConstantStatsValues")),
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


def project(tables, v3=False):
    """(effects, conflicts, gem_levels) of the primary stat set; with `v3` also (flags, parts) for every set."""
    stat_ids = [r["Id"] for r in tables["Stats"]]
    index = {n: i for i, n in enumerate(stat_ids)}
    wanted = {index[n]: n for n in (STATS_3 if v3 else STATS)}
    flag_ids = {index[n]: n for n in FLAGS} if v3 else {}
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
    flags, parts = {}, {}

    def stats_of(set_row):
        row = sets[set_row]
        const = {wanted[s]: v for s, v in zip(row["ConstantStats"], row["ConstantStatsValues"]) if s in wanted}
        levels = by_set.get(set_row, {})
        clash = sorted({n for stats in levels.values() for n in stats if n in const})
        return const, levels, clash

    for effect in tables["GrantedEffects"]:
        if effect["Id"] in seen:
            raise ValueError(f"duplicate GrantedEffects Id {effect['Id']}")
        seen.add(effect["Id"])
        row = sets[effect["StatSet"]] if 0 <= effect["StatSet"] < len(sets) else None
        if row is None:
            continue
        levels_of[effect["Id"]] = _ranges(set_levels.get(effect["StatSet"], []))
        const, levels, clash = stats_of(effect["StatSet"])
        if clash:  # the client files read here do not say whether the two values add or replace
            conflicts[effect["Id"]] = clash
        elif const or levels:
            effects[effect["Id"]] = {"constants": const, "levels": {str(k): levels[k] for k in sorted(levels)}}
        if not v3:
            continue
        refs = [effect["StatSet"]] + list(effect["AdditionalStatSets"] or ())
        if any(not 0 <= r < len(sets) for r in refs):
            raise ValueError(f"{effect['Id']}: stat set row out of range")
        found = {str(n): sorted(flag_ids[s] for s in sets[r]["ImplicitStats"] if s in flag_ids)
                 for n, r in enumerate(refs, 1)}
        found = {n: f for n, f in found.items() if f}
        if found:
            flags[effect["Id"]] = found
        if len(refs) > 1:
            extra = {}
            for n, r in enumerate(refs[1:], 2):
                c, lv, cl = stats_of(r)
                if cl:
                    conflicts[f"{effect['Id']}#{n}"] = cl
                elif c or lv:
                    extra[str(n)] = {"constants": c, "levels": {str(k): lv[k] for k in sorted(lv)},
                                     "gem_levels": _ranges(set_levels.get(r, []))}
            parts[effect["Id"]] = {"count": len(refs), "extra": extra}
    if v3:
        return effects, conflicts, levels_of, flags, parts
    return effects, conflicts, levels_of


def capture(install, tools, version=2):
    if version not in (2, 3):
        raise ValueError("version is 2 or 3")
    build, versions, digest, raw = read_files(install, tools, (CSD, CHARACTER), TABLES_3 if version == 3 else TABLES)
    for path in (CSD, CHARACTER):
        if raw["contents"].get(path) is None:
            raise ValueError(f"{path} not found in the client")
    names = ("effects", "conflicts", "gem_levels") + (("flags", "parts") if version == 3 else ())
    return {"schema": SCHEMA_3 if version == 3 else SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "radius_units_per_metre": radius_units_per_metre(raw["contents"][CSD]),
            "pathfinding_base_speed": base_speed(raw["contents"][CHARACTER]),
            **dict(zip(names, project(raw["tables"], version == 3)))}


def _pin(snapshot):
    if isinstance(snapshot, dict) and snapshot.get("schema") == SCHEMA_3:
        return PINNED_HASH_3
    return PINNED_HASH


def load(snapshot, digest=None):
    """Validate a snapshot against `digest` (default the pinned hash of its schema, /2 or /3)."""
    if not isinstance(snapshot, dict) or snapshot.get("schema") not in (SCHEMA, SCHEMA_3):
        raise ValueError("invalid or stale skill geometry snapshot")
    digest = _pin(snapshot) if digest is None else digest
    if content_hash(snapshot) != digest:
        raise ValueError("invalid or stale skill geometry snapshot")
    return snapshot


def capture_pinned(install, tools, digest=None, version=2):
    """Fresh capture, refused when its hash (which covers the Steam build and every source file hash) is not the
    pinned one. A client patch fails here."""
    snapshot = capture(install, tools, version)
    digest = _pin(snapshot) if digest is None else digest
    if content_hash(snapshot) != digest:
        raise SystemExit("stale skill geometry snapshot: " + content_hash(snapshot))
    return snapshot, digest


def _part_entry(snapshot, effect_id, part):
    """The stat entry and gem level ranges of one part (entry None when the part carries none of the stats)."""
    ranges = snapshot["gem_levels"].get(effect_id)
    if ranges is None:
        raise ValueError(f"unknown granted effect {effect_id!r}")
    if type(part) is not int or part < 1:
        raise ValueError("part is an integer >= 1")
    if part == 1:
        return snapshot["effects"].get(effect_id), ranges
    if snapshot["schema"] != SCHEMA_3:
        raise ValueError(f"part {part}: schema {snapshot['schema']} has only the primary stat set")
    info = snapshot["parts"].get(effect_id)
    if info is None or part > info["count"]:
        raise ValueError(f"{effect_id}: no part {part}")
    entry = info["extra"].get(str(part))
    return entry, (entry["gem_levels"] if entry else ranges)


def part_count(snapshot, effect_id):
    """Number of stat sets of an effect (1 on a /2 snapshot, which holds only the primary)."""
    if snapshot["schema"] != SCHEMA_3:
        return 1
    return snapshot["parts"].get(effect_id, {"count": 1})["count"]


def geometry_parts(snapshot, effect_id):
    """Part numbers whose stat set carries at least one tracked stat."""
    if effect_id not in snapshot["gem_levels"]:
        raise ValueError(f"unknown granted effect {effect_id!r}")
    out = [1] if effect_id in snapshot["effects"] else []
    if snapshot["schema"] == SCHEMA_3:
        out += sorted(int(n) for n in snapshot["parts"].get(effect_id, {"extra": {}})["extra"])
    return out


def flags_at(snapshot, effect_id, part=1):
    """Flag stats (`FLAGS`) the part's stat set lists as implicit. Empty on a /2 snapshot."""
    if effect_id not in snapshot["gem_levels"]:
        raise ValueError(f"unknown granted effect {effect_id!r}")
    if snapshot["schema"] != SCHEMA_3:
        return ()
    return tuple(snapshot["flags"].get(effect_id, {}).get(str(part), ()))


def stats_at(snapshot, effect_id, level, part=1):
    """Constant stats overlaid with the stats of one gem level of one stat set (`part` 1 is the primary). An effect with
    none of the stats gives {}. Refused: an unknown effect id, a gem level the effect lacks, an effect or part listed under
    `conflicts` (a stat both constant and per level), a part the effect does not have."""
    key = effect_id if part == 1 else f"{effect_id}#{part}"
    if key in snapshot["conflicts"]:
        raise ValueError(f"{effect_id}: stat given as constant and per level, combination rule unknown")
    entry, ranges = _part_entry(snapshot, effect_id, part)
    if not any(a <= level <= b for a, b in ranges):
        raise ValueError(f"{effect_id}: no gem level {level}")
    if entry is None:
        return {}
    return {**entry["constants"], **entry["levels"].get(str(level), {})}


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--schema", type=int, choices=(2, 3), default=2)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve(), args.schema)
    if args.out:
        args.out.write_text(json.dumps(snap), encoding="utf-8")
    print(snap["sources"]["steam_build"], content_hash(snap), len(snap["effects"]), "effects")
