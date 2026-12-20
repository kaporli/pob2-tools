"""Join the engine and PoB damage chains of the P09 reference candidate into `damage-gap.json` (#302). Development tool.

Inputs: the output of `p09_damage_breakdown.py` (engine) and of `p09_damage_breakdown_pob.py` (PoB, oracle only; the as-exported run
and the run with the off-tree and unmapped nodes emptied). Per strike, both sides are cut into the same stages:
  Q0 weapon base (sum of the weapon's per-type average damage)
  Q1 after the skill's base multiplier, gain-as and conversion (before increases)
  Q2 after increased damage     Q3 after more damage (the non-crit hit)
  Q4 after critical hits        Q5 after enemy mitigation (the average hit)
The factor of a stage is (PoB quantity / engine quantity) divided by the previous stage's ratio, so the factors multiply to the
observed ratio exactly. The engine's pre-increase values are its ranges divided by its applied increases and more (its own rows).

Usage: python scripts/p09_damage_gap.py --engine e.json --pob pob.json --pob-parity pobp.json --out damage-gap.json
"""
import argparse
import json
from pathlib import Path

TYPES = ("physical", "cold", "fire", "lightning")


def engine_side(e):
    rows = lambda key: [float(v) for _, v in e["applied"].get(key, {"items": []})["items"]]  # noqa: E731
    inc = {t: sum(rows("Damage|INC")) + sum(rows(t.capitalize() + "Damage|INC")) for t in TYPES}
    more = 1.0
    for v in rows("Damage|MORE"):  # MORE rows multiply
        more *= 1 + v / 100
    ranges = {t: (lo + hi) / 2 for t, lo, hi in e["ranges"]}
    before = dict(e["before"])
    after = dict(e["after"])
    q3 = sum(ranges.values())
    weapon = {t: e["weapon_avg"].get(t, 0.0) for t in TYPES}
    q2 = {t: ranges[t] / more for t in TYPES}
    q1 = {t: q2[t] / (1 + inc[t] / 100) for t in TYPES}
    return {"inc_pct": inc, "more": more, "q1": q1, "q2": q2, "q3": ranges, "q4": before, "q5": after,
            "crit_chance": e["crit_pct"] / 100, "crit_multiplier": e["crit_multiplier"], "weapon": weapon,
            "mitigation": {t: after[t] / before[t] for t in TYPES}}


def pob_side(p):
    m, st = p["mh"], p["stats"]
    c = m["CritChance"] / 100
    q1, q2, q3, q4, q5, mit = {}, {}, {}, {}, {}, {}
    for t in TYPES:
        T = t.capitalize()
        base = (m[T + "SummedMinBase"] + m[T + "SummedMaxBase"]) / 2
        inc, more = p["sums"][T + "_inc"], p["sums"][T + "_more"]
        q1[t], q3[t] = base, m[T + "StoredHitAvg"]
        q2[t] = q3[t] / more
        eff = m[T + "EffMult"]
        q4[t] = (1 - c) * m[T + "StoredHitAvg"] + c * m[T + "StoredCritAvg"]
        q5[t] = (1 - c) * m[T + "HitAverage"] + c * m[T + "CritAverage"]  # PoB's own mitigated hit and crit averages
        mit[t] = q5[t] / q4[t]
    weapon = {t: (st[t.capitalize() + "MinOnWeapon 1"] + st[t.capitalize() + "MaxOnWeapon 1"]) / 2 for t in TYPES}
    return {"inc_pct": {t: p["sums"][t.capitalize() + "_inc"] for t in TYPES}, "more": p["sums"]["Physical_more"], "q1": q1, "q2": q2,
            "q3": q3, "q4": q4, "q5": q5, "crit_chance": c, "crit_multiplier": m["CritMultiplier"], "weapon": weapon, "mitigation": mit,
            "average_hit": m["AverageHit"]}


def stages(eng, pob):
    tot = lambda side, k: sum(side[k].values())  # noqa: E731
    # Increased damage applies to Q1 per type, so that stage is Q1 * (1 + inc) per type.
    inc = lambda side: sum(side["q1"][t] * (1 + side["inc_pct"][t] / 100) for t in TYPES)  # noqa: E731
    seq = [("Q0 weapon base", sum(pob["weapon"].values()), sum(eng["weapon"].values())),
           ("Q1 base multiplier, gain-as, conversion", tot(pob, "q1"), tot(eng, "q1")),
           ("Q2 increased damage", inc(pob), inc(eng)),
           ("Q3 more damage", tot(pob, "q3"), tot(eng, "q3")),
           ("Q4 critical hits", tot(pob, "q4"), tot(eng, "q4")),
           ("Q5 enemy mitigation (average hit)", tot(pob, "q5"), tot(eng, "q5"))]
    out, prev = [], 1.0
    for name, p, e in seq:
        ratio = p / e
        out.append({"stage": name, "pob": round(p, 2), "engine": round(e, 2), "ratio_pob_over_engine": round(ratio, 4),
                    "factor": round(ratio / prev, 4)})
        prev = ratio
    return out


