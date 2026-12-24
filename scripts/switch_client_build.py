"""Move the pinned snapshots from one client build to another. Prepared for Steam build 27615557; docs/specs/client-build-rules.md has the whole order.

    python scripts/switch_client_build.py measure <old install> <new install> <tools> <pins.json> [--jobs 6]
    python scripts/switch_client_build.py show <pins.json>
    python scripts/switch_client_build.py renew <new install> <tools> <pins.json> --write [--jobs 6]
    python scripts/switch_client_build.py records

  measure  hashes every capture on both copies (every catalog reader, its variants, the support wording) and writes {label: [old, new]}
  show     the pins in the code (package, scripts, tests) by file: which move, which stay, and which no capture gives
  renew    writes the pins into the code. A snapshot can hold the hash of another, so it reads the new copy again after each round until no
           pin moves. Without --write it only says what the first round would change
  records  the files under docs/evidence that hold an old pin and that the package, a test or a script names. Nothing under docs is written here

`renew` needs copies given by path; it never looks for the installed game. A pin that no capture gives is left alone and named.
"""
import argparse
import json
import pprint
import re
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "scripts")]
HASH = re.compile(r"\b[0-9a-f]{64}\b")
CODE = ("pob2-optimizer/*.py", "scripts/*.py", "tests/*.py")
WORDING = "support wording"
VALUES = "client_values"
VALUES_FILE = ROOT / "pob2-optimizer/pob2opt/catalog/client_values_pinned.py"


def capture(job):
    """(label, {part: hash}) of one capture, or (label, why it refused)."""
    label, spec, install, tools = job
    import importlib

    from pob2opt.domain.identity import content_hash
    try:
        if label == WORDING:
            return label, {"": wording(install, tools)}
        module, fn, extra = spec
        if label == VALUES:
            extra = (None,)  # no comparison with the pinned texts
        snap = getattr(importlib.import_module("pob2opt.catalog." + module), fn)(Path(install), Path(tools), *extra)
        return label, {k: content_hash(v) for k, v in snap.items()} if label.startswith("deployables:captures") else {"": content_hash(snap)}
    except Exception as e:  # a reader that refuses is an answer
        return label, f"{type(e).__name__}: {e}"


def wording(install, tools):
    from pob2opt.catalog import client_stats, deployables, hit_supports
    from pob2opt.evaluation.client_score import support_wording_hash
    damage = deployables.captures(Path(install), Path(tools), "v4")["damage"]
    client = client_stats.load_support(client_stats.capture(Path(install), Path(tools)), client_stats.capture_support(Path(install), Path(tools)))
    return support_wording_hash(hit_supports.game_requires(damage["supports"], client))


def sweep(install, tools, jobs):
    from new_build_catalogs import jobs as captures
    todo = {**captures(), WORDING: None}
    with ProcessPoolExecutor(jobs, max_tasks_per_child=1) as ex:
        return dict(ex.map(capture, [(k, v, str(install), str(tools)) for k, v in todo.items()]))


def flat(got):
    return {f"{k}/{part}".rstrip("/"): h for k, hs in got.items() if not isinstance(hs, str) for part, h in hs.items()}


def measure(a):
    old, new = sweep(a.old, a.tools, a.jobs), sweep(a.new, a.tools, a.jobs)
    for name, got in (("old", old), ("new", new)):
        for k, why in got.items():
            if isinstance(why, str):
                print(f"{name}: {k} refused: {why[:200]}")
    old, new = flat(old), flat(new)
    a.pins.write_text(json.dumps({k: [h, new.get(k)] for k, h in sorted(old.items())}, indent=1), encoding="utf-8")
    print(f"{len(old)} captures, {sum(new.get(k) not in (None, h) for k, h in old.items())} with a new hash, {len(old.keys() - new.keys())} only on the old copy")


def code():
    files = subprocess.run(["git", "ls-files", "--", *CODE], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    return [ROOT / f for f in files]


def replace(table):
    """Writes {old: new} into the code; the number of pins changed per file."""
    done = {}
    for f in code():
        text = f.read_bytes().decode("utf-8")
        n = sum(h in table for h in HASH.findall(text))
        if n:
            f.write_bytes(HASH.sub(lambda m: table.get(m[0], m[0]), text).encode("utf-8"))
            done[f.relative_to(ROOT).as_posix()] = n
    return done


def pinned_values(install, tools):
    """Writes the client values module again: it holds the whole snapshot."""
    from pob2opt.catalog import client_values
    from pob2opt.domain.identity import content_hash
    snap = client_values.capture(Path(install), Path(tools), None)
    head = VALUES_FILE.read_text(encoding="utf-8").split("DIGEST = ")[0]
    head = re.sub(r"Steam build \d+", f"Steam build {snap['sources']['steam_build']}", head)
    VALUES_FILE.write_text(f"{head}DIGEST = {content_hash(snap)!r}\nSNAPSHOT = {pprint.pformat(snap, width=150)}\n", encoding="utf-8", newline="\n")


def show(a):
    table = json.loads(a.pins.read_text(encoding="utf-8"))
    moves, stays = {o: n for o, n in table.values() if n not in (None, o)}, {o for o, n in table.values() if n == o}
    for f in code():
        found = HASH.findall(f.read_bytes().decode("utf-8"))
        if found:
            other = sorted({h[:12] for h in found if h not in moves and h not in stays})
            print(f"{f.relative_to(ROOT).as_posix()}: {sum(h in moves for h in found)} move, {sum(h in stays for h in found)} stay"
                  + (f", {len(other)} from no capture: {', '.join(other[:20])}" if other else ""))


def renew(a):
    want = {k: o for k, (o, _) in json.loads(a.pins.read_text(encoding="utf-8")).items()}
    if not a.write:
        show(a)
        return 0
    pinned_values(a.new, a.tools)
    for n in range(1, 9):
        got = sweep(a.new, a.tools, a.jobs)
        refused, now = {k: v for k, v in got.items() if isinstance(v, str)}, flat(got)
        table = {want[k]: h for k, h in now.items() if k in want and want[k] != h}
        print(f"round {n}: {len(table)} pins moved in {replace(table)}; refused: {refused}", flush=True)
        want.update({k: h for k, h in now.items() if k in want})
        if not table:
            return 1 if refused else 0
    print("the pins did not settle in 8 rounds")
    return 1


def records(a):
    names = subprocess.run(["git", "ls-files", "--", "docs/evidence"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    source = {f: f.read_text(encoding="utf-8") for f in code()}
    build = re.compile(r"\"?steam_build\"?: ?\"?27491293")
    for name in filter(None, names):
        text = (ROOT / name).read_bytes().decode("utf-8", "replace")
        if not (HASH.search(text) and build.search(text)):
            continue
        users = [f.relative_to(ROOT).as_posix() for f, t in source.items() if Path(name).name in t and Path(name).parent.name in t]
        if users:
            print(name, "<-", ", ".join(users))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("measure")
    p.add_argument("old", type=Path), p.add_argument("new", type=Path), p.add_argument("tools", type=Path), p.add_argument("pins", type=Path)
    p.add_argument("--jobs", type=int, default=6)
    sub.add_parser("show").add_argument("pins", type=Path)
    p = sub.add_parser("renew")
    p.add_argument("new", type=Path), p.add_argument("tools", type=Path), p.add_argument("pins", type=Path)
    p.add_argument("--jobs", type=int, default=6), p.add_argument("--write", action="store_true")
    sub.add_parser("records")
    a = ap.parse_args()
    return globals()[a.mode](a)


if __name__ == "__main__":
    sys.exit(main())
