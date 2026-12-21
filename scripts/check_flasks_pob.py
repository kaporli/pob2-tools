"""Compare `combat.flasks` with the saved reference rows (PoB 0.26.0, 2e216b1, test oracle only) of docs/evidence/flasks-332 (#332).

The reference rows are item data (`flaskData`, `charmData`) of the cases in cases.json. The engine side reads the client snapshot
`flasks-snapshot.json` (`catalog.flasks/1`). Offline: no client or PoB needed.
Usage (PYTHONPATH="pob2-optimizer;scripts"): python scripts/check_flasks_pob.py [--dir docs/evidence/flasks-332] [--out check.txt]

Known differences, reported and not compared (the engine follows the client text):
* a charm with both an increased duration and Quality: the client says a charm gains 1% INCREASED duration per Quality (summed with
  the other increases); the reference multiplies the two.
* maximum charges: the reference keeps a fraction (87.5); the engine rounds down and the check compares with the rounded value.
* flasks: the reference forces Quality 20 on these items, so the engine rows use quality 20.
"""
import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "scripts")]

from pob2opt.catalog import flasks as catalog  # noqa: E402
from pob2opt.combat import flasks as model  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

DIR = ROOT / "docs/evidence/flasks-332"
KNOWN_DIFFERENT = {"quality_10 duration_20 Ruby Charm"}
TOL = 1e-6


def engine_row(index, case, reference):
    quality = 20 if reference["base_data"].get("life") or reference["base_data"].get("mana") else case.get("quality", 0)
    b = index.base(case["base"])
    item = model.Item(b["id"], tuple((s, v) for s, v in case["stats"]), quality)
    rep = model.report(index, [item], model.Scenario(kill_rate=1.0, stats=(("slot", "num_charm_slots", 1),)))
    r = rep["flasks"][0]
    out = {"chargesMax": r["max_charges"], "chargesUsed": r["charges_used"], "duration": round(r["recovery_time_s"] + 1e-9, 1),
           "gainBase": r["gain"]["per_minute_per_s"], "gainInc": r["gain"]["increase_percent"]}
    if r["kind"] in ("life", "mana"):
        out[f"{r['kind']}Base"] = r["amount"]
        out[f"{r['kind']}Instant"] = r["amount"] * r["instant_share"]
        out[f"{r['kind']}Gradual"] = r["amount"] * (1 - r["instant_share"])
        out["instantPerc"] = r["instant_share"] * 100
    return out


def compare(index, cases, rows):
    """[(case name, field, engine, reference, status)] with status "equal", "different" or "known"."""
    out = []
    for case, ref in zip(cases, rows):
        if case["name"] != ref["name"]:
            raise ValueError(f"case {case['name']!r} and reference {ref['name']!r} differ")
        got = engine_row(index, case, ref)
        for key, value in got.items():
            if key not in ref["data"]:
                continue
            want = ref["data"][key]
            if key == "chargesMax":
                want = math.floor(want + 1e-9)  # the reference keeps a fractional maximum; a charge is whole
            status = "equal" if abs(value - want) <= TOL else "known" if case["name"] in KNOWN_DIFFERENT else "different"
            out.append((case["name"], key, value, want, status))
    return out


def run(directory):
    d = Path(directory)
    snap = json.loads((d / "flasks-snapshot.json").read_text(encoding="utf-8"))
    index = catalog.load(snap, content_hash(snap))
    cases = json.loads((d / "cases.json").read_text(encoding="utf-8"))
    rows = json.loads((d / "pob_flasks.json").read_text(encoding="utf-8"))
    return compare(index, cases, rows), content_hash(snap)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", default=str(DIR))
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    res, digest = run(args.dir)
    lines = [f"snapshot catalog.flasks/1 {digest}"]
    lines += [f"{s:9} {n} {k}: engine {a!r} reference {b!r}" for n, k, a, b, s in res if s != "equal"]
    tally = {s: sum(1 for r in res if r[4] == s) for s in ("equal", "known", "different")}
    lines.append(f"compared {len(res)} values: {tally['equal']} equal, {tally['known']} known differences, {tally['different']} different")
    text = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8", newline="\n")
    print(text, end="")
    return 1 if tally["different"] else 0


if __name__ == "__main__":
    sys.exit(main())
