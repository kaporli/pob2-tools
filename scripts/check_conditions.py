"""Audit typed-hit/7: condition rows in the connected hit and in `defences()`, against PoB 0.26.0 (2e216b1).

typed-hit/7 is typed-hit/6 plus `HitRequest.conditions` (and `defences(conditions=...)`): a row whose every `requires`
entry is in the supplied set of the game's condition strings applies. See docs/specs/typed-hit-7.md.

Parity (needs --install, --tools and the hashes; commands and expected results in
docs/evidence/P07/conditions-2e216b1/README.md). Every scenario of --dataset was run in PoB with the condition off and on
(`pob_cond_hits.json`: hit fields, `pob_cond_def.json`: defence fields). Here each state is run on the engine and compared:
  * the engine's condition set is the scenario's game `requires` strings in the state where the condition holds. PoB's
    config var and its polarity come from `condition_map.json` (test tooling, not an engine input). A negated game
    condition ("if you haven't been Stunned Recently") holds in PoB's off state, so the caller supplies the string there;
    nothing is inferred between conditions;
  * hit fields as check_typed_v4: hit chance, base crit chance, crit chance, crit multiplier, speed, per-type hit ends.
    The base accuracy comes from the class (`HitRequest.character`); the enemy is PoB's level 50 monster with no boss
    status, taken from --reference (the P07 PoB scenario set);
  * defence fields as check_defences: Life, Mana, EnergyShield, Spirit, Armour, Evasion, attributes, resistances.
    PoB fields the engine does not model (taken-hit multipliers, EHP, ...) are listed, not compared.
Each scenario is `ok`, `mismatch`, `refused` (the engine refused the inputs) or `unmapped`. A scenario not named in --allow
that is not `ok` fails the run. Each non-ok scenario prints its cause evidence.

--coverage needs no PoB data: counts the tree and item rows that a condition makes applicable, by condition string, and
the ascendancy notables that become fully modeled (the ascendancy dataset classifies the nodes).
"""
import argparse
import json
import re
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

import check_defences
import check_typed_v4 as v4
from pob_oracle import POB_DEFAULT_REWARDS
from pob2opt.catalog import (action_profiles, armour_bases, class_base, client_constants, client_stats, gear, passives,
                             skill_conversions, skill_costs, skill_timing, typed_v3)
from pob2opt.catalog.passives import DEFENCE_NAMES
from pob2opt.combat import defences as defences_mod, modifiers
from pob2opt.combat.damage_replay import DamageReplay, HitRequest, hit_chance
from pob2opt.combat.encounter import Actor, Target
from pob2opt.combat.mitigation import Enemy
from pob2opt.domain.identity import content_hash

DATASET = Path("docs/evidence/P07/conditions-2e216b1")
REFERENCE = (Path("docs/evidence/P07/pob-scenarios-2e216b1/pob_hits.json"),
             Path("docs/evidence/P07/lexicon-2e216b1/pob_lex_hits.json"))
ASCENDANCY = Path("docs/evidence/P07/ascendancy-2e216b1")


# ---------------------------------------------------------------- scenario inputs

def line_values(template, line):
    """The numbers of a rolled item line, in the order of the template's (min-max) ranges, or None when they differ."""
    pat, last = "", 0
    for m in re.finditer(r"\((-?[\d.]+)-(-?[\d.]+)\)", template):
        pat += re.escape(template[last:m.start()]) + r"(-?[\d.]+)"
        last = m.end()
    m = re.fullmatch(pat + re.escape(template[last:]), line)
    return [float(x) for x in m.groups()] if m else None


