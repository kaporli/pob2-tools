"""Skill stat sets that carry damage conversion or gain-as stats.

A level (part 1) or additional part is listed when its stat set, primary or per-level, holds a
nonzero stat whose id contains `convert` or `gain_as`/`gained_as`. Later parts also take the
primary set's hits, since PoB concatenates the base values first.

`catalog.skill_conversions/1` lists the stat ids only; typed-hit/4 refuses those rows.
`/2` also matches `add_as`/`added_as` and other damage gain wording, and per row records `mods` (the unconditional stats mapped to
PoB's mod names by Data/SkillStatMap.lua at 2e216b1, values summed over the sets as CalcActiveSkill.lua
84 does) and `refused` (the others, with a reason). typed-hit/5 models rows without `refused`.
`/2` lists every level and part, with `area`: whether the stat set deals area damage, the Area source for
typed-hit/5. PoB takes the hit's Area mod flag from the stat set's `baseFlags.area` (CalcActiveSkill.lua 180-187
copy the flags, 626-628 turn them into ModFlag.Area), which its skill data sets from the `is_area_damage`
stat (Data/Skills/act_*.lua: `area = true, -- is_area_damage stat`). Here: `is_area_damage` is an implicit
stat of the set, or a constant, per-level or additional stat with a nonzero value. The set's own stats only:
a part does not inherit the primary set's flag. The skill type Area does not set it.
"""
from __future__ import annotations

import re

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .stat_sets import project_parts
from .typed_damage import build
from .weapons import _field, _idx, _int, _row, _str, _table

__all__ = ["areas", "capture", "details", "load", "project_conversions", "refusal"]

SCHEMA = "catalog.skill_conversions/1"
SCHEMA2 = "catalog.skill_conversions/2"
_PATTERNS = {SCHEMA: re.compile(r"convert|gain_as|gained_as"),
             # /2 also catches other gain wording ("twister_gain_%_elemental_damage_of_..."): a damage stat
             # with gain or gained, unless it concerns a resource.
             SCHEMA2: re.compile(r"convert|gain_as|gained_as|add_as|added_as|"
                                 r"^(?!.*(?:life|mana|energy_shield|charge|leech|ward|spirit|rage))(?=.*damage)(?=.*gain)")}
AREA_STAT = "is_area_damage"
_ORDER = ("physical", "lightning", "cold", "fire", "chaos")


def _stat_map():
    """stat id -> PoB mod name for the unconditional BASE mods of SkillStatMap.lua (1258-1337, 1360-1434)."""
    out, cap = {}, str.capitalize
    # Skill<From>DamageConvertTo<To> under active_skill_base_<from>_ and skill_<from>_ ids. The skill_ ids
    # lack cold to lightning, fire to lightning and fire to cold.
    full = {"physical": ("lightning", "cold", "fire", "chaos"), "lightning": ("chaos", "fire", "cold"),
            "cold": ("fire", "lightning", "chaos"), "fire": ("cold", "lightning", "chaos")}
    short = {**full, "cold": ("fire", "chaos"), "fire": ("chaos",)}
    for prefix, table in (("active_skill_base", full), ("skill", short)):
        for src, dsts in table.items():
            for dst in dsts:
                out[f"{prefix}_{src}_damage_%_to_convert_to_{dst}"] = f"Skill{cap(src)}DamageConvertTo{cap(dst)}"
    for t in _ORDER:  # DamageGainAs<To>: every source type
        out[f"active_skill_base_all_damage_%_to_gain_as_{t}"] = f"DamageGainAs{cap(t)}"
        out[f"non_skill_base_all_damage_%_to_gain_as_{t}"] = f"DamageGainAs{cap(t)}"
    for t in ("lightning", "cold", "fire", "chaos"):
        out[f"physical_damage_%_to_add_as_{t}"] = f"PhysicalDamageGainAs{cap(t)}"
    for t in ("cold", "fire"):
        out[f"active_skill_base_physical_damage_%_to_gain_as_{t}"] = f"PhysicalDamageGainAs{cap(t)}"
    out["non_skill_base_physical_damage_%_to_gain_as_chaos"] = "PhysicalDamageGainAsChaos"
    out["cold_damage_%_to_add_as_fire"] = "ColdDamageGainAsFire"
    for src in ("fire", "lightning"):
        out[f"{src}_damage_%_to_add_as_chaos"] = f"{cap(src)}DamageGainAsChaos"
    for src in ("cold", "fire", "lightning"):
        out[f"non_skill_base_{src}_damage_%_to_gain_as_chaos"] = f"{cap(src)}DamageGainAsChaos"
    return out


