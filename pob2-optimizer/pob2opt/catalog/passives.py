"""Project passive node stats into character modifier rows (#237).

Reads client rows only. A node yields one row per modeled stat. Every other
stat is reported as a refusal with a reason, never dropped silently.
"""
from __future__ import annotations

import re

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .weapons import _field, _idx, _int, _row, _str, _table

__all__ = ["capture", "classify", "load", "node_modifiers", "pob_row", "project_passives"]

_ELEMENTAL = ("fire", "cold", "lightning")
# PoB damage modifier name -> damage types (None: all types).
_DAMAGE = {
    "Damage": None, "PhysicalDamage": ("physical",), "FireDamage": ("fire",),
    "ColdDamage": ("cold",), "LightningDamage": ("lightning",),
    "ChaosDamage": ("chaos",), "ElementalDamage": _ELEMENTAL,
}
_OTHER = frozenset({"CritChance", "CritMultiplier", "Accuracy", "Speed", "Str", "Dex", "Int"})
# PoB ModFlag names -> hit tags, KeywordFlag names -> skill keywords. Any other set bit is refused.
_FLAG_TAGS = {"Attack": "Attack", "Spell": "Spell", "Hit": "Hit", "Cast": "Cast",
              "Melee": "Melee", "Area": "Area", "Projectile": "Projectile"}
_KEYWORD_TAGS = {"Attack": "Attack", "Spell": "Spell", "Hit": "Hit"}


def _t(name, tags=(), kind="INC", keywords=()):
    return (name, kind, _DAMAGE.get(name), tuple(sorted(tags)), tuple(sorted(keywords)))


_DAMAGE_STATS = {
    "damage_+%": ("Damage", ()),
    "physical_damage_+%": ("PhysicalDamage", ()),
    "fire_damage_+%": ("FireDamage", ()),
    "cold_damage_+%": ("ColdDamage", ()),
    "lightning_damage_+%": ("LightningDamage", ()),
    "chaos_damage_+%": ("ChaosDamage", ()),
    "elemental_damage_+%": ("ElementalDamage", ()),
    "attack_damage_+%": ("Damage", ("Attack",)),
    "spell_damage_+%": ("Damage", ("Spell",)),
    "melee_damage_+%": ("Damage", ("Melee",)),
    "projectile_damage_+%": ("Damage", ("Projectile",)),
    "area_damage_+%": ("Damage", ("Area",)),
    "attack_area_damage_+%": ("Damage", ("Attack", "Area")),
    "spell_area_damage_+%": ("Damage", ("Spell", "Area")),
    "physical_attack_damage_+%": ("PhysicalDamage", ("Attack",)),
    "cold_attack_damage_+%": ("ColdDamage", ("Attack",)),
}
# Client stat id -> templates (name, kind, damage_types, tags_required, keywords_required).
# Names, kinds and tags are the ones PoB 0.23.1 parses for the same unconditional stat.
_STATS = {k: (_t(n, tags),) for k, (n, tags) in _DAMAGE_STATS.items()}
_STATS.update({
    # KeywordFlag Attack: the skill has the Attack keyword (the others are ModFlag: the hit is one).
    "elemental_damage_with_attack_skills_+%": (_t("ElementalDamage", keywords=("Attack",)),),
    "critical_strike_chance_+%": (_t("CritChance"),),
    "spell_critical_strike_chance_+%": (_t("CritChance", ("Spell",)),),
    "base_critical_strike_multiplier_+": (_t("CritMultiplier"),),
    "attack_critical_strike_multiplier_+": (_t("CritMultiplier", ("Attack",)),),
    "base_spell_critical_strike_multiplier_+": (_t("CritMultiplier", ("Spell",)),),
    "accuracy_rating_+%": (_t("Accuracy"),),
    "accuracy_rating": (_t("Accuracy", kind="BASE"),),
    "attack_speed_+%": (_t("Speed", ("Attack",)),),
    "base_cast_speed_+%": (_t("Speed", ("Cast",)),),
    "skill_speed_+%": (_t("Speed"),),
    "base_strength": (_t("Str", kind="BASE"),),
    "base_dexterity": (_t("Dex", kind="BASE"),),
    "base_intelligence": (_t("Int", kind="BASE"),),
    "base_strength_and_dexterity": (_t("Str", kind="BASE"), _t("Dex", kind="BASE")),
    "base_strength_and_intelligence": (_t("Str", kind="BASE"), _t("Int", kind="BASE")),
    "base_dexterity_and_intelligence": (_t("Dex", kind="BASE"), _t("Int", kind="BASE")),
    "base_all_attributes": tuple(_t(a, kind="BASE") for a in ("Str", "Dex", "Int")),
    "additional_all_attributes": tuple(_t(a, kind="BASE") for a in ("Str", "Dex", "Int")),
    "additional_strength": (_t("Str", kind="BASE"),),
    "additional_dexterity": (_t("Dex", kind="BASE"),),
    "additional_intelligence": (_t("Int", kind="BASE"),),
    "strength_+%": (_t("Str"),),
    "dexterity_+%": (_t("Dex"),),
    "intelligence_+%": (_t("Int"),),
})

