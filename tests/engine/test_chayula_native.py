"""Native static transport only. No live patch assertion."""
import pytest

from p02_t05_fixtures import naming_from_document
from pob2opt.chayula import roundtrip as rt
from pob2opt.evaluation import import_build


@pytest.mark.engine
def test_chayula_fresh_native(pob_root, blank_build):
    rt.require_pin(pob_root)
    nodes = blank_build.call("search_nodes", {"text":"projectile damage", "limit":5})
    blank_build.call("alloc_nodes", {"ids":[n["id"] for n in nodes[:2]]})
    raw = "\n".join(("Rarity: RARE", "Fixture Quarterstaff", "Long Quarterstaff",
                     "Item Level: 80", "Quality: 20", "LevelReq: 60", "Implicits: 0",
                     "Adds 60 to 90 Physical Damage"))
    blank_build.call("equip_item", {"raw":raw, "slot":"Weapon 1"})
    xml = blank_build.call("save_build_xml")["xml"]
    naming = naming_from_document(xml)
    original = import_build(xml, naming, record_id="fixture",
                            created_at="1970-01-01T00:00:00Z", catalog_hash="e"*64)
    exported, restored, state = rt.inspect_native(
        pob_root, original.build, original.items, naming, xml)
    assert "Adds 60 to 90 Physical Damage" in exported
    assert state["items"] and state["allocatedNodes"] and state["pools"]
    assert restored.build.build_hash == original.build.build_hash
