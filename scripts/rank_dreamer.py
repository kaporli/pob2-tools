"""Replay a Dreamer capture offline, optionally export a checked finalist with PoB."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / name) for name in ("pob2-mcp", "pob2-optimizer")]
from pob2opt.combat.dreamer_rank import compare, dependencies, evaluate, unlocks
from pob2opt.combat.dreamer_search import item_pools
from dreamers_wrath import BLADES, group_for, measure, prepare, select, with_skills


def export(report, row, xml):
    from pob2mcp.engine import Pob2Engine

    if hashlib.sha256(xml.encode()).hexdigest() != report["xml_sha256"]:
        raise ValueError("Source XML changed since capture")
    if "panels" not in report:
        raise ValueError("Recapture with Spirit and support validation before exporting")
    xml = with_skills(xml, report["panels"][row["profile"]])
    _, raws = item_pools(report["candidates"])
    gear = {slot: raws[slot, name] for slot, name in row["items"].items()}
    with Pob2Engine() as engine:
        engine.eval_lua("print = function() end")
        changes = prepare(engine, xml, row["route"], gear)
        if changes is None or {str(k): v for k, v in changes.items()} != row["changes"]:
            raise ValueError("Cannot reproduce attribute assignment")
        engine.call("set_config", {"name": "conditionEnemyBlinded", "value": row["blind"]})
        select(engine, group_for(engine.call("get_skills")["groups"], BLADES), BLADES)
        saved = engine.call("save_build_xml")["xml"]
        engine.call("load_build_xml", {"xml": saved})
        for key, actual in measure(engine).items():
            if actual != row[key]:
                raise ValueError(f"Reload mismatch for {key}: {actual} vs {row[key]}")
        return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--budget", type=int, default=2)
    parser.add_argument("--seconds", type=float, default=120)
    parser.add_argument("--contacts", type=float, default=1)
    parser.add_argument("--use-flask", action="store_true")
    parser.add_argument("--blind", action="store_true")
    parser.add_argument("--life-floor", type=int, default=0)
    parser.add_argument("--build", type=Path)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    if bool(args.build) != bool(args.export):
        parser.error("--build and --export go together")
    out = args.out.resolve()
    reports = [json.loads(p.read_text(encoding="utf-8")) for p in args.capture]
    report = reports[0]
    keys = ("xml_sha256", "candidates", "anchors", "budget", "panels")
    if any(r.get(k) != report.get(k) for r in reports for k in keys):
        parser.error("Capture inputs differ")
    rows = [row for r in reports for row in r["rows"]]
    scenario = dict(budget=min(args.budget, report["budget"]), seconds=args.seconds,
                    contacts=args.contacts, blind=args.blind, life_floor=args.life_floor, use_flask=args.use_flask)
    ranking = compare(rows, **scenario)
    if not ranking:
        parser.error("No feasible candidates in this scenario")
    best = ranking[0]
    row = rows[best["index"]]
    trace = evaluate(row, args.contacts, args.seconds, best["attacks_per_pop"], trace=True, use_flask=args.use_flask)
    result = dict(objective=None, diagnostic_only=True, scenario=scenario,
                  revert_one_slot=dependencies(rows, row), unlocks=unlocks(rows, ranking),
                  xml_sha256=report["xml_sha256"], ranking=ranking, winner=row, replay=trace)
    if args.export:
        target = args.export.resolve()
        saved = export(report, row, args.build.read_text(encoding="utf-8-sig"))
        with target.open("x", encoding="utf-8") as file:
            file.write(saved)
    with out.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
