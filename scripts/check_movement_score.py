"""Dev run of the opt-in movement score (#370) on the real client snapshots.

    python scripts/check_movement_score.py --install <PoE2 Steam dir> --tools <client tools> [--json FILE]

Scores a level 90 Witch with a level 20 skill, passive nodes found by their movement stats, a body armour and boots over a route of
60 units (6 metres) per stop: once per way to travel, under slows, and with stat groups declared. Writes the route dps, the speeds, the stats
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
from pob2opt.combat.movement import Scenario  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

BODY = "Metadata/Items/Armours/BodyArmours/FourBodyStr1"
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

    def leap(skill, weapon, **kw):
        return armed[weapon], replace(route, leg_units=200, mode="leap", skill=(skill, 20), **kw)

    haste = uptime.Scenario(stats=(("base_movement_velocity_+%", 30, "boots"),))
    single = uptime.Scenario(stats=(("movement_speed_is_only_base_+1%_per_x_evasion_rating", 600, "unique"),))
    ignore = uptime.Scenario(stats=(("ignore_armour_movement_penalties", 1, "node"),))
    runs = {"no_nodes": (replace(build, nodes=(), items=()), route), "body_armour": (replace(build, nodes=()), route),
            "body_armour_ignored": (replace(build, nodes=()), replace(route, uptime=ignore)),
            "nodes": (build, route), "nodes_boots": (build, replace(route, uptime=haste)), "single_modifier": (build, replace(route, uptime=single)),
            "sprint": (build, replace(route, mode="sprint")), "roll": (build, replace(route, mode="roll")),
            "blink": (build, replace(route, mode="blink", skill=("BlinkPlayer", 20))),
            "blink_sand": (build, replace(route, leg_units=200, mode="blink", skill=("BlinkSandPlayer", 20))),
            "charge": (build, replace(route, mode="charge", skill=("StampedePlayer", 20))),
            "charge_shield": (build, replace(route, mode="charge", skill=("ShieldChargePlayer", 20))),
            "charge_rampage": (replace(build, items=(body, talisman)), replace(route, mode="charge", skill=("BearRampagePlayer", 20))),
            "charge_no_weapon": (build, replace(route, mode="charge", skill=("BearRampagePlayer", 20))),
            "fight": (build, replace(route, fight_units=6000)), "fight_arc": (replace(build, skill="ArcPlayer"), replace(route, fight_units=6000)),
            "fight_mobility": (build, replace(route, fight_units=6000, uptime=uptime.Scenario(supports=("SupportMobilityPlayer",)))),
            "best": (build, Scenario(60)), "best_far": (build, Scenario(300)), "best_far_slowed": (build, Scenario(300, slows=chilled)),
            "best_far_slowed_potency": (build, Scenario(300, slows=chilled, uptime=potency)),
            "slowed": (build, replace(route, slows=chilled)), "slowed_potency": (build, replace(route, slows=chilled, uptime=potency)),
            "hinder": (build, replace(route, slows=(Slow(30, 0.5, "movement"),))), "fight_slowed": (build, replace(route, fight_units=6000, slows=chilled)),
            "fight_no_contact": (build, replace(route, fight_units=6000, contact_percent=None)),
            "leap_slam": leap("LeapSlamPlayer", "mace"), "leap_slam_hit": leap("LeapSlamPlayer", "mace", charge_hits=1),
            "leap_molten_crash": leap("MoltenCrashPlayer", "talisman"), "leap_wolf_pounce": leap("WolfPouncePlayer", "talisman", form="werewolf"),
            "leap_thunderous": leap("ThunderousLeapPlayer", "spear"), "leap_vaulting": leap("VaultingImpactPlayer", "staff"),
            "leap_wrong_weapon": leap("LeapSlamPlayer", "spear"), "werewolf": (build, Scenario(60, form="werewolf")),
            "buff": (build, replace(route, buffs=(("BastionOfLightPlayer", 20, 0.5),)))}
    # the attack speed read for travel skills against the rate the hit model times a default mace attack at
    strike = replace(armed["mace"], skill="Melee2HMacePlayer")
    use, percent = sc.replay.attack_speed(sc._request(strike, enemy, {}))
    timed = sc.score(strike, enemy)
    print("attack speed", use, percent, timed.status, timed.reasons, float(timed.rate or 0), 1e8 / float(use * percent))
    out = {"attack_speed": {"timed": str(timed.rate), "read": float(f"{1e8 / float(use * percent):.10g}")}, "snapshots": {k: content_hash(v) for k, v in snaps.items()}, "nodes": {str(g): s for s, g in found.items()}, "runs": {}}
    for name, (b, scenario) in runs.items():
        d = sc.score_movement(b, enemy, scenario).as_dict()
        out["runs"][name] = d
        print(name, d["status"], d["dps"], d["reasons"], d["speed"].get("units_per_s"), d["travel"], d["action"].get("average_multiplier"),
              [r[1] for r in d["consumed"]], d["coverage"])
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
