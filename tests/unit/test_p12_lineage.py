import copy
import json
import pytest
from pob2opt.chayula.p12_lineage import gem_links, modifier


def load(tmp_path, tables):
    p = tmp_path / "tables.json"
    p.write_text(json.dumps(tables), encoding="utf-8")
    return json.loads(p.read_text(encoding="utf-8"))


def base():
    padding = {f"Stat{i}{suffix}": val for i in range(1, 9)
               for suffix, val in (("", None), ("Value", [0, 0]))}
    return {
        "BaseItemTypes": [{"Id": "B0"}, {"Id": "B1"}],
        "GrantedEffects": [{"Id": "E0", "IsSupport": False}, {"Id": "E1", "IsSupport": True}],
        "GemEffects": [{"Id": "V0", "GrantedEffect": 0}, {"Id": "V1", "GrantedEffect": 1}],
        "SkillGems": [
            {"BaseItemType": 1, "GemEffects": [1, 0]},
            {"BaseItemType": 0, "GemEffects": [1]},
        ],
        "Stats": [{"Id": "s0"}, {"Id": "s1"}],
        "Mods": [
            {**padding, "Id": "m", "Stat1": 0, "Stat1Value": [1, 2], "Stat2": None, "Stat2Value": None},
            {**padding, "Id": "m", "Stat1": 1, "Stat1Value": [3.5, 4]},
            {**padding, "Id": "other"},
        ],
    }


def test_gem_links_sorted_and_resolved(tmp_path):
    out = gem_links(load(tmp_path, base()))
    keys = [(d["gem_row"], d["variant_row"], d["effect_row"]) for d in out]
    assert keys == [(0, 0, 0), (0, 1, 1), (1, 1, 1)]
    assert out[0]["gem_id"] == "B1" and out[0]["variant_id"] == "V0"
    assert out[0]["effect_id"] == "E0" and out[0]["support"] is False
    assert out[1]["support"] is True
    assert out[2]["base_row"] == 0


def test_gem_links_empty_gems(tmp_path):
    t = base()
    t["SkillGems"] = []
    assert gem_links(load(tmp_path, t)) == []


def _set(path, value):
    def f(t):
        d = t
        for p in path[:-1]:
            d = d[p]
        d[path[-1]] = value
    return f


def _del(path):
    def f(t):
        d = t
        for p in path[:-1]:
            d = d[p]
        del d[path[-1]]
    return f


GEM_BAD = [
    _set(["SkillGems", 0, "GemEffects"], 0),
    _set(["GemEffects", 0, "GrantedEffect"], [0]),
    _set(["SkillGems", 0, "BaseItemType"], 2),
    _set(["SkillGems", 0, "BaseItemType"], -1),
    _set(["SkillGems", 0, "BaseItemType"], True),
    _set(["SkillGems", 0, "BaseItemType"], "1"),
    _set(["SkillGems", 0, "GemEffects"], []),
    _set(["SkillGems", 0, "GemEffects"], [0, 9]),
    _del(["SkillGems", 0, "GemEffects"]),
    _set(["GemEffects", 0, "GrantedEffect"], []),
    _set(["GrantedEffects", 0, "IsSupport"], 1),
    _del(["GrantedEffects", 0, "IsSupport"]),
    _set(["GrantedEffects", 0, "Id"], ""),
    _set(["BaseItemTypes", 1, "Id"], None),
    _set(["GemEffects", 0], "row"),
    _del(["GemEffects"]),
    _set(["BaseItemTypes"], {"a": 1}),
]


@pytest.mark.parametrize("mutate", GEM_BAD)
def test_gem_links_invalid(tmp_path, mutate):
    t = base()
    mutate(t)
    with pytest.raises(ValueError):
        gem_links(load(tmp_path, t))


def test_gem_links_non_dict_tables():
    with pytest.raises(ValueError):
        gem_links(None)


def test_modifier_returns_all_matching_rows(tmp_path):
    out = modifier(load(tmp_path, base()), "m")
    assert [(d["mod_row"], d["slot"], d["stat_id"]) for d in out] == [(0, 1, "s0"), (1, 1, "s1")]
    assert (out[0]["lo"], out[0]["hi"]) == (1, 2)
    assert (out[1]["lo"], out[1]["hi"]) == (3.5, 4)
    assert modifier(load(tmp_path, base()), "other") == []


def test_modifier_unknown_and_bad_id(tmp_path):
    t = load(tmp_path, base())
    with pytest.raises(KeyError):
        modifier(t, "nope")
    for bad in ("", None, 5):
        with pytest.raises(ValueError):
            modifier(t, bad)


MOD_BAD = [
    _del(["Mods", 0, "Stat8"]),
    _del(["Mods", 0, "Stat8Value"]),
    _set(["Mods", 0, "Stat1Value"], [1]),
    _set(["Mods", 0, "Stat1Value"], None),
    _set(["Mods", 0, "Stat1Value"], [1, "2"]),
    _set(["Mods", 0, "Stat1Value"], [1, float("nan")]),
    _set(["Mods", 0, "Stat1Value"], [float("inf"), 2]),
    _set(["Mods", 0, "Stat1Value"], [True, 2]),
    _set(["Mods", 0, "Stat1"], 5),
    _set(["Mods", 0, "Stat1"], True),
    _set(["Mods", 0, "Stat2Value"], [1, 2]),
    _set(["Stats", 0, "Id"], ""),
    _del(["Stats"]),
]


@pytest.mark.parametrize("mutate", MOD_BAD)
def test_modifier_invalid(tmp_path, mutate):
    t = copy.deepcopy(base())
    mutate(t)
    if "Stats" not in t:
        t = {k: v for k, v in t.items()}
    with pytest.raises(ValueError):
        modifier(t, "m")
