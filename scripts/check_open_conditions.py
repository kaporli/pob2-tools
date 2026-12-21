"""Evidence for the condition wordings that stay open (#357): what the client dump and the executable strings hold for each.

    python scripts/check_open_conditions.py --cache <coverage cache dir> [--dump <dump root>] [--strings <strings.txt>] --json docs/evidence/CONDITIONS-357/open-wordings.json

Reads the coverage collection (`coverage_map.py --cache`), lists every conditional unit's open wordings that are not scopes, and for the
search terms of each (TERMS below) records the hit counts and the first tables of `client_dump.search` and the count of lines of the
executable strings file that contain the term. Nothing is decided here: the reasons are in `docs/specs/condition-derivations.md`.
"""
import argparse
import collections
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import client_dump  # noqa: E402
import coverage_map as cm  # noqa: E402

# open wording (as the engine reads it) -> (search terms, what is missing)
TERMS = {
    "per Charm": (["Charm"], "the worn charm count is in the flask model's report; the condition path does not read it yet"),
    "per allocated Keystone": (["keystone"], "keystone nodes are known to the keystone catalog; the count of allocated ones is not passed to the conditions"),
    "while no Mana is Reserved": (["no_mana_reserved", "mana_reserved"], "reservations are not in the build facts"),
    "per 10 Unreserved Spirit": (["Unreserved Spirit", "spirit_reserved"], "reservations are not in the build facts"),
    "while you have no Life Flask uses left": (["Life Flask"], "needs the flask model's charges consumed over the window"),
    "while missing Runic Ward": (["Runic Ward", "maximum_ward", "base_maximum_ward", "LowWard"], "Ward absorbs only fatal damage and regenerates 5 percent per second (KeywordPopups Ward); Low Ward is 35 percent of the maximum (KeywordPopups LowWard); the Ward pool (base Ward of the worn pieces, `base_maximum_ward`) is not in the defence model"),
    "while on Low Runic Ward": (["LowWard", "Low Ward", "maximum_ward"], "as above: the 35 percent threshold is in the client, the Ward pool is not in the defence model"),
    "while on full Runic Ward": (["Runic Ward", "maximum_ward", "base_maximum_ward"], "as above: the Ward pool is not in the defence model"),
    "per 1% Chance to Block Attack Damage": (["ShieldTypes", "Block"], "the shield base's block chance is not in the armour bases snapshot (ShieldTypes holds it)"),
    "per 5% Chance to Block Attack Damage": (["ShieldTypes", "Block"], "as above"),
    "per 2% Chance to Block Attack Damage": (["ShieldTypes", "Block"], "as above"),
    "per 1% Chance to Block": (["ShieldTypes", "Block"], "as above"),
    "per Overcapped Block chance": (["OvercappedBlock"], "as above; the maximum block comes from the executable (docs/specs/client-executable.md)"),
    "per Grand Spectrum": (["Grand Spectrum"], "jewels with a stackable unique name are not counted"),
    "per Idol in your Equipment": (["Idol"], "socketed augments of the worn items are not in the build facts"),
    "per non-Idol Augment in your Equipment": (["Augment"], "as above"),
    "per Red Socket": (["red socket", "socket colour"], "sockets of the worn items are not in the build facts"),
    "with arrows that Fork": (["Fork"], "scenario state (layout); no stat of the skill says it forks on every use"),
    "per {0} Maximum Life": (["ascendancy_beidats_hand_energy_shield_+_per_X_maximum_life"], "the divisor {0} is a stat value the wording does not carry"),
    "for Enemies": (["for Enemies"], "bare fragment of a stat text the reader cuts short"),
    "for affected targets": (["base_banner_resist_all_elements_%_to_apply"], "scope of a banner"),
    "for Arrows": (["arrow_damage_+%_vs_pierced_targets"], "scope: arrows"),
    "with Weapons": (["global_weapon_physical_damage_+%_per_red_socket_on_item"], "scope: weapons"),
    "for Enemies Ignited by you permanently": (["permanent_fire_damage_+%_per_second_of_ignite_up_to_10%", "Ignite", "permanent"], "a time-in-state count (ever been ignited) that the ailment model does not track"),
    "for each second they have ever been Ignited by you, up to a maximum of 10%": (["permanent_fire_damage_+%_per_second_of_ignite_up_to_10%", "ever been Ignited", "permanent"], "as above"),
    "per second you were Shapeshifted, up to a maximum of 80%,": (["gain_spell_damage_+%_for_each_second_shapeshifted_capped_when_reverting_for_duration"], "as above"),
    "for When you Shapeshift to Human form,": (["gain_spell_damage_+%_for_each_second_shapeshifted_capped_when_reverting_for_duration", "Shapeshift", "reverting"], "first piece of the same split stat text"),
    "for Bone Spells remove 1 Defiler if able to": (["skill_consume_bones_buff_to_gain_critical_strike_chance_+%", "Defiler", "consume_bones"], "stat text that is a sentence, not a condition"),
    "for Spells which do not already consume Power Charges consume a Power Charge if able to": (["ascendancy_lich_spells_consume_power_charges_for_spell_damage_+%", "Power Charge", "consume_power_charge"], "stat text that is a sentence, not a condition"),
    "per second you were Shapeshifted, up to a maximum of 80%, for 8 seconds": (["gain_spell_damage_+%_for_each_second_shapeshifted_capped_when_reverting_for_duration", "Shapeshift", "reverting"], "stat text split into pieces that no join rule covers; the per-second count of time shapeshifted is not tracked"),
    "per 5% of maximum Life they have missing": (["undead_minions_damage_+%_final_per_5%_of_maximum_life_missing"], "a minion's life, not the player's"),
}


