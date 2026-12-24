"""Smoke search: one class, one skill, bounded node and item pools from the client catalogs, scored by the client engine.

Candidates come from the existing branch generator (`chayula.branches.branches`: tree x items, a seeded permutation of the full
product) and are checked by `chayula.completion.complete` (slot, stock, cap and requirement rules), then scored with
`evaluation.client_score` and ranked with `chayula.frontier` (an unranked build is excluded, never scored low). Pools are drawn
from the catalogs with a seeded RNG, never from PoB:

  trees   `--trees` node sets of `--nodes` passive nodes each (any node of the passive snapshot that carries a stat)
  items   `--items` candidates in each slot (`--weapons` in the weapon slot): a real base (weapon or armour snapshot; ring and amulet have no base table, so
          their base id is a placeholder) with `--mods` mods from the gear snapshot that suit the slot, rolled at the middle
  pool    `uniform`: any eligible node or mod. `readable`: only nodes and mods whose every stat the lexicon turns into a row. `scorable`:
          only those whose rows a consumer reads once placed (hit or defence name, no condition, count, scale or weapon class)

The node sets are not connected to the class start: path legality is outside this model, so a "tree" is a set of allocated
nodes. The enemy is the client's natural monster of `--enemy-level` with a declared hit (`--multiplier`, damage over the five
types in PoB's shape). Output is JSON: counts, the fraction ranked, the refusal reasons by rows, the top five.

A spell needs no weapon: `--weapon-optional`, and a class with no captured weapon base (`--weapon-class Wand`) leaves the weapon slot out.
`--pool-filter client` keeps only character-tree nodes and rollable item mods (client fields, `scripts/pool_fields.py`). `--round3` builds the
minimal scorer with the round 3 rules and `--attribute-choice Str|Dex|Int` gives every "+5 to any Attribute" node that attribute.
`--condition` passes conditions that hold for every build (default none: a model choice, never assumed). `--coverage defence-read`
is a coverage rule of the minimal scorer. The scorer is the standard one (`evaluation/modes.py`) unless `--mode minimal` or a hash flag is given. `--dump` writes every candidate's score for `scripts/coverage_gap.py`.

Run `python scripts/smoke_search_score.py --help`. Commands and the expected result are in docs/evidence/P07/score-2e216b1/README.md
and docs/evidence/P07/coverage-gap-cfbc04d/README.md.
"""
import argparse
import json
import random
import sys
from collections import Counter
from fractions import Fraction
from itertools import islice
from pathlib import Path

from pob2opt.catalog import armour_bases, class_base, client_stats, gear
from pob2opt.catalog.passives import DEFENCE_NAMES
from pob2opt.combat import modifiers
from pob2opt.chayula import repair as P
from pob2opt.chayula.branches import branches, size
from pob2opt.chayula.completion import complete
from pob2opt.combat import enemy_presets
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs, modes

