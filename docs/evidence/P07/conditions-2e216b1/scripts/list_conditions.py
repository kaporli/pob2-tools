"""Usage: python -I list_conditions.py <engine worktree> <runs dir> <out dir>. Counts `requires` strings on passive and item stats -> requires_freq.json."""
import json, sys
from collections import defaultdict, Counter
WT, RUNS, OUT = [a.replace("\\", "/").rstrip("/") for a in sys.argv[1:4]]
sys.path.insert(0, WT + "/pob2-optimizer")
from pob2opt.catalog import client_stats
data = client_stats.load(json.load(open(OUT + "/client_stats_snapshot.json")))
pas = json.load(open(RUNS + "/passive-excerpt/passives.json"))["passives"]
pob = {n["id"]: n for n in json.load(open(RUNS + "/passive-excerpt/pob_nodes_1_0.json"))["nodes"]}
mods = json.load(open(RUNS + "/gear-excerpt/mods.json"))["mods"]
cache = {}
def der(s):
    if s not in cache:
        cache[s] = client_stats.derive(s, data["stats"].get(s), data["text"].get(s))
    return cache[s]
req = defaultdict(lambda: {"nodes": [], "items": []})
for p in pas:
    for s, v in p["stats"]:
        r = der(s)
        if r["templates"] and r["requires"]:
            req[" ; ".join(r["requires"])]["nodes"].append((p["graph_id"], p["name"], s, v, [t["name"] for t in r["templates"]]))
for m in mods:
    if m["domain"] != 1:
        continue
    for s, v in m["stats"]:
        r = der(s)
        if r["templates"] and r["requires"]:
            req[" ; ".join(r["requires"])]["items"].append((m["id"], s, v, [t["name"] for t in r["templates"]]))
rank = sorted(req.items(), key=lambda kv: -(len(kv[1]["nodes"]) + len(kv[1]["items"])))
json.dump({k: v for k, v in rank}, open(OUT + "/requires_freq.json", "w"), indent=1)
for k, v in rank[:70]:
    print(len(v["nodes"]), len(v["items"]), k)