def normalise_items(scn, mods):
    """Worn items with client mod ids and PoB's rolled values per line, or raise Unmapped."""
    items = []
    for it in scn["items"]:
        out = []
        for m in it["mods"]:
            if m["id"] is None:
                raise v4.Unmapped(f"item line without a client mod: {m['lines']}")
            if m["id"] not in mods:
                raise v4.Unmapped(f"unknown client mod {m['id']}")
            vals = [line_values(t, l) for t, l in zip(m["template"], m["lines"])]
            if None in vals or len(vals) != len(m["lines"]):
                raise v4.Unmapped(f"mod {m['id']}: rolled lines do not follow the template")
            out.append({"id": m["id"], "template": m["template"], "values": vals})
        items.append({"slot": it["slot"], "base": it["base"], "quality": it.get("quality", 0), "mods": out})
    return items


def engine_conditions(scn, cmap):
    """{state: (conditions, counts)} of the engine for PoB's off and on runs.

    conditions: the game strings that hold; counts: {counted wording: COUNT} for the strings that count something.
    cmap polarity: an inverted condition holds while PoB's config var is off."""
    inverted = {cmap[r]["inverted"] for r in scn["requires"]}
    if inverted != {scn["condition_inverted"]}:
        raise v4.Unmapped(f"condition_map polarity {inverted} differs from the scenario")
    for r in scn["requires"]:
        if sorted(cmap[r]["pob_vars"]) != sorted(scn["pob_config_vars"]) or cmap[r]["on"] != scn["config_on"]:
            raise v4.Unmapped(f"condition_map config for {r!r} differs from the scenario")
    # The dataset joins the entries of one stat's `requires` tuple with " ; "; the engine takes them one by one.
    parts = [part for r in scn["requires"] for part in r.split(" ; ")]
    holds = (frozenset(p for p in parts if not modifiers.is_counted(p)), {p: COUNT for p in parts if modifiers.is_counted(p)})
    none = (frozenset(), {})
    return {"off": holds, "on": none} if scn["condition_inverted"] else {"off": none, "on": holds}


# ---------------------------------------------------------------- hit

def reference(paths):
    """(PoB skill ids by name, PoB weapon blocks by base name, level 50 enemy without boss) from PoB scenario sets."""
    skills, weapons, enemy = {}, {}, None
    for path in paths:
        for s in json.loads(Path(path).read_text(encoding="utf-8"))["scenarios"]:
            skills.setdefault(s["skill"], s["pob_skill_data"]["skill_id"])
            for it in s["items"]:
                if it["slot"] == "Weapon 1" and s["pob"].get("weapon") and not it["mods"]:
                    weapons.setdefault(it["base"], s["pob"]["weapon"])
            e = s["pob"]["enemy"]
            # the natural monster: no armour or evasion override in the scenario's config
            if e["is_boss"] == "None" and e["level"] == 50 and e["Armour"] and enemy is None:
                enemy = e
    return skills, weapons, enemy


def hit_inputs(world, scn, items, ref, weapon_cache):
    """(skill id, weapon id or None, engine items) or raise Unmapped."""
    skills, weapons, _ = ref
    eid = skills.get(scn["skill"])
    if eid is None or (eid, scn["skill_level"]) not in world["levels"]:
        raise v4.Unmapped(f"skill {scn['skill']!r}: no client effect")
    attack = "Attack" in world["tags"][eid]
    if attack != (scn["kind"] == "attack"):
        raise v4.Unmapped(f"skill {eid}: PoB kind {scn['kind']} differs from client tags")
    out, weapon_id = [], None
    for it in items:
        base = it["base"]
        if it["slot"] in gear.WEAPON_SLOTS and attack:
            if base not in weapons:
                raise v4.Unmapped(f"weapon {base!r}: no PoB weapon block in the reference set")
            if base not in weapon_cache:
                weapon_cache[base] = v4.match_weapon(world, {"pob": {"weapon": weapons[base]}},
                                                     {"slot": it["slot"], "base": base, "mods": []}, {})[0]
            base = weapon_id = weapon_cache[base]
        mods = [{"mod_id": m["id"], "values": v4.roll_values(world["mods"][m["id"]], check_defences.in_stat_order(
            world["mods"][m["id"]], m))} for m in it["mods"]]
        out.append({"slot": it["slot"], "base_id": base, "mods": mods})
    return eid, weapon_id, tuple(out)


