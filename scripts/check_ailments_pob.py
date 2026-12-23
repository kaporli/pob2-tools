"""Dev-only oracle for ailments and damage over time (#315): the engine against PoB 0.26.0 (2e216b1, runs/p12-dev).

    python scripts/check_ailments_pob.py --install <PoE2 Steam dir> --tools <client tools> \
        [--pob-root <PoB checkout> --mcp <pob2-mcp checkout> --save-pob FILE | --pob-results FILE] [--json FILE]

PoB side: one hit skill (Fireball, level 20) or one damage over time skill (Contagion, level 20) with the variant's mod lines on an
amulet and the enemy pinned in the configuration (level 82, no boss, explicit resistances). Engine side: `combat.ailments` fed
with PoB's own hit (per-type pre-mitigation minimum and maximum, crit multiplier, crit chance, hit chance, speed), the ailments
snapshot and the same enemy. The oracle therefore compares the ailment layer, not the hit. Compared per row: chance per hit,
duration, instances held, the damage per second of one instance (and the enemy multiplier), to 1e-9 relative. The damage per second of
the ailment is recorded for both sides (`dps`, `share` = engine / PoB) but is not required to agree: PoB counts the expected number of
instances up to the limit, the engine the strongest of those that last (docs/specs/ailments.md, choice 3), which is at most as much. Rows
marked `overlap` have more than one instance at a time in PoB's estimate, whose roll and critical share differ too: chance, duration and limit only.
PoB is a test oracle only and is run through the pob2-mcp engine class, never the MCP server. Restart after about 15 loads.
"""
import argparse
import json
import re
import sys
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

from pob2opt.catalog import ailments as catalog
from pob2opt.combat import ailments as model
from pob2opt.combat.mitigation import Enemy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_condition_uptime_pob as base  # noqa: E402  (its PoB build document)

GEM = ('<Skill enabled="true" mainActiveSkill="1" slot="" label="g"><Gem enabled="true" count="1" level="20" quality="0" '
       'nameSpec="{n}" skillId="{s}" gemId="Metadata/Items/Gem/SkillGem{n}" variantId="{n}" enableGlobal1="true" '
       'enableGlobal2="false"/></Skill>')
