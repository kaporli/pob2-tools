"""Dev run of the opt-in held buffs score (#351) on the real client snapshots.

    python scripts/check_held_buffs_score.py --install <PoE2 Steam dir> --tools <client tools> --json FILE

Scores a Witch (level 90, Arc) and a Monk with a quarterstaff (Tempest Flurry) against a level 82 enemy that hits with every damage type:
each buff skill of the model at its highest common level, each kind of Archon, each event support, and a sweep of every stat that scales an
Archon or a held buff. Every stat `combat.standing_buffs` claims is changed in the snapshot and has to move the score. Fails when a refused case
is not expected, when a helpful stat lowers the damage per second or when a claimed stat moves nothing.
"""
import argparse
import copy
import json
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import ailments as ailment_catalog, aura_effects as aura_catalog, debuffs as debuff_catalog, dot_rules as dot_catalog, elemental_ailments, held_buffs as held_catalog, skill_buffs, stun as stun_catalog, sustain as sustain_catalog  # noqa: E402
from pob2opt.combat import buffs, dot_rules, enemy_presets, held_buffs as hb, standing_buffs as sb  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs, modes  # noqa: E402

STAFF = "Metadata/Items/Weapons/TwoHandWeapons/Staves/FourQuarterstaff3Endgame"
ARMOUR = "Metadata/Items/Armours/BodyArmours/FourBodyStrDex9"
# Passives (graph ids) that hold an Archon stat, and the Mana one that gives Elemental Archon.
NODES = {"duration": 5695, "recovery": 17061, "effect": 50535, "no recovery": 26214, "crit": 11428, "resistance": 41394}
MANA_NODE = 27434
STEPS = (0, 10, 25, 50, 100, 200, 400)
SWEEPS = {hb.ARCHON_DURATION: "archon", hb.ARCHON_EFFECT: "archon", hb.ARCHON_EFFECT_MORE: "archon", hb.EXPIRE_DELAY: "archon",
          hb.ARCHON_CRIT: "archon", "skill_effect_duration_+%": "used", "buff_duration_+%": "used", "base_cooldown_speed_+%": "used",
          "base_cast_speed_+%": "used", "buff_effect_on_self_+%": "used"}


def scorer_of(install, tools):
    snaps = {"buffs": skill_buffs, "sustain": sustain_catalog, "auras": aura_catalog, "held_buffs": held_catalog, "elemental": elemental_ailments, "stun": stun_catalog,
             "ailments": ailment_catalog, "debuffs": debuff_catalog, "dot_rules": dot_catalog}
    hashes = {k: content_hash(v.capture(install, tools)) for k, v in snaps.items()}
    base = {**ref.HASHES, **ref.V4_HASHES, **hashes, "conditions": modes.HASHES["conditions"]}  # the Runic Ward rules, for Leylines
    base.pop("item_quality", None)
    return cs.from_client(install, tools, base, supports="v4", passives="v4", round3=True), hashes


def summary(out):
    if out.status != "scored":
        return {"status": out.status, "reasons": list(out.reasons)}
    d = out.as_dict()
    return {"status": out.status, "dps": float(out.dps), "community_dps": float(out.community.dps), "using_share": float(out.using_share),
            "buffs": d["buffs"], "mana": d["mana"], "minion_dps": d["minion_dps"], "ehp": d["survival"]["ehp"],
            **{k: d["survival"].get(k) for k in ("armour", "evasion", "survives", "resistances")},
            "life_per_s": (d["survival"].get("recovery") or {}).get("life_per_s"), "states": len(out.states)}