def run_hit(engine, world, scn, eid, weapon_id, items, state, enemy):
    req = HitRequest(0, eid, scn["skill_level"], "target", drain_during_action=world["rate"][eid, scn["skill_level"]],
                     character=(scn["class"], scn["level"]), enemy=enemy, nodes=tuple(scn["nodes"]), items=items,
                     conditions=state[0], counts=state[1])
    return engine.run(Actor(100000), [Target("target", 10**12)], [req], 120000000, weapon_id=weapon_id)


def hit_fields(pob, res, attack):
    """[(name, PoB, engine, equal)] as check_typed_v4.compare_scenario."""
    b = res.hits[0].breakdown
    duration = res.timed.bindings[0].duration_us
    f = [("hit_chance", pob.get("AccuracyHitChance", pob["HitChance"]), b.hit_pct,
          pob.get("AccuracyHitChance", pob["HitChance"]) == b.hit_pct),
         ("crit_chance_base", pob["PreEffectiveCritChance"], float(b.base_crit_pct),
          v4.two_places(pob["PreEffectiveCritChance"]) == b.base_crit_pct),
         ("crit_chance", pob["CritChance"], float(b.crit_pct), abs(pob["CritChance"] - float(b.crit_pct)) <= v4.TOL_CRIT)]
    if pob["PreEffectiveCritChance"]:
        f.append(("crit_multiplier", pob["CritMultiplier"], float(b.crit_multiplier),
                  abs(pob["CritMultiplier"] - float(b.crit_multiplier)) <= v4.TOL_MULT))
    speed = 10**6 / duration
    tol = v4.TOL_ATTACK_SPEED if attack else v4.TOL_CAST_SPEED * pob["Speed"]
    f.append(("speed", pob["Speed"], speed, abs(pob["Speed"] - speed) <= tol))
    ranges = {k: (lo, hi) for k, lo, hi in b.ranges}
    for t in v4.TYPES:
        name = t.capitalize()
        want = (Fraction(pob.get(f"{name}StoredHitMin", 0)), Fraction(pob.get(f"{name}StoredHitMax", 0)))
        got = ranges.get(t, (Fraction(0), Fraction(0)))
        if want != (0, 0) or got != (0, 0):
            f.append((f"{t}_hit_min_max", [float(x) for x in want], [float(x) for x in got],
                      all(abs(a - c) <= v4.TOL_DAMAGE for a, c in zip(want, got))))
    return f


def implied_evasion(pob, evasion):
    """The enemy evasion values for which PoB's own accuracy gives PoB's hit chance, against the scenario's evasion."""
    acc, want = pob["Accuracy"], pob.get("AccuracyHitChance", pob["HitChance"])
    fit = [x for x in range(0, 3 * evasion) if hit_chance(acc, x) == want] if acc else []
    return (f"PoB hit chance {want} at accuracy {acc} fits enemy evasion {fit[0]}..{fit[-1]}, the scenario's is {evasion}"
            if fit else f"PoB hit chance {want} at accuracy {acc} fits no evasion up to {3 * evasion}")


COUNT = 3  # PoB's default maximum Frenzy, Power and Endurance Charges when the charges are switched on


