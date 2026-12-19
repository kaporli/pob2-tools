"""Templates derived from PoB's parse of the tree (#246): synthetic nodes, no excerpt, no committed table."""
import json
import sys
from pathlib import Path

import pytest

from pob2opt.catalog import class_base
from pob2opt.catalog import derived_stats as D
from pob2opt.catalog import passives
from pob2opt.catalog.passives import comparable, node_modifiers, project_passives
from pob2opt.combat import defences as defence_module
from pob2opt.domain.identity import content_hash

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_passives  # noqa: E402
import derive_stats  # noqa: E402

BITS = {"ModFlag": {"Attack": 1, "Spell": 2, "Hit": 4, "Melee": 256, "Weapon2H": 1 << 35, "Trap": 1 << 31},
        "KeywordFlag": {"Attack": 65536, "Totem": 16384, "Hit": 262144}}


def mod(name="Damage", value=10, type="INC", flags=0, kw=0, tags=()):
    return {"name": name, "type": type, "value": value, "flags": flags, "keywordFlags": kw, "tags": list(tags)}


def line(*mods, sd="line", **extra):
    return {"sd": sd, "mods": list(mods), **extra}


def tree(*nodes):
    """(client index, PoB lines) from (graph, stats, lines[, kind]) tuples."""
    ids = sorted({s for _, stats, *_ in nodes for s, _ in stats})
    rows = []
    for graph, stats, *_ in nodes:
        row = {"Id": f"n{graph}", "Name": f"Node {graph}", "PassiveSkillGraphId": graph,
               "Stats": [ids.index(s) for s, _ in stats]}
        row.update({f"Stat{k}Value": v for k, (_, v) in enumerate(stats, 1)})
        rows.append(row)
    index = project_passives({"Stats": [{"Id": s} for s in ids], "PassiveSkills": rows})
    pob = {"pob_version": "t", "tree_version": "t", "nodes": [
        {"id": g, "name": f"Node {g}", "lines": lines, "kind": rest[0] if rest else "small"}
        for g, _, lines, *rest in nodes]}
    return index, pob


def derive(*nodes):
    index, pob = tree(*nodes)
    return D.derive(index, pob, BITS)


def test_flag_names_and_requirements():
    assert D.flag_names(1 | 4 | 1 << 31, BITS["ModFlag"]) == ["Attack", "Hit", "Trap"]
    assert D.flag_names(1 << 40, BITS["ModFlag"]) == ["bit40"]
    assert D.requirement("type=Condition,var=LowLife") == "condition:LowLife"
    assert D.requirement("neg=true,type=Condition,var=LowLife") == "!condition:LowLife"
    assert D.requirement("actor=enemy,type=ActorCondition,var=Shocked") == "enemy:Shocked"
    assert D.requirement("type=Multiplier,var=Rage") == "multiplier:Rage"
    assert D.requirement("div=4,type=Multiplier,var=Rage") == "tag:div=4,type=Multiplier,var=Rage"
    assert D.requirement("type=Global") is None


def test_mod_template_value_relations():
    t, why = D.mod_template(mod(value=-5), 5, BITS)
    assert (t["value"], why) == ("negated", None)
    assert D.mod_template(mod(value="12"), 12, BITS)[0]["value"] == "client"
    assert D.mod_template(mod(type="FLAG", value=True), 1, BITS)[0]["value"] == "flag"
    assert D.mod_template(mod(type="FLAG", value=True), 5, BITS)[1] == D.BAD_VALUE
    assert D.mod_template(mod(value=7), 5, BITS)[1] == D.BAD_VALUE
    assert D.mod_template(mod(type="LIST", value="tbl"), 5, BITS)[1] == D.BAD_TYPE
    assert D.mod_template(mod(value="tbl"), 5, BITS)[1] == D.BAD_VALUE
    # {type = "Global"} is not a condition and is not kept.
    assert D.mod_template(mod(tags=["type=Global"]), 10, BITS)[0]["tags"] == []


