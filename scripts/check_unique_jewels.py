"""Unique and radius jewels (#380) on the real client: does a build reach every jewel stat, and does the score move?

    python scripts/check_unique_jewels.py --install <PoE2 Steam dir> --tools <client tools> --json FILE
    python scripts/check_unique_jewels.py --exe <PathOfExileSteam.exe> --stats <Stats.jsonl of the client dump>

The first form puts every unique jewel mod in a socket, with and without each of its stats, over every jewel socket and with the
passives around it allocated, and records what changes: the passives, the stats the socket gives, a count or the tree rules. With
--collection FILE (collection.json of scripts/coverage_map.py --cache) every jewel unique unit the coverage map calls modeled must be
reached and must arrive in the score of a level 90 Witch with Arc; the run fails otherwise. --cache FILE keeps the captured scorer.
The second form checks the readers of the local stats in the executable.
"""
import argparse
import copyreg
import json
import pickle
import sys
from collections import Counter
from fractions import Fraction as F
from pathlib import Path
from types import MappingProxyType

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pob2opt.combat import unique_jewels as uj  # noqa: E402


def _proxy(rows):
    return MappingProxyType(rows)


copyreg.pickle(MappingProxyType, lambda m: (_proxy, (dict(m),)))  # for --cache

BASE = "Metadata/Items/Jewels/JewelStr"
RULES = (0x22BC4D0, 0x22CFA54)  # the jewel code: totals, passives in radius, conquered passives


def build_scorer(install, tools):
    import p09_reference_run as ref
    from pob2opt.catalog import condition_keywords, leech, unique_jewels
    from pob2opt.domain.identity import content_hash
    from pob2opt.evaluation import client_score as cs
    snaps = {"unique_jewels": unique_jewels.capture(install, tools), "leech": leech.capture(install, tools),
             "conditions": condition_keywords.capture(install, tools)}
    hashes = {**ref.HASHES, **ref.V4_HASHES, **{k: content_hash(v) for k, v in snaps.items()}}
    del hashes["item_quality"]
    return cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True), {k: hashes[k] for k in snaps}


def sockets(sc):
    known = sc.replay.jewel_index.sockets
    return [s for s in sc.unique_jewels.sockets if not known[s]["anointment_only"] and not known[s]["sinister"]]


def around(sc, socket, most=1300):
    """The passives within `most` of a socket that one build can allocate."""
    index, member = sc.unique_jewels, sc.passives.tree.member
    return tuple(n for d, n in index.sockets[socket] if d <= most and index.kinds[n] not in ("socket", "start") and n not in member)


def jewel(node, *mods, base=BASE, name="Megalomaniac", **extra):
    return {"node": node, "base_id": base, "rarity": "Unique", "name": name, "mods": [{"mod_id": m, "values": v} for m, v in mods], **extra}


def rolls(sc, mod):
    """The highest roll of every stat (the smallest ring), and a real choice where the client's range is 0 (the server fills it in)."""
    index = sc.unique_jewels
    fill = {uj.AROUND_KEYSTONE: min(index.keystones), uj.SKILL: next(i for i, r in enumerate(index.skills) if "ArcPlayer" in r)}
    fill.update({s: g for s, g in zip(uj.NOTABLES, sorted(n for n, k in index.kinds.items() if k == "notable"))})
    return [fill.get(s, lo if s == uj.RING else hi) for s, (lo, hi) in mod["stats"]]


def declare(sc, mod, values, allocated):
    """`conquered` rows for every drawn passive of a timeless mod: its first alternate passive and lowest rolls."""
    index, rows = sc.unique_jewels, []
    got = dict(zip([s for s, _ in mod["stats"]], values))
    tables, version = index.conquest, got[uj.CONQUERED]
    for g in allocated:
        kind = index.kinds[g]
        weight, (least, _) = tables["versions"][version][1][kind]
        fits = [r for r in tables["passives"] if r["version"] == version and kind in r["kinds"]
                and r["conqueror"] in (0, got[uj.CONQUEROR]) and r["revisions"][0] <= got[uj.REVISION] <= r["revisions"][1]]
        row = {"node": g}
        if weight:
            row.update(passive=fits[0]["id"], values=[lo for _, (lo, _) in fits[0]["stats"]])
            least += fits[0]["additions"][0]
        extra = [r for r in tables["additions"] if r["version"] == version and kind in r["kinds"]]
        row["additions"] = [[r["id"], [lo for _, (lo, _) in r["stats"]]] for r in extra[:least]]
        rows.append(row)
    return rows


