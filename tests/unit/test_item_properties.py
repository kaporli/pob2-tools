"""Item properties (#352): attribute requirements, stats per filled socket and per corrupted item, alternate weapon quality, the coverage claims."""
import json
from pathlib import Path

import pytest

from pob2opt.catalog import item_properties as ip
from pob2opt.catalog import item_quality, socketables
from pob2opt.catalog.gear import GearIndex, item_modifiers
from pob2opt.combat import item_requirements
from pob2opt.domain.identity import content_hash

ROOT = Path(__file__).resolve().parents[2]
SNAP = json.loads((ROOT / "tests" / "item_properties_subset.json").read_text(encoding="utf-8"))
PROPS = ip.load(SNAP, content_hash(SNAP))
SOC_SNAP = json.loads((ROOT / "tests" / "socketables_subset.json").read_text(encoding="utf-8"))
SOC = socketables.load(SOC_SNAP, content_hash(SOC_SNAP))
P = "Metadata/Items/SoulCores/"
BODY = "Metadata/Items/Armours/BodyArmours/FourBodyStr5"      # 34 Strength
HELM = "Metadata/Items/Armours/Helmets/FourHelmetStr5"       # 48 Strength
BOOTS = "Metadata/Items/Armours/Boots/FourBootsStrDex2"      # 14 Strength, 14 Dexterity
GLOVES = "Metadata/Items/Armours/Gloves/FourGlovesStrInt1"   # 6 Strength, 6 Intelligence
BOW = "Metadata/Items/Weapons/TwoHandWeapons/Bows/FourBow4"  # 31 Dexterity
SOCKETED_BODY = "Metadata/Items/Armours/BodyArmours/BodyDemigods1"
MODS = {
    "LifeSock": [("local_base_maximum_life_+_per_rune_or_soul_core", (1, 50))],
    "LifeIncSock": [("local_maximum_life_+%_per_rune_or_soul_core", (1, 50))],
    "ResSock": [("local_resist_all_elements_+%_per_rune_or_soul_core", (1, 50))],
    "CritSock": [("local_base_self_critical_strike_multiplier_-%_per_rune_or_soul_core", (1, 50))],
    "ChaosCorr": [("base_chaos_damage_resistance_%_per_equipped_corrupted_item", (1, 50))],
    "NoCorrLife": [("life_+%_with_no_corrupted_equipped_items", (1, 50))],
    "AllCorrRegen": [("mana_recharge_rate_per_minute_with_all_corrupted_equipped_items", (1, 6000))],
    "QCrit": [("local_quality_does_not_increase_damage", (1, 1)), ("local_critical_strike_chance_+%_per_4%_quality", (1, 50))],
    "QSpeed": [("local_attack_speed_+%_per_8%_quality", (1, 50))],
    "QAccuracy": [("local_accuracy_rating_+%_per_2%_quality", (1, 50))],
    "NoDmg": [("local_quality_does_not_increase_damage", (1, 1))],
    "NoDef": [("local_quality_does_not_increase_defences", (1, 1))],
    "Str": [("local_strength_requirement_+", (-100, 100))],
    "StrInc": [("local_strength_requirement_+%", (-100, 100))],
    "AttrInc": [("local_attribute_requirements_+%", (-100, 100))],
    "ToDex": [("local_requirements_%_to_convert_to_dexterity", (1, 100))],
    "NoReq": [("local_no_attribute_requirements", (1, 1))],
    "Ignore": [("ignore_strength_requirements_of_melee_weapons_and_skills", (1, 1))],
    "Range": [("local_weapon_range_+", (1, 50))],
    "SockEffect": [("local_socketed_items_effect_+%", (1, 100))],
    "GlobalInc": [("global_item_attribute_requirements_+%", (-100, 100))],
    "LvlAdd": [("local_level_requirement_+", (-50, 50))],
    "LvlReduce": [("local_level_requirement_-", (-50, 50))],
    "LvlOverride": [("local_level_requirement_override", (1, 100))],
    "HighLevel": [("local_strength_requirement_+", (0, 0))],
    "Unmet": [("take_physical_damage_equal_to_%_total_unmet_strength_requirements_on_attack", (1, 100))],
    "Tabula": [("local_unique_tabula_rasa_no_requirement_or_energy_shield", (1, 1))],
    "IgnoreGloves": [("ignore_attribute_requirements_for_gloves", (1, 1))],
}


