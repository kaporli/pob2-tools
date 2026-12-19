import re

import pytest

from pob2opt.catalog.implicits import project_implicits, weapon_ignored_stats, weapon_ranges

FIRE = "local_weapon_implicit_hidden_%_base_damage_is_fire"
COLD = "local_weapon_implicit_hidden_%_base_damage_is_cold"
LIGHT = "local_weapon_implicit_hidden_%_base_damage_is_lightning"


def _mod(mid, granted=(), **stats):
    row = {"Id": mid, "GrantedEffectsPerLevel": list(granted)}
    for n in range(1, 9):
        row[f"Stat{n}"] = None
        row[f"Stat{n}Value"] = [0, 0]
    for n, (ref, val) in enumerate(stats.values(), start=1):
        row[f"Stat{n}"] = ref
        row[f"Stat{n}Value"] = val
    return row


def _tables():
    return {
        "Stats": [{"Id": FIRE}, {"Id": COLD}, {"Id": "other_stat"}],
        "Mods": [
            _mod("none"),
            _mod("fire", a=(0, [50, 50])),
            _mod("two", a=(1, [-3, 4]), b=(2, [1, 1])),
            _mod("granted", granted=[7]),
        ],
    }


def _w(lo, hi, rows=()):
    return {"damage_min": lo, "damage_max": hi, "implicit_rows": list(rows)}


def _m(row, stats, granted=False):
    return {"mod_row": row, "mod_id": "m", "granted": granted, "stats": stats}


def _st(sid, lo, hi=None):
    return {"stat_id": sid, "min": lo, "max": lo if hi is None else hi}


def test_project_sorted_distinct():
    out = project_implicits(_tables(), [_w(1, 2, [2, 1]), _w(1, 2, [1, 3])])
    assert [m["mod_row"] for m in out] == [1, 2, 3]
    assert out[0] == {"mod_row": 1, "mod_id": "fire", "granted": False,
                      "stats": [{"stat_id": FIRE, "min": 50, "max": 50}]}
    assert out[1]["stats"] == [{"stat_id": COLD, "min": -3, "max": 4},
                               {"stat_id": "other_stat", "min": 1, "max": 1}]
    assert out[2]["granted"] is True


def test_project_empty():
    assert project_implicits(_tables(), []) == []


@pytest.mark.parametrize("bad", [
    [_w(1, 2, [4])], [_w(1, 2, [True])], [_w(1, 2, [-1])], [_w(1, 2, "x")],
    [{"damage_min": 1}], "x", [5],
])
def test_project_bad_weapons(bad):
    with pytest.raises(ValueError):
        project_implicits(_tables(), bad)


@pytest.mark.parametrize("key", ["Mods", "Stats"])
def test_project_missing_table(key):
    t = _tables()
    del t[key]
    with pytest.raises(ValueError):
        project_implicits(t, [])


@pytest.mark.parametrize("patch", [
    {"Stat1": 99}, {"Stat1": True}, {"Stat1Value": [1]}, {"Stat1Value": [5, 1]},
    {"Stat1Value": [True, 1]}, {"Stat1Value": [1.5, 2]}, {"Stat1Value": None},
    {"GrantedEffectsPerLevel": None}, {"GrantedEffectsPerLevel": [True]},
    {"Id": ""}, {"Stat3": 0, "Stat3Value": "x"},
])
def test_project_bad_mod(patch):
    t = _tables()
    t["Mods"][1].update(patch)
    with pytest.raises(ValueError):
        project_implicits(t, [_w(1, 2, [1])])


def test_project_missing_field():
    t = _tables()
    del t["Mods"][1]["Stat8"]
    with pytest.raises(ValueError):
        project_implicits(t, [_w(1, 2, [1])])


def test_no_mods():
    assert weapon_ranges(_w(5, 9), {}) == {"physical": (5, 9)}


def test_conversion_even():
    r = weapon_ranges(_w(10, 20, [0]), {0: _m(0, [_st(FIRE, 50)])})
    assert r == {"physical": (5, 10), "fire": (5, 10)}


def test_conversion_odd_floors_and_rounding():
    r = weapon_ranges(_w(11, 25, [0]), {0: _m(0, [_st(COLD, 33)])})
    assert r == {"physical": (7, 16), "cold": (3, 8)}


