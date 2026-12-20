"""PoB test oracle (#246): the templates PoB's own parse gives the tree nodes. Development only, never shipped.

A client stat line is aligned with the PoB mods of the sd line it produced. A stat gets a PoB template only when
every aligned occurrence gives the same mods and each value is the client value, its negation or a flag.
`check_client_stats.py` compares these with the templates derived from the client's own data.
"""
from __future__ import annotations

import json
from collections import defaultdict

from pob2opt.catalog.passives import _DAMAGE, _OTHER, DEFENCE_NAMES, WEAPON_FLAGS

# Campaign rewards PoB 0.26.0 turns on by default (Data/QuestRewards.lua useConfig entries with a Stat, ConfigOptions.lua
# 56-80; the list options default to Nothing), as client reward ids (catalog.campaign_rewards). Oracle side only: the
# engine's own preset is the client's (see docs/specs/campaign-rewards.md for the difference). The PoB option each
# stands for is in the comment.
POB_DEFAULT_REWARDS = (
    "passive:QuestFlagRewardPassiveCroneDropUsed",  # Act 1 Clearfell Beira: +10% Cold Resistance
    "passive:QuestFlagRewardPassiveSpiritDraught1Used",  # Act 1 Freythorn King In The Mists: +30 Spirit
    "passive:QuestFlagRewardPassiveManorGargoyleUsed",  # Act 1 Ogham Manor Candlemass: +20 maximum Life
    "passive:QuestFlagRewardPassiveKinarhaShrineActivated",  # Act 2 Sisters of Garukhan Shrine: +10% Lightning
    "passive:QuestFlagRewardPassiveSpiritDraught2Used",  # Act 3 Azak Bog Ignagduk: +30 Spirit
    "passive:QuestFlagRewardPassiveSoulCoreConsumableUsed",  # Act 3 Jiquani's Machinarium Blackjaw: +10% Fire
    "passive:QuestFlagRewardPassiveNavaliCorpseActivated",  # Act 4 Silent Hall: 5% increased Maximum Mana
    "passive:QuestFlagRewardPassiveWaterWheelVial-TitansHeadUsed",  # Interlude 2 Molten Shrine: 5% increased Life
    "passive:QuestFlagRewardPassiveGemcrustSkullUsed",  # Interlude 3 Lythara: +40 Spirit
)
# PoB config variable of each default option, in the same order (ConfigOptions.lua: "quest" .. Description .. Area .. Info).
POB_DEFAULT_OPTIONS = (
    "questAct 1ClearfellBeira", "questAct 1FreythornKing In The Mists", "questAct 1Ogham ManorCandlemass",
    "questAct 2Spires of DesharSisters of Garukhan Shrine", "questAct 3Azak BogIgnagduk",
    "questAct 3Jiquani's MachinariumBlackjaw", "questAct 4Eye of HinekoraSilent Hall",
    "questInterlude 2Khari CrossingMolten Shrine", "questInterlude 3Kriar VillageLythara")

TYPES = ("INC", "MORE", "BASE", "FLAG", "OVERRIDE")
VALUES = ("client", "negated", "flag", "fixed")
CONFLICT = "conflicting PoB parse"
NO_MOD = "PoB parses no modifier"
BAD_VALUE = "PoB value is not the client value"
BAD_TYPE = "PoB modifier type is not modeled"
KEYSTONE = "keystone not modeled"
REASONS = (CONFLICT, NO_MOD, BAD_VALUE, BAD_TYPE, KEYSTONE)
_SKIP_STATS = ("display_", "dummy_")
COMPARE_KEYS = ("name", "kind", "value", "damage_types", "tags_required", "keywords_required", "weapon_class")
# PoB ModFlag names -> hit tags, KeywordFlag names -> skill keywords. Any other set bit is refused.
_FLAG_TAGS = {"Attack": "Attack", "Spell": "Spell", "Hit": "Hit", "Cast": "Cast",
              "Melee": "Melee", "Area": "Area", "Projectile": "Projectile"}
_KEYWORD_TAGS = {"Attack": "Attack", "Spell": "Spell", "Hit": "Hit"}
# PoB name, type and flags for each local weapon field of a gear block, as Item.lua calcLocal reads them.
_LOCAL_POB = {"physical_increase": ("PhysicalDamage", "INC", 0), "crit_bp": ("CritChance", "BASE", 0),
              "crit_increase": ("CritChance", "INC", 0), "attack_speed_increase": ("Speed", "INC", 1),
              "accuracy": ("Accuracy", "BASE", 0)}
_TYPE_NAME = {"physical": "Physical", "fire": "Fire", "cold": "Cold", "lightning": "Lightning", "chaos": "Chaos"}


def comparable(row):
    """The fields a modeled row and a PoB mod must share (weapon_class is None when absent)."""
    return {**{k: row.get(k) for k in COMPARE_KEYS}, "requires": row.get("requires") or None}


