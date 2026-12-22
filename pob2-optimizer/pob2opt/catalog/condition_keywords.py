"""Thresholds, durations and vocabulary of the conditional-stat wordings, read from the client (#343).

What the client holds, and where (all in the KeywordPopups table, `Definition` of the row named below; text parsed, not typed in):
* LowLife: "A player or monster is on Low Life if it has 35% of its Maximum Life or less."
* LowMana: "You are on Low Mana if you have 35% of your Maximum Mana or less."
* Surrounded: "You are Surrounded if there are at least 5 enemies within 3 metres of you."
* Presence: "... By default this has a 4 metre radius."
* Shock (seconds on non-players), Freeze, Blind, Daze, Taunt: the default duration of the state.
* /2 adds: OpeningBlow (the enemy life threshold by rarity), AilmentThreshold (a player's is half their Life), Flammability (1 percent chance
  to Ignite per 5 percent of the threshold dealt as Fire), Shock, Chill, Freeze, Bleeding on players (seconds), Leech (one second), ESRecharge (the base delay),
  Power (monster power by rarity).
* /3 adds (#357): Ward ("Runic Ward constantly regenerates at a default rate of 5% per second") and LowWard (35 percent of the maximum),
  the block chance of each shield base (`ShieldTypes.Block`), the augment type of each socketable base (`SoulCores.Type`: Rune, SoulCore,
  Idol, ...), the graph ids of the keystone nodes (`PassiveSkills.IsKeystone`) and the base maximum block chance
  (`object_inherent_base_maximum_block_%_from_ot` in Metadata/Characters/Character.ot).
Each parse must match once, else the capture refuses. The ActiveSkillType ids the skill vocabulary names and the stat ids of the
chance vocabulary must exist in the client (`ActiveSkillType`, `Stats`); the stat text is kept in the snapshot.
"""
from __future__ import annotations

import hashlib
import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.condition_keywords/3"
TABLES = (("Stats", ("Id",)), ("KeywordPopups", ("Id", "Definition")), ("ActiveSkillType", ("Id",)), ("ItemClasses", ("Id",)),
          ("BaseItemTypes", ("Id",)), ("ShieldTypes", ("BaseItemType", "Block")), ("SoulCores", ("BaseItemType", "Type")),
          ("SoulCoreTypes", ("Id",)), ("PassiveSkills", ("PassiveSkillGraphId", "IsKeystone")))

# Engine vocabulary: the stat ids whose value is a chance per hit to inflict a state on the enemy (sum of all of them).
# Each id must exist in the client; no condition is attached to these stats.
# state -> ((stat id, skill word the stat needs or None), ...). Shock, freeze, chill and ignite come from the elemental and ailment models, not from here.
CHANCE_STATS = {
    "blind": (("global_chance_to_blind_on_hit_%", None),),
    "taunt": (("chance_to_taunt_on_hit_%", None), ("virtual_chance_to_taunt_on_hit_%", None)),
    "maim": (("maim_on_hit_%", None),),
    "hinder": (("spells_chance_to_hinder_on_hit_%", "spell"), ("chaos_skill_chance_to_hinder_on_hit_%", "chaos")),
}
# Stats that always inflict the state on hit (a flag, value ignored unless 0).
ALWAYS_STATS = {"maim": ("global_maim_on_hit",)}
# Engine vocabulary: the plural weapon words of the client's weapon lists -> the ItemClasses ids they name.
WEAPON_WORDS = {
    "axes": ("One Hand Axe", "Two Hand Axe"), "bows": ("Bow",), "claws": ("Claw",), "crossbows": ("Crossbow",), "daggers": ("Dagger",),
    "flails": ("Flail",), "maces": ("One Hand Mace", "Two Hand Mace"), "quarterstaves": ("Warstaff",), "spears": ("Spear",),
    "swords": ("One Hand Sword", "Two Hand Sword"), "talismans": ("Talisman",), "traps": ("TrapTool",),
    "sceptres": ("Sceptre",), "staves": ("Staff",), "wands": ("Wand",),
}
# Engine vocabulary: the ActiveSkillType ids a skill word of a condition names ("with Lightning Skills").
SKILL_WORDS = {
    "lightning": ("Lightning",), "cold": ("Cold",), "fire": ("Fire",), "chaos": ("Chaos",), "physical": ("Physical",),
    "elemental": ("Fire", "Cold", "Lightning"), "bow": ("Bow",), "movement": ("Movement",), "channelling": ("Channel",),
    "warcry": ("Warcry",), "warcries": ("Warcry",), "shield": ("ShieldSkill",), "herald": ("Herald",), "curse": ("AppliesCurse",),
    "projectile": ("Projectile",), "melee": ("Melee",), "spell": ("Spell",), "attack": ("Attack",), "aura": ("Aura",),
    "detonator": ("Detonator",), "mark": ("Mark",), "banner": ("Banner",), "minion": ("Minion",), "slam": ("Slam",),
    "strike": ("Strike",), "nova": ("Nova",), "grenade": ("Grenade",), "orb": ("Orb",), "trap": ("ThrowsTrap",),
    "plant": ("Plant",), "fragment": ("Fragment",),
}
# state -> (KeywordPopups row, pattern of its default duration on non-players)
DURATIONS = {
    "shock": ("Shock", r"lasts (\d+) seconds on players or (\d+) seconds on non-players", 2),
    "freeze": ("Freeze", r"Freeze lasts (\d+) seconds on non-players and (\d+) seconds on players", 1),
    "blind": ("Blind", r"lasts for (\d+) seconds", 1),
    "daze": ("Daze", r"Daze lasts for (\d+) seconds", 1),
    "chill": ("Chill", r"lasts (\d+) seconds on players or (\d+) seconds on non-players", 2),
    "hinder": ("Hinder", r"Hinder lasts for (\d+) seconds", 1),
    "maim": ("Maim", r"Maim lasts for (\d+) seconds", 1),
    "pin": ("Pinned", r"Pinned lasts for (\d+) seconds", 1),
    "taunt": ("Taunt", r"Taunt lasts for (\d+) seconds", 1),
}


