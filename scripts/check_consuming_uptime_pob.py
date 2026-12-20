"""Flicker Strike under uptime against the saved Path of Building outputs (#309 follow-up).

    python scripts/check_consuming_uptime_pob.py --install $game --tools $tools <the snapshot hashes of check_client_score.py> \
        --charges-hash <catalog.skill_charges/1 hash> --uptime-hash <catalog.charge_sources/2 hash> \
        [--oracle docs/evidence/P09-CHARGES/pob-oracle.json] [--json FILE]

PoB computes no charge generation, so the comparison is the limit where generation is certain: the scenario gives a Power Charge
on every strike (100 percent) and, in one variant, two more maximum charges. The stationary count is then the maximum (3 or 5) and
the weighted dps must equal PoB's TotalDPS at that forced count (`scripts/p09_charge_oracle.py` saved 0 to 5 charges). The same
build scored with no generator must equal PoB at 0 charges. Both rows compare engine output to the saved oracle; the oracle is a
test input, never engine data.
"""
import argparse
import json
from pathlib import Path

import check_typed_v4 as v4
from pob2opt.combat import charges as ch, incoming
from pob2opt.combat import uptime as up
from pob2opt.combat.mitigation import Enemy
from pob2opt.evaluation import client_score as cs

HASH_KEYS = cs.PIN_KEYS
SKILL = "FlickerStrikePlayer"
ROUND_TOL = 1.0
SPEED_TOL = 0.003


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    for key in HASH_KEYS:
        ap.add_argument("--" + key.replace("_", "-") + "-hash", required=True)
    ap.add_argument("--charges-hash", required=True)
    ap.add_argument("--uptime-hash", required=True)
    ap.add_argument("--oracle", type=Path, default=Path("docs/evidence/P09-CHARGES/pob-oracle.json"))
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    hashes = {k: getattr(args, k + "_hash") for k in HASH_KEYS}
    hashes.update(charges=args.charges_hash, uptime=args.uptime_hash)
    scorer = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes)
    s = scorer.snapshots
    world = v4.make_world(s["costs"], s["profiles"], s["damage"], s["passives"], s["gear"])
    oracle = json.loads(args.oracle.read_text(encoding="utf-8"))
    enemy = cs.EnemyProfile("bare", Enemy(), incoming.Hit((("physical", 100.0),), 100, hit_rate=1 / 0.7), 10.0)
    every = ("add_power_charge_on_skill_hit_%", 100, "a charge on every strike")
    variants = (("no_generator", (), 0), ("saturated_base_max", (every,), 3),
                ("saturated_max_5", (every, ("max_power_charges", 2, "two more maximum charges")), 5))
    rows, bad = [], []
    for b in oracle["builds"]:
        if b["base_id"] not in world["weapons"]:
            raise SystemExit(f"{b['id']}: weapon base {b['base_id']} is not a client base")
        pob = {r["charges"]: r for r in b["by_charges"]}
        for name, extra, n in variants:
            build = cs.Build("Monk", b["level"], SKILL, b["gem_level"], items=({"slot": "Weapon 1", "base_id": b["base_id"], "mods": []},),
                             rewards=None, charges=ch.ChargeMethod("pob-community-v2", 3))
            out = scorer.score_uptime(build, enemy, up.Scenario(15, stats=extra))
            if out.weighted_dps is None:
                bad.append(f"{b['id']}/{name}: {out.reasons}")
                rows.append({"build": b["id"], "variant": name, "status": "refused", "reasons": list(out.reasons)})
                continue
            ref = pob[n]
            c = out.consuming
            ok = (abs(c["charges_per_use"] - n) < 1e-9
                  and abs(out.weighted_dps - ref["TotalDPS"]) <= ROUND_TOL * ref["Speed"] + SPEED_TOL * ref["TotalDPS"])
            rows.append({"build": b["id"], "variant": name, "status": "ok" if ok else "mismatch", "charges_per_use": c["charges_per_use"],
                         "engine_dps": out.weighted_dps, "pob_dps": ref["TotalDPS"], "pob_charges": n,
                         "uses_per_s": c["uses_per_s"], "pob_speed": ref["Speed"] / ref["AverageBurstHits"]})
            if not ok:
                bad.append(f"{b['id']}/{name}")
    print(f"{len(rows)} rows, {sum(r['status'] == 'ok' for r in rows)} ok")
    for line in bad:
        print("FAIL", line)
    if args.json:
        args.json.write_text(json.dumps({"rows": rows}, indent=1, sort_keys=True) + chr(10), encoding="utf-8", newline=chr(10))
    if bad:
        raise SystemExit("consuming uptime oracle check failed")


if __name__ == "__main__":
    main()