def companions(sc, mod, socket):
    """What the mod needs around it to do anything: a radius from another mod, something for a radius to change, a corrupted magic
    jewel, a jewel in a sinister socket. ([mods on the same jewel], [other jewels])."""
    index, base = sc.unique_jewels, sc.replay.jewel_index
    stats, mods, others = {s for s, _ in mod["stats"]}, [], []
    life = ("UniqueJewelRadiusLife", rolls(sc, base.get("UniqueJewelRadiusLife") or index.mods["UniqueJewelRadiusLife"]))
    if stats <= {uj.BASE_RADIUS, uj.RING}:
        mods.append(life)
    if not stats & {uj.BASE_RADIUS, uj.RING}:
        mods.append(("JewelRadiusImplicitMedium", [1150]))
    spare = [s for s in sockets(sc) if s != socket]
    for n, (rarity, stat) in enumerate(uj.ADORNED.items()):
        if stat in stats:
            plain = next(m for m in base.values() if m["id"] == "JewelAttackDamage")
            others.append({"node": spare[n], "base_id": BASE, "rarity": rarity, "corrupted": True,
                           "mods": [{"mod_id": plain["id"], "values": [plain["stats"][0][1][1]]}]})
    if uj.VOICES in stats:
        voices = next(s for s in index.sockets if uj._voices(base, s))
        others.append(jewel(voices, life, name=next(n for n, limit in index.names.items() if limit is None)))
    return mods, others


def every_mod(sc):
    index, base = sc.unique_jewels, sc.replay.jewel_index
    return [m for m in list(base.values()) + list(index.mods.values()) if m.get("generation", "UNIQUE") == "UNIQUE"]


def with_and_without(sc, mod, socket, stat, call, attribute="Int", alone=False, most=1300):
    """[call(build) with the mod in the socket, the same with the mod short of `stat`]; an exception stands for its result."""
    from pob2opt.evaluation.client_score import Build
    index, base, out = sc.unique_jewels, sc.replay.jewel_index, []
    store, values = base if mod["id"] in base else index.mods, rolls(sc, mod)
    timeless = uj.CONQUERED in {s for s, _ in mod["stats"]}
    pick = () if alone else around(sc, socket, min(most, 1260) if timeless else most)  # a timeless jewel's 1500 x 0.84
    mods, others = companions(sc, mod, socket)
    for drop in (None, stat):
        held = [i for i, (x, _) in enumerate(mod["stats"]) if x != drop]
        j = jewel(socket, *mods, (mod["id"], [values[i] for i in held]))
        if timeless and drop not in (uj.CONQUERED, uj.BASE_RADIUS):
            j["conquered"] = declare(sc, mod, values, pick)
        store[mod["id"]] = {**mod, "stats": [mod["stats"][i] for i in held]}
        try:
            out.append(call(Build("Witch", 90, "ArcPlayer", 20, rewards="all", nodes=(socket, *pick, *(o["node"] for o in others)), jewels=(j, *others),
                                  choices=tuple((n, attribute) for n in pick if index.kinds[n] == "attribute"), enemy_level=82)))
        except ValueError as exc:
            out.append(exc)
        finally:
            store[mod["id"]] = mod
    return out


def reach(sc):
    """{(mod, stat): (first case that reaches it: socket, attribute chosen, alone; what changed)} of every unique mod."""
    places, out = sockets(sc), {}

    def changed_index(build):
        o, new, _ = uj.apply(sc.unique_jewels, sc.replay.jewel_index, sc.passives, build)
        seen = {g: Counter() for g in build.nodes}
        for g in build.nodes:
            for s, v in o[g]["stats"]:
                seen[g][s] += v
        return seen, {"count": new.counts, "declared count": new.spirit_inputs,
                      "tree rules": (getattr(o.tree, "loose", ()), getattr(o.tree, "extra_starts", ()))}

    for mod in every_mod(sc):
        local = bool({s for s, _ in mod["stats"]} & uj.READ) or mod["radius"] in (1, 2)
        for stat in dict.fromkeys(s for s, _ in mod["stats"]):
            changed, why, first = Counter(), "", None
            for s in places if local else places[:1]:
                for attribute, alone in [("Int", False), ("Str", False), ("Int", True)][:3 if stat in (*uj.THRESHOLDS, uj.COPY) else 1]:
                    before = sum(changed.values())
                    a, b = with_and_without(sc, mod, s, stat, changed_index, attribute, alone)
                    if isinstance(a, ValueError):
                        why = str(a)[:160]
                    elif isinstance(b, ValueError):
                        changed["refused without it"] += 1
                    else:
                        for g in a[0]:
                            changed.update(q for q in {*a[0][g], *b[0][g]} if a[0][g][q] != b[0][g][q])
                        changed.update(k for k in a[1] if a[1][k] != b[1][k])
                    if first is None and sum(changed.values()) > before:
                        first = (s, attribute, alone)
            out[mod["id"], stat] = (first, [q for q, _ in changed.most_common(6)] if changed else why)
    return out


