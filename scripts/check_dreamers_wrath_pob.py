"""Dev-only PoB oracle for Dreamer's Wrath (#338): what PoB models of it is compared with the engine's rows.

    python scripts/check_dreamers_wrath_pob.py --install <PoE2 Steam dir> --tools <client tools> \
        [--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob FILE | --pob-results FILE] [--json FILE]

Synthetic Monk builds of the Acolyte of Chayula with node 34817 (Herald of the Dreamer), a one hand mace and passive nodes (no real
character). PoB side (test oracle only, run through `Pob2Engine`, never the MCP server): the level of the Herald, the use rate of Dreamer's
Wrath (main skill), and the explosion (the Herald's second stat set) with a known amount of chaos damage added as its base: the
response per added chaos damage, the crit chance and the crit multiplier. PoB does not model the Decay of the explosion (no consumed
amount, no Decay per hit of the Herald), so there is no PoB row for the Decay consumed, the damage per use or the rotation: those rows are
the engine's own and the tests state their expected values. Engine side: `ClientScorer.score_dreamers_wrath` on the client snapshots.
Takes several minutes.
"""
import argparse
import json
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_granted_skill_level_pob as base  # noqa: E402  (its PoB build document and Herald group)

MACE = "One Hand Mace"
CONFIG = {"enemyLevel": 82, "enemyIsBoss": "None", "enemyChaosResist": 0}
BASE_NODE = 34817
# The path to the Herald node holds a Chaos Damage node (32771, 11 percent) in both trees; the engine allocates it too.
BASE_NODES = (32771, BASE_NODE)
# The client graph and PoB's tree share node ids, but PoB's allocation adds the nodes of the path to a node, so a regular node is given to
# the engine as its graph id and to PoB as the modifier line it carries (the custom modifiers of its configuration).
NODES = {  # name: (graph id, the line the node carries)
    "chaos_damage": (858, "13% increased Chaos Damage"),
    "attack_damage": (7251, "10% increased Attack Damage"),
    "damage": (2200, "10% increased Damage"),
    "area_damage": (36737, "10% increased Area Damage"),
    "melee_damage": (3936, "10% increased Melee Damage"),
    "crit_multiplier": (630, "15% increased Critical Damage Bonus"),
    "attack_speed_1": (97, "3% increased Attack Speed"),
    "attack_speed_2": (9050, "3% increased Attack Speed"),
}
# name: (character level, node names)
ROWS = {
    "base": (80, ()),
    "base_level_100": (100, ()),
    "chaos_damage": (80, ("chaos_damage",)),
    "attack_damage": (80, ("attack_damage",)),
    "damage": (80, ("damage",)),
    "area_damage": (80, ("area_damage",)),
    "melee_damage_no_effect": (80, ("melee_damage",)),
    "crit_multiplier": (80, ("crit_multiplier",)),
    "attack_speed": (80, ("attack_speed_1", "attack_speed_2")),
    "all": (80, ("chaos_damage", "attack_damage", "damage", "area_damage", "crit_multiplier", "attack_speed_1", "attack_speed_2")),
}
CUSTOM = """
local cs = build.configTab.configSets[build.configTab.activeConfigSetId]
cs.customModsList = { { title = "Default", enabled = true, text = [[%s]] } }
build.configTab:BuildModList()
build.buildFlag = true
runCallback("OnFrame")
"""
SPEED_KEYS = ("Speed", "Time", "HitChance", "CritChance", "CritMultiplier", "AverageHit")
PROBE = """
local s = build.calcsTab.mainEnv.player.mainSkill
local a = s.activeEffect
local set = a.statSet.statSet
assert(set.label == "Explosion", "not the explosion stat set")
local original = set.baseMods
local function recalc()
    build.buildFlag = true
    runCallback("OnFrame")
    assert(build.calcsTab.mainEnv.player.mainSkill.activeEffect.statSet.statSet == set)
    return build.calcsTab.mainOutput
end
local function dose(n)
    set.baseMods = {}
    for _, mod in ipairs(original or {}) do table.insert(set.baseMods, mod) end
    for _, key in ipairs({"ChaosMin", "ChaosMax"}) do
        table.insert(set.baseMods, modLib.createMod(key, "BASE", n, "Skill:HeraldOfChayulaPlayer"))
    end
    local o = recalc()
    return {avg = o.AverageHit, crit = o.CritChance, multi = o.CritMultiplier, hit = o.HitChance, chaos_max = o.ChaosMax}
end
local out = {level = a.level}
local ok, err = pcall(function() out.low = dose(100) out.high = dose(200) end)
set.baseMods = original
recalc()
assert(ok, err)
return out
"""


SELECT_EXPLOSION = """
local gem = build.skillsTab.socketGroupList[1].gemList[1]
gem.statSet = gem.statSet or {}
gem.statSet.HeraldOfChayulaPlayer = 2
build.buildFlag = true
runCallback("OnFrame")
"""


