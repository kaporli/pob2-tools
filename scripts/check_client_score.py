"""Whole-build parity of `evaluation.client_score` against PoB 0.26.0 (2e216b1): expected DPS and EHP per scenario.

Each scenario of the PoB sets (hits: pob_hits.json; defences: pob_def_raw.json or pob_lex_def.json) is mapped to a Build
with check_typed_v4.build_scenario (skill, supports, weapon, items, nodes), scored on the client snapshots, and compared:

  AverageHit   PoB AverageHit             engine expected damage of one hit that lands (damage / hit chance)
  AverageDmg   PoB AverageDamage          engine expected damage of one use (hit chance and crit included)
  Speed        PoB Speed                  engine uses per second (timed replay)
  TotalDPS     PoB TotalDPS               engine dps = AverageDmg x Speed
  HitChance    PoB AccuracyHitChance      engine hit chance from the computed accuracy (class, level, Dex, rewards)
  TotalEHP     PoB TotalEHP               engine survival().ehp on the engine's own defences() and PoB's enemy hit

Tolerances follow the rounding PoB applies: stored hit ends are integers (each end within 1/2, so AverageHit within
1/2 x damage types x crit multiplier), attack speed is rounded to two places (0.01 per second), spell time is ceiled to a
microsecond (1e-5 relative). DPS is bounded by the two. EHP must agree to 1e-9 relative. A scenario outside the tolerance is
a mismatch. Scenarios are `ok`, `mismatch`, `refused` (the engine refused), `unmapped` or `skipped`; a scenario named in
--allow keeps its status prefixed `allowed:` and prints its cause.

PoB's enemy configuration is oracle input here, never engine data: the scenario's enemy armour, evasion and resistances,
and the enemy hit (level damage x 1.5 x 1 / 4.40, chaos / 2.5, 5% crit, 700 ms, ConfigOptions.lua). The level damage, accuracy,
armour and evasion come from the client monster table. --enemy-check compares the table with PoB's enemy of every scenario
without an armour or evasion override.

The scorer is the standard one (`evaluation/modes.py`). The older records name the hashes of the minimal scorer, which any hash flag or
`--mode minimal` chooses; `scripts/check_standard_mode.py` shows the two side by side.
"""
import argparse
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

import check_defences
import check_scorer_options
import check_typed_v4 as v4
from pob_oracle import POB_DEFAULT_REWARDS
from pob2opt.combat import enemy_presets, incoming
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs, modes

MULT = Fraction(3, 2) * Fraction(5, 22)  # 1.5 x 1 / 4.40: PoB normalEnemyDPSMult with the config's 1.5
TOL_EHP = 1e-9


def pob_enemy_hit(preset, rules):
    """PoB's default enemy hit for a level (oracle): rounded base per type, chaos / 2.5, 5% crit, 700 ms."""
    base = incoming.pob_round(float(preset.stats.damage) * 1.5 * (1 / 4.40))
    damage = tuple((t, base) for t in incoming.TYPES if t != "chaos") + (("chaos", incoming.pob_round(base / 2.5)),)
    return incoming.Hit(damage, preset.stats.accuracy, 5, rules.monster_crit_bonus, (), 0, 1 / 0.7)


def load_defences(path):
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if "results" in doc:
        return {r["name"]: r["out"] for r in doc["results"]}
    return {r["name"]: r["pob_def"] for r in doc["scenarios"]}


def tolerance(hit, attack):
    types = sum(1 for t in v4.TYPES if hit.get(f"{t.capitalize()}StoredHitMax"))
    mult = max(hit.get("CritMultiplier") or 1, 1)
    d_hit = 0.5 * max(types, 1) * mult
    d_speed = v4.TOL_ATTACK_SPEED if attack else v4.TOL_CAST_SPEED * hit["Speed"]
    chance = hit.get("AccuracyHitChance", hit["HitChance"]) / 100
    return d_hit, d_speed, d_hit * chance * hit["Speed"] + hit["AverageDamage"] * d_speed


