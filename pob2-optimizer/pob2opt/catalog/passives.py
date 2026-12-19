"""Project passive node stats into character modifier rows (#237, #259).

Reads client rows only. The rows of a node stat come from the client stat lexicon (`client_stats.derive`: the Stats
table and the stat description text of the snapshot). A stat the lexicon cannot read is reported as a refusal with its
reason, never dropped silently. The hand tables below (`_STATS` and the others) are PoB-derived: passives no longer read
them. Gear (`catalog.gear`) still does, and tests and audits use them as the reference set.
"""
from __future__ import annotations

import re

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .weapons import _field, _idx, _int, _row, _str, _table

__all__ = ["PassiveIndex", "all_templates", "capture", "classify", "comparable", "derive_all", "load", "make_rows", "node_modifiers",
           "pob_row", "project_passives"]

_ELEMENTAL = ("fire", "cold", "lightning")
# PoB damage modifier name -> damage types (None: all types).
_DAMAGE = {
    "Damage": None, "PhysicalDamage": ("physical",), "FireDamage": ("fire",),
    "ColdDamage": ("cold",), "LightningDamage": ("lightning",),
    "ChaosDamage": ("chaos",), "ElementalDamage": _ELEMENTAL,
}
_OTHER = frozenset({"CritChance", "CritMultiplier", "Accuracy", "Speed", "Str", "Dex", "Int"})
# PoB names of the defence stats below. Rows with these names never reach the hit model.
_RESISTS = ("Fire", "Cold", "Lightning", "Chaos")
DEFENCE_NAMES = frozenset({"Life", "Mana", "EnergyShield", "Evasion", "Armour", "ArmourAndEvasion", "Spirit",
                           "ElementalResist", "ElementalResistMax"}
                          | {f"{r}Resist" for r in _RESISTS} | {f"{r}ResistMax" for r in _RESISTS})
# PoB ModFlag weapon bits: a row carrying one needs the equipped weapon to be of that class.
WEAPON_FLAGS = ("Axe", "Bow", "Claw", "Crossbow", "Dagger", "Flail", "Mace", "Spear", "Staff", "Sword", "Wand",
                "Warstaff", "Talisman", "Unarmed", "Weapon1H", "Weapon2H", "WeaponMelee", "WeaponRanged")
COMPARE_KEYS = ("name", "kind", "value", "damage_types", "tags_required", "keywords_required", "weapon_class")
# PoB ModFlag names -> hit tags, KeywordFlag names -> skill keywords. Any other set bit is refused.
_FLAG_TAGS = {"Attack": "Attack", "Spell": "Spell", "Hit": "Hit", "Cast": "Cast",
              "Melee": "Melee", "Area": "Area", "Projectile": "Projectile"}
_KEYWORD_TAGS = {"Attack": "Attack", "Spell": "Spell", "Hit": "Hit"}


def _t(name, tags=(), kind="INC", keywords=(), weapons=()):
    """Template (name, kind, damage_types, tags_required, keywords_required[, weapon_class])."""
    t = (name, kind, _DAMAGE.get(name), tuple(sorted(tags)), tuple(sorted(keywords)))
    return t + (tuple(sorted(weapons)),) if weapons else t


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
# Hand table, used by gear and as the audit reference: client stat id -> templates (name, kind, damage_types,
# tags_required, keywords_required). Names, kinds and tags are the ones PoB 0.23.1 parses for the same unconditional stat.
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

# Defence stats (#251). Each is parsed by PoB 0.26.0 to this name and kind with no condition (tree 1_0 and
# item mods, `check_passives.py` and `check_gear.py`). The hit model does not read them (scope "hit").
_DEFENCE_STATS = {
    "base_maximum_life": (_t("Life", kind="BASE"),),
    "maximum_life_+%": (_t("Life"),),
    "base_maximum_mana": (_t("Mana", kind="BASE"),),
    "maximum_mana_+%": (_t("Mana"),),
    "base_maximum_energy_shield": (_t("EnergyShield", kind="BASE"),),
    "maximum_energy_shield_+%": (_t("EnergyShield"),),
    "base_evasion_rating": (_t("Evasion", kind="BASE"),),
    "evasion_rating_+%": (_t("Evasion"),),
    "base_physical_damage_reduction_rating": (_t("Armour", kind="BASE"),),
    "physical_damage_reduction_rating_+%": (_t("Armour"),),
    "evasion_and_physical_damage_reduction_rating_+%": (_t("ArmourAndEvasion"),),
    "global_armour_evasion_energy_shield_+%": tuple(_t(n) for n in ("Armour", "Evasion", "EnergyShield")),
    "base_resist_all_elements_%": (_t("ElementalResist", kind="BASE"),),
    "fire_and_chaos_damage_resistance_%": (_t("FireResist", kind="BASE"), _t("ChaosResist", kind="BASE")),
    "cold_and_chaos_damage_resistance_%": (_t("ColdResist", kind="BASE"), _t("ChaosResist", kind="BASE")),
    "lightning_and_chaos_damage_resistance_%": (_t("LightningResist", kind="BASE"),
                                                _t("ChaosResist", kind="BASE")),
    "additional_maximum_all_elemental_resistances_%": (_t("ElementalResistMax", kind="BASE"),),
    "base_spirit": (_t("Spirit", kind="BASE"),),
    "base_spirit_from_equipment": (_t("Spirit", kind="BASE"),),
    "spirit_+%": (_t("Spirit"),),
}
for _r in _RESISTS:
    _DEFENCE_STATS[f"base_{_r.lower()}_damage_resistance_%"] = (_t(f"{_r}Resist", kind="BASE"),)
    _DEFENCE_STATS[f"base_maximum_{_r.lower()}_damage_resistance_%"] = (_t(f"{_r}ResistMax", kind="BASE"),)

