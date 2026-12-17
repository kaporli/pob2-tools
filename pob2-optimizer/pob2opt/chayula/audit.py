"""Synthetic blind-audit preflight and comparison. Fails closed and holds no expected winners."""
from __future__ import annotations
import hashlib
import json
from . import scenarios, inputs, rules
from dataclasses import dataclass
from fractions import Fraction
from typing import Sequence

PASS, FAIL, INCONCLUSIVE = "pass", "fail", "inconclusive"
REQUIRED = ("case", "patch", "input", "market", "rules", "scenarios", "toggles", "baseline", "protocol", "comparator")
TIME_MAX, DPS_MIN, QUALIFY, N_SEEDS = Fraction(99, 100), Fraction(9, 10), Fraction(9, 10), 10
B, I, N = (bool,), (int,), (int, Fraction)

def _refuse(name):
    raise ValueError(f"non-finite {name}")

def loads(blob: bytes):
    """Parse JSON with decimals kept exact from their original text."""
    def pairs(xs):
        if len(dict(xs)) != len(xs):
            raise ValueError("duplicate key")
        return dict(xs)

    def number(x):
        if len(x) > 100 or "e" in x.lower() and abs(int(x.lower().split("e")[1])) > 100:
            raise ValueError("number out of bounds")
        return Fraction(x)

    return json.loads(blob.decode("utf-8"), object_pairs_hook=pairs,
                      parse_float=number, parse_constant=_refuse)

def _t(v, kinds):
    if type(v) not in kinds or (type(v) is not bool and v < 0):
        raise ValueError(f"bad value {v!r}")
    return v

@dataclass(frozen=True)
class Run:
    seed: int
    legal: bool
    supported: bool
    done: int
    total: int
    died: bool
    boss_ok: bool  # survived both boss windows or killed earlier
    dps: Fraction
    time: Fraction
    mobile: Fraction
    setup: Fraction

    def __post_init__(self):
        _t(self.seed, I)
        for v in (self.legal, self.supported, self.died, self.boss_ok):
            _t(v, B)
        if _t(self.total, I) != 10 or _t(self.done, I) > 10:
            raise ValueError("expected ten packs")
        for k in ("time", "dps", "mobile", "setup"):
            object.__setattr__(self, k, Fraction(_t(getattr(self, k), N)))
        if self.done == self.total and not self.time:
            raise ValueError("zero completion time")

    @property
    def clean(self) -> bool:
        return self.legal and self.supported and self.done == self.total and not self.died and self.boss_ok

@dataclass(frozen=True)
class Side:
    id: str
    spend: Fraction
    runs: tuple[Run, ...]

    def __post_init__(self):
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("missing identity")
        _t(self.spend, N)
        object.__setattr__(self, "runs", tuple(self.runs))

@dataclass(frozen=True)
class Verdict:
    status: str
    reasons: tuple[str, ...] = ()
    facts: tuple[tuple[str, object, object], ...] = ()  # (metric, chosen, comparator)
    missed: tuple[str, ...] = ()

