"""Socketed runes and soul cores (#321): client categories, sockets, Bonded gate, effect scaling, limits, importer."""
import json
import sys
from pathlib import Path

import pytest

from pob2opt.catalog import passives, socketables
from pob2opt.catalog.gear import GearIndex, item_modifiers
from pob2opt.domain.identity import content_hash

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import socketed_import  # noqa: E402

FIXTURE = json.loads((ROOT / "tests" / "socketables_subset.json").read_text(encoding="utf-8"))
SOC = socketables.load(FIXTURE, content_hash(FIXTURE))
P = "Metadata/Items/SoulCores/"
BODY = "Metadata/Items/Armours/BodyArmours/BodyDemigods1"
BUCKLER = "Metadata/Items/Armours/Shields/FourShieldDex1"
BOW = "Metadata/Items/Weapons/TwoHandWeapons/Bows/FourBow1"
WAND = "Metadata/Items/Weapons/OneHandWeapons/Wands/FourWand1"
RING = "Metadata/Items/Rings/FourRing1"
HELM = "Metadata/Items/Armours/Helmets/FourHelmetDemigod"
MODS = {"Eff1": [("local_rune_effect_+%", (10, 100))], "Eff2": [("local_soul_core_effect_+%", (10, 100))],
        "Sock1": [("local_item_max_sockets_+", (1, 2))]}


def index(socketed=True):
    idx = GearIndex({m: {"id": m, "level": 1, "granted": False, "stats": [[s, list(r)] for s, r in st]}
                     for m, st in MODS.items()})
    idx.derived = {}
    idx.socketables = SOC if socketed else None
    return idx


def worn(slot, base, cores, mods=(), **extra):
    return {"slot": slot, "base_id": base, "mods": [{"mod_id": m, "values": v} for m, v in mods],
            "soul_cores": [P + c for c in cores], **extra}


def run(items, bonded=False, weapons=(), idx=None):
    return item_modifiers(items, idx or index(), list(weapons), bonded=bonded)


def values(out, stat):
    return sorted(r["value"] for r in out["rows"] if r["stat"] == stat)


def test_snapshot_digest_and_schema_checked():
    with pytest.raises(ValueError):
        socketables.load(FIXTURE, "0" * 64)
    with pytest.raises(ValueError):
        socketables.load({**FIXTURE, "schema": "catalog.socketables/0"}, content_hash({**FIXTURE, "schema": "catalog.socketables/0"}))


def test_armour_rune_reads_the_armour_category_and_all():
    out = run([worn("Body Armour", BODY, ["RuneEnhance"])])
    assert [(r["name"], r["kind"], r["value"]) for r in out["rows"]] == [
        ("Armour", "INC", 16), ("Evasion", "INC", 16), ("EnergyShield", "INC", 16)]
    assert out["rows"][0]["source"] == f"item:Body Armour:socket0:{P}RuneEnhance"
    out = run([worn("Body Armour", BODY, ["RuneStrength"])])
    assert [r["stat"] for r in out["rows"]] == ["additional_strength"] and out["rows"][0]["value"] == 9


def test_weapon_rune_adds_a_local_block_not_a_global_row():
    out = run([worn("Weapon 1", BOW, ["RuneFire"])], weapons=[{"base_id": BOW}])
    assert out["rows"] == []
    assert out["local"]["Weapon 1"]["added"] == {"fire": [7, 11]}
    assert out["local"]["Weapon 1"]["sources"] == [f"item:Weapon 1:socket0:{P}RuneFire"]


def test_caster_weapon_reads_its_own_category_not_the_martial_one():
    out = run([worn("Weapon 1", WAND, ["RuneEnhance"])], weapons=[])
    assert out["local"] == {}
    # Wand or Staff: spell damage; the martial local physical increase does not apply
    stats = {r["stat"] for r in out["rows"]} | {r["stat"] for r in out["refusals"]}
    assert "spell_damage_+%" in stats and "local_physical_damage_+%" not in stats


