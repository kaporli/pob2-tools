"""Project the hit-damage supports and scale damage ranges with them."""
from __future__ import annotations

import re
from fractions import Fraction

from .weapons import _field, _idx, _int, _row, _str, _table

__all__ = ["classify", "classify_v3", "project_supports", "scale", "stat_class", "survey_v3"]

# v1 catalog: the two supports of typed-hit/1.
_SPECS = {
    "SupportElementalFocusPlayer": (("Hit",), "support_gem_elemental_damage_+%_final"),
    "SupportControlledDestructionPlayer": (
        ("Hit", "Spell"), "support_controlled_destruction_spell_damage_+%_final"),
}
_ELEMENTAL = ("fire", "cold", "lightning")
# v2 stat table: stat id -> (kind, damage types or None for all, required skill tags).
# Mirrors PoB's statMap for unconditional MORE and INC damage modifiers.
_STATS = {
    "support_gem_elemental_damage_+%_final": ("MORE", _ELEMENTAL, ()),
    "support_controlled_destruction_spell_damage_+%_final": ("MORE", None, ("Hit",)),
    "support_steel_infusion_elemental_damage_+%_final": ("MORE", _ELEMENTAL, ()),
    "support_attack_skills_elemental_damage_+%_final": ("MORE", _ELEMENTAL, ("Attack",)),
    "support_melee_physical_damage_+%_final": ("MORE", ("physical",), ("Melee",)),
    "support_cold_and_fire_damage_+%_final": ("MORE", ("cold", "fire"), ()),
    "support_cold_and_lightning_damage_+%_final": ("MORE", ("cold", "lightning"), ()),
    "support_fire_and_lightning_damage_+%_final": ("MORE", ("fire", "lightning"), ()),
    "support_area_concentrate_area_damage_+%_final": ("MORE", None, ("Area",)),
    "support_advancing_assault_projectile_damage_+%_final": ("MORE", None, ("Projectile",)),
    "support_retreating_assault_melee_damage_+%_final": ("MORE", None, ("Melee",)),
    "support_additional_fissures_damage_+%_final": ("MORE", None, ("Hit",)),
    "support_deadly_poison_hit_damage_+%_final": ("MORE", None, ("Hit",)),
    "support_deep_cuts_hit_damage_+%_final": ("MORE", None, ("Hit",)),
    "support_stronger_ignites_hit_damage_+%_final": ("MORE", None, ("Hit",)),
    "support_auto_shotgun_damage_+%_final": ("MORE", None, ()),
    "support_deliberation_damage_+%_final": ("MORE", None, ()),
    "support_hourglass_damage_+%_final": ("MORE", None, ()),
    "support_multiple_damage_+%_final": ("MORE", None, ()),
    "support_nova_projectiles_damage_+%_final": ("MORE", None, ()),
    "support_slow_cast_spell_damage_+%_final": ("MORE", None, ()),
    "support_spell_cascade_damage_+%_final": ("MORE", None, ()),
    "support_sunblast_hazard_hazard_damage_+%_final": ("MORE", None, ()),
    "support_wall_fortress_hit_damage_+%_final": ("MORE", None, ()),
    "trigger_meta_gem_damage_+%_final": ("MORE", None, ()),
    "damage_+%": ("INC", None, ()),
}
# Stats that do not change the damage of one hit.
_NEUTRAL = frozenset({
    "support_melee_physical_damage_attack_speed_+%_final",
    "support_concentrated_effect_skill_area_of_effect_+%_final",
    "wall_maximum_length_+%",
})
_EFFECT_EMPTY = ("ExcludedActiveSkillTypes", "AddedActiveSkillTypes", "AddedMinionActiveSkillTypes",
                 "SupportWeaponRestrictions", "AdditionalStatSets", "CostTypes")
_LEVEL_EMPTY = ("FloatStats", "BaseResolvedValues", "AdditionalStats", "AdditionalStatsValues")


def _list(v, ctx):
    if not isinstance(v, (list, tuple)):
        raise ValueError(f"{ctx}: expected a list")
    return v


def _int_exact(v, ctx):
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{ctx}: expected integer, got {v!r}")
    return v


def _empty(row, key, ctx):
    if _list(_field(row, key, ctx), f"{ctx}.{key}"):
        raise ValueError(f"{ctx}.{key}: must be empty")


