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
With a schema /4 snapshot also:
6. Eligibility: for every active skill and support both have, `support_eligibility` equals PoB's own verdict on that pair
   (`canGrantedEffectSupportActiveSkill` on a stand-in active skill); disagreements are listed with the type lists.
7. Groups: with a real skill and several supports, the supports PoB applies equal those `support_eligibility.verdicts` accepts
   (added types, any order).
8. Own area stats: (a) real support gems that carry area stats, radius with `supports=` and `own_area=True` against PoB; (b) the four
   skill area stats injected into PoB's skill data (restored afterwards) and into a copy of the snapshot, radius against PoB.
Usage: python scripts/check_skill_geometry.py SNAPSHOT.json [--pob DIR] [--out FILE]
Needs PYTHONPATH=pob2-optimizer and the pob2-mcp checkout at ~/PycharmProjects/pob2-mcp (engine class only).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pob2opt.catalog.skill_geometry import RADIUS, SCHEMA_3, SCHEMA_4, STATS, STATS_3, STATS_4
from pob2opt.combat import support_eligibility as elig
from pob2opt.domain.identity import content_hash
from pob2opt.catalog import skill_geometry as sg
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
PAIRS = """
-- numbers, not names: PoB has several names with one number (Damage and Hit, MeleeSingleTarget and Strike, ...)
local st = {}
for k, v in pairs(SkillType) do if type(v) == "number" then st[k] = v end end
local acts, sups = {}, {}
local item = {}
for id, s in pairs(data.skills) do
  if s.support then sups[#sups + 1] = id elseif s.skillTypes then acts[#acts + 1] = id end
end
table.sort(acts); table.sort(sups)
local names = {}
for _, aid in ipairs(acts) do
  local o = {}
  for k, v in pairs(data.skills[aid].skillTypes) do if v == true then o[#o + 1] = k end end
  table.sort(o)
  names[aid] = o
  local a = data.skills[aid]
  item[aid] = (a.fromItem or (a.modSource or ""):sub(1, 4) == "Item") and true or false
end
local fromItem = {}
for _, sid in ipairs(sups) do fromItem[sid] = data.skills[sid].fromItem and true or false end
local rows = {}
for _, sid in ipairs(sups) do
  local row = {}
  for i, aid in ipairs(acts) do
    local a = data.skills[aid]
    local types = {}
    for k, v in pairs(a.skillTypes) do types[k] = v end
    local actor = {}
    actor.enemy = {player = actor}
    row[i] = calcLib.canGrantedEffectSupportActiveSkill(data.skills[sid], {activeEffect = {grantedEffect = a, gemData = {}},
      skillTypes = types, actor = actor}) and "1" or "0"
  end
  rows[sid] = table.concat(row)
end
return {acts = acts, sups = sups, rows = rows, types = names, st = st, item_skill = item, item_support = fromItem}
"""
GROUP = """
local list = {}
for _, n in ipairs({%s}) do list[#list + 1] = {nameSpec = n, level = 1, quality = 0, enabled = true, enableGlobal1 = true, count = 1} end
local g = {label = "t", enabled = true, gemList = list}
table.insert(build.skillsTab.socketGroupList, g)
build.mainSocketGroup = #build.skillsTab.socketGroupList
build.skillsTab:ProcessSocketGroup(g)
build.buildFlag = true
runCallback("OnFrame")
local ms = build.calcsTab.mainEnv.player.mainSkill
local applied = {}
for _, eff in ipairs(ms.effectList or {}) do applied[#applied + 1] = eff.grantedEffect.id end
local can = {}
for _, id in ipairs({%s}) do can[id] = calcLib.canGrantedEffectSupportActiveSkill(data.skills[id], ms) and true or false end
local tnames = {}
for k, v in pairs(ms.skillTypes) do if v == true then tnames[#tnames + 1] = k end end
local mnames = {}
for k, v in pairs(ms.minionSkillTypes or {}) do if v == true then mnames[#mnames + 1] = k end end
local r = {minion_types = mnames, id = ms.activeEffect.grantedEffect.id, applied = applied, can = can, types = tnames, radius = build.calcsTab.mainOutput.AreaOfEffectRadius}
table.remove(build.skillsTab.socketGroupList)
return r
"""
INJECT = """
local s = data.skills[%s].statSets[1]
local old = s.constantStats
local c = {}
for i, v in ipairs(old or {}) do c[i] = v end
for _, v in ipairs({%s}) do c[#c + 1] = v end
s.constantStats = c
local g = {label = "t", enabled = true, gemList = {{nameSpec = %s, level = 1, quality = 0, enabled = true,
  enableGlobal1 = true, count = 1}}}
table.insert(build.skillsTab.socketGroupList, g)
build.mainSocketGroup = #build.skillsTab.socketGroupList
build.skillsTab:ProcessSocketGroup(g)
build.buildFlag = true
runCallback("OnFrame")
local ms = build.calcsTab.mainEnv.player.mainSkill
local r = {radius = build.calcsTab.mainOutput.AreaOfEffectRadius, id = ms.activeEffect.grantedEffect.id}
table.remove(build.skillsTab.socketGroupList)
s.constantStats = old
return r
"""
INJECT_SETS = (
    {"active_skill_area_of_effect_radius_+%_final": 20}, {"active_skill_area_of_effect_radius_+%_final": -30},
    {"active_skill_base_radius_+": 5}, {"active_skill_area_of_effect_+%_final": 25}, {"base_skill_area_of_effect_+%": 40},
    {"active_skill_area_of_effect_+%_final": -20, "base_skill_area_of_effect_+%": 15, "active_skill_base_radius_+": 3,
     "active_skill_area_of_effect_radius_+%_final": 10})
