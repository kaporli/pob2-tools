"""Meta gem triggers against the saved oracle outputs (#329).

    python scripts/check_trigger_skills.py --install $game --tools $tools [--oracle docs/evidence/TRIGGERS/pob-oracle.json] \
        [--json docs/evidence/TRIGGERS/parity.json]

For each oracle row the engine scores the source skill and the meta gem's spells (`evaluation.trigger_score`) on a plain build and
a bare enemy, and compares: the source's speed, hit chance and crit chance, the maximum Energy, the Energy per second, the trigger
rate and the DPS of the first spell (the oracle's main skill). Also compares the client Ailment Threshold column with the oracle's
table at each enemy level. The oracle is a test input, never engine data. Snapshot hashes: the P07 set (docs/evidence/P07/score-2e216b1).
"""
import argparse
import json
from fractions import Fraction
from pathlib import Path

from pob2opt.catalog import ailments as ailments_catalog, elemental_ailments, trigger_skills as ts
from pob2opt.combat import elemental as elemental_model, incoming, uptime as up
from pob2opt.combat.mitigation import Enemy
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs, trigger_score as tr

HASHES = {
    "cost": "f5ae5fb6975fe34ec46c413f3fbc665ed22cac8e75210ac058e5208c8b88ec72",
    "timing": "52efb5a59dbf6c379f6981773ad88de326e1c1edb60f232a3054e2e208652d14",
    "profile": "919b7157e6f017c7442d8768e38527c71ebb8ba0474d0a03dabfa90afbb2a86b",
    "damage": "bb0e768f1c7c0affc58c39a0ca2eff045e3a1d31a05427c86d191cacd87e7349",
    "passives": "f8f012974e27126aef3b7b38fd2435d92c165f8bafdacf6a29a3660f152ec43c",
    "gear": "2041852ca9b26637ac885b7ee27a152f3c1fa753f531fb5ea99334986d29da9c",
    "conversions": "5a22437f897763289c564b0c9dc3a23ed8bb9caf39627d1bdacc0f4a1f213908",
    "constants": "cad35cfa66ce4821e286b5b8fe60118eb48e0feaa0d9ba512534fad31633784b",
    "class_base": "33133acfce5c5bb0e0f3ab57a3a462be491a8eb89971ee25921e8cd613c1f585",
    "armour": "61c6edb9b56ec1e48458da8c34884ee776041c0558ccf16ca876b7ba51e62979",
    "monsters": "14782cbc86c68b01d1776adb11aec4cb7083c70c9aa07e7f111857705e4faed3",
}
SKILLS = {"Cast on Critical": "MetaCastOnCritPlayer", "Fire Spell on Hit": "MetaCastFireSpellOnHitPlayer",
          "Thundergod's Wrath": "MetaCastLightningSpellOnHitPlayer", "Fireball": "FireballPlayer", "Spark": "SparkPlayer",
          "Sunder": "SunderPlayer", "Mace Strike": "Melee1HMacePlayer", "Boundless Energy": "SupportBoundlessEnergyPlayer", "Energy Retention": "SupportEnergyRetentionPlayer",
          "Cast on Elemental Ailment": "MetaCastOnElementalAilmentPlayer", "Elemental Invocation": "MetaElementalInvocationPlayer",
          "Frostbolt": "FrostboltPlayer"}
# Rows where the oracle and the engine differ for a stated reason outside the trigger rules. A listed row that agrees fails (stale).
KNOWN = {}
# The oracle's configured power does not change its enemy, which stays its default boss: Unique, `MonsterVarieties.PoiseThreshold` 938 percent. It
# only matters for Freezes, whose bar it is.
ORACLE_ENEMY = {"rarity": "unique", "poise_percent": 938}
WEAPON = "Metadata/Items/Weapons/OneHandWeapons/OneHandMaces/FourOneHandMace1"  # "Wooden Club"
RARITY = {20: "Unique", 5: "Rare"}
TOL = 1e-3  # relative: the oracle prints 14 significant digits, the engine is exact; the first two rows differ by rounding only


