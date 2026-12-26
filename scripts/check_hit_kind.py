"""Proof run of the kind of a hit and of the projectile count (`combat.hit_kind`, `combat.projectile_count`, #361) on the client's data.

    python scripts/check_hit_kind.py --install <PoE2 Steam dir> --tools <client tools> [--json FILE]

Every stat set the standard mode scores is scored with every weapon class it can use, with a passive that raises projectile damage, with one that raises melee
damage, on a declared pack with one more projectile, one more arrow, or arrows that pierce, and on targets far apart with one more projectile. Then:

* moved     the stat sets whose number differs from the one by the skill's types, as [by the types, by the stat set].
* layouts   the same for `total_dps` of a bare build on `LAYOUTS`, whose places are in the file, for a mode left open and for a declared contact use.
* primary   the number of the primary target with a second target nearer the character, for every stat set whose hit is of another kind than its skill:
            how many runs were compared, and those that differ.
* states    the same for stun, pin and ailments: Heavy Stun and Pin buildup of a hit (a share of the enemy's poise) and its shock chance, plain and with a stat for
            projectile or melee hits.
* proof     {stat: {skill: [stat set and weapon, probe, the score, the score without the stat]}}. `hit_kind.claims` reads it.
* still     the skills with the stat for which no run changed.

Spec: docs/specs/hit-kind.md. The result: docs/evidence/HIT-KIND/proof.json. Takes about a minute.
"""
import argparse
import json
import re
import sys
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer")]
import refused_skills as census  # noqa: E402
from check_second_options import Bench  # noqa: E402
from dataclasses import replace  # noqa: E402

from pob2opt.combat import crowd_control, delivery, elemental, geometry, hit_kind, projectile_count  # noqa: E402
from pob2opt.evaluation import modes  # noqa: E402

DAMAGE = {"projectile damage": ("projectile_damage_+%", "FireballPlayer"), "melee damage": ("melee_damage_+%", "MeleeQuarterstaffPlayer")}  # and a skill it holds for
DECLARED = {"arrow pierce": "arrow_base_number_of_targets_to_pierce", "added projectile": "number_of_additional_projectiles",
            "added arrow": "number_of_additional_arrows", "added projectile, targets apart": "number_of_additional_projectiles"}
