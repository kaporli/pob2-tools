import copy
import pytest

from pob2opt.catalog.skill_costs import project_costs


def make():
    tables = {
        "GrantedEffects": [
            {"Id": "fire", "CostTypes": [0, 1]},
            {"Id": "ice", "CostTypes": [0]},
            {"Id": "free", "CostTypes": []},
            {"Id": "orphan", "CostTypes": [1]},
        ],
        "CostTypes": [
            {"Id": "Mana", "Divisor": 100},
            {"Id": "Life", "Divisor": 1000},
        ],
        "GrantedEffectsPerLevel": [
            {"GrantedEffect": 1, "Level": 1, "CostAmounts": [7]},
            {"GrantedEffect": 0, "Level": 2, "CostAmounts": [10, 20]},
            {"GrantedEffect": 0, "Level": 1, "CostAmounts": [5, 0]},
            {"GrantedEffect": 2, "Level": 1, "CostAmounts": []},
        ],
    }
    links = [
        {"effect_row": 1, "effect_id": "ice"},
        {"effect_row": 0, "effect_id": "fire"},
        {"effect_row": 2, "effect_id": "free"},
        {"effect_row": 0, "effect_id": "fire"},
    ]
    return tables, links


def comp(i, tid, amount, div):
    return {"type_row": i, "type_id": tid, "amount": amount, "divisor": div}


def test_projection_sorted_deduped_with_original_order():
    t, l = make()
    before = copy.deepcopy((t, l))
    out = project_costs(t, iter(l))
    mana, life = ("Mana", 100), ("Life", 1000)
    assert out == [
        {"effect_id": "fire", "effect_row": 0, "level": 1, "level_row": 2,
         "components": [comp(0, *mana[:1], 5, 100), comp(1, *life[:1], 0, 1000)]},
        {"effect_id": "fire", "effect_row": 0, "level": 2, "level_row": 1,
         "components": [comp(0, "Mana", 10, 100), comp(1, "Life", 20, 1000)]},
        {"effect_id": "free", "effect_row": 2, "level": 1, "level_row": 3,
         "components": []},
        {"effect_id": "ice", "effect_row": 1, "level": 1, "level_row": 0,
         "components": [comp(0, "Mana", 7, 100)]},
    ]
    assert all(type(r) is dict and type(r["components"]) is list for r in out)
    assert (t, l) == before


def test_unlinked_effect_without_levels_is_ignored():
    t, l = make()
    assert all(r["effect_id"] != "orphan" for r in project_costs(t, l))


def test_no_links_gives_empty_list():
    assert project_costs(make()[0], []) == []


