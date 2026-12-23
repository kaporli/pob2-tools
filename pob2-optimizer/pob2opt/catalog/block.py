"""Block, deflection, evasion caps and Parry facts read from the client (#372).

What the client holds, and where:
* GameConstants: `BasePercentDamageDeflected`, `ParryBaseDamageTakenPluspercentFinalMagnitude`, `ParryBaseDurationMS`;
* KeywordPopups: Parry, ParryingShield, ParriedDebuff, Block, HeavyStunPlayer, Ward, Deflect. The model was read from these
  texts; a changed text refuses the snapshot;
* GrantedEffects, GrantedEffectsPerLevel, GrantedEffectStatSets: the action time and stun constants of the Parry and Raise Shield skills, and
  the skill parts (effect, stat set number from 1) that always hit, or consume Parried on hit;
* BaseItemTypes, ItemClasses: the class of every off hand base (Buckler, Targe, TowerShield, CrestShield, Focus);
* the stat ids `combat.block` reads, each with a hash of its text; each must exist in the Stats table.
The block of a shield base and the base maximum are in `catalog.condition_keywords` (/3), the player's stun bar in `catalog.stun`. The rules
that combine the stats are in the executable: docs/evidence/BLOCK-372/README.md, checked by scripts/check_block_rules.py.
"""
from __future__ import annotations

import hashlib

from ..chayula.client import read_files
from ..domain.identity import content_hash
from .charge_sources import wording

SCHEMA = "catalog.block/1"
CSD = "Data/StatDescriptions/stat_descriptions.csd"
CONSTANTS = ("BasePercentDamageDeflected", "ParryBaseDamageTakenPluspercentFinalMagnitude", "ParryBaseDurationMS")
OFF_HAND = ("Buckler", "Targe", "TowerShield", "CrestShield", "Focus")
SHIELDS = OFF_HAND[:4]
PARRY_SHIELDS = ("Buckler", "Targe")  # KeywordPopups ParryingShield
SWORD = "One Hand Sword"
# The active block skill of the worn items. The client states the item link in the popups only (Shield, Parry, TowerShield, CrestShield).
# "redirection" is a Quarterstaff skill gem, "parry_dagger" and "parry_two_hand" come from a stat of the worn weapon (GRANTS).
ACTIONS = {"parry": "ParryPlayer", "parry_swords": "ParrySwordPlayer", "raise": "ShieldBlockPlayer", "parry_dagger": "ParryDaggerPlayer",
           "parry_two_hand": "ParrySwordTwoHandPlayer", "redirection": "RedirectionPlayer"}
GRANTS = {"local_grants_skill_parry_dagger_if_offhand": ("Weapon 2", "parry_dagger"),
          "local_grants_skill_parry_two_handed_sword": ("Weapon 1", "parry_two_hand")}
ACTION_STATS = ("active_skill_heavy_stun_decay_after_action_delay_ms", "stun_threshold_+%_final_while_performing_action")
MAGNITUDE = "parried_magnitude_+%"
# Physical damage a shield's active block adds, (least, most) per 5 of the shield's own rating.
SHIELD_DAMAGE = {"armour": ("off_hand_minimum_added_physical_damage_per_5_shield_armour", "off_hand_maximum_added_physical_damage_per_5_shield_armour"),
                 "armour_evasion": ("off_hand_minimum_added_physical_damage_per_5_shield_armour_and_evasion_rating",
                                    "off_hand_maximum_added_physical_damage_per_5_shield_armour_and_evasion_rating")}
SKILL_LISTS = ("global_always_hit", "consume_parried_on_hit")
# sha256 (16 digits) of the KeywordPopups definitions the model was read from; what each states is in docs/specs/block.md.
POPUPS = {
    "Parry": "ec2e7fc9dc29afad",
    "ParryingShield": "fe6c7f7b53447041",
    "Block": "a7c9a719e5923261",
    "HeavyStunPlayer": "eae60d63affb207c",
    "Ward": "809927577ec5eec6",
    "Deflect": "5bec2c353686b54b",
    "GlancingBlows": "3adebaae7cea3406",
}
DEFLECTED_PCT = 40  # the share the Deflect popup states
TABLES = (("GameConstants", ("Id", "Value", "Divisor")), ("KeywordPopups", ("Id", "Definition")), ("Stats", ("Id",)),
          ("ItemClasses", ("Id",)), ("BaseItemTypes", ("Id", "ItemClass")),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets")), ("GrantedEffectsPerLevel", ("GrantedEffect", "AttackTime")),
          ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "AdditionalStats", "AdditionalStatsValues")))


