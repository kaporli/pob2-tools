"""Coverage of the targeted stats of the lexicon PoB scenario set (docs/evidence/P07/lexicon-2e216b1).

`targets.json` lists the stat ids each scenario was built for. After a run, every target is classed by what the engine
did with its rows in the scenarios that carry it: applied (a row reached the hit or the defences), unapplied (the row
exists and the consumer left it out, with the reason), refused (no row: the reason the stat is not read) or absent
(neither a row nor a refusal: a gap). The audits print this next to their ok and mismatch counts.
"""
import json
from collections import Counter
from pathlib import Path

ORDER = ("applied", "unapplied", "refused", "absent", "not run")


def load_targets(path):
    """{stat id: target entry} from targets.json."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def status(rows, refusals, stat, outcome):
    """(class, reason) of one target stat in one scenario.

    rows: the collected rows of the scenario. refusals: (source, stat or stats, reason). outcome(row) is ("applied", "")
    or ("unapplied", reason) for one row, as the consumer treated it."""
    mine = [outcome(r) for r in rows if r["stat"] == stat]
    if any(s == "applied" for s, _ in mine):
        return "applied", ""
    if mine:
        return "unapplied", sorted({why for _, why in mine})[0]
    why = sorted({r for _, st, r in refusals if stat in st.split(",")})
    return ("refused", why[0]) if why else ("absent", "")


def summarize(label, cov, targets, show=True):
    """Print the classes of every target stat. cov: {stat: [(scenario, class, reason)]}. Returns {stat: class}."""
    final = {}
    for stat in sorted(targets):
        runs = cov.get(stat, [])
        classes = {c for _, c, _ in runs}
        final[stat] = next((c for c in ORDER if c in classes), "not run")
    count = Counter(final.values())
    print(f"{label}: {len(targets)} targeted stats: " + ", ".join(f"{count[c]} {c}" for c in ORDER if count[c]))
    by_class = Counter((targets[s]["class"], final[s]) for s in final)
    for (kind, cls), n in sorted(by_class.items()):
        print(f"    {kind}: {cls} {n}")
    if show:
        groups = {}
        for stat in sorted(final):
            if final[stat] != "applied":
                reasons = sorted({why for _, c, why in cov.get(stat, []) if c == final[stat]}) or [""]
                groups.setdefault((final[stat], reasons[0]), []).append(stat)
        for (cls, why), stats in sorted(groups.items()):
            print(f"    {cls}: {why or '(no scenario)'} ({len(stats)}): " + ", ".join(stats))
    return final
