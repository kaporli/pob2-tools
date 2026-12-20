"""Audit typed-hit/6: weapon-class rows and gear rows from the client stat lexicon, on top of typed-hit/5.

Needs a catalog.gear_mods/2 snapshot (`python -m pob2opt.catalog.gear --install $game --tools $tools`) next to the
catalog.skill_conversions/2 snapshot. The rule is selected by the gear snapshot.
Everything else is as in check_typed_v5.py, which this script reuses.

1. Pinned records: the scenario set of the retired typed-hit/4 audit and the conversion rows run on a /6 engine whose passives and gear are
   pinned to the old stat list (check_typed_v4.PINNED), and equal the independent recomputation. The first line is the
   typed-hit/5 digest: /6 changes none of those results. Regression: every level and part outside the conversion
   snapshot equals typed-hit/3.
2. Weapon-class scenarios: one scenario per weapon-class stat on a passive node (its value and text are the client's, the
   node is a one-stat copy of the first real node carrying it) or on a single-stat gear mod, for every client weapon
   class with a modeled skill, and for a spell. The expected result is the same scenario with the stat replaced by its
   class-free twin (damage, attack speed, critical multiplier, accuracy) when the independent weapon flag table says the
   weapon has every flag the stat names, and with no stat otherwise. Attack and spell, matching and non-matching weapons.
   The table's one or two hands is checked against the client's `two_slots`. Its records have their own digest.
3. Gear lexicon: the hand-table stats on item mods (the 58 of the gear table) give the same rows from the lexicon as from
   the hand table (check_client_stats.gear_measure), apart from PoB's `Hit` tag on one stat.
4. --pob-hits: the PoB scenarios under /6 with the full lexicon on passives and gear. --targets adds the coverage per
   target stat, --detail prints each target's status and the scenarios behind it.
"""
import argparse
import json
from collections import Counter
from pathlib import Path

import check_client_stats
import check_typed_v4 as v4
import check_typed_v5 as v5
import lexicon_targets
from pob2opt.chayula.client import read_tables
from pob2opt.catalog import action_profiles, client_constants, gear, passives, skill_conversions, skill_costs, skill_timing, typed_v3
from pob2opt.combat.damage_replay import DamageReplay
from pob2opt.domain.identity import content_hash

# Independent weapon flag table (PoB Data.lua 616-637 weaponTypeInfo, CalcActiveSkill.lua 336-372): client class ->
# (class flag, hands, melee or ranged).
CLASSES = {
    "Bow": ("Bow", 2, "R"), "Crossbow": ("Crossbow", 2, "R"), "Claw": ("Claw", 1, "M"), "Dagger": ("Dagger", 1, "M"),
    "Spear": ("Spear", 1, "M"), "Flail": ("Flail", 1, "M"), "Warstaff": ("Staff", 2, "M"), "Wand": ("Wand", 1, "R"),
    "One Hand Axe": ("Axe", 1, "M"), "Two Hand Axe": ("Axe", 2, "M"), "One Hand Mace": ("Mace", 1, "M"),
    "Two Hand Mace": ("Mace", 2, "M"), "One Hand Sword": ("Sword", 1, "M"), "Two Hand Sword": ("Sword", 2, "M"),
    "Talisman": ("Talisman", 2, "M"),
}
# weapon-class stat -> (class-free twin in the pinned list, flags the stat names).
_FLAG = {"axe": "Axe", "dagger": "Dagger", "spear": "Spear", "sword": "Sword", "bow": "Bow", "quarterstaff": "Staff",
         "crossbow": "Crossbow", "flail": "Flail"}
WEAPON_STATS = {}
for _c, _f in _FLAG.items():
    if _c != "crossbow" and _c != "flail":
        WEAPON_STATS[f"{_c}_attack_speed_+%"] = ("attack_speed_+%", {_f})
    if _c not in ("quarterstaff",):
        WEAPON_STATS[f"{_c}_damage_+%"] = ("damage_+%", {_f})
    if _c in ("bow", "crossbow", "spear", "quarterstaff"):
        WEAPON_STATS[f"{_c}_critical_strike_multiplier_+"] = ("base_critical_strike_multiplier_+", {_f})
