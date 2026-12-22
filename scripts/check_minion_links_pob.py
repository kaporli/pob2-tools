"""Dev-only PoB 0.26.0 oracle for the skill to variety link (#356). PoB names the minion of 33 skills (`minionList`, a table the PoB
export script writes from its own skill list). Each PoB minion is matched to the client's player summoned varieties on numbers
(life, damage, attack time, damage spread, attack speed flag, name); the candidates are written with the client rule for the skill.
Where the client resolves a skill, the resolved variety must be among the PoB candidates. PoB is the oracle only.

PoB runs headless (`pob2mcp.engine.Pob2Engine` on a PoB checkout, never the MCP server) through scripts/pob_minion_names.lua.

  python scripts/check_minion_links_pob.py --pob2-mcp ~/PycharmProjects/pob2-mcp --pob-root runs/p12-dev \
      --out docs/evidence/MINIONS/varieties.json
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pob2-optimizer"))

from pob2opt.catalog import minion_links  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

RUNNER = ROOT / "scripts" / "pob_minion_names.lua"
SNAPSHOT = ROOT / "docs" / "evidence" / "MINIONS" / "snapshot.json"
LINKS = ROOT / "docs" / "evidence" / "MINIONS" / "links.json"
SCHEMA = "check_minion_links_pob/1"


def run_pob(pob2_mcp, pob_root):
    sys.path.insert(0, str(Path(pob2_mcp).expanduser()))
    from pob2mcp.engine import Pob2Engine
    engine = Pob2Engine(str(Path(pob_root).resolve()))
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp, "names.json")
        engine.eval_lua(f'NAMES_OUT="{dst.as_posix()}" dofile("{RUNNER.resolve().as_posix()}")')
        return json.loads(dst.read_text(encoding="utf-8"))


def candidates(pob, snapshot):
    """Player summoned varieties whose numbers equal a PoB minion's."""
    types = {t["row"]: t for t in snapshot["monster_types"]}
    out = []
    for v in snapshot["varieties"]:
        t = types[v["type"]]
        if (v["name"] == pob["name"] and v["life_multiplier"] == round(pob["life"] * 100) and v["damage_multiplier"] == round(pob["damage"] * 100)
                and v["attack_speed"] == round(pob["attackTime"] * 1000) and t["damage_spread"] == round(pob.get("damageSpread", 0) * 100)
                and bool(t["ignores_attack_speed"]) == bool(pob.get("baseDamageIgnoresAttackSpeed", False))):
            out.append(v["id"])
    return out


def build(names, snapshot, links):
    rows = []
    for skill, minions in sorted(names["skills"].items()):
        cands = {m: candidates(names["minions"][m], snapshot) for m in minions}
        rule = links.rule_of(skill) if skill in links.skills else None
        row = {"skill": skill, "pob_minions": minions, "pob_names": {m: names["minions"][m]["name"] for m in minions},
               "candidates": cands, "client_rule": rule, "in_links": skill in links.skills}
        if rule in ("variety_hash", "display_type", "art_variation"):
            v = links.resolve(skill).variety
            row["client_variety"] = v
            row["agrees"] = any(v in c for c in cands.values())
        rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pob2-mcp", required=True)
    ap.add_argument("--pob-root", required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    args.out = args.out.resolve()
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    ls = json.loads(LINKS.read_text(encoding="utf-8"))
    links = minion_links.load(ls, content_hash(ls))
    rows = build(run_pob(args.pob2_mcp, args.pob_root), snapshot, links)
    result = {"schema": SCHEMA, "snapshot": content_hash(snapshot), "links": content_hash(ls), "rows": rows}
    args.out.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    resolved = [r for r in rows if "agrees" in r]
    print(f"{len(rows)} PoB named skills, {len(resolved)} resolved by the client, "
          f"{sum(r['agrees'] for r in resolved)} agree, {sum(1 for r in rows if len(r['candidates']) and all(r['candidates'].values()))} with candidates")


if __name__ == "__main__":
    main()