def load(engine, name, level, nodes, group):
    engine.call("load_build_xml", {"xml": base.DOC.format(level=level, groups=group.format(supports="")), "name": name})
    engine.call("alloc_nodes", {"ids": [BASE_NODE]})
    if nodes:
        engine.eval_lua(CUSTOM % chr(10).join(NODES[n][1] for n in nodes))
    for key, value in CONFIG.items():
        engine.call("set_config", {"name": key, "value": value})
    engine.call("equip_item", {"raw": "\n".join(["Rarity: RARE", "Oracle Mace", "Marauding Mace"]), "slot": "Weapon 1"})


def pob_row(engine, name, level, nodes):
    load(engine, name, level, nodes, base.GROUP)
    skills = engine.call("get_skills")["groups"][0]["activeSkills"]
    index = {s["id"]: s["index"] for s in skills}
    engine.call("set_main_skill", {"group": 1, "skill": index["HeraldOfChayulaActivePlayer"]})
    wrath = engine.call("get_stats", {"all": True})
    row = {"character_level": level, "nodes": [list(NODES[n]) for n in nodes], "wrath": {k: wrath.get(k) for k in SPEED_KEYS},
           "wrath_level": engine.eval_lua("return build.calcsTab.mainEnv.player.mainSkill.activeEffect.level")}
    engine.call("set_main_skill", {"group": 1, "skill": index["HeraldOfChayulaPlayer"]})
    engine.eval_lua(SELECT_EXPLOSION)
    row["explosion"] = engine.eval_lua(PROBE)
    return row


def pob_side(pob_root, mcp):
    sys.path.insert(0, mcp)
    from pob2mcp.engine import Pob2Engine
    out, engine, loads = {}, None, 0
    for name, (level, nodes) in ROWS.items():
        if engine is None or loads >= 6:
            engine, loads = Pob2Engine(pob_root), 0
        out[name] = pob_row(engine, name, level, nodes)
        loads += 1
    return out


def close(a, b, rel=1e-9):
    return abs(a - b) <= rel * max(abs(a), abs(b), 1e-300)


def engine_side(scorer, enemy, pob):
    """Per row: the engine's Herald level, use rate of Dreamer's Wrath, crit chance, crit multiplier and damage per added chaos."""
    from pob2opt.combat import dreamers_wrath as dwm
    from pob2opt.evaluation import client_score as cs
    bases = {}
    for key, w in scorer.replay._weapons.items():
        bases.setdefault(w["class_id"], key[0])
    items = ({"slot": "Weapon 1", "base_id": bases[MACE], "mods": []},)
    rows = {}
    for name, (level, nodes) in ROWS.items():
        build = cs.Build("Monk", level, "Melee1HMacePlayer", 20, items=items, rewards=None,
                         nodes=BASE_NODES + tuple(NODES[n][0] for n in nodes))
        s = scorer.score_dreamers_wrath(build, enemy, dwm.Scenario(attacks_per_use=4, enemy_level=82))
        rows[name] = {"status": s.status, "reasons": list(s.reasons)}
        if s.status == "scored":
            d = s.as_dict()
            e, u = d["explosion"], d["use"]
            rows[name].update(herald_level=d["herald"]["level"], herald_base_level=d["herald"]["base_level"], wrath_seconds=u["wrath_seconds"],
                              speed_pct=e["speed_pct"], crit_pct=e["crit_pct"], base_crit_pct=e["base_crit_pct"],
                              crit_multiplier=e["crit_multiplier"], hit_pct=e["hit_pct"], damage_per_decay=e["damage_per_decay_after_enemy"])
    return rows


def compare(pob, eng):
    """[(row, what, PoB, engine, verdict)]."""
    out = []
    for name, p in pob.items():
        e = eng[name]
        if e["status"] != "scored":
            out.append((name, "engine", None, e["reasons"], "refused"))
            continue
        x = p["explosion"]
        slope = (F(str(x["high"]["avg"])) - F(str(x["low"]["avg"]))) / 100
        checks = [
            ("herald level", p["explosion"]["level"], e["herald_base_level"]),
            ("explosion crit chance (percent)", x["low"]["crit"], float(F(e["crit_pct"]))),
            ("explosion crit multiplier", x["low"]["multi"], float(F(e["crit_multiplier"]))),
            ("explosion damage per added chaos", float(slope), float(F(e["damage_per_decay"]))),
            ("Dreamer's Wrath use rate (per second)", p["wrath"]["Speed"], float(1 / F(e["wrath_seconds"]))),
        ]
        for what, a, b in checks:
            out.append((name, what, a, b, "agree" if close(a, b, 1e-6) else "differ"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--pob-root")
    ap.add_argument("--mcp")
    ap.add_argument("--save-pob", type=Path)
    ap.add_argument("--pob-results", type=Path)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    if args.pob_results:
        pob = json.loads(args.pob_results.read_text(encoding="utf-8"))
    else:
        pob = pob_side(args.pob_root, args.mcp)
        if args.save_pob:
            args.save_pob.write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    from check_dreamers_wrath_score import scorer_and_enemy  # the same scorer as the score evidence
    scorer, enemy = scorer_and_enemy(args.install.resolve(), args.tools.resolve())
    eng = engine_side(scorer, enemy, pob)
    rows = compare(pob, eng)
    for r in rows:
        print(*r)
    if args.json:
        args.json.write_text(json.dumps({"engine": eng, "comparison": [list(r) for r in rows]}, indent=1, sort_keys=True) + "\n",
                             encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
