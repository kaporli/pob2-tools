"""Project passive node stats into character modifier rows (#237, #259).

Reads client rows only. The rows of a node stat come from the client stat lexicon (`client_stats.derive`: the Stats
table and the stat description text of the snapshot). A stat the lexicon cannot read is reported as a refusal with its
reason, never dropped silently. The hand tables below (`_STATS` and the others) are a frozen reference: passives no longer
read them. Only the gear_mods/1 path (`catalog.gear`, typed-hit/4 and /5) still does, and tests and audits use them as the
reference set. Their source and the plan to retire them are in docs/specs/pob-free-inventory.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .weapons import _field, _idx, _int, _row, _str, _table

__all__ = ["PassiveIndex", "all_templates", "capture", "classify", "derive_all", "load", "make_rows", "node_modifiers",
           "project_overrides", "project_passives", "resolve_node"]

_ELEMENTAL = ("fire", "cold", "lightning")
# Modifier name -> damage types (None: all types).
_DAMAGE = {
    "Damage": None, "PhysicalDamage": ("physical",), "FireDamage": ("fire",),
    "ColdDamage": ("cold",), "LightningDamage": ("lightning",),
    "ChaosDamage": ("chaos",), "ElementalDamage": _ELEMENTAL,
}
_OTHER = frozenset({"CritChance", "CritMultiplier", "Accuracy", "Speed", "Str", "Dex", "Int"})
# Names of the defence stats below. Rows with these names never reach the hit model.
_RESISTS = ("Fire", "Cold", "Lightning", "Chaos")
DEFENCE_NAMES = frozenset({"Life", "Mana", "EnergyShield", "Evasion", "Armour", "ArmourAndEvasion", "Spirit",
                           "ElementalResist", "ElementalResistMax"}
                          | {f"{r}Resist" for r in _RESISTS} | {f"{r}ResistMax" for r in _RESISTS})
# Weapon class names: a row carrying one needs the equipped weapon to be of that class.
WEAPON_FLAGS = ("Axe", "Bow", "Claw", "Crossbow", "Dagger", "Flail", "Mace", "Spear", "Staff", "Sword", "Wand",
                "Warstaff", "Talisman", "Unarmed", "Weapon1H", "Weapon2H", "WeaponMelee", "WeaponRanged")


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
# tags_required, keywords_required).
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

# Defence stats (#251): name and kind with no condition. The hit model does not read them (scope "hit").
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


def project_overrides(tables: dict) -> dict:
    """Class and ascendancy replacements of passive nodes (switchable nodes), from the client override tables.

    Returns {"characters": [name], "ascendancies": [id], "class": [{character, id, node, to}],
    "ascendancy": [{ascendancy, node, to}]}: `node` and `to` are graph ids; the first two lists name every class and
    ascendancy, with or without options. A build of the character (or ascendancy) reads the stats of `to` where it has `node` allocated.
    """
    nodes = _table(tables, "PassiveSkills")
    chars = _table(tables, "Characters")
    ascs = _table(tables, "Ascendancy")

    def graph(ref, ctx):
        r = _row(nodes, _idx(ref, len(nodes), ctx), "PassiveSkills")
        return _int(_field(r, "PassiveSkillGraphId", ctx), ctx)

    out = {"characters": [_str(_field(c, "Name", "Characters"), "Characters.Name") for c in chars],
           "ascendancies": [_str(_field(a, "Id", "Ascendancy"), "Ascendancy.Id") for a in ascs],
           "class": [], "ascendancy": []}
    for i, r in enumerate(_table(tables, "ClassPassiveSkillOverrides")):
        ctx = f"ClassPassiveSkillOverrides[{i}]"
        c = _row(chars, _idx(_field(r, "CharacterToOverrideFor", ctx), len(chars), ctx), "Characters")
        out["class"].append({"character": _str(_field(c, "Name", ctx), ctx), "id": _str(_field(c, "Id", ctx), ctx),
                             "node": graph(_field(r, "SkillToOverride", ctx), ctx),
                             "to": graph(_field(r, "Override", ctx), ctx)})
    for i, r in enumerate(_table(tables, "AscendancyPassiveSkillOverrides")):
        ctx = f"AscendancyPassiveSkillOverrides[{i}]"
        a = _row(ascs, _idx(_field(r, "AscendancyToOverrideFor", ctx), len(ascs), ctx), "Ascendancy")
        out["ascendancy"].append({"ascendancy": _str(_field(a, "Id", ctx), ctx),
                                  "node": graph(_field(r, "SkillToOverride", ctx), ctx),
                                  "to": graph(_field(r, "Override", ctx), ctx)})
    return out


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
    overrides: dict | None = None    # {"class": {name: {node: to}}, "ascendancy": {id: {node: to}}}; None: schema /2


def resolve_node(index, graph, character=None, ascendancy=None):
    """Graph id whose stats a build reads where it has node `graph` allocated.

    A switchable node reads the option of the build's class, else of its ascendancy; any other node reads itself. The class-first
    order is arbitrary: the client data has no node with both a class and an ascendancy option.
    With neither given, nothing is switched (the default reading).
    """
    if character is None and ascendancy is None:
        return graph
    table = getattr(index, "overrides", None)
    if table is None:
        raise ValueError("passive index has no node options (capture it with overrides, catalog.passives/3)")
    for kind, key in (("class", character), ("ascendancy", ascendancy)):
        if key is None:
            continue
        if key not in table[kind]:
            raise ValueError(f"unknown {kind} {key!r}")
        if graph in table[kind][key]:
            return table[kind][key][graph]
    return graph


def node_modifiers(index: dict, allocated, character=None, ascendancy=None) -> dict:
    """Modifier rows and refusals for a set of allocated graph ids.

    Returns {"rows": [...], "refusals": [{source, stat, value, reason}]}. A row is the client lexicon's
    (`client_stats.rows`: the shape of the hand rows plus `requires`, and `scale` or `unapplied` when set). A stat the
    lexicon refuses is reported with its reason; its node still contributes the stats that are read. The consumers
    decide which rows apply (conditions, weapon classes, scales and names they do not read stay unapplied).

    character (client class name, e.g. "Witch") and ascendancy (client id, e.g. "Witch3b") resolve switchable nodes
    to the option of that class or ascendancy (`resolve_node`); the row source stays `passive:<allocated id>`.
    Without them the default node is read.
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
        for stat, value in index[resolve_node(index, graph, character, ascendancy)]["stats"]:
            source = f"passive:{graph}"
            if derived is None:
                raise ValueError("passive index has no client stat text (use catalog.passives.load)")
            result = derived.get(stat) or {"templates": None, "reason": NO_STAT_TEXT}
            if result["templates"]:
                rows += client_stats.rows(stat, value, source, result)
            else:
                refusals.append({"source": source, "stat": stat, "value": value, "reason": result["reason"]})
    return {"rows": rows, "refusals": refusals}


