"""What two client copies give for every pinned capture: the row counts of its tables and the rows that changed, matched by id.

    python scripts/client_build_captures.py <old install> <new install> <tools> [--only NAME ...] [--keys 5] [--jobs 6]

A list whose entries carry an id is compared by id, any other list as a bag, so a row that only moved is no difference. The hashes and file
names of the source and the row numbers of client tables are left out. `scripts/switch_client_build.py renew` runs the same comparison before it writes a pin, and stops on `alarms`.
"""
import argparse
import importlib
import inspect
import json
import pkgutil
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer")]

SKIP = re.compile(r"(^|/)(steam_build|build|.*sha256|.*sha|.*hash|digest|sources?|provenance|client|files?|manifest)(/|$)", re.I)
ROW = re.compile(r"_rows?$")  # a row number of a client table: it moves without a change
KEYS = (("id",), ("Id",), ("skill",), ("key",), ("name",), ("effect",), ("stat",), ("metadata",), ("node",), ("graph_id",), ("effect_id",), ("effect_id", "level"),
        ("effect_id", "level", "part"), ("effect_id", "part"), ("effect_id", "gem_id"), ("base_id",), ("mod_id",))
VARIANTS = {
    "skill_costs:capture2": (), "skill_timing:capture2": (), "action_profiles:capture2": (), "client_stats:capture_support": (),
    "typed_v3:capture v4": ("v4",), "typed_v3:capture v3 links2": ("v3", True), "typed_v3:capture v4 links2": ("v4", True),
    "passives:capture options": (True,), "passives:capture tree": (False, True), "skill_conversions:capture links2": (True,),
    "client_constants:capture recovery": (True,), "client_constants:capture defence": (False, True),
    "skill_geometry:capture v3": (3,), "skill_geometry:capture v4": (4,), "damage_conversion:capture links2": (True,), "deployables:captures": (),
    "deployables:captures v4": ("v4",),
}
FULL, DROP = 10, 0.8  # a table of at least FULL rows that keeps less than DROP of them has lost too many


def jobs():
    """{label: (module, function, extra arguments)}: every capture(install, tools, ...) and the variants the scorer uses."""
    import pob2opt.catalog as package
    out = {}
    for info in pkgutil.iter_modules(package.__path__):
        m = importlib.import_module("pob2opt.catalog." + info.name)
        fn = getattr(m, "capture", None)
        if callable(fn) and fn.__module__ == m.__name__ and list(inspect.signature(fn).parameters)[:2] == ["install", "tools"]:
            out[info.name] = (info.name, "capture", (None,) if info.name == "client_values" else ())  # None: no comparison with the pinned texts
    for label, extra in VARIANTS.items():
        module, fn = label.split(" ")[0].split(":")
        out[label] = (module, fn, extra)
    return out


def pool(workers):
    """A process pool with a fresh process for each capture where Python can (3.11): a capture holds a lot of memory."""
    return ProcessPoolExecutor(workers, **({"max_tasks_per_child": 1} if sys.version_info >= (3, 11) else {}))


def capture(spec, install, tools):
    module, fn, extra = spec
    return getattr(importlib.import_module("pob2opt.catalog." + module), fn)(Path(install), Path(tools), *extra)


def shape(x):
    """x with lists turned into {id: entry} or bags, so that position does not count."""
    if isinstance(x, dict):
        return {str(k): shape(v) for k, v in x.items() if not SKIP.search(f"/{k}") and not ROW.search(str(k))}
    if not isinstance(x, (list, tuple)):
        return x
    rows = [shape(v) for v in x]
    if rows and all(isinstance(r, dict) for r in rows):
        for k in KEYS:
            ids = [tuple(r.get(x) for x in k) for r in rows]
            if all(isinstance(i, (str, int)) for t in ids for i in t) and len(set(ids)) == len(ids):
                return {" ".join(map(str, i)): r for i, r in zip(ids, rows)}
    if x and all(isinstance(r, (list, tuple)) and r and isinstance(r[0], str) for r in x) and len({r[0] for r in x}) == len(x) and any(len(r) > 1 for r in x):
        return {r[0]: ["row"] + [json.dumps(v, ensure_ascii=False, sort_keys=True, default=str) for v in r[1:]] for r in x}
    if len(x) <= 8 and all(not isinstance(v, (dict, list, tuple)) for v in x):
        return ["tuple", *x]  # a short list of plain values: a range or an argument list, position counts
    return {"bag": Counter(json.dumps(r, ensure_ascii=False, sort_keys=True, default=str) for r in rows)}


