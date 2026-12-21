"""Stun, heavy stun, poise, daze and pin rules read from the client (#345).

What the client holds, and where:
* GameConstants: the light stun, heavy stun and pin rows (`LightStunMinimumChance(Player)`, `LightStunRatioScale(Player)`,
  `HeavyStunDamageScale(Player)`, `HeavyStunThresholdModifier(Player)`, `HeavyStunModifierDuration(Player)`, `PinDamageScale`,
  `PinDuration(Player)`, `PinThresholdModifier`, `PinModifierDuration`);
* KeywordPopups: Stun, LightStun, HeavyStun, HeavyStunPlayer, StunThreshold, PrimedStun, Daze, Pinned. The numbers they state (the
  physical and melee stun bonuses, the minimum light stun chance, the primed shares by rarity, daze 8 seconds and 50 percent more
  buildup, pin 3 seconds) are parsed and cross-checked against the constants and the object files;
* DefaultMonsterStats `PoiseThreshold` per monster level and MonsterVarieties `PoiseThreshold` (percent of that level's row);
* the monster rarity modifiers (`MonsterMagic2`, `MonsterRare2`, `MonsterUnique2`: stat `poise_threshold_+%_final_from_rarity`);
* Metadata/Monsters/Monster.ot and Metadata/Characters/Character.ot: stun bonuses by damage type, base heavy stun duration, base light
  stun duration, poise decay delay and rate; in Character.ot also the Light Stun repeat rule (50 percent a stun in the past 4000 ms);
* the stat ids this model reads; each must exist in the Stats table.
`catalog.monster_varieties/1` is not changed: the variety poise column is stored here, by variety id.
Not found in the client in a readable form: what `LightStunRatioScale` and `LightStunRatioScalePlayer` scale (searched GameConstants,
the popups, the stat texts, the object files and the Stats table), the Daze buff's stat value (`dazed_stun_threshold_+permyriad_final`
is on the buff row without a value). See docs/specs/stun.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from .charge_sources import wording

SCHEMA = "catalog.stun/1"
CSD = "Data/StatDescriptions/stat_descriptions.csd"
MONSTER_OT, CHARACTER_OT = "metadata/monsters/monster.ot", "metadata/characters/character.ot"
CONSTANTS = ("LightStunMinimumChance", "LightStunRatioScale", "LightStunMinimumChancePlayer", "LightStunRatioScalePlayer",
             "HeavyStunDamageScale", "HeavyStunThresholdModifier", "HeavyStunModifierDuration", "HeavyStunDamageScalePlayer",
             "HeavyStunThresholdModifierPlayer", "HeavyStunModifierDurationPlayer", "PinDamageScale", "PinDuration",
             "PinDurationPlayer", "PinThresholdModifier", "PinModifierDuration")
POPUPS = ("Stun", "LightStun", "HeavyStun", "HeavyStunPlayer", "StunThreshold", "PrimedStun", "Daze", "Pinned", "Cold")
OT_STATS = ("melee_hit_damage_stun_multiplier_+%_final_from_ot", "physical_hit_damage_stun_multiplier_+%_final_from_ot",
            "base_heavy_stun_duration_ms", "poise_decay_delay_ms", "poise_decay_%_per_second", "stun_base_duration_override_ms")
# Character.ot only: the Light Stun repeat rule on the player (each stun in the past `x_ms` raises the threshold, a final increase).
OT_CHARACTER = ("light_stun_threshold_+%_final_per_number_of_times_stunned_in_past_duration_from_ot",
                "x_ms_for_number_of_times_stunned_in_past_duration_from_ot")
RARITIES = {"magic": "MonsterMagic2", "rare": "MonsterRare2", "unique": "MonsterUnique2"}
RARITY_STAT = "poise_threshold_+%_final_from_rarity"
TABLES = (("GameConstants", ("Id", "Value", "Divisor")),
          ("KeywordPopups", ("Id", "Term", "Definition")),
          ("DefaultMonsterStats", ("DisplayLevel", "PoiseThreshold")),
          ("MonsterVarieties", ("Id", "PoiseThreshold")),
          ("Mods", ("Id", "Stat1", "Stat2", "Stat3", "Stat4", "Stat1Value", "Stat2Value", "Stat3Value", "Stat4Value")),
          ("Stats", ("Id",)))

# Engine vocabulary: role per client stat id. A `local` stat belongs to the worn weapon. `scope` limits who it applies to.
#   buildup_inc: increased heavy stun buildup (and light stun chance) of the player's hits; pin_inc, pin_duration_inc, daze_chance,
#   daze_magnitude, daze_duration: as named; threshold_inc / threshold_add / threshold_es_pct / threshold_from_es: the player's stun
#   threshold; avoid, cannot_stun, cannot_light_stun: the player's avoidance; recovery_inc, duration_self_inc: the player's stun duration.
# CONDITION names the condition a stat needs (declared in the scenario); SCOPE restricts a buildup stat to a hit kind or weapon class.
VOCAB = {
    "hit_damage_stun_multiplier_+%": ("buildup_inc", False),
    "local_hit_damage_stun_multiplier_+%": ("buildup_inc", True),
    "melee_hit_damage_stun_multiplier_+%": ("buildup_inc", False),
    "projectile_hit_damage_stun_multiplier_+%": ("buildup_inc", False),
    "mace_hit_damage_stun_multiplier_+%": ("buildup_inc", False),
    "quarterstaff_hit_damage_stun_multiplier_+%": ("buildup_inc", False),
    "hit_damage_pin_multiplier_+%": ("pin_inc", False),
    "pin_duration_+%": ("pin_duration_inc", False),
    "dazed_stun_threshold_+permyriad_final": ("daze_permyriad", False),
    "base_chance_to_daze_%": ("daze_chance", False),
    "local_weapon_daze_chance_%": ("daze_chance", True),
    "daze_magnitude_+%": ("daze_magnitude", False),
    "daze_duration_+%": ("daze_duration", False),
    "stun_threshold_+%": ("threshold_inc", False),
    "stun_threshold_+%_when_not_stunned_recently": ("threshold_inc", False),
    "stun_threshold_+%_when_on_full_life": ("threshold_inc", False),
    "stun_threshold_+%_while_channelling": ("threshold_inc", False),
    "stun_threshold_+": ("threshold_add", False),
    "add_%_maximum_energy_shield_to_stun_threshold": ("threshold_es_pct", False),
    "stun_threshold_based_on_energy_shield_instead_of_life": ("threshold_from_es", False),
    "base_avoid_stun_%": ("avoid", False),
    "base_cannot_be_stunned": ("cannot_stun", False),
    "cannot_be_light_stunned": ("cannot_light_stun", False),
    "base_stun_recovery_+%": ("recovery_inc", False),
    "stun_duration_on_self_+%": ("duration_self_inc", False),
}
CONDITION = {
    "stun_threshold_+%_when_not_stunned_recently": "not_stunned_recently",
    "stun_threshold_+%_when_on_full_life": "full_life",
    "stun_threshold_+%_while_channelling": "channelling",
}
MELEE = frozenset({"melee_hit_damage_stun_multiplier_+%"})
PROJECTILE = frozenset({"projectile_hit_damage_stun_multiplier_+%"})
WEAPON_SCOPE = {"mace_hit_damage_stun_multiplier_+%": ("One Hand Mace", "Two Hand Mace"),
                "quarterstaff_hit_damage_stun_multiplier_+%": ("Warstaff",)}
STATS = tuple(sorted(VOCAB))


def _int(pattern, text, what):
    found = re.findall(pattern, text)
    if len(found) != 1:
        raise ValueError(f"popup text lacks {what}")
    return int(found[0])


def rules_from_text(popups):
    """The numbers the popups state. A pattern that does not match exactly once refuses the snapshot."""
    stun, light, heavy, thr = popups["Stun"], popups["LightStun"], popups["HeavyStun"], popups["StunThreshold"]
    primed, daze, pin = popups["PrimedStun"], popups["Daze"], popups["Pinned"]
    m = re.search(r"Normal enemies are Primed for \[Stun\] when they have at least (\d+)% Heavy Stun buildup\. Magic enemies are instead "
                  r"Primed at (\d+)% buildup, Rare at (\d+)%, and Unique at (\d+)%", primed)
    if not m:
        raise ValueError("popup text lacks the primed shares")
    out = {
        "player_physical_more": _int(r"Player \[Physical\] damage and \[Melee\] Damage each have (\d+)% more", stun, "player stun bonus"),
        "monster_physical_more": _int(r"Monster \[Physical\] damage and \[Melee\] Damage have (\d+)% more and \d+% more", stun,
                                      "monster physical stun bonus"),
        "monster_melee_more": _int(r"Monster \[Physical\] damage and \[Melee\] Damage have \d+% more and (\d+)% more", stun,
                                   "monster melee stun bonus"),
        "light_minimum_chance_text": _int(r"Chances lower than (\d+)% are treated as 0%", light, "light stun minimum"),
        "threshold_minimum_chance_text": _int(r"A \[Stun\] chance of less than (\d+)% is treated as 0%", thr, "threshold minimum"),
        "light_full_chance_at_life_percent": _int(r"up to (\d+)% base chance for \[Hit\|Hits\] that deal (?:\d+)% of the target's maximum Life",
                                                  light, "light stun full chance"),
        "light_full_chance_damage_percent": _int(r"up to (?:\d+)% base chance for \[Hit\|Hits\] that deal (\d+)% of the target's maximum Life",
                                                 light, "light stun full damage"),
        "heavy_physical_more": _int(r"\[Physical\] damage, and player \(but not monster\) \[Melee\] Damage, each cause (\d+)% more", heavy,
                                    "heavy stun bonus"),
        "primed_normal": int(m.group(1)), "primed_magic": int(m.group(2)), "primed_rare": int(m.group(3)), "primed_unique": int(m.group(4)),
        "daze_duration": _int(r"Daze lasts for (\d+) seconds", daze, "daze duration"),
        "daze_more_buildup": _int(r"a Dazed enemy will take (\d+)% more", daze, "daze buildup"),
        "pin_duration": _int(r"Pinned lasts for (\d+) seconds by default", pin, "pin duration"),
        "pin_duration_player": _int(r"or (\d+) seconds on players", pin, "pin duration on players"),
        "cold_cannot_heavy_stun": "cannot build up [HeavyStun|Heavy Stun]" in popups["Cold"],
        "threshold_is_maximum_life": "Your base Stun Threshold is equal to your maximum Life" in thr,
        "players_not_heavy_stunned": "Players and their [Minion|Minions] usually cannot be [HeavyStun|Heavily Stunned]" in popups["HeavyStunPlayer"],
    }
    if not (out["cold_cannot_heavy_stun"] and out["threshold_is_maximum_life"] and out["players_not_heavy_stunned"]):
        raise ValueError("a stun popup no longer states a rule this model reads")
    return out


def parse_ot(text, wanted):
    """{stat id: int} of the `stat = value` lines of an object file."""
    found = {}
    for line in text.replace("\r", "").split("\n"):
        m = re.match(r"^\s*(\S+) = (-?\d+)\s*$", line)
        if m and m.group(1) in wanted:
            found[m.group(1)] = int(m.group(2))
    return found


def build(constants, popups, levels, varieties, rarity, ot, stat_ids, csd_text):
    """The snapshot body (pure; `capture` reads the tables). constants: {id: (value, divisor)}; levels: [(level, poise)];
    varieties: [[id, poise]]; rarity: {rarity: percent}; ot: {"monster": {...}, "character": {...}}."""
    known = set(stat_ids)
    missing = [s for s in (*STATS, *OT_STATS, *OT_CHARACTER, RARITY_STAT) if s not in known]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    for name in CONSTANTS:
        if name not in constants:
            raise ValueError(f"GameConstants lacks {name}")
    c = {k: (constants[k][0] // constants[k][1] if constants[k][0] % constants[k][1] == 0 else constants[k][0] / constants[k][1])
         for k in constants}
    rules = rules_from_text(popups)
    for who in ("monster", "character"):
        lacking = [x for x in OT_STATS if x not in ot[who]]
        if lacking:
            raise ValueError(f"the {who} object file lacks " + ", ".join(lacking))
    lacking = [x for x in OT_CHARACTER if x not in ot["character"]]
    if lacking:
        raise ValueError("the character object file lacks " + ", ".join(lacking))
    chp = ot["character"]
    if (chp["physical_hit_damage_stun_multiplier_+%_final_from_ot"] != rules["player_physical_more"]
            or chp["melee_hit_damage_stun_multiplier_+%_final_from_ot"] != rules["player_physical_more"]
            or ot["monster"]["physical_hit_damage_stun_multiplier_+%_final_from_ot"] != rules["monster_physical_more"]
            or ot["monster"]["melee_hit_damage_stun_multiplier_+%_final_from_ot"] != rules["monster_melee_more"]):
        raise ValueError("the stun bonuses of the popup differ from the object files")
    if rules["pin_duration"] != c["PinDuration"] or rules["pin_duration_player"] != c["PinDurationPlayer"]:
        raise ValueError("the pin duration of the popup differs from GameConstants")
    if rules["light_minimum_chance_text"] != c["LightStunMinimumChancePlayer"] or rules["light_minimum_chance_text"] != c["LightStunMinimumChance"]:
        raise ValueError("the light stun minimum of the popup differs from GameConstants")
    if [lv for lv, _ in levels] != list(range(1, len(levels) + 1)):
        raise ValueError("DefaultMonsterStats: levels are not 1..n")
    return {"schema": SCHEMA, "constants": {k: c[k] for k in sorted(c)}, "rules": rules,
            "popups": {k: popups[k] for k in sorted(popups)}, "poise_threshold": [v for _, v in levels],
            "varieties": [[i, p] for i, p in varieties], "rarity_poise_final": {k: rarity[k] for k in sorted(rarity)},
            "ot": {"monster": {k: ot["monster"][k] for k in sorted(ot["monster"])},
                   "character": {k: ot["character"][k] for k in sorted(ot["character"])}},
            "stats": {s: {"wording": wording(csd_text, s)} for s in STATS}}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (CSD, MONSTER_OT, CHARACTER_OT), TABLES)
    for path in (CSD, MONSTER_OT, CHARACTER_OT):
        if raw["contents"].get(path) is None:
            raise ValueError(f"{path} not found in the client")
    t = raw["tables"]
    constants = {r["Id"]: (r["Value"], r["Divisor"]) for r in t["GameConstants"] if r["Id"] in CONSTANTS}
    popups = {r["Id"]: r["Definition"] for r in t["KeywordPopups"] if r["Id"] in POPUPS}
    for name in POPUPS:
        if name not in popups:
            raise ValueError(f"KeywordPopups lacks {name}")
    ids = [r["Id"] for r in t["Stats"]]
    rarity = {}
    for r in t["Mods"]:
        for name, mod in RARITIES.items():
            if r["Id"] == mod:
                for k in (1, 2, 3, 4):
                    ref = r[f"Stat{k}"]
                    if ref is not None and ids[ref] == RARITY_STAT:
                        rarity[name] = r[f"Stat{k}Value"][0]
    if sorted(rarity) != sorted(RARITIES):
        raise ValueError("a monster rarity modifier lacks " + RARITY_STAT)
    levels = [(int(r["DisplayLevel"]), r["PoiseThreshold"]) for r in t["DefaultMonsterStats"]]
    ot = {"monster": parse_ot(raw["contents"][MONSTER_OT], OT_STATS), "character": parse_ot(raw["contents"][CHARACTER_OT], OT_STATS + OT_CHARACTER)}
    body = build(constants, popups, levels, [(r["Id"], r["PoiseThreshold"]) for r in t["MonsterVarieties"]], rarity, ot, ids,
                 raw["contents"][CSD])
    return {**body, "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                                "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("rules"), dict)):
        raise ValueError("invalid or stale stun snapshot")
    return snapshot


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        import json
        args.out.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(snap["sources"]["steam_build"], len(snap["stats"]), content_hash(snap))


if __name__ == "__main__":
    main()
