"""Game values the client states in its own text and tables (#318): the values `catalog.engine_constants` and the scenario
inputs used to declare.

Sources (Steam build in the snapshot), each kept with the SHA-256 of the text it was read from:
* `KeywordPopups` rows `Charges` (default charge duration and maximum), `MaximumResistances` (cap), `Strength`, `Dexterity`,
  `Intelligence` (inherent attribute bonuses), `Power` (monster Power by rarity), `Withered` (magnitude and stacks), `Glory`,
  `Quality`, `Chain` (chain distance), `Chaos` (energy shield taken by chaos damage), `EngulfedInDarkness`;
* `ClientStrings` row `CharacterPanelArmourDesc` (armour reduction cap);
* `Mods` rows `MonsterMagic*`, `MonsterRare*`, `MonsterUnique*` (monster rarity multipliers, as `+% final` stats);
* `PassiveSkills` rows with an `archon_*` stat (`archon_grants_*`, `archon_effect_on_you_+%`, `archon_duration_+%`, delay and recovery
  stats): the values that change an Archon buff. The baseline of the Archon of Chayula buff itself is 0 (BuffTemplates);
* `GrantedEffectsPerLevel.Reservation` of the `Herald*Player` skills (Spirit reserved, the same at every level);
* `GrantedEffectStatSets` rows `ArchonOfChayulaPlayer` and `EngulfedInDarknessFromHitWithChaosSkillsPlayer` (constant stats).
The parsing of each text is a fixed pattern; a text that no longer matches is refused, and `capture` refuses any text whose
SHA-256 differs from the pinned snapshot (`--refresh` accepts the change).
See docs/specs/client-values.md.
"""
from __future__ import annotations

import hashlib
import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.client_values/1"
POPUPS = ("Charges", "MaximumResistances", "Strength", "Dexterity", "Intelligence", "Power", "Withered", "Glory", "Quality",
          "Chain", "Chaos", "EngulfedInDarkness")
ARMOUR_STRING = "CharacterPanelArmourDesc"
RARITY_MODS = {"magic": "MonsterMagic", "rare": "MonsterRare", "unique": "MonsterUnique"}
RARITY_STATS = ("monster_life_+%_final_from_rarity", "monster_rarity_damage_+%_final", "monster_energy_shield_+%_final_from_rarity")
STAT_SETS = {"archon": "ArchonOfChayulaPlayer", "engulf": "EngulfedInDarknessFromHitWithChaosSkillsPlayer"}
TABLES = (
    ("KeywordPopups", ("Id", "Definition")),
    ("ClientStrings", ("Id", "Text")),
    ("Stats", ("Id",)),
    ("Mods", ("Id", "Stat1", "Stat2", "Stat3", "Stat4", "Stat1Value", "Stat2Value", "Stat3Value", "Stat4Value")),
    ("GrantedEffectStatSets", ("Id", "ConstantStats", "ConstantStatsValues")),
    ("PassiveSkills", ("Id", "Name", "Stats", "Stat1Value", "Stat2Value", "Stat3Value", "Stat4Value", "Stat5Value")),
    ("GrantedEffects", ("Id",)),
    ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "Reservation")),
)
_WORDS = {"one": 1, "two": 2, "twice": 2, "three": 3}


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _plain(text):
    return re.sub(r"\s+", " ", re.sub(r"\[[^\]|]*\|([^\]]*)\]", r"\1", text).replace("[", "").replace("]", "")).strip()


def _find(pattern, text, where, flags=0):
    m = re.search(pattern, text, flags)
    if not m:
        raise ValueError(f"{where}: text no longer matches {pattern!r}")
    return m


def _num(token):
    if token in _WORDS:
        return _WORDS[token]
    if token.isdigit():
        return int(token)
    raise ValueError(f"unreadable count {token!r} in a client text (a number or one of {sorted(_WORDS)} is expected)")


