"""Which skills move the movement score with their own movement stats (#370, #391), from the live client.

    python scripts/check_moving_skills.py --install <game> --tools <reader tools> [--json docs/evidence/OPEN-SKILLS/moving.json]

A skill's own penalty for moving while it is used, its ramp and its lock apply to that skill only. For each skill of the committed census
(`refused_skills.py`) that a player can get and that scores, by default or with the open skills snapshot, `ClientScorer.score_movement` runs on a
bare build with a distance to cover during the fight, for a skill with a contact point and for one without: with the client's value of the
stat, and with another value. The record lists the stats that change the route number. The coverage map reads it. The file holds client ids only.
"""
import argparse
import copy
import json
from pathlib import Path

import refused_skills as census
from check_trigger_skills import HASHES
from pob2opt.catalog import charge_sources, condition_keywords, movement as catalog, open_skills, skill_charges
from pob2opt.combat import movement as model
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs

SCHEMA = "evidence.moving_skills/1"
CENSUS = Path(__file__).resolve().parents[1] / "docs/evidence/OPEN-SKILLS/census.json"
STATS = (catalog.ACTION, catalog.RAMP, catalog.LOCK)
# A distance no fight covers, so the speed while the skill is used counts all the time.
SCENARIOS = tuple(model.Scenario(leg_units=300, fight_units=100_000, life=2000, contact_percent=c) for c in (50, None))


def other(stat, value):
    """Another value of the stat. The ramp is made slow: a fast one that ends within the use costs as much when it starts as it gives back after."""
    return value // 2 - 7 if stat == catalog.ACTION else max(value // 8, 1) if stat == catalog.RAMP else (value + 35) % 90


def values(effect, stat):
    """The places of a snapshot effect that hold the stat."""
    for part in effect["parts"].values():
        for held in (part["constants"], *part["levels"].values()):
            if stat in held:
                yield held


def route(scorer, build):
    """The route number in every scenario, or the reasons of the refusal."""
    got = [scorer.score_movement(build, census.ENEMY, s) for s in SCENARIOS]
    return next((g.reasons for g in got if g.status != "scored"), None) or [g.dps for g in got]


def run(scorer, skills, opened):
    """{effect id: [stats that change the route number]} and {effect id: why none is tried}."""
    bases, found, why = census.plain_bases(scorer.replay), {}, {}
    snap = scorer.movement
    for eid, row in sorted(skills.items()):
        effect = snap["effects"].get(eid)
        own = [s for s in STATS if effect and next(values(effect, s), None) is not None]
        if "out" in row or not own:
            continue
        ways = [(on, part, classes) for on, parts in ((False, row["before"]), (True, census.after(row))) for part, got in parts.items()
                for classes in [got.get("scored")] if classes is not None]
        if not ways:
            why[eid] = "refused"
            continue
        on, part, classes = ways[0]
        scorer.open_skills = scorer.replay.open_skills = opened if on else None
        charges, pair = census.declared(row, part)
        build = census.build(eid, row["level"], int(part), bases.get(classes[0]) if classes else None, charges, pair)
        base = route(scorer, build)
        if isinstance(base, tuple):
            why[eid] = "; ".join(base)
            continue
        moves = []
        for stat in own:
            scorer.movement = {**snap, "effects": {**snap["effects"], eid: copy.deepcopy(effect)}}
            for held in values(scorer.movement["effects"][eid], stat):
                held[stat] = other(stat, held[stat])
            if route(scorer, build) != base:
                moves.append(stat)
        scorer.movement = snap
        if moves:
            found[eid] = moves
        if len(moves) < len(own):
            why[eid] = "does not change with " + ", ".join(s for s in own if s not in moves)
    return found, why


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    where = args.install.resolve(), args.tools.resolve()
    snaps = {"charges": skill_charges.capture(*where), "open_skills": open_skills.capture(*where), "movement": catalog.capture(*where),
             "uptime": charge_sources.capture(*where), "conditions": condition_keywords.capture(*where)}
    scorer = cs.from_client(*where, {**HASHES, **{k: content_hash(v) for k, v in snaps.items()}})
    skills = json.loads(CENSUS.read_text(encoding="utf-8"))["skills"]
    found, why = run(scorer, skills, scorer.open_skills)
    print(len(found), "skills move the score with their own stats,", sum(map(len, found.values())), "stats;", len(why), "with a reason")
    if args.json:
        args.json.write_text(json.dumps({"schema": SCHEMA, "moves": found, "why": why}, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