def _effect(tables, name, i, row, tags, stat_id):
    ctx = f"GrantedEffects[{i}]"
    if _field(row, "IsSupport", ctx) is not True:
        raise ValueError(f"{ctx}: IsSupport must be true")
    for key in _EFFECT_EMPTY:
        _empty(row, key, ctx)
    types = _table(tables, "ActiveSkillType")
    raw = [_str(_field(_row(types, _idx(r, len(types), ctx + ".AllowedActiveSkillTypes"), "ActiveSkillType"),
                       "Id", "ActiveSkillType"), "ActiveSkillType.Id")
           for r in _list(_field(row, "AllowedActiveSkillTypes", ctx), ctx + ".AllowedActiveSkillTypes")]
    if tuple(raw) != tags + (("AND",) if len(tags) > 1 else ()):
        raise ValueError(f"{ctx}: unexpected AllowedActiveSkillTypes {raw}")
    sets = _table(tables, "GrantedEffectStatSets")
    stat_set = _idx(_field(row, "StatSet", ctx), len(sets), ctx + ".StatSet")
    sctx = f"GrantedEffectStatSets[{stat_set}]"
    srow = _row(sets, stat_set, "GrantedEffectStatSets")
    stats = _table(tables, "Stats")
    cs = _list(_field(srow, "ConstantStats", sctx), sctx + ".ConstantStats")
    vals = _list(_field(srow, "ConstantStatsValues", sctx), sctx + ".ConstantStatsValues")
    if len(cs) != 1 or len(vals) != 1:
        raise ValueError(f"{sctx}: expected exactly one constant stat")
    sid = _str(_field(_row(stats, _idx(cs[0], len(stats), sctx), "Stats"), "Id", "Stats"), "Stats.Id")
    if sid != stat_id:
        raise ValueError(f"{sctx}: stat {sid} does not match {stat_id}")
    return stat_set, _int_exact(vals[0], sctx + ".ConstantStatsValues")


def _project_v1(tables: dict) -> list:
    effects = _table(tables, "GrantedEffects")
    rows: dict = {}
    for i in range(len(effects)):
        eid = _field(_row(effects, i, "GrantedEffects"), "Id", f"GrantedEffects[{i}]")
        if eid in _SPECS:
            if eid in rows:
                raise ValueError(f"duplicate effect {eid}")
            rows[eid] = i
    info = {}
    for eid, (tags, stat_id) in _SPECS.items():
        if eid not in rows:
            raise ValueError(f"unresolved effect {eid}")
        info[eid] = _effect(tables, eid, rows[eid], effects[rows[eid]], tags, stat_id)
    by_row = {v: k for k, v in rows.items()}

    levels = _table(tables, "GrantedEffectsPerLevel")
    found: dict = {}
    for i in range(len(levels)):
        ctx = f"GrantedEffectsPerLevel[{i}]"
        row = _row(levels, i, "GrantedEffectsPerLevel")
        er = _idx(_field(row, "GrantedEffect", ctx), len(effects), ctx + ".GrantedEffect")
        level = _int(_field(row, "Level", ctx), ctx + ".Level")
        if er not in by_row:
            continue
        if level < 1:
            raise ValueError(f"{ctx}: level must be positive")
        for key in ("CostMultiplier", "ReservationMultiplier"):
            if _int_exact(_field(row, key, ctx), f"{ctx}.{key}") != 100:
                raise ValueError(f"{ctx}.{key}: expected 100")
        if (er, level) in found:
            raise ValueError(f"duplicate level {level} for {by_row[er]}")
        found[(er, level)] = i
    for eid, er in rows.items():
        if not any(k[0] == er for k in found):
            raise ValueError(f"no levels for {eid}")

    stat_levels = _table(tables, "GrantedEffectStatSetsPerLevel")
    matches: dict = {}
    for i in range(len(stat_levels)):
        ctx = f"GrantedEffectStatSetsPerLevel[{i}]"
        row = _row(stat_levels, i, "GrantedEffectStatSetsPerLevel")
        key = (_int(_field(row, "StatSet", ctx), ctx + ".StatSet"),
               _int(_field(row, "GemLevel", ctx), ctx + ".GemLevel"))
        matches.setdefault(key, []).append(i)

    out = []
    for (er, level), level_row in found.items():
        eid = by_row[er]
        stat_set, percent = info[eid]
        hits = matches.get((stat_set, level), [])
        if len(hits) != 1:
            raise ValueError(f"{eid} level {level}: expected one stat level row, found {len(hits)}")
        ctx = f"GrantedEffectStatSetsPerLevel[{hits[0]}]"
        srow = stat_levels[hits[0]]
        refs = _list(_field(srow, "GrantedEffects", ctx), ctx + ".GrantedEffects")
        if [_idx(ref, len(effects), ctx) for ref in refs].count(er) != 1:
            raise ValueError(f"{ctx}: does not list effect row {er}")
        for key in _LEVEL_EMPTY:
            _empty(srow, key, ctx)
        if _int_exact(_field(srow, "BaseMultiplier", ctx), ctx + ".BaseMultiplier") != 0:
            raise ValueError(f"{ctx}.BaseMultiplier: expected 0")
        tags, stat_id = _SPECS[eid]
        out.append({
            "effect_id": eid, "level": level, "effect_row": er, "level_row": found[(er, level)],
            "stat_level_row": hits[0], "required": sorted(tags), "stat_id": stat_id, "percent": percent,
        })
    return sorted(out, key=lambda d: (d["effect_id"], d["level"]))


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


