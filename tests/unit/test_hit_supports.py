"""Support catalog structure (v3 projection over synthetic tables and client text) and `scale`."""
import copy
from fractions import Fraction

import pytest

from pob2opt.catalog.hit_supports import project_supports, scale

EF = "SupportElementalFocusPlayer"
CD = "SupportControlledDestructionPlayer"
ELEMENTAL = "support_gem_elemental_damage_+%_final"
CDSTAT = "support_controlled_destruction_spell_damage_+%_final"


def _client(texts):
    """{stat id: wording of the positive variant} as the `load_support` result."""
    stats, text = {}, {}
    for stat, wording in texts.items():
        stats[stat] = {"Id": stat, "IsLocal": False, "IsWeaponLocal": False, "Semantic": 1, "IsVirtual": False,
                       "Category": 1, "IsScalable": True, "ContextFlags": [], "DotFlag": []}
        text[stat] = {"stats": [stat], "variants": [{"conds": [(1, None, None)], "modes": [], "text": wording,
                                                     "handlers": {}}]}
    return {"stats": stats, "text": text}


CLIENT = _client({ELEMENTAL: "Supported Skills deal {0}% more Elemental Damage",
                  CDSTAT: "Supported Spells deal {0}% more Hit Damage"})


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
        "Stats": [{"Id": ELEMENTAL}, {"Id": CDSTAT}],
        "ActiveSkillType": [{"Id": "Hit"}, {"Id": "Spell"}, {"Id": "AND"}],
        "GrantedEffects": [effect(EF, [0], 0), effect(CD, [0, 1, 2], 1)],
        "GrantedEffectStatSets": [{"ConstantStats": [0], "ConstantStatsValues": [30], "ImplicitStats": []},
                                  {"ConstantStats": [1], "ConstantStatsValues": [-40], "ImplicitStats": []}],
        "GrantedEffectsPerLevel": [
            {"GrantedEffect": e, "Level": lv, "CostMultiplier": 100, "ReservationMultiplier": 100}
            for e in (0, 1) for lv in (1, 2)],
        "GrantedEffectStatSetsPerLevel": [stat_level(s, lv, s) for s in (0, 1) for lv in (1, 2)],
    }


def _project(t, client=CLIENT):
    return project_supports(t, "v3", client)


def test_projection():
    out = _project(_tables())
    assert [(d["effect_id"], d["level"]) for d in out] == [(CD, 1), (CD, 2), (EF, 1), (EF, 2)]
    assert out[0]["required"] == ["Hit", "Spell"] and out[0]["stat_level_row"] == 2
    assert [(m["stat"], m["name"], m["kind"], m["value"], m["types"], m["tags"]) for m in out[0]["mods"]] == [
        (CDSTAT, "Damage", "MORE", -40, None, ["Hit", "Spell"])]
    assert out[2]["required"] == [] and out[2]["mods"][0]["types"] == ("cold", "fire", "lightning")
    assert out[2]["mods"][0]["value"] == 30 and out[2]["mods"][0]["source"] == "grammar"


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
def test_a_changed_table_never_projects_the_same_rows(mutate):
    t = _tables()
    mutate(t)
    try:
        out = _project(t)
    except ValueError:
        return
    assert out != _project(_tables())


def _index():
    return {(d["effect_id"], d["level"]): d for d in _project(_tables())}


def test_scale_applies_the_extra_increased_and_more_only():
    # The supports' own rows go through the character model: scale checks the selection and applies what the caller passes.
    ranges = {"fire": (10, 20), "physical": (10, 20)}
    out = scale(ranges, {"Hit"}, ((EF, 1),), _index(), increased=(50,), more=((30, ("fire",)),))
    assert out["fire"] == (Fraction(10) * Fraction(3, 2) * Fraction(13, 10), Fraction(20) * Fraction(3, 2) * Fraction(13, 10))
    assert out["physical"] == (Fraction(15), Fraction(30))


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


def test_scale_refuses_an_entry_of_the_retired_catalogs():
    idx = _index()
    idx[(EF, 1)] = {"effect_id": EF, "level": 1, "stat_id": ELEMENTAL, "percent": 30}  # v1 entry
    with pytest.raises(ValueError, match="retired"):
        scale({"fire": (1, 2)}, {"Hit"}, ((EF, 1),), idx)
    idx[(EF, 1)] = dict(idx[(EF, 2)], level=1, mods=[{"stat": ELEMENTAL, "kind": "MORE", "value": 30}])  # v2 entry
    with pytest.raises(ValueError, match="retired"):
        scale({"fire": (1, 2)}, {"Hit"}, ((EF, 1),), idx)
    with pytest.raises(ValueError):
        scale({"fire": (1, 2)}, {"Hit"}, (), _index(), increased=(True,))