def index(props=True, socketed=True):
    idx = GearIndex({m: {"id": m, "level": 80 if m == "HighLevel" else 1, "granted": False, "stats": [[s, list(r)] for s, r in st]} for m, st in MODS.items()})
    idx.derived = {}
    idx.itemprops = PROPS if props else None
    idx.socketables = SOC if socketed else None
    return idx


def worn(slot, base, mods=(), cores=(), **extra):
    return {"slot": slot, "base_id": base, "mods": [{"mod_id": m, "values": v} for m, v in mods],
            "soul_cores": [P + c for c in cores], **extra}


def run(items, **kw):
    return item_modifiers(items, index(**kw), [{"base_id": BOW}])


def rows(out, name, kind):
    return sorted(r["value"] for r in out["rows"] if r["name"] == name and r["kind"] == kind)


def test_snapshot_digest_and_schema_checked():
    with pytest.raises(ValueError):
        ip.load(SNAP, "0" * 64)
    bad = {**SNAP, "schema": "catalog.item_properties/0"}
    with pytest.raises(ValueError):
        ip.load(bad, content_hash(bad))


def test_a_changed_client_text_refuses_the_snapshot():
    text = json.loads(json.dumps(SNAP["stat_text"]))
    text["local_base_maximum_life_+_per_rune_or_soul_core"]["entry"]["variants"][0]["text"] = "{0:+d} to maximum Life"
    bad = {**SNAP, "stat_text": text}
    with pytest.raises(ValueError, match="no longer ends"):
        ip.load(bad, content_hash(bad))


def test_every_scaled_stat_ends_with_the_count_it_scales_with():
    for stat, kind in ip.SCALED.items():
        found = ip.ending_of(ip._first_text(SNAP["stat_text"][stat]["entry"]))
        assert found is not None and found[1] == kind, stat


# per filled socket

def test_life_per_socket_filled_counts_runes_and_soul_cores_not_idols():
    item = worn("Body Armour", SOCKETED_BODY, [("LifeSock", [7])], ["RuneStrength", "SoulCoreChaos"])
    assert rows(run([item]), "Life", "BASE") == [14]
    one = worn("Body Armour", SOCKETED_BODY, [("LifeSock", [7])], ["RuneStrength"])
    assert rows(run([one]), "Life", "BASE") == [7]
    idol = worn("Body Armour", SOCKETED_BODY, [("LifeSock", [7])], ["IdolPanther", "RuneStrength"])
    assert rows(run([idol]), "Life", "BASE") == [7]
    assert rows(run([worn("Body Armour", SOCKETED_BODY, [("LifeSock", [7])])]), "Life", "BASE") == []


def test_without_the_snapshot_the_stat_is_refused_as_before():
    item = worn("Body Armour", SOCKETED_BODY, [("LifeSock", [7])], ["RuneStrength", "SoulCoreChaos"])
    out = run([item], props=False)
    assert rows(out, "Life", "BASE") == []
    assert [r["stat"] for r in out["refusals"]] == ["local_base_maximum_life_+_per_rune_or_soul_core"]


def test_increased_life_per_socket_is_an_inc_row():
    item = worn("Body Armour", SOCKETED_BODY, [("LifeIncSock", [3])], ["RuneStrength", "SoulCoreChaos"])
    assert rows(run([item]), "Life", "INC") == [6]


def test_cores_without_the_socketables_snapshot_cannot_be_counted():
    item = worn("Body Armour", SOCKETED_BODY, [("LifeSock", [7])], ["RuneStrength"])
    out = run([item], socketed=False)
    assert out["rows"] == [] and "socketables" in out["refusals"][0]["reason"]


