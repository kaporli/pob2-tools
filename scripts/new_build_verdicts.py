"""A verdict for every cited function of the old build, and the report that lists them.

    python scripts/new_build_verdicts.py <paths.json of new_build_steps.py> <verdicts.json> <head.md> <report.md>

verdicts.json: {"0x<old function>": "<verdict read by hand>"}, kept outside the repository. A function without one is "same rule" only if it is
moved, if its decompiled text is equal, or if `differing` and `ops` find nothing: the same calls, constants and comparisons, and as many
branches, conditional moves, memory writes and arithmetic steps. Anything else is "not judged (unverified)".
head.md may hold @@COUNTS@@, @@CONST@@, @@ENDS@@ and @@TABLE@@.
"""
import difflib
import json
import re
import struct
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from new_build_steps import Pair  # noqa: E402

MOVED = ("moved", "identical", "registers", "layout")
FLOAT = re.compile(r"(add|sub|mul|div|max|min|sqrt|round|comi)(ss|sd|ps|pd)$|cvt")


def ops(pair, side, rva):
    c, code = Counter(), list(pair.code(side, rva))
    last = max((i for i, x in enumerate(code) if x[2] == "ret"), default=len(code))
    for _, _, m, o in code[:last + 1]:
        m = m.removeprefix("u") if m.startswith("ucomi") else m
        if m == "call":
            t = int(o, 16) if o.startswith("0x") else None
            known = t in (pair.new if side == 0 else pair.old)
            c["call " + ("indirect" if t is None else pair.target(side, t) if known else "small")] += 1
        elif m.startswith("j") and m != "jmp":
            c["branch"] += 1
        elif m.startswith(("cmov", "set")):
            c["conditional"] += 1
        elif FLOAT.match(m) or m in ("imul", "mul", "idiv", "div", "sar", "shr"):
            c[m] += 1
        elif m in ("add", "sub", "inc", "dec") and "rsp" not in o:
            c["add"] += 1
        elif m.startswith("mov") and re.match(r"(\w+ ptr )?\[r(?!sp|bp|ip)", o):
            c["write"] += 1
    return c


def verdict(pair, f, cls, text, hand):
    if hex(f) in hand:
        return hand[hex(f)]
    if cls in MOVED:
        return f"same rule: {cls}"
    if text and text != "differs":
        return "same rule: decompiled text equal"
    if f in pair.new and not pair.differing(f) and ops(pair, 0, f) == ops(pair, 1, pair.new[f]):
        return "same rule: same calls, constants, branches and arithmetic"
    return "not judged (unverified)"


def inside(pair, f, rva, cls):
    """The new address of an instruction in f, or None: by offset in a moved function, else through the instruction diff."""
    n = pair.new[f]
    if rva == f or cls in ("moved", "identical"):
        return n + rva - f
    a, b = ([x for x in pair.code(s, r) if not x[2].startswith("nop") and x[2] != "int3"] for s, r in ((0, f), (1, n)))
    i = next((i for i, x in enumerate(a) if x[0] == rva), None)
    for i0, j0, size in difflib.SequenceMatcher(None, pair.steps(0, f), pair.steps(1, n), autojunk=False).get_matching_blocks():
        if i is not None and i0 <= i < i0 + size:
            return b[j0 + i - i0][0]
    return None


def main():
    pair, hand = Pair(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    cited = json.loads(Path(pair.paths["cited"]).read_text(encoding="utf-8"))
    formulas = json.loads(Path(pair.paths["formulas"]).read_text(encoding="utf-8"))
    seen, lines, counts, unplaced = {}, [], Counter(), 0
    for y in sorted(cited, key=lambda y: y["cited"]):
        f, places = y.get("function"), sum(y["where"].values(), [])
        if not isinstance(f, int):
            continue
        if f not in seen:
            seen[f] = verdict(pair, f, y["class"], formulas.get(hex(f), {}).get("same"), hand)
            counts[y["class"] if y["class"] in MOVED else "changed code" if f in pair.new else "gone", seen[f].split(":")[0]] += 1
        new = inside(pair, f, y["cited"], y["class"]) if f in pair.new else None
        unplaced += new is None
        shown = hex(new) if new else f"in {hex(pair.new[f])}" if f in pair.new else "-"
        lines.append(f"| {y['cited']:#x} | {shown} | {y['class']} | {seen[f]} | {len(places)} | {places[0].split('/')[-1] if places else ''} |")
    const, ends = [], []
    for old, (new, x, y) in pair.constants(cited).items():
        if x.startswith("end"):
            ends.append(f"{old:#x} -> {new:#x}")
        else:
            value = [f"{struct.unpack('<f', bytes.fromhex(v)[:4])[0]:.4g}" if v else "" for v in (x, y)]
            const.append(f"{old:#x} -> {new:#x}" + (f" ({value[0]})" if value[0] == value[1] != "" and x[:8] == y[:8] and 1e-6 < abs(float(value[0])) < 1e6 else ""))
    count = "| Machine code | Verdict | Functions |\n|---|---|---|\n" + "\n".join(f"| {a} | {b} | {n} |" for (a, b), n in counts.most_common())
    table = "| Old | New | Machine code | Verdict | Places | First place |\n|---|---|---|---|---|---|\n" + "\n".join(lines)
    text = Path(sys.argv[3]).read_text(encoding="utf-8")
    for k, v in (("COUNTS", count), ("CONST", ", ".join(const)), ("ENDS", ", ".join(ends)), ("TABLE", table)):
        text = text.replace(f"@@{k}@@", v)
    Path(sys.argv[4]).write_text(text, encoding="utf-8")
    print(count, f"\n{len(cited)} addresses, {len(seen)} functions, {unplaced} addresses without an exact new place", sep="")
    print("not judged", [hex(f) for f, v in seen.items() if v.startswith("not judged")])
    print("const", const)
    print("left", re.findall(r"@@\w+@@", text), "dash", chr(0x2014) in text)


if __name__ == "__main__":
    main()
