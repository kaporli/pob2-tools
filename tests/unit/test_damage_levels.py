import copy
import pytest

from pob2opt.catalog.damage_levels import project_levels


def make():
    stats = [{"Id": i} for i in (
        "spell_minimum_base_physical_damage", "spell_maximum_base_physical_damage",
        "spell_minimum_base_fire_damage", "spell_maximum_base_fire_damage", "other")]
    tables = {
        "Stats": stats,
        "GrantedEffects": [{"Id": "Other", "StatSet": 0, "AdditionalStatSets": []},
                           {"Id": "Fireball", "StatSet": 1, "AdditionalStatSets": [0, 0]}],
        "GrantedEffectStatSets": [{"Id": "OtherSet"}, {"Id": "FireballSet"}],
        "GrantedEffectStatSetsPerLevel": [
            {"StatSet": 1, "GemLevel": 5, "GrantedEffects": [0, 1], "BaseMultiplier": -2500,
             "FloatStats": [0, 1, 2, 3, 4], "BaseResolvedValues": [1, 3, 10, 20, 7]},
            {"StatSet": 1, "GemLevel": 6, "GrantedEffects": [0], "BaseMultiplier": 0,
             "FloatStats": [], "BaseResolvedValues": []},
        ],
    }
    costs = [{"effect_id": "Fireball", "effect_row": 1, "level_row": 9, "level": lv, "cost": 1}
             for lv in (6, 5, 7)]
    profiles = [{"effect_id": "Fireball", "effect_row": 1}]
    return tables, costs, profiles


def run(mut=None):
    t, c, p = make()
    if mut:
        mut(t, c, p)
    return project_levels(t, c, p)


def test_resolved_row_and_sorting():
    out = run()
    assert [r["level"] for r in out] == [5, 6, 7]
    r = out[0]
    assert r == {"effect_id": "Fireball", "effect_row": 1, "level": 5, "level_row": 9,
                 "set_row": 1, "set_id": "FireballSet", "stat_level_row": 0,
                 "multiplier_bp": 7500, "additional_sets": 2,
                 "spell": {"physical": [1, 3], "fire": [10, 20]}}
    assert isinstance(r, dict) and type(r["spell"]) is dict


def test_unresolved_rows():
    out = run()
    # level 6 lists effect_row 0 only; level 7 has no stat level
    for r in out[1:]:
        assert r["stat_level_row"] is None and r["multiplier_bp"] is None and r["spell"] == {}
        assert r["set_id"] == "FireballSet" and r["additional_sets"] == 2


def test_costs_without_profile_skipped_even_if_malformed():
    def mut(t, c, p):
        c.append({"effect_id": "Ghost", "effect_row": 99, "level_row": 0, "level": 1})
    assert len(run(mut)) == 3
    assert run(lambda t, c, p: p.clear()) == []


def test_other_effect_sorted_by_effect_id():
    def mut(t, c, p):
        c.append({"effect_id": "Other", "effect_row": 0, "level_row": 1, "level": 1})
        p.append({"effect_id": "Other", "effect_row": 0})
    out = run(mut)
    assert [(r["effect_id"], r["level"]) for r in out][0] == ("Fireball", 5)
    assert out[-1]["effect_id"] == "Other"


def stat(i, **kw):
    return lambda t, c, p: t["GrantedEffectStatSetsPerLevel"][0].update(kw)


BAD = {
    "effect_id_mismatch": lambda t, c, p: t["GrantedEffects"][1].update(Id="Nope"),
    "effect_row_out_of_range": lambda t, c, p: (c[0].update(effect_row=5), p[0].update(effect_row=5)),
    "statset_out_of_range": lambda t, c, p: t["GrantedEffects"][1].update(StatSet=9),
    "statset_negative": lambda t, c, p: t["GrantedEffects"][1].update(StatSet=-1),
    "statset_bool": lambda t, c, p: t["GrantedEffects"][1].update(StatSet=True),
    "statset_missing": lambda t, c, p: t["GrantedEffects"][1].pop("StatSet"),
    "set_missing_id": lambda t, c, p: t["GrantedEffectStatSets"][1].pop("Id"),
    "additional_not_list": lambda t, c, p: t["GrantedEffects"][1].update(AdditionalStatSets=3),
    "additional_missing": lambda t, c, p: t["GrantedEffects"][1].pop("AdditionalStatSets"),
    "table_missing": lambda t, c, p: t.pop("Stats"),
    "duplicate_cost": lambda t, c, p: c.append(dict(c[0])),
    "cost_level_bool": lambda t, c, p: c[0].update(level=True),
    "cost_field_missing": lambda t, c, p: c[0].pop("level_row"),
    "duplicate_stat_level": lambda t, c, p: t["GrantedEffectStatSetsPerLevel"].append(
        copy.deepcopy(t["GrantedEffectStatSetsPerLevel"][0])),
    "multiplier_float": stat(0, BaseMultiplier=1.5),
    "multiplier_bool": stat(0, BaseMultiplier=True),
    "multiplier_missing": lambda t, c, p: t["GrantedEffectStatSetsPerLevel"][0].pop("BaseMultiplier"),
    "granted_effects_bool_index": stat(0, GrantedEffects=[True]),
    "granted_effects_negative": stat(0, GrantedEffects=[-1]),
    "float_stat_out_of_range": stat(0, FloatStats=[0, 1, 2, 3, 99]),
    "float_stat_bool": stat(0, FloatStats=[0, 1, 2, 3, True]),
    "values_not_parallel": stat(0, BaseResolvedValues=[1, 3]),
    "unpaired_endpoint": stat(0, FloatStats=[0, 2, 3, 4], BaseResolvedValues=[1, 10, 20, 7]),
    "duplicate_endpoint": stat(0, FloatStats=[0, 1, 1], BaseResolvedValues=[1, 3, 4]),
    "noninteger_value": stat(0, BaseResolvedValues=[1.5, 3, 10, 20, 7]),
    "bool_value": stat(0, BaseResolvedValues=[True, 3, 10, 20, 7]),
    "negative_value": stat(0, BaseResolvedValues=[-1, 3, 10, 20, 7]),
    "inverted_range": stat(0, BaseResolvedValues=[4, 3, 10, 20, 7]),
}


@pytest.mark.parametrize("name", sorted(BAD))
def test_malformed_input_raises(name):
    with pytest.raises(ValueError):
        run(BAD[name])


def test_equal_endpoints_and_unrelated_stats_allowed():
    out = run(stat(0, BaseResolvedValues=[2, 2, 5, 5, -9]))
    assert out[0]["spell"] == {"physical": [2, 2], "fire": [5, 5]}


def test_inputs_not_mutated_and_plain_dicts():
    t, c, p = make()
    before = copy.deepcopy((t, c, p))
    out = project_levels(t, c, p)
    assert (t, c, p) == before and isinstance(out, list)
    assert all(type(r) is dict for r in out)
