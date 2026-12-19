"""Campaign quest rewards from the client tables (#248) as scenario input to class_base and defences."""
import copy
import sys
from pathlib import Path

import pytest

import campaign_fixture as camp
import client_constants_fixture as cc

from pob2opt.catalog import campaign_rewards, class_base
from pob2opt.combat.defences import defences
from pob2opt.domain.identity import content_hash

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_campaign_rewards as audit  # noqa: E402
from pob_oracle import POB_DEFAULT_OPTIONS  # noqa: E402

POB = camp.POB_DEFAULT
SPIRIT = "passive:QuestFlagRewardPassiveSpiritDraught1Used"


def class_index(pair=camp.FULL_PAIR):
    rows = [{"id": "Metadata/Witch", "name": "Witch", "integer_id": 1, "base_life": 16, "base_mana": 30, "strength": 7,
             "dexterity": 7, "intelligence": 15, "unarmed_min": 2, "unarmed_max": 5, "unarmed_speed": 606}]
    snap = {"schema": class_base.SCHEMA, "sources": {}, "client_constants": cc.SNAPSHOT,
            "client_constants_sha256": cc.HASH, "constants": {k: v for k, (v, _) in class_base.UNSOURCED.items()},
            "campaign_rewards": pair[0], "campaign_rewards_sha256": pair[1], "classes": rows}
    return class_base.load(snap, content_hash(snap))


def test_projection_kinds_phases_and_dropped_markers():
    got = {r["id"]: r for r in camp.FULL["rewards"]}
    assert got["passive:QuestFlagRewardPassiveManorGargoyleUsed"]["kind"] == "permanent"
    assert got["passive:QuestFlagRewardPassiveTattoo1Used"]["kind"] == "choice"
    assert got["passive:QuestFlagRewardPassiveTattoo1Used"]["group"] == "passive:QuestFlagRewardPassiveTattoo1_"
    assert got["passive:QuestFlagRewardPassiveLogbookQuestRune4Used__"]["phase"] == "endgame"
    assert got["static:FinnPotionUsed"]["quest"] == "TheOutcast" and got["static:FinnPotionUsed"]["phase"] == "campaign"
    assert got["static:PoEM_ACT3_CutsceneComplete"]["kind"] == "penalty"
    assert got["static:QimahBoon1_New"]["group"] == "QimahBoon"
    # The group row (no stats) and the marker-only static are not rewards.
    assert "passive:QuestFlagRewardPassiveTattoo1_" not in got and "static:CrowbellSkillBookUsed" not in got
    assert camp.FULL["markers"] == 1


def test_preset_is_the_permanent_campaign_rewards():
    index = campaign_rewards.load(*camp.FULL_PAIR)
    # Unplaced statics (no quest link) and endgame rewards are selectable by id but not in the preset.
    assert index.preset == set(POB) | {"static:FinnPotionUsed"}
    assert index["static:QuadrillaBossDropUsed"]["phase"] == "unplaced"
    assert campaign_rewards.select(index, ["static:QuadrillaBossDropUsed"]) == {"static:QuadrillaBossDropUsed"}
    assert campaign_rewards.load(*camp.PAIR).preset == set(POB)


def test_load_refuses_a_stale_or_malformed_snapshot():
    with pytest.raises(ValueError, match="stale"):
        campaign_rewards.load(camp.FULL, "0" * 64)
    bad = copy.deepcopy(camp.FULL)
    bad["rewards"][0]["kind"] = "choice"
    with pytest.raises(ValueError, match="malformed"):
        campaign_rewards.load(bad, content_hash(bad))


def test_select():
    index = campaign_rewards.load(*camp.FULL_PAIR)
    assert campaign_rewards.select(index) == index.preset
    assert campaign_rewards.select(index, None) == frozenset() == campaign_rewards.select(index, [])
    assert campaign_rewards.select(index, [SPIRIT]) == {SPIRIT}
    # An endgame or penalty reward is taken only when named.
    named = ["passive:QuestFlagRewardPassiveLogbookQuestRune4Used__", "static:PoEM_ACT3_CutsceneComplete"]
    assert campaign_rewards.select(index, named) == set(named)
    for bad in (["nope"], [SPIRIT, SPIRIT], "most", True, 3, [1],
                ["passive:QuestFlagRewardPassiveTattoo1Used", "passive:QuestFlagRewardPassiveTattoo1_2Used"],
                ["static:QimahBoon1_New", "static:QimahBoon6_New"]):
        with pytest.raises(ValueError):
            campaign_rewards.select(index, bad)


