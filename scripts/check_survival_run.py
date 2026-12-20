"""Oracle check of combat/survival_run.py against PoB 0.26.0 (2e216b1) defence rows. Development only, never shipped.

For each saved PoB defence row (same inputs as check_incoming.py), one identical enemy hit repeats once a second with no
recovery. The number of hits the timeline takes to kill the build must equal PoB's hits to die:
ceil(NumberOfMitigatedDamagingHits) (every hit lands), and ceil(TotalNumberOfHits) where the build has no evade chance.
The saved inputs and PoB values are written to --out so tests replay them without PoB.

    check_survival_run.py --raw R.json --custom C.json --pob-src <PoB checkout>/src --install $game --tools $tools \
        --constants-hash H [--out FILE]
"""
import argparse
import json
import math
import sys
from pathlib import Path

from check_incoming import inputs, table

from pob2opt.catalog import client_constants
from pob2opt.combat import incoming as inc
from pob2opt.combat import survival_run as sr

CAP = 20_000  # hits per row; a row needing more is skipped and counted
EPS = 1e-9


def hits_to_die(defences, hit, rules, count=CAP):
    wl = sr.Workload((sr.EnemyHit(0, hit, count=count, interval_us=1_000_000),))
    r = sr.evaluate(sr.Scenario(defences, rules, wl), None, {}, {}, count * 1_000_000, True, "")
    return None if r["died_at_us"] is None else r["died_at_us"] // 1_000_000 + 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, required=True)
    ap.add_argument("--custom", type=Path)
    ap.add_argument("--pob-src", type=Path, required=True)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--constants-hash", required=True)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    rules = client_constants.load(*client_constants.capture_pinned(args.install.resolve(), args.tools.resolve(), args.constants_hash))
    dmg, acc = table(args.pob_src, "monsterDamageTable"), table(args.pob_src, "monsterAccuracyTable")
    cases = [(r["name"], r["out"], r["enemy"]["is_boss"], r["enemy"]["level"], int(r["out"]["LifeUnreserved"]))
             for r in json.loads(args.raw.read_text(encoding="utf-8"))["results"]]
    if args.custom:
        for row in json.loads(args.custom.read_text(encoding="utf-8"))["rows"]:
            boss = row["enemy"]
            cases.append((row["name"], row, boss, row["level"] if boss == "None" else max(row["level"], 82), int(row["Life"])))
    saved, bad, approx, skipped, total_checked = [], [], [], 0, 0
    for name, out, boss, level, life in cases:
        d, hit = inputs(name, out, boss, level, life, dmg, acc, rules.monster_crit_bonus)
        mitigated, total = out["NumberOfMitigatedDamagingHits"], out["TotalNumberOfHits"]
        if not math.isfinite(mitigated) or mitigated > CAP - 2:
            skipped += 1
            continue
        got = hits_to_die(d, hit, rules)
        want = math.ceil(mitigated - EPS)
        if mitigated >= inc.HITS_MAX_ITERATIONS:
            # PoB stops stepping after 50 iterations and batches the rest 8x at a time: its count is an approximation.
            # The timeline steps every hit, so it is exact; the difference is listed, not a failure.
            approx.append(f"{name}: timeline {got} hits, PoB {mitigated:.2f} (batched)")
        elif got != want:
            bad.append(f"{name}: timeline {got} hits, PoB ceil(NumberOfMitigatedDamagingHits {mitigated!r}) = {want}")
        evade = inc.taken_per_hit(d, hit, rules=rules).evade_chance
        if evade == 0 and mitigated < inc.HITS_MAX_ITERATIONS:
            total_checked += 1
            if got != math.ceil(total - EPS):
                bad.append(f"{name}: timeline {got} hits, PoB ceil(TotalNumberOfHits {total!r})")
        saved.append({"name": name, "life": d.life, "energy_shield": d.energy_shield, "armour": d.armour,
                      "evasion": d.evasion, "resistances": [list(r) for r in d.resistances], "accuracy": hit.accuracy,
                      "damage": [list(x) for x in hit.damage], "crit_chance": hit.crit_chance, "crit_bonus": hit.crit_bonus,
                      "penetration": [list(x) for x in hit.penetration],
                      "pob_batched": mitigated >= inc.HITS_MAX_ITERATIONS, "pob_mitigated_hits": mitigated, "pob_total_hits": total, "evade_chance": evade, "timeline_hits": got})
    print(f"rows {len(cases)}, exact-compared {len(saved) - len(approx)}, batched by PoB (not compared) {len(approx)}, skipped (infinite or over {CAP - 2} hits) {skipped}, "
          f"TotalNumberOfHits compared on {total_checked} rows with no evade chance")
    for line in approx:
        print("INFO", line)
    for line in bad:
        print("MISMATCH", line)
    if args.out:
        args.out.write_text(f'{{"pob": "0.26.0 2e216b1", "cap_hits": {CAP}, "skipped_rows": {skipped},\n "rows": [\n' + ",\n".join(" " + json.dumps(r, separators=(",", ":")) for r in saved) + "\n]}\n", encoding="utf-8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