def walk(a, b, path=""):
    """(path, "changed", "removed" or "added") of every difference of two shapes; a row of a bag has its own text as the last step."""
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a) == {"bag"} == set(b):
            for kind, rows in (("removed", a["bag"] - b["bag"]), ("added", b["bag"] - a["bag"])):
                for row, n in rows.items():
                    yield from [(f"{path}/{row}", kind)] * n
            return
        for k in {**a, **b}:
            p = f"{path}/{k}"
            if k not in b:
                yield p, "removed"
            elif k not in a:
                yield p, "added"
            else:
                yield from walk(a[k], b[k], p)
    elif a != b:
        yield path, "changed"


def tables(snap, parts=False):
    """{name: rows} of the lists and objects of a snapshot. parts: it holds whole snapshots by name."""
    if parts:
        return {f"{k}/{name}": n for k, v in snap.items() for name, n in tables(v).items()}
    return {k: len(v) for k, v in snap.items() if isinstance(v, (dict, list, tuple)) and not SKIP.search(f"/{k}")}


def alarms(old, new):
    """Why the tables of a new snapshot look like a broken reader: one is gone, empty or has lost too many rows."""
    out = []
    for name, n in old.items():
        now = new.get(name, 0)
        if n and not now:
            out.append(f"{name} is {'empty' if name in new else 'gone'}, had {n} rows")
        elif n >= FULL and now < DROP * n:
            out.append(f"{name} drops from {n} to {now} rows")
    return out


def compare(job):
    """(label, {"tables", "kinds", "keys", "alarms"}) of one capture on two copies. keys: the first changed, added and removed ones."""
    label, spec, old, new, tools, limit = job
    got = []
    for name, install in (("old", old), ("new", new)):
        try:
            got.append(json.loads(json.dumps(capture(spec, install, tools), default=str)))
        except Exception as e:  # a reader that refuses is an answer
            return label, {"tables": {}, "kinds": {}, "keys": {}, "alarms": [f"refused on the {name} copy: {type(e).__name__}: {e}"[:400]] if name == "new" else [],
                           "note": f"refused on the {name} copy"}
    before, after = (tables(x, label.startswith("deployables:captures")) for x in got)
    keys = {}
    for path, kind in walk(*map(shape, got)):
        keys.setdefault(kind, []).append(path.lstrip("/"))
    return label, {"tables": {k: [before.get(k, 0), after.get(k, 0)] for k in {**before, **after}}, "kinds": {k: len(v) for k, v in keys.items()},
                   "keys": {k: v[:limit] for k, v in keys.items()}, "alarms": alarms(before, after)}


def report(old, new, tools, only=None, limit=5, workers=6):
    """Prints the comparison and returns {label: alarms} of the captures that have some."""
    todo = {k: v for k, v in jobs().items() if not only or k in only}
    found = {}
    with pool(workers) as ex:
        for label, r in ex.map(compare, [(k, v, str(old), str(new), str(tools), limit) for k, v in todo.items()]):
            show(label, r)
            if r["alarms"]:
                found[label] = r["alarms"]
    return found


def show(label, r):
    count = ", ".join(f"{n} {k}" for k, n in sorted(r["kinds"].items()))
    print(f"{label}: {count or r.get('note', 'the same')}", flush=True)
    moved = {k: v for k, v in r["tables"].items() if v[0] != v[1]}
    if r["tables"]:
        print("  rows: " + ", ".join(f"{k} {a}" if a == b else f"{k} {a} -> {b}" for k, (a, b) in (moved or r["tables"]).items()))
    for kind, paths in sorted(r["keys"].items()):
        print(f"  {kind}: " + "; ".join(p[:120] for p in paths) + (" ..." if r["kinds"][kind] > len(paths) else ""))
    for why in r["alarms"]:
        print("  STOP: " + why)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old", type=Path), ap.add_argument("new", type=Path), ap.add_argument("tools", type=Path)
    ap.add_argument("--only", nargs="*"), ap.add_argument("--keys", type=int, default=5), ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args()
    return 1 if report(a.old, a.new, a.tools, a.only, a.keys, a.jobs) else 0


if __name__ == "__main__":
    sys.exit(main())