def test_category_groups_follow_the_client_item_classes():
    c = SOC.category_matches
    assert c("Martial Weapon", "Bow") and c("Martial Weapon", "TrapTool") and c("Martial Weapon", "Warstaff")
    assert not c("Martial Weapon", "Wand") and not c("Martial Weapon", "FishingRod") and not c("Martial Weapon", "Sceptre")
    assert c("Armour", "Focus") and c("Armour", "TowerShield") and not c("Armour", "Ring")
    assert c("Wand or Staff", "Staff") and not c("Wand or Staff", "Sceptre")
    assert c("Shield", "Buckler") and c("Buckler", "Buckler") and not c("Buckler", "TowerShield")
    assert c("Martial Or Caster Weapon", "Sceptre") and c("Martial Or Caster Weapon", "Bow")
    assert c("All", "Ring") and c("Quarterstaff", "Warstaff")


def test_every_matching_category_applies_on_a_buckler():
    rows = SOC.rows_for(P + "IdolSpecial7", "Buckler")
    assert [r["category"] for r in rows] == ["Shield", "Buckler"]


def test_jewellery_takes_a_core_only_when_the_client_flag_allows_it():
    out = run([worn("Ring 1", RING, ["RuneStrength"])])
    assert values(out, "additional_strength") == [9]
    core = SOC.cores[P + "RuneStrength"]
    assert core["jewellery"] is True
    blocked = json.loads(json.dumps(FIXTURE))
    blocked["cores"][P + "RuneStrength"]["jewellery"] = False
    idx = index()
    idx.socketables = socketables.load(blocked, content_hash(blocked))
    with pytest.raises(ValueError, match="jewellery"):
        run([worn("Ring 1", RING, ["RuneStrength"])], idx=idx)


def test_bonded_lines_apply_only_with_the_gate():
    items = [worn("Body Armour", BODY, ["RuneEnhance"])]
    off = run(items, bonded=False)
    assert {r["stat"] for r in off["inactive"]} == {"base_maximum_life", "base_maximum_mana"}
    assert all("Bonded" in r["reason"] for r in off["inactive"])
    assert not any(r["source"].endswith(":bonded") for r in off["rows"])
    on = run(items, bonded=True)
    assert off["inactive"] and not on["inactive"]
    assert values(on, "base_maximum_life") == [20] and values(on, "base_maximum_mana") == [20]
    assert all(r["source"].endswith(":bonded") for r in on["rows"] if r["stat"].startswith("base_maximum"))


def test_gate_is_the_wisdom_of_the_maji_node_stat():
    assert SOC.gate["stat"] == "ascendancy_shaman_gain_additional_socketable_mods"
    assert [n["name"] for n in SOC.gate["nodes"]] == ["Wisdom of the Maji"]
    assert "Bonded" in SOC.gate["label"] and "Wisdom of the Maji" in SOC.gate["keyword"]


def test_soul_cores_have_no_bonded_lines():
    assert all(not r["bonded"] for k, c in FIXTURE["cores"].items() if c["type"] == "SoulCore" for r in c["rows"])


def test_effect_mod_scales_the_runes_of_its_type_only():
    out = run([worn("Body Armour", BODY, ["RuneStrength"], [("Eff1", [50])])])
    assert values(out, "additional_strength") == []  # 9 * 150% = 13.5
    assert [r["stat"] for r in out["refusals"]] == ["additional_strength"]
    assert "rounding" in out["refusals"][0]["reason"]
    out = run([worn("Body Armour", BODY, ["RuneStrength"], [("Eff1", [100])])])
    assert values(out, "additional_strength") == [18]
    out = run([worn("Body Armour", BODY, ["RuneEnhance"], [("Eff1", [25])])])
    assert [r["value"] for r in out["rows"]] == [20, 20, 20]  # 16 * 125%
    out = run([worn("Body Armour", BODY, ["RuneEnhance"], [("Eff2", [25])])])
    assert [r["value"] for r in out["rows"]] == [16, 16, 16]  # a soul core effect does not scale a rune
    out = run([worn("Body Armour", BODY, ["SoulCoreChaos"], [("Eff2", [100])])])
    assert values(out, "base_chaos_damage_resistance_%") == [26]


def test_effect_scales_bonded_lines_too():
    out = run([worn("Body Armour", BODY, ["RuneEnhance"], [("Eff1", [50])])], bonded=True)
    assert values(out, "base_maximum_life") == [30]


