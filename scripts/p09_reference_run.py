"""Score the seed build as a candidate model-tier reference for p09-flicker-v2 (#89 item 3). Development tool.

Maps the seed (scripts/p09_seed_import.py), scores the Build through `evaluation.client_score` on each workload's enemy and
runs the four workloads of `evaluation.workloads`. Writes the mapping, the scores and the workload results.

Usage (repository root, PYTHONPATH="pob2-optimizer;scripts"):
    python scripts/p09_reference_run.py --out-dir <directory>                                  # the standard mode
    python scripts/p09_reference_run.py --mode records --out-dir docs/evidence/P09-REF         # the recorded reference
"""
import argparse
import json
import os
import re
import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "scripts")]

import p09_flicker_benchmark as bench  # noqa: E402
import p09_seed_import as imp  # noqa: E402
from pob2opt.catalog import gear as gear_catalog, passives as passives_catalog, skill_geometry  # noqa: E402
from pob2opt.combat import geometry  # noqa: E402
from pob2opt.combat.charges import ChargeMethod  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs, modes, workloads  # noqa: E402

HASHES = {
    "cost": "449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3",
    "timing": "d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895",
    "profile": "28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77",
    "damage": "890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f",  # support catalog v3 (typed-hit/8)
    "passives": "efe2941bd80076e8fc940c7f62f3972e7d5ff227defc2de233778dcbd4adb4a5",  # catalog.passives/3 (node options)
    "gear": "188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8",
    "conversions": "9011172d1174756786dd947b866c458e3778b5008fb43b830fba6c6b431bbbc4",
    "constants": "6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b",
    "class_base": "01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf",
    "armour": "1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b",
    "monsters": "896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723",
    "jewels": "23184289b9b7305c429ad3b5ed66d5eb3c7cdd02f4e8007f3eb7798a965ebbed",
    "keystones": "7501e7ae297df0cab7c58714325a978121d65f8fe40679c028ce07903d6bed72",
}
MAGES_LEGACY_HASH = "ee8775608e520e345f97bf39d8503db2f0cc277700f84f6c57038bebbf31d653"  # catalog.mages_legacy/1, build 27491293
CHARGES_HASH = "e0faffe6fe6e30f8fe1110fac2c464bd354f27601da1e3c634ea00fa09f19c9a"  # catalog.skill_charges/1, Steam build 27491293
# The accepted method label and count: D07 amendment 2026-10-18 (2), `pob-community-v2`, Power Charges at the build's maximum
# (5, passive/65204; benchmarks/p09-flicker-v1/protocol.md). Applies to flicker_sustained_v1 only.
CHARGE_METHOD, CHARGE_COUNT = "pob-community-v2", 5
SKILL, SKILL_LEVEL = "FlickerStrikePlayer", 20
DIAG_SKILL, DIAG_LEVEL = "MeleeQuarterstaffPlayer", 20  # diagnostic only: the build's basic attack
CLASS, ASCENDANCY, LEVEL = "Monk", "Monk1", 93
MODEL = ROOT / "docs" / "evidence" / "P09-MODEL"
# Rerun options (#305): support catalog v4 (damage hash 0635adbb...), passives v4 (v3 options plus the 1.0 tree), item quality and marks.
V4_HASHES = {
    "damage": "0635adbb69d0a73de4aa0d215b419ee9a7e89af862ca199ca64de6f657702d9b",
    "passives": "1af67a9861fa7615e5af5a8d416f275c684273ab7659644d992952fd00259a86",
    "item_quality": "d16f4c0a307adaabb9a692df90069871aa20705ee3084243938b31889fb57d82",
    "marks": "dc2fcfa66e9c8e1a3dfa6bdf146cc02f6a46dcf29a1999ba8dcd1e4a7dcddff0",
}
STATUS = "candidate reference, owner approval pending"
# Set B: the declared conditions, each with its basis. Set A declares none. Not chosen between here; both are recorded for the owner.
COUNT_WORDING = "for each of its enemies within 6 metres of it"
SET_B_ASSUMPTIONS = [
    {"declare": "while affected by a Herald", "client_wording": "tree 28835, 56847 (12 percent increased Damage)",
     "basis": "the seed has Herald of Ice and Herald of Thunder socketed (skill groups); a Herald is assumed active"},
    {"declare": "while affected by Herald of Thunder", "client_wording": "tree 28044 (40 percent increased Lightning Damage)",
     "basis": "Herald of Thunder is in the seed; the generic and the specific wording are declared separately"},
    {"declare": "while affected by Herald of Ice", "client_wording": "tree 28044 (40 percent increased Cold Damage)",
     "basis": "Herald of Ice is in the seed. Herald of Ash is not in the seed and is not declared"},
    {"declare": "while on Full Life", "client_wording": "tree 56453 (40 percent increased Attack Damage)",
     "basis": "assumption; the seed has no life condition (PoB applies it as exported). The build has life 1 under Chaos Inoculation, so full life holds"},
    {"declare": "if you've consumed a Power Charge in the past 8 seconds", "client_wording": "tree 3336, 30615, 36231 (20 percent increased Critical Damage Bonus each)",
     "basis": "the accepted charge method consumes the Power Charges on every use and a use takes under 8 seconds"},
    {"declare": "if you haven't dealt a Critical Hit Recently", "client_wording": "tree 17548 (40 percent increased Critical Damage Bonus)",
     "basis": "assumption asked for in the task; it does not hold in steady state against 33 percent crit chance and is the least consistent of the set (PoB applies it with its Crit Recently option off)"},
    {"declare": "after you have moved 10 metres", "client_wording": "Hit and Run (40 percent more Speed)",
     "basis": "Flicker Strike teleports to its target, assumed to count as moving 10 metres; the client gives no such rule (usage condition HasUsageCondition, 100 tenths of a metre)"},
    {"declare": "distance 1 metre", "client_wording": "Close Combat II (distance-scaled more damage, full value within 1 metre)",
     "basis": "assumption: a teleport strike lands at melee range. The seed's PoB config uses 2 metres (18 percent more); at 1 metre the full 26 percent applies"},
    {"declare": f"count 8 of {COUNT_WORDING!r}, state Marked by WolfPounceMarkPlayer", "client_wording": "Predator's Mark (3 percent increased damage taken per enemy, cap 45)",
     "basis": "the seed's Pounce group marks the target; 8 is the count PoB reads for it (24 percent, min(3 x 8, 45)), not a client fact"},
]
SET_B = dict(conditions=frozenset(["while affected by a Herald", "while affected by Herald of Thunder", "while affected by Herald of Ice",
                                   "while on Full Life", "if you've consumed a Power Charge in the past 8 seconds",
                                   "if you haven't dealt a Critical Hit Recently", "after you have moved 10 metres"]),
             counts={COUNT_WORDING: 8}, distance=Fraction(1), enemy_states=(("Marked", "WolfPounceMarkPlayer"),))
