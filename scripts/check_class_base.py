"""Audit catalog.class_base/1 against PoB 0.26.0 (2e216b1). Needs the game install; see docs/specs/class-base.md.

1. Constants: every client class has BaseMaxLife 16 and BaseMaxMana 30 (the constant terms of PoB's
   12 * Level + 16 and 4 * Level + 30), and its IntegerId equals the PoB class id of the same name in --class-stats.
2. Naked characters: every row of --class-stats (runs/base-excerpt/class_stats.json) equals
   class_base.character(class, level, rewards=PoB's default set) for Life, Mana, EnergyShield, Str, Dex, Int, Evasion, Armour and Spirit.
   Exact: PoB's rounding (floor(x + 0.5)) is part of the function. Accuracy is absent from the excerpt (no skill).
3. Unarmed weapon: PoB Data.lua 638-649 (physical 2 to 5, 6 or 8, rate 1.65), for the classes in --class-stats only (legacy client classes are listed, not compared), against the client MinDamage, MaxDamage
   and WeaponSpeed (assumed to be milliseconds per attack, so rate = round(1000 / speed, 2)).
4. --pob-hits (runs/hit-excerpt-dev/pob_hits.json): per scenario, the class and level 50 base accuracy plus the
   scenario's accuracy rows as typed-hit/5 applies them ((base + BASE) * (100 + INC) // 100, attacks only) equals
   PoB Accuracy, and the engine run with character=(class, level) gives PoB's AccuracyHitChance.
Any mismatch fails the run.
"""
import argparse
import json
from fractions import Fraction
from pathlib import Path

import check_typed_v4 as v4
import check_typed_v5 as v5
from pob_oracle import POB_DEFAULT_REWARDS
from pob2opt.catalog import (action_profiles, class_base, gear, passives, skill_conversions, skill_costs,
                             skill_timing, typed_v3)
from pob2opt.combat import modifiers
from pob2opt.combat.damage_replay import DamageReplay, HitRequest
from pob2opt.combat.encounter import Actor, Target
from pob2opt.domain.identity import content_hash

NAKED = ("Life", "Mana", "EnergyShield", "Str", "Dex", "Int", "Evasion", "Armour", "Spirit")
# PoB Data.lua 638-649, by class id: PhysicalMax. PhysicalMin is 2 and AttackRate 1.65 for all.
UNARMED_MAX = {0: 6, 1: 5, 2: 5, 3: 6, 4: 5, 6: 8, 7: 5, 8: 5, 9: 6, 10: 5, 11: 6}
POB_BASE = {"base_life": 16, "base_mana": 30}  # CalcSetup.lua 969-970 constant terms
UNARMED_MIN, UNARMED_RATE = 2, Fraction(165, 100)


def constants_failures(snapshot):
    out = []
    for row in snapshot["classes"]:
        for key, want in POB_BASE.items():
            if row[key] != want:
                out.append(f"{row['name']}: {key} {row[key]} != PoB {want}")
    return out


def naked_failures(index, rows):
    out, seen = [], set()
    for r in rows:
        name, level = r["class"], r["level"]
        cls = index.get(name)
        if cls is None:
            out.append(f"{name}: not in the client Characters table")
            continue
        if cls["integer_id"] != r["class_id"]:
            out.append(f"{name}: client IntegerId {cls['integer_id']} != PoB class id {r['class_id']}")
        mine = class_base.character(index, name, level, rewards=POB_DEFAULT_REWARDS)
        out += [f"{name} level {level} {k}: PoB {r[k]} engine {mine[k]}" for k in NAKED if r[k] != mine[k]]
        seen.add(name)
    return out, seen


def unarmed_failures(index, names):
    """Failures for the classes PoB lists; client classes PoB lacks are not compared."""
    out = []
    for name, c in sorted(index.items()):
        if name not in names or c["integer_id"] not in UNARMED_MAX:
            continue
        rate = modifiers.rnd(Fraction(1000, c["unarmed_speed"]), 2) if c["unarmed_speed"] else None
        got = (c["unarmed_min"], c["unarmed_max"], rate)
        want = (UNARMED_MIN, UNARMED_MAX[c["integer_id"]], UNARMED_RATE)
        if got != want:
            out.append(f"{name}: client unarmed (min, max, rate) {got} != PoB {want}")
    return out