# Fixed groups: Blade Eruption adds a type that its own excluded list names, so it never applies with itself.
GROUPS_FIXED = [("ArmourBreakerPlayer", ["SupportBladeEruptionPlayer"]),
                ("ArmourBreakerPlayer", ["SupportBladeEruptionPlayer", "SupportMetaCastOnBlockPlayer"])]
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


# Eligibility pairs where PoB differs from the client, with the cause. The client is the authority here.
ELIG_CAUSES = {
    "item_support": "PoB refuses a support granted by an item on a skill granted by an item, a rule the client files do not state",
    "skill_types_differ": "the active skill's type list in PoB's skill data is not the client's ActiveSkills row (extra or missing types)",
    "calc_time_types": "PoB adds skill types while calculating (for example Hit) that the client's ActiveSkills row does not list",
}


def _nums(got, names):
    return {got["st"][n] for n in names}


def _types_differ(snap, got, aid):
    """PoB's type numbers for the skill against the client's names mapped through PoB's own name table."""
    return set(got["types"].get(aid, ())) != _nums(got, snap["skill_types"]["active"][aid])


def _elig_cause(snap, got, aid, sid):
    if got["item_support"].get(sid) and got["item_skill"].get(aid):
        return "item_support"
    if _types_differ(snap, got, aid):
        return "skill_types_differ"
    return None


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
        if not base or eid not in pob or not eid.endswith("Player") or "Triggered" in eid or "Unique" in eid:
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
            mine = geo.skill_geometry(snap, eid, 1, part=1, area_rows=[("oracle", "AreaOfEffect", k, v) for k, v in rows]
                                      ).radius_units
            out["checked"] += 1
            out["match"] += mine == got["radius"]
            if mine != got["radius"]:
                out["mismatch"].append([eid, base, rows, got["radius"], mine])
    return out


