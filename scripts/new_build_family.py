"""Every score check of a model family on two client builds, the new one with the old formulas (new_build_run.py), and what differs.

    python scripts/new_build_family.py run <install> <tools> <map.json or -> <out dir> <old|new> [check ...]
    python scripts/new_build_family.py compare <out dir>

`run` captures the snapshots a check wants, then writes <check>-<old|new>.json and .txt. Run `old` first: the dot check of the new build takes
its hashes from there. `compare` prints the values that differ, without digests. A check takes minutes: run it in the background.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence"
CAPTURES = {"ailments": {"--snapshot": "ailments", "--dot-snapshot": "skill_dot"}, "elemental": {"--snapshot": "elemental_ailments"},
            "item_properties": {"--snapshot": "item_properties", "--socketables": "socketables"}}
FILES = {"block": "BLOCK-372/block-snapshot.json", "on_block": "BLOCK-372/block-snapshot.json", "stun": "stun/stun-snapshot.json",
         "debuffs": "enemy-debuffs/snapshot.json"}
HASHES = {"dot": {"--ailments": "ailments", "--dot-rules": "dot_rules"}}
CHECKS = ("ailments", "ascendancy", "aura", "block", "damage_conversion", "debuffs", "defence3", "dot", "dreamers_wrath", "elemental", "flat_added",
          "held_buffs", "item_properties", "minion", "movement", "on_block", "spirit", "stun", "sustain", "timing")


def run(install, tools, table, out, side, *checks):
    out = Path(out).resolve()
    (out / "snap").mkdir(parents=True, exist_ok=True)

    def python(script, log, *args):
        head = [sys.executable, str(ROOT / "scripts/new_build_run.py"), "run", str(Path(table).resolve())] if table != "-" else [sys.executable]
        with open(log, "w", encoding="utf-8") as f:
            return subprocess.run([*head, script, "--install", install, "--tools", tools, *map(str, args)], stdout=f, stderr=f, cwd=ROOT).returncode

    def capture(name, s=side):
        path = out / f"snap/{name}-{s}.json"
        if s == side and not path.exists():
            shim = out / "snap" / f"{name}.py"
            shim.write_text(f"import runpy, sys\nsys.path.insert(0, {str(ROOT / 'pob2-optimizer')!r})\nrunpy.run_module('pob2opt.catalog.{name}', run_name='__main__')\n",
                            encoding="utf-8")
            python(str(shim), path.with_suffix(".txt"), "--out", path)
        return path
    for c in checks or CHECKS:
        args = [x for k, n in CAPTURES.get(c, {}).items() for x in (k, capture(n))]
        args += ["--snapshot", EVIDENCE / FILES[c]] if c in FILES else []
        for k, n in HASHES.get(c, {}).items():
            capture(n)
            args += [k, re.search(r"\b[0-9a-f]{64}\b", capture(n, "old").with_suffix(".txt").read_text(encoding="utf-8"))[0]]
        if c == "timing":
            args += ["--durations-hash", re.search(r"\b[0-9a-f]{64}\b", (EVIDENCE / "skill-timing/README.md").read_text(encoding="utf-8"))[0]]
        code = python(str(ROOT / f"scripts/check_{c}_score.py"), out / f"{c}-{side}.txt", *args, "--json", out / f"{c}-{side}.json")
        print(c, side, "exit", code, flush=True)


def walk(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(a.keys() | b.keys(), key=str):
            yield from walk(a.get(k), b.get(k), f"{path}/{k}")
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            yield from walk(x, y, f"{path}/{i}")
    elif a != b:
        yield path, a, b


def compare(out):
    for c in CHECKS:
        files = [Path(out) / f"{c}-{s}.json" for s in ("old", "new")]
        if not all(f.exists() for f in files):
            print(c, "not run on both")
            continue
        rows = [r for r in walk(*(json.loads(f.read_text(encoding="utf-8")) for f in files)) if not re.search("digest|hash|install", r[0])]
        print(c, "same" if not rows else f"{len(rows)} values differ")
        for p, a, b in rows[:12]:
            print("  ", p[-100:], str(a)[:60], "->", str(b)[:60])


if __name__ == "__main__":
    {"run": run, "compare": compare}[sys.argv[1]](*sys.argv[2:])