SCHEMA = "catalog.passives/2"
SCHEMA_OPTIONS = "catalog.passives/3"    # /2 plus `overrides` (switchable nodes)
_ROW_KEYS = ("Id", "IsLocal", "IsWeaponLocal", "Semantic")


def capture(install, tools, overrides=False):
    """Snapshot of the passives. overrides=True adds the node options and gives schema /3; otherwise /2 as before."""
    from . import client_stats
    build, versions, digest, raw = read_tables(install, tools, extended=True)
    index = project_passives(raw["tables"])
    _, _, _, wide = read_tables(install, tools, stats=True)
    data = client_stats.project(wide)
    wanted = sorted({s for n in index.values() for s, _ in n["stats"]})
    stat_text = {s: {"row": ({k: data["stats"][s][k] for k in _ROW_KEYS} if s in data["stats"] else None),
                     "entry": data["text"].get(s)} for s in wanted}
    out = {"schema": SCHEMA,
           "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                       "files": raw["files"], "bundles": raw["bundles"]},
           "nodes": [index[g] for g in sorted(index)], "stat_text": stat_text}
    if overrides:
        _, _, _, opt = read_tables(install, tools, overrides=True)
        found = project_overrides(opt["tables"])
        out["schema"] = SCHEMA_OPTIONS
        out["overrides"] = {"characters": sorted(found["characters"]), "ascendancies": sorted(found["ascendancies"]),
                            "class": sorted(found["class"], key=lambda o: (o["id"], o["node"])),
                            "ascendancy": sorted(found["ascendancy"], key=lambda o: (o["ascendancy"], o["node"]))}
    return out


def load(snapshot, digest, only=None, lexicon=1):
    """Validate a captured snapshot and return its index (a PassiveIndex: {graph_id: node}, `derived` rows by stat).

    only: a set of stat ids. Any other stat is refused as not pinned (an audit reproducing an older stat list).
    lexicon: the stat lexicon version (1 is the pinned default, 2 is round 3)."""
    from . import client_stats
    if (not isinstance(snapshot, dict) or snapshot.get("schema") not in (SCHEMA, SCHEMA_OPTIONS)
            or ("overrides" in snapshot) != (snapshot.get("schema") == SCHEMA_OPTIONS)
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
    if snapshot["schema"] == SCHEMA_OPTIONS:
        index.overrides = _load_overrides(snapshot["overrides"], index)
    index.derived = derive_all(snapshot["stat_text"], only, lexicon)
    return index


def _load_overrides(data, index):
    out = {"class": {}, "ascendancy": {}}
    if not isinstance(data, dict) or set(data) != {"characters", "ascendancies", "class", "ascendancy"}:
        raise ValueError("overrides: malformed")
    for kind, names in (("class", "characters"), ("ascendancy", "ascendancies")):
        for i, n in enumerate(_list(data[names], f"overrides.{names}")):
            out[kind][_text(n, f"overrides.{names}[{i}]")] = {}
    for kind, name in (("class", "character"), ("ascendancy", "ascendancy")):
        for i, o in enumerate(_list(data[kind], f"overrides.{kind}")):
            ctx = f"overrides.{kind}[{i}]"
            if not isinstance(o, dict) or not isinstance(o.get(name), str):
                raise ValueError(f"{ctx}: malformed")
            node, to = _exact_int(o.get("node"), ctx + ".node"), _exact_int(o.get("to"), ctx + ".to")
            if node not in index or to not in index:
                raise ValueError(f"{ctx}: unknown passive node")
            if o[name] not in out[kind]:
                raise ValueError(f"{ctx}: unknown {kind} {o[name]!r}")
            if node in out[kind][o[name]]:
                raise ValueError(f"{ctx}: duplicate option for node {node}")
            out[kind][o[name]][node] = to
    return out


def derive_all(stat_text, only=None, lexicon=1):
    """{stat: client_stats.derive() result} for a snapshot's `stat_text`; `only` pins the stat set."""
    from . import client_stats
    lex = client_stats.lexicon(lexicon)
    out = {}
    for stat, item in stat_text.items():
        if not isinstance(item, dict) or set(item) != {"row", "entry"}:
            raise ValueError(f"stat_text[{stat!r}]: malformed")
        if only is not None and stat not in only:
            out[stat] = {"templates": None, "requires": (), "reason": PINNED, "scale": "", "signed": False, "sign": 1}
        else:
            out[stat] = client_stats.derive(stat, item["row"], item["entry"], lex)
    return out


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--overrides", action="store_true", help="add the switchable node options (schema /3)")
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve(), args.overrides)
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