def median(xs):
    s = sorted(xs)
    n = len(s)
    return s[n//2] if n % 2 else Fraction(s[n//2-1] + s[n//2], 2)


def p90(xs):
    s = sorted(xs)
    return s[-(-9 * len(s) // 10) - 1]


def gaps(facts, register, *, case, signed=False, market=False):
    """Report missing evidence categories only. Never release generation inputs."""
    if case not in ("A", "B"):
        raise ValueError("unknown case")
    required = inputs.FACT_KEYS - {"prices", "owned_options"}
    if case == "B":
        required = required | {"owned_options"}
    missing = {k for k in required if not facts.get(k)}
    if not signed:
        missing.add("approved input")
    if case == "B" and not market:
        missing.add("frozen market")
    for name in rules.RULE_NAMES:
        if not register.is_supported(name):
            missing.add("rule:" + name)
    return sorted(missing)


def _facts(s):
    r = s.runs
    times = [x.time for x in r if x.done == x.total and not x.died]
    return {"success": Fraction(len(times), len(r)), "deaths": sum(x.died for x in r),
            "boss": Fraction(sum(x.boss_ok for x in r), len(r)),
            "dps": median([x.dps for x in r]), "mobile": median([x.mobile for x in r]),
            "setup": median([x.setup for x in r]),
            "time": median(times) if times else None, "p90": p90(times) if times else None}


def preflight(manifest: dict, blobs: dict[str, bytes], ids: Sequence[int], nonce: str, repair: bool) -> Verdict:
    """Hash every frozen input and the sealed seed list. Mismatch fails, absence is inconclusive."""
    need = REQUIRED + (("repair",) if repair else ())
    if (not isinstance(manifest, dict) or not isinstance(blobs, dict)
            or not isinstance(ids, (tuple,list)) or not isinstance(nonce,str)
            or any(type(k) is not str or type(v) is not bytes for k,v in blobs.items())):
        return Verdict(FAIL, ("invalid frozen input",))
    pins = manifest.get("sha256")
    if "case" in blobs and blobs["case"] != str(manifest.get("case")).encode():
        return Verdict(FAIL, ("case mismatch",))
    if not isinstance(pins, dict) or any(type(k) is not str for k in pins):
        return Verdict(FAIL, ("manifest has no sha256 map",))
    bad = [f"unlisted evidence {k}" for k in set(blobs) | set(pins) if k not in need]
    bad += [f"hash mismatch {k}" for k in need
            if k in pins and k in blobs and hashlib.sha256(blobs[k]).hexdigest() != pins[k]]
    if (not nonce or any(type(i) is not int or i <= 0 or i in scenarios.DEV_SEEDS for i in ids)
            or any(not v for v in blobs.values())):
        bad.append("invalid blind inputs")
    if bad:
        return Verdict(FAIL, tuple(sorted(bad)))
    sealed = scenarios._commit(nonce, "seeds", sorted(ids))
    if len(ids) != N_SEEDS or len(set(ids)) != N_SEEDS or sealed != manifest.get("sealed"):
        bad.append("sealed seed list fails count or hash")
    if bad:
        return Verdict(FAIL, tuple(sorted(bad)))
    gone = [f"missing {k}" for k in need if k not in pins or k not in blobs]
    return Verdict(INCONCLUSIVE, tuple(gone)) if gone else Verdict(PASS)

def compare(manifest, blobs, ids, nonce, chosen: Side, imported: Side | None = None,
          repair: Side | None = None, challengers: Sequence[Side] = ()) -> Verdict:
    """One synthetic comparison only. Never releases or approves a real run."""
    pre = preflight(manifest, blobs, ids, nonce, repair is not None)
    if pre.status != PASS:
        return pre
    sides = (chosen, imported, repair, *challengers)
    if not isinstance(chosen, Side) or any(not isinstance(s, Side) for s in sides if s is not None):
        return Verdict(FAIL, ("invalid side",))
    if any(len(s.runs) != N_SEEDS or {r.seed for r in s.runs} != set(ids) for s in sides if s is not None):
        return Verdict(FAIL, ("seed set mismatch",))
    if imported is None:
        return Verdict(INCONCLUSIVE, ("comparator missing",))
    if manifest.get("case") not in ("A","B"):
        return Verdict(FAIL, ("invalid case",))
    cap = 0 if manifest["case"] == "A" else 5
    if any(s.spend > cap for s in sides if s is not None):
        return Verdict(FAIL, ("budget exceeded",))
    if blobs["comparator"] != imported.id.encode():
        return Verdict(FAIL, ("wrong comparator",))
    if repair is not None and blobs["repair"] != repair.id.encode():
        return Verdict(FAIL, ("unregistered repair",))
    base = imported
    if not all(r.legal for r in imported.runs):
        base = repair
        if base is None or not all(r.legal and r.supported for r in base.runs):
            return Verdict(INCONCLUSIVE, ("illegal import without legal repair",))
    if not all(r.supported for r in base.runs):
        return Verdict(INCONCLUSIVE, ("unverified comparator",))
    c, b, why = _facts(chosen), _facts(base), []
    if not all(r.clean for r in chosen.runs):
        why.append("chosen not legal, supported, complete, alive and boss-safe on every seed")
    if c["time"] is not None and b["success"] == 1 and c["time"] > TIME_MAX * b["time"]:
        why.append("median time above 99% of comparator")  # skipped when comparator fails a route
    if c["dps"] < DPS_MIN * b["dps"]:
        why.append("DPS below 90% of comparator")
    key = lambda s: (median([x.time for x in s.runs]), p90([x.time for x in s.runs]), s.spend, s.id)
    dps = lambda s: median([x.dps for x in s.runs])
    pool = [s for s in (chosen, *challengers) if all(x.clean for x in s.runs)]
    top = max(map(dps, pool), default=0)
    missed = tuple(sorted(s.id for s in pool if s is not chosen and dps(s) >= QUALIFY * top
                          and (dps(chosen) < QUALIFY * top or key(s) < key(chosen))))
    return Verdict(FAIL if why else PASS, tuple(why), tuple((k, c[k], b[k]) for k in c), missed)


def check_budgets(records):
    """Actual elapsed milliseconds. Reject overruns, never clamp times."""
    try:
        return _receipts(records)
    except (TypeError, KeyError, ValueError):
        return Verdict(FAIL, ("malformed development receipt",))


def _receipts(records):
    """Check declared single-worker, cold-cache CH-00 development receipts."""
    methods = ("imported", "greedy", "hand_built", "search")
    phases = {"tuning": (10000, 60000), "comparison": (100000, 1800000)}
    needed = {(case, method, seed, phase) for case in ("A","B") for method in methods
              for seed in scenarios.DEV_SEEDS for phase in phases}
    hardware = set()
    for r in records:
        key = (r["case"], r["method"], r["seed"], r["phase"])
        if type(r["seed"]) is not int or key not in needed:
            return Verdict(FAIL, ("duplicate or unknown budget",))
        needed.remove(key)
        caps = phases[r["phase"]]
        hardware.add(r["machine"])
        if (not isinstance(r["archive"], str) or type(r["machine"]) is not str
                or type(r["expansion_limit"]) is not int or type(r["ms_limit"]) is not int
                or not r["machine"] or len(hardware) != 1 or r["cold"] is not True
                or type(r["workers"]) is not int or r["workers"] != 1
                or (r["expansion_limit"],r["ms_limit"]) != caps
                or not 0 < _t(r["expansions"], I) <= caps[0]
                or not 0 < _t(r["ms"], I) <= caps[1]
                or r["stop"] not in ("exhausted", "time", "expansions")
                or r["stop"] == "expansions" and r["expansions"] != caps[0]
                or r["stop"] == "time" and r["ms"] != caps[1]
                or len(r["archive"]) != 64 or any(c not in "0123456789abcdef" for c in r["archive"])):
            return Verdict(FAIL, ("unequal or invalid budget",))
    return Verdict(INCONCLUSIVE, ("missing development receipts",)) if needed else Verdict(PASS)


def audit(manifest, blobs, ids, nonce, chosen, imported, repair=None, challengers=(),
          *, receipts=None, archives=None, receipt_hash=None):
    """Check synthetic receipts against independent archive bytes before comparing."""
    from ..domain.identity import content_hash
    pre = preflight(manifest, blobs, ids, nonce, repair is not None)
    if pre.status != PASS:
        return pre
    if receipts is None or archives is None or receipt_hash is None:
        return Verdict(INCONCLUSIVE, ("missing development receipts",))
    budget = check_budgets(receipts)
    if budget.status != PASS:
        return budget
    if imported is None:
        return Verdict(INCONCLUSIVE, ("comparator missing",))
    try:
        if not isinstance(chosen, Side) or not isinstance(imported, Side):
            raise ValueError
        if (content_hash(receipts) != receipt_hash
                or manifest["receipt_hash"] != receipt_hash
                or manifest["lock_hash"] != content_hash(manifest["locks"])):
            raise ValueError
        for row in receipts:
            raw = archives[row["archive"]]
            if hashlib.sha256(raw).hexdigest() != row["archive"]:
                raise ValueError
            archive = loads(raw)
            binding = manifest["locks"][row["case"]][row["method"]]
            if (any(type(archive[k]) is not type(v) or archive[k] != v
                    for k,v in row.items() if k != "archive")
                    or archive["protocol"] != manifest["sha256"]["protocol"]
                    or not isinstance(archive["policy"], str) or not archive["policy"]
                    or not isinstance(archive["candidate"], str) or not archive["candidate"]
                    or binding != [archive["candidate"], archive["policy"]]):
                raise ValueError
        selected = manifest["locks"][manifest["case"]]
        if selected["search"][0] != chosen.id or selected["imported"][0] != imported.id:
            raise ValueError
        ids_seen = {s.id for s in challengers}
        if not {selected[x][0] for x in ("greedy", "hand_built")} <= ids_seen:
            return Verdict(INCONCLUSIVE, ("missing baseline",))
    except (ValueError, KeyError, TypeError, AttributeError):
        return Verdict(FAIL, ("invalid archive binding",))
    return compare(manifest, blobs, ids, nonce, chosen, imported, repair, challengers)
