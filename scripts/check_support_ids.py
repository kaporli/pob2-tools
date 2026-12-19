"""Support catalog v3 (id grammar) on the real client, measured.

1. v1 and v2 outputs unchanged (digests of the projections against the digests taken before v3 existed).
2. Coverage over the player supports (effect id ends with `Player`) and over all support effects: v2 and v3, by
   reason (modeled unconditionally, modeled with requires, refused by first reason).
3. Stats of the supports by status; stats with description text: agree, unreadable, disagree.
4. PoB oracle (comparison only): the statMap entries of the support files and SkillStatMap.lua against the id grammar
   for the same stat ids. Every disagreement is classified. Nothing is resolved toward PoB.

Usage: python scripts/check_support_ids.py --install <game> --tools <reader tools> --pob-supports a.lua b.lua c.lua
       --pob-statmap SkillStatMap.lua
"""
import argparse
import collections
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-optimizer"))
from pob2opt.catalog import client_stats, hit_supports  # noqa: E402
from pob2opt.chayula.client import read_tables  # noqa: E402

# Digests of project_supports(tables, v1 / v2) on Steam build 27491293, taken before v3 existed.
BASELINE = {"27491293": {"v1": "31ff7d5757d2573553bff850fd04e9d54d8e50bed565caf1bc06dffad428a6ca",
                         "v2": "5614ccf107b579f04b03a7380c49204fade469c34e1ef9b4deb1984e503d450c"}}
STRUCTURAL = ("weapon restriction", "additional stat sets", "cost types", "implicit stats", "added skill types",
              "duplicate stat", "stat set varies by level", "base multiplier", "non-integer stat value", "no levels",
              "cost or reservation multiplier", "unparseable", "unreadable")


def digest(entries):
    return hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()


def is_structural(reason):
    return reason.startswith(STRUCTURAL)


def coverage(label, verdicts):
    """verdicts: {effect id: (modeled, has requires, reasons)}."""
    n = len(verdicts)
    free = [k for k, v in verdicts.items() if v[0] and not v[1]]
    req = [k for k, v in verdicts.items() if v[0] and v[1]]
    out = [k for k, v in verdicts.items() if not v[0]]
    print(f"  {label}: {n} supports: modeled unconditionally {len(free)}, modeled with requires {len(req)}, "
          f"refused {len(out)}")
    first = collections.Counter(verdicts[k][2][0] if verdicts[k][2] else "?" for k in out)
    stat_only = sum(1 for k in out if not any(is_structural(r) for r in verdicts[k][2]))
    print(f"    refused with only stat reasons (structure passes): {stat_only}")
    return first


def v2_verdicts(survey):
    out = {}
    for eid, v in survey.items():
        if v["rec"] is None:
            out[eid] = (False, False, v["reasons"])
            continue
        mods, info, _ = hit_supports.classify(v["rec"])
        out[eid] = (mods is not None, False, [] if mods is not None else info)
    return out


def v3_verdicts(survey):
    return {eid: (v["modeled"], v["modeled"] and any(m["requires"] for ms in v["mods"].values() for m in ms),
                  v["reasons"]) for eid, v in survey.items()}


# PoB oracle (comparison only)

def parse_statmaps(paths):
    """{stat id: [mod signature]} from the `["stat"] = { mod(...) }` blocks of PoB Lua files."""
    out = collections.defaultdict(list)
    for path in paths:
        lines = Path(path).read_text(encoding="utf8").splitlines()
        i = 0
        while i < len(lines):
            m = re.match(r'^(\t*)\["([^"]+)"\] = \{\s*$', lines[i])
            if not m:
                i += 1
                continue
            indent, stat = m[1], m[2]
            j = i + 1
            body = []
            while j < len(lines) and not re.match("^" + indent + r"\},?\s*$", lines[j]):
                body.append(lines[j])
                j += 1
            sigs = []
            for line in body:
                mod = re.match(r'\s*(mod|flag|skill)\("(\w+)"(?:,\s*"(\w+)")?(.*)\)\s*,?\s*$', line)
                if mod:
                    rest = mod[4]
                    tags = sorted(set(re.findall(r'type = "(\w+)"', rest)))
                    flags = sorted(set(re.findall(r"(?:ModFlag|KeywordFlag)\.(\w+)", rest)))
                    skill_types = sorted(set(re.findall(r"SkillType\.(\w+)", rest)))
                    sigs.append((mod[1], mod[2], mod[3] if mod[1] == "mod" else mod[1].upper(), tuple(tags),
                                 tuple(flags), tuple(skill_types)))
            if sigs:
                out[stat].append(tuple(sigs))
            i = j + 1
    return out


