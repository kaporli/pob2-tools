"""Project the hit-damage supports and scale damage ranges with them."""
from __future__ import annotations

import re
from fractions import Fraction

from .weapons import _field, _idx, _int, _row, _str, _table

__all__ = ["classify_v3", "project_supports", "scale", "stat_class", "survey_v3"]

_ELEMENTAL = ("fire", "cold", "lightning")


def _list(v, ctx):
    if not isinstance(v, (list, tuple)):
        raise ValueError(f"{ctx}: expected a list")
    return v


def _int_exact(v, ctx):
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{ctx}: expected integer, got {v!r}")
    return v


# Reasons by stat name for supports with a stat that is not modeled (survey labels).
_REASONS = (
    ("added damage", r"added_|_added|minimum_.*damage|maximum_.*damage"),
    ("gained or converted damage", r"gain_as|gained_as|to_gain|convert"),
    ("minion damage or stats", r"minion|command"),
    ("ailment or damage over time", r"over_time|ignite|poison|bleed|ailment|shock|freeze|chill|burn|"
                                    r"impale|wither|decay"),
    ("critical strikes", r"critical|crit"),
    ("speed or rate", r"speed|cooldown|interval|rate"),
    ("projectiles, chains or area", r"projectile|chain|fork|pierce|area_of_effect|radius"),
    ("conditional or scaled damage", r"damage|hit"),
)
_BASIC = (("weapons", "weapon restriction"),
          ("sets", "additional stat sets"), ("cost_types", "cost types"))
# Implicit flags that cannot change one hit's damage. Each only removes a side effect the replay
# does not model, or changes geometry. Anything else (triggers, totems, no_cost, sealed, curse
# zones, spectral arrows) changes how or whether the skill hits and stays refused.
_IMPLICIT_NEUTRAL = frozenset({
    "cannot_inflict_elemental_ailments",  # no elemental ailment application
    "never_ignite", "never_freeze", "cannot_cause_bleeding",  # same, one ailment each
    "wall_is_created_in_a_circle_instead",  # wall shape
    "cannot_break_armour",  # removes armour break, which the replay never applies
})
# Applied flag: the supported skill cannot crit. typed-hit/3 forces crit chance to 0.
_IMPLICIT_APPLIED = frozenset({"global_cannot_crit"})


# Ailment and damage-over-time stats change what a hit applies, not the hit itself.
# Stats that also name a hit, attack, spell, count or enemy state are not ignored.
_AILMENT = re.compile(r"poison|bleed|ignite|ailment|(?<!after)shock|freeze|chill|burn|over_time|_dot_")
_AILMENT_NOT = re.compile(r"hit_damage|hits?_and|attack|spell|per_|_vs_|against|while|_if_|enemies|consume|"
                          r"full_life|minion|gain|added|critical|crit|aftershock")


def _ailment(stat):
    return bool(_AILMENT.search(stat)) and not _AILMENT_NOT.search(stat)


# Geometry stats change the size of an area or a wall, not the damage of one hit (the geometry snapshot reads them).
_GEOMETRY = re.compile(r"^support_[a-z_]*area_of_effect_\+%(?:_final)?$|^wall_maximum_length_\+%$")


def _marker(name, usage=False):
    """Added skill types that cannot change one hit: Duration (duration scaling only), Cooldown
    (recovery only) and SupportedBy* (stacking markers). Anything else stays refused. Catalog v4: HasUsageCondition
    when the support declares its usage condition (`GATE`), which then gates its rows."""
    return name in ("Duration", "Cooldown") or name.startswith("SupportedBy") or (usage and name == "HasUsageCondition")


def _reason(stat):
    for label, pat in _REASONS:
        if re.search(pat, stat):
            return label
    return "other unmodeled stat"


def _expr(tokens, ctx):
    """Parse a postfix type list into operand nodes. Leftover operands are OR'd."""
    stack = []
    for tok in _list(tokens, ctx):
        if not isinstance(tok, str) or not tok:
            raise ValueError(f"{ctx}: bad token {tok!r}")
        if tok == "NOT":
            if not stack:
                raise ValueError(f"{ctx}: NOT without operand")
            stack.append(("NOT", stack.pop()))
        elif tok in ("AND", "OR"):
            if len(stack) < 2:
                raise ValueError(f"{ctx}: {tok} without two operands")
            b, a = stack.pop(), stack.pop()
            stack.append((tok, a, b))
        else:
            stack.append(("T", tok))
    return stack


def _holds(node, tags):
    op = node[0]
    if op == "T":
        return node[1] in tags
    if op == "NOT":
        return not _holds(node[1], tags)
    return (all if op == "AND" else any)(_holds(n, tags) for n in node[1:])


def _matches(allowed, excluded, tags, ctx):
    # An empty require list supports any skill.
    pos = _expr(allowed, ctx + ".allowed")
    excluded_hit = any(_holds(n, tags) for n in _expr(excluded, ctx + ".excluded"))
    return (not pos or any(_holds(n, tags) for n in pos)) and not excluded_hit