def _text(popups, row):
    found = [r["Definition"] for r in popups if r["Id"] == row]
    if len(found) != 1:
        raise ValueError(f"KeywordPopups row {row} not found once")
    return re.sub(r"\s+", " ", found[0])


def _once(text, pattern, what):
    m = re.search(pattern, text)
    if not m:
        raise ValueError(f"the {what} popup is not as expected")
    return m


def _words(text, what):
    """The plural weapon words of a client weapon list (`[Axe|Axes]` links, or plain words), checked against the vocabulary."""
    found = [w.lower() for w in re.findall(r"\[[^|\]]+\|([^\]]+)\]", text)] or re.findall(r"[A-Z][a-z]+s\b", text)
    found = [w for w in found if w in WEAPON_WORDS]
    if not found:
        raise ValueError(f"no weapon words in the {what} text")
    return found


def weapon_sets(popups):
    """({martial class ids}, {caster class ids}, dual wield count) parsed from KeywordPopups MartialWeapon, CasterWeapon, DualWield and Unarmed."""
    martial_text, caster_text = _text(popups, "MartialWeapon"), _text(popups, "CasterWeapon")
    m = _once(martial_text, r"^(.*?) are Martial Weapons", "MartialWeapon")
    c = _once(caster_text, r"Caster Weapons are (.*?)\.", "CasterWeapon")
    martial = _words(m.group(1), "MartialWeapon")
    caster = [w.lower() for w in re.findall(r"[A-Z][a-z]+s\b", c.group(1)) if w.lower() in WEAPON_WORDS]
    if not caster:
        raise ValueError("no weapon words in the CasterWeapon text")
    dual = _text(popups, "DualWield")
    d = _once(dual, r"Dual Wielding refers to using (\w+) \[MartialWeapon\|Martial Weapons\], one in each hand", "DualWield")
    count = {"two": 2}.get(d.group(1))
    if count is None:
        raise ValueError("the DualWield popup is not as expected")
    _once(_text(popups, "Unarmed"), r"Unarmed while you have no equipped \[MartialWeapon\|Martial\] or \[CasterWeapon\|Caster Weapon\]", "Unarmed")
    return martial, caster, count


PLAYER_DURATIONS = {  # state -> (KeywordPopups row, pattern of its default duration on players)
    "shock": ("Shock", r"lasts (\d+) seconds on players"),
    "chill": ("Chill", r"lasts (\d+) seconds on players"),
    "freeze": ("Freeze", r"(\d+) seconds on players"),
    "bleed": ("Bleeding", r"lasts (\d+) seconds on players"),
    "ignite": ("Ignite", r"lasts for (\d+) seconds by default"),
}
_NUMBER_WORDS = {"half": 0.5, "one": 1}


