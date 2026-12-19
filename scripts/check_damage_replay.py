"""Audit one primary base hit per client skill level with an independent DAT read."""
import argparse
from collections import Counter
from fractions import Fraction
from pathlib import Path

from pob2opt.catalog import action_profiles, base_damage, skill_costs, skill_timing
from pob2opt.chayula.client import read_tables
from pob2opt.combat.damage_replay import DamageReplay, HitRequest
from pob2opt.combat.encounter import Actor, Target
from pob2opt.domain.identity import content_hash


def check(install, tools, cost_hash, timing_hash, profile_hash, damage_hash):
    costs, timing, profiles, damage = [m.capture(install, tools) for m in
                                       (skill_costs, skill_timing, action_profiles, base_damage)]
    engine = DamageReplay(costs, cost_hash, timing, timing_hash, profiles, profile_hash,
                          damage, damage_hash)
    build, _, _, raw = read_tables(install, tools, damage=True)
    if build != damage["sources"]["steam_build"] or raw["files"] != damage["sources"]["files"]:
        raise ValueError("client changed between reads")
    t = raw["tables"]
    weapons = [w for w in damage["weapons"] if not w["implicit_rows"] and w["damage_min"]
               and w["class_id"] not in ("Talisman", "Crossbow", "TrapTool", "FishingRod")
               and "Dev" not in w["base_id"]]
    stats, gaps = Counter(), Counter()
    effects, records = set(), []
    for row in costs["levels"]:
        eid, ref = row["effect_id"], row["level_row"]
        effect = t["GrantedEffects"][row["effect_row"]]
        active = None if effect["IsSupport"] else t["ActiveSkills"][effect["ActiveSkill"]]
        requirement = active["WeaponRequirements"] if active else None
        allowed = set()
        if requirement is not None:
            refs = t["ActiveSkillWeaponRequirement"][requirement]["WieldableClasses"]
            allowed = {t["WieldableClasses"][i]["ItemClass"] for i in refs}
        weapon = next((w for w in weapons if w["class_row"] in allowed), None)
        weapon_id = weapon["base_id"] if weapon else None
        rate = any(c["type_id"] == "ManaPerMinute" for c in row["components"])
        request = HitRequest(0, eid, row["level"], "target", drain_during_action=rate)

        def run(base):
            return engine.run(Actor(100_000), [Target("target", 10**12)], [request],
                              120_000_000, weapon_id=base)

        report = run(weapon_id)
        if report.status == "unsupported" and report.result is None:
            gaps[report.gaps[0]] += 1
            records.append([ref, report.status])
            continue

        level = t["GrantedEffectStatSetsPerLevel"][report.hits[0].stat_level_row]
        if (row["effect_row"] not in level["GrantedEffects"] or effect["StatSet"] != level["StatSet"]
                or level["GemLevel"] != row["level"] or effect["AdditionalStatSets"]):
            raise ValueError(f"unresolved ownership at {ref}")
        tags = {t["ActiveSkillType"][x]["Id"] for x in active["ActiveSkillTypes"]}
        if "Attack" in tags:
            base = t["WeaponTypes"][weapon["weapon_row"]]
            cls = t["BaseItemTypes"][base["BaseItemType"]]["ItemClass"]
            if cls not in allowed:
                raise ValueError(f"incompatible weapon at {ref}")
            mean = Fraction(base["DamageMin"] + base["DamageMax"], 2)
            expected = int(mean * (1 + Fraction(level["BaseMultiplier"], 10_000)))
            other = next(w for w in weapons if w["class_row"] not in allowed)
            if run(other["base_id"]).status != "unsupported":
                raise ValueError(f"wrong weapon accepted at {ref}")
            stats["attack"] += 1
        else:
            values = dict(zip((t["Stats"][i]["Id"] for i in level["FloatStats"]),
                              level["BaseResolvedValues"], strict=True))
            total = sum(v for k, v in values.items() if k.startswith(
                ("spell_minimum_base_", "spell_maximum_base_")) and k.endswith("_damage"))
            expected = int(Fraction(total, 2))
            stats["spell"] += 1
        if report.result.effective != expected or report.result.raw != expected:
            raise ValueError(f"unexpected damage at {ref}")
        effects.add(eid)
        records.append([ref, report.status, weapon_id, expected])
    print(build, len(effects), dict(stats), sum(gaps.values()), content_hash(records))
    print(dict(gaps))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    for name in ("cost", "timing", "profile", "damage"):
        parser.add_argument("--" + name + "-hash", required=True)
    args = parser.parse_args()
    check(args.install.resolve(), args.tools.resolve(), args.cost_hash, args.timing_hash,
          args.profile_hash, args.damage_hash)
