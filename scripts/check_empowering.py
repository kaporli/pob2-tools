"""Empowering skills other than warcries against the live client (#329): every rule scores, and every claimed number moves the score.
The warcries are in `scripts/check_curse_warcry.py`.

    python scripts/check_empowering.py --install $game --tools $tools [--json docs/evidence/EMPOWERING/check.json]

`scripts/check_triggered_skills.py` runs `report` too, on the scorer it has built. No oracle: the rules are the client's (texts, stat
sets, executable), and the arithmetic is checked by hand in `tests/unit/test_empowering.py`.
"""
import argparse
import copy
import json
from dataclasses import replace
from pathlib import Path

import check_triggered_skills as base
from pob2opt.catalog import empowering
from pob2opt.combat import empower as emp, empower_claims
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import empower_score as es

SCENARIO = es.EmpowerScenario(inside_share="0.5", forced=True)  # forced: a number moves the cycle also when the skill is not worth its use
# skill: (source build, scenario)
CASES = {
    "MantraOfDestructionPlayer": ("Monk", "IceStrikePlayer", base.STAFF), "BarragePlayer": ("Ranger", "LightningArrowPlayer", base.BOW),
    "IceTippedArrowsPlayer": ("Ranger", "LightningArrowPlayer", base.BOW), "UnleashPlayer": ("Witch", "SparkPlayer", None),
    "ManaTempestPlayer": ("Witch", "SparkPlayer", None), "EternalManaTempestPlayer": ("Witch", "SparkPlayer", None)}
LEVEL = 20
ENEMY = replace(base.enemy(), enemy=replace(base.enemy().enemy, armour=2000))  # so that a conversion of physical damage shows


def scored(scorer, snapshot, skill):
    out = es.score_empowered(scorer, snapshot, base.source(*CASES[skill]), es.EmpoweringSkill(skill, LEVEL), ENEMY, SCENARIO)
    if out.status != "scored":
        raise ValueError(f"{skill}: {out.reasons}")
    return out


def changed(snapshot, skill, stat):
    """The snapshot with one stat of the skill at half its value (an implicit flag removed, a 1 doubled)."""
    snap = copy.deepcopy(snapshot)
    half = lambda v: v * 2 if v in (1, 2) else v // 2  # noqa: E731
    for p in snap["effects"][skill]["parts"]:
        if stat in p["constants"]:
            p["constants"][stat] = half(p["constants"][stat])
        if stat in p["levels"]:
            p["levels"][stat] = {k: half(v) for k, v in p["levels"][stat].items()}
        if stat in p["implicit"]:
            p["implicit"].remove(stat)
    return snap


def report(scorer, snapshot, path=None):
    bad, rows, moved = [], {}, {}
    for skill in emp.RULES:
        try:
            out = scored(scorer, snapshot, skill)
            rows[skill] = {"source": CASES[skill][1], "community_dps": float(out.community.dps), "dps": float(out.dps),
                           "worth_a_use": out.rotation_dps > out.community.dps,
                           "empowered_share": float(out.empowered_share), "declared": out.declared}
        except ValueError as exc:
            bad.append(str(exc))
    claims = empower_claims.modeled(snapshot)
    for skill, stats in claims["skills"].items():
        for stat in stats:
            other = changed(snapshot, skill, stat)
            moved[f"{skill} {stat}"] = scored(scorer, snapshot, skill).dps != scored(scorer, other, skill).dps
    bad += [f"{k}: moves nothing" for k, v in moved.items() if not v]
    unknown = {k for k, e in snapshot["effects"].items() if "Warcry" not in e["types"] and k not in emp.RULES and k not in emp.REFUSED}
    bad += [f"{k}: neither a rule nor a reason to refuse it" for k in sorted(unknown)]
    print(f"{len(rows)} of {len(emp.RULES)} empowering rules scored; {len(moved)} claimed numbers; {len(emp.REFUSED)} skills refused")
    for line in bad:
        print("FAIL", line)
    if path:
        path.write_text(json.dumps({"snapshot": content_hash(snapshot), "rules": rows, "claimed_numbers": moved},
                                   indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    if report(base.live_scorer(install, tools), empowering.capture(install, tools), args.json):
        raise SystemExit("empowering check failed")


if __name__ == "__main__":
    main()
