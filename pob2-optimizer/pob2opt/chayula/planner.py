"""Manual planner mapping for sanitized PathOfBuilding2 XML. Local only, no network."""
import xml.etree.ElementTree as ET

from ..evaluation.roundtrip import diff_identity

WEAPON_SLOTS = ("Weapon 1", "Weapon 1 Swap", "Weapon 2", "Weapon 2 Swap")


def _active(parent, tag, attr):
    """Child of `tag` matching the parent's active id (1-based index for specs)."""
    kids = parent.findall(tag) if parent is not None else []
    if not kids:
        return None
    want = parent.get(attr)
    if tag == "Spec":
        i = int(want) - 1 if want and want.isdigit() else 0
        return kids[i] if 0 <= i < len(kids) else None
    return next((k for k in kids if k.get("id") == want), None if want else kids[0])


def _ints(text):
    return sorted(int(x) for x in (text or "").split(",") if x.strip())


def _tree(root):
    spec = _active(root.find("Tree"), "Spec", "activeSpec")
    if spec is None:
        return {}
    nodes = _ints(spec.get("nodes"))
    out = {"treeVersion": spec.get("treeVersion"), "nodes": nodes, "points": None}
    out["identity"] = {k:v for k,v in spec.attrib.items() if k != "nodes"}
    ov = spec.find("Overrides/AttributeOverride")
    out["attributeOverride"] = None
    if ov is not None:
        out["attributeOverride"] = {
            k: _ints(ov.get(k + "Nodes")) for k in ("str", "dex", "int")}
    iset = _active(root.find("Items"), "ItemSet", "activeItemSet")
    out["jewelSockets"] = sorted(
        {int(s.get("nodeId")) for s in list(spec.iter("Socket")) +
         (list(iset.iter("SocketIdURL")) if iset is not None else []) if s.get("nodeId", "").isdigit()})
    return out


def _gem(g):
    gid, sid = g.get("gemId") or "", g.get("skillId") or ""
    return {
        "settings": dict(g.attrib), "name": g.get("nameSpec"), "gemId": gid, "skillId": sid, "variantId": g.get("variantId"),
        "support": "Support" in gid or "Support" in sid,
        "tier": g.get("tier"), "count": g.get("count"),
        "level": g.get("level"), "quality": g.get("quality"), "enabled": g.get("enabled")}


def _skills(root):
    sset = _active(root.find("Skills"), "SkillSet", "activeSkillSet")
    if sset is None:
        return {}
    return {"mainSocketGroup": root.find("Build").get("mainSocketGroup"), "groups": [
        {"index": i + 1, "settings": dict(s.attrib), "slot": s.get("slot"), "label": s.get("label"),
         "source": s.get("source"), "sets": [s.get("set1"), s.get("set2")],
         "gems": [_gem(g) for g in s.findall("Gem")]}
        for i, s in enumerate(sset.findall("Skill"))]}


def _items(root):
    items = root.find("Items")
    iset = _active(items, "ItemSet", "activeItemSet")
    if iset is None:
        return {}
    texts = {}
    for item in items.findall("Item"):
        key = item.get("id")
        if not key or key in texts:
            raise ValueError("invalid or duplicate item")
        texts[key] = {"text": (item.text or "").strip(),
                      "properties": {k:v for k,v in item.attrib.items() if k != "id"},
                      "ranges": [dict(m.attrib) for m in item.findall("ModRange")]}
    slots = {}
    for s in iset.findall("Slot"):
        iid = s.get("itemId")
        # "0" or empty id is an empty slot (""); an unknown id stays None (missing data)
        if not s.get("name") or s.get("name") in slots:
            raise ValueError("invalid or duplicate slot")
        slots[s.get("name")] = "" if iid in (None, "", "0") else texts.get(iid)
    jewels = {}
    spec = _active(root.find("Tree"), "Spec", "activeSpec")
    for row in list(iset.iter("SocketIdURL")) + (list(spec.iter("Socket")) if spec is not None else []):
        node = row.get("nodeId")
        iid = row.get("itemId")
        if not node or not node.isdigit():
            raise ValueError("missing socket id")
        value = "" if iid in (None, "", "0") else texts.get(iid)
        if node in jewels and jewels[node] != value:
            raise ValueError("conflicting socket")
        jewels[node] = value
    return {
        "jewels": jewels,
        "slots": slots,
        "weaponSets": {n: slots[n] for n in WEAPON_SLOTS if n in slots},
        "useSecondWeaponSet": iset.get("useSecondWeaponSet"),
        "runes": {r.get("slotName"): r.get("runeName") for r in iset.findall("RuneSlot")}}