def test_sockets_follow_the_client_class_maximum():
    assert SOC.max_sockets(BODY) == 2 and SOC.max_sockets(BOW) == 2 and SOC.max_sockets(HELM) == 1
    assert SOC.max_sockets(BUCKLER) == 1
    run([worn("Body Armour", BODY, ["RuneStrength", "RuneFire"])])
    with pytest.raises(ValueError, match="at most 1"):
        run([worn("Helmet", HELM, ["RuneStrength", "RuneFire"])])
    run([worn("Helmet", HELM, ["RuneStrength", "RuneFire"], [("Sock1", [1])])])
    with pytest.raises(ValueError, match="sockets"):
        run([worn("Helmet", HELM, ["RuneStrength"], sockets=0)])
    with pytest.raises(ValueError, match="at most 2"):
        run([worn("Helmet", HELM, ["RuneStrength"], [("Sock1", [1])], sockets=3)])


def test_limits_are_counted_over_all_worn_items():
    crit = ["SoulCoreCrit"]
    run([worn("Body Armour", BODY, crit)])
    with pytest.raises(ValueError, match="limit is 1"):
        run([worn("Body Armour", BODY, crit), worn("Weapon 1", BOW, crit)], weapons=[{"base_id": BOW}])
    # a core without a limit may repeat
    run([worn("Body Armour", BODY, ["SoulCoreChaos"]), worn("Helmet", HELM, ["SoulCoreChaos"])])


def test_unknown_core_and_unknown_base_are_refused():
    with pytest.raises(ValueError, match="unknown soul core"):
        run([worn("Helmet", HELM, ["Nope"])])
    with pytest.raises(ValueError, match="no socket data"):
        run([worn("Helmet", "Metadata/Items/Nope", ["RuneStrength"])])


def test_unique_item_flag_checks_the_client_flag():
    blocked = json.loads(json.dumps(FIXTURE))
    blocked["cores"][P + "RuneStrength"]["unique_items"] = False
    idx = index()
    idx.socketables = socketables.load(blocked, content_hash(blocked))
    run([worn("Helmet", HELM, ["RuneStrength"])], idx=idx)
    with pytest.raises(ValueError, match="unique"):
        run([worn("Helmet", HELM, ["RuneStrength"], unique=True)], idx=idx)


def test_without_a_snapshot_cores_are_listed_not_applied():
    out = run([worn("Body Armour", BODY, ["RuneEnhance"])], idx=index(socketed=False))
    assert out["rows"] == [] and out["inactive"][0]["source"] == "item:Body Armour"


def test_no_cores_changes_nothing():
    plain = [{"slot": "Helmet", "base_id": HELM, "mods": []}]
    assert run(plain) == run(plain, idx=index(socketed=False))
    assert run(plain)["inactive"] == []


def test_collect_reads_the_gate_from_allocated_nodes():
    from pob2opt.combat import modifiers
    nodes = passives.PassiveIndex({42253: {"graph_id": 42253, "id": "AscendancyDruid2Notable8", "name": "Wisdom of the Maji",
                                           "stats": [[SOC.gate["stat"], 1]]},
                                   7: {"graph_id": 7, "id": "x", "name": "x", "stats": []}})
    nodes.derived = {SOC.gate["stat"]: {"templates": None, "reason": "no rows"}}
    items = (worn("Body Armour", BODY, ["RuneEnhance"]),)
    off = modifiers.collect(nodes, index(), [], (7,), items)
    on = modifiers.collect(nodes, index(), [], (7, 42253), items)
    assert off.inactive and not on.inactive
    assert [v for r in on.rows for v in [r["value"]] if r["stat"] == "base_maximum_life"] == [20]


def test_importer_reads_pob_item_text_and_ggg_json():
    text = "\n".join(["Rarity: RARE", "Test", "Sockets: S S", "Rune: Iron Rune", "Rune: None", "Implicits: 1",
                      "{enchant}{rune}16% increased Armour", "{enchant}{rune}Bonded: +20 to maximum Life"])
    got = socketed_import.from_pob_item(text, FIXTURE)
    assert got == {"soul_cores": [P + "RuneEnhance"], "sockets": 2, "unique": False, "corrupted": False, "extra_socket": False,
                   "unresolved": []}
    assert socketed_import.from_pob_item("Rune: Mystery Rune", FIXTURE)["unresolved"] == ["Mystery Rune"]
    ggg = {"inventoryId": "BodyArmour", "baseType": "X", "sockets": [{"type": "rune"}, {"type": "rune"}],
           "socketedItems": [{"baseType": "Iron Rune", "socket": 0}, {"baseType": "Fire Thing", "socket": 1}]}
    got = socketed_import.from_ggg_item(ggg, FIXTURE)
    assert got["soul_cores"] == [P + "RuneEnhance"] and got["slot"] == "Body Armour" and got["sockets"] == 2
    assert got["unresolved"] == ["Fire Thing"]


