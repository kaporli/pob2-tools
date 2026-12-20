"""Audit typed-hit/3: every modeled part under a fixed accuracy and evasion scenario.

Expected values are recomputed from the raw client tables with separate arithmetic. With
--exports, per-level crit chance is also compared with PoB act_*.lua `critChance`.

Retired as a run (#292): its support scenarios replay the v1/v2 support catalogs at typed-hit/3, and supports are typed-hit/8 now
(the PoB support comparisons are in check_typed_v6.py). The module stays as a library of the crit helpers.
"""
import argparse
import re
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from check_stat_sets import level_index, raw_rows
from compare_typed_exports import SKILL_FILES, SUPPORT_FILES, _M, _supports, _blocks, _counts, _int, _read, _set_bodies, _str, set_labels
from pob2opt.catalog import action_profiles, client_constants, skill_costs, skill_timing, typed_v3
from pob2opt.catalog.implicits import weapon_ranges
from pob2opt.chayula.client import read_tables
from pob2opt.combat.damage_replay import DamageReplay, HitRequest
from pob2opt.combat.encounter import Actor, Target
from pob2opt.combat.mitigation import Enemy
from pob2opt.domain.identity import content_hash

ACCURACY, EVASION, ARMOUR, RESIST = 700, 1000, 300, 25  # scenario inputs, not game data
ELEMENTS = ("fire", "cold", "lightning")
_SPELL = re.compile(r"spell_(minimum|maximum)_base_(physical|fire|cold|lightning|chaos)_damage")
_CRIT = re.compile(r"\bcritChance = (-?\d+(?:\.\d+)?),")



def raw_implicits(tables, effect_id):
    """Implicit stat ids of a support's primary stat set, read straight from client rows."""
    rows = [e for e in tables["GrantedEffects"] if e["Id"] == effect_id]
    if len(rows) != 1:
        raise ValueError(f"support {effect_id} not unique in GrantedEffects")
    stat_set = tables["GrantedEffectStatSets"][rows[0]["StatSet"]]
    return [tables["Stats"][i]["Id"] for i in stat_set["ImplicitStats"]]

def raw_crit(tables, rows, part):
    """PoB critChance on raw rows (base row first), hundredths or None.

    The attack column when the row's own value is nonzero, else the spell column. Later sets
    add the base row's value of the same column.
    """
    for key in ("AttackCritChance", "SpellCritChance"):
        if rows[-1][key]:
            return rows[-1][key] + (rows[0][key] if part > 1 else 0)
    return None


_ELEM = ("fire", "cold", "lightning")
# Damage types of each modeled support stat (PoB statMap). Unlisted stats apply to every type.
STAT_TYPES = {
    "support_gem_elemental_damage_+%_final": _ELEM,
    "support_steel_infusion_elemental_damage_+%_final": _ELEM,
    "support_attack_skills_elemental_damage_+%_final": _ELEM,
    "support_melee_physical_damage_+%_final": ("physical",),
    "support_cold_and_fire_damage_+%_final": ("cold", "fire"),
    "support_cold_and_lightning_damage_+%_final": ("cold", "lightning"),
    "support_fire_and_lightning_damage_+%_final": ("fire", "lightning"),
}


def postfix(tokens):
    """Operand nodes of a postfix skill type list. Leftover operands are OR'd."""
    stack = []
    for tok in tokens:
        if tok == "NOT":
            stack.append(("NOT", stack.pop()))
        elif tok in ("AND", "OR"):
            b, a = stack.pop(), stack.pop()
            stack.append((tok, a, b))
        else:
            stack.append(("T", tok))
    return stack


def holds(node, tags):
    if node[0] == "T":
        return node[1] in tags
    if node[0] == "NOT":
        return not holds(node[1], tags)
    return (all if node[0] == "AND" else any)(holds(n, tags) for n in node[1:])


def eligible(entry, tags):
    """Allowed (empty means any) and not excluded by skill types, and every required tag present."""
    allowed, excluded = postfix(entry["allowed"]), postfix(entry["excluded"])
    return ((not allowed or any(holds(n, tags) for n in allowed)) and not any(holds(n, tags) for n in excluded)
            and set(entry["required"]) <= set(tags))


def filter_names(entry):
    return {n for n in entry["allowed"] + entry["excluded"] if n not in ("AND", "OR", "NOT")} | set(entry["required"])