SETS = {"set_a": {}, "set_b": SET_B}


# Why a support the seed uses is not in the support catalog, from the client rows (hit_supports.survey_v3, build 27491293).
SUPPORT_REASONS = {
    "SupportHitAndRunPlayer": ("the client adds the skill type HasUsageCondition and the stat skill_unusable_until_moved_X_distance (100, "
                               "no id grammar): the skill is unusable until the player has moved, an activation gate the model has no "
                               "movement for (whether Flicker Strike's own movement counts is not a client fact). Its 40 percent more "
                               "speed stat (support_mobile_assault_skill_speed_+%_final) is readable and not applied"),
    "SupportCloseCombatPlayerTwo": "cost multiplier 120 and the distance-scaled stat has no readable description scope",
    "SupportPerpetualChargePlayer": "levels unreadable: level 2 has no stat level row",
    "SupportRakiatasFlowPlayer": "cost multiplier 120 and the stat negates enemy resistances on a chance, no id grammar",
}


def seed_supports(groups):
    main = next(g for g in groups if g["gems"][0]["grantedEffectId"] == SKILL)
    return [(g["grantedEffectId"], g["level"], g["name"]) for g in main["gems"][1:] if g["support"]]


def map_items(client, scorer, texts):
    gear = scorer.gear
    by_stat = imp.gear_stat_index(gear)
    items, listing, notes, jewels = [], [], [], []
    for key, text in texts.items():
        item = imp.parse_item(text)
        if key.startswith("Jewel "):
            listing.append({"item": key, "name": item["name"], "rarity": item["rarity"],
                            "lines": [ln["text"] for ln in item["lines"]], "handled": "jewel"})
            continue
        slot = imp.SLOTS.get(key)
        if key == "Weapon 1 Swap":
            listing.append({"item": key, "name": item["name"], "reason": "weapon swap set, not worn in the main set",
                            "lines": [ln["text"] for ln in item["lines"]]})
            continue
        if slot not in gear_catalog.SLOTS:
            listing.append({"item": key, "name": item["name"], "rarity": item["rarity"],
                            "reason": "the scorer reads no flask or charm slot; the item is not scored",
                            "lines": [ln["text"] for ln in item["lines"]]})
            continue
        built, unmapped, n = imp.map_item(client, gear, by_stat, item, slot)
        listing.append({"item": key, "name": item["name"], "rarity": item["rarity"], "base": item["base"],
                        "mod_lines": len(item["lines"]), "mapped": len(built["mods"]) if built else 0,
                        "unmapped": unmapped, "notes": n,
                        "mods": built["mods"] if built else []})
        if built is not None:
            items.append(built)
    return items, listing