def _marker(name):
    """Added skill types that cannot change one hit: Duration (duration scaling only), Cooldown
    (recovery only) and SupportedBy* (stacking markers). Anything else stays refused."""
    return name in ("Duration", "Cooldown") or name.startswith("SupportedBy")


def _reason(stat):
    for label, pat in _REASONS:
        if re.search(pat, stat):
            return label
    return "other unmodeled stat"


def _expr(tokens, ctx):
    """Parse a postfix type list into operand nodes. Leftover operands are OR'd (PoB CalcTools.lua:99-103)."""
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
    # PoB CalcTools.lua:132 (2e216b1): an empty require list supports any skill.
    pos = _expr(allowed, ctx + ".allowed")
    excluded_hit = any(_holds(n, tags) for n in _expr(excluded, ctx + ".excluded"))
    return (not pos or any(_holds(n, tags) for n in pos)) and not excluded_hit


def _scan(rec):
    """Structural reasons shared by v2 and v3: (reasons, {level: (name, value) pairs}, stat ids of the support)."""
    reasons = [label for key, label in _BASIC if rec[key]]
    if any(i not in _IMPLICIT_NEUTRAL and i not in _IMPLICIT_APPLIED for i in rec["implicit"]):
        reasons.append("implicit stats")
    if any(not _marker(t) for t in rec["added"]):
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


def classify(rec):
    """Return ({level: mods}, neutral ids, ignored ids) for a modeled support, else (None, reasons, [])."""
    reasons, levels, ids = _scan(rec)
    reasons += sorted({_reason(k) for k in ids if k not in _STATS and k not in _NEUTRAL and not _ailment(k)})
    if levels and not any(k in _STATS for k in ids):
        reasons.append("no modeled damage stat")
    if any(tuple(p) != (100, 100) for p in rec["cost_reservation"]):
        reasons.append("cost or reservation multiplier")
    if reasons:
        return None, list(dict.fromkeys(reasons)), []
    mods = {lv: [{"stat": k, "kind": _STATS[k][0], "value": v} for k, v in sorted(pairs) if k in _STATS]
            for lv, pairs in levels.items()}
    return mods, sorted(k for k in ids if k in _NEUTRAL), sorted(k for k in ids if k not in _STATS and _ailment(k))


# v3 id grammar (client stat ids only; no PoB). A stat id names its kind (`_+%` INC, `_+%_final` MORE,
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
_SPEEDS = {"attack": ("Attack",), "cast": ("Cast",), "skill": ()}
_PENETRATE = re.compile(r"^(?:base_)?penetrate_(physical|fire|cold|lightning|chaos|elemental)_resistances?_%$")
_ADDED = re.compile(r"^(?P<head>.*?)(?P<part>minimum|maximum)_added_(?P<type>physical|fire|cold|lightning|chaos)_damage"
                    r"(?:_(?P<tail>.+))?$")
NO_GRAMMAR = "no id grammar"
# The description wording of every support stat ("Supported Skills deal ..."): not a condition.
_SUPPORTED = "for Supported Skills"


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
                "part": m["part"], "head": head}
    if "+%" not in tokens:
        p = _PENETRATE.match(stat)
        if p:
            return {"name": "Penetration", "kind": "PENETRATE", "types": tuple(sorted(_TYPE_WORDS[p[1]])), "scope": None,
                    "tags": (), "requires": [], "part": None, "head": []}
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
    bad = [w for w in head if w in _BLOCK]
    if bad:
        raise _Refuse(f"id word {bad[0]} (not the supported skill's hit)")
    return {"name": name, "kind": kind, "types": types, "scope": scope, "tags": tags, "requires": requires,
            "part": None, "head": head}


