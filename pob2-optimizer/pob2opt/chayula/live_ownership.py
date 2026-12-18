import re
from collections import Counter

_ID = r"[1-9][0-9]*"


def _int(v, positive=False):
    return isinstance(v, int) and not isinstance(v, bool) and (v > 0 or not positive)


def _skill(v):
    return isinstance(v, str) and bool(v.strip())


def _canon(src, allow_suffix):
    """Return canonical Tree:<id> or Item:<id>; never keeps an Item suffix."""
    if not isinstance(src, str):
        return None
    m = re.fullmatch(r"Tree:(" + _ID + ")", src)
    if m:
        return "Tree:" + m.group(1)
    pat = r"Item:(" + _ID + ")" + (r"(?::.*)?" if allow_suffix else "")
    m = re.fullmatch(pat, src, re.S)
    return "Item:" + m.group(1) if m else None


def reconcile(effects, grants):
    out, rejected, verified = {}, [], {}

    def sk(s):
        return out.setdefault(s, {
            "active_groups": [], "levels": [], "inactive_groups": [],
            "verified_sources": [], "unbound_sources": [], "bindings": [],
            "unresolved": False, "issues": []})

    for i, g in enumerate(grants if isinstance(grants, list) else []):
        s = g.get("skill") if isinstance(g, dict) else None
        c = _canon(g.get("source"), False) if isinstance(g, dict) else None
        if not _skill(s) or c is None:
            rejected.append({"kind": "grant", "index": i})
            continue
        v = verified.setdefault(s, [])
        if c in v:
            sk(s)["issues"].append("duplicate_grant:" + c)
        else:
            v.append(c)

    effects = effects if isinstance(effects, list) else []
    counts = Counter(e["group"] for e in effects
                     if isinstance(e, dict) and _int(e.get("group"), True))
    for i, e in enumerate(effects):
        d = e if isinstance(e, dict) else {}
        s, g, lv, act, src = (d.get(k) for k in
                              ("skill", "group", "level", "active", "source"))
        canon = ""
        if isinstance(src, str) and src != "":
            canon = _canon(src, True)
        bad = (not _skill(s) or not _int(g, True) or not _int(lv, True)
               or not isinstance(act, bool) or not isinstance(src, str)
               or canon is None)
        if bad:
            rejected.append({"kind": "effect", "index": i})
            if _skill(s):
                r = sk(s)
                r["issues"].append("malformed_effect:%d" % i)
                r["unresolved"] = True
            continue
        r = sk(s)
        if counts[g] > 1:
            r["issues"].append("duplicate_group:%d" % g)
            r["unresolved"] = True
            continue
        if not act:
            r["inactive_groups"].append(g)
            continue
        r["active_groups"].append(g)
        r["levels"].append((g, lv))
        bound = bool(canon) and canon in verified.get(s, [])
        r["bindings"].append({"group": g, "source": canon, "bound": bound})
        if canon and not bound and canon not in r["unbound_sources"]:
            r["unbound_sources"].append(canon)

    for s in verified:
        sk(s)
    for s, r in out.items():
        pairs = sorted(r["levels"])
        r["active_groups"] = [p[0] for p in pairs]
        r["levels"] = [p[1] for p in pairs]
        r["bindings"].sort(key=lambda b: b["group"])
        r["inactive_groups"].sort()
        r["verified_sources"] = sorted(verified.get(s, []))
        r["unbound_sources"].sort()
        r["issues"] = sorted(set(r["issues"]))
        if len(r["active_groups"]) > 1 or r["issues"] or r["unbound_sources"]:
            r["unresolved"] = True
    return {"skills": out, "rejected": rejected}
