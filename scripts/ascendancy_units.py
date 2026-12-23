"""List every ascendancy notable and keystone stat the engine does not score, with its status, reason and owner issue (#381).

    python scripts/ascendancy_units.py --collection <coverage_map cache>/collection.json [--json FILE] [--md FILE]

The units and statuses are those of `scripts/coverage_map.py` on the same collection (`--cache`). The owner is decided by the stat, not by
the coverage family. Ids only: no client text. A stat no pattern matches is reported and fails the run.
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coverage_map as cm  # noqa: E402

GROUPS = ("ascendancy notable", "keystone")
OPEN = ("missing", "partial", "conditional")
HERE = 381
# (owner issue, reason in our words, pattern): the first match wins.
OWNERS = [(issue, why, re.compile(rx)) for issue, why, rx in (
    (373, "the node grants a skill; its hit, buff or minion is not scored from the node", r"^<grants a skill>$"),
    (377, "display or state text, no combat number of its own", r"^(dummy_|display_|titan_expanded|connected_notables_grant|"
          r"has_ascendancy_assassin_contracts|ascendancy_(disconnected|oracle_can_allocate|enable_fire_djinn|spirit_walker)|head_hunt_|"
          r"is_focused_totem|phylactery_can_only)"),
    (333, "a rule of totems and other deployed skills", r"totem|spawn_defender|ballista|last_tremor|ancestral_bond"),
    (330, "a rule of minions, companions or allies", r"companion|tame_|tamed_|minions_|vivid_stag|bear_|necromantic_talisman|lord_of_the_wilds|nearby_allies|"
          r"allies_in_presence|loyal|your_clone|chayulas_teachings"),
    (372, "block, parry, guard, a barrier, or a shade that takes damage first", r"block|parry|gain_guard|bulwark|shade_takes|sorcery_ward|gemling_barrier"),
    (361, "aftershocks", r"aftershock"),
    (316, "thorns, or deflection that only the opt-in defence stats read", r"thorns|deflection"),
    (375, "Glory, Combo, Infusion, Remnant, Darkness, Valour or feather resource", r"glory|combo|infusion|instilling|remnant|darkness|valour|honourbound|"
          r"feather|demon_form|globe|warband|forge_stack|lava|killstreak|reapers_touch|_ward_|ward_\+|kalguuran|rage|tempest_of|brinerot|shrine"),
    (368, "a rule of curses, hexes, marks or warcries", r"curse|hex|warcr|consuming_mark"),
    (378, "a debuff on the enemy: armour break, exposure, impale, pin, weakness, blind", r"armour_break|overbreak|crushing|sundered|exposure|impale|pin_|can_pin|"
          r"intimidate|weakness|paralysis|heartstopper|immobilis|blind|blood_boil|withering"),
    (315, "a rule of bleeding, poison, ignite or corrupted blood", r"poison|ignite|bleed|corrupted_blood|blood_loss|crimson|unbound_ailment|ailment|chaos_inoculation"),
    (344, "a rule of chill, shock, freeze or electrocute", r"chill|shock|freeze|electrocut|elemental_equilibrium|mana_to_thresholds"),
    (376, "damage gained as extra, converted, or ignoring resistance", r"gain_as|ignore_positive|unholy_might|fire_spells_become|weapon_damage_%_granted"),
    (332, "a rule of flasks and charms", r"flask|charm"),
    (354, "leech, regeneration, recharge or recovery", r"leech|vampirically|regenerat|recover|recharge|zealots|vaal_pact|alternate_es|eternal_youth|emergency_aid|oasis|"
          r"degeneration"),
    (363, "a rule of charges", r"charge|conduit"),
    (329, "a skill triggered by an event", r"trigger|auto_invocation|explode"),
    (361, "projectiles, aftershocks, splash, repeats or skill limits", r"projectile|chain|splash|aftershock|cascade|slam|fissure|repeat|reoccur|echo|skill_limit|"
          r"multishot|detonat|wild_strike|area_of_effect"),
    (345, "stun, slow or crowd control", r"stun|slow|unwavering"),
    (370, "movement while using skills", r"movement"),
    (351, "Spirit, reservation or an aura", r"reservation|spirit|aura|blood_magic"),
    (353, "skill cost, cooldown or cast speed of other skills", r"cost|cooldown|cast_speed"),
    (352, "attribute requirements or which items may be worn", r"requirement|equip|ring_slot|hand_wraps|non_normal_body|hollow_palm|arcane_archery|trarthan|enable_chakras|"
          r"third_weapon_set"),
    (373, "gem quality or levels, or a thrown weapon skill", r"quality|sacrificed_weapon"),
    (380, "a rule of jewels", r"jewel"),
)]
# Open units of this issue, by stat, each with why it is not scored.
OPEN_HERE = {
    "stone_skin": "stacks come from immobilising enemies and hold 20 s; no source of their number in the scorer",
    "kill_enemy_on_hit": "a kill threshold; the scorer has no time to kill",
    "decimating_strike": "removes a random share of life on the opening hit; the scorer has no time to kill",
    "ascendancy_lich_spell_damage": "needs the Energy Shield spent per cast against its recovery",
    "spells_sacrifice": "needs the Energy Shield spent per cast against its recovery",
    "sacrificing_energy": "needs the Energy Shield spent per cast against its recovery",
    "arcane_surge_effect": "needs the mean missing Mana",
    "focus_decay": "Concentration returns only after seconds without losing any; the build is taken to keep hitting",
    "natures_sustenance": "Rage maximum and cost; no Rage timeline",
}


def owner(stat, reason):
    for prefix, why in OPEN_HERE.items():
        if prefix in stat:
            return HERE, why
    for issue, why, rx in OWNERS:
        if rx.search(stat):
            return issue, why
    return HERE, None


def units(collection):
    names = {n["id"]: n["graph_id"] for n in collection["nodes"]}
    out = []
    for u in cm.analyse(collection)["units"]:
        if u["category"] != "passives" or u["group"] not in GROUPS:
            continue
        row = {"graph_id": names[u["entity"]], "node": u["entity"], "group": u["group"], "stat": u["stat"], "status": u["status"]}
        if u["status"] in OPEN:
            issue, why = owner(u["stat"], u["reason"])
            mine = u["reader"].startswith("ascendancy rules")
            row.update(owner=HERE if mine else issue, reason=u["reason"] if mine or (u["status"] == "partial" and u["reader"]) else why)
        else:
            row["reader"] = u["reader"]
        out.append(row)
    return sorted(out, key=lambda r: (r["group"], r["node"], r["stat"]))


def markdown(rows):
    out = ["# Ascendancy notable and keystone stats (#381)", "", "Generated by `scripts/ascendancy_units.py`. Ids only.", ""]
    for group in GROUPS:
        mine = [r for r in rows if r["group"] == group]
        out += [f"## {group}: {len(mine)} units", "", ", ".join(f"{n} {s}" for s, n in sorted(Counter(r["status"] for r in mine).items())), "",
                "| Node | Id | Stat | Status | Owner | Reason |", "|---|---|---|---|---|---|"]
        out += [f"| {r['graph_id']} | {r['node']} | `{r['stat']}` | {r['status']} | #{r['owner']} | {r['reason']} |" for r in mine if "owner" in r] + [""]
    owners = Counter(r["owner"] for r in rows if "owner" in r)
    out += ["## Open units per issue", "", "| Issue | Units |", "|---|---|", *(f"| #{i} | {n} |" for i, n in owners.most_common()), ""]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--collection", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--md", type=Path)
    args = ap.parse_args(argv)
    rows = units(json.loads(args.collection.read_text(encoding="utf-8")))
    for path, text in ((args.json, json.dumps({"schema": "ascendancy-units/1", "units": rows}, indent=1, sort_keys=True) + "\n"), (args.md, markdown(rows))):
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
    lost = sorted({r["stat"] for r in rows if "owner" in r and not r["reason"]})
    print(Counter((r["group"], r["status"]) for r in rows), "\nwithout a reason:", lost)
    return 1 if lost else 0


if __name__ == "__main__":
    sys.exit(main())