def parse_popups(popups):
    """Parsed values from the plain texts of the keyword popups (pure)."""
    t = {k: _plain(v) for k, v in popups.items()}
    charges = _find(r"last for (\d+) seconds by default.*up to (\d+) of each type", t["Charges"], "Charges")
    resist = _find(r"default maximum .* is (\d+)%\. Maximum resistances cannot be raised above (\d+)%", t["MaximumResistances"],
                   "MaximumResistances")
    power = _find(r"Normal: (\d+) Magic: (\d+) Rare: (\d+) Unique monsters always have (\d+) Power.* they have (\d+) Power",
                  t["Power"], "Power")
    average = _find(r"An average monster has a Power of (\d+)", t["Power"], "Power")
    withered = _find(r"Withered applies (\d+)% increased (Damage Over Time) Taken, and can be inflicted up to (\d+) times",
                     t["Withered"], "Withered")
    glory = _find(r"once every ([\d.]+) seconds per monster.*lose (\d+) Glory per second if they haven't gained Glory in the "
                  r"past (\d+) seconds", t["Glory"], "Glory")
    quality = _find(r"up to a default maximum of (\d+)%.*gain (\d+)% more \w+ damage per Quality", t["Quality"], "Quality")
    chain = _find(r"base chaining distance of (\d+) metres whereas other effects have a chaining distance of (\d+) metres",
                  t["Chain"], "Chain")
    chaos = _find(r"removes (twice|\w+) as much Energy Shield as the damage value", t["Chaos"], "Chaos")
    engulf = _find(r"Consumed (\w+) additional times? from Rare enemies.* or (\w+) additional times? from Unique", t["EngulfedInDarkness"],
                   "EngulfedInDarkness")
    attr = {}
    for name, bonus in (("Strength", r"\+(\d+) to maximum Life per 1 Strength"), ("Dexterity", r"\+(\d+) to Accuracy Rating per 1 Dexterity"),
                        ("Intelligence", r"\+(\d+) to maximum Mana per 1 Intelligence")):
        attr[name] = int(_find(bonus, t[name], name).group(1))
    return {
        "charge_duration_s": int(charges.group(1)), "charges_per_type": int(charges.group(2)),
        "default_max_resistance_pct": int(resist.group(1)), "max_resistance_cap_pct": int(resist.group(2)),
        "life_per_strength": attr["Strength"], "accuracy_per_dexterity": attr["Dexterity"],
        "mana_per_intelligence": attr["Intelligence"],
        "monster_power": {"average": int(average.group(1)), "normal": int(power.group(1)), "magic": int(power.group(2)),
                          "rare": int(power.group(3)), "unique": int(power.group(4)), "player": int(power.group(5))},
        "withered": {"per_stack_pct": int(withered.group(1)), "applies_to": withered.group(2), "max_stacks": int(withered.group(3))},
        "glory": {"interval_s": float(glory.group(1)), "idle_loss_per_s": int(glory.group(2)), "idle_after_s": int(glory.group(3))},
        "quality": {"default_max": int(quality.group(1)), "per_quality_pct": int(quality.group(2))},
        "chain_distance_m": {"projectile": int(chain.group(1)), "other": int(chain.group(2))},
        "chaos_es_multiplier": _num(chaos.group(1)),
        "engulf_extra_consumes": {"rare": _num(engulf.group(1)), "unique": _num(engulf.group(2))},
    }


def parse_armour_cap(text):
    return int(_find(r"cannot be higher than (\d+)%", _plain(text), ARMOUR_STRING).group(1))


def rarity(mods, stat_ids):
    """{rarity: {stat: value}} from the monster rarity mod rows (`Monster<Rarity><n>`), each stat's value a (min, max) pair."""
    out = {}
    for key, prefix in RARITY_MODS.items():
        found = {}
        for row in mods:
            if not re.fullmatch(prefix + r"\d+", row["Id"]):
                continue
            for k in range(1, 5):
                stat = row[f"Stat{k}"]
                if stat is not None and stat_ids[stat] in RARITY_STATS:
                    value = row[f"Stat{k}Value"]
                    if len(value) != 2 or value[0] != value[1]:
                        raise ValueError(f"{row['Id']}: expected one value, got {value}")
                    found[stat_ids[stat]] = value[0]
        if set(found) != set(RARITY_STATS):
            raise ValueError(f"{prefix}: missing rarity stats {sorted(set(RARITY_STATS) - set(found))}")
        out[key] = found
    return out


def stat_set(rows, stat_ids, name):
    """{stat id: value} of the constant stats of one stat set."""
    row = next((r for r in rows if r["Id"] == name), None)
    if row is None:
        raise ValueError(f"GrantedEffectStatSets has no {name}")
    stats = [stat_ids[i] for i in row["ConstantStats"]]
    if len(stats) != len(row["ConstantStatsValues"]):
        raise ValueError(f"{name}: stats and values differ in length")
    return dict(zip(stats, row["ConstantStatsValues"]))


