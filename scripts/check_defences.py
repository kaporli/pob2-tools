"""Audit combat.defences against PoB 0.26.0 (2e216b1). See docs/specs/defences.md.

1. Naked characters: every row of --class-stats (runs/base-excerpt/class_stats.json) equals defences() with no
   nodes and no items for Life, Mana, EnergyShield, Str, Dex, Int, Evasion, Armour and Spirit. Exact.
2. --pob-defences (runs/defence-excerpt/pob_def_raw.json) with --scenarios (scenarios_in.json): per scenario,
   nodes by graph id and items by mod id and PoB's rolled values (as check_typed_v4), then Life, Mana, EnergyShield,
   Spirit, Armour, Evasion, Str, Dex, Int and, per element and chaos, Resist, ResistOverCap and ResistTotal
   equal PoB's, exactly. A weapon is a placeholder base: no defence depends on which weapon base it is, so no
   weapon is "unmapped" here. Item quality is not an input to these fields, so quality scenarios run too.
   A failure prints the sources that were applied, ignored, refused and partial.
   With the client, the armour bases snapshot (--armour-hash) gives every worn armour piece its base defences and
   a shield in Weapon 2 is not a weapon; the 8 local_* scenarios (armour pieces with local defence mods) are
   then expected to match. Without it (excerpts) they are refused or mismatch.
Any mismatch, refusal or unmapped scenario not named in --allow fails the run (PoB-version drift only).

Input is the client (--install, --tools, the three hashes) or the excerpts (--passives-excerpt, --gear-excerpt;
the class index is then built from --class-stats, which is a stand-in: no unarmed weapon, base life and mana 16 and 30).
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

import check_gear
import check_passives
import check_typed_v4 as v4
import lexicon_targets
from pob_oracle import POB_DEFAULT_REWARDS
from pob2opt.catalog import armour_bases, campaign_rewards, class_base, client_constants, gear, passives
from pob2opt.combat import modifiers
from pob2opt.combat.defences import RESISTS, defences
from pob2opt.domain.identity import content_hash

NAKED = ("Life", "Mana", "EnergyShield", "Str", "Dex", "Int", "Evasion", "Armour", "Spirit")
POOLS = ("Life", "Mana", "EnergyShield", "Spirit", "Armour", "Evasion")
PROBE = "probe"  # placeholder weapon base


def flat(result):
    """The engine result in PoB's output names."""
    out = {k: result[k] for k in POOLS}
    out.update(result["attributes"])
    for name, r in result["resistances"].items():
        out.update({f"{name}Resist": r["capped"], f"{name}ResistOverCap": r["overcap"],
                    f"{name}ResistTotal": r["total"]})
    return out


def excerpt_class_index(rows, constants, rewards):
    """Class rows standing in for the client Characters table, from naked PoB rows (levels share attributes).

    constants: client_constants.Constants, rewards: campaign_rewards.Rewards (the excerpt carries no client values)."""
    index = class_base.ClassIndex()
    index.constants = constants
    index.rewards = rewards
    index.unsourced = {k: v for k, (v, _) in class_base.UNSOURCED.items()}
    for r in rows:
        index.setdefault(r["class"], {
            "id": r["class"], "name": r["class"], "integer_id": r["class_id"], "base_life": 16, "base_mana": 30,
            "strength": r["Str"], "dexterity": r["Dex"], "intelligence": r["Int"],
            "unarmed_min": 0, "unarmed_max": 0, "unarmed_speed": 0})
    return index


def naked_failures(index, rows):
    out = []
    for r in rows:
        if r["class"] not in index:
            out.append(f"{r['class']}: not in the class index")
            continue
        mine = flat(defences(index, r["class"], r["level"], (), (), {}, {}, rewards=POB_DEFAULT_REWARDS))
        out += [f"{r['class']} level {r['level']} {k}: PoB {r[k]} engine {mine[k]}" for k in NAKED if r[k] != mine[k]]
    return out


def in_stat_order(entry, mod):
    """The PoB roll values of a scenario mod in client stat order. PoB lists lines in display order, the client in
    stat order (LocalIncreasedArmourAndBase3: percent first, flat second); lines are matched to stats by their
    template range, and left in place when a range is missing or not unique."""
    lines, ranges = mod["values"], []
    for t in mod.get("template", ()):
        found = re.findall(r"\((\d+)-(\d+)\)", t)
        ranges.append(tuple(map(int, found[0])) if len(found) == 1 else None)
    stats = [tuple(r) for _, r in entry["stats"]]
    if len(lines) != len(stats) or len(ranges) != len(stats) or any(len(x) != 1 for x in lines):
        return lines
    order = [[k for k, r in enumerate(stats) if r == want] for want in ranges]
    if any(len(o) != 1 for o in order) or sorted(o[0] for o in order) != list(range(len(stats))):
        return lines
    out = [None] * len(stats)
    for line, (k,) in zip(lines, order):
        out[k] = line
    return out


