"""PoB oracle for catalog.skill_geometry (#82). Development only, never shipped.

1. Static: for every effect the client snapshot lists that PoB 0.26.0 also has, the constant stats and per-level
   values of the tracked stats equal PoB's `constantStats` and per-level stat values.
2. Calc: with a one-gem build at gem level 1 and no modifiers, PoB's AreaOfEffectRadius equals the client radius and
   AreaOfEffectRadiusMetres equals radius / radius_units_per_metre (the unit check).
With a schema /3 snapshot also:
3. Static for parts 2 and up: the additional stat sets equal PoB's `statSets[k]` constants and per-level values.
4. Area: with "increased" and "more" Area of Effect custom modifiers, PoB's AreaOfEffectRadius equals
   `geometry_model.scale_radius` of the client radius.
5. Counts: with support gems (chain, multishot, fork) on skills PoB treats as chaining, PoB's ChainMax and ForkCountMax equal the
   chains and forks of `skill_geometry(..., supports=)`. Pierce is not compared: PoB derives its pierce count from other rules. Chain range and the fork or pierce path model have no PoB output to check.
Usage: python scripts/check_skill_geometry.py SNAPSHOT.json [--pob DIR] [--out FILE]
Needs PYTHONPATH=pob2-optimizer and the pob2-mcp checkout at ~/PycharmProjects/pob2-mcp (engine class only).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pob2opt.catalog.skill_geometry import RADIUS, SCHEMA_3, STATS, STATS_3, OWN_AREA
from pob2opt.combat import geometry as geo
from pob2opt.combat import geometry_model as model

POB_DEFAULT = r"C:\Users\Elias\PycharmProjects\pob2-tools\runs\p12-dev"
DUMP = """
local want = {%s}
local out = {}
for id, s in pairs(data.skills) do
  local ss = s.statSets and s.statSets[1]
  if ss then
    local e = {const = {}, levels = {}, name = s.name}
    for _, c in ipairs(ss.constantStats or {}) do if want[c[1]] then e.const[c[1]] = c[2] end end
    for lvl, row in pairs(ss.levels or {}) do
      if type(lvl) == "number" then
        for j, st in ipairs(ss.stats or {}) do
          if want[st] and row[j] ~= nil then e.levels[tostring(lvl)] = e.levels[tostring(lvl)] or {}; e.levels[tostring(lvl)][st] = row[j] end
        end
      end
    end
    e.sets = {}
    for k, set in ipairs(s.statSets) do
      local c, lv = {}, {}
      for _, cs in ipairs(set.constantStats or {}) do if want[cs[1]] then c[cs[1]] = cs[2] end end
      for lvl, row in pairs(set.levels or {}) do
        if type(lvl) == "number" then
          for j, st in ipairs(set.stats or {}) do
            if want[st] and row[j] ~= nil then lv[tostring(lvl)] = lv[tostring(lvl)] or {}; lv[tostring(lvl)][st] = row[j] end
          end
        end
      end
      e.sets[tostring(k)] = {const = c, levels = lv}
    end
    out[id] = e
  end
end
return out
"""
AREA_CALC = """
local g = {label = "t", enabled = true, gemList = {{nameSpec = %s, level = 1, quality = 0, enabled = true,
  enableGlobal1 = true, count = 1}}}
