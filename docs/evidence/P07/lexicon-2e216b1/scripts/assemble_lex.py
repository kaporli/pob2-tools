"""Turns pob_lex_raw.json and pob_lex_def_raw.json into pob_lex_hits.json and pob_lex_def.json.
Usage: python -I assemble_lex.py <lexicon-excerpt dir> <passive-excerpt dir>   (needs pob_nodes_1_0.json, passives.json)"""
import json, re, sys
D = sys.argv[1].replace("\\", "/").rstrip("/") + "/"
P = sys.argv[2].replace("\\", "/").rstrip("/") + "/"
inp = {s["name"]: s for s in json.load(open(D + "scenarios_lex_in.json"))["scenarios"]}
raw = {r["name"]: r for r in json.load(open(D + "pob_lex_raw.json"))["results"]}
rawd = {r["name"]: r for r in json.load(open(D + "pob_lex_def_raw.json"))["results"]}
nodes = {n["id"]: n for n in json.load(open(P + "pob_nodes_1_0.json"))["nodes"]}
pas = {p["graph_id"]: p for p in json.load(open(P + "passives.json"))["passives"]}
CUR = re.compile(r"^(Physical|Fire|Cold|Lightning|Chaos)(HitAverage|CritAverage|MinBase|MaxBase|SummedMinBase|SummedMaxBase|Stored(Hit|Crit)(Min|Max|Avg))$")
EXTRA = {"TotalMin", "TotalMax", "AverageHit", "AverageDamage", "CritChance", "CritMultiplier", "CritEffect", "PreEffectiveCritChance",
         "PreEffectiveCritMultiplier", "HitChance", "AccuracyHitChance", "Accuracy", "Speed", "HitSpeed", "CastRate", "Time", "TotalDPS",
         "DpsMultiplier", "PhysicalEnemyDamageMult", "FireEnemyDamageMult", "ColdEnemyDamageMult", "LightningEnemyDamageMult", "ChaosEnemyDamageMult"}


def common(s, r):
    nds = [{"id": n, "name": nodes[n]["name"], "sd": nodes[n]["sd"], "pob_mods": nodes[n]["mods"], "client_stats": pas[n]["stats"]} for n in s["nodes"]]
    carried = sorted({st for n in s["nodes"] for st, _ in pas[n]["stats"]})
    return {"name": s["name"], "class": s["class"], "level": s["level"], "skill": s["skill"], "targets": s["targets"],
            "carried_node_stats": carried, "nodes": s["nodes"], "node_details": nds,
            "items": [{k: it[k] for k in ("slot", "base", "quality", "text", "mods")} for it in s["items"]],
            "config": s["config"], "enemy": r["enemy"], "recalc_verified_stable": r["verify_stable"]}


def check(s, r, errs):
    if "error" in r:
        errs.append((s["name"], r["error"])); return False
    if not r["verify_stable"] or r["nodes_counted"] != len(s["nodes"]) or r["char_level"] != s["level"] or r["class"] != s["class"]:
        errs.append((s["name"], "verification failed")); return False
    # PoB joins a wrapped mod line into one; compare with whitespace folded
    have = " | ".join(" ".join(l.split()) for it in r["items_parsed"] for l in it["explicit"])
    lines = {" ".join(l.split()) for it in s["items"] for m in it["mods"] for l in m["lines"]}
    if not all(l in have for l in lines):
        errs.append((s["name"], "item lines not worn: %s" % sorted(l for l in lines if l not in have))); return False
    if sorted(i["slot"] for i in r["items_parsed"]) != sorted(i["slot"] for i in s["items"]):
        errs.append((s["name"], "item slots differ")); return False
    return True


errs, hits, defs = [], [], []
for name, s in inp.items():
    r, d = raw[name], rawd[name]
    if not (check(s, r, errs) and check(s, d, errs)):
        continue
    attack = "out_mainhand" in r
    src = r["out_mainhand"] if attack else r["out"]
    h = common(s, r)
    sd = r["pob_skill_data"]
    h.update({"skill_level_requested": 1, "skill_level": sd["gem_level_used"], "supports": [],
              "pob": {"kind": "attack" if attack else "spell", "hit": {k: v for k, v in src.items() if CUR.match(k) or k in EXTRA}, "hit_all": src,
                      "global_out": r["out"] if attack else None, "weapon": r["weapon_data"].get("weapon1") if attack else None,
                      "attributes": {k: r["player_basic"][k] for k in ("Str", "Dex", "Int")}, "enemy": r["enemy"], "recalc_verified_stable": True},
              "pob_skill_data": sd})
    hits.append(h)
    df = common(s, d)
    df.update({"pob_def": d["out"], "player_basic": d["player_basic"], "items_parsed": d["items_parsed"], "node_info": d["node_info"]})
    defs.append(df)
notes = ["PoB 0.26.0 (2e216b1) headless via pob2-mcp, tree 1_0. Runner and field filters copied from docs/evidence/P07/pob-scenarios-2e216b1 and defence-2e216b1 (runner_def_items.lua), reading scenarios_lex_in.json.",
         "Each scenario: character level fixed (build.characterLevelAutoMode=false), gem level 1 as requested (default weapon skills are scaled by PoB; see skill_level), enemy None at the character level, quality 0, items Rare with 'Implicits: 0' and mods rolled at 50% of the range.",
         "Nodes allocated directly (node.alloc=true, allocNodes[id]); env.allocNodes confirmed to hold each id. Every item mod line was confirmed in the parsed item (explicit lines) and every slot filled.",
         "recalc_verified_stable: the second recalculation gave identical hit fields (hit runner: TotalMin, TotalMax, AverageHit, CritChance, Speed, HitChance) and identical defence fields (def runner: all fields it records).",
         "targets: the stat ids each scenario was built for. carried_node_stats: every client stat of the allocated nodes (targets plus incidental ones). pob_def has no skill (def runner)."]
json.dump({"source": "PoB 0.26.0 (2e216b1) headless", "notes": notes, "scenarios": hits}, open(D + "pob_lex_hits.json", "w"), indent=1)
json.dump({"source": "PoB 0.26.0 (2e216b1) headless", "notes": notes, "scenarios": defs}, open(D + "pob_lex_def.json", "w"), indent=1)
print(len(hits), len(defs), "kept; dropped:", errs)
