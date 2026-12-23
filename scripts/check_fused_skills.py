"""Which own stats move the score of the skills on a fuse and of Detonator skills (#333), from the live client.

    python scripts/check_fused_skills.py --install <game> --tools <reader tools> [--json docs/evidence/FUSED-SKILLS/moving.json]

The coverage map files a skill of the client types DetonatesAfterTime or Detonator under traps and mines. For each of them that the committed
census (`refused_skills.py`) scores, by default or with the open skills snapshot, this changes one stat of the skill in the loaded snapshots and
scores it again:

  hit       `ClientScorer.score`: weapon and spell damage, conversions, the area flag, the detonation time and the limit of the blasts that wait. The
            time and the limit must also change the score with two weapons and `score_deployed` of a totem, for a skill that can have them
  delivery  `ClientScorer.score_delivery` on a row of targets, for the radii and the projectile, chain and fork stats

The record lists, per skill, whether its score needs the open skills snapshot and which stats change a number. `combat.blasts.gate` reads it for the
coverage map. "default_only": what changes only the score of a stat set the snapshot refuses. It also sweeps the speed, the fuse and the limit of the
delayed blasts, and the projectiles and the recovery of the grenades: no sweep may lower a score. The file holds client ids only.
"""
import argparse
import json
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import coverage_map
import refused_skills as census
from check_trigger_skills import HASHES
from pob2opt.catalog import delivery as delivery_catalog, deployables as deployables_catalog, open_skills, skill_charges, skill_conversions, skill_geometry
from pob2opt.combat import blasts, delivery, deployables, geometry
from pob2opt.combat.mitigation import Enemy
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs

SCHEMA = "evidence.fused_skills/1"
CENSUS = Path(__file__).resolve().parents[1] / "docs/evidence/OPEN-SKILLS/census.json"
# Resistances that differ, so a conversion changes the damage.
ENEMY = replace(census.ENEMY, enemy=Enemy(resistances=(("fire", 10), ("cold", 25), ("lightning", 40), ("chaos", -20))))
RADII = ("primary", "secondary", "tertiary")
PLACES = tuple(geometry.Place(f"t{n}", x, 0, 1) for n, x in enumerate(range(0, 72, 3)))
WAYS = (*(("area", r, ()) for r in RADII), *(("contact", "primary", more) for more in (
    (), (("way", "number_of_chains", 2),), (("way", "number_of_additional_projectiles", 2),), (("way", "attack_projectiles_fork", 1),))))
AREA = ("attack_area_damage_+%", "spell_area_damage_+%")
SETS, WEAPON_CLASS = {}, {}  # the stat sets of the open skills snapshot and {base: class}, filled by `measure`
PAIRED = ("One Hand Mace", "Dagger", "Claw", "One Hand Sword", "One Hand Axe")  # the classes a player wears two of
TOTEM, TOTEM_USES = "AncestralWarriorTotemPlayer", deployables.Scenario(charges_per_s={"endurance": 5, "power": 5})
FASTER = 400  # percent cooldown recovery: a skill that waits for its cooldown is not held back by the limit of its blasts without it


def population(tags, skills):
    """The effect ids of the family the map knows as traps, that deal hits and that a player can get and score."""
    return sorted(e for e, row in skills.items() if "Hit" in tags.get(e, ()) and "out" not in row
                  and coverage_map.skill_family(tags[e], ())[0] == blasts.FAMILY and blasts.scored(row))


def deliver(scorer, builds):
    """The delivery numbers over the row of targets: each radius, contact uses, and contact uses that chain or fork. A refused way is left out."""
    got = []
    for build in builds:
        for mode, radius, more in WAYS:
            try:
                s = scorer.score_delivery(build, ENEMY, delivery.Scenario(PLACES, mode=mode, radius=radius, stats=more))
            except ValueError:
                continue
            if s.status == "scored":
                got.append((build.part, mode, radius, more, s.dps, s.total_dps))
    return got


def hit(scorer, builds):
    return [(s.dps if s.status == "scored" else s.reasons) for s in (scorer.score(b, ENEMY) for b in builds)]


