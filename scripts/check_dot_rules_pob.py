"""Dev-only comparison of `combat.dot_rules` with PoB 0.26.0 (2e216b1, runs/p12-dev) on a small set of rows (#315).

    python scripts/check_dot_rules_pob.py --snapshot <catalog.ailments/1 JSON> \
        --dot-rules <catalog.dot_rules JSON> [--pob-results FILE | --save-pob FILE] [--json FILE]

Same setup as check_ailments_pob.py: the engine gets PoB's own hit, so only the ailment layer is compared. Per row: chance per hit,
duration, limit, the damage per second of one instance and the enemy multiplier; for a skill's damage over time the damage per second,
which the client rounds to whole percents and a whole number per minute (DOT_TOLERANCE). A row that differs is a question for the
client, not a reason to change the engine. Rows with a support take its stats from the client's record, in PoB from the support gem.
"""
import argparse
import json
import sys
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

from pob2opt.catalog import dot_rules as catalog
from pob2opt.combat import ailments, dot_rules
from pob2opt.combat.mitigation import Enemy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_ailments_pob as base  # noqa: E402  (the build document, the hit and the keys)

HIT, DOT = base.HIT, base.DOT
DOT_TOLERANCE = 2e-4
SUPPORTS = {"SupportSwiftAfflictionPlayer": ("Gem", "SwiftAffliction"), "SupportDeadlyPoisonPlayer": ("Gems", "DeadlyPoison"),
            "SupportAcrimonyPlayer": ("Gem", "Acrimony")}  # the folder and name of PoB's gem id
BLEED = ("base_chance_to_inflict_bleeding_%", 10, "10% chance to inflict Bleeding")
POISON = ("base_chance_to_poison_on_hit_%", 20, "20% chance to Poison on Hit")
DAMAGE = {"ignite": [], "bleed": [base.PHYS], "poison": [base.CHAOS]}
# name: (ailment, [(stat id, value, line)], support, PoB configuration)
HITS = {
    "ignite_faster": ("ignite", [("faster_burn_%", 20, "Ignites you inflict deal Damage 20% faster")], None, {}),
    "ignite_flammability": ("ignite", [("ignite_chance_+%", 40, "40% increased Flammability Magnitude")], None, {}),
    "ignite_magnitude_all_ailments": ("ignite", [("ailment_effect_+%", 20, "20% increased Magnitude of Ailments you inflict")], None, {}),
    "ignite_critical_magnitude": ("ignite", [("critical_hit_ignite_effect_+%", 30,
                                              "30% increased Magnitude of Ignite you inflict with Critical Hits")], None, {}),
    "ignite_duration_shared": ("ignite", [("ignite_shock_chill_duration_+%", 25,
                                           "25% increased Duration of Ignite, Shock and Chill on Enemies")], None, {}),
    "ignite_deals_chaos": ("ignite", [("base_ignite_deals_chaos_instead", 1, "Ignite you inflict deals Chaos Damage instead of Fire Damage")],
                           None, {"enemyFireResist": 50, "enemyChaosResist": 20}),
    "ignite_swift_affliction": ("ignite", [], "SupportSwiftAfflictionPlayer", {}),
    "bleed_faster": ("bleed", [BLEED, ("faster_bleed_%", 20, "Bleeding you inflict deals damage 20% faster")], None, {}),
    "bleed_chance_increased": ("bleed", [BLEED, ("bleed_chance_+%", 50, "50% increased chance to inflict Bleeding")], None, {}),
    "bleed_chance_7_increased_20": ("bleed", [("base_chance_to_inflict_bleeding_%", 7, "7% chance to inflict Bleeding"),
                                              ("bleed_chance_+%", 20, "20% increased chance to inflict Bleeding")], None, {}),
    "bleed_critical_magnitude": ("bleed", [BLEED, ("critical_hit_damaging_ailment_effect_+%", 30,
                                                   "30% increased Magnitude of Damaging Ailments you inflict with Critical Hits")], None, {}),
    "bleed_damaging_ailment_duration": ("bleed", [BLEED, ("damaging_ailment_duration_+%", 20,
                                                          "20% increased Duration of Damaging Ailments on Enemies")], None, {}),
    "bleed_swift_affliction": ("bleed", [BLEED], "SupportSwiftAfflictionPlayer", {}),
    "poison_faster": ("poison", [POISON, ("faster_poison_%", 20, "Poisons you inflict deal Damage 20% faster")], None, {}),
    "poison_magnitude": ("poison", [POISON, ("base_poison_effect_+%", 20, "20% increased Magnitude of Poison you inflict")], None, {}),
    "poison_all_damage": ("poison", [POISON, ("all_damage_can_poison", 1, "All Damage from Hits Contributes to Poison Magnitude")], None, {}),
    "poison_on_critical": ("poison", [("poison_on_critical_strike", 1, "Critical Hits Poison the enemy")], None, {}),
    "poison_deadly_poison": ("poison", [POISON], "SupportDeadlyPoisonPlayer", {}),
}
DOTS = {
    "dot_multiplier": ([("dot_multiplier_+", 20, "+20% to Damage over Time Multiplier")], None),
    "chaos_dot_multiplier": ([("chaos_dot_multiplier_+", 15, "+15% to Chaos Damage over Time Multiplier")], None),
    "dot_multiplier_and_increase": ([("chaos_dot_multiplier_+", 15, "+15% to Chaos Damage over Time Multiplier"),
                                     ("chaos_damage_+%", 30, "30% increased Chaos Damage")], None),
    "dot_swift_affliction": ([], "SupportSwiftAfflictionPlayer"),
    "dot_acrimony": ([], "SupportAcrimonyPlayer"),
    "dot_acrimony_and_increase": ([("chaos_damage_+%", 30, "30% increased Chaos Damage")], "SupportAcrimonyPlayer"),
}


