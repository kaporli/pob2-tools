"""Synthetic campaign rewards snapshots built from client-shaped tables (ids and values as in build 27491293).

`SNAPSHOT` holds only the nine rewards PoB turns on by default, so its preset ("all") is PoB's default set and the
PoB-pinned tests keep their numbers. `FULL` adds the other client rewards: statics, choices, an endgame and a penalty row.
"""
import hand_stat_text

from pob2opt.catalog import campaign_rewards
from pob2opt.domain.identity import content_hash

# Passive rewards: (PassiveSkills Id, Name, stats, gate flag, group Id or None).
_ACT = "Act1BossCompleteOrInAct2Town"
_PASSIVES = (
    ("QuestFlagRewardPassiveCroneDropUsed", "Head of the Winter Wolf", [("base_cold_damage_resistance_%", 10)], _ACT, None),
    ("QuestFlagRewardPassiveSpiritDraught1Used", "Gembloom Skull", [("base_spirit", 30)], _ACT, None),
    ("QuestFlagRewardPassiveManorGargoyleUsed", "Candlemass' Essence", [("base_maximum_life", 20)], _ACT, None),
    ("QuestFlagRewardPassiveKinarhaShrineActivated", "Sisters of Garukhan",
     [("base_lightning_damage_resistance_%", 10)], _ACT, None),
    ("QuestFlagRewardPassiveSpiritDraught2Used", "Gemrot Skull", [("base_spirit", 30)], _ACT, None),
    ("QuestFlagRewardPassiveSoulCoreConsumableUsed", "The Flame Core", [("base_fire_damage_resistance_%", 10)], _ACT, None),
    ("QuestFlagRewardPassiveNavaliCorpseActivated", "Eye of Hinekora", [("maximum_mana_+%", 5)], _ACT, None),
    ("QuestFlagRewardPassiveWaterWheelVial-TitansHeadUsed", "Mysterious Vial", [("maximum_life_+%", 5)], _ACT, None),
    ("QuestFlagRewardPassiveGemcrustSkullUsed", "Gemcrust Skull", [("base_spirit", 40)], _ACT, None),
    ("QuestFlagRewardPassiveTattoo1_", "Tattoo of Tawhoa", [], _ACT, None),
    ("QuestFlagRewardPassiveTattoo1Used", "Dexterity Tattoo of Tawhoa", [("additional_dexterity", 5)], _ACT,
     "QuestFlagRewardPassiveTattoo1_"),
    ("QuestFlagRewardPassiveTattoo1_2Used", "Lightning Tattoo of Tawhoa", [("base_lightning_damage_resistance_%", 5)],
     _ACT, "QuestFlagRewardPassiveTattoo1_"),
    ("QuestFlagRewardPassiveLogbookQuestRune4Used__", "Medved's Boon",
     [("maximum_life_+%", 5), ("maximum_mana_+%", 5)], "ExpeditionHubFirstVisited", None),
)
# Static rewards: (flag, quest Id or None, stats).
_STATICS = (
    ("FinnPotionUsed", "TheOutcast", [("base_maximum_life", 10)]),
    ("QuadrillaBossDropUsed", None, [("additional_strength", 10)]),
    ("ScarecrowDropUsed", None, [("base_movement_velocity_+%", 10)]),
    ("PoEM_ACT3_CutsceneComplete", None, [("base_resist_all_elements_%", -30), ("base_chaos_damage_resistance_%", -30)]),
    ("QimahBoon1_New", None, [("base_resist_all_elements_%", 5)]),
    ("QimahBoon6_New", None, [("base_all_attributes", 5)]),
    ("CrowbellSkillBookUsed", None, [("number_of_broken_faces", 1)]),
)
# Rewards PoB 0.26.0 turns on by default (QuestRewards.lua, ConfigOptions.lua 56-80), by client id.
POB_DEFAULT = ("passive:QuestFlagRewardPassiveCroneDropUsed", "passive:QuestFlagRewardPassiveSpiritDraught1Used",
               "passive:QuestFlagRewardPassiveManorGargoyleUsed", "passive:QuestFlagRewardPassiveKinarhaShrineActivated",
               "passive:QuestFlagRewardPassiveSpiritDraught2Used", "passive:QuestFlagRewardPassiveSoulCoreConsumableUsed",
               "passive:QuestFlagRewardPassiveNavaliCorpseActivated",
               "passive:QuestFlagRewardPassiveWaterWheelVial-TitansHeadUsed",
               "passive:QuestFlagRewardPassiveGemcrustSkullUsed")


def tables(full=True):
    pas = _PASSIVES if full else tuple(p for p in _PASSIVES if "passive:" + p[0] in POB_DEFAULT)
    sta = _STATICS if full else ()
    names = sorted({f for f, *_ in sta} | {g for *_, g, _ in pas} | {"ExpeditionHubFirstVisited"})
    stats = sorted({s for *_, st, _, _ in pas for s, _ in st} | {s for _, _, st in sta for s, _ in st})
    passives = [{"Id": i, "Name": n, "Stats": [stats.index(s) for s, _ in st],
                 **{f"Stat{k}Value": v for k, (_, v) in enumerate(st, 1)}} for i, n, st, _, _ in pas]
    position = {p["Id"]: k for k, p in enumerate(passives)}
    return {"QuestFlags": [{"Id": n} for n in names], "Stats": [{"Id": s} for s in stats],
            "Quest": [{"Id": "TheOutcast", "Act": 1}], "PassiveSkills": passives,
            "QuestStaticRewards": [{"QuestFlag": names.index(f), "QuestKey": None if q is None else 0,
                                    "RewardStats": [stats.index(s) for s, _ in st],
                                    "RewardStatsValues": [v for _, v in st]} for f, q, st in sta],
            "PassiveSkillQuestStaticRewards": [
                {"PassiveSkill1": position[i], "QuestFlag1": names.index(g), "QuestFlag2": None,
                 "PassiveSkill2": None if grp is None else position[grp]} for i, _, _, g, grp in pas]}


def snapshot(full=True):
    projected = campaign_rewards.project(tables(full))
    wanted = {s for r in projected["rewards"] for s, _ in r["stats"]}
    return {"schema": campaign_rewards.SCHEMA, "sources": {"steam_build": "0"}, **projected,
            "stat_text": hand_stat_text.stat_text(wanted)}


SNAPSHOT = snapshot(full=False)
HASH = content_hash(SNAPSHOT)
PAIR = (SNAPSHOT, HASH)
FULL = snapshot()
FULL_HASH = content_hash(FULL)
FULL_PAIR = (FULL, FULL_HASH)