def test_agreeing_occurrences_give_a_template():
    out = derive((1, [("a_stat", 10)], [line(mod())]), (2, [("a_stat", 4)], [line(mod(value=4))]))
    assert out["refused"] == {} and out["occurrences"] == {"a_stat": 2}
    assert out["templates"]["a_stat"] == [{"name": "Damage", "type": "INC", "value": "client", "flags": [],
                                           "keywords": [], "tags": []}]


def test_conflicting_occurrences_are_refused_with_evidence():
    out = derive((1, [("a_stat", 10)], [line(mod())]), (2, [("a_stat", 10)], [line(mod("Life"))]))
    assert "a_stat" not in out["templates"]
    r = out["refused"]["a_stat"]
    assert r["reason"] == D.CONFLICT and sorted(e["nodes"][0] for e in r["evidence"]) == [1, 2]


def test_unparsed_line_and_unmodeled_value_are_refused():
    out = derive((1, [("a_stat", 10)], [line()]), (2, [("b_stat", 10)], [line(mod(value=3))]),
                 (3, [("c_stat", 10)], [line(mod(), extra="rest")]))
    assert out["refused"]["a_stat"]["reason"] == D.NO_MOD
    assert out["refused"]["b_stat"]["reason"] == D.BAD_VALUE
    assert out["refused"]["c_stat"]["reason"] == D.NO_MOD


def test_value_no_line_carries_contradicts_a_template():
    out = derive((1, [("a_stat", 10)], [line(mod())]),
                 (2, [("a_stat", 10), ("b_stat", 5)], [line(mod(value=1)), line(mod("Life", 5))]))
    assert out["refused"]["a_stat"]["reason"] == D.CONFLICT
    assert "a_stat" not in out["templates"]


def test_stat_order_may_differ_from_line_order():
    node = (1, [("a_stat", 10), ("b_stat", 20)], [line(mod("Life", 20)), line(mod("Mana", 10))])
    out = derive(node)
    assert out["templates"]["a_stat"][0]["name"] == "Mana" and out["templates"]["b_stat"][0]["name"] == "Life"


def test_equal_values_are_paired_by_what_other_nodes_agree_on():
    clear = [(1, [("acc_stat", 8)], [line(mod("Accuracy", 8))]), (2, [("dmg_stat", 5)], [line(mod("Damage", 5))])]
    twin = (3, [("acc_stat", 8), ("dmg_stat", 8)], [line(mod("Damage", 8)), line(mod("Accuracy", 8))])
    out = derive(*clear, twin)
    assert out["ambiguous"] == [] and out["refused"] == {}
    assert out["templates"]["acc_stat"][0]["name"] == "Accuracy"
    # With nothing to go on the twin cannot be paired and adds no evidence.
    alone = derive(twin)
    assert alone["ambiguous"] == [3] and alone["templates"] == {}


def test_nodes_that_do_not_correspond_line_by_line_are_skipped():
    out = derive((1, [("a_stat", 10)], [line(mod()), line(mod("Life"))]),
                 (2, [("a_stat", 10)], [line(mod(), combined=True), line(combined=True)]),
                 (3, [("display_x", 1), ("a_stat", 10)], [line(mod())]))
    assert out["templates"]["a_stat"][0]["name"] == "Damage" and out["occurrences"] == {"a_stat": 1}


def test_zero_value_stats_do_not_take_a_line():
    out = derive((1, [("a_stat", 10), ("z_stat", 0)], [line(mod())]))
    assert list(out["templates"]) == ["a_stat"]


def test_rows_split_flags_tags_and_requirements():
    index, pob = tree((1, [("s_stat", 10)], [line(mod("Damage", 10, flags=1 | 4 | 1 << 35, kw=65536 | 16384,
                                                      tags=["type=Condition,var=LowLife"]), mod("Life", -10))]))
    t = D.derive(index, pob, BITS)["templates"]["s_stat"]
    first, second = D.rows("s_stat", t, 10, "passive:1")
    assert (first["tags_required"], first["keywords_required"], first["weapon_class"]) == (
        ("Attack", "Hit"), ("Attack",), ("Weapon2H",))
    assert first["requires"] == ("condition:LowLife", "keyword:Totem")
    assert (second["name"], second["value"], second["requires"]) == ("Life", -10, ())
    assert comparable(second)["requires"] is None and comparable(first)["requires"] == first["requires"]