def make_scorer(install, tools, tree="", quality=False, mode="records"):
    """records: the scorer of the recorded reference runs (support catalog v4, passives v4 (options and tree), round3, charges, Mage's Legacy,
    marks). standard: every finished model (`evaluation.modes`), item quality among them."""
    if mode == modes.STANDARD:
        return modes.standard(install, tools, tree=tree)
    hashes = {**HASHES, **V4_HASHES, "charges": CHARGES_HASH, "mages_legacy": MAGES_LEGACY_HASH}
    if not quality:
        del hashes["item_quality"]
    return cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True, tree=tree)


def tree_clean(index, nodes, character, ascendancy):
    """(nodes kept, removed off the tree, removed unconnected, remaining reasons) after dropping every node the 1.0 tree check refuses."""
    from pob2opt.catalog import passive_tree
    tree = index.tree
    off = sorted(g for g in nodes if g not in tree.nodes)
    kept = [g for g in nodes if g in tree.nodes]
    unconnected = []
    for _ in range(50):
        bad = passive_tree.check(tree, kept, "connected", character, ascendancy)
        ids = sorted({int(x.split()[2]) for x in bad if x.startswith("passive node ")})
        if not ids:
            return kept, off, unconnected, bad
        unconnected += ids
        kept = [g for g in kept if g not in ids]
    raise ValueError("tree cleaning did not converge")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--install", type=Path, default=imp.INSTALL)
    ap.add_argument("--tools", type=Path, default=Path(os.environ.get("LOCALAPPDATA", "")) / "pob2-chayula-audit" / "client-v1")
    ap.add_argument("--mode", choices=(modes.STANDARD, "records"), default=modes.STANDARD, help="records: the scorer of docs/evidence/P09-REF")
    args = ap.parse_args(argv)
    install, tools = args.install, args.tools
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    previous = json.loads((out / "reference.json").read_text(encoding="utf-8")) if (out / "reference.json").exists() else {}
    scorer = make_scorer(install, tools, mode=args.mode)
    client = imp.Client(install, tools)

    nodes = imp.seed_nodes()
    mapped, p_unmapped, p_notes, choices, drift = imp.map_passives(client, scorer.passives, nodes)
    same_id = sorted(k for k, v in mapped.items() if k == v)
    groups = imp.seed_groups()
    supp_catalog = {(s["effect_id"], s["level"]) for s in scorer.snapshots["damage"]["supports"]}
    supports, s_unmapped = [], []
    for eid, level, name in seed_supports(groups):
        if (eid, level) in supp_catalog:
            supports.append((eid, level))
        else:
            s_unmapped.append({"gem": name, "effect_id": eid, "level": level, "client_effect": eid in client.effects,
                               "reason": "not in the support catalog (typed-hit/8 v4): " + SUPPORT_REASONS.get(eid, "its stats are not modeled")})
    items, item_listing = map_items(client, scorer, imp.seed_item_texts())
    all_nodes = tuple(sorted(set(mapped.values())))
    report = {"status": STATUS, "mode": args.mode, "passives": {"seed": len(nodes), "mapped": len(mapped), "same_id_same_node": len(same_id) - len(drift),
                           "nodes": [dict({"seed_id": k, "client_id": v}, **({"choice": dict(choices)[v]} if v in dict(choices) else {}),
                                   kind=("stand_in" if k != v else "values_differ" if k in {d["seed_id"] for d in drift}
                                         else "same_id")) for k, v in sorted(mapped.items())],
                           "stand_in": p_notes, "same_id_same_name_values_differ": drift,
                           "attribute_choice_nodes": len(choices),
                           "unmapped": p_unmapped},
              "gems": {"main": [SKILL, SKILL_LEVEL], "supports_seed": len(seed_supports(groups)),
                       "supports_mapped": len(supports), "unmapped": s_unmapped},
              "items": item_listing}
    for x in [x for x in item_listing if x.get("handled") == "jewel"]:
        x["reason"] = ("not mapped: jewel mods are read from the jewel catalog (a different mod set) and this importer does not "
                       "read them; a unique jewel is out of scope there")
        del x["handled"]
    data = workloads.load_data(*(_pair(MODEL / f) for f in ("monster_stats.json", "monster_varieties.json")))
    enemy0 = workloads.enemy_profile(workloads.WORKLOADS[0], data, scorer.rules)
    geom, geom_note = skill_geometry_for(install, tools, SKILL, SKILL_LEVEL, tuple(supports))
    charges = ChargeMethod(CHARGE_METHOD, CHARGE_COUNT)
    base_kw = dict(class_name=CLASS, level=LEVEL, skill=SKILL, skill_level=SKILL_LEVEL, supports=tuple(supports), ascendancy=ASCENDANCY,
                   choices=tuple(sorted(choices)), charges=charges)

    # 1. Tree check and item quality, as asked (both opt-in): the seed is run through each and the refusal is recorded.
    checks = {}
    scorer_t = make_scorer(install, tools, tree="connected", mode=args.mode)
    for mode in ("connected", "on-tree"):
        try:
            passives_catalog.check_tree(scorer_t.passives, all_nodes, mode, CLASS, ASCENDANCY)
            checks["tree_" + mode] = {"status": "passes"}
        except ValueError as exc:
            checks["tree_" + mode] = {"status": "refused", "reasons": str(exc).split("; ")}
    kept, off, unconnected, rest = tree_clean(scorer_t.passives, all_nodes, CLASS, ASCENDANCY)
    checks["tree_clean"] = {"allocated": len(all_nodes), "off_tree_removed": off, "unconnected_removed": unconnected, "kept": len(kept),
                            "remaining_reasons": rest}
    scorer_q = make_scorer(install, tools, quality=True, mode=args.mode)
    quality = {it["slot"]: it.get("quality", 0) for it in items}
    r = scorer_q.score(cs.Build(nodes=all_nodes, items=tuple(items), **base_kw), enemy0)
    checks["quality"] = {"item_quality": {k: v for k, v in quality.items() if v}, "status": r.status, "reasons": list(r.reasons)}
    build_q, _ = prune(scorer_q, enemy0, dict(nodes=all_nodes, **base_kw), [dict(i, quality=0) for i in items])
    r = scorer_q.score(build_q, enemy0)
    checks["quality_zero_control"] = {"status": r.status, "coverage": str(r.coverage), "reasons": list(r.reasons),
                                      "note": "same build with every item quality 0 under the quality scorer: scores"}
    report["checks"] = checks

    items = [dict(i, quality=0) for i in items]  # the quality is refused above (body armour 22 above the client maximum): run without it
    # 2. Both sets on flicker_sustained_v1 without the item quality (refused above) and with the tree check off (refused above); then
    #    the same sets with the nodes the 1.0 tree lacks removed, under tree="connected".
    attempts = {}
    variants = (("", scorer, all_nodes, "as seeded: no tree check, no item quality"),
                ("_tree_clean", scorer_t, tuple(kept), "off-tree and unconnected nodes removed, tree=connected, no item quality"))
    for suffix, sc, nds, note in variants:
        for label, extra in SETS.items():
            build, dropped = prune(sc, enemy0, dict(nodes=nds, **base_kw, **extra), items)
            results = {}
            for wl in workloads.WORKLOADS:
                enemy = workloads.enemy_profile(wl, data, scorer.rules)
                score = sc.score(build, enemy)
                row = {"score": {k: v for k, v in score.as_dict().items() if k not in ("applied", "pins")}}
                if score.status == "scored" and not suffix:
                    wb = workloads.BuildInputs.from_score(score, geom, "contact", scored_against=wl.hash)
                    row["workload"] = _safe(lambda: workloads.run(wl, wb, data, scorer.rules))
                    row["workload_mana_sustain"] = _safe(lambda: workloads.run(wl, wb, data, scorer.rules, mana_sustain=True))
                results[wl.id] = row
            attempts[label + suffix] = {
                "status": STATUS, "variant": note, "benchmark_flicker_sustained_v1": _safe(lambda: bench.run(sc, build, enemy0)),
                "charge_method": [CHARGE_METHOD, CHARGE_COUNT],
                "declared": {"conditions": sorted(build.conditions), "counts": dict(build.counts), "distance": str(build.distance),
                             "enemy_states": [list(x) for x in build.enemy_states]},
                "scope": "reference: flicker_sustained_v1 under the accepted method; workload rows are model-tier contact-mode diagnostics, NOT p09-flicker-v2 results",
                "skill": [SKILL, SKILL_LEVEL], "mods_dropped_after_scorer_refusal": dropped, "supports": [list(x) for x in supports],
                "geometry": geom_note, "pins": [list(x) for x in score.pins], "rule": score.rule, "nodes": len(build.nodes),
                "build_hash": content_hash({"nodes": list(build.nodes), "items": list(build.items), "choices": [list(c) for c in build.choices]}),
                "results": results}
    report["set_b_assumptions"] = SET_B_ASSUMPTIONS
    if "diagnostic_basic_attack" in previous.get("attempts", {}):
        report["attempts_carried_over"] = {"diagnostic_basic_attack": previous["attempts"]["diagnostic_basic_attack"],
                                           "note": "from the #301 run (support catalog v3, passives v3), not rerun"}
    elif "attempts_carried_over" in previous:
        report["attempts_carried_over"] = previous["attempts_carried_over"]
    report["attempts"] = attempts
    report["build"] = {"class": CLASS, "ascendancy": ASCENDANCY, "level": LEVEL, "nodes": len(all_nodes), "items": len(items),
                       "choices": [list(c) for c in choices]}
    (out / "reference.json").write_text(json.dumps(report, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(checks, default=str)[:1800])
    for label, att in attempts.items():
        b = att["benchmark_flicker_sustained_v1"]
        print(label, {k: b.get(k) for k in ("status", "coverage", "ranked", "sustained_dps", "burst_dps", "use_period_us", "reasons")} if b else b)
        for wid, r in att["results"].items():
            print("  ", wid, r["score"]["status"], (r.get("workload") or {}).get("pass"), (r.get("workload") or {}).get("reasons"))


def prune(scorer, enemy, kw, items):
    """The Build, after removing each mapped mod the scorer refuses (listed with its reason): the scorer refuses a whole score
    for one unsupported row. Stops at a refusal that names no mod."""
    items, dropped = [dict(i, mods=list(i["mods"])) for i in items], []
    for _ in range(40):
        build = cs.Build(items=tuple(items), **kw)
        score = scorer.score(build, enemy)
        m = None
        if score.status == "refused":
            m = re.search(r"item:([^:]+):([A-Za-z0-9_]+): (.*)", " ".join(score.reasons))
        if not m:
            return build, dropped
        slot, mod, why = m.groups()
        dropped.append({"slot": slot, "mod_id": mod, "reason": why})
        for i in items:
            if i["slot"] == slot:
                i["mods"] = [x for x in i["mods"] if x["mod_id"] != mod]
    return build, dropped


def _pair(path):
    snap = json.loads(path.read_text(encoding="utf-8"))
    return snap, content_hash(snap)


def _safe(fn):
    try:
        return fn()
    except (ValueError, TypeError) as exc:
        return {"refused": str(exc)}


def skill_geometry_for(install, tools, skill, level, supports):
    snap, digest = skill_geometry.capture_pinned(install, tools, version=4)
    try:
        g = geometry.skill_geometry(snap, skill, level, part=1, supports=tuple(supports), own_area=True)
        return g, {"source": "catalog.skill_geometry/4 " + digest, "radius_units": g.radius_units, "projectiles": g.projectiles,
                   "mode": "contact"}
    except ValueError as exc:
        g = geometry.SkillGeometry(skill, level, None, 1, 0, 0)
        return g, {"source": "declared single-target use (the client geometry refused: " + str(exc) + ")", "mode": "contact"}


if __name__ == "__main__":
    main()