def _scan(rec, catalog="v3"):
    """Structural reasons shared by v2 and v3: (reasons, {level: (name, value) pairs}, stat ids of the support)."""
    reasons = [label for key, label in _BASIC if rec[key]]
    if any(i not in _IMPLICIT_NEUTRAL and i not in _IMPLICIT_APPLIED for i in rec["implicit"]):
        reasons.append("implicit stats")
    usage = catalog == "v4" and any(k == GATE for k, _ in rec["constants"])
    if any(not _marker(t, usage) for t in rec["added"]):
        reasons.append("added skill types")
    try:
        _expr(rec["allowed"], "allowed")
        _expr(rec["excluded"], "excluded")
    except ValueError as e:
        reasons.append(f"unparseable skill types ({e})")
    base = [tuple(p) for p in rec["constants"]]
    levels = {}
    ids = None
    for lv in rec["levels"]:
        pairs = base + [tuple(p) for p in lv["float_stats"] + lv["additional_stats"]]
        names = [k for k, _ in pairs]
        if len(set(names)) != len(names):
            reasons.append("duplicate stat")
        if ids not in (None, set(names)):
            reasons.append("stat set varies by level")
        ids = set(names)
        if lv["base_multiplier"] != 0:
            reasons.append("base multiplier")
        if any(isinstance(v, bool) or not isinstance(v, int) for _, v in pairs):
            reasons.append("non-integer stat value")
        levels[lv["level"]] = pairs
    if not levels:
        reasons.append("no levels")
    return reasons, levels, ids or set()


# v3 id grammar (client stat ids only). A stat id names its kind (`_+%` INC, `_+%_final` MORE,
# `minimum/maximum_added_<type>_damage`), the damage types in the words before `damage`, and conditions in the words
# after a marker (`vs`, `while`, `if`, `per`, ...). A word the grammar does not know makes it refuse.
_TYPE_WORDS = {"physical": ("physical",), "fire": ("fire",), "cold": ("cold",), "lightning": ("lightning",),
               "chaos": ("chaos",), "elemental": _ELEMENTAL}
_CONDITIONS = frozenset({"vs", "while", "if", "per", "against", "with", "after", "when", "from", "in", "for", "on",
                         "within", "at", "during", "each"})
# Scope words in front of `damage` may name a skill tag or be part of a gem name ("support_slow_cast_spell_damage"):
# the tag comes from the description text, and without it the id is refused.
_SCOPE = frozenset({"hit", "melee", "projectile", "area", "attack", "attacks", "spell", "hazard", "trap", "mine",
                    "totem", "skill", "skills", "weapon"})
# Words that make the stat something other than the supported skill's hit damage, speed, crit chance or accuracy.
_BLOCK = frozenset({"minion", "minions", "monster", "monsters", "enemy", "enemies", "taken", "over", "ailment",
                    "poison", "bleed", "bleeding", "ignite", "shock", "freeze", "chill", "stun", "pin", "poise",
                    "multiplier", "minimum", "maximum", "leech", "buff", "grant", "gain", "gained", "convert",
                    "thorns", "spirit", "cost", "cap", "max", "chance", "duration", "effect", "reload",
                    "cooldown", "movement", "life", "mana", "charge", "charges", "regen", "regeneration",
                    "radius", "count", "number", "projectiles", "armour", "evasion", "resistance", "resistances",
                    "non", "final"})
_AILMENT_WORDS = frozenset({"poison", "bleed", "bleeding", "ignite", "shock", "freeze", "chill"})
_SPEEDS = {"attack": ("Attack",), "cast": ("Cast",), "skill": ()}
_PENETRATE = re.compile(r"^(?:base_)?penetrate_(physical|fire|cold|lightning|chaos|elemental)_resistances?_%$")
_ADDED = re.compile(r"^(?P<head>.*?)(?P<part>minimum|maximum)_added_(?P<type>physical|fire|cold|lightning|chaos)_damage"
                    r"(?:_(?P<tail>.+))?$")
NO_GRAMMAR = "no id grammar"
# The description wording of every support stat ("Supported Skills deal ..."): not a condition.
_SUPPORTED = "for Supported Skills"
CATALOGS = ("v3", "v4")
# Catalog v4 (opt-in, v3 plus the admissions below). GATE: the usage condition stat of a support ("Supported Skills become
# usable after you have moved {0} metres"). It adds no row of its own: its wording becomes a `requires` entry on every row of the
# support, so the rows apply only when the caller declares that condition. RAMP: a damage stat whose description gives a
# distance ramp ("within 1 metre of you, scaling down to no bonus at 3.5 metres or further"): the row needs a declared distance.
GATE = "skill_unusable_until_moved_X_distance"
_GATE_TEXT = re.compile(r"after you have moved \{0\} metres?")
_RAMP_TEXT = re.compile(r"deal \{0\}% more \[(?P<tag>\w+)\] Damage to\s+enemies within (?P<near>[\d.]+) metres? of you,\s+"
                        r"scaling down to\s+no bonus at (?P<far>[\d.]+) metres or further")