def test_pob_row_matches_a_derived_row():
    m = mod("Life", 12, tags=["type=Condition,var=LowLife"])
    row = D.pob_row(m, BITS)
    t = D.mod_template(m, 12, BITS)[0]
    assert comparable(row) == comparable(D.rows("x", [t], 12, "x")[0])
    assert D.pob_row(mod("Life", "3"), BITS)["value"] == 3
    assert D.pob_row(mod(type="FLAG", value=True), BITS)["value"] == 1
    for bad in (mod(type="LIST", value="tbl"), mod(value="tbl")):
        with pytest.raises(ValueError):
            D.pob_row(bad, BITS)


def keystone(lines, stats=(("keystone_x", 1),)):
    return (9, list(stats), lines, "keystone")


def test_keystone_needs_plain_rows_the_engine_reads():
    ok = derive(keystone([line(mod("Damage", 25, type="MORE")), line(mod("CritChance", 3, type="BASE"))]))
    assert [(t["name"], t["value"], t["amount"]) for t in ok["templates"]["keystone_x"]] == [
        ("Damage", "fixed", 25), ("CritChance", "fixed", 3)]
    flag = derive(keystone([line(mod("NeverCrit", True, type="FLAG"))]))
    assert flag["templates"]["keystone_x"][0]["value"] == "flag"
    rows = D.rows("keystone_x", ok["templates"]["keystone_x"], 1, "passive:9")
    assert [(r["name"], r["kind"], r["value"]) for r in rows] == [("Damage", "MORE", 25), ("CritChance", "BASE", 3)]


@pytest.mark.parametrize("lines,why", [
    ([line(mod("Charm", 1, type="BASE"))], "no engine slot for Charm BASE"),
    ([line(mod("Damage", 25, type="MORE", tags=["type=Condition,var=X"]))], "with tags or flags"),
    ([line(mod("Life", 1, type="OVERRIDE"))], "no engine slot for Life OVERRIDE"),
    ([line(mod("Damage", 25, type="MORE")), line()], "parses 1 of 2 lines"),
    ([line(mod("Damage", 25, type="MORE")), line(combined=True)], "merges sd lines"),
    ([line(mod("Damage", 25, type="MORE"), mod("X", "tbl", type="LIST"))], "X LIST"),
])
def test_keystone_refusals_name_the_mods(lines, why):
    out = derive(keystone(lines))
    r = out["refused"]["keystone_x"]
    assert r["reason"] == D.KEYSTONE and why in r["evidence"]["why"]
    assert r["evidence"]["name"] == "Node 9"


def test_keystone_with_several_stats_is_refused():
    out = derive(keystone([line(mod("Damage", 25, type="MORE"))], stats=(("keystone_x", 1), ("other", 2))))
    assert out["refused"]["keystone_x"]["evidence"]["why"] == "2 client stats"


# Table in use: node_modifiers, classify and the defences read `derived_stats.table()`.
def use_table(monkeypatch, *nodes):
    index, pob = tree(*nodes)
    result = D.derive(index, pob, BITS)
    monkeypatch.setattr(D, "_TABLE", D.load(D.build_table(result, {})))
    return index


NODES = ((1, [("syn_cond_stat", 7)], [line(mod("Life", 7, tags=["type=Condition,var=LowLife"]))]),
         (2, [("syn_cond_stat", 9)], [line(mod("Life", 9, tags=["type=Condition,var=LowLife"]))]),
         (3, [("syn_plain_stat", 5)], [line(mod("Armour", -5))]),
         (4, [("syn_conflict", 5)], [line(mod("Armour", 5))]), (5, [("syn_conflict", 5)], [line(mod("Life", 5))]),
         (6, [("damage_+%", 5)], [line(mod("Damage", 5, type="MORE"))]),
         (8, [("keystone_syn", 1)], [line(mod("Charm", 1, type="BASE"))], "keystone"))


