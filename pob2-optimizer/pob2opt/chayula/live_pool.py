"""Owned item pool from a PoB2 XML root. Ids and slot labels only, never names."""


def _num(v):
    v = (v or "").strip()
    return v if v.isascii() and v.isdigit() and not v.startswith('0') else None


def _one(root, tag, errs, required):
    els = root.findall(tag)
    if len(els) > 1 or (required and not els):
        errs.add(f"{tag}: expected one element, found {len(els)}")
        return None
    return els[0] if els else None


def _pick(els, want, label, errs):
    """Select a set by id attribute; record an error if absent or ambiguous."""
    ids = [e.get("id") for e in els]
    if len(set(ids)) != len(ids):
        errs.add(f"{label}: duplicate ids")
        return None
    want = (want or "").strip()
    if not want:
        if len(els) == 1:
            return els[0]
        errs.add(f"{label}: active id missing with {len(els)} sets")
        return None
    if not _num(want):
        errs.add(f"{label}: active id not numeric")
        return None
    for e in els:
        if (e.get("id") or "").strip() == want:
            return e
    errs.add(f"{label}: active id {want} missing parent")
    return None


def owned_pool(root):
    errs = set()
    items_el = _one(root, "Items", errs, True)
    tree = _one(root, "Tree", errs, True)
    skills = _one(root, "Skills", errs, False)
    if items_el is None or tree is None:
        return {"pool": [], "errors": sorted(errs)}
    known = set()
    for it in items_el.findall("Item"):
        i = _num(it.get("id"))
        if i is None:
            errs.add("item: non-numeric id")
        elif i in known:
            errs.add(f"item {i}: duplicate id")
        known.add(i or "")
    iset = _pick(items_el.findall("ItemSet"), items_el.get("activeItemSet"), "itemset", errs)
    specs = tree.findall("Spec")
    want = (tree.get("activeSpec") or "").strip()
    spec = None
    if not want and len(specs) == 1:
        spec = specs[0]
    elif _num(want) and 1 <= int(want) <= len(specs):
        spec = specs[int(want) - 1]
    else:
        errs.add("spec: active spec missing, invalid or out of range")
    sset = None
    if skills is not None:
        sset = _pick(skills.findall("SkillSet"), skills.get("activeSkillSet"), "skillset", errs)
    if errs or iset is None or spec is None:
        return {"pool": [], "errors": sorted(errs)}

    nodes = {n.strip() for n in (spec.get("nodes") or "").split(",") if n.strip()}
    uses, seen = [], set()
    for s in iset.findall("Slot"):
        name, iid = (s.get("name") or "").strip(), (s.get("itemId") or "").strip()
        if iid in ("", "0"):
            continue
        if not _num(iid):
            errs.add("slot: non-numeric item id")
        elif not name:
            errs.add(f"item {iid}: slot unnamed")
        elif name in seen:
            errs.add(f"slot {name}: duplicate")
        elif iid not in known:
            errs.add(f"item {iid}: missing parent")
        else:
            uses.append((name, iid))
        seen.add(name)
    sockets = spec.find("Sockets")
    if sockets is None:
        sockets = tree.find("Sockets")
    sock_item = {}
    for s in (sockets.findall("Socket") if sockets is not None else []):
        iid, nid = (s.get("itemId") or "").strip(), (s.get("nodeId") or "").strip()
        if iid in ("", "0"):
            continue
        if not _num(iid) or not _num(nid):
            errs.add("socket: non-numeric id")
        elif nid not in nodes:
            errs.add(f"jewel {iid}: socket {nid} unallocated")
        elif nid in sock_item:
            errs.add(f"slot Jewel:{nid}: duplicate")
        elif iid not in known:
            errs.add(f"item {iid}: missing parent")
        else:
            sock_item[nid] = iid
            uses.append((f"Jewel:{nid}", iid))
    pool = {}
    for slot, iid in uses:
        if iid in pool:
            errs.add(f"item {iid}: used more than once")
        else:
            pool[iid] = {"id": iid, "slot": slot, "grants": set()}

    for n, sk in enumerate(sset.findall("Skill") if sset is not None else [], 1):
        src = (sk.get("source") or "").strip()
        if src in ("", "Default Attack"):
            continue
        parts = src.split(":", 2)
        kind, ref = parts[0], (parts[1].strip() if len(parts) > 1 else "")
        if ref in ("", "0"):
            errs.add(f"group {n}: missing source id")
            continue
        if kind == "Item":
            if not _num(ref) or ref not in known:
                errs.add(f"group {n}: item source missing parent")
            elif ref not in pool:
                errs.add(f"group {n}: item {ref} not equipped")
            else:
                pool[ref]["grants"].add(n)
        elif kind == "Tree":
            if ref not in nodes:
                errs.add(f"group {n}: node {ref} unallocated")
        else:
            errs.add(f"group {n}: unknown source kind")

    out = [dict(p, grants=sorted(p["grants"])) for p in pool.values()]
    out.sort(key=lambda p: int(p["id"]))
    return {"pool": [] if errs else out, "errors": sorted(errs)}