class _Refuse(Exception):
    pass


def _peel(words):
    """(name words, damage types or None): the trailing run of type words, `and` allowed between two of them."""
    i, seen = len(words), []
    while i > 0:
        w = words[i - 1]
        if w in _TYPE_WORDS:
            seen.append(w)
            i -= 1
        elif w == "and" and seen and i >= 2 and words[i - 2] in _TYPE_WORDS:
            i -= 1
        else:
            break
    if not seen:
        return list(words), None
    return list(words[:i]), tuple(sorted({t for w in seen for t in _TYPE_WORDS[w]}))


def _condition(words, what):
    if not words:
        return []
    if words[0] not in _CONDITIONS:
        raise _Refuse(f"unrecognised words after {what}: {'_'.join(words)}")
    return ["_".join(words)]


def _grammar(stat):
    """{"name", "kind", "types", "scope", "tags", "requires", "part", "head"} for an id the grammar reads, else _Refuse."""
    tokens = stat.split("_")
    m = _ADDED.match(stat)
    if m:
        head = [w for w in m["head"].split("_") if w]
        if "buff" in head or "grant" in head:
            raise _Refuse("added damage granted through a buff")
        return {"name": "AddedDamage", "kind": "BASE", "types": (m["type"],), "scope": None, "tags": (),
                "requires": _condition(m["tail"].split("_") if m["tail"] else [], "added damage"),
                "part": m["part"], "head": head, "blocked": []}
    if "+%" not in tokens:
        p = _PENETRATE.match(stat)
        if p:
            return {"name": "Penetration", "kind": "PENETRATE", "types": tuple(sorted(_TYPE_WORDS[p[1]])), "scope": None,
                    "tags": (), "requires": [], "part": None, "head": [], "blocked": []}
        if "added" in tokens and "%" in tokens:
            raise _Refuse("percent of damage added (scaled)")
        raise _Refuse(NO_GRAMMAR)
    at = tokens.index("+%")
    pre, post = tokens[:at], tokens[at + 1:]
    final = bool(post) and post[0] == "final"
    requires = _condition(post[1:] if final else post, "the value")
    kind = "MORE" if final else "INC"
    tags = ()
    if pre[-2:-1] and pre[-1] == "speed" and pre[-2] in _SPEEDS:
        head, name, tags = pre[:-2], "Speed", _SPEEDS[pre[-2]]
    elif pre[-2:] in (["accuracy", "rating"], ["accurary", "rating"]):
        head, name = pre[:-2], "Accuracy"
    elif pre[-3:] == ["critical", "strike", "chance"]:
        head, name = pre[:-3], "CritChance"
    elif "damage" in pre:
        d = len(pre) - 1 - pre[::-1].index("damage")
        head, name = pre[:d], "Damage"
        requires = _condition(pre[d + 1:], "damage") + requires
    else:
        raise _Refuse(NO_GRAMMAR)
    if head[:1] in (["support"], ["base"]):
        head = head[1:]
    elif head:
        raise _Refuse("not a support-scoped stat id")
    types = None
    if name == "Damage":
        head, types = _peel(head)
    scope = head[-1] if name == "Damage" and head and head[-1] in _SCOPE else None
    # A blocked word makes the id refuse. The exceptions (`stat_class`), when the client text agrees with the id: an ailment word
    # in the id of a hit damage stat ("deadly_poison_hit_damage"), and a word of the support's own name ("nova_projectiles").
    return {"name": name, "kind": kind, "types": types, "scope": scope, "tags": tags, "requires": requires,
            "part": None, "head": head, "blocked": [w for w in head if w in _BLOCK]}


def _decimetres(text):
    """A metre count from the client text as whole tenths of a metre, or None when it is not one."""
    v = Fraction(text) * 10
    return int(v) if v.denominator == 1 else None


def _text_of(stat, client):
    entry = (client or {"text": {}})["text"].get(stat)
    # The client text writes a line break as the two characters backslash and n.
    return " ".join(v["text"].replace("\\n", " ") for v in entry["variants"]) if entry else ""


def gate_wording(value, client):
    """The condition of a usage gate stat with its value, in the client's words ("after you have moved 10 metres"), or None.
    The value is in tenths of a metre (the description divides it by ten)."""
    m = _GATE_TEXT.search(_text_of(GATE, client))
    if m is None or isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    whole, tenth = divmod(value, 10)
    return m.group(0).replace("{0}", str(whole) if not tenth else f"{whole}.{tenth}")


def ramp_of(stat, client):
    """(tag, near, far) of a distance ramp damage stat, distances in tenths of a metre, or None when the text is not one."""
    m = _RAMP_TEXT.search(_text_of(stat, client))
    if m is None:
        return None
    near, far = _decimetres(m["near"]), _decimetres(m["far"])
    return (m["tag"], near, far) if near is not None and far is not None and 0 <= near < far else None


