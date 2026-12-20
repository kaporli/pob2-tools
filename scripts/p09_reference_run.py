"""Score the seed build as a candidate model-tier reference for p09-flicker-v2 (#89 item 3). Development tool.

Maps the seed (scripts/p09_seed_import.py), scores the Build through `evaluation.client_score` on each workload's enemy and
runs the four workloads of `evaluation.workloads`. Writes the mapping, the scores and the workload results.

Usage (repository root, PYTHONPATH="pob2-optimizer;scripts"):
    python scripts/p09_reference_run.py --out-dir docs/evidence/P09-REF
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
from pob2opt.catalog import gear as gear_catalog, skill_geometry  # noqa: E402
from pob2opt.combat import geometry  # noqa: E402
from pob2opt.combat.charges import ChargeMethod  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs, workloads  # noqa: E402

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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--install", type=Path, default=imp.INSTALL)
    ap.add_argument("--tools", type=Path, default=Path(os.environ.get("LOCALAPPDATA", "")) / "pob2-chayula-audit" / "client-v1")
    args = ap.parse_args(argv)
    install, tools = args.install, args.tools
    # Mana is refused with a charge method, so the reference scorer has none; the basic-attack diagnostic keeps it.
    scorer = cs.from_client(install, tools, {**HASHES, "charges": CHARGES_HASH, "mages_legacy": MAGES_LEGACY_HASH}, supports="v3", passives="v3", round3=True)
    diag_scorer = cs.from_client(install, tools, HASHES, supports="v3", mana=True, passives="v3", round3=True)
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
                               "reason": "not in the support catalog (typed-hit/8): " + SUPPORT_REASONS.get(eid, "its stats are not modeled")})
    items, item_listing = map_items(client, scorer, imp.seed_item_texts())

    report = {"passives": {"seed": len(nodes), "mapped": len(mapped), "same_id_same_node": len(same_id) - len(drift),
                           "nodes": [dict({"seed_id": k, "client_id": v}, **({"choice": dict(choices)[v]} if v in dict(choices) else {}),
                                   kind=("stand_in" if k != v else "values_differ" if k in {d["seed_id"] for d in drift}
                                         else "same_id")) for k, v in sorted(mapped.items())],
                           "stand_in": p_notes, "same_id_same_name_values_differ": drift,
                           "attribute_choice_nodes": len(choices),
                           "unmapped": p_unmapped},
              "gems": {"main": [SKILL, SKILL_LEVEL], "supports_seed": len(seed_supports(groups)),
                       "supports_mapped": len(supports), "unmapped": s_unmapped},
              "items": item_listing}
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    jewels_note = [x for x in item_listing if x.get("handled") == "jewel"]
    for x in jewels_note:
        x["reason"] = ("not mapped: jewel mods are read from the jewel catalog (a different mod set) and this importer does not "
                       "read them; a unique jewel is out of scope there")
        del x["handled"]
    attempts = {}
    data = workloads.load_data(*(_pair(MODEL / f) for f in ("monster_stats.json", "monster_varieties.json")))
    for label, skill, level, sup in (("reference_skill", SKILL, SKILL_LEVEL, tuple(supports)),
                                     ("diagnostic_basic_attack", DIAG_SKILL, DIAG_LEVEL, ())):
        ref = label == "reference_skill"
        scorer_ = scorer if ref else diag_scorer
        enemy0 = workloads.enemy_profile(workloads.WORKLOADS[0], data, scorer.rules)
        build, dropped = prune(scorer_, enemy0, dict(class_name=CLASS, level=LEVEL, skill=skill, skill_level=level,
                               nodes=tuple(sorted(set(mapped.values()))), supports=sup, ascendancy=ASCENDANCY,
                               choices=tuple(sorted(choices)),
                               **({"charges": ChargeMethod(CHARGE_METHOD, CHARGE_COUNT)} if ref else {})), items)
        geom, geom_note = skill_geometry_for(install, tools, skill, level, sup)
        results = {}
        for wl in workloads.WORKLOADS:
            enemy = workloads.enemy_profile(wl, data, scorer.rules)
            score = scorer_.score(build, enemy)
            row = {"score": {k: v for k, v in score.as_dict().items() if k not in ("applied", "pins")}}
            if score.status == "scored":
                wb = workloads.BuildInputs.from_score(score, geom, "contact", scored_against=wl.hash)
                row["workload"] = _safe(lambda: workloads.run(wl, wb, data, scorer.rules))
                row["workload_mana_sustain"] = _safe(lambda: workloads.run(wl, wb, data, scorer.rules, mana_sustain=True))
            results[wl.id] = row
        benchmark = None
        if ref:
            benchmark = _safe(lambda: bench.run(scorer_, build, workloads.enemy_profile(workloads.WORKLOADS[0], data, scorer.rules)))
        attempts[label] = {"benchmark_flicker_sustained_v1": benchmark, "charge_method": [CHARGE_METHOD, CHARGE_COUNT] if ref else None, "scope": (
                               "reference: flicker_sustained_v1 under the accepted method; workload rows are model-tier contact-mode "
                               "diagnostics, NOT p09-flicker-v2 results" if ref else "diagnostic only, not a reference"), "skill": [skill, level], "mods_dropped_after_scorer_refusal": dropped, "supports": [list(x) for x in sup], "geometry": geom_note,
                           "pins": [list(x) for x in score.pins], "rule": score.rule, "results": results}
    report["build"] = {"class": CLASS, "ascendancy": ASCENDANCY, "level": LEVEL, "nodes": len(build.nodes), "items": len(items),
                       "choices": [list(c) for c in build.choices],
                       "build_hash": content_hash({"nodes": list(build.nodes), "items": list(items), "choices": [list(c) for c in build.choices]})}
    report["attempts"] = attempts
    (out / "reference.json").write_text(json.dumps(report, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    for label, att in attempts.items():
        print(label, json.dumps({wid: {"status": r["score"]["status"], "coverage": r["score"].get("coverage"), "dps": r["score"].get("dps"),
                                       "pass": (r.get("workload") or {}).get("pass"),
                                       "reasons": (r.get("workload") or {}).get("reasons") or r["score"].get("reasons")}
                                 for wid, r in att["results"].items()}, default=str)[:2500])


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
