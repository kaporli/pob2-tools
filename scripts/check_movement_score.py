"""Dev run of the opt-in movement score (#370) on the real client snapshots.

    python scripts/check_movement_score.py --install <PoE2 Steam dir> --tools <client tools> [--json FILE]

Scores a level 90 Witch with a level 20 skill, passive nodes found by their movement stats, a body armour and boots over a route of
60 units (6 metres) per stop: once per way to travel, under slows, and with stat groups declared. Then each stat of the
vocabulary alone: the route dps with it and without it. Writes the route dps, the speeds, the stats
that changed the score and the coverage. The movement, uptime and conditions snapshots are captured and their hashes recorded.
"""
import argparse
import json
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import charge_sources, condition_keywords, movement  # noqa: E402
from pob2opt.combat import enemy_presets, uptime  # noqa: E402
from pob2opt.combat.action_speed import Slow  # noqa: E402
from pob2opt.combat.movement import Scenario, claims  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

BODY = "Metadata/Items/Armours/BodyArmours/FourBodyStr1"
ROBE, VEST = ("Metadata/Items/Armours/BodyArmours/FourBody" + n for n in ("Int1", "Dex1"))
WANTED = ("base_movement_velocity_+%", "movement_speed_+%_if_enemy_killed_recently", "movement_velocity_+%_per_frenzy_charge",
          "movement_velocity_+%_when_on_full_life", "movement_speed_+%_while_you_have_energy_shield",
          "movement_speed_penalty_+%_while_performing_action", "sprint_movement_speed_+%", "dodge_roll_base_travel_distance",
          "dodge_roll_speed_+%", "movement_speed_+%_while_dual_wielding", "movement_speed_+%_while_in_stealth", "base_cooldown_speed_+%")


def nodes_of(passives):
    """{stat: graph id} of the first node that carries each wanted stat."""
    found = {}
    for graph, node in passives.items():
        for stat in {s[0] for s in (node.get("stats") or ())} & set(WANTED) if isinstance(node, dict) else ():
            found.setdefault(stat, graph)
    return found


VALUES = {"evasion_step": 10, "only_base": 600, "spirit_only": 2, "more": -10, "penalty": -30, "penalty_more": -30, "slow_potency": -40,
          "count": 5, "roll_distance": 5, "roll_distance_recent": 5, "roll_distance_fresh": 5, "ignore_armour": 1, "base_floor": 1, "sprint_half": 1,
          "no_sprint": 1, "slow_immune": 1, "action_floor": 1}