def test_full_and_minimum():
    assert weapon_ranges(_w(7, 9, [0]), {0: _m(0, [_st(LIGHT, 100)])}) == {
        "physical": (0, 0), "lightning": (7, 9)}
    assert weapon_ranges(_w(7, 9, [0]), {0: _m(0, [_st(FIRE, 1)])}) == {
        "physical": (6, 8), "fire": (0, 0)}


@pytest.mark.parametrize("pct", [1, 17, 33, 50, 99, 100])
@pytest.mark.parametrize("lo,hi", [(0, 0), (1, 1), (11, 25), (37, 38)])
def test_conservation(pct, lo, hi):
    r = weapon_ranges(_w(lo, hi, [0]), {0: _m(0, [_st(FIRE, pct)])})
    assert r["physical"][0] + r["fire"][0] == lo - bool(lo * pct % 100)
    assert r["physical"][1] + r["fire"][1] == hi - bool(hi * pct % 100)
    assert all(a <= b for a, b in r.values())


@pytest.mark.parametrize("weapon,mods", [
    (_w(1, 2, [0]), {}),
    (_w(1, 2, [0, 1]), {0: _m(0, [_st(FIRE, 5)]), 1: _m(1, [_st(FIRE, 5)])}),
    (_w(1, 2, [0, 0]), {0: _m(0, [_st(FIRE, 5)])}),
    (_w(1, 2, [0]), {0: _m(0, [_st("other_stat", 5)])}),
    (_w(1, 2, [0]), {0: _m(0, [_st(FIRE, 5)], granted=True)}),
    (_w(1, 2, [0]), {0: _m(0, [])}),
    (_w(1, 2, [0]), {0: _m(0, [_st(FIRE, 5), _st(COLD, 5)])}),
    (_w(1, 2, [0]), {0: _m(0, [_st(FIRE, 5, 6)])}),
    (_w(1, 2, [0]), {0: _m(0, [_st(FIRE, 0)])}),
    (_w(1, 2, [0]), {0: _m(0, [_st(FIRE, 101)])}),
    (_w(1, 2, [0]), {0: _m(0, [_st(FIRE, -5)])}),
    (_w(1, 2, [0]), {0: _m(0, [_st(FIRE, True)])}),
    (_w(1, 2, [0]), {0: _m(1, [_st(FIRE, 5)])}),
    (_w(1, 2, [0]), {0: _m(0, [_st(FIRE, 5)], granted=0)}),
    (_w(1, 2, [0]), {0: {"mod_row": 0}}),
    (_w(1, 2, [0]), None),
    (_w(5, 2), {}),
    (_w(-1, 2), {}),
    (_w(True, 2), {}),
    (_w(1.0, 2), {}),
    (_w(1, 2, [True]), {}),
    ({"damage_min": 1, "damage_max": 2}, {}),
    ({"damage_min": 1, "damage_max": 2, "implicit_rows": None}, {}),
])
def test_weapon_ranges_fail_closed(weapon, mods):
    with pytest.raises(ValueError):
        weapon_ranges(weapon, mods)


def test_fixed_local_added_damage_and_ambiguous_values():
    lo, hi = [_st(f"local_weapon_implicit_hidden_added_{k}_lightning_damage", n)
              for k, n in (("minimum", 1), ("maximum", 35))]
    w = _w(6, 23, [1])
    assert weapon_ranges(w, {1: _m(1, [lo, hi])}) == {"physical": (6, 23), "lightning": (1, 35)}
    assert weapon_ranges(w, {1: _m(1, [hi, lo])}) == {"physical": (6, 23), "lightning": (1, 35)}
    for stats in ([dict(lo, max=2), hi], [lo, dict(hi, min=0, max=0)]):
        with pytest.raises(ValueError):
            weapon_ranges(w, {1: _m(1, stats)})


def _added(kind, lo, hi, prefix="local_weapon_implicit_hidden_added_"):
    if prefix == "local_":
        names = (f"local_minimum_added_{kind}_damage", f"local_maximum_added_{kind}_damage")
    else:
        names = (f"{prefix}minimum_{kind}_damage", f"{prefix}maximum_{kind}_damage")
    return [_st(names[0], lo), _st(names[1], hi)]


def test_plain_added_pair_refused():
    with pytest.raises(ValueError, match="plain added damage"):
        weapon_ranges(_w(6, 23, [0]), {0: _m(0, _added("lightning", 0, 0, "local_"))})