def player_states(popups):
    """The parts of the /2 snapshot that describe the player as the target and the enemy's life thresholds (each parse must match once)."""
    ob = _once(_text(popups, "OpeningBlow"), r"Normal Enemies this threshold is at (\d+)% or higher, Magic enemies at (\d+)%, "
               r"Rare at (\d+)% and Unique at (\d+)%", "OpeningBlow").groups()
    half = _once(_text(popups, "AilmentThreshold"), r"player's Ailment Threshold is equal to (half) their Life", "AilmentThreshold").group(1)
    flam_text = _text(popups, "Flammability")
    flam = _once(flam_text, r"(\d+)% chance to Ignite the target for every (\d+)% of the target's", "Flammability").groups()
    flam_s = int(_once(flam_text, r"Each instance of Flammability has its own independent duration, lasting (\d+) seconds", "Flammability").group(1))
    _once(flam_text, r"up to 100%", "Flammability")
    power = _once(_text(popups, "Power"), r"Normal: (\d+) Magic: (\d+) Rare: (\d+) Unique monsters always have (\d+) Power", "Power").groups()
    leech = _once(_text(popups, "Leech"), r"over (one) second", "Leech").group(1)
    recharge = _once(_text(popups, "ESRecharge"), r"after a base delay of (\d+) seconds", "ESRecharge").group(1)
    return {"opening_blow_pct": dict(zip(("normal", "magic", "rare", "unique"), map(int, ob))),
            "player_threshold_life_share": _NUMBER_WORDS[half],
            "flammability": {"percent_per_threshold_percent": [int(x) for x in flam], "stack_duration_s": flam_s, "maximum_pct": 100},
            "monster_power": dict(zip(("normal", "magic", "rare", "unique"), map(int, power))),
            "leech_seconds": _NUMBER_WORDS[leech],
            "es_recharge_delay_s": int(recharge),
            "player_durations": {state: int(_once(_text(popups, row), pattern, row).group(1)) for state, (row, pattern) in PLAYER_DURATIONS.items()}}


def ward(popups):
    """Ward regeneration (percent of the maximum per second) and the Low Ward threshold, parsed from KeywordPopups Ward and LowWard."""
    regen = _once(_text(popups, "Ward"), r"Runic Ward constantly regenerates at a default rate of (\d+)% per second", "Ward").group(1)
    _once(_text(popups, "Ward"), r"absorbing fatal damage instead of your Life", "Ward")
    low = _once(_text(popups, "LowWard"), r"Low \[Ward\|Runic Ward\] if you have (\d+)% of your maximum \[Ward\|Runic Ward\] or less", "LowWard").group(1)
    return {"regen_pct_per_s": int(regen), "low_pct": int(low)}


def items(shields=(), cores=(), keystones=(), block_max=None):
    """The /3 item and tree facts: {base id: block chance} of the shield bases, {base id: augment type} of the socketable bases, the
    sorted graph ids of the keystone nodes and the base maximum block chance (None: not read). Each input is checked (one row per
    base, a whole block chance, a named type)."""
    block, kinds = {}, {}
    for base, chance in shields:
        if base in block or type(chance) is not int or not 0 <= chance <= 100:
            raise ValueError(f"ShieldTypes: bad or repeated row for {base}")
        block[base] = chance
    for base, kind in cores:
        if base in kinds or not kind:
            raise ValueError(f"SoulCores: bad or repeated row for {base}")
        kinds[base] = kind
    if block_max is not None and (type(block_max) is not int or not 0 < block_max <= 100):
        raise ValueError("Character.ot: bad base maximum block chance")
    return {"shield_block": dict(sorted(block.items())), "augment_types": dict(sorted(kinds.items())), "keystones": sorted(set(keystones)),
            "block_max_base": block_max}