def archon_passives(passives, stat_ids):
    """{passive id: {"name", "stats": {stat id: value}}} of every passive with an `archon_*` stat (only those stats are kept)."""
    out = {}
    for row in passives:
        found = {}
        for k, stat in enumerate(row["Stats"] or []):
            if stat_ids[stat].startswith("archon_"):
                found[stat_ids[stat]] = row[f"Stat{k + 1}Value"]
        if found:
            out[row["Id"]] = {"name": row["Name"], "stats": found}
    if not out:
        raise ValueError("no passive with an archon stat")
    return dict(sorted(out.items()))


def herald_reservation(effects, per_level):
    """{Herald skill id: Spirit reserved}, one value for every level of the skill (refused when a skill's levels differ)."""
    ids = {i: r["Id"] for i, r in enumerate(effects) if re.fullmatch(r"Herald\w+Player", r["Id"])}
    seen = {}
    for row in per_level:
        name = ids.get(row["GrantedEffect"])
        if name is not None:
            seen.setdefault(name, set()).add(row["Reservation"])
    if any(len(v) != 1 for v in seen.values()) or not seen:
        raise ValueError("Herald reservation is missing or differs between levels")
    return {k: next(iter(v)) for k, v in sorted(seen.items())}


def build(tables):
    """The snapshot body from the decoded tables (pure; `capture` reads them)."""
    popups = {r["Id"]: r["Definition"] for r in tables["KeywordPopups"]}
    strings = {r["Id"]: r["Text"] for r in tables["ClientStrings"]}
    missing = [p for p in POPUPS if p not in popups]
    if missing or ARMOUR_STRING not in strings:
        raise ValueError("missing client text: " + ", ".join(missing + ([] if ARMOUR_STRING in strings else [ARMOUR_STRING])))
    values = parse_popups({p: popups[p] for p in POPUPS})
    values["armour_reduction_cap_pct"] = parse_armour_cap(strings[ARMOUR_STRING])
    stat_ids = [r["Id"] for r in tables["Stats"]]
    sets = {key: stat_set(tables["GrantedEffectStatSets"], stat_ids, name) for key, name in STAT_SETS.items()}
    archon = {k: sets["archon"][k] for k in ("archon_of_chayula_spawn_chaos_tornado_interval_ms",
                                              "archon_of_chayula_physical_and_chaos_damage_+%_final",
                                              "archon_of_chayula_withered_on_hit_for_4_seconds_%_chance",
                                              "active_skill_requires_X_glory")}
    engulf = {k: sets["engulf"][k] for k in ("base_skill_effect_duration", "base_remnant_duration_ms")}
    return {"schema": SCHEMA, "values": values, "rarity": rarity(tables["Mods"], stat_ids), "archon_of_chayula": archon,
            "engulfed_in_darkness": engulf,
            "archon_passives": archon_passives(tables["PassiveSkills"], stat_ids),
            "herald_reservation": herald_reservation(tables["GrantedEffects"], tables["GrantedEffectsPerLevel"]),
            "text_sha256": {**{p: _sha(popups[p]) for p in POPUPS}, ARMOUR_STRING: _sha(strings[ARMOUR_STRING])}}


def check_texts(snapshot, pinned):
    """Refuse a capture whose source texts differ from the pinned ones (the parsers were written against those texts)."""
    old, new = pinned["text_sha256"], snapshot["text_sha256"]
    changed = sorted(k for k in set(old) | set(new) if old.get(k) != new.get(k))
    if changed:
        raise ValueError("client text changed since the pinned snapshot: " + ", ".join(changed))


def capture(install, tools, pinned=None):
    """The snapshot of the install. With `pinned` (a snapshot), refused when any source text hash differs from it."""
    build_id, versions, digest, raw = read_files(install, tools, (), TABLES)
    body = build(raw["tables"])
    if pinned is not None:
        check_texts(body, pinned)
    return {**body, "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                                                "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("values"), dict)):
        raise ValueError("invalid or stale client values snapshot")
    return snapshot


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--write", type=Path, help="write the snapshot JSON here")
    parser.add_argument("--refresh", action="store_true", help="accept changed texts (otherwise refused against the pinned snapshot)")
    args = parser.parse_args()
    from .client_values_pinned import SNAPSHOT
    snap = capture(args.install.resolve(), args.tools.resolve(), None if args.refresh else SNAPSHOT)
    if args.write:
        args.write.write_text(json.dumps(snap, indent=1, sort_keys=True), encoding="utf-8")
    print(snap["sources"]["steam_build"], content_hash(snap))


if __name__ == "__main__":
    main()
