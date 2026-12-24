"""Run a check of this repository on another client build as if its snapshots were the pinned ones, without touching a pin.

    python scripts/new_build_run.py pins <old install> <new install> <tools> <map.json> [--jobs 6]
    python scripts/new_build_run.py run <map.json> <script.py> [arguments ...]

`pins` captures every catalog on both installs and maps the content hash of each new snapshot to that of the old one, until nothing changes
(a snapshot can hold the hash of another). `run` gives `content_hash` that map and runs the script: a pin compares equal, the numbers behind
it are the new ones, and a digest that comes out the same means no scored value moved. Old formulas on new data; never a way to renew a pin.
"""
import argparse
import json
import runpy
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "scripts")]


def patch(table):
    from pob2opt.domain import identity
    plain = identity.content_hash

    def content_hash(value):
        h = plain(value)
        return table.get(h, h)
    identity.content_hash = content_hash
    return plain


def capture(job):
    label, (module, fn, extra), install, tools, table = job
    import importlib
    plain = patch(table)
    try:
        snap = getattr(importlib.import_module("pob2opt.catalog." + module), fn)(Path(install), Path(tools), *extra)
        if label.startswith("deployables:captures"):
            return label, {k: plain(v) for k, v in snap.items()}
        return label, {"": plain(snap)}
    except Exception as e:
        return label, f"{type(e).__name__}: {e}"


def pins(a):
    from new_build_catalogs import jobs
    todo = jobs()

    def sweep(install, table, labels):
        with ProcessPoolExecutor(a.jobs, max_tasks_per_child=1) as ex:
            return dict(ex.map(capture, [(k, todo[k], install, a.tools, table) for k in labels]))
    want = {k: h for k, h in sweep(a.old, {}, todo).items() if not isinstance(h, str)}
    table, labels = {}, list(want)
    for r in range(6):
        got = sweep(a.new, table, labels)
        fresh = {h: want[k][part] for k, hs in got.items() if not isinstance(hs, str) for part, h in hs.items() if h != want[k][part] and h not in table}
        print(f"round {r}: {len(fresh)} new hashes; refused {[k for k, h in got.items() if isinstance(h, str)]}", flush=True)
        if not fresh:
            break
        table.update(fresh)
    a.map.write_text(json.dumps(table, indent=0), encoding="utf-8")


def main():
    if sys.argv[1:2] == ["run"]:
        table, script = json.loads(Path(sys.argv[2]).read_text()), sys.argv[3]
        patch(table)
        sys.argv = sys.argv[3:]
        runpy.run_path(script, run_name="__main__")
        return
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("pins",))
    ap.add_argument("old"), ap.add_argument("new"), ap.add_argument("tools"), ap.add_argument("map", type=Path)
    ap.add_argument("--jobs", type=int, default=6)
    pins(ap.parse_args())


if __name__ == "__main__":
    main()