STAT_MAP = _stat_map()


def refusal(stat):
    """Why a conversion or gain-as stat is not modeled, or None when it is."""
    if stat in STAT_MAP:
        return None
    if stat.startswith("base_physical_damage_%_to_convert_to_"):
        return "global conversion mod, not a skill conversion"
    if stat == "skill_convert_%_physical_damage_to_random_element":
        return "random element conversion"
    if stat.startswith("minion_"):
        return "minion modifier"
    if re.search(r"_with_attacks|_with_spells|_vs_|windstorm_|_if_empowered", stat):
        return "conditional in PoB"
    return "no unconditional PoB stat mapping"


def _stat_ids(tables):
    stats = _table(tables, "Stats")
    return [_str(_field(_row(stats, i, "Stats"), "Id", f"Stats[{i}]"), f"Stats[{i}].Id") for i in range(len(stats))]


def _pairs(row, refs, values, ids, ctx, pattern):
    r = _field(row, refs, ctx)
    v = _field(row, values, ctx) if values else [1] * len(r)
    if not isinstance(r, (list, tuple)) or not isinstance(v, (list, tuple)) or len(r) != len(v):
        raise ValueError(f"{ctx}: {refs} and {values} unpaired")
    if any(type(x) is not int for x in v):  # stat values are signed
        raise ValueError(f"{ctx}: {values} must be integers")
    out = []
    for i, x in zip(r, v):
        stat = ids[_idx(i, len(ids), ctx)]
        if x and pattern.search(stat):
            out.append((stat, x))
    return out


def _hits(tables, ids, set_row, level_row, pattern):
    """[(stat id, value)] of the matching nonzero stats of one set and level."""
    sets, per = _table(tables, "GrantedEffectStatSets"), _table(tables, "GrantedEffectStatSetsPerLevel")
    ctx = f"GrantedEffectStatSets[{set_row}]"
    srow = _row(sets, _idx(set_row, len(sets), ctx), "GrantedEffectStatSets")
    found = _pairs(srow, "ConstantStats", "ConstantStatsValues", ids, ctx, pattern)
    found += _pairs(srow, "ImplicitStats", None, ids, ctx, pattern)
    if level_row is not None:
        ctx = f"GrantedEffectStatSetsPerLevel[{level_row}]"
        lrow = _row(per, _idx(level_row, len(per), ctx), "GrantedEffectStatSetsPerLevel")
        found += _pairs(lrow, "FloatStats", "BaseResolvedValues", ids, ctx, pattern)
        found += _pairs(lrow, "AdditionalStats", "AdditionalStatsValues", ids, ctx, pattern)
    return found


def _area(tables, ids, set_row, level_row):
    """True when the set holds is_area_damage (see the module docstring)."""
    return bool(_hits(tables, ids, set_row, level_row, re.compile("^" + AREA_STAT + "$")))


def _out_row(effect_id, level, part, found, schema, area=False):
    row = {"effect_id": effect_id, "level": level, "part": part, "stats": sorted({s for s, _ in found})}
    if schema == SCHEMA2:
        row["area"] = area
        totals = {}
        for stat, value in found:  # CalcActiveSkill.lua 84: stat values add up
            totals[stat] = totals.get(stat, 0) + value
        row["mods"] = [{"stat": s, "name": STAT_MAP[s], "value": totals[s]} for s in row["stats"] if not refusal(s)]
        row["refused"] = [{"stat": s, "reason": refusal(s)} for s in row["stats"] if refusal(s)]
    return row


def project_conversions(tables, levels, parts, schema=SCHEMA):
    """Rows {effect_id, level, part, stats[, mods, refused]} for every level and part with a conversion or gain-as stat."""
    pattern = _PATTERNS[schema]
    ids = _stat_ids(tables)
    primary, out = {}, []
    for lv in levels:
        found = _hits(tables, ids, lv["set_row"], lv["stat_level_row"], pattern)
        primary[lv["effect_id"], lv["level"]] = found
        if found or schema == SCHEMA2:
            out.append(_out_row(lv["effect_id"], lv["level"], 1, found, schema,
                                _area(tables, ids, lv["set_row"], lv["stat_level_row"])))
    for p in parts:
        found = _hits(tables, ids, p["set_row"], p["stat_level_row"], pattern) + primary[p["effect_id"], p["level"]]
        if found or schema == SCHEMA2:
            out.append(_out_row(p["effect_id"], p["level"], p["part"], found, schema,
                                _area(tables, ids, p["set_row"], p["stat_level_row"])))
    return out


