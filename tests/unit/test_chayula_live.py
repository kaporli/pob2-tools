from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from pob2opt.chayula.live_groups import groups, variant
from pob2opt.chayula.live_pool import owned_pool
from pob2opt.chayula.live_refs import coverage

ITEMS = """<Item id="1">Rarity: RARE
Doom Bane
Staff</Item>
<Item id="2">Rarity: UNIQUE
Some Jewel
Emerald</Item>
<Item id="3">Rarity: MAGIC
Sturdy Iron Ring of Fire</Item>"""


def _gem(gid="G_Spark", sid="spark", name="Spark"):
    return f'<Gem nameSpec="{name}" gemId="{gid}" skillId="{sid}"/>'


GROUPS = (
    f'<Skill source="Item:1:Staff">{_gem()}</Skill>'
    f"<Skill>{_gem()}</Skill>"
    f'<Skill source="Tree:2">{_gem("G_X", "nope", "Other")}</Skill>'
    f"<Skill>{_gem()}</Skill>"
)


def build(item_sets=None, active_item="1", skill_sets=None, active_skill="1", spec="1",
          nodes="1,2", sockets='<Sockets><Socket nodeId="2" itemId="2"/></Sockets>'):
    item_sets = item_sets or ('<ItemSet id="1"><Slot name="Weapon 1" itemId="1"/>'
                              '<Slot name="Ring 1" itemId="3"/></ItemSet>')
    skill_sets = skill_sets or f'<SkillSet id="1">{GROUPS}</SkillSet>'
    return f"""<PathOfBuilding2><Build level="90" className="Witch"/>
<Tree activeSpec="{spec}"><Spec nodes="{nodes}">{sockets}</Spec></Tree>
<Items activeItemSet="{active_item}">{ITEMS}{item_sets}</Items>
<Skills activeSkillSet="{active_skill}">{skill_sets}</Skills></PathOfBuilding2>"""


def root(xml):
    return ET.fromstring(xml)


def errs(xml):
    return owned_pool(root(xml))["errors"]


def test_pool_ids_slots_grants_no_names():
    out = owned_pool(root(build()))
    assert out["errors"] == []
    assert [(p["id"], p["slot"], p["grants"]) for p in out["pool"]] == [
        ("1", "Weapon 1", [1]), ("2", "Jewel:2", []), ("3", "Ring 1", [])]
    assert all(set(p) == {"id", "slot", "grants"} for p in out["pool"])


def test_pool_follows_active_item_set_binding():
    sets = ('<ItemSet id="1"><Slot name="Weapon 1" itemId="1"/></ItemSet>'
            '<ItemSet id="2"><Slot name="Ring 1" itemId="3"/></ItemSet>')
    out = owned_pool(root(build(item_sets=sets, active_item="2", sockets="")))
    assert out["pool"] == []
    assert any("not equipped" in e for e in out["errors"])  # group 1 grant from item 1


def test_pool_multiple_sets_without_active_id_fails_closed():
    sets = '<ItemSet id="1"/><ItemSet id="2"/>'
    out = owned_pool(root(build(item_sets=sets, active_item="")))
    assert out["pool"] == [] and any("active id missing" in e for e in out["errors"])


@pytest.mark.parametrize("kw,msg", [
    (dict(nodes="1"), "unallocated"),
    (dict(spec="2"), "active spec"),
    (dict(item_sets='<ItemSet id="1"><Slot name="A" itemId="1"/><Slot name="B" itemId="1"/></ItemSet>'),
     "used more than once"),
    (dict(item_sets='<ItemSet id="1"><Slot name="A" itemId="9"/></ItemSet>'), "missing parent"),
])
def test_pool_negative_cases(kw, msg):
    out = owned_pool(root(build(**kw)))
    assert out["pool"] == [] and any(msg in e for e in out["errors"])