def mapping(xml: str, *, points=None) -> dict:
    root = ET.fromstring(xml)
    b = root.find("Build")
    out = {}
    if root.tag != "PathOfBuilding2" or b is None:
        raise ValueError("expected a PoB2 build")
    if b is not None:
        out["build"] = {"className": b.get("className"), "level": b.get("level"),
                        "ascendClassName": b.get("ascendClassName")}
    for key, fn in (("tree", _tree), ("skills", _skills), ("items", _items)):
        out[key] = fn(root)
    if points is not None:
        if type(points) is not int or points < 0:
            raise ValueError("invalid native point count")
        if points != len(out["tree"].get("nodes", ())) - 1:
            raise ValueError("expected one free class start in this mapping")
        out["tree"]["points"] = points
    return out


def diff(expected: dict, actual: dict) -> dict:
    """A missing field is not evidence that an empty slot was observed."""
    def complete(x):
        if not all(x.get(k) for k in ("build", "tree", "skills", "items")):
            return False
        tree = x["tree"]
        nodes = tree.get("nodes", [])
        groups = x["skills"].get("groups", [])
        slots = x["items"].get("slots", {})
        return bool(x["build"].get("className") and x["build"].get("level")
                    and tree.get("treeVersion") and nodes
                    and len(set(nodes)) == len(nodes) and type(tree.get("points")) is int
                    and tree.get("identity") and tree.get("attributeOverride")
                    and all(set(values) <= set(nodes) for values in tree["attributeOverride"].values())
                    and slots and all(v is not None for v in slots.values())
                    and all(v is not None for v in x["items"].get("jewels", {}).values())
                    and groups and all(g.get("gems") and all(
                        gem.get("level") and gem.get("skillId") and gem.get("count")
                        and (gem.get("tier") or g.get("source") == "Default Attack" and not gem.get("support")) for gem in g["gems"])
                        for g in groups))
    changes = [d.as_dict() for d in diff_identity(expected, actual or {})]
    if not complete(expected) or not complete(actual or {}):
        changes.append({"path": "/", "reason": "incomplete mapping"})
    return {"ok": not changes,
            "differences": changes}


def manual(xml, *, points=None, note=""):
    """Self-contained, escaped, local checklist. No external resources."""
    from html import escape
    import json
    data = mapping(xml, points=points)
    rows = []
    def visit(path, obj):
        if isinstance(obj, dict) and obj:
            for k, v in obj.items():
                visit(path + [k], v)
        elif isinstance(obj, list) and obj:
            for i, v in enumerate(obj, 1):
                visit(path + [str(i)], v)
        else:
            value = "empty" if obj == "" else json.dumps(obj, ensure_ascii=False) if not isinstance(obj,str) else obj
            rows.append("<tr><td><input aria-label='Checked' type=checkbox></td><th>"
                        + escape(" / ".join(path)) + "</th><td>" + escape(value) + "</td></tr>")
    visit([], data)
    return """<!doctype html><meta charset=utf-8><title>Planner checklist</title>
<style>body{font:16px system-ui;max-width:70rem;margin:3rem auto;padding:1rem}
th,td{text-align:left;padding:.6rem;white-space:pre-wrap;overflow-wrap:anywhere}
tr:nth-child(odd){background:#edf4f6}input{width:20px;height:20px}</style>
<h1>Planner checklist</h1><p>Local source fields only. Check each value against the selected
planner version. Leave missing or ambiguous values unchecked. Checks are temporary.</p>
<p>""" + escape(note) + "</p><table>" + "".join(rows) + "</table>"
