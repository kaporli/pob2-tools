"""Dev-only oracle for shock, chill, freeze and electrocute (#344): the engine against PoB 0.26.0 (2e216b1, runs/p12-dev).

    python scripts/check_elemental_pob.py --snapshot elemental.json \
        [--pob-root <PoB checkout> --mcp <pob2-mcp checkout> --save-pob FILE | --pob-results FILE] [--json FILE]

PoB side: one lightning hit skill (Arc, level 20) or one cold hit skill (Frostbolt, level 20) with the variant's mod lines on an
amulet and the enemy pinned in the configuration (level 82). Engine side: `combat.elemental` fed with PoB's own hit (per-type
pre-mitigation minimum and maximum, crit multiplier, crit chance, hit chance, speed), the elemental snapshot and the same level.
The oracle compares the ailment layer, not the hit. Compared per row: shock chance on hit and on crit, shock duration, the shock
magnitude factor (the skill's own bonus, read from PoB's unmodified row, is declared to the engine),
freeze buildup per hit and freeze duration. Rows where the engine follows the client and PoB differs are listed as `differs`
with the reason; they are not failures. The engine models what PoB has no row for (shock uptime, chill magnitude, downtime,
electrocute buildup); those rows are not compared. PoB is a test oracle only and is run through the pob2-mcp engine class, never the MCP
server. Restart after about 12 loads.
"""
import argparse
import json
import sys
from fractions import Fraction
from pathlib import Path

from pob2opt.catalog import elemental_ailments as catalog
from pob2opt.combat import elemental as model

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_ailments_pob as ap  # noqa: E402  (its PoB build document and helpers)

ARC, FROST = ("Arc", "ArcPlayer"), ("Frostbolt", "FrostboltPlayer")
# name: (skill, [(stat id, value, PoB mod line)], what is compared, agree note)
ROWS = {
    "shock_base": (ARC, [], "shock"),
    "shock_chance_increase": (ARC, [("shock_chance_+%", 20, "20% increased chance to Shock")], "shock"),
    "shock_base_chance": (ARC, [("base_chance_to_shock_%", 10, "10% chance to Shock")], "shock"),
    "shock_ailment_chance_increase": (ARC, [("ailment_chance_+%", 20, "20% increased chance to inflict Ailments")], "shock"),
    "shock_duration": (ARC, [("shock_duration_+%", 20, "20% increased Shock Duration")], "shock"),
    "shock_magnitude": (ARC, [("shock_effect_+%", 20, "20% increased Magnitude of Shock you inflict")], "shock"),
    "shock_all_modifiers": (ARC, [("shock_chance_+%", 30, "30% increased chance to Shock"),
                                  ("shock_duration_+%", 25, "25% increased Shock Duration"),
                                  ("shock_effect_+%", 40, "40% increased Magnitude of Shock you inflict")], "shock"),
    "freeze_base": (FROST, [], "freeze"),
    "freeze_buildup_increase": (FROST, [("hit_damage_freeze_multiplier_+%", 20, "20% increased Freeze Buildup")], "freeze"),
    "freeze_duration": (FROST, [("freeze_duration_+%", 20, "20% increased Freeze Duration on Enemies")], "freeze"),
    "freeze_ailment_chance_increase": (FROST, [("ailment_chance_+%", 20, "20% increased chance to inflict Ailments")], "freeze"),
    "chill_gate": (FROST, [], "chill"),
}
# Rows where the client states a rule PoB does not follow (the engine follows the client).
DIFFERS = {
    "freeze_ailment_chance_increase": "the client's Ailment Application popup says modifiers to Ailment Application apply to Freeze buildup; PoB leaves them out",
    "chill_gate": "the client states a minimum chill of 30 percent (damage at 30 percent of the Ailment Threshold); PoB's gate is one percent of it",
}
KEYS = ("Speed", "HitChance", "CritChance", "CritMultiplier", "EnemyAilmentThreshold", "ShockChanceOnHit", "ShockChanceOnCrit",
        "ShockDuration", "ShockEffectMod", "ShockLightningMin", "ShockLightningMax", "FreezeBuildupAvg", "FreezeDurationMod",
        "ElectrocuteBuildupAvg", "chillMinimumThreshold", "ChillChanceOnHit", "ColdMin", "ColdMax", "LightningMin", "LightningMax")


def pob_row(engine, skill, lines):
    doc = ap.base.DOC.replace('<SkillSet id="1"/>', '<SkillSet id="1">' + ap.GEM.format(n=skill[0], s=skill[1]) + "</SkillSet>")
    engine.call("load_build_xml", {"xml": doc.format(nodes=""), "name": "elemental"})
    for name, value in ap.CONFIG.items():
        engine.call("set_config", {"name": name, "value": value})
    if lines:
        engine.call("equip_item", {"raw": "\n".join(["Rarity: RARE", "Oracle Amulet", "Lapis Amulet", *lines]), "slot": "Amulet"})
    stats = engine.call("get_stats", {"all": True})
    return {k: stats.get(k) for k in KEYS}


