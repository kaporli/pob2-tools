"""The units of the "minions and companions" family that no score counts as modeled, by stat and reason (#330).

    python scripts/minion_units.py --cache <coverage map cache dir> --out docs/evidence/MINION-SCORE/open-units.json

Reads the collection `coverage_map.py --install ... --cache <dir>` leaves in <dir>/collection.json. Only stat ids, counts, the status and
the engine's reason are written: no client text."""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer")]
import coverage_map  # noqa: E402


def rows(units):
    """[{stat, status, reason, units, by category}], most units first."""
    groups = defaultdict(Counter)
    for u in units:
        if u["family"] == coverage_map.MINION_FAMILY and u["status"] != "modeled":
            groups[u["stat"], u["status"], u["reason"]][u["category"]] += 1
    out = [{"stat": k[0], "status": k[1], "reason": k[2], "units": sum(c.values()), "by_category": dict(sorted(c.items()))}
           for k, c in groups.items()]
    return sorted(out, key=lambda r: (-r["units"], r["stat"], r["status"], r["reason"]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    units = coverage_map.analyse(json.loads((args.cache / "collection.json").read_text(encoding="utf-8")))["units"]
    family = [u for u in units if u["family"] == coverage_map.MINION_FAMILY]
    listed = rows(units)
    status = Counter(u["status"] for u in family)
    head = json.dumps({"schema": "minion_units/1", "units": len(family), "by_status": dict(sorted(status.items()))})
    args.out.write_text(head[:-1] + ', "open": [\n' + ",\n".join(json.dumps(r) for r in listed) + "\n]}\n", encoding="utf-8", newline="\n")
    print(f"{len(family)} units, {dict(status)}, {len(listed)} open rows")


if __name__ == "__main__":
    main()
