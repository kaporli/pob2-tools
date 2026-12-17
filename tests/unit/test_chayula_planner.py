from copy import deepcopy
from pathlib import Path

import pytest

from pob2opt.chayula import planner as p

XML = (Path(__file__).resolve().parents[2]/"benchmarks/chayula/planner.xml").read_text()


def test_independent_point_count_and_empty_slots():
    x = p.mapping(XML, points=35)
    assert len(x["tree"]["nodes"]) == 36 and 50459 in x["tree"]["nodes"]
    assert x["tree"]["points"] == 35
    assert len(x["tree"]["attributeOverride"]["str"]) == 31
    assert len(x["items"]["slots"]) == 22
    assert p.diff(x, x)["ok"]
    assert not p.diff(p.mapping(XML), p.mapping(XML))["ok"]
    assert not p.diff({}, {})["ok"]


@pytest.mark.parametrize("kind", ["node","level","support","slot","attribute","version","points"])
def test_block_loss(kind):
    x = p.mapping(XML, points=35)
    y = deepcopy(x)
    gem = y["skills"]["groups"][0]["gems"][0]
    if kind == "node":
        y["tree"]["nodes"].pop()
    if kind == "level":
        gem["level"] = "7"
    if kind == "support":
        y["skills"]["groups"][0]["gems"].append(dict(gem, support=True))
    if kind == "slot":
        del y["items"]["slots"]["Helmet"]
    if kind == "attribute":
        y["tree"]["attributeOverride"]["str"].pop()
    if kind == "version":
        y["tree"]["treeVersion"] = "1_0"
    if kind == "points":
        y["tree"]["points"] = 31
    result = p.diff(x,y)
    assert result["differences"] and not result["ok"]


def test_local_escaping():
    page = p.manual(XML.replace("Fixture", "&lt;script&gt;"), points=35)
    assert "<script>" not in page and "&lt;script&gt;" in page
    assert "Quarterstaff Strike" in page and "Weapon 1 Swap" in page


@pytest.mark.parametrize("value", [True, -1, "35", 35.0, 7])
def test_bad_points(value):
    with pytest.raises(ValueError):
        p.mapping(XML, points=value)


def test_socket_and_incomplete_invariants():
    x = p.mapping(XML, points=35)
    assert x["tree"]["jewelSockets"] == [54127]
    assert x["items"]["jewels"] == {"54127": ""}
    y = p.mapping(XML.replace("<SocketIdURL ", '<SocketIdURL itemId="1" '), points=35)
    assert not p.diff(x, y)["ok"]
    for field in ("duplicate", "attribute", "item", "tier"):
        bad = deepcopy(x)
        if field == "duplicate":
            bad["tree"]["nodes"].append(50459)
        if field == "attribute":
            del bad["tree"]["attributeOverride"]
        if field == "item":
            bad["items"]["slots"]["Helmet"] = None
        if field == "tier":
            bad["skills"]["groups"][0]["source"] = "Active"
        assert not p.diff(bad, bad)["ok"]


@pytest.mark.parametrize("old,new", [
    ('range="0.5"', 'range="0.9"'),
    ('masteryEffects=""', 'masteryEffects="1"'),
    ('ascendClassId="0"', 'ascendClassId="1"'),
    ('classId="2"', 'classId="3"'),
])
def test_roll_and_tree_identity(old, new):
    assert not p.diff(p.mapping(XML, points=35),
                      p.mapping(XML.replace(old,new), points=35))["ok"]


@pytest.mark.parametrize("left,right", [("1","0"),("99","1")])
def test_inconsistent_jewel_evidence(left, right):
    xml = XML.replace("<SocketIdURL ", f'<SocketIdURL itemId="{left}" ')
    xml = xml.replace("<Sockets />", f'<Sockets><Socket nodeId="54127" itemId="{right}"/></Sockets>')
    with pytest.raises(ValueError, match="conflicting socket"):
        p.mapping(xml)


@pytest.mark.parametrize("old,new", [
    ('mainSocketGroup="1"', 'mainSocketGroup="2"'),
    ('mainActiveSkill="1"', 'mainActiveSkill="2"'),
    ('mainActiveSkillCalcs="1"', 'mainActiveSkillCalcs="2"'),
    ('<Skill enabled="true"', '<Skill enabled="false"'),
])
def test_skill_selection(old, new):
    assert not p.diff(p.mapping(XML, points=35),
                      p.mapping(XML.replace(old,new), points=35))["ok"]


def test_inactive_socket_not_in_projection():
    other = '<ItemSet id="9"><SocketIdURL nodeId="999" /></ItemSet>'
    assert p.mapping(XML) == p.mapping(XML.replace("</Items>", other+"</Items>"))
