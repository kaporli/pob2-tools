"""Every catalog reader on two client copies: which readers refuse, and what differs in what they return, matched by id.

    python scripts/new_build_catalogs.py <old install> <new install> <tools> <out folder> [--only NAME ...] [--jobs 6]

A list whose entries carry an id is compared by id, any other list as a bag, so a row that only moved is no difference. Numbers that are row
numbers of `Stats` are recognised by the id behind them (both dumps are given with --stats). The output holds client content: keep it local.
"""
import argparse
import importlib
import inspect
import json
import pkgutil
import re
import sys
import time
import traceback
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "scripts")]

SKIP = re.compile(r"(^|/)(steam_build|build|.*sha256|.*sha|.*hash|digest|sources?|provenance|client|files?|manifest)(/|$)", re.I)
KEYS = ("id", "Id", "skill", "key", "name", "effect", "stat", "metadata", "node", "graph_id")
VARIANTS = {
    "skill_costs:capture2": (), "skill_timing:capture2": (), "action_profiles:capture2": (), "client_stats:capture_support": (),
    "typed_v3:capture v4": ("v4",), "typed_v3:capture v3 links2": ("v3", True), "typed_v3:capture v4 links2": ("v4", True),
    "passives:capture options": (True,), "passives:capture tree": (False, True), "skill_conversions:capture links2": (True,),
    "client_constants:capture recovery": (True,), "client_constants:capture defence": (False, True),
    "skill_geometry:capture v3": (3,), "skill_geometry:capture v4": (4,), "damage_conversion:capture links2": (True,), "deployables:captures": (),
    "deployables:captures v4": ("v4",),
}


def jobs():
    """{label: (module, function, extra arguments)}: every capture(install, tools, ...) and the variants the scorer uses."""
    import pob2opt.catalog as package
    out = {}
    for info in pkgutil.iter_modules(package.__path__):
        m = importlib.import_module("pob2opt.catalog." + info.name)
        fn = getattr(m, "capture", None)
        if callable(fn) and fn.__module__ == m.__name__ and list(inspect.signature(fn).parameters)[:2] == ["install", "tools"]:
            out[info.name] = (info.name, "capture", ())
    for label, extra in VARIANTS.items():
        module, fn = label.split(" ")[0].split(":")
        out[label] = (module, fn, extra)
    return out


def shape(x):
    """x with lists turned into {id: entry} or bags, so that position does not count."""
    if isinstance(x, dict):
        return {str(k): shape(v) for k, v in x.items()}
    if not isinstance(x, (list, tuple)):
        return x
    rows = [shape(v) for v in x]
    if rows and all(isinstance(r, dict) for r in rows):
        for k in KEYS:
            ids = [r.get(k) for r in rows]
            if all(isinstance(i, (str, int)) for i in ids) and len(set(ids)) == len(ids):
                return {f"{k}={i}": r for i, r in zip(ids, rows)}
    if x and all(isinstance(r, (list, tuple)) and r and isinstance(r[0], str) for r in x) and len({r[0] for r in x}) == len(x) and any(len(r) > 1 for r in x):
        return {r[0]: ["row"] + [json.dumps(v, ensure_ascii=False, sort_keys=True, default=str) for v in r[1:]] for r in x}
    if len(x) <= 8 and all(not isinstance(v, (dict, list, tuple)) for v in x):
        return ["tuple", *x]  # a short list of plain values: a range or an argument list, position counts
    return {"bag": Counter(json.dumps(r, ensure_ascii=False, sort_keys=True, default=str) for r in rows)}


def walk(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a) == {"bag"} == set(b):
            gone, come = a["bag"] - b["bag"], b["bag"] - a["bag"]
            for v, n in gone.items():
                yield path, "removed", v, n
            for v, n in come.items():
                yield path, "added", n, v
            return
        for k in {**a, **b}:
            p = f"{path}/{k}"
            if SKIP.search(p):
                continue
            if k not in b:
                yield p, "removed", a[k], None
            elif k not in a:
                yield p, "added", None, b[k]
            else:
                yield from walk(a[k], b[k], p)
    elif a != b:
        yield path, "changed", a, b


def run(label, spec, old, new, tools, out):
    module, fn, extra = spec
    res, got = {"label": label}, []
    for side, install in (("old", old), ("new", new)):
        t = time.time()
        try:
            m = importlib.import_module("pob2opt.catalog." + module)
            snap = getattr(m, fn)(Path(install), Path(tools), *extra)
            from pob2opt.domain.identity import content_hash
            snap = json.loads(json.dumps(snap, default=str))
            res[side + "_hash"] = content_hash(snap)
            got.append(snap)
        except Exception as e:  # a reader that refuses is a result
            res[side + "_error"] = f"{type(e).__name__}: {e}"[:1500]
            res[side + "_trace"] = traceback.format_exc()[-1500:]
        res[side + "_seconds"] = round(time.time() - t, 1)
    if len(got) == 2:
        rows = [list(r) for r in walk(shape(got[0]), shape(got[1]))]
        res["differ"] = len(rows)
        res["kinds"] = dict(Counter(r[1] for r in rows))
        name = re.sub(r"\W+", "_", label)
        (Path(out) / f"{name}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=0, default=str), encoding="utf-8")
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("old"), ap.add_argument("new"), ap.add_argument("tools"), ap.add_argument("out", type=Path)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    todo = {k: v for k, v in jobs().items() if not a.only or k in a.only}
    done = []
    with ProcessPoolExecutor(a.jobs) as ex:
        for f in as_completed([ex.submit(run, k, v, a.old, a.new, a.tools, str(a.out)) for k, v in todo.items()]):
            r = f.result()
            done.append(r)
            print(r["label"], r.get("old_error", "")[:200] and "OLD " + r["old_error"][:200], r.get("new_error", "")[:300] and "NEW REFUSES " + r["new_error"][:300],
                  r.get("differ"), r.get("kinds"), r["old_seconds"], r["new_seconds"], flush=True)
    (a.out / "_summary.json").write_text(json.dumps(sorted(done, key=lambda r: r["label"]), indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