@pytest.mark.parametrize("stat", ["local_crush_on_hit", "local_apply_X_armour_break_on_hit"])
def test_enemy_debuff_refused(stat):
    with pytest.raises(ValueError, match="unmodeled hit modifier"):
        weapon_ranges(_w(6, 23, [0]), {0: _m(0, [_st(stat, 1)])})


def test_neutral_recorded_and_not_applied():
    stats = [_st("local_+%_weapon_range", 3), _st("local_has_X_sockets", 3),
             _st("local_maim_on_hit_%", 10, 20)]
    w = _w(6, 23, [0])
    mods = {0: _m(0, stats)}
    assert weapon_ranges(w, mods) == {"physical": (6, 23)}
    assert weapon_ignored_stats(w, mods) == ("local_+%_weapon_range", "local_has_X_sockets",
                                             "local_maim_on_hit_%")


def test_multi_mod_conversion_with_neutral():
    mods = {0: _m(0, [_st("faster_burn_%", 20), _st(FIRE, 50)]),
            1: _m(1, [_st("base_spirit_from_equipment", 8)])}
    w = _w(10, 21, [0, 1])
    assert weapon_ranges(w, mods) == {"physical": (5, 10), "fire": (5, 10)}
    assert weapon_ignored_stats(w, mods) == ("faster_burn_%", "base_spirit_from_equipment")


def test_added_applies_after_conversion():
    # 11..25 at 33% cold: physical 7..16, cold 3..8, then +2..5 cold added
    mods = {0: _m(0, [_st(COLD, 33)]), 1: _m(1, _added("cold", 2, 5))}
    assert weapon_ranges(_w(11, 25, [0, 1]), mods) == {"physical": (7, 16), "cold": (5, 13)}


def test_mixed_hand_calculated():
    # 10..30 at 25% lightning: physical 7..22, lightning 2..7;
    # + hidden fire 1..4 and hidden lightning 3..6 -> lightning 5..13
    mods = {0: _m(0, [_st(LIGHT, 25), _st("local_projectile_speed_+%", 10)]),
            1: _m(1, _added("fire", 1, 4) + _added("lightning", 3, 6))}
    r = weapon_ranges(_w(10, 30, [0, 1]), mods)
    assert r == {"physical": (7, 22), "lightning": (5, 13), "fire": (1, 4)}


@pytest.mark.parametrize("mods,msg", [
    ({0: _m(0, [_st(FIRE, 5)]), 1: _m(1, [_st(COLD, 5)])}, "multiple base damage conversions"),
    ({0: _m(0, [_st(FIRE, 5)] + [_st(FIRE, 5)])}, "multiple base damage conversions"),
    ({0: _m(0, _added("fire", 1, 2)), 1: _m(1, _added("fire", 1, 2))}, "duplicate added"),
    ({0: _m(0, [_st("local_critical_strike_multiplier_+", 5, 9)])}, "crit modifier deferred to #232"),
    ({0: _m(0, [_st("attack_area_of_effect_+%", 25)])}, "unmodeled hit modifier stat attack_area_of_effect_+%"),
    ({0: _m(0, [_st("melee_splash", 1)])}, "unmodeled hit modifier"),
    ({0: _m(0, [_st("brand_new_stat", 1)])}, "unknown stat brand_new_stat"),
    ({0: _m(0, [_st("local_+%_weapon_range", 5)] + _added("fire", 1, 2)[:1])}, "ambiguous local added damage"),
])
def test_multi_mod_refusals(mods, msg):
    with pytest.raises(ValueError, match=re.escape(msg)):
        weapon_ranges(_w(10, 20, sorted(mods)), mods)


def test_conversion_uses_pob_double_floor():
    # PoB: floor(100 * 0.29) = 28 and floor(90 * (1 - 0.3)) = 62.
    assert weapon_ranges(_w(100, 100, [0]), {0: _m(0, [_st(FIRE, 29)])}) == {
        "physical": (71, 71), "fire": (28, 28)}
    assert weapon_ranges(_w(90, 90, [0]), {0: _m(0, [_st(COLD, 30)])}) == {
        "physical": (62, 62), "cold": (27, 27)}


def test_zero_added_pair_adds_no_type():
    assert weapon_ranges(_w(6, 23, [0]), {0: _m(0, _added("fire", 0, 0))}) == {"physical": (6, 23)}
