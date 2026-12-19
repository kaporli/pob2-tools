"""Audit typed-hit/5: skill damage conversion and gain-as on top of typed-hit/4.

Needs a catalog.skill_conversions/2 snapshot (`python -m pob2opt.catalog.skill_conversions --install $game
--tools $tools`). Everything else is as in check_typed_v4.py, which this script reuses.

1. Regression: every level and part outside the conversion snapshot equals typed-hit/3 under /5, and
   typed-hit/4 (given the same snapshot as a /1 view) still refuses every row in it.
2. Area flag: every level and part's `area` equals "the set holds is_area_damage", read from the raw tables
   (implicit, or nonzero constant, per-level or additional stat; the set's own stats only, as PoB's baseFlags).
3. Conversion rows: each row with no refused stat runs under /5 (an attack with the first plain weapon,
   or a spell, no nodes or items). The stat values are read from the raw client tables (constant, implicit,
   per-level and additional stats of the level's and part's sets, summed), not from the snapshot, and must
   equal the snapshot's. The expected ranges are recomputed from the stat ids with a separate parser and arithmetic (whole-percent matrices, PoB 74-107, 156-190, 2631-2709, 4381-4390), then
   hit chance, crit and mitigation as in check_typed_v4.expect. Ranges, before and after must be equal.
   The engine's modeled or refused split must equal the independent stat grammar.
4. --pob-hits: the same PoB scenarios as check_typed_v4.py under /5. Conversion scenarios
   (ice_shot_elemental_nodes, lightning_arrow_phys_lightning, lightning_arrow_conc_area) must match within
   the v4 tolerances (each damage end within 1/2).
"""
import argparse
import json
import re
from collections import Counter
from fractions import Fraction
from pathlib import Path

import check_typed_v4 as v4
from pob2opt.chayula.client import read_tables
from pob2opt.catalog import action_profiles, client_constants, gear, passives, skill_conversions, skill_costs, skill_timing, typed_v3
from pob2opt.combat.damage_replay import DamageReplay
from pob2opt.domain.identity import content_hash

TYPES = ("physical", "lightning", "cold", "fire", "chaos")
_T = "(physical|lightning|cold|fire|chaos)"
CONVERT = re.compile(rf"^(?:active_skill_base|skill)_{_T}_damage_%_to_convert_to_{_T}$")
GAIN_ALL = re.compile(rf"^(?:active_skill_base|non_skill_base)_all_damage_%_to_gain_as_{_T}$")
GAIN_ONE = re.compile(rf"^(?:active_skill_base_|non_skill_base_)?{_T}_damage_%_to_(?:gain|add)_as_{_T}$")


def grammar(stat):
    """('convert', from, to) or ('gain', from or None, to) for a modeled stat id, else None."""
    if m := CONVERT.match(stat):
        return ("convert", m[1], m[2])
    if m := GAIN_ALL.match(stat):
        return ("gain", None, m[1])
    if m := GAIN_ONE.match(stat):
        return ("gain", m[1], m[2])
    return None


