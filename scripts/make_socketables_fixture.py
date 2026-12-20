"""Cut a small `catalog.socketables/1` fixture out of a captured snapshot (tests only; no client needed to run the tests).

Keeps the real classes, categories, limits, gate and types, one base per item class and a few cores with the stat text of the
stats they use.
Usage: python -m pob2opt.catalog.socketables --install ... --tools ... --out full.json
       python scripts/make_socketables_fixture.py full.json tests/socketables_subset.json
"""
import json
import sys

CORES = ("RuneStrength", "RuneEnhance", "RuneFire", "SoulCoreCrit", "SoulCoreChaos", "IdolSpecial7", "TalismanFox", "IdolPanther")


def cut(full):
    cores = {k: v for k, v in full["cores"].items() if k.rsplit("/", 1)[-1] in CORES}
    if len(cores) != len(CORES):
        raise SystemExit("a wanted core is missing")
    bases = {}
    for base, cls in full["bases"].items():
        bases.setdefault(cls, base)
    stats = {s for c in cores.values() for r in c["rows"] for s, _ in r["stats"] + r["bonded"]}
    stats |= {t["effect_stat"] for t in full["types"].values() if t["effect_stat"]}
    stats |= {full["max_sockets_stat"], full["has_sockets_stat"], full["extra_socket"]["stat"], full["idol_unlock_stat"], *full["as_if"]}
    names = {b: n for n, ids in full["base_names"].items() for b in ids}
    return {**{k: full[k] for k in ("schema", "max_sockets_stat", "has_sockets_stat", "extra_socket", "idol_unlock_stat", "as_if", "named_limits",
                                          "gate", "types", "limits", "categories", "classes")},
            "bases": dict(sorted((b, c) for c, b in bases.items())),
            "base_names": {names[b]: [b] for b in sorted(bases.values())},
            "cores": cores, "stat_text": {s: full["stat_text"][s] for s in sorted(stats)},
            "sources": {"steam_build": full["sources"]["steam_build"], "cut_from": "full capture, see docs/evidence/engine-runes"}}


if __name__ == "__main__":
    out = cut(json.load(open(sys.argv[1], encoding="utf-8")))
    with open(sys.argv[2], "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, sort_keys=True, indent=1)
        f.write("\n")