WEAPON_STATS["critical_strike_multiplier_with_dagger_+"] = ("base_critical_strike_multiplier_+", {"Dagger"})
WEAPON_STATS["bow_accuracy_rating_+%"] = ("accuracy_rating_+%", {"Bow"})
for _h, _n in ((("Weapon1H",), "one_handed"), (("Weapon2H",), "two_handed")):
    WEAPON_STATS[f"damage_+%_with_{_n}_weapons"] = ("damage_+%", set(_h))
    WEAPON_STATS[f"damage_+%_with_{_n}_melee_weapons"] = ("damage_+%", {*_h, "WeaponMelee"})
    WEAPON_STATS[f"{_n}_melee_accuracy_rating_+%"] = ("accuracy_rating_+%", {*_h, "WeaponMelee"})
WEAPON_STATS["one_handed_attack_speed_+%"] = ("attack_speed_+%", {"Weapon1H"})
WEAPON_STATS["one_handed_melee_attack_speed_+%"] = ("attack_speed_+%", {"Weapon1H", "WeaponMelee"})
WEAPON_STATS["melee_accuracy_rating_+%"] = ("accuracy_rating_+%", {"WeaponMelee"})
del _c, _f, _h, _n


def flags_of(class_id):
    flag, hands, reach = CLASSES[class_id]
    return {flag, f"Weapon{hands}H", "WeaponMelee" if reach == "M" else "WeaponRanged"}


def check_hands(data):
    """The table's one or two hands equals the client's `two_slots` of every class a skill allows."""
    for req in data["requirements"]:
        for choice in req["allowed"]:
            if choice["class_id"] in CLASSES and (CLASSES[choice["class_id"]][1] == 2) != choice["two_slots"]:
                raise ValueError(f"{choice['class_id']}: hands differ from the client")


def class_skills(world, engine, skip):
    """{client weapon class: (skill, level, weapon id)}: the first modeled attack with a plain weapon of the class.

    skip: the levels with conversion rows (the recomputation here has none)."""
    out = {}
    for (eid, level), lv in sorted(world["levels"].items()):
        tags = world["tags"][eid]
        if "Attack" not in tags or "Hit" not in tags or lv["additional_sets"] or (eid, level, 1) in skip:
            continue
        for weapon in v4.weapon_options(world, eid):
            cls = world["weapons"][weapon]["class_id"]
            if cls in CLASSES and cls not in out:
                scn = {"name": "probe", "skill": eid, "level": level, "weapon_id": weapon, "nodes": [], "items": [],
                       "accuracy": v4.ACCURACY, "enemy": {"armour": v4.ARMOUR, "evasion": v4.EVASION,
                                                          "resistances": {t: v4.RESIST for t in v4._E}}}
                if v4.run(engine, world, scn).result:
                    out[cls] = (eid, level, weapon)
    return out


def carriers(world):
    """{stat: ("node", graph id, value) or ("mod", mod id, value)} for the weapon-class stats, passives first."""
    out = {}
    for g in sorted(world["nodes"]):
        for stat, value in world["nodes"][g]["stats"]:
            if stat in WEAPON_STATS:
                out.setdefault(stat, ("node", g, value))
    for mid in sorted(world["mods"]):
        entry = world["mods"][mid]
        if not entry["granted"] and len(entry["stats"]) == 1 and entry["stats"][0][0] in WEAPON_STATS:
            out.setdefault(entry["stats"][0][0] + ":mod", ("mod", mid, entry["stats"][0][1][1]))
    return out


def weapon_world(pas, stats):
    """Passive snapshot reduced to one-stat copies of the carrier nodes (graph ids 1, 2, ...), hashed for the engine.

    Returns (snapshot, hash, stats with the copies' ids)."""
    nodes, texts, out = [], {}, {}
    for key, (kind, carrier, value) in sorted(stats.items()):
        if kind != "node":
            out[key] = (kind, carrier, value)
            continue
        real = next(n for n in pas["nodes"] if n["graph_id"] == carrier)
        nodes.append({**real, "graph_id": len(nodes) + 1, "stats": [[key, value]]})
        texts[key] = pas["stat_text"][key]
        out[key] = (kind, len(nodes), value)
    snap = {**pas, "nodes": nodes, "stat_text": texts}
    return snap, content_hash(snap), out