def ramp_value(value, near, far, distance):
    """The value of a ramp stat at a distance (tenths of a metre): the full value up to `near`, none from `far`, a straight
    line between (the text says "scaling down": the line is a model choice), rounded half up to a whole percent."""
    if distance <= near:
        return value
    if distance >= far:
        return 0
    return int(Fraction(value * (far - distance), far - near) + Fraction(1, 2))


def _refused(stat, reason):
    return {"stat": stat, "status": "refused", "reason": reason}


def text_rows(stat, client):
    """(rows, state) of a stat's description text through the support lexicon: state is none, unreadable or read."""
    from . import client_stats
    entry = client["text"].get(stat)
    if not entry:
        return [], "none"
    r = client_stats.derive(stat, client["stats"].get(stat), entry, client_stats.lexicon(3))
    rows = client_stats.rows(stat, 1, "x", r) if r["templates"] else []
    if not rows or any(t["open"] for t in r["templates"]):
        return [], "unreadable"
    return rows, "read"


def _disagreement(g, rows):
    """Why the description rows and the id grammar differ, or "" when they agree."""
    names = [r["name"] for r in rows]
    if len({r["kind"] for r in rows}) != 1:
        return "text rows of different kinds"
    kind = rows[0]["kind"]
    if g["name"] == "Damage":
        if not all(n.endswith("Damage") for n in names):
            return f"text names {names[0]}"
    elif g["name"] == "Penetration":
        if not all(n.endswith("Penetration") for n in names):
            return f"text names {names[0]}"
    elif g["name"] == "AddedDamage":
        if "Added" not in names[0] and kind != "BASE":
            return f"text names {names[0]}"
        return ""
    elif names != [g["name"]]:
        return f"text names {names[0]}"
    if kind != g["kind"]:
        return f"text kind {kind} against id kind {g['kind']}"
    if g["name"] == "Damage":
        union = {t for r in rows for t in (r["damage_types"] or ())}
        if (tuple(sorted(union)) if union else None) != g["types"]:
            return f"text damage types {rows[0]['damage_types']} against id types {g['types']}"
    requires = [c for r in rows for c in r["requires"] if c != _SUPPORTED]
    if bool(requires) != bool(g["requires"]):
        return "text and id disagree on a condition"
    keywords = sorted({k for r in rows for k in r["keywords_required"]})
    weapons = sorted({w for r in rows for w in (r.get("weapon_class") or ())})
    if keywords or weapons:
        return f"text keyword or weapon {keywords or weapons}"
    tags = tuple(sorted({t for r in rows for t in r["tags_required"]}))
    if g["scope"] is None and tags != tuple(sorted(g["tags"])):
        return f"text tags {tags} against id tags {g['tags']}"
    if g["scope"] is not None and not tags:
        return "text has no scope for the id's scope word"
    return ""


def stat_class(stat, client=None, effect=None, catalog="v3"):
    """Classify one support stat id. status: modeled (name, kind, types, tags, requires, source), neutral, ignored or
    refused (reason). `client` is `client_stats.load()` output: when the stat has description text it must agree.
    `effect` is the support's effect id: without agreeing description text the words before the damage type or the keyword must be in its name, else
    they may be a scope or a condition (not read) and the stat is refused."""
    # Geometry-only ids are exempt from the text check: they size an area or a wall and never change one hit's damage, and
    # `wall_maximum_length_+%` has no description text. In this build: the 8 `support_*area_of_effect_+%[_final]` ids
    # (approaching_storms, concentrated_effect, corrupting_cry, echoing_cry, next_skill_used_from_readied_gains, spell_cascade,
    # upheaval, zerphis_legacy) and `wall_maximum_length_+%`.
    if _GEOMETRY.match(stat):
        return {"stat": stat, "status": "neutral"}
    if catalog == "v4" and stat == GATE:
        return {"stat": stat, "status": "gate"} if _GATE_TEXT.search(_text_of(stat, client)) else _refused(
            stat, "usage condition without readable description")
    if catalog == "v4":
        ramp = ramp_of(stat, client)
        if ramp is not None:
            return _ramp_class(stat, ramp)
    if _ailment(stat):
        return {"stat": stat, "status": "ignored"}
    try:
        g = _grammar(stat)
    except _Refuse as e:
        why = str(e)
        return _refused(stat, f"{why}: {_reason(stat)}" if why == NO_GRAMMAR else why)
    tags, text = g["tags"], "none"
    if client is not None:
        rows, text = text_rows(stat, client)
        if rows:
            diff = _disagreement(g, rows)
            if diff:
                return _refused(stat, f"text disagrees: {diff}")
            if g["scope"] is not None:
                tags = tuple(sorted({t for r in rows for t in r["tags_required"]}))
            text = "agrees"
    flat = re.sub(r"[^a-z]", "", effect.lower()) if effect else None
    if g["blocked"] and not (text == "agrees" and (
            (g["scope"] == "hit" and set(g["blocked"]) <= _AILMENT_WORDS)
            or (flat is not None and all(w in flat for w in g["blocked"])))):
        return _refused(stat, f"id word {g['blocked'][0]} (not the supported skill's hit)")
    if g["scope"] is not None and text != "agrees":
        return _refused(stat, f"scope word {g['scope']} without readable description")
    if g["name"] == "Damage" and g["scope"] is None and text != "agrees":
        return _refused(stat, "scope unknown without description text")
    if text != "agrees":
        unknown = [w for w in g["head"] if flat is not None and w not in flat]
        if unknown:
            return _refused(stat, f"id word {unknown[0]} is not in the gem name")
    return {"stat": stat, "status": "modeled", "name": g["name"], "kind": g["kind"], "part": g["part"],
            "types": g["types"], "tags": tuple(tags), "requires": g["requires"], "source": "grammar", "text": text}


