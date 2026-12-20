"""The retired v1/v2 support stat table against the client stat text (#292).

For each of the 26 stats of `support_stat_table.STATS` (and the 3 `NEUTRAL` ones): the stat id, the English description text
of the gem description files, the row the lexicon and the id grammar give (`hit_supports.stat_class`), and whether it equals the
table row. Same: the table's kind, damage types and required skill tags equal the client row's. The table is a test reference
only; the engine reads the client text.

    PYTHONPATH="pob2-optimizer;scripts" python scripts/check_support_table.py --install <game> --tools <tools>
"""
import argparse
import json
from pathlib import Path

import support_stat_table as table
from pob2opt.catalog import client_stats, hit_supports, stat_text
from pob2opt.chayula.client import read_tables
from pob2opt.domain.identity import content_hash


def wording(client, stat):
    entry = client["text"].get(stat)
    if not entry:
        return None
    shown = [v for v in entry["variants"] if v["conds"] and stat_text.admits(v["conds"][0], 1)]
    return stat_text.clean(shown[0]["text"]) if shown else None


def compare(client, effects=None):
    """[{"stat", "text", "client", "table", "same", "note"}] in table order, then the neutral stats. effects: {stat id: the id of
    a support effect that carries it}, for the words of the stat id that are the support's name."""
    out = []
    effects = effects or {}
    for stat, (kind, types, tags) in table.STATS.items():
        c = hit_supports.stat_class(stat, client, effects.get(stat))
        want = {"kind": kind, "types": tuple(sorted(types)) if types else None, "tags": tuple(sorted(tags))}
        row = {"stat": stat, "text": wording(client, stat), "table": want}
        if c["status"] != "modeled":
            row.update(client={"status": c["status"], "reason": c.get("reason", "")}, same=False,
                       note=c.get("reason", c["status"]))
        else:
            got = {"kind": c["kind"], "types": c["types"], "tags": tuple(sorted(c["tags"]))}
            row.update(client={"status": "modeled", **got, "text": c["text"]}, same=got == want, note="")
            if got != want:
                row["note"] = "; ".join(f"{k}: table {want[k]} client {got[k]}" for k in want if want[k] != got[k])
        out.append(row)
    for stat in sorted(table.NEUTRAL):
        c = hit_supports.stat_class(stat, client, effects.get(stat))
        out.append({"stat": stat, "text": wording(client, stat), "table": {"status": "neutral"},
                    "client": {"status": c["status"], "reason": c.get("reason", ""), "name": c.get("name")},
                    "same": c["status"] == "neutral", "note": "" if c["status"] == "neutral" else c.get("reason", "")})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    client = client_stats.load_support(client_stats.capture(install, tools), client_stats.capture_support(install, tools))
    _, _, _, raw = read_tables(install, tools, typed3=True)
    effects = {}
    for eid, v in hit_supports.survey_v3(raw["tables"], client).items():
        for stat in v["classes"]:
            effects.setdefault(stat, eid)
    rows = compare(client, effects)
    for r in rows:
        print(("same   " if r["same"] else "differs"), r["stat"], "|", r["text"], "|", r["note"])
    damage = [r for r in rows if r["stat"] in table.STATS]
    print(f"{sum(r['same'] for r in damage)} of {len(damage)} table stats equal the client row; "
          f"{sum(r['same'] for r in rows if r['stat'] in table.NEUTRAL)} of {len(table.NEUTRAL)} neutral stats are neutral")
    print("comparison digest", content_hash(json.loads(json.dumps(rows, default=list))))
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1, default=list), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
