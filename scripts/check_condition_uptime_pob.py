"""Dev-only PoB oracle for the charge inputs of the uptime model (#309): maximum and duration of each charge type.

    python scripts/check_condition_uptime_pob.py --install <PoE2 Steam dir> --tools <client tools> \
        [--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob FILE | --pob-results FILE] [--json FILE]

Engine side: `combat.uptime.charge_state` on the same stat ids and values and the charge sources snapshot. The base duration is not in the client, so the engine is given PoB's own base (read from PoB with
no node allocated) as the declared scenario value; the check is then that the maximum and the duration increases compose the
way PoB's do. PoB rounds the duration down to whole seconds, the engine does not: duration agrees when floor(engine) == PoB.
PoB computes no charge uptime, so the distribution and the condition uptimes have no oracle (unit tests give their values).
PoB is a test oracle only and is run through the pob2-mcp engine class, never the MCP server.
"""
import argparse
import json
import math
import os
import sys
from pathlib import Path

from pob2opt.catalog import charge_sources
from pob2opt.combat import uptime as up

DOC = """<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
	<Build ascendClassName="None" characterLevelAutoMode="false" className="Monk" level="90" mainSocketGroup="1" targetVersion="0_1" viewMode="TREE">
		<Buffs buffList="" combatList="" curseList=""/>
	</Build>
	<Skills activeSkillSet="1" defaultGemLevel="normalMaximum" defaultGemQuality="nil" showLegacyGems="false" showSupportGemTypes="ALL" sortGemsByDPS="true" sortGemsByDPSField="CombinedDPS" matchGemLevelToCharacterLevel="false" activeSkillSetId="1">
		<SkillSet id="1"/>
	</Skills>
	<Tree activeSpec="1">
		<Spec ascendClassId="0" ascendancyInternalId="" classId="10" classInternalId="10" masteryEffects="" nodes="{nodes}" secondaryAscendClassId="nil" treeVersion="0_5">
			<Sockets/>
			<Overrides>
				<AttributeOverride dexNodes="" intNodes="" strNodes=""/>
			</Overrides>
		</Spec>
	</Tree>
	<Items activeItemSet="1" showStatDifferences="true" useSecondWeaponSet="nil">
		<ItemSet id="1" useSecondWeaponSet="false"/>
	</Items>
	<Config/>
</PathOfBuilding2>
"""
# Variants are lists of client stat ids with values, worn as the explicit mods of one amulet in PoB and fed as raw stats to the
# engine. (The passive tree of PoB lacks some client nodes, so nodes are not used.)
LINES = {"max_power_charges": "{:+d} to Maximum Power Charges", "max_frenzy_charges": "{:+d} to Maximum Frenzy Charges",
         "max_endurance_charges": "{:+d} to Maximum Endurance Charges",
         "power_charge_duration_+%": "{}% increased Power Charge Duration",
         "endurance_charge_duration_+%": "{}% increased Endurance Charge Duration",
         "base_frenzy_charge_duration_+%": "{}% increased Frenzy Charge Duration",
         "charge_duration_+%": "{}% increased Charge Duration"}
VARIANTS = (
    ("none", ()),
    ("power_max", (("max_power_charges", 1),)),
    ("power_duration", (("power_charge_duration_+%", 20), ("power_charge_duration_+%", 40))),
    ("power_max_duration_and_all", (("max_power_charges", 2), ("power_charge_duration_+%", 20), ("charge_duration_+%", 15))),
    ("frenzy_max", (("max_frenzy_charges", 1),)),
    ("frenzy_duration", (("base_frenzy_charge_duration_+%", 20), ("base_frenzy_charge_duration_+%", 25))),
    ("endurance_max", (("max_endurance_charges", 2),)),
    ("endurance_duration", (("endurance_charge_duration_+%", 20), ("endurance_charge_duration_+%", 30))),
    ("all_charge_duration", (("charge_duration_+%", 15), ("charge_duration_+%", 40))),
    ("mixed", (("max_power_charges", 1), ("max_frenzy_charges", 1), ("max_endurance_charges", 1),
               ("power_charge_duration_+%", 20), ("base_frenzy_charge_duration_+%", 25), ("endurance_charge_duration_+%", 30),
               ("charge_duration_+%", 15))),
)
KEYS = ("PowerChargesMax", "FrenzyChargesMax", "EnduranceChargesMax", "PowerChargesDuration", "FrenzyChargesDuration",
        "EnduranceChargesDuration")


def pob_side(pob_root, mcp):
    sys.path.insert(0, mcp)
    from pob2mcp.engine import Pob2Engine
    engine = Pob2Engine(pob_root)
    out = {}
    for name, nodes in VARIANTS:
        engine.call("load_build_xml", {"xml": DOC.format(nodes=""), "name": name})
        if nodes:
            text = ["Rarity: RARE", "Oracle Amulet", "Lapis Amulet", *(LINES[st].format(v) for st, v in nodes)]
            engine.call("equip_item", {"raw": chr(10).join(text), "slot": "Amulet"})
        stats = engine.call("get_stats", {"all": True})
        out[name] = {k: stats.get(k) for k in KEYS}
    return out


def engine_side(install, tools, base_duration):
    snap = charge_sources.capture(install, tools)
    scenario = up.Scenario(base_duration)
    out = {}
    for name, nodes in VARIANTS:
        stats = [("amulet", st, v) for st, v in nodes]
        row = {}
        for t in up.TYPES:
            st = up.charge_state(t, stats, snap, {}, scenario)
            row[t] = {"maximum": st.maximum, "duration_s": st.duration_s}
        out[name] = row
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--pob-root")
    ap.add_argument("--mcp")
    ap.add_argument("--save-pob")
    ap.add_argument("--pob-results")
    ap.add_argument("--json")
    args = ap.parse_args(argv)
    if args.pob_results:
        pob = json.loads(Path(args.pob_results).read_text(encoding="utf-8"))
    else:
        pob = pob_side(args.pob_root, args.mcp)
        if args.save_pob:
            Path(args.save_pob).write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    base = pob["none"]["PowerChargesDuration"]
    eng = engine_side(args.install.resolve(), args.tools.resolve(), base)
    rows, bad = [], 0
    for name, _ in VARIANTS:
        for t in up.TYPES:
            e, p = eng[name][t], pob[name]
            pmax, pdur = p[f"{t.capitalize()}ChargesMax"], p[f"{t.capitalize()}ChargesDuration"]
            ok = e["maximum"] == pmax and math.floor(e["duration_s"] + 1e-9) == pdur
            bad += not ok
            rows.append({"variant": name, "charge": t, "engine_maximum": e["maximum"], "pob_maximum": pmax,
                         "engine_duration_s": round(e["duration_s"], 6), "pob_duration_s": pdur, "agree": ok})
    for r in rows:
        print(r["variant"], r["charge"], r["engine_maximum"], r["pob_maximum"], r["engine_duration_s"], r["pob_duration_s"],
              "ok" if r["agree"] else "DIFFERENT")
    print(f"{len(rows) - bad} of {len(rows)} rows agree (PoB base duration {base} s)")
    if args.json:
        Path(args.json).write_text(json.dumps({"base_duration_s": base, "rows": rows}, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
