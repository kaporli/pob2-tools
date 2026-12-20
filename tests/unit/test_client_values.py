"""Game values read from the client text and tables (#318): the pinned snapshot, the parsers, and what reads them."""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pob2-optimizer"))
from pob2opt.catalog import charge_sources as chs  # noqa: E402
from pob2opt.catalog import client_values as cv  # noqa: E402
from pob2opt.catalog import client_values_pinned as pinned  # noqa: E402
from pob2opt.catalog import engine_constants  # noqa: E402
from pob2opt.combat import round3  # noqa: E402
from pob2opt.combat import uptime as up  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import workloads as w  # noqa: E402

V = pinned.SNAPSHOT["values"]


def test_pinned_snapshot_loads_and_a_changed_one_is_refused():
    assert cv.load(pinned.SNAPSHOT, pinned.DIGEST) is pinned.SNAPSHOT
    changed = copy.deepcopy(pinned.SNAPSHOT)
    changed["values"]["charge_duration_s"] = 14
    with pytest.raises(ValueError):
        cv.load(changed, pinned.DIGEST)
    assert content_hash(pinned.SNAPSHOT) == pinned.DIGEST


def test_values_the_client_states():
    assert (V["charge_duration_s"], V["charges_per_type"]) == (15, 3)
    assert (V["life_per_strength"], V["mana_per_intelligence"], V["accuracy_per_dexterity"]) == (2, 2, 6)
    assert (V["default_max_resistance_pct"], V["max_resistance_cap_pct"], V["armour_reduction_cap_pct"]) == (75, 90, 90)
    assert V["monster_power"] == {"average": 1, "normal": 1, "magic": 2, "rare": 5, "unique": 20, "player": 1}
    assert V["withered"] == {"per_stack_pct": 5, "applies_to": "Damage Over Time", "max_stacks": 10}
    assert V["chain_distance_m"] == {"projectile": 6, "other": 4}
    assert V["quality"] == {"default_max": 20, "per_quality_pct": 1} and V["chaos_es_multiplier"] == 2
    assert pinned.SNAPSHOT["rarity"]["rare"]["monster_life_+%_final_from_rarity"] == 700
    assert pinned.SNAPSHOT["archon_of_chayula"]["archon_of_chayula_physical_and_chaos_damage_+%_final"] == 20
    assert pinned.SNAPSHOT["archon_of_chayula"]["archon_of_chayula_withered_on_hit_for_4_seconds_%_chance"] == 25


def test_engine_constants_read_the_snapshot():
    assert (engine_constants.LIFE_PER_STRENGTH, engine_constants.MANA_PER_INTELLIGENCE,
            engine_constants.ACCURACY_PER_DEXTERITY) == (2, 2, 6)
    assert engine_constants.MAX_RESIST_CAP == 90 and engine_constants.CHAOS_ES_MULTIPLIER == 2


POPUPS = {
    "Charges": "Charges last for 15 seconds by default. By default players can have up to 3 of each type of Charge at once.",
    "MaximumResistances": "The default maximum for [ElementalDamage|Elemental] resistances is 75%. Maximum resistances cannot be "
                          "raised above 90%.",
    "Strength": "Strength provides an inherent bonus of +2 to maximum Life per 1 Strength.",
    "Dexterity": "Dexterity provides an inherent bonus of +6 to [Accuracy|Accuracy Rating] per 1 Dexterity.",
    "Intelligence": "Intelligence provides an inherent bonus of +2 to maximum Mana per 1 Intelligence",
    "Power": "An average monster has a Power of 1. Normal: 1 Magic: 2 Rare: 5 Unique monsters always have 20 Power. "
             "In the extremely unusual case, they have 1 Power.",
    "Withered": "Withered applies 5% increased Damage Over Time Taken, and can be inflicted up to 10 times.",
    "Glory": "Glory can only generate Glory once every 0.5 seconds per monster. Skills lose 2 Glory per second if they haven't "
             "gained Glory in the past 15 seconds.",
    "Quality": "up to a default maximum of 20%. Martial Weapons gain 1% more Physical damage per Quality.",
    "Chain": "Projectiles have a base chaining distance of 6 metres whereas other effects have a chaining distance of 4 metres.",
    "Chaos": "removes twice as much Energy Shield as the damage value",
    "EngulfedInDarkness": "can be Consumed 1 additional time from Rare enemies before being removed, or 2 additional times from "
                          "Unique enemies.",
}


def test_parsers_read_the_text_and_refuse_a_changed_one():
    assert cv.parse_popups(POPUPS)["charge_duration_s"] == 15
    assert cv.parse_popups(POPUPS)["engulf_extra_consumes"] == {"rare": 1, "unique": 2}
    changed = {**POPUPS, "Charges": "Charges last until you move."}
    with pytest.raises(ValueError, match="Charges"):
        cv.parse_popups(changed)
    assert cv.parse_armour_cap("cannot be higher than 90%.") == 90