def two_weapons(builds):
    """The first build with its weapon in both hands, with a fast attack so the limit binds. Empty for a weapon that is not worn twice."""
    one = builds[0]
    if one.hands:
        return []
    items = [i for i in one.items if WEAPON_CLASS.get(i["base_id"]) in PAIRED]
    return [replace(one, items=(*items, *({**i, "slot": "Weapon 2"} for i in items)), hands=("Weapon 1", "Weapon 2"), speed_pct=FASTER)] if items else []


def in_totem(scorer, build):
    """The dps of the totem that uses the skill, None when the client does not let it. Any other refusal is an error, so no case drops out unseen."""
    s = scorer.score_deployed(replace(build, skill=TOTEM, part=1, charges=None, hands=(), speed_pct=FASTER), ENEMY, TOTEM_USES,
                              deployables.Socketed(build.skill, build.skill_level))
    if s.status == "scored" and s.dps:
        return s.dps
    if any("does not take" in r for r in s.reasons):
        return None
    raise ValueError(f"{build.skill} in {TOTEM}: {s.reasons}")


def stat_names(tree):
    """The geometry stats a part of the snapshot holds."""
    for k, v in tree.items():
        if isinstance(v, dict):
            yield from stat_names(v)
        elif isinstance(v, int) and k in skill_geometry.STATS_4:
            yield k


def scaled(tree, stat):
    """The snapshot part with a larger value of the stat everywhere."""
    if not isinstance(tree, dict):
        return tree
    return {k: (2 * v + 1 if k == stat and isinstance(v, int) else scaled(v, stat)) for k, v in tree.items()}


def geometry_moves(scorer, skill, builds):
    """(the geometry stats of the skill that change what `score_delivery` gives, those tried)."""
    kept, moved = scorer.skill_geometry, []
    base = deliver(scorer, builds)
    own = {k: kept[k][skill] for k in ("effects", "parts") if skill in kept[k]}
    flags = kept["flags"].get(skill, {})
    tried = sorted({*(s for tree in own.values() for s in stat_names(tree)), *(f for held in flags.values() for f in held)})
    for stat in tried:
        change = {k: {**kept[k], skill: scaled(tree, stat)} for k, tree in own.items()}
        without = {p: [f for f in held if f != stat] for p, held in flags.items()}
        scorer.skill_geometry = {**kept, **change, "flags": {**kept["flags"], skill: without}}
        if deliver(scorer, builds) != base:
            moved.append(stat)
    scorer.skill_geometry = kept
    return moved, tried