def _ramp_class(stat, ramp):
    """A distance ramp damage stat (catalog v4): more damage of the text's tag, valued at a declared distance."""
    try:
        g = _grammar(stat)
    except _Refuse as e:
        return _refused(stat, str(e))
    tag, near, far = ramp
    if g["name"] != "Damage" or g["kind"] != "MORE" or g["types"] is not None or g["scope"] != tag.lower() or g["blocked"]:
        return _refused(stat, "distance ramp stat the id does not describe")
    return {"stat": stat, "status": "modeled", "name": "Damage", "kind": "MORE", "part": None, "types": None,
            "tags": (tag,), "requires": [], "source": "grammar", "text": "ramp", "ramp": {"near_dm": near, "far_dm": far}}


def classify_v3(rec, client=None, catalog="v3"):
    """v3 verdict of one support record: {"modeled", "reasons", "mods": {level: rows}, "neutral", "ignored",
    "classes": {stat: stat_class}}. A refused support has the reasons and no mods."""
    reasons, levels, ids = _scan(rec, catalog)
    classes = {k: stat_class(k, client, rec.get("id"), catalog) for k in sorted(ids)}
    reasons += list(dict.fromkeys(c["reason"] for c in classes.values() if c["status"] == "refused"))
    mods = [c for c in classes.values() if c["status"] == "modeled"]
    parts = {}
    for c in mods:
        if c["part"]:
            parts.setdefault((c["types"], tuple(c["requires"])), set()).add(c["part"])
    if any(p != {"minimum", "maximum"} for p in parts.values()):
        reasons.append("unpaired added damage")
    if levels and not mods:
        reasons.append("no modeled stat")
    if any((tuple(p) != (100, 100)) if catalog == "v3" else (p[1] != 100 or p[0] <= 0) for p in rec["cost_reservation"]):
        reasons.append("cost or reservation multiplier" if catalog == "v3" else "reservation multiplier")
    gates = [k for k, c in classes.items() if c["status"] == "gate"]
    out = {"modeled": not reasons, "reasons": list(dict.fromkeys(reasons)), "mods": {},
           "neutral": sorted(k for k, c in classes.items() if c["status"] == "neutral"),
           "ignored": sorted(k for k, c in classes.items() if c["status"] == "ignored"), "classes": classes}
    if catalog == "v4":
        out["gates"] = gates
    if not reasons:
        for lv, pairs in levels.items():
            gate = [w for k, v in pairs if k in gates for w in [gate_wording(v, client)] if w]
            if len(gate) != len(gates):
                out["modeled"] = False
                out["reasons"] = ["usage condition value unreadable"]
                out["mods"] = {}
                break
            out["mods"][lv] = [
                {"stat": k, "name": classes[k]["name"], "kind": classes[k]["kind"], "value": v,
                 "types": classes[k]["types"], "tags": list(classes[k]["tags"]),
                 "requires": list(classes[k]["requires"]) + gate, "part": classes[k]["part"],
                 "source": classes[k]["source"], **({"ramp": classes[k]["ramp"]} if "ramp" in classes[k] else {})}
                for k, v in sorted(pairs) if classes[k]["status"] == "modeled"]
    return out


def survey_v3(tables: dict, client=None, catalog="v3") -> dict:
    """{effect id: classify_v3 verdict plus effect_row and rec} for every support effect. An effect whose levels
    cannot be read is refused with the reason "unreadable levels"."""
    effects = _table(tables, "GrantedEffects")
    out = {}
    for er in range(len(effects)):
        ctx = f"GrantedEffects[{er}]"
        row = _row(effects, er, "GrantedEffects")
        if _field(row, "IsSupport", ctx) is not True:
            continue
        eid = _str(_field(row, "Id", ctx), ctx + ".Id")
        if eid in out:
            raise ValueError(f"duplicate effect {eid}")
        try:
            rec = _record(tables, er)
        except ValueError as e:
            out[eid] = {"effect_row": er, "modeled": False, "reasons": [f"unreadable levels ({e})"], "rec": None,
                        "classes": {}}
            continue
        out[eid] = {"effect_row": er, "rec": rec, **classify_v3(rec, client, catalog)}
    return out