def test_rarity_and_stat_set_rows():
    ids = ["monster_life_+%_final_from_rarity", "monster_rarity_damage_+%_final", "monster_energy_shield_+%_final_from_rarity", "x"]
    mods = []
    for prefix, life, dmg in (("MonsterMagic", 148, 0), ("MonsterRare", 700, 0), ("MonsterUnique", 2800, -35)):
        mods += [{"Id": prefix + "2", "Stat1": 0, "Stat2": 2, "Stat3": 3, "Stat4": None, "Stat1Value": [life, life],
                  "Stat2Value": [1, 1], "Stat3Value": [0, 0], "Stat4Value": []},
                 {"Id": prefix + "5", "Stat1": 1, "Stat2": None, "Stat3": None, "Stat4": None, "Stat1Value": [dmg, dmg],
                  "Stat2Value": [], "Stat3Value": [], "Stat4Value": []}]
    assert cv.rarity(mods, ids)["unique"] == {ids[0]: 2800, ids[1]: -35, ids[2]: 1}
    with pytest.raises(ValueError, match="missing rarity stats"):
        cv.rarity(mods[:2], ids)
    rows = [{"Id": "S", "ConstantStats": [0, 1], "ConstantStatsValues": [7, 8]}]
    assert cv.stat_set(rows, ["a", "b"], "S") == {"a": 7, "b": 8}


def test_rarity_percents_and_workload_variant():
    assert [w.rarity_percents(r) for r in ("normal", "magic", "rare", "unique")] == [(100, 100), (248, 100), (800, 100), (2900, 65)]
    dense = w.BY_ID["p09-model-clear-dense"]
    rare = dense.with_rarity("rare")
    assert rare.value("rarity_life_pct") == 800 and rare.hash != dense.hash and rare.id.endswith("~rarity=rare")
    assert dense.with_rarity("unique").value("attack_multiplier_pct") == 65
    with pytest.raises(ValueError):
        w.rarity_percents("boss")


def test_withered_defaults_to_the_client_per_stack():
    assert round3.check_states((("Withered", 4),))["Withered"] == (4, 5)
    assert round3.check_states((("Withered", 4, 3),))["Withered"] == (4, 3)


def test_charge_sources_v3_holds_the_client_base_duration_and_the_scenario_may_omit_it():
    popups = {"KeywordPopups": [{"Id": "Charges", "Definition": POPUPS["Charges"]}], "GrantedEffectStatSets": [],
              "GrantedEffects": [], "Mods": [], "SoulCoreStats": [], "SoulCores": [], "BaseItemTypes": []}
    ot = "\n".join(f"\tmax_{t}_charges = 3" for t in up.TYPES)
    csd = "\n".join(f"\t1 {s}\n\t\tdescription\n\t\t1 \"text of {s}\"" for s in chs.STATS)
    strings = [{"Id": chs.RECENTLY_ID, "Text": 'within the last four seconds'}]
    v1 = chs.build(ot, csd, list(chs.STATS), strings)
    v2 = chs.build(ot, csd, list(chs.STATS), strings, popups)
    assert v1["schema"] == "catalog.charge_sources/2" and v1["base_duration"] is None
    assert v2["schema"] == "catalog.charge_sources/3" and v2["base_duration"]["seconds"] == 15
    assert chs.load(v1, content_hash(v1)) is v1 and chs.load(v2, content_hash(v2)) is v2
    assert up.base_duration(v2, up.Scenario()) == (15, "base (client)")
    assert up.base_duration(v2, up.Scenario(duration_s=10)) == (10, "base (declared)")
    with pytest.raises(ValueError, match="no client base duration"):
        up.base_duration(v1, up.Scenario())


def test_capture_refuses_a_changed_text_and_an_unreadable_count():
    changed = copy.deepcopy(pinned.SNAPSHOT)
    changed["text_sha256"]["Charges"] = "0" * 64
    with pytest.raises(ValueError, match="Charges"):
        cv.check_texts(changed, pinned.SNAPSHOT)
    cv.check_texts(pinned.SNAPSHOT, pinned.SNAPSHOT)
    with pytest.raises(ValueError, match="unreadable count"):
        cv.parse_popups({**POPUPS, "Chaos": "removes lots as much Energy Shield as the damage value"})


def test_archon_passives_are_captured():
    p = pinned.SNAPSHOT["archon_passives"]
    assert p["archon11"]["stats"] == {"archon_grants_movement_speed_+%": 10, "archon_grants_all_elemental_resistance_+%": 20}
    assert p["oracle_archon_crit4"]["stats"]["archon_grants_base_critical_strike_multiplier_+"] == 30
    assert p["oracle_archon_crit4"]["stats"]["archon_effect_on_you_+%"] == 15 and len(p) == 31


def test_workload_set_3_uses_the_client_rarity_and_set_2_is_kept():
    assert w.DEFAULT_SET_VERSION == w.SET_VERSION_3 == "p09-model-workloads/3"
    s2, s3 = w.workload_set(), w.workload_set(w.SET_VERSION_3)
    assert s2["version"] == "p09-model-workloads/2" and s2["set_hash"] != s3["set_hash"]
    assert set(s3["hashes"]) == set(s2["hashes"]) and all(s3["hashes"][k] != s2["hashes"][k] for k in s2["hashes"])
    dense = w.BY_ID_3["p09-model-clear-dense"]
    assert dense.value("rarity") == "normal" and "rarity_life_pct" not in dense.assumptions
    assert dense.assumptions["rarity"]["alternatives"] == ["magic", "rare", "unique"]
    assert dense.with_rarity("rare").value("rarity") == "rare"
    with pytest.raises(ValueError):
        w.workload_set("p09-model-workloads/9")