def build(scn, pas, mods, armour=None):
    """Engine inputs for a scenario: (nodes, items) or raise v4.Unmapped. A weapon slot holds the placeholder
    weapon unless its base is a known armour base (a shield)."""
    for n in scn["nodes"]:
        if n not in pas:
            raise v4.Unmapped(f"passive node {n} is not in the client snapshot")
    items = []
    for it in scn["items"]:
        try:
            m = [{"mod_id": x["id"], "values": v4.roll_values(mods[x["id"]], in_stat_order(mods[x["id"]], x))}
                 for x in it["mods"]]
        except KeyError as exc:
            raise v4.Unmapped(f"unknown client mod {exc}") from None
        weapon = it["slot"] in gear.WEAPON_SLOTS and not (armour and armour_bases.find(armour, it["base"]))
        items.append({"slot": it["slot"], "base_id": PROBE if weapon else it["base"],
                      "quality": it.get("quality", 0), "mods": m})
    return tuple(scn["nodes"]), tuple(items)


def compare(index, pas, mods, scn, pob, not_reported=(), armour=None):
    """{"name", "status", "fields", "notes", "evidence"} for one scenario."""
    out = {"name": scn["name"], "fields": [], "notes": [], "evidence": []}
    if "error" in pob:
        return {**out, "status": "skipped", "notes": ["PoB run failed: " + pob["error"]]}
    try:
        nodes, items = build(scn, pas, mods, armour)
        got = defences(index, scn["class"], scn["level"], nodes, items, pas, mods, weapons=[{"base_id": PROBE}],
                       armour=armour, rewards=POB_DEFAULT_REWARDS)
    except v4.Unmapped as exc:
        return {**out, "status": "unmapped", "notes": [str(exc)]}
    except ValueError as exc:
        return {**out, "status": "refused", "notes": [str(exc)]}
    mine = flat(got)
    # A field PoB does not report fails unless it is listed in not_reported.
    out["fields"] = [(k, pob["out"].get(k), mine[k], k in pob["out"] and pob["out"][k] == mine[k])
                     for k in mine if k in pob["out"] or k not in not_reported]
    out["status"] = "ok" if all(f[3] for f in out["fields"]) else "mismatch"
    if out["status"] != "ok":
        out["evidence"] = [f"{k}: {got[k]}" for k in ("applied", "ignored", "refused", "partial")]
    return out


def report(results):
    counts = Counter(r["status"] for r in results)
    for r in results:
        print(f"{r['status']:>18}  {r['name']}")
        for n in r["notes"]:
            print(f"{'':>20}note: {n}")
        for name, pob, mine, ok in r["fields"]:
            if not ok:
                print(f"{'':>20}{name}: PoB {pob} engine {mine}")
        for e in r["evidence"]:
            print(f"{'':>20}{e}")
    print({"pob": dict(counts)})


def def_coverage(index, pas, mods, scenarios, armour=None):
    """{target stat: [(scenario, class, reason)]} for the targets of a scenario document (lexicon_targets)."""
    cov = {}
    weapons = [{"base_id": PROBE}]
    for scn in scenarios["scenarios"]:
        targets = scn.get("targets", [])
        try:
            nodes, items = build(scn, pas, mods, armour)
            got = defences(index, scn["class"], scn["level"], nodes, items, pas, mods, weapons=weapons, armour=armour, rewards=POB_DEFAULT_REWARDS)
        except (v4.Unmapped, ValueError):
            for t in targets:
                cov.setdefault(t, []).append((scn["name"], "not run", ""))
            continue
        rows = modifiers.collect(pas, mods, weapons, nodes, items, scope="all")
        applied = Counter(got["applied"])
        ignored = {(src, name): why for src, name, why in got["ignored"]}

        def outcome(row):
            key = (row["source"], row["name"], row["kind"], row["value"])
            if applied[key]:
                return "applied", ""
            if key[:2] in ignored:
                return "unapplied", ignored[key[:2]]
            for src, stats, why in got["refused"]:
                if src == row["source"] and row["stat"] in stats.split(","):
                    return "unapplied", why
            return "unapplied", "not used"

        for t in targets:
            cov.setdefault(t, []).append((scn["name"], *lexicon_targets.status(rows.rows, got["refused"], t, outcome)))
    return cov


