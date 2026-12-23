"""Which costs change when a support's cost multiplier is applied as the client does (#353).

    python scripts/check_cost_rule.py --install <PoE2 Steam dir> --tools <client tools> --json FILE

Three rules of `combat.action_timing.cost`: "replay" (the default: cost of a use and per minute both rounded down), "client" (the executable:
a use truncated, per minute rounded half away) and "half-away" (both rounded half away). The sweep takes every skill level with
a cost and every cost multiplier a support of catalog v4 has, one support at a time. The recorded rows are the skill, level and supports of
the committed evidence files that name a support."""
import argparse
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

from pob2opt.catalog import skill_costs, typed_v3
from pob2opt.combat.action_timing import cost
from pob2opt.combat.catalog_replay import _index
from pob2opt.domain.identity import content_hash

ROOT = Path(__file__).resolve().parents[1]
RECORDED = ("docs/evidence/P07/pob-scenarios-2e216b1/pob_hits.json", "docs/evidence/P09-SUP/pob_support_conditions.json",
            "docs/evidence/P09-REF/reference.json")


def recorded(path):
    """[(name, skill, level, [support, ...])] of the rows of an evidence file that name a support; names as the file has them."""
    out = []

    def walk(node, name):
        if isinstance(node, dict):
            if node.get("supports") and "skill" in node:
                skill = node["skill"]
                skill, level = skill if isinstance(skill, list) else (skill, node.get("skill_level", 1))
                out.append((node.get("name", name), skill, level, [s[0] if isinstance(s, list) else s for s in node["supports"]]))
            for key, value in node.items():
                walk(value, key)
        elif isinstance(node, list):
            for value in node:
                walk(value, name)
    walk(json.loads((ROOT / path).read_text(encoding="utf-8")), "")
    return out


def names(tables):
    """{display name: effect id} of the gems."""
    out = {}
    items, gems, effects = tables["BaseItemTypes"], tables["SkillGems"], tables["GemEffects"]
    for gem in gems:
        for ref in gem["GemEffects"]:
            effect = effects[ref]["GrantedEffect"]
            out.setdefault(items[gem["BaseItemType"]]["Name"], tables["GrantedEffects"][effect]["Id"])
    return out


def main(argv=None):
    from pob2opt.chayula.client import read_files

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    snap = skill_costs.capture(args.install, args.tools)
    costs = {k: v for k, v in _index(snap, content_hash(snap), allow_rate=True).items() if not isinstance(v, str)}
    pct = {(s["effect_id"], s["level"]): s["cost_pct"] for s in typed_v3.capture(args.install, args.tools, "v4")["supports"] if s.get("cost_pct")}
    tables = read_files(args.install, args.tools, (), (("BaseItemTypes", ("Name",)), ("SkillGems", ("BaseItemType", "GemEffects")),
                                                        ("GemEffects", ("GrantedEffect",)), ("GrantedEffects", ("Id",))))[3]["tables"]
    ids = names(tables)
    rules = ("client", "half-away")
    sweep = {r: Counter() for r in rules}
    pairs = Counter()
    for c in costs.values():
        for p in sorted(set(pct.values())):
            base = cost(c.amount, c.rate_per_minute, 1, p, "replay")
            for k, value in enumerate((c.amount, c.rate_per_minute)):
                if not value:
                    continue
                pairs[("use", "minute")[k]] += 1
                for r in rules:
                    sweep[r][("use", "minute")[k]] += cost(c.amount, c.rate_per_minute, 1, p, r)[k] != base[k]
    rows = []
    for path in RECORDED:
        for name, skill, level, supports in recorded(path):
            eff, sup = ids.get(skill, skill), [ids.get(s, s) for s in supports]
            c = costs.get((eff, level))
            total = Fraction(100)
            for s in sup:
                total = total * pct.get((s, 1), 100) / 100
            row = {"file": path, "row": name, "skill": eff, "level": level, "supports": sup, "cost_percent": str(total)}
            if c is None:
                row["status"] = "no cost row"
            else:
                got = {r: cost(c.amount, c.rate_per_minute, 1, total, r) for r in ("replay", *rules)}
                row.update(base=[c.amount, c.rate_per_minute], **{r: list(v) for r, v in got.items()},
                           status=", ".join(r + " moves" for r in rules if got[r] != got["replay"]) or "no change")
            rows.append(row)
    doc = {"steam_build": snap["sources"]["steam_build"], "cost_multipliers": sorted(set(pct.values())),
           "sweep": {"combinations": dict(pairs), **{r: dict(v) for r, v in sweep.items()}}, "recorded": rows}
    if args.json:
        args.json.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(doc["sweep"]), dict(Counter(r["status"] for r in rows)))


if __name__ == "__main__":
    main()
