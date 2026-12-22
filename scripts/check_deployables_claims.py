"""Score every stat the deployables model claims with and without it (#333): the numbers behind `combat.deployables` claims.

A stat claimed without a declared input must change the dps of a totem, ballista or trap under the default scenario. A stat that needs a
declared input must not, and must change it under a scenario that declares the input (the stored uses of a trap change a report field
only). The deployers' own stats are raised in the snapshot itself. The banner rows do the same for `combat.banners`: Earthquake with a mace
and War Banner, against each enemy rarity.

    python scripts/check_deployables_claims.py --install GAME --tools TOOLS --pin cost=H ... --pin deployables=H --pin buffs=H --json out.json
"""
import argparse
import copy
import json
from fractions import Fraction
from pathlib import Path

from check_deployables_pob import DEFAULT_PINS, WEAPONS

LEVEL = 10
VALUE = {"number_of_additional_totems_allowed": 1, "additional_ballista_totems_allowed": 1, "base_number_of_traps_allowed": 1,
         "totem_skill_gem_level_+": 1, "trap_skill_gem_level_+": 1, "hazard_skill_gem_level_+": 1, "trap_skill_added_cooldown_count": 1,
         "base_limit_+": 1, "elemental_skill_limit_+": 1, "additional_melee_attacking_totems_allowed": 1,
         "additional_attacking_totems_allowed": 1, "when_placing_a_ballista_totem_place_totems_equal_to_your_max_totem_count": 1,
         "trap_implicit_trap_rearm_time_override_ms": 4000, "totem_duration_+%": -30, "totem_elemental_resistance_%": -20,
         "totems_regenerate_%_life_per_minute": 300}
# (deployer, class, weapon, socketed skill)
SUBJECTS = (("DarkEffigyPlayer", "Witch", None, None), ("ShockwaveTotemPlayer", "Warrior", "mace", None),
            ("SiegeBallistaPlayer", "Mercenary", "crossbow", None), ("FireTrapThrowPlayer", "Ranger", "trap", None),
            ("SummonMetaTotemSpellTotemPlayer", "Witch", None, "FireboltPlayer"),
            ("AncestralWarriorTotemPlayer", "Warrior", "mace", "EarthquakePlayer"),
            ("MetaMortarCannonPlayer", "Mercenary", "crossbow", "ExplosiveGrenadePlayer"),
            ("IzarosPrototypePlayer", "Ranger", "trap", "FireTrapThrowPlayer"))