def check_eligibility(engine, snap, got=None):
    """Every active skill and support both PoB and the snapshot have: the engine's verdict on the pair, from the skill's own
    types (no added types), equals PoB's."""
    got = got or engine.eval_lua(PAIRS)
    types = snap["skill_types"]
    out = {"pairs": 0, "agree": 0, "eligible_pairs": 0, "not_in_snapshot": 0, "known": {}, "mismatch": []}
    pobt = got["types"]
    for sid in got["sups"]:
        if sid not in types["supports"]:
            out["not_in_snapshot"] += 1
            continue
        row = got["rows"][sid]
        for i, aid in enumerate(got["acts"]):
            if aid not in types["active"]:
                continue
            want = row[i] == "1"
            have, why = elig.verdicts(snap, aid, [sid], with_added=False)[sid]
            out["pairs"] += 1
            out["agree"] += want == have
            out["eligible_pairs"] += want
            if want != have:
                cause = _elig_cause(snap, got, aid, sid)
                if cause:
                    out["known"][cause] = out["known"].get(cause, 0) + 1
                else:
                    out["mismatch"].append([aid, sid, want, have, why])
    out["disagree"] = out["pairs"] - out["agree"]
    out["known_causes"] = ELIG_CAUSES
    differ = [a for a in got["acts"] if a in types["active"] and _types_differ(snap, got, a)]
    out["actives_compared"] = sum(a in types["active"] for a in got["acts"])
    out["actives_with_different_types"] = len(differ)
    out["pairs_on_equal_types"] = out["pairs"] - len(differ) * len([s for s in got["sups"] if s in types["supports"]])
    return out


def check_groups(engine, snap, pob, pob_types, limit=150):  # pob_types: PAIRS output
    """Real groups of one skill and several supports: the supports PoB applies equal the ones `verdicts` accepts."""
    types = snap["skill_types"]
    sups = sorted(s for s in types["supports"] if s in pob and s.startswith("Support") and s.endswith("Player")
                  and pob[s]["name"] != s)  # a hidden support has no gem name to socket by
    added = [s for s in sups if types["supports"][s]["added"]]
    acts = [a for a in sorted(types["active"]) if a in pob and a.endswith("Player") and "Triggered" not in a
            and not a.startswith("Support")][:limit]
    out = {"groups": 0, "match": 0, "skipped": 0, "skipped_types_differ": 0, "minion_types_declared": 0, "with_added_types": 0, "known_calc_time_types": [],
           "accepted_not_applied_by_pob": [], "mismatch": []}
    for n, (aid, pick) in enumerate(GROUPS_FIXED + [(a, None) for a in acts]):
        if pick is None:
            pick = [sups[(n * 7 + k * 31) % len(sups)] for k in range(4)] + [added[(n * 3) % len(added)],
                                                                         added[(n * 5 + 1) % len(added)]]
        pick = list(dict.fromkeys(pick))
        if _types_differ(snap, pob_types, aid):  # PoB's type list is not the client's: not comparable
            out["skipped_types_differ"] += 1
            continue
        gems = ",".join(lua_str(pob[x]["name"]) for x in [aid] + pick)
        try:
            res = engine.eval_lua(GROUP % (gems, ",".join(lua_str(x) for x in pick)))
        except Exception:
            out["skipped"] += 1
            continue
        if not res or res.get("id") != aid:
            out["skipped"] += 1
            continue
        # PoB's own type verdict on the group's final skill types. A support it accepts by type and still does not apply
        # (a hidden or special support, cause not in the type data) is listed separately.
        want = sorted(s for s in pick if res["can"][s])
        # the minion skill types PoB read for this skill are the declared `minion_types` input
        minion = sorted(n for n in types["types"] if n in pob_types["st"] and pob_types["st"][n] in set(res.get("minion_types") or ()))
        have = sorted(s for s, (ok, _) in elig.verdicts(snap, aid, pick, minion_types=minion).items() if ok)
        out["minion_types_declared"] += bool(res.get("minion_types"))
        out["accepted_not_applied_by_pob"] += [[aid, s] for s in want if s not in res["applied"]]
        out["groups"] += 1
        out["match"] += want == have
        out["with_added_types"] += any(types["supports"][s]["added"] for s in have)
        if want != have:
            final = _nums(pob_types, set(types["active"][aid]) | {t for s in have for t in types["supports"][s]["added"]})
            if set(res["types"]) != final:  # PoB's types at calculation time are not the client's plus the added ones
                out["known_calc_time_types"].append([aid, pick, want, have, sorted(set(res["types"]) ^ final)])
            else:
                out["mismatch"].append([aid, pick, want, have])
    return out