def run(index, pas, mods, class_rows, scenarios, pob, allow, not_reported=(), armour=None):
    """Returns (failures, results)."""
    failures = naked_failures(index, class_rows)
    by_name = {r["name"]: r for r in pob["results"]}
    results = []
    for scn in scenarios["scenarios"]:
        r = compare(index, pas, mods, scn, by_name[scn["name"]], not_reported, armour) if scn["name"] in by_name else \
            {"name": scn["name"], "status": "unmapped", "fields": [], "notes": ["no PoB result"], "evidence": []}
        if r["status"] in ("mismatch", "refused", "unmapped") and r["name"] in allow:
            r["status"] = "allowed:" + r["status"]
        results.append(r)
    failures += [f"scenario {r['name']}: {r['status']}" for r in results
                 if r["status"] in ("mismatch", "refused", "unmapped")]
    return failures, results


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path)
    ap.add_argument("--tools", type=Path)
    for key in ("class-base", "passives", "gear", "armour", "constants"):
        ap.add_argument("--" + key + "-hash")
    ap.add_argument("--constants-snapshot", type=Path,
                    help="client_constants snapshot JSON, for the excerpt mode (hash: --constants-hash)")
    ap.add_argument("--campaign-snapshot", type=Path,
                    help="campaign_rewards snapshot JSON, for the excerpt mode (hash: --campaign-hash)")
    ap.add_argument("--campaign-hash")
    ap.add_argument("--passives-excerpt", type=Path, help="passives.json instead of the client (needs --client-stats)")
    ap.add_argument("--client-stats", type=Path, help="client_stats.py --out snapshot: the stat text for the excerpt")
    ap.add_argument("--gear-excerpt", type=Path, help="mods.json instead of the client (optional with --passives-excerpt)")
    ap.add_argument("--class-stats", type=Path, required=True)
    ap.add_argument("--pob-defences", type=Path)
    ap.add_argument("--scenarios", type=Path)
    ap.add_argument("--targets", type=Path, help="targets.json of the lexicon set: report coverage per target stat")
    ap.add_argument("--allow", action="append", help="comma list of scenario names classed as PoB drift")
    ap.add_argument("--not-reported", help="comma list of output fields PoB does not report (else a failure)")
    args = ap.parse_args(argv)
    rows = json.loads(args.class_stats.read_text(encoding="utf-8"))["rows"]
    armour = None
    if args.passives_excerpt:
        if not (args.constants_snapshot and args.constants_hash):
            ap.error("excerpts need --constants-snapshot and --constants-hash for the client constants")
        constants = client_constants.load(json.loads(args.constants_snapshot.read_text(encoding="utf-8")),
                                          args.constants_hash)
        if not (args.campaign_snapshot and args.campaign_hash):
            ap.error("excerpts need --campaign-snapshot and --campaign-hash for the campaign rewards")
        index = excerpt_class_index(rows, constants, campaign_rewards.load(
            json.loads(args.campaign_snapshot.read_text(encoding="utf-8")), args.campaign_hash))
        if not args.client_stats:
            ap.error("--passives-excerpt needs --client-stats (the stat text the lexicon reads)")
        pas = check_passives.excerpt_index(args.passives_excerpt, args.client_stats)
        # Without --gear-excerpt the item table is empty: only scenarios without items can run.
        mods = (check_gear.excerpt_index(args.gear_excerpt, args.client_stats) if args.gear_excerpt
                else gear.GearIndex())
        if not args.gear_excerpt:
            mods.derived = {}
        print("excerpts (no client build)")
    elif (args.install and args.tools and args.class_base_hash and args.passives_hash and args.gear_hash
            and args.armour_hash):
        snapshot = class_base.capture(args.install.resolve(), args.tools.resolve())
        index = class_base.load(snapshot, args.class_base_hash)
        pas = passives.load(passives.capture(args.install.resolve(), args.tools.resolve()), args.passives_hash)
        mods = gear.load(gear.capture(args.install.resolve(), args.tools.resolve()), args.gear_hash)
        armour = armour_bases.load(armour_bases.capture(args.install.resolve(), args.tools.resolve()),
                                   args.armour_hash)
        print("steam build", snapshot["sources"]["steam_build"])
    else:
        ap.error("give the excerpts, or --install, --tools and the four hashes")
    allow = {n for chunk in args.allow or [] for n in chunk.split(",") if n}
    scenarios = pob = {"scenarios": [], "results": []}
    if args.pob_defences and args.scenarios:
        scenarios = json.loads(args.scenarios.read_text(encoding="utf-8"))
        pob = json.loads(args.pob_defences.read_text(encoding="utf-8"))
        if "results" not in pob:  # pob_lex_def.json: one entry per scenario, PoB's outputs under "pob_def"
            pob = {"results": [{"name": r["name"], "out": r["pob_def"]} for r in pob["scenarios"]]}
    failures, results = run(index, pas, mods, rows, scenarios, pob, allow,
                            set((args.not_reported or "").split(",")) - {""}, armour)
    print(len(rows), "naked rows", sorted(index))
    report(results)
    if args.targets:
        lexicon_targets.summarize("defence", def_coverage(index, pas, mods, scenarios, armour),
                                  lexicon_targets.load_targets(args.targets))
    print("records", content_hash([[r["name"], r["status"], r["fields"], r["notes"]] for r in results]))
    if failures:
        raise SystemExit("defence audit failed:\n" + "\n".join(failures))


if __name__ == "__main__":
    main()
