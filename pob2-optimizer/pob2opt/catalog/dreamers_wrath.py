"""Client facts of Dreamer's Wrath and the Herald of Chayula explosion (#338).

Dreamer's Wrath is the additional effect `HeraldOfChayulaActivePlayer` of the gem `HeraldOfChayula` (GemEffects.AdditionalGrantedEffects). The
Herald's second stat set (`HeraldOfChayulaExplosionPlayer`) is the explosion. What the client holds, read here and pinned as one snapshot:

* the three stat sets (constants, implicit stats, and per gem level the float stats and crit columns) and the timing and cost columns of the
  two effects (`GrantedEffectsPerLevel`), with the skill types of both active skills;
* the English texts: `herald_of_chayula.csd` and `herald_of_chayula_active.csd` (the explosion deals N chaos damage per Decay consumed,
  Killing Blows on Decayed targets explode, Dreamer's Wrath makes the Herald explode on a Decayed target, explosions cause further
  explosions up to the proliferation depth) and the buff `herald_of_chayula` description;
* the keyword popups Consume, Decay, Herald and KillingBlow. Consume: a Consumed Debuff is removed and the enemy is immune to that Debuff
  for 1 second; Decay is a Debuff. The client states no amount of Decay per explosion: the whole stock is the Consume rule.

Schema `catalog.dreamers_wrath/1`; `load` checks the pin and parses the popup rules (a changed wording refuses). Opt-in: nothing
reads it unless a scorer is given it. See docs/specs/dreamers-wrath.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from .charge_sources import wording

SCHEMA = "catalog.dreamers_wrath/1"
GEM = "HeraldOfChayula"
CSD_DIR = "Data/StatDescriptions/specific_skill_stat_descriptions/"
CSDS = (CSD_DIR + "herald_of_chayula.csd", CSD_DIR + "herald_of_chayula_active.csd")
POPUPS = ("Consume", "Decay", "Herald", "KillingBlow")
BUFF = "herald_of_chayula"
TABLES = (("GemEffects", ("Id", "GrantedEffect", "AdditionalGrantedEffects")),
          ("GrantedEffects", ("Id", "StatSet", "AdditionalStatSets", "ActiveSkill", "CastTime", "CostTypes")),
          ("GrantedEffectStatSets", ("Id", "ConstantStats", "ConstantStatsValues", "ImplicitStats", "IgnoredStats")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "FloatStats", "BaseResolvedValues", "AdditionalStats",
                                             "AdditionalStatsValues", "BaseMultiplier", "SpellCritChance", "AttackCritChance")),
          ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "CostAmounts", "Cooldown", "StoredUses", "AttackTime",
                                      "CooldownGroup", "CooldownBypassType")),
          ("ActiveSkills", ("Id", "ActiveSkillTypes", "IsManuallyCasted", "IsGem")),
          ("ActiveSkillType", ("Id",)),
          ("BuffDefinitions", ("Id", "Description", "Stats")),
          ("KeywordPopups", ("Id", "Term", "Definition")),
          ("Stats", ("Id",)))
# Stats whose English text is kept (the ones the model and its notes read).
WORDED = ("skill_deal_X_chaos_damage_per_decay_consumed", "skill_grants_apply_X_decay_on_hit_with_non_herald_attacks",
          "skill_specific_stat_description_mode", "herald_of_chayula_active_maximum_proliferation_depth", "cannot_inflict_decay",
          "active_skill_area_of_effect_radius")


def _names(ids, stats):
    return [stats[i] for i in ids]


def _levels(per_level, set_row, stats):
    out = {}
    for r in per_level:
        if r["StatSet"] != set_row:
            continue
        out[str(r["GemLevel"])] = {"floats": {stats[a]: v for a, v in zip(r["FloatStats"], r["BaseResolvedValues"])},
                                   "additional": {stats[a]: v for a, v in zip(r["AdditionalStats"], r["AdditionalStatsValues"])},
                                   "base_multiplier": r["BaseMultiplier"], "spell_crit_raw": r["SpellCritChance"],
                                   "attack_crit_raw": r["AttackCritChance"]}
    return out


def build(tables, csd_texts):
    """The snapshot body from decoded tables and the two stat description files (pure)."""
    stats = [r["Id"] for r in tables["Stats"]]
    types = [r["Id"] for r in tables["ActiveSkillType"]]
    gem = next((r for r in tables["GemEffects"] if r["Id"] == GEM), None)
    if gem is None or len(gem["AdditionalGrantedEffects"]) != 1:
        raise ValueError(f"GemEffects {GEM}: expected one additional effect")
    ge = tables["GrantedEffects"]
    primary, additional = ge[gem["GrantedEffect"]], ge[gem["AdditionalGrantedEffects"][0]]
    effects = {}
    for role, e_row, eff in (("primary", gem["GrantedEffect"], primary), ("additional", gem["AdditionalGrantedEffects"][0], additional)):
        sets = []
        for part, set_row in enumerate([eff["StatSet"]] + list(eff["AdditionalStatSets"]), 1):
            s = tables["GrantedEffectStatSets"][set_row]
            sets.append({"part": part, "set_id": s["Id"], "constants": {stats[a]: v for a, v in zip(s["ConstantStats"], s["ConstantStatsValues"])},
                         "implicit": _names(s["ImplicitStats"], stats), "ignored": _names(s["IgnoredStats"], stats),
                         "levels": _levels(tables["GrantedEffectStatSetsPerLevel"], set_row, stats)})
        act = tables["ActiveSkills"][eff["ActiveSkill"]]
        per = [r for r in tables["GrantedEffectsPerLevel"] if r["GrantedEffect"] == e_row]
        effects[eff["Id"]] = {
            "role": role, "cast_time_ms": eff["CastTime"], "active_skill": act["Id"], "manual": act["IsManuallyCasted"], "gem": act["IsGem"],
            "types": sorted(types[i] for i in set(act["ActiveSkillTypes"])), "stat_sets": sets,
            "per_level": {str(r["Level"]): {"attack_time_ms": r["AttackTime"], "cost": list(r["CostAmounts"]), "cooldown_ms": r["Cooldown"],
                                            "stored_uses": r["StoredUses"], "cooldown_group": r["CooldownGroup"],
                                            "cooldown_bypass": r["CooldownBypassType"]} for r in per}}
    popups = {r["Id"]: r["Definition"] for r in tables["KeywordPopups"] if r["Id"] in POPUPS}
    if sorted(popups) != sorted(POPUPS):
        raise ValueError("KeywordPopups lacks one of " + ", ".join(POPUPS))
    buff = next((r for r in tables["BuffDefinitions"] if r["Id"] == BUFF), None)
    if buff is None:
        raise ValueError(f"BuffDefinitions lacks {BUFF}")
    text = "\n".join(csd_texts)
    return {"schema": SCHEMA, "gem": GEM, "effects": effects,
            "buff": {"id": BUFF, "description": buff["Description"], "stats": _names(buff["Stats"], stats)},
            "popups": popups, "wording": {s: wording(text, s) for s in WORDED},
            "texts": {"explosion_on_killing_blow": _quoted(text, "Killing Blows"), "active_use": _quoted(text, "Causes Herald"),
                      "proliferation": _quoted(text, "Explosions cause further")}}


def _quoted(text, start):
    """The English line of the csd files that holds `start` (the descriptions that carry no stat value)."""
    for line in text.replace("\r", "").split("\n"):
        m = re.search(r'"([^"]*' + re.escape(start) + r'[^"]*)"', line)
        if m and not re.search(r"[^\x00-\x7f]", m.group(1)):
            return m.group(1)
    return ""


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, CSDS, TABLES)
    for path in CSDS:
        if raw["contents"].get(path) is None:
            raise ValueError(f"{path} not found in the client")
    body = build(raw["tables"], [raw["contents"][p] for p in CSDS])
    return {**body, "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                                "bundles": raw["bundles"]}}


def rules_from_popups(popups):
    """{"immune_seconds", "decay_is_debuff", "consumed_is_removed"} read from the Consume and Decay popups; a wording that changed refuses."""
    consume, decay = popups["Consume"], popups["Decay"]
    m = re.search(r"Consuming a \[Debuff\] on an enemy causes the enemy to be immune to that \[Debuff\] for (\d+) seconds?", consume)
    if not m:
        raise ValueError("the Consume popup no longer states the immunity after consuming a Debuff")
    if "before actually being removed" not in consume:
        raise ValueError("the Consume popup no longer says a Consumed Debuff is removed")
    if not re.search(r"Decay is a \[Debuff\]", decay):
        raise ValueError("the Decay popup no longer says Decay is a Debuff")
    return {"immune_seconds": int(m.group(1)), "decay_is_debuff": True, "consumed_is_removed": True}


def load(snapshot, digest):
    """The snapshot with `rules` (parsed from the popups) added; refused when it is not this schema or its hash is not `digest`."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("effects"), dict)):
        raise ValueError("invalid or stale Dreamer's Wrath snapshot")
    return {**snapshot, "rules": rules_from_popups(snapshot["popups"])}


def effect(snapshot, role):
    """(effect id, row) of the gem's primary or additional effect."""
    for eid, row in snapshot["effects"].items():
        if row["role"] == role:
            return eid, row
    raise ValueError(f"no {role} effect in the snapshot")


def stat_set(snapshot, role, part):
    eid, row = effect(snapshot, role)
    found = [s for s in row["stat_sets"] if s["part"] == part]
    if not found:
        raise ValueError(f"{eid}: no stat set part {part}")
    return eid, found[0]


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
    print(snap["sources"]["steam_build"], content_hash(snap))


if __name__ == "__main__":
    main()
