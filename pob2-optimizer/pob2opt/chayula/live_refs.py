import re


def _ids(rows, key):
    return {str(r.get(key, "")).strip() for r in rows if r.get(key) is not None and str(r[key]).strip()}


def _int(s):
    try:
        return int(str(s).strip())
    except (TypeError, ValueError):
        return None


def _count(total, matched):
    return {"total": total, "matched": matched}


def _nodes(root, graph_ids):
    tree = root.find("Tree")
    if tree is None:
        return _count(0, 0)
    idx = _int(tree.get("activeSpec", "1"))
    specs = tree.findall("Spec")
    if idx is None or not 1 <= idx <= len(specs):
        return _count(0, 0)
    csv = specs[idx - 1].get("nodes", "")
    if not csv.strip():
        return _count(0, 0)
    tokens = [_int(t) for t in csv.split(",")]
    return _count(len(tokens), sum(1 for t in tokens if t in graph_ids))


def _skill_set(root):
    skills = root.find("Skills")
    if skills is None:
        return None
    want = skills.get("activeSkillSet", "1").strip()
    for s in skills.findall("SkillSet"):
        if s.get("id", "").strip() == want:
            return s
    return None


def _gems(root, base_ids, effect_ids):
    ss = _skill_set(root)
    gems = effects = gm = em = 0
    if ss is not None:
        for gem in ss.iter("Gem"):
            gems += 1
            effects += 1
            gm += gem.get("gemId", "").strip() in base_ids
            em += gem.get("skillId", "").strip() in effect_ids
    return _count(gems, gm), _count(effects, em)


def _base_name(text, names, sorted_names):
    lines = [ln.strip() for ln in (text or "").splitlines()]
    lines = [ln for ln in lines if ln]
    start = next((i for i, ln in enumerate(lines) if ln.startswith("Rarity:")), None)
    if start is None:
        return False
    rarity = lines[start].split(":", 1)[1].strip().upper()
    rest = lines[start:]
    if rarity in ("RARE", "UNIQUE"):
        return len(rest) > 2 and rest[2] in names
    if rarity == "NORMAL":
        return len(rest) > 1 and rest[1] in names
    if rarity == "MAGIC":
        if len(rest) < 2:
            return False
        for n in sorted_names:
            if re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", rest[1]):
                return True
    return False


def _bases(root, names):
    sorted_names = sorted(names, key=len, reverse=True)
    items = root.findall("Items/Item")
    matched = sum(1 for it in items if _base_name(it.text, names, sorted_names))
    return _count(len(items), matched)


def coverage(root, tables):
    root = root.getroot() if hasattr(root, "getroot") else root
    graph_ids = {
        v for v in (_int(r.get("PassiveSkillGraphId")) for r in tables.get("PassiveSkills", []))
        if v is not None
    }
    base_rows = tables.get("BaseItemTypes", [])
    base_ids = _ids(base_rows, "Id")
    names = _ids(base_rows, "Name")
    effect_ids = _ids(tables.get("GrantedEffects", []), "Id")
    gems, effects = _gems(root, base_ids, effect_ids)
    return {
        "nodes": _nodes(root, graph_ids),
        "gems": gems,
        "effects": effects,
        "bases": _bases(root, names),
    }