def _refused(stat, reason):
    return {"stat": stat, "status": "refused", "reason": reason}


def _text_rows(stat, client):
    """(row, state) of a stat's description text: state is none, unreadable or read."""
    from . import client_stats
    entry = client["text"].get(stat)
    if not entry:
        return None, "none"
    r = client_stats.derive(stat, client["stats"].get(stat), entry)
    rows = client_stats.rows(stat, 1, "x", r) if r["templates"] else []
    if len(rows) != 1 or any(t["open"] for t in r["templates"]):
        return None, "unreadable"
    return rows[0], "read"


def _disagreement(g, row):
    """Why the description row and the id grammar differ, or "" when they agree."""
    name = row["name"]
    if g["name"] == "Damage":
        if not name.endswith("Damage"):
            return f"text names {name}"
    elif g["name"] == "Penetration":
        if not name.endswith("Penetration"):
            return f"text names {name}"
    elif g["name"] == "AddedDamage":
        if "Added" not in name and row["kind"] != "BASE":
            return f"text names {name}"
        return ""
    elif name != g["name"]:
        return f"text names {name}"
    if row["kind"] != g["kind"]:
        return f"text kind {row['kind']} against id kind {g['kind']}"
    if g["name"] == "Damage" and (tuple(sorted(row["damage_types"])) if row["damage_types"] else None) != g["types"]:
        return f"text damage types {row['damage_types']} against id types {g['types']}"
    if bool([r for r in row["requires"] if r != _SUPPORTED]) != bool(g["requires"]):
        return "text and id disagree on a condition"
    if row["keywords_required"] or row.get("weapon_class"):
        return f"text keyword or weapon {row['keywords_required'] or row['weapon_class']}"
    if g["scope"] is None and tuple(sorted(row["tags_required"])) != tuple(sorted(g["tags"])):
        return f"text tags {row['tags_required']} against id tags {g['tags']}"
    if g["scope"] is not None and not row["tags_required"]:
        return "text has no scope for the id's scope word"
    return ""


def stat_class(stat, client=None, effect=None):
    """Classify one support stat id. status: modeled (name, kind, types, tags, requires, source), neutral, ignored or
    refused (reason). `client` is `client_stats.load()` output: when the stat has description text it must agree.
    `effect` is the support's effect id: the words before the damage type or the keyword must be in its name, else
    they may be a scope or a condition (not read) and the stat is refused."""
    if stat in _STATS:
        kind, types, tags = _STATS[stat]
        return {"stat": stat, "status": "modeled", "name": "Damage", "kind": kind, "part": None,
                "types": tuple(sorted(types)) if types else None, "tags": tuple(tags), "requires": [],
                "source": "table", "text": "not read"}
    if stat in _NEUTRAL:
        return {"stat": stat, "status": "neutral"}
    if _ailment(stat):
        return {"stat": stat, "status": "ignored"}
    try:
        g = _grammar(stat)
    except _Refuse as e:
        why = str(e)
        return _refused(stat, f"{why}: {_reason(stat)}" if why == NO_GRAMMAR else why)
    tags, text = g["tags"], "none"
    if client is not None:
        row, text = _text_rows(stat, client)
        if row is not None:
            diff = _disagreement(g, row)
            if diff:
                return _refused(stat, f"text disagrees: {diff}")
            if g["scope"] is not None:
                tags = tuple(sorted(row["tags_required"]))
            text = "agrees"
    if g["scope"] is not None and text != "agrees":
        return _refused(stat, f"scope word {g['scope']} without readable description")
    if g["name"] == "Damage" and g["scope"] is None and text != "agrees":
        return _refused(stat, "scope unknown without description text")
    flat = re.sub(r"[^a-z]", "", effect.lower()) if effect else None
    unknown = [w for w in g["head"] if flat is not None and w not in flat and not (w == g["scope"] and text == "agrees")]
    if unknown:
        return _refused(stat, f"id word {unknown[0]} is not in the gem name")
    return {"stat": stat, "status": "modeled", "name": g["name"], "kind": g["kind"], "part": g["part"],
            "types": g["types"], "tags": tuple(tags), "requires": g["requires"], "source": "grammar", "text": text}


