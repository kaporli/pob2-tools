import copy

import pytest

from pob2opt.catalog.weapons import project_requirements, project_weapons


def make_tables():
    return {
        "ItemClasses": [{"Id": "Bow"}, {"Id": "OneHandSword"}, {"Id": "Wand"}],
        "WeaponClasses": [{"ItemClass": 0}, {"ItemClass": 1}],
        "BaseItemTypes": [
            {"Id": "Items/Bow1", "ItemClass": 0, "Implicit_Mods": [5, 6]},
            {"Id": "Items/Sword1", "ItemClass": 1, "Implicit_Mods": []},
        ],
        "WeaponTypes": [
            {"BaseItemType": 1, "WeaponClass": 1, "Speed": 600,
             "DamageMin": 5, "DamageMax": 9, "CritChance": 500},
            {"BaseItemType": 0, "WeaponClass": 0, "Speed": 1000,
             "DamageMin": 0, "DamageMax": 0, "CritChance": 0},
        ],
        "ActiveSkills": [
            {"Id": "Fireball", "WeaponRequirements": None},
            {"Id": "Shot", "WeaponRequirements": 0},
        ],
        "ActiveSkillWeaponRequirement": [{"Id": "BowReq", "WieldableClasses": [1, 0]}],
        "WieldableClasses": [
            {"ItemClass": 0, "TwoWeaponSlots": False},
            {"ItemClass": 2, "TwoWeaponSlots": True},
        ],
    }


def make_profiles():
    return [
        {"effect_id": "z", "effect_row": 3, "active_row": 1,
         "active_id": "Shot", "extra": 1},
        {"effect_id": "a", "effect_row": 4, "active_row": 0, "active_id": "Fireball"},
    ]


def test_weapons_projection_keeps_source_order():
    t = make_tables()
    out = project_weapons(t)
    assert out == [
        {"weapon_row": 0, "base_row": 1, "base_id": "Items/Sword1", "class_row": 1,
         "class_id": "OneHandSword", "speed_us": 600000, "damage_min": 5,
         "damage_max": 9, "crit_raw": 500, "implicit_rows": []},
        {"weapon_row": 1, "base_row": 0, "base_id": "Items/Bow1", "class_row": 0,
         "class_id": "Bow", "speed_us": 1000000, "damage_min": 0,
         "damage_max": 0, "crit_raw": 0, "implicit_rows": [5, 6]},
    ]


def test_implicit_rows_is_a_copy():
    t = make_tables()
    out = project_weapons(t)
    out[1]["implicit_rows"].append(99)
    assert t["BaseItemTypes"][0]["Implicit_Mods"] == [5, 6]


WEAPON_BAD = [
    lambda t: t["BaseItemTypes"][0].update(ItemClass=1),
    lambda t: t["WeaponTypes"][0].update(Speed=0),
    lambda t: t["WeaponTypes"][0].update(Speed=-5),
    lambda t: t["WeaponTypes"][0].update(Speed=True),
    lambda t: t["WeaponTypes"][0].update(DamageMin=10),
    lambda t: t["WeaponTypes"][0].update(DamageMin=-1, DamageMax=3),
    lambda t: t["WeaponTypes"][0].update(CritChance=-1),
    lambda t: t["WeaponTypes"][0].update(BaseItemType=2),
    lambda t: t["WeaponTypes"][0].update(BaseItemType=-1),
    lambda t: t["WeaponTypes"][0].update(WeaponClass=True),
    lambda t: t["WeaponTypes"][0].update(WeaponClass=5),
    lambda t: t["WeaponTypes"][0].pop("Speed"),
    lambda t: t["WeaponTypes"][0].pop("CritChance"),
    lambda t: t["BaseItemTypes"][1].update(Id=""),
    lambda t: t["BaseItemTypes"][1].update(Id=None),
    lambda t: t["ItemClasses"][1].update(Id=""),
    lambda t: t["BaseItemTypes"][1].update(Implicit_Mods=[-1]),
    lambda t: t["BaseItemTypes"][1].update(Implicit_Mods=[True]),
    lambda t: t["BaseItemTypes"][1].update(Implicit_Mods=None),
    lambda t: t["BaseItemTypes"][0].update(Id="Items/Sword1"),
    lambda t: t["WeaponTypes"].append(dict(t["WeaponTypes"][0])),
    lambda t: t.pop("WeaponClasses"),
    lambda t: t.update(WeaponTypes="x"),
]


@pytest.mark.parametrize("mutate", WEAPON_BAD)
def test_weapons_reject_malformed(mutate):
    t = make_tables()
    mutate(t)
    with pytest.raises(ValueError):
        project_weapons(t)


def test_requirements_sorted_with_null_and_order_preserved():
    t = make_tables()
    out = project_requirements(t, make_profiles())
    assert out == [
        {"effect_id": "a", "effect_row": 4, "active_row": 0,
         "requirement_row": None, "requirement_id": None, "allowed": []},
        {"effect_id": "z", "effect_row": 3, "active_row": 1,
         "requirement_row": 0, "requirement_id": "BowReq", "allowed": [
             {"wield_row": 1, "class_row": 2, "class_id": "Wand", "two_slots": True},
             {"wield_row": 0, "class_row": 0, "class_id": "Bow", "two_slots": False},
         ]},
    ]


def test_requirements_do_not_mutate_inputs():
    t, p = make_tables(), make_profiles()
    before = copy.deepcopy((t, p))
    project_requirements(t, p)
    assert (t, p) == before


REQ_BAD = [
    lambda t, p: p[0].update(active_id="Fireball"),
    lambda t, p: p[0].update(active_row=2),
    lambda t, p: p[0].update(active_row=-1),
    lambda t, p: p[0].update(active_row=True),
    lambda t, p: p[0].update(effect_id=""),
    lambda t, p: p[0].update(effect_id=3),
    lambda t, p: p[0].update(effect_row=True),
    lambda t, p: p[0].pop("effect_row"),
    lambda t, p: p[0].pop("active_id"),
    lambda t, p: t["ActiveSkills"][1].update(WeaponRequirements=1),
    lambda t, p: t["ActiveSkills"][1].update(WeaponRequirements=True),
    lambda t, p: t["ActiveSkills"][1].pop("WeaponRequirements"),
    lambda t, p: t["ActiveSkillWeaponRequirement"][0].update(Id=""),
    lambda t, p: t["ActiveSkillWeaponRequirement"][0].update(WieldableClasses=[2]),
    lambda t, p: t["ActiveSkillWeaponRequirement"][0].update(WieldableClasses=[True]),
    lambda t, p: t["ActiveSkillWeaponRequirement"][0].update(WieldableClasses=0),
    lambda t, p: t["WieldableClasses"][0].update(ItemClass=3),
    lambda t, p: t["WieldableClasses"][0].update(TwoWeaponSlots=1),
    lambda t, p: t["WieldableClasses"][0].pop("TwoWeaponSlots"),
    lambda t, p: t["ItemClasses"][0].update(Id=""),
    lambda t, p: t.pop("ActiveSkillWeaponRequirement"),
    lambda t, p: p.append(dict(p[0])),
    lambda t, p: p.append("bad"),
]


@pytest.mark.parametrize("mutate", REQ_BAD)
def test_requirements_reject_malformed(mutate):
    t, p = make_tables(), make_profiles()
    mutate(t, p)
    with pytest.raises(ValueError):
        project_requirements(t, p)
