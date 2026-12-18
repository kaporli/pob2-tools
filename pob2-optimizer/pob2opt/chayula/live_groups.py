from __future__ import annotations

import xml.etree.ElementTree as ET

from .inputs import parse_xml


def _root(xml):
    if isinstance(xml, str):
        xml = xml.encode()
    parse_xml(xml)
    return ET.fromstring(xml)


def _active_skills(root):
    """Skill elements of the active SkillSet (or bare Skills children)."""
    skills = root if root.tag == "Skills" else root.find("Skills")
    if skills is None:
        return []
    sets = skills.findall("SkillSet")
    if not sets:
        return skills.findall("Skill")
    ids = [s.get("id") or "1" for s in sets]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate SkillSet ids")
    if len(sets) > 1 and not skills.get("activeSkillSet"):
        raise ValueError("ambiguous SkillSet")
    active = skills.get("activeSkillSet") or ids[0]
    if active not in ids:
        raise ValueError("activeSkillSet %r not found" % active)
    return sets[ids.index(active)].findall("Skill")


def _enabled(el):
    v = el.get("enabled")
    if v is None:
        return True
    if v == "true":
        return True
    if v == "false":
        return False
    raise ValueError("invalid enabled value %r" % v)


def _group(i, el):
    gems = el.findall("Gem")
    names = [g.get("nameSpec") or g.get("skillId") or "" for g in gems]
    return {
        "index": i,
        "name": names[0] if names else "",
        "source": el.get("source") or "",
        "enabled": _enabled(el),
        "skills": names,
    }


def groups(root):
    root = root if isinstance(root, ET.Element) else _root(root)
    return [_group(i, el) for i, el in enumerate(_active_skills(root), 1)]


def variant(xml, disabled):
    if not disabled:
        raise ValueError("no groups to disable")
    root = _root(xml)
    els = _active_skills(root)
    seen = set()
    for idx, pair in disabled.items():
        if isinstance(idx, bool) or not isinstance(idx, int):
            raise ValueError("group index must be int: %r" % (idx,))
        if not 1 <= idx <= len(els):
            raise ValueError("group index %d out of range" % idx)
        try:
            name, source = pair
        except (TypeError, ValueError):
            raise ValueError("group %d needs (name, source)" % idx)
        g = _group(idx, els[idx - 1])
        if (g["name"], g["source"]) != (name, source):
            raise ValueError(f"group {idx} mismatch")
        if g["source"]:
            raise ValueError(f"group {idx} is a grant or built-in")
        if not g["enabled"]:
            raise ValueError("group %d is already disabled" % idx)
        if not g["skills"]:
            raise ValueError("group %d is empty" % idx)
        key = (g["name"], g["source"], tuple(g["skills"]))
        if key in seen:
            raise ValueError("group %d repeats an earlier set" % idx)
        seen.add(key)
    for idx in disabled:
        els[idx - 1].set("enabled", "false")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def disable_gem(xml, group, expected_group, index, expected_gem):
    """Disable one linked gem in a copy. Both indices are one-based."""
    root = _root(xml)
    els = _active_skills(root)
    if type(group) is not int or not 1 <= group <= len(els):
        raise ValueError("invalid skill group")
    el = els[group - 1]
    info = _group(group, el)
    gems = el.findall("Gem")
    if (info["source"] or not info["enabled"] or info["name"] != expected_group
            or type(index) is not int or not 2 <= index <= len(gems)
            or info["skills"][index - 1] != expected_gem or not _enabled(gems[0])
            or not _enabled(gems[index - 1])):
        raise ValueError("linked gem mismatch or inactive")
    gems[index - 1].set("enabled", "false")
    return ET.tostring(root)