# Reason for a stat that is not in the table, by stat id. First match wins.
_REASONS = (
    ("display only", r"^(display_|dummy_)"),
    ("map or league mechanic", r"^(map_|brequel_)"),
    ("condition or enemy state",
     r"_(while|if|when|vs|against|after|during|to_rare)_|recently|_vs_|against_|_while$|_if$"),
    ("scaled per count or stat", r"_per_|for_each|up_to_"),
    ("weapon specific", r"^(axe|bow|claw|crossbow|dagger|flail|mace|quarterstaff|spear|sword|"
                        r"one_handed|two_handed)_|_with_(one|two)_handed|_with_(wand|dagger|bow)"),
    ("minion, companion or ally", r"minion|companion|ally|allies|spectre|shade|ballista|totem|"
                                  r"banner|hazard|trap|mine|brand|offering|warcry|herald"),
    ("conversion, extra or added damage", r"gain_as|to_gain|gained_as|added_|_added|convert"),
    ("ailment, buildup or status", r"ignite|shock|freeze|chill|poison|bleed|stun|daze|pin|"
                                   r"immobilis|electrocute|ailment|buildup|blind|armour_break"),
    ("defence, resource or recovery", r"life|mana|energy_shield|armour|evasion|resist|block|flask|"
                                      r"charm|regen|leech|recoup|recover|rage|spirit|deflect|thorns"),
    ("penetration", r"penetrat|reduce_enemy"),
    ("area, duration, cooldown or movement", r"area_of_effect|radius|duration|cooldown|movement|"
                                             r"projectile_speed|presence|knockback"),
    ("critical or damage with unmodeled scope", r"critical|crit|damage"),
)
UNMODELED = "unmodeled stat"


def classify(stat_id: str) -> str:
    """Reason a stat is refused, or "" when it is modeled."""
    if stat_id in _STATS:
        return ""
    for reason, pattern in _REASONS:
        if re.search(pattern, stat_id):
            return reason
    return UNMODELED


def _list(v, ctx):
    if not isinstance(v, (list, tuple)):
        raise ValueError(f"{ctx}: expected a list")
    return v


def _exact_int(v, ctx):
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{ctx}: expected integer, got {v!r}")
    return v


def _text(v, ctx):
    if not isinstance(v, str):
        raise ValueError(f"{ctx}: expected string")
    return v


def project_passives(tables: dict) -> dict:
    """Return {graph_id: {graph_id, id, name, stats: [[stat_id, value], ...]}}."""
    stats = _table(tables, "Stats")
    nodes = _table(tables, "PassiveSkills")
    out: dict = {}
    for i in range(len(nodes)):
        ctx = f"PassiveSkills[{i}]"
        row = _row(nodes, i, "PassiveSkills")
        graph = _int(_field(row, "PassiveSkillGraphId", ctx), ctx + ".PassiveSkillGraphId")
        if graph in out:
            raise ValueError(f"{ctx}: duplicate graph id {graph}")
        refs = _list(_field(row, "Stats", ctx), ctx + ".Stats")
        if len(refs) > 7:
            raise ValueError(f"{ctx}: more than 7 stats")
        found = []
        for k, ref in enumerate(refs, 1):
            sid = _str(_field(_row(stats, _idx(ref, len(stats), ctx + ".Stats"), "Stats"), "Id",
                              "Stats"), "Stats.Id")
            found.append([sid, _exact_int(_field(row, f"Stat{k}Value", ctx), f"{ctx}.Stat{k}Value")])
        out[graph] = {"graph_id": graph, "id": _str(_field(row, "Id", ctx), ctx + ".Id"),
                      "name": _text(_field(row, "Name", ctx), ctx + ".Name"), "stats": found}
    return out