_CONDITION_TAGS = {"Condition", "ActorCondition", "Multiplier", "MultiplierThreshold", "PerStat", "StatThreshold",
                   "SocketedIn", "Limit", "GlobalEffect"}
_POB_TYPES = ("Physical", "Fire", "Cold", "Lightning", "Chaos", "Elemental")


def pob_shape(sig):
    """(name category, kind, types or None, condition tags, scope tags) of one PoB mod signature."""
    _, name, kind, tags, flags, skill_types = sig
    types = None
    for t in _POB_TYPES:
        if name.startswith(t) and name.endswith("Damage"):
            types = (t.lower(),) if t != "Elemental" else ("cold", "fire", "lightning")
            name = "Damage"
    if name == "ElementalPenetration":
        types, name = ("cold", "fire", "lightning"), "Penetration"
    cond = tuple(t for t in tags if t in _CONDITION_TAGS)
    return name, kind, types, cond, tuple(sorted(flags + skill_types))


def merged_shape(sigs):
    """One shape for the mods of a stat, merging damage mods that differ only in type (PoB has one per type)."""
    shapes = [pob_shape(s) for s in sigs]
    first = shapes[0]
    if all(s[:2] == first[:2] and s[3:] == first[3:] for s in shapes) and first[0] == "Damage" and len(shapes) > 1:
        types = tuple(sorted({t for s in shapes for t in (s[2] or ())}))
        return first[0], first[1], types or None, first[3], first[4]
    return first if len(shapes) == 1 else None


def classify_difference(stat, cls, pob_sigs):
    """Class of a disagreement between the id grammar and PoB's statMap for one stat id."""
    if len(set(pob_sigs)) > 1:
        return "PoB maps the stat differently by support"
    shape = merged_shape(pob_sigs[0])
    if cls["status"] == "refused":
        why = cls["reason"]
        if why.startswith("scope word"):
            return "id refused for a scope word without description text, PoB models it"
        if why.startswith("text disagrees"):
            return "id refused because the client text disagrees, PoB models it"
        if why.startswith("no id grammar"):
            return "stat outside the id grammar, PoB models it"
        return "id refused (" + re.sub(r"[:(].*", "", why).strip() + "), PoB models it"
    if shape is None:
        return "PoB gives several different mods for one stat"
    name, kind, types, cond, scope = shape
    if name != cls["name"] and not (cls["name"] == "AddedDamage" and name in ("FireMin", "FireMax")):
        return f"PoB names {name}, id names {cls['name']}"
    if kind != cls["kind"] and cls["name"] != "AddedDamage":
        return f"PoB kind {kind}, id kind {cls['kind']} (same name and types)" if cls["name"] == "Penetration"             else f"PoB kind {kind}, id kind {cls['kind']}"
    if cls["name"] in ("Damage", "Penetration") and types != cls["types"]:
        return "damage types differ"
    if cond == ("GlobalEffect",):
        return "PoB applies the stat as a GlobalEffect buff, the id has no such word"
    if bool(cond) != bool(cls["requires"]):
        return f"PoB has a {'/'.join(cond)} tag the id lacks" if cond else "id has requires, PoB has no condition tag"
    if scope and not cls["tags"]:
        return "PoB scopes by a flag or skill type, id has no tag"
    return ""