def claimed_stats(sc, enemy, arc, strike):
    """{"skill stat": [score before, after]} with each stat `combat.standing_buffs` claims (and the repeat flag of Time of Need) changed in the
    snapshot, and the ones that moved nothing. A score is the dps, the armour and the least enemy hit (in sixteenths of the preset's) that kills:
    never the buff's own report. The build has 3000 Energy Shield and 20000 Evasion."""
    out, still = {}, []
    scenario = hb.Scenario(events=(("armour_broken", F(1, 10)),), stats=(("sweep", "base_cooldown_speed_+%", 50),))
    pools = tuple(hb.row("check", "", n, "BASE", v) for n, v in (("EnergyShield", 3000), ("Evasion", 20000), ("Life", 3000), ("Armour", 1000)))
    preset = enemy_presets.natural(sc.monsters, sc.rules, 82)
    foes = [cs.profile(preset, {"physical": 1}, F(n, 16), crit_chance=0, hit_rate=1, window_s=30) for n in range(1, 129)]

    def read(effect, snap):
        kept, sc.held_buffs = sc.held_buffs, snap
        try:
            low, high = 0, len(foes)
            while low < high:  # the first enemy hit the build does not survive
                mid = (low + high) // 2
                got = sc.score_held_buffs(arc((effect,), extra_defence_rows=pools), foes[mid], scenario)
                low, high = (mid + 1, high) if got.survival["survives"] else (low, mid)
            got = sc.score_held_buffs(arc((effect,), extra_defence_rows=pools), foes[0], scenario)
        finally:
            sc.held_buffs = kept
        return [float(got.dps), got.survival["armour"], low + 1]

    for effect, stats in {**sb.SKILL_READ, "TimeOfNeedPlayer": (sb.REPEAT_RECOVERY,)}.items():
        plain = read(effect, sc.held_buffs)
        for stat in stats:
            snap = copy.deepcopy(sc.held_buffs)
            own = snap["skills"][effect]["levels"]["20"]["stats"]
            # Off for a flag; a rate so low that it binds for Corrupted Blood; else a tenth, or ten times an interval or what the skill takes.
            up = stat in (sb.REPEAT, "critical_chance_against_aura_apply_brittle_every_x_ms", "life_remnants_spawn_remnant_on_hit_vs_enemy_every_X_ms")
            own[stat] = (0 if stat == sb.REPEAT_RECOVERY else 5 if stat.endswith("corrupted_blood_per_second") else own[stat] * 10 if up
                         else max(own[stat] // 10, 1))
            pair = [plain, read(effect, snap)]
            out[f"{effect} {stat}"] = pair
            if pair[0] == pair[1]:
                still.append(f"claim {effect} {stat}")
    contagion = dot_rules.Scenario(enemy_level=82, dot_skills=(("ContagionPlayer", 20),))
    for effect in sb.WITHERING:
        plain = sc.score_dot(arc(), enemy, contagion)
        base = sc.score_dot(arc((effect,)), enemy, contagion)
        out[f"{effect} dot"] = [str(plain.reasons or float(plain.dps)), str(base.reasons or float(base.dps)), float((base.withered or {}).get("stacks", 0))]
        if base.status != "scored" or plain.status != "scored" or not base.dps > plain.dps:
            still.append(f"claim {effect}")
            continue
        for stat in (sb.DURATION, sb.WITHER_EVERY):
            kept, sc.buffs = sc.buffs, copy.deepcopy(sc.buffs)
            for part in sc.buffs["skills"][effect]["sets"]:
                for own in (part["constants"], *part["levels"].values()):
                    if stat in own:
                        own[stat] *= 3 if stat == sb.WITHER_EVERY else 1
                        own[stat] //= 1 if stat == sb.WITHER_EVERY else 3
            moved = sc.score_dot(arc((effect,)), enemy, contagion).dps != base.dps
            sc.buffs = kept
            out[f"{effect} {stat}"] = moved
            if not moved:
                still.append(f"claim {effect} {stat}")
    near, far = (sc.score_held_buffs(arc(("MalicePlayer",), distance=5), enemy, hb.Scenario(stats=x)).dps for x in ((("t", "presence_area_+%", 60),), ()))
    twice = sc.score_held_buffs(arc(("MalicePlayer",), distance=5), enemy, hb.Scenario(stats=(("t", "unique_double_presence_radius", 1),))).dps
    out["presence area, doubled radius"] = [near > far, twice > far]
    still += [] if near > far and twice > far else ["claim Presence radius"]
    for stat, event in hb.PLAYER_GAINS["undeath"].items():
        got = sc.score_held_buffs(arc(), enemy, hb.Scenario(minion_dps=1000, stats=(("t", stat, 40),), events=((event, F(1, 2)),)))
        out[f"undeath {event}"] = float(got.minion_dps)
        still += [] if got.minion_dps > 1000 else [f"claim {stat}"]
    return out, still


def rows_of(sc):
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)},
                       F(1, 2), crit_chance=5, hit_rate=1 / 0.7)

    def arc(skills=(), **kw):
        return cs.Build("Witch", 90, "ArcPlayer", 20, rewards="all", enemy_level=82, rarity="Unique",
                        buffs=tuple(buffs.BuffSkill(x, 20) for x in skills), **kw)

    staff = ({"slot": "Weapon 1", "base_id": STAFF, "mods": [], "quality": 0},)

    def strike(skills=(), **kw):
        return cs.Build("Monk", 90, "TempestFlurryPlayer", 20, items=staff, rewards="all", enemy_level=82, rarity="Unique",
                        buffs=tuple(buffs.BuffSkill(x, 20) for x in skills), **kw)

    out, wrong = {}, []

    def case(name, build, scenario=None):
        got = sc.score_held_buffs(build, enemy, scenario)
        out[name] = summary(got)
        if got.status != "scored":
            wrong.append(name)
        return got

    case("arc", arc())
    for effect in held_catalog.SKILLS:
        case(f"arc {effect}", arc((effect,)))
    case("staff", strike())
    for effect in held_catalog.SKILLS:
        case(f"staff {effect}", strike((effect,)), hb.Scenario(events=(("shock", F(1)),)))
    for sid in held_catalog.SUPPORTS:
        case(f"staff {sid}", strike(), hb.Scenario(supports=((sid, 1),), events=tuple((e, F(1, 10)) for e in hb.EVENTS)))
    for kind in sorted(set(hb.ARCHON_BUFF) - {"chayula"}):
        case(f"arc archon {kind}", arc(), hb.Scenario(archon=kind, minion_dps=1000))
    for sid in held_catalog.SUPPORTS + ("SupportArbitersIgnitionPlayer",):
        case(f"arc {sid}", arc(), hb.Scenario(supports=((sid, 1),), events=(("kill_ignited", F(1, 2)), ("cull_shocked", F(1, 10)))))
    elemental = hb.Scenario(archon="elemental")
    for name, node in NODES.items():  # allocated passives, not scenario rows: the stat has to be read from the build and move something
        got = case(f"arc archon node {name}", arc(nodes=(node,)), elemental)
        plain = sc.score_held_buffs(arc(), enemy, elemental)
        if got.status == "scored" and (not any(str(r[0]) == f"passive:{node}" for r in got.consumed)
                                       or (got.dps, got.survival["resistances"]) == (plain.dps, plain.survival["resistances"])):
            wrong.append(f"arc archon node {name}")
    case("arc mana node", arc(nodes=(MANA_NODE,)))
    worn = ({"slot": "Body Armour", "base_id": ARMOUR, "mods": [], "quality": 0},)
    bare = case("arc armour", arc(items=worn))
    for effect in ("WindDancerPlayer", "ArcticTombPlayer", "ChargeRegulationPlayer", "TimeOfNeedPlayer"):
        got = case(f"arc armour {effect}", arc((effect,), items=worn))
        if got.status == "scored" and got.survival == bare.survival:
            wrong.append(f"arc armour {effect}")
    # More Mana or a lower cost gains these later: the client counts Mana spent against the maximum. Reported, not judged.
    for name, build in (("mana node", arc(nodes=(MANA_NODE,))), ("arcane surge", arc())):
        surge = () if build.nodes else ((hb.SURGE, 1),)
        out[f"mana maximum: {name}"] = [float(sc.score_held_buffs(replace(build, extra_defence_rows=(
            hb.row("sweep", "", "Mana", "BASE", n),) if n else ()), enemy, hb.Scenario(supports=surge)).dps) for n in (0, 200, 1000, 5000)]
        out[f"mana cost: {name}"] = [float(sc.score_held_buffs(build, enemy, hb.Scenario(supports=surge, stats=(
            ("sweep", "base_mana_cost_-%", n),) if n else ())).dps) for n in (0, 25, 50, 90)]
    every = tuple((e, F(1, 10)) for e in hb.EVENTS)
    for sid in sc.held_buffs["supports"]:  # an event support the build wears: the hit model refuses it, or both readings agree
        level = min(map(int, sc.held_buffs["supports"][sid]["levels"]))
        worn_support = sc.score_held_buffs(arc(supports=((sid, level),)), enemy, hb.Scenario(events=every))
        declared = sc.score_held_buffs(arc(), enemy, hb.Scenario(supports=((sid, level),), events=every))
        out[f"arc wears {sid}"] = summary(worn_support)
        if worn_support.status == "scored" and worn_support.dps > declared.dps:
            wrong.append(f"arc wears {sid}")
    for stat, group in SWEEPS.items():
        for base, build, extra in ((("elemental archon", arc(), {"archon": "elemental", "minion_dps": 0}),) if group == "archon" else
                                   ((e, arc((e,)), {}) for e in ("PinnacleOfPowerPlayer", "BlessingOfLunarisPlayer", "UnboundAvatarPlayer"))):
            values = []
            for n in STEPS:
                got = sc.score_held_buffs(build, enemy, hb.Scenario(stats=(("sweep", stat, n),) if n else (), **extra))
                values.append(None if got.status != "scored" else float(got.dps))
            out[f"sweep {stat}: {base}"] = values
            if None in values or any(b < a - 1e-9 for a, b in zip(values, values[1:])):
                wrong.append(f"sweep {stat}: {base}")
    out["claims"], still = claimed_stats(sc, enemy, arc, strike)
    return out, wrong + still


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    sc, hashes = scorer_of(args.install.resolve(), args.tools.resolve())
    rows, wrong = rows_of(sc)
    for name, r in rows.items():
        print(name, r if isinstance(r, list) or name == "claims" else {k: r.get(k) for k in ("status", "dps", "ehp", "reasons") if k in r})
    print("wrong:", wrong)
    if args.json:
        args.json.write_text(json.dumps({"rule": sc.rule + hb.SUFFIX, "snapshots": hashes, "rows": rows}, indent=1, sort_keys=True,
                                        default=str) + "\n", encoding="utf-8", newline="\n")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
