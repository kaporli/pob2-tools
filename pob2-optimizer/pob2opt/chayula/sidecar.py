"""Versioned sidecar: frozen diagnostic encounter replay outcomes (rotation and encounter context).

Covers only the discrete outcomes of the encounter model on public development scenarios.
It makes no claim about native combat coverage or static import validity.
"""
from dataclasses import fields, is_dataclass
from fractions import Fraction
import json

from . import encounter as E
from .search import plain
from ..domain.identity import content_hash

VERSION = 1
KIND = "encounter-replay-sidecar"
ORDERS = E.C.ORDERS
SCOPE = "encounter model replay on public development scenarios only"


def _enc(x):
    """Exact, canonical-JSON-safe form. Fractions become 'n/d' strings."""
    if isinstance(x, bool) or x is None or isinstance(x, (int, str)):
        return x
    if isinstance(x, Fraction):
        return f"{x.numerator}/{x.denominator}"
    if is_dataclass(x) and not isinstance(x, type):
        return {f.name: _enc(getattr(x, f.name)) for f in fields(x)}
    if isinstance(x, dict):
        return {str(k): _enc(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_enc(v) for v in x]
    raise ValueError(f"not canonical: {type(x).__name__}")


def canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _identity(sc):
    return content_hash(plain(sc))


def freeze(build, scenarios):
    if not isinstance(build, E.Build):
        raise ValueError("build must be an encounter.Build")
    items = sorted(((_identity(sc), sc) for sc in scenarios), key=lambda t: t[0])
    ids = [i for i, _ in items]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("duplicate scenario identity")
    outcomes = []
    for ident, sc in items:
        if sc.get("split") != "development":
            raise ValueError("development scenarios only")
        for seed in sorted(sc["seeds"]):
            for order in ORDERS:
                run = E.develop(build, sc, seed, order)
                outcomes.append({"scenario": ident, "seed": seed, "order": order,
                                 "run": _enc(run)})
    return {
        "kind": KIND,
        "version": VERSION,
        "scope": SCOPE,
        "policy_hash": build.digest,
        "model": _enc(build),
        "orders": list(ORDERS),
        "scenarios": ids,
        "outcomes": outcomes,
    }


def verify(sidecar, build, scenarios):
    """Recompute from public inputs and reject any difference. Returns True."""
    if not isinstance(sidecar, dict):
        raise ValueError("sidecar must be an object")
    if sidecar.get("kind") != KIND or sidecar.get("version") != VERSION:
        raise ValueError("incompatible sidecar kind or version")
    if sidecar.get("policy_hash") != build.digest:
        raise ValueError("policy hash mismatch")
    try:
        have = canon(sidecar)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"sidecar not canonical JSON: {exc}") from exc
    want = freeze(build, scenarios)
    if have != canon(want):
        _explain(sidecar, want)
        raise ValueError("sidecar mismatch")
    return True


def _explain(have, want):
    for key in sorted(set(have) | set(want)):
        if key != "outcomes" and canon(have.get(key)) != canon(want.get(key)):
            raise ValueError(f"sidecar mismatch in {key}")
    a = {(o.get("scenario"), o.get("seed"), o.get("order")): o for o in have.get("outcomes", [])
         if isinstance(o, dict)}
    for o in want["outcomes"]:
        k = (o["scenario"], o["seed"], o["order"])
        if k not in a:
            raise ValueError(f"missing outcome {k}")
        if canon(a[k]) != canon(o):
            raise ValueError(f"outcome differs {k}")
    raise ValueError("unexpected or duplicate outcomes")