def test_node_modifiers_reads_the_table_in_scope_all_only(monkeypatch):
    index = use_table(monkeypatch, *NODES)
    out = node_modifiers(index, [1, 3])
    assert [(r["stat"], r["name"], r["value"], r["requires"]) for r in out["rows"]] == [
        ("syn_cond_stat", "Life", 7, ("condition:LowLife",)), ("syn_plain_stat", "Armour", -5, ())]
    assert out["refusals"] == []
    hit = node_modifiers(index, [1, 3], scope="hit")
    assert hit["rows"] == [] and [r["reason"] for r in hit["refusals"]] == ["unmodeled stat"] * 2
    assert passives.requires("syn_cond_stat") == ("condition:LowLife",) and passives.requires("syn_plain_stat") == ()
    assert passives.classify("syn_plain_stat") != "" and passives.classify("syn_plain_stat", node=True) == ""
    assert passives.classify("syn_plain_stat", "hit", node=True) != ""


def test_hand_written_templates_stay_authoritative(monkeypatch):
    index = use_table(monkeypatch, *NODES)
    [row] = node_modifiers(index, [6])["rows"]
    assert (row["name"], row["kind"], "requires" in row) == ("Damage", "INC", False)


def test_refusals_carry_the_derivation_reason(monkeypatch):
    index = use_table(monkeypatch, *NODES)
    out = node_modifiers(index, [4, 8])["refusals"]
    assert [(r["stat"], r["reason"]) for r in out] == [("syn_conflict", D.CONFLICT), ("keystone_syn", D.KEYSTONE)]
    assert out[1]["detail"] == "Node 8: no engine slot for Charm BASE; PoB mods: Charm"
    assert "detail" not in out[0]
    # A stat the table never saw keeps the pattern reason, and a pattern reason survives a derived "no mod".
    assert passives.classify("some_new_stat", node=True) == "unmodeled stat"
    assert passives.classify("damage_+%_while_x", node=True) == "condition or enemy state"


def test_table_does_not_reach_the_hit_model(monkeypatch):
    from pob2opt.combat import modifiers
    index = use_table(monkeypatch, *NODES)
    got = modifiers.collect(index, {}, [], (1, 3), ())
    assert got.rows == [] and {r[1] for r in got.refused} == {"syn_cond_stat", "syn_plain_stat"}


def run_defences(index, nodes):
    row = {"id": "Metadata/Witch", "name": "Witch", "integer_id": 1, "base_life": 16, "base_mana": 30, "strength": 7,
           "dexterity": 7, "intelligence": 15, "unarmed_min": 2, "unarmed_max": 5, "unarmed_speed": 606}
    snap = {"schema": class_base.SCHEMA, "sources": {}, "constants": {k: v for k, (v, _) in class_base.CONSTANTS.items()},
            "quest": dict(class_base.QUEST), "classes": [row]}
    return defence_module.defences(class_base.load(snap, content_hash(snap)), "Witch", 50, tuple(nodes), (), index, {})


def test_defences_do_not_sum_conditional_or_unsupported_rows(monkeypatch):
    index = use_table(monkeypatch, *NODES, (7, [("syn_more_life", 20)], [line(mod("Life", 20, type="MORE"))]))
    base = run_defences(index, ())
    got = run_defences(index, (1, 3, 7))
    assert got["Life"] == base["Life"]
    assert ("passive:1", "Life", "conditional row") in got["ignored"]
    assert ("passive:7", "syn_more_life", "Life MORE not summed") in got["refused"]
    assert ("passive:3", "Armour", "INC", -5) in got["applied"]


def test_table_schema_and_reasons_are_checked():
    good = {"schema": D.SCHEMA, "templates": {}, "refused": {}}
    assert D.load(good) is good
    for bad in ({**good, "schema": "x"}, {**good, "refused": {"s": {"reason": "made up"}}},
                {**good, "templates": {"s": [{"name": "A", "type": "NOPE", "value": "client"}]}},
                {**good, "templates": {"s": [{"name": "A", "type": "INC", "value": "other"}]}}):
        with pytest.raises(ValueError):
            D.load(bad)