def compare_hit(engine, world, scn, pob, items, ref, weapon_cache, states):
    out = {"status": "ok", "fields": {}, "notes": [], "evidence": [], "engine_changed": False, "pob_changed": False}
    try:
        eid, weapon_id, worn = hit_inputs(world, scn, items, ref, weapon_cache)
    except v4.Unmapped as exc:
        return {**out, "status": "unmapped", "notes": [str(exc)]}
    e = ref[2]
    enemy = Enemy(armour=e["Armour"], evasion=e["Evasion"])
    attack = scn["kind"] == "attack"
    seen, breakdowns = {}, {}
    for state, given in states.items():
        res = run_hit(engine, world, scn, eid, weapon_id, worn, given, enemy)
        if not res.result:
            return {**out, "status": "refused", "notes": [f"{state}: {g}" for g in res.gaps]}
        want = "typed-hit/8" if engine._rule == "typed-hit/8" else "typed-hit/7"  # the v3 support catalog keeps /8
        if any(given) and res.rule != want:
            return {**out, "status": "mismatch", "notes": [f"{state}: rule {res.rule}, expected {want}"]}
        fields = hit_fields(pob[f"pob_{state}"]["hit"], res, attack)
        out["fields"][state] = fields
        b = res.hits[0].breakdown
        seen[state] = (b.hit_pct, b.base_crit_pct, b.crit_pct, b.crit_multiplier, b.ranges, res.timed.bindings[0].duration_us)
        breakdowns[state] = b
        if any(not x[3] for x in fields):
            out["status"] = "mismatch"
    out["engine_changed"] = seen["off"] != seen["on"]
    both = {s: {x[0]: x[1] for x in out["fields"][s]} for s in seen}
    out["pob_changed"] = both["off"] != both["on"]
    held = next((s for s, c in states.items() if any(c)), None)
    if held:
        b = breakdowns[held]
        out["notes"].append(f"{held}: enabled {len(b.enabled)} rows by {list(b.conditions)}, counts {list(b.counts)}")
        if out["status"] != "ok":
            miss = [x for x in out["fields"][held] if x[0] == "hit_chance" and not x[3]]
            if miss:
                out["evidence"].append(implied_evasion(pob[f"pob_{held}"]["hit"], e["Evasion"]))
            out["evidence"] += [f"engine {held} enabled: {[x[:4] for x in b.enabled]}",
                                f"engine {held} applied: {[a for a in b.applied]}",
                                f"engine {held} unapplied: {[u[:2] + (u[4],) for u in b.unapplied]}",
                                f"engine refused: {list(b.refused)}"]
    return out


# ---------------------------------------------------------------- defences

def compare_def(index, pas, mods, armour, scn, pob, items, states):
    out = {"status": "ok", "fields": {}, "notes": [], "evidence": [], "engine_changed": False, "pob_changed": False}
    try:
        nodes, worn = check_defences.build({**scn, "items": items}, pas, mods, armour)
    except v4.Unmapped as exc:
        return {**out, "status": "unmapped", "notes": [str(exc)]}
    weapons = [{"base_id": check_defences.PROBE}]
    seen = {}
    for state, (conditions, counts) in states.items():
        try:
            got = defences_mod.defences(index, scn["class"], scn["level"], nodes, worn, pas, mods, weapons=weapons,
                                        armour=armour, conditions=conditions, counts=counts,
                                        rewards=POB_DEFAULT_REWARDS)
        except ValueError as exc:
            return {**out, "status": "refused", "notes": [f"{state}: {exc}"]}
        mine = check_defences.flat(got)
        theirs = pob[f"pob_def_{state}"]
        out["fields"][state] = [(k, theirs[k], mine[k], theirs[k] == mine[k]) for k in mine if k in theirs]
        seen[state] = (mine, got)
        if any(not x[3] for x in out["fields"][state]):
            out["status"] = "mismatch"
    out["engine_changed"] = seen["off"][0] != seen["on"][0]
    out["pob_changed"] = {k: v for k, v in pob["pob_def_off"].items() if k in seen["off"][0]} != {
        k: v for k, v in pob["pob_def_on"].items() if k in seen["off"][0]}
    unmodeled = sorted(k for k in pob["pob_def_off"] if k not in seen["off"][0] and pob["pob_def_off"][k] != pob["pob_def_on"].get(k))
    if unmodeled:
        out["notes"].append("PoB changes only unmodeled fields: " + ", ".join(unmodeled) if not out["pob_changed"]
                            else "PoB also changes unmodeled fields: " + ", ".join(unmodeled))
    held = next((s for s, c in states.items() if any(c)), None)
    if held:
        mine, got = seen[held]
        out["notes"].append(f"{held}: enabled {len(got['enabled'])} rows")
        if out["status"] != "ok":
            out["evidence"] += [f"engine {held} enabled: {[x[:4] for x in got['enabled']]}",
                                f"engine {held} ignored: {got['ignored']}",
                                f"engine {held} refused: {got['refused']}"]
    return out


