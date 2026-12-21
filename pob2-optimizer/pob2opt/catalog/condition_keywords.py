"""Thresholds, durations and vocabulary of the conditional-stat wordings, read from the client (#343).

What the client holds, and where (all in the KeywordPopups table, `Definition` of the row named below; text parsed, not typed in):
* LowLife: "A player or monster is on Low Life if it has 35% of its Maximum Life or less."
* LowMana: "You are on Low Mana if you have 35% of your Maximum Mana or less."
* Surrounded: "You are Surrounded if there are at least 5 enemies within 3 metres of you."
* Presence: "... By default this has a 4 metre radius."
* Shock (seconds on non-players), Freeze, Blind, Daze, Taunt: the default duration of the state.
Each parse must match once, else the capture refuses. The ActiveSkillType ids the skill vocabulary names and the stat ids of the
chance vocabulary must exist in the client (`ActiveSkillType`, `Stats`); the stat text is kept in the snapshot.
"""
from __future__ import annotations

import hashlib
import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.condition_keywords/1"
TABLES = (("Stats", ("Id",)), ("KeywordPopups", ("Id", "Definition")), ("ActiveSkillType", ("Id",)))

# Engine vocabulary: the stat ids whose value is a chance per hit to inflict a state on the enemy (sum of all of them).
# Each id must exist in the client; no condition is attached to these stats.
CHANCE_STATS = {
    "shock": ("base_chance_to_shock_%", "chance_to_shock_%"),
    "freeze": ("base_chance_to_freeze_%", "chance_to_freeze_%"),
    "ignite": ("base_chance_to_ignite_%", "chance_to_ignite_%"),
    "blind": ("global_chance_to_blind_on_hit_%", "main_hand_chance_to_blind_on_hit_%", "off_hand_chance_to_blind_on_hit_%"),
    "daze": ("base_chance_to_daze_%",),
    "stun": ("base_chance_to_stun_%",),
    "taunt": ("chance_to_taunt_on_hit_%", "virtual_chance_to_taunt_on_hit_%"),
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


def build(popups, stat_ids, type_ids):
    """The snapshot body from the KeywordPopups rows, the Stats ids and the ActiveSkillType ids (pure; `capture` reads them)."""
    known = set(stat_ids)
    stats = [s for ids in CHANCE_STATS.values() for s in ids]
    missing = [s for s in stats if s not in known]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    types = set(type_ids)
    bad = sorted({t for ts in SKILL_WORDS.values() for t in ts if t not in types})
    if bad:
        raise ValueError("skill types missing from the client: " + ", ".join(bad))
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
            "durations": durations, "chance_stats": {k: list(v) for k, v in CHANCE_STATS.items()},
            "skill_words": {k: list(v) for k, v in SKILL_WORDS.items()}}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (), TABLES)
    t = raw["tables"]
    body = build(t["KeywordPopups"], [r["Id"] for r in t["Stats"]], [r["Id"] for r in t["ActiveSkillType"]])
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
