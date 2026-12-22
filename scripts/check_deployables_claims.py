"""Score every stat the deployables model claims with and without it (#333): the numbers behind `combat.deployables` claims.

A stat of SCALING_* must change the dps of a totem, ballista or trap under the default scenario. A stat of LIMITED_* must not, and must
change it under the scenario its reason names (hazard stats are read for traps, so they change it by default; the stored uses change a
report field only). The banner rows do the same for `combat.banners`: Earthquake with a mace and War Banner, against each enemy rarity.

    python scripts/check_deployables_claims.py --install GAME --tools TOOLS --pin cost=H ... --pin deployables=H --pin buffs=H --json out.json
"""
import argparse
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
SUBJECTS = (("DarkEffigyPlayer", "Witch", None), ("ShockwaveTotemPlayer", "Warrior", "mace"),
            ("SiegeBallistaPlayer", "Mercenary", "crossbow"), ("FireTrapThrowPlayer", "Ranger", "trap"))
ELEMENTAL = ("FlameEffigyPlayer", "Witch", None)  # the only totem scored with an elemental type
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
    hurt = dep.Scenario(hits_per_second=2)
    crowded = {"number_of_additional_totems_allowed": 40}
    waits = dep.Scenario(wait_us=30 * 10 ** 6)

    known = {}

    def dps(subject, scenario, stats, supports=(), nodes=()):
        key = (subject, scenario, tuple(sorted(stats.items())), supports, nodes)
        if key not in known:
            known[key] = score(*key)
        return known[key]

    def score(subject, scenario, stats, supports, nodes):
        eff, cls, weapon = subject
        items = ({"slot": "Weapon 1", "base_id": WEAPONS[weapon][1], "mods": []},) if weapon else ()
        extra[:] = [("probe", s, v) for s, v in stats]
        r = scorer.score_deployed(cs.Build(cls, 50, eff, LEVEL, nodes, items, supports, None), enemy, scenario)
        return r.dps if r.status == "scored" else None

    def changed(scenario, base, stats=None, supports=()):
        out = {}
        for subject in (*SUBJECTS, ELEMENTAL) if "elemental_skill_limit_+" in (stats or {}) else SUBJECTS:
            a, b = dps(subject, scenario, base), dps(subject, scenario, {**base, **(stats or {})}, supports)
            if a and b and a != b:
                out[subject[0]] = str(round(Fraction(b, a), 6))
        return out

    def case(why):
        return (waits, {}) if why == dep._WAIT else (hurt, {}) if why == dep._LIFE else (dep.Scenario(), crowded)

    rows, bad = [], []
    for stat in dep.SCALING_MOD_STATS:
        got = changed(dep.Scenario(), {}, {stat: VALUE.get(stat, 20)})
        rows.append({"stat": stat, "in": "mods", "default": got})
        bad += [] if got else [stat]
    for stat, why in dep.LIMITED_MOD_STATS.items():
        if stat == dep.TOTEM_ACTIVE_SPEED:  # applied by the hit model from a worn mod or a node, not by the plan
            pairs = {s[0]: (dps(s, dep.Scenario(), {}), dps(s, dep.Scenario(), {}, nodes=(TOTEM_SPEED_NODE,))) for s in SUBJECTS}
            got = {k: str(round(Fraction(b, a), 6)) for k, (a, b) in pairs.items() if a and b and a != b}
            rows.append({"stat": stat, "in": "nodes", "default": got, "reason": why})
            bad += [] if got and "FireTrapThrowPlayer" not in got else [stat]
            continue
        add = {stat: VALUE.get(stat, 20)}
        got = changed(dep.Scenario(), {}, add)
        scenario, base = case(why)
        if stat == dep.REARM_TIME[0]:
            scenario, base = dep.Scenario(wait_us=2 * 10 ** 7), {dep.REARM_CHANCE[0]: 100}  # thrown traps leave some of the limit free
        if stat == dep.TOTEM_RESIST_MAX[0]:
            base = {dep.TOTEM_RESIST[0]: 100}  # past the cap: the skill's own resistance is 0 at LEVEL
        later = changed(scenario, base, add)
        rows.append({"stat": stat, "in": "mods", "default": got, "limited_case": later, "reason": why})
        ok = bool(got) if why == dep._HAZARD else not got and bool(later) != (stat in dep.TRAP_USES)
        bad += [] if ok else [stat]
    for sid, entry in sorted(scorer.deployables["supports"].items()):
        stats = {**{s: 1 for s in entry["implicit"]}, **entry["constants"], **entry["levels"].get("1", {}).get("stats", {})}
        read = sorted(set(stats) & set(dep.PARTIAL_SUPPORT_STATS))
        if read:
            rows.append({"support": sid, "stats": read, "in": "supports", "default": changed(dep.Scenario(), {}, None, ((sid, 1),)),
                         "with_40_more_totems": changed(dep.Scenario(), crowded, None, ((sid, 1),)),
                         "hits_on_totem": changed(hurt, {}, None, ((sid, 1),)),
                         "two_totems_near": changed(dep.Scenario(totems_near=2), {}, None, ((sid, 1),)),
                         "waiting_traps": changed(waits, {}, None, ((sid, 1),))})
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
