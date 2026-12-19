"""Stat templates from client data only (#246): the Stats table and the game's stat description files.

Evidence per stat id: its `Stats` row (Semantic, IsLocal, ...) and the English text of its description
(Data/StatDescriptions/*.csd). The text says what the stat does ("{0}% increased [Attack] Damage with Bows");
a template is accepted only when that text parses completely: a kind phrase, a subject the lexicon knows and a
tail that is a flag, a weapon class or a condition. A condition becomes a `requires` entry holding the game's words.
Nothing here reads PoB. Names, kinds and flags use the engine's row vocabulary (catalog.passives).
"""
from __future__ import annotations

import re

from ..chayula.client import read_tables
from .passives import _DAMAGE, WEAPON_FLAGS

__all__ = ["SEMANTICS", "capture", "derive", "parse_descriptions", "project", "rows"]

# Enum StatSemantics (schema order, 1-based in the table).
SEMANTICS = {1: "PERCENT", 2: "OVERRIDE_VALUE", 3: "VALUE", 4: "FLAG", 5: "OVERRIDE_PERCENT", 6: "PERMYRIAD",
             7: "OVERRIDE_PERMYRIAD"}
# The aura and variant files word the same stat for other contexts ("Nearby Allies deal ..."): not read here.
FILES = ("stat_descriptions", "passive_skill_stat_descriptions", "advanced_mod_stat_descriptions")

NO_TEXT = "no description text"
NOT_STAT = "stat not in the Stats table"
LOCAL = "item-local stat"
SEMANTIC = "semantic is flag or override"
MULTI = "description covers several stats"
SCALED = "description scales the value"
SHAPE = "text is not a kind phrase"
SUBJECT = "subject not in the lexicon"
TAIL = "unrecognised tail"
SEVERAL = "several different descriptions"


def _add(out, stat, entry):
    """Keep the first description of a stat; a later one with other text marks it `alt` (the game says it twice)."""
    old = out.setdefault(stat, entry)
    if old is not entry and old and entry and _wording(old) != _wording(entry):
        old["alt"] = True


def _wording(entry):
    """The wording of an entry, without markup, case or the word "Global"."""
    return [(c, clean(t).lower().replace("global ", ""), h) for c, t, h in entry["lines"]]


def parse_descriptions(text):
    """{stat id: {"stats": [ids], "lines": [(condition, text, handlers)]} or None for `no_description`}.

    `text` is the English part of a .csd file (the reader drops the other languages)."""
    out, cur, entries = {}, None, []
    for raw in text.split("\n"):
        if raw.startswith("no_description"):
            for stat in raw.split()[1:]:
                _add(out, stat, None)
            cur = None
        elif raw.startswith("description"):
            cur = {"stats": None, "lines": []}
            entries.append(cur)
        elif cur is not None:
            m = re.match(r"^\t(\d+) (.+)$", raw)
            if m and cur["stats"] is None:
                cur["stats"] = m[2].split()
                continue
            m = re.match(r'^\t\t(.*?) "(.*)"(.*)$', raw)
            if m:
                cur["lines"].append((m[1], m[2], m[3].split()))
    for entry in entries:
        for stat in entry["stats"] or ():
            _add(out, stat, entry)
    return out


def project(raw):
    """{"stats": {id: row}, "text": {id: entry}} from a `read_tables(stats=True)` result."""
    stats = {r["Id"]: r for r in raw["tables"]["Stats"]}
    text = {}
    for name in FILES:  # the first file that describes a stat wins
        for stat, entry in parse_descriptions(raw["descriptions"][name]).items():
            _add(text, stat, entry)
    return {"stats": stats, "text": text}


def capture(install, tools):
    build, versions, digest, raw = read_tables(install, tools, stats=True)
    keep = ("Id", "IsLocal", "IsWeaponLocal", "Semantic", "IsVirtual", "Category", "IsScalable", "ContextFlags",
            "DotFlag")
    return {"schema": "catalog.client_stats/1", "steam_build": build, "schema_sha256": digest,
            "stats": [{k: r[k] for k in keep} for r in raw["tables"]["Stats"]],
            "context_flags": [r["Id"] for r in raw["tables"]["VirtualStatContextFlags"]],
            "categories": raw["tables"]["PassiveSkillStatCategories"],
            "descriptions": raw["descriptions"]}