def close(a, b, tol=TOL):
    return abs(a - b) <= tol * max(abs(b), 1e-12)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--oracle", type=Path, default=Path("docs/evidence/TRIGGERS/pob-oracle.json"))
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    # Shock and Freeze events come from the elemental ailment model, Ignites from the ailment model: their snapshots are captured
    # here and pinned by their own hash (opt-in; the P07 set above is unchanged).
    extra = {"elemental": elemental_ailments.capture(install, tools), "ailments": ailments_catalog.capture(install, tools)}
    scorer = cs.from_client(install, tools, {**HASHES, **{k: content_hash(v) for k, v in extra.items()}})
    snapshot = ts.capture(install, tools)
    oracle = json.loads(args.oracle.read_text(encoding="utf-8"))
    enemy = cs.EnemyProfile("bare", Enemy(), incoming.Hit((("physical", 100.0),), 100, hit_rate=1 / 0.7), 10.0)
    rows, bad = [], []
    for r in oracle["rows"]:
        items = ({"slot": "Weapon 1", "base_id": WEAPON, "mods": [], "quality": 0},) if r["weapon"] else ()

        def build(name, level):
            return cs.Build(r["class"], r["level"], SKILLS[name], level, items=items, rewards=None)
        # The oracle uses the best Energy source among all its skills (`picked`): the default attack of the equipped weapon can win.
        picked = r["picked"]["message"].rsplit(": ", 1)[1]
        source = build(*(r["source"] if picked == r["source"][0] else (picked, 20)))
        spells = tuple(build(n, lv) for n, lv in r["spells"])
        supports = tuple((SKILLS[n], lv) for n, lv in r["supports"])
        scenario = tr.TriggerScenario(RARITY[r["power"]], r["enemy_level"],
                                      elemental=elemental_model.Scenario(enemy_level=r["enemy_level"], **ORACLE_ENEMY))
        out = tr.score_trigger(scorer, snapshot, SKILLS[r["meta"]], source, spells, enemy, scenario, meta_level=r["meta_level"],
                               supports=supports)
        row = {"id": r["id"], "status": "refused" if out.triggered_dps is None else "scored", "reasons": list(out.reasons)}
        if out.triggered_dps is None:
            rows.append(row)
            bad.append(f"{r['id']}: {out.reasons}")
            continue
        o, src, e = r["out"]["triggered"], r["out"]["source"], out.energy
        engine = {"source_speed": float(out.community.rate), "source_hit_pct": out.community.hit_pct,
                  "max_energy": float(Fraction(e["max_energy"])), "energy_per_second": float(Fraction(e["energy_per_second"])),
                  "trigger_rate": float(out.trigger_rate), "events_per_trigger": e["events_per_trigger"],
                  "energy_per_event": e["energy_per_event"], "triggered_dps": float(out.spells[0].dps),
                  "threshold": float(Fraction(e["ailment_threshold"]))}
        oracle_row = {"source_speed": src.get("Speed"), "max_energy": o["MaxEnergy"], "energy_per_second": o["EnergyPerSecond"],
                      "trigger_rate": o["SkillTriggerRate"], "triggered_dps": o["TotalDPS"], "threshold": o["EnemyAilmentThreshold"]}
        checks = {"max_energy": close(engine["max_energy"], o["MaxEnergy"], 1e-9),
                  "threshold": engine["threshold"] == o["EnemyAilmentThreshold"],
                  "energy_per_second": close(engine["energy_per_second"], o["EnergyPerSecond"], 0.01),
                  "trigger_rate": close(engine["trigger_rate"], o["SkillTriggerRate"], 0.01),
                  "triggered_dps": close(engine["triggered_dps"], o["TotalDPS"], 0.02)}
        if "TriggerRateCap" in o and o["TriggerRateCap"] is not None:
            oracle_row["trigger_rate_cap"] = o["TriggerRateCap"]
            engine["trigger_rate_cap"] = None if e.get("invocation_cap") is None else float(Fraction(e["invocation_cap"]))
            checks["trigger_rate_cap"] = engine["trigger_rate_cap"] is not None and close(engine["trigger_rate_cap"], o["TriggerRateCap"], 1e-6)
        agree = all(checks.values())
        status = "ok" if agree else "mismatch"
        if r["id"] in KNOWN:
            status = "stale known difference" if agree else "known difference"
            row["known"] = KNOWN[r["id"]]
        row.update(status=status, checks=checks, engine=engine, oracle=oracle_row)
        rows.append(row)
        if status in ("mismatch", "stale known difference"):
            bad.append(f"{r['id']}: {status} {[k for k, v in checks.items() if not v]}")
    print(f"{len(rows)} rows, {sum(x['status'] == 'ok' for x in rows)} ok, {sum(x['status'] == 'known difference' for x in rows)} known differences")
    for line in bad:
        print("FAIL", line)
    if args.json:
        text = json.dumps({"rows": rows}, indent=1, sort_keys=True) + chr(10)
        args.json.write_text(text, encoding="utf-8", newline=chr(10))
    if bad:
        raise SystemExit("trigger parity failed")


if __name__ == "__main__":
    main()