def gem(skill, support):
    """PoB's gem group: the skill and, if given, the support."""
    text = base.GEM.format(n=skill[0], s=skill[1])
    if support is None:
        return text
    folder, name = SUPPORTS[support]
    return text.replace("</Skill>", f'<Gem enabled="true" count="1" level="1" quality="0" skillId="{support}" variantId="{name}Support" '
                                    f'nameSpec="" gemId="Metadata/Items/{folder}/SupportGem{name}" enableGlobal1="true" enableGlobal2="false"/></Skill>')


def pob_side(pob_root, mcp):
    sys.path.insert(0, mcp)
    from pob2mcp.engine import Pob2Engine
    rows = [(n, HIT, [x[2] for x in stats] + DAMAGE[a], s, c) for n, (a, stats, s, c) in HITS.items()]
    rows += [(n, DOT, [x[2] for x in stats], s, {}) for n, (stats, s) in DOTS.items()] + [("dot_base", DOT, [], None, {})]
    out, engine = {}, None
    plain = base.GEM
    for i, (name, skill, lines, support, config) in enumerate(rows):
        if i % 12 == 0:
            engine = Pob2Engine(pob_root)
        try:
            base.GEM = gem(skill, support)
            out[name] = base.pob_row(engine, skill, lines, config)
        finally:
            base.GEM = plain
    return out


def _stats(rules, stats, support):
    rows = [("amulet", s, v) for s, v, _ in stats]
    if support:
        rows += [("support:" + support, s, v) for s, v in rules["supports"][support]["levels"]["1"].items()]
    return rows