def load(snapshot):
    """project() of a captured snapshot."""
    if not isinstance(snapshot, dict) or snapshot.get("schema") != "catalog.client_stats/1":
        raise ValueError("invalid client stats snapshot")
    return project({"tables": {"Stats": snapshot["stats"]}, "descriptions": snapshot["descriptions"]})


def clean(text):
    """The text with `[Key|Label]` and `[Label]` markup reduced to the label."""
    return re.sub(r"\[([^\]|]*\|)?([^\]]*)\]", r"\2", text).replace("\\n", " ").strip()


_TYPES = {"": None, "physical": "Physical", "fire": "Fire", "cold": "Cold", "lightning": "Lightning",
          "chaos": "Chaos", "elemental": "Elemental"}
_QUALIFIERS = {"": (), "attack": ("Attack",), "spell": ("Spell",), "melee": ("Melee",), "projectile": ("Projectile",),
               "area": ("Area",), "attack area": ("Attack", "Area"), "spell area": ("Spell", "Area")}
_RESISTS = ("Fire", "Cold", "Lightning", "Chaos")
# Subject phrase (lowercase) -> rows (name, tags). Phrases are the game's words; names are the engine's.
LEXICON = {}
for _q, _tags in _QUALIFIERS.items():
    for _t, _label in _TYPES.items():
        _words = " ".join(w for w in (_q, _t, "damage") if w)
        LEXICON[_words] = ((f"{_label or ''}Damage", _tags),)
        if _t == "physical" and not _q:
            LEXICON["global physical damage"] = LEXICON[_words]
# "attack cold damage" and "cold attack damage" are both written in the game's text.
for _q in ("attack", "spell", "melee", "projectile"):
    for _t, _label in _TYPES.items():
        if _t:
            LEXICON[f"{_t} {_q} damage"] = ((f"{_label}Damage", _QUALIFIERS[_q]),)
LEXICON.update({
    "critical hit chance": (("CritChance", ()),),
    "critical damage bonus": (("CritMultiplier", ()),),
    "critical spell damage bonus": (("CritMultiplier", ("Spell",)),),
    "attack speed": (("Speed", ("Attack",)),),
    "cast speed": (("Speed", ("Cast",)),),
    "skill speed": (("Speed", ()),),
    "accuracy rating": (("Accuracy", ()),),
    "maximum life": (("Life", ()),), "maximum mana": (("Mana", ()),),
    "maximum energy shield": (("EnergyShield", ()),),
    "evasion rating": (("Evasion", ()),), "evasion": (("Evasion", ()),), "armour": (("Armour", ()),),
    "armour and evasion rating": (("ArmourAndEvasion", ()),),
    "global armour, evasion and energy shield": tuple((n, ()) for n in ("Armour", "Evasion", "EnergyShield")),
    "spirit": (("Spirit", ()),),
    "strength": (("Str", ()),), "dexterity": (("Dex", ()),), "intelligence": (("Int", ()),),
    "all attributes": tuple((n, ()) for n in ("Str", "Dex", "Int")),
    "strength and dexterity": (("Str", ()), ("Dex", ())),
    "strength and intelligence": (("Str", ()), ("Int", ())),
    "dexterity and intelligence": (("Dex", ()), ("Int", ())),
    "all elemental resistances": (("ElementalResist", ()),),
    "all maximum elemental resistances": (("ElementalResistMax", ()),),
    "maximum elemental resistances": (("ElementalResistMax", ()),),
})
for _r in _RESISTS:
    LEXICON[f"{_r.lower()} resistance"] = ((f"{_r}Resist", ()),)
    LEXICON[f"maximum {_r.lower()} resistance"] = ((f"{_r}ResistMax", ()),)
    LEXICON[f"{_r.lower()} and chaos resistances"] = ((f"{_r}Resist", ()), ("ChaosResist", ()))
_BY_LENGTH = sorted(LEXICON, key=len, reverse=True)

