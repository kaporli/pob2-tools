"""Move the pinned snapshots from one client build to another. Prepared for Steam build 27615557; docs/specs/client-build-rules.md has the whole order.

    python scripts/switch_client_build.py measure <old install> <new install> <tools> <pins.json> [--jobs 6]
    python scripts/switch_client_build.py show <pins.json>
    python scripts/switch_client_build.py renew <old install> <new install> <tools> <pins.json> --write [--accept NAME ...] [--jobs 6]
    python scripts/switch_client_build.py records <pins.json>
    python scripts/switch_client_build.py readdress <file> ...
    python scripts/switch_client_build.py run <pins.json> <script.py> [arguments ...]

  measure  hashes every capture on both copies (every catalog reader, its variants, the support wording) and writes {label: [old, new]}
  show     the pins in the code (package, scripts, tests) by file: which move, which stay, and which no capture gives
  renew    compares every capture of the two copies first and prints the rows of its tables and the changed, added and removed keys
           (`client_build_captures.py`). It writes nothing when a table is gone, empty or has lost more than a fifth of its rows, or a reader refuses,
           unless --accept names that capture. Then it writes the pins into the code. A snapshot can hold the hash of another, so it reads the new copy again after each round until no
           pin moves. Then it writes the snapshots under docs/evidence that the package, a test or a script opens and whose hash is an old pin, in
           the layout they had, and the final hashes into <pins.json>. Without --write it only says what would change. No other record is touched
  records  those snapshots, and the other records with an old build number that code names: evidence of that build, or to be made again by hand
  readdress  writes the build number and the addresses of the new build into the scripts named (table: docs/evidence/CLIENT-DIFF-388). Only for a
           script that is run on the new executable: a citation of the old build stays
  run      runs a check of this repository on the old copy after `renew`: a snapshot of the old copy passes for the pinned one, its build number stays

`renew` needs copies given by path; it never looks for the installed game. A pin that no capture gives is left alone and named.
The frozen P09 workloads stay on the build they were defined on (`FROZEN`).
"""
import argparse
import json
import os
import pprint
import re
import runpy
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "scripts")]
import client_build_captures as captures  # noqa: E402
HASH = re.compile(r"\b[0-9a-f]{64}\b")
CODE = ("pob2-optimizer/*.py", "scripts/*.py", "tests/*.py")
# The P09 workloads are a frozen benchmark: their definitions name monsters by row, and the suite holds their hashes. They keep their build.
FROZEN = ("pob2-optimizer/pob2opt/evaluation/workloads.py", "docs/evidence/P09-MODEL/")
WORDING = "support wording"
TABLE = ROOT / "docs/evidence/CLIENT-DIFF-388/addresses-27491293-27615557.csv"
BUILDS = re.fullmatch(r"addresses-(\d+)-(\d+)", TABLE.stem).groups()
VALUES_FILE = ROOT / "pob2-optimizer/pob2opt/catalog/client_values_pinned.py"


def capture(job):
    """(label, {part: hash}) of one capture, or (label, why it refused)."""
    label, spec, install, tools = job
    from pob2opt.domain.identity import content_hash
    try:
        if label == WORDING:
            return label, {"": wording(install, tools)}
        snap = captures.capture(spec, install, tools)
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
    todo = {**captures.jobs(), WORDING: None}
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
    return [ROOT / f for f in files if not f.startswith(FROZEN)]


def replace(table):
    """Writes {old: new} into the code; the number of pins changed per file. The build number beside a moved pin goes with it."""
    before, after = BUILDS
    done = {}
    for f in code():
        text = f.read_bytes().decode("utf-8")
        n = sum(h in table for h in HASH.findall(text))
        if n:
            lines = text.splitlines(keepends=True)
            for i, line in enumerate(lines):
                if any(h in table for h in HASH.findall(line)) or f.name == "modes.py":
                    lines[i] = HASH.sub(lambda m: table.get(m[0], m[0]), line).replace(before, after)
            f.write_bytes("".join(lines).encode("utf-8"))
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


def refusals(found, accepted):
    """Why the pins must not be written: the alarms of captures nobody accepted, and an accepted name without an alarm. found: {capture: alarms}."""
    return [f"{k}: {why}. Look at it, then --accept \"{k}\"" for k, reasons in found.items() if k not in accepted for why in reasons] + [
        f"--accept \"{k}\": this capture has no alarm" for k in accepted if k not in found]


def renew(a):
    first = {k: o for k, (o, _) in json.loads(a.pins.read_text(encoding="utf-8")).items()}
    want = dict(first)
    whole = snapshots({o: k for k, o in want.items()})
    if not a.write:
        show(a)
        print("snapshots to write:", *whole, sep="\n  ")
    found = captures.report(a.old, a.new, a.tools, workers=a.jobs)
    if stopped := refusals(found, a.accept):
        print(*stopped, "nothing was written", sep="\n")
        return 1
    if not a.write:
        return 0
    pinned_values(a.new, a.tools)
    for n in range(1, 9):
        got = sweep(a.new, a.tools, a.jobs)
        refused, now = {k: v for k, v in got.items() if isinstance(v, str)}, flat(got)
        table = {want[k]: h for k, h in now.items() if k in want and want[k] != h}
        print(f"round {n}: {len(table)} pins moved in {replace(table)}; refused: {refused}", flush=True)
        want.update({k: h for k, h in now.items() if k in want})
        if not table:
            specs = captures.jobs()
            with ProcessPoolExecutor(a.jobs, max_tasks_per_child=1) as ex:
                for name in ex.map(rewrite, [(n, specs[k], str(a.new), str(a.tools)) for n, k in whole.items()]):
                    print("written", name)
            a.pins.write_text(json.dumps({k: [o, want[k]] for k, o in first.items()}, indent=1), encoding="utf-8")
            return 1 if refused else 0
    print("the pins did not settle in 8 rounds")
    return 1


