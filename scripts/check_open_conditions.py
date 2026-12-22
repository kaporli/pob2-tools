"""Evidence for the condition wordings of #357: those that stay open and those the last round settled, with what the client dump and the
executable strings hold for each.

    python scripts/check_open_conditions.py --cache <coverage cache dir> [--dump <dump root>] [--strings <strings.txt>] --json docs/evidence/CONDITIONS-357/open-wordings.json

Reads the coverage collection (`coverage_map.py --cache`), lists every conditional unit's open wordings that are not scopes, and for the
search terms of each (TERMS below) records the hit counts and the first tables of `client_dump.search` and the count of lines of the
executable strings file that contain the term. The 29 wordings #364 left open are listed under "settled" with the wording the engine
reads now, how it is settled (the uptime model's family, or the scope family) and the searches behind it (SETTLED below). Nothing is
decided here: the reasons are in `docs/specs/condition-derivations.md`.
"""
import argparse
import collections
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import client_dump  # noqa: E402
import coverage_map as cm  # noqa: E402

# open wording (as the engine reads it) -> (search terms, what is missing)
TERMS = {}

# wording #364 left open -> (the wording the engine reads now, the search terms of the settlement)
SETTLED = {
    "for Enemies": ("for Enemies for each Elemental Ailment type among your Ailments on them", ["for Enemies", "ElementalAilments"]),
    "per Grand Spectrum": ("per Grand Spectrum", ["Grand Spectrum", "elemental_damage_+%_per_stackable_unique_jewel", "spirit_+%_per_stackable_unique_jewel"]),
    "per 1% Chance to Block Attack Damage": ("per 1% Chance to Block Attack Damage", ["ShieldTypes", "base_block_chance_%_from_shield", "overcapped_block_%", "block_%"]),
    "while missing Runic Ward": ("while missing Runic Ward", ["Runic Ward", "LowWard", "base_maximum_ward", "maximum_ward_+%", "base_ward_cost"]),
    "while you have no Life Flask uses left": ("while you have no Life Flask uses left", ["Life Flask", "attack_damage_+%_when_no_remaining_life_flask_uses"]),
    "for Arrows": ("for Arrows", ["arrow_damage_+%_vs_pierced_targets", "Arrow"]),
    "for Bone Spells remove 1 Defiler if able to": ("for Bone Spells remove 1 Defiler if able to", ["Defiler", "BoneSkill"]),
    "for Enemies Ignited by you permanently": (
        "for Enemies Ignited by you permanently for each second they have ever been Ignited by you, up to a maximum of 10%",
        ["permanent_fire_damage_+%_per_second_of_ignite_up_to_10%", "Ignite"]),
    "for Spells which do not already consume Power Charges consume a Power Charge if able to": (
        "for Spells which do not already consume Power Charges consume a Power Charge if able to",
        ["ascendancy_lich_spells_consume_power_charges_for_spell_damage_+%_final", "Power Charge"]),
    "for When you Shapeshift to Human form,": (
        "for When you Shapeshift to Human form, per second you were Shapeshifted, up to a maximum of 80%, for 8 seconds",
        ["gain_spell_damage_+%_for_each_second_shapeshifted_capped_when_reverting_for_duration", "Shapeshift"]),
    "for affected targets": ("for affected targets", ["base_banner_resist_all_elements_%_to_apply", "Banner"]),
    "for each second they have ever been Ignited by you, up to a maximum of 10%": (
        "for Enemies Ignited by you permanently for each second they have ever been Ignited by you, up to a maximum of 10%",
        ["permanent_fire_damage_+%_per_second_of_ignite_up_to_10%"]),
    "per 1% Chance to Block": ("per 1% Chance to Block", ["damage_+%_per_1%_block_chance", "ChanceToBlock"]),
    "per 10 Unreserved Spirit": ("per 10 Unreserved Spirit", ["spell_damage_+%_per_10_unreserved_spirit", "Reservation"]),
    "per 2% Chance to Block Attack Damage": ("per 2% Chance to Block Attack Damage", ["damage_+%_with_shield_skills_per_2%_attack_block"]),
    "per 5% Chance to Block Attack Damage": ("per 5% Chance to Block Attack Damage", ["spell_damage_+%_per_5%_block_chance"]),
    "per 5% of maximum Life they have missing": ("per 5% of maximum Life they have missing",
                                                 ["undead_minions_damage_+%_final_per_5%_of_maximum_life_missing"]),
    "per Charm": ("per Charm", ["maximum_life_+_per_charm", "Charm"]),
    "per Idol in your Equipment": ("per Idol in your Equipment", ["SoulCoreTypes", "num_socketed_idols", "Idol", "companion_damage_+%_per_socketed_idol"]),
    "per Overcapped Block chance": ("per Overcapped Block chance", ["OvercappedBlock", "overcapped_block_%",
                                                                    "object_inherent_base_maximum_block_%_from_ot"]),
    "per Red Socket": ("per Red Socket", ["red socket", "red_socket", "socket colour", "socket_colour", "SocketColour"]),
    "per allocated Keystone": ("per allocated Keystone", ["all_attributes_+%_per_assigned_keystone", "IsKeystone", "keystone"]),
    "per non-Idol Augment in your Equipment": ("per non-Idol Augment in your Equipment",
                                               ["resist_all_elements_%_per_socketed_non_idol_augment", "Augment"]),
    "per second you were Shapeshifted, up to a maximum of 80%, for 8 seconds": (
        "for When you Shapeshift to Human form, per second you were Shapeshifted, up to a maximum of 80%, for 8 seconds",
        ["gain_spell_damage_+%_for_each_second_shapeshifted_capped_when_reverting_for_duration"]),
    "per {0} Maximum Life": ("per 1 Maximum Life", ["ascendancy_beidats_hand_energy_shield_+_per_X_maximum_life"]),
    "while no Mana is Reserved": ("while no Mana is Reserved", ["no_mana_reserved", "base_mana_reservation", "base_mana_reservation_permyriad",
                                                                "mana_reservation_permyriad", "total_base_mana_reservation", "Reservation"]),
    "while on Low Runic Ward": ("while on Low Runic Ward", ["LowWard", "armour_and_evasion_rating_+%_while_on_low_ward"]),
    "while on full Runic Ward": ("while on full Runic Ward", ["additional_maximum_all_elemental_resistances_%_while_on_full_ward", "Runic Ward"]),
    "with Weapons": ("with Weapons", ["global_weapon_physical_damage_+%_per_red_socket_on_item", "MartialWeapon"]),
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


def settled_as(wording):
    """How the engine reads a wording now: the uptime model's family and key, else the scope family it is filed under."""
    from pob2opt.combat import uptime
    info = uptime.classify(wording, cm.RECENTLY_S)
    if info is not None:
        return "derived: " + " ".join(map(str, info[1:4]))
    scope = next((name for name, rx in cm.SCOPE_FAMILIES if rx.search(wording)), None)
    if scope is None:
        raise SystemExit(f"settled wording neither derived nor a scope: {wording!r}")
    return "scope: " + scope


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
    cache = {}

    def searched(terms):
        found = []
        for term in terms:
            if term not in cache:
                res = client_dump.search(args.dump, term, limit=5)
                tables = sorted({f"{h['table']}.{h['column']}" for h in res["tables"]})[:4]
                cache[term] = {"term": term, "table_hits": res["counts"]["table_hits"], "file_hits": res["counts"]["file_hits"],
                               "first_tables": tables, "exe_strings_lines": exe_count(strings, term)}
            found.append(cache[term])
        return found

    rows = []
    for wording, occurrences in sorted(open_.items(), key=lambda kv: (-kv[1], kv[0])):
        if wording not in TERMS:
            raise SystemExit(f"open wording without search terms: {wording!r}")
        terms, why = TERMS[wording]
        rows.append({"wording": wording, "occurrences": occurrences, "missing": why, "searched": searched(terms)})
    settled = []
    for old, (now, terms) in sorted(SETTLED.items()):
        if now in open_:
            raise SystemExit(f"settled wording is still open: {now!r}")
        settled.append({"wording": old, "read_as": now, "settled_as": settled_as(now), "searched": searched(terms)})
    out = {"schema": "conditions-357/open-wordings/2", "open_wordings": len(rows), "open_occurrences": sum(open_.values()), "rows": rows,
           "settled": settled}
    text = json.dumps(out, indent=1, sort_keys=True) + "\n"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(text, encoding="utf-8", newline="\n")
    print(out["open_wordings"], "open wordings,", out["open_occurrences"], "occurrences;", len(settled), "settled")


if __name__ == "__main__":
    main()
