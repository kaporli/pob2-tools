import copy
from fractions import Fraction

import pytest

from pob2opt.catalog.hit_supports import project_supports, scale

EF = "SupportElementalFocusPlayer"
CD = "SupportControlledDestructionPlayer"


def _tables():
    def effect(eid, allowed, stat_set):
        return {"Id": eid, "IsSupport": True, "ExcludedActiveSkillTypes": [], "AddedActiveSkillTypes": [],
                "AddedMinionActiveSkillTypes": [], "SupportWeaponRestrictions": [],
                "AllowedActiveSkillTypes": allowed, "StatSet": stat_set,
                "AdditionalStatSets": [], "CostTypes": []}

    def stat_level(stat_set, level, effect):
        return {"StatSet": stat_set, "GemLevel": level, "GrantedEffects": [effect], "FloatStats": [],
                "BaseResolvedValues": [], "AdditionalStats": [], "AdditionalStatsValues": [],
                "BaseMultiplier": 0}

    return {
        "Stats": [{"Id": "support_gem_elemental_damage_+%_final"},
                  {"Id": "support_controlled_destruction_spell_damage_+%_final"}],
        "ActiveSkillType": [{"Id": "Hit"}, {"Id": "Spell"}, {"Id": "AND"}],
        "GrantedEffects": [effect(EF, [0], 0), effect(CD, [0, 1, 2], 1)],
        "GrantedEffectStatSets": [{"ConstantStats": [0], "ConstantStatsValues": [30]},
                                  {"ConstantStats": [1], "ConstantStatsValues": [-40]}],
        "GrantedEffectsPerLevel": [
            {"GrantedEffect": e, "Level": lv, "CostMultiplier": 100, "ReservationMultiplier": 100}
            for e in (0, 1) for lv in (1, 2)],
        "GrantedEffectStatSetsPerLevel": [stat_level(s, lv, s) for s in (0, 1) for lv in (1, 2)],
    }


def test_projection():
    out = project_supports(_tables())
    assert [(d["effect_id"], d["level"]) for d in out] == [(CD, 1), (CD, 2), (EF, 1), (EF, 2)]
    assert out[0] == {"effect_id": CD, "level": 1, "effect_row": 1, "level_row": 2, "stat_level_row": 2,
                      "required": ["Hit", "Spell"],
                      "stat_id": "support_controlled_destruction_spell_damage_+%_final", "percent": -40}
    assert out[2]["required"] == ["Hit"] and out[2]["percent"] == 30


def _set(path, value):
    def mutate(t):
        node = t
        for p in path[:-1]:
            node = node[p]
        node[path[-1]] = value
    return mutate


def _dup_effect(t):
    t["GrantedEffects"].append(copy.deepcopy(t["GrantedEffects"][0]))


def _dup_level(t):
    t["GrantedEffectsPerLevel"].append(dict(t["GrantedEffectsPerLevel"][0]))


def _dup_stat_level(t):
    t["GrantedEffectStatSetsPerLevel"].append(dict(t["GrantedEffectStatSetsPerLevel"][0]))


def _drop(table, key):
    return lambda t: t[table][0].pop(key)


