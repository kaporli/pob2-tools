"""Dev run of the charge and Rage economy (#363) on the real client snapshots.

    python scripts/check_charges_economy.py --install <PoE2 Steam dir> --tools <client tools> [--json FILE]

A Monk (level 80) with a one hand mace scores Mace Strike (a Melee Attack) with `ClientScorer.score_uptime` and a captured
`catalog.charge_sources/4` snapshot. Rage rows: no source, the Rage support (declared), more maximum Rage, no inherent loss, Rage when Hit
and increased Rage effect. Charge rows: an amulet with "5% increased Damage per Frenzy Charge" (`ChargeBonusDamagePerFrenzyCharge`), a
Frenzy Charge on kill (2 kills per second, declared; 0.1 in the slow rows), and the maximum, duration, additional charge, random type and
cannot gain variants. Each row checks the direction the client rule gives. Takes several minutes (the scorer build).
"""
import argparse
import json
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import charge_sources  # noqa: E402
from pob2opt.combat import enemy_presets  # noqa: E402
from pob2opt.combat import uptime as up  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

ENEMY_LEVEL = 82
SKILL = "Melee1HMacePlayer"
FRENZY_MOD = "ChargeBonusDamagePerFrenzyCharge"
AMULET = "Metadata/Items/Amulets/FourAmuletB1a"
KILL_RATE = 2.0
SLOW_KILL_RATE = 0.1