def test_rows_come_from_the_client_lexicon_and_unmodeled_stats_are_listed():
    index = campaign_rewards.load(*camp.FULL_PAIR)
    got = campaign_rewards.rows(index, [SPIRIT, "static:ScarecrowDropUsed"])
    assert [(r["source"], r["name"], r["kind"], r["value"]) for r in got["rows"]] == [
        ("reward:" + SPIRIT, "Spirit", "BASE", 30)]
    assert [(r["source"], r["stat"]) for r in got["refusals"]] == [
        ("reward:static:ScarecrowDropUsed", "base_movement_velocity_+%")]


def test_preset_differs_from_pob_by_the_extra_client_rewards():
    idx = class_index()
    pob, full = class_base.character(idx, "Witch", 30, rewards=POB), class_base.character(idx, "Witch", 30)
    # Finn +10 Life is the only preset reward PoB lacks.
    assert full["Str"] == pob["Str"] and full["Life"] == pob["Life"] + 10
    assert (pob["Life"], pob["Mana"], pob["Spirit"]) == (431, 189, 100)
    assert full["Mana"] == pob["Mana"] and full["Spirit"] == 100
    assert class_base.character(idx, "Witch", 30, rewards=camp.POB_DEFAULT)["Life"] == 431


def test_rewards_are_a_scenario_input():
    idx = class_index()
    none = class_base.character(idx, "Witch", 30, rewards=None)
    assert (none["Life"], none["Mana"], none["Spirit"]) == (390, 180, 1)
    one = class_base.character(idx, "Witch", 30, rewards=[SPIRIT])
    assert one["Spirit"] == 30 and one["Life"] == none["Life"]
    # Strength from a reward feeds Life like any Strength row.
    assert class_base.character(idx, "Witch", 30, rewards=["static:QuadrillaBossDropUsed"])["Life"] == none["Life"] + 20
    # Dexterity from a reward feeds Accuracy (6 per Dex) like a Dexterity row.
    dex = class_base.character(idx, "Witch", 30, rewards=["passive:QuestFlagRewardPassiveTattoo1Used"])
    assert dex["Dex"] == none["Dex"] + 5 and dex["Accuracy"] == none["Accuracy"] + 30
    with pytest.raises(ValueError, match="unknown campaign reward"):
        class_base.character(idx, "Witch", 30, rewards=["static:nope"])


def test_defences_take_the_same_rewards():
    idx = class_index()
    args = ("Witch", 50, (), (), {}, {})
    for rewards in (None, POB, [SPIRIT, "passive:QuestFlagRewardPassiveCroneDropUsed"], "all"):
        base = class_base.character(idx, "Witch", 50, rewards=rewards)
        got = defences(idx, *args, rewards=rewards)
        assert all(got[k] == base[k] for k in ("Life", "Mana", "Spirit")) and got["attributes"] == {
            k: base[k] for k in ("Str", "Dex", "Int")}
    cold = lambda r: defences(idx, *args, rewards=r)["resistances"]["Cold"]["total"]
    assert cold(None) == -60 and cold(["passive:QuestFlagRewardPassiveCroneDropUsed"]) == -50
    assert defences(idx, *args)["resistances"]["Chaos"]["total"] == 0
    # A penalty reward lowers the resistances only when taken; a choice is one of its group.
    penalty = defences(idx, *args, rewards=["static:PoEM_ACT3_CutsceneComplete"])["resistances"]
    assert penalty["Fire"]["total"] == -90 and penalty["Chaos"]["total"] == -30
    got = defences(idx, *args, rewards=["static:ScarecrowDropUsed"])
    assert ("reward:static:ScarecrowDropUsed", "base_movement_velocity_+%", "stat not in the Stats table") in got["ignored"]


def test_audit_compares_the_toggled_pob_rows():
    idx = class_index()
    assert audit.default_failures(idx.rewards) == []
    row = {"class": "Witch", "level": 30, "off": [POB_DEFAULT_OPTIONS[1]], "Life": 431, "Mana": 189, "Spirit": 70,
           "Str": 7, "Dex": 7, "Int": 15, "FireResistTotal": -50, "ColdResistTotal": -50, "LightningResistTotal": -50,
           "ChaosResistTotal": 0}
    assert audit.parity_failures(idx, [row]) == []
    assert len(audit.parity_failures(idx, [{**row, "Life": 430, "Spirit": 100}])) == 3