def weapon_scenarios(world, engine6, classes, spell, stats):
    """Run every (stat, class) pair on the pinned-plus-weapon engine. Returns (counts, records)."""
    counts, records = Counter(), []
    enemy = {"armour": v4.ARMOUR, "evasion": v4.EVASION, "resistances": {t: v4.RESIST for t in v4._E}}
    runs = [(c, *classes[c]) for c in sorted(classes)] + [("spell", *spell)]
    for key, (kind, carrier, value) in sorted(stats.items()):
        stat = key.split(":")[0]
        twin, needs = WEAPON_STATS[stat]
        for cls, eid, level, weapon in runs:
            attack = cls != "spell"
            applies = attack and needs <= flags_of(cls)
            scn = {"name": f"{kind}:{key}:{cls}", "skill": eid, "level": level, "weapon_id": weapon, "accuracy": v4.ACCURACY,
                   "enemy": enemy, "nodes": [], "items": []}
            if kind == "node":
                scn["nodes"] = [carrier]
                nodes = {carrier: {"stats": [(twin, value)] if applies else []}}
                world2 = {**world, "nodes": nodes}
            else:
                entry = world["mods"][carrier]
                scn["items"] = [{"slot": "Ring 1", "base_id": "ring", "mods": [{"mod_id": carrier, "values": [value]}]}]
                twinned = {**entry, "stats": [[twin, entry["stats"][0][1]]] if applies else []}
                world2 = {**world, "mods": {**world["mods"], carrier: twinned}}
            record = v4.compare(world2, engine6, scn)
            b = v4.run(engine6, world, scn).hits[0].breakdown
            if bool(b.applied) != applies:
                raise ValueError(f"{scn['name']}: the row is {'applied' if b.applied else 'unapplied'}, expected "
                                 f"{'applied' if applies else 'unapplied'}")
            if not applies and not any(u[4].startswith("weapon class: needs") for u in b.unapplied):
                raise ValueError(f"{scn['name']}: no weapon class reason in {b.unapplied}")
            records.append(record + [stat, cls, applies])
            counts["applied" if applies else "unapplied"] += 1
            counts["spell" if not attack else "attack"] += 1
    return counts, records


def check_gear_lexicon(gears2):
    """The hand-table stats on items: lexicon rows equal the hand rows. Returns the measure of gear_measure."""
    data = {"stats": {s: v["row"] for s, v in gears2["stat_text"].items()},
            "text": {s: v["entry"] for s, v in gears2["stat_text"].items()}}
    item_stats = {s for m in gears2["mods"] for s, _ in m["stats"]}
    return check_client_stats.gear_measure(data, item_stats)


def detail(cov, final, targets):
    """One line per target stat: its class, the reason and the scenarios behind it."""
    for stat in sorted(targets):
        runs = [(s, c, w) for s, c, w in cov.get(stat, []) if c == final[stat]]
        why = sorted({w for _, _, w in runs} - {""})
        print(f"target {stat}: {final[stat]}{' (' + why[0] + ')' if why else ''} [{', '.join(sorted({s for s, _, _ in runs}))}]")


