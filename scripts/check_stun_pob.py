"""Dev-only oracle for stun (#345): the engine against PoB 0.26.0 (2e216b1, runs/p12-dev), a test oracle only.

    python scripts/check_stun_pob.py --snapshot docs/evidence/stun/stun-snapshot.json --pob-results docs/evidence/stun/pob-results.json \
        [--json docs/evidence/stun/oracle-rows.json]
    python scripts/check_stun_pob.py --snapshot ... --pob-root <PoB checkout> --mcp <pob2-mcp checkout> --save-pob FILE

PoB side: Fireball level 20 with mod lines on an amulet and the enemy pinned in the configuration. Engine side: `combat.stun` fed with
PoB's own hit (per-type average and crit average after the enemy's mitigation, crit chance, hit chance, speed) and the stun snapshot,
so the stun layer is compared, not the hit. Compared per row: the Heavy Stun buildup per hit (percent of the bar, which holds the poise threshold of the level),
the player's stun threshold and avoidance. Rows whose value the client states differently from PoB are listed as `known` and not compared
(the Heavy Stun duration, the player's stun duration and the avoidance halving by Energy Shield).
PoB runs through the pob2-mcp engine class, never the MCP server. Restart after about 12 loads.
"""
import argparse
import json
import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "scripts")]

from pob2opt.combat import stun as model  # noqa: E402

GEM = ('<Skill enabled="true" mainActiveSkill="1" slot="" label="g"><Gem enabled="true" count="1" level="20" quality="0" '
       'nameSpec="Fireball" skillId="FireballPlayer" gemId="Metadata/Items/Gem/SkillGemFireball" variantId="Fireball" '
       'enableGlobal1="true" enableGlobal2="false"/></Skill>')
CONFIG = {"enemyLevel": 82, "enemyIsBoss": "None", "enemyFireResist": 0, "enemyColdResist": 0, "enemyLightningResist": 0,
          "enemyChaosResist": 0}
PHYS = "Adds 100 to 200 Physical Damage to Spells"
COLD = "Adds 100 to 200 Cold Damage to Spells"
LIGHT = "Adds 100 to 200 Lightning Damage to Spells"
CHAOS = "Adds 100 to 200 Chaos Damage to Spells"
# name: (stat rows [(stat id, value)], PoB mod lines, config overrides)
HEAVY = {
    "fire_82": ([], [], {}),
    "physical_82": ([], [PHYS], {}),
    "physical_buildup_40": ([("hit_damage_stun_multiplier_+%", 40)], [PHYS, "40% increased Stun Buildup"], {}),
    "physical_buildup_150": ([("hit_damage_stun_multiplier_+%", 150)], [PHYS, "150% increased Stun Buildup"], {}),
    "cold_added": ([], [COLD], {}),
    "lightning_chaos_added": ([], [LIGHT, CHAOS], {}),
    "all_types": ([], [PHYS, COLD, LIGHT, CHAOS], {}),
    "level_1": ([], [PHYS], {"enemyLevel": 1}),
    "level_30": ([], [PHYS], {"enemyLevel": 30}),
    "level_60": ([], [PHYS], {"enemyLevel": 60}),
    "level_85": ([], [PHYS], {"enemyLevel": 85}),
    "level_100": ([], [PHYS], {"enemyLevel": 100}),
}
# PoB reads a configured enemy level above 85 as 85 (its row equals the engine's level 85 row); the client table has 100 rows.
KNOWN_ROWS = {"level_100": "PoB caps the configured enemy level at 85; the engine reads the client's row for level 100"}
TAKEN = {
    "threshold_base": ([], [], {}),
    "threshold_inc_30": ([("stun_threshold_+%", 30)], ["30% increased Stun Threshold"], {}),
    "threshold_flat_100": ([("stun_threshold_+", 100)], ["+100 to Stun Threshold"], {}),
    "threshold_inc_and_flat": ([("stun_threshold_+%", 30), ("stun_threshold_+", 100)],
                               ["30% increased Stun Threshold", "+100 to Stun Threshold"], {}),
    "avoid_25": ([("base_avoid_stun_%", 25)], ["25% chance to Avoid being Stunned"], {}),
}
KEYS = ("Speed", "HitChance", "CritChance", "CritMultiplier", "HeavyStunBuildupAvg", "StunThreshold", "StunAvoidChance", "StunDuration",
        "EnemyStunDuration", "Life", "EnergyShield",
        *(f"{t}{k}" for t in ("Physical", "Fire", "Cold", "Lightning", "Chaos") for k in ("HitAverage", "CritAverage")))


def pob_row(engine, lines, config, base):
    doc = base.DOC.replace('<SkillSet id="1"/>', '<SkillSet id="1">' + GEM + "</SkillSet>")
    engine.call("load_build_xml", {"xml": doc.format(nodes=""), "name": "stun"})
    for name, value in {**CONFIG, **config}.items():
        engine.call("set_config", {"name": name, "value": value})
    if lines:
        engine.call("equip_item", {"raw": "\n".join(["Rarity: RARE", "Oracle Amulet", "Lapis Amulet", *lines]), "slot": "Amulet"})
    stats = engine.call("get_stats", {"all": True})
    return {k: stats.get(k) for k in KEYS}


