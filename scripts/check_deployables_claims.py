"""Score every stat the deployables model claims with and without it (#333): the numbers behind `combat.deployables` claims.

Seven deployers, three with a socketed skill, and two more for the stats only they show. A claimed stat must change the dps of every totem,
ballista or trap of its kind; the ones it cannot change are named in STILL with the client rule, and must not move. A stat claimed without a
declared input is scored under the default scenario (BIND: with a build whose placements bind, for the stats of placement and duration). A
stat that needs a declared input must do nothing by default and act when the scenario declares it. The deployers' own stats are raised in
the snapshot itself. The banner rows do the same for `combat.banners`: Earthquake with a mace and War Banner, against each enemy rarity.

    python scripts/check_deployables_claims.py --install GAME --tools TOOLS --pin cost=H ... --pin deployables=H --pin buffs=H --pin resources=H --json out.json
"""
import argparse
import copy
import json
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from check_deployables_pob import DEFAULT_PINS, WEAPONS

LEVEL = 10
BASES = {**{k: v[1] for k, v in WEAPONS.items()}}
VALUE = {"number_of_additional_totems_allowed": 1, "additional_ballista_totems_allowed": 1, "base_number_of_traps_allowed": 1,
         "totem_skill_gem_level_+": 1, "trap_skill_gem_level_+": 1, "hazard_skill_gem_level_+": 1, "trap_skill_added_cooldown_count": 1,
         "base_limit_+": 1, "elemental_skill_limit_+": 1, "additional_melee_attacking_totems_allowed": 1,
         "additional_attacking_totems_allowed": 1, "when_placing_a_ballista_totem_place_totems_equal_to_your_max_totem_count": 1,
         "trap_implicit_trap_rearm_time_override_ms": 4000, "totem_duration_+%": 20, "totem_elemental_resistance_%": -20,
         "totems_regenerate_%_life_per_minute": 300}
# (deployer, class, weapon, socketed skill)
DARK, SHOCK, SIEGE, SPELL, WARRIOR, CANNON, IZARO, TRAP = (
    "DarkEffigyPlayer", "ShockwaveTotemPlayer", "SiegeBallistaPlayer", "SummonMetaTotemSpellTotemPlayer", "AncestralWarriorTotemPlayer",
    "MetaMortarCannonPlayer", "IzarosPrototypePlayer", "FireTrapThrowPlayer")
# (deployer, class, weapon, socketed skill)
SUBJECTS = ((DARK, "Witch", None, None), (SHOCK, "Warrior", "mace", None), (SIEGE, "Mercenary", "crossbow", None),
            (SPELL, "Witch", None, "FireboltPlayer"), (WARRIOR, "Warrior", "mace", "EarthquakePlayer"),
            (CANNON, "Mercenary", "crossbow", "ExplosiveGrenadePlayer"), (IZARO, "Ranger", "trap", TRAP), (TRAP, "Ranger", "trap", None))