@pytest.mark.parametrize("selection", [((EF, True),), ((EF, 1), (EF, 2)), ((EF, 0),)])
def test_bad_identity_or_duplicate_effect(selection):
    with pytest.raises(ValueError):
        scale({"fire": (10, 20)}, {"Hit"}, selection, _index())


def test_increases_are_summed_before_more():
    assert scale({"fire": (10, 20)}, {"Hit"}, ((EF, 1),), _index(),
                 increased=(30, 20)) == {"fire": (Fraction(15), Fraction(30))}


MP = "SupportMeleePhysicalDamagePlayer"
INC = "SupportSyntheticIncreasePlayer"
AREA = "SupportSyntheticAreaPlayer"
PHYS = "support_melee_physical_damage_+%_final"
SPEED = "support_melee_physical_damage_attack_speed_+%_final"
AREASTAT = "support_area_concentrate_area_damage_+%_final"
CLIENT2 = _client({PHYS: "Supported Skills deal {0}% more [Melee] [Physical] Damage",
                   SPEED: "Supported Skills have {0}% more [Attack] Speed",
                   "damage_+%": "Supported Skills deal {0}% increased Damage",
                   AREASTAT: "Supported Skills deal {0}% more Area Damage"})


def _tables2():
    def effect(eid, allowed, stat_set, excluded=()):
        return {"Id": eid, "IsSupport": True, "ExcludedActiveSkillTypes": list(excluded),
                "AddedActiveSkillTypes": [], "AddedMinionActiveSkillTypes": [], "SupportWeaponRestrictions": [],
                "AllowedActiveSkillTypes": allowed, "StatSet": stat_set, "AdditionalStatSets": [], "CostTypes": []}

    def stat_set(consts):
        return {"ConstantStats": [c for c, _ in consts], "ConstantStatsValues": [v for _, v in consts],
                "ImplicitStats": []}

    def stat_level(sset, level, extra=()):
        return {"StatSet": sset, "GemLevel": level, "GrantedEffects": [sset], "FloatStats": [],
                "BaseResolvedValues": [], "AdditionalStats": [s for s, _ in extra],
                "AdditionalStatsValues": [v for _, v in extra], "BaseMultiplier": 0}

    # types: 0 Melee, 1 Hit, 2 Triggered, 3 Spell, 4 Area, 5 AND, 6 OR, 7 NOT
    # stats: 0 melee physical more, 1 attack speed, 2 damage_+%, 3 area more, 4 unmodeled condition
    return {
        "Stats": [{"Id": PHYS}, {"Id": SPEED}, {"Id": "damage_+%"}, {"Id": AREASTAT},
                  {"Id": "support_synthetic_condition_damage_+%_final"}],
        "ActiveSkillType": [{"Id": n} for n in ("Melee", "Hit", "Triggered", "Spell", "Area", "AND", "OR", "NOT")],
        "GrantedEffects": [
            effect(MP, [0], 0, excluded=[2]),
            effect(INC, [1], 1),
            effect(AREA, [1], 2),
            effect("SupportSyntheticConditionPlayer", [1], 3),
            effect("SupportSyntheticCostPlayer", [1], 4),
            {"Id": "SyntheticActive", "IsSupport": False},
        ],
        "GrantedEffectStatSets": [stat_set([(0, 35), (1, -10)]), stat_set([]), stat_set([(3, 30)]),
                                  stat_set([(4, 50)]), stat_set([(3, 30)])],
        "GrantedEffectsPerLevel": [
            {"GrantedEffect": e, "Level": lv, "CostMultiplier": 120 if e == 4 else 100, "ReservationMultiplier": 100}
            for e in (0, 1, 2, 3, 4) for lv in (1, 2)],
        "GrantedEffectStatSetsPerLevel": [
            stat_level(s, lv, [(2, 20 + 4 * (lv - 1))] if s == 1 else ())
            for s in (0, 1, 2, 3, 4) for lv in (1, 2)],
    }


def _project2(t):
    return project_supports(t, "v3", CLIENT2)


def _index2():
    return {(d["effect_id"], d["level"]): d for d in _project2(_tables2())}


def _rows(idx, key):
    return [(m["stat"], m["name"], m["kind"], m["value"], m["types"], m["tags"]) for m in idx[key]["mods"]]


