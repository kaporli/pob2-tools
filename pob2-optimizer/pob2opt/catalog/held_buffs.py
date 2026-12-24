"""Buffs a build holds for a time, by stacks or by stages, read from the client (#351).

The snapshot keeps:
* the Archon buffs: how long one lasts and the recovery period after it (keyword text Archon), and what each kind grants (keyword texts of
  the kinds: the percent, the damage type, the share of elemental damage converted);
* the skills of `SKILLS`: client types, cast time, and per gem level the stats of every stat set (added damage as the client resolved it for
  the level, `BaseResolvedValues`), the cooldown and the stored uses;
* the supports of `SUPPORTS`, whose supported hits give the player a buff on an event, with their stats per level;
* the stacks of Scavenged Plating by the enemy's rarity (the skill's description), the Critical Weakness of one stack and its limit
  (CriticalWeakness), the seconds of "Recently", and that Corrupted Blood doubles Life lost (CorruptedBlood: the wording is checked);
* the category of each buff (`BuffDefinitions.BuffCategory`), which decides whether "Buffs on you expire faster" reaches it;
* the base maximum of each charge type (Character.ot), monster Power by rarity and the Glory interval (keyword texts Power and Glory), the
  Unbound Fury an Elemental Ailment gives (UnboundFury), the most Affinity of one type (Affinity), Arcane Surge (ArcaneSurge) and High Mana
  (HighMana);
* for the two Sigils (`PLACED`) every support of the client: the skill types it asks for and refuses, and its stats per level when it can support one;
* the attribute percents of every skill gem (SkillGems), which set the most Motes of Virtuous Barrier.

`combat.held_buffs` holds the rules. A keyword text that is not the recorded wording refuses the snapshot.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from . import curse_warcry, skill_charges, stat_text
from .hit_supports import _matches
from .skill_buffs import _name

SCHEMA = "catalog.held_buffs/2"
KINDS = {"flame": "FlameArchon", "ice": "IceArchon", "lightning": "LightningArchon", "elemental": "ElementalArchon", "nature": "NatureArchon",
         "undeath": "UndeadArchon"}
TYPE_OF = {"flame": "fire", "ice": "cold", "lightning": "lightning"}
POPUPS = ("Archon", *KINDS.values(), "Power", "Glory", "UnboundFury", "Affinity", "ArcaneSurge", "HighMana", "CriticalWeakness",
          "CorruptedBlood", "Recently", "Jade")
SKILLS = ("ArchmagePlayer", "ArchonOfChayulaPlayer", "ArcticTombPlayer", "AttritionPlayer", "BlessingOfLunarisPlayer", "BloodSacrificePlayer", "ChargeRegulationPlayer",
          "ChargedStaffPlayer", "ElementalConfluxPlayer", "GhostDancePlayer", "LifeRemnantsPlayer", "MalicePlayer", "PinnacleOfPowerPlayer",
          "PyromanticPactPlayer", "SacredGroundPlayer", "ScavengedPlatingPlayer", "ShockAndAwePlayer", "SigilOfPowerPlayer", "TimeOfNeedPlayer",
          "TrinityPlayer", "UnboundAvatarPlayer", "VirtuousBarrierPlayer", "WindDancerPlayer")
# What hands stats to other models, gives a buffer against hits, or grows while it is held (`combat.granted_buffs`, `guard_buffs`, `ramped_buffs`).
SKILLS += ("AlchemistsBoonPlayer", "BarkskinPlayer", "BastionOfLightPlayer", "BerserkPlayer", "CloakOfDarknessPlayer", "DemonFormPlayer", "EncaseInJadePlayer",
           "EternalRagePlayer", "FeastOfFleshPlayer", "HeartOfIcePlayer", "JaggedEdgePlayer", "LeylinesPlayer", "MagmaBarrierPlayer",
           "OakswornFlamePlayer", "OverwhelmingPresencePlayer", "SelfSacrificePlayer", "SirensScalesPlayer", "SorceryWardPlayer",
           "StoneWardActivePlayer", "StoneWardPlayer", "TransiencePlayer", "WarmthPlayer")
PLACED = ("SigilOfPowerPlayer", "SacredGroundPlayer")
ATTRIBUTES = ("StrengthRequirementPercent", "DexterityRequirementPercent", "IntelligenceRequirementPercent")
SUPPORTS = ("SupportArcaneSurgePlayer", "SupportCombustionPlayer", "SupportIceBitePlayer", "SupportIceBitePlayerTwo", "SupportInnervatePlayer",
            "SupportOverpoweringFuryPlayer", "SupportPracticalMagicPlayer", "SupportPracticalMagicPlayerTwo", "SupportThrillOfTheKillPlayer",
            "SupportThrillOfTheKillPlayerTwo")
# The support or triggered effect that makes an Archon out of an event, whatever its name: the stat ids of `combat.held_buffs.GAINS`.
GAIN = re.compile(r"^gain_archon_elemental_when_you_ignite_enemy_chance_%$")
BUFFS = ("archon_fire", "archon_cold", "archon_lightning", "archon_elemental", "archon_undeath", "archon_nature", "archon_delay",
         "archon_of_chayula", "ice_bite", "innervate_support", "fury", "stunning_magic_buff", "support_thrill_of_the_kill_buff", "fiery_demise",
         "elemental_power", "charged_staff_stack", "fulgurating_strikes", "blessing_of_lunaris", "ailment_bearer_buff",
         "scavenged_plating_stack", "blood_sacrament", "barkskin_buildup", "bastion_of_light_buff", "feast_of_flesh_regeneration",
         "guard_flask_damage_absorption", "jagged_edge")
TABLES = (("Stats", ("Id",)),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets", "ActiveSkill", "CastTime", "CostTypes",
                              "AllowedActiveSkillTypes", "ExcludedActiveSkillTypes")),
          ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "Cooldown", "StoredUses", "CostAmounts")),
          ("CostTypes", ("Id",)), ("GrantedEffectQualityStats", ("GrantedEffect", "Stats", "StatsValuesPermille")),
          ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "AdditionalStats", "AdditionalStatsValues", "FloatStats",
                                              "BaseResolvedValues")),
          ("ActiveSkills", ("Id", "DisplayedName", "Description", "ActiveSkillTypes")),
          ("ActiveSkillType", ("Id",)),
          ("BuffDefinitions", ("Id", "BuffCategory")),
          ("GemEffects", ("GrantedEffect",)),
          ("SkillGems", ("GemEffects", *ATTRIBUTES)),
          ("KeywordPopups", ("Id", "Definition")))


def _plain(text):
    return re.sub(r"\s+", " ", stat_text.clean(text).replace("\r", " ")).strip()


def _find(popups, name, pattern):
    m = re.search(pattern, _plain(popups[name]))
    if not m:
        raise ValueError(f"the {name} popup is not the recorded wording")
    return m


def archon(popups):
    """{"duration_ms", "recovery_ms", "kinds": {kind: {"percent", "type", "convert_percent"}}} from the Archon keyword texts."""
    def percent(name, word):
        return int(_find(popups, name, rf"(\d+)% more (?:\w+ ){{0,2}}{word}")[1])

    out = {"duration_ms": 1000 * int(_find(popups, "Archon", r"lasts (\d+) seconds")[1]),
           "recovery_ms": 1000 * int(_find(popups, "Archon", r"recovery .*?lasts (\d+) seconds")[1]), "kinds": {}}
    for kind, name in KINDS.items():
        if kind in TYPE_OF:
            word = TYPE_OF[kind].capitalize()
            _find(popups, name, rf"[Cc]annot .*Non-{word} .*Spell")
            _find(popups, name, r"non-instant Attack .*removed")
            out["kinds"][kind] = {"percent": percent(name, rf"{word} .*Spell"), "type": TYPE_OF[kind],
                                  "convert_percent": int(_find(popups, name, rf"(\d+)% of Elemental .*Spell\w* to {word}")[1])}
        elif kind == "elemental":
            _find(popups, name, r"[Cc]annot .*Non-Elemental .*Spell")
            out["kinds"][kind] = {"percent": percent(name, "Elemental .*Spell"), "type": "elemental", "convert_percent": 0}
        elif kind == "nature":
            out["kinds"][kind] = {"percent": percent(name, "Plant"), "type": "plant", "convert_percent": 0}
        else:
            out["kinds"][kind] = {"percent": percent(name, "Undead Minion"), "type": "minion", "convert_percent": 0}
    return out


def plating_stacks(text):
    """{rarity: stacks of Scavenged Plating a Fully Broken Armour gives} from the skill's description."""
    out = {r: re.search(rf"{r} enemies grant (\d+) stack", text, re.I) for r in ("normal", "magic", "rare", "unique")}
    if not all(out.values()):
        raise ValueError("the Scavenged Plating description is not the recorded wording")
    return {r: int(m[1]) for r, m in out.items()}


