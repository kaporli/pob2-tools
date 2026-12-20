"""Support ceiling: how many of the client's support gems a single-hit model can reach, and how many it models now.

A support is reachable when every stat it carries is modeled, neutral or ignored by catalog v3, or refused only for a
mechanic a single-hit model cannot represent: triggers, totems, mines (and traps), duration-only effects, chain, fork or
pierce. Every refused stat is mapped by MECHANICS (regexes on the stat id, then on the added skill types) and a stat that
matches none is `unmapped`: it keeps the support out of the ceiling, and the most common ones are printed so the table can
be argued with. Structural blockers (implicit stats, added skill types, weapon restrictions, cost or reservation
multipliers, unreadable levels) are counted apart: they are not stats.

Usage: python scripts/supports_ceiling.py --install <game> --tools <reader tools> [--json out.json]
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-optimizer"))
from pob2opt.catalog import client_stats, hit_supports as hs  # noqa: E402
from pob2opt.chayula.client import read_tables  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

# (mechanic, regex on the stat id). First match wins. Each is a mechanic a single connected hit cannot represent.
MECHANICS = (
    ("trigger", r"trigger|invocation|(^|_)energy(_|$)|meta_gem|cast_on_|spell_cast_on|on_hit_cast|skill_unusable|"
                r"skill_disabled_unless|supported_by_|_command_"),
    ("totem", r"totem|ballista|skill_used_by_"),
    ("mine or trap", r"(^|_)mines?(_|$)|(^|_)traps?(_|$)|detonat"),
    ("duration only", r"duration|(^|_)lifetime|base_skill_effect_duration|ground_effect|time_ms|delay_ms|_interval"),
    ("chain, fork or pierce", r"chain|fork|pierce|number_of_additional_projectiles|projectile_count|projectiles_"),
)
SKILL_TYPE_MECHANICS = (
    ("trigger", r"^Trigger|Triggered|Meta|CanBeTriggered|Invocation"),
    ("totem", r"Totem|Ballista"),
    ("mine or trap", r"^Mine|^Trap|Detonat"),
    ("duration only", r"^Duration$"),
    ("chain, fork or pierce", r"Chain|Fork|Pierce"),
)


def mechanic(stat, table=MECHANICS):
    for name, pat in table:
        if re.search(pat, stat):
            return name
    return None


def stat_ids(rec):
    """Every stat id of a support: constants, level stats and implicit stats."""
    ids = {k for k, _ in rec["constants"]} | set(rec["implicit"])
    for lv in rec["levels"]:
        ids |= {k for k, _ in lv["float_stats"] + lv["additional_stats"]}
    return ids


def classify_support(eid, v, client, catalog="v3"):
    """({stat: ('modeled'|'neutral'|'ignored'|mechanic|'unmapped', reason)}, structural reasons)."""
    rec = v["rec"]
    if rec is None:
        return {}, v["reasons"]
    out = {}
    for stat in sorted(stat_ids(rec)):
        if stat in rec["implicit"] and stat in hs._IMPLICIT_APPLIED | hs._IMPLICIT_NEUTRAL:
            out[stat] = ("neutral" if stat in hs._IMPLICIT_NEUTRAL else "modeled", "implicit")
            continue
        c = hs.stat_class(stat, client, eid, catalog)
        if c["status"] != "refused":
            out[stat] = (c["status"], "")
        else:
            out[stat] = (mechanic(stat) or "unmapped", c["reason"])
    structural = []
    for t in rec["added"]:
        if not hs._marker(t):
            m = mechanic(t, SKILL_TYPE_MECHANICS)
            if m:
                out["skilltype:" + t] = (m, "added skill type")
            else:
                structural.append("added skill type " + t)
    if rec["weapons"]:
        structural.append("weapon restriction")
    if any(tuple(p) != (100, 100) if catalog == "v3" else p[1] != 100 for p in rec["cost_reservation"]):
        structural.append("cost or reservation multiplier" if catalog == "v3" else "reservation multiplier")
    return out, structural


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--catalog", choices=hs.CATALOGS, default="v3", help="support catalog (v4: usage conditions, distance ramps, cost multipliers)")
    args = ap.parse_args(argv)
    i, t = args.install.resolve(), args.tools.resolve()
    build, _, _, raw = read_tables(i, t, typed3=True)
    snapshot = client_stats.capture(i, t)
    client = client_stats.load_support(snapshot, client_stats.capture_support(i, t))
    survey = hs.survey_v3(raw["tables"], client, args.catalog)
    ok = ("modeled", "neutral", "ignored")
    rows, blockers, unmapped, mech_supports = {}, Counter(), defaultdict(set), Counter()
    for eid, v in survey.items():
        stats, structural = classify_support(eid, v, client, args.catalog)
        kinds = {s: k for s, (k, _) in stats.items()}
        stat_ok = v["rec"] is not None and "unmapped" not in kinds.values()
        mech = sorted({k for k in kinds.values() if k not in ok and k != "unmapped"})
        rows[eid] = {"modeled": v["modeled"], "stat_reachable": stat_ok, "mechanics": mech, "structural": structural,
                     "unmapped": sorted(s for s, k in kinds.items() if k == "unmapped")}
        for s, k in kinds.items():
            if k == "unmapped":
                unmapped[s].add(eid)
        for m in mech:
            mech_supports[m] += 1
        if not stat_ok:
            blockers["unreadable levels" if v["rec"] is None else "an unmapped stat"] += 1
    total = len(rows)
    modeled = sum(r["modeled"] for r in rows.values())
    reachable = sum(r["stat_reachable"] for r in rows.values())
    structural_free = sum(r["stat_reachable"] and not r["structural"] for r in rows.values())
    only_structural = Counter(s.split(" ", 3)[0] + " " + s.split(" ", 3)[1] if s.startswith("added") else s
                              for r in rows.values() if r["stat_reachable"] for s in r["structural"])
    out = {"catalog": args.catalog, "steam_build": build, "client_stats_sha256": content_hash(snapshot), "supports": total,
           "modeled_now": modeled, "stat_reachable": reachable, "stat_reachable_without_structural_blocker": structural_free,
           "reachable_by_mechanic_supports": dict(mech_supports), "structural_blockers_of_reachable": dict(only_structural),
           "unmapped_stats_top": [(s, len(e)) for s, e in sorted(unmapped.items(), key=lambda kv: -len(kv[1]))][:args.top],
           "unmapped_stats": len(unmapped), "supports_with_unmapped_stat": sum(1 for r in rows.values() if r["unmapped"])}
    print(f"{reachable} of {total} supports reachable (every stat modeled, neutral, ignored or refused only for a mechanic "
          f"a single-hit model cannot represent), {modeled} modeled")
    print(json.dumps(out, indent=1))
    if args.json:
        args.json.write_text(json.dumps({**out, "supports_detail": rows}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