_WEAPONS = {"axes": "Axe", "bows": "Bow", "claws": "Claw", "crossbow": "Crossbow", "crossbows": "Crossbow",
            "daggers": "Dagger", "dagger": "Dagger", "flails": "Flail", "maces": "Mace", "spears": "Spear",
            "quarterstaves": "Staff", "swords": "Sword", "wands": "Wand", "flail": "Flail", "talismans": "Talisman",
            "one handed weapons": "Weapon1H", "two handed weapons": "Weapon2H",
            "one handed melee weapons": ("Weapon1H", "WeaponMelee"),
            "two handed melee weapons": ("Weapon2H", "WeaponMelee"), "melee weapons": "WeaponMelee"}
# Tails that are a hit tag or a skill keyword rather than a condition.
_TAGS = {"for spells": ("Spell",), "for attack damage": ("Attack",), "for attacks": ("Attack",)}
_KEYWORDS = {"with attacks": ("Attack",), "with attack skills": ("Attack",), "with spells": ("Spell",)}
_KINDS = ((re.compile(r"^\{0\}% increased (.+)$"), "INC"), (re.compile(r"^\{0\}% more (.+)$"), "MORE"),
          (re.compile(r"^\{0:\+d\}%? to (.+)$"), "BASE"))


def _subject(rest):
    low = rest.lower()
    for phrase in _BY_LENGTH:
        if low == phrase or low.startswith(phrase + " "):
            return phrase, rest[len(phrase):].strip()
    return None, rest


def _template(name, kind, tags, keywords=(), weapons=()):
    return {"name": name, "kind": kind, "tags": sorted(tags), "keywords": sorted(keywords), "weapons": sorted(weapons)}


def derive(stat, row, entry):
    """(templates, requires, "") or (None, (), reason) for one stat from its Stats row and description entry.

    A template is {name, kind, tags, keywords, weapons}; `requires` is a tuple of the game's own condition words."""
    if row is None:
        return None, (), NOT_STAT
    if row["IsLocal"] or row["IsWeaponLocal"]:
        return None, (), LOCAL
    if SEMANTICS.get(row["Semantic"]) in ("FLAG", "OVERRIDE_VALUE"):
        return None, (), SEMANTIC
    if not entry:
        return None, (), NO_TEXT
    if entry.get("alt"):
        return None, (), SEVERAL
    if len(entry["stats"]) > 1:
        return None, (), MULTI
    first = next((ln for ln in entry["lines"] if ln[0] in ("#", "1|#")), None)
    if first is None:
        return None, (), SHAPE
    if first[2]:
        return None, (), SCALED + " (" + " ".join(first[2]) + ")"
    text = clean(first[1])
    for pattern, kind in _KINDS:
        m = pattern.match(text)
        if m:
            break
    else:
        return None, (), SHAPE
    phrase, tail = _subject(m[1])
    if phrase is None:
        return None, (), f"{SUBJECT}: {m[1]}"
    tags, keywords, weapons, needs = [], [], [], []
    low = tail.lower()
    if low:
        if low in _TAGS:
            tags = _TAGS[low]
        elif low in _KEYWORDS:
            keywords = _KEYWORDS[low]
        elif low.startswith("with ") and low[5:] in _WEAPONS:
            w = _WEAPONS[low[5:]]
            weapons = (w,) if isinstance(w, str) else w
        elif low.startswith(("while ", "if ", "when ", "per ", "against ", "for each ", "during ", "after ")):
            needs = [tail]
        else:
            return None, (), f"{TAIL}: {tail}"
    out = [_template(n, kind, set(t) | set(tags), keywords, weapons) for n, t in LEXICON[phrase]]
    return out, tuple(needs), ""


def rows(stat, value, source, templates, requires):
    """Rows (the passives row shape plus `requires`) of one stat line from derive()'s templates."""
    out = []
    for t in templates:
        row = {"source": source, "stat": stat, "name": t["name"], "kind": t["kind"], "value": value,
               "damage_types": _DAMAGE.get(t["name"]), "tags_required": tuple(t["tags"]),
               "keywords_required": tuple(t["keywords"]), "requires": tuple(requires)}
        if t["weapons"]:
            assert set(t["weapons"]) <= set(WEAPON_FLAGS)
            row["weapon_class"] = tuple(t["weapons"])
        out.append(row)
    return out


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="write the snapshot here")
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snapshot), encoding="utf-8")
    print(snapshot["steam_build"], len(snapshot["stats"]), "stats")