# ---------------------------------------------------------------- run

def worst(*statuses):
    for s in ("unmapped", "refused", "mismatch"):
        if s in statuses:
            return s
    return "ok"


def parity(args, engine, world, index, pas, mods, armour):
    ds = Path(args.dataset)
    load = lambda n: json.loads((ds / n).read_text(encoding="utf-8"))
    scenarios = {s["name"]: s for s in load("scenarios_cond_in.json")["scenarios"]}
    hits = {s["name"]: s for s in load("pob_cond_hits.json")["scenarios"]}
    defs = {s["name"]: s for s in load("pob_cond_def.json")["scenarios"]}
    cmap = load("condition_map.json")
    ref = reference(args.reference or REFERENCE)
    allow = {n for chunk in args.allow or [] for n in chunk.split(",") if n}
    cache, results = {}, []
    for name, scn in scenarios.items():
        row = {"name": name, "requires": scn["requires"]}
        if name not in hits or name not in defs:
            row.update(status="unmapped", hit=None, defence=None, notes=["dropped from the PoB dataset (no change or unstable)"])
            results.append(row)
            continue
        try:
            states = engine_conditions(hits[name], cmap)
            items = normalise_items(scn, mods)
            h = compare_hit(engine, world, hits[name], hits[name], items, ref, cache, states)
            d = compare_def(index, pas, mods, armour, defs[name] | {"class": scn["class"], "level": scn["level"],
                                                                    "nodes": scn["nodes"]}, defs[name], items, states)
        except v4.Unmapped as exc:
            row.update(status="unmapped", hit=None, defence=None, notes=[str(exc)])
            results.append(row)
            continue
        row.update(status=worst(h["status"], d["status"]), hit=h, defence=d, notes=[],
                   effect=any(m["pob_changed"] and m["engine_changed"] for m in (h, d)))
        results.append(row)
    for r in results:
        if r["status"] != "ok" and r["name"] in allow:
            r["status"] = "allowed:" + r["status"]
    return results


def show(results):
    counts = Counter(r["status"] + (" (a modeled field changes)" if r.get("effect") else "") for r in results)
    for r in results:
        print(f"{r['status']:>18}  {r['name']}  {r['requires']}")
        for n in r["notes"]:
            print(f"{'':>20}note: {n}")
        for mode in ("hit", "defence"):
            m = r.get(mode)
            if not m:
                continue
            print(f"{'':>20}{mode}: {m['status']}, PoB changes modeled fields: {m['pob_changed']}, "
                  f"engine changes them: {m['engine_changed']}")
            for n in m["notes"]:
                print(f"{'':>22}{n}")
            for state, fields in m["fields"].items():
                for name, pob, mine, ok in fields:
                    if not ok:
                        print(f"{'':>22}{state} {name}: PoB {pob} engine {mine}")
            if m["status"] != "ok":
                for e in m["evidence"]:
                    print(f"{'':>22}{e}")
    print({"pob": dict(counts)})


# ---------------------------------------------------------------- coverage

HIT_NAMES = modifiers._DAMAGE_NAMES | set(modifiers._FLAT) | set(modifiers._KINDS)
DEF_NAMES = set(DEFENCE_NAMES) | set(class_base.ATTRIBUTES)