def scale_means(means, mods):
    """INC summed once, then each MORE separately, per damage type."""
    out = {}
    for t, m in means.items():
        hit = [x for x in mods if t in STAT_TYPES.get(x["stat"], (t,))]
        m = m * (100 + sum(x["value"] for x in hit if x["kind"] == "INC")) / 100
        for x in hit:
            if x["kind"] == "MORE":
                m = m * (100 + x["value"]) / 100
        out[t] = m
    return out


def type_means(tables, rows, weapon):
    """Per-type scaled mean of the hit. Attacks scale the weapon ranges, spells the merged spell rows."""
    if weapon is not None:
        ranges = {t: (Fraction(lo), Fraction(hi)) for t, (lo, hi) in weapon.items()}
    else:
        ranges = {}
        for row in rows:
            for ref, value in zip(row["FloatStats"], row["BaseResolvedValues"]):
                m = _SPELL.fullmatch(tables["Stats"][ref]["Id"])
                if m:
                    lo_hi = ranges.setdefault(m[2], [Fraction(0), Fraction(0)])
                    lo_hi[m[1] == "maximum"] += value
    mult = Fraction(10000 + rows[-1]["BaseMultiplier"], 10000)
    return {t: (lo + hi) / 2 * mult for t, (lo, hi) in ranges.items()}


def mitigated(kind, amount):
    """Scenario enemy: 300 armour (physical, capped at 3/4) and 25% elemental resistance."""
    if kind == "physical":
        return amount * (1 - min(Fraction(3, 4), Fraction(ARMOUR) / (ARMOUR + 10 * amount))) if amount else amount
    return amount * Fraction(100 - RESIST, 100) if kind in ELEMENTS else amount


def expected_hit(tables, rows, part, weapon, attack, weapon_crit, mods=(), no_crit=False):
    """(hit %, base crit %, base mean, expected damage sum) or the refusal text, from raw rows only.

    Non-crit and crit (x2) hits are mitigated apart, weighted by crit share, times hit chance.
    """
    own = rows[-1]
    if own["AttackCritChance"] and own["SpellCritChance"] and own["AttackCritChance"] != own["SpellCritChance"]:
        return "crit source ambiguous"
    crit = raw_crit(tables, rows, part)
    if attack:
        hit = _hit_pct(ACCURACY, EVASION)
        raw = weapon_crit if crit is None else crit
    else:
        hit = 100
        raw = crit or 0
    if no_crit:  # a selected support with the global_cannot_crit implicit
        raw = 0
    means = scale_means(type_means(tables, rows, weapon if attack else None), mods)
    c = Fraction(min(raw, 10000), 10000) * hit / 100
    total = sum((1 - c) * mitigated(t, m) + c * mitigated(t, 2 * m) for t, m in means.items())
    return hit, Fraction(min(raw, 10000), 100), sum(means.values()), Fraction(hit, 100) * total