def test_importer_marks_unique_items_and_drops_rune_tagged_lines():
    text = "Rarity: UNIQUE\nSockets: S\nRune: Iron Rune\n{rune}16% increased Armour"
    got = socketed_import.from_pob_item(text, FIXTURE)
    assert got["unique"] is True
    assert socketed_import.mod_lines(text) == []


def test_saved_oracle_rows_all_agree():
    import check_socketables_pob as oracle
    ev = ROOT / "docs" / "evidence" / "engine-runes"
    body = json.loads((ev / "socketables.json").read_text(encoding="utf-8"))
    pob = json.loads((ev / "pob_results.json").read_text(encoding="utf-8"))
    rows, tally = oracle.engine_side(body, pob)
    assert all(r["ok"] for r in rows) and tally["compared"] == tally["ok"] > 8000


def test_core_without_stats_for_the_item_class_is_refused():
    with pytest.raises(ValueError, match="no stats for the item class Helmet"):
        run([worn("Helmet", HELM, ["IdolSpecial7"])])  # only Shield, Buckler and Sceptre rows
    with pytest.raises(ValueError, match="Boots"):
        run([worn("Boots", "Metadata/Items/Armours/Boots/BootsDemigods1", ["SoulCoreCrit"])])


def test_one_declared_extra_socket_is_the_most_an_item_may_add():
    with pytest.raises(ValueError, match="at most 1"):
        run([worn("Helmet", HELM, ["RuneStrength", "RuneFire"], sockets=2)])
    out = run([worn("Helmet", HELM, ["RuneStrength", "RuneFire"], sockets=2, extra_socket=True)])
    assert values(out, "additional_strength") == [9]
    with pytest.raises(ValueError, match="at most 2"):
        run([worn("Helmet", HELM, ["RuneStrength"], sockets=3, extra_socket=True)])
    with pytest.raises(ValueError, match="at most 1"):
        run([worn("Helmet", HELM, ["RuneStrength"], sockets=2, corrupted=True)])  # corruption alone adds nothing
    with pytest.raises(ValueError, match="sockets"):
        run([worn("Helmet", HELM, ["RuneStrength", "RuneFire"], sockets=1, extra_socket=True)])
    assert FIXTURE["extra_socket"] == {"mods_with_stat": 0, "stat": "local_extra_socket"}


def test_has_x_sockets_sets_the_item_count():
    idx = index()
    idx.update({"Has3": {"id": "Has3", "level": 1, "granted": False, "stats": [["local_has_X_sockets", [1, 6]]]}})
    run([worn("Helmet", HELM, ["RuneStrength", "RuneFire", "SoulCoreChaos"], [("Has3", [3])])], idx=idx)
    with pytest.raises(ValueError, match="at most 3"):
        run([worn("Helmet", HELM, ["RuneStrength"], [("Has3", [3])], sockets=4)], idx=idx)


def test_second_bonded_gate_fox_idol_unlocks_the_other_idols_of_its_item():
    fox, panther = "TalismanFox", "IdolPanther"
    out = run([worn("Body Armour", BODY, [fox, panther])])
    live = {r["source"] for r in out["rows"] if r["stat"] == "base_chaos_damage_resistance_%"}
    assert live == {f"item:Body Armour:socket1:{P}IdolPanther:bonded"}  # Panther's Bonded line, no node
    assert [r["stat"] for r in out["inactive"]] == ["all_skill_gem_quality_+"]  # the Fox's own line still needs the node
    assert not any(r["stat"] == "local_non_fox_idols_gain_additional_socketable_mods" for r in out["refusals"] + out["rows"])
    alone = run([worn("Body Armour", BODY, [panther])])
    assert [r["stat"] for r in alone["inactive"]] == ["base_chaos_damage_resistance_%"]
    other = run([worn("Body Armour", BODY, [fox]), worn("Helmet", HELM, ["RuneStrength"])])
    assert [r["stat"] for r in other["inactive"] if r["source"].startswith("item:Body Armour:socket0")] == ["all_skill_gem_quality_+"]
    assert "base_chaos_damage_resistance_%" not in {r["stat"] for r in run([worn("Body Armour", BODY, [fox, "RuneStrength"])])["rows"]}
    node = run([worn("Body Armour", BODY, [fox, panther])], bonded=True)
    assert not node["inactive"]