def consumer(row):
    """"hit", "defence" or "" for the consumer that reads a row once its conditions hold (scope tags aside)."""
    if row.get("unapplied") and not (row["name"] in modifiers._FLAT and row["unapplied"] == f"no consumer for {row['name']}"):
        return ""
    if row.get("scale") or row["kind"] not in ("INC", "MORE", "BASE"):
        return ""
    if sum(1 for c in row["requires"] if modifiers.is_counted(c)) > 1:
        return ""  # several counts: not modeled
    name, kind = row["name"], row["kind"]
    if name in modifiers._DAMAGE_NAMES and kind in ("INC", "MORE"):
        return "hit"
    if name in modifiers._FLAT and kind == "BASE":
        return "hit"
    if name in modifiers._KINDS and kind in modifiers._KINDS[name]:
        return "hit"
    if name in DEF_NAMES and (kind in defences_mod._KINDS or (kind == "MORE" and name in defences_mod.MORE_NAMES)):
        return "defence"
    return ""




def scaled(row):
    """A row whose condition counts something (per charge, for each ...): the engine applies it once, not per count."""
    return any(modifiers.is_counted(c) for c in row["requires"])


def stat_rows(derived, stat, value, source):
    r = derived.get(stat)
    return client_stats.rows(stat, value, source, r) if r and r["templates"] else []


def coverage(pas, mods, asc_dir):
    tree = [r for g, n in pas.items() for s, v in n["stats"] for r in stat_rows(pas.derived, s, v, f"passive:{g}")]
    item = [r for m in mods.values() if not m["granted"] for s, (lo, hi) in m["stats"]
            for r in stat_rows(mods.derived, s, hi, f"item:{m['id']}")]
    print("rows with requires, by source: applicable once the conditions hold (consumer, scope tags aside)")
    table, counted_table = defaultdict(Counter), defaultdict(Counter)
    for src, rows in (("tree", tree), ("item", item)):
        cond = [r for r in rows if r["requires"]]
        ok = [r for r in cond if consumer(r)]
        print(f"{src}: {len(rows)} rows, {len(cond)} with requires, {len(ok)} applicable "
              f"({sum(1 for r in ok if consumer(r) == 'hit')} hit, {sum(1 for r in ok if consumer(r) == 'defence')} defence), "
              f"{sum(1 for r in ok if len(r['requires']) > 1)} need more than one string, "
              f"{sum(1 for r in ok if scaled(r))} of them are counted (per, for each: need a count)")
        for r in ok:
            if len(r["requires"]) == 1:
                (counted_table if scaled(r) else table)[r["requires"][0]][src, consumer(r)] += 1
    print("single-string rows by condition (tree hit, tree defence, item hit, item defence)")
    for cond, c in sorted(table.items(), key=lambda kv: -sum(kv[1].values())):
        print(f"{sum(c.values()):>5}  {c['tree', 'hit']:>4} {c['tree', 'defence']:>4} {c['item', 'hit']:>4} "
              f"{c['item', 'defence']:>4}  {cond}")
    print(f"{len(table)} condition strings with at least one applicable single-string row")
    print("single-string counted rows by wording (apply with counts=): tree hit, tree defence, item hit, item defence")
    for cond, c in sorted(counted_table.items(), key=lambda kv: -sum(kv[1].values())):
        print(f"{sum(c.values()):>5}  {c['tree', 'hit']:>4} {c['tree', 'defence']:>4} {c['item', 'hit']:>4} "
              f"{c['item', 'defence']:>4}  {cond}")
    print(f"{len(counted_table)} counted wordings with at least one applicable single-string row")
    if asc_dir:
        ascendancy(pas, Path(asc_dir))