def hit_moves(scorer, skill, level, builds, opened):
    """(the stats of the hit, the blast and its limit that change the score, those tried)."""
    replay, base, moved, tried = scorer.replay, hit(scorer, builds), [], []

    def compare(*stats):
        tried.extend(stats)
        if hit(scorer, builds) != base:
            moved.extend(stats)

    held = {s for part in scorer_sets(skill) for s in part[1]}
    kept = replay._conv_mods
    keys = [k for k in kept if k[0] == skill and k[1] == level]
    for name in sorted({row[0] for k in keys for row in kept[k][0]}):
        replay._conv_mods = {**kept, **{k: ([r for r in kept[k][0] if r[0] != name], kept[k][1]) for k in keys}}
        compare(*sorted(s for s, n in skill_conversions.STAT_MAP.items() if n == name and s in held))
    replay._conv_mods, kept = kept, replay._area
    if keys := [k for k in kept if k[0] == skill and k[1] == level and kept[k]]:
        replay._area = {**kept, **dict.fromkeys(keys, False)}
        compare(skill_conversions.AREA_STAT)
        replay._area = kept
    kept, row = replay._levels, replay._levels[skill, level]
    for kind, (low, high) in sorted((row["spell"] or {}).items()):
        for end, pair in (("minimum", [low // 2, high]), ("maximum", [low, 2 * high])):
            replay._levels = {**kept, (skill, level): {**row, "spell": {**row["spell"], kind: pair}}}
            compare(f"spell_{end}_base_{kind}_damage")
    replay._levels = kept
    if opened:
        kept, pairs = scorer.open_skills.values, two_weapons(builds) if skill in open_skills.FUSES else []
        totem = in_totem(scorer, builds[0]) if skill in open_skills.FUSES else None
        with_two = hit(scorer, pairs)
        for stat in (*open_skills.FUSE_STATS, open_skills.DUAL_DAMAGE):
            if scorer.open_skills.value(skill, stat, level):
                own = {p: {k: ({**v, "base": 2 * v["base"] + 1} if k == stat else v) for k, v in stats.items()} for p, stats in kept[skill].items()}
                scorer.open_skills.values = {**kept, skill: own}
                cases = [hit(scorer, pairs) != with_two] if pairs else []
                if stat != open_skills.DUAL_DAMAGE:  # it is for two weapons alone
                    cases += [hit(scorer, builds) != base, *([in_totem(scorer, builds[0]) != totem] if totem is not None else [])]
                tried.append(stat)
                moved += [stat] * (bool(cases) and all(cases))
        scorer.open_skills.values = kept
    return sorted(moved), sorted(tried)


def area_nodes(scorer):
    """Passive nodes that give area damage to attacks and to spells, so the area flag of a skill shows."""
    first = {}
    for node, row in sorted(scorer.passives.items()):
        if len(row["stats"]) == 1 and row["stats"][0][0] in AREA:
            first.setdefault(row["stats"][0][0], node)
    return tuple(first[s] for s in AREA)


def builds_of(scorer, skill, row, parts, bases, nodes, opened):
    """The builds a skill is tried with: each stat set that scores, with area damage, with and without fast cooldown recovery."""
    out = []
    for part, got in parts.items():
        if "scored" in got:
            charges, pair = census.declared(row, part)
            plain = census.build(skill, row["level"], int(part), bases.get(got["scored"][0]) if got["scored"] else None, charges, pair)
            out += [replace(plain, nodes=nodes), replace(plain, nodes=nodes, recovery_pct=FASTER)]
    return out


def sweep(scorer, builds):
    """The sweeps of a delayed blast that lower the score: faster attacks, a shorter fuse, a higher limit."""
    opened, bad = scorer.open_skills, []
    kept, skill = opened.values, builds[0].skill
    limit = open_skills.FUSES[skill][0]

    def falls(name, scores):
        if any(b < a for a, b in zip(scores, scores[1:])):
            bad.append(name)

    for b in builds:
        speed = lambda pct: replace(b, extra_stats=(("sweep", "skill_detonation_time_+%", -pct),))  # noqa: E731
        falls(f"part {b.part}: shorter fuse", [scorer.score(speed(p), ENEMY).dps for p in range(0, 100, 7)])
        falls(f"part {b.part}: recovery", [scorer.score(replace(b, recovery_pct=p), ENEMY).dps for p in range(100, 420, 20)])
        if limit:
            falls(f"part {b.part}: limit", [scorer.score(replace(b, extra_stats=(("sweep", "base_limit_+", n),)), ENEMY).dps for n in range(6)])
        blast = blasts.of(opened, skill, b.skill_level, (), scorer.replay.skill_tags(skill), b.charges)
        if b.hands or skill in blasts.ONE_HIT:
            falls(f"part {b.part}: attack speed", [scorer.score(replace(b, speed_pct=p), ENEMY).dps for p in range(60, 700, 9)])
        elif blast.part > 1:
            one, two = (scorer._score_one(replace(b, part=p), ENEMY, step=True).damage for p in (1, blast.part))
            worth = []
            for us in range(1_500_000, 150_000, -7_300):
                uses, more = blasts.pace(Fraction(us, 10 ** 6), blast, one, two)
                worth.append(uses * one + more * two)
            falls(f"part {b.part}: attack speed", worth)
    if in_totem(scorer, builds[0]) is not None:
        falls("totem: shorter fuse", [in_totem(scorer, replace(builds[0], extra_stats=(("sweep", "skill_detonation_time_+%", -p),))) for p in range(0, 100, 7)])
        falls("totem: limit", [in_totem(scorer, replace(builds[0], extra_stats=(("sweep", "base_limit_+", n),))) for n in range(6)])
    opened.values = kept
    return bad


def grenade_sweep(scorer, build):
    """The sweeps of a grenade that lower the dps over the row of targets: more projectiles, faster recovery, faster attacks."""
    def total(b, extra):
        return scorer.score_delivery(b, ENEMY, delivery.Scenario(PLACES, stats=(("sweep", "number_of_additional_projectiles", extra),) if extra else ())).total_dps

    ways = {"projectiles": lambda n: total(replace(build, recovery_pct=900), n), "recovery": lambda n: total(replace(build, recovery_pct=100 + 97 * n), 3),
            "attack speed": lambda n: total(replace(build, recovery_pct=900, speed_pct=60 + 23 * n), 3)}
    got = {name: [way(n) for n in range(16)] for name, way in ways.items()}
    free = [name for name, v in got.items() if any(b < a for a, b in zip(v, v[1:]))]
    return free + (["projectiles are free"] if total(build, 4) != total(build, 0) else [])


def scorer_sets(skill):
    return SETS.get(skill, ())


def measure(scorer, skills):
    """{effect id: {"opened", "hit", "delivery", "tried_hit", "tried_delivery"}} and the sweeps that lower a score."""
    opened, bases, nodes, out, bad = scorer.open_skills, census.plain_bases(scorer.replay), area_nodes(scorer), {}, {}
    SETS.update(opened.skills)
    WEAPON_CLASS.update({b: c for c, b in bases.items()})
    for skill in population(scorer.replay._tags, skills):
        row = skills[skill]
        default = any("scored" in p for p in row["before"].values())
        after = census.after(row)
        corpse = default and not any("scored" in p for p in after.values())
        hits, tried, lands, tried_delivery = {}, set(), set(), set()
        kept = {p: got for p, got in row["before"].items() if corpse or "scored" in after.get(p, ())}  # without the sets the snapshot refuses
        for on, parts in ((False, row["before"]), (True, after)):
            scorer.open_skills = scorer.replay.open_skills = opened if on else None
            builds = builds_of(scorer, skill, row, parts, bases, nodes, on)
            if not builds:
                continue
            moved, all_ = hit_moves(scorer, skill, row["level"], builds, on)
            hits[on] = set(moved)
            tried |= set(all_)
            if on is not default:  # the delivery model is the one opt-in of a skill the default scores
                moved, all_ = geometry_moves(scorer, skill, builds[::2])
                lands |= set(moved)
                tried_delivery |= set(all_)
                if default and kept != parts and (rest := builds_of(scorer, skill, row, kept, bases, nodes, on)):
                    hits["lost"] = lands - set(geometry_moves(scorer, skill, rest[::2])[0])
                    lands -= hits["lost"]
            if on and skill in open_skills.FUSES and (found := sweep(scorer, builds[::2] + two_weapons(builds))):
                bad[skill] = found
            if on and "Grenade" in scorer.replay._tags[skill] and (found := grenade_sweep(scorer, builds[0])):
                bad[skill] = found
        reach = hits[True] if True in hits else hits.get(False, set())
        lost = (hits.get(False, set()) - reach) | hits.get("lost", set())
        out[skill] = {"opened": not default, "hit": sorted(reach), "default_only": sorted(lost), "delivery": sorted(lands), "tried_hit": sorted(tried),
                      "tried_delivery": sorted(tried_delivery), **({"corpse": True} if corpse else {})}
    scorer.open_skills = scorer.replay.open_skills = opened
    return out, bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    where = args.install.resolve(), args.tools.resolve()
    snaps = {"charges": skill_charges.capture(*where), "open_skills": open_skills.capture(*where), "delivery": delivery_catalog.capture(*where),
             "skill_geometry": skill_geometry.capture(*where, 4)}
    deployed = deployables_catalog.capture(*where)
    scorer = cs.from_client(*where, {**HASHES, **{k: content_hash(v) for k, v in snaps.items()}})
    scorer.deployables = deployed
    found, bad = measure(scorer, json.loads(CENSUS.read_text(encoding="utf-8"))["skills"])
    for skill, row in found.items():
        print(skill, "opened" if row["opened"] else "default", "| hit:", *row["hit"], "| delivery:", *row["delivery"])
        still = [s for s in (*row["tried_hit"], *row["tried_delivery"]) if s not in row["hit"] + row["delivery"]]
        if still:
            print("   no change:", *still)
    print("sweeps that lower a score:", bad or "none")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({"schema": SCHEMA, "skills": found}, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