def fields(scn, hit, pob_def, sc):
    attack = scn["pob"]["kind"] == "attack"
    d_hit, d_speed, d_dps = tolerance(hit, attack)
    chance = hit.get("AccuracyHitChance", hit["HitChance"])
    avg_hit = float(sc.average_hit) if sc.average_hit is not None else None
    f = [("AverageHit", hit["AverageHit"], avg_hit, abs(hit["AverageHit"] - avg_hit) <= d_hit),
         ("AverageDamage", hit["AverageDamage"], float(sc.damage), abs(hit["AverageDamage"] - float(sc.damage)) <= d_hit),
         ("Speed", hit["Speed"], float(sc.rate), abs(hit["Speed"] - float(sc.rate)) <= d_speed),
         ("TotalDPS", hit["TotalDPS"], float(sc.dps), abs(hit["TotalDPS"] - float(sc.dps)) <= d_dps),
         ("HitChance", chance, sc.hit_pct, chance == sc.hit_pct)]
    if pob_def is not None and "TotalEHP" in pob_def:
        ehp, want = sc.survival["ehp"], pob_def["TotalEHP"]
        f.append(("TotalEHP", want, ehp, abs(ehp - want) <= TOL_EHP * abs(want)))
    return f


def rel(a, b):
    return None if not a else (b - a) / a


def run_set(scorer, world, name, hits, defs, rewards, allow, maps):
    doc = json.loads(Path(hits).read_text(encoding="utf-8"))
    pob_defs = load_defences(defs) if defs else {}
    rows = []
    for scn in doc["scenarios"]:
        row = {"set": name, "name": scn["name"], "kind": scn["pob"]["kind"], "fields": [], "notes": [], "coverage": None}
        try:
            args, row["notes"] = v4.build_scenario(world, scn, maps)
        except v4.Skip as exc:
            rows.append({**row, "status": "skipped", "notes": [str(exc)]})
            continue
        except v4.Unmapped as exc:
            rows.append({**row, "status": "unmapped", "notes": [str(exc)]})
            continue
        items = tuple(args["items"])
        build = cs.Build(scn["class"], scn["level"], args["skill"], args["level"], tuple(args["nodes"]), items,
                         tuple(args["supports"]), rewards)
        e = scn["pob"]["enemy"]
        level = e["level"]
        if e.get("is_boss") != "None":
            rows.append({**row, "status": "refused", "notes": [f"PoB enemy tier {e.get('is_boss')!r}: no client preset"]})
            continue
        if level not in scorer.monsters:
            rows.append({**row, "status": "unmapped", "notes": [f"enemy level {level} not in the client table"]})
            continue
        preset = enemy_presets.natural(scorer.monsters, scorer.rules, level)
        enemy = cs.EnemyProfile("pob scenario enemy", args["enemy"], pob_enemy_hit(preset, scorer.rules), 10.0, level)
        sc = scorer.score(build, enemy)
        row["level"] = level
        if sc.status == "scored":
            row.update(coverage=float(sc.coverage), digest=sc.digest, ranked=sc.ranked,
                       unread=len(sc.refused) + len(sc.partial), unapplied=len(sc.unapplied),
                       unapplied_rows=[list(u[:2]) + [u[4]] for u in sc.unapplied][:20])
        if sc.status != "scored":
            rows.append({**row, "status": "refused", "notes": row["notes"] + list(sc.reasons)})
            continue
        ends = v4.compare_scenario(world, scorer.replay, scn, maps)  # the audited per-end fields (back-solved accuracy)
        row["fields"] = [f for f in ends["fields"] if f[0] != "hit_chance"] + fields(scn, scn["pob"]["hit"],
                                                                                       pob_defs.get(scn["name"]), sc)
        row["dps"] = (scn["pob"]["hit"]["TotalDPS"], float(sc.dps), rel(scn["pob"]["hit"]["TotalDPS"], float(sc.dps)))
        if pob_defs.get(scn["name"]) and "TotalEHP" in pob_defs[scn["name"]]:
            want = pob_defs[scn["name"]]["TotalEHP"]
            row["ehp"] = (want, sc.survival["ehp"], rel(want, sc.survival["ehp"]))
        bad = [x for x in row["fields"] if not x[3]]
        row["status"] = "mismatch" if bad else "ok"
        if bad:
            row["notes"] += [f"engine unapplied: {[u[:2] + (u[4],) for u in sc.unapplied][:6]}",
                             f"engine refused: {list(sc.refused)[:4]}"]
        rows.append(row)
    for r in rows:
        if r["status"] != "ok" and r["name"] in allow:
            r["cause"], r["status"] = allow[r["name"]], "allowed:" + r["status"]
    return rows


