"""What a new client build changes in the coverage units, in the passive tree and in the hashes the repository names.

    python scripts/new_build_units.py units <old collection.json> <new collection.json>     (--cache of coverage_map.py on both builds)
    python scripts/new_build_units.py tree <old dump> <new dump>
    python scripts/new_build_units.py stale <map.json of new_build_run.py>
"""
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "scripts")]


def units(old, new):
    import coverage_map
    rows = [coverage_map.analyse(json.loads(p.read_text(encoding="utf-8")))["units"] for p in (old, new)]
    both = [defaultdict(Counter) for _ in rows]
    for unit, bag in zip(rows, both):
        for u in unit:
            bag[u["category"], u["entity"], u["stat"]][u["status"], u["reason"][:110]] += 1
    stats = [{u["stat"] for u in r} for r in rows]
    fresh = stats[1] - stats[0]
    print("stats gone", sorted(stats[0] - stats[1]))
    print("stats new", len(fresh))
    first = {}
    for u in rows[1]:
        if u["stat"] in fresh:
            first.setdefault((u["status"], u["stat"]), (u["category"], u["entity"], u["reason"][:140]))
    for k, v in sorted(first.items()):
        print(" ", *k, "|", *v)
    print("changed units")
    for k in sorted(both[0].keys() & both[1].keys()):
        if both[0][k] != both[1][k]:
            print(" ", *k, dict(both[0][k]), "->", dict(both[1][k]))
    print("added units that no model reads")
    for k in sorted(both[1].keys() - both[0].keys()):
        if k[2] not in fresh and not any(s == "modeled" for s, _ in both[1][k]):
            print(" ", *k, *max(both[1][k]))


def tree(old, new):
    graphs = [{r["file"]: r for r in map(json.loads, (p / "parsed/psg.jsonl").open(encoding="utf-8"))} for p in (old, new)]
    names = []
    for p in (old, new):
        lines = (p / "tables/PassiveSkills.jsonl").open(encoding="utf-8")
        columns = [c["name"] for c in json.loads(next(lines))["columns"]]
        rows = (r if isinstance(r, dict) else dict(zip(columns, r)) for r in map(json.loads, lines))
        names.append({r["PassiveSkillGraphId"]: r["Id"] for r in rows})
    for k in sorted(graphs[0].keys() & graphs[1].keys()):
        if graphs[0][k] == graphs[1][k]:
            print(k, "same")
            continue
        nodes = [{n["id"] for g in x[k]["groups"] for n in g["nodes"]} for x in graphs]
        links = [{tuple(sorted((n["id"], i))) for g in x[k]["groups"] for n in g["nodes"] for i in n["links"]} for x in graphs]
        print(k, *map(len, nodes))
        for side, sign in ((0, "-"), (1, "+")):
            print(" ", sign, "nodes", sorted(names[side].get(i, str(i)) for i in nodes[side] - nodes[1 - side]))
            print(" ", sign, "links", sorted(" - ".join(names[side].get(i, str(i)) for i in e) for e in links[side] - links[1 - side]))


def stale(table):
    old, hit = set(json.loads(table.read_text(encoding="utf-8")).values()), {}
    for f in subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=ROOT, check=True).stdout.split("\n"):
        if f.endswith((".py", ".md", ".json", ".yml", ".toml", ".txt")):
            found = old & set(re.findall(r"\b[0-9a-f]{64}\b", (ROOT / f).read_text(encoding="utf-8", errors="replace")))
            if found:
                hit[f] = len(found)
    print(len(old), "snapshots get a new hash;", len(hit), "files name an old one")
    print(dict(Counter("/".join(f.split("/")[:2]) if "/" in f and not f.startswith("scripts") else "scripts" for f in hit)))
    for f, n in sorted(hit.items()):
        if f.endswith(".py"):
            print(" ", f, n)


if __name__ == "__main__":
    {"units": units, "tree": tree, "stale": stale}[sys.argv[1]](*map(Path, sys.argv[2:]))