# Weapon-class stats (#251): the row carries weapon_class, all of whose classes must match the equipped
# weapon. The hit model keeps refusing them (scope "hit"); they apply later, when the weapon class matches.
_WEAPON_STATS = {}
for _w, _a in (("axe", "Axe"), ("dagger", "Dagger"), ("spear", "Spear"), ("sword", "Sword"),
               ("bow", "Bow"), ("quarterstaff", "Staff")):
    _WEAPON_STATS[f"{_w}_attack_speed_+%"] = (_t("Speed", ("Attack", "Hit"), weapons=(_a,)),)
for _w, _a in (("axe", "Axe"), ("dagger", "Dagger"), ("spear", "Spear"), ("sword", "Sword"), ("bow", "Bow"),
               ("crossbow", "Crossbow"), ("flail", "Flail")):
    _WEAPON_STATS[f"{_w}_damage_+%"] = (_t("Damage", ("Hit",), weapons=(_a,)),)
for _w, _a in (("bow", "Bow"), ("crossbow", "Crossbow"), ("spear", "Spear"), ("quarterstaff", "Staff")):
    _WEAPON_STATS[f"{_w}_critical_strike_multiplier_+"] = (_t("CritMultiplier", ("Hit",), weapons=(_a,)),)
_WEAPON_STATS.update({
    "critical_strike_multiplier_with_dagger_+": (_t("CritMultiplier", ("Hit",), weapons=("Dagger",)),),
    "bow_accuracy_rating_+%": (_t("Accuracy", ("Hit",), weapons=("Bow",)),),
    "damage_+%_with_one_handed_weapons": (_t("Damage", ("Hit",), weapons=("Weapon1H",)),),
    "damage_+%_with_two_handed_weapons": (_t("Damage", ("Hit",), weapons=("Weapon2H",)),),
    "damage_+%_with_one_handed_melee_weapons": (_t("Damage", ("Hit",), weapons=("Weapon1H", "WeaponMelee")),),
    "damage_+%_with_two_handed_melee_weapons": (_t("Damage", ("Hit",), weapons=("Weapon2H", "WeaponMelee")),),
    "one_handed_attack_speed_+%": (_t("Speed", ("Attack", "Hit"), weapons=("Weapon1H",)),),
    "one_handed_melee_attack_speed_+%": (_t("Speed", ("Attack", "Hit"), weapons=("Weapon1H", "WeaponMelee")),),
    "one_handed_melee_accuracy_rating_+%": (_t("Accuracy", ("Hit",), weapons=("Weapon1H", "WeaponMelee")),),
    "two_handed_melee_accuracy_rating_+%": (_t("Accuracy", ("Hit",), weapons=("Weapon2H", "WeaponMelee")),),
    "melee_accuracy_rating_+%": (_t("Accuracy", weapons=("WeaponMelee",)),),
})
_EXTRA = {**_DEFENCE_STATS, **_WEAPON_STATS}
SCOPES = ("all", "hit")
NO_STAT_TEXT = "stat has no entry in the snapshot text"
PINNED = "not in the pinned stat set"


def _scope(scope):
    if scope not in SCOPES:
        raise ValueError(f"unknown scope {scope!r}")
    return scope


def all_templates():
    """Every modeled stat id with its templates: hit, defence and weapon-class stats."""
    return {**_EXTRA, **_STATS}


def _templates(stat, scope):
    """Templates of a stat. Scope "hit" is the typed-hit/4 table: no defence and no weapon-class stats."""
    t = _STATS.get(stat)
    return t if t is not None or _scope(scope) == "hit" else _EXTRA.get(stat)


def make_rows(stat, value, source, scope="all"):
    """Rows of one stat line, or None when the stat is not modeled in this scope."""
    templates = _templates(stat, scope)
    if templates is None:
        return None
    out = []
    for name, kind, types, tags, keywords, *weapons in templates:
        row = {"source": source, "stat": stat, "name": name, "kind": kind, "value": value,
               "damage_types": types, "tags_required": tags, "keywords_required": keywords}
        if weapons:
            row["weapon_class"] = weapons[0]
        out.append(row)
    return out


def comparable(row):
    """The fields a modeled row and a PoB mod must share (weapon_class is None when absent)."""
    return {**{k: row.get(k) for k in COMPARE_KEYS}, "requires": row.get("requires") or None}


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


def _reason(stat_id):
    for reason, pattern in _REASONS:
        if re.search(pattern, stat_id):
            return reason
    return UNMODELED