def test_committed_table_agrees_with_the_hand_written_stats():
    t = D.table()
    assert t["source"]["pob"] and t["templates"] and t["refused"]
    allowed = {"All", "StrDex", "StrInt", "DexInt", "WarcrySpeed", "TotemPlacementSpeed"}  # EXTRA_OK in check_passives
    for stat, ts in t["templates"].items():
        if stat in passives.all_templates():
            mine = {json.dumps(comparable(r), default=str) for r in passives.make_rows(stat, 7, "x")}
            derived = {json.dumps(comparable(r), default=str) for r in D.rows(stat, ts, 7, "x")
                       if r["name"] not in allowed}
            assert mine == derived, stat
    assert all(r["reason"] in D.REASONS for r in t["refused"].values())


def test_derive_script_builds_a_table_from_inputs():
    index, pob = tree(*NODES[:3])
    table, result = derive_stats.table_from(index, pob, BITS)
    assert set(table["templates"]) == {"syn_cond_stat", "syn_plain_stat"} and table["source"]["pob"] == "t"
    assert result["ambiguous"] == []


def test_coverage_tables_by_ascendancy_and_kind(monkeypatch):
    index = use_table(monkeypatch, *NODES)
    lines = {"nodes": [{"id": 1, "kind": "small", "asc": "Titan"}, {"id": 3, "kind": "notable", "asc": "Titan"},
                       {"id": 4, "kind": "small"}, {"id": 8, "kind": "keystone"}]}
    tables = check_passives.tables_by_group(index, lines)
    cells = {k: {m: dict(c) for m, c in v.items()} for k, v in tables.items()}
    assert cells[("Titan", "small")]["hit"] == {"none modeled": 1}
    assert cells[("Titan", "small")]["all+derived"] == {"all modeled": 1}
    assert cells[("(no ascendancy)", "small")]["all+derived"] == {"none modeled": 1}
    assert cells[("(any)", "any kind")]["all+derived"] == {"all modeled": 2, "none modeled": 2}
    assert check_passives.kind_of({}, {"kind": "ascstart"}) == "start"
    assert check_passives.kind_of({"keystone": True}, None) == "keystone"


def test_ascendancy_scenarios_are_checked_row_by_row(monkeypatch, tmp_path):
    index = use_table(monkeypatch, *NODES)
    cond = mod("Life", 7, tags=["type=Condition,var=LowLife"])
    good = {"scenarios": [{"ascendancy": "A", "nodes": [
        {"id": 1, "name": "n1", "in_calc": True, "mods": [cond]},
        {"id": 3, "name": "n3", "in_calc": False, "mods": []}]}, {"ascendancy": "B", "nodes": []}],
        "wrong_ascendancy": [{"selected": "B", "nodes": [{"id": 3, "name": "n3", "in_calc": False}]}]}
    path = tmp_path / "asc.json"
    path.write_text(json.dumps(good))
    counts, problems = check_passives.asc_scenarios(path, index, BITS)
    assert problems == [] and counts["rows found in PoB's mod list"] == 1
    assert counts["not in PoB's calculation (selection-gated)"] == 1 and counts["scenarios"] == 1
    good["scenarios"][0]["nodes"][0]["mods"] = [mod("Life", 8, tags=["type=Condition,var=LowLife"])]
    good["wrong_ascendancy"][0]["nodes"][0]["in_calc"] = True
    path.write_text(json.dumps(good))
    _, problems = check_passives.asc_scenarios(path, index, BITS)
    assert [p[3] for p in problems] == ["in PoB's calculation under another ascendancy", "syn_cond_stat Life absent"]


def test_compare_accepts_derived_rows_and_reports_drift(monkeypatch):
    index = use_table(monkeypatch, *NODES)
    pob = {"nodes": [{"id": 1, "name": "Node 1", "mods": [mod("Life", 7, tags=["type=Condition,var=LowLife"])]},
                     {"id": 2, "name": "Node 2", "mods": [mod("Life", 8, tags=["type=Condition,var=LowLife"])]}]}
    flags = BITS
    result, problems, _, verified, _ = check_passives.compare(index, pob, flags)
    assert result["comparable nodes"] == 1 and result["mismatch: drift: value differs"] == 1
    assert result["compared derived, requires rows"] == 1 and ("syn_cond_stat", "Life") in verified
