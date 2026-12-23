"""Which skills the totems with a socketed skill score (#333).

For each such totem: every player skill whose client types the totem's support admits, scored in the totem with each weapon until one works.
A refused skill is scored on its own as well: refused there too, the reason is the hit model's; scored there, it is the totem model's, or the
totem needs another weapon than the skill. Totems that cost charges get enough of them.

    python scripts/deployables_socketed_survey.py --install GAME --tools TOOLS --pin cost=H ... --pin deployables=H --json out.json
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from check_deployables_pob import DEFAULT_PINS

LEVEL = 10
TOTEMS = ("SummonMetaTotemSpellTotemPlayer", "AncestralWarriorTotemPlayer", "MetaMortarCannonPlayer", "SummonMetaTotemBallistaPlayer",
          "IzarosPrototypePlayer")


def weapon_bases(replay):
    """[None, the first base of each weapon class]: enough to meet a skill's weapon requirement."""
    first = {}
    for (base,), row in sorted(replay._weapons.items()):
        first.setdefault(row["class_id"], base)
    return [None, *(b for _, b in sorted(first.items()))]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--pin", action="append", default=[], metavar="NAME=HASH")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    from pob2opt.combat import deployables as dep, enemy_presets, incoming
    from pob2opt.combat.mitigation import Enemy
    from pob2opt.evaluation import client_score as cs
    scorer = cs.from_client(args.install.resolve(), args.tools.resolve(), {**DEFAULT_PINS, **dict(p.split("=", 1) for p in args.pin)},
                            deployables=True)
    preset = enemy_presets.natural(scorer.monsters, scorer.rules, 50)
    hit = incoming.Hit((("physical", 200), ("fire", 1600)), preset.stats.accuracy, 5, scorer.rules.monster_crit_bonus, (), 0, 1 / 0.7)
    enemy = cs.EnemyProfile("natural 50, no armour, evasion or resistance", Enemy(), hit, 10.0)
    snap, tags, bases = scorer.deployables, scorer.replay._tags, weapon_bases(scorer.replay)
    players = sorted(k for k in tags if k.endswith("Player") and scorer.replay._timed.timing_row(k, LEVEL))

    def build(skill, base):
        items = ({"slot": "Weapon 1", "base_id": base, "mods": []},) if base else ()
        return cs.Build("Ranger", 50, skill, LEVEL, (), items, (), None)

    def best(score):
        """The first score that works over the weapons, else the refusals that are not about the weapon."""
        reasons = []
        for base in bases:
            s = score(base)
            if s.status == "scored" and s.dps:
                return s, []
            reasons += [r.split(": ", 1)[-1] for r in s.reasons or ("scored at 0",)]
        named = [r for r in reasons if "weapon" not in r]
        return None, sorted(set(named or reasons))

    PAID = dep.Scenario(charges_per_s={"power": 10, "endurance": 10})
    out = {}
    for totem in TOTEMS:
        d = snap["deployers"][totem]
        if dep.DETONATOR in d["implicit"]:
            taken = sorted(k for k, v in snap["deployers"].items() if v["kind"] == "trap")
        else:
            taken = [k for k in players if not dep.refused_socketed(snap, totem, k, tags[k], (scorer.replay.required_classes(k) or (None, None))[1])]
        rows, count, by_kind = {}, Counter(), {}
        for skill in taken:
            got, why = best(lambda base, skill=skill: scorer.score_deployed(build(totem, base), enemy, PAID, dep.Socketed(skill, LEVEL)))
            if skill not in snap["deployers"]:  # a trap under the detonator is no gem inside it
                mine = by_kind.setdefault("Spell" if "Spell" in tags[skill] else "Attack", {"admitted": 0, "scored": 0})
                mine["admitted"] += 1
                mine["scored"] += bool(got)
            if got:
                count["scored"] += 1
                continue
            alone = scorer.score_deployed if skill in snap["deployers"] else lambda b, e: scorer._score_one(b, e)
            works = best(lambda base, skill=skill, alone=alone: alone(build(skill, base), enemy))[0]
            whose = "skill model" if not works else "weapon of the totem" if all("weapon" in r for r in why) else "totem model"
            count["refused by the " + whose] += 1
            rows[skill] = {"refused_by": whose, "reasons": why[:3]}
        out[totem] = {"admitted": len(taken), **count, "kinds": by_kind, "refused": rows}
        print(totem, len(taken), dict(count), by_kind)
    if args.json:
        args.json.write_text(json.dumps({"level": LEVEL, "steam_build": snap["sources"]["steam_build"], "totems": out}, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 1 if any(t.get("refused by the totem model") for t in out.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
