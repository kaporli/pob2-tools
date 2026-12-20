"""Coverage of the socketed core stats in the gear path (#321): for every (core, item class) the stats of the matching rows (Bonded
included) are run through `item_modifiers`; each stat line is a row, a weapon or armour local value, or a refusal with its reason.
Usage: python scripts/socketables_coverage.py full.json [--out coverage.json]  (PYTHONPATH `pob2-optimizer`)."""
import collections
import json
import sys

from pob2opt.catalog import socketables
from pob2opt.catalog.gear import GearIndex, item_modifiers
from pob2opt.domain.identity import content_hash


def run(body):
    soc = socketables.load(body, content_hash(body))
    idx = GearIndex({})
    idx.derived = {}
    idx.socketables = soc
    base_of = {}
    for base, cls in body["bases"].items():
        base_of.setdefault(cls, base)
    slot_of = {"weapon": "Weapon 1", "caster": "Weapon 1", "other": "Weapon 1", "jewellery": "Ring 1"}
    totals = collections.Counter()
    reasons = collections.Counter()
    classes = collections.Counter()
    for cls, base in sorted(base_of.items()):
        group = body["classes"][cls]["group"]
        armour_slot = {"Body Armour": "Body Armour", "Helmet": "Helmet", "Gloves": "Gloves", "Boots": "Boots"}.get(cls)
        slot = armour_slot or ("Weapon 2" if group == "armour" else "Amulet" if cls == "Amulet" else "Belt" if cls == "Belt"
                               else slot_of[group])
        weapons = [{"base_id": base}] if group == "weapon" else []
        for core in sorted(body["cores"]):
            if not soc.rows_for(core, cls):
                continue
            item = {"slot": slot, "base_id": base, "mods": [], "soul_cores": [core]}
            out = item_modifiers([item], idx, weapons, bonded=True)
            classes[cls] += 1
            lines = sum(len(r["stats"]) + len(r["bonded"]) for r in soc.rows_for(core, cls))
            refused = len(out["refusals"])
            totals["lines"] += lines
            totals["refused"] += refused
            totals["applied"] += lines - refused
            for r in out["refusals"]:
                reasons[r["reason"]] += 1
    return {"pairs": dict(sorted(classes.items())), "stat_lines": dict(totals), "refusal_reasons": dict(reasons.most_common())}


if __name__ == "__main__":
    result = run(json.load(open(sys.argv[1], encoding="utf-8")))
    text = json.dumps(result, indent=1) + "\n"
    if "--out" in sys.argv:
        with open(sys.argv[sys.argv.index("--out") + 1], "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    print(json.dumps(result["stat_lines"]), "pairs", sum(result["pairs"].values()))
    for k, v in list(result["refusal_reasons"].items())[:8]:
        print(v, k[:90])