def pob_report(classes, statmap):
    agree, diff, absent = [], collections.defaultdict(list), []
    for stat, cls in sorted(classes.items()):
        if cls["status"] in ("neutral", "ignored"):
            continue
        sigs = statmap.get(stat)
        if sigs is None:
            if cls["status"] == "modeled":
                absent.append(stat)
            continue
        why = classify_difference(stat, cls, sigs)
        if why:
            diff[why].append(stat)
        elif cls["status"] == "modeled":
            agree.append(stat)
    return agree, diff, absent


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--pob-supports", type=Path, nargs="*", default=[])
    ap.add_argument("--pob-statmap", type=Path)
    ap.add_argument("--show", type=int, default=6)
    args = ap.parse_args(argv)
    build, _, _, raw = read_tables(args.install.resolve(), args.tools.resolve(), typed3=True)
    tables = raw["tables"]
    snapshot = client_stats.capture(args.install.resolve(), args.tools.resolve())
    if snapshot["steam_build"] != build:
        raise SystemExit("client changed between reads")
    client = client_stats.load(snapshot)
    print("steam build", build)

    print("1. v1 and v2 projections")
    for v in ("v1", "v2"):
        entries = hit_supports.project_supports(tables, v)
        got, want = digest(entries), BASELINE.get(build, {}).get(v)
        print(f"  {v}: {len(entries)} entries, {len({e['effect_id'] for e in entries})} effects, "
              f"digest {'unchanged' if got == want else 'DIFFERS' if want else 'no baseline for this build'} {got[:12]}")

    survey = hit_supports.survey_v3(tables, client)
    player = {k: v for k, v in survey.items() if k.endswith("Player")}
    print("2. coverage (v2 before, v3 after)")
    for label, pool in (("player supports", player), ("all support effects", survey)):
        coverage("v2 " + label, v2_verdicts(pool))
        first = coverage("v3 " + label, v3_verdicts(pool))
        for reason, n in first.most_common(12):
            print(f"      {n:4d}  {reason[:100]}")
    print("  modeled by v3:")
    for eid, v in sorted(survey.items()):
        if v["modeled"]:
            ms = v["mods"][min(v["mods"])]
            print("   ", eid, "; ".join(f"{m['name']} {m['kind']}{' ' + m['part'] if m['part'] else ''} "
                                         f"{m['types'] or ''} {m['tags'] or ''} {m['requires'] or ''}".strip()
                                         for m in ms))

    classes = {}
    for v in survey.values():
        for stat, c in v["classes"].items():
            classes.setdefault(stat, c)
    for v in survey.values():  # a stat refused for one support keeps its refusal only if no support models it
        for stat, c in v["classes"].items():
            if c["status"] == "modeled" and classes[stat]["status"] != "modeled":
                classes[stat] = c
    print(f"3. stats of the support effects: {len(classes)}")
    print("  ", dict(collections.Counter(c["status"] for c in classes.values())))
    modeled = [c for c in classes.values() if c["status"] == "modeled" and c["source"] == "grammar"]
    print("   grammar-modeled stats by description text:", dict(collections.Counter(c["text"] for c in modeled)))
    refusals = collections.Counter(re.sub(r"\b\d+\b", "N", c["reason"]).split(":")[0]
                                   for c in classes.values() if c["status"] == "refused")
    for reason, n in refusals.most_common(10):
        print(f"      {n:4d}  refused: {reason[:90]}")
    for stat, c in sorted(classes.items()):
        if c["status"] == "refused" and c["reason"].startswith("text disagrees"):
            print("   text disagrees:", stat, "|", c["reason"])

    if args.pob_statmap:
        statmap = parse_statmaps(list(args.pob_supports) + [args.pob_statmap])
        agree, diff, absent = pob_report(classes, statmap)
        print(f"4. PoB oracle (comparison only): {len(statmap)} statMap stat ids")
        print(f"   agree on {len(agree)} modeled stats; modeled stats PoB has no statMap entry for: {len(absent)}")
        for why, stats in sorted(diff.items(), key=lambda kv: -len(kv[1])):
            print(f"   disagree {len(stats):3d}  {why}")
            for s in stats[:args.show]:
                print("       ", s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