def compare_accuracy(world, engine, scn, maps):
    """One PoB scenario: {"name", "status", "fields", "notes"}; fields as in check_typed_v4."""
    out = {"name": scn["name"], "fields": [], "notes": [], "evidence": []}
    try:
        args, out["notes"] = v4.build_scenario(world, scn, maps)
    except v4.Skip as exc:
        return {**out, "status": "skipped", "notes": [str(exc)]}
    except v4.Unmapped as exc:
        return {**out, "status": "unmapped", "notes": [str(exc)]}
    hit, attack = scn["pob"]["hit"], scn["pob"]["kind"] == "attack"
    char = scn["class"], scn["level"]
    req = HitRequest(0, args["skill"], args["level"], "target",
                     drain_during_action=world["rate"][args["skill"], args["level"]],
                     character=char if attack else None, enemy=args["enemy"],
                     nodes=args["nodes"], items=args["items"], supports=args["supports"])
    res = engine.run(Actor(100000), [Target("target", 10**12)], [req], 120000000, weapon_id=args["weapon_id"])
    if not res.result:
        return {**out, "status": "refused", "notes": out["notes"] + list(res.gaps)}
    b = res.hits[0].breakdown
    rows = modifiers.collect(engine._passives, engine._gear, engine._weapon_rows, args["nodes"], args["items"]).rows
    base = class_base.accuracy(engine._class, *char, rows)
    if attack:
        applied = [(n, k, v) for _, n, k, v in b.applied if n == "Accuracy"]
        b2 = modifiers.Bucket(acc_base=sum(v for _, k, v in applied if k == "BASE"),
                              acc_inc=sum(v for _, k, v in applied if k == "INC"))
        mine = b2.accuracy_exact(base)
        want = hit.get("AccuracyHitChance", hit["HitChance"])
        out["fields"].append(("hit_chance", want, b.hit_pct, want == b.hit_pct))
    else:
        mine = base
    # the client rounds the accuracy (#388), the reference truncates it
    out["fields"].append(("accuracy", hit["Accuracy"], mine, mine - hit["Accuracy"] in ((0, 1) if attack else (0,))))
    out["status"] = "ok" if all(f[3] for f in out["fields"]) else "mismatch"
    return out


def check(args):
    snapshot = class_base.capture(args.install, args.tools)
    if content_hash(snapshot) != args.class_base_hash:
        raise SystemExit("stale class base snapshot: " + content_hash(snapshot))
    index = class_base.load(snapshot, args.class_base_hash)
    failures = constants_failures(snapshot)
    stats = json.loads(args.class_stats.read_text(encoding="utf-8"))["rows"]
    naked, seen = naked_failures(index, stats)
    failures += naked + unarmed_failures(index, seen)
    print(snapshot["sources"]["steam_build"], len(snapshot["classes"]), "classes,", len(stats), "naked rows,",
          sorted(seen), "not in PoB:", sorted(set(index) - seen))
    if args.pob_hits:
        inputs = []
        for module, digest in ((skill_costs, args.cost_hash), (skill_timing, args.timing_hash),
                               (action_profiles, args.profile_hash), (typed_v3, args.damage_hash)):
            inputs.extend((module.capture(args.install, args.tools), digest))
        pas, gears = passives.capture(args.install, args.tools), gear.capture(args.install, args.tools)
        conv = skill_conversions.capture(args.install, args.tools)
        engine = DamageReplay(*inputs, passives=(pas, args.passives_hash), gear=(gears, args.gear_hash),
                              conversions=(conv, args.conversions_hash), class_base=(snapshot, args.class_base_hash))
        costs, _, _, _, profiles, _, data, _ = inputs
        world = v5.make_world(costs, profiles, data, pas, gears)
        maps = v4.parse_maps(args)
        results = [compare_accuracy(world, engine, scn, maps)
                   for scn in json.loads(args.pob_hits.read_text(encoding="utf-8"))["scenarios"]]
        allow = {n for chunk in args.allow or [] for n in chunk.split(",") if n}
        for r in results:
            if r["status"] in ("mismatch", "refused", "unmapped") and r["name"] in allow:
                r["status"] = "allowed:" + r["status"]
        v4.report(results)
        print("records", content_hash([[r["name"], r["status"], r["fields"], r["notes"]] for r in results]))
        failures += [f"scenario {r['name']}: {r['status']}" for r in results
                     if r["status"] in ("mismatch", "refused", "unmapped")]
    if failures:
        raise SystemExit("class base audit failed:\n" + "\n".join(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("install", "tools", "class-stats"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--pob-hits", type=Path)
    parser.add_argument("--allow", action="append", help="comma list of scenario names classed as PoB drift")
    for kind in ("weapon", "support", "skill"):
        parser.add_argument(f"--{kind}-map", action="append", metavar="POB_NAME=CLIENT_ID")
    for key in ("class-base", "cost", "timing", "profile", "damage", "passives", "gear", "conversions"):
        parser.add_argument("--" + key + "-hash", required=(key == "class-base"))
    ns = parser.parse_args()
    ns.install, ns.tools = ns.install.resolve(), ns.tools.resolve()
    check(ns)