def rows():
    """(name, amulet mod or None, scenario stats, declared supports, expectation against the row named, or None)."""
    kill = ("add_frenzy_charge_on_kill_%_chance", 50, "50% chance to gain a Frenzy Charge on kill")
    return [
        ("rage_none", None, (), (), None),
        ("rage_support", None, (), ("SupportRagePlayer",), (">", "rage_none")),
        ("rage_support_max_plus_10", None, (("maximum_rage", 10, "+10 to Maximum Rage"),), ("SupportRagePlayer",), (">", "rage_support")),
        ("rage_support_no_loss", None, (("no_inherent_rage_loss", 1, "No Inherent loss of Rage"),), ("SupportRagePlayer",),
         (">", "rage_support")),
        ("rage_support_slower_start", None, (("rage_loss_delay_ms_+", 2000, "Inherent Rage loss starts 2 seconds later"),),
         ("SupportRagePlayer",), (">=", "rage_support")),
        ("rage_when_hit", None, (("gain_x_rage_when_hit", 5, "Gain 5 Rage when Hit by an Enemy"),), (), (">", "rage_none")),
        ("rage_support_effect_50", None, (("rage_effect_+%", 50, "50% increased effects of Rage"),), ("SupportRagePlayer",),
         (">", "rage_support")),
        ("frenzy_no_source", FRENZY_MOD, (), (), None),
        ("frenzy_on_kill", FRENZY_MOD, (kill,), (), (">", "frenzy_no_source")),
        ("frenzy_on_kill_max_plus_1", FRENZY_MOD, (kill, ("max_frenzy_charges", 1, "+1 to Maximum Frenzy Charges")), (),
         (">", "frenzy_on_kill")),
        # at SLOW_KILL_RATE the count stays below the maximum, so duration and the additional charge chance move it
        ("frenzy_slow", FRENZY_MOD, (kill,), (), (">", "frenzy_no_source")),
        ("frenzy_slow_duration_50", FRENZY_MOD, (kill, ("base_frenzy_charge_duration_+%", 50, "50% increased Frenzy Charge Duration")),
         (), (">", "frenzy_slow")),
        ("frenzy_slow_additional_50", FRENZY_MOD, (kill, ("chance_to_gain_1_more_frenzy_charge_%", 50, "50% additional charge chance")),
         (), (">", "frenzy_slow")),
        ("frenzy_on_kill_cannot_gain", FRENZY_MOD, (kill, ("cannot_gain_frenzy_charges", 1, "Cannot gain Frenzy Charges")), (),
         ("==", "frenzy_no_source")),
        ("random_charge_on_kill", FRENZY_MOD, (("power_frenzy_or_endurance_charge_on_kill_%", 100, "a random charge on kill"),), (),
         ("<", "frenzy_on_kill_full")),
        ("frenzy_on_kill_full", FRENZY_MOD, (("add_frenzy_charge_on_kill_%_chance", 100, "a Frenzy Charge on kill"),), (),
         (">", "frenzy_on_kill")),
    ]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    snap = charge_sources.capture(install, tools)
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH, "uptime": content_hash(snap)}
    del hashes["item_quality"]
    sc = cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, ENEMY_LEVEL), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                                    "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    mace = next(key[0] for key, w in sc.replay._weapons.items() if w["class_id"] == "One Hand Mace")
    out = {"snapshot": {"schema": snap["schema"], "sha256": content_hash(snap), "steam_build": snap["sources"]["steam_build"],
                        "rage": {k: v for k, v in snap["rage"].items() if k != "stats"}},
           "build": {"class": "Monk", "level": 80, "skill": SKILL, "skill_level": 20, "weapon": mace, "enemy_level": ENEMY_LEVEL},
           "rows": []}
    got, bad = {}, []
    for name, mod, stats, supports, expect in rows():
        items = [{"slot": "Weapon 1", "base_id": mace, "mods": []}]
        if mod:
            items.append({"slot": "Amulet", "base_id": AMULET, "mods": [{"mod_id": mod, "values": [5]}]})
        build = cs.Build("Monk", 80, SKILL, 20, items=tuple(items), rewards=None, enemy_level=ENEMY_LEVEL)
        # Charge rows declare 2 kills per second (the bare build kills too slowly for the maximum to bind), the slow rows 0.1; Rage
        # rows derive them. Charge expiry: the default, "shared" (a gain refreshes the type's charges, KeywordPopups `Charges`).
        rate = SLOW_KILL_RATE if name.startswith("frenzy_slow") else KILL_RATE
        scenario = (up.Scenario(stats=stats, supports=supports, kill_rate=rate) if mod
                    else up.Scenario(stats=stats, supports=supports, derive_kills=True))
        r = sc.score_uptime(build, enemy, scenario)
        row = {"name": name, "amulet_mod": mod, "stats": [list(s) for s in stats], "supports": list(supports),
               "community_dps": float(r.community.dps) if r.community.dps is not None else None, "weighted_dps": r.weighted_dps,
               "reasons": list(r.reasons), "states": r.states, "conditions": list(r.conditions), "charges": r.charges, "rage": r.rage}
        got[name] = r.weighted_dps
        if expect is not None:
            op, other = expect
            a, b = r.weighted_dps, got.get(other)
            if other not in got:  # compared after the other row runs
                row["expect"] = f"{op} {other}"
            else:
                ok = a is not None and b is not None and {">": a > b, ">=": a >= b, "<": a < b, "==": abs(a - b) <= 1e-9 * max(1, abs(b))}[op]
                row["expect"], row["ok"] = f"{op} {other}", ok
                if not ok:
                    bad.append(f"{name}: {a} not {op} {other} {b}")
        print(name, row["community_dps"], r.weighted_dps, r.reasons, (r.rage or {}).get("average"),
              {t: c.get("average") for t, c in (r.charges or {}).items()})
        out["rows"].append(row)
    for row in out["rows"]:  # the late comparisons
        if "expect" in row and "ok" not in row:
            op, other = row["expect"].split()
            a, b = got[row["name"]], got[other]
            row["ok"] = a is not None and b is not None and {">": a > b, ">=": a >= b, "<": a < b, "==": abs(a - b) <= 1e-9 * max(1, abs(b))}[op]
            if not row["ok"]:
                bad.append(f"{row['name']}: {a} not {op} {other} {b}")
    out["failures"] = bad
    print(f"{len(out['rows'])} rows, {len(bad)} failures")
    for line in bad:
        print("FAIL", line)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    if bad:
        raise SystemExit("charge economy check failed")


if __name__ == "__main__":
    main()