def _hit_pct(accuracy, evasion):
    raw = Fraction(accuracy * 125, 100) / (accuracy + Fraction(evasion * 3, 10)) * 100
    return max(min((raw * 2 + 1) // 2, 100), 5)


def level_crits(block):
    """Primary-set critChance per level (Decimal) or None, from the skill's top-level levels table."""
    lv = re.search(r"^\tlevels = \{\n(.*?)^\t\},$", block, _M)
    out = {}
    for level, line in re.findall(r"^\t\t\[(\d+)\] = \{(.*)\},$", lv.group(1) if lv else "", re.M):
        m = _CRIT.search(line)
        out[int(level)] = Decimal(m.group(1)) if m else None
    return out


def set_crits(block):
    """Per statSets index and level, the exported critChance (Decimal) or None."""
    out = {}
    for index, body in _set_bodies(block):
        levels = re.search(r"^\t\t\tlevels = \{\n(.*?)^\t\t\t\},$", body, _M)
        rows = {}
        for level, line in re.findall(r"^\t\t\t\t\[(\d+)\] = \{(.*)\},$", levels.group(1) if levels else "", re.M):
            m = _CRIT.search(line)
            rows[int(level)] = Decimal(m.group(1)) if m else None
        out[int(index)] = rows
    return out


def compare_crit(texts, snapshot):
    """Compare crit rows with PoB. Parts match by label like the stat set parity."""
    c, cache = _counts(), {}
    c["unresolved"] = 0
    parts = {(p["effect_id"], p["level"], p["part"]): p for p in snapshot["parts"]}
    mine = Counter((p["effect_id"], p["level"], p["label"]) for p in parts.values())
    for row in snapshot["crit"]:
        eid, level, part = _str(row["effect_id"], "effect_id"), _int(row["level"], "level"), _int(row["part"], "part")
        want = row["crit_raw"]
        if eid not in cache:
            blocks = _blocks(texts, SKILL_FILES, "skills", eid)
            cache[eid] = (level_crits(blocks[0]), set_labels(blocks[0]), set_crits(blocks[0])) if len(blocks) == 1 \
                else len(blocks)
        found = cache[eid]
        if isinstance(found, int):
            c["ambiguous" if found else "missing"] += 1
            continue
        primary, labels, sets = found
        if part == 1:
            if level not in primary:
                c["missing"] += 1
                continue
            got = primary[level]
        else:
            info = parts[eid, level, part]
            label = info["label"]
            if info["status"] != "ok":
                c["unresolved"] += 1
                continue
            same = [i for i, text in labels.items() if text == label]
            if label is None or label == "Hidden" or len(same) != 1 or mine[eid, level, label] != 1:
                c["ambiguous" if label is None or label == "Hidden" or same else "missing"] += 1
                continue
            if level not in sets[same[0]]:
                c["missing"] += 1
                continue
            got = sets[same[0]][level]
        c["comparable"] += 1
        c["mismatched"] += (got is None) != (want is None) or (want is not None and got * 100 != want)
    return c


def verify(out, want, where):
    hit, crit, mean, damage = want
    b = out.hits[0].breakdown
    got = sum(dict(b.after).values())
    effective = crit / 100 * hit / 100
    if ((b.hit_pct, b.base_crit_pct, got) != (hit, crit, damage)
            or sum(dict(b.before).values()) != Fraction(hit, 100) * (1 + effective) * mean):
        raise ValueError(f"expected value mismatch at {where}")


def invalid(mods):
    """A MORE factor at or below zero, or an increased total below -100, makes scaling undefined."""
    return (any(m["kind"] == "MORE" and m["value"] <= -100 for m in mods)
            or 100 + sum(m["value"] for m in mods if m["kind"] == "INC") < 0)


def support_sets(first, tags):
    """Each eligible support alone, plus one pair of two eligible supports whose added types do not clash."""
    fit = [e for e in first if eligible(e, tags)]
    sets = [(e,) for e in fit]
    for i, a in enumerate(fit):
        for b in fit[i + 1:]:
            if not (set(a["added"]) & filter_names(b)) and not (set(b["added"]) & filter_names(a)):
                return sets + [(a, b)]
    return sets


def check(args):
    constants = client_constants.capture_pinned(args.install, args.tools, args.constants_hash)
    inputs = []
    for module, digest in ((skill_costs, args.cost_hash), (skill_timing, args.timing_hash),
                           (action_profiles, args.profile_hash), (typed_v3, args.damage_hash)):
        inputs.extend((module.capture(args.install, args.tools), digest))
    engine = DamageReplay(*inputs, constants=constants)
    costs, _, _, _, profiles, _, data, _ = inputs
    build, _, _, raw = read_tables(args.install, args.tools, typed3=True)
    if build != data["sources"]["steam_build"] or raw["files"] != data["sources"]["files"]:
        raise ValueError("client changed between reads")
    tables = raw["tables"]
    if args.exports:
        texts = {n: _read(args.exports / f"{n}.lua") for n in SKILL_FILES}
        parity = compare_crit(texts, data)
        print({"crit": parity})
        if not parity["comparable"] or parity["mismatched"]:
            raise ValueError("PoB crit comparison failed")
        supports = {"supports": _counts()}
        _supports({n: _read(args.exports / f"{n}.lua") for n in SUPPORT_FILES}, data["supports"], supports)
        print(supports)
        if not supports["supports"]["comparable"] or supports["supports"]["mismatched"]:
            raise ValueError("PoB support comparison failed")
    tags = {p["effect_id"]: p["tags"] for p in profiles["profiles"]}
    restrictions = {r["effect_id"]: {x["class_id"] for x in r["allowed"]} for r in data["requirements"]}
    by_mod = {m["mod_row"]: m for m in data["implicits"]}
    buckets = {}
    for w in data["weapons"]:
        if (w["class_id"] in ("Crossbow", "Talisman", "TrapTool", "FishingRod") or "Dev" in w["base_id"]
                or w["implicit_rows"] or not w["damage_min"]):
            continue
        buckets.setdefault(w["class_id"], []).append(w)
    levels = {(r["effect_id"], r["level"]): r for r in data["levels"]}
    lowest = {}
    for entry in data["supports"]:
        if entry["effect_id"] not in lowest or entry["level"] < lowest[entry["effect_id"]]["level"]:
            lowest[entry["effect_id"]] = entry
    prohibited = {(o["effect_id"], o["level"]): o["prohibited"] for o in data["offsets"]}
    first = [lowest[k] for k in sorted(lowest)]
    index = level_index(tables)
    stats, records = Counter(), []
    enemy = Enemy(armour=ARMOUR, resistances=tuple((t, RESIST) for t in ELEMENTS), evasion=EVASION)
    for row in costs["levels"]:
        eid, level = row["effect_id"], row["level"]
        lv = levels.get((eid, level))
        attack = "Attack" in tags.get(eid, ())
        options = [w for k in sorted(restrictions.get(eid, ())) for w in buckets.get(k, ())]
        weapon = options[0] if options else None
        total = weapon_ranges(weapon, by_mod) if attack and weapon else None
        rate = any(c["type_id"] == "ManaPerMinute" for c in row["components"])
        for part in range(1, 1 + (1 + lv["additional_sets"] if lv else 1)):
            request = HitRequest(0, eid, level, "target", drain_during_action=rate, part=part,
                                 accuracy=ACCURACY, enemy=enemy)
            out = engine.run(Actor(100000), [Target("target", 10**12)], [request], 120000000,
                             weapon_id=weapon["base_id"] if weapon else None)
            if not out.result:
                stats["refused"] += 1
                records.append([row["level_row"], part, out.gaps])
                continue
            want = expected_hit(tables, raw_rows(tables, index, lv["effect_row"], level, part), part, total,
                                attack, weapon["crit_raw"] if weapon else 0)
            if isinstance(want, str):
                raise ValueError(f"engine modeled a part the raw rows refuse at level row {row['level_row']} part {part}")
            verify(out, want, f"level row {row['level_row']} part {part}")
            stats["attack" if attack else "spell"] += 1
            stats["with_crit"] += want[1] > 0
            records.append([row["level_row"], part, str(want[0]), str(want[1]), str(want[3])])
            if prohibited[eid, level]:
                continue
            for chosen in support_sets(first, tags[eid]):
                request = HitRequest(0, eid, level, "target", drain_during_action=rate, part=part, accuracy=ACCURACY,
                                     enemy=enemy, supports=tuple((s["effect_id"], s["level"]) for s in chosen))
                mods = [m for s in chosen for m in s["mods"]]
                if invalid(mods):
                    stats["support_invalid"] += 1
                    continue
                # Flags come from the raw client rows, not the snapshot under test.
                no_crit = any("global_cannot_crit" in raw_implicits(tables, x["effect_id"]) for x in chosen)
                with_support = expected_hit(tables, raw_rows(tables, index, lv["effect_row"], level, part), part,
                                            total, attack, weapon["crit_raw"] if weapon else 0, mods, no_crit)
                out = engine.run(Actor(100000), [Target("target", 10**12)], [request], 120000000,
                                 weapon_id=weapon["base_id"] if weapon else None)
                if not out.result:
                    raise ValueError(f"engine refused an eligible support at level row {row['level_row']} part {part}: {out.gaps}")
                verify(out, with_support, f"supports {request.supports} at level row {row['level_row']} part {part}")
                traced = [(m["stat"], m["kind"], m["value"]) for x in chosen
                          for m in x["mods"] + ([{"stat": "global_cannot_crit", "kind": "FLAG", "value": 1}]
                                                if "global_cannot_crit" in x["implicit"] else [])]
                if [m[2:] for m in out.hits[0].breakdown.modifiers] != traced:
                    raise ValueError(f"modifier trace mismatch for {request.supports}")
                stats["support_pairs" if len(chosen) > 1 else "support_singles"] += 1
                records.append([row["level_row"], part, request.supports, str(with_support[3])])
    print(build, len(records), dict(stats), content_hash(records))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("install", "tools", "exports"):
        parser.add_argument("--" + key, type=Path, required=key != "exports")
    for key in ("cost", "timing", "profile", "damage", "constants"):
        parser.add_argument("--" + key + "-hash", required=True)
    check(parser.parse_args())
