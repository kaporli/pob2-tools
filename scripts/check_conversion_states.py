"""Live check of the conditions of the conversion stats (#376): both opt-ins on, the conversion model and the uptime model.

    python scripts/check_conversion_states.py --install GAME --tools CLIENT_V1 [--json FILE]

Each case is a build with one client mod or node whose condition `combat.conversion_states`, `combat.ward` or the elemental model answers:
the weighted dps over the dps without the stat, and the condition as derived. Nothing here comes from a character.
"""
from __future__ import annotations

import argparse
import json
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "pob2-optimizer"), str(Path(__file__).resolve().parent)]
import p09_reference_run as ref  # noqa: E402
from check_damage_conversion_score import BOW  # noqa: E402

from pob2opt.catalog import ailments, charge_sources, condition_keywords, damage_conversion, elemental_ailments  # noqa: E402
from pob2opt.combat import enemy_presets, uptime as up  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

BLOOD = "keystone_blood_magic"
WARD = ("base_maximum_ward", 200, "declared")
# name: (class, skill, mod on the bow, value, stat of a node, Scenario arguments; "nodes": stats of nodes the dps without the stat has too; "enemy_level")
CASES = {
    "chill magnitude": ("Ranger", "IceShotPlayer", "UniqueColdAddedAsFireChilledEnemy1", 1, None, {}),
    "chill magnitude, level 10 enemy": ("Ranger", "IceShotPlayer", "UniqueColdAddedAsFireChilledEnemy1", 1, None, {"enemy_level": 10}),
    "chill magnitude, no cold damage": ("Witch", "ArcPlayer", "UniqueColdAddedAsFireChilledEnemy1", 1, None, {}),
    "missing Ward, no Ward": ("Ranger", "IceShotPlayer", "AlloyDamageAsExtraFireWhileMissingRunicWard1", 24, None, {}),
    "missing Ward": ("Ranger", "IceShotPlayer", "AlloyDamageAsExtraFireWhileMissingRunicWard1", 24, None, {"stats": (WARD,)}),
    "per 3 Life cost": ("Witch", "ArcPlayer", "UniqueDamageGainedAsChaosPerCost1", 1, None, {}),
    "per 3 Life cost, Spells cost Life": ("Witch", "ArcPlayer", "UniqueDamageGainedAsChaosPerCost1", 1, None, {"nodes": (BLOOD,)}),
    "electrocuted": ("Ranger", "LightningArrowPlayer", None, 0, "physical_damage_%_to_gain_as_lightning_vs_electrocuted", {}),
    "Readied, not declared": ("Ranger", "IceShotPlayer", None, 0, "non_skill_base_all_damage_%_to_gain_as_physical_if_used_from_readied", {}),
    "Readied, half the uses": ("Ranger", "IceShotPlayer", None, 0, "non_skill_base_all_damage_%_to_gain_as_physical_if_used_from_readied",
                                {"declared": {"for Skills used while Readied": (0.5, "declared")}}),
}


def node_of(passives, stat):
    """The first node, by id, whose stats hold `stat`."""
    return min(int(g) for g, n in passives.items() if isinstance(n, dict) and any(x[0] == stat for x in n.get("stats") or ()))


def run(sc):
    out = {}
    for name, (klass, skill, mod, value, stat, extra) in CASES.items():
        extra = dict(extra)
        base = tuple(node_of(sc.passives, x) for x in extra.pop("nodes", ()))
        level = extra.pop("enemy_level", 82)
        enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, level), {"physical": 1}, F(1, 2), crit_chance=5, hit_rate=1)

        def weighted(mods=(), nodes=()):
            bow = {"slot": "Weapon 1", "base_id": BOW, "mods": list(mods)}
            build = cs.Build(klass, 90, skill, 20, enemy_level=level, items=(bow,), nodes=base + nodes)
            return sc.score_uptime(build, enemy, up.Scenario(10, **extra))
        off = weighted()
        on = weighted([{"mod_id": mod, "values": [value]}] if mod else (), (node_of(sc.passives, stat),) if stat else ())
        out[name] = {"ratio": round(on.weighted_dps / off.weighted_dps, 4) if on.weighted_dps and off.weighted_dps else None,
                     "reasons": [r for x in (on, off) for r in x.reasons],
                     "community_reasons": [r for x in (on, off) for r in x.community.reasons],
                     "conditions": [{k: v for k, v in c.items() if k in KEPT} for c in on.conditions]}
        print(name, "|", out[name]["ratio"], "|", out[name]["conditions"], out[name]["reasons"], out[name]["community_reasons"])
    return out


KEPT = ("condition", "wording", "uptime", "basis", "count", "magnitude_pct", "life_cost_per_use", "cost_per_use", "maximum_ward", "note", "label")


def scorer(install, tools):
    """(ClientScorer with both opt-ins, {snapshot: hash})."""
    snaps = {"uptime": charge_sources, "ailments": ailments, "conditions": condition_keywords, "elemental": elemental_ailments,
             "damage_conversion": damage_conversion}
    pins = {k: content_hash(m.capture(install, tools)) for k, m in snaps.items()}
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH, **pins}
    del hashes["item_quality"]
    return cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True, mana=True), pins


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    sc, pins = scorer(install, tools)
    rows = run(sc)
    if args.json:
        args.json.write_text(json.dumps({"snapshots": pins, "rows": rows}, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