def numbers(sc):
    """A function of a build: the numbers of its score, the applied rows and the raw stats, on the level 82 enemy."""
    from pob2opt.combat import enemy_presets
    from pob2opt.evaluation import client_score as cs
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)},
                       F(1, 2), crit_chance=5, hit_rate=1 / 0.7)

    def call(build):
        o = sc.score(build, enemy)
        if o.status != "scored":
            raise ValueError(str(list(o.reasons)[:2]))
        s = o.as_dict()["survival"]
        return {"dps": float(o.dps), "damage": float(o.damage), **{k: s[k] for k in ("life", "energy_shield", "armour", "evasion", "resistances", "ehp")},
                "recovery": s.get("recovery")}, Counter(tuple(map(str, a[:4])) for a in o.applied), Counter(map(tuple, sc.raw_stats(build)))
    return call


def score_units(sc, units, got):
    """How far each modeled unit gets in a score of its first case. "number": a number of the score moves. "applied": a row the
    score applied changes. "raw": the build's raw stats change, for a model with its own score method. Else the reason."""
    mods, call, out = {m["id"]: m for m in every_mod(sc)}, numbers(sc), {}
    for unit in units:
        key = unit["entity"], unit["stat"]
        socket, attribute, alone = got[key][0]
        try:
            a, b = with_and_without(sc, mods[key[0]], socket, key[1], call, attribute, alone)
        except Exception as exc:  # recorded, the audit goes on
            a = b = exc
        if isinstance(a, Exception):
            out[key] = ["refused", str(a)[:200]]
        elif isinstance(b, Exception):
            out[key] = ["number", "refused without it"]
        else:
            moved = sorted(k for k in a[0] if a[0][k] != b[0][k])
            out[key] = ["number", ", ".join(moved)] if moved else ["applied", ""] if a[1] != b[1] else ["raw", unit["reader"]] if a[2] != b[2] else ["nothing", ""]
    return out


def spectrum(sc):
    """The score with 0 to 3 Grand Spectrum jewels of every kind: the count comes from the jewels."""
    from pob2opt.evaluation.client_score import Build
    call, held, out = numbers(sc), sockets(sc)[:3], {}
    for mod in every_mod(sc):
        if any(s == uj.STACKS for s, _ in mod["stats"]):
            one = [call(Build("Witch", 90, "ArcPlayer", 20, rewards="all", nodes=tuple(held), enemy_level=82, jewels=tuple(
                jewel(x, (mod["id"], rolls(sc, mod)), name="Grand Spectrum") for x in held[:n])))[0] for n in range(4)]
            out[mod["id"]] = [{k: r[k] for k in one[0] if one[0][k] != one[3][k]} for r in one]
    return out


def check_exe(exe, stats, out=None):
    """The immediate loads of every local stat the rules read: inside the jewel code, elsewhere, or none (then the rule is the stat's
    text). The seed of a timeless jewel has loads outside the jewel code only."""
    import exe_stat_loads as loads
    va, text = loads.text_section(exe.read_bytes())
    index, rows = loads.stat_indices(stats), {}
    for stat in sorted(uj.READ):
        matches, found = loads.scan(va, text, index[stat])
        inside = [r for r in found if RULES[0] <= int(r, 16) < RULES[1]]
        rows[stat] = {"index": index[stat], "jewel code": inside, "elsewhere": len(found) - len(inside), "byte matches": matches}
        print(f"{stat:100} {len(inside)} {len(found) - len(inside)} {matches}")
    if out:
        out.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("--install", "--tools", "--json", "--cache", "--collection", "--exe", "--stats"):
        ap.add_argument(name, type=Path)
    args = ap.parse_args(argv)
    if args.exe:
        return check_exe(args.exe, args.stats, args.json)
    if args.cache and args.cache.exists():
        sc, pins = pickle.loads(args.cache.read_bytes())
    else:
        sc, pins = build_scorer(args.install.resolve(), args.tools.resolve())
        if args.cache:
            args.cache.write_bytes(pickle.dumps((sc, pins)))
    got = reach(sc)
    result = {"pins": pins, "reach": {f"{m} | {s}": [list(first) if first else None, what] for (m, s), (first, what) in got.items()}, "spectrum": spectrum(sc)}
    print("reached", sum(1 for f, _ in got.values() if f), "of", len(got))
    lost = []
    if args.collection:
        import coverage_map
        units = coverage_map.analyse(json.loads(args.collection.read_text(encoding="utf-8")))["units"]
        units = [u for u in units if u["group"] == "jewel unique" and u["status"] in ("modeled", "modeled_declared")]
        lost = [(u["entity"], u["stat"]) for u in units if not got[u["entity"], u["stat"]][0]]
        found = score_units(sc, [u for u in units if (u["entity"], u["stat"]) not in lost], got)
        lost += [k for k, v in found.items() if v[0] in ("nothing", "refused")]
        result["modeled units"] = {f"{m} | {s}": v for (m, s), v in sorted(found.items())}
        print("modeled units", len(units), Counter(v[0] for v in found.values()), "not reached:", lost)
    if args.json:
        args.json.write_text(json.dumps(result, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    return 1 if lost else 0


if __name__ == "__main__":
    sys.exit(main())
