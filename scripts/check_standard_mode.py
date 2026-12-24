"""The standard mode (`evaluation/modes.py`, #388) on the client: the reference scenarios beside the minimal scorer, every skill of the open
skills census, and with --causes and --stats what each option does there and whether two options read one stat twice.

    python scripts/check_standard_mode.py --install <PoE2 Steam dir> --tools <client tools> [--fresh] [--causes] [--stats] [--json FILE]

  reference  the scenarios of docs/evidence/P07 (`check_client_score.py`) with both scorers: two record digests and the scenarios that differ
  skills     every skill of docs/evidence/OPEN-SKILLS/census.json: scored, scored with a gap (`Score.not_covered`), refused by kind, or deals no
             damage itself, by its best stat set; and the skills with a gap on any stat set. Fails when a skill that only the minimal scorer gives a number (`refused_only_when_opened`) has none, or has one without a gap
  --causes   the changed scenarios again with each option left out, which names the model behind each change (about 4 minutes)
  --stats    every distinct stat set of a passive node or item mod on three builds, with each option left out: a stat that still moves the same
             value without the option may be read by two of them (about 7 minutes)
  --fresh    read every snapshot from the client (about 8 minutes) instead of the kept captures (`catalog/kept.py`)

Spec: docs/specs/standard-mode.md. The result: docs/evidence/STANDARD-MODE/README.md.
"""
import argparse
import copy
import json
import warnings
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

import check_client_score as parity
import check_scorer_options as options
import check_typed_v4 as v4
import refused_skills as census
from pob_oracle import POB_DEFAULT_REWARDS
from pob2opt.catalog import kept
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs, modes, refusals

ROOT = Path(__file__).resolve().parents[1]
SETS = parity.SETS
CENSUS = ROOT / "docs" / "evidence" / "OPEN-SKILLS" / "census.json"
MINIMAL_DIGEST = "cdcf70147649"  # of the records of the minimal scorer (docs/evidence/P07)
WEAPONS = "Metadata/Items/Weapons/TwoHandWeapons/"
# (class, skill, base in Weapon 1): an attack, a spell of each of two elements
PROBES = {"attack": ("Warrior", "GuillotineDropPlayer", WEAPONS + "TwoHandAxes/FourTwoHandAxe1"), "cold spell": ("Witch", "FrostboltPlayer", "Withered Wand"),
          "lightning spell": ("Sorceress", "SparkPlayer", "Withered Wand")}


def records(scorer):
    s = scorer.snapshots
    world = v4.make_world(s["costs"], s["profiles"], s["damage"], s["passives"], s["gear"])
    return [r for name, hits, defences in SETS for r in parity.run_set(scorer, world, name, hits, defences, POB_DEFAULT_REWARDS, parity.known(scorer), {})]


def digest(rows):
    return content_hash([[r["set"], r["name"], r["status"], r["fields"]] for r in rows])


def brief(r):
    """status, (engine, PoB) dps and EHP, coverage of one record."""
    pair = lambda x: [round(float(v), 6) for v in (x[1], x[0])] if x else None  # noqa: E731
    return {"status": r["status"], "dps": pair(r.get("dps")), "ehp": pair(r.get("ehp")),
            "coverage": None if r.get("coverage") is None else round(r["coverage"], 6), **({"notes": list(r["notes"])[:3]} if r["status"] == "refused" else {})}


def reference(minimal, standard):
    old, new = records(minimal), records(standard)
    changed = {f"{a['set']}/{a['name']}": {"minimal": brief(a), "standard": brief(b)} for a, b in zip(old, new) if brief(a) != brief(b)}
    count = lambda rows: {"records": digest(rows), "ranked": sum(bool(r.get("ranked")) for r in rows), "status": dict(sorted(Counter(r["status"] for r in rows).items()))}  # noqa: E731
    return {"scenarios": len(old), "minimal": count(old), "standard": count(new), "changed": changed}


