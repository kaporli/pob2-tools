"""Recall and regret metrics against a frozen reference. No search code."""
from fractions import Fraction

RECALL_MIN = Fraction(9, 10)   # frozen in CH-00
REGRET_MAX = Fraction(1, 20)   # frozen in CH-00


def _ok(v):
    return isinstance(v, tuple) and len(v) == 3 and all(type(x) is Fraction for x in v)


def _dominates(a, b):
    # higher DPS, lower clear time, lower spend; identical vectors never dominate
    return a != b and a[0] >= b[0] and a[1] <= b[1] and a[2] <= b[2]


def _front(d):
    return {i for i, v in d.items() if not any(_dominates(w, v) for w in d.values())}


def _best(d, k):
    if not d:
        return None, set()
    b = (max if k == 0 else min)(v[k] for v in d.values())
    return b, {i for i, v in d.items() if v[k] == b}


def _regret(ref, obs):
    gap = abs(ref - obs)
    return gap if ref == 0 else gap / abs(ref)


def _ids(s):
    return sorted(s, key=repr)


def _fail(msg):
    return {"passed": False, "errors": [msg]}


def compare(reference, observed, exact=False):
    if not isinstance(reference, dict) or not reference or not all(_ok(v) for v in reference.values()):
        return _fail("invalid reference")
    if not isinstance(observed, dict) or not observed:
        return _fail("empty or failed observed")
    illegal = {i for i, v in observed.items() if i not in reference or not _ok(v)}
    changed = {i for i, v in observed.items() if i not in illegal and v != reference[i]}
    good = {i: v for i, v in observed.items() if i not in illegal and i not in changed}
    missing = set(reference) - set(observed)
    rf, of = _front(reference), _front(good)
    hit = rf & of
    recall = Fraction(len(hit), len(rf))
    ok = not illegal and not changed and recall >= RECALL_MIN
    ties_ok = True
    out = {
        "exact": bool(exact),
        "reference_count": len(reference),
        "observed_count": len(observed),
        "illegal_ids": _ids(illegal),
        "changed_ids": _ids(changed),
        "missing_ids": _ids(missing),
        "frontier_size": len(rf),
        "frontier_hits": _ids(hit),
        "frontier_misses": _ids(rf - hit),
        "frontier_recall": str(recall),
        "recall_min": str(RECALL_MIN),
        "regret_max": str(REGRET_MAX),
    }
    for name, k in (("boss", 0), ("clear", 1)):
        rb, rw = _best(reference, k)
        ob, ow = _best(good, k)
        if ob is None:
            reg, reg_ok = None, False
        else:
            reg = _regret(rb, ob)
            reg_ok = reg == 0 if rb == 0 else reg <= REGRET_MAX
        found = rw & set(good)
        out[name] = {
            "reference_best": str(rb),
            "observed_best": None if ob is None else str(ob),
            "regret": None if reg is None else str(reg),
            "regret_ok": reg_ok,
            "tied_winners": _ids(rw),
            "tied_winners_found": _ids(found),
            "tied_winners_missed": _ids(rw - found),
            "winners_match": ow == rw,
        }
        ok = ok and reg_ok
        ties_ok = ties_ok and ow == rw
    if exact:
        ok = (ok and not missing and set(good) == set(reference)
              and of == rf and ties_ok)
    out["passed"] = bool(ok)
    return out