def classify_v3(rec, client=None):
    """v3 verdict of one support record: {"modeled", "reasons", "mods": {level: rows}, "neutral", "ignored",
    "classes": {stat: stat_class}}. A refused support has the reasons and no mods."""
    reasons, levels, ids = _scan(rec)
    classes = {k: stat_class(k, client, rec.get("id")) for k in sorted(ids)}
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
    if any(tuple(p) != (100, 100) for p in rec["cost_reservation"]):
        reasons.append("cost or reservation multiplier")
    out = {"modeled": not reasons, "reasons": list(dict.fromkeys(reasons)), "mods": {},
           "neutral": sorted(k for k, c in classes.items() if c["status"] == "neutral"),
           "ignored": sorted(k for k, c in classes.items() if c["status"] == "ignored"), "classes": classes}
    if not reasons:
        for lv, pairs in levels.items():
            out["mods"][lv] = [
                {"stat": k, "name": classes[k]["name"], "kind": classes[k]["kind"], "value": v,
                 "types": classes[k]["types"], "tags": list(classes[k]["tags"]),
                 "requires": list(classes[k]["requires"]), "part": classes[k]["part"],
                 "source": classes[k]["source"]}
                for k, v in sorted(pairs) if classes[k]["status"] == "modeled"]
    return out


def survey_v3(tables: dict, client=None) -> dict:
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
        out[eid] = {"effect_row": er, "rec": rec, **classify_v3(rec, client)}
    return out


def _project_v3(tables: dict, client=None) -> list:
    out = []
    for eid, v in survey_v3(tables, client).items():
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
        costs.add(tuple(_int_exact(_field(lrow, k, lctx), f"{lctx}.{k}")
                        for k in ("CostMultiplier", "ReservationMultiplier")))
        rec["levels"].append({"level": level, "level_row": i})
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


def _may_model(tables, er):
    """True unless the effect's constant stats are readable and none is a modeled stat."""
    try:
        row = tables["GrantedEffects"][er]
        srow = tables["GrantedEffectStatSets"][row["StatSet"]]
        ids = [p[0] for p in _pairs(tables["Stats"], srow["ConstantStats"], srow["ConstantStatsValues"], "stats")]
    except (ValueError, KeyError, IndexError, TypeError):
        return False
    return any(k in _STATS for k in ids)


def _project_v2(tables: dict) -> list:
    effects = _table(tables, "GrantedEffects")
    out, ids = [], set()
    for er in range(len(effects)):
        ctx = f"GrantedEffects[{er}]"
        row = _row(effects, er, "GrantedEffects")
        if _field(row, "IsSupport", ctx) is not True:
            continue
        eid = _str(_field(row, "Id", ctx), ctx + ".Id")
        if eid in ids:
            raise ValueError(f"duplicate effect {eid}")
        ids.add(eid)
        try:
            rec = _record(tables, er)
        except ValueError:
            if _may_model(tables, er):
                raise
            continue  # unreadable support that cannot be modeled
        mods, neutral, ignored = classify(rec)
        if mods is None:
            continue
        for lv in rec["levels"]:
            ms = mods[lv["level"]]
            out.append({
                "effect_id": eid, "level": lv["level"], "effect_row": er, "level_row": lv["level_row"],
                "stat_level_row": lv["stat_level_row"],
                "required": sorted({t for m in ms for t in _STATS[m["stat"]][2]}),
                "allowed": rec["allowed"], "excluded": rec["excluded"], "added": rec["added"], "mods": ms, "neutral": neutral, "ignored": ignored,
                "implicit": sorted(rec["implicit"]), "cannot_crit": "global_cannot_crit" in rec["implicit"],
            })
    return sorted(out, key=lambda d: (d["effect_id"], d["level"]))


def project_supports(tables: dict, catalog: str = "v1", client=None) -> list:
    """Entries of the support catalog. `client` (`client_stats.load()` output) is read by v3 only."""
    if catalog == "v1":
        return _project_v1(tables)
    if catalog == "v2":
        return _project_v2(tables)
    if catalog == "v3":
        return _project_v3(tables, client)
    raise ValueError(f"unknown support catalog {catalog!r}")


def _used(entry):
    """Skill types an entry filters on."""
    names = {n for n in entry["allowed"] + entry["excluded"] if n not in ("AND", "OR", "NOT")}
    return names | set(entry["required"])