def pob_side(pob_root, mcp):
    sys.path.insert(0, mcp)
    import check_condition_uptime_pob as base
    from pob2mcp.engine import Pob2Engine
    out, engine, loads = {}, None, 0
    for name, (_, lines, config) in {**HEAVY, **TAKEN}.items():
        if engine is None or loads >= 12:
            engine, loads = Pob2Engine(pob_root), 0
        out[name] = pob_row(engine, lines, config, base)
        loads += 1
    return out


def fr(x):
    return Fraction(str(x))


def heavy_row(snap, name, rows, p):
    """(engine, reference) pairs of one Heavy Stun row. The hit is PoB's own."""
    level = CONFIG["enemyLevel"] if name not in HEAVY or "enemyLevel" not in HEAVY[name][2] else HEAVY[name][2]["enemyLevel"]
    hit = {t.lower(): fr(p[f"{t}HitAverage"]) for t in ("Physical", "Fire", "Cold", "Lightning", "Chaos") if p.get(f"{t}HitAverage")}
    crit = {t.lower(): fr(p[f"{t}CritAverage"]) for t in ("Physical", "Fire", "Cold", "Lightning", "Chaos") if p.get(f"{t}CritAverage")}
    inp = model.read_stats(snap, [("oracle", s, v) for s, v in rows])
    out = model.dealt(snap, inp, model.Scenario(enemy_level=level), hit, crit, fr(p["CritChance"]) / 100, Fraction(1), fr(p["Speed"]), False)
    return [("heavy_buildup_percent_per_hit", out["heavy_stun"]["per_hit"], fr(p["HeavyStunBuildupAvg"]))]


def taken_row(snap, rows, p):
    inp = model.read_stats(snap, [("oracle", s, v) for s, v in rows])
    out = model.taken(snap, inp, p["Life"], p["EnergyShield"], {"fire": 1}, 1, 0, False)
    return [("stun_threshold", out["threshold"], fr(p["StunThreshold"])), ("avoid_percent", out["avoid"], fr(p["StunAvoidChance"]))]


def close(a, b):
    return abs(a - b) <= max(abs(b), Fraction(1)) * Fraction(1, 10 ** 9)


def engine_side(snap, pob):
    rows = []
    for name, (stats, _, _) in {**HEAVY, **TAKEN}.items():
        p = pob[name]
        pairs = heavy_row(snap, name, stats, p) if name in HEAVY else taken_row(snap, stats, p)
        for key, engine, ref in pairs:
            status = "equal" if close(engine, ref) else "known" if name in KNOWN_ROWS else "different"
            rows.append({"row": name, "field": key, "engine": str(engine), "reference": str(ref), "status": status,
                         **({"note": KNOWN_ROWS[name]} if status == "known" else {})})
    # Differences the client states, not compared: durations (client 2 s Heavy Stun, 0.5 s player stun) and the halved avoidance.
    pb = pob["threshold_base"]
    rows.append({"row": "durations", "field": "heavy_stun_duration_s", "engine": str(Fraction(snap["ot"]["monster"]["base_heavy_stun_duration_ms"], 1000)),
                 "reference": str(pb["EnemyStunDuration"]), "status": "known", "note": "PoB's 0.35 s is the Light Stun; the client gives the Heavy Stun 2 s"})
    rows.append({"row": "durations", "field": "player_stun_duration_s", "engine": str(Fraction(snap["ot"]["character"]["stun_base_duration_override_ms"], 1000)),
                 "reference": str(pb["StunDuration"]), "status": "known", "note": "PoB rounds its own base up to server ticks; the client states 500 ms"})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", type=Path, required=True)
    ap.add_argument("--pob-results", type=Path)
    ap.add_argument("--pob-root")
    ap.add_argument("--mcp")
    ap.add_argument("--save-pob", type=Path)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    for k in ("snapshot", "pob_results", "save_pob", "json"):  # the PoB engine changes the working directory
        if getattr(args, k):
            setattr(args, k, getattr(args, k).resolve())
    snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
    if args.pob_results:
        pob = json.loads(args.pob_results.read_text(encoding="utf-8"))
    else:
        pob = pob_side(args.pob_root, args.mcp)
        if args.save_pob:
            args.save_pob.write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    rows = engine_side(snap, pob)
    tally = {s: sum(1 for r in rows if r["status"] == s) for s in ("equal", "known", "different")}
    for r in rows:
        if r["status"] != "equal":
            print(r["status"], r["row"], r["field"], "engine", r["engine"], "reference", r["reference"])
    print(f"compared {len(rows)} values: {tally['equal']} equal, {tally['known']} known differences, {tally['different']} different")
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 1 if tally["different"] else 0


if __name__ == "__main__":
    sys.exit(main())
