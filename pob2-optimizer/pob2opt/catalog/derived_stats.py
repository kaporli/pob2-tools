"""Modifier templates derived from PoB's own parse of the tree nodes (#246).

A client stat line is aligned with the PoB mods of the sd line it produced. A stat becomes a template only when
every aligned occurrence gives the same mods (name, type, flags, keyword flags, tags) and each mod value is the
client value, its negation or a flag. Anything else is a refusal with the evidence. Tags and flags the hit model
does not read become `requires` entries on the row: the row is unapplied unless the scenario supplies them.
Hand-written `passives._STATS` entries stay authoritative; `table()` is only consulted for other stats.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from .passives import _DAMAGE, _FLAG_TAGS, _KEYWORD_TAGS, _OTHER, DEFENCE_NAMES, WEAPON_FLAGS

TABLE_PATH = Path(__file__).with_name("fixtures") / "derived_stats.json"
SCHEMA = "catalog.derived_stats/1"
TYPES = ("INC", "MORE", "BASE", "FLAG", "OVERRIDE")
VALUES = ("client", "negated", "flag", "fixed")
CONFLICT = "conflicting PoB parse"
NO_MOD = "PoB parses no modifier"
BAD_VALUE = "PoB value is not the client value"
BAD_TYPE = "PoB modifier type is not modeled"
KEYSTONE = "keystone not modeled"
REASONS = (CONFLICT, NO_MOD, BAD_VALUE, BAD_TYPE, KEYSTONE)
_SKIP_STATS = ("display_", "dummy_")
# Row names the engine reads (hit model and defences) and the one flag it has a slot for (typed-hit/3 cannot_crit).
_SLOT_NAMES = frozenset(_DAMAGE) | _OTHER | DEFENCE_NAMES


def flag_names(value, bits):
    """Names of the single bits set in a PoB flag word; a bit with no name is `bit<n>`."""
    singles = {n: b for n, b in bits.items() if b & (b - 1) == 0}
    out = sorted(n for n, b in singles.items() if value & b)
    rest = value & ~sum(singles[n] for n in out)
    return out + [f"bit{b}" for b in range(rest.bit_length()) if rest >> b & 1]


def requirement(tag):
    """Readable `requires` entry for one PoB tag. {type = "Global"} is not a condition: None."""
    kv = dict(p.split("=", 1) for p in tag.split(",") if "=" in p)
    kind, var = kv.get("type"), kv.get("var")
    keys = set(kv) - {"type"}
    if kind == "Global" and not keys:
        return None
    if kind == "Condition" and var and keys <= {"var", "neg"}:
        return ("!" if kv.get("neg") == "true" else "") + f"condition:{var}"
    if kind == "ActorCondition" and var and keys <= {"var", "actor", "neg"}:
        return ("!" if kv.get("neg") == "true" else "") + f"{kv.get('actor', 'self')}:{var}"
    if kind == "Multiplier" and var and keys == {"var"}:
        return f"multiplier:{var}"
    return f"tag:{tag}"


def _is_flag(value):
    return value is True or value == "true"


def _number(value):
    """A PoB value as a number (PoB keeps some as strings), else None."""
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return None
    return None if isinstance(value, bool) or not isinstance(value, (int, float)) else value


def _relation(value, client):
    if _is_flag(value):
        return "flag" if client == 1 else None  # a flag stat carries the value 1
    value = _number(value)
    return None if value is None else "client" if value == client else "negated" if value == -client else None


def mod_template(mod, client, bits):
    """(template, problem): the template of one PoB mod against a client value, or a refusal reason."""
    if mod["type"] not in TYPES:
        return None, BAD_TYPE
    rel = _relation(mod["value"], client)
    if rel is None or (rel == "flag") != (mod["type"] == "FLAG"):
        return None, BAD_VALUE
    return {"name": mod["name"], "type": mod["type"], "value": rel,
            "flags": flag_names(mod["flags"], bits["ModFlag"]),
            "keywords": flag_names(mod["keywordFlags"], bits["KeywordFlag"]),
            "tags": sorted(t for t in mod["tags"] if requirement(t))}, None


def _shown(stats, lines):
    """Stat lines that can correspond to the sd lines, or None when the counts differ."""
    if not lines or any(line.get("combined") for line in lines):
        return None
    shown = [s for s in stats if not s[0].startswith(_SKIP_STATS)]
    for want in (shown, [s for s in shown if s[1] != 0]):
        if len(want) == len(lines):
            return want
    return None


def _variant(line, value, bits):
    """(key, templates, problem) of one sd line read against one client value."""
    problem = NO_MOD if line.get("extra") or not line["mods"] else None
    out = []
    for mod in line["mods"]:
        t, why = mod_template(mod, value, bits)
        problem = problem or why
        out.append(t)
    return (problem or json.dumps(out, sort_keys=True)), out, problem


def _compatible(line, value, bits):
    """A line can belong to a stat when it has no mod (unparsed) or one mod carries the client value."""
    return not line["mods"] or any(mod_template(m, value, bits)[1] is None for m in line["mods"])


def _pairings(want, lines, bits):
    """Every one-to-one assignment of stat lines to sd lines (tuples of line indexes) that is compatible."""
    ok = [[_compatible(line, v, bits) for line in lines] for _, v in want]
    out = []

    def go(i, used, acc):
        if i == len(want):
            out.append(tuple(acc))
            return
        for j in range(len(lines)):
            if ok[i][j] and j not in used:
                go(i + 1, used | {j}, acc + [j])
    go(0, frozenset(), [])
    return out


def keystone(node, theirs, bits):
    """(templates, why): a keystone's mods as templates with PoB's own values, or None and the reason.

    A keystone carries one client stat (value 1) and several sd lines, so lines cannot be paired with stats. It is
    modeled only when every sd line produced mods and every mod is a plain row (INC, MORE or BASE, no tag or flag)
    of a name the engine reads, or the NeverCrit flag. PoB's values are kept.
    """
    shown = [s for s, _ in node["stats"] if not s.startswith(_SKIP_STATS)]
    if len(shown) != 1:
        return None, f"{len(shown)} client stats"
    if any(line.get("combined") for line in theirs["lines"]):
        return None, "PoB merges sd lines"
    lost = [line["sd"] for line in theirs["lines"] if not line["mods"] or line.get("extra")]
    if lost:
        return None, f"PoB parses {len(theirs['lines']) - len(lost)} of {len(theirs['lines'])} lines"
    out = []
    for line in theirs["lines"]:
        for mod in line["mods"]:
            flag = _is_flag(mod["value"])
            amount = 1 if flag else _number(mod["value"])
            t, why = (None, BAD_VALUE) if amount is None else mod_template(mod, amount, bits)
            if t is None:
                return None, f"{mod['name']} {mod['type']}: {why}"
            plain = not (t["flags"] or t["keywords"] or t["tags"])
            if not (plain and ((t["type"] in ("INC", "MORE", "BASE") and t["name"] in _SLOT_NAMES)
                               or (t["name"], t["type"]) == ("NeverCrit", "FLAG"))):
                return None, f"no engine slot for {mod['name']} {mod['type']}" + ("" if plain else " with tags or flags")
            out.append({**t, "value": "flag" if flag else "fixed", **({} if flag else {"amount": amount})})
    return out, ""


def align(stats, lines, bits):
    """[(stat, value, line)] pairs of a node, or None when the pairing is not unique.

    Stat lines and sd lines must correspond one to one. Their order can differ: the pairing is the only one whose
    lines carry the client values (a `None` result lets `derive` use the stats other nodes agree on).
    """
    want = _shown(stats, lines)
    if want is None or len(want) > 7:
        return None
    perms = _pairings(want, lines, bits)
    return [(s, v, lines[j]) for (s, v), j in zip(want, perms[0])] if len(perms) == 1 else None


def derive(index, pob, bits):
    """Templates and refusals from the client index {graph: node} and PoB's per-line parse.

    pob: {"nodes": [{id, name, lines: [{sd, mods: [{name, type, value, flags, keywordFlags, tags}],
    extra?, combined?}]}]}. Returns {"templates": {stat: [template]}, "refused": {stat: {reason, evidence}},
    "occurrences": {stat: n}, "ambiguous": nodes whose pairing could not be fixed}. A node whose lines can be
    paired in several ways is paired by the templates the other nodes agree on; when that is not unique either, or
    contradicts every pairing, the node is reported as ambiguous or (contradiction) read in order. A stat whose
    value no line of its node carries is recorded as refused for its value.
    """
    by_id = {n["id"]: n for n in pob["nodes"]}
    seen = defaultdict(lambda: defaultdict(list))  # stat -> variant key -> [(node id, variant, problem)]
    pending = []

    def add(graph, pairs):
        for stat, value, line in pairs:
            key, variant, problem = _variant(line, value, bits)
            seen[stat][key].append((graph, variant, problem))

    keystones = {}
    for graph, node in sorted(index.items()):
        theirs = by_id.get(graph)
        if theirs and theirs["name"] == node["name"] and theirs.get("kind") == "keystone":
            ts, why = keystone(node, theirs, bits)
            stat = next((s for s, _ in node["stats"] if not s.startswith(_SKIP_STATS)), None)
            if stat:
                keystones[stat] = (ts, {"node": graph, "name": node["name"], "why": why,
                                        "mods": sorted({m["name"] for line in theirs["lines"] for m in line["mods"]})})
            continue
        want = _shown(node["stats"], theirs["lines"]) if theirs and theirs["name"] == node["name"] else None
        if want is None or len(want) > 7:
            continue
        perms = _pairings(want, theirs["lines"], bits)
        if not perms:  # no line carries the value of a stat: that stat disagrees with PoB wherever it is paired
            for stat, value in want:
                if not any(_compatible(line, value, bits) for line in theirs["lines"]):
                    seen[stat][BAD_VALUE].append((graph, [], BAD_VALUE))
        elif len(perms) == 1:
            add(graph, [(s, v, theirs["lines"][j]) for (s, v), j in zip(want, perms[0])])
        else:
            pending.append((graph, want, theirs["lines"], perms))
    def fits(want, lines, perms):
        known = {s: next(iter(v)) for s, v in seen.items() if len(v) == 1 and next(iter(v)) not in REASONS}
        return [p for p in perms if all(known.get(s, k) == k for (s, v), j in zip(want, p)
                                        for k in [_variant(lines[j], v, bits)[0]])]

    progress = True
    while pending and progress:
        progress, rest = False, []
        for case in pending:
            graph, want, lines, perms = case
            fit = fits(want, lines, perms)
            if len(fit) == 1:
                add(graph, [(s, v, lines[j]) for (s, v), j in zip(want, fit[0])])
                progress = True
            else:
                rest.append(case)
        pending = rest
    ambiguous = []
    for graph, want, lines, perms in pending:
        order = tuple(range(len(lines)))
        if not fits(want, lines, perms) and order in perms:
            add(graph, [(s, v, lines[j]) for (s, v), j in zip(want, order)])
        else:
            ambiguous.append(graph)
    templates, refused, counts = {}, {}, {}
    for stat, variants in sorted(seen.items()):
        counts[stat] = sum(len(v) for v in variants.values())
        evidence = [{"variant": k, "nodes": [g for g, _, _ in v][:4], "count": len(v)}
                    for k, v in variants.items()]
        if len(variants) > 1:
            refused[stat] = {"reason": CONFLICT, "evidence": evidence}
        else:
            (key, [(_, variant, problem), *_]), = variants.items()
            if problem:
                refused[stat] = {"reason": problem, "evidence": evidence}
            else:
                templates[stat] = variant
    for stat, (ts, evidence) in keystones.items():
        if ts is None:
            refused[stat] = {"reason": KEYSTONE, "evidence": evidence}
        else:
            templates[stat] = ts
        counts[stat] = 1
    return {"templates": templates, "refused": refused, "occurrences": counts, "ambiguous": sorted(ambiguous)}


def split_flags(template):
    """(tags_required, keywords_required, weapon_class, requires) of a template's flags and tags."""
    weapons = tuple(sorted(f for f in template["flags"] if f in WEAPON_FLAGS))
    tags = tuple(sorted(_FLAG_TAGS[f] for f in template["flags"] if f in _FLAG_TAGS))
    keywords = tuple(sorted(_KEYWORD_TAGS[k] for k in template["keywords"] if k in _KEYWORD_TAGS))
    needs = [f"flag:{f}" for f in template["flags"] if f not in _FLAG_TAGS and f not in WEAPON_FLAGS]
    needs += [f"keyword:{k}" for k in template["keywords"] if k not in _KEYWORD_TAGS]
    needs += [r for r in map(requirement, template["tags"]) if r]
    return tags, keywords, weapons, tuple(sorted(needs))