def each_stat(sc, enemy, build):
    """{stat: {"status", "by", "without", "with"}}: the first route on which the stat alone changes the dps."""
    out = {}
    robe = ({"slot": "Body Armour", "base_id": ROBE, "mods": []},)
    mace = min(w["base_id"] for w in sc.weapons if w["class_id"] == "One Hand Mace")
    pair = tuple({"slot": f"Weapon {n}", "base_id": mace, "mods": []} for n in (1, 2))
    special = {"evasion_step": dict(items=({"slot": "Body Armour", "base_id": VEST, "mods": []},)), "while you have Energy Shield": dict(items=robe), "while on Full Energy Shield": dict(items=robe),
               "while Dual Wielding": dict(items=pair, skill="Melee1HMacePlayer", hands=("Weapon 1", "Weapon 2"))}
    for stat, (status, _, _) in claims().items():
        role, scope, _ = movement.VOCAB[stat]
        b = replace(build, counts={scope: 3}) if role == "count" else build
        declared = {scope: (0.5, "check")} if scope and status == "modeled_declared" and role != "count" else {}
        out[stat] = {"status": status, "by": None}
        b = replace(b, **special.get(scope or role, {}))
        for skill in ("FrostboltPlayer",) if scope == "Cold" else (b.skill,):
            for life in (None, 1000):
                route = Scenario(300, 6000, life, slows=(Slow(30, 0.5),))
                on = replace(route, uptime=uptime.Scenario(stats=((stat, VALUES.get(role, 20), "check"),), declared=declared))
                a, z = (sc.score_movement(replace(b, skill=skill), enemy, r) for r in (route, on))
                if z.status == "scored" and a.status == "scored" and a.dps != z.dps:
                    out[stat].update(by=f"{skill}, life {life}", **{"without": f"{a.dps:.6g}", "with": f"{z.dps:.6g}"})
                    break
        print("stat", stat, out[stat])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    snaps = {"uptime": charge_sources.capture(install, tools), "conditions": condition_keywords.capture(install, tools),
             "movement": movement.capture(install, tools)}
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH,
              **{k: content_hash(v) for k, v in snaps.items()}}
    del hashes["item_quality"]
    sc = cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    found = nodes_of(sc.passives)
    nodes = tuple(sorted(set(found.values())))
    body = {"slot": "Body Armour", "base_id": BODY, "mods": []}
    talisman = {"slot": "Weapon 1", "base_id": min(w["base_id"] for w in sc.weapons if w["class_id"] == "Talisman"), "mods": []}
    build = cs.Build("Witch", 90, "FireballPlayer", 20, nodes=nodes, items=(body,), rewards=None, enemy_level=82)
    route = Scenario(60, mode="run")
    chilled = (Slow(30, 0.5),)
    potency = uptime.Scenario(stats=(("base_slow_potency_+%", -40, "boots"),))
    mace, spear, staff = ({"slot": "Weapon 1", "base_id": min(w["base_id"] for w in sc.weapons if w["class_id"] == c), "mods": []}
                          for c in ("Two Hand Mace", "Spear", "Warstaff"))
    armed = {n: replace(build, items=(body, w)) for n, w in (("mace", mace), ("spear", spear), ("staff", staff), ("talisman", talisman))}

    hammers = sorted((w for w in sc.weapons if w["class_id"] == "One Hand Mace" and not w["implicit_rows"]), key=lambda w: (w["speed_us"], w["base_id"]))
    light = {"slot": "Weapon 1", "base_id": hammers[0]["base_id"], "mods": []}
    shield, buckler = ({"slot": "Weapon 2", "base_id": min(r["id"] for r in sc.armour.values() if r["item_class"] == c), "mods": []}
                       for c in ("Targe", "Buckler"))

    def two(first, second, percent):
        items = tuple({"slot": f"Weapon {n}", "base_id": hammers[i]["base_id"], "mods": []} for n, i in ((1, first), (2, second)))
        pair = replace(build, items=items, skill="Melee1HMacePlayer", hands=("Weapon 1", "Weapon 2"))
        return pair, replace(route, slows=(Slow(percent),) if percent else ())

    def leap(skill, weapon, **kw):
        return armed[weapon], replace(route, leg_units=200, mode="leap", skill=(skill, 20), **kw)

    haste = uptime.Scenario(stats=(("base_movement_velocity_+%", 30, "boots"),))
    single = uptime.Scenario(stats=(("movement_speed_is_only_base_+1%_per_x_evasion_rating", 600, "unique"),))
    barred = uptime.Scenario(stats=(("cannot_sprint", 1, "unique"),))
    ignore = uptime.Scenario(stats=(("ignore_armour_movement_penalties", 1, "node"),))
    runs = {"no_nodes": (replace(build, nodes=(), items=()), route), "body_armour": (replace(build, nodes=()), route),
            "body_armour_ignored": (replace(build, nodes=()), replace(route, uptime=ignore)),
            "nodes": (build, route), "nodes_boots": (build, replace(route, uptime=haste)), "single_modifier": (build, replace(route, uptime=single)),
            "sprint": (build, replace(route, mode="sprint")), "roll": (build, replace(route, mode="roll")),
            "blink": (build, replace(route, mode="blink", skill=("BlinkPlayer", 20))),
            "blink_sand": (build, replace(route, leg_units=200, mode="blink", skill=("BlinkSandPlayer", 20))),
            "blink_far": (build, Scenario(300, mode="blink", skill=("BlinkPlayer", 20))),
            "blink_far_slowed": (build, Scenario(300, mode="blink", skill=("BlinkPlayer", 20), slows=(Slow(30),))),
            "best_far_all_slowed": (build, Scenario(300, slows=(Slow(30),))),
            "charge": (armed["mace"], replace(route, mode="charge", skill=("StampedePlayer", 20))),
            "charge_no_mace": (build, replace(route, mode="charge", skill=("StampedePlayer", 20))),
            "charge_shield": (replace(build, items=(body, light, shield)), replace(route, mode="charge", skill=("ShieldChargePlayer", 20))),
            "charge_shield_no_shield": (replace(build, items=(body, light)), replace(route, mode="charge", skill=("ShieldChargePlayer", 20))),
            "charge_shield_buckler": (replace(build, items=(body, light, buckler)), replace(route, mode="charge", skill=("ShieldChargePlayer", 20))),
            "charge_rampage": (replace(build, items=(body, talisman)), replace(route, mode="charge", skill=("BearRampagePlayer", 20))),
            "charge_no_weapon": (build, replace(route, mode="charge", skill=("BearRampagePlayer", 20))),
            "fight": (build, replace(route, fight_units=6000)), "fight_arc": (replace(build, skill="ArcPlayer"), replace(route, fight_units=6000)),
            "fight_mobility": (build, replace(route, fight_units=6000, uptime=uptime.Scenario(supports=("SupportMobilityPlayer",)))),
            "best": (build, Scenario(60)), "best_far": (build, Scenario(300)), "best_far_slowed": (build, Scenario(300, slows=chilled)),
            "best_far_slowed_potency": (build, Scenario(300, slows=chilled, uptime=potency)),
            "slowed": (build, replace(route, slows=chilled)), "slowed_potency": (build, replace(route, slows=chilled, uptime=potency)),
            "hinder": (build, replace(route, slows=(Slow(30, 0.5, "movement"),))), "fight_slowed": (build, replace(route, fight_units=6000, slows=chilled)),
            "fight_no_contact": (build, replace(route, fight_units=6000, contact_percent=None)),
            "leap_slam": leap("LeapSlamPlayer", "mace"), "leap_slam_no_sprint": leap("LeapSlamPlayer", "mace", uptime=barred),
            "leap_slam_hit": leap("LeapSlamPlayer", "mace", charge_hits=1),
            "leap_molten_crash": leap("MoltenCrashPlayer", "talisman"), "leap_wolf_pounce": leap("WolfPouncePlayer", "talisman", form="werewolf"),
            "leap_thunderous": leap("ThunderousLeapPlayer", "spear"), "leap_vaulting": leap("VaultingImpactPlayer", "staff"),
            "leap_wrong_weapon": leap("LeapSlamPlayer", "spear"), "werewolf": (build, Scenario(60, form="werewolf")),
            "single_modifier_hindered": (build, replace(route, uptime=single, slows=(Slow(30, 1, "movement"),))),
            **{f"two_maces_{order}_{p}": two(*pair, p) for order, pair in (("fast_slow", (0, -1)), ("slow_fast", (-1, 0))) for p in (0, 10, 30, 75)},
            "buff": (build, replace(route, buffs=(("BastionOfLightPlayer", 20, 0.5),)))}
    # the attack speed read for travel skills against the rate the hit model times a default mace attack at
    strike = replace(armed["mace"], skill="Melee2HMacePlayer")
    use, percent = sc.replay.attack_speed(sc._request(strike, enemy, {}))
    timed = sc.score(strike, enemy)
    print("attack speed", use, percent, timed.status, timed.reasons, float(timed.rate or 0), 1e4 * float(percent) / float(use))
    out = {"attack_speed": {"timed": str(timed.rate), "read": float(f"{1e4 * float(percent) / float(use):.10g}")},
           "snapshots": {k: content_hash(v) for k, v in snaps.items()}, "nodes": {str(g): s for s, g in found.items()}, "runs": {}}
    for name, (b, scenario) in runs.items():
        d = sc.score_movement(b, enemy, scenario).as_dict()
        out["runs"][name] = d
        print(name, d["status"], d["dps"], d["reasons"], d["speed"].get("units_per_s"), d["travel"], d["action"].get("average_multiplier"),
              [r[1] for r in d["consumed"]], d["coverage"])
    out["each_stat"] = each_stat(sc, enemy, replace(build, nodes=()))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
