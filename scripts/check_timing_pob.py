"""Dev-only oracle for cooldown recovery, skill effect duration and skill cost (#353): the engine against PoB 0.26.0 (2e216b1, runs/p12-dev).

    python scripts/check_timing_pob.py --install <PoE2 Steam dir> --tools <client tools> --durations-hash <sha256> \
        [--pob-root <PoB checkout> --mcp <pob2-mcp checkout> --save-pob FILE | --pob-results FILE] [--json FILE]

PoB side: one skill (Frost Bomb for the cooldown and the duration, Frost Wall for the primary duration, Arc for the cost), level 20,
with the variant's mod lines on an amulet. Engine side: `ClientScorer.score_timing` of a Witch with the same stats declared
(`Scenario.stats`). Compared per row: the cooldown in seconds, the uses per second (PoB's Speed when the cooldown is longer than the
cast), the skill effect duration, the Mana and Life cost. Rows where the engine follows the client and PoB differs are listed as
`differs` with the reason. PoB is a test oracle only and is run through the pob2-mcp engine class, never the MCP server. Restart after
about 10 loads.
"""
import argparse
import json
import os
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_ailments_pob as ap  # noqa: E402  (its PoB build document and helpers)
import p09_reference_run as ref  # noqa: E402

from pob2opt.combat import enemy_presets  # noqa: E402
from pob2opt.combat import skill_timing_mods as tm  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

BOMB, WALL, ARC = ("Frost Bomb", "FrostBombPlayer"), ("Frost Wall", "FrostWallPlayer"), ("Arc", "ArcPlayer")
# name: (skill, [(stat id, value, PoB mod line)], compared keys)
ROWS = {
    "cooldown_base": (BOMB, [], ("cooldown", "rate")),
    "recovery_15": (BOMB, [("base_cooldown_speed_+%", 15, "15% increased Cooldown Recovery Rate")], ("cooldown", "rate")),
    "recovery_20": (BOMB, [("base_cooldown_speed_+%", 20, "20% increased Cooldown Recovery Rate")], ("cooldown", "rate")),
    "recovery_two_sources": (BOMB, [("base_cooldown_speed_+%", 20, "20% increased Cooldown Recovery Rate"),
                                    ("base_cooldown_speed_+%", 30, "30% increased Cooldown Recovery Rate")], ("cooldown", "rate")),
    "recovery_spell": (BOMB, [("base_spell_cooldown_speed_+%", 25, "25% increased Cooldown Recovery Rate")], ("cooldown", "rate")),
    "duration_secondary_25": (BOMB, [("skill_effect_duration_+%", 25, "25% increased Skill Effect Duration")], ("duration",)),
    "duration_secondary_base": (BOMB, [], ("duration",)),
    "duration_primary_25": (WALL, [("skill_effect_duration_+%", 25, "25% increased Skill Effect Duration")], ("duration",)),
    "recovery_and_duration": (BOMB, [("base_cooldown_speed_+%", 50, "50% increased Cooldown Recovery Rate"),
                                     ("skill_effect_duration_+%", 25, "25% increased Skill Effect Duration")], ("cooldown", "rate", "duration")),
    "cost_base": (ARC, [], ("mana", "life")),
    "cost_increase_10": (ARC, [("base_mana_cost_-%", -10, "10% increased Mana Cost of Skills")], ("mana", "life")),
    "cost_reduction_10": (ARC, [("base_mana_cost_-%", 10, "10% reduced Mana Cost of Skills")], ("mana", "life")),
    "cost_efficiency_10": (ARC, [("base_mana_cost_efficiency_+%", 10, "10% increased Mana Cost Efficiency")], ("mana", "life")),
    "cost_increase_and_efficiency": (ARC, [("base_mana_cost_-%", -10, "10% increased Mana Cost of Skills"),
                                           ("base_mana_cost_efficiency_+%", 10, "10% increased Mana Cost Efficiency")], ("mana", "life")),
    "cost_reduction_and_efficiency": (ARC, [("base_mana_cost_-%", 10, "10% reduced Mana Cost of Skills"),
                                            ("base_mana_cost_efficiency_+%", 20, "20% increased Cost Efficiency of Skills")], ("mana", "life")),
    "cost_spell_efficiency": (ARC, [("base_spell_mana_cost_efficiency_+%", 20, "20% increased Mana Cost Efficiency of Spells")], ("mana", "life")),
    "cost_attack_modifiers_on_a_spell": (ARC, [("attack_mana_cost_+%", 20, "20% increased Mana Cost of Attacks"),
                                               ("base_attack_skill_cost_efficiency_+%", 20, "20% increased Cost Efficiency of Attacks")], ("mana", "life")),
    "cost_convert_40": (ARC, [("spells_cost_life_instead_of_mana_%", 40, "40% of Spell Mana Cost Converted to Life Cost")], ("mana", "life")),
    "cost_convert_40_life_modifiers": (ARC, [("spells_cost_life_instead_of_mana_%", 40, "40% of Spell Mana Cost Converted to Life Cost"),
                                             ("base_life_cost_efficiency_+%", 20, "20% increased Life Cost Efficiency")], ("mana", "life")),
    "cost_convert_100": (ARC, [("spells_cost_life_instead_of_mana_%", 100, "100% of Spell Mana Cost Converted to Life Cost")], ("mana", "life")),
    "cost_convert_50_tie": (ARC, [("spells_cost_life_instead_of_mana_%", 50, "50% of Spell Mana Cost Converted to Life Cost")], ("mana", "life")),
    "cost_base_life": (ARC, [("skill_cost_base_life_equal_to_base_mana", 1, "Skills gain a Base Life Cost equal to Base Mana Cost")], ("mana", "life")),
}
# {row: {field: reason}}: where the client states a rule PoB does not follow, or PoB has no row for the client wording. Another field of the row that
# disagrees is a mismatch.
TICK = "the oracle rounds a duration up to its tick, the client function to a millisecond"
DIFFERS = {
    **{row: {"duration_s": TICK} for row in ("duration_secondary_25", "duration_secondary_base", "duration_primary_25", "recovery_and_duration")},
    "cost_spell_efficiency": {"mana": "PoB does not read the wording 'Mana Cost Efficiency of Spells'; the client text (base_spell_mana_cost_efficiency_+%) states it, so the engine applies it"},
}
KEYS = ("Speed", "Cooldown", "ManaCost", "LifeCost", "Duration", "DurationSecondary")


