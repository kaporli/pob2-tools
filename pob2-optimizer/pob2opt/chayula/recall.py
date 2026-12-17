"""CH-00 public finite-domain audit. One cold run per method, seed and case."""
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from types import SimpleNamespace

from . import scenarios as S, encounter as E, frontier as F
from . import recall_metrics as M, recall_oracle as oracle, search

FILE = Path(__file__).resolve().parents[3] / "benchmarks/chayula/recall.json"
DIGEST = "f54f30f4b3ff27691b358d9be5a083a84c9cbfc55d4bc8ded80f88f0cd416f38"


def domains():
    raw = FILE.read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("domain drift")
    return json.loads(raw)


def reference(data, case):
    scenes = [S.load(S.DEV_DIR / (k+"_dev.json")) for k in ("stationary_boss", "route")]
    results = {order:{} for order in E.C.ORDERS}
    for key, (build, spend) in oracle.enumerate(data, case).items():
        for order, rows in results.items():
            boss, route = [[E.develop(build, sc, seed, order)
                            for seed in S.DEV_SEEDS] for sc in scenes]
            if any(not r.clear_ms for r in route + boss):
                raise ValueError("failed reference")
            rows[key] = (median(r.dps for r in boss),
                         median(Fraction(r.elapsed, 1000) for r in route), spend)
    return results


def project(archive, order):
    rows = {}
    for c in archive["candidates"]:
        a = c["scores"][order]
        if (c["id"] in rows or not a["legal"] or not a["scored"]
                or not a["within_budget"] or a["survival"] != "1" or a["route_success"] != "1"):
            raise ValueError("duplicate or failed observation")
        rows[c["id"]] = tuple(Fraction(a[k]) for k in ("stat_dps", "clear_med", "spend"))
    return rows


def trial(data, seed, expected, exact):
    start = perf_counter()
    attempts = 0

    def charge():
        nonlocal attempts
        if attempts >= 10000 or perf_counter()-start >= 60:
            raise TimeoutError("trial exceeded preregistered budget")
        attempts += 1

    arc = search.search(data, 10000, seed, cache={}, charge=charge)
    results = {}
    for order, ref in expected.items():
        obs = project(arc, order)
        check = M.compare(ref, obs, exact)
        # Compare on the preregistered three axes, holding other axes constant.
        front = F.frontier(SimpleNamespace(id=i, stat_dps=d, clear_med=t, spend=p,
                           setup=0, clear_p90=0, survival=1, route_success=1)
                           for i,(d,t,p) in obs.items())
        if set(front) != M._front(obs) or exact and arc["status"] != "exhausted":
            check["passed"] = False
        results[order] = check
    elapsed = perf_counter()-start
    return dict(seed=seed, exact=exact, proposals=attempts, unique=arc["expansions"],
                seconds=elapsed, results=results, status=arc["status"],
                passed=elapsed <= 60 and all(r["passed"] for r in results.values()))


def measure():
    report = {}
    for case,data in domains().items():
        start = perf_counter()
        ref = reference(data, case)
        elapsed = perf_counter()-start
        rows = [trial(data, 11, ref, True)]
        rows.extend(trial(data, seed, ref, False) for seed in S.DEV_SEEDS)
        report[case] = dict(reference_seconds=elapsed, trials=rows)
        if case == "gear":
            control = {}
            for order, scores in ref.items():
                dropped = {i:v for i,v in scores.items() if not v[2]}
                control[order] = M.compare(scores, dropped)
                if control[order]["passed"]:
                    raise ValueError("omission went undetected")
            report[case]["omission"] = control
    return report


if __name__ == "__main__":
    print(json.dumps(measure(), sort_keys=True, indent=2))