SLOTS = ("Weapon 1", "Helmet", "Body Armour", "Ring 1", "Amulet")
SHARES = {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": Fraction(2, 5)}
WEAPON_CLASS = "One Hand Mace"


def norm(reason):
    """A reason without the specifics that make every row unique."""
    for head in ("requires ", "count required", "several counts", "scope: needs ", "weapon class: needs "):
        if reason.startswith(head):
            return head.strip() + " ..."
    return reason


def eligible(mod, slot):
    stats = {s for s, _ in mod["stats"]}
    if mod["granted"] or not mod["stats"]:
        return False
    if slot == "Weapon 1":
        return not stats & set(gear._LOCAL_ARMOUR)
    if slot in gear.ARMOUR_ITEM_SLOTS:
        return not stats & set(gear._LOCAL)
    return not stats & (set(gear._LOCAL) | set(gear._LOCAL_ARMOUR))


def readable_mod(mod, derived):
    return all((derived.get(s) or {}).get("templates") for s, _ in mod["stats"])


def consumable(rows):
    """Every row is one a consumer reads once placed: a hit or defence name, no condition, count, scale or weapon class."""
    names = modifiers._DAMAGE_NAMES | set(modifiers._FLAT) | set(modifiers._KINDS) | DEFENCE_NAMES | set(class_base.ATTRIBUTES)
    return bool(rows) and all(r["name"] in names and r["kind"] in ("INC", "MORE", "BASE") and not r.get("requires")
                              and not r.get("scale") and not r.get("weapon_class") and not r.get("unapplied")
                              for r in rows)


def stat_rows(derived, stats, source):
    out = []
    for stat, value in stats:
        r = derived.get(stat)
        if not r or not r["templates"]:
            return None
        out += client_stats.rows(stat, value, source, r)
    return out


def modeled_bases(scorer, args, enemy):
    """(weapon bases of the class, the ones the engine scores bare): a base whose implicit stats are unmodeled is refused
    by the engine whatever else is worn, so the weapon pool draws from the others."""
    every = sorted(w["base_id"] for w in scorer.snapshots["damage"]["weapons"] if w["class_id"] == args.weapon_class)
    if not every:
        return every, every
    ok = [b for b in every if scorer.score(cs.Build(args.class_name, args.level, args.skill, args.skill_level, (),
                                                     ({"slot": "Weapon 1", "base_id": b, "mods": []},), rewards=None),
                                           enemy).status == "scored"]
    return every, ok


def pools(scorer, args, enemy):
    rng = random.Random(args.seed)
    snaps = scorer.snapshots
    derived = scorer.gear.derived
    nodes = sorted(n["graph_id"] for n in snaps["passives"]["nodes"] if n["stats"])
    if scorer.tree:  # a node off the tree is refused
        nodes = [g for g in nodes if g in scorer.passives.tree.nodes]
    fields = getattr(args, "pool_fields", None)
    if fields:
        nodes = [g for g in nodes if fields["nodes"].get(g, {}).get("tree_node")]
    pder = scorer.passives.derived
    if args.pool == "readable":
        nodes = [g for g in nodes if all((pder.get(s) or {}).get("templates") for s, _ in scorer.passives[g]["stats"])]
    if args.pool == "scorable":
        nodes = [g for g in nodes if (r := stat_rows(pder, scorer.passives[g]["stats"], "p")) is not None and consumable(r)]
    trees = [sorted(rng.sample(nodes, args.nodes)) for _ in range(args.trees)]
    mods = sorted((m for m in snaps["gear"]["mods"]), key=lambda m: m["id"])
    if fields:
        mods = [m for m in mods if fields["mods"].get(m["id"], {}).get("rollable")]
    if args.pool == "readable":
        mods = [m for m in mods if readable_mod(m, derived)]
    if args.pool == "scorable":
        mods = [m for m in mods if (r := stat_rows(derived, [(s, hi) for s, (lo, hi) in m["stats"]], "m")) is not None
                and consumable(r)]
    every, modeled = modeled_bases(scorer, args, enemy)  # no snapshot base in the class (wands and staves are not captured): no weapon
    bases = {"Weapon 1": modeled}
    for slot in ("Helmet", "Body Armour"):
        bases[slot] = sorted(b for b, row in scorer.armour.items() if row["item_class"] in armour_bases.SLOT_CLASSES[slot])
    bases["Ring 1"], bases["Amulet"] = ["ring"], ["amulet"]
    items = {}
    for slot in SLOTS:
        if slot == "Weapon 1" and not modeled:
            continue
        pool = [m for m in mods if eligible(m, slot)]
        for k in range(args.weapons if slot == "Weapon 1" else args.items):
            chosen = rng.sample(pool, args.mods)
            base = rng.choice(bases[slot])
            items[f"{slot}#{k}"] = {"slot": slot, "base_id": base, "mods": [
                {"mod_id": m["id"], "values": [(lo + hi) // 2 for _, (lo, hi) in m["stats"]]} for m in chosen]}
    return trees, items, (len(every), len(modeled))


def build_problem(trees, items):
    problem = P.Problem(
        items=tuple(P.Item(i, v["slot"], cost=len(v["mods"]), weapon=v["slot"] == "Weapon 1") for i, v in items.items()),
        trees=tuple(P.Tree(f"tree{k}") for k in range(len(trees))), loadouts=(P.Loadout("-"),),
        weaponsets=(P.WeaponSet("set", slots=("Weapon 1",)),), weapon_slots=("Weapon 1",))
    return problem


def run(scorer, args):
    preset = enemy_presets.natural(scorer.monsters, scorer.rules, args.enemy_level)
    enemy = cs.profile(preset, SHARES, Fraction(args.multiplier), crit_chance=5, hit_rate=1 / 0.7, window_s=10.0)
    trees, items, bases = pools(scorer, args, enemy)
    attribute_nodes = {n["graph_id"] for n in scorer.snapshots["passives"]["nodes"]
                       if any(st == "display_passive_attribute_text" for st, _ in n["stats"])}
    problem = build_problem(trees, items)
    total = size(problem, ["default"])
    entries, refusals, rows, legal = [], Counter(), Counter(), 0
    for origin, branch in islice(branches(problem, ["default"], args.seed), min(total, args.budget)):
        result, why, _ = complete(problem, branch)
        if result is None:
            refusals["illegal: " + norm(why)] += 1
            continue
        if not args.weapon_optional and not any(items[i]["slot"] == "Weapon 1" for i in branch.items):
            refusals["illegal: an attack skill needs a weapon"] += 1
            continue
        legal += 1
        tree = int(branch.tree[4:])
        worn = tuple(items[i] for i in branch.items)
        choices = tuple((g, args.attribute_choice) for g in trees[tree] if g in attribute_nodes) if args.attribute_choice else ()
        build = cs.Build(args.class_name, args.level, args.skill, args.skill_level, tuple(trees[tree]), worn,
                         rewards=None,
                         conditions=frozenset(args.condition), choices=choices,
                         enemy_states=enemy_states(args))
        sc = scorer.score(build, enemy)
        identity = content_hash([branch.tree, list(branch.items)])[:16]
        entries.append((identity, result.cost, sc, branch))
        if sc.status != "scored":
            refusals["refused: " + norm(sc.reasons[0])] += 1
            continue
        if not sc.ranked:
            refusals["unranked: coverage below threshold"] += 1
        for u in sc.unapplied:
            rows["unapplied: " + norm(u[4])] += 1
        for r in sc.refused:
            rows["refused: " + norm(r[2])] += 1
    if args.dump:
        args.dump.write_text(json.dumps({i: s.as_dict() for i, _, s, _ in entries}, indent=0, default=str), encoding="utf-8")
    ranking, excluded, report = cs.rank([(i, c, s) for i, c, s, _ in entries])
    scored = [e for e in entries if e[2].status == "scored"]
    ranked = [e for e in entries if e[2].status == "scored" and e[2].ranked]
    by_id = {i: b for i, _, _, b in entries}
    best = [{"id": i, "dps": float(s.dps), "ehp": s.survival["ehp"], "survives": s.survival["survives"],
            "coverage": float(s.coverage), "tree": by_id[i].tree, "items": list(by_id[i].items),
             **({} if s.not_covered is None else {"not_covered": {k: s.not_covered[k] for k in ("hits_err", "missing")}})}
            for i, s in ranking]
    top, open_ = ([b for b in best if ("not_covered" in b) is gap][:5] for gap in (False, True))
    return {
        "scorer_pins": dict(scorer.pins), "class": args.class_name, "level": args.level, "skill": args.skill,
        "skill_level": args.skill_level, "pool": args.pool, "pool_filter": args.pool_filter, "round3": args.round3 or bool(scorer.mode), "attribute_choice": args.attribute_choice, "enemy_states": [list(s) if isinstance(s, tuple) else s for s in enemy_states(args)], "seed": args.seed, "conditions": sorted(args.condition), "coverage_rule": scorer.coverage_rule, "threshold": str(scorer.threshold),
        "enemy": enemy.name, "weapon_bases_of_class_and_modeled": bases, "product_size": total, "enumerated": min(total, args.budget), "legal": legal,
        "scored": len(scored), "ranked": len(ranked),
        "coverage_min_median_max": ([str(c[0]), str(c[len(c) // 2]), str(c[-1])] if (c := sorted(
            e[2].coverage for e in scored)) else None),
        "ranked_fraction_of_legal": len(ranked) / legal if legal else None,
        "ranked_fraction_of_scored": len(ranked) / len(scored) if scored else None,
        "refusal_reasons_by_candidates": refusals.most_common(),
        "refusal_reasons_by_rows": rows.most_common(5),
        "top5": top, **({"top5_not_settled": open_} if open_ else {}),
        "top1_applied": [list(r) for r in ranking[0][1].applied] if ranking else [],
        "python": sys.version.split()[0],
        "ranking_digest": content_hash([[i, str(s.dps), s.digest] for i, s in ranking]),
        "scores_digest": content_hash([[i, s.digest] for i, _, s, _ in entries]),
        "frontier": list(report.frontier)[:10],
        "excluded": len(excluded),
    }


def enemy_states(args):
    """The enemy states of the options: Fully Broken Armour, --exposure fire=20, --intimidated 10, --withered 5x4 (stacks x percent)."""
    out = list(args.enemy_state)
    if args.exposure:
        out.append(("Exposure", tuple((t, int(p)) for t, _, p in (e.partition("=") for e in args.exposure))))
    if args.intimidated is not None:
        out.append(("Intimidated", args.intimidated))
    if args.withered:
        stacks, _, per = args.withered.partition("x")
        out.append(("Withered", int(stacks), int(per)))
    return tuple(out)


def parser():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    modes.add_arguments(ap)
    ap.add_argument("--class-name", default="Warrior")
    ap.add_argument("--level", type=int, default=50)
    ap.add_argument("--skill", default="Melee1HMacePlayer")
    ap.add_argument("--skill-level", type=int, default=12)
    ap.add_argument("--weapon-class", default=WEAPON_CLASS, help="weapon class the weapon pool draws its bases from (a class with no captured base, e.g. Wand: no weapon slot)")
    ap.add_argument("--weapon-optional", action="store_true", help="the skill needs no weapon (a spell): a build without one is legal")
    ap.add_argument("--enemy-level", type=int, default=50)
    ap.add_argument("--multiplier", default="15/44", help="the declared enemy hit: level damage x this, per type")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--budget", type=int, default=3000, help="candidates to enumerate (at most the product)")
    ap.add_argument("--trees", type=int, default=4)
    ap.add_argument("--nodes", type=int, default=6)
    ap.add_argument("--items", type=int, default=2)
    ap.add_argument("--weapons", type=int, default=6, help="weapon candidates (most weapon mods are unreadable)")
    ap.add_argument("--mods", type=int, default=2)
    ap.add_argument("--pool", choices=("uniform", "readable", "scorable"), default="uniform")
    ap.add_argument("--pool-filter", choices=("none", "client"), default="none",
                    help="client: only character-tree nodes and rollable (prefix or suffix, item domain, spawnable) mods, from client fields")
    ap.add_argument("--round3", action="store_true", help="the round 3 rules (rule id gains +round3)")
    ap.add_argument("--attribute-choice", choices=("Str", "Dex", "Int"), help="attribute of every '+5 to any Attribute' node (round 3)")
    ap.add_argument("--states-hash", help="SHA-256 of the catalog.enemy_states/1 snapshot (round 3): needed for --enemy-state")
    ap.add_argument("--enemy-state", action="append", default=[], choices=("Fully Broken Armour",),
                    help="an enemy state that holds for every build (round 3, needs --states-hash); repeatable")
    ap.add_argument("--exposure", action="append", default=[], metavar="TYPE=POINTS",
                    help="the enemy is exposed (round 3, needs --states-hash): resistance points off, per type fire, cold, lightning")
    ap.add_argument("--intimidated", type=int, metavar="PERCENT", help="the enemy is Intimidated: percent increased damage taken (round 3)")
    ap.add_argument("--withered", metavar="STACKSxPERCENT", help="the enemy is Withered: stacks x percent increased chaos damage taken per stack")
    ap.add_argument("--threshold", default="9/10", help="coverage a build needs to be ranked")
    ap.add_argument("--condition", action="append", default=[], metavar="WORDS",
                    help="a condition that holds for every build (the game's words, e.g. 'while on Low Life'); repeatable. "
                         "A model choice, default none")
    ap.add_argument("--coverage", choices=tuple(cs.COVERAGES),
                    help="of the minimal scorer; the standard one takes only its own. rows (the default): the pinned row-count coverage. defence-read: a local armour stat the defences apply is not counted unread")
    ap.add_argument("--repeat", action="store_true", help="run twice and require the same digest")
    ap.add_argument("--dump", type=Path, help="write every candidate's score here (for diffing two runs)")
    ap.add_argument("--out", type=Path)
    return ap


def main(argv=None):
    args = parser().parse_args(argv)
    scorer = modes.of_arguments(args, args.install.resolve(), args.tools.resolve(), Fraction(args.threshold),
                                {"enemy_states": args.states_hash}, coverage=args.coverage, round3=args.round3)
    if args.pool_filter == "client":
        import pool_fields
        args.pool_fields = pool_fields.capture(args.install.resolve(), args.tools.resolve())
    result = run(scorer, args)
    if args.repeat:
        again = run(scorer, args)
        if again != result:
            raise SystemExit("second run differs from the first")
        result["repeat_identical"] = True
    text = json.dumps(result, indent=1, default=str)
    print(text)
    if args.out:
        args.out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