def check_own_area(engine, snap, pob, limit=18):
    """(a) real supports that carry area stats; (b) the skill area stats injected into PoB's skill data and the snapshot."""
    out = {"support_pairs": 0, "support_match": 0, "support_ineligible_agree": 0, "support_not_applied_by_pob": [], "inject_checked": 0, "inject_match": 0,
           "skipped": 0, "mismatch": []}
    types = snap["skill_types"]
    area_sups = sorted(s for s in snap["effects"] if s in types["supports"] and s in pob and any(
        snap["effects"][s]["constants"].get(n) for n in model.AREA_STATS))
    skills = [e for e, eff in snap["effects"].items() if eff["constants"].get(RADIUS) and e in pob and e.endswith("Player")
              and "Triggered" not in e and "Unique" not in e and e in types["active"]
              and not any(n in eff["constants"] for n in model.AREA_STATS)][:limit]
    for eid in skills:
        for sid in area_sups:
            try:
                res = engine.eval_lua(GROUP % (",".join(lua_str(pob[x]["name"]) for x in (eid, sid)), lua_str(sid)))
            except Exception:
                out["skipped"] += 1
                continue
            if not res or res.get("id") != eid or res.get("radius") is None:
                out["skipped"] += 1
                continue
            applied = sid in res["applied"]
            try:
                mine = geo.skill_geometry(snap, eid, 1, part=1, supports=((sid, 1),), own_area=True).radius_units
            except ValueError as exc:
                if not applied and "cannot be supported" in str(exc):
                    out["support_ineligible_agree"] += 1
                else:
                    out["mismatch"].append([eid, sid, res["radius"], str(exc)[:80]])
                continue
            if not applied:  # PoB takes the support by its display name; hidden supports are not found that way
                out["support_not_applied_by_pob"].append([eid, sid])
                continue
            out["support_pairs"] += 1
            out["support_match"] += mine == res["radius"]
            if mine != res["radius"]:
                out["mismatch"].append([eid, sid, res["radius"], mine])
    for eid in skills:
        for extra in INJECT_SETS:
            lua_stats = ",".join("{%s, %d}" % (lua_str(k), v) for k, v in extra.items())
            try:
                res = engine.eval_lua(INJECT % (lua_str(eid), lua_stats, lua_str(pob[eid]["name"])))
            except Exception:
                out["skipped"] += 1
                continue
            if not res or res.get("id") != eid or res.get("radius") is None:
                out["skipped"] += 1
                continue
            copy = json.loads(json.dumps(snap))
            copy["effects"][eid]["constants"].update(extra)
            probe = sg.load(copy, content_hash(copy))
            mine = geo.skill_geometry(probe, eid, 1, part=1, own_area=True).radius_units
            out["inject_checked"] += 1
            out["inject_match"] += mine == res["radius"]
            if mine != res["radius"]:
                out["mismatch"].append([eid, extra, res["radius"], mine])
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
    snap_v3 = snap.get("schema") in (SCHEMA_3, SCHEMA_4)
    snap_v4 = snap.get("schema") == SCHEMA_4
    names = STATS_4 if snap_v4 else STATS_3 if snap_v3 else STATS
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
    if snap_v4:
        pairs = engine.eval_lua(PAIRS)
        report["eligibility"] = check_eligibility(engine, snap, pairs)
        report["groups"] = check_groups(engine, snap, pob, pairs)
        report["own_area"] = check_own_area(engine, snap, pob)
        failed += sum(len(report[k]["mismatch"]) for k in ("eligibility", "groups", "own_area"))
    text = json.dumps(report, indent=1)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    print(json.dumps({"static": [compared, same, len(diffs), len(pob_omits)], "calc": {k: (v if type(v) is int else len(v)) for k, v in calc.items()}}))
    if snap_v3:
        print(json.dumps({k: {n: (v if type(v) is int else len(v)) for n, v in report[k].items()}
                          for k in ("parts", "area", "counts") + (("eligibility", "groups", "own_area") if snap_v4 else ())}))
    return 0 if not diffs and not calc["mismatch"] and not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