def half_up(x):
    return Fraction(int((Fraction(x) + Fraction(1, 2)) // 1))


def convert(base, stats):
    """Ranges {type: (min, max)} after conversion and gain-as, from {stat id: value} and base ranges.

    Whole-percent matrices: conversions are scaled to 100 when they exceed it, rounded to whole percent;
    gain-as is read per source type from the pre-conversion base, as PoB does.
    """
    conv = {f: {t: Fraction(0) for t in TYPES} for f in TYPES}
    gain = {f: {t: Fraction(0) for t in TYPES} for f in TYPES}
    for stat, value in stats.items():
        kind, src, dst = grammar(stat)
        if kind == "convert":
            conv[src][dst] += value
        else:
            for f in ([src] if src else TYPES):
                gain[f][dst] += value
    keep = {}
    for f in TYPES:
        row = {t: max(v, 0) for t, v in conv[f].items()}
        total = sum(row.values())
        if total > 100:
            row = {t: v * 100 / total for t, v in row.items()}
        row = {t: half_up(v) for t, v in row.items()}
        conv[f] = {t: v / 100 for t, v in row.items()}
        keep[f] = 1 - min(sum(row.values()) / 100, 1)
        gain[f] = {t: max(v, 0) / 100 for t, v in gain[f].items()}
    out = {t: [Fraction(0), Fraction(0)] for t in TYPES}
    for end in (0, 1):
        b = {t: Fraction(base.get(t, (0, 0))[end]) for t in TYPES}
        inflow = {t: sum(b[f] * conv[f][t] for f in TYPES) for t in TYPES}
        for t in TYPES:
            gained = sum((b[f] * keep[f] + inflow[f]) * gain[f][t] for f in TYPES)
            out[t][end] = b[t] * keep[t] + inflow[t] + gained
    return {t: tuple(v) for t, v in out.items() if v[0] or v[1]}


def make_world(costs, profiles, data, pas, gears):
    world = v4.make_world(costs, profiles, data, pas, gears)
    world["parts"] = {(r["effect_id"], r["level"], r["part"]): r for r in data["parts"]}
    return world


def base_ranges(world, scn):
    """Unconverted ranges of a level or part: weapon ranges or the spell, times the multiplier."""
    eid, level, part = scn["skill"], scn["level"], scn.get("part", 1)
    row = world["levels"][eid, level] if part == 1 else world["parts"][eid, level, part]
    mult = Fraction(row["multiplier_bp"], 10000)
    if "Attack" in world["tags"][eid]:
        w = world["weapons"][scn["weapon_id"]]
        base = {t: tuple(map(Fraction, p)) for t, p in v4.weapon_ranges(w, world["implicits"]).items()}
        base = {t: p for t, p in base.items() if p[0] > 0 and p[1] > 0}  # Item.lua 2530
    else:
        base = {t: tuple(map(Fraction, p)) for t, p in row["spell"].items()}
    return {t: (lo * mult, hi * mult) for t, (lo, hi) in base.items()}


def expect_conversion(world, scn, stats):
    """Expected ranges, before and after for a no-node, no-item scenario with conversion rows stats."""
    want = v4.expect(world, scn)
    ranges = convert(base_ranges(world, scn), stats)
    h, c, m = Fraction(want["hit"], 100), want["crit"] / 100 * Fraction(want["hit"], 100), want["multiplier"]
    mean = {t: (lo + hi) / 2 for t, (lo, hi) in ranges.items()}
    return {"ranges": ranges,
            "before": {t: h * (1 - c + c * m) * x for t, x in mean.items()},
            "after": {t: h * ((1 - c) * v4.mitigate(t, x, scn["enemy"]) + c * v4.mitigate(t, x * m, scn["enemy"]))
                      for t, x in mean.items()}}


def raw_values(tables, world, key):
    """{stat id: summed value} of the modeled conversion stats of a level or part, from the raw client tables.

    A part adds the primary set's stats to its own (PoB concatenates the base values first).
    """
    ids = [r["Id"] for r in tables["Stats"]]
    out = Counter()
    eid, level, part = key
    rows = [world["levels"][eid, level]] + ([world["parts"][key]] if part > 1 else [])
    for lv in rows:
        sset = tables["GrantedEffectStatSets"][lv["set_row"]]
        lrow = tables["GrantedEffectStatSetsPerLevel"][lv["stat_level_row"]]
        for refs, vals in ((sset["ConstantStats"], sset["ConstantStatsValues"]), (sset["ImplicitStats"], None),
                           (lrow["FloatStats"], lrow["BaseResolvedValues"]),
                           (lrow["AdditionalStats"], lrow["AdditionalStatsValues"])):
            for n, i in enumerate(refs):
                if grammar(ids[i]):
                    out[ids[i]] += vals[n] if vals is not None else 1
    return {k: v for k, v in out.items() if v}


def raw_area(tables, world, key):
    """Whether the stat set of a level or part holds is_area_damage, from the raw client tables."""
    eid, level, part = key
    lv = world["levels"][eid, level] if part == 1 else world["parts"][key]
    ids = [r["Id"] for r in tables["Stats"]]
    sset = tables["GrantedEffectStatSets"][lv["set_row"]]
    lrow = tables["GrantedEffectStatSetsPerLevel"][lv["stat_level_row"]] if lv["stat_level_row"] is not None else None
    if any(ids[i] == "is_area_damage" for i in sset["ImplicitStats"]):
        return True
    pairs = [(sset["ConstantStats"], sset["ConstantStatsValues"])]
    if lrow:
        pairs += [(lrow["FloatStats"], lrow["BaseResolvedValues"]),
                  (lrow["AdditionalStats"], lrow["AdditionalStatsValues"])]
    return any(ids[i] == "is_area_damage" and v for refs, vals in pairs for i, v in zip(refs, vals))


def audit_conversions(engine5, world, snapshot, tables):
    """Check every row's area flag and run every conversion row under /5. Returns (stats, records)."""
    stats, records = Counter(), []
    enemy = {"armour": v4.ARMOUR, "evasion": v4.EVASION, "resistances": {t: v4.RESIST for t in v4._E}}
    for row in snapshot["rows"]:
        key = row["effect_id"], row["level"], row["part"]
        if row["area"] != raw_area(tables, world, key):
            raise ValueError(f"{key}: area flag differs from the raw client tables")
        stats["area" if row["area"] else "not_area"] += 1
        if not row["stats"]:
            continue
        split = [s for s in row["stats"] if skill_conversions.refusal(s) is None]
        if split != [m["stat"] for m in row["mods"]] or any(grammar(s) is None for s in split) or any(
                grammar(s) is not None for s in row["stats"] if skill_conversions.refusal(s)):
            raise ValueError(f"modeled stats of {key} differ from the independent grammar")
        attack = "Attack" in world["tags"][key[0]]
        options = v4.weapon_options(world, key[0]) if attack else [None]
        scn = {"name": "conv:%s:%d:%d" % key, "skill": key[0], "level": key[1], "part": key[2],
               "weapon_id": options[0] if options else None, "nodes": [], "items": [],
               "accuracy": v4.ACCURACY, "enemy": enemy}
        if attack and not options:
            stats["no_plain_weapon"] += 1
            continue
        out = v4.run(engine5, world, scn)
        if row["refused"]:
            if out.result or not out.gaps or not out.gaps[0].startswith("skill damage conversion refused: "):
                raise ValueError(f"{key}: expected a conversion refusal, got {out.gaps}")
            stats["refused"] += 1
            continue
        if not out.result:
            stats["other_refusal"] += 1  # weapon, timing or spell gaps shared with typed-hit/3
            continue
        values = raw_values(tables, world, key)
        if values != {m["stat"]: m["value"] for m in row["mods"] if m["value"]}:
            raise ValueError(f"{key}: snapshot values differ from the raw client tables")
        want = expect_conversion(world, scn, values)
        b = out.hits[0].breakdown
        got = {"ranges": {k: (lo, hi) for k, lo, hi in b.ranges}, "before": dict(b.before), "after": dict(b.after)}
        if got["ranges"] != want["ranges"] or got["before"] != want["before"] or got["after"] != want["after"]:
            raise ValueError(f"{key}: engine differs from the independent conversion")
        records.append([scn["name"], {t: [str(x) for x in p] for t, p in sorted(got["ranges"].items())}])
        stats["modeled"] += 1
    return stats, records


def regression(engine3, engine5, world, levels, skip):
    stats = Counter()
    enemy = v4.Enemy(armour=v4.ARMOUR, resistances=tuple((t, v4.RESIST) for t in v4._E), evasion=v4.EVASION)
    for eid, level, part, weapon in levels:
        if (eid, level, part) in skip:
            continue
        req = v4.HitRequest(0, eid, level, "target", part=part, accuracy=v4.ACCURACY, enemy=enemy,
                            drain_during_action=world["rate"][eid, level])
        args = (v4.Actor(100000), [v4.Target("target", 10**12)], [req], 120000000)
        old, new = engine3.run(*args, weapon_id=weapon), engine5.run(*args, weapon_id=weapon)
        if (old.status, old.gaps, old.result, old.hits) != (new.status, new.gaps, new.result, new.hits):
            raise ValueError(f"typed-hit/5 differs from typed-hit/3 at {eid} level {level} part {part}")
        stats["regression_modeled" if old.result else "regression_refused"] += 1
    return stats


def check(args):
    constants = client_constants.capture_pinned(args.install, args.tools, args.constants_hash)
    inputs = []
    for module, digest in ((skill_costs, args.cost_hash), (skill_timing, args.timing_hash),
                           (action_profiles, args.profile_hash), (typed_v3, args.damage_hash)):
        inputs.extend((module.capture(args.install, args.tools), digest))
    pas, gears = passives.capture(args.install, args.tools), gear.capture(args.install, args.tools)
    costs, _, _, _, profiles, _, data, _ = inputs
    snap = skill_conversions.capture(args.install, args.tools, skill_conversions.SCHEMA2)
    snap_digest = args.conversions_hash
    mine = (snap, snap_digest)
    # typed-hit/4 sees the same rows as a /1 snapshot: it must keep refusing them.
    view = {"schema": skill_conversions.SCHEMA, "sources": snap["sources"],
            "rows": [{k: r[k] for k in ("effect_id", "level", "part", "stats")} for r in snap["rows"] if r["stats"]]}
    # The scenario audits read the pinned stat list (check_typed_v4.PINNED); the PoB scenarios read the full lexicon.
    pinned = dict(passives=(pas, args.passives_hash, v4.PINNED), gear=(gears, args.gear_hash))
    full = dict(passives=(pas, args.passives_hash), gear=(gears, args.gear_hash))
    engine3 = DamageReplay(*inputs, constants=constants)
    engine4 = DamageReplay(*inputs, **pinned, constants=constants, conversions=(view, content_hash(view)))
    engine5 = DamageReplay(*inputs, **pinned, constants=constants, conversions=mine)
    engine5_full = DamageReplay(*inputs, **full, constants=constants, conversions=mine)
    world = make_world(costs, profiles, data, pas, gears)
    skip = {(r["effect_id"], r["level"], r["part"]) for r in snap["rows"] if r["stats"]}
    levels = []
    for row in costs["levels"]:
        lv = world["levels"].get((row["effect_id"], row["level"]))
        if lv is None:
            continue
        options = v4.weapon_options(world, row["effect_id"])
        levels += [(row["effect_id"], row["level"], p, options[0] if options else None)
                   for p in range(1, 2 + lv["additional_sets"])]
    stats = regression(engine3, engine5, world, levels, skip)
    # typed-hit/4 on the converting rows must still refuse them (counted as conversion_refused); its scenarios run too.
    v4_stats, records = v4.audit(engine3, engine4, world, [x for x in levels if x[:3] in skip])
    stats += v4_stats
    conv_stats, conv_records = audit_conversions(engine5, world, snap,
                                                 read_tables(args.install, args.tools, typed3=True)[-1]["tables"])
    print(data["sources"]["steam_build"], len(conv_records), dict(stats), dict(conv_stats),
          content_hash(records + conv_records))
    if args.pob_hits:
        allow = {n for chunk in args.allow or [] for n in chunk.split(",") if n}
        results, failed = v4.compare_pob(world, engine5_full, json.loads(args.pob_hits.read_text(encoding="utf-8")),
                                         v4.parse_maps(args), allow)
        v4.report(results)
        if args.targets:
            v4.report_coverage(world, engine5_full, json.loads(args.pob_hits.read_text(encoding="utf-8")),
                               v4.parse_maps(args), args.targets)
        if failed:
            raise SystemExit(f"PoB scenario comparison failed: {failed}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("install", "tools"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--pob-hits", type=Path)
    parser.add_argument("--targets", type=Path, help="targets.json of the lexicon set: report coverage per target stat")
    parser.add_argument("--allow", action="append", help="comma list of scenario names classed as PoB drift")
    for kind in ("weapon", "support", "skill"):
        parser.add_argument(f"--{kind}-map", action="append", metavar="POB_NAME=CLIENT_ID")
    for key in ("cost", "timing", "profile", "damage", "passives", "gear", "conversions", "constants"):
        parser.add_argument("--" + key + "-hash", required=True)
    check(parser.parse_args())