def pob_side(pob_root, mcp):
    sys.path.insert(0, mcp)
    from pob2mcp.engine import Pob2Engine
    out, engine, loads = {}, None, 0
    for name, (skill, stats, _) in ROWS.items():
        if engine is None or loads >= 12:
            engine, loads = Pob2Engine(pob_root), 0
        out[name] = pob_row(engine, skill, [x[2] for x in stats])
        loads += 1
    return out


def hit_input(p, kind):
    t = "Lightning" if kind == "shock" else "Cold"
    ranges = ((t.lower(), Fraction(str(p[f"{t}Min"])), Fraction(str(p[f"{t}Max"]))),)
    return model.HitInput(ranges, Fraction(str(p["CritMultiplier"])), Fraction(str(p["CritChance"])) / 100,
                          Fraction(str(p["HitChance"])) / 100, Fraction(str(p["Speed"])))


def close(a, b):
    return abs(a - b) <= 1e-9 * max(abs(a), abs(b), 1e-300)


def engine_side(snapshot, pob):
    rows = []
    # The skill itself carries an increased Shock magnitude (PoB's unmodified row); the engine reads it as a declared stat of the skill.
    base_inc = round((pob["shock_base"]["ShockEffectMod"] - 1) * 100)
    scen = model.Scenario(enemy_level=82)
    for name, (skill, stats, kind) in ROWS.items():
        p = pob[name]
        inp = model.read_stats([("amulet", s, v) for s, v, _ in stats]
                               + ([("skill", "shock_effect_+%", base_inc)] if kind == "shock" and base_inc else []))
        if kind == "shock":
            hit = hit_input(p, "shock")
            e = model.shock(snapshot, inp, hit, scen)
            ours = {"chance_on_hit": float(e["chance_on_hit"]), "chance_on_crit": float(e["chance_on_crit"]),
                    "duration": float(e["duration_s"]), "magnitude_factor": float(e["magnitude_percent"] / snapshot["constants"]["BaseShockMagnitude"])}
            theirs = {"chance_on_hit": p["ShockChanceOnHit"], "chance_on_crit": p["ShockChanceOnCrit"], "duration": p["ShockDuration"],
                      "magnitude_factor": p["ShockEffectMod"]}
        elif kind == "freeze":
            hit = hit_input(p, "freeze")
            e = model.freeze(snapshot, inp, hit, scen)
            ours = {"buildup_per_hit_percent": float(e["buildup_per_hit_percent"]), "duration": float(e["duration_s"]) / 4}
            theirs = {"buildup_per_hit_percent": p["FreezeBuildupAvg"], "duration": p["FreezeDurationMod"]}
        else:
            poise_gate = float(Fraction(snapshot["ailment_threshold"][81]) * snapshot["rules"]["chill_minimum_percent"]
                               / snapshot["constants"]["ChillEffectMultiplier"])
            ours = {"minimum_chill_damage": poise_gate}
            theirs = {"minimum_chill_damage": p["chillMinimumThreshold"]}
        agree = all(close(ours[k], theirs[k]) for k in ours)
        rows.append({"row": name, "kind": kind, "engine": ours, "pob": theirs, "agree": agree,
                     "differs": DIFFERS.get(name) if not agree else None})
    return rows


def main(argv=None):
    ap_ = argparse.ArgumentParser(description=__doc__)
    ap_.add_argument("--snapshot", type=Path, required=True, help="catalog.elemental_ailments/1 JSON")
    ap_.add_argument("--pob-root", default=str(Path(__file__).resolve().parents[2] / "p12-dev"))
    ap_.add_argument("--mcp", default=str(Path.home() / "PycharmProjects/pob2-mcp"))
    ap_.add_argument("--save-pob")
    ap_.add_argument("--pob-results")
    ap_.add_argument("--json")
    args = ap_.parse_args(argv)
    snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
    if args.pob_results:
        pob = json.loads(Path(args.pob_results).read_text(encoding="utf-8"))
    else:
        pob = pob_side(args.pob_root, args.mcp)
        if args.save_pob:
            Path(args.save_pob).write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    rows = engine_side(snap, pob)
    unexplained = 0
    for r in rows:
        unexplained += (not r["agree"]) and not r["differs"]
        tag = "ok       " if r["agree"] else ("differs  " if r["differs"] else "MISMATCH ")
        print(tag, r["row"], {k: round(v, 6) for k, v in r["engine"].items()}, {k: round(v, 6) for k, v in r["pob"].items()})
    print(f"{sum(r['agree'] for r in rows)} of {len(rows)} rows agree, {sum(1 for r in rows if r['differs'])} differ by a stated client rule")
    if args.json:
        Path(args.json).write_text(json.dumps({"rows": rows, "snapshot": catalog.content_hash(snap)}, indent=1, sort_keys=True) + "\n",
                                   encoding="utf-8", newline="\n")
    return 1 if unexplained else 0


if __name__ == "__main__":
    sys.exit(main())
