"""Giant's Blood legality rows for the keystone oracle (#276), dev only.

PoB side: scripts/pob_keystone_runner.lua with a `legality` field (the main hand worn in Weapon 1, then
ItemsTab:IsItemValidForSlot for the off-hand item and the attribute requirements PoB reads for the worn weapons).
Engine side: `evaluation.legality.LegalityValidator` over the committed P02 catalog slice and slot probe, with the Giant's Blood
node added to the slice (the slice holds no keystone). A pairing is valid in PoB when the engine says LEGAL for the hands check.
A requirement of n is met at n and not met at n - 1 in the engine's item requirement check.
PoB is an oracle here only.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import legality_fixtures as fx  # noqa: E402
from pob2opt.catalog import ExportRequest, MappingCatalogReader, PobCatalogProvider  # noqa: E402
from pob2opt.catalog.sources import citations_from_payload  # noqa: E402
from pob2opt.domain.enums import Legality  # noqa: E402
from pob2opt.evaluation.legality import CHECK_HANDS, LegalityValidator  # noqa: E402

SLICE = ROOT / "docs/evidence/P02/catalog-rows-slice.json"
PROBE = ROOT / "docs/evidence/P02-T03.1/slot-acceptance.json"
GIANTS_BLOOD_GRAPH_ID = 32349
GB_NODE = {"group": 1, "id": GIANTS_BLOOD_GRAPH_ID, "isAscendancyStart": False, "isJewelSocket": False, "isKeystone": True,
           "isMastery": False, "isNotable": False, "linked": [], "name": "Giant's Blood", "orbit": 0, "orbitIndex": 0,
           "skill": GIANTS_BLOOD_GRAPH_ID, "stats": [], "stringId": "passive_keystone_giants_blood", "type": "Normal"}
# name: (base name, slot of the pairing); every pairing is a main-hand base and an off-hand base.
SLEDGE, CLUB, BUCKLER, STAFF = "Aberrant Sledge", "Akoyan Club", "Aegis Buckler", "Long Quarterstaff"
PAIRS = ((SLEDGE, CLUB), (CLUB, SLEDGE), (CLUB, BUCKLER), (SLEDGE, BUCKLER), (STAFF, BUCKLER))
HOST = ("pob", "mace_strike_phys_pct")
LEVEL = 100
ATTRS = {"Str": "strength", "Dex": "dexterity", "Int": "intelligence"}


def item_text(base):
    return "\n".join(["Rarity: Rare", f"Parity {base}", base, "Quality: 0", "Item Level: 80", "Implicits: 0"])


def variants():
    """[{key, config, keystones, legality}]: each pairing without and with the keystone."""
    out = []
    for main, off in PAIRS:
        for config, keystones in (("baseline", []), ("keystone_giants_blood", ["keystone_giants_blood"])):
            out.append({"key": ["legality", f"{main}+{off}"], "config": config, "keystones": keystones,
                        "legality": {"main": main, "off": off}})
    return out


def export():
    rows = json.loads(SLICE.read_text(encoding="utf-8"))
    rows["tables"]["passive_nodes"] = [*rows["tables"]["passive_nodes"], GB_NODE]
    rule_sources = dict(rows["rule_sources"])
    rule_sources["slotAcceptance"] = json.loads(PROBE.read_text(encoding="utf-8"))["slotAcceptance"]
    provider = PobCatalogProvider(
        MappingCatalogReader(rows["tables"], rule_sources, source=str(SLICE)),
        citations=citations_from_payload(rows["citations"]), pob_commit=rows["pob_commit"],
        pob_dirty_hash=rows["pob_dirty_hash"], fixtures=fx.NO_FIXTURES, clock=lambda: "2026-10-18T00:00:00Z")
    return provider.export(ExportRequest())


def validate(exp, equipment, allocated, measured=None):
    items = {h: fx.make_item(h, {"catalog_hash": exp.catalog.catalog_hash, "base_id": base, "display_name": h,
                                 "requirements": {"level": 1}, "rarity": "rare", "source_document_id": "source/oracle"})
             for h, (slot, base) in equipment.items()}
    build = fx.make_build({"class_id": "poe2/classes/8", "level": LEVEL, "allocated": list(allocated),
                           "equipment": {slot: {"item": h} for h, (slot, base) in equipment.items()}},
                          catalog_hash=exp.catalog.catalog_hash)
    return LegalityValidator(catalog=exp.catalog, items=items, measured=fx.make_measured(measured)).validate(build, exp.profile)


def requirement_met(exp, slot, base, allocated, attr, value):
    """True when the engine finds the attribute requirement of the item met at `value` (the other attributes are ample)."""
    measured = {name: 10000 for name in ATTRS.values()}
    measured[ATTRS[attr]] = value
    report = validate(exp, {"item": (slot, base)}, allocated, measured)
    return "item_attribute_requirement_not_met" not in report.violation_codes


def rows_for(variant, pob, exp, baseline=None):
    """The comparison row of one legality variant against its saved PoB result. `baseline` is the PoB result of the same pairing
    without the keystone: the requirement of a shield is compared with it (the keystone does not triple it), because the
    committed catalog slice predates the PoB checkout and lists another base requirement for the shield."""
    main, off = variant["legality"]["main"], variant["legality"]["off"]
    allocated = ("poe2/passive_nodes/%d" % GIANTS_BLOOD_GRAPH_ID,) if variant["keystones"] else ()
    row = {"scenario": "/".join(variant["key"]), "config": variant["config"], "fields": [], "notes": []}
    report = validate(exp, {"main": ("Weapon 1", main), "off": ("Weapon 2", off)}, allocated)
    decision = report.decision(CHECK_HANDS)
    row["rule"] = "legality/off-hand"
    row["fields"].append(["OffHandValid", pob["valid"], decision is Legality.LEGAL, pob["valid"] == (decision is Legality.LEGAL)
                          and decision is not Legality.UNKNOWN])
    for key, need in sorted(pob["req"].items()):
        attr, slot = key.split("RequirementsOn")
        base = main if slot == "Weapon 1" else off
        if need == 0 or slot not in ("Weapon 1", "Weapon 2"):
            continue
        if base == BUCKLER:
            same = baseline is not None and baseline["req"].get(key) == need
            row["fields"].append([f"{attr} requirement on {slot} (a shield) is not tripled", True, same, same])
            continue
        met = requirement_met(exp, slot, base, allocated, attr, int(need))
        below = requirement_met(exp, slot, base, allocated, attr, int(need) - 1)
        row["fields"].append([f"{attr} requirement on {slot} met at {int(need)}", True, met, met])
        row["fields"].append([f"{attr} requirement on {slot} not met at {int(need) - 1}", True, not below, not below])
    row["status"] = "ok" if all(f[3] for f in row["fields"]) else "mismatch"
    return row