def classify(stat_id: str, scope: str = "all") -> str:
    """Reason a stat is refused, or "" when it is modeled in this scope ("all", or the hit model's "hit")."""
    if _templates(stat_id, scope) is not None:
        return ""
    return _reason(stat_id)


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


class PassiveIndex(dict):
    """{graph_id: node} plus `derived`: {stat id: client_stats.derive() result} for the stats on the nodes."""

    derived: dict


def node_modifiers(index: dict, allocated) -> dict:
    """Modifier rows and refusals for a set of allocated graph ids.

    Returns {"rows": [...], "refusals": [{source, stat, value, reason}]}. A row is the client lexicon's
    (`client_stats.rows`: the shape of the hand rows plus `requires`, and `scale` or `unapplied` when set). A stat the
    lexicon refuses is reported with its reason; its node still contributes the stats that are read. The consumers
    decide which rows apply (conditions, weapon classes, scales and names they do not read stay unapplied).
    """
    from . import client_stats
    derived = getattr(index, "derived", None)
    ids = list(allocated)
    if len(set(ids)) != len(ids):
        raise ValueError("allocated ids repeat")
    rows, refusals = [], []
    for graph in sorted(ids):
        if isinstance(graph, bool) or not isinstance(graph, int) or graph not in index:
            raise ValueError(f"unknown passive node {graph!r}")
        for stat, value in index[graph]["stats"]:
            source = f"passive:{graph}"
            if derived is None:
                raise ValueError("passive index has no client stat text (use catalog.passives.load)")
            result = derived.get(stat) or {"templates": None, "reason": NO_STAT_TEXT}
            if result["templates"]:
                rows += client_stats.rows(stat, value, source, result)
            else:
                refusals.append({"source": source, "stat": stat, "value": value, "reason": result["reason"]})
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
    # {type = "Global"} marks a maximum as global (ModParser 2622); it does not condition the mod.
    tags = [t for t in mod["tags"] if t != "type=Global"]
    if tags:
        raise ValueError(_tag_reason(tags[0]))
    if mod["type"] not in ("INC", "MORE", "BASE"):
        raise ValueError(f"unsupported type {mod['type']}")
    if mod["name"] not in _DAMAGE and mod["name"] not in _OTHER and mod["name"] not in DEFENCE_NAMES:
        raise ValueError(f"unmodeled modifier {mod['name']}")
    found = _bits(mod["flags"], flag_bits["ModFlag"], {**_FLAG_TAGS, **{w: w for w in WEAPON_FLAGS}},
                  "unsupported flag")
    keywords = _bits(mod["keywordFlags"], flag_bits["KeywordFlag"], _KEYWORD_TAGS, "unsupported keyword")
    row = {"name": mod["name"], "kind": mod["type"], "value": mod["value"],
           "damage_types": _DAMAGE.get(mod["name"]),
           "tags_required": tuple(sorted(found.difference(WEAPON_FLAGS))),
           "keywords_required": tuple(sorted(keywords))}
    weapons = found.intersection(WEAPON_FLAGS)
    if weapons:
        row["weapon_class"] = tuple(sorted(weapons))
    return row


SCHEMA = "catalog.passives/2"
_ROW_KEYS = ("Id", "IsLocal", "IsWeaponLocal", "Semantic")


def capture(install, tools):
    from . import client_stats
    build, versions, digest, raw = read_tables(install, tools, extended=True)
    index = project_passives(raw["tables"])
    _, _, _, wide = read_tables(install, tools, stats=True)
    data = client_stats.project(wide)
    wanted = sorted({s for n in index.values() for s, _ in n["stats"]})
    stat_text = {s: {"row": ({k: data["stats"][s][k] for k in _ROW_KEYS} if s in data["stats"] else None),
                     "entry": data["text"].get(s)} for s in wanted}
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "nodes": [index[g] for g in sorted(index)], "stat_text": stat_text}


def load(snapshot, digest, only=None):
    """Validate a captured snapshot and return its index (a PassiveIndex: {graph_id: node}, `derived` rows by stat).

    only: a set of stat ids. Any other stat is refused as not pinned (an audit reproducing an older stat list)."""
    from . import client_stats
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA
            or not isinstance(snapshot.get("nodes"), list) or not isinstance(snapshot.get("stat_text"), dict)
            or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale passives snapshot")
    index = PassiveIndex()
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
    index.derived = derive_all(snapshot["stat_text"], only)
    return index


def derive_all(stat_text, only=None):
    """{stat: client_stats.derive() result} for a snapshot's `stat_text`; `only` pins the stat set."""
    from . import client_stats
    out = {}
    for stat, item in stat_text.items():
        if not isinstance(item, dict) or set(item) != {"row", "entry"}:
            raise ValueError(f"stat_text[{stat!r}]: malformed")
        if only is not None and stat not in only:
            out[stat] = {"templates": None, "requires": (), "reason": PINNED, "scale": "", "signed": False, "sign": 1}
        else:
            out[stat] = client_stats.derive(stat, item["row"], item["entry"])
    return out


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
