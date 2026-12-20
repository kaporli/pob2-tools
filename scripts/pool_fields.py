"""Client fields that tell a character-tree node from an atlas one and a rollable item mod from a unique or heist one.

Read from the client with `chayula.client.read_files` (DAT columns of `PassiveSkills` and `Mods`, enum names from the pinned schema):

  node  on the default passive graph (`PassiveSkillTrees` Default, the psg file) and none of: `Ascendancy` set, `AtlasNodeGroup`
        or `AtlasSubTree` set, `IsRootOfAtlasTree`, `BrequelTree` set, `IsProxyPassive`, `IsAnointmentOnly`, `IsJewelSocket`,
        `IsAscendancyStartingNode`
  mod   `Domain` is ITEM and `GenerationType` is PREFIX or SUFFIX and a `SpawnWeight_Values` entry is above 0

`python scripts/pool_fields.py --install <game> --tools <tools>` prints the counts.
"""
import argparse
import base64
import json
from pathlib import Path

from pob2opt.chayula.client import graph, read_files, read_tables

NODE_COLUMNS = ["Id", "PassiveSkillGraphId", "Ascendancy", "IsAttribute", "AtlasNodeGroup", "AtlasSubTree", "IsRootOfAtlasTree",
                "IsAnointmentOnly", "IsProxyPassive", "BrequelTree", "IsJewelSocket", "IsAscendancyStartingNode"]
MOD_COLUMNS = ["Id", "Domain", "GenerationType", "SpawnWeight_Values"]


def enum(tools, name):
    """{name: value} of a schema enumeration (values start at its `indexing`)."""
    schema = json.loads((tools / "schema.json").read_text(encoding="utf-8"))
    e = next(x for x in schema["enumerations"] if x["name"] == name)
    return {n: i + e["indexing"] for i, n in enumerate(e["enumerators"]) if n}


def capture(install, tools):
    """{"nodes": {graph id: {"on_tree", "tree_node", "attribute"}}, "mods": {mod id: {"rollable", "generation", "domain"}}}."""
    _, _, _, raw = read_files(install, tools, tables=[("PassiveSkills", NODE_COLUMNS), ("Mods", MOD_COLUMNS)])
    _, _, _, wide = read_tables(install, tools)
    _, active, _ = graph(base64.b64decode(wide["psg"], validate=True))
    domains, generations = enum(tools, "ModDomains"), enum(tools, "ModGenerationType")
    gen_name = {v: k for k, v in generations.items()}
    nodes = {}
    for r in raw["tables"]["PassiveSkills"]:
        on_tree = r["PassiveSkillGraphId"] in active
        excluded = (r["Ascendancy"] is not None or r["AtlasNodeGroup"] or r["AtlasSubTree"] is not None or r["IsRootOfAtlasTree"]
                    or r["BrequelTree"] is not None or r["IsProxyPassive"] or r["IsAnointmentOnly"] or r["IsJewelSocket"]
                    or r["IsAscendancyStartingNode"])
        nodes[r["PassiveSkillGraphId"]] = {"on_tree": on_tree, "tree_node": bool(on_tree and not excluded),
                                          "attribute": bool(r["IsAttribute"])}
    mods = {}
    for r in raw["tables"]["Mods"]:
        gen = gen_name.get(r["GenerationType"])
        mods[r["Id"]] = {"domain": r["Domain"], "generation": gen,
                         "rollable": bool(r["Domain"] == domains["ITEM"] and gen in ("PREFIX", "SUFFIX")
                                          and any(w > 0 for w in (r["SpawnWeight_Values"] or ())))}
    return {"nodes": nodes, "mods": mods}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    a = ap.parse_args()
    f = capture(a.install.resolve(), a.tools.resolve())
    print("nodes", len(f["nodes"]), "on the default graph", sum(n["on_tree"] for n in f["nodes"].values()),
          "tree nodes", sum(n["tree_node"] for n in f["nodes"].values()))
    print("mods", len(f["mods"]), "rollable", sum(m["rollable"] for m in f["mods"].values()))
