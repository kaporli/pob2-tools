"""Read-only, diagnostic-only Dreamer's Wrath experiment for PoB 0.26.0.

Run in a separate process. See docs/dreamers-wrath.md for scope and assumptions.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

HERALD = "HeraldOfChayulaPlayer"
WRATH = "HeraldOfChayulaActivePlayer"
BLADES = "WhirlingBladesPlayer"
BLIND = {11871, 53471, 11836, 32721}
ROUTES = {
    "original": (),
    "decay": (14446, 53756, 21377, 45922),
    "chaos": (14446, 58022, 5186, 6800),
}


def group_for(groups, effect):
    # Imports can contain a second, bare tree grant. Never sum the two copies.
    matches = [g for g in groups if g["enabled"] and
               any(s["id"] == effect for s in g["activeSkills"])]
    if len(matches) > 1:
        matches = [g for g in matches if len(g["gems"]) > 1]
    if len(matches) != 1:
        raise ValueError(f"Missing or ambiguous active group for {effect}")
    return matches[0]


def select(engine, group, effect):
    skill = next(s for s in group["activeSkills"] if s["id"] == effect)
    engine.call("set_main_skill", {"group": group["index"], "skill": skill["index"]})
    actual = engine.eval_lua("return build.calcsTab.mainEnv.player.mainSkill.activeEffect.grantedEffect.id")
    if actual != effect:
        raise ValueError(f"Selected {actual} instead of {effect}")


def respec(engine, route):
    path = ROUTES[route]
    if not path:
        return
    before = engine.call("get_tree")
    original = {n["id"] for n in before["allocated"]}
    if not BLIND <= original or original.intersection(path):
        raise ValueError("This four-point swap requires the original blind branch")
    engine.call("dealloc_nodes", {"ids": [11871]})
    engine.call("alloc_nodes", {"ids": list(path)})
    engine.eval_lua("""
        local spec = build.spec
        spec:SwitchAttributeNode(14446, spec:GetAttributeIndexForNodeId(14446, "Dexterity"))
        spec:BuildAllDependsAndPaths()
        assert(spec.nodes[14446].dn == "Dexterity")
    """)
    after = engine.call("get_tree")
    if (after["pointsUsed"] != before["pointsUsed"] or
            {n["id"] for n in after["allocated"]} != (original - BLIND) | set(path)):
        raise ValueError("Unexpected tree change")


# Measure PoB's response to a known quantity of added Chaos on the explosion
# alone. Restore the original stat set even if a calculation fails.
PROBE = """
local s = build.calcsTab.mainEnv.player.mainSkill
local a = s.activeEffect
local set = a.statSet.statSet
assert(set.label == "Explosion")
local buff = a.grantedEffect.statSets[1]
assert(buff.label == "Buff")
assert(buff.stats[1] == "skill_grants_apply_X_decay_on_hit_with_non_herald_attacks")
local base = buff.levels[a.level][1]
local found = false
for _, pair in ipairs(set.constantStats) do
    if pair[1] == "skill_deal_X_chaos_damage_per_decay_consumed" and pair[2] == 1 then found = true end
end
assert(found)
local original = set.baseMods
local function recalc()
    build.buildFlag = true
    runCallback("OnFrame")
    assert(build.calcsTab.mainEnv.player.mainSkill.activeEffect.statSet.statSet == set)
    return build.calcsTab.mainOutput.AverageDamage
end
local function dose(n)
    set.baseMods = {}
    for _, mod in ipairs(original or {}) do table.insert(set.baseMods, mod) end
    for _, key in ipairs({"ChaosMin", "ChaosMax"}) do
        table.insert(set.baseMods, modLib.createMod(key, "BASE", n, "Skill:HeraldOfChayulaPlayer"))
    end
    return recalc()
