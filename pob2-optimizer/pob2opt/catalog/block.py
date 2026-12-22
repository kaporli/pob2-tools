"""Block, deflection, evasion caps and Parry facts read from the client (#372).

What the client holds, and where:
* GameConstants: `BasePercentDamageDeflected`, `ParryBaseDamageTakenPluspercentFinalMagnitude`, `ParryBaseDurationMS`;
* KeywordPopups: Parry, ParryingShield, ParriedDebuff, Block, HeavyStunPlayer, Ward, Deflect. The rules this model leans on are looked up in
  the text; a text that no longer states one refuses the snapshot;
* GrantedEffects, GrantedEffectsPerLevel, GrantedEffectStatSets: the action time and stun constants of the Parry and Raise Shield skills, and
  the skill parts (effect, stat set number from 1) that always hit, or consume Parried on hit;
* BaseItemTypes, ItemClasses: the class of every off hand base (Buckler, Targe, TowerShield, CrestShield, Focus);
* the stat ids `combat.block` reads; each must exist in the Stats table.
The block of a shield base and the base maximum are in `catalog.condition_keywords` (/3), the player's stun bar in `catalog.stun`. The rules
that combine the stats are in the executable: docs/evidence/BLOCK-372/README.md, checked by scripts/check_block_rules.py.
"""
from __future__ import annotations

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
ACTIONS = {"parry": "ParryPlayer", "parry_swords": "ParrySwordPlayer", "raise": "ShieldBlockPlayer"}
ACTION_STATS = ("active_skill_heavy_stun_decay_after_action_delay_ms", "stun_threshold_+%_final_while_performing_action")
SKILL_LISTS = ("global_always_hit", "consume_parried_on_hit")
PHRASES = {
    "Parry": ("Skill granted by [Buckler|Bucklers], [Targe|Targes] and dual wielded [Sword|Swords]",),
    "ParryingShield": ("[Buckler|Bucklers] or [Targe|Targes]",),
    "Block": ("completely prevents the damage of an incoming [Hit]",),
    "HeavyStunPlayer": ("stun bar only empties when they are not taking these actions", "cannot [Block], [Deflect] or [Evasion|Evade]"),
    "Ward": ("you will drop to 1 Life and your Runic Ward will take the remaining damage",),
    "Deflect": ("preventing 40% of the damage",),
    "GlancingBlows": ("Chance to [Evasion|Evade] is [Unlucky]", "Chance to [Deflect] is [Lucky]"),
}
TABLES = (("GameConstants", ("Id", "Value", "Divisor")), ("KeywordPopups", ("Id", "Definition")), ("Stats", ("Id",)),
          ("ItemClasses", ("Id",)), ("BaseItemTypes", ("Id", "ItemClass")),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets")), ("GrantedEffectsPerLevel", ("GrantedEffect", "AttackTime")),
          ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "ConstantStatsValues")))


def build(constants, popups, stat_ids, offhand, actions, skills, csd_text, vocab=None):
    """The snapshot body (pure; `capture` reads the tables). constants: {id: value}; offhand: {base id: class}; actions: {name: {"effect",
    "action_ms", stat: value}}; skills: {stat: [[effect id, part]]}."""
    if vocab is None:
        from ..combat.block import STATS as vocab
    known = set(stat_ids)
    missing = [s for s in (*vocab, *ACTION_STATS, *SKILL_LISTS) if s not in known]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    for name in CONSTANTS:
        if name not in constants:
            raise ValueError(f"GameConstants lacks {name}")
    for name, phrases in PHRASES.items():
        for phrase in phrases:
            if phrase not in popups.get(name, ""):
                raise ValueError(f"the popup {name} no longer states: {phrase}")
    if f"preventing {constants['BasePercentDamageDeflected']}% of the damage" not in popups["Deflect"]:
        raise ValueError("the Deflect popup differs from GameConstants")
    for name in ACTIONS:
        if actions.get(name, {}).get("action_ms", 0) <= 0:
            raise ValueError(f"no action time for {name}")
    if not set(PARRY_SHIELDS) <= set(offhand.values()):
        raise ValueError("no Buckler or Targe bases")
    return {"schema": SCHEMA, "constants": {k: constants[k] for k in CONSTANTS}, "offhand": dict(sorted(offhand.items())),
            "actions": {k: actions[k] for k in sorted(ACTIONS)}, "skills": {k: sorted(skills[k]) for k in SKILL_LISTS},
            "stats": {s: wording(csd_text, s) for s in sorted(vocab)}}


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
    actions = {}
    for name, effect in ACTIONS.items():
        if effect not in index or len(times.get(index[effect], ())) != 1:
            raise ValueError(f"{effect}: no single action time")
        row = sets[t["GrantedEffects"][index[effect]]["StatSet"]]
        own = {ids[s]: v for s, v in zip(row["ConstantStats"], row["ConstantStatsValues"])}
        actions[name] = {"effect": effect, "action_ms": next(iter(times[index[effect]])), **{s: own.get(s, 0) for s in ACTION_STATS}}
    skills = {s: [] for s in SKILL_LISTS}
    for r in t["GrantedEffects"]:
        if r["IsSupport"] or r["StatSet"] is None:
            continue
        for part, ref in enumerate([r["StatSet"], *(r["AdditionalStatSets"] or ())], 1):
            have = {ids[s] for s in (*(sets[ref]["ImplicitStats"] or ()), *(sets[ref]["ConstantStats"] or ()))}
            for s in SKILL_LISTS:
                if s in have:
                    skills[s].append([r["Id"], part])
    body = build(constants, {r["Id"]: r["Definition"] for r in t["KeywordPopups"]}, ids, offhand, actions, skills, raw["contents"][CSD])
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