def test_models_only_supports_with_readable_unconditional_stats():
    idx = _index2()
    assert sorted({k[0] for k in idx}) == sorted([AREA, INC, MP])
    assert sorted(k[1] for k in idx) == [1, 1, 1, 2, 2, 2]
    e = idx[(MP, 2)]
    assert (e["required"], e["allowed"], e["excluded"], e["neutral"], e["ignored"], e["added"]) == (
        ["Attack", "Melee"], ["Melee"], ["Triggered"], [], [], [])
    assert _rows(idx, (MP, 2)) == [(PHYS, "Damage", "MORE", 35, ("physical",), ["Melee"]),
                                   (SPEED, "Speed", "MORE", -10, None, ["Attack"])]
    assert _rows(idx, (INC, 2)) == [("damage_+%", "Damage", "INC", 24, None, [])]


@pytest.mark.parametrize("mutate", [
    _set(("GrantedEffects", 0, "SupportWeaponRestrictions"), [0]),
    _set(("GrantedEffects", 0, "AddedActiveSkillTypes"), [1]),
    _set(("GrantedEffectStatSets", 0, "ConstantStats"), [0, 4]),
    _set(("GrantedEffectStatSets", 0, "ConstantStatsValues"), [35, True]),
    _set(("GrantedEffectStatSetsPerLevel", 0, "BaseMultiplier"), 1),
    _set(("GrantedEffectsPerLevel", 0, "Level"), True),
    _set(("GrantedEffectStatSetsPerLevel", 0, "GrantedEffects"), [1]),
    lambda t: t["GrantedEffectStatSetsPerLevel"].pop(0),
    lambda t: t["GrantedEffectStatSets"][0].pop("ImplicitStats"),
])
def test_excludes_unmodeled_or_unreadable_support(mutate):
    t = _tables2()
    mutate(t)
    assert MP not in {d["effect_id"] for d in _project2(t)}
    assert INC in {d["effect_id"] for d in _project2(t)}


def test_an_unreadable_unmodeled_support_does_not_stop_the_others():
    t = _tables2()
    t["GrantedEffects"][3]["AllowedActiveSkillTypes"] = [99]
    assert MP in {d["effect_id"] for d in _project2(t)}


def test_a_scope_word_needs_the_client_text():
    stats = {d["effect_id"] for d in project_supports(_tables2(), "v3", _client({}))}
    assert MP not in stats and AREA not in stats and INC not in stats


def test_type_filtered_more_is_a_row_of_the_entry_not_applied_by_scale():
    out = scale({"physical": (100, 200), "fire": (100, 200)}, {"Melee", "Hit"}, ((MP, 1),), _index2())
    assert out == {"physical": (Fraction(100), Fraction(200)), "fire": (Fraction(100), Fraction(200))}
    assert _rows(_index2(), (MP, 1))[0][1:5] == ("Damage", "MORE", 35, ("physical",))


@pytest.mark.parametrize("tags, sel", [
    ({"Hit"}, (MP, 1)),
    ({"Melee", "Triggered"}, (MP, 1)),
])
def test_tag_mismatch_and_excluded_type_refused(tags, sel):
    with pytest.raises(ValueError):
        scale({"fire": (1, 2)}, tags, (sel,), _index2())


def test_level_boundary_and_duplicates():
    idx = _index2()
    scale({"fire": (1, 2)}, {"Melee"}, ((MP, 2),), idx)
    for sel in ((MP, 3), (MP, 0)):
        with pytest.raises(ValueError):
            scale({"fire": (1, 2)}, {"Melee"}, (sel,), idx)
    with pytest.raises(ValueError):
        scale({"fire": (1, 2)}, {"Melee"}, ((MP, 1), (MP, 2)), idx)


@pytest.mark.parametrize("allowed, excluded, tags, ok", [
    (["Hit", "Spell", "OR"], [], {"Spell"}, True),
    (["Hit", "Spell"], [], {"Spell"}, True),
    (["Hit", "Spell", "AND"], [], {"Spell"}, False),
    (["Hit", "Triggered", "NOT", "AND"], [], {"Hit"}, True),
    (["Hit", "Triggered", "NOT", "AND"], [], {"Hit", "Triggered"}, False),
    (["Hit"], ["Spell", "Area"], {"Hit", "Area"}, False),
    (["Hit"], ["Spell", "Area", "AND"], {"Hit", "Area"}, True),
])
def test_skill_type_expressions(allowed, excluded, tags, ok):
    idx = _index2()
    idx[(AREA, 1)] = dict(idx[(AREA, 1)], allowed=allowed, excluded=excluded)
    if ok:
        scale({"fire": (1, 2)}, tags, ((AREA, 1),), idx)
    else:
        with pytest.raises(ValueError):
            scale({"fire": (1, 2)}, tags, ((AREA, 1),), idx)


