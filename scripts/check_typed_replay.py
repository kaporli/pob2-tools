"""Audit typed damage with one explicit repeated contact and independent explosion.

Retired as a run (#292): it requests the v1 support entries, which the typed_damage/1 snapshot no longer carries.
"""
import argparse
from collections import Counter
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from compare_typed_exports import compare
from pob2opt.catalog import action_profiles, client_constants, skill_costs, skill_timing, typed_damage
from pob2opt.catalog.implicits import weapon_ranges
from pob2opt.chayula.client import read_tables
from pob2opt.combat.damage_replay import DamageReplay, HitRequest
from pob2opt.combat.encounter import Actor, Target
from pob2opt.combat.mitigation import Enemy
from pob2opt.combat.typed_hit import FollowUp
from pob2opt.domain.identity import content_hash


def check(args):
    constants = client_constants.capture_pinned(args.install, args.tools, args.constants_hash)
    inputs = []
    for module, digest in ((skill_costs, args.cost_hash), (skill_timing, args.timing_hash),
                           (action_profiles, args.profile_hash), (typed_damage, args.damage_hash)):
        inputs.extend((module.capture(args.install, args.tools), digest))
    engine = DamageReplay(*inputs, constants=constants)
    costs, _, timing, _, profiles, _, data, _ = inputs
    build, _, _, raw = read_tables(args.install, args.tools, extended=True)
    if build != data["sources"]["steam_build"] or raw["files"] != data["sources"]["files"]:
        raise ValueError("client changed between reads")
    tables = raw["tables"]
    if args.exports:
        comparison = compare(args.exports, data)
        print(comparison)
        if any(not comparison[k]["comparable"] or comparison[k]["mismatched"]
               for k in ("offsets", "supports", "weapons")):
            raise ValueError("PoB comparison failed")
    supported = {s["level_row"] for s in data["supports"]}
    excluded = Counter()
    for i, row in enumerate(tables["GrantedEffectsPerLevel"]):
        effect = tables["GrantedEffects"][row["GrantedEffect"]]
        if effect["IsSupport"] and i not in supported:
            reason = ("cost or reservation" if (row["CostMultiplier"], row["ReservationMultiplier"]) != (100, 100)
                      else "unmodeled modifiers or conditions")
            excluded[reason] += 1
    print("support levels", len(supported), dict(excluded))
    tags = {p["effect_id"]: p["tags"] for p in profiles["profiles"]}
    restrictions = {r["effect_id"]: {x["class_id"] for x in r["allowed"]} for r in data["requirements"]}
    by_mod = {m["mod_row"]: m for m in data["implicits"]}
    buckets, stats, gaps = {}, Counter(), Counter()
    implicit_gaps = Counter()
    for w in data["weapons"]:
        if w["class_id"] in ("Crossbow", "Talisman", "TrapTool", "FishingRod") or "Dev" in w["base_id"]:
            if w["implicit_rows"]:
                implicit_gaps["out of scope base"] += 1
            continue
        try:
            weapon_ranges(w, by_mod)
        except ValueError as exc:
            implicit_gaps[str(exc).split(": ")[-1].split(" stat ")[0]] += 1
            continue
        if w["damage_min"]:
            buckets.setdefault(w["class_id"], []).append(w)
    enemy = Enemy(300, (("fire", 25), ("cold", 25), ("lightning", 25)))
    plan = (FollowUp("contact", "target"), FollowUp("on_hit", "target", 0, "scenario", "fire", 20))
    print("implicit bases", sum(bool(w["implicit_rows"]) for ws in buckets.values() for w in ws),
          dict(implicit_gaps))
    times = {row['level_row']: row for row in timing['levels']}
    records = []
    effects = set()
    for row in costs["levels"]:
        eid, ref = row["effect_id"], row["level_row"]
        attack = "Attack" in tags.get(eid, ())
        rate = any(c["type_id"] == "ManaPerMinute" for c in row["components"])
        request = HitRequest(0, eid, row["level"], "target", drain_during_action=rate)
        options = [w for k in sorted(restrictions.get(eid, ())) for w in buckets.get(k, ())]
        bare = next((w for w in options if not w["implicit_rows"]), None)
        modded = [w for w in options if w["implicit_rows"]] if attack else []

        def run(req, w):
            return engine.run(Actor(100000), [Target("target", 10**12)], [req],
                              120000000, weapon_id=w["base_id"] if w else None)

        baseline = run(request, bare)
        chosen = modded[0] if modded else bare
        result = run(request, chosen) if modded else baseline
        if not result.result:
            gaps.update(result.gaps)
            records.append([ref, result.gaps])
            continue
        effects.add(eid)
        stats["attack" if attack else "spell"] += 1
        stats["new_levels"] += baseline.result is None
        stats["implicit_pairs"] += len(modded)
        for weapon in modded:
            pair = run(request, weapon)
            if not pair.result or pair.hits[0].breakdown.implicit_rows != tuple(weapon["implicit_rows"]):
                raise ValueError(f"implicit pair failed at {ref}")
        raw_level = tables["GrantedEffectsPerLevel"][ref]
        duration = result.timed.bindings[0].duration_us
        if attack:
            timing_row = times[ref]
            ms = timing_row["attack_time_raw"] or chosen["speed_us"] // 1000
            offset = raw_level["offsetMs"]
            numerator = (ms + offset) * 100000
            expected = -(-numerator // (100 + timing_row["attack_speed_multiplier_raw"]))
            if duration != expected:
                raise ValueError(f"unexpected attack duration at {ref}")
            stats["offset_attacks"] += bool(offset)
        supports = (("SupportElementalFocusPlayer", 1),)
        if not attack:
            supports += (("SupportControlledDestructionPlayer", 1),)
        scenario = run(replace(request, enemy=enemy, supports=supports, followups=plan), chosen)
        if not scenario.result:
            gaps.update("scenario " + reason for reason in scenario.gaps)
            records.append([ref, duration, scenario.gaps])
            continue
        before = after = Fraction(0)
        for kind, mean in result.hits[0].breakdown.before:
            if not attack:
                mean *= Fraction(13, 10)
            if kind in ("fire", "lightning", "cold"):
                mean *= Fraction(5, 4)
                after += mean * Fraction(3, 4)
            elif kind == "physical":
                after += mean * max(Fraction(1, 4), mean / (30 + mean))
            else:
                after += mean
            before += mean
        events = [r for r in scenario.result.trace if r.event_id]
        if ([r.kind for r in events] != ["impact", "contact", "on_hit", "on_hit"]
                or [r.parent_id for r in events] != [0, events[0].event_id, events[0].event_id, events[1].event_id]
                or [r.owner or r.skill for r in events] != [eid, eid, "scenario", "scenario"]
                or [r.raw for r in events] != [int(after)] * 2 + [15, 15]
                or [r.before_mitigation for r in events] != [int(before)] * 2 + [20, 20]
                or scenario.result.raw != scenario.result.effective
                or scenario.result.raw != 2 * int(after) + 30):
            raise ValueError(f"unexpected secondary or mitigation trace at {ref}")
        stats["combined"] += 1
        records.append([ref, duration, chosen and chosen["base_id"], int(before), int(after), scenario.result.raw])
    print(build, len(records), len(effects), dict(stats), content_hash(records))
    print(dict(gaps))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("install", "tools", "exports"):
        parser.add_argument("--" + key, type=Path, required=key != "exports")
    for key in ("cost", "timing", "profile", "damage", "constants"):
        parser.add_argument("--" + key + "-hash", required=True)
    check(parser.parse_args())
