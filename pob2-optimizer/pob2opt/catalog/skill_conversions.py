"""Skill stat sets that carry damage conversion or gain-as stats (read by typed-hit/4, which refuses them).

A level (part 1) or additional part is listed when its stat set, primary or per-level, holds a
nonzero stat whose id contains `convert` or `gain_as`/`gained_as`. Later parts also take the
primary set's hits, since PoB concatenates the base values first.
"""
from __future__ import annotations

import re

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .stat_sets import project_parts
from .typed_damage import build
from .weapons import _field, _idx, _int, _row, _str, _table

__all__ = ["capture", "load", "project_conversions"]

SCHEMA = "catalog.skill_conversions/1"
_PATTERN = re.compile(r"convert|gain_as|gained_as")


def _stat_ids(tables):
    stats = _table(tables, "Stats")
    return [_str(_field(_row(stats, i, "Stats"), "Id", f"Stats[{i}]"), f"Stats[{i}].Id") for i in range(len(stats))]


def _pairs(row, refs, values, ids, ctx):
    r = _field(row, refs, ctx)
    v = _field(row, values, ctx) if values else [1] * len(r)
    if not isinstance(r, (list, tuple)) or not isinstance(v, (list, tuple)) or len(r) != len(v):
        raise ValueError(f"{ctx}: {refs} and {values} unpaired")
    if any(type(x) is not int for x in v):  # stat values are signed
        raise ValueError(f"{ctx}: {values} must be integers")
    return [ids[_idx(i, len(ids), ctx)] for i, x in zip(r, v) if x and _PATTERN.search(ids[_idx(i, len(ids), ctx)])]


def _hits(tables, ids, set_row, level_row):
    sets, per = _table(tables, "GrantedEffectStatSets"), _table(tables, "GrantedEffectStatSetsPerLevel")
    ctx = f"GrantedEffectStatSets[{set_row}]"
    srow = _row(sets, _idx(set_row, len(sets), ctx), "GrantedEffectStatSets")
    found = set(_pairs(srow, "ConstantStats", "ConstantStatsValues", ids, ctx))
    found |= set(_pairs(srow, "ImplicitStats", None, ids, ctx))
    if level_row is not None:
        ctx = f"GrantedEffectStatSetsPerLevel[{level_row}]"
        lrow = _row(per, _idx(level_row, len(per), ctx), "GrantedEffectStatSetsPerLevel")
        found |= set(_pairs(lrow, "FloatStats", "BaseResolvedValues", ids, ctx))
        found |= set(_pairs(lrow, "AdditionalStats", "AdditionalStatsValues", ids, ctx))
    return found


def project_conversions(tables, levels, parts):
    """Rows {effect_id, level, part, stats} for every level and part with a conversion or gain-as stat."""
    ids = _stat_ids(tables)
    primary, out = {}, []
    for lv in levels:
        found = _hits(tables, ids, lv["set_row"], lv["stat_level_row"])
        primary[lv["effect_id"], lv["level"]] = found
        if found:
            out.append({"effect_id": lv["effect_id"], "level": lv["level"], "part": 1, "stats": sorted(found)})
    for p in parts:
        found = _hits(tables, ids, p["set_row"], p["stat_level_row"]) | primary[p["effect_id"], p["level"]]
        if found:
            out.append({"effect_id": p["effect_id"], "level": p["level"], "part": p["part"], "stats": sorted(found)})
    return out


def capture(install, tools):
    inputs = read_tables(install, tools, typed3=True)
    data = build(inputs, "catalog.typed_damage/3")
    data["parts"] = project_parts(inputs[-1]["tables"], data["levels"])
    return {"schema": SCHEMA, "sources": data["sources"],
            "rows": project_conversions(inputs[-1]["tables"], data["levels"], data["parts"])}


def load(snapshot, digest):
    """Validate a snapshot and return {(effect_id, level, part): stats}."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA
            or not isinstance(snapshot.get("rows"), list) or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale skill conversions snapshot")
    out = {}
    for row in snapshot["rows"]:
        if (not isinstance(row, dict) or not isinstance(row.get("effect_id"), str)
                or type(row.get("level")) is not int or type(row.get("part")) is not int
                or not isinstance(row.get("stats"), list) or not row["stats"]):
            raise ValueError("malformed skill conversions row")
        key = row["effect_id"], row["level"], row["part"]
        if key in out:
            raise ValueError("duplicate skill conversions row")
        out[key] = tuple(row["stats"])
    return out


if __name__ == "__main__":
    import argparse
    from collections import Counter
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    stats = Counter(s for r in snap["rows"] for s in r["stats"])
    print(snap["sources"]["steam_build"], content_hash(snap), len(snap["rows"]), "refused level/parts")
    for stat, n in sorted(stats.items()):
        print(f"  {n:6d}  {stat}")