def test_stats_the_lexicon_cannot_read_stay_refused_with_a_reason():
    item = worn("Body Armour", SOCKETED_BODY, [("ResSock", [3]), ("CritSock", [5])], ["RuneStrength"])
    out = run([item])
    reasons = {r["stat"]: r["reason"] for r in out["refusals"]}
    assert "grammar" in reasons["local_resist_all_elements_+%_per_rune_or_soul_core"]
    assert "against you" in reasons["local_base_self_critical_strike_multiplier_-%_per_rune_or_soul_core"]
    assert not [r for r in out["rows"] if r["name"] == "CritMultiplier"]


# per corrupted item

def test_resistance_per_corrupted_item_counts_the_worn_corrupted_items():
    items = [worn("Body Armour", BODY, [("ChaosCorr", [4])], corrupted=True), worn("Helmet", HELM, corrupted=True),
             worn("Boots", BOOTS), worn("Gloves", GLOVES, corrupted=True)]
    assert rows(run(items), "ChaosResist", "BASE") == [12]
    items[3] = worn("Gloves", GLOVES)
    assert rows(run(items), "ChaosResist", "BASE") == [8]
    assert rows(run([worn("Body Armour", BODY, [("ChaosCorr", [4])])]), "ChaosResist", "BASE") == []


def test_no_corrupted_item_and_all_corrupted_conditions():
    one = [worn("Body Armour", BODY, [("NoCorrLife", [9])])]
    assert rows(run(one), "Life", "INC") == [9]
    assert rows(run([worn("Body Armour", BODY, [("NoCorrLife", [9])], corrupted=True)]), "Life", "INC") == []
    two = [worn("Body Armour", BODY, [("AllCorrRegen", [600])], corrupted=True), worn("Helmet", HELM, corrupted=True)]
    assert any(r["stat"] == "mana_recharge_rate_per_minute_with_all_corrupted_equipped_items" for r in run(two)["rows"])
    two[1] = worn("Helmet", HELM)
    assert not run(two)["rows"]


# alternate weapon quality

def test_alternate_quality_adds_the_local_stat_per_step_of_quality():
    bow = worn("Weapon 1", BOW, [("QCrit", [1, 3]), ("QSpeed", [3])], quality=20)
    out = run([bow])
    assert out["local"]["Weapon 1"]["crit_increase"] == 15      # 3 per 4 percent: 20 x 3 / 4
    assert out["local"]["Weapon 1"]["attack_speed_increase"] == 7  # 3 per 8 percent: floor(20 x 3 / 8)
    out = run([worn("Weapon 1", BOW, [("QCrit", [1, 3])], quality=0)])
    assert out["local"]["Weapon 1"]["crit_increase"] == 0
    out = run([worn("Weapon 1", BOW, [("QCrit", [1, 3])], quality=3)])
    assert out["local"]["Weapon 1"]["crit_increase"] == 2        # floor(3 x 3 / 4)


def test_alternate_quality_without_a_local_block_is_refused():
    out = run([worn("Weapon 1", BOW, [("QAccuracy", [3])], quality=20)])
    assert "no local increased accuracy" in out["refusals"][0]["reason"]
    out = run([worn("Body Armour", BODY, [("QSpeed", [3])], quality=20)])
    assert "no weapon block" in out["refusals"][0]["reason"]


def test_quality_that_does_not_increase_damage_or_defences_is_read_by_the_limit():
    maxima = {"weapon": 20, "armour": 20}
    weapons = {BOW}
    bow = worn("Weapon 1", BOW, [("NoDmg", [1])], quality=20)
    with pytest.raises(ValueError, match="not modeled"):
        item_quality.limit(bow, weapons, maxima, index(props=False))
    assert item_quality.limit(bow, weapons, maxima, index()) == ("weapon", 0, 20)
    plain = worn("Weapon 1", BOW, [], quality=20)
    assert item_quality.limit(plain, weapons, maxima, index()) == ("weapon", 20, 20)
    body = worn("Body Armour", BODY, [("NoDef", [1])], quality=20)
    assert item_quality.limit(body, weapons, maxima, index()) == ("armour", 0, 20)
    # the stat names a kind: "damage" on an armour piece changes nothing
    other = worn("Body Armour", BODY, [("NoDmg", [1])], quality=20)
    assert item_quality.limit(other, weapons, maxima, index()) == ("armour", 20, 20)


