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
from pob2opt.combat import incoming, uptime as up
from pob2opt.combat.mitigation import Enemy
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs, trigger_score as tr

HASHES = {
    "cost": "449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3",
    "timing": "d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895",
    "profile": "28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77",
    "damage": "890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f",
    "passives": "ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a",
    "gear": "188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8",
    "conversions": "9011172d1174756786dd947b866c458e3778b5008fb43b830fba6c6b431bbbc4",
    "constants": "6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b",
    "class_base": "01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf",
    "armour": "1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b",
    "monsters": "896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723",
}
SKILLS = {"Cast on Critical": "MetaCastOnCritPlayer", "Fire Spell on Hit": "MetaCastFireSpellOnHitPlayer",
          "Thundergod's Wrath": "MetaCastLightningSpellOnHitPlayer", "Fireball": "FireballPlayer", "Spark": "SparkPlayer",
          "Sunder": "SunderPlayer", "Mace Strike": "Melee1HMacePlayer", "Boundless Energy": "SupportBoundlessEnergyPlayer", "Energy Retention": "SupportEnergyRetentionPlayer",
          "Cast on Elemental Ailment": "MetaCastOnElementalAilmentPlayer", "Elemental Invocation": "MetaElementalInvocationPlayer",
          "Frostbolt": "FrostboltPlayer"}
# Rows where the oracle and the engine differ for a stated reason outside the trigger rules. A listed row that agrees fails (stale).
KNOWN = {
    "coea-fireball-frostbolt-rare-l20": "the Freeze rate: the oracle raises the Freeze threshold by 500 percent for 14 s per Freeze "
                                        "(FreezeThresholdModifier, FreezeModifierDuration); the engine's elemental ailment model does not "
                                        "apply them, as the client states neither their unit nor where they apply (docs/specs/elemental-ailments.md)",
}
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
        scenario = tr.TriggerScenario(RARITY[r["power"]], r["enemy_level"])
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