def node_modifiers(index: dict, allocated) -> dict:
    """Modifier rows and refusals for a set of allocated graph ids.

    Returns {"rows": [...], "refusals": [{source, stat, value, reason}]}. A refused
    stat is not modeled: its node still contributes the stats that are.
    """
    ids = list(allocated)
    if len(set(ids)) != len(ids):
        raise ValueError("allocated ids repeat")
    rows, refusals = [], []
    for graph in sorted(ids):
        if isinstance(graph, bool) or not isinstance(graph, int) or graph not in index:
            raise ValueError(f"unknown passive node {graph!r}")
        for stat, value in index[graph]["stats"]:
            source = f"passive:{graph}"
            if stat in _STATS:
                for name, kind, types, tags, keywords in _STATS[stat]:
                    rows.append({"source": source, "stat": stat, "name": name, "kind": kind,
                                 "value": value, "damage_types": types, "tags_required": tags,
                                 "keywords_required": keywords})
            else:
                refusals.append({"source": source, "stat": stat, "value": value,
                                 "reason": classify(stat)})
    return {"rows": rows, "refusals": refusals}


def _tag_reason(tag: str) -> str:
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


def _bits(value, bits, table, ctx):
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


def pob_row(mod: dict, flag_bits: dict) -> dict:
    """Translate one PoB mod to the row shape (name, kind, value, damage_types,
    tags_required, keywords_required). Raises ValueError with the refusal reason."""
    if mod["tags"]:
        raise ValueError(_tag_reason(mod["tags"][0]))
    if mod["type"] not in ("INC", "MORE", "BASE"):
        raise ValueError(f"unsupported type {mod['type']}")
    if mod["name"] not in _DAMAGE and mod["name"] not in _OTHER:
        raise ValueError(f"unmodeled modifier {mod['name']}")
    tags = _bits(mod["flags"], flag_bits["ModFlag"], _FLAG_TAGS, "unsupported flag")
    keywords = _bits(mod["keywordFlags"], flag_bits["KeywordFlag"], _KEYWORD_TAGS, "unsupported keyword")
    return {"name": mod["name"], "kind": mod["type"], "value": mod["value"],
            "damage_types": _DAMAGE.get(mod["name"]), "tags_required": tuple(sorted(tags)),
            "keywords_required": tuple(sorted(keywords))}


SCHEMA = "catalog.passives/1"


def capture(install, tools):
    build, versions, digest, raw = read_tables(install, tools, extended=True)
    index = project_passives(raw["tables"])
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "nodes": [index[g] for g in sorted(index)]}


def load(snapshot, digest):
    """Validate a captured snapshot and return its index {graph_id: node}."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA
            or not isinstance(snapshot.get("nodes"), list) or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale passives snapshot")
    index = {}
    for i, n in enumerate(snapshot["nodes"]):
        ctx = f"nodes[{i}]"
        if not isinstance(n, dict) or not isinstance(n.get("stats"), list):
            raise ValueError(f"{ctx}: malformed node")
        g = n.get("graph_id")
        _exact_int(g, ctx + ".graph_id")
        if g in index:
            raise ValueError(f"{ctx}: duplicate graph id {g}")
        _text(n.get("id"), ctx + ".id")
        _text(n.get("name"), ctx + ".name")
        for s in n["stats"]:
            if not (isinstance(s, list) and len(s) == 2 and isinstance(s[0], str)):
                raise ValueError(f"{ctx}: stats must be [str, int]")
            _exact_int(s[1], ctx + ".stats")
        index[g] = n
    return index


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