HIT, DOT = ("Fireball", "FireballPlayer"), ("Contagion", "ContagionPlayer")
CONFIG = {"enemyLevel": 82, "enemyIsBoss": "None", "enemyFireResist": 0, "enemyChaosResist": 0}
PHYS, CHAOS = "Adds 100 to 200 Physical Damage to Spells", "Adds 100 to 200 Chaos Damage to Spells"
# name: (skill, [(stat id, value, PoB mod line)], config overrides, ailments checked, overlap)
HITS = {
    "ignite_base": (HIT, [], {}, ("ignite",), False),
    "ignite_magnitude": (HIT, [("base_ignite_effect_+%", 20, "20% increased Ignite Magnitude")], {}, ("ignite",), False),
    "ignite_duration": (HIT, [("ignite_duration_+%", 20, "20% increased Ignite Duration on Enemies")], {}, ("ignite",), False),
    "ignite_chance_increase": (HIT, [("ailment_chance_+%", 20, "20% increased chance to inflict Ailments")], {}, ("ignite",), False),
    "ignite_faster": (HIT, [("damaging_ailments_deal_damage_+%_faster", 20, "Damaging Ailments deal damage 20% faster")], {}, ("ignite",), False),
    "ignite_fire_resistance_25": (HIT, [], {"enemyFireResist": 25}, ("ignite",), False),
    "ignite_all_modifiers": (HIT, [("base_ignite_effect_+%", 30, "30% increased Ignite Magnitude"),
                                    ("ignite_duration_+%", 25, "25% increased Ignite Duration on Enemies"),
                                    ("ailment_chance_+%", 40, "40% increased chance to inflict Ailments"),
                                    ("damaging_ailments_deal_damage_+%_faster", 10, "Damaging Ailments deal damage 10% faster")],
                            {"enemyFireResist": 10}, ("ignite",), False),
    "bleed_10": (HIT, [("base_chance_to_inflict_bleeding_%", 10, "10% chance to inflict Bleeding")], {}, ("bleed",), False),
    "bleed_10_magnitude_duration": (HIT, [("base_chance_to_inflict_bleeding_%", 10, "10% chance to inflict Bleeding"),
                                          ("base_bleeding_effect_+%", 30, "30% increased Magnitude of Bleeding you inflict"),
                                          ("base_bleed_duration_+%", 25, "25% increased Bleeding Duration")], {}, ("bleed",), False),
    "bleed_damaging_ailment_magnitude": (HIT, [("base_chance_to_inflict_bleeding_%", 10, "10% chance to inflict Bleeding"),
                                               ("base_damaging_ailment_effect_+%", 20,
                                                "20% increased Magnitude of Damaging Ailments you inflict")], {}, ("bleed",), False),
    "poison_chaos_20": (HIT, [("base_chance_to_poison_on_hit_%", 20, "20% chance to Poison on Hit")], {}, ("poison",), False),
    "poison_chaos_and_physical": (HIT, [("base_chance_to_poison_on_hit_%", 20, "20% chance to Poison on Hit")], {}, ("poison",), False),
    "poison_duration_chaos_resistance": (HIT, [("base_chance_to_poison_on_hit_%", 20, "20% chance to Poison on Hit"),
                                               ("base_poison_duration_+%", 25, "25% increased Poison Duration")],
                                         {"enemyChaosResist": 25}, ("poison",), False),
    "all_ailment_duration": (HIT, [("base_chance_to_inflict_bleeding_%", 10, "10% chance to inflict Bleeding"),
                                   ("base_all_ailment_duration_+%", 30, "30% increased duration of Ailments on enemies")], {}, ("bleed",), False),
    "ignite_cold_can_ignite": (HIT, [("cold_damage_can_ignite", 1, "Your Cold damage can Ignite")], {}, ("ignite",), False),
    "ignite_chaos_can_ignite": (HIT, [("base_chaos_damage_can_ignite", 1, "Your Chaos damage can Ignite")], {}, ("ignite",), False),
    "poison_fire_can_poison": (HIT, [("base_chance_to_poison_on_hit_%", 20, "20% chance to Poison on Hit"),
                                     ("base_fire_damage_can_poison", 1, "Your Fire damage can Poison")], {}, ("poison",), False),
    "poison_fire_chaos_can_poison": (HIT, [("base_chance_to_poison_on_hit_%", 20, "20% chance to Poison on Hit"),
                                           ("base_fire_damage_can_poison", 1, "Your Fire damage can Poison")], {}, ("poison",), False),
    "poison_60_additional_2": (HIT, [("base_chance_to_poison_on_hit_%", 60, "60% chance to Poison on Hit"),
                                     ("number_of_additional_poison_stacks", 2, "Targets can be affected by +2 of your Poisons at the same time")],
                               {}, ("poison",), False),
    "poison_60_additional_1_doubled": (HIT, [("base_chance_to_poison_on_hit_%", 60, "60% chance to Poison on Hit"),
                                              ("number_of_additional_poison_stacks", 1, "Targets can be affected by +1 of your Poisons at the same time"),
                                              ("double_number_of_poison_you_can_inflict", 1,
                                               "Double the number of your Poisons that targets can be affected by at the same time")],
                                        {}, ("poison",), False),
    "ignite_level_10": (HIT, [], {"enemyLevel": 10}, ("ignite",), True),
    "ignite_level_10_additional": (HIT, [("number_of_additional_ignites_allowed", 1, "You can inflict an additional Ignite on an Enemy")],
                                   {"enemyLevel": 10}, ("ignite",), True),
    "bleed_30_overlap": (HIT, [("base_chance_to_inflict_bleeding_%", 30, "30% chance to inflict Bleeding")], {}, ("bleed",), True),
    "poison_60_overlap": (HIT, [("base_chance_to_poison_on_hit_%", 60, "60% chance to Poison on Hit")], {}, ("poison",), True),
}
EXTRA_LINES = {"bleed": PHYS, "poison": CHAOS}
COLD = "Adds 100 to 200 Cold Damage to Spells"
EXTRA = {"poison_chaos_and_physical": [PHYS, CHAOS], "ignite_cold_can_ignite": [COLD], "ignite_chaos_can_ignite": [CHAOS],
         "poison_fire_can_poison": [], "poison_fire_chaos_can_poison": [CHAOS], "poison_60_additional_2": [CHAOS],
         "poison_60_additional_1_doubled": [CHAOS]}  # a row's own source damage lines, else the ailment's default