def is_v3(entry):
    """A v3 entry: its mods carry their own name, kind, types, tags and requires (the id grammar), not a `_STATS` stat."""
    ms = entry.get("mods")
    return isinstance(ms, list) and bool(ms) and all(isinstance(m, dict) and "name" in m for m in ms)


def game_requires(entries, client):
    """{stat id: tuple of the game's own condition words} for the v3 support stats that carry a `requires`.

    The v3 entry keeps the stat id words (`vs_immobilised_enemies`). The stat's client description says the same condition in
    the game's words ("against Immobilised Enemies"), which is what a caller's lexicon conditions hold: this reads them with
    `client_stats.derive` (`client` is `client_stats.load()` output). Each id condition is paired with the description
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
            derived = client_stats.derive(stat, client["stats"].get(stat), client["text"].get(stat))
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


def v3_rows(key, entry, wording=None):
    """Modifier rows (the shape of `combat.modifiers` rows, source `support:<effect id>`) of a v3 entry. Damage rows are
    split per type name (Damage, ElementalDamage or <Type>Damage); added damage becomes <Type>Min and <Type>Max BASE rows;
    `requires` are the id words with spaces (not the game's wording) unless `wording` ({stat id: game words}, from
    `game_requires`) names the stat. A row's scope tags and conditions are the character model's to judge
    (`modifiers.bucket`)."""
    eid = key[0]
    out = []
    for m in entry["mods"]:
        base = {"source": f"support:{eid}", "stat": m["stat"], "kind": m["kind"], "value": m["value"],
                "keywords_required": (), "requires": (tuple(wording[m["stat"]]) if wording and m["stat"] in wording
                             else tuple(r.replace("_", " ") for r in m["requires"])),
                "tags_required": tuple(sorted(m["tags"]))}
        types = tuple(m["types"]) if m["types"] else None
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
    """Check an index entry against this module's tables and return (kind, types, value) rows."""
    eid = entry.get("effect_id")
    if (eid, entry.get("level")) != key:
        raise ValueError(f"malformed index entry for {key}")
    if is_v3(entry):  # typed-hit/8: the rows go through the character model (`v3_rows`); only the skill match is checked here
        if not _matches(entry.get("allowed"), entry.get("excluded"), tags, str(key)):
            raise ValueError(f"{eid} does not support this skill")
        return []
    if "mods" not in entry:
        if eid not in _SPECS or entry.get("stat_id") != _SPECS[eid][1]:
            raise ValueError(f"malformed index entry for {key}")
        need = set(_SPECS[eid][0])
        rows = [(_STATS[entry["stat_id"]], entry.get("percent"))]
    else:
        ms = entry["mods"]
        if not isinstance(ms, list) or not ms or any(
                not isinstance(m, dict) or m.get("stat") not in _STATS or m.get("kind") != _STATS[m["stat"]][0]
                for m in ms):
            raise ValueError(f"malformed index entry for {key}")
        need = {t for m in ms for t in _STATS[m["stat"]][2]}
        if entry.get("required") != sorted(need) or not isinstance(entry.get("added"), list) or any(
                not isinstance(t, str) or not _marker(t) for t in entry["added"]):
            raise ValueError(f"malformed index entry for {key}")
        if not _matches(entry.get("allowed"), entry.get("excluded"), tags, str(key)):
            raise ValueError(f"{eid} does not support this skill")
        rows = [(_STATS[m["stat"]], m.get("value")) for m in ms]
    if scope is not None:  # typed-hit/5: a row whose tag the hit's flags lack does not apply, as in PoB
        keep = [r for r, req in zip(rows, _requires(entry, eid)) if req <= scope]
        return [(spec[0], spec[1], _int_exact(v, f"{key}.value")) for spec, v in keep]
    if not need <= tags:
        raise ValueError(f"{eid} requires {sorted(need)}")
    return [(spec[0], spec[1], _int_exact(v, f"{key}.value")) for spec, v in rows]


def _requires(entry, eid):
    """Required tags of each row of an index entry, in row order."""
    if is_v3(entry):
        return [set(m["tags"]) for m in entry["mods"]]
    if "mods" not in entry:
        return [set(_SPECS[eid][0])]
    return [set(_STATS[m["stat"]][2]) for m in entry["mods"]]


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
        added[key[0]] = set(entry.get("added", ())) if "mods" in entry else set()
        used[key[0]] = _used(entry) if "mods" in entry else set()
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
