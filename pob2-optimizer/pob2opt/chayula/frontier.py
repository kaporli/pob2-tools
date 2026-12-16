"""Chayula comparison frontier (protocol v1). Exact Fractions, no solver."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from fractions import Fraction
from typing import Optional

PROTOCOL = "chayula-compare-v1"
DIRECTIONS_VERSION = 1
# (attribute, +1 higher is better / -1 lower is better). Mobile DPS is reported
# separately and never blended into stationary DPS. No life floor axis.
AXES = (("route_success", 1), ("survival", 1), ("stat_dps", 1),
        ("clear_med", -1), ("clear_p90", -1), ("setup", -1), ("spend", -1))
DEFAULT_ORDER = ("clear_med", "clear_p90", "spend", "id")
ALT_ORDERS = (DEFAULT_ORDER,
              ("clear_p90", "clear_med", "spend", "id"),
              ("spend", "clear_med", "clear_p90", "id"),
              ("-stat_dps", "clear_med", "clear_p90", "spend", "id"))


def dec(x):
    """Exact decimal parse from original text; None stays None."""
    if x is None or isinstance(x, Fraction):
        return x
    if isinstance(x, bool):
        raise TypeError("bool is not a number")
    return Fraction(str(x))


@dataclass(frozen=True)
class Settings:
    tolerance: Fraction = Fraction(1, 10)   # editable; 0 <= tol <= 1, inclusive
    p90: Fraction = Fraction(9, 10)         # nearest-rank percentile
    cap: Fraction = Fraction(5)
    digits: int = 2                         # display only, half-even

    def __post_init__(self):
        object.__setattr__(self, "tolerance", dec(self.tolerance))
        object.__setattr__(self, "p90", dec(self.p90))
        object.__setattr__(self, "cap", dec(self.cap))
        if self.cap < 0:
            raise ValueError("negative spend cap")
        if not 0 <= self.tolerance <= 1 or not 0 < self.p90 <= 1:
            raise ValueError("tolerance in [0,1], p90 in (0,1]")

    @classmethod
    def from_protocol(cls, text, case):
        data = json.loads(text, parse_float=Fraction)
        if data["protocol_id"] != PROTOCOL:
            raise ValueError("incompatible protocol")
        return cls(tolerance=data["ranking"]["balanced"]["dps_window_fraction"],
                   cap=data["parents"][case]["spend_cap_exalted"])

    @classmethod
    def from_json(cls, text):
        d = json.loads(text, parse_float=Fraction)
        return cls(**{k: d[k] for k in ("tolerance", "p90", "digits", "cap") if k in d})


@dataclass(frozen=True)
class Obs:
    """One result for one scenario seed. stat_ok/mob_ok: survived the boss
    window or killed earlier."""
    seed: int
    legal: bool = True
    supported: bool = True
    ok: bool = True                 # False: run failed, metrics are diagnostic
    route_survived: bool = False
    route_done: bool = False
    stat_ok: bool = False
    mob_ok: bool = False
    stat_dps: Optional[Fraction] = None
    mob_dps: Optional[Fraction] = None
    clear: Optional[Fraction] = None
    setup: Optional[Fraction] = None

    def __post_init__(self):
        if type(self.seed) is not int:
            raise ValueError("seed must be an integer")
        for key in ("legal", "supported", "ok", "route_survived", "route_done", "stat_ok", "mob_ok"):
            if type(getattr(self, key)) is not bool:
                raise ValueError(f"{key} must be a boolean")
        for f in ("stat_dps", "mob_dps", "clear", "setup"):
            value = dec(getattr(self, f))
            if value is not None and value < 0:
                raise ValueError(f"negative {f}")
            object.__setattr__(self, f, value)


@dataclass(frozen=True)
class Candidate:
    id: str
    spend: Optional[Fraction]
    obs: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, "spend", dec(self.spend))
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("missing canonical ID")
        if self.spend is not None and self.spend < 0:
            raise ValueError("negative spend")
        object.__setattr__(self, "obs", tuple(self.obs))


@dataclass(frozen=True)
class Agg:
    id: str
    legal: bool
    supported: bool
    within_budget: bool
    scored: bool
    complete: bool
    route_success: Fraction
    survival: Fraction
    stat_dps: Optional[Fraction]
    mob_dps: Optional[Fraction]
    clear_med: Optional[Fraction]
    clear_p90: Optional[Fraction]
    setup: Optional[Fraction]
    spend: Optional[Fraction]
    reasons: tuple = ()

    @property
    def eligible(self):
        return self.in_pool and self.complete and None not in (
            self.stat_dps, self.mob_dps, self.setup, self.clear_med, self.clear_p90, self.spend)

    @property
    def in_pool(self):
        return self.legal and self.supported and self.scored and self.within_budget


def _med(v):
    if not v or None in v:
        return None
    s, n = sorted(v), len(v)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def _rank(v, p):
    if not v or None in v:
        return None
    s = sorted(v)
    return s[-(-p.numerator * len(s) // p.denominator) - 1]


def aggregate(c, seeds, st=Settings()):
    seeds = tuple(seeds)
    if any(type(x) is not int for x in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError("invalid or duplicate required seed")
    seeds = sorted(seeds)
    if not seeds:
        raise ValueError("required seeds missing")
    by = {}
    for o in c.obs:
        if o.seed not in seeds:
            raise ValueError("unexpected seed")
        if o.seed in by:
            raise ValueError(f"{c.id}: duplicate seed {o.seed}")
        by[o.seed] = o
    rs = [by.get(s) for s in seeds]
    n, why = len(seeds), []
    for s, o in zip(seeds, rs):
        if o is None:
            why.append(f"missing_seed:{s}")
            continue
        for bad, tag in ((not o.legal, "illegal"), (not o.supported, "unsupported"),
                         (not o.ok, "failed_run")):
            if bad:
                why.append(f"{tag}:{s}")
        if o.ok:
            for bad, tag in ((not o.route_survived, "route_died"),
                             (not o.route_done, "route_incomplete"),
                             (not o.stat_ok, "stationary_boss_failed"),
                             (not o.mob_ok, "mobile_boss_failed")):
                if bad:
                    why.append(f"{tag}:{s}")
    over = c.spend is not None and c.spend > st.cap
    if over:
        why.append("over_budget")
    live = [o if o and o.ok else None for o in rs]
    clr = [o.clear if o and o.route_done and o.route_survived else None for o in live]
    stat = _med([o.stat_dps if o else None for o in live])
    a = dict(
        id=c.id,
        within_budget=c.spend is not None and not over,
        legal=all(o.legal for o in rs if o),
        supported=all(o.supported for o in rs if o),
        scored=any(live),
        complete=all(o and o.legal and o.supported and o.route_survived and o.route_done
                     and o.stat_ok and o.mob_ok for o in live),
        route_success=Fraction(sum(bool(o and o.route_survived and o.route_done)
                                   for o in live), n),
        survival=Fraction(sum(bool(o and o.route_survived and o.stat_ok and o.mob_ok)
                              for o in live), n),
        stat_dps=stat,
        mob_dps=_med([o.mob_dps if o else None for o in live]),
        clear_med=_med(clr), clear_p90=_rank(clr, st.p90),
        setup=_med([o.setup if o else None for o in live]),
        spend=c.spend)
    for k in ("stat_dps", "mob_dps", "clear_med", "clear_p90", "spend", "setup"):
        if a[k] is None:
            why.append(f"missing_metric:{k}")
    return Agg(reasons=tuple(why), **a)


def _cmp(a, b, attr, sign):
    x, y = getattr(a, attr), getattr(b, attr)
    if x is None or y is None:           # missing is worst, never zero
        return (y is None) - (x is None)
    return sign * ((x > y) - (x < y))


def dominates(a, b):
    cs = [_cmp(a, b, k, s) for k, s in AXES]
    return min(cs) >= 0 and max(cs) > 0


def frontier(aggs):
    """Incremental archive; equal vectors tie and both stay."""
    arc = []
    for a in aggs:
        if any(dominates(b, a) for b in arc):
            continue
        arc = [b for b in arc if not dominates(a, b)] + [a]
    return tuple(sorted(a.id for a in arc))


def _k(a, f):
    v = getattr(a, f.lstrip("-"))
    return -v if f[0] == "-" else v


def balanced(aggs, tol=Fraction(1, 10), order=DEFAULT_ORDER):
    """Fastest median within (1 - tol) of best eligible stationary DPS."""
    tol = Settings(tolerance=tol).tolerance
    el = [a for a in aggs if a.eligible]
    if not el:
        return None
    cut = (1 - tol) * max(a.stat_dps for a in el)
    return min((a for a in el if a.stat_dps >= cut),
               key=lambda a: tuple(_k(a, f) for f in order)).id


def conditional_picks(aggs, st=Settings(), orders=ALT_ORDERS):
    """Tie rule sensitivity at fixed tolerance; empty when every plausible rule agrees."""
    out = {}
    for o in orders:
        out[">".join(o)] = balanced(aggs, st.tolerance, o)
    return out if len(set(out.values())) > 1 else {}


def deltas(a, ref):
    """Per-axis (absolute, relative) of a minus ref; None where undefined."""
    d = {}
    for k, _ in AXES:
        x, y = getattr(a, k), getattr(ref, k)
        d[k] = None if x is None or y is None else (
            x - y, (x - y) / abs(y) if y else None)
    return d


def _leaders(pool, attr, best):
    vs = [a for a in pool if getattr(a, attr) is not None]
    if not vs:
        return ()
    t = best(getattr(a, attr) for a in vs)
    return tuple(sorted(a.id for a in vs if getattr(a, attr) == t))


@dataclass(frozen=True)
class Report:
    protocol: str
    frontier: tuple
    balanced: Optional[str]
    leaders: dict            # unrestricted, fragile included
    conditional: dict
    tolerance_picks: dict
    deltas: dict             # frontier id -> axis deltas vs balanced (else DPS leader)
    mobile: dict             # reported separately
    diagnostics: dict        # in-pool candidates with failures or missing metrics
    excluded: dict           # illegal, unsupported or unscored
    aggs: tuple = field(repr=False, default=())


def compare(cands, seeds, st=Settings(), orders=ALT_ORDERS):
    seeds = tuple(seeds)
    aggs = [aggregate(c, seeds, st) for c in cands]
    if len({a.id for a in aggs}) != len(aggs):
        raise ValueError("duplicate candidate id")
    # Missing measurements are diagnostic. An observed route failure
    # still has a valid boss record, but no complete clear time.
    pool = [a for a in aggs if a.in_pool and None not in (
        a.spend, a.setup, a.stat_dps)
        and (a.route_success < 1 or a.clear_med is not None)]
    front = frontier(pool)
    pick = balanced(pool, st.tolerance)
    lead = {"stat_dps": _leaders(pool, "stat_dps", max),
            "clear": _leaders(pool, "clear_med", min)}
    ref = pick or (lead["stat_dps"] or (None,))[0]
    by = {a.id: a for a in aggs}
    return Report(
        PROTOCOL, front, pick, lead, conditional_picks(pool, st, orders),
        {tol: balanced(pool, tol) for tol in sorted({Fraction(0), st.tolerance})},
        {i: deltas(by[i], by[ref]) for i in front if ref and i != ref},
        {a.id: a.mob_dps for a in pool},
        {a.id: a.reasons for a in aggs if a.reasons},
        {a.id: a.reasons for a in aggs if not a.in_pool},
        tuple(aggs))


def show(x, digits=2):
    """Half-even display rounding only."""
    if x is None:
        return "n/a"
    with localcontext() as c:
        c.prec = 80
        return str((Decimal(x.numerator) / Decimal(x.denominator)).quantize(
            Decimal(1).scaleb(-digits), ROUND_HALF_EVEN))

def order_sensitivity(alternatives, seeds, st=Settings()):
    """Re-rank the same candidate IDs under alternate mechanic event orders."""
    required = tuple(seeds)
    ids = None
    picks = {}
    for label, candidates in alternatives.items():
        report = compare(candidates, required, st)
        current = {a.id for a in report.aggs}
        if ids is not None and current != ids:
            raise ValueError("candidate IDs differ between event orders")
        ids = current
        picks[label] = report.balanced
    return picks if len(set(picks.values())) > 1 else {}