def named_records():
    """{record under docs/evidence: files of the code that name it and its folder}."""
    names = subprocess.run(["git", "ls-files", "--", "docs/evidence/*.json"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    source = {f.relative_to(ROOT).as_posix(): f.read_text(encoding="utf-8") for f in code()}
    users = {n: [f for f, t in source.items() if Path(n).name in t and Path(n).parent.name in t] for n in names}
    return {n: u for n, u in users.items() if u}


def snapshots(pins):
    """{record: capture} of the named records that hold one pinned snapshot whole. pins: {hash: label}."""
    from pob2opt.domain.identity import content_hash
    out = {}
    for name in named_records():
        if name.startswith(FROZEN):
            continue
        body = json.loads((ROOT / name).read_text(encoding="utf-8"))
        if isinstance(body, dict) and "schema" in body and content_hash(body) in pins:
            out[name] = pins[content_hash(body)]
    return out


def layout(text):
    """The `json.dumps` arguments and the end of file that give `text` again, else indented and sorted."""
    body, end = json.loads(text), "\n" if text.endswith("\n") else ""
    for sort in (True, False):
        for style in ({"indent": 1}, {"indent": 2}, {}, {"separators": (",", ":")}):
            for ascii_only in (False, True):
                kw = {**style, "sort_keys": sort, "ensure_ascii": ascii_only}
                if json.dumps(body, **kw) + end == text:
                    return kw, end
    return {"indent": 1, "sort_keys": True, "ensure_ascii": False}, "\n"


def rewrite(job):
    name, spec, install, tools = job
    snap = captures.capture(spec, install, tools)
    path = ROOT / name
    kw, end = layout(path.read_bytes().decode("utf-8").replace("\r\n", "\n"))
    path.write_text(json.dumps(snap, **kw) + end, encoding="utf-8", newline="\n")
    return name


def records(a):
    pins = {o: k for k, (o, _) in json.loads(a.pins.read_text(encoding="utf-8")).items()}
    whole, build = snapshots(pins), re.compile(r'"steam_build": ?"?27491293|"build": ?"?27491293')
    for name, label in whole.items():
        print(f"snapshot {name} ({label})")
    for name, users in named_records().items():
        if name not in whole and build.search((ROOT / name).read_text(encoding="utf-8")):
            print(f"record   {name} <- {', '.join(users)}")


def readdress(a):
    rows = dict(line.split(",")[:2] for line in TABLE.read_text(encoding="utf-8").splitlines()[1:])
    for f in a.files:
        text = f.read_bytes().decode("utf-8")
        gone = sorted({x for x in re.findall(r"\b0x[0-9a-f]{5,8}\b", text) if not rows.get(x)})
        text = re.sub(r"\b0x[0-9a-f]{5,8}\b", lambda m: rows.get(m[0]) or m[0], text).replace(*BUILDS)
        f.write_bytes(text.encode("utf-8"))
        print(f, "not in the table: " + ", ".join(gone) if gone else "done")


def as_pinned(pins):
    """Gives `content_hash` the map from the old snapshots to the pins of the new ones, before anything imports it. A snapshot that names the hash
    of another then names the new pin; it is known by its own hash with the old one put back."""
    from pob2opt.domain import identity
    plain, table = identity.content_hash, {o: n for o, n in pins.values() if n}
    back = {n: o for o, n in table.items()}

    def old_names(x):
        if isinstance(x, dict):
            return {k: old_names(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return type(x)(map(old_names, x)) if any(isinstance(v, (dict, list, tuple, str)) for v in x) else x
        return back.get(x, x) if isinstance(x, str) else x

    def content_hash(value):
        h = plain(value)
        if h not in table and isinstance(value, dict) and "schema" in value:
            return table.get(plain(old_names(value)), h)
        return table.get(h, h)
    identity.content_hash = content_hash


def run(a):
    os.environ["POB2_SNAPSHOTS"] = str(a.pins.resolve().with_suffix(".old-snapshots"))  # apart from the kept captures of a normal run
    as_pinned(json.loads(a.pins.read_text(encoding="utf-8")))
    sys.argv = a.command
    runpy.run_path(a.command[0], run_name="__main__")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("measure")
    p.add_argument("old", type=Path), p.add_argument("new", type=Path), p.add_argument("tools", type=Path), p.add_argument("pins", type=Path)
    p.add_argument("--jobs", type=int, default=6)
    sub.add_parser("show").add_argument("pins", type=Path)
    p = sub.add_parser("renew")
    p.add_argument("old", type=Path), p.add_argument("new", type=Path), p.add_argument("tools", type=Path), p.add_argument("pins", type=Path)
    p.add_argument("--jobs", type=int, default=6), p.add_argument("--write", action="store_true")
    p.add_argument("--accept", action="append", default=[], metavar="NAME", help="a capture whose alarm was looked at")
    sub.add_parser("records").add_argument("pins", type=Path)
    sub.add_parser("readdress").add_argument("files", type=Path, nargs="+")
    p = sub.add_parser("run")
    p.add_argument("pins", type=Path), p.add_argument("command", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    return globals()[a.mode](a)


if __name__ == "__main__":
    sys.exit(main())