def ascendancy(pas, asc_dir):
    """Ascendancy notables whose rows are all read once their conditions hold, and were not before."""
    notable = {n["id"] for n in json.loads((asc_dir / "pob_lines.json").read_text(encoding="utf-8"))["nodes"]
               if n["kind"] == "notable"}
    members = {}
    for s in json.loads((asc_dir / "pob_asc.json").read_text(encoding="utf-8"))["scenarios"]:
        if s.get("nodes_of") == s.get("ascendancy"):
            for n in s["nodes"]:
                members.setdefault(n["id"], s["ascendancy"])
    gained, partial, before, total = [], [], 0, 0
    for g, asc in sorted(members.items()):
        if g not in notable or g not in pas:
            continue
        got = passives.node_modifiers(pas, (g,))
        rows, refused = got["rows"], got["refusals"]
        if not rows and not refused:
            continue
        total += 1
        read = [r for r in rows if consumer(r)]
        now = [r for r in read if not r["requires"]]
        name = pas[g]["name"]
        if len(now) == len(rows) and not refused:
            before += 1
        elif len(read) == len(rows) and not refused:
            gained.append((asc, name, g, sorted({c for r in rows for c in r["requires"]}), any(scaled(r) for r in rows)))
        elif len(read) > len(now):
            partial.append((asc, name, g, len(read) - len(now), len(rows) + len(refused) - len(read)))
    print(f"ascendancy notables with stats: {total}; fully read without conditions: {before}; "
          f"fully read once their conditions are supplied: {len(gained)}; partly: {len(partial)}")
    for asc, name, g, conds, counted in gained:
        print(f"  {asc}: {name} ({g}){' [counted: needs a count]' if counted else ''}: {conds}")
    for asc, name, g, k, rest in partial:
        print(f"  partial {asc}: {name} ({g}): {k} more rows read, {rest} still not")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    for key in ("cost", "timing", "profile", "damage", "passives", "gear", "conversions", "constants", "class-base", "armour"):
        ap.add_argument("--" + key + "-hash", required=True)
    ap.add_argument("--dataset", type=Path, default=DATASET)
    ap.add_argument("--reference", type=Path, action="append",
                    help="P07 PoB scenario sets (skills, weapon blocks, enemy); default: pob-scenarios and lexicon")
    ap.add_argument("--ascendancy", type=Path, default=ASCENDANCY)
    ap.add_argument("--coverage", action="store_true", help="count the rows and ascendancy notables conditions enable")
    ap.add_argument("--no-parity", action="store_true")
    ap.add_argument("--allow", action="append", help="comma list of scenario names classed as PoB drift")
    args = ap.parse_args(argv)
    i, t = args.install.resolve(), args.tools.resolve()
    pas_snap = passives.capture(i, t)
    gear_snap = gear.capture(i, t)
    pas = passives.load(pas_snap, args.passives_hash)
    mods = gear.load(gear_snap, args.gear_hash)
    if args.coverage:
        coverage(pas, mods, args.ascendancy)
    if args.no_parity:
        return
    constants = client_constants.capture_pinned(i, t, args.constants_hash)
    inputs = []
    for module, digest in ((skill_costs, args.cost_hash), (skill_timing, args.timing_hash),
                           (action_profiles, args.profile_hash), (typed_v3, args.damage_hash)):
        inputs.extend((module.capture(i, t), digest))
    costs, _, _, _, profiles, _, data, _ = inputs
    conv = skill_conversions.capture(i, t)
    cb_snap = class_base.capture(i, t)
    engine = DamageReplay(*inputs, passives=(pas_snap, args.passives_hash), gear=(gear_snap, args.gear_hash),
                          constants=constants, conversions=(conv, args.conversions_hash),
                          class_base=(cb_snap, args.class_base_hash))
    if engine._rule != "typed-hit/8":
        raise SystemExit("the gear snapshot and the v3 supports did not select typed-hit/8")
    world = v4.make_world(costs, profiles, data, pas_snap, gear_snap)
    index = class_base.load(cb_snap, args.class_base_hash)
    armour = armour_bases.load(armour_bases.capture(i, t), args.armour_hash)
    results = parity(args, engine, world, index, pas, mods, armour)
    show(results)
    print("records", content_hash([[r["name"], r["status"], r["hit"] and r["hit"]["fields"],
                                    r["defence"] and r["defence"]["fields"]] for r in results]))
    failed = [r["name"] for r in results if r["status"] in ("mismatch", "refused", "unmapped")]
    if failed:
        raise SystemExit(f"condition parity failed: {failed}")


if __name__ == "__main__":
    main()