def skills(scorer):
    """What the mode says of every skill of the census, at the level, stat sets, weapons and charges of its row."""
    data = json.loads(CENSUS.read_text(encoding="utf-8"))
    bases, out, kinds, bad = census.plain_bases(scorer.replay), {}, Counter(), []
    for skill, row in data["skills"].items():
        states, gaps = set(), {}
        for part, before in row["before"].items():
            charges, pair = census.declared(row, part)
            for cls in sorted({k for r in before.values() for k in r}) or [None]:
                got = census.run(scorer, skill, row["level"], int(part), bases.get(cls), charges, pair=pair)
                if got.status == "scored":
                    states.add("gap" if got.not_covered else "scored")
                    if got.not_covered:
                        gaps[part] = {k: got.not_covered[k] for k in ("missing", "hits_err")}
                else:
                    kinds.update({r["kind"] for r in got.refusals})
                    states.add("no damage" if all(r["kind"] == refusals.NO_DAMAGE for r in got.refusals) else "refused")
        out[skill] = {"is": next(s for s in ("scored", "gap", "refused", "no damage") if s in states), **({"gaps": gaps} if gaps else {})}
    for skill in data["summary"]["refused_only_when_opened"]:
        if out[skill]["is"] != ("scored" if skill in scorer.open_skills.repeats else "gap"):  # `combat.repeats` settles the hits of some
            bad.append(f"{skill}: {out[skill]['is']}")
    return {"skills": len(out), "is": dict(sorted(Counter(r["is"] for r in out.values()).items())), "runs_without_a_number": dict(sorted(kinds.items())),
            "gap_on_a_stat_set": {s: {p: g["hits_err"] for p, g in r["gaps"].items()} for s, r in sorted(out.items()) if "gaps" in r},
            "only_minimal": {s: out[s]["gaps"] for s in data["summary"]["refused_only_when_opened"] if "gaps" in out[s]}, "bad": bad}


class Without:
    """Standard scorers with one option left out, from the captures of one read."""

    def __init__(self, install, tools, reader, scorer):
        self.where, self.reader, self.memo, self.rules = (install, tools), reader, {}, scorer.open_skills

    def read(self, capture, *args, **kw):
        key = capture.__module__, capture.__name__, str(args[2:]), str(kw)
        if key not in self.memo:
            self.memo[key] = self.reader(capture, *args, **kw)
        return copy.deepcopy(self.memo[key])

    def __iter__(self):
        """(option, scorer) of every option that no other one needs."""
        names = [k for k in modes.HASHES if k not in cs.PIN_KEYS and k not in ("repeats", "weapon_needs")]
        for name, change in [(n, {}) for n in names] + [("mana", {"mana": False}), ("hit_rules", {"hit_rules": False}), ("tree", {"tree": ""}),
                                                        ("coverage", {"coverage": "rows"}), ("support_wording", {"support_wording": None})]:
            hashes = {k: h for k, h in modes.HASHES.items() if k != name or change}
            try:
                scorer = cs.from_client(*self.where, hashes, read=self.read, **{**modes.OPTIONS, **change})
            except ValueError:
                continue  # another option needs it
            modes.set_mode(scorer, self.rules.repeats)
            if scorer.open_skills is not None:
                scorer.open_skills.hands = self.rules.hands
            yield name, scorer


def causes(without, changed, rows):
    """{scenario: {option: the record without it}} for the options that change a changed scenario."""
    out, now = defaultdict(dict), {f"{r['set']}/{r['name']}": brief(r) for r in rows}
    for name, scorer in without:
        for r in records(scorer):
            key = f"{r['set']}/{r['name']}"
            if key in changed and brief(r) != now[key]:
                out[key][name] = brief(r)
    return dict(sorted(out.items()))


def numbers(scorer, build, enemy):
    s = scorer.score(build, enemy)
    if s.status != "scored":
        return None
    mana, paid = s.survival.get("mana") or {}, {}
    if isinstance(s.survival.get("recovery"), dict):
        paid = {"recovery " + k: v for k, v in (s.survival["recovery"].get("per_second") or {}).items()}
    return {k: float(v) for k, v in {"dps": s.dps, "rate": s.rate, "mana gain": mana.get("gain"), "mana cost": mana.get("cost_per_second"), **paid,
                                     **{k: s.survival[k] for k in ("ehp", "life", "energy_shield", "armour", "evasion", "time_to_death")}}.items() if v is not None}


