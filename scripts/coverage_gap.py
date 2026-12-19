"""Coverage gap table of the smoke search: every refused or unapplied unit, its bucket and the client evidence for the verdict.

Reads the score dumps of `scripts/smoke_search_score.py --dump` (one per build) and counts the units the headline coverage
counts: one per applied row, one per unapplied row, one per unread stat id (the refused and partial entries). Each unit
that is not applied is joined to its stat id and the client's evidence for that stat:

  Stats row      IsLocal, IsWeaponLocal, Semantic, Category (PassiveSkillStatCategories name), ContextFlags
  description    the English text of the stat and every Data/StatDescriptions/**/*.csd file that describes it
                 (`scripts/client_csd_files.mjs` reads all of them; the engine's snapshots read three)
  row            the row name and the reason the engine gave

and sorted by an ordered rule table (RULES). A rule is a predicate on that evidence, so the verdict is derived, not
asserted. Verdicts:

  applied-elsewhere  the defences applied the row; the hit scope listed the stat unread (counted twice by the pinned rule)
  judged             inside the single-hit model: the engine decided the row does not touch this hit (scope, weapon class)
  condition          inside the model: needs `HitRequest.conditions` (a model choice, never assumed)
  outside            outside a single connected hit and the survival of the declared enemy hit: the mechanic is named
  inside-open        inside the model (it changes the hit or the survival the model computes) and not implemented
  unclassified       no rule matches (printed so a rule can be added; nothing is hidden in it)

Two numbers besides the headline: `decided`, the share of units that are applied (by either consumer) or judged, and `in-model`, applied or
judged or condition over all units that are not outside. Neither counts toward the 9/10 threshold.

Usage: python scripts/coverage_gap.py --install <game> --tools <reader tools> <hash flags of smoke_search_score.py>
           --dump label=path [--dump label=path ...] [--json out.json] [--md out.md]
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-optimizer"))
from pob2opt.catalog import client_stats, gear, stat_text  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

CHARACTER_FILES = {"stat_descriptions.csd", "passive_skill_stat_descriptions.csd", "advanced_mod_stat_descriptions.csd",
                   "passive_skill_variant_stat_descriptions.csd", "passive_skill_aura_stat_descriptions.csd"}
# Files whose descriptions are for another subject than a character's stats: the file name says which.
CONTENT_FILES = ("atlas", "map", "endgame_map", "expedition", "leaguestone", "tablet", "sanctum", "sentinel",
                 "primordial_altar", "heist", "chest", "monster")
MODEL_REASONS = ("scope:", "weapon class:", "spell hits cannot miss", "attribute: no effect", "weapon condition")
SCOPE_ONLY = re.compile(r"^requires for (Minions|Companions|Allies|Shades|Fragment|Meta|Triggered|Monsters|Rogue|Empowered)", re.I)


def _t(text):
    return re.compile(text, re.I)


# (verdict, mechanic, predicate on the evidence). First match wins. `e` has: stat, text, row, category, files, name, reason.
def _has(rx):
    r = _t(rx)
    return lambda e: bool(r.search(e["stat"] + " | " + e["text"]))


def _cat(*names):
    return lambda e: e["category"] in names


RULES = (
    ("outside", "map, atlas, league or monster content: described only in a content file (not a character stat file)",
     lambda e: bool(e["files"]) and not e["files"] & CHARACTER_FILES
     and all(f.startswith(CONTENT_FILES) for f in e["files"])),
    ("outside", "display or art only: no description in any .csd file and the id says dummy, display or art",
     lambda e: not e["files"] and bool(re.search(r"dummy_stat|display_nothing|art_variation|_art_", e["stat"]))),
    ("outside", "content, league or build-slot mechanic (heist, chest, rogue, fish, gold, brequel, ritual, jewel socket)",
     _has(r"^(map_|chest_|heist_|display_heist|brequel_|fish_|gold_|rogue_)|rarity of (fish|items)|quantity of gold|"
          r"rogue perks|item rarity|rarity_of_items|ritual|(^|[^a-z])tribute|reliquary|jewel socket|jewel_slot|lineage_support|"
          r"lockdown|time before")),
    ("outside", "item property: quality, sockets, synthesis (Stats.IsLocal, no hit or defence quantity)",
     lambda e: bool(e["row"] and (e["row"]["IsLocal"] or e["row"]["IsWeaponLocal"])
                    and re.search(r"quality|socket|synthes|corrupt|jewellery_speed|herald|mod_when", e["stat"] + e["text"], re.I))),
    ("outside", "minions, companions, allies, totems, traps, mines, banners, extra hits and triggers (Stats.Category or the words)",
     lambda e: e["category"] in ("Minions", "Totems", "Traps", "Mines") or bool(_t(
         r"minion|companion|allies|\bally\b|shade|totem|banner|aura magnitude|aura_effect|\btrap|\bmine|hazard|command|"
         r"puppet|aftershock|fissure|combo|wolf|bear|werewolf|spider|remnant|offering|herald|mark skills?|meta skill|"
         r"empowered|fragment|keystone_2_companions").search(e["stat"] + " | " + e["text"] + " | " + e["reason"]))),
    ("outside", "skill cost, reservation, efficiency (payment is not scored)",
     _has(r"cost|reservation|efficiency|reserve|spirit")),
    ("outside", "ailments, status and debuffs (Stats.Category Ailments, or ignite, shock, freeze, stun, poison, bleed, pin, slow, "
                "armour break)",
     lambda e: e["category"] == "Ailments" or bool(_t(
         r"ignite|shock|freez|frozen|stun|poison|bleed|\bpin\b|buildup|slow|chill|ailment|corrupted.blood|hinder|"
         r"threshold|armour.break|broken.armour|sundered").search(e["stat"] + " | " + e["text"]))),
    ("outside", "reflect and damage over time taken (not the declared hit)",
     _has(r"return_to_melee|reflect|damage_taken_per_minute|take \{0\} chaos|chaos damage taken per")),
    ("outside", "charges: generation, consumption and maximum (no charge economy in a single hit)",
     _has(r"(?<![a-z])charges?(?![a-z])")),
    ("outside", "recovery, leech, regeneration, recoup, on-kill or on-block gains (not scored: no recovery over time)",
     _has(r"leech|regenerat|recoup|recover|per enemy killed|on_enemy_death|on kill|gained_on|gained when|"
          r"life_gain|mana_gain|flask|(?<![a-z])guard(?![a-z])|energy_shield_delay|recharge")),
    ("inside-open", "attribute choice node (`+5 to any Attribute`): the chosen attribute is a build input the Build does not carry",
     _has(r"any attribute|passive_attribute_text")),
    ("inside-open", "Runic Ward: a defence pool the survival model has no pool for",
     _has(r"runic ward|(^|_)ward(_|$)")),
    ("outside", "utility with no effect on one hit's damage or the survival model: movement, area, range, duration, "
                "cooldown, projectile, light, requirements, swap speed, resources",
     _has(r"movement|area_of_effect|area of effect|range|duration|cooldown|projectile_speed|light_radius|swap|"
          r"attribute_requirements|requirements|distance|travel|culling|rearm|shapeshift|reload|use speed|use_speed|"
          r"mana_regeneration|splash|proliferat|energy_generated|generated|stack|rage|"
          r"infusion|\bmana\b")),
    ("inside-open", "penetration, conversion, gain as extra: changes the hit, not implemented",
     _has(r"penetrat|reduce_enemy_.*resistance|gain.*as.*extra|gain_as|%_to_gain|converted|convert_to|to_convert|"
          r"as_extra|damage_gain")),
    ("inside-open", "skill gem level: changes the skill's level row, not implemented",
     _has(r"skill_gem_level|gem_level|level of all|to level of")),
    ("inside-open", "maximum resistances and defence conversions of the survival model, not implemented",
     _has(r"maximum.*resist|override_maximum|armour.*applies|applies_to|deflect|bypass|damage_taken_as|taken as|"
          r"taken_%_as|physical_attack_damage_taken|damage taken|taken_from|additional_physical_damage_reduction|"
          r"physical damage reduction")),
)
# Rules whose verdict also holds for a row with a condition: the row belongs to a mechanic the model leaves out.
SCOPE_RULES = ("minions, companions", "skill cost", "content", "map, atlas", "display or art")


def rule(e):
    """(verdict, mechanic) of the first rule that matches the evidence `e`, else None."""
    for verdict, mechanic, test in RULES:
        if test(e):
            return verdict, mechanic
    return None


def classify(base, stat, name, why, evidence):
    """(verdict, bucket) of one unit. `evidence(stat, name, why)` builds the client evidence when a stat rule needs it."""
    if base == "applied":
        return "applied", "applied"
    if why == "item-local stat" and stat in gear._LOCAL_ARMOUR:
        return "applied-elsewhere", "local armour, evasion or energy shield: the defences applied it (Stats.IsLocal, gear._LOCAL_ARMOUR)"
    if why.startswith(MODEL_REASONS):
        return "judged", "row scope or weapon class does not match this hit: the model's own verdict"
    if why.startswith(("requires", "count required", "several counts")):
        found = rule(evidence(stat, name, why))
        if found and found[0] == "outside" and found[1].startswith(SCOPE_RULES):
            return found
        if why.startswith("requires for "):
            return found or ("inside-open", "skill-group scope word (`for ...`) the scope vocabulary does not hold: " + why)
        if SCOPE_ONLY.match(why):
            return "outside", "scope words name minions, allies, companions or content: no such target in a single hit"
        return "condition", "a condition the caller must supply (HitRequest.conditions): " + why
    return rule(evidence(stat, name, why)) or ("unclassified", "no rule")




def csd_index(tools, install, wanted):
    """{stat id: {csd file name}} for the stat ids wanted, over every Data/StatDescriptions csd file of the client."""
    node = tools / "node_modules/node-win-x64/bin/node.exe"
    with tempfile.TemporaryDirectory() as out:
        subprocess.run([str(node), str(Path(__file__).with_name("client_csd_files.mjs")), str(install), str(tools), out],
                       check=True, capture_output=True, timeout=600)
        found = defaultdict(set)
        for path in sorted(Path(out).rglob("*.csd")):
            for stat in stat_text.parse_csd(path.read_text(encoding="utf-8")):
                if stat in wanted:
                    found[stat].add(path.relative_to(out).as_posix().split("/")[-1] if path.parent == Path(out)
                                    else "specific_skill_stat_descriptions/" + path.name)
    return found


def units_of(score, stat_of):
    """[(verdict base, source, stat id or '', row name, reason)] for one candidate's score dict."""
    out = [("applied", a[0], "", a[1], "") for a in score["applied"]]
    for src, name, kind, value, why in score["unapplied"]:
        out.append(("unapplied", src, stat_of(src, name), name, why))
    seen = set()
    for src, stat, why in score["refused"]:
        seen.add((src, stat))
        out.append(("unread", src, stat, "", why))
    for src, stats in score["partial"]:
        for stat in stats:
            if (src, stat) not in seen:
                out.append(("unread", src, stat, "", "partly read"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    for key in cs.PIN_KEYS:
        ap.add_argument("--" + key.replace("_", "-") + "-hash", required=True)
    ap.add_argument("--dump", action="append", required=True, metavar="LABEL=PATH")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--md", type=Path)
    args = ap.parse_args(argv)
    hashes = {k: getattr(args, k + "_hash") for k in cs.PIN_KEYS}
    scorer = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes, Fraction(9, 10))
    snap = client_stats.capture(args.install.resolve(), args.tools.resolve())
    stats = {r["Id"]: r for r in snap["stats"]}
    category = {i: c["Name"] for i, c in enumerate(snap["categories"])}
    text = {}
    for source in (scorer.snapshots["passives"], scorer.snapshots["gear"]):
        for stat, item in source["stat_text"].items():
            e = item["entry"]
            if e and e["variants"]:
                text.setdefault(stat, stat_text.clean(e["variants"][0]["text"]))
    nodes = {n["graph_id"]: n for n in scorer.snapshots["passives"]["nodes"]}
    mods = {m["id"]: m for m in scorer.snapshots["gear"]["mods"]}
    derived = {"p": scorer.passives.derived, "g": scorer.gear.derived}

    def stats_of(src):
        if src.startswith("passive:"):
            return "p", [s for s, _ in nodes[int(src[8:])]["stats"]]
        return "g", [s for s, _ in mods[src.split(":", 2)[2]]["stats"]]

    def stat_of(src, name):
        if ":" not in src or src.startswith("reward"):
            return ""
        side, ids = stats_of(src)
        for s in ids:
            r = derived[side].get(s)
            if r and r["templates"] and name in [t["name"] for t in r["templates"]]:
                return s
        return ""

    dumps = {}
    for item in args.dump:
        label, _, path = item.partition("=")
        dumps[label] = json.loads(Path(path).read_text(encoding="utf-8"))
    wanted = {u[2] for d in dumps.values() for sc in d.values() for u in units_of(sc, stat_of) if u[2]}
    # Every stat of the passive and item snapshots with no text in the three files the engine reads (lever: no description text).
    silent = {s for side in ("p", "g") for s, r in derived[side].items()
              if not r["templates"] and r["reason"] == client_stats.NO_TEXT}
    files = csd_index(args.tools.resolve(), args.install.resolve(), wanted | silent)
    occurrences = Counter(s for n in nodes.values() for s, _ in n["stats"] if s in silent)
    occurrences.update(s for m in mods.values() for s, _ in m["stats"] if s in silent)
    by_files = Counter()
    ids = Counter()
    for s, n in occurrences.items():
        k = ("described only in content files" if files.get(s) and not files[s] & CHARACTER_FILES
             and all(f.startswith(CONTENT_FILES) for f in files[s])
             else "described in a skill, gem or character file" if files.get(s) else "in no .csd file")
        by_files[k] += n
        ids[k] += 1
    report_silent = {k: {"occurrences": by_files[k], "stat_ids": ids[k]} for k in by_files}

    def evidence(stat, name, reason):
        row = stats.get(stat)
        return {"stat": stat, "text": text.get(stat, ""), "row": row, "name": name, "reason": reason,
                "category": category.get(row["Category"]) if row and row["Category"] is not None else None,
                "files": files.get(stat, set())}

    def verdict(base, src, stat, name, why):
        return classify(base, stat, name, why, evidence)

    report = {"builds": {}, "buckets": [], "no_description_text_in_the_snapshots": report_silent}
    table = defaultdict(lambda: defaultdict(lambda: {"rows": 0, "stats": set(), "files": set(), "sample": ""}))
    audit = {}  # (verdict, bucket) -> {stat or row name: evidence and rows per build}
    for label, d in dumps.items():
        n_cand = len(d)
        stats_n = Counter()
        decided = in_model = threshold_decided = threshold_inmodel = ranked = 0
        for sc in d.values():
            counts = Counter()
            for u in units_of(sc, stat_of):
                v, mech = verdict(*u)
                counts[v] += 1
                if v != "applied":
                    reason = re.sub(r"requires .*", "requires ...", re.sub(r"(scope|weapon class): .*", r"\1 ...", u[4])) or "unread"
                    b = table[(v, mech)][label]
                    b["rows"] += 1
                    b["stats"].add(u[2] or u[3])
                    b["reason"] = reason
                    if not b["sample"] and u[2]:
                        b["sample"] = u[2]
                    key = u[2] or u[3]
                    row = stats.get(u[2]) or {}
                    ev = audit.setdefault((v, mech), {}).setdefault(key, {
                        "rows": Counter(), "reasons": set(), "text": text.get(u[2], ""),
                        "category": evidence(u[2], u[3], u[4])["category"], "files": files.get(u[2], set()),
                        "is_local": bool(row.get("IsLocal") or row.get("IsWeaponLocal"))})
                    ev["rows"][label] += 1
                    ev["reasons"].add(reason)
            total = sum(counts.values())
            a, j, c, o = counts["applied"] + counts["applied-elsewhere"], counts["judged"], counts["condition"], counts["outside"]
            if total:
                decided += Fraction(a + j, total) >= Fraction(9, 10)
            denominator = total - o
            in_model += (denominator == 0) or Fraction(a + j + c, denominator) >= Fraction(9, 10)
            ranked += sc["ranked"]
            stats_n.update(counts)
        report["builds"][label] = {"candidates": n_cand, "ranked_original_metric": ranked,
                                   "decided_at_9_10": int(decided), "in_model_at_9_10": int(in_model),
                                   "units": dict(stats_n)}
    for (v, mech), per in sorted(table.items(), key=lambda kv: (-sum(x["rows"] for x in kv[1].values()), kv[0])):
        report["buckets"].append({"verdict": v, "mechanic": mech,
                                  "rows": {k: x["rows"] for k, x in per.items()},
                                  "distinct_stats": {k: len(x["stats"]) for k, x in per.items()},
                                  "example": next((x["sample"] for x in per.values() if x["sample"]), "")})
    lines = ["| verdict | bucket (client evidence) | " + " | ".join(f"{k} rows" for k in dumps) + " | stats | example |",
             "|---|---|" + "---|" * len(dumps) + "---|---|"]
    for b in report["buckets"]:
        lines.append(f"| {b['verdict']} | {b['mechanic']} | " + " | ".join(str(b["rows"].get(k, 0)) for k in dumps)
                     + f" | {max(b['distinct_stats'].values())} | `{b['example']}` |")
    NL = chr(10)
    text_out = NL.join(lines)
    detail = ["", "Every stat of every bucket, with the client evidence the rule read:", "",
              "| verdict: bucket | stat id or row name | " + " | ".join(f"{k} rows" for k in dumps)
              + " | reason | Stats.Category | IsLocal | csd files | English text |",
              "|---|---|" + "---|" * len(dumps) + "---|---|---|---|---|"]
    for (v, mech), per in sorted(audit.items()):
        for key, ev in sorted(per.items()):
            detail.append(f"| {v}: {mech[:50]} | `{key}` | " + " | ".join(str(ev["rows"].get(k, 0)) for k in dumps)
                          + f" | {'; '.join(sorted(ev['reasons']))} | {ev['category'] or ''} | {ev['is_local']} | "
                          + f"{', '.join(sorted(ev['files']))} | {ev['text'][:80].replace('|', '/')} |")
    report["stats"] = {f"{v}: {m}": {k: {"rows": dict(e["rows"]), "reasons": sorted(e["reasons"]), "text": e["text"],
                                         "category": e["category"], "files": sorted(e["files"]), "is_local": e["is_local"]}
                                     for k, e in per.items()} for (v, m), per in audit.items()}
    text_out += NL + NL.join(detail)
    print(text_out)
    print(json.dumps({"builds": report["builds"], "no_description_text": report_silent}, indent=1))
    if args.json:
        args.json.write_text(json.dumps(report, indent=1, default=str) + "\n", encoding="utf-8")
    if args.md:
        args.md.write_text(text_out + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