def demonflame(text):
    """(seconds between two Demonflames, the most of them) from the description of Demon Form."""
    m = re.search(r"Demonflame every second .*Maximum (\d+) Demonflame", text)
    if not m:
        raise ValueError("the Demon Form description is not the recorded wording")
    return {"every_s": 1, "maximum": int(m[1])}


def rules(popups):
    """The other numbers of the keyword texts."""
    fury = _find(popups, "UnboundFury", r"Igniting .*?(\d+) Unbound Fury.*Electrocuting .*?(\d+) Unbound Fury")
    weak = _find(popups, "CriticalWeakness", r"\+(\d+)% to .*?up to (\d+) times")
    _find(popups, "CorruptedBlood", r"equal amount .*double")  # Life lost is doubled while there is Corrupted Blood to remove
    surge = _find(popups, "ArcaneSurge", r"(\d+)% increased Cast Speed .*?(\d+) seconds")
    return {"power": curse_warcry.power(popups),
            "glory_interval_ms": int(1000 * float(_find(popups, "Glory", r"every ([\d.]+) seconds per monster")[1])),
            "unbound_fury": {"chill": int(fury[1]), "shock": int(fury[1]), "ignite": int(fury[1]), "freeze": int(fury[2]),
                             "electrocute": int(fury[2])},
            "critical_weakness": {"percent": int(weak[1]), "stacks": int(weak[2])},
            "recently_s": int(_find(popups, "Recently", r"past (\d+) seconds")[1]),
            "affinity_maximum": int(_find(popups, "Affinity", r"maximum of (\d+)")[1]),
            "arcane_surge": {"cast_speed": int(surge[1]), "duration_ms": 1000 * int(surge[2])},
            "jade_maximum": int(_find(popups, "Jade", r"Maximum of (\d+) Jade")[1]),
            "high_mana_percent": int(_find(popups, "HighMana", r"(\d+)% of your Maximum Mana")[1])}


