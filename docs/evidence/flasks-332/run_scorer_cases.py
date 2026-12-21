"""Charm resistance cases in PoB at 2e216b1 (test oracle): resistances with charms worn, for the scorer parity check.
Usage: python run_scorer_cases.py <PoB checkout> <out json> (needs pob2-mcp on PYTHONPATH). Never the MCP server."""
import json
import sys
from pob2mcp.engine import Pob2Engine

KEYS = ["FireResist", "ColdResist", "LightningResist", "ChaosResist"]
BELT = "Rarity: MAGIC\nTest Belt\nRawhide Belt\nHas +3 Charm Slots\n"
RING = "Rarity: MAGIC\nTest Ring\nIron Ring\n{}\n"
EFFECT = "Charms applied to you have {}% increased Effect"
CASES = [
    {"name": "none", "charms": []},
    {"name": "ruby", "charms": ["Ruby Charm"]},
    {"name": "sapphire", "charms": ["Sapphire Charm"]},
    {"name": "topaz", "charms": ["Topaz Charm"]},
    {"name": "amethyst", "charms": ["Amethyst Charm"]},
    {"name": "ruby sapphire topaz", "charms": ["Ruby Charm", "Sapphire Charm", "Topaz Charm"]},
    {"name": "ruby effect 20", "charms": ["Ruby Charm"], "effect": 20},
    {"name": "amethyst effect 50", "charms": ["Amethyst Charm"], "effect": 50},
    {"name": "ruby sapphire effect 20", "charms": ["Ruby Charm", "Sapphire Charm"], "effect": 20},
]
e = Pob2Engine(sys.argv[1])
rows = []
for c in CASES:
    e.call("new_build", {})
    e.call("equip_item", {"raw": BELT, "slot": "Belt", "keys": KEYS})
    if c.get("effect"):
        e.call("equip_item", {"raw": RING.format(EFFECT.format(c["effect"])), "slot": "Ring 1", "keys": KEYS})
    out = None
    for n, name in enumerate(c["charms"], 1):
        out = e.call("equip_item", {"raw": f"Rarity: MAGIC\nTest {name}\n{name}\nQuality: 0\n", "slot": f"Charm {n}", "keys": KEYS})
    if out is None:
        out = e.call("equip_item", {"raw": RING.format("+1 to Level of all Skills"), "slot": "Ring 2", "keys": KEYS})
    # a worn charm counts only when its slot is switched on (the build tool's activate box)
    got = e.eval_lua("for n = 1, 3 do local s = build.itemsTab.slots['Charm ' .. n]; if s then s.active = true end end "
                     "build.buildFlag = true; build.calcsTab:BuildOutput(); local o = build.calcsTab.mainOutput; "
                     "return { FireResist = o.FireResist, ColdResist = o.ColdResist, LightningResist = o.LightningResist, "
                     "ChaosResist = o.ChaosResist, CharmLimit = o.CharmLimit, EmptyCharms = o.EmptyCharms }")
    out = {"stats": got}
    rows.append({**c, "stats": out["stats"]})
json.dump(rows, open(sys.argv[2], "w", encoding="utf-8", newline="\n"), indent=1, sort_keys=True)
print(json.dumps(rows[:3]))
