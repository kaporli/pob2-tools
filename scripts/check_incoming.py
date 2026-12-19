"""Parity of combat/incoming.py against PoB 0.26.0 (2e216b1) defence outputs. Needs the client constants (--install, --tools, --constants-hash).

    check_incoming.py --raw runs/defence-excerpt/pob_def_raw.json --pob-src runs/p12-dev/src \
        [--custom runs/defence-excerpt/pob_def_custom.json]

For each scenario, PoB's own Life (LifeUnreserved), EnergyShield, Armour, Evasion and capped resistances are the
inputs, and the enemy hit is PoB's default one for its config (ConfigOptions.lua 2063-2068, 2146-2151: level
damage table * 1.5 * DPS multiplier, chaos / 2.5, accuracy table, 5% crit, +30% crit damage, 700 ms, boss
penetration 3). Compared: PhysicalDamageReduction, EvadeChance, TotalEHP, NumberOfDamagingHits, NumberOfMitigatedDamagingHits, TotalNumberOfHits, EHPSurvivalTime,
EnemyCritEffect and the five MaximumHitTaken.
--custom rows (Witch level 1 with custom modifiers) use Life, and an enemy level equal to the character level for
None or max(level, 82) for Pinnacle (ConfigOptions.lua 2056-2062, 2128-2134). Integers and EvadeChance must be equal. The other fields are floats: relative difference at most 1e-9
(PoB prints 14 significant digits). Any mismatch or unsupported config fails the run.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from pob2opt.catalog import client_constants
from pob2opt.combat import incoming as inc
from pob2opt.combat.incoming import TYPES, Defences, Hit, pob_round

REL_TOL = 1e-9
MULT = {"None": 1 / 4.40, "Pinnacle": 8 / 4.40}  # Data.lua normalEnemyDPSMult, pinnacleBossDPSMult
PEN = {"None": 0, "Pinnacle": 3}  # pinnacleBossPen = 15 / 5
ELEMENTS = ("lightning", "cold", "fire")


def table(src: Path, name: str) -> list[float]:
    text = (src / "Data" / "Misc.lua").read_text(encoding="utf-8")
    match = re.search(rf"^data\.{name} = \{{(.*?)\}}", text, re.M)
    if not match:
        raise SystemExit(f"{name} not found in Misc.lua")
    return [float(x) for x in match.group(1).replace(",", " ").split()]


def inputs(name: str, out: dict, boss: str, level: int, life: int, damage_table: list[float], accuracy_table: list[float], crit_bonus: int) -> tuple[Defences, Hit]:
    if boss not in MULT:
        raise SystemExit(f"{name}: unsupported enemy boss setting {boss!r}")
    base = pob_round(damage_table[level - 1] * 1.5 * MULT[boss])
    damage = tuple((t, base) for t in TYPES if t != "chaos") + (("chaos", pob_round(base / 2.5)),)
    resist = tuple((t, int(out[t.capitalize() + "Resist"])) for t in ("fire", "cold", "lightning", "chaos"))
    defences = Defences(life, int(out["EnergyShield"]), int(out["Armour"]), int(out["Evasion"]), resist)
    hit = Hit(damage, int(accuracy_table[level - 1]), 5, crit_bonus, tuple((t, PEN[boss]) for t in ELEMENTS), 0, 1 / 0.7)
    return defences, hit


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, required=True)
    ap.add_argument("--custom", type=Path)
    ap.add_argument("--pob-src", type=Path, required=True)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--constants-hash", required=True)
    args = ap.parse_args()
    rules = client_constants.load(*client_constants.capture_pinned(args.install.resolve(), args.tools.resolve(), args.constants_hash))
    results = json.loads(args.raw.read_text(encoding="utf-8"))["results"]
    damage_table = table(args.pob_src, "monsterDamageTable")
    accuracy_table = table(args.pob_src, "monsterAccuracyTable")
    counts: dict[str, list[int]] = {}
    bad = []

    def check(field: str, name: str, got: float, want: float, exact: bool) -> None:
        total, ok = counts.setdefault(field, [0, 0])
        counts[field][0] += 1
        if got == want if exact else abs(got - want) <= REL_TOL * abs(want):
            counts[field][1] += 1
        else:
            bad.append(f"{name} {field}: got {got!r} PoB {want!r}")

    cases = [(r["name"], r["out"], r["enemy"]["is_boss"], r["enemy"]["level"], int(r["out"]["LifeUnreserved"])) for r in results]
    if args.custom:
        for row in json.loads(args.custom.read_text(encoding="utf-8"))["rows"]:
            boss = row["enemy"]
            level = row["level"] if boss == "None" else max(row["level"], 82)
            cases.append((row["name"], row, boss, level, int(row["Life"])))
    for name, out, boss, level, life in cases:
        defences, hit = inputs(name, out, boss, level, life, damage_table, accuracy_table, rules.monster_crit_bonus)
        incoming = inc.taken_per_hit(defences, hit, rules=rules)
        check("PhysicalDamageReduction", name, incoming.physical_reduction, out["PhysicalDamageReduction"], False)
        check("EvadeChance", name, incoming.evade_chance, out["EvadeChance"], True)
        check("TotalEHP", name, inc.survival(defences, hit, 1, rules=rules).ehp, out["TotalEHP"], False)
        result = inc.survival(defences, hit, 1, rules=rules)
        check("NumberOfDamagingHits", name, result.hits, out["NumberOfDamagingHits"], False)
        check("NumberOfMitigatedDamagingHits", name, result.hits, out["NumberOfMitigatedDamagingHits"], False)
        check("TotalNumberOfHits", name, result.total_hits, out["TotalNumberOfHits"], False)
        check("EHPSurvivalTime", name, result.time_to_death, out["EHPSurvivalTime"], False)
        check("EnemyCritEffect", name, incoming.crit_effect, out["EnemyCritEffect"], False)
        for kind in TYPES:
            pen = dict(hit.penetration).get(kind, 0)
            check(f"{kind.capitalize()}MaximumHitTaken", name, inc.max_hit(defences, kind, pen, rules=rules), out[f"{kind.capitalize()}MaximumHitTaken"], True)
    print(f"{'field':26} compared matched")
    for field, (total, ok) in counts.items():
        print(f"{field:26} {total:8} {ok:7}")
    for line in bad:
        print("MISMATCH", line)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
