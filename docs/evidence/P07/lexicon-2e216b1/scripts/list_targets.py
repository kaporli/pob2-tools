"""Lists lexicon-derived named unconditional stats missing from passives._STATS, with the nodes and item mods that carry them.
Usage: python -I list_targets.py <engine-lexicon worktree> <runs dir> -> candidates.json"""
import json, sys
from collections import defaultdict
WT, RUNS = sys.argv[1], sys.argv[2]
sys.path.insert(0, WT + "/pob2-optimizer")
from pob2opt.catalog import client_stats, passives
snap = json.load(open(RUNS + "/lexicon-excerpt/client_stats_snapshot.json"))
data = client_stats.load(snap)
pas = json.load(open(RUNS + "/passive-excerpt/passives.json"))["passives"]
pob = {n["id"]: n for n in json.load(open(RUNS + "/passive-excerpt/pob_nodes_1_0.json"))["nodes"]}
mods = json.load(open(RUNS + "/gear-excerpt/mods.json"))["mods"]
nodes_of = defaultdict(list)
for p in pas:
    for s, v in p["stats"]:
        nodes_of[s].append((p["graph_id"], v, len(p["stats"])))
items_of = defaultdict(list)
for m in mods:
    if m["domain"] == 1:
        for s, v in m["stats"]:
            items_of[s].append((m["id"], v, len(m["stats"])))
out = {}
for s in sorted(set(nodes_of) | set(items_of)):
    if s in passives._STATS:
        continue
    r = client_stats.derive(s, data["stats"].get(s), data["text"].get(s))
    if not r["templates"] or r["requires"]:
        continue
    if any(t["name"].startswith("text:") for t in r["templates"]):
        continue
    nds = nodes_of.get(s, [])
    polled = [pob[n]["mods"] for n, _, _ in nds if n in pob]
    pob_has = any(polled) if polled else None
    out[s] = {"templates": r["templates"], "scale": r["scale"], "signed": r["signed"],
              "nodes": nds, "items": items_of.get(s, []), "pob_node_has_mods": pob_has,
              "in_all_templates": s in passives.all_templates()}
json.dump(out, open(RUNS + "/lexicon-excerpt/candidates.json", "w"), indent=1, default=list)
print(len(out), "candidates;", sum(1 for v in out.values() if v["pob_node_has_mods"] is False), "node-carried with no PoB mods;",
      sum(1 for v in out.values() if v["pob_node_has_mods"] is None and v["items"]), "item-only")