def stats(without, scorer, enemy):
    """[[carrier, build, value, option, change with the option, change without it], ...]: the value moves in two different ways. Rounding to
    whole damage (`hit_rules`) changes nearly every ratio a little and is left out."""
    carriers = {}
    for key, m in scorer.gear.items():
        carriers.setdefault(tuple(s for s, _ in m["stats"]), ("mod", key))
    for key, n in scorer.passives.items():
        if int(key) in scorer.passives.tree.nodes:
            carriers.setdefault(tuple(s for s, _ in n["stats"]), ("node", key))
    carriers.pop((), None)

    def wear(build, kind, key):
        if kind == "node":
            return replace(build, nodes=(int(key),))
        mod = {"mod_id": key, "values": [max(v) if isinstance(v, (list, tuple)) else v for _, v in scorer.gear[key]["stats"]]}
        return replace(build, items=(*build.items, {"slot": "Ring 1", "base_id": "Iron Ring", "mods": [mod]}))

    def sweep(sc, wanted):
        out = {}
        for name, build in builds.items():
            plain = numbers(sc, build, enemy)
            for carrier in wanted if plain else ():
                try:
                    got = numbers(sc, wear(build, *carrier), enemy)
                except ValueError:  # a local mod on a ring
                    continue
                if got:
                    out[carrier, name] = {k: got.get(k, 0) / plain[k] for k in plain if plain[k] and abs(got.get(k, 0) / plain[k] - 1) > 1e-6}
        return out
    builds = {name: cs.Build(cls, 90, skill, 10, items=({"slot": "Weapon 1", "base_id": base, "mods": []},), rewards=None)
              for name, (cls, skill, base) in PROBES.items()}
    now = sweep(scorer, list(carriers.values()))
    moving, twice = [c for c in carriers.values() if any(now.get((c, b)) for b in builds)], []
    for name, sc in without:
        if name == "hit_rules":
            continue
        for key, got in sweep(sc, moving).items():
            for value, ratio in now.get(key, {}).items():
                if value in got and abs(got[value] - ratio) > 2e-6:
                    twice.append([*key[0], key[1], value, name, round(ratio, 6), round(got[value], 6)])
    return {"carriers": len(carriers), "moving": len(moving), "two_ways": sorted(twice, key=str)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    for flag in ("fresh", "causes", "stats"):
        ap.add_argument("--" + flag, action="store_true")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    warnings.filterwarnings("ignore")
    install, tools = args.install.resolve(), args.tools.resolve()
    reader = kept.Reader(install, (*modes.HASHES.values(), *modes.MINIMAL_HASHES.values(), *modes.TEXTS), fresh=args.fresh)
    standard, minimal = modes.standard(install, tools, reader=reader), modes.minimal(install, tools, read=reader)
    print(f"{modes.MODE}: {len(set(reader.kept))} captures kept, {len(set(reader.read))} read from the client")
    out = {"schema": "standard-mode-check/1", "mode": modes.MODE, "rule": standard.rule, "pins": content_hash(modes.HASHES), "reference": reference(minimal, standard)}
    ref = out["reference"]
    for name in ("minimal", "standard"):
        print(name, "records", ref[name]["records"], "ranked", ref[name]["ranked"], ref[name]["status"])
    for key, row in ref["changed"].items():
        print("  changed", key, *(f"{k} {row['minimal'][k]} -> {row['standard'][k]}" for k in ("status", "dps", "ehp", "coverage") if row["minimal"][k] != row["standard"][k]))
    out["skills"] = got = skills(standard)
    print("skills", got["is"], "runs without a number", got["runs_without_a_number"], "bad", got["bad"])
    without = Without(install, tools, reader, standard)
    if args.causes:
        out["causes"] = causes(without, ref["changed"], records(standard))
        for key, row in out["causes"].items():
            print("  cause", key, {k: [v["status"], v["dps"], v["ehp"], v["coverage"]] for k, v in row.items()})
    if args.stats:
        enemy = replace(options.profile(standard), level=82)
        out["stats"] = stats(without, standard, enemy)
        print("stats", {k: v if isinstance(v, int) else len(v) for k, v in out["stats"].items()})
        for row in out["stats"]["two_ways"]:
            print("  ", *row)
    if args.json:
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    bad = got["bad"] + ([] if ref["minimal"]["records"].startswith(MINIMAL_DIGEST) else ["the records of the minimal scorer changed"])
    if bad:
        raise SystemExit("; ".join(bad))


if __name__ == "__main__":
    main()
