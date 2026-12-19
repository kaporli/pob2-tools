import copy
import pytest
from pob2opt.catalog.action_profiles import project_profiles


def make():
    tables = {
        "GrantedEffects": [
            {"Id": "b_fire", "IsSupport": False, "ActiveSkill": 1},
            {"Id": "a_sup", "IsSupport": True, "ActiveSkill": "junk"},
            {"Id": "a_ice", "IsSupport": False, "ActiveSkill": 0},
        ],
        "ActiveSkills": [
            {"Id": "ice_act", "IsManuallyCasted": True, "IsGem": False, "ActiveSkillTypes": [1, 0]},
            {"Id": "fire_act", "IsManuallyCasted": False, "IsGem": True, "ActiveSkillTypes": [2]},
        ],
        "ActiveSkillType": [{"Id": "Spell"}, {"Id": "Cold"}, {"Id": "Fire"}],
    }
    links = [
        {"effect_id": "b_fire", "effect_row": 0, "support": False},
        {"effect_id": "a_sup", "effect_row": 1, "support": True},
        {"effect_id": "a_ice", "effect_row": 2, "support": False},
    ]
    return tables, links


EXPECTED = [
    {"effect_id": "a_ice", "effect_row": 2, "active_row": 0, "active_id": "ice_act",
     "manual": True, "gem": False, "tags": ["Cold", "Spell"]},
    {"effect_id": "b_fire", "effect_row": 0, "active_row": 1, "active_id": "fire_act",
     "manual": False, "gem": True, "tags": ["Fire"]},
]


def test_projects_sorted_plain_dicts():
    t, l = make()
    out = project_profiles(t, l)
    assert out == EXPECTED
    assert type(out) is list and all(type(d) is dict for d in out)
    assert all(type(d["tags"]) is list for d in out)


def test_duplicates_collapse_and_iterables_accepted():
    t, l = make()
    assert project_profiles(t, iter(l + l + l)) == EXPECTED
    assert project_profiles(t, (x for x in reversed(l))) == EXPECTED


def test_support_links_excluded_and_their_active_skill_ignored():
    t, l = make()
    t["GrantedEffects"][1]["ActiveSkill"] = -5
    assert [p["effect_id"] for p in project_profiles(t, l)] == ["a_ice", "b_fire"]


def test_empty_links():
    t, _ = make()
    assert project_profiles(t, []) == []


def test_inputs_not_mutated():
    t, l = make()
    t0, l0 = copy.deepcopy(t), copy.deepcopy(l)
    project_profiles(t, l)
    assert (t, l) == (t0, l0)


def ge(i, k, v):
    return lambda t, l: t["GrantedEffects"][i].__setitem__(k, v)


def sk(i, k, v):
    return lambda t, l: t["ActiveSkills"][i].__setitem__(k, v)


def lk(i, k, v):
    return lambda t, l: l[i].__setitem__(k, v)


def drop(path):
    def f(t, l):
        if path[0] == "link":
            del l[path[1]][path[2]]
        else:
            container = t
            for key in path[:-1]:
                container = container[key]
            del container[path[-1]]
    return f


BAD = {
    "row_bool": lk(0, "effect_row", True),
    "row_neg": lk(0, "effect_row", -1),
    "row_oob": lk(0, "effect_row", 99),
    "row_str": lk(0, "effect_row", "0"),
    "row_float": lk(0, "effect_row", 0.0),
    "id_empty": lk(0, "effect_id", ""),
    "id_mismatch": lk(0, "effect_id", "zzz"),
    "id_nonstr": lk(0, "effect_id", 3),
    "support_mismatch": lk(0, "support", True),
    "support_nonbool": lk(0, "support", 0),
    "link_missing_key": drop(("link", 0, "support")),
    "ge_id_empty": ge(0, "Id", ""),
    "ge_issupport_int": ge(0, "IsSupport", 0),
    "active_bool": ge(0, "ActiveSkill", True),
    "active_neg": ge(0, "ActiveSkill", -1),
    "active_oob": ge(0, "ActiveSkill", 9),
    "active_missing": drop(("GrantedEffects", 0, "ActiveSkill")),
    "sk_id_empty": sk(1, "Id", ""),
    "sk_id_int": sk(1, "Id", 5),
    "manual_int": sk(1, "IsManuallyCasted", 1),
    "gem_str": sk(1, "IsGem", "x"),
    "types_bool": sk(1, "ActiveSkillTypes", [True]),
    "types_neg": sk(1, "ActiveSkillTypes", [-1]),
    "types_oob": sk(1, "ActiveSkillTypes", [9]),
    "types_missing": drop(("ActiveSkills", 1, "ActiveSkillTypes")),
    "table_missing": drop(("ActiveSkillType",)),
    "type_id_empty": lambda t, l: t["ActiveSkillType"][2].__setitem__("Id", ""),
    "type_id_int": lambda t, l: t["ActiveSkillType"][2].__setitem__("Id", 7),
}


@pytest.mark.parametrize("name", sorted(BAD))
def test_invalid_input_raises_value_error(name):
    t, l = make()
    BAD[name](t, l)
    with pytest.raises(ValueError):
        project_profiles(t, l)
