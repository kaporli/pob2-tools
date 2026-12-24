"""Walk every classified stat downstream in the stat index (#374) and write the walk beside the index
(stat-closure.json, with indices and addresses) and its ids to docs/evidence/STAT-CLASSIFICATION/closure.json.

    python scripts/stat_status_walk.py [--index stat_index.sqlite]

For each stat of scripts/stat_status.json: the stats computed from it over any number of registration steps, the functions
that read it or one of those, and the converter stats declared in stat_status_build.py. Every derived stat and function of a
classified stat needs a verdict below, from reading the function; an unread one, or a verdict nothing uses, fails the run.
Functions are read with runs/decomp.py. A verdict says the use is display, inventory, loot, art or sound, so no combat number,
or a flag without a number (`STOPS`).
"""
import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import stat_status  # noqa: E402
import stat_status_build as build  # noqa: E402

LINK = 0x12f790  # the calculation that returns 0
# The walk stops at these derived stats: a yes or no that the engine applies itself. What they feed is not followed.
# `actor_scale_+%`: the classified stats reach it only in a town, hideout or heist hub.
STOPS = ("deal_no_damage", "actor_scale_+%")  # the first: no hit at all (catalog/no_damage.py)

VERDICTS = {
    # skill panel damage lines, item and area property text
    "display": "0xbffba0 0x6cbe30 0x2ad71a0 0x2770c10 0x2770e00 0x2770eb0 0xbad6f0 0xc020c0 0x9b2a60 "
               # minion frames, skill indicators and their fill, command marker, enemy life bar and label
               "0x297d20 0x2b1f30 0x1a9c2f0 0x1a9f4c0 0x1aa1b30 0x272d350 0x2841c80 0x1782340 0x1783110 0x1783390 0x436370 0x481fd0 "
               "0x485ba0",
    # inventory window and placing items in it
    "inventory": "0xa46870 0xa499e0 0xa4cb30 0xa58600 0xa588e0 0x199f8f0 0x22e49c0",
    # which modifiers an item may take and how many
    "crafting": "0x2138d60 0x2301450 0x2b76430 0x55ca40 0x1a5a5c0 0x213f5c0 0x2acf090 0x2137020 0x214db50 0x292bf20",
    # whether a stat set deals damage at all: no number
    "no hit": "0x2718090 deal_no_damage",
    # model size, added only in a town, hideout or heist hub
    "town": "0x2795990 actor_scale_+%",
    # start position and direction of a projectile
    "targeting": "0x1d04170 0x1d06460 0x1d182e0 0x1d067c0",
    # the queue of pressed keys, the aiming stance, the weapon set of an action
    "controls": "0x221f0c0 0x1c30de0 0x1c30e10 0x22b9250",
    "experience": "0x283c5a0 virtual_experience_gain_+%",
    # sound paths and events, talking item voice
    # 0x19c9b10 (hit and death handling) only at the four places that test a classified stat: sound, screen shake, hit effect
    "sound": "0x192340 0x193b40 0x195210 0x19cf3f0 0x19c9b10",
    # effect, model, animation, footprint and glow selection, and asset preload
    # 0x22b8a60 copies a stat set's values, the hit effect among them, into the skill's stats: the source, no use of it
    "art": "0x163a7c0 0x1651e00 0x16ceb70 0x1702260 0x1702a60 0x18b16f0 0x1915c00 0x18d2cf0 0x18ddce0 0x1a76b40 0x1b59070 "
           "0x1c38c80 0x1d11060 0x1d5bd30 0x1ec9520 0x1efece0 0x1fe0980 0x2005640 0x2007590 0x2020770 0x204de80 0x2201690 "
           "0x2326490 0x232f650 0x2782780 0x27f1c20 0x27f1da0 0x27f2ca0 0x27f2f70 0x2807890 0x2807950 0x2807a10 0x2807ad0 "
           "0x2836fd0 0x2837320 0x28373d0 0x283c710 0x283c7b0 0x283c850 0x283d420 0x2841350 0x2841fd0 0x28422d0 0x2842730 "
           "0x2b9e330 0x27f1ff0 0x1d0c4d0 0x27f2410 0x283ca00 0x21d6600 0x21d6c20 0x22b8a60 0x2806b00 0x2806cd0 0x2806dd0 0x17324a0 "
           "0x1c79850 0x2782710 0x2782690 0x1d19c50 0x1d1a8e0 0x2b9e940 0x1640a30 0x27f2160",
}
# derived stats: each is an art variation or visual override id
DERIVED_ART = """parry_skill_art_variation skill_art_variation_charged_strike_thunderfist
skill_art_variation_flicker_strike_thunderfist skill_art_variation_gathering_storm_thunderfist
skill_art_variation_hand_of_chayula_thunderfist skill_art_variation_killing_palm_thunderfist
skill_art_variation_shattering_palm_thunderfist skill_art_variation_wind_palm_thunderfist virtual_bear_art_variation
virtual_blind_art_variation virtual_broken_armour_consume_art_variation virtual_dodge_roll_art_variation
virtual_endurance_charge_art_variation virtual_frenzy_charge_art_variation virtual_ice_fragment_art_variation
virtual_ignite_visual_override virtual_impale_art_variation virtual_pinned_art_variation virtual_power_charge_art_variation
virtual_power_siphon_skill_art_variation virtual_raise_zombie_skill_art_variation virtual_werewolf_skill_art_variation
werebear_art_variation werewolf_art_variation virtual_shock_art_variation virtual_stealth_art_variation shade_duplicant_art_variation
mace_fire_skill_art_variation belmunds_bandolier_art_variation virtual_damage_hit_effect_index virtual_main_hand_damage_hit_effect_index
virtual_off_hand_damage_hit_effect_index virtual_electrocute_art_variation"""

