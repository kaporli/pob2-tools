import xml.etree.ElementTree as ET

import pytest

from pob2opt.chayula import live_groups as lg
from pob2opt.chayula import live_pool as lp
from pob2opt.chayula import live_sockets as ls


def skill(gems, source="", enabled=None):
    en = "" if enabled is None else f' enabled="{enabled}"'
    body = "".join(f'<Gem nameSpec="{g}"/>' for g in gems)
    return f'<Skill source="{source}"{en}>{body}</Skill>'


def skills_xml(sets, active=None):
    attr = f' activeSkillSet="{active}"' if active else ""
    inner = "".join(f'<SkillSet id="{i}">{"".join(s)}</SkillSet>' for i, s in sets)
    return f"<PathOfBuilding2><Build/><Skills{attr}>{inner}</Skills></PathOfBuilding2>"


def enabled_flags(xml):
    root = ET.fromstring(xml)
    return [s.get("enabled") for s in root.find("Skills/SkillSet").findall("Skill")]


def test_variant_disables_plain_group_only():
    xml = skills_xml([("1", [skill(["A", "B"]), skill(["C"])])])
    out = lg.variant(xml, {1: ("A", "")})
    assert enabled_flags(out) == ["false", None]


def test_variant_refuses_grant_and_mismatch():
    xml = skills_xml([("1", [skill(["A"], source="Item:5:Wand"), skill(["C"])])])
    with pytest.raises(ValueError, match="grant"):
        lg.variant(xml, {1: ("A", "Item:5:Wand")})
    with pytest.raises(ValueError, match="mismatch"):
        lg.variant(xml, {2: ("Z", "")})
    with pytest.raises(ValueError):
        lg.variant(xml, {})


def test_variant_refuses_already_disabled_and_bad_index():
    xml = skills_xml([("1", [skill(["A"], enabled="false")])])
    with pytest.raises(ValueError, match="already disabled"):
        lg.variant(xml, {1: ("A", "")})
    with pytest.raises(ValueError, match="out of range"):
        lg.variant(xml, {2: ("A", "")})


def test_duplicate_gem_names_addressed_by_index():
    xml = skills_xml([("1", [skill(["A", "B", "B"])])])
    out = lg.disable_gem(xml, 1, "A", 3, "B")
    gems = ET.fromstring(out).findall("Skills/SkillSet/Skill/Gem")
    assert [g.get("enabled") for g in gems] == [None, None, "false"]
    out = lg.disable_gem(xml, 1, "A", 2, "B")
    gems = ET.fromstring(out).findall("Skills/SkillSet/Skill/Gem")
    assert [g.get("enabled") for g in gems] == [None, "false", None]


@pytest.mark.parametrize("args", [(1, "A", 3, "A"), (1, "A", 1, "A"),
                                  (1, "X", 2, "B"), (2, "A", 2, "B"),
                                  (1, "A", 4, "B"), (True, "A", 2, "B")])
def test_disable_gem_rejects_mismatch(args):
    xml = skills_xml([("1", [skill(["A", "B", "B"])])])
    with pytest.raises(ValueError):
        lg.disable_gem(xml, *args)


def test_active_skill_set_selection_and_errors():
    sets = [("1", [skill(["A"])]), ("2", [skill(["B"]), skill(["C"])])]
    got = lg.groups(skills_xml(sets, active="2"))
    assert [g["name"] for g in got] == ["B", "C"]
    assert [g["index"] for g in got] == [1, 2]
    assert lg.groups(skills_xml(sets[:1]))[0]["name"] == "A"
    with pytest.raises(ValueError):
        lg.groups(skills_xml(sets))
    with pytest.raises(ValueError):
        lg.groups(skills_xml(sets, active="9"))
    with pytest.raises(ValueError):
        lg.groups(skills_xml([("1", []), ("1", [])], active="1"))


def test_groups_invalid_enabled_value():
    xml = skills_xml([("1", [skill(["A"], enabled="maybe")])])
    with pytest.raises(ValueError):
        lg.groups(xml)


def build(items, level="50"):
    body = "".join(f'<Item id="{i}">{t}</Item>' for i, t in items)
    return ET.fromstring(f'<PathOfBuilding2><Build level="{level}"/>'
                         f"<Items>{body}</Items></PathOfBuilding2>")


def test_sockets_counts_and_errors():
    root = build([
        ("1", "Sockets: S S\nRune: Iron\nRune: None\nLevelReq: 10"),
        ("2", "Sockets: S\nRune: A\nRune: B\nLevelReq: 10"),
        ("3", "Sockets: S S\nRune: A\nLevelReq: 60"),
    ])
    pool = [{"id": "1", "slot": "W"}, {"id": "2", "slot": "B"},
            {"id": "3", "slot": "H"}, {"id": "9", "slot": "X"}]
    out = ls.sockets(root, pool)
    assert out["sockets"] == 5 and out["filled"] == 3
    assert out["contents"]["1"]["runes"] == ["Iron", None]
    assert out["contents"]["2"]["runes"] == ["A"]
    assert set(out["errors"]) == {"rune_overflow:2", "rune_lines_missing:3",
                                  "level_req_above_build:3", "item_not_found:9"}


def test_sockets_missing_level_and_no_root():
    out = ls.sockets(build([("1", "Sockets: S\nRune: A")]), [{"id": "1", "slot": "W"}])
    assert out["unresolved"] == ["1"] and out["errors"] == []
    out = ls.sockets(build([("1", "Sockets: S\nRune: A\nLevelReq: 5")], level=""),
                     [{"id": "1", "slot": "W"}])
    assert out["unresolved"] == ["1"]
    assert ls.sockets(None, [])["errors"] == ["no_root"]


def pool_root(skill_source="Item:1:Wand", nodes="10,20"):
    return ET.fromstring(
        '<PathOfBuilding2><Items activeItemSet="1"><Item id="1">x</Item>'
        '<ItemSet id="1"><Slot name="Weapon 1" itemId="1"/></ItemSet></Items>'
        f'<Tree activeSpec="1"><Spec nodes="{nodes}"/></Tree>'
        '<Skills activeSkillSet="1"><SkillSet id="1">'
        f'<Skill source="{skill_source}"/><Skill/></SkillSet></Skills>'
        "</PathOfBuilding2>")


def test_owned_pool_records_grants_without_names():
    res = lp.owned_pool(pool_root())
    assert res["errors"] == []
    assert res["pool"] == [{"id": "1", "slot": "Weapon 1", "grants": [1]}]


@pytest.mark.parametrize("src,msg", [("Item:7:Bow", "missing parent"),
                                     ("Tree:99:N", "unallocated"),
                                     ("Foo:1:N", "unknown source kind"),
                                     ("Item:0:N", "missing source id")])
def test_owned_pool_bad_grant_sources_empty_pool(src, msg):
    res = lp.owned_pool(pool_root(src))
    assert res["pool"] == []
    assert any(msg in e for e in res["errors"])


def test_owned_pool_tree_grant_ok():
    res = lp.owned_pool(pool_root("Tree:10:Node"))
    assert res["errors"] == [] and res["pool"][0]["grants"] == []
