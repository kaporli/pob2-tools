"""Dev run of the opt-in item properties (#352) through `ClientScorer` on the real client snapshots.

    python scripts/check_item_properties_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot itemprops.json \
        --socketables socketables.json --json FILE

The snapshots are written by `python -m pob2opt.catalog.item_properties --out` and `python -m pob2opt.catalog.socketables --out`.
Scores a level 90 Witch (Arc, level 20) wearing real client bases and mods: a body armour whose Strength requirement she does not meet
(refused), the same with the unique's "no attribute requirements" mod (scored), a body armour with a life stat per socket filled and one
or two runes, a corrupted body armour with a life stat per corrupted item worn, and an alternate-quality bow. Each row is compared with
the same item with the item properties switched off (the stat is then an unread unit). Writes the rows with the coverage change.
"""
import argparse
import json
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import item_properties as ip  # noqa: E402
from pob2opt.catalog import socketables  # noqa: E402
from pob2opt.combat import enemy_presets  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

BODY = "Metadata/Items/Armours/BodyArmours/FourBodyStr1"
BODY80 = "Metadata/Items/Armours/BodyArmours/FourBodyStr10"
HELMET = "Metadata/Items/Armours/Helmets/FourHelmetStr1"
BOW = "Metadata/Items/Weapons/TwoHandWeapons/Bows/FourBow4"


def top(sc, mod):
    return [hi for _, (lo, hi) in sc.gear[mod]["stats"]]


def mods(sc, *ids):
    return [{"mod_id": m, "values": top(sc, m)} for m in ids]


def summary(s):
    d = s.as_dict() if hasattr(s, "as_dict") else {}
    sv = s.survival or {}
    return {"status": s.status, "reasons": list(s.reasons), "life": sv.get("life"), "armour": sv.get("armour"),
            "resistances": [list(r) for r in sv.get("resistances", ())], "coverage": str(s.coverage), "rule": s.rule,
            "refused": [list(r)[:3] for r in s.refused if str(r[0]).startswith("item:")][:6], "digest": d.get("digest")}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--snapshot", type=Path, required=True)
    ap.add_argument("--socketables", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
    soc_snap = json.loads(args.socketables.read_text(encoding="utf-8"))
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH,
              "socketables": content_hash(soc_snap), "item_properties": content_hash(snap)}
    sc = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    by_name = {c["name"]: k for k, c in sc.gear.socketables.cores.items()}
    runes = [by_name["Iron Rune"]]
    props = sc.gear.itemprops

    def build(items):
        return cs.Build("Witch", 90, "ArcPlayer", 20, rewards=None, items=tuple(items))

    def item(slot, base, ids=(), cores=(), **extra):
        return {"slot": slot, "base_id": base, "mods": mods(sc, *ids), "soul_cores": list(cores), **extra}

    cases = {
        "no_items": [],
        "unmet_strength": [item("Body Armour", BODY80)],
        "unmet_strength_but_no_requirements": [item("Body Armour", BODY80, ["UniqueLocalNoAttributeRequirements1"])],
        "life_per_socket_none": [item("Body Armour", BODY, ["UniqueBaseLifePerSocketable1"])],
        "life_per_socket_one_rune": [item("Body Armour", BODY, ["UniqueBaseLifePerSocketable1"], runes)],
        "life_per_socket_two_runes": [item("Body Armour", BODY, ["UniqueBaseLifePerSocketable1"], runes * 2)],
        "life_per_corrupted_one": [item("Body Armour", BODY, ["VerisiumSacrificialGarbImplicitLifePerCorruptedItem1"], corrupted=True)],
        "life_per_corrupted_two": [item("Body Armour", BODY, ["VerisiumSacrificialGarbImplicitLifePerCorruptedItem1"], corrupted=True),
                                   item("Helmet", HELMET, corrupted=True)],
        "life_per_corrupted_none": [item("Body Armour", BODY, ["VerisiumSacrificialGarbImplicitLifePerCorruptedItem1"])],
        "life_while_no_corrupted": [item("Body Armour", BODY, ["IncreasedLifeWhileNoCorruptedItemsUnique__1"])],
    }
    rows = {}
    for name, items in cases.items():
        on = sc.score(build(items), enemy)
        sc.gear.itemprops = None
        try:
            off = sc.score(build(items), enemy)
        finally:
            sc.gear.itemprops = props
        rows[name] = {"with": summary(on), "without": summary(off)}
        print(name, on.status, (on.survival or {}).get("life"), "vs", (off.survival or {}).get("life"), "coverage", float(on.coverage), "vs",
              float(off.coverage), on.reasons[:1])
    maxima = sc.replay.item_quality
    bow = item("Weapon 1", BOW, ["HarvestAlternateWeaponQualityLocalCriticalStrikeChance__", "HarvestAlternateWeaponQualityLocalIncreasedAttackSpeed"], quality=20)
    from pob2opt.catalog import item_quality
    from pob2opt.catalog.gear import item_modifiers
    out = item_modifiers([bow], sc.gear, sc.weapons)
    rows["alternate_quality_bow"] = {"local_block": {k: v for k, v in out["local"]["Weapon 1"].items() if k != "sources"},
                                     "refusals": [[r["stat"], r["reason"]] for r in out["refusals"]],
                                     "limit": list(item_quality.limit(bow, {w["base_id"] for w in sc.weapons}, maxima, sc.gear))}
    print("alternate_quality_bow", rows["alternate_quality_bow"]["local_block"], rows["alternate_quality_bow"]["limit"])
    if args.json:
        args.json.write_text(json.dumps({"build": {"class": "Witch", "level": 90, "skill": "ArcPlayer", "enemy_level": 82},
                                          "pins": dict(sc.pins), "rows": rows}, indent=1, sort_keys=True) + "\n",
                             encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
