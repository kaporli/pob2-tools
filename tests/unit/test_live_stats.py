import copy
import pytest
from pob2opt.chayula.live_stats import effect_stats, tree_grants


def base():
    return {
        "Stats": [{"Id": "a"}, {"Id": "b"}, {"Id": "c"}],
        "GrantedEffects": [{"Id": "Fireball", "StatSet": 0}],
        "GrantedEffectStatSets": [{"ConstantStats": [0], "ConstantStatsValues": [5]}],
        "GrantedEffectStatSetsPerLevel": [
            {"StatSet": 0, "GemLevel": 1, "FloatStats": [1], "BaseResolvedValues": [2.5],
             "AdditionalStats": [2], "AdditionalStatsValues": [7]}],
        "PassiveSkills": [
            {"Id": "node_a", "PassiveSkillGraphId": 100, "GrantedSkill": None},
            {"Id": "node_b", "PassiveSkillGraphId": 200, "GrantedSkill": 0}],
        "SkillGems": [{"BaseItemType": 0, "CraftingLevel": 0, "CraftingTypes": None,
                       "GemEffects": [0]}],
        "BaseItemTypes": [{"Id": "Metadata/Gem1"}],
        "GemEffects": [{"GrantedEffect": 0}],
    }


def mutated(table, idx, key, val):
    t = copy.deepcopy(base())
    t[table][idx][key] = val
    return t


def test_effect_stats_happy_path():
    assert effect_stats(base(), "Fireball", 1) == {"a": 5, "b": 2.5, "c": 7}


@pytest.mark.parametrize("table,key,val", [
    ("GrantedEffects", "StatSet", -1),
    ("GrantedEffects", "StatSet", 7),
    ("GrantedEffects", "StatSet", True),
    ("GrantedEffects", "StatSet", "0"),
    ("GrantedEffectStatSets", "ConstantStats", [3]),
    ("GrantedEffectStatSets", "ConstantStats", [-1]),
    ("GrantedEffectStatSets", "ConstantStats", [0, 1]),
    ("GrantedEffectStatSets", "ConstantStatsValues", None),
    ("GrantedEffectStatSets", "ConstantStatsValues", ["x"]),
    ("GrantedEffectStatSets", "ConstantStatsValues", [True]),
    ("GrantedEffectStatSetsPerLevel", "StatSet", 4),
    ("GrantedEffectStatSetsPerLevel", "FloatStats", [-2]),
    ("GrantedEffectStatSetsPerLevel", "AdditionalStats", [0]),
])
def test_effect_stats_bad_refs_and_values(table, key, val):
    with pytest.raises(ValueError):
        effect_stats(mutated(table, 0, key, val), "Fireball", 1)


def test_effect_stats_missing_table_and_skill():
    t = base()
    del t["Stats"]
    with pytest.raises(ValueError, match="Stats missing"):
        effect_stats(t, "Fireball", 1)
    with pytest.raises(ValueError, match="unknown skill"):
        effect_stats(base(), "Nope", 1)


def test_effect_stats_missing_optional_values_are_empty():
    t = base()
    t["GrantedEffectStatSetsPerLevel"][0].update(FloatStats=None, BaseResolvedValues=None)
    assert effect_stats(t, "Fireball", 1) == {"a": 5, "c": 7}


@pytest.mark.parametrize("level", [0, -1, True, "1", 1.0])
def test_effect_stats_invalid_level(level):
    with pytest.raises(ValueError):
        effect_stats(base(), "Fireball", level)


def test_effect_stats_level_row_count():
    with pytest.raises(ValueError, match="0 per-level"):
        effect_stats(base(), "Fireball", 2)
    t = base()
    t["GrantedEffectStatSetsPerLevel"].append(copy.deepcopy(t["GrantedEffectStatSetsPerLevel"][0]))
    with pytest.raises(ValueError, match="2 per-level"):
        effect_stats(t, "Fireball", 1)


def test_tree_grants_skill_mapping():
    assert tree_grants(base(), [100, 200]) == [
        {"skill": "Fireball", "source": "Tree:200", "gem_id": "Metadata/Gem1",
         "craftable": False}]
    assert tree_grants(base(), [100]) == []


def test_tree_grants_graph_id_not_id():
    with pytest.raises(ValueError, match="unknown passive"):
        tree_grants(base(), ["node_b"])
    with pytest.raises(ValueError, match="unknown passive"):
        tree_grants(base(), [1])
    t = base()
    t["PassiveSkills"][0]["PassiveSkillGraphId"] = 200
    with pytest.raises(ValueError, match="ambiguous"):
        tree_grants(t, [200])


@pytest.mark.parametrize("table,idx,key,val", [
    ("PassiveSkills", 1, "GrantedSkill", -1),
    ("PassiveSkills", 1, "GrantedSkill", 3),
    ("SkillGems", 0, "BaseItemType", 1),
    ("SkillGems", 0, "GemEffects", [1]),
    ("GemEffects", 0, "GrantedEffect", -1),
    ("GemEffects", 0, "GrantedEffect", 1),
    ("SkillGems", 0, "CraftingTypes", "abc"),
])
def test_tree_grants_bad_refs(table, idx, key, val):
    with pytest.raises(ValueError):
        tree_grants(mutated(table, idx, key, val), [200])


@pytest.mark.parametrize("level,types,expected", [
    (0, None, False), (None, None, False), (0, [], False),
    (3, None, True), (0, ["t"], True), (None, ["t"], True),
])
def test_tree_grants_craftable_flag(level, types, expected):
    t = base()
    t["SkillGems"][0].update(CraftingLevel=level, CraftingTypes=types)
    assert tree_grants(t, [200])[0]["craftable"] is expected