def capture(install, tools, schema=SCHEMA2):
    inputs = read_tables(install, tools, typed3=True)
    data = build(inputs, "catalog.typed_damage/3")
    data["parts"] = project_parts(inputs[-1]["tables"], data["levels"])
    return {"schema": schema, "sources": data["sources"],
            "rows": project_conversions(inputs[-1]["tables"], data["levels"], data["parts"], schema)}


def load(snapshot, digest):
    """Validate a /1 or /2 snapshot and return {(effect_id, level, part): stats} of the rows with conversion stats."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") not in _PATTERNS
            or not isinstance(snapshot.get("rows"), list) or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale skill conversions snapshot")
    out, seen = {}, set()
    v2 = snapshot["schema"] == SCHEMA2
    for row in snapshot["rows"]:
        if (not isinstance(row, dict) or not isinstance(row.get("effect_id"), str)
                or type(row.get("level")) is not int or type(row.get("part")) is not int
                or not isinstance(row.get("stats"), list) or not (row["stats"] or v2)):
            raise ValueError("malformed skill conversions row")
        key = row["effect_id"], row["level"], row["part"]
        if key in seen:
            raise ValueError("duplicate skill conversions row")
        seen.add(key)
        if v2:
            _check2(row)
        if row["stats"]:
            out[key] = tuple(row["stats"])
    return out


def _check2(row):
    mods, refused = row.get("mods"), row.get("refused")
    if type(row.get("area")) is not bool:
        raise ValueError("malformed skill conversions area flag")
    if not isinstance(mods, list) or not isinstance(refused, list):
        raise ValueError("malformed skill conversions row")
    for m in mods:
        if not isinstance(m, dict) or STAT_MAP.get(m.get("stat")) != m.get("name") or type(m.get("value")) is not int:
            raise ValueError("malformed skill conversions mod")
    for r in refused:
        if not isinstance(r, dict) or not isinstance(r.get("stat"), str) or not isinstance(r.get("reason"), str):
            raise ValueError("malformed skill conversions refusal")
    if sorted([m["stat"] for m in mods] + [r["stat"] for r in refused]) != sorted(row["stats"]):
        raise ValueError("skill conversions stats disagree with mods and refusals")


def details(snapshot):
    """{(effect_id, level, part): ([(mod name, value)], [(stat, reason)])} of a validated /2 snapshot, else {}."""
    if snapshot["schema"] != SCHEMA2:
        return {}
    return {(r["effect_id"], r["level"], r["part"]): ([(m["name"], m["value"]) for m in r["mods"]],
                                                       [(x["stat"], x["reason"]) for x in r["refused"]])
            for r in snapshot["rows"] if r["stats"]}


def areas(snapshot):
    """{(effect_id, level, part): area flag} of a validated /2 snapshot, else {}."""
    if snapshot["schema"] != SCHEMA2:
        return {}
    return {(r["effect_id"], r["level"], r["part"]): r["area"] for r in snapshot["rows"]}


if __name__ == "__main__":
    import argparse
    from collections import Counter
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--schema", choices=(SCHEMA, SCHEMA2), default=SCHEMA2)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve(), args.schema)
    stats = Counter(s for r in snap["rows"] for s in r["stats"])
    print(snap["sources"]["steam_build"], content_hash(snap), sum(1 for r in snap["rows"] if r["stats"]),
          "conversion level/parts")
    if args.schema == SCHEMA2:
        print(sum(1 for r in snap["rows"] if r["stats"] and not r["refused"]), "modeled by typed-hit/5")
        print(sum(r["area"] for r in snap["rows"]), "area level/parts of", len(snap["rows"]))
    for stat, n in sorted(stats.items()):
        print(f"  {n:6d}  {stat}" + ("" if refusal(stat) is None else f"  refused: {refusal(stat)}"))
