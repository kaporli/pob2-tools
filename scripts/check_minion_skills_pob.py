"""Dev-only PoB 0.26.0 check of the damage of chosen monsters and of the warded casters (#330): the first effect PoB lists for a sample of spectres and beasts, its hit,
its uses a second and its critical chance, against `evaluation.minion_score.attack`. PoB is a check only; the engine reads the client. PoB runs headless
(`pob2mcp.engine.Pob2Engine`, never the MCP server) through scripts/pob_minion_runner.lua. PoB 0.26.0 has no minions that use the player's gems.

A difference is known when PoB gives the value the reason says: the rounding of the base hit (up to 3%), and the spells of chosen monsters, which PoB multiplies by the
ratio of the client's two damage columns; the client reads that column for attacks only (docs/specs/minion-score.md).

  python scripts/check_minion_skills_pob.py --install <game> --tools <tools> --pob2-mcp ~/PycharmProjects/pob2-mcp --pob-root <PoB checkout> \
      --out docs/evidence/MINION-SKILLS/parity.json
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer")]

import check_minions_pob as base  # noqa: E402
import coverage_map  # noqa: E402

from pob2opt.catalog import client_constants, monster_stats  # noqa: E402
from pob2opt.combat import minion_effects as me, minion_mods, minions as mn  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import minion_score as ms  # noqa: E402

CHOSEN = {"SummonSpectrePlayer": "SkillGemSummonSpectre", "SummonBeastPlayer": "SkillGemSummonBeast"}
NAMED = {"Wardbound Minions": "WardboundMinionsPlayer"}
LEVEL, SAMPLE, CLOSE = 19, 150, 0.03
ROUNDING = "PoB rounds the base hit once per end; the client drops the fraction at every step (0x28297a0, 0x2829c60)"
SPELLS = "PoB multiplies the spells of a chosen monster by the client's minion damage over its monster damage; the client reads the minion column for attacks only"


def ours(reach, rules, skill, variety, pob):
    e = pob["enemy"]
    enemy = Enemy(armour=int(e["armour"]), resistances=tuple((n, int(e[n])) for n in ("fire", "cold", "lightning", "chaos")))
    stats = {**dict(skill.constants), **dict(dict(skill.level_stats).get(LEVEL, ())), **{k: 1 for k in skill.implicit}}
    facts = {"max_life": 1000, "strength": 0, "dexterity": 0, "evasion": 0}
    m = minion_mods.read(reach.data, reach.model, skill, [], (), facts, frozenset(), {}, stats)
    m = ms._own(reach.monsters, skill, ms.Scenario(skill.id, LEVEL, variety), variety, m, stats, [])
    hit = ms.attack(reach.data, reach.model, variety, mn.minion_level(reach.data, LEVEL), m, enemy, rules, skill=skill, facts=facts, popups=reach.model["popups"],
                    effect=pob["effect"])
    return {**hit, "rate": ms.most_uses(reach.data, hit, m)[0]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("--install", "--tools", "--pob-root", "--out"):
        ap.add_argument(name, type=Path, required=True)
    ap.add_argument("--pob2-mcp", required=True)
    args = ap.parse_args(argv)
    out, where = args.out.resolve(), (args.install.resolve(), args.tools.resolve())
    reach, consts, levels = coverage_map.minion_reach(), client_constants.capture(*where), monster_stats.capture(*where)
    rules = client_constants.load(consts, content_hash(consts))
    level = mn.minion_level(reach.data, LEVEL)
    column = float(next(r["damage"] for r in levels["levels"] if r["level"] == level))
    factor = float(reach.data.levels[level].minion_damage) / column
    there = set(re.findall(r'minions\["([^"]+)"\]', Path(args.pob_root, "src/Data/Spectres.lua").read_text(encoding="utf-8")))
    todo, variants = [], []
    for skill_id, gem in CHOSEN.items():
        skill = reach.data.skill(skill_id)
        found = [v for v in reach.possible(skill) if v in there and "damage" in reach._monster(v, skill)[1]]
        for v in found[::max(len(found) // SAMPLE, 1)]:
            todo.append((skill, v))
            variants.append({"name": v, "class": "Witch", "level": 90, "skill": skill_id, "gem": "Metadata/Items/Gems/" + gem, "skill_level": LEVEL, "monster": v,
                             "minion_skill": 1, "config": {"enemyArmour": 0}})
    for name, skill_id in NAMED.items():
        todo.append((reach.data.skill(skill_id), reach.data.variety_of(skill_id)))
        variants.append({"name": name, "class": "Witch", "level": 90, "skill": name, "skill_level": LEVEL, "config": {"enemyArmour": 0}})
    rows, count = [], Counter()
    for (skill, variety), pob in zip(todo, base.run_pob(variants, args.pob2_mcp, args.pob_root)):
        row = {"skill": skill.id, "monster": variety, "effect": pob.get("effect")}
        rows.append(row)
        hand = pob.get("minion", {}).get("MainHand") or pob.get("minion", {})
        if "error" in pob or not hand.get("AverageHit"):
            row["result"] = "PoB has no hit"
        else:
            try:
                hit = ours(reach, rules, skill, variety, pob)
            except ValueError as exc:
                row["result"] = f"not scored: {exc}"
            else:
                a, b = hand["AverageHit"], float(hit["per_hit"])
                row.update(pob_hit=round(a, 3), engine_hit=round(b, 3), pob_per_s=round(hand["Speed"], 4), engine_per_s=round(float(hit["rate"]), 4),
                           pob_crit=hand["CritChance"], engine_crit=float(hit["crit_pct"]))
                spell = me.is_spell(reach.model, pob["effect"]) and skill.id in CHOSEN
                right = a / b / (factor if spell else 1)
                row["result"] = ("equal" if abs(a - b) < 1e-3 else "known: " + (SPELLS if spell else ROUNDING)) if abs(right - 1) < CLOSE else "differs"
                if abs(hand["Speed"] / float(hit["rate"]) - 1) > 0.005 or abs(row["pob_crit"] - row["engine_crit"]) > 1e-6:
                    row["result"] += "; the speed or the critical chance differs"
        count[re.sub(r"^not scored.*", "not scored", row["result"])] += 1
    for k, n in count.most_common():
        print(n, k)
    out.write_text(json.dumps({"minion_level": level, "spell_factor": round(factor, 4), "results": dict(sorted(count.items())), "rows": rows}, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
