"""Engine side of the damage-per-use breakdown of the P09 reference candidate (#302). Development tool.

Scores the reference build (same mapping and pruning as `p09_reference_run.py`) against the benchmark enemy and writes the
engine's per-strike chain: base ranges, damage before and after mitigation per type, crit chance and multiplier, hit chance, and
the applied, unapplied and refused rows grouped by name and kind. The PoB side is read by `p09_damage_breakdown_pob.py`
(oracle only); `docs/evidence/P09-REF/damage-gap.json` joins both.

Usage (repository root, PYTHONPATH="pob2-optimizer;scripts"): python scripts/p09_damage_breakdown.py --out engine-damage.json
"""
import argparse
import json
import os
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

import p09_flicker_benchmark as bench
import p09_reference_run as rr
import p09_seed_import as imp
from pob2opt.combat.charges import ChargeMethod
from pob2opt.combat.damage_replay import HitRequest
from pob2opt.combat.encounter import Actor, Target
from pob2opt.evaluation import client_score as cs, workloads


def build_reference(install, tools, which="set_a"):
    """`which`: "set_a" (no declared conditions) or "set_b" (`p09_reference_run.SET_B`); support catalog v4, no tree check, no quality."""
    scorer = rr.make_scorer(install, tools)
    client = imp.Client(install, tools)
    mapped, _, _, choices, _ = imp.map_passives(client, scorer.passives, imp.seed_nodes())
    supp_catalog = {(s["effect_id"], s["level"]) for s in scorer.snapshots["damage"]["supports"]}
    supports = tuple((e, lv) for e, lv, _ in rr.seed_supports(imp.seed_groups()) if (e, lv) in supp_catalog)
    items, _ = rr.map_items(client, scorer, imp.seed_item_texts())
    items = [dict(i, quality=0) for i in items]  # item quality is not scored in the reference run (see checks.quality)
    data = workloads.load_data(*(rr._pair(rr.MODEL / f) for f in ("monster_stats.json", "monster_varieties.json")))
    profile = workloads.enemy_profile(workloads.WORKLOADS[0], data, scorer.rules)
    kw = dict(class_name=rr.CLASS, level=rr.LEVEL, skill=rr.SKILL, skill_level=rr.SKILL_LEVEL, nodes=tuple(sorted(set(mapped.values()))),
              supports=supports, ascendancy=rr.ASCENDANCY, choices=tuple(sorted(choices)),
              charges=ChargeMethod(rr.CHARGE_METHOD, rr.CHARGE_COUNT), **rr.SETS[which])
    build, dropped = rr.prune(scorer, replace(profile, enemy=bench.enemy()), kw, items)
    return scorer, build, replace(profile, enemy=bench.enemy())


def group(rows):
    out = defaultdict(lambda: [0, []])
    for r in rows:
        key = f"{r[1]}|{r[2]}"
        out[key][0] += 1
        out[key][1].append([r[0], str(r[3])] + ([str(r[4])] if len(r) > 4 else []))
    return {k: {"rows": n, "items": v[:40]} for k, (n, v) in sorted(out.items())}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--set", dest="which", choices=sorted(rr.SETS), default="set_a")
    ap.add_argument("--install", type=Path, default=imp.INSTALL)
    ap.add_argument("--tools", type=Path, default=Path(os.environ.get("LOCALAPPDATA", "")) / "pob2-chayula-audit" / "client-v1")
    args = ap.parse_args(argv)
    scorer, build, profile = build_reference(args.install, args.tools, args.which)
    score = scorer.score(build, profile)
    key = (build.skill, build.skill_level)
    req = HitRequest(0, build.skill, build.skill_level, "target", drain_during_action=scorer._drain.get(key, False), supports=tuple(build.supports),
                     enemy=profile.enemy, part=build.part, character=(build.class_name, build.level), nodes=tuple(build.nodes), items=tuple(build.items),
                     conditions=build.conditions, counts={**dict(build.counts), "per Power Charge": build.charges.charges}, rewards=build.rewards,
                     jewels=tuple(build.jewels), choices=tuple(build.choices), enemy_states=tuple(build.enemy_states), ascendancy=build.ascendancy,
                     charges=build.charges, distance=build.distance)
    res = scorer.replay.run(Actor(cs.MANA), [Target("target", 10 ** 12)], [req], 10_000_000)
    b = res.hits[0].breakdown
    fl = lambda x: float(x)  # noqa: E731
    out = {"status": score.status, "coverage": score.coverage, "damage_per_use": fl(score.damage), "average_hit": fl(score.average_hit),
           "charges": {k: (str(v) if not isinstance(v, (int, str, bool)) else v) for k, v in score.charges.items()},
           "ranges": [[t, fl(lo), fl(hi)] for t, lo, hi in b.ranges], "before": [[t, fl(v)] for t, v in b.before],
           "after": [[t, fl(v)] for t, v in b.after], "hit_pct": b.hit_pct, "base_crit_pct": fl(b.base_crit_pct), "crit_pct": fl(b.crit_pct),
           "crit_multiplier": fl(b.crit_multiplier), "conversion": [[n, str(v)] for n, v in b.conversion], "local": [[str(a), str(c)] for a, c in b.local], "weapon_avg": {t: (lo + hi) / 2 for t, (lo, hi) in dict(b.local)["ranges"]},
           "applied": group(b.applied), "unapplied": {k: v for k, v in group(b.unapplied).items()},
           "unapplied_reasons": sorted({str(r[-1]) for r in b.unapplied}), "enemy": bench.ENEMY, "set": args.which, "declared": {"conditions": sorted(build.conditions), "counts": dict(build.counts), "distance": str(build.distance), "enemy_states": [list(x) for x in build.enemy_states]}, "mapped_items": [i["slot"] for i in build.items]}
    args.out.write_text(json.dumps(out, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    print({k: out[k] for k in ("status", "coverage", "damage_per_use", "average_hit", "crit_pct", "crit_multiplier", "hit_pct")})


if __name__ == "__main__":
    main()