def pob_row(engine, skill, lines):
    doc = ap.base.DOC.replace('<SkillSet id="1"/>', '<SkillSet id="1">' + ap.GEM.format(n=skill[0], s=skill[1]) + "</SkillSet>")
    engine.call("load_build_xml", {"xml": doc.format(nodes=""), "name": "timing"})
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
        if engine is None or loads >= 10:
            engine, loads = Pob2Engine(pob_root), 0
        out[name] = pob_row(engine, skill, [x[2] for x in stats])
        loads += 1
    return out


def engine_side(sc, enemy, pob):
    rows = []
    for name, (skill, stats, keys) in ROWS.items():
        out = sc.score_timing(cs.Build("Witch", 90, skill[1], 20, rewards=None), enemy,
                              tm.Scenario(tuple(("declared", s, v) for s, v, _ in stats)))
        if out.status != "scored":
            rows.append({"row": name, "agree": False, "differs": None, "mismatch": ["engine refused: " + "; ".join(out.reasons)], "engine": {}, "pob": {}})
            continue
        t = out.timing
        ours, theirs = {}, {}
        p = pob[name]
        if "cooldown" in keys:
            ours["cooldown_s"] = t["cooldown"]["cooldown_us"] / 1e6
            theirs["cooldown_s"] = p["Cooldown"]
        if "rate" in keys:
            ours["uses_per_second"] = float(out.rate)
            theirs["uses_per_second"] = p["Speed"]
        if "duration" in keys:
            ms = list(t["duration"]["0"].values())[0]["ms"]
            ours["duration_s"] = ms / 1000
            theirs["duration_s"] = p["DurationSecondary"] if skill is BOMB else p["Duration"]
        if "mana" in keys:
            ours.update(mana=t["cost"]["mana"], life=t["cost"]["life"])
            theirs.update(mana=p["ManaCost"], life=p["LifeCost"])
        apart = [k for k in ours if abs(ours[k] - theirs[k]) > 1e-6 * max(1, abs(theirs[k]))]
        why = DIFFERS.get(name, {})
        rows.append({"row": name, "agree": not apart, "differs": {k: why[k] for k in apart if k in why} or None,
                     "mismatch": [k for k in apart if k not in why], "engine": ours, "pob": theirs})
    return rows


def main(argv=None):
    ap_ = argparse.ArgumentParser(description=__doc__)
    ap_.add_argument("--install", type=Path, required=True)
    ap_.add_argument("--tools", type=Path, required=True)
    ap_.add_argument("--durations-hash", required=True)
    ap_.add_argument("--pob-root", default=str(Path(__file__).resolve().parents[2] / "p12-dev"))
    ap_.add_argument("--mcp", default=str(Path.home() / "PycharmProjects/pob2-mcp"))
    ap_.add_argument("--save-pob")
    ap_.add_argument("--pob-results")
    ap_.add_argument("--json")
    args = ap_.parse_args(argv)
    if args.pob_results:
        pob = json.loads(Path(args.pob_results).read_text(encoding="utf-8"))
    else:
        pob = pob_side(args.pob_root, args.mcp)
        if args.save_pob:
            Path(args.save_pob).write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH,
              "durations": args.durations_hash}
    del hashes["item_quality"]
    sc = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    rows = engine_side(sc, enemy, pob)
    unexplained = 0
    for r in rows:
        unexplained += bool(r["mismatch"])
        tag = "ok       " if r["agree"] else ("MISMATCH " if r["mismatch"] else "differs  ")
        print(tag, r["row"], {k: round(v, 6) for k, v in r["engine"].items()}, {k: round(v, 6) for k, v in r["pob"].items()})
    print(f"{sum(r['agree'] for r in rows)} of {len(rows)} rows agree, {sum(1 for r in rows if r['differs'])} differ")
    if args.json:
        Path(args.json).write_text(json.dumps({"rows": rows, "pins": dict(sc.pins)}, indent=1, sort_keys=True) + "\n",
                                   encoding="utf-8", newline="\n")
    return 1 if unexplained else 0


if __name__ == "__main__":
    sys.exit(main())