# derived stats only the skill panel's damage lines, or the marker over enemies, read
DERIVED_DISPLAY = """skill_show_average_damage_instead_of_dps display_hundred_times_damage_per_skill_use hundred_times_damage_per_second
virtual_show_cull_range virtual_enable_decay_indicator"""


def verdicts():
    out = {x: kind for kind, ids in VERDICTS.items() for x in ids.split()}
    out.update({x: "art" for x in DERIVED_ART.split()})
    out.update({x: "display" for x in DERIVED_DISPLAY.split()})
    return out


def walk(db, stat):
    """(index, derived stats, reader functions) of a stat. An id the index does not have fails."""
    row = db.execute("select idx from stats where id = ?", (stat,)).fetchone()
    if not row:
        raise ValueError(f"unknown stat id: {stat}")
    seen, readers = [stat], set()
    for x in seen:
        if x in STOPS:
            continue
        for t, calc in db.execute("select t.id, r.calc from stats a join inputs i on i.stat = a.idx join registrations r "
                                  "on r.id = i.reg join stats t on t.idx = r.stat where a.id = ? and r.effective", (x,)):
            if t not in seen:
                seen.append(t)
    for x in seen:
        if x not in STOPS:
            readers |= {hex(f) for f, in db.execute(
                "select r.func from refs r join stats s on s.idx = r.stat where s.id = ? and r.role != 'write'", (x,))}
        readers |= {hex(f) for f, in db.execute(
            "select r.calc from registrations r join stats s on s.idx = r.stat where s.id = ? and r.effective "
            "and r.calc not in (0, ?)", (x, LINK))}
        readers |= {"array " + hex(f) for f, in db.execute(
            "select v.rva from array_items v join stats s on s.idx = v.stat where s.id = ?", (x,))}
    return row[0], sorted(seen[1:]), sorted(readers)


def closure(db, data):
    converters = {s: converter for _, converter, _, _, stats in build.KEPT_OPEN if converter for s in stats}
    out = {"build": data["build"]}
    for part in ("stats", "open"):
        out[part] = {}
        for stat in sorted(data[part]):
            index, derived, readers = walk(db, stat)
            name = converters.get(stat)
            feeds = sorted({*build.FED.get(name, ()), *(c for _, cs in build.CONVERTERS.get(name, ()) for c in cs)})
            # a kept-open stat needs no verdict: only what it feeds is recorded (rarity alone reaches most of the graph)
            out[part][stat] = {"index": index, "feeds": feeds} if part == "open" else {
                "index": index, "derived": derived, "readers": readers, "feeds": feeds}
    known = verdicts()
    flagged = {x for w in out["stats"].values() for x in w["derived"] + w["readers"]}
    flagged |= {r for s in build.CARRIED for r in build.index_readers(s)}  # rules per unit
    if flagged - set(known) or set(known) - flagged:
        raise ValueError(f"unread: {sorted(flagged - set(known))}; verdicts nothing uses: {sorted(set(known) - flagged)}")
    out["verdicts"] = known
    moved = [s for part in ("stats", "open") for s, e in data[part].items() if e["search"]["index"] != out[part][s]["index"]]
    if moved:
        raise ValueError(f"index does not match the stat index: {moved[:5]}")
    return out


def committed(walk):
    """The part of the walk the repository holds: ids only, no stat index numbers and no function addresses."""
    return {"build": walk["build"],
            "stats": {s: {"derived": w["derived"], "feeds": w["feeds"], "read": bool(w["readers"])} for s, w in walk["stats"].items()},
            "open": {s: {"feeds": w["feeds"]} for s, w in walk["open"].items()}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--index", type=Path, default=build.INDEX)
    args = ap.parse_args(argv)
    db = sqlite3.connect(f"file:{args.index.as_posix()}?mode=ro", uri=True)
    out = closure(db, stat_status.read(stat_status.DATA))
    local = args.index.parent.parent / "stat-closure.json"
    for path, data in ((local, out), (stat_status.CLOSURE, committed(out))):
        path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(len(out["stats"]), "classified,", len(out["open"]), "kept open,", len(out["verdicts"]), "verdicts")


if __name__ == "__main__":
    main()
