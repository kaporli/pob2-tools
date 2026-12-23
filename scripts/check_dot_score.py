"""Dev run of the damage over time rules (#315, `ClientScorer.score_dot`) on the real client.

    python scripts/check_dot_score.py --install <PoE2 Steam dir> --tools <client tools> --ailments HASH --dot-rules HASH --json FILE

Scores a few builds and writes each part, the stats that counted and the refusals. `python -m pob2opt.catalog.ailments` and
`python -m pob2opt.catalog.dot_rules` print the hashes. A refusal is a result: the hit model still refuses a skill that has no hit.
"""
import argparse
import json
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.combat import dot_rules as dr, enemy_presets  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

NODES = (1073, 2887, 3834, 5579, 8554, 9324)  # ignite magnitude and duration, ailment chance, poison magnitude, fire damage
IGNITE = (("SupportIgnitePlayer", 1), ("SupportIgniteDurationPlayer", 1), ("SupportDeadlyIgnitesPlayer", 1))
AXE = "Metadata/Items/Weapons/OneHandWeapons/OneHandAxes/FourOneHandAxe1"
WAND = "Metadata/Items/Weapons/OneHandWeapons/Wands/FourWand1"
LOCAL = "local_chance_to_bleed_on_hit_%"
CRIMSON_ASSAULT = 9085  # the keystone's passive graph id
# Rows of each kind of limit: with a worn weapon's class, with an attribute, with a declared count.
LIMITED = (("one_handed_attack_ailment_chance_+%", 10), ("bleed_duration_per_12_intelligence_+%", 1), ("poison_duration_+%_per_power_charge", 5),
           ("base_chance_to_poison_on_hit_%", 20))
CASES = {
    "fireball": ("FireballPlayer", (), {}),
    "fireball_ignite_supports": ("FireballPlayer", IGNITE, {}),
    "fireball_swift_affliction_with_contagion": ("FireballPlayer", (("SupportSwiftAfflictionPlayer", 1),),
                                                 {"dot_skills": (("ContagionPlayer", 20),)}),
    "essence_drain": ("EssenceDrainPlayer", (), {"dot_skills": (("EssenceDrainPlayer", 20, 2),)}),
    "essence_drain_swift_affliction": ("EssenceDrainPlayer", (("SupportSwiftAfflictionPlayer", 1),), {"dot_skills": (("EssenceDrainPlayer", 20, 2),)}),
    "essence_drain_withering_touch": ("EssenceDrainPlayer", (("SupportWitheringTouchPlayer", 1),), {"dot_skills": (("EssenceDrainPlayer", 20, 2),)}),
    "soulrend_decay": ("SoulrendPlayer", (), {"dot_skills": (("SoulrendPlayer", 20, 2), ("ContagionPlayer", 20))}),
    "flame_wall": ("FlameWallPlayer", (), {}),
    "incinerate": ("IncineratePlayer", (), {}),
    "contagion_alone": ("ContagionPlayer", (), {}),
    "soul_extraction_alone": ("SoulExtractionPlayer", (), {}),
}


def axe(sc, slot="Weapon 1"):
    """A worn axe with the first client mod that holds only the local bleeding chance."""
    mod = min(k for k, e in sc.gear.items() if [x for x, _ in e["stats"]] == [LOCAL])
    return {"slot": slot, "base_id": AXE, "quality": 0, "mods": [{"mod_id": mod, "values": [sc.gear[mod]["stats"][0][1][1]]}]}


def wand():
    """A wand with 10 percent more spell damage, which the client multiplies into damage over time that takes spell modifiers."""
    return {"slot": "Weapon 1", "base_id": WAND, "quality": 0, "mods": [{"mod_id": "MoreSpellDamageAndManaOnWeapon1", "values": [10, 20]}]}


def run(sc):
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)},
                       F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    out = {}
    cases = {k: (cs.Build("Witch", 90, skill, 20, nodes=NODES, rewards=None, supports=supports), scenario)
             for k, (skill, supports, scenario) in CASES.items()}
    limited = {"stats": tuple(("declared", s, v) for s, v in LIMITED), "counts": {"Power Charge": 3}}
    cases["axe_attack"] = cs.Build("Witch", 90, "Melee1HAxePlayer", 20, items=(axe(sc),), rewards=None), limited
    cases["axe_attack_crimson_assault"] = cs.replace(cases["axe_attack"][0], nodes=(CRIMSON_ASSAULT,)), limited
    first, second = axe(sc), axe(sc, "Weapon 2")
    for name, items in {"both": (first, second), "first": (first, {**second, "mods": []}), "second": ({**first, "mods": []}, second)}.items():
        cases["axes_alternate_bleed_on_" + name] = cs.replace(cases["axe_attack"][0], items=items, hands=("Weapon 1", "Weapon 2")), {}
    cases["axe_attack_no_limits"] = cases["axe_attack"][0], {}
    cases["essence_drain_wand"] = cs.replace(cases["essence_drain"][0], items=(wand(),)), CASES["essence_drain"][2]
    for name, (build, scenario) in cases.items():
        plain = sc.score(cs.replace(build, supports=()), enemy)
        got = sc.score_dot(build, enemy, dr.Scenario(enemy_level=82, **scenario))
        d = got.as_dict()
        out[name] = {k: d[k] for k in ("status", "reasons", "dps", "hit_dps", "ailment_dps", "dot_dps", "decay_dps", "supports", "consumed",
                                       "skipped", "coverage_before", "coverage", "rule", "digest")}
        out[name].update(hit_only_digest=plain.digest, withered=d["withered"], dots=d["dots"], ailments={
            k: {x: v[x] for x in ("chance_per_hit", "duration_s", "max_stacks", "active", "dps") if x in v} for k, v in (d["ailments"] or {}).items()})
        if got.status == "scored":
            print(name, *(f"{k}={float(getattr(got, k)):.1f}" for k in ("dps", "hit_dps", "ailment_dps", "dot_dps", "decay_dps")),
                  f"coverage={float(got.coverage_before):.3f}->{float(got.coverage):.3f}", [c[1] for c in got.consumed])
        else:
            print(name, got.status, got.reasons)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--ailments", required=True)
    ap.add_argument("--dot-rules", required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH,
              "ailments": args.ailments, "dot_rules": args.dot_rules}
    del hashes["item_quality"]
    sc = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes, supports="v4", passives="v4", round3=True)
    out = {"pins": dict(sc.pins), "rows": run(sc)}
    if args.json:
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
