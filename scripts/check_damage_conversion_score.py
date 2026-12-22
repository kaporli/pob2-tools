"""Dev run of the opt-in conversion and penetration model (#376) on the live client.

    python scripts/check_damage_conversion_score.py --install <PoE2 Steam dir> --tools <client tools> --json FILE

Scores a Witch (level 90, Arc 20: lightning damage) against a level 82 enemy with 40% elemental and 10% chaos resistance: bare, with one passive node for each kind of stat the model reads (the
first node of the tree whose stats are all of that kind), and with each admitted support that fits the skill. A stat with a condition
is scored with and without the condition declared. Prints and records the dps and its share of the bare one.
"""
import argparse
import json
import re
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-optimizer"))
from pob2opt.catalog import damage_conversion as dc  # noqa: E402
from pob2opt.combat import enemy_presets  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

README = Path(__file__).resolve().parents[1] / "docs/evidence/P07/score-2e216b1/README.md"
SKILL = ("ArcPlayer", 20)
RESISTANCES = (("fire", 40), ("cold", 40), ("lightning", 40), ("chaos", 10))


def pins():
    found = {k.replace("-", "_"): v for k, v in re.findall(r"--([a-z-]+)-hash ([0-9a-f]{64})", README.read_text(encoding="utf-8"))}
    return {k: found[k] for k in cs.PIN_KEYS}


def nodes_by_kind(passives):
    """{(role, conditions): (graph id, stats)}: the first node, by id, that holds vocabulary stats of one kind only."""
    out = {}
    for g, node in sorted(((g, n) for g, n in passives.items() if isinstance(n, dict) and n.get("stats")), key=lambda kv: int(kv[0])):
        stats = [tuple(s[:2]) for s in node["stats"]]
        leaves = [leaf for s, _ in stats for leaf in dc.VOCAB.get(s, ())]
        if leaves and all(s in dc.VOCAB for s, _ in stats) and not any(x.tags or x.weapon or x.hand or x.weapon_skill for x in leaves):
            out.setdefault((leaves[0].role, leaves[0].dests, leaves[0].requires), (int(g), stats))
    return out


def row(score):
    d = score.as_dict()
    return {"status": d["status"], "dps": d.get("dps"), "rule": d.get("rule"), "reasons": list(d.get("reasons") or ())[:3]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    snapshot = dc.capture(install, tools)
    hashes = {**pins(), "damage_conversion": content_hash(snapshot)}
    rows = run(cs.from_client(install, tools, hashes), [(r["effect_id"], 1) for r in snapshot["supports"]])
    out = {"damage_conversion": hashes["damage_conversion"], "skills": len(snapshot["skills"]),
           "supports": sorted({r["effect_id"] for r in snapshot["supports"]}), "rows": rows}
    if args.json:
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    return 0


def run(sc, supports):
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82, RESISTANCES), {"fire": 1}, F(1, 2), crit_chance=5, hit_rate=1)

    def score(**kw):
        return row(sc.score(cs.Build("Witch", 90, *SKILL, enemy_level=82, **kw), enemy))
    rows = {"bare": score()}
    bare = F(rows["bare"]["dps"])
    for (role, dests, requires), (g, stats) in sorted(nodes_by_kind(sc.passives).items(), key=str):
        name = f"node {g}: {stats}"
        rows[name] = score(nodes=(g,))
        if requires:
            rows[name + f" with {requires}"] = score(nodes=(g,), conditions=frozenset(requires))
    for key in supports:
        rows[f"support {key[0]}"] = score(supports=(key,))
    for name, r in rows.items():
        r["of_bare"] = round(float(F(r["dps"]) / bare), 4) if r["dps"] is not None else None
        print(name[:170], "|", r["status"], r["of_bare"], r["reasons"][:1])
    return rows


if __name__ == "__main__":
    sys.exit(main())
