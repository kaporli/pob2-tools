"""Derive the small regression-only projection from a private #149 PoB export."""
import json
from pathlib import Path
import sys

from pob2opt.domain.identity import content_hash

SOURCE = "6d718716cb2e2afe3183612e908d22b3b2cd979c483ca32fb8c5af8925db755d"
ROOT = Path(__file__).resolve().parents[1] / "benchmarks/chayula/inputs/regression"


def project(snapshot):
    if snapshot["data_hash"] != SOURCE or content_hash(snapshot["tables"]) != SOURCE:
        raise ValueError("unexpected PoB observation hash")
    frozen = json.loads((ROOT / "dawn-topology.json").read_bytes())["node_ids"]
    fixed = ("6800 5186 58022 14446 47976 59538 31765 57821 51741 16387 17088 11604 "
             "56045 61196 61403 48736 10382 4059 25557 55668 35896 17672 20861 45350 "
             "3438 18856").split()
    ids = {str(n) for branch in frozen.values() for n in branch}
    ids.update(fixed + ["14799", "24491"])
    t = snapshot["tables"]
    rows = [e["values"] for e in t["edges"].values()]
    return {"source": SOURCE, "anchor": "24491", "fixed": fixed,
            "nodes": {n: t["nodes"][n]["values"]["kind"] for n in sorted(ids)},
            "edges": sorted([e["a"], e["b"]] for e in rows if e["a"] in ids and e["b"] in ids)}


if __name__ == "__main__":
    result = project(json.loads(Path(sys.argv[1]).read_bytes()))
    print(json.dumps(result, sort_keys=True))