def show(rows):
    for r in rows:
        line = f"{r['status']:>20}  {r['set']}/{r['name']}"
        if r.get("dps"):
            line += f"  dps PoB {r['dps'][0]:.4f} engine {r['dps'][1]:.4f} ({r['dps'][2]:+.4%})"
        if r.get("ehp"):
            line += f"  ehp PoB {r['ehp'][0]:.4f} engine {r['ehp'][1]:.4f} ({r['ehp'][2]:+.2e})"
        if r.get("coverage") is not None:
            line += f"  coverage {r['coverage']:.3f}"
        print(line)
        for n in r["notes"]:
            print(f"{'':>22}note: {n}")
        for name, pob, mine, ok in r["fields"]:
            if not ok:
                print(f"{'':>22}{name}: PoB {pob} engine {mine}")
        if r.get("cause"):
            print(f"{'':>22}cause: {r['cause']}")
    print(dict(Counter(r["status"] for r in rows)))
    ehp = [r for r in rows if r.get("ehp") and abs(r["ehp"][2]) <= TOL_EHP]
    print(f"TotalEHP equal to 1e-9 on {len(ehp)} scenarios; enemy levels {sorted({r['level'] for r in ehp})}")
    ranked = [r for r in rows if r.get("ranked")]
    print(f"ranked (coverage at least the threshold): {len(ranked)} of {sum(1 for r in rows if r.get('coverage') is not None)} scored")


def enemy_check(scorer, sets):
    """Client monster table against PoB's enemy of every scenario that does not override armour or evasion."""
    same = differ = 0
    for hits in sets:
        for scn in json.loads(Path(hits).read_text(encoding="utf-8"))["scenarios"]:
            e, cfg = scn["pob"]["enemy"], scn.get("config") or {}
            if "enemyArmour" in cfg or "enemyEvasion" in cfg or e["level"] not in scorer.monsters:
                continue
            m = scorer.monsters[e["level"]]
            if (m.armour, m.evasion) == (e["Armour"], e["Evasion"]):
                same += 1
            else:
                differ += 1
                print(f"enemy differs {scn['name']} level {e['level']}: PoB armour {e['Armour']} evasion {e['Evasion']}, "
                      f"client {m.armour} {m.evasion}")
    print(f"enemy check: {same} scenarios equal, {differ} differ")


# Known causes by scenario name (the pinned READMEs: pob-scenarios-2e216b1 and lexicon-2e216b1 under typed-hit/6, defence-2e216b1).
MORNING = "client Morning Star base is newer than PoB's (34 to 51 at 1.35, Sunder implicit)"
GAIN = "stat refused or unapplied (see engine notes): open subject, no consumer, or conditional row"
CAUSES = {n: MORNING for n in ("mace_strike_flat_phys_and_pct", "mace_strike_aspd_crit_acc", "rolling_slam_ring_added_phys",
                               "armour_breaker_amulet_crit", "boneshatter_bare", "boneshatter_heavy_swing",
                               "armour_breaker_enemy_res_armour")}