def check(args):
    constants = client_constants.capture_pinned(args.install, args.tools, args.constants_hash)
    inputs = []
    for module, digest in ((skill_costs, args.cost_hash), (skill_timing, args.timing_hash),
                           (action_profiles, args.profile_hash), (typed_v3, args.damage_hash)):
        inputs.extend((module.capture(args.install, args.tools), digest))
    pas = passives.capture(args.install, args.tools)
    gears2 = gear.capture(args.install, args.tools)
    costs, _, _, _, profiles, _, data, _ = inputs
    check_hands(data)
    snap = skill_conversions.capture(args.install, args.tools)
    mine = (snap, args.conversions_hash)
    pinned = dict(passives=(pas, args.passives_hash, v4.PINNED), gear=(gears2, args.gear_hash, v4.PINNED))
    full = dict(passives=(pas, args.passives_hash), gear=(gears2, args.gear_hash))
    # The regression engines (typed-hit/3 and /6) read the snapshot without its supports; the PoB scenarios (typed-hit/8) read it whole.
    bare = {**data, "supports": []}
    bare_inputs = inputs[:-2] + [bare, content_hash(bare)]
    engine3 = DamageReplay(*bare_inputs, constants=constants)
    engine6 = DamageReplay(*bare_inputs, **pinned, constants=constants, conversions=mine)
    engine6_full = DamageReplay(*inputs, **full, constants=constants, conversions=mine)
    if engine6._rule != "typed-hit/6" or engine6_full._rule != "typed-hit/8":
        raise ValueError("the gear snapshot did not select typed-hit/6, or the supports typed-hit/8")
    world = v5.make_world(costs, profiles, data, pas, gears2)
    skip = {(r["effect_id"], r["level"], r["part"]) for r in snap["rows"] if r["stats"]}
    levels = []
    for row in costs["levels"]:
        lv = world["levels"].get((row["effect_id"], row["level"]))
        if lv is None:
            continue
        options = v4.weapon_options(world, row["effect_id"])
        levels += [(row["effect_id"], row["level"], p, options[0] if options else None)
                   for p in range(1, 2 + lv["additional_sets"])]
    stats = v5.regression(engine3, engine6, world, levels, skip)
    v4_stats, records = v4.audit(engine3, engine6, world, [])
    conv_stats, conv_records = v5.audit_conversions(engine6, world, snap,
                                                    read_tables(args.install, args.tools, typed3=True)[-1]["tables"])
    stats += v4_stats
    print(data["sources"]["steam_build"], len(conv_records), dict(stats), dict(conv_stats),
          content_hash(records + conv_records))

    # Weapon-class scenarios: one-stat passive copies and single-stat gear mods, full stat text.
    carried = carriers(world)
    wsnap, whash, carried = weapon_world(pas, carried)
    weapon_pin = v4.PINNED | set(WEAPON_STATS)
    engine_w = DamageReplay(*inputs, passives=(wsnap, whash, weapon_pin), gear=(gears2, args.gear_hash, weapon_pin),
                            constants=constants, conversions=mine)
    classes = class_skills(world, engine_w, skip)
    spell = v4.pick(world, engine_w, False)
    wworld = {**world, "nodes": {n["graph_id"]: n for n in wsnap["nodes"]}}
    counts, wrecords = weapon_scenarios(wworld, engine_w, classes, spell, carried)
    print("weapon-class scenarios", len(wrecords), len(carried), "stats", len(classes), "classes", dict(counts),
          content_hash(wrecords))

    measure = check_gear_lexicon(gears2)
    print(f"gear: hand table {measure['table']} stats, {measure['on items']} on items: lexicon reproduces "
          f"{measure['same']} exactly, {measure['hit only']} differ by the Hit tag only, differs {measure['differs']}")
    if measure["differs"]:
        raise SystemExit("gear lexicon rows differ from the hand table")
    print("typed-hit/6 digest", content_hash([content_hash(records + conv_records), content_hash(wrecords),
                                              measure["same"], measure["hit only"]]))
    if args.pob_hits:
        allow = {n for chunk in args.allow or [] for n in chunk.split(",") if n}
        doc = json.loads(args.pob_hits.read_text(encoding="utf-8"))
        results, failed = v4.compare_pob(world, engine6_full, doc, v4.parse_maps(args), allow)
        v4.report(results)
        if args.targets:
            targets = lexicon_targets.load_targets(args.targets)
            cov = v4.hit_coverage(world, engine6_full, doc, v4.parse_maps(args))
            final = lexicon_targets.summarize("hit", cov, targets)
            if args.detail:
                detail(cov, final, targets)
        if failed:
            raise SystemExit(f"PoB scenario comparison failed: {failed}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("install", "tools"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--pob-hits", type=Path)
    parser.add_argument("--targets", type=Path, help="targets.json of the lexicon set: report coverage per target stat")
    parser.add_argument("--detail", action="store_true", help="with --targets: print every target's status and scenarios")
    parser.add_argument("--allow", action="append", help="comma list of scenario names classed as PoB drift")
    for kind in ("weapon", "support", "skill"):
        parser.add_argument(f"--{kind}-map", action="append", metavar="POB_NAME=CLIENT_ID")
    for key in ("cost", "timing", "profile", "damage", "passives", "gear", "conversions", "constants"):
        parser.add_argument("--" + key + "-hash", required=True)
    check(parser.parse_args())