def _project_v3(tables: dict, client=None, catalog="v3") -> list:
    out = []
    for eid, v in survey_v3(tables, client, catalog).items():
        if not v["modeled"]:
            continue
        rec = v["rec"]
        for lv in rec["levels"]:
            ms = v["mods"][lv["level"]]
            out.append({
                "effect_id": eid, "level": lv["level"], "effect_row": v["effect_row"], "level_row": lv["level_row"],
                "stat_level_row": lv["stat_level_row"], "required": sorted({t for m in ms for t in m["tags"]}),
                "allowed": rec["allowed"], "excluded": rec["excluded"], "added": rec["added"], "mods": ms,
                "neutral": v["neutral"], "ignored": v["ignored"], "implicit": sorted(rec["implicit"]),
                "cannot_crit": "global_cannot_crit" in rec["implicit"],
                **({"cost_pct": lv["cost_pct"], "gates": v["gates"]} if catalog == "v4" else {}),
            })
    return sorted(out, key=lambda d: (d["effect_id"], d["level"]))


def _pairs(stats, refs, values, ctx):
    refs, values = _list(refs, ctx), _list(values, ctx + " values")
    if len(refs) != len(values):
        raise ValueError(f"{ctx}: stat and value counts differ")
    return [[_str(_field(_row(stats, _idx(r, len(stats), ctx), "Stats"), "Id", "Stats"), "Stats.Id"), v]
            for r, v in zip(refs, values)]


def _record(tables, er):
    """Normalize one support effect and its levels into the shape `classify` reads."""
    effects = _table(tables, "GrantedEffects")
    row = effects[er]
    ctx = f"GrantedEffects[{er}]"
    types = _table(tables, "ActiveSkillType")
    stats = _table(tables, "Stats")

    def names(key):
        return [_str(_field(_row(types, _idx(r, len(types), f"{ctx}.{key}"), "ActiveSkillType"), "Id",
                            "ActiveSkillType"), "ActiveSkillType.Id")
                for r in _list(_field(row, key, ctx), f"{ctx}.{key}")]

    sets = _table(tables, "GrantedEffectStatSets")
    stat_set = _idx(_field(row, "StatSet", ctx), len(sets), ctx + ".StatSet")
    srow = _row(sets, stat_set, "GrantedEffectStatSets")
    sctx = f"GrantedEffectStatSets[{stat_set}]"
    rec = {
        "id": row["Id"], "allowed": names("AllowedActiveSkillTypes"), "excluded": names("ExcludedActiveSkillTypes"),
        "added": names("AddedActiveSkillTypes") + names("AddedMinionActiveSkillTypes"),
        "weapons": _list(_field(row, "SupportWeaponRestrictions", ctx), ctx),
        "sets": _list(_field(row, "AdditionalStatSets", ctx), ctx),
        "cost_types": _list(_field(row, "CostTypes", ctx), ctx),
        "implicit": [_str(_field(_row(stats, _idx(r, len(stats), sctx + ".ImplicitStats"), "Stats"), "Id", "Stats"),
                          "Stats.Id") for r in _list(_field(srow, "ImplicitStats", sctx), sctx + ".ImplicitStats")],
        "constants": _pairs(stats, _field(srow, "ConstantStats", sctx), _field(srow, "ConstantStatsValues", sctx), sctx),
        "levels": [],
    }
    costs, seen = set(), set()
    per_level = _table(tables, "GrantedEffectsPerLevel")
    for i in range(len(per_level)):
        lctx = f"GrantedEffectsPerLevel[{i}]"
        lrow = _row(per_level, i, "GrantedEffectsPerLevel")
        if _idx(_field(lrow, "GrantedEffect", lctx), len(effects), lctx + ".GrantedEffect") != er:
            continue
        level = _int(_field(lrow, "Level", lctx), lctx + ".Level")
        if level < 1 or level in seen:
            raise ValueError(f"{lctx}: invalid or duplicate level {level}")
        seen.add(level)
        cost = tuple(_int_exact(_field(lrow, k, lctx), f"{lctx}.{k}") for k in ("CostMultiplier", "ReservationMultiplier"))
        costs.add(cost)
        rec["levels"].append({"level": level, "level_row": i, "cost_pct": cost[0]})
    rec["cost_reservation"] = sorted(costs)
    stat_levels = _table(tables, "GrantedEffectStatSetsPerLevel")
    matches: dict = {}
    for i in range(len(stat_levels)):
        mctx = f"GrantedEffectStatSetsPerLevel[{i}]"
        mrow = _row(stat_levels, i, "GrantedEffectStatSetsPerLevel")
        if _int(_field(mrow, "StatSet", mctx), mctx + ".StatSet") == stat_set:
            matches.setdefault(_int(_field(mrow, "GemLevel", mctx), mctx + ".GemLevel"), []).append(i)
    for lv in rec["levels"]:
        hits = matches.get(lv["level"], [])
        if len(hits) != 1:
            raise ValueError(f"{rec['id']} level {lv['level']}: expected one stat level row, found {len(hits)}")
        mctx = f"GrantedEffectStatSetsPerLevel[{hits[0]}]"
        mrow = stat_levels[hits[0]]
        refs = _list(_field(mrow, "GrantedEffects", mctx), mctx)
        if [_idx(r, len(effects), mctx) for r in refs].count(er) != 1:
            raise ValueError(f"{mctx}: does not list effect row {er}")
        lv["stat_level_row"] = hits[0]
        lv["float_stats"] = _pairs(stats, _field(mrow, "FloatStats", mctx), _field(mrow, "BaseResolvedValues", mctx), mctx)
        lv["additional_stats"] = _pairs(stats, _field(mrow, "AdditionalStats", mctx),
                                        _field(mrow, "AdditionalStatsValues", mctx), mctx)
        lv["base_multiplier"] = _int_exact(_field(mrow, "BaseMultiplier", mctx), mctx + ".BaseMultiplier")
    return rec