def pob_local(block):
    """The PoB mods (name, type, flags, value) a local gear block stands for, for parity checks."""
    out = []
    for t, (lo, hi) in block["added"].items():
        out += [(_TYPE_NAME[t] + "Min", "BASE", 0, lo), (_TYPE_NAME[t] + "Max", "BASE", 0, hi)]
    for field, (name, kind, flags) in _LOCAL_POB.items():
        if block[field]:
            # PoB reads local crit base as percent: client hundredths / 100.
            out.append((name, kind, flags, block[field] / 100 if field == "crit_bp" else block[field]))
    return out
# Row names the engine reads (hit model and defences) and the one flag it has a slot for (typed-hit/3 cannot_crit).
_SLOT_NAMES = frozenset(_DAMAGE) | _OTHER | DEFENCE_NAMES


def flag_names(value, bits):
    """Names of the single bits set in a PoB flag word; a bit with no name is `bit<n>`."""
    singles = {n: b for n, b in bits.items() if b & (b - 1) == 0}
    out = sorted(n for n, b in singles.items() if value & b)
    rest = value & ~sum(singles[n] for n in out)
    return out + [f"bit{b}" for b in range(rest.bit_length()) if rest >> b & 1]


def requirement(tag):
    """The `requires` entry of one PoB tag: PoB's own serialisation (sorted `key=value` pairs, e.g.
    `type=Condition,var=LowLife`). {type = "Global"} is not a condition: None."""
    return None if tag == "type=Global" else tag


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


# The hand-table oracle: one PoB mod in the hand row shape (moved here from catalog.passives and catalog.gear, #259: PoB
# translations are test tooling, not shipped code).

def tag_reason(tag):
    kv = dict(p.split("=", 1) for p in tag.split(",") if "=" in p)
    kind = kv.get("type", "")
    if "actor" in kv or kind == "ActorCondition":
        return "actor or enemy condition"
    if kind == "Condition":
        return "condition"
    if kind == "Multiplier":
        return "multiplier"
    if kind == "PerStat":
        return "per stat"
    if kind == "MultiplierThreshold":
        return "distance" if "istance" in kv.get("var", "") else "multiplier threshold"
    return f"unknown tag {kind or tag}"


def flag_tag_names(value, bits, table, ctx):
    """Tag names for the set bits of a PoB flag word. Refuse any bit not translated."""
    singles = {n: b for n, b in bits.items() if b & (b - 1) == 0}
    tags, rest = set(), value
    for name, bit in singles.items():
        if value & bit:
            if name not in table:
                raise ValueError(f"{ctx} {name}")
            tags.add(table[name])
            rest &= ~bit
    if rest:
        raise ValueError(f"{ctx} bits {rest}")
    return tags


def pob_mod_row(mod, flag_bits):
    """Translate one PoB mod to the hand row shape (name, kind, value, damage_types, tags_required, keywords_required).
    Raises ValueError with the refusal reason."""
    # {type = "Global"} marks a maximum as global (ModParser 2622); it does not condition the mod.
    tags = [t for t in mod["tags"] if t != "type=Global"]
    if tags:
        raise ValueError(tag_reason(tags[0]))
    if mod["type"] not in ("INC", "MORE", "BASE"):
        raise ValueError(f"unsupported type {mod['type']}")
    if mod["name"] not in _DAMAGE and mod["name"] not in _OTHER and mod["name"] not in DEFENCE_NAMES:
        raise ValueError(f"unmodeled modifier {mod['name']}")
    found = flag_tag_names(mod["flags"], flag_bits["ModFlag"], {**_FLAG_TAGS, **{w: w for w in WEAPON_FLAGS}},
                           "unsupported flag")
    keywords = flag_tag_names(mod["keywordFlags"], flag_bits["KeywordFlag"], _KEYWORD_TAGS, "unsupported keyword")
    row = {"name": mod["name"], "kind": mod["type"], "value": mod["value"],
           "damage_types": _DAMAGE.get(mod["name"]),
           "tags_required": tuple(sorted(found.difference(WEAPON_FLAGS))),
           "keywords_required": tuple(sorted(keywords))}
    weapons = found.intersection(WEAPON_FLAGS)
    if weapons:
        row["weapon_class"] = tuple(sorted(weapons))
    return row


def pob_gear_mod_row(mod, flag_bits):
    """pob_mod_row, also for the hybrid local names PoB reads in calcLocal (checked as Armour, renamed)."""
    if mod["name"] in ("ArmourAndEnergyShield", "EvasionAndEnergyShield"):
        return {**pob_mod_row({**mod, "name": "Armour"}, flag_bits), "name": mod["name"]}
    return pob_mod_row(mod, flag_bits)
