"""Catalog audit of jewels (#247): reread the client and report what is modeled and what is refused, with reasons.

Captures `catalog.jewels/1` from the client (--install, --tools), requires its digest (--jewels-hash), and prints:
bases of the Jewel item class (accepted, refused by reason), the jewel-domain mods (modeled, refused by reason), the stats of the
modeled mods (read by the client stat lexicon or refused by reason), the affix limits of each rarity and the jewel sockets.
With --passives-hash the passives snapshot is captured too and the pairing (build, sockets are passive nodes) is checked.
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

from pob2opt.catalog import jewels, passives
from pob2opt.domain.identity import content_hash


def mod_reason(index, plain, mod):
    """Why a mod is refused on every plain base, or "" when some plain base can roll it."""
    reasons = [jewels.mod_refusal(index, b, mod) for b in plain]
    if any(r == "" for r in reasons):
        return ""
    # the reason that does not depend on the base; else "cannot roll" on every plain base
    for r in reasons:
        if not r.startswith("cannot roll"):
            return r
    return "cannot roll on a plain base (spawn weight 0)"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--jewels-hash", required=True, help="expected catalog.jewels/1 digest")
    ap.add_argument("--passives-hash", help="expected catalog.passives/2 digest: also checks the pairing")
    args = ap.parse_args(argv)
    snapshot = jewels.capture(args.install.resolve(), args.tools.resolve())
    digest = content_hash(snapshot)
    print("steam build", snapshot["sources"]["steam_build"], "jewels digest", digest)
    if digest != args.jewels_hash:
        print("STALE: digest differs from --jewels-hash")
        return 1
    if content_hash(jewels.capture(args.install.resolve(), args.tools.resolve())) != digest:
        print("NOT REPRODUCIBLE: a second capture differs")
        return 1
    index = jewels.load(snapshot, digest)
    print(f"item class {snapshot['class']}, mod domain {snapshot['domain']} (from the bases' ModDomain), "
          f"radius value of a plain mod {snapshot['radius_none']}")
    for name, lim in sorted(snapshot["rarity"].items()):
        print(f"  rarity {name}: prefixes {lim['max_prefix']}, suffixes {lim['max_suffix']}, mods {lim['min_mods']} to {lim['max_mods']}")
    bases = snapshot["bases"]
    refused_bases = {b["id"]: jewels.base_refusal(b) for b in bases}
    plain = [b for b in bases if not refused_bases[b["id"]]]
    print(f"bases: {len(bases)}, plain {len(plain)} ({', '.join(b['name'] for b in plain)}), refused {len(bases) - len(plain)}")
    for b in bases:
        if refused_bases[b["id"]]:
            print(f"  refused: {refused_bases[b['id']]}")
    mods = snapshot["mods"]
    print(f"mods in the jewel domain: {len(mods)}; by generation {dict(Counter(m['generation'] for m in mods))}")
    reasons = Counter()
    modeled = []
    for m in mods:
        why = mod_reason(index, plain, m)
        (modeled.append(m) if not why else None)
        reasons[why or "modeled"] += 1
    for why, n in reasons.most_common():
        print(f"  {n:4d} {why}")
    state, stat_reasons, kinds = Counter(), Counter(), Counter()
    for m in modeled:
        read = []
        for stat, _ in m["stats"]:
            result = index.derived[stat]
            read.append(bool(result["templates"]))
            if result["templates"]:
                kinds[",".join(sorted({t["kind"] for t in result["templates"]}))] += 1
            else:
                stat_reasons[result["reason"]] += 1
        state["all stats read" if all(read) else "no stat read" if not any(read) else "some stats read"] += 1
    print(f"modeled mods by stat reading: {dict(state)}")
    print(f"  stats read by row kind: {dict(kinds)}")
    print(f"  stats refused by lexicon reason ({sum(stat_reasons.values())}; they count against coverage):")
    for why, n in stat_reasons.most_common():
        print(f"    {n:4d} {why}")
    sockets = snapshot["sockets"]
    restricted = [s for s in sockets if s["anointment_only"] or s["sinister"]]
    print(f"sockets (IsJewelSocket): {len(sockets)}; tree sockets {len(sockets) - len(restricted)}; refused as sinister or "
          f"anointment-only (PassiveJewelSlots.SinisterJewelSocket, PassiveSkills.IsAnointmentOnly): "
          f"{[(s['graph_id'], s['id'], s['sinister'], s['anointment_only']) for s in restricted]}")
    asc = [s["id"] for s in sockets if s["id"].startswith("Ascendancy")]
    print(f"ascendancy nodes flagged as sockets (ascendancy allocation is not checked here): {asc}")
    if args.passives_hash:
        snap = passives.capture(args.install.resolve(), args.tools.resolve())
        pidx = passives.load(snap, args.passives_hash)
        jewels.check_pairing(index, pidx, snap["sources"])
        print(f"pairing with passives {args.passives_hash[:8]}: same build, all {len(sockets)} sockets are passive nodes")
    print("records", content_hash({"bases": bases, "reasons": dict(reasons), "state": dict(state),
                                   "stat_reasons": dict(stat_reasons), "sockets": [s["graph_id"] for s in sockets]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
