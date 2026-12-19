import json, re, os, sys
# usage: python assemble.py [DIR]   (DIR defaults to this script's directory)
# Inputs not in this directory: PASSIVE_DIR env var (default DIR/passive-excerpt) holding
# pob_nodes_1_0.json and passives.json.
DIR = (sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))) + "/"
PDIR = os.environ.get("PASSIVE_DIR", DIR + "passive-excerpt") + "/"
inp = {s["name"]: s for s in json.load(open(DIR + "scenarios_in.json"))["scenarios"]}
raw = json.load(open(DIR + "pob_raw.json"))["results"]
nodes = {n["id"]: n for n in json.load(open(PDIR + "pob_nodes_1_0.json"))["nodes"]}
pas = {p["graph_id"]: p for p in json.load(open(PDIR + "passives.json"))["passives"]}
CUR = re.compile(r"^(Physical|Fire|Cold|Lightning|Chaos)(HitAverage|CritAverage|MinBase|MaxBase|SummedMinBase|SummedMaxBase|Stored(Hit|Crit)(Min|Max|Avg))$")
EXTRA = {"TotalMin", "TotalMax", "AverageHit", "AverageDamage", "CritChance", "CritMultiplier", "CritEffect", "PreEffectiveCritChance",
         "PreEffectiveCritMultiplier", "HitChance", "AccuracyHitChance", "Accuracy", "Speed", "HitSpeed", "CastRate", "Time", "TotalDPS",
         "DpsMultiplier", "PhysicalEnemyDamageMult", "FireEnemyDamageMult", "ColdEnemyDamageMult", "LightningEnemyDamageMult", "ChaosEnemyDamageMult"}
scen, dropped = [], []
for r in raw:
    s = inp[r["name"]]
    if "error" in r:
        dropped.append((r["name"], r["error"])); continue
    applied = [e["name"] for e in r["pob_skill_data"]["effect_list"] if e["support"]]
    if sorted(applied) != sorted(s["supports"]):
        dropped.append((r["name"], "supports not applied: %s vs %s" % (applied, s["supports"]))); continue
    if not r["verify_stable"] or r["nodes_counted"] != len(s["nodes"]) or r["char_level"] != 50:
        dropped.append((r["name"], "verification failed")); continue
    attack = "out_mainhand" in r
    src = r["out_mainhand"] if attack else r["out"]
    hit = {k: v for k, v in src.items() if CUR.match(k) or k in EXTRA}
    pob = {"kind": "attack" if attack else "spell", "hit": hit, "hit_all": src,
           "global_out": r["out"] if attack else None,
           "weapon": r["weapon_data"].get("weapon1") if attack else None,
           "attributes": {k: r["player_basic"][k] for k in ("Str", "Dex", "Int")},
           "enemy": r["enemy"], "recalc_verified_stable": True}
    sd = r["pob_skill_data"]
    nds = []
    for n in s["nodes"]:
        nds.append({"id": n, "name": nodes[n]["name"], "sd": nodes[n]["sd"], "pob_mods": nodes[n]["mods"], "client_stats": pas[n]["stats"]})
    items = []
    for it in s["items"]:
        items.append({"slot": it["slot"], "base": it["base"], "quality": it["quality"], "text": it["text"],
                      "mods": [{"id": m["id"], "values": m["values"], "lines": m["lines"], "template": m["template"], "roll_fraction": m["roll_fraction"]} for m in it["mods"]]})
    scen.append({"name": s["name"], "class": s["class"], "level": s["level"], "skill": s["skill"],
                 "skill_level": sd["gem_level_used"], "skill_level_requested": 1,
                 "nodes": s["nodes"], "node_details": nds, "items": items, "supports": s["supports"],
                 "config": s["config"], "pob": pob, "pob_skill_data": sd})
notes = [
 "Changes vs the PoB 0.23.1 dataset: (1) In PoB 0.26.0 the gems Firebolt, Bow Shot and Freezing Shards are flagged fromItem and cannot be found by name, so the runner selects them by gem id (data.gems entry with that exact name). (2) Tree 1_0 has no Mace Damage nodes and no node 6554. Substitutions (client graph ids exist in passives.json with equal values): node 375 (mace_damage_+% 15) -> 27144 (Attack Damage, attack_damage_+% 15) in rolling_slam_ring_added_phys; node 6554 (cold_damage_+% 12) -> 22713 (Cold Damage, cold_damage_+% 12) in frostbolt_cold_nodes and freezing_shards_nodes_weapon. All other nodes, items, supports, enemy config and levels are unchanged.",
 "Engine: PoB 0.26.0 (PathOfBuilding-PoE2 commit 2e216b1) headless via pob2-mcp, tree 1_0. Outputs read from build.calcsTab.mainOutput; attack skills keep per-hit values in mainOutput.MainHand (pob.hit), spells in mainOutput itself.",
 "Character level fixed at 50 (build.characterLevelAutoMode=false). Gems requested at level 1 with quality 0. Mace Strike and Bow Shot are default weapon skills that PoB scales with character level: they ran at gem level 12 (see skill_level, pob_skill_data.level_data baseMultiplier 2.11). All other skills ran at level 1.",
 "Nodes: PoB nodes allocated directly (node.alloc=true; build.spec.allocNodes[id]=node; no path, no points spent; BuildAllDependsAndPaths NOT called because it drops unconnected nodes). env.allocNodes confirmed to contain each id and modDB sums changed. Only nodes whose single PoB mod has no tags and whose single client stat has the same value are used.",
 "Items: item text built from ModItem.lua lines at the recorded fixed roll (roll_fraction of the min-max range, rounded to integer, 2 decimals for fractional ranges), Rare, 'Implicits: 0', Quality 0 unless stated (PoB default is 20 when no Quality line; main.defaultItemQuality set to 0). Weapon local phys is rounded to integers by PoB (weapon.PhysicalMin/Max). Morning Star/Wooden Club/Shortbow/Crude Bow/Recurve Bow/Runic Fork/Ring/Gold Amulet used (Smithing Hammer has base fire damage in PoB data and was avoided).",
 "Enemy: PoB default is enemyIsBoss=Pinnacle (level 82, 50% fire/cold/lightning res, armour 8063, evasion 1175). Scenarios whose config is {} use that default. Others set enemyIsBoss=None, enemyLevel=50 (res 0, armour 808, evasion 462 at level 50), some with enemyArmour/enemyEvasion=0 or explicit resists; see config and pob.enemy.",
 "Damage fields: <Type>MinBase/MaxBase = base before modifiers; <Type>StoredHitMin/Max/Avg = after modifiers, before enemy mitigation (rounded to integers for spells); <Type>HitAverage = after enemy resist/armour, non-crit; <Type>CritAverage crit; TotalMin/TotalMax = non-crit hit after mitigation; AverageHit = crit-weighted average hit (does not include HitChance); TotalDPS includes hit chance and speed.",
 "Controlled Destruction removes crit (CritChance 0). Supports not applicable to the skill are ignored by PoB; scenarios keep only supports confirmed in pob_skill_data.effect_list.",
 "Spell scenarios carry weapon Runic Fork (no weapon damage); pob.weapon is null for them.",
]
json.dump({"source": "PoB 0.26.0 (2e216b1) headless", "notes": notes, "scenarios": scen}, open(DIR + "pob_hits.json", "w"), indent=1)
print(len(scen), "kept; dropped:", dropped)
from collections import Counter
print(Counter(s["pob"]["kind"] for s in scen))
