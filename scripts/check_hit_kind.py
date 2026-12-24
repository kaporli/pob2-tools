"""Proof run of the kind of a hit (`combat.hit_kind`, #361) on the client's data.

    python scripts/check_hit_kind.py --install <PoE2 Steam dir> --tools <client tools> [--json FILE]

Every stat set the standard mode scores, with every weapon class it can use, is scored bare and with one passive that raises projectile damage, melee damage,
or stun from projectiles or melee hits, and the bow skills on a declared pack with "Arrows Pierce an additional Target". Then:

* moved     the stat sets whose number differs from the one by the skill's types, with both numbers.
* proof     per stat and skill, a run in which the score changes when the stat is taken out of the stat sets. A skill without one is listed under `still`.

Spec: docs/specs/hit-kind.md. The result: docs/evidence/HIT-KIND/proof.json. Takes about two minutes.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer")]
import refused_skills as census  # noqa: E402
from check_second_options import Bench  # noqa: E402
from dataclasses import replace  # noqa: E402

from pob2opt.combat import delivery, geometry, hit_kind  # noqa: E402
from pob2opt.evaluation import modes  # noqa: E402

PROBES = {"projectile damage": "projectile_damage_+%", "melee damage": "melee_damage_+%"}
PIERCE = (("check", "arrow_base_number_of_targets_to_pierce", 1),)
PACK = tuple(geometry.Place(f"t{i}", x, y, 1) for i, (x, y) in enumerate(((20, 0), (26, 4), (30, -6), (34, 8))))


class Runs:
    def __init__(self, scorer):
        self.sc, self.kinds = scorer, scorer.replay
        bench = Bench(scorer)
        self.nodes = {k: next(g for g in bench.nodes(stat) if len(scorer.passives[str(g) if str(g) in scorer.passives else g]["stats"]) == 1) for k, stat in PROBES.items()}
        self.bases = census.plain_bases(scorer.replay)
        self.rows = json.loads((ROOT / "docs" / "evidence" / "OPEN-SKILLS" / "census.json").read_text(encoding="utf-8"))["skills"]

    def sets(self):
        for skill, row in sorted(self.rows.items()):
            for part, classes in sorted(row["before"].items()):
                for kind in sorted({x for y in classes.values() for x in y}) or [None]:
                    charges, pair = census.declared(row, part)
                    yield skill, int(part), kind, census.build(skill, row["level"], int(part), self.bases.get(kind), charges, pair)

    def number(self, build, probe):
        if probe == "arrow pierce":
            got = self.sc.score_delivery(build, census.ENEMY, delivery.Scenario(PACK, mode="contact", stats=PIERCE))
            return float(got.total_dps) if got.status == "scored" else None
        got = self.sc.score(replace(build, nodes=(self.nodes[probe],)), census.ENEMY)
        return float(got.dps) if got.status == "scored" else None

    def without(self, skill, stat, fn):
        """fn() with the stat taken out of every stat set of the skill."""
        held = self.sc.open_skills.skills[skill]
        self.sc.open_skills.skills[skill] = [[i, [s for s in stats if s != stat], *rest] for i, stats, *rest in held]
        try:
            return fn()
        finally:
            self.sc.open_skills.skills[skill] = held


def check(scorer):
    runs = Runs(scorer)
    moved, proof, carriers = {}, {}, {}
    for skill, part, kind, build in runs.sets():
        stats = scorer.replay.set_stats(skill, part)
        if stats is None or scorer.score(build, census.ENEMY).status != "scored":
            continue
        name = f"{skill}#{part} {kind or 'no weapon'}"
        for probe in (*PROBES, *(("arrow pierce",) if hit_kind.ARROWS in stats else ())):
            now = runs.number(build, probe)
            scorer.replay.hit_kinds = False
            was = runs.number(build, probe)
            scorer.replay.hit_kinds = True
            if now != was:
                moved.setdefault(probe, {})[name] = [was, now]
            for stat in hit_kind.READ:
                if stat not in stats:
                    continue
                carriers.setdefault(stat, set()).add(skill)
                if skill in proof.setdefault(stat, {}):
                    continue
                other = runs.without(skill, stat, lambda: runs.number(build, probe))
                if other != now:
                    proof[stat][skill] = [name, probe, now, other]
    still = {stat: sorted(skills - set(proof.get(stat, {}))) for stat, skills in sorted(carriers.items())}
    return {"moved": moved, "proof": {k: dict(sorted(v.items())) for k, v in sorted(proof.items())}, "still": still}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    out = check(modes.standard(args.install, args.tools))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print({k: len(v) for k, v in out["moved"].items()}, {k: len(v) for k, v in out["proof"].items()}, out["still"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