L = "GrantedEffectsPerLevel"
BAD = {
    "type_id_duplicate": lambda t, l: t["CostTypes"][1].update(Id="Mana"),
    "type_id_empty": lambda t, l: t["CostTypes"][0].update(Id=""),
    "effect_id_empty": lambda t, l: t["GrantedEffects"][0].update(Id=""),
    "id_mismatch": lambda t, l: l[0].update(effect_id="fire"),
    "one_id_two_rows": lambda t, l: (t["GrantedEffects"][1].update(Id="fire"),
                                     l[0].update(effect_id="fire")),
    "dup_id_rows_linked": lambda t, l: t["GrantedEffects"][1].update(Id="fire"),
    "linked_without_levels": lambda t, l: l.append({"effect_row": 3, "effect_id": "orphan"}),
    "duplicate_level": lambda t, l: t[L].append(
        {"GrantedEffect": 0, "Level": 1, "CostAmounts": [1, 1]}),
    "length_short": lambda t, l: t[L][2].update(CostAmounts=[1]),
    "length_long": lambda t, l: t[L][0].update(CostAmounts=[1, 2]),
    "link_row_negative": lambda t, l: l[0].update(effect_row=-1),
    "link_row_bool": lambda t, l: l[0].update(effect_row=True),
    "link_row_range": lambda t, l: l[0].update(effect_row=99),
    "link_row_float": lambda t, l: l[0].update(effect_row=1.0),
    "link_row_str": lambda t, l: l[0].update(effect_row="1"),
    "link_id_not_str": lambda t, l: l[0].update(effect_id=3),
    "link_missing_key": lambda t, l: l[0].pop("effect_id"),
    "link_not_dict": lambda t, l: l.append(5),
    "level_effect_negative": lambda t, l: t[L][0].update(GrantedEffect=-1),
    "level_effect_bool": lambda t, l: t[L][0].update(GrantedEffect=True),
    "level_effect_range": lambda t, l: t[L][0].update(GrantedEffect=9),
    "level_effect_float": lambda t, l: t[L][0].update(GrantedEffect=1.5),
    "level_zero": lambda t, l: t[L][0].update(Level=0),
    "level_bool": lambda t, l: t[L][0].update(Level=True),
    "level_str": lambda t, l: t[L][0].update(Level="1"),
    "amount_negative": lambda t, l: t[L][0].update(CostAmounts=[-1]),
    "amount_bool": lambda t, l: t[L][0].update(CostAmounts=[True]),
    "amount_float": lambda t, l: t[L][0].update(CostAmounts=[1.5]),
    "amounts_not_list": lambda t, l: t[L][0].update(CostAmounts=7),
    "level_missing_key": lambda t, l: t[L][0].pop("Level"),
    "level_not_dict": lambda t, l: t[L].append([]),
    "type_index_negative": lambda t, l: t["GrantedEffects"][1].update(CostTypes=[-1]),
    "type_index_bool": lambda t, l: t["GrantedEffects"][1].update(CostTypes=[True]),
    "type_index_range": lambda t, l: t["GrantedEffects"][1].update(CostTypes=[5]),
    "type_index_str": lambda t, l: t["GrantedEffects"][1].update(CostTypes=["0"]),
    "types_not_list": lambda t, l: t["GrantedEffects"][1].update(CostTypes=0),
    "divisor_zero": lambda t, l: t["CostTypes"][0].update(Divisor=0),
    "divisor_negative": lambda t, l: t["CostTypes"][0].update(Divisor=-1),
    "divisor_bool": lambda t, l: t["CostTypes"][0].update(Divisor=True),
    "divisor_float": lambda t, l: t["CostTypes"][0].update(Divisor=1.5),
    "type_id_missing": lambda t, l: t["CostTypes"][0].pop("Id"),
    "effect_id_missing": lambda t, l: t["GrantedEffects"][0].pop("Id"),
    "table_missing": lambda t, l: t.pop("CostTypes"),
    "table_not_list": lambda t, l: t.update(CostTypes={}),
    "row_not_dict": lambda t, l: t["CostTypes"].append(None),
}


@pytest.mark.parametrize("mutate", BAD.values(), ids=BAD.keys())
def test_malformed_input_raises_value_error(mutate):
    t, l = make()
    mutate(t, l)
    with pytest.raises(ValueError):
        project_costs(t, l)


@pytest.mark.parametrize("tables", [None, [], "x"])
def test_tables_not_dict(tables):
    with pytest.raises(ValueError):
        project_costs(tables, [])


@pytest.mark.parametrize("links", [None, 5])
def test_links_not_iterable(links):
    with pytest.raises(ValueError):
        project_costs(make()[0], links)


def test_capture_binds_provenance_without_claiming_parity(monkeypatch):
    from pob2opt.catalog.skill_costs import capture
    from pob2opt.chayula import client, p12_lineage
    from pob2opt.domain.identity import content_hash

    tables, links = make()
    raw = {"tables": tables, "files": {"a": "x"}, "bundles": {"b": "y"}}

    def read(install, tools, *, mechanics):
        assert mechanics
        return "123", {"tool": "1"}, "digest", raw

    monkeypatch.setattr(client, "read_tables", read)
    monkeypatch.setattr(p12_lineage, "gem_links", lambda tables: links)
    result = capture(None, None)
    assert result["levels_sha256"] == content_hash(project_costs(tables, links))
    assert result["sources"]["files"] == {"a": "x"}
    assert result["patch_verified"] is False
    links.clear()
    with pytest.raises(ValueError, match="empty"):
        capture(None, None)