end
local o = build.calcsTab.mainOutput
local out = {level=a.level, base=base, native=o.AverageDamage, crit=o.CritChance, multi=o.CritMultiplier}
local ok, err = pcall(function() out.low = dose(100) out.high = dose(200) end)
set.baseMods = original
out.restored = recalc()
assert(ok, err)
return out
"""


def sensitivity(samples):
    first = samples["low"] - samples["native"]
    second = samples["high"] - samples["low"]
    if not (math.isfinite(first) and first > 0 and math.isclose(first, second, abs_tol=0.01)
            and math.isclose(samples["native"], samples["restored"], abs_tol=1e-6)):
        raise ValueError("Unstable, nonlinear or missing explosion response")
    return first / 100


def measure(engine):
    groups = engine.call("get_skills")["groups"]
    herald = group_for(groups, HERALD)
    select(engine, herald, WRATH)
    pop = engine.call("get_stats", {"keys": ["AverageDamage", "Time", "ManaCost"]})
    select(engine, group_for(groups, BLADES), BLADES)
    stats = engine.call("get_stats", {"keys": [
        "HitChance", "Speed", "ManaRegen", "ManaUnreserved", "ManaCost", "Life", "EnergyShield", "Mana", "FireResist", "ColdResist",
        "LightningResist", "Str", "Dex", "Int", "ReqStr", "ReqDex", "ReqInt",
    ]})
    decay = engine.eval_lua("""
        local s = build.calcsTab.mainEnv.player.mainSkill
        local m, c = s.skillModList, s.skillCfg
        return (1 + m:Sum("INC", c, "DecayInflicted") / 100) * m:More(c, "DecayInflicted")
    """)
    engine.eval_lua(f"""
        local gem = build.skillsTab.socketGroupList[{herald['index']}].gemList[1]
        gem.statSet.HeraldOfChayulaPlayer = 2
    """)
    select(engine, herald, HERALD)
    response = engine.eval_lua(PROBE)
    per_hit = response["base"] * decay
    marginal = sensitivity(response)
    flask = engine.eval_lua("""
        for _, name in ipairs({"Flask 1", "Flask 2"}) do
            local slot = build.itemsTab.slots[name]
            local item = slot and build.itemsTab.items[slot.selItemId]
            local f = item and item.flaskData
            if f and (f.manaTotal or 0) > 0 then
                return {slot=name, name=item.name, mana_total=f.manaTotal,
                        instant_percent=f.instantPerc, duration_s=f.duration,
                        charges_used=f.chargesUsed, charges_max=f.chargesMax,
                        charges_per_s=f.gainBase}
            end
        end
    """)
    return dict(stats=stats, flask=flask, unmet=[k for k in ("Str", "Dex", "Int") if stats[k] < stats["Req" + k]],
                trigger=pop, explosion=response, decay_per_hit=per_hit,
                chaos_per_decay=marginal, proxy_per_contact=per_hit * marginal * stats["HitChance"] / 100)


def repair_tree(engine):
    from pob2opt.combat.dreamer_search import repairs, STAT_KEYS

    stats = engine.call("get_stats", {"keys": list(STAT_KEYS)})
    nodes = engine.eval_lua("""
        local ids = {}
        for id, n in pairs(build.spec.allocNodes) do
            if n.isAttribute and n.dn == "Dexterity" then table.insert(ids, id) end
        end
        table.sort(ids)
        return ids
    """)
    moves = repairs(stats, len(nodes))
    if not moves:
        return None
    strength, intelligence = moves[0]
    changes = dict(zip(nodes, ["Strength"] * strength + ["Intelligence"] * intelligence))
    for node, attr in changes.items():
        engine.eval_lua(f"""
            local spec = build.spec
            spec:SwitchAttributeNode({node}, spec:GetAttributeIndexForNodeId({node}, "{attr}"))
            spec:BuildAllDependsAndPaths()
            assert(spec.allocNodes[{node}].dn == "{attr}")
        """)
    return changes


def prepare(engine, xml, route, gear):
    summary = engine.call("load_build_xml", {"xml": xml})
    if summary["ascendancy"] != "Acolyte of Chayula":
        raise ValueError("Expected Acolyte of Chayula")
    respec(engine, route)
    for slot, raw in gear.items():
        result = engine.call("equip_item", {"slot": slot, "raw": raw})
        if engine.call("get_items")[slot]["id"] != result["itemId"]:
            raise ValueError(f"Failed to equip {slot}")
    return repair_tree(engine)


def run(engine, xml, items, routes, budget, anchors):
    from pob2opt.combat.dreamer_search import combinations

    # This capture format is specifically for the one-exalt sample.
    pools = {slot: {"owned": 0} for slot in items}
    raws = {}
    for slot, candidates in items.items():
        for raw in candidates:
            name = raw.splitlines()[1]
            if name in pools[slot]:
                raise ValueError(f"Duplicate candidate name in {slot}: {name}")
            pools[slot][name] = 1
            raws[slot, name] = raw
    rows = []
    for picks in combinations(pools, budget, anchors):
        names = {slot: name for slot, name in picks.items() if name != "owned"}
        gear = {slot: raws[slot, name] for slot, name in names.items()}
        for route in routes:
            changes = prepare(engine, xml, route, gear)
            for blind in (False, True):
                engine.call("set_config", {"name": "conditionEnemyBlinded", "value": blind})
                rows.append(dict(route=route, items=names, changes=changes, blind=blind,
                                 **measure(engine)))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("--items", type=Path, help="Pre-screened one-exalt PoB rares by slot")
    parser.add_argument("--routes", nargs="+", choices=ROUTES, default=["original"])
    parser.add_argument("--budget", type=int, default=2)
    parser.add_argument("--helmet")
    parser.add_argument("--amulet")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    anchors = {slot: name for slot, name in (("Helmet", args.helmet), ("Amulet", args.amulet)) if name}
    out = args.out.resolve()
    xml = args.build.read_text(encoding="utf-8-sig")
    items = json.loads(args.items.read_text(encoding="utf-8")) if args.items else {}
    if set(items) - {"Amulet", "Helmet"}:
        parser.error("Supported slots are Amulet and Helmet")
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / name) for name in ("pob2-mcp", "pob2-optimizer")]
    from pob2mcp.engine import Pob2Engine

    with Pob2Engine() as engine:
        engine.eval_lua("print = function() end")
        rows = run(engine, xml, items, args.routes, args.budget, anchors)
    report = dict(diagnostic_only=True, objective=None, budget=args.budget, anchors=anchors,
                  xml_sha256=hashlib.sha256(xml.encode()).hexdigest(), candidates=items, rows=rows)
    with out.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
