"""P02-T03.1 offline lane: slot rules from the engine's slot acceptance probe.

The probe is the capture in `docs/evidence/P02-T03.1/slot-acceptance.json`,
read out of the pinned engine by `scripts/p02_t03_1_slot_rules.py`. It is
replayed here through the real P02-T02 exporter over the committed P02 row
slice, so the rules under test come from the catalog code, not from this
file. The expected categories were read from the engine's
`ItemsTab:IsItemValidForSlot` by hand; the engine lane
(`tests/engine/test_p02_t03_1_slot_rules_engine.py`) checks real items.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

import legality_fixtures as fixtures
from pob2opt.catalog import (ExportRequest, MappingCatalogReader,
                             PobCatalogProvider)
from pob2opt.catalog.slotrules import accepts, base_category, read_acceptance
from pob2opt.catalog.sources import citations_from_payload
from pob2opt.domain.absent import Absent
from pob2opt.domain.codec import from_jsonable, to_jsonable
from pob2opt.domain.enums import GapSeverity, Legality
from pob2opt.domain.validation import RecordIndex, validate_record
from pob2opt.evaluation.legality import (CHECK_HANDS, CHECK_SLOTS,
                                         LegalityValidator)
from pob2opt.evaluation.legality.gaps import (T02_SLOT_CATEGORIES,
                                              T031_OFF_HAND_FLAGS)

REPO_ROOT = Path(__file__).resolve().parents[2]
SLICE = REPO_ROOT / "docs" / "evidence" / "P02" / "catalog-rows-slice.json"
PROBE = REPO_ROOT / "docs" / "evidence" / "P02-T03.1" / "slot-acceptance.json"
S = "poe2/slots/"
GAP_PARTIAL = "gap/p02-t03.1/slot-partial-categories"
GAP_RARITY = "gap/p02-t03.1/slot-rarity-partial"
GAP_MIXED = "gap/p02-t03.1/off-hand-mixed-main-hand"
GAP_FAILED = "gap/p02-t03.1/slot-probe-failures"


#: The engine's Diamond jewel base row, added to the slice so a jewel can be
#: placed; the slice keeps no jewel base.
DIAMOND = {"armour": [], "flask": [], "hidden": False, "implicit": None,
           "name": "Diamond", "req": [], "tags": ["default", "jewel"],
           "type": "Jewel", "weapon": []}


#: The Giant's Blood keystone node (client id and graph id), added to the slice (#276); the slice keeps no such node.
GIANTS_BLOOD = {"group": 1, "id": 32349, "isAscendancyStart": False, "isJewelSocket": False, "isKeystone": True,
                "isMastery": False, "isNotable": False, "linked": [], "name": "Giant's Blood", "orbit": 0,
                "orbitIndex": 0, "skill": 32349, "stats": [], "stringId": "passive_keystone_giants_blood",
                "type": "Normal"}
GB_NODE = "poe2/passive_nodes/32349"


def _export(slot_acceptance):
    rows = json.loads(SLICE.read_text(encoding="utf-8"))
    rows["tables"]["item_bases"] = [*rows["tables"]["item_bases"], DIAMOND]
    rows["tables"]["passive_nodes"] = [*rows["tables"]["passive_nodes"], GIANTS_BLOOD]
    rule_sources = dict(rows["rule_sources"])
    rule_sources.pop("slotAcceptance", None)
    if slot_acceptance is not None:
        rule_sources["slotAcceptance"] = slot_acceptance
    provider = PobCatalogProvider(
        MappingCatalogReader(rows["tables"], rule_sources, source=str(SLICE)),
        citations=citations_from_payload(rows["citations"]),
        pob_commit=rows["pob_commit"], pob_dirty_hash=rows["pob_dirty_hash"],
        fixtures={"fixture_set_version": 0, "recorded_from": {}, "fixtures": []},
        clock=lambda: "2026-10-18T00:00:00Z")
    return provider.export(ExportRequest())


@pytest.fixture(scope="module")
def probe():
    return json.loads(PROBE.read_text(encoding="utf-8"))["slotAcceptance"]


@pytest.fixture(scope="module")
def probed(probe):
    return _export(probe)


def _slots(export):
    return {r.slot_id: r.accepted_base_categories
            for r in export.profile.character_rules.slots}


def _off_hand(export, main, flag="none", off="Weapon 2"):
    rules = [r for r in export.profile.character_rules.weapon_sets.off_hand_rules
             if r.off_hand_slot_id == S + off and r.main_hand_category == main
             and r.required_flag == flag]
    assert len(rules) == 1, (main, flag, off)
    return rules[0].accepted_base_categories


# ------------------------------------------------------------ category key

def test_base_category_includes_the_subtype_only_when_there_is_one():
    assert base_category({"type": "Flask", "subType": "Life"}) == "Flask/Life"
    assert base_category({"type": "Ring"}) == "Ring"
    assert base_category({"type": "Ring", "subType": None}) == "Ring"
    assert base_category({}) is None and base_category(None) is None
    assert accepts(["Flask/Life"], {"type": "Flask", "subType": "Life"})
    assert not accepts(["Flask/Life"], {"type": "Flask", "subType": "Mana"})
    # A bare type does not widen to its subtypes.
    assert not accepts(["Flask"], {"type": "Flask", "subType": "Mana"})


# ------------------------------------------------------- the real capture

def test_the_capture_comes_from_a_clean_pinned_checkout():
    capture = json.loads(PROBE.read_text(encoding="utf-8"))
    assert capture["pob_commit"].startswith("ce566eac")
    assert capture["pob_dirty_hash"] is None
    acceptance = read_acceptance(capture["slotAcceptance"])
    assert acceptance.probe_count > 1000 and not acceptance.probe_failures


def test_probed_profile_closes_the_p02_slot_category_gap(probed):
    ids = {gap.gap_id for gap in probed.gaps}
    assert T02_SLOT_CATEGORIES not in ids
    assert T02_SLOT_CATEGORIES not in \
        probed.profile.character_rules.missing_rule_gap_ids
    assert not probed.validation_errors


def test_positive_and_negative_slot_categories(probed):
    slots = _slots(probed)
    assert slots[S + "Ring 1"] == slots[S + "Ring 2"] == slots[S + "Ring 3"] \
        == ["Ring"]
    assert slots[S + "Amulet"] == ["Amulet"]
    assert slots[S + "Belt"] == ["Belt"]
    assert slots[S + "Flask 1"] == ["Flask/Life"]
    assert slots[S + "Flask 2"] == ["Flask/Mana"]
    assert slots[S + "Charm 1"] == ["Charm"]
    assert slots[S + "Arm 1"] == ["Transcendent Limb/Transcendent Arm"]
    assert slots[S + "Leg 2"] == ["Transcendent Limb/Transcendent Leg"]
    assert "Body Armour/Armour/Energy Shield" in slots[S + "Body Armour"]
    assert all(c.startswith("Helmet") for c in slots[S + "Helmet"])
    weapon = slots[S + "Weapon 1"]
    assert {"Staff/Warstaff", "Bow", "Two Hand Mace", "Talisman"} <= set(weapon)
    assert not {"Shield/Evasion", "Focus", "Quiver", "Ring"} & set(weapon)
    assert slots[S + "Weapon 1 Swap"] == weapon
    off = slots[S + "Weapon 2"]
    assert {"Shield/Evasion", "Focus", "Quiver", "One Hand Mace"} <= set(off)
    # The engine never lets a spear, staff or bow into the off hand.
    assert not {"Spear", "Staff/Warstaff", "Staff", "Bow"} & set(off)
    assert "Ring" not in slots[S + "Amulet"]


def test_tree_jewel_sockets_accept_jewels_and_item_sockets_stay_conditional(
        probed):
    slots = _slots(probed)
    tree = [k for k in slots if k.startswith(S + "Jewel ")]
    assert tree and all("Jewel" in slots[k] for k in tree)
    item_sockets = [k for k in slots if "Jewel Socket" in k]
    assert len(item_sockets) == 72
    assert all(slots[k] == [] for k in item_sockets)
    gap = [g for g in probed.gaps
           if g.gap_id == "gap/p02-t03.1/socketed-item-jewel-slots"]
    assert gap and gap[0].severity is GapSeverity.RANKING_SENSITIVE
    assert "Helmet Jewel Socket 1" in gap[0].explanation


def test_off_hand_rules_follow_the_main_hand(probed):
    assert _off_hand(probed, "Staff/Warstaff") == []
    assert _off_hand(probed, "Two Hand Mace") == []
    assert _off_hand(probed, "Bow") == ["Quiver"]
    one_hand = _off_hand(probed, "One Hand Mace")
    assert "Shield/Evasion" in one_hand and "Quiver" not in one_hand
    assert "Shield/Evasion" in _off_hand(probed, "Unarmed")
    assert "Two Hand Mace" not in _off_hand(probed, "Unarmed")
    # Keystone flags, as the engine reads them.
    assert "Shield/Evasion" in _off_hand(probed, "Two Hand Mace", "GiantsBlood")
    assert "Two Hand Mace" in _off_hand(probed, "One Hand Mace", "GiantsBlood")
    assert _off_hand(probed, "Staff/Warstaff", "InstrumentsOfPower") == ["Focus"]
    assert _off_hand(probed, "Talisman", "LordOfTheWilds") == ["Sceptre"]
    assert _off_hand(probed, "Staff/Warstaff", off="Weapon 2 Swap") == []


def test_profile_with_off_hand_rules_round_trips_and_validates(probed):
    profile = probed.profile
    data = to_jsonable(profile)
    assert data["character_rules"]["weapon_sets"]["off_hand_rules"]
    assert from_jsonable(type(profile), data) == profile
    index = RecordIndex.from_records(probed.records)
    assert validate_record(profile, index=index).ok


# ------------------------------------------------------- refusal paths

def test_without_the_probe_the_original_gap_and_empty_rules_remain():
    export = _export(None)
    assert all(not r.accepted_base_categories
               for r in export.profile.character_rules.slots)
    assert T02_SLOT_CATEGORIES in {g.gap_id for g in export.gaps}
    assert isinstance(export.profile.character_rules.weapon_sets.off_hand_rules,
                      Absent)


def test_a_partially_accepted_category_is_not_widened(probe):
    probe = copy.deepcopy(probe)
    for row in probe["slots"]:
        if row["slot"] == "Amulet":
            row["categories"]["Amulet"]["accepted"] -= 1
    export = _export(probe)
    assert _slots(export)[S + "Amulet"] == []
    gap = [g for g in export.gaps
           if g.gap_id == "gap/p02-t03.1/slot-partial-categories"]
    assert gap and "Amulet" in gap[0].explanation
    assert gap[0].severity is GapSeverity.BLOCKING


def test_a_main_hand_category_with_mixed_results_gets_an_undecided_rule(probe):
    probe = copy.deepcopy(probe)
    for row in probe["offHand"]:
        if row["mainCategory"] == "Bow" and row["flag"] == "none":
            row["variants"] = 2
            row["categories"] = None
    export = _export(probe)
    rules = [r for r in export.profile.character_rules.weapon_sets.off_hand_rules
             if r.main_hand_category == "Bow" and r.required_flag == "none"]
    assert rules and all(r.undecided is True and r.accepted_base_categories == []
                         for r in rules)
    assert all(GAP_MIXED in r.gap_ids for r in rules)
    assert GAP_MIXED in {g.gap_id for g in export.gaps}


# ------------------------------------------------------- legality

def _item(export, item_hash, base, rarity="rare", modifiers=()):
    return fixtures.make_item(item_hash, {
        "catalog_hash": export.catalog.catalog_hash, "base_id": base,
        "display_name": item_hash, "requirements": {"level": 1},
        "rarity": rarity, "source_document_id": "source/invented", "modifiers": list(modifiers)})


def _validate(export, equipment, rarity=None, allocated=(), measured=None, modifiers=None):
    items = {h: _item(export, h, base, (rarity or {}).get(h, "rare"), (modifiers or {}).get(h, ()))
             for h, (slot, base) in equipment.items()}
    build = fixtures.make_build(
        {"class_id": "poe2/classes/8", "level": 5, "allocated": list(allocated),
         "equipment": {slot: {"item": h}
                       for h, (slot, base) in equipment.items()}},
        catalog_hash=export.catalog.catalog_hash)
    return LegalityValidator(catalog=export.catalog, items=items, measured=fixtures.make_measured(measured)).validate(
        build, export.profile)


def test_a_quarterstaff_in_the_main_hand_is_legal_for_the_slot(probed):
    report = _validate(probed, {"staff": ("Weapon 1", "Long Quarterstaff")})
    assert report.decision(CHECK_SLOTS) is Legality.LEGAL
    assert report.decision(CHECK_HANDS) is Legality.LEGAL


def test_a_ring_in_the_amulet_slot_is_illegal(probed):
    report = _validate(probed, {"ring": ("Amulet", "Amethyst Ring")})
    assert report.decision(CHECK_SLOTS) is Legality.ILLEGAL
    assert "base_category_not_accepted" in report.violation_codes


def test_a_shield_next_to_a_one_hand_mace_is_legal(probed):
    report = _validate(probed, {"club": ("Weapon 1", "Akoyan Club"),
                                "shield": ("Weapon 2", "Aegis Buckler")})
    assert report.decision(CHECK_HANDS) is Legality.LEGAL


def test_a_shield_next_to_a_quarterstaff_is_illegal(probed):
    report = _validate(probed, {"staff": ("Weapon 1", "Long Quarterstaff"),
                                "shield": ("Weapon 2", "Aegis Buckler")})
    assert report.decision(CHECK_HANDS) is Legality.ILLEGAL
    assert "off_hand_not_accepted" in report.violation_codes


def test_a_one_hand_mace_next_to_a_two_hand_mace_is_illegal_without_giants_blood(probed):
    report = _validate(probed, {"maul": ("Weapon 1", "Aberrant Sledge"),
                                "club": ("Weapon 2", "Akoyan Club")})
    assert report.decision(CHECK_HANDS) is Legality.ILLEGAL
    assert "off_hand_not_accepted" in report.violation_codes


def test_a_one_hand_mace_next_to_a_two_hand_mace_is_legal_with_giants_blood(probed):
    report = _validate(probed, {"maul": ("Weapon 1", "Aberrant Sledge"),
                                "club": ("Weapon 2", "Akoyan Club")}, allocated=(GB_NODE,))
    assert report.decision(CHECK_HANDS) is Legality.LEGAL


def test_a_two_hand_mace_in_the_off_hand_is_legal_only_with_giants_blood(probed):
    pair = {"club": ("Weapon 1", "Akoyan Club"), "maul": ("Weapon 2", "Aberrant Sledge")}
    assert _validate(probed, pair).decision(CHECK_HANDS) is Legality.ILLEGAL
    assert _validate(probed, pair, allocated=(GB_NODE,)).decision(CHECK_HANDS) is Legality.LEGAL


def test_giants_blood_state_is_unknown_when_an_allocated_node_is_not_in_the_catalog(probed):
    report = _validate(probed, {"maul": ("Weapon 1", "Aberrant Sledge"), "club": ("Weapon 2", "Akoyan Club")},
                       allocated=("poe2/passive_nodes/999999",))
    assert report.decision(CHECK_HANDS) is Legality.UNKNOWN
    assert "off_hand_needs_keystone" in report.unknown_codes
    assert T031_OFF_HAND_FLAGS in report.cited_gap_ids


def test_giants_blood_from_a_worn_item_counts_and_an_unresolved_item_leaves_the_state_unread(probed):
    pair = {"maul": ("Weapon 1", "Aberrant Sledge"), "club": ("Weapon 2", "Akoyan Club")}
    grants = {"club": [{"text": "Giant's Blood"}]}
    assert _validate(probed, pair, modifiers=grants).decision(CHECK_HANDS) is Legality.LEGAL
    unread = {"club": [{"text": "something", "parse_status": "unresolved"}]}
    report = _validate(probed, pair, modifiers=unread)
    assert report.decision(CHECK_HANDS) is Legality.UNKNOWN and "off_hand_needs_keystone" in report.unknown_codes


def test_a_flag_the_build_does_not_show_stays_unknown(probed):
    # A focus next to a quarterstaff needs Instruments of Power, which is not read from the build.
    report = _validate(probed, {"staff": ("Weapon 1", "Long Quarterstaff"), "focus": ("Weapon 2", "Antler Focus")},
                       allocated=(GB_NODE,))
    assert report.decision(CHECK_HANDS) is Legality.UNKNOWN
    assert "off_hand_needs_keystone" in report.unknown_codes


def test_giants_blood_triples_the_attribute_requirement_of_a_weapon(probed):
    # Aberrant Sledge requires 163 Strength. A weapon is tripled (489), a shield is not.
    weapon = {"maul": ("Weapon 1", "Aberrant Sledge")}
    stat = {"strength": 163, "dexterity": 500, "intelligence": 500}
    code = "item_attribute_requirement_not_met"
    assert code not in _validate(probed, weapon, measured=stat).violation_codes
    assert code in _validate(probed, weapon, allocated=(GB_NODE,), measured=stat).violation_codes
    assert code not in _validate(probed, weapon, allocated=(GB_NODE,), measured={**stat, "strength": 489}).violation_codes
    assert code in _validate(probed, weapon, allocated=(GB_NODE,), measured={**stat, "strength": 488}).violation_codes
    shield = {"shield": ("Weapon 2", "Aegis Buckler")}
    # The P02 slice says Dex 91 (stale; the client AttributeRequirements row is 86). Untripled means exactly the slice value.
    assert code not in _validate(probed, shield, allocated=(GB_NODE,), measured={**stat, "dexterity": 91}).violation_codes
    assert code in _validate(probed, shield, allocated=(GB_NODE,), measured={**stat, "dexterity": 90}).violation_codes


def test_a_focus_with_an_empty_main_hand_is_legal(probed):
    report = _validate(probed, {"focus": ("Weapon 2", "Antler Focus")})
    assert report.decision(CHECK_HANDS) is Legality.LEGAL
    assert report.decision(CHECK_SLOTS) is Legality.LEGAL


def test_a_jewel_socket_on_an_item_stays_unknown_and_cites_its_gap(probed):
    report = _validate(probed, {"ring": ("Helmet Jewel Socket 1",
                                         "Amethyst Ring")})
    assert "slot_base_category_undecidable" in report.unknown_codes
    assert "gap/p02-t03.1/socketed-item-jewel-slots" in report.cited_gap_ids
    assert T02_SLOT_CATEGORIES not in report.cited_gap_ids


# ------------------------------------------------------- rarity conditions

def _refusing(export):
    return sorted(r.slot_id for r in export.profile.character_rules.slots
                  if r.refused_rarities)


def test_some_tree_sockets_refuse_unique_and_relic_jewels(probed):
    refusing = _refusing(probed)
    assert refusing and all(s.startswith(S + "Jewel ") for s in refusing)
    rules = {r.slot_id: r for r in probed.profile.character_rules.slots}
    assert all(rules[s].refused_rarities == ["relic", "unique"]
               for s in refusing)
    assert rules[S + "Jewel 21984"].refused_rarities == []
    assert rules[S + "Ring 1"].refused_rarities == []
    assert "gap/p02-t03.1/slot-rarity-partial" not in {
        g.gap_id for g in probed.gaps}


def test_a_unique_jewel_in_a_refusing_socket_is_illegal(probed):
    socket = _refusing(probed)[0][len(S):]
    unique = _validate(probed, {"jewel": (socket, "Diamond")},
                       rarity={"jewel": "unique"})
    assert unique.decision(CHECK_SLOTS) is Legality.ILLEGAL
    assert "rarity_not_accepted" in unique.violation_codes
    rare = _validate(probed, {"jewel": (socket, "Diamond")})
    assert rare.decision(CHECK_SLOTS) is Legality.LEGAL
    elsewhere = _validate(probed, {"jewel": ("Jewel 21984", "Diamond")},
                          rarity={"jewel": "unique"})
    assert elsewhere.decision(CHECK_SLOTS) is Legality.LEGAL


def test_a_pool_keeps_unique_jewels_out_of_refusing_sockets(probed):
    from pob2opt.market.pools import build_pool
    unique = _item(probed, "u" * 64, "poe2/item_bases/Diamond", "unique")
    rare = _item(probed, "r" * 64, "poe2/item_bases/Diamond", "rare")
    pool = build_pool(catalog=probed.catalog, profile=probed.profile,
                      items=[unique, rare], created_at="2026-10-18T00:00:00Z")
    by_slot = {s.slot_id: {c.item_hash for c in s.candidates}
               for s in pool.slots}
    socket = _refusing(probed)[0]
    assert by_slot[socket] == {"r" * 64}
    assert by_slot[S + "Jewel 21984"] == {"u" * 64, "r" * 64}
    assert by_slot[S + "Ring 1"] == set()


def test_a_rarity_refused_for_only_some_categories_is_a_gap(probe):
    probe = copy.deepcopy(probe)
    for row in probe["slots"]:
        if row["slot"] == "Weapon 1":
            row["byRarity"]["unique"].pop("Bow")
    export = _export(probe)
    rules = {r.slot_id: r for r in export.profile.character_rules.slots}
    assert rules[S + "Weapon 1"].refused_rarities == []
    gap = [g for g in export.gaps
           if g.gap_id == "gap/p02-t03.1/slot-rarity-partial"]
    assert gap and "Weapon 1" in gap[0].explanation


def test_a_stat_known_partial_ring_is_placed_and_marked(probed):
    """Parser `.6`: the stats are known, only the affix is not."""
    from pob2opt.market.pools import (EXPLORATORY, STAT_KNOWN_PARTIAL,
                                      build_pool)
    from pob2opt.domain.enums import RecordParseStatus

    def ring(name, status):
        item = fixtures.make_item(name * 64, {
            "catalog_hash": probed.catalog.catalog_hash,
            "base_id": "poe2/item_bases/Amethyst Ring", "rarity": "rare",
            "modifiers": [{"text": "+56% to Fire Resistance",
                           "parse_status": status}],
            "parse_status": "partial"})
        return item
    known, unknown = ring("k", "stat_resolved"), ring("u", "unresolved")
    pool = build_pool(catalog=probed.catalog, profile=probed.profile,
                      items=[known, unknown], created_at="2026-10-18T00:00:00Z")
    (slot,) = [s for s in pool.slots if s.slot_id == S + "Ring 1"]
    assert [(c.item_hash, c.retained_for) for c in slot.candidates] == [
        (known.item_hash, ["sample", EXPLORATORY, STAT_KNOWN_PARTIAL])]
    assert slot.status.value == "exploratory_only"
    assert slot.partial_count == 1
    assert known.parse_status is RecordParseStatus.PARTIAL


# ------------------------------------------- PR #22 review R8 regressions
#
# The reviewer's probes (docs/evidence/PR-18-22/slot_probes.py): a rule the
# engine probe leaves undecided must reach legality and the pool as unknown
# and exploratory, citing its gap; unaffected combinations keep definite
# answers. All of these fail on 2f9a9f7.

BOW = "Adherent Bow"


def _mutated(probe, slot, change):
    probe = copy.deepcopy(probe)
    for row in probe["slots"]:
        if row["slot"] == slot:
            change(row)
    return _export(probe)


def _pool(export, *items):
    from pob2opt.market.pools import build_pool
    return build_pool(catalog=export.catalog, profile=export.profile,
                      items=list(items), gaps=export.gaps,
                      created_at="2026-10-19T00:00:00Z")


def _pool_item(export, name, base, rarity="rare"):
    return _item(export, name * 64, "poe2/item_bases/" + base, rarity)


def test_r8_a_rarity_undecided_category_is_unknown_not_legal(probe):
    export = _mutated(probe, "Weapon 1",
                      lambda row: row["byRarity"]["unique"].pop("Bow"))
    rule = {r.slot_id: r for r in export.profile.character_rules.slots}[
        S + "Weapon 1"]
    assert rule.undecided_rarities == {"unique": ["Bow"]}
    assert GAP_RARITY in rule.gap_ids
    unique = _validate(export, {"bow": ("Weapon 1", BOW)},
                       rarity={"bow": "unique"})
    assert unique.decision(CHECK_SLOTS) is Legality.UNKNOWN
    assert "slot_rule_undecided" in unique.unknown_codes
    assert GAP_RARITY in unique.cited_gap_ids
    # Unaffected combinations keep definite answers.
    assert _validate(export, {"bow": ("Weapon 1", BOW)}).decision(
        CHECK_SLOTS) is Legality.LEGAL
    assert _validate(export, {"staff": ("Weapon 1", "Long Quarterstaff")},
                     rarity={"staff": "unique"}).decision(
        CHECK_SLOTS) is Legality.LEGAL
    assert _validate(export, {"ring": ("Weapon 1", "Amethyst Ring")},
                     rarity={"ring": "unique"}).decision(
        CHECK_SLOTS) is Legality.ILLEGAL


def test_r8_a_partially_accepted_category_is_unknown_not_illegal(probe):
    export = _mutated(probe, "Weapon 1", lambda row: row["categories"]["Bow"]
                      .__setitem__("accepted", 1))
    report = _validate(export, {"bow": ("Weapon 1", BOW)})
    assert report.decision(CHECK_SLOTS) is Legality.UNKNOWN
    assert "base_category_not_accepted" not in report.violation_codes
    assert GAP_PARTIAL in report.cited_gap_ids
    assert _validate(export, {"ring": ("Weapon 1", "Amethyst Ring")}).decision(
        CHECK_SLOTS) is Legality.ILLEGAL
    assert _validate(export, {"staff": ("Weapon 1", "Long Quarterstaff")}
                     ).decision(CHECK_SLOTS) is Legality.LEGAL


def test_r8_undecided_items_are_exploratory_pool_candidates(probe):
    from pob2opt.market.pools import (EXPLORATORY, SLOT_RULE_UNDECIDED,
                                      pool_report)
    export = _mutated(probe, "Weapon 1",
                      lambda row: row["byRarity"]["unique"].pop("Bow"))
    bow = _pool_item(export, "b", BOW, "unique")
    staff = _pool_item(export, "s", "Long Quarterstaff", "unique")
    pool = _pool(export, bow, staff)
    (slot,) = [s for s in pool.slots if s.slot_id == S + "Weapon 1"]
    marks = {c.item_hash: c.retained_for for c in slot.candidates}
    assert marks[bow.item_hash][-2:] == [EXPLORATORY, SLOT_RULE_UNDECIDED]
    assert EXPLORATORY not in marks[staff.item_hash]
    assert slot.status.value == "populated"
    assert GAP_RARITY in pool.gap_ids
    report = pool_report(pool)
    counts = report["slots"][S + "Weapon 1"]
    assert (counts["complete_candidates"], counts["exploratory_candidates"]) \
        == (1, 1)
    only_bow = _pool(export, bow)
    (slot,) = [s for s in only_bow.slots if s.slot_id == S + "Weapon 1"]
    assert slot.status.value == "exploratory_only"
    report = pool_report(only_bow)
    assert S + "Weapon 1" in report["exploratory_only_slots"]
    assert S + "Weapon 1" not in report["populated_slots"]


def test_r8_a_mixed_off_hand_context_is_unknown(probe):
    probe = copy.deepcopy(probe)
    for row in probe["offHand"]:
        if (row["offSlot"], row["mainCategory"], row["flag"]) == (
                "Weapon 2", "Bow", "none"):
            row["variants"], row["categories"], row["byRarity"] = 2, None, None
    export = _export(probe)
    report = _validate(export, {"bow": ("Weapon 1", BOW),
                                "shield": ("Weapon 2", "Aegis Buckler")})
    assert report.decision(CHECK_HANDS) is Legality.UNKNOWN
    assert "off_hand_rule_undecided" in report.unknown_codes
    assert GAP_MIXED in report.cited_gap_ids
    # A definite context elsewhere still decides.
    report = _validate(export, {"staff": ("Weapon 1", "Long Quarterstaff"),
                                "shield": ("Weapon 2", "Aegis Buckler")})
    assert report.decision(CHECK_HANDS) is Legality.ILLEGAL


def test_r8_a_partial_off_hand_context_is_unknown(probe):
    probe = copy.deepcopy(probe)
    for row in probe["offHand"]:
        if (row["offSlot"], row["mainCategory"], row["flag"]) == (
                "Weapon 2", "One Hand Mace", "none"):
            row["categories"]["Shield/Evasion"]["accepted"] = 1
    export = _export(probe)
    report = _validate(export, {"club": ("Weapon 1", "Akoyan Club"),
                                "shield": ("Weapon 2", "Aegis Buckler")})
    assert report.decision(CHECK_HANDS) is Legality.UNKNOWN
    assert GAP_PARTIAL in report.cited_gap_ids
    report = _validate(export, {"club": ("Weapon 1", "Akoyan Club"),
                                "focus": ("Weapon 2", "Antler Focus")})
    assert report.decision(CHECK_HANDS) is Legality.LEGAL


def test_r8_a_probe_failure_leaves_that_base_undecided(probe):
    probe = copy.deepcopy(probe)
    probe["probeFailures"] = ["normal:" + BOW]
    export = _export(probe)
    assert GAP_FAILED in {g.gap_id for g in export.gaps}
    report = _validate(export, {"bow": ("Weapon 1", BOW)})
    assert report.decision(CHECK_SLOTS) is Legality.UNKNOWN
    assert GAP_FAILED in report.cited_gap_ids
    other = _validate(export, {"staff": ("Weapon 1", "Long Quarterstaff")})
    assert other.decision(CHECK_SLOTS) is Legality.LEGAL
    elsewhere = _validate(export, {"bow": ("Amulet", BOW)})
    assert elsewhere.decision(CHECK_SLOTS) is Legality.UNKNOWN


# ------------------------------------- PR #19-22 re-review F2 regressions
#
# Both directions of a rarity difference leave the special-rarity item
# undecided; an unaffected normal refusal stays refused. Fail on c04d1c5.

def _rarity_case(probe, change):
    from pob2opt.market.pools import EXPLORATORY, SLOT_RULE_UNDECIDED
    export = _mutated(probe, "Weapon 1", change)
    report = _validate(export, {"bow": ("Weapon 1", BOW)},
                       rarity={"bow": "unique"})
    pool = _pool(export, _pool_item(export, "u", BOW, "unique"))
    (slot,) = [s for s in pool.slots if s.slot_id == S + "Weapon 1"]
    return export, report, slot, EXPLORATORY, SLOT_RULE_UNDECIDED


def test_f2_normal_refused_unique_accepted_is_unknown(probe):
    def change(row):
        row["categories"].pop("Bow")
    export, report, slot, exploratory, undecided = _rarity_case(probe, change)
    rule = {r.slot_id: r for r in export.profile.character_rules.slots}[
        S + "Weapon 1"]
    assert "Bow" not in rule.accepted_base_categories
    assert "Bow" in rule.undecided_rarities["unique"]
    assert report.decision(CHECK_SLOTS) is Legality.UNKNOWN
    assert "base_category_not_accepted" not in report.violation_codes
    assert GAP_RARITY in report.cited_gap_ids
    (candidate,) = slot.candidates
    assert exploratory in candidate.retained_for
    assert undecided in candidate.retained_for
    # The normal-rarity bow stays refused: the normal probe decided it.
    normal = _validate(export, {"bow": ("Weapon 1", BOW)})
    assert normal.decision(CHECK_SLOTS) is Legality.ILLEGAL
    assert "base_category_not_accepted" in normal.violation_codes


def test_f2_normal_accepted_unique_refused_is_unknown(probe):
    def change(row):
        row["byRarity"]["unique"].pop("Bow")
    export, report, slot, exploratory, undecided = _rarity_case(probe, change)
    assert report.decision(CHECK_SLOTS) is Legality.UNKNOWN
    assert GAP_RARITY in report.cited_gap_ids
    (candidate,) = slot.candidates
    assert exploratory in candidate.retained_for
    assert undecided in candidate.retained_for


def test_f2_an_unaffected_normal_refusal_stays_refused(probe):
    def change(row):
        row["categories"].pop("Bow")
    export = _mutated(probe, "Weapon 1", change)
    for rarity in ("unique", "rare", None):
        spec = {"ring": rarity} if rarity else None
        report = _validate(export, {"ring": ("Weapon 1", "Amethyst Ring")},
                           rarity=spec)
        assert report.decision(CHECK_SLOTS) is Legality.ILLEGAL, rarity
    pool = _pool(export, _pool_item(export, "r", "Amethyst Ring", "unique"))
    (slot,) = [s for s in pool.slots if s.slot_id == S + "Weapon 1"]
    assert slot.candidates == []
