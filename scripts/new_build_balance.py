"""Balance changes between two client dumps as id: old -> new lines, from the tables that hold stats with their values.

    python scripts/new_build_balance.py <old dump> <new dump> <out file>

Stat and value columns are joined first, so a new stat in the middle of a list shows as one added stat. Per level tables are compared at
each level and printed at levels 1, 10, 20 and 30 with the number of levels that differ. The output holds client content: keep it local.
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from new_build_data import Dump  # noqa: E402

LEVELS = (1, 10, 20, 30)


def pairs(ids, values):
    """Counter-like list of (stat, value); a stat twice keeps both, a stat without a value keeps None."""
    out = defaultdict(list)
    for i, s in enumerate(ids):
        out[s].append(values[i] if i < len(values) else None)
    return {k: v[0] if len(v) == 1 else v for k, v in out.items()}


def delta(a, b):
    out = []
    for k in {**a, **b}:
        x, y = a.get(k, "-"), b.get(k, "-")
        if x != y:
            out.append(f"{k}: {x} -> {y}")
    return out


def by(rows, key):
    out = {}
    for r in rows:
        out.setdefault(key(r), []).append(r)
    return out


def main():
    old, new = Dump(sys.argv[1]), Dump(sys.argv[2])
    lines = []

    def both(table):
        return old.rows(table)[1], new.rows(table)[1]

    def emit(kind, key, parts):
        if parts:
            lines.append(f"{kind}\t{key}\t" + " ; ".join(parts))
    # skills: constant stats, other columns
    a, b = (by(r, lambda x: x["Id"]) for r in both("GrantedEffectStatSets"))
    stat_cols = ("ConstantStats", "ConstantStatsValues")
    for k in {**a, **b}:
        if k not in a or k not in b:
            lines.append(f"statset\t{k}\t{'new' if k in b else 'removed'}")
            continue
        x, y = a[k][0], b[k][0]
        d = delta(pairs(x[stat_cols[0]], x[stat_cols[1]]), pairs(y[stat_cols[0]], y[stat_cols[1]]))
        d += [f"{n}: {x[n]} -> {y[n]}" for n in x if n in y and n not in stat_cols and n != "ImplicitStats" and x[n] != y[n]]
        d += [f"-implicit {s}" for s in x["ImplicitStats"] if s not in y["ImplicitStats"]] + [f"+implicit {s}" for s in y["ImplicitStats"] if s not in x["ImplicitStats"]]
        emit("statset", k, d)
    # per level
    for table, owner, drop in (("GrantedEffectStatSetsPerLevel", "StatSet", ()), ("GrantedEffectsPerLevel", "GrantedEffect", ())):
        def flat(r):
            m = {n: v for n, v in r.items() if n not in ("AdditionalStats", "AdditionalStatsValues", "FloatStats", "FloatStatsValues", "BaseResolvedValues", "InterpolationBases", "StatInterpolations", owner)}
            if "AdditionalStats" in r:
                m.update({f"{k}": v for k, v in pairs(r["AdditionalStats"], r["AdditionalStatsValues"]).items()})
                m.update({f"{k} (float)": v for k, v in pairs(r["FloatStats"], [round(v, 4) for v in r["FloatStatsValues"]]).items()})
                m["resolved base values"] = r["BaseResolvedValues"]
                m["interpolation"] = r["StatInterpolations"]
            return m
        level = "GemLevel" if "GemLevel" in old.rows(table)[0] else "Level"
        A, B = (by(r, lambda x: x[owner] if isinstance(x[owner], str) else json.dumps(x[owner])) for r in both(table))
        for k in {**A, **B}:
            if k not in A or k not in B:
                lines.append(f"{table}\t{k}\t{'new' if k in B else 'removed'} levels {len((A.get(k) or B.get(k)))}")
                continue
            x, y = ({r[level]: flat(r) for r in t[k]} for t in (A, B))
            hit, show = Counter(), defaultdict(list)
            for lv in sorted({*x, *y}):
                p, q = x.get(lv), y.get(lv)
                if p is None or q is None:
                    hit["level row added" if p is None else "level row removed"] += 1
                    continue
                for n in {**p, **q}:
                    if p.get(n, "-") != q.get(n, "-"):
                        hit[n] += 1
                        if lv in LEVELS or len(x) <= 2:
                            show[n].append(f"L{lv} {p.get(n, '-')} -> {q.get(n, '-')}")
            emit(table, k, [f"{n} [{c} of {len(x)} levels] {', '.join(show[n])}" for n, c in hit.items()])
    # quality
    a, b = (by(r, lambda x: json.dumps(x.get("GrantedEffectsKey") or x.get("GrantedEffect"))) for r in both("GrantedEffectQualityStats"))
    for k in {**a, **b}:
        if a.get(k) != b.get(k):
            emit("quality", k, [json.dumps(a.get(k), ensure_ascii=False), "->", json.dumps(b.get(k), ensure_ascii=False)])
    # rows with Stat1..n / Stat1Value..n or Stats + Stat1Value
    def row_stats(r):
        m = {}
        if isinstance(r.get("Stats"), list):
            for i, s in enumerate(r["Stats"]):
                m[s] = r.get(f"Stat{i + 1}Value")
        for i in range(1, 9):
            if isinstance(r.get(f"Stat{i}"), str):
                m[r[f"Stat{i}"]] = r.get(f"Stat{i}Value")
        return m
    for table, skip in (("PassiveSkills", ("_col56", "_col59", "Icon_DDSFile", "FlavourText")), ("Mods", ("HASH16", "HASH32"))):
        a, b = (by(r, lambda x: x["Id"]) for r in both(table))
        for k in {**a, **b}:
            if k not in a or k not in b:
                r = (b.get(k) or a.get(k))[0]
                lines.append(f"{table}\t{k}\t{'new' if k in b else 'removed'} {r.get('Name') or ''} {json.dumps(row_stats(r))} domain {r.get('Domain')} type {r.get('GenerationType')}")
                continue
            x, y = a[k][0], b[k][0]
            d = delta(row_stats(x), row_stats(y))
            d += [f"{n}: {x[n]} -> {y[n]}" for n in x if n in y and n not in skip and not n.startswith("Stat") and x[n] != y[n]]
            emit(table, k, d)
    Path(sys.argv[3]).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(Counter(x.split("\t")[0] for x in lines))


if __name__ == "__main__":
    main()
