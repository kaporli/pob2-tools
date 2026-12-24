"""Which monsters and gems the minion score reads (#330): the counts `combat.minion_reach` names.

* monsters: every monster a minion kind can be, scored as that minion: its dps, or the reason the score names. A monster the client gives no damage is no gap.
* gems: every gem a player can get that a gem using minion takes (skill types and weapon list of the client), scored in it with the minion's own weapon or with each
  weapon class until one works. A gem refused in the minion is scored alone too: refused there as well, the reason is the hit model's.

    python scripts/minion_kinds_survey.py --install GAME --tools TOOLS --json docs/evidence/MINION-SKILLS/survey.json
"""
import argparse
import json
import re
import sys
from collections import Counter
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer")]
from deployables_socketed_survey import weapon_bases  # noqa: E402

from pob2opt.combat import enemy_presets, minion_effects as me, minion_kinds, minion_mods as mm  # noqa: E402
from pob2opt.combat.deployables import Socketed  # noqa: E402
from pob2opt.evaluation import client_score as cs, minion_gem_score as mg, minion_score as ms, modes  # noqa: E402

LEVEL, STATES = 19, frozenset({mm.PRESENCE, mm.COMPANION_NEAR, mm.AILING})
BUILD = cs.Build("Witch", 90, "FireballPlayer", 20, rewards=None)
UNSCORED = "is not scored: "


def enemy_of(scorer):
    return cs.profile(enemy_presets.natural(scorer.monsters, scorer.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)}, F(1, 2),
                      crit_chance=5, hit_rate=1 / 0.7)


def scenario(skill, **kw):
    return ms.Scenario(skill, LEVEL, **{"enemy_level": 82, "conditions": STATES, **kw})


def why_not(score):
    """The reason a score gives for having no minion dps."""
    if score.status != "scored":
        return "; ".join(score.reasons)
    return next((n.split(UNSCORED, 1)[1] for n in score.notes if UNSCORED in n), "")


def monsters(scorer, reach, enemy):
    out = {}
    for skill in reach.kinds:
        if skill.id in scorer.minion_skills.users:
            continue
        rows, count, chosen = {}, Counter(), bool(scorer.minion_monsters.choices(skill))
        for v in reach.possible(skill):
            s = scorer.score_minions(BUILD, enemy, scenario(skill.id, **({"variety": v} if chosen else {}), counts={"corpses_per_minute": 60, "ravens": 20, minion_kinds.USES: 60}))
            why = why_not(s)
            kind = "refused" if why else "scored" if s.minion_dps else "deals no damage"
            count[kind] += 1
            if why:
                rows[v] = why
        out[skill.id] = {"monsters": sum(count.values()), **count, "refused_for": dict(Counter(plain(w) for w in rows.values()).most_common()), "by_monster": rows}
        print(skill.id, sum(count.values()), dict(count), flush=True)
    return out


def plain(why):
    """The reason without the names of the effects, to count by."""
    return "; ".join(sorted({re.sub(r"^\S+: ", "", part) for part in why.split("; ")}))


def gems(scorer, enemy, obtainable):
    """{summon skill: {kind of skill: [admitted, scored]}, with the refused gems and whose refusal it is}."""
    replay, out = scorer.replay, {}
    bases = [((), None)] + [(({"slot": "Weapon 1", "base_id": b, "mods": []},), b) for b in weapon_bases(replay) if b]
    for summon in sorted(scorer.minion_skills.users):
        rows, kinds = {}, {}
        for gem in sorted(obtainable):
            types = replay._tags.get(gem)
            needs = replay.required_classes(gem) if types else None
            if not types or mg.refused(scorer.minion_skills, summon, gem, types, needs and needs[1]):
                continue
            kind = kinds.setdefault("spell" if "Attack" not in types else "attack", [0, 0])
            kind[0] += 1
            reasons = set()
            for worn, _ in bases if summon in mg.WORN else bases[:1]:
                s = scorer.score_minions(BUILD, enemy, scenario(summon, sockets=(Socketed(gem, LEVEL),), worn=worn))
                if s.minion_dps:
                    kind[1] += 1
                    break
                reasons.add(why_not(s) or "scored at 0")
            else:
                alone = [scorer._score_one(cs.Build("Ranger", 90, gem, LEVEL, (), worn, (), None), enemy) for worn, _ in bases]
                named = sorted(r for r in reasons if "missing weapon" not in r) or sorted(reasons)
                rows[gem] = {"alone": "scored" if any(a.status == "scored" and a.dps for a in alone) else "refused", "why": named[0]}
        out[summon] = {"kinds": {k: {"admitted": a, "scored": b} for k, (a, b) in sorted(kinds.items())}, "refused": rows}
        print(summon, out[summon]["kinds"], dict(Counter(r["alone"] for r in rows.values())), flush=True)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--part", choices=("monsters", "gems"), action="append")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    import coverage_map
    scorer = modes.standard(args.install.resolve(), args.tools.resolve())
    enemy, parts, out = enemy_of(scorer), args.part or ["monsters", "gems"], {"level": LEVEL}
    if "monsters" in parts:
        out["monsters"] = monsters(scorer, coverage_map.minion_reach(), enemy)
    if "gems" in parts:
        obtainable = json.loads((ROOT / "docs/evidence/GEM-LEVELS/reach.json").read_text(encoding="utf-8"))["gems"]
        out["gems"] = gems(scorer, enemy, obtainable)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    alone = [f"{s} {g}" for s, k in out.get("gems", {}).items() for g, r in k["refused"].items() if r["alone"] == "scored"]
    print("refused in the minion, scored alone:", len(alone))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