ELEMENTAL = ("FlameEffigyPlayer", "Witch", None, None)  # the only totem scored with an elemental type
TOTEM_SPEED_NODE = 24259  # a passive node whose only stat is attack_speed_+%_while_totem_active


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--pin", action="append", default=[], metavar="NAME=HASH")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    from pob2opt.combat import banners, deployables as dep, enemy_presets, incoming
    from pob2opt.combat.buffs import BuffSkill
    from pob2opt.combat.mitigation import Enemy
    from pob2opt.evaluation import client_score as cs
    scorer = cs.from_client(args.install.resolve(), args.tools.resolve(), {**DEFAULT_PINS, **dict(p.split("=", 1) for p in args.pin)},
                            deployables=True)
    preset = enemy_presets.natural(scorer.monsters, scorer.rules, 50)
    hit = incoming.Hit((("physical", 200), ("fire", 1600)), preset.stats.accuracy, 5, scorer.rules.monster_crit_bonus, (), 0, 1 / 0.7)
    enemy = cs.EnemyProfile("natural 50, no armour, evasion or resistance", Enemy(), hit, 10.0)
    raw_stats, buff_raw, extra = scorer.raw_stats, scorer._buff_raw, []
    scorer.raw_stats = lambda build: raw_stats(build) + extra
    scorer._buff_raw = lambda build: buff_raw(build) + extra
    declared = {dep.HITS: dep.Scenario(hits_per_second=2), dep.WAIT: dep.Scenario(wait_us=30 * 10 ** 6), dep.NEAR: dep.Scenario(totems_near=2),
                dep.RAGE: dep.Scenario(counts={"rage": 20}), dep.CURSES: dep.Scenario(counts={"curses_on_self": 2}),
                dep.CHARGES: dep.Scenario(charges_per_s={"endurance": 1})}

    known = {}

    def dps(subject, scenario, stats, supports=(), nodes=()):
        key = (subject, repr(scenario), tuple(sorted(stats.items())), supports, nodes)
        if key not in known:
            known[key] = score(subject, scenario, key[2], supports, nodes)
        return known[key]

    def score(subject, scenario, stats, supports, nodes):
        eff, cls, weapon, inner = subject
        items = ({"slot": "Weapon 1", "base_id": WEAPONS[weapon][1], "mods": []},) if weapon else ()
        extra[:] = [("probe", s, v) for s, v in stats]
        r = scorer.score_deployed(cs.Build(cls, 50, eff, LEVEL, nodes, items, supports, None), enemy, scenario,
                                  dep.Socketed(inner, LEVEL) if inner else None)
        return r.dps if r.status == "scored" else None

    def changed(scenario, base, stats=None, supports=()):
        out = {}
        for subject in (*SUBJECTS, ELEMENTAL) if "elemental_skill_limit_+" in (stats or {}) else SUBJECTS:
            a, b = dps(subject, scenario, base), dps(subject, scenario, {**base, **(stats or {})}, supports)
            if a and b and a != b:
                out[subject[0]] = str(round(Fraction(b, a), 6))
        return out

    rows, bad = [], []
    for stat, (_, why, needs) in dep.MOD_CLAIMS.items():
        if stat == dep.TOTEM_ACTIVE_SPEED:  # applied by the hit model from a worn mod or a node, not by the plan
            pairs = {s[0]: (dps(s, dep.Scenario(), {}), dps(s, dep.Scenario(), {}, nodes=(TOTEM_SPEED_NODE,))) for s in SUBJECTS}
            got = {k: str(round(Fraction(b, a), 6)) for k, (a, b) in pairs.items() if a and b and a != b}
            rows.append({"stat": stat, "in": "nodes", "default": got, "reason": why})
            bad += [] if got and "FireTrapThrowPlayer" not in got else [stat]
            continue
        add = {stat: VALUE.get(stat, 20)}
        base = {dep.DEVOTION: 50} if stat.endswith("_per_10_devotion") else {}
        got = changed(dep.Scenario(), base, add)
        row = {"stat": stat, "in": "mods", "default": got, **({"reason": why} if why else {})}
        if needs:
            scenario = declared[needs]
            if stat == dep.REARM_TIME[0]:
                scenario, base = dep.Scenario(wait_us=2 * 10 ** 7), {dep.REARM_CHANCE[0]: 100}  # thrown traps leave some of the limit free
            if stat == dep.TOTEM_RESIST_MAX[0]:
                base = {dep.TOTEM_RESIST[0]: 100}  # past the cap: the skill's own resistance is 0 at LEVEL
            row.update(declares=needs, declared=changed(scenario, base, add))
            bad += [] if row["declared"] and not got else [stat]
        else:
            bad += [] if bool(got) != (stat in dep.TRAP_USES) else [stat]
        rows.append(row)
    for sid, entry in sorted(scorer.deployables["supports"].items()):
        stats = {**{s: 1 for s in entry["implicit"]}, **entry["constants"], **entry["levels"].get("1", {}).get("stats", {})}
        read = sorted(set(stats) & set(dep.SUPPORT_CLAIMS))
        if read:
            row = {"support": sid, "stats": read, "in": "supports", "default": changed(dep.Scenario(), {}, None, ((sid, 1),)),
                   "with_40_more_totems": changed(dep.Scenario(), {"number_of_additional_totems_allowed": 40}, None, ((sid, 1),))}
            for needs in sorted({dep.SUPPORT_CLAIMS[s][2] for s in read} - {""}):
                row[needs] = changed(declared[needs], {}, None, ((sid, 1),))
            rows.append(row)
    snapshot = scorer.deployables
    for stat, needs in dep.DEPLOYER_CLAIMS.items():
        got, later = {}, {}
        for subject in SUBJECTS:
            d = copy.deepcopy(snapshot["deployers"][subject[0]])
            held = d["constants"] if stat in d["constants"] else d["levels"][str(LEVEL)]["stats"]
            if d["kind"] == "trap" or stat not in held:
                continue
            for out, scenario in ((got, dep.Scenario()), *(((later, declared[needs]),) if needs else ())):
                before = dps(subject, scenario, {})
                held[stat] += 1 if held[stat] < 10 and "resistance" not in stat else -held[stat] // 5 if stat == dep.FIXED_LIMIT else 30
                scorer.deployables = {**snapshot, "deployers": {**snapshot["deployers"], subject[0]: d}}
                after = score(subject, scenario, (), (), ())
                scorer.deployables = snapshot
                if before and after and before != after:
                    out[subject[0]] = str(round(Fraction(after, before), 6))
        rows.append({"stat": stat, "in": "deployer", "default": got, **({"declares": needs, "declared": later} if needs else {})})
        bad += [] if (later and not got if needs else got) else [stat]
    mace = ({"slot": "Weapon 1", "base_id": WEAPONS["mace"][1], "mods": []},)

    def banner(rarity, stats, supports=()):
        extra[:] = [("probe", s, v) for s, v in stats.items()]
        build = cs.Build("Warrior", 50, "EarthquakePlayer", LEVEL, (), mace, (), None, rarity=rarity)
        r = scorer.score_banner(build, enemy, BuffSkill("WarBannerPlayer", LEVEL, supports))
        if r.status != "scored":
            raise ValueError("; ".join(r.reasons))
        return r

    plain = {r: banner(r, {}) for r in ("Normal", "Magic", "Rare", "Unique")}
    for rarity, r in plain.items():
        rows.append({"banner": "WarBannerPlayer", "rarity": rarity, "dps_over_without": str(round(Fraction(r.dps, r.dps_without), 6)),
                     "with_over_without": str(round(Fraction(r.dps_with, r.dps_without), 6)), "uptime": str(round(r.uptime, 6)),
                     "off_s": str(round(r.report["off_s"], 3)), "glory_per_second_without": str(r.report["glory_per_second_without"])})
    for stat, supports in [(s, ()) for s in banners.PARTIAL_MOD_STATS] + [(banners.REQUIRED_FINAL, (("SupportDaressosPassionPlayer", 1),))]:
        got = banner("Rare", {} if supports else {stat: VALUE.get(stat, 20)}, supports)
        ratio = Fraction(got.dps, plain["Rare"].dps)
        rows.append({"stat": stat, "in": "banner", "default": {"EarthquakePlayer": str(round(ratio, 6))} if ratio != 1 else {}})
        bad += [] if ratio != 1 else [stat]
    print(len(rows), "rows; not as claimed:", bad or "none")
    if args.json:
        args.json.write_text(json.dumps({"level": LEVEL, "rows": rows}, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