READ = tuple(dict.fromkeys((*hit_kind.READ, *projectile_count.READ)))
PACK = tuple(geometry.Place(f"t{i}", 20 + 6 * (i // 6), 6 * (i % 6) - 15, 1) for i in range(36))  # more targets than any skill here has projectiles
APART = tuple(geometry.Place(f"t{i}", 20, 80 * i, 1) for i in range(4))  # too far from each other for a projectile that splits
# (x, y, radius) of the targets, the first is the primary one
LAYOUTS = {"one": ((20, 0, 1),), "two": ((20, 0, 1), (34, 6, 1)),
           "pack": ((20, 0, 1), (26, 4, 1), (30, -6, 1), (34, 8, 1), (40, 0, 1), (44, -10, 1), (52, 6, 1), (60, 0, 1))}
NEARER = ((30, 0, 1), (18, 12, 1))  # the second target is nearer the character than the primary one
MODES = {"open": None, "contact": "contact"}
STATES = {"heavy stun": (), "heavy stun, projectile stat": (("check", "projectile_hit_damage_stun_multiplier_+%", 100),),
          "heavy stun, melee stat": (("check", "melee_hit_damage_stun_multiplier_+%", 100),), "pin": (("check", "all_projectile_damage_can_pin", 1),),
          "shock chance, projectile stat": (("check", "projectile_shock_chance_%", 20),)}


class Runs:
    def __init__(self, scorer):
        self.sc = scorer
        self.bases = census.plain_bases(scorer.replay)
        self.rows = json.loads((ROOT / "docs" / "evidence" / "OPEN-SKILLS" / "census.json").read_text(encoding="utf-8"))["skills"]
        first, bench = {}, Bench(scorer)
        for skill, _, _, build in self.sets():
            first.setdefault(skill, build)
        self.nodes = {k: next(g for g in bench.nodes(stat) if self.dps(replace(first[skill], nodes=(g,))) not in (None, self.dps(first[skill])))
                      for k, (stat, skill) in DAMAGE.items()}

    def dps(self, build):
        got = self.sc.score(build, census.ENEMY)
        return float(got.dps) if got.status == "scored" else None

    def sets(self):
        for skill, row in sorted(self.rows.items()):
            for part, classes in sorted(row["before"].items()):
                for kind in sorted({x for y in classes.values() for x in y}) or [None]:
                    charges, pair = census.declared(row, part)
                    yield skill, int(part), kind, census.build(skill, row["level"], int(part), self.bases.get(kind), charges, pair)

    def number(self, build, probe):
        if probe in DECLARED:
            got = self.sc.score_delivery(build, census.ENEMY, delivery.Scenario(APART if "apart" in probe else PACK, mode="contact", stats=(("check", DECLARED[probe], 1),)))
            return float(got.total_dps) if got.status == "scored" else None
        return self.dps(replace(build, nodes=(self.nodes[probe],)))

    def state(self, build, probe):
        """The number of a probe of `STATES`, None without one."""
        if probe.startswith("shock"):
            got = self.sc.score_elemental(build, census.ENEMY, elemental.Scenario(enemy_level=census.LEVEL, stats=STATES[probe]))
            return None if got.status != "scored" else float(got.ailments["shock"]["chance_per_hit"])
        got = self.sc.score_stun(build, census.ENEMY, crowd_control.Scenario(enemy_level=census.LEVEL, stats=STATES[probe]))
        row = got.dealt.get("pin" if probe == "pin" else "heavy_stun") if got.status == "scored" else None
        return None if row is None else float(row["per_hit"])

    def layout(self, build, at, mode):
        """[primary, total] dps of the build on a layout, None when it is refused."""
        got = self.sc.score_delivery(build, census.ENEMY, delivery.Scenario(tuple(geometry.Place(f"t{i}", *p) for i, p in enumerate(at)), mode=mode))
        return [float(got.dps), float(got.total_dps)] if got.status == "scored" else None

    def by_types(self, fn):
        """fn() with the kind of the hit by the types of the skill, as in the minimal mode."""
        self.sc.replay.hit_kinds = False
        try:
            return fn()
        finally:
            self.sc.replay.hit_kinds = True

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
    moved, states, proof, carriers, layouts, primary, compared = {}, {}, {}, {}, {}, {}, 0
    for skill, part, kind, build in runs.sets():
        stats = scorer.replay.set_stats(skill, part)
        if stats is None or scorer.score(build, census.ENEMY).status != "scored":
            continue
        name = f"{skill}#{part} {kind or 'no weapon'}"
        for how, mode in MODES.items():
            for at in LAYOUTS:
                now, was = (f(lambda: runs.layout(build, LAYOUTS[at], mode)) for f in (lambda fn: fn(), runs.by_types))
                if now != was:
                    layouts.setdefault(name, {})[f"{at}, {how}"] = [was and was[1], now and now[1]]
            if scorer.replay.hit_tags(build) != scorer.replay.skill_tags(skill):
                now, was = (f(lambda: runs.layout(build, NEARER, mode)) for f in (lambda fn: fn(), runs.by_types))
                compared += 1
                if (now and now[0]) != (was and was[0]):
                    primary.setdefault(name, {})[how] = [was and was[0], now and now[0]]
        both = [(name, build)]
        if projectile_count.DOUBLE in stats:
            both.append((name + " in each hand", replace(build, hands=("Weapon 1", "Weapon 2"), items=tuple(
                {**i, "slot": slot} for i in build.items for slot in ("Weapon 1", "Weapon 2")))))
        for (name, build), probe in product(both, (*DAMAGE, *(DECLARED if hit_kind.ARROWS in stats else ("added projectile", "added projectile, targets apart")))):
            now, was = runs.number(build, probe), runs.by_types(lambda: runs.number(build, probe))
            if now != was:
                moved.setdefault(probe, {})[name] = [was, now]
            for stat in READ:
                if stat not in stats:
                    continue
                carriers.setdefault(stat, set()).add(skill)
                if skill in proof.setdefault(stat, {}):
                    continue
                other = runs.without(skill, stat, lambda: runs.number(build, probe))
                if other != now:
                    proof[stat][skill] = [name, probe, now, other]
        for probe in STATES:
            now, was = runs.state(build, probe), runs.by_types(lambda: runs.state(build, probe))
            if now != was:
                states.setdefault(probe, {})[name] = [was, now]
    still = {stat: sorted(skills - set(proof.get(stat, {}))) for stat, skills in sorted(carriers.items())}
    return {"moved": moved, "layouts": {"places": LAYOUTS, "moved": layouts}, "primary": {"places": NEARER, "compared": compared, "differs": primary}, "states": states, "proof": {k: dict(sorted(v.items())) for k, v in sorted(proof.items())}, "still": still}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    out = check(modes.standard(args.install, args.tools))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        text = re.sub(r"\[\s+([^][]*?)\s+\]", lambda m: "[" + re.sub(r"\s*\n\s*", " ", m[1]) + "]", json.dumps(out, indent=1))  # a run on one line
        args.json.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(len(out["layouts"]["moved"]), out["primary"]["compared"], out["primary"]["differs"], {k: len(v) for k, v in out["states"].items()})
    print({k: len(v) for k, v in out["moved"].items()}, {k: len(v) for k, v in out["proof"].items()}, out["still"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