ELEMENTAL = ("FlameEffigyPlayer", "Witch", None, None)  # the only totem scored with an elemental type
# A build in which the time to place a totem is what limits their number: a large limit and a short duration.
BIND = {"number_of_additional_totems_allowed": 40, "totem_duration_+%": -90}
NO_HIT = "it has no hit and no skill of its own"
FIXED = "the client fixes its limit"
SPELLS, ATTACKS = "its skill is a spell", "its skill is an attack"
COOLDOWN = "its cooldown is longer than the placement"
OTHER_KIND = "another kind of totem"
NOT_A_CANNON_SPEED = "the cooldown of the grenade is longer than the attack time"
WAITING = "traps set off at once leave the limit free: it binds once they wait for an enemy"
LEVEL_OF_GEM = "raises the totem gem, not the socketed one: only its limit at some levels and its life"
_SPEED = {IZARO: NO_HIT, CANNON: NOT_A_CANNON_SPEED}
_ATTACK, _CAST = {DARK: SPELLS, SPELL: SPELLS, **_SPEED}, {**dict.fromkeys((SHOCK, SIEGE, WARRIOR), ATTACKS), **_SPEED}
STILL = {**dict.fromkeys(("totem_skill_attack_speed_+%", "totems_attack_speed_+%_per_active_totem", "attack_speed_+%_while_totem_active"), _ATTACK),
         **dict.fromkeys(("totem_skill_cast_speed_+%", "totems_spells_cast_speed_+%_per_active_totem"), _CAST),
         "ascendency_tactician_totem_skill_speed_+%_final": _SPEED, "ballista_attack_speed_+%": {CANNON: NOT_A_CANNON_SPEED},
         **dict.fromkeys(("number_of_additional_totems_allowed", "number_of_totems_allowed_is_1"), {WARRIOR: FIXED}),
         "base_limit_+": {WARRIOR: FIXED, TRAP: WAITING},
         **dict.fromkeys(("base_number_of_traps_allowed", "trap_implicit_trap_rearm_time_override_ms", "trap_arming_duration_+%"), {TRAP: WAITING}),
         "totem_skill_gem_level_+": {IZARO: NO_HIT, **dict.fromkeys((SPELL, WARRIOR, CANNON), LEVEL_OF_GEM)},
         "summon_totem_cast_speed_+%": {CANNON: COOLDOWN},
         "additional_melee_attacking_totems_allowed": dict.fromkeys((DARK, SPELL, IZARO, SIEGE, CANNON, WARRIOR), OTHER_KIND),
         "additional_attacking_totems_allowed": {**dict.fromkeys((DARK, SPELL, IZARO), OTHER_KIND), WARRIOR: FIXED},
         **dict.fromkeys(("totem_damage_+%", "totem_damage_+%_per_10_devotion", "totem_damage_+%_per_rage",
                          "totem_damage_+%_per_active_curse_on_self", "damage_+%_final_per_totem_in_radius_from_support_greatwood"), {IZARO: NO_HIT}),
         "totem_skill_skill_speed_+%_per_second_of_totem_current_lifetime_up_to_cap": _SPEED,
         **dict.fromkeys(("placing_traps_cooldown_recovery_+%", "trap_rearm_surpassing_%_chance", "hazard_rearm_surpassing_%_chance",
                          "support_trap_damage_+%_final", "support_clustertrap_damage_+%_final", "support_multithrow_damage_+%_final"),
                         {IZARO: "its pulses rearm every trap, and its own gem takes no trap support"})}
