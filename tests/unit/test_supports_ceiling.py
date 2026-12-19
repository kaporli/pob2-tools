"""The support ceiling classifier (scripts/supports_ceiling.py): refused stats mapped to mechanics, the rest unmapped."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import supports_ceiling as sc  # noqa: E402


@pytest.mark.parametrize("stat,want", [
    ("triggered_by_generic_ongoing_trigger", "trigger"),
    ("generic_ongoing_trigger_triggers_at_maximum_energy", "trigger"),
    ("number_of_totems_allowed_is_1", "totem"),
    ("skill_used_by_totem", "totem"),
    ("mine_laying_speed_+%", "mine or trap"),
    ("ground_effect_duration_+%", "duration only"),
    ("number_of_chains", "chain, fork or pierce"),
    ("projectiles_pierce_count", "chain, fork or pierce"),
    ("base_skill_area_of_effect_+%", None),  # area changes the hit: not a mechanic the model leaves out
    ("support_minions_ignite_for_%_max_life", None),
])
def test_stat_ids_map_to_one_mechanic_or_none(stat, want):
    assert sc.mechanic(stat) == want


def rec(constants=(), implicit=(), added=(), weapons=(), cost=((100, 100),)):
    return {"constants": [list(c) for c in constants], "implicit": list(implicit), "added": list(added),
            "weapons": list(weapons), "cost_reservation": [list(c) for c in cost],
            "levels": [{"level": 1, "float_stats": [], "additional_stats": []}]}


def test_a_support_with_only_mechanic_refusals_is_reachable_and_an_unmapped_stat_blocks_it():
    ok = sc.classify_support("SupportTotemX", {"rec": rec([("number_of_totems_allowed_is_1", 1)], ["skill_used_by_totem"]),
                                               "reasons": []}, None)
    assert {k for k, _ in ok[0].values()} == {"totem"} and ok[1] == []
    blocked = sc.classify_support("SupportAreaX", {"rec": rec([("base_skill_area_of_effect_+%", 20),
                                                              ("number_of_chains", 1)]), "reasons": []}, None)
    assert {s: k for s, (k, _) in blocked[0].items()} == {"base_skill_area_of_effect_+%": "unmapped",
                                                          "number_of_chains": "chain, fork or pierce"}


def test_structure_is_counted_apart_from_stats():
    _, structural = sc.classify_support("S", {"rec": rec(weapons=["w"], cost=((100, 100), (130, 100)),
                                                         added=["Totem", "Duration", "Spell"]), "reasons": []}, None)
    assert structural == ["added skill type Spell", "weapon restriction", "cost or reservation multiplier"]