def test_the_effect_of_socketed_items_scales_every_type():
    base = worn("Body Armour", SOCKETED_BODY, [], ["RuneStrength"])
    assert [r["value"] for r in run([base])["rows"]] == [9]
    scaled = worn("Body Armour", SOCKETED_BODY, [("SockEffect", [100])], ["RuneStrength"])
    assert [r["value"] for r in run([scaled])["rows"]] == [18]


# requirements

def need(item, globals_=(), idx=None):
    return item_requirements.requirements(PROPS, idx or index(), SOC, item, list(globals_))


def test_base_requirements_come_from_the_client_table():
    assert need(worn("Body Armour", BODY)) == {"Str": 34, "Dex": 0, "Int": 0}
    assert need(worn("Boots", BOOTS)) == {"Str": 14, "Dex": 14, "Int": 0}
    assert need(worn("Amulet", "Metadata/Items/Amulets/FourAmulet1")) == {"Str": 0, "Dex": 0, "Int": 0}
    with pytest.raises(ValueError, match="no attribute requirements row"):
        need(worn("Body Armour", "Metadata/Items/Armours/BodyArmours/NoSuchBase"))


def test_flat_and_increased_requirements_combine_and_round_down():
    flat = worn("Body Armour", BODY, [("Str", [10])])
    assert need(flat)["Str"] == 44
    inc = worn("Body Armour", BODY, [("Str", [10]), ("StrInc", [-25])])
    assert need(inc)["Str"] == 33          # floor((34 + 10) x 0.75)
    allattr = worn("Boots", BOOTS, [("AttrInc", [50])])
    assert need(allattr) == {"Str": 21, "Dex": 21, "Int": 0}
    assert need(worn("Body Armour", BODY, [("StrInc", [-100])]))["Str"] == 0


def test_global_increase_applies_to_every_item_and_gloves_can_be_ignored():
    assert need(worn("Body Armour", BODY), [("global_item_attribute_requirements_+%", 50)])["Str"] == 51
    assert need(worn("Gloves", GLOVES), [("ignore_attribute_requirements_for_gloves", 1)]) == {"Str": 0, "Dex": 0, "Int": 0}
    assert need(worn("Boots", BOOTS), [("ignore_attribute_requirements_for_gloves", 1)])["Str"] == 14


def test_no_requirements_and_conversion():
    assert need(worn("Boots", BOOTS, [("NoReq", [1])])) == {"Str": 0, "Dex": 0, "Int": 0}
    # convert 50 percent of the Strength and Intelligence base to Dexterity: gloves 6/0/6
    out = need(worn("Gloves", GLOVES, [("ToDex", [50])]))
    assert out == {"Str": 3, "Dex": 6, "Int": 3}


def test_a_rule_the_engine_does_not_evaluate_is_refused_not_judged():
    with pytest.raises(ValueError, match="not evaluated"):
        need(worn("Weapon 1", BOW, [("Ignore", [1])]))


def test_unmet_lists_the_item_the_attribute_and_the_shortfall():
    items = [worn("Body Armour", BODY), worn("Boots", BOOTS), worn("Helmet", HELM, [("StrInc", [-50])])]
    short, asked = item_requirements.unmet(PROPS, index(), SOC, items, [], {"Str": 30, "Dex": 14, "Int": 0})
    assert short == [{"slot": "Body Armour", "attribute": "Str", "needs": 34, "has": 30}]
    assert asked["Helmet"]["Str"] == 24 and asked["Boots"] == {"Str": 14, "Dex": 14, "Int": 0}
    short, _ = item_requirements.unmet(PROPS, index(), SOC, items, [], {"Str": 40, "Dex": 14, "Int": 0})
    assert short == []