CAUSES.update({
    "mace_strike_phys_pct_quality20": "item quality is not modeled",
    "bow_shot_phys_flat_quality20": "item quality is not modeled",
    "rain_of_arrows_ring_amulet": "manual gem gate (#221)",
    "sword_one_hand": "weapon base tables differ (Broadsword 9 to 12 at 1.5)",
    "spear_stab": "weapon base tables differ (Hunting Spear 10 to 17)",
    "quarterstaff_strike": "weapon base tables differ (Wrapped Quarterstaff 7 to 12)",
    "def_spirit_misc": "weapon base tables differ (Wrapped Quarterstaff)",
    "mixed_05": "weapon base tables differ (Wrapped Quarterstaff)",
    "mixed_07": "weapon base tables differ (Hunting Spear)",
    "axe_two_hand": "skill requirement Any Martial Weapon refused (Guillotine Drop)",
    "flail_melee": "skill requirement Any Martial Weapon refused (Guillotine Drop)",
    "crossbow_shot": "crossbow attack time is not modeled (requirement gate)",
    "def_life_mana": "crossbow attack time is not modeled (requirement gate)",
    "mixed_06": "crossbow attack time is not modeled (requirement gate)",
    "def_max_resists": "build_scenario maps a shield in Weapon 2 to a weapon base (two weapons worn)",
    "rain_of_arrows_misc": "manual gem gate (#221)",
    "spell_focus_final": "non-skill gain-as passive rows have no consumer (PoB fire and cold hit ends 0 to 1)",
    "spell_mana_arcane": "Arcane Surge cast speed (open subject base_should_have_arcane_surge_from_stat)",
    "mixed_09": "keystone_avatar_of_fire (open subject): damage conversion not modeled",
    "mixed_10": "keystones (open subjects) change life and damage; coverage below the threshold",
    "mixed_11": "keystones (open subjects) change the defences; coverage below the threshold",
    "mixed_12": "resolute_technique (open subject): crit chance 0; coverage below the threshold",
    "dagger_stab": "gain_accuracy_rating_equal_to_intelligence (open subject): accuracy",
    "def_es_evasion_armour": "evasion_rating_also_reduces_physical_damage (conditional row, 1 of 13): EHP; coverage 0.923 is above the threshold",
    "rolling_slam_acc_nodes_boss_default": "PoB boss tier (default Boss config): no client preset",
    "spark_boss_default": "PoB boss tier (default Boss config): no client preset",
})


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    modes.add_arguments(ap)
    ap.add_argument("--set", action="append", nargs=3, metavar=("NAME", "HITS", "DEFENCES"), required=True)
    ap.add_argument("--rewards", choices=("pob", "none", "all"), default="pob",
                    help="campaign rewards of the build: PoB's nine defaults, none, or the client preset")
    ap.add_argument("--allow", action="append", metavar="NAME=CAUSE", help="more scenarios with a known cause")
    ap.add_argument("--supports", choices=("v3",), default="v3", help="support catalog (v3: typed-hit/8; pass its damage hash)")
    ap.add_argument("--enemy-check", action="store_true")
    ap.add_argument("--hit-rules", action="store_true", help="with the client's hit rules (#388), whole damage among them")
    ap.add_argument("--json", type=Path, help="write the rows here")
    args = ap.parse_args(argv)
    check_scorer_options.memoize()  # the option check at the end reuses the captures
    scorer = modes.of_arguments(args, args.install.resolve(), args.tools.resolve(), supports=args.supports, hit_rules=args.hit_rules)
    s = scorer.snapshots
    world = v4.make_world(s["costs"], s["profiles"], s["damage"], s["passives"], s["gear"])
    rewards = {"pob": POB_DEFAULT_REWARDS, "none": None, "all": "all"}[args.rewards]
    allow = {**CAUSES, **dict(a.split("=", 1) for a in args.allow or [])}
    rows = []
    for name, hits, defs in args.set:
        rows += run_set(scorer, world, name, hits, defs if defs != "-" else None, rewards, allow, {})
    for r in rows:
        r["notes"] = list(r["notes"])
    show(rows)
    print("records", content_hash([[r["set"], r["name"], r["status"], r["fields"]] for r in rows]))
    # No parity set of the minimal scorer turns it on (#316); the standard one has it on.
    option = {"status": "ok"} if scorer.mode else check_scorer_options.check(args.install.resolve(), args.tools.resolve(), "defence_stats")
    print("defence stats option", option)
    if args.enemy_check:
        enemy_check(scorer, [h for _, h, _ in args.set])
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    failed = [f"{r['set']}/{r['name']}" for r in rows if r["status"] in ("mismatch", "refused", "unmapped")]
    if failed:
        raise SystemExit(f"whole-build parity failed: {failed}")
    if option["status"] != "ok":
        raise SystemExit("the defence stats option does not work")


if __name__ == "__main__":
    main()
