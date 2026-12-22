"""What the client's conversion rules (#388, batch 1) would do to the default scoring check. Measures only, changes no default.

    python scripts/measure_conversion_digest.py --out FILE -- <the arguments of scripts/check_client_score.py>

Runs the cases of check_client_score.py on one scorer: as they are, then with `combat.conversion` replaced by each rule alone and by all of
them, and lists every case whose fields change. Rules: gain of the skill reads the unconverted base (0x2666f20); the share lost is
min(unscaled total, 100) (0x265bfc0); scaling above 100 in 32-bit floats (0x265d500); conversion of other sources as a second step (0x2659c70,
0x2665fc0). The last one has no rows to act on here: `other_rows` counts the ones the default hit converts with.
"""
import argparse
import contextlib
import io
import json
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_client_score as check  # noqa: E402
from pob2opt.combat import conversion, damage_matrix  # noqa: E402

ORDER = conversion.ORDER


def variant(base=False, lost=False, floats=False):
    """`conversion.apply` with the chosen rules of the client; without any it is the default's own rule."""
    def apply(ranges, mods):
        _, mult, gain = conversion.tables(mods)
        conv, mult = {}, dict(mult)
        for f in ORDER:
            raw = {t: max(sum(v for n, v in mods if n == f"Skill{f.title()}DamageConvertTo{t.title()}"), 0) for t in ORDER}
            total = sum(raw.values())
            exact = conversion.tables(mods)[0][f]
            conv[f] = {t: Fraction(v, 100) for t, v in damage_matrix.scaled(raw)[0].items()} if floats and total > 100 else exact
            mult[f] = 1 - Fraction(min(total, 100), 100) if lost else 1 - min(sum(conv[f].values()), 1)
        out = {}
        for end in (0, 1):
            b = {t: Fraction(ranges.get(t, (0, 0))[end]) for t in ORDER}
            moved = {t: sum((b[o] * conv[o][t] for o in ORDER), Fraction(0)) for t in ORDER}
            for t in ORDER:
                source = b if base else {o: b[o] * mult[o] + moved[o] for o in ORDER}
                out.setdefault(t, [0, 0])[end] = b[t] * mult[t] + moved[t] + sum((source[o] * gain[o][t] for o in ORDER), Fraction(0))
        return {t: (lo, hi) for t, (lo, hi) in out.items() if lo or hi}
    return apply


VARIANTS = {"default, rebuilt": {}, "gain from the unconverted base": {"base": True}, "share lost": {"lost": True}, "32-bit scaling": {"floats": True},
            "all": {"base": True, "lost": True, "floats": True}}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cut = argv.index("--")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    args, inner = ap.parse_args(argv[:cut]), argv[cut + 1:]
    build, plain, kept, calls = check.cs.from_client, conversion.apply, [], []

    def once(*a, **kw):
        kept[:] = kept or [build(*a, **kw)]
        return kept[0]

    def run(rule):
        def spy(ranges, mods):
            calls.append(tuple(sorted(mods)))
            return rule(ranges, mods)
        calls.clear()
        conversion.apply = spy
        path, text = args.out.with_suffix(".rows.json"), io.StringIO()
        try:
            with contextlib.redirect_stdout(text):
                try:
                    check.main([*inner, "--json", str(path)])
                    code = 0
                except SystemExit as err:
                    code = str(err)
        finally:
            conversion.apply = plain
        rows = {f"{r['set']}/{r['name']}": r for r in json.loads(path.read_text(encoding="utf-8"))}
        path.unlink()
        return next(x.split()[1] for x in text.getvalue().splitlines() if x.startswith("records")), code, rows, sorted(set(calls))

    check.cs.from_client = once
    digest, code, ref, mods = run(plain)
    skill = [m for m in mods if any(n.startswith("Skill") for n, _ in m)]
    out = {"digest": digest, "exit": code, "cases": len(ref), "conversion_rows": [list(map(list, m)) for m in mods],
           "over_100": [list(map(list, m)) for m in skill if sum(v for n, v in m if n.startswith("Skill")) > 100],
           "gain_rows": [list(map(list, m)) for m in mods if any("GainAs" in n for n, _ in m)],
           "convert_and_gain": [list(map(list, m)) for m in skill if any("GainAs" in n for n, _ in m)], "variants": {}}
    for name, rules in VARIANTS.items():
        got, code, rows, _ = run(variant(**rules))
        moved = {k: {f: [str(ref[k]["fields"].get(f)), str(v)] for f, v in (r["fields"] or {}).items() if str((ref[k]["fields"] or {}).get(f)) != str(v)}
                 for k, r in rows.items() if json.dumps(r, default=str) != json.dumps(ref[k], default=str)}
        out["variants"][name] = {"digest": got, "same": got == digest, "exit": code, "cases": moved}
        print(f"{name}: {got[:12]} {'same' if got == digest else 'CHANGED'}, {len(moved)} cases, exit {code}")
    print(f"default {digest}, {len(ref)} cases, {len(mods)} different row sets, {len(out['over_100'])} above 100, {len(out['convert_and_gain'])} convert and gain")
    args.out.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
