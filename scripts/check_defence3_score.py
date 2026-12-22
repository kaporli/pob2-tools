"""Run of `score_mana` and `score_hit_taken` (#316) through `ClientScorer` on the real client snapshots.

    python scripts/check_defence3_score.py --install <PoE2 Steam dir> --tools <client tools> [--json FILE]

For every stat the two models claim, the first client item mod, passive node or socketed core that carries it is put on a build, and the
build is scored with the stat and without it (its own raw rows left out; for the maximum Mana stats, whose rows the character totals read, the carrier left out).
Each kind of carrier (mod, node, core, Bonded line of a core) is tried on its own.
`changed`: the dps or the survival differs; `same`: neither does in any case tried; `refused`; `no_carrier`: no item mod, node or
core of the snapshots holds the stat. Exits 1 when a claimed stat with a carrier is refused or changes nothing.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import socket_rows, socketables  # noqa: E402
from pob2opt.combat import enemy_presets, hit_taken, incoming, resource_pace, thorns  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

BODY = "Metadata/Items/Armours/BodyArmours/FourBodyInt1"
RING = "Metadata/Items/Rings/FourRing1"
STAFF = "Metadata/Items/Weapons/TwoHandWeapons/Staves/FourQuarterstaff3Endgame"
SKILLS = ("ArcPlayer", "WaveOfFrostPlayer", "VolcanoPlayer")  # a spell, a melee attack that is a movement skill, a channelled spell
POOL = ("base_maximum_mana", "maximum_mana_+%")
MANA = resource_pace.claims()
GATE = 42253  # the node whose stat opens the Bonded lines (catalog.socketables `gate`)


WORN = {"Warstaff": "Weapon 1", "Body Armour": "Body Armour", "Helmet": "Helmet", "Gloves": "Gloves", "Boots": "Boots", "Belt": "Belt",
        "Amulet": "Amulet", "Focus": "Weapon 2", "Wand": "Weapon 1", "Staff": "Weapon 1", "Sceptre": "Weapon 1"}
KINDS = ("mod", "node", "core", "bonded")


def cores(soc, stat):
    """((kind, core id, item class), ...) of the socketed cores that give the stat, as a normal line or a Bonded one."""
    out = []
    for i in sorted(soc.cores):
        for cls in WORN:
            for kind, key in (("core", "stats"), ("bonded", "bonded")):
                if any(s == stat for r in soc.rows_for(i, cls) for s, _ in r[key]):
                    out.append((kind, i, cls))
    return sorted(out, key=lambda c: list(WORN).index(c[2]))


def carriers(sc, stat):
    """((kind, id, values), ...) of the item mods and passive nodes that hold the stat, those with the fewest stats first."""
    out = [("mod", m, [hi or lo for _, (lo, hi) in row["stats"]]) for m, row in sc.gear.items() if any(s == stat for s, _ in row["stats"])]
    out += [("node", g, None) for g, node in sc.passives.items() if any(s == stat for s, _ in node.get("stats", ()))]
    return sorted(out, key=lambda c: (c[0] != "mod", len(c[2] or ()), str(c[1])))


def companions(stat):
    """Rows beside the stat, so that it has something to act on (raw stats, not client values)."""
    if stat in thorns.claims() and stat not in thorns.RETURN:
        return [("thorns_minimum_base_physical_damage", 20), ("thorns_maximum_base_physical_damage", 40), (thorns.CRIT_BASE, 1000)]
    if stat == hit_taken.NO_BYPASS:
        return [(hit_taken.BYPASS, 40)]
    if stat.endswith("value_negated"):
        return [("base_fire_hit_damage_taken_%_as_physical", 40)]
    if "life_cost" in stat:
        return [(resource_pace.CONVERT, 50)]
    return []


def enemies(natural, rules):
    """Hits of each kind, frequent and rare, that the build outlives for some time."""
    for source in ("strike", "projectile", "spell"):
        for scale, rate in ((60, 1.0), (150, 1.0), (300, 0.2)):
            hit = incoming.Hit(tuple((t, scale * n) for t, n in (("physical", 1.0), ("fire", 0.5), ("cold", 0.7), ("lightning", 0.6), ("chaos", 0.3))),
                               natural.stats.accuracy, 20, rules.monster_crit_bonus, hit_rate=rate)
            yield cs.EnemyProfile(f"{source} {scale}", natural.enemy, incoming.sourced(hit, source), 60.0)


def outcome(got):
    return got.dps, json.dumps(cs.ClientScorer._plain(got.survival), sort_keys=True, default=str)


def run(sc):
    natural, raw = enemy_presets.natural(sc.monsters, sc.rules, 82), socket_rows.raw_stats
    foes = list(enemies(natural, sc.rules))
    best = lambda s: max((c for c in carriers(sc, s) if c[0] == "mod" and len(c[2]) == 1), key=lambda c: c[2])  # noqa: E731
    base = [{"mod_id": m, "values": v} for _, m, v in (best("base_maximum_energy_shield"), best("base_physical_damage_reduction_rating"))]
    # Different resistances below the maximum, so that another element or more resistance shows.
    plain = lambda s, v: next(c for c in carriers(sc, s) if c[0] == "mod" and len(c[2]) == 1 and v <= c[2][0] < 2 * v)  # noqa: E731
    ring = [{"mod_id": m, "values": v} for _, m, v in (plain("base_fire_damage_resistance_%", 10), plain("base_lightning_damage_resistance_%", 25),
                                                       plain("base_chaos_damage_resistance_%", 5))]
    wording = {**{s: w for s, (_, w) in hit_taken.ARMOUR.items()}, **hit_taken.REDUCTION, **thorns.CONDITION}
    result = {"changed": {}, "same": [], "refused": [], "no_carrier": []}

    def score(stat, carrier, skill, foe, held):
        kind, i, values = carrier
        with_mod = held or stat not in POOL
        worn = {"Weapon 1": {"base_id": STAFF, "mods": []}, "Ring 2": {"base_id": RING, "mods": ring}, "Body Armour": {"base_id": BODY, "mods": base},
                "Ring 1": {"base_id": RING, "mods": [{"mod_id": i, "values": values}] if kind == "mod" and with_mod else []}}
        if kind in ("core", "bonded"):
            slot = WORN[values]
            if values not in ("Warstaff", "Body Armour"):
                worn[slot] = {"base_id": next(b for b, c in sc.gear.socketables.bases.items() if c == values), "mods": []}
            worn[slot] = {**worn[slot], "soul_cores": [i] if with_mod else []}
        nodes = ((i,) if kind == "node" and with_mod else ()) + ((GATE,) if kind == "bonded" else ())
        items = tuple({"slot": slot, **item} for slot, item in worn.items())
        named = wording.get(stat)
        build = cs.Build("Monk", 90, skill, 20, nodes=nodes, items=items, rewards=None,
                         resistance_penalty=0, conditions=frozenset([named] if named else []))
        socket_rows.raw_stats = lambda *a: [r for r in raw(*a) if held or r[1] != stat] + [("check", s, v) for s, v in companions(stat)]
        try:
            return sc.score_mana(build, foe) if stat in MANA else sc.score_hit_taken(build, foe)
        finally:
            socket_rows.raw_stats = raw

    def proven(stat, found):
        """The first case of these carriers in which the stat changes a number, or why there is none."""
        why = None
        for carrier in found[:3]:
            for skill in SKILLS:
                for foe in foes[:3] if stat in MANA else foes:
                    on, off = score(stat, carrier, skill, foe, True), score(stat, carrier, skill, foe, False)
                    if on.status != "scored" or off.status != "scored":
                        why = why or list(on.reasons or off.reasons)[:2]
                    elif outcome(on) != outcome(off):
                        return {"id": carrier[1], "skill": skill, "enemy": foe.name, "dps": [float(off.dps), float(on.dps)],
                                "hits": [off.survival["hits"], on.survival["hits"]]}, None
                    else:
                        why = why or "same"
        return None, why

    for stat in sorted({**MANA, **hit_taken.claims(), **thorns.claims()}):
        found = carriers(sc, stat) + cores(sc.gear.socketables, stat)
        if not found:
            result["no_carrier"].append(stat)
        for kind in KINDS:
            mine = [c for c in found if c[0] == kind]
            if mine:
                case, why = proven(stat, mine)
                if case:
                    result["changed"].setdefault(stat, {})[kind] = case
                else:
                    result["same" if why == "same" else "refused"].append([stat, kind, mine[0][1], why])
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH,
              "socketables": content_hash(socketables.capture(args.install.resolve(), args.tools.resolve()))}
    sc = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes, supports="v4", passives="v4", round3=True)
    result = run(sc)
    print({k: len(v) for k, v in result.items()}, "same", result["same"], "refused", result["refused"], "no carrier", result["no_carrier"])
    if args.json:
        args.json.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 1 if result["same"] or result["refused"] else 0


if __name__ == "__main__":
    sys.exit(main())
