"""Bounded development search and independent locked replay."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import asdict, is_dataclass, replace
from fractions import Fraction
from itertools import islice
from pathlib import Path
from time import perf_counter

from ..domain.identity import canonical_json, content_hash
from . import scenarios as S, encounter as E, repair as P, rotations as R, frontier as F
from .branches import Branch, branches, size
from .completion import complete
from .encounter_stats import observation

KINDS = ("route", "stationary_boss", "moving_boss")
VERSION = "chayula.search/1"


def plain(x):
    if is_dataclass(x):
        return plain(asdict(x))
    if isinstance(x, Fraction):
        return str(x)
    if isinstance(x, dict):
        return {k: plain(v) for k, v in x.items()}
    if isinstance(x, (tuple, list)):
        return [plain(i) for i in x]
    return x


def domain(data):
    p = data["problem"]
    return P.Problem(**{**p, "trees": tuple(P.Tree(**x) for x in p["trees"]),
                         "items": tuple(P.Item(**x) for x in p["items"]),
                         "loadouts": tuple(P.Loadout(**x) for x in p["loadouts"]),
                         "weaponsets": tuple(P.WeaponSet(**x) for x in p["weaponsets"])})


def project(data, problem, branch):
    """Apply synthetic additive rolls to an explicit kit. No mechanics inferred."""
    tree = next(t for t in problem.trees if t.id == branch.tree)
    eq = tuple(i for i in problem.items if i.id in branch.items)
    stats = P._tot(problem, tree, eq)
    for k,v in data["links"][branch.links].items():
        stats[k] = stats.get(k, 0) + v
    raw = data["kit"]
    specs = []
    for spec in raw["specs"]:
        values = dict(spec)
        for k in ("damage", "per_stack", "lock", "reach", "step", "cost"):
            values[k] = values.get(k, 0) + stats.get(spec["name"]+"."+k, 0)
        specs.append(R.Spec(**values))
    pol = dict(data["policies"][branch.policy])
    auto = pol.pop("auto_curse", False)
    policy = R.Policy(pol["pop_at"], tuple(pol["prepare"]))
    kit = R.Kit(**{**raw, "specs":tuple(specs), "auto_curse":auto})
    params = dict(data["rules"])
    for k in ("mitigation", "regen", "life"):
        if k in stats:
            params[k] = params.get(k, 0) + stats[k]
    return E.Build(kit, policy, **params)


def development():
    return tuple(S.load(S.DEV_DIR / (k+"_dev.json")) for k in KINDS)


def score(identity, spend, build, scenarios):
    runs, scores = [], {}
    for order in E.C.ORDERS:
        obs = []
        for seed in S.DEV_SEEDS:
            group = [E.develop(build, sc, seed, order) for sc in scenarios]
            runs.extend(group)
            obs.append(observation(*group))
        scores[order] = F.aggregate(F.Candidate(identity, spend, tuple(obs)), S.DEV_SEEDS)
    return scores, E.lock(build, runs)


def replay(locked, bundle):
    """Custodian entry point. No domain, generator or development call."""
    if not isinstance(locked, E.Locked):
        raise TypeError("expected locked policy")
    if any(len(v.get("seeds", ())) != 1 for v in bundle.values()):
        raise ValueError("one sealed seed required")
    if set(bundle) != set(KINDS) or len({tuple(v["seeds"]) for v in bundle.values()}) != 1:
        raise ValueError("incomplete or mixed validation")
    if any(v.get("kind") != k or v.get("split") != "sealed" for k,v in bundle.items()):
        raise ValueError("wrong validation scenario")
    return tuple(locked.replay(bundle[k], bundle[k]["seeds"][0], o)
                 for o in E.C.ORDERS for k in KINDS)


def search(data, budget, seed, *, cache=None, repair_limit=500, telemetry=None, locks=None, charge=None):
    if any(type(n) is not int or n < 0 for n in (budget, seed, repair_limit)):
        raise ValueError("invalid limits or seed")
    start = perf_counter()
    if not isinstance(data.get("patch"), str) or not data["patch"].strip():
        raise ValueError("patch identity required")
    problem = domain(data)
    policies = sorted(data["policies"])
    if not policies or not problem.trees or not problem.loadouts or not problem.weaponsets:
        raise ValueError("missing search dimension")
    if any(x.id not in data["links"] for x in problem.loadouts):
        raise ValueError("unmapped loadout")
    scenarios = development()
    context = content_hash([VERSION, data, scenarios])
    imp = data.get("imported")
    imported = Branch(**{**imp, "items":tuple(imp["items"])}) if imp else None
    stream = branches(problem, policies, seed, imported, data.get("anchors", ()), charge)
    total = size(problem, policies)
    rows, trace, best = [], [], {}
    counts, trees, links = Counter(), set(), set()
    hits = repairs = timelines = executed = 0
    scoring = content_hash([VERSION, data["patch"], data["rules"], scenarios,
                            S.DEV_SEEDS, E.C.ORDERS, plain(problem.base), plain(problem.stock), plain(problem.cap)])
    if not set(data.get("anchors", ())) <= {i.id for i in problem.items}:
        raise ValueError("unknown anchor")
    for origin, branch in islice(stream, min(total, budget)):
        identity = content_hash(plain(branch))
        trees.add(branch.tree)
        links.add(branch.links)
        result, reason, n = complete(problem, branch, repair_limit)
        repairs += n
        counts[reason] += 1
        entry = dict(origin=origin, id=identity, branch=plain(branch), reason=reason, attempts=n)
        trace.append(entry)
        if result is None:
            continue
        build = project(data, problem, branch)
        selected = [next(x for x in group if x.id == k) for group,k in (
            (problem.trees, branch.tree), (problem.loadouts, branch.links),
            (problem.weaponsets, branch.weapon))]
        selected.extend(i for i in problem.items if i.id in branch.items)
        key = content_hash([scoring, identity, plain(selected), build.digest])
        if cache is not None and key in cache:
            scores, locked = cache[key]
            hits += 1
        else:
            scores, locked = score(identity, result.cost, build, scenarios)
            executed += len(locked.development)
            if cache is not None:
                cache[key] = scores, locked
        if locks is not None:
            locks[identity] = locked
        timelines += len(locked.development)
        for order, a in scores.items():
            if a.survival == a.route_success == 1 and a.stat_dps and a.clear_med:
                line = best.setdefault(order, {})
                for name, val in (("fastest", a.clear_med), ("highest", -a.stat_dps)):
                    line[name] = min(line.get(name, (val, identity)), (val, identity))
        entry["best"] = {o:{k:(str(abs(v)),i) for k,(v,i) in pairs.items()}
                         for o,pairs in best.items()}
        rows.append(dict(id=identity, completion=plain(result), policy=build.digest,
                         scores=plain(scores), cache_key=key))
    if telemetry is not None:
        elapsed = perf_counter()-start
        telemetry.update(seconds=elapsed, expansions_per_second=len(trace)/max(elapsed, 1e-9),
                         hits=hits, executed_timelines=executed)
    status = ("budget" if len(trace)<total or counts["budget"] else
              "exhausted" if rows else "infeasible")
    return plain(dict(version=VERSION, context=context, seed=seed, budget=budget,
                      repair_limit=repair_limit, diagnostic_only=True, status=status,
                      total=total, expansions=len(trace), topologies=len(trees),
                      link_sets=len(links), repairs=repairs, timeline_runs=timelines,
                      reasons=dict(counts), trace=trace, candidates=rows))


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("domain", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("--budget", type=int, required=True)
    cli.add_argument("--seed", type=int, required=True)
    args = cli.parse_args(argv)
    metrics = {}
    data = json.loads(args.domain.read_text(encoding="utf-8"))
    archive = search(data, args.budget, args.seed, telemetry=metrics)
    with args.archive.open("xb") as out:
        out.write(canonical_json(archive))
    print(json.dumps(dict(metrics, sha256=content_hash(archive), status=archive["status"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