def project_supports(tables: dict, catalog: str = "v3", client=None) -> list:
    """Entries of the support catalog (v3). `client` is `client_stats.load_support()` output: the support rows come from the
    client stat text. The v1 and v2 catalogs (a hand table) are retired and refused."""
    if catalog in ("v1", "v2"):
        raise ValueError(f"support catalog {catalog} is retired: its stat table was hand-written; use catalog 'v3' "
                         "(support rows read from the client stat text)")
    if catalog in CATALOGS:
        return _project_v3(tables, client, catalog)
    raise ValueError(f"unknown support catalog {catalog!r}")


def _used(entry):
    """Skill types an entry filters on."""
    names = {n for n in entry["allowed"] + entry["excluded"] if n not in ("AND", "OR", "NOT")}
    return names | set(entry["required"])


def is_v3(entry):
    """A v3 entry: its mods carry their own name, kind, types, tags and requires (stat id grammar and client text)."""
    ms = entry.get("mods")
    return isinstance(ms, list) and bool(ms) and all(isinstance(m, dict) and "name" in m for m in ms)


def game_requires(entries, client):
    """{stat id: tuple of the game's own condition words} for the v3 support stats that carry a `requires`.

    The v3 entry keeps the stat id words (`vs_immobilised_enemies`). The stat's client description says the same condition in
    the game's words ("against Immobilised Enemies"), which is what a caller's lexicon conditions hold: this reads them with
    `client_stats.derive` (`client` is `client_stats.load_support()` output). Each id condition is paired with the description
    condition of the same content (`_same_condition`: same words once `against` reads as `vs` and articles are dropped), by
    content and not by position. A stat where any id condition has no such partner, or more than one, keeps its id words:
    it is left out of the result."""
    from . import client_stats
    out = {}
    for entry in entries:
        if not is_v3(entry):
            continue
        for m in entry["mods"]:
            stat = m["stat"]
            if not m["requires"] or stat in out or stat not in client["text"]:
                continue
            derived = client_stats.derive(stat, client["stats"].get(stat), client["text"].get(stat), client_stats.lexicon(3))
            words = [r for r in derived["requires"] if r != _SUPPORTED]
            paired = [[w for w in words if _same_condition(r, w)] for r in m["requires"]]
            if derived["templates"] and all(len(p) == 1 for p in paired):
                out[stat] = tuple(p[0] for p in paired)
    return out


def _condition_words(text):
    """Lowercase words of a condition with articles dropped and `against` read as `vs`."""
    return [("vs" if w == "against" else w) for w in re.split(r"[\s_]+", text.lower()) if w and w not in ("a", "an", "the")]


def _same_condition(id_words, game_words):
    """A v3 id condition (`vs_immobilised_enemies`) and a description condition (`against Immobilised enemies`) say the same."""
    return _condition_words(id_words) == _condition_words(game_words)


def v3_rows(key, entry, wording=None, distance_dm=None):
    """Modifier rows (the shape of `combat.modifiers` rows, source `support:<effect id>`) of a v3 entry. Damage rows are
    split per type name (Damage, ElementalDamage or <Type>Damage); added damage becomes <Type>Min and <Type>Max BASE rows;
    `requires` are the id words with spaces (not the game's wording) unless `wording` ({stat id: game words}, from
    `game_requires`) names the stat. A distance ramp stat (catalog v4) takes its value at `distance_dm` (tenths of a metre,
    `ramp_value`) and is unapplied, with its reason, when no distance is declared. A row's scope tags and conditions are the character model's to judge
    (`modifiers.bucket`)."""
    eid = key[0]
    out = []
    for m in entry["mods"]:
        base = {"source": f"support:{eid}", "stat": m["stat"], "kind": m["kind"], "value": m["value"],
                "keywords_required": (), "requires": (tuple(wording[m["stat"]]) if wording and m["stat"] in wording
                             else tuple(r.replace("_", " ") for r in m["requires"])),
                "tags_required": tuple(sorted(m["tags"]))}
        types = tuple(m["types"]) if m["types"] else None
        if "ramp" in m:
            if distance_dm is None:
                base["unapplied"] = "distance not declared"
            else:
                base["value"] = ramp_value(m["value"], m["ramp"]["near_dm"], m["ramp"]["far_dm"], distance_dm)
        if m["name"] == "Damage":
            if types is None:
                out.append({**base, "name": "Damage", "damage_types": None})
            elif set(types) == set(_ELEMENTAL):
                out.append({**base, "name": "ElementalDamage", "damage_types": _ELEMENTAL})
            else:
                out += [{**base, "name": t.capitalize() + "Damage", "damage_types": (t,)} for t in types]
        elif m["name"] == "AddedDamage":
            end = "Min" if m["part"] == "minimum" else "Max"
            out += [{**base, "name": t.capitalize() + end, "damage_types": (t,)} for t in types]
        else:
            out.append({**base, "name": m["name"], "damage_types": types})
    return out