def test_requirement_stats_give_no_row_and_no_refusal():
    out = run([worn("Body Armour", BODY, [("Str", [10]), ("StrInc", [5])])])
    assert out["rows"] == [] and out["refusals"] == []


def test_weapon_range_is_refused_with_its_reason():
    out = run([worn("Weapon 1", BOW, [("Range", [2])])])
    assert "weapon range" in out["refusals"][0]["reason"]


# coverage claims

def test_claims_model_what_a_scorer_path_reads_and_refuse_the_rest_with_a_reason():
    claims = ip.claims(SNAP["stat_text"])
    assert claims["local_base_maximum_life_+_per_rune_or_soul_core"][0] == "modeled"
    assert claims["local_strength_requirement_+"][0] == "modeled"
    assert claims["local_critical_strike_chance_+%_per_4%_quality"][0] == "modeled"
    assert claims["local_maximum_quality_+"][0] == "modeled"
    for stat in ("local_level_requirement_+", "local_level_requirement_override",
                 "take_physical_damage_equal_to_%_total_unmet_strength_requirements_on_attack"):
        assert claims[stat][0] == "modeled", stat
    for stat in ("local_weapon_range_+", "local_accuracy_rating_+%_per_2%_quality",
                 "local_resist_all_elements_+%_per_rune_or_soul_core", "all_resistances_%_per_equipped_corrupted_item"):
        status, _, reason = claims[stat]
        assert status == "missing" and reason, stat
    assert set(ip.VOCAB) <= set(claims)


def test_every_modeled_claim_has_a_reader_and_every_other_a_reason():
    for stat, (status, reader, reason) in ip.claims(SNAP["stat_text"]).items():
        assert (status == "modeled" and reader and not reason) or (status == "missing" and reason and not reader), stat


# level requirement (executable: override, else max(DropLevel, 4/5 of the top mod level) plus the level stats)

def level_of(item):
    return item_requirements.level_requirement(PROPS, index(), item)


def test_level_requirement_is_the_drop_level_unless_a_mod_is_higher():
    assert level_of(worn("Body Armour", BODY)) == 20                      # DropLevel 20
    assert level_of(worn("Body Armour", BODY, [("HighLevel", [0])])) == 64  # 4/5 of a level 80 mod
    assert level_of(worn("Amulet", "Metadata/Items/Amulets/FourAmulet1")) == 1


def test_level_stats_add_reduce_and_the_override_wins():
    assert level_of(worn("Body Armour", BODY, [("LvlAdd", [-5])])) == 15
    assert level_of(worn("Body Armour", BODY, [("LvlAdd", [10]), ("LvlReduce", [3])])) == 27
    assert level_of(worn("Body Armour", BODY, [("LvlAdd", [-50])])) == 0
    assert level_of(worn("Body Armour", BODY, [("LvlAdd", [10]), ("LvlOverride", [90])])) == 90


def test_unmet_level_is_reported_like_an_attribute():
    items = [worn("Body Armour", BODY, [("LvlOverride", [90])])]
    short, asked = item_requirements.unmet(PROPS, index(), SOC, items, [], {"Str": 99, "Dex": 99, "Int": 99}, 80)
    assert short == [{"slot": "Body Armour", "attribute": "Level", "needs": 90, "has": 80}]
    assert asked["Body Armour"]["Level"] == 90
    short, _ = item_requirements.unmet(PROPS, index(), SOC, items, [], {"Str": 99, "Dex": 99, "Int": 99}, 90)
    assert short == []


def test_stats_that_cannot_change_the_check_do_not_refuse_the_build():
    # unmet Strength damage contributes nothing (an unmet requirement refuses anyway); Tabula Rasa's stat is no requirement
    assert need(worn("Body Armour", BODY, [("Unmet", [5])])) == {"Str": 34, "Dex": 0, "Int": 0}
    assert need(worn("Body Armour", BODY, [("Tabula", [1])])) == {"Str": 0, "Dex": 0, "Int": 0}
    assert need(worn("Body Armour", BODY, [("LvlAdd", [5])])) == {"Str": 34, "Dex": 0, "Int": 0}