def test_pool_unknown_source_kind_and_unallocated_tree_grant():
    sk = '<SkillSet id="1"><Skill source="Gem:1"/><Skill source="Tree:9"/></SkillSet>'
    e = errs(build(skill_sets=sk))
    assert "group 1: unknown source kind" in e and "group 2: node 9 unallocated" in e


def test_groups_duplicate_names_and_sources():
    g = groups(build())
    assert [x["index"] for x in g] == [1, 2, 3, 4]
    assert [x["name"] for x in g] == ["Spark", "Spark", "Other", "Spark"]
    assert [x["source"] for x in g] == ["Item:1:Staff", "", "Tree:2", ""]
    assert all(x["enabled"] for x in g)


def test_groups_follow_active_skill_set():
    sk = (f'<SkillSet id="1">{GROUPS}</SkillSet>'
          f'<SkillSet id="2"><Skill>{_gem(name="Bolt")}</Skill></SkillSet>')
    assert [x["name"] for x in groups(build(skill_sets=sk, active_skill="2"))] == ["Bolt"]
    with pytest.raises(ValueError, match="not found"):
        groups(build(skill_sets=sk, active_skill="7"))


def test_variant_disables_only_named_group():
    out = variant(build(), {2: ("Spark", "")})
    assert [x["enabled"] for x in groups(ET.fromstring(out))] == [True, False, True, True]


@pytest.mark.parametrize("disabled,msg", [
    ({}, "no groups"),
    ({1: ("Spark", "Item:1:Staff")}, "grant"),
    ({3: ("Other", "Tree:2")}, "grant"),
    ({2: ("Bolt", "")}, "mismatch"),
    ({9: ("Spark", "")}, "out of range"),
    ({True: ("Spark", "")}, "must be int"),
    ({2: "Spark"}, "needs"),
    ({2: ("Spark", ""), 4: ("Spark", "")}, "repeats"),
])
def test_variant_rejects(disabled, msg):
    with pytest.raises(ValueError, match=msg):
        variant(build(), disabled)


def test_variant_rejects_already_disabled():
    xml = build().replace("<Skill>", '<Skill enabled="false">', 1)
    with pytest.raises(ValueError, match="already disabled"):
        variant(xml, {2: ("Spark", "")})
    with pytest.raises(ValueError, match="invalid enabled"):
        groups(build().replace("<Skill>", '<Skill enabled="maybe">', 1))


TABLES = {
    "PassiveSkills": [{"PassiveSkillGraphId": "1"}, {"PassiveSkillGraphId": "2"}],
    "BaseItemTypes": [{"Id": "M/Staff", "Name": "Staff"}, {"Id": "G_Spark", "Name": "Spark"},
                      {"Id": "M/Ring", "Name": "Iron Ring"}],
    "GrantedEffects": [{"Id": "spark"}],
}


def test_coverage_summary():
    cov = coverage(root(build(nodes="1,2,3")), TABLES)
    assert cov == {"nodes": {"total": 3, "matched": 2},
                   "gems": {"total": 4, "matched": 3},
                   "effects": {"total": 4, "matched": 3},
                   "bases": {"total": 3, "matched": 2}}  # jewel Emerald unknown; magic Iron Ring matched


def test_coverage_negative_cases():
    cov = coverage(root(build(spec="5")), TABLES)
    assert cov["nodes"] == {"total": 0, "matched": 0}
    sk = f'<SkillSet id="2">{GROUPS}</SkillSet>'
    cov = coverage(root(build(skill_sets=sk)), TABLES)  # active set 1 absent
    assert cov["gems"] == {"total": 0, "matched": 0}
    cov = coverage(root(build()), dict(TABLES, BaseItemTypes=[{"Id": "x", "Name": "Rin"}]))
    assert cov["bases"]["matched"] == 0

def test_coverage_magic_requires_word_boundary():
    xml = build().replace("Sturdy Iron Ring of Fire", "Sturdy IronRingX of Fire")
    assert coverage(root(xml), TABLES)["bases"]["matched"] == 1
