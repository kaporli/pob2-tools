"""Rank combat candidates across scenarios.

Assumptions:
- rows must be non-empty. Each row needs a non-empty str candidate and scenario,
  finite real damage >= 0, finite real survival_ms >= 0, and clear_ms either None
  (failed clear) or a finite real > 0. bool is rejected as a number.
- The matrix must be complete: every candidate has exactly one row per scenario,
  and (candidate, scenario) pairs are unique. Anything else raises ValueError.
- Per scenario, each metric scores value / best (clear_ms: best / value, with a
  failed clear scoring 0). A scenario score is the plain mean of its applicable
  metrics. A metric is skipped when it carries no signal: all clears failed, all
  damage zero, or all survival zero.
- A scenario with no applicable metric is ignored. If every scenario is ignored,
  worst and mean are 0.0.
- worst is the minimum scenario score, mean the average. Sort is worst desc,
  mean desc, candidate asc.
- pareto is True when no other candidate is at least as good on every raw metric
  of every scenario (damage, survival_ms higher, clear_ms lower, failure worst)
  and strictly better on one. Identical vectors do not dominate each other.
- Efficiency: lexicographic descending sort means a dominator always comes
  before the dominated, so each candidate is compared only with the frontier.
"""
import math


def _num(x, name, low_open=False):
    ok = isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
    if not ok or x < 0 or (low_open and x == 0):
        raise ValueError(f"invalid {name}: {x!r}")
    return float(x)


def _validate(rows):
    if not isinstance(rows, (list, tuple)) or not rows:
        raise ValueError("rows must be a non-empty list")
    data, scenarios = {}, set()
    for r in rows:
        if not isinstance(r, dict):
            raise ValueError("each row must be a dict")
        try:
            c, s = r["candidate"], r["scenario"]
            d, sv, cl = r["damage"], r["survival_ms"], r["clear_ms"]
        except KeyError as e:
            raise ValueError(f"missing key {e}") from None
        if not (isinstance(c, str) and c and isinstance(s, str) and s):
            raise ValueError("candidate and scenario must be non-empty str")
        if (c, s) in data:
            raise ValueError(f"duplicate row: {c!r}, {s!r}")
        cl = None if cl is None else _num(cl, "clear_ms", True)
        data[(c, s)] = (_num(d, "damage"), _num(sv, "survival_ms"), cl)
        scenarios.add(s)
    cands = sorted({c for c, _ in data})
    scenarios = sorted(scenarios)
    if len(data) != len(cands) * len(scenarios):
        raise ValueError("matrix is not complete")
    return data, cands, scenarios


def _pareto(vecs):
    order = sorted(vecs, key=vecs.get, reverse=True)
    front, result = [], {}
    for c in order:
        v = vecs[c]
        dominated = any(all(a >= b for a, b in zip(f, v)) and f != v for f in front)
        result[c] = not dominated
        if not dominated:
            front.append(v)
    return result


def rank(rows):
    data, cands, scenarios = _validate(rows)
    scores = {c: [] for c in cands}
    vecs = {c: [] for c in cands}
    for s in scenarios:
        col = [data[c, s] for c in cands]
        best_d = max(x[0] for x in col)
        best_s = max(x[1] for x in col)
        clears = [x[2] for x in col if x[2] is not None]
        best_c = min(clears) if clears else None
        worst_c = math.inf
        for c, (d, sv, cl) in zip(cands, col):
            parts = []
            if best_d > 0:
                parts.append(d / best_d)
            if best_s > 0:
                parts.append(sv / best_s)
            if best_c is not None:
                parts.append(0.0 if cl is None else best_c / cl)
            if parts:
                scores[c].append(sum(parts) / len(parts))
            vecs[c] += [d, sv, -(worst_c if cl is None else cl)]
    front = _pareto({c: tuple(v) for c, v in vecs.items()})
    out = []
    for c in cands:
        sc = scores[c]
        out.append({
            "candidate": c,
            "worst": min(sc) if sc else 0.0,
            "mean": sum(sc) / len(sc) if sc else 0.0,
            "pareto": front[c],
        })
    out.sort(key=lambda r: (-r["worst"], -r["mean"], r["candidate"]))
    return out
