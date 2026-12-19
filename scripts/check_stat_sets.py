"""Audit typed-hit/2: every part of every level against the raw client tables."""
import argparse
import re
from collections import Counter
from pathlib import Path

from compare_typed_exports import compare
from pob2opt.catalog import action_profiles, client_constants, skill_costs, skill_timing, stat_sets
from pob2opt.catalog.implicits import weapon_ranges
from pob2opt.chayula.client import read_tables
from pob2opt.combat.damage_replay import DamageReplay, HitRequest
from pob2opt.combat.encounter import Actor, Target
from pob2opt.domain.identity import content_hash

_DAMAGE = re.compile(r"spell_(minimum|maximum)_base_(?:physical|fire|cold|lightning|chaos)_damage")


def level_index(tables):
    return {(r["StatSet"], r["GemLevel"]): r for r in tables["GrantedEffectStatSetsPerLevel"]}


def raw_rows(tables, index, effect_row, level, part):
    """Primary and set rows for a part (base first), read from the raw tables only."""
    effect = tables["GrantedEffects"][effect_row]
    if part == 1:
        return [index[effect["StatSet"], level]]
    return [index[effect["StatSet"], level], index[effect["AdditionalStatSets"][part - 2], level]]


def expected_base(tables, rows):
    """Summed spell minimum, summed maximum and multiplier in basis points of the last row."""
    lo = hi = 0
    for row in rows:
        for ref, value in zip(row["FloatStats"], row["BaseResolvedValues"]):
            m = _DAMAGE.fullmatch(tables["Stats"][ref]["Id"])
            if m:
                if m[1] == "minimum":
                    lo += value
                else:
                    hi += value
    return lo, hi, 10000 + rows[-1]["BaseMultiplier"]


def expected_range(tables, rows, weapon_total):
    """Expected (low_bp, high_bp). Attacks scale the weapon, spells the merged spell damage."""
    lo, hi, mult = expected_base(tables, rows)
    if weapon_total is not None:
        lo, hi = weapon_total
    return lo * mult, hi * mult


def check(args):
    constants = client_constants.capture_pinned(args.install, args.tools, args.constants_hash)
    inputs = []
    for module, digest in ((skill_costs, args.cost_hash), (skill_timing, args.timing_hash),
                           (action_profiles, args.profile_hash), (stat_sets, args.damage_hash)):
        inputs.extend((module.capture(args.install, args.tools), digest))
    engine = DamageReplay(*inputs, constants=constants)
    costs, _, _, _, profiles, _, data, _ = inputs
    build, _, _, raw = read_tables(args.install, args.tools, sets=True)
    if build != data["sources"]["steam_build"] or raw["files"] != data["sources"]["files"]:
        raise ValueError("client changed between reads")
    tables = raw["tables"]
    if args.exports:
        comparison = compare(args.exports, data)
        print({k: comparison[k] for k in ("sets",)})
        if any(not comparison[k]["comparable"] or comparison[k]["mismatched"]
               for k in ("offsets", "supports", "weapons", "sets")):
            raise ValueError("PoB comparison failed")
    tags = {p["effect_id"]: p["tags"] for p in profiles["profiles"]}
    restrictions = {r["effect_id"]: {x["class_id"] for x in r["allowed"]} for r in data["requirements"]}
    by_mod = {m["mod_row"]: m for m in data["implicits"]}
    buckets = {}
    for w in data["weapons"]:
        if (w["class_id"] in ("Crossbow", "Talisman", "TrapTool", "FishingRod") or "Dev" in w["base_id"]
                or w["implicit_rows"] or not w["damage_min"]):
            continue
        buckets.setdefault(w["class_id"], []).append(w)
    levels = {(r["effect_id"], r["level"]): r for r in data["levels"]}
    index = level_index(tables)
    stats, gaps, records, now_modeled = Counter(), Counter(), [], set()
    for row in costs["levels"]:
        eid, level = row["effect_id"], row["level"]
        lv = levels.get((eid, level))
        attack = "Attack" in tags.get(eid, ())
        options = [w for k in sorted(restrictions.get(eid, ())) for w in buckets.get(k, ())]
        weapon = options[0] if options else None
        total = weapon_ranges(weapon, by_mod) if attack and weapon else None
        if total is not None:
            total = (sum(x for x, _ in total.values()), sum(y for _, y in total.values()))
        parts = 1 + (lv["additional_sets"] if lv else 0)
        rate = any(c["type_id"] == "ManaPerMinute" for c in row["components"])
        for part in range(1, parts + 1):
            request = HitRequest(0, eid, level, "target", drain_during_action=rate, part=part)
            out = engine.run(Actor(100000), [Target("target", 10**12)], [request], 120000000,
                             weapon_id=weapon["base_id"] if weapon else None)
            if not out.result:
                if parts > 1:
                    gaps.update(out.gaps)
                records.append([row["level_row"], part, out.gaps])
                continue
            hit = out.hits[0]
            want = expected_range(tables, raw_rows(tables, index, lv["effect_row"], level, part), total)
            if (hit.low_bp, hit.high_bp) != want or hit.part != part:
                raise ValueError(f"base range mismatch at level row {row['level_row']} part {part}")
            if parts > 1:
                stats["attack" if attack else "spell"] += 1
                stats["part1" if part == 1 else "later_parts"] += 1
                now_modeled.add((eid, level))
            records.append([row["level_row"], part, weapon and weapon["base_id"], hit.low_bp, hit.high_bp])
    stats["levels_with_modeled_part"] = len(now_modeled)
    stats["multi_set_levels"] = sum(bool(lv["additional_sets"]) for lv in data["levels"])
    print(build, len(records), dict(stats), content_hash(records))
    print(dict(gaps))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("install", "tools", "exports"):
        parser.add_argument("--" + key, type=Path, required=key != "exports")
    for key in ("cost", "timing", "profile", "damage", "constants"):
        parser.add_argument("--" + key + "-hash", required=True)
    check(parser.parse_args())