def compare(rules, snapshot, pob):
    limits, out = SimpleNamespace(monster_max_resist=75), []
    for name, (ailment, stats, support, config) in HITS.items():
        p, cfg, A = pob[name], {**base.CONFIG, **config}, ailment.capitalize()
        enemy = Enemy(resistances=(("fire", cfg["enemyFireResist"]), ("chaos", cfg["enemyChaosResist"])))
        hit, scenario = base.hit_input(p, ailment), dot_rules.Scenario(enemy_level=cfg["enemyLevel"])
        inp = dot_rules.read(_stats(rules, stats, support), dot_rules.Facts(types=frozenset({"Spell", "Projectile", "Fire"})))
        e = dot_rules.ailment(ailment, rules["rules"], snapshot, [(inp, hit)], scenario, enemy, limits, 0)
        middle = sum((lo + hi) / 2 for t, lo, hi in hit.ranges if t in e["source_types"])
        weigh = (1 - hit.crit) * e["chance_on_hit"], hit.crit * e["chance_on_crit"]
        value = middle * (weigh[0] * e["magnitude_factor"] + weigh[1] * hit.crit_multiplier * e["magnitude_factor_crit"]) / sum(weigh)
        per_s = Fraction(snapshot["constants"][ailments.PERCENT_CONSTANT[ailment]], 6000)
        ours = {"chance": e["chance_per_hit"] * 100, "duration": e["duration_s"], "max_stacks": e["max_stacks"],
                "one_instance": value * per_s * e["damage_rate_factor"] * e["enemy_multiplier"], "enemy_multiplier": e["enemy_multiplier"]}
        held = min(p[f"{A}StackPotential"], 1) * p[f"{A}StacksMax"]
        theirs = {"chance": p[f"{A}Chance"], "duration": p[f"{A}Duration"], "max_stacks": p[f"{A}StacksMax"],
                  "one_instance": p[f"{A}DPS"] / held if held else 0, "enemy_multiplier": p[f"{A}EffMult"]}
        out.append(_row(name, {k: float(v) for k, v in ours.items()}, theirs, 1e-9))
    skill = rules["skills"][("ContagionPlayer", 20, 1)]
    for name, (stats, support) in {"dot_base": ([], None), **DOTS}.items():
        inp = dot_rules.read(_stats(rules, stats, support), dot_rules.Facts(types=frozenset({"Spell", "Chaos"})))
        items = dot_rules.skill_dot(("ContagionPlayer", 20, 1), skill, inp, Enemy(), limits, 0)
        out.append(_row(name, {"dps": float(sum(i["dps"] for i in items))}, {"dps": pob[name]["TotalDot"]}, DOT_TOLERANCE))
    return out


def _row(name, ours, theirs, tolerance):
    differs = [k for k in ours if abs(ours[k] - theirs[k]) > tolerance * max(abs(ours[k]), abs(theirs[k]), 1e-300)]
    return {"row": name, "engine": ours, "pob": theirs, "differs": differs}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", type=Path, required=True, help="catalog.ailments/1 JSON")
    ap.add_argument("--dot-rules", type=Path, required=True, help="catalog.dot_rules JSON")
    ap.add_argument("--pob-root", default=str(Path(__file__).resolve().parents[2] / "p12-dev"))
    ap.add_argument("--mcp", default=str(Path.home() / "PycharmProjects/pob2-mcp"))
    ap.add_argument("--save-pob", type=Path)
    ap.add_argument("--pob-results", type=Path)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    for name in ("snapshot", "save_pob", "json"):  # PoB changes the working directory
        if getattr(args, name):
            setattr(args, name, getattr(args, name).resolve())
    raw = json.loads(args.dot_rules.read_text(encoding="utf-8"))
    rules = catalog.load(raw, catalog.content_hash(raw))
    pob = json.loads(args.pob_results.read_text(encoding="utf-8")) if args.pob_results else pob_side(args.pob_root, args.mcp)
    if args.save_pob:
        args.save_pob.write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    rows = compare(rules, json.loads(args.snapshot.read_text(encoding="utf-8")), pob)
    for r in rows:
        print("differs" if r["differs"] else "ok     ", r["row"], r["differs"],
              {k: (round(r["engine"][k], 6), round(r["pob"][k], 6)) for k in r["engine"]})
    print(f"{sum(not r['differs'] for r in rows)} of {len(rows)} rows agree")
    if args.json:
        args.json.write_text(json.dumps({"rows": rows, "dot_rules": catalog.content_hash(raw)}, indent=1, sort_keys=True) + "\n",
                             encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
