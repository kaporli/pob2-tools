import pytest
from pob2opt.chayula.p12_sample import GEM_ID, compare_samples

LINK = {"gem_id": GEM_ID, "variant_id": "FlickerStrike",
        "effect_id": "FlickerStrikePlayer", "support": False}
ROW = {"slot": 1, "stat_id": "additional_strength", "lo": 10, "hi": 20}


def gems(extra="", entry=GEM_ID):
    return (f'return {{\n\t["{entry}"] = {{\n\t\tgemType = "Attack",\n\t\tgameId = "{GEM_ID}",\n'
            '\t\tvariantId = "FlickerStrike",\n\t\tgrantedEffectId = "FlickerStrikePlayer", -- }\n'
            f'{extra}\t}},\n}}\n')


def mod(shown="+(10-20) to Strength", pre="", name="Strength1"):
    return (f'return {{\n\t["{name}"] = {{\n\t\ttype = "Prefix",\n{pre}\t\t"{shown}",\n'
            '\t\tstatOrder = { 1 },\n\t},\n}\n')


def run(links=None, strength=None, g=None, m=None):
    return compare_samples([LINK] if links is None else links,
                           [ROW] if strength is None else strength,
                           g or gems(), m or mod())


def test_match_with_braces_in_string_and_comment():
    r = run()
    assert (r["gem"]["line"], r["gem"]["end_line"]) == (2, 7)
    assert r["gem"]["lines"] == {"gameId": 4, "variantId": 5, "grantedEffectId": 6}
    assert r["gem"]["values"]["gameId"] == GEM_ID
    assert all(r["gem"]["matches"].values())
    assert (r["mod"]["line"], r["mod"]["end_line"]) == (2, 6)
    assert r["mod"]["display"] == "+(10-20) to Strength"
    assert r["mod"]["display_range"] == (10.0, 20.0)
    assert all(type(v) is float for v in r["mod"]["display_range"])
    assert all(r["mod"]["matches"].values())


@pytest.mark.parametrize("shown", ["(1.5-2.5) to Strength", "+(1.5-2.5) to Strength"])
def test_affix_optional_and_literal_display(shown):
    r = run(strength=[{**ROW, "lo": 1.5, "hi": 2.5}], m=mod(shown))
    assert r["mod"]["display"] == shown
    assert r["mod"]["display_range"] == (1.5, 2.5)
    assert all(r["mod"]["matches"].values())


def test_gem_mismatch():
    m = run(links=[{**LINK, "variant_id": "X", "effect_id": "Y", "support": True}])
    assert m["gem"]["matches"] == {"gameId": True, "variantId": False,
                                   "grantedEffectId": False, "active_attack": False}


def test_mod_mismatch():
    m = run(strength=[{**ROW, "stat_id": "other", "lo": 11, "hi": 21}])
    assert m["mod"]["matches"] == {"stat_is_additional_strength": False,
                                   "slot1": True, "lo": False, "hi": False}


NESTED_DUP = '\t\tinner = {\n\t\t\tvariantId = "n",\n\t\t},\n'
NO_DISPLAY = 'return {\n\t["Strength1"] = {\n\t\ttype = "Prefix",\n\t},\n}\n'


@pytest.mark.parametrize("kw,msg", [
    ({"links": {}}, "must be lists"),
    ({"strength": [1]}, "dict rows"),
    ({"links": []}, "found 0"),
    ({"links": [LINK, LINK]}, "found 2"),
    ({"strength": [ROW, ROW]}, "one Strength1"),
    ({"links": [{**LINK, "support": "no"}]}, "support malformed"),
    ({"links": [{**LINK, "variant_id": ""}]}, "variant_id malformed"),
    ({"strength": [{**ROW, "slot": 2}]}, "slot 1"),
    ({"strength": [{**ROW, "lo": True}]}, "lo/hi malformed"),
    ({"strength": [{**ROW, "hi": "20"}]}, "lo/hi malformed"),
    ({"g": "  "}, "empty or non-string"),
    ({"m": "  "}, "empty or non-string"),
    ({"g": gems() + gems()}, "found 2"),
    ({"g": gems('\t\tgameId = "dup",\n')}, "gameId found 2"),
    ({"g": gems(NESTED_DUP)}, "variantId found 2"),
    ({"g": gems().replace("\t},\n}\n", "")}, "unterminated"),
    ({"m": mod() + mod()}, "found 2"),
    ({"m": mod(name="Strength2")}, "found 0"),
    ({"m": mod("+(10-20) to Dexterity")}, "malformed display"),
    ({"m": mod("+10 to Strength")}, "malformed display"),
    ({"m": mod(pre='\t\tt = { n = "x" },\n')}, "top level"),
    ({"m": mod(pre='\t\tt = { "x" },\n')}, "top level"),
    ({"m": NO_DISPLAY}, "no display string"),
])
def test_rejects(kw, msg):
    with pytest.raises(ValueError, match=msg):
        run(**kw)
