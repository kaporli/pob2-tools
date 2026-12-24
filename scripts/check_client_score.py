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
a mismatch. Scenarios are `ok`, `mismatch`, `refused` (the engine refused), `unmapped` or `skipped`; a scenario that
differs as `KNOWN` says, or is named in --allow, keeps its status prefixed `allowed:` and prints its cause.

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
from pob2opt.combat import client_build, enemy_presets, incoming
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs, modes

MULT = Fraction(3, 2) * Fraction(5, 22)  # 1.5 x 1 / 4.40: PoB normalEnemyDPSMult with the config's 1.5
TOL_EHP = 1e-9
P07 = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "P07"
SETS = (("pob", P07 / "pob-scenarios-2e216b1" / "pob_hits.json", P07 / "defence-2e216b1" / "pob_def_raw.json"),
        ("lexicon", P07 / "lexicon-2e216b1" / "pob_lex_hits.json", P07 / "lexicon-2e216b1" / "pob_lex_def.json"))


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
        entry = allow.get(r["name"])
        if r["status"] != "ok" and entry is not None and fits(entry, r):
            r["cause"], r["status"] = entry if isinstance(entry, str) else entry[2], "allowed:" + r["status"]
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


# The known differences of each scorer: {scenario: (status, what, cause)}. what: the fields that differ (mismatch), else words of the note. A
# scenario that differs in another way fails, and so does one that is on the list and agrees. The PoB records are those of 2e216b1, under
# docs/evidence/P07 (pob-scenarios-2e216b1, lexicon-2e216b1, defence-2e216b1).
_NO_BASE = "no client base"
MORNING = ("unmapped", _NO_BASE, "client Morning Star base is newer than PoB's (34 to 51 at 1.35, Sunder implicit)")
STAFF = ("unmapped", _NO_BASE, "weapon base tables differ (Wrapped Quarterstaff 7 to 12)")
SPEAR = ("unmapped", _NO_BASE, "weapon base tables differ (Hunting Spear 10 to 17)")
QUALITY = ("skipped", "quality", "build_scenario does not map a weapon with quality")
BOSS = ("refused", "no client preset", "PoB boss tier (default Boss config): no client preset")
TWO_WORN = ("refused", "two weapons worn")
BOTH = {
    **dict.fromkeys(("mace_strike_flat_phys_and_pct", "mace_strike_aspd_crit_acc", "rolling_slam_ring_added_phys", "armour_breaker_amulet_crit",
                     "boneshatter_bare", "boneshatter_heavy_swing", "armour_breaker_enemy_res_armour"), MORNING),
    **dict.fromkeys(("quarterstaff_strike", "def_spirit_misc", "mixed_05"), STAFF),
    **dict.fromkeys(("spear_stab", "mixed_07"), SPEAR),
    **dict.fromkeys(("mace_strike_phys_pct_quality20", "bow_shot_phys_flat_quality20"), QUALITY),
    **dict.fromkeys(("rolling_slam_acc_nodes_boss_default", "spark_boss_default"), BOSS),
    "sword_one_hand": ("unmapped", _NO_BASE, "weapon base tables differ (Broadsword 9 to 12 at 1.5)"),
    "rain_of_arrows_ring_amulet": ("refused", "explicit charge method", "the skill consumes charges and the scenario declares no charge method"),
    "rain_of_arrows_misc": (*TWO_WORN, "build_scenario maps the quiver in Weapon 2 to a weapon base"),
    "def_max_resists": (*TWO_WORN, "build_scenario maps the shield in Weapon 2 to a weapon base"),
    "dagger_stab": ("mismatch", ("HitChance",), "gain_accuracy_rating_equal_to_intelligence is not read: accuracy"),
}
_WEAPON = ("refused", "unsupported requirement")
_EHP = ("mismatch", ("TotalEHP",))
_LOW = ("refused", "the build has")
_COOLDOWN = "the audit compares the attack speed, PoB's value is the rate its cooldown allows; the rate of the score (Speed) agrees"
_ONE_PERCENT = ("from client build 27615557 on an Attack gains 1% of all damage as Physical (inferred, docs/specs/client-build-rules.md), which moves one "
                "rounded end of the hit by 1")