def build(popups, stat_ids, type_ids, class_ids=None, item_facts=None):
    """The snapshot body from the KeywordPopups rows, the Stats ids and the ActiveSkillType ids (pure; `capture` reads them).
    item_facts: an `items()` result (shield block, augment types, keystone nodes); none given leaves them empty."""
    known = set(stat_ids)
    stats = [s for ids in CHANCE_STATS.values() for s, _ in ids] + [s for ids in ALWAYS_STATS.values() for s in ids]
    missing = [s for s in stats if s not in known]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    types = set(type_ids)
    bad = sorted({t for ts in SKILL_WORDS.values() for t in ts if t not in types})
    if bad:
        raise ValueError("skill types missing from the client: " + ", ".join(bad))
    martial, caster, dual = weapon_sets(popups)
    if class_ids is not None:
        absent = sorted({c for w in martial + caster for c in WEAPON_WORDS[w] if c not in set(class_ids)})
        if absent:
            raise ValueError("item classes missing from the client: " + ", ".join(absent))
    low_life, low_mana = _text(popups, "LowLife"), _text(popups, "LowMana")
    surrounded, presence = _text(popups, "Surrounded"), _text(popups, "Presence")
    sm = _once(surrounded, r"at least (\d+) enemies within (\d+) metres", "Surrounded")
    durations = {}
    for state, (row, pattern, group) in DURATIONS.items():
        text = _text(popups, row)
        durations[state] = {"seconds": int(_once(text, pattern, row).group(group)), "source": f"KeywordPopups.{row}",
                            "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
    return {"schema": SCHEMA,
            "low_life_pct": int(_once(low_life, r"has (\d+)% of its Maximum Life or less", "LowLife").group(1)),
            "low_mana_pct": int(_once(low_mana, r"have (\d+)% of your Maximum Mana or less", "LowMana").group(1)),
            "surrounded": {"enemies": int(sm.group(1)), "metres": int(sm.group(2))},
            "presence_metres": int(_once(presence, r"has a (\d+) metre radius", "Presence").group(1)),
            "durations": durations, "chance_stats": {k: [list(x) for x in v] for k, v in CHANCE_STATS.items()},
            "always_stats": {k: list(v) for k, v in ALWAYS_STATS.items()},
            "weapons": {"martial": sorted({c for w in martial for c in WEAPON_WORDS[w]}), "caster": sorted({c for w in caster for c in WEAPON_WORDS[w]}),
                        "dual_wield_weapons": dual},
            "chill": {"minimum_pct": int(_once(_text(popups, "Chill"), r"minimum of (\d+)%", "Chill").group(1)),
                      "maximum_pct": int(_once(_text(popups, "Chill"), r"default maximum of (\d+)%", "Chill").group(1)),
                      "cold_hits_chill": "does not require a chance to inflict Chill" in _text(popups, "Chill")},
            "shock_chance": {"percent_per_threshold_percent": [int(x) for x in _once(
                _text(popups, "Shock"), r"has (\d+)% chance to Shock for every (\d+)%", "Shock").groups()]},
            "skill_words": {k: list(v) for k, v in SKILL_WORDS.items()}, **player_states(popups), "ward": ward(popups),
            **(item_facts if item_facts is not None else items())}


def _ref(table, i, what):
    if type(i) is not int or not 0 <= i < len(table):
        raise ValueError(f"{what}: bad row reference {i!r}")
    return table[i]


def capture(install, tools):
    from .client_constants import BLOCK_MAX_STAT, CHARACTER, parse_ot
    build_id, versions, digest, raw = read_files(install, tools, (CHARACTER,), TABLES)
    t = raw["tables"]
    if raw["contents"].get(CHARACTER) is None:
        raise ValueError(f"{CHARACTER} not found in the client")
    bases, kinds = t["BaseItemTypes"], t["SoulCoreTypes"]
    facts = items([(_ref(bases, r["BaseItemType"], "ShieldTypes.BaseItemType")["Id"], r["Block"]) for r in t["ShieldTypes"]],
                  [(_ref(bases, r["BaseItemType"], "SoulCores.BaseItemType")["Id"], _ref(kinds, r["Type"], "SoulCores.Type")["Id"])
                   for r in t["SoulCores"]],
                  [r["PassiveSkillGraphId"] for r in t["PassiveSkills"] if r["IsKeystone"]],
                  parse_ot(raw["contents"][CHARACTER], CHARACTER)["stats"].get(BLOCK_MAX_STAT))
    body = build(t["KeywordPopups"], [r["Id"] for r in t["Stats"]], [r["Id"] for r in t["ActiveSkillType"]],
                 [r["Id"] for r in t["ItemClasses"]], facts)
    return {**body, "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                                "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("durations"), dict)):
        raise ValueError("invalid or stale condition keywords snapshot")
    return snapshot


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    print(snap["sources"]["steam_build"], snap["low_life_pct"], content_hash(snap))


if __name__ == "__main__":
    main()