def rows(stat, templates, value, source):
    """Rows of one stat line from derived templates: the hit-row shape plus `requires`."""
    out = []
    for t in templates:
        tags, keywords, weapons, needs = split_flags(t)
        v = {"client": value, "negated": -value, "flag": 1, "fixed": t.get("amount")}[t["value"]]
        row = {"source": source, "stat": stat, "name": t["name"], "kind": t["type"], "value": v,
               "damage_types": _DAMAGE.get(t["name"]), "tags_required": tags, "keywords_required": keywords,
               "requires": needs}
        if weapons:
            row["weapon_class"] = weapons
        out.append(row)
    return out


def pob_row(mod, bits):
    """One PoB mod in the derived row shape, or ValueError when its type is unknown or its value a table."""
    flag = _is_flag(mod["value"])
    client = 1 if flag else _number(mod["value"])
    if client is None:
        raise ValueError(BAD_VALUE)
    t, why = mod_template(mod, client, bits)
    if t is None:
        raise ValueError(why)
    return rows("", [t], client, "")[0]


_TABLE: dict | None = None


def table() -> dict:
    """The committed table: {"templates": {stat: [template]}, "refused": {stat: {reason, evidence}}, ...}."""
    global _TABLE
    if _TABLE is None:
        _TABLE = load(json.loads(TABLE_PATH.read_text(encoding="utf-8")))
    return _TABLE


def load(data):
    """Validate a table and return it."""
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise ValueError("invalid derived stats table")
    for stat, ts in data["templates"].items():
        for t in ts:
            if t["type"] not in TYPES or t["value"] not in VALUES or t["name"] is None:
                raise ValueError(f"{stat}: malformed template")
    for stat, r in data["refused"].items():
        if r["reason"] not in REASONS:
            raise ValueError(f"{stat}: unknown refusal reason")
    return data


def keystone_detail(stat):
    """Name, reason and PoB mod names of a refused keystone."""
    e = table()["refused"][stat]["evidence"]
    return f"{e['name']}: {e['why']}; PoB mods: {', '.join(e['mods']) or 'none'}"


def build_table(result, source):
    return {"schema": SCHEMA, "source": source, "templates": result["templates"],
            "refused": {s: {"reason": r["reason"], "evidence": r["evidence"]} for s, r in result["refused"].items()},
            "occurrences": result["occurrences"]}
