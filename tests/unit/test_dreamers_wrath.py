"""Offline checks for the Dreamer's Wrath diagnostic."""
import pytest

from dreamers_wrath import HERALD, group_for, sensitivity, with_skills, expand_panels


def group(enabled=True, linked=False):
    return {"enabled": enabled, "activeSkills": [{"id": HERALD}],
            "gems": ["herald", "support"] if linked else ["herald"]}


def test_select_supported_group_once():
    linked = group(linked=True)
    assert group_for([group(), linked, group(False, True)], HERALD) is linked


@pytest.mark.parametrize("groups", [[], [group(False)], [group(), group()],
                                    [group(linked=True), group(linked=True)]])
def test_refuse_ambiguous_or_missing_herald(groups):
    with pytest.raises(ValueError):
        group_for(groups, HERALD)


def test_subtracts_flat_damage_and_checks_second_dose():
    assert sensitivity(dict(native=27.75, low=206.75, high=385.75, restored=27.75)) == 1.79


@pytest.mark.parametrize("change", [dict(restored=1), dict(high=202), dict(low=0),
                                    dict(low=float("inf")), dict(high=float("nan"))])
def test_refuse_unusable_response(change):
    with pytest.raises(ValueError):
        sensitivity(dict(native=0, low=100, high=200, restored=0) | change)


def test_extra_chaos_rounding_preserves_slope():
    samples = dict(native=193.8145912, low=79208.5051096, high=158223.195628,
                   restored=193.8145912, step=10000)
    assert sensitivity(samples) == pytest.approx(7.901469)
    with pytest.raises(ValueError):
        sensitivity(samples | {"high": 159000})


def test_skill_profile_preserves_gear_tree_and_configuration():
    from xml.etree import ElementTree as ET

    xml = '<PoB><Skills id="old"/><Items/><Tree/><Config/></PoB>'
    assert with_skills(xml, None) == xml
    result = ET.fromstring(with_skills(xml, '<Skills id="new"/>'))
    assert sorted(n.tag for n in result) == ["Config", "Items", "Skills", "Tree"]
    assert result.find("Skills").get("id") == "new"
    with pytest.raises(ValueError):
        with_skills(xml, "<Items/>")


def test_optional_reservations_try_all_subsets_and_keep_other_links():
    xml = """<PoB><Skills activeSkillSet="1"><SkillSet id="1">
        <Skill><Gem nameSpec="Attrition"/></Skill>
        <Skill><Gem nameSpec="Withering Presence"/><Gem nameSpec="Clarity II"/></Skill>
    </SkillSet></Skills></PoB>"""
    variants = expand_panels(xml, {"source": None}, ["Attrition", "Clarity II"])
    assert len(variants) == 4
    both = variants["source without Attrition, Clarity II"]
    assert "Withering Presence" in both and "Attrition" not in both and "Clarity II" not in both
    with pytest.raises(ValueError):
        expand_panels(xml, {"source": None}, ["unknown"])