TOTEM_SPEED_NODE = 24259  # a passive node whose only stat is attack_speed_+%_while_totem_active


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--pin", action="append", default=[], metavar="NAME=HASH")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    from pob2opt.catalog import deployables as catalog
    from pob2opt.combat import banners, deployables as dep, enemy_presets, incoming, resources
    from pob2opt.combat.buffs import BuffSkill
    from pob2opt.combat.mitigation import Enemy
    from pob2opt.evaluation import client_score as cs
    scorer = cs.from_client(args.install.resolve(), args.tools.resolve(), {**DEFAULT_PINS, **dict(p.split("=", 1) for p in args.pin)},
                            deployables=True)
    preset = enemy_presets.natural(scorer.monsters, scorer.rules, 50)
    hit = incoming.Hit((("physical", 200), ("fire", 1600), ("chaos", 200)), preset.stats.accuracy, 5, scorer.rules.monster_crit_bonus, (), 0, 1 / 0.7)
    enemy = cs.EnemyProfile("natural 50, no armour, evasion or resistance", Enemy(), hit, 10.0)
    raw_stats, buff_raw, extra = scorer.raw_stats, scorer._buff_raw, []
    scorer.raw_stats = lambda build: raw_stats(build) + extra
    scorer._buff_raw = lambda build: buff_raw(build) + extra
    declared = {dep.HITS: dep.Scenario(hits_per_second=6), dep.WAIT: dep.Scenario(wait_us=int(scorer.deployables["game"]["TrapBaseLimit"]) * 6 * 10 ** 6), dep.NEAR: dep.Scenario(totems_near=2),
                dep.RAGE: dep.Scenario(counts={"rage": 20}), dep.CURSES: dep.Scenario(counts={"curses_on_self": 2}),
                dep.CHARGES: dep.Scenario(charges_per_s={"power": 1, "endurance": 1})}

    known = {}

    def dps(subject, scenario, stats, supports=(), nodes=()):
        key = (subject, repr(scenario), tuple(sorted(stats.items())), supports, nodes)
        if key not in known:
            known[key] = score(subject, scenario, key[2], supports, nodes)
        return known[key]

    def score(subject, scenario, stats, supports, nodes):
        eff, cls, weapon, inner = subject
        if scenario.charges_per_s is None:  # the other stats are judged with totems that stand
            scenario = replace(scenario, charges_per_s={"power": 10, "endurance": 10})
        items = ({"slot": "Weapon 1", "base_id": BASES[weapon], "mods": []},) if weapon else ()
        extra[:] = [("probe", s, v) for s, v in stats]
        r = scorer.score_deployed(cs.Build(cls, 50, eff, LEVEL, nodes, items, supports, None), enemy, scenario,
                                  dep.Socketed(inner, LEVEL) if inner else None)
        return r.dps if r.status == "scored" else None

    def refuses(deployer, support):
        return dps(next(s for s in SUBJECTS if s[0] == deployer), dep.Scenario(), {}, ((support, 1),)) is None

    def changed(scenario, base, stats=None, supports=()):
        out = {}
        for subject in (*SUBJECTS, ELEMENTAL) if "elemental_skill_limit_+" in (stats or {}) else SUBJECTS:
            a, b = dps(subject, scenario, base), dps(subject, scenario, {**base, **(stats or {})}, supports)
            if a and b and a != b:
                out[subject[0]] = str(round(Fraction(b, a), 6))
        return out

    def verdict(stat, kinds, got):
        """The deployers of the kind that break the claim: they stay still without a rule in STILL, or move against one."""
        still = STILL.get(stat, {})
        return sorted(s[0] for s in SUBJECTS if kind[s[0]] in kinds and (s[0] in got) == (s[0] in still))

    kind = {s[0]: catalog.kind_of(d["types"], d["implicit"]) for s in SUBJECTS for d in (scorer.deployables["deployers"][s[0]],)}
    rows, bad = [], []

    def add_row(row, stat, kinds, got):
        wrong = verdict(stat, kinds, got)
        still = {k: v for k, v in STILL.get(stat, {}).items() if kind[k] in kinds}
        rows.append({**row, **({"still": still} if still else {}), **({"not_as_claimed": wrong} if wrong else {})})
        bad.extend([(stat, wrong)] if wrong else [])

    for stat, (kinds, why, needs) in dep.MOD_CLAIMS.items():
        row = {"stat": stat, "in": "mods", **({"reason": why} if why else {})}
        if stat == dep.TOTEM_ACTIVE_SPEED:  # applied by the hit model from a worn mod or a node, not by the plan
            pairs = {s[0]: (dps(s, dep.Scenario(), {}), dps(s, dep.Scenario(), {}, nodes=(TOTEM_SPEED_NODE,))) for s in SUBJECTS}
            got = {k: str(round(Fraction(b, a), 6)) for k, (a, b) in pairs.items() if a and b and a != b}
            add_row({**row, "in": "nodes", "default": got}, stat, kinds, got)
            continue
        add = {stat: VALUE.get(stat, 20)}
        binds = stat in (*dep.PLACEMENT_SPEED, *dep.TOTEM_DURATION, *dep.FULL_FORMATION)
        base = {dep.DEVOTION: 50} if stat.endswith("_per_10_devotion") else BIND if binds else {}
        got = changed(dep.Scenario(), base, {**add, **({stat: base[stat] + 20} if stat in base else {})})
        row["placements bind" if binds else "default"] = got
        if stat in dep.TRAP_USES or stat == "elemental_skill_limit_+":
            rows.append(row)  # a report field, and one kind of totem
            bad += [] if bool(got) != (stat in dep.TRAP_USES) else [(stat, sorted(got))]
            continue
        if needs:
            if stat == dep.TOTEM_RESIST_MAX[0]:
                base = {dep.TOTEM_RESIST[0]: 100}  # past the cap: the skill's own resistance is 0 at LEVEL
            row.update(declares=needs, declared=changed(declared[needs], base, add))
            bad += [(stat, "acts without " + needs)] if got else []
            got = row["declared"]
        if WAITING in STILL.get(stat, {}).values():
            thrown = {dep.REARM_CHANCE[0]: 100} if stat == dep.REARM_TIME[0] else {}
            wait = dep.Scenario(wait_us=2 * 10 ** 7) if thrown else declared[dep.WAIT]  # thrown traps leave some of the limit free
            row["waiting"] = changed(wait, thrown, add)
            bad += [] if TRAP in row["waiting"] else [(stat, "waiting trap")]
        add_row(row, stat, kinds, got)
    for sid, entry in sorted(scorer.deployables["supports"].items()):
        stats = {**{s: 1 for s in entry["implicit"]}, **entry["constants"], **entry["levels"].get("1", {}).get("stats", {})}
        read = sorted(set(stats) & set(dep.SUPPORT_CLAIMS))
        if not read:
            continue
        row = {"support": sid, "stats": read, "in": "supports", "default": changed(dep.Scenario(), {}, None, ((sid, 1),)),
               "placements bind": changed(dep.Scenario(), BIND, None, ((sid, 1),)),
               "limit 3": changed(dep.Scenario(), {"number_of_additional_totems_allowed": 2}, None, ((sid, 1),))}
        for needs in sorted({dep.SUPPORT_CLAIMS[s][2] for s in read} - {""}):
            row[needs] = changed(declared[needs], {}, None, ((sid, 1),))
        refused = [why for mark, why in dep.REFUSED_SUPPORTS.items() if mark in stats]
        moved = {k for col in row.values() if isinstance(col, dict) for k in col}
        if refused:
            row["refused"] = refused[0]
            bad += [(sid, "scored")] if moved else []
        rows.append(row)
        if refused:
            continue
        for stat in read:
            kinds, _, needs = dep.SUPPORT_CLAIMS[stat]
            col = (row[needs] if needs else row["limit 3"] if stat in dep.TOTEM_LIMIT_SET else
                   row["placements bind"] if stat in dep.PLACEMENT_SPEED + dep.TOTEM_DURATION + dep.DURATION_FINALS else row["default"])
            if kinds == dep.TOTEMS and stat not in (dep.AGE_SPEED_CAP, dep.NEAR_CAP):  # the caps come with the stat they cap
                wrong = [x for x in verdict(stat, kinds, col) if not refuses(x, sid)]
                if wrong and not (needs == "" and set(wrong) <= set(STILL.get(stat, {}))):  # another stat of the support may move it
                    bad.append((sid, stat, wrong))
            elif not moved:
                bad.append((sid, stat, "nothing moves"))
    snapshot = scorer.deployables
    for stat, needs in dep.DEPLOYER_CLAIMS.items():
        got, later, has = {}, {}, []
        binds = {} if "duration" not in stat else BIND
        for subject in SUBJECTS:
            d = snapshot["deployers"][subject[0]]
            if d["kind"] == "trap" or stat not in {**d["constants"], **d["levels"][str(LEVEL)]["stats"]}:
                continue
            has.append(subject[0])
            with_it = dep.Scenario(charges_per_s={"endurance": 10}) if stat == dep.FIXED_LIMIT else declared.get(needs)  # enough to reach the limit
            for out, scenario in ((got, dep.Scenario(charges_per_s={}) if needs == dep.CHARGES else dep.Scenario()), *(((later, with_it),) if needs else ())):
                raised = copy.deepcopy(d)
                held = raised["constants"] if stat in d["constants"] else raised["levels"][str(LEVEL)]["stats"]
                held[stat] += (30 if "resistance" in stat else 1 if held[stat] < 10 else -2 if stat == dep.FIXED_LIMIT else
                               held[stat] if held[stat] < 1000 else held[stat] // 5)
                before = dps(subject, scenario, binds)
                scorer.deployables = {**snapshot, "deployers": {**snapshot["deployers"], subject[0]: raised}}
                after = score(subject, scenario, tuple(binds.items()), (), ())
                scorer.deployables = snapshot
                if before and after and before != after:
                    out[subject[0]] = str(round(Fraction(after, before), 6))
        row = {"stat": stat, "in": "deployer", "placements bind" if binds else "default": got}
        if needs:
            row.update(declares=needs, declared=later)
            bad += [(stat, "acts without " + needs)] if got else []
        wrong = sorted(set(has) - set(later if needs else got))
        rows.append({**row, **({"not_as_claimed": wrong} if wrong else {})})
        bad += [(stat, wrong)] if wrong else []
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
    for stat, supports in [(s, ()) for s in (*banners.PARTIAL_MOD_STATS, resources.GENERATION[0], resources.GENERATION_BANNER,
                                                  resources.PER_S_BANNER, resources.EXPIRY_GLORY)] + [(resources.REQUIRED_FINAL, (("SupportDaressosPassionPlayer", 1),))]:
        got = banner("Rare", {} if supports else {stat: VALUE.get(stat, 20)}, supports)
        ratio = Fraction(got.dps, plain["Rare"].dps)
        rows.append({"stat": stat, "in": "banner", "default": {"EarthquakePlayer": str(round(ratio, 6))} if ratio != 1 else {}})
        bad += [] if ratio != 1 else [(stat, "banner")]
    print(len(rows), "rows; not as claimed:", bad or "none")
    if args.json:
        args.json.write_text(json.dumps({"level": LEVEL, "rows": rows}, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