DOTS = {
    "dot_base": (DOT, [], {}),
    "dot_over_time_20": (DOT, [("damage_over_time_+%", 20, "20% increased Damage over Time")], {}),
    "chaos_dot_20": (DOT, [("chaos_damage_over_time_+%", 20, "20% increased Chaos Damage over Time")], {}),
    "damage_20": (DOT, [("damage_+%", 20, "20% increased Damage")], {}),
    "chaos_damage_20": (DOT, [("chaos_damage_+%", 20, "20% increased Chaos Damage")], {}),
    "spell_damage_20": (DOT, [("spell_damage_+%", 20, "20% increased Spell Damage")], {}),
    "chaos_resistance_25": (DOT, [], {"enemyChaosResist": 25}),
    "decay_inflicted_20": (DOT, [("decay_inflicted_+%", 20, "20% increased Decay inflicted")], {}),
    "all_increases_resistance": (DOT, [("damage_over_time_+%", 20, "20% increased Damage over Time"),
                                       ("chaos_damage_+%", 15, "15% increased Chaos Damage"),
                                       ("spell_damage_+%", 10, "10% increased Spell Damage")], {"enemyChaosResist": 10}),
}
KEYS = ("Speed", "DecayInflicted", "HitChance", "CritChance", "CritMultiplier", "EnemyAilmentThreshold", "TotalDot", "DecayInflicted",
        *(f"{a}{t}{k}" for a in ("Ignite", "Bleed", "Poison") for t in ("Physical", "Fire", "Cold", "Lightning", "Chaos")
          for k in ("Min", "Max")),
        *(f"{a}{k}" for a in ("Ignite", "Bleed", "Poison") for k in ("Chance", "ChanceOnHit", "ChanceOnCrit", "Duration", "StackPotential",
                                                                    "DPS", "EffMult", "StacksMax", "RollAverage")))


def pob_row(engine, skill, lines, config):
    doc = base.DOC.replace('<SkillSet id="1"/>', '<SkillSet id="1">' + GEM.format(n=skill[0], s=skill[1]) + "</SkillSet>")
    engine.call("load_build_xml", {"xml": doc.format(nodes=""), "name": "ailments"})
    for name, value in {**CONFIG, **config}.items():
        engine.call("set_config", {"name": name, "value": value})
    if lines:
        engine.call("equip_item", {"raw": "\n".join(["Rarity: RARE", "Oracle Amulet", "Lapis Amulet", *lines]), "slot": "Amulet"})
    stats = engine.call("get_stats", {"all": True})
    return {k: stats.get(k) for k in KEYS}


def pob_side(pob_root, mcp):
    sys.path.insert(0, mcp)
    from pob2mcp.engine import Pob2Engine
    out, engine, loads = {}, None, 0
    rows = [(n, HITS[n][0], [x[2] for x in HITS[n][1]] + EXTRA.get(n, [EXTRA_LINES[a] for a in HITS[n][3] if a in EXTRA_LINES]),
             HITS[n][2]) for n in HITS]
    rows += [(n, DOTS[n][0], [x[2] for x in DOTS[n][1]], DOTS[n][2]) for n in DOTS]
    for name, skill, lines, config in rows:
        if engine is None or loads >= 12:
            engine, loads = Pob2Engine(pob_root), 0
        out[name] = pob_row(engine, skill, lines, config)
        loads += 1
    return out