def gem_percents(t):
    """{effect id: [Strength, Dexterity, Intelligence percent]} of the skill gems. A gem without attributes has zeros; an effect of gems with
    different attributes is left out."""
    found = {}
    for g in t["SkillGems"]:
        for ref in g["GemEffects"] or ():
            effect = t["GrantedEffects"][t["GemEffects"][ref]["GrantedEffect"]]
            if not effect["IsSupport"]:
                found.setdefault(effect["Id"], set()).add(tuple(g[a] for a in ATTRIBUTES))
    out = {}
    for effect, rows in sorted(found.items()):
        some = {r for r in rows if any(r)} or rows
        if len(some) == 1:
            out[effect] = list(*some)
    return out


def build(t, popups, charges):
    """The snapshot body from decoded tables `t`, {popup id: definition} and the base charge maxima {type: n}."""
    stats = [r["Id"] for r in t["Stats"]]
    types, kinds = [r["Id"] for r in t["ActiveSkillType"]], [r["Id"] for r in t["CostTypes"]]
    quality = {r["GrantedEffect"]: [[stats[s], v] for s, v in zip(r["Stats"], r["StatsValuesPermille"])] for r in t["GrantedEffectQualityStats"]}
    sets, by_set, per_level = t["GrantedEffectStatSets"], {}, {}
    for r in t["GrantedEffectStatSetsPerLevel"]:
        by_set.setdefault(r["StatSet"], {})[r["GemLevel"]] = r
    for r in t["GrantedEffectsPerLevel"]:
        per_level.setdefault(r["GrantedEffect"], {})[r["Level"]] = r

    def levels(i, effect):
        const, own = {}, {}
        for ref in [effect["StatSet"], *(effect["AdditionalStatSets"] or ())]:
            if type(ref) is not int or not 0 <= ref < len(sets):
                continue
            row = sets[ref]
            const.update({stats[s]: 1 for s in row["ImplicitStats"] or () if isinstance(s, int) and 0 <= s < len(stats)})
            const.update({stats[s]: v for s, v in zip(row["ConstantStats"], row["ConstantStatsValues"])})
            for lv, p in by_set.get(ref, {}).items():
                got = own.setdefault(lv, {})
                got.update({stats[s]: v for s, v in zip(p["AdditionalStats"], p["AdditionalStatsValues"])})
                got.update({stats[s]: v for s, v in zip(p["FloatStats"], p["BaseResolvedValues"])})
        out = {}
        for lv in sorted(set(own) | set(per_level.get(i, {}))):
            row = per_level.get(i, {}).get(lv)
            out[str(lv)] = {"stats": {**const, **own.get(lv, {})}, "cooldown_ms": row["Cooldown"] if row else 0,
                            "stored_uses": row["StoredUses"] if row else 0,
                            "cost": {kinds[c]: n for c, n in zip(effect["CostTypes"] or (), row["CostAmounts"] or ()) if n} if row else {}}
        return out

    skills, supports, more, every = {}, {}, {}, {}
    for i, effect in enumerate(t["GrantedEffects"]):
        if effect["IsSupport"]:
            got = levels(i, effect)
            every[effect["Id"]] = {"allowed": _name(effect["AllowedActiveSkillTypes"], types), "excluded": _name(effect["ExcludedActiveSkillTypes"], types),
                                   "levels": {lv: v["stats"] for lv, v in got.items()}}
            if effect["Id"] in SUPPORTS or any(GAIN.match(s) for lv in got.values() for s in lv["stats"]):
                supports[effect["Id"]] = {"allowed": _name(effect["AllowedActiveSkillTypes"], types),
                                          "excluded": _name(effect["ExcludedActiveSkillTypes"], types), "levels": {lv: v["stats"] for lv, v in got.items()}}
        elif effect["Id"] in SKILLS:
            active = t["ActiveSkills"][effect["ActiveSkill"]]
            if effect["Id"] == "ScavengedPlatingPlayer":
                more["plating_stacks"] = plating_stacks(_plain(active["Description"]))
            if effect["Id"] == "DemonFormPlayer":
                more["demonflame"] = demonflame(_plain(active["Description"]))
            skills[effect["Id"]] = {"name": active["DisplayedName"] or effect["Id"], "cast_ms": effect["CastTime"],
                                    "types": [types[k] for k in active["ActiveSkillTypes"] or ()], "levels": levels(i, effect),
                                    "quality": quality.get(i, [])}
    missing = sorted((set(SKILLS) - set(skills)) | (set(SUPPORTS) - set(supports)))
    if missing:
        raise ValueError(f"not in the client: {missing}")
    for sid, s in every.items():
        if not any(_matches(s["allowed"], s["excluded"], set(skills[e]["types"]), sid) for e in PLACED):
            s["levels"] = {}
    category = {r["Id"]: r["BuffCategory"] for r in t["BuffDefinitions"] if r["Id"] in BUFFS}
    if set(category) != set(BUFFS):
        raise ValueError(f"buffs not in the client: {sorted(set(BUFFS) - set(category))}")
    return {"schema": SCHEMA, "archon": archon(popups), "rules": {**rules(popups), **more}, "charges": dict(charges),
            "skills": dict(sorted(skills.items())), "supports": dict(sorted(supports.items())), "buff_category": dict(sorted(category.items())),
            "sigil_supports": dict(sorted(every.items())), "gems": gem_percents(t)}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (skill_charges.CHARACTER,), TABLES)
    t = raw["tables"]
    text = raw["contents"].get(skill_charges.CHARACTER)
    if text is None:
        raise ValueError("Character.ot not found in the client")
    maxima = {k.split("_")[1]: v for k, v in skill_charges.maxima(text).items()}
    popups = {r["Id"]: r["Definition"] for r in t["KeywordPopups"] if r["Id"] in POPUPS}
    if set(popups) != set(POPUPS):
        raise ValueError(f"keyword texts not in the client: {sorted(set(POPUPS) - set(popups))}")
    body = build(t, popups, maxima)
    body["sources"] = {"steam_build": build_id, "tools": versions, "schema_sha256": digest, "files": raw["files"], "bundles": raw["bundles"]}
    return body


def load(snapshot, digest):
    """The snapshot itself; a changed or hand-edited one is refused."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("skills"), dict) or not snapshot["skills"] or not snapshot.get("gems") or not snapshot.get("sigil_supports")):
        raise ValueError("invalid or stale held buffs snapshot")
    return snapshot


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="write the snapshot here (client data: keep it out of the repository)")
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snapshot), encoding="utf-8")
    print(snapshot["sources"]["steam_build"], content_hash(snapshot), len(snapshot["skills"]), "skills", len(snapshot["supports"]), "supports")


if __name__ == "__main__":
    main()