def text_hash(text):
    """A client text is kept as a hash only: it shows that the text changed, not what it says."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def build(constants, popups, stat_ids, offhand, actions, skills, csd_text, vocab=None):
    """The snapshot body (pure; `capture` reads the tables). constants: {id: value}; popups: {id: `text_hash` of
    the definition}; offhand: {base id: class}; actions: {name: {"effect",
    "action_ms", stat: value}}; skills: {stat: [[effect id, part]]}."""
    if vocab is None:
        from ..combat.block import STATS as vocab
    known = set(stat_ids)
    missing = [s for s in (*vocab, *ACTION_STATS, *SKILL_LISTS, *GRANTS) if s not in known]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    for name in CONSTANTS:
        if name not in constants:
            raise ValueError(f"GameConstants lacks {name}")
    changed = [name for name, digest in POPUPS.items() if popups.get(name) != digest]
    if changed:
        raise ValueError("popup texts changed, read their rules again: " + ", ".join(changed))
    if constants["BasePercentDamageDeflected"] != DEFLECTED_PCT:
        raise ValueError("the Deflect popup differs from GameConstants")
    for name in ACTIONS:
        if actions.get(name, {}).get("action_ms", 0) <= 0:
            raise ValueError(f"no action time for {name}")
    if not set(PARRY_SHIELDS) <= set(offhand.values()):
        raise ValueError("no Buckler or Targe bases")
    return {"schema": SCHEMA, "constants": {k: constants[k] for k in CONSTANTS}, "offhand": dict(sorted(offhand.items())),
            "actions": {k: actions[k] for k in sorted(ACTIONS)}, "skills": {k: sorted(skills[k]) for k in SKILL_LISTS},
            "stats": {s: text_hash(repr(wording(csd_text, s))) for s in sorted(vocab)}}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (CSD,), TABLES)
    if raw["contents"].get(CSD) is None:
        raise ValueError(f"{CSD} not found in the client")
    t = raw["tables"]
    ids = [r["Id"] for r in t["Stats"]]
    classes = [r["Id"] for r in t["ItemClasses"]]
    offhand = {r["Id"]: classes[r["ItemClass"]] for r in t["BaseItemTypes"]
               if r["ItemClass"] is not None and classes[r["ItemClass"]] in OFF_HAND}
    constants = {}
    for r in t["GameConstants"]:
        if r["Id"] in CONSTANTS:
            if r["Value"] % r["Divisor"]:
                raise ValueError(f"GameConstants {r['Id']} is not whole")
            constants[r["Id"]] = r["Value"] // r["Divisor"]
    sets = t["GrantedEffectStatSets"]
    index = {r["Id"]: i for i, r in enumerate(t["GrantedEffects"])}
    times = {}
    for r in t["GrantedEffectsPerLevel"]:
        times.setdefault(r["GrantedEffect"], set()).add(r["AttackTime"])
    levels = {}
    for r in t["GrantedEffectStatSetsPerLevel"]:
        levels.setdefault(r["StatSet"], []).append({ids[s]: v for s, v in zip(r["AdditionalStats"] or (), r["AdditionalStatsValues"] or ())})
    actions = {}
    for name, effect in ACTIONS.items():
        if effect not in index or len(times.get(index[effect], ())) != 1:
            raise ValueError(f"{effect}: no single action time")
        row = sets[t["GrantedEffects"][index[effect]]["StatSet"]]
        own = {ids[s]: v for s, v in zip(row["ConstantStats"], row["ConstantStatsValues"])}
        actions[name] = {"effect": effect, "action_ms": next(iter(times[index[effect]])), **{s: own.get(s, 0) for s in ACTION_STATS}}
        if own.get(MAGNITUDE):
            actions[name][MAGNITUDE] = own[MAGNITUDE]
        for rating, pair in SHIELD_DAMAGE.items():
            found = {tuple(have.get(s) for s in pair) for have in [own, *levels.get(t["GrantedEffects"][index[effect]]["StatSet"], ())]} - {(None, None)}
            if len(found) > 1:
                raise ValueError(f"{effect}: the shield damage differs between levels")
            if found:
                actions[name]["shield_damage"] = [rating, *found.pop()]
    skills = {s: [] for s in SKILL_LISTS}
    for r in t["GrantedEffects"]:
        if r["IsSupport"] or r["StatSet"] is None:
            continue
        for part, ref in enumerate([r["StatSet"], *(r["AdditionalStatSets"] or ())], 1):
            have = {ids[s] for s in (*(sets[ref]["ImplicitStats"] or ()), *(sets[ref]["ConstantStats"] or ()))}
            for s in SKILL_LISTS:
                if s in have:
                    skills[s].append([r["Id"], part])
    body = build(constants, {r["Id"]: text_hash(r["Definition"]) for r in t["KeywordPopups"]}, ids, offhand, actions, skills, raw["contents"][CSD])
    return {**body, "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                                "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("actions"), dict)):
        raise ValueError("invalid or stale block snapshot")
    return snapshot


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(snap["sources"]["steam_build"], len(snap["stats"]), content_hash(snap))


if __name__ == "__main__":
    main()