@pytest.mark.parametrize("change", [
    {"allowed": ["AND"]}, {"allowed": None}, {"excluded": [3]},
    {"mods": [{"stat": "damage_+%", "kind": "MORE", "value": 20}]},
    {"mods": []},
])
def test_rejects_malformed_entry(change):
    idx = _index2()
    idx[(AREA, 1)] = dict(idx[(AREA, 1)], **change)
    with pytest.raises(ValueError):
        scale({"fire": (1, 2)}, {"Hit"}, ((AREA, 1),), idx)


def test_increase_below_minus_100_refused():
    with pytest.raises(ValueError):
        scale({"fire": (1, 2)}, {"Hit"}, ((AREA, 1),), _index2(), increased=(-121,))


def _typed(t):
    t["ActiveSkillType"] += [{"Id": n} for n in ("Duration", "Cooldown", "SupportedByFoo", "Chaos")]
    return t


def test_added_marker_types_allowed_others_refused():
    t = _typed(_tables2())
    t["GrantedEffects"][2]["AddedActiveSkillTypes"] = [8, 10]
    assert [d["added"] for d in _project2(t) if d["effect_id"] == AREA] == [["Duration", "SupportedByFoo"]] * 2
    t["GrantedEffects"][2]["AddedActiveSkillTypes"] = [8, 11]
    assert AREA not in {d["effect_id"] for d in _project2(t)}


def test_refuses_selection_where_one_adds_a_type_another_filters_on():
    t = _typed(_tables2())
    t["GrantedEffects"][2]["AddedActiveSkillTypes"] = [8]
    idx = {(d["effect_id"], d["level"]): d for d in _project2(t)}
    idx[(MP, 1)] = dict(idx[(MP, 1)], allowed=["Melee", "Duration", "OR"])
    tags = {"Melee", "Hit", "Area"}
    scale({"fire": (1, 2)}, tags, ((AREA, 1),), idx)
    scale({"fire": (1, 2)}, tags, ((MP, 1),), idx)
    with pytest.raises(ValueError):
        scale({"fire": (1, 2)}, tags, ((AREA, 1), (MP, 1)), idx)


def test_ignores_ailment_stats_but_not_conditional_hit_stats():
    t = _tables2()
    t["Stats"] += [{"Id": "support_x_poison_effect_+%_final"}, {"Id": "support_x_hit_damage_+%_final_per_poison_stack"}]
    t["GrantedEffectStatSets"][0]["ConstantStats"].append(5)
    t["GrantedEffectStatSets"][0]["ConstantStatsValues"].append(20)
    d = [d for d in _project2(t) if d["effect_id"] == MP][0]
    assert d["ignored"] == ["support_x_poison_effect_+%_final"] and d["neutral"] == []
    t["GrantedEffectStatSets"][0]["ConstantStats"][-1] = 6
    assert MP not in {d["effect_id"] for d in _project2(t)}


def test_empty_allowed_list_is_unrestricted():
    t = _tables2()
    t["GrantedEffects"][0]["AllowedActiveSkillTypes"] = []
    assert MP in {e["effect_id"] for e in _project2(t)}


@pytest.mark.parametrize("stat", ["aftershock_damage_+%_final_from_support_dual_cascade_aftershocks",
                                  "damage_+%_with_hits_and_ailments"])
def test_hit_relevant_stats_are_not_ignored_as_ailments(stat):
    from pob2opt.catalog.hit_supports import _ailment
    assert not _ailment(stat)


def _implicit(*ids):
    t = _tables2()
    base = len(t["Stats"])
    t["Stats"] += [{"Id": i} for i in ids]
    t["GrantedEffectStatSets"][2]["ImplicitStats"] = list(range(base, base + len(ids)))
    return t


def _entry(t):
    return {d["effect_id"]: d for d in _project2(t)}.get(AREA)


def test_neutral_implicit_flags_are_allowed():
    for flag in ("cannot_inflict_elemental_ailments", "never_ignite", "never_freeze", "cannot_cause_bleeding",
                 "wall_is_created_in_a_circle_instead", "cannot_break_armour"):
        d = _entry(_implicit(flag))
        assert d["implicit"] == [flag] and d["cannot_crit"] is False


def test_global_cannot_crit_is_recorded_on_the_entry():
    d = _entry(_implicit("global_cannot_crit", "never_ignite"))
    assert d["cannot_crit"] is True and d["implicit"] == ["global_cannot_crit", "never_ignite"]


@pytest.mark.parametrize("flag", ["triggered_by_generic_ongoing_trigger", "skill_used_by_totem", "no_cost",
                                  "base_skill_is_sealed_skill", "curse_apply_as_curse_zone",
                                  "skill_has_spectral_arrows"])
def test_other_implicit_stats_stay_refused(flag):
    assert _entry(_implicit(flag)) is None
    assert _entry(_implicit("never_ignite", flag)) is None