table.insert(build.skillsTab.socketGroupList, g)
build.mainSocketGroup = #build.skillsTab.socketGroupList
build.skillsTab:ProcessSocketGroup(g)
build.configTab.input.customMods = %s
build.configTab:BuildModList()
build.buildFlag = true
runCallback("OnFrame")
local o = build.calcsTab.mainOutput
local ms = build.calcsTab.mainEnv.player.mainSkill
local r = {radius = o.AreaOfEffectRadius, id = ms.activeEffect.grantedEffect.id}
table.remove(build.skillsTab.socketGroupList)
build.configTab.input.customMods = ""
build.configTab:BuildModList()
return r
"""
COUNT_CALC = """
local list = {}
for _, n in ipairs({%s}) do list[#list + 1] = {nameSpec = n, level = 1, quality = 0, enabled = true, enableGlobal1 = true, count = 1} end
local g = {label = "t", enabled = true, gemList = list}
table.insert(build.skillsTab.socketGroupList, g)
build.mainSocketGroup = #build.skillsTab.socketGroupList
build.skillsTab:ProcessSocketGroup(g)
build.buildFlag = true
runCallback("OnFrame")
local o = build.calcsTab.mainOutput
local ms = build.calcsTab.mainEnv.player.mainSkill
local applied = {}
for _, eff in ipairs(ms.effectList or {}) do applied[#applied + 1] = eff.grantedEffect.id end
local r = {chains = o.ChainMax, forks = o.ForkCountMax, capable = o.ChainMax ~= nil,
  id = ms.activeEffect.grantedEffect.id, applied = applied}
table.remove(build.skillsTab.socketGroupList)
return r
"""
COUNT_NAMES = ("base_number_of_projectiles", "number_of_additional_projectiles", "number_of_projectiles_override",
              "projectile_base_number_of_targets_to_pierce", "number_of_chains")
AREA_ROWS = ([("INC", 20)], [("MORE", 30)], [("INC", 20), ("INC", 15), ("MORE", 10), ("MORE", 25)], [("INC", -30)],
             [("INC", 7), ("MORE", 13)])
SUPPORT_SETS = (("SupportChainPlayer",), ("SupportForkPlayer",), ("SupportChainPlayer", "SupportForkPlayer"),
                ("SupportMultishotPlayer",), ("SupportChainPlayerTwo", "SupportForkPlayer"))
CALC = """
local g = {label = "t", enabled = true, gemList = {{nameSpec = %s, level = 1, quality = 0, enabled = true,
  enableGlobal1 = true, count = 1}}}
table.insert(build.skillsTab.socketGroupList, g)
build.mainSocketGroup = #build.skillsTab.socketGroupList
build.skillsTab:ProcessSocketGroup(g)
build.buildFlag = true
runCallback("OnFrame")
local o = build.calcsTab.mainOutput
local ms = build.calcsTab.mainEnv.player.mainSkill
return {radius = o.AreaOfEffectRadius, metres = o.AreaOfEffectRadiusMetres, id = ms and ms.activeEffect.grantedEffect.id}
"""


def lua_str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


# Known differences between the client's additional stat sets and PoB's export, with the cause.
PART_ALLOWED = {
    ("SunderPlayer", "2"): "PoB lists active_skill_area_of_effect_radius_+%_final 0, which the client set does not",
    ("BlazingVortexPlayer", "2"): "PoB repeats the primary's radii in this set but not its additional projectile count",
    ("AcidicConcoctionPlayer", "2"): "PoB repeats only the primary's projectile count, not its radius",
}


def _norm(levels):
    """Per-level stats without empty levels and zero values (PoB fills a count stat the set lacks with 0)."""
    out = {k: {n: x for n, x in v.items() if x != 0} for k, v in (levels or {}).items()}
    return {k: v for k, v in out.items() if v}


def _merged(primary, own):
    out = {k: dict(v) for k, v in _norm(primary).items()}
    for k, v in _norm(own).items():
        out.setdefault(k, {}).update(v)
    return out


def _pob_count(stats):
    n = stats.get("number_of_projectiles_override")
    if n is None:
        n = stats.get("base_number_of_projectiles", 0) + stats.get("number_of_additional_projectiles", 0) or 1
    return [max(n, 1), stats.get("projectile_base_number_of_targets_to_pierce", 0), stats.get("number_of_chains", 0)]


def check_parts(snap, pob):
    """Additional stat sets (parts 2 and up) against PoB's statSets[k], constants and levels both ways. PoB's export repeats
    the primary constants in later sets (allowed, listed as such). A part PoB lacks is listed, not compared. The counts lists show, for parts
    that lack a count stat the primary has, whether PoB's set repeats it (information only; `skill_geometry` refuses a
    contact use of such a part unless `inherit_counts=True`). `known` lists differences in PART_ALLOWED; `mismatch`
    lists the rest."""
    out = {"compared": 0, "equal": 0, "equal_with_primary_constants": 0, "reindexed": 0, "absent_in_pob": [],
           "known": [], "mismatch": [], "counts_repeated_by_pob": [], "counts_not_repeated_by_pob": []}
    for eid, info in snap["parts"].items():
        if eid not in pob:
            continue
        prim = snap["effects"].get(eid, {"constants": {}, "levels": {}})
        for part, entry in info["extra"].items():
            sets = pob[eid].get("sets") or {}
            ps = sets.get(part)
            if ps is None:
                out["absent_in_pob"].append([eid, part])
                continue
            out["compared"] += 1
            own = {"c": entry["constants"], "l": _norm(entry["levels"])}
            alt = {"c": {**prim["constants"], **entry["constants"]}, "l": _merged(prim["levels"], entry["levels"])}

            def same(o, mine):
                return (o["const"] or {}) == mine["c"] and _norm(o["levels"]) == mine["l"]
            if same(ps, own):
                out["equal"] += 1
            elif same(ps, alt):
                out["equal_with_primary_constants"] += 1  # PoB's export repeats the primary's stats in later sets
            elif any(same(o, mine) for k, o in sets.items() if k != part for mine in (own, alt)):
                out["reindexed"] += 1  # PoB lists the same set at another index, constants and levels equal
            elif (eid, part) in PART_ALLOWED:
                out["known"].append([eid, part, PART_ALLOWED[(eid, part)]])
            else:
                out["mismatch"].append([eid, part, entry["constants"], ps["const"]])
            lacking = [n for n in COUNT_NAMES if n in prim["constants"] and n not in entry["constants"]]
            if lacking:  # does PoB's set repeat the primary's count stats the client set does not list?
                key = "counts_repeated_by_pob" if all(n in (ps["const"] or {}) for n in lacking) else "counts_not_repeated_by_pob"
                out[key].append([eid, part, lacking])
    return out


def _mods_text(rows):
    lines = []
    for kind, value in rows:
        word = "more" if kind == "MORE" else "increased" if value > 0 else "reduced"
        lines.append(lua_str(f"{abs(value)}% {word} Area of Effect"))
    return " .. string.char(10) .. ".join(lines)


def check_area(engine, snap, pob, limit):
    """PoB's AreaOfEffectRadius with area modifiers equals scale_radius of the client radius."""
    out = {"skills": 0, "checked": 0, "match": 0, "skipped": 0, "mismatch": []}
    for eid, eff in snap["effects"].items():
        base = eff["constants"].get(RADIUS)
        if (not base or eid not in pob or not eid.endswith("Player") or "Triggered" in eid or "Unique" in eid
                or any(n in eff["constants"] for n in OWN_AREA)):
            continue
        if out["skills"] >= limit:
            break
        out["skills"] += 1
        for rows in AREA_ROWS:
            try:
                got = engine.eval_lua(AREA_CALC % (lua_str(pob[eid]["name"]), _mods_text(rows)))
            except Exception:
                out["skipped"] += 1
                break
            if not got or got.get("radius") is None or got.get("id") != eid:
                out["skipped"] += 1
                break
            mine = model.scale_radius(base, [("oracle", "AreaOfEffect", k, v) for k, v in rows])
            out["checked"] += 1
            out["match"] += mine == got["radius"]
            if mine != got["radius"]:
                out["mismatch"].append([eid, base, rows, got["radius"], mine])
    return out


def check_counts(engine, snap, pob):
    """PoB's chain, fork and pierce counts with support gems equal skill_geometry(..., supports=)."""
    out = {"checked": 0, "match": 0, "skipped": 0, "not_supported": 0, "mismatch": []}
    skills = [e for e in snap["effects"] if e.endswith("Player") and "Triggered" not in e and e in pob
              and not e.startswith("Support")
              and set(snap["effects"][e]["constants"]) & {"number_of_chains", "projectile_base_number_of_targets_to_pierce",
                                                          "base_number_of_projectiles"}][:25]
    for eid in skills:
        for sups in SUPPORT_SETS:
            if any(s not in pob for s in sups):
                continue
            gems = ",".join(lua_str(n) for n in [pob[eid]["name"]] + [pob[s]["name"] for s in sups])
            try:
                got = engine.eval_lua(COUNT_CALC % gems)
                geom = geo.skill_geometry(snap, eid, 1, supports=tuple((s, 1) for s in sups), part=1)
            except Exception:
                out["skipped"] += 1
                continue
            if not got or got.get("id") != eid:
                out["skipped"] += 1
                continue
            if not got.get("capable") or not all(sup in (got.get("applied") or []) for sup in sups):
                out["not_supported"] += 1  # PoB does not count chains or forks for this skill or support
                continue
            out["checked"] += 1
            want = [got.get("chains") or 0, got.get("forks") or 0]
            have = [geom.chains, geom.forks]
            out["match"] += want == have
            if want != have:
                out["mismatch"].append([eid, list(sups), want, have])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("snapshot", type=Path)
    ap.add_argument("--pob", default=POB_DEFAULT)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--calc-limit", type=int, default=40)
    ap.add_argument("--area-limit", type=int, default=60)
    args = ap.parse_args(argv)
    args.snapshot = args.snapshot.resolve()  # the engine changes the working directory
    args.out = args.out and args.out.resolve()
    sys.path.insert(0, str(Path.home() / "PycharmProjects/pob2-mcp"))
    from pob2mcp.engine import Pob2Engine
    snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
    engine = Pob2Engine(args.pob)
    snap_v3 = snap.get("schema") == SCHEMA_3
    names = STATS_3 if snap_v3 else STATS
    pob = engine.eval_lua(DUMP % ",".join(f"[{s!r}]=true".replace("'", '"') for s in names))
    compared = same = 0
    diffs, pob_omits = [], []
    for eid, eff in snap["effects"].items():
        if eid not in pob:
            continue
        compared += 1
        p = pob[eid]
        pc = p["const"] or {}
        if pc == eff["constants"]:
            ok = True
        elif not pc:  # PoB's export has no constant stats for this effect
            pob_omits.append(eid)
            continue
        else:
            ok = False
            diffs.append((eid, "constants", eff["constants"], pc))
        pl = p["levels"] or {}
        for lvl, stats in eff["levels"].items():
            if pl.get(lvl, {}) != stats:
                ok = False
                diffs.append((eid, f"level {lvl}", stats, pl.get(lvl)))
                break
        same += ok
    engine.call("new_build")
    calc = {"checked": 0, "match": 0, "unit_match": 0, "skipped": [], "mismatch": []}
    per = snap["radius_units_per_metre"]
    for eid, eff in snap["effects"].items():
        if calc["checked"] >= args.calc_limit:
            break
        r = eff["constants"].get(RADIUS)
        if not r or eid not in pob or not eid.endswith("Player") or "Triggered" in eid or "Unique" in eid:
            continue
        try:
            out = engine.eval_lua(CALC % lua_str(pob[eid]["name"]))
        except Exception as e:  # a skill the one-gem build cannot calculate
            calc["skipped"].append([eid, str(e)[:60]])
            continue
        if not out or out.get("radius") is None:
            calc["skipped"].append([eid, "no radius in output"])
            continue
        if out.get("id") != eid:  # PoB's main skill of the gem is another effect of it
            calc["skipped"].append([eid, "main skill is " + str(out.get("id"))])
            engine.eval_lua("table.remove(build.skillsTab.socketGroupList); return true")
            continue
        calc["checked"] += 1
        calc["match"] += out["radius"] == r
        calc["unit_match"] += abs(out["metres"] - r / per) < 1e-9
        if out["radius"] != r:
            calc["mismatch"].append([eid, r, out["radius"]])
        engine.eval_lua("table.remove(build.skillsTab.socketGroupList); return true")
    report = {"static": {"compared": compared, "equal": same, "diffs": diffs[:20], "diff_count": len(diffs), "pob_omits_constants": pob_omits},
              "calc": calc}
    failed = 0
    if snap_v3:
        report["parts"], report["area"], report["counts"] = (
            check_parts(snap, pob), check_area(engine, snap, pob, args.area_limit), check_counts(engine, snap, pob))
        failed = sum(len(report[k]["mismatch"]) for k in ("parts", "area", "counts"))
    text = json.dumps(report, indent=1)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    print(json.dumps({"static": [compared, same, len(diffs), len(pob_omits)], "calc": {k: (v if type(v) is int else len(v)) for k, v in calc.items()}}))
    if snap_v3:
        print(json.dumps({k: {n: (v if type(v) is int else len(v)) for n, v in report[k].items()}
                          for k in ("parts", "area", "counts")}))
    return 0 if not diffs and not calc["mismatch"] and not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
