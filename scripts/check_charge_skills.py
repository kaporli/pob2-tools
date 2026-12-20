"""Flicker Strike under a stated charge assumption against the saved oracle outputs (#298).

    python scripts/check_charge_skills.py --install $game --tools $tools <the snapshot hashes of check_client_score.py> \
        --charges-hash <catalog.skill_charges/1 hash> [--oracle docs/evidence/P09-CHARGES/pob-oracle.json] [--json FILE]

For each oracle build (a plain quarterstaff, a bare enemy) and each count of 0 to 5 charges the engine scores Flicker Strike with
`ChargeMethod(<label>, n)` and compares: strikes per use with AverageBurstHits, damage of one strike with AverageDamage, strikes per
second (use rate x strikes) with Speed, use rate with Speed / strikes, damage per second with TotalDPS and damage of one use with
AverageBurstDamage. The oracle rounds the averaged speed bonus of the additional strikes to a whole percent; the engine does not,
so the speed rows agree within SPEED_TOL, not exactly. The oracle is a test input, never engine data.
"""
import argparse
import json
from pathlib import Path

import check_typed_v4 as v4
from pob2opt.combat import charges as ch, incoming
from pob2opt.combat.mitigation import Enemy
from pob2opt.evaluation import client_score as cs

HASH_KEYS = cs.PIN_KEYS
LABEL = "pob-community-v2"
SKILL = "FlickerStrikePlayer"
SPEED_TOL = 0.003  # the oracle's whole-percent rounding of the averaged speed bonus moves Speed by up to 0.2 percent
ROUND_TOL = 1.0  # damage: the oracle stores each end of the hit range as an integer (+-0.5 each), times the crit factor


def close(a, b, tol):
    return abs(a - b) <= tol * max(abs(b), 1e-12)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    for key in HASH_KEYS:
        ap.add_argument("--" + key.replace("_", "-") + "-hash", required=True)
    ap.add_argument("--charges-hash", required=True)
    ap.add_argument("--oracle", type=Path, default=Path("docs/evidence/P09-CHARGES/pob-oracle.json"))
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    hashes = {k: getattr(args, k + "_hash") for k in HASH_KEYS}
    hashes["charges"] = args.charges_hash
    scorer = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes)
    s = scorer.snapshots
    world = v4.make_world(s["costs"], s["profiles"], s["damage"], s["passives"], s["gear"])
    oracle = json.loads(args.oracle.read_text(encoding="utf-8"))
    hit = incoming.Hit((("physical", 100.0),), 100, hit_rate=1 / 0.7)  # the survival side is not compared
    enemy = cs.EnemyProfile("bare", Enemy(), hit, 10.0)
    rows, bad = [], []
    for b in oracle["builds"]:
        if b["base_id"] not in world["weapons"]:
            raise SystemExit(f"{b['id']}: weapon base {b['base_id']} is not a client base")
        for r in b["by_charges"]:
            n = r["charges"]
            build = cs.Build("Monk", b["level"], SKILL, b["gem_level"], items=({"slot": "Weapon 1", "base_id": b["base_id"], "mods": []},),
                             rewards=None, charges=ch.ChargeMethod(LABEL, n))
            sc = scorer.score(build, enemy)
            if sc.status != "scored":
                rows.append({"build": b["id"], "charges": n, "status": "refused", "reasons": list(sc.reasons)})
                bad.append(f"{b['id']}/{n}: {sc.reasons}")
                continue
            strikes = sc.charges["strikes"]
            per_strike = sc.damage / strikes
            checks = {
                "strikes": strikes == r["AverageBurstHits"],
                "strike_damage": abs(float(per_strike) - r["AverageDamage"]) <= ROUND_TOL,
                "strikes_per_s": close(float(sc.rate * strikes), r["Speed"], SPEED_TOL),
                "use_rate": close(float(sc.rate), r["Speed"] / r["AverageBurstHits"], SPEED_TOL),
                "use_damage": abs(float(sc.damage) - r["AverageBurstDamage"]) <= ROUND_TOL * strikes,
                "dps": abs(float(sc.dps) - r["TotalDPS"]) <= ROUND_TOL * r["Speed"] + SPEED_TOL * r["TotalDPS"],
            }
            row = {"build": b["id"], "charges": n, "status": "ok" if all(checks.values()) else "mismatch", "checks": checks,
                   "engine": {"strikes": strikes, "strike_damage": float(per_strike), "use_damage": float(sc.damage),
                              "use_rate": float(sc.rate), "strikes_per_s": float(sc.rate * strikes), "dps": float(sc.dps),
                              "hit_pct": sc.hit_pct, "coverage": float(sc.coverage), "rule": sc.rule},
                   "oracle": {k: r[k] for k in ("AverageBurstHits", "AverageDamage", "Speed", "AverageBurstDamage", "TotalDPS", "HitChance")}}
            row["speed_deviation"] = row["engine"]["strikes_per_s"] / r["Speed"] - 1
            rows.append(row)
            if row["status"] != "ok":
                bad.append(f"{b['id']}/{n}: {[k for k, v in checks.items() if not v]}")
    worst = max((abs(r["speed_deviation"]) for r in rows if "speed_deviation" in r), default=0)
    print(f"{len(rows)} rows, {sum(r['status'] == 'ok' for r in rows)} ok, largest speed deviation {worst:.5f}")
    for line in bad:
        print("FAIL", line)
    if args.json:
        text = json.dumps({"rows": rows, "largest_speed_deviation": worst}, indent=1, sort_keys=True) + chr(10)
        args.json.write_text(text, encoding="utf-8", newline=chr(10))
    if bad:
        raise SystemExit("charge-skill parity failed")


if __name__ == "__main__":
    main()
