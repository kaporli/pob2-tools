"""Offline checks for the Dreamer's Wrath diagnostic."""
import pytest

from dreamers_wrath import HERALD, group_for, sensitivity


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