KNOWN = {
    modes.MINIMAL: {
        **BOTH,
        **dict.fromkeys(("axe_two_hand", "flail_melee"), (*_WEAPON, "skill requirement Any Martial Weapon (Guillotine Drop)")),
        **dict.fromkeys(("crossbow_shot", "def_life_mana", "mixed_06"), (*_WEAPON, "crossbow attack time (requirement gate)")),
        "spell_focus_final": ("mismatch", ("fire_hit_min_max", "cold_hit_min_max", "lightning_hit_min_max"),
                              "gain-as passive rows of another source than the skill are not read"),
        "spell_mana_arcane": ("mismatch", ("speed", "Speed", "TotalDPS"), "the cast speed of Arcane Surge is not read"),
        "def_es_evasion_armour": (*_EHP, "evasion_rating_also_reduces_physical_damage and the Sorcery Ward a passive grants are not read"),
        "mixed_09": ("mismatch", ("physical_hit_min_max", "fire_hit_min_max", "AverageHit", "AverageDamage", "TotalDPS"),
                     "the damage conversion of keystone_avatar_of_fire is not read"),
        "mixed_10": (*_EHP, "keystones that change Life are not read"),
        "mixed_11": (*_EHP, "keystones that change the defences are not read"),
        "mixed_12": ("mismatch", ("crit_chance_base", "crit_chance", "AverageHit", "AverageDamage", "TotalDPS"), "resolute_technique is not read"),
    },
    modes.STANDARD: {
        **BOTH,
        **dict.fromkeys(("axe_two_hand", "flail_melee"), ("mismatch", ("speed",), _COOLDOWN)),
        **dict.fromkeys(("crossbow_shot", "def_life_mana", "mixed_06"), (*_LOW, "the scenario wears a crossbow it lacks the Strength and Dexterity for")),
        **dict.fromkeys(("bow_shot_aspd_crit", "lightning_arrow_phys_lightning"), (*_LOW, "the scenario wears a bow it lacks the Dexterity for")),
        "spell_mana_arcane": ("mismatch", ("speed",), "the audit replays without Arcane Surge; the rate of the score (Speed) agrees"),
        "def_es_evasion_armour": (*_EHP, "the Sorcery Ward a passive grants is not read"),
        "def_immunities": (*_EHP, "PoB does not read the 200 Armour of node 25438 (docs/evidence/STANDARD-MODE)"),
        "mixed_12": (*_EHP, "PoB does not read the Critical Damage Bonus Pain Attunement gives the enemy's hits"),
    },
}


# On top of these, what only data of client build 27615557 or later changes.
SINCE_27615557 = {
    modes.MINIMAL: {},
    modes.STANDARD: {
        "flail_melee": ("mismatch", ("speed", "physical_hit_min_max"), _COOLDOWN + "; " + _ONE_PERCENT),
        **dict.fromkeys(("bow_shot_class", "ice_shot_elemental_nodes"), ("mismatch", ("physical_hit_min_max",), _ONE_PERCENT)),
    },
}


def known(scorer):
    """The list of the scorer's mode, for the client build of its damage conversion data (the snapshot the 1% is read from)."""
    mode, data = modes.STANDARD if scorer.mode else modes.MINIMAL, getattr(scorer.replay, "conversion", None)
    return {**KNOWN[mode], **(SINCE_27615557[mode] if client_build.is_new(getattr(data, "sources", None)) else {})}


def fits(entry, row):
    """Whether a row differs as its entry of `KNOWN` says. An entry of --allow is the cause alone and fits every status."""
    if isinstance(entry, str):
        return True
    status, what, _ = entry
    if row["status"] != status:
        return False
    return {f[0] for f in row["fields"] if not f[3]} == set(what) if status == "mismatch" else any(what in str(n) for n in row["notes"])


def stale(rows, allow):
    """The scenarios of the list that agree with PoB: their entry has to go."""
    return [f"{r['set']}/{r['name']}" for r in rows if r["status"] == "ok" and not isinstance(allow.get(r["name"], ""), str)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    modes.add_arguments(ap)
    ap.add_argument("--set", action="append", nargs=3, metavar=("NAME", "HITS", "DEFENCES"),
                    help="a scenario set in place of the two of docs/evidence/P07")
    ap.add_argument("--rewards", choices=("pob", "none", "all"), default="pob",
                    help="campaign rewards of the build: PoB's nine defaults, none, or the client preset")
    ap.add_argument("--allow", action="append", metavar="NAME=CAUSE", help="more scenarios with a known cause")
    ap.add_argument("--supports", choices=("v3",), help="support catalog (v3: typed-hit/8; pass its damage hash)")
    ap.add_argument("--enemy-check", action="store_true")
    ap.add_argument("--hit-rules", action="store_true", help="with the client's hit rules (#388), whole damage among them")
    ap.add_argument("--json", type=Path, help="write the rows here")
    args = ap.parse_args(argv)
    check_scorer_options.memoize()  # the option check at the end reuses the captures
    scorer = modes.of_arguments(args, args.install.resolve(), args.tools.resolve(), supports=args.supports, hit_rules=args.hit_rules)
    s = scorer.snapshots
    world = v4.make_world(s["costs"], s["profiles"], s["damage"], s["passives"], s["gear"])
    rewards = {"pob": POB_DEFAULT_REWARDS, "none": None, "all": "all"}[args.rewards]
    allow = {**known(scorer), **dict(a.split("=", 1) for a in args.allow or [])}
    rows, sets = [], args.set or SETS
    for name, hits, defs in sets:
        rows += run_set(scorer, world, name, hits, defs if defs != "-" else None, rewards, allow, {})
    for r in rows:
        r["notes"] = list(r["notes"])
    show(rows)
    print("records", content_hash([[r["set"], r["name"], r["status"], r["fields"]] for r in rows]))
    # No parity set of the minimal scorer turns it on (#316); the standard one has it on.
    option = {"status": "ok"} if scorer.mode else check_scorer_options.check(args.install.resolve(), args.tools.resolve(), "defence_stats")
    print("defence stats option", option)
    if args.enemy_check:
        enemy_check(scorer, [h for _, h, _ in sets])
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    failed = [f"{r['set']}/{r['name']}" for r in rows if r["status"] in ("mismatch", "refused", "unmapped")]
    if failed:
        raise SystemExit(f"whole-build parity failed: {failed}")
    if stale(rows, allow):
        raise SystemExit(f"known differences that are none: {stale(rows, allow)}")
    if option["status"] != "ok":
        raise SystemExit("the defence stats option does not work")


if __name__ == "__main__":
    main()