def test_unlock_does_not_extend_to_runes():
    out = run([worn("Body Armour", BODY, ["TalismanFox", "RuneEnhance"])])
    assert {r["stat"] for r in out["inactive"]} >= {"base_maximum_life", "base_maximum_mana"}


def test_benefit_as_if_another_class_on_jewellery():
    idx = index()
    idx.update({"AsHelm": {"id": "AsHelm", "level": 1, "granted": False,
                           "stats": [["local_item_benefit_socketable_as_if_helmet", [1, 1]]]},
                "AsShield": {"id": "AsShield", "level": 1, "granted": False,
                             "stats": [["local_item_benefit_socketable_as_if_shield", [1, 1]]]}})
    amulet = "Metadata/Items/Amulets/FourAmulet1"
    out = run([worn("Amulet", amulet, ["RuneFire"], [("AsHelm", [1])], sockets=1)], idx=idx)
    assert values(out, "base_fire_damage_resistance_%") == [14]  # the Armour row, as for a helmet
    out = run([worn("Amulet", amulet, ["RuneEnhance"], [("AsHelm", [1])], sockets=1)], idx=idx)
    assert out["rows"] == [] and "no such block" in out["refusals"][0]["reason"]  # a local armour stat has no block on an amulet
    with pytest.raises(ValueError, match="no stats for the item class"):
        run([worn("Amulet", amulet, ["RuneFire"], sockets=1)], idx=idx)  # Desert Rune has no All row
    with pytest.raises(ValueError, match="no stats for the item class"):
        run([worn("Amulet", amulet, ["RuneEnhance"], [("AsShield", [1])], sockets=1)], idx=idx)
    out = run([worn("Amulet", amulet, ["RuneStrength"], [("AsShield", [1])], sockets=1)], idx=idx)
    assert values(out, "additional_strength") == [9] and "no one item class" in out["refusals"][0]["reason"]


def test_named_limits_cite_the_client_keywords():
    named = FIXTURE["named_limits"]
    assert set(named) == {"AncientAugment", "AldursLegacyLimit1"}
    assert all("more than one" in v["definition"] and "at a time" in v["definition"] for v in named.values())
    assert FIXTURE["limits"]["GenericLimit1"]["text"] == ""
    assert SOC.gate["label"] == "[ShamanOnlyMods|Bonded]:"


def test_partial_is_listed_only_for_a_source_that_gives_something():
    out = run([worn("Body Armour", BODY, ["RuneStrength"], [("Eff1", [50])])])
    assert out["partial"] == {} and out["refusals"]  # the only line is refused: a refusal, not a partial source


def test_real_seed_item_with_three_sockets_through_the_scorer_path():
    ev = ROOT / "docs" / "evidence"
    body = json.loads((ev / "engine-runes" / "socketables.json").read_text(encoding="utf-8"))
    text = (ev / "P09-T01.1" / "seed" / "export-as-imported.xml").read_text(encoding="utf-8")
    item = text.split('<Item id="1">')[1].split("</Item>")[0].split("<ModRange")[0].strip("\n")
    got = socketed_import.from_pob_item(item, body)
    assert got["unresolved"] == [] and got["unique"] and got["corrupted"] and got["sockets"] == 3 and got["extra_socket"]
    soc = socketables.load(body, content_hash(body))
    base = body["base_names"]["Runemastered Ancient Mail"][0]
    idx = GearIndex({})
    idx.derived = {}
    idx.socketables = soc
    scorer_item = socketed_import.attach({"slot": "Body Armour", "base_id": base, "mods": []}, got)
    with pytest.raises(ValueError, match="at most 2"):
        item_modifiers([{k: v for k, v in scorer_item.items() if k != "extra_socket"}], idx, [], bonded=True)
    out = item_modifiers([scorer_item], idx, [], bonded=True)
    assert {r["source"].split(":")[2] for r in out["rows"]} >= {"socket0", "socket2"}
