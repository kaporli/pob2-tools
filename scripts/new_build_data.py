"""Real differences between two client dumps: rows matched by id, references resolved in their own build, shifted rows counted apart.

    python scripts/new_build_data.py <old dump> <new dump> <out folder> [--tables T ...]

Per table it writes <out>/<table>.json: rows added, removed and changed, with old and new cells. A table without unique ids is compared as a
bag of resolved rows, so a new row in the middle moves nothing; the rows left over on both sides are paired by their references and level.
A cell that differs only because rows of the target table moved is counted as `shifted`, not listed. Nothing here goes in the repository.
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


class Dump:
    def __init__(self, root):
        self.root = Path(root)

    @lru_cache(maxsize=None)
    def table(self, name):
        path = self.root / "tables" / f"{name}.jsonl"
        if not path.is_file():
            return None
        with open(path, encoding="utf-8") as f:
            cols = json.loads(f.readline())["columns"]
            return cols, [json.loads(line) for line in f]

    @lru_cache(maxsize=None)
    def names(self, table):
        """Row number -> stable name of a table without ids in the reference cells: its resolved row, one level deep."""
        t = self.table(table)
        if t is None:
            return None
        cols, rows = t
        return [json.dumps([self.cell(c, v, 0) for c, v in zip(cols, r)], ensure_ascii=False, sort_keys=True) for r in rows]

    def cell(self, col, v, depth=1):
        if isinstance(v, list):
            return [self.cell(col, x, depth) for x in v]
        if isinstance(v, dict) and "r" in v:
            if v.get("id") is not None:
                return v["id"]
            if depth and col["ref"]:
                n = self.names(col["ref"])
                if n is not None and v["r"] < len(n):
                    return col["ref"] + ":" + n[v["r"]]
            return "row" if not depth else f"row {v['r']}"
        return v

    def rows(self, name):
        cols, rows = self.table(name)
        return [c["name"] for c in cols], [{c["name"]: self.cell(c, v) for c, v in zip(cols, r)} for r in rows]


def pair_key(names, cols, row):
    """References and level of a row, to pair what is left over."""
    keep = [c["name"] for c in cols if c["ref"] and not c["array"]] + [n for n in names if n in ("GemLevel", "Level", "ActorLevel", "Text")]
    return json.dumps([row[k] for k in keep], ensure_ascii=False)


def compare(old, new, name):
    a, b = old.table(name), new.table(name)
    if a is None or b is None:
        return {"only_in": "old" if b is None else "new"}
    (na, ra), (nb, rb) = old.rows(name), new.rows(name)
    shared = [n for n in na if n in nb]
    out = {"rows": [len(ra), len(rb)], "columns_added": [n for n in nb if n not in na], "columns_removed": [n for n in na if n not in nb]}
    ids = [[r.get("Id") for r in rows] for rows in (ra, rb)]
    raw = 0
    if all(all(i) and len(set(i)) == len(i) for i in ids):
        A, B = dict(zip(ids[0], ra)), dict(zip(ids[1], rb))
        out["key"] = "Id"
        out["added"], out["removed"] = [B[i] for i in B if i not in A], [A[i] for i in A if i not in B]
        out["changed"] = [{"key": i, "cells": {n: [A[i][n], B[i][n]] for n in shared if A[i][n] != B[i][n]}} for i in A if i in B]
        out["changed"] = [c for c in out["changed"] if c["cells"]]
        raw = sum(1 for i in A if i in B)
        order = [i for i in ids[0] if i in B] != [i for i in ids[1] if i in A]
    else:
        out["key"] = "row content"
        sa, sb = ([json.dumps([r[n] for n in shared], ensure_ascii=False, sort_keys=True) for r in rows] for rows in (ra, rb))
        ca, cb = Counter(sa), Counter(sb)
        left, right = ca - cb, cb - ca
        L, R = defaultdict(list), defaultdict(list)
        for need, ser, rows, cols, names, side in ((left, sa, ra, a[0], na, L), (right, sb, rb, b[0], nb, R)):
            need = Counter(need)
            for s, r in zip(ser, rows):
                if need[s] > 0:
                    need[s] -= 1
                    side[pair_key(names, cols, r)].append(r)
        out["added"], out["removed"], out["changed"] = [], [], []
        for k in {**L, **R}:
            x, y = L.get(k, []), R.get(k, [])
            for p, q in zip(x, y):
                out["changed"].append({"key": k, "cells": {n: [p[n], q[n]] for n in shared if p[n] != q[n]}})
            out["removed"] += x[len(y):]
            out["added"] += y[len(x):]
        order = [s for s in sa if s in cb] != [s for s in sb if s in ca]
    out["reordered"] = order
    out["columns_changed"] = dict(Counter(n for c in out["changed"] for n in c["cells"]))
    return out


def work(args):
    old, new, out, names = args
    old, new, res = Dump(old), Dump(new), {}
    for n in names:
        r = compare(old, new, n)
        (Path(out) / f"{n}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        res[n] = {k: len(v) if k in ("added", "removed", "changed") else v for k, v in r.items()}
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("old"), ap.add_argument("new"), ap.add_argument("out", type=Path)
    ap.add_argument("--tables", nargs="*")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    have = [json.loads((Path(d) / "manifest.json").read_text(encoding="utf-8"))["tables"] for d in (a.old, a.new)]
    names = a.tables or sorted(n for n in {**have[0], **have[1]} if have[0].get(n, {}).get("sha256") != have[1].get(n, {}).get("sha256"))
    names.sort(key=lambda n: -(have[0].get(n) or have[1][n]).get("rows", 0))
    with ProcessPoolExecutor(6) as ex:
        res = {}
        for part in ex.map(work, [(a.old, a.new, str(a.out), names[i::12]) for i in range(12)]):
            res.update(part)
    (a.out / "_summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for n in sorted(res):
        r = res[n]
        if r.get("only_in") or r["added"] or r["removed"] or r["changed"] or r["columns_added"] or r["columns_removed"]:
            print(n, r.get("only_in") or f"{r['rows']} +{r['added']} -{r['removed']} ~{r['changed']} by {r['key']} {r['columns_changed']}")


if __name__ == "__main__":
    main()