BAD = [
    _drop("GrantedEffects", "CostTypes"),
    _set(("GrantedEffects", 0, "IsSupport"), False),
    _set(("GrantedEffects", 0, "IsSupport"), 1),
    _set(("GrantedEffects", 0, "ExcludedActiveSkillTypes"), [0]),
    _set(("GrantedEffects", 0, "AddedActiveSkillTypes"), [0]),
    _set(("GrantedEffects", 0, "AddedMinionActiveSkillTypes"), [0]),
    _set(("GrantedEffects", 0, "SupportWeaponRestrictions"), [0]),
    _set(("GrantedEffects", 0, "AdditionalStatSets"), [0]),
    _set(("GrantedEffects", 0, "CostTypes"), [0]),
    _set(("GrantedEffects", 1, "AllowedActiveSkillTypes"), [0, 1]),
    _set(("GrantedEffects", 0, "AllowedActiveSkillTypes"), [1]),
    _set(("GrantedEffects", 0, "AllowedActiveSkillTypes"), [9]),
    _set(("GrantedEffectsPerLevel", 0, "CostMultiplier"), 110),
    _set(("GrantedEffectsPerLevel", 0, "ReservationMultiplier"), True),
    _set(("GrantedEffectsPerLevel", 0, "Level"), 0),
    _set(("GrantedEffectsPerLevel", 0, "Level"), True),
    _set(("GrantedEffectStatSets", 0, "ConstantStats"), [1]),
    _set(("GrantedEffectStatSets", 0, "ConstantStats"), [0, 1]),
    _set(("GrantedEffectStatSets", 0, "ConstantStatsValues"), [True]),
    _set(("GrantedEffectStatSets", 0, "ConstantStatsValues"), [30, 1]),
    _set(("GrantedEffectStatSetsPerLevel", 0, "GrantedEffects"), [1]),
    _set(("GrantedEffectStatSetsPerLevel", 0, "FloatStats"), [1]),
    _set(("GrantedEffectStatSetsPerLevel", 0, "BaseResolvedValues"), [1]),
    _set(("GrantedEffectStatSetsPerLevel", 0, "AdditionalStats"), [0]),
    _set(("GrantedEffectStatSetsPerLevel", 0, "AdditionalStatsValues"), [0]),
    _set(("GrantedEffectStatSetsPerLevel", 0, "BaseMultiplier"), 1),
    _set(("GrantedEffectStatSetsPerLevel", 0, "GemLevel"), 5),
    _dup_effect, _dup_level, _dup_stat_level,
    lambda t: t.pop("Stats"),
    lambda t: t["GrantedEffects"].pop(),
    lambda t: t.update(GrantedEffectsPerLevel=t["GrantedEffectsPerLevel"][:2]),
]


@pytest.mark.parametrize("mutate", BAD)
def test_rejects(mutate):
    t = _tables()
    mutate(t)
    with pytest.raises(ValueError):
        project_supports(t)


def _index():
    return {(d["effect_id"], d["level"]): d for d in project_supports(_tables())}


def test_scale_separate_more_and_elemental_only():
    ranges = {"fire": (10, 20), "physical": (10, 20)}
    out = scale(ranges, {"Hit"}, ((EF, 1),), _index(), increased=(50,))
    assert out["fire"] == (Fraction(10) * Fraction(3, 2) * Fraction(13, 10), Fraction(20) * Fraction(3, 2) * Fraction(13, 10))
    assert out["physical"] == (Fraction(15), Fraction(30))


def test_scale_stacks_each_more():
    out = scale({"cold": (100, 100)}, {"Hit", "Spell"}, ((EF, 1), (CD, 1)), _index())
    assert out["cold"] == (Fraction(100) * Fraction(13, 10) * Fraction(6, 10),) * 2


@pytest.mark.parametrize("args", [
    ({"fire": (1, 2)}, {"Hit"}, ((CD, 1),)),
    ({"fire": (1, 2)}, {"Spell"}, ((EF, 1),)),
    ({"fire": (1, 2)}, {"Hit"}, ((EF, 1), (EF, 1))),
    ({"fire": (1, 2)}, {"Hit"}, ((EF, 9),)),
    ({"fire": (2, 1)}, {"Hit"}, ()),
    ({"fire": (True, 2)}, {"Hit"}, ()),
])
def test_scale_rejects(args):
    with pytest.raises(ValueError):
        scale(*args, _index())


def test_scale_rejects_malformed_entry_and_bool_increase():
    idx = _index()
    idx[(EF, 1)] = dict(idx[(EF, 1)], percent=True)
    with pytest.raises(ValueError):
        scale({"fire": (1, 2)}, {"Hit"}, ((EF, 1),), idx)
    with pytest.raises(ValueError):
        scale({"fire": (1, 2)}, {"Hit"}, (), _index(), increased=(True,))


@pytest.mark.parametrize("selection", [((EF, True),), ((EF, 1), (EF, 2)), ((EF, 0),)])
def test_bad_identity_or_duplicate_effect(selection):
    with pytest.raises(ValueError):
        scale({"fire": (10, 20)}, {"Hit"}, selection, _index())


def test_increases_are_summed_before_more():
    assert scale({"fire": (10, 20)}, {"Hit"}, ((EF, 1),), _index(),
                 increased=(30, 20)) == {"fire": (Fraction(39, 2), 39)}
