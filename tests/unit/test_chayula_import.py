"""Character export importer (#311): synthetic export and stub scorer and client names, no client run."""
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts")]
import chayula_import as ci  # noqa: E402


class Names:
    bases = {"Test Dagger": ["Metadata/Items/Weapons/TestDagger"], "Dup": ["a", "b"], "Test Ring": ["Metadata/Items/Rings/TestRing"]}
    effects = {"Skill": [("SkillPlayer", False)], "Known": [("SupportKnownPlayer", True)], "Unknown": [("SupportUnknownPlayer", True)]}
    jewel_node = [111, 222]
    constants = {"SupportUnknownPlayer": [("some_stat", 4), ("other_stat", 9)],
                 "EngulfedInDarknessFromHitWithChaosSkillsPlayer": [("base_skill_effect_duration", 6000)]}
    mods = {"Trig": {"domain": 30, "generation": 2, "stat": "trigger_engulfed_in_darkness_on_hit_with_chaos_skills"},
            "Odd": {"domain": 9, "generation": 1, "stat": "x"}}


class Scorer:
    gear = {"Good": {"stats": [("life", (1, 9))]}}
    snapshots = {"damage": {"supports": [{"effect_id": "SupportKnownPlayer", "level": 1}]}}

    class replay:
        class jewel_index(dict):
            bases = {"Metadata/Items/Jewels/Test": {"name": "Test Jewel"}}
        jewel_index = jewel_index({"JewelMod": {"stats": [("speed", (1, 5))]}})
        jewel_index.bases = {"Metadata/Items/Jewels/Test": {"name": "Test Jewel"}}


def gem(name, level, support):
    return {"typeLine": name, "support": support, "properties": [{"name": "Level", "values": [[f"{level} (Max)", 0]]}]}


def test_plain_and_gem_level():
    assert ci.plain("+5% to [Resistances|Fire Resistance] and [Bonded]") == "+5% to Fire Resistance and Bonded"
    assert ci.gem_level(gem("x", 18, False)) == 18 and ci.gem_level({"properties": []}) == 1


def test_items_map_mods_by_id_and_list_the_rest_with_client_reasons():
    char = {"equipment": [
        {"inventoryId": "Offhand", "baseType": "Test Dagger", "rarity": "Unique", "mods": {
            "explicit": [{"id": "Good", "stats": {"life": 5}}, {"id": "Trig", "stats": {}}, {"id": "Odd", "stats": {}},
                         {"id": "Missing", "stats": {}}, {"id": "Good", "stats": {"other": 1}}]},
         "runeMods": ["+18% to [Resistances|Fire Resistance]"], "socketedItems": [{"typeLine": "Test Rune"}]},
        {"inventoryId": "Flask", "baseType": "Test Flask", "explicitMods": [{"description": "10% [Flask] thing"}]},
        {"inventoryId": "Ring", "baseType": "Dup"}, {"inventoryId": "Weapon", "baseType": "Unknown Base"},
        {"inventoryId": "Quiver", "baseType": "Test Ring"}]}
    items, listing = ci.import_items(char, Scorer, Names)
    assert items == [{"slot": "Weapon 2", "base_id": "Metadata/Items/Weapons/TestDagger", "quality": 0,
                      "mods": [{"mod_id": "Good", "values": [5]}]}]
    why = {(u.get("mod") or u.get("line")): u["reason"] for u in listing[0]["unmapped"]}
    assert "triggers EngulfedInDarknessFromHitWithChaosSkillsPlayer" in why["Trig"] and "domain 30" in why["Trig"]
    assert "domain 9" in why["Odd"] and "domain 1 mods only" in why["Odd"]
    assert why["Missing"] == "no client Mods row with this id"
    assert "differ" in listing[0]["unmapped"][-2]["reason"] or any("differ" in u["reason"] for u in listing[0]["unmapped"])
    assert "Test Rune" in why["+18% to Fire Resistance"] and "SoulCoreStats" in why["+18% to Fire Resistance"]
    assert "flask or charm" in listing[1]["reason"] and "2 client BaseItemTypes" in listing[2]["reason"]
    assert "0 client BaseItemTypes" in listing[3]["reason"] and "not a scored slot" in listing[4]["reason"]


def test_jewels_use_the_slot_row_for_the_socket_node():
    char = {"jewels": [{"x": 1, "baseType": "Test Jewel", "rarity": "Rare", "mods": {"explicit": [
        {"id": "JewelMod", "stats": {"speed": 2}}, {"id": "Nope", "stats": {}}]}}, {"x": 0, "baseType": "Other", "rarity": "Rare"}]}
    out, listing = ci.import_jewels(char, Scorer, Names)
    assert out == [{"node": 222, "base_id": "Metadata/Items/Jewels/Test", "rarity": "Rare", "mods": [{"mod_id": "JewelMod", "values": [2]}]}]
    assert listing[0]["unmapped"][0]["mod"] == "Nope" and "0 client jewel bases" in listing[1]["unmapped"][0]["reason"]


def test_passives_keep_ids_and_attribute_choices():
    char = {"passives": {"hashes": [5, 6, 7], "skill_overrides": {"5": {"id": "generic_attribute_strength"},
                                                                  "6": {"id": "generic_attribute_dexterity_"}, "9": {"id": "generic_attribute_intelligence"},
                                                                  "7": {"id": "something_else"}}}}
    assert ci.import_passives(char) == ((5, 6, 7), ((5, "Str"), (6, "Dex")))


def test_groups_apply_catalog_supports_and_explain_the_others():
    char = {"skills": [{"typeLine": "Skill", "inventoryId": "SkillSlots", "properties": [{"name": "Level", "values": [["12", 0]]}],
                        "socketedItems": [gem("Known", 1, True), gem("Known", 3, True), gem("Unknown", 1, True), gem("Nameless", 1, True),
                                          gem("Skill", 1, False)]}]}
    (group,) = ci.import_groups(char, Scorer, Names)
    assert group["supports"] == [("SupportKnownPlayer", 1)] and group["level"] == 12 and group["effect_ids"] == ["SkillPlayer"]
    reasons = {r["gem"]: r["reason"] for r in group["refused"]}
    assert "not at level 3" in reasons["Known"] or any("not at level 3" in r["reason"] for r in group["refused"])
    assert "some_stat=4, other_stat=9" in reasons["Unknown"] and "0 client support effects" in reasons["Nameless"]
    assert "active skill gem" in reasons["Skill"]