def clean(wording):
    return re.sub(r"\[(?:[^\]|]*\|)?([^\]]*)\]", r"\1", wording)


def hit_input(p, ailment):
    """The hit as PoB lists it for the ailment: per-type minimum and maximum before the enemy's resistances and armour."""
    a = ailment.capitalize()
    ranges = tuple((t.lower(), Fraction(str(p[f"{a}{t}Min"])), Fraction(str(p[f"{a}{t}Max"])))
                   for t in ("Physical", "Fire", "Cold", "Lightning", "Chaos") if p.get(f"{a}{t}Max"))
    return model.HitInput(ranges, Fraction(str(p["CritMultiplier"])), Fraction(str(p["CritChance"])) / 100,
                          Fraction(str(p["HitChance"])) / 100, Fraction(str(p["Speed"])))


def hit_input_none():
    return model.HitInput((), Fraction(1), Fraction(0), Fraction(1), Fraction(1))


PER_MINUTE = 0.5 / 60  # the client rounds damage per minute to a whole number (docs/specs/dot-rules.md), PoB does not


def close(a, b):
    return abs(a - b) <= 1e-9 * max(abs(a), abs(b), 1e-300)


def engine_side(snapshot, dot_snapshot, pob):
    rules = SimpleNamespace(monster_max_resist=75)
    rows = []
    for name, (skill, stats, config, ailments, overlap) in HITS.items():
        p = pob[name]
        cfg = {**CONFIG, **config}
        enemy = Enemy(resistances=(("fire", cfg["enemyFireResist"]), ("chaos", cfg["enemyChaosResist"])))
        raw = [("amulet", s, v) for s, v, _ in stats]
        inp = model.read_stats(snapshot, raw, attack=False, spell=True)
        scen = model.Scenario(enemy_level=cfg["enemyLevel"])
        for a in ailments:
            e = model.ailment(a, snapshot, inp, hit_input(p, a), scen, enemy, rules)
            A = a.capitalize()
            h, held = hit_input(p, a), min(p[f"{A}StackPotential"], 1) * p[f"{A}StacksMax"]
            sources = set(e.get("source_types", ()))
            middle = sum((lo + hi) / 2 for t, lo, hi in h.ranges if t in sources)
            weigh = [(1 - h.crit) * e["chance_on_hit"], h.crit * e["chance_on_crit"]]
            one = middle * (weigh[0] + weigh[1] * h.crit_multiplier) / sum(weigh) * e["per_second_of_source"] * e["damage_rate_factor"]
            ours = {"chance": float(e["chance_per_hit"] * 100), "duration": float(e.get("duration_s", 0)),
                    "max_stacks": e.get("max_stacks", 0),
                    "stack_potential": float(e.get("stack_potential", 0)), "one_instance": float(one * e["enemy_multiplier"]),
                    "enemy_multiplier": float(e.get("enemy_multiplier", 1))}
            theirs = {"chance": p[f"{A}Chance"], "duration": p[f"{A}Duration"], "stack_potential": p[f"{A}StackPotential"],
                      "max_stacks": p[f"{A}StacksMax"],
                      "one_instance": p[f"{A}DPS"] / held, "enemy_multiplier": p[f"{A}EffMult"]}
            share = float(e["dps"]) / p[f"{A}DPS"]
            ok = all(close(ours[k], theirs[k]) for k in ours if k != "one_instance" or not overlap) and (overlap or share <= 1 + 1e-9)
            ours["dps"], theirs["dps"] = float(e["dps"]), p[f"{A}DPS"]
            rows.append({"row": name, "ailment": a, "overlap": overlap, "engine": ours, "pob": theirs, "agree": ok, "share": share,
                         "threshold_engine": e.get("flammability_threshold"), "threshold_pob": p["EnemyAilmentThreshold"]})
    for name, (skill, stats, config) in DOTS.items():
        p = pob[name]
        cfg = {**CONFIG, **config}
        enemy = Enemy(resistances=(("fire", cfg["enemyFireResist"]), ("chaos", cfg["enemyChaosResist"])))
        inp = model.read_stats(snapshot, [("amulet", s, v) for s, v, _ in stats], attack=False, spell=True)
        items = model.skill_dot(dot_snapshot[("ContagionPlayer", 20, 1)], inp, model.Scenario(), enemy, rules, True, snapshot)
        decay = model.decay([dot_snapshot[("ContagionPlayer", 20, 1)]], inp, model.Scenario(), hit_input_none(), enemy, rules, snapshot,
                            False, True)
        ours = {"dps": float(sum(i["dps"] for i in items)), "decay_inflicted_per_second": float(decay["inflicted_per_second"])}
        theirs = {"dps": p["TotalDot"], "decay_inflicted_per_second": p["DecayInflicted"]}
        rows.append({"row": name, "ailment": "chaos damage over time", "overlap": False, "engine": ours, "pob": theirs,
                     "agree": abs(ours["dps"] - theirs["dps"]) <= PER_MINUTE
                     and close(ours["decay_inflicted_per_second"], theirs["decay_inflicted_per_second"])})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--pob-root", default=str(Path(__file__).resolve().parents[2] / "p12-dev"))
    ap.add_argument("--mcp", default=str(Path.home() / "PycharmProjects/pob2-mcp"))
    ap.add_argument("--save-pob")
    ap.add_argument("--pob-results")
    ap.add_argument("--snapshot", type=Path, help="catalog.ailments/1 JSON written by `python -m pob2opt.catalog.ailments --out`")
    ap.add_argument("--dot-snapshot", type=Path, help="catalog.skill_dot/1 JSON")
    ap.add_argument("--json")
    args = ap.parse_args(argv)
    from pob2opt.catalog import skill_dot
    snap = json.loads(args.snapshot.read_text(encoding="utf-8")) if args.snapshot else catalog.capture(args.install.resolve(), args.tools.resolve())
    dsnap = json.loads(args.dot_snapshot.read_text(encoding="utf-8")) if args.dot_snapshot else skill_dot.capture(args.install.resolve(), args.tools.resolve())
    dots = skill_dot.load(dsnap, skill_dot.content_hash(dsnap))
    if args.pob_results:
        pob = json.loads(Path(args.pob_results).read_text(encoding="utf-8"))
    else:
        pob = pob_side(args.pob_root, args.mcp)
        if args.save_pob:
            Path(args.save_pob).write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    rows = engine_side(snap, dots, pob)
    wording = []
    for name, (_, stats, _, _, _) in HITS.items():
        for s, v, line in stats:
            same = clean(snap["stats"][s]["wording"]).replace("{0}", str(v)) == line
            wording.append({"stat": s, "line": line, "client_wording": same})
    bad = 0
    for r in rows:
        bad += not r["agree"]
        print(("ok       " if r["agree"] else "MISMATCH "), r["row"], r["ailment"], "(overlap)" if r["overlap"] else "",
              {k: round(v, 6) for k, v in r["engine"].items()}, {k: round(v, 6) for k, v in r["pob"].items()})
    print(f"{sum(r['agree'] for r in rows)} of {len(rows)} rows agree ({sum(r['overlap'] for r in rows)} with overlapping instances)")
    if args.json:
        Path(args.json).write_text(json.dumps({"rows": rows, "wording": wording, "snapshot": catalog.content_hash(snap),
                                               "skill_dot": skill_dot.content_hash(dsnap)}, indent=1, sort_keys=True) + "\n",
                                   encoding="utf-8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