def _mods(key, entry, tags, scope=None):
    """Check an index entry against the skill: the support's rows go through the character model (`v3_rows`), only the skill
    match is checked here. An entry that is not a v3 entry (a v1 or v2 table entry) is refused."""
    eid = entry.get("effect_id")
    if (eid, entry.get("level")) != key:
        raise ValueError(f"malformed index entry for {key}")
    if not is_v3(entry):
        raise ValueError(f"{eid}: support entry of the retired v1 or v2 catalog; recapture the damage snapshot with support "
                         "catalog v3")
    if not _matches(entry.get("allowed"), entry.get("excluded"), tags, str(key)):
        raise ValueError(f"{eid} does not support this skill")
    return []


def _typed(entries, name):
    """(value, types) pairs: types None means every damage type."""
    out = []
    for n, e in enumerate(entries):
        if not isinstance(e, tuple) or len(e) != 2 or not (
                e[1] is None or (isinstance(e[1], tuple) and all(isinstance(t, str) for t in e[1]))):
            raise ValueError(f"{name}[{n}]: expected (value, types)")
        out.append((_int_exact(e[0], f"{name}[{n}]"), e[1]))
    return out


def scale(ranges: dict, tags: set, selected: tuple, index: dict, *,
          increased: tuple = (), more: tuple = (), scope: set | None = None) -> dict:
    """Apply summed increased once, then each more multiplier separately, by damage type.

    ``tags`` are the skill's types. ``scope`` (typed-hit/5) are the hit's own flags: rows needing a tag
    outside it are skipped instead of refusing the skill. ``ranges`` ends are non-negative ints or Fractions (typed-hit/5 conversion). ``increased`` entries are ints (all types) or (value, types) pairs; ``more`` entries are
    (value, types) pairs, applied after the supports' own more multipliers.
    """
    if type(selected) is not tuple or type(increased) is not tuple or type(more) is not tuple:
        raise ValueError("expected modifier tuples")
    total = 100
    typed_inc = _typed([v for v in increased if isinstance(v, tuple)], "increased")
    for n, v in enumerate(increased):
        if not isinstance(v, tuple):
            total += _int_exact(v, f"increased[{n}]")
    if total < 0:
        raise ValueError("increased total below -100")
    extra_more = _typed(more, "more")
    base = {}
    for name, rng in ranges.items():
        if not isinstance(name, str) or not isinstance(rng, tuple) or len(rng) != 2:
            raise ValueError(f"range {name!r}: expected (min, max) tuple")
        lo, hi = (v if isinstance(v, Fraction) and v >= 0 else _int(v, f"range {name}") for v in rng)  # converted ranges are exact
        if hi < lo:
            raise ValueError(f"range {name}: invalid {lo}..{hi}")
        base[name] = (lo, hi)
    seen = set()
    mods = []
    added, used = {}, {}
    for key in selected:
        if not isinstance(key, tuple) or len(key) != 2:
            raise ValueError(f"selected entry {key!r}: expected (effect_id, level)")
        if not isinstance(key[0], str) or type(key[1]) is not int or key[1] < 1:
            raise ValueError("invalid support identity")
        if key[0] in seen:
            raise ValueError(f"duplicate selected {key}")
        seen.add(key[0])
        entry = index.get(key)
        if entry is None:
            raise ValueError(f"unresolved support {key}")
        mods += _mods(key, entry, tags, scope)
        added[key[0]] = set(entry.get("added", ()))
        used[key[0]] = _used(entry)
    for a, types in added.items():
        if any(types & u for b, u in used.items() if b != a):
            raise ValueError(f"{a} adds a skill type that another selected support filters on")
    out = {}
    for name, (lo, hi) in base.items():
        sub = (total + sum(v for kind, types, v in mods if kind == "INC" and (types is None or name in types))
               + sum(v for v, types in typed_inc if types is None or name in types))
        if sub < 0:
            raise ValueError("increased total below -100")
        lo, hi = lo * Fraction(sub, 100), hi * Fraction(sub, 100)
        for kind, types, v in mods:
            if kind == "MORE" and (types is None or name in types):
                more = Fraction(100 + v, 100)
                if more <= 0:
                    raise ValueError("invalid support multiplier")
                lo, hi = lo * more, hi * more
        for v, types in extra_more:
            if types is None or name in types:
                if v <= -100:
                    raise ValueError("invalid more multiplier")
                lo, hi = lo * Fraction(100 + v, 100), hi * Fraction(100 + v, 100)
        out[name] = (lo, hi)
    return out
