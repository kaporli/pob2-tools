"""Which additional effects of gems the /2 snapshots (gem_links2) make replayable by the whole-build score (#313).

    python scripts/check_additional_effect_replay.py --install <PoE2 Steam dir> --tools <client tools> [--json FILE]

Captures catalog.skill_costs/2, skill_timing/2, action_profiles/2, typed_damage/4 and skill_conversions/3, pins each to its own
hash, builds the scorer with `from_client(links2=True)` and scores every additional effect that a node, item or base item grants
(at the level `combat.granted` resolves for a level 80 character; item grants at stated level 20) as a one-skill build of a Monk,
bare-handed and with one weapon of each class. Prints the digests, the status of each effect and a count per refusal reason.
"""
import argparse
import json
from collections import Counter
from fractions import Fraction as F
from pathlib import Path

from pob2opt.catalog import action_profiles, granted_skills, skill_conversions, skill_costs, skill_timing, typed_v3
from pob2opt.combat import enemy_presets, granted
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs

# Hashes of the pinned /1 and /3 snapshots this check does not replace (docs/evidence/P07/coverage-gap-cfbc04d/README.md).
PINS = {"passives": "ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a",
        "gear": "188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8",
        "constants": "6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b",
        "class_base": "01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf",
        "armour": "1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b",
        "monsters": "896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723"}
CLASSES = ("Dagger", "Bow", "One Hand Mace", "Quarterstaff", "One Hand Sword")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json")
    args = ap.parse_args(argv)
    inst, tools = args.install.resolve(), args.tools.resolve()
    snaps = {"cost": skill_costs.capture2(inst, tools), "timing": skill_timing.capture2(inst, tools),
             "profile": action_profiles.capture2(inst, tools), "damage": typed_v3.capture(inst, tools, links2=True),
             "conversions": skill_conversions.capture(inst, tools, links2=True)}
    hashes = {k: content_hash(v) for k, v in snaps.items()}
    for k, v in snaps.items():
        print(f"{v['schema']:34} {hashes[k]}")
    scorer = cs.from_client(inst, tools, {**PINS, **hashes}, links2=True)
    snap = granted_skills.capture(inst, tools)
    preset = enemy_presets.natural(scorer.monsters, scorer.rules, 80)
    enemy = cs.profile(preset, {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)}, F(1, 2), crit_chance=5,
                       hit_rate=1 / 0.7, window_s=10.0)
    bases = {}
    for key, w in scorer.replay._weapons.items():
        bases.setdefault(w["class_id"], key[0])
    seen, rows = set(), []
    for g in snap["grants"]:
        kw = {"source_level": 20} if g["kind"] in ("mod", "display_mod") else {}
        for x in granted.resolve(snap, g["source"], 80, **kw):
            if x.role != "additional" or x.effect_id in seen or snap["effects"][x.effect_id]["support"]:
                continue
            seen.add(x.effect_id)
            types = snap["effects"][x.effect_id]["types"]
            row = {"effect_id": x.effect_id, "level": x.level, "source": x.source, "hit_tag": "Hit" in types, "status": None,
                   "reason": None, "weapon_class": None}
            for cls in (None, *(c for c in CLASSES if c in bases)):
                items = () if cls is None else ({"slot": "Weapon 1", "base_id": bases[cls], "mods": []},)
                s = scorer.score(cs.Build("Monk", 80, x.effect_id, x.level, items=items, rewards=None), enemy)
                row["status"], row["reason"] = s.status, (s.reasons[0] if s.reasons else None)
                if s.status == "scored":
                    row["weapon_class"] = cls
                    break
            rows.append(row)
    count = Counter((r["status"], (r["reason"] or "")[:70]) for r in rows)
    for (status, why), n in sorted(count.items(), key=lambda kv: -kv[1]):
        print(f"{n:3} {status:8} {why}")
    print(f"{len(rows)} additional effects granted; {sum(r['status'] == 'scored' for r in rows)} scored; "
          f"{sum(r['hit_tag'] for r in rows)} with the Hit type")
    if args.json:
        Path(args.json).write_text(json.dumps({"digests": hashes, "rows": rows}, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
