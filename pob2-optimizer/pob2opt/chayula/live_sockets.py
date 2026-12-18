"""Socket and rune accounting for equipped items in a PoB build."""


def _num(text):
    try:
        return int(str(text).strip())
    except (TypeError, ValueError):
        return None


def _parse(text):
    """Return (socket_count, runes, level_req) from item text."""
    count, runes, level = 0, [], None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if line.startswith("Sockets:"):
            tokens = line[8:].split()
            if any(t != "S" for t in tokens):
                raise ValueError("unrecognized socket format")
            count += len(tokens)
        elif line.startswith("Rune:"):
            name = line[5:].strip()
            runes.append(None if not name or name.lower() == "none" else name)
        elif line.startswith("LevelReq:"):
            level = _num(line[9:])
    return count, runes, level


def sockets(root, pool):
    out = {"sockets": 0, "filled": 0, "unresolved": [], "errors": [],
           "contents": {}}
    if root is None:
        out["errors"].append("no_root")
        return out
    build = root.find("Build")
    build_level = _num(build.get("level")) if build is not None else None
    items = {}
    for el in root.findall("Items/Item"):
        items[str(el.get("id"))] = el.text or ""
    for entry in pool or []:
        iid = str(entry.get("id"))
        slot = entry.get("slot")
        if iid not in items:
            out["errors"].append("item_not_found:" + iid)
            continue
        count, runes, level = _parse(items[iid])
        if len(runes) > count:
            out["errors"].append("rune_overflow:" + iid)
            runes = runes[:count]
        elif len(runes) < count:
            out["errors"].append("rune_lines_missing:" + iid)
            runes = runes + [None] * (count - len(runes))
        if level is None or build_level is None:
            out["unresolved"].append(iid)
        elif level > build_level:
            out["errors"].append("level_req_above_build:" + iid)
        filled = sum(1 for r in runes if r is not None)
        out["sockets"] += count
        out["filled"] += filled
        out["contents"][iid] = {"slot": slot, "sockets": count,
                                "filled": filled, "runes": runes,
                                "level_req": level}
    return out