# Engine-side status of the rows behind each stage (from the engine's applied and unapplied rows and the importer listing; PoB rows
# are from the PoB modifier sources). Written by hand from the two dumps; the numbers above are computed.
ATTRIBUTION = {
    "Q0 weapon base": [
        "unmapped: weapon `Adds 121 to 182 Cold Damage` (fractured): no client mod holds this pair. PoB counts it; factor about 1.43 of this stage.",
        "not scored by the engine: item quality (Quality 20 on the weapon, docs/specs/client-score.md); PoB's weapon physical is 81..135 against the engine's 68..113 (about 1.19; the part from quality is not separated). About 1.03 of this stage after the cold line."],
    "Q1 base multiplier, gain-as, conversion": [
        "not attributed. The engine applies the glove gain-as physical 13 percent, node 7809 gain-as cold and lightning 4 percent (PoB lists only the 13 percent); the skill's base multiplier is the same row on both sides. The engine's pre-increase value is derived (ranges divided by its applied increases and more), so this stage carries that derivation."],
    "Q2 increased damage": [
        "PoB sums 125 percent damage (cold 211, lightning 165) against the engine's 91 (cold 123).",
        "unapplied, condition not supplied (the reference passes no conditions): tree 28835 (12, Herald) and 56847 (12, Herald), 56453 (40, full life), the Herald elemental 40 percent of 28044. PoB applies the first three.",
        "applied by the engine only: tree 36931 (25, drifted value); tree 1420 is 20 in the engine and 15 in PoB."],
    "Q3 more damage": [
        "unmapped: support Close Combat II (18 percent more in PoB; not in the support catalog: cost multiplier 120 and a scope word without a readable description). 1.53 against 1.30 is exactly 1.18."],
    "Q4 critical hits": [
        "PoB as exported: crit chance 80.58 against 33.28, multiplier 4.14 against 4.84. PoB's 245 percent increased crit chance includes the six dead client rows (45702, 54983, 55621, 61333, 38537, 46197) and 61601, 4157, 38541, 55088: the seed allocates them in tree 0_5, where PoB counts them; the client has no live row for them (#303).",
        "unapplied: crit multiplier rows gated by a condition (3336, 30615, 36231 power charge consumed, 17548 not crit recently), base crit +100 of 39369 (value scale 1/100 not converted; the row is off the 1.0 tree).",
        "PoB with the off-tree and unmapped seed nodes emptied (`damage-pob-nodes-emptied.json`): crit chance 40.94, multiplier 3.72; this stage then favours the engine (0.93) because its multiplier is higher."],
    "Q5 enemy mitigation (average hit)": [
        "unmodelled: PoB's enemy takes 24 percent increased damage from PoB source WolfPounceMarkPlayer (the seed has a Pounce group with Mark for Death II); the engine has no such row. The rest is armour on physical (engine 0.870) and the 50 percent elemental resistance (0.50), the same enemy values on both sides."],
}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--engine", type=Path, required=True)
    ap.add_argument("--pob", type=Path, required=True)
    ap.add_argument("--pob-parity", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--merge-key", help="store the result under this key of the existing --out file (damage-gap.json holds both sets)")
    ap.add_argument("--attribution", type=Path, help="JSON file {stage: [lines]} replacing the built-in set A attribution")
    a = ap.parse_args(argv)
    e = engine_side(json.loads(a.engine.read_text(encoding="utf-8")))
    res = {"engine_average_hit": sum(e["q5"].values())}
    for key, path in (("as_exported", a.pob), ("nodes_emptied", a.pob_parity)):
        p = pob_side(json.loads(path.read_text(encoding="utf-8")))
        st = stages(e, p)
        prod = 1.0
        for s in st:
            prod *= s["factor"]
        c_only = (1 + p["crit_chance"] * (e["crit_multiplier"] - 1)) / (1 + e["crit_chance"] * (e["crit_multiplier"] - 1))
        res[key] = {"pob_average_hit": p["average_hit"], "observed_ratio": p["average_hit"] / res["engine_average_hit"], "factors_product": prod,
                    "stages": st, "crit": {"pob_chance": p["crit_chance"], "engine_chance": e["crit_chance"], "pob_multiplier": p["crit_multiplier"],
                                           "engine_multiplier": e["crit_multiplier"], "chance_factor_at_engine_multiplier": round(c_only, 4)},
                    "pob_inc_pct": p["inc_pct"], "pob_more": p["more"], "pob_mitigation": {k: round(v, 4) for k, v in p["mitigation"].items()}}
    res["engine_inc_pct"], res["engine_more"] = e["inc_pct"], e["more"]
    res["engine_mitigation"] = {k: round(v, 4) for k, v in e["mitigation"].items()}
    res["engine_weapon_avg"], res["pob_weapon_avg"] = e["weapon"], pob_side(json.loads(a.pob.read_text(encoding="utf-8")))["weapon"]
    res["attribution"] = json.loads(a.attribution.read_text(encoding="utf-8")) if a.attribution else ATTRIBUTION
    res["note"] = ("Per strike on the benchmark enemy (armour 8063, evasion 1175, resistance 50/50/50/0, level 82; the PoB export's enemy reads back as the same). "
                   "11 strikes per use on both sides, so the per-use ratio is the per-strike ratio. PoB is an oracle only.")
    shown = res
    if a.merge_key:
        whole = json.loads(a.out.read_text(encoding="utf-8")) if a.out.exists() else {}
        whole[a.merge_key], shown = res, res
        res = whole
    a.out.write_text(json.dumps(res, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: shown[k] for k in ("as_exported", "nodes_emptied")}, indent=1)[:3500])


if __name__ == "__main__":
    main()