def open_wordings(cache):
    data = json.loads((Path(cache) / "collection.json").read_text(encoding="utf-8"))
    units = cm.analyse(data)["units"]
    count = collections.Counter()
    for u in units:
        if u["status"] == "conditional" and u["reason"].startswith(cm.OPEN_PREFIX):
            for w in u["reason"][len(cm.OPEN_PREFIX):].split("; "):
                if not any(rx.search(w) for _, rx in cm.SCOPE_FAMILIES):
                    count[w] += 1
    return count


def exe_count(strings, term):
    if strings is None:
        return None
    needle = term.lower()
    return sum(1 for line in strings.read_text(encoding="utf-8", errors="replace").splitlines() if needle in line.lower())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--dump", type=Path, default=client_dump.default_root() / "27491293")
    ap.add_argument("--strings", type=Path, default=Path(os.path.expandvars(r"%LOCALAPPDATA%")) / "pob2-exe-analysis" / "27491293" / "strings.txt")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    open_ = open_wordings(args.cache)
    strings = args.strings if args.strings.is_file() else None
    rows, cache = [], {}
    for wording, occurrences in sorted(open_.items(), key=lambda kv: (-kv[1], kv[0])):
        if wording not in TERMS:
            raise SystemExit(f"open wording without search terms: {wording!r}")
        terms, why = TERMS[wording]
        found = []
        for term in terms:
            if term not in cache:
                res = client_dump.search(args.dump, term, limit=5)
                tables = sorted({f"{h['table']}.{h['column']}" for h in res["tables"]})[:4]
                cache[term] = {"term": term, "table_hits": res["counts"]["table_hits"], "file_hits": res["counts"]["file_hits"],
                               "first_tables": tables, "exe_strings_lines": exe_count(strings, term)}
            found.append(cache[term])
        rows.append({"wording": wording, "occurrences": occurrences, "missing": why, "searched": found})
    out = {"schema": "conditions-357/open-wordings/1", "open_wordings": len(rows), "open_occurrences": sum(open_.values()), "rows": rows}
    text = json.dumps(out, indent=1, sort_keys=True) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(text, encoding="utf-8", newline="\n")
    print(out["open_wordings"], "open wordings,", out["open_occurrences"], "occurrences")


if __name__ == "__main__":
    main()
